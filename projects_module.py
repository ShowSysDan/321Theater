"""Projects (3.49.0) — private projects (a festival, a PA install…) with
tasks, dependencies, linked shows, contacts and discussion. Budgets, files
and notes live in projects_docs_module.py, which registers itself through
the `core` namespace built here.

SANDBOXED like chat_module / find_module: never imports app.py; ONE
`projects_module.register(app, **deps)` call wires it in. It owns the pm_*
tables ("project" already means Overhead & Project Crew, hence the prefix)
and writes to main-app tables in exactly two places: a show created from a
task / the Overview (through the injected `create_show`, the same inserts
`new_show` makes) and `notifications` (through the injected `notify_users`).

The two rules everything below protects
- GATED (was "HIDDEN" until 3.66.0 — the module is being rolled out, so its
  EXISTENCE no longer needs concealing: a project's name may appear on crew
  it requested, the Labor Scheduler, Home timeline and Labor Overview; a
  link into it is drawn only for members). Module key `projects`, default
  OFF, and even when ON only users with a `pm_access` row (or, for the
  project pages only, an admin — support access) see anything. For everyone else EVERY url equal to
  or under /projects, /api/projects or /settings/projects — any method,
  routed or not — answers exactly like a url that does not exist: the ONE
  before_request gate aborts 404 before Flask could answer 405 / OPTIONS.
  That is also why the module's CSS/JS are not under static/: they are in
  projects_assets/ and served only by the gated /projects/assets/<name>.
- PRIVATE. A project is readable by its pm_members rows — plus explicit
  admin SUPPORT access (3.75.0, the owner's call): while the module is ON
  every admin (not a document viewer) may open any project from Settings →
  Projects; ctx() treats a non-member admin as role 'support' (editor-like,
  never the owner's rights; the page shows a banner saying so). No session,
  expiry or activity row. Nothing else bypasses membership: `ctx()` is the
  single door, any other non-member gets the same
  404 as "no such project", and every child row is fetched with
  `WHERE id = %s AND project_id = %s` (never by id alone), so an id from
  someone else's project is just "Not found". Project content (names,
  titles, bodies, contact details) never reaches the audit log, syslog or
  any log line: `core.syslog()` writes verbs + integer ids only and the
  catch-all in `wrap` logs the exception TYPE, never its text (psycopg2
  messages can quote row values). The project's own history is pm_activity.
  The ONE `log_audit` call in this module is the master switch's
  SETTINGS_CHANGE row — the same row Settings → Modules writes, where every
  admin sees the switch (the owner's call). Who was granted access and which
  project was deleted never go to the Audit Log (every admin reads it):
  grant / revoke / orphan delete leave their trail in
  syslog (ids only).

Meetings (3.75.0) live in projects_meetings_module.py, registered through
`core` like the docs module. They are their OWN entity (like markers): never
read by dependencies, conflicts, shift plans, alerts or task counts. A
task's `meeting_id` marks it as an action item of that meeting. Meeting
notes are pm_notes rows (meeting_id set) any member may edit — viewers
included — through ctx need 'contribute' (`can_note`).

Project crew (3.66.0) — labor requested FROM a project, scheduled in
Overhead & Project Crew
- A project owns at most ONE overhead_projects bucket
  (`overhead_projects.pm_project_id`, partial unique index); it is created
  by the project, never adopted by name. Sub-groups may name a task
  (`overhead_labor_groups.pm_task_id`, optional). The scheduler sees the
  project tag on every surface overhead work shows; the project's Crew tab
  shows whether each line is scheduled and who.
- Project members edit only UNSCHEDULED lines (a scheduled one is 409);
  hours show to anyone who may see the Crew tab, $ only to members who pass
  budget_visibility AND hold the labor-report right (no rate in the
  payload otherwise). The figures feed the Budget tab's Crew labor block.
- Lock order: the project row FIRST (`crew_lock`), then overhead rows.
  Every overhead write route in app.py (lines, groups, days, project
  PUT/DELETE, template PUT/generate, audit_undo) takes `_oh_crew_lock`
  before writing when the bucket belongs to a project; a route that ever
  moves a line between groups must lock BOTH buckets. `on_crew_changed`
  notifies (`crew_set` / `crew_unset`, key pm:<pid>:crew:<line>) and writes
  activity (entities crew / crew_bucket); it re-raises only when the
  transaction is already lost. Deleting the project unlinks the bucket —
  its shifts stay (they are payroll history). Syslog PM_CREW_* (ids only).

Calling convention (BE-docs uses the same, via `core`)
    @app.route('/api/projects/<int:pid>/tasks', methods=['POST'], endpoint='pm_task_create')
    @core.wrap
    def pm_task_create(db, uid, pid):
        c = core.ctx(db, pid, 'edit', lock=True)     # membership + rights, FOR UPDATE
        ...writes...
        rev = core.touch(db, pid)                    # every write bumps the project rev
        core.activity(db, c, 'created', 'task', tid, detail)
        db.commit()
        core.syslog('PM_TASK_CREATE', pid, task_id=tid)
        return jsonify({'success': True, 'rev': rev, ...})
`wrap` opens / closes the connection and turns `core.Refuse(code, msg)` into
`{'error': msg}`; it never commits. EVERY mutating route passes lock=True
(writes to one project are serialized on its pm_projects row); GETs never
lock and never write (hover prefetch, polls).

Multi-user: no websockets (the app has none). Open pages poll
`GET /api/projects/<pid>/rev` and refetch the state bundle when it moved.

Several people per task (3.67.0): pm_task_assignees is the list (bundle
`assignee_ids`); pm_tasks.assignee_id is only kept = the first of them for
older readers. Teams (pm_teams) are a shortcut that copies members onto a
task. A dependency may carry an ACCEPTED overlap (pm_task_deps.overlap_days
+ a required reason): within it the dependent is not in conflict.

Dependencies are finish-to-start in calendar days (§ "Scheduling" below).
A save may leave a dependent starting too early — that is REPORTED
(`conflict` on the task, a notification) and never auto-fixed: dates move
only through shift-preview → shift, where the person approves the exact
list of moves (the token) first.
"""

import hashlib
import json
import math
import os
import re
import shutil
import types
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (abort, g, has_request_context, jsonify, redirect, render_template,
                   request, send_file, session)
from werkzeug.exceptions import HTTPException

MODULE_KEY = 'projects'
_SETTING = 'module_projects_enabled'

# The three url trees the gate owns, and the two that are admin pages (they
# work with the module OFF and for an admin without pm_access, so an admin
# can switch it on and grant themself first).
_GATED = ('/projects', '/api/projects', '/settings/projects')
_ADMIN = ('/settings/projects', '/api/projects/admin')

# Served by /projects/assets/<name> from the repo-root directory
# projects_assets/. A fixed allow-list: the name never reaches the
# filesystem unless it is one of these.
_ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'projects_assets')
_ASSETS = {
    'projects.css': 'text/css', 'projects_gantt.css': 'text/css',
    'projects_docs.css': 'text/css', 'projects.js': 'text/javascript',
    'projects_gantt.js': 'text/javascript', 'projects_docs.js': 'text/javascript',
    'projects_nav.js': 'text/javascript', 'projects_help.js': 'text/javascript',
    'projects_meetings.css': 'text/css', 'projects_meetings.js': 'text/javascript',
}

PROJECT_STATUSES = ('planning', 'active', 'on_hold', 'done', 'archived')
BUDGET_VISIBILITY = ('members', 'editors', 'owner')
TASK_STATUSES = ('todo', 'doing', 'blocked', 'done')
_PROJECT_STATUS_LABEL = {'planning': 'Planning', 'active': 'Active', 'on_hold': 'On hold',
                         'done': 'Done', 'archived': 'Archived'}
_TASK_STATUS_LABEL = {'todo': 'To do', 'doing': 'In progress', 'blocked': 'Blocked', 'done': 'Done'}

# Hard limits: a 400 with a plain message, never a truncation.
LIMITS = types.MappingProxyType({
    'tasks': 2000, 'contacts': 500, 'budget_lines': 1000, 'sources_per_line': 20,
    'files': 2000, 'notes': 500, 'members': 100, 'depends_on': 50, 'owned_projects': 200,
    'markers': 500, 'shows': 500, 'link_shows': 50, 'assignees': 50, 'teams': 100,
    'crew_lines': 3000,
    # Meetings (3.75.0): per project / per meeting; a series materializes
    # at most 'series_occurrences' meetings.
    'meetings': 2000, 'meeting_attendees': 100, 'agenda_items': 200, 'series_occurrences': 104,
    # Budget line worksheets (3.76.0): rows per line.
    'worksheet_rows': 100,
})
# Text caps (characters). Over the cap is a 400 '<Field> is too long.'.
CAPS = types.MappingProxyType({
    'title': 200, 'short': 120, 'email': 254, 'long': 10000, 'comment': 4000,
    'url': 500, 'q': 200, 'activity': 300,
})

_INT_MAX = 2147483647            # PostgreSQL INTEGER: a bigger id can't exist
_DATE_MAX = date(2200, 12, 31)   # the last date parse_date accepts
_COLOR_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_ENTITY_RE = re.compile(r'^[a-z_]{1,30}$')
# Budget activity is hidden from members who may not see the budget — every
# reader of pm_activity goes through _activity_rows(), which applies this.
# 'budget_limit' (3.76.0): the overall / per-category budget limits.
BUDGET_ENTITIES = ('budget_line', 'budget_source', 'budget_limit')

_NAME_SQL = "COALESCE(NULLIF(TRIM(u.display_name), ''), u.username)"


def _access_sql(expr):
    """SQL for "this user id can use the module right now": a pm_access row
    on an account that can sign in and get here — not a document viewer
    (viewers are confined to /viewer; has_access() is False for them whatever
    the table says), not locked, not awaiting approval. Locking is how a
    person is offboarded, and they keep their pm_access and pm_members rows:
    without this a locked account could be handed ownership and would be sent
    the alerts for its tasks instead of the owner. The module switch itself
    is checked separately — it is the same for everyone."""
    return (f"(EXISTS (SELECT 1 FROM pm_access a_ WHERE a_.user_id = {expr}) AND NOT EXISTS "
            f"(SELECT 1 FROM users v_ WHERE v_.id = {expr} AND (COALESCE(v_.is_document_viewer, 0) = 1 "
            f"OR COALESCE(v_.is_locked, 0) = 1 OR COALESCE(v_.pending_approval, 0) = 1)))")


# Someone an admin may grant access to / an owner may add: an approved,
# unlocked account that isn't a document viewer. 321Theater flags only —
# never is_app_*.
_USABLE_USER_SQL = ("COALESCE(u.is_locked, 0) = 0 AND COALESCE(u.pending_approval, 0) = 0 "
                    "AND COALESCE(u.is_document_viewer, 0) = 0")

_NOTIFY_TITLES = {
    'invite': 'Added to a project', 'owner': 'You are now the owner',
    'assign': 'Assigned to you', 'mention': 'Mentioned you',
    'conflict': 'Schedule conflict', 'shift': 'Dates moved', 'due': 'Due soon',
    'overdue': 'Overdue', 'budget': 'Budget line over its estimate',
    'crew_set': 'Crew scheduled', 'crew_unset': 'Crew no longer scheduled',
    'meeting': 'Meeting', 'meeting_ai': 'Action items ready',
}

_VIEW_ONLY = 'You have view-only access to this project.'
_OWNER_ONLY = 'Only the project owner can do that.'
_ARCHIVED = 'This project is archived.'
_NOT_FOUND = 'Not found.'

# Every pm_projects column, plus its two timestamps as timestamptz (what the
# browser gets — see CLAUDE.md "Sending timestamps to browser JS").
_PROJECT_COLS = ('p.*, p.created_at::timestamptz AS created_tz, '
                 'p.updated_at::timestamptz AS updated_tz')

_core = None        # the shared namespace (set by register)
_enabled_failed = False     # projects_enabled() already logged a failure
_d = {}             # the deps dict register() was given (also core.d)


class Refuse(Exception):
    """Raised anywhere under `wrap` to answer `{'error': message}` with
    `code`. `extra` keys ride along in the JSON (e.g. a 409's current state)."""

    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


class WriteLost(Exception):
    """A helper that swallows its own errors (notify_users) lost the
    transaction. Under `wrap` this is the generic 500 — the person retries;
    nothing was saved and nothing claims otherwise."""


class _Ctx(dict):
    """What ctx() returns: a dict whose keys also read as attributes
    (c.uid / c['uid'])."""

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k)


# ─── Access ───────────────────────────────────────────────────────────────────

def _is_under(path, bases):
    return any(path == b or path.startswith(b + '/') for b in bases)


def _module_on(db):
    """The module switch, read straight from app_settings (missing row = off)."""
    r = db.execute('SELECT value FROM app_settings WHERE key = %s', (_SETTING,)).fetchone()
    return bool(r) and r['value'] == '1'


def has_access():
    """True when the module is ON and the signed-in user has a pm_access row.
    False without a request / session user and for document viewers. ONE
    statement, memoized on flask.g for the request (the gate, the nav and
    the route share it); a failure is not memoized. RAISES on a database
    outage — routes must 503, never act on a guess (display code uses the
    context processor's projects_enabled(), which returns False instead)."""
    if _core is None or not has_request_context():
        return False
    uid = session.get('user_id')
    if not uid or session.get('is_document_viewer'):
        return False
    memo = g.get('_pm_access')
    if memo is not None:
        return memo
    db = _d['get_db']()
    try:
        r = db.execute(
            'SELECT (SELECT value FROM app_settings WHERE key = %s) AS on_, '
            'EXISTS (SELECT 1 FROM pm_access WHERE user_id = %s) AS ok',
            (_SETTING, uid)).fetchone()
    finally:
        db.close()
    ok = bool(r) and r['on_'] == '1' and bool(r['ok'])
    g._pm_access = ok
    return ok


# ─── Admin support access (3.75.0) ────────────────────────────────────────────
# The owner's call (revised): while the module is ON, an administrator (role
# admin, not a document viewer) has SUPPORT access to EVERY project — no
# session, no expiry, no start / end step and no activity row. Settings →
# Projects lists every project with an "Open" link. ctx() admits such an
# admin to a project they are not a member of as role 'support' (editor-like,
# never the owner's rights; a read-only admin stays view-only; a member's own
# role wins). has_access() is NOT widened: the nav, My Work, creating
# projects, notification preferences, notices, lists and search stay
# pm_access + membership only — a support admin is never notified, never
# assignable, never an attendee.


def _support_admin():
    """The session is an admin: signed in, role admin, not a document viewer
    (viewers are confined to /viewer)."""
    return (has_request_context() and bool(session.get('user_id'))
            and session.get('user_role') == 'admin'
            and not session.get('is_document_viewer'))


def _module_on_memo(db=None):
    """The module switch for this request, memoized on flask.g (the gate,
    wrap and ctx may all ask). Uses `db` when given, else a pooled
    connection of its own. RAISES on an outage, like has_access()."""
    memo = g.get('_pm_module_on')
    if memo is not None:
        return memo
    if db is not None:
        on = _module_on(db)
    else:
        own = _d['get_db']()
        try:
            on = _module_on(own)
        finally:
            own.close()
    g._pm_module_on = on
    return on


def support_active(pid=None, db=None):
    """True when this request is an admin and the module is ON — support
    access to any project (ctx() still lets a member's own role win)."""
    if _core is None or not _support_admin():
        return False
    return _module_on_memo(db)


def support_any():
    """The gate's support rule: an admin, module ON."""
    return support_active()


def _may_enter():
    """The gate's rule for the module's non-admin trees: module access, or
    an admin in support (see support_any)."""
    return has_access() or support_any()


def _username():
    if has_request_context():
        return session.get('username') or 'unknown'
    return 'system'


def _log_ids(ids):
    """` k=v` pairs for a log line — integers only. Anything that is not an
    int (or a list of ints) is DROPPED, so a caller can never put project
    text into syslog by passing the wrong variable."""
    out = []
    for k, v in ids.items():
        if isinstance(v, bool):
            out.append(f' {k}={int(v)}')
        elif isinstance(v, int):
            out.append(f' {k}={v}')
        elif isinstance(v, (list, tuple, set)) and all(
                isinstance(x, int) and not isinstance(x, bool) for x in v):
            out.append(f" {k}={','.join(str(x) for x in sorted(v))}")
    return ''.join(out)


def syslog(event, pid=None, **ids):
    """`PM_<VERB> project_id=<pid> <k>=<int> … by=<username>` — ids and verbs
    only (the syslog server and its readers are outside the project)."""
    try:
        head = f'{event} project_id={int(pid)}' if pid is not None else event
        _d['syslog_logger'].info(f'{head}{_log_ids(ids)} by={_username()}')
    except Exception:
        pass        # logging must never break a request


def _log_failure(where, exc, **ids):
    """An unexpected exception: its TYPE and where it was raised (file:line
    inside this package), never str(exc) — a database error message can
    quote the row it choked on."""
    try:
        at = ''
        tb = exc.__traceback__
        while tb is not None:
            fn = os.path.basename(tb.tb_frame.f_code.co_filename)
            if fn.startswith('project'):
                at = f'{fn}:{tb.tb_lineno}'
            tb = tb.tb_next
        _d['syslog_logger'].error(
            f'PM_ERROR at={where} type={type(exc).__name__} where={at or "-"}'
            f'{_log_ids(ids)} by={_username()}')
    except Exception:
        pass


def wrap(fn):
    """The one view decorator: `fn(db, uid, **url_args)` with a connection
    that is always closed. Refuse → its JSON; wrap never commits (a view
    that returns without committing changed nothing). The gate already
    checked access; it is checked again here (memoized, free) so a route
    registered outside the gated prefixes by mistake still 404s. An admin
    in support passes too (_may_enter); ctx() then decides per project."""
    @wraps(fn)
    def view(**kw):
        if not _may_enter():
            abort(404)
        return _run(fn, kw)
    return view


def wrap_admin(fn):
    """`wrap` for the admin pages: the admin ROLE instead of module access
    (they work with the module off). No project semantics — an admin is not
    a member of anything here."""
    @wraps(fn)
    def view(**kw):
        if not session.get('user_id') or session.get('user_role') != 'admin':
            abort(404)
        return _run(fn, kw)
    return view


def _run(fn, kw):
    uid = session['user_id']
    db = _d['get_db']()
    try:
        return fn(db, uid, **kw)
    except Refuse as r:
        db.rollback()
        return jsonify(dict(r.extra, error=r.message)), r.code
    except (HTTPException, _d['db_unavailable']):
        raise           # abort() and the 503 outage handler keep working
    except Exception as e:
        # Never the app's generic 500 path for project routes: it logs the
        # full traceback (exception text included) and echoes a detail to
        # the browser. Type + location only.
        try:
            db.rollback()
        except Exception:
            pass
        _log_failure(request.endpoint or '-', e)
        return jsonify({'error': 'Something went wrong. Try again.'}), 500
    finally:
        db.close()


def ctx(db, pid, need='view', lock=False):
    """THE door to a project. Returns
    {pid, uid, name, project (row dict), role, can_edit, can_manage,
     can_comment, can_note, can_budget, readonly, archived, support} or
    raises Refuse.

    - not a member / no such project → 404 'Not found.' (identical) — unless
      the session is an ADMIN and the module is ON (3.75.0, support_active()):
      then role = 'support', rights like an editor (edit, comment, notes,
      budget) but never the owner's (can_manage False: no member add /
      transfer / delete / settings). A member's own role always wins.
    - readonly = the raw session rule (is_readonly or is_restricted — read-only
      ADMINS too): such an account can view only (in support as well).
    - archived: 'edit' / 'comment' / 'contribute' / 'budget_edit' → 403 for
      everyone. The owner's reopen (PUT status) and DELETE do their own
      checks on 'view' / 'owner'.
    - 'edit' → owner, editor or support; 'owner' → the owner; 'comment' →
      can_edit, or a viewer while viewers_can_comment; 'contribute' (3.75.0:
      a meeting's notes) → ANY role, viewers included (can_note).
    - 'budget' → can_budget, else **404** (a member who may not see the
      budget must not learn it has content). 'budget_edit' = that AND edit.
    - lock=True → FOR UPDATE on the pm_projects row: every mutating route.
      Reads flask.session — never call it from a thread or a job."""
    if need not in ('view', 'edit', 'owner', 'comment', 'contribute', 'budget', 'budget_edit'):
        raise ValueError(need)
    uid = session['user_id']
    if not isinstance(pid, int) or not 0 < pid <= _INT_MAX:
        raise Refuse(404, _NOT_FOUND)
    lock_sql = 'FOR UPDATE OF p' if lock else ''
    row = db.execute(
        f"""SELECT {_PROJECT_COLS}, m.role AS my_role, {_NAME_SQL} AS my_name
              FROM pm_projects p
              JOIN pm_members m ON m.project_id = p.id AND m.user_id = %s
              JOIN users u ON u.id = m.user_id
             WHERE p.id = %s {lock_sql}""",
        (uid, pid)).fetchone()
    support = False
    if not row and support_active(pid, db):
        # Admin support: the project row alone (locked the same way), and
        # the admin's own name — every write under support carries it in
        # the project's activity.
        row = db.execute(
            f"""SELECT {_PROJECT_COLS}, NULL AS my_role,
                       (SELECT {_NAME_SQL} FROM users u WHERE u.id = %s) AS my_name
                  FROM pm_projects p WHERE p.id = %s {lock_sql}""",
            (uid, pid)).fetchone()
        support = bool(row)
    if not row:
        raise Refuse(404, _NOT_FOUND)
    role = 'support' if support else row['my_role']
    if lock:
        # The join above read my member row BEFORE waiting for the lock: a
        # removal / role change / ownership transfer that committed while
        # this request waited would be invisible. Read it again now that
        # the project is ours — this is what makes two racing owner actions
        # see each other. (Support: the grant is checked again too; someone
        # who became a member meanwhile acts as that member.)
        m = db.execute('SELECT role FROM pm_members WHERE project_id = %s AND user_id = %s',
                       (pid, uid)).fetchone()
        if m:
            role, support = m['role'], False
        elif support_active(pid, db):
            role, support = 'support', True
        else:
            raise Refuse(404, _NOT_FOUND)
    p = {k: row[k] for k in row.keys() if k not in ('my_role', 'my_name')}
    readonly = bool(session.get('is_readonly') or session.get('is_restricted'))
    archived = p['status'] == 'archived'
    writer = role in ('owner', 'editor', 'support') and not readonly
    vis = p['budget_visibility']
    can_budget = (role in ('owner', 'support') or (vis == 'editors' and role == 'editor')
                  or vis == 'members')
    c = _Ctx(
        pid=pid, uid=uid, name=row['my_name'] or '', project=p, role=role,
        readonly=readonly, archived=archived, support=support,
        can_edit=writer and not archived,
        can_manage=role == 'owner' and not readonly,
        can_comment=(not readonly and not archived
                     and (role in ('owner', 'editor', 'support')
                          or (role == 'viewer' and bool(p['viewers_can_comment'])))),
        can_note=not readonly and not archived,
        can_budget=can_budget)
    if need in ('budget', 'budget_edit') and not can_budget:
        raise Refuse(404, _NOT_FOUND)
    if need in ('edit', 'comment', 'contribute', 'budget_edit'):
        if archived:
            raise Refuse(403, _ARCHIVED)
        ok = {'comment': c.can_comment, 'contribute': c.can_note}.get(need, writer)
        if not ok:
            raise Refuse(403, _VIEW_ONLY)
    if need == 'owner' and not c.can_manage:
        raise Refuse(403, _OWNER_ONLY)
    return c


# ─── Input helpers (each raises Refuse(400, …); bad input is never a 500) ─────

def _body():
    """The request's JSON object. Anything else (no JSON, a list, a string,
    absurd nesting) is a 400."""
    try:
        data = request.get_json(silent=True)
    except RecursionError:
        data = None
    if not isinstance(data, dict):
        raise Refuse(400, 'Bad request.')
    return data


def clean_text(v, max, field='Text', required=False, line=False):
    """A str: stripped, NUL removed (PostgreSQL text can't hold it), CRLF →
    LF; `line=True` also folds all whitespace to single spaces (titles,
    names). Over `max` → 400 '<Field> is too long.' — NEVER truncated: the
    person must know their text did not fit."""
    if v is None:
        v = ''
    if not isinstance(v, str):
        raise Refuse(400, f'{field} must be text.')
    s = v.replace('\x00', '').replace('\r\n', '\n').replace('\r', '\n').strip()
    try:
        s.encode('utf-8')
    except UnicodeEncodeError:      # a lone surrogate from "\ud800" in JSON
        raise Refuse(400, f'{field} has unreadable characters.')
    if line:
        s = ' '.join(s.split())
    if len(s) > max:
        raise Refuse(400, f'{field} is too long.')
    if required and not s:
        raise Refuse(400, f'{field} is required.')
    return s


def parse_date(v, field='Date'):
    """ISO YYYY-MM-DD → date, null / '' → None, anything else 400. Years
    outside 1900–2200 are refused: a typo like 20226 would otherwise stretch
    every timeline across centuries."""
    if v is None or v == '':
        return None
    if isinstance(v, str) and _DATE_RE.match(v):
        try:
            d = date.fromisoformat(v)
            if 1900 <= d.year <= 2200:
                return d
        except ValueError:
            pass
    raise Refuse(400, f'{field} is not a valid date.')


def money(v, field='Amount'):
    """None for null / ''; else a finite float, |v| ≤ 1e12, rounded to cents.
    NaN / Infinity / booleans / text are a 400 (DOUBLE PRECISION would store
    NaN happily and poison every total)."""
    if v is None or v == '':
        return None
    if isinstance(v, bool):
        raise Refuse(400, f'{field} is not a valid amount.')
    if isinstance(v, str):
        try:
            v = float(v.strip().replace(',', ''))
        except ValueError:
            raise Refuse(400, f'{field} is not a valid amount.')
    # A JSON integer of 300+ digits is a valid Python int but overflows a
    # float: compare as an int first so it is a 400, never an OverflowError.
    if isinstance(v, int) and abs(v) > 10 ** 12:
        raise Refuse(400, f'{field} is not a valid amount.')
    if not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 1e12:
        raise Refuse(400, f'{field} is not a valid amount.')
    return round(float(v), 2)


def valid_color(v, field='Colour'):
    """'' or #rrggbb (it is written into a style attribute by the client)."""
    if v is None or v == '':
        return ''
    if isinstance(v, str) and _COLOR_RE.match(v):
        return v.lower()
    raise Refuse(400, f'{field} must look like #rrggbb.')


def to_int(v, field='Value', lo=1, hi=_INT_MAX):
    """An integer from JSON (or a digit string): booleans, floats, NaN and
    out-of-range values are a 400."""
    if isinstance(v, str) and re.fullmatch(r'-?\d{1,10}', v.strip()):
        v = int(v.strip())
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise Refuse(400, f'{field} is not valid.')
    return v


def to_flag(v, field='Value'):
    """A JSON boolean (or 0 / 1) → 0 / 1."""
    if v is True or v is False:
        return int(v)
    if isinstance(v, int) and v in (0, 1):
        return v
    raise Refuse(400, f'{field} is not valid.')


def one_of(v, allowed, field='Value'):
    if not isinstance(v, str) or v not in allowed:
        raise Refuse(400, f'{field} is not valid.')
    return v


def _url_id(v):
    """An id from the URL: one PostgreSQL could not hold is simply not found
    (binding it would raise 'integer out of range' → 500)."""
    if not isinstance(v, int) or not 0 < v <= _INT_MAX:
        raise Refuse(404, _NOT_FOUND)
    return v


def iso(d):
    return d.isoformat() if d is not None else None


def ts(v):
    """A timestamp for browser JS — select the column `::timestamptz`."""
    return _d['ts_out'](v) if v is not None else None


def _like(q):
    """A bound ILIKE pattern for user text (%, _ and \\ taken literally)."""
    return '%' + q.replace('\\', '\\\\').replace('%', r'\%').replace('_', r'\_') + '%'


def _quote(title):
    return f'“{title}”'


def _same(old, new):
    """Is a validated value what the row already holds? (NULL text = '',
    a NULL / 0 / 1 flag compares as a number.) Partial updates write — and
    log, and bump the rev for — only what really changed."""
    if isinstance(new, str):
        return (old or '') == new
    if isinstance(new, int):        # ids are ≥ 1, so a NULL never equals one
        return (old or 0) == new
    return old == new


# ─── Shared DB helpers ────────────────────────────────────────────────────────

def touch(db, pid):
    """Bump the project's rev (open pages poll it) — every write, once."""
    return db.execute(
        'UPDATE pm_projects SET rev = rev + 1, updated_at = CURRENT_TIMESTAMP '
        'WHERE id = %s RETURNING rev', (pid,)).fetchone()['rev']


def activity(db, c, verb, entity, entity_id, detail):
    """One row of the project's own history. `detail` is a complete plain-text
    fragment that reads after the actor's name ("created task “Hang
    speakers”"); it may hold titles (the table is project-private) but NEVER
    an amount. Over 300 chars it is cut with … (the one sanctioned
    truncation)."""
    detail = ' '.join(str(detail or '').replace('\x00', '').split())
    if len(detail) > CAPS['activity']:
        detail = detail[:CAPS['activity'] - 1] + '…'
    db.execute(
        'INSERT INTO pm_activity (project_id, user_id, actor_name, verb, entity, entity_id, detail) '
        'VALUES (%s, %s, %s, %s, %s, %s, %s)',
        (c['pid'], c['uid'], c['name'], verb, entity, entity_id, detail))


def _budget_reader_sql(m='m', p='p'):
    """ctx()'s can_budget for a member row, in SQL."""
    return (f"({m}.role = 'owner' OR {p}.budget_visibility = 'members'"
            f" OR ({p}.budget_visibility = 'editors' AND {m}.role = 'editor'))")


