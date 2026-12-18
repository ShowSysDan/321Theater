# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Show estimates (3.92.0) — a rough cost estimate for a show, built from
templates before the show has dates, times or a venue.

Sandboxed like security_module: app.py makes ONE `register(app, **deps)`
call and never reaches inside; this file never imports app.py. Module key
`estimates` (APP_MODULES, default ON): while it is off every route here is a
plain 404 and the show page has no Estimate tab. Data is always kept.

The model
---------
* Templates (Settings → Estimate Templates; admins, content admins, labor
  schedulers and asset managers edit, a read-only account only looks):
    - LABOR BLOCKS  `estimate_labor_blocks` + `estimate_labor_block_rows` —
      a named crew (e.g. "IATSE 7 LX / Carp / 2 Fly": job position ×
      quantity rows) with default hours per day and days.
    - PACKAGES      `estimate_packages` — a priced item: kind rental
      (external, e.g. "Big video wall"), gear (an in-house package) or
      other, with a rate per flat / day / week and an optional vendor.
* An estimate = ONE `show_estimates` row per show (draft | locked) and its
  `show_estimate_lines`. Applying a template COPIES it into lines (position
  name, its rate, the package's rate…): editing or deleting a template never
  changes an estimate. Every line keeps its own numbers and its amount is
  recomputed on the server only (`line_amount`).
    - labor  qty × rate × (hours/day × days + OT premium): hours beyond
      OT_HOURS_THRESHOLD per person per 7-day block bill at the app's OT
      multiplier (the same 40 h / 1.5× rule as the billing engines; a rough
      estimate assumes consecutive days). Rate = the position's special
      rate, else the highest included tech rate (app.py's
      `_pm_position_rates`, the rate an unscheduled labor line bills at).
    - gear from the catalog (basis 'card'): the asset rate card's own
      day / week smart-cap (app.py `_compute_locked_price`, injected — never
      forked), over `days`; consumables flat per item.
    - flat / day / week: qty × rate (× days, × started weeks).
  A contingency % is added on top of the subtotal.
* Concurrency: every write locks the estimate row (FOR UPDATE) and carries
  the `rev` the page last saw — a different rev is a 409 with the current
  state (the page redraws), so two people never overwrite each other blind.
* GOING LIVE leaves the numbers as they are. A tentative show's confirm
  (app.py `_confirm_tentative_show`, both the show page's and a project's)
  calls `lock()`; an ordinary show is locked with "Lock estimate". Locked =
  read-only, `locked_total` keeps the quoted total; an admin may reopen. The
  tab then compares the estimate with the show as the PM advances it
  (labor estimate, in-house gear, external rentals — the same engines the
  show's own estimates / invoices use, `current_figures`). "Copy rentals to
  the Assets tab" (once, after the lock) turns the rental lines into
  ordinary external rentals at the estimated cost for the PM to adjust. A
  confirm the gear post-check rolls back unlocks again (`unlock_rollback`).
* Visibility: whoever can open the show (a tentative show's estimate is as
  private as the show — app.py's tentative guard 404s the show routes);
  writes refuse read-only / restricted accounts. A show merge keeps the
  keeper's estimate and moves the duplicate's only when the keeper has none
  (`on_show_merge`); a delete cascades. Clone never copies an estimate.
* Logging: audit SHOW_ESTIMATE_* (show-level actions), syslog verbs + ids.
"""

import json
import math
from datetime import date, timedelta

from flask import abort, jsonify, render_template, request, session, url_for

_d = {}

KINDS = ('labor', 'gear', 'rental', 'other')
KIND_LABELS = {'labor': 'Labor', 'gear': 'In-house gear', 'rental': 'External rentals',
               'other': 'Other'}
PACKAGE_KINDS = ('rental', 'gear', 'other')
BASES = ('flat', 'day', 'week')
BASIS_LABELS = {'flat': 'flat', 'day': 'per day', 'week': 'per week', 'hour': 'per hour',
                'card': 'rate card', 'consumable': 'each'}
STATUSES = ('draft', 'locked')

LIMITS = {
    'name': 200, 'label': 200, 'vendor': 200, 'note': 1000, 'notes': 5000,
    'lines': 300, 'block_rows': 40, 'templates': 500,
}
QTY_MAX = 999
HOURS_MAX = 24
DAYS_MAX = 366
RATE_MAX = 10_000_000
CONTINGENCY_MAX = 100


class Refuse(Exception):
    """A 400 with a plain message — never a 500, never a silent clamp."""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


# ── Pure math (no DB, no Flask) ──────────────────────────────────────────────

def num(v, lo, hi, what, integer=False, blank=None):
    """Parse one number in [lo, hi]; '' / None → `blank` (Refuse if None)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        if blank is not None:
            return blank
        raise Refuse(f'{what} is required.')
    if isinstance(v, bool):
        raise Refuse(f'{what} must be a number.')
    try:
        f = float(str(v).replace(',', '').replace('$', '').strip())
    except (TypeError, ValueError):
        raise Refuse(f'{what} must be a number.')
    if not math.isfinite(f) or f < lo or f > hi:
        raise Refuse(f'{what} must be between {lo:g} and {hi:g}.')
    if integer:
        if f != int(f):
            raise Refuse(f'{what} must be a whole number.')
        return int(f)
    return round(f, 4)


def text(v, limit, what, required=False):
    s = ' '.join(str(v or '').split()) if limit <= LIMITS['label'] else str(v or '').strip()
    if required and not s:
        raise Refuse(f'{what} is required.')
    if len(s) > limit:
        raise Refuse(f'{what} is too long (at most {limit} characters).')
    return s


def ot_hours(hours, days, threshold):
    """Overtime hours for ONE person working `hours` a day for `days`
    consecutive days, the threshold applying per 7-day block."""
    full, rem = divmod(int(days), 7)
    return full * max(0.0, 7 * hours - threshold) + max(0.0, rem * hours - threshold)


def line_amount(line, price_card=None, ot_threshold=40.0, ot_multiplier=1.5):
    """(amount, ot_hours_per_person) for one line dict. `price_card(daily,
    weekly, days, consumable)` = the asset rate card's per-unit price."""
    kind = line.get('kind')
    qty = float(line.get('quantity') or 0)
    days = int(line.get('days') or 1)
    rate = float(line.get('rate') or 0)
    basis = line.get('rate_basis') or 'flat'
    if kind == 'labor':
        hours = float(line.get('hours') or 0)
        ot = ot_hours(hours, days, ot_threshold)
        amt = qty * rate * (hours * days + (ot_multiplier - 1.0) * ot)
        return round(amt, 2), round(ot, 2)
    if basis in ('card', 'consumable'):
        if price_card is None:
            raise ValueError('price_card needed for a rate-card line')
        unit = price_card(rate, float(line.get('weekly_rate') or 0), days, basis == 'consumable')
        return round(qty * unit, 2), 0.0
    if basis == 'day':
        return round(qty * rate * days, 2), 0.0
    if basis == 'week':
        return round(qty * rate * math.ceil(days / 7), 2), 0.0
    return round(qty * rate, 2), 0.0


def totals(lines, contingency_pct):
    """{labor, gear, rental, other, subtotal, contingency, total}."""
    out = {k: 0.0 for k in KINDS}
    for l in lines:
        out[l['kind'] if l['kind'] in out else 'other'] += float(l.get('amount') or 0)
    sub = sum(out[k] for k in KINDS)
    cont = round(sub * float(contingency_pct or 0) / 100.0, 2)
    out = {k: round(v, 2) for k, v in out.items()}
    out.update(subtotal=round(sub, 2), contingency=cont, total=round(sub + cont, 2))
    return out


def _selftest():
    assert ot_hours(10, 4, 40) == 0
    assert ot_hours(10, 5, 40) == 10
    assert ot_hours(12, 8, 40) == 7 * 12 - 40 + 0      # 1 extra day: 12 h, no OT
    a, ot = line_amount({'kind': 'labor', 'quantity': 7, 'hours': 10, 'days': 5, 'rate': 50})
    assert ot == 10 and a == 7 * 50 * (50 + 5), a
    assert line_amount({'kind': 'rental', 'quantity': 2, 'days': 3, 'rate': 100,
                        'rate_basis': 'day'})[0] == 600
    assert line_amount({'kind': 'rental', 'quantity': 1, 'days': 8, 'rate': 1000,
                        'rate_basis': 'week'})[0] == 2000
    assert line_amount({'kind': 'other', 'quantity': 3, 'days': 9, 'rate': 10,
                        'rate_basis': 'flat'})[0] == 30
    card = lambda d, w, n, c: d if c else (n // 7) * w + min((n % 7) * d, w)
    assert line_amount({'kind': 'gear', 'quantity': 2, 'days': 10, 'rate': 100,
                        'weekly_rate': 400, 'rate_basis': 'card'}, card)[0] == 1400
    t = totals([{'kind': 'labor', 'amount': 100}, {'kind': 'rental', 'amount': 50}], 10)
    assert t == {'labor': 100, 'gear': 0, 'rental': 50, 'other': 0, 'subtotal': 150,
                 'contingency': 15, 'total': 165}, t
    for bad in ('x', '-1', '1000', True):
        try:
            num(bad, 0, 999, 'Qty')
            raise AssertionError(bad)
        except Refuse:
            pass
    assert num('1,200', 0, 5000, 'Rate') == 1200
    return True


# ── Helpers over the injected deps ───────────────────────────────────────────

def _db():
    return _d['get_db']()


def _log(msg):
    _d['syslog_logger'].info(msg)


def _user():
    return session.get('username')


def _json_body():
    try:
        data = request.get_json(force=True, silent=True)
    except Exception:
        data = None
    return data if isinstance(data, dict) else {}


def _price_card(daily, weekly, days, consumable):
    start = date(2000, 1, 3)
    return float(_d['compute_locked_price'](daily, weekly, start.isoformat(),
                                            (start + timedelta(days=int(days) - 1)).isoformat(),
                                            consumable) or 0)


def _amount(line):
    return line_amount(line, _price_card, _d['ot_threshold'], _d['ot_multiplier'])


def _can_write():
    return not (session.get('is_readonly') or session.get('is_restricted'))


def _is_admin():
    return session.get('user_role') == 'admin' and not session.get('is_document_viewer')


def _templates_rights():
    """(can_view, can_edit) for Settings → Estimate Templates."""
    role = session.get('user_role')
    ok = bool(role == 'admin' or session.get('is_content_admin') or session.get('is_asset_manager')
              or _d['can_schedule_labor']())
    if session.get('is_document_viewer'):
        ok = False
    edit = ok and not (session.get('is_readonly') and role != 'admin')
    return ok, edit


def _ts(v):
    return _d['ts_out'](v) if v is not None else None


def _show_row(db, show_id):
    return db.execute(
        "SELECT id, name, venue, show_date, load_in_date, load_out_date, status, "
        "COALESCE(is_tentative, 0) AS is_tentative, tentative_owner_id, tentative_project_id, "
        "EXISTS (SELECT 1 FROM show_performances p WHERE p.show_id = shows.id "
        "        AND p.perf_date IS NOT NULL) AS has_perf "
        "FROM shows WHERE id = %s", (show_id,)).fetchone()


def _est_row(db, show_id, lock=False):
    return db.execute(
        'SELECT * FROM show_estimates WHERE show_id = %s' + (' FOR UPDATE' if lock else ''),
        (show_id,)).fetchone()


def _lines(db, show_id):
    rows = db.execute(
        "SELECT * FROM show_estimate_lines WHERE show_id = %s "
        "ORDER BY CASE kind WHEN 'labor' THEN 0 WHEN 'gear' THEN 1 WHEN 'rental' THEN 2 ELSE 3 END, "
        "sort_order, id", (show_id,)).fetchall()
    out = []
    for r in rows:
        l = {k: r[k] for k in ('id', 'kind', 'section', 'label', 'position_id', 'asset_type_id',
                               'source_id', 'vendor', 'quantity', 'hours', 'days', 'rate',
                               'weekly_rate', 'rate_basis', 'amount', 'note', 'sort_order')}
        for k in ('quantity', 'hours', 'rate', 'weekly_rate', 'amount'):
            if l[k] is not None:
                l[k] = float(l[k])
        l['ot_hours'] = (ot_hours(float(l['hours'] or 0), int(l['days'] or 1), _d['ot_threshold'])
                         if l['kind'] == 'labor' else 0.0)
        out.append(l)
    return out


def _state(db, show_id):
    """Everything the Estimate tab draws (read-only)."""
    show = _show_row(db, show_id)
    if not show:
        return None
    est = _est_row(db, show_id)
    s = {'id': show['id'], 'name': show['name'], 'venue': show['venue'] or '',
         'status': show['status'], 'tentative': bool(show['is_tentative']),
         'has_dates': bool(show['show_date'] or show['load_in_date'] or show['load_out_date']
                           or show['has_perf'])}
    s['can_confirm'] = bool(show['is_tentative'] and _d['tentative_can_manage'](db, show))
    out = {'show': s, 'estimate': None, 'lines': [], 'totals': totals([], 0),
           'can_edit': _can_write(), 'can_reopen': _is_admin() and _can_write(),
           'kinds': KIND_LABELS, 'bases': BASIS_LABELS,
           'ot': {'threshold': _d['ot_threshold'], 'multiplier': _d['ot_multiplier']}}
    if est:
        who = None
        if est['locked_by']:
            u = db.execute("SELECT COALESCE(NULLIF(TRIM(display_name), ''), username) AS n "
                           "FROM users WHERE id = %s", (est['locked_by'],)).fetchone()
            who = u['n'] if u else None
        lines = _lines(db, show_id)
        out['estimate'] = {
            'id': est['id'], 'status': est['status'], 'days': est['days'] or 1,
            'contingency_pct': float(est['contingency_pct'] or 0), 'notes': est['notes'] or '',
            'rev': est['rev'] or 0, 'locked_at': _ts(est['locked_at']), 'locked_by': who,
            'locked_total': (float(est['locked_total']) if est['locked_total'] is not None else None),
            'rentals_copied_at': _ts(est['rentals_copied_at']),
            'updated_at': _ts(est['updated_at'])}
        out['lines'] = lines
        out['totals'] = totals(lines, est['contingency_pct'])
        if est['status'] == 'locked' or s['has_dates']:
            out['current'] = _d['current_figures'](db, show_id)
    return out


def _refuse(e):
    return jsonify({'success': False, 'error': e.msg}), e.code


def _show_guard(show_id, write=False):
    """None, or the (response, code) refusing this request."""
    if not _d['can_access_show'](session['user_id'], show_id):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403
    if write and not _can_write():
        return jsonify({'success': False, 'error': 'Read-only access.'}), 403
    return None


def _touch(db, est_id):
    db.execute('UPDATE show_estimates SET rev = COALESCE(rev, 0) + 1, updated_by = %s, '
               'updated_at = CURRENT_TIMESTAMP WHERE id = %s', (session.get('user_id'), est_id))


def _write_start(db, show_id, data, need_draft=True):
    """Lock the estimate row and check the page's rev. Returns the row."""
    est = _est_row(db, show_id, lock=True)
    if not est:
        raise Refuse('This show has no estimate yet.', 404)
    if 'rev' in data and data.get('rev') is not None:
        try:
            seen = int(data.get('rev'))
        except (TypeError, ValueError):
            seen = -1
        if seen != (est['rev'] or 0):
            raise Refuse('Someone else changed this estimate — it has been reloaded.', 409)
    if need_draft and est['status'] != 'draft':
        raise Refuse('This estimate is locked: the show went live with these numbers.', 409)
    return est


def _respond_state(db, show_id, extra=None):
    st = _state(db, show_id)
    body = {'success': True, 'state': st}
    if extra:
        body.update(extra)
    return jsonify(body)


def _conflict(db, show_id, e):
    """A refusal that also carries the current state (409 redraws)."""
    db.rollback()
    body = {'success': False, 'error': e.msg}
    if e.code == 409:
        body['state'] = _state(db, show_id)
    return jsonify(body), e.code


# ── Public hooks for app.py ──────────────────────────────────────────────────

def lock(db, show_id, user_id, reason='confirmed'):
    """Lock a DRAFT estimate inside the caller's transaction (a tentative
    show's confirm). True when this call locked it."""
    est = db.execute("SELECT id, contingency_pct FROM show_estimates "
                     "WHERE show_id = %s AND status = 'draft' FOR UPDATE", (show_id,)).fetchone()
    if not est:
        return False
    tot = totals(_lines(db, show_id), est['contingency_pct'])['total']
    db.execute("UPDATE show_estimates SET status = 'locked', locked_at = CURRENT_TIMESTAMP, "
               "locked_by = %s, locked_total = %s, rev = COALESCE(rev, 0) + 1, "
               "updated_at = CURRENT_TIMESTAMP WHERE id = %s", (user_id, tot, est['id']))
    _d['log_audit'](db, 'SHOW_ESTIMATE_LOCK', 'show_estimate', est['id'], show_id=show_id,
                    detail=f'reason={reason} total={tot:.2f}')
    return True


def unlock_rollback(db, show_id):
    """A confirm that locked the estimate was rolled back (gear post-check):
    the show is tentative again, so is its estimate a draft again."""
    db.execute("UPDATE show_estimates SET status = 'draft', locked_at = NULL, locked_by = NULL, "
               "locked_total = NULL, rev = COALESCE(rev, 0) + 1 "
               "WHERE show_id = %s AND status = 'locked'", (show_id,))


def create_for_new_show(db, show_id, user_id):
    """The New Show form's "Start with a cost estimate" (caller commits)."""
    db.execute('INSERT INTO show_estimates (show_id, created_by, updated_by) VALUES (%s, %s, %s) '
               'ON CONFLICT (show_id) DO NOTHING', (show_id, user_id, user_id))


def on_show_merge(db, keeper_id, source_id):
    """A merge keeps the keeper's estimate; the duplicate's moves over only
    when the keeper has none (else it goes with the duplicate)."""
    if db.execute('SELECT 1 FROM show_estimates WHERE show_id = %s', (keeper_id,)).fetchone():
        return
    db.execute('UPDATE show_estimates SET show_id = %s WHERE show_id = %s', (keeper_id, source_id))
    db.execute('UPDATE show_estimate_lines SET show_id = %s WHERE show_id = %s',
               (keeper_id, source_id))


# ── Show estimate routes ─────────────────────────────────────────────────────

def _estimate_get(show_id):
    g = _show_guard(show_id)
    if g:
        return g
    db = _db()
    try:
        st = _state(db, show_id)
    finally:
        db.close()
    if st is None:
        abort(404)
    return jsonify(st)


def _estimate_create(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            days = num(data.get('days'), 1, DAYS_MAX, 'Days', integer=True, blank=1)
        except Refuse as e:
            return _refuse(e)
        if not _show_row(db, show_id):
            abort(404)
        row = db.execute(
            'INSERT INTO show_estimates (show_id, days, created_by, updated_by) '
            'VALUES (%s, %s, %s, %s) ON CONFLICT (show_id) DO NOTHING RETURNING id',
            (show_id, days, session['user_id'], session['user_id'])).fetchone()
        if row:
            _d['log_audit'](db, 'SHOW_ESTIMATE_CREATE', 'show_estimate', row['id'], show_id=show_id)
        db.commit()
        if row:
            _log(f'SHOW_ESTIMATE_CREATE show_id={show_id} id={row["id"]} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_update(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
            sets, params = [], []
            if 'days' in data:
                sets.append('days = %s')
                params.append(num(data['days'], 1, DAYS_MAX, 'Days', integer=True))
            if 'contingency_pct' in data:
                sets.append('contingency_pct = %s')
                params.append(num(data['contingency_pct'], 0, CONTINGENCY_MAX, 'Contingency %',
                                  blank=0))
            if 'notes' in data:
                sets.append('notes = %s')
                params.append(text(data['notes'], LIMITS['notes'], 'Notes'))
            if sets:
                params.append(est['id'])
                db.execute(f"UPDATE show_estimates SET {', '.join(sets)} WHERE id = %s", params)
            # "Use these days on every line": the duration typed once.
            if data.get('apply_days') is True:
                d = num(data.get('days', est['days']), 1, DAYS_MAX, 'Days', integer=True)
                for l in _lines(db, show_id):
                    l['days'] = d
                    amt, _ot = _amount(l)
                    db.execute('UPDATE show_estimate_lines SET days = %s, amount = %s WHERE id = %s',
                               (d, amt, l['id']))
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_delete(show_id):
    """Discard a DRAFT estimate (a locked one is the quote of record)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.execute('DELETE FROM show_estimates WHERE id = %s', (est['id'],))
        _d['log_audit'](db, 'SHOW_ESTIMATE_DELETE', 'show_estimate', est['id'], show_id=show_id)
        db.commit()
        _log(f'SHOW_ESTIMATE_DELETE show_id={show_id} id={est["id"]} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _position_map(db):
    rates = _d['position_rates'](db)
    return {r['id']: {'name': r['name'], 'rate': float(rates.get(r['id']) or 0)}
            for r in db.execute('SELECT id, name FROM job_positions').fetchall()}


def _insert_line(db, show_id, est_id, l):
    amt, _ot = _amount(l)
    pos = db.execute('SELECT COALESCE(MAX(sort_order), 0) + 1 AS n FROM show_estimate_lines '
                     'WHERE show_id = %s', (show_id,)).fetchone()['n']
    db.execute(
        'INSERT INTO show_estimate_lines (show_id, estimate_id, kind, section, label, position_id, '
        'asset_type_id, source_id, vendor, quantity, hours, days, rate, weekly_rate, rate_basis, '
        'amount, note, sort_order) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '
        '%s, %s, %s, %s, %s)',
        (show_id, est_id, l['kind'], l.get('section') or '', l['label'], l.get('position_id'),
         l.get('asset_type_id'), l.get('source_id'), l.get('vendor') or '', l['quantity'],
         l.get('hours'), l['days'], l['rate'], l.get('weekly_rate'), l['rate_basis'], amt,
         l.get('note') or '', pos))


def _new_lines(db, data, est):
    """The lines one add request makes: a labor block, a package, a catalog
    item or one custom line."""
    days = num(data.get('days'), 1, DAYS_MAX, 'Days', integer=True, blank=est['days'] or 1)
    if data.get('block_id') is not None:
        bid = num(data['block_id'], 1, 2**31 - 1, 'Labor block', integer=True)
        blk = db.execute('SELECT * FROM estimate_labor_blocks WHERE id = %s', (bid,)).fetchone()
        if not blk:
            raise Refuse('That labor block no longer exists.', 404)
        hours = num(data.get('hours'), 0.25, HOURS_MAX, 'Hours per day',
                    blank=float(blk['default_hours'] or 10))
        mult = num(data.get('multiplier'), 1, 20, 'Crews', integer=True, blank=1)
        rows = db.execute('SELECT position_id, quantity FROM estimate_labor_block_rows '
                          'WHERE block_id = %s ORDER BY sort_order, id', (bid,)).fetchall()
        if not rows:
            raise Refuse('That labor block has no positions yet.')
        pmap = _position_map(db)
        out = []
        for r in rows:
            p = pmap.get(r['position_id'])
            out.append({'kind': 'labor', 'section': blk['name'], 'source_id': bid,
                        'label': p['name'] if p else 'Position (removed)',
                        'position_id': r['position_id'] if p else None,
                        'quantity': int(r['quantity'] or 1) * mult, 'hours': hours, 'days': days,
                        'rate': p['rate'] if p else 0.0, 'rate_basis': 'hour'})
        return out
    if data.get('package_id') is not None:
        pid = num(data['package_id'], 1, 2**31 - 1, 'Package', integer=True)
        pk = db.execute('SELECT * FROM estimate_packages WHERE id = %s', (pid,)).fetchone()
        if not pk:
            raise Refuse('That package no longer exists.', 404)
        return [{'kind': pk['kind'] if pk['kind'] in PACKAGE_KINDS else 'other',
                 'source_id': pid, 'label': pk['name'], 'vendor': pk['vendor'] or '',
                 'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
                 'days': days, 'rate': float(pk['rate'] or 0),
                 'rate_basis': pk['rate_basis'] if pk['rate_basis'] in BASES else 'flat',
                 'note': pk['description'] or ''}]
    if data.get('asset_type_id') is not None:
        tid = num(data['asset_type_id'], 1, 2**31 - 1, 'Item', integer=True)
        t = db.execute('SELECT id, name, rental_cost, weekly_rate, '
                       'COALESCE(is_consumable, 0) AS consumable, '
                       'COALESCE(hide_from_pm, 0) AS hidden, COALESCE(is_retired, 0) AS retired '
                       'FROM asset_types WHERE id = %s', (tid,)).fetchone()
        if not t or t['retired'] or (t['hidden'] and not _d['is_asset_authority']()):
            raise Refuse('Pick the item from the catalog.', 404)
        return [{'kind': 'gear', 'asset_type_id': tid, 'label': t['name'],
                 'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
                 'days': days, 'rate': float(t['rental_cost'] or 0),
                 'weekly_rate': float(t['weekly_rate'] or 0),
                 'rate_basis': 'consumable' if t['consumable'] else 'card'}]
    kind = data.get('kind')
    if kind not in KINDS:
        raise Refuse('Pick what kind of line this is.')
    l = {'kind': kind, 'label': text(data.get('label'), LIMITS['label'], 'Description',
                                     required=True),
         'vendor': text(data.get('vendor'), LIMITS['vendor'], 'Vendor'),
         'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
         'days': days, 'note': text(data.get('note'), LIMITS['note'], 'Note')}
    if kind == 'labor':
        pmap = _position_map(db)
        pid = data.get('position_id')
        p = None
        if pid not in (None, ''):
            p = pmap.get(num(pid, 1, 2**31 - 1, 'Position', integer=True))
            if not p:
                raise Refuse('Pick the position from the list.')
            l['position_id'] = int(pid)
        l['hours'] = num(data.get('hours'), 0.25, HOURS_MAX, 'Hours per day', blank=10)
        l['rate'] = num(data.get('rate'), 0, RATE_MAX, 'Rate', blank=(p['rate'] if p else None))
        l['rate_basis'] = 'hour'
    else:
        l['rate'] = num(data.get('rate'), 0, RATE_MAX, 'Rate')
        basis = data.get('rate_basis') or 'flat'
        if basis not in BASES:
            raise Refuse('Pick flat, per day or per week.')
        l['rate_basis'] = basis
    return [l]


def _lines_add(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
            new = _new_lines(db, data, est)
            n = db.execute('SELECT COUNT(*) AS n FROM show_estimate_lines WHERE show_id = %s',
                           (show_id,)).fetchone()['n']
            if n + len(new) > LIMITS['lines']:
                raise Refuse(f'An estimate holds at most {LIMITS["lines"]} lines.')
            for l in new:
                _insert_line(db, show_id, est['id'], l)
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        _log(f'SHOW_ESTIMATE_LINES_ADD show_id={show_id} count={len(new)} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _line_update(show_id, lid):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
            r = db.execute('SELECT * FROM show_estimate_lines WHERE id = %s AND show_id = %s',
                           (lid, show_id)).fetchone()
            if not r:
                raise Refuse('That line was removed — the estimate has been reloaded.', 409)
            l = dict(r)
            if 'label' in data:
                l['label'] = text(data['label'], LIMITS['label'], 'Description', required=True)
            if 'vendor' in data:
                l['vendor'] = text(data['vendor'], LIMITS['vendor'], 'Vendor')
            if 'note' in data:
                l['note'] = text(data['note'], LIMITS['note'], 'Note')
            if 'section' in data:
                l['section'] = text(data['section'], LIMITS['label'], 'Group')
            if 'quantity' in data:
                l['quantity'] = num(data['quantity'], 0, QTY_MAX, 'Quantity', integer=True)
            if 'days' in data:
                l['days'] = num(data['days'], 1, DAYS_MAX, 'Days', integer=True)
            if 'hours' in data and l['kind'] == 'labor':
                l['hours'] = num(data['hours'], 0.25, HOURS_MAX, 'Hours per day')
            if 'rate' in data:
                l['rate'] = num(data['rate'], 0, RATE_MAX, 'Rate')
            if 'weekly_rate' in data and l['rate_basis'] == 'card':
                l['weekly_rate'] = num(data['weekly_rate'], 0, RATE_MAX, 'Weekly rate', blank=0)
            if 'rate_basis' in data and l['kind'] != 'labor' and l['rate_basis'] in BASES:
                if data['rate_basis'] not in BASES:
                    raise Refuse('Pick flat, per day or per week.')
                l['rate_basis'] = data['rate_basis']
            amt, _ot = _amount(l)
            db.execute(
                'UPDATE show_estimate_lines SET label = %s, vendor = %s, note = %s, section = %s, '
                'quantity = %s, days = %s, hours = %s, rate = %s, weekly_rate = %s, '
                'rate_basis = %s, amount = %s WHERE id = %s',
                (l['label'], l['vendor'] or '', l['note'] or '', l['section'] or '', l['quantity'],
                 l['days'], l['hours'], l['rate'], l['weekly_rate'], l['rate_basis'], amt, lid))
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        return _respond_state(db, show_id)
    finally:
        db.close()


def _line_delete(show_id, lid):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
            if data.get('section') is not None:     # a whole labor block
                sec = text(data['section'], LIMITS['label'], 'Group')
                db.execute("DELETE FROM show_estimate_lines WHERE show_id = %s AND kind = 'labor' "
                           "AND section = %s", (show_id, sec))
            else:
                db.execute('DELETE FROM show_estimate_lines WHERE id = %s AND show_id = %s',
                           (lid, show_id))
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_lock(show_id):
    """Lock an ORDINARY show's estimate (a tentative show locks by going
    live: the confirm route)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            _write_start(db, show_id, data)
            show = _show_row(db, show_id)
            if show['is_tentative']:
                raise Refuse('Pull the show live (confirm it) to lock its estimate.', 409)
            lock(db, show_id, session['user_id'], reason='manual')
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        _log(f'SHOW_ESTIMATE_LOCK show_id={show_id} reason=manual by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_reopen(show_id):
    """Admin only: back to draft (a mistake at lock time)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    if not _is_admin():
        return jsonify({'success': False, 'error': 'Only an admin can reopen a locked estimate.'}), 403
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data, need_draft=False)
            if est['status'] != 'locked':
                raise Refuse('This estimate is not locked.', 409)
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.execute("UPDATE show_estimates SET status = 'draft', locked_at = NULL, locked_by = NULL, "
                   "locked_total = NULL WHERE id = %s", (est['id'],))
        _touch(db, est['id'])
        _d['log_audit'](db, 'SHOW_ESTIMATE_REOPEN', 'show_estimate', est['id'], show_id=show_id)
        db.commit()
        _log(f'SHOW_ESTIMATE_REOPEN show_id={show_id} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _copy_rentals(show_id):
    """Once, after the lock: every External-rental line becomes an ordinary
    external rental on the show (description + cost as estimated) for the PM
    to adjust. Nothing else is copied: labor and gear need dates."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data, need_draft=False)
            if est['status'] != 'locked':
                raise Refuse('Lock the estimate (go live) first.', 409)
            if est['rentals_copied_at']:
                raise Refuse('The rentals were already copied to the Assets tab.', 409)
            rentals = [l for l in _lines(db, show_id) if l['kind'] == 'rental']
            if not rentals:
                raise Refuse('This estimate has no external rentals.')
        except Refuse as e:
            return _conflict(db, show_id, e)
        start = db.execute('SELECT COALESCE(MAX(sort_order), 0) AS n FROM show_external_rentals '
                           'WHERE show_id = %s', (show_id,)).fetchone()['n']
        for i, l in enumerate(rentals, 1):
            desc = l['label'] + (f' — {l["vendor"]}' if l['vendor'] else '')
            db.execute('INSERT INTO show_external_rentals (show_id, description, cost, sort_order) '
                       'VALUES (%s, %s, %s, %s)', (show_id, desc[:500], l['amount'], start + i))
        db.execute('UPDATE show_estimates SET rentals_copied_at = CURRENT_TIMESTAMP WHERE id = %s',
                   (est['id'],))
        _touch(db, est['id'])
        _d['log_audit'](db, 'SHOW_ESTIMATE_RENTALS_COPY', 'show_estimate', est['id'],
                        show_id=show_id, detail=f'count={len(rentals)}')
        _d['reset_asset_approval'](db, show_id, 'estimate_rentals_copied')
        db.commit()
        _log(f'SHOW_ESTIMATE_RENTALS_COPY show_id={show_id} count={len(rentals)} by={_user()}')
        return _respond_state(db, show_id, {'copied': len(rentals)})
    finally:
        db.close()


def _estimate_pdf(show_id):
    if not _d['can_access_show'](session['user_id'], show_id):
        abort(403)
    db = _db()
    try:
        st = _state(db, show_id)
        if st is None or not st['estimate']:
            abort(404)
        venue = st['show']['venue']
        logo = _d['get_logo_for_venue'](db, venue)
        colors = _d['get_venue_pdf_colors'](db, venue)
    finally:
        db.close()
    groups = []
    for k in KINDS:
        ls = [l for l in st['lines'] if l['kind'] == k]
        if ls:
            groups.append({'key': k, 'label': KIND_LABELS[k], 'lines': ls,
                           'total': st['totals'][k]})
    html = render_template('pdf/show_estimate_pdf.html', st=st, groups=groups, logo_data=logo,
                           pdf_colors=colors, bases=BASIS_LABELS,
                           generated_date=date.today().isoformat())
    from weasyprint import HTML as WP_HTML
    pdf = WP_HTML(string=html, base_url=request.host_url).write_pdf(
        font_config=_d['pdf_font_config']())
    from flask import make_response
    resp = make_response(pdf)
    resp.headers['Content-Type'] = 'application/pdf'
    name = ''.join(c if c.isalnum() or c in '-_' else '_' for c in st['show']['name'])[:80]
    resp.headers['Content-Disposition'] = _d['safe_content_disposition'](
        f'Estimate_{name or show_id}.pdf')
    _log(f'SHOW_ESTIMATE_PDF show_id={show_id} by={_user()}')
    return resp


# ── Estimates list page ──────────────────────────────────────────────────────

def _list_page():
    if session.get('is_document_viewer'):
        abort(403)
    return render_template('estimates.html', user=_d['get_current_user'](),
                           can_create=_can_write())


def _list_api():
    if session.get('is_document_viewer'):
        abort(403)
    status = request.args.get('status', 'all')
    db = _db()
    try:
        rows = db.execute("""
            SELECT e.show_id, e.status, e.contingency_pct, e.locked_total, e.updated_at::timestamptz AS updated_at,
                   e.locked_at::timestamptz AS locked_at,
                   s.name, s.venue, s.show_date, s.status AS show_status,
                   COALESCE(s.is_tentative, 0) AS is_tentative, s.tentative_owner_id,
                   s.tentative_project_id, COALESCE(s.is_test, 0) AS is_test,
                   COALESCE(l.labor, 0) AS labor, COALESCE(l.gear, 0) AS gear,
                   COALESCE(l.rental, 0) AS rental, COALESCE(l.other, 0) AS other,
                   COALESCE(l.n, 0) AS n
              FROM show_estimates e
              JOIN shows s ON s.id = e.show_id
              LEFT JOIN (SELECT show_id,
                                SUM(amount) FILTER (WHERE kind = 'labor') AS labor,
                                SUM(amount) FILTER (WHERE kind = 'gear') AS gear,
                                SUM(amount) FILTER (WHERE kind = 'rental') AS rental,
                                SUM(amount) FILTER (WHERE kind NOT IN ('labor', 'gear', 'rental')) AS other,
                                COUNT(*) AS n
                           FROM show_estimate_lines GROUP BY show_id) l ON l.show_id = e.show_id
             ORDER BY e.updated_at DESC, e.id DESC
             LIMIT 1000""").fetchall()
        uid = session['user_id']
        out = []
        for r in rows:
            if r['is_tentative'] and not _d['tentative_visible'](db, uid, r):
                continue
            if status in STATUSES and r['status'] != status:
                continue
            sub = float(r['labor']) + float(r['gear']) + float(r['rental']) + float(r['other'])
            tot = round(sub * (1 + float(r['contingency_pct'] or 0) / 100.0), 2)
            sd = r['show_date']
            out.append({'show_id': r['show_id'], 'name': r['name'], 'venue': r['venue'] or '',
                        'show_date': sd.isoformat() if hasattr(sd, 'isoformat') else None,
                        'show_status': r['show_status'], 'tentative': bool(r['is_tentative']),
                        'is_test': bool(r['is_test']), 'status': r['status'], 'lines': int(r['n']),
                        'labor': round(float(r['labor']), 2), 'gear': round(float(r['gear']), 2),
                        'rental': round(float(r['rental']), 2), 'other': round(float(r['other']), 2),
                        'total': tot,
                        'locked_total': (float(r['locked_total']) if r['locked_total'] is not None
                                         else None),
                        'updated_at': _ts(r['updated_at']), 'locked_at': _ts(r['locked_at'])})
    finally:
        db.close()
    return jsonify({'estimates': out})


# ── Templates (Settings → Estimate Templates) ────────────────────────────────

def _templates_payload(db):
    pmap = _position_map(db)
    blocks = []
    rows = {}
    for r in db.execute('SELECT * FROM estimate_labor_block_rows ORDER BY block_id, sort_order, id'
                        ).fetchall():
        p = pmap.get(r['position_id'])
        rows.setdefault(r['block_id'], []).append({
            'position_id': r['position_id'], 'quantity': int(r['quantity'] or 1),
            'position': p['name'] if p else None, 'rate': p['rate'] if p else 0.0})
    for b in db.execute('SELECT * FROM estimate_labor_blocks ORDER BY sort_order, LOWER(name), id'
                        ).fetchall():
        rs = rows.get(b['id'], [])
        blocks.append({'id': b['id'], 'name': b['name'], 'notes': b['notes'] or '',
                       'default_hours': float(b['default_hours'] or 10),
                       'default_days': int(b['default_days'] or 1), 'rows': rs,
                       'heads': sum(r['quantity'] for r in rs),
                       'hourly': round(sum(r['quantity'] * r['rate'] for r in rs), 2)})
    packages = [{'id': p['id'], 'name': p['name'], 'kind': p['kind'], 'vendor': p['vendor'] or '',
                 'description': p['description'] or '', 'rate': float(p['rate'] or 0),
                 'rate_basis': p['rate_basis'] or 'flat'}
                for p in db.execute('SELECT * FROM estimate_packages '
                                    'ORDER BY kind, sort_order, LOWER(name), id').fetchall()]
    positions = [{'id': pid, 'name': p['name'], 'rate': p['rate']}
                 for pid, p in sorted(pmap.items(), key=lambda kv: kv[1]['name'].lower())]
    return {'blocks': blocks, 'packages': packages, 'positions': positions,
            'package_kinds': {k: KIND_LABELS[k] for k in PACKAGE_KINDS},
            'bases': {k: BASIS_LABELS[k] for k in BASES}}


def _templates_api():
    """The templates for the Estimate tab's pickers (any signed-in
    non-viewer: the same rates the show page's labor estimate shows)."""
    if session.get('is_document_viewer'):
        abort(403)
    db = _db()
    try:
        return jsonify(_templates_payload(db))
    finally:
        db.close()


def _templates_page():
    ok, edit = _templates_rights()
    if not ok:
        abort(403)
    return render_template('estimate_templates.html', user=_d['get_current_user'](),
                           can_edit=edit)


def _tpl_write_guard():
    ok, edit = _templates_rights()
    if not ok or not edit:
        return jsonify({'success': False, 'error': 'Access denied.'}), 403
    return None


def _block_clean(db, data):
    name = text(data.get('name'), LIMITS['name'], 'Name', required=True)
    rows_in = data.get('rows')
    if not isinstance(rows_in, list) or not rows_in:
        raise Refuse('Add at least one position.')
    if len(rows_in) > LIMITS['block_rows']:
        raise Refuse(f'A block holds at most {LIMITS["block_rows"]} positions.')
    valid = {r['id'] for r in db.execute('SELECT id FROM job_positions').fetchall()}
    rows = []
    for r in rows_in:
        if not isinstance(r, dict):
            raise Refuse('Bad position row.')
        pid = num(r.get('position_id'), 1, 2**31 - 1, 'Position', integer=True)
        if pid not in valid:
            raise Refuse('Pick each position from the list.')
        rows.append((pid, num(r.get('quantity'), 1, QTY_MAX, 'Quantity', integer=True)))
    return {'name': name, 'notes': text(data.get('notes'), LIMITS['note'], 'Notes'),
            'default_hours': num(data.get('default_hours'), 0.25, HOURS_MAX, 'Hours per day',
                                 blank=10),
            'default_days': num(data.get('default_days'), 1, DAYS_MAX, 'Days', integer=True,
                                blank=1),
            'rows': rows}


def _block_save(bid=None):
    g = _tpl_write_guard()
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            v = _block_clean(db, data)
            if bid is None:
                n = db.execute('SELECT COUNT(*) AS n FROM estimate_labor_blocks').fetchone()['n']
                if n >= LIMITS['templates']:
                    raise Refuse('Too many labor blocks.')
                bid = db.execute(
                    'INSERT INTO estimate_labor_blocks (name, notes, default_hours, default_days, '
                    'sort_order) VALUES (%s, %s, %s, %s, %s) RETURNING id',
                    (v['name'], v['notes'], v['default_hours'], v['default_days'], n)
                ).fetchone()['id']
                verb = 'ADD'
            else:
                if not db.execute('SELECT 1 FROM estimate_labor_blocks WHERE id = %s FOR UPDATE',
                                  (bid,)).fetchone():
                    raise Refuse('That block no longer exists.', 404)
                db.execute('UPDATE estimate_labor_blocks SET name = %s, notes = %s, '
                           'default_hours = %s, default_days = %s, updated_at = CURRENT_TIMESTAMP '
                           'WHERE id = %s',
                           (v['name'], v['notes'], v['default_hours'], v['default_days'], bid))
                db.execute('DELETE FROM estimate_labor_block_rows WHERE block_id = %s', (bid,))
                verb = 'EDIT'
            for i, (pid, q) in enumerate(v['rows']):
                db.execute('INSERT INTO estimate_labor_block_rows (block_id, position_id, quantity, '
                           'sort_order) VALUES (%s, %s, %s, %s)', (bid, pid, q, i))
            _d['log_audit'](db, f'ESTIMATE_BLOCK_{verb}', 'estimate_labor_block', bid,
                            detail=v['name'])
        except Refuse as e:
            db.rollback()
            return _refuse(e)
        db.commit()
        _log(f'ESTIMATE_BLOCK_{verb} id={bid} by={_user()}')
        return jsonify({'success': True, 'id': bid, **_templates_payload(db)})
    finally:
        db.close()


def _block_delete(bid):
    g = _tpl_write_guard()
    if g:
        return g
    db = _db()
    try:
        r = db.execute('DELETE FROM estimate_labor_blocks WHERE id = %s RETURNING name',
                       (bid,)).fetchone()
        if not r:
            return jsonify({'success': False, 'error': 'Not found.'}), 404
        _d['log_audit'](db, 'ESTIMATE_BLOCK_DELETE', 'estimate_labor_block', bid, detail=r['name'])
        db.commit()
        _log(f'ESTIMATE_BLOCK_DELETE id={bid} by={_user()}')
        return jsonify({'success': True, **_templates_payload(db)})
    finally:
        db.close()


def _package_clean(data):
    kind = data.get('kind')
    if kind not in PACKAGE_KINDS:
        raise Refuse('Pick External rental, In-house gear or Other.')
    basis = data.get('rate_basis') or 'flat'
    if basis not in BASES:
        raise Refuse('Pick flat, per day or per week.')
    return {'name': text(data.get('name'), LIMITS['name'], 'Name', required=True), 'kind': kind,
            'vendor': text(data.get('vendor'), LIMITS['vendor'], 'Vendor'),
            'description': text(data.get('description'), LIMITS['note'], 'Description'),
            'rate': num(data.get('rate'), 0, RATE_MAX, 'Rate'), 'rate_basis': basis}


def _package_save(pid=None):
    g = _tpl_write_guard()
    if g:
        return g
    data = _json_body()
    db = _db()
    try:
        try:
            v = _package_clean(data)
            if pid is None:
                n = db.execute('SELECT COUNT(*) AS n FROM estimate_packages').fetchone()['n']
                if n >= LIMITS['templates']:
                    raise Refuse('Too many packages.')
                pid = db.execute(
                    'INSERT INTO estimate_packages (name, kind, vendor, description, rate, '
                    'rate_basis, sort_order) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id',
                    (v['name'], v['kind'], v['vendor'], v['description'], v['rate'],
                     v['rate_basis'], n)).fetchone()['id']
                verb = 'ADD'
            else:
                r = db.execute(
                    'UPDATE estimate_packages SET name = %s, kind = %s, vendor = %s, '
                    'description = %s, rate = %s, rate_basis = %s, updated_at = CURRENT_TIMESTAMP '
                    'WHERE id = %s RETURNING id',
                    (v['name'], v['kind'], v['vendor'], v['description'], v['rate'],
                     v['rate_basis'], pid)).fetchone()
                if not r:
                    raise Refuse('That package no longer exists.', 404)
                verb = 'EDIT'
            _d['log_audit'](db, f'ESTIMATE_PACKAGE_{verb}', 'estimate_package', pid,
                            detail=v['name'])
        except Refuse as e:
            db.rollback()
            return _refuse(e)
        db.commit()
        _log(f'ESTIMATE_PACKAGE_{verb} id={pid} by={_user()}')
        return jsonify({'success': True, 'id': pid, **_templates_payload(db)})
    finally:
        db.close()


def _package_delete(pid):
    g = _tpl_write_guard()
    if g:
        return g
    db = _db()
    try:
        r = db.execute('DELETE FROM estimate_packages WHERE id = %s RETURNING name',
                       (pid,)).fetchone()
        if not r:
            return jsonify({'success': False, 'error': 'Not found.'}), 404
        _d['log_audit'](db, 'ESTIMATE_PACKAGE_DELETE', 'estimate_package', pid, detail=r['name'])
        db.commit()
        _log(f'ESTIMATE_PACKAGE_DELETE id={pid} by={_user()}')
        return jsonify({'success': True, **_templates_payload(db)})
    finally:
        db.close()


# ── Registration ─────────────────────────────────────────────────────────────

def register(app, **deps):
    """Wire the module in. `deps`: get_db, login_required, can_access_show,
    module_enabled, log_audit, syslog_logger, get_current_user, ts_out,
    position_rates (db → {position_id: bill rate}), compute_locked_price,
    ot_threshold, ot_multiplier, current_figures (db, show_id → {labor, gear,
    rental}), tentative_can_manage (db, show row), tentative_visible (db,
    uid, row), is_asset_authority, can_schedule_labor, reset_asset_approval,
    get_logo_for_venue, get_venue_pdf_colors, pdf_font_config,
    safe_content_disposition."""
    _d.update(deps, app=app)
    login = deps['login_required']
    on = deps['module_enabled']
    from functools import wraps

    def guard(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if not on('estimates'):
                abort(404)
            return view(*a, **kw)
        return login(wrapped)

    def rule(path, endpoint, view, methods=('GET',)):
        app.add_url_rule(path, endpoint, guard(view), methods=list(methods))

    rule('/estimates', 'estimates_page', _list_page)
    rule('/api/estimates', 'estimates_list', _list_api)
    rule('/api/estimate-templates', 'estimate_templates_api', _templates_api)
    rule('/shows/<int:show_id>/estimate', 'estimate_get', _estimate_get)
    rule('/shows/<int:show_id>/estimate', 'estimate_create', _estimate_create, ('POST',))
    rule('/shows/<int:show_id>/estimate', 'estimate_update', _estimate_update, ('PUT',))
    rule('/shows/<int:show_id>/estimate', 'estimate_delete', _estimate_delete, ('DELETE',))
    rule('/shows/<int:show_id>/estimate/lines', 'estimate_lines_add', _lines_add, ('POST',))
    rule('/shows/<int:show_id>/estimate/lines/<int:lid>', 'estimate_line_update', _line_update,
         ('PUT',))
    rule('/shows/<int:show_id>/estimate/lines/<int:lid>', 'estimate_line_delete', _line_delete,
         ('DELETE',))
    rule('/shows/<int:show_id>/estimate/lock', 'estimate_lock', _estimate_lock, ('POST',))
    rule('/shows/<int:show_id>/estimate/reopen', 'estimate_reopen', _estimate_reopen, ('POST',))
    rule('/shows/<int:show_id>/estimate/copy-rentals', 'estimate_copy_rentals', _copy_rentals,
         ('POST',))
    rule('/shows/<int:show_id>/estimate.pdf', 'estimate_pdf', _estimate_pdf)
    rule('/settings/estimate-templates', 'estimate_templates_page', _templates_page)
    rule('/settings/estimate-templates/blocks', 'estimate_block_add', lambda: _block_save(None),
         ('POST',))
    rule('/settings/estimate-templates/blocks/<int:bid>', 'estimate_block_edit',
         lambda bid: _block_save(bid), ('PUT',))
    rule('/settings/estimate-templates/blocks/<int:bid>', 'estimate_block_delete', _block_delete,
         ('DELETE',))
    rule('/settings/estimate-templates/packages', 'estimate_package_add',
         lambda: _package_save(None), ('POST',))
    rule('/settings/estimate-templates/packages/<int:pid>', 'estimate_package_edit',
         lambda pid: _package_save(pid), ('PUT',))
    rule('/settings/estimate-templates/packages/<int:pid>', 'estimate_package_delete',
         _package_delete, ('DELETE',))


if __name__ == '__main__':
    print('estimates_module self-test:', 'ok' if _selftest() else 'FAILED')
