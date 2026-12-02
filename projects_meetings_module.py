# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""Projects → Meetings (3.75.0) — a project's meetings: one-off or a
recurring series, attendees (members and project contacts), a live agenda
built from tasks and free text, the meeting's own rich-text note, action
items (ordinary tasks that carry `meeting_id`) and, optionally, AI-suggested
action items.

SANDBOXED like its siblings: never imports app.py. projects_module.register()
imports this file and calls `register(app, core)` after the docs module;
everything from app.py arrives through `core.d`. Every route follows the
module's conventions — `@core.wrap` views taking (db, uid, pid, …),
`core.ctx()` as the one door (lock=True on EVERY write), then
writes → `core.touch` → `core.activity` (entity 'meeting', the detail quotes
the title, never note text) → commit → `core.syslog('PM_MEETING_…', ids)`.
Endpoint names start `pm_`, urls live under /api/projects/<pid>/meetings.

The rules this file protects (they are the owner's decisions)
- A MEETING IS NOT A TASK. Like markers, meetings never enter dependencies,
  conflicts, shift plans, due / overdue alerts, My Work task counts or task
  counts. The only bridge is `pm_tasks.meeting_id` (an action item came from
  this meeting) and agenda rows that NAME a task — neither changes the task.
- WHO MAY DO WHAT. Creating, editing, cancelling, holding, deleting a
  meeting and changing its agenda's STRUCTURE need 'edit' (owner, editor,
  admin support). The meeting's NOTES and an agenda item's discussion
  `notes` need 'contribute': ANY member, viewers included (the owner's
  call) — never a read-only account, never an archived project. Making a
  task from the notes is a normal task create ('edit').
- NOTHING TYPED IS LOST. Deleting a meeting never deletes its note: the
  note becomes an ordinary note titled "<meeting> — <date>"; action-item
  tasks stay (their meeting_id goes NULL). Agenda notes are saved with a
  base check (409 with the current text when someone saved in between).
- SERIES are materialized: a series row is the template, every occurrence
  is a real pm_meetings row (≤ LIMITS['series_occurrences'], all or
  nothing). "This and following" edits skip occurrences that were edited on
  their own (detached), are held or cancelled, or already have note text;
  a date change always detaches. Monthly = the same Nth weekday as the
  start date; a month without that weekday (a 5th Friday) is skipped.
- PRIVATE. Child rows are always read `AND project_id = %s`. Syslog gets
  verbs + integer ids only; there is NO `log_audit` call. Notifications go
  through `core.notify` (members with access only, the actor never) with
  keys `pm:<pid>:m:<mid>` (a meeting), `pm:<pid>:ms:<sid>` (a new series),
  `pm:<pid>:m:<mid>:ai` (AI suggestions ready); deleting a meeting
  withdraws every unread one under its key. No calendar invites, no e-mail.
- AI ACTION ITEMS (optional, Settings → AI on): project text stays OUT of
  ai_jobs. The job payload is {pid, mid}; ai_module's executor reads the
  note through `meeting_ai_input()` and writes back through
  `meeting_ai_store()` — both SESSION-FREE (they run on a worker thread):
  they re-check the module switch, never call ctx(), and the store is a
  conditional UPDATE on `ai_job_id` (a newer request, a cleared list or a
  deleted meeting turns a late answer into a no-op; a re-run is an
  idempotent overwrite). Suggestions never create anything: each is a
  pre-filled "Make task" a person accepts.
- GETs never lock and never write.
- TEAMS / ONLINE INFO (3.76.0). `online_info` (meeting + series template)
  is the Teams block pasted from the Outlook invite, kept as plain text
  (control characters but newline / tab dropped, ≤ _ONLINE_MAX). Location
  stays the room. `parse_online_info()` is THE parser (pure): the ONLY
  link it ever yields is an https Teams join url on the host allow-list
  (Safe Links unwrapped and re-checked); every other url stays plain text.
  The text is project data for anyone who can view the meeting — and it
  never reaches syslog, activity, notifications, search, the summary PDF or
  the AI input. The bundle carries only `has_online` + the parsed
  `join_url`; the full text and the parsed fields ride on the detail GET.
