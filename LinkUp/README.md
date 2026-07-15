# LinkUp — Real-Time Messaging App

A premium, black/white/blue, glassmorphism messaging app with a **fully
working, fully tested** Python backend and web frontend.

```
linkup/
├── backend/
│   ├── run.py                 ← Flask entry point
│   ├── requirements.txt
│   ├── app/
│   │   ├── database.py        ← SQLite schema + connection helper
│   │   ├── auth.py            ← JWT, password hashing, OTP
│   │   ├── realtime.py        ← Server-Sent Events pub/sub
│   │   └── routes/
│   │       ├── auth_routes.py
│   │       ├── user_routes.py
│   │       ├── chat_routes.py
│   │       ├── message_routes.py
│   │       ├── media_routes.py
│   │       ├── stream_routes.py
│   │       └── admin_routes.py
│   └── uploads/                ← uploaded media lands here
├── frontend/
│   ├── index.html
│   ├── css/style.css
│   └── js/ (api.js, app.js)
└── README.md   (this file)
```

## 1. Run it

**Backend:**
```bash
cd backend
pip install -r requirements.txt
python3 run.py
```
You should see `LinkUp backend starting -> http://localhost:5000`. Leave it running.

**Frontend:** just open `frontend/index.html` in a browser (double-click it).
It talks to `http://localhost:5000` automatically. Open it in two different
browsers (or one normal + one incognito window) to chat between two accounts
and watch messages/typing/reactions arrive in real time.

> Port 5000 already in use? Common on macOS (AirPlay Receiver uses it).
> Run `PORT=5001 python3 run.py` instead, and change `API_BASE` at the top
> of `frontend/js/api.js` to match.

## 2. What's real and fully tested right now

Every item below was actually exercised — via `curl`, a Python `requests`
test suite, **and** a two-browser Playwright test where one user's message,
typing indicator, and emoji reaction appeared live on the other user's
screen with zero manual refresh:

- **Auth**: email+password register/login, phone-number OTP login
  (2-step, fully working — see note below), JWT sessions, device/session
  list + revoke, logout
- **Profile**: avatar upload, bio, username, privacy toggles (last seen,
  profile photo, read receipts)
- **Messaging**: 1:1 chats, group chats, text + image + file messages,
  reply, forward, edit, delete-for-me, delete-for-everyone, pin, star,
  emoji reactions, message search
- **Real-time**: instant delivery, typing indicators, online/offline +
  last-seen presence, delivered/read receipts — all pushed live via
  Server-Sent Events, no polling
- **Chat management**: mute, archive, pin chat, add/remove group members,
  contacts + block list
- **Security basics**: JWT auth on every endpoint, password hashing
  (Werkzeug/PBKDF2), app-lock PIN, per-device session revocation
- **Admin panel (API)**: user list/disable/enable/promote, analytics
  summary, content reports + moderation queue
- **UI**: onboarding, phone/email auth, profile setup, chat list with
  search/filter tabs, chat window with context-menu actions, settings
  drawer, dark/light theme, fully responsive down to a 390px mobile
  viewport

## 3. Two things are intentionally stubs, and why

- **Google / Apple login** (`POST /api/auth/google`, `/api/auth/apple`)
  return a clear `501` explaining what's missing. Real OAuth needs a
  registered client ID and a live call to Google/Apple's servers — not
  something that can be faked. The comment in `auth_routes.py` says
  exactly what to wire up (verify the provider's ID token server-side,
  then upsert a user + issue our own JWT — the same pattern already used
  by phone-OTP login).
- **Phone OTP delivery**: the code is generated and verified for real, but
  since there's no SMS gateway account here, the code is returned in the
  API response (clearly marked `debugCode`) instead of texted. Swap
  `send_otp_via_sms()` in `auth.py` for a Twilio/SNS call and remove that
  field — the rest of the flow doesn't change.

## 4. Why Flask + SQLite + SSE instead of FastAPI + Postgres + Redis + WebSockets

The original spec's stack is the right call for a production app — but
this was built in an **offline sandbox with no way to `pip install`
anything not already present**. Flask, SQLite, and Server-Sent Events are
what could actually be installed and *proven to work end-to-end* here,
rather than handing you FastAPI code that's never been run once.

The good news: the architecture translates directly, feature-for-feature:

| This build | Production target | What changes |
|---|---|---|
| Flask | FastAPI | Same route logic, async instead of sync |
| SQLite (`sqlite3`) | PostgreSQL | Swap the connection helper for SQLAlchemy + `DATABASE_URL`; the `CREATE TABLE` statements in `database.py` are already ~95% valid Postgres |
| In-process pub/sub (`realtime.py`) | Redis Pub/Sub | Same publish/subscribe shape, just backed by `PUBLISH`/`SUBSCRIBE` so multiple backend instances can deliver to any client |
| Server-Sent Events | WebSockets | Event payloads (JSON with a `"type"` field) stay identical; only the transport changes, so the frontend barely changes |
| Local disk uploads | S3 / Cloudinary | `media_routes.py`'s `POST /upload -> {url}` shape stays the same; only the storage call inside changes |

## 5. Honest scope: what's NOT built yet

This is a strong, working **core** — not the full spec, which is
genuinely a multi-month, multi-person build (that's not an exaggeration:
WhatsApp/Telegram-class apps have entire teams). Not included in this
pass:

- **Flutter mobile app.** The spec's tech stack calls for Flutter (Dart);
  this build is a Python backend + web frontend instead, since "sab
  Python mein" was requested and Dart isn't Python. The REST + SSE API
  here is exactly what a Flutter app would call — a `dio`/`http` client
  for the REST endpoints and an SSE client (or upgrade to WebSockets) for
  real-time — so the backend doesn't need to change to add a Flutter
  client later.
- **Voice/video calls, screen sharing.** Needs WebRTC signaling + STUN/TURN
  servers and real devices to test against — not something verifiable in
  this environment.
- **Stories/Status, Channels, Communities, Broadcast lists.** Straightforward
  to add on top of the existing `messages`/`chats` tables (a `stories`
  table with a 24h expiry job, and a `channel` chat type with
  broadcast-only permissions) — not built in this pass.
- **Push notifications (FCM).** Needs a Firebase project + device tokens
  from a real mobile app to test against.
- **Docker / CI-CD / Nginx / multi-instance deployment.** Not written yet
  — happy to add a `Dockerfile` + `docker-compose.yml` (Postgres + Redis +
  backend + Nginx) as boilerplate if useful, but it can't be *tested*
  here without those services.
- **Admin panel UI.** The admin *API* (user management, reports,
  analytics) is built and tested; there's no dashboard frontend for it yet.

## 6. Suggested next steps, in order

1. Point `DATABASE_URL` at Postgres and swap `database.py`'s raw
   `sqlite3` calls for SQLAlchemy (or keep raw SQL with `psycopg2` — the
   schema needs almost no changes).
2. Move real-time from SSE to WebSockets + Redis Pub/Sub once you have
   network access to install them (this removes the "single process
   only" limitation of the current `realtime.py`).
3. Stand up the Flutter app against the existing REST/SSE API.
4. Add WebRTC calling once you have TURN/STUN infrastructure.
5. Wire up real Google/Apple OAuth and an SMS gateway (Twilio) using the
   stub comments already in `auth_routes.py`.
6. Containerize (Docker + Nginx) once the above are in place.
