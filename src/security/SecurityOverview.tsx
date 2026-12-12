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
        <strong>{assessment.title}</strong>
      </div>
      {assessment.advice && <p>{assessment.advice}</p>}
    </div>
  );
}