def notify(db, pid, user_ids, code, link, key, actor_id=None, subject='', budget_only=False):
    """A bell notification (kind 'project') for `user_ids` ∩ CURRENT members
    of pid ∩ users who CURRENTLY have module access − the actor. Whoever the
    caller names, nobody outside the project (or without access) can receive
    one — the filter is here, not at the call sites. Never reads the session
    (jobs pass no actor). `budget_only`: the subject is budget content, so
    only members who see the budget are told. Caller commits. Returns the ids notified.
    title = the fixed text for `code` (+ ': ' + subject, i.e. a task title),
    body = the project's name (+ ' · by ' + the actor's name); neither is
    ever logged or put in an email subject."""
    want = sorted({int(u) for u in (user_ids or ()) if u} - {actor_id})
    if not want:
        return []
    rows = db.execute(
        f"""SELECT m.user_id, p.name FROM pm_members m
              JOIN pm_projects p ON p.id = m.project_id
             WHERE m.project_id = %s AND m.user_id = ANY(%s::int[])
               AND {_access_sql('m.user_id')}
               {'AND ' + _budget_reader_sql() if budget_only else ''}
             ORDER BY m.user_id FOR SHARE OF m""", (pid, want)).fetchall()
    ids = [r['user_id'] for r in rows]
    if ids:
        # Hold the recipients' pm_access rows until this transaction ends: an
        # admin's revoke (DELETE, then the scrub of their notifications)
        # waits for us, so its scrub sees the row written below instead of
        # missing it and leaving a title in a bell they may no longer read.
        # (A removal from the project waits the same way on the member row
        # locked above.) A row revoked just before we got here is simply
        # not returned.
        held = db.execute('SELECT user_id FROM pm_access WHERE user_id = ANY(%s::int[]) '
                          'ORDER BY user_id FOR SHARE', (ids,)).fetchall()
        held = {r['user_id'] for r in held}
        ids = [i for i in ids if i in held]
    if not ids:
        return []
    title = _NOTIFY_TITLES[code]
    if subject:
        title += ': ' + str(subject)[:120]
    # "<Project> · by <Actor>": who did it, readable without opening it.
    # Project-private like the rest of the row (never logged).
    body = rows[0]['name']
    actor = user_name(db, actor_id) if actor_id else ''
    if actor:
        body += ' · by ' + actor
    # notify_users never raises — but when one of its statements fails, the
    # adapter has already rolled the WHOLE transaction back, taking the
    # caller's own writes with it. Carrying on would commit nothing and
    # still answer "saved". So: same transaction before and after, or stop.
    xid = db.execute('SELECT txid_current() AS x').fetchone()['x']
    _d['notify_users'](db, ids, title, body, link_url=link, kind='project',
                       coalesce_key=f'pm:{int(pid)}:{key}')
    if db.execute('SELECT txid_current() AS x').fetchone()['x'] != xid:
        raise WriteLost()
    return ids


def _link(pid, tab=None, **ids):
    """A relative link into a project, built from ints and fixed tab names."""
    q = ([f'tab={tab}'] if tab else []) + [f'{k}={int(v)}' for k, v in ids.items()]
    return f'/projects/{int(pid)}' + ('?' + '&'.join(q) if q else '')


def _withdraw(db, pid, key, unread_only=True, user_id=None, keep=None):
    """Delete notification rows of one coalesce key (`pm:<pid>:<key>`)."""
    sql = "DELETE FROM notifications WHERE kind = 'project' AND field_key = %s"
    args = [f'pm:{int(pid)}:{key}']
    if unread_only:
        sql += ' AND read_at IS NULL'
    if user_id is not None:
        sql += ' AND user_id = %s'
        args.append(user_id)
    if keep is not None:
        sql += ' AND NOT (user_id = ANY(%s::int[]))'
        args.append(sorted(keep))
    db.execute(sql, args)


def _withdraw_task(db, pid, tid, user_id=None, kinds=None, comments=False):
    """Unread bell rows about ONE task that stopped being true: all of them
    (the task was deleted — `comments=True` also takes the mentions in its
    comments), one person's (they are no longer the assignee), or some
    kinds (`('due', 'overdue')` once it is done). Read rows stay: they are
    history the person has already seen."""
    base = f'pm:{int(pid)}:t:{int(tid)}:'
    pats = [base + k + '%' for k in kinds] if kinds else [base + '%']
    sql = ("DELETE FROM notifications WHERE kind = 'project' AND read_at IS NULL "
           "AND field_key LIKE ANY(%s)")
    args = [pats]
    if user_id is not None:
        sql += ' AND user_id = %s'
        args.append(user_id)
    db.execute(sql, args)
    if comments:
        keys = [f'pm:{int(pid)}:c:{r["id"]}' for r in db.execute(
            'SELECT id FROM pm_comments WHERE project_id = %s AND task_id = %s', (pid, tid)).fetchall()]
        if keys:
            db.execute("DELETE FROM notifications WHERE kind = 'project' AND read_at IS NULL "
                       "AND field_key = ANY(%s)", (keys,))


def _purge_file_comments(db, pid, fid):
    """A purged file takes its comments with it. pm_comments.file_id is a
    plain INTEGER (pm_files is created later in PG_SCHEMA, so an FK there
    fails), and no cascade would be right anyway: ON DELETE SET NULL would
    turn every one of them into a project discussion post, because "no
    task, no file" is exactly how one is recognised. The unread, un-emailed
    mention notices go with them (`_withdraw`'s rule) — their link would
    land on a file that no longer exists. Called by pm_file_purge, which
    destroys the bytes; ARCHIVING a file leaves its comments reachable."""
    ids = [r['id'] for r in db.execute(
        'SELECT id FROM pm_comments WHERE project_id = %s AND file_id = %s', (pid, fid)).fetchall()]
    if not ids:
        return 0
    db.execute("DELETE FROM notifications WHERE kind = 'project' AND read_at IS NULL "
               'AND emailed_at IS NULL AND field_key = ANY(%s)',
               ([f'pm:{int(pid)}:c:{i}' for i in ids],))
    db.execute('DELETE FROM pm_comments WHERE project_id = %s AND file_id = %s', (pid, fid))
    return len(ids)


def _withdraw_budget(db, pid):
    """Budget notices ('pm:<pid>:b:<line>'), and mentions in a comment on a
    budget-only file, held by anyone who may no longer see the budget —
    after a change of owner, of a member's role or of the project's budget
    visibility, or when a file becomes budget-only. Read ones too: the row
    names a budget line or the file. The rule is ctx()'s can_budget, in SQL."""
    db.execute(
        f"""DELETE FROM notifications n
            WHERE n.kind = 'project'
              AND (n.field_key LIKE %s OR n.field_key IN (
                   SELECT 'pm:' || c.project_id || ':c:' || c.id
                     FROM pm_comments c JOIN pm_files f ON f.id = c.file_id
                    WHERE c.project_id = %s AND f.budget_only = 1))
              AND NOT EXISTS (
                  SELECT 1 FROM pm_members m JOIN pm_projects p ON p.id = m.project_id
                   WHERE m.project_id = %s AND m.user_id = n.user_id
                     AND {_budget_reader_sql()})""",
        (f'pm:{int(pid)}:b:%', pid, pid))


def _scrub(db, pid=None, user_id=None):
    """Remove notifications, READ ones too, when their reader may no longer
    know: a whole project (deleted), one member of it (removed / left), or
    everything a user holds (module access revoked)."""
    sql, args = "DELETE FROM notifications WHERE kind = 'project'", []
    if pid is not None:
        sql += ' AND field_key LIKE %s'
        args.append(f'pm:{int(pid)}:%')
    if user_id is not None:
        sql += ' AND user_id = %s'
        args.append(user_id)
    if not args:
        raise ValueError('scrub needs a project or a user')
    db.execute(sql, args)


def member_ids(db, pid):
    return [r['user_id'] for r in db.execute(
        'SELECT user_id FROM pm_members WHERE project_id = %s ORDER BY user_id', (pid,)).fetchall()]


def user_name(db, uid):
    if not uid:
        return ''
    r = db.execute(f'SELECT {_NAME_SQL} AS n FROM users u WHERE u.id = %s', (uid,)).fetchone()
    return (r['n'] if r else '') or ''


def _owner_id(db, pid):
    r = db.execute("SELECT user_id FROM pm_members WHERE project_id = %s AND role = 'owner'",
                   (pid,)).fetchone()
    return r['user_id'] if r else None


def _acting_owner_id(db, pid):
    """The owner, if their account can still act as one (module access, not
    locked — _access_sql). A project whose owner was locked or lost access
    has nobody who can manage it, so for the takeover it counts as
    ownerless exactly like one whose owner's account was deleted."""
    r = db.execute(
        f"SELECT m.user_id FROM pm_members m WHERE m.project_id = %s AND m.role = 'owner' "
        f"AND {_access_sql('m.user_id')}", (pid,)).fetchone()
    return r['user_id'] if r else None


def _ref_id(v, code, label):
    """An id a live_* reader was given: from a request BODY (code 400) it is
    coerced with to_int; from the URL (404) it must already be a sane int."""
    return to_int(v, label) if code == 400 else _url_id(v)


def _not_on(code, thing):
    """The live_* refusal: a plain 404 for a url id, else a 400 naming it."""
    return Refuse(code, _NOT_FOUND if code == 404 else f'That {thing} is not on this project.')


def live_task(db, pid, tid, code=400):
    """The live task `tid` OF THIS PROJECT, or Refuse. For an id named in a
    request BODY (default → 400); routes pass code=404 for a url id. None
    stays None (a nullable reference)."""
    if tid is None:
        return None
    tid = _ref_id(tid, code, 'Task')
    r = db.execute('SELECT * FROM pm_tasks WHERE id = %s AND project_id = %s AND deleted_at IS NULL',
                   (tid, pid)).fetchone()
    if not r:
        raise _not_on(code, 'task')
    return r


def live_contact(db, pid, cid, code=400):
    """Same as live_task, for a project contact."""
    if cid is None:
        return None
    cid = _ref_id(cid, code, 'Contact')
    r = db.execute('SELECT * FROM pm_contacts WHERE id = %s AND project_id = %s AND deleted_at IS NULL',
                   (cid, pid)).fetchone()
    if not r:
        raise _not_on(code, 'contact')
    return r


def can_see_file_sql(c):
    """For alias f (pm_files): a budget-only file does not exist for a member
    who may not see the budget. A literal, not a parameter, so it can be
    dropped into any query."""
    return f"(f.budget_only = 0 OR {'TRUE' if c['can_budget'] else 'FALSE'})"


def live_file(db, c, fid, code=400, archived_ok=False):
    """The file `fid` OF THIS PROJECT that `c` may see — the rule
    projects_docs_module's _file() applies, kept here too because comments
    hang off a file. A budget-only file does not exist for a member below
    the project's budget visibility, so it is refused exactly as a wrong id
    is. `archived_ok` reads an archived file's history (archiving leaves its
    comments reachable); a write needs a live one. None stays None."""
    if fid is None:
        return None
    fid = _ref_id(fid, code, 'File')
    r = db.execute(
        f'SELECT f.id, f.title, f.budget_only, f.deleted_at FROM pm_files f '
        f'WHERE f.id = %s AND f.project_id = %s AND {can_see_file_sql(c)}',
        (fid, c['pid'])).fetchone()
    if not r or (r['deleted_at'] is not None and not archived_ok):
        raise _not_on(code, 'file')
    return r


def _comment_visible_sql(c, alias='c'):
    """For a pm_comments alias: the subject must still be reachable BY THIS
    READER. A task comment dies with its task; a file comment belongs to a
    file the reader may see — a budget-only file does not exist below the
    project's budget visibility, so without this clause the thread, the
    feed, a count or a search hit would each answer "there is something
    here" about budget content. A literal, not a parameter, so every read
    can carry it."""
    return (f'({alias}.task_id IS NULL OR EXISTS (SELECT 1 FROM pm_tasks t_'
            f' WHERE t_.id = {alias}.task_id AND t_.project_id = {alias}.project_id'
            f' AND t_.deleted_at IS NULL))'
            f' AND ({alias}.file_id IS NULL OR EXISTS (SELECT 1 FROM pm_files f'
            f' WHERE f.id = {alias}.file_id AND f.project_id = {alias}.project_id'
            f' AND {can_see_file_sql(c)}))')


def _file_comment_count_sql(file_expr, project_expr):
    """A scalar subquery counting one file's live comments — the per-file
    badge. A literal, so projects_docs_module can drop it into the Files
    list and the file detail without a second round trip."""
    return (f'(SELECT COUNT(*) FROM pm_comments cc_ WHERE cc_.project_id = {project_expr}'
            f' AND cc_.file_id = {file_expr} AND cc_.deleted_at IS NULL)')


def _activity_visible_sql(c, alias='a'):
    """What of pm_activity a reader may see: budget entities only for
    someone who can see the budget, and never a row about a file that is
    budget-only NOW — `budget_only` can be switched on after the history was
    written, and the detail text names the file's title."""
    sql = ''
    if not c['can_budget']:
        sql = (f' AND NOT ({alias}.entity = ANY(%s))'
               f" AND NOT EXISTS (SELECT 1 FROM pm_files f WHERE {alias}.entity = 'file'"
               f' AND f.id = {alias}.entity_id AND f.project_id = {alias}.project_id'
               f' AND f.budget_only = 1)')
    return sql, ([list(BUDGET_ENTITIES)] if not c['can_budget'] else [])


def _file_comment_activity(db, c, f, verb, detail):
    """The activity line for a write on a file's comment thread. A
    budget-only file's history is budget history, so the row takes the
    entity _activity_rows hides from members below budget visibility — and
    no entity_id, because under `budget_source` an id means a budget source
    (projects_docs_module._file_activity's rule; the two must not drift)."""
    budget_only = bool(f['budget_only'])
    activity(db, c, verb, 'budget_source' if budget_only else 'file',
             None if budget_only else f['id'], detail)


def _activity_rows(db, c, limit, entity=None, entity_id=None, before=None):
    """pm_activity for a reader, newest first — budget entities only for
    someone who can see the budget. The ONE reader in this file."""
    sql = ("SELECT a.id, a.actor_name, a.verb, a.entity, a.entity_id, a.detail, "
           "a.created_at::timestamptz AS at FROM pm_activity a WHERE a.project_id = %s")
    args = [c['pid']]
    vis_sql, vis_args = _activity_visible_sql(c)
    sql += vis_sql
    args += vis_args
    if entity:
        sql += ' AND a.entity = %s'
        args.append(entity)
    if entity_id is not None:
        sql += ' AND a.entity_id = %s'
        args.append(entity_id)
    if before is not None:
        sql += ' AND a.id < %s'
        args.append(before)
    sql += ' ORDER BY a.id DESC LIMIT %s'
    args.append(limit)
    return [{'id': r['id'], 'actor': r['actor_name'] or 'Former user', 'verb': r['verb'],
             'entity': r['entity'], 'entity_id': r['entity_id'], 'detail': r['detail'] or '',
             'at': ts(r['at'])} for r in db.execute(sql, args).fetchall()]


def _members_out(db, pid):
    """[{id, name, role, active}] — owner first. active = still has module
    access (an inactive member keeps their row; they just can't get in)."""
    return [{'id': r['user_id'], 'name': r['name'], 'role': r['role'], 'active': bool(r['active'])}
            for r in db.execute(
                f"""SELECT m.user_id, m.role, {_NAME_SQL} AS name,
                           {_access_sql('m.user_id')} AS active
                      FROM pm_members m JOIN users u ON u.id = m.user_id
                     WHERE m.project_id = %s
                     ORDER BY (m.role <> 'owner'), (m.role <> 'editor'), LOWER({_NAME_SQL}), m.user_id""",
                (pid,)).fetchall()]


def _teams_out(db, pid):
    """[{id, name, member_ids}] by name — the project's teams."""
    teams = [{'id': r['id'], 'name': r['name'], 'member_ids': []} for r in db.execute(
        'SELECT id, name FROM pm_teams WHERE project_id = %s ORDER BY LOWER(name), id', (pid,)).fetchall()]
    at = {t['id']: t for t in teams}
    for r in db.execute(
            f"""SELECT tm.team_id, tm.user_id FROM pm_team_members tm JOIN users u ON u.id = tm.user_id
                 WHERE tm.project_id = %s ORDER BY LOWER({_NAME_SQL}), u.id""", (pid,)).fetchall():
        if r['team_id'] in at:
            at[r['team_id']]['member_ids'].append(r['user_id'])
    return teams


def _first_in_line(db, pid):
    """Who may claim an ownerless project: the ONE member first in line —
    editors before viewers, then longest on the project — skipping anyone
    who could not act as owner (no module access, a read-only or locked
    account). None while an owner who can act exists (_acting_owner_id).
    An admin doesn't claim: they assign an owner from Settings → Projects
    (pm_admin_set_owner, 3.78.0)."""
    r = db.execute(
        f"""SELECT m.user_id FROM pm_members m JOIN users u ON u.id = m.user_id
             WHERE m.project_id = %s AND m.role IN ('editor', 'viewer')
               AND {_access_sql('m.user_id')}
               AND COALESCE(u.is_readonly, 0) = 0 AND COALESCE(u.is_locked, 0) = 0
               AND NOT EXISTS (SELECT 1 FROM pm_members o
                                WHERE o.project_id = m.project_id AND o.role = 'owner'
                                  AND {_access_sql('o.user_id')})
             ORDER BY (m.role <> 'editor'), m.added_at, m.user_id LIMIT 1""", (pid,)).fetchone()
    return r['user_id'] if r else None


def _project_out(db, p):
    return {
        'id': p['id'], 'name': p['name'], 'description': p['description'] or '',
        'status': p['status'], 'color': p['color'] or '',
        'start_date': iso(p['start_date']), 'end_date': iso(p['end_date']),
        'budget_visibility': p['budget_visibility'],
        'viewers_can_comment': bool(p['viewers_can_comment']),
        'summary_text': p['summary_text'] or '', 'risks_text': p['risks_text'] or '',
        'rev': p['rev'], 'ownerless': _acting_owner_id(db, p['id']) is None,
        'created_at': ts(p['created_tz']), 'updated_at': ts(p['updated_tz']),
    }


def _can_create_show():
    """The rule new_show enforces for this session (injected from app.py)."""
    return bool(_d['can_create_show']())


def _show_bars(db, show_ids):
    """Linked shows for the bundle / timeline, from app.py's helper (dates
    from load-in / load-out / performances — its rules, not re-derived here)."""
    if not show_ids:
        return []
    return list(_d['show_bars'](db, show_ids))


def _s3_cleanup(keys, pid):
    """Delete stored objects AFTER the commit that removed their rows (a
    rolled-back delete must not lose files). Failures are logged by count
    and type only; the object is then an orphan in the bucket, never a
    dangling row."""
    if not keys:
        return
    s3 = _d['s3_storage']
    failed, kind = 0, ''
    try:
        if not s3.is_configured():
            return
    except Exception:
        return
    for k in keys:
        try:
            s3.delete_file(k)
        except Exception as e:
            failed, kind = failed + 1, type(e).__name__
    if failed:
        try:
            _d['syslog_logger'].warning(
                f'S3_DELETE_FAILED table=pm_file_versions project_id={int(pid)} '
                f'count={failed} type={kind}')
        except Exception:
            pass


# ─── Scheduling: dependencies, conflicts, the approved shift ──────────────────
# Finish-to-start, calendar days. begin = start_date or due_date, finish =
# due_date or start_date. gap = 0 days when the dependent is a milestone,
# else 1 (work starts the day AFTER its dependency finishes; a milestone
# may fall on the finish day). A live, not-done task T is IN CONFLICT with
# a live, not-done dependency D when both have dates and
# T.begin < D.finish + gap − allowed, where `allowed` is the overlap someone
# ACCEPTED on that one edge (pm_task_deps.overlap_days, 3.67.0 — an install
# whose last day the training may share). Computed here, never stored. An
# edge whose overlap is in use but within what was accepted is reported as
# `overlap_ok` (drawn and explained, never a conflict); one that overlaps
# further than accepted is a conflict again.


class _Deps(dict):
    """{task_id: {depends_on_id, …}} plus `.allow` = {(task_id,
    depends_on_id): accepted overlap days} for the edges that have one."""
    allow = None


def _sched(db, pid):
    """(tasks, deps) for one project: every task row's scheduling columns
    (soft-deleted ones too — the loop check needs their edges) with its
    `assignees` (user ids, in assign order), and a _Deps."""
    tasks = {r['id']: dict(r, assignees=[]) for r in db.execute(
        """SELECT id, title, status, start_date, due_date, is_milestone, sort_order,
                  show_id, assignee_id, (deleted_at IS NOT NULL) AS gone
             FROM pm_tasks WHERE project_id = %s""", (pid,)).fetchall()}
    for r in db.execute('SELECT task_id, user_id FROM pm_task_assignees WHERE project_id = %s '
                        'ORDER BY task_id, position, user_id', (pid,)).fetchall():
        if r['task_id'] in tasks:
            tasks[r['task_id']]['assignees'].append(r['user_id'])
    deps = _Deps()
    deps.allow = {}
    for r in db.execute(
            """SELECT d.task_id, d.depends_on_id, d.overlap_days FROM pm_task_deps d
                 JOIN pm_tasks t ON t.id = d.task_id AND t.project_id = %s
                 JOIN pm_tasks x ON x.id = d.depends_on_id AND x.project_id = %s""",
            (pid, pid)).fetchall():
        deps.setdefault(r['task_id'], set()).add(r['depends_on_id'])
        if r['overlap_days']:
            deps.allow[(r['task_id'], r['depends_on_id'])] = r['overlap_days']
    return tasks, deps


def _begin(t):
    return t['start_date'] or t['due_date']


def _finish(t):
    return t['due_date'] or t['start_date']


def _counts(t):
    """Takes part in conflicts: live and not done."""
    return not t['gone'] and t['status'] != 'done'


def _gap(t):
    return timedelta(days=0 if t['is_milestone'] else 1)


def _allowed(deps, tid, did):
    """The accepted overlap on tid → did, in days (0 = none)."""
    return (getattr(deps, 'allow', None) or {}).get((tid, did), 0)


def _edges(tasks, deps):
    """Yield (tid, did, overlap_days_in_use, allowed) for every counting,
    dated edge whose dependent begins before the plain rule allows."""
    for tid, ds in deps.items():
        t = tasks.get(tid)
        if not t or not _counts(t) or _begin(t) is None:
            continue
        for d in ds:
            x = tasks.get(d)
            if x and _counts(x) and _finish(x) is not None:
                early = (_finish(x) + _gap(t) - _begin(t)).days
                if early > 0:
                    yield tid, d, early, _allowed(deps, tid, d)


def _conflicts(tasks, deps):
    """{task_id: [ids of the dependencies it starts too early for]} — an
    accepted overlap that still covers the early start is not one."""
    out = {}
    for tid, d, early, ok in _edges(tasks, deps):
        if early > ok:
            out.setdefault(tid, []).append(d)
    return {k: sorted(v) for k, v in out.items()}


def _overlaps_ok(tasks, deps):
    """{task_id: {depends_on_id: days}} — edges that overlap, but by no
    more than someone accepted."""
    out = {}
    for tid, d, early, ok in _edges(tasks, deps):
        if early <= ok:
            out.setdefault(tid, {})[d] = early
    return out


def _would_loop(deps, tid, new_deps):
    """Would `tid` depending on `new_deps` close a loop? Walks ALL of the
    project's edges — soft-deleted tasks included, or restoring one could
    resurrect a cycle."""
    seen, stack = set(), list(new_deps)
    while stack:
        n = stack.pop()
        if n == tid:
            return True
        if n in seen:
            continue
        seen.add(n)
        stack.extend(deps.get(n, ()))
    return False


def _shift_plan(tasks, deps, x):
    """The moves that clear every conflict at and after task `x`.
    S = {x} ∪ its transitive dependents, keeping only tasks that can move
    (live, not done, dated). In topological order each moves LATER by the
    fewest whole days (never earlier) that puts its begin at or after
    max(dependency finish + gap − accepted overlap) over all its counting,
    dated dependencies — using the already-shifted dates of those in S —
    keeping its length. So
    when x itself starts too early, x moves first and the rest follow.
    Returns [{id, title, old_start, old_due, new_start, new_due,
    is_milestone, show_id}] for tasks whose dates change."""
    def movable(i):
        t = tasks.get(i)
        return bool(t) and _counts(t) and _begin(t) is not None

    dependents = {}
    for t, ds in deps.items():
        for d in ds:
            dependents.setdefault(d, set()).add(t)
    S, seen, stack = set(), {x}, [x]
    if movable(x):
        S.add(x)
    while stack:
        cur = stack.pop()
        for t in dependents.get(cur, ()):
            if t in seen:
                continue
            seen.add(t)
            if movable(t):          # a done / undated / deleted task doesn't
                S.add(t)            # move, so nothing behind it is pushed
                stack.append(t)
    # Kahn's algorithm over S (edges dependency → dependent). The save-time
    # loop check makes a cycle impossible; if one exists anyway there is no
    # order to move things in — refuse rather than spin.
    indeg = {t: len(deps.get(t, set()) & S) for t in S}
    key = lambda i: (tasks[i]['sort_order'] or 0, i)
    ready = sorted((t for t in S if indeg[t] == 0), key=key)
    order = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        nxt = []
        for t in dependents.get(cur, ()):
            if t in S:
                indeg[t] -= 1
                if indeg[t] == 0:
                    nxt.append(t)
        ready = sorted(ready + nxt, key=key)
    if len(order) != len(S):
        raise Refuse(409, 'These tasks depend on each other in a loop. Correct the dependencies first.')
    new_finish, moves = {}, []
    # parse_date accepts 1900–2200; a shift must not store a date a later
    # save would refuse (or run off the end of the calendar: OverflowError).
    too_far = Refuse(400, 'This change will move a task after the year 2200. Make the task shorter or change its dates first.')
    for tid in order:
        t = tasks[tid]
        need = None
        try:
            for d in deps.get(tid, ()):
                dep = tasks.get(d)
                if not dep or not _counts(dep):
                    continue
                fin = new_finish.get(d, _finish(dep))
                if fin is None:
                    continue
                cand = fin + _gap(t) - timedelta(days=_allowed(deps, tid, d))
                need = cand if need is None or cand > need else need
            delta = max(0, (need - _begin(t)).days) if need is not None else 0
            step = timedelta(days=delta)
            new_finish[tid] = _finish(t) + step
        except OverflowError:
            raise too_far
        if delta and new_finish[tid] > _DATE_MAX:
            raise too_far
        if delta:
            moves.append({
                'id': tid, 'title': t['title'],
                'old_start': iso(t['start_date']), 'old_due': iso(t['due_date']),
                'new_start': iso(t['start_date'] + step) if t['start_date'] else None,
                'new_due': iso(t['due_date'] + step) if t['due_date'] else None,
                'is_milestone': bool(t['is_milestone']), 'show_id': t['show_id']})
    return moves


def _shift_token(moves):
    """What the person approved: the exact list of moves. `shift` applies
    only when a fresh plan hashes to the same token."""
    return hashlib.sha256(json.dumps(moves, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=True).encode('ascii')).hexdigest()


_TASK_COLS = """t.id, t.title, t.description, t.status, t.priority, t.assignee_id, t.group_name,
       t.start_date, t.due_date, t.is_milestone, t.milestone_date, t.sort_order, t.show_id, t.contact_id,
       t.meeting_id, t.completed_at::timestamptz AS completed_at, t.created_at::timestamptz AS created_at,
       t.updated_at::timestamptz AS updated_at, t.updated_name, COALESCE(t.requires_file, 0) AS requires_file,
       COALESCE(t.kind, 'task') AS kind,
       (SELECT COUNT(*) FROM pm_files f
         WHERE f.project_id = t.project_id AND f.task_id = t.id AND f.deleted_at IS NULL
           AND COALESCE(f.budget_only, 0) = 0 AND f.current_version_id IS NOT NULL) AS file_count,
       (SELECT COUNT(*) FROM pm_comments c
         WHERE c.project_id = t.project_id AND c.task_id = t.id AND c.deleted_at IS NULL) AS comment_count"""


def _tasks_out(db, pid, ids=None, sched=None):
    """Full TASK objects (live tasks only), in sort order. `ids` narrows to
    some of them; `sched` reuses an already-loaded (tasks, deps)."""
    if ids is not None and not ids:
        return []
    tasks, deps = sched or _sched(db, pid)
    conf = _conflicts(tasks, deps)
    ok_now = _overlaps_ok(tasks, deps)
    accepted = {}
    if getattr(deps, 'allow', None):
        for r in db.execute(
                """SELECT d.task_id, d.depends_on_id, d.overlap_days, d.overlap_note, d.overlap_name,
                          d.overlap_at::timestamptz AS at
                     FROM pm_task_deps d JOIN pm_tasks t ON t.id = d.task_id AND t.project_id = %s
                    WHERE d.overlap_days > 0""", (pid,)).fetchall():
            accepted.setdefault(r['task_id'], {})[str(r['depends_on_id'])] = {
                'days': r['overlap_days'], 'note': r['overlap_note'] or '',
                'by': r['overlap_name'] or '', 'at': ts(r['at'])}
    sql = f'SELECT {_TASK_COLS} FROM pm_tasks t WHERE t.project_id = %s AND t.deleted_at IS NULL'
    args = [pid]
    if ids is not None:
        sql += ' AND t.id = ANY(%s::int[])'
        args.append(sorted(ids))
    out = []
    for r in db.execute(sql + ' ORDER BY t.sort_order, t.id', args).fetchall():
        tid = r['id']
        who = tasks[tid]['assignees'] if tid in tasks else []
        live_deps = {d for d in deps.get(tid, ()) if d in tasks and not tasks[d]['gone']}
        out.append({
            'id': tid, 'title': r['title'], 'description': r['description'] or '',
            'status': r['status'], 'priority': r['priority'],
            # assignee_ids is the truth (3.67.0); assignee_id = the first of
            # them, for pages loaded before it.
            'assignee_ids': list(who), 'assignee_id': who[0] if who else None,
            'group_name': r['group_name'] or '',
            'start_date': iso(r['start_date']), 'due_date': iso(r['due_date']),
            'is_milestone': bool(r['is_milestone']), 'milestone_date': iso(r['milestone_date']),
            'sort_order': r['sort_order'] or 0,
            'show_id': r['show_id'], 'contact_id': r['contact_id'],
            # The meeting this task came from (an action item, 3.75.0) or None.
            'meeting_id': r['meeting_id'],
            # A deliverable (3.78.0): Done needs file_count > 0.
            'requires_file': bool(r['requires_file']), 'file_count': r['file_count'],
            # A show task (3.79.0): 'schedule' / 'advance' edit show_id's
            # Production Schedule / Advance inside the task; 'task' = plain.
            'kind': r['kind'] if r['kind'] in TASK_KINDS else 'task',
            'depends_on': sorted(d for d in deps.get(tid, ())
                                 if d in tasks and not tasks[d]['gone']),
            'comment_count': r['comment_count'],
            'conflict': tid in conf, 'conflict_with': conf.get(tid, []),
            # {dep id (str): {days, note, by, at}} — overlaps someone accepted
            # on this task's dependencies, and {dep id: days} of those that
            # are in use right now (overlapping, but within what was accepted).
            'dep_overlaps': {k: v for k, v in accepted.get(tid, {}).items() if int(k) in live_deps},
            'overlap_ok': {str(k): v for k, v in ok_now.get(tid, {}).items()},
            'completed_at': ts(r['completed_at']), 'created_at': ts(r['created_at']),
            'updated_at': ts(r['updated_at']), 'updated_name': r['updated_name'] or ''})
    return out


