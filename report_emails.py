# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Weekly e-mail of a saved report (3.107.0) — SANDBOXED module.

The owner of a saved report picks a day, a time and people; each week every
one of them gets the report as an e-mail (summary, first rows, full PDF).

RULES
  * PERMISSIONS ARE THE RECIPIENT'S, never the owner's. The report runs once
    per kind of access among the recipients (`render` dep: a request context
    signed in as that person), through the tab's own view function and gate.
    A person who cannot open the tab at send time gets nothing.
  * The owner must still be able to open the report; else nobody gets it.
  * One e-mail per person, so no one sees who else gets it.
  * `tick()` runs every 5 minutes, leader-gated, and acts from the send time
    until WINDOW later. `saved_report_email_log` has one row per report, send
    date and person. The row is claimed ('sending') before the send and never
    taken again from there: a crash means no mail, never two. A definite
    failure is tried again, at most MAX_ATTEMPTS times. A connection that
    fails during the send ('stopped') may have delivered: not tried again.
  * `since` = when the schedule was turned on or its day / time changed. A
    send time before it is never acted on, so that save cannot mail at once.
    Then a person skipped or failed that day can be tried at the new time; a
    person who got the report that day does not get it again.
  * The claim reads the schedule again: turned off, moved, or without this
    person since the run began = no mail.
  * The owner sees a plain reason only (`reason` dep). The mail server's own
    text can hold an address; it is in the admin e-mail log.
  * No connection is held while a report is made or mail is sent.

Never imports app.py: one `register(app, **deps)`. It owns
`saved_report_emails` and `saved_report_email_log`.
"""
import json
import re
from datetime import datetime, timedelta

from flask import jsonify, session

import db_adapter

WINDOW = timedelta(hours=3)
MAX_ATTEMPTS = 3
MAX_PEOPLE = 25
MAIL_ROWS = 15          # rows of a table printed in the e-mail itself
MAIL_COLS = 6
MAIL_TABLES = 2
DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
COLS = ('enabled', 'weekday', 'send_time', 'recipients', 'skip_empty')

_d = {}


# ── the schedule ──────────────────────────────────────────────────────────────

def _ids(raw):
    try:
        v = json.loads(raw or '[]')
    except ValueError:
        return []
    return [x for x in v if type(x) is int] if isinstance(v, list) else []


def _slot(cfg, now):
    """The latest send time at or before `now`."""
    h, m = (int(x) for x in cfg['send_time'].split(':'))
    s = (now - timedelta(days=(now.weekday() - cfg['weekday']) % 7)).replace(
        hour=h, minute=m, second=0, microsecond=0)
    return s if s <= now else s - timedelta(days=7)


def _due(cfg, now):
    """The send time to act on now, or None."""
    if not cfg['enabled']:
        return None
    s = _slot(cfg, now)
    return s if now - s < WINDOW and not (cfg['since'] and s < cfg['since']) else None


def states(db, report_ids):
    """{report_id: schedule + next and last send} for the owner's list."""
    if not report_ids:
        return {}
    last, final = {}, {}
    for r in db.execute("""
            SELECT l.report_id, l.send_date, l.status, l.message, COUNT(*) AS n
              FROM saved_report_email_log l
              JOIN (SELECT report_id, MAX(send_date) AS d FROM saved_report_email_log
                     WHERE report_id = ANY(%s) GROUP BY report_id) x
                ON x.report_id = l.report_id AND x.d = l.send_date
             GROUP BY 1, 2, 3, 4 ORDER BY 3, 4""", (report_ids,)).fetchall():
        e = last.setdefault(r['report_id'], {'date': r['send_date'].isoformat(), 'sent': 0, 'other': []})
        if r['status'] == 'sent':
            e['sent'] += int(r['n'])
        else:
            e['other'].append({'status': r['status'], 'count': int(r['n']), 'message': r['message'] or ''})
    # Who can get nothing more on that last day (same rule as `done` in _run).
    for r in db.execute(f"""
            SELECT report_id, user_id, send_date FROM saved_report_email_log
             WHERE report_id = ANY(%s) AND NOT (status = 'failed' AND attempts < {MAX_ATTEMPTS})""",
                        (report_ids,)).fetchall():
        if r['send_date'].isoformat() == last[r['report_id']]['date']:
            final.setdefault(r['report_id'], set()).add(r['user_id'])
    now, out = datetime.now(), {}
    for c in db.execute('SELECT * FROM saved_report_emails WHERE report_id = ANY(%s)',
                        (report_ids,)).fetchall():
        nxt, mine = None, last.get(c['report_id'])
        if c['enabled']:
            s = _due(c, now) or _slot(c, now) + timedelta(days=7)
            if (mine and mine['date'] >= s.date().isoformat()
                    and set(_ids(c['recipients'])) <= final.get(c['report_id'], set())):
                s += timedelta(days=7)
            nxt = s.strftime('%Y-%m-%dT%H:%M')
        out[c['report_id']] = {
            'enabled': bool(c['enabled']), 'weekday': c['weekday'], 'time': c['send_time'],
            'recipients': _ids(c['recipients']), 'skip_empty': bool(c['skip_empty']),
            'next_send': nxt, 'last': mine}
    return out


