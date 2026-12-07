from typing import Any, Dict
from models import IncomeResult
from services.analysis.utils import clamp, is_valid, safe_round


def score_income(fund_data: Dict[str, Any], jp_stock: bool) -> IncomeResult:
    result = IncomeResult()
    if not fund_data:
        result.data_source = "なし"
        result.max_score = 0
        result.reasons.append("・ 財務データが取得できないためインカム評価をスキップします")
        return result

    score = 0.0
    data_missing = 0.0
    reasons: list[str] = []

    # --- 1. 配当利回り評価 (15点: 利回り10 + 5年平均比較5) ---
    dy = fund_data.get("dividend_yield")
    result.dividend_yield = safe_round(dy, 2)
    if is_valid(dy):
        dy_val = float(dy)
        threshold = 3.5 if jp_stock else 3.0
        warning_limit = 6.5 if jp_stock else 5.5

        if dy_val >= warning_limit:
            score += 4.0
            reasons.append(f"⚠️ 超高利回り {dy_val:.2f}%（利回り罠・減配リスクに注意）")
        elif dy_val >= threshold:
            score += 10.0
            reasons.append(f"✅ 高配当利回り {dy_val:.2f}%")
        elif dy_val >= 1.5:
            score += 5.0
            reasons.append(f"✅ 安定配当 {dy_val:.2f}%")
        else:
            reasons.append(f"・ 低利回り {dy_val:.2f}%")

        avg_5y = fund_data.get("five_year_avg_yield")
        result.five_year_avg_yield = safe_round(avg_5y, 2)
        if is_valid(avg_5y):
            avg_val = float(avg_5y)
            if dy_val > avg_val + 0.5:
                score += 5.0
                reasons.append(f"✅ 過去5年平均({avg_val:.2f}%)より利回りが高く割安水準")
            elif dy_val >= avg_val * 0.9:
                score += 2.5
                reasons.append(f"・ 過去5年平均({avg_val:.2f}%)と同等水準")
        else:
            data_missing += 5.0
    else:
        data_missing += 15.0
        reasons.append("・ 配当データなし")

    # --- 2. 配当性向評価 (10点) ---
    payout = fund_data.get("payout_ratio")
    result.payout_ratio = safe_round(payout, 1)
    if is_valid(payout):
        po_val = float(payout)
        if 15 <= po_val <= 60:
            score += 10.0
            reasons.append(f"✅ 配当性向 {po_val:.0f}%（無理のない健全な還元）")
        elif 0 < po_val < 15:
            score += 6.0
            reasons.append(f"✅ 配当性向 {po_val:.0f}%（将来の増配余地が大きい）")
        elif 60 < po_val <= 75:
            score += 4.0
            reasons.append(f"⚠️ 配当性向 {po_val:.0f}%（やや高め）")
        else:
            score -= 5.0
            reasons.append(f"❌ 配当性向 {po_val:.0f}%（減配リスク大）")
    else:
        data_missing += 10.0

    # --- 3. グレアム指数 (5点) ---
    per = fund_data.get("per")
    pbr = fund_data.get("pbr")
    if is_valid(per) and is_valid(pbr) and float(per) > 0 and float(pbr) > 0:
        graham = float(per) * float(pbr)
        result.graham_number = safe_round(graham, 2)
        threshold = 30.0 if jp_stock else 22.5
        if graham < threshold:
            score += 5.0
            reasons.append(f"✅ グレアム指数 {graham:.2f}（割安基準クリア）")
    else:
        data_missing += 5.0

    # --- 4. 配当持続性: FCF配当カバー率 (5点) ---
    fcf_cov = fund_data.get("fcf_dividend_coverage")
    result.fcf_dividend_coverage = safe_round(fcf_cov, 2)
    if is_valid(fcf_cov):
        cov_val = float(fcf_cov)
        if cov_val >= 1.5:
            score += 5.0
            reasons.append(f"✅ FCF配当カバー率 {cov_val:.2f}倍（現金収入に十分な余裕）")
        elif cov_val >= 1.0:
            score += 3.0
            reasons.append(f"✅ FCF配当カバー率 {cov_val:.2f}倍（FCF内で配当をカバー）")
        else:
            score -= 3.0
            reasons.append(f"❌ FCF配当カバー率 {cov_val:.2f}倍（FCF不足・タコ足配当注意）")
    else:
        data_missing += 5.0

    # --- 5. 配当持続性: 連続維持/増配実績 (5点) ---
    streak = fund_data.get("dividend_streak_years")
    cut_recent = fund_data.get("dividend_cut_recent")
    result.dividend_streak_years = int(streak) if streak is not None else None
    result.dividend_cut_recent = cut_recent
    if streak is not None or cut_recent is not None:
        if cut_recent:
            score -= 4.0
            reasons.append("❌ 直近の配当推移で減配傾向を確認")
        elif streak is not None and streak >= 3:
            score += 5.0
            reasons.append(f"✅ 直近{streak}年連続で減配なし（安定した株主還元実績）")
        elif streak is not None and streak >= 1:
            score += 3.0
            reasons.append(f"✅ 配当維持・増配傾向（直近{streak}年）")
    else:
        data_missing += 5.0

    result.max_score = max(0.0, 40.0 - data_missing)
    result.score = round(clamp(score, 0.0, result.max_score), 1)
    result.reasons = reasons
    return result
