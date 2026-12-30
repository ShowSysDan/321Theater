"""
Fire Watch — the special effects permit of a show and its fire guard times (module `fire_watch`).

A PM requests a watch on the show page (Advance tab, the `fire_watch` form
field); the fire watch manager (admins + users.is_fire_watch_manager) works the
list on /external-services, fills the PDF form and sends it. A show has ONE
watch = one form + one permit, with a list of TIMES (when the guard is there);
a HOUSE watch (show_id NULL) is one the manager adds with no show.

Rules this file keeps:
  * Never imports app.py: ONE register(app, **deps) call. Never gates on is_app_*.
  * One person, always. TIMES = the `times` column: one "YYYY-MM-DD HH:MM-HH:MM"
    a line, in order, never overlapping; an end at or before the start is on the
    next day (max. 24 h). Read them ONLY with _times() (rows from before 3.113.0
    have '' there and one time in watch_date / start_time / hours / blocks).
    watch_date + start_time = the first time, last_end = the end of the last:
    kept by _time_cols() for sorting and SQL.
  * ONE OPEN WATCH A SHOW (_other_open, under the show's row lock: create and
    reopen). Shows with more (before 3.113.0, a show merge) keep them.
  * COST = permit + times. Permit: days = first date - notice_date; days <=
    fire_watch_cutoff_days -> 'short', else 'standard'. Each day keeps the day
    it was requested (`notices`; a day that a PM adds = today, a day that the
    manager adds = the notice_date then); notice_date = that of the first date.
    The times cost by the setting `price_mode` (3.116.0): 'block' = first_amount
    for each BASE_HOURS block, a part counts as a full block; 'hour' =
    first_amount for the first BASE_HOURS (the minimum), then hour_amount for
    each hour more, a part counts as a full hour. Each time counts by itself.
    The mode and the amounts are SNAPSHOTS on the row (_mode): a settings change
    never reprices a watch — only an edit that changes the permit type (the
    permit), or the manager's `reprice` (all), reads the settings again.
  * Rows from before 3.111.0 have no amounts but rate_amount: they keep their
    cost until an edit of the times, or `reprice`, calculates it by the rule above.
  * A show watch that is not cancelled owns ONE schedule row for each time
    (schedule_rows.fire_watch_id): written only by app.py's
    _sync_managed_schedule_rows from schedule_rows() below, from the moment it
    is requested. With a cost it owns ONE show_external_rentals line
    (sync_charge), billed only with bill_on_invoice (app.py _ER_BILLED_SQL).
    A house watch has neither.
  * SUGGESTIONS (_plan) only offer: nothing is booked without a click.
  * The SCHEDULE for the fire inspectors (pdf/fire_watch_schedule_pdf.html) is
    the last page(s) of the form. Only a ONE-DAY watch goes out without it, and
    only when the boxes of the form print its date and all its times
    (_times_on_form, 3.116.0).
  * SENDING: the e-mail is claimed (email_state 'sending') and committed before
    anything is mailed, so two clicks / workers can't send twice; a repeat
    needs `resend`. No connection is held while the PDF is made or mailed. Only
    a send that worked moves the watch to Sent. While one runs, edits are
    refused (_sending), so the watch and the form that went out agree.
    Always through app.py's _send_email (TEST_MODE gate).
  * FILED (3.116.0): the form that went out is one of the show's files
    (_file_form): after a good send, or when the manager marks the watch Sent
    or Completed by hand. A later one archives the one before
    (attachment_id), and so does a cancellation. It runs after the commit: a failure never undoes Sent.
  * manager_notes, form values and e-mail details go to managers only (the
    filed form shows its boxes to all who can open the show, as paperwork does).
Syslog: FIRE_WATCH_* (ids and codes only).
"""

import json
import math
import re
import threading
from datetime import date, datetime, timedelta
from functools import wraps

from flask import abort, jsonify, make_response, render_template, request, session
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
MAX_TIMES = 300              # times in one watch
FORM_PARTS = 12              # times a PDF form can name (fw:block<n>_*)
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
PRICE_MODES = ('block', 'hour')  # full 4-hour blocks | the first 4 hours, then by the hour
DEFAULTS = {'cutoff_days': '14', 'permit_short': '300.00', 'permit_standard': '150.00',
            'rate_first': '292.00', 'rate_hour': '73.00', 'price_mode': 'block',
            'effects': json.dumps(DEFAULT_EFFECTS), 'pdf_template_id': '', 'recipients': '',
            'email_text': 'The fire watch form is attached.', 'auto_email': '0',
            'complete_mode': 'manual', 'complete_days': '1',
            'lead_min': '30', 'after_min': '30', 'show_min': '150'}
MINUTE_LIMITS = {'lead_min': (0, 480), 'after_min': (0, 480), 'show_min': (15, 720)}

_REQUEST_FIELDS = ('times', 'effect', 'notes', 'venue')
_MANAGER_FIELDS = ('purpose', 'cost', 'cost_override', 'bill_on_invoice', 'manager_notes')
_MANAGER_KEYS = _MANAGER_FIELDS + ('reprice', 'no_email', 'resend')
# What the PDF form says: a change after it was mailed means the form is old.
_FORM_FIELDS = ('times', 'effect', 'notes', 'venue', 'purpose')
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
    mode, pmode = _get('complete_mode'), _get('price_mode')
    return {'cutoff_days': _int_in(_get('cutoff_days'), 0, CUTOFF_MAX, 14),
            **{k: _money_or_none(_get(k)) for k in RATE_KEYS},
            'price_mode': pmode if pmode in PRICE_MODES else DEFAULTS['price_mode'],
            'effects': _effects(_get('effects')),
            'pdf_template_id': _int_in(_get('pdf_template_id'), 1, 2**31 - 1, None),
            'recipients': _d['parse_extra'](_get('recipients'))[0],
            'email_text': _get('email_text'),
            'auto_email': _get('auto_email') == '1',
            'complete_mode': mode if mode in ('manual', 'auto') else 'manual',
            'complete_days': _int_in(_get('complete_days'), 0, COMPLETE_DAYS_MAX, 1),
            **{k: _int_in(_get(k), lo, hi, int(DEFAULTS[k])) for k, (lo, hi) in MINUTE_LIMITS.items()}}


# ── times, rate, cost ─────────────────────────────────────────────────────────

def _start_minutes(hhmm):
    m = re.fullmatch(r'(\d{2}):(\d{2})', hhmm or '')
    return int(m[1]) * 60 + int(m[2]) if m else 0


_TIME_LINE = re.compile(r'(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})-(\d{2}:\d{2})')


def _time(day, start, end):
    """(start, end) datetimes; an end at or before the start is the next day."""
    t0 = datetime.combine(day, datetime.min.time())
    a, b = _start_minutes(start), _start_minutes(end)
    return t0 + timedelta(minutes=a), t0 + timedelta(minutes=b if b > a else b + 1440)


