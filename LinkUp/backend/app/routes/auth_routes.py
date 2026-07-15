"""
routes/auth_routes.py
-----------------------
Registration / login via email+password, phone OTP login, and clearly
marked OAuth stubs for Google / Apple (see auth.py module docstring for why
those are stubs in this environment).
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, request, jsonify, g

from app.database import get_conn, now_iso, new_id
from app import auth
from app import realtime

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _user_public(row):
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "phone": row["phone"],
        "fullName": row["full_name"],
        "bio": row["bio"],
        "avatarUrl": row["avatar_url"],
        "isOnline": bool(row["is_online"]) or realtime.is_online(row["id"]),
        "lastSeen": row["last_seen"],
        "privacy": {
            "lastSeen": row["privacy_last_seen"],
            "profilePhoto": row["privacy_profile_photo"],
            "readReceipts": bool(row["privacy_read_receipts"]),
        },
        "createdAt": row["created_at"],
    }


def _create_session(user_id, device_name, ip):
    conn = get_conn()
    sid = new_id()
    conn.execute(
        "INSERT INTO sessions (id, user_id, device_name, ip_address, created_at, last_active) VALUES (?,?,?,?,?,?)",
        (sid, user_id, device_name or "Unknown device", ip, now_iso(), now_iso()),
    )
    conn.commit()
    conn.close()
    return sid


@auth_bp.post("/register")
def register():
    """Email + password registration (also used by the web demo login)."""
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    email = (data.get("email") or "").strip().lower() or None
    password = data.get("password") or ""
    full_name = (data.get("fullName") or username).strip()

    if not username or len(username) < 3:
        return jsonify({"error": "Username must be at least 3 characters"}), 400
    if not password or len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    conn = get_conn()
    existing = conn.execute(
        "SELECT id FROM users WHERE username = ? OR (email IS NOT NULL AND email = ?)",
        (username, email),
    ).fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "Username or email already taken"}), 409

    uid = new_id()
    conn.execute(
        """INSERT INTO users (id, username, email, full_name, password_hash, is_online, last_seen, created_at)
           VALUES (?,?,?,?,?,1,?,?)""",
        (uid, username, email, full_name, auth.hash_password(password), now_iso(), now_iso()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    conn.close()

    token = auth.issue_token(uid)
    session_id = _create_session(uid, data.get("deviceName"), request.remote_addr)
    return jsonify({"token": token, "sessionId": session_id, "user": _user_public(row)}), 201


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get("username") or data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM users WHERE username = ? OR email = ?", (identifier, identifier)
    ).fetchone()

    if not row or not auth.verify_password(password, row["password_hash"]):
        conn.close()
        return jsonify({"error": "Invalid credentials"}), 401

    conn.execute(
        "UPDATE users SET is_online = 1, last_seen = ? WHERE id = ?", (now_iso(), row["id"])
    )
    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
    conn.close()

    token = auth.issue_token(row["id"])
    session_id = _create_session(row["id"], data.get("deviceName"), request.remote_addr)
    return jsonify({"token": token, "sessionId": session_id, "user": _user_public(row)})


@auth_bp.post("/otp/request")
def request_otp():
    """Step 1 of phone login: generate + 'send' a 6-digit code."""
    data = request.get_json(silent=True) or {}
    phone = (data.get("phone") or "").strip()
    if not phone or len(phone) < 8:
        return jsonify({"error": "Valid phone number required"}), 400

    code = auth.generate_otp()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()

    conn = get_conn()
    conn.execute(
        "INSERT INTO otp_codes (phone, code, expires_at, created_at) VALUES (?,?,?,?)",
        (phone, code, expires, now_iso()),
    )
    conn.commit()
    conn.close()

    auth.send_otp_via_sms(phone, code)
    # NOTE: `debugCode` is only returned because there's no real SMS gateway
    # wired up in this environment. Remove this field in production —
    # the code should only ever reach the user via SMS.
    return jsonify({"message": f"OTP sent to {phone}", "expiresInMinutes": 5, "debugCode": code})


@auth_bp.post("/otp/verify")
def verify_otp():
    """Step 2 of phone login: verify code, create account on first login."""
    data = request.get_json(silent=True) or {}
    phone = (data.get("phone") or "").strip()
    code = (data.get("code") or "").strip()

    conn = get_conn()
    row = conn.execute(
        """SELECT * FROM otp_codes WHERE phone = ? AND code = ? AND used = 0
           ORDER BY id DESC LIMIT 1""",
        (phone, code),
    ).fetchone()

    if not row:
        conn.close()
        return jsonify({"error": "Invalid code"}), 400
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        conn.close()
        return jsonify({"error": "Code expired, request a new one"}), 400

    conn.execute("UPDATE otp_codes SET used = 1 WHERE id = ?", (row["id"],))

    user = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
    is_new_user = False
    if not user:
        uid = new_id()
        username = f"user_{uid[:8]}"
        conn.execute(
            """INSERT INTO users (id, username, phone, full_name, is_online, last_seen, created_at)
               VALUES (?,?,?,?,1,?,?)""",
            (uid, username, phone, "New User", now_iso(), now_iso()),
        )
        is_new_user = True
    else:
        uid = user["id"]
        conn.execute("UPDATE users SET is_online = 1, last_seen = ? WHERE id = ?", (now_iso(), uid))

    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    conn.close()

    token = auth.issue_token(uid)
    session_id = _create_session(uid, data.get("deviceName"), request.remote_addr)
    return jsonify({
        "token": token, "sessionId": session_id, "isNewUser": is_new_user, "user": _user_public(row)
    })


@auth_bp.post("/google")
def google_login():
    """
    STUB: Real Google Sign-In requires a registered OAuth client ID and a
    live redirect/token-exchange call to Google's servers — not reachable
    from this offline sandbox. Wire this up in production by:
      1. Verifying the `id_token` the client sends (Google Identity
         Services JS SDK / Flutter google_sign_in package) using Google's
         public keys (`google-auth` library's `verify_oauth2_token`).
      2. Extracting the verified email/name/picture, upserting a `users`
         row exactly like `verify_otp` does above, then issuing our own
         JWT the same way.
    """
    return jsonify({
        "error": "Google login is not configured in this environment.",
        "howToEnable": "Provide a Google OAuth client ID + verify the id_token server-side (see code comment)."
    }), 501


@auth_bp.post("/apple")
def apple_login():
    """STUB — same reasoning as /google, but for Sign in with Apple's JWT identity token."""
    return jsonify({
        "error": "Apple login is not configured in this environment.",
        "howToEnable": "Provide an Apple Services ID + verify the identityToken server-side."
    }), 501


@auth_bp.post("/logout")
@auth.require_auth
def logout():
    data = request.get_json(silent=True) or {}
    session_id = data.get("sessionId")
    conn = get_conn()
    if session_id:
        conn.execute("UPDATE sessions SET revoked = 1 WHERE id = ? AND user_id = ?", (session_id, g.user_id))
    conn.execute("UPDATE users SET is_online = 0, last_seen = ? WHERE id = ?", (now_iso(), g.user_id))
    conn.commit()
    conn.close()
    realtime.publish_to_user(g.user_id, {"type": "force_logout"})
    return jsonify({"message": "Logged out"})
