type ReasonTone = 'good' | 'bad' | 'warn' | 'info';

const PREFIX_TONES: Array<[string, ReasonTone]> = [
  ['✅', 'good'],
  ['❌', 'bad'],
  ['⛔', 'bad'],
  ['⚠️', 'warn'],
  ['⚠', 'warn'],
  ['・', 'info'],
];

// 色の丸だけでは良し悪しが伝わらない支援技術向けのラベル
const TONE_LABELS: Record<ReasonTone, string> = {
  good: 'プラス要因:',
  bad: 'マイナス要因:',
  warn: '注意:',
  info: '参考:',
};

// API キー設定を促す案内文は分析結果ではないため、各レイヤーの根拠一覧には表示しない
const HIDDEN_PATTERNS = [/キーを設定すると/];

/** バックエンドの根拠文（先頭の絵文字で良し悪しを表す）を、表示用のトーンと本文に分解する。 */
function parseReason(raw: string): { tone: ReasonTone; text: string } {
  const trimmed = raw.trim();
  for (const [prefix, tone] of PREFIX_TONES) {
    if (trimmed.startsWith(prefix)) {
      return { tone, text: trimmed.slice(prefix.length).trim() };
    }
  }
  return { tone: 'info', text: trimmed };
}

interface ReasonListProps {
  reasons: string[];
  /** true の場合、「評価の根拠（N件）」として折りたたんで表示する（指標の表と内容が重なるレイヤー向け） */
  collapsed?: boolean;
}

export function ReasonList({ reasons, collapsed = false }: ReasonListProps) {
  const items = reasons
    .filter((r) => r && !HIDDEN_PATTERNS.some((p) => p.test(r)))
    .map(parseReason);
  if (items.length === 0) return null;

  if (!collapsed) return renderList(items);

  // マクロ（金利・為替など）による補正は指標の表に現れないため、折りたたまずに表示する
  const pinned = items.filter((item) => PINNED_PATTERN.test(item.text));
  const rest = items.filter((item) => !PINNED_PATTERN.test(item.text));
  const cautionCount = rest.filter((item) => item.tone === 'bad' || item.tone === 'warn').length;
  return (
    <>
      {pinned.length > 0 && renderList(pinned)}
      {rest.length > 0 && (
        <details className="reason-details">
          <summary>
            評価の根拠（{rest.length}件{cautionCount > 0 && `・うち注意 ${cautionCount}件`}）
          </summary>
          {renderList(rest)}
        </details>
      )}
    </>
  );
}

const PINNED_PATTERN = /^マクロ(影響|参考)/;

function renderList(items: Array<{ tone: ReasonTone; text: string }>) {
  return (
    <ul className="reason-list compact">
      {items.map((item, i) => (
        <li key={i}>
          <span className={`reason-dot ${item.tone}`} aria-hidden="true" />
          <span className="sr-only">{TONE_LABELS[item.tone]}</span>
          <span className={`reason-text ${item.tone}`}>{item.text}</span>
        </li>
      ))}
    </ul>
  );
}
