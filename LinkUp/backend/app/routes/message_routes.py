"""
routes/message_routes.py
--------------------------
Sending/listing messages, edit/delete (for-me + for-everyone), reactions,
replies, forwarding, pin/star, delivered/read receipts, and message search.
"""
from flask import Blueprint, request, jsonify, g

from app.database import get_conn, now_iso, new_id
from app.auth import require_auth
from app import realtime

msg_bp = Blueprint("messages", __name__, url_prefix="/api")


def _is_member(conn, chat_id, user_id):
    return conn.execute(
        "SELECT 1 FROM chat_members WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)
    ).fetchone() is not None


def _serialize_message(conn, row, viewer_id):
    reactions = conn.execute(
        "SELECT user_id, emoji FROM message_reactions WHERE message_id = ?", (row["id"],)
    ).fetchall()
    reaction_summary = {}
    for r in reactions:
        reaction_summary.setdefault(r["emoji"], []).append(r["user_id"])

    starred = conn.execute(
        "SELECT 1 FROM message_stars WHERE message_id = ? AND user_id = ?", (row["id"], viewer_id)
    ).fetchone() is not None

    deleted_for_me = conn.execute(
        "SELECT 1 FROM message_deletes WHERE message_id = ? AND user_id = ?", (row["id"], viewer_id)
    ).fetchone() is not None

    status_rows = conn.execute(
        "SELECT user_id, delivered_at, read_at FROM message_status WHERE message_id = ?", (row["id"],)
    ).fetchall()
    statuses = {
        s["user_id"]: {"deliveredAt": s["delivered_at"], "readAt": s["read_at"]} for s in status_rows
    }

    reply_preview = None
    if row["reply_to_id"]:
        rp = conn.execute("SELECT * FROM messages WHERE id = ?", (row["reply_to_id"],)).fetchone()
        if rp:
            reply_preview = {
                "id": rp["id"], "senderId": rp["sender_id"],
                "content": "This message was deleted" if rp["deleted_for_everyone"] else rp["content"],
                "type": rp["type"],
            }

    return {
        "id": row["id"],
        "chatId": row["chat_id"],
        "senderId": row["sender_id"],
        "type": row["type"],
        "content": "This message was deleted" if row["deleted_for_everyone"] else row["content"],
        "mediaUrl": None if row["deleted_for_everyone"] else row["media_url"],
        "replyTo": reply_preview,
        "forwarded": bool(row["forwarded"]),
        "isPinned": bool(row["is_pinned"]),
        "isStarred": starred,
        "isDeletedForMe": deleted_for_me,
        "isDeletedForEveryone": bool(row["deleted_for_everyone"]),
        "editedAt": row["edited_at"],
        "reactions": reaction_summary,
        "statuses": statuses,
        "createdAt": row["created_at"],
    }


@msg_bp.get("/chats/<chat_id>/messages")
@require_auth
def list_messages(chat_id):
    conn = get_conn()
    if not _is_member(conn, chat_id, g.user_id):
        conn.close()
        return jsonify({"error": "Not a member of this chat"}), 403

    before = request.args.get("before")
    limit = min(int(request.args.get("limit", 50)), 100)

    query = """SELECT * FROM messages WHERE chat_id = ?
               AND id NOT IN (SELECT message_id FROM message_deletes WHERE user_id = ?)"""
    params = [chat_id, g.user_id]
    if before:
        query += " AND created_at < ?"
        params.append(before)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(query, params).fetchall()
    messages = [_serialize_message(conn, r, g.user_id) for r in rows]
    conn.close()
    messages.reverse()
    return jsonify(messages)


