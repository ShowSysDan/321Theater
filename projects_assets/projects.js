/* ═══════════════════════════════════════════════════════════════════════════
   Projects module — core front end (window.PM).
   Served ONLY by the gated route /projects/assets/projects.js (never static/).
   Runs on /projects (the list) and /projects/<id> (one project).

   THE CONTRACT — projects_gantt.js (Timeline), projects_docs.js (Budget,
   Files, Notes) and projects_meetings.js (Meetings) are built against
   exactly this; keep every member stable.

   State
     PM.pid                     the project id (int)
     PM.state                   the bundle from GET /api/projects/<pid>:
                                {project, me, members, tasks, shows, contacts,
                                 markers, meetings, teams, group_colors, venues,
                                 discussion_count, comment_count, counts,
                                 activity, today}
                                me.role = owner | editor | viewer | support
                                 (support = an administrator who is not a
                                 member: me.support true, editor-like rights,
                                 never owner, never notified / assignable);
                                 me.ai = Settings → AI is on (AI suggestions)
                                tasks[].assignee_ids = [user id] in assign
                                 order (assignee_id = the first, or null);
                                 tasks[].dep_overlaps = {dep id: {days, note,
                                 by, at}} accepted overlaps, overlap_ok =
                                 {dep id: days} those in use right now
                                teams = [{id, name, member_ids}] — a shortcut
                                 for assigning several people at once
                                markers = [{id, date, end_date|null, label,
                                 color ('' | #rrggbb), notes}] by date — Timeline
                                markers, NOT tasks (no deps / conflicts / alerts)
                                meetings = [{id, title, meeting_date, start_time,
                                 end_time ('HH:MM' | ''), location, show_id,
                                 status (scheduled | held | cancelled),
                                 series_id, attendee_user_ids,
                                 attendee_contact_ids, action_count,
                                 open_action_count, has_notes, has_online,
                                 join_url ('' | the server-validated https
                                 Teams link — never the invite text, 3.76.0)}]
                                 by date, start
                                 — their OWN entity, NOT tasks (never in deps /
                                 conflicts / shift plans / counts / alerts).
                                 [] from an older bundle.
                                tasks[].meeting_id = the meeting a task is an
                                 ACTION ITEM of, or null
     PM.me                      PM.state.me
     PM.can                     {edit, manage, comment, budget, createShow, note}
                                — recomputed on every reload. Read-only
                                accounts, view-only members and archived
                                projects have edit = false: show no write
                                control and make handlers no-ops.
                                note (me.can_note) = may type in a MEETING's
                                notes and agenda-item notes: viewers and
                                support too, never a read-only account or an
                                archived project.
   Network
     PM.api(method, path, body?) -> Promise<json>
                                path is relative to /api/projects/<pid>
                                ('' = the project itself). Never toasts.
                                Rejects with Error(message) carrying .status
                                (HTTP code) and .data (the JSON). A non-JSON
                                reply rejects with 'Your session ended —
                                reload the page.' and .status 0 (.http then
                                holds the real HTTP code, e.g. 404 for a
                                route that is not deployed).
     PM.upload(path, FormData, onProgress?) -> Promise<json>   (same errors;
                                onProgress(fraction 0..1))
     PM.reload() -> Promise     refetch the bundle, emit 'state'
     PM.applyWrite(resp)        after YOUR OWN successful write: merges
                                resp.tasks (by id), resp.project, resp.members,
                                resp.contact, resp.markers, resp.meetings,
                                resp.teams and
                                resp.group_colors (whole values) into
                                PM.state, adopts
                                resp.rev when it is the known rev + 1 (else
                                PM.reload()), emits 'state'.
   Events
     PM.on(event, fn) / PM.emit(event, payload)
                                'state' (PM.state changed — see the rule
                                below), 'tab' (name), 'task' (id — a task
                                dialog was opened)
   Tabs
     PM.registerTab(name, {mount(el), show(params), hide()})
                                mount(el) runs once, lazily, with the pane
                                (#pm-pane-<name>); show(params) every time the
                                tab is entered (params = deep-link ids, e.g.
                                {line: 7}); hide() when it is left.
                                Registering the already-active tab mounts and
                                shows it at once.
     PM.setTab(name, params?)   also rewrites ?tab=… (history.replaceState)
   Shared actions
     PM.openTask(id, {comment?})    the task dialog
     PM.newTask(prefill?, opts?)    prefill = task fields, e.g. {title,
                                description, start_date, due_date, group_name,
                                status, assignee_ids} plus meeting_id (the
                                meeting this task is an action item of —
                                sent with the create). opts.onCreated(resp)
                                runs after a successful create. Editors only.
     PM.newShow(defaults?)          creates a REAL show + links it
     PM.linkShow()                  search + link existing shows (multi-select)
     PM.newMarker(defaults?)        e.g. {date, end_date} — a Timeline marker
     PM.openMarker(id)              its dialog (read-only for non-editors)
     PM.newContact(defaults?)       e.g. {name, email}
     PM.openMeeting(id)             PROVIDED BY projects_meetings.js (may be
                                absent: always test typeof === 'function')
                                — the meeting on the Meetings tab
     PM.meetingJoinLink(url, label?, cls?)  ditto (3.76.0) — an <a> "Join"
                                link for a bundle row's join_url, or null
                                when the url isn't an allow-listed Teams one
     PM.callMeeting({groups})       ditto — "Call a meeting from groups" with
                                those task group names preselected (editors)
     PM.noteEditor({host, noteId, editable, compact, extraTools,
                    onSelectionTask})
                                PROVIDED BY projects_docs.js — the rich-text
                                note editor component -> {flush(), isDirty(),
                                destroy(), selection(), markLine(taskId)}
     PM.newCrewLine(defaults?)      e.g. {work_date, through_date, task_id} — a crew
                                request to the scheduling team (Crew tab;
                                needs the project's crew bucket). Lines are
                                the scheduler's overhead rows: once one is
                                scheduled only the scheduler changes it.
     PM.saveTask(id, changes) -> Promise<resp>
                                partial PUT → applyWrite. On failure it
                                toasts, emits 'state' (so a dragged bar snaps
                                back) and rejects. When the save leaves tasks
                                starting too early it shows a non-modal
                                notice with "Review shift…".
     PM.reviewShift(taskId)     preview dialog (old → new dates) → Apply.
                                Nothing ever moves without it.
   UI helpers
     PM.dialog({title, wide?, drawer?, noDirtyGuard?, onClose, askClose?})
                                -> {el, body, footer, close()}
                                the house .modal-overlay: role=dialog,
                                aria-modal, focus moves in, Tab is trapped,
                                Esc closes, focus returns. Fill body/footer
                                right after the call. askClose() is asked
                                before a close the user triggered and may
                                return a Promise<bool>: that is how a dialog
                                holding an unposted draft keeps itself open.
     PM.confirm(message, okLabel?) -> Promise<bool>
     PM.choose(message, buttons) -> Promise<value|null>
                                confirm() with more than two answers. Each
                                button is {label, value, kind?: 'primary' |
                                'danger'}; null when dismissed. Used by the
                                unposted-draft guard in the task dialog and
                                the file drawer.
     PM.toast(msg, isError?)
     PM.el(tag, cls?, text?)    createElement + className + textContent
     PM.clear(node)
     PM.h(tag, props?, ...children), PM.add(node, child)
                                THE element builder (strings → text nodes,
                                no HTML path) and its child appender
     PM.busy(btn, promise), PM.say(err), PM.plural(n, one, many?),
     PM.parseIso(iso), PM.fmtWhen(ts), PM.field(label, control, opts?),
     PM.select(options, value, props?), PM.keepFocus(box, fn, fallback?)
                                the small form / render helpers every tab
                                file shares (one copy, here)
     PM.richText(str) -> DocumentFragment
                                project text for display: escaped, newlines
                                kept, @Name highlighted for current members,
                                NOTHING linked. Never use Tags.richHtml on
                                project text (its #tags link to public pages).
     PM.makeThread({taskId | fileId | null, focusComment?, onPosted?,
                    onCount?})  -> {el, composer, load, sync, hasDraft,
                                postDraft}
                                the comment thread widget. ONE subject: a
                                task, a file, or neither (a project-level
                                comment). Append el and composer (a SEPARATE
                                node, never rebuilt, so a refetch can't touch
                                what is being typed — it is the note saying
                                why when you may not comment), then load().
                                sync() on 'state' refetches only when the
                                project rev moved. onCount(delta) is how a
                                file's own row keeps its comment count; a
                                task's and the project's are kept here.
     PM.fmtDate(iso), PM.money(v), PM.userName(id), PM.contactName(id),
     PM.taskById(id)
     PM.meetingTime(m) -> '14:00–15:00' | '14:00' | ''   a meeting's times
     PM.assignees(task) -> [user id]           (assignee_ids, or the single
                                assignee_id of an older bundle)
     PM.assigneeText(task) -> 'A' | 'A, B' | 'A +3' | ''
     PM.editGroupColor(name)    the group colour dialog (editors)
     PM.manageTeams()           the Teams dialog (editors)
     PM.addDays(iso, n), PM.diffDays(a, b)     local-date math, DST-safe
                                (diffDays = b − a in whole days)
     PM.taskGroups() -> [{name, tasks}]        ungrouped ('') first, then
                                groups by first appearance in sort order;
                                tasks by sort_order then id
     PM.bySort(a, b)            the project's own task order (sort_order,
                                then id)
     PM.SORTS                   name -> comparator for a list of tasks:
                                manual (null: leave PM.bySort's order), due,
                                start, priority, title, status, assignee.
                                Shared so the Tasks tab and the Timeline can
                                never drift apart.
     PM.STATUS   {todo, doing, blocked, done}  each {label, cls}
     PM.PRIORITY {0, 1, 2, 3}                  each {label, cls}
                                (cls → the .pm-st-* / .pm-pr-* rules and the
                                 --pm-st-* tokens in projects.css)
   Extras (stable, small)
     PM.activeTab               the current tab name
     PM.dialogOpen()            true while any PM.dialog is open
     PM.ready                   Promise resolved after the first state load

   THE RULE FOR 'state' — a tab must NOT rebuild
     (a) any input / textarea / contenteditable that has focus or an unsaved
         value (park the server value, apply it on blur);
     (b) an open dialog or drawer;
     (c) anything while a pointer drag is active.
   Tabs that fetch their own data refetch on 'state' only while visible and
   PM.dialogOpen() is false.

   Lifecycle: starts on DOMContentLoaded. ONE poll — GET …/rev every 10 s
   while the page is visible (at once on becoming visible, stopped on
   pagehide, sequence-guarded) → PM.reload() when the rev moved. A 404 means
   the project is gone or you were removed: the page is replaced by "This
   project is no longer available." (or the session-ended note).

   House rules kept throughout: DOM is built with createElement/textContent
   (no innerHTML with data); nothing of a project is logged to the console;
   search words travel in POST bodies, ids in URLs.
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const root = document.getElementById('pm-root');
  if (!root || window.PM) return;
  const PAGE = root.dataset.page;
  const PM = window.PM = {};

  /* ── Small helpers ─────────────────────────────────────────────────────── */

  // h('div', {class, text, onclick, 'aria-label', …}, ...children) — the one
  // element builder. Strings become TEXT nodes; there is no HTML path.
  // Shared with the tab files as PM.h / PM.add (with the small helpers below:
  // PM.busy, PM.say, PM.plural, PM.parseIso, PM.fmtWhen, PM.field,
  // PM.select, PM.keepFocus) so there is one copy of each.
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
                 k === 'name' || k === 'target' || k === 'rel' || k === 'required' || k === 'min' || k === 'max' ||
                 k === 'multiple' || k === 'colSpan' || k === 'src' || k === 'alt') n[k] = v;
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
  PM.h = h;
  PM.add = add;
  PM.el = function (tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  PM.clear = function (node) { if (node) node.textContent = ''; return node; };
  const clear = PM.clear;
  const $ = id => document.getElementById(id);

  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function parseIso(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
  }
  PM.parseIso = parseIso;
  function todayIso() {
    return (PM.state && PM.state.today) || window.localTodayIso();
  }
  // Local-date math only: `+ n * 86400000` drifts across DST and
  // toISOString() is the UTC day.
  PM.addDays = function (iso, n) {
    const d = parseIso(iso);
    if (!d) return null;
    d.setDate(d.getDate() + (n | 0));
    return window.localIsoDate(d);
  };
  PM.diffDays = function (a, b) {
    const x = parseIso(a), y = parseIso(b);
    if (!x || !y) return null;
    return Math.round((Date.UTC(y.getFullYear(), y.getMonth(), y.getDate()) -
                       Date.UTC(x.getFullYear(), x.getMonth(), x.getDate())) / 86400000);
  };
  PM.fmtDate = function (iso) {
    const d = parseIso(iso);
    if (!d) return '';
    const thisYear = (parseIso(todayIso()) || new Date()).getFullYear();
    return MONTHS[d.getMonth()] + ' ' + d.getDate() + (d.getFullYear() !== thisYear ? ', ' + d.getFullYear() : '');
  };
  // "Nov 22 – Nov 29", "Jan 14 – Jan 17, 2027" (the year once, and only
  // when it is not this year), or the one date there is.
  function fmtRange(a, b) {
    const x = parseIso(a), y = parseIso(b);
    if (x && y && a !== b) {
      if (x.getFullYear() !== y.getFullYear()) return PM.fmtDate(a) + ' – ' + PM.fmtDate(b);
      const thisYear = (parseIso(todayIso()) || new Date()).getFullYear();
      return MONTHS[x.getMonth()] + ' ' + x.getDate() + ' – ' + MONTHS[y.getMonth()] + ' ' + y.getDate() +
             (y.getFullYear() !== thisYear ? ', ' + y.getFullYear() : '');
    }
    return PM.fmtDate(a || b);
  }
  // A show task's progress line (3.79.0): counts only, from the bundle.
  PM.showProgressText = function (s, kind) {
    const p = s && s.progress;
    if (!p) return '';
    if (kind === 'advance') {
      const a = p.advance || {};
      return 'Advance: ' + (a.answered || 0) + ' of ' + (a.total || 0) + ' answered';
    }
    const sc = p.schedule || {};
    if (!sc.rows) return 'Schedule: no rows at this time';
    let txt = 'Schedule: ' + plural(sc.days || 0, 'day') + ', ' + plural(sc.rows, 'row');
    if (sc.last_at) txt += ', last edited ' + fmtWhen(sc.last_at) + (sc.last_by ? ' by ' + sc.last_by : '');
    return txt;
  };

  // A server timestamp → "Nov 14, 3:05 PM" in the browser's zone.
  function fmtWhen(ts) {
    const d = typeof parseServerTime === 'function' ? parseServerTime(ts) : null;
    if (!d) return '';
    const day = PM.fmtDate(window.localIsoDate(d));
    let hr = d.getHours();
    const ap = hr >= 12 ? 'PM' : 'AM';
    hr = hr % 12 || 12;
    return day + ', ' + hr + ':' + String(d.getMinutes()).padStart(2, '0') + ' ' + ap;
  }
  PM.fmtWhen = fmtWhen;
  PM.money = function (v) {
    if (v == null || v === '' || !isFinite(+v)) return '—';
    const n = +v;
    return (n < 0 ? '−$' : '$') + Math.abs(n).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  };
  const plural = PM.plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
  const isHex = v => typeof v === 'string' && /^#[0-9a-fA-F]{6}$/.test(v);
  function initials(name) {
    const parts = String(name || '?').trim().split(/\s+/).slice(0, 2);
    return parts.map(w => w.charAt(0)).join('').toUpperCase() || '?';
  }
  function avatar(name, small, off) {
    const a = h('span', {class: 'pm-avatar' + (small ? ' pm-avatar-sm' : '') + (off ? ' is-off' : ''),
                         title: name, 'aria-hidden': 'true', text: initials(name)});
    a.style.background = typeof _userColor === 'function' ? _userColor(String(name || '?')) : '#64748b';
    return a;
  }
  // Several people (a task's assignees): up to three faces, then "+N". The
  // names are in the title (the faces themselves are aria-hidden).
  function avatarStack(ids) {
    const names = ids.map(id => PM.userName(id));
    const box = h('span', {class: 'pm-avatars', title: names.join(', '), role: 'img', 'aria-label': 'Assigned to ' + names.join(', ')});
    names.slice(0, 3).forEach(n => box.appendChild(avatar(n, true)));
    if (names.length > 3) box.appendChild(h('span', {class: 'pm-avatars-more', 'aria-hidden': 'true', text: '+' + (names.length - 3)}));
    return box;
  }

  PM.STATUS = {
    todo:    {label: 'To do',       cls: 'pm-st-todo'},
    doing:   {label: 'In progress', cls: 'pm-st-doing'},
    blocked: {label: 'Blocked',     cls: 'pm-st-blocked'},
    done:    {label: 'Done',        cls: 'pm-st-done'},
  };
  PM.PRIORITY = {
    0: {label: 'Low',    cls: 'pm-pr-0'},
    1: {label: 'Normal', cls: 'pm-pr-1'},
    2: {label: 'High',   cls: 'pm-pr-2'},
    3: {label: 'Urgent', cls: 'pm-pr-3'},
  };
  const STATUS_KEYS = ['todo', 'doing', 'blocked', 'done'];
  const PROJECT_STATUS = {planning: 'Planning', active: 'Active', on_hold: 'On hold', done: 'Done', archived: 'Archived'};
  // 'support' = an administrator who is not a member, looking in for
  // support (editor-like rights, never owner, never notified or assignable).
  const ROLE_LABEL = {owner: 'Owner', editor: 'Editor', viewer: 'Viewer', support: 'Support (admin)'};
  // A meeting's 'HH:MM' start / end as one short piece of text ('' when
  // untimed).
  function meetingTime(m) {
    const ok = v => typeof v === 'string' && /^\d{2}:\d{2}$/.test(v);
    if (!m || !ok(m.start_time)) return '';
    return m.start_time + (ok(m.end_time) ? '–' + m.end_time : '');
  }
  PM.meetingTime = meetingTime;
  function statusPill(key) {
    const s = PM.STATUS[key] || PM.STATUS.todo;
    return h('span', {class: 'pm-pill ' + s.cls, text: s.label});
  }
  function projectPill(key) {
    return h('span', {class: 'pm-pill pm-ps-' + (PROJECT_STATUS[key] ? key : 'planning'), text: PROJECT_STATUS[key] || key});
  }
  // A glyph-only indicator always says what it is (title + aria-label).
  function glyph(ch, label, cls) {
    return h('span', {class: 'pm-glyph' + (cls ? ' ' + cls : ''), title: label, 'aria-label': label, role: 'img', text: ch});
  }

  PM.toast = function (msg, isError) {
    if (typeof showSaveToast === 'function') showSaveToast(msg, isError ? 'error' : undefined);
  };

  /* ── Network ───────────────────────────────────────────────────────────── */

  // One fetch → JSON. Errors carry .status (HTTP code; 0 = the reply was not
  // JSON, i.e. a login page or the plain 404 page — .http keeps the real
  // code for the gone-check) and .data.
  async function req(method, url, body, signal) {
    const opt = {method, credentials: 'same-origin', cache: 'no-store', signal,
                 headers: {'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'}};
    if (body !== undefined) {
      opt.headers['Content-Type'] = 'application/json';
      opt.body = JSON.stringify(body);
    }
    let r;
    try {
      r = await fetch(url, opt);
    } catch (e) {
      if (e && e.name === 'AbortError') throw e;
      const err = new Error('Cannot connect to the server. Make sure that your connection operates.');
      err.status = -1;
      throw err;
    }
    if ((r.headers.get('Content-Type') || '').indexOf('application/json') < 0) {
      const err = new Error('Your session ended — reload the page.');
      err.status = 0;
      err.http = r.status;
      throw err;
    }
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) {
      const err = new Error((data && data.error) || 'An error occurred. Try again.');
      err.status = r.status;
      err.data = data;
      throw err;
    }
    return data;
  }
  const base = () => '/api/projects/' + PM.pid;
  PM.api = function (method, path, body) { return req(method, base() + (path || ''), body); };
  PM.upload = function (path, formData, onProgress) {
    // XMLHttpRequest for upload progress; it does not pass through app.js's
    // fetch wrapper, so the CSRF header is set here.
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open('POST', base() + (path || ''));
      x.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
      x.setRequestHeader('Accept', 'application/json');
      if (onProgress && x.upload) {
        x.upload.addEventListener('progress', e => { if (e.lengthComputable) onProgress(e.loaded / e.total); });
      }
      const fail = (msg, status, data, http) => {
        const err = new Error(msg);
        err.status = status; err.data = data; err.http = http;
        reject(err);
      };
      x.onerror = () => fail('Cannot connect to the server. Make sure that your connection operates.', -1);
      x.onload = () => {
        if ((x.getResponseHeader('Content-Type') || '').indexOf('application/json') < 0) {
          return fail('Your session ended — reload the page.', 0, null, x.status);
        }
        let data = null;
        try { data = JSON.parse(x.responseText); } catch (e) { data = null; }
        if (x.status < 200 || x.status >= 300) {
          return fail((data && data.error) || 'An error occurred. Try again.', x.status, data);
        }
        resolve(data);
      };
      x.send(formData);
    });
  };

  /* ── Events ────────────────────────────────────────────────────────────── */
  const listeners = {};
  PM.on = function (ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); };
  PM.emit = function (ev, payload) {
    (listeners[ev] || []).slice().forEach(fn => {
      // One listener failing (another file's tab) must not stop the rest.
      try { fn(payload); } catch (e) { console.error('PM listener failed:', ev, e && e.name); }
    });
  };

  /* ── Dialogs ───────────────────────────────────────────────────────────── */
  const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
                    'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  const dialogs = [];
  let dlgSeq = 0;
  const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const focusables = card => Array.from(card.querySelectorAll(FOCUSABLE)).filter(visible);
  PM.dialogOpen = () => dialogs.length > 0;

  PM.dialog = function (opts) {
    opts = opts || {};
    const back = document.activeElement;
    const titleId = 'pm-dlg-' + (++dlgSeq);
    const titleEl = h('span', {id: titleId, text: opts.title || ''});
    const x = h('button', {type: 'button', class: 'modal-close', 'aria-label': 'Close', text: '×'});
    const body = h('div', {class: 'modal-body'});
    const footer = h('div', {class: 'modal-footer'});
    const card = h('div', {class: 'modal-card' + (opts.wide ? ' modal-card-wide' : '') + (opts.xl ? ' modal-card-wide pm-card-xl' : ''),
                           role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': titleId, tabIndex: -1},
                   h('div', {class: 'modal-header'}, titleEl, x), body, footer);
    const overlay = h('div', {class: 'modal-overlay pm-dialog' + (opts.drawer ? ' pm-drawer' : '')}, card);
    // The house convention: an overlay is open while style.display is 'flex'
    // (app.js's unsaved-changes guard watches exactly that).
    overlay.style.display = 'flex';
    // This file asks its own (styled) "Discard?" question on every close
    // path — app.js's native confirm() on a backdrop press stays out.
    overlay.dataset.noDirtyGuard = '1';
    let closed = false, asking = null;
    const d = {
      el: card, overlay, body, footer, titleEl,
      setTitle(t) { titleEl.textContent = t; },
      dirty() { return !opts.noDirtyGuard && overlay.dataset.dirty === '1'; },
      clean() { overlay.dataset.dirty = ''; },
      // close(): no questions asked (after a save). ask(): the × / Esc path.
      close() {
        if (closed) return;
        closed = true;
        overlay.style.display = 'none';
        overlay.remove();
        const i = dialogs.indexOf(d);
        if (i >= 0) dialogs.splice(i, 1);
        if (typeof opts.onClose === 'function') { try { opts.onClose(); } catch (e) { /* closing must finish */ } }
        // The opener may have been redrawn while the dialog was open (a save
        // re-renders the list it sits in): its twin carries the same data-fk.
        let to = back;
        if (to && !to.isConnected && to.dataset && to.dataset.fk) {
          const fk = to.dataset.fk;
          to = Array.from(document.querySelectorAll('[data-fk]')).find(n => n.dataset.fk === fk && visible(n)) || null;
        }
        if (to && to.isConnected && typeof to.focus === 'function') to.focus({preventScroll: true});
      },
      // ×, Esc, a backdrop press, Cancel. A dialog with unsaved input asks
      // first (opts.askClose decides for itself when given: → Promise<bool
      // may close>). Resolves true once the dialog is closed.
      ask() {
        if (closed) return Promise.resolve(true);
        if (asking) return asking;
        const may = typeof opts.askClose === 'function' ? opts.askClose()
          : (d.dirty() ? PM.confirm('You have unsaved changes. Discard them?', 'Discard') : Promise.resolve(true));
        asking = Promise.resolve(may).then(ok => {
          asking = null;
          if (ok) d.close();
          return closed;
        }, () => { asking = null; return closed; });
        return asking;
      },
      focusFirst() {
        const first = body.querySelector('input:not([type="hidden"]):not([disabled]):not([readonly]), ' +
                                         'select:not([disabled]), textarea:not([disabled]):not([readonly])');
        const f = (first && visible(first)) ? first
          : (footer.querySelector('.btn-primary:not([disabled])') || focusables(card)[0] || card);
        f.focus({preventScroll: true});
      },
    };
    x.addEventListener('click', () => d.ask());
    // A backdrop press asks like × does (overlay.dataset.noDirtyGuard keeps
    // app.js's own native question out of it).
    // The second click of a double-click that OPENED this dialog lands on
    // the fresh backdrop: a backdrop click within the double-click interval
    // of opening (or one that is itself a repeat click) is not a dismissal.
    const openedAt = performance.now();
    overlay.addEventListener('click', e => {
      if (e.target !== overlay) return;
      if (e.detail > 1 || performance.now() - openedAt < 600) return;
      d.ask();
    });
    document.body.appendChild(overlay);
    dialogs.push(d);
    // The caller fills body/footer right after this returns: focus next frame.
    requestAnimationFrame(() => { if (!closed && !card.contains(document.activeElement)) d.focusFirst(); });
    return d;
  };
  document.addEventListener('keydown', e => {
    const d = dialogs[dialogs.length - 1];
    if (!d) return;
    if (e.key === 'Escape') {
      // A popover or menu inside the dialog took the key first.
      if (e.defaultPrevented || (window.ToolsMenu && window.ToolsMenu.isOpen())) return;
      e.preventDefault();
      d.ask();
    } else if (e.key === 'Tab') {
      const f = focusables(d.el);
      if (!f.length) { e.preventDefault(); d.el.focus(); return; }
      const i = f.indexOf(document.activeElement);
      if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && (i < 0 || i === f.length - 1)) { e.preventDefault(); f[0].focus(); }
    }
  });
  function closeAllDialogs() { dialogs.slice().reverse().forEach(d => d.close()); }
  // The ONE leave-the-page guard of this file: an open dialog holding
  // unsaved input (d.dirty() — app.js marks the overlay on input / change),
  // or whatever a page registers in `unsaved` (the Overview's autosave boxes).
  const unsaved = [];
  window.addEventListener('beforeunload', e => {
    if (dialogs.some(d => d.dirty()) || unsaved.some(fn => fn())) { e.preventDefault(); e.returnValue = ''; }
  });

  PM.confirm = function (message, okLabel) {
    return new Promise(resolve => {
      let answer = false;
      const d = PM.dialog({title: 'Please confirm', noDirtyGuard: true, onClose: () => resolve(answer)});
      d.body.appendChild(h('p', {class: 'pm-desc', text: message}));
      const danger = /^(delete|remove|leave|unlink|archive|discard)/i.test(okLabel || '');
      const cancel = h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()});
      const ok = h('button', {type: 'button', class: 'btn ' + (danger ? 'btn-danger' : 'btn-primary'), text: okLabel || 'OK',
                              onclick: () => { answer = true; d.close(); }});
      d.footer.append(cancel, ok);
      // A destructive question starts on Cancel (an accidental Enter is safe).
      requestAnimationFrame(() => (danger ? cancel : ok).focus({preventScroll: true}));
    });
  };
  // A question with more than two answers. buttons: [{label, value, kind:
  // 'primary' | 'danger' | (ghost)}]; resolves the value picked, or null
  // when dismissed (×, Esc, backdrop). Starts on the first (safe) button.
  PM.choose = function (message, buttons) {
    return new Promise(resolve => {
      let answer = null;
      const d = PM.dialog({title: 'Please confirm', noDirtyGuard: true, onClose: () => resolve(answer)});
      d.body.appendChild(h('p', {class: 'pm-desc', text: message}));
      const els = buttons.map(b => h('button', {type: 'button',
        class: 'btn ' + (b.kind === 'primary' ? 'btn-primary' : b.kind === 'danger' ? 'btn-danger-ghost' : 'btn-ghost'),
        text: b.label, onclick: () => { answer = b.value === undefined ? null : b.value; d.close(); }}));
      d.footer.append(...els);
      requestAnimationFrame(() => { if (els[0]) els[0].focus({preventScroll: true}); });
    });
  };
  // "Type DELETE" — for the two things that cannot be undone.
  function confirmTyped(title, message, okLabel) {
    return new Promise(resolve => {
      let answer = false;
      const d = PM.dialog({title, noDirtyGuard: true, onClose: () => resolve(answer)});
      const input = h('input', {type: 'text', class: 'field-input', id: 'pm-typed', autocomplete: 'off',
                                autocapitalize: 'characters', spellcheck: 'false', placeholder: 'DELETE'});
      const ok = h('button', {type: 'button', class: 'btn btn-danger', text: okLabel, disabled: true,
                              onclick: () => { answer = true; d.close(); }});
      input.addEventListener('input', () => { ok.disabled = input.value.trim() !== 'DELETE'; });
      input.addEventListener('keydown', e => { if (e.key === 'Enter' && !ok.disabled) ok.click(); });
      d.body.append(h('p', {class: 'pm-desc', text: message}),
                    h('div', {class: 'field-group'}, h('label', {class: 'field-label', htmlFor: 'pm-typed', text: 'Type DELETE to confirm'}), input));
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()}), ok);
    });
  }

  // field('Label', control) → the house .field-group with a real <label for>.
  let fieldSeq = 0;
  function field(label, control, opts) {
    opts = opts || {};
    if (!control.id) control.id = 'pm-f-' + (++fieldSeq);
    return h('div', {class: 'field-group' + (opts.required ? ' required' : '')},
             h('label', {class: 'field-label', htmlFor: control.id, text: label}), control,
             opts.hint ? h('p', {class: 'pm-note', text: opts.hint}) : null);
  }
  function select(options, value, props) {
    const s = h('select', Object.assign({class: 'field-input'}, props || {}));
    options.forEach(o => {
      if (o.group) {
        const g = h('optgroup', {label: o.group});
        o.items.forEach(i => g.appendChild(h('option', {value: String(i.value), text: i.label, disabled: !!i.disabled})));
        s.appendChild(g);
      } else s.appendChild(h('option', {value: String(o.value), text: o.label}));
    });
    s.value = value == null ? '' : String(value);
    return s;
  }
  PM.field = field;
  PM.select = select;
  // Disable a button while its request runs (no double submit); returns the
  // promise so callers can chain.
  function busy(btn, promise) {
    if (btn) btn.disabled = true;
    const done = () => { if (btn && btn.isConnected) btn.disabled = false; };
    promise.then(done, done);
    return promise;
  }
  PM.busy = busy;
  const say = PM.say = e => PM.toast((e && e.message) || 'An error occurred.', true);

  // The same markup ToolsMenu.html() makes, built as DOM. Items come from the
  // provider registered under `provider` when the menu OPENS (never stale).
  function menu(provider, opts) {
    opts = opts || {};
    const title = opts.title || 'Tools';
    const btn = h('button', {type: 'button', class: 'btn btn-sm btn-ghost tools-menu-btn', title, 'aria-label': title,
                             'aria-haspopup': 'menu', 'aria-expanded': 'false',
                             data: {fk: 'menu:' + provider + ':' + ((opts.data && opts.data.id) || '')}},
                  h('span', {class: 'tools-menu-label', text: opts.label || 'Tools'}),
                  h('span', {class: 'tools-menu-busy', hidden: true}),
                  opts.caret === false ? null : h('span', {class: 'tools-menu-caret', 'aria-hidden': 'true', text: '▾'}));
    const wrap = h('div', {class: 'tools-menu', data: Object.assign({tools: provider}, opts.data || {})}, btn,
                   h('div', {class: 'tools-menu-panel', role: 'menu', 'aria-label': title, hidden: true}));
    return wrap;
  }
  const regMenu = (name, fn) => { if (window.ToolsMenu) window.ToolsMenu.register(name, fn); };

  // Re-render `box` with `fn` but keep keyboard focus on the "same" control
  // (matched by data-fk) — a poll must not throw a keyboard user to <body>.
  // `fallback()` names where focus goes when that control is gone (the row
  // left the list). A kept text box that was only MOVED gets its caret back.
  function keepFocus(box, fn, fallback) {
    const a = document.activeElement;
    const key = (a && box.contains(a) && a.dataset) ? a.dataset.fk : null;
    let s0 = null, s1 = null;
    try { if (key && typeof a.selectionStart === 'number') { s0 = a.selectionStart; s1 = a.selectionEnd; } } catch (e) { /* not a text box */ }
    fn();
    if (key && document.activeElement !== a) {
      const again = Array.from(box.querySelectorAll('[data-fk]')).find(n => n.dataset.fk === key) ||
                    (fallback ? fallback() : null);
      if (again) {
        again.focus({preventScroll: true});
        if (again === a && s0 != null) { try { a.setSelectionRange(s0, s1); } catch (e) { /* not a text box */ } }
      }
    }
  }
  PM.keepFocus = keepFocus;
  // True while the user is in a form control inside `box` (rule (a)). A
  // <select> whose choice was just sent (data-sent) is no longer being
  // edited: it may be redrawn, and keepFocus puts the focus on its twin.
  function editingIn(box) {
    const a = document.activeElement;
    return !!(a && box.contains(a) && /^(SELECT|INPUT|TEXTAREA)$/.test(a.tagName) && a.type !== 'checkbox' &&
              !a.dataset.sent);
  }

  /* ── Colour swatches (new project, Settings) ───────────────────────────── */
  const COLORS = [['', 'No color'], ['#F57F20', 'Orange'], ['#4A9EFF', 'Blue'], ['#14B8A6', 'Teal'], ['#22C55E', 'Green'],
                  ['#EAB308', 'Yellow'], ['#EF4444', 'Red'], ['#8B5CF6', 'Purple'], ['#EC4899', 'Pink']];
  // opts.colors replaces the list (the '' / "none" choice is always first,
  // labelled opts.none — e.g. 'Automatic' for a task group).
  function swatches(value, onChange, opts) {
    opts = opts || {};
    let cur = isHex(value) ? value : '';
    const box = h('div', {class: 'pm-swatches', role: 'radiogroup', 'aria-label': 'Color'});
    const list = opts.colors ? [['', opts.none || 'No color']].concat(opts.colors) : COLORS.slice();
    if (cur && !list.some(c => c[0].toLowerCase() === cur.toLowerCase())) list.push([cur, 'Current color']);
    const paint = () => Array.from(box.children).forEach(b => {
      const on = b.dataset.c.toLowerCase() === cur.toLowerCase();
      b.setAttribute('aria-checked', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
    });
    list.forEach(c => {
      const b = h('button', {type: 'button', class: 'pm-swatch' + (c[0] ? '' : ' is-none'), role: 'radio',
                             title: c[1], 'aria-label': c[1], data: {c: c[0]}});
      if (!c[0] && opts.none) { b.textContent = 'Auto'; b.classList.add('is-auto'); }
      if (c[0]) b.style.setProperty('--sw', c[0]);
      b.addEventListener('click', () => { cur = c[0]; paint(); if (onChange) onChange(cur); });
      box.appendChild(b);
    });
    // Arrow keys move the choice, like a native radio group.
    box.addEventListener('keydown', e => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      const all = Array.from(box.children);
      const i = Math.max(0, all.findIndex(b => b.getAttribute('aria-checked') === 'true'));
      const n = all[(i + (e.key === 'ArrowRight' ? 1 : -1) + all.length) % all.length];
      n.click(); n.focus();
    });
    paint();
    return {el: box, get: () => cur, set(v) {
      cur = isHex(v) ? v : '';
      // A custom colour not in the list gets a swatch of its own.
      if (cur && !Array.from(box.children).some(b => b.dataset.c.toLowerCase() === cur.toLowerCase())) {
        let extra = box.querySelector('[data-custom]');
        if (!extra) {
          extra = h('button', {type: 'button', class: 'pm-swatch', role: 'radio', title: 'Custom color', 'aria-label': 'Custom color', data: {custom: '1', c: ''}});
          extra.addEventListener('click', () => { cur = extra.dataset.c; paint(); if (onChange) onChange(cur); });
          box.appendChild(extra);
        }
        extra.dataset.c = cur;
        extra.style.setProperty('--sw', cur);
      }
      paint();
    }};
  }

  /* ═══ The list page (/projects) ════════════════════════════════════════ */
  function initIndex() {
    const box = $('pm-index-body');
    const canCreate = root.dataset.canCreate === '1';
    let projects = [];
    let showArchived = false;

    function card(p) {
      const a = h('a', {class: 'pm-card' + (p.status === 'archived' ? ' is-archived' : ''), href: '/projects/' + p.id});
      if (isHex(p.color)) a.style.setProperty('--pm-edge', p.color);
      a.appendChild(h('div', {class: 'pm-card-top'}, h('span', {class: 'pm-card-name', text: p.name}), projectPill(p.status)));
      const meta = h('div', {class: 'pm-card-meta'});
      meta.appendChild(h('span', null, h('strong', {class: 'mono', text: String(p.open || 0)}), ' open'));
      if (p.overdue) meta.appendChild(h('span', {class: 'is-over'}, h('strong', {class: 'mono', text: String(p.overdue)}), ' overdue'));
      meta.appendChild(h('span', null, h('span', {class: 'mono', text: (p.done || 0) + '/' + (p.total || 0)}), ' done'));
      a.appendChild(meta);
      const bar = h('div', {class: 'pm-bar', role: 'img', 'aria-label': (p.done || 0) + ' of ' + (p.total || 0) + ' tasks done'});
      const fill = h('span', {class: 'pm-st-done'});
      fill.style.width = (p.total ? Math.round(100 * p.done / p.total) : 0) + '%';
      bar.appendChild(fill);
      a.appendChild(bar);
      if (p.next_milestone) {
        a.appendChild(h('div', {class: 'pm-card-meta'},
          h('span', null, glyph('◆', 'Next milestone', 'pm-glyph-ms'), ' ', p.next_milestone.title, ' · ',
            h('span', {class: 'mono', text: PM.fmtDate(p.next_milestone.date)}))));
      }
      const foot = h('div', {class: 'pm-card-foot'}, h('span', {class: 'pm-badge', text: ROLE_LABEL[p.role] || p.role}));
      const dates = fmtRange(p.start_date, p.end_date);
      if (dates) foot.appendChild(h('span', {class: 'mono', text: dates}));
      foot.appendChild(h('span', {text: plural(p.members || 0, 'person', 'people') +
                                        (p.role !== 'owner' && p.owner_name ? ' · owner ' + p.owner_name : '')}));
      a.appendChild(foot);
      return a;
    }

    // /projects#q=… — the sidebar search's "All matches in my projects":
    // the words are the person's own, typed on their own page, carried in
    // the FRAGMENT (never sent to the server or logged); the results come
    // from the membership-scoped POST /api/projects/search. ?q= (an older
    // link) still works.
    let q = '', loaded = false;
    try {
      const hq = new URLSearchParams((window.location.hash || '').replace(/^#/, '')).get('q');
      q = (hq || new URLSearchParams(window.location.search).get('q') || '').trim().slice(0, 200);
    } catch (e) { q = ''; }
    let found = null, foundErr = '';
    function drawFound() {
      if (!q) return null;
      const sec = h('section', {class: 'form-section pm-found', 'aria-label': 'Search results'});
      const head = h('div', {class: 'form-section-header'},
        h('span', {text: found ? 'Matches for “' + q + '” · ' + found.length : 'Searching for “' + q + '”…'}),
        h('span', {class: 'pm-h-actions'}, h('a', {class: 'btn btn-ghost btn-sm', href: '/projects', text: 'Clear'})));
      sec.appendChild(head);
      const list = h('div', {class: 'pm-list'});
      if (foundErr) list.appendChild(h('p', {class: 'pm-empty', text: foundErr}));
      else if (found && !found.length) list.appendChild(h('p', {class: 'pm-empty', text: q.length < 2 ? 'Type 2 or more characters.' : 'No project or task names agree with the search.'}));
      (found || []).forEach(r => {
        const pid = Number.isInteger(r.project_id) && r.project_id > 0 ? r.project_id : 0;
        const tid = r.type === 'task' && Number.isInteger(r.task_id) && r.task_id > 0 ? r.task_id : 0;
        if (!pid || (r.type === 'task' && !tid)) return;
        const a = h('a', {class: 'pm-row', href: '/projects/' + pid + (tid ? '?tab=tasks&task=' + tid : '')},
          h('span', {class: 'pm-badge', text: tid ? 'Task' : 'Project'}),
          h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: String(r.title || '')}),
            r.sub ? h('span', {class: 'pm-row-sub', style: 'display:block', text: String(r.sub)}) : null));
        list.appendChild(a);
      });
      sec.appendChild(list);
      return sec;
    }
    async function search() {
      try {
        const j = await req('POST', '/api/projects/search', {q, limit: 50});
        found = Array.isArray(j.results) ? j.results : [];
      } catch (e) {
        found = []; foundErr = e.message;
      }
      if (loaded) render();             // else load() draws both
    }

    function render() {
      const live = projects.filter(p => p.status !== 'archived');
      const arch = projects.filter(p => p.status === 'archived');
      $('pm-index-count').textContent = String(live.length);
      clear(box);
      const fsec = drawFound();
      if (fsec) box.appendChild(fsec);
      if (!live.length) {
        const e = h('div', {class: 'pm-empty'}, arch.length ? 'No active projects.' : 'No projects at this time.',
                    h('span', {class: 'pm-empty-sub', text: 'A project is private. Only the persons that its owner adds, and administrators for support, can see it.'}));
        if (canCreate) e.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'New project', onclick: newProject}));
        box.appendChild(e);
      } else {
        box.appendChild(h('div', {class: 'pm-grid'}, live.map(card)));
      }
      if (arch.length) {
        box.appendChild(h('div', {class: 'pm-archived-toggle'},
          h('button', {type: 'button', class: 'pm-toggle', 'aria-pressed': showArchived ? 'true' : 'false',
                       'aria-controls': 'pm-archived', data: {fk: 'arch'},
                       text: (showArchived ? 'Hide archived' : 'Show archived') + ' (' + arch.length + ')',
                       onclick: () => { showArchived = !showArchived; keepFocus(box, render); }})));
        if (showArchived) box.appendChild(h('div', {class: 'pm-grid', id: 'pm-archived'}, arch.map(card)));
      }
    }

    async function load() {
      try {
        const j = await req('GET', '/api/projects');
        projects = j.projects || [];
        loaded = true;
        render();
      } catch (e) {
        clear(box).appendChild(h('div', {class: 'pm-empty'}, e.message,
          h('div', null, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Retry', onclick: load}))));
      }
    }

    function newProject() {
      if (!canCreate) return;
      const d = PM.dialog({title: 'New project'});
      const name = h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off'});
      const desc = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 10000});
      const start = h('input', {type: 'date', class: 'field-input'});
      const end = h('input', {type: 'date', class: 'field-input'});
      const col = swatches('');
      d.body.append(
        field('Name', name, {required: true}),
        field('Description', desc),
        h('div', {class: 'form-row cols-2'}, field('Starts', start), field('Ends', end)),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Color'}), col.el),
        h('p', {class: 'pm-note', text: 'Only you (and administrators, for support) can see a new project. Add persons to it in its Settings.'}));
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: 'Create project'});
      let saving = false;              // Enter twice must not create two
      const go = () => {
        if (saving) return;
        if (!name.value.trim()) { PM.toast('Enter a name for the project.', true); name.focus(); return; }
        saving = true;
        busy(save, req('POST', '/api/projects', {
          name: name.value, description: desc.value, start_date: start.value || null,
          end_date: end.value || null, color: col.get()})).then(j => {
            d.clean();
            window.location.href = '/projects/' + j.id;      // `saving` stays set until the page is gone
          }, e => { saving = false; say(e); });
      };
      save.addEventListener('click', go);
      name.addEventListener('keydown', e => { if (e.key === 'Enter') go(); });
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
    }

    const btn = $('pm-new-project');
    if (btn) btn.addEventListener('click', newProject);
    load();
    if (q) search();
  }

  /* ═══ One project (/projects/<id>) ═════════════════════════════════════ */
  function initProject() {
    PM.pid = parseInt(root.dataset.pid, 10);
    PM.state = null; PM.me = null; PM.activeTab = null;
    PM.can = {edit: false, manage: false, comment: false, budget: false, createShow: false, note: false};

    const TABS = ['overview', 'tasks', 'timeline', 'meetings', 'crew', 'budget', 'files', 'notes', 'contacts', 'discussion', 'settings'];
    const LINK_PARAMS = ['task', 'comment', 'contact', 'line', 'file', 'note', 'mine', 'marker', 'meeting'];
    const tabs = {};                 // name → {impl, mounted}
    const taskMap = new Map();
    let knownRev = null;             // the project rev PM.state reflects
    let stateSeq = 0, pollSeq = 0, pollTimer = null;
    let started = false, gone = false, lastParams = {};
    let readyResolve;
    PM.ready = new Promise(r => { readyResolve = r; });

    const bySort = (a, b) => (a.sort_order - b.sort_order) || (a.id - b.id);
    // The task comparators. Shared (PM.SORTS) because the Tasks tab and the
    // Timeline must order the same list the same way — two copies drift.
    // `manual` is null: leave the project's own order alone.
    const SORTS = {
      manual: null,
      due: (a, b) => (a.due_date || '9999').localeCompare(b.due_date || '9999') || bySort(a, b),
      start: (a, b) => (a.start_date || a.due_date || '9999').localeCompare(b.start_date || b.due_date || '9999') || bySort(a, b),
      priority: (a, b) => (b.priority - a.priority) || bySort(a, b),
      title: (a, b) => a.title.toLowerCase().localeCompare(b.title.toLowerCase()) || bySort(a, b),
      status: (a, b) => (STATUS_KEYS.indexOf(a.status) - STATUS_KEYS.indexOf(b.status)) || bySort(a, b),
      // By the first person on it; unassigned last.
      assignee: (a, b) => {
        const x = PM.assignees(a), y = PM.assignees(b);
        if (!x.length || !y.length) return (y.length - x.length) ? (x.length ? -1 : 1) : bySort(a, b);
        return PM.userName(x[0]).toLowerCase().localeCompare(PM.userName(y[0]).toLowerCase()) || bySort(a, b);
      },
    };
    PM.bySort = bySort;
    PM.SORTS = SORTS;
    function reindex() {
      const s = PM.state;
      s.tasks.sort(bySort);
      taskMap.clear();
      s.tasks.forEach(t => taskMap.set(t.id, t));
    }
    function setState(s) {
      PM.state = s;
      PM.me = s.me;
      // note: may type in a MEETING's notes — every member, viewers and
      // support included, but never a read-only account or an archived
      // project (the server's 'contribute' level). An older bundle without
      // the flag falls back to edit.
      PM.can = {edit: !!s.me.can_edit, manage: !!s.me.can_manage, comment: !!s.me.can_comment,
                budget: !!s.me.can_budget, createShow: !!s.me.can_create_show,
                confirmShow: !!s.me.can_confirm_show,
                note: s.me.can_note != null ? !!s.me.can_note : !!s.me.can_edit};
      // me.ai (Settings → AI on) and me.support ride along on PM.me as sent.
      if (!Array.isArray(s.meetings)) s.meetings = [];
      knownRev = s.project.rev;
      reindex();
    }

    PM.taskById = id => taskMap.get(+id) || null;
    PM.userName = function (id) {
      if (id == null) return '';
      const m = PM.state.members.find(x => x.id === +id);
      return m ? m.name : '(not on project)';     // an assignee who left keeps the task
    };
    PM.assignees = function (t) {
      if (!t) return [];
      if (Array.isArray(t.assignee_ids)) return t.assignee_ids;
      return t.assignee_id != null ? [t.assignee_id] : [];
    };
    PM.assigneeText = function (t) {
      const ids = PM.assignees(t);
      if (!ids.length) return '';
      if (ids.length <= 2) return ids.map(PM.userName).join(', ');
      return PM.userName(ids[0]) + ' +' + (ids.length - 1);
    };
    const isMine = t => PM.assignees(t).indexOf(PM.me.id) >= 0;
    PM.contactName = function (id) {
      if (id == null) return '';
      const c = PM.state.contacts.find(x => x.id === +id);
      return c ? c.name : '';
    };
    PM.taskGroups = function () {
      const out = [{name: '', tasks: []}], at = {'': 0};
      PM.state.tasks.forEach(t => {            // already in sort_order, id order
        const g = t.group_name || '';
        if (!(g in at)) { at[g] = out.length; out.push({name: g, tasks: []}); }
        out[at[g]].tasks.push(t);
      });
      return out;
    };
    const isOverdue = t => !!(t.due_date && t.status !== 'done' && t.due_date < todayIso());
    const canSetStatus = t => PM.can.edit ||
      (isMine(t) && !PM.me.readonly && !PM.me.archived);   // an assignee may tick their own task off

    /* ── State: reload, own writes, the poll ─────────────────────────────── */
    const isGone = e => !!e && (e.status === 404 || (e.status === 0 && (e.http === 404 || e.http === 200)));

    PM.reload = async function (attempt) {
      const my = ++stateSeq;
      let s;
      try {
        s = await req('GET', base());
      } catch (e) {
        if (isGone(e)) await handleGone();
        throw e;
      }
      if (my !== stateSeq || gone) return;                  // a newer reload answered / is in flight
      if (knownRev != null && s.project.rev < knownRev && (attempt || 0) < 2) {
        return PM.reload((attempt || 0) + 1);               // this read raced one of our own writes
      }
      setState(s);
      afterState();
      PM.emit('state');
    };

    PM.applyWrite = function (resp) {
      const s = PM.state;
      if (!resp || !s) return;
      const rev = typeof resp.rev === 'number' ? resp.rev : null;
      if (rev != null && rev < knownRev) {                  // an answer older than what we hold: don't merge it
        PM.reload().catch(() => {});
        return;
      }
      if (Array.isArray(resp.tasks)) {
        resp.tasks.forEach(t => {
          if (!t || typeof t.id !== 'number') return;
          const i = s.tasks.findIndex(x => x.id === t.id);
          if (i >= 0) s.tasks[i] = t; else s.tasks.push(t);
        });
      }
      if (resp.project && typeof resp.project === 'object') s.project = resp.project;
      if (Array.isArray(resp.members)) s.members = resp.members;
      if (Array.isArray(resp.markers)) s.markers = resp.markers;
      if (Array.isArray(resp.meetings)) s.meetings = resp.meetings;
      if (Array.isArray(resp.teams)) s.teams = resp.teams;
      if (resp.group_colors && typeof resp.group_colors === 'object' && !Array.isArray(resp.group_colors)) s.group_colors = resp.group_colors;
      if (resp.contact && typeof resp.contact.id === 'number') {
        const i = s.contacts.findIndex(x => x.id === resp.contact.id);
        if (i >= 0) s.contacts[i] = resp.contact; else s.contacts.push(resp.contact);
        s.contacts.sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id - b.id);
      }
      reindex();
      if (rev != null) {
        if (resp.unchanged === true) {
          // My save changed nothing, so this is the project's CURRENT rev, not
          // one I made: never adopt it. If it moved, the move is someone else's.
          if (rev !== knownRev) PM.reload().catch(() => {});
        }
        else if (rev === knownRev || rev === knownRev + 1) { knownRev = rev; s.project.rev = rev; }
        else PM.reload().catch(() => {});                   // someone else wrote in between: take it all
      }
      afterState();
      PM.emit('state');
    };
    // Internal: a task we just deleted leaves the state before applyWrite.
    function dropTask(id) {
      const s = PM.state;
      s.tasks = s.tasks.filter(t => t.id !== id);
      s.tasks.forEach(t => {
        t.depends_on = (t.depends_on || []).filter(x => x !== id);
      });
    }

    let todayTried = null;           // the server date the last "new day" reload was made for
    async function pollOnce() {
      if (gone || document.hidden || !started) return;
      const my = ++pollSeq;
      try {
        const j = await req('GET', base() + '/rev');
        if (my !== pollSeq || gone) return;
        // A page left open past midnight: the server's date moved on (overdue
        // flags, "due in the next 7 days", the Timeline's today line). Asked
        // for once per date, so a bundle that disagrees can never loop.
        const newDay = typeof j.today === 'string' && !!PM.state && j.today !== PM.state.today && j.today !== todayTried;
        if (newDay) todayTried = j.today;
        // `>`: a poll that raced our own write answers an older rev.
        if (newDay || (typeof j.rev === 'number' && knownRev != null && j.rev > knownRev)) await PM.reload();
      } catch (e) {
        if (isGone(e)) handleGone();
        // anything else (offline, a 503): keep the page; the next tick retries
      }
    }
    function stopPoll() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
    function startPoll() {
      stopPoll();
      if (gone || document.hidden) return;
      pollTimer = setInterval(pollOnce, 10000);
    }
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) stopPoll();
      else { pollOnce(); startPoll(); }
    });
    window.addEventListener('pagehide', stopPoll);
    window.addEventListener('pageshow', e => { if (e.persisted) { pollOnce(); startPoll(); } });

    // The project is gone, I was removed from it, my access was taken away —
    // or my session simply ended. Ask the app's own (side-effect-free)
    // session endpoint which, so the person is told the truth.
    async function handleGone() {
      if (gone) return;
      gone = true;
      stopPoll();
      closeAllDialogs();
      if (window.ToolsMenu) window.ToolsMenu.close(false);
      closePop();
      let signedIn = true;
      try {
        const r = await fetch('/api/session/status', {credentials: 'same-origin', cache: 'no-store',
                                                      headers: {'Accept': 'application/json'}});
        signedIn = !!(await r.json()).authenticated;
      } catch (e) { signedIn = true; }
      const head = $('pm-head');
      if (head) head.remove();
      document.title = 'Project — 3·2·1→Theater';
      clear(root).appendChild(h('div', {class: 'pm-empty', role: 'alert'},
        signedIn ? 'This project is not available at this time.' : 'Your session ended. Sign in again.',
        h('div', null, signedIn ? h('a', {class: 'btn btn-ghost', href: '/', text: 'Back to the timeline'})
                                : h('a', {class: 'btn btn-primary', href: '/login', text: 'Sign in'}))));
    }

    /* ── Tabs ────────────────────────────────────────────────────────────── */
    function tabAllowed(name) {
      if (TABS.indexOf(name) < 0) return false;
      if (name === 'budget') return PM.can.budget;
      if (name === 'settings') return PM.can.manage;
      return true;
    }
    function enterTab(name, params) {
      const pane = $('pm-pane-' + name);
      const t = tabs[name];
      if (!t) {
        // Its file is not deployed (or failed to load): say so quietly.
        clear(pane).appendChild(h('p', {class: 'pm-empty', text: 'Not available at this time.'}));
        return;
      }
      try {
        if (!t.mounted) {
          clear(pane);
          t.mounted = true;
          if (t.impl.mount) t.impl.mount(pane);
        }
        if (t.impl.show) t.impl.show(params || {});
      } catch (e) {
        console.error('PM tab failed:', name, e && e.name);
        if (!pane.firstChild) pane.appendChild(h('p', {class: 'pm-empty', text: 'The app cannot show this tab.'}));
      }
    }
    PM.registerTab = function (name, impl) {
      if (TABS.indexOf(name) < 0 || !impl) return;
      tabs[name] = {impl, mounted: false};
      if (started && PM.activeTab === name) enterTab(name, lastParams);
    };
    PM.setTab = function (name, params) {
      if (!started || gone) return;
      if (!tabAllowed(name)) name = 'overview';
      const prev = PM.activeTab;
      if (prev && prev !== name && tabs[prev] && tabs[prev].mounted && tabs[prev].impl.hide) {
        try { tabs[prev].impl.hide(); } catch (e) { /* the next tab still opens */ }
      }
      PM.activeTab = name;
      lastParams = params || {};
      TABS.forEach(n => {
        const on = n === name, b = $('pm-tab-' + n);
        $('pm-pane-' + n).hidden = !on;
        b.setAttribute('aria-selected', on ? 'true' : 'false');
        b.tabIndex = on ? 0 : -1;
      });
      // ?tab=… only: ids from a deep link are used once, not kept in the bar.
      try {
        const u = new URL(window.location.href);
        u.search = name === 'overview' ? '' : '?tab=' + name;
        window.history.replaceState(null, '', u.pathname + u.search + u.hash);
      } catch (e) { /* history unavailable: the tab still switches */ }
      showTabButton(name);
      enterTab(name, lastParams);
      if (prev !== name) PM.emit('tab', name);
    };
    const tabBar = $('pm-tabs');
    // Phones: the strip scrolls sideways — bring the active tab into it (a
    // deep link may open the last one). Only the strip moves, never the page.
    function showTabButton(name) {
      const b = $('pm-tab-' + name);
      if (!b || b.hidden || tabBar.scrollWidth <= tabBar.clientWidth) return;
      const br = tabBar.getBoundingClientRect(), r = b.getBoundingClientRect(), pad = 16;
      if (r.left < br.left + pad) tabBar.scrollLeft -= br.left + pad - r.left;
      else if (r.right > br.right - pad) tabBar.scrollLeft += r.right - (br.right - pad);
    }
    tabBar.addEventListener('click', e => {
      const b = e.target.closest('.pm-tab');
      if (b) PM.setTab(b.dataset.tab);
    });
    // The tablist keyboard pattern: arrows / Home / End move AND select.
    tabBar.addEventListener('keydown', e => {
      if (['ArrowRight', 'ArrowLeft', 'Home', 'End'].indexOf(e.key) < 0) return;
      const live = TABS.filter(n => !$('pm-tab-' + n).hidden);
      let i = live.indexOf(PM.activeTab);
      if (e.key === 'ArrowRight') i = (i + 1) % live.length;
      else if (e.key === 'ArrowLeft') i = (i - 1 + live.length) % live.length;
      else if (e.key === 'Home') i = 0;
      else i = live.length - 1;
      e.preventDefault();
      PM.setTab(live[i]);
      const b = $('pm-tab-' + live[i]);
      b.focus();
      b.scrollIntoView({block: 'nearest', inline: 'nearest'});
    });
    // Discussion: chat only (the default) or chat + project activity. A view
    // preference per browser, an enum — never project text.
    function showActivity() {
      try { return window.localStorage.getItem('pm.discussion.activity') === '1'; } catch (e) { return false; }
    }
    function setShowActivity(on) {
      try { window.localStorage.setItem('pm.discussion.activity', on ? '1' : '0'); } catch (e) { /* private mode */ }
    }
    // A comment came or went: both counts move (the feed's total and comments alone).
    function bumpComments(n) {
      const s = PM.state;
      s.discussion_count = Math.max(0, (s.discussion_count || 0) + n);
      if (s.comment_count != null) s.comment_count = Math.max(0, s.comment_count + n);
    }
    function tabCount(name, n) {
      const b = $('pm-tab-' + name);
      let c = b.querySelector('.pm-count');
      if (!n) { if (c) c.remove(); return; }
      if (!c) { c = h('span', {class: 'pm-count'}); b.appendChild(c); }
      c.textContent = String(n);
    }

    /* ── Header ──────────────────────────────────────────────────────────── */
    // Redrawn on every state change — keeping keyboard focus where it was.
    function renderHeader() { keepFocus($('pm-head'), drawHeader); }
    function drawHeader() {
      const s = PM.state, p = s.project, me = s.me;
      document.title = p.name + ' — 3·2·1→Theater';
      $('pm-name').textContent = p.name;
      const tile = $('pm-tile');
      if (isHex(p.color)) tile.style.setProperty('--pm-tile', p.color); else tile.style.removeProperty('--pm-tile');
      const tags = clear($('pm-head-tags'));
      // Archived: the one badge below says it (no second "Archived" pill).
      if (!me.archived) tags.appendChild(projectPill(p.status));
      if (me.archived) {
        tags.appendChild(h('span', {class: 'pm-badge pm-badge-muted', text: 'Archived — read-only'}));
        if (PM.can.manage) {
          tags.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Reopen', data: {fk: 'reopen'},
                                        onclick: e => reopen(e.currentTarget)}));
        }
      } else if (!PM.can.edit) {
        tags.appendChild(h('span', {class: 'rv-badge', text: 'VIEW ONLY',
          title: me.readonly ? 'Your account is read-only. You can see this project but you cannot change it'
                             : 'You are a viewer on this project' + (PM.can.comment ? '. You can comment, and you can set the status of tasks assigned to you' : '')}));
      }
      const meta = clear($('pm-head-meta'));
      const dates = fmtRange(p.start_date, p.end_date);
      meta.appendChild(h('span', {class: 'mono', text: dates || 'No dates set'}));
      const av = h('button', {type: 'button', class: 'pm-link-btn pm-avatars', title: 'People on this project',
                              'aria-label': plural(s.members.length, 'person', 'people') + ' on this project', data: {fk: 'people'},
                              onclick: peopleDialog});
      s.members.slice(0, 6).forEach(m => av.appendChild(avatar(m.name, false, !m.active)));
      if (s.members.length > 6) av.appendChild(h('span', {class: 'pm-avatars-more', text: '+' + (s.members.length - 6)}));
      meta.appendChild(av);
      // Phones hide this line (the People dialog says it) — except the
      // read-only explanation, which a phone can't get from a hover title.
      meta.appendChild(me.readonly
        ? h('span', {class: 'pm-you pm-you-ro', text: 'You: ' + (ROLE_LABEL[me.role] || me.role) + ' · your account is read-only'})
        : h('span', {class: 'pm-you', text: 'You: ' + (ROLE_LABEL[me.role] || me.role)}));

      const ban = clear($('pm-head-banner'));
      if (p.ownerless) {
        const b = h('div', {class: 'pm-banner pm-banner-warn pm-head-banner', role: 'status'},
                    h('span', null, h('strong', {text: 'This project has no owner.'}),
                      me.can_claim ? ' You are the member with the longest time on it. Thus, you can become the owner.'
                                   : ' Its owner does not have access at this time. The next member in line can become the owner.'));
        if (me.can_claim) {
          b.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-primary', text: 'Become the owner', data: {fk: 'claim'},
            onclick: e => busy(e.currentTarget, PM.api('POST', '/claim-owner')).then(() => {
              PM.toast('✓ You are the owner');
              return PM.reload();
            }).catch(say)}));
        }
        ban.appendChild(b);
      }
      if (me.support) {
        // An administrator who is not a member. Rights are editor-like, so
        // say plainly whose project this is (no End button: support access
        // is simply what an admin has while the module is on).
        ban.appendChild(h('div', {class: 'pm-banner pm-banner-info pm-head-banner pm-support-banner', role: 'status'},
          h('span', null, glyph('ⓘ', 'Administrator view'),
            ' You see this project as an administrator (not a member).')));
      }
      $('pm-head-actions').hidden = false;
      $('pm-tab-budget').hidden = !PM.can.budget;
      $('pm-tab-settings').hidden = !PM.can.manage;
      tabCount('tasks', s.tasks.filter(t => t.status !== 'done').length);
      tabCount('discussion', showActivity() ? s.discussion_count : (s.comment_count != null ? s.comment_count : s.discussion_count));
      tabCount('files', s.counts && s.counts.files);
      tabCount('notes', s.counts && s.counts.notes);
      tabCount('meetings', (s.meetings || []).filter(m => m.status === 'scheduled' && m.meeting_date >= todayIso()).length);
      tabCount('contacts', s.contacts.length);
      pinHeader();
      if (PM.activeTab) showTabButton(PM.activeTab);
    }
    // Phones: let the title block scroll away and keep only the tab strip
    // pinned (projects.css reads --pm-pin).
    function pinHeader() {
      const head = $('pm-head');
      if (!head) return;
      if (!document.documentElement.classList.contains('mobile-view')) { head.style.removeProperty('--pm-pin'); return; }
      head.style.setProperty('--pm-pin', Math.max(0, head.offsetHeight - tabBar.offsetHeight - 6) + 'px');
    }
    window.addEventListener('resize', pinHeader);

    function reopen(btn) {
      if (!PM.can.manage) return;
      busy(btn, PM.api('PUT', '', {status: 'active'})).then(() => {
        PM.toast('✓ Project reopened');
        return PM.reload();          // every permission changes with it
      }).catch(say);
    }

    function peopleDialog() {
      const d = PM.dialog({title: 'People on this project', noDirtyGuard: true});
      const list = h('div', {class: 'pm-list'});
      PM.state.members.forEach(m => {
        list.appendChild(h('div', {class: 'pm-row'}, avatar(m.name, false, !m.active),
          h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: m.name + (m.id === PM.me.id ? ' (you)' : '')}),
            m.active ? null : h('span', {class: 'pm-row-sub', text: 'no longer has access'})),
          h('span', {class: 'pm-badge', text: ROLE_LABEL[m.role] || m.role})));
      });
      d.body.style.padding = '8px 6px';
      d.body.appendChild(list);
      if (PM.can.manage && !PM.me.archived) {
        d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Manage people…',
                                          onclick: () => { d.close(); PM.setTab('settings'); }}));
      }
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
    }
    function leaveProject() {
      if (PM.me.role === 'owner' || PM.me.support || PM.me.role === 'support' || PM.me.readonly) return;
      PM.confirm('Leave this project? You will not have access to it. Tasks assigned to you stay assigned.',
                 'Leave project').then(ok => {
        if (!ok) return;
        PM.api('DELETE', '/members/' + PM.me.id).then(() => {
          gone = true;                 // no poll, no "no longer available" flash on the way out
          stopPoll();
          window.location.href = '/projects';
        }, say);
      });
    }
    // The header's ⋯ menu. NOT a ToolsMenu: that panel is position:fixed
    // inside its wrapper, and the frosted header (backdrop-filter) is a
    // containing block for fixed descendants — the panel would land off
    // screen. This one is a popover on <body> (see below), keyboard-driven
    // from the button: ↓ / ↑ move, Enter picks, Esc closes.
    (function initHeadMenu() {
      const btn = h('button', {type: 'button', class: 'btn btn-sm btn-ghost', title: 'More', 'aria-label': 'More',
                               'aria-haspopup': 'menu', 'aria-expanded': 'false', 'aria-controls': 'pm-head-menu-list', text: '⋯'});
      const isOpen = () => !!(pop && pop.anchor === btn);
      function open(viaKeyboard) {
        if (!PM.state) return;
        const rows = [{label: 'People…', run: peopleDialog}];
        if (PM.can.manage) rows.push({label: 'Project settings', run: () => PM.setTab('settings')});
        if (PM.me.role !== 'owner' && !PM.me.support && PM.me.role !== 'support' && !PM.me.readonly) rows.push({label: 'Leave project…', cls: 'is-danger', run: leaveProject});
        rows.forEach(r => { r.kids = [h('span', {text: r.label})]; });
        openPop(btn, 'pm-head-menu-list', rows, null, row => { closePop(); btn.focus(); row.run(); }, 'menu');
        if (viaKeyboard) popMove(1);
      }
      btn.addEventListener('click', e => { if (isOpen()) closePop(); else open(e.detail === 0); });
      btn.addEventListener('keydown', e => {
        if (popKey(e, btn, false)) return;
        if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !isOpen()) { e.preventDefault(); open(false); popMove(e.key === 'ArrowDown' ? 1 : -1); }
      });
      btn.addEventListener('blur', () => setTimeout(() => { if (isOpen()) closePop(); }, 120));
      $('pm-head-menu').appendChild(btn);
    })();

    /* ── Popovers on <body> (search results, @mentions) ──────────────────── */
    // One at a time. Lives on <body> so no card / header can clip it, and
    // above the dialog layer because the mention list opens inside dialogs.
    let pop = null;            // {el, anchor, items: [button], active, onPick}
    function closePop() {
      if (!pop) return;
      const a = pop.anchor;
      pop.el.remove();
      pop = null;
      if (a) { a.setAttribute('aria-expanded', 'false'); a.removeAttribute('aria-activedescendant'); }
    }
    function placePop() {
      if (!pop) return;
      const r = pop.anchor.getBoundingClientRect();
      if (!r.width && !r.height) { closePop(); return; }
      const el = pop.el, vw = document.documentElement.clientWidth, vh = window.innerHeight, m = 8;
      el.style.minWidth = Math.min(Math.max(pop.role === 'menu' ? 190 : 240, r.width), vw - 2 * m) + 'px';
      const hgt = el.offsetHeight, w = el.offsetWidth;
      const below = vh - r.bottom - m, above = r.top - m;
      const top = (hgt <= below || below >= above) ? r.bottom + 4 : Math.max(m, r.top - 4 - hgt);
      el.style.top = Math.round(top) + 'px';
      // A menu hangs from its button's right edge; a list starts at its field's left.
      el.style.left = Math.round(Math.max(m, Math.min(pop.role === 'menu' ? r.right - w : r.left, vw - w - m))) + 'px';
    }
    function openPop(anchor, id, rows, note, onPick, role) {
      closePop();
      const el = h('div', {class: 'pm-pop', id, role: role || 'listbox'});
      const items = [];
      rows.forEach((row, i) => {
        const b = h('div', {class: 'pm-pop-item' + (row.cls ? ' ' + row.cls : ''), role: role === 'menu' ? 'menuitem' : 'option',
                            id: id + '-' + i, 'aria-selected': role === 'menu' ? null : 'false'},
                    row.kids);
        // mousedown, not click: the anchor must not lose focus first.
        b.addEventListener('mousedown', e => { e.preventDefault(); onPick(row, i); });
        el.appendChild(b);
        items.push(b);
      });
      if (note) el.appendChild(h('div', {class: 'pm-pop-note', text: note}));
      document.body.appendChild(el);
      pop = {el, anchor, items, active: -1, rows, onPick, role: role || 'listbox'};
      anchor.setAttribute('aria-expanded', 'true');
      placePop();
    }
    function popMove(step) {
      if (!pop || !pop.items.length) return;
      const n = pop.items.length;
      pop.active = pop.active < 0 ? (step > 0 ? 0 : n - 1) : (pop.active + step + n) % n;
      pop.items.forEach((b, i) => {
        b.classList.toggle('is-active', i === pop.active);
        if (b.hasAttribute('aria-selected')) b.setAttribute('aria-selected', i === pop.active ? 'true' : 'false');
      });
      pop.anchor.setAttribute('aria-activedescendant', pop.items[pop.active].id);
      pop.items[pop.active].scrollIntoView({block: 'nearest'});
    }
    // ↑ ↓ Enter Tab Esc for whichever input owns the open popover. Returns
    // true when it used the key.
    function popKey(e, anchor, tabPicks) {
      if (!pop || pop.anchor !== anchor) return false;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); popMove(e.key === 'ArrowDown' ? 1 : -1); return true; }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePop(); return true; }
      if ((e.key === 'Enter' || (tabPicks && e.key === 'Tab')) && pop.items.length) {
        const i = pop.active < 0 ? (tabPicks ? 0 : -1) : pop.active;
        if (i < 0) return false;
        e.preventDefault();
        pop.onPick(pop.rows[i], i);
        return true;
      }
      return false;
    }
    document.addEventListener('pointerdown', e => {
      if (pop && !pop.el.contains(e.target) && e.target !== pop.anchor) closePop();
    }, true);
    window.addEventListener('resize', placePop);
    window.addEventListener('scroll', e => { if (pop && !(e.target instanceof Node && pop.el.contains(e.target))) placePop(); }, true);

    /* ── Search inside the project ───────────────────────────────────────── */
    const TYPE_LABEL = {task: 'Task', comment: 'Comment', contact: 'Contact', note: 'Note', file: 'File',
                        budget_line: 'Budget', budget_source: 'Budget source', marker: 'Marker', meeting: 'Meeting'};
    (function initSearch() {
      const input = $('pm-search-q');
      let seq = 0, timer = null;
      function pick(row) {
        const r = row.res;
        closePop();
        input.value = '';
        input.blur();
        const params = {};
        Object.keys(r.params || {}).forEach(k => { if (LINK_PARAMS.indexOf(k) >= 0 && Number.isInteger(r.params[k])) params[k] = r.params[k]; });
        PM.setTab(TABS.indexOf(r.tab) >= 0 ? r.tab : 'overview', params);
      }
      async function run() {
        const q = input.value.trim();
        const my = ++seq;
        if (q.length < 2) { closePop(); return; }
        let j;
        try {
          // POST: the words never sit in a URL.
          j = await PM.api('POST', '/search', {q});
        } catch (e) {
          if (my === seq) openPop(input, 'pm-search-results', [], e.message, pick);
          return;
        }
        if (my !== seq || document.activeElement !== input) return;
        const rows = (j.results || []).map(r => ({res: r, kids: [
          h('span', {class: 'k', text: TYPE_LABEL[r.type] || 'Result'}),
          h('span', {class: 't', text: r.title || '(untitled)'}),
          r.snippet ? h('span', {class: 's', text: r.snippet}) : null]}));
        openPop(input, 'pm-search-results', rows, rows.length ? null : 'No item in this project agrees with the search.', pick);
      }
      input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 250); });
      input.addEventListener('keydown', e => {
        if (popKey(e, input, false)) return;
        if (e.key === 'Enter') { e.preventDefault(); clearTimeout(timer); run(); }
        else if (e.key === 'Escape' && input.value) { input.value = ''; seq++; }
      });
      input.addEventListener('blur', () => setTimeout(() => { if (pop && pop.anchor === input) closePop(); }, 120));
    })();

    /* ── Project text → DOM ──────────────────────────────────────────────── */
    // Escaped (text nodes only), newlines kept, "@Name" highlighted when
    // Name is a current member — matched longest name first with a
    // non-word character on both sides, as the server's mention rule does.
    // Nothing is ever linked. Scans by hand: no RegExp is built from names.
    const isWord = ch => !!ch && /[A-Za-z0-9_]/.test(ch);
    PM.richText = function (str) {
      const frag = document.createDocumentFragment();
      const text = String(str == null ? '' : str);
      const names = ((PM.state && PM.state.members) || []).map(m => m.name).filter(Boolean)
        .sort((a, b) => b.length - a.length);
      text.split('\n').forEach((line, li) => {
        if (li) frag.appendChild(document.createElement('br'));
        const lower = line.toLowerCase();
        let pos = 0, at = names.length ? line.indexOf('@') : -1;
        while (at >= 0) {
          let hit = null;
          if (!isWord(line.charAt(at - 1))) {
            hit = names.find(n => lower.startsWith(n.toLowerCase(), at + 1) && !isWord(line.charAt(at + 1 + n.length))) || null;
          }
          if (hit) {
            if (at > pos) frag.appendChild(document.createTextNode(line.slice(pos, at)));
            frag.appendChild(h('span', {class: 'pm-mention', text: line.slice(at, at + 1 + hit.length)}));
            pos = at + 1 + hit.length;
          }
          at = line.indexOf('@', hit ? pos : at + 1);
        }
        if (pos < line.length) frag.appendChild(document.createTextNode(line.slice(pos)));
      });
      return frag;
    };

    /* ── @mention autocomplete (members of THIS project only) ────────────── */
    function attachMentions(ta) {
      function find() {
        const before = ta.value.slice(0, ta.selectionStart);
        const m = /(^|[^A-Za-z0-9_])@([A-Za-z0-9_]*)$/.exec(before);
        return m ? {q: m[2].toLowerCase(), start: before.length - m[2].length - 1} : null;
      }
      function update() {
        const f = find();
        if (!f) { if (pop && pop.anchor === ta) closePop(); return; }
        const rows = PM.state.members.filter(m => m.active && m.id !== PM.me.id && m.name.toLowerCase().indexOf(f.q) >= 0)
          .slice(0, 6).map(m => ({name: m.name, cls: 'pm-pop-row', kids: [avatar(m.name, true), h('span', {text: m.name})]}));
        if (!rows.length) { if (pop && pop.anchor === ta) closePop(); return; }
        openPop(ta, 'pm-mention-list', rows, null, row => {
          const g = find();
          if (g) {
            const end = ta.selectionStart;
            ta.value = ta.value.slice(0, g.start) + '@' + row.name + ' ' + ta.value.slice(end);
            const caret = g.start + row.name.length + 2;
            ta.setSelectionRange(caret, caret);
          }
          closePop();
          ta.focus();
        });
      }
      ta.addEventListener('input', update);
      ta.addEventListener('click', update);
      ta.addEventListener('blur', () => setTimeout(() => { if (pop && pop.anchor === ta) closePop(); }, 120));
      // Returns true when the key belonged to the open list.
      return e => popKey(e, ta, true);
    }

    /* ── Comments: one row, one composer, one thread ─────────────────────── */
    // ONE comment row with its inline editor, so Edit and Delete behave the
    // same in a thread and in the Discussion feed.
    // hooks: {tail(), beginEdit(), endEdit(), removed(c), wrote(resp)} —
    // beginEdit() returns false when the owner already has an editor open
    // (the owner also holds its redraw while one is, rule (a)); tail() adds a
    // node to the head line (the feed says what the comment is attached to).
    function commentRow(c, hooks) {
      hooks = hooks || {};
      const begin = hooks.beginEdit || (() => true);
      const end = hooks.endEdit || (() => {});
      const item = h('div', {class: 'pm-cmt', role: 'listitem', data: {cid: c.id}});

      function paint() {
        const body = h('div', {class: 'pm-cmt-body'}, PM.richText(c.body));
        const acts = h('span', {class: 'pm-cmt-acts'});
        clear(item).append(avatar(c.author),
          h('div', {class: 'pm-cmt-bubble'},
            h('div', {class: 'pm-cmt-head'}, h('strong', {text: c.author}), h('time', {text: fmtWhen(c.at)}),
              c.edited_at ? h('span', {class: 'ed', text: '(edited)'}) : null,
              hooks.tail ? hooks.tail() : null, acts), body));
        if (c.can_edit && PM.can.comment) {
          acts.appendChild(h('button', {type: 'button', text: 'Edit', data: {fk: 'ce' + c.id},
                                        onclick: () => edit(body, acts)}));
        }
        if (c.can_delete) {
          acts.appendChild(h('button', {type: 'button', class: 'del', text: 'Delete', data: {fk: 'cd' + c.id},
                                        onclick: del}));
        }
      }
      function edit(body, acts) {
        if (!PM.can.comment || !begin()) return;
        acts.hidden = true;
        const ta = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 4000, 'aria-label': 'Edit comment'});
        ta.value = c.body;
        const key = attachMentions(ta);
        const done = () => { paint(); end(); };
        const save = h('button', {type: 'button', class: 'btn btn-xs btn-primary', text: 'Save'});
        save.addEventListener('click', () => {
          if (!ta.value.trim()) { PM.toast('Write a comment first.', true); return; }
          busy(save, PM.api('PUT', '/comments/' + c.id, {body: ta.value})).then(resp => {
            // Merged in place: a feed row is the same object plus its subject
            // and link, which the comment response does not repeat.
            if (resp.comment) Object.assign(c, resp.comment);
            if (hooks.wrote) hooks.wrote(resp);
            done();
          }, say);
        });
        ta.addEventListener('keydown', e => {
          if (key(e)) return;
          if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(); }
        });
        clear(body).append(ta, h('div', {class: 'pm-field-row', style: 'margin-top:6px'}, save,
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Cancel', onclick: done})));
        ta.focus();
      }
      function del() {
        PM.confirm('Delete this comment?', 'Delete').then(ok => {
          if (!ok) return;
          PM.api('DELETE', '/comments/' + c.id).then(resp => {
            if (hooks.removed) hooks.removed(c);
            if (hooks.wrote) hooks.wrote(resp);
          }, say);
        });
      }
      paint();
      return item;
    }

    // The comment box — a SEPARATE node from any list, so a refetch can't
    // touch what is being typed. post(text) -> Promise: it resolves once the
    // comment is in (the box clears), and rejects to a toast. Without the
    // right to comment this is the note that says why.
    function makeComposer(post1) {
      if (!PM.can.comment) {
        // Say WHY there is no comment box (a phone can't show a hover title).
        return h('p', {class: 'pm-note pm-no-comment', text: PM.me.readonly ? 'Your account is read-only. Thus, you cannot comment.'
          : PM.me.archived ? 'This project is archived. Thus, comments are closed.'
          : 'The owner set comments off for viewers.'});
      }
      const ta = h('textarea', {class: 'field-input field-textarea', rows: 2, maxLength: 4000,
                                placeholder: 'Write a comment… type @ to mention a person on the project',
                                'aria-label': 'Write a comment', 'aria-autocomplete': 'list', 'aria-expanded': 'false'});
      const post = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Post'});
      const key = attachMentions(ta);
      let sending = null;            // Enter twice must not post twice
      // → Promise<bool posted> (the task dialog's Save posts a draft too).
      const send = () => {
        if (sending) return sending;
        if (!PM.can.comment) {
          // The right went away (role, archive, "Viewers can comment") while a draft was here.
          PM.toast('You cannot comment on this project at this time. If you want to keep your text, copy it.', true);
          return Promise.resolve(false);
        }
        const text = ta.value.trim();
        if (!text) { ta.focus(); return Promise.resolve(false); }
        sending = busy(post, Promise.resolve().then(() => post1(text))).then(() => {
          sending = null;
          ta.value = '';
          return true;
        }, e => { sending = null; say(e); return false; });
        return sending;
      };
      post.addEventListener('click', send);
      const phone = document.documentElement.classList.contains('mobile-view');
      ta.addEventListener('keydown', e => {
        if (key(e)) return;
        // Desktop: Enter posts, Shift+Enter is a new line (the Comments tab's
        // rule). Phones: Enter is a new line, the button posts.
        if (e.key === 'Enter' && !e.shiftKey && !phone && !e.isComposing) { e.preventDefault(); send(); }
      });
      // Post sits on its own line under the box, right-aligned, with the hint.
      const composer = h('div', null, h('div', {class: 'pm-composer'}, ta),
                         h('div', {class: 'pm-composer-foot'},
                           h('p', {class: 'pm-composer-hint', text: phone ? 'Type @ to mention a person.' : 'Enter to post · Shift+Enter for a new line'}),
                           post));
      composer.textarea = ta;
      composer.send = send;
      return composer;
    }

    /* ── A comment thread (task dialog, file drawer) ─────────────────────── */
    // opts: {taskId | fileId | null, focusComment?, onPosted?, onCount?}.
    // ONE subject: a task, a file, or neither (a project-level comment).
    // Returns {el, composer, load, sync, hasDraft, postDraft}; while a comment
    // is being edited inline the list is not redrawn (rule (a)).
    function makeThread(opts) {
      opts = opts || {};
      const taskId = opts.taskId || null;
      const fileId = taskId ? null : (opts.fileId || null);        // one subject, never both
      const list = h('div', {class: 'pm-thread-list', role: 'list', 'aria-label': 'Comments'});
      const note = h('p', {class: 'pm-note', role: 'status'});
      const more = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Show earlier comments', hidden: true});
      const el = h('div', {class: 'pm-thread'}, more, note, list);
      let comments = [], seq = 0, loadedRev = null, editing = false, stale = false, mine = false;
      let target = opts.focusComment || null;

      // My own write: merge it, and remember this thread is already current.
      function own(resp) {
        mine = true;
        try { PM.applyWrite(resp); } finally { mine = false; }
        loadedRev = knownRev;
      }
      function bump(n) {
        if (taskId) {
          const t = PM.taskById(taskId);
          if (t) t.comment_count = Math.max(0, (t.comment_count || 0) + n);
        } else if (fileId) {
          // The file list belongs to projects_docs.js — only it can keep that
          // row's count; the bundle carries no files.
          if (opts.onCount) opts.onCount(n);
        } else {
          // discussion_count is the whole feed, so this is one short until the
          // write's own activity row arrives — the rev poll corrects it.
          bumpComments(n);
        }
      }

      function row(c) {
        return commentRow(c, {
          beginEdit: () => { if (editing) return false; editing = true; return true; },
          endEdit: () => { editing = false; if (stale) draw(); },
          removed: gone => { comments = comments.filter(x => x.id !== gone.id); bump(-1); draw(); },
          wrote: own,
        });
      }
      function draw() {
        if (editing) { stale = true; return; }
        stale = false;
        keepFocus(list, () => {
          clear(list);
          comments.forEach(c => list.appendChild(row(c)));
        });
        note.textContent = comments.length ? '' : (PM.can.comment ? 'No comments at this time. Start the conversation.' : 'No comments at this time.');
        note.hidden = !!comments.length;
        if (target) {
          const hit = Array.from(list.children).find(n => n.dataset.cid === String(target));
          if (hit) {
            hit.classList.add('is-target');
            hit.scrollIntoView({block: 'center'});
          } else {
            PM.toast('That item was deleted.', true);
          }
          target = null;
        }
      }

      async function load(older) {
        const my = ++seq;
        const rev = knownRev;
        let path = '/comments?' + (taskId ? 'task_id=' + taskId : fileId ? 'file_id=' + fileId : '');
        if (older && comments.length) path += '&before=' + comments[0].id;
        try {
          const j = await PM.api('GET', path);
          if (my !== seq) return;
          comments = older ? (j.comments || []).concat(comments) : (j.comments || []);
          more.hidden = !j.has_more;
          if (!older) loadedRev = rev;
          draw();
        } catch (e) {
          if (my !== seq) return;
          note.hidden = false;
          if (e.status === 404 && taskId) { note.textContent = 'This task was deleted.'; return; }
          if (e.status === 404 && fileId) { note.textContent = 'This file is not available at this time.'; return; }
          note.textContent = e.message;
        }
      }
      more.addEventListener('click', () => load(true));

      const composer = makeComposer(text => PM.api('POST', '/comments',
          Object.assign({body: text}, taskId ? {task_id: taskId} : fileId ? {file_id: fileId} : {})).then(resp => {
        if (resp.comment) comments.push(resp.comment);
        bump(1);
        own(resp);
        if (opts.onPosted) opts.onPosted();
        draw();
        const last = list.lastElementChild;
        if (last) last.scrollIntoView({block: 'nearest'});
      }));
      return {
        el, composer, load,
        hasDraft: () => !!(composer && composer.textarea && composer.textarea.value.trim()),
        postDraft: () => (composer && composer.send) ? composer.send() : Promise.resolve(false),
        // On 'state': refetch when the project moved since this thread loaded.
        sync() { if (!mine && loadedRev != null && knownRev !== loadedRev) load(); },
      };
    }
    PM.makeThread = makeThread;

    /* ── The project feed (the Discussion tab) ───────────────────────────── */
    // ONE stream, newest first: every comment in the project — on a task, on
    // a file, or here — and the project's own activity, interleaved. Each row
    // says what it is attached to and goes there. The composer posts a
    // project-level comment; a task's or a file's own thread is where those
    // are written.
    // Paging cursor: pm_comments and pm_activity have their own id sequences,
    // so it is composite — '<at>,<c|a>,<id>' of the oldest row held, sent back
    // exactly as the server spelled the timestamp.
    function makeFeed(opts) {
      opts = opts || {};
      const list = h('div', {class: 'pm-thread-list', role: 'list', 'aria-label': opts.activity ? 'Comments and activity' : 'Comments'});
      const note = h('p', {class: 'pm-note', role: 'status'});
      const more = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Show earlier', hidden: true});
      const el = h('div', {class: 'pm-thread'}, note, list, more);
      let items = [], seq = 0, loadedRev = null, editing = false, stale = false, mine = false, hasMore = false;
      let target = opts.focusComment || null, digs = 0;

      function own(resp) {
        mine = true;
        try { PM.applyWrite(resp); } finally { mine = false; }
        loadedRev = knownRev;
      }
      const isAct = it => it.kind === 'activity';
      // The server spells the cursor for each row ('<at>,<c|a>,<id>'); only
      // compose one if an older build did not.
      const cursor = it => it.cursor || (it.at + ',' + (isAct(it) ? 'a' : 'c') + ',' + it.id);
      // A row with no kind is a comment (the one-subject reply shape).
      const rows = j => ((j && Array.isArray(j.items) && j.items) || []).map(it => {
        if (!it.kind) it.kind = 'comment';
        return it;
      });

      // What the row hangs on: {type, id, label} for a task or a file, else
      // null — a project-level row is already here, and an activity row about
      // anything else has nowhere of its own to go.
      function subjectOf(it) {
        const s = it.subject || null, type = s && s.type;
        if (type !== 'task' && type !== 'file') return null;
        return {type: type, id: s.id, label: s.title || (type === 'task' ? 'a task' : 'a file')};
      }
      // The way back. A comment lands on itself there; an activity row only
      // opens its subject.
      function go(w, cid) {
        if (w.type === 'task') PM.openTask(w.id, cid ? {comment: cid} : null);
        else PM.setTab('files', cid ? {file: w.id, comment: cid} : {file: w.id});
      }

      function cmtRow(c) {
        return commentRow(c, {
          tail: () => {
            const w = subjectOf(c);
            if (!w) return h('span', {class: 'ed', text: 'in the discussion'});
            return h('span', {class: 'ed'}, w.type === 'task' ? 'on task ' : 'on file ',
              h('button', {type: 'button', class: 'pm-link-btn', text: w.label, data: {fk: 'fc' + c.id},
                           onclick: () => go(w, c.id)}));
          },
          beginEdit: () => { if (editing) return false; editing = true; return true; },
          endEdit: () => { editing = false; if (stale) draw(); },
          removed: gone => {
            // ids are per table: only a comment row can be this comment.
            items = items.filter(x => isAct(x) || x.id !== gone.id);
            bumpComments(-1);
            draw();
          },
          wrote: own,
        });
      }
      function actRow(a) {
        const main = h('span', {class: 'pm-row-main'}, h('span', {class: 'who', text: a.actor || ''}), ' ',
                       PM.richText(a.detail || ''));
        const when = h('time', {text: fmtWhen(a.at)});
        const w = subjectOf(a);
        // Most details name their subject ('created task “X”'); the ones that
        // don't ('changed the dates') get it added, so no row leaves you
        // wondering what it was about — and neither says it twice. The row
        // itself is the link, so nothing nests inside the button.
        if (w && (a.detail || '').indexOf(w.label) < 0) {
          main.append(' ', h('span', {class: 'ed'}, w.type === 'task' ? 'on task ' : 'on file ',
                                      h('span', {class: 'pm-link-btn', text: w.label})));
        }
        return h('div', {class: 'pm-activity', role: 'listitem'}, w
          ? h('button', {type: 'button', class: 'pm-row', data: {fk: 'fa' + a.id},
                         title: 'Open ' + w.label, onclick: () => go(w, null)}, main, when)
          : h('div', {class: 'pm-row'}, main, when));
      }
      function draw() {
        if (editing) { stale = true; return; }
        stale = false;
        keepFocus(list, () => {
          clear(list);
          items.forEach(it => list.appendChild(isAct(it) ? actRow(it) : cmtRow(it)));
        });
        note.textContent = items.length ? '' : (PM.can.comment ? 'No items here at this time. Start the conversation.' : 'No items here at this time.');
        note.hidden = !!items.length;
        more.hidden = !hasMore;
        if (target) {
          const hit = Array.from(list.children).find(n => n.dataset.cid === String(target));
          if (hit) {
            hit.classList.add('is-target');
            hit.scrollIntoView({block: 'center'});
            target = null;
          }
        }
      }

      async function load(older) {
        const my = ++seq;
        const rev = knownRev;
        let path = '/comments?feed=1' + (opts.activity ? '' : '&activity=0');
        if (older && items.length) path += '&before=' + encodeURIComponent(cursor(items[items.length - 1]));
        try {
          const j = await PM.api('GET', path);
          if (my !== seq) return;
          const page = rows(j);
          items = older ? items.concat(page) : page;
          hasMore = !!j.has_more;
          if (!older) loadedRev = rev;
          draw();
          if (target) {
            // A deep-linked comment can sit past the first page — activity
            // shares the stream — so page back a few times before giving up.
            if (hasMore && digs < 5) { digs++; load(true); }
            else {
              PM.toast(hasMore ? 'That comment is earlier in the list. Click Show earlier.' : 'That item was deleted.', true);
              target = null;
            }
          }
        } catch (e) {
          if (my !== seq) return;
          note.hidden = false;
          note.textContent = e.message;
        }
      }
      more.addEventListener('click', () => load(true));

      const composer = makeComposer(text => PM.api('POST', '/comments', {body: text}).then(resp => {
        if (resp.comment) {
          // Its activity row ("posted in the discussion") comes with the next
          // load; the comment itself goes straight to the top.
          items.unshift(Object.assign({kind: 'comment', subject: {type: 'project', id: null, title: ''}}, resp.comment));
        }
        bumpComments(1);
        own(resp);
        draw();
        const first = list.firstElementChild;
        if (first) first.scrollIntoView({block: 'nearest'});
      }));
      return {
        el, composer, load,
        hasDraft: () => !!(composer && composer.textarea && composer.textarea.value.trim()),
        // On 'state': refetch when the project moved since this feed loaded.
        // That is back to the newest page — anything paged in is re-fetched
        // on demand, as a thread does.
        sync() { if (!mine && loadedRev != null && knownRev !== loadedRev) { digs = 0; load(); } },
      };
    }

    /* ── Saving tasks ────────────────────────────────────────────────────── */
    let noticeEl = null, noticeTimer = null;
    function closeNotice() {
      clearTimeout(noticeTimer);
      if (noticeEl) { noticeEl.remove(); noticeEl = null; }
    }
    // NON-modal: the save is done; shifting is offered, never assumed.
    function conflictNotice(taskId, n) {
      closeNotice();
      noticeEl = h('div', {class: 'pm-notice', role: 'status'},
        h('span', {text: 'Saved — ' + plural(n, 'task') + ' now ' + (n === 1 ? 'starts' : 'start') + ' too early'}),
        PM.can.edit ? h('button', {type: 'button', class: 'btn btn-sm btn-accent', text: 'Review shift…',
                                   onclick: () => { closeNotice(); PM.reviewShift(taskId); }}) : null,
        h('button', {type: 'button', class: 'x', 'aria-label': 'Dismiss', text: '×', onclick: closeNotice}));
      document.body.appendChild(noticeEl);
      noticeTimer = setTimeout(closeNotice, 15000);
    }
    PM.saveTask = function (id, changes) {
      const t = PM.taskById(id);
      const keys = Object.keys(changes || {});
      const statusOnly = keys.length === 1 && keys[0] === 'status';
      if (!t || !(PM.can.edit || (statusOnly && canSetStatus(t)))) {
        // View-only: the handler is a no-op (the server would refuse anyway).
        PM.emit('state');
        return Promise.reject(new Error(t ? 'You have view-only access to this project.' : 'That item was deleted.'));
      }
      return PM.api('PUT', '/tasks/' + id, changes).then(resp => {
        PM.applyWrite(resp);
        if (resp.new_conflicts && resp.new_conflicts.length) conflictNotice(id, resp.new_conflicts.length);
        return resp;
      }, e => {
        PM.toast(e.message, true);
        if (e.status === 404 || e.status === 403) PM.reload().catch(() => {});
        else PM.emit('state');           // whatever was dragged snaps back
        throw e;
      });
    };

    PM.reviewShift = async function (taskId) {
      if (!PM.can.edit) return;
      let plan;
      try {
        plan = await PM.api('POST', '/tasks/' + taskId + '/shift-preview');
      } catch (e) { say(e); return; }
      const moves = plan.moves || [];
      const d = PM.dialog({title: 'Review the shift', wide: true, noDirtyGuard: true});
      const alt = overlapChoices(taskId, d);
      if (!moves.length) {
        d.body.appendChild(h('p', {class: 'pm-desc', text: 'No task must move. Each task here starts after the tasks that it depends on.'}));
        if (alt) d.body.appendChild(alt);
        d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
        return;
      }
      d.body.appendChild(h('p', {class: 'pm-desc',
        text: 'Each task below moves to the first date after the tasks that it depends on. Its length stays the same. No task moves until you click apply.'}));
      const tb = h('tbody');
      let withShow = 0;
      moves.forEach(m => {
        const days = PM.diffDays(m.old_start || m.old_due, m.new_start || m.new_due);
        if (m.show_id) withShow++;
        tb.appendChild(h('tr', null,
          h('td', null, m.is_milestone ? [glyph('◆', 'Milestone', 'pm-glyph-ms'), ' '] : null, m.title,
            m.show_id ? [' ', h('span', {class: 'pm-badge pm-badge-accent', title: 'This task has a linked show. The app does not move the show.', text: 'Linked show'})] : null),
          h('td', {class: 'd'}, h('span', {class: 'old', text: fmtRange(m.old_start, m.old_due)})),
          h('td', {class: 'd'}, h('span', {class: 'new', text: fmtRange(m.new_start, m.new_due)})),
          h('td', {class: 'd', text: '+' + plural(days || 0, 'day')})));
      });
      d.body.appendChild(h('div', {class: 'pm-scroll-x'}, h('table', {class: 'pm-shift-table'},
        h('thead', null, h('tr', null, h('th', {text: 'Task'}), h('th', {text: 'Was'}), h('th', {text: 'Becomes'}), h('th', {text: 'Moves'}))), tb)));
      if (withShow) {
        d.body.appendChild(h('div', {class: 'pm-banner'}, h('span', {
          text: 'The app does not move linked shows. Only the task dates change. Examine the ' + (withShow === 1 ? 'show' : 'shows') + ' yourself.'})));
      }
      if (alt) d.body.appendChild(alt);
      const apply = h('button', {type: 'button', class: 'btn btn-primary', text: 'Move ' + plural(moves.length, 'task')});
      apply.addEventListener('click', () => {
        busy(apply, PM.api('POST', '/tasks/' + taskId + '/shift', {token: plan.token})).then(resp => {
          d.close();
          closeNotice();
          PM.applyWrite(resp);
          PM.toast('✓ Moved ' + plural(resp.moved || moves.length, 'task'));
        }, e => {
          say(e);
          if (e.status === 409) { d.close(); PM.reload().catch(() => {}).then(() => PM.reviewShift(taskId)); }
        });
      });
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()}), apply);
      requestAnimationFrame(() => apply.focus({preventScroll: true}));
    };

    /* ── Accepted overlaps: a conflict that is not a real one ───────────── */
    // How many days `t` begins before the plain rule lets it, after `dep`.
    // Same arithmetic as the server (_edges): finish + gap − begin, where the
    // gap is 0 for a milestone and 1 otherwise.
    function earlyDays(t, dep) {
      const begin = t.start_date || t.due_date, fin = dep.due_date || dep.start_date;
      if (!begin || !fin) return 0;
      return Math.max(0, PM.diffDays(begin, PM.addDays(fin, t.is_milestone ? 0 : 1)));
    }
    // The "or accept it" block of the shift review: every conflicting edge
    // that touches `taskId` (its own, and its dependents'), each with
    // "Accept the overlap…". null when there is none.
    function overlapChoices(taskId, parent) {
      const me = PM.taskById(taskId);
      if (!me || !PM.can.edit) return null;
      const edges = [];
      (me.conflict_with || []).forEach(did => { const x = PM.taskById(did); if (x) edges.push([me, x]); });
      PM.state.tasks.forEach(o => { if ((o.conflict_with || []).indexOf(taskId) >= 0) edges.push([o, me]); });
      if (!edges.length) return null;
      const box = h('div', {class: 'pm-overlap-alt'},
        h('p', {class: 'pm-section-label', text: 'Or keep the dates'}),
        h('p', {class: 'pm-note', text: 'If you want the overlap (for example, a training on the last day of the install that it needs), accept it with a reason. Then it is not a conflict, unless the overlap becomes larger.'}));
      edges.forEach(([t, dep]) => {
        const n = earlyDays(t, dep);
        box.appendChild(h('div', {class: 'pm-row'},
          h('span', {class: 'pm-row-main', text: '“' + t.title + '” overlaps “' + dep.title + '” by ' + plural(n, 'day')}),
          h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Accept the overlap…',
                       onclick: () => { parent.close(); PM.acceptOverlap(t.id, dep.id); }})));
      });
      return box;
    }
    // Accept (or change / take back) the overlap on ONE dependency.
    PM.acceptOverlap = function (taskId, depId) {
      const t = PM.taskById(taskId), dep = PM.taskById(depId);
      if (!t || !dep || !PM.can.edit) return;
      const have = (t.dep_overlaps || {})[String(depId)] || null;
      const need = earlyDays(t, dep);
      const d = PM.dialog({title: have ? 'Accepted overlap' : 'Accept the overlap'});
      const days = h('input', {type: 'number', class: 'field-input', min: 1, max: 365, step: 1, style: 'max-width:120px'});
      days.value = String(Math.max(need, have ? have.days : 0, 1));
      const why = h('input', {type: 'text', class: 'field-input', maxLength: 300, autocomplete: 'off',
                              placeholder: 'For example: Training is on the last day of the install — the rig is up at that time'});
      why.value = have ? have.note : '';
      const msg = h('p', {class: 'pm-note', 'aria-live': 'polite'});
      const paint = () => {
        const n = Math.max(1, parseInt(days.value, 10) || 1);
        msg.textContent = '“' + t.title + '” can start a maximum of ' + plural(n, 'day') + ' before “' + dep.title +
          '” is complete, and it is not a conflict.' + (need > n ? ' ⚠ At this time it overlaps by ' + plural(need, 'day') + '. Thus, it continues to show as a conflict.' : '');
      };
      days.addEventListener('input', paint);
      paint();
      d.body.append(
        h('p', {class: 'pm-desc', text: '“' + t.title + '” depends on “' + dep.title + '”' +
          (need ? ' and starts ' + plural(need, 'day') + ' early.' : '.')}),
        field('Days of overlap that are fine', days),
        field('Why it’s fine', why, {required: true}),
        msg);
      if (have) {
        d.body.appendChild(h('p', {class: 'pm-note', text: 'Accepted by ' + (have.by || 'someone') + (have.at ? ' · ' + fmtWhen(have.at) : '') + '.'}));
      }
      const send = (body, btn, ok) => busy(btn, PM.api('PUT', '/tasks/' + taskId + '/deps/' + depId, body)).then(resp => {
        d.close();
        PM.applyWrite(resp);
        if (resp.new_conflicts && resp.new_conflicts.length) conflictNotice(taskId, resp.new_conflicts.length);
        else PM.toast(ok);
      }, say);
      const go = h('button', {type: 'button', class: 'btn btn-primary', text: have ? 'Save' : 'Accept'});
      go.addEventListener('click', () => {
        const n = parseInt(days.value, 10);
        if (!(n >= 1 && n <= 365)) { PM.toast('Days must be between 1 and 365.', true); days.focus(); return; }
        if (!why.value.trim()) { PM.toast('Write the reason for this overlap.', true); why.focus(); return; }
        send({overlap_days: n, note: why.value.trim()}, go, '✓ Overlap accepted');
      });
      why.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go.click(); } });
      if (have) {
        d.footer.appendChild(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Take it back',
          title: 'Count this overlap as a conflict again', onclick: e => send({overlap_days: 0}, e.currentTarget, '✓ Overlap not accepted at this time')})));
      }
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), go);
      requestAnimationFrame(() => (have ? days : why).focus({preventScroll: true}));
    };

    /* ── Group colours ───────────────────────────────────────────────────── */
    // The Timeline's palette (projects_gantt.js derives a group's automatic
    // colour from it by name), then the project colours.
    const GROUP_COLORS = [['#2563eb', 'Blue'], ['#0d9488', 'Teal'], ['#7c3aed', 'Violet'], ['#be123c', 'Crimson'],
                          ['#0891b2', 'Cyan'], ['#4d7c0f', 'Olive'], ['#a16207', 'Amber'], ['#db2777', 'Pink'],
                          ['#15803d', 'Green'], ['#4338ca', 'Indigo'], ['#0369a1', 'Sky'], ['#F57F20', 'Orange'],
                          ['#EAB308', 'Yellow'], ['#EF4444', 'Red'], ['#64748b', 'Slate']];
    PM.groupColorOverride = name => {
      const o = PM.state.group_colors || {};
      return (Object.prototype.hasOwnProperty.call(o, name) && isHex(o[name])) ? o[name] : '';
    };
    // A group's colour: its saved override, else a stable one hashed from the
    // NAME (never from the order groups arrive in — that would re-colour the
    // chart when a task moved group) over the first eleven GROUP_COLORS (a
    // prime count spreads the hash). "No group" ('') has none. The Timeline
    // and the Tasks list both read this.
    PM.groupColor = function (name) {
      const over = PM.groupColorOverride(name);
      if (over) return over;
      if (!name) return null;
      let x = 2166136261;
      for (let i = 0; i < name.length; i++) { x = Math.imul(x ^ name.charCodeAt(i), 16777619); }
      return GROUP_COLORS[(x >>> 0) % 11][0];
    };
    PM.editGroupColor = function (name) {
      if (!PM.can.edit || !name) return;
      const cur = PM.groupColorOverride(name);
      const d = PM.dialog({title: 'Group color', noDirtyGuard: true});
      const sw = swatches(cur, null, {colors: GROUP_COLORS, none: 'Automatic'});
      const custom = h('input', {type: 'color', class: 'pm-color-input', 'aria-label': 'Any color'});
      custom.value = cur || '#2563eb';
      custom.addEventListener('input', () => sw.set(custom.value));
      d.body.append(h('p', {class: 'pm-desc', text: 'Color for the group “' + name + '” on the Timeline and in the task list.'}),
        sw.el, h('label', {class: 'pm-check', style: 'margin-top:10px'}, custom, 'Any other color'));
      const go = h('button', {type: 'button', class: 'btn btn-primary', text: 'Save'});
      go.addEventListener('click', () => busy(go, PM.api('PUT', '/task-groups', {name, color: sw.get()})).then(resp => {
        d.close(); PM.applyWrite(resp); PM.toast('✓ Color saved');
      }, say));
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()}), go);
    };

    /* ── Teams ───────────────────────────────────────────────────────────── */
    // A team is a named set of members: picking it in "Assigned to" adds all
    // of them. Editing a team never changes tasks already assigned.
    PM.manageTeams = function (opts) {
      opts = opts || {};
      if (!PM.can.edit) return;
      const d = PM.dialog({title: 'Teams', wide: true, noDirtyGuard: true});
      const list = h('div', {class: 'pm-list pm-teams'});
      d.body.append(h('p', {class: 'pm-desc', text: 'A team puts some persons on a task at one time. If you change a team, the tasks that used it before do not change.'}), list);
      const write = (promise, ok) => promise.then(resp => { PM.applyWrite(resp); if (ok) PM.toast(ok); draw(); return resp; }, e => { say(e); throw e; });
      function editor(team) {
        const name = h('input', {type: 'text', class: 'field-input', maxLength: 120, autocomplete: 'off', placeholder: 'Team name', 'aria-label': 'Team name'});
        name.value = team ? team.name : '';
        // Only people still on the project: someone removed meanwhile is not
        // offered and must not ride along in the save (the server 400s).
        const isMember = u => PM.state.members.some(m => m.id === u);
        const picked = new Set(team ? team.member_ids.filter(isMember) : []);
        const boxes = h('div', {class: 'pm-team-people'});
        PM.state.members.forEach(m => {
          const cb = h('input', {type: 'checkbox', checked: picked.has(m.id)});
          cb.addEventListener('change', () => { if (cb.checked) picked.add(m.id); else picked.delete(m.id); });
          boxes.appendChild(h('label', {class: 'pm-check'}, cb, m.name));
        });
        const save = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: team ? 'Save team' : 'Add team'});
        const cancel = h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Cancel', onclick: draw});
        save.addEventListener('click', () => {
          if (!name.value.trim()) { PM.toast('Name the team.', true); name.focus(); return; }
          const body = {name: name.value.trim(), member_ids: Array.from(picked)};
          busy(save, write(team ? PM.api('PUT', '/teams/' + team.id, body) : PM.api('POST', '/teams', body),
                           team ? '✓ Team saved' : '✓ Team added')).catch(() => {});
        });
        name.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save.click(); } });
        const box = h('div', {class: 'pm-team-edit'}, field('Name', name), h('span', {class: 'field-label', text: 'People'}), boxes,
                      h('div', {class: 'form-actions', style: 'justify-content:flex-start;margin-top:8px'}, save, cancel));
        requestAnimationFrame(() => name.focus());
        return box;
      }
      function draw(editing) {
        clear(list);
        const teams = PM.state.teams || [];
        if (!teams.length && editing !== 'new') list.appendChild(h('p', {class: 'pm-empty', text: 'No teams at this time.'}));
        teams.forEach(t => {
          if (editing === t.id) { list.appendChild(editor(t)); return; }
          const names = t.member_ids.filter(u => PM.state.members.some(m => m.id === u)).map(PM.userName);
          list.appendChild(h('div', {class: 'pm-row'},
            h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: t.name}),
              h('span', {class: 'pm-row-sub', style: 'display:block', text: names.length ? names.join(', ') : 'Nobody at this time'})),
            h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Edit', onclick: () => draw(t.id)}),
            h('button', {type: 'button', class: 'btn btn-sm btn-danger-ghost', text: 'Delete', onclick: e => {
              const btn = e.currentTarget;
              PM.confirm('Delete the team “' + t.name + '”? Tasks keep the persons that are on them.', 'Delete')
                .then(ok => { if (ok) busy(btn, write(PM.api('DELETE', '/teams/' + t.id), '✓ Team deleted')).catch(() => {}); });
            }})));
        });
        if (editing === 'new') list.appendChild(editor(null));
      }
      draw(opts.create ? 'new' : null);
      d.footer.append(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-ghost', text: '+ New team', onclick: () => draw('new')})),
                      h('button', {type: 'button', class: 'btn btn-primary', text: 'Done', onclick: () => d.close()}));
    };

    // "Assigned to": chips for the people on the task, and one menu that adds
    // a person or a whole team. {el, get() → [ids], set(ids)}.
    function peoplePicker(initial, opts) {
      opts = opts || {};
      let ids = (initial || []).slice();
      const box = h('div', {class: 'pm-chips pm-people'});
      function draw() {
        const hadFocus = box.contains(document.activeElement) && document.activeElement.tagName === 'SELECT';
        clear(box);
        ids.forEach(uid => {
          const m = PM.state.members.find(x => x.id === uid);
          const label = m ? m.name + (m.active ? '' : ' (no access)') : '(not on project)';
          const chip = h('span', {class: 'pm-chip'}, avatar(m ? m.name : '?', true), h('span', {text: label}));
          if (!opts.disabled) {
            chip.appendChild(h('button', {type: 'button', class: 'pm-chip-x', 'aria-label': 'Take ' + label + ' off this task', text: '×',
              onclick: () => { ids = ids.filter(x => x !== uid); if (opts.onChange) opts.onChange(); draw(); }}));
          }
          box.appendChild(chip);
        });
        if (!ids.length && opts.disabled) box.appendChild(h('span', {class: 'pm-note', text: 'Unassigned'}));
        if (opts.disabled) return;
        const left = PM.state.members.filter(m => ids.indexOf(m.id) < 0);
        const teams = (PM.state.teams || []).map(t => {
          const add = t.member_ids.filter(u => ids.indexOf(u) < 0 && PM.state.members.some(m => m.id === u));
          return {value: 't' + t.id, label: t.name + ' (' + (add.length ? '+' + add.length : 'all on it') + ')', disabled: !add.length};
        });
        const items = [{value: '', label: ids.length ? 'Add someone…' : 'Assign someone…'}];
        if (teams.length) items.push({group: 'Teams', items: teams});
        if (left.length) items.push({group: 'People', items: left.map(m => ({value: 'u' + m.id, label: m.name + (m.active ? '' : ' (no access)')}))});
        if (PM.can.edit) items.push({group: 'More', items: [{value: 'manage', label: teams.length ? 'Manage teams…' : 'Make a team…'}]});
        if (items.length === 1) return;
        const pick = select(items, '', {'aria-label': 'Add a person or a team to this task'});
        pick.style.width = 'auto';
        pick.style.maxWidth = '100%';
        pick.addEventListener('change', () => {
          const v = pick.value;
          if (v === 'manage') { pick.value = ''; PM.manageTeams({create: !teams.length}); return; }
          if (v.charAt(0) === 'u') ids.push(+v.slice(1));
          else if (v.charAt(0) === 't') {
            const t = (PM.state.teams || []).find(x => 't' + x.id === v);
            if (t) t.member_ids.forEach(u => { if (ids.indexOf(u) < 0 && PM.state.members.some(m => m.id === u)) ids.push(u); });
          } else return;
          if (opts.onChange) opts.onChange();
          draw();
        });
        box.appendChild(pick);
        if (hadFocus) pick.focus();
      }
      draw();
      return {el: box, get: () => ids.slice(), set(v) { ids = (v || []).slice(); draw(); }, redraw: draw};
    }

    /* ── The task dialog ─────────────────────────────────────────────────── */
    let taskDlg = null;        // the open one: {id, d, sync}
    PM.on('state', () => { if (taskDlg) taskDlg.sync(); });

    PM.openTask = function (id, opts) {
      const t = PM.taskById(id);
      if (!t) { PM.toast('That item was deleted.', true); return; }
      if (taskDlg) taskDlg.d.close();
      taskDialog(t, opts || {});
      PM.emit('task', t.id);
    };
    // prefill: any task field ({title, description, assignee_ids, due_date,
    // group_name, …}) plus meeting_id — the meeting this task is an ACTION
    // ITEM of (sent with the create; the server checks it belongs here).
    // opts.onCreated(resp) runs after a successful create (e.g. the meeting
    // notes mark the line the task came from).
    PM.newTask = function (prefill, opts) {
      if (!PM.can.edit) return;
      if (taskDlg) taskDlg.d.close();
      taskDialog(null, {defaults: prefill || {}, onCreated: opts && typeof opts.onCreated === 'function' ? opts.onCreated : null});
    };
    // "From meeting: <title · date>" — the meeting a task came from, from the
    // bundle's compact list. '' when it is gone (or never was).
    function meetingLabel(mid) {
      const m = mid != null && (PM.state.meetings || []).find(x => x.id === +mid);
      return m ? m.title + ' · ' + PM.fmtDate(m.meeting_date) : '';
    }

    function taskDialog(task, opts) {
      const isNew = !task;
      const id = isNew ? null : task.id;
      const editable = PM.can.edit;
      const ownStatus = !isNew && !editable && canSetStatus(task);
      const snap = t => ({
        title: t.title || '', description: t.description || '', status: t.status || 'todo',
        priority: t.priority == null ? 1 : +t.priority, assignee_ids: PM.assignees(t).map(Number),
        group_name: t.group_name || '', start_date: t.start_date || null, due_date: t.due_date || null,
        is_milestone: !!t.is_milestone, milestone_date: t.milestone_date || null,
        contact_id: t.contact_id == null ? null : +t.contact_id,
        requires_file: !!t.requires_file, kind: t.kind || 'task',
        depends_on: (t.depends_on || []).slice().sort((a, b) => a - b)});
      let B = snap(task || opts.defaults || {});       // what the SERVER holds (the baseline)
      // A new task made from a meeting keeps its meeting id (not a field the
      // dialog edits: it only says where the task came from).
      const newMeetingId = isNew && opts.defaults && /^\d+$/.test(String(opts.defaults.meeting_id || '')) ? +opts.defaults.meeting_id : null;
      let baseStamp = isNew ? null : task.updated_at;
      let saving = false, deleted = false;
      const d = PM.dialog({title: isNew ? 'New task' : 'Task', xl: true,
                           noDirtyGuard: !editable && !ownStatus && !PM.can.comment,
                           askClose: () => askClose(),
                           onClose: () => { if (crew) crew.stop(); if (filesPanel) filesPanel.stop(); if (taskDlg && taskDlg.d === d) taskDlg = null; }});
      const ro = !editable;
      let crew = null;           // the task's crew lines (read-only; set below)
      let filesPanel = null;     // the task's files (3.78.0; set below)

      // Controls
      const title = h('input', {type: 'text', class: 'field-input', maxLength: 200, readOnly: ro, autocomplete: 'off'});
      const desc = h('textarea', {class: 'field-input field-textarea', rows: 4, maxLength: 10000, readOnly: ro});
      const status = select(STATUS_KEYS.map(k => ({value: k, label: PM.STATUS[k].label})), B.status,
                            {disabled: !(editable || ownStatus)});
      const priority = select([3, 2, 1, 0].map(k => ({value: k, label: PM.PRIORITY[k].label})), B.priority, {disabled: ro});
      const assignee = peoplePicker(B.assignee_ids, {disabled: ro, onChange: () => { d.overlay.dataset.dirty = '1'; }});
      const groupList = h('datalist', {id: 'pm-groups-' + (++fieldSeq)},
        PM.taskGroups().filter(g => g.name).map(g => h('option', {value: g.name})));
      const group = h('input', {type: 'text', class: 'field-input', maxLength: 120, readOnly: ro, list: groupList.id, autocomplete: 'off'});
      const start = h('input', {type: 'date', class: 'field-input', readOnly: ro});
      const due = h('input', {type: 'date', class: 'field-input', readOnly: ro});
      const milestone = h('input', {type: 'checkbox', disabled: ro});
      // A deliverable (3.78.0): Done needs a file on the task (server-checked).
      const needsFile = h('input', {type: 'checkbox', disabled: ro});
      // What the task is (3.79.0): a plain task, or the show's production
      // schedule / advance (its show's own editor opens inside the task).
      const kindSel = select([{value: 'task', label: 'Task'}, {value: 'schedule', label: 'Production schedule (a show’s schedule)'},
                              {value: 'advance', label: 'Advance (a show’s advance)'}], B.kind, {disabled: ro});
      kindSel.addEventListener('change', () => drawShow());
      // Key date: a point INSIDE the task's span, drawn as a ◆ on its bar
      // (milestone_date). Not the same as "Milestone", where the whole task
      // IS one day — then there is no span to mark and the input is off.
      const keySeq = ++fieldSeq;
      const keyDate = h('input', {type: 'date', class: 'field-input', readOnly: ro, id: 'pm-keydate-' + keySeq,
                                  'aria-describedby': 'pm-keydate-hint-' + keySeq});
      const keyHint = h('span', {class: 'pm-note pm-keydate-hint', id: 'pm-keydate-hint-' + keySeq, 'aria-live': 'polite'});
      function syncKeyDate() {
        const whole = milestone.checked;
        keyDate.disabled = whole;
        keyDate.min = start.value || '';
        keyDate.max = due.value || '';
        let msg = 'Optional. A ◆ on the bar at this date — for example, a delivery or sign-off during the work.';
        if (whole) msg = 'Off: a Milestone task is one day. Thus, the task is the ◆.';
        else if (keyDate.value && ((start.value && keyDate.value < start.value) || (due.value && keyDate.value > due.value))) {
          msg = '⚠ The date must be between the start and due dates.';
        }
        keyHint.textContent = msg;
        keyHint.classList.toggle('is-over', msg.charAt(0) === '⚠');
      }
      [start, due, keyDate].forEach(el => { el.addEventListener('input', syncKeyDate); el.addEventListener('change', syncKeyDate); });
      milestone.addEventListener('change', syncKeyDate);
      const contact = select([{value: '', label: 'None'}].concat(PM.state.contacts.map(c =>
        ({value: c.id, label: c.name + (c.company ? ' — ' + c.company : '')}))), B.contact_id, {disabled: ro});
      let deps = B.depends_on.slice();
      const depBox = h('div', {class: 'pm-chips'});
      const intOrNull = v => (v === '' || v == null) ? null : +v;

      const F = {
        title:        {get: () => title.value.trim(),        set: v => { title.value = v; }, el: title},
        description:  {get: () => desc.value.trim(),         set: v => { desc.value = v; }, el: desc},
        status:       {get: () => status.value,              set: v => { status.value = v; }, el: status},
        priority:     {get: () => +priority.value,           set: v => { priority.value = String(v); }, el: priority},
        assignee_ids: {get: () => assignee.get(),             set: v => { assignee.set(v); }, el: assignee.el},
        group_name:   {get: () => group.value.trim(),        set: v => { group.value = v; }, el: group},
        start_date:   {get: () => start.value || null,       set: v => { start.value = v || ''; syncKeyDate(); }, el: start},
        due_date:     {get: () => due.value || null,         set: v => { due.value = v || ''; syncKeyDate(); }, el: due},
        is_milestone: {get: () => milestone.checked,         set: v => { milestone.checked = !!v; syncKeyDate(); }, el: milestone},
        // A whole-day Milestone has no span to mark: its key date is cleared.
        // Ticking Milestone HERE clears it; a task that already was one keeps
        // whatever the server holds (never a hidden write on an unrelated save).
        milestone_date: {get: () => milestone.checked ? (B.is_milestone ? B.milestone_date : null) : (keyDate.value || null),
                         set: v => { keyDate.value = v || ''; syncKeyDate(); }, el: keyDate},
        contact_id:   {get: () => intOrNull(contact.value),  set: v => { contact.value = v == null ? '' : String(v); }, el: contact},
        requires_file: {get: () => needsFile.checked,        set: v => { needsFile.checked = !!v; }, el: needsFile},
        kind:         {get: () => kindSel.value,             set: v => { kindSel.value = v || 'task'; }, el: kindSel},
        depends_on:   {get: () => deps.slice().sort((a, b) => a - b), set: v => { deps = v.slice(); drawDeps(); }, el: depBox},
      };
      const same = (a, b) => Array.isArray(a) ? a.join(',') === (b || []).join(',') : a === b;
      const changed = k => !same(F[k].get(), B[k]);
      function changes() {
        const out = {};
        Object.keys(F).forEach(k => { if (changed(k)) out[k] = F[k].get(); });
        return out;
      }
      // Take the server's values. keepMine: a field I changed keeps my edit
      // (it then simply differs from the new baseline and is saved as mine).
      function fill(v, keepMine) {
        const mine = keepMine ? Object.keys(F).filter(changed) : [];
        Object.keys(F).forEach(k => { if (mine.indexOf(k) < 0) F[k].set(v[k]); });
        B = v;
      }

      function drawDeps() {
        clear(depBox);
        deps.forEach(did => {
          const t = PM.taskById(did);
          const cur = isNew ? null : PM.taskById(id);
          const ov = cur && (cur.dep_overlaps || {})[String(did)];
          const chip = h('span', {class: 'pm-chip'}, h('span', {text: t ? t.title : '(deleted task)'}));
          if (ov) {
            const lbl = 'Overlap of up to ' + plural(ov.days, 'day') + ' accepted: ' + ov.note;
            chip.appendChild(editable
              ? h('button', {type: 'button', class: 'pm-chip-ov', title: lbl, 'aria-label': lbl + ' — change', text: '≈ ' + ov.days + 'd',
                             onclick: () => PM.acceptOverlap(id, did)})
              : h('span', {class: 'pm-chip-ov', title: lbl, 'aria-label': lbl, text: '≈ ' + ov.days + 'd'}));
          }
          if (editable) {
            chip.appendChild(h('button', {type: 'button', class: 'pm-chip-x', 'aria-label': 'Remove dependency on ' + (t ? t.title : 'deleted task'),
              text: '×', onclick: () => { deps = deps.filter(x => x !== did); d.overlay.dataset.dirty = '1'; drawDeps(); }}));
          }
          depBox.appendChild(chip);
        });
        if (!deps.length && !editable) depBox.appendChild(h('span', {class: 'pm-note', text: 'Nothing'}));
        if (!editable) return;
        const groups = PM.taskGroups().map(g => ({group: g.name || 'No group',
          items: g.tasks.filter(t => t.id !== id && deps.indexOf(t.id) < 0).map(t => ({value: t.id, label: t.title}))}))
          .filter(g => g.items.length);
        if (!groups.length) return;
        const pick = select([{value: '', label: deps.length ? 'Add another…' : 'Choose a task…'}].concat(groups), '',
                            {'aria-label': 'Add a task that this task depends on'});
        pick.style.width = 'auto';
        pick.style.maxWidth = '100%';
        pick.addEventListener('change', () => {
          const v = +pick.value;
          if (v && deps.indexOf(v) < 0) { deps.push(v); drawDeps(); const again = depBox.querySelector('select'); if (again) again.focus(); }
        });
        depBox.appendChild(pick);
      }
      fill(B, false);

      // Banners (re-drawn on every 'state'; they are not inputs)
      const banners = h('div', {style: 'display:flex;flex-direction:column;gap:8px'});
      let updatedBy = null;
      function drawBanners() {
        clear(banners);
        const t = isNew ? null : PM.taskById(id);
        if (deleted) {
          banners.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'status'},
            h('span', {text: 'A different person deleted this task. Your text stays here and you can copy it. The app cannot save it.'})));
          return;
        }
        if (updatedBy != null) {
          banners.appendChild(h('div', {class: 'pm-banner', role: 'status', id: 'pm-task-updated'},
            h('span', null, h('strong', {text: 'Updated by ' + (updatedBy || 'someone') + ' — reload fields'}),
              h('span', {class: 'pm-note', style: 'display:block', text: 'The fields that you changed keep your edit. The other fields get the saved values.'})),
            h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Reload fields', onclick: () => {
              const cur = PM.taskById(id);
              if (cur) { fill(snap(cur), true); baseStamp = cur.updated_at; }
              updatedBy = null;
              drawBanners();
            }})));
        }
        if (!t) return;
        if (t.conflict) {
          const names = (t.conflict_with || []).map(x => { const o = PM.taskById(x); return o ? '“' + o.title + '”' : null; }).filter(Boolean);
          const one = (t.conflict_with || []).length === 1 ? t.conflict_with[0] : null;
          banners.appendChild(h('div', {class: 'pm-banner pm-banner-warn', id: 'pm-task-conflict'},
            h('span', null, glyph('⚠', 'Schedule conflict', 'pm-glyph-warn'), ' Starts before ' + (names.join(', ') || 'a task that it depends on') +
              (names.length > 1 ? ' are complete.' : ' is complete.')),
            editable ? h('span', {class: 'pm-banner-actions'},
              h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Move this task and the ones after it…',
                           onclick: () => PM.reviewShift(id)}),
              // One dependency: straight to accepting it. Several: the shift
              // review lists each one with its own "Accept the overlap…".
              h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: one ? 'It’s fine — accept the overlap…' : 'Accept an overlap…',
                           title: 'Keep the dates and write the reason for the overlap',
                           onclick: () => one ? PM.acceptOverlap(id, one) : PM.reviewShift(id)})) : null));
        }
        // Overlaps someone accepted and that are in use right now: say so,
        // with who and why — the justification is the point.
        Object.keys(t.overlap_ok || {}).forEach(k => {
          const dep = PM.taskById(+k), ov = (t.dep_overlaps || {})[k];
          if (!dep || !ov) return;
          banners.appendChild(h('div', {class: 'pm-banner pm-banner-ok'},
            h('span', null, glyph('≈', 'Accepted overlap', 'pm-glyph-ok'), ' Overlaps “' + dep.title + '” by ' + plural(t.overlap_ok[k], 'day') +
              ' — accepted' + (ov.by ? ' by ' + ov.by : '') + ': ', h('em', {text: ov.note})),
            editable ? h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Change…', onclick: () => PM.acceptOverlap(id, +k)}) : null));
        });
        const late = PM.state.tasks.filter(o => (o.conflict_with || []).indexOf(id) >= 0);
        if (late.length) {
          banners.appendChild(h('div', {class: 'pm-banner pm-banner-warn', id: 'pm-task-dependents'},
            h('span', null, glyph('⚠', 'Schedule conflict', 'pm-glyph-warn'), ' ' + plural(late.length, 'task') + ' that ' +
              (late.length === 1 ? 'depends' : 'depend') + ' on this task ' + (late.length === 1 ? 'starts' : 'start') + ' too soon.'),
            editable ? h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Shift dependent tasks…',
                                    onclick: () => PM.reviewShift(id)}) : null));
        }
      }

      // The linked show (3.79.0: a show task's panel). Re-drawn on every
      // 'state' unless the person is using one of its controls; the embedded
      // editor lives in its own box, rebuilt only when the show / kind change.
      const showRow = h('div', {class: 'pm-show-panel'});
      const embedBox = h('div', {class: 'pm-show-embed-box'});
      let embedSig = null;
      const phoneish = () => document.documentElement.classList.contains('mobile-view') ||
                             (window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
      function embedUrl(sid, kind) {
        return '/shows/' + sid + '?tab=' + (kind === 'advance' ? 'advance' : 'schedule') + '&embed=1';
      }
      function drawEmbed(t, s, kind) {
        const want = (t && s && (kind === 'schedule' || kind === 'advance')) ? s.id + '|' + kind : '';
        if (want === embedSig) return;
        embedSig = want;
        clear(embedBox);
        embedBox.hidden = !want;
        if (!want) return;
        const what = kind === 'advance' ? 'advance' : 'production schedule';
        const url = embedUrl(s.id, kind);
        if (phoneish()) {
          embedBox.appendChild(h('a', {class: 'btn btn-sm btn-primary no-prefetch', href: url, target: '_blank', rel: 'noopener',
                                      text: 'Open the ' + what + ' ↗'}));
          embedBox.appendChild(h('p', {class: 'pm-note', text: 'Opens full screen. It saves while you type. To come back here, close it.'}));
          return;
        }
        const frame = h('iframe', {class: 'pm-show-embed', src: url, loading: 'lazy',
                                   title: (kind === 'advance' ? 'Advance' : 'Production schedule') + ' of ' + s.name});
        embedBox.append(
          h('div', {class: 'pm-show-embed-head'},
            h('span', {class: 'pm-section-label', text: kind === 'advance' ? 'Advance' : 'Production schedule'}),
            h('span', {class: 'pm-note', text: 'This is the editor of the show. Changes save while you type.'}),
            h('a', {class: 'btn btn-xs btn-ghost no-prefetch', href: '/shows/' + s.id + '?tab=' + (kind === 'advance' ? 'advance' : 'schedule'),
                    target: '_blank', rel: 'noopener', text: 'Open on the show page ↗'})),
          frame);
      }
      // A debounced save inside the frame is flushed before the dialog goes.
      function flushEmbed() {
        const f = embedBox.querySelector('iframe');
        try {
          const w = f && f.contentWindow;
          if (w && typeof w.embedHasUnsaved === 'function' && w.embedHasUnsaved()) return w.embedFlush();
        } catch (e) { /* not loaded yet */ }
        return Promise.resolve(true);
      }
      function setTaskShow(sid, btn) {
        return busy(btn, PM.api('PUT', '/tasks/' + id + '/show', {show_id: sid})).then(resp => {
          const mine = (resp.tasks || []).find(x => x.id === id);
          if (mine) baseStamp = mine.updated_at;
          PM.applyWrite(resp);
          return PM.reload();
        }).catch(say);
      }
      const confirmShow = (sh, btn) => PM.confirmShow(sh, btn);
      function drawShow() {
        if (showRow.contains(document.activeElement)) return;     // someone is using it
        clear(showRow);
        const t = isNew ? null : PM.taskById(id);
        const kind = kindSel.value;
        if (!t) { drawEmbed(null, null, kind); return; }
        const linked = PM.state.shows || [];
        const s = t.show_id ? linked.find(x => x.id === t.show_id) : null;
        const head = h('div', {class: 'pm-field-row'});
        showRow.appendChild(head);
        if (t.show_id) {
          head.appendChild(h('span', {class: 'pm-section-label', text: 'Show'}));
          head.appendChild(s
            ? h('a', {class: 'pm-chip', href: '/shows/' + s.id, target: '_blank', rel: 'noopener', title: 'Open show (new tab)'},
                h('span', {text: 'Open show: ' + s.name}), h('span', {'aria-hidden': 'true', text: '↗'}))
            : h('span', {class: 'pm-chip'}, h('span', {text: 'Linked to a show that you cannot open'})));
          if (s && s.is_tentative) {
            head.appendChild(h('span', {class: 'pm-badge pm-badge-tentative', title: 'A private draft. Only the members of this project and admins see it',
                                        text: 'TENTATIVE'}));
            if (editable && PM.can.confirmShow) {
              head.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Confirm show…',
                                            onclick: e => confirmShow(s, e.currentTarget)}));
            }
          }
          if (s && (kind === 'schedule' || kind === 'advance')) {
            showRow.appendChild(h('p', {class: 'pm-note pm-show-progress', text: PM.showProgressText(s, kind)}));
          }
          if (s && s.follows) {
            const p = linked.find(x => x.id === s.follows);
            showRow.appendChild(h('p', {class: 'pm-note', text: 'Its schedule follows ' + (p ? p.name : 'another show') +
              ' (' + (s.follow_offset >= 0 ? '+' : '') + s.follow_offset + ' days). Thus, you cannot edit its schedule directly.'}));
          }
          if (editable) {
            const others = linked.filter(x => x.id !== t.show_id);
            head.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Unlink from task',
              title: 'The show stays linked to the project. Only the link from this task to the show stops',
              onclick: e => setTaskShow(null, e.currentTarget)}));
            if (others.length) {
              const pick = select([{value: '', label: 'Use another project show…'}].concat(others.map(x => ({value: x.id, label: x.name}))), '',
                                  {'aria-label': 'Link this task to a different linked show'});
              pick.style.width = 'auto';
              pick.addEventListener('change', () => { if (pick.value) setTaskShow(+pick.value, pick); });
              head.appendChild(pick);
            }
          }
          // Followers: one schedule, several shows (schedule tasks only).
          if (s && kind === 'schedule' && t.kind === 'schedule') {
            const fol = linked.filter(x => x.follows === s.id);
            const box = h('div', {class: 'pm-followers'},
              h('span', {class: 'pm-section-label', text: 'Shows that copy this schedule'}));
            fol.forEach(f => {
              box.appendChild(h('div', {class: 'pm-follower'},
                h('span', {text: f.name + ' (' + (f.follow_offset >= 0 ? '+' : '') + f.follow_offset + ' days)'}),
                editable ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Detach',
                  title: 'Keep its copy. From this time on, edit it separately',
                  onclick: e => {
                    const btn = e.currentTarget;
                    PM.confirm('Detach ' + f.name + '? It keeps the rows that it has at this time. It stops the copy from this schedule.', 'Detach')
                      .then(ok => ok && busy(btn, PM.api('DELETE', '/tasks/' + id + '/followers/' + f.id))
                        .then(resp => { PM.applyWrite(resp); return PM.reload(); }).catch(say));
                  }}) : null));
            });
            if (!fol.length) box.appendChild(h('span', {class: 'pm-note', text: 'None. A show one week after this show with the same schedule can follow this schedule.'}));
            const cand = linked.filter(x => x.id !== s.id && !x.follows && !linked.some(y => y.follows === x.id) && !s.follows);
            if (editable && cand.length) {
              const pick = select([{value: '', label: 'Add a show…'}].concat(cand.map(x => ({value: x.id, label: x.name}))), '',
                                  {'aria-label': 'A linked show that must copy this schedule'});
              pick.style.width = 'auto';
              const gap = h('input', {type: 'number', class: 'field-input', step: 1, min: -3660, max: 3660, placeholder: 'auto',
                                      style: 'width:90px', 'aria-label': 'Gap in days (blank = between their first dates)'});
              const add = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Follow', onclick: () => {
                if (!pick.value) { PM.toast('Pick a show.', true); return; }
                const name = (cand.find(x => x.id === +pick.value) || {}).name || 'that show';
                PM.confirm('Replace the schedule of ' + name + ' with a shifted copy of this schedule? Its schedule at this time stays in its history. ' +
                           'After that, it is read-only on that show and it gets each change that you make here.', 'Follow').then(ok => {
                  if (!ok) return;
                  const body = {show_id: +pick.value};
                  if (gap.value !== '') body.offset = +gap.value;
                  busy(add, PM.api('POST', '/tasks/' + id + '/followers', body))
                    .then(resp => { PM.applyWrite(resp); PM.toast('✓ ' + name + ' follows this schedule (' + (resp.offset >= 0 ? '+' : '') + resp.offset + ' days)'); return PM.reload(); })
                    .catch(say);
                });
              }});
              box.appendChild(h('div', {class: 'pm-field-row'}, pick, h('label', {class: 'pm-note'}, 'Gap (days) ', gap), add));
            }
            showRow.appendChild(box);
          }
        } else if (editable) {
          const linkable = linked;
          if (kind !== 'task' && linkable.length) {
            const pick = select([{value: '', label: 'Use a show linked to this project…'}].concat(linkable.map(x =>
              ({value: x.id, label: x.name + (x.is_tentative ? ' (tentative)' : '')}))), '',
              {'aria-label': 'Point this task at a linked show'});
            pick.style.width = 'auto';
            pick.addEventListener('change', () => { if (pick.value) setTaskShow(+pick.value, pick); });
            head.appendChild(pick);
          }
          if (PM.can.createShow) {
            const cur = PM.taskById(id) || t;
            const dflt = () => ({task_id: id, name: cur.title,
                        show_date: cur.is_milestone ? (cur.due_date || cur.start_date) : (cur.start_date || cur.due_date),
                        onDone: resp => { const mine = (resp.tasks || []).find(x => x.id === id); if (mine) baseStamp = mine.updated_at; }});
            if (kind !== 'task') {
              head.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Start a draft show…',
                title: 'A tentative show. It is private to this project until a person confirms it',
                onclick: () => PM.newShow(Object.assign(dflt(), {tentative: true}))}));
            }
            head.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Make a show from this…',
                                          onclick: () => PM.newShow(dflt())}));
          }
        }
        drawEmbed(t, s, t.kind === kind ? kind : 'task');
      }

      // The meeting this task is an action item of (a link, when the
      // Meetings tab is deployed to open it).
      const meetingRow = h('div', {class: 'pm-field-row pm-task-meeting'});
      let meetingDrawn = null;
      function drawMeeting() {
        const t = isNew ? null : PM.taskById(id);
        const mid = isNew ? newMeetingId : (t && t.meeting_id != null ? +t.meeting_id : null);
        const label = mid != null ? meetingLabel(mid) : '';
        const sig = mid + '|' + label;
        if (sig === meetingDrawn) return;        // don't rebuild a focused link on every poll
        meetingDrawn = sig;
        clear(meetingRow);
        meetingRow.hidden = mid == null;
        if (mid == null) return;
        meetingRow.appendChild(h('span', {class: 'pm-section-label', text: 'From meeting'}));
        if (!label) { meetingRow.appendChild(h('span', {class: 'pm-chip'}, h('span', {text: 'A deleted meeting'}))); return; }
        meetingRow.appendChild(typeof PM.openMeeting === 'function' && !isNew
          ? h('button', {type: 'button', class: 'pm-chip pm-chip-link', title: 'Open the meeting',
                         onclick: () => d.ask().then(closed => { if (closed && typeof PM.openMeeting === 'function') PM.openMeeting(mid); })},
              h('span', {text: label}), h('span', {'aria-hidden': 'true', text: '→'}))
          : h('span', {class: 'pm-chip'}, h('span', {text: label})));
      }

      d.body.append(banners,
        field('Title', title, {required: editable}),
        field('What it is', kindSel),
        field('Description', desc),
        h('div', {class: 'form-row cols-2'}, field('Status', status), field('Priority', priority)),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Assigned to'}), assignee.el),
        h('div', {class: 'form-row cols-3'}, field('Start', start), field('Due', due),
          (() => { const g = field('Key date (◆ on the bar)', keyDate); g.appendChild(keyHint); return g; })()),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Milestone'}),
          h('label', {class: 'pm-check', style: 'min-height:38px'}, milestone,
            'The whole task is one day (◆ instead of a bar)')),
        h('div', {class: 'form-row cols-2'}, h('div', null, field('Group', group), groupList), field('Contact', contact)),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Depends on (must finish first)'}), depBox),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Deliverable'}),
          h('label', {class: 'pm-check', style: 'min-height:38px'}, needsFile,
            'Needs a file. You cannot mark it Done until a person uploads a file to this task')),
        showRow, embedBox, meetingRow);
      if (!isNew && typeof PM.taskFilesPanel === 'function') {
        filesPanel = PM.taskFilesPanel({taskId: id});
        d.body.appendChild(filesPanel.el);
      } else if (isNew) {
        d.body.appendChild(h('p', {class: 'pm-note', text: 'After you add the task, you can upload files (drafts and the completed deliverable).'}));
      }
      if (!isNew) {
        crew = taskCrewList(id, d);
        d.body.appendChild(crew.el);
      }
      if (ownStatus) {
        d.body.insertBefore(h('p', {class: 'pm-note', text: 'This task is assigned to you. You can set its status. All other items are view-only.'}), d.body.children[1]);
      }

      // Comments + History (existing tasks)
      let thread = null;
      if (!isNew) {
        const tabC = h('button', {type: 'button', class: 'pm-seg-btn', 'aria-pressed': 'true', text: 'Comments'});
        const tabH = h('button', {type: 'button', class: 'pm-seg-btn', 'aria-pressed': 'false', text: 'History'});
        const paneC = h('div'), paneH = h('div', {hidden: true});
        thread = makeThread({taskId: id, focusComment: opts.comment || null,
                             // posting a comment is not an unsaved field edit
                             onPosted: () => { if (!Object.keys(changes()).length) d.clean(); }});
        paneC.append(thread.el, thread.composer || '');
        let histLoaded = false;
        async function loadHistory() {
          histLoaded = true;
          clear(paneH).appendChild(h('p', {class: 'pm-note', text: 'Loading…'}));
          try {
            const j = await PM.api('GET', '/activity?entity=task&entity_id=' + id);
            clear(paneH);
            if (!(j.items || []).length) { paneH.appendChild(h('p', {class: 'pm-note', text: 'No history at this time.'})); return; }
            paneH.appendChild(activityList(j.items));
          } catch (e) {
            histLoaded = false;
            clear(paneH).appendChild(h('p', {class: 'pm-note', text: e.message}));
          }
        }
        const pickTab = hist => {
          tabC.setAttribute('aria-pressed', hist ? 'false' : 'true');
          tabH.setAttribute('aria-pressed', hist ? 'true' : 'false');
          paneC.hidden = hist; paneH.hidden = !hist;
          if (hist && !histLoaded) loadHistory();
        };
        tabC.addEventListener('click', () => pickTab(false));
        tabH.addEventListener('click', () => pickTab(true));
        d.body.append(h('hr', {class: 'pm-hr'}), h('div', {class: 'pm-seg', style: 'align-self:flex-start', role: 'group', 'aria-label': 'Comments or history'}, tabC, tabH), paneC, paneH);
        thread.load();
      }

      // Closing (×, Esc, backdrop, Cancel): a comment typed but not posted
      // is never dropped silently — and neither are unsaved field changes.
      function askClose() {
        // An edit typed into the embedded schedule / advance is saved first.
        return flushEmbed().then(ok => ok ? askClose2()
          : PM.confirm('The app did not save an edit in the editor of the show. Close the dialog?', 'Close')
              .then(go => (go ? askClose2() : false)));
      }
      function askClose2() {
        const draft = !!(thread && thread.hasDraft());
        const dirtyFields = (editable || ownStatus) && !deleted && Object.keys(changes()).length > 0;
        if (!draft) return dirtyFields ? PM.confirm('You have unsaved changes. Discard them?', 'Discard') : Promise.resolve(true);
        return PM.choose(dirtyFields ? 'Your comment is not posted, and your changes to this task are not saved.'
                                     : 'Your comment is not posted.',
          [{label: 'Keep editing', value: null}, {label: 'Discard', value: 'discard', kind: 'danger'},
           {label: dirtyFields ? 'Post and save' : 'Post comment', value: 'post', kind: 'primary'}]).then(v => {
          if (v === 'discard') return true;
          if (v !== 'post') return false;
          if (dirtyFields) { save(); return false; }      // save() closes when both went through
          return thread.postDraft();
        });
      }

      // Footer
      const saveBtn = h('button', {type: 'button', class: 'btn btn-primary', text: isNew ? 'Add task' : 'Save'});
      async function save() {
        if (deleted || saving || !(editable || ownStatus)) return;
        const v = {};
        Object.keys(F).forEach(k => { v[k] = F[k].get(); });
        if (editable && !v.title) { PM.toast('Enter a title for the task.', true); title.focus(); return; }
        if (editable && v.start_date && v.due_date && v.due_date < v.start_date) {
          PM.toast('The due date is before the start date.', true); due.focus(); return;
        }
        saving = true;
        try {
          await flushEmbed();
          // Save takes a typed comment with it (it used to vanish silently):
          // post it first; a failed post keeps the dialog open with the text.
          let posted = false;
          if (thread && thread.hasDraft()) {
            if (!(await thread.postDraft())) return;
            posted = true;
          }
          if (isNew) {
            if (newMeetingId != null) v.meeting_id = newMeetingId;
            const resp = await busy(saveBtn, PM.api('POST', '/tasks', v));
            d.close();
            PM.applyWrite(resp);
            if (opts.onCreated) { try { opts.onCreated(resp); } catch (e2) { /* the caller's own trouble; the task exists */ } }
            if (resp.new_conflicts && resp.new_conflicts.length) conflictNotice(resp.id, resp.new_conflicts.length);
            else PM.toast('✓ Task added');
          } else {
            // PARTIAL: only what I changed — someone else's edit to another
            // field of this task is never written back over.
            const ch = changes();
            if (!editable) Object.keys(ch).forEach(k => { if (k !== 'status') delete ch[k]; });
            if (!Object.keys(ch).length) { d.close(); if (posted) PM.toast('✓ Comment posted'); return; }
            const resp = await busy(saveBtn, PM.saveTask(id, ch));
            d.close();
            if (!(resp.new_conflicts && resp.new_conflicts.length)) PM.toast(posted ? '✓ Saved · comment posted' : '✓ Saved');
          }
        } catch (e) {
          if (isNew) say(e);              // PM.saveTask already toasted
        } finally {
          saving = false;
        }
      }
      saveBtn.addEventListener('click', save);
      [title, group, start, due].forEach(n => n.addEventListener('keydown', e => {
        if (e.key === 'Enter' && (editable || ownStatus)) { e.preventDefault(); save(); }
      }));
      if (!isNew && editable) {
        d.footer.appendChild(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Delete', onclick: e => {
          const btn = e.currentTarget;
          PM.confirm('Delete this task? You can restore it from Tasks → Tools → Deleted tasks.', 'Delete').then(ok => {
            if (!ok) return;
            saving = true;
            busy(btn, PM.api('DELETE', '/tasks/' + id)).then(resp => {
              d.close();
              dropTask(id);
              PM.applyWrite(resp);
              PM.toast('✓ Task deleted');
            }, e2 => { saving = false; say(e2); });
          });
        }})));
      }
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-ghost', text: (editable || ownStatus) ? 'Cancel' : 'Close', onclick: () => d.ask()}));
      if (editable || ownStatus) d.footer.appendChild(saveBtn);

      drawBanners();
      drawShow();
      drawMeeting();
      if (opts.comment) requestAnimationFrame(() => { /* focus stays on the list for a deep link */ d.el.focus({preventScroll: true}); });

      // What a poll (or my own other write) changes while this dialog is
      // open. Never rebuild the fields; never overwrite silently.
      function sync() {
        if (isNew) {            // a team made from this dialog's picker appears in it
          if (!assignee.el.contains(document.activeElement)) assignee.redraw();
          return;
        }
        if (saving) return;
        const t = PM.taskById(id);
        if (!t) { deleted = true; saveBtn.disabled = true; drawBanners(); return; }
        if (t.updated_at !== baseStamp) {
          const typing = document.activeElement && d.body.contains(document.activeElement) &&
                         Object.keys(F).some(k => F[k].el === document.activeElement || F[k].el.contains(document.activeElement));
          if (Object.keys(changes()).length || typing) {
            updatedBy = t.updated_name || '';
          } else {
            fill(snap(t), false);
            baseStamp = t.updated_at;
          }
        }
        drawBanners();
        drawShow();
        drawMeeting();
        // Accepted-overlap marks on the dependency chips, and the people /
        // teams on offer — unless someone is using those controls right now.
        if (!depBox.contains(document.activeElement)) drawDeps();
        if (!assignee.el.contains(document.activeElement)) assignee.redraw();
        if (crew) crew.refresh();
        if (thread) thread.sync();
      }
      taskDlg = {id, d, sync};
    }

    // [{actor, detail, at}] → rows "Dan Lupo created task “…” · when"
    function activityList(items) {
      const list = h('div', {class: 'pm-list pm-activity'});
      items.forEach(a => {
        list.appendChild(h('div', {class: 'pm-row'}, h('span', {class: 'pm-row-main'},
          h('span', {class: 'who', text: a.actor}), ' ', a.detail), h('time', {text: fmtWhen(a.at)})));
      });
      return list;
    }

    // Confirm a tentative show (3.79.0): it becomes an ordinary show.
    PM.confirmShow = function confirmShow(s, btn, override) {
      const go = () => busy(btn, PM.api('POST', '/shows/' + s.id + '/confirm', override ? {override_availability: true} : {}))
        .then(resp => { PM.applyWrite(resp); PM.toast('✓ ' + s.name + ' is a confirmed show'); return PM.reload(); })
        .catch(e => {
          const body = e && e.data;
          if (body && body.needs_override) {
            PM.confirm(body.error + ' Confirm anyway?', 'Confirm anyway').then(ok => { if (ok) confirmShow(s, btn, true); });
          } else say(e);
        });
      if (override) return go();
      PM.confirm('Confirm “' + s.name + '”? It becomes a usual show that all users can see. Its labor goes to the Labor Scheduler. Its gear books inventory.',
                 'Confirm show').then(ok => { if (ok) go(); });
    };

    /* ── Shows: create a real one, or link an existing one ───────────────── */
    PM.newShow = function (defaults) {
      defaults = defaults || {};
      if (!PM.can.edit) return;
      if (!PM.can.createShow) { PM.toast('Your account cannot make shows.', true); return; }
      const fromTask = !!defaults.task_id;
      const d = PM.dialog({title: fromTask ? 'Make a show from this task' : 'New show'});
      const name = h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off'});
      name.value = defaults.name || '';
      const date = h('input', {type: 'date', class: 'field-input'});
      date.value = defaults.show_date || '';
      const vl = h('datalist', {id: 'pm-venues-' + (++fieldSeq)}, (PM.state.venues || []).map(v => h('option', {value: String(v)})));
      const venue = h('input', {type: 'text', class: 'field-input', maxLength: 200, list: vl.id, autocomplete: 'off'});
      venue.value = defaults.venue || '';
      const mode = select([{value: 'show', label: 'Show'}, {value: 'event', label: 'Event'}], defaults.show_mode || 'show');
      // Tentative (3.79.0): a private draft — only this project's members
      // (and admins) see it until someone presses Confirm show.
      const tent = h('input', {type: 'checkbox'});
      tent.checked = !!defaults.tentative;
      // Which schedule / advance task the new show belongs to (not when the
      // dialog was opened FROM a task — that task is the one).
      const taskOpts = fromTask ? [] : PM.state.tasks.filter(t => !t.show_id && (t.kind === 'schedule' || t.kind === 'advance'))
        .map(t => ({value: t.id, label: t.title + ' (' + (t.kind === 'schedule' ? 'Production schedule' : 'Advance') + ')'}));
      const taskPick = taskOpts.length ? select([{value: '', label: 'None'}].concat(taskOpts), '') : null;
      const warn = h('div', {class: 'pm-banner pm-banner-warn', role: 'note'});
      function drawWarn() {
        clear(warn).append(tent.checked
          ? h('span', null, h('strong', {text: 'A tentative show: a private draft.'}),
              ' Only the members of this project and admins see it. Its labor and gear are drafts (no scheduling, no inventory) until a person confirms the show.')
          : h('span', null, h('strong', {text: 'This makes a show that all users of 3·2·1→Theater can see.'}),
              ' The project itself stays private.'));
      }
      tent.addEventListener('change', drawWarn);
      drawWarn();
      // "Create and add another": the shows made in this dialog so far.
      const made = h('div', {class: 'pm-made', role: 'status', hidden: true});
      const madeNames = [];
      d.body.append(
        warn,
        made,
        field('Show name', name, {required: true}),
        h('div', {class: 'form-row cols-2'}, field('Date', date), field('Type', mode)),
        h('div', null, field('Venue', venue), vl),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Tentative'}),
          h('label', {class: 'pm-check', style: 'min-height:38px'}, tent,
            'Not sure at this time — keep it a private draft in this project')),
        taskPick ? field('For task', taskPick) : null);
      const go = h('button', {type: 'button', class: 'btn btn-primary', text: 'Create show'});
      const again = fromTask ? null : h('button', {type: 'button', class: 'btn btn-ghost', text: 'Create and add another',
                                                  title: 'Make this show and keep the dialog open for the next show (the venue and type stay)'});
      const cancel = h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()});
      function create(keepOpen) {
        if (!name.value.trim()) { PM.toast('Enter a name for the show.', true); name.focus(); return; }
        const body = {name: name.value, show_date: date.value || null, venue: venue.value, show_mode: mode.value,
                      tentative: tent.checked};
        const tsel = taskPick && taskPick.value ? +taskPick.value : null;
        const call = fromTask ? PM.api('POST', '/tasks/' + defaults.task_id + '/to-show', body)
                              : PM.api('POST', '/shows', tsel ? {new: body, task_id: tsel} : {new: body});
        if (again) again.disabled = true;
        busy(go, call).then(resp => {
          if (again) again.disabled = false;
          if (typeof defaults.onDone === 'function') defaults.onDone(resp);
          PM.applyWrite(resp);
          if (keepOpen) {
            madeNames.push(body.name.trim());
            made.hidden = false;
            clear(made).append(h('strong', {text: '✓ Created ' + madeNames.length + (madeNames.length === 1 ? ' show: ' : ' shows: ')}),
                               madeNames.join(', '));
            name.value = '';
            if (taskPick) taskPick.value = '';
            cancel.textContent = 'Done';
            d.clean();
            name.focus();
            PM.toast('✓ Show made. Add the next show');
          } else {
            d.close();
            PM.toast(madeNames.length ? '✓ ' + (madeNames.length + 1) + ' shows created' : '✓ Show created');
          }
          return PM.reload();          // the linked-shows list comes with the bundle
        }).catch(e => { if (again && again.isConnected) again.disabled = false; say(e); });
      }
      go.addEventListener('click', () => create(false));
      if (again) again.addEventListener('click', () => create(true));
      // Enter goes through the buttons, which are disabled while a create is
      // in flight — a repeated Enter must never POST a second (real) show.
      name.addEventListener('keydown', e => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        if (e.repeat) return;
        const b = (again && e.shiftKey) ? again : go;
        if (!b.disabled && !go.disabled) b.click();
      });
      d.footer.append(cancel, again, go);
    };

    // A search-and-pick dialog (the app's contacts): POSTs {q}, lists the
    // results as buttons. Typing in it is not "unsaved changes".
    function pickDialog(title, placeholder, path, rowOf, onPick, emptyText) {
      const d = PM.dialog({title, noDirtyGuard: true});
      const q = h('input', {type: 'search', class: 'field-input', placeholder, 'aria-label': placeholder, maxLength: 200, autocomplete: 'off'});
      const out = h('div', {class: 'pm-list', role: 'list', style: 'margin:0 -22px -22px'});
      let seq = 0, timer = null;
      async function run() {
        const my = ++seq;
        try {
          const j = await PM.api('POST', path, {q: q.value.trim()});
          if (my !== seq) return;
          clear(out);
          const res = j.results || [];
          if (!res.length) { out.appendChild(h('p', {class: 'pm-empty', text: emptyText})); return; }
          res.forEach(r => {
            const b = h('button', {type: 'button', class: 'pm-row', role: 'listitem'}, rowOf(r));
            b.addEventListener('click', () => onPick(r, d, b));
            out.appendChild(b);
          });
        } catch (e) {
          if (my === seq) clear(out).appendChild(h('p', {class: 'pm-empty', text: e.message}));
        }
      }
      q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 250); });
      d.body.append(q, out);
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Close', onclick: () => d.close()}));
      run();
      return d;
    }

    // Link existing shows: a multi-select. Ticked shows are kept while the
    // search changes (they sit as chips above the results) and are linked
    // together by ONE request ({show_ids}). Shows already linked are not
    // offered (the server skips any linked in the meantime and says so).
    const LINK_MAX = 50;
    PM.linkShow = function () {
      if (!PM.can.edit) return;
      const picked = new Map();          // show id → the search result
      const d = PM.dialog({title: 'Link shows', noDirtyGuard: true,
                           askClose: () => picked.size ? PM.confirm('Close and do not link the ' + plural(picked.size, 'show') + ' that you selected?', 'Discard')
                                                       : Promise.resolve(true)});
      const placeholder = 'Search shows by name or venue…';
      const q = h('input', {type: 'search', class: 'field-input', placeholder, 'aria-label': placeholder, maxLength: 200, autocomplete: 'off'});
      const chips = h('div', {class: 'pm-pick-chips', 'aria-label': 'Picked shows', hidden: true});
      const out = h('div', {class: 'pm-list pm-pick-list', role: 'group', 'aria-label': 'Search results'});
      const go = h('button', {type: 'button', class: 'btn btn-primary', text: 'Link shows', disabled: true});
      let seq = 0, timer = null, last = [];
      const sub = r => [r.venue, r.date ? PM.fmtDate(r.date) : 'No date'].filter(Boolean).join(' · ');
      function paint() {
        const n = picked.size;
        go.disabled = n === 0;
        go.textContent = n ? 'Link ' + plural(n, 'show') : 'Link shows';
        chips.hidden = n === 0;
        clear(chips);
        picked.forEach(r => {
          chips.appendChild(h('span', {class: 'pm-chip'}, h('span', {class: 'pm-chip-t', text: r.name}),
            h('button', {type: 'button', class: 'pm-chip-x', text: '×', title: 'Remove', 'aria-label': 'Remove ' + r.name,
                         data: {fk: 'pk' + r.id}, onclick: () => { picked.delete(r.id); paint(); drawResults(); }})));
        });
      }
      function drawResults() {
        clear(out);
        if (!last.length) { out.appendChild(h('p', {class: 'pm-empty', text: 'No shows agree with the search. The list does not include shows that are linked.'})); return; }
        last.forEach(r => {
          const cb = h('input', {type: 'checkbox', checked: picked.has(r.id)});
          cb.addEventListener('change', () => {
            if (cb.checked) {
              if (picked.size >= LINK_MAX) { cb.checked = false; PM.toast('Link a maximum of ' + LINK_MAX + ' shows at one time.', true); return; }
              picked.set(r.id, r);
            } else picked.delete(r.id);
            paint();
          });
          out.appendChild(h('label', {class: 'pm-row pm-pick-row'}, cb,
            h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: r.name}),
              h('span', {class: 'pm-row-sub', style: 'display:block', text: sub(r)})),
            r.show_mode === 'event' ? h('span', {class: 'pm-badge pm-badge-event', text: 'Event'}) : null,
            r.status !== 'active' ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Archived'}) : null,
            r.is_test ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Test'}) : null));
        });
      }
      async function run() {
        const my = ++seq;
        try {
          const j = await PM.api('POST', '/show-search', {q: q.value.trim()});
          if (my !== seq) return;
          last = j.results || [];
          drawResults();
        } catch (e) {
          if (my === seq) clear(out).appendChild(h('p', {class: 'pm-empty', text: e.message}));
        }
      }
      q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 250); });
      q.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); clearTimeout(timer); run(); } });
      go.addEventListener('click', () => {
        if (!picked.size || !PM.can.edit) return;
        busy(go, PM.api('POST', '/shows', {show_ids: Array.from(picked.keys())})).then(resp => {
          picked.clear();
          d.close();
          const n = (resp.show_ids || []).length;
          PM.toast('✓ ' + plural(n, 'show') + ' linked' + (resp.skipped ? ' (' + resp.skipped + ' already linked)' : ''));
          PM.applyWrite(resp);
          return PM.reload();
        }).catch(say);
      });
      d.body.append(h('p', {class: 'pm-note', text: 'Select each show to link. Your selections stay while you search.'}), q, chips, out);
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), go);
      paint();
      run();
    };

    /* ── Timeline markers: a dated note that is not a task ──────────────── */
    PM.newMarker = function (defaults) {
      if (!PM.can.edit) return;
      markerDialog(null, defaults || {});
    };
    PM.openMarker = function (id) {
      const m = (PM.state.markers || []).find(x => x.id === +id);
      if (!m) { PM.toast('That marker was deleted.', true); return; }
      markerDialog(m, {});
    };
    function markerWhen(m) {
      return (m.end_date && m.end_date !== m.date) ? fmtRange(m.date, m.end_date) : PM.fmtDate(m.date);
    }
    PM.markerWhen = markerWhen;
    function markerDialog(m, defaults) {
      const edit = PM.can.edit;
      const d = PM.dialog({title: m ? (edit ? 'Edit marker' : 'Marker') : 'New marker'});
      if (!edit) {
        // View only: the text, no controls.
        d.body.append(
          h('p', {class: 'pm-marker-view'}, h('span', {class: 'pm-marker-sw', 'aria-hidden': 'true',
                                                         style: isHex(m.color) ? '--mk:' + m.color : null}),
            h('strong', {text: m.label})),
          h('p', {class: 'pm-note', text: markerWhen(m)}),
          m.notes ? h('p', {class: 'pm-desc'}, PM.richText(m.notes)) : null);
        d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
        return d;
      }
      const v = m || {label: '', date: defaults.date || todayIso(), end_date: defaults.end_date || null, color: '', notes: ''};
      const label = h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off',
                                placeholder: 'For example: Labor Day, Dan out of office, Building closed for fumigation'});
      label.value = v.label;
      const start = h('input', {type: 'date', class: 'field-input', required: true});
      start.value = v.date || '';
      const end = h('input', {type: 'date', class: 'field-input'});
      end.value = v.end_date || '';
      const notes = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 10000});
      notes.value = v.notes || '';
      const sw = swatches(v.color, () => { d.overlay.dataset.dirty = '1'; });
      d.body.append(
        field('Label', label, {required: true}),
        h('div', {class: 'form-row cols-2'}, field(end.value ? 'From' : 'Date', start, {required: true}),
          field('Until (multi-day)', end, {hint: 'Optional — for example, an out-of-office or work-from-home week. On the Timeline, you can also drag across dates.'})),
        h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Color'}), sw.el),
        field('Notes', notes),
        h('p', {class: 'pm-note', text: 'A marker is a dated note on the Timeline. It is different from a task: it has no status, dependencies or reminders.'}));
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: m ? 'Save' : 'Add marker'});
      save.addEventListener('click', () => {
        if (!PM.can.edit) return;
        if (!label.value.trim()) { PM.toast('Enter a label for the marker.', true); label.focus(); return; }
        if (!start.value) { PM.toast('Select a date for the marker.', true); start.focus(); return; }
        if (end.value && end.value < start.value) { PM.toast('The end date is before the start date.', true); end.focus(); return; }
        const body = {label: label.value, date: start.value, end_date: end.value || null, color: sw.get(), notes: notes.value};
        const call = m ? PM.api('PUT', '/markers/' + m.id, body) : PM.api('POST', '/markers', body);
        busy(save, call).then(resp => {
          d.close();
          PM.applyWrite(resp);
          if (!resp.unchanged) PM.toast(m ? '✓ Marker saved' : '✓ Marker added');
        }).catch(say);
      });
      label.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save.click(); } });
      const foot = [];
      if (m) {
        foot.push(h('button', {type: 'button', class: 'btn btn-danger-ghost pm-foot-left', text: 'Delete', onclick: () => {
          if (!PM.can.edit) return;
          PM.confirm('Delete the marker “' + m.label + '”?', 'Delete').then(ok => {
            if (!ok) return;
            PM.api('DELETE', '/markers/' + m.id).then(resp => {
              d.close();
              PM.applyWrite(resp);
              PM.toast('✓ Marker deleted');
            }, say);
          });
        }}));
      }
      foot.push(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
      d.footer.append(...foot);
      return d;
    }

    /* ── Contacts ────────────────────────────────────────────────────────── */
    PM.newContact = function (defaults) {
      if (!PM.can.edit) return;
      contactDialog(null, defaults || {});
    };
    // mailto: / tel: for a contact's email / phone, with the app's ONE
    // normalisation (app.js LaborDays.mailtoHref / telHref: no header
    // injection, first dialable number). Text that makes no link stays text.
    function contactHref(v, kind) {
      const L = window.LaborDays;
      if (!v || !L) return '';
      try { return (kind === 'tel' ? L.telHref(v) : L.mailtoHref(v)) || ''; } catch (e) { return ''; }
    }
    function contactLink(v, kind) {
      if (!v) return null;
      const href = contactHref(v, kind);
      const cls = 'l' + (kind === 'tel' ? ' mono' : '');
      if (!href) return h('span', {class: cls, text: v});
      const a = h('a', {class: cls + ' no-prefetch', text: v, title: (kind === 'tel' ? 'Call ' : 'Email ') + v});
      a.setAttribute('href', href);
      return a;
    }
    function contactDialog(contact, defaults) {
      const isNew = !contact;
      const editable = PM.can.edit;
      const v0 = contact || defaults || {};
      const d = PM.dialog({title: isNew ? 'New contact' : 'Contact', wide: !isNew, noDirtyGuard: !editable});
      const mk = (k, max, type) => {
        const i = h('input', {type: type || 'text', class: 'field-input', maxLength: max, readOnly: !editable, autocomplete: 'off'});
        i.value = v0[k] || '';
        return i;
      };
      const f = {name: mk('name', 200), company: mk('company', 120), role: mk('role', 120),
                 email: mk('email', 254, 'email'), phone: mk('phone', 120, 'tel'),
                 notes: h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 10000, readOnly: !editable})};
      f.notes.value = v0.notes || '';
      if (!isNew) {
        // Call / Email straight from the contact (an editor's fields are inputs).
        const mh = contactHref(contact.email, 'mail'), th = contactHref(contact.phone, 'tel');
        if (mh || th) {
          const row = h('div', {class: 'pm-contact-acts'});
          [[th, 'Call'], [mh, 'Email']].forEach(([href, label]) => {
            if (!href) return;
            const a = h('a', {class: 'btn btn-ghost btn-sm no-prefetch', text: label});
            a.setAttribute('href', href);
            row.appendChild(a);
          });
          d.body.appendChild(row);
        }
      }
      d.body.append(field('Name', f.name, {required: true}),
        h('div', {class: 'form-row cols-2'}, field('Company', f.company), field('Role', f.role)),
        h('div', {class: 'form-row cols-2'}, field('Email', f.email), field('Phone', f.phone)),
        field('Notes', f.notes));
      if (!isNew) {
        const mine = PM.state.tasks.filter(t => t.contact_id === contact.id);
        d.body.appendChild(h('hr', {class: 'pm-hr'}));
        d.body.appendChild(h('span', {class: 'pm-section-label', text: 'Tasks for this contact'}));
        if (mine.length) {
          const list = h('div', {class: 'pm-list', style: 'margin:0 -22px'});
          mine.forEach(t => list.appendChild(h('button', {type: 'button', class: 'pm-row', onclick: () => { d.ask().then(ok => { if (ok) PM.openTask(t.id); }); }},
            statusPill(t.status), h('span', {class: 'pm-row-main pm-row-title', text: t.title}),
            t.due_date ? h('span', {class: 'pm-row-date' + (isOverdue(t) ? ' is-over' : ''), text: PM.fmtDate(t.due_date)}) : null)));
          d.body.appendChild(list);
        } else {
          d.body.appendChild(h('p', {class: 'pm-note', text: 'No tasks use this contact at this time. Select it in the Contact field of a task.'}));
        }
        if (PM.can.budget) {
          // Budget lines live with the Budget tab's API; shown when it answers.
          const slot = h('div');
          d.body.appendChild(slot);
          PM.api('GET', '/budget').then(j => {
            const lines = (j.lines || []).filter(l => l.contact_id === contact.id);
            if (!lines.length || !d.el.isConnected) return;
            const list = h('div', {class: 'pm-list', style: 'margin:0 -22px'});
            lines.forEach(l => list.appendChild(h('button', {type: 'button', class: 'pm-row', onclick: () => { d.ask().then(ok => { if (ok) PM.setTab('budget', {line: l.id}); }); }},
              h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: l.description || l.category || 'Budget line'}),
                l.category ? h('span', {class: 'pm-row-sub', style: 'display:block', text: l.category}) : null),
              h('span', {class: 'pm-row-date', text: PM.money(l.actual != null ? l.actual : (l.committed != null ? l.committed : l.estimate))}))));
            slot.append(h('span', {class: 'pm-section-label', text: 'Budget lines for this contact'}), list);
          }, () => { /* no budget API yet, or not allowed: just no list */ });
        }
      }
      const vals = () => { const o = {}; Object.keys(f).forEach(k => { o[k] = f[k].value.trim(); }); return o; };
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: isNew ? 'Add contact' : 'Save'});
      let saving = false;              // Enter twice must not add two
      const go = () => {
        if (!editable || saving) return;
        const v = vals();
        if (!v.name) { PM.toast('Enter a name for the contact.', true); f.name.focus(); return; }
        let call;
        if (isNew) {
          if (defaults && Number.isInteger(defaults.source_contact_id)) v.source_contact_id = defaults.source_contact_id;
          call = PM.api('POST', '/contacts', v);
        } else {
          const ch = {};
          Object.keys(v).forEach(k => { if (v[k] !== (contact[k] || '')) ch[k] = v[k]; });
          if (!Object.keys(ch).length) { d.close(); return; }
          call = PM.api('PUT', '/contacts/' + contact.id, ch);
        }
        saving = true;
        busy(save, call).then(resp => { d.close(); PM.applyWrite(resp); PM.toast(isNew ? '✓ Contact added' : '✓ Saved'); },
                              e => { saving = false; say(e); });
      };
      save.addEventListener('click', go);
      Object.keys(f).forEach(k => { if (k !== 'notes') f[k].addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } }); });
      if (!isNew && editable) {
        d.footer.appendChild(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Delete', onclick: e => {
          const btn = e.currentTarget;
          PM.confirm('Delete this contact? The app keeps the tasks and budget lines that use it, without the contact.', 'Delete').then(ok => {
            if (!ok) return;
            busy(btn, PM.api('DELETE', '/contacts/' + contact.id)).then(resp => {
              d.close();
              PM.state.contacts = PM.state.contacts.filter(c => c.id !== contact.id);
              PM.applyWrite(resp);
              PM.toast('✓ Contact deleted');
            }, say);
          });
        }})));
      }
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-ghost', text: editable ? 'Cancel' : 'Close', onclick: () => d.ask()}));
      if (editable) d.footer.appendChild(save);
    }
    function pickAppContact() {
      if (!PM.can.edit) return;
      pickDialog('Add from the app’s contacts', 'Search the contact list…', '/contact-search',
        r => [h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: r.name}),
                h('span', {class: 'pm-row-sub', style: 'display:block', text: [r.title, r.department, r.email, r.phone].filter(Boolean).join(' · ')}))],
        (r, d) => {
          d.close();
          // A COPY: later edits here never touch the app's contact list.
          contactDialog(null, {name: r.name, role: r.title, company: r.department, email: r.email, phone: r.phone,
                               source_contact_id: r.id});
        },
        'No contacts agree with the search.');
    }

    /* ═══ Tab: Overview ════════════════════════════════════════════════════ */
    let activityStale = false, activityTimer = null;
    PM.registerTab('overview', (function () {
      let pane = null, c = null;       // c = the card bodies that get redrawn
      let showsAll = false;            // the Linked shows card lists every show (else the first 12)
      const notes = {};                // summary_text / risks_text → {ta, base, dirty, saving, conflict, …}

      function card(titleText, bodyEl, actions) {
        return h('div', {class: 'form-section'},
          h('div', {class: 'form-section-header'}, h('span', {text: titleText}), actions || null), bodyEl);
      }
      function taskRows(list, max, emptyText) {
        const box = h('div', {class: 'pm-list'});
        if (!list.length) { box.appendChild(h('p', {class: 'pm-empty', text: emptyText})); return box; }
        list.slice(0, max).forEach(t => {
          const date = t.due_date || t.start_date;
          box.appendChild(h('button', {type: 'button', class: 'pm-row', data: {fk: 'ov' + t.id}, onclick: () => PM.openTask(t.id)},
            t.is_milestone ? glyph('◆', 'Milestone', 'pm-glyph-ms') : null,
            h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: t.title}),
              PM.assignees(t).length ? h('span', {class: 'pm-row-sub', style: 'display:block', text: PM.assigneeText(t)}) : null),
            t.conflict ? glyph('⚠', 'Starts before a task that it depends on is complete', 'pm-glyph-warn') : null,
            date ? h('span', {class: 'pm-row-date' + (isOverdue(t) ? ' is-over' : ''), text: PM.fmtDate(date)}) : null));
        });
        if (list.length > max) {
          box.appendChild(h('button', {type: 'button', class: 'pm-row', data: {fk: 'ovmore'}, onclick: () => PM.setTab('tasks')},
            h('span', {class: 'pm-row-main pm-note', text: 'and ' + (list.length - max) + ' more — open Tasks'})));
        }
        return box;
      }

      // Summary / Risks: autosaved text. The <textarea> is created once and
      // NEVER rebuilt. Each box keeps a BASELINE (n.base) = the last text the
      // server is known to hold:
      //   · nothing unsaved here → a newer server text is shown at once,
      //     focused or not (a parked old text would be saved over a
      //     colleague's by the next keystroke);
      //   · unsaved text here AND the server text moved away from the
      //     baseline → nothing is autosaved over it; the person chooses
      //     (Load theirs / Keep mine).
      function noteBox(key, label, hint) {
        const n = notes[key] = {base: '', dirty: false, saving: false, conflict: false, timer: null, ta: null, view: null,
                                status: h('span', {class: 'pm-autosave', role: 'status'}),
                                notice: h('div', {class: 'pm-banner pm-note-conflict', role: 'status', hidden: true})};
        n.ta = h('textarea', {class: 'field-input field-textarea', rows: 5, maxLength: 10000, placeholder: hint, 'aria-label': label});
        n.view = h('p', {class: 'pm-desc'});
        const later = ms => { clearTimeout(n.timer); n.timer = setTimeout(save, ms); };
        function save() {
          clearTimeout(n.timer);
          if (!n.dirty || n.saving || n.conflict || gone || !PM.can.edit) return;
          const sent = n.ta.value;
          n.saving = true;
          n.status.textContent = 'Saving…';
          const body = {base: {}};
          body[key] = sent;
          body.base[key] = n.base;                  // the server refuses (409) if someone saved since
          PM.api('PUT', '', body).then(resp => {
            n.saving = false;
            // What the server now holds (it trims the text) is the baseline.
            n.base = (resp.project && typeof resp.project[key] === 'string') ? resp.project[key] : sent;
            n.dirty = n.ta.value !== sent;          // typed more while it was saving
            n.status.textContent = n.dirty ? 'Unsaved changes' : 'Saved';
            PM.applyWrite(resp);
            if (n.dirty && !n.conflict) later(1500);
          }, e => {
            n.saving = false;
            if (e.status === 409 && e.data && e.data.current && typeof e.data.current[key] === 'string') {
              // Someone saved this box after the text I started from: ask.
              PM.state.project[key] = e.data.current[key];
              n.ask();
              return;
            }
            n.status.textContent = 'Not saved — ' + e.message;
            syncNotes();                            // a server text that arrived while this was in flight
            // Try again by itself while the text is still unsaved. A refusal
            // (view only, removed, bad text) would only be refused again.
            if (n.dirty && !n.conflict && [400, 403, 404, 413].indexOf(e.status) < 0) later(5000);
          });
        }
        // Show the server's text (the caret stays where it was) and make it the baseline.
        n.adopt = val => {
          if (n.ta.value !== val) {
            const a = n.ta.selectionStart, b = n.ta.selectionEnd, focused = document.activeElement === n.ta;
            n.ta.value = val;
            if (focused) { try { n.ta.setSelectionRange(Math.min(a, val.length), Math.min(b, val.length)); } catch (e) { /* no caret to keep */ } }
          }
          clearTimeout(n.timer);
          if (n.dirty || n.conflict) n.status.textContent = '';
          n.base = val; n.dirty = false; n.conflict = false; n.notice.hidden = true;
        };
        n.ask = () => {
          if (n.conflict) return;                   // already asking: the buttons read the newest text when pressed
          n.conflict = true;
          clearTimeout(n.timer);
          n.status.textContent = 'Not saved';
          const who = summaryEditor();
          clear(n.notice).append(
            h('span', null, h('strong', {text: (who || 'A different person') + ' changed this while you typed'}),
              h('span', {class: 'pm-note', style: 'display:block', text: 'Your text is not saved. Load theirs replaces your text with the saved text. Keep mine saves your text over the saved text.'})),
            h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Load theirs', onclick: () => {
              n.adopt(PM.state.project[key] || '');
              n.ta.focus();
            }}),
            h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Keep mine', onclick: () => {
              n.base = PM.state.project[key] || '';   // seen and chosen against: the new baseline
              n.conflict = false; n.notice.hidden = true; n.dirty = true;
              n.ta.focus();
              save();
            }}));
          n.notice.hidden = false;
        };
        n.ta.addEventListener('input', () => {
          n.dirty = true;
          if (n.conflict) return;                   // nothing saves until the person has chosen
          n.status.textContent = 'Unsaved changes';
          later(1500);
        });
        n.ta.addEventListener('blur', () => {
          if (n.dirty) save();
          else if (!n.conflict && n.ta.value !== n.base) n.ta.value = n.base;     // the trimmed text the server kept
        });
        n.save = save;
        return card(label, h('div', {class: 'form-section-body'}, n.ta, n.notice, n.view), n.status);
      }
      // Who edited the summary / risks just now, when the history can say:
      // it holds one line per person per 10 minutes. Two candidates → nobody.
      function summaryEditor() {
        const names = [];
        (PM.state.activity || []).forEach(a => {
          if (a.verb !== 'summary' || a.actor === PM.me.name || names.indexOf(a.actor) >= 0) return;
          const at = typeof parseServerTime === 'function' ? parseServerTime(a.at) : null;
          if (at && Date.now() - at.getTime() < 11 * 60000) names.push(a.actor);
        });
        return names.length === 1 ? names[0] : '';
      }
      function syncNotes() {
        Object.keys(notes).forEach(key => {
          const n = notes[key], val = PM.state.project[key] || '';
          n.ta.hidden = !PM.can.edit;
          n.view.hidden = PM.can.edit;
          if (!PM.can.edit) {
            n.notice.hidden = true;
            clear(n.view);
            if (val) n.view.appendChild(PM.richText(val));
            else n.view.appendChild(h('span', {class: 'pm-note', text: 'No text at this time.'}));
            return;
          }
          if (n.saving) return;                     // my own answer sets the baseline
          if (val === n.base) {
            // The server is (back) at the text I started from: mine can be saved as usual.
            if (n.conflict) { n.conflict = false; n.notice.hidden = true; if (n.dirty) n.save(); }
            return;
          }
          if (!n.dirty || n.ta.value === val) n.adopt(val);
          else n.ask();
        });
      }
      // Leaving the page with text the debounce has not sent yet: one last
      // request that survives the unload (only the integer id is in the URL).
      // A box waiting for "Load theirs / Keep mine" is never sent.
      window.addEventListener('pagehide', () => {
        if (gone || !PM.state || !PM.can.edit) return;
        const body = {};
        Object.keys(notes).forEach(key => {
          const n = notes[key];
          if (n.dirty && !n.conflict) {
            clearTimeout(n.timer);
            body[key] = n.ta.value;
            (body.base = body.base || {})[key] = n.base;     // never over a newer text
          }
        });
        if (!body.base) return;
        try {
          fetch('/api/projects/' + PM.pid, {method: 'PUT', keepalive: true, credentials: 'same-origin',
            headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
            body: JSON.stringify(body)}).catch(() => {});
        } catch (e) { /* refused by the browser: nothing more can be done here */ }
      });
      unsaved.push(() => !gone && PM.can.edit && Object.keys(notes).some(key => notes[key].dirty));

      function mount(el) {
        pane = el;
        c = {desc: h('div', {class: 'form-section-body'}), progress: h('div', {class: 'form-section-body'}),
             overdue: h('div'), week: h('div'), miles: h('div'), shows: h('div'), showActs: h('span', {class: 'pm-h-actions'}),
             markers: h('div'), markerActs: h('span', {class: 'pm-h-actions'}),
             meetings: h('div'), meetingActs: h('span', {class: 'pm-h-actions'}),
             activity: h('div'), overdueN: h('span'), descCard: null};
        c.descCard = card('About', c.desc);
        pane.append(c.descCard, h('div', {class: 'pm-cols'},
          h('div', null,
            card('Progress', c.progress),
            card('Overdue', c.overdue),
            card('Due in the next 7 days', c.week),
            card('Upcoming milestones', c.miles)),
          h('div', null,
            card('Linked shows', c.shows, c.showActs),
            card('Next meetings', c.meetings, c.meetingActs),
            card('Timeline markers', c.markers, c.markerActs),
            noteBox('summary_text', 'Summary', 'Where the project stands — this text opens the Summary PDF.'),
            noteBox('risks_text', 'Risks / issues', 'Possible problems, blocked items, and items that must have a decision.'),
            card('Recent activity', c.activity))));
      }

      function drawActivity() {
        const items = PM.state.activity || [];
        clear(c.activity).appendChild(items.length ? activityList(items.slice(0, 12))
          : h('p', {class: 'pm-empty', text: 'No activity at this time.'}));
      }
      function refreshActivity() {
        activityStale = false;
        PM.api('GET', '/activity').then(j => {
          PM.state.activity = (j.items || []).slice(0, 30);
          if (PM.activeTab === 'overview') drawActivity();
        }, () => { activityStale = true; });
      }

      function sync() {
        if (!pane || PM.activeTab !== 'overview') return;
        const s = PM.state, tasks = s.tasks, today = todayIso();
        c.descCard.hidden = !s.project.description;
        clear(c.desc).appendChild(h('p', {class: 'pm-desc'}, PM.richText(s.project.description)));

        // Progress: numbers AND words (never colour alone)
        const n = {todo: 0, doing: 0, blocked: 0, done: 0};
        tasks.forEach(t => { n[t.status] = (n[t.status] || 0) + 1; });
        const total = tasks.length;
        const over = tasks.filter(isOverdue), conf = tasks.filter(t => t.conflict);
        clear(c.progress);
        if (!total) {
          c.progress.appendChild(h('p', {class: 'pm-empty', style: 'padding:8px 0'}, 'No tasks at this time.',
            PM.can.edit ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Add the first task', data: {fk: 'first'},
                                                       onclick: () => PM.newTask()})) : null));
        } else {
          const bar = h('div', {class: 'pm-bar', role: 'img',
                                'aria-label': n.done + ' of ' + total + ' tasks done'});
          ['done', 'doing', 'blocked', 'todo'].forEach(k => {
            if (!n[k]) return;
            const seg = h('span', {class: PM.STATUS[k].cls, title: PM.STATUS[k].label + ': ' + n[k]});
            seg.style.width = (100 * n[k] / total) + '%';
            bar.appendChild(seg);
          });
          c.progress.append(
            h('div', {class: 'pm-progress-top'}, h('span', {class: 'big', text: n.done + '/' + total}),
              h('span', {class: 'of', text: 'tasks done · ' + Math.round(100 * n.done / total) + '%'})),
            bar,
            h('div', {class: 'pm-stats'}, STATUS_KEYS.map(k => h('span', null, h('strong', {text: String(n[k])}), PM.STATUS[k].label)),
              over.length ? h('span', {class: 'pm-glyph-warn'}, h('strong', {text: String(over.length)}), 'overdue') : null,
              conf.length ? h('span', {class: 'pm-glyph-warn'}, h('strong', {text: String(conf.length)}), conf.length === 1 ? 'schedule conflict' : 'schedule conflicts') : null));
        }
        const byDue = (a, b) => (a.due_date || a.start_date || '').localeCompare(b.due_date || b.start_date || '') || bySort(a, b);
        keepFocus(pane, () => {
          clear(c.overdue).appendChild(taskRows(over.slice().sort(byDue), 8, 'Nothing is overdue.'));
          const end = PM.addDays(today, 7);
          clear(c.week).appendChild(taskRows(tasks.filter(t => t.status !== 'done' && t.due_date && t.due_date >= today && t.due_date <= end)
            .sort(byDue), 8, 'No items are due in the next 7 days.'));
          clear(c.miles).appendChild(taskRows(tasks.filter(t => t.is_milestone && t.status !== 'done' && (t.due_date || t.start_date || '') >= today)
            .sort(byDue), 6, 'No milestones in the future. To mark a key date, select “Milestone” on a task.'));

          // Linked shows
          clear(c.showActs);
          if (PM.can.edit) {
            c.showActs.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Link shows', data: {fk: 'link'}, onclick: () => PM.linkShow()}));
            if (PM.can.createShow) c.showActs.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'New show', data: {fk: 'newshow'}, onclick: () => PM.newShow()}));
          }
          const sl = h('div', {class: 'pm-list'});
          const allShows = s.shows || [], SHOW_CAP = 12;
          (showsAll ? allShows : allShows.slice(0, SHOW_CAP)).forEach(sh => {
            sl.appendChild(h('div', {class: 'pm-row'},
              h('span', {class: 'pm-row-main'},
                h('a', {class: 'pm-row-title', href: '/shows/' + sh.id, target: '_blank', rel: 'noopener', text: sh.name, data: {fk: 'sh' + sh.id}}),
                h('span', {class: 'pm-row-sub', style: 'display:block',
                           text: [sh.venue, fmtRange(sh.start, sh.end) || 'No date at this time'].filter(Boolean).join(' · ')})),
              sh.show_mode === 'event' ? h('span', {class: 'pm-badge pm-badge-event', text: 'Event'}) : null,
              sh.is_past ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Past'}) : null,
              sh.status !== 'active' ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Archived'}) : null,
              sh.is_test ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Test'}) : null,
              sh.is_tentative ? h('span', {class: 'pm-badge pm-badge-tentative', title: 'A private draft. Only the members of this project and admins see it', text: 'Tentative'}) : null,
              sh.is_tentative && PM.can.edit && PM.can.confirmShow
                ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Confirm…', data: {fk: 'cf' + sh.id},
                               title: 'Make it a usual show', onclick: e => PM.confirmShow(sh, e.currentTarget)}) : null,
              PM.can.edit ? h('button', {type: 'button', class: 'pm-chip-x', title: 'Unlink this show', 'aria-label': 'Unlink ' + sh.name,
                                         text: '×', data: {fk: 'un' + sh.id}, onclick: () => unlink(sh)}) : null));
          });
          if (allShows.length > SHOW_CAP) {
            sl.appendChild(h('button', {type: 'button', class: 'pm-row', data: {fk: 'shmore'},
                                        onclick: () => { showsAll = !showsAll; sync(); }},
              h('span', {class: 'pm-row-main pm-note', text: showsAll ? 'Show fewer' : 'Show all ' + allShows.length + ' shows'})));
          }
          if (!(s.shows || []).length) {
            sl.appendChild(h('p', {class: 'pm-empty', text: 'No shows linked.' + (PM.can.edit ? ' Link a show that exists, or make a new show.' : '')}));
          }
          clear(c.shows).appendChild(sl);

          // Next meetings: the next 3 scheduled from today (bundle
          // `meetings` is ordered by date, start time). A click opens it on
          // the Meetings tab — when that file is deployed.
          clear(c.meetingActs);
          const hasMtg = typeof PM.openMeeting === 'function';
          if (hasMtg) {
            c.meetingActs.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'All meetings', data: {fk: 'allmtg'},
                                                   onclick: () => PM.setTab('meetings')}));
          }
          const next = (s.meetings || []).filter(m => m.status === 'scheduled' && m.meeting_date >= today).slice(0, 3);
          const mtl = h('div', {class: 'pm-list'});
          next.forEach(m => {
            const sub = [meetingTime(m), m.location].filter(Boolean).join(' · ');
            const main = h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: m.title}),
              sub ? h('span', {class: 'pm-row-sub', style: 'display:block', text: sub}) : null);
            const date = h('span', {class: 'pm-row-date', text: m.meeting_date === today ? 'Today' : PM.fmtDate(m.meeting_date)});
            const rowEl = hasMtg
              ? h('button', {type: 'button', class: 'pm-row', data: {fk: 'mtg' + m.id}, onclick: () => PM.openMeeting(m.id)},
                  main, m.series_id ? glyph('↻', 'Part of a series') : null, date)
              : h('div', {class: 'pm-row'}, main, m.series_id ? glyph('↻', 'Part of a series') : null, date);
            // 3.76.0: a Teams "Join" link (built by projects_meetings.js from
            // the server-validated join_url) sits BESIDE the row button — a
            // link can't live inside a button.
            const join = m.join_url && typeof PM.meetingJoinLink === 'function' ? PM.meetingJoinLink(m.join_url) : null;
            if (join) {
              join.dataset.fk = 'mtgjoin' + m.id;
              mtl.appendChild(h('div', {class: 'pm-mt-rowwrap'}, rowEl, join));
            } else mtl.appendChild(rowEl);
          });
          if (!next.length) mtl.appendChild(h('p', {class: 'pm-empty', text: 'No upcoming meetings.'}));
          clear(c.meetings).appendChild(mtl);

          // Timeline markers (dated notes, not tasks): upcoming first, then
          // the most recent past ones.
          clear(c.markerActs);
          if (PM.can.edit) {
            c.markerActs.appendChild(h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Add marker', data: {fk: 'newmk'},
                                                  onclick: () => PM.newMarker()}));
          }
          const mks = s.markers || [];
          const ahead = mks.filter(m => (m.end_date || m.date) >= today);
          const past = mks.filter(m => (m.end_date || m.date) < today).reverse();
          const ml = h('div', {class: 'pm-list'});
          ahead.concat(past).slice(0, 12).forEach(m => {
            const isPast = (m.end_date || m.date) < today;
            const sw = h('span', {class: 'pm-marker-sw', 'aria-hidden': 'true'});
            if (isHex(m.color)) sw.style.setProperty('--mk', m.color);
            ml.appendChild(h('button', {type: 'button', class: 'pm-row', data: {fk: 'mk' + m.id}, onclick: () => PM.openMarker(m.id)},
              sw,
              h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: m.label}),
                m.notes ? h('span', {class: 'pm-row-sub', style: 'display:block', text: m.notes.split('\n')[0].slice(0, 120)}) : null),
              isPast ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Past'}) : null,
              h('span', {class: 'pm-row-date', text: PM.markerWhen(m)})));
          });
          if (mks.length > 12) {
            ml.appendChild(h('button', {type: 'button', class: 'pm-row', data: {fk: 'mkmore'}, onclick: () => PM.setTab('timeline')},
              h('span', {class: 'pm-row-main pm-note', text: 'and ' + (mks.length - 12) + ' more — open Timeline'})));
          }
          if (!mks.length) {
            ml.appendChild(h('p', {class: 'pm-empty', text: 'No markers.' + (PM.can.edit ? ' Add holidays, closures and other key dates to the Timeline.' : '')}));
          }
          clear(c.markers).appendChild(ml);
        });
        syncNotes();
        drawActivity();
        if (activityStale) refreshActivity();
      }
      function unlink(sh) {
        if (!PM.can.edit) return;
        PM.confirm('Unlink “' + sh.name + '” from this project? The app does not change the show.', 'Unlink').then(ok => {
          if (!ok) return;
          PM.api('DELETE', '/shows/' + sh.id).then(resp => {
            PM.state.shows = PM.state.shows.filter(x => x.id !== sh.id);
            PM.applyWrite(resp);
            PM.toast('✓ Show unlinked');
          }, say);
        });
      }
      PM.on('state', sync);
      return {mount, show: sync, hide() { Object.keys(notes).forEach(k => { if (notes[k].dirty) notes[k].save(); }); }};
    })());

    /* ═══ Tab: Tasks (list + board) ════════════════════════════════════════ */
    PM.registerTab('tasks', (function () {
      let pane = null, body = null, quick = null, bar = null;
      let view = 'list', sort = 'manual', pending = false, drag = null, noClickUntil = 0;
      const f = {mine: false, overdue: false, conflicts: false, status: '', assignee: ''};
      try { if (window.localStorage.getItem('pm.tasks.view') === 'board') view = 'board'; } catch (e) { /* private mode */ }

      const filtered = () => !!(f.mine || f.overdue || f.conflicts || f.status || f.assignee);
      function matches(t) {
        if (f.mine && !isMine(t)) return false;
        if (f.overdue && !isOverdue(t)) return false;
        if (f.conflicts && !t.conflict) return false;
        if (f.status && t.status !== f.status) return false;
        if (f.assignee === 'none' ? PM.assignees(t).length > 0
            : (f.assignee && PM.assignees(t).map(String).indexOf(f.assignee) < 0)) return false;
        return true;
      }

      /* toolbar (built once; only its counts and option lists are refreshed) */
      let tg = {}, selStatus, selWho, selSort, segList, segBoard, newBtn, toolsWrap, filtersBtn = null;
      const phone = document.documentElement.classList.contains('mobile-view');
      function toggle(key, label) {
        const b = h('button', {type: 'button', class: 'pm-toggle', 'aria-pressed': 'false'}, label, ' ', h('span', {class: 'pm-count'}));
        b.addEventListener('click', () => { f[key] = !f[key]; b.setAttribute('aria-pressed', f[key] ? 'true' : 'false'); draw(); });
        tg[key] = b;
        return b;
      }
      function setView(v) {
        view = v;
        try { window.localStorage.setItem('pm.tasks.view', v); } catch (e) { /* private mode */ }
        draw();
      }
      function mount(el) {
        pane = el;
        segList = h('button', {type: 'button', class: 'pm-seg-btn', text: 'List', onclick: () => setView('list')});
        segBoard = h('button', {type: 'button', class: 'pm-seg-btn', text: 'Board', onclick: () => setView('board')});
        selStatus = select([{value: '', label: 'Any status'}].concat(STATUS_KEYS.map(k => ({value: k, label: PM.STATUS[k].label}))), '',
                           {'aria-label': 'Filter by status'});
        selStatus.addEventListener('change', () => { f.status = selStatus.value; draw(); });
        selWho = select([], '', {'aria-label': 'Filter by assignee'});
        selWho.addEventListener('change', () => { f.assignee = selWho.value; draw(); });
        selSort = select([{value: 'manual', label: 'Sort: my order'}, {value: 'due', label: 'Sort: due date'},
                          {value: 'start', label: 'Sort: start date'}, {value: 'priority', label: 'Sort: priority'},
                          {value: 'status', label: 'Sort: status'}, {value: 'assignee', label: 'Sort: assignee'},
                          {value: 'title', label: 'Sort: title'}], 'manual', {'aria-label': 'Sort the list'});
        selSort.addEventListener('change', () => { sort = selSort.value; draw(); });
        newBtn = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: '+ New task', onclick: () => PM.newTask()});
        toolsWrap = menu('pm-tasks', {label: 'Tools', title: 'Task tools'});
        if (phone) {
          // Phones: two short rows — the view + New task, then the quick
          // filters and ONE Filters button for status / assignee / sort /
          // tools — so the first task is not two-thirds down the screen.
          filtersBtn = h('button', {type: 'button', class: 'pm-toggle pm-filters-btn', 'aria-haspopup': 'dialog', 'aria-pressed': 'false',
                                    data: {fk: 'filters'}, onclick: filtersSheet},
                         'Filters', ' ', h('span', {class: 'pm-count', hidden: true}));
          bar = h('div', {class: 'pm-toolbar pm-toolbar-phone'},
            h('div', {class: 'pm-toolbar-row'},
              h('div', {class: 'pm-seg', role: 'group', 'aria-label': 'View'}, segList, segBoard),
              h('span', {class: 'pm-toolbar-end'}, newBtn)),
            h('div', {class: 'pm-toolbar-row'},
              toggle('mine', 'Mine'), toggle('overdue', 'Overdue'), toggle('conflicts', 'Conflicts'), filtersBtn));
        } else {
          bar = h('div', {class: 'pm-toolbar'},
            h('div', {class: 'pm-seg', role: 'group', 'aria-label': 'View'}, segList, segBoard),
            toggle('mine', 'Mine'), toggle('overdue', 'Overdue'), toggle('conflicts', 'Conflicts'),
            selStatus, selWho, selSort,
            h('div', {class: 'pm-toolbar-right'}, toolsWrap, newBtn));
        }
        body = h('div');
        // Quick add: its own node, never rebuilt, so it keeps focus and text
        // through every redraw.
        const qi = h('input', {type: 'text', class: 'field-input', maxLength: 200, placeholder: 'Add a task and press Enter…',
                               'aria-label': 'Add a task', autocomplete: 'off', enterkeyhint: 'done'});
        const qb = h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Add'});
        const addQuick = () => {
          const t = qi.value.trim();
          if (!t || !PM.can.edit || qb.disabled) return;
          const bodyJson = {title: t};
          if (f.status) bodyJson.status = f.status;
          busy(qb, PM.api('POST', '/tasks', bodyJson)).then(resp => {
            qi.value = '';
            PM.applyWrite(resp);
            qi.focus();
            const made = PM.taskById(resp.id);
            if (made && !matches(made)) PM.toast('Task added. The filter hides it at this time');
          }, say);
        };
        qi.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addQuick(); } });
        qb.addEventListener('click', addQuick);
        quick = h('div', {class: 'form-section'}, h('div', {class: 'pm-quick', style: 'border-top:0'}, qi, qb));
        pane.append(bar, body, quick);
        // A redraw that waited for the status menu to close (rule (a)).
        body.addEventListener('focusout', () => { if (pending) setTimeout(() => { if (pending) draw(); }, 0); });
        body.addEventListener('click', onClick);
        body.addEventListener('change', onChange);
        body.addEventListener('pointerdown', onDown);
      }

      function onClick(e) {
        if (performance.now() < noClickUntil) { e.preventDefault(); return; }   // the click that ends a drag
        if (e.target.closest('.tools-menu, a, select')) return;
        const warn = e.target.closest('[data-shift]');
        if (warn) { PM.reviewShift(+warn.dataset.shift); return; }
        const row = e.target.closest('[data-open]');
        if (row) PM.openTask(+row.dataset.open);
      }
      function onChange(e) {
        const s = e.target.closest('select.pm-status');
        if (!s) return;
        const id = +s.dataset.id, t = PM.taskById(id);
        s.dataset.sent = '1';           // chosen: the redraw that follows may go ahead (focus moves to its twin)
        if (!t || !canSetStatus(t)) { draw(); return; }
        PM.saveTask(id, {status: s.value}).catch(() => {});
      }

      function statusSelect(t) {
        const s = h('select', {class: 'pm-status ' + (PM.STATUS[t.status] || PM.STATUS.todo).cls, 'aria-label': 'Status of ' + t.title,
                               disabled: !canSetStatus(t), data: {id: t.id, fk: 'st' + t.id}},
                    STATUS_KEYS.map(k => h('option', {value: k, text: PM.STATUS[k].label})));
        s.value = t.status;
        return s;
      }
      function marks(t) {
        const out = [];
        if (t.is_milestone) out.push(glyph('◆', 'Milestone', 'pm-glyph-ms'));
        else if (t.milestone_date) out.push(glyph('◆ ' + PM.fmtDate(t.milestone_date), 'Key date ' + PM.fmtDate(t.milestone_date), 'pm-glyph-ms'));
        if (isOverdue(t)) out.push(h('span', {class: 'pm-badge pm-badge-late', text: 'Overdue'}));
        if (t.conflict) {
          const label = 'Schedule conflict: starts before a task that it depends on is complete';
          out.push(PM.can.edit
            ? h('button', {type: 'button', class: 'pm-link-btn pm-glyph pm-glyph-warn', title: label + ' — examine the shift', 'aria-label': label + ' — examine the shift',
                           data: {shift: t.id, fk: 'w' + t.id}, text: '⚠ conflict'})
            : h('span', {class: 'pm-glyph pm-glyph-warn', title: label, text: '⚠ conflict'}));
        }
        if (t.comment_count) out.push(glyph('💬 ' + t.comment_count, plural(t.comment_count, 'comment')));
        if (t.requires_file || t.file_count) {
          out.push(glyph('📎 ' + (t.file_count || 0), t.file_count ? plural(t.file_count, 'file') + ' on this task'
                                                                   : 'Needs a file before you can set it to Done',
                         t.requires_file && !t.file_count && t.status !== 'done' ? 'pm-glyph-warn' : undefined));
        }
        if (t.show_id) {
          const s = PM.state.shows.find(x => x.id === t.show_id);
          out.push(s ? h('a', {class: 'pm-chip', href: '/shows/' + s.id, target: '_blank', rel: 'noopener', title: 'Open show (new tab)', data: {fk: 'sc' + t.id}},
                        h('span', {text: s.name}), h('span', {'aria-hidden': 'true', text: '↗'}))
                     : h('span', {class: 'pm-chip'}, h('span', {text: 'Show'})));
          if (s && s.is_tentative) out.push(h('span', {class: 'pm-badge pm-badge-tentative', title: 'A private draft show', text: 'TENTATIVE'}));
          // A show task's progress line (3.79.0): counts from the show itself.
          if (s && (t.kind === 'schedule' || t.kind === 'advance') && typeof PM.showProgressText === 'function') {
            const txt = PM.showProgressText(s, t.kind);
            if (txt) out.push(h('span', {class: 'pm-note pm-show-progress', text: txt}));
          }
        } else if (t.kind === 'schedule' || t.kind === 'advance') {
          out.push(h('span', {class: 'pm-note', text: (t.kind === 'schedule' ? 'Schedule' : 'Advance') + ': no show at this time'}));
        }
        return out;
      }
      const datesOf = t => (t.start_date || t.due_date) ? fmtRange(t.start_date, t.due_date) : '';

      function drawList() {
        const all = PM.state.tasks;
        clear(body);
        if (!all.length) {
          body.appendChild(h('div', {class: 'form-section'}, h('p', {class: 'pm-empty'}, 'No tasks at this time.',
            h('span', {class: 'pm-empty-sub', text: PM.can.edit ? 'Type a title below and press Enter. For dates and persons, use New task.'
                                                                 : 'Tasks that the editors of the project add show here.'}))));
          return;
        }
        const cmp = SORTS[sort];
        const groups = PM.taskGroups().map(g => ({name: g.name, tasks: g.tasks.filter(matches)})).filter(g => g.tasks.length);
        if (!groups.length) {
          body.appendChild(h('div', {class: 'form-section'}, h('p', {class: 'pm-empty'}, 'No tasks agree with these filters.',
            h('div', null, h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Clear filters', onclick: clearFilters, data: {fk: 'clear'}})))));
          return;
        }
        const cardEl = h('div', {class: 'form-section'});
        const multi = groups.length > 1 || groups[0].name;
        groups.forEach(g => {
          const sec = h('div', {class: 'pm-tgroup', role: 'group', 'aria-label': g.name || 'No group'});
          if (multi) {
            const gc = PM.groupColor(g.name);
            const dot = !gc ? null : PM.can.edit
              ? h('button', {type: 'button', class: 'pm-gc-dot', title: 'Group color', 'aria-label': 'Color of the group ' + g.name,
                             data: {fk: 'gc:' + g.name.length + ':' + g.tasks[0].id}, onclick: () => PM.editGroupColor(g.name)})
              : h('span', {class: 'pm-gc-dot', 'aria-hidden': 'true'});
            if (dot) dot.style.setProperty('--gc', gc);
            // "Call a meeting…" about this group (the Meetings file provides
            // PM.callMeeting; without it — or for "No group" — nothing shows).
            const call = g.name && canCallMeeting()
              ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost pm-tgroup-call', text: 'Call a meeting…',
                             title: 'Call a meeting about the tasks of this group', 'aria-label': 'Call a meeting about the group ' + g.name,
                             data: {fk: 'gm:' + g.name.length + ':' + g.tasks[0].id}, onclick: () => callMeeting([g.name])})
              : null;
            sec.appendChild(h('div', {class: 'pm-tgroup-head'}, dot, h('span', {text: g.name || 'No group'}), h('span', {class: 'pm-count', text: String(g.tasks.length)}), call));
          }
          (cmp ? g.tasks.slice().sort(cmp) : g.tasks).forEach(t => {
            const who = PM.assigneeText(t);
            const whoAll = PM.assignees(t).map(PM.userName).join(', ');
            const pr = PM.PRIORITY[t.priority] || PM.PRIORITY[1];
            sec.appendChild(h('div', {class: 'pm-trow' + (t.status === 'done' ? ' is-done' : ''), data: {id: t.id}},
              h('div', {class: 'pm-t-status'}, statusSelect(t)),
              h('div', {class: 'pm-t-main'}, h('button', {type: 'button', class: 'pm-t-title', data: {open: t.id, fk: 'tt' + t.id}, text: t.title}), marks(t)),
              h('div', {class: 'pm-t-who', title: whoAll, text: who}),
              h('div', {class: 'pm-t-dates' + (isOverdue(t) ? ' is-over' : ''), title: datesOf(t), text: datesOf(t)}),
              h('div', {class: 'pm-pri ' + pr.cls, text: t.priority === 1 ? '' : pr.label}),
              h('div', {class: 'pm-t-menu'}, PM.can.edit ? menu('pm-task-row', {label: '⋯', title: 'Task actions', caret: false, data: {id: t.id, group: g.name}}) : null)));
          });
          cardEl.appendChild(sec);
        });
        body.appendChild(cardEl);
      }

      function drawBoard() {
        clear(body);
        const board = h('div', {class: 'pm-board'});
        const shown = PM.state.tasks.filter(matches);
        STATUS_KEYS.forEach(k => {
          const mine = shown.filter(t => t.status === k);
          const colBody = h('div', {class: 'pm-col-body'});
          mine.forEach(t => {
            const pr = PM.PRIORITY[t.priority] || PM.PRIORITY[1];
            const whoIds = PM.assignees(t);
            const movable = canSetStatus(t);
            colBody.appendChild(h('div', {class: 'pm-tcard', data: {id: t.id, open: t.id}},
              h('div', {class: 'pm-tcard-top'},
                movable ? h('span', {class: 'pm-grip', title: 'Drag to move (or use the ⋯ menu)', 'aria-hidden': 'true', text: '⠿'}) : null,
                h('button', {type: 'button', class: 'pm-t-title pm-tcard-title', data: {open: t.id, fk: 'bt' + t.id}, text: t.title}),
                movable ? menu('pm-card', {label: '⋯', title: 'Move or open this task', caret: false, data: {id: t.id}}) : null),
              h('div', {class: 'pm-tcard-foot'},
                t.priority !== 1 ? h('span', {class: 'pm-pri ' + pr.cls, text: pr.label}) : null,
                datesOf(t) ? h('span', {class: 'mono', title: datesOf(t), text: PM.fmtDate(t.due_date || t.start_date)}) : null,
                marks(t), whoIds.length ? avatarStack(whoIds) : null)));
          });
          if (!mine.length) colBody.appendChild(h('p', {class: 'pm-col-empty', text: filtered() ? 'Nothing matches' : 'Nothing here'}));
          const col = h('section', {class: 'pm-col ' + PM.STATUS[k].cls, 'aria-label': PM.STATUS[k].label, data: {status: k}},
            h('div', {class: 'pm-col-head'}, h('span', {class: 'pm-pill ' + PM.STATUS[k].cls, text: PM.STATUS[k].label}),
              h('span', {class: 'pm-count', text: String(mine.length)})), colBody);
          board.appendChild(col);
        });
        body.appendChild(board);
      }

      // Phones: the status / assignee / sort selects live in this sheet (the
      // same nodes — their change handlers filter the list live behind it).
      function filtersSheet() {
        const d = PM.dialog({title: 'Filters', noDirtyGuard: true, onClose: () => {
          [selStatus, selWho, selSort].forEach(n => n.remove());
          drawFiltersBtn();
        }});
        d.body.append(field('Status', selStatus), field('Assigned to', selWho));
        if (view === 'list') { selSort.hidden = false; d.body.appendChild(field('Sort', selSort)); }
        const reset = h('button', {type: 'button', class: 'btn btn-ghost', text: 'Reset', onclick: () => {
          f.status = f.assignee = ''; sort = 'manual';
          selStatus.value = ''; selWho.value = ''; selSort.value = 'manual';
          draw();
        }});
        if (PM.can.edit) {
          d.footer.appendChild(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Deleted tasks…',
            onclick: () => { d.close(); deletedDialog(); }})));
        }
        d.footer.append(reset, h('button', {type: 'button', class: 'btn btn-primary', text: 'Done', onclick: () => d.close()}));
      }
      function drawFiltersBtn() {
        if (!filtersBtn) return;
        const n = (f.status ? 1 : 0) + (f.assignee ? 1 : 0) + (view === 'list' && sort !== 'manual' ? 1 : 0);
        const c = filtersBtn.lastChild;
        c.textContent = String(n);
        c.hidden = !n;
        filtersBtn.setAttribute('aria-pressed', n ? 'true' : 'false');
        filtersBtn.setAttribute('aria-label', n ? 'Filters, ' + n + ' on' : 'Filters');
      }
      function clearFilters() {
        f.mine = f.overdue = f.conflicts = false; f.status = f.assignee = '';
        selStatus.value = ''; selWho.value = '';
        Object.keys(tg).forEach(k => tg[k].setAttribute('aria-pressed', 'false'));
        draw();
      }
      function draw() {
        if (!pane || PM.activeTab !== 'tasks') return;
        // Rules (a) and (c): not under an open status menu, not mid-drag.
        if ((drag && drag.on) || (editingIn(body) && document.activeElement.tagName === 'SELECT')) { pending = true; return; }
        // …and not under an open ⋯ menu of a row / card (a rebuild destroys it).
        const openMenu = body.querySelector('.tools-menu-btn[aria-expanded="true"]');
        if (openMenu) { pending = true; afterMenu(openMenu); return; }
        pending = false;
        const all = PM.state.tasks;
        tg.mine.lastChild.textContent = String(all.filter(t => isMine(t) && t.status !== 'done').length);
        tg.overdue.lastChild.textContent = String(all.filter(isOverdue).length);
        tg.conflicts.lastChild.textContent = String(all.filter(t => t.conflict).length);
        // The assignee filter lists current members (+ "nobody"); keep the choice.
        if (document.activeElement !== selWho) {
          const keep = f.assignee;
          clear(selWho);
          [{value: '', label: 'Anyone'}, {value: 'none', label: 'Unassigned'}].concat(PM.state.members.map(m => ({value: m.id, label: m.name})))
            .forEach(o => selWho.appendChild(h('option', {value: String(o.value), text: o.label})));
          selWho.value = keep;
          if (selWho.value !== keep) { f.assignee = ''; selWho.value = ''; }
        }
        segList.setAttribute('aria-pressed', view === 'list' ? 'true' : 'false');
        segBoard.setAttribute('aria-pressed', view === 'board' ? 'true' : 'false');
        selSort.hidden = view !== 'list';
        newBtn.hidden = toolsWrap.hidden = quick.hidden = !PM.can.edit;
        drawFiltersBtn();
        // A focused row that left the list (filtered out, deleted elsewhere):
        // the first control of the list, not <body>.
        keepFocus(body, view === 'list' ? drawList : drawBoard, () => body.querySelector('button[data-fk], select[data-fk]:not(:disabled)'));
      }
      // The redraw that waited for a ⋯ menu: run it when that menu closes.
      let menuWatch = null;
      function afterMenu(btn) {
        if (menuWatch) return;
        menuWatch = new MutationObserver(() => {
          if (btn.getAttribute('aria-expanded') === 'true') return;
          menuWatch.disconnect();
          menuWatch = null;
          setTimeout(() => { if (pending) draw(); }, 0);      // after the picked item has run
        });
        menuWatch.observe(btn, {attributes: true, attributeFilter: ['aria-expanded']});
      }

      /* reorder helpers (POST …/tasks/reorder takes ONE group / column: a
         stale tab can then never undo someone's order elsewhere) */
      function reorder(ids) {
        return PM.api('POST', '/tasks/reorder', {ids}).then(resp => PM.applyWrite(resp), e => { say(e); PM.emit('state'); });
      }
      function nudge(ids, id, step) {
        const i = ids.indexOf(id), j = i + step;
        if (i < 0 || j < 0 || j >= ids.length) return;
        ids.splice(i, 1);
        ids.splice(j, 0, id);
        reorder(ids);
      }
      function deleteTask(id) {
        const t = PM.taskById(id);
        if (!t || !PM.can.edit) return;
        PM.confirm('Delete “' + t.title + '”? You can restore it from Tools → Deleted tasks.', 'Delete').then(ok => {
          if (!ok) return;
          PM.api('DELETE', '/tasks/' + id).then(resp => { dropTask(id); PM.applyWrite(resp); PM.toast('✓ Task deleted'); }, say);
        });
      }
      regMenu('pm-task-row', wrap => {
        const id = +wrap.dataset.id, t = PM.taskById(id);
        if (!t || !PM.can.edit) return [];
        const g = PM.taskGroups().find(x => x.name === (t.group_name || ''));
        const ids = g ? g.tasks.filter(matches).map(x => x.id) : [];
        const i = ids.indexOf(id);
        const canOrder = sort === 'manual';
        return [
          {label: 'Open', onSelect: () => PM.openTask(id)},
          {separator: true},
          {label: 'Move up', disabled: !canOrder || i <= 0, title: canOrder ? '' : 'First, set the sort to “my order”', onSelect: () => nudge(ids, id, -1)},
          {label: 'Move down', disabled: !canOrder || i < 0 || i >= ids.length - 1, title: canOrder ? '' : 'First, set the sort to “my order”', onSelect: () => nudge(ids, id, 1)},
          {separator: true},
          {label: 'Delete…', danger: true, onSelect: () => deleteTask(id)},
        ];
      });
      regMenu('pm-card', wrap => {
        const id = +wrap.dataset.id, t = PM.taskById(id);
        if (!t || !canSetStatus(t)) return [];
        const ids = PM.state.tasks.filter(x => matches(x) && x.status === t.status).map(x => x.id);
        const i = ids.indexOf(id);
        const items = [
          {label: 'Open', onSelect: () => PM.openTask(id)},
          {label: 'Move to', submenu: STATUS_KEYS.filter(k => k !== t.status).map(k =>
            ({label: PM.STATUS[k].label, onSelect: () => { PM.saveTask(id, {status: k}).catch(() => {}); }}))},
        ];
        if (PM.can.edit) {
          items.push({label: 'Move up', disabled: i <= 0, onSelect: () => nudge(ids, id, -1)},
                     {label: 'Move down', disabled: i < 0 || i >= ids.length - 1, onSelect: () => nudge(ids, id, 1)});
        }
        return items;
      });
      regMenu('pm-tasks', () => {
        if (!PM.can.edit) return [];
        const items = [];
        if (canCallMeeting()) {
          items.push({label: 'Call a meeting…', title: 'A meeting with an agenda made from task groups', onSelect: () => callMeeting([])},
                     {separator: true});
        }
        return items.concat([{label: 'Teams…', onSelect: () => PM.manageTeams()},
                             {label: 'Deleted tasks…', onSelect: deletedDialog}]);
      });
      // PM.callMeeting comes from projects_meetings.js: guarded so the Tasks
      // tab works the same without it.
      function canCallMeeting() { return PM.can.edit && typeof PM.callMeeting === 'function'; }
      function callMeeting(groups) { if (canCallMeeting()) PM.callMeeting({groups: groups}); }

      function deletedDialog() {
        const d = PM.dialog({title: 'Deleted tasks', wide: true, noDirtyGuard: true});
        const box = h('div', {class: 'pm-list', style: 'margin:-22px'});
        d.body.appendChild(box);
        d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
        const load = () => PM.api('GET', '/tasks/deleted').then(j => {
          clear(box);
          if (!(j.tasks || []).length) { box.appendChild(h('p', {class: 'pm-empty', text: 'No deleted tasks.'})); return; }
          j.tasks.forEach(t => {
            box.appendChild(h('div', {class: 'pm-row'},
              h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: t.title}),
                h('span', {class: 'pm-row-sub', style: 'display:block', text: 'Deleted ' + fmtWhen(t.deleted_at) + (t.deleted_by ? ' by ' + t.deleted_by : '')})),
              h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Restore', onclick: e => {
                busy(e.currentTarget, PM.api('POST', '/tasks/' + t.id + '/restore')).then(resp => {
                  PM.applyWrite(resp);
                  if (resp.new_conflicts && resp.new_conflicts.length) conflictNotice(t.id, resp.new_conflicts.length);
                  else PM.toast('✓ Task restored');
                  load();
                }, say);
              }})));
          });
        }, e => { clear(box).appendChild(h('p', {class: 'pm-empty', text: e.message})); });
        box.appendChild(h('p', {class: 'pm-empty', text: 'Loading…'}));
        load();
      }

      /* ── Board drag (Pointer Events — HTML5 drag never fires on iPhones).
         Mouse: drag the card. Touch / pen: drag its ⠿ grip only (the only
         element with touch-action:none, so the page still scrolls). The ⋯
         menu's "Move to ▸ / Move up / Move down" is the non-drag path. ── */
      function onDown(e) {
        if (drag || view !== 'board' || (e.pointerType === 'mouse' && e.button !== 0)) return;
        const cardEl = e.target.closest('.pm-tcard');
        if (!cardEl) return;
        const t = PM.taskById(cardEl.dataset.id);
        if (!t || !canSetStatus(t)) return;
        const grip = e.target.closest('.pm-grip');
        if (e.target.closest('.tools-menu, a, select')) return;
        if (!grip && e.pointerType !== 'mouse') return;
        drag = {id: t.id, card: cardEl, x0: e.clientX, y0: e.clientY, pointer: e.pointerId, on: false,
                ghost: null, line: h('div', {class: 'pm-dropline'}), col: null, before: null, dx: 0, dy: 0,
                x: e.clientX, y: e.clientY, edge: false, tick: null};
        document.addEventListener('pointermove', onMove, {passive: false});
        document.addEventListener('pointerup', onUp);
        document.addEventListener('pointercancel', onCancel);
        document.addEventListener('keydown', onKey, true);
        if (grip) e.preventDefault();
      }
      function onMove(e) {
        if (!drag || e.pointerId !== drag.pointer) return;
        if (!drag.on) {
          if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 6) return;
          const r = drag.card.getBoundingClientRect();
          drag.dx = drag.x0 - r.left; drag.dy = drag.y0 - r.top;
          const g = drag.card.cloneNode(true);
          g.classList.add('pm-ghost');
          g.removeAttribute('data-open');
          g.querySelectorAll('[data-fk]').forEach(n => n.removeAttribute('data-fk'));
          g.style.width = r.width + 'px';
          document.body.appendChild(g);
          drag.ghost = g;
          drag.card.classList.add('is-dragging');
          drag.on = true;
          drag.tick = setInterval(() => { if (drag && drag.on && drag.edge) follow(); }, 50);
          document.documentElement.classList.add('pm-drag-on');
          if (window.ToolsMenu) window.ToolsMenu.close(false);
          if (window.getSelection) { try { window.getSelection().removeAllRanges(); } catch (e2) { /* nothing selected */ } }
        }
        e.preventDefault();
        drag.x = e.clientX; drag.y = e.clientY;
        follow();
      }
      // Where the card would land for the pointer's last position — and the
      // edge scrolling. Runs on every move and, while the pointer rests at an
      // edge, on a timer (a finger held still sends no moves).
      function follow() {
        const x = drag.x, y = drag.y;
        drag.ghost.style.left = (x - drag.dx) + 'px';
        drag.ghost.style.top = (y - drag.dy) + 'px';
        const board = body.querySelector('.pm-board');
        if (!board) return;
        board.classList.add('is-dragging');             // phones: no scroll-snap while a card is carried
        const br = board.getBoundingClientRect();
        drag.edge = true;
        if (x > br.right - 36) board.scrollLeft += 16;          // swipe the columns along on a phone
        else if (x < br.left + 36) board.scrollLeft -= 16;
        // …and the page, so a card can travel up or down a long column.
        else if (y > window.innerHeight - 90) window.scrollBy(0, 16);
        else if (y < 130) window.scrollBy(0, -16);
        else drag.edge = false;
        const under = document.elementFromPoint(x, y);
        let col = (under && under.closest) ? under.closest('.pm-col') : null;
        if ((!col || !body.contains(col)) && y >= br.top && y <= br.bottom) {
          // Inside the board but on no column's box (the lane under a short
          // column): the column is the one the pointer's X is in.
          col = Array.from(board.querySelectorAll('.pm-col')).find(cn => {
            const r = cn.getBoundingClientRect();
            return x >= r.left && x <= r.right;
          }) || null;
        }
        body.querySelectorAll('.pm-col').forEach(cn => cn.classList.toggle('is-over', cn === col));
        if (!col || !body.contains(col)) { drag.col = null; drag.line.remove(); return; }
        const colBody = col.querySelector('.pm-col-body');
        let before = null;
        Array.from(colBody.querySelectorAll('.pm-tcard')).some(cn => {
          if (cn === drag.card) return false;
          const r = cn.getBoundingClientRect();
          if (y < r.top + r.height / 2) { before = cn; return true; }
          return false;
        });
        drag.col = col.dataset.status;
        drag.before = before ? +before.dataset.id : null;
        if (before) colBody.insertBefore(drag.line, before); else colBody.appendChild(drag.line);
      }
      function endDrag(commit) {
        const dg = drag;
        drag = null;
        document.removeEventListener('pointermove', onMove);
        document.removeEventListener('pointerup', onUp);
        document.removeEventListener('pointercancel', onCancel);
        document.removeEventListener('keydown', onKey, true);
        if (!dg || !dg.on) return;                 // it was a plain click
        noClickUntil = performance.now() + 350;
        clearInterval(dg.tick);
        if (dg.ghost) dg.ghost.remove();
        dg.line.remove();
        body.querySelectorAll('.pm-board.is-dragging').forEach(bn => bn.classList.remove('is-dragging'));
        dg.card.classList.remove('is-dragging');
        document.documentElement.classList.remove('pm-drag-on');
        body.querySelectorAll('.pm-col.is-over').forEach(cn => cn.classList.remove('is-over'));
        if (commit && dg.col) moveCard(dg.id, dg.col, dg.before);
        else if (pending) draw();
      }
      function onUp(e) { if (drag && e.pointerId === drag.pointer) endDrag(true); }
      function onCancel(e) { if (drag && e.pointerId === drag.pointer) endDrag(false); }
      function onKey(e) { if (e.key === 'Escape' && drag && drag.on) { e.preventDefault(); e.stopPropagation(); endDrag(false); } }

      async function moveCard(id, status, beforeId) {
        const t = PM.taskById(id);
        if (!t || !canSetStatus(t) || STATUS_KEYS.indexOf(status) < 0) { draw(); return; }
        const ids = PM.state.tasks.filter(x => matches(x) && x.status === status && x.id !== id).map(x => x.id);
        const i = beforeId == null ? -1 : ids.indexOf(beforeId);
        ids.splice(i < 0 ? ids.length : i, 0, id);
        try {
          if (t.status !== status) await PM.saveTask(id, {status});       // toasts + snaps back on failure
        } catch (e) { return; }
        // Order is an editor's to set; an assignee who only moved their own
        // card across keeps the order it lands in.
        if (PM.can.edit && ids.length > 1) {
          const now = ids.slice().sort((a, b) => bySort(PM.taskById(a), PM.taskById(b)));
          if (now.join() !== ids.join()) { await reorder(ids); return; }
        }
        draw();
      }

      PM.on('state', draw);
      return {
        mount,
        show(params) {
          // ?mine=1 (the "Assigned to you: N tasks" notice): the Mine filter on.
          if (params && params.mine && !f.mine) {
            f.mine = true;
            tg.mine.setAttribute('aria-pressed', 'true');
          }
          draw();
          if (params && params.task) PM.openTask(params.task, {comment: params.comment});
        },
        hide() { if (drag) endDrag(false); },
      };
    })());

    /* ═══ Crew — the project's bucket in Overhead & Project Crew ═══════════ */
    // ONE copy of GET …/crew, shared by the Crew tab and the task dialog's
    // read-only Crew list. Lines are the SAME overhead rows the scheduler
    // works in, so the server is the only authority on who is scheduled:
    // nothing here derives a status, an hour or a dollar. crewRev = the
    // project rev the copy was fetched at; a moved rev (the scheduler's
    // write bumps it) makes it stale.
    let crewData = null, crewRev = null, crewSeq = 0, crewLatest = null;
    const crewSubs = new Set();      // fn() — redraw from crewData
    function crewLoad() {
      const my = ++crewSeq, rev = knownRev;
      crewLatest = PM.api('GET', '/crew').then(j => {
        if (my !== crewSeq) return crewLatest;            // a newer fetch answers for both
        crewData = j;
        crewRev = rev;
        crewSubs.forEach(fn => { try { fn(); } catch (e) { console.error('PM crew view failed:', e && e.name); } });
        return j;
      }, e => {
        if (my !== crewSeq) return crewLatest;
        throw e;
      });
      return crewLatest;
    }
    const crewStale = () => !crewData || crewRev !== knownRev;
    const crewFresh = () => crewStale() ? crewLoad() : Promise.resolve(crewData);
    const crewCanEdit = () => !!(crewData && crewData.can_edit && PM.can.edit);
    const crewCanLines = () => crewCanEdit() && !!crewData.bucket && !crewData.bucket.archived;

    const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    function crewDay(iso) {
      const d = parseIso(iso);
      return d ? WEEKDAYS[d.getDay()] + ', ' + PM.fmtDate(iso) : (iso || 'No date');
    }
    function fmtHours(v) {
      if (v == null || !isFinite(+v)) return '—';
      return (Math.round(+v * 100) / 100).toLocaleString('en-US', {maximumFractionDigits: 2}) + ' h';
    }
    // In → Lunch 1 → Lunch 2 → Out, left to right like a shift (CLAUDE.md:
    // every labor grid reads that way). A blank time is a dash, never dropped,
    // so the positions don't shift between lines. The project side never
    // writes a second lunch, but a scheduler can add one in Overhead & Project
    // Crew and `hours` already nets it out — so it is shown whenever it is
    // there, or the times on screen would disagree with the total beside them.
    // forceTwo: draw the Lunch 2 slot even when this line has none, so the
    // lines of a day where any line has one keep their columns aligned.
    function crewTimes(l, forceTwo) {
      const t = v => v || '—';
      const span = (a, b) => (a || b) ? t(a) + '–' + t(b) : '—';
      const cell = (k, v) => h('span', null, h('span', {class: 'k', text: k}), h('span', {class: 'v', text: v}));
      const arrow = () => h('span', {class: 'pm-crew-arrow', 'aria-hidden': 'true', text: '→'});
      const two = !!(l.break2_start || l.break2_end || forceTwo);
      // Two lunches: short labels (the words are in the title) so a shift
      // still fits one row.
      const lunch = (k, full, a, b) => {
        const c = cell(k, span(a, b));
        c.title = full + ' ' + span(a, b);
        return c;
      };
      const parts = [cell('In ', t(l.in_time)), arrow(),
                     two ? lunch('L1 ', 'Lunch 1', l.break_start, l.break_end) : cell('Lunch ', span(l.break_start, l.break_end))];
      if (two) parts.push(arrow(), lunch('L2 ', 'Lunch 2', l.break2_start, l.break2_end));
      parts.push(arrow(), cell('Out ', t(l.out_time)));
      return h('span', {class: 'pm-crew-times' + (two ? ' has-l2' : '')}, ...parts);
    }
    // Requested, or Scheduled — <tech>. Never colour alone: the words say it.
    function crewStatus(l) {
      if (!l.is_scheduled) return h('span', {class: 'pm-crew-st', text: 'Requested'});
      return h('span', {class: 'pm-crew-st is-sched', text: l.crew_member ? 'Scheduled — ' + l.crew_member : 'Scheduled'});
    }
    const crewTaskTitle = l => {
      const t = l.task_id ? PM.taskById(l.task_id) : null;
      return t ? t.title : '';
    };
    // Days in date order, lines in the server's order inside a day.
    function crewDays(lines) {
      const out = [], at = {};
      lines.forEach(l => {
        const k = l.work_date || '';
        if (!(k in at)) { at[k] = out.length; out.push({date: k, lines: []}); }
        out[at[k]].lines.push(l);
      });
      return out.sort((a, b) => a.date.localeCompare(b.date));
    }

    // A refused write (409 scheduled / 404 gone / 400) toasts the server's
    // plain message. A 409 or 404 means the line moved under us: refetch.
    function crewRefused(e) {
      say(e);
      if (e && (e.status === 409 || e.status === 404)) crewLoad().catch(() => {});
    }
    // After MY write: adopt the rev (the poll won't refetch my own change)
    // and take the crew list again — the server picked the group / hours.
    // A line write answers with this member's lines + totals (no second
    // round trip); the bucket set-up does not, so it refetches.
    let crewOwnWrite = false;
    function crewWrote(resp) {
      if (resp && typeof resp.rev === 'number') {
        crewOwnWrite = true;
        try { PM.applyWrite({rev: resp.rev, unchanged: resp.unchanged}); } finally { crewOwnWrite = false; }
      }
      if (crewData && crewData.bucket && resp && Array.isArray(resp.lines) && resp.figures) {
        crewSeq++;                                // an older fetch in flight must not land over this
        crewData = Object.assign({}, crewData, {lines: resp.lines, figures: resp.figures});
        crewRev = knownRev;
        crewLatest = Promise.resolve(crewData);
        crewSubs.forEach(fn => { try { fn(); } catch (e) { console.error('PM crew view failed:', e && e.name); } });
        return Promise.resolve();
      }
      return crewLoad().catch(() => {});
    }

    /* ── Crew line dialog (add / edit an UNSCHEDULED line) ───────────────── */
    PM.newCrewLine = function (defaults) {
      if (!crewCanLines()) return;
      crewLineDialog(null, defaults || {});
    };
    // Technicians for the picker, grouped "Qualified" (fully qualified for
    // the chosen position) then "Others" — the show page's and Overhead's
    // rule. Values are NAMES (requested_name stores the name). Archived
    // technicians come from the server only while a line already names them.
    function techOptions(positionId, exclude, keepName) {
      const techs = (crewData && crewData.techs) || [];
      const label = m => m.name + (m.archived ? ' (archived)' : '');
      const skip = n => (exclude || []).some(x => x.toLowerCase() === n.toLowerCase());
      const pick = techs.filter(m => !skip(m.name) && (!m.archived || (keepName && m.name === keepName)));
      if (!positionId) return pick.map(m => ({value: m.name, label: label(m)}));
      const q = pick.filter(m => (m.qualifications || []).indexOf(positionId) >= 0);
      const o = pick.filter(m => (m.qualifications || []).indexOf(positionId) < 0);
      const out = [];
      if (q.length) out.push({group: 'Qualified', items: q.map(m => ({value: m.name, label: label(m)}))});
      if (o.length) out.push({group: q.length ? 'Others' : 'Technicians', items: o.map(m => ({value: m.name, label: label(m)}))});
      return out;
    }

    function crewLineDialog(line, defaults) {
      if (!crewCanLines() || (line && line.is_scheduled)) return;
      const isNew = !line;
      const data = crewData;
      const tlist = (data.tasks || []).slice();
      const v0 = line || {
        work_date: defaults.work_date || todayIso(), task_id: defaults.task_id == null ? null : +defaults.task_id,
        position_id: null, in_time: '', break_start: '', break_end: '', break2_start: '', break2_end: '', out_time: '',
        requested_name: '', notes: ''};
      // A task that was deleted reads as no task (the server does the same).
      const taskVal = v0.task_id != null && tlist.some(t => t.id === v0.task_id) ? v0.task_id : null;
      const B = {work_date: v0.work_date || '', task_id: taskVal,
                 position_id: v0.position_id == null ? null : +v0.position_id,
                 in_time: v0.in_time || '', break_start: v0.break_start || '', break_end: v0.break_end || '',
                 break2_start: v0.break2_start || '', break2_end: v0.break2_end || '',
                 out_time: v0.out_time || '', requested_name: v0.requested_name || '', notes: v0.notes || ''};
      const d = PM.dialog({title: isNew ? 'Request crew' : 'Crew request', wide: true});
      const date = h('input', {type: 'date', class: 'field-input', required: true, value: B.work_date});
      // New requests may run over several days (one set of lines per day).
      const through = h('input', {type: 'date', class: 'field-input', value: isNew && defaults.through_date && defaults.through_date > B.work_date ? defaults.through_date : ''});
      const task = select([{value: '', label: 'General (no task)'}].concat(tlist.map(t => ({value: t.id, label: t.title}))), B.task_id);
      const posOpts = [{value: '', label: 'Any position'}].concat((data.positions || []).map(p => ({value: p.id, label: p.name})));
      if (B.position_id != null && !(data.positions || []).some(p => p.id === B.position_id)) {
        posOpts.push({value: B.position_id, label: line.position || '(removed position)'});
      }
      const pos = select(posOpts, B.position_id);
      const posId = () => pos.value === '' ? null : +pos.value;
      const tm = k => {
        const i = h('input', {type: 'text', class: 'field-input pm-crew-time', maxLength: 8, autocomplete: 'off',
                              placeholder: 'HH:MM', inputmode: 'numeric', value: B[k]});
        // The app's ONE labor-time parser ("7pm" → 19:00); unreadable text
        // stays as typed so Save can say which field it is.
        i.addEventListener('blur', () => {
          const v = typeof laborTimeHHMM === 'function' ? laborTimeHHMM(i.value) : i.value.trim();
          if (v != null) i.value = v;
        });
        return i;
      };
      // In → Lunch 1 → Lunch 2 → Out, like every labor grid.
      const T = {in_time: tm('in_time'), break_start: tm('break_start'), break_end: tm('break_end'),
                 break2_start: tm('break2_start'), break2_end: tm('break2_end'), out_time: tm('out_time')};
      const TL = {in_time: 'In', break_start: 'Lunch 1 start', break_end: 'Lunch 1 end',
                  break2_start: 'Lunch 2 start', break2_end: 'Lunch 2 end', out_time: 'Out'};
      const notes = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 2000});
      notes.value = B.notes;

      // Who: a NEW request picks any number of named technicians (one line
      // each) plus a count; an existing line asks for one technician.
      let named = [];
      const qty = h('input', {type: 'number', class: 'field-input pm-crew-qty', min: 1, max: 50, step: 1, value: '1'});
      const whoBox = h('div', {class: 'pm-chips pm-crew-who'});
      const summary = h('p', {class: 'pm-note', 'aria-live': 'polite'});
      let oneWho = null;                       // the edit dialog's select
      function drawWho() {
        if (!isNew) return;
        clear(whoBox);
        named.forEach(n => {
          whoBox.appendChild(h('span', {class: 'pm-chip'}, h('span', {text: n}),
            h('button', {type: 'button', class: 'pm-chip-x', text: '×', 'aria-label': 'Do not request ' + n,
                         onclick: () => { named = named.filter(x => x !== n); drawWho(); }})));
        });
        const opts = techOptions(posId(), named);
        const add = select([{value: '', label: named.length ? 'Ask for someone else…' : 'Ask for a technician…'}].concat(opts), '',
                           {'aria-label': 'Request a specified technician'});
        add.style.width = 'auto';
        add.style.maxWidth = '100%';
        add.disabled = !opts.length;
        add.addEventListener('change', () => {
          if (!add.value) return;
          named.push(add.value);
          if ((parseInt(qty.value, 10) || 1) < named.length) qty.value = String(named.length);
          drawWho();
          const again = whoBox.querySelector('select');
          if (again) again.focus();
        });
        whoBox.appendChild(add);
        paintSummary();
      }
      function days() {
        if (!date.value) return 0;
        if (!through.value || through.value <= date.value) return 1;
        return PM.diffDays(date.value, through.value) + 1;
      }
      function paintSummary() {
        if (!isNew) return;
        const n = Math.max(parseInt(qty.value, 10) || 1, named.length);
        const dd = days();
        const open = n - named.length;
        let t = plural(n, 'technician') + (dd > 1 ? ' on each of ' + dd + ' days = ' + plural(n * dd, 'crew line') : '');
        if (named.length) t += ' — ' + named.length + ' by name' + (open ? ', ' + open + ' open for the scheduler' : '');
        summary.textContent = t + '.';
        summary.classList.toggle('is-over', n * dd > 100 || dd > 31);
        if (n * dd > 100) summary.textContent += ' ⚠ At most 100 lines at a time.';
        if (dd > 31) summary.textContent += ' ⚠ At most 31 days at a time.';
      }
      [qty, date, through].forEach(n => n.addEventListener('input', paintSummary));
      pos.addEventListener('change', () => {
        if (isNew) drawWho();
        else if (oneWho) refillOne();
      });
      function refillOne() {
        const cur = oneWho.value;
        clear(oneWho);
        const items = [{value: '', label: 'Anyone — the scheduler decides'}].concat(techOptions(posId(), [], cur));
        // A name typed before 3.68.0 (or someone not in the list) stays as it is.
        const known = (crewData.techs || []).some(m => m.name === cur);
        if (cur && !known) items.push({value: cur, label: cur + ' (not in the technician list)'});
        items.forEach(o => {
          if (o.group) {
            const g = h('optgroup', {label: o.group});
            o.items.forEach(i => g.appendChild(h('option', {value: i.value, text: i.label})));
            oneWho.appendChild(g);
          } else oneWho.appendChild(h('option', {value: o.value, text: o.label}));
        });
        oneWho.value = cur;
      }

      const whoField = isNew
        ? h('div', null,
            h('div', {class: 'form-row cols-2 pm-crew-qtyrow'},
              field('How many technicians', qty),
              h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Ask for by name (optional)'}), whoBox)),
            summary)
        : (() => {
            oneWho = h('select', {class: 'field-input', 'aria-label': 'Requested technician'});
            oneWho.appendChild(h('option', {value: B.requested_name, text: B.requested_name || 'Anyone'}));
            oneWho.value = B.requested_name;
            refillOne();
            return field('Requested technician', oneWho);
          })();
      d.body.append(
        isNew
          ? h('div', {class: 'form-row cols-3 pm-crew-daterow'}, field('Date', date, {required: true}),
              field('Through (optional)', through, {hint: 'The same request on each day up to this day.'}), field('Task', task))
          : h('div', {class: 'form-row cols-2'}, field('Date', date, {required: true}), field('Task', task)),
        field('Position', pos),
        h('div', {class: 'pm-crew-timerow pm-crew-timerow6'}, Object.keys(T).map(k => field(TL[k], T[k]))),
        whoField,
        field('Notes for the scheduler', notes),
        h('p', {class: 'pm-note', text: 'Requests go to the scheduling team in Overhead & Project Crew. Each line is one technician for one shift. After the scheduler schedules a technician, only the scheduler can change the line.'}));
      drawWho();

      // What the form holds now; null + a toast when a time can't be read.
      function values() {
        const v = {work_date: date.value || '', task_id: task.value === '' ? null : +task.value,
                   position_id: posId(), notes: notes.value.trim()};
        if (!isNew) v.requested_name = oneWho.value;
        for (const k of Object.keys(T)) {
          const t = typeof laborTimeHHMM === 'function' ? laborTimeHHMM(T[k].value) : T[k].value.trim();
          if (t == null) { PM.toast(TL[k] + ' is not a time. Use HH:MM (for example, 08:00 or 7pm).', true); T[k].focus(); return null; }
          T[k].value = t;
          v[k] = t;
        }
        return v;
      }
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: isNew ? 'Request' : 'Save'});
      save.addEventListener('click', () => {
        if (!crewCanLines()) return;
        const v = values();
        if (!v) return;
        if (!v.work_date) { PM.toast('Pick a work date.', true); date.focus(); return; }
        let call;
        if (isNew) {
          const n = parseInt(qty.value, 10);
          if (!(n >= 1 && n <= 50)) { PM.toast('The quantity must be between 1 and 50.', true); qty.focus(); return; }
          if (through.value && through.value < date.value) { PM.toast('The last day is before the first day.', true); through.focus(); return; }
          v.quantity = Math.max(n, named.length);
          v.requested_names = named.slice();
          if (through.value && through.value > date.value) v.through_date = through.value;
          call = PM.api('POST', '/crew', v);
        } else {
          // PARTIAL: only what I changed — a field the scheduler (or another
          // member) changed meanwhile is never written back over.
          const ch = {};
          Object.keys(v).forEach(k => { if (v[k] !== B[k]) ch[k] = v[k]; });
          if (!Object.keys(ch).length) { d.close(); return; }
          call = PM.api('PUT', '/crew/' + (+line.id), ch);
        }
        busy(save, call).then(resp => {
          d.close();
          crewWrote(resp);
          const n = (resp.line_ids || []).length;
          if (!resp.unchanged) PM.toast(isNew ? (n > 1 ? '✓ ' + n + ' crew lines requested' : '✓ Crew requested') : '✓ Saved');
        }, e => {
          if (e && (e.status === 409 || e.status === 404)) d.close();
          crewRefused(e);
        });
      });
      Object.keys(T).forEach(k => T[k].addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); save.click(); } }));
      const foot = [];
      if (!isNew) {
        foot.push(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Delete', onclick: e => {
          const btn = e.currentTarget;
          if (!crewCanLines()) return;
          PM.confirm('Delete this crew request?', 'Delete').then(ok => {
            if (!ok) return;
            busy(btn, PM.api('DELETE', '/crew/' + (+line.id))).then(resp => {
              d.close();
              crewWrote(resp);
              PM.toast('✓ Crew request deleted');
            }, e2 => {
              if (e2 && (e2.status === 409 || e2.status === 404)) d.close();
              crewRefused(e2);
            });
          });
        }})));
      }
      foot.push(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
      d.footer.append(...foot);
      return d;
    }

    /* ── From a preset / copy a day ───────────────────────────────────────── */
    // A labor day preset (Settings → Job Positions) applied on one date — the
    // same presets the show page's Labor tab uses. Adds lines; never changes
    // lines already there.
    function crewPresetDialog(defaults) {
      if (!crewCanLines()) return;
      defaults = defaults || {};
      const presets = crewData.presets || [];
      if (!presets.length) { PM.toast('No labor presets at this time. A scheduler makes them in Settings → Job Positions.', true); return; }
      const d = PM.dialog({title: 'Request crew from a preset', wide: true, noDirtyGuard: true});
      const pick = select(presets.map(p => ({value: p.id, label: p.name})), presets[0].id, {'aria-label': 'Preset'});
      const date = h('input', {type: 'date', class: 'field-input', value: defaults.work_date || todayIso()});
      const tlist = crewData.tasks || [];
      const task = select([{value: '', label: 'General (no task)'}].concat(tlist.map(t => ({value: t.id, label: t.title}))),
                          defaults.task_id && tlist.some(t => t.id === +defaults.task_id) ? +defaults.task_id : '');
      const preview = h('ul', {class: 'pm-crew-tlist pm-crew-preview'});
      const t = v => v || '—';
      function paint() {
        clear(preview);
        const p = presets.find(x => x.id === +pick.value);
        if (!p) return;
        if (!p.rows.length) { preview.appendChild(h('li', null, h('span', {class: 'pm-note', text: 'This preset has no rows.'}))); return; }
        p.rows.forEach(r => preview.appendChild(h('li', null,
          h('span', {class: 'pm-crew-tl-pos', text: r.quantity + ' × ' + (r.position || 'Any position')}),
          h('span', {class: 'pm-crew-times', text: 'In ' + t(r.in_time) + ' → Out ' + t(r.out_time)}))));
      }
      pick.addEventListener('change', paint);
      paint();
      d.body.append(field('Preset', pick), h('div', {class: 'form-row cols-2'}, field('Date', date), field('Task', task)), preview,
                    h('p', {class: 'pm-note', text: 'Each row becomes that number of open crew lines. The scheduler gives each line to a technician.'}));
      const go = h('button', {type: 'button', class: 'btn btn-primary', text: 'Request'});
      go.addEventListener('click', () => {
        if (!crewCanLines()) return;
        if (!date.value) { PM.toast('Pick a work date.', true); date.focus(); return; }
        busy(go, PM.api('POST', '/crew/preset', {preset_id: +pick.value, work_date: date.value,
                                                 task_id: task.value === '' ? null : +task.value})).then(resp => {
          d.close();
          crewWrote(resp);
          PM.toast('✓ ' + plural((resp.line_ids || []).length, 'crew line') + ' requested');
        }, crewRefused);
      });
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()}), go);
    }
    // Every line of one day → new requests on another day (no technician:
    // the scheduler assigns the copies).
    function crewCopyDayDialog(fromDate) {
      if (!crewCanLines()) return;
      const n = (crewData.lines || []).filter(l => l.work_date === fromDate).length;
      const d = PM.dialog({title: 'Copy a day’s crew', noDirtyGuard: true});
      const to = h('input', {type: 'date', class: 'field-input', value: PM.addDays(fromDate, 1)});
      d.body.append(h('p', {class: 'pm-desc', text: 'Copies ' + plural(n, 'crew line') + ' from ' + crewDay(fromDate) +
                              ' as new requests. The positions, times, tasks, requested technicians and notes are the same.'}),
                    field('Copy to', to));
      const go = h('button', {type: 'button', class: 'btn btn-primary', text: 'Copy'});
      go.addEventListener('click', () => {
        if (!to.value) { PM.toast('Pick a day.', true); to.focus(); return; }
        busy(go, PM.api('POST', '/crew/copy-day', {from_date: fromDate, to_date: to.value})).then(resp => {
          d.close();
          crewWrote(resp);
          PM.toast('✓ ' + plural((resp.line_ids || []).length, 'crew line') + ' copied to ' + crewDay(to.value));
        }, crewRefused);
      });
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.close()}), go);
    }

    /* ── Task dialog: the task's crew ──────────────────────────────────── */
    // Returns {el, refresh(), stop()}. Drawn only once there is a bucket.
    // Editors request crew for THIS task right here (the task's dates fill
    // the request: first day = start, through = due) and edit its open lines;
    // the Crew tab stays the place to see every day.
    function taskCrewList(taskId, d) {
      const box = h('div', {class: 'pm-crew-task', hidden: true});
      let failed = false;
      function draw() {
        clear(box);
        if (failed || !crewData || !crewData.bucket) { box.hidden = true; return; }
        const lines = (crewData.lines || []).filter(l => l.task_id === taskId);
        box.hidden = false;
        const t = PM.taskById(taskId);
        const reqDefaults = () => {
          const cur = PM.taskById(taskId) || t || {};
          const first = cur.start_date || cur.due_date || todayIso();
          return {task_id: taskId, work_date: first,
                  through_date: (cur.due_date && cur.due_date > first) ? cur.due_date : ''};
        };
        const head = h('div', {class: 'pm-crew-task-head'}, h('span', {class: 'pm-section-label', text: 'Crew'}),
          crewCanLines() ? h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: '+ Request crew', data: {fk: 'crewreq'},
                                        title: 'Request crew on this task from the scheduling team',
                                        onclick: () => PM.newCrewLine(reqDefaults())}) : null,
          crewCanLines() && (crewData.presets || []).length
            ? h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: 'From a preset…', data: {fk: 'crewpre'},
                           onclick: () => crewPresetDialog(reqDefaults())}) : null,
          h('button', {type: 'button', class: 'pm-link-btn', text: 'Open the Crew tab', data: {fk: 'crewtab'}, onclick: () => {
            d.ask().then(closed => { if (closed) PM.setTab('crew'); });
          }}));
        box.appendChild(head);
        if (!lines.length) { box.appendChild(h('p', {class: 'pm-note', text: 'No crew requested for this task.'})); return; }
        const list = h('ul', {class: 'pm-crew-tlist'});
        lines.forEach(l => list.appendChild(h('li', null,
          h('span', {class: 'pm-crew-tl-day', text: crewDay(l.work_date)}),
          h('span', {class: 'pm-crew-tl-pos', text: l.position || 'Any position'}),
          crewTimes(l), crewStatus(l),
          !l.is_scheduled && l.requested_name ? h('span', {class: 'pm-note', text: 'Asked for ' + l.requested_name}) : null,
          h('span', {class: 'pm-crew-tl-h', text: fmtHours(l.hours)}),
          crewCanLines() && !l.is_scheduled
            ? h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: 'Edit', data: {fk: 'tce' + l.id},
                           'aria-label': 'Edit this crew request', onclick: () => crewLineDialog(l)}) : null)));
        box.appendChild(list);
      }
      crewSubs.add(draw);
      crewFresh().then(draw, () => { failed = true; draw(); });   // no route / no access: no list
      return {
        el: box,
        refresh() { if (!failed && crewStale()) crewLoad().catch(() => {}); },
        stop() { crewSubs.delete(draw); },
      };
    }

    /* ═══ Tab: Crew ═════════════════════════════════════════════════════════ */
    PM.registerTab('crew', (function () {
      let pane = null, head = null, stats = null, body = null, addBtn = null;
      let target = null, targetTimer = null, waiting = false, parked = false, err = '';
      let setupFor = null;          // the bucket-less form on screen (kept while typed into)

      function mount(el) {
        pane = el;
        addBtn = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: '+ Request crew', data: {fk: 'add'},
                              onclick: () => PM.newCrewLine()});
        head = h('div');
        stats = h('div', {class: 'pm-crew-stats'});
        body = h('div');
        pane.append(head, stats, body);
        clear(body).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
        // A redraw parked while someone typed into the set-up form runs
        // when they leave it.
        pane.addEventListener('focusout', () => {
          setTimeout(() => { if (parked && !editingIn(pane)) { parked = false; draw(); } }, 0);
        });
        crewSubs.add(() => { err = ''; draw(); });
      }
      function load() {
        return crewLoad().catch(e => {
          if (crewData) return;                   // keep what is on screen; the next refresh retries
          err = e.message;
          draw();
        });
      }

      function stat(label, value, sub) {
        return h('div', {class: 'pm-crew-stat'}, h('span', {class: 'l', text: label}), h('span', {class: 'v', text: value}),
                 sub ? h('span', {class: 's', text: sub}) : null);
      }

      function setup() {
        const data = crewData;
        if (!crewCanEdit()) {
          return h('div', {class: 'form-section'}, h('div', {class: 'pm-empty'}, 'This project has no crew requests.',
            h('span', {class: 'pm-empty-sub', text: 'An editor of the project can send crew requests to the scheduling team.'})));
        }
        const name = h('input', {type: 'text', class: 'field-input', maxLength: 120, autocomplete: 'off',
                                 value: PM.state.project.name, data: {fk: 'bname'}});
        const create = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Create crew bucket', data: {fk: 'bcreate'}});
        create.addEventListener('click', () => {
          if (!crewCanEdit()) return;
          const n = name.value.trim();
          if (!n) { PM.toast('Enter a name for the crew bucket.', true); name.focus(); return; }
          busy(create, PM.api('POST', '/crew/bucket', {name: n})).then(resp => {
            setupFor = null;
            crewWrote(resp);
            PM.toast('✓ Crew bucket created');
          }, crewRefused);
        });
        name.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); create.click(); } });
        const cands = data.candidates || [];
        let useBox = null;
        if (cands.length) {
          const pick = select([{value: '', label: 'Choose an overhead project…'}].concat(cands.map(c => ({value: c.id, label: c.name}))), '',
                              {data: {fk: 'bpick'}});
          const use = h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Use this one', data: {fk: 'buse'}});
          use.addEventListener('click', () => {
            if (!crewCanEdit()) return;
            const c = cands.find(x => x.id === +pick.value);
            if (!c) { PM.toast('Pick an overhead project.', true); pick.focus(); return; }
            PM.confirm('Use “' + c.name + '” as the crew bucket of this project? Its shifts (earlier and future) will show on this tab to all members of the project.',
                       'Use it').then(ok => {
              if (!ok) return;
              busy(use, PM.api('POST', '/crew/bucket', {overhead_project_id: c.id})).then(resp => {
                setupFor = null;
                crewWrote(resp);
                PM.toast('✓ Crew bucket linked');
              }, crewRefused);
            });
          });
          useBox = h('div', {class: 'pm-crew-opt'},
            h('div', {class: 'pm-section-label', text: 'Or use an overhead project that exists'}),
            h('div', {class: 'pm-crew-optrow'}, pick, use),
            h('p', {class: 'pm-note', text: 'For work that the scheduler keeps with a different name in Overhead & Project Crew.'}));
        }
        if (!name.id) name.id = 'pm-crew-bname';
        return h('div', {class: 'form-section'},
          h('div', {class: 'form-section-header'}, h('span', {text: 'Set up crew requests'})),
          h('div', {class: 'form-section-body pm-crew-setup'},
            h('p', {class: 'pm-desc', text: 'This project requests crew from the scheduling team. Requests show in Overhead & Project Crew and the Labor Scheduler, with a tag for this project. The scheduled technicians and their hours show here.'}),
            h('div', {class: 'pm-crew-opt'},
              h('label', {class: 'pm-section-label', htmlFor: name.id, text: 'Create a crew bucket'}),
              h('div', {class: 'pm-crew-optrow'}, name, create),
              h('p', {class: 'pm-note', text: 'All users can see this name on the scheduling pages.'})),
            useBox));
      }

      function lineRow(l, forceTwo) {
        const editable = crewCanLines() && !l.is_scheduled;
        const dollars = !!crewData.can_dollars;
        const title = crewTaskTitle(l);
        const what = h('div', {class: 'pm-crew-what'},
          h('span', {class: 'pm-crew-pos', text: l.position || 'Any position'}),
          title ? h('button', {type: 'button', class: 'pm-link-btn pm-crew-task-link', text: title, data: {fk: 'ct' + l.id},
                               title: 'Open the task', onclick: () => PM.openTask(l.task_id)})
                : h('span', {class: 'pm-crew-gen', text: 'General'}));
        const sub = [];
        if (l.requested_name && !l.is_scheduled) sub.push('Asked for ' + l.requested_name);
        if (l.notes) sub.push(l.notes);
        const hours = h('div', {class: 'pm-crew-hours'}, h('span', {class: 'v', text: fmtHours(l.hours)}),
          l.actual_hours != null ? h('span', {class: 's', text: 'Worked ' + fmtHours(l.actual_hours)}) : null);
        const money = dollars ? h('div', {class: 'pm-crew-money' + (l.cost == null && l.actual_cost == null ? ' is-none' : '')},
          h('span', {class: 'v', text: l.cost != null ? PM.money(l.cost) : '—',
                     title: l.cost != null ? null : 'No technician is scheduled at this time. Thus, there is no rate for a price'}),
          l.actual_cost != null ? h('span', {class: 's', text: 'Actual ' + PM.money(l.actual_cost)}) : null) : null;
        let act = null;
        if (editable) {
          act = h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Edit', data: {fk: 'ce' + l.id},
                             'aria-label': 'Edit this crew request', onclick: () => crewLineDialog(l)});
        } else if (l.is_scheduled && crewCanEdit()) {
          act = h('span', {class: 'pm-note pm-crew-lock', text: 'Tell the scheduler to change it'});
        }
        return h('li', {class: 'pm-crew-line' + (l.is_scheduled ? ' is-sched' : '') + (target === l.id ? ' is-target' : ''),
                        id: 'pm-crew-line-' + l.id},
          what, crewTimes(l, forceTwo), crewStatus(l), hours, money,
          h('div', {class: 'pm-crew-act'}, act),
          sub.length ? h('p', {class: 'pm-crew-sub', text: sub.join(' · ')}) : null);
      }

      function draw() {
        if (!pane || PM.activeTab !== 'crew') return;
        // Rule (a): never rebuild the set-up form under someone's typing.
        if (editingIn(pane)) { parked = true; return; }
        const data = crewData;
        keepFocus(pane, () => {
          clear(head); clear(stats);
          if (!data) {
            clear(body).appendChild(err
              ? h('div', {class: 'pm-empty', role: 'alert'}, err,
                  h('div', null, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Retry', data: {fk: 'retry'}, onclick: load})))
              : h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
            return;
          }
          const b = data.bucket;
          if (!b) {
            // Keep the form the person may have started on (a refetch that
            // still finds no bucket changes nothing in it).
            if (setupFor && setupFor.isConnected && String(crewCanEdit()) === setupFor.dataset.edit) return;
            setupFor = setup();
            setupFor.dataset.edit = String(crewCanEdit());
            clear(body).appendChild(setupFor);
            return;
          }
          setupFor = null;
          // Header: the bucket's own name (what staff see), and what to do.
          head.appendChild(h('div', {class: 'pm-toolbar pm-crew-bar'},
            h('div', {class: 'pm-crew-bucket'},
              h('span', {class: 'pm-section-label', text: 'Crew bucket'}),
              h('span', {class: 'n', text: b.name, title: 'The name that the scheduling team sees in Overhead & Project Crew'})),
            crewCanLines() ? h('div', {class: 'pm-toolbar-right'},
              (data.presets || []).length ? h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'From a preset…', data: {fk: 'preset'},
                                                         title: 'Request the crew of a labor day preset on one date',
                                                         onclick: () => crewPresetDialog()}) : null,
              addBtn) : null));
          if (b.archived) {
            head.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'status'},
              h('span', {text: 'The crew bucket is archived in Overhead & Project Crew. Thus, you cannot request new crew. Tell a scheduler to restore it.'})));
          }
          const f = data.figures || {};
          stats.append(stat('Requested', fmtHours(f.requested_hours), 'All lines'),
                       stat('Scheduled', fmtHours(f.scheduled_hours), 'With a technician'),
                       stat('Worked', fmtHours(f.worked_hours), 'Actual hours'));
          if (data.can_dollars) {
            stats.append(stat('Committed', PM.money(f.committed), 'Scheduled, at pay rate'),
                         stat('Actual', PM.money(f.actual), 'Worked, at pay rate'));
          }
          stats.classList.toggle('has-money', !!data.can_dollars);
          clear(body);
          const lines = data.lines || [];
          if (!lines.length) {
            body.appendChild(h('div', {class: 'form-section'}, h('div', {class: 'pm-empty'}, 'No crew requests at this time.',
              h('span', {class: 'pm-empty-sub', text: 'Each request is one technician for one shift. The scheduler gives it to a technician.'}),
              crewCanLines() ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Request crew', data: {fk: 'add1'},
                                                            onclick: () => PM.newCrewLine()})) : null)));
            return;
          }
          crewDays(lines).forEach(day => {
            const hrs = day.lines.reduce((s, l) => s + (l.hours || 0), 0);
            const list = h('ul', {class: 'pm-crew-lines' + (data.can_dollars ? ' has-money' : ''), 'aria-label': crewDay(day.date)});
            const two = day.lines.some(l => l.break2_start || l.break2_end);
            day.lines.forEach(l => list.appendChild(lineRow(l, two)));
            body.appendChild(h('div', {class: 'form-section pm-crew-day'},
              h('div', {class: 'form-section-header'},
                h('span', null, crewDay(day.date), h('span', {class: 'pm-count', text: String(day.lines.length)})),
                h('span', {class: 'pm-h-actions'},
                  h('span', {class: 'pm-crew-dayh', text: fmtHours(hrs)}),
                  crewCanLines() && day.date ? h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: 'Copy to…', data: {fk: 'cp' + day.date},
                                                'aria-label': 'Copy the crew of ' + crewDay(day.date) + ' to a different day',
                                                onclick: () => crewCopyDayDialog(day.date)}) : null,
                  crewCanLines() ? h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: '+ Add', data: {fk: 'ad' + day.date},
                                                'aria-label': 'Request crew on ' + crewDay(day.date),
                                                onclick: () => PM.newCrewLine({work_date: day.date})}) : null)),
              list));
          });
        }, () => pane.querySelector('[data-fk="add"]'));
      }

      function focusTarget() {
        if (!target || !crewData) return;
        const row = document.getElementById('pm-crew-line-' + target);
        if (!row) { PM.toast('That item was deleted.', true); target = null; return; }
        row.scrollIntoView({block: 'center', behavior: 'auto'});
        clearTimeout(targetTimer);
        const id = target;
        targetTimer = setTimeout(() => {          // the highlight is a pointer, not a state
          if (target !== id) return;
          target = null;
          const r = document.getElementById('pm-crew-line-' + id);
          if (r) r.classList.remove('is-target');
        }, 6000);
      }

      // A scheduler's write bumps the project rev; the 10 s poll reloads the
      // bundle and this refetches. Never under an open dialog or menu (its
      // opener must still be there to take the focus back): once, after.
      const blocked = () => !!((window.ToolsMenu && window.ToolsMenu.isOpen()) || PM.dialogOpen());
      function refresh() {
        if (!pane || PM.activeTab !== 'crew' || crewOwnWrite) return;
        if (blocked()) {
          if (!waiting) { waiting = true; setTimeout(function tick() {
            if (blocked()) { setTimeout(tick, 700); return; }
            waiting = false; refresh();
          }, 700); }
          return;
        }
        if (crewStale()) load(); else draw();      // names (tasks) and my rights may have changed
      }
      PM.on('state', refresh);
      return {
        mount,
        show(params) {
          target = (params && params.line) || null;
          draw();
          crewFresh().then(() => { err = ''; draw(); focusTarget(); }, e => {
            if (crewData) return;
            err = e.message;
            draw();
          });
        },
        hide() { target = null; },
      };
    })());

    /* ═══ Tab: Contacts ════════════════════════════════════════════════════ */
    PM.registerTab('contacts', (function () {
      let pane = null, grid = null, q = null, acts = null, target = null;
      function mount(el) {
        pane = el;
        q = h('input', {type: 'search', class: 'field-input', placeholder: 'Filter contacts…', 'aria-label': 'Filter contacts', autocomplete: 'off'});
        q.style.width = '240px';
        q.addEventListener('input', draw);
        acts = h('div', {class: 'pm-toolbar-right'},
          h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'From the app’s contacts…', onclick: pickAppContact}),
          h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: '+ New contact', onclick: () => PM.newContact()}));
        grid = h('div');
        pane.append(h('div', {class: 'pm-toolbar'}, q, acts), grid);
      }
      function draw() {
        if (!pane || PM.activeTab !== 'contacts') return;
        acts.hidden = !PM.can.edit;
        const all = PM.state.contacts, needle = q.value.trim().toLowerCase();
        const list = needle ? all.filter(c => [c.name, c.company, c.role, c.email, c.phone, c.notes].join(' ').toLowerCase().indexOf(needle) >= 0) : all;
        keepFocus(grid, () => {
          clear(grid);
          if (!all.length) {
            grid.appendChild(h('div', {class: 'form-section'}, h('p', {class: 'pm-empty'}, 'No contacts at this time.',
              PM.can.edit ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Add a contact', data: {fk: 'add'}, onclick: () => PM.newContact()})) : null)));
            return;
          }
          if (!list.length) { grid.appendChild(h('p', {class: 'pm-empty', text: 'No contacts agree with that filter.'})); return; }
          const g = h('div', {class: 'pm-contact-grid'});
          list.forEach(c => {
            const n = PM.state.tasks.filter(t => t.contact_id === c.id).length;
            // A card, not one big button: the name opens the contact, and
            // the email / phone are real mailto: / tel: links (tap to write
            // or call — the vendor on a phone is the point).
            const em = contactLink(c.email, 'mail'), ph = contactLink(c.phone, 'tel');
            g.appendChild(h('div', {class: 'pm-contact' + (target === c.id ? ' is-target' : '')},
              h('button', {type: 'button', class: 'pm-contact-open', data: {fk: 'c' + c.id}, onclick: () => contactDialog(c)},
                h('span', {class: 'n', text: c.name}),
                (c.company || c.role) ? h('span', {class: 's', text: [c.role, c.company].filter(Boolean).join(' · ')}) : null),
              em, ph,
              n ? h('span', {class: 's', text: plural(n, 'task')}) : null));
          });
          grid.appendChild(g);
        });
      }
      PM.on('state', draw);
      return {mount, show(params) {
        target = (params && params.contact) || null;
        draw();
        if (target) {
          const c = PM.state.contacts.find(x => x.id === target);
          if (c) contactDialog(c); else PM.toast('That item was deleted.', true);
        }
      }};
    })());

    /* ═══ Tab: Discussion — the project-wide feed ══════════════════════════ */
    PM.registerTab('discussion', (function () {
      let pane = null, feed = null, couldComment = null;
      // Chat only by default (3.67.0): the project's activity (task edits,
      // files, dates…) is one toggle away and remembered per browser.
      function build(focusComment) {
        const withAct = showActivity();
        feed = makeFeed({focusComment, activity: withAct});
        couldComment = PM.can.comment;
        const tog = h('button', {type: 'button', class: 'pm-toggle', 'aria-pressed': withAct ? 'true' : 'false',
                                 title: 'Also show the activity in the project — tasks, dates, files', text: 'Show activity'});
        tog.addEventListener('click', () => {
          if (feed.hasDraft()) { PM.toast('First, post or clear your comment.', true); return; }
          setShowActivity(!showActivity());
          build(null);
          renderHeader();               // the tab's badge counts what is shown
          const again = pane.querySelector('.pm-discussion-bar .pm-toggle');
          if (again) again.focus();
        });
        // The composer goes ABOVE the list. A task thread reads oldest-first,
        // so its composer belongs at the end — but the feed is newest-first,
        // and leaving it there put it below every row in the project: on a
        // real project you scrolled past a hundred entries to say anything.
        clear(pane).appendChild(h('div', {class: 'form-section pm-discussion' + (withAct ? '' : ' is-chat')},
          h('div', {class: 'pm-toolbar pm-discussion-bar'}, h('span', {class: 'pm-note', text: withAct ? 'Comments and project activity, newest first' : 'Comments, newest first'}),
            h('div', {class: 'pm-toolbar-right'}, tog)),
          feed.composer ? h('div', {class: 'pm-composer-wrap is-top'}, feed.composer) : null,
          h('div', {class: 'form-section-body'}, feed.el)));
        feed.load();
      }
      PM.on('state', () => {
        if (!pane || PM.activeTab !== 'discussion' || !feed) return;
        // My rights changed (role, archive): rebuild for the composer —
        // unless that would throw away a comment being written.
        if (couldComment !== PM.can.comment && !feed.hasDraft()) build(null);
        else feed.sync();
      });
      return {mount(el) { pane = el; }, show(params) {
        const cid = (params && params.comment) || null;
        if (!feed || cid || (couldComment !== PM.can.comment && !feed.hasDraft())) build(cid);
        else feed.sync();
      }};
    })());

    /* ═══ Tab: Settings (the owner) ════════════════════════════════════════ */
    PM.registerTab('settings', (function () {
      let pane = null, built = false, people = [], peopleSeq = 0;
      let f = null, base0 = null, membersBox = null, addBox = null, lockNote = null, saveBtn = null, vis = null, vcc = null, col = null;

      const snap = p => ({name: p.name, description: p.description || '', status: p.status, color: p.color || '',
                          start_date: p.start_date || '', end_date: p.end_date || ''});
      const get = () => ({name: f.name.value.trim(), description: f.description.value.trim(), status: f.status.value,
                          color: col.get(), start_date: f.start_date.value, end_date: f.end_date.value});
      function build() {
        built = true;
        const p = PM.state.project;
        f = {name: h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off'}),
             description: h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 10000}),
             status: select(Object.keys(PROJECT_STATUS).map(k => ({value: k, label: PROJECT_STATUS[k] + (k === 'archived' ? ' (read-only for everyone)' : '')})), p.status),
             start_date: h('input', {type: 'date', class: 'field-input'}), end_date: h('input', {type: 'date', class: 'field-input'})};
        col = swatches(p.color);
        saveBtn = h('button', {type: 'button', class: 'btn btn-primary', text: 'Save details', onclick: saveDetails});
        lockNote = h('div', {class: 'pm-banner pm-banner-warn', hidden: true},
          h('span', {text: 'This project is archived and read-only for all users. To make changes, open it again.'}),
          h('button', {type: 'button', class: 'btn btn-sm btn-primary', text: 'Reopen', onclick: e => reopen(e.currentTarget)}));
        vis = select([{value: 'members', label: 'Everyone on the project'}, {value: 'editors', label: 'Owner and editors'},
                      {value: 'owner', label: 'Only the owner'}], p.budget_visibility);
        vis.addEventListener('change', () => saveSharing({budget_visibility: vis.value}));
        vcc = h('input', {type: 'checkbox'});
        vcc.addEventListener('change', () => saveSharing({viewers_can_comment: vcc.checked}));
        membersBox = h('div');
        addBox = h('div', {class: 'pm-add-member'});
        clear(pane).append(lockNote,
          h('div', {class: 'form-section'}, h('div', {class: 'form-section-header'}, h('span', {text: 'Details'})),
            h('div', {class: 'form-section-body'},
              field('Name', f.name, {required: true}), field('Description', f.description),
              h('div', {class: 'form-row cols-3'}, field('Status', f.status), field('Starts', f.start_date), field('Ends', f.end_date)),
              h('div', {class: 'field-group'}, h('span', {class: 'field-label', text: 'Color'}), col.el),
              h('div', {class: 'form-actions', style: 'justify-content:flex-start;margin-top:0'}, saveBtn))),
          h('div', {class: 'form-section'}, h('div', {class: 'form-section-header'}, h('span', {text: 'People'}),
              h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Teams…', title: 'Groups of persons that you can put on a task at one time',
                           onclick: () => { if (!PM.me.archived) PM.manageTeams(); }})),
            membersBox, addBox),
          h('div', {class: 'form-section'}, h('div', {class: 'form-section-header'}, h('span', {text: 'Sharing'})),
            h('div', {class: 'form-section-body'},
              field('Who can see the budget', vis, {hint: 'Other members do not see the Budget tab, budget files or budget history.'}),
              h('label', {class: 'pm-check'}, vcc, 'Viewers can comment'))),
          h('div', {class: 'form-section pm-danger'}, h('div', {class: 'form-section-header'}, h('span', {text: 'Delete project'})),
            h('div', {class: 'form-section-body'},
              h('p', {class: 'pm-note', text: 'Permanently deletes the project and all of its contents for all users. Linked shows do not change.'}),
              h('div', null, h('button', {type: 'button', class: 'btn btn-danger', text: 'Delete this project…', onclick: deleteProject})))));
        base0 = snap(p);
        fill(base0, false);
      }
      // Take server values into fields I have not changed (and am not in).
      function fill(v, keepMine) {
        const cur = keepMine ? get() : null;
        Object.keys(v).forEach(k => {
          if (keepMine && cur[k] !== base0[k]) return;
          if (k === 'color') col.set(v[k]);
          else if (document.activeElement !== f[k] || !keepMine) f[k].value = v[k];
        });
        base0 = v;
      }
      function saveDetails() {
        if (!PM.can.manage || PM.me.archived) return;
        const v = get(), ch = {};
        Object.keys(v).forEach(k => { if (v[k] !== base0[k]) ch[k] = (k === 'start_date' || k === 'end_date') ? (v[k] || null) : v[k]; });
        if (!v.name) { PM.toast('Enter a name for the project.', true); f.name.focus(); return; }
        if (!Object.keys(ch).length) { PM.toast('Nothing to save.'); return; }
        const go = () => busy(saveBtn, PM.api('PUT', '', ch)).then(resp => {
          base0 = snap(resp.project);
          PM.toast('✓ Saved');
          if ('status' in ch) return PM.reload();      // archiving changes every permission
          PM.applyWrite(resp);
        }).catch(say);
        if (ch.status === 'archived') {
          PM.confirm('Archive this project? It becomes read-only for all users until you open it again.', 'Archive').then(ok => { if (ok) go(); });
        } else go();
      }
      function saveSharing(body) {
        if (!PM.can.manage || PM.me.archived) { sync(); return; }
        PM.api('PUT', '', body).then(resp => { PM.toast('✓ Saved'); return PM.reload(); }).catch(e => {
          say(e);
          // Not saved: show what IS saved (sync() leaves a focused menu alone).
          vis.value = PM.state.project.budget_visibility;
          vcc.checked = !!PM.state.project.viewers_can_comment;
          sync();
        });
      }
      function loadPeople() {
        const my = ++peopleSeq;
        PM.api('GET', '/people').then(j => { if (my === peopleSeq) { people = j.people || []; drawAdd(); } },
                                      () => { if (my === peopleSeq) { people = []; drawAdd(); } });
      }
      function memberWrite(promise, okMsg) {
        return promise.then(resp => { PM.applyWrite(resp); PM.toast(okMsg); loadPeople(); }, e => { say(e); sync(); });
      }
      function drawMembers() {
        if (editingIn(membersBox)) return;            // a role menu is open
        const locked = PM.me.archived;
        keepFocus(membersBox, () => {
          clear(membersBox);
          PM.state.members.forEach(m => {
            const row = h('div', {class: 'pm-member'}, avatar(m.name, false, !m.active),
              h('div', {class: 'who'}, h('div', {class: 'n', text: m.name + (m.id === PM.me.id ? ' (you)' : '')}),
                m.active ? null : h('div', {class: 's', text: 'no longer has access'})));
            if (m.role === 'owner') {
              row.appendChild(h('span', {class: 'pm-badge pm-badge-accent', text: 'Owner'}));
            } else {
              const sel = select([{value: 'editor', label: 'Editor — can change things'}, {value: 'viewer', label: 'Viewer — can look'}], m.role,
                                 {'aria-label': 'Role of ' + m.name, disabled: locked, data: {fk: 'role' + m.id}});
              // data-sent: this menu is done with — the redraw may replace it (focus goes to its twin).
              sel.addEventListener('change', () => { sel.dataset.sent = '1'; memberWrite(PM.api('PUT', '/members/' + m.id, {role: sel.value}), '✓ Role changed'); });
              row.appendChild(sel);
              row.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Make owner', disabled: locked || !m.active, data: {fk: 'own' + m.id},
                title: m.active ? 'Make ' + m.name + ' the owner of the project' : 'They do not have access at this time',
                onclick: () => PM.confirm('Make ' + m.name + ' the owner? You become an editor. You cannot control members or delete the project after this.', 'Make owner')
                  .then(ok => { if (ok) PM.api('POST', '/members/' + m.id + '/owner').then(() => { PM.toast('✓ Ownership transferred'); return PM.reload(); }).catch(say); })}));
              row.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-danger-ghost', text: 'Remove', disabled: locked, data: {fk: 'rm' + m.id},
                onclick: () => PM.confirm('Remove ' + m.name + ' from this project? Tasks assigned to them stay assigned.', 'Remove')
                  .then(ok => { if (ok) memberWrite(PM.api('DELETE', '/members/' + m.id), '✓ Removed'); })}));
            }
            membersBox.appendChild(row);
          });
        });
      }
      function drawAdd() {
        if (editingIn(addBox)) return;
        keepFocus(addBox, fillAdd);
      }
      function fillAdd() {
        clear(addBox);
        if (PM.me.archived) { addBox.hidden = true; return; }
        addBox.hidden = false;
        if (!people.length) {
          addBox.appendChild(h('p', {class: 'pm-note', text: 'You can add only persons that an administrator gave access to Projects.' +
            (PM.state.members.length > 1 ? ' All persons with access are on this list.' : '')}));
          return;
        }
        const who = select([{value: '', label: 'Add someone…'}].concat(people.map(p => ({value: p.id, label: p.name}))), '', {'aria-label': 'Person to add'});
        const role = select([{value: 'editor', label: 'as Editor'}, {value: 'viewer', label: 'as Viewer'}], 'editor', {class: 'field-input pm-role-sel', 'aria-label': 'Their role'});
        const btn = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Add', data: {fk: 'addm'}});
        btn.addEventListener('click', () => {
          if (!who.value) { who.focus(); return; }
          who.blur(); role.blur();
          busy(btn, memberWrite(PM.api('POST', '/members', {user_id: +who.value, role: role.value}), '✓ Added — they have been notified'));
        });
        addBox.append(who, role, btn);
      }
      function deleteProject() {
        if (!PM.can.manage) return;
        confirmTyped('Delete this project', 'This deletes “' + PM.state.project.name + '” and all of its contents for all users. You cannot undo this.', 'Delete project')
          .then(ok => {
            if (!ok) return;
            PM.api('DELETE', '', {confirm: 'DELETE'}).then(() => {
              gone = true;
              stopPoll();
              window.location.href = '/projects';
            }, say);
          });
      }
      function sync() {
        if (!pane || PM.activeTab !== 'settings' || !PM.can.manage) return;
        if (!built) build();
        const p = PM.state.project, locked = PM.me.archived;
        fill(snap(p), true);
        lockNote.hidden = !locked;
        Object.keys(f).forEach(k => { f[k].disabled = locked; });
        Array.from(col.el.children).forEach(b => { b.disabled = locked; });
        saveBtn.disabled = locked;
        vis.disabled = vcc.disabled = locked;
        if (document.activeElement !== vis) vis.value = p.budget_visibility;
        vcc.checked = !!p.viewers_can_comment;
        drawMembers();
        drawAdd();
      }
      PM.on('state', sync);
      return {mount(el) { pane = el; }, show() { sync(); loadPeople(); }};
    })());

    /* ── After every state change ────────────────────────────────────────── */
    function afterState() {
      renderHeader();
      // The tab I am on may have just disappeared (Budget hidden from me, no
      // longer the owner): go somewhere that exists.
      if (started && PM.activeTab && !tabAllowed(PM.activeTab)) PM.setTab('overview');
    }
    // My own write moved the history; refresh it when Overview next shows it.
    const applyWrite0 = PM.applyWrite;
    PM.applyWrite = function (resp) {
      applyWrite0(resp);
      activityStale = true;
      if (PM.activeTab === 'overview') {
        clearTimeout(activityTimer);
        activityTimer = setTimeout(() => PM.emit('state'), 500);
      }
    };

    /* ── Start ───────────────────────────────────────────────────────────── */
    async function start() {
      const boot = $('pm-boot');
      let s;
      try {
        s = await req('GET', base());
      } catch (e) {
        if (isGone(e)) { handleGone(); return; }
        clear(boot).appendChild(h('div', {class: 'pm-empty', role: 'alert'}, e.message,
          h('div', null, h('button', {type: 'button', class: 'btn btn-primary', text: 'Retry', onclick: () => {
            clear(boot).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
            start();
          }}))));
        return;
      }
      setState(s);
      started = true;
      boot.remove();
      afterState();
      const q = new URLSearchParams(window.location.search), params = {};
      LINK_PARAMS.forEach(k => { const v = q.get(k); if (v && /^\d{1,9}$/.test(v)) params[k] = +v; });
      PM.setTab(q.get('tab') || 'overview', params);
      PM.emit('state');
      readyResolve();
      startPoll();
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
  }

  if (PAGE === 'index') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initIndex);
    else initIndex();
  } else if (PAGE === 'project') {
    initProject();
  }
})();
