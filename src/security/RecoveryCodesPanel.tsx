import { useState } from 'react';
import { AlertTriangle, Check, Copy, Download } from 'lucide-react';

interface RecoveryCodesPanelProps {
  codes: string[];
  username: string;
  reason: string;
  onDone: () => void;
}

/** 発行直後のリカバリーコードを1回だけ表示する（サーバーにはハッシュしか残らない） */
export function RecoveryCodesPanel({ codes, username, reason, onDone }: RecoveryCodesPanelProps) {
  const [copied, setCopied] = useState(false);
  const text = [
    `TradeAlgo Pro リカバリーコード（${username}）`,
    `発行日時: ${new Date().toLocaleString('ja-JP')}`,
    '各コードは1回だけ使えます。',
    '',
    ...codes,
  ].join('\n');

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const handleDownload = () => {
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `tradealgo-recovery-codes-${username}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="recovery-codes-panel">
      <div className="alert-box warning">
        <AlertTriangle size={16} />
        <span>
          {reason}
          <br />
          このコードは<strong>今だけ表示</strong>されます。パスワードマネージャーや印刷した紙など、端末とは別の安全な場所に保存してください。
        </span>
      </div>

      <ol className="recovery-codes-list" aria-label="リカバリーコード">
        {codes.map((code) => (
          <li key={code}>
            <code>{code}</code>
          </li>
        ))}
      </ol>

      <div className="recovery-codes-actions">
        <button type="button" className="button secondary" onClick={handleCopy}>
          {copied ? <Check size={16} /> : <Copy size={16} />} {copied ? 'コピーしました' : 'コピー'}
        </button>
        <button type="button" className="button secondary" onClick={handleDownload}>
          <Download size={16} /> テキストで保存
        </button>
        <button type="button" className="button" onClick={onDone}>
          保存しました
        </button>
      </div>
    </div>
  );
}
