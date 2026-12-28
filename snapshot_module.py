# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
DB snapshot inspection & surgical recovery — SANDBOXED (read-mostly).

The backup scheduler in app.py writes hourly (keep 24) and daily (keep 30)
snapshots of the whole database to BACKUP_DIR/{hourly,daily}/ — compressed
plain-SQL `pg_dump` output (.sql.gz). This module lets an admin answer "what did the data look like at
3pm, and what changed since?" and surgically pull pieces back — without ever
restoring the whole database:

  * INSPECT   — parse a snapshot in pure Python (no scratch database, the
                dump never touches the PostgreSQL server) and list its tables
                with row counts next to live counts.
  * DIFF      — per-table comparison keyed on primary key: rows added /
                removed / changed since the snapshot, field-by-field.
  * RECOVER   — two modes, both preview → confirm → apply in ONE transaction,
                audit-logged with before-images so the restore is itself
                reviewable (and row-restores undoable) in the Audit Log:
                  - per-show: roll one show (its `shows` row + all content
                    child tables) back to the snapshot, including
                    resurrecting a deleted show;
                  - row cherry-pick: restore or delete individual rows
                    selected in the diff view.

SAFETY RAILS
------------
  * All routes are admin-only; state changes are POST (CSRF-protected).
  * Apply re-derives the plan from the current snapshot + live data and
    compares a hash against the one issued at preview time — if anything
    changed in between, the apply is refused (HTTP 409) and the admin must
    re-preview.
  * Only PostgreSQL (.sql.gz) snapshots are read; legacy SQLite-era .db
    backups are ignored.
  * RESTORE_BLOCKED tables (auth/session/security/log/infra tables, plus the
    shared `users` directory owned jointly with sister apps) are inspectable
    but never writable from here.
  * On PostgreSQL, sequences are re-synced (setval to MAX(id)) after any
    insert so resurrected rows can't make future inserts collide.