"""

import json
import re
import sys
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

from flask import jsonify, request

import db_adapter

core = None             # the namespace projects_module.register() built (set by register)

_NOT_FOUND = 'Not found.'
_STATUSES = ('scheduled', 'held', 'cancelled')
_FREQS = ('weekly', 'biweekly', 'monthly')
_FREQ_LABEL = {'weekly': 'weekly', 'biweekly': 'every 2 weeks', 'monthly': 'monthly'}
_INCLUDE = ('due', 'overdue', 'blocked', 'conflict', 'unassigned', 'all_open')
_TIME_RE = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')
_LOCATION_MAX = 300
_ONLINE_MAX = 5000
_AGENDA_TEXT_MAX = 500
_AGENDA_NOTES_MAX = 2000
_GROUPS_MAX = 10
_WINDOW_MAX = 90
_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
_TASK_STATUS_LABEL = {'todo': 'To do', 'doing': 'In progress', 'blocked': 'Blocked', 'done': 'Done'}
# The meeting columns a "this and following" edit carries to later
# occurrences (never the date or the status: those belong to ONE meeting).
_FOLLOW_KEYS = ('title', 'start_time', 'end_time', 'location', 'online_info', 'show_id',
                'agenda_groups')
_MEETING_COLS = ('m.id, m.project_id, m.series_id, m.detached, m.title, m.meeting_date, m.start_time, '
                 'm.end_time, m.location, m.online_info, m.show_id, m.status, m.agenda_groups, m.held_by, '
                 'm.held_at::timestamptz AS held_tz, m.ai_job_id, m.ai_items_json, '
                 'm.ai_at::timestamptz AS ai_tz, m.ai_notes_rev, m.updated_name, '
                 'm.updated_at::timestamptz AS updated_tz')


def _refuse(code, message, **extra):
    return core.Refuse(code, message, **extra)


# ─── Small helpers ────────────────────────────────────────────────────────────

def _fmt_day(d):
    """'Sep 7, 2026' (English month names — never %b, it follows the locale)."""
    return f'{_MONTHS[d.month - 1]} {d.day}, {d.year}' if d else ''


def _same(old, new):
    """Is a validated value what the row already holds? (NULL text = '';
    the module's own rule, so an identical save changes nothing.)"""
    if isinstance(new, str):
        return (old or '') == new
    if isinstance(new, int) and not isinstance(new, bool):
        return (old or 0) == new
    return old == new


def _json_list(v):
    try:
        out = json.loads(v or '[]')
    except (TypeError, ValueError):
        return []
    return [x for x in out if isinstance(x, str)] if isinstance(out, list) else []


def _sibling():
    """projects_module itself (already loaded — it is what registered us),
    for the few shared helpers older `core` namespaces may not carry."""
    return sys.modules.get('projects_module')


def _task_groups(db, pid):
    """Every task group name of the project (THE rule lives in
    projects_module._task_groups; the local copy is the same SQL, used only
    if `core` doesn't export it)."""
    fn = getattr(core, 'task_groups', None) or getattr(_sibling(), '_task_groups', None)
    if fn:
        return fn(db, pid)
    names = {r['name'] for r in db.execute(
        "SELECT name FROM pm_task_groups WHERE project_id = %s AND name <> ''", (pid,)).fetchall()}
    names |= {r['group_name'] for r in db.execute(
        "SELECT DISTINCT group_name FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL "
        "AND group_name <> ''", (pid,)).fetchall()}
    return sorted(names, key=lambda n: (n.lower(), n))


def _conflict_ids(db, pid):
    """Task ids with a dependency conflict — THE conflict rule (accepted
    overlaps included) from projects_module, never re-derived here."""
    fn = getattr(core, 'conflict_map', None) or getattr(_sibling(), '_conflict_map', None)
    return set(fn(db, pid)) if fn else set()


def _link(pid, mid):
    return core.link(pid, 'meetings', meeting=mid)


def _time(v, field):
    """'' or 'HH:MM' (00:00–23:59). A meeting never runs past midnight."""
    if v is None or v == '':
        return ''
    if isinstance(v, str) and _TIME_RE.match(v.strip()):
        return v.strip()
    raise _refuse(400, f'{field} must look like HH:MM.')


def _id_list(v, field):
    """A JSON list of ids → distinct ints in the given order."""
    if v is None:
        return []
    if not isinstance(v, list):
        raise _refuse(400, f'{field} must be a list.')
    out = []
    for x in v:
        i = core.to_int(x, field)
        if i not in out:
            out.append(i)
    return out


def _title_with_date(title, d):
    """'<title> — <date>' within the title cap (the title part gives way)."""
    tail = f' — {_fmt_day(d)}'
    room = core.caps['title'] - len(tail)
    t = title if len(title) <= room else title[:max(1, room - 1)].rstrip() + '…'
    return t + tail


def _live_note(db, pid, mid):
    return db.execute(
        'SELECT id, rev, body_text FROM pm_notes WHERE project_id = %s AND meeting_id = %s '
        'AND deleted_at IS NULL', (pid, mid)).fetchone()


# ─── Teams / online meeting info (3.76.0) ─────────────────────────────────────

# Hosts a Teams join link may live on: exact, or (only the first) any
# sub-domain of it. Nothing else ever becomes a link.
_TEAMS_SUFFIX_HOSTS = ('teams.microsoft.com',)
_TEAMS_EXACT_HOSTS = ('teams.microsoft.com', 'teams.live.com', 'teams.microsoft.us',
                      'gov.teams.microsoft.us', 'dod.teams.microsoft.us')
_SAFELINKS_SUFFIX = '.safelinks.protection.outlook.com'
_URL_RE = re.compile(r'https?://[^\s<>"\'`]+', re.I)
_CTRL_RE = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')
_MEETING_ID_RE = re.compile(r'(?<![A-Za-z])Meeting\s+ID\s*:\s*(\d[\d ]{4,40}\d)', re.I)
_PASSCODE_RE = re.compile(r'Pass\s*code\s*:\s*([^\s<>]{1,64})', re.I)
_CONF_ID_RE = re.compile(r'(?:Phone\s+)?Conference\s+ID\s*:\s*(\d[\d ]{2,40}#?)', re.I)
# "+1 407-555-0100,,123456789# United States, Orlando" (Outlook may add a
# "<tel:…>" copy of the number right after it; it is removed first).
_DIAL_RE = re.compile(r'^\s*(\+\d[\d \-().]{5,24}\d(?:,{1,3}\d{1,20}#?)?)(?:\s+(.{0,80}))?\s*$')
_DIAL_MAX = 10


def _clean_online(v):
    """The pasted invite text: plain text ≤ _ONLINE_MAX, NUL / CR handled by
    clean_text, every other control character except newline and tab
    dropped (an Outlook paste can carry vertical tabs / form feeds)."""
    if isinstance(v, str):
        v = _CTRL_RE.sub('', v.replace('\r\n', '\n').replace('\r', '\n'))
    return core.clean_text(v, _ONLINE_MAX, 'Teams / online meeting')


def _teams_url(u):
    """`u` if it is an https Teams join url on the allow-list (no userinfo,
    default port), else ''."""
    if not u or len(u) > 2000 or any(ch.isspace() or ord(ch) < 32 or ch == '\\' for ch in u):
        return ''
    try:
        p = urlsplit(u)
        port = p.port
    except ValueError:
        return ''
    if p.scheme.lower() != 'https' or '@' in p.netloc or port not in (None, 443):
        return ''
    host = (p.hostname or '').lower().rstrip('.')
    if host in _TEAMS_EXACT_HOSTS or any(host.endswith('.' + h) for h in _TEAMS_SUFFIX_HOSTS):
        return u
    return ''


def _unwrap_safelink(u):
    """An Outlook Safe Links wrapper → the url it carries (decoded), else
    `u` unchanged. One level only; the result is re-validated by the caller."""
    try:
        p = urlsplit(u)
    except ValueError:
        return u
    host = (p.hostname or '').lower()
    if p.scheme.lower() == 'https' and host.endswith(_SAFELINKS_SUFFIX):
        vals = parse_qs(p.query).get('url')
        if vals:
            return vals[0].strip()
    return u


def parse_online_info(text):
    """THE parser of a meeting's pasted Teams block (pure, never raises):
    {provider 'teams' | '', join_url, meeting_id, passcode,
     dial: [{number, tel, label}], conference_id}. join_url is ONLY an https
    Teams url (Safe Links unwrapped, Outlook's <…> brackets dropped)."""
    out = {'provider': '', 'join_url': '', 'meeting_id': '', 'passcode': '', 'dial': [],
           'conference_id': ''}
    if not isinstance(text, str) or not text.strip():
        return out
    text = text[:_ONLINE_MAX * 2]
    for m in _URL_RE.finditer(text):
        u = m.group(0).rstrip('.,;:!?)]}>')
        u = _teams_url(_unwrap_safelink(u))
        if u:
            out['join_url'] = u
            break
    m = _MEETING_ID_RE.search(text)
    if m:
        out['meeting_id'] = ' '.join(m.group(1).split())
    m = _PASSCODE_RE.search(text)
    if m:
        out['passcode'] = m.group(1)
    m = _CONF_ID_RE.search(text)
    if m:
        out['conference_id'] = ' '.join(m.group(1).split())
    seen = set()
    for line in text.split('\n'):
        line = re.sub(r'<[^>\n]*>', ' ', line)
        m = _DIAL_RE.match(line)
        if not m:
            continue
        number = ' '.join(m.group(1).split())
        tel = ''.join(ch for ch in number if ch.isdigit() or ch in '+,')
        if tel in seen:
            continue
        seen.add(tel)
        out['dial'].append({'number': number, 'tel': 'tel:' + tel,
                            'label': ' '.join((m.group(2) or '').split())})
        if len(out['dial']) >= _DIAL_MAX:
            break
    if out['join_url'] or (out['meeting_id'] and re.search(r'\bteams\b', text, re.I)):
        out['provider'] = 'teams'
    return out


def _selftest():
    """python3 -c 'import projects_meetings_module as m; m._selftest()'"""
    outlook = (
        "________________________________________________________________________________\n"
        "Microsoft Teams Need help?<https://aka.ms/JoinTeamsMeeting?omkt=en-US>\n"
        "Join the meeting now<https://teams.microsoft.com/l/meetup-join/19%3ameeting_"
        "NjM2ZTk0YjQtZmY0Ny00%40thread.v2/0?context=%7b%22Tid%22%3a%22abc%22%7d>\n"
        "Meeting ID: 284 937 116 705\n"
        "Passcode: Ve3HN6uL\n"
        "________________________________\n"
        "Dial in by phone\n"
        "+1 407-555-0100,,986054273#<tel:+14075550100,,986054273#> United States, Orlando\n"
        "(833) 555-0199,,986054273#<tel:8335550199,,986054273#> United States (Toll-free)\n"
        "Find a local number<https://dialin.teams.microsoft.com/abc?id=986054273>\n"
        "Phone conference ID: 986 054 273#\n"
        "Join on a video conferencing device\n"
        "Tenant key: 123456789@t.plcm.vc\n"
        "For organizers: Meeting options<https://teams.microsoft.com/meetingOptions/?x=1>\n")
    r = parse_online_info(outlook)
    assert r['provider'] == 'teams', r
    assert r['join_url'].startswith('https://teams.microsoft.com/l/meetup-join/19%3ameeting_'), r
    assert r['join_url'].endswith('%7d'), r
    assert r['meeting_id'] == '284 937 116 705', r
    assert r['passcode'] == 'Ve3HN6uL', r
    assert r['conference_id'] == '986 054 273#', r
    assert r['dial'] == [{'number': '+1 407-555-0100,,986054273#', 'tel': 'tel:+14075550100,,986054273',
                          'label': 'United States, Orlando'}], r
    # The new short form + Safe Links wrapping.
    safe = ('Join: https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fteams.microsoft.com'
            '%2Fmeet%2F2849371167%3Fp%3DabcDEF&data=05%7C02&sdata=x&reserved=0\n'
            'Meeting ID: 284 937 116 7\nPasscode: abc123')
    r = parse_online_info(safe)
    assert r['join_url'] == 'https://teams.microsoft.com/meet/2849371167?p=abcDEF', r
    # A Safe Link that carries a non-Teams url is never a link.
    r = parse_online_info('https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fevil.example'
                          '%2Fteams.microsoft.com&data=1 Meeting ID: 123 456 789')
    assert r['join_url'] == '' and r['meeting_id'] == '123 456 789', r
    # Host allow-list: look-alikes, http, userinfo, ports, javascript.
    for bad in ('https://teams.microsoft.com.evil.example/l/x', 'http://teams.microsoft.com/l/x',
                'https://user@teams.microsoft.com/l/x', 'https://teams.microsoft.com:8443/l/x',
                'https://evilteams.microsoft.com/l/x', 'https://teams.live.com.evil.example/x',
                'https://x.teams.live.com/x', 'javascript:alert(1)//teams.microsoft.com/',
                'https://teams.microsoft.com\\@evil.example/'):
        assert parse_online_info('Join ' + bad)['join_url'] == '', bad
    # Only the https url itself is ever returned, never the text around it.
    assert parse_online_info('javascript:x//https://teams.microsoft.com/l/y')['join_url'] == \
        'https://teams.microsoft.com/l/y'
    for good in ('https://teams.live.com/meet/9876543210', 'https://gov.teams.microsoft.us/l/meetup-join/x',
                 'https://dod.teams.microsoft.us/l/meetup-join/x', 'https://teams.microsoft.us/l/x',
                 'https://emea.teams.microsoft.com/l/meetup-join/x', 'HTTPS://Teams.Microsoft.com/l/x'):
        assert parse_online_info(f'<{good}>.')['join_url'] == good, good
    # A first non-Teams url stays plain text; the Teams one is found after it.
    r = parse_online_info('Agenda https://example.com/a\nhttps://teams.live.com/meet/1?p=2')
    assert r['join_url'] == 'https://teams.live.com/meet/1?p=2' and r['provider'] == 'teams', r
    # A room only: nothing parsed.
    r = parse_online_info('Conference Room B, 3rd floor')
    assert r == {'provider': '', 'join_url': '', 'meeting_id': '', 'passcode': '', 'dial': [],
                 'conference_id': ''}, r
    assert parse_online_info(None)['join_url'] == '' and parse_online_info('')['dial'] == []
    # Several dial-ins, de-duplicated, with plain-text numbers too.
    r = parse_online_info('+1 469-555-0100,,1#  United States, Dallas\n+1 469-555-0100,,1#\n'
                          '+44 20 3855 0000,,1# United Kingdom, London\nMeeting ID: 1 2 3')
    assert [d['tel'] for d in r['dial']] == ['tel:+14695550100,,1', 'tel:+442038550000,,1'], r
    # Control characters (but newline / tab) are dropped on the way in.
    global core
    saved = core
    try:
        import types as _types

        def _ct(v, mx, field):
            assert isinstance(v, str) and len(v) <= mx
            return v.strip()
        core = _types.SimpleNamespace(clean_text=_ct)
        assert _clean_online('a\x0b\x0cb\r\nc\td\x07') == 'ab\nc\td'
    finally:
        core = saved
    # Huge input stays fast and bounded.
    big = ('+1 407-555-0100,,1# x\n' * 400) + 'https://teams.microsoft.com/l/x'
    assert len(parse_online_info(big)['dial']) == 1
    print('parse_online_info: ok')


# ─── Validation ───────────────────────────────────────────────────────────────

def _valid_show(db, uid, pid, sid):
    """None, or a show LINKED to this project that this user may open."""
    if sid is None or sid == '':
        return None
    sid = core.to_int(sid, 'Show')
    ok = db.execute('SELECT 1 FROM pm_shows WHERE project_id = %s AND show_id = %s',
                    (pid, sid)).fetchone()
    if not ok or not core.d['can_access_show'](uid, sid):
        raise _refuse(400, 'That show is not linked to this project.')
    return sid


def _valid_groups(db, pid, v, keep=()):
    """A list of the project's existing task group names (≤ 10). Names the
    meeting already holds (`keep`) are accepted even if no task uses them
    any more — a Save must not fail over a group that emptied."""
    if v is None:
        return []
    if not isinstance(v, list):
        raise _refuse(400, 'Agenda groups must be a list.')
    have = set(_task_groups(db, pid)) | set(keep)
    out = []
    for g in v:
        if not isinstance(g, str) or g not in have:
            raise _refuse(400, 'That task group is not on this project.')
        if g not in out:
            out.append(g)
    if len(out) > _GROUPS_MAX:
        raise _refuse(400, f'Pick at most {_GROUPS_MAX} task groups.')
    return out


def _valid_attendees(db, pid, v, keep_users=(), keep_contacts=()):
    """{users, contacts} → ({'users': [...], 'contacts': [...]}). Users must
    be current members, contacts live contacts of the project — except ids
    this meeting already lists (someone who left the project stays on a past
    meeting; re-saving it must not fail)."""
    if v is None:
        return {'users': [], 'contacts': []}
    if not isinstance(v, dict):
        raise _refuse(400, 'Attendees are not valid.')
    users = _id_list(v.get('users'), 'Attendee')
    contacts = _id_list(v.get('contacts'), 'Contact')
    members = set(core.member_ids(db, pid))
    for u in users:
        if u not in members and u not in keep_users:
            raise _refuse(400, 'That person is not a member of this project.')
    for cid in contacts:
        if cid not in keep_contacts:
            core.live_contact(db, pid, cid)
    if len(users) + len(contacts) > core.limits['meeting_attendees']:
        raise _refuse(400, f"A meeting can have at most {core.limits['meeting_attendees']} attendees.")
    return {'users': users, 'contacts': contacts}


def _check_times(start, end):
    if start and end and end < start:
        raise _refuse(400, 'The meeting ends before it starts.')


def _fields(db, uid, pid, body, cur=None):
    """Validated meeting columns from a POST (cur None: title + date
    required) or a partial PUT (only the keys present). A PUT accepts the
    stored show / groups unvalidated (an unchanged value must save)."""
    out = {}
    if cur is None or 'title' in body:
        out['title'] = core.clean_text(body.get('title'), core.caps['title'], 'Title',
                                       required=True, line=True)
    if cur is None or 'meeting_date' in body:
        d = core.parse_date(body.get('meeting_date'), 'Date')
        if d is None:
            raise _refuse(400, 'Pick a date for the meeting.')
        out['meeting_date'] = d
    if cur is None or 'start_time' in body:
        out['start_time'] = _time(body.get('start_time'), 'Start time')
    if cur is None or 'end_time' in body:
        out['end_time'] = _time(body.get('end_time'), 'End time')
    if cur is None or 'location' in body:
        out['location'] = core.clean_text(body.get('location'), _LOCATION_MAX, 'Location', line=True)
    if cur is None or 'online_info' in body:
        out['online_info'] = _clean_online(body.get('online_info'))
    if cur is None or 'show_id' in body:
        sid = body.get('show_id')
        if cur is not None and sid is not None and sid != '' and \
                isinstance(sid, int) and sid == cur['show_id']:
            out['show_id'] = sid
        else:
            out['show_id'] = _valid_show(db, uid, pid, sid)
    if cur is not None and 'status' in body:
        out['status'] = core.one_of(body.get('status'), _STATUSES, 'Status')
    if cur is None or 'agenda_groups' in body:
        keep = _json_list(cur['agenda_groups']) if cur is not None else ()
        out['agenda_groups'] = _valid_groups(db, pid, body.get('agenda_groups'), keep)
    start = out.get('start_time', cur['start_time'] if cur is not None else '')
    end = out.get('end_time', cur['end_time'] if cur is not None else '')
    _check_times(start or '', end or '')
    return out


def _agenda_in(db, pid, items, cap):
    """New agenda items from a create: [{text} | {task_id}] → rows
    [(task_id, text)]."""
    if items is None:
        return []
    if not isinstance(items, list):
        raise _refuse(400, 'The agenda must be a list.')
    if len(items) > cap:
        raise _refuse(400, f'An agenda can have at most {cap} items.')
    out, seen = [], set()
    for it in items:
        if not isinstance(it, dict):
            raise _refuse(400, 'An agenda item is not valid.')
        if it.get('task_id') is not None:
            t = core.live_task(db, pid, it.get('task_id'))
            if t['id'] in seen:
                continue
            seen.add(t['id'])
            out.append((t['id'], t['title']))
        else:
            out.append((None, core.clean_text(it.get('text'), _AGENDA_TEXT_MAX, 'Agenda item',
                                              required=True)))
    return out


def _occurrences(freq, start, until=None, count=None):
    """The dates of a series, start first. weekly / biweekly step 7 / 14
    days; monthly = the same Nth weekday as `start` (a month without it is
    skipped). Over the cap → 400 (all or nothing — never a silent cut)."""
    cap = core.limits['series_occurrences']
    out = []
    if freq in ('weekly', 'biweekly'):
        step = timedelta(days=7 if freq == 'weekly' else 14)
        d = start
        while (until is not None and d <= until) or (until is None and len(out) < count):
            out.append(d)
            if len(out) > cap:
                break
            d += step
    else:
        nth, wd = (start.day - 1) // 7, start.weekday()
        y, mo, months = start.year, start.month, 0
        while months < 1200:     # a 5th weekday is rare: bounded, not endless
            first = date(y, mo, 1)
            day = 1 + (wd - first.weekday()) % 7 + 7 * nth
            try:
                d = date(y, mo, day)
            except ValueError:
                d = None
            if d is not None and d.month == mo and d >= start:
                if until is not None and d > until:
                    break
                out.append(d)
                if (until is None and len(out) >= count) or len(out) > cap:
                    break
            mo += 1
            if mo > 12:
                y, mo = y + 1, 1
            months += 1
            if y > 2200:
                break
    if len(out) > cap:
        raise _refuse(400, f'A series can have at most {cap} meetings. Pick an earlier end date.')
    return out


def _repeat_in(body_repeat, start):
    """None, or (freq, until, count, dates)."""
    if body_repeat is None:
        return None
    if not isinstance(body_repeat, dict):
        raise _refuse(400, 'Repeat is not valid.')
    freq = core.one_of(body_repeat.get('freq'), _FREQS, 'Repeat')
    until = core.parse_date(body_repeat.get('until_date'), 'Repeat until')
    count = None
    if until is not None:
        if until < start:
            raise _refuse(400, 'The series ends before its first meeting.')
    else:
        if body_repeat.get('occurrences') in (None, ''):
            raise _refuse(400, 'Say how many times the meeting repeats, or until when.')
        count = core.to_int(body_repeat.get('occurrences'), 'Number of meetings', 1,
                            core.limits['series_occurrences'])
    return freq, until, count, _occurrences(freq, start, until, count)


# ─── Output ───────────────────────────────────────────────────────────────────

def meetings_out(db, pid):
    """The state bundle's `meetings` list (projects_module.pm_api_state),
    ordered by date and start time. Compact: no agenda, no note text."""
    rows = db.execute(
        """SELECT m.id, m.title, m.meeting_date, m.start_time, m.end_time, m.location, m.show_id,
                  m.status, m.series_id, m.detached, m.online_info,
                  (SELECT COUNT(*) FROM pm_tasks t WHERE t.project_id = m.project_id
                      AND t.meeting_id = m.id AND t.deleted_at IS NULL) AS action_count,
                  (SELECT COUNT(*) FROM pm_tasks t WHERE t.project_id = m.project_id
                      AND t.meeting_id = m.id AND t.deleted_at IS NULL AND t.status <> 'done')
                      AS open_action_count,
                  EXISTS (SELECT 1 FROM pm_notes n WHERE n.project_id = m.project_id
                      AND n.meeting_id = m.id AND n.deleted_at IS NULL
                      AND COALESCE(n.body_text, '') <> '') AS has_notes
             FROM pm_meetings m WHERE m.project_id = %s
            ORDER BY m.meeting_date, m.start_time, m.id""", (pid,)).fetchall()
    att = {}
    for r in db.execute('SELECT meeting_id, user_id, contact_id FROM pm_meeting_attendees '
                        'WHERE project_id = %s ORDER BY id', (pid,)).fetchall():
        a = att.setdefault(r['meeting_id'], ([], []))
        if r['user_id'] is not None:
            a[0].append(r['user_id'])
        elif r['contact_id'] is not None:
            a[1].append(r['contact_id'])
    out = []
    for r in rows:
        users, contacts = att.get(r['id'], ([], []))
        out.append({
            'id': r['id'], 'title': r['title'] or '', 'meeting_date': core.iso(r['meeting_date']),
            'start_time': r['start_time'] or '', 'end_time': r['end_time'] or '',
            'location': r['location'] or '', 'show_id': r['show_id'], 'status': r['status'],
            'series_id': r['series_id'], 'detached': bool(r['detached']),
            'attendee_user_ids': users, 'attendee_contact_ids': contacts,
            'action_count': r['action_count'], 'open_action_count': r['open_action_count'],
            'has_notes': bool(r['has_notes']),
            # 3.76.0: never the invite text itself in the bundle — only that
            # there is one and its validated Teams link ('' = none).
            'has_online': bool((r['online_info'] or '').strip()),
            'join_url': parse_online_info(r['online_info'])['join_url']})
    return out


def _attendees(db, pid, mid):
    users, contacts = [], []
    for r in db.execute('SELECT user_id, contact_id FROM pm_meeting_attendees '
                        'WHERE project_id = %s AND meeting_id = %s ORDER BY id', (pid, mid)).fetchall():
        if r['user_id'] is not None:
            users.append(r['user_id'])
        elif r['contact_id'] is not None:
            contacts.append(r['contact_id'])
    return {'users': users, 'contacts': contacts}


def _set_attendees(db, pid, mid, att):
    db.execute('DELETE FROM pm_meeting_attendees WHERE project_id = %s AND meeting_id = %s', (pid, mid))
    rows = [(mid, pid, u, None) for u in att['users']] + [(mid, pid, None, c) for c in att['contacts']]
    if rows:
        db.executemany('INSERT INTO pm_meeting_attendees (meeting_id, project_id, user_id, contact_id) '
                       'VALUES (%s, %s, %s, %s)', rows)


def _task_rows(db, pid, where, args):
    """Live tasks (id, title, status, due_date, assignee_ids, meeting_id)."""
    rows = db.execute(
        f"""SELECT t.id, t.title, t.status, t.due_date, t.meeting_id, t.group_name,
                   COALESCE((SELECT array_agg(a.user_id ORDER BY a.position, a.user_id)
                               FROM pm_task_assignees a
                              WHERE a.project_id = t.project_id AND a.task_id = t.id), '{{}}') AS who
              FROM pm_tasks t WHERE t.project_id = %s AND t.deleted_at IS NULL AND {where}
             ORDER BY t.sort_order, t.id""", (pid, *args)).fetchall()
    return [{'id': r['id'], 'title': r['title'], 'status': r['status'],
             'due_date': core.iso(r['due_date']), 'assignee_ids': list(r['who'] or []),
             'meeting_id': r['meeting_id']} for r in rows]


def _ai_block(db, m):
    """The AI-suggestions state of one meeting (also GET …/ai). status:
    none | queued | running | done | error | cancelled | interrupted. Items
    keep only owners who are still members. stale = the note changed since
    the suggestions were made."""
    items = []
    try:
        raw = json.loads(m['ai_items_json'] or '[]')
    except (TypeError, ValueError):
        raw = []
    members = set(core.member_ids(db, m['project_id']))
    for it in raw if isinstance(raw, list) else []:
        if isinstance(it, dict) and isinstance(it.get('text'), str):
            owner = it.get('owner_id')
            items.append({'text': it['text'],
                          'owner_id': owner if isinstance(owner, int) and owner in members else None,
                          'due': it.get('due') if isinstance(it.get('due'), str) else None})
    status, stage, message = ('done' if m['ai_tz'] is not None else 'none'), '', ''
    if m['ai_job_id']:
        j = db.execute("SELECT status, stage, message FROM ai_jobs WHERE id = %s AND kind = %s "
                       "AND test_mode = %s",
                       (m['ai_job_id'], 'pm_action_items', _tm())
                       ).fetchone()
        if j:
            status, stage, message = j['status'], j['stage'] or '', j['message'] or ''
    note = _live_note(db, m['project_id'], m['id'])
    stale = bool(m['ai_tz'] is not None and m['ai_notes_rev'] is not None
                 and (note is None or note['rev'] != m['ai_notes_rev']))
    return {'status': status, 'stage': stage, 'message': message, 'items': items,
            'at': core.ts(m['ai_tz']), 'stale': stale, 'job_id': m['ai_job_id']}


def _meeting_full(db, pid, m):
    """GET …/meetings/<mid>: everything the detail view shows."""
    mid = m['id']
    agenda = []
    for r in db.execute('SELECT id, sort_order, task_id, text, notes, snapshot_json FROM pm_meeting_agenda '
                        'WHERE project_id = %s AND meeting_id = %s ORDER BY sort_order, id',
                        (pid, mid)).fetchall():
        snap = None
        if r['snapshot_json']:
            try:
                snap = json.loads(r['snapshot_json'])
            except ValueError:
                snap = None
        agenda.append({'id': r['id'], 'sort_order': r['sort_order'] or 0, 'task_id': r['task_id'],
                       'text': r['text'] or '', 'notes': r['notes'] or '', 'snapshot': snap})
    note = _live_note(db, pid, mid)
    out = {
        'id': mid, 'title': m['title'] or '', 'meeting_date': core.iso(m['meeting_date']),
        'start_time': m['start_time'] or '', 'end_time': m['end_time'] or '',
        'location': m['location'] or '', 'show_id': m['show_id'], 'status': m['status'],
        'series_id': m['series_id'], 'detached': bool(m['detached']),
        'online_info': m['online_info'] or '', 'online': parse_online_info(m['online_info']),
        'agenda_groups': _json_list(m['agenda_groups']),
        'held_at': core.ts(m['held_tz']), 'held_by': m['held_by'],
        'updated_name': m['updated_name'] or '', 'updated_at': core.ts(m['updated_tz']),
        'attendees': _attendees(db, pid, mid), 'agenda': agenda,
        'note_id': note['id'] if note else None,
        'action_items': _task_rows(db, pid, 't.meeting_id = %s', (mid,)),
        'carried': [], 'series': None, 'prev_id': None, 'next_id': None,
        'ai': _ai_block(db, m)}
    if m['series_id']:
        s = db.execute('SELECT freq, start_date, until_date, occurrences, agenda_groups '
                       'FROM pm_meeting_series WHERE id = %s AND project_id = %s',
                       (m['series_id'], pid)).fetchone()
        occ = db.execute('SELECT id, meeting_date, start_time FROM pm_meetings '
                         'WHERE project_id = %s AND series_id = %s '
                         'ORDER BY meeting_date, start_time, id', (pid, m['series_id'])).fetchall()
        ids = [r['id'] for r in occ]
        if s:
            out['series'] = {'id': m['series_id'], 'freq': s['freq'],
                             'start_date': core.iso(s['start_date']),
                             'until_date': core.iso(s['until_date']), 'occurrences': s['occurrences'],
                             'agenda_groups': _json_list(s['agenda_groups']), 'count': len(ids)}
        if mid in ids:
            i = ids.index(mid)
            out['prev_id'] = ids[i - 1] if i > 0 else None
            out['next_id'] = ids[i + 1] if i + 1 < len(ids) else None
            earlier = ids[:i]
            if earlier:
                out['carried'] = _task_rows(db, pid, "t.meeting_id = ANY(%s::int[]) AND t.status <> 'done'",
                                            (earlier,))
    return out


def _meeting_row(db, pid, mid, lock=False):
    r = db.execute(f"SELECT {_MEETING_COLS} FROM pm_meetings m WHERE m.id = %s AND m.project_id = %s "
                   f"{'FOR UPDATE' if lock else ''}", (core.url_id(mid), pid)).fetchone()
    if not r:
        raise _refuse(404, _NOT_FOUND)
    return r


def _write_out(db, pid, rev, mid=None, **extra):
    out = {'success': True, 'rev': rev, 'meetings': meetings_out(db, pid)}
    if mid is not None:
        m = db.execute(f'SELECT {_MEETING_COLS} FROM pm_meetings m WHERE m.id = %s AND m.project_id = %s',
                       (mid, pid)).fetchone()
        out['meeting'] = _meeting_full(db, pid, m) if m else None
    out.update(extra)
    return out


def _withdraw_meeting(db, pid, mid):
    """Every UNREAD notice about one meeting (its own key and the keys under
    it, e.g. the AI one). Read rows stay: history the person has seen."""
    key = f'pm:{int(pid)}:m:{int(mid)}'
    db.execute("DELETE FROM notifications WHERE kind = 'project' AND read_at IS NULL "
               "AND (field_key = %s OR field_key LIKE %s)", (key, key + ':%'))


def _notify(db, c, mid, title, d, users, what=''):
    """The 'meeting' notice to member attendees (core.notify filters to
    members with access and drops the actor)."""
    subject = f'{title} · {_fmt_day(d)}' + (f' · {what}' if what else '')
    core.notify(db, c.pid, users, 'meeting', _link(c.pid, mid), f'm:{mid}', actor_id=c.uid,
                subject=subject)


def _member_attendees(db, pid, mid):
    return [r['user_id'] for r in db.execute(
        'SELECT user_id FROM pm_meeting_attendees WHERE project_id = %s AND meeting_id = %s '
        'AND user_id IS NOT NULL', (pid, mid)).fetchall()]


def _note_has_text(db, pid, mid):
    n = _live_note(db, pid, mid)
    return bool(n and (n['body_text'] or '').strip())


# ─── Creating meetings (one, a series, or from task groups) ───────────────────

def _create(db, c, f, att, agenda, repeat):
    """Insert one meeting or a whole series (all or nothing, under the
    caller's project lock). Returns (ids in date order, series_id)."""
    pid, uid = c.pid, c.uid
    dates = repeat[3] if repeat else [f['meeting_date']]
    n = db.execute('SELECT COUNT(*) AS n FROM pm_meetings WHERE project_id = %s', (pid,)).fetchone()['n']
    if n + len(dates) > core.limits['meetings']:
        raise _refuse(400, f"A project can have at most {core.limits['meetings']} meetings.")
    groups = json.dumps(f['agenda_groups'])
    sid = None
    if repeat:
        freq, until, count, _ = repeat
        sid = db.execute(
            'INSERT INTO pm_meeting_series (project_id, title, freq, start_date, until_date, occurrences, '
            'start_time, end_time, location, online_info, show_id, agenda_groups, attendee_json, '
            'created_by) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, f['title'], freq, f['meeting_date'], until, count if until is None else None,
             f['start_time'], f['end_time'], f['location'], f['online_info'], f['show_id'], groups,
             json.dumps(att), uid)).fetchone()['id']
    ids = []
    for d in dates:
        mid = db.execute(
            'INSERT INTO pm_meetings (project_id, series_id, title, meeting_date, start_time, end_time, '
            'location, online_info, show_id, agenda_groups, created_by, updated_by, updated_name) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, sid, f['title'], d, f['start_time'], f['end_time'], f['location'], f['online_info'],
             f['show_id'],
             groups, uid, uid, c.name)).fetchone()['id']
        ids.append(mid)
        _set_attendees(db, pid, mid, att)
        if agenda:
            db.executemany(
                'INSERT INTO pm_meeting_agenda (meeting_id, project_id, sort_order, task_id, text) '
                'VALUES (%s, %s, %s, %s, %s)',
                [(mid, pid, i, tid, text) for i, (tid, text) in enumerate(agenda)])
    return ids, sid