def _group_colors(db, pid):
    """{group name: '#rrggbb'} — ONLY the groups somebody gave a colour.
    Groups are free text on pm_tasks.group_name, so a group with no row
    here is not colourless: the client derives its stable colour from the
    name. A project nobody has overridden carries an empty object."""
    return {r['name']: r['color'] for r in db.execute(
        "SELECT name, color FROM pm_task_groups WHERE project_id = %s AND color <> '' "
        'ORDER BY name', (pid,)).fetchall()}


def _task_groups(db, pid):
    """Every task group name of the project, sorted case-insensitively: the
    groups somebody gave a colour (pm_task_groups) plus every group_name a
    LIVE task uses. The meetings module validates agenda_groups against it."""
    names = {r['name'] for r in db.execute(
        "SELECT name FROM pm_task_groups WHERE project_id = %s AND name <> ''", (pid,)).fetchall()}
    names |= {r['group_name'] for r in db.execute(
        "SELECT DISTINCT group_name FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL "
        "AND group_name <> ''", (pid,)).fetchall()}
    return sorted(names, key=lambda n: (n.lower(), n))


def _conflict_map(db, pid):
    """{task_id: [dependency ids it starts too early for]} — THE conflict
    rule (_conflicts over _sched), for readers outside this file (the
    meetings module's "has a dependency conflict" agenda filter)."""
    return _conflicts(*_sched(db, pid))


def _ai_enabled():
    """Settings → AI is on (bundle `me.ai`). Late import (ai_module is the
    app's, loaded by app.py) and never raises: no AI is simply False."""
    try:
        import ai_module
        return bool(ai_module.enabled())
    except Exception:
        return False


def _meeting_join_url(text):
    """The validated Teams join link in a meeting's pasted invite text, or
    '' (projects_meetings_module.parse_online_info is THE parser)."""
    mod = _d.get('meetings')
    if not text or mod is None or not hasattr(mod, 'parse_online_info'):
        return ''
    try:
        return mod.parse_online_info(text).get('join_url') or ''
    except Exception:
        return ''


def _meetings_out(db, pid):
    """The bundle's `meetings` list, built by projects_meetings_module
    (3.75.0). [] when that module did not load — a project page must open
    whatever happens to an optional part. A database failure still raises
    (the bundle's 503 / generic error), it is not swallowed into a lie."""
    mod = _d.get('meetings')
    if mod is None or not hasattr(mod, 'meetings_out'):
        return []
    return mod.meetings_out(db, pid)


def _after_task_write(db, c, before, saved=()):
    """The tail of every task write: recompute conflicts, tell the people a
    NEW conflict concerns, withdraw the notice of one that is gone, and
    return (tasks, new_conflicts) for the response — the saved task(s) plus
    every task whose conflict state changed. `before` = _conflicts() taken
    under the lock BEFORE the write."""
    pid = c['pid']
    sched = _sched(db, pid)
    tasks, _deps = sched
    after = _conflicts(*sched)
    changed = {t for t in set(before) | set(after) if before.get(t) != after.get(t)}
    new = []
    owner = None
    for tid in sorted(after):
        fresh = [d for d in after[tid] if d not in before.get(tid, ())]
        if not fresh:
            continue
        new.append({'task_id': tid, 'with': fresh})
        if owner is None:
            owner = _owner_id(db, pid) or 0
        notify(db, pid, list(tasks[tid]['assignees']) + [owner], 'conflict',
               _link(pid, 'tasks', task=tid), f'dep:{tid}', actor_id=c['uid'],
               subject=tasks[tid]['title'])
    for tid in before:
        if tid not in after:        # resolved (or the task is gone / done)
            _withdraw(db, pid, f'dep:{tid}')
    return _tasks_out(db, pid, changed | set(saved), sched), new


# "Assigned to you" is ONE notice per assignee per project ('pm:<pid>:a:<uid>')
# while it is unread — building out a project must not bury the assignee's
# bell under one row per task. Which tasks it counts is kept as markers in
# pm_task_alerts (kind 'assign', ref = the assignee's id, created_at = when
# someone else assigned it): the notice covers the marked tasks that are
# still open, still theirs and newer than the last time they READ the
# notice. Every write that can take a task out of that set recounts.

def _assign_unseen(db, pid, user_id):
    """[{id, title}] counted by user_id's 'Assigned to you' notice in pid,
    newest first."""
    return [dict(r) for r in db.execute(
        """SELECT t.id, t.title FROM pm_task_alerts a
             JOIN pm_tasks t ON t.id = a.task_id
            WHERE a.kind = 'assign' AND a.ref = %s AND t.project_id = %s
              AND EXISTS (SELECT 1 FROM pm_task_assignees ta WHERE ta.task_id = t.id AND ta.user_id = %s)
              AND t.deleted_at IS NULL AND t.status <> 'done'
              AND a.created_at > COALESCE(
                    (SELECT MAX(n.read_at) FROM notifications n
                      WHERE n.kind = 'project' AND n.user_id = %s AND n.field_key = %s
                        AND n.read_at IS NOT NULL), '-infinity'::timestamp)
            ORDER BY a.created_at DESC, t.id DESC""",
        (str(int(user_id)), pid, user_id, user_id, f'pm:{int(pid)}:a:{int(user_id)}')).fetchall()]


def _assign_notice(db, pid, user_id, actor_id=None, task=None):
    """Write user_id's 'Assigned to you' notice for pid. With `actor_id`
    (someone just assigned `task` = {id, title} to them): notify() — the
    unread notice is refreshed (or a new one made) with the count. Without
    (a recount after a task left the set — done, deleted, reassigned): the
    UNREAD notice is rewritten in place, or withdrawn when nothing is left;
    a recount never creates or re-raises a notice."""
    if not user_id:
        return
    rows = _assign_unseen(db, pid, user_id)
    if task and not any(r['id'] == task['id'] for r in rows):
        rows.insert(0, task)
    key = f'a:{int(user_id)}'
    if not rows:
        _withdraw(db, pid, key, user_id=user_id)
        return
    n = len(rows)
    subject = rows[0]['title'] if n == 1 else f'{n} tasks'
    link = _link(pid, 'tasks', task=rows[0]['id']) if n == 1 else _link(pid, 'tasks', mine=1)
    if actor_id is not None:
        notify(db, pid, [user_id], 'assign', link, key, actor_id=actor_id, subject=subject)
    else:
        db.execute("UPDATE notifications SET title = %s, link_url = %s "
                   "WHERE kind = 'project' AND read_at IS NULL AND user_id = %s AND field_key = %s",
                   (_NOTIFY_TITLES['assign'] + ': ' + str(subject)[:120], link, user_id,
                    f'pm:{int(pid)}:{key}'))


def _notify_assignee(db, c, tid, title, assignee_id):
    if assignee_id and assignee_id != c['uid']:
        db.execute("INSERT INTO pm_task_alerts (task_id, kind, ref) VALUES (%s, 'assign', %s) "
                   "ON CONFLICT (task_id, kind, ref) DO UPDATE SET created_at = CURRENT_TIMESTAMP",
                   (tid, str(int(assignee_id))))
        _assign_notice(db, c['pid'], assignee_id, actor_id=c['uid'], task={'id': tid, 'title': title})


def task_assignees(db, pid, tid):
    """The user ids a task is assigned to, in assign order."""
    return [r['user_id'] for r in db.execute(
        'SELECT user_id FROM pm_task_assignees WHERE task_id = %s AND project_id = %s '
        'ORDER BY position, user_id', (tid, pid)).fetchall()]


def _set_assignees(db, pid, tid, ids):
    """Make `ids` (ordered, validated) the task's assignees. People already
    on it keep their place; new ones go after them in the order given.
    pm_tasks.assignee_id follows as the first one (older readers).
    Returns (added, removed) — lists of user ids. Caller notifies."""
    cur = task_assignees(db, pid, tid)
    removed = [u for u in cur if u not in ids]
    added = [u for u in ids if u not in cur]
    if removed:
        db.execute('DELETE FROM pm_task_assignees WHERE task_id = %s AND project_id = %s '
                   'AND user_id = ANY(%s::int[])', (tid, pid, removed))
    if added:
        top = db.execute('SELECT COALESCE(MAX(position), -1) AS n FROM pm_task_assignees '
                         'WHERE task_id = %s', (tid,)).fetchone()['n']
        for n, u in enumerate(added, start=top + 1):
            db.execute('INSERT INTO pm_task_assignees (task_id, project_id, user_id, position) '
                       'VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING', (tid, pid, u, n))
    first = ([u for u in cur if u in ids] + added)[:1]
    db.execute('UPDATE pm_tasks SET assignee_id = %s WHERE id = %s AND project_id = %s',
               (first[0] if first else None, tid, pid))
    return added, removed


def _names(db, uids):
    """'A', 'A and B', 'A, B and C', 'A, B and 3 others' — for activity."""
    names = [user_name(db, u) or 'a former user' for u in uids]
    if len(names) > 3:
        names = names[:2] + [f'{len(names) - 2} others']
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


def _unassign(db, pid, tid, user_id):
    """user_id is no longer the assignee of tid: forget the marker and
    recount their notice (the legacy per-task key goes too)."""
    if not user_id:
        return
    db.execute("DELETE FROM pm_task_alerts WHERE task_id = %s AND kind = 'assign' AND ref = %s",
               (tid, str(int(user_id))))
    _assign_notice(db, pid, user_id)


def _task_fields(db, c, body, cur=None):
    """Validate the task keys PRESENT in `body` → {column: value}. `cur` is
    the stored row on an update (its dates complete the start/due check)."""
    pid, out = c['pid'], {}
    if 'title' in body:
        out['title'] = clean_text(body['title'], CAPS['title'], 'Title', line=True)
        if not out['title']:
            raise Refuse(400, 'Give the task a title.')
    elif cur is None:
        raise Refuse(400, 'Give the task a title.')
    if 'description' in body:
        out['description'] = clean_text(body['description'], CAPS['long'], 'Description')
    if 'status' in body:
        out['status'] = one_of(body['status'], TASK_STATUSES, 'Status')
    if 'priority' in body:
        out['priority'] = to_int(body['priority'], 'Priority', 0, 3)
    if 'group_name' in body:
        out['group_name'] = clean_text(body['group_name'], CAPS['short'], 'Group', line=True)
    if 'start_date' in body:
        out['start_date'] = parse_date(body['start_date'], 'Start date')
    if 'due_date' in body:
        out['due_date'] = parse_date(body['due_date'], 'Due date')
    if 'is_milestone' in body:
        out['is_milestone'] = to_flag(body['is_milestone'], 'Milestone')
    if 'milestone_date' in body:
        out['milestone_date'] = parse_date(body['milestone_date'], 'Key date')
    if 'requires_file' in body:
        out['requires_file'] = to_flag(body['requires_file'], 'Needs a file')
    if 'kind' in body:
        out['kind'] = one_of(body['kind'], TASK_KINDS, 'Task type')
    # A whole-day Milestone has no span to mark: turning it on clears the key date.
    if out.get('is_milestone'):
        out['milestone_date'] = None
    # People: `assignee_ids` (a list, 3.67.0) — or the single `assignee_id`
    # a page loaded before it sends. Returned as out['assignee_ids'] (NOT a
    # pm_tasks column: the caller writes it with _set_assignees). Someone
    # added must be on the project; someone already assigned may stay after
    # leaving it (a Save never refuses what it did not change).
    if 'assignee_ids' in body or 'assignee_id' in body:
        raw = body['assignee_ids'] if 'assignee_ids' in body else (
            [] if body['assignee_id'] is None else [body['assignee_id']])
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            raise Refuse(400, 'Assigned to is not valid.')
        if len(raw) > LIMITS['assignees']:
            raise Refuse(400, f"A task can have a maximum of {LIMITS['assignees']} persons.")
        ids = []
        for v in raw:
            v = to_int(v, 'Assignee')
            if v not in ids:
                ids.append(v)
        have = set(task_assignees(db, pid, cur['id'])) if cur is not None else set()
        new = [u for u in ids if u not in have]
        if new:
            ok = {r['user_id'] for r in db.execute(
                'SELECT user_id FROM pm_members WHERE project_id = %s AND user_id = ANY(%s::int[])',
                (pid, new)).fetchall()}
            if len(ok) != len(new):
                raise Refuse(400, 'Select a member of the project.')
        out['assignee_ids'] = ids
    if 'contact_id' in body:
        r = live_contact(db, pid, body['contact_id'])
        out['contact_id'] = r['id'] if r else None
    if 'meeting_id' in body:
        # An action item (3.75.0): the meeting must be one of THIS project's.
        # null unlinks. A link that is already stored is accepted unchecked
        # (a Save never refuses what it did not change).
        mid = body['meeting_id']
        if mid is not None:
            mid = to_int(mid, 'Meeting')
            if not (cur is not None and cur['meeting_id'] == mid) and not db.execute(
                    'SELECT 1 FROM pm_meetings WHERE id = %s AND project_id = %s',
                    (mid, pid)).fetchone():
                raise Refuse(400, 'That meeting is not on this project.')
        out['meeting_id'] = mid
    start = out.get('start_date', cur['start_date'] if cur is not None else None)
    due = out.get('due_date', cur['due_date'] if cur is not None else None)
    if start and due and due < start:
        raise Refuse(400, 'The due date is before the start date.')
    # A milestone_date the person TYPED must sit inside the span it marks —
    # a diamond drawn off its own bar is meaningless. One that is merely
    # carried along by a date change is not checked here: _milestone_follow
    # keeps it inside, and a resize must clamp it, never 400.
    ms = out.get('milestone_date')
    if ms is not None and ((start and ms < start) or (due and ms > due)):
        raise Refuse(400, "The key date must be between the task's start and due dates.")
    return out


# Task types (3.79.0): a plain task, or a SHOW task whose show's Production
# Schedule / Advance is edited inside it (the show page itself, embedded).
TASK_KINDS = ('task', 'schedule', 'advance')
_KIND_LABEL = {'task': 'a task', 'schedule': 'a production schedule task', 'advance': 'an advance task'}

_NEEDS_FILE = 'This task must have its file. Upload the file to the task before you mark it Done.'


def _task_file_count(db, pid, tid):
    """Live, non-budget files with at least one version attached to task
    `tid` — what a deliverable task needs before it can be Done (3.78.0).
    Same rule as file_count in _TASK_COLS."""
    return db.execute(
        'SELECT COUNT(*) AS n FROM pm_files WHERE project_id = %s AND task_id = %s '
        'AND deleted_at IS NULL AND COALESCE(budget_only, 0) = 0 AND current_version_id IS NOT NULL',
        (pid, tid)).fetchone()['n']


def _milestone_follow(f, cur):
    """A milestone_date rides on a date change that did not name it:
    (value, 'moved') when the whole span slid by the same number of days,
    (value, 'clamped') when a resize left it outside and it moves to the
    nearest end, None when it still fits (or there is none). The caller
    says which in the activity line — a date nobody typed must not change
    silently."""
    was = cur['milestone_date']
    if was is None:
        return None
    old_start, old_due = cur['start_date'], cur['due_date']
    new_start = f.get('start_date', old_start)
    new_due = f.get('due_date', old_due)
    if (new_start, new_due) == (old_start, old_due):
        return None
    if (old_start and old_due and new_start and new_due
            and new_start - old_start == new_due - old_due and new_start != old_start):
        d = was + (new_start - old_start)
        # The span kept its length, so this lands inside it — unless the
        # stored date was already outside (dates set after the milestone).
        d = max(d, new_start) if new_start else d
        d = min(d, new_due) if new_due else d
        return (d, 'moved') if d != was else None
    if new_start and was < new_start:
        return new_start, 'clamped'
    if new_due and was > new_due:
        return new_due, 'clamped'
    return None


def _dep_ids(db, pid, raw, tid=None):
    """`depends_on` from a body → a sorted list of live task ids of THIS
    project (≤ 50, never the task itself)."""
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise Refuse(400, 'Depends on is not valid.')
    if len(raw) > LIMITS['depends_on']:
        raise Refuse(400, f"A task can depend on a maximum of {LIMITS['depends_on']} other tasks.")
    ids = sorted({to_int(v, 'Depends on') for v in raw})
    if tid is not None and tid in ids:
        raise Refuse(400, "A task cannot depend on itself.")
    if ids:
        ok = {r['id'] for r in db.execute(
            'SELECT id FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL '
            'AND id = ANY(%s::int[])', (pid, ids)).fetchall()}
        if len(ok) != len(ids):
            raise Refuse(400, 'That task is not on this project.')
    return ids


def _set_deps(db, pid, tid, ids):
    """Replace the dependencies of `tid` that point at LIVE tasks. Edges to a
    soft-deleted task are kept: restoring it restores the link."""
    db.execute(
        """DELETE FROM pm_task_deps d USING pm_tasks x
            WHERE d.task_id = %s AND x.id = d.depends_on_id AND x.project_id = %s
              AND x.deleted_at IS NULL AND NOT (d.depends_on_id = ANY(%s::int[]))""",
        (tid, pid, ids))
    for dep in ids:
        db.execute('INSERT INTO pm_task_deps (task_id, depends_on_id) VALUES (%s, %s) '
                   'ON CONFLICT DO NOTHING', (tid, dep))


def _live_task_count(db, pid):
    return db.execute('SELECT COUNT(*) AS n FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL',
                      (pid,)).fetchone()['n']


def _snippet(text, q, radius=60, head=False, tail=False):
    """±`radius` chars around the first hit of q in text, as one plain line,
    cut at word boundaries: a cut end moves to the nearest whitespace within
    15 chars (never into the hit) and says so with '…'. head / tail = the
    text was ALREADY cut at that end (PostgreSQL's substr around the hit)."""
    text = text or ''
    i = text.lower().find(q.lower())
    if i < 0:
        i = 0
    hit_end = i + len(q)
    a, b = max(0, i - radius), min(len(text), hit_end + radius)
    cut_a, cut_b = a > 0 or head, b < len(text) or tail
    if cut_a and a < i and not (a > 0 and text[a - 1].isspace()):     # not already at a word start
        ws = [k for k in range(a, min(a + 15, i)) if text[k].isspace()]
        if ws:
            a = ws[0] + 1
    if cut_b and b > hit_end and not (b < len(text) and text[b].isspace()):
        ws = [k for k in range(b - 1, max(b - 16, hit_end - 1), -1) if text[k].isspace()]
        if ws:
            b = ws[0]
    s = ' '.join(text[a:b].split())
    return ('…' if cut_a else '') + s + ('…' if cut_b else '')


def _new_show_fields(raw):
    """{name, show_date?, venue, show_mode} for a show made from a project.
    '' is a valid venue (the board has a no-venue column)."""
    if not isinstance(raw, dict):
        raise Refuse(400, 'Bad request.')
    name = clean_text(raw.get('name'), CAPS['title'], 'Show name', line=True)
    if not name:
        raise Refuse(400, 'Give the show a name.')
    d = parse_date(raw.get('show_date'), 'Show date')
    venue = clean_text(raw.get('venue'), CAPS['title'], 'Venue', line=True)
    mode = one_of(raw.get('show_mode', 'show'), ('show', 'event'), 'Show type')
    return name, iso(d), venue, mode


def _create_show(db, c, fields, tentative=False):
    """Create a REAL show (visible to everyone in the app) through the
    injected helper — the same inserts and the same SHOW_CREATE audit row
    `new_show` writes, with nothing that names this module — and link it.
    Returns (show_id, name). Caller commits, then calls _show_created_log."""
    if c['readonly'] or not _can_create_show():
        raise Refuse(403, "You cannot create shows.")
    name, show_date, venue, mode = fields
    # Tentative (3.79.0): a private draft that lives in this project (its
    # members see it; the rest of the app does not) until someone confirms it.
    sid = _d['create_show'](db, name, show_date, venue, mode, c['uid'],
                            tentative=bool(tentative), project_id=c['pid'])
    db.execute('INSERT INTO pm_shows (project_id, show_id, linked_by) VALUES (%s, %s, %s)',
               (c['pid'], sid, c['uid']))
    return sid, name


def _show_created_log(sid, name, tentative=False):
    # Byte-for-byte the line new_show writes (a show's name is app-public).
    try:
        verb = 'SHOW_CREATE_TENTATIVE' if tentative else 'SHOW_CREATE'
        _d['syslog_logger'].info(f'{verb} show_id={sid} name={name} by={_username()}')
    except Exception:
        pass


# ─── Functions other files call ───────────────────────────────────────────────

def _rel_days(n):
    """Days from today as words for My Work: 'today', 'tomorrow', 'in 5
    days', 'in 6 weeks', '3 days overdue'. Weeks from 14 days out, months
    from 60 — a rough sense of distance next to the exact date."""
    if n == 0:
        return 'today'
    if n == 1:
        return 'tomorrow'
    if n == -1:
        return '1 day overdue'
    if n < 0:
        return f'{-n} days overdue'
    if n < 14:
        return f'in {n} days'
    if n < 60:
        return f'in {round(n / 7)} weeks'
    return f'in {round(n / 30.4)} months'


def my_work(db, uid):
    """For the My Work page: the user's non-archived projects, the live,
    not-done tasks assigned to them and (3.75.0) their upcoming meetings.
    EVERY list is restricted to projects
    where (project_id, uid) is in pm_members — an assignee who was removed
    from a project no longer sees its tasks. The caller checks has_access()
    first. Dates are date objects (the template formats them)."""
    today = date.today()
    projects = [{
        'id': r['id'], 'name': r['name'], 'status': r['status'], 'color': r['color'] or '',
        'role': r['role'], 'open': r['open'], 'overdue': r['overdue'], 'next_due': r['next_due'],
    } for r in db.execute(
        """SELECT p.id, p.name, p.status, p.color, m.role, t.open, t.overdue, t.next_due
             FROM pm_projects p
             JOIN pm_members m ON m.project_id = p.id AND m.user_id = %s
             LEFT JOIN LATERAL (
                  SELECT COUNT(*) FILTER (WHERE x.status <> 'done') AS open,
                         COUNT(*) FILTER (WHERE x.status <> 'done' AND x.due_date < %s) AS overdue,
                         MIN(x.due_date) FILTER (WHERE x.status <> 'done' AND x.due_date >= %s) AS next_due
                    FROM pm_tasks x WHERE x.project_id = p.id AND x.deleted_at IS NULL) t ON TRUE
            WHERE p.status <> 'archived'
            ORDER BY LOWER(p.name), p.id LIMIT 200""", (uid, today, today)).fetchall()]
    tasks = []
    for r in db.execute(
        """SELECT t.id, t.project_id, p.name AS project_name, t.title, t.status, t.priority,
                  t.start_date, t.due_date, t.is_milestone, t.milestone_date, t.group_name
             FROM pm_tasks t
             JOIN pm_members m ON m.project_id = t.project_id AND m.user_id = %s
             JOIN pm_projects p ON p.id = t.project_id
            WHERE EXISTS (SELECT 1 FROM pm_task_assignees ta WHERE ta.task_id = t.id AND ta.user_id = %s)
              AND t.deleted_at IS NULL AND t.status <> 'done'
              AND p.status <> 'archived'
            ORDER BY (t.due_date IS NULL), (t.due_date >= %s), t.due_date, t.priority DESC, t.id
            LIMIT 200""", (uid, uid, today)).fetchall():
        due, start = r['due_date'], r['start_date']
        # The key date inside the span, while it is still ahead (a passed one says nothing new).
        ms = r['milestone_date'] if not r['is_milestone'] else None
        ms = ms if (ms and ms >= today) else None
        tasks.append({
            'id': r['id'], 'project_id': r['project_id'], 'project_name': r['project_name'],
            'title': r['title'], 'status': r['status'], 'priority': r['priority'],
            'group_name': r['group_name'] or '',
            'start_date': start, 'due_date': due,
            'overdue': bool(due and due < today),
            'due_rel': _rel_days((due - today).days) if due else '',
            # "Starts …" only while the work is still ahead of you.
            'starts_later': bool(start and start > today and not r['is_milestone'] and start != due),
            'is_milestone': bool(r['is_milestone']),
            'milestone_date': ms,
            'milestone_rel': _rel_days((ms - today).days) if ms else '',
        })
    # Upcoming meetings (3.75.0): scheduled, today … today + 14, where I am
    # an ATTENDEE and still a member (a support admin is neither), project
    # not archived. ≤ 20. Times are 'HH:MM' text ('' = no time — first).
    meetings = [{
        'id': r['id'], 'project_id': r['project_id'], 'project_name': r['project_name'],
        'project_color': r['project_color'] or '', 'title': r['title'],
        'meeting_date': r['meeting_date'], 'start_time': r['start_time'] or '',
        'end_time': r['end_time'] or '', 'location': r['location'] or '', 'status': r['status'],
        'date_rel': _rel_days((r['meeting_date'] - today).days),
        # 3.76.0: the Teams join link parsed from the pasted invite ('' =
        # none). Only the validated link leaves the server, never the text.
        'join_url': _meeting_join_url(r['online_info']),
    } for r in db.execute(
        """SELECT mt.id, mt.project_id, p.name AS project_name, p.color AS project_color,
                  mt.title, mt.meeting_date, mt.start_time, mt.end_time, mt.location, mt.status,
                  mt.online_info
             FROM pm_meetings mt
             JOIN pm_projects p ON p.id = mt.project_id
             JOIN pm_members m ON m.project_id = mt.project_id AND m.user_id = %s
             JOIN pm_meeting_attendees a ON a.meeting_id = mt.id AND a.project_id = mt.project_id
                                        AND a.user_id = %s
            WHERE mt.status = 'scheduled' AND p.status <> 'archived'
              AND mt.meeting_date >= %s AND mt.meeting_date <= %s
            ORDER BY mt.meeting_date, COALESCE(mt.start_time, ''), mt.id LIMIT 20""",
        (uid, uid, today, today + timedelta(days=14))).fetchall()]
    return {'projects': projects, 'tasks': tasks, 'meetings': meetings}


# Every module table that names a show — the show hooks below find the
# affected projects through all of them.
_SHOW_REF_TABLES = ('pm_shows', 'pm_tasks', 'pm_meetings', 'pm_meeting_series')


def _show_projects(db, show_id):
    """The ids of every project naming `show_id` (any _SHOW_REF_TABLES row),
    with their project rows LOCKED (_lock_projects) when there are any."""
    pids = {r['project_id'] for r in db.execute(
        ' UNION '.join(f'SELECT project_id FROM {t} WHERE show_id = %s' for t in _SHOW_REF_TABLES),
        (show_id,) * len(_SHOW_REF_TABLES)).fetchall()}
    if pids:
        _lock_projects(db, pids)
    return pids


def _bump_revs(db, pids):
    """Move the projects' rev so open pages refetch."""
    db.execute('UPDATE pm_projects SET rev = rev + 1 WHERE id = ANY(%s::int[])', (sorted(pids),))


def on_show_merge(db, source_id, keeper_id):
    """Two shows are being merged (app.py calls this BEFORE its move loop —
    deliberately not in _SHOW_MERGE_MOVE_TABLES, whose row counts are shown
    to admins). A project linked to both would break UNIQUE(project_id,
    show_id), so the would-be duplicate goes first; then the remaining
    links and the tasks pointing at the source move to the keeper. The
    affected projects' rev moves so open pages refetch. Meetings and meeting
    series naming the source (3.75.0) follow it too. Caller commits."""
    pids = _show_projects(db, source_id)
    if not pids:
        return
    db.execute(
        'DELETE FROM pm_shows WHERE show_id = %s AND project_id IN '
        '(SELECT k.project_id FROM pm_shows k WHERE k.show_id = %s)', (source_id, keeper_id))
    db.execute('UPDATE pm_shows SET show_id = %s WHERE show_id = %s', (keeper_id, source_id))
    db.execute('UPDATE pm_tasks SET show_id = %s WHERE show_id = %s', (keeper_id, source_id))
    db.execute('UPDATE pm_meetings SET show_id = %s WHERE show_id = %s', (keeper_id, source_id))
    db.execute('UPDATE pm_meeting_series SET show_id = %s WHERE show_id = %s', (keeper_id, source_id))
    _bump_revs(db, pids)


def _lock_projects(db, pids):
    """Take the project row locks FIRST and in id order — the order every
    module write uses (ctx(lock=True), then its child rows). A hook that
    touched pm_tasks / pm_shows before the project row could deadlock with
    a task save, and the loser's error text names a module table to the
    admin who pressed Merge or Delete."""
    db.execute('SELECT id FROM pm_projects WHERE id = ANY(%s::int[]) ORDER BY id FOR UPDATE',
               (sorted(pids),)).fetchall()


def can_see_project(db, pid, uid):
    """True when user `uid` may open project `pid` right now: the module is
    on, they are a member, and their account can use the module
    (_access_sql). app.py asks this for a TENTATIVE show that lives in a
    project (3.79.0) — such a show is visible to the project's members. Never
    raises on a missing project (False)."""
    if not pid or not uid:
        return False
    r = db.execute(
        f"SELECT (SELECT value FROM app_settings WHERE key = %s) AS on_, "
        f"EXISTS (SELECT 1 FROM pm_members m WHERE m.project_id = %s AND m.user_id = %s) "
        f"AND {_access_sql('%s')} AS ok", (_SETTING, pid, uid, uid, uid)).fetchone()
    return bool(r) and r['on_'] == '1' and bool(r['ok'])


def project_names(db, uid, pids):
    """{pid: name} of the given projects that `uid` may open (members only) —
    for labelling tentative shows in My Shows / Settings. Others are left
    out: a name is shown only to someone who could open it."""
    pids = sorted({int(p) for p in pids if p})
    if not pids or not uid:
        return {}
    on = db.execute('SELECT value FROM app_settings WHERE key = %s', (_SETTING,)).fetchone()
    if not on or on['value'] != '1':
        return {}
    rows = db.execute(
        f"SELECT p.id, p.name FROM pm_projects p WHERE p.id = ANY(%s::int[]) AND EXISTS "
        f"(SELECT 1 FROM pm_members m WHERE m.project_id = p.id AND m.user_id = %s) "
        f"AND {_access_sql('%s')}", (pids, uid, uid, uid)).fetchall()
    return {r['id']: r['name'] for r in rows}


def on_show_delete(db, show_id):
    """A show is about to be deleted (app.py's _purge_show calls this first).
    The foreign keys clean up by themselves (pm_shows rows go, pm_tasks.show_id
    becomes NULL, and so does a meeting's / meeting series' show_id); this
    only moves the affected projects' rev so open pages refetch instead of
    showing a bar for a show that no longer exists. Caller commits."""
    pids = _show_projects(db, show_id)
    if pids:
        _bump_revs(db, pids)


