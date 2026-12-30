/*
  3·2·1→Theater
  © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
  MIT Licensed — see LICENSE for details.

  Budget & Estimate tab → "Past shows": the search, up to 3 past shows beside
  the estimate, and the copy of selected items into it (estimates_past.py;
  every amount comes from the server, the copy sends ids only). estimates.js
  makes ONE panel (window.EstPast(ctx)), puts it back after each redraw and
  calls paint(): the search fields stay the same nodes, so typing survives.
  DOM is built with textContent only.
*/
window.EstPast = function (ctx) {
  'use strict';
  const {el, money, field, write, state, editable, base} = ctx;
  const MAX = 3;
  const WHY = {both: 'Same name and company', name: 'Similar name', group: 'Same company'};
  let R = null;            // the search answer on the screen
  let open = [];           // compared shows, in the order picked: {id, d, picks}
  let seq = 0, timer = null, started = false, msg = '';

  const plural = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
  const dates = s => s.start === s.end ? s.start : `${s.start} to ${s.end}`;
  const span = s => `${dates(s)} · ${plural(s.days, 'day')} · ${plural(s.performances, 'performance')}`;

  // ── search ─────────────────────────────────────────────────────────
  const group = el('select', {class: 'field-input field-input-sm', onchange: () => { find.value = ''; search(); }});
  const name = el('input', {type: 'text', class: 'field-input field-input-sm', maxlength: '300', oninput: () => later(false)});
  const find = el('input', {type: 'search', class: 'field-input field-input-sm', maxlength: '100',
    placeholder: 'Any past show…', oninput: () => later(true)});
  const list = el('div', {class: 'est-past-list', 'aria-live': 'polite'});
  const cards = el('div', {class: 'est-past-cards'});
  const node = el('section', {class: 'est-card est-past', 'aria-label': 'Past shows'},
    el('div', {class: 'est-card-h', text: 'Past shows'}),
    el('div', {class: 'est-sub text-dim', text: 'Compare this estimate with the settlement of past shows. The search does not change this show.'}),
    el('div', {class: 'est-add-row'}, field('Performance company', group), field('Show name', name), field('Or find a show', find)),
    list, cards);

  function later(byHand) {
    if (!byHand) find.value = '';
    clearTimeout(timer);
    timer = setTimeout(() => search(), 350);
  }
  async function get(path) {
    const r = await fetch(base + path, {headers: {'X-Requested-With': 'XMLHttpRequest'}}).catch(() => null);
    const d = r ? await r.json().catch(() => ({})) : {};
    return r && r.ok ? d : {error: d.error || 'Cannot load the past shows. Try again.'};
  }
  async function search(first) {
    clearTimeout(timer);
    const my = ++seq, q = find.value.trim();
    msg = 'Searching…'; drawList();
    const d = await get('/past' + (q ? `?q=${encodeURIComponent(q)}`
      : first ? '' : `?name=${encodeURIComponent(name.value)}&group=${encodeURIComponent(group.value)}`));
    if (my !== seq) return;
    msg = d.error || '';
    if (!d.error) {
      R = d;
      if (first) {
        name.value = d.name;
        const opts = d.groups.includes(d.group) || !d.group ? d.groups : [d.group, ...d.groups];
        group.append(el('option', {value: ''}, 'No company'), ...opts.map(g => el('option', {value: g}, g)));
        group.value = d.group;
      }
    }
    drawList();
  }

  function drawList() {
    list.textContent = '';
    if (msg) { list.appendChild(el('p', {class: 'text-dim est-none', text: msg})); return; }
    if (!R) return;
    if (!R.shows.length) {
      list.appendChild(el('p', {class: 'text-dim est-none', text: find.value.trim() ? 'No past show has this name.'
        : 'No past show agrees with this company or name. To select a show yourself, use the third field.'}));
      return;
    }
    const ul = el('ul', {class: 'est-docs'});
    for (const s of R.shows) {
      const on = open.some(o => o.id === s.id), f = s.figures;
      ul.appendChild(el('li', {class: 'est-doc'},
        el('div', {class: 'est-doc-main'},
          el('div', {class: 'est-doc-name'}, s.name, s.why ? el('span', {class: 'est-chip', text: WHY[s.why]}) : null),
          el('div', {class: 'est-sub text-dim', text: [span(s), s.venue, s.group].filter(Boolean).join(' · ')})),
        el('div', {class: 'est-past-total'}, f.total == null ? el('span', {class: 'est-sub text-dim', text: 'Labor not settled'}) : money(f.total)),
        el('button', {type: 'button', class: 'btn btn-ghost btn-sm', 'aria-pressed': String(on), disabled: !on && open.length >= MAX,
          title: !on && open.length >= MAX ? `You can compare a maximum of ${MAX} shows.` : null,
          onclick: () => on ? close(s.id) : show(s.id)}, on ? 'Remove' : 'Compare')));
    }
    list.appendChild(ul);
    if (R.total > R.shows.length) {
      list.appendChild(el('p', {class: 'est-sub text-dim', text:
        `The list shows ${R.shows.length} of ${R.total} past shows. To see others, make the name more accurate.`}));
    }
  }

  // ── compare ────────────────────────────────────────────────────────
  function close(id) { open = open.filter(o => o.id !== id); drawList(); drawCards(); }
  async function show(id) {
    if (open.length >= MAX || open.some(o => o.id === id)) return;
    const o = {id, d: null, picks: {labor: false, gear: new Set(), rentals: new Set(), external_labor: new Set()}};
    open.push(o); drawList(); drawCards();
    const d = await get(`/past/${id}`);
    if (!open.includes(o)) return;
    if (d.error) { alert(d.error); close(id); return; }
    o.d = d; drawCards();
  }

  // Our gear on an internal group's show had a value but no charge, and the
  // estimate counts gear at its value: no gear difference then, and the total
  // difference leaves the gear out.
  function compareTable(f) {
    const S = state(), t = S && S.estimate ? S.totals : null, free = f.savings != null;
    const body = el('tbody');
    const row = (label, mine, past, o) => {
      o = o || {};
      const diff = mine == null || past == null || o.noDiff ? null : Math.round((mine - past - (o.less || 0)) * 100) / 100;
      body.appendChild(el('tr', {class: o.cls},
        el('td', {text: label}),
        el('td', {class: 'num', text: money(mine)}), el('td', {class: 'num', text: o.text || money(past)}),
        el('td', {class: 'num', text: diff == null ? '—' : (diff > 0 ? '+' : '') + money(diff)})));
      if (o.sub) body.appendChild(el('tr', {class: 'est-past-sub'}, el('td', {colspan: '4', class: 'est-sub text-dim', text: o.sub})));
    };
    row('Labor', t && t.labor, f.labor, {text: f.labor == null ? 'Not settled' : null,
      sub: f.external_labor ? `Past show: ${money(f.external_labor)} of external labor` : null});
    row('In-house gear', t && t.gear, f.gear, {noDiff: free,
      sub: free ? `Past show: internal company. Savings of ${money(f.savings)}, not charged` : null});
    row('External rentals', t && t.rental, f.rental);
    if (t && (t.other || t.contingency)) row('Other and contingency', t.other + t.contingency, null);
    row('Total', t && t.total, f.total, {cls: 'est-tgrand', less: free && t ? t.gear : 0,
      sub: free && t && t.gear && f.total != null ? 'The difference does not include the in-house gear, because the past show had no charge for it.' : null});
    return el('table', {class: 'est-totals'},
      el('thead', {}, el('tr', {class: 'est-th'}, el('td'), el('td', {class: 'num', text: 'Estimate'}),
        el('td', {class: 'num', text: 'Past show'}), el('td', {class: 'num', text: 'Difference'}))), body);
  }

  // Which items of this past show the estimate has already.
  const copied = ref => ((state() || {}).lines || []).some(l => l.source_ref === ref);

  function drawCards() {
    cards.textContent = '';
    if (open.length) {
      cards.appendChild(el('p', {class: 'est-sub text-dim est-past-wide', text:
        'Difference = the estimate minus the past show. Compare the number of days also.'}));
    }
    for (const o of open) cards.appendChild(card(o));
  }

  function card(o) {
    const d = o.d, S = state(), edit = editable();
    if (!d) return el('div', {class: 'est-past-card'}, el('span', {class: 'text-dim', text: 'Loading…'}));
    const p = o.picks;
    const copy = el('button', {type: 'button', class: 'btn btn-primary btn-sm', onclick: () => bring(o)}, 'Copy to the estimate');
    const n = () => (p.labor ? 1 : 0) + p.gear.size + p.rentals.size + p.external_labor.size;
    const sync = () => { copy.disabled = !n(); copy.textContent = n() ? `Copy ${plural(n(), 'item')} to the estimate` : 'Copy to the estimate'; };
    // One row that can be copied: a checkbox when the estimate is open.
    const pick = (ref, on, set, main, sub, cost, no) => {
      const box = edit && !no ? el('input', {type: 'checkbox', checked: on, onchange: e => { set(e.target.checked); sync(); }}) : null;
      const has = copied(`past:${o.id}:${ref}`);
      return el('li', {}, el('label', {}, box,
        el('span', {class: 'est-past-item'}, main,
          sub ? el('span', {class: 'est-sub text-dim', text: ` ${sub}`}) : null,
          has ? el('span', {class: 'est-chip', text: 'In the estimate'}) : null,
          no ? el('span', {class: 'est-chip', text: no}) : null),
        el('span', {class: 'num', text: cost})));
    };
    const many = (kind, items, sub, cost, no) => items.map(i => pick(`${kind}:${i.id}`, p[kind].has(i.id),
      v => v ? p[kind].add(i.id) : p[kind].delete(i.id), i.name || '(no description)', sub(i), cost(i), no && no(i)));
    const part = (title, rows, note) => !rows.length ? null : el('details', {open: true},
      el('summary', {text: title}), note ? el('div', {class: 'est-sub text-dim', text: note}) : null, el('ul', {class: 'est-past-items'}, rows));

    const box = el('div', {class: 'est-past-card'},
      el('div', {class: 'est-past-head'},
        el('div', {class: 'est-doc-main'},
          el('a', {class: 'est-doc-name', href: `/shows/${o.id}?tab=postnotes`, target: '_blank', rel: 'noopener', text: d.name}),
          el('div', {class: 'est-sub text-dim', text: [span(d), d.group].filter(Boolean).join(' · ')})),
        el('button', {type: 'button', class: 'btn btn-xs btn-ghost', 'aria-label': 'Remove from the comparison', onclick: () => close(o.id)}, '✕')),
      compareTable(d.figures));
    if (d.figures.labor == null) {
      box.appendChild(el('div', {class: 'est-basis-status est-basis-warn', text:
        'Labor not settled. The app cannot show the labor or the total of this past show.'}));
    } else {
      const hl = d.figures.house_labor;
      box.appendChild(part('House crew', [
        ...d.positions.map(r => el('li', {}, el('span', {class: 'est-past-item'}, r.position,
          el('span', {class: 'est-sub text-dim', text: r.people == null ? '' :
            ` ${plural(r.people, 'person').replace('persons', 'people')} · ${r.hours} h` + (r.ot_hours ? ` (${r.ot_hours} h overtime)` : '')})),
          el('span', {class: 'num', text: money(r.cost)}))),
        ...(hl > 0 ? [pick('labor', p.labor, v => { p.labor = v; }, 'All house labor', edit ? 'as one flat fee' : '', money(hl))] : [])])
        || el('div', {class: 'est-sub text-dim', text: 'No house crew.'}));
    }
    box.append(...[
      part('External labor', many('external_labor', d.external_labor, i => i.vendor, i => money(i.cost))),
      part('In-house gear', many('gear', d.gear, i => `× ${i.quantity} · ${plural(i.days, 'day')}`, i => money(i.cost),
        i => i.can_copy ? null : 'Cannot copy: not in the catalog'),
        (d.figures.savings == null ? '' : 'This is the value of the gear. It was not charged. ') +
        (edit ? 'A copy keeps the quantity and the days of the past show. It uses the rates in the catalog, not the past price.' : '')),
      part('External rentals', many('rentals', d.rentals, i => i.vendor, i => money(i.cost)))].filter(Boolean));
    if (edit) { sync(); box.appendChild(el('div', {}, copy)); }
    else box.appendChild(el('div', {class: 'est-sub text-dim', text: !S || !S.estimate ? 'To copy items, start an estimate first.'
      : S.estimate.status !== 'draft' ? 'The estimate is locked. You cannot copy items.' : 'You can only look at this estimate.'}));
    return box;
  }

  async function bring(o) {
    const p = o.picks, picks = {labor: p.labor};
    const refs = p.labor ? ['labor'] : [];
    for (const k of ['gear', 'rentals', 'external_labor']) {
      picks[k] = Array.from(p[k]);
      refs.push(...picks[k].map(i => `${k}:${i}`));
    }
    const twice = refs.filter(r => copied(`past:${o.id}:${r}`)).length;
    if (twice && !confirm(`${plural(twice, 'item')} of this selection ${twice === 1 ? 'is' : 'are'} in the estimate. Copy again?`)) return;
    const d = await write('POST', '/past/import', {source_show_id: o.id, picks, again: twice > 0});
    if (!d) return;
    p.labor = false; p.gear.clear(); p.rentals.clear(); p.external_labor.clear();
    drawCards();
    if (d.skipped && d.skipped.length) {
      alert(`The app added ${plural(d.added, 'line')}.\n\nNot copied:\n` + d.skipped.map(s => `• ${s.name}: ${s.reason}`).join('\n'));
    }
  }

  return {node, paint() {
    if (!started) { started = true; search(true); }
    drawCards();
  }};
};
