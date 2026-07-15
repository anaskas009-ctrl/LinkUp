"""
routes/chat_routes.py
-----------------------
Direct + group chat management, chat list with previews/unread counts,
per-user chat settings (mute/archive/pin), and the typing-indicator
broadcast endpoint.
"""
from flask import Blueprint, request, jsonify, g

from app.database import get_conn, now_iso, new_id
from app.auth import require_auth
from app.routes.auth_routes import _user_public
from app import realtime

chat_bp = Blueprint("chats", __name__, url_prefix="/api/chats")


def _chat_members(conn, chat_id):
    return conn.execute(
        "SELECT user_id, role FROM chat_members WHERE chat_id = ?", (chat_id,)
    ).fetchall()


def _last_message(conn, chat_id, user_id):
    row = conn.execute(
        """SELECT m.* FROM messages m
           WHERE m.chat_id = ? AND m.id NOT IN
             (SELECT message_id FROM message_deletes WHERE user_id = ?)
           ORDER BY m.created_at DESC LIMIT 1""",
        (chat_id, user_id),
    ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"], "senderId": row["sender_id"], "type": row["type"],
        "content": "This message was deleted" if row["deleted_for_everyone"] else row["content"],
        "createdAt": row["created_at"],
    }


def _unread_count(conn, chat_id, user_id):
    row = conn.execute(
        """SELECT COUNT(*) as c FROM messages m
           WHERE m.chat_id = ? AND m.sender_id != ?
           AND m.id NOT IN (SELECT message_id FROM message_status WHERE user_id = ? AND read_at IS NOT NULL)
           AND m.id NOT IN (SELECT message_id FROM message_deletes WHERE user_id = ?)""",
        (chat_id, user_id, user_id, user_id),
    ).fetchone()
    return row["c"]


def _chat_summary(conn, chat_row, user_id):
    members = _chat_members(conn, chat_row["id"])
    my_settings = conn.execute(
        "SELECT * FROM chat_members WHERE chat_id = ? AND user_id = ?", (chat_row["id"], user_id)
    ).fetchone()

    other_user = None
    display_name, avatar = chat_row["name"], chat_row["avatar_url"]
    if chat_row["type"] == "direct":
        other = next((m for m in members if m["user_id"] != user_id), None)
        if other:
            u = conn.execute("SELECT * FROM users WHERE id = ?", (other["user_id"],)).fetchone()
            if u:
                other_user = _user_public(u)
                display_name = u["full_name"]
                avatar = u["avatar_url"]

    return {
        "id": chat_row["id"],
        "type": chat_row["type"],
        "name": display_name,
        "avatarUrl": avatar,
        "otherUser": other_user,
        "memberCount": len(members),
        "lastMessage": _last_message(conn, chat_row["id"], user_id),
        "unreadCount": _unread_count(conn, chat_row["id"], user_id),
        "isMuted": bool(my_settings["is_muted"]) if my_settings else False,
        "isArchived": bool(my_settings["is_archived"]) if my_settings else False,
        "isPinned": bool(my_settings["is_pinned_chat"]) if my_settings else False,
        "createdAt": chat_row["created_at"],
    }


@chat_bp.get("")
@require_auth
def list_chats():
    conn = get_conn()
    rows = conn.execute(
        """SELECT c.* FROM chats c JOIN chat_members cm ON cm.chat_id = c.id
           WHERE cm.user_id = ?""",
        (g.user_id,),
    ).fetchall()
    summaries = [_chat_summary(conn, r, g.user_id) for r in rows]
    conn.close()
    summaries.sort(
        key=lambda s: (not s["isPinned"], s["lastMessage"]["createdAt"] if s["lastMessage"] else s["createdAt"]),
        reverse=False,
    )
    # pinned first, then most-recent-message first
    summaries.sort(key=lambda s: s["isPinned"], reverse=True)
    return jsonify(summaries)


@chat_bp.post("/direct")
@require_auth
def create_direct_chat():
    data = request.get_json(silent=True) or {}
    other_id = data.get("userId")
    if not other_id or other_id == g.user_id:
        return jsonify({"error": "A valid other userId is required"}), 400

    conn = get_conn()
    other = conn.execute("SELECT id FROM users WHERE id = ?", (other_id,)).fetchone()
    if not other:
        conn.close()
        return jsonify({"error": "User not found"}), 404

    existing = conn.execute(
        """SELECT c.* FROM chats c
           JOIN chat_members m1 ON m1.chat_id = c.id AND m1.user_id = ?
           JOIN chat_members m2 ON m2.chat_id = c.id AND m2.user_id = ?
           WHERE c.type = 'direct'""",
        (g.user_id, other_id),
    ).fetchone()

    if existing:
        summary = _chat_summary(conn, existing, g.user_id)
        conn.close()
        return jsonify(summary)

    cid = new_id()
    conn.execute(
        "INSERT INTO chats (id, type, created_by, created_at) VALUES (?,'direct',?,?)",
        (cid, g.user_id, now_iso()),
    )
    for uid in (g.user_id, other_id):
        conn.execute(
            "INSERT INTO chat_members (chat_id, user_id, joined_at) VALUES (?,?,?)",
            (cid, uid, now_iso()),
        )
    conn.commit()
    row = conn.execute("SELECT * FROM chats WHERE id = ?", (cid,)).fetchone()
    summary = _chat_summary(conn, row, g.user_id)
    conn.close()

    realtime.publish_to_user(other_id, {"type": "new_chat", "chat": summary})
    return jsonify(summary), 201