app.py's only knowledge of this module is one `register(app, **deps)` call —
delete this file + the Settings tab link and the app runs unchanged.
"""

import gzip
import hashlib
import json
import os
import re
import zlib
from collections import Counter
from datetime import date, datetime, time as dt_time
from decimal import Decimal, InvalidOperation

from psycopg2.errors import ForeignKeyViolation
from flask import jsonify, render_template, request

from web_util import json_obj

# Filled by register() — mirrors prism_module's dependency-dict pattern.
_d = {}


class SnapshotReadError(Exception):
    """The snapshot file exists but can't be parsed — corrupt, truncated, or
    (for the newest hourly file) still being written by the backup job.
    Views translate this into a friendly 422 instead of a 500."""

# ─── Policy ───────────────────────────────────────────────────────────────────

# Tables that may never be written by a snapshot restore. Everything is still
# inspectable/diffable. Reasons:
#   users / user_pending_registration — shared cross-app directory (see
#       CLAUDE.md); restoring stale rows (old password hashes, old is_app_*
#       flags) could clobber sister-app changes.
#   *_sessions / tokens / otp — security state; restoring old secrets is
#       strictly worse than losing them.
#   audit_log — restoring it would falsify history.
#   email_send_log — the scheduled-email dedup ledger; rewinding it would
#       re-send already-sent advance emails.
#   cluster/perf tables — operational churn, meaningless to restore.
RESTORE_BLOCKED = {
    'users', 'user_pending_registration',
    'app_sessions', 'active_sessions', 'user_presence', 'password_reset_tokens',
    'gateway_otp_codes', 'ai_sessions', 'session_handoffs',
    # AI job queue + weekly e-mail ledger (3.55.0): rewinding the ledger
    # would re-send a week's summary; queue rows are transient work.
    'ai_jobs', 'ai_weekly_email_log',
    # Daily security rundown ledger (3.103.0): a rewind would mail a day twice.
    'security_rundown_log',
    'audit_log', 'email_send_log', 'email_outbox_log', 'export_log',
    'email_messages', 'email_message_attachments',
    'cluster_instances', 'rate_limits', 'perf_page_stats', 'perf_slow_queries',
    'perf_hourly_stats', 'perf_request_log',
    'file_migration_runs',
    # Private conversations (chat_module, 3.47.0)
    'chat_threads', 'chat_participants', 'chat_messages',
    # Each admin's own AI chat (3.96.0)
    'ai_chat_messages',
    # Guest survey comments (3.62.0): a restore writes a before/after image of
    # every row it touches into audit_log, and the rule for this data is that
    # a guest's words never reach the audit log. Undoing a wrong import is
    # Settings → Guest Comments → Import history → Delete, which knows to keep
    # the comments a person assigned or hid by hand; a snapshot rewind does
    # not, and would also resurrect rows pointing at shows that have moved on.
    'guest_comments', 'guest_survey_imports',
}

# Tables this tool never SHOWS, let alone restores (3.47.0): the private
# conversations of chat_module. An admin browsing a backup must not be able
# to read other people's messages or see who writes to whom — they are left
# out of the table list and the diff view refuses them. (They are also in
# RESTORE_BLOCKED, so no restore path can touch them.)
PRIVATE_TABLES = {'chat_threads', 'chat_participants', 'chat_messages', 'ai_chat_messages'}

# The tables of the optional, per-user-access module (projects_module, 3.49.0).
# Private like the conversations above — and, beyond that, UNLISTED: to an
# admin this tool must behave as if these tables did not exist (the module is
# invisible to everyone it was not given to, admins included). So they are
# never in the table list, and the diff / preview / apply paths answer for
# them exactly as they do for a table name that is not in the snapshot —
# never with a "private" or "not restorable" message that would confirm the
# name. A new table of that module MUST be added here (the `pm_` prefix test
# in _unlisted() is only the safety net for one that was forgotten).
UNLISTED_TABLES = {
    'pm_access', 'pm_projects', 'pm_members', 'pm_contacts', 'pm_tasks',
    'pm_task_deps', 'pm_task_alerts', 'pm_comments', 'pm_activity', 'pm_shows',
    'pm_files', 'pm_file_versions', 'pm_budget_lines', 'pm_budget_history',
    'pm_budget_sources', 'pm_notes', 'pm_note_versions', 'pm_markers',
    'pm_task_groups', 'pm_task_assignees', 'pm_teams', 'pm_team_members',
    # Meetings (3.75.0)
    'pm_meeting_series', 'pm_meetings', 'pm_meeting_attendees',
    'pm_meeting_agenda',
    # Budget limits + line worksheets (3.76.0)
    'pm_budget_categories', 'pm_budget_limit_history', 'pm_budget_worksheet_rows',
}
PRIVATE_TABLES |= UNLISTED_TABLES
RESTORE_BLOCKED |= UNLISTED_TABLES

# Rows this tool never shows, counts, diffs or restores, in tables that are
# otherwise inspectable: {table: (column, hidden values)}.
#   notifications / kind 'project' — that module's bell rows carry a task
#       title and a project name for ONE recipient; an admin reading a backup
#       must not see them.
#   ai_jobs / kind 'pm_action_items' (3.75.0) — the AI action-item jobs of
#       the module's meetings. Their payload is ids only and they keep no
#       transcript, but the row itself says that a project meeting asked the
#       AI something; to an admin reading a backup the module's tables do
#       not exist, so neither do these rows.
# The filter sits in the FOUR functions every path reads rows or counts
# through — _scan_pg_dump and _read_pg_dump_table for the snapshot side,
# _live_count and _read_live_table for the live side — so the table list, the
# diff (both sides), restore preview and restore apply all see a table that
# simply does not contain those rows: they can't be listed, counted, compared,
# picked, updated or deleted from here. Never read a table's rows any other way.
ROW_FILTERS = {
    'notifications': ('kind', frozenset({'project'})),
    'ai_jobs': ('kind', frozenset({'pm_action_items'})),
}

# Churny operational tables — sorted to the bottom of the tables list so the
# content tables people actually care about stay on top.
SYSTEM_TABLES = RESTORE_BLOCKED | {
    'notifications', 'advance_reads', 'site_message_views',
    'site_message_dismissals', 'email_send_errors', 'field_alert_state',
    'comment_versions', 'prism_sync_log',
}

# Content child tables included in a per-show restore, in apply order (the
# `shows` row itself always goes first so child inserts have their parent).
# Deliberately EXCLUDES logs/ledgers tied to a show (email_send_log,
# export_log, notifications, audit_log, asset_logs, ai_sessions) — rolling a
# show back should not rewind history of what was sent or done.
SHOW_CHILD_TABLES = [
    'advance_data', 'schedule_rows', 'schedule_meta', 'post_show_notes',
    'show_performances', 'show_comments', 'show_attachments',
    'field_alert_state', 'labor_requests', 'show_labor_billable_items',
    'post_show_labor', 'show_labor_days', 'show_assets',
    'show_external_rentals', 'pdf_submissions', 'form_history',
    'security_signin_names', 'piano_tunings', 'fire_watches', 'spot_captures',
    'show_estimates', 'show_estimate_lines', 'show_external_labor', 'show_budgets',
    'estimate_documents',
]

DIFF_ROW_CAP = 400        # max rows returned per diff bucket
PREVIEW_SAMPLE_CAP = 25   # sample rows shown per table in a restore preview
AUDIT_ROW_CAP = 200       # max per-row audit entries per apply
DISPLAY_VALUE_CAP = 2000  # long values (form_history blobs...) truncated in UI JSON

_SAFE_FILE_RE = re.compile(r'^advance_[0-9_]+\.sql\.gz$')
_SAFE_IDENT_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_$]*$')


# ─── Snapshot files ───────────────────────────────────────────────────────────

def _backup_dir():
    return _d['BACKUP_DIR']


def _snapshot_path(kind, name):
    """Validate (kind, filename) and return the absolute path, or None."""
    if kind not in ('hourly', 'daily'):
        return None
    if not _SAFE_FILE_RE.match(name or ''):
        return None
    path = os.path.join(_backup_dir(), kind, name)
    return path if os.path.isfile(path) else None


def list_snapshots():
    """All snapshot files on THIS server, newest first."""
    out = []
    for kind in ('hourly', 'daily'):
        d = os.path.join(_backup_dir(), kind)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not _SAFE_FILE_RE.match(name):
                continue
            p = os.path.join(d, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            backend = 'postgres'
            out.append({
                'kind': kind,
                'name': name,
                'size': st.st_size,
                'mtime': datetime.fromtimestamp(st.st_mtime),
                'backend': backend,
                'healthy': _quick_health(p, backend),
            })
    out.sort(key=lambda s: s['mtime'], reverse=True)
    return out


# ─── pg_dump plain-format parsing ────────────────────────────────────────────
#
# A plain-format dump is a SQL script. The data lives in COPY blocks:
#
#     COPY theater321.shows (id, name, show_date, ...) FROM stdin;
#     1\tHamilton\t2026-08-01\t...
#     \.
#
# COPY text format is strictly line-based (embedded newlines/tabs in values
# are backslash-escaped), so streaming line-by-line is safe. Primary keys
# appear later as ALTER TABLE ... ADD CONSTRAINT ... PRIMARY KEY (...).

_COPY_RE = re.compile(
    r'^COPY\s+(?:"?([A-Za-z0-9_$]+)"?\.)?"?([A-Za-z0-9_$]+)"?\s*'
    r'\(([^)]*)\)\s+FROM\s+stdin;\s*$'
)
_ALTER_ONLY_RE = re.compile(
    r'^ALTER\s+TABLE\s+ONLY\s+(?:"?([A-Za-z0-9_$]+)"?\.)?"?([A-Za-z0-9_$]+)"?\s*(.*)$',
    re.IGNORECASE,
)
_PKEY_RE = re.compile(
    r'ADD\s+CONSTRAINT\s+\S+\s+PRIMARY\s+KEY\s+\(([^)]*)\)', re.IGNORECASE
)

_COPY_SIMPLE_ESCAPES = {
    '\\': '\\', 'b': '\b', 'f': '\f', 'n': '\n',
    'r': '\r', 't': '\t', 'v': '\v',
}


def _copy_unescape(field):
    """Decode one COPY text-format field. '\\N' (the whole field) is NULL."""
    if field == '\\N':
        return None
    if '\\' not in field:
        return field
    out = []
    i, n = 0, len(field)
    while i < n:
        c = field[i]
        if c != '\\':
            out.append(c)
            i += 1
            continue
        i += 1
        if i >= n:
            out.append('\\')
            break
        e = field[i]
        if e in _COPY_SIMPLE_ESCAPES:
            out.append(_COPY_SIMPLE_ESCAPES[e])
            i += 1
        elif e == 'x':
            j = i + 1
            hexd = ''
            while j < n and len(hexd) < 2 and field[j] in '0123456789abcdefABCDEF':
                hexd += field[j]
                j += 1
            if hexd:
                out.append(chr(int(hexd, 16)))
                i = j
            else:
                out.append('x')
                i += 1
        elif e in '01234567':
            j = i
            octd = ''
            while j < n and len(octd) < 3 and field[j] in '01234567':
                octd += field[j]
                j += 1
            out.append(chr(int(octd, 8)))
            i = j
        else:
            out.append(e)
            i += 1
    return ''.join(out)


def _split_cols(col_list_sql):
    return [c.strip().strip('"') for c in col_list_sql.split(',') if c.strip()]


def _unlisted(table):
    """True for a table this tool must treat as nonexistent (UNLISTED_TABLES)."""
    return table in UNLISTED_TABLES or (table or '').startswith('pm_')


def _row_filter(table, columns):
    """(column index, hidden values) when `table` has rows to hide
    (ROW_FILTERS) and carries the deciding column, else None. A dump from
    before that column existed has no such rows."""
    f = ROW_FILTERS.get(table)
    if not f or f[0] not in columns:
        return None
    return columns.index(f[0]), f[1]


def _live_hidden_sql(table, columns):
    """(' AND-able SQL condition', params) that leaves ROW_FILTERS rows out of
    a live read of `table`, or ('', []). NULL in the deciding column is an
    ordinary row."""
    f = _row_filter(table, columns)
    if not f:
        return '', []
    col = _qi(columns[f[0]])
    return f'({col} IS NULL OR {col} <> ALL(%s))', [sorted(f[1])]


def _iter_dump_lines(path):
    """Yield decoded lines (no trailing newline) of the FIRST gzip member of
    a .sql.gz dump, zcat-style: trailing garbage after a complete gzip stream
    is ignored. Python's gzip module instead raises BadGzipFile on such files
    — and torn backup writes (a second writer or a partial copy landing after
    a complete stream) produced exactly that in the wild, turning perfectly
    recoverable dumps into 500s. pg_dump output is always a single member, so
    reading one member never loses data. A stream that ends before the member
    completes still raises EOFError (truncated / mid-write)."""
    dec = zlib.decompressobj(31)  # 31 = gzip header + max window
    # A bytearray grown in place and searched only in the NEW bytes: a COPY
    # line for a DB-stored file is one line of tens of MB, and re-copying /
    # re-scanning an immutable buffer per 64 KB read was quadratic in it.
    # No newline can sit before `start` (each pass removes everything up to
    # the last newline).
    buf = bytearray()
    with open(path, 'rb') as f:
        while not dec.eof:
            chunk = f.read(1 << 16)
            if not chunk:
                raise EOFError('compressed stream ends mid-member')
            start = len(buf)
            buf += dec.decompress(chunk)
            nl = buf.rfind(b'\n', start)
            if nl < 0:
                continue
            for ln in bytes(buf[:nl]).split(b'\n'):
                yield ln.decode('utf-8', errors='replace')
            del buf[:nl + 1]
    for ln in bytes(buf).split(b'\n') if buf else ():
        yield ln.decode('utf-8', errors='replace')


def _scan_pg_dump(path):
    """One streaming pass: table -> columns/row-count/primary-key."""
    tables = {}
    pending_alter = None  # (schema, table) awaiting its ADD CONSTRAINT line
    it = _iter_dump_lines(path)
    for line in it:
        m = _COPY_RE.match(line)
        if m:
            schema, table = (m.group(1) or 'public'), m.group(2)
            cols = _split_cols(m.group(3))
            hide = _row_filter(table, cols)
            count = 0
            size = 0
            for data_line in it:
                if data_line == '\\.':
                    break
                size += len(data_line)
                if hide:
                    # Hidden rows (ROW_FILTERS) are not even counted: the
                    # table list shows this number next to the live count.
                    fields = data_line.split('\t')
                    if (len(fields) > hide[0]
                            and _copy_unescape(fields[hide[0]]) in hide[1]):
                        continue
                count += 1
            tables[(schema, table)] = {'columns': cols, 'rows': count,
                                       'bytes': size, 'pk': None}
            continue
        am = _ALTER_ONLY_RE.match(line)
        if am:
            rest = am.group(3) or ''
            target = ((am.group(1) or 'public'), am.group(2))
            pm = _PKEY_RE.search(rest)
            if pm:
                if target in tables:
                    tables[target]['pk'] = _split_cols(pm.group(1))
            elif not rest.strip():
                pending_alter = target
            continue
        if pending_alter is not None:
            pm = _PKEY_RE.search(line)
            if pm and pending_alter in tables:
                tables[pending_alter]['pk'] = _split_cols(pm.group(1))
            if line.rstrip().endswith(';'):
                pending_alter = None
    return tables


def _read_pg_dump_table(path, schema, table, keep=None):
    """Stream the dump to one table's COPY block; return (columns, rows).
    Row values are Python strings or None — exactly the COPY text values.
    An UNLISTED table reads as absent and ROW_FILTERS rows are dropped here,
    so no caller can ever hold them. keep = (column, value_str): only rows
    whose column equals it are decoded and returned (per-show restore — so
    one show's restore never holds every show's file bytes)."""
    if _unlisted(table):
        return None, None
    it = _iter_dump_lines(path)
    for line in it:
        m = _COPY_RE.match(line)
        if not m:
            continue
        if (m.group(1) or 'public') != schema or m.group(2) != table:
            # Skip this block's data quickly.
            for data_line in it:
                if data_line == '\\.':
                    break
            continue
        cols = _split_cols(m.group(3))
        hide = _row_filter(table, cols)
        kidx = cols.index(keep[0]) if keep and keep[0] in cols else None
        rows = []
        for data_line in it:
            if data_line == '\\.':
                break
            fields = data_line.split('\t')
            if kidx is not None and (kidx >= len(fields)
                                     or _copy_unescape(fields[kidx]) != keep[1]):
                continue
            row = [_copy_unescape(f) for f in fields]
            if hide and len(row) > hide[0] and row[hide[0]] in hide[1]:
                continue
            rows.append(row)
        return cols, rows
    return None, None


# ─── Snapshot facade + scan cache ─────────────────────────────────────────────

_scan_cache = {}  # (path, mtime, size) -> tables dict
_SCAN_CACHE_MAX = 8


class Snapshot:
    def __init__(self, kind, name):
        self.kind = kind
        self.name = name
        self.path = _snapshot_path(kind, name)
        if self.path is None:
            raise FileNotFoundError(f'unknown snapshot {kind}/{name}')
        self.backend = 'postgres'

    def scan(self):
        st = os.stat(self.path)
        key = (self.path, st.st_mtime, st.st_size)
        hit = _scan_cache.get(key)
        if hit is not None:
            return hit
        try:
            tables = _scan_pg_dump(self.path)
        except _READ_ERRORS as e:
            raise SnapshotReadError(self._read_error_detail(e)) from e
        while len(_scan_cache) >= _SCAN_CACHE_MAX:
            _scan_cache.pop(next(iter(_scan_cache)))
        _scan_cache[key] = tables
        return tables

    def read_table(self, schema, table, keep=None):
        try:
            return _read_pg_dump_table(self.path, schema, table, keep)
        except _READ_ERRORS as e:
            raise SnapshotReadError(self._read_error_detail(e)) from e

    def _read_error_detail(self, e):
        if isinstance(e, (gzip.BadGzipFile, zlib.error)):
            if not _quick_health(self.path, self.backend):
                return ('the file does not start with gzip data. Thus, the damage '
                        'occurred when the system WROTE the file (for example, two processes '
                        'wrote the same backup file, or a copy is not complete)')
            return ('the gzip stream stops in the middle of the file. The damage '
                    'occurred when the system wrote the backup')
        if isinstance(e, EOFError):
            return ('the file stops in the middle of the stream. The file is not complete, or the '
                    'backup job writes it at this time. Try again in 1 minute')
        return f'{type(e).__name__}: {e}'


# Errors that mean "this snapshot file is unreadable", not "our code is wrong".
# gzip.BadGzipFile subclasses OSError, so OSError also covers permission and
# I/O errors on the file itself.
_READ_ERRORS = (OSError, EOFError, zlib.error, UnicodeError)


def _quick_health(path, backend):
    """Cheap magic-byte check used by the list view and error messages.
    Catches corruption at the head of the file only — a stream that breaks
    mid-file still surfaces as a clean SnapshotReadError at scan time."""
    try:
        with open(path, 'rb') as f:
            head = f.read(16)
    except OSError:
        return False
    return head[:2] == b'\x1f\x8b'


# ─── Live-side helpers ────────────────────────────────────────────────────────

def _live_schemas(db):
    """Schemas this app owns on the live side, in search-path order."""
    s = _d['db_adapter'].read_db_settings()
    return [s.get('pg_app_schema') or 'theater321',
            s.get('pg_shared_schema') or 'shared']


def _qi(name):
    if not _SAFE_IDENT_RE.match(name or ''):
        raise ValueError(f'unsafe identifier: {name!r}')
    return f'"{name}"'


def _qtable(db, schema, table):
    return f'{_qi(schema)}.{_qi(table)}'


def _live_tables(db):
    """[(schema, table)] for the app's live schemas."""
    out = []
    for schema in _live_schemas(db):
        rows = db.execute(
            'SELECT table_name FROM information_schema.tables '
            'WHERE table_schema = %s AND table_type = %s ORDER BY table_name',
            (schema, 'BASE TABLE')).fetchall()
        out.extend((schema, r['table_name']) for r in rows)
    return out


