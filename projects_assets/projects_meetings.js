/* ═══════════════════════════════════════════════════════════════════════════
   Projects module — Meetings tab (3.75.0).
   Served ONLY by the gated route /projects/assets/projects_meetings.js (never
   static/). Built against window.PM exactly as documented at the top of
   projects.js, plus PM.noteEditor from projects_docs.js (loaded before this
   file); nothing else of either file is used.

   What lives here
     PM.registerTab('meetings')  the list (Upcoming / Past) and, inside the
                                 same pane, one meeting's detail view:
                                 header + actions, attendees, the live
                                 agenda, the meeting's notes (an embedded
                                 PM.noteEditor), action items (+ the open
                                 ones carried from earlier meetings of the
                                 series) and the optional AI suggestions
     PM.openMeeting(id)          the Meetings tab, that meeting open
     PM.newMeeting(defaults?)    the New meeting dialog (e.g. {date})
     PM.callMeeting({groups})    "Call a meeting from groups…" with those
                                 task groups ticked
     PM.meetingById(id)          the bundle row (PM.state.meetings) or null

   Rules kept throughout
   - A MEETING IS NOT A TASK: nothing here touches dependencies, conflicts
     or shifts. A task on the agenda is shown LIVE from the bundle and is
     changed only through the ordinary PM.saveTask (the same who-may rule
     as the Tasks tab: editors, or an assignee ticking their own status).
   - Who may do what mirrors the server: meeting structure (create, edit,
     hold, cancel, delete, the agenda's items) needs PM.can.edit; the
     meeting's notes and an agenda item's discussion notes need
     PM.can.note (every member, viewers included — never a read-only
     account or an archived project). No write control is drawn without
     the right, and every write handler returns at once without it.
   - DOM is built with createElement / textContent only. The note's body is
     the editor component's business (server-sanitized HTML, its one sink).
   - Nothing of a project goes into a URL (ids only — the group names of the
     "from groups" preview travel in a POST body) or into localStorage.
   - THE 'state' RULE: nothing is redrawn under an open dialog or menu, and
     an agenda note that has focus or unsaved text is never replaced (its
     textarea is kept across redraws; a real conflict gets Load theirs /
     Keep mine, the module's base-check rule).
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const PM = window.PM;
  if (!PM || typeof PM.registerTab !== 'function' || !document.getElementById('pm-pane-meetings')) return;

  /* ── Small helpers (this file's own; core's are private to it) ─────────── */

  // h('div', {class, text, onclick, 'aria-label', …}, ...children): strings
  // become TEXT nodes — there is no HTML path.
  function h(tag, props) {
    const n = document.createElement(tag);
    if (props) {
      for (const k of Object.keys(props)) {
        const v = props[k];
        if (v == null || v === false) continue;
        if (k === 'class') n.className = v;
        else if (k === 'text') n.textContent = v;
        else if (k === 'data') Object.keys(v).forEach(d => { n.dataset[d] = String(v[d]); });
        else if (k.slice(0, 2) === 'on') n.addEventListener(k.slice(2), v);
        else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'hidden' || k === 'readOnly' ||
                 k === 'type' || k === 'href' || k === 'id' || k === 'title' || k === 'tabIndex' ||
                 k === 'placeholder' || k === 'htmlFor' || k === 'selected' || k === 'rows' || k === 'maxLength' ||
                 k === 'name' || k === 'target' || k === 'rel' || k === 'required' || k === 'min' || k === 'max') n[k] = v;
        else n.setAttribute(k, v === true ? '' : String(v));
      }
    }
    for (let i = 2; i < arguments.length; i++) add(n, arguments[i]);
    return n;
  }
  function add(n, c) {
    if (c == null || c === false) return;
    if (Array.isArray(c)) { c.forEach(x => add(n, x)); return; }
    n.appendChild(typeof c === 'object' ? c : document.createTextNode(String(c)));
  }
  // put(el, ...children): Element.append() without its "null" text — a
  // null / false child is skipped (conditional parts pass null).
  function put(n) { for (let i = 1; i < arguments.length; i++) add(n, arguments[i]); return n; }
  const clear = PM.clear;
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
  const say = e => PM.toast((e && e.message) || 'Something went wrong.', true);
  const todayIso = () => (PM.state && PM.state.today) || window.localTodayIso();
  const canEdit = () => !!PM.can.edit;
  // PM.can.note (core, from me.can_note); an older core without it → the bundle flag.
  const canNote = () => !!(PM.can.note != null ? PM.can.note : (PM.me && PM.me.can_note));
  const aiOn = () => !!(PM.me && PM.me.ai) && canEdit();
  const mineTask = t => !!t && PM.me && PM.assignees(t).map(Number).indexOf(+PM.me.id) >= 0;
  // The Tasks tab's rule (projects.js canSetStatus): editors, or an assignee
  // ticking their own task — never a read-only account / archived project.
  const canSetStatus = t => canEdit() || (mineTask(t) && !PM.me.readonly && !PM.me.archived);

  function busy(btn, promise) {
    if (btn) btn.disabled = true;
    const done = () => { if (btn && btn.isConnected) btn.disabled = false; };
    promise.then(done, done);
    return promise;
  }
  let fieldSeq = 0;
  function field(label, control, opts) {
    opts = opts || {};
    if (!control.id) control.id = 'pm-mf-' + (++fieldSeq);
    return h('div', {class: 'field-group' + (opts.required ? ' required' : '')},
             h('label', {class: 'field-label', htmlFor: control.id, text: label}), control,
             opts.hint ? h('p', {class: 'pm-note', text: opts.hint}) : null);
  }
  function select(options, value, props) {
    const s = h('select', Object.assign({class: 'field-input'}, props || {}));
    options.forEach(o => s.appendChild(h('option', {value: String(o.value), text: o.label})));
    s.value = value == null ? '' : String(value);
    return s;
  }
  // Re-render `box` with `fn`, keeping keyboard focus on the "same" control
  // (matched by data-fk): a poll must not throw a keyboard user to <body>.
  // A kept text box that was only MOVED gets its caret back too.
  function keepFocus(box, fn) {
    const a = document.activeElement;
    const key = (a && box.contains(a) && a.dataset) ? a.dataset.fk : null;
    let s0 = null, s1 = null;
    try { if (key && typeof a.selectionStart === 'number') { s0 = a.selectionStart; s1 = a.selectionEnd; } } catch (e) { /* not a text box */ }
    fn();
    if (key && document.activeElement !== a) {
      const again = Array.from(box.querySelectorAll('[data-fk]')).find(n => n.dataset.fk === key);
      if (again) {
        again.focus({preventScroll: true});
        if (again === a && s0 != null) { try { a.setSelectionRange(s0, s1); } catch (e) { /* not a text box */ } }
      }
    }
  }
  const blocked = () => !!((window.ToolsMenu && window.ToolsMenu.isOpen && window.ToolsMenu.isOpen()) || PM.dialogOpen());
  // Run fn now, or — however many times it was asked — once nothing is open
  // on top (the button that opened a dialog must still be there for focus).
  function whenFree(fn) {
    if (!blocked()) { fn(); return; }
    const tick = () => { if (blocked()) setTimeout(tick, 700); else fn(); };
    setTimeout(tick, 700);
  }

  /* ── Teams / online meeting (3.76.0) ────────────────────────────────────
     The server's parse_online_info() is THE parser: the only link ever drawn
     is its validated https Teams `join_url`; everything else in the pasted
     invite stays text. The invite text itself is never put in a url or in
     localStorage. */
  const ONLINE_MAX = 5000;
  // Defence in depth: the server already allow-listed the host.
  function safeJoinUrl(u) {
    if (typeof u !== 'string' || !u) return '';
    try {
      const x = new URL(u);
      const host = x.hostname.toLowerCase();
      const ok = x.protocol === 'https:' && !x.username && !x.password && !x.port &&
        (host === 'teams.microsoft.com' || host.endsWith('.teams.microsoft.com') || host === 'teams.live.com' ||
         host === 'teams.microsoft.us' || host === 'gov.teams.microsoft.us' || host === 'dod.teams.microsoft.us');
      return ok ? u : '';
    } catch (e) { return ''; }
  }
  function joinLink(u, label, cls) {
    const href = safeJoinUrl(u);
    if (!href) return null;
    return h('a', {class: cls || 'pm-mt-join no-prefetch', href, target: '_blank', rel: 'noopener noreferrer',
                   title: 'Join the Teams meeting (opens Teams)', text: label || 'Join',
                   onclick: e => e.stopPropagation()});
  }
  PM.meetingJoinLink = joinLink;
  async function copyText(text, what) {
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); ok = true; }
    } catch (e) { ok = false; }
    if (!ok) {
      // Plain-HTTP LAN access has no Clipboard API: a hidden textarea.
      const ta = h('textarea', {readOnly: true, class: 'pm-mt-copybuf', 'aria-hidden': 'true'});
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
    }
    PM.toast(ok ? '✓ ' + what + ' copied' : 'Could not copy — select it and copy by hand.', !ok);
  }

  /* ── Dates and times (local dates, 'HH:MM' strings — never toISOString) ── */
  function fmtTime(t) {
    const m = /^(\d{2}):(\d{2})$/.exec(t || '');
    if (!m) return '';
    let hr = +m[1];
    const ap = hr >= 12 ? 'PM' : 'AM';
    hr = hr % 12 || 12;
    return hr + ':' + m[2] + ' ' + ap;
  }
  function timeRange(a, b) {
    if (!a) return '';
    if (!b) return fmtTime(a);
    const fa = fmtTime(a), fb = fmtTime(b);
    // "2:00–3:30 PM" when both share the half of the day.
    if (fa.slice(-2) === fb.slice(-2)) return fa.slice(0, -3) + '–' + fb;
    return fa + '–' + fb;
  }
  const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const ORD = ['1st', '2nd', '3rd', '4th', '5th'];
  function parseIso(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
  }
  function weekdayName(iso) {
    const d = parseIso(iso);
    return d ? WEEKDAYS[d.getDay()] : '';
  }
  function nthWeekday(iso) {
    const d = parseIso(iso);
    return d ? ORD[Math.ceil(d.getDate() / 7) - 1] + ' ' + WEEKDAYS[d.getDay()] : '';
  }
  function meetingWhen(m) {
    const t = timeRange(m.start_time, m.end_time);
    return weekdayName(m.meeting_date).slice(0, 3) + ' ' + PM.fmtDate(m.meeting_date) + (t ? ' · ' + t : '');
  }
  const FREQ_LABEL = {weekly: 'Weekly', biweekly: 'Every 2 weeks', monthly: 'Monthly'};
  const STATUS_LABEL = {scheduled: 'Scheduled', held: 'Held', cancelled: 'Cancelled'};
  function statusPill(st) {
    const k = STATUS_LABEL[st] ? st : 'scheduled';
    return h('span', {class: 'pm-pill pm-mt-st-' + k, text: STATUS_LABEL[k]});
  }
  function taskPill(st) {
    const s = PM.STATUS[st] || PM.STATUS.todo;
    return h('span', {class: 'pm-pill ' + s.cls, text: s.label});
  }
  const showById = id => (PM.state.shows || []).find(s => s.id === id) || null;
  const activeMembers = () => (PM.state.members || []).filter(m => m.active !== false);
  // Every task group of the project: names tasks use + groups somebody
  // gave a colour (+ `keep`, the names a meeting already holds).
  function groupNames(keep) {
    const out = [];
    const push = g => { if (g && out.indexOf(g) < 0) out.push(g); };
    PM.taskGroups().forEach(g => push(g.name));
    Object.keys(PM.state.group_colors || {}).forEach(push);
    (keep || []).forEach(push);
    return out;
  }
  const fold = s => String(s || '').replace(/\s+/g, ' ').trim();
  const cut = (s, n) => s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s;

  PM.meetingById = function (id) {
    return (PM.state && PM.state.meetings || []).find(m => m.id === +id) || null;
  };

  // After one of MY writes: take the meetings list, adopt the rev (core
  // never adopts a no-op answer's rev), and keep my own 'state' handler from
  // refetching what the answer already carries.
  // quiet: the write changed nothing this tab draws (an agenda note, the
  // AI request) — no redraw at all, so a box being typed in is not moved.
  let ownWrite = false, quietWrite = false;
  function wrote(resp, quiet) {
    if (!resp) return;
    if (Array.isArray(resp.meetings) && PM.state) PM.state.meetings = resp.meetings;
    ownWrite = true;
    quietWrite = !!quiet;
    try { PM.applyWrite(resp); } finally { ownWrite = false; quietWrite = false; }
  }
  const adoptRev = resp => { if (resp && typeof resp.rev === 'number') wrote({rev: resp.rev, unchanged: resp.unchanged}, true); };

  /* ═══ Dialog: New / Edit meeting ═══════════════════════════════════════ */
  PM.newMeeting = function (defaults) {
    if (!canEdit()) return;
    meetingDialog(null, defaults || {});
  };

  function attendeePicker(initial, opts) {
    // Members (active, plus anyone already on THIS meeting who has since
    // left — a re-save must keep them) and the project's contacts.
    opts = opts || {};
    const users = new Set((initial.users || []).map(Number));
    const contacts = new Set((initial.contacts || []).map(Number));
    const box = h('div', {class: 'pm-mt-att-pick'});
    const mem = activeMembers().slice();
    users.forEach(u => { if (!mem.some(m => m.id === u)) mem.push({id: u, name: PM.userName(u), gone: true}); });
    const memBox = h('div', {class: 'pm-mt-checks'});
    const boxes = [];
    mem.forEach(m => {
      const cb = h('input', {type: 'checkbox', checked: users.has(m.id),
                             onchange: () => { if (cb.checked) users.add(m.id); else users.delete(m.id); opts.onChange && opts.onChange(); }});
      boxes.push([cb, m.id]);
      memBox.appendChild(h('label', {class: 'pm-mt-check'}, cb, h('span', {text: m.name + (m.gone ? ' (not on project)' : '')})));
    });
    const all = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'All members', onclick: () => {
      boxes.forEach(([cb, id]) => { if (activeMembers().some(m => m.id === id)) { cb.checked = true; users.add(id); } });
      opts.onChange && opts.onChange();
    }});
    const none = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'None', onclick: () => {
      boxes.forEach(([cb, id]) => { cb.checked = false; users.delete(id); });
      opts.onChange && opts.onChange();
    }});
    put(box, h('div', {class: 'pm-mt-check-head'}, h('span', {class: 'field-label', text: 'Members'}), all, none), memBox);
    const cons = (PM.state.contacts || []).slice();
    contacts.forEach(c => { if (!cons.some(x => x.id === c)) cons.push({id: c, name: PM.contactName(c)}); });
    if (cons.length) {
      const conBox = h('div', {class: 'pm-mt-checks'});
      cons.forEach(c => {
        const cb = h('input', {type: 'checkbox', checked: contacts.has(c.id),
                               onchange: () => { if (cb.checked) contacts.add(c.id); else contacts.delete(c.id); opts.onChange && opts.onChange(); }});
        conBox.appendChild(h('label', {class: 'pm-mt-check'}, cb,
          h('span', {text: c.name + (c.company ? ' · ' + c.company : '')})));
      });
      put(box, h('div', {class: 'pm-mt-check-head'}, h('span', {class: 'field-label', text: 'Contacts'})), conBox);
    }
    return {el: box, get: () => ({users: Array.from(users), contacts: Array.from(contacts)})};
  }

  function groupPicker(initial, opts) {
    opts = opts || {};
    const picked = new Set(initial || []);
    const names = groupNames(initial);
    const box = h('div', {class: 'pm-mt-checks'});
    if (!names.length) box.appendChild(h('p', {class: 'pm-note', text: 'This project has no task groups yet.'}));
    const boxes = [];
    names.forEach(g => {
      const cb = h('input', {type: 'checkbox', checked: picked.has(g), onchange: () => {
        if (cb.checked) {
          if (picked.size >= 10) { cb.checked = false; PM.toast('Pick at most 10 task groups.', true); return; }
          picked.add(g);
        } else picked.delete(g);
        opts.onChange && opts.onChange();
      }});
      boxes.push(cb);
      const sw = h('span', {class: 'pm-mt-gsw', 'aria-hidden': 'true'});
      if (typeof PM.groupColor === 'function') sw.style.setProperty('--g', PM.groupColor(g));
      box.appendChild(h('label', {class: 'pm-mt-check'}, cb, sw, h('span', {text: g})));
    });
    // In the order they are listed (the server keeps the order it gets).
    return {el: box, get: () => names.filter(g => picked.has(g))};
  }

  function showSelect(current) {
    const opts = [{value: '', label: 'No show'}];
    (PM.state.shows || []).forEach(s => opts.push({value: s.id, label: s.name + (s.start ? ' · ' + PM.fmtDate(s.start) : '')}));
    if (current != null && !opts.some(o => o.value === current)) opts.push({value: current, label: 'A show no longer linked to this project'});
    return select(opts, current == null ? '' : current);
  }

  const ONLINE_HINT = 'Paste the Teams block from the Outlook invite (Join link, Meeting ID, Passcode, dial-in).';
  function onlineInput(value) {
    const ta = h('textarea', {class: 'field-input pm-mt-online-in', rows: 4, maxLength: ONLINE_MAX,
                              placeholder: 'Microsoft Teams meeting — Join the meeting now …'});
    ta.value = value;
    return ta;
  }
  // What the server will store (it trims ends and turns CRLF into LF), so
  // an untouched box never counts as a change.
  const onlineValue = ta => ta.value.replace(/\r\n?/g, '\n').trim();

  function meetingDialog(m, defaults) {
    if (!canEdit()) return;
    const isNew = !m;
    const d = PM.dialog({title: isNew ? 'New meeting' : 'Edit meeting', wide: true});
    const v = m || {title: defaults.title || '', meeting_date: defaults.date || todayIso(),
                    start_time: defaults.start_time || '', end_time: defaults.end_time || '',
                    location: '', online_info: '', show_id: defaults.show_id == null ? null : +defaults.show_id,
                    attendees: {users: [], contacts: []}, agenda_groups: defaults.groups || []};
    const dirty = () => { d.overlay.dataset.dirty = '1'; };
    const title = h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off',
                              placeholder: 'e.g. Production meeting'});
    title.value = v.title;
    const date = h('input', {type: 'date', class: 'field-input', required: true});
    date.value = v.meeting_date || '';
    const start = h('input', {type: 'time', class: 'field-input', step: 300});
    start.value = v.start_time || '';
    const end = h('input', {type: 'time', class: 'field-input', step: 300});
    end.value = v.end_time || '';
    const loc = h('input', {type: 'text', class: 'field-input', maxLength: 300, autocomplete: 'off',
                            placeholder: 'e.g. Conference Room B'});
    loc.value = v.location || '';
    const online = onlineInput(v.online_info || '');
    const show = showSelect(v.show_id);
    const att = attendeePicker(v.attendees || {}, {onChange: dirty});
    const groups = groupPicker(v.agenda_groups || [], {onChange: dirty});

    // Repeat: create only (a series' occurrences are edited one by one, or
    // "this and following").
    let rep = null;
    if (isNew) {
      const freq = h('select', {class: 'field-input'});
      const until = h('input', {type: 'date', class: 'field-input'});
      const count = h('input', {type: 'number', class: 'field-input', min: 1, max: 104, value: '10'});
      const endKind = select([{value: 'count', label: 'After a number of meetings'}, {value: 'until', label: 'On a date'}], 'count');
      const fill = () => {
        const cur = freq.value;
        clear(freq);
        [['', 'Does not repeat'], ['weekly', 'Weekly on ' + (weekdayName(date.value) || 'this day')],
         ['biweekly', 'Every 2 weeks on ' + (weekdayName(date.value) || 'this day')],
         ['monthly', 'Monthly on the ' + (nthWeekday(date.value) || 'same weekday')]]
          .forEach(([val, label]) => freq.appendChild(h('option', {value: val, text: label})));
        freq.value = cur;
      };
      fill();
      date.addEventListener('change', fill);
      const ends = h('div', {class: 'form-row cols-2'}, field('Ends', endKind), h('div', null, field('Number of meetings', count), field('Last date', until)));
      const sync = () => {
        ends.hidden = !freq.value;
        count.closest('.field-group').hidden = endKind.value !== 'count';
        until.closest('.field-group').hidden = endKind.value !== 'until';
      };
      freq.addEventListener('change', sync);
      endKind.addEventListener('change', sync);
      const note = h('p', {class: 'pm-note', text: 'Every meeting of a series is its own meeting (own notes, agenda and status). A month without that weekday is skipped. At most 104 meetings.'});
      rep = {el: h('div', null, field('Repeat', freq), ends, note), sync,
             get() {
               if (!freq.value) return null;
               if (endKind.value === 'until') return {freq: freq.value, until_date: until.value || null};
               return {freq: freq.value, occurrences: count.value === '' ? null : +count.value};
             },
             check() {
               if (!freq.value) return '';
               if (endKind.value === 'until') {
                 if (!until.value) return 'Pick the date of the last meeting.';
                 if (until.value < date.value) return 'The series ends before its first meeting.';
                 return '';
               }
               const n = +count.value;
               return (Number.isInteger(n) && n >= 1 && n <= 104) ? '' : 'The number of meetings must be 1 to 104.';
             }};
    }

    put(d.body,
      field('Title', title, {required: true}),
      h('div', {class: 'form-row cols-3 pm-mt-when'}, field('Date', date, {required: true}), field('Starts', start), field('Ends', end)),
      rep ? rep.el : null,
      h('div', {class: 'form-row cols-2'}, field('Room / location', loc), field('Show', show, {hint: (PM.state.shows || []).length ? '' : 'Link a show to the project to pick it here.'})),
      field('Teams / online meeting', online, {hint: ONLINE_HINT}),
      h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Attendees'}), att.el,
        h('p', {class: 'pm-note', text: 'Members on the list get a notification. Nobody gets an e-mail or a calendar invite.'})),
      h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Standing task groups for the agenda'}), groups.el,
        h('p', {class: 'pm-note', text: '“Refresh from groups” on the agenda adds their open tasks.'})));
    if (rep) rep.sync();

    const save = h('button', {type: 'button', class: 'btn btn-primary', text: isNew ? 'Add meeting' : 'Save'});
    save.addEventListener('click', async () => {
      if (!canEdit()) return;
      if (!title.value.trim()) { PM.toast('Give the meeting a title.', true); title.focus(); return; }
      if (!date.value) { PM.toast('Pick a date for the meeting.', true); date.focus(); return; }
      if (start.value && end.value && end.value < start.value) { PM.toast('The meeting ends before it starts.', true); end.focus(); return; }
      if (rep) { const bad = rep.check(); if (bad) { PM.toast(bad, true); return; } }
      if (online.value.length > ONLINE_MAX) { PM.toast('The Teams / online meeting text is too long (at most ' + ONLINE_MAX + ' characters).', true); online.focus(); return; }
      const body = {title: title.value.trim(), meeting_date: date.value, start_time: start.value || '',
                    end_time: end.value || '', location: loc.value.trim(), online_info: onlineValue(online),
                    show_id: show.value === '' ? null : +show.value,
                    attendees: att.get(), agenda_groups: groups.get()};
      let call;
      if (isNew) {
        body.repeat = rep ? rep.get() : null;
        call = PM.api('POST', '/meetings', body);
      } else {
        // Partial: only what changed.
        const ch = {};
        ['title', 'meeting_date', 'start_time', 'end_time', 'location', 'online_info', 'show_id'].forEach(k => {
          const was = m[k] == null ? (k === 'show_id' ? null : '') : m[k];
          if (body[k] !== was) ch[k] = body[k];
        });
        const sameSet = (a, b) => a.length === b.length && a.every(x => b.indexOf(x) >= 0);
        const wa = m.attendees || {users: [], contacts: []};
        if (!sameSet(body.attendees.users, wa.users || []) || !sameSet(body.attendees.contacts, wa.contacts || [])) ch.attendees = body.attendees;
        if (JSON.stringify(body.agenda_groups) !== JSON.stringify(m.agenda_groups || [])) ch.agenda_groups = body.agenda_groups;
        if (!Object.keys(ch).length) { d.close(); return; }
        if (m.series_id) {
          const msg = 'This meeting is part of a series. Change only this meeting, or this one and the following ones?' +
            ('meeting_date' in ch ? ' (A new date applies to this meeting only.)' : '');
          const scope = await PM.choose(msg, [{label: 'This meeting', value: 'one'},
                                              {label: 'This and following', value: 'following', kind: 'primary'}]);
          if (!scope) return;
          ch.scope = scope;
        }
        call = PM.api('PUT', '/meetings/' + m.id, ch);
      }
      busy(save, call).then(resp => {
        d.close();
        wrote(resp);
        if (resp.unchanged) return;
        if (isNew) PM.toast(resp.count > 1 ? '✓ ' + resp.count + ' meetings added' : '✓ Meeting added');
        else PM.toast(resp.updated > 1 ? '✓ Saved — ' + plural(resp.updated, 'meeting') + ' changed' : '✓ Meeting saved');
        tab.opened(resp.meeting, isNew ? resp.id : m.id);
      }).catch(say);
    });
    title.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save.click(); } });
    put(d.footer, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
    if (d.focusFirst) d.focusFirst(); else title.focus();
    return d;
  }

  /* ═══ Dialog: Call a meeting from task groups ══════════════════════════ */
  PM.callMeeting = function (opts) {
    if (!canEdit()) return;
    groupsDialog(((opts && opts.groups) || []).filter(g => typeof g === 'string' && g));
  };

  const INCLUDE = [
    ['due', 'Due in the next'], ['overdue', 'Overdue'], ['blocked', 'Blocked'],
    ['conflict', 'Has a dependency conflict'], ['unassigned', 'Unassigned'], ['all_open', 'All open tasks'],
  ];
  const REASON_LABEL = {due: 'Due soon', overdue: 'Overdue', blocked: 'Blocked', conflict: 'Conflict', unassigned: 'Unassigned', all_open: ''};

  function groupsDialog(preset) {
    const names = groupNames([]);
    if (!names.length) { PM.toast('This project has no task groups yet — give tasks a group first.', true); return; }
    const d = PM.dialog({title: 'Call a meeting from groups', wide: true});
    const picked = new Set(preset.filter(g => names.indexOf(g) >= 0));
    const inc = new Set(['due', 'overdue', 'blocked']);
    let seq = 0, timer = null, last = null;
    const refresh = () => { clearTimeout(timer); timer = setTimeout(preview, 350); };

    const gBox = h('div', {class: 'pm-mt-checks'});
    names.forEach(g => {
      const cb = h('input', {type: 'checkbox', checked: picked.has(g), onchange: () => {
        if (cb.checked) {
          if (picked.size >= 10) { cb.checked = false; PM.toast('Pick at most 10 task groups.', true); return; }
          picked.add(g);
        } else picked.delete(g);
        refresh();
      }});
      const sw = h('span', {class: 'pm-mt-gsw', 'aria-hidden': 'true'});
      if (typeof PM.groupColor === 'function') sw.style.setProperty('--g', PM.groupColor(g));
      gBox.appendChild(h('label', {class: 'pm-mt-check'}, cb, sw, h('span', {text: g})));
    });
    const days = h('input', {type: 'number', class: 'field-input pm-mt-days', min: 0, max: 90, value: '14',
                             'aria-label': 'Days ahead (0 = any date)'});
    days.addEventListener('input', refresh);
    const iBox = h('div', {class: 'pm-mt-checks pm-mt-checks-col'});
    INCLUDE.forEach(([k, label]) => {
      const cb = h('input', {type: 'checkbox', checked: inc.has(k), onchange: () => { if (cb.checked) inc.add(k); else inc.delete(k); refresh(); }});
      iBox.appendChild(h('label', {class: 'pm-mt-check'}, cb, h('span', {text: label}),
        k === 'due' ? [' ', days, h('span', {text: ' days'})] : null));
    });

    const title = h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off'});
    const date = h('input', {type: 'date', class: 'field-input', required: true});
    date.value = todayIso();
    const start = h('input', {type: 'time', class: 'field-input', step: 300});
    const end = h('input', {type: 'time', class: 'field-input', step: 300});
    const loc = h('input', {type: 'text', class: 'field-input', maxLength: 300, autocomplete: 'off',
                            placeholder: 'e.g. Conference Room B'});
    const online = onlineInput('');
    const show = showSelect(null);
    const pv = h('div', {class: 'pm-mt-preview', 'aria-live': 'polite'});

    function filter() {
      const n = days.value === '' ? 0 : Math.max(0, Math.min(90, Math.floor(+days.value) || 0));
      return {window_days: n, include: INCLUDE.map(x => x[0]).filter(k => inc.has(k))};
    }
    async function preview() {
      const my = ++seq;
      last = null;
      if (!picked.size) { clear(pv).appendChild(h('p', {class: 'pm-note', text: 'Pick at least one task group.'})); return; }
      if (!inc.size) { clear(pv).appendChild(h('p', {class: 'pm-note', text: 'Pick at least one rule.'})); return; }
      clear(pv).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Looking…'}));
      let j;
      try {
        // POST, not the GET form: group names are project text and stay
        // out of URLs (an access log would keep them).
        j = await PM.api('POST', '/meetings/from-groups/preview', {groups: names.filter(g => picked.has(g)), filter: filter()});
      } catch (e) {
        if (my !== seq) return;
        clear(pv).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.message}));
        return;
      }
      if (my !== seq || !d.overlay.isConnected) return;
      last = j;
      title.placeholder = j.title || '';
      clear(pv);
      const tasks = j.tasks || [];
      pv.appendChild(h('div', {class: 'pm-mt-pv-head'},
        h('strong', {text: tasks.length ? plural(tasks.length, 'task') + ' on the agenda' : 'No tasks match'}),
        j.too_many ? h('span', {class: 'pm-badge pm-badge-warn', text: 'Over the limit of ' + j.limit + ' — narrow the rules'}) : null));
      if (tasks.length) {
        const list = h('ul', {class: 'pm-mt-pv-list'});
        tasks.slice(0, 60).forEach(t => {
          list.appendChild(h('li', null, taskPill(t.status), h('span', {class: 't', text: t.title}),
            h('span', {class: 's', text: [t.group_name, t.due_date ? 'due ' + PM.fmtDate(t.due_date) : '',
                                          (t.reasons || []).map(r => REASON_LABEL[r]).filter(Boolean).join(', ')].filter(Boolean).join(' · ')})));
        });
        if (tasks.length > 60) list.appendChild(h('li', {class: 'pm-note', text: 'and ' + (tasks.length - 60) + ' more'}));
        pv.appendChild(list);
      }
      const who = (j.attendee_ids || []).map(id => PM.userName(id));
      pv.appendChild(h('p', {class: 'pm-mt-pv-who'}, h('strong', {text: 'Invite: '}),
        who.length ? who.join(', ') : 'nobody (none of these tasks has a member assigned) — add attendees after.'));
    }

    put(d.body,
      h('div', {class: 'form-row cols-2'},
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Task groups'}), gBox),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Put on the agenda (open tasks that are…)'}), iBox,
          h('p', {class: 'pm-note', text: '0 days = due on any date from today.'}))),
      pv,
      field('Title', title, {hint: 'Leave empty for the suggested title.'}),
      h('div', {class: 'form-row cols-3 pm-mt-when'}, field('Date', date, {required: true}), field('Starts', start), field('Ends', end)),
      h('div', {class: 'form-row cols-2'}, field('Room / location', loc), field('Show', show)),
      field('Teams / online meeting', online, {hint: ONLINE_HINT}));
    preview();

    const go = h('button', {type: 'button', class: 'btn btn-primary', text: 'Call the meeting'});
    go.addEventListener('click', () => {
      if (!canEdit()) return;
      if (!picked.size) { PM.toast('Pick at least one task group.', true); return; }
      if (!inc.size) { PM.toast('Pick at least one rule.', true); return; }
      if (!date.value) { PM.toast('Pick a date for the meeting.', true); date.focus(); return; }
      if (start.value && end.value && end.value < start.value) { PM.toast('The meeting ends before it starts.', true); end.focus(); return; }
      if (last && last.too_many) { PM.toast('Too many tasks for one agenda — narrow the rules.', true); return; }
      if (online.value.length > ONLINE_MAX) { PM.toast('The Teams / online meeting text is too long (at most ' + ONLINE_MAX + ' characters).', true); online.focus(); return; }
      const body = {groups: names.filter(g => picked.has(g)), filter: filter(), meeting_date: date.value,
                    start_time: start.value || '', end_time: end.value || '', location: loc.value.trim(),
                    online_info: onlineValue(online),
                    show_id: show.value === '' ? null : +show.value};
      if (title.value.trim()) body.title = title.value.trim();
      busy(go, PM.api('POST', '/meetings/from-groups', body)).then(resp => {
        d.close();
        wrote(resp);
        PM.toast('✓ Meeting called');
        tab.opened(resp.meeting, resp.id);
      }).catch(say);
    });
    put(d.footer, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), go);
    return d;
  }

  /* ═══ Dialog: pick tasks for the agenda ════════════════════════════════ */
  function pickTasks(skip, onPick) {
    const d = PM.dialog({title: 'Add tasks to the agenda', wide: true, noDirtyGuard: true});
    const q = h('input', {type: 'search', class: 'field-input', placeholder: 'Filter tasks…', 'aria-label': 'Filter tasks', autocomplete: 'off'});
    const showDone = h('input', {type: 'checkbox'});
    const list = h('div', {class: 'pm-mt-pick-list'});
    const chosen = new Set();
    const draw = () => {
      const needle = q.value.trim().toLowerCase();
      clear(list);
      const rows = PM.state.tasks.filter(t => skip.indexOf(t.id) < 0 && (showDone.checked || t.status !== 'done') &&
        (!needle || (t.title + ' ' + (t.group_name || '')).toLowerCase().indexOf(needle) >= 0));
      if (!rows.length) { list.appendChild(h('p', {class: 'pm-empty', text: 'No tasks match.'})); return; }
      rows.slice(0, 300).forEach(t => {
        const cb = h('input', {type: 'checkbox', checked: chosen.has(t.id), onchange: () => { if (cb.checked) chosen.add(t.id); else chosen.delete(t.id); }});
        list.appendChild(h('label', {class: 'pm-mt-pick-row'}, cb, taskPill(t.status), h('span', {class: 't', text: t.title}),
          h('span', {class: 's', text: [t.group_name, t.due_date ? PM.fmtDate(t.due_date) : ''].filter(Boolean).join(' · ')})));
      });
    };
    q.addEventListener('input', draw);
    showDone.addEventListener('change', draw);
    put(d.body, h('div', {class: 'pm-toolbar'}, q, h('label', {class: 'pm-mt-check'}, showDone, h('span', {text: 'Show done'}))), list);
    draw();
    const ok = h('button', {type: 'button', class: 'btn btn-primary', text: 'Add', onclick: () => {
      if (!chosen.size) { PM.toast('Tick the tasks to add.', true); return; }
      d.close();
      onPick(PM.state.tasks.filter(t => chosen.has(t.id)).map(t => t.id));
    }});
    put(d.footer, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()}), ok);
    q.focus();
  }

  function textDialog(titleText, value, onSave) {
    const d = PM.dialog({title: titleText});
    const ta = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 500});
    ta.value = value || '';
    put(d.body, field('Agenda item', ta, {required: true}));
    const ok = h('button', {type: 'button', class: 'btn btn-primary', text: 'Save', onclick: () => {
      const t = ta.value.trim();
      if (!t) { PM.toast('Write the agenda item.', true); ta.focus(); return; }
      busy(ok, new Promise(res => res(onSave(t)))).then(() => d.close(), e => { if (!(e && e.told)) say(e); });
    }});
    ta.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ok.click(); } });
    put(d.footer, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), ok);
    ta.focus();
  }

  /* ═══ Agenda discussion notes (plain text, base check) ═════════════════ */
  // One record per agenda item, kept across redraws so typing is never
  // replaced: {aid, mid, ta, banner, base, dirty, timer, saving, again,
  //           conflict (the server's current text) , error}
  const agendaNotes = new Map();
  function agendaNote(mid, item) {
    let r = agendaNotes.get(item.id);
    if (!r || r.mid !== mid) {
      r = {aid: item.id, mid, base: item.notes || '', dirty: false, timer: null, saving: null, again: false, conflict: null, error: ''};
      r.ta = h('textarea', {class: 'field-input pm-mt-anote', rows: 1, maxLength: 2000, placeholder: 'Discussion notes…',
                            'aria-label': 'Discussion notes for this agenda item', data: {fk: 'an' + item.id}});
      r.ta.value = r.base;
      r.banner = h('div', {class: 'pm-mt-anote-banner'});
      r.ta.addEventListener('input', () => {
        if (!canNote()) { r.ta.value = r.base; return; }
        grow(r.ta);
        r.dirty = r.ta.value !== r.base;
        clearTimeout(r.timer);
        if (r.dirty && !r.conflict) r.timer = setTimeout(() => saveNote(r), 1200);
      });
      r.ta.addEventListener('blur', () => { flushNote(r); if (r.pending != null) applyRemote(r); });
      agendaNotes.set(item.id, r);
    }
    r.ta.readOnly = !canNote();
    // The server's text: taken only when nothing is typed here and the box
    // has no focus; otherwise parked (applied on blur, or the 409 says so).
    const server = item.notes || '';
    if (server !== r.base && !r.saving) {
      if (!r.dirty && document.activeElement !== r.ta && !r.conflict) { r.base = server; r.ta.value = server; r.pending = null; }
      else r.pending = server;
    }
    grow(r.ta);
    return r;
  }
  function applyRemote(r) {
    if (r.dirty || r.saving || r.conflict) return;
    r.base = r.pending; r.ta.value = r.pending; r.pending = null; grow(r.ta);
  }
  function grow(ta) {
    ta.style.height = 'auto';
    if (ta.scrollHeight) ta.style.height = Math.min(ta.scrollHeight + 2, 240) + 'px';
  }
  function drawNoteBanner(r) {
    clear(r.banner);
    if (r.conflict != null) {
      r.banner.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'alert'},
        h('span', {text: 'Someone else changed this note while you were typing.'}),
        h('button', {type: 'button', class: 'btn btn-xs btn-primary', text: 'Load theirs', onclick: () => {
          r.base = r.conflict; r.ta.value = r.conflict; r.conflict = null; r.dirty = false; r.pending = null;
          grow(r.ta); drawNoteBanner(r);
        }}),
        h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Keep mine', onclick: () => {
          r.base = r.conflict; r.conflict = null; drawNoteBanner(r); saveNote(r);
        }})));
    } else if (r.error) {
      r.banner.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'alert'},
        h('span', {text: 'Not saved: ' + r.error}),
        h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Try again', onclick: () => saveNote(r)})));
    }
  }
  function saveNote(r) {
    clearTimeout(r.timer);
    r.timer = null;
    if (!canNote() || r.conflict != null) return Promise.resolve();
    if (r.saving) { r.again = true; return r.saving; }
    const text = r.ta.value;
    if (text === r.base) { r.dirty = false; return Promise.resolve(); }
    const sentBase = r.base;
    r.saving = PM.api('PUT', '/meetings/' + r.mid + '/agenda/' + r.aid + '/notes', {notes: text, base: sentBase}).then(resp => {
      r.base = typeof resp.notes === 'string' ? resp.notes : text;
      r.error = '';
      adoptRev(resp);
    }, e => {
      if (e.status === 409 && e.data && typeof e.data.current === 'string') r.conflict = e.data.current;
      else if (e.status === 404) r.error = 'this agenda item was removed.';
      else r.error = e.message;
    }).then(() => {
      r.saving = null;
      r.dirty = r.ta.value !== r.base;
      drawNoteBanner(r);
      const again = r.again;
      r.again = false;
      if (r.dirty && r.conflict == null && !r.error) r.timer = setTimeout(() => saveNote(r), again ? 200 : 1200);
      else if (!r.dirty && r.pending != null && document.activeElement !== r.ta) applyRemote(r);
    });
    return r.saving;
  }
  function flushNote(r) {
    if (r.saving) return r.saving.then(() => (r.ta.value !== r.base && r.conflict == null && !r.error) ? saveNote(r) : null);
    if (r.ta.value !== r.base && r.conflict == null) return saveNote(r);
    return Promise.resolve();
  }
  const flushAllNotes = () => Promise.all(Array.from(agendaNotes.values()).map(flushNote));
  function dropNotes(keepMid) {
    agendaNotes.forEach((r, k) => { if (r.mid !== keepMid) { clearTimeout(r.timer); agendaNotes.delete(k); } });
  }
  window.addEventListener('pagehide', () => {
    agendaNotes.forEach(r => {
      if (!canNote() || r.saving || r.conflict != null || r.ta.value === r.base) return;
      try {
        fetch('/api/projects/' + PM.pid + '/meetings/' + (+r.mid) + '/agenda/' + (+r.aid) + '/notes', {
          method: 'PUT', keepalive: true, credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
          body: JSON.stringify({notes: r.ta.value, base: r.base})}).catch(() => {});
      } catch (e) { /* too large for keepalive: nothing more to do here */ }
    });
  });
  window.addEventListener('beforeunload', e => {
    let bad = false;
    agendaNotes.forEach(r => { if ((r.conflict != null || r.error) && r.ta.value !== r.base) bad = true; });
    if (bad) { e.preventDefault(); e.returnValue = ''; }
  });

  /* ═══ Tab: Meetings ════════════════════════════════════════════════════ */
  const tab = (function () {
    let pane = null, listBox = null, detailBox = null;
    let pastAll = false;
    // The open meeting: {id, data (GET shape), seq}
    let cur = null, openSeq = 0;
    let parts = null;          // detail containers: {head, att, agenda, notes, actions, ai}
    let editor = null, editorNote = null, editorGen = 0;
    let aiTimer = null;
    const dismissed = new Map();          // meeting id → Set of suggestion texts (this page only)

    function mount(el) {
      pane = el;
      listBox = h('div', {class: 'pm-mt-listview'});
      detailBox = h('div', {class: 'pm-mt-detail', hidden: true});
      put(pane, listBox, detailBox);
      // (A marked line's "✓ Task" badge and its click are the editor
      // component's — projects_docs.js.)
    }

    /* ── List ────────────────────────────────────────────────────────────── */
    // A row is a <button>; a Join link can't live inside it (no links in
    // buttons), so upcoming meetings with a Teams link get it beside the row.
    function row(m) {
      const b = rowButton(m);
      const isPast = m.status !== 'scheduled' || m.meeting_date < todayIso();
      const join = isPast ? null : joinLink(m.join_url);
      if (!join) return b;
      join.dataset.fk = 'join' + m.id;
      return h('div', {class: 'pm-mt-rowwrap'}, b, join);
    }
    function rowButton(m) {
      const sh = m.show_id ? showById(m.show_id) : null;
      const att = (m.attendee_user_ids || []).length + (m.attendee_contact_ids || []).length;
      const isPast = m.status !== 'scheduled' || m.meeting_date < todayIso();
      return h('button', {type: 'button', class: 'pm-row pm-mt-row' + (m.status === 'cancelled' ? ' is-cancelled' : ''),
                          data: {fk: 'mt' + m.id}, onclick: () => openDetail(m.id)},
        h('span', {class: 'pm-mt-date', 'aria-hidden': 'true'},
          h('span', {class: 'wd', text: weekdayName(m.meeting_date).slice(0, 3)}),
          h('span', {class: 'dd', text: String((parseIso(m.meeting_date) || new Date()).getDate())})),
        h('span', {class: 'pm-row-main'},
          h('span', {class: 'pm-row-title'}, m.title,
            m.series_id ? h('span', {class: 'pm-glyph pm-mt-series', title: 'Part of a repeating series', 'aria-label': 'Repeats', role: 'img', text: '↻'}) : null),
          h('span', {class: 'pm-row-sub pm-mt-sub'},
            h('span', {text: meetingWhen(m)}),
            m.location ? h('span', {text: m.location}) : null,
            att ? h('span', {text: plural(att, 'attendee')}) : null,
            m.action_count ? h('span', {text: m.open_action_count + '/' + m.action_count + ' action items open'}) : null)),
        sh ? h('span', {class: 'pm-chip pm-mt-showchip', title: 'Show: ' + sh.name}, h('span', {text: sh.name})) : null,
        m.has_notes ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Notes'}) : null,
        m.status !== 'scheduled' ? statusPill(m.status) : (isPast ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Past'}) : null));
    }
    function drawList() {
      if (!pane) return;
      keepFocus(listBox, () => {
        clear(listBox);
        const all = PM.state.meetings || [];
        const today = todayIso();
        const up = all.filter(m => m.status === 'scheduled' && m.meeting_date >= today);
        const past = all.filter(m => !(m.status === 'scheduled' && m.meeting_date >= today)).slice().reverse();
        const acts = h('div', {class: 'pm-toolbar-right'},
          h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Call a meeting from groups…', data: {fk: 'callg'},
                       onclick: () => PM.callMeeting({groups: []})}),
          h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: '+ New meeting', data: {fk: 'newm'},
                       onclick: () => PM.newMeeting()}));
        acts.hidden = !canEdit();
        listBox.appendChild(h('div', {class: 'pm-toolbar'},
          h('span', {class: 'pm-note', text: all.length ? plural(up.length, 'upcoming meeting') : ''}), acts));
        if (!all.length) {
          listBox.appendChild(h('div', {class: 'form-section'}, h('div', {class: 'pm-empty'}, 'No meetings yet.',
            h('span', {class: 'pm-empty-sub', text: 'Production meetings, check-ins, site walks — with an agenda built from tasks, shared notes and action items.'}),
            canEdit() ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Schedule the first meeting',
                                                    data: {fk: 'new1'}, onclick: () => PM.newMeeting()})) : null)));
          return;
        }
        const upList = h('div', {class: 'pm-list'});
        up.forEach(m => upList.appendChild(row(m)));
        if (!up.length) upList.appendChild(h('p', {class: 'pm-empty', text: 'No upcoming meetings.'}));
        listBox.appendChild(h('div', {class: 'form-section pm-mt-sec'},
          h('div', {class: 'form-section-header'}, h('span', {text: 'Upcoming'})), upList));
        if (past.length) {
          const pl = h('div', {class: 'pm-list'});
          (pastAll ? past : past.slice(0, 10)).forEach(m => pl.appendChild(row(m)));
          if (past.length > 10) {
            pl.appendChild(h('button', {type: 'button', class: 'pm-row', data: {fk: 'pastmore'}, onclick: () => { pastAll = !pastAll; drawList(); }},
              h('span', {class: 'pm-row-main pm-note', text: pastAll ? 'Show fewer' : 'Show all ' + past.length + ' past meetings'})));
          }
          listBox.appendChild(h('div', {class: 'form-section pm-mt-sec'},
            h('div', {class: 'form-section-header'}, h('span', {text: 'Past'})), pl));
        }
      });
    }

    /* ── Detail ──────────────────────────────────────────────────────────── */
    function showList() {
      leaveDetail().then(ok => {
        if (!ok) return;
        cur = null;
        detailBox.hidden = true;
        listBox.hidden = false;
        drawList();
      });
    }
    // Leaving a meeting: save what is typed (notes + agenda notes) first.
    async function leaveDetail() {
      stopAi();
      if (!cur) return true;
      await flushAllNotes().catch(() => {});
      const mid = cur.id;
      let unsaved = false;
      agendaNotes.forEach(r => { if (r.mid === mid && (r.conflict != null || r.error) && r.ta.value !== r.base) unsaved = true; });
      if (unsaved) {
        const ok = await PM.confirm('Some agenda notes could not be saved. Leave them and lose the changes?', 'Discard changes');
        if (!ok) return false;
      }
      if (editor) {
        if (typeof editor.leave === 'function') {
          // The component's own "flush, then ask before losing text".
          let ok = true;
          try { ok = await editor.leave(); } catch (e) { ok = true; }
          if (!ok) return false;
        } else {
          try { await editor.flush(); } catch (e) { /* the editor shows its own error */ }
          if (editor.isDirty && editor.isDirty()) {
            const ok = await PM.confirm('The meeting notes have changes that could not be saved. Leave them and lose the changes?', 'Discard changes');
            if (!ok) return false;
          }
        }
      }
      destroyEditor();
      return true;
    }
    function destroyEditor() {
      editorGen++;
      if (editor) { try { editor.destroy(); } catch (e) { /* already gone */ } }
      editor = null;
      editorNote = null;
    }
    async function openDetail(id, force) {
      id = +id;
      if (cur && cur.id === id && !force) { listBox.hidden = true; detailBox.hidden = false; return; }
      if (cur && cur.id !== id && !(await leaveDetail())) return;
      const my = ++openSeq;
      let j;
      try { j = await PM.api('GET', '/meetings/' + id); }
      catch (e) {
        if (my !== openSeq) return;
        PM.toast(e.status === 404 ? 'That meeting no longer exists.' : e.message, true);
        if (!cur) { detailBox.hidden = true; listBox.hidden = false; drawList(); }
        return;
      }
      if (my !== openSeq) return;
      show(j.meeting);
    }
    // A write answered with the full meeting (or just an id): open it.
    function opened(meeting, id) {
      if (PM.activeTab !== 'meetings') {
        PM.setTab('meetings', {meeting: +(meeting ? meeting.id : id)});
        return;
      }
      if (meeting) {
        if (cur && cur.id !== meeting.id) leaveDetail().then(ok => { if (ok) show(meeting); });
        else show(meeting);
      } else if (id) openDetail(id, true);
    }
    function show(meeting) {
      if (!meeting) return;
      const fresh = !cur || cur.id !== meeting.id;
      cur = {id: meeting.id, data: meeting};
      dropNotes(meeting.id);
      listBox.hidden = true;
      detailBox.hidden = false;
      if (fresh || !parts) buildDetail();
      drawDetail();
      if (fresh && detailBox.getBoundingClientRect().top < 0) detailBox.scrollIntoView({block: 'start'});
    }
    let agendaDeferred = false;
    const editingAgenda = () => {
      const a = document.activeElement;
      return !!(parts && a && parts.agenda.contains(a) && a.matches('textarea, input, select'));
    };
    function buildDetail() {
      destroyEditor();
      clear(detailBox);
      parts = {
        back: h('button', {type: 'button', class: 'pm-link-btn pm-mt-back', text: '← Meetings', data: {fk: 'back'}, onclick: showList}),
        head: h('div', {class: 'pm-mt-head'}),
        att: h('div', {class: 'form-section-body pm-mt-att'}),
        agenda: h('div', {class: 'pm-mt-agenda'}),
        agendaActs: h('span', {class: 'pm-h-actions'}),
        notes: h('div', {class: 'pm-mt-notes'}),
        actions: h('div', {class: 'pm-mt-actions'}),
        actionActs: h('span', {class: 'pm-h-actions'}),
        ai: h('div', {class: 'form-section pm-mt-ai', hidden: true}),
        online: h('div', {class: 'form-section pm-mt-online', hidden: true}),
      };
      const agendaBox = parts.agenda;
      agendaBox.addEventListener('focusout', () => setTimeout(() => {
        if (!agendaDeferred || !parts || parts.agenda !== agendaBox || !cur || editingAgenda()) return;
        agendaDeferred = false;
        keepFocus(detailBox, () => drawAgenda(cur.data));
      }, 0));
      const sec = (title, body, acts, cls) => h('div', {class: 'form-section' + (cls ? ' ' + cls : '')},
        h('div', {class: 'form-section-header'}, h('span', {text: title}), acts || null), body);
      put(detailBox, parts.back, parts.head,
        h('div', {class: 'pm-cols pm-mt-cols'},
          h('div', null, sec('Agenda', parts.agenda, parts.agendaActs), sec('Notes', parts.notes, null, 'pm-mt-notes-sec')),
          h('div', null, parts.online, sec('Attendees', parts.att), sec('Action items', parts.actions, parts.actionActs), parts.ai)));
    }
    function drawDetail() {
      if (!cur || !parts) return;
      const m = cur.data;
      keepFocus(detailBox, () => {
        drawHead(m);
        drawOnline(m);
        drawAttendees(m);
        if (editingAgenda()) {
          // Never rebuild what the person is in (a note, a status select, a
          // due date): server note text is parked / applied in place, and
          // the agenda redraws when the focus leaves it.
          agendaDeferred = true;
          (m.agenda || []).forEach(a => agendaNote(m.id, a));
        } else {
          agendaDeferred = false;
          drawAgenda(m);
        }
        drawActions(m);
        drawAi(m);
      });
      drawNotes(m);
    }

    function drawHead(m) {
      const sh = m.show_id ? showById(m.show_id) : null;
      const box = clear(parts.head);
      const meta = h('div', {class: 'pm-mt-meta'},
        statusPill(m.status),
        h('span', {class: 'pm-mt-when', text: weekdayName(m.meeting_date) + ', ' + PM.fmtDate(m.meeting_date) +
                                             (m.start_time ? ' · ' + timeRange(m.start_time, m.end_time) : '')}),
        m.location ? h('span', {class: 'pm-mt-loc', text: m.location}) : null,
        sh ? h('a', {class: 'pm-chip no-prefetch', href: '/shows/' + (+sh.id), target: '_blank', rel: 'noopener',
                     title: 'Open the show in a new tab'}, h('span', {text: 'Show: ' + sh.name}))
           : (m.show_id ? h('span', {class: 'pm-chip', text: 'A show not linked to this project'}) : null));
      let series = null;
      if (m.series_id && m.series) {
        const s = m.series;
        const label = (FREQ_LABEL[s.freq] || 'Repeating') + (s.freq === 'monthly' ? ' on the ' + nthWeekday(s.start_date) : '') +
          (s.until_date ? ' until ' + PM.fmtDate(s.until_date) : (s.occurrences ? ' · ' + plural(s.occurrences, 'meeting') : ''));
        series = h('div', {class: 'pm-mt-series-line'},
          h('span', {class: 'pm-glyph pm-mt-series', role: 'img', 'aria-label': 'Repeats', title: 'Part of a repeating series', text: '↻'}),
          h('span', {text: label + (m.detached && m.status === 'scheduled' ? ' · this meeting was changed on its own' : '')}),
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: '‹ Previous', disabled: !m.prev_id, data: {fk: 'prev'},
                       onclick: () => { if (m.prev_id) openDetail(m.prev_id); }}),
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Next ›', disabled: !m.next_id, data: {fk: 'next'},
                       onclick: () => { if (m.next_id) openDetail(m.next_id); }}));
      }
      const acts = h('div', {class: 'pm-mt-head-acts'});
      if (canEdit()) {
        put(acts, h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Edit', data: {fk: 'edit'},
                                 onclick: () => meetingDialog(cur.data, {})}));
        if (m.status === 'held') put(acts, h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Reopen', data: {fk: 'reopen'},
                                                       onclick: e => setStatus(e.currentTarget, 'scheduled')}));
        else if (m.status === 'scheduled') put(acts, h('button', {type: 'button', class: 'btn btn-sm btn-primary', text: 'Mark held', data: {fk: 'held'},
                                      title: 'Freezes each agenda task’s state beside the live one',
                                      onclick: e => setStatus(e.currentTarget, 'held')}));
        if (m.status === 'cancelled') put(acts, h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Un-cancel', data: {fk: 'uncancel'},
                                                            onclick: e => setStatus(e.currentTarget, 'scheduled')}));
        else if (m.status === 'scheduled') put(acts, h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Cancel meeting', data: {fk: 'cancel'},
                                                                 onclick: e => cancelMeeting(e.currentTarget)}));
        put(acts, h('button', {type: 'button', class: 'btn btn-sm btn-danger-ghost', text: 'Delete', data: {fk: 'del'},
                                 onclick: deleteMeeting}));
      }
      put(box, h('div', {class: 'pm-mt-title-row'}, h('h2', {class: 'pm-mt-title', text: m.title}), acts), meta, series,
        m.status === 'held' && m.held_at ? h('p', {class: 'pm-note', text: 'Held — the agenda shows each task as it was then and as it is now.'}) : null);
    }

    // The Teams card (3.76.0): Join (only the server-parsed, allow-listed
    // link), Meeting ID / Passcode with Copy, dial-ins as tel: links, and the
    // whole pasted invite on demand (textContent, pre-wrap). Anyone who can
    // view the meeting sees it — it is project data.
    let onlineOpenFor = null;            // meeting id whose full text is shown
    function drawOnline(m) {
      const box = clear(parts.online);
      const text = m.online_info || '';
      box.hidden = !text.trim();
      if (box.hidden) return;
      const o = m.online || {};
      const isTeams = o.provider === 'teams' || !!o.join_url;
      const body = h('div', {class: 'form-section-body pm-mt-online-body'});
      const join = joinLink(o.join_url, 'Join Teams meeting', 'btn btn-primary btn-sm pm-mt-join-btn no-prefetch');
      if (join) {
        join.dataset.fk = 'join';
        put(body, h('div', {class: 'pm-mt-online-join'}, join,
          m.status !== 'scheduled' ? h('span', {class: 'pm-note', text: m.status === 'cancelled' ? 'This meeting was cancelled.' : 'This meeting was held.'}) : null));
      }
      const kv = (label, value, fk) => h('div', {class: 'pm-mt-online-kv'},
        h('span', {class: 'k', text: label}), h('span', {class: 'v', text: value}),
        h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Copy', data: {fk},
                     'aria-label': 'Copy ' + label, onclick: () => copyText(value, label)}));
      if (o.meeting_id) body.appendChild(kv('Meeting ID', o.meeting_id, 'cpid'));
      if (o.passcode) body.appendChild(kv('Passcode', o.passcode, 'cppw'));
      if ((o.dial || []).length) {
        const ul = h('ul', {class: 'pm-mt-online-dial'});
        o.dial.forEach(dl => {
          const tel = typeof dl.tel === 'string' && /^tel:[0-9+,]+$/.test(dl.tel) ? dl.tel : '';
          ul.appendChild(h('li', null,
            tel ? h('a', {class: 'no-prefetch', href: tel, text: dl.number}) : h('span', {text: dl.number}),
            dl.label ? h('span', {class: 'pm-note', text: ' ' + dl.label}) : null));
        });
        put(body, h('div', {class: 'pm-mt-online-sub', text: 'Dial in by phone'}), ul);
      }
      if (o.conference_id) body.appendChild(kv('Phone conference ID', o.conference_id, 'cpconf'));
      if (!join && !o.meeting_id && !(o.dial || []).length) {
        body.appendChild(h('p', {class: 'pm-note', text: isTeams ? 'No join link found in the pasted text.' : 'The details as entered:'}));
      }
      const open = onlineOpenFor === m.id || (!join && !o.meeting_id && !(o.dial || []).length);
      const full = h('div', {class: 'pm-mt-online-full', text: text, hidden: !open});
      const tog = h('button', {type: 'button', class: 'pm-link-btn', data: {fk: 'onlinefull'},
                               text: open ? 'Hide full invite text' : 'Show full invite text', 'aria-expanded': open ? 'true' : 'false',
                               onclick: () => { onlineOpenFor = onlineOpenFor === m.id ? null : m.id; keepFocus(parts.online, () => drawOnline(cur.data)); }});
      put(body, tog, full);
      put(box, h('div', {class: 'form-section-header'}, h('span', {text: isTeams ? 'Teams' : 'Online meeting'})), body);
    }

    function setStatus(btn, status) {
      if (!canEdit() || !cur) return;
      const m = cur.data;
      busy(btn, PM.api('PUT', '/meetings/' + m.id, {status})).then(resp => {
        if (resp.meeting && cur && cur.id === m.id) cur.data = resp.meeting;   // the 'state' redraw draws the answer
        wrote(resp);
        if (resp.meeting && cur && cur.id === m.id) show(resp.meeting);
        if (!resp.unchanged) PM.toast(status === 'held' ? '✓ Marked held' : status === 'cancelled' ? '✓ Meeting cancelled' : '✓ Meeting reopened');
      }, say);
    }
    function cancelMeeting(btn) {
      if (!canEdit() || !cur) return;
      PM.confirm('Cancel “' + cur.data.title + '” on ' + PM.fmtDate(cur.data.meeting_date) + '? Attendees are notified. Its notes and agenda are kept.', 'Cancel meeting')
        .then(ok => { if (ok) setStatus(btn, 'cancelled'); });
    }
    async function deleteMeeting() {
      if (!canEdit() || !cur) return;
      const m = cur.data;
      let scope = 'one';
      const kept = ' Its notes are kept as an ordinary note and its action items stay as tasks.';
      if (m.series_id) {
        scope = await PM.choose('Delete “' + m.title + '” on ' + PM.fmtDate(m.meeting_date) + '?' + kept +
          ' Held meetings of the series are never deleted with “following”.',
          [{label: 'This meeting', value: 'one', kind: 'danger'}, {label: 'This and following', value: 'following', kind: 'danger'}]);
        if (!scope) return;
      } else if (!(await PM.confirm('Delete the meeting “' + m.title + '”?' + kept, 'Delete'))) return;
      if (!cur || cur.id !== m.id) return;
      await flushAllNotes().catch(() => {});
      if (editor) { try { await editor.flush(); } catch (e) { /* shown by the editor */ } }
      PM.api('DELETE', '/meetings/' + m.id + '?scope=' + (scope === 'following' ? 'following' : 'one')).then(resp => {
        destroyEditor();
        dropNotes(-1);
        cur = null;
        wrote(resp);
        const n = (resp.deleted || []).length;
        PM.toast(n > 1 ? '✓ ' + n + ' meetings deleted' : '✓ Meeting deleted');
        detailBox.hidden = true;
        listBox.hidden = false;
        drawList();
      }, say);
    }

    function drawAttendees(m) {
      const box = clear(parts.att);
      const users = (m.attendees && m.attendees.users) || [];
      const contacts = (m.attendees && m.attendees.contacts) || [];
      if (!users.length && !contacts.length) {
        box.appendChild(h('p', {class: 'pm-empty', text: 'No attendees listed.' + (canEdit() ? ' Add them with Edit.' : '')}));
        return;
      }
      const ul = h('ul', {class: 'pm-mt-people'});
      users.forEach(u => ul.appendChild(h('li', null, h('span', {class: 'pm-mt-dot', 'aria-hidden': 'true'}), h('span', {text: PM.userName(u)}))));
      contacts.forEach(c => {
        const con = (PM.state.contacts || []).find(x => x.id === c);
        ul.appendChild(h('li', null, h('span', {class: 'pm-mt-dot is-contact', 'aria-hidden': 'true'}),
          h('span', {text: PM.contactName(c)}), con && con.company ? h('span', {class: 'pm-note', text: ' · ' + con.company}) : null,
          h('span', {class: 'pm-badge pm-badge-muted', text: 'Contact'})));
      });
      box.appendChild(ul);
    }

    /* ── Agenda ─────────────────────────────────────────────────────────── */
    function agendaPut(btn, items, extra) {
      if (!canEdit() || !cur) return Promise.resolve();
      const mid = cur.id;
      // base = the agenda this list was built from; the server refuses (409)
      // a list built on an agenda that has changed since.
      const base = (cur.data.agenda || []).map(a => a.id);
      return busy(btn, PM.api('PUT', '/meetings/' + mid + '/agenda', Object.assign({items, base}, extra || {}))).then(resp => {
        if (resp.meeting && cur && cur.id === mid) cur.data = resp.meeting;
        wrote(resp);
        if (resp.meeting && cur && cur.id === mid) show(resp.meeting);
        if (extra && extra.refresh_groups) PM.toast(resp.added ? '✓ ' + plural(resp.added, 'task') + ' added from the groups' : 'No new open tasks in those groups.');
        return resp;
      }, e => {
        say(e);
        if (e) e.told = true;
        if (cur && cur.id === mid) {
          if (e && e.status === 409 && e.data && e.data.meeting && e.data.meeting.id === mid) show(e.data.meeting);
          else refetch();
        }
        throw e;
      });
    }
    const itemsOf = m => (m.agenda || []).map(a => ({id: a.id}));
    function moveItem(btn, i, delta) {
      const items = itemsOf(cur.data), j = i + delta;
      if (j < 0 || j >= items.length) return;
      const t = items[i]; items[i] = items[j]; items[j] = t;
      agendaPut(btn, items).catch(() => {});
    }
    function removeItem(btn, i) {
      const items = itemsOf(cur.data);
      items.splice(i, 1);
      agendaPut(btn, items).catch(() => {});
    }
    function snapLine(snap, t) {
      const parts2 = [];
      if (t && t.status === snap.status && (t.due_date || null) === (snap.due_date || null)) {
        parts2.push('At the meeting: ' + ((PM.STATUS[snap.status] || {}).label || snap.status) + ' — unchanged since');
        if (snap.assignee_names && snap.assignee_names.length) parts2.push('then: ' + snap.assignee_names.join(', '));
        return parts2.join(' · ');
      }
      const was = (PM.STATUS[snap.status] || {}).label || snap.status || '';
      const now = t ? ((PM.STATUS[t.status] || {}).label || t.status) : 'deleted';
      parts2.push('was: ' + was + (snap.due_date ? ', due ' + PM.fmtDate(snap.due_date) : '') + ' → now: ' + now +
                  (t && t.due_date ? ', due ' + PM.fmtDate(t.due_date) : ''));
      if (snap.assignee_names && snap.assignee_names.length) parts2.push('then: ' + snap.assignee_names.join(', '));
      return parts2.join(' · ');
    }
    function drawAgenda(m) {
      const box = clear(parts.agenda);
      const acts = clear(parts.agendaActs);
      const items = m.agenda || [];
      if (canEdit()) {
        put(acts,
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: '+ Item', data: {fk: 'ag-add'},
                       onclick: () => textDialog('Add an agenda item', '', t => agendaPut(null, itemsOf(cur.data).concat([{text: t}])))}),
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: '+ Tasks', data: {fk: 'ag-task'},
                       onclick: () => pickTasks((cur.data.agenda || []).map(a => a.task_id).filter(Boolean),
                                                ids => agendaPut(null, itemsOf(cur.data).concat(ids.map(id => ({task_id: id})))).catch(() => {}))}),
          (m.agenda_groups || []).length ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Refresh from groups', data: {fk: 'ag-ref'},
                                                       title: 'Add the open tasks of: ' + m.agenda_groups.join(', '),
                                                       onclick: e => agendaPut(e.currentTarget, itemsOf(cur.data), {refresh_groups: true}).catch(() => {})}) : null);
      }
      if ((m.agenda_groups || []).length) {
        box.appendChild(h('p', {class: 'pm-note pm-mt-groups'}, 'Standing groups: ',
          m.agenda_groups.map(g => h('span', {class: 'pm-badge pm-badge-muted', text: g}))));
      }
      if (!items.length) {
        box.appendChild(h('p', {class: 'pm-empty', text: 'Nothing on the agenda yet.' + (canEdit() ? ' Add items or tasks.' : '')}));
        return;
      }
      const ol = h('ol', {class: 'pm-mt-items'});
      items.forEach((a, i) => {
        const t = a.task_id ? PM.taskById(a.task_id) : null;
        const li = h('li', {class: 'pm-mt-item' + (a.task_id ? ' is-task' : '')});
        const top = h('div', {class: 'pm-mt-item-top'}, h('span', {class: 'pm-mt-num', text: (i + 1) + '.'}));
        if (a.task_id && t) {
          const st = h('select', {class: 'pm-status ' + (PM.STATUS[t.status] || PM.STATUS.todo).cls, 'aria-label': 'Status of ' + t.title,
                                  disabled: !canSetStatus(t), data: {fk: 'ags' + a.id}},
                       Object.keys(PM.STATUS).map(k => h('option', {value: k, text: PM.STATUS[k].label})));
          st.value = t.status;
          st.addEventListener('change', () => {
            if (!canSetStatus(t)) { st.value = t.status; return; }
            PM.saveTask(t.id, {status: st.value}).catch(() => { st.value = (PM.taskById(t.id) || t).status; });
          });
          const main = h('div', {class: 'pm-mt-item-main'},
            h('button', {type: 'button', class: 'pm-link-btn pm-mt-item-title', text: t.title, data: {fk: 'agt' + a.id},
                         onclick: () => PM.openTask(t.id)}),
            h('span', {class: 'pm-row-sub'}, [t.group_name, PM.assigneeText(t)].filter(Boolean).join(' · ')));
          let due;
          if (canEdit()) {
            due = h('input', {type: 'date', class: 'field-input pm-mt-due', 'aria-label': 'Due date of ' + t.title, data: {fk: 'agd' + a.id}});
            due.value = t.due_date || '';
            due.addEventListener('change', () => {
              if (!canEdit()) { due.value = t.due_date || ''; return; }
              PM.saveTask(t.id, {due_date: due.value || null}).catch(() => { due.value = (PM.taskById(t.id) || t).due_date || ''; });
            });
          } else {
            const over = t.due_date && t.status !== 'done' && t.due_date < todayIso();
            due = h('span', {class: 'pm-row-date' + (over ? ' is-over' : ''), text: t.due_date ? 'due ' + PM.fmtDate(t.due_date) : 'no due date'});
          }
          put(top, main, st, due);
        } else if (a.task_id || (a.snapshot && !a.task_id)) {
          put(top, h('div', {class: 'pm-mt-item-main'}, h('span', {class: 'pm-mt-item-title is-gone', text: a.text || 'A task'}),
            h('span', {class: 'pm-badge pm-badge-muted', text: 'Task deleted'})));
        } else {
          put(top, h('div', {class: 'pm-mt-item-main'}, h('span', {class: 'pm-mt-item-text', text: a.text})));
        }
        if (canEdit()) {
          const ctl = h('span', {class: 'pm-mt-item-ctl'},
            h('button', {type: 'button', class: 'pm-link-btn', text: '↑', title: 'Move up', 'aria-label': 'Move up', disabled: i === 0, data: {fk: 'agu' + a.id},
                         onclick: e => moveItem(e.currentTarget, i, -1)}),
            h('button', {type: 'button', class: 'pm-link-btn', text: '↓', title: 'Move down', 'aria-label': 'Move down', disabled: i === items.length - 1,
                         data: {fk: 'agn' + a.id}, onclick: e => moveItem(e.currentTarget, i, 1)}),
            !a.task_id ? h('button', {type: 'button', class: 'pm-link-btn', text: 'Edit', title: 'Edit this item', data: {fk: 'age' + a.id},
                                      onclick: () => textDialog('Edit agenda item', a.text, txt => {
                                        const its = itemsOf(cur.data);
                                        const k = its.findIndex(x => x.id === a.id);
                                        if (k < 0) throw new Error('That agenda item was removed.');
                                        its[k] = {id: a.id, text: txt};
                                        return agendaPut(null, its);
                                      })}) : null,
            h('button', {type: 'button', class: 'pm-link-btn pm-mt-x', text: '×', title: 'Remove from the agenda', 'aria-label': 'Remove from the agenda',
                         data: {fk: 'agx' + a.id}, onclick: e => removeItem(e.currentTarget, i)}));
          put(top, ctl);
        }
        li.appendChild(top);
        if (a.snapshot && a.task_id) li.appendChild(h('p', {class: 'pm-mt-snap', text: snapLine(a.snapshot, t)}));
        const r = agendaNote(m.id, a);
        if (canNote() || r.ta.value) {
          put(li, r.ta, r.banner);
          drawNoteBanner(r);
        }
        ol.appendChild(li);
      });
      box.appendChild(ol);
      // Agenda notes whose items left the agenda are forgotten (after their save).
      const live = new Set(items.map(a => a.id));
      agendaNotes.forEach((r, k) => { if (r.mid === m.id && !live.has(k) && !r.saving && r.ta.value === r.base) agendaNotes.delete(k); });
      Array.from(ol.querySelectorAll('textarea')).forEach(grow);
    }

    /* ── Notes (the embedded rich-text editor) ──────────────────────────── */
    function drawNotes(m) {
      const host = parts.notes;
      if (editor && editorNote === m.note_id) return;          // never rebuilt under the person's hands
      if (editor && editorNote !== m.note_id) {
        // The note was replaced (unlinked / recreated elsewhere): a fresh editor.
        destroyEditor();
      }
      clear(host);
      if (typeof PM.noteEditor !== 'function') {
        host.appendChild(h('p', {class: 'pm-empty', text: 'Meeting notes are not available yet.'}));
        return;
      }
      if (!m.note_id) {
        if (!canNote()) { host.appendChild(h('p', {class: 'pm-empty', text: 'No notes for this meeting.'})); return; }
        host.appendChild(h('div', {class: 'pm-empty'}, 'No notes yet.',
          h('span', {class: 'pm-empty-sub', text: 'Everyone on the project can write in them, viewers too.'}),
          h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Start the notes', data: {fk: 'note-start'},
                                      onclick: e => startNotes(e.currentTarget)}))));
        return;
      }
      mountEditor(m.note_id);
    }
    function startNotes(btn) {
      if (!canNote() || !cur) return;
      const mid = cur.id;
      busy(btn, PM.api('POST', '/meetings/' + mid + '/note')).then(resp => {
        // A new note changes the bundle's counts (Notes tab badge) and the
        // meeting's has_notes: reload, as a note added on the Notes tab does.
        if (resp && resp.created) PM.reload().catch(() => {}); else adoptRev(resp);
        if (!cur || cur.id !== mid) return;
        cur.data.note_id = resp.note_id;
        drawNotes(cur.data);
      }, say);
    }
    function mountEditor(noteId) {
      const gen = ++editorGen;
      const host = clear(parts.notes);
      // "Make task" is shown only while PM.can.edit (show() is re-read on
      // every 'state'); viewers may still type in the notes (editable).
      const tools = [{key: 'maketask', label: 'Make task', title: 'Make a task from the selected text (or the line the cursor is on)',
                      run: () => makeTask(), show: () => canEdit()}];
      try {
        editor = PM.noteEditor({host, noteId, editable: () => canNote(), compact: true, poll: true, extraTools: tools,
                                onSelectionTask: () => makeTask()});
        editorNote = noteId;
      } catch (e) {
        editor = null; editorNote = null;
        if (gen === editorGen) clear(host).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: 'The notes could not be shown.'}));
      }
    }
    // The selected text (or the caret's line) → the task dialog, pre-filled;
    // once the task exists, that line is marked (data-task) and saved.
    // The selection is taken BEFORE anything else (the dialog takes the
    // focus) and handed back to markLine whole.
    async function makeTask() {
      if (!canEdit() || !cur || !editor) return;
      const ed = editor, mid = cur.id;
      let sel = null;
      try { sel = ed.selection(); } catch (e) { sel = null; }
      const text = (sel && sel.text) || '';
      const titleText = cut(fold(text), 200);
      if (!titleText) { PM.toast('Select some text in the notes (or put the cursor on a line) first.', true); return; }
      try { await ed.flush(); } catch (e) { /* the editor shows its own error */ }
      const prefill = {title: titleText, meeting_id: mid};
      // The full line goes to the description when the title had to shorten it.
      if (text.length > 200 || /\n/.test(text)) prefill.description = text.slice(0, 10000);
      PM.newTask(prefill, {onCreated: resp => {
        const id = resp && resp.id;
        if (id && editor === ed) { try { ed.markLine(id, sel); } catch (e) { /* the link is in the DB (meeting_id) anyway */ } }
        if (cur && cur.id === mid) refetch();
      }});
    }

    /* ── Action items ───────────────────────────────────────────────────── */
    function itemRow(r, fkp) {
      const t = PM.taskById(r.id) || r;
      const over = t.due_date && t.status !== 'done' && t.due_date < todayIso();
      return h('button', {type: 'button', class: 'pm-row', data: {fk: fkp + r.id}, onclick: () => PM.openTask(r.id)},
        taskPill(t.status),
        h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: t.title}),
          PM.assigneeText(t) ? h('span', {class: 'pm-row-sub', style: 'display:block', text: PM.assigneeText(t)}) : null),
        t.due_date ? h('span', {class: 'pm-row-date' + (over ? ' is-over' : ''), text: PM.fmtDate(t.due_date)}) : null);
    }
    function drawActions(m) {
      const box = clear(parts.actions);
      const acts = clear(parts.actionActs);
      if (canEdit()) acts.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: '+ Action item', data: {fk: 'act-add'},
        onclick: () => { const mid = cur.id; PM.newTask({meeting_id: mid}, {onCreated: () => { if (cur && cur.id === mid) refetch(); }}); }}));
      const items = (m.action_items || []).filter(r => PM.taskById(r.id) || r);
      const list = h('div', {class: 'pm-list'});
      items.forEach(r => list.appendChild(itemRow(r, 'ai')));
      if (!items.length) list.appendChild(h('p', {class: 'pm-empty', text: 'No action items yet.' + (canEdit() ? ' Select a line in the notes and choose “Make task”.' : '')}));
      box.appendChild(list);
      const carried = m.carried || [];
      if (carried.length) {
        const cl = h('div', {class: 'pm-list'});
        carried.forEach(r => cl.appendChild(itemRow(r, 'ca')));
        put(box, h('div', {class: 'pm-mt-subhead', text: 'Open items from earlier meetings in this series'}), cl);
      }
    }

    /* ── AI suggestions ─────────────────────────────────────────────────── */
    const LIVE = ['queued', 'running'];
    function stopAi() { clearTimeout(aiTimer); aiTimer = null; }
    function pollAi() {
      stopAi();
      if (!cur || !aiOn()) return;
      const mid = cur.id;
      aiTimer = setTimeout(async () => {
        aiTimer = null;
        if (!cur || cur.id !== mid || PM.activeTab !== 'meetings') return;
        if (document.hidden) { pollAi(); return; }
        let j;
        try { j = await PM.api('GET', '/meetings/' + mid + '/ai'); }
        catch (e) { if (cur && cur.id === mid && e.status !== 404) pollAi(); return; }
        if (!cur || cur.id !== mid) return;
        cur.data.ai = j;
        whenFree(() => { if (cur && cur.id === mid) keepFocus(detailBox, () => drawAi(cur.data)); });
        if (LIVE.indexOf(j.status) >= 0) pollAi();
      }, 2000);
    }
    function drawAi(m) {
      const box = parts.ai;
      box.hidden = !aiOn();
      if (box.hidden) { stopAi(); return; }
      clear(box);
      const ai = m.ai || {status: 'none', items: []};
      const live = LIVE.indexOf(ai.status) >= 0;
      const gone = dismissed.get(m.id) || new Set();
      const taken = new Set((m.action_items || []).map(r => fold((PM.taskById(r.id) || r).title).toLowerCase()));
      const items = (ai.items || []).filter(it => !gone.has(it.text) && !taken.has(fold(it.text).toLowerCase()));
      const head = h('div', {class: 'form-section-header'}, h('span', {text: 'AI suggestions'}),
        h('span', {class: 'pm-h-actions'},
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: live ? 'Working…' : (ai.status === 'none' ? 'Suggest action items' : 'Suggest again'),
                       disabled: live, data: {fk: 'ai-go'}, onclick: e => askAi(e.currentTarget)}),
          (ai.items || []).length && !live ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Clear', data: {fk: 'ai-clear'},
                                                         onclick: e => clearAi(e.currentTarget)}) : null));
      const body = h('div', {class: 'form-section-body'});
      if (live) body.appendChild(h('p', {class: 'pm-loading', role: 'status', text: ai.stage || ai.message || 'Reading the notes…'}));
      else if (ai.status === 'error' || ai.status === 'interrupted' || ai.status === 'cancelled') {
        body.appendChild(h('p', {class: 'pm-note', role: 'alert', text: ai.message || 'The suggestions could not be made. Try again.'}));
      }
      if (ai.stale && items.length) body.appendChild(h('p', {class: 'pm-note', text: 'The notes changed since these were suggested.'}));
      if (items.length) {
        const ul = h('ul', {class: 'pm-mt-ai-list'});
        items.forEach((it, i) => {
          const owner = it.owner_id ? PM.userName(it.owner_id) : '';
          ul.appendChild(h('li', null,
            h('div', {class: 'pm-mt-ai-text', text: it.text}),
            (owner || it.due) ? h('div', {class: 'pm-row-sub', text: [owner, it.due ? 'due ' + PM.fmtDate(it.due) : ''].filter(Boolean).join(' · ')}) : null,
            h('div', {class: 'pm-mt-ai-acts'},
              h('button', {type: 'button', class: 'btn btn-xs btn-primary', text: 'Make task', data: {fk: 'aim' + i},
                           onclick: () => acceptAi(it)}),
              h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Dismiss', data: {fk: 'aid' + i},
                           onclick: () => dismissAi(it)}))));
        });
        body.appendChild(ul);
      } else if (!live && ai.status === 'done') {
        body.appendChild(h('p', {class: 'pm-empty', text: (ai.items || []).length ? 'Every suggestion was used or dismissed.' : 'No action items found in the notes.'}));
      } else if (!live && ai.status === 'none') {
        body.appendChild(h('p', {class: 'pm-note', text: 'Reads the meeting notes and suggests action items. Nothing is created until you choose “Make task”.'}));
      }
      put(box, head, body);
      if (live && !aiTimer) pollAi();
    }
    function askAi(btn) {
      if (!aiOn() || !cur) return;
      const mid = cur.id;
      const go = () => busy(btn, PM.api('POST', '/meetings/' + mid + '/ai')).then(resp => {
        adoptRev(resp);
        if (!cur || cur.id !== mid) return;
        dismissed.delete(mid);
        cur.data.ai = Object.assign({}, cur.data.ai || {}, {status: 'queued', stage: '', message: '', job_id: resp.job_id});
        drawAi(cur.data);
        pollAi();
      }, e => PM.toast(e.status === 404 ? 'AI is switched off.' : e.message, true));
      // The suggestions read the SAVED notes: save what is typed first.
      (editor ? Promise.resolve(editor.flush()).catch(() => {}) : Promise.resolve()).then(go);
    }
    function clearAi(btn) {
      if (!aiOn() || !cur) return;
      const mid = cur.id;
      busy(btn, PM.api('DELETE', '/meetings/' + mid + '/ai')).then(resp => {
        adoptRev(resp);
        if (!cur || cur.id !== mid) return;
        cur.data.ai = {status: 'none', items: [], stale: false};
        drawAi(cur.data);
      }, say);
    }
    function dismissAi(it) {
      if (!cur) return;
      if (!dismissed.has(cur.id)) dismissed.set(cur.id, new Set());
      dismissed.get(cur.id).add(it.text);
      keepFocus(detailBox, () => drawAi(cur.data));
    }
    function acceptAi(it) {
      if (!canEdit() || !cur) return;
      const mid = cur.id;
      const owner = it.owner_id && activeMembers().some(m => m.id === it.owner_id) ? [it.owner_id] : [];
      PM.newTask({title: cut(fold(it.text), 200), description: it.text, meeting_id: mid, assignee_ids: owner, due_date: it.due || null},
        {onCreated: () => {
          if (!dismissed.has(mid)) dismissed.set(mid, new Set());
          dismissed.get(mid).add(it.text);
          if (cur && cur.id === mid) refetch();
        }});
    }

    /* ── Keeping the open meeting current ───────────────────────────────── */
    let refetchSeq = 0;
    async function refetch() {
      if (!cur) return;
      const mid = cur.id, my = ++refetchSeq;
      let j;
      try { j = await PM.api('GET', '/meetings/' + mid); }
      catch (e) {
        if (my !== refetchSeq || !cur || cur.id !== mid) return;
        if (e.status === 404) {
          // Deleted by someone else: save nothing more into it.
          whenFree(() => {
            if (!cur || cur.id !== mid) return;
            PM.toast('That meeting was deleted.', true);
            destroyEditor(); dropNotes(-1); cur = null;
            detailBox.hidden = true; listBox.hidden = false; drawList();
          });
        }
        return;
      }
      if (my !== refetchSeq) return;
      whenFree(() => { if (cur && cur.id === mid) { cur.data = j.meeting; drawDetail(); } });
    }
    function onState(own) {
      if (!pane || PM.activeTab !== 'meetings') return;
      if (cur) { if (!own) refetch(); else drawDetail(); }   // live task state on the agenda comes from the bundle
      else drawList();
    }
    let waiting = false;
    PM.on('state', () => {
      const own = ownWrite;
      if (own && quietWrite) return;
      if (waiting) return;
      if (!blocked()) { onState(own); return; }
      waiting = true;
      const tick = () => { if (blocked()) { setTimeout(tick, 700); return; } waiting = false; onState(false); };
      setTimeout(tick, 700);
    });

    return {
      opened,
      api: {
        mount,
        show(params) {
          const want = params && params.meeting;
          if (want) { openDetail(want, true); return; }
          if (cur) { listBox.hidden = true; detailBox.hidden = false; refetch(); }
          else { detailBox.hidden = true; listBox.hidden = false; drawList(); }
        },
        hide() {
          stopAi();
          flushAllNotes().catch(() => {});
          // The note editor saves now and is dropped; coming back builds a
          // fresh one (it polls only while it is on screen).
          if (editor) {
            const ed = editor, gen = editorGen;
            Promise.resolve(ed.flush()).catch(() => {}).then(() => {
              if (gen === editorGen && editor === ed && PM.activeTab !== 'meetings') {
                if (ed.isDirty && ed.isDirty()) return;      // kept: its text is still unsaved
                destroyEditor();
              }
            });
          }
        },
      },
    };
  })();

  PM.openMeeting = function (id) {
    id = +id;
    if (!id) return;
    if (PM.state && PM.state.meetings && !PM.meetingById(id)) { PM.toast('That meeting no longer exists.', true); return; }
    PM.setTab('meetings', {meeting: id});
  };

  PM.registerTab('meetings', tab.api);
})();
