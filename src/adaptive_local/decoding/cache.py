"""Session-isolated, bounded prefix-cache metadata policy."""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass


@dataclass(frozen=True)
class CachePolicy:
    max_entries: int = 128
    max_prefix_bytes: int = 1 << 20

    def __post_init__(self) -> None:
        if self.max_entries < 1 or self.max_prefix_bytes < 1:
            raise ValueError("cache limits must be positive")


class PrefixCache:
    """Opaque session-local prefix handles with explicit invalidation."""

    def __init__(self, policy: CachePolicy = CachePolicy()):
        self.policy = policy
        self._entries: OrderedDict[tuple[str, str, str, str], str] = OrderedDict()

    @staticmethod
    def key(
        *, session_id: str, model_fingerprint: str, template_fingerprint: str, prefix: str
    ) -> tuple[str, str, str, str]:
        digest = hashlib.sha256(prefix.encode()).hexdigest()
        return session_id, model_fingerprint, template_fingerprint, digest

    def put(
        self,
        *,
        session_id: str,
        model_fingerprint: str,
        template_fingerprint: str,
        prefix: str,
        handle: str,
    ) -> bool:
        if len(prefix.encode()) > self.policy.max_prefix_bytes:
            return False
        key = self.key(
            session_id=session_id,
            model_fingerprint=model_fingerprint,
            template_fingerprint=template_fingerprint,
            prefix=prefix,
        )
        self._entries.pop(key, None)
        self._entries[key] = handle
        while len(self._entries) > self.policy.max_entries:
            self._entries.popitem(last=False)
        return True

    def get(
        self, *, session_id: str, model_fingerprint: str, template_fingerprint: str, prefix: str
    ) -> str | None:
        key = self.key(
            session_id=session_id,
            model_fingerprint=model_fingerprint,
            template_fingerprint=template_fingerprint,
            prefix=prefix,
        )
        value = self._entries.get(key)
        if value is not None:
            self._entries.move_to_end(key)
        return value

    def invalidate_session(self, session_id: str) -> None:
        for key in tuple(self._entries):
            if key[0] == session_id:
                del self._entries[key]

    def invalidate_model(self, model_fingerprint: str) -> None:
        for key in tuple(self._entries):
            if key[1] == model_fingerprint:
                del self._entries[key]
