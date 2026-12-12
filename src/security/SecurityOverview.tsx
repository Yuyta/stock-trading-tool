import { CheckCircle2, ShieldAlert, ShieldCheck } from 'lucide-react';
import { SecurityStatus } from '../api/security';
import { assessSecurity } from './assessSecurity';

export function SecurityOverview({ status }: { status: SecurityStatus }) {
  const assessment = assessSecurity(status);
  const Icon = assessment.level === 'weak' ? ShieldAlert : assessment.level === 'best' ? ShieldCheck : CheckCircle2;

  return (
    <div className={`security-overview ${assessment.level}`}>
      <div className="security-overview-head">
        <Icon size={20} />
        <div>
          <span className="security-overview-label">現在のログイン方法</span>
          <strong>{assessment.title}</strong>
        </div>
      </div>
      <p>{assessment.description}</p>

      {assessment.level !== 'best' && (
        <div className="security-guide">
          <span className="security-guide-title">端末の使い方に合わせたおすすめ</span>
          <dl>
            <dt>すべての端末でパスキーを使える</dt>
            <dd>各端末で「パスキーを追加」し、「パスワードでのログインを無効にする」。</dd>
            <dt>パスワードでしかログインできない端末がある</dt>
            <dd>パスワードは残して「二要素認証（認証アプリ）」を設定。パスキー対応の端末はパスキーを併用。</dd>
          </dl>
        </div>
      )}
    </div>
  );
}