@chat_bp.post("/group")
@require_auth
def create_group_chat():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    member_ids = data.get("memberIds") or []
    if not name:
        return jsonify({"error": "Group name is required"}), 400
    if not isinstance(member_ids, list) or len(member_ids) < 1:
        return jsonify({"error": "At least 1 other member is required"}), 400

    conn = get_conn()
    cid = new_id()
    conn.execute(
        "INSERT INTO chats (id, type, name, created_by, created_at) VALUES (?,'group',?,?,?)",
        (cid, name, g.user_id, now_iso()),
    )
    conn.execute(
        "INSERT INTO chat_members (chat_id, user_id, role, joined_at) VALUES (?,?,'admin',?)",
        (cid, g.user_id, now_iso()),
    )
    for uid in set(member_ids):
        if uid != g.user_id:
            conn.execute(
                "INSERT OR IGNORE INTO chat_members (chat_id, user_id, joined_at) VALUES (?,?,?)",
                (cid, uid, now_iso()),
            )
    conn.commit()
    row = conn.execute("SELECT * FROM chats WHERE id = ?", (cid,)).fetchone()
    summary = _chat_summary(conn, row, g.user_id)
    members = _chat_members(conn, cid)
    conn.close()

    realtime.publish_to_users(
        [m["user_id"] for m in members if m["user_id"] != g.user_id],
        {"type": "new_chat", "chat": summary},
    )
    return jsonify(summary), 201


@chat_bp.get("/<chat_id>")
@require_auth
def get_chat(chat_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Chat not found"}), 404
    member = conn.execute(
        "SELECT 1 FROM chat_members WHERE chat_id = ? AND user_id = ?", (chat_id, g.user_id)
    ).fetchone()
    if not member:
        conn.close()
        return jsonify({"error": "Not a member of this chat"}), 403

    summary = _chat_summary(conn, row, g.user_id)
    member_rows = _chat_members(conn, chat_id)
    users = []
    for m in member_rows:
        u = conn.execute("SELECT * FROM users WHERE id = ?", (m["user_id"],)).fetchone()
        if u:
            pu = _user_public(u)
            pu["role"] = m["role"]
            users.append(pu)
    summary["members"] = users
    conn.close()
    return jsonify(summary)


@chat_bp.put("/<chat_id>/settings")
@require_auth
def update_chat_settings(chat_id):
    data = request.get_json(silent=True) or {}
    fields, values = [], []
    if "isMuted" in data:
        fields.append("is_muted = ?"); values.append(1 if data["isMuted"] else 0)
    if "isArchived" in data:
        fields.append("is_archived = ?"); values.append(1 if data["isArchived"] else 0)
    if "isPinned" in data:
        fields.append("is_pinned_chat = ?"); values.append(1 if data["isPinned"] else 0)
    if not fields:
        return jsonify({"error": "No valid settings provided"}), 400

    conn = get_conn()
    values.extend([chat_id, g.user_id])
    conn.execute(
        f"UPDATE chat_members SET {', '.join(fields)} WHERE chat_id = ? AND user_id = ?", values
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Chat settings updated"})


@chat_bp.post("/<chat_id>/members")
@require_auth
def add_group_member(chat_id):
    data = request.get_json(silent=True) or {}
    user_id = data.get("userId")
    conn = get_conn()
    chat = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
    if not chat or chat["type"] != "group":
        conn.close()
        return jsonify({"error": "Group chat not found"}), 404
    conn.execute(
        "INSERT OR IGNORE INTO chat_members (chat_id, user_id, joined_at) VALUES (?,?,?)",
        (chat_id, user_id, now_iso()),
    )
    conn.commit()
    conn.close()
    realtime.publish_to_user(user_id, {"type": "added_to_group", "chatId": chat_id})
    return jsonify({"message": "Member added"})


@chat_bp.delete("/<chat_id>/members/<user_id>")
@require_auth
def remove_group_member(chat_id, user_id):
    conn = get_conn()
    conn.execute("DELETE FROM chat_members WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))
    conn.commit()
    conn.close()
    realtime.publish_to_user(user_id, {"type": "removed_from_group", "chatId": chat_id})
    return jsonify({"message": "Member removed"})


@chat_bp.post("/<chat_id>/typing")
@require_auth
def send_typing(chat_id):
    conn = get_conn()
    members = _chat_members(conn, chat_id)
    user = conn.execute("SELECT username, full_name FROM users WHERE id = ?", (g.user_id,)).fetchone()
    conn.close()
    others = [m["user_id"] for m in members if m["user_id"] != g.user_id]
    realtime.publish_to_users(others, {
        "type": "typing", "chatId": chat_id, "userId": g.user_id,
        "userName": user["full_name"] if user else "Someone",
    })
    return jsonify({"message": "ok"})
