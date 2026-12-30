/* ================================================================
   dpc Advance App — Frontend JS
================================================================ */
'use strict';

/* ── CSRF: Wrap fetch() to include X-Requested-With on all requests ── */
const _origFetch = window.fetch;
window.fetch = function(url, opts = {}) {
  opts.headers = opts.headers || {};
  // Ensure headers is a plain object (not Headers instance) for easy merging
  if (opts.headers instanceof Headers) {
    const h = {};
    opts.headers.forEach((v, k) => { h[k] = v; });
    opts.headers = h;
  }
  if (!opts.headers['X-Requested-With']) {
    opts.headers['X-Requested-With'] = 'XMLHttpRequest';
  }
  return _origFetch.call(window, url, opts);
};

let SHOW_ID = null;
let activeTab = 'advance';
let saveTimer = null;
let _isDirty = false;          // true whenever there are unsaved changes
let _isUploading = false;      // true while any file upload is in progress
let _syncSince = '';           // ISO timestamp cursor for advance-field sync
let _syncInterval = null;      // advance field poll handle (2 s)
let _heartbeatInterval = null; // presence-only poll handle for other tabs (15 s)
let _liveSyncInterval = null;  // schedule / post-show notes live merge (3 s)
let _syncInFlight = false;     // guards against overlapping sync polls on slow networks
let _focusedField = null;      // field_key the current user has focused right now (set by bindAdvanceForm's focusin/focusout)
let _syncSeeded = false;       // false until the first poll seeds _syncSince; suppresses spurious toasts during slow page loads
let MY_USER_ID = null;         // current user's id — seeded by initShow(); used to tell "my save" from "someone else's"
let _savedBaselineToken = null;// opaque "(last_saved_by|last_saved_at)" snapshot captured at page load
let _savedSeeded = false;      // false until the baseline snapshot is captured; suppresses the false "another user saved" banner
// Multi-user editing (3.32.0): each form remembers what the SERVER holds per
// field. Saves post only fields that differ from it, and incoming changes
// from other people / other tabs are merged only into fields with no unsaved
// edit here — so two people editing different fields both keep their work,
// and a stale tab can never write old values back over newer ones.
let _advBaseline = null;       // {field_key: value} last loaded / saved / merged
let _advSaveSeq = 0;           // bumps on every advance save; a poll that raced one is discarded
let _advPending = {};          // other people's values for fields skipped because focused here
const _saveChains = {};        // per-form in-flight save promise (saves never overlap)

/* Run `fn` after the form's in-flight save (if any) finishes. Each queued
   save recomputes what changed against the updated baseline, so two queued
   calls never post the same new row/field twice. */
function _serializedSave(slot, fn) {
  const prev = _saveChains[slot] || Promise.resolve();
  const p = prev.catch(() => {}).then(fn);
  _saveChains[slot] = p;
  return p.finally(() => { if (_saveChains[slot] === p) _saveChains[slot] = null; });
}

/**
 * Decide whether the show's last-save state represents a *new* save by
 * *someone else* since this page loaded.
 *
 * The old logic simply asked "is last_saved_by someone other than me?" — which
 * fires the banner for any show last touched by another user *before* the
 * current user even opened it. Instead we snapshot the last-saved state on the
 * first poll and only alert when it later changes to a save that isn't ours.
 *
 * The snapshot is an opaque string token (by|at) compared for equality, so we
 * never have to parse or order timestamps — sidestepping the SQLite-vs-Postgres
 * datetime-format differences that bite string comparisons.
 *
 * @returns {boolean} true if another user has saved since page load.
 */
function _checkOtherSaved(lastSavedBy, lastSavedAt) {
  const token = `${lastSavedBy == null ? '' : lastSavedBy}|${lastSavedAt == null ? '' : lastSavedAt}`;
  if (!_savedSeeded) {
    // First observation — this is the state we loaded with, never an alert.
    _savedBaselineToken = token;
    _savedSeeded = true;
    return false;
  }
  if (token === _savedBaselineToken) return false;          // unchanged since we last looked
  if (lastSavedBy == null) return false;                    // never saved
  if (String(lastSavedBy) === String(MY_USER_ID)) {
    // Our own save moved the state forward — absorb it into the baseline so a
    // later save by someone else is still detected, but don't alert ourselves.
    _savedBaselineToken = token;
    return false;
  }
  return true;
}

// Deterministic per-user colour palette (8 colours, cycled by name hash)
const _PRESENCE_COLORS = [
  '#f59e0b','#3b82f6','#10b981','#ef4444',
  '#8b5cf6','#ec4899','#06b6d4','#84cc16'
];
function _userColor(name) {
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) & 0xffffffff;
  return _PRESENCE_COLORS[Math.abs(h) % _PRESENCE_COLORS.length];
}
function _initials(name) {
  return name.split(/\s+/).slice(0,2).map(w => w[0]).join('').toUpperCase();
}

/**
 * Parse a timestamp the server sent into a Date (null if unusable).
 * 3.3.3+: DB timestamps arrive as ISO 8601 WITH their UTC offset
 * ("2026-09-25T09:00:00-04:00", see _ts_out in app.py), parsed as-is. Also
 * accepts "…Z", RFC 1123 ("Fri, 25 Sep 2026 13:00:00 GMT") and, for older
 * payloads, a bare "YYYY-MM-DD HH:MM:SS" — treated as UTC as before.
 * Fractions are cut to milliseconds (some browsers reject 6 digits).
 */
function parseServerTime(v) {
  if (!v) return null;
  const raw = String(v).trim();
  let d;
  if (/GMT|UTC/.test(raw)) {
    d = new Date(raw);
  } else {
    let iso = raw.replace(' ', 'T').replace(/(\.\d{3})\d+/, '$1');
    if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(iso)) iso += 'Z';
    d = new Date(iso);
  }
  return isNaN(d.getTime()) ? null : d;
}

/* A field's value as its form stores it. Advance: checkbox = 'true' /
   'false'. Schedule meta: checkbox = '1' / ''. Every collector and every
   baseline comparison reads through these, so the encodings can't drift. */
function _advFieldValue(el) {
  return el.type === 'checkbox' ? (el.checked ? 'true' : 'false') : el.value;
}
function _schedMetaValue(el) {
  return el.type === 'checkbox' ? (el.checked ? '1' : '') : el.value;
}

/* ── Real-time Sync ─────────────────────────────────────────────── */

/**
 * Poll every 2 s for advance-field changes made by other users.
 * Merges incoming values into any field the current user is NOT focused on.
 * Also sends which field the current user has focused (for others' indicators).
 */
// Who's Online activity (3.88.0). The show page tells the admin pane whether
// this tab is typing / active / idle / away, riding on the presence polls it
// already sends (no extra request). Only TIMESTAMPS are kept — when was the
// last input, when was the last edit — never which keys or what was typed.
let _lastInputAt = Date.now(), _lastEditAt = 0, _activityBound = false;
function _bindActivityTracking() {
  if (_activityBound) return;
  _activityBound = true;
  const seen = () => { _lastInputAt = Date.now(); };
  for (const ev of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart']) {
    document.addEventListener(ev, seen, {passive: true, capture: true});
  }
  document.addEventListener('scroll', seen, {passive: true, capture: true});
  // An edit in any field (the event only — its value is never read here).
  document.addEventListener('input', () => { _lastEditAt = _lastInputAt = Date.now(); },
                            {passive: true, capture: true});
}
function _presenceActivity() {
  const now = Date.now();
  const idle = Math.max(0, Math.min(86400, Math.floor((now - _lastInputAt) / 1000)));
  let act;
  if (document.hidden || !document.hasFocus()) act = 'away';
  else if (now - _lastEditAt < 10000) act = 'typing';
  else if (idle < 60) act = 'active';
  else act = 'idle';
  return {act, idle};
}

async function _pollAdvanceSync() {
  if (!SHOW_ID || _syncInFlight) return;
  _syncInFlight = true;
  const seqAtSend = _advSaveSeq;
  try {
    const pa = _presenceActivity();
    const params = new URLSearchParams({
      since: _syncSince,
      tab:   activeTab,
      field: _focusedField || '',
      act:   pa.act,
      idle:  pa.idle,
    });
    const resp = await fetch(`/shows/${SHOW_ID}/sync/advance?${params}`);
    if (!resp.ok) return;
    const d = await resp.json();

    // ── Merge field values ───────────────────────────────────────────────────
    // On the very first poll after a page load, the server-rendered form may
    // be stale (slow HTML download while other users were editing). Merge
    // silently so the user doesn't see a confusing "N fields updated" toast
    // for what is effectively just the freshest data hydrating into the form.
    const isFirstPoll = !_syncSeeded;
    const focused = document.activeElement;
    // A save of ours went out while this poll was in flight: its field list
    // may predate that save, so don't merge it (the next poll re-covers it).
    const raced = seqAtSend !== _advSaveSeq;
    if (d.since && !raced) _syncSince = d.since;   // a discarded poll keeps the cursor
    const fields = raced ? {} : (d.fields || {});
    let mergedCount = 0;
    for (const [key, value] of Object.entries(fields)) {
      const el = document.querySelector(`#advance-form .adv-field[data-key="${CSS.escape(key)}"]`);
      if (!el) continue;
      if (el === focused) { _advPending[key] = value; continue; }   // applied on focusout
      if (_advBaseline && key in _advBaseline) {
        const local = _advFieldValue(el);
        if (local !== _advBaseline[key] && local !== value) continue;  // unsaved edit here wins
      }
      if (_advPut(el, key, value)) {
        mergedCount++;
        if (!isFirstPoll) _flashField(el);
      }
    }
    if (mergedCount > 0) { evaluateAllConditionals(); _syncScheduleMirrors(); }
    if (mergedCount > 0 && !isFirstPoll) {
      showSaveToast(`↓ ${mergedCount} field${mergedCount > 1 ? 's' : ''} updated`);
    }
    _syncSeeded = true;

    // ── Update presence indicators ───────────────────────────────────────────
    _updatePresenceBadge(d.active_users || []);
    _renderFieldIndicators(d.active_users || []);

    // Seed / advance the last-saved baseline so switching to a schedule /
    // postnotes tab compares against the page-load state, not "whoever saved
    // last". The advance tab merges other users' field edits live above, so it
    // never shows the banner itself — this call only maintains the baseline.
    _checkOtherSaved(d.last_saved_by, d.last_saved_at);

    _checkAttachmentsRev(d.attachments_rev);
  } catch (_) { /* silently ignore network errors */ }
  finally { _syncInFlight = false; }
}

/**
 * Refresh visible file lists when the show's attachment set changes — covers
 * uploads/archives by other users, including ones served by another
 * 321Theater instance (both instances share the same database).
 */
let _attachmentsRev = null;
function _checkAttachmentsRev(rev) {
  if (rev === undefined || rev === null) return;
  if (_attachmentsRev === null) { _attachmentsRev = rev; return; }  // seed baseline
  if (rev === _attachmentsRev) return;
  _attachmentsRev = rev;
  if (typeof loadAttachments === 'function') loadAttachments();
  if (typeof initAdvFileFields === 'function') initAdvFileFields();
}

/**
 * Heartbeat for schedule / postnotes tabs — presence + "someone saved" notice.
 */
async function _pollHeartbeat() {
  if (!SHOW_ID) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/heartbeat`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(Object.assign({ tab: activeTab, focused_field: _focusedField },
                                         _presenceActivity())),
    });
    if (!resp.ok) return;
    const d = await resp.json();
    _updatePresenceBadge(d.active_users || []);
    // Only surface the banner for a genuinely new save by another user since
    // this page loaded — not for whoever happened to save the show last — and
    // only on tabs that don't merge other people's saves live themselves.
    const live = activeTab === 'schedule' || activeTab === 'postnotes';
    const other = _checkOtherSaved(d.last_saved_by, d.last_saved_at);
    if (live) {
      // Already merged live — absorb it, or the banner would fire later on
      // the Labor / Assets / Files tab for a save the person has seen.
      _savedBaselineToken = `${d.last_saved_by == null ? '' : d.last_saved_by}|${d.last_saved_at == null ? '' : d.last_saved_at}`;
    } else if (other && !_isDirty) {
      _showOtherSavedBanner(d.last_saved_at);
    }
    _checkAttachmentsRev(d.attachments_rev);
  } catch (_) {}
}

/** Brief amber flash on a field updated by another user. */
function _flashField(el) {
  if (el.type === 'hidden') el = el.closest('.yn-slider, .multi-check-popover, .arts-group-picker') || el;
  el.classList.remove('field-synced');
  void el.offsetWidth;  // force reflow to restart animation
  el.classList.add('field-synced');
  setTimeout(() => el.classList.remove('field-synced'), 1400);
}

/**
 * Render or update per-field presence dots.
 * Shows a coloured avatar chip beside any field another user is focused on.
 */
function _renderFieldIndicators(users) {
  // Remove all existing indicators — the ROW containers, not just the chips
  // inside them, or empty rows pile up in the DOM on every poll.
  document.querySelectorAll('.field-presence-row').forEach(el => el.remove());

  const focusedUsers = users.filter(u => u.focused_field);
  if (!focusedUsers.length) return;

  // Group by field_key in case multiple users are on the same field
  const byField = {};
  for (const u of focusedUsers) {
    (byField[u.focused_field] = byField[u.focused_field] || []).push(u);
  }

  for (const [key, usrs] of Object.entries(byField)) {
    // Find the field element (input/select/textarea) and its wrapping label.
    // key is another user's reported focused_field — CSS.escape keeps a
    // malformed/hostile value from becoming selector syntax.
    const fieldEl = document.querySelector(`#advance-form .adv-field[data-key="${CSS.escape(key)}"]`);
    if (!fieldEl) continue;

    // Walk up to find the .field-group wrapper, then find its label
    const wrapper = fieldEl.closest('.field-group, .notes-section, .checkbox-label, .adv-field-wrapper');
    if (!wrapper) continue;

    const chipRow = document.createElement('div');
    chipRow.className = 'field-presence-row';

    for (const u of usrs) {
      const color = _userColor(u.name);
      const chip  = document.createElement('span');
      chip.className = 'field-presence-chip';
      chip.title = `${u.name} is here`;
      chip.style.background = color;
      chip.textContent = _initials(u.name);

      // Add typing animation for notes fields
      if (u.focused_field === key) {
        const dots = document.createElement('span');
        dots.className = 'typing-dots';
        dots.innerHTML = '<span></span><span></span><span></span>';
        chip.appendChild(dots);
      }
      chipRow.appendChild(chip);
    }

    wrapper.style.position = 'relative';
    wrapper.appendChild(chipRow);
  }
}

/** Header presence badge showing who else is on this show page. */
function _updatePresenceBadge(users) {
  const el = document.getElementById('presence-indicator');
  if (!el) return;
  if (!users.length) { el.innerHTML = ''; el.hidden = true; return; }

  el.hidden = false;
  el.innerHTML = users.map(u => {
    const color = _userColor(u.name);
    return `<span class="presence-avatar" style="background:${color}" title="${_esc(u.name)} · ${_esc(u.tab)} tab">${_esc(_initials(u.name))}</span>`;
  }).join('') + `<span class="presence-label">${users.length === 1 ? _esc(users[0].name.split(' ')[0]) : users.length + ' people'} also here</span>`;
}

/** Non-blocking "someone else saved" banner for schedule/postnotes tabs. */
function _showOtherSavedBanner(savedAt) {
  if (document.getElementById('other-saved-banner')) return;
  const banner = document.createElement('div');
  banner.id = 'other-saved-banner';
  banner.className = 'other-saved-banner';
  // savedAt arrives with its UTC offset (3.3.3); an unparseable value
  // drops back to no time rather than showing "Invalid Date".
  let time = '';
  const savedDate = parseServerTime(savedAt);
  if (savedDate) {
    time = savedDate.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
  }
  banner.innerHTML = `
    <span>⚠ A different user saved this form${time ? ' at ' + time : ''}. Reload the page to see their changes.</span>
    <div style="display:flex;gap:8px">
      <button class="btn btn-xs btn-primary" data-role="reload">Reload</button>
      <button class="btn btn-xs btn-ghost" data-role="dismiss">Dismiss</button>
    </div>`;
  banner.querySelector('[data-role="reload"]')
    .addEventListener('click', () => location.reload());
  banner.querySelector('[data-role="dismiss"]').addEventListener('click', () => {
    // Re-baseline on the next poll so the dismissed save is absorbed and the
    // banner doesn't immediately re-open for the same change.
    _savedSeeded = false;
    banner.remove();
  });
  (document.getElementById('advance-form') || document.querySelector('.tab-pane.active'))
    ?.insertAdjacentElement('beforebegin', banner);
}

/* ── Mobile: wide tables pan sideways (3.33.0) ─────────────────────
   Cards clip (overflow:hidden), so on phones a table wider than its box
   was simply cut off. Wrap such tables in a .m-scroll (see mobile.css);
   re-check when the page changes (JS-built tables) and on rotate. */
function _initMobileTableScroll() {
  if (!document.documentElement.classList.contains('mobile-view')) return;
  const wrapWide = () => {
    document.querySelectorAll('.main-content table').forEach(t => {
      if (t.closest('.m-scroll') || t.closest('.modal-overlay')) return;
      const box = t.parentElement;
      if (!box) return;
      const labor = t.matches('.lo-table, .sched-day-block table, #labor-days-container table, .labor-day-table, .oh-summary-table, .rpt-table, #schedule-form .schedule-table');
      const ov = getComputedStyle(box).overflowX;
      if (ov === 'auto' || ov === 'scroll') {                 // already a scroller:
        if (labor) t.classList.add('m-wide');                  // just stop the table squeezing
        return;
      }
      if (t.scrollWidth <= box.clientWidth + 2 && !labor) return;
      const w = document.createElement('div');
      w.className = 'm-scroll';
      box.insertBefore(w, t);
      w.appendChild(t);
    });
  };
  let timer = null;
  const schedule = () => { clearTimeout(timer); timer = setTimeout(wrapWide, 150); };
  wrapWide();
  window.addEventListener('resize', schedule);
  const main = document.querySelector('.main-content');
  if (main && window.MutationObserver) new MutationObserver(schedule).observe(main, {childList: true, subtree: true});
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _initMobileTableScroll);
else _initMobileTableScroll();

/* ── Tab Switching ─────────────────────────────────────────────── */
async function switchTab(name) {
  // If there's a debounced save pending against the *previous* tab, flush
  // it now so it lands at the correct endpoint (saveActive() resolves
  // against the current activeTab). Otherwise an in-flight advance edit
  // would be POSTed to /save/schedule after the switch — and the new tab's
  // structure-sync fetch would also race ahead of the save.
  let pendingSave = null;
  if (_isDirty && saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = null;
    pendingSave = saveActive();
  }
  // A tab with no pane (stale link, module switched off) would hide them all.
  if (!document.getElementById('tab-' + name) && document.getElementById('tab-advance')) name = 'advance';
  activeTab = name;
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  const pane = document.getElementById('tab-' + name);
  if (pane) pane.classList.add('active');
  document.querySelectorAll('.tab-btn').forEach(b => {
    if (b.getAttribute('onclick') === `switchTab('${name}')`) b.classList.add('active');
  });
  // Sync left-nav sub-items
  document.querySelectorAll('.nav-item.sub').forEach(a => {
    try {
      const p = new URL(a.href).searchParams.get('tab');
      a.classList.toggle('active', p === name);
    } catch(_) {}
  });
  const url = new URL(window.location);
  url.searchParams.set('tab', name);
  history.replaceState({}, '', url);
  // Immediately update presence and load tab-specific data
  if (SHOW_ID) {
    if (name === 'advance') {
      if (pendingSave) await pendingSave.catch(() => {});
      _pollAdvanceSync();
      markAdvanceRead();
    } else {
      _pollHeartbeat();
      if (name === 'comments') loadComments(true);
      if (name === 'export')   { loadAttachments(); loadReadReceipts(); }
      if (name === 'assets' && typeof loadAssetsTab === 'function') loadAssetsTab();
      if (name === 'security' && typeof loadSecurityTab === 'function') loadSecurityTab();
      // Refresh position catalog when tabbing into Labor so concurrent
      // scheduler edits (new positions, renames, retirements) show up
      // without a full page reload.
      if (name === 'staffing' && typeof window._refreshLaborPositionsForVenue === 'function') {
        window._refreshLaborPositionsForVenue(true);
      }
      // Wait for any pending save to land so the server sees the latest
      // advance/load-range edits before we re-pull derived state.
      if (pendingSave) await pendingSave.catch(() => {});
      await _pollAdvanceSync();
      if (name === 'schedule') {
        if (typeof _syncScheduleMirrors === 'function') _syncScheduleMirrors();
        if (typeof _syncScheduleStructure === 'function') _syncScheduleStructure();
      }
      if (name === 'staffing') {
        if (typeof window.ensureLaborDaysFromLoadRange === 'function') {
          window.ensureLaborDaysFromLoadRange();
        }
        if (typeof window._initQuickFillDefaults === 'function') {
          window._initQuickFillDefaults();
        }
        if (typeof window.validateShowWithinLoadRange === 'function') {
          window.validateShowWithinLoadRange();
        }
      }
    }
  }
}

function initShow(showId, initialTab, myUserId) {
  SHOW_ID = showId;
  if (myUserId != null) MY_USER_ID = myUserId;
  switchTab(initialTab || 'advance');
  bindAdvanceForm();
  bindScheduleForm();
  bindPostNotesForm();
  initComments();
  evaluateAllConditionals();
  _bindScheduleTimeParsing();
  _initRowDrag();
  if (typeof initAdvFileFields === 'function') initAdvFileFields();

  // 30-second safety-net: flush any unsaved changes that the debounce
  // may have missed (e.g. browser regained focus, slow typing bursts).
  setInterval(() => {
    if (_isDirty && ['advance', 'schedule', 'postnotes'].includes(activeTab)) {
      clearTimeout(saveTimer);
      saveActive();
    }
  }, 30000);

  // Start real-time sync polling
  _bindActivityTracking();
  _startSync();

  // Warn before leaving page with unsaved changes or an active upload
  window.addEventListener('beforeunload', e => {
    if (_isDirty || _isUploading) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
}

/* A change request whose answer is only "done" or "refused": the answer (or
   true) when the server accepted it. Otherwise it shows the server's reason and is false —
   so a refused delete never disappears from the list. */
async function fetchOk(url, opts) {
  let r;
  try { r = await fetch(url, opts); }
  catch (e) { alert('The app could not connect to the server. Try again.'); return false; }
  const d = await r.json().catch(() => null);
  if (r.redirected) {           // to the sign-in page
    alert('You are signed out. Load the page again and sign in.');
    return false;
  }
  if (r.ok) return d || true;
  alert((d && d.error) || 'The server refused this change (' + r.status + ').');
  return false;
}

/* A show tab in the background polls every 30 s (inside the 45 s presence
   window), not every 2–3 s: each poll writes to the database. It polls at
   once when it is shown again. */
const _pollLast = {};
function _pollDue(kind) {
  const now = Date.now();
  if (document.hidden && now - (_pollLast[kind] || 0) < 28000) return false;
  _pollLast[kind] = now;
  return true;
}

function _startSync() {
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    if (activeTab === 'advance') _pollAdvanceSync();
    else if (activeTab === 'schedule' && typeof _pollScheduleSync === 'function') _pollScheduleSync();
    else if (activeTab === 'postnotes') _pollPostNotesSync();
    if (activeTab !== 'advance') _pollHeartbeat();
  });
  // Advance tab: 2-second field-level sync poll. Below 2 s the returns
  // vanish — saves are debounced 1.5 s, so edits can't propagate faster than
  // that anyway — while the per-poll presence UPSERT + prune write on the
  // server doubles. Keep it at 2000 unless that trade-off changes.
  _syncInterval = setInterval(() => {
    if (activeTab === 'advance' && _pollDue('advance')) _pollAdvanceSync();
  }, 2000);

  // Schedule + Post-Show notes merge other people's saves live (3.32.0).
  // 3 s: a cheap hash check when nothing changed.
  _liveSyncInterval = setInterval(() => {
    if (!_pollDue('live')) return;
    if (activeTab === 'schedule' && typeof _pollScheduleSync === 'function') _pollScheduleSync();
    if (activeTab === 'postnotes') _pollPostNotesSync();
  }, 3000);

  // All tabs: 15-second heartbeat for presence + "someone saved" notice
  _heartbeatInterval = setInterval(() => {
    if (activeTab !== 'advance' && _pollDue('heartbeat')) _pollHeartbeat();
  }, 15000);

  // Immediate first poll to seed the _syncSince cursor and show presence
  _pollAdvanceSync();
}

/* ── Save Status ───────────────────────────────────────────────── */
function setSaveStatus(state, msg) {
  const el = document.getElementById('save-status');
  if (!el) return;
  el.textContent = msg;
  el.className = 'save-status ' + state;
}

function scheduleSave() {
  _isDirty = true;
  setSaveStatus('pending', 'Unsaved changes...');
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => saveActive(), 1500);
}

/* ── Modal Dirty-Guard ────────────────────────────────────────────
   Most modals close when the background overlay is clicked (via an
   inline onclick="if(event.target===this)closeXxx()"). That makes
   accidental data loss easy. This capture-phase handler runs BEFORE
   the inline handlers and aborts the close with a confirm() if any
   field inside has been edited. Universal — every .modal-overlay in
   the app picks it up automatically. */
(function() {
  function _markDirty(e) {
    const m = e.target.closest && e.target.closest('.modal-overlay');
    if (m) m.dataset.dirty = '1';
  }
  document.addEventListener('input', _markDirty, true);
  document.addEventListener('change', _markDirty, true);

  document.addEventListener('click', (e) => {
    const overlay = (e.target && e.target.classList && e.target.classList.contains('modal-overlay'))
      ? e.target : null;
    if (!overlay) return;
    if (overlay.dataset.dirty === '1' && !overlay.dataset.noDirtyGuard) {
      if (!window.confirm('This dialog has changes that are not saved. Discard them?')) {
        e.stopImmediatePropagation();
        e.preventDefault();
        return;
      }
      overlay.dataset.dirty = '';
    }
  }, true);

  function _isHidden(el) {
    return el.style.display === 'none' || el.classList.contains('hidden');
  }
  const obs = new MutationObserver(muts => {
    muts.forEach(m => {
      const el = m.target;
      if (el && el.classList && el.classList.contains('modal-overlay') && _isHidden(el)) {
        el.dataset.dirty = '';
      }
    });
  });
  function _attachObserver() {
    document.querySelectorAll('.modal-overlay').forEach(el => {
      if (el.dataset.dirtyObs) return;
      el.dataset.dirtyObs = '1';
      obs.observe(el, {attributes: true, attributeFilter: ['style', 'class']});
    });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _attachObserver);
  } else {
    _attachObserver();
  }
  setTimeout(_attachObserver, 1000);
  setTimeout(_attachObserver, 5000);
})();

/* ── Help Popovers ─────────────────────────────────────────────── */
function _positionHelpPopover(panel, trigger) {
  // Make sure layout is computed before measuring.
  panel.style.visibility = 'hidden';
  panel.removeAttribute('hidden');
  const rect = trigger.getBoundingClientRect();
  const panelRect = panel.getBoundingClientRect();
  const margin = 8;
  let top = rect.bottom + 6;
  let left = rect.left;
  // Keep within the viewport.
  if (left + panelRect.width + margin > window.innerWidth) {
    left = Math.max(margin, window.innerWidth - panelRect.width - margin);
  }
  if (top + panelRect.height + margin > window.innerHeight) {
    // Flip above the trigger if there's no room below.
    const above = rect.top - panelRect.height - 6;
    top = above >= margin ? above : Math.max(margin, window.innerHeight - panelRect.height - margin);
  }
  panel.style.top = `${Math.round(top)}px`;
  panel.style.left = `${Math.round(left)}px`;
  panel.style.visibility = '';
}
function toggleHelpPopover(id, ev) {
  if (ev) ev.stopPropagation();
  const panel = document.getElementById(id);
  if (!panel) return;
  const willOpen = panel.hasAttribute('hidden');
  // Close any other open help panels first.
  document.querySelectorAll('.help-popover-panel:not([hidden])').forEach(p => {
    if (p !== panel) p.setAttribute('hidden', '');
  });
  if (willOpen) {
    const trigger = ev?.currentTarget
      || panel.parentElement?.querySelector('.help-popover-btn')
      || panel.previousElementSibling;
    if (trigger) _positionHelpPopover(panel, trigger);
    else panel.removeAttribute('hidden');
  } else {
    panel.setAttribute('hidden', '');
  }
}
// Reposition any open popovers on resize/scroll so they stay anchored.
window.addEventListener('resize', () => {
  document.querySelectorAll('.help-popover-panel:not([hidden])').forEach(panel => {
    const trigger = panel.parentElement?.querySelector('.help-popover-btn');
    if (trigger) _positionHelpPopover(panel, trigger);
  });
});
window.addEventListener('scroll', () => {
  document.querySelectorAll('.help-popover-panel:not([hidden])').forEach(panel => {
    const trigger = panel.parentElement?.querySelector('.help-popover-btn');
    if (trigger) _positionHelpPopover(panel, trigger);
  });
}, true);
document.addEventListener('click', (e) => {
  document.querySelectorAll('.help-popover-panel:not([hidden])').forEach(panel => {
    if (!panel.parentElement.contains(e.target) && !panel.contains(e.target)) {
      panel.setAttribute('hidden', '');
    }
  });
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    document.querySelectorAll('.help-popover-panel:not([hidden])')
      .forEach(p => p.setAttribute('hidden', ''));
  }
});

/* ── Tools menus (action-menu component) ───────────────────────────
   A "Tools ▾" button that opens a role="menu" list of actions. Markup —
   ToolsMenu.html() and show.html's tools_menu() macro render the same:
     <div class="tools-menu" data-tools="<provider>">
       <button type="button" class="btn btn-sm btn-ghost tools-menu-btn"
               aria-haspopup="menu" aria-expanded="false">…Tools ▾</button>
       <div class="tools-menu-panel" role="menu" aria-label="…" hidden></div>
     </div>
   - Items are built at OPEN time by the provider registered under the
     wrapper's data-tools name: ToolsMenu.register(name, wrap => items).
     An item is {label, onSelect(wrap), danger, disabled, title}, a
     {separator: true}, a {group: 'Heading', items: [...], empty: 'text'}
     section, a {note: 'text'} line, or a {submenu: [...], label, empty}
     item that opens a second list beside the menu (3.44.0 — e.g. the
     Schedule day menu's Templates ▸). So a list is never stale.
   - Submenus: hover, click, Enter or → opens one (← / Esc goes back). It
     flies out to the right (else left) of the menu; with no room on either
     side (a phone) it covers the menu with a "‹ Back" row instead.
   - The panel stays INSIDE the wrapper (handlers can still use
     closest('.labor-day') etc.) but is position:fixed, placed from the
     trigger's rect, so overflow:hidden cards don't clip it.
   - ONE set of document/window listeners serves every menu (delegation):
     headers re-rendered on every tab switch never accumulate listeners.
   - Closes on outside press, Esc (focus back to the trigger), Tab, item
     activation, another menu opening, or its trigger scrolling away. */
window.ToolsMenu = (function () {
  const providers = {};
  let open = null;            // {wrap, btn, panel, defs, sub: {item, panel, defs} | null}

  function register(name, fn) { providers[name] = fn; }

  function html(provider, opts) {
    opts = opts || {};
    const title = opts.title || 'Tools';
    // Extra data-* attributes for the provider: {perfTimes: [...]} →
    // data-perf-times="[...]" (non-strings are JSON-encoded).
    const data = Object.entries(opts.data || {}).map(([k, v]) =>
      ` data-${k.replace(/[A-Z]/g, c => '-' + c.toLowerCase())}="${_esc(typeof v === 'string' ? v : JSON.stringify(v))}"`).join('');
    return `<div class="tools-menu" data-tools="${_esc(provider)}"${data}>` +
      `<button type="button" class="btn btn-sm btn-ghost tools-menu-btn" aria-haspopup="menu" aria-expanded="false" title="${_esc(title)}">` +
      `<span class="tools-menu-label">${_esc(opts.label || 'Tools')}</span><span class="tools-menu-busy" hidden></span>` +
      `<span class="tools-menu-caret" aria-hidden="true">▾</span></button>` +
      `<div class="tools-menu-panel" role="menu" aria-label="${_esc(title)}" hidden></div></div>`;
  }

  // The items of the list the keyboard is in: the open submenu while focus
  // is inside it, else the main menu.
  function _items(inSub) {
    if (!open) return [];
    const p = (inSub && open.sub) ? open.sub.panel : open.panel;
    return Array.from(p.querySelectorAll('.tools-menu-item:not([aria-disabled="true"])'));
  }

  // Focus an item without scrolling the page; keep it visible inside a
  // panel that scrolls (a long template list).
  function _focusItem(el) {
    el.focus({preventScroll: true});
    const p = el.closest('.tools-menu-panel');
    if (!p || p.scrollHeight <= p.clientHeight) return;
    const top = el.offsetTop, bottom = top + el.offsetHeight;
    if (top < p.scrollTop) p.scrollTop = top;
    else if (bottom > p.scrollTop + p.clientHeight) p.scrollTop = bottom - p.clientHeight;
  }

  function close(focusTrigger) {
    if (!open) return;
    const {btn, panel} = open;
    closeSub(false);
    open = null;
    panel.hidden = true;
    panel.textContent = '';          // rebuilt on the next open; drops the item closures
    panel.style.maxHeight = '';
    btn.setAttribute('aria-expanded', 'false');
    if (focusTrigger && btn.isConnected) btn.focus();
  }

  function _build(panel, defs) {
    const flat = [];                 // index → def, for activation
    const addItem = (parent, d, sub) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'tools-menu-item' + (sub ? ' tools-menu-sub' : '') + (d.danger ? ' is-danger' : '')
        + (d.submenu ? ' has-sub' : '') + (d.back ? ' tools-menu-back' : '');
      b.setAttribute('role', 'menuitem');
      b.tabIndex = -1;
      b.textContent = d.label;
      if (d.submenu) { b.setAttribute('aria-haspopup', 'menu'); b.setAttribute('aria-expanded', 'false'); }
      if (d.title) b.title = d.title;
      if (d.disabled) b.setAttribute('aria-disabled', 'true');
      b.dataset.i = String(flat.length);
      flat.push(d);
      parent.appendChild(b);
    };
    const addNote = (parent, text) => {
      const n = document.createElement('div');
      n.className = 'tools-menu-note';
      n.setAttribute('role', 'presentation');
      n.textContent = text;
      parent.appendChild(n);
    };
    let lastWasSep = true;           // no leading / doubled separators
    (defs || []).forEach(d => {
      if (!d) return;
      if (d.separator) {
        if (lastWasSep) return;
        const s = document.createElement('div');
        s.className = 'tools-menu-sep';
        s.setAttribute('role', 'separator');
        panel.appendChild(s);
        lastWasSep = true;
        return;
      }
      if (d.group && !(d.items || []).length && !d.empty) return;   // nothing to list
      if (d.submenu && !d.submenu.length && !d.empty) return;
      lastWasSep = false;
      if (d.group) {
        const g = document.createElement('div');
        g.className = 'tools-menu-group';
        g.setAttribute('role', 'group');
        g.setAttribute('aria-label', d.group);
        const h = document.createElement('div');
        h.className = 'tools-menu-heading';
        h.setAttribute('aria-hidden', 'true');
        h.textContent = d.group;
        g.appendChild(h);
        const list = d.items || [];
        if (list.length) list.forEach(it => addItem(g, it, true));
        else if (d.empty) addNote(g, d.empty);
        panel.appendChild(g);
      } else if (d.note) {
        addNote(panel, d.note);
      } else {
        addItem(panel, d, false);
      }
    });
    const last = panel.lastElementChild;
    if (last && last.classList.contains('tools-menu-sep')) last.remove();
    if (!flat.length && !panel.firstChild) addNote(panel, 'No actions here at this time.');
    return flat;
  }

  // ── Submenus (3.44.0) ──
  function closeSub(focusItem) {
    if (!open || !open.sub) return;
    const {item, panel} = open.sub;
    open.sub = null;
    panel.remove();
    item.setAttribute('aria-expanded', 'false');
    item.classList.remove('is-open');
    if (focusItem && item.isConnected) _focusItem(item);
  }

  function openSub(item, focusFirst) {
    if (!open) return;
    const def = open.defs[parseInt(item.dataset.i, 10)];
    if (!def || !def.submenu) return;
    if (open.sub && open.sub.item === item) {
      if (focusFirst) { const it = _items(true); if (it.length) _focusItem(it[0]); }
      return;
    }
    closeSub(false);
    const panel = document.createElement('div');
    panel.className = 'tools-menu-panel tools-menu-subpanel';
    panel.setAttribute('role', 'menu');
    panel.setAttribute('aria-label', def.label);
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const vh = window.innerHeight;
    const m = 8;
    const pr = open.panel.getBoundingClientRect();
    const ir = item.getBoundingClientRect();
    // Width first (off-screen), so we know which side it fits on.
    panel.style.visibility = 'hidden';
    open.wrap.appendChild(panel);
    let defs = def.submenu.slice();
    let w = 0, side = null;
    const measure = () => {
      panel.textContent = '';
      const f = _build(panel, defs);
      if (!def.submenu.length && def.empty) {
        panel.textContent = '';
        const n = document.createElement('div');
        n.className = 'tools-menu-note';
        n.textContent = def.empty;
        panel.appendChild(n);
      }
      return f;
    };
    let flat = measure();
    w = panel.offsetWidth;
    if (vw - pr.right - m >= w - 4) side = 'right';
    else if (pr.left - m >= w - 4) side = 'left';
    else {
      // No room beside the menu (phone): cover it, with a way back.
      defs = [{label: '\u2039 ' + def.label, back: true, onSelect: null}, {separator: true}].concat(defs);
      flat = measure();
      panel.classList.add('is-cover');
    }
    panel.style.maxWidth = side ? '' : `${Math.round(pr.width)}px`;
    if (!side) panel.style.minWidth = `${Math.round(pr.width)}px`;
    const natural = panel.scrollHeight + 2;
    let top = side ? ir.top - 6 : pr.top;
    const maxH = vh - 2 * m;
    if (natural > maxH) { panel.style.maxHeight = `${maxH}px`; top = m; }
    else top = Math.max(m, Math.min(top, vh - m - natural));
    const left = side === 'right' ? pr.right - 2 : side === 'left' ? pr.left - panel.offsetWidth + 2 : pr.left;
    panel.style.top = `${Math.round(top)}px`;
    panel.style.left = `${Math.round(Math.max(m, left))}px`;
    panel.style.visibility = '';
    open.sub = {item, panel, defs: flat};
    item.setAttribute('aria-expanded', 'true');
    item.classList.add('is-open');
    if (focusFirst || !side) {
      const it = _items(true).filter(b => !b.classList.contains('tools-menu-back'));
      const all = _items(true);
      if (it.length) _focusItem(it[0]); else if (all.length) _focusItem(all[0]);
    }
  }

  function place() {
    if (!open) return;
    const {btn, panel} = open;
    if (!btn.isConnected) { close(false); return; }
    const r = btn.getBoundingClientRect();
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const vh = window.innerHeight;
    const m = 8, gap = 4;
    // The trigger scrolled out of sight (or its pane was hidden): close
    // rather than leave a menu floating over unrelated content.
    if (r.bottom < 0 || r.top > vh || (!r.width && !r.height)) { close(false); return; }
    panel.style.maxWidth = `${Math.max(160, Math.min(360, vw - 2 * m))}px`;
    panel.style.maxHeight = '';
    const natural = panel.scrollHeight + 2;
    const below = vh - r.bottom - gap - m;
    const above = r.top - gap - m;
    let top, maxH = null;
    if (natural <= below) top = r.bottom + gap;
    else if (natural <= above) top = r.top - gap - natural;
    else if (below >= above) { maxH = below; top = r.bottom + gap; }
    else { maxH = above; top = m; }
    if (maxH !== null) panel.style.maxHeight = `${Math.max(120, Math.floor(maxH))}px`;
    const w = panel.offsetWidth;
    // Right-align with the trigger (menus sit at the right of a header);
    // fall back to left-aligned, then clamp inside the viewport.
    let left = r.right - w;
    if (left < m) left = r.left;
    left = Math.max(m, Math.min(left, vw - w - m));
    panel.style.top = `${Math.round(Math.max(m, top))}px`;
    panel.style.left = `${Math.round(left)}px`;
  }

  function show(wrap, focusWhich) {
    const btn = wrap.querySelector('.tools-menu-btn');
    const panel = wrap.querySelector('.tools-menu-panel');
    if (!btn || !panel || btn.disabled) return;
    close(false);
    const fn = providers[wrap.dataset.tools];
    let defs = [];
    try { defs = fn ? (fn(wrap) || []) : []; } catch (e) { console.error('ToolsMenu provider failed', e); }
    panel.textContent = '';
    const flat = _build(panel, defs);
    open = {wrap, btn, panel, defs: flat};
    btn.setAttribute('aria-expanded', 'true');
    panel.style.visibility = 'hidden';
    panel.hidden = false;
    place();
    if (!open) return;               // place() closed it (trigger off-screen)
    panel.style.visibility = '';
    const items = _items();
    if (items.length) _focusItem(focusWhich === 'last' ? items[items.length - 1] : items[0]);
  }

  function activate(item) {
    if (!open || item.getAttribute('aria-disabled') === 'true') return;
    const inSub = !!(open.sub && open.sub.panel.contains(item));
    const def = (inSub ? open.sub.defs : open.defs)[parseInt(item.dataset.i, 10)];
    if (inSub && def && def.back) { closeSub(true); return; }
    if (!inSub && def && def.submenu) {
      if (open.sub && open.sub.item === item) closeSub(true);
      else openSub(item, true);
      return;
    }
    const wrap = open.wrap;
    close(true);                     // close first: a prompt()/confirm() must not sit under it
    if (def && typeof def.onSelect === 'function') {
      try {
        const res = def.onSelect(wrap);
        if (res && typeof res.catch === 'function') res.catch(e => console.error(e));
      } catch (e) { console.error(e); }
    }
  }

  /* Busy state for long-running tools (e.g. a labor clone): disables the
     trigger and swaps its label for `text`; null restores it. The label
     span is never rewritten, so nothing has to remember literal text. */
  function setBusy(wrap, text) {
    if (!wrap) return;
    const btn = wrap.querySelector('.tools-menu-btn');
    if (!btn) return;
    if (open && open.wrap === wrap) close(false);
    const label = btn.querySelector('.tools-menu-label');
    const busy = btn.querySelector('.tools-menu-busy');
    btn.disabled = !!text;
    if (text) btn.setAttribute('aria-busy', 'true'); else btn.removeAttribute('aria-busy');
    if (busy) { busy.textContent = text || ''; busy.hidden = !text; }
    if (label) label.hidden = !!text;
    wrap.classList.toggle('is-busy', !!text);
  }

  // ── The one set of global listeners ──
  document.addEventListener('click', (e) => {
    const t = e.target;
    if (!(t instanceof Element)) return;
    const trigger = t.closest('.tools-menu-btn');
    if (trigger) {
      const wrap = trigger.closest('.tools-menu');
      if (!wrap) return;
      e.preventDefault();
      if (open && open.wrap === wrap) close(false);
      else show(wrap, 'first');
      return;
    }
    const item = t.closest('.tools-menu-item');
    if (item && open && (open.panel.contains(item) || (open.sub && open.sub.panel.contains(item)))) {
      e.preventDefault();
      activate(item);
    }
  });
  // Mouse hover opens a submenu (and moving onto another item of the main
  // menu closes it), like a desktop menu bar. Touch/pen use click.
  document.addEventListener('pointerover', (e) => {
    if (!open || e.pointerType !== 'mouse') return;
    const t = e.target;
    if (!(t instanceof Element)) return;
    const item = t.closest('.tools-menu-item');
    if (!item || !open.panel.contains(item)) return;
    if (item.classList.contains('has-sub')) {
      if (item.getAttribute('aria-disabled') !== 'true') openSub(item, false);
    } else if (open.sub && !open.sub.panel.classList.contains('is-cover')) {
      closeSub(false);
    }
  });
  // Outside press closes (pointerdown: iOS doesn't send click for taps on
  // non-interactive elements, and a stopPropagation()'d click elsewhere
  // can't keep a menu open). Capture so nothing can swallow it.
  document.addEventListener('pointerdown', (e) => {
    if (!open) return;
    const t = e.target;
    if (t instanceof Node && open.wrap.contains(t) && open.wrap.isConnected) return;
    close(false);
  }, true);
  document.addEventListener('keydown', (e) => {
    const t = e.target;
    if (!(t instanceof Element)) return;
    // Closed menu, focus on its trigger: ArrowDown / ArrowUp open it.
    if (t.classList.contains('tools-menu-btn') && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      const wrap = t.closest('.tools-menu');
      if (wrap && !(open && open.wrap === wrap)) {
        e.preventDefault();
        show(wrap, e.key === 'ArrowUp' ? 'last' : 'first');
        return;
      }
    }
    if (!open) return;
    if (e.key === 'Escape') {
      if (open.wrap.contains(t)) { e.preventDefault(); e.stopPropagation(); }
      if (open.sub && open.sub.panel.contains(t)) { closeSub(true); return; }
      close(open.wrap.contains(t));
      return;
    }
    const inSub = !!(open.sub && open.sub.panel.contains(t));
    if (!open.panel.contains(t) && t !== open.btn && !inSub) return;
    if (inSub && e.key === 'ArrowLeft') { e.preventDefault(); closeSub(true); return; }
    if (!inSub && e.key === 'ArrowRight' && t.classList.contains('has-sub')) {
      e.preventDefault();
      openSub(t, true);
      return;
    }
    const items = _items(inSub);
    const idx = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!items.length) return;
      const step = e.key === 'ArrowDown' ? 1 : -1;
      const next = idx < 0 ? (step > 0 ? 0 : items.length - 1) : (idx + step + items.length) % items.length;
      _focusItem(items[next]);
    } else if (e.key === 'Home' || e.key === 'End') {
      if (!items.length) return;
      e.preventDefault();
      _focusItem(items[e.key === 'Home' ? 0 : items.length - 1]);
    } else if (e.key === 'Tab') {
      close(false);
    }
  }, true);
  window.addEventListener('resize', () => { closeSub(false); place(); });
  window.addEventListener('scroll', (e) => {
    // Scrolling inside the menu itself (a long list) must not re-place it.
    if (open && e.target instanceof Node && (open.panel.contains(e.target)
        || (open.sub && open.sub.panel.contains(e.target)))) return;
    closeSub(false);
    place();
  }, true);

  return {register, html, close, setBusy, isOpen: () => !!open};
})();

/* ── Toast Notification ─────────────────────────────────────────── */
function showSaveToast(msg, type) {
  const toast = document.getElementById('save-toast');
  if (!toast) return;
  toast.textContent = msg;
  toast.className = 'save-toast show' + (type === 'error' ? ' toast-error' : '');
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => { toast.className = 'save-toast'; }, 2500);
}

function showMsg(el, text, type) {
  if (!el) return;
  el.textContent = text;
  el.className = 'field-msg field-msg-' + (type || 'info');
  el.style.display = text ? 'block' : 'none';
  clearTimeout(el._hideTimer);
  if (text) el._hideTimer = setTimeout(() => { el.style.display = 'none'; }, 4000);
}

function fmtDate(s) {
  if (!s) return '—';
  const str = String(s);
  // ISO WITH an offset (the server's _ts_out): show it in this browser's
  // local time. Anything else keeps the old first-16-characters display.
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)$/i.test(str)) {
    const d = parseServerTime(str);
    if (d) {
      const p2 = n => String(n).padStart(2, '0');
      return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} `
           + `${p2(d.getHours())}:${p2(d.getMinutes())}`;
    }
  }
  return str.substring(0, 16).replace('T', ' ');
}

function saveActive() {
  clearTimeout(saveTimer);
  if (activeTab === 'advance')   return saveAdvance();
  if (activeTab === 'schedule')  return saveSchedule();
  if (activeTab === 'postnotes') return savePostNotes();
  if (activeTab === 'staffing' && typeof saveLaborAll === 'function') return saveLaborAll();
  return Promise.resolve();
}

/* ── Advance Form ──────────────────────────────────────────────── */
/* Format an advance field's raw value for read-only display on the
   schedule tab. Mirrors the server-side `multi_filter` so the live
   value matches what a page refresh would render. */
function _formatAdvDisplay(val) {
  if (val === null || val === undefined) return '';
  let s = String(val).trim();
  if (!s || s === '-' || s === '—' || s === 'None' || s === 'none' || s === '[]') return '';
  if (s.startsWith('[') && s.endsWith(']')) {
    try {
      const arr = JSON.parse(s);
      if (Array.isArray(arr)) {
        return arr.map(x => String(x).trim()).filter(Boolean).join(', ');
      }
    } catch (e) { /* fall through */ }
  }
  return s;
}

/* Push live advance-form values into the read-only mirror divs on the
   Schedule tab so users see updates without a full page refresh. */
function _syncScheduleMirrors() {
  const form = document.getElementById('advance-form');
  if (!form) return;

  // Generic field-key mirrors (sched meta fields with advance_field_key)
  document.querySelectorAll('.sched-adv-mirror[data-adv-key]').forEach(div => {
    const key = div.dataset.advKey;
    if (!key) return;
    // Match collectAdvanceData: iterate all .adv-field with this key, last wins.
    let raw = '';
    form.querySelectorAll(`.adv-field[data-key="${CSS.escape(key)}"]`).forEach(el => {
      if (el.type === 'checkbox') {
        raw = el.checked ? 'true' : 'false';
      } else {
        raw = el.value || '';
      }
    });
    div.textContent = _formatAdvDisplay(raw) || div.dataset.metaFallback || '—';
  });

  // Composite load-in / load-out mirrors
  const readVal = (k) => {
    const el = form.querySelector(`.adv-field[data-key="${k}"]`);
    return (el && el.value || '').trim();
  };
  const liDate = readVal('load_in_date');
  const loDate = readVal('load_out_date');
  const liEl = document.querySelector('.sched-adv-mirror[data-mirror-type="load_in"]');
  const loEl = document.querySelector('.sched-adv-mirror[data-mirror-type="load_out"]');
  if (liEl) liEl.textContent = liDate || '—';
  if (loEl) loEl.textContent = loDate || '—';
}

/* Set an advance control to a stored value (3.87.0). A <select> that has no
   such option (an option removed from the form, a contact who left the
   department) gets one, marked "(no longer an option)", instead of
   silently showing something else. */
function _advSetValue(el, value) {
  el.value = value;
  if (el.tagName === 'SELECT' && el.value !== value && value !== '') {
    const o = document.createElement('option');
    o.value = value;
    o.textContent = value + ' (no longer an option)';
    o.className = 'adv-legacy-opt';
    el.appendChild(o);
    el.value = value;
  }
  _advPaintWidget(el);
}

/* The picks a multi-select's stored value holds, as strings. A value saved
   under another field type may parse to a number / bool / null / object:
   normalise like the server does (3.87.1). */
function _multiPicks(v) {
  let a;
  try { a = JSON.parse(v || '[]'); } catch (_) { a = [v]; }
  if (!Array.isArray(a)) a = [a];
  return a.filter(x => x != null && String(x) !== '').map(String);
}
function _multiSummary(list) {
  const summary = list.closest('.multi-check-popover')?.querySelector('.multi-check-summary');
  if (!summary) return;
  const sel = Array.from(list.querySelectorAll('input[type=checkbox]:checked')).map(cb => cb.value);
  summary.textContent = !sel.length ? '— Select —' : sel.length <= 2 ? sel.join(', ') : `${sel.length} selected`;
  summary.classList.toggle('is-empty', !sel.length);
}
/* Draw a composite widget (Yes/No slider, multi-select, arts group) from the
   value its hidden .adv-field holds. Never fires 'change': that would save. */
function _advPaintWidget(hidden) {
  if (hidden.type !== 'hidden') return;
  const track = hidden.parentElement.querySelector('.yn-track');
  if (track) { track.dataset.val = hidden.value || '-'; return; }
  const list = hidden.closest('.multi-check-list');
  if (list) {
    const picks = _multiPicks(hidden.value);
    const boxes = Array.from(list.querySelectorAll('input[type=checkbox]'));
    // A pick the form does not list gets a box, or the next click drops it.
    picks.filter(p => !boxes.some(cb => cb.value === p)).forEach(p => {
      const label = document.createElement('label'), cb = document.createElement('input'), em = document.createElement('em');
      label.className = 'multi-check-item multi-check-legacy';
      cb.type = 'checkbox'; cb.value = p;
      cb.disabled = list.classList.contains('multi-check-disabled');
      em.className = 'adv-legacy-em'; em.textContent = '(no longer an option)';
      label.append(cb, p + ' ', em);
      list.appendChild(label);
      boxes.push(cb);
    });
    boxes.forEach(cb => { cb.checked = picks.includes(cb.value); });
    // Saved picks: the auto-select helper must not second-guess them.
    if (picks.length) list.dataset.userTouched = '1';
    _multiSummary(list);
    return;
  }
  const select = hidden.closest('.arts-group-picker')?.querySelector('.arts-group-select');
  if (!select) return;
  if (hidden.value && !Array.from(select.options).some(o => o.value === hidden.value)) {
    select.insertBefore(new Option(hidden.value, hidden.value),
                        Array.from(select.options).find(o => o.value === '__new__') || null);
  }
  select.value = hidden.value;
}

/* Show a value the server holds in its control and make it the baseline.
   → true when the control changed. The caller runs the conditions + mirrors. */
function _advPut(el, key, value) {
  const before = _advFieldValue(el);
  if (_advBaseline && key in _advBaseline) _advBaseline[key] = value;
  if (el.type === 'checkbox') el.checked = (value === 'true');
  else if (el.value !== value) _advSetValue(el, value);
  _advKeepUnshowable(el, key, value);
  return _advFieldValue(el) !== before;
}

/* A control that still can't show the stored value (a checkbox holding
   text after a type change, a date input given free text): keep the
   baseline at what the control shows, so the next save of ANY field never
   posts the control's stand-in over the stored value. Nothing is sent for
   this key until someone really changes it here. */
function _advKeepUnshowable(el, key, value) {
  if (!_advBaseline || !(key in _advBaseline)) return;
  const local = _advFieldValue(el);
  if (local === value) return;
  _advBaseline[key] = local;
}

/* Values other people saved to a field while it was focused here: apply
   them once it is left, if nothing was typed into it meanwhile. */
function _advApplyPending() {
  let n = 0;
  Object.entries(_advPending).forEach(([key, value]) => {
    const el = document.querySelector(`#advance-form .adv-field[data-key="${CSS.escape(key)}"]`);
    if (!el || el === document.activeElement) return;
    const local = _advFieldValue(el);
    delete _advPending[key];
    if (_advBaseline && local !== _advBaseline[key]) return;   // typed here: this tab's edit wins
    _advPut(el, key, value);
    _flashField(el);
    n++;
  });
  if (n) { evaluateAllConditionals(); _syncScheduleMirrors(); }
}

function bindAdvanceForm() {
  const form = document.getElementById('advance-form');
  if (!form) return;
  _advBaseline = collectAdvanceData();
  form.addEventListener('focusout', () => setTimeout(_advApplyPending, 0));
  form.addEventListener('change', () => { evaluateAllConditionals(); _syncScheduleMirrors(); scheduleSave(); });
  form.addEventListener('input', () => { _syncScheduleMirrors(); scheduleSave(); });

  // ── Field presence ─────────────────────────────────────────────────────
  // Track which field this user is focused on; _focusedField rides along on
  // every sync/heartbeat poll so other people's pages can render the
  // per-field "X is here" chip + typing dots (_renderFieldIndicators).
  // The short debounce fires one extra poll right away so the chip appears
  // for others in ~1 poll cycle instead of waiting out the full interval,
  // without spamming requests while tabbing quickly through fields.
  let presencePushTimer = null;
  const pushPresence = () => {
    clearTimeout(presencePushTimer);
    presencePushTimer = setTimeout(() => {
      if (activeTab === 'advance') _pollAdvanceSync();
    }, 400);
  };
  form.addEventListener('focusin', e => {
    const el = e.target.closest('.adv-field[data-key]');
    const key = el && !el.readOnly ? el.dataset.key : null;   // readonly = view only, not editing
    if (key !== _focusedField) { _focusedField = key; pushPresence(); }
  });
  form.addEventListener('focusout', () => {
    // Let the follow-up focusin (tabbing to the next field) run first so a
    // field-to-field move doesn't emit a null blip in between.
    setTimeout(() => {
      if (!form.contains(document.activeElement) && _focusedField !== null) {
        _focusedField = null;
        pushPresence();
      }
    }, 0);
  });

  // Venue change: rebuild any already-rendered labor position dropdowns so
  // the user doesn't have to leave + re-enter the Labor tab to pick up the
  // new venue's positions. Refetches the catalog in case scheduler edits
  // also happened concurrently.
  const venueEl = form.querySelector('[data-key="venue"]');
  if (venueEl) {
    venueEl.addEventListener('change', () => {
      window.SHOW_VENUE = (venueEl.value || '').trim();
      if (typeof window._refreshLaborPositionsForVenue === 'function') {
        window._refreshLaborPositionsForVenue(true);
      }
    });
  }


  // On first fillout, default the load-out date to the load-in date. Only
  // fires when load-out is still blank, so it never overrides a date the
  // user (or a saved show) already set — most shows load out the same day.
  const loadInDateEl  = form.querySelector('[data-key="load_in_date"]');
  const loadOutDateEl = form.querySelector('[data-key="load_out_date"]');
  if (loadInDateEl && loadOutDateEl) {
    loadInDateEl.addEventListener('change', () => {
      // A date box fires while the year is still half typed (0002, 0020…).
      if (loadInDateEl.value >= '1900' && !loadOutDateEl.value) {
        loadOutDateEl.value = loadInDateEl.value;
        scheduleSave();
      }
    });
  }

  // Yes/No slider toggles
  form.querySelectorAll('.yn-slider').forEach(wrap => {
    if (wrap.dataset.ynBound) return;
    wrap.dataset.ynBound = '1';
    const track = wrap.querySelector('.yn-track');
    const hidden = wrap.querySelector('.adv-field');
    if (!track || !hidden) return;
    track.addEventListener('click', function() {
      if (wrap.classList.contains('yn-disabled')) return;
      const next = { '-': 'Yes', 'Yes': 'No', 'No': '-' };
      const val = next[track.dataset.val] ?? 'Yes';
      track.dataset.val = val;
      hidden.value = val;
      scheduleSave();
      evaluateAllConditionals();
    });
  });

  // Multi-select checkbox lists: restore saved selections from JSON
  form.querySelectorAll('.multi-check-list').forEach(list => {
    if (list.dataset.mlBound) return;
    list.dataset.mlBound = '1';
    const hidden = list.querySelector('.adv-field');
    if (!hidden) return;
    _advPaintWidget(hidden);
    // Mark as user-touched on any real click — change events also fire for
    // programmatic checks (the auto-select helper), so we discriminate via
    // a 'click' on the checkbox itself.
    list.addEventListener('click', (e) => {
      if (e.target && e.target.matches('input[type=checkbox]')) {
        list.dataset.userTouched = '1';
      }
    });
    // update on change
    list.addEventListener('change', () => {
      const selected = Array.from(list.querySelectorAll('input[type=checkbox]:checked')).map(cb => cb.value);
      hidden.value = JSON.stringify(selected);
      _multiSummary(list);
      scheduleSave();
    });
  });

  // Multi-select popover toggle (click trigger to open, outside-click / Esc to close)
  form.querySelectorAll('.multi-check-popover').forEach(pop => {
    if (pop.dataset.popBound) return;
    pop.dataset.popBound = '1';
    const trigger = pop.querySelector('.multi-check-trigger');
    const list = pop.querySelector('.multi-check-list');
    if (!trigger || !list) return;
    const setOpen = (open) => {
      list.hidden = !open;
      trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
      pop.classList.toggle('is-open', open);
    };
    trigger.addEventListener('click', (e) => {
      if (trigger.disabled) return;
      e.stopPropagation();
      setOpen(list.hidden);
    });
    list.addEventListener('click', (e) => e.stopPropagation());
    document.addEventListener('click', (e) => {
      if (!list.hidden && !pop.contains(e.target)) setOpen(false);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !list.hidden) setOpen(false);
    });
  });

  // Arts-group composite picker: <select> with "+ Add new…" that swaps in
  // a text input. Hidden .adv-field carries the canonical value.
  form.querySelectorAll('.arts-group-picker').forEach(picker => {
    if (picker.dataset.agpBound) return;
    picker.dataset.agpBound = '1';
    const hidden    = picker.querySelector('.arts-group-value');
    const select    = picker.querySelector('.arts-group-select');
    const newRow    = picker.querySelector('.arts-group-new-row');
    const newInput  = picker.querySelector('.arts-group-new-input');
    const cancelBtn = picker.querySelector('.arts-group-new-cancel');
    if (!hidden || !select) return;

    const showSelect = (selectedVal) => {
      newRow.style.display = 'none';
      select.style.display = '';
      if (selectedVal !== undefined) select.value = selectedVal;
    };
    const showNewInput = () => {
      select.style.display = 'none';
      newRow.style.display = 'flex';
      newInput.value = '';
      newInput.focus();
    };
    const commitNew = () => {
      const v = (newInput.value || '').trim();
      if (!v) { showSelect(hidden.value || ''); return; }
      // Inject as an option so it shows selected; on next page reload the
      // server-side INSERT OR IGNORE will canonicalize it.
      let opt = Array.from(select.options).find(o => o.value === v);
      if (!opt) {
        opt = document.createElement('option');
        opt.value = v;
        opt.textContent = v;
        // Insert before the "+ Add new…" sentinel if present.
        const sentinel = Array.from(select.options).find(o => o.value === '__new__');
        if (sentinel) select.insertBefore(opt, sentinel);
        else select.appendChild(opt);
      }
      hidden.value = v;
      showSelect(v);
      // No change event comes from here: conditions + schedule mirrors by hand.
      evaluateAllConditionals();
      _syncScheduleMirrors();
      scheduleSave();
    };

    select.addEventListener('change', () => {
      if (select.value === '__new__') {
        showNewInput();
      } else {
        hidden.value = select.value;
        scheduleSave();
      }
    });
    if (newInput) {
      newInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); commitNew(); }
        else if (e.key === 'Escape') { e.preventDefault(); showSelect(hidden.value || ''); }
      });
      newInput.addEventListener('blur', commitNew);
    }
    if (cancelBtn) {
      cancelBtn.addEventListener('mousedown', (e) => {
        // mousedown so it fires before newInput's blur handler.
        e.preventDefault();
        showSelect(hidden.value || '');
      });
    }
  });
}

function collectAdvanceData() {
  const data = {};
  document.querySelectorAll('#advance-form .adv-field').forEach(el => {
    const key = el.dataset.key;
    if (!key) return;
    data[key] = _advFieldValue(el);
  });
  return data;
}

function saveAdvance() {
  if (!SHOW_ID) return Promise.resolve();
  return _serializedSave('advance', _saveAdvanceNow);
}

// Advance + Post-Show notes save (3.32.0 live model): post ONLY the keys
// that differ from the baseline (what the server holds). `getBase()` is read
// again after the response, since the baseline object can be replaced while
// the save is in flight. `bumpSeq` marks a save so a racing poll is dropped.
async function _saveFieldMap(url, collect, getBase, bumpSeq) {
  const all = collect();
  const base = getBase();
  const changed = {};
  Object.entries(all).forEach(([k, v]) => { if (base[k] !== v) changed[k] = v; });
  if (!Object.keys(changed).length) { _isDirty = false; setSaveStatus('', ''); return; }
  bumpSeq();
  setSaveStatus('saving', 'Saving...');
  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(changed)
    });
    const d = await resp.json();
    if (d.success) {
      const after = getBase();
      Object.assign(after, changed);
      // Still dirty if the person kept typing while this save was in flight.
      const now = collect();
      _isDirty = Object.keys(now).some(k => now[k] !== after[k]);
      // No cursor jump past our own write any more (3.32.0): it could skip
      // someone else's edit that landed just before ours. Our own values
      // coming back are no-ops (same value as the field already shows).
      setSaveStatus('saved', '✓ Saved');
      showSaveToast('✓ Saved');
      setTimeout(() => setSaveStatus('', ''), 3000);
    } else {
      setSaveStatus('error', '✗ Not saved');
      showSaveToast('✗ ' + (d.error || 'Not saved'), 'error');
    }
  } catch(e) {
    setSaveStatus('error', '✗ Network error');
    showSaveToast('✗ Network error', 'error');
  }
}

function _saveAdvanceNow() {
  return _saveFieldMap(`/shows/${SHOW_ID}/save/advance`, collectAdvanceData,
                       () => (_advBaseline || (_advBaseline = {})),
                       () => { _advSaveSeq++; });
}

/* ── Schedule Form ──────────────────────────────────────────────── */
function bindScheduleForm() {
  const form = document.getElementById('schedule-form');
  if (!form) return;
  _schedInitBaseline();
  form.addEventListener('change', (e) => {
    // Day PM picker (3.35.0) saves on its own (show_labor_days), never
    // through the schedule autosave.
    if (e.target.closest && e.target.closest('.sched-daypm')) { _schedDayPmChange(e.target); return; }
    if (e.target.classList && e.target.classList.contains('sched-dark')) _applyDarkDays();
    _maybeAutoSortAfterEdit(e.target);
    scheduleSave();
  });
  _applyDarkDays();
  _schedDayPmInit(form);
  form.addEventListener('input',  (e) => {
    if (e.target.closest && e.target.closest('.sched-daypm')) return;
    scheduleSave();
  });
  form.querySelectorAll('tr.schedule-row[data-row-id]').forEach(_schedBindRowFocus);
  form.addEventListener('focusout', () => setTimeout(_schedApplyMetaPending, 0));
  // Time cells are normalised on blur by _bindScheduleTimeParsing.
}

/* Re-sort a day's rows by start time after a start-time cell is edited,
   so the timeline always stays in chronological order. */
function _maybeAutoSortAfterEdit(el) {
  if (!el || !el.classList || !el.classList.contains('sched-cell')) return;
  const tr = el.closest('tr.schedule-row');
  if (!tr) return;
  const cells = Array.from(tr.querySelectorAll('.sched-cell'));
  // Only the START column triggers a re-sort
  if (cells[0] !== el) return;
  const tbody = tr.closest('tbody');
  if (!tbody || !tbody.id) return;
  const m = /^schedule-rows-(.*)$/.exec(tbody.id);
  if (!m) return;
  sortSchedRowsByTime(m[1]);
}

/* Add a row to the day identified by dayKey (date string, or null for a dateless show) */
// The <tbody> of a day: dayKey = date string, or null / undefined / '' for
// a dateless show's one pane.
function _schedTbody(dayKey) {
  return document.getElementById(`schedule-rows-${dayKey || _SCHED_NO_DATE}`);
}

function addScheduleRow(dayKey) {
  const tbody = _schedTbody(dayKey);
  if (!tbody) return;
  const tr = _schedNewRow({});
  tbody.appendChild(tr);
  tr.querySelectorAll('.sched-cell')[0].focus();
}

function removeRow(btn) {
  btn.closest('tr').remove();
  scheduleSave();
}

/* ── Sort schedule rows by start time ──────────────────────────── */
function sortSchedRowsByTime(dayKey) {
  const tbody = _schedTbody(dayKey);
  if (!tbody) return;
  const rows = Array.from(tbody.querySelectorAll('.schedule-row'));
  rows.sort((a, b) => {
    const ta = a.querySelectorAll('.sched-cell')[0]?.value || '';
    const tb = b.querySelectorAll('.sched-cell')[0]?.value || '';
    // Empty times sort to the end
    if (!ta && !tb) return 0;
    if (!ta) return 1;
    if (!tb) return -1;
    // Next-day times ("1+00:30") sort after 23:59 of the same show day.
    const ka = _schedTimeKey(ta), kb = _schedTimeKey(tb);
    if (ka !== null && kb !== null) return ka - kb;
    const na = parseTimeToHHMM(ta);
    const nb = parseTimeToHHMM(tb);
    return na < nb ? -1 : na > nb ? 1 : 0;
  });
  rows.forEach(r => tbody.appendChild(r));
  _schedMarkReordered(tbody);
  scheduleSave();
}

/* ── Drag-to-reorder schedule rows ─────────────────────────────── */
let _dragSrc = null;   // the schedule row being dragged

function _bindRowDrag(tr) {
  const handle = tr.querySelector('.row-drag-handle');
  if (!handle) return;

  // Only enable dragging while the ⠿ handle is held — all other row buttons stay clickable
  handle.addEventListener('mousedown', () => { tr.draggable = true; });
  handle.addEventListener('mouseup',   () => { tr.draggable = false; });

  tr.addEventListener('dragstart', function(e) {
    _dragSrc = this;
    e.dataTransfer.effectAllowed = 'move';
    this.classList.add('row-dragging');
  });
  tr.addEventListener('dragend', function() {
    this.draggable = false;
    this.classList.remove('row-dragging');
    document.querySelectorAll('.schedule-row.row-drag-over').forEach(r => r.classList.remove('row-drag-over'));
    _dragSrc = null;
    scheduleSave();
  });
  tr.addEventListener('dragover', function(e) {
    if (!_dragSrc || _dragSrc === this) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    document.querySelectorAll('.schedule-row.row-drag-over').forEach(r => r.classList.remove('row-drag-over'));
    this.classList.add('row-drag-over');
  });
  tr.addEventListener('drop', function(e) {
    if (!_dragSrc || _dragSrc === this) return;
    e.preventDefault();
    const tbody = this.parentNode;
    const rows = Array.from(tbody.querySelectorAll('.schedule-row'));
    const srcIdx = rows.indexOf(_dragSrc);
    const tgtIdx = rows.indexOf(this);
    if (srcIdx < tgtIdx) {
      tbody.insertBefore(_dragSrc, this.nextSibling);
    } else {
      tbody.insertBefore(_dragSrc, this);
    }
    _schedMarkReordered(tbody);
  });
}

function _initRowDrag() {
  document.querySelectorAll('.schedule-row').forEach(tr => _bindRowDrag(tr));
}

/* ── Schedule Day Structure Sync ───────────────────────────────────────
   When the user adds / removes performances on the Advance Sheet or edits
   the load-in / load-out range, the Schedule tab's day-tab structure must
   grow/shrink to match. We fetch the canonical day list from the server
   and update the DOM in place — never removing a pane that exists locally,
   so unsaved row edits are never destroyed. */

async function _syncScheduleStructure() {
  if (!SHOW_ID) return;
  const form = document.getElementById('schedule-form');
  if (!form) return;
  try {
    const r = await fetch(`/shows/${SHOW_ID}/schedule-state`);
    if (!r.ok) return;
    const d = await r.json();
    if (!d || !d.success) return;
    _renderScheduleDays(d.schedule_days || []);
  } catch (_) { /* fail silently */ }
}

/* MM/DD slice used in day-tab labels (matches the Jinja "(d.perf_date|string)[5:] | replace('-','/')" expression). */
function _shortDateLabel(iso) {
  if (!iso) return '';
  return String(iso).slice(5).replace('-', '/');
}

/* Tab / header label of a day: "DAY n" or, for a date outside the show's
   dates that still holds rows (server flag `orphan`), "OFF-DATE" — or
   "FIRE WATCH" when a fire watch is all it has (`watch` 'only': it prints). */
function _schedDayLabel(d, short) {
  const date = d.perf_date ? (short ? _shortDateLabel(d.perf_date) : d.perf_date) : '';
  if (d.watch === 'only') return 'FIRE WATCH' + (date ? (short ? ' · ' : ': ') + date : '');
  if (d.floating && !d.perf_date) return 'NO DATE';
  if (d.orphan) return (short ? '⚠ OFF-DATE' : 'OFF-DATE') + (date ? (short ? ' · ' : ': ') + date : '');
  return `DAY ${d.day_num || ''}` + (date ? (short ? ' · ' : ': ') + date : '');
}

/* A pane whose day starts / stops floating (3.81.1: a date-only show gains
   or loses its first load date or performance): its rows' baseline day part
   follows, so they don't all read as edited and get re-saved. */
function _schedSetFloating(pane, d) {
  const was = pane.dataset.floating === '1';
  if (was === !!d.floating) return;
  if (d.floating) pane.dataset.floating = '1'; else delete pane.dataset.floating;
  if (typeof _schedRowBase === 'undefined') return;
  const day = _schedPaneDay(pane);
  pane.querySelectorAll('tr.schedule-row[data-row-id]').forEach(tr => {
    const id = parseInt(tr.dataset.rowId, 10);
    const old = _schedRowBase.get(id);
    if (!old) return;
    const b = JSON.parse(old); b[0] = day.day_date; b[1] = day.perf_id;
    _schedRowBase.set(id, JSON.stringify(b));
  });
}

const _SCHED_NO_DATE = '__null_day';   // app.py NO_DATE_DAY
function _renderScheduleDays(days) {
  const form = document.getElementById('schedule-form');
  if (!form || !days.length) return;
  days = days.slice();
  // The no-date pane (a show with no dates) becomes the first real day, so
  // unsaved rows typed before any date existed move with it.
  const existing = {};
  form.querySelectorAll('.sched-day-pane').forEach(p => { existing[p.dataset.dayKey] = p; });
  const fallback = !days.some(d => d.date_key === _SCHED_NO_DATE) && !existing[days[0].date_key]
    ? existing[_SCHED_NO_DATE] : null;
  // A pane this tab still holds rows in (e.g. its date just left the show's
  // range and the rows aren't saved there yet) stays listed as OFF-DATE:
  // hiding it would make the next save drop those rows.
  form.querySelectorAll('.sched-day-pane[data-day-key]').forEach(p => {
    const k = p.dataset.dayKey || '';
    if (!k || days.some(d => d.date_key === k)) return;
    if (p === fallback) return;
    if (!p.querySelector('.schedule-row')) { if (p.dataset.watch) p.remove(); return; }
    days.push({date_key: k, watch: p.dataset.watch, perf_date: /^\d{4}-\d{2}-\d{2}$/.test(k) ? k : null,
               perfs: [], perf_ids: [], primary_perf_id: null, orphan: true, day_num: 0});
  });
  days.sort((a, b) => ((a.orphan ? 1 : 0) - (b.orphan ? 1 : 0)) ||
    String(a.perf_date || '~' + a.date_key).localeCompare(String(b.perf_date || '~' + b.date_key)));

  if (fallback) {
    const firstKey = days[0].date_key;
    delete existing[_SCHED_NO_DATE];
    fallback.dataset.dayKey = firstKey;
    delete fallback.dataset.floating;     // _schedSetFloating below sets it again
    fallback.dataset.perfId = days[0].primary_perf_id || '';
    const tbody = fallback.querySelector('tbody');
    if (tbody) tbody.id = `schedule-rows-${firstKey}`;
    // The footer button was rendered with the old day key: re-bind it to the new date_key so clicking "+ Add Row" targets the
    // promoted day's tbody. (The header — Tools menu included — is fully
    // replaced below by _updateDayPaneHeader; the menus read the pane's
    // data-day-key when they open.)
    const footer = fallback.querySelector('.form-section-footer');
    if (footer) {
      const dk = JSON.stringify(firstKey);
      footer.innerHTML = `
        <button type="button" class="btn btn-ghost btn-sm" onclick='addScheduleRow(${dk})'>+ Add Row</button>
      `;
    }
    existing[firstKey] = fallback;
    // The rows' saved signature now carries the day: re-baseline them so they
    // don't all read as edited (which would shield other people's changes).
    if (typeof _schedRowBase !== 'undefined') {
      fallback.querySelectorAll('tr.schedule-row[data-row-id]').forEach(tr => {
        const id = parseInt(tr.dataset.rowId, 10);
        const old = _schedRowBase.get(id);
        if (old) {   // only the day part changes; an edit in flight stays an edit
          const b = JSON.parse(old); b[0] = firstKey; b[1] = null;
          _schedRowBase.set(id, JSON.stringify(b));
        } else {
          _schedRowBase.set(id, _schedSig(fallback, _schedCells(tr)));
        }
      });
      if (_schedOrderBase[_SCHED_NO_DATE] !== undefined) { _schedOrderBase[firstKey] = _schedOrderBase[_SCHED_NO_DATE]; delete _schedOrderBase[_SCHED_NO_DATE]; }
    }
  }

  // Build / refresh each pane in the order the server gave us, then re-insert
  // them so chronological order is preserved even when a new earlier date is
  // added between existing ones.
  const ordered = days.map((d, idx) => {
    if (existing[d.date_key]) {
      _schedSetFloating(existing[d.date_key], d);
      _updateDayPaneHeader(existing[d.date_key], d, idx + 1, days.length);
      _schedDayPmEnsure(existing[d.date_key]);   // e.g. the promoted fallback pane
      return existing[d.date_key];
    }
    return _buildDayPane(d, idx + 1, days.length);
  });

  // Find a stable anchor sibling: the element just before the first existing
  // day pane (typically the VENUE section or the day-tabs container). New
  // panes get inserted after it in server order. Orphan panes (in the DOM
  // but not in the server list) are left in place — they may hold unsaved
  // rows the user wants to keep.
  const firstPane = form.querySelector('.sched-day-pane');
  let prev = firstPane ? firstPane.previousElementSibling : null;
  ordered.forEach(p => {
    if (p.parentElement) p.parentElement.removeChild(p);
    if (prev && prev.parentElement) {
      prev.insertAdjacentElement('afterend', p);
    } else if (firstPane && firstPane.parentElement) {
      firstPane.parentElement.insertBefore(p, firstPane);
    } else {
      form.appendChild(p);
    }
    prev = p;
  });

  _syncDayTabs(form, days);
  // A dark-day checkbox that first appears now (new pane, or a 1-day show
  // becoming multi-day) needs a baseline, or every save would post it.
  if (typeof _schedMetaBaseline !== 'undefined') {
    days.forEach(d => {
      const k = 'dark_day:' + d.date_key;
      if (!(k in _schedMetaBaseline) && form.querySelector(`.sched-dark[data-key="${CSS.escape(k)}"]`)) {
        _schedMetaBaseline[k] = d.dark ? '1' : '';
      }
    });
  }
  _applyDarkDays();
}

/* Dark days (3.31.0): dim the pane, mark its tab, warn when it has rows
   (they won't print). Runs on load, after structure syncs and on toggle. */
function _applyDarkDays() {
  document.querySelectorAll('#schedule-form .sched-day-pane').forEach(pane => {
    const cb = pane.querySelector('.sched-dark');
    const dark = !!(cb && cb.checked);
    pane.classList.toggle('sched-day-dark', dark);
    const key = pane.dataset.dayKey;
    const tab = key ? document.querySelector(`.sched-day-tab[data-day-key="${CSS.escape(key)}"]`) : null;
    if (tab) {
      tab.classList.toggle('sched-day-tab-dark', dark);
      let tag = tab.querySelector('.sched-dark-tag');
      if (dark && !tag) {
        tag = document.createElement('span');
        tag.className = 'sched-dark-tag';
        tag.textContent = ' · DARK';
        tab.appendChild(tag);
      } else if (!dark && tag) tag.remove();
    }
    let note = pane.querySelector('.sched-dark-note');
    const hasRows = !!pane.querySelector('.schedule-row');
    if (dark && hasRows) {
      if (!note) {
        note = document.createElement('div');
        note.className = 'sched-dark-note';
        note.textContent = 'Dark day: the printed schedule does not show this day and its rows.';
        pane.querySelector('.form-section-header')?.insertAdjacentElement('afterend', note);
      }
    } else if (note) note.remove();
  });
}

/* ── Schedule Tools menus (tab toolbar + each day header) ───────────
   Who gets them: not restricted AND not read-only (window.CAN_USE_SHOW_TOOLS,
   show.html) — the same gate as the Jinja markup. Items are built when a
   menu opens, from the editor as it is NOW: window.SCHED_TEMPLATES (a
   template saved a minute ago is listed), the other days as the day tabs
   list them, the pane's current data-day-key (a promoted fallback
   pane included) and the day's performance times (the header's
   data-perf-times, re-rendered with every structure sync). Each item calls
   the same handler the old buttons / selects did. */
function _showToolsOk() {
  return !RESTRICTED && window.CAN_USE_SHOW_TOOLS !== false;
}
// The schedule editor is view-only for restricted / read-only pages AND for
// a schedule that follows another show (3.79.0, window.SCHED_FOLLOWS).
function _schedRO() {
  return (typeof RESTRICTED !== 'undefined' && RESTRICTED) || window.SCHED_FOLLOWS === true;
}

ToolsMenu.register('sched-tab', () => {
  const defs = [{label: 'Import from another show…',
                 title: 'Copy the production schedule of a different show into this show',
                 onSelect: () => openSchedImport()}];
  if (window.CAN_EDIT_SCHED_TEMPLATES) {
    defs.push({label: 'Save day as template…',
               title: 'Save a day of this schedule as a template that you can use again',
               onSelect: () => openSaveSchedTemplate()});
  }
  defs.push({separator: true});
  // Schedule PDF (3.81.0): a draft look writes nothing; Issue versions it.
  const sp = window.SCHED_PDF;
  if (sp && sp.showId) {
    defs.push({label: 'View draft PDF', title: 'The schedule at this time, marked DRAFT. The app does not issue a version.',
               onSelect: () => window.open(`/shows/${sp.showId}/export/schedule/draft.pdf`, '_blank', 'noopener')});
    if (sp.canIssue && typeof issueSchedulePdf === 'function') {
      defs.push({label: 'Issue PDF…', title: 'Issue the next version of the production schedule',
                 onSelect: () => issueSchedulePdf(sp.showId, null)});
    }
    defs.push({separator: true});
  }
  defs.push({label: 'History', title: 'Earlier versions of this schedule and the changes',
             onSelect: () => openHistory('schedule')});
  return defs;
});

ToolsMenu.register('sched-day', (wrap) => {
  const pane = wrap.closest('.sched-day-pane');
  const key = pane ? (pane.dataset.dayKey || null) : null;
  let times = [];
  try { times = JSON.parse(wrap.dataset.perfTimes || '[]'); } catch (_) { times = []; }
  if (!Array.isArray(times)) times = [];
  const defs = [];
  const templates = window.SCHED_TEMPLATES || [];
  // Templates ▸ (3.44.0): one entry; the list is its submenu.
  if (templates.length) {
    defs.push({label: 'Templates', title: 'Apply a saved template to this day',
               submenu: templates.map(t => ({
                 label: t.name || 'Untitled', title: 'Apply this template to this day',
                 onSelect: () => applySchedTemplate(t.id, key)}))});
  }
  // The OTHER days, as the day tabs list them right now (the tab strip only
  // shows when the show has more than one day — same rule as the old select).
  const tabStrip = document.querySelector('#schedule-form .sched-day-tabs');
  const others = (tabStrip && tabStrip.style.display !== 'none')
    ? Array.from(tabStrip.querySelectorAll('.sched-day-tab[data-day-key]'))
        .map(b => ({key: b.dataset.dayKey, label: b.textContent.replace(/\s+/g, ' ').trim()}))
        .filter(o => o.key && o.key !== key && document.getElementById(`schedule-rows-${o.key}`))
    : [];
  if (others.length) {
    defs.push({group: 'Copy from day', items: others.map(o => ({
      label: o.label, title: 'Replace the rows of this day with a copy of the rows of that day',
      onSelect: () => copySchedDay(o.key, key)}))});
  }
  defs.push({separator: true});
  if (times.length) {
    defs.push({label: times.length > 1 ? 'Pull show times' : 'Pull show time',
               title: 'Insert a SHOW START row for each performance on this day',
               onSelect: () => pullAdvanceTime(key, times)});
  }
  defs.push({label: 'Sort by time', title: 'Sort the rows by start time',
             onSelect: () => sortSchedRowsByTime(key)});
  return defs;
});

function _buildPaneHeader(d, dayNum, totalDays) {
  const perfTimes = (d.perfs || []).filter(p => p.perf_time).map(p => parseTimeToHHMM(p.perf_time));
  const dateLabel = (totalDays > 1 || d.orphan) ? ` — ${_esc(_schedDayLabel(d, false))}` : '';
  const timesLabel = perfTimes.length
    ? ` <span class="text-dim" style="font-weight:400">(${perfTimes.map(_esc).join(', ')})</span>`
    : '';
  const keyArg = JSON.stringify(d.date_key);
  let actions = '';
  if (!_schedRO() && d.watch !== 'only') {
    // Same markup as show.html's day header: the per-day Tools menu (built
    // when it opens — ToolsMenu 'sched-day') + the visible "+ Add Row".
    const tools = _showToolsOk()
      ? ToolsMenu.html('sched-day', {title: 'Day tools', data: {perfTimes}}) : '';
    actions = `
      <div class="sched-day-actions">
        ${tools}
        <button type="button" class="btn btn-sm btn-ghost" onclick='addScheduleRow(${keyArg})'>+ Add Row</button>
      </div>`;
  }
  const dark = (totalDays > 1 && d.perf_date && !d.orphan) ? `
      <label class="sched-dark-toggle" title="Do not include this day on the printed production schedule">
        <input type="checkbox" class="sched-meta sched-dark" data-key="dark_day:${_esc(d.date_key)}"
               ${d.dark ? 'checked' : ''} ${_schedRO() ? 'disabled' : ''}> Dark day — omit from print
      </label>` : '';
  return `
    <div class="form-section-header">
      <span class="section-icon">◈</span>
      TIMELINE${dateLabel}${timesLabel}
      ${dark}
      ${actions}
    </div>`;
}

function _updateDayPaneHeader(pane, d, dayNum, totalDays) {
  const header = pane.querySelector('.form-section-header');
  if (!header) return;
  _setOrphanNote(pane, d);
  const cur = header.querySelector('.sched-dark');
  if (cur) d = Object.assign({}, d, {dark: cur.checked});
  const tmp = document.createElement('div');
  tmp.innerHTML = _buildPaneHeader(d, dayNum, totalDays).trim();
  const fresh = tmp.firstElementChild;
  if (fresh) header.replaceWith(fresh);
}

function _setOrphanNote(pane, d) {
  const sec = pane.querySelector('.form-section');
  pane.querySelector('.sched-orphan-note')?.remove();
  // A day with only a fire watch takes no rows: they would not print.
  pane.querySelector('.form-section-footer')?.classList.toggle('hidden', d.watch === 'only');
  if (!d.orphan) { delete pane.dataset.watch; return; }
  pane.dataset.watch = d.watch || 'none';
  if (!sec) return;
  const fire = d.watch === 'only' || d.watch === 'some';
  const note = document.createElement('div');
  note.className = 'sched-orphan-note';
  note.innerHTML = `<strong>${_esc(d.perf_date || d.date_key)} is not in the dates of this show.</strong>
    ${fire ? 'The fire watch on this date prints on the production schedule.' : ''}
    ${d.watch === 'only' ? '' : `${fire ? 'The other rows' : 'These rows'} do not print. Copy them to a different day (Tools → Copy from day on that day) or delete them.`}`;
  sec.querySelector('.form-section-header')?.insertAdjacentElement('afterend', note);
}

function _buildDayPane(d, dayNum, totalDays) {
  const wrapper = document.createElement('div');
  wrapper.className = 'sched-day-pane hidden';
  wrapper.dataset.dayKey = d.date_key;
  wrapper.dataset.perfId = d.primary_perf_id || '';
  if (d.floating) wrapper.dataset.floating = '1';
  wrapper.style.display = 'none';
  const keyArg = JSON.stringify(d.date_key);
  const dragCol = _schedRO() ? '' : '<th style="width:24px"></th>';
  const delCol  = _schedRO() ? '' : '<th style="width:64px"></th>';
  const footer  = _schedRO() ? '' : `
      <div class="form-section-footer">
        <button type="button" class="btn btn-ghost btn-sm" onclick='addScheduleRow(${keyArg})'>+ Add Row</button>
      </div>`;
  wrapper.innerHTML = `
    <div class="form-section">
      ${_buildPaneHeader(d, dayNum, totalDays)}
      <div class="form-section-body no-pad">
        <table class="schedule-table">
          <thead>
            <tr>
              ${dragCol}
              <th style="width:100px">START</th>
              <th style="width:100px">END</th>
              <th>DESCRIPTION</th>
              <th style="width:160px">NOTES</th>
              ${delCol}
            </tr>
          </thead>
          <tbody id="schedule-rows-${_esc(d.date_key)}"></tbody>
        </table>
      </div>
      ${footer}
    </div>`;
  _setOrphanNote(wrapper, d);
  _schedDayPmEnsure(wrapper);
  return wrapper;
}

function _syncDayTabs(form, days) {
  let container = form.querySelector('.sched-day-tabs');
  const tabsRow = form.querySelector('.sched-tabs-row');
  if (tabsRow) tabsRow.classList.toggle('has-day-tabs', days.length > 1);
  if (days.length <= 1) {
    if (container) container.style.display = 'none';
    // Single day: make the one server pane visible; hide any orphans so the
    // tab doesn't show two timelines stacked on top of each other.
    if (days.length === 1) {
      const onlyKey = days[0].date_key;
      form.querySelectorAll('.sched-day-pane').forEach(p => {
        const show = (p.dataset.dayKey || '') === onlyKey;
        p.classList.toggle('hidden', !show);
        p.style.display = show ? '' : 'none';
      });
    }
    return;
  }
  if (!container) {
    container = document.createElement('div');
    container.className = 'sched-day-tabs';
    container.style.cssText = 'display:flex;gap:6px;padding:0 0 0 0;margin-bottom:0';
    const firstPane = form.querySelector('.sched-day-pane');
    if (tabsRow) tabsRow.insertBefore(container, tabsRow.firstChild);
    else if (firstPane) firstPane.parentElement.insertBefore(container, firstPane);
  } else {
    container.style.display = 'flex';
  }

  // Preserve the currently visible day if it still exists, otherwise fall
  // back to the first day.
  const visible = Array.from(form.querySelectorAll('.sched-day-pane'))
    .find(p => !p.classList.contains('hidden') && p.style.display !== 'none');
  let activeKey = visible?.dataset.dayKey || '';
  if (!days.some(d => d.date_key === activeKey)) activeKey = days[0].date_key;

  container.innerHTML = '';
  days.forEach((d, idx) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    const isActive = d.date_key === activeKey;
    btn.className = `btn btn-sm ${isActive ? 'btn-primary' : 'btn-ghost'} sched-day-tab` +
                    (d.orphan && d.watch !== 'only' ? ' sched-day-tab-orphan' : '');
    btn.dataset.dayKey = d.date_key;
    btn.dataset.perfId = d.primary_perf_id || '';
    btn.setAttribute('onclick', `switchSchedDay(${JSON.stringify(d.date_key)}, this)`);
    btn.textContent = _schedDayLabel(d, true);
    container.appendChild(btn);
  });

  // Hide/show panes to match the active day.
  form.querySelectorAll('.sched-day-pane').forEach(p => {
    const k = p.dataset.dayKey || '';
    const show = k === activeKey;
    p.classList.toggle('hidden', !show);
    p.style.display = show ? '' : 'none';
  });
}

function switchSchedDay(dayKey, btn) {
  document.querySelectorAll('.sched-day-tab').forEach(t => {
    t.classList.remove('btn-primary');
    t.classList.add('btn-ghost');
  });
  btn.classList.add('btn-primary');
  btn.classList.remove('btn-ghost');
  const key = String(dayKey == null ? '' : dayKey);
  document.querySelectorAll('.sched-day-pane').forEach(p => {
    const show = (p.dataset.dayKey || '') === key;
    p.classList.toggle('hidden', !show);
    p.style.display = show ? '' : 'none';
  });
}

/* Copy all rows from sourceKey day into targetKey day */
function copySchedDay(sourceKey, targetKey) {
  if (!confirm('Replace the rows of this day with a copy from the selected day?')) return;
  const src = document.getElementById(`schedule-rows-${sourceKey}`);
  const tgt = document.getElementById(`schedule-rows-${targetKey}`);
  if (!src || !tgt) return;
  // Piano Tuning rows belong to their own day: keep the target's, never copy.
  const keepPiano = Array.from(tgt.querySelectorAll('.piano-sched-row'));
  tgt.innerHTML = '';
  keepPiano.forEach(r => tgt.appendChild(r));
  src.querySelectorAll('.schedule-row:not(.piano-sched-row)').forEach(row => {
    tgt.appendChild(_schedNewRow(_schedCells(row)));
  });
  _schedMarkReordered(tgt);
  scheduleSave();
}

/* Parse a show-length string ("2:35", "2h 35m", "1hr 45min", "95") to minutes, or 0. */
function parseShowLengthToMinutes(s) {
  if (!s) return 0;
  const str = String(s).trim().toLowerCase();
  if (!str) return 0;
  // HH:MM
  let m = str.match(/^(\d+):(\d{1,2})$/);
  if (m) return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
  // "2h 35m" / "1hr 45min" / "2 hours 35 minutes"
  let hrs = 0, mins = 0;
  m = str.match(/(\d+)\s*(?:hrs?|hours?|h)\b/);
  if (m) hrs = parseInt(m[1], 10);
  m = str.match(/(\d+)\s*(?:mins?|minutes?|m)\b/);
  if (m) mins = parseInt(m[1], 10);
  if (hrs || mins) return hrs * 60 + mins;
  // plain number → minutes
  if (/^\d+$/.test(str)) return parseInt(str, 10);
  return 0;
}

/* Add `minutes` to an HH:MM string, returning the resulting HH:MM (24h, wraps at 24). */
function addMinutesToHHMM(hhmm, minutes) {
  const parts = String(hhmm || '').split(':');
  if (parts.length !== 2) return '';
  const h = parseInt(parts[0], 10), mi = parseInt(parts[1], 10);
  if (isNaN(h) || isNaN(mi)) return '';
  const total = (h * 60 + mi + minutes) % (24 * 60);
  const nh = Math.floor(total / 60), nm = total % 60;
  return `${String(nh).padStart(2, '0')}:${String(nm).padStart(2, '0')}`;
}

/* Insert a SHOW START row at the top of the day for each provided time */
function pullAdvanceTime(dayKey, perfTime) {
  const tbody = document.getElementById(`schedule-rows-${dayKey}`);
  if (!tbody) return;
  const times = Array.isArray(perfTime) ? perfTime : [perfTime];
  const lengthMin = parseShowLengthToMinutes(
    document.querySelector('[data-key="show_length"]')?.value || ''
  );
  const existing = new Set(
    Array.from(tbody.querySelectorAll('.schedule-row')).map(tr => {
      const cells = tr.querySelectorAll('.sched-cell');
      return (cells[0]?.value || '') + '|' + (cells[2]?.value || '').toUpperCase();
    })
  );
  times.slice().reverse().forEach(t => {
    const hhmm = parseTimeToHHMM(t);
    if (existing.has(hhmm + '|SHOW START')) return;
    const endTime = lengthMin > 0 ? addMinutesToHHMM(hhmm, lengthMin) : '';
    tbody.insertBefore(_schedNewRow({start_time: hhmm, end_time: endTime, description: 'SHOW START'}),
                       tbody.firstChild);
    _schedMarkReordered(tbody);
  });
  scheduleSave();
}

/* Ask user how to apply a template when the target day already has rows.
   Returns 'replace' | 'merge' | 'cancel'. */
function _confirmTemplateApply(existingCount) {
  return new Promise(resolve => {
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    overlay.style.cssText = 'display:flex;position:fixed;inset:0;background:rgba(0,0,0,0.55);z-index:9999;align-items:center;justify-content:center';
    overlay.innerHTML = `
      <div style="background:var(--bg-card);color:var(--text);padding:18px 20px;border-radius:6px;max-width:440px;border:1px solid var(--border);box-shadow:0 10px 40px rgba(0,0,0,0.4)">
        <h3 style="margin:0 0 8px;font-size:14px;letter-spacing:0.5px">APPLY TEMPLATE</h3>
        <p style="margin:0 0 16px;font-size:13px;line-height:1.45;color:var(--text-dim,#aaa)">
          This day has <strong>${existingCount}</strong> ${existingCount === 1 ? 'row' : 'rows'}.
          Replace them with the template, or add the template rows after them?
        </p>
        <div style="display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap">
          <button type="button" class="btn btn-ghost btn-sm" data-action="cancel">Cancel</button>
          <button type="button" class="btn btn-ghost btn-sm" data-action="merge">Merge (append)</button>
          <button type="button" class="btn btn-primary btn-sm" data-action="replace">Replace existing</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    let escHandler;
    const finish = (action) => {
      try { document.body.removeChild(overlay); } catch (e) {}
      if (escHandler) document.removeEventListener('keydown', escHandler);
      resolve(action);
    };
    overlay.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]');
      if (btn) finish(btn.dataset.action);
      else if (e.target === overlay) finish('cancel');
    });
    escHandler = (e) => { if (e.key === 'Escape') finish('cancel'); };
    document.addEventListener('keydown', escHandler);
    // Focus the safest default
    setTimeout(() => {
      const def = overlay.querySelector('[data-action="cancel"]');
      if (def) def.focus();
    }, 0);
  });
}

/* Apply a saved template to a day */
async function applySchedTemplate(templateId, dayKey) {
  if (!templateId) return;
  const tbody   = _schedTbody(dayKey);
  if (!tbody) return;

  // Count existing rows that have any content (so a single blank/placeholder
  // row doesn't trigger the prompt).
  const existingRows = Array.from(tbody.querySelectorAll('.schedule-row')).filter(tr =>
    _schedHasText(_schedCells(tr))
  );

  let mode = 'replace';
  if (existingRows.length > 0) {
    mode = await _confirmTemplateApply(existingRows.length);
    if (mode === 'cancel') return;
  }

  const resp = await fetch(`/api/schedule-templates/${templateId}`);
  const d = await resp.json();
  if (!d.rows) return;

  if (mode === 'replace') {
    // Piano Tuning rows aren't the PM's to replace — keep them.
    Array.from(tbody.querySelectorAll('.schedule-row:not(.piano-sched-row)')).forEach(tr => tr.remove());
  } else {
    // Merge: strip out any all-empty rows currently in the tbody so they
    // don't end up sandwiched between real entries.
    Array.from(tbody.querySelectorAll('.schedule-row')).forEach(tr => {
      if (!_schedHasText(_schedCells(tr))) tr.remove();
    });
  }

  d.rows.forEach(r => tbody.appendChild(_schedNewRow(r)));
  // Keep the day's rows chronological after applying — especially in merge
  // mode where template rows are appended after existing ones.
  sortSchedRowsByTime(dayKey);
}

/* ── Schedule: import from another show / save as template (3.30.0) ──
   Both work on the editor's DOM like templates and Copy-from do; the normal
   (revision-checked) autosave writes the result, so there is no second write
   path to the schedule. */
function _schedNewRow(r) {
  const tr = document.createElement('tr');
  tr.className = 'schedule-row';
  _schedSetHl(tr, r.highlight);
  tr.innerHTML = `
    <td class="drag-col"><span class="row-drag-handle" title="Drag to reorder">⠿</span></td>
    <td><input type="text" class="sched-cell" maxlength="40" placeholder="15:00" title="After midnight? Type 1+00:30" value="${_esc(r.start_time || '')}"></td>
    <td><input type="text" class="sched-cell" maxlength="40" placeholder="16:00" title="After midnight? Type 1+00:30" value="${_esc(r.end_time || '')}"></td>
    <td><input type="text" class="sched-cell" maxlength="2000" placeholder="Description" value="${_esc(r.description || '')}"></td>
    <td><input type="text" class="sched-cell" maxlength="2000" placeholder="Notes" value="${_esc(r.notes || '')}"></td>
    <td class="row-act-col">${_schedHlBtn()}<button type="button" class="row-del-btn" onclick="removeRow(this)">×</button></td>`;
  _bindRowDrag(tr);
  return tr;
}

/* ── Row highlight (3.104.0) ──
   tr[data-hl] = '1'–'4': a slot, never a color. The colors are the --shl-*
   variables in style.css (app.py SCHED_HIGHLIGHTS on paper). It is one more
   value of the row (_schedCells / _schedSig), so saves, the live merge, templates and
   History carry it like a cell. */
function _schedHl(v) { return /^[1-4]$/.test(String(v || '')) ? String(v) : ''; }
function _schedSetHl(tr, v) {
  v = _schedHl(v);
  if (v) tr.dataset.hl = v; else delete tr.dataset.hl;
}
function _schedHlBtn() {   // show.html and settings.html render the same markup
  return '<button type="button" class="row-hl-btn" title="Highlight this row" aria-label="Highlight this row" aria-haspopup="menu"></button>';
}
function _schedHlName(v) {
  return {1: 'yellow', 2: 'pink', 3: 'green', 4: 'blue'}[_schedHl(v)] || 'none';
}
function _schedHlDot(v) {   // a small mark for read-only lists (History, import)
  v = _schedHl(v);
  return v ? `<span class="sched-hl-dot" data-hl="${v}" title="Highlight: ${_esc(_schedHlName(v))}"></span>` : '';
}
let _schedHlMenu = null;    // {el, btn}: the one open picker
function _schedHlClose(refocus) {
  if (!_schedHlMenu) return;
  const {el, btn} = _schedHlMenu;
  _schedHlMenu = null;
  el.remove();
  btn.removeAttribute('aria-expanded');
  // After a mouse pick, leave the row: a focused row holds back live changes.
  if (refocus) btn.focus(); else btn.blur();
}
/* Keep the picker at its button (a scroll moves the row); close it when the
   button is out of view or gone. */
function _schedHlPlace() {
  if (!_schedHlMenu) return;
  const {el, btn} = _schedHlMenu;
  const r = btn.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight;
  if (!btn.isConnected || !r.width || r.bottom < 0 || r.top > window.innerHeight) { _schedHlClose(false); return; }
  el.style.left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + 'px';
  el.style.top = (r.bottom + 4 + h > window.innerHeight ? r.top - h - 4 : r.bottom + 4) + 'px';
}
function _schedHlOpen(btn) {
  _schedHlClose(false);
  const tr = btn.closest('tr');
  const cur = _schedHl(tr.dataset.hl);
  const el = document.createElement('div');
  el.className = 'sched-hl-menu';
  el.setAttribute('role', 'menu');
  el.setAttribute('aria-label', 'Highlight color');
  ['1', '2', '3', '4', ''].forEach(v => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'sched-hl-opt';
    b.dataset.v = v;
    b.setAttribute('role', 'menuitemradio');
    b.setAttribute('aria-checked', String(v === cur));
    b.title = v ? 'Highlight: ' + _schedHlName(v) : 'No highlight';
    b.setAttribute('aria-label', b.title);
    if (v) b.dataset.hl = v;   // the color rule
    el.appendChild(b);
  });
  el.addEventListener('click', e => {
    const b = e.target.closest('.sched-hl-opt');
    if (!b) return;
    const keyboard = e.detail === 0;
    if (tr.isConnected && _schedHl(tr.dataset.hl) !== b.dataset.v) {
      _schedSetHl(tr, b.dataset.v);
      if (tr.closest('#schedule-form')) scheduleSave();
      const m = tr.closest('.modal-overlay');   // the dirty-guard hears only input / change
      if (m) m.dataset.dirty = '1';
    }
    _schedHlClose(keyboard);
  });
  el.addEventListener('keydown', e => {
    const opts = [...el.children], i = opts.indexOf(document.activeElement);
    const step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
    if (step) { e.preventDefault(); opts[(i + step + opts.length) % opts.length].focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); _schedHlClose(true); }
    else if (e.key === 'Tab') _schedHlClose(true);
  });
  document.body.appendChild(el);
  btn.setAttribute('aria-expanded', 'true');
  _schedHlMenu = {el, btn};
  _schedHlPlace();
  (el.querySelector('[aria-checked="true"]') || el.firstChild).focus({preventScroll: true});
}
document.addEventListener('click', e => {
  const btn = e.target.closest && e.target.closest('.row-hl-btn');
  if (btn) {
    if (_schedHlMenu && _schedHlMenu.btn === btn) _schedHlClose(false); else _schedHlOpen(btn);
  } else if (_schedHlMenu && !_schedHlMenu.el.contains(e.target)) _schedHlClose(false);
});
window.addEventListener('scroll', _schedHlPlace, {capture: true, passive: true});
window.addEventListener('resize', _schedHlPlace);

/* The editor's days: [{key (null = single legacy pane), label, pane}] */
function _schedEditorDays() {
  return Array.from(document.querySelectorAll('#schedule-form .sched-day-pane')).map(p => {
    const key = p.dataset.dayKey || null;
    const tab = key ? document.querySelector(`.sched-day-tab[data-day-key="${CSS.escape(key)}"]`) : null;
    const label = tab ? tab.textContent.trim() : 'Timeline';
    const visible = !p.classList.contains('hidden') && p.style.display !== 'none';
    return {key, label: label.replace(/\s+/g, ' '), pane: p, visible};
  });
}

function _schedFmtDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
  return m ? `${+m[2]}/${+m[3]}/${m[1]}` : '';
}

function _schedDayRows(pane) {
  // Not .map(_schedCells): map's index argument would land in `sel`.
  return Array.from(pane.querySelectorAll('.schedule-row:not(.piano-sched-row)'))
    .map(tr => _schedCells(tr)).filter(_schedHasText);
}

function _schedModal(title, bodyHtml, footHtml, width) {
  const ov = document.createElement('div');
  ov.className = 'modal-overlay sched-tool-modal';
  ov.dataset.noDirtyGuard = '1';   // a search box / target pick isn't "unsaved work"
  ov.innerHTML = `
    <div class="modal-card" style="width:${width || 560}px;max-height:88vh;display:flex;flex-direction:column">
      <div class="modal-header"><span>${title}</span>
        <button type="button" class="modal-close" data-close>✕</button></div>
      <div class="modal-body" style="overflow-y:auto">${bodyHtml}</div>
      <div class="modal-footer">${footHtml}</div>
    </div>`;
  ov.addEventListener('click', e => {
    if (e.target === ov || e.target.closest('[data-close]')) ov.remove();
  });
  document.body.appendChild(ov);
  return ov;
}

function openSchedImport() {
  const ov = _schedModal('Import schedule from another show', `
      <p class="text-dim" style="margin:0;font-size:12px">Select a show. Then, for each of its days, select the day here that gets its rows.
        The app saves nothing until you click Import.</p>
      <input type="search" class="field-input" data-q placeholder="Search shows by name or venue…">
      <div data-list class="sched-import-list"><p class="text-dim">Loading…</p></div>`,
    `<button type="button" class="btn btn-ghost" data-close>Cancel</button>`, 620);
  const list = ov.querySelector('[data-list]');
  const q = ov.querySelector('[data-q]');
  let timer = null, seq = 0;
  async function load() {
    const my = ++seq;
    list.innerHTML = '<p class="text-dim">Loading…</p>';
    try {
      const r = await fetch(`/shows/${SHOW_ID}/schedule-import/sources?q=${encodeURIComponent(q.value.trim())}`);
      const d = await r.json();
      if (my !== seq) return;   // a newer search is already showing
      if (!d.success) throw new Error(d.error || 'failed');
      if (!d.shows.length) {
        list.innerHTML = '<p class="text-dim">No other show with a production schedule agrees with the search.</p>';
        return;
      }
      list.innerHTML = d.shows.map(sh => `
        <button type="button" class="sched-import-show" data-id="${sh.id}">
          <span><strong>${_esc(sh.name || 'Untitled')}</strong>${sh.archived ? ' <span class="badge">archived</span>' : ''}<br>
          <span class="text-dim">${_esc([_schedFmtDate(sh.date), sh.venue].filter(Boolean).join(' · '))}</span></span>
          <span class="text-dim">${sh.row_count} row${sh.row_count === 1 ? '' : 's'}</span>
        </button>`).join('');
    } catch (e) {
      list.innerHTML = '<p class="text-dim">Cannot load the shows.</p>';
    }
  }
  q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 250); });
  list.addEventListener('click', e => {
    const b = e.target.closest('.sched-import-show');
    if (b) { ov.remove(); _schedImportPick(parseInt(b.dataset.id, 10)); }
  });
  load();
  setTimeout(() => q.focus(), 0);
}

async function _schedImportPick(srcId) {
  let d;
  try {
    const r = await fetch(`/shows/${SHOW_ID}/schedule-import/${srcId}`);
    d = await r.json();
    if (!d.success) throw new Error(d.error || 'failed');
  } catch (e) {
    alert('Cannot load the schedule of that show.');
    return;
  }
  const targets = _schedEditorDays();
  const real = targets.filter(t => !t.pane.querySelector('.sched-orphan-note'));
  const opts = (sel) => ['<option value="">Do not import</option>'].concat(targets.map((t, i) =>
    `<option value="${i}" ${i === sel ? 'selected' : ''}>${_esc(t.label)}</option>`)).join('');
  const rowsHtml = d.days.map((sd, i) => {
    const def = real[i] ? targets.indexOf(real[i]) : -1;
    const preview = sd.rows.map(r =>
      `<tr><td>${_esc(r.start_time)}</td><td>${_esc(r.end_time)}</td><td>${_schedHlDot(r.highlight)}${_esc(r.description)}</td><td class="text-dim">${_esc(r.notes)}</td></tr>`).join('');
    return `
      <div class="sched-import-day">
        <div class="sched-import-day-head">
          <div><strong>${sd.orphan ? 'Off-date' : 'Day ' + sd.day_num}</strong>
            <span class="text-dim">${_esc(sd.label)} · ${sd.rows.length} row${sd.rows.length === 1 ? '' : 's'}</span>
            <button type="button" class="btn btn-xs btn-ghost" data-toggle="${i}">Show rows</button></div>
          <label class="sched-import-target">→ <select class="field-input" data-src="${i}">${opts(def)}</select></label>
        </div>
        <table class="data-table sched-import-preview" data-preview="${i}" hidden><tbody>${preview}</tbody></table>
      </div>`;
  }).join('') || '<p class="text-dim">That show has no schedule rows.</p>';
  const ov = _schedModal(`Import from “${_esc(d.show.name)}”`, `
      ${rowsHtml}
      <div class="sched-import-mode">
        <label><input type="radio" name="sched-imp-mode" value="merge" checked> Add to the rows already on the day</label>
        <label><input type="radio" name="sched-imp-mode" value="replace"> Replace the rows already on the day</label>
      </div>`,
    `<button type="button" class="btn btn-ghost" data-back>← Other show</button>
     <button type="button" class="btn btn-ghost" data-close>Cancel</button>
     <button type="button" class="btn btn-primary" data-go>Import</button>`, 680);
  ov.addEventListener('click', e => {
    const t = e.target.closest('[data-toggle]');
    if (t) {
      const tbl = ov.querySelector(`[data-preview="${t.dataset.toggle}"]`);
      tbl.hidden = !tbl.hidden;
      t.textContent = tbl.hidden ? 'Show rows' : 'Hide rows';
    }
    if (e.target.closest('[data-back]')) { ov.remove(); openSchedImport(); }
    if (e.target.closest('[data-go]')) {
      const mode = ov.querySelector('input[name="sched-imp-mode"]:checked').value;
      const plan = new Map();   // target index → rows
      ov.querySelectorAll('select[data-src]').forEach(sel => {
        if (sel.value === '') return;
        const ti = parseInt(sel.value, 10);
        plan.set(ti, (plan.get(ti) || []).concat(d.days[parseInt(sel.dataset.src, 10)].rows));
      });
      if (!plan.size) { alert('Select one or more days to import.'); return; }
      if (mode === 'replace') {
        const hit = [...plan.keys()].filter(ti => _schedDayRows(targets[ti].pane).length);
        if (hit.length && !confirm(`Replace the existing rows on ${hit.map(ti => targets[ti].label).join(', ')}? ` +
                                   'The version at this time stays in History.')) return;
      }
      let n = 0;
      plan.forEach((rows, ti) => {
        const tbody = targets[ti].pane.querySelector('tbody');
        if (!tbody) return;
        if (mode === 'replace') {
          tbody.querySelectorAll('.schedule-row:not(.piano-sched-row)').forEach(tr => tr.remove());
        } else {
          tbody.querySelectorAll('.schedule-row:not(.piano-sched-row)').forEach(tr => {
            if (!_schedHasText(_schedCells(tr))) tr.remove();
          });
        }
        rows.forEach(r => { tbody.appendChild(_schedNewRow(r)); n++; });
        sortSchedRowsByTime(targets[ti].key);   // also queues the save
      });
      ov.remove();
      window._schedNextNote = `Imported ${n} row${n === 1 ? '' : 's'} from ${d.show.name}` +
                              (mode === 'replace' ? ' (replaced)' : '');
      const first = targets[[...plan.keys()][0]];
      const tab = first.key ? document.querySelector(`.sched-day-tab[data-day-key="${CSS.escape(first.key)}"]`) : null;
      if (tab) switchSchedDay(first.key, tab);
      showSaveToast(`Imported ${n} row${n === 1 ? '' : 's'} from ${d.show.name} — saving…`);
    }
  });
}

function openSaveSchedTemplate() {
  const days = _schedEditorDays();
  const cur = Math.max(0, days.findIndex(t => t.visible));
  const dayPick = days.length > 1 ? `
      <label class="field-label">Day</label>
      <select class="field-input" data-day>${days.map((t, i) =>
        `<option value="${i}" ${i === cur ? 'selected' : ''}>${_esc(t.label)} (${_schedDayRows(t.pane).length} rows)</option>`).join('')}</select>` : '';
  const ov = _schedModal('Save day as template', `
      ${dayPick}
      <label class="field-label">Template name</label>
      <input type="text" class="field-input" data-name maxlength="120" placeholder="For example: Orchestra concert — one day">
      <p class="text-dim" style="margin:0;font-size:12px">All users can apply it from Tools → Templates on a day.
        If you use the name of a template that exists, this template replaces it.</p>`,
    `<button type="button" class="btn btn-ghost" data-close>Cancel</button>
     <button type="button" class="btn btn-primary" data-go>Save template</button>`, 480);
  const nameEl = ov.querySelector('[data-name]');
  setTimeout(() => nameEl.focus(), 0);
  ov.querySelector('[data-go]').addEventListener('click', async () => {
    const name = nameEl.value.trim();
    if (!name) { nameEl.focus(); return; }
    const day = days[days.length > 1 ? parseInt(ov.querySelector('[data-day]').value, 10) : 0];
    const rows = day ? _schedDayRows(day.pane) : [];
    if (!rows.length) { alert('That day has no rows to save.'); return; }
    const existing = (window.SCHED_TEMPLATES || []).find(t => (t.name || '').trim().toLowerCase() === name.toLowerCase());
    if (existing && !confirm(`Replace the existing template “${existing.name}” with these ${rows.length} rows?`)) return;
    const url = existing ? `/settings/schedule-templates/${existing.id}/edit` : '/settings/schedule-templates/add';
    try {
      const r = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                  body: JSON.stringify({name, rows})});
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.success) throw new Error(d.error || `HTTP ${r.status}`);
      // The day Tools menus read window.SCHED_TEMPLATES when they open, so
      // the new (or renamed) template is listed straight away.
      if (!existing) {
        window.SCHED_TEMPLATES = (window.SCHED_TEMPLATES || []).concat([{id: d.id, name}]);
      } else {
        existing.name = name;
      }
      ov.remove();
      showSaveToast(`✓ Template “${name}” saved (${rows.length} rows)`);
    } catch (e) {
      alert('Cannot save the template: ' + e.message);
    }
  });
}

function collectScheduleData() {
  const meta = {};
  document.querySelectorAll('#schedule-form .sched-meta').forEach(el => {
    const key = el.dataset.key;
    if (key) meta[key] = _schedMetaValue(el);
  });
  const rows = [];
  // Collect all day panes (multi-day or single legacy)
  document.querySelectorAll('.sched-day-pane').forEach(pane => {
    const rawPerfId = pane.dataset.perfId;
    const rawDayKey = pane.dataset.dayKey || '';
    const perfId    = (rawPerfId && rawPerfId !== '') ? parseInt(rawPerfId, 10) : null;
    const floating  = pane.dataset.floating === '1';
    const dayDate   = (!floating && /^\d{4}-\d{2}-\d{2}$/.test(rawDayKey)) ? rawDayKey : null;
    pane.querySelectorAll('.schedule-row').forEach(tr => {
      rows.push(Object.assign({perf_id: perfId, day_date: dayDate}, _schedCells(tr), {
        // Piano Tuning rows keep their link; the server re-derives their text.
        piano_tuning_id: tr.dataset.pianoId ? parseInt(tr.dataset.pianoId, 10) : null,
        fire_watch_id: tr.dataset.fireId ? parseInt(tr.dataset.fireId, 10) : null,
      }));
    });
  });
  return {meta, rows};
}

/* ── Schedule: row-level saves + live merge (3.30.0 / 3.32.0) ──────
   Works like the Advance form, row by row:
   - Every saved row carries its id (data-row-id). The page remembers what
     the server holds per row (_schedRowBase) and per day's order
     (_schedOrderBase); a save posts only rows added / changed / deleted
     here, plus the order of days reordered here. Two people editing
     different rows both keep their work; on the same row the last save wins
     for that row only. A stale tab can't delete or revert anything it
     didn't touch itself.
   - Every ~3 s the Schedule tab pulls the saved rows (+ Venue & Tech fields)
     and merges them into rows / fields with no unsaved edit here, so other
     people's (and your other tabs') changes appear without reloading.
   - Removing every row asks first; the server refuses an unconfirmed clear.
   - Venue & Tech fields are posted only when changed. */
let _schedRowBase = new Map();  // row id → signature the server holds
let _schedOrderBase = {};       // day key → JSON of saved row ids in order
let _schedMetaBaseline = {};    // meta values the server holds
let _schedReady = false;        // baselines taken (never save rows before)
let _schedClearDeclined = false;
let _schedSaveSeq = 0;          // a poll that raced a save is discarded
let _schedResyncNeeded = false; // a save's response was lost: re-adopt rows before saving again
const _schedRemotePending = new Map(); // row id → server row (null = deleted) held back while focused
let _schedMetaPending = {};     // meta key → server value held back while focused
let _schedSyncHash = '';
let _schedSyncBusy = false;
let _schedCid = 0;

function _schedPaneKey(pane) { return pane.dataset.dayKey || ''; }
function _schedPaneDay(pane) {
  // A date-only show's day floats (3.81.1): rows saved there carry no day,
  // so they follow the show date (and later the first real day).
  if (pane.dataset.floating === '1') return {day_date: null, perf_id: null};
  const k = _schedPaneKey(pane);
  const dayDate = /^\d{4}-\d{2}-\d{2}$/.test(k) ? k : null;
  const pid = pane.dataset.perfId ? parseInt(pane.dataset.perfId, 10) : null;
  return {day_date: dayDate, perf_id: dayDate ? null : pid};
}
function _schedCells(tr, sel = '.sched-cell') {
  const c = tr.querySelectorAll(sel);
  return {start_time: c[0]?.value || '', end_time: c[1]?.value || '',
          description: c[2]?.value || '', notes: c[3]?.value || '',
          highlight: _schedHl(tr.dataset.hl)};
}
function _schedSig(pane, vals) {
  const d = _schedPaneDay(pane);
  return JSON.stringify([d.day_date, d.perf_id, vals.start_time, vals.end_time, vals.description, vals.notes,
                         _schedHl(vals.highlight)]);
}
const _SCHED_SIG_COLS = ['day_date', 'perf_id', 'start_time', 'end_time', 'description', 'notes', 'highlight'];

/* Cell-level merge of a server row into an existing <tr>: cells not edited
   here take the server's value; cells edited here keep the edit. The row's
   baseline becomes the server state, so the next save sends only the cells
   that still differ. Returns the number of cells changed on screen. */
function _schedMergeRow(tr, pane, r) {
  const myPane = tr.closest('.sched-day-pane');
  const baseSig = _schedRowBase.get(r.id);
  const base = baseSig ? JSON.parse(baseSig) : null;
  const local = JSON.parse(_schedSig(myPane, _schedCells(tr)));
  const server = JSON.parse(_schedSig(pane, r));
  let n = 0;
  const cells = tr.querySelectorAll('.sched-cell');
  [2, 3, 4, 5].forEach(i => {
    const edited = base && local[i] !== base[i];
    if (edited || !cells[i - 2]) return;
    if (cells[i - 2].value !== server[i]) { cells[i - 2].value = server[i]; n++; }
  });
  if (!(base && local[6] !== base[6]) && local[6] !== server[6]) { _schedSetHl(tr, server[6]); n++; }
  const dayEdited = base && (local[0] !== base[0] || local[1] !== base[1]);
  if (myPane !== pane && !dayEdited) { pane.querySelector('tbody').appendChild(tr); n++; }
  _schedRowBase.set(r.id, _schedSig(pane, r));
  return n;
}

function _schedHasText(vals) {
  return [vals.start_time, vals.end_time, vals.description, vals.notes].some(v => String(v || '').trim());
}

/* Every PM row on the page: [{tr, pane, key, id, vals, sig}] + per-day order + panes. */
function _schedScan() {
  const rows = [], order = {}, panes = {};
  document.querySelectorAll('#schedule-form .sched-day-pane').forEach(pane => {
    const key = _schedPaneKey(pane);
    panes[key] = pane;
    order[key] = order[key] || [];
    pane.querySelectorAll('.schedule-row:not(.piano-sched-row)').forEach(tr => {
      const vals = _schedCells(tr);
      const id = tr.dataset.rowId ? parseInt(tr.dataset.rowId, 10) : null;
      rows.push({tr, pane, key, id, vals, sig: _schedSig(pane, vals)});
      order[key].push(id || tr);
    });
  });
  return {rows, order, panes};
}
/* Mark a day as reordered here (drag, sort, copy, template, import): only
   such days — or days with new rows to place — send an order op. */
function _schedMarkReordered(tbody) {
  const pane = tbody && tbody.closest ? tbody.closest('.sched-day-pane') : null;
  if (pane) pane.dataset.reordered = '1';
}
function _schedIdsJson(list) { return JSON.stringify(list.filter(x => typeof x === 'number')); }
/* A sort / drag that left the saved order unchanged (most start-time edits)
   is not a reorder: drop the flag, or this tab would stop following other
   people's drags on that day and later overwrite them. */
function _schedClearStaleReorder(pane, key, idsJson) {
  if (pane && pane.dataset.reordered === '1' && idsJson === (_schedOrderBase[key] || '[]')) delete pane.dataset.reordered;
}

function _schedInitBaseline() {
  if (!document.getElementById('schedule-form')) return;
  const {rows, order} = _schedScan();
  _schedRowBase = new Map();
  _schedRemotePending.clear();
  _schedMetaPending = {};
  rows.forEach(r => { if (r.id) _schedRowBase.set(r.id, r.sig); });
  _schedOrderBase = {};
  Object.entries(order).forEach(([k, l]) => { _schedOrderBase[k] = _schedIdsJson(l); });
  _schedMetaBaseline = Object.assign({}, collectScheduleData().meta);
  _schedReady = true;
}

/* The pending row changes: {upsert, delete, order, hasText, baseHadText}. */
function _schedPending() {
  const {rows, order, panes} = _schedScan();
  const upsert = [], seen = new Set();
  rows.forEach(r => {
    if (r.id) {
      seen.add(r.id);
      const baseSig = _schedRowBase.get(r.id);
      if (baseSig !== r.sig) {
        // Which cells differ from what the server holds — the save writes only those.
        const base = baseSig ? JSON.parse(baseSig) : [];
        const cur = JSON.parse(r.sig);
        const changed = _SCHED_SIG_COLS.filter((c, i) => base[i] !== cur[i]);
        upsert.push(Object.assign({id: r.id, changed, _tr: r.tr, _sig: r.sig}, _schedPaneDay(r.pane), r.vals));
      }
    } else if (_schedHasText(r.vals)) {   // a blank new row isn't worth saving yet
      if (!r.tr.dataset.cid) r.tr.dataset.cid = 'c' + (++_schedCid);
      upsert.push(Object.assign({ref: r.tr.dataset.cid, _tr: r.tr, _sig: r.sig}, _schedPaneDay(r.pane), r.vals));
    }
  });
  const del = [..._schedRowBase.keys()].filter(id => !seen.has(id));
  const ord = {}, place = {};
  Object.entries(order).forEach(([k, list]) => {
    const refs = list.map(x => typeof x === 'number' ? x
                       : (_schedHasText(_schedCells(x)) ? x.dataset.cid : null)).filter(Boolean);
    const hasNew = refs.some(x => typeof x === 'string');
    const idsJson = _schedIdsJson(refs);
    _schedClearStaleReorder(panes[k], k, idsJson);
    const reordered = panes[k] && panes[k].dataset.reordered === '1';
    if (reordered && idsJson !== (_schedOrderBase[k] || '[]')) ord[k] = refs;
    else if (hasNew) place[k] = refs;   // slot the new rows in; keep everyone else's order
  });
  const baseHadText = [..._schedRowBase.values()].some(sig => JSON.parse(sig).slice(2, 6).some(v => String(v).trim()));
  const hasText = rows.some(r => _schedHasText(r.vals));
  return {upsert, delete: del, order: ord, place, hasText, baseHadText,
          any: upsert.length || del.length || Object.keys(ord).length || Object.keys(place).length};
}

function _schedClearedBanner() {
  document.getElementById('sched-conflict-banner')?.remove();
  const pane = document.getElementById('tab-schedule');
  if (!pane) return;
  const div = document.createElement('div');
  div.id = 'sched-conflict-banner';
  div.className = 'sched-conflict-banner';
  div.innerHTML = `
    <div><strong>Schedule not cleared.</strong> The saved rows will come back into view here in a short time.</div>
    <div class="sched-conflict-actions">
      <button type="button" class="btn btn-sm btn-primary" data-act="reload">Reload</button>
    </div>`;
  div.addEventListener('click', e => {
    if (e.target.closest('[data-act="reload"]')) { _isDirty = false; location.reload(); }
  });
  pane.insertAdjacentElement('afterbegin', div);
}

function saveSchedule(opts) {
  if (!SHOW_ID) return Promise.resolve();
  return _serializedSave('schedule', () => _saveScheduleNow(opts || {}));
}

/* After a save whose response was lost (the server may have committed it):
   pull the saved rows and adopt any that match a new row here, so the next
   save updates them instead of inserting them a second time. */
async function _schedResync() {
  const form = document.getElementById('schedule-form');
  if (!form) return;
  const r = await fetch(`/shows/${SHOW_ID}/sync/schedule`);
  if (!r.ok) return;
  const st = await r.json();
  if (!st.success || !st.rows) return;
  const local = Array.from(form.querySelectorAll('tr.schedule-row:not([data-row-id]):not(.piano-sched-row)'));
  st.rows.forEach(sr => {
    if (_schedManaged(sr) || form.querySelector(`tr.schedule-row[data-row-id="${sr.id}"]`) || _schedRowBase.has(sr.id)) return;
    const pane = form.querySelector(`.sched-day-pane[data-day-key="${CSS.escape(sr.day)}"]`);
    if (!pane) return;
    const sig = _schedSig(pane, sr);
    const tr = local.find(t => t.closest('.sched-day-pane') === pane &&
                               (t._sentSig === sig || _schedSig(pane, _schedCells(t)) === sig));
    if (!tr) return;
    tr.dataset.rowId = sr.id; delete tr.dataset.cid; delete tr._sentSig;
    _schedRowBase.set(sr.id, sig);   // typing since the send stays a pending cell edit
    local.splice(local.indexOf(tr), 1);
  });
  _schedMerge(form, st);
  _schedResyncNeeded = false;
}

/* After a declined "save it empty?": the rows removed on this page were never
   deleted on the server — forget the local deletions so the next poll brings
   them back, instead of deleting them with the next edit. */
function _schedForgetDeletions() {
  const form = document.getElementById('schedule-form');
  const present = new Set();
  form.querySelectorAll('tr.schedule-row[data-row-id]').forEach(tr => {
    const id = parseInt(tr.dataset.rowId, 10);
    present.add(id);
    const base = _schedRowBase.get(id);
    if (!base) return;
    const b = JSON.parse(base), cells = tr.querySelectorAll('.sched-cell');   // blanked, not removed: put the text back
    [2, 3, 4, 5].forEach(i => { if (cells[i - 2] && cells[i - 2].value !== b[i]) cells[i - 2].value = b[i]; });
    _schedSetHl(tr, b[6]);
  });
  [..._schedRowBase.keys()].forEach(id => { if (!present.has(id)) _schedRowBase.delete(id); });
  _schedSyncHash = '';
}

async function _saveScheduleNow(opts) {
  // A follower schedule (3.79.0) is a read-only copy: nothing to save here.
  if (window.SCHED_FOLLOWS) return;
  if (_schedResyncNeeded) { try { await _schedResync(); } catch (_) { return; } }
  const metaAll = collectScheduleData().meta;
  const meta = {};
  Object.entries(metaAll).forEach(([k, v]) => { if (_schedMetaBaseline[k] !== v) meta[k] = v; });
  const payload = {meta};
  const p = _schedReady ? _schedPending() : {any: false};
  if (p.any) {
    let send = true;
    if (!p.hasText && p.baseHadText) {
      if (!_schedClearDeclined &&
          confirm('This removes ALL rows from the production schedule. Save it empty?')) {
        payload.allow_clear = true;
      } else {
        send = false;
        if (!_schedClearDeclined) { _schedClearedBanner(); _schedForgetDeletions(); }
        _schedClearDeclined = true;
      }
    } else {
      _schedClearDeclined = false;
    }
    if (send) {
      payload.ops = {
        upsert: p.upsert.map(u => { const o = Object.assign({}, u); delete o._tr; delete o._sig; return o; }),
        delete: p.delete, order: p.order, place: p.place,
      };
      // What each new row was sent as — the resync after a lost response
      // matches on this, not on cells the person may have kept typing into.
      p.upsert.forEach(u => { if (u.ref) u._tr._sentSig = u._sig; });
    }
  }
  if (payload.ops && window._schedNextNote) {
    payload.note = window._schedNextNote;   // the version gets a label
    window._schedNextNote = null;
  }
  if (!payload.ops && !Object.keys(meta).length) {
    _isDirty = false;
    setSaveStatus('', '');
    return;
  }
  _schedSaveSeq++;
  setSaveStatus('saving', 'Saving...');
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/save/schedule`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    const d = await resp.json().catch(() => ({}));
    if (d.success) {
      const ids = d.ids || {};
      if (payload.ops) {
        p.upsert.forEach(u => {
          let id = u.id;
          if (u.ref && ids[u.ref]) {
            id = ids[u.ref];
            u._tr.dataset.rowId = id;
            delete u._tr.dataset.cid;
          } else if (u.id && ids[String(u.id)]) {   // re-created after someone deleted it
            id = ids[String(u.id)];
            u._tr.dataset.rowId = id;
            _schedRowBase.delete(u.id);
          }
          if (id) _schedRowBase.set(id, u._sig);
        });
        p.delete.forEach(id => _schedRowBase.delete(id));
        Object.entries(Object.assign({}, p.place, p.order)).forEach(([k, refs]) => {
          // For a placement the server may hold a different order (someone
          // else's drag): baseline = our local order, so the next poll finds
          // the day clean and adopts the saved order.
          _schedOrderBase[k] = JSON.stringify(refs.map(r => typeof r === 'number' ? r : ids[r]).filter(Boolean));
          const pane = document.querySelector(`#schedule-form .sched-day-pane[data-day-key="${CSS.escape(k)}"]`)
                    || document.querySelector('#schedule-form .sched-day-pane:not([data-day-key])');
          if (pane) delete pane.dataset.reordered;
        });
      }
      Object.assign(_schedMetaBaseline, meta);
      _isDirty = !!(_schedPending().any) ||
                 Object.entries(collectScheduleData().meta).some(([k, v]) => _schedMetaBaseline[k] !== v);
      setSaveStatus('saved', '✓ Saved');
      showSaveToast('✓ Saved');
      setTimeout(() => setSaveStatus('', ''), 3000);
    } else {
      // No JSON refusal (a gateway 502/504 page): the server may still have
      // committed — treat like a lost response.
      if (payload.ops && !d.error) _schedResyncNeeded = true;
      setSaveStatus('error', '✗ Not saved');
      showSaveToast('✗ ' + (d.error || 'Not saved'), 'error');
    }
  } catch(e) {
    // The server may have committed before the response was lost: re-adopt
    // our new rows from it before the next save (never insert them twice).
    if (payload.ops) _schedResyncNeeded = true;
    setSaveStatus('error', '✗ Network error');
    showSaveToast('✗ Network error', 'error');
  }
}

/* A row owned by a piano tuning or a fire watch (a watch has one row for each
   of its times: fire_key names one): the selector of its <tr>
   ('' = an ordinary row). `.piano-sched-row` = every managed (read-only) row. */
function _schedManaged(r) {
  return r.piano_id ? `tr[data-piano-id="${r.piano_id}"]` : r.fire_id ? `tr[data-fire-key="${CSS.escape(r.fire_key)}"]` : '';
}

/* Build a <tr> for a row that came from the server. */
function _schedServerRow(r) {
  if (r.fire_id) {
    const tr = document.createElement('tr');
    tr.className = 'schedule-row piano-sched-row fire-sched-row';
    tr.dataset.fireId = r.fire_id;
    tr.dataset.fireKey = r.fire_key;
    tr.title = 'Fire Watch added this row. To change it, use the Fire Watch panel on the Advance tab.';
    tr.innerHTML = `
      ${_schedRO() ? '' : '<td class="drag-col"></td>'}
      <td><input type="text" class="sched-cell" value="${_esc(r.start_time)}" readonly tabindex="-1"></td>
      <td><input type="text" class="sched-cell" value="${_esc(r.end_time)}" readonly tabindex="-1"></td>
      <td><span class="fire-tag">FIRE WATCH</span><input type="hidden" class="sched-cell" value="${_esc(r.description)}"></td>
      <td><span class="fire-note">${_esc(r.notes)}</span><input type="hidden" class="sched-cell" value="${_esc(r.notes)}"></td>
      ${_schedRO() ? '' : '<td></td>'}`;
    return tr;
  }
  if (r.piano_id) {
    const tr = document.createElement('tr');
    tr.className = 'schedule-row piano-sched-row';
    tr.dataset.pianoId = r.piano_id;
    tr.title = "From Piano Tuning — edit it in the Advance tab's Piano Tuning panel";
    tr.innerHTML = `
      ${_schedRO() ? '' : '<td class="drag-col"></td>'}
      <td><input type="text" class="sched-cell" value="${_esc(r.start_time)}" readonly tabindex="-1"></td>
      <td><input type="text" class="sched-cell" value="${_esc(r.end_time)}" readonly tabindex="-1"></td>
      <td><input type="text" class="sched-cell" value="${_esc(r.description)}" readonly tabindex="-1"></td>
      <td><input type="text" class="sched-cell" value="${_esc(r.notes)}" readonly tabindex="-1"></td>
      ${_schedRO() ? '' : '<td><span class="piano-sched-lock" title="Piano Tuning controls this row">🎹</span></td>'}`;
    return tr;
  }
  const tr = _schedNewRow(r);
  tr.dataset.rowId = r.id;
  _schedBindRowFocus(tr);
  if (_schedRO()) {
    tr.querySelector('.drag-col')?.remove();
    tr.querySelector('.row-del-btn')?.closest('td')?.remove();
    tr.querySelectorAll('.sched-cell').forEach(i => { i.readOnly = true; });   // not disabled: long text stays scrollable
  }
  return tr;
}

function _schedSetCells(tr, r) {
  const c = tr.querySelectorAll('.sched-cell');
  let changed = false;
  ['start_time', 'end_time', 'description', 'notes'].forEach((f, i) => {
    if (c[i] && c[i].value !== (r[f] || '')) { c[i].value = r[f] || ''; changed = true; }
  });
  const note = tr.querySelector('.fire-note');
  if (note) note.textContent = r.notes || '';
  return changed;
}

/* Live poll: merge saved rows / fields into everything not edited here. */
async function _pollScheduleSync() {
  const form = document.getElementById('schedule-form');
  if (!SHOW_ID || !form || !_schedReady || _schedSyncBusy || _saveChains.schedule) return;
  _schedSyncBusy = true;
  const seq = _schedSaveSeq, pmSeq = _schedDayPmSeq;
  try {
    const r = await fetch(`/shows/${SHOW_ID}/sync/schedule?h=${encodeURIComponent(_schedSyncHash)}`);
    if (!r.ok) return;
    const st = await r.json();
    if (!st.success || st.same || seq !== _schedSaveSeq || pmSeq !== _schedDayPmSeq || _saveChains.schedule) return;
    const skipped = _schedMerge(form, st);
    // Rows/fields held back (focused here, or on a day this page has no pane
    // for yet) are delivered again by the next poll: commit the hash only
    // when everything was merged.
    _schedSyncHash = skipped ? '' : st.hash;
  } catch (_) {
  } finally { _schedSyncBusy = false; }
}

/* A server change to the row the person is sitting in (cursor there, nothing
   typed) is applied as soon as they leave it — unless they typed meanwhile. */
function _schedApplyPending(tr) {
  const id = tr.dataset.rowId ? parseInt(tr.dataset.rowId, 10) : null;
  if (!id || !_schedRemotePending.has(id)) return;
  const remote = _schedRemotePending.get(id);
  _schedRemotePending.delete(id);
  const pane = tr.closest('.sched-day-pane');
  if (!pane) return;
  const clean = _schedRowBase.get(id) === _schedSig(pane, _schedCells(tr));
  if (remote === null) {                                   // deleted elsewhere
    if (clean) { tr.remove(); _schedRowBase.delete(id); }  // edited here: the save re-creates it
    return;
  }
  const target = document.querySelector(`#schedule-form .sched-day-pane[data-day-key="${CSS.escape(remote.day)}"]`) || pane;
  if (_schedMergeRow(tr, target, remote)) _flashField(tr);
}
function _schedBindRowFocus(tr) {
  tr.addEventListener('focusout', () => setTimeout(() => {
    if (!tr.contains(document.activeElement)) _schedApplyPending(tr);
  }, 0));
}
function _schedApplyMetaPending() {
  Object.entries(_schedMetaPending).forEach(([key, value]) => {
    const el = document.querySelector(`#schedule-form .sched-meta[data-key="${CSS.escape(key)}"]`);
    if (!el || el === document.activeElement) return;
    delete _schedMetaPending[key];
    const local = _schedMetaValue(el);
    if (local !== (_schedMetaBaseline[key] ?? local)) return;
    _schedMetaBaseline[key] = value;
    if (local !== value) {
      if (el.type === 'checkbox') el.checked = value === '1'; else el.value = value;
      _flashField(el);
      _applyDarkDays();
    }
  });
}

/* Returns how many rows / fields could NOT be merged (focused here, or on a
   day with no pane yet) — the caller then leaves the hash uncommitted. */
function _schedMerge(form, st) {
  const focusTr = document.activeElement?.closest?.('#schedule-form tr.schedule-row') || null;
  const panes = {};
  form.querySelectorAll('.sched-day-pane').forEach(p => { panes[_schedPaneKey(p)] = p; });
  const byDay = {};
  (st.rows || []).forEach(r => { (byDay[r.day] = byDay[r.day] || []).push(r); });
  const serverIds = new Set((st.rows || []).filter(r => !_schedManaged(r)).map(r => r.id));
  const serverManaged = (st.rows || []).map(_schedManaged).filter(Boolean);
  let changes = 0, needStructure = false, skipped = 0;
  const touchedPanes = new Set(), placeNew = new Set();   // placeNew = managed rows this merge added
  // An off-date day whose fire watch came, left or got rows beside it: its
  // note, buttons and tab change.
  Object.entries(panes).forEach(([key, pane]) => {
    if (!pane.dataset.watch) return;
    const rows = byDay[key] || [], fire = rows.some(r => r.fire_id);
    const now = !fire ? 'none' : rows.some(r => !_schedManaged(r)) ? 'some' : 'only';
    if (!rows.length || now !== pane.dataset.watch) needStructure = true;
  });

  Object.entries(byDay).forEach(([key, rows]) => {
    const pane = panes[key];
    if (!pane) { needStructure = true; skipped += rows.length; return; }
    const tbody = pane.querySelector('tbody');
    rows.forEach(r => {
      const managed = _schedManaged(r);
      if (managed) {
        const tr = form.querySelector(managed);
        if (!tr) { const n = _schedServerRow(r); tbody.appendChild(n); placeNew.add(n); touchedPanes.add(pane); changes++; return; }
        if (tr.closest('.sched-day-pane') !== pane) { tbody.appendChild(tr); placeNew.add(tr); touchedPanes.add(pane); changes++; }
        if (_schedSetCells(tr, r)) changes++;
        return;
      }
      const sig = _schedSig(pane, r);
      let tr = form.querySelector(`tr.schedule-row[data-row-id="${r.id}"]`);
      if (tr) {
        if (sig === _schedRowBase.get(r.id)) { _schedRemotePending.delete(r.id); return; }   // nothing new
        if (tr === focusTr) {                              // applied when the row is left
          _schedRemotePending.set(r.id, r); skipped++;
          return;
        }
        _schedRemotePending.delete(r.id);
        const before = tr.closest('.sched-day-pane');
        const n = _schedMergeRow(tr, pane, r);           // cell-level: edits here are kept
        if (tr.closest('.sched-day-pane') !== before) touchedPanes.add(pane);
        if (n) { _flashField(tr); changes++; }
      } else {
        if (_schedRowBase.has(r.id)) return;              // deleted here, not saved yet
        tr = _schedServerRow(r);
        tbody.appendChild(tr);
        _schedRowBase.set(r.id, sig);
        touchedPanes.add(pane);
        _flashField(tr);
        changes++;
      }
    });
  });

  // Rows / managed rows deleted elsewhere.
  form.querySelectorAll('tr.schedule-row[data-row-id]').forEach(tr => {
    const id = parseInt(tr.dataset.rowId, 10);
    if (serverIds.has(id)) { if (_schedRemotePending.get(id) === null) _schedRemotePending.delete(id); return; }
    const dirty = _schedRowBase.get(id) !== _schedSig(tr.closest('.sched-day-pane'), _schedCells(tr));
    if (dirty) return;                                     // edited here: the save re-creates it
    if (tr === focusTr) { _schedRemotePending.set(id, null); skipped++; return; }
    tr.remove(); _schedRowBase.delete(id); changes++;
  });
  form.querySelectorAll('tr.piano-sched-row').forEach(tr => {
    if (!serverManaged.some(s => tr.matches(s))) { tr.remove(); changes++; }
  });

  // Order: adopt the saved order for a day this page hasn't reordered or
  // edited (and nobody is typing in); else just keep new rows in time order.
  Object.entries(byDay).forEach(([key, rows]) => {
    const pane = panes[key];
    if (!pane) return;
    const tbody = pane.querySelector('tbody');
    const localIds = [...tbody.querySelectorAll('tr.schedule-row[data-row-id]')].map(t => parseInt(t.dataset.rowId, 10));
    // Rows this merge just added aren't in the baseline yet: compare the
    // order of the rows the baseline knows, or a new row from someone else
    // would keep this tab from adopting the saved order.
    const baseIds = new Set(JSON.parse(_schedOrderBase[key] || '[]'));
    const knownOrder = JSON.stringify(localIds.filter(id => serverIds.has(id) && baseIds.has(id)));
    _schedClearStaleReorder(pane, key, knownOrder);
    const clean = !tbody.querySelector('tr.schedule-row:not([data-row-id]):not(.piano-sched-row)') &&
                  !(focusTr && tbody.contains(focusTr)) && pane.dataset.reordered !== '1' &&
                  knownOrder === (_schedOrderBase[key] || '[]') &&
                  [...tbody.querySelectorAll('tr.schedule-row[data-row-id]')].every(t =>
                    _schedRowBase.get(parseInt(t.dataset.rowId, 10)) === _schedSig(pane, _schedCells(t)));
    const want = rows.map(r => _schedManaged(r)
      ? tbody.querySelector(_schedManaged(r))
      : tbody.querySelector(`tr.schedule-row[data-row-id="${r.id}"]`)).filter(Boolean);
    if (clean) {
      const cur = [...tbody.querySelectorAll('tr.schedule-row')];
      if (want.length === cur.length && want.some((t, i) => t !== cur[i])) {
        want.forEach(t => tbody.appendChild(t));
        changes++;
      }
      _schedOrderBase[key] = JSON.stringify(rows.filter(r => !_schedManaged(r)).map(r => r.id));
    } else if (touchedPanes.has(pane)) {
      _schedPlaceByTime(tbody, rows, placeNew);
      // Not reordered here and nothing typed: the saved order is the baseline,
      // so an unrelated save from this tab never carries an order op.
      if (pane.dataset.reordered !== '1' && !tbody.querySelector('tr.schedule-row:not([data-row-id]):not(.piano-sched-row)')) {
        _schedOrderBase[key] = JSON.stringify(rows.filter(r => !_schedManaged(r)).map(r => r.id));
      }
    }
  });

  // Venue & Tech fields (+ dark days).
  const focusEl = document.activeElement;
  Object.entries(st.meta || {}).forEach(([key, value]) => {
    const el = form.querySelector(`.sched-meta[data-key="${CSS.escape(key)}"]`);
    if (!el) return;
    if (el === focusEl) {
      if (value !== (_schedMetaBaseline[key] ?? value)) { _schedMetaPending[key] = value; skipped++; }
      else delete _schedMetaPending[key];
      return;
    }
    const local = _schedMetaValue(el);
    if (local !== (_schedMetaBaseline[key] ?? local) && local !== value) return;
    _schedMetaBaseline[key] = value;
    if (local !== value) {
      if (el.type === 'checkbox') el.checked = value === '1'; else el.value = value;
      _flashField(el);
      changes++;
    }
  });
  // Day PM per dated day (3.35.0) — show_labor_days, saved elsewhere.
  const pm = _schedDayPmMerge(st);
  skipped += pm.skipped; changes += pm.changes;
  _applyDarkDays();
  if (needStructure && typeof _syncScheduleStructure === 'function') _syncScheduleStructure();
  if (changes) showSaveToast('↓ Schedule updated');
  return skipped;
}

/* Move rows that just arrived into time order without disturbing the rest. */
function _schedPlaceByTime(tbody, serverRows, managed) {
  const newIds = new Set(serverRows.filter(r => !_schedManaged(r)).map(r => String(r.id)));
  [...tbody.querySelectorAll('tr.schedule-row')].forEach(tr => {
    if (!managed.has(tr) && (!newIds.has(tr.dataset.rowId) || !tr.classList.contains('field-synced'))) return;
    const k = _schedTimeKey(_schedCells(tr).start_time);
    if (k === null) return;
    const before = [...tbody.querySelectorAll('tr.schedule-row')].find(o => {
      if (o === tr) return false;
      const ok = _schedTimeKey(_schedCells(o).start_time);
      return ok !== null && ok > k;
    });
    if (before) tbody.insertBefore(tr, before); else tbody.appendChild(tr);
  });
}

/* ── Day PM bar on the schedule editor (3.35.0) ──────────────────────────
   Each DATED day pane (off-date days too; never a __null_* day) has a bar between its header and its table: the
   day's covering PM picker and the on-duty PM's contact. The value is
   show_labor_days.cover_pm — the SAME setting as the Labor Requests tab's
   "Day PM" — saved via LaborDays.save (PUT /labor-days), never through the
   schedule autosave (the select carries no .sched-meta; bindScheduleForm
   routes its events here). State = window.SCHED_DAY_PM {show_pm, days:
   {iso: card}} (card = the PM on duty: cover, else show PM, is_cover says
   which); the 3 s schedule poll carries `day_pm` so other people's / other
   tabs' changes arrive live (a focused picker is left alone until blur). */
let _schedDayPm = {show_pm: null, days: {}};
let _schedDayPmSeq = 0;          // bumps on every Day PM save; a poll that raced one is discarded
const _schedDayPmPending = {};   // iso -> server card held while that picker is focused

function _schedDayPmIso(key) {
  const k = String(key || '');
  return /^\d{4}-\d{2}-\d{2}$/.test(k) ? k : '';
}
function _schedDayPmCover(iso) {
  const c = _schedDayPm.days[iso];
  return (c && c.is_cover && c.name) || '';
}
function _schedDayPmBlankLabel() {
  const sp = _schedDayPm.show_pm;
  return sp && sp.name ? `— Show PM (${sp.name}) —` : '— Show PM —';
}
/* A name with its whitespace runs collapsed to single spaces, ends trimmed. */
function _collapseWs(s) {
  return String(s || '').split(/\s+/).filter(Boolean).join(' ');
}

/* The card shown for a picked value: blank → the show PM; a name → its
   contact from the PM pool (or the server-resolved card already held). */
function _schedDayPmCardFor(iso, name) {
  name = _collapseWs(name);
  if (!name) return _schedDayPm.show_pm ? Object.assign({}, _schedDayPm.show_pm, {is_cover: false}) : null;
  const held = _schedDayPm.days[iso];
  if (held && held.is_cover && held.name === name) return held;
  const c = window.LaborDays && LaborDays.contactFor(name);
  return {name, title: (c && c.title) || '', phone: (c && c.phone) || '', email: (c && c.email) || '',
          is_cover: true, found: !!c};
}

function _schedDayPmBar(iso) {
  const bar = document.createElement('div');
  bar.className = 'sched-daypm';
  bar.dataset.date = iso;
  const lab = document.createElement('label');
  lab.className = 'sched-daypm-label';
  lab.textContent = 'Day PM';
  const sel = document.createElement('select');
  sel.className = 'field-input field-input-sm sched-daypm-select';
  sel.id = 'sched-daypm-' + iso;
  sel.title = "PM on duty this day (blank = the PM of the show). This is the same value as Day PM on the Labor Requests tab.";
  sel.disabled = !window.SCHED_DAY_PM_EDIT;
  lab.htmlFor = sel.id;
  const contact = document.createElement('span');
  contact.className = 'sched-daypm-contact';
  bar.append(lab, sel, contact);
  return bar;
}

/* Draw one bar from state: picker value + blank label + contact line. The
   options are rebuilt only when they'd change, and never under the cursor. */
function _schedDayPmRender(bar) {
  const iso = bar.dataset.date;
  const sel = bar.querySelector('.sched-daypm-select');
  const cover = _schedDayPmCover(iso);
  if (sel && sel !== document.activeElement) {
    const blank = _schedDayPmBlankLabel();
    const want = (LaborDays._pmNames || []).length + 1 + (cover && !(LaborDays._pmNames || []).includes(cover) ? 1 : 0);
    if (sel.value !== cover || sel.options.length !== want || (sel.options[0] && sel.options[0].textContent !== blank)) {
      LaborDays.buildPmSelect(sel, cover, blank);
    }
  }
  const card = _schedDayPm.days[iso] !== undefined ? _schedDayPm.days[iso] : _schedDayPmCardFor(iso, cover);
  LaborDays.contactInto(bar.querySelector('.sched-daypm-contact'), card);
}

/* Give a pane its bar when its key is an ISO date (new pane, promoted
   fallback pane), or drop it when it isn't. Idempotent. */
function _schedDayPmEnsure(pane) {
  if (!pane) return;
  const iso = _schedDayPmIso(pane.dataset.dayKey);
  let bar = pane.querySelector('.sched-daypm');
  if (bar && bar.dataset.date === iso) return;
  if (bar) bar.remove();
  if (!iso) return;
  const body = pane.querySelector('.form-section > .form-section-body');
  if (!body) return;
  bar = _schedDayPmBar(iso);
  body.parentElement.insertBefore(bar, body);
  if (_schedDayPm.days[iso] === undefined) {
    // A day this page had no card for: start from what's known (the Labor
    // tab's map, else the show PM) and let the next poll bring the server's.
    const known = window._laborDaysMap && window._laborDaysMap[iso];
    _schedDayPm.days[iso] = _schedDayPmCardFor(iso, known ? known.cover_pm : '');
    _schedSyncHash = '';
  }
  _schedDayPmRender(bar);
}

function _schedDayPmInit(form) {
  const init = window.SCHED_DAY_PM || {};
  _schedDayPm = {show_pm: init.show_pm || null, days: Object.assign({}, init.days || {})};
  form.querySelectorAll('.sched-day-pane').forEach(_schedDayPmEnsure);
  // A remote value held back while a picker had focus lands on blur.
  form.addEventListener('focusout', (e) => {
    if (e.target.classList && e.target.classList.contains('sched-daypm-select')) {
      setTimeout(_schedDayPmApplyPending, 0);
    }
  });
  if (!window.LaborDays) return;
  LaborDays.pmNames().then(() => {
    form.querySelectorAll('.sched-daypm').forEach(_schedDayPmRender);
  });
}

/* Labor Requests tab twin: keep its map + "Day PM" select on the same value. */
function _schedDayPmToLabor(iso, cover) {
  const map = window._laborDaysMap;
  if (map) {
    const e = map[iso];
    if (cover) map[iso] = {cover_pm: cover, day_notes: (e && e.day_notes) || ''};
    else if (e && e.day_notes) e.cover_pm = '';
    else delete map[iso];
  }
  document.querySelectorAll(`.labor-day[data-work-date="${iso}"] .labor-day-pm`).forEach(sel => {
    if (sel === document.activeElement || sel.value === cover) return;
    LaborDays.pmNames().then(() => { if (sel.value !== cover) LaborDays.buildPmSelect(sel, cover); });
  });
}

/* A covering PM saved for `iso` (here, on the Labor tab, or by someone
   else): update state + this page's pickers. */
function _schedDayPmSet(iso, cover, card) {
  iso = _schedDayPmIso(iso);
  if (!iso) return false;
  const before = _schedDayPmCover(iso);
  const known = _schedDayPm.days[iso] !== undefined;
  _schedDayPm.days[iso] = card !== undefined ? card : _schedDayPmCardFor(iso, cover);
  const bar = document.querySelector(`#schedule-form .sched-daypm[data-date="${iso}"]`);
  if (bar) _schedDayPmRender(bar);
  const now = _schedDayPmCover(iso);
  if (now !== before) _schedDayPmToLabor(iso, now);
  return known && now !== before;
}
/* Called by show.html's Labor tab after it saves a day's PM. */
window.schedDayPmExternal = function (iso, cover) {
  _schedDayPmSeq++;
  const bar = document.querySelector(`#schedule-form .sched-daypm[data-date="${_schedDayPmIso(iso)}"]`);
  if (_schedDayPmSet(iso, cover || '') && bar) _flashField(bar);
};

function _schedDayPmChange(sel) {
  if (!sel || !sel.classList.contains('sched-daypm-select')) return;
  const bar = sel.closest('.sched-daypm');
  const iso = bar ? _schedDayPmIso(bar.dataset.date) : '';
  if (!iso || !SHOW_ID) return;
  if (!window.SCHED_DAY_PM_EDIT) { _schedDayPmRender(bar); return; }
  // Show the picked PM's contact right away; the save confirms it.
  LaborDays.contactInto(bar.querySelector('.sched-daypm-contact'), _schedDayPmCardFor(iso, sel.value));
  _serializedSave('daypm', async () => {
    const cur = document.querySelector(`#schedule-form .sched-daypm[data-date="${iso}"] .sched-daypm-select`) || sel;
    const want = cur.value;
    if (want === _schedDayPmCover(iso)) return;      // a queued save already posted it
    _schedDayPmSeq++;
    const res = await LaborDays.save(SHOW_ID, iso, {cover_pm: want});
    _schedDayPmSeq++;
    if (!res || !res.success) {
      showSaveToast('✗ ' + ((res && res.error) || 'Day PM not saved'), 'error');
      if (cur.value === want) {                      // put back what the server holds
        const b = cur.closest('.sched-daypm');
        if (b) { cur.blur(); _schedDayPmRender(b); }
      }
      return;
    }
    _schedDayPmSet(iso, (res.day && res.day.cover_pm) || '');
    showSaveToast('✓ Day PM saved');
  });
}

function _schedDayPmApplyPending() {
  Object.keys(_schedDayPmPending).forEach(iso => {
    const bar = document.querySelector(`#schedule-form .sched-daypm[data-date="${iso}"]`);
    const sel = bar && bar.querySelector('.sched-daypm-select');
    if (sel && sel === document.activeElement) return;
    const card = _schedDayPmPending[iso];
    delete _schedDayPmPending[iso];
    if (_saveChains.daypm) return;                   // our save wins; the poll re-delivers
    if (_schedDayPmSet(iso, (card && card.is_cover && card.name) || '', card) && bar) _flashField(bar);
  });
}

/* Poll merge: {skipped, changes}. Nothing is merged while one of this
   page's Day PM saves is in flight (the next poll carries the result). */
function _schedDayPmMerge(st) {
  const dp = st && st.day_pm;
  const out = {skipped: 0, changes: 0};
  if (!dp || !dp.days) return out;
  if (_saveChains.daypm) { out.skipped = 1; return out; }
  _schedDayPm.show_pm = dp.show_pm || null;   // the blank option names the show PM
  document.querySelectorAll('#schedule-form .sched-daypm').forEach(bar => {
    const iso = bar.dataset.date;
    if (!Object.prototype.hasOwnProperty.call(dp.days, iso)) return;   // a pane the server doesn't list
    const card = dp.days[iso] || null;
    const cover = (card && card.is_cover && card.name) || '';
    const sel = bar.querySelector('.sched-daypm-select');
    // Compare as the server stores it (whitespace collapsed), so a picked
    // name the save normalised isn't "different" on every poll.
    if (sel && sel === document.activeElement && _collapseWs(sel.value) !== cover) {
      _schedDayPmPending[iso] = card;
      out.skipped++;
      return;
    }
    delete _schedDayPmPending[iso];
    if (_schedDayPmSet(iso, cover, card)) { _flashField(bar); out.changes++; }
  });
  return out;
}

/* ── Post-Show Notes ──────────────────────────────────────────── */
function bindPostNotesForm() {
  const form = document.getElementById('postnotes-form');
  if (!form) return;
  _notesBaseline = collectPostNotesData();
  form.addEventListener('focusout', () => setTimeout(_notesApplyPending, 0));
  form.addEventListener('change', () => scheduleSave());
  form.addEventListener('input', () => scheduleSave());
}

function collectPostNotesData() {
  const data = {};
  document.querySelectorAll('#postnotes-form .notes-field').forEach(el => {
    const key = el.dataset.key;
    if (key) data[key] = el.value;
  });
  return data;
}

let _notesBaseline = null;   // {field_key: value} the server holds (3.32.0)
let _notesSaveSeq = 0;
let _notesSyncHash = '';
let _notesSyncBusy = false;

let _notesPending = {};      // other people's values for the field focused here

function savePostNotes() {
  if (!SHOW_ID) return Promise.resolve();
  return _serializedSave('postnotes', _savePostNotesNow);
}

function _notesApplyPending() {
  Object.entries(_notesPending).forEach(([key, value]) => {
    const el = document.querySelector(`#postnotes-form .notes-field[data-key="${CSS.escape(key)}"]`);
    if (!el || el === document.activeElement) return;
    delete _notesPending[key];
    if (_notesBaseline && el.value !== _notesBaseline[key]) return;
    if (_notesBaseline) _notesBaseline[key] = value;
    if (el.value !== value) { el.value = value; _flashField(el); }
  });
}

function _savePostNotesNow() {
  return _saveFieldMap(`/shows/${SHOW_ID}/save/postnotes`, collectPostNotesData,
                       () => (_notesBaseline || (_notesBaseline = {})),
                       () => { _notesSaveSeq++; });
}

/* Live Post-Show notes (3.32.0): every ~3 s on that tab, merge fields other
   people / other tabs saved into fields with no unsaved edit here. */
async function _pollPostNotesSync() {
  if (!SHOW_ID || _notesSyncBusy || !document.getElementById('postnotes-form')) return;
  _notesSyncBusy = true;
  const seq = _notesSaveSeq;
  try {
    const r = await fetch(`/shows/${SHOW_ID}/sync/postnotes?h=${encodeURIComponent(_notesSyncHash)}`);
    if (!r.ok) return;
    const d = await r.json();
    if (!d.success || d.same || seq !== _notesSaveSeq) return;
    const focused = document.activeElement;
    let n = 0, skipped = 0;
    Object.entries(d.notes || {}).forEach(([key, value]) => {
      const el = document.querySelector(`#postnotes-form .notes-field[data-key="${CSS.escape(key)}"]`);
      if (!el) return;
      if (el === focused) { _notesPending[key] = value; skipped++; return; }
      if (_notesBaseline && key in _notesBaseline && el.value !== _notesBaseline[key] && el.value !== value) return;
      if (_notesBaseline) _notesBaseline[key] = value;
      if (el.value !== value) { el.value = value; _flashField(el); n++; }
    });
    // A field held back for focus is applied on focusout; until then the hash
    // isn't committed, so the next poll delivers it again.
    _notesSyncHash = skipped ? '' : d.hash;
    if (n) showSaveToast(`↓ ${n} note${n > 1 ? 's' : ''} updated`);
  } catch (_) {
  } finally { _notesSyncBusy = false; }
}

/* ── Conditional Fields ──────────────────────────────────────────── */
let _evalCondDepth = 0;
function evaluateAllConditionals() {
  // Recursion guard: dispatching change events on auto-reset selects below
  // can re-enter via the form-level change listener.
  if (_evalCondDepth >= 4) return;
  _evalCondDepth++;
  try { return _evaluateAllConditionalsImpl(); }
  finally { _evalCondDepth--; }
}
// Mac/iOS keyboards silently substitute smart punctuation while typing —
// '≠' for '!=' (Option+=) and curly quotes for straight ones — which would
// never match the stored field values. Compare everything in ASCII form.
function _normalizeCondPunct(s) {
  return String(s ?? '')
    .replace(/≠/g, '!=')
    .replace(/[‘’ʼ]/g, "'")
    .replace(/[“”]/g, '"');
}
/* THE parser of a show-when condition (3.99.0): the evaluator below, the
   checker / builder in Settings (form_conditions.js) and the form preview all
   read it, so what they say is what the form does.
   → groups joined by '||' (ANY must be true), each a list of clauses joined
   by '&&' (ALL must be true): [[{raw, key, op: 'is' | 'not' | null, values}]].
   '=' = the value is one of the list, '!=' = it is none of them; a comma
   always splits; the value "" (two quotes) = no answer. op null = no '=' in
   it: skipped. '||' is an operator only when a rule (key=, key!=) follows it,
   so an answer with '||' in its text stays an answer. */
const _COND_OR = /\|\|(?=\s*(?:(?!&&)[^\s=!|,])+\s*!?=)/;
function parseShowWhenGroups(cond) {
  return _normalizeCondPunct(cond).split(_COND_OR).map(g => g.split('&&').map(c => c.trim()).filter(Boolean).map(raw => {
    const neq = raw.indexOf('!='), eq = raw.indexOf('=');
    if (eq === -1) return {raw, key: '', op: null, values: []};
    const at = neq !== -1 ? neq : eq;
    return {raw, key: raw.slice(0, at).trim(), op: neq !== -1 ? 'not' : 'is',
            values: raw.slice(at + (neq !== -1 ? 2 : 1)).split(',').map(v => v.trim()).filter(Boolean).map(v => v === '""' ? '' : v)};
  })).filter(g => g.length);
}
/* Every clause of every group, for readers that only need the triggers. */
function parseShowWhen(cond) { return parseShowWhenGroups(cond).flat(); }
/* The control that holds a trigger's value. Never a bare [data-key] lookup:
   a form section, a multi-select list and the arts-group picker carry
   data-key on a <div> too, which has no value — conditions on those fields
   could never be true until 3.99.0. */
function _condTrigger(key) {
  const k = CSS.escape(key);
  return document.querySelector(`#advance-form .adv-field[data-key="${k}"]`)
      || document.querySelector(`input[data-key="${k}"], select[data-key="${k}"], textarea[data-key="${k}"]`);
}
/* The answers a trigger holds now: one value, or each pick of a multi-select
   (stored as a JSON list). '=' is true when ANY pick is in the list. */
function _condValues(trigger) {
  const v = _advFieldValue(trigger);
  if (trigger.closest('.multi-check-list')) {
    const a = _multiPicks(v);
    return a.length ? a.map(_normalizeCondPunct) : [''];
  }
  return [_normalizeCondPunct(v)];
}
/* True when the trigger field now differs from what the server holds
   (`_advBaseline`), i.e. someone changed it on this page. Before the
   baseline exists (page load) nothing counts as changed. */
function _condTriggerEdited(trigger, key) {
  if (!_advBaseline || !(key in _advBaseline)) return false;
  const local = _advFieldValue(trigger);
  return local !== _advBaseline[key];
}
function _evaluateAllConditionalsImpl() {
  // Track <select>s whose currently-selected option got hidden so we can
  // reset them in a second pass.
  const _affectedSelects = new Set();
  document.querySelectorAll('[data-show-when]').forEach(el => {
    let matches = false;
    let evaluated = false;
    let edited = false;   // a trigger was changed on THIS page (3.87.1)
    for (const group of parseShowWhenGroups(el.dataset.showWhen)) {
      let ok = true, live = false;
      for (const {key, op, values} of group) {
        if (!op) continue;
        const trigger = _condTrigger(key);
        if (!trigger) continue;
        live = true;
        if (_condTriggerEdited(trigger, key)) edited = true;
        const hit = _condValues(trigger).some(v => values.includes(v));
        if (op === 'not' ? hit : !hit) { ok = false; break; }
      }
      // A group with no live rule says nothing: it can't make the whole true.
      if (live) { evaluated = true; if (ok) { matches = true; break; } }
    }
    // No parseable clause with a live trigger → leave the element alone
    // (same lenient behavior the single-condition parser had).
    if (!evaluated) return;
    // Only a trigger changed here may reset / clear a saved value: a show
    // whose stored answer sits under a condition that is false (older data,
    // a condition edited later) keeps it exactly as saved (3.87.1).
    el._condEdited = edited;
    if (el.tagName === 'OPTION') {
      // Hide the option entirely (display:none works on <option> in modern
      // browsers; also flip the disabled attr for older Safari).
      el.hidden = !matches;
      el.disabled = !matches;
      el.style.display = matches ? '' : 'none';
      const sel = el.parentElement;
      if (sel && sel.tagName === 'SELECT' && !matches && edited && sel.value === el.value) {
        _affectedSelects.add(sel);
      }
    } else {
      el.style.display = matches ? '' : 'none';
    }
  });
  // Selects whose value just got hidden — reset to the first visible option
  // (or empty) and fire a change so any downstream conditionals re-run.
  _affectedSelects.forEach(sel => {
    const firstVisible = Array.from(sel.options).find(o => !o.hidden && !o.disabled);
    sel.value = firstVisible ? firstVisible.value : '';
    sel.dispatchEvent(new Event('change', {bubbles: true}));
  });

  // Multi-check fields opted into auto-select: once conditional filtering
  // narrows the visible options to 1 or 2 and the user hasn't touched the
  // field yet, pre-check the visible ones.
  _autoSelectVisibleMultiChecks();
}

function _autoSelectVisibleMultiChecks() {
  document.querySelectorAll('.multi-check-list[data-auto-select-visible="1"]').forEach(list => {
    // Legacy picks ("no longer an option", 3.87.0) are the show's saved data:
    // never auto-checked or auto-cleared.
    const items = Array.from(list.querySelectorAll('.multi-check-item:not(.multi-check-legacy)'));
    const visible = items.filter(it => it.style.display !== 'none');
    const hidden  = items.filter(it => it.style.display === 'none');

    // Uncheck hidden options — user can't reach them to fix it themselves —
    // but only when a trigger was changed on this page: a saved pick hidden
    // by a condition that was already false stays saved (3.87.1).
    let hiddenCleared = false;
    let keptHidden = false;
    hidden.forEach(it => {
      const cb = it.querySelector('input[type=checkbox]');
      if (!cb || !cb.checked) return;
      if (it._condEdited) { cb.checked = false; hiddenCleared = true; }
      else keptHidden = true;
    });

    // If nothing visible is checked anymore, allow auto-check to run again —
    // unless the show holds saved picks it can't show (legacy / kept hidden).
    const anyVisibleChecked = visible.some(it => {
      const cb = it.querySelector('input[type=checkbox]');
      return cb && cb.checked;
    });
    const savedElsewhere = keptHidden || !!list.querySelector('.multi-check-legacy input:checked');
    if (!anyVisibleChecked && !savedElsewhere) delete list.dataset.userTouched;

    if (hiddenCleared) list.dispatchEvent(new Event('change', {bubbles: true}));

    // Don't fight the user if they've made a selection (or the show has one).
    if (list.dataset.userTouched === '1' || savedElsewhere) return;

    if (visible.length === 0 || visible.length > 2) return;
    const boxes = visible.map(it => it.querySelector('input[type=checkbox]')).filter(Boolean);
    if (boxes.some(cb => cb.checked)) return;

    let changed = false;
    boxes.forEach(cb => {
      if (!cb.disabled && !cb.checked) { cb.checked = true; changed = true; }
    });
    if (changed) list.dispatchEvent(new Event('change', {bubbles: true}));
  });
}

/* ── Section Collapse ─────────────────────────────────────────── */
function toggleSection(header) {
  const section = header.closest('.form-section');
  section.classList.toggle('collapsed');
  const key = section.dataset.key;
  if (key && SHOW_ID != null) {   // the form preview must not change the user's shows
    localStorage.setItem('adv_sec_' + key,
      section.classList.contains('collapsed') ? 'closed' : 'open');
  }
}

/* ── Notes Toggle ─────────────────────────────────────────────── */
function toggleNotes(btn) {
  const body = btn.nextElementSibling;
  body.classList.toggle('hidden');
  btn.textContent = body.classList.contains('hidden') 
    ? btn.textContent.replace('▾','▸')
    : btn.textContent.replace('▸','▾');
}

/* ── Keyboard shortcut: Ctrl+S / Cmd+S ──────────────────────── */
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key === 's') {
    e.preventDefault();
    saveActive();
  }
});

/* ── Warn on unload if unsaved ───────────────────────────────── */
window.addEventListener('beforeunload', e => {
  const status = document.getElementById('save-status');
  if (status && status.classList.contains('saving')) {
    e.preventDefault();
    e.returnValue = '';
  }
});

/* ═══════════════════════════════════════════════════════════════
   SETTINGS PAGE — Form Field Editor
═══════════════════════════════════════════════════════════════ */

/* ── Drag-to-reorder (form fields, sections, schedule meta) ──── */
// ONE binder for every settings list. `src` is shared by the nodes of ONE
// call (dragover on a row moves the row being dragged), and separate per
// list, so a field drag never moves a section and vice versa.
//   handle:   selector of a grip inside each node; the node is draggable only
//             while the grip is pressed (nodes without one are skipped).
//   stopProp: stop dragstart / dragend bubbling (rows nested inside a draggable section).
function _bindDragReorder(nodes, {handle = null, stopProp = false, onDrop} = {}) {
  let src = null;
  nodes.forEach(node => {
    if (handle) {
      const grip = node.querySelector(handle);
      if (!grip) return;
      grip.addEventListener('mousedown', () => { node.draggable = true; });
      grip.addEventListener('mouseup',   () => { node.draggable = false; });
    }
    node.addEventListener('dragstart', e => {
      src = node;
      node.classList.add('dragging');
      e.dataTransfer.effectAllowed = 'move';
      if (stopProp) e.stopPropagation();
    });
    node.addEventListener('dragover', e => {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      if (!src || src === node) return;
      const rect = node.getBoundingClientRect();
      const mid  = rect.top + rect.height / 2;
      node.parentNode.insertBefore(src, e.clientY < mid ? node : node.nextSibling);
    });
    node.addEventListener('dragend', e => {
      if (stopProp) e.stopPropagation();
      if (handle) node.draggable = false;
      if (src) src.classList.remove('dragging');
      src = null;
      if (onDrop) onDrop();
    });
  });
}

// POST a new order; toast on success.
async function _postOrder(url, body) {
  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)
    });
    const d = await resp.json().catch(() => ({}));
    if (d.success) { showSaveToast('✓ Order saved'); return; }
    alert((d.error || 'The server refused this change (' + resp.status + ').') + '\nThe page will load again.');
  } catch (_) {
    alert('The app could not connect to the server. The page will load again.');
  }
  location.reload();
}

function initFieldDrag() {
  // One group per section: a drag can't move a field to another section.
  document.querySelectorAll('tbody[data-section-id]').forEach(sec =>
    _bindDragReorder(sec.querySelectorAll('.field-row[draggable]'), {stopProp: true, onDrop: _saveFieldOrder}));
}

async function _saveFieldOrder() {
  const ids = [...document.querySelectorAll('.field-row[draggable]')].map(r => Number(r.dataset.id));
  await _postOrder('/settings/form-fields/reorder', {field_ids: ids});
}

/* ── Section Drag-to-Reorder ─────────────────────────────────── */
function initSectionDrag() {
  _bindDragReorder(document.querySelectorAll('[data-section-id]'),
                   {handle: '.section-drag-handle', onDrop: _saveSectionOrder});
}

async function _saveSectionOrder() {
  const ids = [...document.querySelectorAll('[data-section-id]')].map(el => Number(el.dataset.sectionId));
  await _postOrder('/settings/form-sections/reorder', {section_ids: ids});
}

/* ── Schedule Meta Field Drag-to-Reorder ─────────────────────── */
function initSchedMetaDrag() {
  _bindDragReorder(document.querySelectorAll('.sched-meta-row[draggable]'),
                   {stopProp: true, onDrop: _saveSchedMetaOrder});
}

async function _saveSchedMetaOrder() {
  const ids = [...document.querySelectorAll('.sched-meta-row[draggable]')].map(r => Number(r.dataset.id));
  await _postOrder('/settings/schedule-meta-fields/reorder', {field_ids: ids});
}

/* ── Schedule Meta Field Add/Edit Modal ──────────────────────── */
let _editSchedFieldId = null;
let _schedAdvFieldsLoaded = false;

async function openSchedFieldModal(id) {
  _editSchedFieldId = id || null;
  const modal = document.getElementById('sched-field-modal');
  if (!modal) return;

  // Reset form
  const form = modal.querySelector('#sched-field-modal-form');
  if (form) {
    form.querySelectorAll('input,select,textarea').forEach(el => {
      if (el.type === 'checkbox') el.checked = el.defaultChecked;
      else el.value = el.defaultValue;
    });
  }

  // Populate advance field dropdown once
  const advSel = document.getElementById('sched-field-advance-ref');
  if (advSel && !_schedAdvFieldsLoaded) {
    try {
      const sections = await fetch('/api/form-fields').then(r => r.json());
      for (const sec of sections) {
        const grp = document.createElement('optgroup');
        grp.label = sec.label;
        for (const f of sec.fields) {
          const opt = document.createElement('option');
          opt.value = f.field_key;
          opt.textContent = `${f.label} (${f.field_key})`;
          grp.appendChild(opt);
        }
        advSel.appendChild(grp);
      }
      _schedAdvFieldsLoaded = true;
    } catch(_) {}
  }

  // Lock field_key input when editing
  const fkEl = modal.querySelector('[name="field_key"]');
  if (fkEl) {
    fkEl.readOnly = !!id;
    fkEl.style.opacity = id ? '0.5' : '';
  }

  if (id) {
    try {
      const fields = await fetch('/api/schedule-meta-fields').then(r => r.json());
      const field = fields.find(f => f.id === id);
      if (field) {
        modal.querySelector('[name="label"]').value           = field.label || '';
        modal.querySelector('[name="field_key"]').value       = field.field_key || '';
        modal.querySelector('[name="field_type"]').value      = field.field_type || 'text';
        modal.querySelector('[name="width_hint"]').value      = field.width_hint || 'half';
        if (advSel) {
          const want = field.advance_field_key || '';
          advSel.value = want;
          // Linked to an advance field that has since been retired: keep the
          // link visible instead of silently clearing it on Save (3.87.0).
          if (want && advSel.value !== want) {
            const o = document.createElement('option');
            o.value = want;
            o.textContent = `${want} (retired advance field)`;
            advSel.appendChild(o);
            advSel.value = want;
          }
        }
        const sicEl = modal.querySelector('[name="show_in_contacts"]');
        if (sicEl) sicEl.checked = !!field.show_in_contacts;
      }
    } catch(_) {}
  }

  modal.style.display = '';
}

function closeSchedFieldModal() {
  const modal = document.getElementById('sched-field-modal');
  if (modal) modal.style.display = 'none';
  _editSchedFieldId = null;
}

async function saveSchedField() {
  const modal = document.getElementById('sched-field-modal');
  if (!modal) return;
  const data = {
    label:             modal.querySelector('[name="label"]').value.trim(),
    field_type:        modal.querySelector('[name="field_type"]').value,
    width_hint:        modal.querySelector('[name="width_hint"]').value,
    advance_field_key: modal.querySelector('[name="advance_field_key"]').value.trim(),
    show_in_contacts:  !!modal.querySelector('[name="show_in_contacts"]')?.checked,
  };
  if (!data.label) { alert('A label is necessary.'); return; }
  if (!_editSchedFieldId) {
    const fk = modal.querySelector('[name="field_key"]').value.trim();
    if (!fk) { alert('A new field must have a field key.'); return; }
    data.field_key = fk;
  }
  const url = _editSchedFieldId
    ? `/settings/schedule-meta-fields/${_editSchedFieldId}/edit`
    : `/settings/schedule-meta-fields/add`;
  await _settingsPost(url, 'Not saved.', data, () => { closeSchedFieldModal(); location.reload(); });
}

async function deleteSchedField(fid) {
  if (!confirm('Remove this schedule field?\n\nNew shows will not have it. Shows that have a value continue to show it (page and PDF). Thus, no data goes away. You can restore it from "Retired schedule fields".')) return;
  await _retirePost(`/settings/schedule-meta-fields/${fid}/delete`, 'Not removed.');
}

/* ── Retire / restore / delete permanently (3.87.0) ───────────────
   Removing a form field, section or schedule field RETIRES it (kept for the
   shows that hold a value). Restore puts it back; Delete permanently is only
   allowed for a retired item no show has data for. */
// The settings editors' one POST: JSON `body` when given; on success
// `onSuccess(d)` (default: reload the page), else alert the server's error.
async function _settingsPost(url, failMsg, body, onSuccess) {
  const opts = {method: 'POST'};
  if (body !== undefined) {
    opts.headers = {'Content-Type': 'application/json'};
    opts.body = JSON.stringify(body);
  }
  try {
    const resp = await fetch(url, opts);
    let d = {};
    try { d = await resp.json(); } catch (_) {}
    if (d.success) { if (onSuccess) onSuccess(d); else location.reload(); }
    else alert(d.error || failMsg);
  } catch (_) { alert('Network error.'); }
}
async function _retirePost(url, failMsg, body, onSuccess) {
  if (window.READONLY_VIEW) return;
  return _settingsPost(url, failMsg, body, onSuccess);
}
function restoreField(fid) { return _retirePost(`/settings/form-fields/${fid}/restore`, 'Not restored.'); }
function restoreSection(sid) { return _retirePost(`/settings/form-sections/${sid}/restore`, 'Not restored.'); }
function restoreSchedField(fid) { return _retirePost(`/settings/schedule-meta-fields/${fid}/restore`, 'Not restored.'); }
function purgeField(fid) {
  if (!confirm('Delete this retired field permanently?\n\nNo show has a value for it. You cannot undo this. A new field can then use its field key.')) return;
  return _retirePost(`/settings/form-fields/${fid}/purge`, 'Not deleted.');
}
function purgeSection(sid) {
  if (!confirm('Delete this retired, empty section permanently? You cannot undo this.')) return;
  return _retirePost(`/settings/form-sections/${sid}/purge`, 'Not deleted.');
}
async function recoverField(key, kind) {
  if (window.READONLY_VIEW || !key) return;
  const url = kind === 'schedule' ? '/settings/schedule-meta-fields/recover' : '/settings/form-fields/recover';
  return _retirePost(url, 'Not recovered.', {field_key: key});
}
function purgeSchedField(fid) {
  if (!confirm('Delete this retired schedule field permanently?\n\nNo show has a value for it. You cannot undo this.')) return;
  return _retirePost(`/settings/schedule-meta-fields/${fid}/purge`, 'Not deleted.');
}

/* ── Field Add/Edit Modal ─────────────────────────────────────── */
let _editFieldId = null;

function openFieldModal(fid, sectionId) {
  _editFieldId = fid || null;
  const modal = document.getElementById('field-modal');
  if (!modal) return;
  const form = modal.querySelector('#field-modal-form');
  if (form) {
    if (typeof form.reset === 'function') form.reset();
    else form.querySelectorAll('input,select,textarea').forEach(el => { el.value = el.defaultValue || ''; });
  }
  // form.reset() handles named checkboxes, but the alert checkboxes are
  // identified by data-* attributes and won't be touched — clear them
  // manually so a fresh "Add Field" modal doesn't inherit prior selections.
  modal.querySelectorAll('input[data-alert-dept], input[data-alert-contact]')
    .forEach(el => { el.checked = false; });
  // Clear any stale pendingValue on the PDF template picker so a fresh
  // Add Field modal doesn't pick up the previously-edited field's binding.
  const pdfSel = modal.querySelector('[name="pdf_template_id"]');
  if (pdfSel) delete pdfSel.dataset.pendingValue;

  if (fid) {
    // Load existing field data
    fetch(`/api/form-fields`).then(r => r.json()).then(sections => {
      for (const sec of sections) {
        const field = sec.fields.find(f => f.id === fid);
        if (field) { _populateFieldModal(field); break; }
      }
    });
  } else {
    if (sectionId) {
      const sel = modal.querySelector('[name="section_id"]');
      if (sel) sel.value = sectionId;
    }
  }
  // A field's key can't change once saved (the server ignores it; shows'
  // values are stored under it) — lock it while editing (3.87.0).
  const keyEl = modal.querySelector('[name="field_key"]');
  if (keyEl) { keyEl.readOnly = !!fid; keyEl.style.opacity = fid ? '0.5' : ''; }
  modal.style.display = '';
  _toggleFieldTypeOptions(modal.querySelector('[name="field_type"]')?.value);
  // What the conditions do + the condition builder (form_conditions.js).
  if (window.FormCond) window.FormCond.openInModal(modal);
}

function _populateFieldModal(field) {
  const modal = document.getElementById('field-modal');
  if (!modal) return;
  for (const [k, v] of Object.entries(field)) {
    const el = modal.querySelector(`[name="${k}"]`);
    if (!el) continue;
    if (el.type === 'checkbox') el.checked = !!v;
    else el.value = v ?? '';
  }
  // The PDF template picker is populated async from /api/pdf-templates,
  // so setting <select>.value = "3" above silently drops if option 3
  // hasn't been fetched yet. Stash the desired ID on a data attribute;
  // _populatePdfTemplatePicker re-applies it after options arrive. Saving
  // the field before the user touches the picker therefore preserves the
  // binding instead of clearing it to NULL.
  const pdfSel = modal.querySelector('[name="pdf_template_id"]');
  if (pdfSel && field.pdf_template_id != null && field.pdf_template_id !== '') {
    pdfSel.dataset.pendingValue = String(field.pdf_template_id);
  }
  if (window.FormCond) window.FormCond.setOptions(field.options);
  // Restore alert config from arrays delivered by /api/form-fields.
  const alertDepts = field.alert_departments || [];
  const alertContacts = (field.alert_contact_ids || []).map(String);
  modal.querySelectorAll('input[data-alert-dept]').forEach(el => {
    el.checked = alertDepts.includes(el.value);
  });
  modal.querySelectorAll('input[data-alert-contact]').forEach(el => {
    el.checked = alertContacts.includes(String(el.value));
  });
  const notesEl = modal.querySelector('[name="notes_content"]');
  if (notesEl) notesEl.value = field.notes_content || '';
  _toggleFieldTypeOptions(field.field_type);
  if (window.FormCond) window.FormCond.refreshModal(true);
}

function _toggleFieldTypeOptions(type) {
  const modal = document.getElementById('field-modal');
  if (!modal) return;
  const optGroup = modal.querySelector('.options-group');
  const deptGroup = modal.querySelector('.contact-dept-group');
  const ynGroup = modal.querySelector('.yes-no-display-group');
  const uploadGroup = modal.querySelector('.upload-button-only-group');
  const notesGroup = modal.querySelector('.notes-content-group');
  const alertGroup = modal.querySelector('.field-alert-group');
  const pdfGroup   = modal.querySelector('.pdf-template-group');
  if (optGroup) optGroup.style.display = (type === 'select') ? '' : 'none';
  if (deptGroup) deptGroup.style.display = (type === 'contact_dropdown') ? '' : 'none';
  if (ynGroup) ynGroup.style.display = (type === 'yes_no') ? '' : 'none';
  if (uploadGroup) uploadGroup.style.display = (type === 'file_upload') ? '' : 'none';
  if (notesGroup) notesGroup.style.display = (type === 'notes') ? '' : 'none';
  if (pdfGroup) pdfGroup.style.display = (type === 'pdf_form') ? '' : 'none';
  // Alerts apply to single-value fields; 'notes' has no value, and 'pdf_form'
  // is a multi-field document that would otherwise fire alerts on every key.
  if (alertGroup) alertGroup.style.display = (type === 'notes' || type === 'pdf_form' || type === 'piano_tuning' || type === 'fire_watch') ? 'none' : '';
  if (type === 'pdf_form') _populatePdfTemplatePicker();
}

async function _populatePdfTemplatePicker() {
  const sel = document.getElementById('field-modal-pdf-template');
  if (!sel) return;
  // Capture both the current rendered value AND any pendingValue that
  // _populateFieldModal left for us. pendingValue covers the case where
  // we're opening an existing field whose pdf_template_id couldn't be
  // applied yet because the <option> didn't exist.
  const pending = sel.dataset.pendingValue || '';
  const current = sel.value;
  if (!sel.dataset.loaded) {
    try {
      const r = await fetch('/api/pdf-templates', {credentials: 'same-origin'});
      const list = await r.json();
      const opts = ['<option value="">— Select a template —</option>'];
      for (const t of (list || [])) {
        opts.push(`<option value="${_esc(t.id)}">${_esc(t.name || '')}</option>`);
      }
      sel.innerHTML = opts.join('');
      sel.dataset.loaded = '1';
    } catch (e) { /* leave empty */ }
  }
  // pendingValue wins if set — it reflects the field's actual saved
  // binding. Otherwise keep whatever the user/select had.
  const target = pending || current;
  if (target) sel.value = target;
  // Consume the pendingValue so a later re-toggle doesn't clobber a
  // deliberate user change.
  if (pending) delete sel.dataset.pendingValue;
}

function closeFieldModal() {
  const modal = document.getElementById('field-modal');
  if (modal) modal.style.display = 'none';
  _editFieldId = null;
}

async function saveField() {
  const modal = document.getElementById('field-modal');
  if (!modal) return;
  // Without the script there are no options to send: a save would clear them.
  if (!window.FormCond) { alert('The page did not load fully. Load the page again.'); return; }
  const open = window.FormCond.unfinished();
  if (open) { alert(open); return; }
  const data = {};
  modal.querySelectorAll('[name]').forEach(el => {
    if (el.name === 'options_text' || el.type === 'radio') return;   // radios: the condition builder's own
    if (el.type === 'checkbox') data[el.name] = el.checked;
    else data[el.name] = el.value;
  });
  // 'Label' or {value, show_when} per option (form_conditions.js holds them).
  data.options = window.FormCond.getOptions();
  // Collect alert config — empty arrays mean "no alerts on this field".
  data.alert_departments = Array.from(
    modal.querySelectorAll('input[data-alert-dept]:checked')
  ).map(el => el.value);
  data.alert_contact_ids = Array.from(
    modal.querySelectorAll('input[data-alert-contact]:checked')
  ).map(el => Number(el.value));
  if (data.section_id) data.section_id = Number(data.section_id);

  const url = _editFieldId
    ? `/settings/form-fields/${_editFieldId}/edit`
    : `/settings/form-fields/add`;
  await _settingsPost(url, 'Not saved.', data, () => { closeFieldModal(); location.reload(); });
}

async function deleteField(fid) {
  if (!confirm('Remove this field from the form?\n\nNew shows will not have it. Shows that have a value continue to show it (page and PDF). Thus, no data goes away. You can restore it from "Retired fields".')) return;
  await _retirePost(`/settings/form-fields/${fid}/delete`, 'Not removed.');
}

/* ── Section Add/Edit Modal ──────────────────────────────────── */
let _editSectionId = null;

function openSectionModal(sid) {
  _editSectionId = sid || null;
  const modal = document.getElementById('section-modal');
  if (!modal) return;
  if (sid) {
    const btn = document.querySelector(`.form-section[data-section-id="${sid}"] .form-section-header button[data-id="${sid}"]`);
    if (btn) {
      modal.querySelector('[name="label"]').value = btn.dataset.label || '';
      modal.querySelector('[name="icon"]').value  = btn.dataset.icon  || '◈';
      const collEl = modal.querySelector('[name="collapsible"]');
      if (collEl) collEl.checked = (btn.dataset.collapsible === '1');
      const defOpen = btn.dataset.defaultOpen !== '0';
      modal.querySelectorAll('[name="default_open"]').forEach(r => {
        r.checked = (r.value === (defOpen ? '1' : '0'));
      });
      const catEl = modal.querySelector('[name="asset_category_id"]');
      if (catEl) catEl.value = btn.dataset.assetCategoryId || '';
    }
  } else {
    const secForm = modal.querySelector('#section-modal-form');
    if (secForm) {
      if (typeof secForm.reset === 'function') secForm.reset();
      else secForm.querySelectorAll('input,select,textarea').forEach(el => {
        if (el.type === 'checkbox') el.checked = el.defaultChecked;
        else el.value = el.defaultValue;
      });
    }
    const catEl = modal.querySelector('[name="asset_category_id"]');
    if (catEl) catEl.value = '';
  }
  modal.style.display = '';
}

function closeSectionModal() {
  const modal = document.getElementById('section-modal');
  if (modal) modal.style.display = 'none';
  _editSectionId = null;
}

async function saveSection() {
  const modal = document.getElementById('section-modal');
  if (!modal) return;
  const data = {};
  modal.querySelectorAll('[name]').forEach(el => {
    if (el.type === 'checkbox') data[el.name] = el.checked;
    else if (el.type === 'radio') { if (el.checked) data[el.name] = el.value; }
    else data[el.name] = el.value;
  });
  const url = _editSectionId
    ? `/settings/form-sections/${_editSectionId}/edit`
    : `/settings/form-sections/add`;
  await _settingsPost(url, 'Not saved.', data, () => { closeSectionModal(); location.reload(); });
}

async function deleteSection(sid) {
  if (!confirm('Remove this section and its fields from the form?\n\nNew shows will not have it. Shows that have values in it continue to show them (page and PDF). Thus, no data goes away. You can restore it from "Retired fields".')) return;
  await _retirePost(`/settings/form-sections/${sid}/delete`, 'Not removed.');
}

/* ── Schedule Template Editor (Settings) ─────────────────────── */
let _editSchedTmplId = null;

function openSchedTemplateModal(tid) {
  // A read-only account (base.html's READONLY_VIEW) only views an existing
  // template: text readonly (still selectable), no example placeholders, no ×.
  const ro = window.READONLY_VIEW === true;
  if (ro && !tid) return;
  _editSchedTmplId = tid;
  const modal = document.getElementById('sched-template-modal');
  if (!modal) return;
  const nameInp = document.getElementById('sched-tmpl-name');
  nameInp.value = '';
  const tbody = document.getElementById('sched-tmpl-rows');
  tbody.innerHTML = ro ? '' : `<tr class="schedule-row">
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="8:00am"></td>
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="10:00am"></td>
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="Load In"></td>
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="Notes"></td>
    <td class="row-act-col">${_schedHlBtn()}<button type="button" class="row-del-btn" onclick="this.closest('tr').remove()">×</button></td>
  </tr>`;
  if (ro) { nameInp.readOnly = true; nameInp.placeholder = ''; }
  if (tid) {
    fetch(`/api/schedule-templates/${tid}`).then(r => r.json()).then(d => {
      nameInp.value = d.name || '';
      tbody.innerHTML = '';
      (d.rows || []).forEach(r => _appendTmplRow(tbody, r));
      if (ro) {
        tbody.querySelectorAll('input').forEach(i => { i.readOnly = true; i.placeholder = ''; });
        tbody.querySelectorAll('.row-del-btn, .row-hl-btn').forEach(b => b.remove());
      } else if (!d.rows || d.rows.length === 0) _appendTmplRow(tbody, {});
    });
  }
  modal.style.display = '';
}

function _appendTmplRow(tbody, r) {
  const tr = document.createElement('tr');
  tr.className = 'schedule-row';
  _schedSetHl(tr, r.highlight);
  tr.innerHTML = `
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="8:00am" value="${_esc(r.start_time || '')}"></td>
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="10:00am" value="${_esc(r.end_time || '')}"></td>
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="Description" value="${_esc(r.description || '')}"></td>
    <td><input type="text" class="sched-cell tmpl-cell" placeholder="Notes" value="${_esc(r.notes || '')}"></td>
    <td class="row-act-col">${_schedHlBtn()}<button type="button" class="row-del-btn" onclick="this.closest('tr').remove()">×</button></td>
  `;
  tbody.appendChild(tr);
}

function addSchedTmplRow() {
  _appendTmplRow(document.getElementById('sched-tmpl-rows'), {});
}

function closeSchedTemplateModal() {
  const modal = document.getElementById('sched-template-modal');
  if (modal) modal.style.display = 'none';
  _editSchedTmplId = null;
}

async function saveSchedTemplate() {
  if (window.READONLY_VIEW) return;
  const name = document.getElementById('sched-tmpl-name').value.trim();
  if (!name) { alert('A template name is necessary.'); return; }
  const rows = [];
  document.querySelectorAll('#sched-tmpl-rows .schedule-row').forEach(tr => {
    rows.push(_schedCells(tr, '.tmpl-cell'));
  });
  const url = _editSchedTmplId
    ? `/settings/schedule-templates/${_editSchedTmplId}/edit`
    : '/settings/schedule-templates/add';
  await _settingsPost(url, 'Not saved.', {name, rows}, () => { closeSchedTemplateModal(); location.reload(); });
}

async function deleteSchedTemplate(tid) {
  if (window.READONLY_VIEW) return;
  if (!confirm('Delete this template?')) return;
  await _retirePost(`/settings/schedule-templates/${tid}/delete`, 'Not deleted.');
}

/* ── Labor Day Preset editor (Settings → Job Positions) ──────────
   The labor counterpart of the schedule-template editor above: a named set
   of standing position calls (position × qty × times) applied to a show's
   labor day from the day-block header. */
let _editLaborPresetId = null;
let _lpPositions = null;   // /api/job-positions cache for the modal's selects

async function _lpLoadPositions() {
  if (_lpPositions) return _lpPositions;
  try { _lpPositions = await (await fetch('/api/job-positions')).json(); }
  catch (_) { _lpPositions = []; }
  return _lpPositions;
}

function _lpPositionOptions(selectedId) {
  // Group by category, exclude training-only positions (they never bill and
  // can't be requested on the labor tab either).
  const groups = {};
  (_lpPositions || []).filter(p => !p.is_training).forEach(p => {
    const g = p.category_name || 'Uncategorized';
    (groups[g] = groups[g] || []).push(p);
  });
  let html = '<option value="">— Position —</option>';
  for (const [g, ps] of Object.entries(groups)) {
    html += `<optgroup label="${_esc(g)}">` + ps.map(p =>
      `<option value="${p.id}"${String(p.id) === String(selectedId || '') ? ' selected' : ''}>${_esc(p.name)}${p.venue ? ' (' + _esc(p.venue) + ')' : ''}</option>`
    ).join('') + '</optgroup>';
  }
  return html;
}

async function loadLaborPresets() {
  const el = document.getElementById('labor-preset-list');
  if (!el) return;
  // A read-only account (base.html's READONLY_VIEW) gets View, no Delete.
  const ro = window.READONLY_VIEW === true;
  try {
    const presets = await (await fetch('/api/labor-presets')).json();
    if (!presets.length) {
      el.innerHTML = '<p class="text-dim" style="font-size:12px">No presets at this time.' +
        (ro ? '' : ' Click + New Preset to add one.') + '</p>';
      return;
    }
    el.innerHTML = presets.map(p => `
      <div class="section-row" style="display:flex;align-items:center;gap:10px;padding:8px 10px;background:var(--bg-hover);border-radius:4px;margin-bottom:6px">
        <span style="font-size:12px;font-weight:600">${_esc(p.name)}</span>
        <span class="text-dim" style="font-size:11px">${p.row_count} position${p.row_count === 1 ? '' : 's'}</span>
        <div class="action-btns ml-auto">
          ${ro ? `<button class="btn btn-xs btn-ghost" onclick="openLaborPresetModal(${p.id})">View</button>` : `
          <button class="btn btn-xs btn-ghost" onclick="openLaborPresetModal(${p.id})">Edit</button>
          <button class="btn btn-xs btn-danger-ghost" onclick="deleteLaborPreset(${p.id})">Delete</button>`}
        </div>
      </div>`).join('');
  } catch (_) {
    el.innerHTML = '<p class="text-dim" style="font-size:12px">Cannot load the presets.</p>';
  }
}

async function openLaborPresetModal(pid) {
  const ro = window.READONLY_VIEW === true;   // view an existing preset only
  if (ro && !pid) return;
  _editLaborPresetId = pid;
  const modal = document.getElementById('labor-preset-modal');
  if (!modal) return;
  await _lpLoadPositions();
  document.getElementById('labor-preset-name').value = '';
  const tbody = document.getElementById('labor-preset-rows');
  tbody.innerHTML = '';
  if (pid) {
    try {
      const d = await (await fetch(`/api/labor-presets/${pid}`)).json();
      document.getElementById('labor-preset-name').value = d.name || '';
      (d.rows || []).forEach(r => _appendLaborPresetRow(tbody, r));
    } catch (_) {}
  }
  if (!tbody.children.length && !ro) _appendLaborPresetRow(tbody, {});
  if (ro) {
    // Read-only: text stays selectable, pickers are locked, rows can't go.
    modal.querySelectorAll('#labor-preset-name, #labor-preset-rows input').forEach(i => {
      i.readOnly = true;
      i.placeholder = '';   // an example time would read like a saved one
    });
    modal.querySelectorAll('#labor-preset-rows select').forEach(s => { s.disabled = true; });
    modal.querySelectorAll('#labor-preset-rows .row-del-btn').forEach(b => b.remove());
  }
  modal.style.display = '';
}

function _appendLaborPresetRow(tbody, r) {
  const tr = document.createElement('tr');
  tr.className = 'schedule-row labor-preset-row';
  const time = (v, ph) =>
    `<td><input type="text" class="sched-cell lp-cell" placeholder="${ph}" maxlength="5" pattern="[0-2][0-9]:[0-5][0-9]" value="${_esc(v || '')}"></td>`;
  tr.innerHTML = `
    <td><select class="sched-cell lp-pos">${_lpPositionOptions(r.position_id)}</select></td>
    <td><input type="number" class="sched-cell lp-qty" min="1" max="50" value="${parseInt(r.quantity, 10) || 1}"></td>
    ${time(r.in_time, '17:00')}
    ${time(r.break_start, '')}${time(r.break_end, '')}
    ${time(r.break2_start, '')}${time(r.break2_end, '')}
    ${time(r.out_time, '23:00')}
    <td><input type="text" class="sched-cell lp-notes" placeholder="Notes" value="${_esc(r.notes || '')}"></td>
    <td><button type="button" class="row-del-btn" onclick="this.closest('tr').remove()">×</button></td>
  `;
  tbody.appendChild(tr);
}

function addLaborPresetRow() {
  _appendLaborPresetRow(document.getElementById('labor-preset-rows'), {});
}

function closeLaborPresetModal() {
  const modal = document.getElementById('labor-preset-modal');
  if (modal) modal.style.display = 'none';
  _editLaborPresetId = null;
}

async function saveLaborPreset() {
  if (window.READONLY_VIEW) return;
  const name = document.getElementById('labor-preset-name').value.trim();
  if (!name) { alert('A preset name is necessary.'); return; }
  const rows = [];
  let bad = null;   // the first time cell that isn't a time
  document.querySelectorAll('#labor-preset-rows .labor-preset-row').forEach(tr => {
    const posId = tr.querySelector('.lp-pos')?.value || '';
    if (!posId) return;   // a row without a position is meaningless — skip it
    // Times as HH:MM, like the Labor tab ("7pm" → 19:00); the server
    // refuses anything else.
    const t = Array.from(tr.querySelectorAll('.lp-cell')).map(cell => {
      const v = laborTimeHHMM(cell.value);
      if (v === null) { if (!bad) bad = cell; return ''; }
      cell.value = v;
      return v;
    });
    rows.push({
      position_id:  posId,
      quantity:     tr.querySelector('.lp-qty')?.value || 1,
      // Cells are in shift order: in, lunch 1 start/end, lunch 2 start/end, out.
      in_time:      t[0] || '',
      break_start:  t[1] || '',
      break_end:    t[2] || '',
      break2_start: t[3] || '',
      break2_end:   t[4] || '',
      out_time:     t[5] || '',
      notes:        tr.querySelector('.lp-notes')?.value || '',
    });
  });
  if (bad) {
    bad.focus();
    alert(`"${bad.value.trim()}" is not a time. Use HH:MM (24-hour), or clear it.`);
    return;
  }
  if (!rows.length) { alert('Add one or more positions.'); return; }
  const url = _editLaborPresetId
    ? `/settings/labor-presets/${_editLaborPresetId}/edit`
    : '/settings/labor-presets/add';
  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name, rows})
    });
    const d = await resp.json();
    if (d.success) { closeLaborPresetModal(); loadLaborPresets(); }
    else alert(d.error || 'Not saved.');
  } catch (e) { alert('Network error.'); }
}

async function deleteLaborPreset(pid) {
  if (window.READONLY_VIEW) return;
  if (!confirm('Delete this preset? The shows that used it keep their labor lines.')) return;
  await _retirePost(`/settings/labor-presets/${pid}/delete`, 'Not deleted.', undefined, () => loadLaborPresets());
}

/* ── Server Settings (port change + live restart) ────────────── */
async function saveServerSettings(form) {
  const newPort = parseInt(form.querySelector('[name="app_port"]').value, 10);
  const msg = form.querySelector('.server-save-msg');

  const resp = await fetch('/settings/server', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ app_port: newPort })
  });
  const d = await resp.json();

  if (!d.success) {
    if (msg) {
      msg.textContent = 'Error: ' + (d.error || 'Unknown');
      msg.className = 'field-msg field-msg-error';
    }
    return;
  }

  if (d.restarting) {
    // Service is restarting on new port — poll until it responds, then redirect
    if (msg) {
      msg.textContent = '⟳ Restarting on port ' + d.new_port + '...';
      msg.className = 'field-msg field-msg-warning';
    }
    const newOrigin = location.protocol + '//' + location.hostname + ':' + d.new_port;
    let attempts = 0;
    const poll = setInterval(async () => {
      attempts++;
      if (attempts > 40) {  // 40 s timeout
        clearInterval(poll);
        if (msg) {
          msg.textContent = '⚠ Timeout. Go manually to port ' + d.new_port;
          msg.className = 'field-msg field-msg-error';
        }
        return;
      }
      try {
        // no-cors fetch just to see if the server is up
        await fetch(newOrigin + '/login', {
          mode: 'no-cors',
          signal: AbortSignal.timeout(2000)
        });
        clearInterval(poll);
        if (msg) msg.textContent = '✓ Restarted! Redirecting...';
        setTimeout(() => { location.href = newOrigin + location.pathname; }, 800);
      } catch (_) { /* still restarting */ }
    }, 1000);
  } else {
    // Not a systemd service — just show confirmation
    if (msg) {
      msg.textContent = '✓ ' + (d.message || 'Saved. Restart the service to apply the change.');
      msg.className = 'field-msg field-msg-success';
      setTimeout(() => { msg.textContent = ''; msg.className = 'field-msg'; }, 6000);
    }
    showSaveToast('✓ Server settings saved');
  }
}

/* ── Syslog Settings ─────────────────────────────────────────── */
async function saveSyslogSettings(form) {
  const fd = new FormData(form);
  const data = Object.fromEntries(fd.entries());
  data.syslog_enabled = form.querySelector('[name="syslog_enabled"]')?.checked ? '1' : '0';
  data.syslog_audit = form.querySelector('[name="syslog_audit"]')?.checked ? '1' : '0';
  const resp = await fetch('/settings/syslog', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data)
  });
  const d = await resp.json();
  const msg = form.querySelector('.syslog-save-msg');
  if (msg) {
    msg.textContent = d.success ? '✓ Saved' : ('Error: ' + (d.error||'Unknown'));
    msg.className = 'syslog-save-msg field-msg ' + (d.success ? 'field-msg-success' : 'field-msg-error');
    setTimeout(() => { msg.textContent=''; msg.className='syslog-save-msg field-msg'; }, 3000);
  }
  if (d.success) showSaveToast('✓ Syslog settings saved');
}

/* ── Backup Controls ─────────────────────────────────────────── */
async function runManualBackup(btn) {
  btn.disabled = true;
  btn.textContent = 'Running...';
  const resp = await fetch('/settings/backups/run', {method:'POST'});
  const d = await resp.json();
  btn.disabled = false;
  btn.textContent = 'Run Backup Now';
  if (d.success) {
    loadBackupStatus();
    showSaveToast('✓ Backup created');
  } else {
    showSaveToast('✗ The backup was not successful: ' + (d.error||'Unknown error'), 'error');
  }
}

async function loadBackupStatus() {
  const resp = await fetch('/settings/backups');
  const data = await resp.json();
  for (const kind of ['hourly', 'daily']) {
    const container = document.getElementById(`backup-list-${kind}`);
    if (!container) continue;
    if (!data[kind] || !data[kind].length) {
      container.innerHTML = '<p class="text-dim" style="padding:10px">No backups at this time.</p>';
      continue;
    }
    container.innerHTML = data[kind].map(f => `
      <div class="settings-info-row">
        <span class="backup-filename">${_esc(f.filename)}</span>
        <span class="backup-size">${_esc(String(f.size_kb))} KB</span>
        <span class="backup-mtime">${_esc(f.mtime)}</span>
        <a href="/settings/backups/download/${_esc(kind)}/${_esc(f.filename)}"
           class="btn btn-xs btn-ghost" download style="margin-left:auto">↓ Download</a>
      </div>
    `).join('');
  }
}

/* ═══════════════════════════════════════════════════════════════
   DARK / LIGHT MODE TOGGLE
═══════════════════════════════════════════════════════════════ */
const _SUN_SVG  = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>`;
const _MOON_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 12.79A9 9 0 1111.21 3a7 7 0 009.79 9.79z"/></svg>`;

/* ── Collapsible sidebar (icon rail) ─────────────────────────────────
   Manual toggle persists the preference; a matchMedia listener also forces
   the rail on narrow viewports without touching the saved preference, so
   resizing back to a wide window restores whatever the user last chose. */
function toggleSidebar() {
  const collapsed = document.documentElement.classList.toggle('sidebar-collapsed');
  try { localStorage.setItem('sidebar_collapsed', collapsed ? '1' : '0'); } catch (e) {}
}
(function _initSidebarRail() {
  // Mobile view replaces the sidebar with a slide-in drawer (mobile.css) —
  // never apply the icon-rail there, it would hide the drawer's labels.
  if (document.documentElement.classList.contains('mobile-view')) return;
  if (!window.matchMedia) return;
  const mq = window.matchMedia('(max-width: 900px)');
  const apply = (e) => document.documentElement.classList.toggle('force-rail', e.matches);
  apply(mq);
  // addEventListener('change', …) is the modern API; addListener is the
  // pre-Safari-14 fallback. Either way we register exactly one listener.
  if (mq.addEventListener) mq.addEventListener('change', apply);
  else if (mq.addListener) mq.addListener(apply);
})();

const _AUTO_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 000 18z" fill="currentColor"/></svg>`;
const _THEME_TITLES = {dark: 'Theme: Dark — click for Light', light: 'Theme: Light — click for Auto (follow this device)',
                       auto: 'Theme: Auto (follows this device) — click for Dark'};
// Theme preference cycles Dark → Light → Auto (3.15.0). "auto" follows the
// OS (prefers-color-scheme, applied by the head script in base.html); the
// choice is saved to the account so it follows the user.
function _themeIcon(pref) {
  const btn = document.getElementById('theme-toggle-btn');
  if (!btn) return;
  btn.innerHTML = pref === 'auto' ? _AUTO_SVG : (pref === 'dark' ? _SUN_SVG : _MOON_SVG);
  btn.title = _THEME_TITLES[pref] || _THEME_TITLES.dark;
  btn.setAttribute('aria-label', btn.title);
}
function toggleTheme() {
  const html = document.documentElement;
  const pref = html.dataset.themePref || html.getAttribute('data-theme') || 'dark';
  const next = pref === 'dark' ? 'light' : pref === 'light' ? 'auto' : 'dark';
  html.dataset.themePref = next;
  html.setAttribute('data-theme', next === 'auto'
    ? (window.matchMedia && matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')
    : next);
  _themeIcon(next);
  fetch('/account/theme', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({theme: next}),
  }).catch(() => {});
}
document.addEventListener('DOMContentLoaded', () => _themeIcon(document.documentElement.dataset.themePref || 'dark'));

/* ═══════════════════════════════════════════════════════════════
   NOTIFICATION BELL
═══════════════════════════════════════════════════════════════ */

const _NOTIF_POLL_MS = 60000; // 60 s — bell badge refresh cadence
let _notifPollTimer = null;

function _formatNotifTime(iso) {
  if (!iso) return '';
  const d = parseServerTime(iso);
  if (!d) return '';
  const now = new Date();
  const diff = Math.floor((now - d) / 1000);
  if (diff < 60)   return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  if (diff < 7*86400) return `${Math.floor(diff / 86400)} d ago`;
  return d.toLocaleDateString();
}

async function refreshNotifBadge() {
  try {
    const r = await fetch('/api/notifications/unread-count', {credentials: 'same-origin'});
    if (!r.ok) return;
    const j = await r.json();
    const badge = document.getElementById('notif-bell-badge');
    if (!badge) return;
    const n = Math.max(0, parseInt(j.unread || 0, 10));
    if (n > 0) {
      badge.textContent = n > 99 ? '99+' : String(n);
      badge.hidden = false;
    } else {
      badge.hidden = true;
    }
  } catch (e) { /* ignore — offline / not authenticated */ }
}

const _NOTIF_KIND_LABELS = {
  asset_approval: 'Asset approval', piano_tuning: 'Piano tuning', fire_watch: 'Fire watch',
  field_alert: 'Advance change', no_labor_alert: 'Labor', mention: 'Mention', system: 'System',
  report_shared: 'Report',
};

async function _loadNotifPanel() {
  const list = document.getElementById('notif-panel-list');
  if (!list) return;
  list.innerHTML = '<div class="notif-empty">Loading…</div>';
  try {
    const r = await fetch('/api/notifications', {credentials: 'same-origin'});
    if (!r.ok) throw new Error('fetch failed');
    const j = await r.json();
    const markAll = document.getElementById('notif-mark-all');
    if (markAll) markAll.disabled = !(j.unread > 0);
    if (!j.notifications || !j.notifications.length) {
      list.innerHTML = '<div class="inbox-empty">No notifications at this time.<div class="inbox-empty-sub">@mentions, asset approvals, piano requests'
        + (list.dataset.tasks === '1' ? ', advance changes and task updates' : ' and advance changes') + ' show here.</div></div>';
    } else {
      list.innerHTML = j.notifications.map(n => {
        const cls = n.read_at ? 'notif-item' : 'notif-item unread';
        const t = _formatNotifTime(n.created_at);
        const titleHtml = _esc(n.title || '');
        const bodyHtml  = n.body ? `<div class="notif-item-body">${_esc(n.body)}</div>` : '';
        const inner = `
          <div class="notif-item-title">${titleHtml}</div>
          ${bodyHtml}
          <div class="notif-item-meta">${_esc(t)} · ${_esc(_NOTIF_KIND_LABELS[n.kind] || n.kind)}</div>
        `;
        if (n.link_url) {
          return `<a href="${_esc(n.link_url)}" class="${cls}" data-nid="${n.id}" onclick="markNotifRead(${n.id})">${inner}</a>`;
        }
        return `<div class="${cls}" data-nid="${n.id}" onclick="markNotifRead(${n.id})">${inner}</div>`;
      }).join('');
    }
    const badge = document.getElementById('notif-bell-badge');
    if (badge) {
      if (j.unread > 0) { badge.textContent = j.unread > 99 ? '99+' : String(j.unread); badge.hidden = false; }
      else badge.hidden = true;
    }
  } catch (e) {
    list.innerHTML = '<div class="notif-empty">Cannot load the notifications.</div>';
  }
}

function toggleNotifPanel(ev) {
  if (ev) ev.stopPropagation();
  // 3.47.0: the list lives in the inbox panel (chat.js) — the bell opens
  // its Notifications tab.
  if (window.Inbox) {
    if (typeof mCloseDrawer === 'function') mCloseDrawer();
    window.Inbox.toggle('notifications');
  }
}

async function markNotifRead(nid) {
  try {
    await fetch(`/api/notifications/${nid}/read`, {method: 'POST', credentials: 'same-origin'});
  } catch (e) {}
  refreshNotifBadge();
  if (window.Inbox) window.Inbox.refresh();
}

async function markAllNotifRead() {
  try {
    await fetch('/api/notifications/read-all', {method: 'POST', credentials: 'same-origin'});
  } catch (e) {}
  _loadNotifPanel();
  refreshNotifBadge();
  if (window.Inbox) window.Inbox.refresh();
}

// Start the badge polling once the page is ready — only where base.html drew
// the bell (not for document viewers, whose gate 403s the poll, nor on the
// sign-in pages).
function _startNotifPolling() {
  if (!document.getElementById('notif-bell-btn')) return;
  // With the inbox on the page (3.47.0) chat.js's one status poll paints
  // this badge too — don't run a second poll beside it.
  if (document.getElementById('inbox-panel')) return;
  refreshNotifBadge();
  _notifPollTimer = setInterval(refreshNotifBadge, _NOTIF_POLL_MS);
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _startNotifPolling);
} else {
  _startNotifPolling();
}

/* ═══════════════════════════════════════════════════════════════
   PDF FORM FILLER (popup on the advance for pdf_form fields)
═══════════════════════════════════════════════════════════════ */

const _PDF_FILLER_SCALE = 1.6;
let _pdfFillerState = null;  // {show_id, field_key, fields, values, pdf_url}
let _pdfFillerSaveTimer = null;
// pdf.js loading task of the open filler: getDocument starts a Web Worker per
// call, and only destroy() ends it, so close / reopen must destroy it.
let _pdfFillerTask = null;
// Bumped on every open and close, so a load that finishes (or fails) after
// the dialog was closed or reopened never writes into it.
let _pdfFillerSeq = 0;

function _pdfFillerDestroyTask() {
  if (_pdfFillerTask) {
    try { _pdfFillerTask.destroy(); } catch (_) {}
    _pdfFillerTask = null;
  }
}

function _ensurePdfJs() {
  // Loads the self-hosted pdf.js bundle (static/js/vendor/pdfjs). We
  // intentionally don't fall back to a CDN — deployments may run
  // air-gapped and external script loads would break the filler.
  return new Promise((resolve, reject) => {
    if (window.pdfjsLib) return resolve(window.pdfjsLib);
    const s = document.createElement('script');
    s.src = '/static/js/vendor/pdfjs/pdf.js';
    s.onload = () => {
      if (window.pdfjsLib) {
        window.pdfjsLib.GlobalWorkerOptions.workerSrc =
          '/static/js/vendor/pdfjs/pdf.worker.js';
        resolve(window.pdfjsLib);
      } else reject(new Error('pdf.js failed to load'));
    };
    s.onerror = () => reject(new Error('pdf.js script error'));
    document.head.appendChild(s);
  });
}

async function openPdfFormFiller(fieldKey, label) {
  if (typeof SHOW_ID === 'undefined' || !SHOW_ID) {
    console.warn('openPdfFormFiller: SHOW_ID not defined');
    return;
  }
  const modal = document.getElementById('pdf-filler-modal');
  if (!modal) {
    console.warn('openPdfFormFiller: #pdf-filler-modal missing from DOM');
    return;
  }
  // Aggressive reset: any prior open could have left stale state behind
  // (pending autosave timer, half-rendered PDF, lingering onclick on the
  // download button). Clear everything so each open is fresh.
  if (_pdfFillerSaveTimer) { clearTimeout(_pdfFillerSaveTimer); _pdfFillerSaveTimer = null; }
  _pdfFillerState = null;
  _pdfFillerDestroyTask();
  const seq = ++_pdfFillerSeq;
  const titleEl    = document.getElementById('pdf-filler-title');
  const statusEl   = document.getElementById('pdf-filler-status');
  const bodyEl     = document.getElementById('pdf-filler-body');
  const downloadEl = document.getElementById('pdf-filler-download');
  if (titleEl)    titleEl.textContent = label || 'PDF Form';
  if (statusEl)   statusEl.textContent = '';
  if (bodyEl)     bodyEl.innerHTML = '<div class="pdf-filler-loading">Loading PDF…</div>';
  if (downloadEl) { downloadEl.style.display = 'none'; downloadEl.onclick = null; }
  // Show the modal by removing the .pdf-filler-hidden class. We use a
  // class instead of style.display because the base .modal-overlay sets
  // display:flex via CSS, and an inline display:none was sometimes
  // *not* being removed cleanly on reopen, leaving an invisible
  // full-viewport overlay that swallowed clicks on the page below.
  modal.style.removeProperty('display');
  modal.classList.remove('pdf-filler-hidden');
  modal.classList.remove('hidden');
  try {
    const r = await fetch(`/shows/${SHOW_ID}/pdf-form/${encodeURIComponent(fieldKey)}/data`,
                          {credentials: 'same-origin'});
    if (!r.ok) {
      let msg = 'Cannot load the PDF.';
      try { const d = await r.json(); if (d && d.error) msg = String(d.error); } catch (_) {}
      if (bodyEl && seq === _pdfFillerSeq) {
        const div = document.createElement('div');
        div.className = 'pdf-filler-error';
        div.textContent = msg;
        bodyEl.replaceChildren(div);
      }
      return;
    }
    const data = await r.json();
    if (seq !== _pdfFillerSeq) return;
    // Pre-fill from advance: any PDF field with a `source_key` that doesn't
    // already have a saved value picks up the current advance value as its
    // default. The user can still edit it; their edit will be persisted to
    // values_json. `today` fields fall back to local today if unset.
    const values = data.submission.values || {};
    const advance = data.advance_values || {};
    const todayIso = localTodayIso();
    const defaults = {};
    for (const f of (data.template.fields || [])) {
      const hasStored = Object.prototype.hasOwnProperty.call(values, f.name)
                        && values[f.name] !== '' && values[f.name] !== null;
      if (!hasStored && f.source_key && advance[f.source_key] !== undefined) {
        values[f.name] = defaults[f.name] = advance[f.source_key];
      }
      if (!hasStored && f.type === 'today' && !values[f.name]) {
        values[f.name] = defaults[f.name] = todayIso;
      }
    }
    _pdfFillerState = {
      show_id: SHOW_ID,
      field_key: fieldKey,
      fields: data.template.fields || [],
      values: values,
      changes: {},          // boxes edited here and not saved yet
      defaults: defaults,   // pre-filled boxes: the server fills only an empty one
      pdf_url: data.pdf_url,
    };
    if (downloadEl) {
      downloadEl.style.display = '';
      downloadEl.onclick = () => {
        window.open(`/shows/${SHOW_ID}/pdf-form/${encodeURIComponent(fieldKey)}/export`, '_blank');
      };
    }
    await _renderPdfFillerPages();
  } catch (e) {
    // A render cut short by close / reopen (its task destroyed) lands here
    // too: leave the dialog alone then.
    if (seq !== _pdfFillerSeq) return;
    console.error('openPdfFormFiller error:', e);
    if (bodyEl) bodyEl.innerHTML =
      '<div class="pdf-filler-error">Network error. Check the browser console.</div>';
  }
}

async function _renderPdfFillerPages() {
  const body = document.getElementById('pdf-filler-body');
  body.innerHTML = '<div class="pdf-filler-loading">Rendering PDF…</div>';
  await _ensurePdfJs();
  // isEvalSupported:false closes CVE-2024-4367 (script from a crafted font) in the bundled pdf.js 3.x.
  _pdfFillerDestroyTask();
  const task = pdfjsLib.getDocument({ url: _pdfFillerState.pdf_url, isEvalSupported: false });
  _pdfFillerTask = task;
  const pdf = await task.promise;
  body.innerHTML = '';
  const fieldsByPage = {};
  for (const f of _pdfFillerState.fields) {
    (fieldsByPage[f.page] = fieldsByPage[f.page] || []).push(f);
  }
  for (let p = 1; p <= pdf.numPages; p++) {
    const page = await pdf.getPage(p);
    const viewport = page.getViewport({scale: _PDF_FILLER_SCALE});
    const pageDiv = document.createElement('div');
    pageDiv.className = 'pdf-filler-page';
    pageDiv.style.width  = viewport.width + 'px';
    pageDiv.style.height = viewport.height + 'px';
    const canvas = document.createElement('canvas');
    canvas.width  = viewport.width;
    canvas.height = viewport.height;
    pageDiv.appendChild(canvas);
    body.appendChild(pageDiv);
    await page.render({canvasContext: canvas.getContext('2d'), viewport}).promise;
    const overlay = document.createElement('div');
    overlay.className = 'pdf-filler-overlay';
    pageDiv.appendChild(overlay);
    for (const f of (fieldsByPage[p - 1] || [])) {
      const el = _makePdfFillerInput(f, _pdfFillerState.values[f.name]);
      overlay.appendChild(el);
    }
  }
}

const _PDF_SIG_FONTS = [
  {key: 'caveat',         label: 'Caveat'},
  {key: 'dancing_script', label: 'Dancing'},
  {key: 'great_vibes',    label: 'Great Vibes'},
];

function _makePdfFillerInput(f, current) {
  const s = _PDF_FILLER_SCALE;
  const wrap = document.createElement('div');
  wrap.style.left   = (f.x * s) + 'px';
  wrap.style.top    = (f.y * s) + 'px';
  wrap.style.width  = (f.w * s) + 'px';
  wrap.style.height = (f.h * s) + 'px';
  if (f.type === 'label') {        // plain text of the template: nothing to fill
    wrap.className = 'pdf-filler-text';
    wrap.style.fontSize = ((f.font_size || 10) * s) + 'px';
    wrap.textContent = f.text || '';
    return wrap;
  }
  if (f.type === 'signature') {
    wrap.className = 'pdf-sig-wrap';
    const cur = (current && typeof current === 'object') ? current : {};
    const text = cur.text || (typeof current === 'string' ? current : '');
    const font = (cur.font || 'caveat').toLowerCase();
    const fontSize = (f.font_size || 18) * 1.1;
    const preview = document.createElement('div');
    preview.className = 'pdf-sig-preview sig-font-' + font;
    preview.style.fontSize = fontSize + 'px';
    preview.textContent = text;
    const controls = document.createElement('div');
    controls.className = 'pdf-sig-controls';
    const txt = document.createElement('input');
    txt.type = 'text';
    txt.placeholder = 'Type your name';
    txt.value = text;
    const sel = document.createElement('select');
    for (const fo of _PDF_SIG_FONTS) {
      const o = document.createElement('option');
      o.value = fo.key; o.textContent = fo.label;
      if (fo.key === font) o.selected = true;
      sel.appendChild(o);
    }
    function update() {
      const v = {text: txt.value.trim(), font: sel.value};
      _pdfFillerSet(f.name, v);
      preview.textContent = v.text;
      preview.className = 'pdf-sig-preview sig-font-' + v.font;
      _scheduleFillerAutoSave();
    }
    txt.addEventListener('input', update);
    sel.addEventListener('change', update);
    controls.appendChild(txt); controls.appendChild(sel);
    wrap.appendChild(preview); wrap.appendChild(controls);
    return wrap;
  }
  wrap.className = 'pdf-filler-input-wrap';
  let el;
  if (f.type === 'checkbox') {
    el = document.createElement('input');
    el.type = 'checkbox';
    el.checked = (current === true || current === '1' || current === 'true' || current === 'on');
    el.addEventListener('change', () => {
      _pdfFillerSet(f.name, el.checked);
      _scheduleFillerAutoSave();
    });
  } else if (f.type === 'multiline') {
    el = document.createElement('textarea');
    el.value = current ?? '';
    el.style.fontSize = ((f.font_size || 9) * 1.1) + 'px';
    el.addEventListener('input', () => {
      _pdfFillerSet(f.name, el.value);
      _scheduleFillerAutoSave();
    });
  } else {
    el = document.createElement('input');
    // 'today' and 'date' both render as date pickers — 'today' is just
    // pre-filled with today's date from the data-prep step above.
    el.type = (f.type === 'date' || f.type === 'today') ? 'date' : 'text';
    el.value = current ?? '';
    el.style.fontSize = ((f.font_size || 10) * 1.1) + 'px';
    el.addEventListener('input', () => {
      _pdfFillerSet(f.name, el.value);
      _scheduleFillerAutoSave();
    });
  }
  el.title = f.label || f.name;
  el.className = 'pdf-filler-input';
  wrap.appendChild(el);
  return wrap;
}

function _pdfFillerSet(name, value) {
  _pdfFillerState.values[name] = _pdfFillerState.changes[name] = value;
}

function _scheduleFillerAutoSave() {
  if (_pdfFillerSaveTimer) clearTimeout(_pdfFillerSaveTimer);
  document.getElementById('pdf-filler-status').textContent = 'Unsaved…';
  _pdfFillerSaveTimer = setTimeout(() => savePdfFormFiller(true), 800);
}

async function savePdfFormFiller(isAuto) {
  if (!_pdfFillerState) return;
  // Capture the values we need BEFORE awaiting fetch — the user might
  // close the modal mid-flight, which nulls _pdfFillerState. Without
  // these locals the post-fetch code crashes on null.field_key and the
  // unhandled exception can leave the modal in a state where the next
  // open looks broken in the console.
  const showId    = _pdfFillerState.show_id;
  const fieldKey  = _pdfFillerState.field_key;
  // Only the boxes changed here: another person can have this form open.
  const state = _pdfFillerState;
  const sent = Object.assign({}, state.changes);
  const status = document.getElementById('pdf-filler-status');
  if (status) status.textContent = 'Saving…';
  try {
    const r = await fetch(
      `/shows/${showId}/pdf-form/${encodeURIComponent(fieldKey)}/save`,
      {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        credentials: 'same-origin',
        body: JSON.stringify({changes: sent, defaults: state.defaults})
      }
    );
    const j = await r.json();
    if (j.success) {
      for (const k in sent) if (state.changes[k] === sent[k]) delete state.changes[k];
      if (status) status.textContent = 'Saved.';
      const chip = document.querySelector(`[data-pdf-status="${fieldKey}"]`);
      if (chip) chip.innerHTML = '<span class="pdf-chip pdf-chip-draft">Draft saved</span>';
    } else {
      if (status) status.textContent = j.error || 'Not saved.';
    }
  } catch (e) {
    console.warn('savePdfFormFiller error:', e);
    if (status) status.textContent = 'Network error.';
  }
}

async function toggleShowMode(btn, showId) {
  const cur = btn.dataset.showMode === 'event' ? 'event' : 'show';
  const next = cur === 'event' ? 'show' : 'event';
  btn.disabled = true;
  try {
    const r = await fetch(`/shows/${showId}/mode`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'same-origin',
      body: JSON.stringify({show_mode: next})
    });
    const j = await r.json();
    if (j.success) {
      btn.dataset.showMode = j.show_mode;
      const label = btn.querySelector('.show-mode-label');
      if (label) label.textContent = j.show_mode === 'event' ? 'Event Mode' : 'Show Mode';
    } else {
      alert(j.error || 'Cannot update the show mode.');
    }
  } catch (e) {
    alert('Network error.');
  } finally {
    btn.disabled = false;
  }
}

// Mark an ARCHIVED show cancelled / not (left out of reports, asset
// availability and the timeline). Reloads so every badge is right.
async function toggleShowCancelled(btn, showId) {
  const next = btn.dataset.isCancelled !== '1';
  if (next && !confirm('Mark this show as canceled (it did not occur)?\n\nThe app will not include it in ' +
                       'reports, asset availability and the timeline. The app does not delete data. You can undo this.')) return;
  btn.disabled = true;
  try {
    const r = await fetch(`/shows/${showId}/cancelled`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'same-origin',
      body: JSON.stringify({is_cancelled: next})
    });
    const j = await r.json().catch(() => ({}));
    if (j.success) { location.reload(); return; }
    alert(j.error || 'Cannot update the canceled flag.');
  } catch (e) {
    alert('Network error.');
  }
  btn.disabled = false;
}

async function toggleShowTestMode(btn, showId, reload) {
  const cur = btn.dataset.isTest === '1';
  const next = !cur;
  btn.disabled = true;
  try {
    const r = await fetch(`/shows/${showId}/test-mode`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      credentials: 'same-origin',
      body: JSON.stringify({is_test: next})
    });
    const j = await r.json();
    if (j.success) {
      btn.dataset.isTest = next ? '1' : '0';
      btn.textContent = next ? 'Unmark test' : 'Mark as test';
      if (reload) { location.reload(); return; }
    } else {
      alert(j.error || 'Cannot update the test flag.');
    }
  } catch (e) {
    alert('Network error.');
  } finally {
    btn.disabled = false;
  }
}

function closePdfFormFiller() {
  if (_pdfFillerSaveTimer) { clearTimeout(_pdfFillerSaveTimer); _pdfFillerSaveTimer = null; }
  // Final save on close if there were pending edits. Fire-and-forget — we
  // don't await, so the close completes immediately and the modal can be
  // reopened even while the save is still in flight.
  try {
    const status = document.getElementById('pdf-filler-status');
    if (status && status.textContent === 'Unsaved…') {
      savePdfFormFiller(false);
    }
  } catch (e) { console.warn('closePdfFormFiller pre-save error:', e); }
  const modal    = document.getElementById('pdf-filler-modal');
  const bodyEl   = document.getElementById('pdf-filler-body');
  const download = document.getElementById('pdf-filler-download');
  if (modal) {
    // Belt + suspenders: class flip is the primary mechanism, but clear
    // any inline display so prior code paths can't keep the overlay live.
    modal.classList.add('pdf-filler-hidden');
    modal.style.removeProperty('display');
  }
  if (bodyEl)   bodyEl.innerHTML = '';
  if (download) { download.style.display = 'none'; download.onclick = null; }
  _pdfFillerState = null;
  _pdfFillerSeq++;
  _pdfFillerDestroyTask();
}

/* ═══════════════════════════════════════════════════════════════
   COMMENTS
═══════════════════════════════════════════════════════════════ */

function initComments() {
  const input = document.getElementById('comment-input');
  if (!input) return;
  input.addEventListener('input',   handleCommentInput);
  input.addEventListener('keydown', handleCommentKeydown);
  // Close mention dropdown when clicking outside
  document.addEventListener('click', e => {
    if (!e.target.closest('#mention-dropdown') && !e.target.closest('#comment-input')) {
      hideMentionDropdown();
    }
  });
}

async function loadComments(stickEnd) {
  if (!SHOW_ID) return;
  const list = document.getElementById('comments-list');
  if (!list) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/comments`);
    const comments = await resp.json();
    renderComments(comments, !!stickEnd);
    const badge = document.getElementById('comments-count-badge');
    if (badge) {
      badge.textContent = comments.length;
      badge.hidden = comments.length === 0;
    }
  } catch(_) {}
}

function renderComments(comments, stickEnd) {
  const list = document.getElementById('comments-list');
  if (!list) return;
  const visible = comments.filter(c => !c.deleted_at);
  const deleted = comments.filter(c => c.deleted_at);
  if (!visible.length && !deleted.length) {
    list.innerHTML = '<p class="text-dim" style="padding:28px;text-align:center;margin:0">No comments at this time.</p>';
    return;
  }
  const isAdmin = typeof IS_ADMIN !== 'undefined' && IS_ADMIN;
  // Sort by the real instant: created_at used to arrive as an HTTP date, and
  // a string compare of "Fri, 25 Sep…" vs "Mon, 21 Sep…" ordered comments by
  // weekday name.
  const _ct = c => (parseServerTime(c.created_at) || new Date(0)).getTime();
  const items = [...visible, ...deleted].sort((a, b) => _ct(a) - _ct(b) || a.id - b.id);
  list.innerHTML = items.map(c => {
    const color = _userColor(c.author);
    const cd = parseServerTime(c.created_at);
    const dt = cd
      ? cd.toLocaleString([], {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'})
      : '';
    const isDeleted = !!c.deleted_at;
    const bodyHtml = isDeleted
      ? `<span style="text-decoration:line-through;opacity:.5">${_renderCommentBody(c.body)}</span> <em class="text-dim" style="font-size:.8em">deleted by ${_esc(c.deleted_by || 'user')}</em>`
      : _renderCommentBody(c.body);
    const editedIndicator = c.edited_at && !isDeleted ? ` <span class="text-dim" style="font-size:.75em">(edited)</span>` : '';
    const actions = [];
    if (!isDeleted && (c.is_own || isAdmin)) {
      actions.push(`<button class="comment-delete-btn" onclick="deleteComment(${c.id})" title="Delete">×</button>`);
    }
    // Edit: edit_comment() refuses read-only accounts (delete_comment() doesn't).
    if (!isDeleted && (c.is_own || isAdmin) && !(typeof RESTRICTED !== 'undefined' && RESTRICTED)) {
      actions.push(`<button class="comment-edit-btn" onclick="startEditComment(${c.id})" title="Edit" style="background:none;border:none;cursor:pointer;color:var(--text-dim);font-size:.85em;padding:0 4px">✏</button>`);
    }
    if (isDeleted && isAdmin) {
      actions.push(`<button class="btn btn-ghost" style="font-size:.75em;padding:2px 6px" onclick="restoreComment(${c.id})">Restore</button>`);
    }
    // History only where there is more than one version (edited or deleted).
    if (isAdmin && (c.edited_at || isDeleted)) {
      actions.push(`<button class="btn btn-ghost" style="font-size:.75em;padding:2px 6px" onclick="showCommentVersions(${c.id})" title="Version history">History</button>`);
    }
    return `
      <div class="comment-item ${isDeleted ? 'comment-deleted' : ''}" data-id="${c.id}">
        <div class="comment-avatar" style="background:${color};${isDeleted ? 'opacity:.4' : ''}">${_esc(c.initials || '')}</div>
        <div class="comment-bubble" style="${isDeleted ? 'opacity:.6' : ''}">
          <div class="comment-header">
            <strong>${_esc(c.author)}</strong>
            ${c.via_message !== undefined ? `<span class="comment-via-msg" title="Sent as a message. The app also posted it to the comments of this show.">✉ message${c.via_message ? ' to ' + _esc(c.via_message) : ''}</span>` : ''}
            <span class="comment-time">${dt}${editedIndicator}</span>
            <span style="margin-left:auto;display:flex;gap:4px;align-items:center">${actions.join('')}</span>
          </div>
          <div class="comment-body" id="comment-body-${c.id}">${bodyHtml}</div>
          <div class="comment-edit-form" id="comment-edit-${c.id}" style="display:none;margin-top:.5rem">
            <textarea class="field-input field-textarea" rows="2" id="comment-edit-input-${c.id}" style="font-size:.875rem">${_esc(c.body)}</textarea>
            <div style="display:flex;gap:.5rem;margin-top:.4rem">
              <button class="btn btn-primary btn-sm" onclick="saveEditComment(${c.id})">Save</button>
              <button class="btn btn-ghost btn-sm" onclick="cancelEditComment(${c.id})">Cancel</button>
            </div>
          </div>
        </div>
      </div>`;
  }).join('');
  // A mention notification links to ?tab=comments&comment=<id>: land on that
  // comment (and mark it a moment) on the FIRST render only — later renders
  // (polls, own posts) keep sticking to the newest one at the bottom.
  let focus = null;
  if (_commentFocusPending) {
    _commentFocusPending = false;
    const want = new URLSearchParams(location.search).get('comment');
    if (want && /^\d+$/.test(want)) {
      focus = list.querySelector(`.comment-item[data-id="${want}"]`);
      try {
        const u = new URL(location.href);
        u.searchParams.delete('comment');
        history.replaceState(history.state, '', u);
      } catch (_) {}
    }
  }
  if (focus) {
    focus.classList.add('comment-focus');
    focus.scrollIntoView({block: 'center'});
    setTimeout(() => focus.classList.remove('comment-focus'), 3000);
  } else if (stickEnd && list.offsetParent) {
    // The thread scrolls with the page (sticky composer): stick to the
    // newest comment by bringing the card's end — list bottom + composer —
    // into view — only on opening the tab / posting, so an edit / delete /
    // restore of an older comment keeps the reader's place. Skipped while
    // the tab is hidden.
    const box = list.closest('.comments-container') || list;
    box.scrollIntoView({block: 'end'});
  }
}
let _commentFocusPending = true;

function startEditComment(cid) {
  document.getElementById('comment-body-' + cid).style.display = 'none';
  const editForm = document.getElementById('comment-edit-' + cid);
  editForm.style.display = '';
  editForm.querySelector('textarea').focus();
}

function cancelEditComment(cid) {
  document.getElementById('comment-body-' + cid).style.display = '';
  document.getElementById('comment-edit-' + cid).style.display = 'none';
}

async function saveEditComment(cid) {
  const input = document.getElementById('comment-edit-input-' + cid);
  const body = input.value.trim();
  if (!body) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/comments/${cid}`, {
      method: 'PUT',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({body}),
    });
    const d = await resp.json();
    if (d.success) {
      await loadComments();
    } else {
      alert(d.error || 'Not changed.');
    }
  } catch(_) {
    alert('Network error.');
  }
}

async function restoreComment(cid) {
  if (!confirm('Restore this deleted comment?')) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/comments/${cid}/restore`, {method: 'POST'});
    const d = await resp.json();
    if (d.success) await loadComments();
    else alert(d.error || 'Not restored.');
  } catch(_) {
    alert('Network error.');
  }
}

async function showCommentVersions(cid) {
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/comments/${cid}/versions`);
    const versions = await resp.json();
    if (!versions.length) { alert('This comment has no edit history.'); return; }
    const lines = versions.map((v, i) =>
      `[${i+1}] ${fmtDate(v.edited_at)} by ${v.edited_by}:\n${v.body}`
    ).join('\n\n---\n\n');
    const choice = prompt(`Comment edit history (${versions.length} versions):\n\n${lines}\n\nEnter the number of the version to restore (or cancel):`);
    if (!choice) return;
    const idx = parseInt(choice) - 1;
    if (isNaN(idx) || idx < 0 || idx >= versions.length) { alert('The version number is not correct.'); return; }
    if (!confirm(`Restore to version ${idx+1}?`)) return;
    const resp2 = await fetch(`/shows/${SHOW_ID}/comments/${cid}/versions/${versions[idx].id}/restore`, {method:'POST'});
    const d = await resp2.json();
    if (d.success) await loadComments();
    else alert(d.error || 'The version is not restored.');
  } catch(_) {
    alert('Network error.');
  }
}

/* Technician pickers (3.25.0): archived technicians are offered only where a
   line already names them, labelled "(archived)", so past shifts keep
   showing who worked them but nobody new gets scheduled to them. */
function crewForPicker(list, isSelected) {
  return (list || []).filter(m => !m.is_archived || isSelected(m));
}
function crewLabel(m) {
  return m.name + (m.is_archived ? ' (archived)' : '');
}

function _renderCommentBody(text) {
  // 3.35.0: URL | #tag | @mention are tokenized on the RAW text by tags.js
  // (Tags.richHtml — each segment escaped, #tags link to their tag page,
  // @mentions keep their highlight, URLs stay plain text). Never regex over
  // the escaped HTML: '&#39;' would read as a tag and URLs swallowed entities.
  if (window.Tags && typeof Tags.richHtml === 'function') return Tags.richHtml(text, _mentionNames());
  return _esc(text == null ? '' : text).replace(/\n/g, '<br>');
}
// The names an @mention can name (the users the mention picker offers),
// longest first, so '@Dan Okafor' highlights whole — built once per page.
let _mentionNamesCache = null;
function _mentionNames() {
  if (_mentionNamesCache) return _mentionNamesCache;
  const all = typeof ALL_USERS !== 'undefined' && Array.isArray(ALL_USERS) ? ALL_USERS : [];
  const seen = new Set(), out = [];
  all.forEach(u => [u.display_name, u.username].forEach(n => {
    n = String(n || '').trim();
    if (n && !seen.has(n.toLowerCase())) { seen.add(n.toLowerCase()); out.push(n); }
  }));
  _mentionNamesCache = out.sort((a, b) => b.length - a.length);
  return _mentionNamesCache;
}

async function submitComment() {
  const input = document.getElementById('comment-input');
  if (!input) return;
  const body = input.value.trim();
  if (!body) return;
  const btn = document.querySelector('.comment-input-area .btn-primary');
  if (btn) { btn.disabled = true; btn.textContent = 'Posting…'; }
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/comments`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({body}),
    });
    const d = await resp.json();
    if (d.success) {
      input.value = '';
      hideMentionDropdown();
      await loadComments(true);
    } else {
      alert(d.error || 'Cannot post the comment.');
    }
  } catch(_) {
    alert('Network error.');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Post'; }
  }
}

async function deleteComment(cid) {
  if (!confirm('Delete this comment?')) return;
  const resp = await fetch(`/shows/${SHOW_ID}/comments/${cid}/delete`, {method:'POST'});
  const d = await resp.json();
  if (d.success) loadComments();
  else alert(d.error || 'Not deleted.');
}

/* @mention autocomplete ───────────────────────────────────────── */
function handleCommentInput(e) {
  const input = e.target;
  const text  = input.value.substring(0, input.selectionStart);
  const match = text.match(/@(\w*)$/);
  if (match) {
    showMentionDropdown(match[1].toLowerCase());
  } else {
    hideMentionDropdown();
  }
}

function handleCommentKeydown(e) {
  const dropdown = document.getElementById('mention-dropdown');
  if (dropdown && !dropdown.hidden) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const items = dropdown.querySelectorAll('.mention-item');
      const focused = dropdown.querySelector('.mention-item.focused');
      const next = focused ? focused.nextElementSibling : items[0];
      focused?.classList.remove('focused');
      if (next) next.classList.add('focused');
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      const items = dropdown.querySelectorAll('.mention-item');
      const focused = dropdown.querySelector('.mention-item.focused');
      const prev = focused ? focused.previousElementSibling : items[items.length - 1];
      focused?.classList.remove('focused');
      if (prev) prev.classList.add('focused');
      return;
    }
    if (e.key === 'Enter' || e.key === 'Tab') {
      const focused = dropdown.querySelector('.mention-item.focused') || dropdown.querySelector('.mention-item');
      if (focused) { e.preventDefault(); focused.click(); return; }
    }
    if (e.key === 'Escape') { hideMentionDropdown(); return; }
  }
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    submitComment();
  }
}

function showMentionDropdown(query) {
  const dropdown = document.getElementById('mention-dropdown');
  if (!dropdown) return;
  const all = typeof ALL_USERS !== 'undefined' ? ALL_USERS : [];
  const matches = all.filter(u => {
    const name  = (u.display_name || '').toLowerCase();
    const uname = (u.username || '').toLowerCase();
    return name.startsWith(query) || uname.startsWith(query) ||
           name.includes(query)   || uname.includes(query);
  }).slice(0, 6);
  if (!matches.length) { hideMentionDropdown(); return; }
  dropdown.innerHTML = matches.map(u => {
    const color = _userColor(u.display_name || u.username);
    // The name rides in a data attribute: an escaped value inside a quoted JS
    // string in onclick is decoded back before the JS runs (3.29.0).
    return `<div class="mention-item" data-mention="${_esc(u.display_name || u.username)}" onclick="insertMention(this.dataset.mention)">
      <span class="mention-avatar" style="background:${_esc(color)}">${_esc(_initials(u.display_name || u.username))}</span>
      <span>${_esc(u.display_name || u.username)}</span>
    </div>`;
  }).join('');
  dropdown.hidden = false;
}

function hideMentionDropdown() {
  const d = document.getElementById('mention-dropdown');
  if (d) d.hidden = true;
}

function insertMention(name) {
  const input = document.getElementById('comment-input');
  if (!input) return;
  const pos    = input.selectionStart;
  const before = input.value.substring(0, pos).replace(/@\w*$/, '@' + name + ' ');
  const after  = input.value.substring(pos);
  input.value  = before + after;
  input.setSelectionRange(before.length, before.length);
  input.focus();
  hideMentionDropdown();
}

/* ═══════════════════════════════════════════════════════════════
   FILE ATTACHMENTS
═══════════════════════════════════════════════════════════════ */

async function loadAttachments() {
  if (!SHOW_ID) return;
  const list = document.getElementById('attachments-list');
  if (!list) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/attachments`);
    const files = await resp.json();
    renderAttachments(files);
  } catch(_) {}
}

function _fmtFileSize(n) {
  return n > 1048576 ? (n / 1048576).toFixed(1) + ' MB'
       : n > 1024    ? Math.round(n / 1024) + ' KB'
       : n + ' B';
}

function renderAttachments(files) {
  const list = document.getElementById('attachments-list');
  if (!list) return;
  if (!files.length) {
    list.innerHTML = '<p class="text-dim" style="font-size:12px;margin:0">No attached files at this time.</p>';
    return;
  }
  list.innerHTML = files.map(f => {
    const size = _fmtFileSize(f.file_size);
    const time = fmtDate(f.created_at);
    const fieldBadge = f.field_key
      ? `<span class="badge" style="background:rgba(184,132,10,.15);color:#B8840A;border:1px solid rgba(184,132,10,.3);font-size:10px;padding:1px 6px;border-radius:99px;margin-left:6px">↳ ${_esc(f.field_key)}</span>`
      : '';
    const desc = f.description ? ` · ${_esc(f.description)}` : '';
    const moveBtn = (typeof IS_ADMIN !== 'undefined' && IS_ADMIN)
      ? `<button class="btn btn-xs btn-ghost" onclick="moveAttachment(${f.id})" title="Move to another show">⇄</button>`
      : '';
    const delBtn = _canEditFiles()
      ? `<button class="btn btn-xs btn-danger-ghost" onclick="deleteAttachment(${f.id})" title="Remove (an admin can restore the file)">×</button>`
      : '';
    return `
      <div class="attachment-item">
        <div class="attachment-icon">${_fileIcon(f.mime_type)}</div>
        <div class="attachment-info">
          <a href="/shows/${SHOW_ID}/attachments/${f.id}/download" class="attachment-name">${_esc(f.filename)}</a>${fieldBadge}
          <span class="attachment-meta">${size} · ${_esc(f.uploader)} · ${time}${desc}</span>
        </div>
        ${moveBtn}
        ${delBtn}
      </div>`;
  }).join('');
}

// True when the current user may archive show files (any editor — the PM
// team shares shows, so removal is not limited to the uploader).
function _canEditFiles() {
  return typeof CAN_EDIT_FILES === 'undefined' || CAN_EDIT_FILES;
}

function _fileIcon(mime) {
  if (!mime) return '📎';
  if (mime.includes('pdf'))                             return '📄';
  if (mime.includes('image'))                           return '🖼';
  if (mime.includes('audio'))                           return '🎵';
  if (mime.includes('video'))                           return '🎬';
  if (mime.includes('sheet') || mime.includes('excel')) return '📊';
  if (mime.includes('presentation') || mime.includes('powerpoint')) return '📽';
  if (mime.includes('word') || mime.includes('document')) return '📝';
  if (mime.includes('zip') || mime.includes('compressed')) return '🗜';
  return '📎';
}

function handleFileSelect(input) {
  const file = input.files[0];
  if (file) uploadFile(file);
  input.value = '';  // reset so same file can be re-selected
}

function handleFileDrop(e) {
  e.preventDefault();
  e.currentTarget.classList.remove('drag-over');
  const file = e.dataTransfer.files[0];
  if (file) uploadFile(file);
}

function handleFileDragOver(e) {
  e.preventDefault();
  e.currentTarget.classList.add('drag-over');
}

function handleFileDragLeave(e) {
  e.currentTarget.classList.remove('drag-over');
}

// POST a file to the show's attachments. onProgress(pct); onDone(parsed JSON,
// or null when the answer wasn't JSON); onError() on a network failure.
function _xhrUpload(formData, {onProgress, onDone, onError} = {}) {
  const xhr = new XMLHttpRequest();
  xhr.upload.addEventListener('progress', e => {
    if (e.lengthComputable && onProgress) onProgress(Math.round(e.loaded / e.total * 100));
  });
  xhr.addEventListener('load', () => {
    let d = null;
    try { d = JSON.parse(xhr.responseText); } catch (_) {}
    if (onDone) onDone(d);
  });
  xhr.addEventListener('error', () => { if (onError) onError(); });
  xhr.open('POST', `/shows/${SHOW_ID}/attachments`);
  xhr.send(formData);
}

function uploadFile(file) {
  const zone = document.getElementById('upload-zone');
  const progressWrap = document.getElementById('upload-progress-wrap');
  const progressBar  = document.getElementById('upload-progress-bar');
  const progressLabel = document.getElementById('upload-progress-label');

  const formData = new FormData();
  formData.append('file', file);

  _isUploading = true;
  if (zone) zone.classList.add('uploading');
  if (progressWrap) progressWrap.style.display = '';
  if (progressBar)  progressBar.style.width = '0%';
  if (progressLabel) progressLabel.textContent = '0%';

  const finish = () => {
    _isUploading = false;
    if (zone) zone.classList.remove('uploading');
    if (progressWrap) progressWrap.style.display = 'none';
  };
  _xhrUpload(formData, {
    onProgress: pct => {
      if (progressBar && progressLabel) {
        progressBar.style.width = pct + '%';
        progressLabel.textContent = pct + '%';
      }
    },
    onDone: d => {
      finish();
      if (!d) { alert('Not uploaded.'); return; }
      if (d.success) {
        loadAttachments();
        showSaveToast('✓ File attached');
      } else {
        alert(d.error || 'Not uploaded.');
      }
    },
    onError: () => {
      finish();
      alert('A network error occurred during the upload.');
    },
  });
}

/* ── Per-field file_upload (advance form) ─────────────────────────── */

async function loadAdvFieldFiles(wrap) {
  if (!SHOW_ID || !wrap) return;
  const fieldKey = wrap.dataset.fieldKey;
  if (!fieldKey) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/attachments?field_key=${encodeURIComponent(fieldKey)}`);
    const files = await resp.json();
    const ul = wrap.querySelector('.adv-file-list');
    if (!ul) return;
    if (!files.length) { ul.innerHTML = ''; return; }
    ul.innerHTML = files.map(f => {
      const size = _fmtFileSize(f.file_size);
      const desc = f.description ? ` <span class="text-dim">— ${_esc(f.description)}</span>` : '';
      const delBtn = _canEditFiles()
        ? `<button class="btn btn-xs btn-danger-ghost" style="margin-left:auto"
                onclick="deleteAdvFieldFile(${f.id}, this)" title="Remove (an admin can restore the file)">×</button>`
        : '';
      return `<li style="display:flex;align-items:center;gap:8px;padding:3px 0">
        <span>${_fileIcon(f.mime_type)}</span>
        <a href="/shows/${SHOW_ID}/attachments/${f.id}/download" style="color:var(--accent);text-decoration:none">${_esc(f.filename)}</a>
        <span class="text-dim" style="font-size:11px">(${size})</span>${desc}
        ${delBtn}
      </li>`;
    }).join('');
  } catch(_) {}
}

function uploadAdvField(input) {
  const wrap = input.closest('.adv-file-upload');
  if (!wrap || !SHOW_ID) { input.value = ''; return; }
  const file = input.files[0];
  if (!file) return;
  const fieldKey = wrap.dataset.fieldKey;
  const status = wrap.querySelector('.adv-file-status');
  const desc   = (wrap.querySelector('.adv-file-desc')?.value || '').trim();

  const formData = new FormData();
  formData.append('file', file);
  formData.append('field_key', fieldKey);
  if (desc) formData.append('description', desc);

  if (status) { status.textContent = 'Uploading…'; status.style.color = 'var(--text-muted)'; }
  _xhrUpload(formData, {
    onProgress: pct => { if (status) status.textContent = `Uploading ${pct}%`; },
    onDone: d => {
      input.value = '';
      if (!d) {
        if (status) { status.textContent = '✗ Not uploaded'; status.style.color = 'var(--danger)'; }
        return;
      }
      if (d.success) {
        if (status) { status.textContent = '✓ Uploaded'; status.style.color = 'var(--accent)'; }
        const descInput = wrap.querySelector('.adv-file-desc');
        if (descInput) descInput.value = '';
        loadAdvFieldFiles(wrap);
        // Refresh the export tab list too if it's loaded
        if (typeof loadAttachments === 'function') loadAttachments();
        setTimeout(() => { if (status) status.textContent = ''; }, 2500);
      } else {
        if (status) { status.textContent = '✗ ' + (d.error || 'Not uploaded'); status.style.color = 'var(--danger)'; }
      }
    },
    onError: () => {
      input.value = '';
      if (status) { status.textContent = '✗ Network error'; status.style.color = 'var(--danger)'; }
    },
  });
}

async function deleteAdvFieldFile(aid, btn) {
  if (!SHOW_ID || !aid) return;
  if (!confirm('Remove this file? An admin can restore it from Settings → File Manager.')) return;
  const wrap = btn.closest('.adv-file-upload');
  if (await _archiveAttachment(aid)) {
    if (wrap) loadAdvFieldFiles(wrap);
    if (typeof loadAttachments === 'function') loadAttachments();
  }
}

// Archive (soft-delete) one attachment; alerts the error. True on success.
async function _archiveAttachment(aid) {
  let d = {};
  try {
    const r = await fetch(`/shows/${SHOW_ID}/attachments/${aid}/delete`, {method: 'POST'});
    d = await r.json().catch(() => ({}));
  } catch (_) { alert('Network error.'); return false; }
  if (!d.success) alert(d.error || 'Not deleted.');
  return !!d.success;
}

function initAdvFileFields() {
  document.querySelectorAll('#advance-form .adv-file-upload').forEach(loadAdvFieldFiles);
}

async function deleteAttachment(aid) {
  if (!confirm('Remove this file? An admin can restore it from Settings → File Manager.')) return;
  if (await _archiveAttachment(aid)) loadAttachments();
}

// Admin: re-home a file to another show. Reuses the global modal styling.
async function moveAttachment(aid) {
  let shows = [];
  try { shows = await (await fetch('/api/shows')).json(); } catch (e) { shows = []; }
  shows = (shows || []).filter(s => String(s.id) !== String(SHOW_ID));
  if (!shows.length) { alert('There are no other shows to move this file to.'); return; }
  const opts = shows.map(s =>
    `<option value="${s.id}">${_esc(s.name)}${s.show_date ? ' — ' + s.show_date : ''}${s.status === 'archived' ? ' (archived)' : ''}</option>`
  ).join('');
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.style.display = 'flex';
  overlay.innerHTML = `
    <div class="modal-card" style="max-width:420px">
      <div class="modal-header"><h3 class="modal-title">Move file to another show</h3>
        <button type="button" class="modal-close" data-act="cancel">✕</button></div>
      <div class="modal-body">
        <label class="field-label">DESTINATION SHOW</label>
        <select class="field-input" id="move-att-target">${opts}</select>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-ghost" data-act="cancel">Cancel</button>
        <button type="button" class="btn btn-primary" data-act="move">Move File</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const close = () => overlay.remove();
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay || e.target.getAttribute('data-act') === 'cancel') close();
  });
  overlay.querySelector('[data-act="move"]').addEventListener('click', async () => {
    const target = overlay.querySelector('#move-att-target').value;
    try {
      const resp = await fetch(`/shows/${SHOW_ID}/attachments/${aid}/move`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_show_id: parseInt(target, 10) })
      });
      const d = await resp.json();
      if (!d.success) { alert(d.error || 'Not moved.'); return; }
      close();
      loadAttachments();
    } catch (e) { alert('Not moved.'); }
  });
}

/* ═══════════════════════════════════════════════════════════════
   TIME PARSING
═══════════════════════════════════════════════════════════════ */

/**
 * parseTimeToHHMM(str) — normalise various time formats to "HH:MM" (24hr).
 * Accepts: "4pm", "4 PM", "4P.M.", "1600", "16:00", "4:00 PM", "4:00pm", "4"
 * Returns: "HH:MM" string, or the original string if unparseable.
 */
function parseTimeToHHMM(str) {
  if (!str || !str.toString().trim()) return str;
  let s = str.toString().trim();

  // Remove dots from AM/PM indicators (e.g. "4P.M." → "4PM")
  s = s.replace(/\b([AaPp])\.([Mm])\./g, '$1$2');

  // Extract AM/PM suffix
  const ampmMatch = s.match(/([AaPp][Mm])\s*$/);
  const ampm = ampmMatch ? ampmMatch[1].toUpperCase() : null;
  if (ampm) s = s.slice(0, s.length - ampmMatch[0].length).trim();

  // Parse HH:MM or HHMM or H
  let hours, minutes;
  const colonMatch = s.match(/^(\d{1,2}):(\d{2})$/);
  const compactMatch = s.match(/^(\d{3,4})$/);
  const simpleMatch = s.match(/^(\d{1,2})$/);

  if (colonMatch) {
    hours = parseInt(colonMatch[1]);
    minutes = parseInt(colonMatch[2]);
  } else if (compactMatch) {
    const n = compactMatch[1];
    if (n.length <= 2) {
      hours = parseInt(n);
      minutes = 0;
    } else {
      hours = parseInt(n.slice(0, n.length - 2));
      minutes = parseInt(n.slice(-2));
    }
  } else if (simpleMatch) {
    hours = parseInt(simpleMatch[1]);
    minutes = 0;
  } else {
    return str; // unparseable
  }

  if (isNaN(hours) || isNaN(minutes)) return str;

  // Apply AM/PM
  if (ampm === 'AM') {
    if (hours === 12) hours = 0;
  } else if (ampm === 'PM') {
    if (hours !== 12) hours += 12;
  }

  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59) return str;
  return String(hours).padStart(2, '0') + ':' + String(minutes).padStart(2, '0');
}

/* A labor time cell (Labor tab, Labor Scheduler, labor presets) → 'HH:MM'
   (24-hour), '' when blank, or null when it isn't a time — the server's
   _labor_time() refuses anything else (billing reads HH:MM only).
   "7pm" → 19:00, "930" → 09:30, "8" → 08:00, "12:5" → 12:05. */
/* A labor line's number, "#123" (3.94.0) — the id the Audit Log knows it
   by ("Labor request #123"). `admin`: a link to every audit entry about the
   line (opens a new tab, never hover-prefetched). `entity`: labor_request
   (default) / overhead_labor_request / post_show_labor. */
const _LABOR_NO_KINDS = {
  labor_request: 'Labor request',
  overhead_labor_request: 'Overhead labor line',
  post_show_labor: 'Settlement line',
};
function laborReqNo(id, admin, entity) {
  const n = parseInt(id, 10);
  const kind = Object.prototype.hasOwnProperty.call(_LABOR_NO_KINDS, entity) ? entity : 'labor_request';
  const ok = Number.isInteger(n) && n > 0;
  const el = document.createElement(admin && ok ? 'a' : 'span');
  el.className = 'labor-req-no';
  if (!ok) return el;
  el.textContent = '#' + n;
  if (admin) {
    el.href = '/admin/audit?entity_type=' + kind + '&entity_id=' + n;
    el.classList.add('no-prefetch');
    el.target = '_blank';
    el.rel = 'noopener';
    el.title = _LABOR_NO_KINDS[kind] + ' #' + n + ' — open its audit history';
  } else {
    el.title = _LABOR_NO_KINDS[kind] + ' #' + n;
  }
  return el;
}

function laborTimeHHMM(raw) {
  const s = String(raw == null ? '' : raw).trim();
  if (!s) return '';
  const m = /^(\d{1,2}):(\d)$/.exec(s);
  const v = String(parseTimeToHHMM(m ? `${m[1]}:0${m[2]}` : s) || '');
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(v) ? v : null;
}

/* Blur normaliser for labor time inputs (Labor Scheduler, Overhead & Project
   Crew): canonical 'HH:MM' via laborTimeHHMM, or the trimmed text left as
   typed when it isn't a time (the server then names the bad column). */
function laborTimeNormalize(raw) {
  const v = laborTimeHHMM(raw);
  return v === null ? String(raw == null ? '' : raw).trim() : v;
}

/* Schedule time cell → canonical text. Next-day items of a long show day
   (3.30.0) are written "1+00:30": "+0030", "1+30" style input and "24:30"
   become that; the PDF prints them with the next date ("3/2 00:30"). */
function _schedParseTime(v) {
  const s = String(v || '').trim();
  let m = /^(\d)?\s*\+\s*(.+)$/.exec(s);
  if (m) {
    const t = parseTimeToHHMM(m[2]);
    return /^\d{2}:\d{2}$/.test(t) ? `${m[1] || 1}+${t}` : s;
  }
  m = /^(\d{2}):?(\d{2})$/.exec(s);
  if (m && +m[1] >= 24 && +m[1] < 48 && +m[2] < 60) {
    return `1+${String(+m[1] - 24).padStart(2, '0')}:${m[2]}`;
  }
  return parseTimeToHHMM(v);
}

/* Minutes into the schedule day (next-day times count past 24:00), or null. */
function _schedTimeKey(v) {
  const t = _schedParseTime(v);
  const m = /^(?:(\d)\+)?(\d{2}):(\d{2})$/.exec(t || '');
  return m ? (+(m[1] || 0)) * 1440 + (+m[2]) * 60 + (+m[3]) : null;
}

// Bind time normalisation to all schedule time cells on blur
function _bindScheduleTimeParsing() {
  const form = document.getElementById('schedule-form');
  if (!form) return;
  form.addEventListener('blur', function(e) {
    const td = e.target.closest('td');
    if (!td) return;
    const tr = td.closest('tr.schedule-row');
    if (!tr) return;
    const cells = tr.querySelectorAll('.sched-cell');
    if (e.target.readOnly) return;   // view only / piano row: never rewrite (it would save)
    if (e.target === cells[0] || e.target === cells[1]) {
      const parsed = _schedParseTime(e.target.value);
      if (parsed !== e.target.value) {
        e.target.value = parsed;
        e.target.dispatchEvent(new Event('input', {bubbles: true}));
      }
    }
  }, true);
}

/* ═══════════════════════════════════════════════════════════════
   READ RECEIPTS
═══════════════════════════════════════════════════════════════ */

/* ═══════════════════════════════════════════════════════════════
   FIELD KEY AUTO-POPULATE + AVAILABILITY CHECK
═══════════════════════════════════════════════════════════════ */

(function initFieldKeyAutoPopulate() {
  // Wait for DOM to be ready
  function setup() {
    const modal = document.getElementById('field-modal');
    if (!modal) return;

    const labelInput = modal.querySelector('[name="label"]');
    const keyInput   = modal.querySelector('[name="field_key"]');
    if (!labelInput || !keyInput) return;

    let _manuallyEdited = false;
    let _debounceTimer  = null;

    function slugify(str) {
      return str.toLowerCase()
        .replace(/[^a-z0-9\s_]/g, '')
        .trim()
        .replace(/\s+/g, '_');
    }

    function checkAvailability(key) {
      const statusEl = document.getElementById('field-key-status');
      if (!statusEl || !key) { if (statusEl) statusEl.style.display = 'none'; return; }
      const excludeId = _editFieldId || '';
      const url = `/settings/form-fields/check-key?key=${encodeURIComponent(key)}${excludeId ? '&exclude_id='+excludeId : ''}`;
      fetch(url).then(r => r.json()).then(d => {
        statusEl.style.display = '';
        if (d.available) {
          statusEl.textContent = '✓ field_key is available';
          statusEl.style.color = 'var(--success, #4caf50)';
        } else {
          statusEl.textContent = d.retired
            ? `✗ field_key belongs to a retired field: "${d.conflict || ''}"`
            : `✗ A different field uses this field_key: "${d.conflict || 'a different field'}"`;
          statusEl.style.color = 'var(--danger, #f44336)';
        }
      }).catch(() => {});
    }

    labelInput.addEventListener('input', function() {
      if (!_manuallyEdited && !_editFieldId) {
        const generated = slugify(labelInput.value);
        keyInput.value = generated;
        clearTimeout(_debounceTimer);
        _debounceTimer = setTimeout(() => checkAvailability(generated), 300);
      }
    });

    keyInput.addEventListener('input', function() {
      _manuallyEdited = true;
      clearTimeout(_debounceTimer);
      _debounceTimer = setTimeout(() => checkAvailability(keyInput.value), 300);
    });

    // Reset manuallyEdited when modal opens fresh (new field)
    const origOpen = window.openFieldModal;
    window.openFieldModal = function(fid, sectionId) {
      _manuallyEdited = !!fid;  // editing = already has key, don't auto-fill
      const statusEl = document.getElementById('field-key-status');
      if (statusEl) statusEl.style.display = 'none';
      if (origOpen) origOpen(fid, sectionId);
      // If editing, check current key availability after modal loads
      if (fid) {
        setTimeout(() => checkAvailability(keyInput.value), 500);
      }
    };
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', setup);
  } else {
    setup();
  }
})();


/* ═══════════════════════════════════════════════════════════════
   AI DOCUMENT EXTRACTION
═══════════════════════════════════════════════════════════════ */

function openAiExtract() {
  const modal = document.getElementById('ai-extract-modal');
  if (!modal) return;
  resetAiExtract();
  // Load attachments for dropdown
  if (SHOW_ID) {
    fetch(`/shows/${SHOW_ID}/attachments`).then(r => r.json()).then(attachments => {
      const sel = document.getElementById('ai-attachment-select');
      if (!sel) return;
      sel.innerHTML = '<option value="">— Select attachment —</option>';
      (Array.isArray(attachments) ? attachments : []).forEach(a => {
        if (a.mime_type === 'application/pdf' || a.filename.toLowerCase().endsWith('.pdf') ||
            a.mime_type === 'text/plain' || a.filename.toLowerCase().endsWith('.txt')) {
          const opt = document.createElement('option');
          opt.value = a.id;
          opt.textContent = a.filename;
          sel.appendChild(opt);
        }
      });
    }).catch(() => {});
  }
  modal.style.display = '';
}

function closeAiExtract() {
  const modal = document.getElementById('ai-extract-modal');
  if (modal) modal.style.display = 'none';
}

function resetAiExtract() {
  document.getElementById('ai-upload-section').style.display = '';
  document.getElementById('ai-results-section').style.display = 'none';
  const fileInput = document.getElementById('ai-file-input');
  if (fileInput) fileInput.value = '';
  const sel = document.getElementById('ai-attachment-select');
  if (sel) sel.value = '';
  const msg = document.getElementById('ai-upload-msg');
  if (msg) { msg.style.display = 'none'; msg.textContent = ''; }
  const log = document.getElementById('ai-progress-log');
  if (log) { log.style.display = 'none'; log.innerHTML = ''; }
  _aiDino.stop();
}

// ── AI modal Dino game ────────────────────────────────────────────────────────
function aiDinoJump() { _aiDino.jump(); }

const _aiDino = (() => {
  const GROUND = 78;
  let canvas, ctx, raf = null;
  let dino, obstacles, frame, score, running, dead, speed;
  let _keyBound = false;

  function _reset() {
    dino = { x: 40, y: GROUND - 22, w: 18, h: 22, vy: 0, onGround: true };
    obstacles = []; frame = 0; score = 0; dead = false; speed = 3; running = false;
    if (raf) { cancelAnimationFrame(raf); raf = null; }
    _setMsg('Click or Space to play');
    _setScore('');
    if (ctx && canvas) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function _setMsg(t) {
    const el = document.getElementById('ai-dino-msg');
    if (el) { el.textContent = t; el.style.display = t ? 'block' : 'none'; }
  }
  function _setScore(t) {
    const el = document.getElementById('ai-dino-score');
    if (el) el.textContent = t;
  }

  function _loop() {
    if (!running || dead) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = 'rgba(245,127,32,0.3)';
    ctx.beginPath(); ctx.moveTo(0, GROUND); ctx.lineTo(canvas.width, GROUND); ctx.stroke();

    speed = 3 + score * 0.15;
    frame++;
    if (frame % Math.max(40, 80 - score * 3) === 0) {
      const h = 18 + Math.random() * 14;
      obstacles.push({ x: canvas.width + 20, y: GROUND - h, w: 12, h });
    }

    dino.vy += 0.55; dino.y += dino.vy;
    if (dino.y >= GROUND - dino.h) { dino.y = GROUND - dino.h; dino.vy = 0; dino.onGround = true; }

    ctx.fillStyle = '#F57F20';
    ctx.fillRect(dino.x, dino.y, dino.w, dino.h);
    ctx.fillRect(dino.x + 4, dino.y - 8, 14, 10);
    ctx.fillStyle = '#000';
    ctx.fillRect(dino.x + 14, dino.y - 7, 3, 3);

    ctx.fillStyle = 'rgba(245,127,32,0.7)';
    for (let i = obstacles.length - 1; i >= 0; i--) {
      const o = obstacles[i];
      o.x -= speed;
      ctx.fillRect(o.x, o.y, o.w, o.h);
      if (o.x + o.w < 0) { obstacles.splice(i, 1); score++; _setScore(`Score: ${score}`); }
      if (dino.x + 3 < o.x + o.w && dino.x + dino.w - 3 > o.x &&
          dino.y + 3 < o.y + o.h && dino.y + dino.h - 3 > o.y) {
        dead = true; running = false;
        ctx.fillStyle = 'rgba(239,68,68,0.15)'; ctx.fillRect(0, 0, canvas.width, canvas.height);
        _setMsg('Click to try again');
        return;
      }
    }

    ctx.fillStyle = 'var(--text-dim,#888)'; ctx.font = '11px monospace';
    ctx.fillText(score, canvas.width - 36, 14);
    raf = requestAnimationFrame(_loop);
  }

  return {
    start() {
      canvas = document.getElementById('ai-dino-canvas');
      ctx = canvas ? canvas.getContext('2d') : null;
      if (!canvas) return;
      if (!_keyBound) {
        const c = document.getElementById('ai-dino-container');
        if (c) c.addEventListener('keydown', e => { if (e.key === ' ' || e.key === 'ArrowUp') { e.preventDefault(); this.jump(); } });
        _keyBound = true;
      }
      _reset();
      const section = document.getElementById('ai-game-section');
      if (section) section.style.display = '';
      // auto-start after a brief moment so user sees the canvas
      setTimeout(() => { running = true; _setMsg(''); _loop(); }, 400);
    },
    stop() {
      running = false;
      if (raf) { cancelAnimationFrame(raf); raf = null; }
      const section = document.getElementById('ai-game-section');
      if (section) section.style.display = 'none';
    },
    jump() {
      if (!canvas) return;
      if (dead) { _reset(); return; }
      if (!running) {
        running = true; _setMsg(''); _loop(); return;
      }
      if (dino.onGround) { dino.vy = -9; dino.onGround = false; }
    }
  };
})();

async function runAiExtract() {
  const fileInput = document.getElementById('ai-file-input');
  const attachSel = document.getElementById('ai-attachment-select');
  const msgEl     = document.getElementById('ai-upload-msg');
  const logEl     = document.getElementById('ai-progress-log');

  const hasFile   = fileInput && fileInput.files && fileInput.files.length > 0;
  const attachId  = attachSel ? attachSel.value : '';

  if (!hasFile && !attachId) {
    msgEl.style.display = '';
    msgEl.textContent = 'Upload a file or select an attached file.';
    msgEl.style.color = 'var(--danger, #f44336)';
    return;
  }

  // Progress log helpers
  const _start = Date.now();
  function _elapsed() {
    return '[' + String(Math.floor((Date.now() - _start) / 1000)).padStart(3) + 's]';
  }
  function _log(msg, color) {
    if (!logEl) return;
    logEl.style.display = '';
    const line = document.createElement('div');
    line.style.color = color || '';
    line.textContent = _elapsed() + ' ' + msg;
    logEl.appendChild(line);
    logEl.scrollTop = logEl.scrollHeight;
  }

  const btn = document.querySelector('#ai-upload-section .btn-primary');
  if (btn) { btn.disabled = true; btn.textContent = 'Extracting…'; }

  msgEl.style.display = 'none';
  if (logEl) { logEl.style.display = ''; logEl.innerHTML = ''; }
  _aiDino.start();

  const fname = hasFile ? fileInput.files[0].name : ('attachment #' + attachId);
  _log('Reading document: ' + fname);

  const formData = new FormData();
  if (hasFile) {
    formData.append('document', fileInput.files[0]);
  } else {
    formData.append('attachment_id', attachId);
  }

  function _resetBtn() {
    if (btn) { btn.disabled = false; btn.textContent = 'Extract Fields'; }
  }

  // Animated "waiting" line while fetch is in-flight
  let _waitLine = null;
  let _waitDots = 0;
  const _waitTimer = setInterval(() => {
    if (!_waitLine) {
      _waitLine = document.createElement('div');
      logEl.appendChild(_waitLine);
    }
    _waitDots = (_waitDots % 3) + 1;
    _waitLine.textContent = _elapsed() + ' AI model is processing' + '.'.repeat(_waitDots);
    logEl.scrollTop = logEl.scrollHeight;
  }, 800);

  try {
    _log('Sending to AI…');
    const resp = await fetch(`/shows/${SHOW_ID}/ai-extract`, {
      method: 'POST',
      body: formData,
    });
    let data = await resp.json().catch(() => ({success: false, error: 'Unexpected server response (HTTP ' + resp.status + ').'}));
    // 3.55.0: the model call is a queued job run by a server whose own
    // Ollama answers — poll it until it finishes.
    if (data.success && data.queued && data.job_id) {
      _log('Queued — waiting for an AI server…');
      data = await _aiWaitJob(data.job_id, _log);
    }
    clearInterval(_waitTimer);
    if (_waitLine) _waitLine.remove();
    _resetBtn();

    if (!data.success) {
      _log('Error: ' + (data.error || 'Unknown error'), 'var(--red, #f44336)');
      return;
    }

    const n = Object.keys(data.suggestions || {}).length;
    _log(`Done — ${n} field${n !== 1 ? 's' : ''} found in ${data.model}`, 'var(--green, #22c55e)');
    setTimeout(() => _showAiSuggestions(data), 600);
  } catch(e) {
    clearInterval(_waitTimer);
    if (_waitLine) _waitLine.remove();
    _resetBtn();
    _log('Network error: ' + e.message, 'var(--red, #f44336)');
  }
}

// Poll a queued AI job (/api/ai/jobs/<id>) until it is done; resolves to the
// shape the old synchronous call returned ({success, suggestions, model…}).
async function _aiWaitJob(jobId, log) {
  let lastStage = '';
  const t0 = Date.now();
  while (Date.now() - t0 < 6 * 60 * 1000) {
    await new Promise(r => setTimeout(r, 1000));
    let j;
    try {
      const r = await fetch(`/api/ai/jobs/${encodeURIComponent(jobId)}`, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
      if (r.status === 404) return {success: false, error: 'The AI job is not available at this time.'};
      j = await r.json();
    } catch (e) { continue; }          // a blip — keep waiting
    if (j.stage && j.stage !== lastStage) { lastStage = j.stage; if (log) log(j.stage); }
    if (j.status === 'done' && j.result) return Object.assign({success: true}, j.result);
    if (['error', 'cancelled', 'interrupted'].includes(j.status)) return {success: false, error: j.message || 'The AI job was not successful.'};
  }
  try { await fetch(`/api/ai/jobs/${encodeURIComponent(jobId)}/cancel`, {method: 'POST', headers: {'X-Requested-With': 'XMLHttpRequest'}}); } catch (e) {}
  return {success: false, error: 'The AI model did not reply in the permitted time.'};
}

function _showAiSuggestions(data) {
  _aiDino.stop();
  document.getElementById('ai-upload-section').style.display = 'none';
  document.getElementById('ai-results-section').style.display = '';

  const header = document.getElementById('ai-results-header');
  const list   = document.getElementById('ai-suggestions-list');
  const applyBtn = document.getElementById('ai-apply-btn');

  const count = Object.keys(data.suggestions || {}).length;
  header.textContent = `Document: ${data.document}  ·  Model: ${data.model}  ·  ${count} field${count !== 1 ? 's' : ''} found`;

  if (!count) {
    list.innerHTML = '<p style="font-size:13px;color:var(--text-dim)">The AI found no fields in this file. Make sure that the fields have AI hints in Settings → Form Fields.</p>';
    if (applyBtn) applyBtn.disabled = true;
    return;
  }

  if (applyBtn) applyBtn.disabled = false;

  list.innerHTML = Object.entries(data.suggestions).map(([key, s]) => `
    <div style="display:flex;align-items:flex-start;gap:10px;padding:8px 0;border-bottom:1px solid var(--border)">
      <input type="checkbox" class="ai-suggestion-check" data-key="${_esc(key)}" data-value="${_esc(s.value)}" checked style="margin-top:3px;flex-shrink:0">
      <div style="flex:1;min-width:0">
        <div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:var(--text-dim)">${_esc(s.label)}</div>
        <div style="font-size:13px;margin-top:2px;word-break:break-word">${_esc(s.value)}</div>
      </div>
    </div>
  `).join('');
}

async function applyAiSuggestions() {
  const checks = document.querySelectorAll('.ai-suggestion-check:checked');
  if (!checks.length) { alert('Select one or more fields.'); return; }

  const applyBtn = document.getElementById('ai-apply-btn');
  if (applyBtn) applyBtn.disabled = true;

  // Build payload: {field_key: value, ...}
  const payload = {};
  checks.forEach(cb => { payload[cb.dataset.key] = cb.dataset.value; });

  try {
    const resp = await fetch(`/shows/${SHOW_ID}/save/advance`, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    const d = await resp.json();
    if (d.success) {
      // Update fields in the UI
      Object.entries(payload).forEach(([key, value]) => {
        const fieldEl = document.querySelector(`#advance-form .adv-field[data-key="${CSS.escape(key)}"]`);
        if (fieldEl) _advPut(fieldEl, key, value);
      });
      evaluateAllConditionals();
      _syncScheduleMirrors();
      closeAiExtract();
      if (typeof syncAdvanceSectionVisibility === 'function') syncAdvanceSectionVisibility();
      const statusEl = document.getElementById('save-status');
      if (statusEl) {
        const count = Object.keys(payload).length;
        statusEl.textContent = `AI applied ${count} field${count !== 1 ? 's' : ''}`;
        setTimeout(() => { if (statusEl.textContent.startsWith('AI')) statusEl.textContent = ''; }, 3000);
      }
    } else {
      alert('Cannot apply: ' + (d.error || 'Unknown error'));
      if (applyBtn) applyBtn.disabled = false;
    }
  } catch(e) {
    alert('Network error: ' + e.message);
    if (applyBtn) applyBtn.disabled = false;
  }
}

function markAdvanceRead() {
  if (!SHOW_ID) return;
  fetch(`/shows/${SHOW_ID}/read`, {method:'POST'}).catch(() => {});
}

async function loadReadReceipts() {
  if (!SHOW_ID) return;
  const container = document.getElementById('read-receipts-list');
  if (!container) return;
  try {
    const resp = await fetch(`/shows/${SHOW_ID}/reads`);
    const reads = await resp.json();
    if (!reads.length) {
      container.innerHTML = '<span class="text-dim" style="font-size:12px">No person opened the Advance Sheet at this time.</span>';
      return;
    }
    container.innerHTML = reads.map(r => {
      const color = _userColor(r.author);
      const time  = fmtDate(r.read_at);
      return `<span class="read-receipt-chip"
                    style="border-color:${color}33;background:${color}11"
                    title="${_esc(r.author)} · v${r.version_read} · ${time}">
        <span class="read-receipt-avatar" style="background:${color}">${_esc(r.initials || '')}</span>
        ${_esc(r.author.split(' ')[0])} <span class="read-version">v${r.version_read}</span>
      </span>`;
    }).join('');
  } catch(_) {}
}

/* ── Per-day labor info (covering PM + day notes, show_labor_days) ──────────
   Shared by the show staffing tab and the Labor Scheduler so the fetch /
   dropdown / save / re-date-move logic exists exactly once. */
window.LaborDays = {
  _pmNames: null,
  _pmContacts: null,   // [{name, title, phone, email}] — same pool (3.35.0)
  _pmLoading: null,

  /* Contact names eligible as a covering "PM for the day" — same pool the
     show's PRODUCTION MANAGER advance field draws from. Cached per page. */
  async pmNames() {
    if (this._pmNames) return this._pmNames;
    if (!this._pmLoading) {
      this._pmLoading = (async () => {
        try {
          const j = await (await fetch('/api/production-managers')).json();
          this._pmContacts = Array.isArray(j.contacts) ? j.contacts : [];
          this._pmNames = j.names || [];
        } catch (e) { this._pmNames = []; this._pmContacts = []; }
        this._pmLoading = null;
        return this._pmNames;
      })();
    }
    return this._pmLoading;
  },

  /* Contact details for a pool name (case/space-insensitive), or null —
     a name outside the pool has none client-side; the server's PM cards
     (_pm_contacts_many) resolve against every contact. */
  contactFor(name) {
    const k = _collapseWs(name).toLowerCase();
    if (!k) return null;
    return (this._pmContacts || []).find(c =>
      _collapseWs(c.name).toLowerCase() === k) || null;
  },

  /* Link targets for a contact's phone / email — '' when the value isn't
     dialable / an address (it then prints unlinked). Mirrors app.py's
     tel_href / mailto_href Jinja filters (_link_text, _TEL_RUN_RE,
     _MAILTO_RE) — keep the two in step: the same text gives the same link
     on both sides. The phone dials its FIRST number (first run of digits +
     separators with 3+ digits: no extension, no second number; a '/' joins
     only a prefix under 7 digits; 3–15 digits), and both regexes are linear
     (no backtracking) on any input. Spaces are spelled out, never \s
     (Python's and JS's \s differ). */
  // Controls / BOM → spaces, then trimmed; null when over `max` code points
  // (what Python's len() counts; .length counts UTF-16 units).
  _linkText(v, max) {
    const s = String(v || '').replace(/[\x00-\x1f\x7f-\x9f\ufeff]/g, ' ').trim();
    return s.length <= max || (s.length <= 2 * max && [...s].length <= max) ? s : null;
  },
  telHref(phone) {
    const s = this._linkText(phone, 100) || '';
    const runs = s.match(/(?:\+ ?)?\(?[0-9](?:[0-9().\-\u00b7\u2010-\u2015\u2212\uff0d \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]|\/(?=[0-9]))*/g) || [];
    for (const run of runs) {
      let digits = '';
      for (const part of run.split('/')) {
        if (digits.length >= 7) break;
        digits += part.replace(/[^0-9]/g, '');
      }
      if (digits.length >= 3) {
        return digits.length > 15 ? '' : 'tel:' + (run.charAt(0) === '+' ? '+' : '') + digits;
      }
    }
    return '';
  },
  mailtoHref(email) {
    const s = this._linkText(email, 254);
    // No ? & = % / # in the address: they would add headers (?bcc=…) to the link.
    if (!s || !/^[^@<>"'(),;:\\?&=%\/# \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+@[^@<>"'(),;:\\?&=%\/# \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+\.[^@<>"'(),;:\\?&=%\/# \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/.test(s)) return '';
    return 'mailto:' + s;
  },

  /* Render a PM card ({name, title, phone, email, is_cover}) into `el` as
     the .pmc-* contact line — DOM + textContent only. The Jinja twin is
     show.html's pm_contact_line macro. */
  contactInto(el, card, emptyText) {
    if (!el) return;
    el.textContent = '';
    const add = (tag, cls, text, href) => {
      const n = document.createElement(tag);
      n.className = cls;
      n.textContent = text;
      if (href) n.href = href;
      el.appendChild(n);
    };
    if (!card || !card.name) { add('span', 'pmc-none', emptyText || 'No production manager set'); return; }
    add('span', 'pmc-name', card.name);
    if (card.title) add('span', 'pmc-title', card.title);
    if (card.phone) { const h = this.telHref(card.phone); add(h ? 'a' : 'span', 'pmc-phone', card.phone, h); }
    if (card.email) { const h = this.mailtoHref(card.email); add(h ? 'a' : 'span', 'pmc-email', card.email, h); }
    if (card.is_cover) add('span', 'pmc-cover', 'covering');
  },

  /* Fill a <select> with the PM pool. Blank option = use the show's main PM
     (`blankLabel` overrides its text, e.g. "— Show PM (Jane Doe) —").
     A saved name no longer in the pool stays visible as a ghost option. */
  buildPmSelect(selectEl, selected, blankLabel) {
    if (!selectEl) return;
    selectEl.innerHTML = '';
    const def = document.createElement('option');
    def.value = '';
    def.textContent = blankLabel || '— Show PM —';
    selectEl.appendChild(def);
    (this._pmNames || []).forEach(name => {
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      if (name === selected) opt.selected = true;
      selectEl.appendChild(opt);
    });
    if (selected && selectEl.value !== selected) {
      const ghost = document.createElement('option');
      ghost.value = selected;
      ghost.textContent = selected;
      ghost.selected = true;
      selectEl.appendChild(ghost);
    }
  },

  /* Partial upsert of one day's covering PM / notes. Returns the parsed JSON
     response ({success: true, day}), or {success: false, error} on failure —
     error = the server's message when it sent one (e.g. the per-show day
     cap), else ''. A day left with no PM and no notes is deleted
     server-side. */
  async save(showId, workDate, payload) {
    if (!showId || !workDate) return {success: false, error: ''};
    try {
      const r = await fetch(`/shows/${showId}/labor-days`, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(Object.assign({ work_date: workDate }, payload)),
      });
      const d = await r.json().catch(() => null);
      if (r.ok && d) return d;
      return {success: false, error: (d && typeof d.error === 'string' && d.error) || ''};
    } catch (e) { return {success: false, error: ''}; }
  },

  /* When a day-block is re-dated, its PM / notes travel with it — but never
     over what the new day holds: only a blank Day PM is filled, notes are
     added after the notes there. The old day is cleared only when the new one
     is saved and every line moved (`allMoved`). pm / notes = what the block
     shows. → {ok, note, day}: ok false =
     nothing moved, note = text for the user or '', day = what the new day holds. */
  async move(showId, oldDate, newDate, pm, notes, allMoved = true, save = (d, p) => this.save(showId, d, p)) {
    let days;
    try {
      const r = await fetch(`/shows/${showId}/labor-days`);
      days = (await r.json()).days;
      if (!r.ok || !days) throw new Error(String(r.status));
    } catch (e) {
      return {ok: false, note: 'The app could not read the Day PM and the day notes. They did not move.'};
    }
    let day = days[newDate] || {};
    if (!pm && !notes) return {ok: true, note: '', day};
    if (!newDate) return {ok: false, note: 'The Day PM and the day notes stay on ' + oldDate + '.'};
    const add = {}, had = day.day_notes || '';
    if (pm && !day.cover_pm) add.cover_pm = pm;
    if (notes && !` · ${had} · `.includes(` · ${notes} · `)) add.day_notes = had ? `${had} · ${notes}` : notes;
    if ((add.day_notes || '').length > 2000) return {ok: false, note: 'The day notes are too long to put together. They did not move.'};
    if (Object.keys(add).length) {
      const res = await save(newDate, add);
      if (!res.success) return {ok: false, note: res.error || 'The Day PM and the day notes did not move.'};
      day = Object.assign({}, day, add);
    }
    if (oldDate && allMoved) await save(oldDate, { cover_pm: '', day_notes: '' });
    return {ok: true, day, note: pm && day.cover_pm !== pm ? `${newDate} keeps its Day PM (${day.cover_pm}), not ${pm}.` : ''};
  },
};

/* ── Live password-rule checklist ─────────────────────────────────────────────
   Wires a <ul class="pw-rules"> (items carry data-rule="len|upper|punct|match")
   to a new-password + repeat input pair. Rules render red and flip green as
   each is satisfied. Mirrors the server's _validate_password() policy — keep
   the two in sync. Returns the update function; onChange(allOk) fires on every
   keystroke (use it to enable/disable the submit button). */
function pwRulesCheck(pw, confirm) {
  return {
    len:   pw.length >= 8,
    upper: /[A-Z]/.test(pw),
    punct: /[^A-Za-z0-9\s]/.test(pw),
    match: pw.length > 0 && pw === confirm,
  };
}

function pwRulesBind(newId, confirmId, rulesId, onChange) {
  const pwEl  = document.getElementById(newId);
  const cfEl  = document.getElementById(confirmId);
  const list  = document.getElementById(rulesId);
  if (!pwEl || !cfEl || !list) return null;
  function update() {
    const res = pwRulesCheck(pwEl.value, cfEl.value);
    let all = true;
    list.querySelectorAll('li[data-rule]').forEach(li => {
      const ok = !!res[li.dataset.rule];
      li.classList.toggle('ok', ok);
      if (!ok) all = false;
    });
    if (onChange) onChange(all);
    return all;
  }
  pwEl.addEventListener('input', update);
  cfEl.addEventListener('input', update);
  update();
  return update;
}

/* The unit <select> of an Add Asset dialog, from an availability answer. */
function fillUnitPicker(rowId, selId, av) {
  const unitRow = document.getElementById(rowId);
  const unitSel = document.getElementById(selId);
  if (!unitRow || !unitSel) return;
  if (!av || !av.allow_unit_selection || !Array.isArray(av.units) || av.units.length === 0) {
    unitRow.style.display = 'none';
    unitSel.innerHTML = '<option value="">Any available unit (from pool)</option>';
    return;
  }
  let html = '<option value="">Any available unit (from pool)</option>';
  av.units.forEach(u => {
    const label = u.barcode ? `${u.barcode} (#${u.id})` : `#${u.id}`;
    let suffix = '';
    let disabled = '';
    if (u.in_maintenance) { suffix = ' — in maintenance'; disabled = ' disabled'; }
    else if (u.booked) {
      const b = (u.bookings && u.bookings[0]) || {};
      suffix = ` — booked${b.show_name ? ' for ' + b.show_name : ''}`;
      disabled = ' disabled';
    } else { suffix = ' — available'; }
    // Barcodes and show names are user text: escape them (Chromium's
    // customizable <select> keeps <img> etc. inside an <option>).
    html += `<option value="${Number(u.id)}"${disabled}>${_esc(label + suffix)}</option>`;
  });
  unitSel.innerHTML = html;
  unitSel.value = '';
  unitRow.style.display = '';
}

/* Change Password on Settings → My Account and the viewer's account page.
   Each page binds its own rule list (_acctPwRulesUpdate). */
async function changePassword() {
  const current = document.getElementById('pw-current').value;
  const newpw   = document.getElementById('pw-new').value;
  const msg     = document.getElementById('pw-msg');
  if (!current) { showMsg(msg,'Enter your current password.','error'); return; }
  const resp = await fetch('/account/change_password', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({current_password:current, new_password:newpw})
  });
  const data = await resp.json();
  showMsg(msg, data.success ? 'The password is changed.' : data.error,
          data.success ? 'success' : 'error');
  if (data.success) {
    ['pw-current','pw-new','pw-confirm'].forEach(id => document.getElementById(id).value = '');
    if (_acctPwRulesUpdate) _acctPwRulesUpdate();
  }
}

/* ── Hover preloading ─────────────────────────────────────────────────────────
   Chromium browsers handle this natively via the <script type="speculationrules">
   block in base.html (prefetch on hover, "moderate" eagerness). This section
   adds the two pieces the declarative rules can't provide:

   1. A staleness guard. A prefetched page can sit in the browser's prefetch
      cache for up to ~5 minutes before the user clicks. The advance tab
      self-heals (its first sync poll silently merges the freshest field
      values), but the schedule/postnotes tabs and list pages would render the
      old HTML with no warning — worse, the "another user saved" baseline
      would seed from the *current* server state and mask any save that
      happened while the page sat in cache. So: when this document was served
      from the prefetch cache (deliveryType 'navigational-prefetch'), measure
      its true age by comparing the render stamp baked into the page
      (window.__PAGE_RENDERED_AT, server clock — see base.html) against the
      Date header of a fresh HEAD request to the same server. Same clock on
      both sides, so client clock skew can't cause false reloads. If the HTML
      is older than 30 s, reload once for fresh state. Chrome re-anchors
      performance.timeOrigin at activation for prefetched documents, so local
      timing APIs cannot detect the parked time — the server clock can.

   2. A hover-triggered <link rel="prefetch"> fallback wherever the native
      rules can't act: browsers without Speculation Rules (Firefox), and —
      critically — Chromium on a plain-HTTP origin. Chrome only honors
      speculationrules in a secure context (HTTPS or localhost), so LAN
      access via http://10.x.x.x gets the classic prefetch path instead,
      which has no secure-context requirement. Chrome serves a link-prefetched
      page from cache without revalidation for its first use within 5 min
      (deliveryType 'cache'), so the staleness guard covers both mechanisms.
      Safari supports neither. There, a fetch() with the same "Purpose:
      prefetch" header fills the HTTP cache when a finger or the pointer
      reaches a link. Whether Safari then uses that copy for the page is its
      own decision, so the next page checks: after three copies that were not
      used, this browser stops asking (localStorage 'pf.unused').

   The exclusion list mirrors the speculationrules block in base.html — keep
   the two in sync. */
(function _initHoverPrefetch() {
  // 1. Staleness guard for prefetch-served documents.
  try {
    const nav = performance.getEntriesByType('navigation')[0];
    // 'navigational-prefetch' = speculation rules; 'cache' = HTTP cache with
    // no revalidation, which for our never-cacheable HTML only happens when a
    // link-prefetch is being reused. Only ordinary navigations — history
    // back/forward is SUPPOSED to show the page as you left it.
    const fromPrefetch = nav && nav.type === 'navigate' &&
      (nav.deliveryType === 'navigational-prefetch' || nav.deliveryType === 'cache');
    if (fromPrefetch && window.__PAGE_RENDERED_AT &&
        sessionStorage.getItem('_prefetch_reloaded') !== location.href) {
      // Cheapest same-server round trip: HEAD on a static file, cache
      // bypassed. Only its Date response header is used.
      fetch('/static/favicon.svg', { method: 'HEAD', cache: 'no-store' }).then(r => {
        // Some server stacks emit a duplicated Date header ("…GMT, …GMT"),
        // which Date.parse rejects — extract the last well-formed HTTP date.
        const dates = (r.headers.get('Date') || '').match(/[A-Za-z]{3},[^,]*GMT/g);
        const servedAt = dates ? Date.parse(dates[dates.length - 1]) : NaN;
        if (servedAt && servedAt / 1000 - window.__PAGE_RENDERED_AT > 30) {
          // One-shot latch: the reload is a normal network navigation, but if
          // anything ever served THAT from cache too we must not loop.
          sessionStorage.setItem('_prefetch_reloaded', location.href);
          location.reload();
        }
      }).catch(() => { /* offline / gateway hiccup — keep the page we have */ });
    } else if (nav && !fromPrefetch) {
      sessionStorage.removeItem('_prefetch_reloaded');
    }
  } catch (_) { /* timing API unavailable — skip the guard */ }

  // 2. Hover-prefetch fallback where the native speculationrules block can't
  // act. Chrome reports supporting speculationrules even on insecure origins
  // where it will never fire them, so the secure-context check is essential —
  // without it, plain-HTTP LAN access gets no preloading at all.
  if (window.isSecureContext &&
      window.HTMLScriptElement && HTMLScriptElement.supports &&
      HTMLScriptElement.supports('speculationrules')) return;
  const probe = document.createElement('link');
  const byLink = !!(probe.relList && probe.relList.supports && probe.relList.supports('prefetch'));
  let unused = 0;
  if (!byLink) {
    try {
      unused = Number(localStorage.getItem('pf.unused')) || 0;
      const last = JSON.parse(sessionStorage.getItem('pf.last') || 'null');
      sessionStorage.removeItem('pf.last');
      const nav = performance.getEntriesByType('navigation')[0];
      if (last && nav && nav.type === 'navigate' && last.u === location.href.split('#')[0] &&
          Date.now() - last.t < 25000) {
        const used = nav.transferSize === 0 && nav.decodedBodySize > 0;
        unused = used ? 0 : unused + 1;
        localStorage.setItem('pf.unused', unused);
      }
    } catch (_) { return; }
    if (unused >= 3) return;
  }

  // Mirrors the href_matches exclusions in base.html's speculationrules block.
  const EXCLUDE = [
    /^\/logout$/, /^\/login/, /^\/static\//, /^\/api\//,
    /\/export(\/|$)/, /\.pdf$/, /\/pdf$/, /\/download(\/|$)/,
  ];
  // url → [time, its <link>]. The server marks a copy fresh for 30 s
  // (_prefetch_cache_window), so a later hover loads it again.
  const PREFETCH_FRESH_MS = 30500;
  const prefetched = new Map();
  const isFresh = (u) => prefetched.has(u) && Date.now() - prefetched.get(u)[0] < PREFETCH_FRESH_MS;
  let hoverTimer = null;

  document.addEventListener('pointerover', (e) => {
    if (!e.target || !e.target.closest) return;
    const a = e.target.closest('a[href]');
    if (!a || a.hasAttribute('download') || a.classList.contains('no-prefetch')) return;
    if (a.target && a.target !== '_self') return;
    let url;
    try { url = new URL(a.href, location.href); } catch (_) { return; }
    if (url.origin !== location.origin) return;
    url.hash = '';
    if (isFresh(url.href) || EXCLUDE.some(re => re.test(url.pathname))) return;
    clearTimeout(hoverTimer);
    // Short dwell so sweeping the cursor across the sidebar doesn't fire a
    // server-rendered page request per link.
    hoverTimer = setTimeout(() => {
      if (isFresh(url.href)) return;
      if (!byLink) {
        prefetched.set(url.href, [Date.now(), null]);
        try { sessionStorage.setItem('pf.last', JSON.stringify({ u: url.href, t: Date.now() })); } catch (_) {}
        fetch(url.href, { credentials: 'same-origin', headers: { Purpose: 'prefetch' } })
          .then(r => r.text()).catch(() => {});
        return;
      }
      const old = prefetched.get(url.href);
      if (old && old[1]) old[1].remove();
      const link = document.createElement('link');
      link.rel = 'prefetch';
      link.href = url.href;
      link.as = 'document';
      document.head.appendChild(link);
      prefetched.set(url.href, [Date.now(), link]);
    }, 80);
  }, { passive: true });

  // Also ends the wait when a finger that landed on a link starts to scroll.
  ['pointerout', 'pointercancel'].forEach(ev =>
    document.addEventListener(ev, () => clearTimeout(hoverTimer), { passive: true }));
})();

/* ═══════════════════════════════════════════════════════════════════
   SESSION EXPIRY WATCHDOG
   ═══════════════════════════════════════════════════════════════════
   Warns before the user gets kicked out of a session, instead of letting
   them keep typing into a dead one. Two independent clocks are tracked and
   the SOONER one drives the banner:

   • App session (all deployments): server-side deadline from
     GET /api/session/status. This clock normally SLIDES — any request after
     the 5-minute role refresh rewrites expires_at — so it only ever runs low
     after a real gap in activity (laptop slept, tab left closed overnight).
     The "Stay signed in" button POSTs /api/session/extend for a fresh 12 h.

   • VPS gateway cookie (HTTPS/public access only): deadline from
     GET /__gate/status. This clock is a HARD 12 h from the emailed code —
     it cannot be extended, only re-verified. The button opens the gate's
     login form in a new tab; completing it there re-mints the cookie without
     losing anything in this tab (the next resync sees the new deadline and
     clears the warning). The endpoint only exists behind the gateway, so
     it's probed on https: origins only (plain-HTTP LAN skips it).

   Behavior: resync to the real server deadlines on load, on tab focus /
   visibility, and every 5 minutes; count down locally in between (so a tab
   left open keeps aging even with timers throttled — focus resync corrects
   any drift the moment the user comes back). Warning banner at 15, 10 and
   5 minutes (dismissing hides it until the next threshold), red under 60 s.
   At zero: verify against the server first (never trust a throttled local
   timer alone), then show "session ended" and auto-reload after a short
   grace countdown — the reload lands on the app login / email-code gate
   with a next= back to this page. The auto-reload can be cancelled so
   unsaved text can be copied out first.                                  */
(function _initSessionWatch() {
  // Logged-in pages only: .app-layout exists solely inside base.html's
  // {% if user %} branch. Login, public dashboards etc. get no watchdog.
  if (!document.querySelector('.app-layout')) return;

  const WARN_STEPS     = [15 * 60, 10 * 60, 5 * 60]; // thresholds, seconds
  const URGENT_AT      = 60;            // switch to red styling below this
  const RESYNC_MS      = 5 * 60 * 1000; // periodic server re-check
  const FOCUS_GAP_MS   = 30 * 1000;     // min gap between focus resyncs
  const RELOAD_GRACE_S = 20;            // countdown before the auto-reload

  let appDeadline  = null;  // epoch-ms the app session dies (null = untracked)
  let gateDeadline = null;  // epoch-ms the gateway cookie dies
  // Only HTTPS traffic can be behind the VPS gateway (LAN is plain HTTP by
  // design) — don't burn a guaranteed-404 probe on every LAN page load.
  let gateProbe    = (location.protocol === 'https:') ? 'unknown' : 'absent';
  let shownStep    = Infinity; // smallest threshold band already announced
  let dismissedAtStep = null;  // band the user dismissed with ×
  let dead         = false;    // terminal state (expiry confirmed)
  let lastSync     = 0;
  let lastVerify   = 0;
  let reloadTimer  = null;
  let toast        = null;

  /* ── Server resync ─────────────────────────────────────────────── */
  async function resync() {
    if (dead) return;
    lastSync = Date.now();
    // App session clock. The endpoint answers JSON logged-in or not; a 401
    // here means the GATEWAY bounced the poll (its cookie died first).
    try {
      const r = await fetch('/api/session/status', { cache: 'no-store' });
      if (r.status === 401) { markDead('gateway'); return; }
      if (r.ok) {
        const d = await r.json();
        if (!d.authenticated) { markDead('app'); return; }
        appDeadline = (d.seconds_remaining == null)
          ? null : Date.now() + d.seconds_remaining * 1000;
      }
    } catch (_) { /* offline blip — keep counting on the last known deadline */ }

    // Gateway clock (public HTTPS path only). 404 = no gateway on this
    // origin — remember that and stop probing for the life of the page.
    if (gateProbe !== 'absent') {
      try {
        const r = await fetch('/__gate/status', { cache: 'no-store' });
        if (r.ok) {
          const d = await r.json();
          gateProbe = 'present';
          if (!d.authenticated) { markDead('gateway'); return; }
          gateDeadline = Date.now() + d.seconds_remaining * 1000;
        } else if (r.status === 404) {
          gateProbe = 'absent';
          gateDeadline = null;
        }
      } catch (_) {
        // JSON parse / network failure on the very first probe → treat as
        // "no gateway" rather than guessing forever; keep a known one.
        if (gateProbe === 'unknown') gateProbe = 'absent';
      }
    }
  }

  function remainingSec() {
    const ds = [appDeadline, gateDeadline].filter(d => d != null);
    if (!ds.length) return null;
    return Math.round((Math.min(...ds) - Date.now()) / 1000);
  }

  function limitingClock() {
    if (gateDeadline != null &&
        (appDeadline == null || gateDeadline <= appDeadline)) return 'gateway';
    return 'app';
  }

  /* ── Local countdown ───────────────────────────────────────────── */
  function tick() {
    if (dead) return;
    const r = remainingSec();
    if (r == null) return;
    if (r <= 0) { verifyThenExpire(); return; }
    if (r > WARN_STEPS[0] + 5) {
      // Healthy again (extended / re-verified / resync corrected drift) —
      // reset so the 15-minute warning can fire fresh next time.
      shownStep = Infinity;
      dismissedAtStep = null;
      hideToast();
      return;
    }
    let band = Infinity;                       // smallest step r fits under
    for (const s of WARN_STEPS) if (r <= s) band = s;
    if (band < shownStep) { shownStep = band; dismissedAtStep = null; }
    if (dismissedAtStep === shownStep) { hideToast(); return; }
    showWarn(r);
  }

  // Never expire on the local clock alone (it may have been throttled in a
  // background tab) — confirm against the server, and don't reload a page
  // that's simply offline: the session may well have been extended by work
  // in another tab, and an offline reload would strand the user on a
  // browser error page with their unsaved text gone.
  async function verifyThenExpire() {
    if (dead || Date.now() - lastVerify < 15 * 1000) return;
    lastVerify = Date.now();
    await resync();
    if (dead) return;
    const r = remainingSec();
    if (r != null && r <= 0 && navigator.onLine !== false) {
      markDead(limitingClock());
    }
  }

  /* ── Terminal state ────────────────────────────────────────────── */
  function markDead(which) {
    if (dead) return;
    dead = true;
    // Stop the page's background pollers — they'd hammer a dead session.
    try { clearInterval(_syncInterval); } catch (_) {}
    try { clearInterval(_heartbeatInterval); } catch (_) {}
    try { clearInterval(_liveSyncInterval); } catch (_) {}
    try { clearInterval(_notifPollTimer); } catch (_) {}
    showDead(which);
    const reloadAt = Date.now() + RELOAD_GRACE_S * 1000;
    reloadTimer = setInterval(() => {
      const left = Math.ceil((reloadAt - Date.now()) / 1000);
      const el = document.getElementById('sw-reload-count');
      if (el) el.textContent = String(Math.max(0, left));
      if (left <= 0) {
        clearInterval(reloadTimer);
        reloadTimer = null;
        location.reload();   // lands on login / the gate, with next= back here
      }
    }, 500);
  }

  function cancelAutoReload() {
    if (reloadTimer) { clearInterval(reloadTimer); reloadTimer = null; }
    const msg = toast && toast.querySelector('[data-role="msg"]');
    if (msg) msg.innerHTML =
      'Auto-reload canceled. Copy the work that is not saved, then reload the page to sign in again.';
  }

  /* ── UI ────────────────────────────────────────────────────────── */
  function ensureToast() {
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'session-toast';
      toast.className = 'session-toast';
      document.body.appendChild(toast);
    }
    return toast;
  }

  function hideToast() {
    if (toast) toast.classList.remove('show', 'urgent');
  }

  function fmt(r) {
    if (r >= 3600) return Math.floor(r / 3600) + 'h ' + Math.round((r % 3600) / 60) + 'm';
    return Math.floor(r / 60) + ':' + String(r % 60).padStart(2, '0');
  }

  function showWarn(r) {
    const el = ensureToast();
    const limiting = limitingClock();
    const mode = 'warn-' + limiting;
    if (el._swMode !== mode) {
      el._swMode = mode;
      if (limiting === 'gateway') {
        el.innerHTML = `
          <div class="session-toast-icon">⏳</div>
          <div class="session-toast-body">
            <div class="session-toast-title">Secure access expiring</div>
            <div class="session-toast-msg" data-role="msg">Your email-code access ends in
              <b data-role="count"></b>. Save your work. You must get a new code to continue.</div>
          </div>
          <button type="button" class="session-toast-btn" data-role="act">Get new code</button>
          <button type="button" class="session-toast-x" data-role="dismiss" aria-label="Dismiss">×</button>`;
        el.querySelector('[data-role="act"]').addEventListener('click', () => {
          // Complete the email-code flow in a second tab; the shared cookie
          // is re-minted there, and the focus resync back on this tab sees
          // the fresh 12 h and clears the warning — nothing here is lost.
          window.open('/__gate/login?next=' +
            encodeURIComponent(location.pathname + location.search), '_blank');
        });
      } else {
        el.innerHTML = `
          <div class="session-toast-icon">⏳</div>
          <div class="session-toast-body">
            <div class="session-toast-title">Session expiring</div>
            <div class="session-toast-msg" data-role="msg">Your sign-in expires in
              <b data-role="count"></b>.</div>
          </div>
          <button type="button" class="session-toast-btn" data-role="act">Stay signed in</button>
          <button type="button" class="session-toast-x" data-role="dismiss" aria-label="Dismiss">×</button>`;
        el.querySelector('[data-role="act"]').addEventListener('click', extendApp);
      }
      el.querySelector('[data-role="dismiss"]').addEventListener('click', () => {
        dismissedAtStep = shownStep;   // quiet until the next threshold band
        hideToast();
      });
    }
    const count = el.querySelector('[data-role="count"]');
    if (count) count.textContent = fmt(r);
    el.classList.toggle('urgent', r <= URGENT_AT);
    el.classList.add('show');
  }

  function showDead(which) {
    const el = ensureToast();
    el._swMode = 'dead';
    const why = which === 'gateway'
      ? 'Your secure access (email code) expired.'
      : 'Your sign-in session ended.';
    el.innerHTML = `
      <div class="session-toast-icon">⛔</div>
      <div class="session-toast-body">
        <div class="session-toast-title">Session ended</div>
        <div class="session-toast-msg" data-role="msg">${why}
          The page reloads in <b id="sw-reload-count">${RELOAD_GRACE_S}</b>s. Then you can sign in again.</div>
      </div>
      <button type="button" class="session-toast-btn" data-role="act">Reload now</button>
      <button type="button" class="session-toast-x" data-role="dismiss"
              title="Stay on this page" aria-label="Cancel auto-reload">×</button>`;
    el.querySelector('[data-role="act"]').addEventListener('click', () => location.reload());
    el.querySelector('[data-role="dismiss"]').addEventListener('click', cancelAutoReload);
    el.classList.add('show', 'urgent');
  }

  async function extendApp(ev) {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const r = await fetch('/api/session/extend', { method: 'POST' });
      const d = await r.json();
      if (d.success) {
        appDeadline = Date.now() + d.seconds_remaining * 1000;
        shownStep = Infinity;
        dismissedAtStep = null;
        hideToast();
        if (typeof showSaveToast === 'function') showSaveToast('✓ Session extended');
        resync();   // pick up the authoritative server numbers
        return;
      }
    } catch (_) { /* fall through to re-enable */ }
    btn.disabled = false;
  }

  /* ── Wiring ────────────────────────────────────────────────────── */
  function maybeResync() {
    if (!dead && Date.now() - lastSync > FOCUS_GAP_MS) resync();
  }

  resync();
  setInterval(resync, RESYNC_MS);
  setInterval(tick, 1000);
  // The moment someone comes back to a left-open tab, re-check the real
  // deadlines — background-tab timer throttling makes the local countdown
  // advisory at best while the tab is hidden.
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) maybeResync();
  });
  window.addEventListener('focus', maybeResync);
})();

/* ── Sidebar search box (3.44.0) ─────────────────────────────────────
   base.html #nav-search. Typing (≥ 2 chars, 220 ms debounce) asks
   /api/search for the 8 best matches (show name / venue / Arts Group /
   PM — the cheap metadata search, never the content scan) and lists them
   in a popover under the box. '#word' searches that tag instead. ↑/↓ move,
   Enter opens the highlighted show (nothing highlighted → the Search page
   with the words filled in), Esc closes. "/" anywhere focuses the box.
   The popover lives on <body> (the mobile drawer's transform would make a
   fixed child relative to the drawer). Fetches are sequence-guarded and
   aborted, so a slow answer never overwrites a newer one.
   Extra result groups: a page may define window.NavSearchExtra(q, signal)
   → Promise<{groups: [{head, items: [{href, title, sub}]}]}>. It is asked
   alongside every plain-text search (never a '#tag' one), under the same
   sequence / abort guard, and its groups are listed after the shows. It
   may fail or be absent: the show results never depend on it. Items are
   built with textContent and only same-site paths are linked. */
(function _initNavSearch() {
  const input = document.getElementById('nav-search-q');
  const form = document.getElementById('nav-search');
  if (!input || !form) return;
  const LIMIT = 8;
  const pop = document.createElement('div');
  pop.className = 'nav-sr';
  pop.id = 'nav-search-results';
  pop.setAttribute('role', 'listbox');
  pop.setAttribute('aria-label', 'Search results');
  pop.hidden = true;
  document.body.appendChild(pop);
  let timer = null, seq = 0, ctrl = null, active = -1, lastQ = '';

  const isTag = q => /^#[A-Za-z]/.test(q);
  function searchUrl(q) {
    const p = new URLSearchParams();
    if (isTag(q)) q.split(/\s+/).filter(Boolean).forEach(t => p.append('tag', t));
    else p.set('q', q);
    return '/search?' + p.toString();
  }
  function links() { return Array.from(pop.querySelectorAll('a[role="option"]')); }
  function setActive(i) {
    const ls = links();
    ls.forEach((a, j) => a.classList.toggle('is-active', j === i));
    active = (i >= 0 && i < ls.length) ? i : -1;
    if (active >= 0) {
      input.setAttribute('aria-activedescendant', ls[active].id);
      ls[active].scrollIntoView({block: 'nearest'});
    } else input.removeAttribute('aria-activedescendant');
  }
  function place() {
    if (pop.hidden) return;
    const r = form.querySelector('.nav-search-box').getBoundingClientRect();
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const w = Math.min(360, vw - 16);
    pop.style.top = Math.round(r.bottom + 6) + 'px';
    pop.style.left = Math.round(Math.max(8, Math.min(r.left, vw - w - 8))) + 'px';
  }
  function show() { pop.hidden = false; input.setAttribute('aria-expanded', 'true'); place(); }
  function hide() {
    pop.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    setActive(-1);
  }
  function note(text, err) {
    pop.textContent = '';
    const n = document.createElement('div');
    n.className = 'nav-sr-note' + (err ? ' is-error' : '');
    n.textContent = text;
    pop.appendChild(n);
  }
  function allLink(q, total) {
    const a = document.createElement('a');
    a.className = 'nav-sr-all';
    a.href = searchUrl(q);
    a.id = 'nav-sr-all';
    a.setAttribute('role', 'option');
    const l = document.createElement('span');
    l.textContent = total > LIMIT ? `All ${total} results →` : 'Open in Search →';
    const r = document.createElement('span');
    r.textContent = 'filters, content, #tags';
    a.append(l, r);
    return a;
  }
  // The name with every typed word highlighted (textContent only).
  function nameInto(el, name, terms) {
    const lower = name.toLowerCase();
    const marks = [];
    terms.forEach(t => {
      let i = 0;
      while (t && (i = lower.indexOf(t, i)) >= 0) { marks.push([i, i + t.length]); i += t.length; }
    });
    marks.sort((a, b) => a[0] - b[0]);
    let pos = 0;
    marks.forEach(([s, e]) => {
      if (s < pos) return;
      if (s > pos) el.appendChild(document.createTextNode(name.slice(pos, s)));
      const m = document.createElement('mark');
      m.textContent = name.slice(s, e);
      el.appendChild(m);
      pos = e;
    });
    if (pos < name.length) el.appendChild(document.createTextNode(name.slice(pos)));
  }
  // window.NavSearchExtra's answer → [{head, items}] with only usable
  // items: a title and a same-site path ('/…', never '//…' or a backslash,
  // which browsers read as another host). At most 3 groups of 8.
  function extraGroups(extra) {
    const out = [];
    const groups = extra && Array.isArray(extra.groups) ? extra.groups : [];
    groups.slice(0, 3).forEach(g => {
      const items = (g && Array.isArray(g.items) ? g.items : []).filter(it =>
        it && typeof it.title === 'string' && it.title &&
        typeof it.href === 'string' && /^\/(?![\/\\])[^\\\u0000-\u001f]*$/.test(it.href)
      ).slice(0, LIMIT);
      if (items.length) out.push({head: typeof g.head === 'string' ? g.head : '', items});
    });
    return out;
  }
  function render(q, data, extra) {
    pop.textContent = '';
    const res = data.results || [];
    const terms = isTag(q) ? [] : q.toLowerCase().split(/\s+/).filter(Boolean);
    const groups = extraGroups(extra);
    if (!res.length) {
      // "No shows match" would be wrong above a group that did match.
      if (!groups.length) note(isTag(q) ? `No shows tagged ${q}.` : `No shows found for “${q}”.`);
    } else {
      const h = document.createElement('div');
      h.className = 'nav-sr-head';
      h.setAttribute('role', 'presentation');
      h.textContent = data.total > res.length ? `Top ${res.length} of ${data.total}` : `${res.length} show${res.length === 1 ? '' : 's'}`;
      pop.appendChild(h);
      res.forEach((r, i) => {
        const a = document.createElement('a');
        a.className = 'nav-sr-item' + (r.is_event ? ' is-event' : '') + (r.status === 'archived' ? ' is-archived' : '');
        a.href = r.url;
        a.id = 'nav-sr-' + i;
        a.setAttribute('role', 'option');
        const main = document.createElement('span');
        main.className = 'nav-sr-main';
        const nm = document.createElement('span');
        nm.className = 'nav-sr-name';
        nameInto(nm, r.name || '(untitled)', terms);
        nm.title = r.name || '';
        const meta = document.createElement('span');
        meta.className = 'nav-sr-meta';
        if (r.dates_label) {
          const d = document.createElement('span');
          d.className = 'mono';
          d.textContent = r.dates_label;
          meta.appendChild(d);
        }
        const rest = [r.venue, r.pm ? 'PM ' + r.pm : ''].filter(Boolean).join(' · ');
        if (rest) meta.appendChild(document.createTextNode((r.dates_label ? ' · ' : '') + rest));
        main.append(nm, meta);
        const why = (r.matched || []).find(m => m.type === 'meta');
        if (why) {
          const w = document.createElement('span');
          w.className = 'nav-sr-why';
          w.textContent = why.text;
          main.appendChild(w);
        }
        a.appendChild(main);
        const tags = document.createElement('span');
        tags.className = 'nav-sr-tags';
        const tag = (t, c) => { const s = document.createElement('span'); s.className = 'nav-sr-tag' + (c ? ' ' + c : ''); s.textContent = t; tags.appendChild(s); };
        if (r.is_event) tag('Event', 't-event');
        if (r.status === 'archived') tag('Archived');
        if (r.is_test) tag('Test');
        if (tags.childNodes.length) a.appendChild(tags);
        pop.appendChild(a);
      });
    }
    let n = 0;
    groups.forEach(g => {
      if (g.head) {
        const h = document.createElement('div');
        h.className = 'nav-sr-head';
        h.setAttribute('role', 'presentation');
        h.textContent = g.head;
        pop.appendChild(h);
      }
      g.items.forEach(it => {
        const a = document.createElement('a');
        a.className = 'nav-sr-item';
        a.href = it.href;
        a.id = 'nav-sr-x' + (n++);
        a.setAttribute('role', 'option');
        const main = document.createElement('span');
        main.className = 'nav-sr-main';
        const nm = document.createElement('span');
        nm.className = 'nav-sr-name';
        nameInto(nm, it.title, terms);
        nm.title = it.title;
        main.appendChild(nm);
        if (typeof it.sub === 'string' && it.sub) {
          const meta = document.createElement('span');
          meta.className = 'nav-sr-meta';
          meta.textContent = it.sub;
          main.appendChild(meta);
        }
        a.appendChild(main);
        pop.appendChild(a);
      });
    });
    pop.appendChild(allLink(q, data.total || 0));
    setActive(-1);
    show();
  }
  async function run(q) {
    const my = ++seq;
    if (ctrl) ctrl.abort();
    ctrl = typeof AbortController === 'function' ? new AbortController() : null;
    const p = new URLSearchParams({limit: String(LIMIT), status: 'all'});
    if (isTag(q)) q.split(/\s+/).filter(Boolean).forEach(t => p.append('tag', t));
    else p.set('q', q);
    const signal = ctrl ? ctrl.signal : undefined;
    // The optional provider is asked at the same time; it can only ever
    // resolve to its answer or to null (a throw, a rejection, an abort).
    const extraP = (!isTag(q) && typeof window.NavSearchExtra === 'function')
      ? Promise.resolve().then(() => window.NavSearchExtra(q, signal)).catch(() => null)
      : Promise.resolve(null);
    try {
      const r = await fetch('/api/search?' + p.toString(), {
        headers: {'X-Requested-With': 'XMLHttpRequest'}, credentials: 'same-origin',
        signal});
      const data = await r.json().catch(() => null);
      if (my !== seq || input.value.trim() !== q) return;
      if (!r.ok || !data || data.success === false) { note((data && data.error) || 'The search was not successful. Try again.', true); show(); return; }
      const extra = await extraP;
      if (my !== seq || input.value.trim() !== q) return;
      render(q, data, extra);
    } catch (e) {
      if (e && e.name === 'AbortError') return;
      if (my === seq) { note('The search was not successful. Try again.', true); show(); }
    }
  }
  input.addEventListener('input', () => {
    clearTimeout(timer);
    const q = input.value.trim().replace(/\s+/g, ' ');
    if (q.length < 2) { seq++; if (ctrl) ctrl.abort(); lastQ = ''; hide(); return; }
    if (q === lastQ && !pop.hidden) return;
    timer = setTimeout(() => { lastQ = q; run(q); }, 220);
  });
  input.addEventListener('focus', () => {
    if (input.value.trim().length >= 2 && pop.childNodes.length) show();
  });
  input.addEventListener('keydown', (e) => {
    const ls = links();
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (pop.hidden) { if (ls.length) show(); else return; }
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      setActive(active < 0 ? (step > 0 ? 0 : ls.length - 1) : (active + step + ls.length) % ls.length);
    } else if (e.key === 'Escape') {
      if (!pop.hidden) { e.preventDefault(); hide(); }
      else if (input.value) { e.preventDefault(); input.value = ''; lastQ = ''; }
      else input.blur();
    } else if (e.key === 'Enter' && active >= 0 && !pop.hidden && ls[active]) {
      e.preventDefault();
      window.location.href = ls[active].href;
    }
  });
  form.addEventListener('submit', (e) => {
    const q = input.value.trim().replace(/\s+/g, ' ');
    e.preventDefault();
    window.location.href = q ? searchUrl(q) : '/search';
  });
  document.addEventListener('pointerdown', (e) => {
    if (pop.hidden) return;
    const t = e.target;
    if (t instanceof Node && (pop.contains(t) || form.contains(t))) return;
    hide();
  }, true);
  pop.addEventListener('pointermove', (e) => {
    const a = e.target instanceof Element ? e.target.closest('a[role="option"]') : null;
    if (a) setActive(links().indexOf(a));
  });
  window.addEventListener('resize', place);
  window.addEventListener('scroll', (e) => { if (!(e.target instanceof Node && pop.contains(e.target))) place(); }, true);
  // "/" focuses the box (not while typing somewhere, nor when it's hidden —
  // the icon rail, or the closed phone drawer).
  document.addEventListener('keydown', (e) => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    const t = e.target;
    if (t instanceof Element && (t.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]'))) return;
    if (!input.offsetParent || document.documentElement.classList.contains('mobile-view')) return;
    e.preventDefault();
    input.focus();
    input.select();
  });
})();

// ── Tentative shows (3.79.0): "Confirm show" — show page + Settings → Shows.
// The server checks the gear on the show's dates once it counts; a shortage
// comes back as needs_override (asset approvers only), which we confirm once.
async function confirmTentativeShow(id, btn, done) {
  if (!confirm('Confirm this show?\n\nIt becomes a usual show. All users see it on the Shows board, ' +
               'Home and reports. Its labor requests go to the Labor Scheduler. Its gear uses ' +
               'inventory. You cannot undo this here.')) return;
  const send = async (override) => {
    const r = await fetch('/shows/' + id + '/tentative/confirm', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
      body: JSON.stringify(override ? {override_availability: true} : {}),
    });
    return r.json().catch(() => ({error: 'Not confirmed (' + r.status + ').'}));
  };
  if (btn) btn.disabled = true;
  try {
    let d = await send(false);
    if (!d.success && d.needs_override) {
      if (confirm((d.shortages || []).join('\n') + '\n\nConfirm the show and over-book this gear?')) {
        d = await send(true);
      } else { return; }
    }
    if (!d.success) { alert(d.error || 'Not confirmed.'); return; }
    if (typeof done === 'function') done(d); else location.reload();
  } catch (e) {
    alert('Not confirmed.');
  } finally {
    if (btn) btn.disabled = false;
  }
}
window.confirmTentativeShow = confirmTentativeShow;

// Follower schedule (3.79.0): "Detach" — the copy becomes this show's own.
async function detachScheduleFollow(id, btn) {
  if (!confirm('Detach this production schedule?\n\nIt keeps the rows that it has at this time. But it stops ' +
               'the copy from the other show. From this time on, you edit it here.')) return;
  if (btn) btn.disabled = true;
  try {
    const r = await fetch('/shows/' + id + '/schedule-follow/detach', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
      body: '{}',
    });
    const d = await r.json().catch(() => ({}));
    if (!d.success) { alert(d.error || 'Not detached.'); return; }
    location.reload();
  } catch (e) { alert('Not detached.'); }
  finally { if (btn) btn.disabled = false; }
}
window.detachScheduleFollow = detachScheduleFollow;

// Embedded editor (3.79.0, ?embed=1 inside another page's dialog): the
// parent page asks before it removes the frame, so a debounced save is
// never dropped. Resolves when nothing is left unsaved.
window.embedHasUnsaved = function () { return !!_isDirty; };
window.embedFlush = function () {
  if (!_isDirty) return Promise.resolve(true);
  return Promise.resolve(saveActive()).then(() => !_isDirty, () => false);
};

/* Who's Online, every page (3.89.0). Every signed-in page checks in so an
   admin can see who is where before pushing an update: on load, every 30 s
   while visible (60 s in a background tab), on a visibility change (at most
   every 10 s), and a close beacon on pagehide. Sends the path, the page
   title and the coarse activity STATE from _presenceActivity — no keys, no
   field contents, no query string (the server keeps only a show's ?tab=).
   The ping never slides the session (server side). Not in embedded frames:
   the page around them already checks in. */
(function _initPresence() {
  if (!document.querySelector('.app-layout')) return;
  if (document.documentElement.classList.contains('embed-view')) return;
  const newKey = () => {
    const a = new Uint8Array(12);
    crypto.getRandomValues(a);
    return Array.from(a, b => (b % 36).toString(36)).join('');
  };
  let key = '';
  try { key = newKey(); } catch (e) { return; }
  _bindActivityTracking();
  const HDRS = {'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'};
  let lastSent = 0, timer = null, stopped = false;
  function send() {
    if (stopped) return;
    lastSent = Date.now();
    const st = _presenceActivity();
    fetch('/api/presence', {
      method: 'POST', headers: HDRS, credentials: 'same-origin',
      body: JSON.stringify({key, path: location.pathname + location.search,
                            title: document.title || '', act: st.act, idle: st.idle}),
    }).then(r => { if (r.status === 401 || r.status === 403) stopped = true; })
      .catch(() => {});
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(send, document.hidden ? 60000 : 30000);
  }
  document.addEventListener('visibilitychange', () => {
    if (Date.now() - lastSent >= 10000) send(); else schedule();
  });
  window.addEventListener('pagehide', () => {
    clearTimeout(timer);
    try {
      fetch('/api/presence/leave', {method: 'POST', headers: HDRS, keepalive: true,
                                    credentials: 'same-origin', body: JSON.stringify({key})});
    } catch (e) {}
  });
  // A page restored from the back/forward cache is open again — under a new
  // key, since the old one was marked left.
  window.addEventListener('pageshow', ev => {
    if (ev.persisted) { try { key = newKey(); } catch (e) { return; } send(); }
  });
  send();
})();