def _times(w):
    """[(start, end), …] of a stored watch, in order."""
    out = [_time(date.fromisoformat(m[1]), m[2], m[3]) for m in _TIME_LINE.finditer(w['times'] or '')]
    # A restore from a backup made before 3.113.0 brings back only the old columns.
    if out and w['hours'] is None and out[0][0].date() == _d['as_date'](w['watch_date']):
        return out
    out = []
    # Before 3.113.0: one start and a length (blocks = 4 hours, before 3.111.0).
    start = datetime.combine(_d['as_date'](w['watch_date']), datetime.min.time()) \
        + timedelta(minutes=_start_minutes(w['start_time']))
    end = start + timedelta(hours=int(w['hours'] or (w['blocks'] or 1) * BASE_HOURS))
    day = timedelta(days=1)
    while start < end:
        out.append((start, min(start + day, end)))
        start += day
    return out


def _times_store(times):
    return '\n'.join(f'{a:%Y-%m-%d %H:%M}-{b:%H:%M}' for a, b in times)


def _time_cols(times):
    return {'times': _times_store(times), 'watch_date': times[0][0].date(),
            'start_time': f'{times[0][0]:%H:%M}', 'last_end': times[-1][1], 'hours': None}


def _notices(w):
    """{day: the day it was requested}. A day that is not listed: notice_date."""
    base = _d['as_date'](w['notice_date']) or date.today()
    try:
        kept = {date.fromisoformat(k): date.fromisoformat(v) for k, v in json.loads(w['notices'] or '{}').items()}
    except (ValueError, AttributeError, TypeError):
        kept = {}
    return {a.date(): kept.get(a.date(), base) for a, _ in _times(w)}


def _total_hours(times):
    h = round(sum((b - a).total_seconds() for a, b in times) / 3600, 2)
    return int(h) if h == int(h) else h


def _extra_hours(times):
    """Hours that cost more than the minimum: each time by itself, a part of an hour counts."""
    return sum(max(0, math.ceil((b - a).total_seconds() / 3600) - BASE_HOURS) for a, b in times)


def _blocks(times):
    """4-hour blocks to pay: each time by itself, a part of a block counts."""
    return sum(math.ceil((b - a).total_seconds() / 3600 / BASE_HOURS) for a, b in times)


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


def _mode(w):
    """How the times of a stored watch are priced ('' = before 3.116.0, by the
    hour). A block price never has an hour_amount: a restore from an older
    backup brings that back, but not the mode."""
    return 'block' if w['price_mode'] == 'block' and w['hour_amount'] is None else 'hour'


def _watch_cost(mode, first, hour, times):
    """The times without the permit; None when an amount they need is not set."""
    if mode == 'block':
        return None if first is None else round(_blocks(times) * float(first), 2)
    more = _extra_hours(times)
    if first is None or (more and hour is None):
        return None
    return round(len(times) * float(first) + more * float(hour or 0), 2)


def _price(times, notice, cur, cfg, fresh=False):
    """The price columns of a watch. The stored amounts stay (the permit while
    its type is the same): settings changes never reprice, unless `fresh`."""
    rt = _rate_type(times[0][0].date(), notice, cfg['cutoff_days'])

    def kept(col, key, same=True):
        old = cur[col] if cur and not fresh and same else None
        return cfg[key] if old is None else float(old)
    permit = kept('permit_amount', 'permit_' + rt, bool(cur) and cur['rate_type'] == rt)
    # The mode goes with the amount: a row with no amount takes the setting's.
    mode = _mode(cur) if cur and not fresh and cur['first_amount'] is not None else cfg['price_mode']
    first = kept('first_amount', 'rate_first')
    hour = None if mode == 'block' else kept('hour_amount', 'rate_hour')
    watch = _watch_cost(mode, first, hour, times)
    return {'rate_type': rt, 'rate_amount': None, 'price_mode': mode, 'permit_amount': permit, 'first_amount': first,
            'hour_amount': hour, 'cost': None if permit is None or watch is None else round(permit + watch, 2)}


def _has_parts(w):
    """The cost is permit + watch as calculated (not typed, not an old block price)."""
    return not w['cost_override'] and w['cost'] is not None and w['permit_amount'] is not None


def _effect_list(text):
    return [x.strip() for x in (text or '').split(EFFECT_SEP) if x.strip()]


def _other_open(db, show_id, but=0):
    """The show has a different open watch. The caller holds the show's row lock."""
    return bool(db.execute('SELECT 1 FROM fire_watches WHERE show_id=%s AND id<>%s AND status = ANY(%s) LIMIT 1',
                           (show_id, but, list(OPEN_STATUSES))).fetchone())


ONE_PER_SHOW = ('This show has a fire watch. Each show has one form and one permit. Open that fire watch and '
                'add the times to it.')


# ── what the show carries: schedule row + charge line ─────────────────────────

def schedule_rows(db, show_id):
    """The schedule rows this module wants on the show, for app.py's
    _sync_managed_schedule_rows: (owner column, id, date, start, end,
    description, notes)."""
    out = []
    for w in db.execute(
            "SELECT id, times, watch_date, start_time, hours, blocks, effect, status FROM fire_watches "
            "WHERE show_id = %s AND status <> 'cancelled' ORDER BY watch_date, start_time, id",
            (show_id,)).fetchall():
        notes = ' · '.join(x for x in (
            (w['effect'] or '').strip(),
            'Requested' if w['status'] in ('requested', 'seen') else '') if x)
        for a, b in _times(w):
            out.append(('fire_watch_id', w['id'], a.date(), f'{a:%H:%M}', _sched_time(b, a.date()),
                        'Fire Watch', notes))
    return out


def _usd(v):
    return f'${float(v):,.2f}' if v is not None else ''


def _span_text(a, b):
    return f'{a:%H:%M}–{b:%H:%M}' + (' (next day)' if b.date() > a.date() else '')


