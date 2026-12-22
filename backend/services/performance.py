"""シグナルの答え合わせ（分析後の値動きによる成績集計）。

DB やネットワークに依存しない純粋関数だけを置き、テストしやすくしている。
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_right
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

import pandas as pd

from services.splits import Split, adjust_price, split_factor

# 投資スタイルごとの評価期間（営業日）。長期は 60/120 日だとデータが溜まるまで評価できないため 20/60 日にしている。
HORIZONS: Dict[str, List[int]] = {
    "day": [1, 3],
    "swing": [5, 20],
    "long_hold": [20, 60],
}

GROUPS = (
    ("strong_buy", "強い買い"),
    ("buy", "買い"),
    ("hold", "様子見"),
    ("avoid", "見送り・売り"),
)

# 「当たり」の定義: 買い系は上昇、見送り系は下落（見送って正解）。様子見は勝敗を付けない。
_WIN_RULE: Dict[str, Optional[Callable[[float], bool]]] = {
    "strong_buy": lambda r: r > 0,
    "buy": lambda r: r > 0,
    "hold": None,
    "avoid": lambda r: r < 0,
}

# 勝率を他と比べるのに最低限必要な、期間の重ならない分析の件数。これ未満は「件数不足」とする
MIN_INDEPENDENT = 30

BENCHMARKS = {"JP": "1306.T", "US": "SPY"}


def benchmark_of(symbol: str) -> Optional[str]:
    """市場平均として比べる ETF。日本株は TOPIX 連動、米国株は S&P500 連動。それ以外の市場は比べない。"""
    s = symbol.upper()
    if s.endswith(".T"):
        return BENCHMARKS["JP"]
    if any(ch in s for ch in ".^=") or s.endswith("-USD"):
        return None
    return BENCHMARKS["US"]


def classify_signal(signal: str) -> str:
    s = (signal or "").strip()
    if s.startswith("Strong Buy"):
        return "strong_buy"
    if s.startswith("Buy"):
        return "buy"
    if s.startswith("Hold"):
        return "hold"
    return "avoid"


def exchange_tz(symbol: str) -> str:
    return "Asia/Tokyo" if symbol.upper().endswith(".T") else "America/New_York"


def exchange_date(symbol: str, moment: datetime) -> date:
    ts = pd.Timestamp(moment)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert(exchange_tz(symbol)).date()


def _finite(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) and f > 0 else None


def evaluate_returns(
    *,
    symbol: str,
    created_at: datetime,
    analysis_price: Optional[float],
    closes: pd.Series,
    horizons: Sequence[int],
    as_of: datetime,
    splits: Sequence[Split] = (),
    benchmark: Optional[pd.Series] = None,
) -> Optional[Dict[str, Any]]:
    """分析日から各営業日数後のリターン(%)と、市場平均との差(%)を返す。基準日のデータがなければ None。

    当日の終値はまだ確定していない可能性があるため、as_of の取引所日付以降の行は使わない。
    分析後に株式分割があれば、分析時の株価を今の株数基準に換算してから比べる。
    市場平均との差は、同じ期間の終値どうしの騰落率で比べる。
    """
    today = exchange_date(symbol, as_of)
    closes = closes[[d < today for d in closes.index]] if len(closes) else closes
    dates = list(closes.index)
    if not dates:
        return None
    base_idx = bisect_right(dates, exchange_date(symbol, created_at)) - 1
    if base_idx < 0:
        return None
    base_close = _finite(float(closes.iloc[base_idx]))
    factor = split_factor(splits, exchange_date(symbol, created_at))
    base_price = _finite(analysis_price)
    base_price = adjust_price(base_price, factor, base_close) if base_price is not None else base_close
    if base_price is None:
        return None

    returns: Dict[int, Optional[float]] = {}
    excess: Dict[int, Optional[float]] = {}
    end_closes: Dict[int, Optional[float]] = {}
    for h in horizons:
        idx = base_idx + h
        returns[h] = excess[h] = end_closes[h] = None
        if idx < len(dates):
            end_closes[h] = float(closes.iloc[idx])
            returns[h] = round((end_closes[h] / base_price - 1.0) * 100.0, 2)
            market = _period_return(benchmark, dates[base_idx], dates[idx])
            if market is not None and base_close is not None:
                excess[h] = round((end_closes[h] / base_close - 1.0 - market) * 100.0, 2)
    return {
        "base_price": base_price, "base_idx": base_idx, "split_factor": factor,
        "returns": returns, "excess": excess, "end_closes": end_closes,
    }


def _period_return(closes: Optional[pd.Series], start: date, end: date) -> Optional[float]:
    """start から end までの騰落率。休場日の違いは直前の終値で補う（1週間以上空いていれば比べない）。"""
    if closes is None or not len(closes):
        return None
    dates = list(closes.index)
    prices = []
    for day in (start, end):
        idx = bisect_right(dates, day) - 1
        if idx < 0 or (day - dates[idx]).days > 7:
            return None
        prices.append(_finite(float(closes.iloc[idx])))
    return prices[1] / prices[0] - 1.0 if all(prices) else None


def wilson_interval(rate: float, n: int, z: float = 2.576) -> tuple[float, float]:
    """勝率（0〜1）の99%信頼区間。件数が少ないときも 0〜1 に収まる Wilson 法を使う。

    同じ日の銘柄は一緒に動きやすく、画面には複数の勝率が並ぶため、95%だと偶然の差を拾いやすい。
    """
    center = rate + z * z / (2 * n)
    margin = z * math.sqrt(rate * (1.0 - rate) / n + z * z / (4 * n * n))
    scale = 1.0 + z * z / n
    return max(0.0, (center - margin) / scale), min(1.0, (center + margin) / scale)


def _independent_count(samples: Sequence[Dict[str, Any]], horizon: int) -> int:
    """同じ銘柄で評価期間が重なる分析は、ほぼ同じ値動きを見ているだけなので1件と数える。"""
    count = 0
    last: Dict[str, int] = {}
    for s in sorted(samples, key=lambda s: s["base_idx"]):
        if s["symbol"] not in last or s["base_idx"] >= last[s["symbol"]] + horizon:
            last[s["symbol"]] = s["base_idx"]
            count += 1
    return count


def _stats(
    samples: Sequence[Dict[str, Any]], group: str, horizon: int, universe: Sequence[Dict[str, Any]] = ()
) -> Dict[str, Any]:
    """samples: {symbol, base_idx, ret, excess} の並び。universe は判定を問わない全体（比較の基準）。"""
    result: Dict[str, Any] = {
        "horizon": horizon, "evaluated": len(samples), "independent": 0,
        "win_rate": None, "avg_return": None, "median_return": None, "best": None, "worst": None, "avg_excess": None,
        "win_ci_low": None, "win_ci_high": None, "baseline_rate": None, "verdict": None,
    }
    if not samples:
        return result
    values = [s["ret"] for s in samples]
    excess = [s["excess"] for s in samples if s["excess"] is not None]
    independent = _independent_count(samples, horizon)
    result.update({
        "independent": independent,
        "avg_return": round(statistics.fmean(values), 2),
        "median_return": round(statistics.median(values), 2),
        "best": round(max(values), 2),
        "worst": round(min(values), 2),
        "avg_excess": round(statistics.fmean(excess), 2) if excess else None,
    })
    rule = _WIN_RULE[group]
    if rule is None:
        return result
    win = sum(1 for v in values if rule(v)) / len(values)
    low, high = wilson_interval(win, independent)
    result.update({
        "win_rate": round(win * 100.0, 1),
        "win_ci_low": round(low * 100.0, 1),
        "win_ci_high": round(high * 100.0, 1),
    })
    if universe:
        baseline = sum(1 for s in universe if rule(s["ret"])) / len(universe)
        result["baseline_rate"] = round(baseline * 100.0, 1)
        if independent < MIN_INDEPENDENT:
            result["verdict"] = "insufficient"
        else:
            result["verdict"] = "better" if low > baseline else "worse" if high < baseline else "similar"
    return result


def _range_hit(metrics: Dict[str, Any], horizon: int, evaluation: Dict[str, Any]) -> Optional[bool]:
    """分析時に示した予想レンジに、実際の終値が収まったか。レンジを保存していない分析は None。"""
    ranges = metrics.get("ranges")
    bounds = ranges.get(str(horizon)) if isinstance(ranges, dict) else None
    close = evaluation["end_closes"].get(horizon)
    if not isinstance(bounds, list) or len(bounds) != 2 or close is None:
        return None
    low, high = _finite(bounds[0]), _finite(bounds[1])
    price = _finite(metrics.get("price"))
    if low is None or high is None or price is None:
        return None
    # レンジは分析時の株価に対する比率で持ち、分割後の基準価格に当てはめる
    ratio = close / evaluation["base_price"]
    return low / price <= ratio <= high / price


def dedupe_daily(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同じ銘柄を同じ取引日に何度も分析した場合は、最新の1件だけを数える（新しい順で返す）。"""
    seen = set()
    result = []
    for row in sorted(rows, key=lambda r: r["created_at"], reverse=True):
        key = (row["symbol"], exchange_date(row["symbol"], row["created_at"]))
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def compute_performance(
    rows: Sequence[Dict[str, Any]],
    closes_by_symbol: Dict[str, pd.Series],
    horizons: Sequence[int],
    *,
    as_of: Optional[datetime] = None,
    item_limit: int = 50,
    extra_groups: Optional[Dict[str, Callable[[Dict[str, Any]], bool]]] = None,
    splits_by_symbol: Optional[Dict[str, Sequence[Split]]] = None,
) -> Dict[str, Any]:
    """履歴の行（id, symbol, symbol_name, signal, created_at, metrics）から成績を集計する。

    closes_by_symbol に benchmark_of の ETF が含まれていれば、市場平均との差も集計する。
    extra_groups: {グループキー: 行を含めるかの判定関数}。マイスコア等の追加集計用（勝敗は買い基準）。
    """
    as_of = as_of or datetime.now(timezone.utc)
    everything: Dict[int, List[Dict[str, Any]]] = {h: [] for h in horizons}
    range_hits: Dict[int, List[bool]] = {h: [] for h in horizons}
    group_values: Dict[str, Dict[int, List[Dict[str, Any]]]] = {key: {h: [] for h in horizons} for key, _ in GROUPS}
    group_counts: Dict[str, int] = {key: 0 for key, _ in GROUPS}
    extra_values: Dict[str, Dict[int, List[Dict[str, Any]]]] = {key: {h: [] for h in horizons} for key in (extra_groups or {})}
    extra_counts: Dict[str, int] = {key: 0 for key in (extra_groups or {})}
    items: List[Dict[str, Any]] = []
    missing_symbols = set()

    for row in dedupe_daily(rows):
        closes = closes_by_symbol.get(row["symbol"])
        group = classify_signal(row["signal"])
        group_counts[group] += 1
        for key, predicate in (extra_groups or {}).items():
            if predicate(row):
                extra_counts[key] += 1

        evaluation = None
        metrics = row.get("metrics") or {}
        if closes is None:
            missing_symbols.add(row["symbol"])
        else:
            evaluation = evaluate_returns(
                symbol=row["symbol"],
                created_at=row["created_at"],
                analysis_price=metrics.get("price"),
                closes=closes,
                horizons=horizons,
                as_of=as_of,
                splits=(splits_by_symbol or {}).get(row["symbol"], ()),
                benchmark=closes_by_symbol.get(benchmark_of(row["symbol"]) or ""),
            )
        if evaluation:
            for h, value in evaluation["returns"].items():
                if value is None:
                    continue
                sample = {
                    "symbol": row["symbol"], "base_idx": evaluation["base_idx"],
                    "ret": value, "excess": evaluation["excess"][h],
                }
                everything[h].append(sample)
                group_values[group][h].append(sample)
                for key, predicate in (extra_groups or {}).items():
                    if predicate(row):
                        extra_values[key][h].append(sample)
                hit = _range_hit(metrics, h, evaluation)
                if hit is not None:
                    range_hits[h].append(hit)

        if len(items) < item_limit:
            items.append({
                "history_id": row["id"],
                "symbol": row["symbol"],
                "symbol_name": row.get("symbol_name"),
                "signal": row["signal"],
                "group": group,
                "created_at": row["created_at"],
                "base_price": evaluation["base_price"] if evaluation else None,
                "returns": [
                    {
                        "horizon": h,
                        "return_pct": evaluation["returns"].get(h) if evaluation else None,
                        "excess_pct": evaluation["excess"].get(h) if evaluation else None,
                    }
                    for h in horizons
                ],
            })

    groups = [
        {
            "group": key,
            "label": label,
            "count": group_counts[key],
            "results": [_stats(group_values[key][h], key, h, everything[h]) for h in horizons],
        }
        for key, label in GROUPS
    ]
    extras = {
        key: {
            "count": extra_counts[key],
            "results": [_stats(extra_values[key][h], "buy", h, everything[h]) for h in horizons],
        }
        for key in (extra_groups or {})
    }
    return {
        "overall": [_stats(everything[h], "buy", h) for h in horizons],
        "range_accuracy": [
            {
                "horizon": h,
                "evaluated": len(range_hits[h]),
                "hit_rate": round(sum(range_hits[h]) / len(range_hits[h]) * 100.0, 1) if range_hits[h] else None,
            }
            for h in horizons
        ],
        "groups": groups,
        "extra_groups": extras,
        "items": items,
        "missing_symbols": sorted(missing_symbols),
    }