def _created(db, c, f, att, ids, sid, dates, repeat, how='scheduled'):
    """touch → activity → notify for a create; returns rev."""
    rev = core.touch(db, c.pid)
    if sid:
        core.activity(db, c, 'created', 'meeting', ids[0],
                      f"{how} the meeting series {core.quote(f['title'])} ({len(ids)} meetings, "
                      f"{_FREQ_LABEL[repeat[0]]} from {_fmt_day(dates[0])})")
        today = date.today()
        first = next((i for i, d in zip(ids, dates) if d >= today), ids[0])
        core.notify(db, c.pid, att['users'], 'meeting', _link(c.pid, first), f'ms:{sid}',
                    actor_id=c.uid,
                    subject=f"{f['title']} · {_FREQ_LABEL[repeat[0]]} from {_fmt_day(dates[0])}")
    else:
        core.activity(db, c, 'created', 'meeting', ids[0],
                      f"{how} the meeting {core.quote(f['title'])} ({_fmt_day(dates[0])})")
        _notify(db, c, ids[0], f['title'], dates[0], att['users'])
    return rev


def _plan_groups(db, pid, groups_raw, window_raw, include_raw):
    """THE builder behind "call a meeting from groups" (preview and create):
    live, not-done tasks of the groups that match ANY include rule, ordered
    group (as picked), due date, sort order. Returns (groups, tasks,
    attendee user ids = their assignees ∩ current members)."""
    groups = _valid_groups(db, pid, groups_raw)
    if not groups:
        raise _refuse(400, 'Pick at least one task group.')
    window = 0 if window_raw in (None, '') else core.to_int(window_raw, 'Days', 0, _WINDOW_MAX)
    if include_raw is None:
        include = ['all_open']
    elif isinstance(include_raw, list):
        include = []
        for x in include_raw:
            x = core.one_of(x, _INCLUDE, 'Rule')
            if x not in include:
                include.append(x)
    else:
        raise _refuse(400, 'Rules must be a list.')
    if not include:
        raise _refuse(400, 'Pick at least one rule.')
    today = date.today()
    conf = _conflict_ids(db, pid) if 'conflict' in include else set()
    rows = db.execute(
        """SELECT t.id, t.title, t.status, t.due_date, t.group_name, t.sort_order,
                  COALESCE((SELECT array_agg(a.user_id ORDER BY a.position, a.user_id)
                              FROM pm_task_assignees a
                             WHERE a.project_id = t.project_id AND a.task_id = t.id), '{}') AS who
             FROM pm_tasks t
            WHERE t.project_id = %s AND t.deleted_at IS NULL AND t.status <> 'done'
              AND t.group_name = ANY(%s)""", (pid, groups)).fetchall()
    order = {g: i for i, g in enumerate(groups)}
    picked = []
    for r in rows:
        why = []
        due = r['due_date']
        if 'due' in include and due is not None and due >= today and \
                (window == 0 or due <= today + timedelta(days=window)):
            why.append('due')
        if 'overdue' in include and due is not None and due < today:
            why.append('overdue')
        if 'blocked' in include and r['status'] == 'blocked':
            why.append('blocked')
        if 'conflict' in include and r['id'] in conf:
            why.append('conflict')
        if 'unassigned' in include and not r['who']:
            why.append('unassigned')
        if 'all_open' in include:
            why.append('all_open')
        if why:
            picked.append((order[r['group_name']], due or date.max, r['sort_order'] or 0, r['id'], r, why))
    picked.sort(key=lambda x: x[:4])
    members = set(core.member_ids(db, pid))
    who = []
    tasks = []
    for *_, r, why in picked:
        tasks.append({'id': r['id'], 'title': r['title'], 'status': r['status'],
                      'group_name': r['group_name'], 'due_date': core.iso(r['due_date']),
                      'assignee_ids': list(r['who'] or []), 'reasons': why})
        for u in r['who'] or []:
            if u in members and u not in who:
                who.append(u)
    return groups, tasks, who