def _n(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _times_text(w):
    """'19:00–23:00', or '9 times on 4 days, 38 hours'."""
    t = _times(w)
    if len(t) == 1:
        return _span_text(*t[0])
    return (f"{_n(len(t), 'time')} on {_n(len({a.date() for a, _ in t}), 'day')}, "
            f"{_n(_total_hours(t), 'hour')}")


def _dates_text(w):
    t = _times(w)
    a, b = t[0][0].date(), t[-1][0].date()
    return _d['mail_date'](a) + (f" – {_d['mail_date'](b)}" if b != a else '')


def _iso_range(w):
    t = _times(w)
    a, b = t[0][0].date().isoformat(), t[-1][0].date().isoformat()
    return a if a == b else f'{a} to {b}'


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
        + f" ({_iso_range(w)}, {_times_text(w)})"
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


# ── suggestions ───────────────────────────────────────────────────────────────

# Words that name an effect, in form answers, gear names and schedule rows. Each
# is matched to the first effect of the Settings list that has the same word.
_EFFECT_WORDS = [re.compile(rf'\b(?:{x})\b', re.I) for x in (
    r'haz(?:e|er|ers|ing)', r'fog(?:ger|gers)?', r'pyro\w*', r'flames?(?![- ]*(?:retard|proof|resist|treat|cert|test|spread))',
    r'candles?', r'lasers?(?![- ]*(?:project|print|point|phosphor|level|measur))', r'dry ice', r'cryo\w*|co2', r'confetti')]
_NOT = re.compile(r"\b(?:no|not|none|without|never|neither|cannot|\w+n['’]t)\b", re.I)
_REHEARSAL = re.compile(r'\b(?:rehears\w*|dress|tech|run[- ]?through|cue[- ]to[- ]cue|spacing)\b', re.I)
_YES, _NO = ('yes', 'true', '1', 'on', 'y'), ('no', 'false', '0', 'off', 'n', '-', 'n/a', 'na', 'none', 'tbd')


# After a "no", a list of effects: "No haze, fog, or lasers". A "but" ends it.
_BUT = re.compile(r'\b(?:but|except|only|yes|however|although|just)\b', re.I)
_OR = re.compile(r'\b(?:or|nor)\b', re.I)
_FILL = re.compile(r'\b(?:and|any|the|a|an|of|use|using|open|special|effects?|machines?)\b|[^A-Za-z0-9]+', re.I)
# "Haze: no", "haze/fog - none", "haze will not be used". "Haze - no pyro" is not one.
_NOT_AFTER = re.compile(
    r"(?:\s*(?:/|&|\band\b|\bor\b)\s*(?:haze|fog|pyro\w*|flames?|candles?|lasers?|dry ice|cryo\w*|co2|confetti)\b)*"
    r"(?:\s+(?:needed|required|used|planned))?\s*(?:[:=(–-]\s*)?(?:\b(?:is|are|was|were|will|would|effects?|machines?)\s+){0,2}"
    r"(?:\b(?:no|none|n/?a)\s*(?:$|[,;)/|])"
    r"|\b(?:not|cannot|\w+n['’]t)\s*(?:be(?:ing)?\s+)?(?:$|[,;)/|]|(?:need|us|requir|want|plan|allow|permit|request|applic|part)))", re.I)
_ONLY_AFTER = re.compile(r'\s*(?:[:=(–-]\s*)?(?:only|yes)\s*(?:$|[,;)])', re.I)
# "No pyro, haze in act 2": a place or a time starts a new statement.
_WHERE = re.compile(r'\b(?:during\b|(?:in|on|for|from|at)\s+(?!(?:this|our|any|(?:the\s+)?(?:show|production|event|moment|present|time))\b))', re.I)
# "Haze no, pyro yes": each answer ends its statement. "Haze? No" is one statement.
_ANSWER = re.compile(r'(\w\W{0,3}\b(?:no|none|n/?a|yes)\s*)[,;/|)]', re.I)
_ASKED = re.compile(r'\?\s*(?=(?:no|not|none|n/?a)\b)', re.I)


def _named(rx, clause):
    """The clause says that the show has this effect ("no haze" does not)."""
    for m in rx.finditer(clause):
        if _NOT_AFTER.match(clause, m.end()):
            continue
        if _ONLY_AFTER.match(clause, m.end()):
            return True
        no = None
        for no in _NOT.finditer(clause, 0, m.start()):
            pass
        if not no:
            return True
        said, after = clause[no.end():m.start()], clause[m.end():]
        if _BUT.search(said):
            return True
        if ',' not in said:
            continue                               # "no haze", "no use of haze"
        # Further in the list: a word before it ("No pyro, four candles"), or
        # after it with no "or" ("No pyro, haze in act 2"), starts a new statement.
        last = _OR.sub(' ', said.rsplit(',', 1)[1])
        for x in _EFFECT_WORDS:
            last = x.sub(' ', last)
        if _FILL.sub('', last) or (_WHERE.search(after) and not _OR.search(said + ' ' + after)):
            return True
    return False


def _effects_in(text, effects):
    out = []
    clauses = [c for c in re.split(r'[.;!?\n]+', _ANSWER.sub(r'\1\n', _ASKED.sub(': ', text))) if c.strip()]
    for rx in _EFFECT_WORDS:
        name = next((e for e in effects if rx.search(e)), None)
        if name and name not in out and any(_named(rx, c) for c in clauses):
            out.append(name)
    return out


def _answer_text(label, value):
    """The words of a form answer that can name an effect: a "yes" speaks for its question."""
    v = str(value or '').strip()
    if v.lower() in _NO:
        return ''
    return f'{label}\n{v}' if v.lower() in _YES or re.match(r'yes\b', v, re.I) else v


def _plan(db, show, cfg):
    """What the show says about its fire watch: {from, to, dark, effects:
    [{effect, source}], items: [{date, start, end, label, kind, at}], no_time}.
    kind = show | effect | rehearsal; at = the moments that need the guard.
    Read-only; only offers (the page adds a time on a click)."""
    sid, mins = show['id'], _d['hhmm_minutes']
    span = [_d['as_date'](x) for x in _d['show_span_dates'](db, show)]
    dark = {_d['as_date'](x) for x in _d['dark_days'](db, sid)}
    perfs = db.execute('SELECT id, perf_date, perf_time FROM show_performances WHERE show_id=%s', (sid,)).fetchall()
    perf_day = {p['id']: _d['as_date'](p['perf_date']) for p in perfs}
    shows_at = [(perf_day[p['id']], p['perf_time']) for p in perfs] or [(_d['as_date'](show['show_date']), show['show_time'])]
    found, items = {}, {'show': [], 'effect': [], 'rehearsal': []}

    def see(text, source):
        names = _effects_in(text, cfg['effects'])
        for e in names:
            found.setdefault(e, source)
        return names

    for f in db.execute(
            """SELECT f.label, a.field_value FROM advance_data a JOIN form_fields f ON f.field_key = a.field_key
                 JOIN form_sections s ON s.id = f.section_id
                WHERE a.show_id=%s AND f.retired_at IS NULL AND s.retired_at IS NULL
                  AND COALESCE(a.field_value, '') <> ''
                  AND f.field_type IN ('text', 'textarea', 'select', 'yes_no', 'checkbox')
                ORDER BY s.sort_order, f.sort_order, f.id""", (sid,)).fetchall():
        see(_answer_text(f['label'] or '', f['field_value']), f['label'] or 'Advance Sheet')
    for g in db.execute('SELECT DISTINCT t.name FROM show_assets sa JOIN asset_types t ON t.id = sa.asset_type_id '
                        'WHERE sa.show_id=%s AND COALESCE(sa.is_hidden, 0) = 0 ORDER BY t.name', (sid,)).fetchall():
        see(g['name'] or '', f"Assets: {g['name']}")

    rows = []                                      # (day, start, end | None, text)
    for r in db.execute('SELECT perf_id, day_date, start_time, end_time, description, notes FROM schedule_rows '
                        'WHERE show_id=%s AND piano_tuning_id IS NULL AND fire_watch_id IS NULL '
                        'ORDER BY sort_order, id', (sid,)).fetchall():
        day = _d['as_date'](r['day_date']) or perf_day.get(r['perf_id']) or (span[0] if len(span) == 1 else None)
        text = f"{r['description'] or ''}\n{r['notes'] or ''}"
        names, a, b = see(text, 'Production Schedule'), mins(r['start_time']), mins(r['end_time'])
        if day and a is not None:
            b = None if b == a else b + 1440 if b is not None and b < a else b
            rows.append((day, a, b, (r['description'] or '').strip(), names, bool(_REHEARSAL.search(text))))

    def at(day, m):
        return datetime.combine(day, datetime.min.time()) + timedelta(minutes=m)

    no_time = []
    for day, t in shows_at:
        m = mins(t)
        if day and m is None:
            no_time.append(day.isoformat())
        elif day:
            end = max((b for d, a, b, *_ in rows if d == day and a == m and b), default=m + cfg['show_min'])
            items['show'].append([at(day, m - cfg['lead_min']), at(day, end + cfg['after_min']),
                                  [f'Show at {at(day, m):%H:%M}'], [at(day, m)], False])
    for day, a, b, text, names, reh in rows:
        if day not in dark and (names or reh):
            items['effect' if names else 'rehearsal'].append(
                [at(day, a), at(day, b or a + BASE_HOURS * 60), [text[:80] or ', '.join(names)], [at(day, a)], b is None])

    # Item = [start, end, labels, moments, the end is a guess]. A show first, then
    # the rest around it; a row with no end adds a time only when nothing covers it.
    placed, short = [], timedelta(minutes=30)
    for kind, group in items.items():
        joined = []
        for it in sorted((x for x in group if not x[4]), key=lambda x: x[:2]):
            if joined and it[0] < joined[-1][1]:
                j = joined[-1]
                j[1], j[2], j[3] = max(j[1], it[1]), j[2] + [x for x in it[2] if x not in j[2]], j[3] + it[3]
            else:
                joined.append(it)
        for a, b, label, when, guess in joined + sorted((x for x in group if x[4]), key=lambda x: x[:2]):
            near = sorted((p for p in placed if p[0] < b and p[1] > a), key=lambda p: p[0])
            if guess:
                if any(p[0] <= a for p in near):
                    continue
                parts = [(a, near[0][0] if near else b)]
            else:
                parts, x = [], a
                for p in near:
                    if p[0] > x:
                        parts.append((x, p[0]))
                    x = max(x, p[1])
                if x < b:
                    parts.append((x, b))
            for x, y in parts:
                own = [t for t in when if x <= t < y]
                p = next((p for p in near if p[0] == y or p[1] == x), None) if y - x < short else None
                if p:                              # some minutes beside a different time: make that one longer
                    if own:
                        p[0], p[1], p[3] = min(p[0], x), max(p[1], y), own + p[3]
                    continue
                placed.append([x, y, label, own or [x], kind])
    whole, day = [], timedelta(days=1)             # a time is 24 hours at most: divide a longer one
    for a, b, label, when, kind in sorted(placed, key=lambda x: x[0]):
        while b - a > day:
            mid = max((t for t in when if a + timedelta(hours=BASE_HOURS) <= t <= a + day), default=a + day)
            whole.append((a, mid, label, when, kind))
            a = mid
        whole.append((a, b, label, when, kind))
    placed = whole
    out = []
    for i, (a, b, label, when, kind) in enumerate(placed):
        # Each time costs a minimum of 4 hours: offer all of them, up to the next one.
        free = a + timedelta(hours=BASE_HOURS)
        if i + 1 < len(placed):
            free = min(free, placed[i + 1][0])
        b = max(b, free)
        if a.date() >= date.today():
            out.append({'date': a.date().isoformat(), 'start': f'{a:%H:%M}', 'end': f'{b:%H:%M}', 'kind': kind,
                        'label': ' + '.join(label),
                        'at': [f'{x:%Y-%m-%dT%H:%M}' for x in when if a <= x < b] or [f'{a:%Y-%m-%dT%H:%M}']})
    return {'from': span[0].isoformat() if span else '', 'to': span[-1].isoformat() if span else '',
            'load_in': _iso(show['load_in_date']), 'load_out': _iso(show['load_out_date']),
            'dark': sorted(d.isoformat() for d in dark if d), 'no_time': sorted(set(no_time)),
            'effects': [{'effect': e, 'source': found[e]} for e in cfg['effects'] if e in found], 'items': out}


def _iso(v):
    v = _d['as_date'](v)
    return v.isoformat() if v else ''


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
    day, notice, times = _d['as_date'](w['watch_date']), _d['as_date'](w['notice_date']), _times(w)
    d.pop('blocks', None)
    d.pop('last_end', None)
    d['notices'] = {k.isoformat(): v.isoformat() for k, v in _notices(w).items()}
    d['watch_date'], d['notice_date'] = day.isoformat(), notice.isoformat() if notice else None
    for c in _STAMPS:
        d[c] = _d['ts_out'](w.get(c + '_tz', w.get(c)))
    for k in ('cost', 'rate_amount', 'permit_amount', 'first_amount', 'hour_amount'):
        d[k] = float(d[k]) if d[k] is not None else None
    d['price_mode'] = _mode(w)
    d.update(
        house=w['show_id'] is None,
        show_name=w['show_name'] if w['show_id'] is not None else None,
        status_label=STATUS_LABELS.get(w['status'], w['status']),
        times=[{'date': a.date().isoformat(), 'start': f'{a:%H:%M}', 'end': f'{b:%H:%M}'} for a, b in times],
        base_times=_times_store(times), hours=_total_hours(times), last_date=times[-1][0].date().isoformat(),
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
    return f"{w['effect'] or 'Fire watch'} · {_iso_range(w)} {_times_text(w)}"


def _facts(w):
    return [('Show', w['show_name'] or ''), ('Purpose', w['purpose'] or ''),
            ('Date', _dates_text(w)), ('Time', _times_text(w)),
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

def _old_page(data, cur):
    """A page from before 3.113.0 sends watch_date / start_time / hours (or
    blocks), and `days` for more than one: read them as times."""
    keys = ('watch_date', 'start_time', 'hours', 'blocks')
    if 'times' in data or not any(k in data for k in keys + ('days',)):
        return data
    base = {}
    if cur:
        a, b = _times(cur)[0]
        base = {'watch_date': a.date().isoformat(), 'start_time': f'{a:%H:%M}', 'hours': (b - a).total_seconds() / 3600}
        if len(_times(cur)) > 1:
            return dict(data, times=None)
    days, times = data.get('days') if isinstance(data.get('days'), list) else [{}], []
    for x in days:
        v = {**base, **{k: data[k] for k in keys if k in data}, **(x if isinstance(x, dict) else {})}
        if 'blocks' in v and 'hours' not in v:
            v['hours'] = (_int_in(v['blocks'], 1, 6, 1)) * BASE_HOURS
        t = _d['labor_time'](v.get('start_time'))
        try:
            h = float(v.get('hours', BASE_HOURS))
        except (TypeError, ValueError):
            h = 0
        end = (_start_minutes(t) + round(h * 60)) % 1440 if 0 < h <= 24 else None
        times.append({'date': v.get('watch_date'), 'start': t,
                      'end': None if end is None else f'{end // 60:02d}:{end % 60:02d}'})
    return dict(data, times=times)


def _clean_times(v):
    """([(start, end), …] in order, None), or (None, message)."""
    if v is None:
        return None, 'The app changed after you opened this page. Load the page again.'
    if not isinstance(v, list) or not 1 <= len(v) <= MAX_TIMES:
        return None, f'Give a minimum of one and a maximum of {MAX_TIMES} times.'
    out = []
    for x in v:
        x = x if isinstance(x, dict) else {}
        try:
            day = date.fromisoformat(str(x.get('date') or '').strip())
        except ValueError:
            return None, 'Select the date of each fire watch time.'
        if not 2000 <= day.year <= 2100:
            return None, 'Select a date from 2000 to 2100.'
        a, b = _d['labor_time'](x.get('start')), _d['labor_time'](x.get('end'))
        if not a or not b:
            return None, 'Enter the start time and the end time as HH:MM (24-hour).'
        out.append(_time(day, a, b))
    out.sort()
    for p, q in zip(out, out[1:]):
        if q[0] < p[1]:
            return None, (f"Two times overlap: {_d['mail_date'](p[0].date())} {_span_text(*p)} and "
                          f"{_d['mail_date'](q[0].date())} {_span_text(*q)}. There is only one person.")
    return out, None


def _clean(data, fields, cfg, cur=None):
    """({field: value}, None) for the keys of `fields` in `data`, or
    (None, message)."""
    out = {}
    data = _old_page(data, cur)
    for k in fields:
        if k not in data:
            continue
        v = data[k]
        if k == 'times':
            out[k], err = _clean_times(v)
            if err:
                return None, err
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
    return {**{k: cfg[k] for k in RATE_KEYS}, 'price_mode': cfg['price_mode'], 'cutoff_days': cfg['cutoff_days'],
            'base_hours': BASE_HOURS, 'max_times': MAX_TIMES,
            'today': date.today().isoformat()}


# ── the show page ─────────────────────────────────────────────────────────────

def show_list(show_id):
    if not _d['can_access_show'](session['user_id'], show_id):
        return jsonify({'error': 'Access denied'}), 403
    cfg, manager = settings(), _d['is_manager']()
    db = _d['get_db']()
    try:
        show = db.execute('SELECT * FROM shows WHERE id=%s', (show_id,)).fetchone()
        if not show:
            return jsonify({'error': 'Show not found'}), 404
        rows = db.execute(_SELECT_TZ + ' WHERE w.show_id=%s ORDER BY w.watch_date, w.start_time, w.id',
                          (show_id,)).fetchall()
        plan = _plan(db, show, cfg)
        venues = _d['venues'](db)
    finally:
        db.close()
    out = []
    for r in rows:
        w = _out(r, manager)
        w['can_edit'] = manager or (r['status'] in ('requested', 'seen') and not _started(r))
        out.append(w)
    return jsonify({
        'watches': out, 'can_manage': manager,
        'can_request': bool(_editor(show_id)) and not show['is_tentative'], 'plan': plan,
        'tentative': show['is_tentative'] == 1,
        'defaults': {'effect': EFFECT_SEP.join(x['effect'] for x in plan['effects']),
                     'venue': show['venue'] or '', 'notes': ''},
        'effect_sep': EFFECT_SEP,
        'effects': cfg['effects'], 'venues': venues, 'rates': _rates_out(cfg),
        'statuses': [{'key': k, 'label': STATUS_LABELS[k]} for k in STATUSES]})


def show_create(show_id):
    if not _editor(show_id):
        _log(f'FIRE_WATCH_DENIED show_id={show_id} reason=no_access')
        return jsonify({'error': 'Access denied'}), 403
    cfg, body = settings(), _d['json_obj']()
    vals, err = _clean(body, _REQUEST_FIELDS, cfg)
    err = err or _missing(vals)
    if not err and not _d['is_manager']() and vals['times'][0][0].date() < date.today():
        err = PAST_DATE
    if err:
        return jsonify({'error': err}), 400
    db = _d['get_db']()
    try:
        show = db.execute('SELECT venue, COALESCE(is_tentative, 0) AS is_tentative FROM shows '
                          'WHERE id=%s FOR UPDATE', (show_id,)).fetchone()
        if not show:
            return jsonify({'error': 'Show not found'}), 404
        if show['is_tentative']:
            return jsonify({'error': 'This is a tentative show. Confirm the show before you '
                                     'request a fire watch.'}), 409
        if _other_open(db, show_id):
            return jsonify({'error': ONE_PER_SHOW}), 409
        times = vals.pop('times')
        vals['venue'] = vals.get('venue') or show['venue'] or ''
        vals['notice_date'] = date.today()
        vals.update(_price(times, vals['notice_date'], None, cfg), **_time_cols(times))
        w = _load(db, _insert(db, vals, show_id))
        _sync_show(db, w)
        _bell_managers(db, w, 'New fire watch request', _summary(w))
        to = _manager_emails(db)
        db.commit()
    finally:
        db.close()
    _log(f"FIRE_WATCH_ADD id={w['id']} show_id={show_id} times={len(times)}")
    _mail_later(to, w, 'Fire Watch Requested', f'{_who()} requested a fire watch.', True, _time_blocks(w))
    return jsonify({'success': True, 'watch': _out(w, _d['is_manager']())}), 201


PAST_DATE = 'A date in the times is before today. Select a different date.'


def _time_blocks(w):
    """The list of times for an e-mail, when the fact lines do not say it all."""
    t = _times(w)
    more = [f'and {len(t) - 60} more'] if len(t) > 60 else []
    return [{'heading': 'Times', 'items': [f"{_d['mail_date'](a.date())}, {_span_text(a, b)}"
                                           for a, b in t[:60]] + more}] if len(t) > 1 else []


def _missing(vals):
    if 'times' not in vals:
        return 'Add one or more fire watch times.'
    if 'effect' not in vals:
        return 'Select one or more types of effect from the list.'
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
        old, new = _times(cur), vals.pop('times', None)
        if new == old:
            new = None
        if new and 'base_times' in data and data['base_times'] != _times_store(old):
            return jsonify({'error': 'A different user changed the times of this fire watch after you opened it. '
                                     'Open the fire watch again.'}), 409
        notice = _d['as_date'](cur['notice_date']) or date.today()
        if new and not manager:
            if any(t[0].date() < date.today() for t in new if t not in old):
                return jsonify({'error': PAST_DATE}), 400
        if new:
            # Each day keeps the day it was requested; the first one sets the permit.
            known = _notices(cur)
            known = {a.date(): known.get(a.date(), notice if manager else date.today()) for a, _ in new}
            notice = vals['notice_date'] = known[new[0][0].date()]
            vals['notices'] = json.dumps({k.isoformat(): v.isoformat() for k, v in known.items()})
        if (cur['show_id'] is not None and status in OPEN_STATUSES and cur['status'] not in OPEN_STATUSES
                and _other_open(db, cur['show_id'], wid)):
            return jsonify({'error': ONE_PER_SHOW}), 409
        if 'cost' in vals and 'cost_override' not in vals:
            vals['cost_override'] = 1
        override = vals.get('cost_override', cur['cost_override'])
        reprice = manager and bool(data.get('reprice'))
        if new or reprice or (cur['cost_override'] and not override):
            p = _price(new or old, notice, cur, cfg, fresh=reprice)
            if override:
                p.pop('cost')
            vals.update(p, **(_time_cols(new) if new else {}))
        elif not override:
            vals.pop('cost', None)                 # a calculated cost is never typed

        # "Sent" with the automatic e-mail on: save the edits, then the send
        # itself moves the watch to Sent.
        mail_it = (manager and status == 'sent' and cur['status'] in ('requested', 'seen')
                   and cfg['auto_email'] and not data.get('no_email') and not cur['show_is_test'])
        if mail_it:
            status = cur['status']
        _write(db, cur, vals, status)
        if status == 'cancelled' and cur['show_id'] is not None:
            _archive_form(db, wid, cur['show_id'], cur['attachment_id'], 'the fire watch is cancelled')
        w = _load(db, wid)
        changed = sorted(k for k in vals if _norm(vals[k]) != _norm(cur.get(k)))
        title, to = None, []
        if manager:
            if status != cur['status']:
                _bell_done(db, wid)
                title, to = _tell_requester(db, w, status)
            elif {'times', 'venue'} & set(changed) and status != 'cancelled':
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
                    f"{_who()} {'withdrew' if status == 'cancelled' else 'changed'} this request.", not manager,
                    () if manager or status == 'cancelled' else _time_blocks(w))
    if mail_it:
        res = _send(wid, resend=bool(data.get('resend')))
        if not isinstance(res, tuple):
            return res
        # The other edits of this save are in: only the send did not work.
        return jsonify(dict(res[0].get_json(), saved=True)), res[1]
    # Sent (or closed) by hand: the form that the manager sent goes in the show's files.
    filed = _file_form(wid) if (
        manager and status in ('sent', 'completed') and cur['status'] not in ('sent', 'completed')) else None
    return jsonify({'success': True, 'watch': _out(w, manager), 'filed': filed,
                    'form_outdated': bool(w['emailed_at'] or cur['attachment_id']) and not filed
                    and status != 'cancelled' and bool(set(_FORM_FIELDS) & set(changed))})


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
           ('fw:room', 'Room / venue'), ('fw:watch_date', 'Date (first – last when the form has no end date box)'),
           ('fw:end_date', 'End date'), ('fw:dates', 'All dates (first – last)'),
           ('fw:start', 'Start time (one day: all its start times; "See schedule" when the days are different)'),
           ('fw:end', 'End time (as for the start time)'),
           ('fw:blocks', 'Number of fire watch times'), ('fw:days', 'Number of days'),
           ('fw:hours', 'Total hours'), ('fw:effect', 'Types of effect'), ('fw:notes', 'PM notes'),
           ('fw:requested_by', 'Requested by'), ('fw:requested_date', 'Request date'),
           ('fw:rate_type', 'Permit type'), ('fw:permit', 'Special effects permit fee'),
           ('fw:rate', 'Fire watch: price of 4 hours'), ('fw:hour_rate', 'Fire watch: each hour after 4 (blank with 4-hour blocks)'),
           ('fw:cost_blocks', 'Number of 4-hour blocks in the cost'),
           ('fw:extra_hours', 'Hours after the first 4 of each time (0 with 4-hour blocks)'), ('fw:watch_cost', 'Fire watch cost without the permit'),
           ('fw:cost', 'Total cost'),
           ('fw:pm_name', 'PM name'), ('fw:pm_phone', 'PM phone'), ('fw:pm_email', 'PM e-mail'),
           ('fw:manager_name', 'Fire watch manager name')]
    for i in range(1, FORM_PARTS + 1):
        out += [(f'fw:block{i}_date', f'Time {i}: date'), (f'fw:block{i}_start', f'Time {i}: start'),
                (f'fw:block{i}_end', f'Time {i}: end')]
    out += [(f'fw:effect_is:{e}', f'Check box: effects include {e}')
            for e in (settings()['effects'] if effects is None else effects)]
    return out


def _us_date(d):
    d = _d['as_date'](d)
    return f'{d.month}/{d.day}/{d.year}' if d else ''


def _clock(dt):
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def _fit_size(f, text):
    """The font size (6 pt or more) that keeps one line of text in its box, or
    None. The stamper itself lets a line go past the box, up to the paper edge:
    a list of times would print over the next box."""
    try:
        size, room = float(f.get('font_size') or 10), float(f['w']) - 2
        while size > 6 and _d['stamp_width'](text, size) > room:
            size = max(6, size - 0.5)
        return size if _d['stamp_width'](text, size) <= room else None
    except (ImportError, KeyError, TypeError, ValueError):
        return None


def _form_auto(db, w, fields):
    """{box name: value} each box takes from the watch or the show's advance."""
    times = _times(w)
    day, last = times[0][0].date(), times[-1][1 if len(times) == 1 else 0].date()
    dates = _us_date(day) + (f' – {_us_date(last)}' if last != day else '')
    clocks = {(_clock(a), _clock(b)) for a, b in times}
    if len(clocks) == 1:
        start, end = clocks.pop()
    elif _one_day(times):
        start, end = ', '.join(_clock(a) for a, _ in times), ', '.join(_clock(b) for _, b in times)
        lists = {'fw:start': start, 'fw:end': end}
        if any(f.get('source_key') in lists and f.get('type') != 'multiline'      # a multiline box wraps
               and _fit_size(f, lists[f['source_key']]) is None for f in fields):
            start = end = SEE_SCHEDULE
    else:
        start = end = SEE_SCHEDULE
    has_end = any((f.get('source_key') or '') == 'fw:end_date' for f in fields)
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
           'room': w['venue'] or w['show_venue'] or '', 'watch_date': _us_date(day) if has_end or len(times) == 1 else dates,
           'end_date': _us_date(last), 'dates': dates, 'start': start, 'end': end,
           'blocks': str(len(times)), 'days': str(len({a.date() for a, _ in times})),
           'hours': str(_total_hours(times)),
           # cost_blocks x rate + extra_hours x hour_rate = watch_cost, in both modes.
           'extra_hours': '0' if _mode(w) == 'block' else str(_extra_hours(times)),
           'cost_blocks': str(_blocks(times) if _mode(w) == 'block' else len(times) if w['first_amount'] is not None
                              else w['blocks'] if w['rate_amount'] is not None else ''),
           'effect': w['effect'] or '', 'notes': w['notes'] or '',
           'requested_by': w['requested_by_name'] or '', 'requested_date': _us_date(w['created_at']),
           'rate_type': RATE_LABELS.get(w['rate_type'], ''), 'permit': _usd(w['permit_amount']),
           'rate': _usd(w['rate_amount'] if w['first_amount'] is None else w['first_amount']),
           'hour_rate': _usd(w['hour_amount']),
           'watch_cost': _usd(w['cost'] - w['permit_amount']) if _has_parts(w) else '',
           'cost': _usd(w['cost']), 'pm_name': pm.get('name') or '', 'pm_phone': pm.get('phone') or '',
           'pm_email': pm.get('email') or '',
           'manager_name': (mgr['display_name'] or mgr['username']) if mgr else _who()}
    for i, (a, b) in enumerate(times, 1):
        src[f'block{i}_date'] = _us_date(a)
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