def on_show_confirmed(db, show_id):
    """A tentative show became an ordinary show (app.py 3.79.0): move the
    linked projects' rev so open pages redraw its badge. Caller commits."""
    pids = _show_projects(db, show_id)
    if pids:
        _bump_revs(db, pids)


def on_user_delete(db, user_id):
    """An account is about to be deleted (app.py's delete_user calls this
    first). Its member / access rows cascade away; its bell rows do not
    (notifications.user_id has no foreign key) and they hold task titles and
    project names. Their pm_task_assignees rows cascade too; the tasks'
    first-assignee column moves on to whoever is next. Caller commits."""
    # Project rows FIRST (every project the account touches), then anything
    # else: the order every module write takes. Scrubbing the notifications
    # before the locks let a task save that was notifying this user deadlock
    # against the delete.
    pids = {r['project_id'] for r in db.execute(
        'SELECT project_id FROM pm_members WHERE user_id = %s '
        'UNION SELECT project_id FROM pm_task_assignees WHERE user_id = %s '
        'UNION SELECT project_id FROM pm_tasks WHERE assignee_id = %s',
        (user_id, user_id, user_id)).fetchall()}
    if pids:
        _lock_projects(db, pids)
    _scrub(db, user_id=user_id)
    if not pids:
        return
    db.execute(
        """UPDATE pm_tasks t SET assignee_id = (
                 SELECT ta.user_id FROM pm_task_assignees ta
                  WHERE ta.task_id = t.id AND ta.user_id <> %s
                  ORDER BY ta.position, ta.user_id LIMIT 1)
            WHERE t.assignee_id = %s""", (user_id, user_id))


def pending_email_items(db, delay_min):
    """Rows for app.py's inbox email job: this module's bell notifications
    left unread for `delay_min` minutes, STAMPED by the one statement that
    returns them — am_i_leader() can be true in several workers at once, and
    this way each row is handed out exactly once. Only for users who still
    have access (someone revoked since must not be mailed a title). [] while
    the module is off. Caller commits; the email it builds is `sensitive`."""
    if not _module_on(db):
        return []
    return [dict(r) for r in db.execute(
        # SKIP LOCKED: a row locked by someone marking it read (or by another
        # run of the job) is left for later instead of waited on — waiting
        # here, after the mention claim, deadlocked against "mark all read".
        f"""UPDATE notifications n SET emailed_at = CURRENT_TIMESTAMP
             WHERE n.id IN (
                   SELECT x.id FROM notifications x
                    WHERE x.kind = 'project' AND x.read_at IS NULL AND x.emailed_at IS NULL
                      AND x.created_at <= NOW() - %s * INTERVAL '1 minute'
                      AND {_access_sql('x.user_id')}
                    ORDER BY x.id FOR UPDATE SKIP LOCKED)
               AND n.read_at IS NULL AND n.emailed_at IS NULL
         RETURNING n.user_id, n.title, n.body""", (delay_min,)).fetchall()]


def run_hourly():
    """The hourly job (app.py's wrapper is leader-gated and catches
    DatabaseUnavailable). Own connection; never touches flask.session / ctx.
    (a) Due / overdue alerts for live, not-done tasks of non-archived
        projects: `due` when due today or tomorrow, `overdue` once past.
        To every assignee who is a current member with access; when none
        is, to the owner. Each alert is CLAIMED with INSERT … ON CONFLICT DO
        NOTHING RETURNING per recipient (ref = '<due date>:<user id>', so a
        re-dated task alerts again and someone added later still gets one) in the same transaction as its notification: two workers
        running at once send each alert once, and a crash loses neither.
    (b) projects_docs_module.retry_extractions(), when that module loaded.
    Returns the number of alerts sent."""
    if _core is None:
        return 0
    sent = 0
    db = _d['get_db']()
    try:
        if not _module_on(db):
            return 0
        today = date.today()
        soon = today + timedelta(days=1)
        # One claim per (task, kind, due date, RECIPIENT) since 3.68.1 — ref
        # '<date>:<uid>' — so someone put on the task after its alert went out
        # still gets one. A pre-3.68.1 claim (ref = the bare date) still
        # covers the whole task: nobody is alerted twice for it.
        rows = db.execute(
            f"""SELECT q.id, q.project_id, q.title, q.due_date, q.kind,
                       array_agg(r.u ORDER BY r.ord) AS rcpts
                  FROM (
                  SELECT t.id, t.project_id, t.title, t.due_date,
                         CASE WHEN t.due_date < %s THEN 'overdue' ELSE 'due' END AS kind,
                         COALESCE(
                           NULLIF(ARRAY(SELECT m.user_id FROM pm_task_assignees ta
                                          JOIN pm_members m ON m.project_id = t.project_id
                                                           AND m.user_id = ta.user_id
                                         WHERE ta.task_id = t.id AND {_access_sql('m.user_id')}
                                         ORDER BY ta.position, ta.user_id), '{{}}'::int[]),
                           ARRAY(SELECT m.user_id FROM pm_members m
                                  WHERE m.project_id = t.project_id AND m.role = 'owner'
                                    AND {_access_sql('m.user_id')})) AS rcpts
                    FROM pm_tasks t JOIN pm_projects p ON p.id = t.project_id
                   WHERE t.deleted_at IS NULL AND t.status <> 'done' AND p.status <> 'archived'
                     AND t.due_date IS NOT NULL AND t.due_date <= %s) q
                 CROSS JOIN LATERAL unnest(q.rcpts) WITH ORDINALITY AS r(u, ord)
                 WHERE NOT EXISTS (SELECT 1 FROM pm_task_alerts a
                                    WHERE a.task_id = q.id AND a.kind = q.kind
                                      AND a.ref = CAST(q.due_date AS TEXT))
                   AND NOT EXISTS (SELECT 1 FROM pm_task_alerts a
                                    WHERE a.task_id = q.id AND a.kind = q.kind
                                      AND a.ref = CAST(q.due_date AS TEXT) || ':' || CAST(r.u AS TEXT))
                 GROUP BY q.id, q.project_id, q.title, q.due_date, q.kind
                 ORDER BY q.id LIMIT 1000""", (today, soon)).fetchall()
        db.rollback()               # nothing held while we work through them
        for r in rows:
            ref = r['due_date'].isoformat()
            # Claim and notify in ONE transaction. A second worker's INSERT
            # waits on ours, then conflicts and returns nothing.
            claimed = [u for u in r['rcpts'] if db.execute(
                'INSERT INTO pm_task_alerts (task_id, kind, ref) VALUES (%s, %s, %s) '
                'ON CONFLICT DO NOTHING RETURNING task_id',
                (r['id'], r['kind'], f'{ref}:{int(u)}')).fetchone()]
            if claimed:
                try:
                    told = notify(db, r['project_id'], claimed, r['kind'],
                                  _link(r['project_id'], 'tasks', task=r['id']),
                                  f"t:{r['id']}:{r['kind']}:{ref}", subject=r['title'])
                except WriteLost:
                    db.rollback()   # the claims went with it: next hour retries
                    continue
                sent += len(told)
            db.commit()
        if sent:
            syslog('PM_ALERTS', count=sent)
    finally:
        db.close()
    docs = _d.get('docs')
    if docs is not None and hasattr(docs, 'retry_extractions'):
        try:
            docs.retry_extractions()
        except _d['db_unavailable']:
            raise
        except Exception as e:
            _log_failure('retry_extractions', e)
    return sent


# ─── Routes ───────────────────────────────────────────────────────────────────

def _page(template, **kw):
    """Render a module page (asset_v cache-busts the module's CSS / JS)."""
    return render_template(template, user=_d['get_current_user'](),
                           asset_v=str(_d.get('app_version') or ''), **kw)


def _routes_pages(app):

    @app.route('/projects', endpoint='pm_index')
    @wrap
    def pm_index(db, uid):
        # An admin here only through support has no project list of their
        # own (and no right to create one): send them back to the admin page.
        if not has_access():
            return redirect('/settings/projects')
        return _page('projects/index.html')

    @app.route('/projects/<int:pid>', endpoint='pm_project')
    @wrap
    def pm_project(db, uid, pid):
        try:
            ctx(db, pid)
        except Refuse:
            abort(404)              # a page, so the app's own "Page not found"
        return _page('projects/project.html', pid=pid)

    @app.route('/settings/projects', endpoint='pm_settings')
    @wrap_admin
    def pm_settings(db, uid):
        return _page('projects/settings.html')

    @app.route('/projects/assets/<name>', endpoint='pm_asset')
    def pm_asset(name):
        # No connection needed, so not under wrap — but the same check (the
        # gate made it already; memoized).
        if not _may_enter():
            abort(404)
        mime = _ASSETS.get(name)
        path = os.path.join(_ASSET_DIR, name) if mime else None
        if not path or not os.path.isfile(path):
            abort(404)
        resp = send_file(path, mimetype=mime, conditional=True, etag=True, max_age=None)
        # Revalidate every time (ETag makes that a 304): a deploy must never
        # leave a browser on old module code, and nothing here is public.
        resp.headers['Cache-Control'] = 'private, no-cache'
        return resp


def _routes_projects(app):

    @app.route('/api/projects', methods=['GET'], endpoint='pm_api_list')
    @wrap
    def pm_api_list(db, uid):
        if not has_access():        # not for an admin who is here only through support
            abort(404)
        today = date.today()
        rows = db.execute(
            f"""SELECT p.id, p.name, p.status, p.color, p.start_date, p.end_date, m.role,
                       (SELECT {_NAME_SQL} FROM pm_members o JOIN users u ON u.id = o.user_id
                         WHERE o.project_id = p.id AND o.role = 'owner') AS owner_name,
                       (SELECT COUNT(*) FROM pm_members x WHERE x.project_id = p.id) AS members,
                       t.total, t.done, t.open, t.overdue, ms.title AS ms_title, ms.d AS ms_date
                  FROM pm_projects p
                  JOIN pm_members m ON m.project_id = p.id AND m.user_id = %s
                  LEFT JOIN LATERAL (
                       SELECT COUNT(*) AS total,
                              COUNT(*) FILTER (WHERE x.status = 'done') AS done,
                              COUNT(*) FILTER (WHERE x.status <> 'done') AS open,
                              COUNT(*) FILTER (WHERE x.status <> 'done' AND x.due_date < %s) AS overdue
                         FROM pm_tasks x WHERE x.project_id = p.id AND x.deleted_at IS NULL) t ON TRUE
                  LEFT JOIN LATERAL (
                       SELECT x.title, COALESCE(x.due_date, x.start_date) AS d
                         FROM pm_tasks x
                        WHERE x.project_id = p.id AND x.deleted_at IS NULL AND x.is_milestone = 1
                          AND x.status <> 'done' AND COALESCE(x.due_date, x.start_date) >= %s
                        ORDER BY COALESCE(x.due_date, x.start_date), x.id LIMIT 1) ms ON TRUE
                 ORDER BY (p.status = 'archived'), LOWER(p.name), p.id""",
            (uid, today, today)).fetchall()
        return jsonify({'projects': [{
            'id': r['id'], 'name': r['name'], 'status': r['status'], 'color': r['color'] or '',
            'start_date': iso(r['start_date']), 'end_date': iso(r['end_date']), 'role': r['role'],
            'owner_name': r['owner_name'] or '', 'open': r['open'], 'overdue': r['overdue'],
            'done': r['done'], 'total': r['total'],
            'next_milestone': ({'title': r['ms_title'], 'date': iso(r['ms_date'])}
                               if r['ms_title'] is not None else None),
            'members': r['members']} for r in rows]})

    @app.route('/api/projects', methods=['POST'], endpoint='pm_api_create')
    @wrap
    def pm_api_create(db, uid):
        if not has_access():        # not for an admin who is here only through support
            abort(404)
        if session.get('is_readonly') or session.get('is_restricted'):
            raise Refuse(403, 'Your account is read-only.')
        body = _body()
        name = clean_text(body.get('name'), CAPS['title'], 'Name', line=True)
        if not name:
            raise Refuse(400, 'Give the project a name.')
        desc = clean_text(body.get('description'), CAPS['long'], 'Description')
        start = parse_date(body.get('start_date'), 'Start date')
        end = parse_date(body.get('end_date'), 'End date')
        if start and end and end < start:
            raise Refuse(400, 'The end date is before the start date.')
        color = valid_color(body.get('color'))
        # Serialize one user's creates (no project row to lock yet) so the
        # cap can't be passed by a burst of parallel requests.
        # The lock is the user's own pm_access row (they have one, or the
        # gate would have 404'd) — never the cross-app users table.
        db.execute('SELECT 1 FROM pm_access WHERE user_id = %s FOR UPDATE', (uid,))
        owned = db.execute("SELECT COUNT(*) AS n FROM pm_members WHERE user_id = %s AND role = 'owner'",
                           (uid,)).fetchone()['n']
        if owned >= LIMITS['owned_projects']:
            raise Refuse(400, f"You own {LIMITS['owned_projects']} projects. This is the limit.")
        pid = db.execute(
            'INSERT INTO pm_projects (name, description, start_date, end_date, color, created_by) '
            'VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (name, desc, start, end, color, uid)).fetchone()['id']
        db.execute("INSERT INTO pm_members (project_id, user_id, role, added_by) "
                   "VALUES (%s, %s, 'owner', %s)", (pid, uid, uid))
        activity(db, {'pid': pid, 'uid': uid, 'name': user_name(db, uid)},
                 'created', 'project', pid, 'created the project')
        db.commit()
        syslog('PM_PROJECT_CREATE', pid)
        return jsonify({'success': True, 'id': pid})

    @app.route('/api/projects/search', methods=['POST'], endpoint='pm_api_search')
    @wrap
    def pm_api_search(db, uid):
        """The sidebar box: my projects by name and my projects' live tasks by
        title, ≤ 8 — or ≤ `limit` (up to 50) for the /projects?q= results
        list. POST so the text never sits in a url (perf log, history)."""
        if not has_access():        # not for an admin who is here only through support
            abort(404)
        body = _body()
        q = clean_text(body.get('q'), CAPS['q'], 'Search', line=True)
        n = to_int(body['limit'], 'Limit', 1, 50) if body.get('limit') is not None else 8
        if len(q) < 2:
            return jsonify({'results': []})
        like = _like(q)
        projects = db.execute(
            """SELECT p.id, p.name, p.status FROM pm_projects p
                 JOIN pm_members m ON m.project_id = p.id AND m.user_id = %s
                WHERE p.name ILIKE %s
                ORDER BY (p.status = 'archived'), p.updated_at DESC, p.id LIMIT %s""",
            (uid, like, n)).fetchall()
        tasks = db.execute(
            """SELECT t.id, t.project_id, t.title, p.name FROM pm_tasks t
                 JOIN pm_members m ON m.project_id = t.project_id AND m.user_id = %s
                 JOIN pm_projects p ON p.id = t.project_id
                WHERE t.deleted_at IS NULL AND p.status <> 'archived' AND t.title ILIKE %s
                ORDER BY (t.status = 'done'), t.updated_at DESC, t.id LIMIT %s""",
            (uid, like, n)).fetchall()
        pr = [{'type': 'project', 'project_id': r['id'], 'title': r['name'],
               'sub': _PROJECT_STATUS_LABEL.get(r['status'], '')} for r in projects]
        tk = [{'type': 'task', 'project_id': r['project_id'], 'task_id': r['id'],
               'title': r['title'], 'sub': r['name']} for r in tasks]
        # Projects first, but leave room for tasks when both match.
        head = pr[:max(n // 2, n - len(tk))]
        return jsonify({'results': (head + tk)[:n]})

    @app.route('/api/projects/<int:pid>', methods=['GET'], endpoint='pm_api_state')
    @wrap
    def pm_api_state(db, uid, pid):
        """The STATE bundle: everything the project page needs in one read."""
        c = ctx(db, pid)
        p = c.project
        owner = _acting_owner_id(db, pid)
        sched = _sched(db, pid)
        show_ids = [r['show_id'] for r in db.execute(
            'SELECT show_id FROM pm_shows WHERE project_id = %s ORDER BY id', (pid,)).fetchall()]
        show_ids = [s for s in show_ids if _d['can_access_show'](uid, s)]
        shows = _show_bars(db, show_ids)
        # Progress of each show's schedule / advance (3.79.0, counts only)
        # for show tasks' progress line.
        prog = _d['show_progress'](db, [x['id'] for x in shows]) if shows else {}
        for x in shows:
            x['progress'] = prog.get(x['id'])
        # 'discussion' counts the whole FEED (3.64.0) — every comment of
        # this project, whatever it hangs off, plus the activity rows it is
        # interleaved with. The key name is unchanged so older open pages
        # keep working; what it counts is not.
        act_sql, act_args = _activity_visible_sql(c)
        counts = db.execute(
            f"""SELECT
                 (SELECT COUNT(*) FROM pm_comments c WHERE c.project_id = %s
                     AND c.deleted_at IS NULL AND {_comment_visible_sql(c)}) AS comments,
                 (SELECT COUNT(*) FROM pm_activity a WHERE a.project_id = %s{act_sql})
                   AS activity,
                 (SELECT COUNT(*) FROM pm_files f WHERE f.project_id = %s
                     AND f.deleted_at IS NULL AND {can_see_file_sql(c)}) AS files,
                 (SELECT COUNT(*) FROM pm_notes x WHERE x.project_id = %s
                     AND x.deleted_at IS NULL) AS notes,
                 (SELECT COUNT(*) FROM pm_budget_lines x WHERE x.project_id = %s
                     AND x.deleted_at IS NULL) AS budget_lines""",
            [pid, pid] + act_args + [pid, pid, pid]).fetchone()
        proj = _project_out(db, p)
        return jsonify({
            'project': proj,
            'me': {'id': uid, 'name': c.name, 'role': c.role, 'can_edit': c.can_edit,
                   'can_manage': c.can_manage, 'can_comment': c.can_comment,
                   'can_budget': c.can_budget, 'can_create_show': (not c.readonly) and _can_create_show(),
                   # Confirm a tentative show / set a follower (3.79.0).
                   'can_confirm_show': c.can_edit and (not c.readonly) and _can_create_show(),
                   'can_claim': owner is None and _first_in_line(db, pid) == uid and not c.readonly,
                   # 3.75.0: meeting notes are open to every role (viewers
                   # too); support = a non-member admin (support access).
                   'can_note': c.can_note, 'support': c.support,
                   'ai': _ai_enabled(),
                   'readonly': c.readonly, 'archived': c.archived},
            'members': _members_out(db, pid),
            'tasks': _tasks_out(db, pid, sched=sched),
            'shows': shows,
            'contacts': _contacts_out(db, pid),
            'markers': _markers_out(db, pid),
            'meetings': _meetings_out(db, pid),
            'teams': _teams_out(db, pid),
            'group_colors': _group_colors(db, pid),
            'venues': list(_d['get_distinct_venues'](db)),
            'discussion_count': counts['comments'] + counts['activity'],
            # Comments alone: the Discussion badge while activity is hidden (3.67.0).
            'comment_count': counts['comments'],
            # A member who may not see the budget must not learn it has lines.
            'counts': {'files': counts['files'], 'notes': counts['notes'],
                       'budget_lines': counts['budget_lines'] if c.can_budget else 0},
            'activity': _activity_rows(db, c, 30),
            'today': date.today().isoformat()})

    @app.route('/api/projects/<int:pid>/rev', methods=['GET'], endpoint='pm_api_rev')
    @wrap
    def pm_api_rev(db, uid, pid):
        # The 10-second poll: ONE statement, no ctx. A removed member gets
        # the 404 that tells the page to close (3.75.0: a non-member passes
        # only as a support admin, support_active).
        r = db.execute(
            'SELECT p.rev, EXISTS (SELECT 1 FROM pm_members m WHERE m.project_id = p.id '
            'AND m.user_id = %s) AS member FROM pm_projects p WHERE p.id = %s',
            (uid, _url_id(pid))).fetchone()
        if not r or not (r['member'] or support_active(pid, db)):
            raise Refuse(404, _NOT_FOUND)
        # `today` lets a page left open overnight notice the date changed
        # (overdue flags, the Timeline's today line) without any write.
        return jsonify({'rev': r['rev'], 'today': date.today().isoformat()})

    @app.route('/api/projects/<int:pid>', methods=['PUT'], endpoint='pm_api_update')
    @wrap
    def pm_api_update(db, uid, pid):
        """Partial update. Editors: name, description, status, color, dates,
        summary_text, risks_text. Owner only: budget_visibility,
        viewers_can_comment, and reopening an archived project."""
        c = ctx(db, pid, 'view', lock=True)
        body, p, new = _body(), c.project, {}
        if 'name' in body:
            new['name'] = clean_text(body['name'], CAPS['title'], 'Name', line=True)
            if not new['name']:
                raise Refuse(400, 'Give the project a name.')
        for k, label in (('description', 'Description'), ('summary_text', 'Summary'),
                         ('risks_text', 'Risks')):
            if k in body:
                new[k] = clean_text(body[k], CAPS['long'], label)
        # Summary / Risks autosave sends `base` = {key: the text it started
        # from}. Someone else saved in between → 409 with what is saved now,
        # and the page asks "Load theirs / Keep mine" instead of writing the
        # whole box over their text. (Keep mine re-sends with the new base.)
        base = body.get('base')
        if isinstance(base, dict):
            moved = {k: p[k] or '' for k in ('summary_text', 'risks_text')
                     if k in new and isinstance(base.get(k), str) and base[k] != (p[k] or '')}
            if moved:
                raise Refuse(409, 'A different user changed this while you typed.', current=moved)
        if 'status' in body:
            new['status'] = one_of(body['status'], PROJECT_STATUSES, 'Status')
        if 'color' in body:
            new['color'] = valid_color(body['color'])
        if 'start_date' in body:
            new['start_date'] = parse_date(body['start_date'], 'Start date')
        if 'end_date' in body:
            new['end_date'] = parse_date(body['end_date'], 'End date')
        if 'budget_visibility' in body:
            new['budget_visibility'] = one_of(body['budget_visibility'], BUDGET_VISIBILITY,
                                              'Budget visibility')
        if 'viewers_can_comment' in body:
            new['viewers_can_comment'] = to_flag(body['viewers_can_comment'], 'Viewers can comment')
        owner_keys = {'budget_visibility', 'viewers_can_comment'} & set(new)
        if c.archived:
            # Read only for everyone — except that its owner may reopen it
            # (and change other fields in that same save).
            if new.get('status', 'archived') == 'archived':
                raise Refuse(403, _ARCHIVED)
            if not c.can_manage:
                raise Refuse(403, _OWNER_ONLY)
        elif c.readonly or c.role not in ('owner', 'editor', 'support'):
            raise Refuse(403, _VIEW_ONLY)
        if owner_keys and not c.can_manage:
            raise Refuse(403, _OWNER_ONLY)
        start = new.get('start_date', p['start_date'])
        end = new.get('end_date', p['end_date'])
        if start and end and end < start and ({'start_date', 'end_date'} & set(new)):
            raise Refuse(400, 'The end date is before the start date.')
        changed = {k: v for k, v in new.items() if not _same(p[k], v)}
        if not changed:             # an identical save changes (and logs) nothing
            return jsonify({'success': True, 'unchanged': True, 'rev': p['rev'], 'project': _project_out(db, p)})
        sets = ', '.join(f'{k} = %s' for k in changed)      # keys come from the fixed list above
        db.execute(f'UPDATE pm_projects SET {sets} WHERE id = %s', (*changed.values(), pid))
        rev = touch(db, pid)
        autosave = set(changed) <= {'summary_text', 'risks_text'}
        if autosave:
            # Typing into Summary / Risks saves every few seconds: one
            # history line per person per 10 minutes, not one per keystroke.
            quiet = db.execute(
                "SELECT 1 FROM pm_activity WHERE project_id = %s AND user_id = %s AND verb = 'summary' "
                "AND created_at > NOW() - INTERVAL '10 minutes' LIMIT 1", (pid, uid)).fetchone()
            if not quiet:
                activity(db, c, 'summary', 'project', pid, 'edited the summary and risks')
        else:
            bits = []
            if 'name' in changed:
                bits.append('renamed the project')
            if 'status' in changed:
                bits.append('set the status to ' + _PROJECT_STATUS_LABEL[changed['status']])
            if 'budget_visibility' in changed:
                bits.append('changed who can see the budget')
            if 'viewers_can_comment' in changed:
                bits.append('changed whether viewers can comment')
            if not bits or (set(changed) - {'name', 'status', 'budget_visibility', 'viewers_can_comment'}):
                bits.append('updated the project details')
            activity(db, c, 'updated', 'project', pid, ', '.join(bits))
            if 'budget_visibility' in changed:
                _withdraw_budget(db, pid)
            quiet = False
        db.commit()
        if not quiet:
            syslog('PM_PROJECT_UPDATE', pid)
        fresh = db.execute(f'SELECT {_PROJECT_COLS} FROM pm_projects p WHERE p.id = %s', (pid,)).fetchone()
        return jsonify({'success': True, 'rev': rev, 'project': _project_out(db, fresh)})

    @app.route('/api/projects/<int:pid>', methods=['DELETE'], endpoint='pm_api_delete')
    @wrap
    def pm_api_delete(db, uid, pid):
        ctx(db, pid, 'owner', lock=True)
        if _body().get('confirm') != 'DELETE':
            raise Refuse(400, 'Type DELETE to confirm.')
        keys = _delete_project(db, pid)
        db.commit()
        _s3_cleanup(keys, pid)
        syslog('PM_PROJECT_DELETE', pid)
        return jsonify({'success': True})

    @app.route('/api/projects/<int:pid>/claim-owner', methods=['POST'], endpoint='pm_claim_owner')
    @wrap
    def pm_claim_owner(db, uid, pid):
        """An ownerless project (its owner's account was deleted, locked, or
        lost access to the module) is taken over by the ONE member first in
        line (an admin assigns one instead: pm_admin_set_owner). An owner row that can no longer act is
        demoted to editor first (the unique index allows one owner)."""
        c = ctx(db, pid, 'view', lock=True)
        if _acting_owner_id(db, pid) is not None:
            raise Refuse(409, 'This project has an owner at this time.')
        if c.readonly or _first_in_line(db, pid) != uid:
            raise Refuse(403, "You cannot take over this project.")
        db.execute("UPDATE pm_members SET role = 'editor' WHERE project_id = %s AND role = 'owner'",
                   (pid,))
        db.execute("UPDATE pm_members SET role = 'owner' WHERE project_id = %s AND user_id = %s",
                   (pid, uid))
        _withdraw_budget(db, pid)
        rev = touch(db, pid)
        activity(db, c, 'owner', 'member', uid, 'became the owner')
        db.commit()
        syslog('PM_OWNER_CLAIM', pid, user_id=uid)
        return jsonify({'success': True, 'rev': rev, 'members': _members_out(db, pid)})


def _delete_project(db, pid):
    """Delete a project and everything in it (FK cascade), and scrub its
    notifications. Returns the S3 keys of its files, for the caller to
    delete AFTER commit."""
    keys = [r['s3_key'] for r in db.execute(
        "SELECT s3_key FROM pm_file_versions WHERE project_id = %s AND s3_key IS NOT NULL "
        "AND s3_key <> ''", (pid,)).fetchall()]
    _scrub(db, pid=pid)
    # The crew bucket and every shift in it stay (technicians' work history
    # is never destroyed); it just stops being this project's.
    _d['crew_unlink'](db, pid)
    # Its tentative (draft) shows stay, as their owners' private drafts
    # (Settings → Shows lists them for admins, 3.79.0).
    db.execute('UPDATE shows SET tentative_project_id = NULL WHERE tentative_project_id = %s', (pid,))
    db.execute('DELETE FROM pm_projects WHERE id = %s', (pid,))
    return keys


def _routes_members(app):

    def addable_sql():
        # May be added to a project: has module access, usable account, and
        # not on it yet. The owner's picker and the add route share this.
        return (f"{_USABLE_USER_SQL} AND {_access_sql('u.id')} AND NOT EXISTS "
                "(SELECT 1 FROM pm_members m WHERE m.project_id = %s AND m.user_id = u.id)")

    def member_row(db, pid, target):
        r = db.execute(
            f"""SELECT m.user_id, m.role, {_NAME_SQL} AS name, COALESCE(u.is_readonly, 0) AS ro,
                       {_access_sql('m.user_id')} AS active
                  FROM pm_members m JOIN users u ON u.id = m.user_id
                 WHERE m.project_id = %s AND m.user_id = %s""", (pid, _url_id(target))).fetchone()
        if not r:
            raise Refuse(404, _NOT_FOUND)
        return r

    @app.route('/api/projects/<int:pid>/people', methods=['GET'], endpoint='pm_people')
    @wrap
    def pm_people(db, uid, pid):
        ctx(db, pid, 'owner')
        rows = db.execute(
            f"""SELECT u.id, {_NAME_SQL} AS name FROM users u
                 WHERE {addable_sql()} ORDER BY LOWER({_NAME_SQL}), u.id""", (pid,)).fetchall()
        return jsonify({'people': [{'id': r['id'], 'name': r['name']} for r in rows]})

    @app.route('/api/projects/<int:pid>/members', methods=['POST'], endpoint='pm_member_add')
    @wrap
    def pm_member_add(db, uid, pid):
        c = ctx(db, pid, 'owner', lock=True)
        if c.archived:              # read-only until reopened (members too)
            raise Refuse(403, _ARCHIVED)
        body = _body()
        target = to_int(body.get('user_id'), 'Person')
        role = one_of(body.get('role'), ('editor', 'viewer'), 'Role')
        u = db.execute(f'SELECT u.id, {_NAME_SQL} AS name FROM users u WHERE u.id = %s AND {addable_sql()}',
                       (target, pid)).fetchone()
        if not u:
            # One message for "no such user", "no access" and "already on
            # it": the owner learns nothing about accounts they can't add.
            raise Refuse(400, "That person cannot be added.")
        n = db.execute('SELECT COUNT(*) AS n FROM pm_members WHERE project_id = %s', (pid,)).fetchone()['n']
        if n >= LIMITS['members']:
            raise Refuse(400, f"A project can have a maximum of {LIMITS['members']} members.")
        db.execute('INSERT INTO pm_members (project_id, user_id, role, added_by) VALUES (%s, %s, %s, %s)',
                   (pid, target, role, uid))
        rev = touch(db, pid)
        activity(db, c, 'added', 'member', target, f"added {u['name']} as {role}")
        notify(db, pid, [target], 'invite', _link(pid), f'm:{target}', actor_id=uid)
        db.commit()
        syslog('PM_MEMBER_ADD', pid, user_id=target)
        return jsonify({'success': True, 'rev': rev, 'members': _members_out(db, pid)})

    @app.route('/api/projects/<int:pid>/members/<int:target>', methods=['PUT'], endpoint='pm_member_role')
    @wrap
    def pm_member_role(db, uid, pid, target):
        c = ctx(db, pid, 'owner', lock=True)
        if c.archived:              # read-only until reopened (members too)
            raise Refuse(403, _ARCHIVED)
        role = one_of(_body().get('role'), ('editor', 'viewer'), 'Role')
        m = member_row(db, pid, target)
        if m['role'] == 'owner':
            raise Refuse(400, 'Use Transfer ownership.')
        if m['role'] != role:
            db.execute('UPDATE pm_members SET role = %s WHERE project_id = %s AND user_id = %s',
                       (role, pid, target))
            rev = touch(db, pid)
            activity(db, c, 'role', 'member', target, f"changed {m['name']} to {role}")
            _withdraw_budget(db, pid)
            db.commit()
            syslog('PM_MEMBER_ROLE', pid, user_id=target)
        else:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'members': _members_out(db, pid)})
        return jsonify({'success': True, 'rev': rev, 'members': _members_out(db, pid)})

    @app.route('/api/projects/<int:pid>/members/<int:target>', methods=['DELETE'],
               endpoint='pm_member_remove')
    @wrap
    def pm_member_remove(db, uid, pid, target):
        """The owner removes someone, or a member leaves (target = self).
        Their tasks keep them as an assignee (the page shows "(not on
        project)"); they leave the project's teams;
        their notifications about this project are scrubbed, read or not."""
        c = ctx(db, pid, 'view', lock=True)
        leaving = target == uid
        if c.archived and not leaving:    # leaving an archived project is still allowed
            raise Refuse(403, _ARCHIVED)
        if c.readonly:
            raise Refuse(403, _VIEW_ONLY)
        if not leaving and c.role != 'owner':
            raise Refuse(403, _OWNER_ONLY)
        m = member_row(db, pid, target)
        if m['role'] == 'owner':
            raise Refuse(400, 'Transfer ownership before you leave the project.')
        db.execute('DELETE FROM pm_members WHERE project_id = %s AND user_id = %s', (pid, target))
        # Teams hold members only. Tasks keep the person (they did the work).
        db.execute('DELETE FROM pm_team_members WHERE project_id = %s AND user_id = %s', (pid, target))
        _scrub(db, pid=pid, user_id=target)
        rev = touch(db, pid)
        activity(db, c, 'left' if leaving else 'removed', 'member', target,
                 'left the project' if leaving else f"removed {m['name']}")
        db.commit()
        syslog('PM_MEMBER_LEAVE' if leaving else 'PM_MEMBER_REMOVE', pid, user_id=target)
        if leaving:                 # no longer entitled to the member list
            return jsonify({'success': True})
        return jsonify({'success': True, 'rev': rev, 'members': _members_out(db, pid),
                        'teams': _teams_out(db, pid)})

    @app.route('/api/projects/<int:pid>/members/<int:target>/owner', methods=['POST'],
               endpoint='pm_member_owner')
    @wrap
    def pm_member_owner(db, uid, pid, target):
        """Transfer ownership. Under the project lock (ctx re-reads my role
        after waiting, so a second transfer racing this one finds I am no
        longer the owner); the old owner is demoted FIRST — the one-owner
        unique index would refuse two owners even for a moment."""
        c = ctx(db, pid, 'owner', lock=True)
        if c.archived:              # read-only until reopened (members too)
            raise Refuse(403, _ARCHIVED)
        m = member_row(db, pid, target)
        if target == uid or m['role'] == 'owner' or not m['active'] or m['ro']:
            raise Refuse(400, "That person cannot be the owner.")
        db.execute("UPDATE pm_members SET role = 'editor' WHERE project_id = %s AND user_id = %s",
                   (pid, uid))
        db.execute("UPDATE pm_members SET role = 'owner' WHERE project_id = %s AND user_id = %s",
                   (pid, target))
        rev = touch(db, pid)
        activity(db, c, 'owner', 'member', target, f"made {m['name']} the owner")
        notify(db, pid, [target], 'owner', _link(pid), 'o', actor_id=uid)
        _withdraw_budget(db, pid)
        db.commit()
        syslog('PM_OWNER_TRANSFER', pid, user_id=target)
        return jsonify({'success': True, 'rev': rev, 'members': _members_out(db, pid)})


def _routes_teams(app):
    """Teams (3.67.0): named sets of a project's members, a shortcut for
    putting several people on a task at once. Editors manage them (they
    are the ones assigning). Assigning a team copies its members onto the
    task; editing a team later never touches tasks already assigned."""

    def fields(db, pid, body, cur=None):
        out = {}
        if 'name' in body or cur is None:
            out['name'] = clean_text(body.get('name'), CAPS['short'], 'Team name', line=True)
            if not out['name']:
                raise Refuse(400, 'Type a name for the team.')
            dup = db.execute('SELECT 1 FROM pm_teams WHERE project_id = %s AND LOWER(name) = LOWER(%s) '
                             'AND id <> %s', (pid, out['name'], cur['id'] if cur else 0)).fetchone()
            if dup:
                raise Refuse(400, 'A team with that name is in the list at this time.')
        if 'member_ids' in body:
            raw = body['member_ids']
            if not isinstance(raw, list) or len(raw) > LIMITS['members']:
                raise Refuse(400, 'Team members are not valid.')
            ids = sorted({to_int(v, 'Person') for v in raw})
            if ids:
                ok = {r['user_id'] for r in db.execute(
                    'SELECT user_id FROM pm_members WHERE project_id = %s AND user_id = ANY(%s::int[])',
                    (pid, ids)).fetchall()}
                if len(ok) != len(ids):
                    raise Refuse(400, 'Select members of the project.')
            out['member_ids'] = ids
        return out

    def set_members(db, pid, team_id, ids):
        db.execute('DELETE FROM pm_team_members WHERE team_id = %s AND project_id = %s '
                   'AND NOT (user_id = ANY(%s::int[]))', (team_id, pid, ids))
        for u in ids:
            db.execute('INSERT INTO pm_team_members (team_id, project_id, user_id) VALUES (%s, %s, %s) '
                       'ON CONFLICT DO NOTHING', (team_id, pid, u))

    def team_row(db, pid, team_id):
        r = db.execute('SELECT id, name FROM pm_teams WHERE id = %s AND project_id = %s',
                       (_url_id(team_id), pid)).fetchone()
        if not r:
            raise Refuse(404, _NOT_FOUND)
        return r

    @app.route('/api/projects/<int:pid>/teams', methods=['POST'], endpoint='pm_team_create')
    @wrap
    def pm_team_create(db, uid, pid):
        c = ctx(db, pid, 'edit', lock=True)
        f = fields(db, pid, _body())
        n = db.execute('SELECT COUNT(*) AS n FROM pm_teams WHERE project_id = %s', (pid,)).fetchone()['n']
        if n >= LIMITS['teams']:
            raise Refuse(400, f"A project can have a maximum of {LIMITS['teams']} teams.")
        team_id = db.execute('INSERT INTO pm_teams (project_id, name, created_by) VALUES (%s, %s, %s) '
                             'RETURNING id', (pid, f['name'], uid)).fetchone()['id']
        set_members(db, pid, team_id, f.get('member_ids', []))
        rev = touch(db, pid)
        activity(db, c, 'created', 'team', team_id, f"created the team {_quote(f['name'])}")
        db.commit()
        syslog('PM_TEAM_CREATE', pid, team_id=team_id)
        return jsonify({'success': True, 'rev': rev, 'id': team_id, 'teams': _teams_out(db, pid)})

    @app.route('/api/projects/<int:pid>/teams/<int:team_id>', methods=['PUT'], endpoint='pm_team_update')
    @wrap
    def pm_team_update(db, uid, pid, team_id):
        c = ctx(db, pid, 'edit', lock=True)
        cur = team_row(db, pid, team_id)
        f = fields(db, pid, _body(), cur)
        have = sorted(r['user_id'] for r in db.execute(
            'SELECT user_id FROM pm_team_members WHERE team_id = %s', (team_id,)).fetchall())
        rename = 'name' in f and f['name'] != cur['name']
        remember = 'member_ids' in f and f['member_ids'] != have
        if not rename and not remember:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'teams': _teams_out(db, pid)})
        if rename:
            db.execute('UPDATE pm_teams SET name = %s WHERE id = %s AND project_id = %s',
                       (f['name'], team_id, pid))
        if remember:
            set_members(db, pid, team_id, f['member_ids'])
        rev = touch(db, pid)
        name = f.get('name', cur['name'])
        activity(db, c, 'updated', 'team', team_id,
                 f"renamed the team {_quote(cur['name'])} to {_quote(name)}" if rename and not remember
                 else f'changed the team {_quote(name)}')
        db.commit()
        syslog('PM_TEAM_UPDATE', pid, team_id=team_id)
        return jsonify({'success': True, 'rev': rev, 'teams': _teams_out(db, pid)})

    @app.route('/api/projects/<int:pid>/teams/<int:team_id>', methods=['DELETE'], endpoint='pm_team_delete')
    @wrap
    def pm_team_delete(db, uid, pid, team_id):
        c = ctx(db, pid, 'edit', lock=True)
        cur = team_row(db, pid, team_id)
        db.execute('DELETE FROM pm_teams WHERE id = %s AND project_id = %s', (team_id, pid))
        rev = touch(db, pid)
        activity(db, c, 'deleted', 'team', team_id, f"deleted the team {_quote(cur['name'])}")
        db.commit()
        syslog('PM_TEAM_DELETE', pid, team_id=team_id)
        return jsonify({'success': True, 'rev': rev, 'teams': _teams_out(db, pid)})


