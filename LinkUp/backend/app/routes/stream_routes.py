"""
routes/stream_routes.py
--------------------------
Server-Sent Events endpoint the frontend keeps open for real-time push
(new messages, typing indicators, reactions, read receipts, presence).

Auth note: browsers' native EventSource API cannot set custom headers, so
the JWT is passed as a query parameter here (`?token=...`) instead of the
usual Authorization header. This is fine over HTTPS in production; just
make sure the token is short-lived / this endpoint is TLS-only.
"""
from flask import Blueprint, request, jsonify, Response, stream_with_context

from app.database import get_conn, now_iso
from app.auth import decode_token
from app import realtime

stream_bp = Blueprint("stream", __name__, url_prefix="/api")


def _mark_online(user_id, online: bool):
    conn = get_conn()
    conn.execute(
        "UPDATE users SET is_online = ?, last_seen = ? WHERE id = ?",
        (1 if online else 0, now_iso(), user_id),
    )
    conn.commit()
    contacts_and_chat_partners = conn.execute(
        """SELECT DISTINCT cm2.user_id FROM chat_members cm1
           JOIN chat_members cm2 ON cm2.chat_id = cm1.chat_id
           WHERE cm1.user_id = ? AND cm2.user_id != ?""",
        (user_id, user_id),
    ).fetchall()
    conn.close()
    realtime.publish_to_users(
        [r["user_id"] for r in contacts_and_chat_partners],
        {"type": "presence_update", "userId": user_id, "isOnline": online, "lastSeen": now_iso()},
    )


@stream_bp.get("/stream")
def stream():
    token = request.args.get("token", "")
    payload = decode_token(token)
    if not payload:
        return jsonify({"error": "Invalid or missing token"}), 401
    user_id = payload["sub"]

    def generate():
        _mark_online(user_id, True)
        try:
            for chunk in realtime.sse_stream(user_id):
                yield chunk
        finally:
            _mark_online(user_id, False)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
