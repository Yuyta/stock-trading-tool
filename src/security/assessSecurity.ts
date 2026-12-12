import { SecurityStatus } from '../api/security';

type Level = 'best' | 'strong' | 'weak';

interface Assessment {
  level: Level;
  title: string;
  /** 次にやるとよいこと（1行）。十分安全な場合は null */
  advice: string | null;
}

/** 現在のログイン方法の組み合わせを評価する（複数端末での使い方に応じたおすすめを出すため） */
export function assessSecurity(status: SecurityStatus): Assessment {
  const hasPasskey = status.passkey_count > 0;
  if (!status.password_login_enabled) {
    return { level: 'best', title: 'パスキー専用（最も安全）', advice: null };
  }
  if (status.totp_enabled && hasPasskey) {
    return { level: 'strong', title: 'パスキー ＋ パスワード（二要素認証つき）', advice: null };
  }
  if (status.totp_enabled) {
    return {
      level: 'strong',
      title: 'パスワード ＋ 二要素認証',
      advice: 'パスキー対応の端末ではパスキーの追加がおすすめです。',
    };
  }
  if (hasPasskey) {
    return {
      level: 'weak',
      title: 'パスキー ＋ パスワード（二要素認証なし）',
      advice: 'パスワードだけの端末があれば二要素認証を、なければパスワードログインの無効化がおすすめです。',
    };
  }
  return {
    level: 'weak',
    title: 'パスワードのみ',
    advice: 'パスキーの追加か、二要素認証の設定がおすすめです。',
  };
}