def _routes_tasks(app):

    def write_response(db, c, before, saved, rev, **extra):
        tasks, new = _after_task_write(db, c, before, saved)
        return dict({'success': True, 'rev': rev, 'tasks': tasks, 'new_conflicts': new}, **extra)

    @app.route('/api/projects/<int:pid>/tasks', methods=['POST'], endpoint='pm_task_create')
    @wrap
    def pm_task_create(db, uid, pid):
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        f = _task_fields(db, c, body)
        who = f.pop('assignee_ids', [])
        dep_ids = _dep_ids(db, pid, body.get('depends_on'))
        if _live_task_count(db, pid) >= LIMITS['tasks']:
            raise Refuse(400, f"This project has the maximum of {LIMITS['tasks']} tasks.")
        before = _conflicts(*_sched(db, pid))
        status = f.get('status', 'todo')
        if status == 'done' and f.get('requires_file'):
            raise Refuse(409, _NEEDS_FILE)      # a brand-new task has no file yet
        order = db.execute('SELECT COALESCE(MAX(sort_order), 0) + 10 AS n FROM pm_tasks WHERE project_id = %s',
                           (pid,)).fetchone()['n']
        tid = db.execute(
            """INSERT INTO pm_tasks (project_id, title, description, status, priority, assignee_id,
                      group_name, start_date, due_date, is_milestone, milestone_date, sort_order,
                      contact_id, meeting_id, completed_at, completed_by, created_by, updated_by,
                      updated_name, requires_file, kind)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       CASE WHEN %s THEN CURRENT_TIMESTAMP END, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (pid, f['title'], f.get('description', ''), status, f.get('priority', 1),
             who[0] if who else None, f.get('group_name', ''), f.get('start_date'), f.get('due_date'),
             f.get('is_milestone', 0), f.get('milestone_date'), order, f.get('contact_id'),
             f.get('meeting_id'), status == 'done', uid if status == 'done' else None, uid, uid, c.name,
             f.get('requires_file', 0), f.get('kind', 'task'))).fetchone()['id']
        _set_deps(db, pid, tid, dep_ids)
        if who:
            _set_assignees(db, pid, tid, who)
        rev = touch(db, pid)
        activity(db, c, 'created', 'task', tid, f"created task {_quote(f['title'])}"
                 + (f' for {_names(db, who)}' if who else ''))
        for u in who:
            _notify_assignee(db, c, tid, f['title'], u)
        resp = write_response(db, c, before, [tid], rev, id=tid)
        db.commit()
        syslog('PM_TASK_CREATE', pid, task_id=tid)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>', methods=['PUT'], endpoint='pm_task_update')
    @wrap
    def pm_task_update(db, uid, pid, tid):
        """PARTIAL: only keys present are written. Editors — or a view-only
        member changing ONLY the status of a task assigned to them (they do
        the work, they may tick it off)."""
        c = ctx(db, pid, 'view', lock=True)
        body = _body()
        cur = live_task(db, pid, tid, code=404)
        old_who = task_assignees(db, pid, tid)
        if not c.can_edit:
            own_status = (set(body) == {'status'} and uid in old_who
                          and not c.readonly and not c.archived)
            if not own_status:
                raise Refuse(403, _ARCHIVED if c.archived else _VIEW_ONLY)
        f = _task_fields(db, c, body, cur)
        new_who = f.pop('assignee_ids', None)
        # Order alone is not a change (the first one is only a default sort).
        if new_who is not None and set(new_who) == set(old_who):
            new_who = None
        # A date change that did not name the milestone still moves it.
        follow = _milestone_follow(f, cur) if ('milestone_date' not in body and not f.get('is_milestone')) else None
        if follow:
            f['milestone_date'] = follow[0]
        tasks, deps = _sched(db, pid)
        dep_ids = None
        if 'depends_on' in body:
            dep_ids = _dep_ids(db, pid, body['depends_on'], tid)
            # Edges to soft-deleted tasks stay, so they stay in the check.
            kept = {d for d in deps.get(tid, ()) if d in tasks and tasks[d]['gone']}
            if _would_loop(deps, tid, set(dep_ids) | kept):
                raise Refuse(400, 'This change will make a loop.')
            live_now = sorted(d for d in deps.get(tid, ()) if d in tasks and not tasks[d]['gone'])
            if live_now == dep_ids:
                dep_ids = None
        changed = {k: v for k, v in f.items() if not _same(cur[k], v)}
        if not changed and dep_ids is None and new_who is None:     # an identical save is not a write
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'new_conflicts': [],
                            'tasks': _tasks_out(db, pid, [tid], (tasks, deps))})
        if changed.get('status') == 'done' and int(changed.get('requires_file', cur['requires_file']) or 0) \
                and not _task_file_count(db, pid, tid):
            raise Refuse(409, _NEEDS_FILE)
        before = _conflicts(tasks, deps)
        sets, args = ['updated_at = CURRENT_TIMESTAMP', 'updated_by = %s', 'updated_name = %s'], [uid, c.name]
        for k, v in changed.items():            # keys come from _task_fields' fixed list
            sets.append(f'{k} = %s')
            args.append(v)
        if 'status' in changed:
            if changed['status'] == 'done':
                sets += ['completed_at = CURRENT_TIMESTAMP', 'completed_by = %s']
                args.append(uid)
            else:
                sets += ['completed_at = NULL', 'completed_by = NULL']
        db.execute(f"UPDATE pm_tasks SET {', '.join(sets)} WHERE id = %s AND project_id = %s",
                   (*args, tid, pid))
        if dep_ids is not None:
            _set_deps(db, pid, tid, dep_ids)
        added, removed = _set_assignees(db, pid, tid, new_who) if new_who is not None else ([], [])
        rev = touch(db, pid)
        title = changed.get('title', cur['title'])
        keys = (set(changed) | ({'depends_on'} if dep_ids is not None else set())
                | ({'assignees'} if new_who is not None else set()))
        if follow:
            keys.discard('milestone_date')      # it followed the dates; it is not what was edited
        if keys == {'status'}:
            detail = f"set {_quote(title)} to {_TASK_STATUS_LABEL[changed['status']]}"
        elif keys == {'title'}:
            detail = f"renamed {_quote(cur['title'])} to {_quote(title)}"
        elif keys == {'milestone_date'}:
            detail = (f"set the key date on {_quote(title)} to {iso(changed['milestone_date'])}"
                      if changed['milestone_date'] else f'cleared the key date on {_quote(title)}')
        elif keys <= {'start_date', 'due_date'}:
            detail = f'changed the dates of {_quote(title)}'
        elif keys == {'assignees'}:
            bits = []
            if added:
                bits.append(f'assigned {_quote(title)} to {_names(db, added)}')
            if removed:
                bits.append(f"took {_names(db, removed)} off {_quote(title)}" if new_who
                            else f'unassigned {_quote(title)}')
            detail = '; '.join(bits)
        elif keys == {'depends_on'}:
            detail = f'changed what {_quote(title)} depends on'
        elif keys == {'requires_file'}:
            detail = (f'made {_quote(title)} need a file to finish' if changed['requires_file']
                      else f'{_quote(title)} no longer needs a file to finish')
        elif keys == {'kind'}:
            detail = f"made {_quote(title)} {_KIND_LABEL[changed['kind']]}"
        elif keys == {'meeting_id'}:
            detail = (f'linked {_quote(title)} to a meeting' if changed['meeting_id']
                      else f'unlinked {_quote(title)} from its meeting')
        else:
            detail = f'updated {_quote(title)}'
        if follow:
            detail += (f'; its key date moved to {iso(follow[0])}' if follow[1] == 'moved'
                       else f'; its key date no longer fitted and moved to {iso(follow[0])}')
        activity(db, c, 'updated', 'task', tid, detail)
        for u in removed:
            # "Assigned to you" / "Due soon" must not outlive the assignment.
            _withdraw_task(db, pid, tid, user_id=u, kinds=('assign', 'due', 'overdue'))
            _unassign(db, pid, tid, u)
        for u in added:
            _notify_assignee(db, c, tid, title, u)
        if 'status' in changed:
            # Done (or back from done): the count of their notices follows.
            for u in old_who:
                if u not in removed:
                    _assign_notice(db, pid, u)
        if changed.get('status') == 'done':
            _withdraw_task(db, pid, tid, kinds=('due', 'overdue'))
        elif 'due_date' in changed:
            # Re-dated: notices about the old date are no longer true.
            _withdraw_task(db, pid, tid, kinds=('due', 'overdue'))
        resp = write_response(db, c, before, [tid], rev)
        db.commit()
        syslog('PM_TASK_UPDATE', pid, task_id=tid)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/deps/<int:did>', methods=['PUT'],
               endpoint='pm_task_dep_overlap')
    @wrap
    def pm_task_dep_overlap(db, uid, pid, tid, did):
        """Accept (or take back) an overlap on ONE dependency: `tid` may
        begin up to `overlap_days` earlier than "after `did` finishes"
        allows, for the reason in `note` (required with days > 0). 0 takes
        it back. Never moves a date — it only changes what counts as a
        conflict; an overlap that later grows past the days is one again."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        days = to_int(body.get('overlap_days'), 'Days', 0, 365)
        note = clean_text(body.get('note'), CAPS['activity'], 'Reason', line=True) if days else ''
        if days and not note:
            raise Refuse(400, 'Write why this overlap is satisfactory.')
        t = live_task(db, pid, tid, code=404)
        x = live_task(db, pid, did, code=404)
        cur = db.execute('SELECT overlap_days, overlap_note FROM pm_task_deps '
                         'WHERE task_id = %s AND depends_on_id = %s', (tid, did)).fetchone()
        if not cur:
            raise Refuse(404, _NOT_FOUND)
        if cur['overlap_days'] == days and (cur['overlap_note'] or '') == note:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'new_conflicts': [],
                            'tasks': _tasks_out(db, pid, [tid])})
        before = _conflicts(*_sched(db, pid))
        if days:
            db.execute('UPDATE pm_task_deps SET overlap_days = %s, overlap_note = %s, overlap_by = %s, '
                       'overlap_name = %s, overlap_at = CURRENT_TIMESTAMP '
                       'WHERE task_id = %s AND depends_on_id = %s', (days, note, uid, c.name, tid, did))
        else:
            db.execute("UPDATE pm_task_deps SET overlap_days = 0, overlap_note = '', overlap_by = NULL, "
                       "overlap_name = '', overlap_at = NULL WHERE task_id = %s AND depends_on_id = %s",
                       (tid, did))
        rev = touch(db, pid)
        if days:
            detail = (f"accepted {_quote(t['title'])} overlapping {_quote(x['title'])} by up to "
                      f"{days} day{'' if days == 1 else 's'}: {note}")
        else:
            detail = f"took back the accepted overlap of {_quote(t['title'])} with {_quote(x['title'])}"
        activity(db, c, 'updated', 'task', tid, detail)
        resp = write_response(db, c, before, [tid], rev)
        db.commit()
        syslog('PM_TASK_OVERLAP', pid, task_id=tid, depends_on=did, days=days)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/task-groups', methods=['PUT'], endpoint='pm_task_group_color')
    @wrap
    def pm_task_group_color(db, uid, pid):
        """Override one task group's Timeline colour (or '' to take the
        override away and let the palette decide again). A pm_task_groups
        row exists ONLY while there is an opinion, so a clear deletes it.
        A colour may only be set on a group a live task is actually in —
        otherwise the table would collect whatever names were posted."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        name = clean_text(body.get('name'), CAPS['short'], 'Group', line=True)
        if not name:
            raise Refuse(400, 'Type a name for the group.')
        color = valid_color(body.get('color'), 'Colour')
        cur = db.execute('SELECT color FROM pm_task_groups WHERE project_id = %s AND name = %s',
                         (pid, name)).fetchone()
        if (cur['color'] if cur else '') == color:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'group_colors': _group_colors(db, pid)})
        if color:
            if not db.execute('SELECT 1 FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL '
                              'AND group_name = %s LIMIT 1', (pid, name)).fetchone():
                raise Refuse(400, 'That group is not on this project.')
            db.execute('INSERT INTO pm_task_groups (project_id, name, color, created_by) '
                       'VALUES (%s, %s, %s, %s) ON CONFLICT (project_id, name) '
                       'DO UPDATE SET color = EXCLUDED.color', (pid, name, color, uid))
        else:
            db.execute('DELETE FROM pm_task_groups WHERE project_id = %s AND name = %s', (pid, name))
        rev = touch(db, pid)
        activity(db, c, 'updated', 'task_group', None,
                 f'changed the colour of the group {_quote(name)}' if color
                 else f'put the group {_quote(name)} back on its automatic colour')
        db.commit()
        syslog('PM_TASK_GROUP_COLOR', pid)
        return jsonify({'success': True, 'rev': rev, 'group_colors': _group_colors(db, pid)})

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>', methods=['DELETE'], endpoint='pm_task_delete')
    @wrap
    def pm_task_delete(db, uid, pid, tid):
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_task(db, pid, tid, code=404)
        before = _conflicts(*_sched(db, pid))
        db.execute('UPDATE pm_tasks SET deleted_at = CURRENT_TIMESTAMP, deleted_by = %s, deleted_name = %s '
                   'WHERE id = %s AND project_id = %s', (uid, c.name, tid, pid))
        rev = touch(db, pid)
        activity(db, c, 'deleted', 'task', tid, f"deleted task {_quote(cur['title'])}")
        _withdraw_task(db, pid, tid, comments=True)
        for u in task_assignees(db, pid, tid):
            _assign_notice(db, pid, u)                   # recount: the task left it
        resp = write_response(db, c, before, [], rev, deleted=tid)
        db.commit()
        syslog('PM_TASK_DELETE', pid, task_id=tid)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/restore', methods=['POST'], endpoint='pm_task_restore')
    @wrap
    def pm_task_restore(db, uid, pid, tid):
        c = ctx(db, pid, 'edit', lock=True)
        cur = db.execute('SELECT id, title, assignee_id FROM pm_tasks WHERE id = %s AND project_id = %s '
                         'AND deleted_at IS NOT NULL', (_url_id(tid), pid)).fetchone()
        if not cur:
            raise Refuse(404, _NOT_FOUND)
        if _live_task_count(db, pid) >= LIMITS['tasks']:
            raise Refuse(400, f"This project has the maximum of {LIMITS['tasks']} tasks.")
        before = _conflicts(*_sched(db, pid))
        db.execute("UPDATE pm_tasks SET deleted_at = NULL, deleted_by = NULL, deleted_name = '' "
                   'WHERE id = %s AND project_id = %s', (tid, pid))
        rev = touch(db, pid)
        activity(db, c, 'restored', 'task', tid, f"restored task {_quote(cur['title'])}")
        for u in task_assignees(db, pid, tid):
            _assign_notice(db, pid, u)                   # recount: back in it, if still unseen
        resp = write_response(db, c, before, [tid], rev)
        db.commit()
        syslog('PM_TASK_RESTORE', pid, task_id=tid)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/tasks/deleted', methods=['GET'], endpoint='pm_tasks_deleted')
    @wrap
    def pm_tasks_deleted(db, uid, pid):
        ctx(db, pid, 'edit')
        rows = db.execute(
            """SELECT id, title, deleted_at::timestamptz AS at, deleted_name FROM pm_tasks
                WHERE project_id = %s AND deleted_at IS NOT NULL
                ORDER BY deleted_at DESC, id DESC LIMIT 50""", (pid,)).fetchall()
        return jsonify({'tasks': [{'id': r['id'], 'title': r['title'], 'deleted_at': ts(r['at']),
                                   'deleted_by': r['deleted_name'] or ''} for r in rows]})

    @app.route('/api/projects/<int:pid>/tasks/reorder', methods=['POST'], endpoint='pm_tasks_reorder')
    @wrap
    def pm_tasks_reorder(db, uid, pid):
        """`ids` (live tasks of this project, no duplicates) keep the SET of
        sort_order values they already hold, handed out in the order given —
        so reordering one group or one board column from a stale tab can
        never undo what someone did to the rest. When those values tie the
        whole project is first renumbered 10, 20, 30… in its current order."""
        c = ctx(db, pid, 'edit', lock=True)
        raw = _body().get('ids')
        if not isinstance(raw, list) or not raw or len(raw) > LIMITS['tasks']:
            raise Refuse(400, 'Bad request.')
        ids = [to_int(v, 'Task') for v in raw]
        if len(set(ids)) != len(ids):
            raise Refuse(400, 'Bad request.')
        live = db.execute('SELECT id, sort_order FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL '
                          'ORDER BY sort_order, id', (pid,)).fetchall()
        cur = {r['id']: r['sort_order'] or 0 for r in live}
        if any(i not in cur for i in ids):
            raise Refuse(400, 'That task is not on this project.')
        new = dict(cur)
        if len({cur[i] for i in ids}) != len(ids):
            new = {r['id']: (n + 1) * 10 for n, r in enumerate(live)}
        for i, slot in zip(ids, sorted(new[i] for i in ids)):
            new[i] = slot
        moved = sorted(i for i in new if new[i] != cur[i])
        if not moved:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'tasks': []})
        # sort_order only: never updated_at / updated_by (a reorder is not an
        # edit of the task — open dialogs must not say "updated by …").
        db.execute(
            """UPDATE pm_tasks t SET sort_order = v.so
                 FROM unnest(%s::int[], %s::int[]) AS v(id, so)
                WHERE t.id = v.id AND t.project_id = %s""",
            (moved, [new[i] for i in moved], pid))
        rev = touch(db, pid)
        quiet = db.execute(
            "SELECT 1 FROM pm_activity WHERE project_id = %s AND user_id = %s AND verb = 'reordered' "
            "AND created_at > NOW() - INTERVAL '10 minutes' LIMIT 1", (pid, uid)).fetchone()
        if not quiet:               # dragging cards is many saves: one history line
            activity(db, c, 'reordered', 'project', pid, 'reordered tasks')
        db.commit()
        if not quiet:
            syslog('PM_TASK_REORDER', pid, count=len(moved))
        return jsonify({'success': True, 'rev': rev, 'tasks': _tasks_out(db, pid, moved)})

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/shift-preview', methods=['POST'],
               endpoint='pm_task_shift_preview')
    @wrap
    def pm_task_shift_preview(db, uid, pid, tid):
        """What `shift` would do — a read (POST only so it is never
        prefetched or cached). Nothing moves without the explicit shift."""
        ctx(db, pid, 'edit')
        live_task(db, pid, tid, code=404)
        moves = _shift_plan(*_sched(db, pid), tid)
        return jsonify({'moves': moves, 'token': _shift_token(moves)})

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/shift', methods=['POST'], endpoint='pm_task_shift')
    @wrap
    def pm_task_shift(db, uid, pid, tid):
        """Apply the previewed moves — only if a plan recomputed under the
        lock is identical to the one the person looked at (the token)."""
        c = ctx(db, pid, 'edit', lock=True)
        token = _body().get('token')
        live_task(db, pid, tid, code=404)
        tasks, deps = _sched(db, pid)
        moves = _shift_plan(tasks, deps, tid)
        if not isinstance(token, str) or token != _shift_token(moves):
            raise Refuse(409, 'Dates changed after the preview. Examine the preview again.')
        if not moves:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'tasks': [],
                            'new_conflicts': [], 'moved': 0})
        before = _conflicts(tasks, deps)
        for m in moves:
            # The span slides whole, so a milestone inside it slides with it
            # (NULL + n is NULL — a task without one is untouched).
            days = (date.fromisoformat(m['new_start'] or m['new_due'])
                    - date.fromisoformat(m['old_start'] or m['old_due'])).days
            db.execute(
                'UPDATE pm_tasks SET start_date = %s, due_date = %s, '
                'milestone_date = milestone_date + %s, updated_at = CURRENT_TIMESTAMP, '
                'updated_by = %s, updated_name = %s WHERE id = %s AND project_id = %s',
                (m['new_start'], m['new_due'], days, uid, c.name, m['id'], pid))
        rev = touch(db, pid)
        n = len(moves)
        activity(db, c, 'shifted', 'task', tid, f"moved {n} task{'' if n == 1 else 's'} later")
        for m in moves:
            if m['new_due'] != m['old_due']:
                # Re-dated (same rule as a task save): notices about the old
                # date are no longer true.
                _withdraw_task(db, pid, m['id'], kinds=('due', 'overdue'))
            who = tasks[m['id']]['assignees']
            if who:
                notify(db, pid, list(who), 'shift', _link(pid, 'tasks', task=m['id']),
                       f"t:{m['id']}:shift", actor_id=uid, subject=m['title'])
        resp = write_response(db, c, before, [m['id'] for m in moves], rev, moved=n)
        db.commit()
        syslog('PM_TASK_SHIFT', pid, task_id=tid, count=n)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/to-show', methods=['POST'], endpoint='pm_task_to_show')
    @wrap
    def pm_task_to_show(db, uid, pid, tid):
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_task(db, pid, tid, code=404)
        if cur['show_id']:
            raise Refuse(409, 'This task has a show at this time.')
        linked = db.execute('SELECT COUNT(*) AS n FROM pm_shows WHERE project_id = %s',
                            (pid,)).fetchone()['n']
        if linked >= LIMITS['shows']:
            raise Refuse(400, f"A project can have a maximum of {LIMITS['shows']} linked shows.")
        body = _body()
        fields = _new_show_fields(body)
        tentative = to_flag(body.get('tentative', 0), 'Tentative')
        before = _conflicts(*_sched(db, pid))
        sid, name = _create_show(db, c, fields, tentative)
        db.execute('UPDATE pm_tasks SET show_id = %s, updated_at = CURRENT_TIMESTAMP, updated_by = %s, '
                   'updated_name = %s WHERE id = %s AND project_id = %s', (sid, uid, c.name, tid, pid))
        rev = touch(db, pid)
        activity(db, c, 'created', 'show', sid,
                 f"made the {'tentative ' if tentative else ''}show {_quote(name)} from {_quote(cur['title'])}")
        resp = write_response(db, c, before, [tid], rev, show_id=sid)
        db.commit()
        _show_created_log(sid, name, tentative)
        syslog('PM_TASK_TO_SHOW', pid, task_id=tid, show_id=sid)
        return jsonify(resp)


def _routes_comments(app):

    _COLS = (f"c.id, c.task_id, c.file_id, c.user_id, c.body, c.created_at::timestamptz AS at, "
             f"c.edited_at::timestamptz AS edited_at, COALESCE({_NAME_SQL}, NULLIF(c.author_name, ''), "
             f"'Former user') AS author")

    # The feed's page size. Each half is over-fetched by one row, so a
    # merged list longer than a page is the whole "is there more" test.
    _FEED_PAGE = 200

    def out(r, c, owner):
        mine = r['user_id'] is not None and r['user_id'] == c['uid']
        alive = not c['readonly'] and not c['archived']
        return {'id': r['id'], 'task_id': r['task_id'], 'file_id': r['file_id'],
                'user_id': r['user_id'],
                'author': r['author'], 'body': r['body'], 'at': ts(r['at']),
                'edited_at': ts(r['edited_at']), 'mine': mine,
                'can_edit': mine and c['can_comment'],
                'can_delete': alive and (mine or owner)}

    def one(db, c, cid):
        r = db.execute(
            f'SELECT {_COLS} FROM pm_comments c LEFT JOIN users u ON u.id = c.user_id '
            'WHERE c.id = %s AND c.project_id = %s AND c.deleted_at IS NULL', (cid, c['pid'])).fetchone()
        return out(r, c, c['role'] == 'owner')

    def comment_row(db, c, cid):
        """A live comment of this project whose SUBJECT this reader can
        still reach — a task comment only while its task is live, a file
        comment only while the file is one they may see — or 404. The file
        half is not politeness: without it, editing or deleting a comment
        would answer differently for a budget-only file than for an id that
        was never used, and that tells a member below budget visibility the
        file exists. Archiving a file does NOT hide its comments; only a
        purge removes them (it removes the rows outright)."""
        r = db.execute(
            f"""SELECT c.*, t.title AS task_title, cf.title AS file_title,
                       cf.budget_only AS file_budget_only
                  FROM pm_comments c
                  LEFT JOIN pm_tasks t ON t.id = c.task_id AND t.project_id = c.project_id
                  LEFT JOIN pm_files cf ON cf.id = c.file_id AND cf.project_id = c.project_id
                 WHERE c.id = %s AND c.project_id = %s AND c.deleted_at IS NULL
                   AND {_comment_visible_sql(c)}""", (_url_id(cid), c['pid'])).fetchone()
        if not r:
            raise Refuse(404, _NOT_FOUND)
        return r

    def link_for(pid, tid, fid, cid):
        if tid:
            return _link(pid, 'tasks', task=tid, comment=cid)
        if fid:
            return _link(pid, 'files', file=fid, comment=cid)
        return _link(pid, 'discussion', comment=cid)

    def feed_cut(src, cur):
        """One side's half of "strictly before the cursor" (`src` is also
        that side's table alias: 'c' / 'a'). The merged order is
        (created_at, source, id) DESCENDING and `source` is a constant
        inside each query, so the three-way comparison collapses to one of
        three forms: same source → compare (created_at, id); otherwise the
        source alone decides every tie, and 'a' < 'c', so at an identical
        timestamp the activity side still has rows to give after a comment
        cursor and the comment side has none after an activity one."""
        if cur is None:
            return '', []
        cts, csrc, cid = cur
        if src == csrc:
            return f' AND ({src}.created_at, {src}.id) < (%s, %s)', [cts, cid]
        if src < csrc:
            return f' AND {src}.created_at <= %s', [cts]
        return f' AND {src}.created_at < %s', [cts]

    def feed_cursor(src, row):
        """What `?before=` takes: the row's own DB-clock timestamp, its
        source and its id. The displayed `at` can NOT be used — ts() prints
        whole seconds and PostgreSQL keeps microseconds, so a cursor built
        from it would re-deliver (or skip) everything inside its second."""
        return f"{row['raw_at'].isoformat()},{src},{row['id']}"

    def feed_before(raw):
        """Parse `?before=<iso ts>,<source>,<id>` → (datetime, 'a'|'c', id)."""
        if raw in (None, ''):
            return None
        bits = raw.split(',') if len(raw) <= 64 else []
        if len(bits) != 3 or bits[1] not in ('a', 'c'):
            raise Refuse(400, 'Before is not valid.')
        try:
            when = datetime.fromisoformat(bits[0])
        except ValueError:
            raise Refuse(400, 'Before is not valid.')
        if when.tzinfo is not None:
            raise Refuse(400, 'Before is not valid.')
        return when, bits[1], to_int(bits[2], 'Before')

    def feed_subjects(db, c, rows):
        """{(type, id): title} for the tasks and files a page of the feed
        points at — two lookups for the whole page, both filtered: a title
        is project TEXT, and a file's is budget content unless this reader
        may see it. An id that does not come back has no subject and gets
        no link, so the page says nothing about it."""
        tids = {r['tid'] for r in rows if r['tid']}
        fids = {r['fid'] for r in rows if r['fid']}
        found = {}
        if tids:
            for r in db.execute('SELECT id, title FROM pm_tasks WHERE project_id = %s '
                                'AND deleted_at IS NULL AND id = ANY(%s::int[])',
                                (c['pid'], sorted(tids))).fetchall():
                found[('task', r['id'])] = r['title'] or ''
        if fids:
            for r in db.execute(
                    f'SELECT f.id, f.title FROM pm_files f WHERE f.project_id = %s '
                    f'AND f.id = ANY(%s::int[]) AND {can_see_file_sql(c)}',
                    (c['pid'], sorted(fids))).fetchall():
                found[('file', r['id'])] = r['title'] or ''
        return found

    # Which tab an activity row's entity opens, and the deep-link id it
    # carries there. An entity not listed (or one with no entity_id) links
    # to the project and nothing else.
    _FEED_TABS = {'task': ('tasks', 'task'), 'file': ('files', 'file'),
                  'marker': ('timeline', 'marker'), 'note': ('notes', 'note'),
                  'contact': ('contacts', 'contact'), 'budget_line': ('budget', 'line'),
                  'discussion': ('discussion', 'comment'),
                  'crew': ('crew', 'line'), 'crew_bucket': ('crew', 'bucket'),
                  'meeting': ('meetings', 'meeting')}

    def feed_items(db, c, cur, with_activity=True):
        """One page of the project-wide stream: pm_comments and pm_activity
        interleaved, newest first. They are separate tables with their own
        id sequences, so neither id is a cursor for the pair — the order is
        (created_at, source, id) and both sides are over-fetched and merged
        here. Comments on a file this reader may not see are left out in
        SQL, and so are the activity rows of such a file. with_activity=False
        (the Discussion tab's chat-only view, 3.67.0) leaves the activity
        side out entirely — the cursor still works: it only ever names a
        comment then."""
        pid, owner = c['pid'], c['role'] == 'owner'
        c_cut, c_args = feed_cut('c', cur)
        items = [dict(out(r, c, owner), kind='comment', src='c', raw_at=r['raw_at'],
                      tid=r['task_id'], fid=r['file_id'])
                 for r in db.execute(
                     f"""SELECT {_COLS}, c.created_at AS raw_at
                           FROM pm_comments c LEFT JOIN users u ON u.id = c.user_id
                          WHERE c.project_id = %s AND c.deleted_at IS NULL
                            AND {_comment_visible_sql(c)}{c_cut}
                          ORDER BY c.created_at DESC, c.id DESC LIMIT %s""",
                     [pid] + c_args + [_FEED_PAGE + 1]).fetchall()]
        a_cut, a_args = feed_cut('a', cur)
        vis_sql, vis_args = _activity_visible_sql(c)
        for r in ([] if not with_activity else db.execute(
                f"""SELECT a.id, a.actor_name, a.verb, a.entity, a.entity_id, a.detail,
                           a.created_at AS raw_at, a.created_at::timestamptz AS at
                      FROM pm_activity a
                     WHERE a.project_id = %s{vis_sql}{a_cut}
                     ORDER BY a.created_at DESC, a.id DESC LIMIT %s""",
                [pid] + vis_args + a_args + [_FEED_PAGE + 1]).fetchall()):
            ent, eid = r['entity'], r['entity_id']
            items.append({'kind': 'activity', 'src': 'a', 'id': r['id'], 'raw_at': r['raw_at'],
                          'actor': r['actor_name'] or 'Former user', 'verb': r['verb'],
                          'entity': ent, 'entity_id': eid, 'detail': r['detail'] or '',
                          'at': ts(r['at']),
                          'tid': eid if ent == 'task' else None,
                          'fid': eid if ent == 'file' else None})
        items.sort(key=lambda i: (i['raw_at'], i['src'], i['id']), reverse=True)
        # Either side truncating means its 201st row exists, which can only
        # make the merged list longer than a page: one test covers both.
        more = len(items) > _FEED_PAGE
        items = items[:_FEED_PAGE]
        found = feed_subjects(db, c, items)
        for i in items:
            src, tid, fid = i.pop('src'), i.pop('tid'), i.pop('fid')
            mine = {'comment': i['id']} if src == 'c' else {}
            if ('task', tid) in found:
                i['subject'] = {'type': 'task', 'id': tid, 'title': found[('task', tid)]}
                i['link'] = _link(pid, 'tasks', task=tid, **mine)
            elif ('file', fid) in found:
                i['subject'] = {'type': 'file', 'id': fid, 'title': found[('file', fid)]}
                i['link'] = _link(pid, 'files', file=fid, **mine)
            else:
                i['subject'] = {'type': 'project', 'id': pid, 'title': ''}
                tab = _FEED_TABS.get(i.get('entity') or '')
                if src == 'c':
                    i['link'] = _link(pid, 'discussion', comment=i['id'])
                elif tab and i['entity_id'] is not None:
                    i['link'] = _link(pid, tab[0], **{tab[1]: i['entity_id']})
                elif i.get('entity') == 'budget_limit':
                    # A limit (overall / category budget, 3.76.0) has no
                    # deep-link id of its own: open the Budget tab.
                    i['link'] = _link(pid, 'budget')
                else:
                    i['link'] = _link(pid)
            i['cursor'] = feed_cursor(src, i)
            del i['raw_at']
        return items, more

    @app.route('/api/projects/<int:pid>/comments', methods=['GET'], endpoint='pm_comments')
    @wrap
    def pm_comments(db, uid, pid):
        """One thread (`?task_id=` / `?file_id=`, neither = the project's own
        posts) or, with `?feed=1`, the project-wide stream of comments and
        activity together. A thread pages on `?before=<comment id>`; the
        feed pages on the composite `?before=` each of its items carries as
        `cursor`."""
        c = ctx(db, pid)
        if request.args.get('feed') == '1':
            items, more = feed_items(db, c, feed_before(request.args.get('before')),
                                     with_activity=request.args.get('activity') != '0')
            return jsonify({'items': items, 'has_more': more, 'feed': True})
        tid, fid = request.args.get('task_id'), request.args.get('file_id')
        if tid not in (None, '') and fid not in (None, ''):
            raise Refuse(400, 'Get one subject at a time.')
        before = request.args.get('before')
        sql = (f'SELECT {_COLS} FROM pm_comments c LEFT JOIN users u ON u.id = c.user_id '
               'WHERE c.project_id = %s AND c.deleted_at IS NULL')
        args = [pid]
        if tid not in (None, ''):
            t = live_task(db, pid, to_int(tid, 'Task'), code=404)
            sql += ' AND c.task_id = %s'
            args.append(t['id'])
        elif fid not in (None, ''):
            # An archived file keeps its thread; a budget-only one is a 404
            # for a member below budget visibility, as the file itself is.
            f = live_file(db, c, to_int(fid, 'File'), code=404, archived_ok=True)
            sql += ' AND c.file_id = %s'
            args.append(f['id'])
        else:
            sql += ' AND c.task_id IS NULL AND c.file_id IS NULL'
        if before not in (None, ''):
            sql += ' AND c.id < %s'
            args.append(to_int(before, 'Before'))
        rows = db.execute(sql + ' ORDER BY c.id DESC LIMIT 201', args).fetchall()
        owner = c.role == 'owner'
        return jsonify({'comments': [out(r, c, owner) for r in reversed(rows[:200])],
                        'has_more': len(rows) > 200})

    @app.route('/api/projects/<int:pid>/comments', methods=['POST'], endpoint='pm_comment_create')
    @wrap
    def pm_comment_create(db, uid, pid):
        c = ctx(db, pid, 'comment', lock=True)
        body = _body()
        text = clean_text(body.get('body'), CAPS['comment'], 'Comment')
        if not text:
            raise Refuse(400, 'Write a comment first.')
        if body.get('task_id') is not None and body.get('file_id') is not None:
            raise Refuse(400, 'A comment is for one item only.')
        task = live_task(db, pid, body.get('task_id'))
        # Only a LIVE file takes new comments; an archived one keeps the
        # ones it has (its drawer is read-only history).
        f = live_file(db, c, body.get('file_id'))
        tid, fid = (task['id'] if task else None), (f['id'] if f else None)
        cid = db.execute(
            'INSERT INTO pm_comments (project_id, task_id, file_id, user_id, author_name, body) '
            'VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, tid, fid, uid, c.name, text)).fetchone()['id']
        rev = touch(db, pid)
        if task:
            activity(db, c, 'commented', 'task', tid, f"commented on {_quote(task['title'])}")
        elif f:
            # A budget-only file's history is budget history, and its rows
            # carry no id (projects_docs_module's _file_activity rule): the
            # entity hides the row from members below budget visibility and
            # a file id under `budget_source` would point at a source.
            _file_comment_activity(db, c, f, 'commented',
                                   f"commented on the file {_quote(f['title'])}" if f['title']
                                   else 'commented on a file')
        else:
            activity(db, c, 'commented', 'discussion', cid, 'posted in the discussion')
        # @mentions: only members with access can be told (notify filters).
        who = set(_d['mention_user_ids'](db, text)) - {uid}
        notify(db, pid, who, 'mention', link_for(pid, tid, fid, cid), f'c:{cid}', actor_id=uid,
               subject=(task['title'] if task else f['title'] if f else ''),
               budget_only=bool(f and f['budget_only']))
        resp = {'success': True, 'rev': rev, 'comment': one(db, c, cid)}
        db.commit()
        syslog('PM_COMMENT_CREATE', pid, comment_id=cid,
               **({'task_id': tid} if tid else {}), **({'file_id': fid} if fid else {}))
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/comments/<int:cid>', methods=['PUT'], endpoint='pm_comment_update')
    @wrap
    def pm_comment_update(db, uid, pid, cid):
        c = ctx(db, pid, 'comment', lock=True)
        cur = comment_row(db, c, cid)
        if cur['user_id'] != uid:
            raise Refuse(403, 'Only its author can edit a comment.')
        text = clean_text(_body().get('body'), CAPS['comment'], 'Comment')
        if not text:
            raise Refuse(400, 'Write a comment first.')
        if text == cur['body']:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'comment': one(db, c, cid)})
        db.execute('UPDATE pm_comments SET body = %s, edited_at = CURRENT_TIMESTAMP '
                   'WHERE id = %s AND project_id = %s', (text, cid, pid))
        rev = touch(db, pid)
        now = set(_d['mention_user_ids'](db, text))
        # Tell only people NEWLY mentioned; withdraw the unread, un-emailed
        # notice of anyone the edit no longer mentions.
        db.execute("DELETE FROM notifications WHERE kind = 'project' AND field_key = %s "
                   'AND read_at IS NULL AND emailed_at IS NULL AND NOT (user_id = ANY(%s::int[]))',
                   (f'pm:{pid}:c:{cid}', sorted(now)))
        fresh = now - set(_d['mention_user_ids'](db, cur['body'])) - {uid}
        notify(db, pid, fresh, 'mention', link_for(pid, cur['task_id'], cur['file_id'], cid),
               f'c:{cid}', actor_id=uid, subject=cur['task_title'] or cur['file_title'] or '',
               budget_only=bool(cur['file_id'] and db.execute(
                   'SELECT budget_only FROM pm_files WHERE id = %s AND project_id = %s',
                   (cur['file_id'], pid)).fetchone()['budget_only']))
        resp = {'success': True, 'rev': rev, 'comment': one(db, c, cid)}
        db.commit()
        syslog('PM_COMMENT_EDIT', pid, comment_id=cid)
        return jsonify(resp)

    @app.route('/api/projects/<int:pid>/comments/<int:cid>', methods=['DELETE'], endpoint='pm_comment_delete')
    @wrap
    def pm_comment_delete(db, uid, pid, cid):
        """Soft delete — by its author or the project owner."""
        c = ctx(db, pid, 'view', lock=True)
        cur = comment_row(db, c, cid)
        if c.archived:
            raise Refuse(403, _ARCHIVED)
        if c.readonly:
            raise Refuse(403, _VIEW_ONLY)
        if cur['user_id'] != uid and c.role != 'owner':
            raise Refuse(403, 'Only its author or the project owner can delete a comment.')
        db.execute('UPDATE pm_comments SET deleted_at = CURRENT_TIMESTAMP, deleted_by = %s '
                   'WHERE id = %s AND project_id = %s', (uid, cid, pid))
        db.execute("DELETE FROM notifications WHERE kind = 'project' AND field_key = %s "
                   'AND read_at IS NULL AND emailed_at IS NULL', (f'pm:{pid}:c:{cid}',))
        rev = touch(db, pid)
        if cur['task_id']:
            activity(db, c, 'uncommented', 'task', cur['task_id'],
                     f"deleted a comment on {_quote(cur['task_title'])}")
        elif cur['file_id']:
            _file_comment_activity(
                db, c, {'id': cur['file_id'], 'budget_only': cur['file_budget_only']}, 'uncommented',
                f"deleted a comment on the file {_quote(cur['file_title'])}" if cur['file_title']
                else 'deleted a comment on a file')
        else:
            activity(db, c, 'uncommented', 'discussion', cid, 'deleted a discussion post')
        db.commit()
        syslog('PM_COMMENT_DELETE', pid, comment_id=cid)
        return jsonify({'success': True, 'rev': rev, 'deleted': cid})

    @app.route('/api/projects/<int:pid>/activity', methods=['GET'], endpoint='pm_activity')
    @wrap
    def pm_activity(db, uid, pid):
        c = ctx(db, pid)
        entity = request.args.get('entity') or None
        if entity is not None and not _ENTITY_RE.match(entity):
            raise Refuse(400, 'Bad request.')
        if entity in BUDGET_ENTITIES and not c.can_budget:
            raise Refuse(404, _NOT_FOUND)
        eid, before = request.args.get('entity_id'), request.args.get('before')
        eid = to_int(eid, 'Entity') if eid not in (None, '') else None
        before = to_int(before, 'Before') if before not in (None, '') else None
        rows = _activity_rows(db, c, 51, entity, eid, before)
        return jsonify({'items': rows[:50], 'has_more': len(rows) > 50})


def _routes_shows(app):

    @app.route('/api/projects/<int:pid>/show-search', methods=['POST'], endpoint='pm_show_search')
    @wrap
    def pm_show_search(db, uid, pid):
        """Shows the caller may open that aren't linked yet; active first,
        then nearest to today. '' lists the nearest ones."""
        ctx(db, pid, 'edit')
        q = clean_text(_body().get('q'), CAPS['q'], 'Search', line=True)
        like = _like(q)
        rows = db.execute(
            """SELECT s.id, s.name, s.show_date, s.venue, s.show_mode, s.status,
                      COALESCE(s.is_test, 0) AS is_test
                 FROM shows s
                WHERE NOT EXISTS (SELECT 1 FROM pm_shows l
                                   WHERE l.project_id = %s AND l.show_id = s.id)
                  AND (COALESCE(s.is_tentative, 0) = 0
                       OR s.tentative_project_id = %s
                       OR (s.tentative_project_id IS NULL AND s.tentative_owner_id = %s))
                  AND (s.name ILIKE %s OR COALESCE(s.venue, '') ILIKE %s)
                ORDER BY (COALESCE(s.status, 'active') <> 'active'), (s.show_date IS NULL),
                         ABS(s.show_date - %s), s.id DESC LIMIT 60""",
            (pid, pid, uid, like, like, date.today())).fetchall()
        can = _d['can_access_show']
        return jsonify({'results': [{
            'id': r['id'], 'name': r['name'], 'date': iso(r['show_date']), 'venue': r['venue'] or '',
            'show_mode': r['show_mode'] or 'show', 'status': r['status'] or 'active',
            'is_test': bool(r['is_test'])} for r in rows if can(uid, r['id'])][:20]})

    @app.route('/api/projects/<int:pid>/shows', methods=['POST'], endpoint='pm_show_link')
    @wrap
    def pm_show_link(db, uid, pid):
        """Link existing shows ({show_ids: [...]}, or the single {show_id})
        or create a real one and link it ({new: {...}}). Several shows link in
        ONE transaction: each must exist and be one the caller may open
        (else the whole request is refused); shows someone else linked in the
        meantime are skipped and counted, and when every one of them is
        already linked the answer is a 409."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        linked_count = db.execute('SELECT COUNT(*) AS n FROM pm_shows WHERE project_id = %s',
                                  (pid,)).fetchone()['n']
        if body.get('new') is not None:
            if linked_count >= LIMITS['shows']:
                raise Refuse(400, f"A project can have a maximum of {LIMITS['shows']} linked shows.")
            tentative = to_flag((body['new'] or {}).get('tentative', 0) if isinstance(body['new'], dict) else 0,
                                'Tentative')
            # Optional (3.79.0): the schedule / advance task this show is for.
            task = None
            if body.get('task_id') not in (None, ''):
                task = live_task(db, pid, to_int(body.get('task_id'), 'Task'), code=400)
                if task['show_id']:
                    raise Refuse(409, 'That task has a show at this time.')
            sid, created = _create_show(db, c, _new_show_fields(body['new']), tentative)
            if task:
                db.execute('UPDATE pm_tasks SET show_id = %s, updated_at = CURRENT_TIMESTAMP, updated_by = %s, '
                           'updated_name = %s WHERE id = %s AND project_id = %s',
                           (sid, uid, c.name, task['id'], pid))
            rev = touch(db, pid)
            activity(db, c, 'linked', 'show', sid,
                     f"created and linked the {'tentative ' if tentative else ''}show {_quote(created)}"
                     + (f" for {_quote(task['title'])}" if task else ''))
            db.commit()
            _show_created_log(sid, created, tentative)
            syslog('PM_SHOW_LINK', pid, show_id=sid)
            return jsonify({'success': True, 'rev': rev, 'show_id': sid, 'show_ids': [sid], 'skipped': 0})
        raw = body.get('show_ids')
        if raw is None:
            raw = [body.get('show_id')]
        if not isinstance(raw, list) or not raw:
            raise Refuse(400, 'Select at least one show.')
        if len(raw) > LIMITS['link_shows']:
            raise Refuse(400, f"Link a maximum of {LIMITS['link_shows']} shows at one time.")
        ids = []
        for v in raw:
            sid = to_int(v, 'Show')
            if sid not in ids:
                ids.append(sid)
        srows = {r['id']: r for r in db.execute(
            'SELECT id, name, COALESCE(is_tentative, 0) AS is_tentative, tentative_project_id, '
            'tentative_owner_id FROM shows WHERE id = ANY(%s::int[])', (ids,)).fetchall()}
        names = {k: r['name'] for k, r in srows.items()}
        adopt = []
        for sid in ids:
            r = srows.get(sid)
            # A tentative (draft) show belongs to ONE project: its own, or —
            # when it has none — the caller's own draft, which this project
            # then adopts (its members can see it from now on).
            if r is not None and r['is_tentative'] and r['tentative_project_id'] != pid:
                if r['tentative_project_id'] is None and r['tentative_owner_id'] == uid:
                    adopt.append(sid)
                else:
                    r = None
            if r is None or not _d['can_access_show'](uid, sid):
                raise Refuse(400, "That show cannot be linked." if len(ids) == 1
                             else "One of those shows cannot be linked.")
        already = {r['show_id'] for r in db.execute(
            'SELECT show_id FROM pm_shows WHERE project_id = %s AND show_id = ANY(%s::int[])',
            (pid, ids)).fetchall()}
        todo = [sid for sid in ids if sid not in already]
        if not todo:
            raise Refuse(409, 'That show is linked at this time.' if len(ids) == 1
                         else 'Those shows are linked at this time.')
        if linked_count + len(todo) > LIMITS['shows']:
            raise Refuse(400, f"A project can have a maximum of {LIMITS['shows']} linked shows.")
        db.execute(
            'INSERT INTO pm_shows (project_id, show_id, linked_by) '
            'SELECT %s, x, %s FROM unnest(%s::int[]) AS x',
            (pid, uid, todo))
        adopt = [sid for sid in adopt if sid in todo]
        if adopt:
            db.execute('UPDATE shows SET tentative_project_id = %s WHERE id = ANY(%s::int[]) '
                       'AND is_tentative = 1 AND tentative_project_id IS NULL', (pid, adopt))
        rev = touch(db, pid)
        for sid in todo:
            activity(db, c, 'linked', 'show', sid, f"linked the show {_quote(names[sid])}")
        db.commit()
        syslog('PM_SHOW_LINK', pid, show_ids=todo)
        return jsonify({'success': True, 'rev': rev, 'show_id': todo[0], 'show_ids': todo,
                        'skipped': len(ids) - len(todo)})

    @app.route('/api/projects/<int:pid>/shows/<int:show_id>', methods=['DELETE'], endpoint='pm_show_unlink')
    @wrap
    def pm_show_unlink(db, uid, pid, show_id):
        """Unlink only: the link row goes and this project's tasks — and
        meetings / meeting series (3.75.0: a meeting may name only a linked
        show) — stop pointing at the show. The show itself is never touched."""
        c = ctx(db, pid, 'edit', lock=True)
        gone = db.execute('DELETE FROM pm_shows WHERE project_id = %s AND show_id = %s RETURNING id',
                          (pid, _url_id(show_id))).fetchone()
        if not gone:
            raise Refuse(404, _NOT_FOUND)
        tids = [r['id'] for r in db.execute(
            'UPDATE pm_tasks SET show_id = NULL, updated_at = CURRENT_TIMESTAMP, updated_by = %s, '
            'updated_name = %s WHERE project_id = %s AND show_id = %s RETURNING id',
            (uid, c.name, pid, show_id)).fetchall()]
        db.execute('UPDATE pm_meetings SET show_id = NULL, updated_at = CURRENT_TIMESTAMP, '
                   'updated_by = %s, updated_name = %s WHERE project_id = %s AND show_id = %s',
                   (uid, c.name, pid, show_id))
        db.execute('UPDATE pm_meeting_series SET show_id = NULL, updated_at = CURRENT_TIMESTAMP '
                   'WHERE project_id = %s AND show_id = %s', (pid, show_id))
        # A tentative show of this project goes back to being its owner's
        # private draft (the project's members no longer see it).
        db.execute('UPDATE shows SET tentative_project_id = NULL WHERE id = %s '
                   'AND tentative_project_id = %s', (show_id, pid))
        rev = touch(db, pid)
        s = db.execute('SELECT name FROM shows WHERE id = %s', (show_id,)).fetchone()
        activity(db, c, 'unlinked', 'show', show_id,
                 f"unlinked the show {_quote(s['name'])}" if s else 'unlinked a show')
        db.commit()
        syslog('PM_SHOW_UNLINK', pid, show_id=show_id)
        return jsonify({'success': True, 'rev': rev,
                        'tasks': _tasks_out(db, pid, [t for t in tids])})

    # ─── Show tasks (3.79.0): confirm a tentative show, the task's show,
    # followers. A show here must be LINKED to this project (pm_shows) and
    # one the caller may open; the app's own helpers do the show work.

    def _linked_show(db, pid, uid, sid, what='That show'):
        r = db.execute('SELECT s.id, s.name, COALESCE(s.is_tentative, 0) AS is_tentative, '
                       's.schedule_follows_show_id FROM pm_shows l JOIN shows s ON s.id = l.show_id '
                       'WHERE l.project_id = %s AND l.show_id = %s', (pid, sid)).fetchone()
        if not r or not _d['can_access_show'](uid, sid):
            raise Refuse(400, f"{what} is not linked to this project.")
        return r

    @app.route('/api/projects/<int:pid>/shows/<int:show_id>/confirm', methods=['POST'],
               endpoint='pm_show_confirm')
    @wrap
    def pm_show_confirm(db, uid, pid, show_id):
        """Confirm a tentative show linked to this project (editors): the
        app's own confirm (gear check / override, audit SHOW_CREATE)."""
        c = ctx(db, pid, 'edit', lock=True)
        s = _linked_show(db, pid, uid, _url_id(show_id))
        if not s['is_tentative']:
            raise Refuse(409, 'This show is confirmed at this time.')
        override = _body().get('override_availability') is True
        ok, payload, status = _d['confirm_show'](db, show_id, override)
        if not ok:
            db.rollback()
            return jsonify(dict(payload, error=payload.get('error') or 'Not confirmed.')), status
        rev = touch(db, pid)
        activity(db, c, 'confirmed', 'show', show_id, f"confirmed the show {_quote(s['name'])}")
        db.commit()
        back = _d['confirm_recheck'](show_id, payload)
        if back:
            # Put back to tentative by the app (gear race); the project's
            # rev moved above, so open pages refetch and see it.
            return jsonify(dict(back[0], rev=rev)), back[1]
        syslog('PM_SHOW_CONFIRM', pid, show_id=show_id)
        return jsonify({'success': True, 'rev': rev, 'show_id': show_id,
                        'override': bool(payload.get('override'))})

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/show', methods=['PUT'],
               endpoint='pm_task_set_show')
    @wrap
    def pm_task_set_show(db, uid, pid, tid):
        """Point a task at one of the project's linked shows ({show_id}), or
        at none ({show_id: null}). The show itself is never touched."""
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_task(db, pid, tid, code=404)
        raw = _body().get('show_id')
        sid = None if raw in (None, '') else to_int(raw, 'Show')
        s = _linked_show(db, pid, uid, sid) if sid is not None else None
        if (cur['show_id'] or None) == sid:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'tasks': _tasks_out(db, pid, [tid])})
        db.execute('UPDATE pm_tasks SET show_id = %s, updated_at = CURRENT_TIMESTAMP, updated_by = %s, '
                   'updated_name = %s WHERE id = %s AND project_id = %s', (sid, uid, c.name, tid, pid))
        rev = touch(db, pid)
        activity(db, c, 'updated', 'task', tid,
                 f"linked {_quote(cur['title'])} to the show {_quote(s['name'])}" if s
                 else f"unlinked the show from {_quote(cur['title'])}")
        db.commit()
        syslog('PM_TASK_SHOW', pid, task_id=tid, show_id=sid or 0)
        return jsonify({'success': True, 'rev': rev, 'tasks': _tasks_out(db, pid, [tid])})

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/followers', methods=['POST'],
               endpoint='pm_task_follower_add')
    @wrap
    def pm_task_follower_add(db, uid, pid, tid):
        """One schedule, several shows: {show_id, offset?} makes that linked
        show's schedule a shifted, read-only copy of the task's show
        (offset = days; default the gap between their first dates)."""
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_task(db, pid, tid, code=404)
        if cur['kind'] != 'schedule' or not cur['show_id']:
            raise Refuse(400, 'Only a schedule task with a show can have followers.')
        body = _body()
        # The task's show must still be one this project links (and this
        # person may open) — a stale task.show_id never becomes a primary.
        _linked_show(db, pid, uid, cur['show_id'])
        f = _linked_show(db, pid, uid, to_int(body.get('show_id'), 'Show'))
        offset = body.get('offset')
        if offset not in (None, ''):
            offset = to_int(offset, 'Gap (days)', lo=-3660, hi=3660)
        else:
            offset = None
        if f['schedule_follows_show_id'] == cur['show_id']:
            raise Refuse(409, 'That show follows this schedule at this time.')
        try:
            off = _d['set_schedule_follow'](db, f['id'], cur['show_id'], offset)
        except ValueError as e:
            raise Refuse(400, str(e))
        rev = touch(db, pid)
        activity(db, c, 'updated', 'task', tid,
                 f"made {_quote(f['name'])} follow the schedule of {_quote(cur['title'])} "
                 f"({off:+d} days)")
        db.commit()
        syslog('PM_SCHEDULE_FOLLOW', pid, task_id=tid, show_id=f['id'], offset=off)
        return jsonify({'success': True, 'rev': rev, 'offset': off})

    @app.route('/api/projects/<int:pid>/tasks/<int:tid>/followers/<int:show_id>', methods=['DELETE'],
               endpoint='pm_task_follower_detach')
    @wrap
    def pm_task_follower_detach(db, uid, pid, tid, show_id):
        """Detach a follower: its copy stays, it is its own schedule again."""
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_task(db, pid, tid, code=404)
        f = _linked_show(db, pid, uid, _url_id(show_id))
        if not cur['show_id'] or f['schedule_follows_show_id'] != cur['show_id']:
            raise Refuse(404, _NOT_FOUND)
        _d['clear_schedule_follow'](db, show_id)
        rev = touch(db, pid)
        activity(db, c, 'updated', 'task', tid, f"detached {_quote(f['name'])} from {_quote(cur['title'])}")
        db.commit()
        syslog('PM_SCHEDULE_DETACH', pid, task_id=tid, show_id=show_id)
        return jsonify({'success': True, 'rev': rev})


