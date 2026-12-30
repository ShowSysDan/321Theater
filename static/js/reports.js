/* The Reports page (templates/reports.html). Server values: window.RPT_DATA. */
(function() {
  const H = {'X-Requested-With': 'XMLHttpRequest'};
  const esc = _esc;
  // A negative amount reads −$2,726.25 (sign before the dollar sign).
  const money = v => (v === null || v === undefined) ? '—'
    : (Number(v) < 0 ? '−' : '') + '$' + Math.abs(Number(v)).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const num = (v, d = 0) => (v === null || v === undefined) ? '—' : Number(v).toLocaleString(undefined, {maximumFractionDigits: d});
  const TABS = Array.from(document.querySelectorAll('.rpt-tab')).map(b => b.dataset.tab);
  let _tab = new URLSearchParams(location.search).get('tab');
  // No ?tab= (the sidebar link): reopen the last tab used on this device,
  // only if this account still has that tab's button.
  if (!_tab) { try { _tab = localStorage.getItem('reports.lastTab'); } catch (e) {} }
  if (!TABS.includes(_tab)) _tab = TABS[0];
  let _seq = 0;
  const _tables = {};   // id -> {cols, rows, sortKey, asc, onRow}

  // ── filters ──
  function params(extra) {
    const p = new URLSearchParams();
    const f = document.getElementById('rf-from').value, t = document.getElementById('rf-to').value;
    const v = document.getElementById('rf-venue').value, c = document.getElementById('rf-company').value;
    if (f) p.set('from', f); if (t) p.set('to', t); if (v) p.set('venue', v); if (c) p.set('company', c);
    Object.entries(drill()).forEach(([k, val]) => { if (val) p.set(k, val); });
    Object.entries(extra || {}).forEach(([k, val]) => { if (val !== '' && val != null) p.set(k, val); });
    return p.toString();
  }
  const _val = id => (document.getElementById(id) || {}).value || '';
  function drill() {
    const m = /#(\d+)\s*$/.exec(_val('rf-show'));
    return {show: m ? m[1] : '', has_type: _val('rf-has-type'), has_category: _val('rf-has-category'),
            position: _val('rf-position'), tech: _val('rf-tech')};
  }
  function moreCount() {
    const n = Object.values(drill()).filter(Boolean).length;
    document.getElementById('rf-more-count').textContent = n ? n : '';
  }
  window.rptToggleMore = function() {
    const el = document.getElementById('rf-more');
    el.hidden = !el.hidden;
  };
  window.rptClearMore = function() {
    ['rf-show', 'rf-has-type', 'rf-has-category', 'rf-position', 'rf-tech'].forEach(id => {
      const el = document.getElementById(id); if (el) el.value = '';
    });
    moreCount(); rptLoad();
  };
  ['rf-has-type', 'rf-has-category', 'rf-position', 'rf-tech'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.addEventListener('change', () => { moreCount(); rptLoad(); });
  });
  (function() {
    const el = document.getElementById('rf-show');
    el.addEventListener('change', () => { moreCount(); rptLoad(); });
    el.addEventListener('input', () => { if (!el.value) { moreCount(); rptLoad(); } });
  })();
  // ── PDF: the server renders the same JSON this tab shows ──
  // Item History selection — kept across reloads of the tab and in the URL.
  const _q0 = new URLSearchParams(location.search);
  // ?tech=<id> (Archived Technicians → Work history) pre-selects the tech filter.
  (function() {
    const el = document.getElementById('rf-tech'), v = _q0.get('tech');
    if (el && v && el.querySelector(`option[value="${CSS.escape(v)}"]`)) { el.value = v; moreCount(); }
  })();
  // (3.47.0) several items and several units: ?item=3,9&unit=41,42 — a
  // single id (older links) reads the same way.
  const _idList = v => String(v || '').split(',').map(x => x.trim()).filter(x => /^\d+$/.test(x));
  const _item = {types: _idList(_q0.get('item')), units: _idList(_q0.get('unit'))};
  function _itemUrl() {
    try {
      const u = new URL(location.href);
      [['item', _item.types], ['unit', _item.units]].forEach(([k, v]) => {
        if (v.length) u.searchParams.set(k, v.join(',')); else u.searchParams.delete(k);
      });
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  const _unitNames = {}, _sensorNames = {};     // id -> name, for saved-report labels
  const _itemParams = () => ({type_ids: _item.types.join(','), unit_ids: _item.units.join(',')});
  window.rptItemClear = function() { _item.types = []; _item.units = []; rptLoad(); };
  window.rptOpenItem = function(typeId, unitId) {
    _item.types = _idList(typeId); _item.units = _idList(unitId);
    rptCloseModal();
    setTab('items');
  };
  // Assets tab: report on only some items, or leave some out.
  const _assetSel = {ids: _idList(_q0.get('types')), mode: _q0.get('types_mode') === 'exclude' ? 'exclude' : 'only'};
  const _assetParams = () => _assetSel.ids.length
    ? {types: _assetSel.ids.join(','), types_mode: _assetSel.mode === 'exclude' ? 'exclude' : ''} : {};
  function _assetUrl() {
    try {
      const u = new URL(location.href);
      if (_assetSel.ids.length) u.searchParams.set('types', _assetSel.ids.join(',')); else u.searchParams.delete('types');
      if (_assetSel.ids.length && _assetSel.mode === 'exclude') u.searchParams.set('types_mode', 'exclude'); else u.searchParams.delete('types_mode');
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  window.rptAssetMode = function(m) { _assetSel.mode = m === 'exclude' ? 'exclude' : 'only'; if (_assetSel.ids.length) rptLoad(); };
  window.rptAssetClear = function() { _assetSel.ids = []; _assetSel.mode = 'only'; rptLoad(); };

  // Sound Levels selection — kept across reloads of the tab and in the URL.
  const _sound = {group: _q0.get('group') || 'sensor', monitors: _idList(_q0.get('monitors')),
                  limit: _q0.get('limit') || '', peak: _q0.get('peak_limit') || ''};
  // Leq and peak have their own flag levels: peaks run 10-15 dB above Leq,
  // so one number for both flagged every row's peak.
  const _soundParams = () => ({group: _sound.group === 'sensor' ? '' : _sound.group,
                               monitors: _sound.monitors.join(','), limit: _sound.limit,
                               peak_limit: _sound.peak});
  function _soundUrl() {
    try {
      const u = new URL(location.href);
      Object.entries(_soundParams()).forEach(([k, v]) => { if (v) u.searchParams.set(k, v); else u.searchParams.delete(k); });
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  window.rptSoundApply = function() {
    _sound.group = _val('rs-group') || 'sensor';
    _sound.limit = _val('rs-limit');
    _sound.peak = _val('rs-peak-limit');
    rptLoad();
  };

  // Guest Comments selection (3.62.0) — kept across reloads of the tab and
  // in the URL. The two vocabularies are guest_survey.CATEGORY_ORDER /
  // CATEGORY_LABELS and guest_survey.SENTIMENTS: keep them in step, they are
  // what the server classifies a comment into.
  const GUEST_AREAS = [['acoustics', 'ACOUSTICS'], ['audio', 'SPEAKERS/AUDIO'],
                       ['assistive', 'ASSISTIVE LISTENING'], ['lighting', 'LIGHTING'],
                       ['video', 'VIDEO/SCREENS'], ['sightlines', 'VISUAL/SIGHTLINES'],
                       ['other_tech', 'OTHER TECHNICAL']];
  const GUEST_SENTIMENTS = [['positive', 'Positive'], ['negative', 'Negative'],
                            ['mixed', 'Mixed'], ['neutral', 'Neutral']];
  const GUEST_PILL = {positive: 'ok', negative: 'bad', mixed: 'warn', neutral: 'dim'};
  const _guestOk = (pairs, v) => pairs.some(p => p[0] === String(v || '')) ? String(v) : '';
  const _guest = {area: _guestOk(GUEST_AREAS, _q0.get('area')),
                  sentiment: _guestOk(GUEST_SENTIMENTS, _q0.get('sentiment'))};
  const _guestParams = () => ({area: _guest.area, sentiment: _guest.sentiment});
  function _guestUrl() {
    try {
      const u = new URL(location.href);
      Object.entries(_guestParams()).forEach(([k, v]) => { if (v) u.searchParams.set(k, v); else u.searchParams.delete(k); });
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  window.rptGuestApply = function() {
    _guest.area = _guestOk(GUEST_AREAS, _val('rg-area'));
    _guest.sentiment = _guestOk(GUEST_SENTIMENTS, _val('rg-sentiment'));
    rptLoad();
  };
  // The loader fills these after the body is drawn (its own controls are
  // wiped before it runs, so it never reads them).
  function guestFill(id, pairs, value) {
    const el = document.getElementById(id);
    if (!el) return;
    while (el.options.length > 1) el.remove(1);
    pairs.forEach(([k, label]) => {
      const o = document.createElement('option');
      o.value = k; o.textContent = label;
      el.appendChild(o);
    });
    el.value = value || '';
  }
  // Copy for e-mail: the subject, a blank line, then the report — the same
  // block the box shows, so a browser that refuses the clipboard (plain HTTP
  // on the LAN has no secure context) only has to be told to press Ctrl+C.
  window.rptGuestCopy = async function() {
    const pre = document.getElementById('rg-email'), note = document.getElementById('rg-copied');
    if (!pre) return;
    try {
      if (!navigator.clipboard || !navigator.clipboard.writeText) throw new Error('no clipboard');
      await navigator.clipboard.writeText(pre.textContent);
      if (note) note.textContent = 'Copied. Paste it into a new e-mail — the first line is the subject.';
      return;
    } catch (e) {}
    try {
      const r = document.createRange();
      r.selectNodeContents(pre);
      const sel = window.getSelection();
      sel.removeAllRanges(); sel.addRange(r);
    } catch (e) {}
    if (note) note.textContent = 'This browser did not let the page copy the text. The text below is selected. Press Ctrl/⌘+C.';
  };

  // ── multi-select picker: a button + a panel of searchable checkboxes ──
  // groups = [{label, options: [{id, label, sub?}]}]. The choice is applied
  // (onApply(ids)) when the panel closes with Apply or a click outside — so
  // ticking ten boxes reloads the report once. Esc cancels: the ticks made
  // since the panel opened are discarded.
  // A group (a type with child items) is marked as one and listed first in
  // its category; its items say which group they are in.
  const ASSET_TYPES = RPT_DATA.assetTypes;
  const TYPE_BY_ID = {};
  ASSET_TYPES.forEach(t => { TYPE_BY_ID[String(t.id)] = t; });
  const KIDS = {};
  ASSET_TYPES.forEach(t => { if (t.parent_type_id && TYPE_BY_ID[String(t.parent_type_id)]) (KIDS[String(t.parent_type_id)] = KIDS[String(t.parent_type_id)] || []).push(t); });
  const ITEM_GROUPS = (function() {
    const cats = RPT_DATA.assetCategories;
    const opt = t => {
      const id = String(t.id), n = (KIDS[id] || []).length, parent = TYPE_BY_ID[String(t.parent_type_id || '')];
      return {id, label: t.name, group: n > 0,
              sub: n ? `group · all ${n} item${n === 1 ? '' : 's'}` : (parent ? `in ${parent.name}` : '')};
    };
    const order = list => list.map(opt).sort((a, b) => (b.group - a.group) || 0);
    const out = cats.map(c => ({label: c.name, options: order(ASSET_TYPES.filter(t => t.category_id === c.id))}))
      .filter(g => g.options.length);
    const rest = ASSET_TYPES.filter(t => !cats.some(c => c.id === t.category_id));
    if (rest.length) out.push({label: 'Other', options: order(rest)});
    return out;
  })();
  // "Projectors" rather than "3 items (Projector 10K, Projector 20K Laser,
  // Projectors)": an item whose group is also picked is already in it.
  function itemsTitle(ids, fallback) {
    const top = ids.filter(id => { const t = TYPE_BY_ID[id]; return !(t && t.parent_type_id && ids.includes(String(t.parent_type_id))); });
    const names = top.map(id => (TYPE_BY_ID[id] || {}).name).filter(Boolean);
    if (!names.length || names.length !== top.length) return fallback;
    return names.length === 1 ? names[0] : `${names.length} items (${names.slice(0, 4).join(', ')}${names.length > 4 ? ', …' : ''})`;
  }
  let _multiOpen = null;      // {host, close}
  function rptMulti(hostId, o) {
    const host = document.getElementById(hostId);
    if (!host) return;
    const all = o.groups.flatMap(g => g.options);
    let sel = new Set((o.selected || []).map(String).filter(id => all.some(x => x.id === id)));
    const label = () => {
      if (!sel.size) return o.empty || 'Any';
      const names = all.filter(x => sel.has(x.id)).map(x => x.label);
      return names.length <= 2 ? names.join(', ') : `${names[0]}, ${names[1]} +${names.length - 2}`;
    };
    host.innerHTML = `<button type="button" class="field-input rpt-multi-btn" aria-haspopup="listbox" aria-expanded="false"${o.disabled ? ' disabled' : ''}>
        <span class="lbl"></span><span class="n" hidden></span><span aria-hidden="true">▾</span></button>
      <div class="rpt-multi-panel" hidden>
        <div class="rpt-multi-top"><input type="search" class="field-input" placeholder="Search…" aria-label="Search">
          <button type="button" class="btn btn-xs btn-ghost" data-act="all">All shown</button>
          <button type="button" class="btn btn-xs btn-ghost" data-act="none">None</button></div>
        <div class="rpt-multi-list" role="listbox" aria-multiselectable="true"></div>
        <div class="rpt-multi-foot"><span class="cnt"></span>
          <button type="button" class="btn btn-sm btn-primary" data-act="apply">Apply</button></div>
      </div>`;
    const btn = host.querySelector('.rpt-multi-btn'), panel = host.querySelector('.rpt-multi-panel');
    const list = host.querySelector('.rpt-multi-list'), q = host.querySelector('input[type=search]');
    const paint = () => {
      btn.querySelector('.lbl').textContent = label();
      btn.title = all.filter(x => sel.has(x.id)).map(x => x.label).join(', ');
      const n = btn.querySelector('.n'); n.hidden = sel.size < 3; n.textContent = sel.size;
      const pending = !panel.hidden && before() !== opened;
      host.querySelector('.cnt').textContent = (sel.size ? `${sel.size} picked` : (o.empty || 'Any'))
        + (pending ? ' · Apply to use these' : '');
    };
    const draw = () => {
      const needle = q.value.trim().toLowerCase();
      list.textContent = '';
      let shown = 0;
      o.groups.forEach((g, gi) => {
        const opts = g.options.filter(x => !needle || x.label.toLowerCase().includes(needle)
          || g.label.toLowerCase().includes(needle) || (x.sub || '').toLowerCase().includes(needle));
        if (!opts.length) return;
        const h = document.createElement('div');
        h.className = 'rpt-multi-group';
        h.append(g.label);
        if (opts.length > 1) {
          const b = document.createElement('button');
          b.type = 'button';
          const every = opts.every(x => sel.has(x.id));
          b.textContent = every ? 'clear' : 'all';
          b.addEventListener('click', () => { opts.forEach(x => every ? sel.delete(x.id) : sel.add(x.id)); draw(); paint(); });
          h.appendChild(b);
        }
        list.appendChild(h);
        opts.forEach(x => {
          const l = document.createElement('label');
          l.className = 'rpt-multi-opt';
          const c = document.createElement('input');
          c.type = 'checkbox'; c.checked = sel.has(x.id); c.dataset.id = x.id;
          c.addEventListener('change', () => { c.checked ? sel.add(x.id) : sel.delete(x.id); paint(); });
          const t = document.createElement('span'); t.textContent = x.label;
          l.append(c, t);
          if (x.sub) { const sb = document.createElement('span'); sb.className = 'sub'; sb.textContent = x.sub; l.appendChild(sb); }
          list.appendChild(l);
          shown++;
        });
      });
      if (!shown) { const e = document.createElement('div'); e.className = 'rpt-multi-empty'; e.textContent = all.length ? 'No match.' : (o.none || 'Nothing to select.'); list.appendChild(e); }
    };
    const before = () => Array.from(sel).sort().join(',');
    let opened = '';
    const close = (apply) => {
      if (panel.hidden) return;
      panel.hidden = true; btn.setAttribute('aria-expanded', 'false');
      if (_multiOpen && _multiOpen.host === host) _multiOpen = null;
      if (apply !== false && before() !== opened) o.onApply(Array.from(sel));
    };
    btn.addEventListener('click', () => {
      if (!panel.hidden) { close(); return; }
      if (_multiOpen) _multiOpen.close();
      opened = before(); q.value = ''; draw();
      panel.hidden = false; btn.setAttribute('aria-expanded', 'true');
      _multiOpen = {host, close};
      setTimeout(() => q.focus());
    });
    q.addEventListener('input', draw);
    panel.addEventListener('click', e => {
      const act = (e.target.closest('[data-act]') || {}).dataset;
      if (!act) return;
      if (act.act === 'apply') close();
      else if (act.act === 'all') { list.querySelectorAll('input[type=checkbox]').forEach(c => sel.add(c.dataset.id)); draw(); paint(); }
      else if (act.act === 'none') { list.querySelectorAll('input[type=checkbox]').forEach(c => sel.delete(c.dataset.id)); draw(); paint(); }
    });
    panel.addEventListener('keydown', e => {
      if (e.key !== 'Escape') return;
      e.stopPropagation();
      sel = new Set(opened ? opened.split(',') : []);   // discard this visit's edits
      close(false); paint(); btn.focus();
    });
    paint();
  }
  document.addEventListener('mousedown', e => {
    if (_multiOpen && !_multiOpen.host.contains(e.target)) _multiOpen.close();
  });
  // Advance Fields selection — kept across reloads of the tab and in the URL.
  const _adv = {field: _q0.get('field') || '', answer: _q0.get('answer') || '',
                q: _q0.get('q') || '', include: _q0.get('include') || 'answered'};
  function _advUrl() {
    try {
      const u = new URL(location.href);
      ['field', 'answer', 'q', 'include'].forEach(k => {
        if (_adv[k] && !(k === 'include' && _adv[k] === 'answered')) u.searchParams.set(k, _adv[k]);
        else u.searchParams.delete(k);
      });
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  // Missing Info selection (3.89.0) — in the URL like the Advance tab's.
  const _miss = {missing: _q0.get('missing') || 'any', when: _q0.get('when') || 'all',
                 undated: _q0.get('undated') !== '0'};
  const _missParams = () => ({missing: _miss.missing === 'any' ? '' : _miss.missing,
                              when: _miss.when === 'all' ? '' : _miss.when,
                              undated: _miss.undated ? '' : '0'});
  function _missUrl() {
    try {
      const u = new URL(location.href);
      const p = _missParams();
      Object.keys(p).forEach(k => { if (p[k]) u.searchParams.set(k, p[k]); else u.searchParams.delete(k); });
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  window.rptMissApply = function() {
    _miss.missing = _val('rm-missing') || 'any';
    _miss.when = _val('rm-when') || 'all';
    const u = document.getElementById('rm-undated');
    _miss.undated = !u || u.checked;
    rptLoad();
  };
  // Post-Show Notes selection (3.105.0) — own parameter names, so a link never
  // mixes them with the Advance Fields text / show filters.
  const NOTE_TYPES = RPT_DATA.noteTypes;
  const _noteOk = v => NOTE_TYPES.some(t => t[0] === v) ? v : '';
  const _notesShowsOk = v => ['all', 'blank'].includes(v) ? v : '';
  const _notes = {note: _noteOk(_q0.get('note')), q: _q0.get('note_q') || '', shows: _notesShowsOk(_q0.get('note_shows'))};
  const _notesParams = () => ({note: _notes.note, note_q: _notes.q, note_shows: _notes.shows});
  function _notesUrl() {
    try {
      const u = new URL(location.href);
      Object.entries(_notesParams()).forEach(([k, v]) => { if (v) u.searchParams.set(k, v); else u.searchParams.delete(k); });
      history.replaceState(null, '', u);
    } catch (e) {}
  }
  window.rptNotesApply = function() {
    _notes.note = _noteOk(_val('rn-note'));
    _notes.q = _val('rn-q').trim();
    _notes.shows = _notesShowsOk(_val('rn-shows'));
    rptLoad();
  };
  // By Venue (3.107.0): '' = with notes and comments, 'brief' = without.
  const _ven = {detail: _q0.get('detail') === 'brief' ? 'brief' : ''};
  const _venParams = () => ({detail: _ven.detail});
  window.rptVenueApply = function() {
    _ven.detail = _val('rv-detail') === 'brief' ? 'brief' : '';
    try {
      const u = new URL(location.href);
      if (_ven.detail) u.searchParams.set('detail', _ven.detail); else u.searchParams.delete('detail');
      history.replaceState(null, '', u);
    } catch (e) {}
    rptLoad();
  };
  const _advParams = () => ({field: _adv.field, answer: _adv.answer, q: _adv.q,
                             include: _adv.include === 'answered' ? '' : _adv.include});
  window.rptAdvApply = function() {
    const f = _val('ra-field');
    if (f !== _adv.field) _adv.answer = '';     // a new field's answers differ
    else _adv.answer = _val('ra-answer');
    _adv.field = f; _adv.q = _val('ra-q').trim(); _adv.include = _val('ra-include') || 'answered';
    rptLoad();
  };
  const PDF_KEY = {venues: 'venues', income: 'income', missing: 'missing', advance: 'advance', items: 'items', overview: 'overview', groups: 'groups', assets: 'assets', rentals: 'rentals',
                   labor: 'labor', lines: 'lines', breaks: 'breaks', variance: 'variance', piano: 'piano',
                   sound: 'sound', guest: 'guest', postnotes: 'postnotes'};
  function openPdf(report, extra) {
    window.open('/reports/pdf?' + params(Object.assign({report}, extra || {})), '_blank', 'noopener');
  }
  // The current tab's own filters as query params — the PDF and a saved
  // report both use exactly this.
  function tabExtras() {
    const extra = {};
    if (_tab === 'rentals') {
      extra.asset_category_id = _rent.cat; extra.asset_type_id = _rent.type;
    }
    if (_tab === 'breaks') extra.min_diff = _brk.min;
    if (_tab === 'advance') Object.assign(extra, _advParams());
    if (_tab === 'missing') Object.assign(extra, _missParams());
    if (_tab === 'venues') Object.assign(extra, _venParams());
    if (_tab === 'postnotes') Object.assign(extra, _notesParams());
    if (_tab === 'items') Object.assign(extra, _itemParams());
    if (_tab === 'assets') Object.assign(extra, _assetParams());
    if (_tab === 'sound') Object.assign(extra, _soundParams());
    if (_tab === 'guest') Object.assign(extra, _guestParams());
    return extra;
  }
  // ── Weekly Summary tab (3.55.0) — textContent only; one 2 s poll while a
  // run is queued/running and the page is visible, sequence-guarded and
  // aborted when hidden or when the tab is left.
  const WS = {seq: 0, timer: null, ctl: null, run: null};
  function wsStop() { clearTimeout(WS.timer); WS.timer = null; if (WS.ctl) { try { WS.ctl.abort(); } catch (e) {} WS.ctl = null; } }
  function wsMsg(t, bad) { const m = document.getElementById('ws-msg'); if (!m) return; m.hidden = !t; m.textContent = t || ''; m.style.color = bad ? '#e5484d' : ''; }
  async function wsJson(url, opts) {
    WS.ctl = new AbortController();
    const r = await fetch(url, Object.assign({headers: {'X-Requested-With': 'XMLHttpRequest', 'Content-Type': 'application/json'}, signal: WS.ctl.signal}, opts || {}));
    const d = await r.json().catch(() => ({}));
    return {ok: r.ok, status: r.status, d};
  }
  const WS_STATUS = {queued: 'Queued', running: 'Working', done: 'Ready', error: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted'};
  function wsDrawRuns(runs) {
    const tb = document.querySelector('#ws-runs tbody');
    if (!tb) return;
    tb.replaceChildren();
    if (!runs.length) { const tr = document.createElement('tr'), td = document.createElement('td'); td.colSpan = 5; td.className = 'text-dim'; td.textContent = 'No summaries at this time.'; tr.appendChild(td); tb.appendChild(tr); return; }
    runs.forEach(r => {
      const tr = document.createElement('tr');
      const c = (t, cls) => { const td = document.createElement('td'); td.textContent = t; if (cls) td.className = cls; tr.appendChild(td); return td; };
      c(r.label + (r.with_labor ? ' · with labor $' : '') + (r.auto ? ' · weekly e-mail' : ''), 'wrap');
      c(String(r.shows), 'num');
      c((WS_STATUS[r.status] || r.status) + (r.partial ? ' (some parts without AI)' : '') + (r.message && r.status !== 'done' ? ' — ' + r.message : ''));
      c(r.created_at ? localIsoDate(parseServerTime(r.created_at)) : '—');
      const td = c('');
      if (r.status === 'done') {
        const a = document.createElement('a');
        a.href = (typeof r.pdf === 'string' && r.pdf.startsWith('/reports/weekly-summary/'))
          ? r.pdf : '/reports/weekly-summary/' + encodeURIComponent(r.id) + '.pdf';
        a.className = 'btn btn-xs btn-ghost no-prefetch'; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'Open PDF';
        td.appendChild(a);
      }
      tb.appendChild(tr);
    });
  }
  async function wsLoadRuns() {
    try { const {ok, d} = await wsJson('/api/reports/weekly-summary/runs'); if (ok) { wsDrawRuns(d.runs || []); return d; } } catch (e) {}
    return null;
  }
  function wsShow(st) {
    const box = document.getElementById('ws-progress');
    if (!box) return;
    const live = st && (st.status === 'queued' || st.status === 'running');
    box.hidden = !live;
    if (live) {
      document.getElementById('ws-stage').textContent = st.stage || (st.status === 'queued' ? 'Queued' : 'Working…');
      document.getElementById('ws-fill').style.width = (st.total ? Math.round(100 * st.done / st.total) : 3) + '%';
    }
  }
  async function wsPoll(seq) {
    if (seq !== WS.seq || _tab !== 'weekly' || !WS.run) return;
    if (document.hidden) { WS.timer = setTimeout(() => wsPoll(seq), 2000); return; }
    let st = null;
    try { const {ok, d} = await wsJson('/api/reports/weekly-summary/runs/' + encodeURIComponent(WS.run)); if (ok) st = d; } catch (e) {}
    if (seq !== WS.seq) return;
    if (st) {
      wsShow(st);
      if (st.status === 'queued' || st.status === 'running') { WS.timer = setTimeout(() => wsPoll(seq), 2000); return; }
      WS.run = null;
      wsMsg(st.status === 'done' ? 'The app completed the summary — open it below.' : (st.message || 'The app could not make the summary.'), st.status !== 'done');
      wsLoadRuns();
      return;
    }
    WS.timer = setTimeout(() => wsPoll(seq), 4000);
  }
  async function wsStart(force) {
    const end = document.getElementById('ws-end').value;
    wsStop(); const seq = ++WS.seq;
    wsMsg('');
    document.getElementById('ws-gen').disabled = document.getElementById('ws-regen').disabled = true;
    try {
      const {ok, d} = await wsJson('/api/reports/weekly-summary', {method: 'POST', body: JSON.stringify({end_date: end, force: !!force})});
      if (seq !== WS.seq) return;
      if (!ok) { wsMsg(d.error || 'Could not start the summary.', true); return; }
      if (d.reused) { wsMsg(d.derived ? 'This week has a summary from before — your copy is in the list below.' : 'Nothing changed after the last summary — it is in the list below.'); wsLoadRuns(); return; }
      WS.run = d.run_id; wsShow({status: 'queued', stage: 'Queued', done: 0, total: 0});
      wsLoadRuns(); wsPoll(seq);
    } catch (e) { if (e.name !== 'AbortError') wsMsg('Network error.', true); }
    finally { const g = document.getElementById('ws-gen'), r = document.getElementById('ws-regen'); if (g) g.disabled = false; if (r) r.disabled = false; }
  }
  window.rptWeeklyInit = async function() {
    wsStop(); const seq = ++WS.seq;
    const end = document.getElementById('ws-end');
    end.max = localTodayIso();
    const y = new Date(); y.setDate(y.getDate() - 1); end.value = localIsoDate(y);
    document.getElementById('ws-gen').addEventListener('click', () => wsStart(false));
    document.getElementById('ws-regen').addEventListener('click', () => wsStart(true));
    document.getElementById('ws-cancel').addEventListener('click', async () => {
      if (!WS.run) return;
      try { await fetch('/api/reports/weekly-summary/runs/' + encodeURIComponent(WS.run) + '/cancel', {method: 'POST', headers: {'X-Requested-With': 'XMLHttpRequest'}}); } catch (e) {}
    });
    const d = await wsLoadRuns();
    if (seq !== WS.seq || !d) return;
    const live = (d.runs || []).find(r => r.mine && (r.status === 'queued' || r.status === 'running'));
    if (live) { WS.run = live.id; wsShow(live); wsPoll(seq); }
  };
  document.addEventListener('visibilitychange', () => { if (document.hidden && WS.ctl) { try { WS.ctl.abort(); } catch (e) {} } });
  window.addEventListener('pagehide', wsStop);
  document.querySelectorAll('.rpt-tab').forEach(b => b.addEventListener('click', () => { if (b.dataset.tab !== 'weekly') { wsStop(); WS.seq++; } }));

  window.rptPdf = function() {
    if (_tab === 'weekly') { alert('Use “Open PDF” next to a summary below.'); return; }
    if (_tab === 'advance' && !_adv.field) { alert('First, select an Advance Sheet field.'); return; }
    if (_tab === 'items' && !_item.types.length) { alert('First, select an item.'); return; }
    openPdf(PDF_KEY[_tab], tabExtras());
  };
  // The date range as a NAMED preset (so a saved "This year" is still this
  // year next January) — cleared the moment a date is edited by hand.
  let _preset = null;
  // Has the range been chosen here (a preset button, a typed date, or a
  // saved report)? Until it has, the Guest Comments tab opens on its own
  // window — see guestRange().
  let _rangeChosen = false;
  // Rental Lines / Break Exceptions filters. Their controls live inside the
  // report body, which every load wipes BEFORE the loader runs — so the
  // loader must read these, never the controls (reading the controls there
  // always gave '' and the Rental Lines Apply button filtered nothing).
  const _rent = {cat: _q0.get('asset_category_id') || '', type: _q0.get('asset_type_id') || ''};
  const _brk = {min: '5'};
  window.rptRentApply = function() { _rent.cat = _val('rr-category'); _rent.type = _val('rr-type'); rptLoad(); };
  window.rptBrkMin = function(v) { _brk.min = v || '5'; rptLoad(); };
  ['rf-from', 'rf-to'].forEach(id => document.getElementById(id).addEventListener('input', () => { _preset = null; _rangeChosen = true; _preGuest = null; rptSavedDirty(); }));
  // The four main filters re-run the report as they change, like every
  // other filter on the page — so the screen (and what Save stores) always
  // matches the controls. A date runs once it is complete or cleared.
  ['rf-venue', 'rf-company'].forEach(id => document.getElementById(id).addEventListener('change', () => rptLoad()));
  let _dateTimer = null;
  ['rf-from', 'rf-to'].forEach(id => {
    const el = document.getElementById(id);
    el.addEventListener('change', () => {
      clearTimeout(_dateTimer);
      const v = el.value;
      if (v && !(/^\d{4}-\d{2}-\d{2}$/.test(v) && v >= '1900')) return;
      _dateTimer = setTimeout(() => rptLoad(), 300);
    });
  });
  function preset(kind) {
    _preset = kind;
    const now = new Date();
    let from = '', to = '';
    if (kind === 'month') { from = localIsoDate(new Date(now.getFullYear(), now.getMonth(), 1)); to = localIsoDate(new Date(now.getFullYear(), now.getMonth() + 1, 0)); }
    if (kind === 'year')  { from = `${now.getFullYear()}-01-01`; to = `${now.getFullYear()}-12-31`; }
    if (kind === '12m')   { const p = new Date(now); p.setFullYear(p.getFullYear() - 1); from = localIsoDate(p); to = localIsoDate(now); }
    if (kind === 'next12') { const p = new Date(now); p.setFullYear(p.getFullYear() + 1); from = localIsoDate(now); to = localIsoDate(p); }
    // Same rules as the server's _saved_report_preset_dates().
    const day = n => localIsoDate(new Date(now.getFullYear(), now.getMonth(), now.getDate() + n));
    if (kind === 'last7') { from = day(-7); to = day(-1); }
    if (/^next(7|30|60)$/.test(kind || '')) { from = day(0); to = day(Number(kind.slice(4)) - 1); }
    document.getElementById('rf-from').value = from;
    document.getElementById('rf-to').value = to;
  }
  // Guest Comments opens on the last nine days — one weekly survey pull —
  // instead of the page default. Deliberately NOT a named preset: the server
  // stores only the named ranges above, so a saved Guest report keeps
  // the dates it was saved with.
  const GUEST_RANGE_DAYS = 9;
  // What the shared range was before the guest tab borrowed it, so leaving
  // the tab puts it back. Writing the window into the shared controls and
  // walking away narrowed every other tab to nine days with nothing on
  // screen saying why.
  let _preGuest = null;
  function borrowRange() {
    if (_preGuest === null) _preGuest = {from: _val('rf-from'), to: _val('rf-to'), preset: _preset};
  }
  function guestRange() {
    const f = document.getElementById('rf-from'), t = document.getElementById('rf-to');
    borrowRange();
    const now = new Date(), from = new Date(now);
    from.setDate(from.getDate() - GUEST_RANGE_DAYS);
    _preset = null;
    f.value = localIsoDate(from);
    t.value = localIsoDate(now);
  }
  function guestRangeRestore() {
    if (_preGuest === null) return;
    document.getElementById('rf-from').value = _preGuest.from;
    document.getElementById('rf-to').value = _preGuest.to;
    _preset = _preGuest.preset;
    _preGuest = null;
  }
  document.querySelectorAll('[data-preset]').forEach(b => b.addEventListener('click', () => { _rangeChosen = true; _preGuest = null; preset(b.dataset.preset); rptLoad(); }));
  window.rptRun = () => rptLoad();

  // ── tabs ──
  function setTab(tab) {
    _tab = tab;
    // The guest survey is pulled once a week, so that tab lands on its own
    // nine-day window unless a range was already chosen here. Every other
    // tab keeps the page default.
    // By Venue lands on the next 60 days, like the dashboard widget.
    if (tab === 'guest' && !_rangeChosen) guestRange();
    else if (tab === 'venues' && !_rangeChosen) { borrowRange(); preset('next60'); }
    else if (!_rangeChosen) guestRangeRestore();
    document.querySelectorAll('.rpt-tab').forEach(b => {
      b.classList.toggle('active', b.dataset.tab === tab);
      if (b.dataset.tab === tab) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
    // A one-row strip that scrolls sideways (phones): bring the active tab
    // into view — horizontally only, the page itself never jumps.
    const strip = document.querySelector('.rpt-tabs'), a = document.querySelector('.rpt-tab.active');
    if (strip && a && strip.scrollWidth > strip.clientWidth + 1) {
      const left = a.offsetLeft - strip.offsetLeft - (strip.clientWidth - a.offsetWidth) / 2;
      try { strip.scrollTo({left: Math.max(0, left), behavior: 'smooth'}); } catch (e) { strip.scrollLeft = Math.max(0, left); }
    }
    try { const u = new URL(location.href); u.searchParams.set('tab', tab); history.replaceState(null, '', u); } catch (e) {}
    try { localStorage.setItem('reports.lastTab', tab); } catch (e) {}
    rptLoad();
  }
  document.querySelectorAll('.rpt-tab').forEach(b => b.addEventListener('click', () => setTab(b.dataset.tab)));

  async function get(url) {
    const r = await fetch(url, {headers: H});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }

  // ── table helper: sortable columns + CSV ──
  // col = {key, label, num?, fmt?(v,row) -> html, csv?(row) -> text, sub?(row) -> html}
  // Internal arts groups (3.99.0): a row with `internal` gets the mark in its
  // show column (else its arts-group column) on screen, and the CSV gets an
  // Internal column. One place, so no table can forget it.
  const INTERNAL_COLS = ['show', 'show_name', 'name', 'group', 'company', 'performance_company'];
  const INTERNAL_TAG = ' <span class="internal-tag" title="Internal performance company: the value of our gear is savings, not income">Internal</span>';
  const internalTag = on => on ? INTERNAL_TAG : '';
  function table(id, title, cols, rows, opts = {}) {
    cols = cols.filter(Boolean);
    const markKey = rows.some(r => 'internal' in r) ? (INTERNAL_COLS.find(k => cols.some(c => c.key === k)) || null) : null;
    _tables[id] = {cols, rows, markKey, sortKey: opts.sortKey || null, asc: false, onRow: opts.onRow || null,
                   rowClass: opts.rowClass || null, title, q: ''};
    // A "find in table" box on any table long enough to need one (3.47.0):
    // narrows the rows shown — and the CSV — to those containing the text.
    return `<div class="form-section rpt-section">
      <div class="form-section-header"><span class="section-icon">◈</span> ${esc(title)}
        <span class="text-dim" style="font-weight:400;font-size:11px" id="${id}-count">${rows.length} row${rows.length === 1 ? '' : 's'}</span>
        ${rows.length > 8 ? `<input type="search" class="field-input rpt-find" placeholder="Find in table…" aria-label="Find in ${esc(title)}" oninput="rptFind('${id}', this.value)">` : '<span style="margin-left:auto"></span>'}
        <button type="button" class="btn btn-xs btn-ghost" onclick="rptCsv('${id}')">CSV</button></div>
      <div class="form-section-body no-pad rpt-scroll"><table class="data-table rpt-table" id="${id}"></table></div>
      ${opts.note ? `<p class="rpt-note" style="padding:0 16px 12px">${opts.note}</p>` : ''}
    </div>`;
  }
  // Rows of a table that contain its "find" text (every column, as shown).
  function shownRows(t) {
    const q = (t.q || '').trim().toLowerCase();
    if (!q) return t.rows.slice();
    const words = q.split(/\s+/);
    return t.rows.filter(r => {
      const hay = t.cols.map(c => (c.csv ? c.csv(r) : r[c.key]) + ' ' + (c.sub ? String(c.sub(r)).replace(/<[^>]*>/g, '') : '')).join(' ').toLowerCase()
        + (t.markKey && r.internal ? ' internal' : '');
      return words.every(w => hay.includes(w));
    });
  }
  window.rptFind = function(id, v) {
    const t = _tables[id];
    if (!t) return;
    t.q = v;
    drawTable(id);
    const n = shownRows(t).length, c = document.getElementById(id + '-count');
    if (c) c.textContent = (t.q.trim() ? `${n} of ${t.rows.length}` : t.rows.length) + ` row${t.rows.length === 1 ? '' : 's'}`;
  };
  // Cells stay on one line (a date, time or barcode never breaks at its
  // hyphen); the long name columns wrap. `wrap: true/false` on a column
  // overrides the label rule.
  const WRAP_LABELS = new Set(['Show', 'Item', 'Performance Company', 'Answer', 'Exception', 'Piano', 'Vendor', 'Technician']);
  const _wraps = c => c.wrap != null ? !!c.wrap : WRAP_LABELS.has(c.label);
  function drawTable(id) {
    const t = _tables[id], el = document.getElementById(id);
    if (!t || !el) return;
    let rows = shownRows(t);
    if (t.sortKey) {
      const col = t.cols.find(c => c.key === t.sortKey);
      rows.sort((a, b) => {
        let x = a[t.sortKey], y = b[t.sortKey];
        if (col && col.num) { x = x == null ? -Infinity : Number(x); y = y == null ? -Infinity : Number(y); }
        else { x = String(x == null ? '' : x).toLowerCase(); y = String(y == null ? '' : y).toLowerCase(); }
        return (x < y ? -1 : x > y ? 1 : 0) * (t.asc ? 1 : -1);
      });
    }
    el.innerHTML = `<thead><tr>${t.cols.map(c => `<th data-k="${c.key}" class="${c.num ? 'num' : ''}${t.sortKey === c.key ? ' sorted' + (t.asc ? ' asc' : '') : ''}">${esc(c.label)}</th>`).join('')}</tr></thead>
      <tbody>${rows.length ? rows.map((r, i) => `<tr data-i="${t.rows.indexOf(r)}" class="${t.onRow ? 'clickable ' : ''}${t.rowClass ? t.rowClass(r) : ''}">${t.cols.map(c =>
        `<td class="${c.num ? 'num' : ''}${_wraps(c) ? ' wrap' : ''}">${c.fmt ? c.fmt(r[c.key], r) : esc(r[c.key] == null ? '—' : r[c.key])}${c.key === t.markKey ? internalTag(r.internal) : ''}${c.sub ? `<div class="sub">${c.sub(r)}</div>` : ''}</td>`).join('')}</tr>`).join('')
        : `<tr><td colspan="${t.cols.length}" class="text-dim">${t.q && t.q.trim() ? 'No row contains that text.' : 'Nothing for these filters.'}</td></tr>`}</tbody>`;
    el.querySelectorAll('th').forEach(th => th.addEventListener('click', () => {
      t.asc = t.sortKey === th.dataset.k ? !t.asc : false;
      t.sortKey = th.dataset.k;
      drawTable(id);
    }));
    if (t.onRow) el.querySelectorAll('tbody tr[data-i]').forEach(tr => tr.addEventListener('click', e => {
      if (e.target.closest('a')) return;
      t.onRow(t.rows[+tr.dataset.i]);
    }));
  }
  function drawAll() { Object.keys(_tables).forEach(drawTable); }
  window.rptCsv = function(id) {
    const t = _tables[id];
    if (!t) return;
    const strip = h => String(h == null ? '' : h).replace(/<[^>]*>/g, '').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'");
    const lines = [t.cols.map(c => c.label).concat(t.markKey ? ['Internal'] : [])].concat(shownRows(t).map(r => t.cols.map(c =>
      c.csv ? c.csv(r) : (c.num ? (r[c.key] == null ? '' : r[c.key]) : strip(r[c.key]))).concat(t.markKey ? [r.internal ? 'Yes' : 'No'] : [])));
    // Cells starting with = + - @ are prefixed so a spreadsheet never runs them as formulas.
    const cell = v => { let s = String(v == null ? '' : v); if (/^[=+\-@]/.test(s) && isNaN(Number(s))) s = "'" + s; return `"${s.replace(/"/g, '""')}"`; };
    const blob = new Blob([lines.map(r => r.map(cell).join(',')).join('\n')], {type: 'text/csv'});
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${t.title.toLowerCase().replace(/[^a-z0-9]+/g, '_')}_${localTodayIso()}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  const cards = items => `<div class="rpt-cards">${items.filter(Boolean).map(([v, l]) => `<div class="rpt-card"><div class="v">${v}</div><div class="l">${esc(l)}</div></div>`).join('')}</div>`;
  const showLink = (name, id) => id ? `<a href="/shows/${encodeURIComponent(id)}">${esc(name)}</a>` : esc(name);

  // ── loaders per tab ──
  // The filters the screen was last loaded with (Save re-runs first when
  // the controls hold something else).
  let _loadedKey = null;
  const _shownKey = () => _tab + '?' + params(tabExtras());
  window.rptLoad = async function() {
    clearTimeout(_dateTimer);
    rptSavedDirty();
    const seq = ++_seq;
    const body = document.getElementById('rpt-body');
    Object.keys(_tables).forEach(k => delete _tables[k]);
    body.innerHTML = '<div class="rpt-loading text-dim">Loading…</div>';
    try {
      const drawn = [];
      const [html, note] = await Promise.all([LOADERS[_tab](fn => drawn.push(fn)), rangeNote()]);
      if (seq !== _seq) return;
      body.innerHTML = note + html;
      drawn.forEach(fn => fn());
      if (_tab === 'rentals') rptRentalTypes(true);
      if (_tab === 'weekly') rptWeeklyInit();
      drawAll();
    } catch (e) {
      if (seq === _seq) body.innerHTML = `<div class="rpt-loading" style="color:#e53e3e">Could not load this report: ${esc(e.message)}</div>`;
    }
    if (seq === _seq) {
      _loadedKey = _shownKey();
      // After the tab's own controls are restored.
      setTimeout(rptSavedLoaded, 60);
    }
  };

  // Shows that also run outside From–To (3.90.0): a show is on a report
  // when any of its days is in the range, so a whole-show figure (gear,
  // external rentals, settled labor) can include days outside it. Not for
  // the tabs with their own date rule.
  const _MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function spanText(a, b) {
    const p = v => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v || ''); return m ? {y: +m[1], m: +m[2], d: +m[3]} : null; };
    let x = p(a), y = p(b);
    if (!x && !y) return 'no dates';
    x = x || y; y = y || x;
    const md = q => `${_MON[q.m - 1]} ${q.d}`;
    if (x.y === y.y && x.m === y.m && x.d === y.d) return `${md(x)}, ${x.y}`;
    return x.y === y.y ? `${md(x)} – ${md(y)}, ${y.y}` : `${md(x)}, ${x.y} – ${md(y)}, ${y.y}`;
  }
  async function rangeNote() {
    if (_tab === 'guest' || _tab === 'weekly' || (!_val('rf-from') && !_val('rf-to'))) return '';
    let d;
    try { d = await get('/api/reports/range-note?' + params()); } catch (e) { return ''; }
    const list = (d && d.shows) || [];
    if (!list.length) return '';
    const item = x => `<li>${showLink(x.name, x.id)}${internalTag(x.internal)} <span class="text-dim">${esc(spanText(x.start, x.end))}</span></li>`;
    const n = list.length;
    return `<div class="rpt-range-note" role="note"><strong>${n} show${n === 1 ? '' : 's'} also ha${n === 1 ? 's' : 've'} days that are not in these dates.</strong>
      Figures for a full show (gear, external rentals, settled labor) include those days.
      ${n <= 6 ? `<ul>${list.map(item).join('')}</ul>`
        : `<details><summary>Show the ${n} shows</summary><ul>${list.map(item).join('')}</ul></details>`}</div>`;
  }

  // The Savings column of a money table: only when the filters hold an
  // internal show, so other reports stay as they were.
  const savingsCol = (d, label) => d.has_internal ? [{key: 'savings', label: label || 'Savings', num: true, fmt: money}] : [];

  // onDrawn(fn) = run fn when this load's HTML is on the page (3.105.0). Never
  // setTimeout: the page is drawn only after the range note arrives too, so a
  // timer could run first and leave the tab's controls dead.
  const LOADERS = {
    // Income & Savings (3.99.0): gear value as income or savings, beside the
    // external rental cost. Three figures that are never added together.
    async income() {
      const d = await get('/api/reports/income-savings?' + params());
      const t = d.totals, inr = d.in_differs;
      const na = v => v == null ? '<span class="sub">—</span>' : money(v);
      const mcols = [
        {key: 'income', label: 'Asset income', num: true, fmt: na},
        {key: 'savings', label: 'Asset savings', num: true, fmt: na},
        {key: 'external', label: 'External cost', num: true, fmt: na},
        ...(inr ? [
          {key: 'income_in', label: 'Income in dates', num: true, fmt: na},
          {key: 'savings_in', label: 'Savings in dates', num: true, fmt: na},
          {key: 'external_in', label: 'External in dates', num: true, fmt: na}] : []),
      ];
      return `<div class="rpt-range-note" role="note"><strong>Income and savings are two different figures. The app does not add them.</strong>
          <ul><li><b>Asset income</b> = the value of our gear on shows that are not internal.</li>
          <li><b>Asset savings</b> = the value of our gear on shows of an internal performance company. No gear rental was necessary for those shows.</li>
          <li><b>External cost</b> = external rentals on all shows. It does not include piano tunings and fire watches.</li></ul></div>`
        + cards([
          [money(t.income), inr ? 'Asset income (full shows)' : 'Asset income'],
          [money(t.savings), inr ? 'Asset savings (full shows)' : 'Asset savings'],
          [money(t.external), inr ? 'External cost (full shows)' : 'External cost'],
          inr ? [money(t.income_in), 'Income in these dates'] : null,
          inr ? [money(t.savings_in), 'Savings in these dates'] : null,
          inr ? [money(t.external_in), 'External in these dates'] : null,
          [`${num(t.internal_shows)} / ${num(t.shows)}`, 'Internal shows'],
        ]) + table('t-inc-shows', 'By show', [
          {key: 'name', label: 'Show', fmt: (v, r) => showLink(v, r.id)}, {key: 'date', label: 'Date'},
          {key: 'venue', label: 'Venue'}, {key: 'company', label: 'Performance Company'}, ...mcols,
        ], d.shows, {sortKey: 'date',
          note: 'Only shows with gear or external rentals. A performance company is internal when a person marks it in Settings → Performance Companies.'
            + (d.ranged ? ' “In dates” = gear for each rental day from From to To, and external rentals if the first day of the show is in those dates.' + (inr ? '' : ' For these filters, the figures in the dates are the same as the full figures.') : '')})
        + table('t-inc-months', 'By month', [{key: 'month', label: 'Month'}, {key: 'shows', label: 'Shows', num: true}, ...mcols], d.months,
          {note: 'The month of the show date.'})
        + table('t-inc-groups', 'By Performance Company', [{key: 'name', label: 'Performance Company'}, {key: 'shows', label: 'Shows', num: true}, ...mcols], d.groups)
        + table('t-inc-venues', 'By venue', [{key: 'venue', label: 'Venue'}, {key: 'shows', label: 'Shows', num: true},
          {key: 'internal_shows', label: 'Internal shows', num: true}, ...mcols], d.venues);
    },
    async overview() {
      const d = await get('/api/reports/overview?' + params());
      const t = d.totals, s = d.show;
      // Savings are never in this total: nobody pays them.
      const money_total = (t.assets || 0) + (t.external || 0) + (t.labor || 0) + (t.piano || 0) + (t.fire || 0);
      const vcols = [{key: 'venue', label: 'Venue'}, {key: 'shows', label: 'Shows', num: true}];
      if (s.assets) vcols.push({key: 'assets', label: 'Asset income', num: true, fmt: money}, ...savingsCol(d, 'Asset savings'), {key: 'external', label: 'External', num: true, fmt: money});
      if (s.labor) vcols.push({key: 'labor', label: 'Labor (settled)', num: true, fmt: money});
      if (s.piano) vcols.push({key: 'piano', label: 'Piano', num: true, fmt: money});
      if (s.fire) vcols.push({key: 'fire', label: 'Fire watch', num: true, fmt: money});
      return cards([
        [num(t.shows), 'Shows'],
        s.labor ? [`${num(t.settled)} / ${num(t.shows)}`, 'Labor settled'] : null,
        s.assets ? [money(t.assets), 'Asset income'] : null,
        s.assets && d.has_internal ? [money(t.savings), 'Asset savings (internal shows)'] : null,
        s.assets ? [money(t.external), 'External costs'] : null,
        s.labor ? [money(t.labor), 'Labor billed (settled shows)'] : null,
        s.piano ? [money(t.piano), 'Piano tunings'] : null,
        s.fire ? [money(t.fire), 'Fire watch'] : null,
        (s.assets && s.labor) ? [money(money_total), d.has_internal ? 'Total billed (savings not included)' : 'Total billed'] : null,
      ]) + table('t-venues', 'By venue', vcols, d.by_venue, {sortKey: 'shows'})
        + table('t-months', 'Shows by month', [{key: 'month', label: 'Month'}, {key: 'shows', label: 'Shows', num: true}], d.by_month)
        + table('t-status', 'Shows by status', [{key: 'status', label: 'Status'}, {key: 'shows', label: 'Shows', num: true}],
                Object.entries(d.by_status).map(([k, v]) => ({status: k, shows: v})), {sortKey: 'shows'})
        + table('t-showlist', 'Matching shows', [
          {key: 'name', label: 'Show', fmt: (v, r) => showLink(v, r.id)}, {key: 'date', label: 'Date'},
          {key: 'venue', label: 'Venue'}, {key: 'company', label: 'Performance Company'},
          {key: 'status', label: 'Status'},
          {key: 'settled', label: 'Labor settled', fmt: v => v ? 'Yes' : '—', csv: r => r.settled ? 'Yes' : 'No'},
        ], d.shows, {sortKey: 'date'});
    },
    async groups() {
      const d = await get('/api/reports/arts-groups?' + params());
      const g = d.groups;
      const cols = [
        {key: 'name', label: 'Performance Company', fmt: (v, r) => esc(v) + (r.key && !r.is_arts_group ? ' <span class="sub" title="Typed on a show but not in Settings → Performance Companies">(not in list)</span>' : '')},
        {key: 'shows', label: 'Shows', num: true},
        {key: 'rental_shows', label: 'Shows w/ rentals', num: true},
        {key: 'lines', label: 'Rental lines', num: true},
        {key: 'units', label: 'Units', num: true},
        {key: 'unit_days', label: 'Unit-days', num: true},
        {key: 'top', label: 'Rents most', fmt: (v, r) => r.top_types.map(x => `${esc(x.name)} <span class="sub">×${x.lines}</span>`).join('<br>') || '—',
         csv: r => r.top_types.map(x => `${x.name} x${x.lines}`).join('; ')},
        {key: 'assets', label: 'Asset income', num: true, fmt: money},
        ...savingsCol(d, 'Asset savings'),
        {key: 'external', label: 'External', num: true, fmt: money},
        {key: 'piano', label: 'Piano', num: true, fmt: money},
        ...(d.has_fire ? [{key: 'fire', label: 'Fire watch', num: true, fmt: money}] : []),
      ];
      if (d.labor_included) cols.push({key: 'labor', label: 'Labor (settled)', num: true, fmt: money});
      cols.push({key: 'total', label: 'Total', num: true, fmt: money}, {key: 'last_date', label: 'Last show'});
      return cards([
        [num(g.filter(x => x.key).length), 'Companies with shows'],
        [num(g.reduce((a, x) => a + x.lines, 0)), 'Rental lines'],
        [money(g.reduce((a, x) => a + x.assets, 0)), 'Asset income'],
        d.has_internal ? [money(g.reduce((a, x) => a + x.savings, 0)), 'Asset savings (internal companies)'] : null,
      ]) + table('t-groups', 'Performance Companies', cols, g, {sortKey: 'total', onRow: groupDetail,
        note: 'Click a row to see the rentals of that group and the shows. "Unit-days" = units × rental days. Labor counts only settled shows (Final Invoice figure).' + (d.has_internal ? ' Total does not include asset savings.' : '')});
    },
    async assets(onDrawn) {
      const head = document.getElementById('rpt-assets-filters').innerHTML;
      _assetUrl();
      const d = await get('/api/reports/asset-types?' + params(_assetParams()));
      onDrawn(() => {
        const m = document.getElementById('ras-mode'); if (m) m.value = _assetSel.mode;
        rptMulti('ras-types', {groups: ITEM_GROUPS, selected: _assetSel.ids, empty: 'All items',
          onApply: ids => { _assetSel.ids = ids; rptLoad(); }});
      });
      const cols = [
        {key: 'type', label: 'Item', sub: r => esc(r.category) + (r.is_system ? ' · system/package' : '')},
        {key: 'lines', label: 'Times rented', num: true},
        {key: 'shows', label: 'Shows', num: true},
        {key: 'companies', label: 'Performance Companies', num: true},
        {key: 'units', label: 'Units out', num: true},
        {key: 'unit_days', label: 'Unit-days', num: true},
        {key: 'units_owned', label: 'Units owned', num: true},
        {key: 'utilization', label: 'Utilization', num: true, fmt: v => v == null ? '—' : `${v}%`},
        {key: 'revenue', label: 'Income', num: true, fmt: money},
        ...savingsCol(d),
        {key: 'last_used', label: 'Last used'},
      ];
      const used = d.types.filter(t => t.lines);
      return head + cards([
        [num(used.length), 'Item types rented'],
        [num(d.types.length - used.length), 'Never rented in range'],
        [num(used.reduce((a, t) => a + t.lines, 0)), 'Rental lines'],
        [num(used.reduce((a, t) => a + t.unit_days, 0)), 'Days rented (unit-days)'],
        [money(used.reduce((a, t) => a + t.revenue, 0)), 'Income'],
        d.has_internal ? [money(used.reduce((a, t) => a + t.savings, 0)), 'Savings (internal shows)'] : null,
      ]) + table('t-types', 'Asset usage by item', cols, d.types, {sortKey: 'lines', onRow: assetUnits,
        rowClass: r => r.lines ? '' : 'rpt-idle',
        note: (_assetSel.ids.length ? (_assetSel.mode === 'exclude' ? 'Not including the items selected above. ' : 'Only the items selected above. ') : '') + 'Click an item to see its units. ' + (d.range_days ? `Utilization = unit-days in the range ÷ (units owned × ${d.range_days} days in range).` : 'Select a From and To date to see utilization.') + ' Dimmed rows had no rentals in the range.'});
    },
    async missing(onDrawn) {
      const head = document.getElementById('rpt-missing-filters').innerHTML;
      _missUrl();
      const d = await get('/api/reports/missing-info?' + params(_missParams()));
      // Wire the controls once this loader's HTML is in #rpt-body.
      onDrawn(() => {
        const m = document.getElementById('rm-missing'); if (!m) return;
        m.value = _miss.missing; m.onchange = () => rptMissApply();
        const w = document.getElementById('rm-when'); w.value = _miss.when; w.onchange = () => rptMissApply();
        const u = document.getElementById('rm-undated'); u.checked = _miss.undated; u.onchange = () => rptMissApply();
      });
      const t = d.totals;
      const LIST = {any: 'Shows that do not have one or more items', none: 'Complete shows', all: 'Every show',
                    date: 'Shows with no show date', time: 'Shows with no show time',
                    length: 'Shows with no show length', schedule: 'Shows with no production schedule',
                    pm: 'Shows with no PM'};
      const no = v => v ? '<span style="color:#e5484d;font-weight:600">✗</span>' : '<span class="sub">✓</span>';
      const pct = t.shows ? Math.round(100 * t.complete / t.shows) : 0;
      return head + cards([
        [num(t.shows), 'Shows in filter'], [num(t.complete) + ` <span style="font-size:.6em;opacity:.7">(${pct}%)</span>`, 'Complete'],
        [num(t.no_date), 'No show date'], [num(t.no_time), 'No show time'],
        [num(t.no_length), 'No show length'], [num(t.no_schedule), 'No schedule'], [num(t.no_pm), 'No PM'],
      ]) + table('t-miss-check', 'What is missing', [
        {key: 'label', label: 'Missing'}, {key: 'shows', label: 'Shows', num: true},
        {key: 'pct', label: 'Of shows', num: true, fmt: v => `${v}%`},
      ], d.by_check, {sortKey: 'shows',
        onRow: r => { _miss.missing = r.key; rptLoad(); },
        note: 'Click a row to list only those shows.'})
      + table('t-miss', LIST[_miss.missing] || 'Shows', [
        {key: 'date', label: 'Date', fmt: v => v ? esc(v) : '<span style="color:#e5484d">none</span>'},
        {key: 'name', label: 'Show', fmt: (v, r) => showLink(v, r.id)},
        {key: 'kind', label: 'Kind'},
        {key: 'venue', label: 'Venue'},
        {key: 'times', label: 'Show time(s)', fmt: v => v ? esc(v) : '—'},
        {key: 'pm', label: 'PM', fmt: v => v ? esc(v) : '—'},
        {key: 'no_date', label: 'Date', fmt: no, csv: r => r.no_date ? 'missing' : 'ok'},
        {key: 'no_time', label: 'Time', fmt: no, csv: r => r.no_time ? 'missing' : 'ok'},
        {key: 'no_length', label: 'Length', fmt: no, csv: r => r.no_length ? 'missing' : 'ok'},
        {key: 'no_schedule', label: 'Schedule', fmt: no, csv: r => r.no_schedule ? 'missing' : 'ok'},
        {key: 'no_pm', label: 'PM ', fmt: no, csv: r => r.no_pm ? 'missing' : 'ok'},
        {key: 'missing_count', label: 'Gaps', num: true},
      ], d.rows, {sortKey: 'missing_count',
        note: 'All filters above apply (the report does not count test, canceled and tentative shows). ' +
              '<b>Show date</b> = a show date or a dated performance (a load-in only does not count). ' +
              '<b>Show time</b> = a performance with an HH:MM start. ' +
              '<b>Show length</b> = for each performance with a time, a production-schedule row on that day that starts at the show time and has an end time. ' +
              '<b>Schedule</b> = a production-schedule row (piano tunings do not count). ' +
              '<b>PM</b> = a Production Manager on the advance, or a Day PM.'});
    },
    async advance(onDrawn) {
      const head = document.getElementById('rpt-advance-filters').innerHTML;
      _advUrl();
      const restore = (opts) => onDrawn(() => {
        const f = document.getElementById('ra-field'); if (!f) return;
        f.value = _adv.field;
        f.onchange = () => rptAdvApply();
        const a = document.getElementById('ra-answer');
        a.innerHTML = '<option value="">Any answer</option>' + (opts || []).map(o =>
          `<option value="${esc(o.value)}">${esc(o.value)}${o.shows != null ? ` (${o.shows})` : ''}</option>`).join('');
        a.value = _adv.answer;
        a.onchange = () => rptAdvApply();
        document.getElementById('ra-include').value = _adv.include;
        document.getElementById('ra-include').onchange = () => rptAdvApply();
        const q = document.getElementById('ra-q');
        q.value = _adv.q;
        q.onkeydown = e => { if (e.key === 'Enter') rptAdvApply(); };
      });
      if (!_adv.field) {
        restore([]);
        return head + '<div class="rpt-loading text-dim">Select an Advance Sheet field to see the answer of each show. For example, <em>Runner</em> with <em>Answer</em> = Yes lists each show that asked for a runner.</div>';
      }
      const d = await get('/api/reports/advance-field?' + params(_advParams()));
      // Answer list = the field's own options, then anything else shows typed.
      const seen = {};
      d.values.forEach(v => { seen[v.value.toLowerCase()] = v; });
      const opts = d.field.options.map(o => ({value: o, shows: (seen[o.toLowerCase()] || {}).shows || 0}));
      const have = new Set(d.field.options.map(o => o.toLowerCase()));
      d.values.filter(v => !have.has(v.value.toLowerCase())).slice(0, 200).forEach(v => opts.push(v));
      if (_adv.answer && !opts.some(o => o.value.toLowerCase() === _adv.answer.toLowerCase())) opts.push({value: _adv.answer, shows: 0});
      restore(opts);
      const t = d.totals;
      const what = _adv.include === 'blank' ? 'with no answer' : _adv.include === 'all' ? '' : 'with an answer';
      return head + cards([
        [num(t.shows), 'Shows in filter'], [num(t.answered), 'Answered'],
        [num(t.blank), 'Not answered'], [num(t.matching), 'Listed below'],
      ]) + table('t-adv', `${d.field.label} — ${d.field.section}`, [
        {key: 'date', label: 'Date'},
        {key: 'name', label: 'Show', fmt: (v, r) => showLink(v, r.id)},
        {key: 'venue', label: 'Venue'},
        {key: 'company', label: 'Performance Company'},
        {key: 'value', label: 'Answer', fmt: v => v ? esc(v).replace(/\n/g, '<br>') : '<span class="sub">—</span>'},
        {key: 'updated', label: 'Last edited', fmt: v => v ? esc(localIsoDate(parseServerTime(v))) : '—',
         csv: r => r.updated ? localIsoDate(parseServerTime(r.updated)) : ''},
      ], d.rows, {sortKey: 'date',
        note: `Shows ${_adv.answer ? `with the answer “${esc(_adv.answer)}”` : what}${_adv.q ? ` that contain “${esc(_adv.q)}”` : ''}. All filters above apply. A multi-select agrees if the answer is one of its selections. A yes/no set to “—” counts as not answered.`})
        + (d.values.length ? table('t-adv-values', 'Answers', [
          {key: 'value', label: 'Answer'}, {key: 'shows', label: 'Shows', num: true},
        ], d.values, {sortKey: 'shows', note: 'All answers in the filtered shows (the list ignores Answer and Answer contains).'}) : '');
    },
    async venues(onDrawn) {
      const head = document.getElementById('rpt-venues-filters').innerHTML;
      const d = await get('/api/reports/by-venue?' + params(_venParams()));
      onDrawn(() => { const s = document.getElementById('rv-detail'); if (s) s.value = _ven.detail; });
      const t = d.totals, today = localTodayIso(), venues = [];
      d.rows.forEach(r => {                      // sorted by venue, then first day
        const v = venues[venues.length - 1];
        if (!v || v.name !== r.venue) venues.push({name: r.venue, shows: [r]}); else v.shows.push(r);
      });
      const cnt = (n, w) => `${num(n)} ${w}${n === 1 ? '' : 's'}`;
      // Never drawn as a table: it gives the CSV button its rows and columns.
      const raw = k => r => r[k] == null ? '' : r[k];
      table('t-ven', 'Shows by venue', [
        ...[['venue', 'Venue'], ['name', 'Show'], ['company', 'Performance Company'], ['load_in', 'Load-in'], ['first_perf', 'First show date'],
            ['last_perf', 'Last show date'], ['performances', 'Performances'], ['load_out', 'Load-out'], ['pm_name', 'PM']]
          .map(([key, label]) => ({key, label, csv: raw(key)})),
        {key: 'cover_pms', label: 'Covering PMs', csv: r => r.cover_pms.join(', ')},
        {key: 'crew', label: 'Crew requested', csv: r => r.crew.requested}, {key: 'crew', label: 'Crew scheduled', csv: r => r.crew.scheduled},
        {key: 'gear_lines', label: 'Gear lines', csv: raw('gear_lines')}, {key: 'schedule_text', label: 'Schedule issued', csv: raw('schedule_text')},
        ...(d.brief ? [] : [{key: 'details', label: 'Notes and comments', csv: raw('details')}]),
      ], d.rows);
      const fact = (k, v, cls) => v ? `<span><span class="k">${k}</span> <b${cls ? ` class="${cls}"` : ''}>${esc(v)}</b></span>` : '';
      const at = c => { const x = parseServerTime(c.at); return x && !isNaN(x) ? ', ' + x.toLocaleDateString(undefined, {month: 'short', day: 'numeric'}) : ''; };
      const showHtml = r => {
        const url = `/shows/${encodeURIComponent(r.id)}`, more = r.comment_count - r.comments.length;
        return `<div class="psn-show"><div class="psn-head"><a href="${url}?tab=advance">${esc(r.name)}</a>${internalTag(r.internal)}
            ${r.start && r.start <= today && r.end >= today ? '<span class="rpt-pill rpt-pill-ok">In house now</span>' : ''}
            ${r.status === 'archived' ? '<span class="rpt-pill rpt-pill-dim">Archived</span>' : ''}
            ${r.company ? `<span class="sub">${esc(r.company)}</span>` : ''}</div>
          <div class="psn-facts">${fact('Load-in', r.load_in_text)}${fact(r.performances > 1 ? 'Shows' : 'Show', r.when || 'No date', r.when ? '' : 'none')}${fact('Load-out', r.load_out_text)}</div>
          <div class="psn-facts">${fact('PM', r.pm_text, r.pm ? '' : 'none')}${r.pm && (r.pm.phone || r.pm.email) ? `<span class="k">${esc([r.pm.phone, r.pm.email].filter(Boolean).join(' · '))}</span>` : ''}
            ${fact('Crew scheduled', r.crew_text)}${fact('Gear', r.gear_lines ? cnt(r.gear_lines, 'line') : '')}${fact('Schedule issued', r.schedule_text)}</div>
          ${r.notes.map(n => `<div class="psn-note"><div class="field-label">${esc(n.label || 'Notes')}</div><div class="t">${esc(n.text)}</div></div>`).join('')}
          ${r.comments.length ? `<div class="psn-note"><div class="field-label">Latest comments</div>${r.comments.map(c =>
            `<div class="t"><span class="k text-dim">${esc(c.author + at(c))}:</span> ${esc(c.text)}</div>`).join('')}
            ${more > 0 ? `<a class="sub" href="${url}?tab=comments">All ${r.comment_count} comments →</a>` : ''}</div>` : ''}</div>`;
      };
      return head + cards([
        [num(t.shows), 'Shows'], [num(t.venues), 'Venues'], [num(t.performances), 'Performances in these dates'],
        t.no_pm == null ? null : [num(t.no_pm), 'Shows with no PM'],
      ]) + (d.not_listed ? `<div class="rpt-range-note" role="note">The list does not show the ${cnt(d.not_listed, 'oldest show')}. To see them, make the date range shorter.</div>` : '')
        + (d.by_venue.length > 1 ? table('t-ven-sum', 'Venues', [
          {key: 'venue', label: 'Venue'}, {key: 'shows', label: 'Shows', num: true},
          {key: 'performances', label: 'Performances', num: true}, {key: 'days', label: 'Days booked', num: true},
          ...(d.by_venue[0].days_pct == null ? [] : [{key: 'days_pct', label: '% of days', num: true, fmt: v => num(v, 1) + '%'}]),
          {key: 'no_pm', label: 'No PM', num: true},
        ], d.by_venue, {note: 'Days booked = days in these dates from the first day to the last day of each show. Two shows on one day are one day.'}) : '')
        + (d.rows.length ? `<div class="psn-head" style="margin-bottom:8px"><span class="sub">By venue, earliest show first. Click a venue to close or open it.</span>
          <button type="button" class="btn btn-xs btn-ghost" style="margin-left:auto" onclick="rptCsv('t-ven')">CSV</button></div>`
          + venues.map(v => `<details class="form-section rpt-section psn-venue" open>
              <summary class="form-section-header"><span class="section-icon">◈</span> ${esc(v.name)} <span class="n">${cnt(v.shows.length, 'show')}</span></summary>
              <div class="form-section-body no-pad">${v.shows.map(showHtml).join('')}</div></details>`).join('')
        : '<div class="rpt-loading text-dim">No shows for these filters.</div>');
    },
    async postnotes(onDrawn) {
      const head = document.getElementById('rpt-postnotes-filters').innerHTML;
      _notesUrl();
      const d = await get('/api/reports/post-show-notes?' + params(_notesParams()));
      onDrawn(() => {
        const n = document.getElementById('rn-note'); if (!n) return;
        n.value = _notes.note; n.onchange = () => rptNotesApply();
        const s = document.getElementById('rn-shows'); s.value = _notes.shows; s.onchange = () => rptNotesApply();
        const q = document.getElementById('rn-q'); q.value = _notes.q;
        q.onkeydown = e => { if (e.key === 'Enter') rptNotesApply(); };
      });
      const t = d.totals, venues = [];
      // The rows come sorted by venue, then newest show, then note type.
      d.rows.forEach(r => {
        let v = venues[venues.length - 1];
        if (!v || v.name !== r.venue) venues.push(v = {name: r.venue, shows: []});
        let s = v.shows[v.shows.length - 1];
        if (!s || s.id !== r.id) v.shows.push(s = {id: r.id, r, notes: []});
        if (r.key) s.notes.push(r);
      });
      // Never drawn as a table: it gives the CSV button its rows and columns.
      const raw = k => r => r[k] || '';
      table('t-psn', 'Post-show notes', [
        {key: 'venue', label: 'Venue', csv: raw('venue')}, {key: 'date', label: 'Date'},
        {key: 'name', label: 'Show', csv: raw('name')}, {key: 'company', label: 'Performance Company', csv: raw('company')},
        {key: 'note', label: 'Note type', csv: raw('note')}, {key: 'text', label: 'Note', csv: raw('text')},
      ], d.rows);
      const showHtml = s => `<div class="psn-show"><div class="psn-head">
          <a href="/shows/${encodeURIComponent(s.id)}?tab=postnotes">${esc(s.r.name)}</a>${internalTag(s.r.internal)}
          <span class="sub">${esc(spanText(s.r.start, s.r.end))}${s.r.company ? ' · ' + esc(s.r.company) : ''}</span></div>
          ${s.notes.map(n => `<div class="psn-note"><div class="field-label">${esc(n.note)}</div><div class="t">${esc(n.text)}</div></div>`).join('')
            || `<div class="psn-none">${_notes.note ? 'No notes of this type.' : 'No notes.'}</div>`}</div>`;
      const cnt = (n, w) => `${num(n)} ${w}${n === 1 ? '' : 's'}`;
      return head + cards([
        [num(t.shows), 'Shows in filter'], [num(t.noted), 'With notes'],
        [num(t.blank), _notes.note ? 'Past shows without this note' : 'Past shows with no notes'], [num(t.listed), 'Shows listed below'],
      ]) + (d.rows.length ? `<div class="psn-head" style="margin-bottom:8px"><span class="sub">${cnt(t.notes, 'note')} on ${cnt(t.listed, 'show')}, by venue, most recent show first. Click a venue to close or open it.</span>
          <button type="button" class="btn btn-xs btn-ghost" style="margin-left:auto" onclick="rptCsv('t-psn')">CSV</button></div>`
          + venues.map(v => `<details class="form-section rpt-section psn-venue" open>
              <summary class="form-section-header"><span class="section-icon">◈</span> ${esc(v.name)} <span class="n">${cnt(v.shows.length, 'show')}</span></summary>
              <div class="form-section-body no-pad">${v.shows.map(showHtml).join('')}</div></details>`).join('')
        : '<div class="rpt-loading text-dim">No post-show notes for these filters.</div>')
        + (d.by_venue.length > 1 ? table('t-psn-venues', 'By venue', [
          {key: 'venue', label: 'Venue'}, {key: 'shows', label: 'Shows', num: true},
          {key: 'noted', label: 'With notes', num: true}, {key: 'blank', label: 'Past, no notes', num: true},
          ...NOTE_TYPES.filter(x => !_notes.note || x[0] === _notes.note).map(([k, label]) => ({key: k, label, num: true})),
        ], d.by_venue, {sortKey: 'noted', note: 'All shows in the filter. These numbers ignore Note contains and Shows.'}) : '');
    },
    async items(onDrawn) {
      const head = document.getElementById('rpt-items-filters').innerHTML;
      _itemUrl();
      const mount = (d) => onDrawn(() => {
        rptMulti('ri-types', {groups: ITEM_GROUPS, selected: _item.types, empty: '— Pick items —',
          onApply: ids => { _item.types = ids; _item.units = []; rptLoad(); }});
        const byItem = {};
        ((d && d.unit_choices) || []).forEach(u => (byItem[u.item] = byItem[u.item] || []).push(
          {id: String(u.id), label: u.label, sub: u.status && u.status !== 'available' ? u.status : ''}));
        rptMulti('ri-units', {groups: Object.keys(byItem).map(k => ({label: k, options: byItem[k]})),
          selected: _item.units, empty: 'All units', disabled: !_item.types.length,
          none: 'These items have no individual units.',
          onApply: ids => { _item.units = ids; rptLoad(); }});
      });
      if (!_item.types.length) {
        mount(null);
        return head + '<div class="rpt-loading text-dim">Select one or more items (or a full group) to see use, income, days rented and each show that rented them. To compare specified barcodes, select units.</div>';
      }
      const d = await get('/api/reports/item-shows?' + params(_itemParams()));
      // The server drops ids it doesn't know — keep the URL in step.
      _item.types = (d.type_ids || []).map(String); _item.units = (d.unit_ids || []).map(String);
      (d.unit_choices || []).forEach(u => { _unitNames[String(u.id)] = `${u.item} · ${u.label}`; });
      _itemUrl();
      mount(d);
      const t = d.totals;
      const usage = [
        {key: 'lines', label: 'Times rented', num: true}, {key: 'shows', label: 'Shows', num: true},
      ];
      const tail = [
        {key: 'utilization', label: 'Utilization', num: true, fmt: v => v == null ? '—' : `${v}%`},
        {key: 'revenue', label: 'Income', num: true, fmt: money},
        ...savingsCol(d),
        {key: 'last_date', label: 'Last out', sub: r => esc(r.last_show || '') + internalTag(r.last_internal)},
      ];
      const multi = d.by_item.length > 1;
      const what = `${itemsTitle(_item.types, d.item)}${d.unit ? ' · ' + (_item.units.length === 1 ? 'unit ' : '') + d.unit : ''}`;
      return head + cards([
        [num(t.shows), 'Shows'], [num(t.lines), 'Rental lines'], [num(t.units), 'Units out'],
        [num(t.unit_days), 'Days rented (unit-days)'], [money(t.revenue), 'Income'], d.has_internal ? [money(t.savings), 'Savings (internal shows)'] : null, [esc(t.last || '—'), 'Last show'],
      ]) + (d.by_unit.length ? table('t-items-unit', 'Usage by unit', [
        {key: 'item', label: 'Item'},
        {key: 'unit', label: 'Unit', sub: r => r.status && r.status !== 'available' ? esc(r.status) : ''},
        ...usage, {key: 'unit_days', label: 'Days rented', num: true}, ...tail,
      ], d.by_unit, {sortKey: 'unit_days', rowClass: r => r.lines ? '' : 'rpt-idle',
        onRow: r => { if (r.unit_id) { _item.units = [String(r.unit_id)]; rptLoad(); } },
        note: 'One row per unit' + (_item.units.length ? ' you selected' : ' of these items') + '. A booking counts for a unit only when the show has that unit selected' + (_item.units.length ? '.' : '. Bookings from the general pool are on the “(no unit picked)” row.') + ' Days rented = rental days of each booking. ' + (d.range_days ? `Utilization = days rented in the range ÷ ${d.range_days} days in range.` : 'Select a From and To date to see utilization.') + ' Dimmed units had no rentals in the range. Click a unit to see only that unit.'}) : '')
        + (multi ? table('t-items-item', 'Usage by item', [
          {key: 'item', label: 'Item'}, {key: 'units_owned', label: 'Units owned', num: true},
          ...usage, {key: 'units', label: 'Units out', num: true},
          {key: 'unit_days', label: 'Unit-days', num: true}, ...tail,
        ].map(c => c.key === 'units_owned' && _item.units.length ? {...c, label: 'Units picked'} : c), d.by_item, {sortKey: 'unit_days', rowClass: r => r.lines ? '' : 'rpt-idle',
          note: d.range_days ? `Utilization = unit-days in the range ÷ (units owned × ${d.range_days} days in range).` : ''}) : '')
        + table('t-items', `All shows that rented ${what}`, [
        {key: 'date', label: 'Show date'},
        {key: 'show', label: 'Show', fmt: (v, r) => showLink(v, r.show_id), sub: r => esc(r.venue || '')},
        {key: 'company', label: 'Performance Company'},
        {key: 'item', label: 'Item', sub: r => r.via ? 'in ' + esc(r.via) : ''},
        {key: 'unit', label: 'Unit'},
        {key: 'rental_start', label: 'From'}, {key: 'rental_end', label: 'To'},
        {key: 'days', label: 'Days', num: true},
        {key: 'quantity', label: 'Qty', num: true},
        {key: 'total', label: 'Line total', num: true, fmt: v => v == null ? '<span class="sub">in system</span>' : money(v), csv: r => r.total == null ? '' : r.total},
      ], d.lines, {sortKey: 'date',
        note: 'Direct rental lines' + (d.unit ? ' with ' + (_item.units.length === 1 ? 'this unit' : 'one of these units') + ' selected' : ', plus lines that booked a system/package that contains an item (priced on the system line)') + '. All filters above apply.'})
        + table('t-items-co', 'By Performance Company', [
          {key: 'company', label: 'Performance Company'}, {key: 'shows', label: 'Shows', num: true},
          {key: 'lines', label: 'Lines', num: true}, {key: 'units', label: 'Units', num: true},
          {key: 'revenue', label: 'Income', num: true, fmt: money}, ...savingsCol(d),
        ], d.by_company, {sortKey: 'shows'});
    },
    async sound(onDrawn) {
      const head = document.getElementById('rpt-sound-filters').innerHTML;
      _soundUrl();
      const d = await get('/api/reports/sound?' + params(_soundParams()));
      _sound.group = d.group;
      // The server drops a picked sensor with no readings in this show set.
      _sound.monitors = (d.monitors || []).map(String);
      (d.sensors || []).forEach(m => { _sensorNames[String(m.id)] = m.name; });
      _soundUrl();
      onDrawn(() => {
        const g = document.getElementById('rs-group'); if (g) g.value = _sound.group;
        const l = document.getElementById('rs-limit'); if (l) l.value = _sound.limit;
        const pl = document.getElementById('rs-peak-limit'); if (pl) pl.value = _sound.peak;
        rptMulti('rs-sensors', {groups: [{label: 'Sensors', options: (d.sensors || []).map(m => (
          {id: String(m.id), label: m.name, sub: [m.location, m.unit].filter(Boolean).join(' · ')}))}],
          selected: _sound.monitors, empty: 'All sensors', none: 'No sensor has readings for these filters.',
          onApply: ids => { _sound.monitors = ids; rptLoad(); }});
      });
      const t = d.totals, db = v => v == null ? '—' : Number(v).toFixed(1);
      const lim = d.limit != null, plim = d.peak_limit != null;
      const u = t.unit ? ' ' + esc(t.unit) : '';
      if (!d.rows.length) {
        return head + '<div class="rpt-loading text-dim">No captured sound levels for these filters. Levels are pulled from Spot after each performance at a venue with linked sensors (Settings → Modules → Spot Sound Levels).</div>';
      }
      const overCell = (v, r, flag, on) => db(v) + (on && r[flag] ? ' <span class="rpt-pill rpt-pill-bad">over</span>' : '');
      return head + cards([
        [num(t.performances), 'Performances measured'], [num(t.shows), 'Shows'],
        t.avg_leq != null ? [db(t.avg_leq) + u, 'Average level (Leq)'] : null,
        t.high_leq != null ? [db(t.high_leq) + u, 'Loudest performance (Leq)'] : null,
        t.high_peak != null ? [db(t.high_peak) + u, 'Highest peak' + (t.high_peak_show ? ' — ' + t.high_peak_show + (t.high_peak_internal ? ' [Internal]' : '') : '')] : null,
        lim ? [num(t.over), `Readings with Leq ≥ ${d.limit}`] : null,
        plim ? [num(t.peak_over), `Readings with a peak ≥ ${d.peak_limit}`] : null,
      ]) + table('t-sound-group', `Compared by ${d.group_label}`, [
        {key: 'group', label: d.group_label, wrap: true}, {key: 'unit', label: 'Unit'},
        {key: 'performances', label: 'Performances', num: true}, {key: 'shows', label: 'Shows', num: true},
        {key: 'avg_leq', label: 'Avg Leq', num: true, fmt: db},
        {key: 'low_leq', label: 'Quietest Leq', num: true, fmt: db},
        {key: 'high_leq', label: 'Loudest Leq', num: true, fmt: db},
        {key: 'avg_peak', label: 'Avg peak', num: true, fmt: db},
        {key: 'high_peak', label: 'Highest peak', num: true, fmt: db},
        ...(lim ? [{key: 'over', label: `Leq ≥ ${d.limit}`, num: true}] : []),
        ...(plim ? [{key: 'peak_over', label: `Peak ≥ ${d.peak_limit}`, num: true}] : []),
      ], d.by_group, {
        note: 'Leq = the equivalent continuous level for the performance — the correct “how loud was it” figure. Leq averages use the energy scale (decibels are logarithmic). The report does not mix dBA and dBC. To find the items that louder shows have, change Compare by (all Advance Sheet answers work) or use More filters. For example, use Had item booked (the subs), Job position or Technician (the person who mixed).'})
        + table('t-sound', 'Every performance', [
          {key: 'date', label: 'Date', sub: r => esc(r.time || '')},
          {key: 'show', label: 'Show', fmt: (v, r) => showLink(v, r.show_id), sub: r => esc(r.venue || '')},
          {key: 'company', label: 'Performance Company'},
          {key: 'sensor', label: 'Sensor', sub: r => esc([r.location, r.unit].filter(Boolean).join(' · '))},
          {key: 'minutes', label: 'Minutes', num: true},
          {key: 'leq', label: 'Leq', num: true, fmt: (v, r) => overCell(v, r, 'over', lim)},
          {key: 'max', label: 'Peak', num: true, fmt: (v, r) => overCell(v, r, 'peak_over', plim), sub: r => r.max_at ? 'at ' + esc(r.max_at) : ''},
          {key: 'l10', label: 'L10', num: true, fmt: db},
          {key: 'l50', label: 'L50', num: true, fmt: db},
          {key: 'l90', label: 'L90', num: true, fmt: db},
        ], d.rows, {sortKey: 'date', rowClass: r => r.over ? 'rpt-over' : '',
          note: 'One row per performance and sensor. Minutes = the window Spot measured' + (d.rows.some(r => r.detected) ? ' (curtain times detected where possible)' : '') + '. L10 / L50 / L90 = the level that the sound is more than for 10 / 50 / 90 % of the time (L10 ≈ the loud passages, L90 ≈ the background).' + (lim ? ` Red rows had a Leq at or more than ${d.limit}.` : ' To mark performances at or more than a level, enter the level in Flag Leq at.')
          + (plim ? ` The report marks peaks at or more than ${d.peak_limit} as “over”.` : ' Flag peak at marks peaks as a different item (peaks are much more than Leq).')});
    },
    // Guest Comments (3.62.0): the comments the weekly guest-survey export
    // left behind, read back as the technical report that used to be typed
    // by hand. The date / venue filters are the COMMENT's own, not the show
    // set's — a comment the import could not match to a show still has to be
    // read, which is the whole point of the weekly pull. The e-mail block is
    // guest_survey.report_text exactly as the server built it: copied here,
    // never rebuilt.
    async guest(onDrawn) {
      const head = document.getElementById('rpt-guest-filters').innerHTML;
      _guestUrl();
      const d = await get('/api/reports/guest-comments?' + params(_guestParams()));
      onDrawn(() => {
        guestFill('rg-area', GUEST_AREAS, _guest.area);
        guestFill('rg-sentiment', GUEST_SENTIMENTS, _guest.sentiment);
      });
      const t = d.totals || {}, rows = d.rows || [];
      const pill = v => `<span class="rpt-pill rpt-pill-${GUEST_PILL[v] || 'dim'}">${esc(v || '—')}</span>`;
      if (!rows.length) {
        return head + '<div class="rpt-loading text-dim">No guest comments for these filters. Comments come with the weekly survey export (Settings → Guest Comments). The dates above are the show date of the comment.</div>';
      }
      // report_text() already opens with its own "Subject: …" line and a
      // blank line — prepending d.subject too put the subject in twice.
      const mail = d.email_text || '';
      return head + cards([
        [num(t.comments), 'Technical comments'],
        [num(t.positive), 'Positive'], [num(t.negative), 'Negative'], [num(t.other), 'Mixed / neutral'],
        [num(t.shows), 'Shows'], [num(t.venues), 'Venues'],
        [num(t.unmatched), 'Not matched to a show'],
      ]) + table('t-guest-area', 'By technical area', [
        {key: 'area', label: 'Area', wrap: true},
        {key: 'positive', label: 'Positive', num: true},
        {key: 'negative', label: 'Negative', num: true},
        {key: 'other', label: 'Mixed / neutral', num: true},
        {key: 'total', label: 'Total', num: true},
      ], d.by_area || [], {sortKey: 'total',
        note: 'One comment can be in more than one area. Thus, the sum of the areas is more than the total above.'})
        + table('t-guest-venue', 'By venue', [
          {key: 'venue', label: 'Venue', wrap: true},
          {key: 'total', label: 'Comments', num: true},
          {key: 'positive', label: 'Positive', num: true},
          {key: 'negative', label: 'Negative', num: true},
          {key: 'issues', label: 'Recurring issues', wrap: true},
        ], d.by_venue || [], {sortKey: 'total',
          note: 'The venue as the survey recorded it (mapped to this app’s venues in Settings → Guest Comments).'})
        + table('t-guest-show', 'By show', [
          {key: 'show', label: 'Show', fmt: (v, r) => showLink(v, r.show_id)},
          {key: 'date', label: 'Date'},
          {key: 'venue', label: 'Venue'},
          {key: 'total', label: 'Comments', num: true},
          {key: 'positive', label: 'Positive', num: true},
          {key: 'negative', label: 'Negative', num: true},
        ], d.by_show || [], {sortKey: 'total',
          note: 'Only comments that the import matched to a show. The other comments are in “Not matched to a show”.'})
        + table('t-guest', 'Every comment', [
          {key: 'date', label: 'Date'},
          {key: 'venue', label: 'Venue'},
          {key: 'show', label: 'Show', wrap: true,
           fmt: (v, r) => r.show_id ? showLink(v, r.show_id)
             : `<span class="text-dim">${esc(v || 'Not matched')}</span>`},
          {key: 'question', label: 'Question'},
          {key: 'sentiment', label: 'Sentiment', fmt: pill, csv: r => r.sentiment || ''},
          {key: 'areas', label: 'Area', wrap: true},
          {key: 'keywords', label: 'Keywords', wrap: true},
          {key: 'text', label: 'Comment', wrap: true},
        ], rows, {sortKey: 'date',
          note: 'The words of the guest as the survey recorded them, with contact details masked. The app could not match a comment with no show link to a show (Settings → Guest Comments can assign it manually).'})
        + `<div class="form-section rpt-section">
      <div class="form-section-header"><span class="section-icon">◈</span> Weekly e-mail
        <span style="margin-left:auto"></span>
        <button type="button" class="btn btn-xs btn-ghost" onclick="rptGuestCopy()">Copy for e-mail</button></div>
      <div class="form-section-body">
        <p class="rpt-note" style="margin:0 0 8px" id="rg-copied">The button copies this text: the subject line, a blank line, then the report. The app makes it from the comments above.</p>
        <pre class="rpt-email" id="rg-email">${esc(mail)}</pre>
      </div>
    </div>`;
    },
    async rentals(onDrawn) {
      const extra = {asset_category_id: _rent.cat, asset_type_id: _rent.type};
      const keep = {cat: extra.asset_category_id, type: extra.asset_type_id};
      const d = await get('/api/reports/assets?' + params(extra));
      const rows = d.rows || [];
      rows.forEach(r => { r.show_runs = spanText(r.show_start, r.show_end); });
      const cols = [
        {key: 'show_name', label: 'Show', fmt: (v, r) => showLink(v, r.show_id),
         sub: r => r.extends ? `<span class="rpt-ext">Has days after these dates</span>` : ''},
        {key: 'show_date', label: 'Date'},
        {key: 'show_runs', label: 'Show runs', wrap: false,
         csv: r => r.show_runs + (r.extends ? ' (outside range)' : '')},
        {key: 'venue', label: 'Venue'},
        {key: 'performance_company', label: 'Performance Company'},
        {key: 'category_name', label: 'Category'},
        {key: 'type_name', label: 'Item', sub: r => esc(r.manufacturer || '')},
        {key: 'unit', label: 'Unit'},
        {key: 'quantity', label: 'Qty', num: true},
        {key: 'locked_price', label: 'Unit price', num: true, fmt: money},
        {key: 'line_total', label: 'Line total', num: true, fmt: money},
      ];
      const html = document.getElementById('rpt-rentals-filters').innerHTML + cards([
        [money(d.total_revenue || 0), 'Income'], d.has_internal ? [money(d.total_savings || 0), 'Savings (internal shows)'] : null, [num(rows.length), 'Line items'],
        [num(new Set(rows.map(r => r.show_id)).size), 'Shows'],
        [num(new Set(rows.map(r => r.category_name)).size), 'Categories'],
      ]) + table('t-rentals', 'Rental lines', cols, rows,
        d.has_internal ? {note: 'The line total of a show with the Internal mark is savings. All other line totals are income.'} : {});
      onDrawn(() => {
        const c = document.getElementById('rr-category'), t = document.getElementById('rr-type');
        if (c) c.value = keep.cat; rptRentalTypes(true); if (t) t.value = keep.type;
      });
      return html;
    },
    async labor() {
      const d = await get('/api/reports/labor?' + params());
      const tcols = [
        {key: 'name', label: 'Technician', sub: r => esc(r.level)},
        {key: 'shows', label: 'Shows', num: true},
        {key: 'sched_shifts', label: 'Scheduled shifts', num: true},
        {key: 'sched_hours', label: 'Scheduled hrs', num: true, fmt: v => num(v, 2)},
        {key: 'actual_shifts', label: 'Settled shifts', num: true},
        {key: 'actual_hours', label: 'Worked hrs (settled)', num: true, fmt: v => num(v, 2)},
        {key: 'training_shifts', label: 'Training', num: true},
        {key: 'overhead_shifts', label: 'Overhead shifts', num: true},
        {key: 'overhead_hours', label: 'Overhead hrs', num: true, fmt: v => num(v, 2)},
        {key: 'last_date', label: 'Last booked'},
      ];
      const pcols = [
        {key: 'position', label: 'Position'},
        {key: 'requested', label: 'Shifts requested', num: true},
        {key: 'filled', label: 'Filled', num: true},
        {key: 'fill_rate', label: 'Fill rate', num: true, fmt: v => v == null ? '—' : `${v}%`},
        {key: 'hours', label: 'Requested hrs', num: true, fmt: v => num(v, 2)},
      ];
      const tt = d.totals;
      return cards([
        [num(d.techs.length), 'Techs booked'],
        [num(tt.shifts), 'Shifts requested'],
        [tt.shifts ? `${Math.round(100 * tt.filled / tt.shifts)}%` : '—', 'Filled'],
        [num(d.unfilled_upcoming), 'Unfilled upcoming'],
        [num(tt.hours, 1), 'Requested hours'],
      ]) + table('t-techs', 'Technicians', tcols, d.techs, {sortKey: 'sched_hours',
        note: 'Scheduled = labor requests with this technician scheduled. Settled = post-show lines where "Worked by" is this technician. Overhead / project shifts follow only the date range.'})
        + table('t-positions', 'Positions', pcols, d.positions, {sortKey: 'requested'});
    },
    async lines() {
      const d = await get('/api/reports/labor-lines?' + params());
      const t = d.totals;
      const st = {settled: 'ok', scheduled: 'dim', unfilled: 'bad', training: 'dim', 'added hours': 'warn', 'added at settlement': 'warn'};
      const cols = [
        {key: 'date', label: 'Date'},
        {key: 'show', label: 'Show', fmt: (v, r) => showLink(v, r.show_id), sub: r => esc(r.company || '')},
        {key: 'position', label: 'Position'},
        {key: 'tech', label: 'Scheduled tech', fmt: (v, r) => v ? esc(v) : (r.requested_name ? `<span class="sub">requested: ${esc(r.requested_name)}</span>` : '—'),
         csv: r => r.tech || ''},
        {key: 'sched', label: 'Scheduled'},
        {key: 'sched_hours', label: 'Sched. hrs', num: true, fmt: v => num(v, 2)},
        {key: 'worked_by', label: 'Worked by', fmt: (v, r) => v ? (r.tech && v !== r.tech ? `<strong>${esc(v)}</strong>` : esc(v)) : '—', csv: r => r.worked_by || ''},
        {key: 'actual', label: 'Actual'},
        {key: 'actual_hours', label: 'Worked hrs', num: true, fmt: v => num(v, 2)},
        {key: 'state', label: 'Status', fmt: v => `<span class="rpt-pill rpt-pill-${st[v] || 'dim'}">${esc(v)}</span>`, csv: r => r.state},
      ];
      return cards([
        [num(t.lines), 'Lines'], [num(t.shows), 'Shows'], [num(t.techs), 'Techs'],
        [num(t.sched_hours, 1), 'Scheduled hours'], [num(t.actual_hours, 1), 'Worked hours (settled)'],
        [num(t.unfilled), 'Unfilled'],
      ]) + table('t-lines', 'Labor lines', cols, d.lines, {sortKey: 'date',
        note: (d.truncated ? '<strong>The table shows only the first 5,000 lines — make the filters narrower.</strong> ' : '')
          + 'One row for each labor request. Settled shows add the times that the technicians worked and <em>Worked by</em> (bold when it is different from the scheduled technician). They also add the lines from the settlement, such as added hours. Training shifts are not on the invoice.'});
    },
    async breaks() {
      const min = _brk.min || '5';
      const d = await get('/api/reports/breaks?' + params({min_diff: min}));
      const kc = {'Not taken': 'bad', Shorter: 'warn', Longer: 'warn', Added: 'dim', Moved: 'dim'};
      const k = d.kinds || {};
      // Every break change is an exception: a shorter / skipped lunch reads
      // red, a longer one amber (never green — that means "good" elsewhere).
      const diff = v => v == null ? '—' : v === 0 ? '0' : `<span class="${v < 0 ? 'rpt-up' : 'rpt-warn-text'}">${v > 0 ? '+' : ''}${v}</span>`;
      const gcols = key => [
        {key, label: key === 'tech' ? 'Technician' : key === 'position' ? 'Position' : 'Show'},
        {key: 'exceptions', label: 'Exceptions', num: true}, {key: 'not_taken', label: 'Not taken', num: true},
        {key: 'shorter', label: 'Shorter', num: true}, {key: 'longer', label: 'Longer', num: true},
        {key: 'net_min', label: 'Net minutes', num: true, fmt: diff},
      ];
      return `<div class="rpt-subfilters"><div class="field-group"><label class="field-label">COUNT A CHANGE OF AT LEAST</label>
          <select id="rb-min" class="field-input" onchange="rptBrkMin(this.value)">${[1, 5, 10, 15, 30].map(m => `<option value="${m}" ${String(m) === min ? 'selected' : ''}>${m} min</option>`).join('')}</select></div></div>`
        + cards([
          [num(d.lines_checked), 'Settled shifts checked'], [num(d.exceptions.length), 'Exceptions'],
          [num(k['Not taken'] || 0), 'Lunch not taken'], [num(k.Shorter || 0), 'Shorter'],
          [num(k.Longer || 0), 'Longer'], [num((k.Added || 0) + (k.Moved || 0)), 'Added / moved'],
        ]) + table('t-breaks', 'Break exceptions', [
          {key: 'date', label: 'Date'},
          {key: 'show', label: 'Show', fmt: (v, r) => showLink(v, r.show_id)},
          {key: 'position', label: 'Position'}, {key: 'tech', label: 'Tech'},
          {key: 'lunch', label: 'Lunch', num: true},
          {key: 'kind', label: 'Exception', fmt: v => `<span class="rpt-pill rpt-pill-${kc[v] || 'dim'}">${esc(v)}</span>`, csv: r => r.kind},
          {key: 'scheduled', label: 'Scheduled', sub: r => r.sched_min ? `${r.sched_min} min` : ''},
          {key: 'actual', label: 'On settlement', sub: r => r.actual_min ? `${r.actual_min} min` : ''},
          {key: 'diff_min', label: 'Diff (min)', num: true, fmt: diff},
        ], d.exceptions, {sortKey: 'date',
          note: 'Compares the lunches of each settled shift with the lunches that were scheduled at settlement. <em>Not taken</em> = scheduled but blank on the settlement. <em>Shorter/Longer</em> = the length changed by the quantity above. <em>Added</em> = a lunch with no lunch scheduled. <em>Moved</em> = same length, but the start changed by 30+ min. The report does not include shifts with no worked times (no-shows) and added-hours lines.'})
        + table('t-brtech', 'By technician', gcols('tech'), d.by_tech, {sortKey: 'exceptions'})
        + table('t-brpos', 'By position', gcols('position'), d.by_position, {sortKey: 'exceptions'})
        + table('t-brshow', 'By show', gcols('show'), d.by_show, {sortKey: 'exceptions'});
    },
    async variance() {
      const d = await get('/api/reports/variance?' + params());
      const t = d.totals;
      const sd = v => v == null ? '—' : `<span class="${v > 0.005 ? 'rpt-up' : v < -0.005 ? 'rpt-down' : ''}">${v > 0 ? '+' : ''}${money(v)}</span>`;
      const sp = v => v == null ? '—' : `<span class="${v > 0 ? 'rpt-up' : v < 0 ? 'rpt-down' : ''}">${v > 0 ? '+' : ''}${v}%</span>`;
      return cards([
        [num(t.shows), 'Settled shows'], [num(t.over), 'Settled more than estimate'], [num(t.under), 'Less than estimate'],
        [money(t.estimate), 'Estimated labor'], [money(t.settled), 'Settled labor'], [sd(t.diff), 'Difference'],
      ]) + table('t-variance', 'Estimate vs settlement', [
        {key: 'show', label: 'Show', fmt: (v, r) => showLink(v, r.show_id), sub: r => esc(r.company || '')},
        {key: 'date', label: 'Date'},
        {key: 'estimate', label: 'Estimate', num: true, fmt: money},
        {key: 'settled', label: 'Settled', num: true, fmt: money},
        {key: 'diff', label: 'Difference', num: true, fmt: sd},
        {key: 'diff_pct', label: 'Diff %', num: true, fmt: sp},
        {key: 'est_hours', label: 'Est. hrs', num: true, fmt: v => num(v, 2)},
        {key: 'act_hours', label: 'Worked hrs', num: true, fmt: v => num(v, 2)},
        {key: 'hours_diff', label: 'Hrs diff', num: true, fmt: v => v > 0 ? `<span class="rpt-up">+${num(v, 2)}</span>` : v < 0 ? `<span class="rpt-down">${num(v, 2)}</span>` : '0'},
        {key: 'added_lines', label: 'Added lines', num: true},
      ], d.shows, {sortKey: 'diff',
        note: 'Only settled shows. Estimate = the Labor Estimate for the labor requests of the show at this time. Settled = the Final Invoice labor. A large difference usually comes from longer shifts, added hours, overtime or a technician with a higher rate. The Post-Show tab of the show shows the lines.'});
    },
    async piano() {
      const d = await get('/api/reports/piano?' + params());
      const t = d.totals;
      return cards([
        [num(t.tunings), 'Tunings'], [num(t.open), 'Open'], [num(t.completed), 'Completed'],
        [num(t.cancelled), 'Cancelled'], [money(t.cost), 'Cost (not cancelled)'],
      ]) + table('t-vendors', 'By vendor', [
        {key: 'vendor', label: 'Vendor'}, {key: 'tunings', label: 'Tunings', num: true},
        {key: 'completed', label: 'Completed', num: true}, {key: 'cancelled', label: 'Cancelled', num: true},
        {key: 'cost', label: 'Cost', num: true, fmt: money}, {key: 'avg_cost', label: 'Avg cost', num: true, fmt: money},
      ], d.vendors, {sortKey: 'tunings'}) + table('t-pmonths', 'Trend by month', [
        {key: 'month', label: 'Month'}, {key: 'tunings', label: 'Tunings', num: true},
        {key: 'cancelled', label: 'Cancelled', num: true},
        {key: 'cost', label: 'Cost', num: true, fmt: money}, {key: 'avg_cost', label: 'Avg cost', num: true, fmt: money},
      ], d.months, {note: 'Months follow the date of each tuning (or the date when it was necessary). Avg cost includes only tunings with a cost.'})
        + table('t-pgroups', 'By Performance Company', [
        {key: 'group', label: 'Performance Company'}, {key: 'tunings', label: 'Tunings', num: true},
        {key: 'completed', label: 'Completed', num: true}, {key: 'cancelled', label: 'Cancelled', num: true},
        {key: 'cost', label: 'Cost', num: true, fmt: money}, {key: 'avg_cost', label: 'Avg cost', num: true, fmt: money},
      ], d.groups, {sortKey: 'tunings'}) + table('t-preq', 'By who requested', [
        {key: 'requester', label: 'Requested by'}, {key: 'tunings', label: 'Tunings', num: true},
        {key: 'cancelled', label: 'Cancelled', num: true}, {key: 'cost', label: 'Cost', num: true, fmt: money},
      ], d.requesters, {sortKey: 'tunings'}) + table('t-pianos', 'By piano', [
        {key: 'piano', label: 'Piano'}, {key: 'tunings', label: 'Tunings', num: true},
        {key: 'cost', label: 'Cost', num: true, fmt: money}, {key: 'last_date', label: 'Last tuning'},
      ], d.pianos, {sortKey: 'tunings'});
    },
    // Weekly post-show summary (3.55.0): AI-written 1-sheet, generated as a
    // queued job and kept, so a re-download never re-runs the model. NOT a
    // saved-report tab and not in PDF_KEY — saved reports never store
    // results. The filters above don't apply. rptWeeklyInit() fills it.
    async weekly() {
      return `<div class="form-section rpt-section" id="ws-box">
        <div class="form-section-header"><span class="section-icon">◈</span> Weekly post-show summary</div>
        <div class="form-section-body">
          <p class="rpt-note" style="margin-top:0">A one-page summary of the post-show notes and comments for each show in the 7 days that end on the selected date (not including test and canceled shows). The AI writes this draft. Compare all important items with the Post-Show tab of the show. The filters above do not apply.</p>
          <div class="rpt-filter-row" style="align-items:flex-end">
            <div class="field-group"><label class="field-label" for="ws-end">WEEK ENDING</label><input type="date" id="ws-end" class="field-input"></div>
            <div class="rpt-filter-actions">
              <button type="button" class="btn btn-primary btn-sm" id="ws-gen">Generate</button>
              <button type="button" class="btn btn-ghost btn-sm" id="ws-regen" title="Write it again, also if nothing changed">Regenerate</button>
            </div>
          </div>
          <div id="ws-progress" class="ws-progress" hidden>
            <div class="ws-bar"><div class="ws-fill" id="ws-fill"></div></div>
            <div class="ws-stage"><span id="ws-stage"></span> <button type="button" class="btn btn-xs btn-ghost" id="ws-cancel">Cancel</button></div>
          </div>
          <div id="ws-msg" class="rpt-note" hidden></div>
        </div>
      </div>
      <div class="form-section rpt-section">
        <div class="form-section-header"><span class="section-icon">◈</span> Recent summaries</div>
        <div class="form-section-body no-pad rpt-scroll"><table class="data-table rpt-table" id="ws-runs"><thead><tr><th>Week</th><th class="num">Shows</th><th>Status</th><th>Created</th><th></th></tr></thead><tbody></tbody></table></div>
      </div>`;
    },
  };

  window.rptRentalTypes = function(keep) {
    const c = document.getElementById('rr-category'), t = document.getElementById('rr-type');
    if (!c || !t) return;
    t.querySelectorAll('option').forEach(o => { if (o.value) o.hidden = !!c.value && o.dataset.cat !== c.value; });
    if (!keep && t.selectedOptions[0] && t.selectedOptions[0].hidden) t.value = '';
  };

  // ── drill-downs ──
  function modal(title, html, pdf) {
    const pb = document.getElementById('rpt-modal-pdf');
    pb.hidden = !pdf;
    pb.onclick = pdf ? () => openPdf(pdf[0], pdf[1]) : null;
    document.getElementById('rpt-modal-title').textContent = title;
    document.getElementById('rpt-modal-body').innerHTML = html;
    document.getElementById('rpt-modal').style.display = 'flex';
    drawAll();
  }
  window.rptCloseModal = function() {
    document.getElementById('rpt-modal').style.display = 'none';
    ['m-gtypes', 'm-gshows', 'm-units'].forEach(k => delete _tables[k]);
  };
  async function groupDetail(g) {
    modal(g.name, '<div class="rpt-loading text-dim">Loading…</div>');
    try {
      const d = await get('/api/reports/arts-groups/detail?' + params({group: g.key || ''}));
      modal(g.name, table('m-gtypes', `${g.name} — items rented`, [
        {key: 'type', label: 'Item', sub: r => esc(r.category)},
        {key: 'lines', label: 'Times rented', num: true}, {key: 'shows', label: 'Shows', num: true},
        {key: 'units', label: 'Units', num: true}, {key: 'unit_days', label: 'Unit-days', num: true},
        {key: 'company_rate_lines', label: 'At company rate', num: true},
        d.internal ? {key: 'savings', label: 'Savings', num: true, fmt: money} : {key: 'revenue', label: 'Income', num: true, fmt: money},
      ], d.types, {sortKey: 'lines'}) + table('m-gshows', `${g.name} — shows`, [
        {key: 'name', label: 'Show', fmt: (v, r) => showLink(v, r.id)}, {key: 'date', label: 'Date'},
        {key: 'venue', label: 'Venue'}, {key: 'status', label: 'Status'},
        {key: 'lines', label: 'Rental lines', num: true}, d.internal ? {key: 'savings', label: 'Asset savings', num: true, fmt: money} : {key: 'assets', label: 'Asset income', num: true, fmt: money},
      ], d.shows, {sortKey: 'date'}), ['group_detail', {group: g.key || '', group_name: g.name}]);
    } catch (e) { modal(g.name, `<p style="color:#e53e3e">${esc(e.message)}</p>`); }
  }
  async function assetUnits(t) {
    modal(t.type, '<div class="rpt-loading text-dim">Loading…</div>');
    try {
      const d = await get('/api/reports/asset-units?' + params({type_id: t.type_id}));
      const p = d.pooled;
      modal(t.type, cards([
        [num(d.units.length), 'Units'], [num(p.lines), 'Pool bookings (no unit picked)'], [num(p.unit_days), 'Pool unit-days'],
      ]) + table('m-units', `${t.type} — individual units`, [
        {key: 'barcode', label: 'Unit / barcode', fmt: (v, r) => esc(v || ('#' + r.id))},
        {key: 'status', label: 'Status'}, {key: 'condition', label: 'Condition'},
        {key: 'year_purchased', label: 'Year', num: true, fmt: v => v || '—'},
        {key: 'bookings', label: 'Pinned bookings', num: true}, {key: 'unit_days', label: 'Pinned days', num: true},
        {key: 'last_show', label: 'Last show', fmt: (v, r) => esc(v || '—') + internalTag(r.last_internal), sub: r => esc(r.last_date || '')},
        {key: 'maintenance', label: 'Maintenance', num: true}, {key: 'logs', label: 'Log entries', num: true},
        ...(d.units.some(u => u.tunings) ? [{key: 'tunings', label: 'Piano tunings', num: true}, {key: 'last_tuned', label: 'Last tuned'}] : []),
      ], d.units, {sortKey: 'bookings', onRow: x => rptOpenItem(t.type_id, x.id),
        note: 'Click a unit to see all shows that used it. Only bookings with that unit selected count for the unit. The table above counts general-pool bookings.'})
        + `<p style="margin:10px 0 0"><button type="button" class="btn btn-sm btn-primary" onclick="rptOpenItem(${Number(t.type_id)}, '')">All shows that rented ${esc(t.type)} →</button></p>`,
        ['asset_units', {type_id: t.type_id, type_name: t.type}]);
    } catch (e) { modal(t.type, `<p style="color:#e53e3e">${esc(e.message)}</p>`); }
  }

  // Default range: this calendar year (past and upcoming shows); a
  // technician's work-history link (?tech=) opens on all time.
  preset(_q0.get('tech') ? 'all' : 'year');

  // ══ Saved reports (3.48.0) ════════════════════════════════════════════════
  // A saved report = this page's tab + filters under a name (server:
  // saved_reports). Opening one only sets the filters and runs the tab's
  // normal endpoints, so what shows is what the person looking may see.
  const RS = {list: [], dashboards: [], people: {}, active: null, loaded: false};
  const TAB_LABEL = {};
  document.querySelectorAll('.rpt-tab').forEach(b => { TAB_LABEL[b.dataset.tab] = b.textContent.trim(); });
  const ALL_TAB_LABEL = {overview: 'Overview', venues: 'By Venue', income: 'Income & Savings', advance: 'Advance Fields', postnotes: 'Post-Show Notes', missing: 'Missing Info', groups: 'Performance Companies', assets: 'Assets',
    items: 'Item History', rentals: 'Rental Lines', labor: 'Labor & Techs', lines: 'Labor Lines',
    breaks: 'Break Exceptions', variance: 'Estimate vs Settlement', piano: 'Piano Tuning', sound: 'Sound Levels',
    guest: 'Guest Comments'};
  const PRESET_LABEL = {last7: 'Last 7 days', next7: 'Next 7 days', next30: 'Next 30 days', next60: 'Next 60 days', month: 'This month', year: 'This year', '12m': 'Last 12 months', next12: 'Next 12 months', all: 'All time'};
  const J = {'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'};
  async function send(url, method, body) {
    const r = await fetch(url, {method, headers: J, body: body === undefined ? undefined : JSON.stringify(body)});
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
    return d;
  }
  function mk(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  // What is on screen, as the shape the server stores.
  function currentView() {
    const p = {};
    new URLSearchParams(params(tabExtras())).forEach((v, k) => { p[k] = v; });
    if (_preset) { delete p.from; delete p.to; }
    return {tab: _tab, preset: _preset, params: p, show_text: p.show ? _val('rf-show') : '', labels: viewLabels(p)};
  }
  // Display names of the id filters, stored with the view so that a filter
  // that later disappears can be NAMED ("Had item booked “Hazer MDG” is
  // retired or deleted") instead of shown as a bare id.
  function viewLabels(p) {
    const L = {};
    const put = (k, t) => { t = String(t || '').trim(); if (t && Object.keys(L).length < 60) L[k] = t.slice(0, 80); };
    const optText = id => { const el = document.getElementById(id); const o = el && el.selectedOptions && el.selectedOptions[0]; return o && o.value ? o.textContent : ''; };
    [['has_type', 'rf-has-type'], ['has_category', 'rf-has-category'], ['position', 'rf-position'], ['tech', 'rf-tech']]
      .forEach(([k, id]) => { if (p[k]) put(k, optText(id)); });
    _idList(p.type_ids).concat(_idList(p.types)).forEach(id => { if (TYPE_BY_ID[id]) put('type:' + id, TYPE_BY_ID[id].name); });
    _idList(p.unit_ids).forEach(id => put('unit:' + id, _unitNames[id]));
    _idList(p.monitors).forEach(id => put('monitor:' + id, _sensorNames[id]));
    return L;
  }
  const viewKey = v => JSON.stringify([v.tab, v.preset || '', Object.keys(v.params).sort().map(k => [k, v.params[k]])]);
  function describe(v) {
    const p = v.params || {}, bits = [ALL_TAB_LABEL[v.tab] || v.tab];
    bits.push(v.preset ? PRESET_LABEL[v.preset] : ((p.from || p.to) ? `${p.from || 'any'} – ${p.to || 'any'}` : 'All time'));
    if (p.venue) bits.push(p.venue);
    if (p.company) bits.push(p.company);
    const n = Object.keys(p).filter(k => !['from', 'to', 'venue', 'company'].includes(k)).length;
    if (n) bits.push(`${n} more filter${n === 1 ? '' : 's'}`);
    return bits.join(' · ');
  }
  // Put a saved view on screen. Returns the list of things that could not
  // be applied (a filter value that no longer exists must be SAID — setting
  // a select to a missing option silently widens the report).
  const _plural = (n, one, many) => n === 1 ? one : many;
  // "1 saved item is retired or deleted (Hazer MDG)"
  function lostIds(ids, labels, prefix, one, many, gone) {
    if (!ids.length) return null;
    const names = ids.map(id => labels[prefix + id]).filter(Boolean);
    return `${ids.length} saved ${_plural(ids.length, one, many)} ${gone(ids.length)}${names.length ? ` (${names.join(', ')})` : ''}`;
  }
  function applyView(v) {
    const lost = [], p = v.params || {}, labels = (v.labels && typeof v.labels === 'object') ? v.labels : {};
    if (!TABS.includes(v.tab)) return {ok: false, denied: true, lost: []};
    _rangeChosen = true;             // the saved report decides the range
    if (v.preset) preset(v.preset);
    else { _preset = null; document.getElementById('rf-from').value = p.from || ''; document.getElementById('rf-to').value = p.to || ''; }
    // key = a filter whose value is an id: never print the id, print the
    // name saved with it (or say the saved choice is gone).
    const pick = (id, val, what, key) => {
      const el = document.getElementById(id);
      if (!el) { if (val) lost.push(`${what} (you do not have that filter)`); return; }
      el.value = val || '';
      if (val && el.value !== String(val)) {
        el.value = '';
        if (!key) lost.push(`${what} “${val}” is not available`);
        else lost.push(labels[key] ? `${what} “${labels[key]}” is retired or deleted` : `${what}: the saved selection is retired or deleted`);
      }
    };
    pick('rf-venue', p.venue, 'Venue');
    pick('rf-company', p.company, 'Performance Company');
    pick('rf-has-type', p.has_type, 'Had item booked', 'has_type');
    pick('rf-has-category', p.has_category, 'Had category booked', 'has_category');
    pick('rf-position', p.position, 'Job position', 'position');
    pick('rf-tech', p.tech, 'Technician', 'tech');
    // Item lists: an item no longer offered (retired / deleted) is dropped
    // and said — the picker could not show it anyway.
    const keepItems = (ids) => {
      const ok = ids.filter(id => TYPE_BY_ID[id]), gone = ids.filter(id => !TYPE_BY_ID[id]);
      const line = lostIds(gone, labels, 'type:', 'item', 'items', n => _plural(n, 'is', 'are') + ' retired or deleted');
      if (line) lost.push(line);
      return ok;
    };
    // The show box reads the id off the end of its text ("… #123").
    const sid = /^\d+$/.test(String(p.show || '')) ? String(p.show) : '';
    const stxt = String(v.show_text || ''), sm = /#(\d+)\s*$/.exec(stxt);
    document.getElementById('rf-show').value = sid ? ((sm && sm[1] === sid) ? stxt : `#${sid}`) : '';
    moreCount();
    if (Object.values(drill()).some(Boolean)) document.getElementById('rf-more').hidden = false;
    // Tab state: only the saved tab's own filters are touched.
    if (v.tab === 'items') { _item.types = keepItems(_idList(p.type_ids)); _item.units = _idList(p.unit_ids); }
    if (v.tab === 'assets') { _assetSel.ids = keepItems(_idList(p.types)); _assetSel.mode = p.types_mode === 'exclude' ? 'exclude' : 'only'; }
    if (v.tab === 'missing') {
      const okM = ['any', 'date', 'time', 'length', 'schedule', 'pm', 'none', 'all'];
      _miss.missing = okM.includes(p.missing) ? p.missing : 'any';
      _miss.when = ['past', 'upcoming'].includes(p.when) ? p.when : 'all';
      _miss.undated = p.undated !== '0';
    }
    if (v.tab === 'venues') _ven.detail = p.detail === 'brief' ? 'brief' : '';
    if (v.tab === 'advance') { _adv.field = p.field || ''; _adv.answer = p.answer || ''; _adv.q = p.q || ''; _adv.include = p.include || 'answered'; }
    if (v.tab === 'postnotes') {
      _notes.note = _noteOk(p.note); _notes.q = p.note_q || ''; _notes.shows = _notesShowsOk(p.note_shows);
      if (p.note && !_notes.note) lost.push(`Note type “${p.note}” is not available`);
    }
    if (v.tab === 'sound') { _sound.group = p.group || 'sensor'; _sound.monitors = _idList(p.monitors); _sound.limit = p.limit || ''; _sound.peak = p.peak_limit || ''; }
    if (v.tab === 'rentals') { _rent.cat = p.asset_category_id || ''; _rent.type = p.asset_type_id || ''; }
    if (v.tab === 'breaks') _brk.min = p.min_diff || '5';
    if (v.tab === 'guest') {
      // An area or sentiment this build no longer classifies into is dropped
      // and SAID — a filter quietly ignored would widen the report.
      _guest.area = _guestOk(GUEST_AREAS, p.area);
      _guest.sentiment = _guestOk(GUEST_SENTIMENTS, p.sentiment);
      if (p.area && !_guest.area) lost.push(`Technical area “${p.area}” is not available`);
      if (p.sentiment && !_guest.sentiment) lost.push(`Sentiment “${p.sentiment}” is not available`);
    }
    // Units and sensors are checked after the first load: the server keeps
    // only those that still belong to the report (rptSavedLoaded).
    RS.listCheck = {tab: v.tab, labels, units: v.tab === 'items' ? _item.units.slice() : [],
                    monitors: v.tab === 'sound' ? _sound.monitors.slice() : []};
    return {ok: true, lost};
  }
  function paintBar() {
    const bar = document.getElementById('rs-bar'), a = RS.active;
    bar.hidden = !a;
    const n = document.getElementById('rs-count');
    n.textContent = RS.list.length ? RS.list.length : '';
    if (!a) return;
    document.getElementById('rs-bar-name').textContent = a.name;
    document.getElementById('rs-bar-from').textContent = a.sent_by_name ? `from ${a.sent_by_name}` : '';
    const changed = RS.activeKey && viewKey(currentView()) !== RS.activeKey;
    document.getElementById('rs-bar-mail').textContent = a.email && a.email.enabled ? `Weekly e-mail: ${mailWhen(a.email)}…` : 'Weekly e-mail…';
    document.getElementById('rs-bar-changed').hidden = !changed;
    document.getElementById('rs-bar-update').hidden = !changed;
  }
  // Called after anything that can change the filters (every load does).
  window.rptSavedDirty = function() { if (RS.active && !RS.markPending) setTimeout(paintBar, 0); };
  // A load finished. Right after a saved report is opened this is the
  // moment its "unchanged" fingerprint is taken — the server may have
  // normalised ids, and the tab's controls are back in place by now.
  window.rptSavedLoaded = function() {
    if (RS.active && RS.markPending) {
      RS.markPending = false; RS.activeKey = viewKey(currentView());
      const c = RS.listCheck; RS.listCheck = null;
      if (c && c.tab === _tab) {
        const more = [
          lostIds(c.units.filter(id => !_item.units.includes(id)), c.labels, 'unit:', 'unit', 'units',
                  n => _plural(n, 'is not available', 'are not available')),
          lostIds(c.monitors.filter(id => !_sound.monitors.includes(id)), c.labels, 'monitor:', 'sensor', 'sensors',
                  n => _plural(n, 'has', 'have') + ' no readings for these filters'),
        ].filter(Boolean);
        if (more.length) warn((RS.lost || []).concat(more));
      }
    }
    if (RS.active) paintBar();
  };
  function warn(lines) {
    RS.lost = lines.slice();
    const w = document.getElementById('rs-warn');
    w.hidden = !lines.length;
    w.textContent = lines.length ? 'The app could not apply all of this saved report: ' + lines.join('; ') + '. The report below does not use these items.' : '';
  }
  function openSaved(r) {
    const res = applyView(r.view);
    if (!res.ok) {
      warn([]); RS.active = null; RS.listCheck = null; paintBar();
      const text = `“${r.name}”${r.sent_by_name ? ` (from ${r.sent_by_name})` : ''} is a ${ALL_TAB_LABEL[r.view.tab] || r.view.tab} report. Your account cannot open this type of report. You can delete it in Saved ▾ → Manage…`;
      if (document.getElementById('rs-modal').style.display !== 'none') msg(text, true);
      else { const w = document.getElementById('rs-warn'); w.hidden = false; w.textContent = text; }
      try { const u = new URL(location.href); u.searchParams.delete('saved'); history.replaceState(null, '', u); } catch (e) {}
      return false;
    }
    RS.active = r;
    warn(res.lost);
    try { const u = new URL(location.href); u.searchParams.set('saved', r.id); history.replaceState(null, '', u); } catch (e) {}
    RS.activeKey = null;
    RS.markPending = true;         // rptSavedLoaded() takes the fingerprint
    setTab(r.view.tab);
    paintBar();
    return true;
  }
  window.rptSavedClose = function() {
    RS.active = null; RS.activeKey = null; warn([]);
    try { const u = new URL(location.href); u.searchParams.delete('saved'); history.replaceState(null, '', u); } catch (e) {}
    paintBar();
  };
  async function loadSaved() {
    const d = await get('/api/reports/saved');
    RS.list = d.reports || []; RS.dashboards = d.dashboards || []; RS.loaded = true;
    if (RS.active) RS.active = RS.list.find(x => x.id === RS.active.id) || null;
    paintBar();
  }
  function msg(text, isErr) {
    const m = document.getElementById('rs-msg');
    m.textContent = text || ''; m.hidden = !text; m.classList.toggle('err', !!isErr);
    if (text && document.getElementById('rs-modal').style.display === 'none') alert(text);
  }
  window.rptSavedOpen = async function(mail) {
    // Weekly Summary has nothing to save, but the bar's e-mail panel still opens.
    const noSave = _tab === 'weekly';
    if (noSave && !mail) { alert('You cannot save weekly summaries as reports. Open a previous summary from the list below.'); return; }
    document.getElementById('rs-modal').style.display = 'flex';
    document.getElementById('rs-name').closest('.rs-save').hidden = noSave;
    if (!noSave) document.getElementById('rs-what').textContent = 'Saves: ' + describe(currentView()) + '. A named range such as “This year” moves with the date. Typed dates do not change.';
    msg('');
    drawSaved();
    try { await loadSaved(); drawSaved(); } catch (e) { msg(e.message, true); }
    const nm = document.getElementById('rs-name'); if (!nm.value && !_rsOpenPanel) nm.focus();
  };
  if (window.ToolsMenu) ToolsMenu.register('rpt-saved', () => {
    const weekly = _tab === 'weekly';
    const items = RS.list.map(r => ({
      label: r.name,
      title: describe(r.view) + (r.sent_by_name ? ` · from ${r.sent_by_name}` : ''),
      onSelect: () => { openSaved(r); },
    }));
    return [
      {group: 'Saved reports', items, empty: RS.loaded ? 'Nothing saved at this time.' : 'Loading…'},
      {separator: true},
      {label: 'Save current view…', onSelect: () => rptSavedOpen(), disabled: weekly,
       title: weekly ? 'You cannot save weekly summaries as reports' : 'Name this tab and its filters'},
      {label: 'Manage…', onSelect: () => rptSavedOpen(), disabled: weekly,
       title: 'Rename, send, delete, e-mail each week or add a saved report to a dashboard'},
    ];
  });
  window.rptSavedCloseModal = function() { document.getElementById('rs-modal').style.display = 'none'; };
  let _rsSaving = false;
  window.rptSavedSave = async function() {
    if (_rsSaving) return;
    _rsSaving = true;
    try { await _rptSavedSave(); } finally { _rsSaving = false; }
  };
  async function _rptSavedSave() {
    const nm = document.getElementById('rs-name'), name = nm.value.trim();
    if (!name) { msg('Give the report a name.', true); nm.focus(); return; }
    if (_tab === 'advance' && !_adv.field) { msg('First, select an Advance Sheet field.', true); return; }
    if (_tab === 'items' && !_item.types.length) { msg('First, select an item.', true); return; }
    // Safety net: never store filters the screen isn't showing.
    if (_loadedKey !== _shownKey()) await rptLoad();
    const same = RS.list.find(x => x.name.toLowerCase() === name.toLowerCase());
    if (same && !confirm(`You have a saved report with the name “${same.name}”. Replace its filters with the filters on the screen?`)) return;
    try {
      const d = same ? await send(`/api/reports/saved/${same.id}`, 'PUT', {view: currentView()})
                     : await send('/api/reports/saved', 'POST', {name, view: currentView()});
      nm.value = '';
      await loadSaved();
      RS.active = RS.list.find(x => x.id === d.report.id) || null;
      RS.activeKey = viewKey(currentView());
      try { const u = new URL(location.href); u.searchParams.set('saved', d.report.id); history.replaceState(null, '', u); } catch (e) {}
      paintBar(); drawSaved();
      msg(same ? `Updated “${d.report.name}”.` : `Saved “${d.report.name}”.`);
    } catch (e) { msg(e.message, true); }
  }
  window.rptSavedUpdateActive = async function() {
    if (!RS.active) return;
    try {
      await send(`/api/reports/saved/${RS.active.id}`, 'PUT', {view: currentView()});
      await loadSaved();
      RS.activeKey = viewKey(currentView());
      paintBar();
    } catch (e) { alert(e.message); }
  };
  // From the bar of the open report: straight to its weekly e-mail.
  window.rptSavedMail = async function() {
    if (!RS.active) return;
    _rsOpenPanel = {id: RS.active.id, kind: 'mail'};
    await rptSavedOpen(true);
    const p = document.querySelector('#rs-list .rs-panel');
    if (p) p.scrollIntoView({block: 'nearest'});
  };
  let _rsOpenPanel = null;       // {id, kind}
  function drawSaved() {
    const host = document.getElementById('rs-list');
    host.textContent = '';
    if (!RS.loaded) { host.appendChild(mk('div', 'rpt-loading text-dim', 'Loading…')); return; }
    if (!RS.list.length) { host.appendChild(mk('div', 'rpt-loading text-dim', 'Nothing saved at this time. Set the tab and filters, type a name above, and click Save.')); return; }
    RS.list.forEach(r => {
      const item = mk('div', 'rs-item');
      const head = mk('div', 'rs-item-head');
      const name = mk('button', 'rs-item-name', r.name);
      name.type = 'button';
      name.title = 'Open this report';
      name.addEventListener('click', () => { if (openSaved(r)) rptSavedCloseModal(); });
      head.appendChild(name);
      head.appendChild(mk('span', 'rs-item-meta', describe(r.view) + (r.sent_by_name ? ` · from ${r.sent_by_name}` : '')));
      item.appendChild(head);
      const ml = mailLine(r);
      if (ml) item.appendChild(ml);
      const acts = mk('div', 'rs-item-actions');
      const btn = (label, fn, title) => { const b = mk('button', 'btn btn-xs btn-ghost', label); b.type = 'button'; if (title) b.title = title; b.addEventListener('click', fn); acts.appendChild(b); return b; };
      btn('Open', () => { if (openSaved(r)) rptSavedCloseModal(); });
      btn('Rename', async () => {
        const n = prompt('New name', r.name);
        if (n == null || !n.trim() || n.trim() === r.name) return;
        try { await send(`/api/reports/saved/${r.id}`, 'PUT', {name: n.trim()}); await loadSaved(); drawSaved(); } catch (e) { msg(e.message, true); }
      });
      btn('Send to…', () => togglePanel(r, 'send'), 'Send a copy of this report to a different person');
      btn('Weekly e-mail…', () => togglePanel(r, 'mail'), 'E-mail this report each week');
      btn('Add to dashboard…', () => togglePanel(r, 'dash'), 'Show this report as a widget on one of your dashboards');
      const del = btn('Delete', async () => {
        if (!confirm(`Delete the saved report “${r.name}”? It is also removed from your dashboards${r.email && r.email.enabled ? ', and its weekly e-mail stops' : ''}; copies you sent others are kept.`)) return;
        try {
          await send(`/api/reports/saved/${r.id}`, 'DELETE');
          if (RS.active && RS.active.id === r.id) rptSavedClose();
          await loadSaved(); drawSaved();
        } catch (e) { msg(e.message, true); }
      });
      del.style.color = '#e5484d';
      item.appendChild(acts);
      if (_rsOpenPanel && _rsOpenPanel.id === r.id) item.appendChild({send: sendPanel, dash: dashPanel, mail: mailPanel}[_rsOpenPanel.kind](r));
      host.appendChild(item);
    });
  }
  function togglePanel(r, kind) {
    _rsOpenPanel = (_rsOpenPanel && _rsOpenPanel.id === r.id && _rsOpenPanel.kind === kind) ? null : {id: r.id, kind};
    drawSaved();
  }
  // Which area of Reports a tab belongs to (the server says per person
  // whether they can open it: `can_open`).
  const TAB_AREA = {income: 'Assets', groups: 'Assets', assets: 'Assets', items: 'Assets', rentals: 'Assets',
    labor: 'Labor', lines: 'Labor', breaks: 'Labor', variance: 'Labor', piano: 'Piano Tuning'};
  // The people list of Send to… and Weekly e-mail…: [search box, list].
  // o.mail = also list the user, and only people with an address can be ticked.
  function peoplePicker(tab, picked, onChange, o = {}) {
    const find = mk('input', 'field-input');
    find.type = 'search'; find.placeholder = 'Search people…'; find.setAttribute('aria-label', 'Search people');
    const list = mk('div', 'rs-people');
    const draw = () => {
      list.textContent = '';
      const got = RS.people[tab];
      if (!got) { list.appendChild(mk('div', 'rpt-loading text-dim', 'Loading…')); return; }
      const people = o.mail ? [{id: got.me.id, name: 'Me', can_open: true, has_email: got.me.has_email, access: ''}, ...got.people] : got.people;
      const q = find.value.trim().toLowerCase();
      const rows = people.filter(p => !q || p.name.toLowerCase().includes(q));
      if (!rows.length) { list.appendChild(mk('div', 'rpt-loading text-dim', people.length ? 'No one by that name.' : 'No other user can open Reports.')); return; }
      rows.forEach(p => {
        // Someone who can't open this tab is listed but can't be picked —
        // a copy would only greet them with "you don't have access".
        const denied = p.can_open === false, off = denied || (o.mail && !p.has_email);
        const l = mk('label', 'rs-person' + (off ? ' off' : ''));
        const c = mk('input'); c.type = 'checkbox'; c.checked = !off && picked.has(p.id); c.disabled = off;
        if (off) picked.delete(p.id);
        c.addEventListener('change', () => { c.checked ? picked.add(p.id) : picked.delete(p.id); onChange(); });
        const sub = denied ? `can't open ${TAB_AREA[tab] || ALL_TAB_LABEL[tab] || ''} reports` : off ? 'no confirmed e-mail address' : (p.access || p.role || '');
        l.append(c, mk('span', null, p.name), mk('span', 'sub', sub));
        if (denied) l.title = `${p.name} cannot open the ${ALL_TAB_LABEL[tab] || tab} report.`;
        list.appendChild(l);
      });
    };
    find.addEventListener('input', draw);
    if (!RS.people[tab]) {
      get('/api/reports/saved/people?tab=' + encodeURIComponent(tab))
        .then(d => { RS.people[tab] = d; draw(); onChange(); }).catch(e => { list.textContent = e.message; });
    }
    draw();
    return [find, list];
  }
  // ── Weekly e-mail (3.107.0) ──
  const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  const clock = t => { const [h, m] = t.split(':').map(Number); return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`; };
  const mailWhen = e => `${DAYS[e.weekday]} ${clock(e.time)}`;
  function mailLine(r) {
    const e = r.email;
    if (!e || (!e.enabled && !e.last)) return null;
    const box = mk('div', 'rs-item-meta');
    if (e.enabled) box.appendChild(mk('span', 'rs-mail-on', `✉ Each ${mailWhen(e)} · ${e.recipients.length} ${_plural(e.recipients.length, 'person', 'people')} · next ${e.next_send.slice(0, 10)}`));
    else box.appendChild(mk('span', null, 'Weekly e-mail is off'));
    if (e.last) {
      box.appendChild(document.createTextNode(` · last ${e.last.date}: ${e.last.sent} sent`));
      e.last.other.forEach(x => {
        const bad = x.status !== 'skipped';
        const label = {skipped: 'skipped', failed: 'failed', stopped: 'not confirmed', sending: 'not confirmed'}[x.status] || x.status;
        const sp = mk('span', bad ? 'rs-mail-bad' : null, `, ${x.count} ${label}`);
        box.append(sp, document.createTextNode(x.message ? ` (${x.message})` : ''));
      });
    }
    return box;
  }
  function mailPanel(r) {
    const tab = r.view.tab, e = r.email || {enabled: true, weekday: 0, time: '07:00', recipients: null, skip_empty: false};
    const box = mk('div', 'rs-panel');
    box.appendChild(mk('div', 'rpt-note', 'Each person gets their own e-mail with the summary, the first rows and the full report as a PDF. The report shows only the data that the person has access to.'));
    const p = r.view.params || {};
    if (!r.view.preset && (p.from || p.to)) {
      box.appendChild(mk('div', 'rpt-note rpt-warn-text', 'This report has typed dates, so each e-mail shows the same dates. For dates that move, open the report, click a range such as “Next 7 days”, then click Update.'));
    }
    const check = (text, on) => {
      const l = mk('label', 'checkbox-label'), c = mk('input');
      c.type = 'checkbox'; c.checked = on; l.append(c, document.createTextNode(' ' + text));
      box.appendChild(l);
      return c;
    };
    const on = check('Send this report each week', !!e.enabled);
    const when = mk('div', 'rs-panel-row');
    const day = mk('select', 'field-input rs-day'); day.setAttribute('aria-label', 'Day');
    DAYS.forEach((n, i) => { const o = mk('option', null, n); o.value = i; day.appendChild(o); });
    day.value = e.weekday;
    const time = mk('input', 'field-input'); time.type = 'time'; time.value = e.time; time.setAttribute('aria-label', 'Time');
    when.append(mk('span', 'field-label', 'SEND ON'), day, mk('span', 'field-label', 'AT'), time);
    box.appendChild(when);
    const picked = new Set(e.recipients || []);
    // A new schedule starts with the user ticked.
    const first = () => { const g = RS.people[tab]; if (g && e.recipients === null) { e.recipients = []; if (g.me.has_email) picked.add(g.me.id); } };
    first();
    const count = mk('span', 'rpt-note');
    const upd = () => { count.textContent = `${picked.size} ${_plural(picked.size, 'person', 'people')} selected`; };
    if (RS.people[tab]) box.append(...peoplePicker(tab, picked, upd, {mail: true}));
    else {
      const wait = mk('div', 'rs-people'); wait.appendChild(mk('div', 'rpt-loading text-dim', 'Loading…'));
      box.appendChild(wait);
      get('/api/reports/saved/people?tab=' + encodeURIComponent(tab)).then(d => {
        RS.people[tab] = d; first(); wait.replaceWith(...peoplePicker(tab, picked, upd, {mail: true})); upd();
      }).catch(err => { wait.textContent = err.message; });
    }
    const skip = check('Do not send when the report has no rows', !!e.skip_empty);
    const row = mk('div', 'rs-panel-row');
    const act = (label, cls, fn) => {
      const b = mk('button', 'btn btn-sm ' + cls, label); b.type = 'button';
      b.addEventListener('click', async () => { b.disabled = true; try { await fn(); } catch (x) { msg(x.message, true); } b.disabled = false; });
      row.appendChild(b);
      return b;
    };
    act('Save', 'btn-primary', async () => {
      if (!RS.people[tab]) return;
      const d = await send(`/api/reports/saved/${r.id}/email`, 'PUT', {enabled: on.checked, weekday: Number(day.value),
        time: time.value, recipients: Array.from(picked), skip_empty: skip.checked});
      _rsOpenPanel = null;
      await loadSaved(); drawSaved();
      msg(d.email && d.email.enabled ? `The app e-mails “${r.name}” each ${mailWhen(d.email)}. The next e-mail goes out on ${d.email.next_send.slice(0, 10)}.`
        : `The weekly e-mail of “${r.name}” is off.`);
    });
    act('Send me a test now', 'btn-ghost', async () => { msg('The app makes the report…'); msg((await send(`/api/reports/saved/${r.id}/email/test`, 'POST')).message); });
    row.appendChild(count); upd();
    box.appendChild(row);
    return box;
  }
  function sendPanel(r) {
    const tab = r.view.tab;
    const box = mk('div', 'rs-panel');
    box.appendChild(mk('div', 'rpt-note', 'Each person gets a copy and a notification. The app sends only the tab and filters. Each person sees only the data that they have access to. The app does not send changes that you make after.'));
    const picked = new Set();
    box.append(...peoplePicker(tab, picked, () => { go.disabled = !picked.size; }));
    const row = mk('div', 'rs-panel-row');
    const go = mk('button', 'btn btn-sm btn-primary', 'Send');
    go.type = 'button'; go.disabled = true;
    go.addEventListener('click', async () => {
      go.disabled = true;
      try {
        const d = await send(`/api/reports/saved/${r.id}/send`, 'POST', {user_ids: Array.from(picked)});
        _rsOpenPanel = null; drawSaved();
        msg(`Sent “${r.name}” to ${d.sent} ${d.sent === 1 ? 'person' : 'people'}.`
          + (d.no_access && d.no_access.length ? ` Not sent to ${d.no_access.join(', ')} — they cannot open the ${ALL_TAB_LABEL[tab] || tab} report.` : '')
          + (d.skipped && d.skipped.length ? ` Not sent to ${d.skipped.join(', ')} — they have too many reports from other users.` : ''));
      } catch (e) { go.disabled = false; msg(e.message, true); }
    });
    row.appendChild(go);
    box.appendChild(row);
    return box;
  }
  function dashPanel(r) {
    const box = mk('div', 'rs-panel');
    box.appendChild(mk('div', 'rpt-note', 'Adds a widget with the summary and first rows of this report. The widget updates each time the dashboard opens. On a public dashboard, signed-in users see the widget with their access. Signed-out visitors do not see it.'));
    const row = mk('div', 'rs-panel-row');
    const sel = mk('select', 'field-input');
    RS.dashboards.forEach(d => { const o = mk('option', null, d.name); o.value = d.id; sel.appendChild(o); });
    const nw = mk('option', null, '+ New dashboard…'); nw.value = ''; sel.appendChild(nw);
    const nm = mk('input', 'field-input'); nm.type = 'text'; nm.maxLength = 80; nm.placeholder = 'New dashboard name'; nm.value = 'My Reports';
    const sync = () => { nm.hidden = sel.value !== ''; };
    sel.addEventListener('change', sync);
    const go = mk('button', 'btn btn-sm btn-primary', 'Add');
    go.type = 'button';
    go.addEventListener('click', async () => {
      go.disabled = true;
      try {
        const d = await send(`/api/reports/saved/${r.id}/dashboard`, 'POST', sel.value === '' ? {new_name: nm.value} : {dashboard_id: sel.value});
        _rsOpenPanel = null;
        await loadSaved(); drawSaved();
        const m = document.getElementById('rs-msg');
        m.textContent = d.already ? 'That dashboard shows this report at this time. ' : 'Added to the dashboard. ';
        const a = mk('a', null, 'Open the dashboard →'); a.href = d.url;
        m.appendChild(a); m.hidden = false; m.classList.remove('err');
      } catch (e) { go.disabled = false; msg(e.message, true); }
    });
    row.append(sel, nm, go);
    box.appendChild(row);
    sync();
    return box;
  }
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && document.getElementById('rs-modal').style.display !== 'none') rptSavedCloseModal();
  });
  document.getElementById('rs-name').addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); rptSavedSave(); }
  });

  // ?saved=<id> (a notification link, a dashboard widget, a bookmark) opens
  // that saved report; otherwise the default range and tab.
  (async function() {
    const want = parseInt(_q0.get('saved') || '', 10);
    try { await loadSaved(); } catch (e) {}
    const r = want ? RS.list.find(x => x.id === want) : null;
    try { if (r && openSaved(r)) return; }
    catch (e) { RS.active = null; RS.markPending = false; paintBar(); }   // fall through to the default view
    if (want && !r) {
      const w = document.getElementById('rs-warn');
      w.hidden = false; w.textContent = 'That saved report is not in your list — possibly it was deleted.';
      try { const u = new URL(location.href); u.searchParams.delete('saved'); history.replaceState(null, '', u); } catch (e) {}
    }
    setTab(_tab);
  })();
})();
