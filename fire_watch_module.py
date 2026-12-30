"""
Fire Watch — one fire guard and one special effects permit a day (module `fire_watch`).

A PM requests a watch on the show page (Advance tab, the `fire_watch` form
field); the fire watch manager (admins + users.is_fire_watch_manager) works the
list on /external-services, fills the PDF form and sends it. A show has ONE
watch (= one form, one permit) for each day with effects; a HOUSE watch (show_id NULL) is one the manager adds with no show.

Rules this file keeps:
  * Never imports app.py: ONE register(app, **deps) call. Never gates on is_app_*.
  * One person, always. End = start + hours (it may be on the next day).
  * ONE PER DAY: a show can't get a second open watch on a date (_day_taken,
    under the show's row lock). All effects of the day go on that one form
    (`effect` = names joined with EFFECT_SEP). A request for many days makes
    one watch for each.
  * COST = permit + watch. Permit: days = watch date - notice_date; days <=
    fire_watch_cutoff_days -> 'short', else 'standard'. notice_date = the
    request day; only a PM moving the watch date restarts it. Watch: a fixed
    price for the first BASE_HOURS, then a price for each hour more. All three
    amounts are SNAPSHOTS on the row: a settings change never reprices a watch
    — only an edit that changes the permit type, or the manager's `reprice`,
    reads the settings again.
  * Rows from before 3.111.0 have hours NULL (= blocks x 4) and no amounts but
    rate_amount: they keep their cost until an edit of date / hours, or
    `reprice`, calculates it by the rule above.
  * A show watch that is not cancelled owns ONE schedule row
    (schedule_rows.fire_watch_id): written only by app.py's
    _sync_managed_schedule_rows from schedule_rows() below, from the moment it
    is requested. With a cost it owns ONE show_external_rentals line
    (sync_charge), billed only with bill_on_invoice (app.py _ER_BILLED_SQL).
    A house watch has neither.
  * SENDING: the e-mail is claimed (email_state 'sending') and committed before
    anything is mailed, so two clicks / workers can't send twice; a repeat
    needs `resend`. No connection is held while the PDF is made or mailed. Only
    a send that worked moves the watch to Sent. While one runs, edits are
    refused (_sending), so the watch and the form that went out agree.
    Always through app.py's _send_email (TEST_MODE gate).
  * manager_notes, form values and e-mail details go to managers only.
Syslog: FIRE_WATCH_* (ids and codes only).
"""

import json
import math
import re
import threading
from datetime import date, datetime, timedelta
from functools import wraps

from flask import abort, jsonify, make_response, request, session
from werkzeug.utils import secure_filename

import db_adapter
from web_util import like_pattern

_d = {}

MODULE_KEY = 'fire_watch'
STATUSES = ('requested', 'seen', 'sent', 'completed', 'cancelled')
STATUS_LABELS = {'requested': 'Submitted', 'seen': 'Seen', 'sent': 'Sent',
                 'completed': 'Completed', 'cancelled': 'Cancelled'}
OPEN_STATUSES = ('requested', 'seen', 'sent')
RATE_LABELS = {'short': 'Short-notice permit', 'standard': 'Standard permit'}
BASE_HOURS = 4               # the fixed first part of a watch, and its minimum
MAX_HOURS = 24
MAX_DAYS = 31                # days in one request
FORM_PARTS = 12              # 4-hour parts a PDF form can name (fw:block<n>_*)
EFFECT_SEP = ' + '
URGENT_DAYS = 7
COMPLETE_DAYS_MAX = 60
CUTOFF_MAX = 365
MAX_RECIPIENTS = 20
STUCK_SEND_MIN = 10          # a 'sending' older than this never got its answer

RENTAL_LOCKED = ('This line comes from Fire Watch. The fire watch manager changes '
                 'its cost on the External Services page.')
DEFAULT_EFFECTS = ['Haze / Fog', 'Pyrotechnics', 'Open Flame', 'Candles', 'Lasers',
                   'Dry Ice / Low Fog', 'Cryo / CO2', 'Confetti', 'Other']
PREFIX = 'fire_watch_'
RATE_KEYS = ('permit_short', 'permit_standard', 'rate_first', 'rate_hour')
DEFAULTS = {'cutoff_days': '14', 'permit_short': '300.00', 'permit_standard': '150.00',
            'rate_first': '292.00', 'rate_hour': '73.00',
            'effects': json.dumps(DEFAULT_EFFECTS), 'pdf_template_id': '', 'recipients': '',
            'email_text': 'The fire watch form is attached.', 'auto_email': '0',
            'complete_mode': 'manual', 'complete_days': '1'}

_REQUEST_FIELDS = ('watch_date', 'start_time', 'hours', 'effect', 'notes', 'venue')
_MANAGER_FIELDS = ('purpose', 'cost', 'cost_override', 'bill_on_invoice', 'manager_notes')
_MANAGER_KEYS = _MANAGER_FIELDS + ('reprice', 'no_email', 'resend')
# What the PDF form says: a change after it was mailed means the form is old.
_FORM_FIELDS = ('watch_date', 'start_time', 'hours', 'effect', 'notes', 'venue', 'purpose')
# Never sent to a PM.
_PRIVATE = ('manager_notes', 'form_values', 'requested_by', 'sent_by', 'updated_by',
            'cancel_requested_by', 'emailed_by', 'emailed_to', 'email_state', 'email_state_at')


# ── settings ──────────────────────────────────────────────────────────────────

def _get(k):
    return _d['get_app_setting'](PREFIX + k, DEFAULTS[k])


def _int_in(v, lo, hi, default):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


def _money(v):
    """A dollar amount >= 0 with cents, None when blank; ValueError otherwise."""
    if isinstance(v, bool):
        raise ValueError
    s = str(v if v is not None else '').strip().replace('$', '').replace(',', '')
    if not s:
        return None
    n = round(float(s), 2)
    if not math.isfinite(n) or not 0 <= n <= 1_000_000:
        raise ValueError
    return n


def _money_or_none(v):
    try:
        return _money(v)
    except ValueError:
        return None