SEE_SCHEDULE = 'See schedule'
_DATE_KEYS = {'fw:watch_date', 'fw:dates', 'fw:end_date', 'fw:block1_date'}


def _one_day(times):
    return len({a.date() for a, _ in times}) == 1


def _times_on_form(times, fields, auto, over):
    """The form itself is the schedule: one day, and its boxes print the date and
    each start and end. If a person changed or cleared one of these boxes, it can
    be old: then the schedule page must give the correct times."""
    if not _one_day(times):
        return False
    on = set()
    for f in fields:
        key, name = f.get('source_key') or '', f['name']
        if (f.get('type') in ('label', 'checkbox', 'signature')
                or not (key in _DATE_KEYS or key in ('fw:start', 'fw:end') or re.match(r'fw:block\d', key))):
            continue
        if over.get(name, auto.get(name)) != auto.get(name):
            return False
        if auto.get(name) and auto[name] != SEE_SCHEDULE:
            on.add(key)
    return bool(on & {'fw:watch_date', 'fw:dates', 'fw:block1_date'}) and (
        {'fw:start', 'fw:end'} <= on
        or all({f'fw:block{i}_start', f'fw:block{i}_end'} <= on for i in range(1, len(times) + 1)))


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
    """(watch row, PDF bytes, the schedule is its last page). Uses its own connection, closed before the
    stamping. Raises _FormError with a message for the manager."""
    db = _d['get_db']()
    try:
        w = _load(db, wid)
        if not w:
            raise _FormError('Not found', 404)
        t, fields = _template(db, settings())
        if not t:
            raise _FormError(NO_TEMPLATE, 409)
        auto, over = _form_auto(db, w, fields), _overrides(w)
        values = {**auto, **over}
        # Dates from the Advance Sheet and the date pickers are YYYY-MM-DD:
        # print them as the other dates of the form.
        values = {k: (_us_date(v) or v) if isinstance(v, str) and _ISO_DATE.match(v) else v for k, v in values.items()}
        raw = _d['template_bytes'](t)
        page = None if _times_on_form(_times(w), fields, auto, over) else _schedule_ctx(db, w)
    finally:
        db.close()
    if not raw:
        raise _FormError('The file of the PDF form is not available at this time. Try again, or upload the '
                         'form again in the PDF form templates.', 503)
    # A blank box prints blank: the stamper would put today's date in a
    # 'today' box that has no value. Plain text ('label') always prints.
    fields = [f for f in fields if f.get('type') == 'label' or values.get(f['name']) not in (None, '')]
    # A list of times stays in its box (_form_auto made sure that it can).
    fields = [dict(f, font_size=_fit_size(f, values[f['name']]) or f.get('font_size'))
              if f.get('source_key') in ('fw:start', 'fw:end') and f.get('type') != 'multiline'
              and ', ' in str(values[f['name']]) else f for f in fields]
    try:
        form = _d['stamp_pdf'](raw, fields, values, {})
        if page is None:
            return w, form, False
        full = _d['merge_pdfs'](form, [_schedule_render(page)])
        if full is form:                           # the merge failed and gave the form back
            raise RuntimeError('schedule not added')
        return w, full, True
    except _d['stamp_missing'] as e:
        raise _FormError(str(e), 503)
    except db_adapter.DatabaseUnavailable:
        raise
    except Exception as e:
        _d['syslog_logger'].error(f'FIRE_WATCH_PDF_FAILED id={wid} error={type(e).__name__}')
        raise _FormError('The system cannot fill this PDF form. Examine the form in the PDF form templates.', 500)


