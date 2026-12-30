/* Fire Watch (fire_watch_module.py). Two places, one script:
   - the request panel on the show page (#fire-watch-list, Advance tab)
   - the Fire Watch column of External Services (#fw-list): list, manage /
     house dialog, form + send dialog, settings.
   Every rule is the server's; this file shows it before the click. The DOM is
   built with h() (textContent only — watch text is user data). Money
   and times shown before a save mirror _price / _time of the module. */
(function () {
  'use strict';
  /* A redraw during a click moves the button away from the pointer: wait for its
     end. On touch, the browser sends the blur between pointerup and click, so
     the click is the end; the timer is for a press that makes no click. */
  let pointer = false, timer = 0, waiting = [];
  const released = () => { clearTimeout(timer); pointer = false; const w = waiting; waiting = []; w.forEach(fn => fn()); };
  const releaseIn = ms => { clearTimeout(timer); timer = setTimeout(released, ms); };
  document.addEventListener('pointerdown', () => { clearTimeout(timer); pointer = true; }, true);
  document.addEventListener('pointerup', e => releaseIn(e.pointerType === 'mouse' ? 50 : 400), true);
  document.addEventListener('pointercancel', () => releaseIn(0), true);
  document.addEventListener('click', () => { if (pointer) releaseIn(0); }, true);
  const afterClick = fn => { if (pointer) waiting.push(fn); else fn(); };
  const $ = id => document.getElementById(id);
  const RO = !!window.READONLY_VIEW;
  const OPEN = ['requested', 'seen', 'sent'];
  const EXT = '/external-services';

  // ── small helpers ──
  function h(tag, attrs) {
    const n = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (v === null || v === undefined || v === false) return;
      if (k === 'text') n.textContent = v;
      else if (k === 'class') n.className = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'readOnly' || k === 'hidden') n[k] = v;
      else n.setAttribute(k, v === true ? '' : v);
    });
    for (let i = 2; i < arguments.length; i++) {
      [].concat(arguments[i]).forEach(c => { if (c !== null && c !== undefined && c !== false) n.append(c); });
    }
    return n;
  }
  const btn = (text, cls, fn, title) => h('button', {type: 'button', class: 'btn ' + cls, text, onclick: fn, title});
  const money = v => v === null || v === undefined ? '' : '$' + Number(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
  const toast = m => window.showSaveToast ? showSaveToast(m) : null;

  async function api(url, method, body) {
    try {
      const r = await fetch(url, {method: method || 'GET', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest'},
        body: body === undefined ? undefined : JSON.stringify(body)});
      const d = await r.json().catch(() => ({}));
      if (!r.ok && !d.error) d.error = 'The server did not accept this. Load the page again and try again.';
      return {ok: r.ok, status: r.status, d};
    } catch (e) {
      return {ok: false, status: 0, d: {error: 'The server did not answer. Try again.'}};
    }
  }

  const utc = (iso, hm) => { const [y, m, d] = iso.split('-').map(Number), [a, b] = (hm || '00:00').split(':').map(Number);
    return Date.UTC(y, m - 1, d, a, b); };
  const okDate = v => /^\d{4}-\d{2}-\d{2}$/.test(v || '') && !isNaN(utc(v));
  const dayDiff = (a, b) => Math.round((utc(a) - utc(b)) / 864e5);
  const dayText = (iso, year) => new Date(utc(iso)).toLocaleDateString('en-US',
    Object.assign({timeZone: 'UTC', weekday: 'short', month: 'short', day: 'numeric'}, year === false ? {} : {year: 'numeric'}));
  const stamp = v => { const d = v && parseServerTime(v);
    return d && !isNaN(d) ? d.toLocaleString([], {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}) : ''; };

  const hm = d => d.toISOString().slice(11, 16);
  const isoOf = d => d.toISOString().slice(0, 10);

  // ── times: {date, start, end}; an end at or before the start is the next day ──
  const span = t => { const a = utc(t.date, t.start), b = utc(t.date, t.end); return [a, b > a ? b : b + 864e5]; };
  const whole = t => okDate(t.date) && !!t.start && !!t.end;
  const hoursOf = t => { const [a, b] = span(t); return (b - a) / 36e5; };
  const spanText = t => `${t.start}–${t.end}${t.end <= t.start ? ' (next day)' : ''}`;
  const keyOf = ts => ts.map(t => `${t.date} ${t.start}-${t.end}`).join('\n');
  const byStart = (a, b) => span(a)[0] - span(b)[0];
  const num2 = n => String(Math.round(n * 100) / 100);
  const daysOf = ts => [...new Set(ts.map(t => t.date))];
  const sumText = ts => `${plural(ts.length, 'time')} on ${plural(daysOf(ts).length, 'day')}, `
    + `${num2(ts.reduce((n, t) => n + hoursOf(t), 0))} hours`;
  const datesText = w => dayText(w.watch_date, w.last_date === w.watch_date ? undefined : false)
    + (w.last_date === w.watch_date ? '' : ' – ' + dayText(w.last_date));
  const has = (ts, at) => ts.some(t => { const [a, b] = span(t), x = utc(at.slice(0, 10), at.slice(11)); return x >= a && x < b; });
  const otherTimes = (ws, w) => ws.filter(o => o.status !== 'cancelled' && !(w && o.id === w.id)).flatMap(o => o.times);
  // Suggestions with a moment (the start of a show…) that no time includes.
  const missing = (plan, ts) => plan.items.filter(i => i.at.some(m => !has(ts, m)));
  const schedLink = w => h('a', {class: 'btn btn-xs btn-ghost no-prefetch', href: `/fire-watches/${w.id}/schedule.pdf`, target: '_blank',
    text: 'Schedule PDF', title: 'The fire watch schedule for the fire inspectors'});
  // The times day by day, folded when there is more than one.
  function timesNode(w) {
    if (w.times.length === 1) return null;
    return h('details', {class: 'fw-times'}, h('summary', {text: 'See all times'}),
      daysOf(w.times).map(d => h('div', null, h('strong', {text: dayText(d, false)}), ' ',
        h('span', {class: 'fw-time', text: w.times.filter(t => t.date === d).map(spanText).join(', ')}))));
  }

  const extraHours = (ts, rates) => ts.reduce((n, t) => n + Math.max(0, Math.ceil(hoursOf(t)) - rates.base_hours), 0);
  const costBlocks = (ts, rates) => ts.reduce((n, t) => n + Math.ceil(hoursOf(t) / rates.base_hours), 0);
  /* {type, mode, permit, first, hour, watch, cost, why} as the server will calculate
     it. `w` = the saved watch or null; `manager` = a day that is added now does
     not start the notice again; `fresh` = read the amounts of today's settings. */
  function price(v, w, rates, manager, fresh) {
    if (w && !fresh && !w.cost_override && keyOf(v.times) === keyOf(w.times)) {
      return {type: w.rate_type, mode: w.price_mode, permit: w.permit_amount, first: w.first_amount, hour: w.hour_amount,
        watch: w.watch_cost, cost: w.cost, why: w.rate_why, old: w.cost !== null && w.permit_amount === null};
    }
    const from = w && (w.notices[v.times[0].date] || (manager && w.notice_date)) || rates.today;
    const n = dayDiff(v.times[0].date, from);
    const type = n <= rates.cutoff_days ? 'short' : 'standard';
    const kept = (old, now) => w && !fresh && old !== null ? old : now;
    const permit = kept(w && w.rate_type === type ? w.permit_amount : null, rates['permit_' + type]);
    const first = kept(w && w.first_amount, rates.rate_first);
    // The mode goes with the amount: a watch with no amount takes the setting's.
    const mode = w && !fresh && w.first_amount !== null ? w.price_mode : rates.price_mode, block = mode === 'block';
    const hour = block ? null : kept(w && w.hour_amount, rates.rate_hour);
    const more = block ? 0 : extraHours(v.times, rates), base = block ? costBlocks(v.times, rates) : v.times.length;
    const watch = first === null || (more && hour === null) ? null : Math.round((base * first + more * (hour || 0)) * 100) / 100;
    const when = n < 0 ? 'The date is before the request date' : n === 0 ? 'Same day' : `${plural(n, 'day')} before`;
    return {type, mode, permit, first, hour, watch, cost: permit === null || watch === null ? null : Math.round((permit + watch) * 100) / 100,
            why: `${when}: ${type === 'short' ? 'short-notice' : 'standard'} permit`};
  }
  // "Special effects permit $150.00 + fire watch $657.00 (2 times × $292.00 + 1 hour × $73.00)."
  function costText(p, times, rates) {
    if (p.old) return 'This cost uses the rates from before the special effects permit.';
    if (p.cost === null) return 'A price is not set in Settings. The cost stays empty.';
    const block = p.mode === 'block', more = block ? 0 : extraHours(times, rates);
    return `Special effects permit ${money(p.permit)} + fire watch ${money(p.watch)} (${block
      ? plural(costBlocks(times, rates), 'block') + ` of ${rates.base_hours} hours` : plural(times.length, 'time')} × ${money(p.first)}`
      + (more ? ` + ${plural(more, 'hour')} × ${money(p.hour)}` : '') + ').';
  }

  const chip = w => h('span', {class: 'piano-status piano-status-' + w.status, text: w.status_label});
  const houseTag = () => h('span', {class: 'piano-house-tag', title: 'Not for a show', text: '🏠 House'});
  const effectsOf = (text, sep) => (text || '').split(sep).map(x => x.trim()).filter(Boolean);

  const costSub = w => w.cost_override || w.watch_cost === null ? '' : `Permit ${money(w.permit_amount)} + times ${money(w.watch_cost)}`;

  // ── dialog ──
  /* {el, body, foot, close}. A click on the shade or × asks first when
     `dirty()` says that there is typed text. */
  function dialog(title, opts) {
    opts = opts || {};
    const last = document.activeElement;
    const body = h('div', {class: 'modal-body'}), foot = h('div', {class: 'modal-footer fw-foot'});
    const id = 'fw-t' + Date.now() + Math.random().toString(36).slice(2, 6);
    const el = h('div', {class: 'modal-overlay fw-modal', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': id});
    const x = {el, body, foot, close() {
      el.remove(); document.removeEventListener('keydown', key);
      if (opts.onclose) opts.onclose();
      if (last && last.isConnected) last.focus();
    }, leave() {
      if (opts.dirty && opts.dirty() && !confirm('Close this dialog? Your changes are not saved.')) return;
      x.close();
    }};
    function key(e) {
      if (e.key !== 'Escape' || el !== [...document.querySelectorAll('.fw-modal')].pop()) return;
      e.stopPropagation(); x.leave();
    }
    el.append(h('div', {class: 'modal-card fw-card' + (opts.wide ? ' fw-card-wide' : opts.roomy ? ' fw-card-roomy' : '')},
      h('div', {class: 'modal-header'}, h('span', {id, text: title}),
        h('button', {type: 'button', class: 'modal-close', 'aria-label': 'Close', text: '×', onclick: () => x.leave()})),
      body, foot));
    let down = null;                       // a text selection that ends on the shade is not a click on it
    el.addEventListener('mousedown', e => { down = e.target; });
    el.addEventListener('click', e => { if (e.target === el && down === el) x.leave(); });
    document.addEventListener('keydown', key);
    document.body.append(el);
    const f = el.querySelector(opts.focus || '.modal-body input:not([type=hidden]), .modal-body select');
    if (f) f.focus();
    return x;
  }

  let _uid = 0;
  function field(label, input, opts) {
    const id = 'fwf' + (++_uid), o = opts || {};
    input.id = id;
    if (!/^(checkbox|radio)$/.test(input.type)) input.classList.add('field-input');
    if (RO) { if (input.tagName === 'SELECT') input.disabled = true; else input.readOnly = true; }
    return h('div', {class: 'field-group' + (o.wide ? ' fw-wide' : '')},
      h('label', {class: 'field-label', for: id, text: label}), input, o.extra, o.hint && h('p', {class: 'fw-hint', text: o.hint}));
  }
  function select(options, value) {
    const s = h('select', null, options.map(([v, t]) => h('option', {value: v, text: t})));
    s.value = value;
    return s;
  }

  // ── the fields of a watch: one copy for the PM, manager and house dialogs ──
  /* ctx = {effects, sep, venues, rates, manager, house}. onchange runs after
     each edit. values() = what is on screen; changes() = only what differs from
     the saved watch; problem() = the first missing value. setPlan(plan, others)
     shows the suggestions of the show (`plan` of GET /shows/<id>/fire-watches);
     others = the times of its other watches. */
  function watchFields(w, start, ctx, onchange) {
    const v0 = w || start, R = ctx.rates;
    const rows = [], list = h('div', {class: 'fw-times-rows'}), offer = h('div', {class: 'fw-offer', hidden: true});
    let plan = null, others = [], drawn = '';
    // A start with no end gets an end; also called before the rows are read.
    const fill = () => rows.forEach(r => { const x = laborTimeHHMM(r.start.value);
      if (!r.auto || !x || r.end.value.trim()) return;
      r.auto = false;
      r.end.value = hm(new Date(utc('2000-01-01', x) + R.base_hours * 36e5));
      if (document.activeElement === r.end) r.end.select(); });
    const read = r => ({date: r.date.value, start: laborTimeHHMM(r.start.value) || '', end: laborTimeHHMM(r.end.value) || ''});
    const used = r => r.start.value.trim() || r.end.value.trim();
    // An empty row is not a time; the last one that is left must be filled.
    const live = () => { const u = rows.filter(used); return u.length ? u : rows.slice(0, 1); };
    const good = () => rows.map(read).filter(whole).sort(byStart);

    function addRow(t, focus) {
      const r = {date: h('input', {type: 'date', class: 'field-input', 'aria-label': 'Date', value: t.date || '', readOnly: RO})};
      ['start', 'end'].forEach(k => {
        const i = r[k] = h('input', {type: 'text', class: 'field-input', maxlength: 8, autocomplete: 'off', value: t[k] || '', readOnly: RO,
          placeholder: k === 'start' ? 'Start 18:30' : 'End 22:30', 'aria-label': k === 'start' ? 'Start time' : 'End time'});
        i.addEventListener('blur', () => {
          const x = laborTimeHHMM(i.value); if (x) i.value = x;
          if (k === 'start' && x) r.auto = true;
          afterClick(() => { fill(); api_.paint(); });
        });
      });
      r.info = h('span', {class: 'fw-time-i'});
      r.row = h('div', {class: 'fw-time-row'}, r.date, r.start, r.end, r.info, RO ? null :
        h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: '×', title: 'Remove this time', 'aria-label': 'Remove this time',
          onclick: () => { rows.splice(rows.indexOf(r), 1); if (!rows.length) addRow({date: r.date.value}); draw(); add.focus(); }}));
      [r.date, r.start, r.end].forEach(el => el.addEventListener('input', () => api_.paint()));
      rows.push(r);
      if (focus) { draw(); (r.date.value ? r.start : r.date).focus(); }
      return r;
    }
    // Rows in the order of time; rows that are not complete stay last.
    function draw() {
      const key = r => { const t = read(r); return whole(t) ? span(t)[0] : Infinity; };
      rows.sort((a, b) => { const x = key(a), y = key(b); return x === y ? 0 : x < y ? -1 : 1; });
      list.replaceChildren(...rows.map(r => r.row));
      api_.paint();
    }
    /* Add times. One that overlaps a time in the list makes that time longer
       (join) or stays out. Returns the number that stayed out. */
    function addTimes(ts, join) {
      let out = 0;
      fill();
      ts.forEach(t => {
        const [a, b] = span(t), hit = rows.filter(r => { const x = read(r); if (!whole(x)) return false; const s = span(x); return a < s[1] && b > s[0]; });
        if (!hit.length && rows.length < R.max_times) { addRow(t); return; }
        const all = hit.map(r => span(read(r))), lo = Math.min(a, ...all.map(s => s[0])), hi = Math.max(b, ...all.map(s => s[1]));
        if (!join || !hit.length || hi - lo > 864e5) { out++; return; }
        hit.slice(1).forEach(r => rows.splice(rows.indexOf(r), 1));
        const d = new Date(lo);
        hit[0].date.value = isoOf(d); hit[0].start.value = hm(d); hit[0].end.value = hm(new Date(hi));
      });
      for (let i = rows.length - 1; i >= 0 && rows.length > 1; i--) if (!used(rows[i])) rows.splice(i, 1);
      draw();
      return out;
    }
    const add = btn('+ Add a time', 'btn-xs btn-ghost', () => {
      fill();
      if (rows.length >= R.max_times) { alert(`A fire watch can have a maximum of ${R.max_times} times.`); return; }
      const last = rows.map(read).filter(t => okDate(t.date)).pop();
      addRow({date: last ? last.date : ''}, true);
    });
    const copyBox = h('div', {class: 'fw-copy', hidden: true});
    const copy = btn('Copy a day to more dates…', 'btn-xs btn-ghost', () => { copyBox.hidden = !copyBox.hidden; if (!copyBox.hidden) drawCopy(true); });
    let copyDays = null;                   // keeps the list of days in step while the box is open
    function drawCopy(focus) {
      copyDays = null;
      const ds = daysOf(good());
      if (!ds.length) { copyBox.replaceChildren(h('p', {class: 'fw-hint', text: 'Enter a time first. Then you can copy its day.'})); return; }
      const day = select([], '');
      copyDays = () => { const d2 = daysOf(good()), v = day.value; if (keyDays === d2.join()) return; keyDays = d2.join();
        day.replaceChildren(...d2.map(d => h('option', {value: d, text: dayText(d, false)}))); day.value = d2.includes(v) ? v : d2[0] || ''; };
      let keyDays = '';
      copyDays();
      const from = h('input', {type: 'date', value: isoOf(new Date(utc(ds[ds.length - 1]) + 864e5))});
      const to = h('input', {type: 'date', value: plan && plan.to > from.value ? plan.to : from.value});
      const dark = plan && plan.dark.length ? h('input', {type: 'checkbox', checked: true}) : null;
      const go = btn('Copy', 'btn-xs btn-primary', () => {
        if (!okDate(from.value) || !okDate(to.value) || to.value < from.value) { alert('Select the first date and the last date. The last date cannot be before the first date.'); from.focus(); return; }
        const src = good().filter(t => t.date === day.value), ts = [];
        if (!src.length) { alert('This day has no complete time now. Select a different day.'); drawCopy(true); return; }
        for (let u = utc(from.value), n = 0; u <= utc(to.value) && n < 400; u += 864e5, n++) {
          const d = isoOf(new Date(u));
          if (d === day.value || (dark && dark.checked && plan.dark.includes(d))) continue;
          src.forEach(t => ts.push(Object.assign({}, t, {date: d})));
        }
        if (good().length + ts.length > R.max_times) { alert(`A fire watch can have a maximum of ${R.max_times} times.`); return; }
        const out = addTimes(ts);
        copyBox.hidden = true;
        copy.focus();
        if (out) alert(`${plural(out, 'time')} did not get a copy, because the list has a time at the same hours.`);
      });
      copyBox.replaceChildren(h('div', {class: 'fw-copy-g'}, field('COPY THE TIMES OF', day), field('FROM', from), field('TO', to)),
        h('div', {class: 'fw-copy-b'}, dark && h('label', {class: 'fw-check'}, dark, h('span', {text: 'Skip dark days'})), go));
      if (focus) day.focus();
    }

    function drawOffer() {
      if (!plan || RO) return;
      const kids = [], open = missing(plan, good().concat(others)), sig = JSON.stringify([plan, open.map(i => [i.date, i.start])]);
      if (sig === drawn) return;             // the same content: keep the buttons (and the click on them)
      drawn = sig;
      if (plan.from) kids.push(h('div', null, h('strong', {text: 'Show dates: '}), dayText(plan.from, plan.to === plan.from ? undefined : false)
        + (plan.to === plan.from ? '' : ' – ' + dayText(plan.to)) + (plan.load_in && plan.load_out ? ' (load-in to load-out)' : '')
        + (plan.dark.length ? `. Dark: ${plan.dark.map(d => dayText(d, false)).join(', ')}` : '')));
      if (plan.effects.length) kids.push(h('div', null, h('strong', {text: 'Effects in the show information: '}),
        plan.effects.map(e => `${e.effect} (${e.source})`).join(', ')));
      if (plan.no_time.length) kids.push(h('div', {class: 'piano-pick-warn',
        text: `No show time is set for ${plan.no_time.map(d => dayText(d, false)).join(', ')}. Thus, there is no suggestion for ${plan.no_time.length === 1 ? 'this date' : 'these dates'}.`}));
      [['show', 'Performances'], ['effect', 'Schedule rows that name an effect'], ['rehearsal', 'Rehearsals']].forEach(([k, name]) => {
        const items = open.filter(i => i.kind === k);
        if (!items.length) return;
        const put = its => { const out = addTimes(its, true);
          if (out) alert(`${plural(out, 'time')} did not go in the list. A time can be 24 hours or less, and a fire watch can have a maximum of ${R.max_times} times.`);
          (offer.querySelector('.fw-offer-i button') || add).focus(); };
        kids.push(h('div', {class: 'fw-offer-g'}, h('div', {class: 'fw-offer-h'}, h('strong', {text: `${name} without a fire watch`}),
          items.length > 1 ? btn(`Add all ${items.length}`, 'btn-xs btn-ghost', () => put(items)) : null),
          h('div', {class: 'fw-offer-l'}, items.map(i => h('div', {class: 'fw-offer-i'},
            btn('+ Add', 'btn-xs btn-ghost', () => put([i]), `Add ${dayText(i.date, false)}, ${spanText(i)}`),
            h('span', null, h('strong', {text: dayText(i.date, false)}), ' ', h('span', {class: 'fw-time', text: spanText(i)}),
              h('span', {class: 'sub', text: ' ' + i.label})))))));
      });
      if (plan.items.length && !open.length) kids.push(h('div', {class: 'text-dim', text: 'The times include each performance and rehearsal that the app found.'}));
      offer.replaceChildren(...kids);
      offer.hidden = !kids.length;
    }
    const had = effectsOf(v0.effect, ctx.sep), low = had.concat(v0.effect || []).map(x => x.toLowerCase());
    const names = ctx.effects.concat(had.length && !ctx.effects.includes(v0.effect)
      ? had.filter(x => !ctx.effects.some(e => e.toLowerCase() === x.toLowerCase())) : []);
    const effects = names.map(e => h('input', {type: 'checkbox', value: e, checked: low.includes(e.toLowerCase()), disabled: RO}));
    const picked = () => effects.filter(c => c.checked).map(c => c.value);
    const effWas = picked().join('\n');
    const rooms = ctx.venues.map(r => [r, r]);
    const cur = v0.venue || '';
    if (cur && !ctx.venues.includes(cur)) rooms.push([cur, cur]);
    const room = select([['', 'Select room'], ...rooms, ['\u0000', 'Other room…']], cur);
    const other = h('input', {type: 'text', class: 'field-input', maxlength: 300, placeholder: 'Name of the room', hidden: true, 'aria-label': 'Name of the room'});
    const notes = h('textarea', {rows: 2, maxlength: 4000, class: 'field-textarea', placeholder: ctx.house ? '' : 'What the fire watch must know. #tags work here.', value: v0.notes || ''});
    const sum = h('div', {class: 'fw-sum fw-wide', 'aria-live': 'polite'});
    const values = () => ({times: live().map(read).sort((a, b) => whole(a) && whole(b) ? byStart(a, b) : 0), effect: picked(),
      venue: (room.value === '\u0000' ? other.value : room.value).trim(), notes: notes.value.trim()});
    const base = w ? {venue: w.venue || '', notes: w.notes || ''} : null;
    const timesWas = w ? keyOf(w.times) : '';
    const moved = () => { const t = good()[0]; return !!w && !!t && !w.times.some(x => x.date === t.date); };

    const api_ = {
      values,
      used: () => rows.some(used),
      setPlan(p, o) { plan = p; others = o || []; drawOffer(); },
      price(fresh) { const v = values(); return v.times.every(whole) ? price(v, w, R, ctx.manager, fresh) : null; },
      changes() {
        const v = values();
        if (!base) return v;
        const out = {};
        if (keyOf(v.times) !== timesWas) { out.times = v.times; out.base_times = w.base_times; }
        Object.keys(base).forEach(k => { if (v[k] !== base[k]) out[k] = v[k]; });
        if (v.effect.join('\n') !== effWas) out.effect = v.effect;
        return out;
      },
      problem() {
        fill();
        const v = values(), all = live();
        for (const r of all) {
          const t = read(r);
          if (!okDate(t.date)) return ['Select the date of each fire watch time.', r.date];
          if (!t.start) return ['Enter the start time as HH:MM (24-hour).', r.start];
          if (!t.end) return ['Enter the end time as HH:MM (24-hour).', r.end];
        }
        const sorted = all.slice().sort((a, b) => byStart(read(a), read(b)));
        for (let i = 1; i < sorted.length; i++) {
          const p = read(sorted[i - 1]), t = read(sorted[i]);
          if (span(t)[0] < span(p)[1]) return [`Two times overlap on ${dayText(t.date, false)}: ${spanText(p)} and ${spanText(t)}. There is only one person.`, sorted[i].start];
        }
        if (!v.effect.length) return ['Select one or more types of effect.', effects[0]];
        if (ctx.house && !v.venue) return ['Select the room.', room];
        return null;
      },
      paint() {
        const v = values(), ok = v.times.every(whole), fresh = !!(ctx.fresh && ctx.fresh()), p = ok ? price(v, w, R, ctx.manager, fresh) : null;
        rows.forEach(r => { const t = read(r); r.info.textContent = !whole(t) ? '' : `${num2(hoursOf(t))} h${t.end <= t.start ? ', ends the next day' : ''}`; });
        sum.replaceChildren();
        if (!ok) sum.append(h('div', {class: 'text-dim', text: 'Complete each time to see the cost.'}));
        else {
          sum.append(h('div', {class: 'fw-sum-main'}, h('strong', {text: sumText(v.times)}), ', one person'));
          if (!ctx.manager) {
            sum.append(h('div', {class: 'fw-rate'}, w && w.cost_override ? 'The fire watch manager entered the cost.'
              : p.cost === null ? 'The fire watch manager did not set all prices at this time. The cost comes later.'
              : [`${p.why}. ${costText(p, v.times, R)} `, h('strong', {text: `Cost: ${money(p.cost)}`})]));
          }
        }
        sum.append(h('div', {class: 'text-dim', text: ((p ? p.mode : w && !fresh && w.first_amount !== null ? w.price_mode : R.price_mode) === 'block'
          ? `The cost is for full ${R.base_hours}-hour blocks. If a time uses a part of a block, the cost includes the full block.`
          : `Each time costs a minimum of ${R.base_hours} hours.`)
          + (ctx.manager ? '' : ` The permit costs more for a request ${plural(R.cutoff_days, 'day')} or less before the first date.`)}));
        if (w && !ctx.manager && moved()) sum.append(h('div', {class: 'piano-pick-warn', text: 'The first date is new. The notice starts again today, and the permit fee can change.'}));
        drawOffer();
        if (copyBox.hidden) copyDays = null;
        else if (copyDays) copyDays();
        else if (good().length) drawCopy();
        if (onchange) onchange();
      }};
    room.addEventListener('change', () => { other.hidden = room.value !== '\u0000'; if (!other.hidden) other.focus(); });
    [...effects, room, other, notes].forEach(el => el.addEventListener('input', () => api_.paint()));
    if (RO) other.readOnly = true;
    const effId = 'fwf' + (++_uid);
    (v0.times && v0.times.length ? v0.times : [{date: start && start.date}]).forEach(t => addRow(t));
    list.replaceChildren(...rows.map(r => r.row));
    api_.nodes = [
      h('div', {class: 'field-group fw-wide', role: 'group', 'aria-labelledby': effId}, h('div', {class: 'field-label', id: effId, text: 'TYPES OF EFFECT *'}),
        h('div', {class: 'fw-effects'}, effects.map(c => h('label', {class: 'fw-check'}, c, h('span', {text: c.value}))))),
      field(ctx.house ? 'ROOM *' : 'ROOM', room, {wide: true, extra: other}),
      h('div', {class: 'field-group fw-wide'}, h('div', {class: 'field-label', text: 'TIMES (24-hour) *'}), offer, list,
        RO ? null : h('div', {class: 'fw-times-b'}, add, copy), copyBox), sum];
    api_.notes = field(ctx.manager && !ctx.house && w ? 'NOTES FROM THE PM' : 'NOTES', notes, {wide: true});
    return api_;
  }

  // ══ The show page panel ═════════════════════════════════════════════════
  const panel = $('fire-watch-list');
  const showId = panel && panel.dataset.show;
  let P = null, pSeq = 0;

  async function loadPanel() {
    const seq = ++pSeq;
    const r = await api(`/shows/${showId}/fire-watches`);
    if (seq !== pSeq) return;
    if (!r.ok) { panel.replaceChildren(h('p', {class: 'fw-err', text: 'The fire watches did not load.'})); return; }
    P = r.d;
    const link = $('fire-manage-link'), add = $('fire-request-btn');
    if (link) link.style.display = P.can_manage ? '' : 'none';
    if (add) {
      // One form and one permit for each show: more times go on the open one.
      add.style.display = P.watches.some(w => OPEN.includes(w.status)) ? 'none' : '';
      add.disabled = !P.can_request;
      add.title = P.tentative ? 'Confirm the show before you request a fire watch.' : '';
    }
    const canEdit = panel.dataset.canEdit === '1' && !RO;
    const none = !P.watches.some(w => OPEN.includes(w.status) || w.status === 'completed');
    const hint = none && P.plan.effects.length && !P.tentative ? h('div', {class: 'fw-note fw-note-red'},
      h('strong', {text: 'This show can need a fire watch. '}),
      `The show information names ${P.plan.effects.map(e => `${e.effect} (${e.source})`).join(', ')}.`) : null;
    if (!P.watches.length) {
      panel.replaceChildren(...[hint, h('p', {class: 'text-dim fw-none', text: P.tentative
        ? 'This is a tentative show. Confirm the show before you request a fire watch.'
        : 'There is no fire watch for this show.'})].filter(Boolean));
      return;
    }
    panel.replaceChildren(...(hint ? [hint] : []), ...P.watches.map(w => {
      const early = w.status === 'requested' || w.status === 'seen', acts = [];
      if (canEdit && w.can_edit && early) {
        acts.push(btn('Edit', 'btn-xs btn-ghost', () => openRequest(w.id)),
                  btn('Cancel', 'btn-xs btn-ghost fw-red', () => panelWrite(`/fire-watches/${w.id}`, 'PUT', {status: 'cancelled'},
                    'Cancel this fire watch? The app removes it from the production schedule.')));
      } else if (canEdit && OPEN.includes(w.status) && !P.can_manage && !w.cancel_pending) {
        acts.push(btn('Request cancellation', 'btn-xs btn-ghost fw-red', () => {
          const note = prompt('Send a message to the fire watch manager to cancel this fire watch.\nCause (optional):', '');
          if (note !== null) panelWrite(`/fire-watches/${w.id}/cancel-request`, 'POST', {note});
        }, 'The fire watch manager works on this fire watch. Ask the manager to cancel it.'));
      }
      if (w.cancel_pending) acts.push(h('span', {class: 'piano-cancel-flag', title: w.cancel_request_note || '', text: 'Cancellation requested'}),
        canEdit && !P.can_manage && btn('Withdraw', 'btn-xs btn-ghost', () => panelWrite(`/fire-watches/${w.id}/cancel-request`, 'DELETE', {},
          'Withdraw the cancellation request? The fire watch stays.')));
      if (w.status !== 'cancelled') acts.push(schedLink(w));
      if (P.can_manage) acts.push(h('a', {class: 'btn btn-xs btn-ghost', href: `${EXT}?fire=${w.id}`, text: 'Manage →'}));
      const notes = h('div', {class: 'fw-row-notes', 'data-tag-focus': 'fire:' + w.id});
      if (w.notes) notes.innerHTML = renderTaggedText(w.notes);      // escapes the text
      // What changed on the show after the request.
      const warn = [];
      if (OPEN.includes(w.status) && P.plan.from) {
        const every = otherTimes(P.watches);
        const gap = daysOf(missing(P.plan, every).filter(i => i.kind === 'show')), off = daysOf(w.times).filter(d => d < P.plan.from || d > P.plan.to);
        const names = ds => ds.slice(0, 6).map(d => dayText(d, false)).join(', ') + (ds.length > 6 ? ` and ${ds.length - 6} more` : '');
        const who = early && w.can_edit ? 'Click Edit to change the times.' : 'Tell the fire watch manager.';
        if (gap.length) warn.push(`A performance has no fire watch: ${names(gap)}. ${who}`);
        if (off.length) warn.push(`A fire watch is not in the show dates: ${names(off)}. ${who}`);
      }
      return h('div', {class: 'fw-row' + (w.status === 'cancelled' ? ' fw-row-off' : '')},
        h('div', {class: 'fw-row-main'}, chip(w),
          h('div', {class: 'fw-row-when'}, h('strong', {text: datesText(w)}), w.times.length > 1 ? h('br') : ' ', h('span', {class: 'fw-time', text: w.times_text}),
            w.times.length > 1 ? timesNode(w) : h('div', {class: 'sub', text: num2(w.hours) + ' hours'})),
          h('div', {class: 'fw-row-what'}, w.effect || '—', h('div', {class: 'sub', text: w.venue || 'No room'})),
          h('div', {class: 'fw-row-cost', title: w.cost_override ? 'The fire watch manager entered this cost.' : w.permit_amount === null ? '' : w.rate_why},
            w.cost === null ? h('span', {class: 'text-dim', text: 'Price not set'}) : money(w.cost),
            h('div', {class: 'sub', text: costSub(w)})),
          acts.length ? h('div', {class: 'fw-row-acts'}, acts) : null),
        warn.map(t => h('div', {class: 'piano-pick-warn fw-row-warn', text: t})),
        w.notes ? notes : (notes.hidden = true, notes));
    }));
  }

  async function panelWrite(url, method, body, question) {
    if (question && !confirm(question)) return;
    const r = await api(url, method, body);
    if (!r.ok) alert(r.d.error);
    afterPanelWrite();
  }
  function afterPanelWrite() {
    loadPanel();
    if (window.loadAssetsTab) window.loadAssetsTab();       // the cost is a line there
  }

  // Save what is typed on the page and read the show again: the suggestions use it.
  let opening = false;
  async function openRequest(id) {
    if (RO || opening) return;
    opening = true;
    try {
      if (window.embedFlush) await window.embedFlush();
      await loadPanel();
    } finally { opening = false; }
    if (!P) return;
    // The show can have a new state now: the panel shows it.
    const w = id && P.watches.find(x => x.id === id);
    if (id ? !w || !w.can_edit || !['requested', 'seen'].includes(w.status) : !P.can_request || P.watches.some(x => OPEN.includes(x.status))) {
      alert('The fire watch of this show changed after you opened the page. Examine it on the panel.');
      return;
    }
    requestDialog(w || null);
  }
  function requestDialog(w) {
    if (RO || !P) return;
    let F;
    let was = '';
    const dirty = () => JSON.stringify(F.values()) !== was;
    const x = dialog(w ? 'Edit Fire Watch Request' : 'Request Fire Watch', {dirty: () => dirty(), roomy: true});
    // A new request starts with the performances and the rows that name an effect.
    const start = w ? {} : Object.assign({times: P.plan.items.filter(i => i.kind !== 'rehearsal').slice(0, P.rates.max_times)
      .map(i => ({date: i.date, start: i.start, end: i.end})), date: P.plan.from}, P.defaults);
    F = watchFields(w, start, {effects: P.effects, sep: P.effect_sep, venues: P.venues, rates: P.rates, manager: !!w && P.can_manage});
    x.body.append(h('div', {class: 'fw-grid'},
      !w && start.times.length ? h('p', {class: 'fw-note fw-wide', text: 'The app filled the times from the show information. Examine them, and add or remove times as necessary.'}) : null,
      F.nodes, F.notes),
      h('p', {class: 'fw-hint', text: 'One request is for the full show: one form and one permit. The app sends it to the fire watch manager and adds each time to the production schedule immediately.'}));
    F.setPlan(P.plan, otherTimes(P.watches, w));
    F.paint();
    was = JSON.stringify(F.values());
    const save = btn(w ? 'Save' : 'Send Request', 'btn-primary', async () => {
      const bad = F.problem();
      if (bad) { alert(bad[0]); bad[1].focus(); return; }
      const body = F.changes();
      if (w && !Object.keys(body).length) { x.close(); return; }
      save.disabled = true;
      const r = await api(w ? `/fire-watches/${w.id}` : `/shows/${showId}/fire-watches`, w ? 'PUT' : 'POST', body);
      save.disabled = false;
      if (!r.ok) { alert(r.d.error); if (r.status === 409) { x.close(); loadPanel(); } return; }
      x.close();
      toast(w ? 'The fire watch is saved.' : 'The request is sent.');
      afterPanelWrite();
    });
    x.foot.append(btn('Close', 'btn-ghost', () => x.leave()), save);
  }

  if (showId) {
    const add = $('fire-request-btn');
    if (add) add.addEventListener('click', () => openRequest(null));
    window.loadFireWatches = loadPanel;
    loadPanel();
  }

  // ══ External Services: the manager's column ═════════════════════════════
  const list = $('fw-list');
  if (!list) return;
  let L = {watches: []}, status = 'open', lSeq = 0;

  async function load() {
    const seq = ++lSeq;
    const r = await api(`/api/fire-watches?status=${encodeURIComponent(status)}&q=${encodeURIComponent($('fw-search').value.trim())}`);
    if (seq !== lSeq) return;
    if (!r.ok) { list.replaceChildren(h('tr', null, h('td', {colspan: 8, class: 'fw-err', text: 'The list did not load.'}))); return; }
    L = r.d;
    const c = L.counts || {};
    document.querySelectorAll('#fw-filter .piano-count').forEach(el => {
      const k = el.dataset.count, n = k === 'open' ? OPEN.reduce((t, s) => t + (c[s] || 0), 0) : (c[k] || 0);
      el.textContent = n ? `(${n})` : '';
    });
    const missing = [];
    if (['permit_short', 'permit_standard', 'rate_first', ...(L.rates.price_mode === 'hour' ? ['rate_hour'] : [])].some(k => L.rates[k] === null)) missing.push('all prices');
    if (!L.template_name) missing.push('the PDF form');
    if (!L.recipients.length) missing.push('the address for the form');
    const setup = $('fw-setup');
    setup.hidden = !missing.length;
    setup.replaceChildren(`Not set at this time: ${missing.join(', ')}. `,
      btn('Open settings', 'btn-xs btn-ghost', settingsDialog));
    render();
  }

  function render() {
    if (!L.watches.length) {
      list.replaceChildren(h('tr', null, h('td', {colspan: 8, class: 'text-dim',
        text: $('fw-search').value.trim() ? 'No fire watch agrees with your search.' : 'No fire watches here.'})));
      return;
    }
    list.replaceChildren(...L.watches.map(w => {
      const early = w.status === 'requested' || w.status === 'seen', acts = [];
      if (RO) acts.push(btn('View', 'btn-xs btn-ghost', () => manage(w)));
      else {
        if (w.cancel_pending) acts.push(btn('Cancel watch', 'btn-xs btn-ghost fw-red', () => quick(w, {status: 'cancelled'},
            'Cancel this fire watch? The app removes its schedule row and its charge from the show, and archives its form in the files.')),
          btn('Decline cancel', 'btn-xs btn-ghost', () => decline(w), 'The fire watch stays. The app sends an e-mail to the requester.'));
        if (w.status === 'requested') acts.push(btn('Mark seen', 'btn-xs btn-ghost', () => quick(w, {status: 'seen'}),
          'Tell the requester that you saw it and started work on it'));
        if (early) acts.push(btn('Form / send', 'btn-xs btn-ghost', () => formDialog(w), 'Fill, download or e-mail the PDF form'),
          btn('Mark sent', 'btn-xs btn-ghost', () => markSent(w), 'The form went out'));
        if (w.status === 'sent') acts.push(btn('Completed', 'btn-xs btn-ghost', () => quick(w, {status: 'completed'})));
        acts.push(btn('Manage', 'btn-xs btn-primary', () => manage(w)));
      }
      return h('tr', {'data-fire': w.id},
        h('td', {class: 'xc-status'}, chip(w),
          w.cancel_pending && [h('div', {class: 'piano-cancel-flag', style: 'margin-top:4px', text: '⚠ Cancellation requested'}),
            w.cancel_request_note && h('div', {class: 'sub fw-pre', text: w.cancel_request_note})],
          mailNote(w)),
        h('td', {class: 'xc-show'}, w.house ? [houseTag(), ' ' + (w.purpose || 'No purpose')]
          : h('a', {href: `/shows/${w.show_id}?tab=advance#fire-watch-section`, text: w.show_name})),
        h('td', {class: 'xc-what'}, h('strong', {text: datesText(w)}), h('div', {class: 'fw-time', text: w.times_text}),
          w.times.length > 1 ? timesNode(w) : h('div', {class: 'sub', text: num2(w.hours) + ' hours'})),
        h('td', {'data-l': 'Room', text: w.venue || '—'}),
        h('td', {'data-l': 'Effect', text: w.effect || '—'}),
        h('td', {class: 'num', 'data-l': 'Cost'}, w.cost === null ? h('span', {class: 'text-dim', text: 'Price not set'}) : money(w.cost),
          h('div', {class: 'sub', title: w.permit_amount === null ? '' : w.rate_why, text: w.cost_override ? 'Entered by hand' : costSub(w)})),
        h('td', {class: 'sub', 'data-l': 'Requested by', text: w.requested_by_name || ''}),
        h('td', {class: 'xc-act'}, h('div', {class: 'xs-btns'}, acts)));
    }));
  }
  function mailNote(w) {
    const t = {sending: 'Sending the form…', failed: '⚠ The form was not sent', uncertain: '⚠ Send not confirmed'}[w.email_state];
    if (t) return h('div', {class: 'fw-mail' + (w.email_state === 'sending' ? '' : ' fw-warn'), text: t});
    return w.emailed_at ? h('div', {class: 'fw-mail', title: 'To ' + (w.emailed_to || ''), text: `✉ ${stamp(w.emailed_at)}`}) : null;
  }

  async function quick(w, body, question) {
    if (RO || (question && !confirm(question))) return;
    const r = await api(`/fire-watches/${w.id}`, 'PUT', Object.assign({base_status: w.status}, body));
    if (!r.ok) alert(r.d.error);
    load();
  }
  async function decline(w) {
    if (RO || !confirm('Decline the cancellation request? The fire watch stays, and the app sends an e-mail to the requester.')) return;
    const r = await api(`/fire-watches/${w.id}/cancel-request`, 'DELETE');
    if (!r.ok) alert(r.d.error);
    load();
  }

  /* "Sent" from the list or the status menu. With the automatic e-mail on,
     the server mails the form: say so first. Resolves to the saved watch, or
     null when it did not become Sent. */
  // Automatic e-mail applies to this watch? A test show sends no e-mail.
  const TEST_NOTE = 'This is a test show. A test show does not send emails.';
  const autoMail = w => L.auto_email && !w.show_is_test;
  // The form also goes in the files of the show: true / false (failed) / null (no show or no form).
  function filedText(d) {
    if (d.filed === false) alert('The app cannot put the form in the files of the show at this time. Download the form and add it to the files yourself.');
    return d.filed ? ' The form is in the files of the show.' : '';
  }
  // ask = the watch to name the addresses for before an automatic e-mail, or null.
  async function saveSent(id, body, ask) {
    const to = L.recipients.join(', ');
    if (ask && autoMail(ask) && to && !body.no_email         // no address: the server refuses and says so
        && !confirm(`Automatic e-mail is on. The app sends the filled form to ${to} now. Continue?`)) return null;
    let r = await api(`/fire-watches/${id}`, 'PUT', body);
    if (!r.ok && r.d.needs_resend) {
      if (!confirm(r.d.error + '\n\nClick OK to send the form again.')) return null;
      r = await api(`/fire-watches/${id}`, 'PUT', {status: 'sent', resend: true});
    }
    if (!r.ok) { alert((r.d.saved ? 'Your other changes are saved. ' : '') + r.d.error); return null; }
    toast((r.d.emailed ? `The form is sent to ${r.d.emailed_to.join(', ')}.` : 'The fire watch is marked Sent.') + filedText(r.d));
    return r.d.watch;
  }
  async function markSent(w) {
    if (RO) return;
    if (!autoMail(w) && !confirm('Mark this fire watch Sent? The app does not send an e-mail with the form. Use this after you sent the form yourself.')) return;
    await saveSent(w.id, {status: 'sent', base_status: w.status}, w);
    load();
  }

  // ── Manage (w) / Add House Fire Watch (null) ──
  function manage(w) {
    const house = !w || w.house;
    const ctx = {effects: L.effects, sep: L.effect_sep, venues: L.venues, rates: L.rates, manager: true, house};
    let F, typed = !!(w && w.cost_override), reprice = false;
    ctx.fresh = () => reprice;
    const x = dialog(w ? `${house ? 'House Fire Watch' : 'Fire Watch'} #${w.id}${RO ? ' — view only' : ''}` : 'Add House Fire Watch',
      {dirty: () => !RO && Object.keys(payload()).length > 0, roomy: true});

    const st = w && select(L.statuses.map(s => [s.key, s.label]), w.status);
    const purpose = house && h('input', {type: 'text', maxlength: 300, placeholder: 'For example: Rehearsal with haze', value: (w && w.purpose) || ''});
    const cost = h('input', {type: 'text', inputmode: 'decimal', autocomplete: 'off', value: w && w.cost !== null ? Number(w.cost).toFixed(2) : ''});
    const bill = h('input', {type: 'checkbox', checked: !!(w && w.bill_on_invoice), disabled: RO});
    const mine = h('textarea', {rows: 2, maxlength: 4000, class: 'field-textarea', value: (w && w.manager_notes) || ''});
    const noMail = h('input', {type: 'checkbox'});
    const why = h('div', {class: 'fw-hint'}), sentNote = h('div', {class: 'fw-note fw-wide', hidden: true});
    const back = btn('Use the calculated cost', 'btn-xs btn-ghost', () => { typed = false; F.paint(); });
    const fresh = btn('Use the prices of today', 'btn-xs btn-ghost', () => { reprice = true; F.paint(); },
      'This fire watch keeps the prices of its request. Click to use the prices in Settings.');

    function calc() { return F.price(reprice); }
    function onchange() {
      const p = calc();
      if (!typed) cost.value = p && p.cost !== null ? p.cost.toFixed(2) : '';
      why.textContent = !p ? '' : (p.old || !p.why ? '' : `${p.why}. `) + costText(p, F.values().times, L.rates)
        + (p.cost === null || p.old ? '' : ` Total: ${money(p.cost)}.`) + (typed ? ' You entered a different cost.' : '');
      back.hidden = RO || !typed;
      const now = F.price(true);
      fresh.hidden = RO || !w || reprice || !now || now.cost === null || (now.cost === p.cost && now.mode === p.mode && !p.old);
      const sends = st && st.value === 'sent' && (w.status === 'requested' || w.status === 'seen');
      sentNote.hidden = !sends;
      if (sends) {
        sentNote.replaceChildren(...(autoMail(w)
          ? [h('div', {text: noMail.checked ? 'When you click Save, the app does not send an e-mail.'
              : !L.recipients.length ? 'Automatic e-mail is on, but there is no address in Settings. Add an address first.'
              : `When you click Save, the app sends the filled form to ${L.recipients.join(', ')}. Then it marks the fire watch Sent.`}),
             h('label', {class: 'fw-check'}, noMail, ' I sent the form myself. Do not send an e-mail.')]
          : [h('div', {text: w.show_is_test ? 'Save marks the fire watch Sent. ' + TEST_NOTE
            : 'Save marks the fire watch Sent. It does not send an e-mail. To send the form from here, use Form and send.'})]));
      }
    }
    noMail.addEventListener('change', onchange);
    cost.addEventListener('input', () => { typed = cost.value.trim() !== ''; onchangeKeep(); });
    function onchangeKeep() { const t = cost.value; onchange(); if (typed) cost.value = t; }
    cost.addEventListener('blur', () => { if (!cost.value.trim()) { typed = false; onchange(); } });

    F = watchFields(w, {date: localTodayIso()}, ctx, () => onchangeKeep());

    function payload() {
      const b = w ? F.changes() : F.values();
      if (!w && !F.used() && !b.effect.length && !b.venue && !purpose.value && !typed && !b.notes) return {};   // untouched
      if (house && (!w || purpose.value.trim() !== (w.purpose || ''))) b.purpose = purpose.value.trim();
      if (mine.value.trim() !== ((w && w.manager_notes) || '')) b.manager_notes = mine.value.trim();
      if (!house && bill.checked !== !!w.bill_on_invoice) b.bill_on_invoice = bill.checked;
      if (w && st.value !== w.status) { b.status = st.value; b.base_status = w.status; }
      if (typed && !(w && w.cost_override && Number(cost.value.replace(/[$,]/g, '')) === w.cost)) b.cost = cost.value.trim();
      if (!typed && w && w.cost_override) b.cost_override = false;
      if (reprice) b.reprice = true;
      return b;
    }

    /* Save what changed. Resolves to the watch (saved or unchanged), null = stop. */
    async function save(quiet) {
      const bad = F.problem();
      if (bad) { alert(bad[0]); bad[1].focus(); return null; }
      const b = payload();
      if (w && !Object.keys(b).length) return w;
      if (b.status === 'cancelled' && !confirm(house ? 'Cancel this fire watch?'
        : 'Cancel this fire watch? The app removes its schedule row and its charge from the show, and archives its form in the files.')) return null;
      if (b.status === 'sent' && ['requested', 'seen'].includes(w.status)) {
        if (noMail.checked) b.no_email = true;
        const s = await saveSent(w.id, b, null);
        if (!s) { load(); const cur = await api(`/fire-watches/${w.id}`); if (cur.ok) { x.close(); manage(cur.d.watch); } }
        return s;
      }
      const r = await api(w ? `/fire-watches/${w.id}` : '/api/fire-watches', w ? 'PUT' : 'POST', b);
      if (!r.ok) { alert(r.d.error); return null; }
      const inFiles = filedText(r.d);
      if (r.d.form_outdated) alert('The form that you sent does not have these changes. If the changes are important, send the form again.'
        + (r.d.watch.emailed_at ? '' : ' To put the new form in the files of the show, select the status Seen and save. Then mark the fire watch Sent again.'));
      else if (!quiet) toast((w ? 'The fire watch is saved.' : 'The house fire watch is added.') + inFiles);
      return r.d.watch;
    }

    const head = w ? h('div', {class: 'fw-who'}, house ? houseTag() : h('strong', {text: w.show_name}),
      ` · requested by ${w.requested_by_name || 'an unknown user'}${w.created_at ? ', ' + stamp(w.created_at) : ''}`)
      : h('div', {class: 'fw-who', text: 'Not for a show. The app adds it to the security rundown, but not to a production schedule or an invoice.'});
    const cancel = w && w.cancel_pending && h('div', {class: 'fw-note fw-note-red'},
      h('strong', {text: 'Cancellation requested. '}), w.cancel_request_note || 'No cause given.',
      ' To cancel, select the status Cancelled and click Save.');
    const formArea = w && w.status !== 'cancelled' && h('div', {class: 'fw-area fw-wide'},
      h('div', {class: 'fw-area-h', text: 'FORM'}),
      h('div', {class: 'fw-area-b'},
        h('div', {class: 'fw-area-t'},
          h('div', {text: L.template_name || 'No PDF form is set. Select one in Settings.'}),
          L.template_name ? h('div', {class: 'sub', text: daysOf(w.times).length > 1 ? 'The fire watch schedule for the inspectors is the last page of the form.'
            : 'The fire watch is on one day, thus its times are on the form. If the form does not show all of them, the app adds the schedule page.'}) : null,
          h('div', {class: 'sub', text: w.emailed_at ? `Sent by e-mail ${stamp(w.emailed_at)} to ${w.emailed_to}` : w.sent_at ? `Marked Sent ${stamp(w.sent_at)}. No e-mail from this app.` : 'Not sent'}),
          w.email_state === 'failed' || w.email_state === 'uncertain' ? mailNote(w) : null),
        schedLink(w),
        btn(RO ? 'View the form' : 'Form and send…', 'btn-sm btn-ghost', async () => {
          const s = RO ? w : await save(true);
          if (!s) return;
          x.close(); load(); formDialog(s, true);
        }, RO ? '' : 'Saves your changes, then opens the filled form')));

    x.body.append(...[head, cancel, h('div', {class: 'fw-grid'},
      house ? field('PURPOSE', purpose, {wide: true}) : null,
      st ? field('STATUS', st, {wide: true}) : null, sentNote,
      F.nodes,
      field('COST ($)', cost, {wide: true, extra: [why, h('div', {class: 'fw-cost-b'}, back, fresh)]}),
      house ? null : h('label', {class: 'fw-check fw-wide'}, bill, h('span', null, h('strong', {text: "Bill on the show's invoices"}),
        h('span', {class: 'sub', style: 'display:block', text: 'Usually, keep this box clear. Then the cost is only on the Assets tab and in Reports.'}))),
      F.notes,
      field('MANAGER NOTES', mine, {wide: true, hint: 'Only fire watch managers see these notes.'}),
      formArea)].filter(Boolean));
    if (st) st.addEventListener('change', onchange);
    F.paint();
    if (!house && !RO) api(`/shows/${w.show_id}/fire-watches`).then(r => { if (r.ok && x.el.isConnected) F.setPlan(r.d.plan, otherTimes(r.d.watches, w)); });

    if (w && !house) x.foot.append(h('a', {class: 'btn btn-ghost', style: 'margin-right:auto', href: `/shows/${w.show_id}?tab=schedule`, text: 'Open show →'}));
    x.foot.append(btn('Close', 'btn-ghost', () => x.leave()));
    if (!RO) {
      const sv = btn(w ? 'Save' : 'Add', 'btn-primary', async () => {
        sv.disabled = true;
        const s = await save();
        sv.disabled = false;
        if (!s) return;
        if (x.el.isConnected) x.close();
        load();
      });
      x.foot.append(sv);
    }
  }

  // ── The PDF form: edit the boxes, see the result, send it ──
  async function formDialog(w, back) {
    let D = null, busy = 0, pdfSeq = 0, task = null;
    const x = dialog(`Fire Watch Form — ${w.show_name || w.purpose || 'House fire watch'}`, {wide: true,
      onclose() { pdfSeq++; if (task) task.destroy(); load(); }});
    x.body.append(h('p', {class: 'text-dim', text: 'Loading…'}));
    const r = await api(`/fire-watches/${w.id}/form`);
    if (!x.el.isConnected) return;
    if (!r.ok) { x.body.replaceChildren(h('p', {class: 'fw-err', text: r.d.error})); return; }
    D = r.d;
    const boxes = h('div', {class: 'fw-boxes'}), view = h('div', {class: 'fw-pdf', 'aria-label': 'Preview of the filled form'});
    const state = h('span', {class: 'text-dim fw-state', role: 'status'});
    const canSend = !RO && w.status !== 'cancelled';
    const early = () => w.status === 'requested' || w.status === 'seen';

    async function saveBox(name, value) {
      busy++; state.textContent = 'Saving…';
      const s = await api(`/fire-watches/${w.id}/form`, 'PUT', {values: {[name]: value}});
      busy--;
      if (!s.ok) { state.textContent = 'Not saved'; alert(s.d.error); return; }
      state.textContent = 'Saved';
      const now = s.d.fields.find(f => f.name === name), row = boxes.querySelector(`[data-box="${CSS.escape(name)}"]`);
      D.fields = s.d.fields; D.schedule_page = s.d.schedule_page;
      if (now && row) row.replaceWith(box(now));
      showBlank();
      if (!busy) preview();
    }
    const asText = v => v && typeof v === 'object' ? v.text || '' : v || '';
    function box(f) {
      let inp;
      if (f.type === 'checkbox') inp = h('input', {type: 'checkbox', checked: !!f.value && f.value !== 'no', disabled: RO});
      else if (f.type === 'multiline') inp = h('textarea', {class: 'field-input field-textarea', rows: 2, value: asText(f.value), readOnly: RO});
      else inp = h('input', {type: f.type === 'today' || (f.type === 'date' && /^(\d{4}-\d{2}-\d{2})?$/.test(asText(f.value))) ? 'date' : 'text',
        class: 'field-input', value: asText(f.value), readOnly: RO});
      const id = inp.id = 'fwf' + (++_uid);
      if (!RO) inp.addEventListener('change', () => saveBox(f.name, f.type === 'checkbox' ? (inp.checked ? 'yes' : '')
        : f.type === 'signature' ? {text: inp.value.trim(), font: (f.value && f.value.font) || 'caveat'} : inp.value));
      const src = f.overridden ? h('div', {class: 'sub'}, 'Changed by hand. ',
          !RO && btn('Use the automatic value', 'btn-xs btn-ghost', () => saveBox(f.name, null)))
        : h('div', {class: 'sub', text: f.source_key ? 'Automatic: ' + f.source_label : f.type === 'signature' ? 'Type the name to sign' : 'No automatic value'});
      return h('div', {class: 'fw-box' + (f.type === 'checkbox' ? ' fw-box-c' : ''), 'data-box': f.name},
        h('label', {class: 'field-label', for: id, text: f.label}), inp, src);
    }

    // Name the boxes that print blank, and why, before the form goes out.
    const blank = h('div', {class: 'fw-blank', role: 'status'});
    function showBlank() {
      const none = D.fields.filter(f => f.type !== 'checkbox' && f.type !== 'signature' && !asText(f.value).trim()), names = fs => fs.map(f => f.label).join(', ');
      const hand = none.filter(f => !f.source_key), empty = none.filter(f => f.source_key);
      const builder = `/settings/pdf-templates/${D.template.id}/edit`;
      const linked = D.fields.some(f => f.source_key);
      blank.replaceChildren(...[
        h('p', {class: 'fw-hint', text: !D.schedule_page ? 'The date and all the times are on this form. It has no separate schedule page.'
          : D.one_day ? 'The last page is the fire watch schedule, because the automatic boxes of this form do not show the date and all the times.'
          : 'The last page is the fire watch schedule.'}),
        !linked && D.fields.length ? h('p', {class: 'fw-note fw-note-red', text: 'No box of this form has a link to the fire watch or the Advance Sheet. Thus, the app cannot fill it. In the PDF form builder, click Link boxes automatically.'}) : null,
        empty.length ? h('p', {class: 'fw-hint', text: `Blank, because the fire watch or the Advance Sheet has no value: ${names(empty)}.`}) : null,
        hand.length && linked ? h('p', {class: 'fw-hint', text: `Blank, because the box has no link: ${names(hand)}.`}) : null,
        D.can_build && (hand.length || !linked) ? h('p', {class: 'fw-hint'}, h('a', {href: builder, class: 'no-prefetch', text: 'Open this form in the PDF form builder'})) : null,
      ].filter(Boolean));
    }

    // A box typed just now saves first. False = it is still busy or not saved.
    async function settled() {
      if (document.activeElement) document.activeElement.blur();
      for (let i = 0; busy && i < 50; i++) await new Promise(ok => setTimeout(ok, 100));
      return !busy && state.textContent !== 'Not saved';
    }

    async function preview() {
      const seq = ++pdfSeq, url = `/fire-watches/${w.id}/form.pdf`;
      try {
        const res = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
        if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || 'The form did not load.');
        const data = await res.arrayBuffer();
        await _ensurePdfJs();
        if (seq !== pdfSeq) return;
        const t = pdfjsLib.getDocument({data, isEvalSupported: false}), pdf = await t.promise;
        if (seq !== pdfSeq) { t.destroy(); return; }
        const pages = [];
        for (let i = 1; i <= pdf.numPages; i++) {
          const pg = await pdf.getPage(i), vp = pg.getViewport({scale: 1.6});
          const c = h('canvas', {'aria-label': `Page ${i}`});
          c.width = vp.width; c.height = vp.height;
          await pg.render({canvasContext: c.getContext('2d'), viewport: vp}).promise;
          if (seq !== pdfSeq) { t.destroy(); return; }
          pages.push(c);
        }
        if (task) task.destroy();
        task = t;
        view.replaceChildren(...pages);
      } catch (e) {
        if (seq === pdfSeq && x.el.isConnected) view.replaceChildren(h('p', {class: 'fw-err', text: e.message || 'The form did not load.'}));
      }
    }

    function draw() {
      const info = h('div', {class: 'fw-who'}, chip(w), ` ${datesText(w)}, ${w.times_text} · ${w.venue || 'No room'} · ${w.effect || ''} `, mailNote(w));
      if (!D.template) {
        x.body.replaceChildren(info, h('div', {class: 'fw-note'}, h('div', {text: D.message}),
          h('div', {class: 'fw-links'}, btn('Fire Watch settings', 'btn-sm btn-ghost', () => { x.close(); settingsDialog(); }),
            h('a', {class: 'btn btn-sm btn-ghost', href: '/settings/pdf-templates', text: 'PDF form templates'}))));
      } else {
        boxes.replaceChildren(...(D.fields.length ? D.fields.map(box) : [h('p', {class: 'text-dim', text: 'This PDF form has no boxes. Add them in the PDF form templates.'})]));
        const msg = h('textarea', {class: 'field-textarea', rows: 2, maxlength: 4000, value: D.email_text || ''});
        x.body.replaceChildren(...[info, h('div', {class: 'fw-form'},
          h('div', {class: 'fw-form-l'},
            h('div', {class: 'fw-area-h'}, 'BOXES ON THE FORM ', state),
            h('p', {class: 'fw-hint', text: RO ? '' : 'The app fills each box from the fire watch and the Advance Sheet. If you change a box, the app saves it and the preview updates.'}),
            blank, boxes),
          view),
          canSend ? h('div', {class: 'fw-area'}, h('div', {class: 'fw-area-h', text: 'SEND BY E-MAIL'}),
            w.show_is_test ? h('div', {class: 'fw-to fw-warn', text: TEST_NOTE + ' Download the form to examine it.'})
              : D.recipients.length ? h('div', {class: 'fw-to', text: 'To: ' + D.recipients.join(', ')})
              : h('div', {class: 'fw-to fw-warn'}, 'There is no address for the form. ', btn('Add an address', 'btn-xs btn-ghost', () => { x.close(); settingsDialog(); })),
            field('E-MAIL TEXT', msg)) : null].filter(Boolean));
        x.msg = msg;
        showBlank();
        preview();
      }
      x.foot.replaceChildren();
      if (back) x.foot.append(btn('← Manage', 'btn-ghost', async () => {
        const g = await api(`/fire-watches/${w.id}`); x.close(); if (g.ok) manage(g.d.watch); }));
      x.foot.append(h('span', {style: 'margin-right:auto'}));
      if (D.template) x.foot.append(btn('Download', 'btn-ghost', async () => {
        if (!await settled() && !confirm('The last change is not saved. Download the form without it?')) return;
        location.href = `/fire-watches/${w.id}/form.pdf?download=1`;
      }, 'The filled form as a PDF'));
      if (canSend && early()) x.foot.append(btn(D.auto_email && !w.show_is_test ? 'Mark as Sent, no e-mail' : 'Mark as Sent', 'btn-ghost', async function () {
        this.disabled = true;
        const s = await saveSent(w.id, {status: 'sent', base_status: w.status, no_email: true}, null);
        if (s) x.close(); else this.disabled = false;
      }, 'Use this after you sent the form yourself. The app does not send an e-mail.'));
      if (canSend && D.template) {
        const b = btn(w.emailed_at ? 'Send again' : 'Send by e-mail', 'btn-primary', () => send(b, false));
        b.disabled = !D.recipients.length || !!w.show_is_test;
        x.foot.append(b);
      }
      if (!canSend) x.foot.append(btn('Close', 'btn-ghost', () => x.close()));
    }

    async function send(b, resend) {
      await settled();
      if (busy) return;
      b.disabled = true; b.textContent = 'Sending…';
      const body = {message: x.msg.value.trim()};
      if (resend) body.resend = true;
      const s = await api(`/fire-watches/${w.id}/send`, 'POST', body);
      if (s.ok) {
        toast(`The form is sent to ${s.d.emailed_to.join(', ')}.` + filedText(s.d));
        x.close();
        return;
      }
      if (s.d.watch) w = s.d.watch;
      b.disabled = false; b.textContent = w.emailed_at ? 'Send again' : 'Send by e-mail';
      if (s.d.needs_resend) {
        if (confirm(s.d.error + '\n\nClick OK to send the form again.')) send(b, true);
        return;
      }
      alert(s.d.error);
      const typedMsg = x.msg.value;
      draw(); x.msg.value = typedMsg;
    }
    draw();
  }

  // ── Settings ──
  async function settingsDialog() {
    const r = await api('/api/fire-watches/settings');
    if (!r.ok) { alert(r.d.error); return; }
    const S = r.d.settings, num = v => v === null ? '' : Number(v).toFixed(2);
    const I = {
      cutoff_days: h('input', {type: 'number', min: 0, max: r.d.limits.cutoff_days, value: String(S.cutoff_days)}),
      ...Object.fromEntries(['permit_short', 'permit_standard', 'rate_first', 'rate_hour'].map(k =>
        [k, h('input', {type: 'text', inputmode: 'decimal', placeholder: 'Not set', value: num(S[k])})])),
      ...Object.fromEntries(['lead_min', 'after_min', 'show_min'].map(k =>
        [k, h('input', {type: 'number', min: r.d.limits[k][0], max: r.d.limits[k][1], value: String(S[k])})])),
      effects: h('textarea', {rows: 6, class: 'field-textarea', value: S.effects.join('\n')}),
      pdf_template_id: select([['', '— No form —'], ...r.d.templates.map(t => [String(t.id), t.name])], S.pdf_template_id ? String(S.pdf_template_id) : ''),
      recipients: h('input', {type: 'text', placeholder: 'name@example.com, name2@example.com', value: S.recipients}),
      email_text: h('textarea', {rows: 2, maxlength: 4000, class: 'field-textarea', value: S.email_text}),
      auto_email: h('input', {type: 'checkbox', checked: S.auto_email, disabled: RO}),
      complete_days: h('input', {type: 'number', min: 0, max: r.d.limits.complete_days, class: 'field-input field-input-sm fw-days', value: String(S.complete_days), readOnly: RO, 'aria-label': 'Days after the last day'})};
    const mode = v => h('input', {type: 'radio', name: 'fw-mode', value: v, checked: S.complete_mode === v, disabled: RO});
    const pmode = v => h('input', {type: 'radio', name: 'fw-price', value: v, checked: S.price_mode === v, disabled: RO});
    const byBlock = pmode('block'), byHour = pmode('hour');
    const auto = mode('auto'), man = mode('manual'), due = h('p', {class: 'fw-hint'});
    const val = k => k === 'auto_email' ? I[k].checked : k === 'effects' ? I[k].value.split('\n').map(s => s.trim()).filter(Boolean) : I[k].value.trim();
    const all = () => Object.assign(Object.fromEntries(Object.keys(I).map(k => [k, val(k)])), {complete_mode: auto.checked ? 'auto' : 'manual', price_mode: byBlock.checked ? 'block' : 'hour'});
    const was = {};
    const changed = () => { const now = all(), out = {}; Object.keys(now).forEach(k => { if (JSON.stringify(now[k]) !== was[k]) out[k] = now[k]; }); return out; };
    const paintDue = n => { due.textContent = n ? `${n === 1 ? '1 sent fire watch is' : `${n} sent fire watches are`} after that limit at this time. Automatic mode completes ${n === 1 ? 'it' : 'them'} in the next hour.`
      : 'No sent fire watch is after that limit at this time.'; };
    const firstF = field('FIRST 4 HOURS ($)', I.rate_first), hourF = field('EACH HOUR AFTER 4 ($)', I.rate_hour);
    // The price of an hour is not used with blocks: hidden, but it stays saved.
    const paintMode = () => { hourF.hidden = byBlock.checked;
      firstF.querySelector('.field-label').textContent = byBlock.checked ? 'EACH 4-HOUR BLOCK ($)' : 'FIRST 4 HOURS ($)'; };
    [byBlock, byHour].forEach(r => r.addEventListener('change', paintMode));
    paintMode();
    const x = dialog('Fire Watch Settings' + (RO ? ' — view only' : ''), {dirty: () => !RO && Object.keys(changed()).length > 0});
    const sec = (t, ...kids) => h('section', {class: 'fw-area'}, h('div', {class: 'fw-area-h', text: t}), h('div', {class: 'fw-grid'}, kids));
    x.body.append(
      sec('SPECIAL EFFECTS PERMIT, ONE FOR EACH SHOW',
        field('SHORT NOTICE: DAYS OR LESS BEFORE THE FIRST DATE', I.cutoff_days, {wide: true, hint: 'The app counts the days from the request to the first date of the fire watch.'}),
        field('SHORT-NOTICE PERMIT ($)', I.permit_short), field('STANDARD PERMIT ($)', I.permit_standard)),
      sec('FIRE WATCH, FOR EACH TIME',
        h('label', {class: 'fw-check fw-wide'}, byBlock, h('span', null, h('strong', {text: '4-hour blocks only'}),
          h('span', {class: 'sub', style: 'display:block', text: 'A part of a block costs the full block. For example, 5 hours cost two blocks.'}))),
        h('label', {class: 'fw-check fw-wide'}, byHour, h('span', null, h('strong', {text: 'First 4 hours, then each hour'}),
          h('span', {class: 'sub', style: 'display:block', text: 'For example, 5 hours cost the first 4 hours plus one hour.'}))),
        firstF, hourF,
        h('p', {class: 'fw-hint fw-wide', text: 'The cost is one permit plus all the times. A time of less than 4 hours costs the price of 4 hours. If a price is empty, the cost stays empty. A new price or a new calculation applies to new fire watches only. To use it for an earlier fire watch, open the fire watch and click Use the prices of today.'})),
      sec('SUGGESTED TIMES',
        field('START BEFORE THE SHOW (MINUTES)', I.lead_min), field('END AFTER THE SHOW (MINUTES)', I.after_min),
        field('LENGTH OF A SHOW (MINUTES)', I.show_min, {wide: true, hint: 'The app uses this length when the production schedule does not give the end of the show.'})),
      sec('EFFECT TYPES', field('ONE EFFECT ON EACH LINE', I.effects, {wide: true})),
      sec('FORM', field('PDF FORM', I.pdf_template_id, {wide: true, extra: h('p', {class: 'fw-hint'},
          'Admins and content admins make the forms in ', h('a', {href: '/settings/pdf-templates', text: 'PDF Form Templates'}), '. There, click Link boxes automatically. Then examine each link.')}),
        field('SEND THE FORM TO', I.recipients, {wide: true, hint: 'Put a comma between two addresses.'}),
        field('E-MAIL TEXT', I.email_text, {wide: true}),
        h('label', {class: 'fw-check fw-wide'}, I.auto_email, h('span', null, h('strong', {text: 'E-mail the form automatically when I mark a watch Sent'}),
          h('span', {class: 'sub', style: 'display:block', text: 'If the e-mail is not successful, the fire watch does not change to Sent.'})))),
      sec('COMPLETION', h('label', {class: 'fw-check fw-wide'}, man, h('span', {text: 'Manual: a fire watch stays Sent until you mark it Completed.'})),
        h('label', {class: 'fw-check fw-wide'}, auto, h('span', null, 'Automatic: the app marks a Sent fire watch Completed ', I.complete_days,
          ' day(s) after the last day of the show, or after the fire watch if that is later.')), h('div', {class: 'fw-wide'}, due)));
    paintDue(r.d.due);
    Object.entries(all()).forEach(([k, v]) => { was[k] = JSON.stringify(v); });
    I.complete_days.addEventListener('input', async () => {
      const n = parseInt(I.complete_days.value, 10);
      if (!(n >= 0 && n <= r.d.limits.complete_days)) return;
      const q = await api('/api/fire-watches/settings?complete_days=' + n);
      if (q.ok && I.complete_days.value === String(n)) paintDue(q.d.due);
    });
    x.foot.append(btn('Close', 'btn-ghost', () => x.leave()));
    if (!RO) {
      const sv = btn('Save', 'btn-primary', async () => {
        const c = changed();
        if (!Object.keys(c).length) { x.close(); return; }
        sv.disabled = true;
        const s = await api('/api/fire-watches/settings', 'POST', c);
        sv.disabled = false;
        if (!s.ok) { alert(s.d.error); return; }
        toast('The settings are saved.');
        x.close(); load();
      });
      x.foot.append(sv);
    }
  }

  // ── wiring ──
  const pick = async s => {
    status = s;
    document.querySelectorAll('#fw-filter [data-status]').forEach(b => {
      b.classList.toggle('btn-primary', b.dataset.status === s);
      b.classList.toggle('btn-ghost', b.dataset.status !== s);
    });
    await load();
  };
  $('fw-filter').addEventListener('click', e => { const b = e.target.closest('[data-status]'); if (b) pick(b.dataset.status); });
  let t = null;
  $('fw-search').addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 250); });
  $('fw-settings').addEventListener('click', settingsDialog);
  $('fw-house').addEventListener('click', () => { if (!RO) manage(null); });

  // ?fire=<id> (bell, e-mail, Audit Log): open that watch.
  (async () => {
    await load();
    const id = parseInt(new URLSearchParams(location.search).get('fire') || '', 10);
    if (!id) return;
    if (!L.watches.some(w => w.id === id)) await pick('all');
    const r = await api(`/fire-watches/${id}`);
    if (!r.ok) { alert('The app cannot find this fire watch.'); return; }
    const row = list.querySelector(`[data-fire="${id}"]`);
    if (row) row.scrollIntoView({block: 'center'});
    manage(r.d.watch);
  })();
})();
