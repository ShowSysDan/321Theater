# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Daily security rundown (3.103.0) — SANDBOXED module, Settings → Security.

Once a day, at a time an admin sets, one e-mail goes to the people they pick:
every show on the calendar that day, with the paperwork security works from
(today: the production schedule PDF and, where names are entered, the
Sign-In Sheet PDF). OFF until an admin turns it on.

THE FRAMEWORK — `SECTIONS`. A section is one kind of information in the
rundown. To add one, write its functions and add one entry; the settings page
(a checkbox), the preview, the test e-mail and the send all pick it up:

    key        stable id (stored in app_settings `security_rundown_sections`)
    label      name on the settings page
    hint       one line under it
    available  () -> bool; False hides it everywhere (e.g. its module is off)
    check      (db, show, day) -> (has_it: bool, text) — cheap, read-only;
               the line printed under the show, and what the preview lists.
               May be None for a section that is not per show.
    attach     (show, day, draft) -> {'filename', 'data', 'mimetype', 'note'};
               called only when check said True, with NO connection open.
               draft=True (test e-mail) must write nothing. May be None.
    day        (db, day) -> [email_layout block, …] for information that is
               about the building's day, not one show. May be None.
    top        optional True: the `day` blocks go above the shows (else below).
    busy       (db, day) -> bool, optional: True = this section has something
               on that day, so the day is sent even with no show.

A stored section list that predates a new section does not switch it on: the
admin ticks it (`security_rundown_sections` holds the ticked keys).

SENDING RULES (same as the other scheduled mail):
  * `tick()` runs every 5 minutes, leader-gated. It acts from the send time
    until WINDOW later, so a restart at the send time doesn't lose the day,
    and a day missed for longer is not mailed late.
  * `security_rundown_log` has one row per SEND date. The row is claimed
    ('preparing') before the PDFs are made and moves to 'sending' just before
    the send. 'sending' is never taken again: a crash there means no mail,
    never two. A connection that fails during the send ('stopped') is the
    same: the mail may have gone. A definite failure or a run stuck while
    preparing is tried again, at most MAX_ATTEMPTS times.
  * No connection is held while PDFs are made or mail is sent.
  * Recipients are read at send time (accounts can be locked meanwhile).

