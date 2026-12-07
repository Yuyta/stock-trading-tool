import logging
import re
from typing import Optional

_SENSITIVE_PATTERNS = [
    # Gemini API keys (AIza...)
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_GEMINI_KEY]"),
    # Bearer tokens
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
    # Query parameters / key=value secrets
    (
        re.compile(r"((?:refreshtoken|refresh_token|api_key|apikey|token|password|secret)=)([^&\s'\"]+)", re.IGNORECASE),
        r"\1[REDACTED]",
    ),
]


def sanitize_log_text(text: str) -> str:
    """ログメッセージや例外文字列から機密情報のパターンをマスクする。"""
    if not text:
        return text
    sanitized = text
    for pattern, replacement in _SENSITIVE_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class SensitiveDataFilter(logging.Filter):
    """すべてのログ出力に対して機密情報マスキングを適用するフィルタ。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_log_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: sanitize_log_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_log_text(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


audit_logger = logging.getLogger("stock-analyzer.audit")


def configure_logging() -> logging.Logger:
    """アプリケーション共通のロガーと機密マスキングフィルタを設定する。"""
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            handlers=[logging.StreamHandler()],
        )

    sensitive_filter = SensitiveDataFilter()
    for handler in root_logger.handlers:
        if not any(isinstance(f, SensitiveDataFilter) for f in handler.filters):
            handler.addFilter(sensitive_filter)

    app_logger = logging.getLogger("stock-analyzer")
    return app_logger


def log_audit_event(
    event: str,
    *,
    outcome: str = "success",
    client_ip: Optional[str] = None,
    user_id: Optional[str] = None,
    username: Optional[str] = None,
    detail: Optional[str] = None,
) -> None:
    """セキュリティ監査イベントを統一フォーマットで記録する。"""
    safe_detail = sanitize_log_text(detail) if detail else ""
    parts = [
        f"event={event}",
        f"outcome={outcome}",
        f"ip={client_ip or 'unknown'}",
    ]
    if user_id:
        parts.append(f"user_id={user_id}")
    if username:
        parts.append(f"username={username}")
    if safe_detail:
        parts.append(f"detail={safe_detail}")
    audit_logger.info("AUDIT %s", " ".join(parts))