# ─── Timeline markers ────────────────────────────────────────────────────────
# A dated note on the Timeline ("Labor Day", "Building closed for
# fumigation"): one day, or an inclusive span (end_date). NOT a task — markers
# never enter dependencies, conflicts, shift plans, My Work, due / overdue
# alerts or task counts; nothing but this section and the state bundle /
# search / summary PDF reads pm_markers.

_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def _fmt_day(d):
    """'Sep 7, 2026' (English month names — never %b, it follows the locale)."""
    return f'{_MONTHS[d.month - 1]} {d.day}, {d.year}' if d else ''


def _marker_when(start, end):
    return _fmt_day(start) + (f' – {_fmt_day(end)}' if end and end != start else '')


def _markers_out(db, pid):
    """The project's markers by date (single days before spans that start
    the same day)."""
    return [{
        'id': r['id'], 'date': iso(r['marker_date']), 'end_date': iso(r['end_date']),
        'label': r['label'] or '', 'color': r['color'] or '', 'notes': r['notes'] or '',
    } for r in db.execute(
        'SELECT id, marker_date, end_date, label, color, notes FROM pm_markers '
        'WHERE project_id = %s ORDER BY marker_date, end_date NULLS FIRST, id', (pid,)).fetchall()]


def _marker_fields(body, cur=None):
    """Validated columns from a POST (cur None: label + date required) or a
    partial PUT (only the keys present). end_date == the start day is stored
    as NULL (one day); an end before the start is a 400."""
    out = {}
    if cur is None or 'label' in body:
        out['label'] = clean_text(body.get('label'), CAPS['title'], 'Label', required=True, line=True)
    if cur is None or 'date' in body:
        d = parse_date(body.get('date'), 'Date')
        if d is None:
            raise Refuse(400, 'Select a date for the marker.')
        out['marker_date'] = d
    if cur is None or 'end_date' in body:
        out['end_date'] = parse_date(body.get('end_date'), 'End date')
    if cur is None or 'color' in body:
        out['color'] = valid_color(body.get('color'))
    if cur is None or 'notes' in body:
        out['notes'] = clean_text(body.get('notes'), CAPS['long'], 'Notes')
    start = out.get('marker_date', cur['marker_date'] if cur else None)
    end = out.get('end_date', cur['end_date'] if cur else None)
    if end is not None and start is not None:
        if end < start:
            raise Refuse(400, 'The end date is before the start date.')
        if end == start:
            end = None
            out['end_date'] = None
    return out


