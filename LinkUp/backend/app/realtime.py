"""
realtime.py
------------
Real-time event delivery via Server-Sent Events (SSE).

Why SSE instead of WebSockets: this sandbox has no network access to
install `websockets` / `flask-sock` / `redis`, so the whole app is built
on packages already available (Flask + stdlib) so it can actually be run
and tested end-to-end right now. SSE gives real, working server -> client
push over plain HTTP with zero extra dependencies.

PRODUCTION NOTE: this in-memory pub/sub only works for a single process.
For multiple backend instances behind a load balancer, replace `_subscribers`
with Redis Pub/Sub (`PUBLISH linkup:user:<id>` / `SUBSCRIBE`) so any
instance can deliver an event to any connected client, and swap this SSE
endpoint for a real WebSocket (FastAPI + `websockets`, as in the original
spec) for full duplex, lower-latency delivery. The event *shape* (JSON
dicts with a "type" field) stays identical either way, so the frontend
would barely change.
"""
import json
import queue
import threading
import time

_subscribers = {}   # user_id -> list[queue.Queue]
_lock = threading.Lock()


def subscribe(user_id: str) -> "queue.Queue":
    q = queue.Queue()
    with _lock:
        _subscribers.setdefault(user_id, []).append(q)
    return q


def unsubscribe(user_id: str, q: "queue.Queue"):
    with _lock:
        subs = _subscribers.get(user_id, [])
        if q in subs:
            subs.remove(q)
        if not subs and user_id in _subscribers:
            del _subscribers[user_id]


def publish_to_user(user_id: str, event: dict):
    with _lock:
        subs = list(_subscribers.get(user_id, []))
    for q in subs:
        q.put(event)


def publish_to_users(user_ids, event: dict):
    for uid in set(user_ids):
        publish_to_user(uid, event)


def is_online(user_id: str) -> bool:
    with _lock:
        return bool(_subscribers.get(user_id))


def sse_stream(user_id: str):
    """Generator yielding SSE-formatted events for a given user."""
    q = subscribe(user_id)
    try:
        yield f"event: connected\ndata: {json.dumps({'ok': True})}\n\n"
        last_heartbeat = time.time()
        while True:
            try:
                event = q.get(timeout=15)
                yield f"event: {event.get('type','message')}\ndata: {json.dumps(event)}\n\n"
            except queue.Empty:
                pass
            if time.time() - last_heartbeat > 15:
                yield ": heartbeat\n\n"
                last_heartbeat = time.time()
    finally:
        unsubscribe(user_id, q)
