"""
auth.py
--------
JWT auth + password hashing + a simulated phone-OTP flow.

Phone OTP: in production this dispatches through an SMS gateway (Twilio,
etc). Here — with no external network access — the OTP is generated,
stored server-side, and returned directly in the API response so the flow
is fully testable end-to-end without a real SMS provider. Swap
`send_otp_via_sms()` for a real gateway call in production and stop
returning the code in the response.

Google / Apple login: these require registering OAuth client credentials
with Google/Apple and doing a redirect/token-exchange flow that needs
live network access to their servers, so they're implemented here as
clearly-marked stub endpoints (see routes/auth_routes.py) rather than
faked. The JWT session layer they'd hand off into is fully real.
"""
import os
import random
import string
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import request, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash

from app.database import get_conn

JWT_SECRET = os.environ.get("LINKUP_JWT_SECRET", "dev-secret-change-in-production")
JWT_ALGO = "HS256"
ACCESS_TOKEN_TTL_MIN = 60 * 24 * 7  # 7 days


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    return check_password_hash(password_hash, password)


def issue_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_TTL_MIN),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)


def decode_token(token: str):
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
    except jwt.PyJWTError:
        return None


def generate_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


def send_otp_via_sms(phone: str, code: str):
    """Stub — in production, call Twilio/SNS/etc here. Logged instead."""
    print(f"[MOCK SMS] OTP for {phone}: {code}")


def require_auth(f):
    """Decorator: validates the Bearer token and sets g.user_id."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401
        token = auth_header.split(" ", 1)[1]
        payload = decode_token(token)
        if not payload:
            return jsonify({"error": "Invalid or expired token"}), 401
        g.user_id = payload["sub"]

        conn = get_conn()
        user = conn.execute("SELECT id, is_disabled FROM users WHERE id = ?", (g.user_id,)).fetchone()
        conn.close()
        if not user:
            return jsonify({"error": "User no longer exists"}), 401
        if user["is_disabled"]:
            return jsonify({"error": "This account has been disabled"}), 403
        return f(*args, **kwargs)
    return wrapper


def require_admin(f):
    """Decorator: like require_auth, but additionally requires is_admin = 1."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401
        token = auth_header.split(" ", 1)[1]
        payload = decode_token(token)
        if not payload:
            return jsonify({"error": "Invalid or expired token"}), 401
        g.user_id = payload["sub"]

        conn = get_conn()
        user = conn.execute("SELECT id, is_admin FROM users WHERE id = ?", (g.user_id,)).fetchone()
        conn.close()
        if not user or not user["is_admin"]:
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return wrapper
