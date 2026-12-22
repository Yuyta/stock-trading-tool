from typing import Any, Dict
from models import FundamentalResult
from services.analysis.utils import clamp, is_valid, safe_round


def fundamental_unavailable() -> FundamentalResult:
    """日本株かつJ-Quants未設定かつ代替財務データも取得不能な場合の結果"""
    return FundamentalResult(
        growth_score=0,
        valuation_score=0,
        future_score=0,
        sub_total=0,
        max_score=0,
        data_source="未設定（J-Quantsキー必要）",
        reasons=[
            "・ 日本株の財務データを取得できませんでした（J-QuantsのAPIキー設定で精度向上）",
        ],
    )


def fundamental_unavailable_day() -> FundamentalResult:
    """デイトレモード時はファンダメンタル分析をスコアリング対象から除外する"""
    return FundamentalResult(
        growth_score=0,
        valuation_score=0,
        future_score=0,
        sub_total=0,
        max_score=0,
        data_source="非対象（デイトレモード）",
        reasons=[
            "・ デイトレードモードのため、ファンダメンタル（中長期目線）分析は除外されています",
        ],
    )


def _score_future_health(
    fund_data: Dict[str, Any], result: FundamentalResult, reasons: list[str]
) -> tuple[float, float]:
    """
    長期投資の将来性・財務健全性を評価する（最大20点）。
    Returns: (future_score, future_max_available)
    """
    score = 0.0
    max_pts = 0.0

    # --- 1. 財務安全性 (最大10点) ---
    # 1a. フリーキャッシュフロー & 営業キャッシュフロー (4点)
    fcf = fund_data.get("free_cash_flow")
    ocf = fund_data.get("operating_cash_flow")
    result.free_cash_flow = safe_round(fcf, 0)
    if is_valid(fcf) or is_valid(ocf):
        max_pts += 4.0
        fcf_val = float(fcf) if is_valid(fcf) else None
        ocf_val = float(ocf) if is_valid(ocf) else None
        if fcf_val is not None and fcf_val > 0 and (ocf_val is None or ocf_val > 0):
            score += 4.0
            reasons.append("✅ フリーキャッシュフロー黒字（現金創出力が健全）")
        elif ocf_val is not None and ocf_val > 0:
            score += 2.0
            reasons.append("⚠️ 営業CFは黒字だが投資負担でFCFがマイナス（成長投資中か要確認）")
        else:
            reasons.append("❌ キャッシュフローが赤字傾向（財務負担リスク）")

    # 1b. 有利子負債比率 D/Eレシオ (3点)
    dte = fund_data.get("debt_to_equity")
    result.debt_to_equity = safe_round(dte, 1)
    if is_valid(dte):
        max_pts += 3.0
        dte_val = float(dte)
        if dte_val <= 50:
            score += 3.0
            reasons.append(f"✅ D/Eレシオ {dte_val:.1f}%（低負債・好財務）")
        elif dte_val <= 120:
            score += 2.0
            reasons.append(f"✅ D/Eレシオ {dte_val:.1f}%（標準的な負債水準）")
        elif dte_val <= 200:
            score += 0.5
            reasons.append(f"⚠️ D/Eレシオ {dte_val:.1f}%（負債やや高め）")
        else:
            reasons.append(f"❌ D/Eレシオ {dte_val:.1f}%（高レバレッジ注意）")

    # 1c. 流動比率 Current Ratio (3点)
    cr = fund_data.get("current_ratio")
    result.current_ratio = safe_round(cr, 2)
    if is_valid(cr):
        max_pts += 3.0
        cr_val = float(cr)
        if cr_val >= 1.5:
            score += 3.0
            reasons.append(f"✅ 流動比率 {cr_val:.2f}倍（短期支払能力に余裕）")
        elif cr_val >= 1.1:
            score += 1.5
            reasons.append(f"✅ 流動比率 {cr_val:.2f}倍（安定水準）")
        else:
            reasons.append(f"⚠️ 流動比率 {cr_val:.2f}倍（手元流動性ややタイト）")

    # --- 2. 将来成長・稼ぐ力 (最大10点) ---
    # 2a. 売上高成長率 (4点)
    rev_g = fund_data.get("revenue_growth")
    result.revenue_growth = safe_round(rev_g, 1)
    if is_valid(rev_g):
        max_pts += 4.0
        rg = float(rev_g)
        if rg >= 10.0:
            score += 4.0
            reasons.append(f"✅ 売上高成長率 +{rg:.1f}%（事業拡大が順調）")
        elif rg >= 3.0:
            score += 2.5
            reasons.append(f"✅ 売上高成長率 +{rg:.1f}%（安定成長）")
        elif rg >= 0.0:
            score += 1.0
            reasons.append(f"・ 売上高成長率 +{rg:.1f}%（横ばい圏）")
        else:
            reasons.append(f"⚠️ 売上高成長率 {rg:.1f}%（減収傾向）")

    # 2b. 営業利益率 (3点)
    op_m = fund_data.get("operating_margin")
    result.operating_margin = safe_round(op_m, 1)
    if is_valid(op_m):
        max_pts += 3.0
        om = float(op_m)
        if om >= 15.0:
            score += 3.0
            reasons.append(f"✅ 営業利益率 {om:.1f}%（高い収益性・競争優位）")
        elif om >= 8.0:
            score += 2.0
            reasons.append(f"✅ 営業利益率 {om:.1f}%（健全な収益力）")
        elif om > 0.0:
            score += 1.0
            reasons.append(f"⚠️ 営業利益率 {om:.1f}%（薄利傾向）")
        else:
            reasons.append(f"❌ 営業利益率 {om:.1f}%（営業赤字）")

    # 2c. 今後の増益期待（Forward PER vs Trailing PER / 予想利益成長） (3点)
    t_pe = fund_data.get("trailing_per")
    f_pe = fund_data.get("forward_per")
    e_growth = fund_data.get("earnings_growth")
    result.forward_per = safe_round(f_pe, 1)
    result.earnings_growth = safe_round(e_growth, 1)
    result.analyst_upside_pct = safe_round(fund_data.get("analyst_upside_pct"), 1)

    has_forward_signal = (
        is_valid(f_pe) and is_valid(t_pe) and float(f_pe) > 0 and float(t_pe) > 0
    ) or is_valid(e_growth)
    if has_forward_signal:
        max_pts += 3.0
        improving_pe = (
            is_valid(f_pe) and is_valid(t_pe) and float(f_pe) > 0 and float(t_pe) > 0 and float(f_pe) < float(t_pe) * 0.95
        )
        strong_eg = is_valid(e_growth) and float(e_growth) >= 8.0
        mild_eg = is_valid(e_growth) and float(e_growth) >= 0.0
        if improving_pe and (not is_valid(e_growth) or float(e_growth) >= 0):
            score += 3.0
            reasons.append("✅ 予想PER改善（来期増益・成長期待）")
        elif strong_eg:
            score += 2.5
            reasons.append(f"✅ 直近利益成長 +{float(e_growth):.1f}%（収益モメンタム良好）")
        elif mild_eg:
            score += 1.5
            reasons.append("・ 利益見通しは安定推移")
        else:
            reasons.append("⚠️ 来期PER上昇または減益見通し（成長鈍化注意）")

    if result.analyst_upside_pct is not None and result.analyst_upside_pct > 10.0:
        reasons.append(f"・ 参考: アナリスト目標株価乖離 +{result.analyst_upside_pct:.1f}%")

    if max_pts > 0:
        ratio = score / max_pts
        if ratio >= 0.72:
            result.future_outlook = "有望・財務健全"
        elif ratio >= 0.48:
            result.future_outlook = "安定・標準"
        else:
            result.future_outlook = "慎重（成長・財務に課題）"

    return round(score, 1), max_pts