# ── the e-mail ────────────────────────────────────────────────────────────────

def _build(report, r, pdf, owner_name, mine, test=False):
    """(subject, text, html, attachments) of one rendered report."""
    blocks = []
    if r['filters']:
        blocks.append({'heading': 'Filters', 'items': r['filters']})
    if r['range_note']:
        blocks.append({'heading': 'Shows with days that are not in these dates',
                       'text': '; '.join(r['range_note'])})
    cut = False
    with_rows = [t for t in r['tables'] if t['total']]
    for t in with_rows[:MAIL_TABLES]:
        keep = [i for i in range(len(t['cols'])) if i not in t['text_cols']][:MAIL_COLS]
        rows = t['rows'][:MAIL_ROWS]
        more = t['total'] > len(rows)
        cut = cut or more or len(keep) < len(t['cols'])
        blocks.append({
            'heading': t['title'] + (f" (first {len(rows)} of {t['total']})" if more else ''),
            'table': {'columns': [t['cols'][i][0] for i in keep],
                      'align': ['r' if t['cols'][i][1] else 'l' for i in keep],
                      'rows': [[row[i] for i in keep] for row in rows]}})
    if not with_rows:
        blocks.append({'text': 'There is nothing in this report for these filters.'})
    cut = cut or len(with_rows) > MAIL_TABLES
    path = f"/reports?saved={report['id']}" if mine else f"/reports?tab={report['tab']}"
    who = 'you' if mine else owner_name
    text, html = _d['mail'](
        report['name'], eyebrow='Weekly report',
        intro=('This is a test. ' if test else '') + f"{r['title']}."
              + (' The attached PDF has the full report.' if cut else ''),
        facts=r['cards'], blocks=blocks,
        button=('Open Reports', _d['mail_url'](path)),
        note=(f'Set up by {who}. To change or stop this e-mail, '
              + ('go to Reports → Saved ▾ → Manage…' if mine else f'speak to {owner_name}.')))
    stem = re.sub(r'[^A-Za-z0-9]+', '_', report['name']).strip('_') or 'report'
    subject = f"{'[Test] ' if test else ''}3·2·1→Theater | {report['name']} | {datetime.now():%Y-%m-%d}"
    return subject, text, html, [{'filename': f'{stem}_{datetime.now():%Y-%m-%d}.pdf', 'data': pdf,
                                  'mimetype': 'application/pdf'}]


# ── the weekly send ───────────────────────────────────────────────────────────

