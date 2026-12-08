import json
import logging
import re
from typing import Any, Dict, Optional

from models import QualitativeResult
from services.analysis.utils import clamp

logger = logging.getLogger(__name__)

_NEG_KEYWORDS = [
    "不祥事", "下方修正", "赤字", "倒産", "減配", "無配", "悪化", "疑惑",
    "特設注意", "告発", "不適切", "scandal", "fraud", "bankruptcy",
    "downgrade", "warning", "recall", "investigation", "dividend cut", "deficit",
]

_POS_KEYWORDS = [
    "増益", "上方修正", "最高益", "好決算", "増配", "最高配", "株主還元",
    "自社株買い", "復配", "向上", "強気", "業務提携", "資本提携", "新製品",
    "承認", "受注", "growth", "upgrade", "record", "beat", "strong",
    "dividend increase", "dividend hike", "raises dividend", "buyback", "shareholder return", "partnership", "approved",
]


def _evaluate_by_keywords(
    result: QualitativeResult,
    headlines: list[str],
    kw_base: float,
    kw_pos_bonus: float,
    kw_neg_penalty: float,
    max_score: float,
    fallback_notice: Optional[str] = None,
) -> None:
    hits_neg = [kw for kw in _NEG_KEYWORDS if any(kw.lower() in h.lower() for h in headlines)]
    hits_pos = [kw for kw in _POS_KEYWORDS if any(kw.lower() in h.lower() for h in headlines)]

    neg_count = sum(1 for h in headlines for kw in _NEG_KEYWORDS if kw.lower() in h.lower())
    pos_count = sum(1 for h in headlines for kw in _POS_KEYWORDS if kw.lower() in h.lower())

    prefix = f"{fallback_notice}: " if fallback_notice else ""

    if neg_count > pos_count:
        result.score = clamp(kw_base - neg_count * kw_neg_penalty, 0.0, max_score)
        result.sentiment = "negative"
        kw_str = ", ".join(sorted(set(hits_neg)))
        result.reasons.append(f"❌ {prefix}ネガティブワード検知: {kw_str}（{neg_count}件）")
    elif pos_count > 0:
        result.score = clamp(kw_base + pos_count * kw_pos_bonus, 0.0, max_score)
        result.sentiment = "positive"
        kw_str = ", ".join(sorted(set(hits_pos)))
        result.reasons.append(f"✅ {prefix}ポジティブワード検知: {kw_str}（{pos_count}件）")
    else:
        result.score = kw_base
        result.sentiment = "neutral"
        result.reasons.append(f"・ {prefix}中立的なニュース（特筆すべきキーワードなし）")

    result.news_analyzed = True


def _apply_news_count_modifier(res: QualitativeResult, news_count_24h: int) -> None:
    if news_count_24h >= 4:
        res.score = min(res.max_score, res.score + 4.0)
        res.reasons.append(f"✅ 直近24時間のニュース急増（{news_count_24h}件・注目度上昇）")
    elif news_count_24h >= 2:
        res.score = min(res.max_score, res.score + 2.0)
        res.reasons.append(f"✅ 直近24時間のアクティブな情報発信（{news_count_24h}件）")


def _build_prompt(trade_style: str, text_headlines: str) -> str:
    if trade_style == "day":
        return f"""以下の株式ニュース見出しを分析し、「今日〜明日の短期的な値動き・ボラティリティへの影響（デイトレード視点）」を基準に感情スコアを0〜10の整数で返してください。
0=急落リスク（不祥事・致命的な悪材料）、5=中立、10=急騰期待の強い材料（サプライズ決算・重要受注など）

ヘッドライン:
{text_headlines}

以下のJSON形式のみで回答してください:
{{"score": <0-10の整数>, "sentiment": "<positive/neutral/negative>", "reason": "<50字以内の日本語で根拠>"}}"""

    if trade_style == "long_hold":
        return f"""以下の株式ニュース見出しを分析し、「長期保有・将来性重視の投資家視点（事業の持続成長力・競争優位性・配当持続性・中長期リスク）」を基準にスコアを0〜10の整数で返してください。
0=将来性・信頼性に重大な懸念（不祥事・大幅減配・構造的衰退）、5=中立、10=中長期の成長・競争力強化や継続的な株主還元が期待できる内容

ヘッドライン:
{text_headlines}

以下のJSON形式のみで回答してください:
{{"score": <0-10の整数>, "sentiment": "<positive/neutral/negative>", "reason": "<50字以内の日本語で将来性・安定性の根拠>"}}"""

    return f"""以下の株式ニュース見出しを分析し、中長期的な投資家視点での感情スコアを0〜10の整数で返してください。
0=非常にネガティブ（不祥事・業績悪化など）、5=中立、10=非常にポジティブ（増益・上方修正・大型提携など）

ヘッドライン:
{text_headlines}

以下のJSON形式のみで回答してください:
{{"score": <0-10の整数>, "sentiment": "<positive/neutral/negative>", "reason": "<50字以内の日本語で根拠>"}}"""