def _default_title(groups):
    t = ' + '.join(groups) + ' check-in'
    if len(t) <= core.caps['title']:
        return t
    more = f' + {len(groups) - 1} more check-in' if len(groups) > 1 else ' check-in'
    room = core.caps['title'] - len(more)
    return groups[0][:room - 1].rstrip() + '…' + more


# ─── Routes ───────────────────────────────────────────────────────────────────

def _routes_meetings(app):

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>', methods=['GET'], endpoint='pm_meeting')
    @core.wrap
    def pm_meeting(db, uid, pid, mid):
        core.ctx(db, pid)
        return jsonify({'meeting': _meeting_full(db, pid, _meeting_row(db, pid, mid))})

    @app.route('/api/projects/<int:pid>/meetings', methods=['POST'], endpoint='pm_meeting_create')
    @core.wrap
    def pm_meeting_create(db, uid, pid):
        c = core.ctx(db, pid, 'edit', lock=True)
        body = core.body()
        f = _fields(db, uid, pid, body)
        att = _valid_attendees(db, pid, body.get('attendees'))
        agenda = _agenda_in(db, pid, body.get('agenda'), core.limits['agenda_items'])
        repeat = _repeat_in(body.get('repeat'), f['meeting_date'])
        ids, sid = _create(db, c, f, att, agenda, repeat)
        dates = repeat[3] if repeat else [f['meeting_date']]
        rev = _created(db, c, f, att, ids, sid, dates, repeat)
        db.commit()
        core.syslog('PM_MEETING_CREATE', pid, meeting_id=ids[0], series_id=sid or 0, count=len(ids))
        return jsonify(_write_out(db, pid, rev, ids[0], id=ids[0], series_id=sid, count=len(ids)))

    def _groups_args():
        """Preview input from a GET query (groups repeated; include repeated
        or comma-separated) or from a POST body (same keys as from-groups)."""
        if request.method == 'POST':
            body = core.body()
            flt = body.get('filter') if isinstance(body.get('filter'), dict) else {}
            return body.get('groups'), flt.get('window_days'), flt.get('include')
        groups = request.args.getlist('groups')
        inc = []
        for v in request.args.getlist('include'):
            inc.extend(x for x in v.split(',') if x)
        return groups, request.args.get('window_days'), (inc if 'include' in request.args else None)

    @app.route('/api/projects/<int:pid>/meetings/from-groups/preview', methods=['GET', 'POST'],
               endpoint='pm_meeting_groups_preview')
    @core.wrap
    def pm_meeting_groups_preview(db, uid, pid):
        # Writes nothing, takes no lock. POST is accepted too (same keys as
        # from-groups) so the group NAMES — project text — need not ride in
        # a URL, where an access log would keep them.
        core.ctx(db, pid)
        groups, tasks, who = _plan_groups(db, pid, *_groups_args())
        cap = core.limits['agenda_items']
        return jsonify({'groups': groups, 'tasks': tasks, 'attendee_ids': who,
                        'title': _default_title(groups), 'too_many': len(tasks) > cap,
                        'limit': cap})

    @app.route('/api/projects/<int:pid>/meetings/from-groups', methods=['POST'],
               endpoint='pm_meeting_from_groups')
    @core.wrap
    def pm_meeting_from_groups(db, uid, pid):
        c = core.ctx(db, pid, 'edit', lock=True)
        body = core.body()
        flt = body.get('filter') if isinstance(body.get('filter'), dict) else {}
        groups, tasks, who = _plan_groups(db, pid, body.get('groups'), flt.get('window_days'),
                                          flt.get('include'))
        if len(tasks) > core.limits['agenda_items']:
            raise _refuse(400, f"That would put {len(tasks)} tasks on the agenda; the limit is "
                               f"{core.limits['agenda_items']}. Narrow the rules.")
        if len(who) > core.limits['meeting_attendees']:
            raise _refuse(400, f"A meeting can have at most {core.limits['meeting_attendees']} attendees.")
        raw = dict(body)
        if not isinstance(raw.get('title'), str) or not raw['title'].strip():
            raw['title'] = _default_title(groups)
        raw['agenda_groups'] = groups
        f = _fields(db, uid, pid, raw)
        att = {'users': who, 'contacts': []}
        agenda = [(t['id'], t['title']) for t in tasks]
        ids, _sid = _create(db, c, f, att, agenda, None)
        rev = _created(db, c, f, att, ids, None, [f['meeting_date']], None,
                       how='called')
        db.commit()
        core.syslog('PM_MEETING_CREATE', pid, meeting_id=ids[0], tasks=len(agenda))
        return jsonify(_write_out(db, pid, rev, ids[0], id=ids[0], count=1))

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>', methods=['PUT'], endpoint='pm_meeting_update')
    @core.wrap
    def pm_meeting_update(db, uid, pid, mid):
        c = core.ctx(db, pid, 'edit', lock=True)
        cur = _meeting_row(db, pid, mid, lock=True)
        body = core.body()
        scope = core.one_of(body.get('scope') or 'one', ('one', 'following'), 'Scope')
        f = _fields(db, uid, pid, body, cur)
        changed = {k: v for k, v in f.items()
                   if not _same(json.dumps(_json_list(cur[k])) if k == 'agenda_groups' else cur[k],
                                json.dumps(v) if k == 'agenda_groups' else v)}
        old_att = _attendees(db, pid, mid)
        new_att = None
        if 'attendees' in body:
            new_att = _valid_attendees(db, pid, body.get('attendees'), old_att['users'],
                                       old_att['contacts'])
            if set(new_att['users']) == set(old_att['users']) and \
                    set(new_att['contacts']) == set(old_att['contacts']):
                new_att = None
        if not changed and new_att is None:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'meeting': _meeting_full(db, pid, cur)})
        sets = dict(changed)
        series = cur['series_id']
        following = bool(series) and scope == 'following'
        # Edited on its own (a template value or the date): series edits
        # leave it alone from now on. A status change alone (held / cancel /
        # reopen) is not a template edit and keeps it in its series.
        if series and ('meeting_date' in changed or
                       (not following and (set(changed) - {'status'} or new_att is not None))):
            sets['detached'] = 1
        # Column names come only from _fields' fixed keys (+ detached).
        parts = [f'{k} = %s' for k in sorted(sets)]
        vals = [json.dumps(sets[k]) if k == 'agenda_groups' else sets[k] for k in sorted(sets)]
        st = changed.get('status')
        if st == 'held':
            parts.append('held_at = CURRENT_TIMESTAMP')
            parts.append('held_by = %s')
            vals.append(uid)
        elif st is not None and cur['status'] == 'held':
            parts += ['held_at = NULL', 'held_by = NULL']      # reopened: snapshots are kept
        parts += ['updated_by = %s', 'updated_name = %s', 'updated_at = CURRENT_TIMESTAMP']
        db.execute('UPDATE pm_meetings SET ' + ', '.join(parts) + ' WHERE id = %s AND project_id = %s',
                   (*vals, uid, c.name, mid, pid))
        if new_att is not None:
            _set_attendees(db, pid, mid, new_att)
        if st == 'held':
            _snapshot_agenda(db, pid, mid)
        touched = 1
        if following:
            touched += _apply_following(db, c, cur, changed, new_att)
        rev = core.touch(db, pid)
        title = changed.get('title', cur['title'])
        d = changed.get('meeting_date', cur['meeting_date'])
        if st == 'held':
            what = f'marked the meeting {core.quote(title)} held'
        elif st == 'cancelled':
            what = f'cancelled the meeting {core.quote(title)}'
        elif st == 'scheduled':
            what = f'reopened the meeting {core.quote(title)}'
        elif 'meeting_date' in changed:
            what = f'moved the meeting {core.quote(title)} to {_fmt_day(d)}'
        else:
            what = f'updated the meeting {core.quote(title)}'
        if touched > 1:
            what += f' and {touched - 1} later meeting{"s" if touched > 2 else ""} of its series'
        core.activity(db, c, 'updated', 'meeting', mid, what)
        users = new_att['users'] if new_att is not None else old_att['users']
        if st == 'cancelled':
            _notify(db, c, mid, title, d, users, 'cancelled')
        elif {'meeting_date', 'start_time', 'end_time'} & set(changed) or st == 'scheduled':
            _notify(db, c, mid, title, d, users,
                    'moved' if 'meeting_date' in changed else 'time changed'
                    if {'start_time', 'end_time'} & set(changed) else 'rescheduled')
        elif new_att is not None:
            added = sorted(set(new_att['users']) - set(old_att['users']))
            if added and cur['status'] == 'scheduled':
                _notify(db, c, mid, title, d, added)
        db.commit()
        core.syslog('PM_MEETING_UPDATE', pid, meeting_id=mid, count=touched)
        return jsonify(_write_out(db, pid, rev, mid, updated=touched))

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>', methods=['DELETE'], endpoint='pm_meeting_delete')
    @core.wrap
    def pm_meeting_delete(db, uid, pid, mid):
        c = core.ctx(db, pid, 'edit', lock=True)
        cur = _meeting_row(db, pid, mid, lock=True)
        scope = core.one_of(request.args.get('scope') or 'one', ('one', 'following'), 'Scope')
        victims = [cur]
        if cur['series_id'] and scope == 'following':
            victims += db.execute(
                f"""SELECT {_MEETING_COLS} FROM pm_meetings m
                     WHERE m.project_id = %s AND m.series_id = %s AND m.id <> %s
                       AND m.status <> 'held'
                       AND (m.meeting_date, COALESCE(m.start_time, ''), m.id) > (%s, %s, %s)
                     ORDER BY m.meeting_date, m.id FOR UPDATE""",
                (pid, cur['series_id'], mid, cur['meeting_date'], cur['start_time'] or '', mid)).fetchall()
        ids = [v['id'] for v in victims]
        for v in victims:
            # The note survives as an ordinary note; nothing typed is lost.
            db.execute('UPDATE pm_notes SET meeting_id = NULL, title = %s, updated_at = CURRENT_TIMESTAMP '
                       'WHERE project_id = %s AND meeting_id = %s',
                       (_title_with_date(v['title'] or 'Meeting', v['meeting_date']), pid, v['id']))
            _withdraw_meeting(db, pid, v['id'])
        db.execute('UPDATE pm_tasks SET meeting_id = NULL WHERE project_id = %s AND meeting_id = ANY(%s::int[])',
                   (pid, ids))
        db.execute('DELETE FROM pm_meetings WHERE project_id = %s AND id = ANY(%s::int[])', (pid, ids))
        series_gone = False
        if cur['series_id']:
            left = db.execute('SELECT 1 FROM pm_meetings WHERE project_id = %s AND series_id = %s LIMIT 1',
                              (pid, cur['series_id'])).fetchone()
            if not left:
                db.execute('DELETE FROM pm_meeting_series WHERE id = %s AND project_id = %s',
                           (cur['series_id'], pid))
                db.execute("DELETE FROM notifications WHERE kind = 'project' AND read_at IS NULL "
                           "AND field_key = %s", (f"pm:{int(pid)}:ms:{int(cur['series_id'])}",))
                series_gone = True
        rev = core.touch(db, pid)
        if len(ids) > 1:
            core.activity(db, c, 'deleted', 'meeting', mid,
                          f"deleted the meeting {core.quote(cur['title'])} ({_fmt_day(cur['meeting_date'])}) "
                          f"and {len(ids) - 1} later meeting{'s' if len(ids) > 2 else ''} of its series")
        else:
            core.activity(db, c, 'deleted', 'meeting', mid,
                          f"deleted the meeting {core.quote(cur['title'])} ({_fmt_day(cur['meeting_date'])})")
        db.commit()
        core.syslog('PM_MEETING_DELETE', pid, meeting_id=mid, count=len(ids),
                    series_id=cur['series_id'] if series_gone else 0)
        return jsonify(_write_out(db, pid, rev, deleted=ids))

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>/agenda', methods=['PUT'],
               endpoint='pm_meeting_agenda')
    @core.wrap
    def pm_meeting_agenda(db, uid, pid, mid):
        c = core.ctx(db, pid, 'edit', lock=True)
        m = _meeting_row(db, pid, mid, lock=True)
        body = core.body()
        cur = db.execute('SELECT id, task_id, text FROM pm_meeting_agenda WHERE project_id = %s '
                         'AND meeting_id = %s ORDER BY sort_order, id', (pid, mid)).fetchall()
        by_id = {r['id']: r for r in cur}
        if 'items' in body:
            items = body.get('items')
            if not isinstance(items, list):
                raise _refuse(400, 'The agenda must be a list.')
            # The list replaces the agenda, so it must be built on the agenda
            # as stored: `base` = the item ids (in order) the page last saw.
            # A stale page would otherwise delete items (and their notes)
            # added since.
            base = body.get('base')
            if not isinstance(base, list) or len(base) > core.limits['agenda_items'] or \
                    [b for b in base if not isinstance(b, int) or isinstance(b, bool)] or \
                    base != [r['id'] for r in cur]:
                raise _refuse(409, 'The agenda changed while you were looking at it. '
                                   'The current agenda is shown; try again.',
                              meeting=_meeting_full(db, pid, m))
            if len(items) > core.limits['agenda_items']:
                raise _refuse(400, f"An agenda can have at most {core.limits['agenda_items']} items.")
            plan = []           # [(id or None, task_id, text)]
            seen_ids, seen_tasks = set(), set()
            for it in items:
                if not isinstance(it, dict):
                    raise _refuse(400, 'An agenda item is not valid.')
                if it.get('id') is not None:
                    aid = core.to_int(it.get('id'), 'Agenda item')
                    r = by_id.get(aid)
                    if r is None or aid in seen_ids:
                        raise _refuse(400, 'That agenda item is not on this meeting.')
                    seen_ids.add(aid)
                    text = r['text'] or ''
                    if r['task_id'] is None and 'text' in it:
                        text = core.clean_text(it.get('text'), _AGENDA_TEXT_MAX, 'Agenda item',
                                               required=True)
                    if r['task_id'] is not None:
                        seen_tasks.add(r['task_id'])
                    plan.append((aid, r['task_id'], text))
                elif it.get('task_id') is not None:
                    t = core.live_task(db, pid, it.get('task_id'))
                    if t['id'] in seen_tasks:
                        raise _refuse(400, 'That task is already on the agenda.')
                    seen_tasks.add(t['id'])
                    plan.append((None, t['id'], t['title']))
                else:
                    plan.append((None, None, core.clean_text(it.get('text'), _AGENDA_TEXT_MAX,
                                                             'Agenda item', required=True)))
        else:
            plan = [(r['id'], r['task_id'], r['text'] or '') for r in cur]
        added = 0
        if body.get('refresh_groups') is True:
            groups = _json_list(m['agenda_groups'])
            if groups:
                have = {p[1] for p in plan if p[1] is not None}
                for r in db.execute(
                        "SELECT id, title FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL "
                        "AND status <> 'done' AND group_name = ANY(%s) ORDER BY sort_order, id",
                        (pid, groups)).fetchall():
                    if r['id'] not in have:
                        plan.append((None, r['id'], r['title']))
                        added += 1
        if len(plan) > core.limits['agenda_items']:
            raise _refuse(400, f"An agenda can have at most {core.limits['agenda_items']} items.")
        if [(p[0], p[1], p[2]) for p in plan] == [(r['id'], r['task_id'], r['text'] or '') for r in cur]:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'meeting': _meeting_full(db, pid, m)})
        keep = {p[0] for p in plan if p[0] is not None}
        gone = [i for i in by_id if i not in keep]
        if gone:
            db.execute('DELETE FROM pm_meeting_agenda WHERE project_id = %s AND meeting_id = %s '
                       'AND id = ANY(%s::int[])', (pid, mid, gone))
        for i, (aid, tid, text) in enumerate(plan):
            if aid is not None:
                db.execute('UPDATE pm_meeting_agenda SET sort_order = %s, text = %s '
                           'WHERE id = %s AND project_id = %s AND meeting_id = %s', (i, text, aid, pid, mid))
            else:
                db.execute('INSERT INTO pm_meeting_agenda (meeting_id, project_id, sort_order, task_id, text) '
                           'VALUES (%s, %s, %s, %s, %s)', (mid, pid, i, tid, text))
        db.execute('UPDATE pm_meetings SET updated_by = %s, updated_name = %s, updated_at = CURRENT_TIMESTAMP '
                   'WHERE id = %s AND project_id = %s', (uid, c.name, mid, pid))
        rev = core.touch(db, pid)
        core.activity(db, c, 'agenda', 'meeting', mid, f"updated the agenda of {core.quote(m['title'])}")
        db.commit()
        core.syslog('PM_MEETING_AGENDA', pid, meeting_id=mid, items=len(plan), added=added)
        return jsonify(_write_out(db, pid, rev, mid, added=added))

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>/agenda/<int:aid>/notes', methods=['PUT'],
               endpoint='pm_meeting_agenda_notes')
    @core.wrap
    def pm_meeting_agenda_notes(db, uid, pid, mid, aid):
        c = core.ctx(db, pid, 'contribute', lock=True)
        m = _meeting_row(db, pid, mid)
        r = db.execute('SELECT id, notes FROM pm_meeting_agenda WHERE id = %s AND project_id = %s '
                       'AND meeting_id = %s FOR UPDATE', (core.url_id(aid), pid, mid)).fetchone()
        if not r:
            raise _refuse(404, _NOT_FOUND)
        body = core.body()
        notes = core.clean_text(body.get('notes'), _AGENDA_NOTES_MAX, 'Note')
        base = body.get('base')
        stored = r['notes'] or ''
        if notes == stored:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'notes': stored})
        if not isinstance(base, str) or base != stored:
            raise _refuse(409, 'Someone else changed this note while you were typing.', current=stored)
        db.execute('UPDATE pm_meeting_agenda SET notes = %s WHERE id = %s AND project_id = %s AND meeting_id = %s',
                   (notes, aid, pid, mid))
        rev = core.touch(db, pid)
        # Typing autosaves: one history line per person per meeting per 10
        # minutes, not one per keystroke (the Summary / Risks rule).
        quiet = db.execute(
            "SELECT 1 FROM pm_activity WHERE project_id = %s AND user_id = %s AND verb = 'agenda_notes' "
            "AND entity = 'meeting' AND entity_id = %s AND created_at > NOW() - INTERVAL '10 minutes' LIMIT 1",
            (pid, uid, mid)).fetchone()
        if not quiet:
            core.activity(db, c, 'agenda_notes', 'meeting', mid,
                          f"wrote agenda notes for {core.quote(m['title'])}")
        db.commit()
        core.syslog('PM_MEETING_AGENDA_NOTES', pid, meeting_id=mid, item_id=aid)
        return jsonify({'success': True, 'rev': rev, 'notes': notes})

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>/note', methods=['POST'], endpoint='pm_meeting_note')
    @core.wrap
    def pm_meeting_note(db, uid, pid, mid):
        c = core.ctx(db, pid, 'contribute', lock=True)
        m = _meeting_row(db, pid, mid, lock=True)
        n = _live_note(db, pid, mid)
        if n:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'note_id': n['id'], 'created': False})
        count = db.execute('SELECT COUNT(*) AS n FROM pm_notes WHERE project_id = %s AND deleted_at IS NULL',
                           (pid,)).fetchone()['n']
        if count >= core.limits['notes']:
            raise _refuse(400, f"This project has reached its limit of {core.limits['notes']} notes.")
        title = _title_with_date(m['title'] or 'Meeting', m['meeting_date'])
        try:
            nid = db.execute(
                'INSERT INTO pm_notes (project_id, title, updated_by, updated_name, created_by, meeting_id) '
                'VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
                (pid, title, uid, c.name, uid, mid)).fetchone()['id']
        except db_adapter.DBIntegrityError:
            # Another request made it first (the partial unique index on
            # meeting_id): the failed statement rolled our transaction
            # back, so there is nothing to commit — answer with theirs.
            n = _live_note(db, pid, mid)
            if not n:
                raise
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'note_id': n['id'], 'created': False})
        rev = core.touch(db, pid)
        core.activity(db, c, 'created', 'note', nid, f"started the notes of the meeting {core.quote(m['title'])}")
        db.commit()
        core.syslog('PM_MEETING_NOTE', pid, meeting_id=mid, note_id=nid)
        return jsonify({'success': True, 'rev': rev, 'note_id': nid, 'created': True})