SANDBOX: never imports app.py; one `register(app, **deps)`. It owns
`security_rundown_log` and the `security_rundown_*` app_settings, and writes
nothing else itself. (The schedule attachment ISSUES a schedule version when
the schedule changed since the last one, like every schedule e-mail — through
app.py's `rundown_schedule_pdf` dep.) Names from the sign-in sheets go only
into the attachment: never into syslog, audit or the e-mail body.
"""
import json
import re
from datetime import date, datetime, time as dtime, timedelta

from flask import jsonify, render_template, request, session

import db_adapter

_d = {}

PREFIX = 'security_rundown_'
WINDOW = timedelta(hours=3)
MAX_ATTEMPTS = 3
STUCK_MIN = 20                      # a 'preparing' row this old may be retaken
MAX_ATTACH_BYTES = 18 * 1024 * 1024  # most mail servers refuse ~25 MB encoded
MAX_PEOPLE = 1000
MAX_EXTRA = 100

DEFAULTS = {'enabled': '0', 'time': '07:00', 'day_offset': '0',
            'sections': '["schedule", "signin", "firewatch"]', 'send_empty': '0',
            'recipients': '[]', 'groups': '[]', 'extra': '', 'since': ''}


# ── sections ──────────────────────────────────────────────────────────────────

def _schedule_check(db, show, day):
    n = db.execute('SELECT COUNT(*) AS n FROM schedule_rows WHERE show_id=%s',
                   (show['id'],)).fetchone()['n']
    return (True, 'Production schedule') if n else (False, 'Production schedule: nothing entered yet')


def _schedule_attach(show, day, draft):
    return _d['schedule_pdf'](show['id'], draft)


def _signin_check(db, show, day):
    n = db.execute('SELECT COUNT(*) AS n FROM security_signin_names WHERE show_id=%s',
                   (show['id'],)).fetchone()['n']
    if not n:
        return False, 'Sign-in sheet: no names entered'
    return True, f"Sign-in sheet ({n} {'name' if n == 1 else 'names'})"


def _signin_attach(show, day, draft):
    return _d['signin_pdf'](show['id'])


def _fire_day(db, day):
    days = _d['fire_watch_days'](db, day)
    head = {'heading': 'Fire watch, next 7 days'}
    if not days:
        return [dict(head, items=['There is no fire watch in the next 7 days.'])]
    return [dict(head, items=[f'{_day_label(d)}: {line}' for d, lines in days for line in lines])]


def _fire_busy(db, day):
    return bool(_d['fire_watch_days'](db, day, 1))


SECTIONS = [
    {'key': 'schedule', 'label': 'Production schedule',
     'hint': 'The schedule PDF of each show that has a schedule. If the schedule changed after '
             'the last issued version, the system issues a new version.',
     'available': lambda: True,
     'check': _schedule_check, 'attach': _schedule_attach, 'day': None},
    {'key': 'signin', 'label': 'Security sign-in sheet',
     'hint': 'The sign-in sheet PDF of each show that has names on its Sign-In Sheet tab.',
     'available': lambda: _d['module_enabled']('security_signin'),
     'check': _signin_check, 'attach': _signin_attach, 'day': None},
    {'key': 'firewatch', 'label': 'Fire watch, next 7 days',
     'hint': 'At the top of the e-mail: the times, rooms and effects of each fire watch, with the watches that are not for a show. '
             'A day with a fire watch is always sent, also when there is no show.',
     'available': lambda: _d['module_enabled']('fire_watch'),
     'check': None, 'attach': None, 'day': _fire_day, 'top': True, 'busy': _fire_busy},
]


# ── settings ──────────────────────────────────────────────────────────────────

def _get(k):
    return _d['get_app_setting'](PREFIX + k, DEFAULTS[k])


def _json_list(text):
    try:
        v = json.loads(text or '[]')
    except (ValueError, TypeError):
        return []
    return v if isinstance(v, list) else []


def _parse_time(text):
    m = re.fullmatch(r'\s*(\d{1,2}):(\d{2})\s*', str(text or ''))
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        return None
    return dtime(int(m[1]), int(m[2]))


def settings():
    keys = [s['key'] for s in SECTIONS]
    groups = [k for k, _ in _d['audience_groups']]
    try:
        since = datetime.fromisoformat(_get('since'))
    except ValueError:
        since = None
    picked, grp = _json_list(_get('sections')), _json_list(_get('groups'))
    return {
        'enabled': _get('enabled') == '1',
        'time': (_parse_time(_get('time')) or dtime(7)).strftime('%H:%M'),
        'day_offset': 1 if _get('day_offset') == '1' else 0,
        'sections': [k for k in keys if k in picked],
        'send_empty': _get('send_empty') == '1',
        'recipients': [x for x in _json_list(_get('recipients')) if isinstance(x, int)],
        'groups': [g for g in groups if g in grp],
        'extra': _d['parse_extra'](_get('extra'))[0],
        'since': since,
    }


def _active_sections(cfg):
    return [s for s in SECTIONS if s['key'] in cfg['sections'] and s['available']()]


def _day_blocks(db, day, secs):
    """(blocks above the shows, blocks below them)."""
    top, below = [], []
    for s in secs:
        if s['day']:
            (top if s.get('top') else below).extend(s['day'](db, day))
    return top, below


def _recipients(db, cfg):
    """Addresses to mail, one per address: picked accounts and groups that
    are still reachable, then the extra addresses."""
    ids, groups, out = set(cfg['recipients']), set(cfg['groups']), {}
    for p in _d['audience_people'](db) if (ids or groups) else ():
        if p['email'] and (p['id'] in ids or p['group'] in groups):
            out.setdefault(p['email'].lower(), p['email'])
    for a in cfg['extra']:
        out.setdefault(a.lower(), a)
    return list(out.values())


# ── what a day holds ──────────────────────────────────────────────────────────

def collect(db, day, cfg):
    """[{show, times, dark, pm, items: [{key, has, text}]}] for every real,
    active show whose run includes `day`. Read-only. Shows come in order of
    their first performance that day, then name."""
    iso, secs, out = day.isoformat(), _active_sections(cfg), []
    rows = db.execute(f"""
        SELECT s.* FROM shows s
          LEFT JOIN (SELECT show_id, MIN(perf_date) AS a, MAX(perf_date) AS b
                       FROM show_performances GROUP BY show_id) p ON p.show_id = s.id
         WHERE s.status = 'active' AND {_d['show_real_sql']}
           AND COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0
           AND LEAST(s.show_date, s.load_in_date, s.load_out_date, p.a) <= %s
           AND GREATEST(s.show_date, s.load_in_date, s.load_out_date, p.b) >= %s
         ORDER BY s.name, s.id""", (day, day)).fetchall()
    for r in rows:
        # Same rule as the Home timeline: a day of the run, or the show date.
        show_day = str(r['show_date'] or '')[:10] == iso
        if iso not in _d['show_span_dates'](db, r) and not show_day:
            continue
        perfs = db.execute('SELECT perf_date, perf_time FROM show_performances WHERE show_id=%s',
                           (r['id'],)).fetchall()
        today = [p['perf_time'] for p in perfs if str(p['perf_date'] or '')[:10] == iso]
        if show_day and not any(p['perf_date'] for p in perfs):
            # No dated performance: the show date is the performance day.
            today = [p['perf_time'] for p in perfs if p['perf_time']] or [r['show_time']]
        times = [t for t in (_d['fmt_time'](x) for x in today) if t]
        # The dark box means "do not print this day". It never hides a
        # performance from security.
        dark = not today and bool(db.execute(
            "SELECT 1 FROM schedule_meta WHERE show_id=%s AND field_key=%s AND field_value='1'",
            (r['id'], f'dark_day:{iso}')).fetchone())
        pm = (_d['pm_contacts_for_show'](db, r['id'], [iso]).get('days') or {}).get(iso)
        items = []
        if not dark:
            for s in secs:
                if s['check']:
                    has, text = s['check'](db, r, day)
                    items.append({'key': s['key'], 'has': bool(has), 'text': text})
        out.append({'show': dict(r), 'perf': bool(today), 'times': sorted(set(times)), 'dark': dark,
                    'pm': pm, 'items': items})
    out.sort(key=lambda e: (not e['perf'], not e['times'], e['times'][:1], (e['show']['name'] or '').lower()))
    return out


def _day_label(d):
    return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}, {d.year}"


def build(day, cfg, draft=False):
    """(subject, text, html, attachments, show count, busy) for one day; busy =
    a show or a section has something on that day. Opens and
    closes its own connection; the PDFs are made with none open. A document
    that can't be made is named in the e-mail, and never stops the rest."""
    db = _d['get_db']()
    try:
        shows = collect(db, day, cfg)
        secs = _active_sections(cfg)
        top, below = _day_blocks(db, day, secs)
        busy = bool(shows) or any(s['busy'](db, day) for s in secs if s.get('busy'))
    finally:
        db.close()
    by_key = {s['key']: s for s in SECTIONS}
    blocks, files, size = [], [], 0
    for e in shows:
        show, lines = e['show'], []
        if show.get('venue'):
            lines.append(f"Venue: {show['venue']}")
        lines.append('Dark day: nothing scheduled' if e['dark'] else
                     f"Performance: {', '.join(e['times'])}" if e['times'] else
                     'Performance: no time entered' if e['perf'] else 'No performance this day')
        if e['pm']:
            bits = [e['pm'].get('name'), e['pm'].get('phone')]
            lines.append('Production manager: ' + ' · '.join(b for b in bits if b))
        for it in e['items']:
            attach = by_key[it['key']]['attach']
            if not it['has'] or not attach:
                lines.append(it['text'])
                continue
            try:
                f = attach(show, day, draft)
            except db_adapter.DatabaseUnavailable:
                raise
            except Exception as ex:
                _d['syslog_logger'].error(
                    f"SECURITY_RUNDOWN_ITEM_FAILED show_id={show['id']} section={it['key']} "
                    f"error={type(ex).__name__}")
                lines.append(f"{it['text']}: NOT attached, the file could not be made")
                continue
            if size + len(f['data']) > MAX_ATTACH_BYTES:
                lines.append(f"{it['text']}: NOT attached, the e-mail would be too large")
                continue
            size += len(f['data'])
            files.append({k: f[k] for k in ('filename', 'data', 'mimetype')})
            note = f" {f['note']}" if f.get('note') else ''
            lines.append(f"{it['text']}{note}: attached")
        blocks.append({'heading': show['name'] or f"Show #{show['id']}", 'items': lines})
    n = len(shows)
    count = f"{n} {'show' if n == 1 else 'shows'}" if n else 'No shows'
    text, html = _d['mail'](
        f'Security rundown — {_day_label(day)}', eyebrow='Daily security rundown',
        intro=('This is a test. The production schedules are drafts.' if draft else '')
              or (f'{count} on this day.' if n else 'There are no shows on this day.'),
        blocks=top + blocks + below,
        note=f"📎 {len(files)} {'file' if len(files) == 1 else 'files'} attached" if files else '')
    subject = f"3·2·1→Theater | Security rundown | {_day_label(day)} | {count}"
    return ('[Test] ' if draft else '') + subject, text, html, uniquify(files), n, busy


def uniquify(files):
    """Two shows of the same name must not send two files of one name."""
    seen = {}
    for f in files:
        k = f['filename'].lower()
        seen[k] = seen.get(k, 0) + 1
        if seen[k] > 1:
            stem, dot, ext = f['filename'].rpartition('.')
            f['filename'] = f"{stem or ext}_{seen[k]}{dot}{ext if stem else ''}"
    return files


# ── the daily send ────────────────────────────────────────────────────────────

def _slot(cfg, now):
    """The latest send time at or before `now`."""
    s = datetime.combine(now.date(), _parse_time(cfg['time']))
    return s if s <= now else s - timedelta(days=1)


def _next_send(db, cfg, now):
    """When the next rundown goes out, or None while it is off."""
    if not cfg['enabled']:
        return None
    s = _slot(cfg, now)
    row = db.execute('SELECT status, attempts FROM security_rundown_log WHERE send_date=%s',
                     (s.date(),)).fetchone()
    due = now - s < WINDOW and not (cfg['since'] and s < cfg['since'])
    if due and (not row or (row['status'] == 'failed' and row['attempts'] < MAX_ATTEMPTS)):
        return s
    s += timedelta(days=1)
    # A time moved to later on a day that already had its rundown.
    if db.execute('SELECT 1 FROM security_rundown_log WHERE send_date=%s', (s.date(),)).fetchone():
        s += timedelta(days=1)
    return s


def tick(now=None):
    """Scheduler job, every 5 minutes. See SENDING RULES above."""
    if not _d['am_i_leader']():
        return
    now = now or datetime.now()
    try:
        cfg = settings()
        if cfg['enabled']:
            _run(cfg, now)
    except db_adapter.DatabaseUnavailable as e:
        _d['syslog_logger'].error(f'SECURITY_RUNDOWN_SKIPPED reason=database_unavailable error={e}')


def _run(cfg, now):
    slot = _slot(cfg, now)
    if now - slot >= WINDOW or (cfg['since'] and slot < cfg['since']):
        return
    day = slot.date() + timedelta(days=cfg['day_offset'])
    db = _d['get_db']()
    try:
        row = db.execute(f"""
            INSERT INTO security_rundown_log (send_date, rundown_date, status, attempts)
            VALUES (%s, %s, 'preparing', 1)
            ON CONFLICT (send_date) DO UPDATE
               SET status = 'preparing', attempts = security_rundown_log.attempts + 1,
                   rundown_date = EXCLUDED.rundown_date, message = NULL,
                   updated_at = CURRENT_TIMESTAMP
             WHERE security_rundown_log.attempts < {MAX_ATTEMPTS}
               AND (security_rundown_log.status = 'failed'
                    OR (security_rundown_log.status = 'preparing' AND
                        security_rundown_log.updated_at < NOW() - INTERVAL '{STUCK_MIN} minutes'))
            RETURNING attempts""", (slot.date(), day)).fetchone()
        db.commit()
    finally:
        db.close()
    if not row:
        return
    mine = row['attempts']

    def _set(status, message='', **kw):
        """Move this run's row on; False when another run has taken it."""
        db = _d['get_db']()
        try:
            ok = db.execute(
                'UPDATE security_rundown_log SET status=%s, message=%s, '
                'shows=COALESCE(%s, shows), recipients=COALESCE(%s, recipients), '
                'updated_at=CURRENT_TIMESTAMP WHERE send_date=%s AND attempts=%s RETURNING 1',
                (status, message[:500], kw.get('shows'), kw.get('recipients'),
                 slot.date(), mine)).fetchone()
            db.commit()
            return bool(ok)
        finally:
            db.close()

    try:
        with _d['app'].app_context():
            subject, text, html, files, n, busy = build(day, cfg)
        if not busy and not cfg['send_empty']:
            _set('skipped', 'There were no shows on this day.', shows=0, recipients=0)
            _d['syslog_logger'].info(f'SECURITY_RUNDOWN_EMPTY date={day}')
            return
        db = _d['get_db']()
        try:
            to = _recipients(db, cfg)
        finally:
            db.close()
        if not to:
            _set('failed', 'There are no recipients with an e-mail address.', shows=n, recipients=0)
            _d['syslog_logger'].error(f'SECURITY_RUNDOWN_FAILED date={day} reason=no_recipients')
            return
    except db_adapter.DatabaseUnavailable:
        raise           # the row stays 'preparing' and is retaken
    except Exception as e:
        _d['app'].logger.exception('Security rundown failed')
        _d['syslog_logger'].error(f'SECURITY_RUNDOWN_FAILED date={day} attempt={mine} '
                                  f'error={type(e).__name__}')
        _set('failed', f'The system could not make the rundown ({type(e).__name__}).')
        return
    if not _set('sending', shows=n, recipients=len(to)):
        return
    outcome = {}
    try:
        ok, msg = _d['send_email'](
            subject=subject, recipients=to, body_text=text, body_html=html, attachments=files,
            error_context={'purpose': 'security_rundown', 'triggered_by': 'system',
                           'outcome': outcome})
    except Exception as e:
        # Unknown how far it got: leave the claim ('sending'), never mail twice.
        _d['app'].logger.exception('Security rundown send crashed')
        _d['syslog_logger'].error(f'SECURITY_RUNDOWN_FAILED date={day} attempt={mine} '
                                  f'stage=send error={type(e).__name__}')
        return
    if not ok and outcome.get('uncertain'):
        # The connection failed during the send: the mail may have gone out.
        _set('stopped', 'The mail server did not confirm the send, so the system does not send '
                        f'it again. Look at the sent mail in Settings → Email. ({msg})')
    else:
        _set('sent' if ok else 'failed', '' if ok else str(msg))
    _d['syslog_logger'].log(
        20 if ok else 40,
        f"SECURITY_RUNDOWN_{'SENT' if ok else 'FAILED'} date={day} shows={n} files={len(files)} "
        f"recipients={len(to)} attempt={mine}")


# ── Settings → Security ───────────────────────────────────────────────────────

def _bad(msg, code=400):
    return jsonify({'success': False, 'error': msg}), code


def _page_view():
    return render_template('security_settings.html', user=_d['get_current_user']())


def _state():
    cfg, now = settings(), datetime.now()
    db = _d['get_db']()
    try:
        people = _d['audience_people'](db)
        nxt = _next_send(db, cfg, now)
        log = db.execute(f"""
            SELECT send_date, rundown_date, shows, recipients, message,
                   CASE WHEN status IN ('preparing', 'sending')
                         AND updated_at < NOW() - INTERVAL '{STUCK_MIN} minutes'
                        THEN 'stopped' ELSE status END AS status,
                   updated_at::timestamptz AS at
              FROM security_rundown_log ORDER BY send_date DESC LIMIT 14""").fetchall()
    finally:
        db.close()
    counts = {}
    for p in people:
        counts[p['group']] = counts.get(p['group'], 0) + 1
    out = dict(cfg)
    out.pop('since')
    return {
        'settings': out, 'today': now.date().isoformat(),
        'next_send': nxt.strftime('%Y-%m-%dT%H:%M') if nxt else None,
        'sections': [{'key': s['key'], 'label': s['label'], 'hint': s['hint'],
                      'available': bool(s['available']())} for s in SECTIONS],
        'groups': [{'key': k, 'label': lbl, 'count': counts.get(k, 0)}
                   for k, lbl in _d['audience_groups']],
        'people': [{'id': p['id'], 'name': p['name'], 'group': p['group'],
                    'has_email': bool(p['email'])} for p in people],
        'log': [{'send_date': r['send_date'].isoformat(),
                 'rundown_date': r['rundown_date'].isoformat(),
                 'status': r['status'], 'shows': r['shows'], 'recipients': r['recipients'],
                 'message': r['message'] or '', 'at': r['at'].isoformat()} for r in log],
    }


def _get_view():
    return jsonify(_state())


def _save_view():
    """Partial save: only the keys in the body."""
    body, vals = _d['json_obj'](), {}
    for k in ('enabled', 'send_empty'):
        if k in body:
            if not isinstance(body[k], bool):
                return _bad('The setting is not correct.')
            vals[k] = '1' if body[k] else '0'
    if 'time' in body:
        t = _parse_time(body['time'])
        if not t:
            return _bad('Enter the send time as HH:MM.')
        vals['time'] = t.strftime('%H:%M')
    if 'day_offset' in body:
        if body['day_offset'] not in (0, 1):
            return _bad('The day is not correct.')
        vals['day_offset'] = str(int(body['day_offset']))
    for k, known, what in (('sections', [s['key'] for s in SECTIONS], 'contents'),
                           ('groups', [g for g, _ in _d['audience_groups']], 'group')):
        if k in body:
            v = body[k]
            if not isinstance(v, list) or any(x not in known for x in v):
                return _bad(f'The {what} list is not correct.')
            vals[k] = json.dumps([x for x in known if x in v])
    if 'extra' in body:
        good, bad = _d['parse_extra'](str(body['extra'] or ''))
        if bad:
            return _bad('These addresses are not correct: ' + ', '.join(b[:80] for b in bad[:5]))
        if len(good) > MAX_EXTRA:
            return _bad(f'There are too many addresses (maximum {MAX_EXTRA}).')
        vals['extra'] = ', '.join(good)
    ids = None
    if 'recipients' in body:
        ids = body['recipients']
        if (not isinstance(ids, list) or len(ids) > MAX_PEOPLE
                or any(type(x) is not int for x in ids)):
            return _bad('The recipient list is not correct.')
    if not vals and ids is None:
        return _bad('Nothing to save.')
    before_cfg = settings()
    db = _d['get_db']()
    try:
        if ids is not None:
            # A picked account that was locked or deleted meanwhile drops out.
            ok = {p['id'] for p in _d['audience_people'](db)}
            vals['recipients'] = json.dumps(sorted({i for i in ids if i in ok}))
        new = dict(before_cfg)
        new.update({k: _json_list(vals[k]) for k in ('recipients', 'groups', 'sections') if k in vals})
        if 'extra' in vals:
            new['extra'] = _d['parse_extra'](vals['extra'])[0]
        on = vals['enabled'] == '1' if 'enabled' in vals else before_cfg['enabled']
        if on and not new['sections']:
            return _bad('Select a minimum of one document for the rundown.')
        if on and not _recipients(db, new):
            return _bad('Select a minimum of one recipient with an e-mail address.')
        before = _d['settings_values'](db, [PREFIX + k for k in vals])
        for k, v in vals.items():
            _d['put_app_setting'](db, PREFIX + k, v)
        if (on and not before_cfg['enabled']) or vals.get('time', before_cfg['time']) != before_cfg['time']:
            # A time already past today does not send at once: it starts tomorrow.
            _d['put_app_setting'](db, PREFIX + 'since', datetime.now().isoformat(timespec='seconds'))
        _d['audit_settings_save'](db, before, detail='daily security rundown',
                                  defaults={PREFIX + k: v for k, v in DEFAULTS.items()})
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f"SETTINGS_CHANGE key=security_rundown by={session.get('username')}")
    return jsonify(dict(_state(), success=True))


