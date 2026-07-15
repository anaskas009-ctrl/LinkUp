"""
database.py
------------
SQLite data layer for LinkUp.

NOTE ON PRODUCTION: This schema is written in plain SQL so it is trivial to
port to PostgreSQL (the original spec's target database) — swap the
`sqlite3.connect(...)` calls for a SQLAlchemy engine pointed at
`DATABASE_URL`, and the schema below (CREATE TABLE statements) is already
~95% valid Postgres syntax (TEXT -> keep as TEXT/VARCHAR, INTEGER booleans
-> BOOLEAN). See README "Scaling to Production" section.
"""
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "linkup.db"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return str(uuid.uuid4())


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE,
    phone TEXT UNIQUE,
    password_hash TEXT,
    full_name TEXT NOT NULL,
    bio TEXT DEFAULT '',
    avatar_url TEXT DEFAULT '',
    is_online INTEGER DEFAULT 0,
    last_seen TEXT,
    privacy_last_seen TEXT DEFAULT 'everyone',
    privacy_profile_photo TEXT DEFAULT 'everyone',
    privacy_read_receipts INTEGER DEFAULT 1,
    app_lock_pin TEXT,
    is_admin INTEGER DEFAULT 0,
    is_disabled INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS otp_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phone TEXT NOT NULL,
    code TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    device_name TEXT,
    ip_address TEXT,
    created_at TEXT NOT NULL,
    last_active TEXT NOT NULL,
    revoked INTEGER DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS contacts (
    user_id TEXT NOT NULL,
    contact_id TEXT NOT NULL,
    blocked INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, contact_id)
);

CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,           -- 'direct' | 'group'
    name TEXT,
    avatar_url TEXT DEFAULT '',
    created_by TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_members (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    role TEXT DEFAULT 'member',   -- 'admin' | 'member'
    is_muted INTEGER DEFAULT 0,
    is_archived INTEGER DEFAULT 0,
    is_pinned_chat INTEGER DEFAULT 0,
    joined_at TEXT NOT NULL,
    last_read_message_id TEXT,
    PRIMARY KEY (chat_id, user_id),
    FOREIGN KEY (chat_id) REFERENCES chats(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    sender_id TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'text',  -- text|image|video|voice|file|location|contact|gif|sticker
    content TEXT,
    media_url TEXT,
    reply_to_id TEXT,
    forwarded INTEGER DEFAULT 0,
    is_pinned INTEGER DEFAULT 0,
    edited_at TEXT,
    deleted_for_everyone INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (chat_id) REFERENCES chats(id)
);

CREATE TABLE IF NOT EXISTS message_deletes (
    message_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS message_status (
    message_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    delivered_at TEXT,
    read_at TEXT,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS message_reactions (
    message_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    emoji TEXT NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS message_stars (
    message_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    reporter_id TEXT NOT NULL,
    target_user_id TEXT,
    message_id TEXT,
    reason TEXT,
    status TEXT DEFAULT 'open',   -- open|reviewed|dismissed
    created_at TEXT NOT NULL
);
"""


def init_db():
    conn = get_conn()
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
