/*
  3·2·1→Theater
  © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
  MIT Licensed — see LICENSE for details.

  Show page → Estimate tab (3.92.0). Draws GET /shows/<id>/estimate and
  sends small writes (estimates_module.py); the server computes every
  amount and total — nothing here does money math beyond formatting. Every
  write carries the `rev` this page last saw; a 409 brings the current state
  back and the tab redraws. DOM is built with textContent only.
*/
(function () {
  'use strict';
  const pane = document.getElementById('tab-estimate');
  if (!pane) return;
  const SID = parseInt(pane.dataset.showId, 10);
  const CAN_EDIT = pane.dataset.canEdit === '1';
  const root = document.getElementById('est-root');
  const H = {'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'};
  const BASE = `/shows/${SID}/estimate`;
  let S = null;            // last state from the server
  let T = null;            // templates (blocks, external-rental catalog, positions)
  let CATALOG = null;      // asset types for the catalog picker
  let loaded = false, busy = false, seq = 0;

  // ── tiny DOM helpers ───────────────────────────────────────────────
  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (k === 'value') n.value = v;
      else n.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat()) {
      if (c == null || c === false) continue;
      n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    }
    return n;
  }
  const money = v => v == null ? '—' :
    (v < 0 ? '−$' : '$') + Math.abs(Number(v)).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const num = v => (v == null || v === '') ? '' : String(Number(v));
  function when(iso) {
    if (!iso) return '';
    const d = (typeof parseServerTime === 'function') ? parseServerTime(iso) : new Date(iso);
    return isNaN(d) ? '' : d.toLocaleDateString(undefined, {month: 'short', day: 'numeric', year: 'numeric'});
  }

  // ── server calls ───────────────────────────────────────────────────
  async function call(method, path, body) {
    if (busy && method !== 'GET') return null;
    if (method !== 'GET') busy = true;
    try {
      const opt = {method, headers: H};
      if (body !== undefined) opt.body = JSON.stringify(Object.assign({rev: S && S.estimate ? S.estimate.rev : null}, body));
      const r = await fetch(BASE + path, opt);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        if (d.state) { S = d.state; render(); }
        alert(d.error || 'Something went wrong — please try again.');
        return null;
      }
      return d;
    } catch (e) {
      alert('Could not reach the server.');
      return null;
    } finally {
      if (method !== 'GET') busy = false;
    }
  }
  async function write(method, path, body) {
    const d = await call(method, path, body || {});
    if (d && d.state) { S = d.state; render(); }
    return d;
  }
  async function load() {
    const my = ++seq;
    const r = await fetch(BASE, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
    if (!r.ok || my !== seq) return;
    S = await r.json();
    render();
  }
  async function loadTemplates() {
    if (T) return T;
    const r = await fetch('/api/estimate-templates', {headers: {'X-Requested-With': 'XMLHttpRequest'}});
    T = r.ok ? await r.json() : {blocks: [], rentals: [], positions: [], bases: {}};
    return T;
  }
  async function loadCatalog() {
    if (CATALOG) return CATALOG;
    const r = await fetch('/api/asset-types', {headers: {'X-Requested-With': 'XMLHttpRequest'}});
    const d = r.ok ? await r.json().catch(() => []) : [];
    const list = Array.isArray(d) ? d : (d.types || d.asset_types || []);
    CATALOG = list.filter(t => !t.is_retired);
    return CATALOG;
  }

  // ── render ─────────────────────────────────────────────────────────
  function render() {
    if (!S) return;
    // Never rebuild under a field being typed in: the poll waits.
    root.textContent = '';
    const est = S.estimate;
    if (!est) { root.appendChild(renderEmpty()); return; }
    const draft = est.status === 'draft';
    const edit = CAN_EDIT && S.can_edit && draft;
    root.appendChild(renderHead(est, draft));
    if (edit) root.appendChild(renderAdd());
    root.appendChild(renderLines(edit));
    root.appendChild(renderBottom(est, edit));
  }

  function renderEmpty() {
    const box = el('div', {class: 'est-empty'},
      el('h3', {text: 'No estimate yet'}),
      el('p', {class: 'text-dim', text:
        'Build a rough cost estimate from labor blocks (e.g. IATSE 7 LX / Carp / 2 Fly × hours × days), ' +
        'external rentals and catalog gear — no dates, times or venue needed. When the show goes live the ' +
        'numbers are locked as quoted and compared with the show as it gets advanced.'}));
    if (CAN_EDIT && S.can_edit) {
      box.appendChild(el('button', {class: 'btn btn-primary', type: 'button',
        onclick: () => write('POST', '', {})}, 'Start an estimate'));
    }
    return box;
  }

  function renderHead(est, draft) {
    const t = S.totals;
    const status = draft
      ? el('span', {class: 'est-badge est-badge-draft', text: 'DRAFT'})
      : el('span', {class: 'est-badge est-badge-locked', text: 'LOCKED'});
    const sub = draft
      ? (S.show.tentative ? 'A working estimate. Pulling the show live locks these numbers as quoted.'
                          : 'A working estimate. Lock it when the numbers are agreed.')
      : `Locked as quoted${est.locked_at ? ' on ' + when(est.locked_at) : ''}${est.locked_by ? ' by ' + est.locked_by : ''}. ` +
        'These numbers stay as they are — adjust the show itself as it gets advanced.';
    const acts = el('div', {class: 'est-actions'});
    acts.appendChild(el('a', {class: 'btn btn-ghost btn-sm no-prefetch', href: `${BASE}.pdf`, target: '_blank', rel: 'noopener'}, 'PDF'));
    if (CAN_EDIT && S.can_edit && draft) {
      if (S.show.tentative) {
        if (S.show.can_confirm) acts.appendChild(el('button', {class: 'btn btn-primary btn-sm', type: 'button', onclick: pullLive}, 'Pull show live'));
      } else {
        acts.appendChild(el('button', {class: 'btn btn-primary btn-sm', type: 'button', onclick: () => {
          if (confirm('Lock this estimate? Its numbers stay as they are from now on (an admin can reopen it).'))
            write('POST', '/lock', {});
        }}, 'Lock estimate'));
      }
      acts.appendChild(el('button', {class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => {
        if (confirm('Discard this estimate and all its lines?')) write('DELETE', '', {});
      }}, 'Discard'));
    }
    if (!draft && S.can_reopen && CAN_EDIT) {
      acts.appendChild(el('button', {class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => {
        if (confirm('Reopen this locked estimate as a draft? (Admin)')) write('POST', '/reopen', {});
      }}, 'Reopen'));
    }
    return el('div', {class: 'est-head'},
      el('div', {class: 'est-head-main'},
        el('div', {class: 'est-head-title'}, status, el('span', {text: 'Show estimate'})),
        el('div', {class: 'est-head-sub text-dim', text: sub})),
      el('div', {class: 'est-head-total'},
        el('div', {class: 'est-total-label', text: draft ? 'Estimated total' : 'Quoted total'}),
        el('div', {class: 'est-total-amount', text: money(draft ? t.total : (est.locked_total != null ? est.locked_total : t.total))})),
      acts);
  }

  // ── add bar ────────────────────────────────────────────────────────
  function renderAdd() {
    const box = el('div', {class: 'est-add'});
    const est = S.estimate;
    const tabs = el('div', {class: 'est-add-tabs', role: 'tablist'});
    const body = el('div', {class: 'est-add-body'});
    const modes = [['block', 'Labor block'], ['rental', 'External rental'], ['catalog', 'Catalog gear'], ['custom', 'Custom line']];
    let mode = sessionStorage.getItem('est.addMode') || 'block';
    function show(m) {
      mode = m;
      try { sessionStorage.setItem('est.addMode', m); } catch (_) {}
      tabs.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.m === m));
      body.textContent = '';
      body.appendChild(el('span', {class: 'text-dim', text: 'Loading…'}));
      const build = {block: addBlock, rental: addRental, catalog: addCatalog, custom: addCustom}[m];
      build(est).then(n => { body.textContent = ''; body.appendChild(n); });
    }
    for (const [m, label] of modes) {
      tabs.appendChild(el('button', {type: 'button', class: 'est-add-tab', 'data-m': m, onclick: () => show(m)}, label));
    }
    box.append(tabs, body);
    show(modes.some(x => x[0] === mode) ? mode : 'block');
    return box;
  }

  const field = (label, input) => el('label', {class: 'est-f'}, el('span', {class: 'est-f-l', text: label}), input);
  const numInput = (val, attrs) => el('input', Object.assign({type: 'number', class: 'field-input field-input-sm', value: val == null ? '' : String(val)}, attrs || {}));

  async function addBlock(est) {
    await loadTemplates();
    if (!T.blocks.length) return noTemplates('labor blocks');
    const sel = el('select', {class: 'field-input field-input-sm'});
    T.blocks.forEach(b => sel.appendChild(el('option', {value: String(b.id)},
      `${b.name} — ${b.heads} ${b.heads === 1 ? 'person' : 'people'}, ${money(b.hourly)}/h`)));
    const hours = numInput(T.blocks[0].default_hours, {min: '0.25', max: '24', step: '0.25', style: 'width:72px'});
    const days = numInput(est.days || T.blocks[0].default_days, {min: '1', max: '366', step: '1', style: 'width:72px'});
    const crews = numInput(1, {min: '1', max: '20', step: '1', style: 'width:60px', title: 'How many of this crew'});
    sel.addEventListener('change', () => {
      const b = T.blocks.find(x => String(x.id) === sel.value);
      if (b) hours.value = b.default_hours;
    });
    const info = el('div', {class: 'est-add-info text-dim'});
    const paint = () => {
      const b = T.blocks.find(x => String(x.id) === sel.value);
      info.textContent = b ? b.rows.map(r => `${r.quantity} × ${r.position || '(removed position)'}`).join(' · ') + (b.notes ? ' — ' + b.notes : '') : '';
    };
    sel.addEventListener('change', paint); paint();
    return el('div', {class: 'est-add-row'},
      field('Block', sel), field('Hours / day', hours), field('Days', days), field('× crews', crews),
      el('button', {class: 'btn btn-primary btn-sm', type: 'button', onclick: () =>
        write('POST', '/lines', {block_id: +sel.value, hours: hours.value, days: days.value, multiplier: crews.value})}, 'Add'),
      info);
  }

  // External rentals = the Asset Manager's external-rental catalog (3.93.0).
  // The line COPIES name / vendor / rate / basis / description server-side.
  async function addRental(est) {
    await loadTemplates();
    const list = T.rentals || [];
    if (!list.length) {
      return el('div', {class: 'text-dim'}, 'No external rentals in the catalog yet. ',
        el('a', {href: '/assets'}, 'Add them in the Asset Manager'),
        ' (a category marked External rentals), or add a custom line.');
    }
    const sel = el('select', {class: 'field-input field-input-sm', style: 'max-width:100%'});
    const groups = new Map();
    list.forEach(p => {
      const g = p.category + (p.group ? ' › ' + p.group : '');
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(p);
    });
    for (const [g, items] of groups) {
      const og = el('optgroup', {label: g});
      items.forEach(p => og.appendChild(el('option', {value: String(p.id)},
        `${p.name}${p.vendor ? ' (' + p.vendor + ')' : ''} — ${money(p.rate)} ${(T.bases || {})[p.rate_basis] || p.rate_basis}`)));
      sel.appendChild(og);
    }
    const qty = numInput(1, {min: '0', max: '999', step: '1', style: 'width:64px'});
    const days = numInput(est.days || 1, {min: '1', max: '366', step: '1', style: 'width:72px'});
    const info = el('div', {class: 'est-add-info text-dim'});
    const paint = () => {
      const p = list.find(x => String(x.id) === sel.value);
      info.textContent = p && p.description ? p.description : '';
    };
    sel.addEventListener('change', paint); paint();
    return el('div', {class: 'est-add-row'},
      field('External rental', sel), field('Qty', qty), field('Days', days),
      el('button', {class: 'btn btn-primary btn-sm', type: 'button', onclick: () =>
        write('POST', '/lines', {rental_type_id: +sel.value, quantity: qty.value, days: days.value})}, 'Add'),
      info);
  }

  async function addCatalog(est) {
    const list = await loadCatalog();
    const dl = el('datalist', {id: 'est-catalog-dl'});
    const byLabel = new Map();
    list.filter(t => !(t.has_children)).forEach(t => {
      const label = t.name + (t.model ? ` (${t.model})` : '');
      if (byLabel.has(label)) return;
      byLabel.set(label, t);
      dl.appendChild(el('option', {value: label}));
    });
    const inp = el('input', {type: 'text', class: 'field-input field-input-sm', list: 'est-catalog-dl', placeholder: 'Type to search the catalog…', style: 'min-width:240px'});
    const qty = numInput(1, {min: '0', max: '999', step: '1', style: 'width:64px'});
    const days = numInput(est.days || 1, {min: '1', max: '366', step: '1', style: 'width:72px'});
    const note = el('div', {class: 'est-add-info text-dim', text: 'Priced from the rate card (day / week rates) over the days.'});
    return el('div', {class: 'est-add-row'}, dl,
      field('Item', inp), field('Qty', qty), field('Days', days),
      el('button', {class: 'btn btn-primary btn-sm', type: 'button', onclick: () => {
        const t = byLabel.get(inp.value.trim());
        if (!t) { alert('Pick the item from the list.'); return; }
        write('POST', '/lines', {asset_type_id: t.id, quantity: qty.value, days: days.value});
      }}, 'Add'), note);
  }

  async function addCustom(est) {
    await loadTemplates();
    const kind = el('select', {class: 'field-input field-input-sm'});
    for (const [k, l] of Object.entries(S.kinds)) kind.appendChild(el('option', {value: k}, l));
    kind.value = 'rental';
    const label = el('input', {type: 'text', class: 'field-input field-input-sm', maxlength: '200', placeholder: 'Description', style: 'min-width:200px'});
    const pos = el('select', {class: 'field-input field-input-sm'}, el('option', {value: ''}, '— position (optional) —'));
    (T.positions || []).forEach(p => pos.appendChild(el('option', {value: String(p.id)}, `${p.name} — ${money(p.rate)}/h`)));
    const qty = numInput(1, {min: '0', max: '999', step: '1', style: 'width:64px'});
    const hours = numInput(10, {min: '0.25', max: '24', step: '0.25', style: 'width:72px'});
    const days = numInput(est.days || 1, {min: '1', max: '366', step: '1', style: 'width:72px'});
    const rate = numInput('', {min: '0', step: '0.01', style: 'width:100px', placeholder: 'Rate'});
    const basis = el('select', {class: 'field-input field-input-sm'},
      el('option', {value: 'flat'}, 'flat'), el('option', {value: 'day'}, 'per day'), el('option', {value: 'week'}, 'per week'));
    const vendor = el('input', {type: 'text', class: 'field-input field-input-sm', maxlength: '200', placeholder: 'Vendor (optional)'});
    const fPos = field('Position', pos), fHours = field('Hours / day', hours), fBasis = field('Basis', basis), fVendor = field('Vendor', vendor);
    const sync = () => {
      const lab = kind.value === 'labor';
      fPos.hidden = !lab; fHours.hidden = !lab; fBasis.hidden = lab; fVendor.hidden = lab;
      rate.placeholder = lab ? 'Rate / h (blank = position rate)' : 'Rate';
    };
    kind.addEventListener('change', sync);
    pos.addEventListener('change', () => { if (pos.value && !label.value.trim()) label.value = pos.selectedOptions[0].textContent.split(' — ')[0]; });
    sync();
    return el('div', {class: 'est-add-row'},
      field('Kind', kind), field('Description', label), fPos, fVendor, field('Qty', qty), fHours, field('Days', days),
      field('Rate', rate), fBasis,
      el('button', {class: 'btn btn-primary btn-sm', type: 'button', onclick: () => {
        const body = {kind: kind.value, label: label.value, quantity: qty.value, days: days.value, rate: rate.value};
        if (kind.value === 'labor') { body.position_id = pos.value || null; body.hours = hours.value; }
        else { body.rate_basis = basis.value; body.vendor = vendor.value; }
        write('POST', '/lines', body);
      }}, 'Add'));
  }

  function noTemplates(what) {
    return el('div', {class: 'text-dim'}, `No ${what} yet. `,
      el('a', {href: '/settings/estimate-templates'}, 'Set them up in Settings → Estimate Templates'),
      ', or add a custom line.');
  }

  // ── lines ──────────────────────────────────────────────────────────
  function renderLines(edit) {
    const wrap = el('div', {class: 'est-lines'});
    if (!S.lines.length) {
      wrap.appendChild(el('p', {class: 'text-dim est-none', text: edit
        ? 'No lines yet — add a labor block, an external rental, catalog gear or a custom line above.'
        : 'This estimate has no lines.'}));
      return wrap;
    }
    for (const kind of ['labor', 'gear', 'rental', 'other']) {
      const lines = S.lines.filter(l => l.kind === kind);
      if (!lines.length) continue;
      const tbl = el('table', {class: 'data-table est-table'});
      const isLabor = kind === 'labor';
      tbl.appendChild(el('thead', {}, el('tr', {},
        el('th', {text: isLabor ? 'Position' : 'Item'}),
        el('th', {class: 'num', text: 'Qty'}),
        isLabor ? el('th', {class: 'num', text: 'Hrs/day'}) : el('th', {text: 'Basis'}),
        el('th', {class: 'num', text: 'Days'}),
        el('th', {class: 'num', text: isLabor ? 'Rate/h' : 'Rate'}),
        el('th', {class: 'num', text: 'Amount'}),
        edit ? el('th', {}) : null)));
      const tb = el('tbody');
      let lastSec = null;
      for (const l of lines) {
        if (isLabor && (l.section || '') !== lastSec) {
          lastSec = l.section || '';
          const secLines = lines.filter(x => (x.section || '') === lastSec);
          const secTotal = secLines.reduce((a, x) => a + (x.amount || 0), 0);
          const heads = secLines.reduce((a, x) => a + (x.quantity || 0), 0);
          tb.appendChild(el('tr', {class: 'est-sec'},
            el('td', {colspan: '5'}, lastSec || 'Labor', el('span', {class: 'text-dim', text: `  · ${heads} ${heads === 1 ? 'person' : 'people'}`})),
            el('td', {class: 'num', text: money(secTotal)}),
            edit ? el('td', {}, lastSec ? el('button', {type: 'button', class: 'btn btn-xs btn-ghost', title: 'Remove this whole block',
              onclick: () => { if (confirm(`Remove every line of "${lastSec}"?`)) write('DELETE', '/lines/0', {section: lastSec}); }}, '✕ block') : null) : null));
        }
        tb.appendChild(renderLine(l, edit, isLabor));
      }
      tbl.appendChild(tb);
      wrap.appendChild(el('div', {class: 'est-group'},
        el('div', {class: 'est-group-h'}, el('span', {text: S.kinds[kind] || kind}), el('span', {class: 'num', text: money(S.totals[kind])})),
        el('div', {class: 'est-scroll'}, tbl)));
    }
    return wrap;
  }

  function cellInput(l, key, val, attrs) {
    const inp = el('input', Object.assign({class: 'field-input field-input-sm est-in', value: val == null ? '' : String(val)}, attrs));
    inp.addEventListener('change', () => {
      const body = {}; body[key] = inp.value;
      write('PUT', `/lines/${l.id}`, body);
    });
    return inp;
  }

  function renderLine(l, edit, isLabor) {
    const basisLabel = (S.bases || {})[l.rate_basis] || l.rate_basis;
    const desc = el('div', {class: 'est-desc'});
    if (edit) desc.appendChild(cellInput(l, 'label', l.label, {type: 'text', maxlength: '200'}));
    else desc.appendChild(el('span', {text: l.label}));
    const sub = [l.vendor, l.note].filter(Boolean).join(' — ');
    if (sub) desc.appendChild(el('div', {class: 'text-dim est-sub', text: sub}));
    if (isLabor && l.ot_hours > 0) {
      desc.appendChild(el('div', {class: 'est-ot', text:
        `Includes ${num(l.ot_hours)} h OT per person at ${S.ot.multiplier}× (over ${S.ot.threshold} h a week)`}));
    }
    const n = (k, v, a) => edit ? cellInput(l, k, v, Object.assign({type: 'number', style: 'width:72px'}, a)) : document.createTextNode(num(v));
    let basisCell;
    if (isLabor) basisCell = el('td', {class: 'num'}, n('hours', l.hours, {min: '0.25', max: '24', step: '0.25'}));
    else if (edit && ['flat', 'day', 'week'].includes(l.rate_basis)) {
      const sel = el('select', {class: 'field-input field-input-sm est-in'},
        el('option', {value: 'flat'}, 'flat'), el('option', {value: 'day'}, 'per day'), el('option', {value: 'week'}, 'per week'));
      sel.value = l.rate_basis;
      sel.addEventListener('change', () => write('PUT', `/lines/${l.id}`, {rate_basis: sel.value}));
      basisCell = el('td', {}, sel);
    } else basisCell = el('td', {class: 'text-dim', text: basisLabel});
    let rateCell;
    if (l.rate_basis === 'card') {
      rateCell = el('td', {class: 'num'}, edit ? n('rate', l.rate, {min: '0', step: '0.01', title: 'Day rate'}) : document.createTextNode(money(l.rate)),
        el('div', {class: 'text-dim est-sub', text: `/day · ${money(l.weekly_rate)}/wk`}));
    } else {
      rateCell = el('td', {class: 'num'}, edit ? n('rate', l.rate, {min: '0', step: '0.01'}) : document.createTextNode(money(l.rate)));
    }
    return el('tr', {},
      el('td', {}, desc),
      el('td', {class: 'num'}, n('quantity', l.quantity, {min: '0', max: '999', step: '1'})),
      basisCell,
      el('td', {class: 'num'}, n('days', l.days, {min: '1', max: '366', step: '1'})),
      rateCell,
      el('td', {class: 'num est-amt', text: money(l.amount)}),
      edit ? el('td', {}, el('button', {type: 'button', class: 'btn btn-xs btn-ghost', title: 'Remove line',
        onclick: () => write('DELETE', `/lines/${l.id}`, {})}, '✕')) : null);
  }

  // ── totals, settings, compare ──────────────────────────────────────
  function renderBottom(est, edit) {
    const t = S.totals;
    const grid = el('div', {class: 'est-bottom'});
    // Settings / notes
    const set = el('div', {class: 'est-card'}, el('div', {class: 'est-card-h', text: 'Duration & notes'}));
    if (edit) {
      const days = numInput(est.days, {min: '1', max: '366', step: '1', style: 'width:80px'});
      const cont = numInput(est.contingency_pct, {min: '0', max: '100', step: '0.5', style: 'width:80px'});
      days.addEventListener('change', () => write('PUT', '', {days: days.value}));
      cont.addEventListener('change', () => write('PUT', '', {contingency_pct: cont.value}));
      const notes = el('textarea', {class: 'field-input est-notes', rows: '3', maxlength: '5000', placeholder: 'Assumptions, scope, what is not included…'});
      notes.value = est.notes || '';
      notes.addEventListener('change', () => write('PUT', '', {notes: notes.value}));
      set.append(
        el('div', {class: 'est-add-row'},
          field('Default days', days),
          el('button', {type: 'button', class: 'btn btn-ghost btn-sm', title: 'Set every line to this many days', onclick: () => {
            if (confirm(`Set every line to ${days.value} day(s)?`)) write('PUT', '', {days: days.value, apply_days: true});
          }}, 'Use on every line'),
          field('Contingency %', cont)),
        field('Notes', notes));
    } else {
      set.appendChild(el('div', {class: 'text-dim', text: `Default days: ${est.days} · Contingency: ${num(est.contingency_pct)}%`}));
      if (est.notes) set.appendChild(el('div', {class: 'est-notes-ro', text: est.notes}));
    }
    // Totals
    const tot = el('div', {class: 'est-card'}, el('div', {class: 'est-card-h', text: 'Totals'}));
    const tt = el('table', {class: 'est-totals'});
    for (const k of ['labor', 'gear', 'rental', 'other']) {
      if (!t[k]) continue;
      tt.appendChild(el('tr', {}, el('td', {text: S.kinds[k]}), el('td', {class: 'num', text: money(t[k])})));
    }
    tt.appendChild(el('tr', {class: 'est-tsub'}, el('td', {text: 'Subtotal'}), el('td', {class: 'num', text: money(t.subtotal)})));
    if (t.contingency) tt.appendChild(el('tr', {}, el('td', {text: `Contingency (${num(est.contingency_pct)}%)`}), el('td', {class: 'num', text: money(t.contingency)})));
    tt.appendChild(el('tr', {class: 'est-tgrand'}, el('td', {text: 'Total'}), el('td', {class: 'num', text: money(t.total)})));
    tot.appendChild(tt);
    grid.append(set, tot);
    if (S.current) grid.appendChild(renderCompare(est));
    return grid;
  }

  function renderCompare(est) {
    const t = S.totals, c = S.current;
    const card = el('div', {class: 'est-card est-compare'},
      el('div', {class: 'est-card-h', text: est.status === 'locked' ? 'Estimate vs the show now' : 'The show so far'}),
      el('p', {class: 'text-dim est-sub', text:
        'Now = the Labor tab\'s labor estimate, billed in-house gear and external rentals (piano lines apart), as the show is advanced.'}));
    const tbl = el('table', {class: 'est-totals'},
      el('tr', {class: 'est-th'}, el('td'), el('td', {class: 'num', text: 'Estimate'}), el('td', {class: 'num', text: 'Now'}), el('td', {class: 'num', text: 'Difference'})));
    let e = 0, n = 0, nOk = true;
    for (const [k, label] of [['labor', 'Labor'], ['gear', 'In-house gear'], ['rental', 'External rentals']]) {
      const ev = t[k] || 0, nv = c[k];
      e += ev;
      if (nv == null) nOk = false; else n += nv;
      const diff = nv == null ? null : nv - ev;
      tbl.appendChild(el('tr', {}, el('td', {text: label}), el('td', {class: 'num', text: money(ev)}),
        el('td', {class: 'num', text: money(nv)}),
        el('td', {class: 'num ' + (diff > 0.005 ? 'est-over' : diff < -0.005 ? 'est-under' : ''), text: diff == null ? '—' : money(diff)})));
    }
    if (t.other) { e += t.other; tbl.appendChild(el('tr', {}, el('td', {text: 'Other'}), el('td', {class: 'num', text: money(t.other)}), el('td', {class: 'num text-dim', text: '—'}), el('td'))); }
    if (t.contingency) { e += t.contingency; tbl.appendChild(el('tr', {}, el('td', {text: 'Contingency'}), el('td', {class: 'num', text: money(t.contingency)}), el('td', {class: 'num text-dim', text: '—'}), el('td'))); }
    const d = nOk ? n - e : null;
    tbl.appendChild(el('tr', {class: 'est-tgrand'}, el('td', {text: 'Total'}), el('td', {class: 'num', text: money(e)}),
      el('td', {class: 'num', text: nOk ? money(n) : '—'}),
      el('td', {class: 'num ' + (d > 0.005 ? 'est-over' : d < -0.005 ? 'est-under' : ''), text: d == null ? '—' : money(d)})));
    card.appendChild(tbl);
    const rentals = S.lines.filter(l => l.kind === 'rental').length;
    if (est.status === 'locked' && rentals) {
      if (est.rentals_copied_at) {
        card.appendChild(el('p', {class: 'text-dim est-sub', text: `External rentals copied to the Assets tab on ${when(est.rentals_copied_at)}.`}));
      } else if (CAN_EDIT && S.can_edit) {
        card.appendChild(el('div', {class: 'est-add-row'},
          el('button', {type: 'button', class: 'btn btn-ghost btn-sm', onclick: async () => {
            if (!confirm(`Copy the estimate's ${rentals} external rental line(s) to the Assets tab at the estimated cost? You can edit them there as the show gets advanced.`)) return;
            const d2 = await write('POST', '/copy-rentals', {});
            if (d2 && d2.copied) alert(`${d2.copied} external rental(s) added to the Assets tab.`);
          }}, 'Copy rentals to the Assets tab')));
      }
    }
    return card;
  }

  // ── pull live (tentative show → confirm) ───────────────────────────
  async function pullLive(ev) {
    const btn = ev && ev.currentTarget;
    if (!confirm('Pull this show live? It joins the Shows board, Home, reports and the Labor Scheduler, ' +
                 'and this estimate is locked as quoted. The PM then adjusts the show itself as it gets advanced.')) return;
    const go = async (override) => {
      if (btn) btn.disabled = true;
      try {
        const r = await fetch(`/shows/${SID}/tentative/confirm`, {method: 'POST', headers: H,
          body: JSON.stringify(override ? {override_availability: true} : {})});
        const d = await r.json().catch(() => ({}));
        if (r.ok) { location.href = `/shows/${SID}?tab=estimate`; return; }
        if (d.needs_override && !override &&
            confirm((d.error || 'Not enough gear.') + '\n\nConfirm anyway (asset override)?')) return go(true);
        alert(d.error || 'Could not pull the show live.');
      } finally { if (btn) btn.disabled = false; }
    };
    go(false);
  }

  // ── lifecycle ──────────────────────────────────────────────────────
  function activate() {
    if (!loaded) { loaded = true; load(); }
  }
  // Light refresh while the tab is open: only when nothing in it has focus
  // (a redraw would drop what someone is typing) and the rev moved.
  setInterval(async () => {
    if (!loaded || document.hidden || !pane.classList.contains('active') || busy) return;
    if (pane.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
    const my = ++seq;
    const r = await fetch(BASE, {headers: {'X-Requested-With': 'XMLHttpRequest'}}).catch(() => null);
    if (!r || !r.ok || my !== seq) return;
    const d = await r.json().catch(() => null);
    if (!d) return;
    const oldRev = S && S.estimate ? S.estimate.rev : null, newRev = d.estimate ? d.estimate.rev : null;
    if (oldRev !== newRev || !!(S && S.estimate) !== !!d.estimate) {
      if (pane.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
      S = d; render();
    }
  }, 20000);

  function hook() {
    if (typeof window.switchTab === 'function' && !window.switchTab._estHook) {
      const base = window.switchTab;
      window.switchTab = function (name) {
        const r = base.apply(this, arguments);
        if (name === 'estimate') activate();
        return r;
      };
      window.switchTab._estHook = true;
      // keep any other wrapper's marker
      if (base._lazyInit) window.switchTab._lazyInit = true;
    }
    if (pane.classList.contains('active')) activate();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', hook);
  else hook();
})();