def _effects(raw):
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        v = None
    out = [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []
    return out or list(DEFAULT_EFFECTS)


def settings():
    mode = _get('complete_mode')
    return {'cutoff_days': _int_in(_get('cutoff_days'), 0, CUTOFF_MAX, 14),
            **{k: _money_or_none(_get(k)) for k in RATE_KEYS},
            'effects': _effects(_get('effects')),
            'pdf_template_id': _int_in(_get('pdf_template_id'), 1, 2**31 - 1, None),
            'recipients': _d['parse_extra'](_get('recipients'))[0],
            'email_text': _get('email_text'),
            'auto_email': _get('auto_email') == '1',
            'complete_mode': mode if mode in ('manual', 'auto') else 'manual',
            'complete_days': _int_in(_get('complete_days'), 0, COMPLETE_DAYS_MAX, 1)}


# ── times, rate, cost ─────────────────────────────────────────────────────────

def _start_minutes(hhmm):
    m = re.fullmatch(r'(\d{2}):(\d{2})', hhmm or '')
    return int(m[1]) * 60 + int(m[2]) if m else 0


def _hours(w):
    """Length of a stored watch. hours NULL = made as 4-hour blocks (before 3.111.0)."""
    return int(w['hours'] or (w['blocks'] or 1) * BASE_HOURS)


def _span(watch_date, start_time, hours):
    """(start, end) datetimes."""
    t = datetime.combine(watch_date, datetime.min.time()) + timedelta(minutes=_start_minutes(start_time))
    return t, t + timedelta(hours=hours)


def _parts(start, end):
    """[(start, end), …] of each 4-hour part; the last can be shorter."""
    out, step = [], timedelta(hours=BASE_HOURS)
    while start < end:
        out.append((start, min(start + step, end)))
        start += step
    return out


def _sched_time(dt, day):
    """'22:00', or '1+02:00' on the day after `day` (the schedule's form)."""
    off = (dt.date() - day).days
    return (f'{off}+' if off else '') + dt.strftime('%H:%M')


def _rate_type(watch_date, notice_date, cutoff):
    return 'short' if (watch_date - notice_date).days <= cutoff else 'standard'


def _rate_why(watch_date, notice_date, rate_type):
    n = (watch_date - notice_date).days
    when = ('The date is before the request date' if n < 0 else 'Same day' if n == 0
            else f"{n} {'day' if n == 1 else 'days'} before")
    return f"{when}: {RATE_LABELS.get(rate_type, 'no rate').lower()}"


def _watch_cost(first, hour, hours):
    """The fire watch without its permit; None when an amount it needs is not set."""
    more = max(0, hours - BASE_HOURS)
    if first is None or (more and hour is None):
        return None
    return round(float(first) + more * float(hour or 0), 2)


def _price(vals, cur, cfg, fresh=False):
    """The price columns of a watch. The stored amounts stay (the permit while
    its type is the same): settings changes never reprice, unless `fresh`."""
    rt = _rate_type(vals['watch_date'], vals['notice_date'], cfg['cutoff_days'])

    def kept(col, key, same=True):
        old = cur[col] if cur and not fresh and same else None
        return cfg[key] if old is None else float(old)
    permit = kept('permit_amount', 'permit_' + rt, bool(cur) and cur['rate_type'] == rt)
    first, hour = kept('first_amount', 'rate_first'), kept('hour_amount', 'rate_hour')
    watch = _watch_cost(first, hour, vals['hours'])
    return {'rate_type': rt, 'rate_amount': None, 'permit_amount': permit, 'first_amount': first,
            'hour_amount': hour, 'cost': None if permit is None or watch is None else round(permit + watch, 2)}


def _has_parts(w):
    """The cost is permit + watch as calculated (not typed, not an old block price)."""
    return not w['cost_override'] and w['cost'] is not None and w['permit_amount'] is not None


def _effect_list(text):
    return [x.strip() for x in (text or '').split(EFFECT_SEP) if x.strip()]


def _day_taken(db, show_id, days, but=0):
    """The first of `days` on which the show has a different open watch, or None.
    The caller holds the show's row lock."""
    r = db.execute("SELECT MIN(watch_date) AS d FROM fire_watches WHERE show_id=%s AND id<>%s "
                   "AND status<>'cancelled' AND watch_date = ANY(%s)", (show_id, but, list(days))).fetchone()
    return _d['as_date'](r['d'])


def _taken_msg(day):
    return (f"This show has a fire watch on {_d['mail_date'](day)}. Each day has one form. Change that fire "
            'watch: add the effect, or change the hours.')


# ── what the show carries: schedule row + charge line ─────────────────────────

def schedule_rows(db, show_id):
    """The schedule rows this module wants on the show, for app.py's
    _sync_managed_schedule_rows: (owner column, id, date, start, end,
    description, notes)."""
    out = []
    for w in db.execute(
            "SELECT id, watch_date, start_time, hours, blocks, effect, status FROM fire_watches "
            "WHERE show_id = %s AND status <> 'cancelled' ORDER BY watch_date, start_time, id",
            (show_id,)).fetchall():
        day = _d['as_date'](w['watch_date'])
        end = _span(day, w['start_time'], _hours(w))[1]
        notes = ' · '.join(x for x in (
            (w['effect'] or '').strip(),
            'Requested' if w['status'] in ('requested', 'seen') else '') if x)
        out.append(('fire_watch_id', w['id'], day, w['start_time'] or '', _sched_time(end, day),
                    'Fire Watch', notes))
    return out


def _usd(v):
    return f'${float(v):,.2f}' if v is not None else ''


def _times_text(w):
    day = _d['as_date'](w['watch_date'])
    end = _span(day, w['start_time'], _hours(w))[1]
    off = (end.date() - day).days
    return (f"{w['start_time']}–{end.strftime('%H:%M')}"
            + (' (next day)' if off == 1 else f' (+{off} days)' if off else ''))


def sync_charge(db, wid):
    """Keep watch `wid`'s show_external_rentals line: it exists while the watch
    is on a show, is not cancelled and has a cost. Each effect is its own audit
    row (FIRE_ER_*, never undoable by hand). Caller commits."""
    w = db.execute('SELECT * FROM fire_watches WHERE id=%s', (wid,)).fetchone()
    rows = db.execute('SELECT id FROM show_external_rentals WHERE fire_watch_id=%s ORDER BY id',
                      (wid,)).fetchall()
    want = bool(w) and w['show_id'] is not None and w['status'] != 'cancelled' and w['cost'] is not None
    snap = _d['snapshot_row']
    for r in (rows[1:] if want else rows):
        gone = snap(db, 'show_external_rentals', r['id'])
        db.execute('DELETE FROM show_external_rentals WHERE id=%s', (r['id'],))
        _d['log_audit'](db, 'FIRE_ER_DELETE', 'show_external_rental', r['id'],
                        show_id=(gone or {}).get('show_id'), before=gone,
                        detail=f'fire watch #{wid}: charge line removed')
    if not want:
        return
    desc = 'Fire watch' + (f" — {w['effect']}" if w['effect'] else '') \
        + f" ({_d['as_date'](w['watch_date']).isoformat()}, {_times_text(w)})"
    if _has_parts(w):
        desc += (f" — special effects permit {_usd(w['permit_amount'])}, "
                 f"fire watch {_usd(w['cost'] - w['permit_amount'])}")
    if rows:
        rid = rows[0]['id']
        before = snap(db, 'show_external_rentals', rid)
        db.execute('UPDATE show_external_rentals SET show_id=%s, description=%s, cost=%s WHERE id=%s',
                   (w['show_id'], desc, float(w['cost']), rid))
        old, new = _d['audit_diff'](before, snap(db, 'show_external_rentals', rid))
        if old or new:
            _d['log_audit'](db, 'FIRE_ER_UPDATE', 'show_external_rental', rid, show_id=w['show_id'],
                            before=old, after=new, detail=f'fire watch #{wid}: charge line changed')
        return
    order = db.execute('SELECT COALESCE(MAX(sort_order), 0) + 1 AS n FROM show_external_rentals '
                       'WHERE show_id=%s', (w['show_id'],)).fetchone()['n']
    rid = db.execute(
        'INSERT INTO show_external_rentals (show_id, description, cost, pdf_filename, sort_order, '
        "fire_watch_id) VALUES (%s, %s, %s, '', %s, %s) RETURNING id",
        (w['show_id'], desc, float(w['cost']), order, wid)).fetchone()['id']
    _d['log_audit'](db, 'FIRE_ER_ADD', 'show_external_rental', rid, show_id=w['show_id'],
                    after=snap(db, 'show_external_rentals', rid),
                    detail=f'fire watch #{wid}: charge line added')


def _sync_show(db, w):
    """After a write to a show's watch: its schedule row and its charge."""
    if w['show_id'] is None:
        return
    _d['sync_schedule'](db, w['show_id'])
    sync_charge(db, w['id'])
    db.execute('UPDATE shows SET updated_at=CURRENT_TIMESTAMP WHERE id=%s', (w['show_id'],))


# ── output ────────────────────────────────────────────────────────────────────

_SELECT = """SELECT w.*, s.name AS show_name, s.venue AS show_venue,
                      COALESCE(s.is_test, 0) AS show_is_test
               FROM fire_watches w LEFT JOIN shows s ON s.id = w.show_id"""
_STAMPS = ('created_at', 'updated_at', 'seen_at', 'sent_at', 'completed_at',
           'cancel_requested_at', 'email_state_at', 'emailed_at')
# The naive DB-clock stamps as timestamptz, so the browser gets an offset.
_SELECT_TZ = _SELECT.replace('w.*', 'w.*, ' + ', '.join(
    f'w.{c}::timestamptz AS {c}_tz' for c in _STAMPS))


def _out(w, manager):
    d = {k: v for k, v in dict(w).items() if not k.endswith('_tz')}
    day, notice = _d['as_date'](w['watch_date']), _d['as_date'](w['notice_date'])
    end = _span(day, w['start_time'], _hours(w))[1]
    d.pop('blocks', None)
    d['watch_date'], d['notice_date'] = day.isoformat(), notice.isoformat() if notice else None
    for c in _STAMPS:
        d[c] = _d['ts_out'](w.get(c + '_tz', w.get(c)))
    for k in ('cost', 'rate_amount', 'permit_amount', 'first_amount', 'hour_amount'):
        d[k] = float(d[k]) if d[k] is not None else None
    d.update(
        house=w['show_id'] is None,
        show_name=w['show_name'] if w['show_id'] is not None else None,
        status_label=STATUS_LABELS.get(w['status'], w['status']),
        hours=_hours(w),
        end_time=end.strftime('%H:%M'), end_date=end.date().isoformat(),
        times_text=_times_text(w),
        watch_cost=round(d['cost'] - d['permit_amount'], 2) if _has_parts(d) else None,
        rate_label=RATE_LABELS.get(w['rate_type'], ''),
        rate_why=_rate_why(day, notice, w['rate_type']) if notice and w['rate_type'] else '',
        cancel_pending=bool(w['cancel_requested_at']) and w['status'] in OPEN_STATUSES)
    state = w['email_state'] or ''
    if state == 'sending' and _stale(w):
        state = 'uncertain'
    d['email_state'] = state
    try:
        d['form_values'] = json.loads(w['form_values'] or '{}')
    except ValueError:
        d['form_values'] = {}
    if not manager:
        for k in _PRIVATE:
            d.pop(k, None)
    return d


def _stale(w):
    at = w.get('email_state_at_tz') or w.get('email_state_at')
    if not at:
        return True
    now = datetime.now(at.tzinfo) if at.tzinfo else datetime.now()
    return now - at > timedelta(minutes=STUCK_SEND_MIN)


SENDING_NOW = ('The app sends the form of this fire watch at this time. Wait a minute, then try '
               'again.')


def _sending(w):
    """The form is on its way: an edit now would leave the watch Sent with
    text that the form does not have."""
    return w['email_state'] == 'sending' and not _stale(w)


def _load(db, wid):
    return db.execute(_SELECT_TZ + ' WHERE w.id=%s AND COALESCE(s.is_tentative, 0) < 2', (wid,)).fetchone()


def _lock(db, wid):
    """The watch under its locks, show first (the order a show delete, a merge
    and a schedule save take them)."""
    r = db.execute('SELECT show_id FROM fire_watches WHERE id=%s', (wid,)).fetchone()
    if not r:
        return None
    if r['show_id'] is not None:
        db.execute('SELECT 1 FROM shows WHERE id=%s FOR UPDATE', (r['show_id'],))
    return db.execute(_SELECT + ' WHERE w.id=%s AND COALESCE(s.is_tentative, 0) < 2 FOR UPDATE OF w', (wid,)).fetchone()


# ── access ────────────────────────────────────────────────────────────────────

def _on(f):
    """The module's switch, then a signed-in user (404 / sign-in page)."""
    @wraps(f)
    def inner(*a, **kw):
        if not _d['module_enabled'](MODULE_KEY):
            abort(404)
        return f(*a, **kw)
    return _d['login_required'](inner)


def _managers_only(f):
    @wraps(f)
    def inner(*a, **kw):
        if not _d['is_manager']():
            return jsonify({'error': 'Only the fire watch manager can do that.'}), 403
        if request.method != 'GET':
            ro = _readonly()
            if ro:
                return ro
        return f(*a, **kw)
    return _on(inner)


def _readonly():
    """The _readonly_guard rule for a write (admins exempt), or None."""
    if session.get('is_readonly') and session.get('user_role') != 'admin':
        return jsonify({'error': 'Read-only access'}), 403
    return None


def _editor(show_id):
    return (show_id is not None and not session.get('is_readonly')
            and not session.get('is_restricted')
            and _d['can_access_show'](session['user_id'], show_id))


def _who():
    return session.get('display_name') or session.get('username') or 'Someone'


def _log(msg):
    _d['syslog_logger'].info(f"{msg} by={session.get('username')}")


# ── notifications ─────────────────────────────────────────────────────────────

def _title_of(w):
    return w['show_name'] if w['show_id'] is not None else 'House fire watch'


def _summary(w):
    return f"{w['effect'] or 'Fire watch'} · {_d['as_date'](w['watch_date']).isoformat()} {_times_text(w)}"


def _facts(w):
    return [('Show', w['show_name'] or ''), ('Purpose', w['purpose'] or ''),
            ('Date', _d['mail_date'](w['watch_date'])), ('Time', _times_text(w)),
            ('Room', w['venue'] or ''), ('Effect', w['effect'] or ''), ('Notes', w['notes'] or '')]


def _manager_emails(db):
    me = session.get('user_id')
    for cond in ('is_fire_watch_manager = 1', "role = 'admin'"):
        rows = db.execute(f"SELECT id, email FROM users WHERE {cond} AND COALESCE(is_locked, 0) = 0 "
                          "AND COALESCE(pending_approval, 0) = 0 AND COALESCE(email, '') <> ''").fetchall()
        if rows:
            return list({r['email'].strip().lower(): r['email'].strip()
                         for r in rows if r['id'] != me}.values())
    return []


def _bell_managers(db, w, title, body):
    _d['notify_users'](db, _d['role_user_ids'](db, 'is_fire_watch_manager',
                                               exclude_user_id=session.get('user_id')),
                       title=f'{title} — {_title_of(w)}', body=body,
                       link_url=f"/external-services?fire={w['id']}", kind='fire_watch',
                       show_id=w['show_id'], coalesce_key=f"fire:{w['id']}")


def _bell_user(db, w, uid, title, body):
    if uid and uid != session.get('user_id'):
        _d['notify_users'](db, [uid], title=f'{title} — {_title_of(w)}', body=body,
                           link_url=(f"/shows/{w['show_id']}?tab=advance#fire-watch-section"
                                     if w['show_id'] is not None else f"/external-services?fire={w['id']}"),
                           kind='fire_watch', show_id=w['show_id'], coalesce_key=f"fire_req:{w['id']}")


def _bell_done(db, wid):
    db.execute("UPDATE notifications SET read_at=CURRENT_TIMESTAMP WHERE kind='fire_watch' "
               'AND field_key=%s AND read_at IS NULL', (f'fire:{wid}',))


def _user_email(db, uid):
    r = db.execute("SELECT email FROM users WHERE id=%s AND COALESCE(is_locked, 0) = 0 "
                   "AND COALESCE(email, '') <> ''", (uid,)).fetchone() if uid else None
    return [r['email']] if r and uid != session.get('user_id') else []


def _mail_later(to, w, title, intro, to_manager, blocks=(), facts=None):
    """Mail in the background: SMTP never holds up a request."""
    if not to:
        return
    url = _d['mail_url'](f"/external-services?fire={w['id']}" if to_manager or w['show_id'] is None
                         else f"/shows/{w['show_id']}?tab=advance#fire-watch-section")
    body, html = _d['mail'](f'{title} — {_title_of(w)}', eyebrow='Fire watch', intro=intro,
                            facts=facts or _facts(w), blocks=list(blocks),
                            button=('Open the fire watch', url))
    subject = f'3·2·1→THEATER: {title} — {_title_of(w)}'
    ctx = {'purpose': 'fire_watch', 'show_id': w['show_id'], 'triggered_by': session.get('user_id')}

    def _bg():
        for addr in to:
            _d['send_simple'](addr, subject, body, html, ctx)      # never raises
    threading.Thread(target=_bg, daemon=True).start()


def _tell_requester(db, w, status):
    """Bell + the addresses to mail after commit, for a manager's status change."""
    title = {'seen': 'Fire watch request seen', 'sent': 'Fire watch form sent',
             'completed': 'Fire watch completed', 'cancelled': 'Fire watch cancelled'}.get(status)
    if not title or not w['requested_by']:
        return None, []
    _bell_user(db, w, w['requested_by'], title, _summary(w))
    return title, _user_email(db, w['requested_by'])


_STATUS_INTRO = {
    'seen': 'The fire watch manager has your request and works on it.',
    'sent': 'The fire watch manager sent the form for this fire watch.',
    'completed': 'This fire watch is completed.',
    'cancelled': 'This fire watch is cancelled. It is no longer on the production schedule.'}


# ── request bodies ────────────────────────────────────────────────────────────

def _clean(data, fields, cfg, cur=None):
    """({field: value}, None) for the keys of `fields` in `data`, or
    (None, message)."""
    out = {}
    if 'blocks' in data and 'hours' not in data:        # a page from before 3.111.0
        n = _int_in(data['blocks'], 1, FORM_PARTS, None)
        data = dict(data, hours=n * BASE_HOURS if n else None)
    for k in fields:
        if k not in data:
            continue
        v = data[k]
        if k == 'watch_date':
            try:
                out[k] = date.fromisoformat(str(v or '').strip())
            except ValueError:
                return None, 'Select the date of the fire watch.'
            if not 2000 <= out[k].year <= 2100:
                return None, 'Select a date from 2000 to 2100.'
        elif k == 'start_time':
            t = _d['labor_time'](v)
            if not t:
                return None, 'Enter the start time as HH:MM (24-hour).'
            out[k] = t
        elif k == 'hours':
            n = None if isinstance(v, (bool, float)) else _int_in(v, BASE_HOURS, MAX_HOURS, None)
            if n is None and not (cur and v == _hours(cur)):       # an old, longer watch stays valid
                return None, f'Select the number of hours, from {BASE_HOURS} to {MAX_HOURS}.'
            n = n or v
            out[k] = n
        elif k == 'effect':
            old = (cur['effect'] or '') if cur else ''
            if isinstance(v, list):
                known = {x.lower(): x for x in _effect_list(old) + cfg['effects']}  # a removed one stays valid here
                e = list(dict.fromkeys(known.get(str(x or '').strip().lower()) for x in v))
                if not e or None in e:
                    return None, 'Select one or more types of effect from the list.'
                out[k] = EFFECT_SEP.join(e)
            else:
                e = str(v or '').strip()
                if e != old:
                    e = next((x for x in cfg['effects'] if x.lower() == e.lower()), None)
                    if e is None:
                        return None, 'Select one or more types of effect from the list.'
                out[k] = e
        elif k == 'cost':
            try:
                out[k] = _money(v)
            except ValueError:
                return None, 'Cost must be a number, zero or more.'
        elif k in ('cost_override', 'bill_on_invoice'):
            out[k] = 1 if v in (1, True, '1', 'true') else 0
        else:
            out[k] = str(v if v is not None else '').strip()[
                :4000 if k in ('notes', 'manager_notes') else 300]
    return out, None


def _insert(db, vals, show_id):
    vals = dict(vals, show_id=show_id, requested_by=session['user_id'], requested_by_name=_who()[:200],
                updated_by=session['user_id'])
    wid = db.execute(f"INSERT INTO fire_watches ({', '.join(vals)}) "
                     f"VALUES ({', '.join(['%s'] * len(vals))}) RETURNING id",
                     tuple(vals.values())).fetchone()['id']
    _d['log_audit'](db, 'FIRE_WATCH_ADD', 'fire_watch', wid, show_id=show_id,
                    after=_d['snapshot_row'](db, 'fire_watches', wid))
    return wid


def _rates_out(cfg):
    return {**{k: cfg[k] for k in RATE_KEYS}, 'cutoff_days': cfg['cutoff_days'],
            'base_hours': BASE_HOURS, 'max_hours': MAX_HOURS, 'max_days': MAX_DAYS,
            'today': date.today().isoformat()}


# ── the show page ─────────────────────────────────────────────────────────────

def show_list(show_id):
    if not _d['can_access_show'](session['user_id'], show_id):
        return jsonify({'error': 'Access denied'}), 403
    cfg, manager = settings(), _d['is_manager']()
    db = _d['get_db']()
    try:
        show = db.execute('SELECT venue, show_date, COALESCE(is_tentative, 0) AS is_tentative '
                          'FROM shows WHERE id=%s', (show_id,)).fetchone()
        if not show:
            return jsonify({'error': 'Show not found'}), 404
        rows = db.execute(_SELECT_TZ + ' WHERE w.show_id=%s ORDER BY w.watch_date, w.start_time, w.id',
                          (show_id,)).fetchall()
        first = db.execute('SELECT MIN(perf_date) AS d FROM show_performances WHERE show_id=%s',
                           (show_id,)).fetchone()['d']
        venues = _d['venues'](db)
    finally:
        db.close()
    first = _d['as_date'](first) or _d['as_date'](show['show_date'])
    out = []
    for r in rows:
        w = _out(r, manager)
        w['can_edit'] = manager or (r['status'] in ('requested', 'seen') and not _started(r))
        out.append(w)
    return jsonify({
        'watches': out, 'can_manage': manager,
        'can_request': bool(_editor(show_id)) and not show['is_tentative'],
        'tentative': show['is_tentative'] == 1,
        'defaults': {'watch_date': first.isoformat() if first else '', 'start_time': '', 'hours': BASE_HOURS,
                     'effect': '', 'venue': show['venue'] or '', 'notes': ''},
        'effect_sep': EFFECT_SEP,
        'effects': cfg['effects'], 'venues': venues, 'rates': _rates_out(cfg),
        'statuses': [{'key': k, 'label': STATUS_LABELS[k]} for k in STATUSES]})


def show_create(show_id):
    if not _editor(show_id):
        _log(f'FIRE_WATCH_DENIED show_id={show_id} reason=no_access')
        return jsonify({'error': 'Access denied'}), 403
    cfg, body = settings(), _d['json_obj']()
    # `days` = [{watch_date, start_time, hours}, …]: one watch (one form) for each.
    days = body.get('days', [{}])
    if not isinstance(days, list) or not 1 <= len(days) <= MAX_DAYS or not all(isinstance(x, dict) for x in days):
        return jsonify({'error': f'Give a minimum of one and a maximum of {MAX_DAYS} days.'}), 400
    want, err = [], None
    for x in days:
        vals, err = _clean({**body, **{k: x[k] for k in ('watch_date', 'start_time', 'hours') if k in x}},
                           _REQUEST_FIELDS, cfg)
        err = err or _missing(vals)
        if not err and vals['watch_date'] < date.today() and not _d['is_manager']():
            err = 'This date is before today. Select a different date.'
        if not err and any(v['watch_date'] == vals['watch_date'] for v in want):
            err = 'A date is in the request two times. Each day has one form.'
        if err:
            return jsonify({'error': err}), 400
        want.append(vals)
    want.sort(key=lambda v: v['watch_date'])
    db = _d['get_db']()
    try:
        show = db.execute('SELECT venue, COALESCE(is_tentative, 0) AS is_tentative FROM shows '
                          'WHERE id=%s FOR UPDATE', (show_id,)).fetchone()
        if not show:
            return jsonify({'error': 'Show not found'}), 404
        if show['is_tentative']:
            return jsonify({'error': 'This is a tentative show. Confirm the show before you '
                                     'request a fire watch.'}), 409
        taken = _day_taken(db, show_id, [v['watch_date'] for v in want])
        if taken:
            return jsonify({'error': _taken_msg(taken)}), 400
        made = []
        for vals in want:
            vals['venue'] = vals.get('venue') or show['venue'] or ''
            vals['notice_date'] = date.today()
            vals.update(_price(vals, None, cfg))
            w = _load(db, _insert(db, vals, show_id))
            _sync_show(db, w)
            _bell_managers(db, w, 'New fire watch request', _summary(w))
            made.append(w)
        to = _manager_emails(db)
        db.commit()
    finally:
        db.close()
    for w in made:
        _log(f"FIRE_WATCH_ADD id={w['id']} show_id={show_id}")
    n = len(made)
    if n == 1:
        _mail_later(to, made[0], 'Fire Watch Requested', f'{_who()} requested a fire watch.', True)
    else:
        _mail_later(to, made[0], 'Fire Watches Requested',
                    f'{_who()} requested a fire watch on {n} days. Each day is a different request with its own form.',
                    True, [{'heading': 'Days', 'items': [
                        f"{_d['mail_date'](w['watch_date'])}, {_times_text(w)}" for w in made]}],
                    [f for f in _facts(made[0]) if f[0] not in ('Date', 'Time')])
    out = [_out(w, _d['is_manager']()) for w in made]
    return jsonify({'success': True, 'watch': out[0], 'watches': out}), 201


def _missing(vals):
    if 'watch_date' not in vals:
        return 'Select the date of the fire watch.'
    if 'start_time' not in vals:
        return 'Enter the start time as HH:MM (24-hour).'
    if 'effect' not in vals:
        return 'Select one or more types of effect from the list.'
    vals.setdefault('hours', BASE_HOURS)
    return None


def _started(w):
    """The manager put work into it: a PM can then only ASK for a cancellation."""
    return bool(w['cost_override'] or w['emailed_at'] or (w['form_values'] or '{}') not in ('{}', ''))


# ── one watch ─────────────────────────────────────────────────────────────────

def watch_get(wid):
    db = _d['get_db']()
    try:
        w = _load(db, wid)
    finally:
        db.close()
    manager = _d['is_manager']()
    if not w or not (manager or (w['show_id'] is not None
                                 and _d['can_access_show'](session['user_id'], w['show_id']))):
        return jsonify({'error': 'Not found'}), 404
    return jsonify({'watch': _out(w, manager)})


def watch_update(wid):
    ro = _readonly()
    if ro:
        return ro
    data, cfg, manager = _d['json_obj'](), settings(), _d['is_manager']()
    db = _d['get_db']()
    try:
        cur = _lock(db, wid)
        if not cur:
            return jsonify({'error': 'Not found'}), 404

        def denied(reason, msg, code):
            _log(f"FIRE_WATCH_DENIED id={wid} show_id={cur['show_id']} reason={reason}")
            return jsonify({'error': msg}), code
        if not manager:
            if not _editor(cur['show_id']):
                return denied('no_access', 'Access denied', 403)
            if cur['status'] not in ('requested', 'seen') or _started(cur):
                return denied('manager_working', 'The fire watch manager has this request at this time. '
                              'Use Request cancellation, or tell the manager to change it.', 409)
            if any(k in data for k in _MANAGER_KEYS) or data.get('status') not in (None, 'requested', 'cancelled'):
                return denied('manager_field', 'Only the fire watch manager can change that.', 403)
        if _sending(cur):
            return jsonify({'error': SENDING_NOW}), 409
        status = data.get('status') or cur['status']
        if status not in STATUSES:
            return jsonify({'error': 'Unknown status'}), 400
        if not manager and status == 'requested':
            status = cur['status']                 # a PM's edit keeps 'seen'
        if data.get('status') and data.get('base_status') not in (None, '', cur['status']):
            return jsonify({'error': f"The status of this fire watch changed to \"{STATUS_LABELS[cur['status']]}\" "
                                     'after you opened it. Load the page again and try again.',
                            'current_status': cur['status']}), 409
        vals, err = _clean(data, _REQUEST_FIELDS + (_MANAGER_FIELDS if manager else ()), cfg, cur)
        if err:
            return jsonify({'error': err}), 400
        old_day = _d['as_date'](cur['watch_date'])
        moved = 'watch_date' in vals and vals['watch_date'] != old_day
        if moved and not manager:
            if vals['watch_date'] < date.today():
                return jsonify({'error': 'This date is before today. Select a different date.'}), 400
            vals['notice_date'] = date.today()     # the notice starts again
        if (cur['show_id'] is not None and status != 'cancelled' and (moved or cur['status'] == 'cancelled')
                and _day_taken(db, cur['show_id'], [vals.get('watch_date', old_day)], wid)):
            return jsonify({'error': _taken_msg(vals.get('watch_date', old_day))}), 400
        if 'cost' in vals and 'cost_override' not in vals:
            vals['cost_override'] = 1
        override = vals.get('cost_override', cur['cost_override'])
        full = {'watch_date': vals.get('watch_date', old_day), 'hours': vals.get('hours', _hours(cur)),
                'notice_date': vals.get('notice_date') or _d['as_date'](cur['notice_date']) or date.today()}
        reprice = manager and bool(data.get('reprice'))
        if moved or full['hours'] != _hours(cur) or reprice or (cur['cost_override'] and not override):
            p = _price(full, cur, cfg, fresh=reprice)
            if override:
                p.pop('cost')
            vals.update(p)
        elif not override:
            vals.pop('cost', None)                 # a calculated cost is never typed

        # "Sent" with the automatic e-mail on: save the edits, then the send
        # itself moves the watch to Sent.
        mail_it = (manager and status == 'sent' and cur['status'] in ('requested', 'seen')
                   and cfg['auto_email'] and not data.get('no_email') and not cur['show_is_test'])
        if mail_it:
            status = cur['status']
        _write(db, cur, vals, status)
        w = _load(db, wid)
        changed = sorted(k for k in vals if _norm(vals[k]) != _norm(cur.get(k)))
        title, to = None, []
        if manager:
            if status != cur['status']:
                _bell_done(db, wid)
                title, to = _tell_requester(db, w, status)
            elif {'watch_date', 'start_time', 'hours', 'venue'} & set(changed) and status != 'cancelled':
                _bell_user(db, w, w['requested_by'], 'Fire watch changed', _summary(w))
        elif changed or status != cur['status']:
            title = 'Fire Watch Request Withdrawn' if status == 'cancelled' else 'Fire Watch Request Changed'
            _bell_managers(db, w, title.capitalize(), _summary(w))
            to = _manager_emails(db)
        db.commit()
    finally:
        db.close()
    _log(f"FIRE_WATCH_EDIT id={wid} show_id={cur['show_id']} status={cur['status']}->{status}")
    if title:
        _mail_later(to, w, title, _STATUS_INTRO[status] if manager else
                    f"{_who()} {'withdrew' if status == 'cancelled' else 'changed'} this request.", not manager)
    if mail_it:
        res = _send(wid, resend=bool(data.get('resend')))
        if not isinstance(res, tuple):
            return res
        # The other edits of this save are in: only the send did not work.
        return jsonify(dict(res[0].get_json(), saved=True)), res[1]
    return jsonify({'success': True, 'watch': _out(w, manager),
                    'form_outdated': bool(w['emailed_at']) and bool(set(_FORM_FIELDS) & set(changed))})


def _norm(v):
    return v.isoformat() if isinstance(v, date) else str(v if v is not None else '')


def _write(db, cur, vals, status):
    """Write `vals` + the status and its stamps, then the schedule row and the
    charge; audited old → new. Caller commits."""
    wid = cur['id']
    before = _d['snapshot_row'](db, 'fire_watches', wid)
    sets, params = [f'{k}=%s' for k in vals], list(vals.values())
    uid = session.get('user_id')
    if status in ('requested', 'seen'):
        sets += ['sent_at=NULL', 'sent_by=NULL']
    elif status in ('sent', 'completed') and not cur['sent_at']:
        sets += ['sent_at=CURRENT_TIMESTAMP', 'sent_by=%s']
        params.append(uid)
    if status == 'requested':
        sets.append('seen_at=NULL')
    elif status != 'cancelled' and not cur['seen_at']:
        sets.append('seen_at=CURRENT_TIMESTAMP')
    if status != 'completed':
        sets.append('completed_at=NULL')
    elif not cur['completed_at']:
        sets.append('completed_at=CURRENT_TIMESTAMP')
    if cur['status'] not in OPEN_STATUSES and status in OPEN_STATUSES:
        # Opened again: the old cancellation request was answered.
        sets += ['cancel_requested_at=NULL', 'cancel_requested_by=NULL', "cancel_request_note=''"]
    db.execute(f"UPDATE fire_watches SET {', '.join(sets + ['status=%s', 'updated_by=%s'])}, "
               'updated_at=CURRENT_TIMESTAMP WHERE id=%s', params + [status, uid, wid])
    _sync_show(db, {'id': wid, 'show_id': cur['show_id']})
    _d['log_audit_save'](db, 'FIRE_WATCH_EDIT', 'fire_watch', wid, show_id=cur['show_id'],
                         before=before, after=_d['snapshot_row'](db, 'fire_watches', wid),
                         detail=f"status={cur['status']}->{status}")


def cancel_request(wid):
    """POST: a show editor asks the manager to cancel. DELETE: the editor takes
    it back, or the manager declines it. The manager cancels by the status."""
    ro = _readonly()
    if ro:
        return ro
    manager = _d['is_manager']()
    db = _d['get_db']()
    try:
        w = _lock(db, wid)
        if not w or w['show_id'] is None:
            return jsonify({'error': 'Not found'}), 404
        if not (manager or _editor(w['show_id'])):
            _log(f'FIRE_WATCH_DENIED id={wid} reason=cancel_request_no_access')
            return jsonify({'error': 'Access denied'}), 403
        if w['status'] not in OPEN_STATUSES:
            return jsonify({'error': f"The status of this fire watch is {STATUS_LABELS[w['status']].lower()}."}), 409
        before = _d['snapshot_row'](db, 'fire_watches', wid)
        asker, declined, blocks = w['cancel_requested_by'], False, ()
        if request.method == 'POST':
            note = str(_d['json_obj']().get('note') or '').strip()[:2000]
            db.execute('UPDATE fire_watches SET cancel_requested_at=CURRENT_TIMESTAMP, '
                       'cancel_requested_by=%s, cancel_request_note=%s WHERE id=%s',
                       (session['user_id'], note, wid))
            code, title = 'FIRE_WATCH_CANCEL_REQUEST', 'Fire Watch Cancellation Requested'
            intro = f'{_who()} asked to cancel a fire watch.'
            blocks = [{'heading': 'Reason', 'text': note or '—'}]
            _bell_managers(db, w, 'Cancellation requested', _summary(w) + (f' · {note[:140]}' if note else ''))
            to = _manager_emails(db)
        else:
            if not w['cancel_requested_at']:
                return jsonify({'success': True, 'watch': _out(_load(db, wid), manager)})
            declined = manager and asker != session['user_id']
            db.execute('UPDATE fire_watches SET cancel_requested_at=NULL, cancel_requested_by=NULL, '
                       "cancel_request_note='' WHERE id=%s", (wid,))
            if declined:
                code, title = 'FIRE_WATCH_CANCEL_DECLINED', 'Fire Watch Will Go Ahead'
                intro = f'{_who()} did not cancel this fire watch. It stays on the schedule.'
                _bell_done(db, wid)
                _bell_user(db, w, asker, 'Cancellation declined', _summary(w))
                to = _user_email(db, asker)
            else:
                code, title, intro, to = 'FIRE_WATCH_CANCEL_WITHDRAWN', '', '', []
                _bell_managers(db, w, 'Cancellation request withdrawn', _summary(w))
        _d['log_audit_save'](db, code, 'fire_watch', wid, show_id=w['show_id'], before=before,
                             after=_d['snapshot_row'](db, 'fire_watches', wid))
        db.commit()
        new = _load(db, wid)
    finally:
        db.close()
    _log(f"{code} id={wid} show_id={w['show_id']}")
    _mail_later(to, w, title, intro, not declined, blocks)
    return jsonify({'success': True, 'watch': _out(new, manager)})


# ── the PDF form ──────────────────────────────────────────────────────────────

def form_sources(effects=None):
    """[(key, label)] a PDF template box can take its value from. The keys are
    stored in templates: never rename one."""
    out = [('fw:show_name', 'Show name'), ('fw:purpose', 'Purpose (house fire watch)'),
           ('fw:show_or_purpose', 'Show name, or the purpose of a house fire watch'),
           ('fw:room', 'Room / venue'), ('fw:watch_date', 'Date'), ('fw:end_date', 'End date'),
           ('fw:start', 'Start time'), ('fw:end', 'End time'), ('fw:blocks', 'Number of 4-hour parts (a part of one counts)'),
           ('fw:hours', 'Total hours'), ('fw:effect', 'Types of effect'), ('fw:notes', 'PM notes'),
           ('fw:requested_by', 'Requested by'), ('fw:requested_date', 'Request date'),
           ('fw:rate_type', 'Permit type'), ('fw:permit', 'Special effects permit fee'),
           ('fw:rate', 'Fire watch: first 4 hours'), ('fw:hour_rate', 'Fire watch: each hour after 4'),
           ('fw:extra_hours', 'Hours after the first 4'), ('fw:watch_cost', 'Fire watch cost without the permit'),
           ('fw:cost', 'Total cost'),
           ('fw:pm_name', 'PM name'), ('fw:pm_phone', 'PM phone'), ('fw:pm_email', 'PM e-mail'),
           ('fw:manager_name', 'Fire watch manager name')]
    for i in range(1, FORM_PARTS + 1):
        out += [(f'fw:block{i}_start', f'4-hour part {i} start'), (f'fw:block{i}_end', f'4-hour part {i} end')]
    out += [(f'fw:effect_is:{e}', f'Check box: effects include {e}')
            for e in (settings()['effects'] if effects is None else effects)]
    return out


def _us_date(d):
    d = _d['as_date'](d)
    return f'{d.month}/{d.day}/{d.year}' if d else ''


def _clock(dt):
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def _form_auto(db, w, fields):
    """{box name: value} each box takes from the watch or the show's advance."""
    day = _d['as_date'](w['watch_date'])
    hours = _hours(w)
    start, end = _span(day, w['start_time'], hours)
    parts = _parts(start, end)
    effects = {(w['effect'] or '').lower(), *(x.lower() for x in _effect_list(w['effect']))}
    pm = None
    if w['show_id'] is not None:
        r = _d['pm_contacts_for_show'](db, w['show_id'], [day.isoformat()])
        pm = (r.get('days') or {}).get(day.isoformat()) or r.get('show_pm')
    pm = pm or {}
    mgr = db.execute('SELECT display_name, username FROM users WHERE id=%s',
                     (w['sent_by'],)).fetchone() if w['sent_by'] else None
    src = {'show_name': w['show_name'] or '', 'purpose': w['purpose'] or '',
           'show_or_purpose': w['show_name'] or w['purpose'] or 'House fire watch',
           'room': w['venue'] or w['show_venue'] or '', 'watch_date': _us_date(day), 'end_date': _us_date(end),
           'start': _clock(start), 'end': _clock(end),
           'blocks': str(len(parts)), 'hours': str(hours), 'extra_hours': str(max(0, hours - BASE_HOURS)),
           'effect': w['effect'] or '', 'notes': w['notes'] or '',
           'requested_by': w['requested_by_name'] or '', 'requested_date': _us_date(w['created_at']),
           'rate_type': RATE_LABELS.get(w['rate_type'], ''), 'permit': _usd(w['permit_amount']),
           'rate': _usd(w['rate_amount'] if w['first_amount'] is None else w['first_amount']),
           'hour_rate': _usd(w['hour_amount']),
           'watch_cost': _usd(w['cost'] - w['permit_amount']) if _has_parts(w) else '',
           'cost': _usd(w['cost']), 'pm_name': pm.get('name') or '', 'pm_phone': pm.get('phone') or '',
           'pm_email': pm.get('email') or '',
           'manager_name': (mgr['display_name'] or mgr['username']) if mgr else _who()}
    for i, (a, b) in enumerate(parts, 1):
        src[f'block{i}_start'], src[f'block{i}_end'] = _clock(a), _clock(b)
    adv = _d['advance_values'](db, w['show_id'], fields) if w['show_id'] is not None else {}
    out = {}
    for f in fields:
        key = f.get('source_key') or ''
        if key.startswith('fw:effect_is:'):
            v = 'yes' if key[13:].lower() in effects else ''
        elif key.startswith('fw:'):
            v = src.get(key[3:], '')
        else:
            v = _d['mail_value'](adv.get(key)) if key else ''
        if not v and (f.get('type') or '') == 'today':
            v = date.today().isoformat()
        out[f['name']] = v
    return out


def unique_box_names(fields):
    """Values are kept by box name, so two boxes with one name print one value.
    Gives each later one a free name, in place. The builder could make such
    names before 3.112.0 (delete a box, then add one)."""
    boxes = [f for f in fields if isinstance(f, dict) and f.get('name')] if isinstance(fields, list) else []
    used, seen = {f['name'] for f in boxes}, set()
    for f in boxes:
        name, n = f['name'], 2
        if name in seen:
            while f'{name}_{n}' in used:
                n += 1
            f['name'] = f'{name}_{n}'
            used.add(f['name'])
        seen.add(f['name'])
    return fields


def _template(db, cfg):
    """(template row, its fields), or (None, []) when none is set."""
    t = db.execute(f"SELECT id, name, page_count, s3_key, content_sha256, {_d['template_blob_col']()} "
                   'FROM pdf_templates WHERE id=%s', (cfg['pdf_template_id'],)
                   ).fetchone() if cfg['pdf_template_id'] else None
    if not t:
        return None, []
    f = db.execute('SELECT fields_json FROM pdf_templates WHERE id=%s', (t['id'],)).fetchone()['fields_json']
    try:
        fields = [x for x in json.loads(f or '[]') if isinstance(x, dict) and x.get('name')]
    except (TypeError, ValueError):
        fields = []
    return t, unique_box_names(fields)


def _overrides(w):
    try:
        v = json.loads(w['form_values'] or '{}')
    except ValueError:
        v = {}
    return v if isinstance(v, dict) else {}


NO_TEMPLATE = ('No PDF form is set for fire watch. Open the Fire Watch settings and select one of the '
               'PDF form templates.')


_ISO_DATE = re.compile(r'^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$')


class _FormError(Exception):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


def _make_pdf(wid):
    """(watch row, PDF bytes). Uses its own connection, closed before the
    stamping. Raises _FormError with a message for the manager."""
    db = _d['get_db']()
    try:
        w = _load(db, wid)
        if not w:
            raise _FormError('Not found', 404)
        t, fields = _template(db, settings())
        if not t:
            raise _FormError(NO_TEMPLATE, 409)
        values = {**_form_auto(db, w, fields), **_overrides(w)}
        # Dates from the Advance Sheet and the date pickers are YYYY-MM-DD:
        # print them as the other dates of the form.
        values = {k: (_us_date(v) or v) if isinstance(v, str) and _ISO_DATE.match(v) else v for k, v in values.items()}
        raw = _d['template_bytes'](t)
    finally:
        db.close()
    if not raw:
        raise _FormError('The file of the PDF form is not available at this time. Try again, or upload the '
                         'form again in the PDF form templates.', 503)
    # A blank box prints blank: the stamper would put today's date in a
    # 'today' box that has no value.
    fields = [f for f in fields if values.get(f['name']) not in (None, '')]
    try:
        return w, _d['stamp_pdf'](raw, fields, values, {})
    except _d['stamp_missing'] as e:
        raise _FormError(str(e), 503)
    except db_adapter.DatabaseUnavailable:
        raise
    except Exception as e:
        _d['syslog_logger'].error(f'FIRE_WATCH_PDF_FAILED id={wid} error={type(e).__name__}')
        raise _FormError('The system cannot fill this PDF form. Examine the form in the PDF form templates.', 500)


def _pdf_name(w):
    return secure_filename(f"Fire_Watch_{w['show_name'] or w['purpose'] or 'House'}_"
                           f"{_d['as_date'](w['watch_date']).isoformat()}_{w['id']}.pdf")


def form_view(wid):
    """GET: every box with its automatic value and the one that prints. PUT
    {values: {box: text | null}}: null = back to the automatic value."""
    db = _d['get_db']()
    try:
        cfg = settings()
        if request.method == 'PUT':
            w = _lock(db, wid)
        else:
            w = _load(db, wid)
        if not w:
            return jsonify({'error': 'Not found'}), 404
        t, fields = _template(db, cfg)
        over = _overrides(w)
        if request.method == 'PUT':
            if not t:
                return jsonify({'error': NO_TEMPLATE, 'no_template': True}), 409
            vals = _d['json_obj']().get('values')
            if _sending(w):
                return jsonify({'error': SENDING_NOW}), 409
            names = {f['name'] for f in fields}
            if not isinstance(vals, dict) or not set(vals) <= names:
                return jsonify({'error': 'The form changed after you opened it. Load the page again.'}), 409
            for k, v in vals.items():
                if v is None:
                    over.pop(k, None)
                elif isinstance(v, dict):          # a signature: {text, font}
                    over[k] = {'text': str(v.get('text') or '')[:200], 'font': str(v.get('font') or '')[:40]}
                else:
                    over[k] = ('yes' if v else '') if isinstance(v, bool) else str(v)[:4000]
            before = _d['snapshot_row'](db, 'fire_watches', wid)
            db.execute('UPDATE fire_watches SET form_values=%s, updated_by=%s, '
                       'updated_at=CURRENT_TIMESTAMP WHERE id=%s',
                       (json.dumps(over), session['user_id'], wid))
            _d['log_audit_save'](db, 'FIRE_WATCH_FORM', 'fire_watch', wid, show_id=w['show_id'],
                                 before=before, after=_d['snapshot_row'](db, 'fire_watches', wid))
            db.commit()
            _log(f'FIRE_WATCH_FORM id={wid} boxes={len(vals)}')
        auto = _form_auto(db, w, fields)
    finally:
        db.close()
    labels = dict(form_sources(cfg['effects']))
    return jsonify({
        'template': {'id': t['id'], 'name': t['name'], 'page_count': t['page_count']} if t else None,
        # Only admins and content admins can open the builder (its route's rule).
        'can_build': session.get('user_role') == 'admin' or bool(session.get('is_content_admin')),
        'message': None if t else NO_TEMPLATE,
        'recipients': cfg['recipients'], 'email_text': cfg['email_text'], 'auto_email': cfg['auto_email'],
        'fields': [{'name': f['name'], 'label': f.get('label') or f['name'], 'type': f.get('type') or 'text',
                    'page': f.get('page', 0), 'source_key': f.get('source_key') or '',
                    'source_label': labels.get(f.get('source_key') or '', f.get('source_key') or ''),
                    'auto': auto[f['name']], 'overridden': f['name'] in over,
                    'value': over.get(f['name'], auto[f['name']])} for f in fields]})


def form_pdf(wid):
    try:
        w, pdf = _make_pdf(wid)
    except _FormError as e:
        return jsonify({'error': str(e)}), e.code
    resp = make_response(pdf)
    resp.headers['Content-Type'] = 'application/pdf'
    how = 'attachment' if request.args.get('download') else 'inline'
    resp.headers['Content-Disposition'] = f'{how}; filename="{_pdf_name(w)}"'
    return resp


# ── send ──────────────────────────────────────────────────────────────────────

def _send(wid, resend=False, message=None):
    """E-mail the filled form, then mark the watch Sent. See SENDING above."""
    cfg = settings()
    to = cfg['recipients']

    def fail(msg, code, **extra):
        db = _d['get_db']()
        try:
            w = _load(db, wid)
        finally:
            db.close()
        return jsonify({'error': msg, 'watch': _out(w, True) if w else None, **extra}), code
    db = _d['get_db']()
    try:
        w = _load(db, wid)
    finally:
        db.close()
    if not w:
        return jsonify({'error': 'Not found'}), 404
    if w['show_is_test']:                    # a test show sends no e-mail (3.106.2)
        return fail(_d['test_show_no_email'], 409)
    if not to:
        return fail('There is no address for the fire watch form. Add an address in the Fire Watch settings, '
                    'or download the form and send it yourself.', 409, no_recipients=True)
    if not cfg['pdf_template_id']:
        return fail(NO_TEMPLATE, 409, no_template=True)
    db = _d['get_db']()
    try:
        claim = db.execute(f"""
            UPDATE fire_watches SET email_state='sending', email_state_at=CURRENT_TIMESTAMP
             WHERE id=%s AND status <> 'cancelled'
               AND (email_state IN ('', 'failed')
                    OR (%s AND (email_state <> 'sending'
                        OR email_state_at < NOW() - INTERVAL '{STUCK_SEND_MIN} minutes')))
            RETURNING email_state_at""", (wid, bool(resend))).fetchone()
        db.commit()
        if not claim:
            w = _load(db, wid)
            if not w:
                return jsonify({'error': 'Not found'}), 404
            o = _out(w, True)
            if w['status'] == 'cancelled':
                return jsonify({'error': 'This fire watch is cancelled.', 'watch': o}), 409
            msg = {'sending': 'The system sends this form at this time. Wait, then load the page again.',
                   'uncertain': 'The mail server did not confirm the last send. Speak to the recipient before you '
                                'send the form again.'}.get(
                o['email_state'], 'The form was sent before. Do you want to send it again?')
            return jsonify({'error': msg, 'watch': o,
                            'needs_resend': o['email_state'] != 'sending'}), 409
    finally:
        db.close()

    ok, uncertain, err, code = False, False, '', 502
    outcome = {}
    try:
        w, pdf = _make_pdf(wid)
        text, html = _d['mail'](f'Fire watch — {_title_of(w)}', eyebrow='Fire watch',
                                intro=(message if message is not None else cfg['email_text']) or '',
                                facts=_facts(w), note='The filled form is attached.')
        ok, detail = _d['send_email'](
            subject=f"Fire watch — {_title_of(w)} — {_d['mail_date'](w['watch_date'])}", recipients=to,
            body_text=text, body_html=html,
            attachments=[{'filename': _pdf_name(w), 'data': pdf, 'mimetype': 'application/pdf'}],
            error_context={'purpose': 'fire_watch_form', 'show_id': w['show_id'],
                           'triggered_by': session.get('user_id'), 'outcome': outcome})
        uncertain = not ok and bool(outcome.get('uncertain'))
        if not ok:
            err = ('The mail server did not confirm the e-mail. It is possible that it was sent. Speak to the '
                   'recipient before you send it again.' if uncertain else
                   f'The e-mail was not sent. The watch did not change to Sent. Cause: {detail}')
    except _FormError as e:
        err, code = str(e), e.code
    except Exception as e:
        _d['syslog_logger'].error(f'FIRE_WATCH_SEND_FAILED id={wid} error={type(e).__name__}')
        err, code = 'The e-mail was not sent. The watch did not change to Sent. Try again.', 500

    db = _d['get_db']()
    try:
        cur = _lock(db, wid)
        if not cur or cur['email_state_at'] != claim['email_state_at']:
            db.rollback()
            return jsonify({'error': 'This fire watch changed while the system sent the form. '
                                     'Load the page again.'}), 409
        title, mail_to = None, []
        if ok:
            vals = {'email_state': 'sent', 'emailed_by': session['user_id'], 'emailed_to': ', '.join(to)}
            db.execute('UPDATE fire_watches SET emailed_at=CURRENT_TIMESTAMP, '
                       'email_state_at=CURRENT_TIMESTAMP WHERE id=%s', (wid,))
            status = 'sent' if cur['status'] in ('requested', 'seen') else cur['status']
            _write(db, cur, vals, status)
            if status != cur['status']:
                _bell_done(db, wid)
                title, mail_to = _tell_requester(db, dict(cur, status=status), status)
        else:
            # An earlier good send still counts: only the resend failed.
            state = 'uncertain' if uncertain else 'sent' if cur['emailed_at'] else 'failed'
            db.execute('UPDATE fire_watches SET email_state=%s, email_state_at=CURRENT_TIMESTAMP '
                       'WHERE id=%s', (state, wid))
            _d['log_audit'](db, 'FIRE_WATCH_EMAIL_FAILED', 'fire_watch', wid, show_id=cur['show_id'],
                            detail=f'email_state={state}')
        db.commit()
        w = _load(db, wid)
    finally:
        db.close()
    _log(f"FIRE_WATCH_EMAIL id={wid} show_id={w['show_id']} result="
         f"{'sent' if ok else 'uncertain' if uncertain else 'failed'} recipients={len(to)} resend={int(bool(resend))}")
    if not ok:
        return jsonify({'error': err, 'watch': _out(w, True), 'uncertain': uncertain}), code
    if title:
        _mail_later(mail_to, w, title, _STATUS_INTRO['sent'], False)
    return jsonify({'success': True, 'emailed': True, 'emailed_to': to, 'watch': _out(w, True)})


def send_route(wid):
    d = _d['json_obj']()
    msg = d.get('message')
    return _send(wid, resend=d.get('resend') is True,
                 message=str(msg)[:4000] if msg is not None else None)


# ── the manager's list ────────────────────────────────────────────────────────

def list_all():
    status = request.args.get('status', 'open')
    where, params = ['COALESCE(s.is_tentative, 0) < 2'], []
    if status == 'open':
        where.append('w.status = ANY(%s)')
        params.append(list(OPEN_STATUSES))
    elif status in STATUSES:
        where.append('w.status = %s')
        params.append(status)
    q = request.args.get('q', '').strip()[:100]
    if q:
        like = like_pattern(q)
        cols = ('s.name', 'w.purpose', 'w.venue', 'w.effect', 'w.notes', 'w.manager_notes',
                'w.requested_by_name')
        where.append('(' + ' OR '.join(f'{c} ILIKE %s' for c in cols) + ')')
        params += [like] * len(cols)
    done = status in ('completed', 'cancelled', 'all')
    cfg = settings()
    db = _d['get_db']()
    try:
        rows = db.execute(
            _SELECT_TZ + (' WHERE ' + ' AND '.join(where) if where else '')
            + f" ORDER BY w.watch_date {'DESC' if done else ''}, w.start_time, w.id LIMIT 1000",
            tuple(params)).fetchall()
        counts = {r['status']: r['n'] for r in db.execute(
            'SELECT w.status, COUNT(*) AS n FROM fire_watches w LEFT JOIN shows s ON s.id = w.show_id '
            'WHERE COALESCE(s.is_tentative, 0) < 2 GROUP BY w.status').fetchall()}
        venues = _d['venues'](db)
        t = db.execute('SELECT name FROM pdf_templates WHERE id=%s', (cfg['pdf_template_id'],)
                       ).fetchone() if cfg['pdf_template_id'] else None
    finally:
        db.close()
    return jsonify({
        'watches': [_out(r, True) for r in rows], 'counts': counts,
        'statuses': [{'key': k, 'label': STATUS_LABELS[k]} for k in STATUSES],
        'effects': cfg['effects'], 'effect_sep': EFFECT_SEP, 'venues': venues, 'rates': _rates_out(cfg),
        'auto_email': cfg['auto_email'], 'recipients': cfg['recipients'],
        'template_name': t['name'] if t else None})


def house_create():
    cfg = settings()
    vals, err = _clean(_d['json_obj'](), _REQUEST_FIELDS + _MANAGER_FIELDS, cfg)
    err = err or _missing(vals)
    if not err and not vals.get('venue'):
        err = 'Select the room.'
    if err:
        return jsonify({'error': err}), 400
    vals.pop('bill_on_invoice', None)              # there is no show to bill
    vals['notice_date'] = date.today()
    typed = vals.pop('cost', None)
    override = vals.pop('cost_override', typed is not None)
    vals.update(_price(vals, None, cfg))
    if override:
        vals.update(cost=typed, cost_override=1)
    db = _d['get_db']()
    try:
        wid = _insert(db, vals, None)
        db.commit()
        w = _load(db, wid)
    finally:
        db.close()
    _log(f'FIRE_WATCH_ADD id={wid} show_id=None house=1')
    return jsonify({'success': True, 'watch': _out(w, True)}), 201


def pending(db):
    """What waits for the fire watch manager: new requests and open
    cancellation requests. One aggregate (the nav badge polls it)."""
    r = db.execute("""
        SELECT COUNT(*) FILTER (WHERE w.status = 'requested') AS requested,
               COUNT(*) FILTER (WHERE w.cancel_requested_at IS NOT NULL) AS cancels,
               COUNT(*) FILTER (WHERE w.watch_date <= CURRENT_DATE + %s) AS urgent, COUNT(*) AS pending
          FROM fire_watches w LEFT JOIN shows s ON s.id = w.show_id
         WHERE (w.show_id IS NULL OR COALESCE(s.status, 'active') = 'active')
           AND (w.status = 'requested'
                OR (w.cancel_requested_at IS NOT NULL AND w.status = ANY(%s)))
        """, (URGENT_DAYS, list(OPEN_STATUSES))).fetchone()
    return {'pending': r['pending'], 'requested': r['requested'], 'cancel_requests': r['cancels'],
            'urgent': r['urgent'], 'urgent_days': URGENT_DAYS}


def pending_count():
    db = _d['get_db']()
    try:
        return jsonify(pending(db))
    finally:
        db.close()


# ── settings routes ───────────────────────────────────────────────────────────

def settings_view():
    if request.method == 'POST':
        body, vals = _d['json_obj'](), {}

        def bad(msg):
            return jsonify({'error': msg}), 400
        for k, hi, label in (('cutoff_days', CUTOFF_MAX, 'The notice'),
                             ('complete_days', COMPLETE_DAYS_MAX, 'The days')):
            if k in body:
                n = None if isinstance(body[k], bool) else _int_in(body[k], 0, hi, None)
                if n is None:
                    return bad(f'{label} must be a number of full days from 0 to {hi}.')
                vals[k] = str(n)
        for k in RATE_KEYS:
            if k in body:
                try:
                    m = _money(body[k])
                except ValueError:
                    return bad('A rate must be a number, zero or more. Leave the box empty if the rate is not known.')
                vals[k] = '' if m is None else f'{m:.2f}'
        if 'effects' in body:
            if not isinstance(body['effects'], list):
                return bad('The list of effects is not correct.')
            seen = {}
            for e in body['effects']:
                e = ' '.join(str(e or '').split())
                if EFFECT_SEP.strip() in e.split():
                    return bad('The name of an effect cannot have a separate "+".')
                if len(e) > 80:
                    return bad('The name of an effect can have a maximum of 80 characters.')
                if e:
                    seen.setdefault(e.lower(), e)
            if not 1 <= len(seen) <= 50:
                return bad('Give a minimum of one and a maximum of 50 effects.')
            vals['effects'] = json.dumps(list(seen.values()))
        if 'recipients' in body:
            good, wrong = _d['parse_extra'](str(body['recipients'] or ''))
            if wrong:
                return bad('These addresses are not correct: ' + ', '.join(wrong[:5]))
            if len(good) > MAX_RECIPIENTS:
                return bad(f'You can give a maximum of {MAX_RECIPIENTS} addresses.')
            vals['recipients'] = ', '.join(good)
        if 'email_text' in body:
            vals['email_text'] = str(body['email_text'] or '').strip()[:4000]
        if 'complete_mode' in body:
            if body['complete_mode'] not in ('manual', 'auto'):
                return bad('Select Manual or Automatic.')
            vals['complete_mode'] = body['complete_mode']
        if 'auto_email' in body:
            vals['auto_email'] = '1' if body['auto_email'] is True else '0'
        db = _d['get_db']()
        try:
            if 'pdf_template_id' in body:
                tid = _int_in(body['pdf_template_id'], 1, 2**31 - 1, None)
                if body['pdf_template_id'] not in (None, '') and not (tid and db.execute(
                        'SELECT 1 FROM pdf_templates WHERE id=%s FOR SHARE', (tid,)).fetchone()):
                    return bad('Select a PDF form from the list.')
                vals['pdf_template_id'] = str(tid or '')
            now = settings()
            if vals.get('auto_email') == '1' and not (
                    vals.get('pdf_template_id', now['pdf_template_id'])
                    and vals.get('recipients', now['recipients'])):
                return bad('To send the form automatically, select a PDF form and give an address first.')
            keys = [PREFIX + k for k in DEFAULTS]
            before = _d['settings_values'](db, keys)
            for k, v in vals.items():
                _d['put_app_setting'](db, PREFIX + k, v)
            _d['audit_settings_save'](db, before, detail='Fire watch settings',
                                      defaults={PREFIX + k: v for k, v in DEFAULTS.items()})
            db.commit()
        finally:
            db.close()
        _log(f"FIRE_WATCH_SETTINGS keys={','.join(sorted(vals)) or '-'}")
    cfg = settings()
    days = _int_in(request.args.get('complete_days'), 0, COMPLETE_DAYS_MAX, cfg['complete_days'])
    db = _d['get_db']()
    try:
        templates = [dict(r) for r in db.execute(
            'SELECT id, name FROM pdf_templates ORDER BY name').fetchall()]
        due = len(_due(db, days))
    finally:
        db.close()
    return jsonify({'success': True, 'settings': dict(cfg, recipients=', '.join(cfg['recipients'])),
                    'templates': templates, 'due': due,
                    'limits': {'cutoff_days': CUTOFF_MAX, 'complete_days': COMPLETE_DAYS_MAX,
                               'recipients': MAX_RECIPIENTS}})


# ── auto-complete ─────────────────────────────────────────────────────────────

# As for piano tunings: the show's last day, or the watch's own end when that
# is later; a house watch uses its end.
_END_SQL = "(w.watch_date + COALESCE(NULLIF(w.start_time, ''), '00:00')::time + COALESCE(w.hours, w.blocks * 4) * INTERVAL '1 hour')"
_DONE_SQL = f"""GREATEST({_END_SQL}::date,
    (SELECT MAX(p.perf_date) FROM show_performances p WHERE p.show_id = w.show_id),
    s.load_out_date, s.show_date)"""


def _due(db, days, today=None):
    """Ids of the SENT watches auto-complete would finish now. A watch that was
    never sent never completes by itself."""
    today = today or date.today()
    return [r['id'] for r in db.execute(f"""
        SELECT w.id FROM fire_watches w LEFT JOIN shows s ON s.id = w.show_id
         WHERE w.status = 'sent'
           AND (w.show_id IS NULL OR ({_d['show_real_sql']} AND COALESCE(s.is_cancelled, 0) = 0
                                      AND COALESCE(s.is_test, 0) = 0))
           AND {_DONE_SQL} <= %s AND {_END_SQL} <= LOCALTIMESTAMP
         ORDER BY w.id""", (today - timedelta(days=days),)).fetchall()]


def run_auto_complete():
    """Scheduler job (hourly, leader-gated). Each watch is claimed with a
    conditional UPDATE. No e-mail and no bell: bookkeeping."""
    if not _d['am_i_leader']() or not _d['module_enabled'](MODULE_KEY):
        return
    cfg = settings()
    if cfg['complete_mode'] != 'auto':
        return
    try:
        db = _d['get_db']()
    except db_adapter.DatabaseUnavailable as e:
        _d['syslog_logger'].error(f'FIRE_WATCH_AUTO_COMPLETE_SKIPPED reason=db_unavailable error={e}')
        return
    done = []
    try:
        for wid in _due(db, cfg['complete_days']):
            before = _d['snapshot_row'](db, 'fire_watches', wid)
            row = db.execute(
                "UPDATE fire_watches SET status='completed', completed_at=CURRENT_TIMESTAMP, "
                "updated_at=CURRENT_TIMESTAMP WHERE id=%s AND status='sent' RETURNING show_id",
                (wid,)).fetchone()
            if not row:
                continue
            _d['log_audit_save'](db, 'FIRE_WATCH_EDIT', 'fire_watch', wid, show_id=row['show_id'],
                                 before=before, after=_d['snapshot_row'](db, 'fire_watches', wid),
                                 detail='status=sent->completed auto_complete=1')
            _bell_done(db, wid)
            db.commit()
            done.append(wid)
            _d['syslog_logger'].info(f"FIRE_WATCH_AUTO_COMPLETE id={wid} show_id={row['show_id']}")
    except db_adapter.DatabaseUnavailable as e:
        _d['syslog_logger'].error(f'FIRE_WATCH_AUTO_COMPLETE_SKIPPED reason=db_unavailable error={e}')
    finally:
        db.close()
    return done


# ── the daily security rundown ────────────────────────────────────────────────

def rundown_days(db, day, days=7):
    """[(date, [line, …])] for the watches from `day` through the next days,
    show and house. One that started the day before and is still on counts
    under its own date. Read-only."""
    rows = db.execute(f"""
        SELECT w.*, s.name AS show_name FROM fire_watches w LEFT JOIN shows s ON s.id = w.show_id
         WHERE w.status <> 'cancelled' AND w.watch_date < %s AND {_END_SQL} > %s
           AND (w.show_id IS NULL OR (s.status = 'active' AND {_d['show_real_sql']}
                AND COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0))
         ORDER BY w.watch_date, w.start_time, w.id""",
                      (day + timedelta(days=days), datetime.combine(day, datetime.min.time()))).fetchall()
    out = {}
    for w in rows:
        what = w['show_name'] or ('House fire watch' + (f": {w['purpose']}" if w['purpose'] else ''))
        line = ' · '.join(x for x in (_times_text(w), w['venue'] or 'Room not entered',
                                      w['effect'] or '', what) if x)
        if w['status'] in ('requested', 'seen'):
            line += ' (Requested)'
        out.setdefault(_d['as_date'](w['watch_date']), []).append(line)
    return sorted(out.items())


# ── wiring ────────────────────────────────────────────────────────────────────

def register(app, **deps):
    _d.update(deps)
    for rule, fn, methods, guard in (
            ('/shows/<int:show_id>/fire-watches', show_list, ['GET'], _on),
            ('/shows/<int:show_id>/fire-watches', show_create, ['POST'], _on),
            ('/fire-watches/<int:wid>', watch_get, ['GET'], _on),
            ('/fire-watches/<int:wid>', watch_update, ['PUT'], _on),
            ('/fire-watches/<int:wid>/cancel-request', cancel_request, ['POST', 'DELETE'], _on),
            ('/fire-watches/<int:wid>/form', form_view, ['GET', 'PUT'], _managers_only),
            ('/fire-watches/<int:wid>/form.pdf', form_pdf, ['GET'], _managers_only),
            ('/fire-watches/<int:wid>/send', send_route, ['POST'], _managers_only),
            ('/api/fire-watches', list_all, ['GET'], _managers_only),
            ('/api/fire-watches', house_create, ['POST'], _managers_only),
            ('/api/fire-watches/pending-count', pending_count, ['GET'], _managers_only),
            ('/api/fire-watches/settings', settings_view, ['GET', 'POST'], _managers_only)):
        app.add_url_rule(rule, 'fire_watch_' + fn.__name__, guard(fn), methods=methods)
