'use strict';

// ── State ─────────────────────────────────────────────────────────────────

const state = {
  messages: [],
  expandedRowid: null,
  replyCache: {},
  pollInterval: 30,
};

// ── DOM helpers ───────────────────────────────────────────────────────────

function $(id) { return document.getElementById(id); }

let _toastTimer = null;
function showToast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.classList.add('visible');
  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => el.classList.remove('visible'), 1500);
}

// ── API ───────────────────────────────────────────────────────────────────

async function apiFetch(path, opts = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...opts.headers },
    ...opts,
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// ── Health banners ────────────────────────────────────────────────────────

async function fetchHealth() {
  try {
    const h = await apiFetch('/api/health');
    renderBanners(h);
  } catch {
    // Silently ignore — backend may not be ready yet.
  }
}

function renderBanners(h) {
  const el = $('banners');
  el.innerHTML = '';

  if (!h.db_accessible) {
    const b = document.createElement('div');
    b.className = 'banner banner-error';
    b.textContent = 'Grant Full Disk Access to use Nudge';
    el.appendChild(b);
  } else if (!h.ollama_running || !h.model_available) {
    const b = document.createElement('div');
    b.className = 'banner banner-warn';
    b.textContent = h.ollama_running
      ? `Model '${h.model_name}' not available`
      : 'Backend isn\'t running — run: ollama serve';
    el.appendChild(b);
  }
}

// ── Messages ──────────────────────────────────────────────────────────────

async function fetchMessages() {
  try {
    const msgs = await apiFetch('/api/messages');
    state.messages = msgs;
    renderMessages();
  } catch {
    $('msg-count').textContent = 'could not load messages';
  }
}

const BORDER_COLORS = ['#F5E6C8', '#D6E2CC', '#DDD5E9', '#CBDCE8'];

const EMPTY_SVG = `
<svg class="empty-svg" viewBox="0 0 80 72" fill="none" xmlns="http://www.w3.org/2000/svg">
  <path d="M12 14 C11 7, 17 5, 23 5 L60 5 C66 5, 70 9, 69 15 L69 44
           C70 50, 64 53, 58 52 L38 52 L26 65 L26 52 L23 52
           C17 52, 11 48, 12 42 Z"
        stroke="#8A7E74" stroke-width="2" stroke-linecap="round"
        stroke-linejoin="round" fill="none"/>
  <line x1="26" y1="23" x2="56" y2="23" stroke="#8A7E74"
        stroke-width="1.5" stroke-linecap="round"/>
  <line x1="26" y1="32" x2="50" y2="32" stroke="#8A7E74"
        stroke-width="1.5" stroke-linecap="round"/>
  <line x1="26" y1="41" x2="42" y2="41" stroke="#8A7E74"
        stroke-width="1.5" stroke-linecap="round"/>
</svg>`;

function renderMessages() {
  const list = $('messages-list');
  const countEl = $('msg-count');

  if (state.messages.length === 0) {
    countEl.textContent = 'all caught up';
    const interval = state.pollInterval;
    list.innerHTML = `
      <div class="empty-state">
        ${EMPTY_SVG}
        <p class="empty-title">all caught up</p>
        <p class="empty-hint">nudge checks every ${interval} min</p>
      </div>`;
    return;
  }

  const n = state.messages.length;
  countEl.textContent = `${n} waiting for you`;

  // Rebuild card list, preserving expanded state.
  list.innerHTML = '';
  state.messages.forEach((msg, i) => {
    list.appendChild(buildCard(msg, BORDER_COLORS[i % BORDER_COLORS.length]));
  });
}

function buildCard(msg, borderColor) {
  const card = document.createElement('div');
  card.className = 'card';
  card.id = `card-${msg.rowid}`;
  card.style.borderLeftColor = borderColor;

  // ── Card header ──────────────────────────────────────────────────────
  const top = document.createElement('div');
  top.className = 'card-top';

  const info = document.createElement('div');
  info.className = 'card-info';

  const name = document.createElement('span');
  name.className = 'contact-name';
  name.textContent = msg.display_name;

  const time = document.createElement('span');
  time.className = 'time-elapsed';
  time.textContent = msg.time_elapsed;

  const preview = document.createElement('p');
  preview.className = 'message-preview';
  preview.textContent = msg.message_text;

  info.appendChild(name);
  info.appendChild(time);
  top.appendChild(info);
  top.appendChild(preview);
  top.addEventListener('click', () => toggleCard(msg.rowid));

  // ── Replies container ─────────────────────────────────────────────────
  const repliesEl = document.createElement('div');
  repliesEl.className = 'replies-container';
  repliesEl.id = `replies-${msg.rowid}`;

  card.appendChild(top);
  card.appendChild(repliesEl);

  // Restore expanded state after a re-render triggered by refresh.
  if (state.expandedRowid === msg.rowid) {
    card.classList.add('expanded');
    if (state.replyCache[msg.rowid]) {
      renderReplies(repliesEl, state.replyCache[msg.rowid]);
    } else {
      renderShimmer(repliesEl);
    }
  }

  return card;
}

// ── Card expand / collapse ────────────────────────────────────────────────

