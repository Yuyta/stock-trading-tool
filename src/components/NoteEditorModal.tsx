import { useEffect, useState } from 'react';
import { NotebookPen, X } from 'lucide-react';
import { NOTE_MAX_LENGTH, parseTags, TAG_MAX_COUNT, TAG_MAX_LENGTH } from '../utils/tags';

interface NoteEditorModalProps {
  title: string;
  initialNote?: string | null;
  initialTags?: string[];
  isBusy?: boolean;
  onSave: (note: string, tags: string[]) => void;
  onCancel: () => void;
}

/** 履歴に付けるメモとタグの編集ダイアログ */
export function NoteEditorModal({ title, initialNote, initialTags = [], isBusy = false, onSave, onCancel }: NoteEditorModalProps) {
  const [note, setNote] = useState(initialNote ?? '');
  const [tagInput, setTagInput] = useState(initialTags.join(', '));

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isBusy) onCancel();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [isBusy, onCancel]);

  const tags = parseTags(tagInput);
  const tagError =
    tags.length > TAG_MAX_COUNT
      ? `タグは${TAG_MAX_COUNT}個までです`
      : tags.some((t) => t.length > TAG_MAX_LENGTH)
        ? `タグは${TAG_MAX_LENGTH}文字以内にしてください`
        : null;

  return (
    <div className="modal-overlay" onClick={() => !isBusy && onCancel()}>
      <div className="modal-panel glass-panel animate-slide-in" role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <NotebookPen size={20} style={{ color: 'var(--accent-primary)' }} />
            <span>{title}</span>
          </div>
          <button type="button" className="icon-btn" onClick={onCancel} disabled={isBusy} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!tagError) onSave(note.trim(), tags);
          }}
        >
          <div className="modal-body note-editor">
            <label className="input-label" htmlFor="note-text">メモ（なぜ買った・見送ったか など）</label>
            <textarea
              id="note-text"
              className="input note-textarea"
              value={note}
              maxLength={NOTE_MAX_LENGTH}
              rows={5}
              onChange={(e) => setNote(e.target.value)}
              placeholder="例: 決算前なので打診買い。75日線を割ったら損切り。"
            />
            <div className="note-counter">{note.length} / {NOTE_MAX_LENGTH}</div>

            <label className="input-label" htmlFor="note-tags">タグ（カンマ・スペース区切り）</label>
            <input
              id="note-tags"
              className="input"
              value={tagInput}
              onChange={(e) => setTagInput(e.target.value)}
              placeholder="例: 決算, 打診買い, 高配当"
            />
            {tags.length > 0 && (
              <div className="comparison-tags">
                {tags.map((t) => <span key={t} className="tag">#{t}</span>)}
              </div>
            )}
            {tagError && <div className="note-error">{tagError}</div>}
          </div>

          <div className="modal-footer">
            <button type="button" className="button secondary" onClick={onCancel} disabled={isBusy}>キャンセル</button>
            <button type="submit" className="button" disabled={isBusy || !!tagError}>
              {isBusy ? '保存中...' : '保存する'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