def _live_columns(db, schema, table):
    rows = db.execute(
        'SELECT column_name FROM information_schema.columns '
        'WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position',
        (schema, table)).fetchall()
    return [r['column_name'] for r in rows]


def _live_count(db, schema, table):
    """Live row count as this tool shows it — ROW_FILTERS rows not counted."""
    try:
        cond, params = ('', [])
        if table in ROW_FILTERS:
            cond, params = _live_hidden_sql(table, _live_columns(db, schema, table))
        return db.execute(
            f'SELECT COUNT(*) AS n FROM {_qtable(db, schema, table)}'
            + (f' WHERE {cond}' if cond else ''), params or None
        ).fetchone()['n']
    except Exception:
        return None


def _read_live_table(db, schema, table, where_show_id=None):
    """Every live row of a table — or, in per-show mode, only that show's
    rows. Pushing the show filter into SQL matters since 3.1.0: the child
    tables include show_attachments / show_external_rentals, whose BYTEA
    columns can hold every show's files. An UNLISTED table reads as absent
    and ROW_FILTERS rows are left out in SQL (they never leave PostgreSQL)."""
    if _unlisted(table):
        return None, None
    cols = _live_columns(db, schema, table)
    if not cols:
        return None, None
    col_sql = ', '.join(_qi(c) for c in cols)
    show_col = 'id' if table == 'shows' else 'show_id'
    conds, params = [], []
    if where_show_id is not None and show_col in cols:
        conds.append(f'{_qi(show_col)} = %s')
        params.append(where_show_id)
    hidden, hidden_params = _live_hidden_sql(table, cols)
    if hidden:
        conds.append(hidden)
        params += hidden_params
    rows = db.execute(
        f'SELECT {col_sql} FROM {_qtable(db, schema, table)}'
        + (' WHERE ' + ' AND '.join(conds) if conds else ''),
        params or None).fetchall()
    return cols, [[r[c] for c in cols] for r in (dict(row) for row in rows)]