def _snapshot_agenda(db, pid, mid):
    """Marking a meeting held freezes each task item's state at that moment
    (status, due date, assignee names, title) beside the live one."""
    rows = db.execute(
        f"""SELECT g.id, t.title, t.status, t.due_date,
                   COALESCE((SELECT array_agg({core.NAME_SQL} ORDER BY a.position, a.user_id)
                               FROM pm_task_assignees a JOIN users u ON u.id = a.user_id
                              WHERE a.project_id = t.project_id AND a.task_id = t.id), '{{}}') AS names
              FROM pm_meeting_agenda g JOIN pm_tasks t ON t.id = g.task_id AND t.project_id = g.project_id
             WHERE g.project_id = %s AND g.meeting_id = %s""", (pid, mid)).fetchall()
    for r in rows:
        snap = {'status': r['status'], 'due_date': core.iso(r['due_date']),
                'assignee_names': list(r['names'] or []), 'title': r['title']}
        db.execute('UPDATE pm_meeting_agenda SET snapshot_json = %s WHERE id = %s AND project_id = %s',
                   (json.dumps(snap, default=str), r['id'], pid))


def _apply_following(db, c, cur, changed, new_att):
    """'This and following': carry the changed template keys to every LATER
    occurrence that is attached (not detached), still scheduled and has no
    note text, and to the series template. Returns how many occurrences
    (besides this one) changed."""
    pid, sid = c.pid, cur['series_id']
    keys = {k: v for k, v in changed.items() if k in _FOLLOW_KEYS}
    if not keys and new_att is None:
        return 0
    if 'start_time' in keys or 'end_time' in keys:
        # Both times travel together: only this meeting's pair was checked
        # (end >= start), and a later occurrence may hold another end.
        keys['start_time'] = changed.get('start_time', cur['start_time'])
        keys['end_time'] = changed.get('end_time', cur['end_time'])
    later = db.execute(
        """SELECT m.id FROM pm_meetings m
            WHERE m.project_id = %s AND m.series_id = %s AND m.id <> %s
              AND COALESCE(m.detached, 0) = 0 AND m.status = 'scheduled'
              AND (m.meeting_date, COALESCE(m.start_time, ''), m.id) > (%s, %s, %s)
              AND NOT EXISTS (SELECT 1 FROM pm_notes n WHERE n.project_id = m.project_id
                    AND n.meeting_id = m.id AND n.deleted_at IS NULL AND COALESCE(n.body_text, '') <> '')
            ORDER BY m.meeting_date, m.id FOR UPDATE""",
        (pid, sid, cur['id'], cur['meeting_date'], cur['start_time'] or '', cur['id'])).fetchall()
    ids = [r['id'] for r in later]
    cols = sorted(keys)
    vals = [json.dumps(keys[k]) if k == 'agenda_groups' else keys[k] for k in cols]
    if ids and cols:
        db.execute('UPDATE pm_meetings SET ' + ', '.join(f'{k} = %s' for k in cols) +
                   ', updated_by = %s, updated_name = %s, updated_at = CURRENT_TIMESTAMP '
                   'WHERE project_id = %s AND id = ANY(%s::int[])', (*vals, c.uid, c.name, pid, ids))
    tpl_att = None
    if new_att is not None:
        # new_att was validated with THIS meeting's kept ids exempt (someone
        # who left stays on it). Later meetings and the template get only
        # current members / live contacts, plus whoever each already lists.
        members = set(core.member_ids(db, pid))
        live = {r['id'] for r in db.execute(
            'SELECT id FROM pm_contacts WHERE project_id = %s AND deleted_at IS NULL '
            'AND id = ANY(%s::int[])', (pid, new_att['contacts'] or [0])).fetchall()}

        def _fit(own_users, own_contacts):
            return {'users': [u for u in new_att['users'] if u in members or u in own_users],
                    'contacts': [x for x in new_att['contacts'] if x in live or x in own_contacts]}
        for i in ids:
            own = _attendees(db, pid, i)
            _set_attendees(db, pid, i, _fit(set(own['users']), set(own['contacts'])))
        tpl_att = _fit(set(), set())
    tcols = list(cols)
    tvals = list(vals)
    if tpl_att is not None:
        tcols.append('attendee_json')
        tvals.append(json.dumps(tpl_att))
    if tcols:
        db.execute('UPDATE pm_meeting_series SET ' + ', '.join(f'{k} = %s' for k in tcols) +
                   ', updated_at = CURRENT_TIMESTAMP WHERE id = %s AND project_id = %s',
                   (*tvals, sid, pid))
    return len(ids)


