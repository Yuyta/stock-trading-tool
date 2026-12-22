import { useEffect, useState } from 'react';
import { Briefcase, X } from 'lucide-react';
import { Holding } from '../types';

export interface HoldingFormValues {
  symbol: string;
  quantity: number;
  avg_cost: number;
  acquired_on: string | null;
  note: string | null;
}

interface HoldingFormModalProps {
  holding?: Holding | null;
  isBusy?: boolean;
  onSave: (values: HoldingFormValues) => void;
  onCancel: () => void;
}

/** 保有銘柄の追加・編集ダイアログ（編集時は銘柄コードを変えられない） */
export function HoldingFormModal({ holding, isBusy = false, onSave, onCancel }: HoldingFormModalProps) {
  const [symbol, setSymbol] = useState(holding?.symbol ?? '');
  const [quantity, setQuantity] = useState(holding ? String(holding.quantity) : '');
  const [avgCost, setAvgCost] = useState(holding ? String(holding.avg_cost) : '');
  const [acquiredOn, setAcquiredOn] = useState(holding?.acquired_on ?? '');
  const [note, setNote] = useState(holding?.note ?? '');

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isBusy) onCancel();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [isBusy, onCancel]);

  const qty = Number(quantity);
  const cost = Number(avgCost);
  const today = new Date().toISOString().slice(0, 10);
  const error =
    !symbol.trim()
      ? '銘柄コードを入力してください'
      : !(qty > 0)
        ? '株数は0より大きい数値にしてください'
        : !(cost > 0)
          ? '取得単価は0より大きい数値にしてください'
          : acquiredOn && acquiredOn > today
            ? '取得日に未来の日付は指定できません'
            : null;

  return (
    <div className="modal-overlay" onClick={() => !isBusy && onCancel()}>
      <div className="modal-panel glass-panel animate-slide-in" role="dialog" aria-label="保有銘柄の登録" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <Briefcase size={20} style={{ color: 'var(--accent-primary)' }} />
            <span>{holding ? `${holding.symbol} を編集` : '保有銘柄を追加'}</span>
          </div>
          <button type="button" className="icon-btn" onClick={onCancel} disabled={isBusy} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (error) return;
            onSave({
              symbol: symbol.trim().toUpperCase(),
              quantity: qty,
              avg_cost: cost,
              acquired_on: acquiredOn || null,
              note: note.trim() || null,
            });
          }}
        >
          <div className="modal-body holding-form">
            <label className="input-label" htmlFor="holding-symbol">銘柄コード</label>
            <input id="holding-symbol" className="input" value={symbol} maxLength={15} disabled={!!holding}
              onChange={(e) => setSymbol(e.target.value)} placeholder="例: 7203.T, AAPL" />
            <div className="holding-form-row">
              <div>
                <label className="input-label" htmlFor="holding-quantity">株数</label>
                <input id="holding-quantity" className="input" type="number" min="0" step="any" inputMode="decimal"
                  value={quantity} onChange={(e) => setQuantity(e.target.value)} />
              </div>
              <div>
                <label className="input-label" htmlFor="holding-cost">取得単価（1株）</label>
                <input id="holding-cost" className="input" type="number" min="0" step="any" inputMode="decimal"
                  value={avgCost} onChange={(e) => setAvgCost(e.target.value)} />
              </div>
            </div>
            <small className="input-hint">
              {holding && (holding.split_factor ?? 1) !== 1
                ? '株式分割を反映した株数・単価を表示しています。証券会社の表示と違う場合は直してください。'
                : '株数・単価は、証券会社の画面にある今の値を入力してください。登録後の株式分割は自動で反映します。'}
            </small>
            <label className="input-label" htmlFor="holding-date">取得日（任意）</label>
            <input id="holding-date" className="input" type="date" max={today} value={acquiredOn}
              onChange={(e) => setAcquiredOn(e.target.value)} />
            <label className="input-label" htmlFor="holding-note">メモ（任意）</label>
            <input id="holding-note" className="input" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
            {error && (symbol || quantity || avgCost) && <div className="note-error">{error}</div>}
          </div>
          <div className="modal-footer">
            <button type="button" className="button secondary" onClick={onCancel} disabled={isBusy}>キャンセル</button>
            <button type="submit" className="button" disabled={isBusy || !!error}>{isBusy ? '保存中...' : '保存する'}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
