"""Ephemeral loopback session for the browser UI."""
import hmac
import secrets
from datetime import datetime, timedelta, timezone


class SessionManager:
    def __init__(self, bootstrap_nonce=None, lifetime_minutes=60):
        self.bootstrap_nonce = bootstrap_nonce or secrets.token_urlsafe(32)
        self.lifetime = timedelta(minutes=lifetime_minutes)
        self.tokens = {}

    def issue(self, presented_nonce):
        if not hmac.compare_digest(str(presented_nonce), self.bootstrap_nonce):
            return None
        token = secrets.token_urlsafe(32)
        expires = datetime.now(timezone.utc) + self.lifetime
        self.tokens[token] = expires
        return token, expires.isoformat().replace("+00:00", "Z")

    def valid(self, presented):
        if not presented:
            return False
        now = datetime.now(timezone.utc)
        for token, expiry in list(self.tokens.items()):
            if expiry <= now:
                del self.tokens[token]
            elif hmac.compare_digest(token, presented):
                return True
        return False