@msg_bp.post("/chats/<chat_id>/messages")
@require_auth
def send_message(chat_id):
    data = request.get_json(silent=True) or {}
    msg_type = data.get("type", "text")
    content = data.get("content")
    media_url = data.get("mediaUrl")
    reply_to_id = data.get("replyToId")
    forwarded = bool(data.get("forwarded", False))

    if msg_type == "text" and not (content or "").strip():
        return jsonify({"error": "Message content cannot be empty"}), 400

    conn = get_conn()
    if not _is_member(conn, chat_id, g.user_id):
        conn.close()
        return jsonify({"error": "Not a member of this chat"}), 403

    mid = new_id()
    conn.execute(
        """INSERT INTO messages (id, chat_id, sender_id, type, content, media_url,
                                  reply_to_id, forwarded, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (mid, chat_id, g.user_id, msg_type, content, media_url, reply_to_id, int(forwarded), now_iso()),
    )
    members = conn.execute(
        "SELECT user_id FROM chat_members WHERE chat_id = ?", (chat_id,)
    ).fetchall()
    for m in members:
        if m["user_id"] != g.user_id:
            conn.execute(
                "INSERT INTO message_status (message_id, user_id, delivered_at) VALUES (?,?,?)",
                (mid, m["user_id"], now_iso()),
            )
    conn.commit()

    row = conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
    serialized = _serialize_message(conn, row, g.user_id)
    conn.close()

    recipients = [m["user_id"] for m in members if m["user_id"] != g.user_id]
    realtime.publish_to_users(recipients, {"type": "new_message", "message": serialized})
    return jsonify(serialized), 201


@msg_bp.put("/messages/<message_id>")
@require_auth
def edit_message(message_id):
    data = request.get_json(silent=True) or {}
    new_content = (data.get("content") or "").strip()
    if not new_content:
        return jsonify({"error": "Content cannot be empty"}), 400

    conn = get_conn()
    row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Message not found"}), 404
    if row["sender_id"] != g.user_id:
        conn.close()
        return jsonify({"error": "You can only edit your own messages"}), 403

    conn.execute(
        "UPDATE messages SET content = ?, edited_at = ? WHERE id = ?",
        (new_content, now_iso(), message_id),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    serialized = _serialize_message(conn, row, g.user_id)
    members = conn.execute(
        "SELECT user_id FROM chat_members WHERE chat_id = ?", (row["chat_id"],)
    ).fetchall()
    conn.close()

    realtime.publish_to_users(
        [m["user_id"] for m in members], {"type": "message_edited", "message": serialized}
    )
    return jsonify(serialized)


@msg_bp.delete("/messages/<message_id>")
@require_auth
def delete_message(message_id):
    mode = request.args.get("mode", "me")  # 'me' | 'everyone'
    conn = get_conn()
    row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Message not found"}), 404

    if mode == "everyone":
        if row["sender_id"] != g.user_id:
            conn.close()
            return jsonify({"error": "Only the sender can delete for everyone"}), 403
        conn.execute("UPDATE messages SET deleted_for_everyone = 1 WHERE id = ?", (message_id,))
        conn.commit()
        members = conn.execute(
            "SELECT user_id FROM chat_members WHERE chat_id = ?", (row["chat_id"],)
        ).fetchall()
        conn.close()
        realtime.publish_to_users(
            [m["user_id"] for m in members],
            {"type": "message_deleted", "messageId": message_id, "chatId": row["chat_id"], "mode": "everyone"},
        )
    else:
        conn.execute(
            "INSERT OR IGNORE INTO message_deletes (message_id, user_id) VALUES (?,?)",
            (message_id, g.user_id),
        )
        conn.commit()
        conn.close()

    return jsonify({"message": "Message deleted"})


@msg_bp.post("/messages/<message_id>/react")
@require_auth
def react_message(message_id):
    data = request.get_json(silent=True) or {}
    emoji = data.get("emoji")
    if not emoji:
        return jsonify({"error": "emoji is required"}), 400

    conn = get_conn()
    row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Message not found"}), 404

    conn.execute(
        """INSERT INTO message_reactions (message_id, user_id, emoji) VALUES (?,?,?)
           ON CONFLICT(message_id, user_id) DO UPDATE SET emoji = excluded.emoji""",
        (message_id, g.user_id, emoji),
    )
    conn.commit()
    members = conn.execute(
        "SELECT user_id FROM chat_members WHERE chat_id = ?", (row["chat_id"],)
    ).fetchall()
    serialized = _serialize_message(conn, row, g.user_id)
    conn.close()

    realtime.publish_to_users(
        [m["user_id"] for m in members],
        {"type": "reaction_updated", "messageId": message_id, "chatId": row["chat_id"],
         "reactions": serialized["reactions"]},
    )
    return jsonify({"reactions": serialized["reactions"]})


@msg_bp.delete("/messages/<message_id>/react")
@require_auth
def unreact_message(message_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Message not found"}), 404
    conn.execute(
        "DELETE FROM message_reactions WHERE message_id = ? AND user_id = ?", (message_id, g.user_id)
    )
    conn.commit()
    members = conn.execute(
        "SELECT user_id FROM chat_members WHERE chat_id = ?", (row["chat_id"],)
    ).fetchall()
    serialized = _serialize_message(conn, row, g.user_id)
    conn.close()
    realtime.publish_to_users(
        [m["user_id"] for m in members],
        {"type": "reaction_updated", "messageId": message_id, "chatId": row["chat_id"],
         "reactions": serialized["reactions"]},
    )
    return jsonify({"reactions": serialized["reactions"]})


@msg_bp.post("/messages/<message_id>/pin")
@require_auth
def pin_message(message_id):
    data = request.get_json(silent=True) or {}
    pinned = bool(data.get("pinned", True))
    conn = get_conn()
    row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Message not found"}), 404
    conn.execute("UPDATE messages SET is_pinned = ? WHERE id = ?", (int(pinned), message_id))
    conn.commit()
    members = conn.execute(
        "SELECT user_id FROM chat_members WHERE chat_id = ?", (row["chat_id"],)
    ).fetchall()
    conn.close()
    realtime.publish_to_users(
        [m["user_id"] for m in members],
        {"type": "message_pinned", "messageId": message_id, "chatId": row["chat_id"], "pinned": pinned},
    )
    return jsonify({"message": "Pinned" if pinned else "Unpinned"})


@msg_bp.post("/messages/<message_id>/star")
@require_auth
def star_message(message_id):
    data = request.get_json(silent=True) or {}
    starred = bool(data.get("starred", True))
    conn = get_conn()
    if starred:
        conn.execute(
            "INSERT OR IGNORE INTO message_stars (message_id, user_id) VALUES (?,?)",
            (message_id, g.user_id),
        )
    else:
        conn.execute(
            "DELETE FROM message_stars WHERE message_id = ? AND user_id = ?", (message_id, g.user_id)
        )
    conn.commit()
    conn.close()
    return jsonify({"message": "Starred" if starred else "Unstarred"})


@msg_bp.get("/messages/starred")
@require_auth
def list_starred():
    conn = get_conn()
    rows = conn.execute(
        """SELECT m.* FROM messages m JOIN message_stars s ON s.message_id = m.id
           WHERE s.user_id = ? ORDER BY m.created_at DESC""",
        (g.user_id,),
    ).fetchall()
    result = [_serialize_message(conn, r, g.user_id) for r in rows]
    conn.close()
    return jsonify(result)


@msg_bp.post("/chats/<chat_id>/read")
@require_auth
def mark_read(chat_id):
    conn = get_conn()
    if not _is_member(conn, chat_id, g.user_id):
        conn.close()
        return jsonify({"error": "Not a member of this chat"}), 403

    unread = conn.execute(
        """SELECT m.id, m.sender_id FROM messages m
           WHERE m.chat_id = ? AND m.sender_id != ?
           AND m.id IN (SELECT message_id FROM message_status WHERE user_id = ? AND read_at IS NULL)""",
        (chat_id, g.user_id, g.user_id),
    ).fetchall()

    conn.execute(
        "UPDATE message_status SET read_at = ? WHERE user_id = ? AND message_id IN "
        "(SELECT id FROM messages WHERE chat_id = ?)",
        (now_iso(), g.user_id, chat_id),
    )
    conn.execute(
        "UPDATE chat_members SET last_read_message_id = "
        "(SELECT id FROM messages WHERE chat_id = ? ORDER BY created_at DESC LIMIT 1) "
        "WHERE chat_id = ? AND user_id = ?",
        (chat_id, chat_id, g.user_id),
    )
    conn.commit()

    senders = {u["sender_id"] for u in unread}
    conn.close()

    for sender_id in senders:
        realtime.publish_to_user(sender_id, {
            "type": "read_receipt", "chatId": chat_id, "readBy": g.user_id,
            "messageIds": [u["id"] for u in unread if u["sender_id"] == sender_id],
        })
    return jsonify({"message": "Marked as read", "count": len(unread)})


@msg_bp.get("/messages/search")
@require_auth
def search_messages():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify([])
    conn = get_conn()
    rows = conn.execute(
        """SELECT m.* FROM messages m JOIN chat_members cm ON cm.chat_id = m.chat_id
           WHERE cm.user_id = ? AND m.deleted_for_everyone = 0
           AND m.content LIKE ? AND m.id NOT IN
             (SELECT message_id FROM message_deletes WHERE user_id = ?)
           ORDER BY m.created_at DESC LIMIT 50""",
        (g.user_id, f"%{q}%", g.user_id),
    ).fetchall()
    result = [_serialize_message(conn, r, g.user_id) for r in rows]
    conn.close()
    return jsonify(result)
