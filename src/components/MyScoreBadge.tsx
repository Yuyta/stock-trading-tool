import { SlidersHorizontal } from 'lucide-react';
import { AnalysisResult, UserPreferences } from '../types';
import { computeMyScore } from '../utils/myScore';

interface MyScoreBadgeProps {
  result: AnalysisResult;
  preferences: UserPreferences;
  onEdit: () => void;
}

/** 自分の重みで換算したスコアと、基準を満たすかを表示する */
export function MyScoreBadge({ result, preferences, onEdit }: MyScoreBadgeProps) {
  const score = computeMyScore(result, preferences.layer_weights);
  const passed = score != null && score >= preferences.buy_threshold;
  return (
    <div className={`my-score-badge ${passed ? 'passed' : ''}`} aria-label="マイスコア">
      <SlidersHorizontal size={15} />
      <span className="my-score-label">マイスコア</span>
      <span className="my-score-value">{score == null ? '—' : `${score} / 100`}</span>
      <span className="my-score-rule">
        {score == null ? '計算できるレイヤーがありません' : passed ? `基準 ${preferences.buy_threshold} 点以上（買い候補）` : `基準 ${preferences.buy_threshold} 点未満`}
      </span>
      <button type="button" className="my-score-edit" onClick={onEdit}>重みを変更</button>
    </div>
  );
}
