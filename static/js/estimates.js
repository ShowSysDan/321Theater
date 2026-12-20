/*
  3·2·1→Theater
  © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
  MIT Licensed — see LICENSE for details.

  Show page → Budget & Estimate tab (3.92.0; two zones since 3.94.1:
  the live budget on top, the estimate builder below). Draws GET /shows/<id>/estimate
  (which also carries the show's budget + progress) and sends small writes
  (estimates_module.py); the server computes every amount, total and
  progress figure — nothing here does money math beyond formatting. Every
  write carries the `rev` this page last saw (the estimate's, or the
  budget's for /budget writes) — a one-field edit carries `base` (the value
  this page showed, the field's data-orig) instead, so only a change of THAT
  field is a conflict; a 409 brings the current state back and the tab
  redraws. Writes go out one at a time (`send`'s queue) with the rev current
  when each is sent — never dropped. Every editable control has a stable
  data-fk + data-orig so a redraw keeps focus and anything typed (posted on
  blur). DOM is built with textContent only. "Built from" (3.95.0): the
  tech rider files (FormData upload through the same write queue; Remove =
  archive, kept under "Removed") and the Programming description (a
  one-field edit like the notes); the server decides `basis`.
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
  const BBASE = `/shows/${SID}/budget`;
  let S = null;            // last state from the server
  let T = null;            // templates (blocks, external-rental catalog, positions)
  let CATALOG = null;      // asset types for the catalog picker
  let loaded = false, pending = 0, seq = 0;
  let queue = Promise.resolve();   // writes, one at a time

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
  async function call(method, path, body, budget) {
    try {
      const opt = {method, headers: H};
      const rev = budget ? (S && S.budget ? S.budget.rev : null) : (S && S.estimate ? S.estimate.rev : null);
      if (body !== undefined) opt.body = JSON.stringify(Object.assign({rev}, body));
      const r = await fetch((budget ? BBASE : BASE) + path, opt);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        if (d.state) { S = d.state; render(); }
        // A one-field edit that was refused (someone changed that field, or
        // a check failed) goes back into its field over the fresh state,
        // marked unsaved — leaving the field posts it against the new value.
        // Never thrown away; if the field is gone, the alert quotes it.
        const kept = body && body._fk ? reapply(body._fk, body[body._key]) : false;
        if (kept === 'same') return null;     // the server already holds that value
        const typed = body && body._key != null ? body[body._key] : null;
        const mine = kept ? '\n\nYour entry is still in the field (marked) — check it, then leave the field to save it.'
          : (typeof typed === 'string' && typed.trim() ? `\n\nYour entry was: ${typed.slice(0, 300)}` : '');
        alert((d.error || 'Something went wrong — please try again.') + mine);
        return null;
      }
      return d;
    } catch (e) {
      alert('Could not reach the server.');
      return null;
    }
  }
  // Every write waits for the one before it (an edit made while another is
  // out is sent next, with the rev that write returned — never dropped).
  // Starting a write also outdates a refresh already on its way (`seq`).
  function send(method, path, body, budget) {
    pending++; seq++;
    const run = queue.then(() => call(method, path, body || {}, budget)).then(d => {
      if (d && d.state) { S = d.state; render(); }
      return d;
    }).finally(() => { pending--; });
    queue = run.catch(() => null);
    return run;
  }
  const write = (method, path, body) => send(method, path, body, false);
  const bwrite = (method, path, body) => send(method, path, body, true);
  // One field's edit: the value + `base` = what this page showed for it.
  // `_fk` / `_key` are non-enumerable: never sent, used to put the value
  // back into its field if the write is refused.
  function fieldBody(key, inp, extra) {
    const b = Object.assign({}, extra || {});
    b[key] = inp.value;
    b.base = {}; b.base[key] = inp.dataset.orig == null ? '' : inp.dataset.orig;
    Object.defineProperty(b, '_fk', {value: inp.dataset.fk || null});
    if (inp.dataset.fk) SENT.set(inp.dataset.fk, inp.value);
    Object.defineProperty(b, '_key', {value: key});
    return b;
  }
  // Put a refused edit back into its (redrawn) field as unsaved typing:
  // its data-orig is now the server's value, so a blur / change posts it
  // with that as its base. Returns whether the field was found.
  // The last value each field posted (data-fk → value).
  const SENT = new Map();
  // Refused edits not posted yet, by data-fk: every redraw puts them back
  // (a later write's or the refresh's redraw must not wipe them either).
  const UNSAVED = new Map();
  // Leaving the page with a refused edit still unposted, or a write still
  // out, asks first (never drops a typed value silently).
  window.addEventListener('beforeunload', e => {
    if (UNSAVED.size || pending > 0) { e.preventDefault(); e.returnValue = ''; }
  });
  function reapply(fk, value) {
    const n = root.querySelector(`[data-fk="${CSS.escape(fk)}"]`);
    if (!n || value == null || n.disabled || n.readOnly) { UNSAVED.delete(fk); return false; }
    if (String(value) === n.dataset.orig) { UNSAVED.delete(fk); return 'same'; }
    n.value = String(value);
    if (n.value !== String(value)) { UNSAVED.delete(fk); return false; }   // a select without that option
    UNSAVED.set(fk, String(value));
    n.classList.add('est-unsaved');
    n.style.outline = '2px solid var(--orange, #E8822A)';
    n.title = 'Not saved yet — someone else changed this. Leave the field to save your value.';
    let fired = false;
    n.addEventListener('change', () => { fired = true; UNSAVED.delete(fk); }, {once: true});
    n.addEventListener('blur', () => {
      if (!fired && n.value !== n.dataset.orig) n.dispatchEvent(new Event('change'));
    }, {once: true});
    return true;
  }
  async function load() {
    const my = ++seq;
    const r = await fetch(BASE, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
    if (!r.ok || my !== seq) return;
    const d = await r.json();
    if (my !== seq) return;               // a write answered meanwhile (newer)
    S = d;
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
    // A write's redraw keeps the field someone moved on to: same key, and
    // anything typed there while the save was out.
    const a = document.activeElement;
    let keep = null;
    if (a && root.contains(a) && a.dataset && a.dataset.fk) {
      keep = {fk: a.dataset.fk, value: a.value, orig: a.dataset.orig, dirty: a.value !== a.dataset.orig};
      try { keep.sel = [a.selectionStart, a.selectionEnd]; } catch (e) { /* number inputs */ }
    }
    root.textContent = '';
    // Two zones, top to bottom: the LIVE budget the show is tracked
    // against, then the estimate builder (a planning tool that only
    // reaches the budget when locked / pulled live / "From the estimate").
    root.appendChild(renderBudget());
    const zone = el('section', {class: 'est-zone est-zone-builder', 'aria-label': 'Estimate builder'}, renderBuilderIntro());
    root.appendChild(zone);
    const est = S.estimate;
    if (!est) { zone.appendChild(renderEmpty()); restoreFocus(keep); reapplyAll(keep); return; }
    const draft = est.status === 'draft';
    const edit = CAN_EDIT && S.can_edit && draft;
    zone.appendChild(renderHead(est, draft));
    zone.appendChild(renderBasis(est, edit));
    if (edit) zone.appendChild(renderAdd());
    zone.appendChild(renderLines(edit));
    zone.appendChild(renderBottom(est, edit));
    restoreFocus(keep);
    reapplyAll(keep);
  }
  function reapplyAll(keep) {
    for (const [fk, v] of Array.from(UNSAVED)) if (!keep || keep.fk !== fk) reapply(fk, v);
  }

  function restoreFocus(keep) {
    if (!keep) return;
    const n = root.querySelector(`[data-fk="${CSS.escape(keep.fk)}"]`);
    if (!n) return;
    if (keep.dirty && keep.value !== n.dataset.orig) {
      // Keep the typing AND the value it was typed over (its base: a
      // change of that field by someone else is then still a conflict).
      // The browser fires no 'change' for a value set here, so post it on
      // blur when nothing else did — unless that very value is already on
      // its way (Chrome fires 'change' on the old field as the redraw
      // removes it).
      n.value = keep.value;
      n.dataset.orig = keep.orig == null ? '' : keep.orig;
      const fk = keep.fk;
      let fired = false;
      n.addEventListener('change', () => { fired = true; }, {once: true});
      n.addEventListener('blur', () => {
        if (!fired && n.value !== n.dataset.orig && SENT.get(fk) !== n.value) n.dispatchEvent(new Event('change'));
      }, {once: true});
    }
    n.focus();
    if (keep.sel && keep.sel[0] != null) { try { n.setSelectionRange(keep.sel[0], keep.sel[1]); } catch (e) { /* n/a */ } }
  }

  // ── budget ─────────────────────────────────────────────────────────
  const BUDGET_KEYS = [['total', 'Total production'], ['labor', 'Labor'], ['gear', 'In-house gear'],
                       ['rental', 'External rentals'], ['other', 'Other']];
  const STATUS_TEXT = {under: 'On budget', near: 'Near budget', over: 'Over budget'};

  function renderBudget() {
    const B = S.budget, edit = CAN_EDIT && S.can_edit;
    const card = el('section', {class: 'est-card est-budget est-zone est-zone-live', 'aria-label': 'Live budget'});
    const acts = el('div', {class: 'est-actions'});
    const head = el('div', {class: 'est-budget-head'},
      el('div', {class: 'est-zone-main'},
        el('div', {class: 'est-zone-title'},
          el('span', {class: 'est-badge est-badge-live', text: 'LIVE'}),
          el('span', {text: 'Show budget'}),
          B ? el('span', {class: 'est-chip' + (B.source === 'estimate' ? ' est-chip-est' : ''),
                          text: B.source === 'estimate' ? 'taken from the estimate' : 'entered by hand'}) : null),
        el('div', {class: 'est-zone-sub text-dim', text:
          'What this show is tracked against. Progress fills in on its own from the show\'s labor, gear and rentals as it gets advanced.'})),
      acts);
    card.appendChild(head);
    if (!B) {
      card.appendChild(el('p', {class: 'text-dim est-sub', text:
        'No budget yet. Put in the production budget — a total, or labor / gear / rentals / other — ' +
        'even when the number came from elsewhere, and this tab shows the show\'s progress toward it as it gets advanced.'}));
      if (edit) {
        acts.appendChild(el('button', {class: 'btn btn-primary btn-sm', type: 'button',
          onclick: () => bwrite('PUT', '', {})}, 'Set a budget'));
        if (S.estimate) acts.appendChild(el('button', {class: 'btn btn-ghost btn-sm', type: 'button',
          title: 'Copy the estimate\'s labor / gear / rentals / other (+ contingency) and its total',
          onclick: () => bwrite('POST', '/from-estimate', {})}, 'From the estimate'));
      }
      return card;
    }
    if (edit) {
      if (S.estimate) acts.appendChild(el('button', {class: 'btn btn-ghost btn-sm', type: 'button',
        onclick: () => { if (confirm('Replace this budget with the estimate\'s current totals?')) bwrite('POST', '/from-estimate', {replace: true}); }},
        'From the estimate'));
      acts.appendChild(el('button', {class: 'btn btn-ghost btn-sm', type: 'button',
        onclick: () => { if (confirm('Remove this show\'s budget?')) bwrite('DELETE', '', {}); }}, 'Remove'));
    }
    const body = el('div', {class: 'est-budget-body'});
    // Figures: an editor, or the values.
    const figs = el('div', {class: 'est-budget-figs'});
    for (const [k, label] of BUDGET_KEYS) {
      const v = B[k];
      if (edit) {
        const inp = el('input', {type: 'number', class: 'field-input field-input-sm est-bin', min: '0',
          max: '100000000', step: '0.01', placeholder: k === 'total' ? 'sum of the parts' : '—',
          value: v == null ? '' : String(v), 'data-fk': 'b:' + k, 'data-orig': v == null ? '' : String(v)});
        inp.addEventListener('change', () => bwrite('PUT', '', fieldBody(k, inp)));
        figs.appendChild(el('label', {class: 'est-f' + (k === 'total' ? ' est-bf-total' : '')},
          el('span', {class: 'est-f-l', text: label}), inp));
      } else if (v != null) {
        figs.appendChild(el('div', {class: 'est-f' + (k === 'total' ? ' est-bf-total' : '')},
          el('span', {class: 'est-f-l', text: label}), el('span', {class: 'est-bval', text: money(v)})));
      }
    }
    body.appendChild(figs);
    body.appendChild(el('div', {class: 'text-dim est-sub', text: B.overall == null
      ? 'No amounts yet — fill in a total, or any of the parts.'
      : `Overall budget ${money(B.overall)} — ${B.total != null ? 'the total production figure' : 'the sum of the parts set'}.` +
        (B.updated_by ? ` Last changed by ${B.updated_by}${B.updated_at ? ' on ' + when(B.updated_at) : ''}.` : '')}));
    if (edit) {
      const notes = el('textarea', {class: 'field-input est-notes', rows: '2', maxlength: '4000',
        placeholder: 'Where the number came from, what it covers…', 'data-fk': 'b:notes', 'data-orig': B.notes || ''});
      notes.value = B.notes || '';
      notes.addEventListener('change', () => bwrite('PUT', '', fieldBody('notes', notes)));
      body.appendChild(field('Notes', notes));
    } else if (B.notes) {
      body.appendChild(el('div', {class: 'est-notes-ro', text: B.notes}));
    }
    card.appendChild(body);
    card.appendChild(renderProgress(B));
    return card;
  }

  function progRow(label, p, cls) {
    const row = el('div', {class: 'est-prog' + (p.status ? ' est-prog-' + p.status : '') + (cls ? ' ' + cls : '')});
    const fig = p.actual == null
      ? `${money(p.budget)} budget · no actual to date`
      : `${money(p.actual)} of ${money(p.budget)}`;
    row.appendChild(el('div', {class: 'est-prog-top'},
      el('span', {class: 'est-prog-l', text: label}), el('span', {class: 'est-prog-n', text: fig})));
    const track = el('div', {class: 'est-prog-track', role: 'img',
      'aria-label': p.pct == null ? label : `${label}: ${p.pct}% of budget`});
    if (p.actual != null) {
      const w = p.pct == null ? (p.status === 'over' ? 100 : 0) : Math.max(0, Math.min(100, p.pct));
      const fill = el('div', {class: 'est-prog-fill'});
      fill.style.width = w + '%';
      track.appendChild(fill);
    }
    row.appendChild(track);
    if (p.actual != null) {
      const rem = p.remaining;
      row.appendChild(el('div', {class: 'est-prog-meta'},
        el('span', {class: 'est-prog-st', text: STATUS_TEXT[p.status] || ''}),
        el('span', {text: [p.pct == null ? null : `${p.pct}%`,
                           rem == null ? null : (rem >= 0 ? `${money(rem)} left` : `${money(-rem)} over`)]
                           .filter(Boolean).join(' · ')})));
    }
    return row;
  }

  function renderProgress(B) {
    const P = S.progress, A = S.actual;
    const box = el('div', {class: 'est-progress'});
    if (!P || !A || B.overall == null) return box;
    box.appendChild(el('div', {class: 'est-f-l', text: 'Progress to date'}));
    box.appendChild(progRow('Overall', P.overall, 'est-prog-overall'));
    for (const [k, label] of BUDGET_KEYS.slice(1)) {
      if (B[k] == null) continue;
      box.appendChild(progRow(label, P.parts[k]));
    }
    box.appendChild(el('p', {class: 'text-dim est-sub', text:
      (A.labor_basis === 'settled' ? 'Labor: settled actuals.' : 'Labor: scheduled crew estimate (the Labor tab) until the labor is settled.') +
      ' Gear and rentals: billed in-house gear and external rentals (incl. piano tunings billed on the invoice). Other has no actual to date.' +
      (A.labor == null ? ' The labor figure could not be worked out just now.' : '')}));
    return box;
  }

  function renderBuilderIntro() {
    return el('div', {class: 'est-zone-head'},
      el('div', {class: 'est-zone-title'},
        el('span', {class: 'est-badge est-badge-tool', text: 'PLANNING'}),
        el('span', {text: 'Estimate builder'})),
      el('div', {class: 'est-zone-sub text-dim', text:
        'Work out what the show should cost before it is advanced: labor blocks, external rentals and catalog gear, ' +
        'priced roughly with no dates needed. Nothing here books crew or gear or reaches an invoice. ' +
        'Its totals become the live budget above when the estimate is locked or the show is pulled live ' +
        '(unless the budget was typed in by hand), or any time with “From the estimate”.'}));
  }

  function renderEmpty() {
    const box = el('div', {class: 'est-empty'},
      el('h3', {text: 'No estimate yet'}),
      el('p', {class: 'text-dim', text:
        'Build a rough cost estimate from labor blocks (e.g. IATSE 7 LX / Carp / 2 Fly × hours × days), ' +
        'external rentals and catalog gear — no dates, times or venue needed. When the show goes live the ' +
        'numbers are locked as quoted and compared with the show as it gets advanced.'}));
    if (CAN_EDIT && S.can_edit) {
      box.appendChild(el('p', {class: 'text-dim', text:
        'Once started, attach the show\'s tech rider (or paste the Programming department\'s show description) ' +
        'so everyone knows what the estimate was built against.'}));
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
        el('div', {class: 'est-head-title'}, status, el('span', {text: draft ? 'Working estimate' : 'Quoted estimate'})),
        el('div', {class: 'est-head-sub text-dim', text: sub})),
      el('div', {class: 'est-head-total'},
        el('div', {class: 'est-total-label', text: draft ? 'Estimated total' : 'Quoted total'}),
        el('div', {class: 'est-total-amount', text: money(draft ? t.total : (est.locked_total != null ? est.locked_total : t.total))})),
      acts);
  }

  // ── built from (3.95.0): the tech rider, else Programming's description ──
  const BASIS_TEXT = {
    rider: 'Built from the tech rider',
    description: 'Built from the Programming description',
  };
  let uploading = false;
  function fileSize(n) {
    n = Number(n || 0);
    if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
    if (n >= 1024) return Math.round(n / 1024) + ' KB';
    return n + ' B';
  }
  function docRow(d, edit) {
    const link = el('a', {class: 'no-prefetch est-doc-name', href: `${BASE}/documents/${d.id}/download`,
      download: '', title: 'Download'}, d.file_name);
    const meta = [fileSize(d.file_size), 'uploaded ' + when(d.uploaded_at) + (d.uploaded_by ? ' by ' + d.uploaded_by : '')];
    if (d.removed) meta.push('removed ' + when(d.removed_at) + (d.removed_by ? ' by ' + d.removed_by : ''));
    const row = el('li', {class: 'est-doc' + (d.removed ? ' est-doc-removed' : '')},
      el('div', {class: 'est-doc-main'}, link, el('div', {class: 'text-dim est-sub', text: meta.join(' · ')})));
    const acts = el('div', {class: 'est-actions'},
      el('a', {class: 'btn btn-ghost btn-sm no-prefetch', href: `${BASE}/documents/${d.id}/download`, download: ''}, 'Download'));
    if (edit && !d.removed) {
      acts.appendChild(el('button', {class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => {
        if (confirm(`Remove “${d.file_name}” from this estimate? It is kept (listed under Removed) so the record of what the estimate was built from stays.`))
          write('POST', `/documents/${d.id}/archive`, {});
      }}, 'Remove'));
    }
    row.appendChild(acts);
    return row;
  }
  function uploadDoc(file) {
    const lim = S.doc_limits || {};
    if (lim.max_bytes && file.size > lim.max_bytes) {
      alert(`That file is too large (max ${Math.floor(lim.max_bytes / 1048576)} MB).`);
      return;
    }
    uploading = true; pending++; seq++;
    render();
    const run = queue.then(async () => {
      const fd = new FormData();
      fd.append('file', file);
      try {
        const r = await fetch(`${BASE}/documents`, {method: 'POST', headers: {'X-Requested-With': 'XMLHttpRequest'}, body: fd});
        const d = await r.json().catch(() => ({}));
        if (d.state) S = d.state;
        if (!r.ok) alert(d.error || (r.status === 413 ? 'That file is too large.' : 'The upload failed — please try again.'));
      } catch (e) {
        alert('Could not reach the server.');
      }
    }).finally(() => { pending--; uploading = false; render(); });
    queue = run.catch(() => null);
  }
  function renderBasis(est, edit) {
    const card = el('div', {class: 'est-card est-basis', 'aria-label': 'What this estimate is built from'},
      el('div', {class: 'est-card-h', text: 'Built from'}));
    const b = S.basis;
    card.appendChild(b
      ? el('div', {class: 'est-basis-status est-basis-ok', text: BASIS_TEXT[b] || ''})
      : el('div', {class: 'est-basis-status est-basis-warn', text: edit
          ? 'Not recorded yet — attach the rider or paste the Programming description.'
          : 'Not recorded — no tech rider attached and no Programming description.' +
            (est.status === 'locked' ? ' Reopen the estimate to add it.' : '')}));
    // Rider documents
    const docs = S.documents || [], gone = S.documents_removed || [];
    const sec = el('div', {class: 'est-basis-sec'}, el('div', {class: 'est-f-l', text: 'Tech rider'}));
    if (docs.length) {
      const ul = el('ul', {class: 'est-docs'});
      for (const d of docs) ul.appendChild(docRow(d, edit));
      sec.appendChild(ul);
    } else {
      sec.appendChild(el('div', {class: 'text-dim est-sub', text: 'No rider attached.'}));
    }
    if (edit) {
      const inp = el('input', {type: 'file', class: 'est-doc-input',
        accept: '.pdf,.doc,.docx,.xlsx,.xls,.ods,.csv,.txt,.png,.jpg,.jpeg'});
      inp.addEventListener('change', () => { const f = inp.files && inp.files[0]; if (f) uploadDoc(f); });
      const btn = el('button', {class: 'btn btn-ghost btn-sm', type: 'button', disabled: uploading,
        onclick: () => inp.click()}, uploading ? 'Uploading…' : (docs.length ? '+ Attach a revision' : '+ Attach the rider'));
      sec.appendChild(el('div', {class: 'est-add-row est-doc-add'}, btn, inp,
        el('span', {class: 'text-dim est-sub', text: (S.doc_limits && S.doc_limits.types ? 'Accepts ' + S.doc_limits.types + '.' : '')})));
    }
    if (gone.length) {
      const det = el('details', {class: 'est-docs-removed'},
        el('summary', {class: 'text-dim est-sub', text: `Removed (${gone.length})`}));
      const ul = el('ul', {class: 'est-docs'});
      for (const d of gone) ul.appendChild(docRow(d, false));
      det.appendChild(ul);
      sec.appendChild(det);
    }
    card.appendChild(sec);
    // Programming description
    const dsec = el('div', {class: 'est-basis-sec'});
    const label = 'Show description (from Programming)';
    const hint = 'Use when there is no tech rider: paste the description the estimate was built against.';
    if (edit) {
      const ta = el('textarea', {class: 'field-input est-notes est-basis-desc', rows: '4', maxlength: '20000',
        placeholder: hint, 'data-fk': 'e:basis_description', 'data-orig': est.basis_description || ''});
      ta.value = est.basis_description || '';
      ta.addEventListener('change', () => write('PUT', '', fieldBody('basis_description', ta)));
      dsec.append(el('label', {class: 'est-f'}, el('span', {class: 'est-f-l', text: label}), ta),
        el('div', {class: 'text-dim est-sub', text: hint}));
    } else {
      dsec.appendChild(el('div', {class: 'est-f-l', text: label}));
      dsec.appendChild(est.basis_description
        ? el('div', {class: 'est-notes-ro', text: est.basis_description})
        : el('div', {class: 'text-dim est-sub', text: 'None.'}));
    }
    card.appendChild(dsec);
    return card;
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
    const v = val == null ? '' : String(val);
    const inp = el('input', Object.assign({class: 'field-input field-input-sm est-in', value: v,
      'data-fk': `l:${l.id}:${key}`, 'data-orig': v}, attrs));
    inp.addEventListener('change', () => write('PUT', `/lines/${l.id}`, fieldBody(key, inp)));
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
      const sel = el('select', {class: 'field-input field-input-sm est-in', 'data-fk': `l:${l.id}:rate_basis`, 'data-orig': l.rate_basis},
        el('option', {value: 'flat'}, 'flat'), el('option', {value: 'day'}, 'per day'), el('option', {value: 'week'}, 'per week'));
      sel.value = l.rate_basis;
      sel.addEventListener('change', () => write('PUT', `/lines/${l.id}`, fieldBody('rate_basis', sel)));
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
      const days = numInput(est.days, {min: '1', max: '366', step: '1', style: 'width:80px',
        'data-fk': 'e:days', 'data-orig': est.days == null ? '' : String(est.days)});
      const cont = numInput(est.contingency_pct, {min: '0', max: '100', step: '0.5', style: 'width:80px',
        'data-fk': 'e:contingency_pct', 'data-orig': est.contingency_pct == null ? '' : String(est.contingency_pct)});
      days.addEventListener('change', () => write('PUT', '', fieldBody('days', days)));
      cont.addEventListener('change', () => write('PUT', '', fieldBody('contingency_pct', cont)));
      const notes = el('textarea', {class: 'field-input est-notes', rows: '3', maxlength: '5000', placeholder: 'Assumptions, scope, what is not included…',
        'data-fk': 'e:notes', 'data-orig': est.notes || ''});
      notes.value = est.notes || '';
      notes.addEventListener('change', () => write('PUT', '', fieldBody('notes', notes)));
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
        (c.labor_basis === 'settled' ? 'Now = the settled labor actuals' : 'Now = the Labor tab\'s labor estimate') +
        ', billed in-house gear and external rentals (incl. piano tunings billed on the invoice), as the show is advanced.'}));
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
    // Like for like: the difference covers only what has a "now" figure.
    // Other and contingency have none — listed, never in the difference.
    const d = nOk ? n - e : null;
    const untracked = !!(t.other || t.contingency);
    tbl.appendChild(el('tr', {class: 'est-tgrand'}, el('td', {text: untracked ? 'Labor + gear + rentals' : 'Total'}), el('td', {class: 'num', text: money(e)}),
      el('td', {class: 'num', text: nOk ? money(n) : '—'}),
      el('td', {class: 'num ' + (d > 0.005 ? 'est-over' : d < -0.005 ? 'est-under' : ''), text: d == null ? '—' : money(d)})));
    if (t.other) tbl.appendChild(el('tr', {}, el('td', {text: 'Other'}), el('td', {class: 'num', text: money(t.other)}), el('td', {class: 'num text-dim', text: 'not tracked'}), el('td')));
    if (t.contingency) tbl.appendChild(el('tr', {}, el('td', {text: 'Contingency'}), el('td', {class: 'num', text: money(t.contingency)}), el('td', {class: 'num text-dim', text: 'not tracked'}), el('td')));
    if (untracked) tbl.appendChild(el('tr', {class: 'est-tsub'}, el('td', {text: 'Estimate total'}), el('td', {class: 'num', text: money(t.total)}), el('td'), el('td')));
    card.appendChild(tbl);
    // 3.95.0: a locked estimate's IN-HOUSE gear (catalog items with no
    // external designation) can be copied to the show's real gear list,
    // once — each line through the ordinary Assets-tab add (show dates,
    // availability, pricing, approval). External rentals never copy: on a
    // show they are always the real vendor PDF.
    const gearN = S.lines.filter(l => l.kind === 'gear' && l.asset_type_id).length;
    if (est.status === 'locked' && gearN) {
      if (est.gear_copied_at) {
        card.appendChild(el('p', {class: 'text-dim est-sub', text: `Gear copied to the Assets tab on ${when(est.gear_copied_at)}.`}));
      } else if (CAN_EDIT && S.can_edit) {
        card.appendChild(el('div', {class: 'est-add-row'},
          el('button', {type: 'button', class: 'btn btn-ghost btn-sm', onclick: copyGear}, 'Copy gear to the Assets tab')));
      }
    }
    return card;
  }

  async function copyGear(ev) {
    const btn = ev && ev.currentTarget;
    const n = S.lines.filter(l => l.kind === 'gear' && l.asset_type_id).length;
    if (!confirm(`Add the estimate's ${n} in-house gear line(s) to the Assets tab over the show's dates? ` +
                 'Each goes through the normal add: availability is checked, priced from the rate card and the gear needs asset approval. ' +
                 'External rentals are not copied — add the vendor quote there.')) return;
    if (btn) btn.disabled = true;
    try {
      const d = await write('POST', '/copy-gear', {});
      if (!d || !d.gear) return;
      const ok = [], bad = [];
      for (const g of d.gear) {
        try {
          const r = await fetch(`/shows/${SID}/assets`, {method: 'POST', headers: H,
            body: JSON.stringify({asset_type_id: g.asset_type_id, quantity: g.quantity})});
          const j = await r.json().catch(() => ({}));
          if (r.ok && j.success !== false) ok.push(g.label);
          else bad.push(`${g.label}: ${j.error || 'could not be added'}`);
        } catch (e) { bad.push(`${g.label}: network error`); }
      }
      if (!ok.length) await write('POST', '/copy-gear', {release: d.claim});
      alert(`${ok.length} gear line(s) added to the Assets tab.` +
            (bad.length ? `\n\nNot added (add them on the Assets tab):\n• ${bad.slice(0, 20).join('\n• ')}` : '') +
            (!ok.length ? '\n\nNothing was added, so you can try again.' : ''));
    } finally { if (btn) btn.disabled = false; }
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
    if (!loaded || document.hidden || !pane.classList.contains('active') || pending) return;
    if (pane.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
    const my = ++seq;
    const r = await fetch(BASE, {headers: {'X-Requested-With': 'XMLHttpRequest'}}).catch(() => null);
    if (!r || !r.ok || my !== seq) return;
    const d = await r.json().catch(() => null);
    if (!d || my !== seq || pending) return;
    // Never step back: a reply older than what a write already returned.
    const older = (x, y) => x && y && x.id === y.id && (y.rev || 0) < (x.rev || 0);
    if (S && (older(S.estimate, d.estimate) || older(S.budget, d.budget))) return;
    const oldRev = S && S.estimate ? S.estimate.rev : null, newRev = d.estimate ? d.estimate.rev : null;
    const oldB = S && S.budget ? S.budget.rev : null, newB = d.budget ? d.budget.rev : null;
    if (oldRev !== newRev || !!(S && S.estimate) !== !!d.estimate || oldB !== newB || !!(S && S.budget) !== !!d.budget) {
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