def _schedule_ctx(db, w):
    """What the schedule for the fire inspectors prints (DB open)."""
    times, days, by_day = _times(w), [], {}
    for a, b in times:
        by_day.setdefault(a.date(), []).append((_clock(a), _clock(b), b.date() > a.date()))
    pm, dark = {}, set()
    if w['show_id'] is not None:
        pm = _d['pm_contacts_for_show'](db, w['show_id'], []).get('show_pm') or {}
        dark = {_d['as_date'](x) for x in _d['dark_days'](db, w['show_id'])}
    first, last = times[0][0].date(), times[-1][0].date()
    for d in sorted(set(by_day) | {x for x in dark if x and first < x < last}):
        days.append({'date': d, 'times': by_day.get(d)})
    venue = w['venue'] or w['show_venue'] or ''
    return dict(watch=dict(w), days=days, count=len(times), hours=_total_hours(times), first=first, last=last,
                venue=venue, pm=pm, status_label=STATUS_LABELS.get(w['status'], ''),
                # A room outside the list of venues still gets the show's look.
                pdf_colors=_d['get_venue_pdf_colors'](db, venue) or _d['get_venue_pdf_colors'](db, w['show_venue']),
                logo_data=_d['get_logo_for_venue'](db, venue), printed=datetime.now())


