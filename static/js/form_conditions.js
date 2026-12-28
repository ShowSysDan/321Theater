/*
 * 3·2·1→Theater — advance form conditions: what they do, what is wrong, and a
 * builder (3.99.0). Settings → Form Fields (the field dialog + the Conditions
 * tab) and the form preview.
 *
 * Deterministic: it reads a condition with app.js parseShowWhenGroups(), the SAME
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
    if (v !== '-') return v === '' ? '(no answer)' : v;
    return dashBlank(f) ? '“—” (no answer)' : f && f.type === 'contact_dropdown' ? 'N/A' : '“-”';
  }
  function nameOf(key) {
    const f = CAT.byKey.get(key);
    return f ? q(f.label) : q(key);
  }
  /* The answer that means "nothing selected / typed" for this trigger; null =
     the control always has an answer. */
  function blankVal(f) {
    if (dashBlank(f)) return '-';
    if (f && !f.multi && f.choices && !f.choices.includes('')) return null;
    return '';
  }
  const isBlank = (c, f) => c.values.length === 1 && c.values[0] === blankVal(f);
  const enc = v => v === '' ? '""' : v;
  const clauseStr = c => c.op ? c.key + (c.op === 'not' ? '!=' : '=') + c.values.map(enc).join(',') : c.raw;
  /* Groups → text. After '||' a rule must come first, or the parser would read
     the '||' as text: a part with no key or no "=" (ignored anyway) goes behind. */
  function serialize(groups) {
    return groups.map((g, i) => {
      const lead = c => c.op && c.key, ops = g.filter(lead);
      return (!i || !g.length || lead(g[0])) ? g : ops.length ? ops.concat(g.filter(c => !lead(c))) : [];
    }).filter(g => g.length).map(g => g.map(clauseStr).join(' && ')).join(' || ');
  }
  /* Can this answer be written in a condition and read back as itself? */
  function canWrite(v) {
    if (/&&|\|\|/.test(v)) return false;
    const g = parseShowWhenGroups('k=' + enc(v) + ' || k=1');
    return g.length === 2 && g[0].length === 1 && g[0][0].key === 'k' && g[0][0].values.length === 1 && g[0][0].values[0] === _normalizeCondPunct(v).trim();
  }
  function clauseText(c) {
    const f = CAT.byKey.get(c.key), name = nameOf(c.key);
    if (f && f.type === 'checkbox') {
      const yes = c.values.includes('true'), no = c.values.includes('false');
      if (yes !== no) return `${name} is ${(yes === (c.op === 'is')) ? 'selected' : 'not selected'}`;
    }
    if (isBlank(c, f)) return `${name} has ${c.op === 'is' ? 'no' : 'an'} answer`;
    const vals = c.values.map(v => valWord(v, f));
    if (f && f.multi) {
      return c.op === 'is' ? `the selections in ${name} include ${joinOr(vals)}`
                           : `the selections in ${name} do not include ${joinOr(vals)}`;
    }
    if (c.op === 'is') return `${name} is ${joinOr(vals)}`;
    const blankIn = c.values.includes(blankVal(f)) || blankVal(f) === null;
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
     verdict: 'never' | 'always' | 'sometimes', for the whole form (all
     groups together; exact for triggers with a fixed list of answers: it must
     agree with app.js evaluateAllConditionals). problems: [{level: 'bad' |
     'warn' | 'note', text, fix (a whole new condition), fixLabel}]. */
  function analyze(cond, self) {
    self = self || {};
    const kind = self.kind === 'option' ? 'option' : 'field';
    const What = kind === 'option' ? 'This option' : 'This field';
    const groups = parseShowWhenGroups(cond || '');
    const problems = [];
    const P = (level, text, fix, fixLabel) => { if (!problems.some(p => p.text === text)) problems.push({level, text, fix: fix == null ? null : fix, fixLabel}); };
    if (!groups.length) return {empty: true, verdict: 'always', lead: `${What} always shows (no condition).`, parts: [], problems};
    const many = groups.length > 1;

    const liveGroups = [];    // the clauses the form really evaluates, by group
    groups.forEach((clauses, gi) => {
    const inGroup = g => serialize(groups.map((x, j) => j === gi ? g : x));
    const withClause = (i, c) => inGroup(clauses.map((x, j) => j === i ? c : x));
    const without = i => inGroup(clauses.filter((_, j) => j !== i));
    const live = [];
    if (many && groups.findIndex(g => g.map(clauseStr).join('&&') === clauses.map(clauseStr).join('&&')) !== gi) {
      P('warn', `The part ${q(clauses.map(clauseStr).join(' && '))} is there two times.`, inGroup([]), 'Remove the duplicate');
    }
    clauses.forEach((c, i) => {
      if (/\|\|/.test(c.raw) && !c.values.some(v => /\|\|/.test(v) && ((CAT.byKey.get(c.key) || {}).choices || []).includes(v))) {
        P('bad', `In ${q(c.raw)}, there is no rule after “||”. Write a full rule on each side of “||”, for example “a=Yes || b=Yes”.`);
        if (c.op) live.push(c);
        return;
      }
      if (!c.op) {
        P('bad', `The app ignores ${q(c.raw)}: it has no “=” or “!=”.`, clauses.length > 1 || many ? without(i) : null, 'Remove it');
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
      const blank = blankVal(f);
      if (c.values.includes('') && blank !== '') {
        P('bad', blank === null ? `${nameOf(c.key)} always has an answer, thus “""” (no answer) does nothing here.`
                                : `For ${nameOf(c.key)}, the text for “no answer” is “-”, not “""”.`,
          blank === null ? null : withClause(i, {...c, values: [...new Set(c.values.map(v => v || '-'))]}), 'Use -');
      }
      if (f.choices) {
        // An answer with a comma in it is split into pieces: it can't match.
        const comma = f.choices.filter(o => o.includes(',') && o.split(',').map(x => x.trim()).filter(Boolean).every(x => c.values.includes(x)));
        const pieces = new Set(comma.flatMap(o => o.split(',').map(x => x.trim())));
        comma.forEach(o => P('bad', `The answer ${q(o)} has a comma. A condition uses the comma between answers, thus this rule cannot find it. Remove the comma from the text of that option.`));
        const known = f.choices.map(o => _normalizeCondPunct(o).trim());
        c.values.filter(v => v && !pieces.has(v) && !known.includes(v)).forEach(v => {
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
      } else if (c.values.some(v => v)) {
        P('note', `A user types the answer of ${nameOf(c.key)}. The rule is true only if the text is the same` + (f.type === 'date' ? ' (a date is YYYY-MM-DD).' : ', also the capital letters.'));
      }
      if (f.cond && c.key !== self.key) {
        P('note', `${nameOf(c.key)} has a condition also. If the form hides it, its answer stays and this rule continues to use it.`);
      }
    });

    if (live.length) liveGroups.push(live);
    });

    // Can each group be true? In a group, rules on different fields can't
    // disagree, so the rules of each field are examined together. (A
    // multi-select can hold several answers at once: its own rule.)
    const nBad = () => problems.filter(p => p.level === 'bad').length;
    const dead = liveGroups.map(live => {
      const where = liveGroups.length > 1 ? ` (${q(live.map(clauseStr).join(' && '))})` : '';
      let never = false;
      [...new Set(live.map(c => c.key))].forEach(k => {
        const f = CAT.byKey.get(k), own = live.filter(c => c.key === k);
        if (own.some(c => c.op === 'is' && !c.values.length)) { never = true; return; }
        const holds = vs => own.every(c => vs.some(v => c.values.includes(v)) === (c.op === 'is'));
        if (!candidates(f, own).some(holds)) {
          never = true;
          const each = own.every(c => candidates(f, [c]).some(vs => vs.some(v => c.values.includes(v)) === (c.op === 'is')));
          if (own.length > 1 && each) P('bad', `The rules for ${nameOf(k)} do not agree. No answer makes all of them true.${where}`);
          else if (!nBad()) P('bad', `None of the answers of ${nameOf(k)} makes this true.${where}`);
        }
      });
      return never;
    });
    let verdict = !liveGroups.length ? 'always' : dead.every(Boolean) ? 'never' : 'sometimes';
    if (verdict === 'sometimes') {
      dead.forEach((d, i) => { if (d) P('warn', `This part cannot be true at any time: ${q(liveGroups[i].map(clauseStr).join(' && '))}. Only the other parts can show ${kind === 'option' ? 'the option' : 'the field'}.`); });
      if (alwaysTrue(liveGroups)) {
        verdict = 'always';
        if (!nBad()) P('warn', `All answers make this true, thus the condition does nothing.`);
      }
    }
    if (kind === 'field' && self.key) {
      const loop = loopFrom(self.key, cond || '');
      if (loop && loop.length > 2) P('warn', `These fields control each other in a circle: ${loop.map(nameOf).join(' → ')}. They can become hidden together.`);
    }

    const said = liveGroups.map(g => g.filter(c => c.values.length).map(clauseText)).filter(g => g.length);
    const any = said.length > 1;
    const parts = any ? said.map(g => g.join(' AND ')) : said[0] || [];
    let lead;
    if (verdict === 'never') lead = `${What} does not show at any time with this condition.`;
    else if (!liveGroups.length) lead = `${What} always shows, because the app ignores this condition.`;
    else if (verdict === 'always') lead = `${What} always shows.`;
    else lead = parts.length === 1 ? `${What} shows only when ${parts[0]}.` : `${What} shows only when ${any ? 'one or more' : 'all'} of these are true:`;
    return {empty: false, verdict, lead, any, parts: parts.length > 1 || verdict !== 'sometimes' ? parts : [], problems};
  }
  // The answers of a trigger with a fixed list; null = any answer is possible
  // (typed text, or a list that other pages change: contacts, arts groups).
  function closedChoices(f) {
    return f && f.choices && (f.multi || f.choices.length) && !['contact_dropdown', 'arts_group_dropdown'].includes(f.type)
      ? f.choices.map(o => _normalizeCondPunct(o).trim()) : null;
  }
  const _OTHER = '\u0000';   // stands for all the answers that no rule names
  /* What the trigger can hold, as far as these rules can tell: one answer
     each, or each set of picks of a multi-select ([''] = none). [] = too many. */
  function answerSets(f, own) {
    const dom = closedChoices(f), named = [...new Set(own.flatMap(c => c.values))];
    if (!dom) return [...new Set(named.concat('', _OTHER))].map(v => [v]);
    const seen = named.filter(v => dom.includes(v)), other = dom.some(v => (v || !f.multi) && !named.includes(v));
    if (!f.multi) return (other ? seen.concat(_OTHER) : seen).map(v => [v]);
    const picks = seen.filter(Boolean).concat(other ? _OTHER : []);
    if (picks.length > 12) return [];
    return Array.from({length: 1 << picks.length}, (_, m) => m ? picks.filter((_, i) => m >> i & 1) : ['']);
  }
  /* Enough answers to know if rules on ONE field can all be true: for a
     multi-select, no pick or every pick that no "!=" rule refuses. */
  function candidates(f, own) {
    if (!f || !f.multi) return answerSets(f, own);
    const no = own.filter(c => c.op === 'not').flatMap(c => c.values);
    const most = closedChoices(f).filter(v => v && !no.includes(v));
    return most.length ? [[''], most] : [['']];
  }
  /* Is the condition true for every combination of answers? Above the limit it
     tells only what one group alone proves. */
  function alwaysTrue(groups) {
    const all = groups.flat(), keys = [...new Set(all.map(c => c.key))];
    const holds = (g, at) => g.every(c => at.get(c.key).some(v => c.values.includes(v)) === (c.op === 'is'));
    const every = (gs, ks) => {
      const sets = ks.map(k => answerSets(CAT.byKey.get(k), gs.flat().filter(c => c.key === k)));
      if (sets.some(x => !x.length) || sets.reduce((n, x) => n * x.length, 1) > 50000) return null;
      const at = new Map();
      const walk = i => i === ks.length ? gs.some(g => holds(g, at)) : sets[i].every(v => { at.set(ks[i], v); return walk(i + 1); });
      return walk(0);
    };
    const whole = every(groups, keys);
    if (whole !== null) return whole;
    return groups.some(g => [...new Set(g.map(c => c.key))].every(k => every([g.filter(c => c.key === k)], [k]) === true));
  }
  function oneLine(a) {
    if (a.verdict !== 'sometimes' || !a.parts.length) return a.lead;
    const both = a.any && a.parts.some(p => p.includes(' AND '));
    return a.lead.replace(/ (all|one or more) of these are true:$/, ' ')
      + a.parts.map(p => both && p.includes(' AND ') ? `(${p})` : p).join(a.any ? ' OR ' : ' AND ') + '.';
  }

  const shortLine = a => { const t = oneLine(a).replace(/^This (field|option) /, ''); return t[0].toUpperCase() + t.slice(1); };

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
      a.parts.length ? h(a.any ? 'ul' : 'ol', {class: 'fc-parts'}, a.parts.map(t => h('li', {text: t}))) : null);
    if (a.problems.length) box.append(drawProblems(a.problems, apply));
    return box;
  }

  /* The builder: rules as rows, two ways with the text. `get` / `set` read and
     write the condition text; self as in analyze(). o.always = the words of
     the "no condition" choice (without it there is no choice, only rules);
     o.start = open on "Only when…".
     Text it did not change is never written back, and a rule that was saved
     without its answer (or its key) is no reason to refuse a save until the
     user changes it: raw = its text, '' once a control changed it.
     → {refresh(saved), unfinished(), untouched()}; saved = the text now in the
     box is the saved one.
     A box is what the user sees as a group: 'all' = one group of the text,
     'any' = one group per rule. Boxes are joined by OR. */
  let _uid = 0;
  const OPS = {is: 'is', isnot: 'is not', oneof: 'is one of', noneof: 'is none of', has: 'has an answer', none: 'has no answer', yes: 'is selected', no: 'is not selected'};
  const OPS_MULTI = {oneof: 'includes', noneof: 'does not include', has: 'has an answer', none: 'has no answer'};
  function toBoxes(text) {
    const boxes = [];
    let run = null;
    parseShowWhenGroups(text).forEach(g => {
      if (g.length > 1) { run = null; boxes.push({join: 'all', rules: g}); return; }
      if (run) { run.rules.push(g[0]); run.join = 'any'; } else boxes.push(run = {join: 'all', rules: [g[0]]});
    });
    return boxes;
  }
  /* The comparison a rule shows as (r.ui once the user picked one). */
  function uiOf(r, f) {
    if (r.ui) return r.ui;
    if (f && f.type === 'checkbox') {
      const yes = r.values.includes('true');
      if (yes !== r.values.includes('false')) return yes === (r.op === 'is') ? 'yes' : 'no';
    }
    if (isBlank(r, f)) return r.op === 'is' ? 'none' : 'has';
    return (r.values.length > 1 || (f && f.multi)) ? (r.op === 'is' ? 'oneof' : 'noneof') : r.op === 'is' ? 'is' : 'isnot';
  }
  function mount(host, o) {
    const id = 'fc' + (++_uid);
    const editable = o.editable !== false;
    let boxes = [], last = null, on = !o.always;
    const out = h('div', {'aria-live': 'polite'}), body = h('div', {class: 'fc-rows'}), mode = h('div', {class: 'fc-mode', role: 'group'});
    host.replaceChildren(mode, body, out);
    let saved = new Set();
    const complete = r => !r.op || (r.key && r.values.length) || (r.raw && saved.has(r.raw));
    const newRule = () => ({raw: '', key: '', op: 'is', values: []});
    // The control that had the focus is often drawn again: never lose it.
    const focus = i => { const e = document.getElementById(i) || mode.querySelector('input:checked') || body.querySelector('select, input, button'); if (e) e.focus(); };
    const open = () => on && boxes.some(b => b.rules.some(r => !complete(r)));
    function write() {
      last = on ? serialize(boxes.flatMap(b => {
        const rs = b.rules.filter(complete);
        return b.join === 'any' ? rs.map(x => [x]) : [rs];
      })) : '';
      o.set(last);
      explain();
    }
    function explain() {
      const a = analyze(o.get(), o.self ? o.self() : {});
      out.replaceChildren(a.empty && (o.always || o.hideEmpty) ? '' : drawExplain(a, editable ? fix => { o.set(fix); refresh(); focus(); } : null));
      if (editable && open()) out.append(h('p', {class: 'field-hint fc-open', text: 'A rule is not complete. The app does not use it.'}));
    }
    function refresh(isSaved) {
      const t = o.get();
      if (isSaved) saved = new Set(parseShowWhen(t).map(c => c.raw));
      if (t !== last) { boxes = toBoxes(t); last = t; if (o.always) on = boxes.length > 0; }
      explain();
      draw();
    }
    function setMode(v) {
      on = v;
      if (on && !boxes.length) boxes = [{join: 'all', rules: [newRule()]}];
      write();
      draw(`${id}-f0-0`);
    }
    function drawMode() {
      if (!o.always || !editable) { mode.replaceChildren(); return; }
      mode.setAttribute('aria-label', 'When to show it');
      mode.replaceChildren(...[[false, o.always], [true, 'Only when…']].map(([v, text]) => {
        const i = h('input', {type: 'radio'});
        i.checked = on === v;
        i.addEventListener('change', () => setMode(v));
        i.setAttribute('name', id + '-mode');
        return h('label', {class: 'fc-radio'}, i, text);
      }));
    }
    function fieldSelect(r, at, n) {
      const sel = h('select', {class: 'field-input field-input-sm fc-field', id: `${id}-f${at}`, 'aria-label': `Rule ${n}: field`});
      sel.append(h('option', {value: '', text: '— Select a field —'}));
      const selfKey = o.self ? o.self().key : '';
      const groups = new Map(), names = CAT.fields.filter(f => !f.retired).map(f => f.label);
      const twins = new Set(names.filter((l, i) => names.indexOf(l) !== i));   // "DETAILS" is on the form many times
      CAT.fields.forEach(f => {
        if (f.retired || NO_VALUE[f.type] || (f.key === selfKey && f.key !== r.key)) return;
        if (!groups.has(f.section)) { const g = h('optgroup', {label: f.section || 'Fields'}); groups.set(f.section, g); sel.append(g); }
        const cant = /[\s=!|,]|&&/.test(f.key) && f.key !== r.key;   // a condition cannot contain such a key
        groups.get(f.section).append(h('option', {value: f.key, disabled: cant, text: (twins.has(f.label) ? `${f.label} (${f.key})` : f.label) + (cant ? ' (you cannot use this key)' : '')}));
      });
      if (r.key && !Array.from(sel.options).some(x => x.value === r.key)) sel.append(h('option', {value: r.key, text: r.key + ' (not on the form)'}));
      sel.value = r.key;
      sel.addEventListener('change', () => {
        const f = CAT.byKey.get(sel.value);
        r.raw = '';
        r.key = sel.value;
        r.ui = f && f.type === 'checkbox' ? 'yes' : f && f.multi ? 'oneof' : 'is';
        r.op = 'is';
        r.values = r.ui === 'yes' ? ['true'] : [];
        write(); draw(`${id}-f${at}`);
      });
      return sel;
    }
    function opSelect(r, f, at, n) {
      const ui = uiOf(r, f), names = f && f.multi ? OPS_MULTI : OPS;
      const list = f && f.type === 'checkbox' ? ['yes', 'no']
        : (f && f.multi ? ['oneof', 'noneof'] : ['is', 'isnot', 'oneof', 'noneof']).concat(blankVal(f) === null ? [] : ['has', 'none']);
      if (!list.includes(ui)) list.push(ui);
      const sel = h('select', {class: 'field-input field-input-sm fc-op', id: `${id}-o${at}`, 'aria-label': `Rule ${n}: comparison`}, list.map(k => h('option', {value: k, text: names[k] || OPS[k]})));
      sel.value = ui;
      sel.addEventListener('change', () => {
        const to = sel.value, kept = ['has', 'none', 'yes', 'no'].includes(uiOf(r, f)) ? [] : r.values;
        r.raw = '';
        r.ui = to;
        r.op = ['is', 'oneof', 'none', 'yes', 'no'].includes(to) ? 'is' : 'not';
        r.values = to === 'has' || to === 'none' ? [blankVal(f) || ''] : to === 'yes' ? ['true'] : to === 'no' ? ['false']
          : to === 'is' || to === 'isnot' ? kept.filter(v => v !== blankVal(f)).slice(0, 1) : kept;
        write(); draw(`${id}-o${at}`);
      });
      return sel;
    }
    function answer(r, f, at, n) {
      const ui = uiOf(r, f), label = `Rule ${n}: ${ui === 'is' || ui === 'isnot' ? 'answer' : 'answers'}`;
      if (!r.key || ['has', 'none', 'yes', 'no'].includes(ui)) return null;
      const one = ui === 'is' || ui === 'isnot';
      if (f && f.choices) {
        const known = [...new Set(f.choices.map(c => _normalizeCondPunct(c).trim()))];
        const cant = known.filter(v => !canWrite(v));
        const odd = r.values.filter(v => !known.includes(v));
        const hint = cant.length ? h('p', {class: 'field-hint', text: 'You cannot use an answer that has a comma, “&&” or “||”. First, change the text of that option.'}) : null;
        const word = v => f.type === 'checkbox' ? (v === 'true' ? 'Selected' : v === 'false' ? 'Not selected' : v) : valWord(v, f);
        if (one) {
          const sel = h('select', {class: 'field-input field-input-sm', id: `${id}-a${at}`, 'aria-label': label}, h('option', {value: '', text: '— Select an answer —'}));
          known.concat(odd).forEach(v => {
            if (v === '' || (v === blankVal(f) && !r.values.includes(v))) return;   // "has no answer" is a comparison
            const x = h('option', {value: v, text: word(v) + (odd.includes(v) ? ' (not an answer at this time)' : '')});
            x.disabled = cant.includes(v) && !r.values.includes(v);
            sel.append(x);
          });
          sel.value = r.values[0] || '';
          sel.addEventListener('change', () => { r.raw = ''; r.ui = ui; r.values = sel.value ? [sel.value] : []; write(); });
          return h('div', {class: 'fc-ans'}, sel, hint);
        }
        const all = f.multi ? known.filter(Boolean).concat(odd) : known.concat(odd);
        return h('div', {class: 'fc-ans'}, h('div', {class: 'fc-vals', role: 'group', 'aria-label': label}, [...new Set(all)].map((v, j) => {
          const cb = h('input', {type: 'checkbox', id: `${id}-v${at}-${j}`});
          cb.checked = r.values.includes(v);
          cb.disabled = cant.includes(v) && !cb.checked;
          cb.addEventListener('change', () => {
            r.raw = '';
            r.ui = ui;
            r.values = cb.checked ? r.values.concat(v) : r.values.filter(x => x !== v);
            write();
          });
          return h('label', {class: 'fc-val' + (odd.includes(v) ? ' fc-val-odd' : ''), title: odd.includes(v) ? 'Not an answer of this field at this time' : null}, cb, word(v));
        })), hint);
      }
      // Typed text. A date / time gets its own control, but only for a value
      // that control can show.
      const kind = one && f && {date: /^$|^\d{4}-\d\d-\d\d$/, time: /^$|^\d\d:\d\d$/}[f.type];
      const t = h('input', {type: kind && kind.test(r.values[0] || '') ? f.type : 'text', class: 'field-input field-input-sm', id: `${id}-a${at}`,
        placeholder: one ? 'The full text of the answer' : 'Answers, with a comma between them', 'aria-label': label});
      const why = h('p', {class: 'field-hint fc-open', role: 'alert'});
      t.value = one ? r.values.join(', ') : r.values.map(enc).join(', ');
      t.addEventListener('input', () => {
        const txt = _normalizeCondPunct(t.value).trim();
        const vs = one ? [txt].filter(Boolean) : txt.split(',').map(v => v.trim()).filter(Boolean).map(v => v === '""' ? '' : v);
        const bad = vs.filter(v => v && !canWrite(v));
        r.raw = '';
        r.ui = ui;
        r.values = bad.length ? [] : vs;
        why.textContent = bad.length ? `A condition cannot use ${q(bad[0])}: ${bad[0].includes(',') ? 'it has a comma. Select “is one of” to give more than one answer' : 'the characters “&&”, “||” and “!=” have a special function'}.` : '';
        write();
      });
      return h('div', {class: 'fc-ans'}, t, why);
    }
    function draw(focusId) {
      drawMode();
      if (!editable || !on) { body.replaceChildren(); if (focusId) focus(focusId); return; }
      const mixed = boxes.length > 1;
      let n = 0;
      const kids = boxes.flatMap((b, bi) => {
        const rows = b.rules.map((r, ri) => {
          const at = `${bi}-${ri}`, num = ++n, f = CAT.byKey.get(r.key);
          const del = h('button', {type: 'button', class: 'btn btn-xs btn-danger-ghost fc-del', text: '×', title: 'Remove this rule', 'aria-label': `Remove rule ${num}`, onclick: () => {
            b.rules.splice(ri, 1);
            if (!b.rules.length) boxes.splice(bi, 1);
            if (!boxes.length && o.always) on = false;
            write(); draw(boxes.length ? `${id}-add${Math.min(bi, boxes.length - 1)}` : `${id}-add`);
          }});
          const and = ri ? h('span', {class: 'fc-and', text: b.join === 'any' ? 'OR' : 'AND'}) : null;
          if (!r.op) return h('div', {class: 'fc-row'}, and, h('code', {class: 'fc-code', text: r.raw}), h('span', {class: 'text-dim', text: 'The app ignores this text.'}), del);
          return h('div', {class: 'fc-row'}, and, h('div', {class: 'fc-rule'}, fieldSelect(r, at, num), r.key ? opSelect(r, f, at, num) : null, del, answer(r, f, at, num)));
        });
        const join = h('select', {class: 'field-input field-input-sm fc-join', id: `${id}-j${bi}`, 'aria-label': `Group ${bi + 1}: which rules must be true`},
          h('option', {value: 'all', text: 'ALL'}), h('option', {value: 'any', text: 'ANY'}));
        join.value = b.join;
        join.addEventListener('change', () => { b.join = join.value; write(); draw(`${id}-j${bi}`); });
        return [bi ? h('div', {class: 'fc-or', text: 'OR'}) : null,
          h('div', {class: 'fc-box', role: 'group', 'aria-label': mixed ? `Group ${bi + 1}` : 'Rules'},
            h('div', {class: 'fc-box-h'}, b.rules.length > 1 ? [join, h('span', {text: 'of these rules must be true'})] : h('span', {text: 'This rule must be true'}),
              mixed ? h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Remove group', 'aria-label': `Remove group ${bi + 1}`,
                onclick: () => { boxes.splice(bi, 1); write(); draw(`${id}-add0`); }}) : null),
            rows,
            h('button', {type: 'button', id: `${id}-add${bi}`, class: 'btn btn-xs btn-ghost', text: '+ Add a rule',
              onclick: () => { b.rules.push(newRule()); explain(); draw(`${id}-f${bi}-${b.rules.length - 1}`); }}))];
      });
      body.replaceChildren(...kids.filter(Boolean),
        h('div', {class: 'fc-foot'}, boxes.length
          ? [h('button', {type: 'button', id: `${id}-addg`, class: 'btn btn-xs btn-ghost', text: '+ Add a group',
              onclick: () => { boxes.push({join: 'all', rules: [newRule()]}); explain(); draw(`${id}-f${boxes.length - 1}-0`); }}),
             h('span', {class: 'text-dim', text: mixed ? 'One or more of the groups must be true.' : 'Use a group for “these rules, OR those rules”.'})]
          : h('button', {type: 'button', id: `${id}-add`, class: 'btn btn-xs btn-ghost', text: '+ Add a rule',
              onclick: () => { boxes.push({join: 'all', rules: [newRule()]}); explain(); draw(`${id}-f0-0`); }})));
      if (focusId) focus(focusId);
    }
    refresh(true);
    if (o.start && !on) { on = true; boxes = [{join: 'all', rules: [newRule()]}]; explain(); draw(); }
    return {refresh: isSaved => refresh(isSaved === true), unfinished: open, untouched: () => boxes.every(b => b.rules.every(r => r.op && !r.key))};
  }

  // ── The field dialog ─────────────────────────────────────────────────────
  let _modal = null, _fieldB = null;
  const mEl = n => _modal && _modal.querySelector(`[name="${n}"]`);
  const selfField = () => ({kind: 'field', key: (mEl('field_key') || {}).value || ''});
  const selfOption = () => ({kind: 'option', key: selfField().key});

  /* The options of the open field: [{value, cond, orig, sel}]. THE truth; the
     textarea is a second view of it. `orig` = the stored option: an option
     nobody changed is posted exactly as it was (a blank one stays too). */
  let _opts = [], _open = null, _bulk = null;
  const optLine = x => x.value + (x.cond ? ' | ' + x.cond : '');
  const optSplit = l => { const i = l.indexOf('|'); return i === -1 ? [l.trim(), ''] : [l.slice(0, i).trim(), l.slice(i + 1).trim()]; };
  const optUsed = x => x.value.trim() || (x.orig !== undefined && !x.v0.trim());
  /* 'Stage | venue=A' typed as a label means the same as in the text box. */
  function settle(x) {
    if (x.value === x.v0 || !x.value.includes('|')) return;
    const [value, cond] = optSplit(x.value);
    if (parseShowWhen(cond).some(c => c.op && c.key)) Object.assign(x, {value, cond});
  }
  function setOptions(list) {
    _opts = (list || []).map(x => {
      const obj = x && typeof x === 'object', v = String((obj ? x.value : x) ?? ''), c = obj ? String(x.show_when || '') : '';
      return {value: v, cond: c, orig: x, v0: v, c0: c};
    });
    _open = _bulk = null;
    syncText();
    drawOptions();
  }
  function getOptions() {
    return _opts.filter(optUsed).map(x => x.orig !== undefined && x.value === x.v0 && x.cond === x.c0
      ? (x.orig && typeof x.orig === 'object' ? {value: x.orig.value, ...x.orig} : x.orig)   // the key order it was stored in
      : x.cond ? {value: x.value.trim(), show_when: x.cond} : x.value.trim());
  }
  function syncText() { const t = document.querySelector('#field-modal [name="options_text"]'); if (t) t.value = _opts.filter(optUsed).map(optLine).join('\n'); }
  function readText() {
    const was = _opts.filter(optUsed), lines = mEl('options_text').value.split('\n'), taken = new Set();
    const same = lines.map(l => {
      const x = was.find(o => !taken.has(o) && optLine(o).trim() === l.trim());
      if (x) taken.add(x);
      return x;
    });
    // A changed line stays the same option (its open rules, its selection).
    _opts = lines.map((l, i) => {
      if (same[i]) return same[i];
      const old = lines.length === was.length && !taken.has(was[i]) ? was[i] : null;
      const [value, cond] = old && old.cond && l.endsWith(' | ' + old.cond) ? [l.slice(0, -3 - old.cond.length).trim(), old.cond]
        : old && l.startsWith(old.value + ' | ') ? [old.value, l.slice(old.value.length + 3).trim()] : optSplit(l);
      return value || cond ? Object.assign(old || {}, {value, cond}) : null;
    }).filter(Boolean);
    if (_open && !_opts.includes(_open.x)) _open = null;
    if (_open) _open.b.refresh();
    drawOptions();
  }
  function changed(focusId) { syncText(); drawOptions(); if (focusId) { const e = document.getElementById(focusId); if (e) e.focus(); } }
  /* One panel holds a builder; it is kept across redraws (a rule that is not
     complete exists only in it). */
  function condPanel(get, set, ...foot) {
    const bh = h('div'), b = mount(bh, {always: 'Always', start: true, self: selfOption, get, set});
    return {b, node: h('div', {class: 'fc-opt-b'}, bh, foot)};
  }
  const halfBuilt = p => !!p && p.b.unfinished() && !p.b.untouched();
  /* May the panel that is open go away? Its rules exist only on the screen. */
  function canLeave() {
    const why = halfBuilt(_open) ? UNFINISHED : _bulk && (halfBuilt(_bulk) || _bulk.cond !== _bulk.c0) ? BULK_OPEN : '';
    if (why) alert(why);
    return !why;
  }
  function drawOptions() {
    const host = document.getElementById('fc-options-host');
    if (!host) return;
    const picked = () => _opts.filter(x => x.sel);
    const bulkBtn = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', id: 'fc-bulk-btn', text: 'Show the selected options only when…', onclick: () => {
      if (!canLeave()) return;
      const c = [...new Set(picked().map(x => x.cond))];
      _bulk = {cond: c.length === 1 ? c[0] : ''};
      _bulk.c0 = _bulk.cond;
      Object.assign(_bulk, condPanel(() => _bulk.cond, t => { _bulk.cond = t; },
        h('div', {class: 'fc-foot'},
          h('button', {type: 'button', class: 'btn btn-xs btn-primary', text: 'Apply to the selected options', onclick: () => {
            if (_bulk.b.unfinished()) { alert(UNFINISHED); return; }
            if (!picked().length) { alert('Select one or more options first.'); return; }
            const cond = _bulk.cond;
            picked().forEach(x => { x.cond = cond; x.sel = false; });
            _bulk = _open = null;
            changed('fc-opt-all');
          }}),
          h('button', {type: 'button', class: 'btn btn-xs btn-ghost', text: 'Cancel', onclick: () => { _bulk = null; drawOptions(); document.getElementById('fc-bulk-btn').focus(); }}))));
      _open = null;
      drawOptions();
      _bulk.node.querySelector('select, input').focus();
    }});
    const all = h('input', {type: 'checkbox', id: 'fc-opt-all'});
    const count = h('span', {class: 'text-dim'});
    const tally = () => {
      const n = picked().length;
      all.checked = n > 0 && n === _opts.length;
      all.indeterminate = n > 0 && n < _opts.length;
      bulkBtn.disabled = !n || !CAT;
      count.textContent = n ? `${n} selected` : '';
    };
    all.addEventListener('change', () => { _opts.forEach(x => { x.sel = all.checked; }); drawOptions(); document.getElementById('fc-opt-all').focus(); });
    const add = (at, items) => { _opts.splice(at, 0, ...(items || [{value: '', cond: ''}])); changed(`fc-opt-t${at + (items ? items.length - 1 : 0)}`); };
    const move = (i, d) => { _opts.splice(i + d, 0, _opts.splice(i, 1)[0]); changed(`fc-opt-${d < 0 ? (i + d ? 'u' : 'd') : (i + d < _opts.length - 1 ? 'd' : 'u')}${i + d}`); };
    const rows = _opts.map((x, i) => {
      const name = () => x.value.trim() || `option ${i + 1}`;
      const cb = h('input', {type: 'checkbox', 'aria-label': `Select ${name()}`});
      cb.checked = !!x.sel;
      cb.addEventListener('change', () => { x.sel = cb.checked; tally(); });
      const t = h('input', {type: 'text', class: 'field-input field-input-sm', id: `fc-opt-t${i}`, 'aria-label': `Option ${i + 1}`, placeholder: x.orig !== undefined && !x.v0.trim() ? '(blank option)' : 'Option'});
      t.value = x.value;
      t.addEventListener('input', () => { x.value = t.value; syncText(); });
      t.addEventListener('change', () => {   // no redraw: the click that took the focus must find its button
        settle(x);
        if (t.value === x.value) return;
        t.value = x.value;
        syncText();
        if (_open && _open.x === x) _open.b.refresh();
        else { said.textContent = sentence(); said.title = x.cond; edit.textContent = 'Edit'; }
      });
      t.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); settle(x); add(i + 1); } });
      t.addEventListener('paste', e => {   // a list: one option for each line
        const lines = ((e.clipboardData && e.clipboardData.getData('text')) || '').split(/\r?\n/).map(l => l.trim()).filter(Boolean);
        if (lines.length < 2) return;
        e.preventDefault();
        const items = lines.map(l => { const [value, cond] = optSplit(l); return {value, cond}; });
        if (!x.value && !x.cond && x.orig === undefined) _opts.splice(i, 1);
        add(_opts.includes(x) ? i + 1 : i, items);
      });
      const a = CAT && x.cond ? analyze(x.cond, selfOption()) : null;
      const sentence = () => !x.cond ? 'Always shows' : CAT ? shortLine(analyze(x.cond, selfOption())) : x.cond;
      const isOpen = _open && _open.x === x;
      const btn = (cls, text, label, fn, off) => { const b = h('button', {type: 'button', class: 'btn btn-xs ' + cls, text, 'aria-label': `${label} ${name()}`, title: label, onclick: fn}); b.disabled = !!off; return b; };
      const up = btn('btn-ghost', '↑', 'Move up', () => move(i, -1), !i), down = btn('btn-ghost', '↓', 'Move down', () => move(i, 1), i === _opts.length - 1);
      up.id = `fc-opt-u${i}`; down.id = `fc-opt-d${i}`;
      const edit = h('button', {type: 'button', class: 'btn btn-xs btn-ghost', id: `fc-opt-c${i}`, 'aria-expanded': String(!!isOpen), 'aria-label': `${isOpen ? 'Close' : x.cond ? 'Edit' : 'Set'} the condition of ${name()}`,
        text: isOpen ? 'Close' : x.cond ? 'Edit' : 'Set a condition', onclick: () => {
          if (!canLeave()) return;
          _open = isOpen ? null : {x, ...condPanel(() => x.cond, c => { x.cond = c; syncText(); })};
          _bulk = null;
          drawOptions();
          (_open ? _open.node.querySelector('select, input:checked') : document.getElementById(`fc-opt-c${i}`)).focus();
        }});
      edit.disabled = !CAT;
      const said = h('span', {class: 'text-dim', title: x.cond || null, text: isOpen ? 'When to show this option:' : sentence()});
      const real = a && !isOpen ? a.problems.filter(p => p.level !== 'note') : [];
      return h('div', {class: 'fc-opt'},
        h('div', {class: 'fc-opt-h'}, cb, t, up, down,
          btn('btn-danger-ghost', '×', 'Remove', () => { _opts.splice(i, 1); if (isOpen) _open = null; changed(_opts.length ? `fc-opt-t${Math.min(i, _opts.length - 1)}` : 'fc-opt-add'); })),
        h('div', {class: 'fc-opt-c'}, said, edit),
        isOpen ? _open.node : null,
        real.length ? drawProblems(real, fix => { x.cond = fix; changed(`fc-opt-c${i}`); }) : null);
    });
    host.replaceChildren(
      h('p', {class: 'field-hint', text: 'To add many options, paste a list into an option. Each line becomes one option.'}),
      _opts.length ? h('div', {class: 'fc-bulk'}, h('label', {class: 'fc-val'}, all, 'All'), bulkBtn, count) : '',
      _bulk ? _bulk.node : '',
      h('div', {class: 'fc-opts'}, rows),
      h('button', {type: 'button', class: 'btn btn-xs btn-ghost', id: 'fc-opt-add', text: '+ Add an option', onclick: () => add(_opts.length)}));
    tally();
  }

  const UNFINISHED = 'A rule is not complete. Select its field and its answer, or remove the rule.';
  const BULK_OPEN = 'The condition for the selected options is open. Click “Apply to the selected options” or “Cancel”.';
  /* Why the dialog must not be saved now, else ''. A rule or a label that is
     not complete is on the screen only: a save would drop it with no word. */
  function unfinished() {
    if (_fieldB && _fieldB.unfinished()) return UNFINISHED;
    if ((mEl('field_type') || {}).value !== 'select') return '';
    if (halfBuilt(_open)) return UNFINISHED;
    if (_bulk) return BULK_OPEN;
    _opts.forEach(settle);
    const bar = _opts.find(x => x.value !== x.v0 && x.value.includes('|'));
    if (bar) return `The option ${q(bar.value.trim())} has “|” in its label. Use “|” only between a label and its condition, or remove it.`;
    if (_opts.some(x => x.cond && !optUsed(x))) return 'An option has a condition, but no text. Write its text, or remove it.';
    return '';
  }
  function openInModal(modal) {
    const host = document.getElementById('fc-field-host');
    if (!host) return;
    _modal = modal; _fieldB = null;
    host.replaceChildren();
    modal.querySelectorAll('.fc-adv').forEach(d => { d.open = false; });
    setOptions([]);
    if (!modal.dataset.fcBound) {
      modal.dataset.fcBound = '1';
      mEl('conditional_show_when').addEventListener('input', () => { if (_fieldB) _fieldB.refresh(); });
      mEl('field_key').addEventListener('change', () => refreshModal());
      mEl('options_text').addEventListener('input', readText);
    }
    load().then(() => {
      if (_modal !== modal || modal.style.display === 'none') return;
      const input = mEl('conditional_show_when');
      _fieldB = mount(host, {always: 'Always', self: selfField, get: () => input.value, set: t => { input.value = t; }});
      drawOptions();
    }).catch(() => {
      host.replaceChildren(h('p', {class: 'field-hint', text: 'The app could not load the form, thus it cannot show the rules. You can write the condition as text.'}));
      modal.querySelectorAll('.fc-adv').forEach(d => { d.open = true; });
    });
  }
  function refreshModal(isSaved) {   // isSaved: the dialog has just got the stored field
    if (_fieldB) _fieldB.refresh(isSaved);
    if (CAT) drawOptions();
  }
  /* The CONDITION column of the field tables: the sentence, not the text. */
  let _cells = false;
  function paintCells() {
    const cells = document.querySelectorAll('[data-fc-cond]');
    if (_cells || !cells.length) return;
    _cells = true;
    load().then(() => cells.forEach(c => { c.textContent = shortLine(analyze(c.dataset.fcCond, {kind: 'field', key: c.dataset.fcKey})); }))
      .catch(() => { _cells = false; });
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

  window.FormCond = {load, setCatalog, analyze, oneLine, mount, openInModal, refreshModal, openList, setOptions, getOptions, unfinished, paintCells};

  // Back to the sub-tab a save's page reload came from.
  document.addEventListener('DOMContentLoaded', () => {
    let t = null;
    try { t = sessionStorage.getItem('settings.ftab'); } catch (_) {}
    if (['schedule', 'conditions', 'templates'].includes(t) && document.getElementById('ftab-' + t)) window.switchFieldsTab(t);
  });
})();
