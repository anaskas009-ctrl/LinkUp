/* =========================================================
   app.js — LinkUp application logic
========================================================= */
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  chats: [],
  activeChatId: null,
  activeChatDetail: null,
  messages: {},        // chatId -> [messages]
  replyTarget: null,
  chatFilter: "all",
  typingUsers: {},      // chatId -> { userId: name }
  typingTimeout: {},
  pendingOtpPhone: null,
  onboardStep: 0,
};

function showView(id) {
  $$(".view").forEach((v) => v.classList.remove("active"));
  $(`#${id}`).classList.add("active");
}

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2600);
}

function initials(name) {
  if (!name) return "?";
  return name.trim().split(/\s+/).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}

function timeAgo(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const diffMs = Date.now() - d.getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "now";
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d`;
  return d.toLocaleDateString();
}

function formatClock(iso) {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function avatarHTML(user, size) {
  if (user && user.avatarUrl) {
    return `<img src="${user.avatarUrl.startsWith('/api') ? Api.mediaUrl(user.avatarUrl) : user.avatarUrl}" alt="">`;
  }
  return initials(user ? (user.fullName || user.name || user.username) : "?");
}

/* =========================================================
   ONBOARDING
========================================================= */
const ONBOARD_SLIDES = [
  { title: "Welcome to LinkUp", sub: "Fast, secure, real-time messaging — built for people who value their time and their privacy.", cta: "Get Started" },
  { title: "Real conversations, real-time", sub: "Typing indicators, read receipts, reactions, and instant delivery — every message lands the moment you send it.", cta: "Next" },
  { title: "Your data, your control", sub: "Privacy settings, app-lock, session management — you decide who sees what.", cta: "Let's Go" },
];

function renderOnboardSlide() {
  const s = ONBOARD_SLIDES[state.onboardStep];
  $("#onboardTitle").textContent = s.title;
  $("#onboardSub").textContent = s.sub;
  $("#onboardNextBtn").textContent = s.cta;
  $("#onboardSkipBtn").classList.toggle("hidden", state.onboardStep === ONBOARD_SLIDES.length - 1);
  $$("#onboardDots span").forEach((dot, i) => dot.classList.toggle("active", i === state.onboardStep));
}

$("#onboardNextBtn").onclick = () => {
  if (state.onboardStep < ONBOARD_SLIDES.length - 1) {
    state.onboardStep += 1;
    renderOnboardSlide();
  } else {
    showView("authView");
  }
};
$("#onboardSkipBtn").onclick = () => showView("authView");

/* =========================================================
   AUTH
========================================================= */
function showAuthError(msg) {
  const el = $("#authError");
  el.textContent = msg;
  el.classList.add("show");
}
function clearAuthError() { $("#authError").classList.remove("show"); }

$$(".auth-tabs")[0].querySelectorAll(".auth-tab").forEach((tab) => {
  tab.onclick = () => {
    $$(".auth-tabs")[0].querySelectorAll(".auth-tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    clearAuthError();
    if (tab.dataset.tab === "phone") {
      $("#phoneForm").classList.remove("hidden");
      $("#emailForm").classList.add("hidden");
    } else {
      $("#phoneForm").classList.add("hidden");
      $("#emailForm").classList.remove("hidden");
    }
  };
});

let emailMode = "login";
document.querySelectorAll('[data-emailmode]').forEach((tab) => {
  tab.onclick = () => {
    document.querySelectorAll('[data-emailmode]').forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    emailMode = tab.dataset.emailmode;
    $("#emailRegisterFields").classList.toggle("hidden", emailMode !== "register");
    $("#emailSubmitBtn").textContent = emailMode === "register" ? "Create Account" : "Log In";
  };
});

$("#sendOtpBtn").onclick = async () => {
  clearAuthError();
  const phone = $("#phoneInput").value.trim();
  if (phone.length < 8) return showAuthError("Enter a valid phone number.");
  $("#sendOtpBtn").disabled = true;
  try {
    const res = await Api.requestOtp(phone);
    state.pendingOtpPhone = phone;
    $("#otpPhoneLabel").textContent = phone;
    $("#phoneStep").classList.add("hidden");
    $("#otpStep").classList.remove("hidden");
    // debugCode only exists because there's no real SMS gateway wired up in this demo environment
    $("#otpDebugHint").textContent = res.debugCode ? `Demo mode — your code is ${res.debugCode}` : "";
  } catch (e) {
    showAuthError(e.message);
  } finally {
    $("#sendOtpBtn").disabled = false;
  }
};

$("#backToPhoneBtn").onclick = () => {
  $("#otpStep").classList.add("hidden");
  $("#phoneStep").classList.remove("hidden");
  clearAuthError();
};

$("#verifyOtpBtn").onclick = async () => {
  clearAuthError();
  const code = $("#otpInput").value.trim();
  if (code.length !== 6) return showAuthError("Enter the 6-digit code.");
  $("#verifyOtpBtn").disabled = true;
  try {
    const res = await Api.verifyOtp(state.pendingOtpPhone, code);
    completeLogin(res, res.isNewUser);
  } catch (e) {
    showAuthError(e.message);
  } finally {
    $("#verifyOtpBtn").disabled = false;
  }
};

$("#emailSubmitBtn").onclick = async () => {
  clearAuthError();
  const identifier = $("#emailOrUsername").value.trim();
  const password = $("#emailPassword").value;
  if (!identifier || password.length < 6) return showAuthError("Fill in all fields (password ≥ 6 chars).");

  $("#emailSubmitBtn").disabled = true;
  try {
    let res;
    if (emailMode === "register") {
      const fullName = $("#regFullName").value.trim();
      const username = $("#regUsername").value.trim();
      if (!username || !fullName) return showAuthError("Full name and username are required.");
      res = await Api.register({ username, password, fullName, email: identifier.includes("@") ? identifier : undefined });
      completeLogin(res, true);
    } else {
      res = await Api.login({ username: identifier, email: identifier, password });
      completeLogin(res, false);
    }
  } catch (e) {
    showAuthError(e.message);
  } finally {
    $("#emailSubmitBtn").disabled = false;
  }
};

$("#googleLoginBtn").onclick = async () => {
  try { await Api.googleLogin(); }
  catch (e) { toast(e.message); }
};
$("#appleLoginBtn").onclick = async () => {
  try { await Api.appleLogin(); }
  catch (e) { toast(e.message); }
};

function completeLogin(res, isNewUser) {
  Session.token = res.token;
  Session.sessionId = res.sessionId;
  Session.user = res.user;
  if (isNewUser) {
    showProfileSetup();
  } else {
    enterApp();
  }
}

/* =========================================================
   PROFILE SETUP
========================================================= */
let pendingAvatarUrl = null;

function showProfileSetup() {
  const u = Session.user;
  $("#setupUsername").value = u.username || "";
  $("#setupBio").value = u.bio || "";
  showView("profileSetupView");
}

$("#avatarUpload").onclick = () => $("#avatarFileInput").click();
$("#avatarFileInput").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    const res = await Api.uploadMedia(file);
    pendingAvatarUrl = res.url;
    $("#avatarPreview").src = Api.mediaUrl(res.url);
    $("#avatarPreview").classList.remove("hidden");
    $("#avatarPlaceholder").classList.add("hidden");
  } catch (err) {
    toast(err.message);
  }
};

$("#finishSetupBtn").onclick = async () => {
  const bio = $("#setupBio").value.trim();
  try {
    const payload = { bio };
    if (pendingAvatarUrl) payload.avatarUrl = pendingAvatarUrl;
    const updated = await Api.updateMe(payload);
    Session.user = updated;
    enterApp();
  } catch (e) {
    toast(e.message);
  }
};

/* =========================================================
   APP ENTRY
========================================================= */
async function enterApp() {
  showView("mainView");
  RealTime.connect();
  bindRealtimeHandlers();
  await refreshMe();
  await loadChats();
}

async function refreshMe() {
  try {
    const me = await Api.getMe();
    Session.user = me;
    renderSettingsProfile(me);
  } catch (e) { /* token might be stale */ }
}

function renderSettingsProfile(me) {
  $("#settingsAvatar").innerHTML = avatarHTML(me);
  $("#settingsName").textContent = me.fullName;
  $("#settingsUsername").textContent = "@" + me.username;
  $("#settingsBioInput").value = me.bio || "";
  $("#toggleReadReceipts").classList.toggle("on", !!me.privacy.readReceipts);
}

/* =========================================================
   CHAT LIST
========================================================= */
async function loadChats() {
  try {
    state.chats = await Api.listChats();
    renderChatList();
  } catch (e) {
    toast(e.message);
  }
}

function filteredChats() {
  let list = state.chats;
  const q = $("#chatSearchInput").value.trim().toLowerCase();
  if (state.chatFilter === "unread") list = list.filter((c) => c.unreadCount > 0);
  else if (state.chatFilter === "groups") list = list.filter((c) => c.type === "group");
  else if (state.chatFilter === "archived") list = list.filter((c) => c.isArchived);
  else list = list.filter((c) => !c.isArchived);

  if (q) list = list.filter((c) => (c.name || "").toLowerCase().includes(q));
  return list;
}

function renderChatList() {
  const list = filteredChats();
  const el = $("#chatList");
  if (!list.length) {
    el.innerHTML = `<div class="empty-state"><div class="icon">👋</div><div>No chats here yet</div></div>`;
    return;
  }
  el.innerHTML = list.map((c) => {
    const isOnline = c.otherUser && c.otherUser.isOnline;
    const preview = c.lastMessage
      ? (c.lastMessage.type === "text" ? c.lastMessage.content : `📎 ${c.lastMessage.type}`)
      : "No messages yet";
    return `
    <div class="chat-item ${c.id === state.activeChatId ? "active" : ""}" data-chat-id="${c.id}">
      <div class="avatar">
        ${avatarHTML(c.type === "direct" ? c.otherUser : { fullName: c.name })}
        ${c.type === "direct" ? `<span class="status-dot ${isOnline ? "online" : ""}"></span>` : ""}
      </div>
      <div class="chat-item-body">
        <div class="chat-item-top">
          <div class="chat-item-name">${c.isPinned ? "📌 " : ""}${escapeHtml(c.name || "Unnamed")}</div>
          <div class="chat-item-time">${c.lastMessage ? timeAgo(c.lastMessage.createdAt) : ""}</div>
        </div>
        <div class="chat-item-preview">
          <div class="chat-item-msg">${c.isMuted ? "🔇 " : ""}${escapeHtml(preview)}</div>
          ${c.unreadCount > 0 ? `<div class="unread-badge">${c.unreadCount}</div>` : ""}
        </div>
      </div>
    </div>`;
  }).join("");

  $$(".chat-item").forEach((item) => {
    item.onclick = () => openChat(item.dataset.chatId);
  });
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}

$("#chatSearchInput").oninput = () => renderChatList();
$$(".tab-chip").forEach((chip) => {
  chip.onclick = () => {
    $$(".tab-chip").forEach((c) => c.classList.remove("active"));
    chip.classList.add("active");
    state.chatFilter = chip.dataset.filter;
    renderChatList();
  };
});

/* =========================================================
   CHAT WINDOW
========================================================= */
async function openChat(chatId) {
  state.activeChatId = chatId;
  state.replyTarget = null;
  $("#noChatSelected").classList.add("hidden");
  $("#activeChatUI").classList.remove("hidden");
  $("#chatPanel").classList.add("mobile-active");
  renderChatList();

  try {
    const detail = await Api.getChat(chatId);
    state.activeChatDetail = detail;
    renderChatHeader(detail);

    const messages = await Api.listMessages(chatId);
    state.messages[chatId] = messages;
    renderMessages(chatId);
    renderPinnedBanner(detail, messages);

    await Api.markRead(chatId);
    const chatIdx = state.chats.findIndex((c) => c.id === chatId);
    if (chatIdx >= 0) state.chats[chatIdx].unreadCount = 0;
    renderChatList();
  } catch (e) {
    toast(e.message);
  }
}

function renderChatHeader(detail) {
  const other = detail.type === "direct" ? detail.otherUser : null;
  $("#chatHeaderAvatar").innerHTML = avatarHTML(detail.type === "direct" ? other : { fullName: detail.name });
  $("#chatHeaderName").textContent = detail.name || "Unnamed";
  if (detail.type === "group") {
    $("#chatHeaderStatus").textContent = `${detail.memberCount} members`;
  } else if (other) {
    $("#chatHeaderStatus").textContent = other.isOnline ? "Online" : (other.lastSeen ? `Last seen ${timeAgo(other.lastSeen)} ago` : "Offline");
  }
}

function renderPinnedBanner(detail, messages) {
  const pinned = messages.find((m) => m.isPinned && !m.isDeletedForEveryone);
  const wrap = $("#pinnedBannerWrap");
  if (!pinned) { wrap.innerHTML = ""; return; }
  wrap.innerHTML = `<div class="pinned-banner">📌 <b>Pinned:</b> ${escapeHtml((pinned.content || "").slice(0, 60))}</div>`;
}

function renderMessages(chatId) {
  const messages = state.messages[chatId] || [];
  const me = Session.user;
  const area = $("#messagesArea");
  area.innerHTML = messages.filter((m) => !m.isDeletedForMe).map((m) => renderMessageRow(m, me)).join("");
  area.scrollTop = area.scrollHeight;

  $$(".msg-bubble").forEach((el) => {
    el.oncontextmenu = (e) => { e.preventDefault(); openMessageMenu(e, el.dataset.msgId); };
    let pressTimer;
    el.addEventListener("touchstart", () => { pressTimer = setTimeout(() => openMessageMenu({ clientX: 150, clientY: 300 }, el.dataset.msgId), 500); });
    el.addEventListener("touchend", () => clearTimeout(pressTimer));
  });
}

function renderMessageRow(m, me) {
  const mine = m.senderId === me.id;
  const otherStatus = Object.values(m.statuses || {})[0];
  let ticks = "";
  if (mine) {
    if (otherStatus && otherStatus.readAt) ticks = "✓✓";
    else if (otherStatus && otherStatus.deliveredAt) ticks = "✓✓";
    else ticks = "✓";
  }
  const reactionsHtml = Object.entries(m.reactions || {}).map(([emoji, users]) =>
    `<span class="reaction-pill">${emoji} ${users.length}</span>`
  ).join("");

  let bodyHtml = "";
  if (m.isDeletedForEveryone) {
    bodyHtml = `<i style="opacity:.6;">This message was deleted</i>`;
  } else if (m.type === "image" && m.mediaUrl) {
    bodyHtml = `<img class="msg-image" src="${Api.mediaUrl(m.mediaUrl)}">${m.content ? escapeHtml(m.content) : ""}`;
  } else if (m.mediaUrl) {
    bodyHtml = `<div class="msg-file">📄 <a href="${Api.mediaUrl(m.mediaUrl)}" target="_blank" style="text-decoration:underline;">${escapeHtml(m.content || "Attachment")}</a></div>`;
  } else {
    bodyHtml = escapeHtml(m.content || "");
  }

  const replyHtml = m.replyTo
    ? `<div class="msg-reply-preview">${escapeHtml((m.replyTo.content || "").slice(0, 80))}</div>`
    : "";
  const forwardedTag = m.forwarded ? `<div style="font-size:11px;opacity:.7;margin-bottom:2px;">↪ Forwarded</div>` : "";

  return `
  <div class="msg-row ${mine ? "mine" : ""}">
    <div class="msg-bubble" data-msg-id="${m.id}">
      ${m.isPinned ? '<span class="msg-pin-icon">📌</span>' : ""}
      ${forwardedTag}
      ${replyHtml}
      ${bodyHtml}
      <div class="msg-meta">
        ${m.isStarred ? "⭐" : ""}
        ${m.editedAt ? '<span class="msg-edited-tag">edited</span>' : ""}
        <span>${formatClock(m.createdAt)}</span>
        <span>${ticks}</span>
      </div>
      ${reactionsHtml ? `<div class="msg-reactions">${reactionsHtml}</div>` : ""}
    </div>
  </div>`;
}

/* -------- Message context menu -------- */
let activeCtxMenu = null;
function closeCtxMenu() {
  if (activeCtxMenu) { activeCtxMenu.remove(); activeCtxMenu = null; }
}
document.addEventListener("click", (e) => {
  if (activeCtxMenu && !activeCtxMenu.contains(e.target)) closeCtxMenu();
});

function openMessageMenu(e, msgId) {
  closeCtxMenu();
  const messages = state.messages[state.activeChatId] || [];
  const msg = messages.find((m) => m.id === msgId);
  if (!msg || msg.isDeletedForEveryone) return;
  const mine = msg.senderId === Session.user.id;

  const menu = document.createElement("div");
  menu.className = "ctx-menu glass";
  menu.style.left = Math.min(e.clientX, window.innerWidth - 200) + "px";
  menu.style.top = Math.min(e.clientY, window.innerHeight - 320) + "px";

  const EMOJIS = ["❤️", "😂", "👍", "😮", "😢", "🙏"];
  menu.innerHTML = `
    <div class="emoji-row">${EMOJIS.map((em) => `<span data-emoji="${em}">${em}</span>`).join("")}</div>
    <div class="ctx-item" data-action="reply">↩️ Reply</div>
    <div class="ctx-item" data-action="forward">↪️ Forward</div>
    ${mine ? '<div class="ctx-item" data-action="edit">✏️ Edit</div>' : ""}
    <div class="ctx-item" data-action="star">${msg.isStarred ? "⭐ Unstar" : "⭐ Star"}</div>
    <div class="ctx-item" data-action="pin">${msg.isPinned ? "📌 Unpin" : "📌 Pin"}</div>
    <div class="ctx-item danger" data-action="delete-me">🗑️ Delete for me</div>
    ${mine ? '<div class="ctx-item danger" data-action="delete-everyone">🗑️ Delete for everyone</div>' : ""}
  `;
  document.body.appendChild(menu);
  activeCtxMenu = menu;

  menu.querySelectorAll("[data-emoji]").forEach((em) => {
    em.onclick = async () => { await Api.reactMessage(msgId, em.dataset.emoji); closeCtxMenu(); };
  });
  menu.querySelectorAll("[data-action]").forEach((item) => {
    item.onclick = () => handleMenuAction(item.dataset.action, msg);
  });
}

async function handleMenuAction(action, msg) {
  closeCtxMenu();
  try {
    if (action === "reply") {
      state.replyTarget = msg;
      renderReplyBanner();
      $("#messageInput").focus();
    } else if (action === "forward") {
      openNewChatModal(true, msg);
    } else if (action === "edit") {
      const newContent = prompt("Edit message:", msg.content);
      if (newContent && newContent.trim()) {
        const updated = await Api.editMessage(msg.id, newContent.trim());
        upsertMessage(updated);
      }
    } else if (action === "star") {
      await Api.starMessage(msg.id, !msg.isStarred);
      msg.isStarred = !msg.isStarred;
      renderMessages(state.activeChatId);
    } else if (action === "pin") {
      await Api.pinMessage(msg.id, !msg.isPinned);
      msg.isPinned = !msg.isPinned;
      renderMessages(state.activeChatId);
      renderPinnedBanner(state.activeChatDetail, state.messages[state.activeChatId]);
    } else if (action === "delete-me") {
      await Api.deleteMessage(msg.id, "me");
      state.messages[state.activeChatId] = state.messages[state.activeChatId].filter((m) => m.id !== msg.id);
      renderMessages(state.activeChatId);
    } else if (action === "delete-everyone") {
      await Api.deleteMessage(msg.id, "everyone");
      msg.isDeletedForEveryone = true;
      msg.content = null;
      renderMessages(state.activeChatId);
    }
  } catch (e) {
    toast(e.message);
  }
}

function upsertMessage(msg) {
  const list = state.messages[msg.chatId] || [];
  const idx = list.findIndex((m) => m.id === msg.id);
  if (idx >= 0) list[idx] = msg; else list.push(msg);
  state.messages[msg.chatId] = list;
  if (msg.chatId === state.activeChatId) renderMessages(msg.chatId);
}

/* -------- Reply banner -------- */
function renderReplyBanner() {
  const wrap = $("#replyBannerWrap");
  if (!state.replyTarget) { wrap.innerHTML = ""; return; }
  wrap.innerHTML = `
    <div class="reply-banner">
      <div>↩️ Replying to: ${escapeHtml((state.replyTarget.content || "").slice(0, 50))}</div>
      <button class="btn-icon" id="cancelReplyBtn" style="width:24px;height:24px;">✕</button>
    </div>`;
  $("#cancelReplyBtn").onclick = () => { state.replyTarget = null; renderReplyBanner(); };
}

/* -------- Composer: send message + typing -------- */
let typingSentAt = 0;
$("#messageInput").addEventListener("input", (e) => {
  e.target.style.height = "auto";
  e.target.style.height = Math.min(e.target.scrollHeight, 110) + "px";
  if (state.activeChatId && Date.now() - typingSentAt > 2000) {
    typingSentAt = Date.now();
    Api.sendTyping(state.activeChatId).catch(() => {});
  }
});
$("#messageInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendCurrentMessage();
  }
});
$("#sendBtn").onclick = sendCurrentMessage;

async function sendCurrentMessage() {
  const input = $("#messageInput");
  const content = input.value.trim();
  if (!content || !state.activeChatId) return;
  input.value = "";
  input.style.height = "auto";
  try {
    const payload = { type: "text", content };
    if (state.replyTarget) payload.replyToId = state.replyTarget.id;
    const msg = await Api.sendMessage(state.activeChatId, payload);
    state.replyTarget = null;
    renderReplyBanner();
    upsertMessage(msg);
    await loadChats();
  } catch (e) {
    toast(e.message);
  }
}

$("#attachBtn").onclick = () => $("#fileInput").click();
$("#fileInput").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file || !state.activeChatId) return;
  try {
    const uploaded = await Api.uploadMedia(file);
    const type = file.type.startsWith("image/") ? "image" : "file";
    const msg = await Api.sendMessage(state.activeChatId, {
      type, mediaUrl: uploaded.url, content: file.name,
    });
    upsertMessage(msg);
    await loadChats();
  } catch (err) {
    toast(err.message);
  }
  e.target.value = "";
};

$("#emojiBtn").onclick = () => {
  const emojis = ["😀", "😂", "❤️", "👍", "🎉", "🔥", "😢", "🙏", "😎", "🥳"];
  const pick = emojis[Math.floor(Math.random() * emojis.length)];
  $("#messageInput").value += pick;
};

$("#mobileBackBtn").onclick = () => $("#chatPanel").classList.remove("mobile-active");

/* =========================================================
   REAL-TIME EVENT HANDLERS
========================================================= */
function bindRealtimeHandlers() {
  RealTime.on("new_message", ({ message }) => {
    const list = state.messages[message.chatId] || [];
    if (!list.find((m) => m.id === message.id)) list.push(message);
    state.messages[message.chatId] = list;
    if (message.chatId === state.activeChatId) {
      renderMessages(message.chatId);
      Api.markRead(message.chatId).catch(() => {});
    } else {
      toast(`New message from ${message.senderId === Session.user.id ? "you" : "a contact"}`);
    }
    loadChats();
  });

  RealTime.on("message_edited", ({ message }) => upsertMessage(message));

  RealTime.on("message_deleted", ({ messageId, chatId }) => {
    const list = state.messages[chatId] || [];
    const m = list.find((x) => x.id === messageId);
    if (m) { m.isDeletedForEveryone = true; m.content = null; }
    if (chatId === state.activeChatId) renderMessages(chatId);
  });

  RealTime.on("reaction_updated", ({ messageId, chatId, reactions }) => {
    const list = state.messages[chatId] || [];
    const m = list.find((x) => x.id === messageId);
    if (m) { m.reactions = reactions; }
    if (chatId === state.activeChatId) renderMessages(chatId);
  });

  RealTime.on("message_pinned", ({ messageId, chatId, pinned }) => {
    const list = state.messages[chatId] || [];
    const m = list.find((x) => x.id === messageId);
    if (m) m.isPinned = pinned;
    if (chatId === state.activeChatId) {
      renderMessages(chatId);
      renderPinnedBanner(state.activeChatDetail, list);
    }
  });

  RealTime.on("read_receipt", ({ chatId, messageIds }) => {
    const list = state.messages[chatId] || [];
    messageIds.forEach((id) => {
      const m = list.find((x) => x.id === id);
      if (m) Object.values(m.statuses || {}).forEach((s) => { s.readAt = new Date().toISOString(); });
    });
    if (chatId === state.activeChatId) renderMessages(chatId);
  });

  RealTime.on("typing", ({ chatId, userId, userName }) => {
    if (chatId !== state.activeChatId) return;
    state.typingUsers[chatId] = userName;
    $("#typingIndicator").innerHTML = `<div class="typing-dots"><span></span><span></span><span></span></div> ${escapeHtml(userName)} is typing`;
    clearTimeout(state.typingTimeout[chatId]);
    state.typingTimeout[chatId] = setTimeout(() => {
      $("#typingIndicator").innerHTML = "";
    }, 3000);
  });

  RealTime.on("presence_update", ({ userId, isOnline, lastSeen }) => {
    state.chats.forEach((c) => {
      if (c.otherUser && c.otherUser.id === userId) {
        c.otherUser.isOnline = isOnline;
        c.otherUser.lastSeen = lastSeen;
      }
    });
    renderChatList();
    if (state.activeChatDetail && state.activeChatDetail.otherUser && state.activeChatDetail.otherUser.id === userId) {
      state.activeChatDetail.otherUser.isOnline = isOnline;
      state.activeChatDetail.otherUser.lastSeen = lastSeen;
      renderChatHeader(state.activeChatDetail);
    }
  });

  RealTime.on("new_chat", () => loadChats());
  RealTime.on("added_to_group", () => loadChats());
  RealTime.on("removed_from_group", ({ chatId }) => {
    state.chats = state.chats.filter((c) => c.id !== chatId);
    renderChatList();
  });
  RealTime.on("force_logout", () => doLogout(true));
}

/* =========================================================
   NEW CHAT / GROUP MODALS
========================================================= */
let forwardTargetMsg = null;

function openNewChatModal(forForward = false, msg = null) {
  forwardTargetMsg = forForward ? msg : null;
  $("#newChatModal").classList.add("active");
  $("#userSearchInput").value = "";
  $("#userSearchResults").innerHTML = "";
}
$("#newChatBtn").onclick = () => openNewChatModal(false);
$("#closeNewChatModal").onclick = () => $("#newChatModal").classList.remove("active");

let userSearchDebounce;
$("#userSearchInput").oninput = (e) => {
  clearTimeout(userSearchDebounce);
  userSearchDebounce = setTimeout(async () => {
    const q = e.target.value.trim();
    if (q.length < 2) { $("#userSearchResults").innerHTML = ""; return; }
    try {
      const users = await Api.searchUsers(q);
      $("#userSearchResults").innerHTML = users.map((u) => `
        <div class="user-pick-row" data-user-id="${u.id}">
          <div class="avatar">${avatarHTML(u)}</div>
          <div>
            <div style="font-weight:600;font-size:14px;">${escapeHtml(u.fullName)}</div>
            <div style="font-size:12px;color:var(--muted);">@${escapeHtml(u.username)}</div>
          </div>
        </div>`).join("") || `<div style="color:var(--muted);font-size:13px;padding:10px;">No users found</div>`;

      $$("#userSearchResults .user-pick-row").forEach((row) => {
        row.onclick = async () => {
          try {
            const chat = await Api.createDirectChat(row.dataset.userId);
            $("#newChatModal").classList.remove("active");
            await loadChats();
            if (forwardTargetMsg) {
              await Api.sendMessage(chat.id, { type: "text", content: forwardTargetMsg.content, forwarded: true });
              forwardTargetMsg = null;
              await loadChats();
            }
            openChat(chat.id);
          } catch (err) { toast(err.message); }
        };
      });
    } catch (err) { toast(err.message); }
  }, 300);
};

$("#startGroupBtn").onclick = () => {
  $("#newChatModal").classList.remove("active");
  $("#newGroupModal").classList.add("active");
  $("#groupNameInput").value = "";
  $("#groupMemberSearchInput").value = "";
  $("#groupMemberResults").innerHTML = "";
};
$("#closeNewGroupModal").onclick = () => $("#newGroupModal").classList.remove("active");

let selectedGroupMembers = {};
$("#groupMemberSearchInput").oninput = (e) => {
  clearTimeout(userSearchDebounce);
  userSearchDebounce = setTimeout(async () => {
    const q = e.target.value.trim();
    if (q.length < 2) return;
    try {
      const users = await Api.searchUsers(q);
      $("#groupMemberResults").innerHTML = users.map((u) => `
        <div class="user-pick-row" data-user-id="${u.id}">
          <div class="avatar">${avatarHTML(u)}</div>
          <div style="flex:1;">
            <div style="font-weight:600;font-size:14px;">${escapeHtml(u.fullName)}</div>
            <div style="font-size:12px;color:var(--muted);">@${escapeHtml(u.username)}</div>
          </div>
          <input type="checkbox" ${selectedGroupMembers[u.id] ? "checked" : ""}>
        </div>`).join("");

      $$("#groupMemberResults .user-pick-row").forEach((row) => {
        row.onclick = (ev) => {
          const cb = row.querySelector("input");
          if (ev.target !== cb) cb.checked = !cb.checked;
          if (cb.checked) selectedGroupMembers[row.dataset.userId] = true;
          else delete selectedGroupMembers[row.dataset.userId];
        };
      });
    } catch (err) { toast(err.message); }
  }, 300);
};

$("#createGroupBtn").onclick = async () => {
  const name = $("#groupNameInput").value.trim();
  const memberIds = Object.keys(selectedGroupMembers);
  if (!name) return toast("Enter a group name");
  if (!memberIds.length) return toast("Add at least one member");
  try {
    const chat = await Api.createGroupChat(name, memberIds);
    selectedGroupMembers = {};
    $("#newGroupModal").classList.remove("active");
    await loadChats();
    openChat(chat.id);
  } catch (e) { toast(e.message); }
};

/* =========================================================
   SETTINGS DRAWER
========================================================= */
$("#openSettingsBtn").onclick = () => $("#settingsDrawer").classList.add("open");
$("#closeDrawerBtn").onclick = () => $("#settingsDrawer").classList.remove("open");

$("#saveProfileBtn").onclick = async () => {
  try {
    const updated = await Api.updateMe({ bio: $("#settingsBioInput").value.trim() });
    Session.user = updated;
    toast("Profile updated");
  } catch (e) { toast(e.message); }
};

$$(".theme-swatch").forEach((sw) => {
  sw.onclick = () => {
    $$(".theme-swatch").forEach((s) => s.classList.remove("selected"));
    sw.classList.add("selected");
    const theme = sw.dataset.themeChoice;
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("linkup_theme", theme);
  };
});
(function initTheme() {
  const saved = localStorage.getItem("linkup_theme") || "dark";
  document.documentElement.setAttribute("data-theme", saved);
  $$(".theme-swatch").forEach((s) => s.classList.toggle("selected", s.dataset.themeChoice === saved));
})();

$("#toggleReadReceipts").onclick = async function () {
  const newVal = !this.classList.contains("on");
  this.classList.toggle("on", newVal);
  try { await Api.updateMe({ privacy: { readReceipts: newVal } }); } catch (e) { toast(e.message); }
};

$("#toggleAppLock").onclick = function () {
  if (this.classList.contains("on")) {
    this.classList.remove("on");
    Api.setAppLock(null).catch(() => {});
  } else {
    $("#appLockModal").classList.add("active");
  }
};
$("#closeAppLockModal").onclick = () => $("#appLockModal").classList.remove("active");
$("#saveAppLockBtn").onclick = async () => {
  const pin = $("#appLockPinInput").value.trim();
  if (pin.length !== 4) return toast("Enter a 4-digit PIN");
  try {
    await Api.setAppLock(pin);
    $("#toggleAppLock").classList.add("on");
    $("#appLockModal").classList.remove("active");
    toast("App lock enabled");
  } catch (e) { toast(e.message); }
};

$("#openStarredBtn").onclick = async () => {
  $("#starredModal").classList.add("active");
  try {
    const starred = await Api.listStarred();
    $("#starredList").innerHTML = starred.length ? starred.map((m) => `
      <div style="padding:10px 0;border-bottom:1px solid var(--border);font-size:13.5px;">
        ${escapeHtml(m.content || "[media]")}
        <div style="font-size:11px;color:var(--muted);margin-top:3px;">${formatClock(m.createdAt)}</div>
      </div>`).join("") : `<div style="color:var(--muted);padding:14px 0;">No starred messages yet.</div>`;
  } catch (e) { toast(e.message); }
};
$("#closeStarredModal").onclick = () => $("#starredModal").classList.remove("active");

$("#openSessionsBtn").onclick = async () => {
  $("#sessionsModal").classList.add("active");
  try {
    const sessions = await Api.listSessions();
    $("#sessionsList").innerHTML = sessions.map((s) => `
      <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--border);">
        <div>
          <div style="font-size:13.5px;font-weight:600;">${escapeHtml(s.deviceName)}</div>
          <div style="font-size:11.5px;color:var(--muted);">${s.ipAddress || "unknown IP"} · active ${timeAgo(s.lastActive)} ago</div>
        </div>
        <button class="btn-text btn-danger-text" data-session-id="${s.id}">Revoke</button>
      </div>`).join("");
    $$("#sessionsList [data-session-id]").forEach((btn) => {
      btn.onclick = async () => { await Api.revokeSession(btn.dataset.sessionId); btn.closest("div").parentElement.remove(); };
    });
  } catch (e) { toast(e.message); }
};
$("#closeSessionsModal").onclick = () => $("#sessionsModal").classList.remove("active");

$("#chatInfoBtn").onclick = () => {
  const detail = state.activeChatDetail;
  if (!detail) return;
  $("#chatInfoTitle").textContent = detail.type === "group" ? detail.name : "Contact Info";
  const members = (detail.members || []).map((m) => `
    <div class="user-pick-row">
      <div class="avatar">${avatarHTML(m)}</div>
      <div>
        <div style="font-weight:600;font-size:14px;">${escapeHtml(m.fullName)} ${m.role === "admin" ? "👑" : ""}</div>
        <div style="font-size:12px;color:var(--muted);">@${escapeHtml(m.username)}</div>
      </div>
    </div>`).join("");
  $("#chatInfoBody").innerHTML = `
    <div style="margin-bottom:14px;">${members}</div>
    <div class="settings-row"><div class="row-label">🔇 Mute chat</div><div class="toggle ${detail.isMuted ? "on" : ""}" id="infoMuteToggle"></div></div>
    <div class="settings-row"><div class="row-label">📥 Archive chat</div><div class="toggle ${detail.isArchived ? "on" : ""}" id="infoArchiveToggle"></div></div>
    <div class="settings-row"><div class="row-label">📌 Pin chat</div><div class="toggle ${detail.isPinned ? "on" : ""}" id="infoPinToggle"></div></div>
  `;
  $("#infoMuteToggle").onclick = function () { toggleChatSetting(this, "isMuted"); };
  $("#infoArchiveToggle").onclick = function () { toggleChatSetting(this, "isArchived"); };
  $("#infoPinToggle").onclick = function () { toggleChatSetting(this, "isPinned"); };
  $("#chatInfoModal").classList.add("active");
};
$("#closeChatInfoModal").onclick = () => $("#chatInfoModal").classList.remove("active");

async function toggleChatSetting(el, key) {
  const newVal = !el.classList.contains("on");
  el.classList.toggle("on", newVal);
  try {
    await Api.updateChatSettings(state.activeChatId, { [key]: newVal });
    await loadChats();
  } catch (e) { toast(e.message); }
}

/* =========================================================
   LOGOUT
========================================================= */
$("#logoutBtn").onclick = () => doLogout(false);
async function doLogout(forced) {
  try { if (!forced) await Api.logout(); } catch (e) {}
  RealTime.disconnect();
  Session.clear();
  state.chats = [];
  state.messages = {};
  state.activeChatId = null;
  $("#settingsDrawer").classList.remove("open");
  showView("onboardingView");
  state.onboardStep = 0;
  renderOnboardSlide();
  if (forced) toast("You were logged out.");
}

/* =========================================================
   BOOT
========================================================= */
(function boot() {
  renderOnboardSlide();
  if (Session.token && Session.user) {
    enterApp();
  } else {
    showView("onboardingView");
  }
})();