def _day_arg(raw):
    """The day asked for, else the day the next rundown would cover."""
    if raw:
        try:
            d = date.fromisoformat(str(raw))
        except ValueError:
            return None
        return d if 2000 <= d.year <= 2100 else None
    return date.today() + timedelta(days=settings()['day_offset'])


def _preview_view():
    day = _day_arg(request.args.get('date'))
    if not day:
        return _bad('The date is not correct.')
    db = _d['get_db']()
    try:
        cfg = settings()
        shows = collect(db, day, cfg)
        top, below = _day_blocks(db, day, _active_sections(cfg))
    finally:
        db.close()
    return jsonify({'date': day.isoformat(), 'top_blocks': top, 'day_blocks': below, 'shows': [
        {'id': e['show']['id'], 'name': e['show']['name'], 'venue': e['show']['venue'] or '',
         'perf': e['perf'], 'times': e['times'], 'dark': e['dark'], 'pm': (e['pm'] or {}).get('name') or '',
         'items': [{'has': i['has'], 'text': i['text']} for i in e['items']]} for e in shows]})


def _test_view():
    """Mail the rundown of one day to the admin who asked, and nobody else.
    Schedules go as drafts, so a test never issues a version."""
    day = _day_arg(_d['json_obj']().get('date'))
    if not day:
        return _bad('The date is not correct.')
    db = _d['get_db']()
    try:
        me = [p['email'] for p in _d['audience_people'](db) if p['id'] == session.get('user_id')]
    finally:
        db.close()
    if not me or not me[0]:
        return _bad('Your account has no confirmed e-mail address. Add one in Settings → Users.')
    subject, text, html, files, n, _busy = build(day, settings(), draft=True)
    ok, msg = _d['send_email'](
        subject=subject, recipients=me, body_text=text, body_html=html, attachments=files,
        error_context={'purpose': 'security_rundown', 'triggered_by': session.get('user_id')})
    _d['syslog_logger'].info(f"SECURITY_RUNDOWN_TEST date={day} shows={n} files={len(files)} "
                             f"ok={int(bool(ok))} by={session.get('username')}")
    if not ok:
        return _bad(str(msg), 502)
    return jsonify({'success': True, 'message': f'The system sent the test to your e-mail address '
                                                f'({n} shows, {len(files)} files).'})


def register(app, **deps):
    """deps: get_db, admin_required, am_i_leader, module_enabled,
    get_app_setting, put_app_setting, settings_values, audit_settings_save,
    json_obj, syslog_logger, get_current_user, audience_groups,
    audience_people, parse_extra,
    mail, send_email, show_real_sql, show_span_dates, pm_contacts_for_show,
    fmt_time, schedule_pdf(show_id, draft), signin_pdf(show_id),
    fire_watch_days(db, day[, days]) -> [(date, [line, …])]."""
    _d.update(deps, app=app)
    adm = deps['admin_required']
    for rule, name, fn, methods in (
            ('/settings/security', 'security_settings_page', _page_view, ['GET']),
            ('/settings/security/rundown', 'security_rundown_get', _get_view, ['GET']),
            ('/settings/security/rundown', 'security_rundown_save', _save_view, ['POST']),
            ('/settings/security/rundown/preview', 'security_rundown_preview', _preview_view, ['GET']),
            ('/settings/security/rundown/test', 'security_rundown_test', _test_view, ['POST'])):
        app.add_url_rule(rule, name, adm(fn), methods=methods)
