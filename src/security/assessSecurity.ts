import { SecurityStatus } from '../api/security';

type Level = 'best' | 'strong' | 'weak';

interface Assessment {
  level: Level;
  title: string;
  description: string;
}

/** 現在のログイン方法の組み合わせを評価する（複数端末での使い方に応じたおすすめを出すため） */
export function assessSecurity(status: SecurityStatus): Assessment {
  const hasPasskey = status.passkey_count > 0;
  if (!status.password_login_enabled) {
    return {
      level: 'best',
      title: 'パスキー専用（最も安全）',
      description:
        'パスワードではログインできないため、パスワードの漏えい・使い回し・偽サイトによる乗っ取りを受けません。端末をすべて失った場合はリカバリーコードでログインできます。',
    };
  }
  if (status.totp_enabled && hasPasskey) {
    return {
      level: 'strong',
      title: 'パスキー ＋ パスワード（二要素認証つき）',
      description:
        'パスキー対応の端末はパスキーで、それ以外の端末はパスワード＋認証アプリのコードでログインします。どの入口も二要素で守られています。',
    };
  }
  if (status.totp_enabled) {
    return {
      level: 'strong',
      title: 'パスワード ＋ 二要素認証',
      description: 'パスワードが漏れても、認証アプリのコードがなければログインできません。パスキー対応の端末ではパスキーを追加すると、さらに安全で手軽です。',
    };
  }
  if (hasPasskey) {
    return {
      level: 'weak',
      title: 'パスキー ＋ パスワード（二要素認証なし）',
      description:
        'パスキーを登録していても、パスワードだけでログインできる入口が残っています。アカウントの安全性はパスワードの強さで決まります。',
    };
  }
  return {
    level: 'weak',
    title: 'パスワードのみ',
    description: 'パスワードが漏れると、そのままログインされてしまいます。',
  };
}