def _schedule_render(ctx):
    from weasyprint import HTML
    return HTML(string=render_template('pdf/fire_watch_schedule_pdf.html', **ctx), base_url='/',
                url_fetcher=_d['data_only_fetcher']).write_pdf(font_config=_d['pdf_font_config']())


def schedule_pdf(wid):
    """The schedule alone, for each user who can open the show."""
    db = _d['get_db']()
    try:
        w = _load(db, wid)
        if not w or not (_d['is_manager']() or (w['show_id'] is not None
                                                and _d['can_access_show'](session['user_id'], w['show_id']))):
            return jsonify({'error': 'Not found'}), 404
        ctx = _schedule_ctx(db, w)
    finally:
        db.close()
    return _pdf_response(_schedule_render(ctx), _pdf_name(w, 'Schedule_'))


def _pdf_response(pdf, name):
    resp = make_response(pdf)
    resp.headers['Content-Type'] = 'application/pdf'
    how = 'attachment' if request.args.get('download') else 'inline'
    resp.headers['Content-Disposition'] = f'{how}; filename="{name}"'
    return resp


def _pdf_name(w, what=''):
    return secure_filename(f"Fire_Watch_{what}{w['show_name'] or w['purpose'] or 'House'}_"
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
        fields = [f for f in fields if f.get('type') != 'label']   # plain text: nothing to fill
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
        on_form = _times_on_form(_times(w), fields, auto, over)
    finally:
        db.close()
    labels = dict(form_sources(cfg['effects']))
    return jsonify({
        'template': {'id': t['id'], 'name': t['name'], 'page_count': t['page_count']} if t else None,
        # Only admins and content admins can open the builder (its route's rule).
        'can_build': session.get('user_role') == 'admin' or bool(session.get('is_content_admin')),
        'message': None if t else NO_TEMPLATE,
        'schedule_page': not on_form, 'one_day': _one_day(_times(w)),
        'recipients': cfg['recipients'], 'email_text': cfg['email_text'], 'auto_email': cfg['auto_email'],
        'fields': [{'name': f['name'], 'label': f.get('label') or f['name'], 'type': f.get('type') or 'text',
                    'page': f.get('page', 0), 'source_key': f.get('source_key') or '',
                    'source_label': labels.get(f.get('source_key') or '', f.get('source_key') or ''),
                    'auto': auto[f['name']], 'overridden': f['name'] in over,
                    'value': over.get(f['name'], auto[f['name']])} for f in fields]})


def form_pdf(wid):
    try:
        w, pdf, _ = _make_pdf(wid)
    except _FormError as e:
        return jsonify({'error': str(e)}), e.code
    return _pdf_response(pdf, _pdf_name(w))


# ── the show's files ──────────────────────────────────────────────────────────

def _archive_form(db, wid, show_id, aid, why):
    """Archive the filed form `aid` while it is a live file of the show (a person
    can have moved, archived or purged it). Returns its id or None. Caller commits."""
    old = db.execute('SELECT id, filename FROM show_attachments WHERE id=%s AND show_id=%s AND deleted_at IS NULL',
                     (aid, show_id)).fetchone() if aid else None
    if not old:
        return None
    before = _d['attachment_audit_meta'](db, aid)
    _d['archive_show_attachment'](db, aid, session.get('user_id'))
    _d['log_audit'](db, 'FILE_ARCHIVE', 'attachment', aid, show_id=show_id, before=before,
                    detail=f"{old['filename']} (fire watch #{wid}: {why})")
    return aid


def _file_form(wid, pdf=None):
    """Put the filled form in the files of the show, in its own transaction.
    True = done, False = it failed, None = there is nothing to file (a house
    fire watch, or no PDF form is set). `pdf` = the bytes that were mailed."""
    try:
        db = _d['get_db']()
        try:
            w = _load(db, wid)
        finally:
            db.close()
        if not w or w['show_id'] is None or (pdf is None and not settings()['pdf_template_id']):
            return None
        if pdf is None:
            w, pdf, _ = _make_pdf(wid)
        uid, show_id = session.get('user_id'), w['show_id']
        db = _d['get_db']()
        try:
            # The new file comes first (it locks the show), then the watch: the order of _lock.
            name = _pdf_name(w)
            aid = _d['store_show_attachment'](db, show_id, name, 'application/pdf', pdf,
                                              f'Fire watch form — {_dates_text(w)}', uid)
            cur = db.execute('SELECT show_id, attachment_id FROM fire_watches WHERE id=%s FOR UPDATE', (wid,)).fetchone()
            if not cur or cur['show_id'] != show_id:
                raise RuntimeError('the fire watch moved')
            _d['log_audit'](db, 'FILE_UPLOAD', 'attachment', aid, show_id=show_id,
                            after=_d['attachment_audit_meta'](db, aid), detail=f'{name} (fire watch #{wid})')
            old = _archive_form(db, wid, show_id, cur['attachment_id'], 'a new form replaced it')
            db.execute('UPDATE fire_watches SET attachment_id=%s WHERE id=%s', (aid, wid))
            db.commit()
        finally:
            db.close()
        _log(f'FIRE_WATCH_FILED id={wid} show_id={show_id} attachment={aid} replaced={old or "-"}')
        return True
    except Exception as e:
        _d['syslog_logger'].error(f'FIRE_WATCH_FILE_FAILED id={wid} error={type(e).__name__}')
        return False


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
        w, pdf, sched = _make_pdf(wid)
        text, html = _d['mail'](f'Fire watch — {_title_of(w)}', eyebrow='Fire watch',
                                intro=(message if message is not None else cfg['email_text']) or '',
                                facts=_facts(w), note='The filled form is attached.'
                                + (' Its last page is the fire watch schedule.' if sched else ''))
        ok, detail = _d['send_email'](
            subject=f"Fire watch — {_title_of(w)} — {_dates_text(w)}", recipients=to,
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
    filed = _file_form(wid, pdf)
    if title:
        _mail_later(mail_to, w, title, _STATUS_INTRO['sent'], False)
    return jsonify({'success': True, 'emailed': True, 'filed': filed, 'emailed_to': to, 'watch': _out(w, True)})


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
    times = vals.pop('times')
    typed = vals.pop('cost', None)
    override = vals.pop('cost_override', typed is not None)
    vals.update(_price(times, vals['notice_date'], None, cfg), **_time_cols(times))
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
        for k, (lo, hi) in MINUTE_LIMITS.items():
            if k in body:
                n = None if isinstance(body[k], bool) else _int_in(body[k], lo, hi, None)
                if n is None:
                    return bad(f'The minutes must be a full number from {lo} to {hi}.')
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
        if 'price_mode' in body:
            if body['price_mode'] not in PRICE_MODES:
                return bad('Select how the app calculates the cost of the times.')
            vals['price_mode'] = body['price_mode']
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
                               'recipients': MAX_RECIPIENTS, **MINUTE_LIMITS}})