def tick(now=None):
    """Scheduler job, every 5 minutes. See RULES above."""
    if not _d['am_i_leader']():
        return
    now = now or datetime.now()
    try:
        db = _d['get_db']()
        try:
            due = [(dict(c), s) for c in db.execute(
                'SELECT * FROM saved_report_emails WHERE enabled = 1 ORDER BY report_id').fetchall()
                for s in (_due(c, now),) if s]
        finally:
            db.close()
        for cfg, slot in due:
            try:
                with _d['app'].app_context():
                    _run(cfg, slot.date())
            except db_adapter.DatabaseUnavailable:
                raise
            except Exception as e:      # one bad report must not stop the others
                _d['app'].logger.exception('Weekly report e-mail failed')
                _d['syslog_logger'].error(f"REPORT_EMAIL_FAILED id={cfg['report_id']} "
                                          f'error={type(e).__name__}')
    except db_adapter.DatabaseUnavailable as e:
        _d['syslog_logger'].error(f'REPORT_EMAIL_SKIPPED reason=database_unavailable error={e}')


def _claim(cfg, day, uid, status, message=''):
    """Take this person's row for this send; False when it is not free, or
    when the schedule no longer has this send for this person."""
    rid = cfg['report_id']
    db = _d['get_db']()
    try:
        row = db.execute(f"""
            INSERT INTO saved_report_email_log (report_id, send_date, user_id, status, message)
            SELECT %s, %s, %s, %s, %s WHERE EXISTS (
                SELECT 1 FROM saved_report_emails
                 WHERE report_id = %s AND enabled = 1 AND weekday = %s AND send_time = %s
                   AND recipients::jsonb @> to_jsonb(%s::int))
            ON CONFLICT (report_id, send_date, user_id) DO UPDATE
               SET status = EXCLUDED.status, message = EXCLUDED.message,
                   attempts = saved_report_email_log.attempts + 1, updated_at = CURRENT_TIMESTAMP
             WHERE saved_report_email_log.status = 'failed'
               AND saved_report_email_log.attempts < {MAX_ATTEMPTS}
            RETURNING 1""", (rid, day, uid, status, message[:500], rid, cfg['weekday'],
                             cfg['send_time'], uid)).fetchone()
        db.commit()
        return bool(row)
    finally:
        db.close()


def _finish(rid, day, uid, status, message=''):
    db = _d['get_db']()
    try:
        db.execute('UPDATE saved_report_email_log SET status = %s, message = %s, '
                   'updated_at = CURRENT_TIMESTAMP '
                   'WHERE report_id = %s AND send_date = %s AND user_id = %s',
                   (status, message[:500], rid, day, uid))
        db.commit()
    finally:
        db.close()


