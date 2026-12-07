import time
from collections import defaultdict
from threading import Lock
from typing import Dict, List, Tuple
from fastapi import Request

from config import TRUSTED_PROXY_COUNT


def get_client_ip(request: Request) -> str:
    """
    リバースプロキシ設定を考慮してクライアントIPを安全に取得する。
    TRUSTED_PROXY_COUNT == 0 の場合は X-Forwarded-For を無視し、スプーフィングを防ぐ。
    """
    direct_host = request.client.host if request.client and request.client.host else "unknown"
    if TRUSTED_PROXY_COUNT <= 0:
        return direct_host

    xff = request.headers.get("x-forwarded-for")
    if not xff:
        return direct_host

    ips = [ip.strip() for ip in xff.split(",") if ip.strip()]
    if not ips:
        return direct_host

    idx = max(0, len(ips) - TRUSTED_PROXY_COUNT)
    return ips[idx]


class SlidingWindowRateLimiter:
    """メモリリーク防止（定期掃除＋キー上限）を備えたインメモリ・レートリミッター。"""

    def __init__(self, max_keys: int = 10_000):
        self.max_keys = max_keys
        self._buckets: Dict[str, List[float]] = defaultdict(list)
        self._lock = Lock()
        self._last_cleanup = time.monotonic()

    def _cleanup_if_needed(self, now: float, max_window: float = 300.0) -> None:
        if now - self._last_cleanup < 60.0 and len(self._buckets) < self.max_keys:
            return
        stale_keys = [
            key
            for key, timestamps in self._buckets.items()
            if not timestamps or (now - timestamps[-1]) >= max_window
        ]
        for key in stale_keys:
            del self._buckets[key]

        # それでも上限超過時は最古のキーから削除してOOMを防ぐ
        if len(self._buckets) >= self.max_keys:
            overflow = len(self._buckets) - (self.max_keys // 2)
            sorted_keys = sorted(
                self._buckets.keys(),
                key=lambda k: self._buckets[k][-1] if self._buckets[k] else 0.0,
            )
            for key in sorted_keys[:overflow]:
                del self._buckets[key]
        self._last_cleanup = now

    def check_and_record(self, key: str, limit: int, window_seconds: int) -> Tuple[bool, int]:
        """
        レート制限をチェックし、許可する場合は記録する。
        Returns: (allowed, retry_after_seconds)
        """
        now = time.monotonic()
        with self._lock:
            self._cleanup_if_needed(now)
            timestamps = [t for t in self._buckets.get(key, []) if now - t < window_seconds]
            if len(timestamps) >= limit:
                oldest = timestamps[0]
                retry_after = max(1, int(window_seconds - (now - oldest)) + 1)
                self._buckets[key] = timestamps
                return False, retry_after

            timestamps.append(now)
            self._buckets[key] = timestamps
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class LoginBruteForceGuard:
    """アカウント単位の連続ログイン失敗に対するロックアウト保護。"""

    def __init__(self, max_failures: int = 5, lock_seconds: int = 120, window_seconds: int = 300):
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self.window_seconds = window_seconds
        self._failures: Dict[str, List[float]] = defaultdict(list)
        self._locked_until: Dict[str, float] = {}
        self._lock = Lock()

    def is_locked(self, username: str) -> Tuple[bool, int]:
        now = time.monotonic()
        key = username.lower()
        with self._lock:
            until = self._locked_until.get(key)
            if until is not None:
                if now < until:
                    return True, max(1, int(until - now) + 1)
                del self._locked_until[key]
                self._failures.pop(key, None)
            return False, 0

    def record_failure(self, username: str) -> None:
        now = time.monotonic()
        key = username.lower()
        with self._lock:
            recent = [t for t in self._failures.get(key, []) if now - t < self.window_seconds]
            recent.append(now)
            self._failures[key] = recent
            if len(recent) >= self.max_failures:
                self._locked_until[key] = now + self.lock_seconds
            # サイズ上限保護
            if len(self._failures) > 5000:
                self._failures.clear()

    def record_success(self, username: str) -> None:
        key = username.lower()
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()


rate_limiter = SlidingWindowRateLimiter()
login_guard = LoginBruteForceGuard()
