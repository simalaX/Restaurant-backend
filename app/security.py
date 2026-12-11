import base64
import hashlib
import hmac
import os
import time

from pwdlib import PasswordHash

SESSION_SECONDS = 60 * 60 * 8
password_hash = PasswordHash.recommended()


def session_secret() -> bytes:
    secret = os.getenv("OWNER_SESSION_SECRET", "")
    encoded = secret.encode("utf-8")
    if len(encoded) < 32:
        raise RuntimeError("OWNER_SESSION_SECRET must be set to at least 32 characters.")
    return encoded


def create_session_token() -> str:
    expires_at = int(time.time()) + SESSION_SECONDS
    payload = f"owner:{expires_at}"
    digest = hmac.new(session_secret(), payload.encode("utf-8"), hashlib.sha256).digest()
    signature = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return f"{expires_at}.{signature}"


def verify_session_token(token: str) -> bool:
    try:
        expires_text, signature = token.split(".", 1)
        expires_at = int(expires_text)
    except (ValueError, TypeError):
        return False

    now = int(time.time())
    if expires_at <= now or expires_at > now + SESSION_SECONDS + 30:
        return False

    payload = f"owner:{expires_at}"
    expected = hmac.new(session_secret(), payload.encode("utf-8"), hashlib.sha256).digest()
    encoded_expected = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
    return hmac.compare_digest(signature, encoded_expected)


def hash_password(value: str) -> str:
    return password_hash.hash(value)


def verify_password(value: str, stored_hash: str) -> bool:
    return password_hash.verify(value, stored_hash)
