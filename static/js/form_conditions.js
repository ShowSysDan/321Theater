/*
 * 3·2·1→Theater — advance form conditions: what they do, what is wrong, and a
 * builder (3.99.0). Settings → Form Fields (the field dialog + the Conditions
 * tab) and the form preview.
 *
 * Deterministic: it reads a condition with app.js parseShowWhen(), the SAME
 * parser the form's evaluator uses, and checks it against the live form's
 * definition (GET /settings/form-fields/conditions-data). Keep it that way —
 * a second parser would let the explanation and the form disagree.
 * DOM is built with textContent only (labels, options and names are user text).
 */
(function () {
  'use strict';
  const NO_VALUE = {file_upload: 'a file upload', notes: 'an instruction block', pdf_form: 'a PDF form', piano_tuning: 'the Piano Tuning panel', fire_watch: 'the Fire Watch panel'};
  let CAT = null, _loading = null;

  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'text') n.textContent = v;
      else if (k === 'class') n.className = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (k in n && typeof v === 'boolean') n[k] = v;
      else n.setAttribute(k, v);
    }
    kids.flat().forEach(c => { if (c != null && c !== false) n.append(c); });
    return n;
  }

  function setCatalog(cat) {
    CAT = cat;
    CAT.byKey = new Map();
    // A live field wins over a retired one (keys are unique, so this is only
    // the two built-in dates against an old row).
    CAT.fields.forEach(f => { if (!CAT.byKey.has(f.key)) CAT.byKey.set(f.key, f); });
    CAT.sched = new Map((CAT.schedule || []).map(s => [s.key, s]));
    return CAT;
  }
  function load() {
    if (CAT) return Promise.resolve(CAT);
    if (!_loading) {
      _loading = fetch('/settings/form-fields/conditions-data', {headers: {'X-Requested-With': 'XMLHttpRequest'}})
        .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(setCatalog)
        .finally(() => { _loading = null; });
    }
    return _loading;
  }

  // ── Words ────────────────────────────────────────────────────────────────
  const q = s => '“' + s + '”';
  function joinOr(list) {
    return list.length < 2 ? (list[0] || '') : list.slice(0, -1).join(', ') + ' or ' + list[list.length - 1];
  }
  // '-' is the blank answer only where the control has no empty choice of its
  // own; in the other types an unanswered field is '' and '-' is an answer.
  const dashBlank = f => !!f && !f.multi && (f.type === 'yes_no'
    || (f.type === 'select' && (f.choices || []).includes('-') && !f.choices.includes('')));
  function valWord(v, f) {
    if (v !== '-') return v === '' ? 'empty' : v;
    return dashBlank(f) ? '“—” (no answer)' : f && f.type === 'contact_dropdown' ? 'N/A' : '“-”';
  }
  function nameOf(key) {
    const f = CAT.byKey.get(key);
    return f ? q(f.label) : q(key);
  }
  function serialize(clauses) {
    return clauses.map(c => c.op ? c.key + (c.op === 'not' ? '!=' : '=') + c.values.join(',') : c.raw).join(' && ');
  }
  function clauseText(c) {
    const f = CAT.byKey.get(c.key), name = nameOf(c.key);
    if (f && f.type === 'checkbox') {
      const yes = c.values.includes('true'), no = c.values.includes('false');
      if (yes !== no) return `${name} is ${(yes === (c.op === 'is')) ? 'selected' : 'not selected'}`;
    }
    const vals = c.values.map(v => valWord(v, f));
    if (f && f.multi) {
      return c.op === 'is' ? `the selections in ${name} include ${joinOr(vals)}`
                           : `the selections in ${name} do not include ${joinOr(vals)}`;
    }
    if (c.op === 'is') return `${name} is ${joinOr(vals)}`;
    const blankIn = c.values.includes('-') && dashBlank(f);
    return `${name} is not ${joinOr(vals)}` + (blankIn ? '' : ' (no answer is also OK)');
  }

  // ── Is a trigger usable? ─────────────────────────────────────────────────
  function triggerState(key) {
    const f = CAT.byKey.get(key);
    if (f && !f.retired) return NO_VALUE[f.type] ? 'novalue' : 'ok';
    if (CAT.sched.has(key)) return 'schedule';
    return f ? 'retired' : 'unknown';
  }
  function distance(a, b) {
    if (Math.abs(a.length - b.length) > 3) return 9;
    let prev = Array.from({length: b.length + 1}, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const cur = [i];
      for (let j = 1; j <= b.length; j++) {
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      }
      prev = cur;
    }
    return prev[b.length];
  }
  function suggestKey(key) {
    const norm = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '');
    const n = norm(key);
    if (!n) return null;
    const usable = CAT.fields.filter(f => !f.retired && !NO_VALUE[f.type]);
    const exact = usable.find(f => norm(f.key) === n) || usable.find(f => norm(f.label) === n);
    if (exact) return exact;
    let best = null, bd = Math.min(2, Math.floor(n.length / 4)) + 1;
    usable.forEach(f => { const d = distance(n, norm(f.key)); if (d < bd) { bd = d; best = f; } });
    return best;
  }

  /* Does following "is controlled by" from `key` come back to it? → the loop
     as a list of keys, else null. `cond` = the condition being edited. */
  function loopFrom(key, cond) {
    const edges = k => parseShowWhen(k === key ? cond : ((CAT.byKey.get(k) || {}).cond || ''))
      .filter(c => c.op && triggerState(c.key) === 'ok').map(c => c.key);
    const seen = new Set();
    const walk = (k, path) => {
      for (const t of edges(k)) {
        if (t === key) return path.concat(t);
        if (seen.has(t)) continue;
        seen.add(t);
        const r = walk(t, path.concat(t));
        if (r) return r;
      }
      return null;
    };
    return walk(key, [key]);
  }

  /* ── The checker ──────────────────────────────────────────────────────────
     analyze(cond, {key, kind, name}) → {empty, verdict, lead, parts, problems}
     verdict: 'never' | 'always' | 'sometimes'. problems: [{level: 'bad' |
     'warn' | 'note', text, fix (a whole new condition), fixLabel}]. */
  function analyze(cond, self) {
    self = self || {};
    const kind = self.kind === 'option' ? 'option' : 'field';
    const What = kind === 'option' ? 'This option' : 'This field';
    const clauses = parseShowWhen(cond || '');
    const problems = [];
    const P = (level, text, fix, fixLabel) => problems.push({level, text, fix: fix == null ? null : fix, fixLabel});
    const withClause = (i, c) => serialize(clauses.map((x, j) => j === i ? c : x));
    const without = i => serialize(clauses.filter((_, j) => j !== i));
    if (!clauses.length) return {empty: true, verdict: 'always', lead: `${What} always shows (no condition).`, parts: [], problems};

    const live = [];           // the clauses the form really evaluates
    clauses.forEach((c, i) => {
      if (/\|\|/.test(c.raw)) {
        // "a=X || a=Y" is "a=X,Y"; for two different fields there is no OR.
        const alts = c.raw.split('||').map(p => parseShowWhen(p)[0]).filter(Boolean);
        const same = alts.length > 1 && alts.every(a => a.op === 'is' && a.key === alts[0].key && a.values.length);
        P('bad', same ? 'The app does not know “||”. For different answers of the same field, put a comma between the answers.'
                      : 'The app does not know “||” (OR). All rules must be true together. A comma gives different answers of one field. To show a field for the answers of two different fields, make two fields.',
          same ? withClause(i, {op: 'is', key: alts[0].key, values: [...new Set(alts.flatMap(a => a.values))]}) : null);
        if (c.op) live.push(c);
        return;
      }
      if (!c.op) {
        P('bad', `The app ignores ${q(c.raw)}: it has no “=” or “!=”.`, clauses.length > 1 ? without(i) : null, 'Remove it');
        return;
      }
      if (c.op === 'is' && c.values.some(v => v.startsWith('='))) {
        P('bad', 'Use one “=”, not “==”.', withClause(i, {...c, values: c.values.map(v => v.replace(/^=+\s*/, '')).filter(Boolean)}));
        live.push(c);
        return;
      }
      if (!c.key) { P('bad', `The app ignores ${q(c.raw)}: there is no field key before the “=”.`); return; }
      const st = triggerState(c.key), f = CAT.byKey.get(c.key);
      if (self.key && c.key === self.key) {
        P('bad', kind === 'option' ? 'This option uses the answer of the field that it is in.'
                                   : 'This field uses its answer to show or hide itself. When it is hidden, a user cannot show it again.');
      }
      if (st === 'novalue') {
        P('bad', `The app ignores ${q(c.raw)}: ${nameOf(c.key)} is ${NO_VALUE[f.type]}, which has no answer to compare.`);
        return;
      }
      if (st === 'unknown') {
        const s = suggestKey(c.key);
        P('bad', `The app ignores ${q(c.raw)}: no field on the form has the key ${q(c.key)}.` + (s ? ` Is it ${s.key} (${s.label})?` : ''),
          s ? withClause(i, {...c, key: s.key}) : null, s ? 'Use ' + s.key : null);
        return;
      }
      if (st === 'retired') {
        P('bad', `${nameOf(c.key)} is not on the form at this time (it is retired). New shows ignore ${q(c.raw)}. Only earlier shows that have an answer for it use this rule.`);
        return;
      }
      if (st === 'schedule') {
        const m = CAT.sched.get(c.key);
        if (m.adv) {   // a mirror has no input: the evaluator finds nothing
          P('bad', `The app ignores ${q(c.raw)}: ${q(m.label)} on the production schedule only shows the answer of an advance field. Use the key ${q(m.adv)}.`,
            withClause(i, {...c, key: m.adv}), 'Use ' + m.adv);
          return;
        }
        P('warn', `${q(CAT.sched.get(c.key).label)} is on the production schedule, not on the advance form. The page examines this rule only when the advance form changes. Use an advance field.`);
        live.push(c);
        return;
      }
      if (!c.values.length) {
        P('bad', c.op === 'is' ? `${q(c.raw)} has no answer after the “=”. It cannot be true, thus ${What.toLowerCase()} does not show.`
                               : `${q(c.raw)} has no answer after the “!=”. It is always true and does nothing.`);
        live.push(c);
        return;
      }
      live.push(c);
      const dup = c.values.filter((v, j) => c.values.indexOf(v) !== j);
      if (dup.length) P('warn', `${q(dup[0])} is in the list two times.`, withClause(i, {...c, values: [...new Set(c.values)]}), 'Remove the duplicate');
      if (clauses.findIndex(x => x.raw === c.raw) !== i) P('warn', `The rule ${q(c.raw)} is there two times.`, without(i), 'Remove the duplicate');
      if (f.choices) {
        // An answer with a comma in it is split into pieces: it can't match.
        const comma = f.choices.filter(o => o.includes(',') && o.split(',').map(x => x.trim()).filter(Boolean).every(x => c.values.includes(x)));
        const pieces = new Set(comma.flatMap(o => o.split(',').map(x => x.trim())));
        comma.forEach(o => P('bad', `The answer ${q(o)} has a comma. A condition uses the comma between answers, thus this rule cannot find it. Remove the comma from the text of that option.`));
        const known = f.choices.map(o => _normalizeCondPunct(o).trim());
        c.values.filter(v => !pieces.has(v) && !known.includes(v)).forEach(v => {
          const near = known.find(k => k.toLowerCase() === v.toLowerCase())
            || (f.type === 'checkbox' && /^(yes|on|1|selected|checked)$/i.test(v) ? 'true' : null)
            || (f.type === 'checkbox' && /^(no|off|0)$/i.test(v) ? 'false' : null);
          if (near) {
            P('bad', f.type === 'checkbox' ? `${nameOf(c.key)} is a checkbox. Its answers are true and false, not ${q(v)}.`
                                           : `The answer is ${q(near)}, not ${q(v)}. Capital letters must agree.`,
              withClause(i, {...c, values: c.values.map(x => x === v ? near : x)}), 'Use ' + near);
          } else {
            const open = f.type === 'contact_dropdown' || f.type === 'arts_group_dropdown';
            const list = known.filter(k => k && k !== '-');
            P('warn', `${q(v)} is not ${open ? 'in the list' : 'an answer'} of ${nameOf(c.key)} at this time.`
              + (open || !list.length ? '' : ` Answers: ${list.slice(0, 8).join(' · ')}${list.length > 8 ? '…' : ''}.`));
          }
        });
      } else {
        P('note', `A user types the answer of ${nameOf(c.key)}. The rule is true only if the text is the same` + (f.type === 'date' ? ' (a date is YYYY-MM-DD).' : ', also the capital letters.'));
      }
      if (f.cond && c.key !== self.key) {
        P('note', `${nameOf(c.key)} has a condition also. If the form hides it, its answer stays and this rule continues to use it.`);
      }
    });

    // Rules on the same field, together: which of its answers pass them all?
    // (A multi-select can hold several answers at once: its own rule.)
    let verdict = live.length ? 'sometimes' : 'always';
    const keys = [...new Set(live.map(c => c.key))];
    const always = [];
    keys.forEach(k => {
      const f = CAT.byKey.get(k), own = live.filter(c => c.key === k);
      const usable = own.every(c => c.values.length);
      if (own.some(c => c.op === 'is' && !c.values.length)) { verdict = 'never'; return; }
      if (f && f.multi) {
        const dom = f.choices.map(o => _normalizeCondPunct(o).trim());
        const hits = c => c.values.some(v => dom.includes(v));
        // A pick that a '!=' rule refuses can't make an '=' rule true.
        const refused = own.filter(c => c.op === 'not').flatMap(c => c.values);
        if (own.some(c => c.op === 'is' && !c.values.some(v => dom.includes(v) && !refused.includes(v)))) {
          verdict = 'never';
          if (own.every(c => c.op === 'not' || hits(c))) P('bad', `The rules for ${nameOf(k)} do not agree. No answer makes all of them true.`);
        }
        else if (own.every(c => c.op === 'not' && !hits(c))) always.push(k);
        return;
      }
      const is = own.filter(c => c.op === 'is');
      const pass = v => own.every(c => c.op === 'is' ? c.values.includes(v) : !c.values.includes(v));
      if (is.length && !is[0].values.some(pass)) {
        verdict = 'never';
        if (own.length > 1) P('bad', `The rules for ${nameOf(k)} do not agree. No answer makes all of them true.`);
        return;
      }
      if (f && f.choices && f.choices.length && !['contact_dropdown', 'arts_group_dropdown'].includes(f.type)) {
        const dom = f.choices.map(o => _normalizeCondPunct(o).trim());
        if (!dom.some(pass)) {
          verdict = 'never';
          if (!problems.some(p => p.level === 'bad')) P('bad', `None of the answers of ${nameOf(k)} makes this true.`);
        } else if (dom.every(pass)) always.push(k);
      } else if (!usable) always.push(k);
    });
    if (verdict === 'sometimes' && always.length === keys.length) {
      verdict = 'always';
      if (!problems.some(p => p.level === 'bad')) P('warn', `All answers make this true, thus the condition does nothing.`);
    }
    if (kind === 'field' && self.key) {
      const loop = loopFrom(self.key, cond || '');
      if (loop && loop.length > 2) P('warn', `These fields control each other in a circle: ${loop.map(nameOf).join(' → ')}. They can become hidden together.`);
    }

    const parts = live.filter(c => c.values.length).map(clauseText);
    let lead;
    if (verdict === 'never') lead = `${What} does not show at any time with this condition.`;
    else if (!live.length) lead = `${What} always shows, because the app ignores this condition.`;
    else if (verdict === 'always') lead = `${What} always shows.`;
    else lead = parts.length === 1 ? `${What} shows only when ${parts[0]}.` : `${What} shows only when all of these are true:`;
    return {empty: false, verdict, lead, parts: parts.length > 1 || verdict !== 'sometimes' ? parts : [], problems};
  }
  function oneLine(a) {
    return a.verdict === 'sometimes' && a.parts.length ? a.lead.replace(' all of these are true:', ' ') + a.parts.join(' AND ') + '.' : a.lead;
  }

  // ── Drawing ──────────────────────────────────────────────────────────────
  const ICON = {bad: '✕', warn: '!', note: 'i'}, WORD = {bad: 'Problem', warn: 'Examine', note: 'Note'};
  function drawProblems(list, apply) {
    return h('ul', {class: 'fc-probs'}, list.map(p => h('li', {class: 'fc-p fc-' + p.level},
      h('span', {class: 'fc-ico', role: 'img', 'aria-label': WORD[p.level], text: ICON[p.level]}),
      h('span', {text: p.text}),
      p.fix != null && apply ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: p.fixLabel || 'Correct it', title: p.fix, onclick: () => apply(p.fix)}) : null)));
  }
  function drawExplain(a, apply) {
    const box = h('div', {class: 'fc-explain fc-v-' + (a.problems.some(p => p.level === 'bad') ? 'bad' : a.verdict)},
      h('div', {class: 'fc-lead', text: a.lead}),
      a.parts.length ? h('ol', {class: 'fc-parts'}, a.parts.map(t => h('li', {text: t}))) : null);
    if (a.problems.length) box.append(drawProblems(a.problems, apply));
    return box;
  }

  /* The builder: rules as rows, two ways with the text. `get` / `set` read and
     write the condition text; self as in analyze(). Returns {refresh}. */
  let _uid = 0;
  function mount(host, o) {
    const id = 'fc' + (++_uid);
    let rows = [], last = null;
    const out = h('div', {'aria-live': 'polite'}), body = h('div', {class: 'fc-rows'});
    const editable = o.editable !== false;
    host.replaceChildren(out, body);
    const complete = r => !r.op || (r.key && r.values.length);
    function write() {
      last = serialize(rows.filter(complete));
      o.set(last);
      explain();
    }
    function explain() {
      const a = analyze(o.get(), o.self ? o.self() : {});
      out.replaceChildren(a.empty && o.hideEmpty ? '' : drawExplain(a, editable ? fix => { o.set(fix); refresh(); } : null));
    }
    function refresh() {
      const t = o.get();
      if (t !== last || !rows.length) { rows = parseShowWhen(t); last = t; }
      explain();
      drawRows();
    }
    function fieldSelect(r, i) {
      const sel = h('select', {class: 'field-input field-input-sm', 'aria-label': `Rule ${i + 1}: field`});
      sel.append(h('option', {value: '', text: '— Select a field —'}));
      const selfKey = o.self ? o.self().key : '';
      const groups = new Map();
      CAT.fields.forEach(f => {
        if (f.retired || NO_VALUE[f.type] || (f.key === selfKey && f.key !== r.key)) return;
        if (!groups.has(f.section)) { const g = h('optgroup', {label: f.section || 'Fields'}); groups.set(f.section, g); sel.append(g); }
        groups.get(f.section).append(h('option', {value: f.key, text: f.label}));
      });
      if (r.key && !Array.from(sel.options).some(x => x.value === r.key)) sel.append(h('option', {value: r.key, text: r.key + ' (not on the form)'}));
      sel.value = r.key;
      sel.addEventListener('change', () => { r.key = sel.value; r.values = []; write(); drawRows(`${id}-f${i}`); });
      sel.id = `${id}-f${i}`;
      return sel;
    }
    function valuePicker(r, i) {
      const f = CAT.byKey.get(r.key);
      if (!r.key) return h('span', {class: 'text-dim', text: ''});
      if (f && f.choices) {
        const known = f.choices.map(c => _normalizeCondPunct(c).trim()).filter(Boolean);   // '' can't be written in a condition
        const all = known.concat(r.values.filter(v => !known.includes(v)));
        return h('div', {class: 'fc-vals', role: 'group', 'aria-label': `Rule ${i + 1}: answers`}, [...new Set(all)].map((v, j) => {
          const comma = v.includes(',');
          const cb = h('input', {type: 'checkbox', id: `${id}-v${i}-${j}`});
          cb.checked = r.values.includes(v);
          cb.disabled = comma && !cb.checked;
          cb.addEventListener('change', () => {
            r.values = cb.checked ? r.values.concat(v) : r.values.filter(x => x !== v);
            write();
          });
          return h('label', {class: 'fc-val' + (known.includes(v) ? '' : ' fc-val-odd'),
            title: comma ? 'This answer has a comma. A condition cannot use it.' : known.includes(v) ? null : 'Not an answer of this field at this time'},
            cb, f.type === 'checkbox' ? (v === 'true' ? 'Selected' : v === 'false' ? 'Not selected' : v) : valWord(v, f));
        }));
      }
      const t = h('input', {type: 'text', class: 'field-input field-input-sm', placeholder: 'Answer, or answers with commas', 'aria-label': `Rule ${i + 1}: answers`});
      t.value = r.values.join(', ');
      t.addEventListener('input', () => { r.values = _normalizeCondPunct(t.value).split(',').map(v => v.trim()).filter(Boolean); write(); });
      return t;
    }
    function drawRows(focusId) {
      if (!editable) { body.replaceChildren(); return; }
      body.replaceChildren(...rows.map((r, i) => {
        const del = h('button', {type: 'button', class: 'btn btn-xs btn-danger-ghost', text: '×', title: 'Remove this rule', 'aria-label': `Remove rule ${i + 1}`,
          onclick: () => { rows.splice(i, 1); write(); drawRows(`${id}-add`); }});
        if (!r.op) return h('div', {class: 'fc-row'}, h('code', {text: r.raw}), del);
        const op = h('select', {class: 'field-input field-input-sm fc-op', 'aria-label': `Rule ${i + 1}: comparison`},
          h('option', {value: 'is', text: 'is one of'}), h('option', {value: 'not', text: 'is not one of'}));
        op.value = r.op;
        op.addEventListener('change', () => { r.op = op.value; write(); });
        return h('div', {class: 'fc-row'}, h('span', {class: 'fc-and', text: i ? 'AND' : 'WHEN'}), fieldSelect(r, i), op, del, valuePicker(r, i));
      }), h('button', {type: 'button', id: `${id}-add`, class: 'btn btn-xs btn-ghost', text: '+ Add a rule',
        onclick: () => { rows.push({raw: '', key: '', op: 'is', values: []}); drawRows(`${id}-f${rows.length - 1}`); }}));
      if (focusId) { const e = document.getElementById(focusId); if (e) e.focus(); }
    }
    refresh();
    return {refresh};
  }

  // ── The field dialog ─────────────────────────────────────────────────────
  let _modal = null, _fieldB = null, _optLine = -1;
  const mEl = n => _modal && _modal.querySelector(`[name="${n}"]`);
  const selfField = () => ({kind: 'field', key: (mEl('field_key') || {}).value || ''});
  function optLines() { return ((mEl('options_text') || {}).value || '').split('\n'); }
  const optSplit = l => { const i = l.indexOf('|'); return i === -1 ? [l.trim(), ''] : [l.slice(0, i).trim(), l.slice(i + 1).trim()]; };
  function drawOptions() {
    const host = document.getElementById('fc-options-host');
    if (!host || !CAT) return;
    const lines = optLines();
    const withCond = lines.some(l => optSplit(l)[1]);
    const list = h('div', {class: 'fc-opts'});
    lines.forEach((line, n) => {
      const [val, cond] = optSplit(line);
      if (!line.trim() || (!cond && !withCond && n !== _optLine && _optLine !== -2)) return;
      const a = analyze(cond, {kind: 'option', key: selfField().key});
      const sum = h('span', {class: 'text-dim', text: cond ? oneLine(a) : 'Always shows.'});
      const row = h('div', {class: 'fc-opt'},
        h('div', {class: 'fc-opt-h'}, h('strong', {text: val || '(empty)'}),
          _optLine === n ? null : sum,   // the open builder explains it below
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: _optLine === n ? 'Close' : cond ? 'Edit' : 'Add a condition',
            onclick: () => { _optLine = _optLine === n ? -2 : n; drawOptions(); }})));
      if (_optLine === n) {
        const bh = h('div');
        row.append(bh);
        mount(bh, {self: () => ({kind: 'option', key: selfField().key}),
          get: () => optSplit(optLines()[n] || '')[1],
          set: t => { const ls = optLines(); ls[n] = val + (t ? ' | ' + t : ''); mEl('options_text').value = ls.join('\n'); }});
      } else if (a.problems.some(p => p.level !== 'note')) {
        row.append(drawProblems(a.problems.filter(p => p.level !== 'note'), fix => {
          const ls = optLines(); ls[n] = val + ' | ' + fix; mEl('options_text').value = ls.join('\n'); drawOptions();
        }));
      }
      list.append(row);
    });
    const any = lines.some(l => l.trim());
    host.replaceChildren(list.children.length ? list
      : any ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Set a condition on an option…', onclick: () => { _optLine = -2; drawOptions(); }}) : '');
  }
  function openInModal(modal) {
    const host = document.getElementById('fc-field-host');
    if (!host) return;
    _modal = modal; _fieldB = null; _optLine = -1;
    host.replaceChildren();
    const oh = document.getElementById('fc-options-host');
    if (oh) oh.replaceChildren();
    if (!modal.dataset.fcBound) {
      modal.dataset.fcBound = '1';
      mEl('conditional_show_when').addEventListener('input', () => { if (_fieldB) _fieldB.refresh(); });
      mEl('field_key').addEventListener('change', refreshModal);
      mEl('options_text').addEventListener('input', () => { _optLine = _optLine === -1 ? -1 : -2; drawOptions(); });
    }
    load().then(() => {
      if (_modal !== modal || modal.style.display === 'none') return;
      const input = mEl('conditional_show_when');
      _fieldB = mount(host, {self: selfField, get: () => input.value, set: t => { input.value = t; }});
      drawOptions();
    }).catch(() => {
      host.replaceChildren(h('p', {class: 'field-hint', text: 'The app could not load the form to check the condition. You can type the condition.'}));
    });
  }
  function refreshModal() {
    if (_fieldB) _fieldB.refresh();
    if (CAT) drawOptions();
  }

  // ── The Conditions tab ───────────────────────────────────────────────────
  /* Every condition on the live form: {field, option (value | null), cond, a}. */
  function allConditions() {
    const out = [];
    CAT.fields.filter(f => !f.retired).forEach(f => {
      if (f.cond) out.push({field: f, option: null, cond: f.cond, a: analyze(f.cond, {kind: 'field', key: f.key})});
      f.options.forEach(x => { if (x.cond) out.push({field: f, option: x.value, cond: x.cond, a: analyze(x.cond, {kind: 'option', key: f.key})}); });
    });
    return out;
  }
  function drawList() {
    const host = document.getElementById('fc-list');
    if (!host || !CAT) return;
    const by = document.getElementById('fc-group').value;
    const find = document.getElementById('fc-find').value.trim().toLowerCase();
    const only = document.getElementById('fc-only').checked;
    const all = allConditions();
    const real = x => x.a.problems.filter(p => p.level !== 'note');
    const rows = all.filter(x => (!only || real(x).length)
      && (!find || [x.field.label, x.field.key, x.option || '', x.cond, oneLine(x.a)].join(' ').toLowerCase().includes(find)));
    const nBad = all.filter(x => real(x).length).length;
    document.getElementById('fc-count').textContent =
      `${all.length} condition${all.length === 1 ? '' : 's'}` + (nBad ? ` · ${nBad} with a problem` : all.length ? ' · no problems' : '');
    if (!rows.length) {
      host.replaceChildren(h('p', {class: 'text-dim', style: 'font-size:12px', text: all.length ? 'No condition agrees with these filters.' : 'No field or option on the form has a condition.'}));
      return;
    }
    const groups = new Map();
    const push = (g, x) => { if (!groups.has(g)) groups.set(g, []); groups.get(g).push(x); };
    rows.forEach(x => {
      if (by === 'field') { push(x.field.section, x); return; }
      const keys = [...new Set(parseShowWhen(x.cond).filter(c => c.op && c.key).map(c => c.key))];
      (keys.length ? keys : ['(cannot read)']).forEach(k => {
        const f = CAT.byKey.get(k);
        push((f ? f.label + ' — ' : '') + k, x);
      });
    });
    host.replaceChildren(...[...groups].map(([g, xs]) => h('div', {class: 'fc-group'},
      h('h4', {text: by === 'field' ? g : `${g} controls ${xs.length} item${xs.length === 1 ? '' : 's'}`}),
      xs.map(x => h('div', {class: 'fc-item'},
        h('div', {class: 'fc-item-h'},
          h('strong', {text: x.field.label}),
          x.option != null ? h('span', {class: 'field-type-badge', text: 'option: ' + (x.option || '(empty)')}) : null,
          h('code', {class: 'fc-code', text: x.cond}),
          window.READONLY_VIEW ? null : h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Edit', 'aria-label': 'Edit ' + x.field.label,
            onclick: () => window.openFieldModal(x.field.id)})),
        h('div', {class: 'fc-item-t', text: oneLine(x.a)}),
        real(x).length ? drawProblems(real(x)) : null)))));
  }
  let _listBound = false;
  function openList() {
    if (_listBound) return;
    _listBound = true;
    load().then(() => {
      ['fc-group', 'fc-only'].forEach(i => document.getElementById(i).addEventListener('change', drawList));
      document.getElementById('fc-find').addEventListener('input', drawList);
      drawList();
      const input = document.getElementById('fc-try');
      const b = mount(document.getElementById('fc-try-host'), {hideEmpty: true, get: () => input.value, set: t => { input.value = t; }});
      input.addEventListener('input', b.refresh);
      document.getElementById('fc-copy').addEventListener('click', () => {
        if (!input.value) return;
        const ok = () => window.showSaveToast && window.showSaveToast('Copied');
        // The clipboard API needs HTTPS; on the LAN use the old command.
        if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(input.value).then(ok, () => {});
        else { input.select(); if (document.execCommand('copy')) ok(); }
      });
    }).catch(() => {
      _listBound = false;
      document.getElementById('fc-list').replaceChildren(h('p', {class: 'text-dim', text: 'The app could not load the conditions. Select the tab again.'}));
    });
  }

  window.FormCond = {load, setCatalog, analyze, oneLine, mount, openInModal, refreshModal, openList};

  // Back to the sub-tab a save's page reload came from.
  document.addEventListener('DOMContentLoaded', () => {
    let t = null;
    try { t = sessionStorage.getItem('settings.ftab'); } catch (_) {}
    if (['schedule', 'conditions', 'templates'].includes(t) && document.getElementById('ftab-' + t)) window.switchFieldsTab(t);
  });
})();
