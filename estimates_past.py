# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Past shows beside an estimate (part of estimates_module: its guard, its
deps, its row lock — registered by it, never by app.py).

Finds the earlier shows like this one (same performing arts group, or a name
that agrees), puts their SETTLEMENT next to the estimate, and copies selected
items into it.

* A past show = a real one (not tentative / test / cancelled) this person can
  open, whose last day is before today (dep `past_shows`).
* The group matches on app.py's `_company_key`, exactly. The name matches on
  its words (`tokens` / `name_score`): years, articles and "presents" never
  count, and words many shows share (GENERIC) never make a match alone.
* Money is only ever READ, from the app's own engines (dep `past_figures`).
  Labor of a show that is not settled is unknown — None, never 0. Our gear on
  an internal arts group's show is savings: shown, never in a total.
* Nothing comes over by itself. POST …/past/import takes ids only, reads
  every amount again and adds ordinary lines under the estimate's row lock:
  labor = ONE flat fee (the settled house-crew total; external labor lines
  come over one by one, so they are never counted twice), gear = the module's
  own catalog add at today's rate card, rentals = flat past cost.
  `show_estimate_lines.source_ref` remembers the item, so a second copy asks
  first.
"""

import re
import unicodedata

from flask import jsonify, request

import estimates_module as em

LIST_MAX = 25
PICKS_MAX = 300

_DROP = frozenset('a an and at by for from in of on or the to vs with presents present presented '
                  'presenting featuring feat ft starring'.split())
# Words that many shows share: they add to a score, but a match needs more.
_GENERIC = frozenset(
    'show concert tour live performance night evening event gala annual festival recital '
    'matinee holiday special celebration series season orchestra symphony ballet dance theater '
    'theatre music musical opera choir band company school group production rehearsal private '
    'party reception meeting day family kid winter spring summer fall new world best '
    'premiere anniversary experience tribute center art'.split())
_WEAK = 0.3
_MATCH = 0.55


def tokens(name):
    """{word: weight} of a show name for matching."""
    s = unicodedata.normalize('NFKD', str(name or '')).lower()
    s = ''.join(c for c in s if not unicodedata.combining(c)).replace('’', "'").replace("'", '')
    out = {}
    for w in re.findall(r'[^\W_]+', s):
        if w in _DROP or re.fullmatch(r'(19|20)\d\d', w):
            continue
        if len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
            w = w[:-1]
        weak = w in _GENERIC or len(w) == 1 or (w.isdigit() and len(w) < 3) \
            or re.fullmatch(r'\d+(st|nd|rd|th)', w)
        out[w] = _WEAK if weak else 1.0
    return out


def name_score(a, b):
    """0–1: how well two token sets agree. 0 without one shared distinctive
    word. One name that holds all distinctive words of the other counts as a
    match however long the other is."""
    both = [w for w in a if w in b]
    if not any(a[w] == 1.0 for w in both):
        return 0.0
    score = 2 * sum(a[w] for w in both) / (sum(a.values()) + sum(b.values()))
    strong = [{w for w, v in t.items() if v == 1.0} for t in (a, b)]
    if strong[0] <= strong[1] or strong[1] <= strong[0]:
        score = max(score, _MATCH)
    return score


def match(shows, name, group_key):
    """The shows that agree with the name or the group, best first: both,
    then name, then group; settled first; then the newest. Each gets `why`."""
    want = tokens(name)
    out = []
    for s in shows:
        by_name = bool(want) and name_score(want, tokens(s['name'])) >= _MATCH
        by_group = bool(group_key) and s['group_key'] == group_key
        if by_name or by_group:
            out.append({**s, 'why': 'both' if by_name and by_group else 'name' if by_name else 'group'})
    order = {'both': 0, 'name': 1, 'group': 2}
    out.sort(key=lambda s: s['end'], reverse=True)
    out.sort(key=lambda s: (order[s['why']], not s['settled']))
    return out


def by_position(lines):
    """Settled house-crew lines (the billing engine's) summed per position:
    [{position, people, hours, ot_hours, cost}]. people = the most on one
    day. Extras (parking…) come last, without people or hours."""
    pos, out, days, extras = {}, {}, {}, []
    for l in lines:
        if l.get('is_day_subtotal') or l.get('is_external_labor'):
            continue
        cost = float(l.get('line_total') or 0)
        if l.get('is_billable_extra'):
            extras.append({'position': l.get('position_name') or 'Extra', 'people': None,
                           'hours': None, 'ot_hours': None, 'cost': round(cost, 2)})
            continue
        lid = str(l.get('id'))
        ot = bool(l.get('is_overtime'))
        if not ot:
            pos[lid] = (l.get('position_name') or '').strip() or 'No position'
        p = pos.get(lid[3:] if ot else lid, 'No position')
        r = out.setdefault(p, {'position': p, 'people': 0, 'hours': 0.0, 'ot_hours': 0.0, 'cost': 0.0})
        h = float(l.get('hours') or 0)
        r['hours'] += h
        r['cost'] += cost
        if ot:
            r['ot_hours'] += h
        elif h > 0:
            k = (p, str(l.get('work_date') or ''))
            days[k] = days.get(k, 0) + 1
            r['people'] = max(r['people'], days[k])
    rows = [{**r, **{k: round(r[k], 2) for k in ('hours', 'ot_hours', 'cost')}} for r in out.values()]
    return [r for r in rows if r['hours'] or r['cost']] + extras


def labor_note(source, rows):
    """What the one flat-fee labor line contains, for its note."""
    out = [f'From the settlement of {source}.']
    for r in rows:
        if r['people'] is None:
            out.append(f"{r['position']}: ${r['cost']:,.2f}")
        else:
            ot = f", {r['ot_hours']:g} h of this is overtime" if r['ot_hours'] else ''
            out.append(f"{r['people']} × {r['position']}, {r['hours']:g} h total{ot}")
    s = '\n'.join(out)
    lim = em.LIMITS['note']
    return s if len(s) <= lim else s[:lim - 1] + '…'


def _selftest():
    t = tokens
    yes = [('Swan Lake', 'Swan Lake 2025'), ('Swan Lake', "Orlando Ballet's Swan Lake - 2pm"),
           ('The Nutcracker', 'Nutcrackers'), ('Beyoncé Live!', 'beyonce'), ('1776', '1776 (tour)'),
           ('ACME Presents: Jazz Night', 'Jazz Night 2019'), ('Gala Dinner', 'Gala Dinner 2024'),
           ('Judson’s Trio', "Judson's Trio"), ('Nutcracker', 'City Youth Ballet of Osceola Nutcracker Act Two')]
    no = [('Holiday Concert', 'Holiday Concert 2024'), ('Annual Gala', 'Annual Gala'), ('2024', '2024'),
          ('Swan Lake', 'Lake Nona High School'), ('The Live Show', 'Live Show'), ('', ''),
          ('John Smith', 'John Legend'), ('Jazz Night', 'Poetry Night')]
    for a, b in yes:
        assert name_score(t(a), t(b)) >= _MATCH and name_score(t(b), t(a)) >= _MATCH, (a, b)
    for a, b in no:
        assert name_score(t(a), t(b)) < _MATCH, (a, b, name_score(t(a), t(b)))
    mk = lambda i, n, g, st, end: {'id': i, 'name': n, 'group_key': g, 'settled': st, 'end': end}
    r = match([mk(1, 'Swan Lake', 'x', True, '2020'), mk(2, 'Swan Lake', 'g', False, '2024'),
               mk(3, 'Other', 'g', True, '2025'), mk(4, 'Swan Lake', 'g', True, '2021'),
               mk(5, 'Swan Lake', '', False, '2025'), mk(6, 'Nope', '', True, '2025')], 'Swan Lake 2026', 'g')
    assert [(x['id'], x['why']) for x in r] == [(4, 'both'), (2, 'both'), (1, 'name'), (5, 'name'), (3, 'group')], r
    p = by_position([
        {'id': 1, 'position_name': 'Hand', 'work_date': 'a', 'hours': 10, 'line_total': 100},
        {'id': 2, 'position_name': 'Hand', 'work_date': 'a', 'hours': 10, 'line_total': 100},
        {'id': 3, 'position_name': 'Hand', 'work_date': 'b', 'hours': 5, 'line_total': 50},
        {'id': 'ot-3', 'position_name': 'Overtime: Hand', 'work_date': 'b', 'hours': 2, 'line_total': 30,
         'is_overtime': True},
        {'id': 4, 'position_name': 'Fly', 'work_date': 'a', 'hours': 0, 'line_total': 0},
        {'id': 'sub', 'is_day_subtotal': True, 'line_total': 999}, {'id': 'xl-1', 'is_external_labor': True, 'line_total': 9},
        {'id': 'billable-1', 'is_billable_extra': True, 'position_name': 'Parking', 'hours': 3, 'line_total': 27}])
    assert p == [{'position': 'Hand', 'people': 2, 'hours': 27, 'ot_hours': 2, 'cost': 280},
                 {'position': 'Parking', 'people': None, 'hours': None, 'ot_hours': None, 'cost': 27}], p
    assert '2 × Hand, 27 h total, 2 h of this is overtime' in labor_note('X', p)
    return True


# ── Reads ────────────────────────────────────────────────────────────────────

def _money(f):
    """The figures of one past show. labor None = not settled."""
    labor = None if f['labor'] is None else round(f['labor'] + f['external_labor'], 2)
    return {'labor': labor, 'house_labor': f['labor'], 'external_labor': f['external_labor'],
            'gear': f['gear'], 'savings': f['savings'], 'rental': f['rental'],
            'total': None if labor is None else round(labor + f['gear'] + f['rental'], 2)}


def _row(s, f):
    return {'id': s['id'], 'name': s['name'], 'venue': s['venue'], 'group': s['group'],
            'start': s['start'], 'end': s['end'], 'days': s['days'], 'performances': s['performances'],
            'settled': s['settled'], 'internal': s['internal'], 'why': s.get('why'), 'figures': _money(f)}


def _listed(db, found):
    page = found[:LIST_MAX]
    figs = em._d['past_figures'](db, [s['id'] for s in page])
    return {'shows': [_row(s, figs[s['id']]) for s in page], 'total': len(found), 'max': LIST_MAX}


def _past(show_id):
    """?name=&group= (absent = this show's own), or ?q= = find any past show."""
    g = em._show_guard(show_id)
    if g:
        return g
    a = request.args
    db = em._db()
    try:
        info = em._d['past_defaults'](db, show_id)
        if info is None:
            return jsonify({'success': False, 'error': 'Show not found.'}), 404
        shows = [s for s in em._d['past_shows'](db) if s['id'] != show_id]
        if 'q' in a:
            words = a['q'].lower().split()[:10]
            found = [s for s in shows if words and all(w in s['name'].lower() for w in words)]
            found.sort(key=lambda s: s['end'], reverse=True)
            return jsonify(_listed(db, found))
        name, group = a.get('name', info['name'])[:300], a.get('group', info['group'])[:300]
        found = match(shows, name, em._d['company_key'](group))
        return jsonify({**_listed(db, found), 'name': name, 'group': group, 'groups': info['groups']})
    finally:
        db.close()


def _count():
    """How many past shows agree with a name (the New Show form's hint)."""
    db = em._db()
    try:
        n = len(match(em._d['past_shows'](db), request.args.get('name', '')[:300],
                      em._d['company_key'](request.args.get('group', ''))))
    finally:
        db.close()
    return jsonify({'count': n})


def _source(db, show_id, sid):
    s = next((x for x in em._d['past_shows'](db) if x['id'] == sid), None)
    if not s or sid == show_id:
        raise em.Refuse('This past show is not available.', 404)
    return s


def _past_show(show_id, sid):
    g = em._show_guard(show_id)
    if g:
        return g
    db = em._db()
    try:
        try:
            s = _source(db, show_id, sid)
        except em.Refuse as e:
            return em._refuse(e)
        f = em._d['past_figures'](db, [sid])[sid]
        items = em._d['past_items'](db, sid)
        every = em._d['is_asset_authority']()
        for i in items['gear']:     # the same rule as the catalog add
            i['can_copy'] = not i.pop('retired') and (every or not i['hidden'])
            del i['hidden']
        return jsonify({**_row(s, f), 'positions': by_position(f['lines']), **items})
    finally:
        db.close()


# ── Copy into the estimate ───────────────────────────────────────────────────

def _ids(picks, key):
    v = picks.get(key) or []
    if not isinstance(v, list) or len(v) > PICKS_MAX or any(type(i) is not int for i in v):
        raise em.Refuse('The selection is not correct. Load the page again.')
    return set(v)


def _import(show_id):
    g = em._show_guard(show_id, write=True)
    if g:
        return g
    data = em._json_body()
    sid, picks = data.get('source_show_id'), data.get('picks')
    db = em._db()
    try:
        try:
            if type(sid) is not int or not isinstance(picks, dict):
                raise em.Refuse('Select a past show and the items to copy.')
            want = {k: _ids(picks, k) for k in ('gear', 'rentals', 'external_labor')}
            est = em._write_start(db, show_id, data)
            s = _source(db, show_id, sid)
            when = s['start'] if s['start'] == s['end'] else f"{s['start']} to {s['end']}"
            source = f"{s['name'][:120]}, {when}"
            new, skipped = [], []
            if picks.get('labor') is True:
                f = em._d['past_figures'](db, [sid])[sid]
                if not f['labor'] or f['labor'] <= 0:
                    raise em.Refuse('This past show has no settled labor.', 409)
                new.append(('labor', {'kind': 'labor', 'label': f"Labor (from {s['name'][:120]}, {s['start']})",
                                      'vendor': '', 'quantity': 1, 'days': 1, 'rate': f['labor'],
                                      'rate_basis': 'flat', 'note': labor_note(source, by_position(f['lines']))}))
            items = em._d['past_items'](db, sid)
            for kind, ids in want.items():
                rows = {r['id']: r for r in items[kind]}
                gone = len(ids - set(rows))
                if gone:
                    raise em.Refuse('An item of the past show changed. Open the past show again.', 409)
                for i in sorted(ids, key=list(rows).index):
                    r = rows[i]
                    try:
                        if kind == 'gear':      # the ordinary catalog add: today's rates
                            l = em._new_lines(db, {'asset_type_id': r['type_id'],
                                                   'quantity': r['quantity']}, est)[0]
                        else:
                            labor = kind == 'external_labor'
                            l = {'kind': 'labor' if labor else 'rental', 'quantity': 1, 'days': 1,
                                 'label': (r['name'] or ('External labor' if labor else 'External rental'))[:em.LIMITS['label']],
                                 'vendor': r['vendor'][:em.LIMITS['vendor']], 'rate_basis': 'flat',
                                 'rate': em.num(r['cost'], 0, em.RATE_MAX, 'The cost'),
                                 'note': f'The cost on a past show: {source}.'}
                    except em.Refuse as e:
                        skipped.append({'name': r['name'], 'reason': 'It is not in the catalog now.'
                                        if kind == 'gear' and e.code == 404 else e.msg})
                        continue
                    new.append((f'{kind}:{i}', l))
            if not new:
                raise em.Refuse(('Cannot copy: ' + '; '.join(f"{x['name']} ({x['reason']})" for x in skipped))
                                if skipped else 'Select the items to copy.')
            refs = [f'past:{sid}:{ref}' for ref, _l in new]
            dup = db.execute('SELECT COUNT(*) AS n FROM show_estimate_lines WHERE show_id = %s '
                             'AND source_ref = ANY(%s)', (show_id, refs)).fetchone()['n']
            if dup and data.get('again') is not True:
                raise em.Refuse('The estimate has some of these items already.', 409)
            n = db.execute('SELECT COUNT(*) AS n FROM show_estimate_lines WHERE show_id = %s',
                           (show_id,)).fetchone()['n']
            if n + len(new) > em.LIMITS['lines']:
                raise em.Refuse(f"An estimate can have a maximum of {em.LIMITS['lines']} lines.")
            for ref, (_r, l) in zip(refs, new):
                lid = em._insert_line(db, show_id, est['id'], {**l, 'source_ref': ref})
                em._audit(db, 'SHOW_ESTIMATE_LINE_ADD', 'show_estimate_line', lid, show_id=show_id,
                          after=em._snap(db, 'show_estimate_lines', lid),
                          detail=f'{em._line_label(l)} (from past show {sid})')
            em._touch(db, est['id'])
        except em.Refuse as e:
            return em._conflict(db, show_id, e)
        db.commit()
        em._log(f'SHOW_ESTIMATE_PAST_IMPORT show_id={show_id} source={sid} count={len(new)} '
                f'skipped={len(skipped)} by={em._user()}')
        return em._respond_state(db, show_id, {'added': len(new), 'skipped': skipped})
    finally:
        db.close()


def register(rule):
    """`rule` = estimates_module's guarded add_url_rule."""
    rule('/shows/<int:show_id>/estimate/past', 'estimate_past', _past)
    rule('/shows/<int:show_id>/estimate/past/<int:sid>', 'estimate_past_show', _past_show)
    rule('/shows/<int:show_id>/estimate/past/import', 'estimate_past_import', _import, ('POST',))
    rule('/api/estimates/past-count', 'estimate_past_count', _count)


if __name__ == '__main__':
    print('estimates_past self-test:', 'ok' if _selftest() else 'FAILED')