# ─── AI action items (the routes; the executor lives in ai_module) ───────────

def _ai():
    """ai_module, or None (late import — it is the app's — never raises)."""
    try:
        import ai_module
        return ai_module
    except Exception:
        return None


def _tm():
    """This server's TEST_MODE as ai_jobs stores it (ai_module's own rule:
    a test server sees only its own jobs)."""
    ai = _ai()
    try:
        return ai._tm() if ai else (1 if core.d.get('test_mode') else 0)
    except Exception:
        return 1 if core.d.get('test_mode') else 0


def _ai_on():
    ai = _ai()
    try:
        return bool(ai and ai.enabled())
    except Exception:
        return False


def _routes_ai(app):

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>/ai', methods=['POST'], endpoint='pm_meeting_ai')
    @core.wrap
    def pm_meeting_ai(db, uid, pid, mid):
        # 'edit', not 'contribute': the suggestions exist to become tasks.
        c = core.ctx(db, pid, 'edit', lock=True)
        if not _ai_on():
            raise _refuse(404, _NOT_FOUND)
        ai = _ai()
        m = _meeting_row(db, pid, mid, lock=True)
        if not _note_has_text(db, pid, mid):
            raise _refuse(409, 'Write some meeting notes first.')
        db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (f'ai_jobs:pm_meeting:{int(mid)}',))
        if m['ai_job_id']:
            live = db.execute("SELECT id FROM ai_jobs WHERE id = %s AND kind = %s AND test_mode = %s "
                              "AND status IN ('queued', 'running')",
                              (m['ai_job_id'], ai.PM_ACTION, _tm())
                              ).fetchone()
            if live:
                return jsonify({'success': True, 'queued': True, 'job_id': live['id'],
                                'existing': True, 'rev': c.project['rev']}), 202
        if ai.count_active() >= ai.slot_limit():
            n = ai.slot_limit()
            raise _refuse(429, f"All {n} AI processing slot{'s are' if n != 1 else ' is'} busy. "
                               'Try again in a minute.')
        if not ai.any_capable(db, 'infer'):
            try:
                msg = ai._unreachable_text()
            except Exception:
                msg = 'No server can run the AI model right now.'
            raise _refuse(503, msg)
        jid = ai.enqueue(db, ai.PM_ACTION, requested_by=uid, payload={'pid': pid, 'mid': mid})
        db.execute('UPDATE pm_meetings SET ai_job_id = %s WHERE id = %s AND project_id = %s', (jid, mid, pid))
        rev = core.touch(db, pid)
        core.activity(db, c, 'ai', 'meeting', mid,
                      f"asked the AI to suggest action items for {core.quote(m['title'])}")
        db.commit()
        ai.kick()
        core.syslog('PM_MEETING_AI', pid, meeting_id=mid, job_id=jid)
        return jsonify({'success': True, 'queued': True, 'job_id': jid, 'rev': rev}), 202

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>/ai', methods=['GET'], endpoint='pm_meeting_ai_state')
    @core.wrap
    def pm_meeting_ai_state(db, uid, pid, mid):
        core.ctx(db, pid)
        if not _ai_on():        # every AI route is 404 while Settings → AI is off
            raise _refuse(404, _NOT_FOUND)
        return jsonify(_ai_block(db, _meeting_row(db, pid, mid)))

    @app.route('/api/projects/<int:pid>/meetings/<int:mid>/ai', methods=['DELETE'],
               endpoint='pm_meeting_ai_clear')
    @core.wrap
    def pm_meeting_ai_clear(db, uid, pid, mid):
        c = core.ctx(db, pid, 'edit', lock=True)
        if not _ai_on():
            raise _refuse(404, _NOT_FOUND)
        m = _meeting_row(db, pid, mid, lock=True)
        if not m['ai_job_id'] and not m['ai_items_json'] and m['ai_tz'] is None:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev']})
        if m['ai_job_id']:
            # A job still running answers into nothing (the store is
            # conditional on ai_job_id) — and is asked to stop.
            db.execute("UPDATE ai_jobs SET cancel_requested = 1 WHERE id = %s AND kind = 'pm_action_items' "
                       "AND status IN ('queued', 'running')", (m['ai_job_id'],))
        db.execute("UPDATE pm_meetings SET ai_job_id = NULL, ai_items_json = '', ai_at = NULL, "
                   'ai_notes_rev = NULL WHERE id = %s AND project_id = %s', (mid, pid))
        db.execute("DELETE FROM notifications WHERE kind = 'project' AND read_at IS NULL AND field_key = %s",
                   (f'pm:{int(pid)}:m:{int(mid)}:ai',))
        rev = core.touch(db, pid)
        core.activity(db, c, 'ai', 'meeting', mid,
                      f"cleared the AI action-item suggestions for {core.quote(m['title'])}")
        db.commit()
        core.syslog('PM_MEETING_AI_CLEAR', pid, meeting_id=mid)
        return jsonify({'success': True, 'rev': rev})