def score_qualitative(
    fund_data: Dict[str, Any], gemini_api_key: Optional[str], trade_style: str
) -> QualitativeResult:
    result = QualitativeResult()
    headlines = [h for h in fund_data.get("news_headlines", []) if h]
    news_count_24h = int(fund_data.get("news_count_24h", 0) or 0)

    if not headlines:
        result.score = 0.0
        result.max_score = 0
        result.data_source = "なし"
        result.reasons.append("・ ニュースデータなし（スコア対象外）")
        return result

    if trade_style == "day":
        max_score, ai_multiplier, kw_base, kw_neg_penalty, kw_pos_bonus = 40.0, 4.0, 20.0, 6.0, 5.0
    elif trade_style == "long_hold":
        max_score, ai_multiplier, kw_base, kw_neg_penalty, kw_pos_bonus = 15.0, 1.5, 8.0, 2.0, 1.5
    else:
        max_score, ai_multiplier, kw_base, kw_neg_penalty, kw_pos_bonus = 20.0, 2.0, 10.0, 3.0, 1.5

    result.max_score = max_score

    if not gemini_api_key:
        result.data_source = "キーワード"
        _evaluate_by_keywords(result, headlines, kw_base, kw_pos_bonus, kw_neg_penalty, max_score)
        result.reasons.append("・ Gemini APIキーを設定するとAIによる事業展望・定性分析が利用できます")
        _apply_news_count_modifier(result, news_count_24h)
        return result

    result.data_source = "Gemini AI"
    try:
        from google import genai

        client = genai.Client(api_key=gemini_api_key)
        text_headlines = "\n".join(f"- {h}" for h in headlines)
        prompt = _build_prompt(trade_style, text_headlines)

        resp = client.models.generate_content(
            model="gemini-3-flash-preview",
            contents=prompt,
        )
        m = re.search(r"\{.*\}", resp.text or "", re.DOTALL)
        if m:
            parsed = json.loads(m.group())
            ai_score = max(0, min(10, int(parsed.get("score", 5))))
            result.score = round(ai_score * ai_multiplier, 1)
            sentiment = str(parsed.get("sentiment", "neutral")).lower()
            result.sentiment = sentiment if sentiment in {"positive", "neutral", "negative"} else "neutral"
            # 外部ニュース由来の応答のため長さを制限して表示する
            reason_text = str(parsed.get("reason", "")).strip()[:120]
            result.reasons.append(f"✅ Gemini AI解析: {reason_text}")
            result.news_analyzed = True
        else:
            result.data_source = "簡易キーワード判定"
            _evaluate_by_keywords(
                result,
                headlines,
                kw_base,
                kw_pos_bonus,
                kw_neg_penalty,
                max_score,
                fallback_notice="AI応答形式不正のためキーワード判定",
            )
    except Exception as exc:
        logger.error("Error in score_qualitative (Gemini API): %s", type(exc).__name__)
        result.data_source = "簡易キーワード判定"
        _evaluate_by_keywords(
            result,
            headlines,
            kw_base,
            kw_pos_bonus,
            kw_neg_penalty,
            max_score,
            fallback_notice="AI接続制限のためキーワード判定",
        )

    _apply_news_count_modifier(result, news_count_24h)
    result.score = round(clamp(result.score, 0.0, result.max_score), 1)
    return result