def _routes_markers(app):

    def marker_row(db, pid, mid, lock=False):
        r = db.execute(
            'SELECT id, marker_date, end_date, label, color, notes FROM pm_markers '
            f"WHERE id = %s AND project_id = %s {'FOR UPDATE' if lock else ''}",
            (_url_id(mid), pid)).fetchone()
        if not r:
            raise Refuse(404, _NOT_FOUND)
        return r

    @app.route('/api/projects/<int:pid>/markers', methods=['POST'], endpoint='pm_marker_create')
    @wrap
    def pm_marker_create(db, uid, pid):
        c = ctx(db, pid, 'edit', lock=True)
        f = _marker_fields(_body())
        n = db.execute('SELECT COUNT(*) AS n FROM pm_markers WHERE project_id = %s', (pid,)).fetchone()['n']
        if n >= LIMITS['markers']:
            raise Refuse(400, f"A project can have a maximum of {LIMITS['markers']} markers.")
        mid = db.execute(
            'INSERT INTO pm_markers (project_id, marker_date, end_date, label, color, notes, '
            'created_by, updated_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, f['marker_date'], f['end_date'], f['label'], f['color'], f['notes'], uid, uid)
        ).fetchone()['id']
        rev = touch(db, pid)
        activity(db, c, 'created', 'marker', mid,
                 f"added the marker {_quote(f['label'])} ({_marker_when(f['marker_date'], f['end_date'])})")
        db.commit()
        syslog('PM_MARKER_CREATE', pid, marker_id=mid)
        return jsonify({'success': True, 'rev': rev, 'marker_id': mid, 'markers': _markers_out(db, pid)})

    @app.route('/api/projects/<int:pid>/markers/<int:mid>', methods=['PUT'], endpoint='pm_marker_update')
    @wrap
    def pm_marker_update(db, uid, pid, mid):
        c = ctx(db, pid, 'edit', lock=True)
        cur = marker_row(db, pid, mid, lock=True)
        f = _marker_fields(_body(), cur)
        changed = {k: v for k, v in f.items() if not _same(cur[k], v)}
        if not changed:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'markers': _markers_out(db, pid)})
        cols = sorted(changed)
        db.execute(
            'UPDATE pm_markers SET ' + ', '.join(f'{k} = %s' for k in cols) +
            ', updated_by = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s AND project_id = %s',
            tuple(changed[k] for k in cols) + (uid, mid, pid))
        rev = touch(db, pid)
        label = changed.get('label', cur['label'])
        activity(db, c, 'updated', 'marker', mid, f'updated the marker {_quote(label)}')
        db.commit()
        syslog('PM_MARKER_UPDATE', pid, marker_id=mid)
        return jsonify({'success': True, 'rev': rev, 'markers': _markers_out(db, pid)})

    @app.route('/api/projects/<int:pid>/markers/<int:mid>', methods=['DELETE'], endpoint='pm_marker_delete')
    @wrap
    def pm_marker_delete(db, uid, pid, mid):
        c = ctx(db, pid, 'edit', lock=True)
        gone = db.execute('DELETE FROM pm_markers WHERE id = %s AND project_id = %s RETURNING label',
                          (_url_id(mid), pid)).fetchone()
        if not gone:
            raise Refuse(404, _NOT_FOUND)
        rev = touch(db, pid)
        activity(db, c, 'deleted', 'marker', mid, f"deleted the marker {_quote(gone['label'])}")
        db.commit()
        syslog('PM_MARKER_DELETE', pid, marker_id=mid)
        return jsonify({'success': True, 'rev': rev, 'markers': _markers_out(db, pid)})


_CONTACT_FIELDS = (('name', 'title', 'Name', True), ('company', 'short', 'Company', True),
                   ('role', 'short', 'Role', True), ('email', 'email', 'Email', True),
                   ('phone', 'short', 'Phone', True), ('notes', 'long', 'Notes', False))


def _contacts_out(db, pid, cid=None):
    sql = ('SELECT id, name, company, role, email, phone, notes FROM pm_contacts '
           'WHERE project_id = %s AND deleted_at IS NULL')
    args = [pid]
    if cid is not None:
        sql += ' AND id = %s'
        args.append(cid)
    return [{'id': r['id'], 'name': r['name'], 'company': r['company'] or '', 'role': r['role'] or '',
             'email': r['email'] or '', 'phone': r['phone'] or '', 'notes': r['notes'] or ''}
            for r in db.execute(sql + ' ORDER BY LOWER(name), id', args).fetchall()]


def _routes_contacts(app):

    def fields(body, cur=None):
        out = {}
        for k, cap, label, line in _CONTACT_FIELDS:
            if k in body:
                out[k] = clean_text(body[k], CAPS[cap], label, line=line)
        if ('name' in out or cur is None) and not out.get('name'):
            raise Refuse(400, 'Give the contact a name.')
        return out

    @app.route('/api/projects/<int:pid>/contacts', methods=['GET'], endpoint='pm_contacts')
    @wrap
    def pm_contacts(db, uid, pid):
        ctx(db, pid)
        return jsonify({'contacts': _contacts_out(db, pid)})

    @app.route('/api/projects/<int:pid>/contacts', methods=['POST'], endpoint='pm_contact_create')
    @wrap
    def pm_contact_create(db, uid, pid):
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        f = fields(body)
        src = body.get('source_contact_id')
        if src is not None:
            # Remembered as a plain number (which entry of the app's contact
            # list this was copied from) — it must at least exist.
            src = to_int(src, 'Contact')
            if not db.execute('SELECT 1 FROM contacts WHERE id = %s', (src,)).fetchone():
                raise Refuse(400, 'Contact is not valid.')
        n = db.execute('SELECT COUNT(*) AS n FROM pm_contacts WHERE project_id = %s AND deleted_at IS NULL',
                       (pid,)).fetchone()['n']
        if n >= LIMITS['contacts']:
            raise Refuse(400, f"This project has the maximum of {LIMITS['contacts']} contacts.")
        cid = db.execute(
            'INSERT INTO pm_contacts (project_id, name, company, role, email, phone, notes, '
            'source_contact_id, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, f['name'], f.get('company', ''), f.get('role', ''), f.get('email', ''),
             f.get('phone', ''), f.get('notes', ''), src, uid)).fetchone()['id']
        rev = touch(db, pid)
        activity(db, c, 'created', 'contact', cid, f"added the contact {_quote(f['name'])}")
        db.commit()
        syslog('PM_CONTACT_CREATE', pid, contact_id=cid)
        return jsonify({'success': True, 'rev': rev, 'contact': _contacts_out(db, pid, cid)[0]})

    @app.route('/api/projects/<int:pid>/contacts/<int:cid>', methods=['PUT'], endpoint='pm_contact_update')
    @wrap
    def pm_contact_update(db, uid, pid, cid):
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_contact(db, pid, cid, code=404)
        f = {k: v for k, v in fields(_body(), cur).items() if (cur[k] or '') != v}
        if not f:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'contact': _contacts_out(db, pid, cid)[0]})
        sets = ', '.join(f'{k} = %s' for k in f)        # keys from _CONTACT_FIELDS
        db.execute(f'UPDATE pm_contacts SET {sets}, updated_at = CURRENT_TIMESTAMP '
                   'WHERE id = %s AND project_id = %s', (*f.values(), cid, pid))
        rev = touch(db, pid)
        activity(db, c, 'updated', 'contact', cid,
                 f"updated the contact {_quote(f.get('name', cur['name']))}")
        db.commit()
        syslog('PM_CONTACT_UPDATE', pid, contact_id=cid)
        return jsonify({'success': True, 'rev': rev, 'contact': _contacts_out(db, pid, cid)[0]})

    @app.route('/api/projects/<int:pid>/contacts/<int:cid>', methods=['DELETE'], endpoint='pm_contact_delete')
    @wrap
    def pm_contact_delete(db, uid, pid, cid):
        """Soft delete; this project's tasks and budget lines stop pointing
        at it (a deleted contact must not linger as a dangling reference)."""
        c = ctx(db, pid, 'edit', lock=True)
        cur = live_contact(db, pid, cid, code=404)
        db.execute('UPDATE pm_contacts SET deleted_at = CURRENT_TIMESTAMP WHERE id = %s AND project_id = %s',
                   (cid, pid))
        tids = [r['id'] for r in db.execute(
            'UPDATE pm_tasks SET contact_id = NULL, updated_at = CURRENT_TIMESTAMP, updated_by = %s, '
            'updated_name = %s WHERE project_id = %s AND contact_id = %s RETURNING id',
            (uid, c.name, pid, cid)).fetchall()]
        db.execute('UPDATE pm_budget_lines SET contact_id = NULL WHERE project_id = %s AND contact_id = %s',
                   (pid, cid))
        rev = touch(db, pid)
        activity(db, c, 'deleted', 'contact', cid, f"deleted the contact {_quote(cur['name'])}")
        db.commit()
        syslog('PM_CONTACT_DELETE', pid, contact_id=cid)
        return jsonify({'success': True, 'rev': rev, 'deleted': cid, 'tasks': _tasks_out(db, pid, tids)})

    @app.route('/api/projects/<int:pid>/contact-search', methods=['POST'], endpoint='pm_contact_search')
    @wrap
    def pm_contact_search(db, uid, pid):
        """The app's own contact list (visible to every signed-in user), to
        copy an entry into the project."""
        ctx(db, pid, 'edit')
        q = clean_text(_body().get('q'), CAPS['q'], 'Search', line=True)
        like = _like(q)
        rows = db.execute(
            """SELECT id, name, title, department, email, phone FROM contacts
                WHERE name ILIKE %s OR COALESCE(title, '') ILIKE %s OR COALESCE(department, '') ILIKE %s
                   OR COALESCE(email, '') ILIKE %s
                ORDER BY LOWER(name), id LIMIT 20""", (like, like, like, like)).fetchall()
        return jsonify({'results': [{
            'id': r['id'], 'name': r['name'], 'title': r['title'] or '',
            'department': r['department'] or '', 'email': r['email'] or '',
            'phone': r['phone'] or ''} for r in rows]})


def _routes_search(app):

    @app.route('/api/projects/<int:pid>/search', methods=['POST'], endpoint='pm_search')
    @wrap
    def pm_search(db, uid, pid):
        """Search inside ONE project the caller is a member of: LIVE rows
        only, budget rows only for someone who can see the budget, files
        only those the caller may see. The pattern is escaped and BOUND."""
        c = ctx(db, pid)
        q = clean_text(_body().get('q'), CAPS['q'], 'Search', line=True)
        if len(q) < 2:
            raise Refuse(400, 'Type a minimum of 2 characters.')
        like, out = _like(q), []
        span = 120 + len(q)

        def add(kind, rid, title, text, tab, cut=(False, False), **params):
            out.append({'type': kind, 'id': rid, 'title': title or '',
                        'snippet': _snippet(text, q, head=cut[0], tail=cut[1]) if text else '',
                        'tab': tab, 'params': params})

        def cut_of(r):
            # (cut before, cut after) of a PostgreSQL substr window.
            return (bool(r['off'] and r['off'] > 1),
                    bool(r['off'] and r['len'] and r['off'] - 1 + span < r['len']))

        for r in db.execute(
                """SELECT id, title, description FROM pm_tasks
                    WHERE project_id = %s AND deleted_at IS NULL
                      AND (title ILIKE %s OR description ILIKE %s)
                    ORDER BY (title ILIKE %s) DESC, sort_order, id LIMIT 15""",
                (pid, like, like, like)).fetchall():
            add('task', r['id'], r['title'], r['description'], 'tasks', task=r['id'])
        for r in db.execute(
                f"""SELECT c.id, c.task_id, c.file_id, c.body, t.title,
                           COALESCE(NULLIF(cf.title, ''), fv.filename, 'File') AS file_title
                      FROM pm_comments c
                      LEFT JOIN pm_tasks t ON t.id = c.task_id AND t.project_id = c.project_id
                      LEFT JOIN pm_files cf ON cf.id = c.file_id AND cf.project_id = c.project_id
                      LEFT JOIN pm_file_versions fv ON fv.id = cf.current_version_id
                           AND fv.file_id = cf.id AND fv.project_id = cf.project_id
                           AND fv.preview_of IS NULL
                     WHERE c.project_id = %s AND c.deleted_at IS NULL AND c.body ILIKE %s
                       AND {_comment_visible_sql(c)}
                     ORDER BY c.id DESC LIMIT 12""", (pid, like)).fetchall():
            if r['task_id']:
                add('comment', r['id'], r['title'], r['body'], 'tasks', task=r['task_id'], comment=r['id'])
            elif r['file_id']:
                add('comment', r['id'], r['file_title'], r['body'], 'files',
                    file=r['file_id'], comment=r['id'])
            else:
                add('comment', r['id'], 'Discussion', r['body'], 'discussion', comment=r['id'])
        for r in db.execute(
                """SELECT id, name, company, role, email, notes FROM pm_contacts
                    WHERE project_id = %s AND deleted_at IS NULL
                      AND (name ILIKE %s OR company ILIKE %s OR role ILIKE %s OR email ILIKE %s
                           OR notes ILIKE %s)
                    ORDER BY LOWER(name), id LIMIT 8""", (pid, like, like, like, like, like)).fetchall():
            text = next((r[k] for k in ('notes', 'company', 'role', 'email')
                         if r[k] and q.lower() in r[k].lower()), '')
            add('contact', r['id'], r['name'], text, 'contacts', contact=r['id'])
        # Long texts (a note's body, a file's extracted text) are cut around
        # the hit by PostgreSQL — never shipped whole just to make a snippet.
        for r in db.execute(
                """SELECT id, title, x.off, length(body_text) AS len,
                          substr(body_text, x.off, %s) AS hit
                     FROM pm_notes,
                          LATERAL (SELECT GREATEST(strpos(lower(body_text), lower(%s)) - 60, 1) AS off) x
                    WHERE project_id = %s AND deleted_at IS NULL
                      AND (title ILIKE %s OR body_text ILIKE %s)
                    ORDER BY updated_at DESC, id LIMIT 8""", (span, q, pid, like, like)).fetchall():
            add('note', r['id'], r['title'], r['hit'], 'notes', cut=cut_of(r), note=r['id'])
        for r in db.execute(
                f"""SELECT f.id, f.title, v.filename,
                           GREATEST(strpos(lower(v.extracted_text), lower(%s)) - 60, 1) AS off,
                           length(v.extracted_text) AS len,
                           substr(v.extracted_text,
                                  GREATEST(strpos(lower(v.extracted_text), lower(%s)) - 60, 1), %s) AS hit,
                           (v.extracted_text ILIKE %s) AS in_text
                      FROM pm_files f
                      LEFT JOIN pm_file_versions v ON v.id = f.current_version_id
                           AND v.file_id = f.id AND v.project_id = f.project_id
                           AND v.preview_of IS NULL AND v.deleted_at IS NULL
                     WHERE f.project_id = %s AND f.deleted_at IS NULL AND {can_see_file_sql(c)}
                       AND (f.title ILIKE %s OR v.filename ILIKE %s OR v.extracted_text ILIKE %s)
                     ORDER BY f.id DESC LIMIT 10""", (q, q, span, like, pid, like, like, like)).fetchall():
            if r['in_text']:
                add('file', r['id'], r['title'] or r['filename'], r['hit'], 'files', cut=cut_of(r), file=r['id'])
            else:
                add('file', r['id'], r['title'] or r['filename'], r['filename'] or '', 'files', file=r['id'])
        for r in db.execute(
                """SELECT id, label, notes FROM pm_markers
                    WHERE project_id = %s AND (label ILIKE %s OR notes ILIKE %s)
                    ORDER BY marker_date, id LIMIT 8""", (pid, like, like)).fetchall():
            text = r['notes'] if r['notes'] and q.lower() in r['notes'].lower() else ''
            add('marker', r['id'], r['label'], text, 'timeline', marker=r['id'])
        # Meetings (3.75.0): title, location and agenda items (their text and
        # discussion notes). The meeting's NOTE is a pm_notes row and is
        # found by the notes branch above.
        for r in db.execute(
                """SELECT mt.id, mt.title, mt.location, mt.meeting_date,
                          (SELECT COALESCE(a.text, '') || CASE WHEN a.notes ILIKE %s
                                  THEN ' — ' || a.notes ELSE '' END
                             FROM pm_meeting_agenda a
                            WHERE a.meeting_id = mt.id AND a.project_id = mt.project_id
                              AND (a.text ILIKE %s OR a.notes ILIKE %s)
                            ORDER BY a.sort_order, a.id LIMIT 1) AS agenda_hit
                     FROM pm_meetings mt
                    WHERE mt.project_id = %s
                      AND (mt.title ILIKE %s OR mt.location ILIKE %s
                           OR EXISTS (SELECT 1 FROM pm_meeting_agenda a
                                       WHERE a.meeting_id = mt.id AND a.project_id = mt.project_id
                                         AND (a.text ILIKE %s OR a.notes ILIKE %s)))
                    ORDER BY mt.meeting_date DESC, mt.id DESC LIMIT 8""",
                (like, like, like, pid, like, like, like, like)).fetchall():
            if r['agenda_hit'] and q.lower() in r['agenda_hit'].lower():
                text = r['agenda_hit']
            elif r['location'] and q.lower() in r['location'].lower():
                text = r['location']
            else:
                text = _fmt_day(r['meeting_date'])
            add('meeting', r['id'], r['title'], text, 'meetings', meeting=r['id'])
        if c.can_budget:
            for r in db.execute(
                    """SELECT id, category, description, notes FROM pm_budget_lines
                        WHERE project_id = %s AND deleted_at IS NULL
                          AND (category ILIKE %s OR description ILIKE %s OR notes ILIKE %s)
                        ORDER BY sort_order, id LIMIT 8""", (pid, like, like, like)).fetchall():
                text = r['notes'] if r['notes'] and q.lower() in r['notes'].lower() else (r['category'] or '')
                add('budget_line', r['id'], r['description'] or r['category'], text, 'budget', line=r['id'])
            for r in db.execute(
                    """SELECT s.id, s.line_id, s.label, s.body FROM pm_budget_sources s
                         JOIN pm_budget_lines l ON l.id = s.line_id AND l.project_id = s.project_id
                        WHERE s.project_id = %s AND l.deleted_at IS NULL
                          AND (s.label ILIKE %s OR s.body ILIKE %s)
                        ORDER BY s.id DESC LIMIT 6""", (pid, like, like)).fetchall():
                add('budget_source', r['id'], r['label'] or 'Source', r['body'], 'budget', line=r['line_id'])
        return jsonify({'results': out[:60]})


def _routes_admin(app):
    """The admin page's API. Works with the module off. An admin here manages
    WHO may use the module, and (3.75.0, the owner's call) sees every
    project's name / status / owner / member count and may open one for
    SUPPORT — what is in a project is read only through ctx() (see "Admin
    support access" above). Orphans are listed by id. Only the master switch
    writes an audit row (see the module docstring); grants and orphan
    deletes are in syslog (ids only)."""

    @app.route('/api/projects/admin/projects', methods=['GET'], endpoint='pm_admin_projects')
    @wrap_admin
    def pm_admin_projects(db, uid):
        """Every project, active and archived, most recently changed first
        (≤ 1000) — for the "Open for support" list. Names only, never
        content. `member` says whether this admin opens it as a member."""
        rows = db.execute(
            f"""SELECT p.id, p.name, p.status, p.color, p.updated_at::timestamptz AS updated_tz,
                       (SELECT {_NAME_SQL} FROM pm_members o JOIN users u ON u.id = o.user_id
                         WHERE o.project_id = p.id AND o.role = 'owner') AS owner_name,
                       (SELECT COUNT(*) FROM pm_members x WHERE x.project_id = p.id) AS members,
                       EXISTS (SELECT 1 FROM pm_members me WHERE me.project_id = p.id
                                AND me.user_id = %s) AS is_member
                  FROM pm_projects p
                 ORDER BY p.updated_at DESC, p.id DESC LIMIT 1000""", (uid,)).fetchall()
        return jsonify({'enabled': _module_on(db), 'projects': [{
            'id': r['id'], 'name': r['name'], 'status': r['status'], 'color': r['color'] or '',
            'owner_name': r['owner_name'] or '', 'members': r['members'],
            'updated_at': ts(r['updated_tz']), 'member': bool(r['is_member'])}
            for r in rows]})

    @app.route('/api/projects/admin/projects/<int:pid>/owner', methods=['POST'],
               endpoint='pm_admin_set_owner')
    @wrap_admin
    def pm_admin_set_owner(db, uid, pid):
        """An admin makes someone the project's owner (3.78.0, the owner's
        call) — for when the owner left, was locked out or removed and the
        project needs a new manager. The new owner = anyone who can use the
        module right now (pm_access, usable account, not read-only); not on
        the project yet → added as owner. The old owner (if any) stays as an
        editor. Works on archived projects and with the module off (it is a
        repair). A read-only admin can't (it changes project data, like
        Clone show). Under the project row lock, old owner demoted FIRST
        (one-owner unique index). Activity names the admin; syslog ids
        only; no audit row (the module's own logging rule)."""
        if session.get('is_readonly') or session.get('is_restricted'):
            raise Refuse(403, 'Read-only accounts cannot change a project owner.')
        p = db.execute('SELECT id FROM pm_projects WHERE id = %s FOR UPDATE',
                       (_url_id(pid),)).fetchone()
        if not p:
            raise Refuse(404, _NOT_FOUND)
        target = to_int(_body().get('user_id'), 'Person')
        u = db.execute(
            f"""SELECT u.id, {_NAME_SQL} AS name FROM users u
                 WHERE u.id = %s AND {_USABLE_USER_SQL} AND COALESCE(u.is_readonly, 0) = 0
                   AND {_access_sql('u.id')}""", (target,)).fetchone()
        if not u:
            raise Refuse(400, "That person cannot be the owner. The owner must have Projects access "
                              "and an account that is not read-only.")
        cur = db.execute('SELECT user_id, role FROM pm_members WHERE project_id = %s AND user_id = %s',
                         (pid, target)).fetchone()
        if cur and cur['role'] == 'owner':
            return jsonify({'success': True, 'unchanged': True})
        if not cur:
            n = db.execute('SELECT COUNT(*) AS n FROM pm_members WHERE project_id = %s',
                           (pid,)).fetchone()['n']
            if n >= LIMITS['members']:
                raise Refuse(400, f"A project can have a maximum of {LIMITS['members']} members.")
        db.execute("UPDATE pm_members SET role = 'editor' WHERE project_id = %s AND role = 'owner'",
                   (pid,))
        if cur:
            db.execute("UPDATE pm_members SET role = 'owner' WHERE project_id = %s AND user_id = %s",
                       (pid, target))
        else:
            db.execute("INSERT INTO pm_members (project_id, user_id, role, added_by) "
                       "VALUES (%s, %s, 'owner', %s)", (pid, target, uid))
        touch(db, pid)
        c = {'pid': pid, 'uid': uid, 'name': user_name(db, uid)}
        activity(db, c, 'owner', 'member', target,
                 f"made {u['name']} the owner (as an administrator)")
        notify(db, pid, [target], 'owner', _link(pid), 'o', actor_id=uid)
        _withdraw_budget(db, pid)
        db.commit()
        syslog('PM_OWNER_ADMIN_SET', pid, user_id=target)
        return jsonify({'success': True})

    @app.route('/api/projects/admin/access', methods=['GET'], endpoint='pm_admin_access')
    @wrap_admin
    def pm_admin_access(db, uid):
        users = db.execute(
            f"""SELECT u.id, {_NAME_SQL} AS name, u.username, u.role,
                       EXISTS (SELECT 1 FROM pm_access a WHERE a.user_id = u.id) AS has_access
                  FROM users u WHERE {_USABLE_USER_SQL}
                 ORDER BY LOWER({_NAME_SQL}), u.id""").fetchall()
        orphans = db.execute(
            'SELECT p.id FROM pm_projects p WHERE NOT EXISTS '
            '(SELECT 1 FROM pm_members m WHERE m.project_id = p.id) ORDER BY p.id').fetchall()
        try:
            import project_docs
            msg = bool(project_docs.has_msg_support())
        except Exception:
            msg = False
        return jsonify({
            'enabled': _module_on(db),
            'users': [{'id': r['id'], 'name': r['name'], 'username': r['username'],
                       'role': r['role'], 'has_access': bool(r['has_access'])} for r in users],
            'orphans': [{'id': r['id']} for r in orphans],
            'msg_support': msg,
            # Office previews are made by LibreOffice (the injected converter
            # shells out to `soffice`).
            'office_preview': shutil.which('soffice') is not None})

    @app.route('/api/projects/admin/access', methods=['POST'], endpoint='pm_admin_access_set')
    @wrap_admin
    def pm_admin_access_set(db, uid):
        body = _body()
        target = to_int(body.get('user_id'), 'User')
        if not isinstance(body.get('grant'), bool):
            raise Refuse(400, 'Bad request.')
        if body['grant']:
            if not db.execute(f'SELECT 1 FROM users u WHERE u.id = %s AND {_USABLE_USER_SQL}',
                              (target,)).fetchone():
                raise Refuse(400, "That account cannot be given access.")
            db.execute('INSERT INTO pm_access (user_id, granted_by) VALUES (%s, %s) '
                       'ON CONFLICT (user_id) DO NOTHING', (target, uid))
            action = 'PM_ACCESS_GRANT'
        else:
            if not db.execute('SELECT 1 FROM users WHERE id = %s', (target,)).fetchone():
                raise Refuse(400, 'User is not valid.')
            db.execute('DELETE FROM pm_access WHERE user_id = %s', (target,))
            # Their member rows stay (re-granting restores them) but every
            # notification they hold goes, read or not: a bell they can
            # still open must not keep project and task titles.
            _scrub(db, user_id=target)
            action = 'PM_ACCESS_REVOKE'
        db.commit()
        syslog(action, user_id=target)
        return jsonify({'success': True, 'user_id': target, 'has_access': body['grant']})

    @app.route('/api/projects/admin/module', methods=['POST'], endpoint='pm_admin_module')
    @wrap_admin
    def pm_admin_module(db, uid):
        """The module switch — the same one Settings → Modules shows every
        admin (kept here too so the access page is complete). Same row,
        audit entry and syslog line as POST /settings/modules."""
        v = _body().get('enabled')
        if not isinstance(v, bool):
            raise Refuse(400, 'Bad request.')
        enabled = '1' if v else '0'
        db.execute('INSERT INTO app_settings (key, value) VALUES (%s, %s) '
                   'ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value', (_SETTING, enabled))
        _d['log_audit'](db, 'SETTINGS_CHANGE', 'setting', None, detail=f'{_SETTING}={enabled}')
        db.commit()
        try:
            _d['syslog_logger'].info(f'MODULE_TOGGLE key={MODULE_KEY} enabled={enabled} by={_username()}')
        except Exception:
            pass
        return jsonify({'success': True, 'enabled': v})

    @app.route('/api/projects/admin/orphans/<int:pid>/delete', methods=['POST'],
               endpoint='pm_admin_orphan_delete')
    @wrap_admin
    def pm_admin_orphan_delete(db, uid, pid):
        """Delete a project NOBODY is on any more (every member's account was
        deleted) — the only thing an admin can do to a project, and only to
        one with no members: a project with even one member answers 404."""
        if session.get('is_readonly') or session.get('is_restricted'):
            raise Refuse(403, 'Read-only accounts cannot delete a project.')
        if _body().get('confirm') != 'DELETE':
            raise Refuse(400, 'Type DELETE to confirm.')
        p = db.execute('SELECT id FROM pm_projects WHERE id = %s FOR UPDATE', (_url_id(pid),)).fetchone()
        if not p or db.execute('SELECT 1 FROM pm_members WHERE project_id = %s LIMIT 1', (pid,)).fetchone():
            raise Refuse(404, _NOT_FOUND)
        keys = _delete_project(db, pid)
        db.commit()
        _s3_cleanup(keys, pid)
        syslog('PM_ORPHAN_DELETE', pid)
        return jsonify({'success': True})