async function toggleCard(rowid) {
  const card = $(`card-${rowid}`);
  const repliesEl = $(`replies-${rowid}`);
  if (!card || !repliesEl) return;

  if (state.expandedRowid === rowid) {
    state.expandedRowid = null;
    card.classList.remove('expanded');
    return;
  }

  // Collapse any previously open card.
  if (state.expandedRowid !== null) {
    const prev = $(`card-${state.expandedRowid}`);
    if (prev) prev.classList.remove('expanded');
  }

  state.expandedRowid = rowid;
  card.classList.add('expanded');

  if (state.replyCache[rowid]) {
    renderReplies(repliesEl, state.replyCache[rowid]);
    return;
  }

  renderShimmer(repliesEl);
  try {
    const replies = await apiFetch('/api/replies', {
      method: 'POST',
      body: JSON.stringify({ rowid }),
    });
    state.replyCache[rowid] = replies;
    if (state.expandedRowid === rowid) {
      renderReplies(repliesEl, replies);
    }
  } catch {
    repliesEl.innerHTML = '<p style="font-size:12px;color:var(--text-muted);padding:4px 0">Could not generate replies</p>';
  }
}

function renderShimmer(el) {
  el.innerHTML = `
    <div class="shimmer-chip"></div>
    <div class="shimmer-chip"></div>
    <div class="shimmer-chip"></div>`;
}

function renderReplies(el, replies) {
  el.innerHTML = '';
  [replies.quick, replies.normal, replies.engaged].filter(Boolean).forEach(text => {
    const chip = document.createElement('button');
    chip.className = 'reply-chip';
    chip.textContent = text;
    chip.addEventListener('click', e => {
      e.stopPropagation();
      copyReply(text, chip);
    });
    el.appendChild(chip);
  });
}

// ── Copy ──────────────────────────────────────────────────────────────────

async function copyReply(text, chip) {
  try {
    await apiFetch('/api/copy', {
      method: 'POST',
      body: JSON.stringify({ text }),
    });
    chip.classList.add('copied');
    setTimeout(() => chip.classList.remove('copied'), 600);
    showToast('Copied!');
  } catch {
    showToast('Copy failed');
  }
}

// ── Refresh ───────────────────────────────────────────────────────────────

async function refresh() {
  const btn = $('refresh-btn');
  btn.classList.add('spinning');
  btn.addEventListener('animationend', () => btn.classList.remove('spinning'), { once: true });
  state.replyCache = {};
  state.expandedRowid = null;
  await Promise.all([fetchHealth(), fetchMessages()]);
}

// ── Settings ──────────────────────────────────────────────────────────────

async function openSettings() {
  try {
    const conf = await apiFetch('/api/config');
    const sel = v => el => { el.value = String(v); };

    // Set select values (pick closest option if exact not present).
    setSelectNearest($('poll-interval'), conf.poll_interval);
    setSelectNearest($('reply-threshold'), conf.reply_threshold);
    $('blocked-contacts').value = (conf.blocked_contacts || []).join('\n');

    const backend = conf.backend === 'claude'
      ? `Claude (${conf.model_name})`
      : `Ollama (${conf.model_name})`;
    $('about-backend').textContent = backend;
  } catch {
    // Show settings anyway; fields may be empty.
  }

  $('main-view').classList.remove('active');
  $('settings-view').classList.add('active');
}

function closeSettings() {
  $('settings-view').classList.remove('active');
  $('main-view').classList.add('active');
}

function setSelectNearest(selectEl, value) {
  const str = String(value);
  const exact = [...selectEl.options].find(o => o.value === str);
  if (exact) { selectEl.value = str; return; }
  // Pick the closest numeric option.
  const num = parseInt(str, 10);
  let best = selectEl.options[0];
  let bestDist = Infinity;
  for (const opt of selectEl.options) {
    const dist = Math.abs(parseInt(opt.value, 10) - num);
    if (dist < bestDist) { bestDist = dist; best = opt; }
  }
  selectEl.value = best.value;
}

async function saveSettings() {
  const pollInterval   = parseInt($('poll-interval').value, 10);
  const replyThreshold = parseInt($('reply-threshold').value, 10);
  const blockedRaw     = $('blocked-contacts').value;
  const blocked = blockedRaw.split('\n').map(s => s.trim()).filter(Boolean);

  try {
    await apiFetch('/api/config', {
      method: 'POST',
      body: JSON.stringify({
        poll_interval: pollInterval,
        reply_threshold: replyThreshold,
        blocked_contacts: blocked,
      }),
    });
    state.pollInterval = pollInterval;
    showToast('Settings saved');
    closeSettings();
  } catch {
    showToast('Save failed');
  }
}

// ── Window close ─────────────────────────────────────────────────────────

function closeWindow() {
  try {
    window.pywebview.api.close_window();
  } catch {
    // Fallback if running outside pywebview (e.g. browser dev).
    window.close();
  }
}

// ── Init ──────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
  $('refresh-btn').addEventListener('click', refresh);
  $('settings-btn').addEventListener('click', openSettings);
  $('close-btn').addEventListener('click', closeWindow);
  $('back-btn').addEventListener('click', closeSettings);
  $('settings-close-btn').addEventListener('click', closeWindow);
  $('save-settings-btn').addEventListener('click', saveSettings);

  // Initial data load.
  Promise.all([fetchHealth(), fetchMessages()]);
});
