/* =========================================================
   api.js — LinkUp API client
========================================================= */
const API_BASE = "http://localhost:5000/api";

const Session = {
  get token() { return localStorage.getItem("linkup_token"); },
  set token(v) { v ? localStorage.setItem("linkup_token", v) : localStorage.removeItem("linkup_token"); },
  get sessionId() { return localStorage.getItem("linkup_session_id"); },
  set sessionId(v) { v ? localStorage.setItem("linkup_session_id", v) : localStorage.removeItem("linkup_session_id"); },
  get user() {
    const raw = localStorage.getItem("linkup_user");
    return raw ? JSON.parse(raw) : null;
  },
  set user(v) { v ? localStorage.setItem("linkup_user", JSON.stringify(v)) : localStorage.removeItem("linkup_user"); },
  clear() {
    localStorage.removeItem("linkup_token");
    localStorage.removeItem("linkup_session_id");
    localStorage.removeItem("linkup_user");
  }
};

async function api(path, { method = "GET", body, isForm = false } = {}) {
  const headers = {};
  if (Session.token) headers["Authorization"] = `Bearer ${Session.token}`;
  if (!isForm && body !== undefined) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(API_BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : (isForm ? body : JSON.stringify(body)),
    });
  } catch (e) {
    throw new Error("Cannot reach LinkUp backend. Is `python run.py` running on port 5000?");
  }

  let data = null;
  try { data = await res.json(); } catch (e) { /* non-json response, e.g. binary */ }

  if (!res.ok) {
    throw new Error((data && data.error) || `Request failed (${res.status})`);
  }
  return data;
}

const Api = {
  // ---- Auth ----
  register: (payload) => api("/auth/register", { method: "POST", body: payload }),
  login: (payload) => api("/auth/login", { method: "POST", body: payload }),
  requestOtp: (phone) => api("/auth/otp/request", { method: "POST", body: { phone } }),
  verifyOtp: (phone, code) => api("/auth/otp/verify", { method: "POST", body: { phone, code } }),
  googleLogin: () => api("/auth/google", { method: "POST", body: {} }),
  appleLogin: () => api("/auth/apple", { method: "POST", body: {} }),
  logout: () => api("/auth/logout", { method: "POST", body: { sessionId: Session.sessionId } }),

  // ---- Users ----
  getMe: () => api("/users/me"),
  updateMe: (payload) => api("/users/me", { method: "PUT", body: payload }),
  searchUsers: (q) => api(`/users/search?q=${encodeURIComponent(q)}`),
  getUser: (id) => api(`/users/${id}`),
  addContact: (id) => api(`/users/contacts/${id}`, { method: "POST" }),
  listContacts: () => api("/users/contacts"),
  blockContact: (id) => api(`/users/contacts/${id}/block`, { method: "POST" }),
  unblockContact: (id) => api(`/users/contacts/${id}/unblock`, { method: "POST" }),
  listSessions: () => api("/users/me/sessions"),
  revokeSession: (id) => api(`/users/me/sessions/${id}`, { method: "DELETE" }),
  setAppLock: (pin) => api("/users/me/app-lock", { method: "POST", body: { pin } }),
  verifyAppLock: (pin) => api("/users/me/app-lock/verify", { method: "POST", body: { pin } }),

  // ---- Chats ----
  listChats: () => api("/chats"),
  createDirectChat: (userId) => api("/chats/direct", { method: "POST", body: { userId } }),
  createGroupChat: (name, memberIds) => api("/chats/group", { method: "POST", body: { name, memberIds } }),
  getChat: (id) => api(`/chats/${id}`),
  updateChatSettings: (id, payload) => api(`/chats/${id}/settings`, { method: "PUT", body: payload }),
  addGroupMember: (chatId, userId) => api(`/chats/${chatId}/members`, { method: "POST", body: { userId } }),
  removeGroupMember: (chatId, userId) => api(`/chats/${chatId}/members/${userId}`, { method: "DELETE" }),
  sendTyping: (chatId) => api(`/chats/${chatId}/typing`, { method: "POST", body: {} }),
  markRead: (chatId) => api(`/chats/${chatId}/read`, { method: "POST", body: {} }),

  // ---- Messages ----
  listMessages: (chatId, before) => api(`/chats/${chatId}/messages${before ? `?before=${encodeURIComponent(before)}` : ""}`),
  sendMessage: (chatId, payload) => api(`/chats/${chatId}/messages`, { method: "POST", body: payload }),
  editMessage: (id, content) => api(`/messages/${id}`, { method: "PUT", body: { content } }),
  deleteMessage: (id, mode) => api(`/messages/${id}?mode=${mode}`, { method: "DELETE" }),
  reactMessage: (id, emoji) => api(`/messages/${id}/react`, { method: "POST", body: { emoji } }),
  unreactMessage: (id) => api(`/messages/${id}/react`, { method: "DELETE" }),
  pinMessage: (id, pinned) => api(`/messages/${id}/pin`, { method: "POST", body: { pinned } }),
  starMessage: (id, starred) => api(`/messages/${id}/star`, { method: "POST", body: { starred } }),
  listStarred: () => api("/messages/starred"),
  searchMessages: (q) => api(`/messages/search?q=${encodeURIComponent(q)}`),

  // ---- Media ----
  uploadMedia: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api("/media/upload", { method: "POST", body: fd, isForm: true });
  },
  mediaUrl: (relativeUrl) => `http://localhost:5000${relativeUrl}`,

  // ---- Reports ----
  submitReport: (payload) => api("/reports", { method: "POST", body: payload }),
};

// ---------------- Real-time stream (SSE) ----------------
const RealTime = {
  _source: null,
  listeners: {},

  connect() {
    if (this._source) this._source.close();
    if (!Session.token) return;
    this._source = new EventSource(`${API_BASE}/stream?token=${encodeURIComponent(Session.token)}`);

    const types = [
      "connected", "new_message", "message_edited", "message_deleted",
      "reaction_updated", "message_pinned", "read_receipt", "typing",
      "presence_update", "new_chat", "added_to_group", "removed_from_group", "force_logout",
    ];
    types.forEach((type) => {
      this._source.addEventListener(type, (e) => {
        let data = {};
        try { data = JSON.parse(e.data); } catch (err) {}
        (this.listeners[type] || []).forEach((cb) => cb(data));
      });
    });

    this._source.onerror = () => {
      // browser auto-retries EventSource by default; nothing to do here.
    };
  },

  on(type, cb) {
    this.listeners[type] = this.listeners[type] || [];
    this.listeners[type].push(cb);
  },

  disconnect() {
    if (this._source) { this._source.close(); this._source = null; }
    this.listeners = {};
  },
};