# ─── Value normalization & diffing ────────────────────────────────────────────
#
# Snapshot values from a pg dump are COPY text; live PostgreSQL values are
# Python objects (bool/int/Decimal/datetime/...). Normalize both to the COPY
# text representation before comparing.

def _norm(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return 't' if v else 'f'
    if isinstance(v, datetime):
        # COPY text drops the zeros at the end of the microseconds.
        s = v.isoformat(sep=' ')
        if v.tzinfo is None:
            return s.rstrip('0') if v.microsecond else s
        # … and writes a whole-hour zone as +00.
        head, zone = s[:-6], s[-6:]
        head = head.rstrip('0') if v.microsecond else head
        return head + (zone[:-3] if zone.endswith(':00') else zone)
    if isinstance(v, (date, dt_time)):
        return v.isoformat()
    if isinstance(v, (int, float, Decimal)):
        return str(v)
    if isinstance(v, (bytes, memoryview)):
        return '\\x' + bytes(v).hex()
    return v if isinstance(v, str) else str(v)


def _trunc(v):
    """Display-only truncation for UI JSON — never applied to written values."""
    if isinstance(v, str) and len(v) > DISPLAY_VALUE_CAP:
        return v[:DISPLAY_VALUE_CAP] + f'… [{len(v)} chars total]'
    return v


def _values_equal(a, b):
    """Normalized equality with a numeric fallback so '5', '5.0' and
    Decimal('5.00') don't produce phantom diffs."""
    na, nb = _norm(a), _norm(b)
    if na == nb:
        return True
    if na is None or nb is None:
        return False
    # Numbers only (3.101.0): the live value says what the column is. A TEXT
    # column that changed from '007' to '7' did change.
    if isinstance(b, bool) or not isinstance(b, (int, float, Decimal)):
        return False
    try:
        return Decimal(na) == Decimal(nb)
    except (InvalidOperation, ValueError, ArithmeticError):
        return False


def _pk_for(snap_meta, columns):
    pk = (snap_meta or {}).get('pk')
    if pk and all(c in columns for c in pk):
        return pk
    if 'id' in columns:
        return ['id']
    return None


def _key_of(row_map, pk_cols):
    return json.dumps([_norm(row_map.get(c)) for c in pk_cols])


def _diff_table(snap_cols, snap_rows, live_cols, live_rows, pk_cols):
    """Compare one table. Returns buckets keyed on pk (or on the whole row
    when no usable pk exists — then 'changed' detection is impossible)."""
    common = [c for c in snap_cols if c in live_cols]
    snap_maps = [dict(zip(snap_cols, r)) for r in snap_rows]
    live_maps = [dict(zip(live_cols, r)) for r in live_rows]

    result = {
        'columns': common,
        'snap_only_columns': [c for c in snap_cols if c not in live_cols],
        'live_only_columns': [c for c in live_cols if c not in snap_cols],
        'keyed_by': pk_cols,
        'added': [], 'removed': [], 'changed': [],
        'added_total': 0, 'removed_total': 0, 'changed_total': 0,
        'same_total': 0, 'capped': False,
    }

    if not pk_cols or not all(c in common for c in pk_cols):
        # No stable key — degrade to whole-row set comparison.
        result['keyed_by'] = None
        snap_keys = Counter(json.dumps([_norm(m.get(c)) for c in common]) for m in snap_maps)
        live_keys = Counter(json.dumps([_norm(m.get(c)) for c in common]) for m in live_maps)
        for k, n in (live_keys - snap_keys).items():
            result['added_total'] += n
            if len(result['added']) < DIFF_ROW_CAP:
                result['added'].append({'key': None, 'row': {
                    c: _trunc(v) for c, v in zip(common, json.loads(k))}})
        for k, n in (snap_keys - live_keys).items():
            result['removed_total'] += n
            if len(result['removed']) < DIFF_ROW_CAP:
                result['removed'].append({'key': None, 'row': {
                    c: _trunc(v) for c, v in zip(common, json.loads(k))}})
        result['same_total'] = sum((snap_keys & live_keys).values())
        result['capped'] = (result['added_total'] > len(result['added'])
                            or result['removed_total'] > len(result['removed']))
        return result

    snap_by_key, live_by_key = {}, {}
    for m in snap_maps:
        snap_by_key[_key_of(m, pk_cols)] = m
    for m in live_maps:
        live_by_key[_key_of(m, pk_cols)] = m

    def _display(m):
        return {c: _trunc(_norm(m.get(c))) for c in common}

    for k, m in live_by_key.items():
        if k not in snap_by_key:
            result['added_total'] += 1
            if len(result['added']) < DIFF_ROW_CAP:
                result['added'].append({'key': k, 'row': _display(m)})
    for k, m in snap_by_key.items():
        if k not in live_by_key:
            result['removed_total'] += 1
            if len(result['removed']) < DIFF_ROW_CAP:
                result['removed'].append({'key': k, 'row': _display(m)})
            continue
        lm = live_by_key[k]
        fields = [{'column': c, 'live': _trunc(_norm(lm.get(c))),
                   'snapshot': _trunc(_norm(m.get(c)))}
                  for c in common if not _values_equal(m.get(c), lm.get(c))]
        if fields:
            result['changed_total'] += 1
            if len(result['changed']) < DIFF_ROW_CAP:
                result['changed'].append({
                    'key': k,
                    'pk': {c: _norm(m.get(c)) for c in pk_cols},
                    'fields': fields,
                })
        else:
            result['same_total'] += 1
    result['capped'] = (result['added_total'] > len(result['added'])
                        or result['removed_total'] > len(result['removed'])
                        or result['changed_total'] > len(result['changed']))
    return result


# ─── Restore planning ─────────────────────────────────────────────────────────

def _restore_allowed(db, snap):
    """(ok, reason) — global preconditions for any write-back. Every snapshot
    is a PostgreSQL dump and the live side is always PostgreSQL, so there is
    currently nothing to refuse; kept as the single hook for future rails."""
    return True, None


def _plan_table(db, snap, schema, table, restore_keys=None, delete_keys=None,
                where_show_id=None):
    """Build the per-table portion of a restore plan.

    restore_keys / delete_keys: explicit key lists from the diff view
    (None = none). where_show_id: per-show mode — make live rows for that
    show match the snapshot's (upsert all snapshot rows, delete live-only).
    """
    # An UNLISTED table gets the very answer an unknown table name gets.
    meta = None if _unlisted(table) else snap.scan().get((schema, table))
    if meta is None:
        return None, f'table {table} is not in the snapshot'
    keep = None
    if where_show_id is not None:
        # Filter while streaming (the Python filter below stays as a backstop).
        keep = ('id' if table == 'shows' else 'show_id', str(where_show_id))
    snap_cols, snap_rows = snap.read_table(schema, table, keep)
    live_cols = _live_columns(db, schema, table)
    if not live_cols:
        return None, f'table {table} is not in the live database'
    _, live_rows = _read_live_table(db, schema, table, where_show_id)
    pk_cols = _pk_for(meta, [c for c in snap_cols if c in live_cols])
    if not pk_cols:
        return None, f'table {table} has no primary key that the system can use'

    common = [c for c in snap_cols if c in live_cols]
    snap_maps = {}
    live_maps = {}
    for r in snap_rows:
        m = dict(zip(snap_cols, r))
        if where_show_id is not None and not _values_equal(m.get('show_id' if table != 'shows' else 'id'), where_show_id):
            continue
        snap_maps[_key_of(m, pk_cols)] = m
    for r in live_rows:
        m = dict(zip(live_cols, r))
        if where_show_id is not None and not _values_equal(m.get('show_id' if table != 'shows' else 'id'), where_show_id):
            continue
        live_maps[_key_of(m, pk_cols)] = m

    if where_show_id is not None:
        restore_keys = list(snap_maps.keys())
        delete_keys = [k for k in live_maps if k not in snap_maps]

    entry = {'schema': schema, 'table': table, 'pk': pk_cols, 'columns': common,
             'inserts': [], 'updates': [], 'deletes': []}

    restore_set = set(restore_keys or [])
    for k in (restore_keys or []):
        sm = snap_maps.get(k)
        if sm is None:
            return None, f'row {k} is not in the snapshot view of {table}'
        row = {c: sm.get(c) for c in common}
        lm = live_maps.get(k)
        if lm is None:
            entry['inserts'].append({'key': k, 'row': row})
        else:
            fields = [c for c in common
                      if c not in pk_cols and not _values_equal(sm.get(c), lm.get(c))]
            if fields:
                entry['updates'].append({
                    'key': k,
                    'pk': {c: _norm(sm.get(c)) for c in pk_cols},
                    'row': row,
                    'set_columns': fields,
                    'before': {c: _norm(lm.get(c)) for c in common},
                })

    for k in (delete_keys or []):
        lm = live_maps.get(k)
        if lm is None:
            continue  # already gone — nothing to do
        if k in restore_set:
            return None, f'row {k} in {table} has a restore mark and a delete mark'
        entry['deletes'].append({
            'key': k,
            'pk': {c: _norm(lm.get(c)) for c in pk_cols},
            'before': {c: _norm(lm.get(c)) for c in common},
        })

    return entry, None


def _plan_hash(tables):
    canon = json.dumps(tables, sort_keys=True, default=str)
    return hashlib.sha256(canon.encode('utf-8')).hexdigest()


def _drop_missing_refs(db, tables):
    """Take values out of the plan that point at a record which is no longer
    in the live database (a deleted user, position, asset type). A column that
    can be empty is set to NULL; else its row stays out of the plan, and so do
    the rows that need that row. Returns the warnings for the preview."""
    nulled, left_out = Counter(), {}
    changed = True
    while changed:
        changed = False
        for t in tables:
            for fk in db.execute(
                    """SELECT a.attname AS col, a.attnotnull AS needed, n2.nspname AS schema,
                              c2.relname AS tbl, a2.attname AS key,
                              format_type(a2.atttypid, a2.atttypmod) AS typ
                         FROM pg_constraint k
                         JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
                         JOIN pg_class c2 ON c2.oid = k.confrelid
                         JOIN pg_namespace n2 ON n2.oid = c2.relnamespace
                         JOIN pg_attribute a2 ON a2.attrelid = c2.oid AND a2.attnum = k.confkey[1]
                        WHERE k.contype = 'f' AND cardinality(k.conkey) = 1
                          AND k.conrelid = to_regclass(%s) ORDER BY a.attnum""",
                    (f'{_qi(t["schema"])}.{_qi(t["table"])}',)).fetchall():
                col = fk['col']
                rows = [(kind, r) for kind in ('inserts', 'updates') for r in t[kind]
                        if r['row'].get(col) is not None
                        and (kind == 'inserts' or col in r['set_columns'])]
                want = {r['row'][col] for _, r in rows}
                want -= {i['row'].get(fk['key']) for o in tables for i in o['inserts']
                         if (o['schema'], o['table']) == (fk['schema'], fk['tbl'])}
                if not want:
                    continue
                want -= {_norm(x['v']) for x in db.execute(
                    f'SELECT {_qi(fk["key"])} AS v FROM {_qi(fk["schema"])}.{_qi(fk["tbl"])} '
                    f'WHERE {_qi(fk["key"])} = ANY(%s::{fk["typ"]}[])', (sorted(want),)).fetchall()}
                for kind, r in rows:
                    if r['row'][col] not in want:
                        continue
                    if fk['needed']:
                        t[kind].remove(r)
                        left_out.setdefault((t['table'], col), []).append(', '.join(map(str, json.loads(r['key']))))
                        changed = True
                        continue
                    r['row'][col] = None
                    if kind == 'inserts' or r['before'].get(col) is not None:
                        nulled[(t['table'], col)] += 1
                        continue
                    r['set_columns'].remove(col)        # empty in the live row too
                    if not r['set_columns']:
                        t[kind].remove(r)
    return ([f'{table}.{col}: {n} row(s) refer to a record that is not in the live database. '
             'The restore makes this value empty.' for (table, col), n in nulled.items()]
            + [f'{table}.{col}: {len(keys)} row(s) need a record that is not in the live database. '
               f'The restore does not include these rows: {", ".join(keys[:20])}'
               + (' …' if len(keys) > 20 else '.') for (table, col), keys in left_out.items()])


def _build_plan(db, snap, payload):
    """Shared by preview and apply so what was previewed is what runs.
    Returns (plan, error). plan = {'tables': [...], 'hash': ..., 'mode': ...}"""
    mode = payload.get('mode')
    tables = []

    if mode == 'rows':
        schema = payload.get('schema') or ''
        table = payload.get('table') or ''
        if not _SAFE_IDENT_RE.match(table) or not _SAFE_IDENT_RE.match(schema):
            return None, 'invalid table'
        if schema not in _live_schemas(db):
            # Same answer as an unknown table: the dump holds every schema
            # in the database, this tool only acts on this app's.
            return None, f'table {table} is not in the snapshot'
        # (An UNLISTED table falls through to _plan_table's "not present in
        # snapshot" — saying "not restorable" would confirm that it exists.)
        if table in RESTORE_BLOCKED and not _unlisted(table):
            return None, f'the system cannot restore table {table} from snapshots'
        restore_keys = payload.get('restore') or []
        delete_keys = payload.get('delete') or []
        if not restore_keys and not delete_keys:
            return None, 'nothing selected'
        if not all(isinstance(k, str) for k in restore_keys + delete_keys):
            return None, 'the row keys are not correct'
        entry, err = _plan_table(db, snap, schema, table,
                                 restore_keys=restore_keys, delete_keys=delete_keys)
        if err:
            return None, err
        tables.append(entry)

    elif mode == 'show':
        try:
            show_id = int(payload.get('show_id'))
        except (TypeError, ValueError):
            return None, 'invalid show_id'
        scan = snap.scan()
        shows_key = _snapshot_shows_key(scan)
        if shows_key is None:
            return None, 'the snapshot has no shows table'
        schema = shows_key[0]
        entry, err = _plan_table(db, snap, schema, 'shows', where_show_id=show_id)
        if err:
            return None, err
        # Refuse to plan against a show id that exists in neither place.
        snap_has = bool(entry['inserts'] or entry['updates']) or _snapshot_has_show(snap, schema, show_id)
        if not snap_has:
            return None, f'show {show_id} is not in this snapshot'
        tables.append(entry)
        snap_tables = {t for (_, t) in scan}
        live = {t for (_, t) in _live_tables(db)}
        for child in SHOW_CHILD_TABLES:
            if child not in snap_tables or child not in live:
                continue
            centry, cerr = _plan_table(db, snap, schema, child, where_show_id=show_id)
            if cerr:
                return None, f'{child}: {cerr}'
            if centry['inserts'] or centry['updates'] or centry['deletes']:
                tables.append(centry)
    else:
        return None, 'unknown mode'

    warnings = _drop_missing_refs(db, tables)
    total = sum(len(t['inserts']) + len(t['updates']) + len(t['deletes'])
                for t in tables)
    if total == 0:
        return None, ' '.join(warnings) or 'nothing to change. The live data is the same as the snapshot'
    plan = {'mode': mode, 'tables': tables, 'hash': _plan_hash(tables),
            'total_changes': total, 'warnings': warnings}
    return plan, None


def _snapshot_shows_key(scan):
    """(schema, 'shows') of THIS app's shows table in the dump, or None. The
    dump holds every schema in the database (a sister app may have its own
    'shows'), so never take the first one found."""
    for schema in _live_schemas(None):
        if (schema, 'shows') in scan:
            return (schema, 'shows')
    return None


def _snapshot_has_show(snap, schema, show_id):
    cols, rows = snap.read_table(schema, 'shows', ('id', str(show_id)))
    if not cols or 'id' not in cols:
        return False
    idx = cols.index('id')
    return any(_values_equal(r[idx], show_id) for r in rows)


# ─── Restore apply ────────────────────────────────────────────────────────────

_HEX_BYTES_RE = re.compile(r'\\x(?:[0-9a-fA-F]{2})*')


def _audit_copy(row):
    """A row for the audit log: file bytes as a size, never as data."""
    return {k: (f'(file, {(len(v) - 2) // 2} bytes)'
                if isinstance(v, str) and v.startswith('\\x') and _HEX_BYTES_RE.fullmatch(v) else v)
            for k, v in (row or {}).items()}


def _apply_plan(db, plan, snap):
    """Execute a plan inside the caller's transaction. Raises on any anomaly
    (caller rolls back). Returns per-table counts for the response."""
    log_audit = _d['log_audit']
    audit_rows_logged = 0
    counts = []

    # Deletes first, children before parents: a parent's delete cascades to
    # its children, and a row that was deleted and made again since the
    # snapshot holds the unique key its old copy needs (3.101.0).
    for t in reversed(plan['tables']):
        schema, table, pk_cols = t['schema'], t['table'], t['pk']
        q = _qtable(db, schema, table)
        pk_where = ' AND '.join(f'{_qi(c)} = %s' for c in pk_cols)
        for de in t['deletes']:
            cur = db.execute(f'DELETE FROM {q} WHERE {pk_where}',
                             [de['pk'][c] for c in pk_cols])
            if cur.rowcount != 1:
                raise RuntimeError(
                    f'{table}: delete matched {cur.rowcount} rows for key '
                    f'{de["key"]} — data changed underneath, aborting')
            if audit_rows_logged < AUDIT_ROW_CAP:
                log_audit(db, 'SNAPSHOT_ROW_DELETE', 'snapshot_restore',
                          entity_id=de['key'],
                          show_id=plan.get('show_id'),
                          before=_audit_copy(de['before']),
                          detail=f'{table}: removed (row absent in '
                                 f'{snap.kind}/{snap.name})')
                audit_rows_logged += 1

    for t in plan['tables']:
        schema, table, pk_cols = t['schema'], t['table'], t['pk']
        q = _qtable(db, schema, table)
        pk_where = ' AND '.join(f'{_qi(c)} = %s' for c in pk_cols)

        for u in t['updates']:
            set_cols = u['set_columns']
            sql = (f'UPDATE {q} SET '
                   + ', '.join(f'{_qi(c)} = %s' for c in set_cols)
                   + f' WHERE {pk_where}')
            params = [u['row'][c] for c in set_cols] + [u['pk'][c] for c in pk_cols]
            cur = db.execute(sql, params)
            if cur.rowcount != 1:
                raise RuntimeError(
                    f'{table}: update matched {cur.rowcount} rows for key '
                    f'{u["key"]} — data changed underneath, aborting')
            if audit_rows_logged < AUDIT_ROW_CAP:
                log_audit(db, 'SNAPSHOT_ROW_UPDATE', 'snapshot_restore',
                          entity_id=u['key'],
                          show_id=plan.get('show_id'),
                          before=_audit_copy(u['before']), after=_audit_copy(u['row']),
                          detail=f'{table}: restored from {snap.kind}/{snap.name}')
                audit_rows_logged += 1

        cols = t['columns']
        for ins in t['inserts']:
            col_sql = ', '.join(_qi(c) for c in cols)
            ph = ', '.join('%s' for _ in cols)
            db.execute(f'INSERT INTO {q} ({col_sql}) VALUES ({ph})',
                       [ins['row'][c] for c in cols])
            if audit_rows_logged < AUDIT_ROW_CAP:
                log_audit(db, 'SNAPSHOT_ROW_INSERT', 'snapshot_restore',
                          entity_id=ins['key'],
                          show_id=plan.get('show_id'),
                          after=_audit_copy(ins['row']),
                          detail=f'{table}: restored from {snap.kind}/{snap.name}')
                audit_rows_logged += 1

        # Re-sync the id sequence so resurrected rows can't collide with
        # future inserts. setval(NULL, ...) is a no-op (strict), so tables
        # without a serial id are safe.
        if t['inserts'] and 'id' in cols:
            db.execute(
                f"SELECT setval(pg_get_serial_sequence('{schema}.{table}', 'id'), "
                f"GREATEST((SELECT COALESCE(MAX(id), 0) FROM {q}), 1))")

        counts.append({'table': table,
                       'inserted': len(t['inserts']),
                       'updated': len(t['updates']),
                       'deleted': len(t['deletes'])})
    return counts, audit_rows_logged


# ─── Views ────────────────────────────────────────────────────────────────────

def _json_error(msg, status=400):
    return jsonify({'success': False, 'error': msg}), status


def _snapshot_read_error(snap, e):
    return _json_error(f'The system cannot read {snap.kind}/{snap.name}: {e}.', 422)


def _open_snapshot_or_error():
    if request.method == 'POST':
        payload = json_obj()
        kind, name = payload.get('kind'), payload.get('name')
    else:
        kind, name = request.args.get('kind'), request.args.get('name')
    try:
        return Snapshot(kind or '', name or ''), None
    except (FileNotFoundError, ValueError):
        return None, _json_error('The snapshot is not on this server. Each server '
                                 'has its own snapshots, and old snapshots are deleted.', 404)


def _page_view():
    return render_template(
        'snapshots.html',
        snapshots=list_snapshots(),
        now=datetime.now(),
        user=_d['get_current_user'](),
    )


def _tables_view():
    snap, err = _open_snapshot_or_error()
    if err:
        return err
    db = _d['get_db']()
    try:
        scan = snap.scan()
        live = _live_tables(db)
        live_set = set(live)
        schemas = set(_live_schemas(db))
        keys = sorted(set(k for k in scan if k[0] in schemas) | live_set,
                      key=lambda k: (k[1] in SYSTEM_TABLES, k[0], k[1]))
        ok, reason = _restore_allowed(db, snap)
        tables = []
        for (schema, table) in keys:
            if table in PRIVATE_TABLES or _unlisted(table):
                continue
            meta = scan.get((schema, table))
            in_live = (schema, table) in live_set
            tables.append({
                'schema': schema,
                'table': table,
                'snap_rows': meta['rows'] if meta else None,
                'live_rows': _live_count(db, schema, table) if in_live else None,
                'in_snapshot': meta is not None,
                'in_live': in_live,
                'system': table in SYSTEM_TABLES,
                'restorable': (ok and meta is not None and in_live
                               and table not in RESTORE_BLOCKED),
            })
        warnings = []
        if not ok and reason and reason not in warnings:
            warnings.append(reason)
        return jsonify({'success': True, 'tables': tables, 'warnings': warnings,
                        'restore_ok': ok})
    except SnapshotReadError as e:
        return _snapshot_read_error(snap, e)
    finally:
        db.close()


# Snapshot-side COPY text a diff may load (a DB-stored file table holds every
# show's files, hex-encoded at about 2x their size).
_DIFF_MAX_SNAPSHOT_BYTES = 256 << 20


def _diff_view():
    snap, err = _open_snapshot_or_error()
    if err:
        return err
    schema = request.args.get('schema') or ''
    table = request.args.get('table') or ''
    if not _SAFE_IDENT_RE.match(schema) or not _SAFE_IDENT_RE.match(table):
        return _json_error('The table is not correct.')
    if _unlisted(table) or schema not in _live_schemas(None):
        # Word for word the answer for a table that isn't in the snapshot.
        return _json_error('The table is not in the snapshot.', 404)
    if table in PRIVATE_TABLES:
        return _json_error('This table has private conversations. You cannot examine it.', 403)
    try:
        meta = snap.scan().get((schema, table))
    except SnapshotReadError as e:
        return _snapshot_read_error(snap, e)
    if meta is None:
        return _json_error('The table is not in the snapshot.', 404)
    db = _d['get_db']()
    try:
        live_n = _live_count(db, schema, table)
        if (meta['rows'] or 0) + (live_n or 0) > 500_000:
            return _json_error('This table is too large to compare in memory '
                               f'({meta["rows"]:,} snapshot + {live_n:,} live '
                               'rows). Use SQL tools to examine it.')
        if (meta.get('bytes') or 0) > _DIFF_MAX_SNAPSHOT_BYTES:
            return _json_error('This table is too large to compare in memory '
                               f'({meta["bytes"] // (1 << 20):,} MB in the '
                               'snapshot, most of it file data). Use SQL tools to examine it.')
        snap_cols, snap_rows = snap.read_table(schema, table)
        live_cols = _live_columns(db, schema, table)
        if not live_cols:
            return _json_error('The table is not in the live database.', 404)
        _, live_rows = _read_live_table(db, schema, table)
        pk_cols = _pk_for(meta, [c for c in snap_cols if c in live_cols])
        diff = _diff_table(snap_cols, snap_rows, live_cols, live_rows, pk_cols)
        ok, _reason = _restore_allowed(db, snap)
        diff['restorable'] = ok and table not in RESTORE_BLOCKED
        diff['blocked'] = table in RESTORE_BLOCKED
        return jsonify({'success': True, 'diff': diff})
    except SnapshotReadError as e:
        return _snapshot_read_error(snap, e)
    finally:
        db.close()


def _shows_view():
    """Shows present in the snapshot, flagged with live existence — feeds the
    per-show restore picker (includes shows since deleted from live)."""
    snap, err = _open_snapshot_or_error()
    if err:
        return err
    try:
        scan = snap.scan()
        shows_key = _snapshot_shows_key(scan)
        if shows_key is None:
            return _json_error('The snapshot has no shows table.', 404)
        cols, rows = snap.read_table(*shows_key)
    except SnapshotReadError as e:
        return _snapshot_read_error(snap, e)
    if not cols:
        return _json_error('The system cannot read the shows from the snapshot.', 500)
    idx = {c: i for i, c in enumerate(cols)}
    db = _d['get_db']()
    try:
        live_ids = {str(r['id']) for r in db.execute('SELECT id FROM shows').fetchall()}
    finally:
        db.close()
    shows = []
    for r in rows:
        sid = _norm(r[idx['id']]) if 'id' in idx else None
        shows.append({
            'id': sid,
            'name': _norm(r[idx['name']]) if 'name' in idx else '',
            'show_date': _norm(r[idx['show_date']]) if 'show_date' in idx else '',
            'status': _norm(r[idx['status']]) if 'status' in idx else '',
            'exists_live': sid in live_ids,
        })
    shows.sort(key=lambda s: (s['show_date'] or ''), reverse=True)
    return jsonify({'success': True, 'shows': shows, 'schema': shows_key[0]})


def _preview_summary(plan):
    """Trim a plan to what the confirm dialog needs to show."""
    tables = []
    for t in plan['tables']:
        tables.append({
            'table': t['table'],
            'inserts': len(t['inserts']),
            'updates': len(t['updates']),
            'deletes': len(t['deletes']),
            'sample_inserts': [
                {c: _trunc(_norm(v)) for c, v in i['row'].items()}
                for i in t['inserts'][:PREVIEW_SAMPLE_CAP]],
            'sample_updates': [{
                'pk': u['pk'],
                'fields': [{'column': c, 'live': _trunc(u['before'].get(c)),
                            'snapshot': _trunc(_norm(u['row'].get(c)))}
                           for c in u['set_columns']],
            } for u in t['updates'][:PREVIEW_SAMPLE_CAP]],
            'sample_deletes': [
                {c: _trunc(v) for c, v in d['before'].items()}
                for d in t['deletes'][:PREVIEW_SAMPLE_CAP]],
        })
    warnings = list(plan['warnings'])
    for t in plan['tables']:
        if t['table'] == 'shows' and t['deletes']:
            warnings.append('This plan DELETES a shows row. The system also deletes all of its child '
                            'data.')
        if t['table'] == 'show_attachments' and t['inserts']:
            warnings.append('A restore of show_attachments rows restores only the '
                            'database records. If the files '
                            'are not on the disk, those links do not work.')
    return {'mode': plan['mode'], 'hash': plan['hash'],
            'total_changes': plan['total_changes'], 'tables': tables,
            'warnings': warnings}


def _preview_view():
    payload = json_obj()
    snap, err = _open_snapshot_or_error()
    if err:
        return err
    db = _d['get_db']()
    try:
        ok, reason = _restore_allowed(db, snap)
        if not ok:
            return _json_error(reason, 409)
        plan, perr = _build_plan(db, snap, payload)
        if perr:
            return _json_error(perr)
        return jsonify({'success': True, 'preview': _preview_summary(plan)})
    except SnapshotReadError as e:
        return _snapshot_read_error(snap, e)
    finally:
        db.close()


def _apply_view():
    payload = json_obj()
    expected_hash = payload.get('hash') or ''
    snap, err = _open_snapshot_or_error()
    if err:
        return err
    db = _d['get_db']()
    try:
        ok, reason = _restore_allowed(db, snap)
        if not ok:
            return _json_error(reason, 409)
        plan, perr = _build_plan(db, snap, payload)
        if perr:
            return _json_error(perr)
        if plan['hash'] != expected_hash:
            return _json_error('The data changed after the preview. The system wrote '
                               'nothing. Do the preview again.',
                               409)
        if payload.get('mode') == 'show':
            plan['show_id'] = payload.get('show_id')
        try:
            counts, audited = _apply_plan(db, plan, snap)
            _d['log_audit'](
                db, 'SNAPSHOT_RESTORE', 'snapshot_restore',
                entity_id=f'{snap.kind}/{snap.name}',
                show_id=plan.get('show_id'),
                detail=json.dumps({
                    'mode': plan['mode'],
                    'snapshot': f'{snap.kind}/{snap.name}',
                    'counts': counts,
                    'rows_audited': audited,
                    'rows_total': plan['total_changes'],
                }, default=str))
            db.commit()
        except Exception as e:
            db.rollback()
            _d['app'].logger.exception('snapshot restore failed')
            if isinstance(e, ForeignKeyViolation):
                col = re.search(r'\((\w+)\)=', e.diag.message_detail or '')
                return _json_error('The restore failed and the system undid all changes. A row in '
                                   f'{e.diag.table_name} refers to a record that is not in the live '
                                   f'database (column {col.group(1) if col else "not known"}).', 409)
            return _json_error('The restore failed and the system undid all changes. '
                               'Refer to the server log for more data.', 500)
        syslog = _d.get('syslog_logger')
        if syslog:
            syslog.info(f'SNAPSHOT_RESTORE mode={plan["mode"]} '
                        f'snapshot={snap.kind}/{snap.name} '
                        f'changes={plan["total_changes"]}')
        return jsonify({'success': True, 'counts': counts,
                        'total_changes': plan['total_changes']})
    except SnapshotReadError as e:
        return _snapshot_read_error(snap, e)
    finally:
        db.close()


# ─── Registration ─────────────────────────────────────────────────────────────

def register(app, **deps):
    """
    Wire the module into the Flask app. `deps` must provide:
      get_db, get_current_user, admin_required, log_audit, db_adapter,
      BACKUP_DIR — and optionally syslog_logger.
    Called once from app.py; everything else in this file is self-contained.
    """
    _d.update(deps, app=app)
    admin = deps['admin_required']

    app.add_url_rule('/admin/snapshots', 'snapshots_page', admin(_page_view))
    app.add_url_rule('/admin/snapshots/api/tables', 'snapshots_tables',
                     admin(_tables_view))
    app.add_url_rule('/admin/snapshots/api/diff', 'snapshots_diff',
                     admin(_diff_view))
    app.add_url_rule('/admin/snapshots/api/shows', 'snapshots_shows',
                     admin(_shows_view))
    app.add_url_rule('/admin/snapshots/api/preview', 'snapshots_preview',
                     admin(_preview_view), methods=['POST'])
    app.add_url_rule('/admin/snapshots/api/apply', 'snapshots_apply',
                     admin(_apply_view), methods=['POST'])