def _run(cfg, day):
    rid = cfg['report_id']
    db = _d['get_db']()
    try:
        report = db.execute('SELECT id, user_id, name, tab, view_json FROM saved_reports '
                            'WHERE id = %s', (rid,)).fetchone()
        done = {r['user_id']: r['status'] for r in db.execute(
            "SELECT user_id, status FROM saved_report_email_log WHERE report_id = %s AND send_date = %s "
            f"AND NOT (status = 'failed' AND attempts < {MAX_ATTEMPTS})", (rid, day)).fetchall()}
        todo = [u for u in _ids(cfg['recipients']) if u not in done]
        if not report or not todo:
            return
        people = {p['id']: p for p in _d['people'](db, report['tab'])}
        rows = {r['id']: r for r in db.execute(
            f"SELECT username, {_d['user_cols']} FROM users WHERE id = ANY(%s)", (todo,)).fetchall()}
        # An account deleted since it was picked has no row to log against.
        todo = [u for u in todo if u in rows]
        sent_to = {(p['email'] or '').lower() for i, p in people.items()
                   if done.get(i) in ('sent', 'sending', 'stopped')}
    finally:
        db.close()
    owner = people.get(report['user_id'])
    if not owner or not owner['can_open']:
        for uid in todo:
            _claim(cfg, day, uid, 'skipped', 'The owner of the report cannot open it at this time.')
        _d['syslog_logger'].warning(f'REPORT_EMAIL_SKIPPED id={rid} date={day} reason=owner_access')
        return
    cache, counts = {}, {}
    for uid in todo:
        p = people.get(uid)
        addr = (p or {}).get('email') or ''
        why = ('This person cannot open the report at this time.' if not p or not p['can_open'] else
               'This person has no confirmed e-mail address.' if not addr else
               'A different account has the same e-mail address.' if addr.lower() in sent_to else '')
        got = None
        if not why:
            key = _d['access_key'](rows[uid])
            if key not in cache:
                try:
                    cache[key] = _d['render'](report, rows[uid], owner['name'])
                except db_adapter.DatabaseUnavailable:
                    raise
                except Exception as e:
                    _d['app'].logger.exception('Weekly report e-mail: the report failed')
                    cache[key] = e
            got = cache[key]
            if isinstance(got, Exception):
                _claim(cfg, day, uid, 'failed',
                       f'The system could not make the report ({type(got).__name__}).')
                counts['failed'] = counts.get('failed', 0) + 1
                continue
            if got is None:
                why = 'This report is not available at this time.'
            elif cfg['skip_empty'] and not any(t['total'] for t in got[0]['tables']):
                why = 'The report had no rows.'
        if why:
            _claim(cfg, day, uid, 'skipped', why)
            counts['skipped'] = counts.get('skipped', 0) + 1
            continue
        subject, text, html, files = _build(report, *got, owner['name'], uid == report['user_id'])
        if not _claim(cfg, day, uid, 'sending'):
            continue
        sent_to.add(addr.lower())
        outcome = {}
        try:
            ok, msg = _d['send_email'](
                subject=subject, recipients=[addr], body_text=text, body_html=html, attachments=files,
                error_context={'purpose': 'report_email', 'triggered_by': 'system', 'outcome': outcome})
        except Exception as e:
            # Unknown how far it got: leave the claim ('sending'), never mail twice.
            _d['app'].logger.exception('Weekly report e-mail: the send crashed')
            _d['syslog_logger'].error(f'REPORT_EMAIL_FAILED id={rid} date={day} user={uid} '
                                      f'stage=send error={type(e).__name__}')
            continue
        if not ok and outcome.get('uncertain'):
            status, msg = 'stopped', ('The mail server did not confirm the send, so the system does '
                                      'not send it again.')
        else:
            status, msg = ('sent', '') if ok else ('failed', _d['reason'](msg))
        if status == 'failed':
            sent_to.discard(addr.lower())
        _finish(rid, day, uid, status, msg)
        counts[status] = counts.get(status, 0) + 1
    if counts:
        _d['syslog_logger'].log(
            40 if counts.get('failed') or counts.get('stopped') else 20,
            f'REPORT_EMAIL_RUN id={rid} tab={report["tab"]} date={day} '
            + ' '.join(f'{k}={v}' for k, v in sorted(counts.items())))


# ── routes (the owner's own reports only) ─────────────────────────────────────

def _bad(msg, code=400):
    return jsonify({'error': msg}), code


def _mine(db, rid, lock=False):
    return db.execute('SELECT id, user_id, name, tab, view_json FROM saved_reports '
                      'WHERE id = %s AND user_id = %s' + (' FOR UPDATE' if lock else ''),
                      (rid, session['user_id'])).fetchone()