# ─── Crew (3.66.0) ────────────────────────────────────────────────────────────
# A project may own ONE overhead project — its crew bucket
# (overhead_projects.pm_project_id). Its groups (one per work date + optional
# task) and lines are ORDINARY overhead rows: the Labor Scheduler and
# Overhead & Project Crew work on the very rows this tab lists, so a request
# made here is scheduled there and the technician shows up here. app.py owns
# every overhead read / write (crew_* deps); this section only gates them.
# - Lock order: the project row FIRST, then overhead rows. A write here gets
#   it from ctx(lock=True); an overhead-side write gets it from crew_lock()
#   before it writes and calls on_crew_changed() after. The other order is
#   the deadlock CLAUDE.md records (show merge vs task save).
# - The project may change or delete only UNSCHEDULED lines; a scheduled one
#   is the scheduler's (409).
# - Money: hours for every member, $ only for one who can see the budget AND
#   passes the app's labor-report rule (`_crew_dollars`). Overhead cost is the
#   technician's own pay rate, so a one-tech line reveals their hourly pay.

_CREW_SCHEDULED = 'This line is scheduled. Tell the scheduler to change it.'
# Keys a crew write reads from the body; the task arrives as task_id and is
# resolved here (app.py never reads pm_ tables for it).
_CREW_KEYS = ('work_date', 'position_id', 'in_time', 'out_time', 'break_start',
              'break_end', 'break2_start', 'break2_end', 'requested_name', 'notes')
# One request may make several lines (3.68.0): N technicians × the days of a
# date range, a labor preset, or a copied day. Never more than this at once.
_CREW_BATCH_MAX = 100
_CREW_DAYS_MAX = 31


def _crew_resolve(db, overhead_project_id=None, overhead_group_id=None,
                  overhead_request_id=None):
    """The project whose bucket holds this overhead row, or None. One
    indexed read; the most specific id given wins."""
    if overhead_request_id:
        r = db.execute(
            'SELECT op.pm_project_id AS pid FROM overhead_labor_requests r '
            'JOIN overhead_labor_groups g ON g.id = r.group_id '
            'JOIN overhead_projects op ON op.id = g.project_id WHERE r.id = %s',
            (int(overhead_request_id),)).fetchone()
    elif overhead_group_id:
        r = db.execute(
            'SELECT op.pm_project_id AS pid FROM overhead_labor_groups g '
            'JOIN overhead_projects op ON op.id = g.project_id WHERE g.id = %s',
            (int(overhead_group_id),)).fetchone()
    elif overhead_project_id:
        r = db.execute('SELECT pm_project_id AS pid FROM overhead_projects WHERE id = %s',
                       (int(overhead_project_id),)).fetchone()
    else:
        return None
    return r['pid'] if r and r['pid'] else None


def crew_lock(db, overhead_project_id=None, overhead_group_id=None, overhead_request_id=None):
    """For app.py's overhead write routes, BEFORE they write: the project
    whose crew bucket this overhead row is in, with its pm_projects row
    locked FOR UPDATE (the lock every project-side write takes first), or
    None for ordinary overhead work — one read, no lock. The bucket is
    resolved again once the lock is held: a project deleted (bucket
    unlinked) while we waited answers None. Never reads the session."""
    pid = _crew_resolve(db, overhead_project_id, overhead_group_id, overhead_request_id)
    for _ in range(3):
        if pid is None:
            return None
        db.execute('SELECT id FROM pm_projects WHERE id = %s FOR UPDATE', (pid,))
        now = _crew_resolve(db, overhead_project_id, overhead_group_id, overhead_request_id)
        if now == pid:
            return pid
        pid = now           # relinked while we waited (never in practice): follow it
    raise RuntimeError('crew bucket kept moving')


def on_crew_changed(db, pid, line_id=None, scheduled_changed=False, actor_id=None):
    """For app.py, AFTER an overhead write to pid's bucket, inside the same
    transaction: bump the project rev (open project pages refetch within the
    10 s poll) and, when the scheduling of `line_id` changed, tell the
    person who requested it (a current member with access; never the actor).
    Caller commits.

    Never raises while the caller's write is still there to commit — a raise
    would throw the scheduler's work away for a notification. The one
    exception: a statement of ours failed, and the adapter has ALREADY
    rolled the whole transaction back (the scheduler's write with it).
    Swallowing that would let the caller commit nothing and answer "saved",
    so it is re-raised (the generic 500 — the person retries)."""
    xid = None
    try:
        xid = db.execute('SELECT txid_current() AS x').fetchone()['x']
        if not db.execute('UPDATE pm_projects SET rev = rev + 1, updated_at = CURRENT_TIMESTAMP '
                          'WHERE id = %s RETURNING id', (int(pid),)).fetchone():
            return
        if not (scheduled_changed and line_id) or not _module_on(db):
            return
        r = db.execute(
            """SELECT r.id, r.created_by, r.is_scheduled, r.scheduled_crew_member_id,
                      COALESCE(r.work_date, g.work_date) AS work_date, jp.name AS position
                 FROM overhead_labor_requests r
                 JOIN overhead_labor_groups g ON g.id = r.group_id
                 JOIN overhead_projects op ON op.id = g.project_id
                 LEFT JOIN job_positions jp ON jp.id = r.position_id
                WHERE r.id = %s AND op.pm_project_id = %s""", (int(line_id), int(pid))).fetchone()
        if not r or not r['created_by']:
            return
        on = bool(r['is_scheduled']) or r['scheduled_crew_member_id'] is not None
        d = _d['as_date'](r['work_date'])
        subject = ' · '.join(x for x in (r['position'] or 'Crew', _fmt_day(d)) if x)
        notify(db, pid, [r['created_by']], 'crew_set' if on else 'crew_unset',
               _link(pid, 'crew', line=r['id']), f"crew:{r['id']}", actor_id=actor_id,
               subject=subject)
    except Exception as e:
        lost = True
        try:
            lost = xid is None or db.execute('SELECT txid_current() AS x').fetchone()['x'] != xid
        except Exception:
            pass
        _log_failure('on_crew_changed', e, project_id=pid,
                     line_id=line_id if isinstance(line_id, int) else None)
        if lost:
            raise


def _crew_dollars(c):
    """Crew $ for this member: the project's budget visibility AND the app's
    labor-report permission — the rule show labor money already follows."""
    return bool(c.can_budget) and bool(_d['can_report_labor']())


def _crew_figures(db, c):
    """The totals block (Crew tab and Budget tab): hours for everyone, the $
    keys None unless _crew_dollars."""
    dollars = _crew_dollars(c)
    return dict(_d['crew_figures'](db, c.pid, dollars), can_dollars=dollars)


def _crew_line(db, c, lid):
    """One LINE of this project's bucket (no $), or None."""
    for line in _d['crew_lines'](db, c.pid, False):
        if line['id'] == lid:
            return line
    return None


def _crew_fields(db, pid, body, partial):
    """The `fields` dict for app.py's crew_add / crew_update from a request
    body: the task validated as a live task of THIS project and passed with
    its title; the date checked with the module's own rule; everything else
    is validated by app.py (ValueError → 400)."""
    has = (lambda k: k in body) if partial else (lambda k: True)
    f = {k: body.get(k) for k in _CREW_KEYS if has(k)}
    if 'work_date' in f:
        d = parse_date(f['work_date'], 'Work date')
        if d is None:
            raise Refuse(400, 'Select a work date.')
        f['work_date'] = d.isoformat()
    if has('task_id'):
        raw = body.get('task_id')
        t = live_task(db, pid, raw) if raw not in (None, '', 0) else None
        f['task_id'] = t['id'] if t else None
        f['task_title'] = t['title'] if t else ''
    return f


def _crew_what(db, line, task_title=None):
    """'Rigger · Dec 3, 2026 · “Hang speakers”' — names a line in an
    activity fragment (titles allowed in pm_activity, never an amount)."""
    pos = line.get('position') or ''
    if not pos and line.get('position_id'):
        r = db.execute('SELECT name FROM job_positions WHERE id = %s',
                       (line['position_id'],)).fetchone()
        pos = r['name'] if r else ''
    d = line.get('work_date')
    parts = [pos or 'Any position', _fmt_day(date.fromisoformat(d)) if d else '']
    if task_title:
        parts.append(_quote(task_title))
    return ' · '.join(p for p in parts if p)


def _crew_task_title(db, pid, tid):
    if not tid:
        return ''
    r = db.execute('SELECT title FROM pm_tasks WHERE id = %s AND project_id = %s '
                   'AND deleted_at IS NULL', (tid, pid)).fetchone()
    return r['title'] if r else ''


def _crew_write_out(db, c, rev, **extra):
    """A crew write's answer: the new rev plus the tab's lines and totals,
    for THIS member (no second round trip)."""
    dollars = _crew_dollars(c)
    return jsonify(dict({'success': True, 'rev': rev,
                         'lines': _d['crew_lines'](db, c.pid, dollars),
                         'figures': _crew_figures(db, c)}, **extra))


def _routes_crew(app):

    @app.route('/api/projects/<int:pid>/crew', methods=['GET'], endpoint='pm_crew')
    @wrap
    def pm_crew(db, uid, pid):
        """The Crew tab: the bucket, its lines (who is scheduled, hours; $
        only per _crew_dollars), the totals, and what the add form needs.
        Overhead projects that could be adopted are listed to editors only."""
        c = ctx(db, pid)
        dollars = _crew_dollars(c)
        bucket = _d['crew_bucket'](db, pid)
        return jsonify({
            'bucket': bucket,
            'candidates': (_d['crew_bucket_candidates'](db) if c.can_edit and not bucket else []),
            'lines': _d['crew_lines'](db, pid, dollars) if bucket else [],
            'positions': _d['crew_positions'](db),
            # 3.68.0: who can be asked for by name, and the labor presets.
            # Names + qualifications only (never a rate); editors only.
            'techs': _d['crew_techs'](db, pid) if (c.can_edit and bucket) else [],
            'presets': _d['crew_presets'](db) if (c.can_edit and bucket) else [],
            'tasks': [{'id': r['id'], 'title': r['title']} for r in db.execute(
                'SELECT id, title FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL '
                'ORDER BY sort_order, id', (pid,)).fetchall()],
            'figures': _crew_figures(db, c),
            'can_dollars': dollars,
            'can_edit': bool(c.can_edit)})

    @app.route('/api/projects/<int:pid>/crew/bucket', methods=['POST'], endpoint='pm_crew_bucket')
    @wrap
    def pm_crew_bucket(db, uid, pid):
        """{name} creates a NEW overhead project as the bucket (a name that
        exists is refused, never adopted); {overhead_project_id} adopts an
        existing, unlinked, live one. The bucket's name is visible to all
        staff on the scheduling screens — the UI says so."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        try:
            if body.get('overhead_project_id') is not None:
                oh_id = to_int(body.get('overhead_project_id'), 'Overhead project')
                _d['crew_bucket_link'](db, pid, oh_id, uid)
                verb, event = 'linked', 'PM_CREW_BUCKET_LINK'
            else:
                oh_id = _d['crew_bucket_create'](db, pid, body.get('name'), uid)
                verb, event = 'created', 'PM_CREW_BUCKET_CREATE'
        except ValueError as e:
            raise Refuse(400, str(e))
        bucket = _d['crew_bucket'](db, pid)
        rev = touch(db, pid)
        activity(db, c, verb, 'crew_bucket', oh_id,
                 f"{verb} the crew bucket {_quote(bucket['name']) if bucket else ''}")
        db.commit()
        syslog(event, pid, overhead_project_id=oh_id)
        return jsonify({'success': True, 'rev': rev, 'bucket': bucket,
                        'candidates': []})

    def crew_room(db, pid, n):
        """Refuse a batch that would take the bucket past LIMITS['crew_lines']."""
        have = len(_d['crew_lines'](db, pid, False))
        if have + n > LIMITS['crew_lines']:
            raise Refuse(400, f"A project can have a maximum of {LIMITS['crew_lines']} crew lines.")

    def crew_batch(db, c, rows):
        """Add each `fields` dict in rows (already validated by _crew_fields)
        — one transaction, all or nothing. Returns the new line ids."""
        if not rows:
            raise Refuse(400, 'There is nothing to request.')
        if len(rows) > _CREW_BATCH_MAX:
            raise Refuse(400, f'A maximum of {_CREW_BATCH_MAX} crew lines at one time.')
        crew_room(db, c.pid, len(rows))
        ids = []
        try:
            for f in rows:
                ids.append(_d['crew_add'](db, c.pid, f, c.uid))
        except ValueError as e:
            raise Refuse(400, str(e))
        return ids

    def crew_days(start, through):
        """[start … through] as dates; through None = start only."""
        if through is None or through == start:
            return [start]
        if through < start:
            raise Refuse(400, 'The last day is before the first day.')
        n = (through - start).days + 1
        if n > _CREW_DAYS_MAX:
            raise Refuse(400, f'Request a maximum of {_CREW_DAYS_MAX} days at one time.')
        return [start + timedelta(days=i) for i in range(n)]

    def span_text(days):
        if len(days) == 1:
            return _fmt_day(days[0])
        return f'{_fmt_day(days[0])} – {_fmt_day(days[-1])} ({len(days)} days)'

    @app.route('/api/projects/<int:pid>/crew', methods=['POST'], endpoint='pm_crew_add')
    @wrap
    def pm_crew_add(db, uid, pid):
        """Request crew. One line per technician per day: `quantity` (1–50,
        default 1) technicians on `work_date` — or on every day from
        `work_date` through `through_date` — each line in the bucket's group
        for its date (+ task), found or created by app.py, where the
        scheduler sees it tagged with this project. `requested_names` (3.68.0)
        names specific technicians: one line each, the rest of the quantity
        left open (the count rises to cover the names). The old one-line
        body (requested_name, no quantity) still works."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        f = _crew_fields(db, pid, body, partial=False)
        qty = to_int(body.get('quantity', 1), 'How many', 1, 50)
        names = body.get('requested_names')
        if names is None:
            legacy = clean_text(f.get('requested_name'), 120, 'Requested technician', line=True)
            names = [legacy] if legacy else []
        if not isinstance(names, list) or len(names) > 50:
            raise Refuse(400, 'Requested technicians are not valid.')
        clean = []
        for n in names:
            n = clean_text(n, 120, 'Requested technician', line=True)
            if n and n.lower() not in {x.lower() for x in clean}:
                clean.append(n)
        qty = max(qty, len(clean))
        start = date.fromisoformat(f['work_date'])
        through = parse_date(body.get('through_date'), 'Last day') if body.get('through_date') else None
        days = crew_days(start, through)
        rows = []
        for d in days:
            for i in range(qty):
                rows.append(dict(f, work_date=d.isoformat(),
                                 requested_name=clean[i] if i < len(clean) else ''))
        ids = crew_batch(db, c, rows)
        rev = touch(db, pid)
        head = f'{qty} × ' if qty > 1 else ''
        activity(db, c, 'requested', 'crew', ids[0],
                 'requested crew: ' + head + _crew_what(
                     db, {'position_id': f.get('position_id'), 'work_date': None}, f.get('task_title'))
                 + ' · ' + span_text(days)
                 + (f" · asked for {', '.join(clean[:3])}{' and others' if len(clean) > 3 else ''}"
                    if clean else ''))
        resp = _crew_write_out(db, c, rev, line_id=ids[0], line_ids=ids)
        db.commit()
        syslog('PM_CREW_ADD', pid, line_id=ids[0], count=len(ids))
        return resp

    @app.route('/api/projects/<int:pid>/crew/preset', methods=['POST'], endpoint='pm_crew_preset')
    @wrap
    def pm_crew_preset(db, uid, pid):
        """Apply a labor day preset (Settings → Job Positions) on `work_date`
        (+ optional `task_id`): its rows × their quantities become lines,
        like the show page's Labor tab does. Adds only — never touches lines
        already there."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        base = _crew_fields(db, pid, {'work_date': body.get('work_date'), 'task_id': body.get('task_id')},
                            partial=True)
        if 'work_date' not in base:
            raise Refuse(400, 'Select a work date.')
        preset_id = to_int(body.get('preset_id'), 'Preset')
        preset = next((p for p in _d['crew_presets'](db) if p['id'] == preset_id), None)
        if not preset:
            raise Refuse(400, 'That preset was deleted.')
        rows = []
        for r in preset['rows']:
            for _ in range(r['quantity']):
                rows.append(dict(base, position_id=r['position_id'], in_time=r['in_time'], out_time=r['out_time'],
                                 break_start=r['break_start'], break_end=r['break_end'],
                                 break2_start=r['break2_start'], break2_end=r['break2_end'],
                                 requested_name='', notes=r['notes'] or ''))
        if not rows:
            raise Refuse(400, 'That preset has no rows.')
        ids = crew_batch(db, c, rows)
        rev = touch(db, pid)
        activity(db, c, 'requested', 'crew', ids[0],
                 f"requested crew from the preset {_quote(preset['name'])}: {len(ids)} "
                 f"line{'' if len(ids) == 1 else 's'} · {_fmt_day(date.fromisoformat(base['work_date']))}"
                 + (f" · {_quote(base['task_title'])}" if base.get('task_title') else ''))
        resp = _crew_write_out(db, c, rev, line_id=ids[0], line_ids=ids)
        db.commit()
        syslog('PM_CREW_PRESET', pid, line_id=ids[0], count=len(ids), preset_id=preset_id)
        return resp

    @app.route('/api/projects/<int:pid>/crew/copy-day', methods=['POST'], endpoint='pm_crew_copy_day')
    @wrap
    def pm_crew_copy_day(db, uid, pid):
        """Copy every line of `from_date` (scheduled or not) to `to_date` as
        NEW requests: same task, position, times, requested technician and
        notes — never the technician the scheduler put on it (the copy is a
        request, the scheduler assigns it)."""
        c = ctx(db, pid, 'edit', lock=True)
        body = _body()
        src = parse_date(body.get('from_date'), 'Day to copy')
        dst = parse_date(body.get('to_date'), 'Copy to')
        if src is None or dst is None:
            raise Refuse(400, 'Select both days.')
        if src == dst:
            raise Refuse(400, 'Select a different day to copy to.')
        lines = [l for l in _d['crew_lines'](db, pid, False) if l['work_date'] == src.isoformat()]
        if not lines:
            raise Refuse(400, 'There is no crew on that day.')
        titles = {}
        rows = []
        for l in lines:
            tid = l['task_id']
            if tid and tid not in titles:
                titles[tid] = _crew_task_title(db, pid, tid)
            rows.append({'work_date': dst.isoformat(), 'task_id': tid if tid and titles.get(tid) else None,
                         'task_title': titles.get(tid, '') if tid else '',
                         'position_id': l['position_id'], 'in_time': l['in_time'], 'out_time': l['out_time'],
                         'break_start': l['break_start'], 'break_end': l['break_end'],
                         'break2_start': l['break2_start'], 'break2_end': l['break2_end'],
                         'requested_name': l['requested_name'], 'notes': l['notes']})
        ids = crew_batch(db, c, rows)
        rev = touch(db, pid)
        activity(db, c, 'requested', 'crew', ids[0],
                 f"copied {len(ids)} crew line{'' if len(ids) == 1 else 's'} from {_fmt_day(src)} to {_fmt_day(dst)}")
        resp = _crew_write_out(db, c, rev, line_id=ids[0], line_ids=ids)
        db.commit()
        syslog('PM_CREW_COPY_DAY', pid, line_id=ids[0], count=len(ids))
        return resp

    @app.route('/api/projects/<int:pid>/crew/<int:lid>', methods=['PUT'], endpoint='pm_crew_update')
    @wrap
    def pm_crew_update(db, uid, pid, lid):
        """Partial: only the keys in the body. Unscheduled lines only — a
        scheduled one is the scheduler's (409)."""
        c = ctx(db, pid, 'edit', lock=True)
        _url_id(lid)
        f = _crew_fields(db, pid, _body(), partial=True)
        before = _crew_line(db, c, lid)
        try:
            res = _d['crew_update'](db, pid, lid, f, uid)
        except ValueError as e:
            raise Refuse(400, str(e))
        if res == 'missing':
            raise Refuse(404, _NOT_FOUND)
        if res == 'scheduled':
            raise Refuse(409, _CREW_SCHEDULED)
        after = _crew_line(db, c, lid)
        if after == before:
            db.rollback()       # nothing moved (an empty group may have been made and dropped)
            return _crew_write_out(db, c, c.project['rev'], line_id=lid, unchanged=True)
        rev = touch(db, pid)
        activity(db, c, 'updated', 'crew', lid,
                 'changed a crew request: '
                 + _crew_what(db, after, _crew_task_title(db, pid, after['task_id'])))
        resp = _crew_write_out(db, c, rev, line_id=lid)
        db.commit()
        syslog('PM_CREW_UPDATE', pid, line_id=lid)
        return resp

    @app.route('/api/projects/<int:pid>/crew/<int:lid>', methods=['DELETE'], endpoint='pm_crew_delete')
    @wrap
    def pm_crew_delete(db, uid, pid, lid):
        """Withdraw an unscheduled request (409 once it is scheduled)."""
        c = ctx(db, pid, 'edit', lock=True)
        _url_id(lid)
        before = _crew_line(db, c, lid)
        try:
            res = _d['crew_delete'](db, pid, lid, uid)
        except ValueError as e:
            raise Refuse(400, str(e))
        if res == 'missing' or before is None:
            raise Refuse(404, _NOT_FOUND)
        if res == 'scheduled':
            raise Refuse(409, _CREW_SCHEDULED)
        _withdraw(db, pid, f'crew:{lid}')       # its unread "scheduled" notice
        rev = touch(db, pid)
        activity(db, c, 'deleted', 'crew', lid,
                 'withdrew a crew request: '
                 + _crew_what(db, before, _crew_task_title(db, pid, before['task_id'])))
        resp = _crew_write_out(db, c, rev, deleted=lid)
        db.commit()
        syslog('PM_CREW_DELETE', pid, line_id=lid)
        return resp


# ─── Registration ─────────────────────────────────────────────────────────────

def register(app, **deps):
    """Wire the module in (called once from app.py). deps: get_db,
    get_current_user, log_audit, syslog_logger, module_enabled,
    can_access_show, ts_out, as_date, notify_users, mention_user_ids,
    get_distinct_venues, get_upload_max, served_type,
    safe_content_disposition, cols_except, office_to_pdf, pdf_font_config,
    get_logo, file_store, s3_storage, db_unavailable, app_version,
    create_show, can_create_show, show_bars, show_figures, and (3.66.0)
    crew_bucket, crew_bucket_candidates, crew_bucket_create,
    crew_bucket_link, crew_unlink, crew_lines, crew_add, crew_update,
    crew_delete, crew_figures, crew_positions, can_report_labor, and
    (3.76.0) position_rates. Every dep lands in `_d` (= core.d) as given.
    Builds `core` (the namespace projects_docs_module registers through),
    installs the ONE gate and the routes."""
    global _core
    _d.clear()
    _d.update(deps, app=app)
    core = types.SimpleNamespace(
        withdraw_budget=_withdraw_budget,
        wrap=wrap, wrap_admin=wrap_admin, ctx=ctx, Refuse=Refuse, touch=touch,
        activity=activity, notify=notify, syslog=syslog, member_ids=member_ids,
        user_name=user_name, d=_d, clean_text=clean_text, parse_date=parse_date,
        money=money, iso=iso, ts=ts, live_task=live_task,
        live_contact=live_contact, can_see_file_sql=can_see_file_sql,
        # 3.64.0, for the Files tab: a file's comment count as a droppable
        # scalar subquery, and the sweep a PURGE owes its comments
        # (pm_comments.file_id is a plain INTEGER — nothing cascades).
        file_comment_count_sql=_file_comment_count_sql,
        purge_file_comments=_purge_file_comments,
        # Beyond the spec's list — the same helpers this file uses:
        body=_body, to_int=to_int, to_flag=to_flag, one_of=one_of, url_id=_url_id,
        link=_link, withdraw=_withdraw,
        owner_id=_owner_id, log_failure=_log_failure, s3_cleanup=_s3_cleanup,
        quote=_quote, limits=LIMITS, caps=CAPS, BUDGET_ENTITIES=BUDGET_ENTITIES,
        access_sql=_access_sql, NAME_SQL=_NAME_SQL,
        # 3.66.0: the Budget tab's crew block, same $ rule as the Crew tab.
        crew_figures=_crew_figures,
        # 3.75.0, for projects_meetings_module: the task readers it builds
        # agendas from.
        conflict_map=_conflict_map, task_groups=_task_groups,
        task_assignees=task_assignees,
        # The bundle readers + formatting the summary PDF reuses.
        members_out=_members_out, tasks_out=_tasks_out, contacts_out=_contacts_out,
        markers_out=_markers_out, fmt_day=_fmt_day, TASK_STATUS_LABEL=_TASK_STATUS_LABEL)
    _core = core

    @app.before_request
    def _pm_gate():
        """THE gate. Any path equal to or under the module's three trees —
        routed or not, any method — is a plain 404 for anyone who may not
        use it. before_request runs before Flask would answer 405 or an
        automatic OPTIONS, so those can't reveal that a route exists.
        (Registered after app.py's own before_request functions on purpose:
        the CSRF check, the document-viewer gate etc. answer first, exactly
        as they do for a url that does not exist.)"""
        # '//projects' would be redirected to '/projects' by the router
        # (merge_slashes) — a redirect a missing url never gets.
        path = re.sub(r'/{2,}', '/', request.path or '')
        if not _is_under(path, _GATED):
            return None
        if not session.get('user_id'):
            abort(404)
        if _is_under(path, _ADMIN):
            if session.get('user_role') != 'admin':
                abort(404)
            return None
        if not _may_enter():        # module access, or an admin in support
            abort(404)
        return None

    @app.context_processor
    def _inject_projects():
        def projects_enabled():
            # Display only (base.html renders on error pages during an
            # outage): an unreachable database hides the link. Routes use
            # has_access(), which raises → 503.
            # ANY failure hides the link (not only an outage): this runs in
            # base.html for every signed-in page, error pages included, so
            # an exception here (say the pm_ tables are missing because a
            # migration was rolled back) would take the whole site down for
            # a module that is off.
            try:
                return has_access()
            except _d['db_unavailable']:
                return False
            except Exception as e:
                global _enabled_failed
                if not _enabled_failed:         # once per process, not per page
                    _enabled_failed = True
                    _log_failure('projects_enabled', e)
                return False
        return {'projects_enabled': projects_enabled}

    _routes_pages(app)
    _routes_admin(app)          # before '/api/projects/<int:pid>…' for readability only
    _routes_projects(app)
    _routes_members(app)
    _routes_teams(app)
    _routes_tasks(app)
    _routes_comments(app)
    _routes_shows(app)
    _routes_markers(app)
    _routes_contacts(app)
    _routes_search(app)
    _routes_crew(app)

    # Budgets, files and notes (registers its routes through `core`).
    import projects_docs_module
    projects_docs_module.register(app, core)
    _d['docs'] = projects_docs_module
    # Meetings (3.75.0), the same way — after the docs module. A missing file
    # must never take the module down (the bundle then has no meetings); an
    # error INSIDE it is a bug and surfaces as one.
    try:
        import projects_meetings_module
    except ModuleNotFoundError as e:
        if e.name != 'projects_meetings_module':
            raise
        _log_failure('meetings_import', e)
    else:
        projects_meetings_module.register(app, core)
        _d['meetings'] = projects_meetings_module
    return core