# ── auto-complete ─────────────────────────────────────────────────────────────

# As for piano tunings: the show's last day, or the watch's own end when that
# is later; a house watch uses its end.
# The same test as _times(): last_end counts only while the first time is watch_date.
_END_SQL = ("COALESCE(CASE WHEN w.hours IS NULL AND LEFT(w.times, 10) = w.watch_date::text "
            "THEN w.last_end END, w.watch_date + COALESCE(NULLIF(w.start_time, ''), '00:00')::time "
            "+ COALESCE(w.hours, w.blocks * 4) * INTERVAL '1 hour')")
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
    """[(date, [line, …])] for each watch time from `day` through the next days,
    show and house. One that started the day before and is still on counts
    under its own date. Read-only."""
    rows = db.execute(f"""
        SELECT w.*, s.name AS show_name FROM fire_watches w LEFT JOIN shows s ON s.id = w.show_id
         WHERE w.status <> 'cancelled' AND w.watch_date < %s AND {_END_SQL} > %s
           AND (w.show_id IS NULL OR (s.status = 'active' AND {_d['show_real_sql']}
                AND COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0))
         ORDER BY w.watch_date, w.start_time, w.id""",
                      (day + timedelta(days=days), datetime.combine(day, datetime.min.time()))).fetchall()
    out, t0 = [], datetime.combine(day, datetime.min.time())
    for w in rows:
        what = w['show_name'] or ('House fire watch' + (f": {w['purpose']}" if w['purpose'] else ''))
        for a, b in _times(w):
            if b > t0 and a < t0 + timedelta(days=days):
                line = ' · '.join(x for x in (_span_text(a, b), w['venue'] or 'Room not entered',
                                              w['effect'] or '', what) if x)
                out.append((a, line + (' (Requested)' if w['status'] in ('requested', 'seen') else '')))
    by_day = {}
    for a, line in sorted(out):
        by_day.setdefault(a.date(), []).append(line)
    return sorted(by_day.items())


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
            ('/fire-watches/<int:wid>/schedule.pdf', schedule_pdf, ['GET'], _on),
            ('/fire-watches/<int:wid>/send', send_route, ['POST'], _managers_only),
            ('/api/fire-watches', list_all, ['GET'], _managers_only),
            ('/api/fire-watches', house_create, ['POST'], _managers_only),
            ('/api/fire-watches/pending-count', pending_count, ['GET'], _managers_only),
            ('/api/fire-watches/settings', settings_view, ['GET', 'POST'], _managers_only)):
        app.add_url_rule(rule, 'fire_watch_' + fn.__name__, guard(fn), methods=methods)