def score_fundamental(
    fund_data: Dict[str, Any],
    data_source: str,
    jp_stock: bool = False,
    trade_style: str = "swing",
) -> FundamentalResult:
    result = FundamentalResult(data_source=data_source)
    reasons: list[str] = []
    growth_score = 0.0
    val_score = 0.0
    data_missing = 0.0

    # --- 1. 過去の営業利益成長率 (0-20点) ---
    growth = fund_data.get("op_income_growth_avg")
    result.op_income_growth_avg = safe_round(growth, 1)
    if is_valid(growth):
        g_val = float(growth)
        if g_val >= 15:
            growth_score = 20.0
            reasons.append(f"✅ 営業利益成長率 {g_val:.1f}%（優秀）")
        elif g_val >= 10:
            growth_score = 15.0
            reasons.append(f"✅ 営業利益成長率 {g_val:.1f}%（良好）")
        elif g_val >= 5:
            growth_score = 10.0
            reasons.append(f"⚠️ 営業利益成長率 {g_val:.1f}%（普通）")
        elif g_val >= 0:
            growth_score = 5.0
            reasons.append(f"⚠️ 営業利益成長率 {g_val:.1f}%（低成長）")
        else:
            reasons.append(f"❌ 営業利益成長率 {g_val:.1f}%（減益）")
    else:
        data_missing += 20.0
        reasons.append("・ 営業利益成長データなし（スコア対象外）")

    # --- 2. バリュエーション & 収益性 (0-20点: PER 7 + PBR 6 + ROE 7) ---
    per = fund_data.get("per")
    pbr = fund_data.get("pbr")
    roe = fund_data.get("roe")
    result.per = safe_round(per, 1)
    result.pbr = safe_round(pbr, 2)
    result.roe = safe_round(roe, 1)

    if is_valid(per):
        per_val = float(per)
        if per_val <= 0:
            reasons.append(f"❌ PER {per_val:.1f}倍（赤字または異常値）")
        elif per_val <= 12:
            val_score += 7.0
            reasons.append(f"✅ PER {per_val:.1f}倍（割安）")
        elif per_val <= 15:
            val_score += 5.0
            reasons.append(f"✅ PER {per_val:.1f}倍（適正）")
        elif per_val <= 22:
            val_score += 2.5
            reasons.append(f"⚠️ PER {per_val:.1f}倍（やや高め）")
        else:
            reasons.append(f"❌ PER {per_val:.1f}倍（割高）")
    else:
        data_missing += 7.0
        reasons.append("・ PERデータなし（スコア対象外）")

    if is_valid(pbr):
        pbr_val = float(pbr)
        if pbr_val < 1.0 and jp_stock:
            val_score += 6.0
            reasons.append(f"✅ PBR {pbr_val:.2f}倍（東証改革テーマ・PBR1倍割れ）")
        elif pbr_val <= 1.2:
            val_score += 5.0
            reasons.append(f"✅ PBR {pbr_val:.2f}倍（割安）")
        elif pbr_val <= 2.2:
            val_score += 2.5
            reasons.append(f"⚠️ PBR {pbr_val:.2f}倍（普通）")
        else:
            reasons.append(f"❌ PBR {pbr_val:.2f}倍（割高）")
    else:
        data_missing += 6.0
        reasons.append("・ PBRデータなし（スコア対象外）")

    if is_valid(roe):
        roe_val = float(roe)
        if roe_val > 15:
            val_score += 7.0
            reasons.append(f"✅ ROE {roe_val:.1f}%（超高収益）")
        elif roe_val >= 10:
            val_score += 5.0
            reasons.append(f"✅ ROE {roe_val:.1f}%（高収益）")
        elif roe_val >= 8:
            val_score += 3.0
            reasons.append(f"✅ ROE {roe_val:.1f}%（良好）")
        elif roe_val >= 5:
            val_score += 1.0
            reasons.append(f"⚠️ ROE {roe_val:.1f}%（普通）")
        else:
            reasons.append(f"❌ ROE {roe_val:.1f}%（低収益）")
    else:
        data_missing += 7.0
        reasons.append("・ ROEデータなし（スコア対象外）")

    # --- 3. 将来性・財務健全性 (長期保有ではスコア統合、スイングでは参考計測) ---
    future_score, future_max = _score_future_health(fund_data, result, reasons)

    base_max = max(0.0, 40.0 - data_missing)
    if trade_style == "long_hold":
        total_max = base_max + future_max
        sub_total = growth_score + val_score + future_score
    else:
        total_max = base_max
        sub_total = growth_score + val_score

    result.growth_score = round(growth_score, 1)
    result.valuation_score = round(val_score, 1)
    result.future_score = round(future_score, 1)
    result.max_score = round(total_max, 1)
    result.sub_total = round(clamp(sub_total, 0.0, result.max_score), 1)
    result.reasons = reasons
    return result
