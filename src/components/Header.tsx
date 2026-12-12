import {
  Activity,
  Server,
  LogIn,
  Menu,
  X,
  Clock,
  BarChart3,
  Settings as SettingsIcon,
  ExternalLink,
  LogOut,
  UserX,
  ShieldCheck,
  Eye,
  Briefcase,
  SlidersHorizontal,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { AppSettings, AppView, User } from '../types';

/** ログインユーザー向けの画面（表示順） */
const MEMBER_VIEWS: { view: AppView; label: string; icon: LucideIcon }[] = [
  { view: 'history', label: '判定履歴・答え合わせ', icon: Clock },
  { view: 'watchlist', label: 'ウォッチリスト', icon: Eye },
  { view: 'portfolio', label: '保有銘柄', icon: Briefcase },
];

interface HeaderProps {
  backendOnline: boolean | null;
  settings: AppSettings;
  user: User | null;
  view: AppView;
  isMenuOpen: boolean;
  onToggleMenu: () => void;
  onCloseMenu: () => void;
  onNavigate: (view: AppView) => void;
  onOpenAuth: () => void;
  onOpenSettings: () => void;
  onOpenSecurity: () => void;
  onOpenPreferences: () => void;
  onLogout: () => void;
  onRequestWithdraw: () => void;
}

export function Header({
  backendOnline,
  settings,
  user,
  view,
  isMenuOpen,
  onToggleMenu,
  onCloseMenu,
  onNavigate,
  onOpenAuth,
  onOpenSettings,
  onOpenSecurity,
  onOpenPreferences,
  onLogout,
  onRequestWithdraw,
}: HeaderProps) {
  const apiStatusLabel =
    backendOnline === true
      ? settings.jquantsRefreshToken && settings.geminiApiKey
        ? 'J-Quants + Gemini'
        : settings.jquantsRefreshToken
          ? 'J-Quants'
          : settings.geminiApiKey
            ? 'Gemini'
            : '基本モード'
      : backendOnline === false
        ? 'サーバー未接続'
        : '接続確認中';

  return (
    <header className="header glass-panel animate-slide-in">
      <div className="header-bar">
        <div className="header-title" onClick={() => onNavigate('home')} role="button" tabIndex={0}>
          <Activity className="logo-icon" />
          <div className="header-brand">
            <span>TradeAlgo Pro</span>
            <span className="header-subtitle">AI 株式多層分析</span>
          </div>
        </div>

        <div className="header-right">
          <div
            className={`backend-badge ${backendOnline === true ? 'online' : backendOnline === false ? 'offline' : 'checking'}`}
            title="API接続・設定ステータス"
          >
            <Server size={13} />
            <span>{apiStatusLabel}</span>
          </div>

          {user ? (
            <span className="user-name">{user.username}</span>
          ) : (
            <button type="button" className="button small" onClick={onOpenAuth}>
              <LogIn size={15} />
              <span>ログイン</span>
            </button>
          )}

          <button
            type="button"
            className="button secondary icon-only"
            onClick={onToggleMenu}
            aria-label="メニュー"
            aria-expanded={isMenuOpen}
          >
            {isMenuOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </div>

      {isMenuOpen && (
        <div className="menu-push">
          <div className="menu-items-grid">
            {view !== 'home' && (
              <button
                type="button"
                className="menu-item"
                onClick={() => {
                  onNavigate('home');
                  onCloseMenu();
                }}
              >
                <BarChart3 size={18} />
                <span>分析画面へ戻る</span>
              </button>
            )}
            {user &&
              MEMBER_VIEWS.map(({ view: target, label, icon: Icon }) => (
                <button
                  key={target}
                  type="button"
                  className={`menu-item ${view === target ? 'active' : ''}`}
                  onClick={() => {
                    onNavigate(target);
                    onCloseMenu();
                  }}
                >
                  <Icon size={18} />
                  <span>{label}</span>
                </button>
              ))}
            {user && (
              <button
                type="button"
                className="menu-item"
                onClick={() => {
                  onOpenSecurity();
                  onCloseMenu();
                }}
              >
                <ShieldCheck size={18} />
                <span>セキュリティ設定</span>
              </button>
            )}
            {user && (
              <button
                type="button"
                className="menu-item"
                onClick={() => {
                  onOpenPreferences();
                  onCloseMenu();
                }}
              >
                <SlidersHorizontal size={18} />
                <span>マイスコア設定</span>
              </button>
            )}

            <button
              type="button"
              className="menu-item"
              onClick={() => {
                onOpenSettings();
                onCloseMenu();
              }}
            >
              <SettingsIcon size={18} />
              <span>APIキー設定</span>
            </button>

            <button
              type="button"
              className="menu-item"
              onClick={() => {
                window.open('https://yuyta.github.io/stock-trading-tool-user-guide/', '_blank', 'noopener,noreferrer');
                onCloseMenu();
              }}
            >
              <ExternalLink size={18} />
              <span>ユーザーマニュアル</span>
            </button>

            {user && (
              <>
                <button
                  type="button"
                  className="menu-item danger"
                  onClick={() => {
                    onLogout();
                    onCloseMenu();
                  }}
                >
                  <LogOut size={18} />
                  <span>ログアウト</span>
                </button>

                <button
                  type="button"
                  className="menu-item danger"
                  onClick={() => {
                    onCloseMenu();
                    onRequestWithdraw();
                  }}
                >
                  <UserX size={18} />
                  <span>退会する</span>
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