def _save_view(rid):
    """PUT the whole schedule: {enabled, weekday, time, recipients, skip_empty}."""
    b = _d['json_obj']()
    t = re.fullmatch(r'([01]\d|2[0-3]):([0-5]\d)', str(b.get('time') or ''), re.ASCII)
    if not t:
        return _bad('Enter the send time as HH:MM.')
    if type(b.get('weekday')) is not int or not 0 <= b['weekday'] <= 6:
        return _bad('Select a day.')
    if not isinstance(b.get('enabled'), bool) or not isinstance(b.get('skip_empty', False), bool):
        return _bad('The setting is not correct.')
    ids = b.get('recipients')
    if not isinstance(ids, list) or any(type(x) is not int for x in ids):
        return _bad('The recipient list is not correct.')
    db = _d['get_db']()
    try:
        report = _mine(db, rid, lock=True)
        if not report:
            return _bad('Saved report not found.', 404)
        ok = {p['id'] for p in _d['people'](db, report['tab']) if p['can_open'] and p['email']}
        # A person who lost access or the address since the list loaded drops out.
        ids = sorted({i for i in ids if i in ok})
        if len(ids) > MAX_PEOPLE:
            return _bad(f'Select a maximum of {MAX_PEOPLE} persons.')
        if b['enabled'] and not ids:
            return _bad('Select a minimum of one person with an e-mail address.')
        new = {'enabled': int(b['enabled']), 'weekday': b['weekday'], 'send_time': t.group(0),
               'recipients': json.dumps(ids), 'skip_empty': int(b.get('skip_empty', False))}
        old = db.execute('SELECT * FROM saved_report_emails WHERE report_id = %s', (rid,)).fetchone()
        old = {k: old[k] for k in COLS} if old else None
        # A change of people or of skip_empty keeps the send that is due.
        moved = not old or any(old[k] != new[k] for k in ('enabled', 'weekday', 'send_time'))
        if moved:
            db.execute("DELETE FROM saved_report_email_log WHERE report_id = %s AND send_date >= %s "
                       "AND status IN ('skipped', 'failed')", (rid, datetime.now().date()))
        if old != new:
            db.execute("""
                INSERT INTO saved_report_emails (report_id, enabled, weekday, send_time, recipients,
                                                 skip_empty, since)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (report_id) DO UPDATE
                   SET enabled = EXCLUDED.enabled, weekday = EXCLUDED.weekday,
                       send_time = EXCLUDED.send_time, recipients = EXCLUDED.recipients,
                       skip_empty = EXCLUDED.skip_empty,
                       since = CASE WHEN %s THEN EXCLUDED.since ELSE saved_report_emails.since END,
                       updated_at = CURRENT_TIMESTAMP""",
                       (rid, *(new[k] for k in COLS), datetime.now(), moved))
        _d['log_audit_save'](db, 'REPORT_EMAIL_EDIT', 'saved_report_email', rid,
                             before=old or {}, after=new, detail=report['name'])
        db.commit()
        state = states(db, [rid]).get(rid)
    finally:
        db.close()
    _d['syslog_logger'].info(f"REPORT_EMAIL_EDIT id={rid} on={new['enabled']} people={len(ids)} "
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'email': state})


def _test_view(rid):
    """Mail the report to its owner now, and to nobody else."""
    db = _d['get_db']()
    try:
        report = _mine(db, rid)
        if not report:
            return _bad('Saved report not found.', 404)
        me = next((p for p in _d['people'](db, report['tab']) if p['id'] == session['user_id']), None)
        row = db.execute(f"SELECT username, {_d['user_cols']} FROM users WHERE id = %s",
                         (session['user_id'],)).fetchone()
    finally:
        db.close()
    if not me or not me['can_open']:
        return _bad('You cannot open this report.', 403)
    if not me['email']:
        return _bad('Your account has no confirmed e-mail address.')
    got = _d['render'](report, row, me['name'])
    if got is None:
        return _bad('This report is not available at this time.', 409)
    subject, text, html, files = _build(report, *got, me['name'], True, test=True)
    ok, msg = _d['send_email'](
        subject=subject, recipients=[me['email']], body_text=text, body_html=html, attachments=files,
        error_context={'purpose': 'report_email', 'triggered_by': session['user_id']})
    _d['syslog_logger'].info(f"REPORT_EMAIL_TEST id={rid} ok={int(bool(ok))} by={session.get('username')}")
    if not ok:
        return _bad(f"The system could not send the e-mail: {_d['reason'](msg)}", 502)
    return jsonify({'success': True, 'message': 'The system sent the report to your e-mail address.'})


def register(app, **deps):
    _d.update(deps, app=app)
    guard = deps['reports_required']
    base = '/api/reports/saved/<int:rid>/email'
    app.add_url_rule(base, 'saved_report_email_save', guard(_save_view), methods=['PUT'])
    app.add_url_rule(base + '/test', 'saved_report_email_test',
                     deps['rate_limit']('6 per minute')(guard(_test_view)), methods=['POST'])
