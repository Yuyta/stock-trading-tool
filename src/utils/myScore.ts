import { AnalysisResult, LayerWeights, UserPreferences } from '../types';

export const DEFAULT_PREFERENCES: UserPreferences = {
  default_trade_style: null,
  my_score_enabled: false,
  layer_weights: { fundamental: 1, technical: 1, qualitative: 1, income: 1, accumulation: 1 },
  buy_threshold: 60,
};

export const LAYER_LABELS: Record<keyof LayerWeights, string> = {
  fundamental: 'ファンダメンタル',
  technical: 'テクニカル',
  qualitative: 'ニュース',
  income: '配当・インカム',
  accumulation: '先回り検知',
};

/** 分析結果のレイヤー別スコア [得点, 満点] */
function layerScores(result: AnalysisResult): Record<keyof LayerWeights, [number, number] | null> {
  const pair = (score?: number | null, max?: number | null): [number, number] | null =>
    score != null && max != null && max > 0 ? [score, max] : null;
  return {
    fundamental: pair(result.fundamental?.sub_total, result.fundamental?.max_score),
    technical: pair(result.technical?.score, result.technical?.max_score),
    qualitative: pair(result.qualitative?.score, result.qualitative?.max_score),
    income: pair(result.income?.score, result.income?.max_score),
    accumulation: pair(result.accumulation?.score, result.accumulation?.max_score),
  };
}

/**
 * マイスコア（0〜100）。重み付きの得点合計 ÷ 重み付きの満点合計。
 * サーバー側（services/preferences.py の my_score）と同じ計算式。
 */
export function computeMyScore(result: AnalysisResult, weights: LayerWeights): number | null {
  const scores = layerScores(result);
  let earned = 0;
  let possible = 0;
  (Object.keys(weights) as (keyof LayerWeights)[]).forEach((key) => {
    const weight = weights[key];
    const entry = scores[key];
    if (!weight || !entry) return;
    const [score, max] = entry;
    earned += weight * Math.max(0, Math.min(score, max));
    possible += weight * max;
  });
  if (possible <= 0) return null;
  return Math.round((earned / possible) * 1000) / 10;
}
