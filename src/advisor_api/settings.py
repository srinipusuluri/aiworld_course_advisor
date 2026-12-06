from __future__ import annotations

import os


def _i(name, default):
    return int(os.environ.get(name, default))


class Settings:
    """Read once per app instance (create_app) so tests can set env first."""

    def __init__(self):
        self.allowed_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
        self.rate_ip_per_min = _i("RATE_LIMIT_IP_PER_MIN", 60)
        self.rate_student_per_min = _i("RATE_LIMIT_STUDENT_PER_MIN", 20)
        self.max_turns_per_thread = _i("MAX_TURNS_PER_THREAD", 60)
        self.max_tokens_per_thread = _i("MAX_TOKENS_PER_THREAD", 60_000)   # rough estimate: chars/4 in + out
        self.max_body_bytes = _i("MAX_BODY_BYTES", 1_000_000)
        self.max_upload_bytes = _i("MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
        self.max_message_chars = _i("MAX_MESSAGE_CHARS", 12_000)
        self.trusted_proxy_hops = _i("TRUSTED_PROXY_HOPS", 0)   # 0: socket peer is the client; n: n-th X-Forwarded-For entry from the right
