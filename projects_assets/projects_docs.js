/* ═══════════════════════════════════════════════════════════════════════════
   Projects module — Budget, Files and Notes tabs.
   Served ONLY by the gated route /projects/assets/projects_docs.js (never
   static/). Built against window.PM exactly as documented at the top of
   projects.js; nothing else of that file is used.

   What lives here
     PM.registerTab('budget')   lines by category, sources, history, the
                                on-demand "From linked shows" card, the
                                "Crew labor" card (the budget payload's
                                `crew` block — server totals, $ only when
                                sent), the
                                Invoice / quote dialog (preview + PDF),
                                the "Budget summary" card (3.76.0: overall
                                budget + per-category budgets, inline edit,
                                409 base checks → Load theirs / Keep mine,
                                limit history) and each line's WORKSHEET
                                dialog (qty × units × rate rows; optional
                                "use the total as the estimate")
     PM.registerTab('files')    list by folder, upload (button + drop),
                                versions, archive / restore / purge
     PM.registerTab('notes')    list (meeting notes chipped "Meeting · date")
                                + one PM.noteEditor
     PM.noteEditor({...})       THE rich-text note editor (3.75.0): autosave,
                                the 409 flow, versions, PDF / Word export,
                                "Make task" line markers — also embedded in
                                a meeting's view (contract above the Notes tab)
     the file preview DRAWER    shared by Files and the Budget's sources;
                                it also holds the file's comment thread
                                (PM.makeThread({fileId}) — the Files tab's
                                rows show its count)

   Rules kept throughout
   - DOM is built with createElement / textContent. The ONE exception is a
     note's body_html, which the server sanitizes on the way in AND out
     (project_docs.sanitize_note_html). What the editor sends is rebuilt
     from an allow-list here first (cleanInto) — the server stays the
     authority. A file's text (it may be "<script>…") is only ever
     textContent.
   - Nothing of a project goes into a URL path or the console: ids only.
   - No write control is drawn — and every write handler returns at once —
     unless PM.can allows it (view-only members, read-only accounts and
     archived projects have PM.can.edit = false; the Budget needs
     PM.can.budget too).
   - On PM 'state' a tab refetches its own data only while it is the visible
     tab and no dialog is open (PM.dialogOpen()); an open note's text is
     NEVER replaced while it has focus or unsaved changes (the 409 flow
     covers a real conflict).
   ═══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const PM = window.PM;
  if (!PM || typeof PM.registerTab !== 'function' || !document.getElementById('pm-pane-files')) return;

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
                 k === 'name' || k === 'target' || k === 'rel' || k === 'multiple' || k === 'colSpan' || k === 'src' ||
                 k === 'alt') n[k] = v;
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
  const clear = PM.clear;
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
  const say = e => PM.toast((e && e.message) || 'Something went wrong.', true);
  const isPhone = () => document.documentElement.classList.contains('mobile-view');
  const canBudgetEdit = () => !!(PM.can.edit && PM.can.budget);

  function busy(btn, promise) {
    if (btn) btn.disabled = true;
    const done = () => { if (btn && btn.isConnected) btn.disabled = false; };
    promise.then(done, done);
    return promise;
  }
  let fieldSeq = 0;
  function field(label, control, opts) {
    opts = opts || {};
    if (!control.id) control.id = 'pm-df-' + (++fieldSeq);
    return h('div', {class: 'field-group' + (opts.required ? ' required' : '')},
             h('label', {class: 'field-label', htmlFor: control.id, text: label}), control,
             opts.hint ? h('p', {class: 'pm-note', text: opts.hint}) : null);
  }
  function select(options, value, props) {
    const s = h('select', Object.assign({class: 'field-input'}, props || {}));
    options.forEach(o => {
      if (o.group) {
        const g = h('optgroup', {label: o.group});
        o.items.forEach(i => g.appendChild(h('option', {value: String(i.value), text: i.label})));
        s.appendChild(g);
      } else s.appendChild(h('option', {value: String(o.value), text: o.label}));
    });
    s.value = value == null ? '' : String(value);
    return s;
  }
  // A server timestamp → "Nov 14, 3:05 PM" in the browser's zone.
  function fmtWhen(ts) {
    const d = typeof parseServerTime === 'function' ? parseServerTime(ts) : null;
    if (!d) return '';
    let hr = d.getHours();
    const ap = hr >= 12 ? 'PM' : 'AM';
    hr = hr % 12 || 12;
    return PM.fmtDate(window.localIsoDate(d)) + ', ' + hr + ':' + String(d.getMinutes()).padStart(2, '0') + ' ' + ap;
  }
  function fmtSize(n) {
    n = +n || 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
    return (n / 1048576).toFixed(n < 10485760 ? 1 : 0) + ' MB';
  }
  const byWhen = (name, ts) => [name, fmtWhen(ts)].filter(Boolean).join(' · ');

  // Re-render `box` with `fn`, keeping keyboard focus on the "same" control
  // (matched by data-fk): a poll must not throw a keyboard user to <body>.
  function keepFocus(box, fn) {
    const a = document.activeElement;
    const key = (a && box.contains(a) && a.dataset) ? a.dataset.fk : null;
    fn();
    if (key) {
      const again = Array.from(box.querySelectorAll('[data-fk]')).find(n => n.dataset.fk === key);
      if (again) again.focus({preventScroll: true});
    }
  }

  // The app's action menu (window.ToolsMenu), built as DOM. Items come from
  // the provider registered under `provider` when the menu OPENS.
  function menu(provider, data, title) {
    title = title || 'Actions';
    return h('div', {class: 'tools-menu', data: Object.assign({tools: provider}, data || {})},
      h('button', {type: 'button', class: 'btn btn-sm btn-ghost tools-menu-btn pm-d-more', title, 'aria-label': title,
                   'aria-haspopup': 'menu', 'aria-expanded': 'false', data: {fk: provider + ':' + JSON.stringify(data || {})}},
        h('span', {class: 'tools-menu-label', text: '⋯'}), h('span', {class: 'tools-menu-busy', hidden: true})),
      h('div', {class: 'tools-menu-panel', role: 'menu', 'aria-label': title, hidden: true}));
  }
  const regMenu = (name, fn) => { if (window.ToolsMenu) window.ToolsMenu.register(name, fn); };

  // After one of MY writes. `counts` = the write changed what the tab strip
  // counts (a file / note added or removed): take the whole bundle again.
  // Otherwise adopt the rev so the poll does not refetch for my own change.
  let ownWrite = false;
  function wrote(resp, counts) {
    if (counts) return PM.reload().catch(() => {});
    if (resp && typeof resp.rev === 'number') {
      ownWrite = true;
      try { PM.applyWrite({rev: resp.rev, unchanged: resp.unchanged}); } finally { ownWrite = false; }
    }
    return Promise.resolve();
  }

  // A tab's answer to PM 'state'. Nothing is redrawn under an open dialog or
  // drawer (the button that opened it must still be there to take the focus
  // back) or under an open action menu: `fn` runs now, or once — however
  // many 'state' events arrived — as soon as they are closed.
  // fn(own): own = the event came from this file's own write (no refetch).
  function onState(fn) {
    let waiting = false;
    const blocked = () => !!((window.ToolsMenu && window.ToolsMenu.isOpen()) || PM.dialogOpen());
    const tick = () => {
      if (blocked()) { setTimeout(tick, 700); return; }
      waiting = false;
      fn(false);
    };
    PM.on('state', () => {
      if (waiting) return;
      if (!blocked()) { fn(ownWrite); return; }
      waiting = true;
      setTimeout(tick, 700);
    });
  }

  const fileUrl = (fid, vid, what) => '/projects/' + PM.pid + '/files/' + (+fid) + '/v/' + (+vid) + '/' + what;
  const httpUrl = v => (typeof v === 'string' && /^https?:\/\/[^\s<>"'\\`]+$/i.test(v)) ? v : '';

  const KINDS = {
    pdf:    {tile: 'PDF',  label: 'PDF document'},
    image:  {tile: 'IMG',  label: 'Image'},
    office: {tile: 'DOC',  label: 'Office document'},
    email:  {tile: 'MAIL', label: 'E-mail'},
    text:   {tile: 'TXT',  label: 'Text file'},
    other:  {tile: 'FILE', label: 'File'},
  };
  function kindTile(kind) {
    const k = KINDS[kind] ? kind : 'other';
    return h('span', {class: 'pm-f-kind pm-f-kind-' + k, role: 'img', 'aria-label': KINDS[k].label, title: KINDS[k].label,
                      text: KINDS[k].tile});
  }

  // A deliverable task's assignee may upload files / new versions to THAT
  // task even as a viewer (3.78.0; the server's _upload_ctx is the rule).
  function mineTask(tid) {
    const t = tid != null && PM.taskById(+tid);
    return !!(t && PM.assignees(t).indexOf(PM.me.id) >= 0 && !PM.me.readonly && !PM.me.archived);
  }
  const canAddVersion = f => !f.archived && (PM.can.edit || mineTask(f.task_id));

  /* ── Compare two versions' text (3.78.0) ─────────────────────────────── */
  // The server diffs the extracted TEXT paragraph by paragraph; formatting
  // and layout changes are not seen (said in the dialog).
  function compareDialog(fid, versions, title) {
    const vs = versions.slice().sort((a, b) => a.version - b.version);
    if (vs.length < 2) return;
    const d = PM.dialog({title: 'Compare versions — ' + title, wide: true, noDirtyGuard: true});
    const opt = x => ({value: x.id, label: 'Version ' + x.version + ' — ' + byWhen(x.uploaded_by, x.at)});
    const a = select(vs.map(opt), vs[vs.length - 2].id, {'aria-label': 'Older version'});
    const b = select(vs.map(opt), vs[vs.length - 1].id, {'aria-label': 'Newer version'});
    const out = h('div', {class: 'pm-cmp', 'aria-live': 'polite'});
    let seq = 0;
    function run() {
      const my = ++seq;
      if (a.value === b.value) { clear(out).appendChild(h('p', {class: 'pm-note', text: 'Pick two different versions.'})); return; }
      clear(out).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Comparing…'}));
      PM.api('GET', '/files/' + (+fid) + '/compare?a=' + (+a.value) + '&b=' + (+b.value)).then(j => {
        if (my !== seq) return;
        clear(out);
        if (!j.available) { out.appendChild(h('p', {class: 'pm-banner pm-banner-warn', text: j.reason || 'These versions can’t be compared.'})); return; }
        const sum = j.same ? 'No text changes between version ' + j.a.version + ' and version ' + j.b.version + '.'
          : [j.changed ? plural(j.changed, 'paragraph') + ' changed' : '', j.added ? plural(j.added, 'paragraph') + ' added' : '',
             j.removed ? plural(j.removed, 'paragraph') + ' removed' : ''].filter(Boolean).join(' · ');
        out.appendChild(h('p', {class: 'pm-cmp-sum'}, h('strong', {text: 'Version ' + j.a.version + ' → ' + j.b.version + ': '}), sum));
        if (j.truncated) out.appendChild(h('p', {class: 'pm-note', text: 'These files are long: only the first part of each was compared.'}));
        const box = h('div', {class: 'pm-cmp-body'});
        (j.blocks || []).forEach(bk => {
          if (bk.t === 'eq' && bk.skipped) { box.appendChild(h('div', {class: 'pm-cmp-skip', text: '⋯ ' + plural(bk.skipped, 'unchanged paragraph') + ' ⋯'})); return; }
          if (bk.t === 'chg') {
            const p = h('div', {class: 'pm-cmp-line pm-cmp-chg'});
            (bk.words || []).forEach(w => {
              p.appendChild(w[0] === '+' ? h('ins', {text: w[1]}) : w[0] === '-' ? h('del', {text: w[1]}) : document.createTextNode(w[1]));
            });
            box.appendChild(p);
            return;
          }
          const cls = bk.t === 'add' ? 'pm-cmp-add' : bk.t === 'del' ? 'pm-cmp-del' : 'pm-cmp-eq';
          const mark = bk.t === 'add' ? '+ ' : bk.t === 'del' ? '− ' : '';
          (bk.lines || []).forEach(ln => box.appendChild(h('div', {class: 'pm-cmp-line ' + cls}, mark ? h('span', {class: 'pm-cmp-mark', 'aria-hidden': 'true', text: mark}) : null, ln)));
        });
        out.appendChild(box);
      }, e => { if (my === seq) clear(out).appendChild(h('p', {class: 'pm-note', role: 'alert', text: e.message})); });
    }
    a.addEventListener('change', run);
    b.addEventListener('change', run);
    d.body.append(
      h('div', {class: 'form-row cols-2'}, field('From', a), field('To', b)),
      h('p', {class: 'pm-note', text: 'Compares the words in each version (Word, PDF, text and e-mail files). Formatting, images and layout changes are not shown — open each version to see those.'}),
      out);
    d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
    run();
    return d;
  }

  /* ── A task's files (3.78.0): the Deliverable panel of the task dialog ── */
  // PM.taskFilesPanel({taskId, onChange}) → {el, refresh()}. Lists the live
  // files attached to the task (GET /files filtered by task_id), opens one
  // in the drawer, uploads new files to the task for editors and the
  // task's assignees.
  PM.taskFilesPanel = function (opts) {
    const tid = +opts.taskId;
    const el = h('div', {class: 'pm-tf'});
    const list = h('div', {class: 'pm-list'});
    const picker = h('input', {type: 'file', multiple: true, hidden: true, 'aria-hidden': 'true', tabIndex: -1});
    const status = h('div', {class: 'pm-tf-status', 'aria-live': 'polite'});
    let seq = 0, alive = true;
    const canUpload = () => !PM.me.archived && (PM.can.edit || mineTask(tid));
    const up = h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Upload file…', onclick: () => { if (canUpload()) picker.click(); }});
    picker.addEventListener('change', () => {
      const files = Array.from(picker.files || []);
      picker.value = '';
      if (!files.length || !canUpload()) return;
      (async () => {
        for (const f of files) {
          status.textContent = 'Uploading ' + f.name + '…';
          const fd = new FormData();
          fd.append('file', f);
          fd.append('task_id', String(tid));
          try {
            await uploadOne(fd, p => { status.textContent = 'Uploading ' + f.name + '… ' + Math.round(p * 100) + '%'; });
          } catch (e) { say(e); }
        }
        status.textContent = '';
        await wrote(null, true);
        if (filesChanged) filesChanged();
        refresh();
        if (opts.onChange) opts.onChange();
      })();
    });
    function refresh() {
      const my = ++seq;
      up.hidden = !canUpload();
      return PM.api('GET', '/files').then(j => {
        if (!alive || my !== seq) return;
        const mine = (j.files || []).filter(f => f.task_id === tid);
        clear(list);
        if (!mine.length) list.appendChild(h('p', {class: 'pm-empty', text: 'No files on this task yet.' + (canUpload() ? ' Upload a draft any time to show progress.' : '')}));
        mine.forEach(f => {
          const c = f.current || {};
          list.appendChild(h('div', {class: 'pm-row pm-tf-row'},
            kindTile(c.kind),
            h('button', {type: 'button', class: 'pm-row-main pm-tf-open', onclick: () => openFile(f.id, {onClose: refresh})},
              h('span', {class: 'pm-row-title', text: f.title}),
              h('span', {class: 'pm-row-sub', style: 'display:block',
                         text: ['version ' + (c.version || 1) + (f.versions > 1 ? ' of ' + f.versions : ''), byWhen(c.uploaded_by, c.at)].filter(Boolean).join(' · ')})),
            f.versions > 1 ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Compare…',
              onclick: () => PM.api('GET', '/files/' + f.id).then(det => compareDialog(f.id, det.versions, f.title), say)}) : null));
        });
      }, e => { if (alive && my === seq) clear(list).appendChild(h('p', {class: 'pm-note', text: e.message})); });
    }
    el.append(h('div', {class: 'pm-tf-head'}, h('span', {class: 'pm-section-label', text: 'Files'}), up), status, list, picker);
    refresh();
    return {el, refresh, stop() { alive = false; }};
  };
  PM.openFile = (fid, opts) => openFile(fid, opts);

  // Folder names seen in the Files list — the datalist of "Rename / move".
  let knownFolders = [];
  let filesChanged = null;        // set by the Files tab: refresh its list
  let budgetChanged = null;       // set by the Budget tab: refresh its lines
  let fileCounted = null;         // set by the Files tab: one row's comment count moved

  /* ═══ The file preview drawer (Files tab + Budget sources) ══════════════ */

  // Budget line descriptions for "Used by budget line …" (people with budget
  // rights only; fetched when a drawer needs them).
  function lineNames(ids) {
    if (!PM.can.budget || !ids || !ids.length) return Promise.resolve({});
    return PM.api('GET', '/budget').then(j => {
      const m = {};
      (j.lines || []).forEach(l => { m[l.id] = l.description || l.category || 'Budget line'; });
      return m;
    }, () => ({}));
  }

  // pdf.js into `box`: one placeholder per page, each rendered when it
  // scrolls into view. Returns a function that stops everything.
  // `src` is {url} (a stored PDF) or {data} (a converted preview's bytes).
  function showPdf(box, src, scroller, onFail) {
    let dead = false, task = null, io = null;
    const note = h('p', {class: 'pm-fd-wait', role: 'status', text: 'Loading the pages…'});
    box.appendChild(note);
    (async function () {
      const lib = await window._ensurePdfJs();
      if (dead) return;
      // isEvalSupported:false closes CVE-2024-4367 in the bundled pdf.js 3.x.
      task = lib.getDocument(Object.assign({isEvalSupported: false}, src));
      const pdf = await task.promise;
      if (dead) return;
      const first = await pdf.getPage(1);
      if (dead) return;
      const base = first.getViewport({scale: 1});
      const width = Math.max(240, Math.min(box.clientWidth || 600, 1100));
      const scale = width / base.width;
      note.remove();
      const pages = h('div', {class: 'pm-fd-pages'});
      box.appendChild(pages);
      const done = new Set();
      async function paint(holder) {
        const n = +holder.dataset.page;
        if (done.has(n) || dead) return;
        done.add(n);
        try {
          const page = n === 1 ? first : await pdf.getPage(n);
          if (dead) return;
          const vp = page.getViewport({scale});
          const ratio = Math.min(window.devicePixelRatio || 1, 2);
          const canvas = h('canvas', {'aria-hidden': 'true'});
          canvas.width = Math.floor(vp.width * ratio);
          canvas.height = Math.floor(vp.height * ratio);
          holder.style.height = Math.floor(vp.height) + 'px';
          holder.textContent = '';
          holder.appendChild(canvas);
          await page.render({canvasContext: canvas.getContext('2d'), viewport: vp,
                             transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : null}).promise;
        } catch (e) {
          if (!dead) holder.textContent = 'This page could not be drawn.';
        }
      }
      io = new IntersectionObserver(entries => {
        entries.forEach(en => { if (en.isIntersecting) { io.unobserve(en.target); paint(en.target); } });
      }, {root: scroller || null, rootMargin: '600px 0px'});
      for (let n = 1; n <= pdf.numPages; n++) {
        const holder = h('div', {class: 'pm-fd-page', data: {page: n}, role: 'img', 'aria-label': 'Page ' + n + ' of ' + pdf.numPages,
                                 text: 'Page ' + n});
        holder.style.width = Math.floor(base.width * scale) + 'px';
        holder.style.height = Math.floor(base.height * scale) + 'px';
        pages.appendChild(holder);
        io.observe(holder);
      }
      if (pdf.numPages > 1) pages.appendChild(h('p', {class: 'pm-note', text: plural(pdf.numPages, 'page')}));
    })().catch(() => {
      if (dead) return;
      note.remove();
      if (onFail) onFail();
    });
    return function stop() {
      dead = true;
      if (io) io.disconnect();
      if (task && task.destroy) { try { task.destroy(); } catch (e) { /* already gone */ } }
    };
  }

  function renameDialog(file, after) {
    if (!PM.can.edit) return;
    const d = PM.dialog({title: 'Rename / move'});
    const title = h('input', {type: 'text', class: 'field-input', maxLength: 200, autocomplete: 'off', value: file.title || ''});
    const listId = 'pm-folders-' + (++fieldSeq);
    const folder = h('input', {type: 'text', class: 'field-input', maxLength: 120, autocomplete: 'off', value: file.folder || '',
                               placeholder: 'No folder', list: listId});
    const dl = h('datalist', {id: listId}, knownFolders.map(f => h('option', {value: f})));
    const bo = h('input', {type: 'checkbox', checked: !!file.budget_only});
    d.body.append(field('Name', title, {required: true}),
                  field('Folder', folder, {hint: 'Type a new name to make a folder; leave it empty for none.'}), dl);
    if (PM.can.budget) {
      d.body.append(h('label', {class: 'pm-check'}, bo, 'Budget only'),
                    h('p', {class: 'pm-note', text: 'A budget-only file is visible only to people who can see the budget.'}));
    }
    const save = h('button', {type: 'button', class: 'btn btn-primary', text: 'Save'});
    const go = () => {
      const ch = {};
      const t = title.value.trim(), f = folder.value.trim();
      if (!t) { PM.toast('Give the file a name.', true); title.focus(); return; }
      if (t !== (file.title || '')) ch.title = t;
      if (f !== (file.folder || '')) ch.folder = f;
      if (PM.can.budget && bo.checked !== !!file.budget_only) ch.budget_only = bo.checked;
      if (!Object.keys(ch).length) { d.close(); return; }
      busy(save, PM.api('PUT', '/files/' + file.id, ch)).then(resp => {
        d.close();
        PM.toast('✓ Saved');
        wrote(resp);
        if (after) after(resp.file);
      }, say);
    };
    save.addEventListener('click', go);
    [title, folder].forEach(i => i.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } }));
    d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
  }

  function archiveFile(file) {
    if (!PM.can.edit) return Promise.resolve(false);
    return PM.confirm('Archive “' + file.title + '”? It leaves the list; an editor can restore it from Archived.', 'Archive').then(ok => {
      if (!ok) return false;
      return PM.api('DELETE', '/files/' + file.id).then(resp => { PM.toast('✓ Archived'); return wrote(resp, true).then(() => true); },
                                                       e => { say(e); return false; });
    });
  }
  function restoreFile(file) {
    if (!PM.can.edit) return Promise.resolve(false);
    return PM.api('POST', '/files/' + file.id + '/restore').then(resp => { PM.toast('✓ Restored'); return wrote(resp, true).then(() => true); },
                                                                 e => { say(e); return false; });
  }
  function purgeFile(file) {
    if (!PM.can.manage) return Promise.resolve(false);
    return PM.confirm('Delete “' + file.title + '”, all its versions and its comments for good? It cannot be restored.',
                      'Delete forever').then(ok => {
      if (!ok) return false;
      return PM.api('POST', '/files/' + file.id + '/purge').then(resp => { PM.toast('✓ Deleted for good'); return wrote(resp, true).then(() => true); },
                                                                 e => { say(e); return false; });
    });
  }
  // One upload with its message spelled out (the server's size-limit text;
  // a proxy's bare 413 has no JSON body).
  function uploadOne(fd, onProgress) {
    return PM.upload('/files', fd, onProgress).catch(e => {
      if (e && e.status === 0 && e.http === 413) e.message = 'File too large for this server.';
      else if (e && e.status === -1) e.message = 'The upload did not finish — check your connection (or the file is too large).';
      throw e;
    });
  }

  // An open drawer is never rebuilt on 'state' (rule b) — but its "Already a
  // contact" follows the contact that was just added from it.
  const drawers = new Set();
  PM.on('state', () => {
    drawers.forEach(fn => { try { fn(); } catch (e) { /* the drawer still works */ } });
  });

  // opts: {version?: id (a budget source's pinned version),
  //        comment?: id (a deep link into this file's thread)}
  function openFile(fid, opts) {
    opts = opts || {};
    fid = +fid;
    let alive = true, det = null, seq = 0, autoTried = false, timer = null, stopPdf = null, changed = false;
    let contactSlot = null, thread = null, commented = false, hasComposer = null;
    const d = PM.dialog({title: 'File', drawer: true, noDirtyGuard: true, askClose: () => askClose(), onClose: () => {
      alive = false;
      clearTimeout(timer);
      if (stopPdf) stopPdf();
      drawers.delete(syncContact);
      if ((changed || commented) && filesChanged) filesChanged();
      if (changed && budgetChanged) budgetChanged();
      if (opts.onClose) { try { opts.onClose(); } catch (e) { /* the caller's own trouble */ } }
    }});
    d.el.classList.add('pm-fd');
    const head = h('div', {class: 'pm-fd-head'});
    const notices = h('div', {class: 'pm-fd-notices'});
    const view = h('div', {class: 'pm-fd-view'});
    const extra = h('div', {class: 'pm-fd-extra'});
    // The thread is NOT part of draw()'s rebuild: a version switch or an
    // extraction poll would throw away what is being typed. It is built
    // once, on the first draw, in its own .pm-fd-extra section (the same
    // separated block the Versions list uses).
    const comments = h('div', {class: 'pm-fd-extra'});
    const composerSlot = h('div');
    d.body.append(head, notices, view, extra, comments);
    view.appendChild(h('p', {class: 'pm-fd-wait', role: 'status', text: 'Loading…'}));
    const picker = h('input', {type: 'file', hidden: true, 'aria-hidden': 'true', tabIndex: -1});
    d.body.appendChild(picker);
    picker.addEventListener('change', () => {
      const f = picker.files && picker.files[0];
      picker.value = '';
      if (f) newVersion(f);
    });
    drawers.add(syncContact);

    function syncContact() {
      if (!alive || !contactSlot || !det || !det.email) return;
      drawContact();
    }

    // ×, Esc, a backdrop press, Close: a comment typed but not posted is
    // never dropped silently. Nothing else in the drawer is unsaved input.
    function askClose() {
      if (!thread || !thread.hasDraft()) return Promise.resolve(true);
      return PM.choose('Your comment hasn’t been posted yet.',
        [{label: 'Keep editing', value: null}, {label: 'Discard', value: 'discard', kind: 'danger'},
         {label: 'Post comment', value: 'post', kind: 'primary'}]).then(v => {
        if (v === 'discard') return true;
        if (v !== 'post') return false;
        return thread.postDraft();
      });
    }

    function drawComments(f) {
      if (!thread) {
        thread = PM.makeThread({fileId: fid, focusComment: opts.comment || null,
          // The bundle carries no files, so this row's count is ours to keep.
          onCount: n => { commented = true; if (fileCounted) fileCounted(fid, n); }});
        comments.append(h('span', {class: 'pm-section-label', text: 'Comments'}), thread.el, composerSlot);
        thread.load();
      }
      // An archived file keeps the comments it has, but the server refuses a
      // new one: the box must not be there to fail on Post. (hasComposer is
      // null the first time through, so the slot is always filled once.)
      const live = !f.archived;
      if (live === hasComposer) return;
      hasComposer = live;
      // Someone who may not comment at all keeps the composer's own reason
      // (read-only account, archived project): the file's archive is not
      // what is stopping them, and restoring it would not help.
      clear(composerSlot).appendChild((live || !PM.can.comment) ? thread.composer
        : h('p', {class: 'pm-note', text: 'This file is archived — restore it to add a comment.'}));
    }

    async function load(vid) {
      const my = ++seq;
      clearTimeout(timer);
      let j;
      try {
        j = await PM.api('GET', '/files/' + fid + (vid ? '?version=' + (+vid) : ''));
      } catch (e) {
        if (!alive || my !== seq) return;
        if (!det) {
          d.close();
          PM.toast(e.status === 404 ? 'That item no longer exists.' : e.message, true);
        } else say(e);
        return;
      }
      if (!alive || my !== seq) return;
      det = j;
      draw();
    }

    const cur = () => det.versions.find(v => v.id === det.version_id) || det.versions[0];

    function draw() {
      const f = det.file, v = cur();
      d.setTitle(f.title);
      const isCurrent = det.version_id === f.current_version_id;
      const editable = PM.can.edit && !f.archived;

      clear(head);
      head.appendChild(h('div', {class: 'pm-fd-meta'}, kindTile(v.kind),
        h('div', {class: 'pm-fd-meta-main'},
          h('div', {class: 'pm-fd-name', text: v.filename}),
          h('div', {class: 'pm-row-sub', text: [fmtSize(v.size), 'version ' + v.version, byWhen(v.uploaded_by, v.at)].filter(Boolean).join(' · ')})),
        f.budget_only ? h('span', {class: 'pm-badge pm-badge-warn', text: 'Budget only', title: 'Visible only to people who can see the budget'}) : null,
        f.archived ? h('span', {class: 'pm-badge pm-badge-muted', text: 'Archived'}) : null));
      if (det.versions.length > 1) {
        const sel = select(det.versions.map(x => ({value: x.id,
          label: 'Version ' + x.version + (x.id === f.current_version_id ? ' (current)' : '') + ' — ' + byWhen(x.uploaded_by, x.at)})),
          det.version_id, {'aria-label': 'Version shown', class: 'field-input pm-fd-vsel'});
        sel.addEventListener('change', () => { autoTried = false; load(+sel.value); });
        head.appendChild(sel);
      }

      clear(notices);
      if (!isCurrent) {
        notices.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'status'},
          h('span', null, h('strong', {text: 'A newer version exists.'}), ' You are looking at version ' + v.version + '.'),
          h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Open the current version',
                       onclick: () => { autoTried = false; load(f.current_version_id); }})));
      }
      const ft = f.task_id != null ? PM.taskById(f.task_id) : null;
      if (ft) {
        notices.appendChild(h('div', {class: 'pm-fd-used'}, h('span', {class: 'pm-section-label', text: 'Delivered on task'}),
          h('span', {class: 'pm-chips'}, h('button', {type: 'button', class: 'pm-chip', text: ft.title,
            onclick: () => d.ask().then(ok => { if (ok) PM.openTask(ft.id); })}))));
      }
      const used = f.used_by_lines || [];
      if (used.length) {
        const row = h('div', {class: 'pm-fd-used'}, h('span', {class: 'pm-section-label', text: 'Used by budget line'}));
        const chips = h('span', {class: 'pm-chips'});
        used.forEach(id => chips.appendChild(h('button', {type: 'button', class: 'pm-chip', data: {line: id}, text: 'Line…',
          onclick: () => { d.close(); PM.setTab('budget', {line: id}); }})));
        row.appendChild(chips);
        notices.appendChild(row);
        lineNames(used).then(m => {
          if (!alive) return;
          Array.from(chips.children).forEach(b => { b.textContent = m[+b.dataset.line] || 'Budget line'; });
        });
      }

      drawView(v);

      clear(extra);
      if (det.versions.length > 1) {
        const list = h('div', {class: 'pm-list'});
        det.versions.forEach(x => {
          list.appendChild(h('div', {class: 'pm-row pm-fd-vrow'},
            h('span', {class: 'pm-row-main'},
              h('span', {class: 'pm-row-title', text: 'Version ' + x.version + (x.id === f.current_version_id ? ' (current)' : '')}),
              h('span', {class: 'pm-row-sub', style: 'display:block', text: [x.filename, fmtSize(x.size), byWhen(x.uploaded_by, x.at)].filter(Boolean).join(' · ')})),
            x.id === det.version_id ? h('span', {class: 'pm-badge', text: 'Shown'})
              : h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'View', onclick: () => { autoTried = false; load(x.id); }}),
            h('a', {class: 'btn btn-xs btn-ghost no-prefetch', href: fileUrl(fid, x.id, 'download'), text: 'Download',
                    'aria-label': 'Download version ' + x.version})));
        });
        extra.append(h('div', {class: 'pm-tf-head'}, h('span', {class: 'pm-section-label', text: 'Versions (' + det.versions.length + ')'}),
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Compare versions…',
                       onclick: () => compareDialog(fid, det.versions, f.title)})), list);
      }

      drawComments(f);

      clear(d.footer);
      const left = h('div', {class: 'pm-foot-left'});
      if (f.archived) {
        if (PM.can.edit) left.appendChild(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Restore',
          onclick: e => busy(e.currentTarget, restoreFile(f)).then(ok => { if (ok) { changed = true; load(); } })}));
        if (PM.can.manage) left.appendChild(h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Delete forever',
          onclick: () => purgeFile(f).then(ok => { if (ok) { changed = true; d.close(); } })}));
      } else if (editable) {
        left.appendChild(h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Archive',
          onclick: () => archiveFile(f).then(ok => { if (ok) { changed = true; d.close(); } })}));
      }
      if (left.firstChild) d.footer.appendChild(left);
      if (editable) {
        d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Rename / move…',
                                     onclick: () => renameDialog(f, () => { changed = true; load(det.version_id); })}));
      }
      if (canAddVersion(f)) {
        d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Upload new version', onclick: () => picker.click()}));
      }
      d.footer.append(
        h('a', {class: 'btn btn-ghost no-prefetch', href: fileUrl(fid, v.id, 'download'), text: 'Download'}),
        // ask(), not close(): an unposted comment is asked about here too.
        h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.ask()}));
    }

    function newVersion(file) {
      if (!det || !canAddVersion(det.file)) return;
      const fd = new FormData();
      fd.append('file', file);
      fd.append('file_id', String(fid));
      const bar = h('div', {class: 'pm-banner', role: 'status'}, h('span', {text: 'Uploading the new version…'}));
      notices.prepend(bar);
      uploadOne(fd, p => { bar.firstChild.textContent = 'Uploading the new version… ' + Math.round(p * 100) + '%'; }).then(resp => {
        changed = true;
        autoTried = false;
        PM.toast('✓ Version ' + ((resp.file.current && resp.file.current.version) || '') + ' uploaded');
        wrote(resp, true);
        if (alive) load();
      }, e => { bar.remove(); say(e); });
    }

    // "Reading the file…" → one automatic look after 3 s → "Try again".
    // `quiet` = the preview does not depend on the text (a PDF, an office
    // file, an image): only this status line is refreshed, the pages stay.
    function reading(v, box, quiet) {
      const st = det.extract_status;
      if (st !== '' && st !== 'error') return false;
      const row = h('div', {class: quiet ? 'pm-fd-status' : 'pm-fd-wait', role: 'status'});
      const again = () => {
        if (!alive) return;
        if (!quiet) { load(det.version_id); return; }
        const my = seq;
        PM.api('GET', '/files/' + fid + '?version=' + (+v.id)).then(j => {
          if (!alive || my !== seq || !row.isConnected) return;
          det.extract_status = j.extract_status;
          det.text = j.text;
          det.text_more = j.text_more;
          const next = document.createDocumentFragment();
          reading(v, next, true);                 // the next line, or nothing once it is read
          row.replaceWith(next);
        }, () => {});
      };
      if (st === '' && !autoTried) {
        row.appendChild(h('span', {text: quiet ? 'Reading the file’s text for search…' : 'Reading the file…'}));
        autoTried = true;
        timer = setTimeout(again, 3000);
      } else {
        row.appendChild(h('span', {text: st === 'error'
          ? (quiet ? 'The text of this file could not be read, so search will not find it.' : 'The text of this file could not be read.')
          : (quiet ? 'Still reading this file’s text.' : 'Still reading this file.')}));
        row.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Try again', onclick: e => {
          const btn = e.currentTarget;
          // Only editors may re-queue; everyone may look again.
          const ask = (PM.can.edit && !det.file.archived)
            ? PM.api('POST', '/files/' + fid + '/v/' + v.id + '/reextract').then(r => { wrote(r); return r; })
            : Promise.resolve(null);
          busy(btn, ask).then(() => {
            if (!alive) return;
            clear(row).appendChild(h('span', {text: quiet ? 'Reading the file’s text for search…' : 'Reading the file…'}));
            timer = setTimeout(again, 3000);
          }, say);
        }}));
      }
      box.appendChild(row);
      return true;
    }

    function noPreview(box, v, text) {
      box.appendChild(h('div', {class: 'pm-fd-none'},
        h('p', {text: text || 'No preview for this kind of file.'}),
        h('a', {class: 'btn btn-primary btn-sm no-prefetch', href: fileUrl(fid, v.id, 'download'), text: 'Download'})));
    }
    function textBlock(box, label) {
      if (!det.text) return;
      if (label) box.appendChild(h('span', {class: 'pm-section-label', text: label}));
      // textContent ONLY: a file's text may hold markup characters.
      box.appendChild(h('pre', {class: 'pm-fd-text', tabIndex: 0, text: det.text}));
      if (det.text_more) box.appendChild(h('p', {class: 'pm-note', text: 'This is the first part — download the file for the rest.'}));
    }

    function drawView(v) {
      if (stopPdf) { stopPdf(); stopPdf = null; }
      contactSlot = null;
      clear(view);
      const kind = v.kind;
      if (det.email) { drawMail(v); return; }
      if (kind === 'email') {
        if (reading(v, view)) return;
        noPreview(view, v, 'This Outlook message can’t be previewed here. Download it to open it in your mail program.');
        return;
      }
      if (kind === 'pdf') {
        stopPdf = showPdf(view, {url: fileUrl(fid, v.id, 'download') + '?inline=1'}, d.body,
                          () => noPreview(view, v, 'This PDF could not be shown here.'));
        reading(v, view, true);
        return;
      }
      if (kind === 'office') {
        const wait = h('p', {class: 'pm-fd-wait', role: 'status', text: 'Preparing preview… this can take a little while the first time.'});
        view.appendChild(wait);
        const my = seq;
        // Ask first (a JSON 404 = no preview) so pdf.js only ever gets a PDF.
        // 503 = someone else's preview of this file (or the server's
        // converter) is busy right now: wait and ask again, a few times.
        const ask = tries => fetch(fileUrl(fid, v.id, 'preview.pdf'), {method: 'GET', credentials: 'same-origin', cache: 'no-store',
                                                   headers: {'X-Requested-With': 'XMLHttpRequest'}})
          .then(r => {
            if (r.status === 503 && tries > 0 && alive && my === seq) {
              return new Promise(res => setTimeout(res, 4000)).then(() => (alive && my === seq) ? ask(tries - 1) : null);
            }
            return (r.ok && (r.headers.get('Content-Type') || '').indexOf('application/pdf') === 0) ? r.arrayBuffer() : null;
          }, () => null);
        ask(25)
          .then(buf => {
            if (!alive || my !== seq) return;
            wait.remove();
            if (!buf) {
              noPreview(view, v, 'No preview is available for this file.');
              textBlock(view, 'Text in this file');
              return;
            }
            stopPdf = showPdf(view, {data: new Uint8Array(buf)}, d.body,
                              () => noPreview(view, v, 'No preview is available for this file.'));
          });
        reading(v, view, true);
        return;
      }
      if (kind === 'image') {
        const img = h('img', {class: 'pm-fd-img', alt: det.file.title, src: fileUrl(fid, v.id, 'download') + '?inline=1'});
        img.addEventListener('error', () => { img.remove(); noPreview(view, v, 'This image can’t be shown here.'); });
        view.appendChild(img);
        return;
      }
      if (kind === 'text') {
        if (det.text) { textBlock(view); return; }
        if (reading(v, view)) return;
        noPreview(view, v, 'This file has no text to show.');
        return;
      }
      if (det.text) { textBlock(view, 'Text in this file'); noPreview(view, v, 'Download the file to open it.'); return; }
      if (reading(v, view)) return;
      noPreview(view, v);
    }

    function drawContact() {
      const m = det.email;
      clear(contactSlot);
      const addr = (m.from_email || '').trim().toLowerCase();
      if (!addr) return;
      const known = PM.state.contacts.some(c => (c.email || '').trim().toLowerCase() === addr);
      if (known) contactSlot.appendChild(h('span', {class: 'pm-badge', text: 'Already a contact'}));
      else if (PM.can.edit) {
        contactSlot.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Add sender as contact',
          onclick: () => PM.newContact({name: m.from_name || m.from_email, email: m.from_email})}));
      }
    }

    function drawMail(v) {
      const m = det.email;
      const dl = h('dl', {class: 'pm-mail-head'});
      const when = m.date ? (fmtWhen(m.date) || m.date) : '';
      [['From', m.from], ['To', m.to], ['Cc', m.cc], ['Date', when], ['Subject', m.subject]].forEach(p => {
        if (!p[1]) return;
        dl.append(h('dt', {text: p[0]}), h('dd', {text: p[1]}));
      });
      contactSlot = h('div', {class: 'pm-mail-contact'});
      view.append(dl, contactSlot);
      drawContact();
      if (det.text) {
        view.appendChild(h('pre', {class: 'pm-fd-text pm-mail-body', tabIndex: 0, text: det.text}));
        if (det.text_more) view.appendChild(h('p', {class: 'pm-note', text: 'This is the first part of the message — download the file for the rest.'}));
      } else {
        view.appendChild(h('p', {class: 'pm-note', text: 'This message has no text.'}));
      }
      const atts = m.attachments || [];
      if (atts.length) {
        const list = h('div', {class: 'pm-list pm-mail-atts'});
        atts.forEach(a => {
          const act = h('span', {class: 'pm-mail-att-act'});
          if (PM.can.edit && !det.file.archived) {
            act.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Save to project', onclick: e => {
              busy(e.currentTarget, PM.api('POST', '/files/' + fid + '/v/' + v.id + '/attachments/' + (+a.index) + '/save')).then(resp => {
                changed = true;
                wrote(resp, true);
                PM.toast('✓ Saved to Files');
                clear(act).append(h('span', {class: 'pm-badge', text: 'Saved'}),
                  h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Open',
                               onclick: () => { d.close(); openFile(resp.file.id); }}));
              }, say);
            }}));
          }
          list.appendChild(h('div', {class: 'pm-row'},
            h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: a.name || 'Attachment'}),
              h('span', {class: 'pm-row-sub', style: 'display:block', text: fmtSize(a.size)})), act));
        });
        view.append(h('span', {class: 'pm-section-label', text: 'Attachments (' + atts.length + ')'}), list);
      }
    }

    load(opts.version || null);
    return d;
  }

  /* ═══ Tab: Budget ═════════════════════════════════════════════════════ */
  PM.registerTab('budget', (function () {
    let pane = null, statsBox = null, tableBox = null, addBtn = null, invBtn = null, showsBox = null, crewSec = null, crewBox = null;
    let limSec = null, limBox = null, limAddBtn = null, inlineEdit = null;
    let data = null, seq = 0, latest = null, target = null, targetTimer = null;
    let shows = null, showsBusy = false, showsErr = '';

    // The variance is the SERVER's number (projects_docs_module._line_variance:
    // estimate − the larger of committed and paid, only where a line has an
    // estimate and a committed or paid amount; a group sums the lines that
    // have one) — the Summary PDF prints the same value, worded the same way
    // (_variance_text). null = nothing to compare ("—").
    function variance(v) {
      if (v == null || !isFinite(+v)) return null;
      v = Math.round(+v * 100) / 100;
      if (v === 0) return {text: 'On estimate', over: false};
      return v < 0 ? {text: 'Over by ' + PM.money(-v), over: true} : {text: PM.money(v) + ' under', over: false};
    }
    const VAR_HINT = 'Estimate minus the larger of committed and paid, on lines that have both';
    // Every cell carries its column name (phones stack the cells) and an
    // explicit role (restyling a table must not cost it its semantics).
    function varianceCell(v) {
      if (!v) return h('td', {class: 'pm-b-num pm-b-var', role: 'cell', data: {label: 'Variance'}, text: '—'});
      // Never colour alone: the cell SAYS "Over by $X".
      return h('td', {class: 'pm-b-num pm-b-var' + (v.over ? ' is-over' : ''), role: 'cell', data: {label: 'Variance'}},
               v.over ? h('span', {class: 'pm-badge pm-badge-late', text: v.text}) : v.text);
    }
    const num = (v, label) => h('td', {class: 'pm-b-num', role: 'cell', data: label ? {label} : null, text: PM.money(v)});
    const amounts = o => [num(o.estimate, 'Estimate'), num(o.committed, 'Committed'), num(o.actual, 'Actual')];
    const lineById = id => (data && data.lines.find(l => l.id === +id)) || null;

    function mount(el) {
      pane = el;
      statsBox = h('div', {class: 'pm-b-stats'});
      addBtn = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: '+ Add line', data: {fk: 'add'}, onclick: () => lineDialog(null)});
      // Read-only (nothing is stored): anyone who can see the budget.
      invBtn = h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Invoice / quote…', data: {fk: 'inv'},
                            title: 'Make a quote or invoice for the whole project, selected tasks or a date range',
                            onclick: () => invoiceDialog()});
      tableBox = h('div');
      showsBox = h('div', {class: 'form-section-body'});
      crewBox = h('div', {class: 'form-section-body'});
      crewSec = h('div', {class: 'form-section', hidden: true},
        h('div', {class: 'form-section-header'}, h('span', {text: 'Crew labor'}),
          h('span', {class: 'pm-h-actions'}, h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: 'Open Crew tab', data: {fk: 'crewtab'},
                                                           onclick: () => PM.setTab('crew')}))),
        crewBox);
      // Budget limits (3.76.0): the overall budget + one budget per category.
      limBox = h('div', {class: 'form-section-body pm-b-limbody'});
      limAddBtn = h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: '+ Category', data: {fk: 'limadd'},
                               title: 'Budget a category, with or without lines in it yet', onclick: () => categoryDialog(null)});
      limSec = h('div', {class: 'form-section pm-b-limsec', hidden: true},
        h('div', {class: 'form-section-header'}, h('span', {text: 'Budget summary'}),
          h('span', {class: 'pm-h-actions'},
            h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: 'History', data: {fk: 'limhist'},
                         title: 'Every change to the overall and category budgets', onclick: () => limitHistoryDialog()}),
            limAddBtn)),
        limBox);
      pane.append(limSec, statsBox,
        h('div', {class: 'form-section'},
          h('div', {class: 'form-section-header'}, h('span', {text: 'Budget lines'}), h('span', {class: 'pm-h-actions'}, invBtn, addBtn)),
          tableBox),
        h('div', {class: 'form-section'},
          h('div', {class: 'form-section-header'}, h('span', {text: 'From linked shows'})), showsBox),
        crewSec);
      clear(tableBox).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
      drawShows();
    }

    // A call that a newer one overtook resolves when the NEWEST has drawn.
    function load() {
      if (!pane || !PM.can.budget) return Promise.resolve();
      const my = ++seq;
      latest = (async () => {
        try {
          const j = await PM.api('GET', '/budget');
          if (my !== seq) return latest;
          data = j;
          draw();
        } catch (e) {
          if (my !== seq) return latest;
          if (data) return;                      // keep what is on screen; the next refresh retries
          clear(tableBox).appendChild(h('div', {class: 'pm-empty', role: 'alert'}, e.message,
            h('div', null, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Retry', onclick: load}))));
        }
      })();
      return latest;
    }

    function stat(label, value, sub, over) {
      return h('div', {class: 'pm-b-stat' + (over ? ' is-over' : '')},
        h('span', {class: 'l', text: label}), h('span', {class: 'v', text: value}),
        sub ? h('span', {class: 's', text: sub}) : null);
    }

    function sourceChip(s) {
      const editable = canBudgetEdit();
      const rm = editable ? h('button', {type: 'button', class: 'pm-chip-x', title: 'Remove this source', 'aria-label': 'Remove source', text: '×',
        data: {fk: 'sx' + s.id}, onclick: e => { e.preventDefault(); e.stopPropagation(); removeSource(s); }}) : null;
      const glyph = (ch, label) => h('span', {class: 'pm-b-src-g', role: 'img', 'aria-label': label, title: label, text: ch});
      if (s.kind === 'link') {
        const url = httpUrl(s.url);
        const text = s.label || s.url;
        const inner = [glyph('🔗', 'Link'), h('span', {class: 'pm-chip-text', text})];
        // Only an http(s) address is ever written into an href.
        const a = url ? h('a', {class: 'pm-chip pm-b-src no-prefetch', href: url, target: '_blank', rel: 'noopener noreferrer',
                                title: s.url, data: {fk: 's' + s.id}}, inner)
                      : h('span', {class: 'pm-chip pm-b-src', title: s.url}, inner);
        return rm ? h('span', {class: 'pm-b-src-wrap'}, a, rm) : a;
      }
      if (s.kind === 'note') {
        const b = h('button', {type: 'button', class: 'pm-chip pm-b-src', data: {fk: 's' + s.id}, onclick: () => noteSource(s)},
          glyph('📝', 'Note'), h('span', {class: 'pm-chip-text', text: s.label || s.body.slice(0, 40) || 'Note'}));
        return rm ? h('span', {class: 'pm-b-src-wrap'}, b, rm) : b;
      }
      const mail = s.file_kind === 'email';
      const name = s.file_missing ? (s.file_title ? s.file_title + ' (file removed)' : 'File removed') : (s.file_title || 'File');
      const b = h('button', {type: 'button', class: 'pm-chip pm-b-src' + (s.file_missing ? ' is-missing' : ''), data: {fk: 's' + s.id},
        title: s.file_missing ? 'This file is no longer in the project'
                              : name + (s.newer_version ? ' — opens the version this number came from; a newer version exists' : ''),
        onclick: () => {
          if (s.file_missing) { PM.toast('That file is no longer in the project.', true); return; }
          openFile(s.file_id, {version: s.version_id});
        }},
        glyph(mail ? '✉' : '📄', mail ? 'E-mail' : 'File'), h('span', {class: 'pm-chip-text', text: name}),
        s.newer_version ? h('span', {class: 'pm-badge pm-badge-warn', text: 'Newer version exists'}) : null);
      return rm ? h('span', {class: 'pm-b-src-wrap'}, b, rm) : b;
    }

    function lineRow(l) {
      const editable = canBudgetEdit();
      const task = l.task_id ? PM.taskById(l.task_id) : null;
      const contact = l.contact_id ? PM.contactName(l.contact_id) : '';
      const sub = h('div', {class: 'pm-b-sub'});
      if (contact) sub.appendChild(h('span', {text: contact}));
      if (task) sub.appendChild(h('button', {type: 'button', class: 'pm-link-btn', text: 'Task: ' + task.title, data: {fk: 'lt' + l.id},
                                             onclick: () => PM.openTask(task.id)}));
      if (l.notes) sub.appendChild(h('span', {class: 'pm-b-notes', text: l.notes}));
      const wsN = +l.worksheet_count || 0;
      const wsBadge = wsN ? h('button', {type: 'button', class: 'pm-b-wsbadge' + (l.from_worksheet ? ' is-source' : ''), data: {fk: 'ws' + l.id},
        text: '▦ ' + wsN, 'aria-label': 'Worksheet, ' + plural(wsN, 'row'),
        title: 'Worksheet: ' + plural(wsN, 'row') + (l.from_worksheet ? ' — the estimate comes from it' : ''),
        onclick: () => worksheetDialog(l)}) : null;
      const srcs = h('div', {class: 'pm-chips pm-b-srcs'});
      (l.sources || []).forEach(s => srcs.appendChild(sourceChip(s)));
      if (editable) {
        srcs.appendChild(h('button', {type: 'button', class: 'pm-chip pm-b-addsrc', text: '+ Source', data: {fk: 'as' + l.id},
                                      title: 'Say where this number came from', onclick: () => addSource(l)}));
      } else if (!(l.sources || []).length) {
        srcs.appendChild(h('span', {class: 'pm-note', text: 'No sources'}));
      }
      return h('tr', {class: 'pm-b-line' + (target === l.id ? ' is-target' : ''), id: 'pm-b-line-' + l.id, role: 'row'},
        h('td', {class: 'pm-b-main', role: 'cell'},
          h('button', {type: 'button', class: 'pm-b-desc', text: l.description, data: {fk: 'l' + l.id}, onclick: () => lineDialog(l)}),
          wsBadge, sub.firstChild ? sub : null, srcs),
        amounts(l), varianceCell(variance(l.variance)),
        h('td', {class: 'pm-b-act', role: 'cell'}, menu('pm-budget-line', {line: l.id}, 'Line actions')));
    }

    // Crew labor: the project's crew bucket in Overhead & Project Crew, as
    // the SERVER totals it (projects_module → app.py crew_figures over
    // _annotate_request_metrics — never re-derived here). Dollars arrive
    // only when this member may see them (budget + Reports labor access);
    // a null amount is not drawn, it is explained.
    function drawCrew() {
      const c = data && data.crew;
      crewSec.hidden = !(c && typeof c === 'object');
      if (crewSec.hidden) return;
      const hrs = v => (v == null || !isFinite(+v)) ? '—'
        : (Math.round(+v * 100) / 100).toLocaleString('en-US', {maximumFractionDigits: 2}) + ' h';
      if (c.has_bucket === false) {
        clear(crewBox).appendChild(h('p', {class: 'pm-note', text: 'No crew requested for this project. Crew is requested on the Crew tab; the scheduled technicians’ hours (and, for people with Reports access to labor, their cost) show here.'}));
        return;
      }
      // can_dollars is the server's rule; an amount it did not send is never shown.
      const money = !!c.can_dollars && (c.committed != null || c.actual != null);
      const stats = h('div', {class: 'pm-b-stats pm-b-crew' + (money ? '' : ' is-hours')},
        stat('Requested', hrs(c.requested_hours), 'All crew lines'),
        stat('Scheduled', hrs(c.scheduled_hours), 'With a technician'),
        stat('Worked', hrs(c.worked_hours), 'Actual hours'),
        money ? stat('Committed', PM.money(c.committed), 'Scheduled, at pay rate') : null,
        money ? stat('Actual', PM.money(c.actual), 'Worked, at pay rate') : null);
      clear(crewBox).append(stats,
        h('p', {class: 'pm-note', text: money
          ? 'Technicians the scheduler assigned to this project’s crew requests. Not part of the totals above.'
          : 'Technicians the scheduler assigned to this project’s crew requests. Crew dollars appear for people with Reports access to labor.'}));
    }

    function draw() {
      if (!pane || !data) return;
      drawCrew();
      drawLimits();
      addBtn.hidden = !canBudgetEdit();
      const lines = data.lines, t = data.totals;
      const tv = variance(t.variance);
      const nv = t.variance_lines || 0;
      keepFocus(pane, () => {
        clear(statsBox).append(
          stat('Estimate', PM.money(t.estimate)), stat('Committed', PM.money(t.committed)), stat('Actual', PM.money(t.actual), 'Paid so far'),
          stat('Variance (vs committed/paid)', tv ? tv.text : '—',
               tv ? (nv === lines.length ? 'All lines' : nv + ' of ' + lines.length + ' lines') : 'Needs an estimate and a committed or paid amount',
               tv && tv.over),
          stat('Remaining to pay', PM.money(toPay(t, lines)), 'Committed, not paid yet'));
        statsBox.title = VAR_HINT;
        clear(tableBox);
        if (!lines.length) {
          tableBox.appendChild(h('div', {class: 'pm-empty'}, 'No budget lines yet.',
            h('span', {class: 'pm-empty-sub', text: 'A line is one cost: what you expect, what is committed and what was actually paid.'}),
            canBudgetEdit() ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Add the first line', data: {fk: 'add1'},
                                                         onclick: () => lineDialog(null)})) : null));
          return;
        }
        const col = (text, cls) => h('th', {scope: 'col', role: 'columnheader', class: cls || null, text});
        const table = h('table', {class: 'data-table pm-b-table pm-b-lines', role: 'table', 'aria-label': 'Budget lines'},
          h('thead', {role: 'rowgroup'}, h('tr', {role: 'row'},
            col('Line'), col('Estimate', 'pm-b-num'), col('Committed', 'pm-b-num'), col('Actual', 'pm-b-num'), h('th', {scope: 'col', role: 'columnheader', class: 'pm-b-num', title: VAR_HINT, text: 'Variance (vs committed/paid)'}),
            h('th', {scope: 'col', role: 'columnheader', class: 'pm-b-act', 'aria-label': 'Actions'}))));
        // Categories in the order their first line appears (the server's order),
        // then — when the payload has budget categories (3.76.0) — in THEIR
        // order (budgeted categories first, as the Budget summary lists them).
        const cats = [], at = {};
        lines.forEach(l => {
          const k = l.category || '';
          if (!(k in at)) { at[k] = cats.length; cats.push({name: k, lines: []}); }
          cats[at[k]].lines.push(l);
        });
        if (Array.isArray(data.categories)) {
          const rank = {};
          data.categories.forEach((c, i) => { const k = catKey(c.name); if (!(k in rank)) rank[k] = i; });
          const r = c => { const k = catKey(c.name); return k in rank ? rank[k] : 1e6; };
          cats.sort((a, b) => r(a) - r(b));      // stable: unknown ones keep their order, last
        }
        cats.forEach(c => {
          const sum = (data.by_category || []).find(x => (x.category || '') === c.name) || {estimate: 0, committed: 0, actual: 0, variance: null};
          const cv = variance(sum.variance);
          const body = h('tbody', {role: 'rowgroup'});
          body.appendChild(h('tr', {class: 'pm-b-cat', role: 'row'},
            h('th', {scope: 'rowgroup', role: 'rowheader'}, c.name || 'Uncategorized', h('span', {class: 'pm-count', text: String(c.lines.length)})),
            amounts(sum), varianceCell(cv), h('td', {class: 'pm-b-act', role: 'cell'})));
          c.lines.forEach(l => body.appendChild(lineRow(l)));
          table.appendChild(body);
        });
        table.appendChild(h('tfoot', {role: 'rowgroup'}, h('tr', {class: 'pm-b-total', role: 'row'},
          h('th', {scope: 'row', role: 'rowheader', text: 'Total'}), amounts(t), varianceCell(tv), h('td', {class: 'pm-b-act', role: 'cell'}))));
        // Its own sideways scroll box: the card clips, the table is wide.
        tableBox.appendChild(h('div', {class: 'pm-scroll-x pm-b-scroll', tabIndex: -1}, table));
      });
    }

    function focusTarget() {
      if (!target || !data) return;
      const row = document.getElementById('pm-b-line-' + target);
      if (!row) { PM.toast('That item no longer exists.', true); target = null; return; }
      row.scrollIntoView({block: 'center', behavior: 'auto'});
      clearTimeout(targetTimer);
      const id = target;
      targetTimer = setTimeout(() => {          // the highlight is a pointer, not a state
        if (target !== id) return;
        target = null;
        const r = document.getElementById('pm-b-line-' + id);
        if (r) r.classList.remove('is-target');
      }, 6000);
    }

    regMenu('pm-budget-line', wrap => {
      const l = lineById(wrap.dataset.line);
      if (!l) return [];
      const items = [{label: canBudgetEdit() ? 'Edit…' : 'Details…', onSelect: () => lineDialog(l)}];
      if (canBudgetEdit()) items.push({label: 'Add source…', onSelect: () => addSource(l)});
      if (canBudgetEdit() || +l.worksheet_count > 0) {
        items.push({label: canBudgetEdit() ? 'Worksheet…' : 'Worksheet', title: 'Show the work behind this line (qty × units × rate)',
                    onSelect: () => worksheetDialog(l)});
      }
      items.push({label: 'History…', onSelect: () => historyDialog(l)});
      if (canBudgetEdit()) items.push({separator: true}, {label: 'Delete…', danger: true, onSelect: () => deleteLine(l)});
      return items;
    });

    /* ── Budget limits (3.76.0): overall budget + a budget per category ───── */
    // Lines keep their free-text category; a category row matches them
    // case-insensitively, trimmed (the server's rule — this is display only).
    const catKey = n => String(n || '').trim().toLowerCase();
    // "Remaining to pay" (committed, not paid yet). From 3.76.0 totals.remaining
    // is the BUDGET remaining (overall budget − forecast); the to-pay figure is
    // then remaining_to_pay, or the same per-line sum the server always made.
    function toPay(t, lines) {
      if (t.remaining_to_pay != null) return t.remaining_to_pay;
      if (!('budget_total' in t) && !('forecast' in t)) return t.remaining || 0;
      return Math.round(lines.reduce((s, l) => s + (l.committed == null ? 0 : Math.max(l.committed - (l.actual || 0), 0)), 0) * 100) / 100;
    }
    const isNum = v => v != null && v !== '' && isFinite(+v);
    // Over a budget = the forecast is above it, or — while nothing is
    // committed or paid yet — the estimate is.
    function overBudget(budget, o) {
      if (!isNum(budget)) return false;
      const committedAny = typeof o.by_estimate === 'boolean' ? !o.by_estimate
        : (+o.committed || 0) !== 0 || (+o.actual || 0) !== 0;
      if (committedAny && isNum(o.forecast)) return +o.forecast > +budget + 0.004;
      return isNum(o.estimate) && +o.estimate > +budget + 0.004;
    }
    // Forecast ÷ budget — or, while nothing is committed or paid (the
    // over-budget rule above), the estimate ÷ budget, drawn hatched.
    function bar(budget, o) {
      if (!isNum(budget) || +budget <= 0) return null;
      // The server's rule (by_estimate): estimate only while no line has a
      // committed or paid figure at all — a 0 entered counts as one.
      const committedAny = typeof o.by_estimate === 'boolean' ? !o.by_estimate
        : (+o.committed || 0) !== 0 || (+o.actual || 0) !== 0;
      const byEst = !committedAny && isNum(o.estimate) && +o.estimate > 0;
      const what = byEst ? 'Estimate' : 'Forecast';
      const v = byEst ? +o.estimate : (isNum(o.forecast) ? +o.forecast : 0);
      const pct = Math.round(v / +budget * 100);
      const over = typeof o.over === 'boolean' ? o.over : overBudget(budget, o);
      const fill = h('span', {class: 'pm-b-bar-fill'});
      fill.style.width = Math.max(0, Math.min(100, pct)) + '%';
      return h('div', {class: 'pm-b-bar' + (over ? ' is-over' : '') + (byEst ? ' is-est' : ''), role: 'img',
                       'aria-label': what + ' is ' + pct + '% of the budget' + (over ? ' — over budget' : ''),
                       title: what + ' ' + PM.money(v) + ' of ' + PM.money(budget) + ' (' + pct + '%)'}, fill);
    }
    const isUncat = c => !!c && (c.uncategorized === true || (c.id == null && c.name === 'Uncategorized' && !('uncategorized' in c)));
    const limitsOn = () => !!(data && (Array.isArray(data.categories) || 'budget_total' in data));

    function drawLimits() {
      if (!limSec) return;
      limSec.hidden = !limitsOn();
      if (limSec.hidden) return;
      // Never redraw under an inline edit: it redraws itself when it ends.
      if (inlineEdit) return;
      const editable = canBudgetEdit();
      limAddBtn.hidden = !editable;
      const t = data.totals || {};
      const total = 'budget_total' in data ? data.budget_total : t.budget_total;
      const cats = Array.isArray(data.categories) ? data.categories : [];
      const remaining = isNum(t.remaining) && isNum(total) ? t.remaining
        : (isNum(total) && isNum(t.forecast) ? Math.round((total - t.forecast) * 100) / 100 : null);
      const allocated = isNum(t.allocated) ? +t.allocated : 0;
      const totalOver = isNum(total) && (typeof t.over === 'boolean' ? t.over
        : overBudget(total, {committed: t.committed, actual: t.actual, forecast: t.forecast, estimate: t.estimate, by_estimate: t.by_estimate}));
      const estOver = totalOver && !(isNum(remaining) && remaining < 0);   // over on the estimates alone
      const unalloc = isNum(t.unallocated) ? +t.unallocated : (isNum(total) ? Math.round((total - allocated) * 100) / 100 : null);
      keepFocus(limBox, () => {
        clear(limBox);
        const totalStat = h('div', {class: 'pm-b-stat pm-b-totalstat' + (isNum(total) ? '' : ' is-empty')},
          h('span', {class: 'l', text: 'Overall budget'}),
          editable
            ? h('button', {type: 'button', class: 'pm-b-setbtn v', data: {fk: 'limtotal'},
                           text: isNum(total) ? PM.money(total) : 'Set overall budget',
                           title: isNum(total) ? 'Change the overall budget' : 'Put in the overall budget once you know it',
                           onclick: () => totalDialog()})
            : h('span', {class: 'v', text: isNum(total) ? PM.money(total) : 'Not set'}),
          h('span', {class: 's', text: 'The whole project'}),
          totalOver ? h('span', {class: 'pm-badge pm-badge-late', text: 'Over budget'}) : null);
        limBox.appendChild(h('div', {class: 'pm-b-stats pm-b-limstats'},
          totalStat,
          stat('Allocated to categories', PM.money(allocated), plural(cats.filter(c => isNum(c.budget_amount)).length, 'category', 'categories') + ' budgeted'),
          stat('Unallocated', isNum(unalloc) ? PM.money(unalloc) : '—', isNum(unalloc) ? (unalloc < 0 ? 'Categories add up to more than the total' : 'Not given to a category') : 'Needs an overall budget', isNum(unalloc) && unalloc < 0),
          stat('Estimated', PM.money(t.estimate || 0), 'All lines'),
          stat('Forecast', PM.money(isNum(t.forecast) ? t.forecast : 0), 'Larger of committed and paid'),
          stat('Remaining', isNum(remaining) ? PM.money(remaining) : '—', isNum(remaining) ? (remaining < 0 ? 'Over the overall budget' : 'Budget minus forecast') : 'Needs an overall budget', isNum(remaining) && remaining < 0)));
        if (estOver && isNum(t.estimate)) {
          limBox.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'status'},
            h('span', null, h('strong', {text: 'Over the overall budget.'}),
              ' Estimates are ' + PM.money(+t.estimate - +total) + ' above ' + PM.money(total) + ' (nothing committed or paid yet).')));
        }
        if (isNum(total) && isNum(t.allocated) && +t.allocated > +total + 0.004) {
          limBox.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'status'},
            h('span', null, h('strong', {text: 'Allocated is more than the overall budget.'}),
              ' The category budgets add up to ' + PM.money(t.allocated) + ', ' + PM.money(t.allocated - total) + ' above ' + PM.money(total) + '.')));
        }
        if (!cats.length) {
          limBox.appendChild(h('p', {class: 'pm-note', text: editable
            ? 'No categories yet. Add a category to give it a budget — before or after its lines exist.'
            : 'No categories yet.'}));
          return;
        }
        const col = (text, cls) => h('th', {scope: 'col', role: 'columnheader', class: cls || null, text});
        const table = h('table', {class: 'data-table pm-b-table pm-b-lines pm-b-lim', role: 'table', 'aria-label': 'Budget by category'},
          h('thead', {role: 'rowgroup'}, h('tr', {role: 'row'},
            col('Category'), col('Budget', 'pm-b-num'), col('Estimate', 'pm-b-num'), col('Forecast', 'pm-b-num'),
            col('Actual', 'pm-b-num'), col('Remaining', 'pm-b-num'), col('Used', 'pm-b-barcol'),
            h('th', {scope: 'col', role: 'columnheader', class: 'pm-b-act', 'aria-label': 'Actions'}))));
        const body = h('tbody', {role: 'rowgroup'});
        const real = cats.filter(c => c.id != null);
        cats.forEach(c => {
          const over = typeof c.over === 'boolean' ? c.over : overBudget(c.budget_amount, c);
          const nLines = Array.isArray(c.lines) ? c.lines.length : (+c.lines || 0);
          const rem = isNum(c.remaining) ? +c.remaining : null;
          // The Uncategorized bucket (lines with no category) is never a
          // category of its own: no budget, no menu.
          const named = !isUncat(c) && catKey(c.name) !== '';
          body.appendChild(h('tr', {class: 'pm-b-limrow' + (over ? ' is-over' : ''), role: 'row', id: c.id != null ? 'pm-b-cat-' + c.id : null},
            h('th', {scope: 'row', role: 'rowheader'},
              h('span', {class: 'pm-b-catname', text: named ? c.name : 'Uncategorized'}),
              h('span', {class: 'pm-count', text: plural(nLines, 'line'), title: 'Budget lines in this category'}),
              over ? h('span', {class: 'pm-badge pm-badge-late', text: 'Over budget'}) : null),
            budgetCell(c, editable && named),
            num(c.estimate, 'Estimate'), num(isNum(c.forecast) ? c.forecast : null, 'Forecast'), num(c.actual, 'Actual'),
            h('td', {class: 'pm-b-num' + (isNum(rem) && rem < 0 ? ' pm-b-err' : ''), role: 'cell', data: {label: 'Remaining'},
                     text: isNum(rem) ? PM.money(rem) : '—'}),
            h('td', {class: 'pm-b-barcol', role: 'cell', data: {label: 'Used'}}, bar(c.budget_amount, c)),
            h('td', {class: 'pm-b-act', role: 'cell'},
              editable && named ? menu('pm-budget-cat', {cat: c.id != null ? String(c.id) : 'n:' + catKey(c.name)}, 'Category actions') : null)));
        });
        table.appendChild(body);
        limBox.appendChild(h('div', {class: 'pm-scroll-x pm-b-scroll', tabIndex: -1}, table));
        if (editable && real.length) {
          limBox.appendChild(h('p', {class: 'pm-note', text: 'Click a budget to change it. A category’s budget is only a limit — it is never billed.'}));
        }
      });
    }

    // The Budget cell: a button (editors) that turns into an input in place.
    function budgetCell(c, editable) {
      const td = h('td', {class: 'pm-b-num pm-b-budcell', role: 'cell', data: {label: 'Budget'}});
      if (!editable) { td.textContent = isNum(c.budget_amount) ? PM.money(c.budget_amount) : '—'; return td; }
      const key = c.id != null ? 'c' + c.id : 'n' + catKey(c.name);
      td.appendChild(h('button', {type: 'button', class: 'pm-b-setbtn' + (isNum(c.budget_amount) ? '' : ' is-empty'), data: {fk: 'bud' + key},
        text: isNum(c.budget_amount) ? PM.money(c.budget_amount) : 'Set',
        title: 'Set this category’s budget', 'aria-label': 'Budget for ' + (c.name || 'category') + ': ' + (isNum(c.budget_amount) ? PM.money(c.budget_amount) : 'not set'),
        onclick: () => inlineBudget(td, c, key)}));
      return td;
    }
    function inlineBudget(td, c, key) {
      if (!canBudgetEdit() || inlineEdit) return;
      const base = isNum(c.budget_amount) ? +c.budget_amount : null;
      const input = h('input', {type: 'text', class: 'field-input pm-b-money pm-b-inline', maxLength: 20, autocomplete: 'off',
                                inputmode: 'decimal', placeholder: '0.00', value: moneyIn(base), data: {fk: 'bud' + key},
                                'aria-label': 'Budget for ' + c.name + ' (empty = no budget)'});
      inlineEdit = {key};
      let done = false;
      const finish = redraw => { if (done) return; done = true; inlineEdit = null; if (redraw) drawLimits(); };
      const commit = () => {
        if (done) return;
        let amount;
        try { amount = parseMoney(input, 'Budget'); } catch (e) { PM.toast(e.message, true); input.focus(); return; }
        if (amount != null && amount < 0) { PM.toast('A budget can’t be negative.', true); input.focus(); return; }
        if (amount === base) { finish(true); return; }
        input.disabled = true;
        const call = c.id != null
          ? saveLimit('PUT', '/budget/categories/' + c.id, {amount}, base, 'the budget for “' + c.name + '”')
          : saveLimit('POST', '/budget/categories', {name: c.name, amount}, null, 'the budget for “' + c.name + '”');
        call.then(ok => { finish(false); if (ok) PM.toast('✓ Budget saved'); load().then(() => drawLimits()); },
                  () => { finish(true); load(); });
      };
      input.addEventListener('keydown', e => {
        if (e.key === 'Enter') { e.preventDefault(); commit(); }
        else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(true); }
      });
      input.addEventListener('blur', () => { if (!done && !input.disabled) commit(); });
      clear(td).appendChild(input);
      input.focus();
      input.select();
    }

    // One amount write with the base check. Resolves true (saved), false
    // (nothing saved: "Load theirs", dismissed) — rejects only after toasting.
    // On 409 the server sends `current`: the person picks Load theirs / Keep mine.
    function curAmount(cur) {
      if (cur && typeof cur === 'object') {
        for (const k of ['budget_amount', 'amount', 'budget_total']) if (k in cur) return cur[k];
        return undefined;
      }
      return cur;
    }
    function saveLimit(method, path, body, base, what) {
      if (!canBudgetEdit()) return Promise.resolve(false);
      const send = b => PM.api(method, path, Object.assign({}, body, 'amount' in body ? {base: b} : {}));
      const attempt = b => send(b).then(resp => { wrote(resp); return true; }, e => {
        // A POST has no base: its 409 is "that category already exists".
        // A 409 naming ANOTHER category is a name clash, not a drift.
        const c0 = e && e.data ? e.data.current : undefined;
        const other = c0 && typeof c0 === 'object' && 'id' in c0 && path.indexOf('/budget/categories/') === 0
          && String(c0.id) !== path.split('/').pop();
        const cur = e && e.status === 409 && method !== 'POST' && !other ? curAmount(c0) : undefined;
        if (cur === undefined) { say(e); throw e; }
        return PM.choose('Someone changed ' + what + ' to ' + (isNum(cur) ? PM.money(cur) : '“not set”') + ' while you were editing. '
                         + 'Yours is ' + (isNum(body.amount) ? PM.money(body.amount) : '“not set”') + '.',
          [{label: 'Load theirs', value: 'theirs'}, {label: 'Keep mine', value: 'mine', kind: 'primary'}]).then(v => {
          if (v === 'mine') return attempt(cur == null ? null : +cur);
          return false;
        });
      });
      return attempt(base);
    }

    function totalDialog() {
      if (!canBudgetEdit()) return;
      const t = data.totals || {};
      const base = isNum('budget_total' in data ? data.budget_total : t.budget_total) ? +('budget_total' in data ? data.budget_total : t.budget_total) : null;
      const d = PM.dialog({title: 'Overall budget'});
      const amt = h('input', {type: 'text', class: 'field-input pm-b-money', maxLength: 20, autocomplete: 'off', inputmode: 'decimal',
                              placeholder: '0.00', value: moneyIn(base)});
      const why = h('input', {type: 'text', class: 'field-input', maxLength: 4000, autocomplete: 'off', placeholder: 'e.g. Approved by the client'});
      d.body.append(
        h('p', {class: 'pm-desc', text: 'The total the project may spend. Category budgets are allocated out of it; it is a limit, never billed.'}),
        field('Overall budget', amt, {hint: 'Leave empty to clear it.'}),
        field('Why? (optional)', why, {hint: 'Kept with the change in the budget history.'}),
        h('p', {class: 'pm-note', text: 'Allocated to categories now: ' + PM.money(isNum(t.allocated) ? t.allocated : 0)}));
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: 'Save'});
      const go = () => {
        if (!canBudgetEdit()) return;
        let amount;
        try { amount = parseMoney(amt, 'Overall budget'); } catch (e) { PM.toast(e.message, true); amt.focus(); return; }
        if (amount != null && amount < 0) { PM.toast('A budget can’t be negative.', true); amt.focus(); return; }
        if (amount === base) { d.close(); return; }
        const body = {amount};
        if (why.value.trim()) body.note = why.value.trim();
        busy(save, saveLimit('PUT', '/budget/total', body, base, 'the overall budget')).then(ok => {
          d.close();
          if (ok) PM.toast('✓ Overall budget saved');
          load();
        }, () => {});
      };
      save.addEventListener('click', go);
      [amt, why].forEach(i => i.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } }));
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
    }

    // Add (cat = null) or edit a budget category: name, budget, why.
    function categoryDialog(cat) {
      if (!canBudgetEdit()) return;
      const isNew = !cat || cat.id == null;
      const d = PM.dialog({title: isNew ? 'New budget category' : 'Budget category'});
      const base = cat && isNum(cat.budget_amount) ? +cat.budget_amount : null;
      const name = h('input', {type: 'text', class: 'field-input', maxLength: 120, autocomplete: 'off', value: (cat && cat.name) || '',
                               placeholder: 'e.g. Consumables', readOnly: !!(cat && cat.id == null)});
      const amt = h('input', {type: 'text', class: 'field-input pm-b-money', maxLength: 20, autocomplete: 'off', inputmode: 'decimal',
                              placeholder: '0.00', value: moneyIn(base)});
      const why = h('input', {type: 'text', class: 'field-input', maxLength: 4000, autocomplete: 'off'});
      d.body.append(
        field('Name', name, {required: true, hint: isNew ? 'Lines with this category (any capitalisation) count toward it.'
                                                         : 'Renaming also renames the category on its lines.'}),
        field('Budget', amt, {hint: 'Leave empty for no budget yet.'}),
        field('Why? (optional)', why, {hint: 'Kept with a budget change in the budget history.'}));
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: isNew ? 'Add category' : 'Save'});
      const go = () => {
        if (!canBudgetEdit()) return;
        const nm = name.value.trim();
        if (!nm) { PM.toast('Give the category a name.', true); name.focus(); return; }
        let amount;
        try { amount = parseMoney(amt, 'Budget'); } catch (e) { PM.toast(e.message, true); amt.focus(); return; }
        if (amount != null && amount < 0) { PM.toast('A budget can’t be negative.', true); amt.focus(); return; }
        const body = {};
        if (isNew) { body.name = nm; body.amount = amount; }
        else {
          if (nm !== cat.name) body.name = nm;
          if (amount !== base) body.amount = amount;
          if (!Object.keys(body).length) { d.close(); return; }
        }
        if ('amount' in body && why.value.trim()) body.note = why.value.trim();
        const label = 'the budget for “' + nm + '”';
        let call;
        if (isNew) call = saveLimit('POST', '/budget/categories', body, null, label);
        else if ('amount' in body) call = saveLimit('PUT', '/budget/categories/' + cat.id, body, base, label);
        else call = PM.api('PUT', '/budget/categories/' + cat.id, body).then(resp => { wrote(resp); return true; }, e => { say(e); throw e; });
        busy(save, call).then(ok => {
          d.close();
          if (ok) PM.toast(isNew ? '✓ Category added' : '✓ Saved');
          load();
        }, () => {});
      };
      save.addEventListener('click', go);
      [name, amt, why].forEach(i => i.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } }));
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
    }

    function deleteCategory(cat) {
      if (!canBudgetEdit() || cat.id == null) return;
      PM.confirm('Remove the budget category “' + cat.name + '”? Its budget goes; its lines keep their category and amounts.', 'Remove').then(ok => {
        if (!ok) return;
        PM.api('DELETE', '/budget/categories/' + cat.id, {base: isNum(cat.budget_amount) ? +cat.budget_amount : null}).then(resp => {
          PM.toast('✓ Category removed');
          wrote(resp);
          load();
        }, e => { say(e); load(); });
      });
    }

    function moveCategory(cat, dir) {
      if (!canBudgetEdit() || cat.id == null) return;
      const ids = data.categories.filter(c => c.id != null).map(c => c.id);
      const i = ids.indexOf(cat.id), j = i + dir;
      if (i < 0 || j < 0 || j >= ids.length) return;
      ids.splice(j, 0, ids.splice(i, 1)[0]);
      PM.api('PUT', '/budget/categories/order', {ids}).then(resp => { wrote(resp); load(); }, e => { say(e); load(); });
    }

    regMenu('pm-budget-cat', wrap => {
      if (!canBudgetEdit() || !data || !Array.isArray(data.categories)) return [];
      const ref = wrap.dataset.cat || '';
      const cat = ref.slice(0, 2) === 'n:' ? data.categories.find(c => c.id == null && catKey(c.name) === ref.slice(2))
                                            : data.categories.find(c => c.id != null && c.id === +ref);
      if (!cat) return [];
      if (cat.id == null) {
        return [{label: 'Set a budget…', onSelect: () => categoryDialog(cat)}];
      }
      const real = data.categories.filter(c => c.id != null);
      const i = real.indexOf(cat);
      const items = [{label: 'Edit / rename…', onSelect: () => categoryDialog(cat)}];
      if (i > 0) items.push({label: 'Move up', onSelect: () => moveCategory(cat, -1)});
      if (i >= 0 && i < real.length - 1) items.push({label: 'Move down', onSelect: () => moveCategory(cat, 1)});
      items.push({separator: true}, {label: 'Remove category…', danger: true, onSelect: () => deleteCategory(cat)});
      return items;
    });

    function limitHistoryDialog() {
      if (!PM.can.budget) return;
      const d = PM.dialog({title: 'Budget history', wide: true, noDirtyGuard: true});
      const box = h('div', {class: 'pm-b-hist'}, h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
      d.body.appendChild(box);
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
      const val = v => (v == null || v === '' || !isFinite(+v)) ? '(not set)' : PM.money(+v);
      PM.api('GET', '/budget/limits/history').then(j => {
        clear(box);
        const rows = Array.isArray(j) ? j : (j.history || j.rows || []);
        if (!rows.length) {
          box.appendChild(h('p', {class: 'pm-empty', text: 'No budget has been set yet.'}));
          return;
        }
        rows.forEach(r => {
          const what = r.category ? 'Category “' + r.category + '”' : 'Overall budget';
          box.appendChild(h('div', {class: 'pm-b-hrow'},
            h('div', {class: 'pm-b-hhead'}, h('strong', {text: r.actor || r.actor_name || 'Someone'}), h('time', {text: fmtWhen(r.at || r.created_at)})),
            h('div', {class: 'pm-b-hchange'}, h('span', {class: 'pm-section-label', text: what}),
              h('span', {class: 'old', text: val(r.old_value)}), h('span', {'aria-label': 'changed to', text: '→'}),
              h('span', {class: 'new', text: val(r.new_value)})),
            r.note ? h('div', {class: 'pm-b-hwhy'}, h('span', {class: 'pm-section-label', text: 'Why'}), ' ', r.note) : null));
        });
      }, e => { clear(box).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.message})); });
    }

    /* ── Line worksheet (3.76.0): "show the work" behind a line ────────────
       Row amount = qty × units × rate; a blank qty or units counts as 1, a
       blank rate leaves the amount blank ("—", never 0). Total = the sum of
       the non-blank amounts, to the cent — the server computes the same and
       is the authority (it sets the estimate from it when asked). */
    const WS_MAX = 100;
    const WS_UNITS = ['hours', 'days', 'weeks', 'each', 'shifts', 'people', 'sets'];
    // '' → null; a non-negative number → it; anything else → NaN (invalid).
    function wsNum(raw, money) {
      const s = String(raw == null ? '' : raw).replace(money ? /[$,\s]/g : /[,\s]/g, '');
      if (s === '') return null;
      // The server's limits: a rate has at most 2 decimals, qty / units at
      // most 4 and ≤ 1,000,000,000 — so the amount shown here is the one it saves.
      if (!(money ? /^(\d+(\.\d{0,2})?|\.\d{1,2})$/ : /^(\d+(\.\d{0,4})?|\.\d{1,4})$/).test(s)) return NaN;
      const v = parseFloat(s);
      return isFinite(v) && v <= (money ? 1e12 : 1e9) ? v : NaN;
    }
    // Python's round(x, 2), which the server uses: correctly rounded on the
    // exact binary value (toFixed does that, half up), an exact tie — only a
    // multiple of 1/8 that isn't of 1/4 — going to the even cent.
    function roundCents(x) {
      if (!isFinite(x)) return x;
      if (Number.isInteger(x * 8) && !Number.isInteger(x * 4) && Math.abs(x) < 2 ** 40) {
        const f = Math.floor(x * 100);
        return (f % 2 === 0 ? f : f + 1) / 100;
      }
      return +x.toFixed(2);
    }
    function wsAmount(r) {
      const q = wsNum(r.qty), u = wsNum(r.units), rate = wsNum(r.rate, true);
      if (rate == null || Number.isNaN(rate) || Number.isNaN(q) || Number.isNaN(u)) return null;
      return roundCents((q == null ? 1 : q) * (u == null ? 1 : u) * rate);
    }
    const wsTotal = rows => roundCents(rows.reduce((s, r) => { const a = wsAmount(r); return a == null ? s : s + a; }, 0));
    const numIn = v => (v == null || v === '' || !isFinite(+v)) ? '' : String(+v);
    const wsRow = r => ({id: r && r.id != null ? +r.id : null, label: (r && r.label) || '', qty: numIn(r && r.qty), units: numIn(r && r.units),
                         unit_label: (r && r.unit_label) || '', rate: r && isNum(r.rate) ? (+r.rate).toFixed(2) : '',
                         note: (r && r.note) || '', position_id: r && r.position_id != null ? +r.position_id : null,
                         position_name: (r && r.position_name) || ''});
    const wsRowsOf = cur => Array.isArray(cur) ? cur : (cur && Array.isArray(cur.rows) ? cur.rows : null);
    // A position's bill rate, ONLY when the server sent one (it does so for
    // people who may see labor dollars); otherwise the name fills the label.
    function posRate(j, p) {
      if (!p) return null;
      // A rate of 0 is "no rate set" for that position: only the name fills.
      const ok = v => isNum(v) && +v > 0;
      if (ok(p.rate)) return +p.rate;
      if (ok(p.bill_rate)) return +p.bill_rate;
      const m = j && (j.rates || j.position_rates);
      if (m && typeof m === 'object' && ok(m[p.id])) return +m[p.id];
      return null;
    }

    function worksheetDialog(line) {
      if (!PM.can.budget || !line) return;
      const editable = canBudgetEdit();
      const d = PM.dialog({title: 'Worksheet — ' + line.description, xl: true, noDirtyGuard: !editable,
                           askClose: editable ? () => (dirty ? PM.confirm('Your worksheet changes aren’t saved. Discard them?', 'Discard') : true) : undefined});
      d.el.classList.add('pm-b-wsdlg');
      let rows = [], base = [], token = '', positions = [], payload = null, dirty = false, saving = false;
      const box = h('div', {class: 'pm-b-ws'}, h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
      d.body.appendChild(box);
      const totalEl = h('span', {class: 'pm-b-ws-totv', 'aria-live': 'polite'});
      const fromCb = h('input', {type: 'checkbox', disabled: !editable});
      const why = h('input', {type: 'text', class: 'field-input', maxLength: 4000, autocomplete: 'off', placeholder: 'e.g. Crew plan v2', readOnly: !editable});
      const estNote = h('p', {class: 'pm-note'});
      const addRowBtn = editable ? h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: '+ Row', onclick: () => addRow()}) : null;
      const save = editable ? h('button', {type: 'button', class: 'btn btn-primary', text: 'Save', disabled: true}) : null;
      const tbody = h('tbody', {role: 'rowgroup'});
      const listId = 'pm-ws-units-' + (++fieldSeq);
      const touch = () => { dirty = true; if (save) save.disabled = false; };

      function syncTotal() {
        const t = wsTotal(rows);
        totalEl.textContent = PM.money(t);
        const est = line.estimate;
        estNote.textContent = fromCb.checked
          ? 'Saving sets this line’s estimate to ' + PM.money(t) + (isNum(est) && Math.abs(+est - t) > 0.004 ? ' (now ' + PM.money(est) + ').' : '.')
          : 'This line’s estimate stays ' + (isNum(est) ? PM.money(est) : 'empty') + (fromCb.checked === !!line.from_worksheet ? '.' : ' (switching it off keeps the current estimate).');
      }

      function rowEl(r, i) {
        const ro = !editable;
        const inp = (key, extra) => {
          const n = h('input', Object.assign({type: 'text', class: 'field-input', value: r[key], readOnly: ro, autocomplete: 'off',
                                              data: {fk: 'ws' + i + key}}, extra || {}));
          n.addEventListener('input', () => {
            if (!editable) return;
            r[key] = n.value;
            if (key === 'qty' || key === 'units' || key === 'rate') {
              const bad = Number.isNaN(wsNum(n.value, key === 'rate'));
              n.classList.toggle('is-invalid', bad);
              n.setAttribute('aria-invalid', bad ? 'true' : 'false');
              const a = wsAmount(r);
              amt.textContent = a == null ? '—' : PM.money(a);
              syncTotal();
            }
            touch();
          });
          return n;
        };
        const label = inp('label', {maxLength: 500, placeholder: 'What is counted', 'aria-label': 'Item, row ' + (i + 1)});
        const item = h('td', {class: 'pm-b-ws-item', role: 'cell', data: {label: 'Item'}});
        if (positions.length && editable) {
          const sel = select([{value: '', label: 'Position…'}].concat(positions.map(p => ({value: p.id, label: p.name}))),
                             r.position_id, {class: 'field-input pm-b-ws-pos', 'aria-label': 'Job position, row ' + (i + 1), data: {fk: 'ws' + i + 'pos'}});
          if (r.position_id != null && sel.value !== String(r.position_id)) sel.value = '';
          sel.addEventListener('change', () => {
            if (!editable) return;
            const prev = positions.find(p => p.id === r.position_id);
            const p = positions.find(x => String(x.id) === sel.value) || null;
            r.position_id = p ? p.id : null;
            if (p) {
              if (!r.label.trim() || (prev && r.label === prev.name)) { r.label = p.name; label.value = p.name; }
              const rate = posRate(payload, p);
              if (rate != null) {                  // copied into the row: a later rate change never rewrites it
                r.rate = rate.toFixed(2);
                if (!r.unit_label.trim()) r.unit_label = 'hours';
                drawRows(i, 'pos');
              }
            }
            syncTotal();
            touch();
          });
          item.append(sel, label);
        } else {
          const pn = r.position_id != null ? positions.find(p => p.id === r.position_id) : null;
          const pname = pn ? pn.name : r.position_name;
          item.append(label, pname && pname !== r.label ? h('span', {class: 'pm-note', text: pname}) : null);
        }
        const a0 = wsAmount(r);
        const amt = h('span', {text: a0 == null ? '—' : PM.money(a0)});
        const btn = (text, title, fn, dis) => h('button', {type: 'button', class: 'btn btn-ghost btn-xs pm-b-ws-btn', text, title, 'aria-label': title,
                                                         disabled: !!dis, data: {fk: 'ws' + i + title}, onclick: fn});
        const numCell = (key, label_, money) => {
          const n = inp(key, {maxLength: 20, inputmode: 'decimal', class: 'field-input pm-b-money', placeholder: money ? '—' : '1',
                              'aria-label': label_ + ', row ' + (i + 1)});
          if (Number.isNaN(wsNum(r[key], money))) n.classList.add('is-invalid');
          return h('td', {class: 'pm-b-ws-n', role: 'cell', data: {label: label_}}, n);
        };
        return h('tr', {role: 'row'},
          h('td', {class: 'pm-b-ws-i', role: 'cell', text: String(i + 1)}),
          item,
          numCell('qty', 'Qty'),
          numCell('units', 'Units'),
          h('td', {class: 'pm-b-ws-u', role: 'cell', data: {label: 'Unit'}},
            inp('unit_label', {maxLength: 40, list: listId, placeholder: 'hours', 'aria-label': 'Unit, row ' + (i + 1)})),
          numCell('rate', 'Rate', true),
          h('td', {class: 'pm-b-num pm-b-ws-amt', role: 'cell', data: {label: 'Amount'}}, amt),
          h('td', {class: 'pm-b-ws-note', role: 'cell', data: {label: 'Note'}},
            inp('note', {maxLength: 2000, placeholder: '', 'aria-label': 'Note, row ' + (i + 1)})),
          editable ? h('td', {class: 'pm-b-ws-act', role: 'cell'},
            btn('↑', 'Move up', () => moveRow(i, -1), i === 0),
            btn('↓', 'Move down', () => moveRow(i, 1), i === rows.length - 1),
            btn('×', 'Remove row', () => removeRow(i))) : null);
      }
      // Redraw the rows; focusRow/focusKey put the keyboard back where it was.
      function drawRows(focusRow, focusKey) {
        clear(tbody);
        if (!rows.length) {
          tbody.appendChild(h('tr', {role: 'row'}, h('td', {class: 'pm-note pm-b-ws-empty', role: 'cell', colSpan: editable ? 9 : 8,
            text: editable ? 'No rows yet. Add one per thing you count — e.g. Stagehand · 4 × 10 hours × $38.50.' : 'This worksheet has no rows.'})));
        }
        rows.forEach((r, i) => tbody.appendChild(rowEl(r, i)));
        if (addRowBtn) {
          addRowBtn.disabled = rows.length >= WS_MAX;
          addRowBtn.title = rows.length >= WS_MAX ? 'A worksheet holds at most ' + WS_MAX + ' rows' : '';
        }
        syncTotal();
        if (focusRow != null && focusKey) {
          const n = Array.from(tbody.querySelectorAll('[data-fk]')).find(x => x.dataset.fk === 'ws' + focusRow + focusKey);
          if (n && !n.disabled) n.focus({preventScroll: true});
        }
      }
      function addRow() {
        if (!editable || rows.length >= WS_MAX) return;
        rows.push(wsRow(null));
        touch();
        drawRows(rows.length - 1, 'label');
      }
      function removeRow(i) {
        if (!editable) return;
        rows.splice(i, 1);
        touch();
        drawRows(Math.min(i, rows.length - 1), 'label');
      }
      function moveRow(i, dir) {
        if (!editable) return;
        const j = i + dir;
        if (j < 0 || j >= rows.length) return;
        rows.splice(j, 0, rows.splice(i, 1)[0]);
        touch();
        drawRows(j, dir < 0 ? 'Move up' : 'Move down');
      }

      function adopt(j) {
        payload = j || {};
        positions = Array.isArray(payload.positions) ? payload.positions.filter(p => p && p.id != null).map(p => Object.assign({}, p, {id: +p.id})) : positions;
        rows = (wsRowsOf(payload) || []).map(wsRow);
        base = Array.isArray(payload.base) ? payload.base.map(Number) : rows.map(r => r.id).filter(id => id != null);
        token = typeof payload.token === 'string' ? payload.token : '';
        if ('from_worksheet' in payload) fromCb.checked = !!payload.from_worksheet;
        dirty = false;
        if (save) save.disabled = true;
        d.clean();
        drawRows();
      }

      function build() {
        const col = (text, cls) => h('th', {scope: 'col', role: 'columnheader', class: cls || null, text});
        const table = h('table', {class: 'data-table pm-b-wstable', role: 'table', 'aria-label': 'Worksheet rows'},
          h('thead', {role: 'rowgroup'}, h('tr', {role: 'row'},
            col('#', 'pm-b-ws-i'), col('Item / position'), col('Qty', 'pm-b-num'), col('× Units', 'pm-b-num'), col('Unit'),
            col('× Rate', 'pm-b-num'), col('= Amount', 'pm-b-num'), col('Note'),
            editable ? h('th', {scope: 'col', role: 'columnheader', class: 'pm-b-ws-act', 'aria-label': 'Row actions'}) : null)),
          tbody,
          h('tfoot', {role: 'rowgroup'}, h('tr', {role: 'row'},
            h('th', {scope: 'row', role: 'rowheader', colSpan: 6, text: 'Worksheet total'}),
            h('td', {class: 'pm-b-num pm-b-ws-amt', role: 'cell'}, totalEl),
            h('td', {role: 'cell', colSpan: editable ? 2 : 1}))));
        clear(box).append(
          h('p', {class: 'pm-note', text: 'Each row: qty × units × rate. A blank qty or units counts as 1; a row without a rate has no amount.'}),
          // Its own sideways scroll box: on a phone the grid scrolls, the dialog doesn't.
          h('div', {class: 'pm-scroll-x pm-b-ws-scroll', tabIndex: -1}, table),
          h('datalist', {id: listId}, WS_UNITS.map(u => h('option', {value: u}))),
          addRowBtn ? h('div', {class: 'pm-b-ws-tools'}, addRowBtn) : null,
          h('div', {class: 'pm-b-ws-opts'},
            h('label', {class: 'pm-check'}, fromCb, 'Use worksheet total as this line’s estimate'),
            estNote,
            editable ? field('Why? (optional)', why, {hint: 'Kept with an estimate change in the line’s history.'}) : null));
        fromCb.addEventListener('change', () => { if (!editable) return; syncTotal(); touch(); });
      }

      function body() {
        // A row left completely empty is not sent (it holds nothing).
        const blank = r => r.id == null && !r.label.trim() && !r.unit_label.trim() && !r.note.trim() &&
                           wsNum(r.qty) == null && wsNum(r.units) == null && wsNum(r.rate, true) == null && r.position_id == null;
        return {rows: rows.filter(r => !blank(r)).map(r => {
          const o = {label: r.label.trim(), qty: wsNum(r.qty), units: wsNum(r.units), unit_label: r.unit_label.trim(),
                     rate: wsNum(r.rate, true) == null ? null : Math.round(wsNum(r.rate, true) * 100) / 100,
                     note: r.note.trim(), position_id: r.position_id};
          if (r.id != null) o.id = r.id;
          return o;
        }), base: base.slice(), token, from_worksheet: !!fromCb.checked};
      }
      function go() {
        if (!canBudgetEdit() || saving) return;
        const badAt = rows.findIndex(r => ['qty', 'units'].some(k => Number.isNaN(wsNum(r[k]))) || Number.isNaN(wsNum(r.rate, true)));
        if (badAt >= 0) {
          PM.toast('Row ' + (badAt + 1) + ': qty and units must be numbers from 0 to 1,000,000,000 (up to 4 decimals); rate an amount of 0 or more (up to 2 decimals).', true);
          const n = tbody.querySelector('tr:nth-child(' + (badAt + 1) + ') .is-invalid');
          if (n) n.focus();
          return;
        }
        if (rows.length > WS_MAX) { PM.toast('A worksheet holds at most ' + WS_MAX + ' rows.', true); return; }
        const b = body();
        if (why.value.trim()) b.note = why.value.trim();
        saving = true;
        busy(save, PM.api('PUT', '/budget/lines/' + line.id + '/worksheet', b)).then(resp => {
          saving = false;
          dirty = false;
          d.close();
          PM.toast(resp && resp.unchanged ? 'No changes' : '✓ Worksheet saved');
          wrote(resp);
          load();
        }, e => {
          saving = false;
          if (e && e.status === 409 && e.data && wsRowsOf(e.data.current)) return conflict(e.data.current);
          if (e && e.status === 409 && e.data && e.data.current !== undefined) return conflict(null);
          say(e);
        });
      }
      // Someone saved this worksheet since it was opened here.
      function conflict(cur) {
        PM.choose('Someone changed this worksheet while you were editing it. Load theirs replaces your rows with the saved ones; Keep mine saves yours over them.',
          [{label: 'Load theirs', value: 'theirs'}, {label: 'Keep mine', value: 'mine', kind: 'primary'}]).then(v => {
          if (!v) return;
          const fetchCur = cur ? Promise.resolve(cur) : PM.api('GET', '/budget/lines/' + line.id + '/worksheet');
          fetchCur.then(c => {
            if (v === 'theirs') {
              adopt(Object.assign({}, payload, Array.isArray(c) ? {rows: c} : c));
              PM.toast('Loaded the saved worksheet.');
              return;
            }
            // Keep mine: the base becomes theirs; my rows whose id they removed go in as new rows.
            const theirs = (wsRowsOf(c) || []).map(r => +r.id).filter(id => isFinite(id));
            rows.forEach(r => { if (r.id != null && theirs.indexOf(r.id) < 0) r.id = null; });
            base = theirs;
            if (c && !Array.isArray(c) && typeof c.token === 'string') token = c.token;
            go();
          }, say);
        });
      }

      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: editable ? 'Cancel' : 'Close', onclick: () => d.ask()}));
      if (save) { save.addEventListener('click', go); d.footer.appendChild(save); }
      PM.api('GET', '/budget/lines/' + line.id + '/worksheet').then(j => {
        build();
        adopt(j);
        if (editable && !rows.length) addRow();
        if (editable && rows.length === 1 && !rows[0].id) { dirty = false; save.disabled = true; d.clean(); }
        d.focusFirst();
      }, e => {
        clear(box).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.message}));
      });
    }

    /* ── Line dialog (add / edit / read) ─────────────────────────────────── */
    function parseMoney(input, label) {
      const raw = input.value.replace(/[$,\s]/g, '').replace(/^−/, '-');
      if (raw === '') return null;
      if (!/^-?(\d+(\.\d{0,2})?|\.\d{1,2})$/.test(raw)) {
        const err = new Error(label + ' is not a valid amount.');
        err.input = input;
        throw err;
      }
      return Math.round(parseFloat(raw) * 100) / 100;
    }
    const moneyIn = v => (v == null ? '' : (+v).toFixed(2));

    function lineDialog(line) {
      const isNew = !line;
      const editable = canBudgetEdit();
      if (isNew && !editable) return;
      const d = PM.dialog({title: isNew ? 'New budget line' : 'Budget line', wide: true, noDirtyGuard: !editable});
      const listId = 'pm-cats-' + (++fieldSeq);
      const cats = Array.from(new Set((data ? data.lines : []).map(l => l.category)
        .concat(data && Array.isArray(data.categories) ? data.categories.filter(c => !isUncat(c)).map(c => c.name) : []).filter(Boolean)));
      const fromWs = !!(line && line.from_worksheet);
      const mk = (val, max, extra) => h('input', Object.assign({type: 'text', class: 'field-input', maxLength: max, autocomplete: 'off',
                                                                readOnly: !editable, value: val || ''}, extra || {}));
      const f = {
        category: mk(line && line.category, 120, {list: listId, placeholder: 'e.g. Production'}),
        description: mk(line && line.description, 10000),
        estimate: mk(moneyIn(line && line.estimate), 20, {inputmode: 'decimal', placeholder: '0.00', class: 'field-input pm-b-money',
                                                          readOnly: !editable || fromWs}),
        committed: mk(moneyIn(line && line.committed), 20, {inputmode: 'decimal', placeholder: '0.00', class: 'field-input pm-b-money'}),
        actual: mk(moneyIn(line && line.actual), 20, {inputmode: 'decimal', placeholder: '0.00', class: 'field-input pm-b-money'}),
        contact: select([{value: '', label: 'None'}].concat(PM.state.contacts.map(c => ({value: c.id, label: c.name + (c.company ? ' — ' + c.company : '')}))),
                        line && line.contact_id, {disabled: !editable}),
        task: select([{value: '', label: 'None'}].concat(PM.taskGroups().filter(g => g.tasks.length).map(g => ({
                        group: g.name || 'No group', items: g.tasks.map(t => ({value: t.id, label: t.title}))}))),
                     line && line.task_id, {disabled: !editable}),
        notes: h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 10000, readOnly: !editable}),
        why: mk('', 4000, {placeholder: 'e.g. Revised quote from the vendor'}),
      };
      f.notes.value = (line && line.notes) || '';
      d.body.append(
        field('Description', f.description, {required: true}),
        h('div', {class: 'form-row cols-2'}, field('Category', f.category), field('Contact', f.contact)),
        h('datalist', {id: listId}, cats.map(c => h('option', {value: c}))),
        h('div', {class: 'form-row cols-3'},
          field('Estimate', f.estimate, {hint: fromWs ? 'From its worksheet — edit the worksheet or switch it off' : 'What you expect it to cost'}),
          field('Committed', f.committed, {hint: 'Signed or ordered'}),
          field('Actual', f.actual, {hint: 'Paid so far'})),
        field('Task', f.task),
        field('Notes', f.notes));
      if (!isNew && (editable || +line.worksheet_count > 0)) {
        const n = +line.worksheet_count || 0;
        d.body.appendChild(h('div', {class: 'pm-b-wsline'},
          h('span', {class: 'pm-note', text: n ? 'Worksheet: ' + plural(n, 'row') + (fromWs ? ' — the estimate is its total.' : '.')
                                                : 'No worksheet yet — show the work behind this number (qty × units × rate).'}),
          h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: n ? 'Open worksheet' : 'Start a worksheet',
                       onclick: () => { d.ask().then(closed => { if (closed) worksheetDialog(line); }); }})));
      }
      if (!isNew && editable) {
        d.body.appendChild(field('Why are you changing it? (optional)', f.why, {hint: 'Kept with the change in this line’s history.'}));
      }
      if (!isNew) {
        const v = variance(line.variance);
        if (v && v.over) d.body.prepend(h('div', {class: 'pm-banner pm-banner-warn', role: 'status'},
          h('span', null, h('strong', {text: v.text + '.'}), ' What is committed or paid is above the estimate.')));
      }

      const save = h('button', {type: 'button', class: 'btn btn-primary', text: isNew ? 'Add line' : 'Save'});
      const go = () => {
        if (!canBudgetEdit()) return;
        let v;
        try {
          v = {category: f.category.value.trim(), description: f.description.value.trim(),
               estimate: fromWs ? (line.estimate == null ? null : line.estimate) : parseMoney(f.estimate, 'Estimate'),
               committed: parseMoney(f.committed, 'Committed'),
               actual: parseMoney(f.actual, 'Actual'),
               contact_id: f.contact.value ? +f.contact.value : null, task_id: f.task.value ? +f.task.value : null,
               notes: f.notes.value.trim()};
        } catch (e) { PM.toast(e.message, true); if (e.input) e.input.focus(); return; }
        if (!v.description) { PM.toast('Give the line a description.', true); f.description.focus(); return; }
        let call;
        if (isNew) call = PM.api('POST', '/budget/lines', v);
        else {
          const ch = {};
          Object.keys(v).forEach(k => {
            if (k === 'estimate' && fromWs) return;    // the worksheet owns it (the server refuses a change too)
            const old = (k === 'contact_id' || k === 'task_id' || k === 'estimate' || k === 'committed' || k === 'actual')
              ? (line[k] == null ? null : line[k]) : (line[k] || '');
            if (v[k] !== old) ch[k] = v[k];
          });
          if (!Object.keys(ch).length) { d.close(); return; }
          if (f.why.value.trim()) ch.note = f.why.value.trim();
          call = PM.api('PUT', '/budget/lines/' + line.id, ch);
        }
        busy(save, call).then(resp => {
          d.close();
          PM.toast(isNew ? '✓ Line added' : '✓ Saved');
          wrote(resp, isNew);
          load();
        }, say);
      };
      save.addEventListener('click', go);
      ['category', 'description', 'estimate', 'committed', 'actual', 'why'].forEach(k =>
        f[k].addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } }));
      if (!isNew) {
        const left = h('div', {class: 'pm-foot-left'},
          h('button', {type: 'button', class: 'btn btn-ghost', text: 'History', onclick: () => historyDialog(line)}));
        if (editable) left.appendChild(h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Delete',
          onclick: () => deleteLine(line).then(ok => { if (ok) d.close(); })}));
        d.footer.appendChild(left);
      }
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-ghost', text: editable ? 'Cancel' : 'Close', onclick: () => d.ask()}));
      if (editable) d.footer.appendChild(save);
    }

    function deleteLine(line) {
      if (!canBudgetEdit()) return Promise.resolve(false);
      return PM.confirm('Delete the budget line “' + line.description + '”? Its sources and history go with it. It cannot be restored.', 'Delete').then(ok => {
        if (!ok) return false;
        return PM.api('DELETE', '/budget/lines/' + line.id).then(resp => {
          PM.toast('✓ Line deleted');
          wrote(resp, true);
          load();
          return true;
        }, e => { say(e); return false; });
      });
    }

    /* ── History ─────────────────────────────────────────────────────────── */
    const FIELD_LABEL = {estimate: 'Estimate', committed: 'Committed', actual: 'Actual', category: 'Category',
                         description: 'Description', notes: 'Notes'};
    function historyDialog(line) {
      const d = PM.dialog({title: 'History — ' + line.description, wide: true, noDirtyGuard: true});
      const box = h('div', {class: 'pm-b-hist'}, h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
      d.body.appendChild(box);
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
      const val = (field_, v) => {
        if (v == null || v === '') return '(empty)';
        if (field_ === 'estimate' || field_ === 'committed' || field_ === 'actual') return PM.money(parseFloat(v));
        return '“' + v + '”';
      };
      PM.api('GET', '/budget/lines/' + line.id + '/history').then(j => {
        clear(box);
        const rows = j.history || [];
        if (!rows.length) {
          box.appendChild(h('p', {class: 'pm-empty', text: 'Nothing has changed since this line was added.'}));
          return;
        }
        rows.forEach(r => {
          box.appendChild(h('div', {class: 'pm-b-hrow'},
            h('div', {class: 'pm-b-hhead'}, h('strong', {text: r.actor}), h('time', {text: fmtWhen(r.at)})),
            h('div', {class: 'pm-b-hchange'}, h('span', {class: 'pm-section-label', text: FIELD_LABEL[r.field] || r.field}),
              h('span', {class: 'old', text: val(r.field, r.old_value)}), h('span', {'aria-label': 'changed to', text: '→'}),
              h('span', {class: 'new', text: val(r.field, r.new_value)})),
            r.note ? h('div', {class: 'pm-b-hwhy'}, h('span', {class: 'pm-section-label', text: 'Why'}), ' ', r.note) : null));
        });
      }, e => { clear(box).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.message})); });
    }

    /* ── Sources ─────────────────────────────────────────────────────────── */
    function removeSource(s) {
      if (!canBudgetEdit()) return Promise.resolve(false);
      return PM.confirm(s.kind === 'file' ? 'Remove this source from the line? The file itself stays in Files.' : 'Remove this source from the line?', 'Remove').then(ok => {
        if (!ok) return false;
        return PM.api('DELETE', '/budget/sources/' + s.id).then(resp => { PM.toast('✓ Source removed'); wrote(resp); load(); return true; },
                                                                e => { say(e); return false; });
      });
    }
    function noteSource(s) {
      const d = PM.dialog({title: s.label || 'Source note', noDirtyGuard: true});
      d.body.append(h('div', {class: 'pm-ro-val pm-b-notebody', text: s.body || '(no text)'}),
                    h('p', {class: 'pm-note', text: 'Added by ' + byWhen(s.creator || 'someone', s.at)}));
      if (canBudgetEdit()) {
        d.footer.appendChild(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Remove',
          onclick: () => removeSource(s).then(ok => { if (ok) d.close(); })})));
      }
      d.footer.appendChild(h('button', {type: 'button', class: 'btn btn-primary', text: 'Close', onclick: () => d.close()}));
    }

    function addSource(line) {
      if (!canBudgetEdit()) return;
      const d = PM.dialog({title: 'Add a source — ' + line.description, wide: true});
      const MODES = [['upload', 'Upload a file'], ['file', 'A project file'], ['note', 'A note'], ['link', 'A link']];
      let mode = 'upload', picked = null, files = null;
      const seg = h('div', {class: 'pm-seg pm-b-modes', role: 'group', 'aria-label': 'Kind of source'});
      const body = h('div', {class: 'pm-b-srcform'});
      const save = h('button', {type: 'button', class: 'btn btn-primary', text: 'Add source'});
      const fileIn = h('input', {type: 'file', class: 'field-input'});
      const prog = h('p', {class: 'pm-note', role: 'status'});
      const label = h('input', {type: 'text', class: 'field-input', maxLength: 120, autocomplete: 'off'});
      const text = h('textarea', {class: 'field-input field-textarea', rows: 5, maxLength: 4000});
      const url = h('input', {type: 'url', class: 'field-input', maxLength: 500, autocomplete: 'off', placeholder: 'https://', inputmode: 'url'});
      const filter = h('input', {type: 'search', class: 'field-input', placeholder: 'Filter files…', 'aria-label': 'Filter files', autocomplete: 'off'});
      const pickList = h('div', {class: 'pm-list pm-b-pick', role: 'listbox', 'aria-label': 'Project files'});

      function drawPick() {
        clear(pickList);
        if (!files) { pickList.appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'})); return; }
        const needle = filter.value.trim().toLowerCase();
        const list = files.filter(x => !needle || (x.title + ' ' + (x.current ? x.current.filename : '') + ' ' + x.folder).toLowerCase().indexOf(needle) >= 0);
        if (!list.length) { pickList.appendChild(h('p', {class: 'pm-empty', text: files.length ? 'No files match.' : 'This project has no files yet.'})); return; }
        list.forEach(x => {
          const on = picked === x.id;
          pickList.appendChild(h('button', {type: 'button', class: 'pm-row' + (on ? ' is-picked' : ''), role: 'option', 'aria-selected': on ? 'true' : 'false',
            onclick: () => { picked = x.id; drawPick(); }},
            kindTile(x.current ? x.current.kind : 'other'),
            h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: x.title}),
              h('span', {class: 'pm-row-sub', style: 'display:block', text: [x.folder, x.current ? 'version ' + x.current.version : ''].filter(Boolean).join(' · ')})),
            x.budget_only ? h('span', {class: 'pm-badge pm-badge-warn', text: 'Budget only'}) : null,
            on ? h('span', {class: 'pm-badge pm-badge-accent', text: 'Picked'}) : null));
        });
      }
      filter.addEventListener('input', drawPick);

      function drawMode() {
        Array.from(seg.children).forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === mode ? 'true' : 'false'));
        clear(body);
        if (mode === 'upload') {
          body.append(field('File', fileIn),
            h('div', {class: 'pm-banner', role: 'note'}, h('span', {text: 'Added to Files as “Budget only” — visible only to people who can see the budget.'})),
            prog);
        } else if (mode === 'file') {
          body.append(filter, pickList, h('p', {class: 'pm-note', text: 'The line keeps the version that is current now, even if the file gets a newer one later.'}));
          if (!files) PM.api('GET', '/files').then(j => { files = j.files || []; drawPick(); }, e => { files = []; drawPick(); say(e); });
          drawPick();
        } else if (mode === 'note') {
          body.append(field('Label', label, {hint: 'e.g. Phone quote, 12 Nov'}), field('Note', text));
        } else {
          body.append(field('Label', label, {hint: 'Shown on the chip instead of the address'}), field('Link', url, {required: true}));
        }
        d.focusFirst();
      }
      MODES.forEach(m => seg.appendChild(h('button', {type: 'button', class: 'pm-seg-btn', data: {mode: m[0]}, text: m[1],
        onclick: () => { mode = m[0]; drawMode(); }})));
      d.body.append(seg, body);

      const done = resp => {
        d.close();
        PM.toast('✓ Source added');
        wrote(resp, mode === 'upload');
        load();
      };
      save.addEventListener('click', () => {
        if (!canBudgetEdit()) return;
        if (mode === 'upload') {
          const f0 = fileIn.files && fileIn.files[0];
          if (!f0) { PM.toast('Choose a file to upload.', true); fileIn.focus(); return; }
          const fd = new FormData();
          fd.append('file', f0);
          fd.append('line_id', String(line.id));
          prog.textContent = 'Uploading…';
          busy(save, uploadOne(fd, p => { prog.textContent = 'Uploading… ' + Math.round(p * 100) + '%'; })).then(done, e => { prog.textContent = e.message; say(e); });
        } else if (mode === 'file') {
          if (!picked) { PM.toast('Pick a file.', true); return; }
          busy(save, PM.api('POST', '/budget/lines/' + line.id + '/sources', {kind: 'file', file_id: picked})).then(done, say);
        } else if (mode === 'note') {
          if (!text.value.trim() && !label.value.trim()) { PM.toast('Write the note.', true); text.focus(); return; }
          busy(save, PM.api('POST', '/budget/lines/' + line.id + '/sources', {kind: 'note', label: label.value.trim(), body: text.value.trim()})).then(done, say);
        } else {
          const u = url.value.trim();
          if (!httpUrl(u)) { PM.toast('Links must start with http:// or https://.', true); url.focus(); return; }
          busy(save, PM.api('POST', '/budget/lines/' + line.id + '/sources', {kind: 'link', label: label.value.trim(), url: u})).then(done, say);
        }
      });
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => d.ask()}), save);
      drawMode();
    }

    /* ── From linked shows (on demand, never stored) ─────────────────────── */
    const SHOW_COLS = [['assets', 'Assets', 'assets'], ['external', 'External rentals', 'assets'], ['piano', 'Piano', 'piano'],
                       ['labor_estimate', 'Labor estimate', 'labor'], ['labor_actual', 'Labor actual', 'labor']];
    function loadShows() {
      if (showsBusy || !PM.can.budget) return;
      showsBusy = true; showsErr = '';
      drawShows();
      PM.api('GET', '/budget/shows').then(j => { shows = j; }, e => { showsErr = e.message; }).then(() => { showsBusy = false; drawShows(); });
    }
    function drawShows() {
      if (!showsBox) return;
      keepFocus(showsBox, () => {
        clear(showsBox);
        if (showsBusy) { showsBox.appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading the figures…'})); return; }
        if (!shows) {
          const n = PM.state.shows.length;
          add(showsBox, [
            h('p', {class: 'pm-note', text: n ? 'Costs of the linked shows (assets, external rentals, piano and labor), read from each show. They aren’t added to this budget.'
                                              : 'No shows are linked to this project. Link one on the Overview tab to see its costs here.'}),
            showsErr ? h('p', {class: 'pm-note pm-b-err', role: 'alert', text: showsErr}) : null,
            n ? h('div', null, h('button', {type: 'button', class: 'btn btn-ghost btn-sm', data: {fk: 'ls'},
                                            text: 'Show costs from ' + plural(n, 'linked show'), onclick: loadShows})) : null]);
          return;
        }
        const can = shows.can || {};
        const cols = SHOW_COLS.filter(c => can[c[2]]);
        const hidden = ['assets', 'labor', 'piano'].filter(k => !can[k]);
        if (!cols.length) {
          // Everything is hidden from this person: say why, show no numbers.
          showsBox.appendChild(h('p', {class: 'pm-note', text: 'Show costs appear for people with Reports access to assets, labor or piano.'}));
          return;
        }
        if (!shows.shows.length) {
          showsBox.appendChild(h('p', {class: 'pm-note', text: 'No linked shows that you can open.'}));
        } else {
          const cell = (s, c) => {
            const v = s[c[0]];
            if (v == null) {
              const why = c[0] === 'labor_actual' && !s.settled ? 'Not settled' : 'Not available';
              return h('td', {class: 'pm-b-num pm-b-na', text: why});
            }
            return num(v);
          };
          const table = h('table', {class: 'data-table pm-b-table pm-b-shows'},
            h('thead', null, h('tr', null, h('th', {scope: 'col', text: 'Show'}), cols.map(c => h('th', {scope: 'col', class: 'pm-b-num', text: c[1]})))),
            h('tbody', null, shows.shows.map(s => h('tr', null,
              h('th', {scope: 'row'}, h('a', {href: '/shows/' + (+s.show_id), target: '_blank', rel: 'noopener', text: s.name})),
              cols.map(c => cell(s, c))))),
            h('tfoot', null, h('tr', {class: 'pm-b-total'}, h('th', {scope: 'row', text: 'Total'}),
              cols.map(c => num(shows.totals ? shows.totals[c[0]] : null)))));
          showsBox.appendChild(h('div', {class: 'pm-scroll-x pm-b-scroll'}, table));
        }
        if (hidden.length) {
          const names = {assets: 'assets and external rentals', labor: 'labor', piano: 'piano'};
          showsBox.appendChild(h('p', {class: 'pm-note', text: 'Not shown: ' + hidden.map(k => names[k]).join(', ') +
            ' — those figures need Reports access you don’t have.'}));
        }
        showsBox.appendChild(h('div', {class: 'pm-b-showsfoot'},
          h('span', {class: 'pm-note', text: 'Labor actual appears once a show is settled. These figures are not part of the totals above.'}),
          h('button', {type: 'button', class: 'btn btn-ghost btn-xs', text: 'Refresh', data: {fk: 'lsr'}, onclick: loadShows})));
      });
    }

    /* ── Invoice / quote (read-only: nothing is stored) ──────────────────── */
    // Options travel as ids, dates and enums in the preview's query string;
    // the free text (number, bill-to, notes) goes ONLY in the body of the
    // PDF's POST (projects_docs_module._routes_invoice) — never in a URL,
    // never in localStorage.
    const INV_BASIS = [
      ['estimate', 'Estimate', 'Each line’s estimate. Shows at their labor estimate.'],
      ['forecast', 'Forecast (larger of committed / paid)', 'Each line’s committed or paid amount, whichever is larger. Shows at settled labor, else the labor estimate.'],
      ['actual', 'Actual (paid so far)', 'What was actually paid on each line. Shows bill labor only once settled.']];
    const INV_DEFAULT = {quote: 'estimate', invoice: 'actual'};
    function invoiceDialog() {
      if (!PM.can.budget) return;
      // Option clicks are not "unsaved changes", but the free text (number,
      // bill to, notes) is never stored anywhere: closing with any of it
      // typed asks first.
      let num = null, billTo = null, notes = null, printed = '\u0000\u0000';
      const textNow = () => [num, billTo, notes].map(x => (x ? x.value.trim() : '')).join('\u0000');
      // Typed and not yet put on a downloaded PDF.
      const typed = () => textNow() !== printed && textNow() !== '\u0000\u0000';
      const d = PM.dialog({title: 'Invoice / quote', wide: true, noDirtyGuard: true,
                           askClose: () => typed()
                             ? PM.confirm('Close and lose the number, bill-to and notes you typed? They are not saved anywhere.', 'Discard')
                             : Promise.resolve(true)});
      const today = typeof window.localTodayIso === 'function' ? window.localTodayIso() : '';
      const o = {doc: 'quote', basis: 'estimate', scope: 'all', group: 'category', rule: 'finish',
                 unassigned: false, shows: true, tasks: new Set(),
                 start: today ? today.slice(0, 8) + '01' : '', end: ''};
      if (today) {                       // default range: this calendar month
        const [y, m] = today.split('-').map(Number);
        o.end = window.localIsoDate(new Date(y, m, 0));
      }
      let seq = 0, timer = null;
      const seg = (name, items, cur, on) => {
        const g = h('div', {class: 'pm-seg pm-b-iseg', role: 'group', 'aria-label': name});
        items.forEach(it => g.appendChild(h('button', {type: 'button', class: 'pm-seg-btn', text: it[1], data: {v: it[0]},
          'aria-pressed': it[0] === cur ? 'true' : 'false',
          onclick: () => { Array.from(g.children).forEach(b => b.setAttribute('aria-pressed', b.dataset.v === it[0] ? 'true' : 'false')); on(it[0]); }})));
        return g;
      };
      const basisSel = select(INV_BASIS.map(b => ({value: b[0], label: b[1]})), o.basis);
      const basisHelp = h('p', {class: 'pm-note'});
      const syncBasisHelp = () => { const b = INV_BASIS.find(x => x[0] === o.basis); basisHelp.textContent = b ? b[2] : ''; };
      basisSel.addEventListener('change', () => { o.basis = basisSel.value; syncBasisHelp(); refresh(); });
      const docSeg = seg('Document type', [['quote', 'Quote'], ['invoice', 'Invoice']], o.doc, v => {
        o.doc = v; o.basis = INV_DEFAULT[v]; basisSel.value = o.basis; syncBasisHelp(); refresh();
      });
      const scopeBox = h('div', {class: 'pm-b-iscope'});
      const scopeSeg = seg('What it covers', [['all', 'Whole project'], ['tasks', 'Selected tasks'], ['range', 'Date range']], o.scope, v => {
        o.scope = v; drawScope(); refresh();
      });
      const groupSel = select([{value: 'category', label: 'Category'}, {value: 'task', label: 'Task'}], o.group);
      groupSel.addEventListener('change', () => { o.group = groupSel.value; refresh(); });
      const nShows = (PM.state.shows || []).length;
      const showsCb = h('input', {type: 'checkbox', checked: o.shows && nShows > 0, disabled: !nShows});
      if (!nShows) o.shows = false;
      showsCb.addEventListener('change', () => { o.shows = showsCb.checked; refresh(); });
      const unCb = h('input', {type: 'checkbox', checked: o.unassigned});
      unCb.addEventListener('change', () => { o.unassigned = unCb.checked; refresh(); });
      const showsHelp = h('p', {class: 'pm-note'});
      num = h('input', {type: 'text', class: 'field-input', maxLength: 60, autocomplete: 'off', placeholder: 'e.g. 2026-014'});
      billTo = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 4000});
      notes = h('textarea', {class: 'field-input field-textarea', rows: 3, maxLength: 4000});
      const preview = h('div', {class: 'pm-b-iprev', role: 'status', 'aria-live': 'polite'});
      const pdfBtn = h('button', {type: 'button', class: 'btn btn-primary', text: 'Download PDF'});

      // Scope details: the task picker or the range.
      const filter = h('input', {type: 'search', class: 'field-input', placeholder: 'Filter tasks…', 'aria-label': 'Filter tasks', autocomplete: 'off'});
      const pick = h('div', {class: 'pm-list pm-b-ipick', role: 'group', 'aria-label': 'Tasks'});
      const pickCount = h('span', {class: 'pm-note'});
      const from = h('input', {type: 'date', class: 'field-input', value: o.start});
      const to = h('input', {type: 'date', class: 'field-input', value: o.end});
      const ruleSel = select([{value: 'finish', label: 'Finishes in the range'}, {value: 'overlap', label: 'Has any day in the range'}], o.rule);
      from.addEventListener('change', () => { o.start = from.value; refresh(); });
      to.addEventListener('change', () => { o.end = to.value; refresh(); });
      ruleSel.addEventListener('change', () => { o.rule = ruleSel.value; refresh(); });
      filter.addEventListener('input', drawPick);
      const span = t => {
        const a = t.start_date || t.due_date, b = t.due_date || t.start_date;
        if (!a) return 'No dates';
        return a === b ? PM.fmtDate(a) : PM.fmtDate(a) + ' – ' + PM.fmtDate(b);
      };
      function drawPick() {
        clear(pick);
        const needle = filter.value.trim().toLowerCase();
        let any = false;
        PM.taskGroups().forEach(g => {
          const list = g.tasks.filter(t => !needle || t.title.toLowerCase().indexOf(needle) >= 0);
          if (!list.length) return;
          any = true;
          if (g.name) pick.appendChild(h('div', {class: 'pm-section-label pm-b-ipick-g', text: g.name}));
          list.forEach(t => {
            const cb = h('input', {type: 'checkbox', checked: o.tasks.has(t.id)});
            cb.addEventListener('change', () => { if (cb.checked) o.tasks.add(t.id); else o.tasks.delete(t.id); countPick(); refresh(); });
            pick.appendChild(h('label', {class: 'pm-row pm-pick-row'}, cb,
              h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: t.title}),
                h('span', {class: 'pm-row-sub', style: 'display:block', text: span(t)}))));
          });
        });
        if (!any) pick.appendChild(h('p', {class: 'pm-empty', text: PM.state.tasks.length ? 'No tasks match.' : 'This project has no tasks yet.'}));
        countPick();
      }
      function countPick() {
        // Only ids of tasks that still exist count (one may have been deleted).
        Array.from(o.tasks).forEach(id => { if (!PM.taskById(id)) o.tasks.delete(id); });
        pickCount.textContent = o.tasks.size ? plural(o.tasks.size, 'task') + ' picked' : 'No tasks picked';
      }
      const unRow = h('label', {class: 'pm-check'}, unCb, 'Also include budget lines without a task');
      function drawScope() {
        clear(scopeBox);
        if (o.scope === 'tasks') {
          scopeBox.append(h('div', {class: 'pm-b-ipick-head'}, filter, pickCount), pick, unRow);
          drawPick();
          showsHelp.textContent = 'Shows: linked shows created from or linked to a picked task.';
        } else if (o.scope === 'range') {
          scopeBox.append(h('div', {class: 'form-row cols-3'}, field('From', from), field('To', to), field('A task or show counts when it', ruleSel)),
            h('p', {class: 'pm-note', text: 'A task runs from its start to its due date; tasks and shows with no dates are left out. ' +
              'For back-to-back invoices, use “Finishes in the range” — it never bills anything twice.'}),
            unRow,
            h('p', {class: 'pm-note', text: 'Budget lines without a task have no date: if included, they’re billed again on every range invoice.'}));
          showsHelp.textContent = 'Shows: linked shows whose dates (load-in to load-out and performances) meet the same rule.';
        } else {
          scopeBox.appendChild(h('p', {class: 'pm-note', text: 'Every budget line, with or without a task.'}));
          showsHelp.textContent = 'Shows: every linked show you can open.';
        }
      }

      function params() {
        const q = new URLSearchParams();
        q.set('doc', o.doc); q.set('basis', o.basis); q.set('scope', o.scope); q.set('group', o.group);
        q.set('shows', o.shows ? '1' : '0');
        if (o.scope !== 'all') q.set('unassigned', o.unassigned ? '1' : '0');
        if (o.scope === 'tasks') q.set('tasks', Array.from(o.tasks).sort((a, b) => a - b).join(','));
        if (o.scope === 'range') { q.set('rule', o.rule); if (o.start) q.set('start', o.start); if (o.end) q.set('end', o.end); }
        return q;
      }
      function ready() {
        if (o.scope === 'tasks' && !o.tasks.size) return 'Pick at least one task.';
        if (o.scope === 'range') {
          if (!o.start && !o.end) return 'Give the range a start or an end date.';
          if (o.start && o.end && o.end < o.start) return 'The range ends before it starts.';
        }
        return '';
      }
      function refresh() {
        clearTimeout(timer);
        const my = ++seq;
        const why = ready();
        pdfBtn.disabled = !!why;
        if (why) { clear(preview).appendChild(h('p', {class: 'pm-note', text: why})); return; }
        clear(preview).appendChild(h('p', {class: 'pm-loading', text: 'Working out the totals…'}));
        timer = setTimeout(() => {
          PM.api('GET', '/budget/invoice?' + params().toString()).then(j => { if (my === seq) drawPreview(j); },
            e => { if (my !== seq) return; pdfBtn.disabled = true; clear(preview).appendChild(h('p', {class: 'pm-note pm-b-err', role: 'alert', text: e.message})); });
        }, 250);
      }
      function drawPreview(j) {
        pdfBtn.disabled = false;
        const row = (label, sub, value, cls) => h('div', {class: 'pm-b-irow' + (cls ? ' ' + cls : '')},
          h('span', {class: 'l'}, label, sub ? h('span', {class: 'pm-note', text: ' · ' + sub}) : null), h('span', {class: 'v', text: value}));
        const box = clear(preview);
        box.appendChild(h('div', {class: 'pm-b-ihead'}, h('strong', {text: j.doc_label}), ' · ', j.scope_text, ' · ', j.basis_label));
        const groups = h('div', {class: 'pm-b-igroups'});
        (j.groups || []).forEach(g => groups.appendChild(row(g.name, plural(g.lines.length, 'line') + (g.sub ? ' · ' + g.sub : ''), g.total_text)));
        if (!(j.groups || []).length) groups.appendChild(h('p', {class: 'pm-note', text: 'No budget lines in this selection.'}));
        box.appendChild(groups);
        box.appendChild(row('Budget lines', plural(j.line_count, 'line'), j.lines_total_text, 'is-sub'));
        if (j.include_shows) {
          (j.shows || []).forEach(s => box.appendChild(row(s.name, [s.dates, s.labor_note].filter(Boolean).join(' · '), s.total_text, 'is-show')));
          const ns = (j.shows || []).length;
          box.appendChild(row('Show costs', ns ? plural(ns, 'show') : 'no linked show in this selection', j.shows_total_text, 'is-sub'));
        }
        box.appendChild(row(j.doc === 'quote' ? 'Quote total' : 'Total due', '', j.total_text, 'is-total'));
        if ((j.notes || []).length) box.appendChild(h('ul', {class: 'pm-b-inotes'}, j.notes.map(n => h('li', {text: n}))));
      }

      // The PDF: a POST form to a new tab, so the free text stays out of the URL.
      pdfBtn.addEventListener('click', () => {
        if (ready() || !PM.can.budget) return;
        const f = document.createElement('form');
        f.method = 'POST';
        f.action = '/projects/' + (+PM.pid) + '/budget/invoice.pdf';
        f.target = '_blank';
        f.className = 'no-prefetch';
        f.hidden = true;
        const put = (k, v) => { const i = document.createElement('input'); i.type = 'hidden'; i.name = k; i.value = v; f.appendChild(i); };
        params().forEach((v, k) => put(k, v));
        put('number', num.value.trim());
        put('bill_to', billTo.value.trim());
        put('notes', notes.value.trim());
        printed = textNow();
        document.body.appendChild(f);
        try { f.submit(); } finally { f.remove(); }
      });

      d.body.append(
        h('div', {class: 'form-row cols-2'}, field('Document', docSeg), field('Figures', basisSel)),
        basisHelp,
        field('Covers', scopeSeg),
        scopeBox,
        h('div', {class: 'form-row cols-2'}, field('Group lines by', groupSel),
          h('div', {class: 'field-group'}, h('label', {class: 'pm-check pm-b-ishows'}, showsCb,
            nShows ? 'Include costs of linked shows' : 'Include costs of linked shows (none linked)'), showsHelp)),
        h('div', {class: 'pm-section-label pm-b-ipv', text: 'Preview'}), preview,
        h('details', {class: 'pm-b-itext'}, h('summary', {text: 'Printed details (optional)'}),
          h('p', {class: 'pm-note', text: 'Printed on the PDF only — not saved anywhere.'}),
          h('div', {class: 'form-row cols-2'}, field('Number', num), h('div')),
          field('Prepared for / bill to', billTo), field('Notes', notes)));
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Close', onclick: () => d.ask()}), pdfBtn);
      syncBasisHelp();
      drawScope();
      refresh();
      d.focusFirst();
    }

    budgetChanged = () => { if (pane && PM.activeTab === 'budget') load(); };
    onState(own => {
      if (!pane || PM.activeTab !== 'budget' || !PM.can.budget) return;
      draw();                                   // names (contacts, tasks) and my rights may have changed
      if (!shows) drawShows();
      if (!own) load();
    });
    return {
      mount,
      show(params) {
        target = (params && params.line) || null;
        load().then(focusTarget);
      },
      hide() { target = null; },
    };
  })());

  /* ═══ Tab: Files ══════════════════════════════════════════════════════ */
  PM.registerTab('files', (function () {
    let pane = null, listBox = null, queueBox = null, q = null, archBtn = null, upBtn = null, picker = null, verPicker = null;
    let files = null, seq = 0, latest = null, archived = false, verFor = null, dragDepth = 0;
    const queue = [];                 // {name, size, state: wait|up|done|err, pct, msg, file, folder, fileId}
    let pumping = false;

    const fileById = id => (files || []).find(f => f.id === +id) || null;

    function mount(el) {
      pane = el;
      q = h('input', {type: 'search', class: 'field-input', placeholder: 'Filter files…', 'aria-label': 'Filter files', autocomplete: 'off'});
      q.addEventListener('input', draw);
      archBtn = h('button', {type: 'button', class: 'pm-toggle', 'aria-pressed': 'false', text: 'Archived', data: {fk: 'arch'},
                             title: 'Show the files that were archived', onclick: () => { archived = !archived; files = null; draw(); load(); }});
      picker = h('input', {type: 'file', multiple: true, hidden: true, 'aria-hidden': 'true', tabIndex: -1});
      picker.addEventListener('change', () => { enqueue(picker.files, ''); picker.value = ''; });
      verPicker = h('input', {type: 'file', hidden: true, 'aria-hidden': 'true', tabIndex: -1});
      verPicker.addEventListener('change', () => {
        const f = verPicker.files && verPicker.files[0];
        verPicker.value = '';
        if (f && verFor) { queue.push({name: f.name, size: f.size, state: 'wait', pct: 0, msg: '', file: f, folder: '', fileId: verFor}); drawQueue(); pump(); }
        verFor = null;
      });
      upBtn = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Upload files', data: {fk: 'up'}, onclick: () => { if (PM.can.edit) picker.click(); }});
      queueBox = h('div', {class: 'pm-up-queue', hidden: true, 'aria-live': 'polite'});
      listBox = h('div', {class: 'pm-f-list'});
      pane.append(h('div', {class: 'pm-toolbar'}, q, archBtn, h('div', {class: 'pm-toolbar-right'}, upBtn)), picker, verPicker, queueBox, listBox);
      listBox.appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));

      // Drag-and-drop onto the list. Only a drag that carries FILES counts
      // (not a dragged link or text), and only for people who can edit.
      const hasFiles = e => !!(e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0);
      const dropOk = () => PM.can.edit && !archived;
      pane.addEventListener('dragenter', e => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragDepth++;
        if (dropOk()) pane.classList.add('is-drop');
      });
      pane.addEventListener('dragover', e => {
        if (!hasFiles(e)) return;
        e.preventDefault();                       // never let the browser open the dropped file
        e.dataTransfer.dropEffect = dropOk() ? 'copy' : 'none';
        const g = e.target.closest ? e.target.closest('.pm-f-group') : null;
        Array.from(listBox.querySelectorAll('.pm-f-group.is-drop')).forEach(n => { if (n !== g) n.classList.remove('is-drop'); });
        if (g && dropOk()) g.classList.add('is-drop');
      });
      const endDrag = () => {
        dragDepth = 0;
        pane.classList.remove('is-drop');
        Array.from(listBox.querySelectorAll('.pm-f-group.is-drop')).forEach(n => n.classList.remove('is-drop'));
      };
      pane.addEventListener('dragleave', e => { if (hasFiles(e) && --dragDepth <= 0) endDrag(); });
      pane.addEventListener('drop', e => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        const g = e.target.closest ? e.target.closest('.pm-f-group') : null;
        endDrag();
        if (!dropOk()) { PM.toast(archived ? 'Leave the Archived view to upload.' : 'You have view-only access to this project.', true); return; }
        enqueue(e.dataTransfer.files, g ? (g.dataset.folder || '') : '');
      });
    }

    /* ── Upload queue: one at a time, each with its own progress ─────────── */
    function enqueue(list, folder) {
      if (!PM.can.edit) return;
      Array.from(list || []).forEach(f => queue.push({name: f.name, size: f.size, state: 'wait', pct: 0, msg: '', file: f, folder: folder || '', fileId: null}));
      drawQueue();
      pump();
    }
    function drawQueue() {
      queueBox.hidden = !queue.length;
      clear(queueBox);
      if (!queue.length) return;
      const active = queue.some(x => x.state === 'wait' || x.state === 'up');
      queueBox.appendChild(h('div', {class: 'pm-up-head'},
        h('span', {class: 'pm-section-label', text: active ? 'Uploading' : 'Uploads'}),
        active ? null : h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Clear', onclick: () => { queue.length = 0; drawQueue(); }})));
      queue.forEach(x => {
        const bar = h('span', {class: 'pm-up-bar', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100',
                               'aria-valuenow': String(Math.round(x.pct * 100)), 'aria-label': 'Upload progress'}, h('span'));
        bar.firstChild.style.width = Math.round(x.pct * 100) + '%';
        const status = x.state === 'wait' ? 'Waiting…' : x.state === 'up' ? 'Uploading ' + Math.round(x.pct * 100) + '%'
                     : x.state === 'done' ? '✓ Uploaded' : x.msg;
        queueBox.appendChild(h('div', {class: 'pm-up-row is-' + x.state},
          h('span', {class: 'pm-up-name', text: x.name}), h('span', {class: 'pm-up-size', text: fmtSize(x.size)}),
          x.state === 'up' || x.state === 'wait' ? bar : null,
          h('span', {class: 'pm-up-status', role: x.state === 'err' ? 'alert' : null, text: status})));
      });
    }
    async function pump() {
      if (pumping) return;
      pumping = true;
      let any = false;
      for (;;) {
        const x = queue.find(i => i.state === 'wait');
        if (!x) break;
        x.state = 'up';
        drawQueue();
        const fd = new FormData();
        fd.append('file', x.file);
        if (x.fileId) fd.append('file_id', String(x.fileId));
        else if (x.folder) fd.append('folder', x.folder);
        try {
          await uploadOne(fd, p => { x.pct = p; drawQueue(); });
          x.state = 'done'; x.pct = 1;
          any = true;
        } catch (e) {
          x.state = 'err';
          x.msg = e.message;                      // the server's own words ("File too large (max 20 MB).")
        }
        x.file = null;
        drawQueue();
      }
      pumping = false;
      if (any) { await wrote(null, true); load(); }
    }

    // A call that a newer one overtook resolves when the NEWEST has drawn.
    function load() {
      if (!pane) return Promise.resolve();
      const my = ++seq, wantArchived = archived;
      latest = (async () => {
        try {
          const j = await PM.api('GET', '/files' + (wantArchived ? '?archived=1' : ''));
          if (my !== seq) return latest;
          files = j.files || [];
          if (!wantArchived) knownFolders = Array.from(new Set(files.map(f => f.folder).filter(Boolean))).sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
          draw();
        } catch (e) {
          if (my !== seq) return latest;
          if (wantArchived && e.status === 403) { archived = false; return load(); }   // no longer an editor
          if (files) return;
          clear(listBox).appendChild(h('div', {class: 'pm-empty', role: 'alert'}, e.message,
            h('div', null, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Retry', onclick: load}))));
        }
      })();
      return latest;
    }

    function row(f) {
      const c = f.current || {};
      const opener = h('button', {type: 'button', class: 'pm-f-title', text: f.title, data: {fk: 'f' + f.id}, onclick: () => openFile(f.id)});
      const tags = h('span', {class: 'pm-f-tags'});
      if (f.budget_only) tags.appendChild(h('span', {class: 'pm-badge pm-badge-warn', text: 'Budget only', title: 'Visible only to people who can see the budget'}));
      if (f.versions > 1) tags.appendChild(h('span', {class: 'pm-badge', text: f.versions + ' versions'}));
      const ftask = f.task_id != null ? PM.taskById(f.task_id) : null;
      if (ftask) tags.appendChild(h('span', {class: 'pm-badge pm-badge-accent', text: 'Task: ' + (ftask.title.length > 40 ? ftask.title.slice(0, 39) + '…' : ftask.title),
        title: 'Delivered on the task “' + ftask.title + '”'}));
      if ((f.used_by_lines || []).length) tags.appendChild(h('span', {class: 'pm-badge pm-badge-accent', text: 'Budget source',
        title: 'A budget line cites this file'}));
      if (c.extract_status === 'error') tags.appendChild(h('span', {class: 'pm-badge pm-badge-muted', text: 'Text not read', title: 'Search will not find this file’s text — open it to try again'}));
      // The row grid is fixed at five columns: the count goes in `tags`,
      // never as a new child of .pm-f-row. Same glyph as a task's.
      if (f.comment_count) tags.appendChild(h('span', {class: 'pm-glyph', role: 'img', text: '💬 ' + f.comment_count,
        title: plural(f.comment_count, 'comment'), 'aria-label': plural(f.comment_count, 'comment')}));
      const acts = h('span', {class: 'pm-f-acts'});
      if (archived) {
        acts.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Restore', data: {fk: 'fr' + f.id},
          onclick: e => busy(e.currentTarget, restoreFile(f)).then(ok => { if (ok) load(); })}));
        if (PM.can.manage) acts.appendChild(h('button', {type: 'button', class: 'btn btn-sm btn-danger-ghost', text: 'Delete forever', data: {fk: 'fp' + f.id},
          onclick: () => purgeFile(f).then(ok => { if (ok) load(); })}));
      } else {
        acts.appendChild(menu('pm-file-row', {file: f.id}, 'File actions'));
      }
      return h('div', {class: 'pm-f-row', data: {file: f.id}},
        kindTile(c.kind),
        h('div', {class: 'pm-f-main'}, opener,
          (c.filename && c.filename !== f.title) ? h('span', {class: 'pm-row-sub pm-f-fn', text: c.filename}) : null, tags.firstChild ? tags : null),
        h('span', {class: 'pm-f-size', text: fmtSize(c.size)}),
        h('span', {class: 'pm-f-who', text: byWhen(c.uploaded_by, c.at)}),
        acts);
    }

    function draw() {
      if (!pane) return;
      upBtn.hidden = !PM.can.edit || archived;
      archBtn.hidden = !PM.can.edit && !archived;
      archBtn.setAttribute('aria-pressed', archived ? 'true' : 'false');
      if (!files) { clear(listBox).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'})); return; }
      const needle = q.value.trim().toLowerCase();
      const list = needle ? files.filter(f => (f.title + ' ' + (f.current ? f.current.filename : '') + ' ' + f.folder).toLowerCase().indexOf(needle) >= 0) : files;
      keepFocus(listBox, () => {
        clear(listBox);
        if (archived) {
          listBox.appendChild(h('p', {class: 'rv-note'}, h('span', {class: 'pm-badge pm-badge-muted', text: 'Archived'}),
            ' Files that were archived. Restore one to bring it back' + (PM.can.manage ? ', or delete it for good.' : '; only the owner can delete one for good.')));
        }
        if (!files.length) {
          listBox.appendChild(h('div', {class: 'form-section'}, h('div', {class: 'pm-empty'},
            archived ? 'Nothing is archived.' : 'No files yet.',
            (!archived && PM.can.edit) ? h('span', {class: 'pm-empty-sub', text: 'Upload quotes, drawings, contracts or e-mails (.eml / .msg) — or drop them anywhere on this tab.'}) : null,
            (!archived && PM.can.edit) ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Upload files', data: {fk: 'up1'},
                                                                    onclick: () => picker.click()})) : null)));
          return;
        }
        if (!list.length) { listBox.appendChild(h('p', {class: 'pm-empty', text: 'No files match that filter.'})); return; }
        // By folder: no folder first, then folders A→Z (the server's order).
        const groups = [], at = {};
        list.forEach(f => {
          const k = f.folder || '';
          if (!(k in at)) { at[k] = groups.length; groups.push({name: k, files: []}); }
          groups[at[k]].files.push(f);
        });
        groups.sort((a, b) => (a.name === '' ? -1 : b.name === '' ? 1 : a.name.toLowerCase().localeCompare(b.name.toLowerCase())));
        groups.forEach(g => {
          listBox.appendChild(h('div', {class: 'form-section pm-f-group', data: {folder: g.name}},
            h('div', {class: 'form-section-header'},
              h('span', null, g.name || 'No folder', ' ', h('span', {class: 'pm-count', text: String(g.files.length)})),
              h('span', {class: 'pm-f-drophint', 'aria-hidden': 'true', text: g.name ? 'Drop to upload into this folder' : 'Drop to upload'})),
            h('div', {class: 'pm-f-rows'}, g.files.map(row))));
        });
      });
    }

    regMenu('pm-file-row', wrap => {
      const f = fileById(wrap.dataset.file);
      if (!f || !f.current) return [];
      const items = [
        {label: 'Open', onSelect: () => openFile(f.id)},
        {label: 'Download', onSelect: () => { window.location.href = fileUrl(f.id, f.current.id, 'download'); }}];
      if (PM.can.edit) {
        items.push({separator: true},
          {label: 'Upload new version…', onSelect: () => { verFor = f.id; verPicker.click(); }},
          {label: 'Rename / move…', onSelect: () => renameDialog(f, () => load())});
        if (PM.can.budget) {
          items.push({label: f.budget_only ? 'Show to everyone on the project' : 'Make budget only',
            title: f.budget_only ? 'Everyone on the project will see this file' : 'Only people who can see the budget will see this file',
            onSelect: () => PM.api('PUT', '/files/' + f.id, {budget_only: !f.budget_only}).then(resp => {
              PM.toast(f.budget_only ? '✓ Visible to everyone on the project' : '✓ Budget only');
              wrote(resp);
              load();
            }, say)});
        }
        items.push({separator: true}, {label: 'Archive…', danger: true, onSelect: () => archiveFile(f).then(ok => { if (ok) load(); })});
      }
      return items;
    });

    filesChanged = () => { if (pane && PM.activeTab === 'files') load(); };
    // A comment posted or deleted in the drawer. The model only: the list is
    // behind an open drawer, and it is reloaded from the server when that
    // closes (filesChanged) — this just keeps the count right if something
    // else redraws first.
    fileCounted = (id, n) => {
      const f = fileById(id);
      if (f) f.comment_count = Math.max(0, (f.comment_count || 0) + n);
    };
    onState(own => {
      if (!pane || PM.activeTab !== 'files') return;
      if (archived && !PM.can.edit) archived = false;
      draw();                                   // my rights may have changed
      if (!own) load();
    });
    return {
      mount,
      show(params) {
        const want = (params && params.file) || null;
        // ?file=<id>&comment=<id> — a mention in a file's thread.
        const comment = (params && params.comment) || null;
        load().then(async () => {
          if (!want) return;
          // Look in the lists first: a link to a file that is gone (or that
          // I may not see) should say so, not ask the server for it.
          let there = !files || !!fileById(want);
          if (!there && (archived || PM.can.edit)) {
            try {
              const j = await PM.api('GET', '/files' + (archived ? '' : '?archived=1'));
              there = (j.files || []).some(f => f.id === want);
            } catch (e) { there = false; }
          }
          if (there) openFile(want, {comment}); else PM.toast('That item no longer exists.', true);
        });
      },
    };
  })());

  /* ═══ Note HTML: rebuilt from the server's allow-list ══════════════════ */
  // The same list project_docs.sanitize_note_html writes from. What the
  // editor sends, and everything pasted or dropped into it, is REBUILT here
  // with createElement — no attribute survives except a link's own three,
  // and nothing is copied as markup. The server sanitizes again and is the
  // authority; this keeps what the person sees equal to what gets stored.
  const N_ALLOWED = new Set(['p', 'br', 'h2', 'h3', 'h4', 'strong', 'b', 'em', 'i', 'u', 's', 'ul', 'ol', 'li', 'blockquote',
                             'code', 'pre', 'hr', 'a', 'table', 'thead', 'tbody', 'tr', 'th', 'td']);
  const N_MAP = {h1: 'h2', h5: 'h4', h6: 'h4', strike: 's', del: 's', tfoot: 'tbody'};
  // Dropped WITH their content (scripts, styles, frames, widgets, pictures).
  const N_DROP = new Set(['script', 'style', 'iframe', 'object', 'embed', 'applet', 'svg', 'math', 'noscript', 'noembed', 'noframes',
                          'template', 'title', 'xmp', 'plaintext', 'audio', 'video', 'canvas', 'frameset', 'select', 'datalist',
                          'img', 'picture', 'source', 'track', 'map', 'area', 'meta', 'link', 'base', 'head', 'input', 'button',
                          'textarea', 'option', 'optgroup']);
  const N_BLOCKISH = new Set(['div', 'section', 'article', 'header', 'footer', 'main', 'nav', 'aside', 'dl', 'dt', 'dd', 'figure',
                              'figcaption', 'address', 'center', 'fieldset', 'form', 'details', 'summary', 'caption', 'legend']);
  const N_BLOCK_SEL = 'p,h1,h2,h3,h4,h5,h6,ul,ol,li,blockquote,pre,hr,table,div,section,article,header,footer,main,nav,aside,dl,figure,address,center,fieldset,form,details';
  const N_INLINE = new Set(['strong', 'b', 'em', 'i', 'u', 's', 'code', 'a', 'br']);
  const XHTML = 'http://www.w3.org/1999/xhtml';
  // The ONE other attribute (3.75.0): data-task="<id>" on these block tags
  // marks a meeting-notes line a task was made from — the mirror of
  // project_docs._TASK_ATTR_TAGS / _TASK_ID_RE (a matched pair: if they
  // differ, the editor's baseline never equals the stored text). Pasted or
  // dropped content never carries one (clipHtml: st.task false) — only
  // "Make task" (markLine) sets it. The real link is pm_tasks.meeting_id.
  const N_TASK_TAGS = new Set(['p', 'li', 'h2', 'h3', 'h4', 'blockquote', 'pre', 'td', 'th']);
  const N_TASK_ID = /^[1-9][0-9]{0,8}$/;
  const taskAttr = (el, tag) => {
    if (!N_TASK_TAGS.has(tag)) return '';
    const v = el.getAttribute('data-task');
    return v != null && N_TASK_ID.test(v) ? String(parseInt(v, 10)) : '';
  };
  const HREF_STRIP = /[\u0000-\u0020\u007f-\u00a0\u1680\u180e\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\ufeff]/g;

  // http / https / mailto with something after it — or ''. (The server's rule.)
  function safeHref(v) {
    const s = String(v || '').replace(HREF_STRIP, '');
    if (!s || s.length > 2000) return '';
    const m = /^(https?:\/\/|mailto:)([\s\S]+)$/i.exec(s);
    if (!m) return '';
    if (m[1].toLowerCase() !== 'mailto:' && /^[\/\\?#]/.test(m[2])) return '';
    return m[1].toLowerCase() + m[2];
  }
  // What a person typed in the link box → a link we accept, or ''.
  function typedUrl(v) {
    let s = String(v || '').trim();
    if (!s) return '';
    if (!/^[a-z][a-z0-9+.-]*:/i.test(s)) {
      if (/^[^\s@\/]+@[^\s@\/]+\.[^\s@\/]+$/.test(s)) s = 'mailto:' + s;
      else if (/^[\w-]+(\.[\w-]+)+([\/?#]\S*)?$/.test(s)) s = 'https://' + s;
    }
    return /\s/.test(s) ? '' : safeHref(s);
  }
  const holdsP = out => out.nodeType === 11 || /^(DIV|BLOCKQUOTE|TD|TH|LI)$/.test(out.tagName);
  const isInlineNode = n => n.nodeType === 3 || (n.nodeType === 1 && N_INLINE.has(n.localName));

  function cleanInto(src, out, st) {
    for (let n = src.firstChild; n; n = n.nextSibling) {
      if (++st.count > 30000) { st.over = true; return; }
      if (n.nodeType === 3) {
        const t = n.nodeValue.replace(/\u0000/g, '');
        if (t) out.appendChild(document.createTextNode(t));
        continue;
      }
      if (n.nodeType !== 1 || n.namespaceURI !== XHTML) continue;      // comments, foreign content
      let tag = n.localName.toLowerCase();
      if (N_DROP.has(tag)) continue;
      if (N_MAP[tag]) tag = N_MAP[tag];
      // Google Docs wraps a whole clipboard in <b style="font-weight:normal">.
      if ((tag === 'b' || tag === 'strong') && /font-weight\s*:\s*(normal|[1-4]00)/i.test(n.getAttribute('style') || '')) tag = 'span';
      if (N_ALLOWED.has(tag) && st.depth < 60) {
        if (tag === 'br' || tag === 'hr') { out.appendChild(document.createElement(tag)); continue; }
        if (tag === 'a') {
          const href = safeHref(n.getAttribute('href'));
          if (!href || st.inA) { cleanInto(n, out, st); continue; }   // no safe target: the text is kept
          const a = document.createElement('a');
          a.setAttribute('href', href);
          a.setAttribute('rel', 'noopener noreferrer');
          a.setAttribute('target', '_blank');
          st.inA++; st.depth++;
          cleanInto(n, a, st);
          st.depth--; st.inA--;
          if (a.firstChild) out.appendChild(a);
          continue;
        }
        const el = document.createElement(tag);                         // no attribute is ever copied …
        const tid = st.task ? taskAttr(n, tag) : '';                    // … but a valid task marker (whole notes only)
        if (tid) el.setAttribute('data-task', tid);
        st.depth++;
        cleanInto(n, el, st);
        st.depth--;
        out.appendChild(el);
        continue;
      }
      if (N_BLOCKISH.has(tag)) {
        // A browser's "one <div> per line" becomes a paragraph.
        if (holdsP(out) && !n.querySelector(N_BLOCK_SEL)) {
          const p = document.createElement('p');
          st.depth++;
          cleanInto(n, p, st);
          st.depth--;
          if (p.firstChild) out.appendChild(p);
        } else {
          cleanInto(n, out, st);
          if (n.nextSibling && out.lastChild && isInlineNode(out.lastChild) && out.lastChild.localName !== 'br') {
            out.appendChild(document.createElement('br'));              // keep the lines apart
          }
        }
        continue;
      }
      cleanInto(n, out, st);                                            // span, font, o:p …: text kept
    }
  }
  // Loose text at the top level goes into paragraphs (a whole note only).
  function wrapTop(root) {
    let run = null;
    Array.from(root.childNodes).forEach(n => {
      if (isInlineNode(n)) {
        if (n.nodeType === 3 && !n.nodeValue.trim() && !run) { n.remove(); return; }
        if (!run) { run = document.createElement('p'); root.insertBefore(run, n); }
        run.appendChild(n);
      } else run = null;
    });
  }
  // A browser's list / quote command leaves the new block INSIDE the
  // paragraph it was made from (<p><ul>…</ul></p>) — markup a parser reads
  // differently the next time. Split the paragraph around the block (nodes
  // are moved, never re-created, so the caret stays where it is).
  const N_IN_P = ['ul', 'ol', 'blockquote', 'table', 'h2', 'h3', 'h4', 'pre', 'hr', 'p'].map(t => 'p > ' + t).join(',');
  function liftBlocks(root) {
    const filled = p => !!(p.textContent.trim() || p.querySelector('br,hr,table,ul,ol,blockquote,pre,h2,h3,h4,p,a'));
    for (let guard = 0; guard < 2000; guard++) {
      const el = root.querySelector(N_IN_P);
      if (!el) return;
      const p = el.parentNode;
      const rest = document.createElement('p');
      while (el.nextSibling) rest.appendChild(el.nextSibling);
      p.after(el);
      if (filled(rest)) el.after(rest);
      if (!filled(p)) p.remove();
    }
  }
  // The editor's content as allow-listed HTML ('' for an empty note).
  function noteHtml(body) {
    const tmp = document.createElement('div');
    cleanInto(body, tmp, {count: 0, depth: 0, inA: 0, task: true});
    wrapTop(tmp);
    liftBlocks(tmp);
    if (!tmp.textContent.trim() && !tmp.querySelector('hr,table')) return '';
    return tmp.innerHTML;                      // serializing nodes this file built — nothing is parsed
  }
  // Clipboard / dropped content → allow-listed HTML (or null: use the text).
  function clipHtml(html) {
    if (!html) return null;
    let doc;
    try { doc = new DOMParser().parseFromString(html, 'text/html'); } catch (e) { return null; }   // inert: runs nothing, loads nothing
    const tmp = document.createElement('div');
    const st = {count: 0, depth: 0, inA: 0};
    cleanInto(doc.body, tmp, st);
    if (st.over || !tmp.firstChild) return null;
    return tmp.innerHTML;
  }
  function textAsHtml(text) {
    const tmp = document.createElement('div');
    String(text || '').replace(/\r\n?/g, '\n').split('\n').forEach(line => {
      const p = document.createElement('p');
      if (line) p.textContent = line; else p.appendChild(document.createElement('br'));
      tmp.appendChild(p);
    });
    return tmp.innerHTML;
  }
  // The LIVE editor after a paste / a browser command: drop every attribute
  // and element the allow-list does not have, in place (the caret keeps its
  // text nodes).
  function scrubLive(body) {
    Array.from(body.querySelectorAll('*')).forEach(el => {
      if (!el.isConnected) return;
      const tag = el.localName;
      if (el.namespaceURI !== XHTML || N_DROP.has(tag)) { el.remove(); return; }
      const want = N_MAP[tag] || tag;
      if (!N_ALLOWED.has(want) || want !== tag) {
        let into = null;
        if (N_ALLOWED.has(want)) into = document.createElement(want);
        else if (N_BLOCKISH.has(tag) && holdsP(el.parentNode) && !el.querySelector(N_BLOCK_SEL)) into = document.createElement('p');
        if (into) { while (el.firstChild) into.appendChild(el.firstChild); el.replaceWith(into); }
        else el.replaceWith(...Array.from(el.childNodes));
        return;
      }
      const href = tag === 'a' ? safeHref(el.getAttribute('href')) : '';
      if (tag === 'a' && !href) { el.replaceWith(...Array.from(el.childNodes)); return; }
      const tid = taskAttr(el, tag);
      Array.from(el.attributes).forEach(a => el.removeAttribute(a.name));
      if (tid) el.setAttribute('data-task', tid);
      if (tag === 'a') {
        el.setAttribute('href', href);
        el.setAttribute('rel', 'noopener noreferrer');
        el.setAttribute('target', '_blank');
      }
    });
    liftBlocks(body);
    dedupeTasks(body);
  }
  // Enter at the end of a marked line makes the browser CLONE its attributes
  // onto the new line (and a paste can split a marked paragraph in two): one
  // task, one line. The first line with text keeps the marker.
  function dedupeTasks(body) {
    const seen = new Map();
    Array.from(body.querySelectorAll('[data-task]')).forEach(el => {
      const id = el.getAttribute('data-task');
      const first = seen.get(id);
      if (!first) { seen.set(id, el); return; }
      if (!first.textContent.trim() && el.textContent.trim()) { first.removeAttribute('data-task'); seen.set(id, el); }
      else el.removeAttribute('data-task');
    });
  }

  /* ═══ Component: PM.noteEditor (3.75.0) ════════════════════════════════
     ONE rich-text note editor, used by the Notes tab and by a meeting's
     detail view (projects_meetings.js). Everything that was the Notes tab's
     singleton state lives in a per-instance closure; the page-wide listeners
     (selectionchange, pagehide, beforeunload, resize, visibilitychange, tab
     switch, PM 'state') are bound ONCE here and dispatched to the registry of
     live instances (`liveEditors`) — an instance leaves it on destroy().

     const ed = PM.noteEditor({
       host,            element the editor is built into (a wrapper div.pm-n-ed
                        is appended; destroy() removes it)
       note | noteId,   the GET /notes/<id> shape ({id, title, rev, body_html,
                        updated_name, updated_at, meeting_id?}) — or just the
                        id: the editor fetches it (ed.ready resolves after)
       editable,        optional: a boolean, or a function re-read on every
                        PM 'state' (rights may change). Default: a meeting's
                        notes (note.meeting_id) → PM.can.note (viewers too),
                        any other note → PM.can.edit
       compact,         a meeting view: no title field (the note is named
                        after the meeting), a slimmer top bar,
                        no Delete (the toolbar sticks under #pm-head, or at
                        the top of a dialog's scroller when it sits in one)
       poll,            true → re-read the note every 10 s while the page is
                        visible and nothing is unsaved here (note-body saves
                        do NOT move the project rev, so the rev poll can't
                        tell a meeting view someone else typed)
       extraTools,      [{key, label, title, run(ed), show?()}] — one more
                        toolbar group (editable instances only); show() is
                        re-read on 'state' (e.g. () => PM.can.edit)
       onSelectionTask, (ed) => … — a small floating "Make task" button by a
                        non-empty selection (only while PM.can.edit)
       onBack, backLabel, onDelete(resp), onHead(head), onClosed(why),
       onCopied(), topExtra: [nodes]   — the Notes tab's hooks (list upkeep,
                        "← Notes", Delete, "Open meeting")
     })
     → {el, ready, noteId, rev(), meetingId(), flush() → Promise, isDirty(),
        leave() → Promise<bool> (flush, then ask before losing unsaved text),
        destroy() → Promise (one last save attempt, then out of the registry),
        selection() → {text, line, node, collapsed} | null   (the selected
                        text, or the caret's line text; hand the whole object
                        back to markLine),
        markLine(taskId, at?) → bool   (at = what selection() returned, or a
                        block element; default the caret's line. Marks that
                        line — a <br> run is split into its own block first —
                        with data-task and saves through the normal autosave;
                        false when the line is gone),
        makeTask(extra?) → Promise   (flush → selection → PM.newTask({title,
                        description, meeting_id, …extra}, {onCreated}) →
                        markLine; a convenience for meeting views),
        remoteHead(row | null)   (the Notes list's news: null = deleted,
                        a newer rev = someone saved),
        refresh() → Promise   (take the server's text when nothing here
                        would be lost)}
     Kept exactly as before: paste / drop = preventDefault + rebuild from the
     allow-list; the save is a compare-and-swap on the note's own rev and a
     409 offers Load theirs / Keep mine; the editor is never replaced by its
     own save nor under focus / unsaved text; versions; PDF / Word links
     carry class="no-prefetch". A "✓ Task" marker is CSS (::after) on a
     [data-task] line — nothing is ever injected into the editable body; a
     click on the badge opens the task.
     ═════════════════════════════════════════════════════════════════════ */
  const liveEditors = new Set();
  const N_LINE_TAGS = ['LI', 'P', 'H2', 'H3', 'H4', 'BLOCKQUOTE', 'PRE', 'TD', 'TH'];
  document.addEventListener('selectionchange', () => liveEditors.forEach(ed => ed._onSel()));
  // Leaving the page: one last attempt per editor that survives the unload.
  window.addEventListener('pagehide', () => liveEditors.forEach(ed => ed._pagehide()));
  window.addEventListener('beforeunload', e => {
    // Only when a text could NOT be saved (a conflict, too long, an error).
    let warn = false;
    liveEditors.forEach(ed => { if (ed._mustWarn()) warn = true; });
    if (warn) { e.preventDefault(); e.returnValue = ''; }
  });
  window.addEventListener('resize', () => liveEditors.forEach(ed => ed._stick()));
  document.addEventListener('visibilitychange', () => liveEditors.forEach(ed => ed._visible()));
  // Switching tabs saves now (the meeting view lives in a tab of its own).
  PM.on('tab', () => liveEditors.forEach(ed => { ed.flush(); }));
  onState(() => liveEditors.forEach(ed => ed._state()));

  PM.noteEditor = function (opts) {
    opts = opts || {};
    const host = opts.host;
    const compact = !!opts.compact;
    const root = h('div', {class: 'pm-n-ed' + (compact ? ' is-compact' : '')});
    host.appendChild(root);
    // The open note: {id, rev, meetingId, title, baseTitle, baseHtml, editable,
    //   dirty, saving, again, timer, conflict, gone, error, tooLong, behind,
    //   updated_name, updated_at, retries}
    let cur = null, dead = false, pollTimer = null, pollBusy = false;
    let titleIn = null, body = null, statusEl = null, metaEl = null, bannerBox = null, toolBox = null, tableTools = null;
    let extraBox = null, floatBtn = null;
    let savedRange = null;
    const toolBtns = {};

    function rightsNow(meetingId) {
      if (typeof opts.editable === 'function') return !!opts.editable();
      if (typeof opts.editable === 'boolean') return opts.editable;
      return !!(meetingId ? PM.can.note : PM.can.edit);
    }
    const mayWrite = () => !!(cur && cur.editable && rightsNow(cur.meetingId));

    /* ── Status, meta, banners ───────────────────────────────────────────── */
    const hasFocus = () => !!(cur && root.contains(document.activeElement) &&
                              (document.activeElement === body || document.activeElement === titleIn));
    const titleNow = () => (titleIn && titleIn.tagName === 'INPUT') ? (titleIn.value.trim() || 'Untitled') : cur.baseTitle;
    function stillDirty() {
      const n = cur;
      if (!n || !n.editable || !body) return false;
      return titleNow() !== n.baseTitle || noteHtml(body) !== n.baseHtml;
    }
    function setStatus() {
      const n = cur;
      if (!n || !statusEl) return;
      let text = 'Saved', cls = '';
      if (!n.editable) text = '';
      else if (n.conflict) { text = 'Not saved — changed by someone else'; cls = 'is-bad'; }
      else if (n.gone) { text = 'Not saved — the note was deleted'; cls = 'is-bad'; }
      else if (n.saving) { text = 'Saving…'; cls = 'is-busy'; }
      else if (n.error) { text = 'Not saved'; cls = 'is-bad'; }
      else if (n.dirty) { text = 'Not saved yet'; cls = 'is-busy'; }
      statusEl.textContent = text;
      statusEl.className = 'pm-n-status ' + cls;
    }
    function setMeta() {
      const n = cur;
      if (!n || !metaEl) return;
      clear(metaEl);
      metaEl.appendChild(h('span', {text: 'Last edited by ' + byWhen(n.updated_name || 'someone', n.updated_at)}));
      if (n.behind) metaEl.appendChild(h('span', {class: 'pm-n-behind', role: 'status',
        text: n.behind + ' has saved a newer text — it loads when you click away from the note.'}));
    }
    function closeSelf(why) {
      cur = null;
      stopPoll();
      clear(root);
      if (opts.onClosed) opts.onClosed(why);
    }
    function drawBanner() {
      const n = cur;
      if (!n || !bannerBox) return;
      clear(bannerBox);
      // "Keep mine as a copy" makes an ordinary note — an editor's right. A
      // viewer typing in a meeting's notes may instead put their text back
      // over the other one (which stays in Versions).
      const keep = () => PM.can.edit
        ? h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Keep mine as a copy', onclick: e => busy(e.currentTarget, keepCopy())})
        : (n.conflict && n.meetingId ? h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Keep mine', onclick: e => busy(e.currentTarget, keepMine())}) : null);
      if (n.conflict) {
        bannerBox.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'alert'},
          h('span', null, h('strong', {text: (n.conflict.updated_name || 'Someone else') + ' changed this note'}),
            ' ' + (fmtWhen(n.conflict.updated_at) ? 'at ' + fmtWhen(n.conflict.updated_at) : '') + '. Your changes are not saved — choose which text to keep.'),
          h('button', {type: 'button', class: 'btn btn-sm btn-primary', text: 'Load theirs', onclick: e => busy(e.currentTarget, loadTheirs())}),
          keep()));
      } else if (n.gone) {
        bannerBox.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'alert'},
          h('span', null, h('strong', {text: 'This note was deleted.'}), ' Your text is still here.'),
          keep(),
          h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Close it', onclick: () => closeSelf('closed')})));
      } else if (n.error) {
        bannerBox.appendChild(h('div', {class: 'pm-banner pm-banner-warn', role: 'alert'},
          h('span', null, h('strong', {text: n.tooLong ? 'This note is too long.' : 'Not saved.'}),
            n.tooLong ? ' Shorten it or move part into another note — your text is still here and saves once it fits.' : ' ' + n.error),
          n.tooLong ? null : h('button', {type: 'button', class: 'btn btn-sm btn-ghost', text: 'Try again', onclick: () => save()})));
      }
    }
    const head = () => cur ? {id: cur.id, title: cur.title, rev: cur.rev, updated_name: cur.updated_name, updated_at: cur.updated_at} : null;
    const tellHead = hd => { if (opts.onHead && hd) opts.onHead(hd); };

    /* ── Autosave ────────────────────────────────────────────────────────── */
    function changed() {
      const n = cur;
      if (!n || !n.editable) return;
      if (body) {
        if (body.querySelector('[data-task]')) dedupeTasks(body);
        body.classList.toggle('is-empty', !body.textContent.trim() && !body.querySelector('hr,table,li'));
      }
      n.dirty = true;
      setStatus();
      clearTimeout(n.timer);
      if (!n.conflict && !n.gone) n.timer = setTimeout(save, 1500);
    }
    function pending(n) {
      const title = titleNow(), html = noteHtml(body), ch = {};
      if (title !== n.baseTitle) ch.title = title;
      if (html !== n.baseHtml) ch.body_html = html;
      return {ch, title, html};
    }
    function save() {
      const n = cur;
      if (!n || !n.editable || n.conflict || n.gone || !rightsNow(n.meetingId)) return Promise.resolve();
      clearTimeout(n.timer);
      n.timer = null;
      if (n.saving) { n.again = true; return n.saving; }
      const p = pending(n);
      if (!Object.keys(p.ch).length) {
        n.dirty = false; n.error = ''; n.tooLong = false;
        setStatus(); drawBanner();
        return Promise.resolve();
      }
      p.ch.base_rev = n.rev;
      n.saving = PM.api('PUT', '/notes/' + n.id, p.ch).then(resp => {
        // Adopt the rev and remember what was SENT. The editor is never
        // replaced by its own save.
        n.rev = resp.note.rev;
        n.baseTitle = p.title;
        n.title = resp.note.title;
        n.baseHtml = p.html;
        n.updated_name = resp.note.updated_name;
        n.updated_at = resp.note.updated_at;
        n.error = ''; n.tooLong = false; n.retries = 0;
        tellHead(resp.note);
        if (typeof resp.rev === 'number') wrote(resp);          // a rename moved the project rev
      }, e => {
        if (e.status === 409 && e.data && e.data.current) n.conflict = e.data.current;
        else if (e.status === 404) n.gone = true;
        else {
          n.error = e.message;
          n.tooLong = e.status === 413;
          // Offline or a server hiccup: try again by itself, a few times.
          if ((e.status === -1 || e.status >= 500) && (n.retries = (n.retries || 0) + 1) <= 5) n.again = true;
        }
      }).then(() => {
        n.saving = null;
        if (cur !== n) return;
        n.dirty = stillDirty();
        const again = n.again;
        n.again = false;
        if (n.dirty && !n.conflict && !n.gone && (again || !n.error)) n.timer = setTimeout(save, n.error ? 5000 : 800);
        setStatus(); setMeta(); drawBanner();
      });
      setStatus();
      return n.saving;
    }
    // Save now (blur, leaving the tab / view, before an export or the versions list).
    function flush() {
      const n = cur;
      if (!n || !n.editable) return Promise.resolve();
      if (n.saving) return n.saving.then(() => (cur === n && stillDirty() && !n.error && !n.conflict && !n.gone) ? save() : null);
      if (!stillDirty()) return Promise.resolve();
      return save();
    }
    function pagehide() {
      const n = cur;
      if (!n || !n.editable || n.conflict || n.gone || n.saving || !body || !rightsNow(n.meetingId)) return;
      const p = pending(n);
      if (!Object.keys(p.ch).length) return;
      p.ch.base_rev = n.rev;
      try {
        fetch('/api/projects/' + PM.pid + '/notes/' + n.id, {method: 'PUT', keepalive: true, credentials: 'same-origin',
          headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
          body: JSON.stringify(p.ch)}).catch(() => {});
      } catch (e) { /* too large for a keepalive request: nothing more can be done here */ }
    }
    const mustWarn = () => !!(cur && cur.editable && (cur.conflict || cur.gone || cur.error) && stillDirty());

    function applyNote(note) {
      // `note` is the server's GET shape. body_html was sanitized there on the
      // way in and again on the way out — the one HTML this module inserts.
      const n = cur;
      n.rev = note.rev;
      n.updated_name = note.updated_name;
      n.updated_at = note.updated_at;
      n.conflict = null; n.gone = false; n.error = ''; n.tooLong = false; n.behind = null; n.dirty = false;
      clearTimeout(n.timer);
      body.innerHTML = note.body_html || '';
      if (titleIn) {
        if (titleIn.tagName === 'INPUT') titleIn.value = note.title === 'Untitled' ? '' : note.title;
        else titleIn.textContent = note.title;
      }
      n.title = note.title;
      n.baseTitle = note.title || 'Untitled';
      n.baseHtml = n.editable ? noteHtml(body) : '';
      body.classList.toggle('is-empty', !body.textContent.trim() && !body.querySelector('hr,table,li'));
      setStatus(); setMeta(); drawBanner(); hideFloat();
      tellHead({id: n.id, title: note.title, rev: note.rev, updated_name: note.updated_name, updated_at: note.updated_at});
    }
    async function refreshOpen() {
      const n = cur;
      if (!n) return;
      let j;
      try { j = await PM.api('GET', '/notes/' + n.id); }
      catch (e) { if (e.status === 404 && cur === n) remoteHead(null); return; }
      if (cur !== n || n.saving || n.conflict || j.note.rev <= n.rev) return;
      if (stillDirty() || hasFocus()) {                    // the person got there first: leave their text alone
        if (!n.behind) { n.behind = j.note.updated_name || 'Someone'; setMeta(); }
        return;
      }
      applyNote(j.note);
    }
    // What the Notes list (or this editor's own poll) learnt about the note.
    function remoteHead(row) {
      const n = cur;
      if (!n) return;
      if (!row) {
        // Someone deleted the open note.
        if (stillDirty()) { n.gone = true; setStatus(); drawBanner(); }
        else { closeSelf('deleted'); PM.toast('That note was deleted.', true); }
        return;
      }
      if (row.rev > n.rev && !n.saving && !n.conflict) {
        // Someone else saved it. Never under the person's hands: only when
        // the note has no unsaved change AND no focus; otherwise it waits
        // (a save from here would get the 409 choice).
        if (!stillDirty() && !hasFocus()) refreshOpen();
        else if (!n.behind) { n.behind = row.updated_name || 'Someone'; setMeta(); }
      }
    }
    async function loadTheirs() {
      const n = cur;
      if (!n) return;
      let note = null;
      try { note = (await PM.api('GET', '/notes/' + n.id)).note; }
      catch (e) {
        if (e.status === 404) { closeSelf('deleted'); PM.toast('That note was deleted.', true); return; }
        if (n.conflict) note = Object.assign({id: n.id}, n.conflict);
      }
      if (cur !== n || !note) return;
      applyNote(note);
    }
    async function keepCopy() {
      const n = cur;
      if (!n || !PM.can.edit) return;
      const p = pending(n);
      const title = (p.title + ' (my copy)').slice(0, 200);
      try {
        const made = await PM.api('POST', '/notes', {title});
        try {
          await PM.api('PUT', '/notes/' + made.note.id, {body_html: p.html, base_rev: made.note.rev});
        } catch (e) {
          // The text did not go in (too long, offline): no empty "copy" is left behind.
          await PM.api('DELETE', '/notes/' + made.note.id).catch(() => {});
          throw e;
        }
        PM.toast('✓ Your text was saved as “' + title + '”');
        if (cur !== n) return;
        if (n.gone) closeSelf('closed');
        else await loadTheirs();
        await wrote(made, true);
        if (opts.onCopied) opts.onCopied();
      } catch (e) { say(e); }
    }
    // A meeting's notes, for someone who can't make a copy (a viewer): my
    // text goes back over theirs — theirs is kept as a version by the server
    // (it was someone else's save).
    async function keepMine() {
      const n = cur;
      if (!n || !n.conflict || !mayWrite()) return;
      const ok = await PM.confirm('Put your text back? ' + (n.conflict.updated_name || 'The other') +
                                  '’s text is kept under Versions.', 'Keep mine');
      if (!ok || cur !== n || !n.conflict) return;
      n.rev = n.conflict.rev;
      n.conflict = null;
      drawBanner();
      changed();
      return save();
    }

    /* ── Leaving ─────────────────────────────────────────────────────────── */
    async function leave() {
      const n = cur;
      if (!n) return true;
      if (n.editable && stillDirty()) await flush();
      if (cur !== n) return true;
      if (n.editable && stillDirty()) {
        const ok = await PM.confirm('This note has changes that could not be saved. Leave it and lose them?', 'Discard changes');
        if (!ok) return false;
      }
      clearTimeout(n.timer);
      return true;
    }
    function deleteNote() {
      const n = cur;
      if (!n || !PM.can.edit || n.meetingId || !opts.onDelete) return;
      PM.confirm('Delete the note “' + (n.title || 'Untitled') + '”? It cannot be restored.', 'Delete').then(ok => {
        if (!ok || cur !== n) return;
        clearTimeout(n.timer);
        PM.api('DELETE', '/notes/' + n.id).then(resp => {
          if (cur === n) { cur = null; stopPoll(); clear(root); }
          PM.toast('✓ Note deleted');
          wrote(resp, true);
          opts.onDelete(resp);
        }, say);
      });
    }

    /* ── Formatting ──────────────────────────────────────────────────────── */
    const exec = (cmd, val) => { try { return document.execCommand(cmd, false, val == null ? null : val); } catch (e) { return false; } };
    function blockOf(tags) {
      const sel = window.getSelection();
      let n = sel && sel.rangeCount ? sel.getRangeAt(0).startContainer : null;
      while (n && n !== body) {
        if (n.nodeType === 1 && tags.indexOf(n.tagName) >= 0) return n;
        n = n.parentNode;
      }
      return null;
    }
    function inBody(node) { return !!(body && node && (node === body || body.contains(node))); }
    function restoreSel() {
      body.focus({preventScroll: true});
      const sel = window.getSelection();
      if (savedRange && inBody(savedRange.startContainer)) {
        sel.removeAllRanges();
        sel.addRange(savedRange);
      } else if (!sel.rangeCount || !inBody(sel.anchorNode)) {
        const r = document.createRange();
        r.selectNodeContents(body);
        r.collapse(false);
        sel.removeAllRanges();
        sel.addRange(r);
      }
    }
    function ensureParagraph() {
      if (!body.firstChild) {
        const p = document.createElement('p');
        p.appendChild(document.createElement('br'));
        body.appendChild(p);
        caretIn(p);
      }
    }
    function insertHtml(html) {
      // `html` is always the serialization of nodes cleanInto() built (or a
      // fixed string below) — going through insertHTML keeps the browser's
      // undo history; the fallback inserts the same nodes directly.
      if (exec('insertHTML', html)) return;
      const sel = window.getSelection();
      if (!sel.rangeCount) return;
      const r = sel.getRangeAt(0);
      r.deleteContents();
      const doc = new DOMParser().parseFromString(html, 'text/html');
      const frag = document.createDocumentFragment();
      cleanInto(doc.body, frag, {count: 0, depth: 0, inA: 0});
      r.insertNode(frag);
      r.collapse(false);
    }
    function emptyCell(tag) { const c = document.createElement(tag); c.appendChild(document.createElement('br')); return c; }
    function caretIn(node) {
      const r = document.createRange();
      r.setStart(node, 0);
      r.collapse(true);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(r);
    }
    // A 3 × 3 table (a header row + two rows) AFTER the block the caret is
    // in — as nodes, so no browser has to guess how a table fits inside a
    // paragraph or a list item.
    function insertTable() {
      const sel = window.getSelection();
      let at = sel.rangeCount ? sel.getRangeAt(0).startContainer : null;
      while (at && at !== body && at.parentNode !== body) at = at.parentNode;
      const table = document.createElement('table');
      const thead = document.createElement('thead'), tb = document.createElement('tbody');
      const row = tag => { const tr = document.createElement('tr'); for (let i = 0; i < 3; i++) tr.appendChild(emptyCell(tag)); return tr; };
      thead.appendChild(row('th'));
      tb.append(row('td'), row('td'));
      table.append(thead, tb);
      const after = document.createElement('p');
      after.appendChild(document.createElement('br'));     // somewhere to go on typing below the table
      if (!at || at === body) body.append(table, after);
      else if (at.tagName === 'P' && !at.textContent.trim() && !at.querySelector('a,hr')) at.replaceWith(table, after);
      else at.after(table, after);
      caretIn(thead.rows[0].cells[0]);
    }

    function linkDialog() {
      const range = savedRange ? savedRange.cloneRange() : null;
      const old = blockOf(['A']);
      const d = PM.dialog({title: old ? 'Edit link' : 'Add a link', noDirtyGuard: true});
      const url = h('input', {type: 'text', class: 'field-input', maxLength: 2000, autocomplete: 'off', placeholder: 'https://', inputmode: 'url',
                              value: old ? (old.getAttribute('href') || '') : ''});
      const msg = h('p', {class: 'pm-note', text: 'A web address (http:// or https://) or an e-mail address.'});
      d.body.append(field('Address', url), msg);
      const back = () => { savedRange = range; restoreSel(); };
      const go = () => {
        const v = typedUrl(url.value);
        if (!v) { msg.textContent = 'That is not a link this note can hold — use http://, https:// or an e-mail address.'; msg.classList.add('pm-b-err'); url.focus(); return; }
        d.close();
        back();
        if (old && old.isConnected) old.setAttribute('href', v);
        else if (window.getSelection().isCollapsed) {
          const tmp = document.createElement('div');
          const a = document.createElement('a');
          a.setAttribute('href', v);
          a.textContent = v.replace(/^mailto:/, '');
          tmp.appendChild(a);
          insertHtml(tmp.innerHTML);
        } else exec('createLink', v);
        scrubLive(body);
        changed();
      };
      url.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
      if (old) {
        d.footer.appendChild(h('div', {class: 'pm-foot-left'}, h('button', {type: 'button', class: 'btn btn-danger-ghost', text: 'Remove link', onclick: () => {
          d.close();
          back();
          if (old.isConnected) old.replaceWith(...Array.from(old.childNodes));
          changed();
        }})));
      }
      d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: () => { d.close(); back(); }}),
                      h('button', {type: 'button', class: 'btn btn-primary', text: old ? 'Save' : 'Add link', onclick: go}));
    }

    const COMMANDS = {
      h2() { exec('formatBlock', blockOf(['H2']) ? 'p' : 'h2'); },
      h3() { exec('formatBlock', blockOf(['H3']) ? 'p' : 'h3'); },
      bold() { exec('bold'); },
      italic() { exec('italic'); },
      underline() { exec('underline'); },
      ul() { exec('insertUnorderedList'); },
      ol() { exec('insertOrderedList'); },
      quote() {
        const q = blockOf(['BLOCKQUOTE']);
        if (!q) { exec('formatBlock', 'blockquote'); return; }
        // Leave the quote: its lines become ordinary paragraphs again.
        if (q.querySelector(N_BLOCK_SEL)) q.replaceWith(...Array.from(q.childNodes));
        else {
          const p = document.createElement('p');
          while (q.firstChild) p.appendChild(q.firstChild);
          q.replaceWith(p);
        }
      },
      link() { linkDialog(); return false; },
      table() { if (!blockOf(['TABLE'])) insertTable(); },
      undo() { exec('undo'); },
      redo() { exec('redo'); },
      row() {
        const cell = blockOf(['TD', 'TH']);
        if (!cell) return;
        const tr = cell.parentNode, table = tr.closest('table');
        const fresh = document.createElement('tr');
        for (let i = 0; i < tr.cells.length; i++) fresh.appendChild(emptyCell('td'));
        if (tr.parentNode.tagName === 'THEAD') {
          let tb = table.tBodies[0];
          if (!tb) { tb = document.createElement('tbody'); table.appendChild(tb); }
          tb.insertBefore(fresh, tb.firstChild);
        } else tr.after(fresh);
      },
      col() {
        const cell = blockOf(['TD', 'TH']);
        if (!cell) return;
        const at = cell.cellIndex, table = cell.closest('table');
        if (table.rows[0] && table.rows[0].cells.length >= 12) { PM.toast('A table here can have at most 12 columns.', true); return; }
        Array.from(table.rows).forEach(r => {
          const c = emptyCell(r.parentNode.tagName === 'THEAD' ? 'th' : 'td');
          if (r.cells[at]) r.cells[at].after(c); else r.appendChild(c);
        });
      },
      deltable() {
        const t = blockOf(['TABLE']);
        if (t) t.remove();
        ensureParagraph();
      },
    };
    function run(name) {
      const n = cur;
      if (!n || !n.editable || !body || !COMMANDS[name]) return;
      restoreSel();
      ensureParagraph();
      if (COMMANDS[name]() === false) return;      // a dialog took over
      scrubLive(body);
      changed();
      syncTools();
    }
    function syncTools() {
      if (!toolBox || !body) return;
      const sel = window.getSelection();
      const inside = !!(sel && sel.rangeCount && inBody(sel.anchorNode));
      const state = name => { try { return document.queryCommandState(name); } catch (e) { return false; } };
      const on = {bold: inside && state('bold'), italic: inside && state('italic'), underline: inside && state('underline'),
                  h2: inside && !!blockOf(['H2']), h3: inside && !!blockOf(['H3']), quote: inside && !!blockOf(['BLOCKQUOTE']),
                  ul: inside && !!blockOf(['UL']) && !blockOf(['OL']), ol: inside && !!blockOf(['OL']),
                  link: inside && !!blockOf(['A'])};
      Object.keys(on).forEach(k => { if (toolBtns[k]) toolBtns[k].setAttribute('aria-pressed', on[k] ? 'true' : 'false'); });
      if (tableTools) tableTools.hidden = !(inside && blockOf(['TD', 'TH']));
    }
    // The registry's selectionchange: only the instance whose body holds the
    // selection keeps it (one page may hold a meeting editor AND the Notes tab).
    function onSel() {
      if (!body || !cur || !cur.editable) return;
      const sel = window.getSelection();
      if (sel && sel.rangeCount && inBody(sel.anchorNode)) {
        savedRange = sel.getRangeAt(0).cloneRange();
        syncTools();
        placeFloat();
      } else hideFloat();
    }

    function onPaste(e) {
      const n = cur;
      if (!n || !n.editable) return;
      e.preventDefault();                          // nothing reaches the note un-rebuilt
      const cd = e.clipboardData;
      if (!cd) return;
      putClip(cd.getData('text/html'), cd.getData('text/plain'));
    }
    function putClip(html, text) {
      const clean = clipHtml(html);
      if (clean != null) insertHtml(clean);
      else if (text) {
        if (/[\r\n]/.test(text)) insertHtml(textAsHtml(text));
        else if (!exec('insertText', text)) insertHtml(textAsHtml(text));
      }
      scrubLive(body);
      changed();
    }
    function onDrop(e) {
      const n = cur;
      e.preventDefault();                          // never a dropped file, image or raw HTML
      e.stopPropagation();
      if (!n || !n.editable || !e.dataTransfer) return;
      const html = e.dataTransfer.getData('text/html'), text = e.dataTransfer.getData('text/plain');
      if (!html && !text) return;
      const r = document.caretRangeFromPoint ? document.caretRangeFromPoint(e.clientX, e.clientY) : null;
      body.focus({preventScroll: true});
      if (r && inBody(r.startContainer)) {
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(r);
      }
      putClip(html, text);
    }

    /* ── Lines and tasks ─────────────────────────────────────────────────── */
    // The line the caret / selection starts in: the innermost block of
    // N_LINE_TAGS inside the body (a nested list item wins over its list).
    function lineOf(node) {
      let n = node;
      while (n && n !== body) {
        if (n.nodeType === 1 && N_LINE_TAGS.indexOf(n.tagName) >= 0) return n;
        n = n.parentNode;
      }
      return null;
    }
    function currentRange() {
      const sel = window.getSelection();
      if (sel && sel.rangeCount && inBody(sel.anchorNode)) return sel.getRangeAt(0);
      return savedRange && inBody(savedRange.startContainer) ? savedRange : null;
    }
    // The <br>-separated run of `block`'s direct children that holds `node`
    // ([] when the block has no direct <br>, i.e. it is one line).
    function brRun(block, node) {
      const kids = Array.from(block.childNodes);
      if (!kids.some(k => k.nodeName === 'BR')) return [];
      let at = node;
      while (at && at.parentNode !== block) at = at.parentNode;
      let i = at ? kids.indexOf(at) : -1;
      if (i < 0) i = 0;
      if (kids[i] && kids[i].nodeName === 'BR' && i > 0) i--;        // the caret sat on the line's own break
      let a = i, b = i;
      while (a > 0 && kids[a - 1].nodeName !== 'BR') a--;
      while (b < kids.length - 1 && kids[b + 1].nodeName !== 'BR') b++;
      return kids.slice(a, b + 1).filter(k => k.nodeName !== 'BR');
    }
    // Loose text straight in the body (no block around it, e.g. after
    // select-all + typing): the inline nodes around `node`, up to a <br> or
    // a block — the same line markLine wraps.
    function looseRun(node) {
      let top = node;
      while (top && top.parentNode !== body) top = top.parentNode;
      if (!top || !isInlineNode(top) || top.nodeName === 'BR') return [];
      let a = top, b = top;
      const inl = x => x && isInlineNode(x) && x.nodeName !== 'BR';
      while (inl(a.previousSibling)) a = a.previousSibling;
      while (inl(b.nextSibling)) b = b.nextSibling;
      const out = [];
      for (let x = a; x; x = x === b ? null : x.nextSibling) out.push(x);
      return out;
    }
    const lineText = (block, node) => {
      const run = block ? brRun(block, node) : (node ? looseRun(node) : []);
      const t = run.length ? run.map(k => k.textContent).join('') : (block ? block.textContent : '');
      return t.replace(/\s+/g, ' ').trim();
    };
    function selection() {
      if (!body || !cur) return null;
      const r = currentRange();
      if (!r) return null;
      const line = lineOf(r.startContainer);
      const picked = r.collapsed ? '' : r.toString().replace(/\r\n?/g, '\n').trim();
      return {text: picked || lineText(line, r.startContainer), line: line, node: r.startContainer, collapsed: r.collapsed};
    }
    // Give the run its own element: a paragraph's (or heading's) run becomes
    // an element of the same kind, a list item's a new item of the same list,
    // a cell's or a quote's a <p> inside it. Nodes are MOVED, as liftBlocks
    // does, so the caret survives. The original element keeps the FIRST part
    // (and any marker it had); later parts become new siblings.
    function isolateRun(block, run) {
      if (!run.length) return block;
      const kids = Array.from(block.childNodes);
      const first = kids.indexOf(run[0]), last = kids.indexOf(run[run.length - 1]);
      const before = kids.slice(0, first), after = kids.slice(last + 1);
      // The <br>s that bounded the run go: the parts are separate blocks now.
      if (before.length && before[before.length - 1].nodeName === 'BR') before.pop().remove();
      if (after.length && after[0].nodeName === 'BR') after.shift().remove();
      const tag = block.tagName;
      if (tag === 'TD' || tag === 'TH' || tag === 'BLOCKQUOTE') {
        const wrapIn = nodes => {
          if (!nodes.length) return null;
          const p = document.createElement('p');
          nodes[0].before(p);
          nodes.forEach(x => p.appendChild(x));
          return p;
        };
        wrapIn(before);
        const mine = wrapIn(run);
        wrapIn(after);
        return mine;
      }
      if (!before.length && !after.length) return block;
      const make = () => document.createElement(tag.toLowerCase());
      let mine = block;
      if (before.length) {
        mine = make();
        run.forEach(x => mine.appendChild(x));
        block.after(mine);
      }
      if (after.length) {
        const rest = make();
        after.forEach(x => rest.appendChild(x));
        mine.after(rest);
      }
      return mine;
    }
    // Mark the line a task was made from with data-task. `at` = what
    // selection() returned before the task dialog took the focus (or a block
    // element); without it, the line the caret is in now. A line that is gone
    // by then (someone's text was loaded) is not guessed at: false.
    function markLine(taskId, at) {
      const id = String(parseInt(taskId, 10));
      if (!cur || !cur.editable || !body || !N_TASK_ID.test(id)) return false;
      let block = null, anchor = null;
      if (at && at.nodeType === 1) block = at;
      else if (at && typeof at === 'object') { block = at.line || null; anchor = at.node || null; }
      else {
        const r = currentRange();
        if (!r) return false;
        anchor = r.startContainer;
        block = lineOf(anchor);
      }
      if (block && !(block.isConnected && inBody(block))) return false;
      if (anchor && !(anchor.isConnected && inBody(anchor))) anchor = null;
      if (!block) {
        if (!anchor) return false;
        // Loose text straight in the body: its inline run becomes a paragraph.
        let top = anchor;
        while (top && top.parentNode !== body) top = top.parentNode;
        if (!top || !isInlineNode(top)) return false;
        let a = top, b = top;
        while (a.previousSibling && isInlineNode(a.previousSibling)) a = a.previousSibling;
        while (b.nextSibling && isInlineNode(b.nextSibling)) b = b.nextSibling;
        const p = document.createElement('p');
        a.before(p);
        for (let x = a; x;) { const nx = x === b ? null : x.nextSibling; p.appendChild(x); x = nx; }
        block = p;
      }
      if (anchor && block.tagName !== 'PRE' && block.contains(anchor)) {
        const run = brRun(block, anchor);
        if (run.length) block = isolateRun(block, run);
      }
      body.querySelectorAll('[data-task="' + id + '"]').forEach(el => el.removeAttribute('data-task'));
      block.setAttribute('data-task', id);
      scrubLive(body);
      changed();
      return true;
    }
    async function makeTask(extra) {
      if (!cur || !PM.can.edit) return;
      const sel = selection();
      if (!sel || !sel.text) { PM.toast('Select a line of the notes first.', true); return; }
      await flush();
      const one = sel.text.replace(/\s+/g, ' ').trim();
      const title = one.length > 200 ? one.slice(0, 199).trimEnd() + '…' : one;
      const description = sel.text.length > 200 || /\n/.test(sel.text) ? sel.text.slice(0, 10000) : '';
      const defaults = Object.assign({title, description}, cur.meetingId ? {meeting_id: cur.meetingId} : {}, extra || {});
      PM.newTask(defaults, {onCreated: resp => {
        if (resp && resp.id && cur) markLine(resp.id, sel);
      }});
    }

    // The floating "Make task" by a selection (onSelectionTask, editors).
    function hideFloat() { if (floatBtn) floatBtn.hidden = true; }
    function placeFloat() {
      if (!floatBtn) return;
      const sel = window.getSelection();
      if (!PM.can.edit || !sel || sel.isCollapsed || !sel.rangeCount || !sel.toString().trim() || !inBody(sel.anchorNode)) { hideFloat(); return; }
      const rr = sel.getRangeAt(0).getBoundingClientRect(), box = root.getBoundingClientRect();
      if (!rr || (!rr.width && !rr.height)) { hideFloat(); return; }
      floatBtn.hidden = false;
      const left = Math.max(0, Math.min(rr.right - box.left - floatBtn.offsetWidth / 2, root.clientWidth - floatBtn.offsetWidth));
      floatBtn.style.left = Math.round(left) + 'px';
      floatBtn.style.top = Math.round(rr.bottom - box.top + 6) + 'px';
    }

    // A click on a line's "✓ Task" badge (its ::after, right of the text)
    // opens the task. The badge is CSS only — never a node in the body.
    function onBadgeClick(e) {
      const el = e.target && e.target.closest ? e.target.closest('[data-task]') : null;
      if (!el || !inBody(el)) return;
      const r = document.createRange();
      r.selectNodeContents(el);
      const rects = r.getClientRects();
      const last = rects.length ? rects[rects.length - 1] : el.getBoundingClientRect();
      if (e.clientX < last.right + 2 || e.clientY < last.top - 4 || e.clientY > last.bottom + 4) return;
      e.preventDefault();
      const id = +el.getAttribute('data-task');
      if (PM.taskById(id)) PM.openTask(id); else PM.toast('That task no longer exists.', true);
    }

    /* ── Building the editor for a note ──────────────────────────────────── */
    const TOOLS = [
      ['h2', 'H2', 'Heading'], ['h3', 'H3', 'Subheading'], null,
      ['bold', 'B', 'Bold'], ['italic', 'I', 'Italic'], ['underline', 'U', 'Underline'], null,
      ['ul', '• List', 'Bulleted list'], ['ol', '1. List', 'Numbered list'], ['quote', '❝ Quote', 'Quote'], null,
      ['link', 'Link', 'Link'], ['table', 'Table', 'Insert a table'], null,
      ['undo', '↶', 'Undo'], ['redo', '↷', 'Redo']];
    function toolButton(t, fn) {
      const b = h('button', {type: 'button', class: 'pm-n-tool pm-n-tool-' + t[0], title: t[2], 'aria-label': t[2], text: t[1]});
      // mousedown: keep the selection in the note; click: also the keyboard.
      b.addEventListener('mousedown', e => e.preventDefault());
      b.addEventListener('click', fn || (() => run(t[0])));
      return b;
    }
    function syncExtra() {
      if (!extraBox) return;
      let any = false;
      Array.from(extraBox.children).forEach(b => {
        const t = b._pmTool;
        const on = !t.show || !!t.show();
        b.hidden = !on;
        if (on) any = true;
      });
      extraBox.hidden = !any;
    }

    function exportTo(e, kind) {
      const n = cur;
      if (!n) { e.preventDefault(); return; }
      if (!n.editable || !stillDirty()) return;               // the link works by itself
      e.preventDefault();
      const href = e.currentTarget.href;
      const tab = kind === 'pdf' ? window.open('', '_blank') : null;   // opened in the click itself (pop-up blockers)
      flush().then(() => {                                     // export what is on screen
        if (tab) { tab.opener = null; tab.location.href = href; }
        else window.location.href = href;
      });
    }

    function buildEditor(note) {
      const meetingId = note.meeting_id ? +note.meeting_id : null;
      const editable = rightsNow(meetingId);
      cur = {id: note.id, rev: note.rev, title: note.title, meetingId, editable, dirty: false, saving: null, again: false, timer: null,
             conflict: null, gone: false, error: '', tooLong: false, behind: null, retries: 0};
      savedRange = null;
      clear(root);
      Object.keys(toolBtns).forEach(k => delete toolBtns[k]);
      extraBox = floatBtn = null;

      statusEl = h('span', {class: 'pm-n-status', role: 'status', 'aria-live': 'polite'});
      titleIn = null;
      if (!compact) {
        if (editable) {
          titleIn = h('input', {type: 'text', class: 'field-input pm-n-title', maxLength: 200, autocomplete: 'off', placeholder: 'Untitled', 'aria-label': 'Note title'});
          titleIn.addEventListener('input', changed);
          titleIn.addEventListener('blur', () => { flush(); });
          titleIn.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); body.focus(); } });
        } else {
          titleIn = h('h2', {class: 'pm-n-title-ro'});
        }
      }
      const backBtn = opts.onBack ? h('button', {type: 'button', class: 'btn btn-ghost btn-sm pm-n-back', text: opts.backLabel || '← Notes',
        onclick: () => leave().then(ok => { if (ok) { cur = null; stopPoll(); clear(root); opts.onBack(); } })}) : null;
      const base = '/projects/' + PM.pid + '/notes/' + (+note.id);
      const acts = h('div', {class: 'pm-n-acts'},
        opts.topExtra || null,
        h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Versions', onclick: versionsDialog}),
        // Generated documents: never hover-prefetched.
        h('a', {class: 'btn btn-ghost btn-sm no-prefetch', href: base + '/note.pdf', target: '_blank', rel: 'noopener', text: 'PDF',
                title: 'Export this note as a PDF', onclick: e => exportTo(e, 'pdf')}),
        h('a', {class: 'btn btn-ghost btn-sm no-prefetch', href: base + '/download/docx', text: 'Word',
                title: 'Export this note as a Word document', onclick: e => exportTo(e, 'docx')}),
        // A meeting's notes are deleted with the meeting (the server refuses here).
        (opts.onDelete && !compact && !meetingId && PM.can.edit) ? h('button', {type: 'button', class: 'btn btn-danger-ghost btn-sm', text: 'Delete', onclick: deleteNote}) : null);
      root.appendChild(h('div', {class: 'pm-n-top'}, backBtn, titleIn, compact ? h('span', {class: 'pm-n-grow'}) : null, statusEl, acts));

      bannerBox = h('div', {class: 'pm-n-banner'});
      toolBox = tableTools = null;
      if (editable) {
        toolBox = h('div', {class: 'pm-n-tools', role: 'toolbar', 'aria-label': 'Formatting'});
        let group = h('span', {class: 'pm-n-tgroup'});
        TOOLS.forEach(t => {
          if (!t) { toolBox.appendChild(group); group = h('span', {class: 'pm-n-tgroup'}); return; }
          toolBtns[t[0]] = toolButton(t);
          group.appendChild(toolBtns[t[0]]);
        });
        toolBox.appendChild(group);
        tableTools = h('span', {class: 'pm-n-tgroup pm-n-ttable', hidden: true},
          toolButton(['row', '+ Row', 'Add a row below']), toolButton(['col', '+ Column', 'Add a column to the right']),
          toolButton(['deltable', 'Delete table', 'Delete this table']));
        toolBox.appendChild(tableTools);
        if (Array.isArray(opts.extraTools) && opts.extraTools.length) {
          extraBox = h('span', {class: 'pm-n-tgroup pm-n-textra'});
          opts.extraTools.forEach(t => {
            if (!t || typeof t.run !== 'function') return;
            const b = toolButton([t.key || 'extra', t.label || '', t.title || t.label || ''], () => { if (!t.show || t.show()) t.run(api); });
            b._pmTool = t;
            extraBox.appendChild(b);
          });
          toolBox.appendChild(extraBox);
          syncExtra();
        }
        root.appendChild(toolBox);
        stick();
      }
      root.appendChild(bannerBox);

      if (editable) {
        body = h('div', {class: 'pm-n-body', contenteditable: 'true', role: 'textbox', 'aria-multiline': 'true', 'aria-label': 'Note text',
                         spellcheck: 'true', data: {placeholder: compact ? 'Notes from the meeting…' : 'Write here…'}});
        body.addEventListener('input', changed);
        body.addEventListener('paste', onPaste);
        body.addEventListener('drop', onDrop);
        body.addEventListener('dragover', e => e.preventDefault());
        body.addEventListener('focus', () => {
          exec('defaultParagraphSeparator', 'p');
          exec('styleWithCSS', false);
          ensureParagraph();
        });
        body.addEventListener('blur', () => {
          const n = cur;
          // Out of the note: tidy what the browser left behind, save now,
          // and take a newer text that was waiting for exactly this moment.
          setTimeout(() => {
            if (cur !== n || !body || document.activeElement === body) return;
            if (toolBox && toolBox.contains(document.activeElement)) return;      // using the toolbar by keyboard
            if (floatBtn && document.activeElement === floatBtn) return;
            if (foreignDialog()) return;                                           // the link box
            hideFloat();
            scrubLive(body);
            flush().then(() => { if (cur === n && n.behind && !stillDirty()) refreshOpen(); });
          }, 0);
        });
      } else {
        body = h('div', {class: 'pm-n-body is-readonly'});
      }
      body.addEventListener('click', onBadgeClick);
      root.appendChild(body);
      if (editable && typeof opts.onSelectionTask === 'function') {
        floatBtn = h('button', {type: 'button', class: 'btn btn-sm btn-primary pm-n-float', text: '+ Make task', hidden: true,
                                title: 'Make a task from the selected text'});
        floatBtn.addEventListener('mousedown', e => e.preventDefault());       // the selection stays
        floatBtn.addEventListener('click', () => { hideFloat(); if (PM.can.edit) opts.onSelectionTask(api); });
        root.appendChild(floatBtn);
      }
      metaEl = h('div', {class: 'pm-n-meta'});
      root.appendChild(metaEl);
      applyNote(note);
      startPoll();
    }
    // "A dialog is open" used to mean "the link box". An editor that itself
    // sits in a dialog must still flush on blur: only a dialog ABOVE it counts.
    function foreignDialog() {
      if (!PM.dialogOpen()) return false;
      const all = document.querySelectorAll('.modal-overlay.pm-dialog');
      const top = all.length ? all[all.length - 1] : null;
      return !(top && top.contains(root));
    }

    // The toolbar stays in reach in a long note: it sticks just under the
    // project header (whose height this file can only measure) — or, inside
    // a dialog, at the top of the dialog's own scroller.
    function stick() {
      if (!root.isConnected) return;
      if (root.closest('.modal-overlay')) { root.style.setProperty('--pm-n-stick', '0px'); return; }
      const ph = document.getElementById('pm-head');
      if (!ph) return;
      const top = parseFloat(window.getComputedStyle(ph).top) || 0;
      root.style.setProperty('--pm-n-stick', Math.max(0, Math.round(top + ph.offsetHeight)) + 'px');
    }

    /* ── Poll (meeting views) ────────────────────────────────────────────── */
    function stopPoll() { clearInterval(pollTimer); pollTimer = null; }
    function startPoll() {
      stopPoll();
      if (!opts.poll) return;
      pollTimer = setInterval(pollOnce, 10000);
    }
    async function pollOnce() {
      const n = cur;
      if (!n || dead || pollBusy || document.hidden || !root.isConnected || n.saving || n.conflict || n.gone) return;
      if (n.editable && (n.dirty || stillDirty())) return;
      pollBusy = true;
      let j = null;
      try { j = await PM.api('GET', '/notes/' + n.id); }
      catch (e) { if (e.status === 404 && cur === n) remoteHead(null); }
      finally { pollBusy = false; }
      if (!j || cur !== n || dead || n.saving || n.conflict) return;
      const mid = j.note.meeting_id ? +j.note.meeting_id : null;
      if (mid !== n.meetingId) {             // the meeting was deleted: an ordinary note now
        n.meetingId = mid;
        syncRights();
        if (cur !== n) return;
      }
      if (j.note.rev > n.rev) {
        if (!stillDirty() && !hasFocus()) applyNote(j.note);
        else if (!n.behind) { n.behind = j.note.updated_name || 'Someone'; setMeta(); }
      }
    }

    /* ── Versions ────────────────────────────────────────────────────────── */
    function versionsDialog() {
      const n = cur;
      if (!n) return;
      flush().then(() => {
        if (cur !== n) return;
        const d = PM.dialog({title: 'Versions — ' + (n.title || 'Untitled'), wide: true, noDirtyGuard: true});
        d.el.classList.add('pm-n-vdlg');
        const list = h('div', {class: 'pm-list pm-n-vlist'}, h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
        const view = h('div', {class: 'pm-n-vview'}, h('p', {class: 'pm-note', text: 'Pick a version to read it.'}));
        d.body.append(h('div', {class: 'pm-n-vers'}, list, view));
        let picked = null, seq = 0;
        const restore = h('button', {type: 'button', class: 'btn btn-primary', text: 'Restore this version', disabled: true});
        restore.addEventListener('click', () => {
          if (!picked || !rightsNow(n.meetingId)) return;
          PM.confirm('Restore this version? The text the note has now is kept as a version too, so you can go back.', 'Restore').then(ok => {
            if (!ok) return;
            busy(restore, PM.api('POST', '/notes/' + n.id + '/versions/' + picked + '/restore')).then(resp => {
              d.close();
              PM.toast('✓ Version restored');
              if (cur === n) applyNote(resp.note);
              wrote(resp);
              if (opts.onCopied) opts.onCopied();          // the list re-reads (title / order)
            }, e => {
              if (e.status === 409) PM.toast('The note changed while you were looking — close this and try again.', true); else say(e);
            });
          });
        });
        function show(v, btn) {
          const my = ++seq;
          Array.from(list.children).forEach(b => b.classList.toggle('is-picked', b === btn));
          clear(view).appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
          PM.api('GET', '/notes/' + n.id + '/versions/' + v.id).then(j => {
            if (my !== seq) return;
            picked = v.id;
            restore.disabled = !rightsNow(n.meetingId);
            const text = h('div', {class: 'pm-n-body is-readonly'});
            text.innerHTML = j.version.body_html || '';          // server-sanitized, like the note itself
            clear(view).append(h('h3', {class: 'pm-n-vtitle', text: j.version.title || 'Untitled'}),
              h('p', {class: 'pm-note', text: 'As ' + (j.version.saver_name || 'someone') + ' left it — replaced ' + fmtWhen(j.version.at)}),
              text.firstChild ? text : h('p', {class: 'pm-note', text: '(This version was empty.)'}));
          }, e => { if (my === seq) clear(view).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.message})); });
        }
        PM.api('GET', '/notes/' + n.id + '/versions').then(j => {
          clear(list);
          const vs = j.versions || [];
          if (!vs.length) {
            list.appendChild(h('p', {class: 'pm-empty', text: 'No earlier versions yet.'}));
            clear(view).appendChild(h('p', {class: 'pm-note', text: 'While a note is edited, a version is kept every ten minutes and whenever someone else takes over. The newest 50 are kept.'}));
            return;
          }
          vs.forEach(v => {
            const b = h('button', {type: 'button', class: 'pm-row'},
              h('span', {class: 'pm-row-main'}, h('span', {class: 'pm-row-title', text: fmtWhen(v.at)}),
                h('span', {class: 'pm-row-sub', style: 'display:block', text: [v.saver_name, v.title].filter(Boolean).join(' · ')})));
            b.addEventListener('click', () => show(v, b));
            list.appendChild(b);
          });
        }, e => { clear(list).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.message})); });
        d.footer.append(h('button', {type: 'button', class: 'btn btn-ghost', text: 'Close', onclick: () => d.close()}));
        if (rightsNow(n.meetingId)) d.footer.appendChild(restore);
      });
    }

    /* ── Rights, state, visibility ───────────────────────────────────────── */
    async function rebuildFromServer() {
      const n = cur;
      if (!n) return;
      let j;
      try { j = await PM.api('GET', '/notes/' + n.id); }
      catch (e) { if (e.status === 404 && cur === n) remoteHead(null); return; }
      if (cur !== n || dead) return;
      buildEditor(j.note);
    }
    function syncRights() {
      const n = cur;
      if (!n || n.editable === rightsNow(n.meetingId)) return;
      // My rights changed (role, archive). Rebuild only when nothing would be lost.
      if (!stillDirty()) rebuildFromServer();
      else { n.error = 'You can no longer edit this — your last changes were not saved.'; n.tooLong = false; setStatus(); drawBanner(); }
    }

    let readyResolve;
    const ready = new Promise(r => { readyResolve = r; });
    const api = {
      el: root,
      ready,
      get noteId() { return cur ? cur.id : (opts.note ? opts.note.id : +opts.noteId || null); },
      rev: () => cur ? cur.rev : null,
      meetingId: () => cur ? cur.meetingId : null,
      head,
      flush,
      isDirty: () => !!(cur && cur.editable && (stillDirty() || cur.saving)),
      leave,
      selection,
      markLine,
      makeTask,
      remoteHead,
      refresh: refreshOpen,
      destroy() {
        if (dead) return Promise.resolve();
        const n = cur;
        const last = (n && n.editable && !n.conflict && !n.gone && stillDirty()) ? save() : Promise.resolve();
        dead = true;
        stopPoll();
        liveEditors.delete(api);
        return last.then(() => {
          if (n) clearTimeout(n.timer);
          cur = null;
          root.remove();
        }, () => { cur = null; root.remove(); });
      },
      // Registry hooks (this file only).
      _onSel: onSel,
      _pagehide: pagehide,
      _mustWarn: mustWarn,
      _stick: stick,
      _visible() {
        if (!opts.poll) return;              // (the Notes tab keeps its old behaviour: its list re-reads)
        if (document.hidden) flush(); else pollOnce();
      },
      _state() {
        if (!root.isConnected) return;
        stick();
        syncRights();
        syncExtra();
        if (floatBtn && !PM.can.edit) hideFloat();
      },
    };
    liveEditors.add(api);
    if (opts.note) { buildEditor(opts.note); readyResolve(api); }
    else {
      root.appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
      PM.api('GET', '/notes/' + (+opts.noteId)).then(j => {
        if (dead) return;
        buildEditor(j.note);
        readyResolve(api);
      }, e => {
        if (dead) return;
        clear(root).appendChild(h('p', {class: 'pm-empty', role: 'alert', text: e.status === 404 ? 'That item no longer exists.' : e.message}));
        readyResolve(api);
      });
    }
    return api;
  };

  /* ═══ Tab: Notes ═══════════════════════════════════════════════════════ */
  // The list + one PM.noteEditor. Meeting notes are listed too (3.75.0), with
  // a "Meeting · <date>" chip; opened here they are edited in place (rights:
  // PM.can.note) and offer "Open meeting" (PM.openMeeting, when the meetings
  // file is loaded).
  PM.registerTab('notes', (function () {
    let pane = null, wrap = null, listBox = null, edBox = null, newBtn = null;
    let notes = null, listSeq = 0, listLatest = null, openSeq = 0;
    let ed = null;            // the open note's editor

    function mount(el) {
      pane = el;
      newBtn = h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: '+ New note', data: {fk: 'new'}, onclick: newNote});
      listBox = h('div', {class: 'pm-n-items'});
      edBox = h('div', {class: 'form-section pm-n-editor'});
      wrap = h('div', {class: 'pm-notes'},
        h('div', {class: 'form-section pm-n-list'},
          h('div', {class: 'form-section-header'}, h('span', {text: 'Notes'}), h('span', {class: 'pm-h-actions'}, newBtn)),
          listBox),
        edBox);
      pane.appendChild(wrap);
      listBox.appendChild(h('p', {class: 'pm-loading', role: 'status', text: 'Loading…'}));
      drawEmptyEditor();
    }

    /* ── The list ────────────────────────────────────────────────────────── */
    // A call that a newer one overtook resolves when the NEWEST has drawn.
    function loadList() {
      if (!pane) return Promise.resolve();
      const my = ++listSeq;
      listLatest = loadListNow(my);
      return listLatest;
    }
    async function loadListNow(my) {
      let j;
      try {
        j = await PM.api('GET', '/notes');
      } catch (e) {
        if (my !== listSeq) return listLatest;
        if (notes) return;
        clear(listBox).appendChild(h('div', {class: 'pm-empty', role: 'alert'}, e.message,
          h('div', null, h('button', {type: 'button', class: 'btn btn-ghost', text: 'Retry', onclick: loadList}))));
        return;
      }
      if (my !== listSeq) return listLatest;
      notes = j.notes || [];
      drawList();
      if (!ed) { if (!edBox.firstChild || edBox.querySelector('.pm-n-none')) drawEmptyEditor(); return; }
      const id = ed.noteId;
      ed.remoteHead(notes.find(x => x.id === id) || null);
    }
    function meetingChip(n) {
      return n.meeting_id ? h('span', {class: 'pm-n-chip', text: 'Meeting' + (n.meeting_date ? ' · ' + PM.fmtDate(n.meeting_date) : '')}) : null;
    }
    function drawList() {
      if (!notes) return;
      newBtn.hidden = !PM.can.edit;
      keepFocus(listBox, () => {
        clear(listBox);
        if (!notes.length) {
          listBox.appendChild(h('div', {class: 'pm-empty'}, 'No notes yet.',
            h('span', {class: 'pm-empty-sub', text: 'Meeting notes, site visits, decisions — kept with the project.'}),
            PM.can.edit ? h('div', null, h('button', {type: 'button', class: 'btn btn-primary btn-sm', text: 'Write the first note', data: {fk: 'new1'}, onclick: newNote})) : null));
          return;
        }
        const openId = ed ? ed.noteId : null;
        notes.forEach(n => {
          const on = openId === n.id;
          listBox.appendChild(h('button', {type: 'button', class: 'pm-n-item' + (on ? ' is-on' : ''), 'aria-current': on ? 'true' : null,
                                           data: {fk: 'n' + n.id, note: n.id}, onclick: () => openNote(n.id)},
            h('span', {class: 't', text: n.title || 'Untitled'}),
            h('span', {class: 's'}, meetingChip(n), byWhen(n.updated_name, n.updated_at))));
        });
      });
    }
    function patchList(hd) {
      if (!notes) return;
      const row = notes.find(x => x.id === hd.id);
      if (row) Object.assign(row, {id: hd.id, title: hd.title, rev: hd.rev, updated_name: hd.updated_name, updated_at: hd.updated_at});
      else notes.unshift(Object.assign({meeting_id: null, meeting_title: '', meeting_date: null}, hd));
      drawList();
    }

    /* ── Editor shell ────────────────────────────────────────────────────── */
    function drawEmptyEditor() {
      wrap.classList.remove('is-open');
      clear(edBox).appendChild(h('div', {class: 'pm-empty pm-n-none'},
        !notes ? '' : notes.length ? 'Pick a note from the list.' : 'A note you write opens here.'));
    }
    function dropEditor() {
      if (ed) { const old = ed; ed = null; old.destroy(); }
    }
    // The editor closed itself (back, deleted, "Close it"): out of the
    // registry, back to the placeholder.
    function closed(which, reload) {
      if (ed === which) dropEditor(); else if (which) which.destroy();
      drawEmptyEditor();
      if (reload) loadList(); else drawList();
    }
    function buildEditor(note) {
      dropEditor();
      clear(edBox);
      wrap.classList.add('is-open');
      const mid = note.meeting_id ? +note.meeting_id : null;
      let me = null;
      const openMeeting = (mid && typeof PM.openMeeting === 'function')
        ? h('button', {type: 'button', class: 'btn btn-ghost btn-sm', text: 'Open meeting',
                       onclick: () => (me ? me.flush() : Promise.resolve()).then(() => PM.openMeeting(mid))})
        : null;
      me = ed = PM.noteEditor({
        host: edBox, note,
        onBack: () => closed(me, false),
        onDelete: () => closed(me, true),
        onClosed: why => closed(me, why === 'deleted'),
        onHead: patchList,
        onCopied: () => loadList(),
        topExtra: openMeeting ? [openMeeting] : null,
      });
      drawList();
    }
    async function leave() {
      return ed ? ed.leave() : true;
    }
    async function openNote(id, force) {
      id = +id;
      if (ed && ed.noteId === id && !force) { wrap.classList.add('is-open'); return; }
      if (!(await leave())) return;
      const my = ++openSeq;
      let j;
      try { j = await PM.api('GET', '/notes/' + id); }
      catch (e) {
        if (my !== openSeq) return;
        PM.toast(e.status === 404 ? 'That item no longer exists.' : e.message, true);
        if (ed && ed.noteId === id) { dropEditor(); drawEmptyEditor(); }
        return;
      }
      if (my !== openSeq) return;
      buildEditor(j.note);
    }
    function newNote() {
      if (!PM.can.edit) return;
      leave().then(ok => {
        if (!ok) return;
        const my = ++openSeq;
        busy(newBtn, PM.api('POST', '/notes', {})).then(resp => {
          wrote(resp, true);
          if (my !== openSeq) return;
          buildEditor(resp.note);
          loadList();
          const t = edBox.querySelector('.pm-n-title');
          if (t) t.focus();
        }, say);
      });
    }

    /* ── State, visibility, tab ──────────────────────────────────────────── */
    // (The editor's own rights / toolbar upkeep runs from the registry.)
    onState(own => {
      if (!pane || PM.activeTab !== 'notes') return;
      drawList();
      if (!own) loadList();
    });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && pane && PM.activeTab === 'notes' && !PM.dialogOpen()) loadList();
    });
    return {
      mount,
      show(params) {
        const want = (params && params.note) || null;
        loadList().then(() => {
          if (want) {
            // The list knows whether it still exists: no need to ask for a note that is gone.
            if (!notes || notes.some(n => n.id === want)) openNote(want);
            else PM.toast('That item no longer exists.', true);
          } else if (!ed && notes && notes.length && !isPhone()) openNote(notes[0].id);   // desktop: show the newest
        });
      },
      hide() { if (ed) ed.flush(); },
    };
  })());
})();
