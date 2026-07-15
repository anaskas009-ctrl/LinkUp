"""
routes/user_routes.py
-----------------------
Profile management, user search, contacts/block list, device/session
management, and app-lock PIN.
"""
from flask import Blueprint, request, jsonify, g

from app.database import get_conn, now_iso
from app.auth import require_auth, hash_password
from app.routes.auth_routes import _user_public

user_bp = Blueprint("users", __name__, url_prefix="/api/users")


@user_bp.get("/me")
@require_auth
def get_me():
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (g.user_id,)).fetchone()
    conn.close()
    return jsonify(_user_public(row))


@user_bp.put("/me")
@require_auth
def update_me():
    data = request.get_json(silent=True) or {}
    fields, values = [], []
    for key, col in [("fullName", "full_name"), ("bio", "bio"), ("avatarUrl", "avatar_url")]:
        if key in data:
            fields.append(f"{col} = ?")
            values.append(data[key])
    if "privacy" in data and isinstance(data["privacy"], dict):
        p = data["privacy"]
        if "lastSeen" in p:
            fields.append("privacy_last_seen = ?"); values.append(p["lastSeen"])
        if "profilePhoto" in p:
            fields.append("privacy_profile_photo = ?"); values.append(p["profilePhoto"])
        if "readReceipts" in p:
            fields.append("privacy_read_receipts = ?"); values.append(1 if p["readReceipts"] else 0)

    if not fields:
        return jsonify({"error": "No valid fields to update"}), 400

    conn = get_conn()
    values.append(g.user_id)
    conn.execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", values)
    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (g.user_id,)).fetchone()
    conn.close()
    return jsonify(_user_public(row))


@user_bp.get("/search")
@require_auth
def search_users():
    q = (request.args.get("q") or "").strip().lower()
    if len(q) < 2:
        return jsonify([])
    conn = get_conn()
    rows = conn.execute(
        """SELECT * FROM users
           WHERE (LOWER(username) LIKE ? OR LOWER(full_name) LIKE ? OR phone LIKE ?)
           AND id != ? LIMIT 20""",
        (f"%{q}%", f"%{q}%", f"%{q}%", g.user_id),
    ).fetchall()
    conn.close()
    return jsonify([_user_public(r) for r in rows])


@user_bp.get("/<user_id>")
@require_auth
def get_user(user_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "User not found"}), 404
    return jsonify(_user_public(row))


# ---------------- Contacts / Block list ----------------
@user_bp.post("/contacts/<contact_id>")
@require_auth
def add_contact(contact_id):
    conn = get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO contacts (user_id, contact_id, created_at) VALUES (?,?,?)",
        (g.user_id, contact_id, now_iso()),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Contact added"})


@user_bp.get("/contacts")
@require_auth
def list_contacts():
    conn = get_conn()
    rows = conn.execute(
        """SELECT u.* FROM contacts c JOIN users u ON u.id = c.contact_id
           WHERE c.user_id = ? AND c.blocked = 0""",
        (g.user_id,),
    ).fetchall()
    conn.close()
    return jsonify([_user_public(r) for r in rows])


@user_bp.post("/contacts/<contact_id>/block")
@require_auth
def block_contact(contact_id):
    conn = get_conn()
    conn.execute(
        """INSERT INTO contacts (user_id, contact_id, blocked, created_at) VALUES (?,?,1,?)
           ON CONFLICT(user_id, contact_id) DO UPDATE SET blocked = 1""",
        (g.user_id, contact_id, now_iso()),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "User blocked"})


@user_bp.post("/contacts/<contact_id>/unblock")
@require_auth
def unblock_contact(contact_id):
    conn = get_conn()
    conn.execute(
        "UPDATE contacts SET blocked = 0 WHERE user_id = ? AND contact_id = ?",
        (g.user_id, contact_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "User unblocked"})


# ---------------- Sessions / device management ----------------
@user_bp.get("/me/sessions")
@require_auth
def list_sessions():
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM sessions WHERE user_id = ? AND revoked = 0 ORDER BY last_active DESC",
        (g.user_id,),
    ).fetchall()
    conn.close()
    return jsonify([
        {
            "id": r["id"], "deviceName": r["device_name"], "ipAddress": r["ip_address"],
            "createdAt": r["created_at"], "lastActive": r["last_active"],
        } for r in rows
    ])


@user_bp.delete("/me/sessions/<session_id>")
@require_auth
def revoke_session(session_id):
    conn = get_conn()
    conn.execute(
        "UPDATE sessions SET revoked = 1 WHERE id = ? AND user_id = ?", (session_id, g.user_id)
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Session revoked"})


# ---------------- App Lock PIN ----------------
@user_bp.post("/me/app-lock")
@require_auth
def set_app_lock():
    data = request.get_json(silent=True) or {}
    pin = data.get("pin")
    conn = get_conn()
    if pin is None:
        conn.execute("UPDATE users SET app_lock_pin = NULL WHERE id = ?", (g.user_id,))
        msg = "App lock disabled"
    else:
        conn.execute("UPDATE users SET app_lock_pin = ? WHERE id = ?", (hash_password(str(pin)), g.user_id))
        msg = "App lock PIN set"
    conn.commit()
    conn.close()
    return jsonify({"message": msg})


@user_bp.post("/me/app-lock/verify")
@require_auth
def verify_app_lock():
    from app.auth import verify_password
    data = request.get_json(silent=True) or {}
    pin = str(data.get("pin", ""))
    conn = get_conn()
    row = conn.execute("SELECT app_lock_pin FROM users WHERE id = ?", (g.user_id,)).fetchone()
    conn.close()
    if not row["app_lock_pin"]:
        return jsonify({"valid": True, "note": "No app lock set"})
    return jsonify({"valid": verify_password(pin, row["app_lock_pin"])})