# ─── Session-free helpers for ai_module's executor (worker thread) ───────────

def _module_on():
    try:
        return bool(core is not None and core.d['module_enabled']('projects'))
    except Exception:
        return False


def meeting_ai_input(db, pid, mid):
    """What the model reads, or None (module off, project archived or gone,
    meeting gone, no note text). Never reads the session. Returns
    {text, rev (the note's), members: [{token 'P1', id, name}], lines,
    meeting_date, title}. Members = current members who can use the module,
    by name — tokens are how an owner is mapped back to an id."""
    if not _module_on():
        return None
    m = db.execute(
        """SELECT m.id, m.title, m.meeting_date FROM pm_meetings m
             JOIN pm_projects p ON p.id = m.project_id
            WHERE m.id = %s AND m.project_id = %s AND p.status <> 'archived'""", (mid, pid)).fetchone()
    if not m:
        return None
    note = _live_note(db, pid, mid)
    text = (note['body_text'] or '').strip() if note else ''
    if not text:
        return None
    rows = db.execute(
        f"""SELECT m.user_id, {core.NAME_SQL} AS name FROM pm_members m JOIN users u ON u.id = m.user_id
             WHERE m.project_id = %s AND {core.access_sql('m.user_id')}
             ORDER BY lower({core.NAME_SQL}), m.user_id""", (pid,)).fetchall()
    members = [{'token': f'P{i + 1}', 'id': r['user_id'], 'name': r['name'] or ''}
               for i, r in enumerate(rows)]
    return {'text': text, 'rev': note['rev'], 'members': members,
            'lines': [ln.strip() for ln in text.split('\n') if ln.strip()],
            'meeting_date': core.iso(m['meeting_date']), 'title': m['title'] or ''}


