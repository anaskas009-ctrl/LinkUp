"""
routes/admin_routes.py
------------------------
A basic but functional admin panel: user management (disable/enable),
content reports + moderation, and a simple analytics summary.

This covers the core of the spec's "Admin Panel" section (User Management,
Reports, Moderation Tools, Analytics). Server Monitoring and a full
Notification-blast dashboard are noted as Phase 2 in the README — they
need infrastructure (Prometheus/Grafana, an FCM-connected job queue) that's
out of scope for this offline demo build.
"""
from flask import Blueprint, request, jsonify, g

from app.database import get_conn, now_iso, new_id
from app.auth import require_admin

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


@admin_bp.get("/users")
@require_admin
def list_users():
    q = (request.args.get("q") or "").strip().lower()
    conn = get_conn()
    if q:
        rows = conn.execute(
            "SELECT * FROM users WHERE LOWER(username) LIKE ? OR LOWER(email) LIKE ? OR phone LIKE ? ORDER BY created_at DESC LIMIT 100",
            (f"%{q}%", f"%{q}%", f"%{q}%"),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM users ORDER BY created_at DESC LIMIT 100").fetchall()
    conn.close()
    return jsonify([
        {
            "id": r["id"], "username": r["username"], "email": r["email"], "phone": r["phone"],
            "fullName": r["full_name"], "isOnline": bool(r["is_online"]), "isAdmin": bool(r["is_admin"]),
            "isDisabled": bool(r["is_disabled"]), "createdAt": r["created_at"],
        } for r in rows
    ])


@admin_bp.post("/users/<user_id>/disable")
@require_admin
def disable_user(user_id):
    conn = get_conn()
    conn.execute("UPDATE users SET is_disabled = 1 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "User disabled"})


@admin_bp.post("/users/<user_id>/enable")
@require_admin
def enable_user(user_id):
    conn = get_conn()
    conn.execute("UPDATE users SET is_disabled = 0 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "User enabled"})


@admin_bp.post("/users/<user_id>/make-admin")
@require_admin
def make_admin(user_id):
    conn = get_conn()
    conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "User promoted to admin"})


@admin_bp.get("/analytics")
@require_admin
def analytics():
    conn = get_conn()
    total_users = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
    online_now = conn.execute("SELECT COUNT(*) c FROM users WHERE is_online = 1").fetchone()["c"]
    total_messages = conn.execute("SELECT COUNT(*) c FROM messages").fetchone()["c"]
    total_chats = conn.execute("SELECT COUNT(*) c FROM chats").fetchone()["c"]
    group_chats = conn.execute("SELECT COUNT(*) c FROM chats WHERE type='group'").fetchone()["c"]
    open_reports = conn.execute("SELECT COUNT(*) c FROM reports WHERE status='open'").fetchone()["c"]
    conn.close()
    return jsonify({
        "totalUsers": total_users,
        "onlineNow": online_now,
        "totalMessages": total_messages,
        "totalChats": total_chats,
        "groupChats": group_chats,
        "openReports": open_reports,
    })


# ---------------- Reports (moderation) ----------------
@admin_bp.get("/reports")
@require_admin
def list_reports():
    status = request.args.get("status", "open")
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM reports WHERE status = ? ORDER BY created_at DESC", (status,)
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@admin_bp.put("/reports/<report_id>")
@require_admin
def update_report(report_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status", "reviewed")
    conn = get_conn()
    conn.execute("UPDATE reports SET status = ? WHERE id = ?", (status, report_id))
    conn.commit()
    conn.close()
    return jsonify({"message": "Report updated"})


# ---------------- User-facing report submission (not admin-only) ----------------
report_bp = Blueprint("reports", __name__, url_prefix="/api/reports")


@report_bp.post("")
def submit_report():
    from app.auth import decode_token
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.split(" ", 1)[1] if auth_header.startswith("Bearer ") else ""
    payload = decode_token(token)
    if not payload:
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json(silent=True) or {}
    rid = new_id()
    conn = get_conn()
    conn.execute(
        """INSERT INTO reports (id, reporter_id, target_user_id, message_id, reason, created_at)
           VALUES (?,?,?,?,?,?)""",
        (rid, payload["sub"], data.get("targetUserId"), data.get("messageId"), data.get("reason"), now_iso()),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Report submitted", "reportId": rid}), 201