def meeting_ai_store(db, pid, mid, job_id, items, rev, requester=None):
    """Write the validated suggestions (called by ai_module's executor; it
    never reads the session). Project row lock first (the module's order),
    then a conditional UPDATE on ai_job_id — a newer request, a cleared list
    or a deleted meeting / project makes it a no-op (returns False). A re-run
    of the same job overwrites (idempotent). Notifies the requester
    ('meeting_ai'), commits. Returns True when stored."""
    if not _module_on():
        return False
    p = db.execute("SELECT id, status FROM pm_projects WHERE id = %s FOR UPDATE", (pid,)).fetchone()
    if not p or p['status'] == 'archived':
        db.rollback()
        return False
    clean = []
    for it in items or ():
        if isinstance(it, dict) and isinstance(it.get('text'), str):
            clean.append({'text': it['text'][:200],
                          'owner_id': it.get('owner_id') if isinstance(it.get('owner_id'), int) else None,
                          'due': it.get('due') if isinstance(it.get('due'), str) else None})
    r = db.execute(
        'UPDATE pm_meetings SET ai_items_json = %s, ai_at = CURRENT_TIMESTAMP, ai_notes_rev = %s '
        'WHERE id = %s AND project_id = %s AND ai_job_id = %s RETURNING title',
        (json.dumps(clean), rev, mid, pid, job_id)).fetchone()
    if not r:
        db.rollback()
        return False
    core.touch(db, pid)
    if requester is None:
        j = db.execute('SELECT requested_by FROM ai_jobs WHERE id = %s', (job_id,)).fetchone()
        requester = j['requested_by'] if j else None
    if requester:
        core.notify(db, pid, [requester], 'meeting_ai', core.link(pid, 'meetings', meeting=mid),
                    f'm:{int(mid)}:ai', subject=r['title'] or '')
    db.commit()
    core.syslog('PM_MEETING_AI_STORED', pid, meeting_id=mid, job_id=job_id, items=len(clean))
    return True


# ─── Registration ─────────────────────────────────────────────────────────────

def register(app, core_ns):
    """Called once by projects_module.register() (after the docs module) with
    its `core` namespace. Installs the meeting routes (all under the url
    trees that module's gate already owns)."""
    global core
    core = core_ns
    _routes_meetings(app)
    _routes_ai(app)
    return core
