# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""Projects (3.49.0) — the document half: budgets with sources, files with
versions, notes with history, and the executive-summary PDF.

SANDBOXED like its sibling: never imports app.py. projects_module.register()
imports this file and calls `register(app, core)`; everything from app.py
arrives through `core.d` (the deps dict) and every route uses the sibling's
conventions — `@core.wrap` views taking (db, uid, pid, …), `core.ctx()` as
the one door to a project (lock=True on EVERY write), then
writes → `core.touch` → `core.activity` → commit → `core.syslog`.

The rules this file protects (they are the point of the feature)
- PRIVATE. Nothing a person typed or uploaded reaches a log line, the audit
  log or a URL: `core.syslog` writes verbs + integer ids, failures are logged
  by exception TYPE only (`core.log_failure`), generated filenames carry ids
  (`project_summary_<pid>_<date>.pdf`, `project_note_<nid>.pdf`), S3 keys are
  ids. There is NO `log_audit` call in this file.
- EVERY child row is fetched with its project id (`WHERE id = %s AND
  project_id = %s`; versions also `AND file_id = %s`). An id from someone
  else's project is "Not found" (404 for an id in the URL, 400 for one in the
  request body) — the same answer as an id that never existed.
- BUDGET VISIBILITY. `ctx(…, 'budget')` answers 404 for a member who may not
  see the budget (they must not learn it has content), and for that member a
  `budget_only` file DOES NOT EXIST: every file read path goes through
  `_file()`, which applies `core.can_see_file_sql(c)`. Budget history lives
  in pm_activity under the entities `budget_line` / `budget_source` ONLY —
  the sibling's readers hide those two — and its detail never holds an
  amount. Activity about a budget-only file uses `budget_source` too.
- BUDGET LIMITS (3.76.0, `_routes_limits`): the overall budget
  (pm_projects.budget_total) and per-category budgets (pm_budget_categories;
  lines keep free-text categories matched trimmed + case-insensitively).
  Every amount write carries `base` (409 {current} on drift) and writes one
  pm_budget_limit_history row — the ONLY place a limit amount is kept;
  activity entity `budget_limit` (hidden like the other budget entities),
  detail without amounts. Forecast = `_line_forecast`, the same rule the
  variance uses. LINE WORKSHEETS (`_routes_worksheet`): rows qty × units ×
  rate (blank qty / units = 1, blank rate = no amount); with
  estimate_from_worksheet the save sets the line's estimate (normal
  pm_budget_history row, "From worksheet") and the line PUT refuses an
  estimate change (409). A save carries the GET's `token` (`_ws_token`:
  every row's content, the flag and the estimate) → 409 {current} on any
  drift, not just changed ids. Category rows / totals carry `by_estimate`
  (`_limit_by_estimate`), the rule `over` uses, so the page's bar and the
  PDF measure the same figure. A position's bill rate (dep `position_rates`) is
  offered only under the crew $ rule and is copied into the row.
- FILES follow CLAUDE.md "File redundancy": the bytes live on
  pm_file_versions (file_store kind `module_files`), every read goes through
  `file_store.read_bytes`, `content_sha256` is the hash of the UNCOMPRESSED
  bytes, deleting is ARCHIVE (gzip the database copy, keep the S3 object) and
  only the owner's purge of an already archived file destroys bytes — S3
  deletes happen AFTER the commit that removed the rows.
- NO TRANSACTION AND NO PROJECT LOCK ACROSS S3, LibreOffice or a parser. An
  upload is three steps: (1) one short transaction stores the row with its
  bytes; (2) with nothing open, the S3 upload; (3) one short conditional
  UPDATE records the key. Text extraction runs afterwards on a worker thread
  with its own connections and ends in a conditional UPDATE.
- A cached PDF preview of an office file is a pm_file_versions row with
  `preview_of` set (version = −source version). It is never a version: every
  list / count / next-version / download query here says
  `preview_of IS NULL`.
- NOTES are HTML typed by a person: sanitized by project_docs on the way IN
  and again whenever they are served or rendered. A save is atomic on the
  note's own `rev` (409 with the current text on a mismatch) and the text it
  replaces is kept as a version first.
- A MEETING's notes (3.75.0) are an ordinary pm_notes row with meeting_id
  set: every member may write them, viewers included (ctx 'contribute' —
  `_note_write_ctx` picks the level from the note), the notes route refuses
  to delete them (409: delete the meeting), and they are listed with the
  other notes (meeting_id / meeting_title / meeting_date). The only
  attribute the sanitizer keeps besides a link's is data-task="<id>" (the
  "Make task" line marker; pm_tasks.meeting_id is the real link).
- GETs never lock, never bump a rev and never write — with one sanctioned
  exception: preview.pdf stores the converted PDF so LibreOffice runs once.
- INVOICE / QUOTE (Budget tab, `_routes_invoice`): read-only, ctx 'budget'.
  Options in a URL are ids, dates and enums only; the free text printed on
  the paper comes ONLY from the body of a POST of invoice.pdf (that POST
  writes nothing, so it takes no lock). Show money only via `show_figures`.
"""

import gzip
import hashlib
import json
import math
import queue
import re
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from flask import jsonify, make_response, render_template, request
from markupsafe import Markup
from werkzeug.utils import secure_filename

import app_config
import project_docs

core = None             # the namespace projects_module.register() built (set by register)

_NOT_FOUND = 'Not found.'
_TOO_LONG = 'This note is too long.'
_NO_PREVIEW = 'No preview available.'
_NO_SUCH_FILE = 'That file is not on this project.'
_NOTE_PDF_MAX_TAGS = 24_000      # see pm_note_pdf (≈ 12,000 elements, a few seconds)
# 60 characters with no break opportunity; an entity (&amp; &#39; …) counts
# as ONE character, so it is never split and can't hide a long run.
_LONG_RUN = re.compile(r'(?:[^\s<>&]|&#?\w{1,10};){60}(?=[^\s<>&]|&#?\w{1,10};)')
_TEXT_SPAN = re.compile(r'>([^<]+)')

_WS_OWNS_ESTIMATE = ('This estimate comes from its worksheet. Edit the worksheet, '
                     'or turn it off.')
_WS_NUM_MAX = 1e9               # a worksheet quantity / unit count
_CATEGORIES_MAX = 200           # budget category rows per project
_MONEY = (('estimate', 'Estimate'), ('committed', 'Committed'), ('actual', 'Actual'))
# (column, cap key in core.caps, label, single line)
_LINE_TEXT = (('category', 'short', 'Category', True),
              ('description', 'long', 'Description', True),
              ('notes', 'long', 'Notes', False))

_TEXT_PREVIEW = 20000           # characters of a file's text sent with its detail
_MAX_VERSIONS = 200             # real versions kept for one file
_NOTE_VERSIONS = 50             # earlier texts kept for one note
_NOTE_VERSION_GAP = '10 minutes'   # one person's typing cuts a version this often
_HISTORY_MAX = 200
_PREVIEW_CACHE_MAX = 64 * 1024 * 1024
_SIZE_SLACK = 1024 * 1024       # multipart framing around the file itself
# What LibreOffice is asked to convert. Only the EXTENSION is ever handed to
# the converter ('file.docx') — never the person's filename.
_OFFICE_EXTS = frozenset(('doc', 'docx', 'odt', 'rtf', 'ppt', 'pptx', 'odp', 'xls', 'xlsx', 'ods'))
# Stored types a browser may show in place. Everything else is a download.
_INLINE_KINDS = frozenset(('pdf', 'image', 'text'))

_PROJECT_STATUS = {'planning': 'Planning', 'active': 'Active', 'on_hold': 'On hold',
                   'done': 'Done', 'archived': 'Archived'}
_ROLE = {'owner': 'Owner', 'editor': 'Editor', 'viewer': 'Viewer'}
_PDF_LIST_MAX = 40              # rows per table in the summary PDF
_PDF_SHORT_MAX = 10             # … in its short lists (Attention, Next 30 days)
_PDF_ABOUT_MAX = 1500           # the project description printed under the title


# ─── Small helpers ────────────────────────────────────────────────────────────

def _refuse(code, message, **extra):
    return core.Refuse(code, message, **extra)


def _num(v):
    """A stored DOUBLE PRECISION for JSON (None stays None)."""
    return None if v is None else round(float(v), 2)


def _money_text(v):
    """An amount as budget-history text. (pm_budget_history is read only
    through ctx 'budget'; pm_activity never gets an amount.)"""
    return None if v is None else f'{float(v):.2f}'


def _over(estimate, actual):
    return estimate is not None and actual is not None and float(actual) > float(estimate)


def _line_variance(ln):
    """THE budget variance rule — the Budget tab and the Summary PDF both
    print the value computed here, never their own. A line's forecast is
    the larger of what is committed and what is paid so far (money only
    "paid" is not money saved while more is signed for); variance =
    estimate − forecast. None ("—") unless the line has an estimate AND a
    committed or paid amount: with nothing to compare there is no variance."""
    est, fc = ln['estimate'], _line_forecast(ln)
    if est is None or fc is None:
        return None
    return round(est - fc, 2)


def _line_forecast(ln):
    """THE forecast rule (3.76.0, shared by the variance above, the budget
    limits and the Summary PDF): the larger of committed and paid so far;
    None when the line has neither (nothing to forecast from)."""
    com, act = ln['committed'], ln['actual']
    if com is None and act is None:
        return None
    return round(max(com or 0.0, act or 0.0), 2)


def _variance_text(v):
    """'Over by $X' / '$X under' / 'On estimate' / '—' (projects_docs.js
    varianceText() words it the same way)."""
    if v is None:
        return '—'
    if v == 0:
        return 'On estimate'
    return f'Over by {_fmt_money(-v)}' if v < 0 else f'{_fmt_money(v)} under'


def _ext(filename):
    """The lower-case extension, when it is a short plain one."""
    m = re.search(r'\.([A-Za-z0-9]{1,10})$', filename or '')
    return m.group(1).lower() if m else ''


def _clean_filename(raw):
    """The name of an uploaded file as it is STORED (and shown, by
    textContent): the last path segment only, no control / format characters
    (that includes the bidi overrides that make `exe.fdp` read as `pdf.exe`)
    or lone surrogates, whitespace folded, ≤ 200 characters with the
    extension kept. It is never used as a path, an S3 key or — raw — a
    header: downloads go through _header_name()."""
    s = unicodedata.normalize('NFC', str(raw or ''))
    s = s.replace('\\', '/').rsplit('/', 1)[-1]
    s = ''.join(ch if unicodedata.category(ch)[0] != 'C' else ' ' for ch in s)
    s = ' '.join(s.split()).strip(' .')
    if len(s) > 200:
        ext = _ext(s)
        s = (s[:199 - len(ext)].rstrip(' .') + '.' + ext) if ext else s[:200]
    return s or 'file'


def _header_name(filename, vid):
    """An ASCII name for Content-Disposition. secure_filename() drops every
    non-ASCII character, which can leave nothing — or just the extension —
    of a name in another script: then the download is `file_<id>.<ext>`."""
    safe = secure_filename(filename or '')[:150]
    ext = _ext(filename)
    if not safe or (ext and not safe.lower().endswith('.' + ext)):
        safe = f'file_{int(vid)}' + (f'.{ext}' if ext else '')
    return safe


def _fmt_date(v):
    """'Dec 1, 2026' from a date / ISO string (English month names — never
    %b, which follows the server's locale)."""
    if not v:
        return ''
    if isinstance(v, str):
        try:
            v = date.fromisoformat(v[:10])
        except ValueError:
            return ''
    return core.fmt_day(v)


def _fmt_money(v):
    if v is None:
        return '—'
    v = round(float(v), 2)
    return ('−' if v < 0 else '') + f'${abs(v):,.2f}'


def _pct(part, whole):
    """A bar width: an integer 0–100, whatever the numbers are (negative,
    zero, absurdly large, not a number at all)."""
    try:
        part, whole = float(part or 0), float(whole or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    if part != part or whole != whole or part <= 0:     # NaN, or nothing to show
        return 0
    if whole <= 0 or part >= whole:
        return 100
    return int(round(100.0 * part / whole))


def _doc_response(data, ctype, disposition, sandbox=True):
    """Every document this module serves: never cached anywhere, never
    sniffed, and — unless it is a PDF / image shown in place — in a CSP
    sandbox with nothing allowed, so an uploaded file can not act as a page
    of this site whatever it contains."""
    resp = make_response(data)
    resp.headers['Content-Type'] = ctype
    resp.headers['Content-Disposition'] = disposition
    resp.headers['Cache-Control'] = 'private, no-store'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    if sandbox:
        resp.headers['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return resp


def _file_entity(budget_only):
    """pm_activity entity for a file write: a budget-only file's history is
    budget history (hidden from members who may not see the budget)."""
    return 'budget_source' if budget_only else 'file'


def _file_activity(db, c, verb, f_id, budget_only, detail):
    # A budget-only file's rows carry no entity_id: `budget_source` ids are
    # source ids, and a file id there would point at the wrong thing.
    core.activity(db, c, verb, _file_entity(budget_only), None if budget_only else f_id, detail)


# ─── Budget ───────────────────────────────────────────────────────────────────

def _live_line(db, pid, lid, code=404):
    """The live budget line `lid` OF THIS PROJECT (404 for a URL id, 400 for
    one named in a request body)."""
    if code == 400:
        lid = core.to_int(lid, 'Budget line')
    else:
        core.url_id(lid)
    r = db.execute('SELECT * FROM pm_budget_lines WHERE id = %s AND project_id = %s '
                   'AND deleted_at IS NULL', (lid, pid)).fetchone()
    if not r:
        raise _refuse(code, _NOT_FOUND if code == 404 else 'That budget line is not on this project.')
    return r


def _sources(db, pid, line_id=None, source_id=None):
    """SOURCE objects (plus line_id) of this project's LIVE lines. A file
    source is pinned to the version that was current when it was attached:
    `newer_version` says the file has moved on, `file_missing` that the file
    was archived or purged (the line keeps the record that there was one)."""
    sql = """SELECT s.id, s.line_id, s.kind, s.label, s.body, s.url, s.file_id, s.version_id,
                    s.creator_name, s.created_at::timestamptz AS at_tz,
                    f.id AS f_id, f.title AS f_title, f.deleted_at AS f_deleted,
                    f.current_version_id AS f_current,
                    v.id AS v_id, v.kind AS v_kind, v.filename AS v_filename
               FROM pm_budget_sources s
               JOIN pm_budget_lines l ON l.id = s.line_id AND l.project_id = s.project_id
               LEFT JOIN pm_files f ON f.id = s.file_id AND f.project_id = s.project_id
               LEFT JOIN pm_file_versions v ON v.id = s.version_id AND v.file_id = s.file_id
                    AND v.project_id = s.project_id AND v.preview_of IS NULL
              WHERE s.project_id = %s AND l.deleted_at IS NULL"""
    args = [pid]
    if line_id is not None:
        sql += ' AND s.line_id = %s'
        args.append(line_id)
    if source_id is not None:
        sql += ' AND s.id = %s'
        args.append(source_id)
    out = []
    for r in db.execute(sql + ' ORDER BY s.id', args).fetchall():
        is_file = r['kind'] == 'file'
        missing = is_file and (r['f_id'] is None or r['f_deleted'] is not None or r['v_id'] is None)
        out.append({
            'id': r['id'], 'line_id': r['line_id'], 'kind': r['kind'],
            'label': r['label'] or '', 'body': r['body'] or '', 'url': r['url'] or '',
            'file_id': r['f_id'] if is_file else None,
            'version_id': r['version_id'] if is_file else None,
            'file_title': (r['f_title'] or r['v_filename'] or '') if is_file else '',
            'file_kind': (r['v_kind'] or '') if is_file else '',
            'file_missing': bool(missing),
            'newer_version': bool(is_file and not missing and r['f_current'] != r['version_id']),
            'creator': r['creator_name'] or '', 'at': core.ts(r['at_tz'])})
    return out


def _budget(db, pid, lid=None):
    """{lines, totals, by_category} for the project's live lines (or the one
    line `lid`); for the whole project also (3.76.0) `budget_total`,
    `categories` (the budget-limit rows, see _categories) and the limit keys
    in `totals`. A line's task_id reads null while that task is deleted — the
    column keeps it, so restoring the task brings the link back."""
    sql = """SELECT l.id, l.category, l.description, l.estimate, l.committed, l.actual,
                    k.id AS contact_id, t.id AS task_id, l.notes, l.sort_order,
                    COALESCE(l.estimate_from_worksheet, 0) AS from_ws,
                    (SELECT COUNT(*) FROM pm_budget_worksheet_rows w
                      WHERE w.line_id = l.id AND w.project_id = l.project_id) AS ws_count,
                    l.updated_at::timestamptz AS updated_tz
               FROM pm_budget_lines l
               LEFT JOIN pm_tasks t ON t.id = l.task_id AND t.project_id = l.project_id
                    AND t.deleted_at IS NULL
               LEFT JOIN pm_contacts k ON k.id = l.contact_id AND k.project_id = l.project_id
                    AND k.deleted_at IS NULL
              WHERE l.project_id = %s AND l.deleted_at IS NULL"""
    args = [pid]
    if lid is not None:
        sql += ' AND l.id = %s'
        args.append(lid)
    by_line = {}
    for s in _sources(db, pid, line_id=lid):
        by_line.setdefault(s['line_id'], []).append(s)
    lines = []
    for r in db.execute(sql + ' ORDER BY l.sort_order, l.id', args).fetchall():
        lines.append({
            'id': r['id'], 'category': r['category'] or '', 'description': r['description'] or '',
            'estimate': _num(r['estimate']), 'committed': _num(r['committed']),
            'actual': _num(r['actual']), 'contact_id': r['contact_id'], 'task_id': r['task_id'],
            'notes': r['notes'] or '', 'sort_order': r['sort_order'] or 0,
            'over': _over(r['estimate'], r['actual']),
            'worksheet_count': int(r['ws_count'] or 0), 'from_worksheet': bool(r['from_ws']),
            'sources': by_line.get(r['id'], []), 'updated_at': core.ts(r['updated_tz'])})
        lines[-1]['variance'] = _line_variance(lines[-1])
        lines[-1]['forecast'] = _line_forecast(lines[-1])

    def total(rows):
        # Sums are always numbers (an empty column is 0.00); only a single
        # line's own amount can be null ("not entered").
        out = {k: round(sum(x[k] for x in rows if x[k] is not None), 2) for k, _ in _MONEY}
        # Variance of a group = the sum over the lines that HAVE one (see
        # _line_variance), None when none does — a line with only an
        # estimate never reads as money saved. Remaining to pay = what is
        # committed but not paid yet, per line, never negative.
        vs = [x['variance'] for x in rows if x['variance'] is not None]
        out['variance'] = round(sum(vs), 2) if vs else None
        out['variance_lines'] = len(vs)
        out['remaining'] = round(sum(max(x['committed'] - (x['actual'] or 0.0), 0.0)
                                     for x in rows if x['committed'] is not None), 2)
        out['remaining_to_pay'] = out['remaining']
        out['forecast'] = round(sum(x['forecast'] for x in rows if x['forecast'] is not None), 2)
        return out

    cats = {}
    for ln in lines:
        cats.setdefault(ln['category'], []).append(ln)
    out = {'lines': lines, 'totals': total(lines),
           'by_category': [dict(total(rows), category=cat) for cat, rows in cats.items()]}
    if lid is None:
        row = db.execute('SELECT budget_total FROM pm_projects WHERE id = %s', (pid,)).fetchone()
        btotal = _num(row['budget_total']) if row else None
        out['budget_total'] = btotal
        out['categories'] = _categories(db, pid, lines)
        t = out['totals']
        allocated = round(sum(x['budget_amount'] for x in out['categories']
                              if x['budget_amount'] is not None), 2)
        # `remaining` here is the BUDGET remaining (overall budget −
        # forecast, null with no overall budget); what is committed but not
        # paid yet stays in `remaining_to_pay` (and in by_category).
        t.update(budget_total=btotal, allocated=allocated,
                 unallocated=None if btotal is None else round(btotal - allocated, 2),
                 remaining=None if btotal is None else round(btotal - t['forecast'], 2),
                 over=btotal is not None and _limit_over(btotal, t['estimate'], t['forecast'], lines),
                 by_estimate=_limit_by_estimate(lines),
                 over_allocated=btotal is not None and allocated > btotal)
    return out


def _cat_key(name):
    """How a line's free-text category matches a category row: trimmed,
    whitespace folded, case-insensitive (the unique index is lower(name))."""
    return ' '.join((name or '').split()).lower()


def _limit_over(budget, estimate, forecast, rows):
    """Over budget = the forecast is above the budget — or, while nothing on
    those lines is committed or paid yet, the estimate is."""
    if budget is None:
        return False
    if not _limit_by_estimate(rows):
        return forecast > budget
    return estimate > budget


def _limit_by_estimate(rows):
    """True while no line of `rows` has a committed or actual figure (even
    0): budgets are then measured against the estimate. The page's bar and
    the PDF read this flag so they use the same rule as `over`."""
    return not any(x['forecast'] is not None for x in rows)


def _categories(db, pid, lines):
    """The Budget summary's category rows: every pm_budget_categories row
    (sort_order, id) — budgeted or not, with or without lines — then one
    synthetic row (id / budget null) per line category that has no row, then
    'Uncategorized' for lines with no category. Each: {id, name,
    budget_amount, sort_order, estimate, committed, actual, forecast,
    remaining (budget − forecast, null without a budget), lines (count),
    over}."""
    groups, first_name, order = {}, {}, []
    for ln in lines:
        k = _cat_key(ln['category'])
        if k not in groups:
            groups[k], first_name[k] = [], ln['category']
            order.append(k)
        groups[k].append(ln)

    def row(cid, name, budget, sort, rows):
        est = round(sum(x['estimate'] for x in rows if x['estimate'] is not None), 2)
        fc = round(sum(x['forecast'] for x in rows if x['forecast'] is not None), 2)
        return {'id': cid, 'name': name, 'budget_amount': budget, 'sort_order': sort,
                'estimate': est,
                'committed': round(sum(x['committed'] for x in rows if x['committed'] is not None), 2),
                'actual': round(sum(x['actual'] for x in rows if x['actual'] is not None), 2),
                'forecast': fc,
                'remaining': None if budget is None else round(budget - fc, 2),
                'lines': len(rows), 'over': _limit_over(budget, est, fc, rows),
                'by_estimate': _limit_by_estimate(rows)}

    out, seen = [], set()
    for r in db.execute('SELECT id, name, budget_amount, sort_order FROM pm_budget_categories '
                        'WHERE project_id = %s ORDER BY sort_order, id', (pid,)).fetchall():
        k = _cat_key(r['name'])
        seen.add(k)
        out.append(row(r['id'], r['name'], _num(r['budget_amount']), r['sort_order'] or 0,
                       groups.get(k, [])))
    for k in order:
        if k and k not in seen:
            out.append(row(None, first_name[k], None, None, groups[k]))
    if '' in groups:
        out.append(row(None, 'Uncategorized', None, None, groups['']))
        out[-1]['uncategorized'] = True
    return out


def _line_fields(db, pid, body, cur=None):
    """Validated columns present in a create / partial-update body."""
    out = {}
    for k, cap, label, line in _LINE_TEXT:
        if k in body:
            out[k] = core.clean_text(body[k], core.caps[cap], label, line=line)
    if (cur is None or 'description' in out) and not out.get('description'):
        raise _refuse(400, 'Type a description for the line.')
    for k, label in _MONEY:
        if k in body:
            try:
                out[k] = core.money(body[k], label)
            except OverflowError:   # a JSON integer too big to be a float at all
                raise _refuse(400, f'{label} is not a valid amount.')
    # Ids in a body are checked against THIS project (400), never trusted.
    if 'contact_id' in body:
        r = core.live_contact(db, pid, body['contact_id'])
        out['contact_id'] = r['id'] if r else None
    if 'task_id' in body:
        r = core.live_task(db, pid, body['task_id'])
        out['task_id'] = r['id'] if r else None
    return out


def _line_changed(cur, k, v):
    old = cur[k]
    if k in ('estimate', 'committed', 'actual'):
        return _num(old) != v
    if k in ('contact_id', 'task_id'):
        return old != v
    return (old or '') != v


def _budget_alert(db, c, lid, was_over, now_over):
    """The `budget` notification: to the OWNER only, when a line's actual
    goes above its estimate and was not above before. It names no line and no
    amount (title = the fixed text, body = the project) — the link opens the
    line. Back under the estimate (or deleted) → an unread notice is
    withdrawn."""
    if now_over and not was_over:
        owner = core.owner_id(db, c.pid)
        if owner:
            core.notify(db, c.pid, [owner], 'budget', core.link(c.pid, 'budget', line=lid),
                        f'b:{int(lid)}', actor_id=c.uid)
    elif was_over and not now_over:
        core.withdraw(db, c.pid, f'b:{int(lid)}')


def _clean_url(v):
    """A link source: http / https with a host, nothing else. `javascript:`,
    `data:`, a scheme hidden behind whitespace or a control character, and
    scheme-less text are all refused — the client writes this into an href."""
    bad = _refuse(400, 'Links must start with http:// or https://.')
    s = core.clean_text(v, core.caps['url'], 'Link', required=True)
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7f or ch in '<>"\'\\`' for ch in s):
        raise bad
    try:
        parts = urlsplit(s)
        host = parts.hostname
    except ValueError:
        raise bad
    if parts.scheme.lower() not in ('http', 'https') or not host or not s.lower().startswith(
            (parts.scheme.lower() + '://')):
        raise bad
    return s


def _routes_budget(app):

    @app.route('/api/projects/<int:pid>/budget', methods=['GET'], endpoint='pm_budget')
    @core.wrap
    def pm_budget(db, uid, pid):
        c = core.ctx(db, pid, 'budget')
        # Crew labor from the project's crew bucket (3.66.0): hours for
        # everyone here, committed / actual $ only with the app's
        # labor-report permission too (can_dollars) — the Crew tab's rule.
        crew = dict(core.crew_figures(db, c), has_bucket=core.d['crew_bucket'](db, pid) is not None)
        return jsonify(dict(_budget(db, pid), can_edit=bool(c.can_edit), crew=crew))

    @app.route('/api/projects/<int:pid>/budget/lines', methods=['POST'], endpoint='pm_budget_line_create')
    @core.wrap
    def pm_budget_line_create(db, uid, pid):
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        f = _line_fields(db, pid, core.body())
        n = db.execute('SELECT COUNT(*) AS n, COALESCE(MAX(sort_order), 0) AS top FROM pm_budget_lines '
                       'WHERE project_id = %s AND deleted_at IS NULL', (pid,)).fetchone()
        if n['n'] >= core.limits['budget_lines']:
            raise _refuse(400, f"This project has the maximum of "
                               f"{core.limits['budget_lines']} budget lines.")
        lid = db.execute(
            'INSERT INTO pm_budget_lines (project_id, category, description, estimate, committed, '
            'actual, contact_id, task_id, notes, sort_order, created_by) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, f.get('category', ''), f['description'], f.get('estimate'), f.get('committed'),
             f.get('actual'), f.get('contact_id'), f.get('task_id'), f.get('notes', ''),
             n['top'] + 10, uid)).fetchone()['id']
        rev = core.touch(db, pid)
        core.activity(db, c, 'created', 'budget_line', lid,
                      f"added the budget line {core.quote(f['description'])}")
        _budget_alert(db, c, lid, False, _over(f.get('estimate'), f.get('actual')))
        db.commit()
        core.syslog('PM_BUDGET_LINE_CREATE', pid, line_id=lid)
        return jsonify({'success': True, 'rev': rev, 'line': _budget(db, pid, lid)['lines'][0]})

    @app.route('/api/projects/<int:pid>/budget/lines/<int:lid>', methods=['PUT'],
               endpoint='pm_budget_line_update')
    @core.wrap
    def pm_budget_line_update(db, uid, pid, lid):
        """Partial update. Every changed amount / text is one pm_budget_history
        row (old → new, who, and the optional "why" the person gave)."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        cur = _live_line(db, pid, lid)
        body = core.body()
        why = core.clean_text(body.get('note'), core.caps['comment'], 'Reason')
        f = {k: v for k, v in _line_fields(db, pid, body, cur).items() if _line_changed(cur, k, v)}
        if 'estimate' in f and cur['estimate_from_worksheet']:
            raise _refuse(409, _WS_OWNS_ESTIMATE)
        if not f:                   # an identical save changes (and logs) nothing
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'line': _budget(db, pid, lid)['lines'][0]})
        sets = ', '.join(f'{k} = %s' for k in f)        # keys from the fixed lists above
        db.execute(f'UPDATE pm_budget_lines SET {sets}, updated_at = CURRENT_TIMESTAMP '
                   'WHERE id = %s AND project_id = %s', (*f.values(), lid, pid))
        money_keys = {k for k, _ in _MONEY}
        for k, v in f.items():
            if k in money_keys:
                old, new = _money_text(cur[k]), _money_text(v)
            elif k in ('contact_id', 'task_id'):
                continue            # links are not amounts or text: the activity row covers them
            else:
                old, new = cur[k] or '', v
            db.execute(
                'INSERT INTO pm_budget_history (line_id, project_id, user_id, actor_name, field, '
                'old_value, new_value, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                (lid, pid, uid, c.name, k, old, new, why))
        rev = core.touch(db, pid)
        core.activity(db, c, 'updated', 'budget_line', lid,
                      f"updated the budget line {core.quote(f.get('description', cur['description']))}")
        _budget_alert(db, c, lid, _over(cur['estimate'], cur['actual']),
                      _over(f.get('estimate', _num(cur['estimate'])), f.get('actual', _num(cur['actual']))))
        db.commit()
        core.syslog('PM_BUDGET_LINE_UPDATE', pid, line_id=lid)
        return jsonify({'success': True, 'rev': rev, 'line': _budget(db, pid, lid)['lines'][0]})

    @app.route('/api/projects/<int:pid>/budget/lines/<int:lid>', methods=['DELETE'],
               endpoint='pm_budget_line_delete')
    @core.wrap
    def pm_budget_line_delete(db, uid, pid, lid):
        """Soft delete. Its sources and history stay with the row; a file that
        was uploaded as a source stays in Files (budget-only as before)."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        cur = _live_line(db, pid, lid)
        db.execute('UPDATE pm_budget_lines SET deleted_at = CURRENT_TIMESTAMP '
                   'WHERE id = %s AND project_id = %s', (lid, pid))
        _budget_alert(db, c, lid, True, False)
        rev = core.touch(db, pid)
        core.activity(db, c, 'deleted', 'budget_line', lid,
                      f"deleted the budget line {core.quote(cur['description'])}")
        db.commit()
        core.syslog('PM_BUDGET_LINE_DELETE', pid, line_id=lid)
        return jsonify({'success': True, 'rev': rev, 'deleted': lid})

    @app.route('/api/projects/<int:pid>/budget/lines/<int:lid>/history', methods=['GET'],
               endpoint='pm_budget_line_history')
    @core.wrap
    def pm_budget_line_history(db, uid, pid, lid):
        core.ctx(db, pid, 'budget')
        _live_line(db, pid, lid)
        rows = db.execute(
            'SELECT id, field, old_value, new_value, note, actor_name, created_at::timestamptz AS at_tz '
            'FROM pm_budget_history WHERE line_id = %s AND project_id = %s ORDER BY id DESC LIMIT %s',
            (lid, pid, _HISTORY_MAX)).fetchall()
        return jsonify({'history': [{
            'id': r['id'], 'field': r['field'], 'old_value': r['old_value'],
            'new_value': r['new_value'], 'note': r['note'] or '',
            'actor': r['actor_name'] or 'Former user', 'at': core.ts(r['at_tz'])} for r in rows]})

    @app.route('/api/projects/<int:pid>/budget/lines/<int:lid>/sources', methods=['POST'],
               endpoint='pm_budget_source_add')
    @core.wrap
    def pm_budget_source_add(db, uid, pid, lid):
        """Where a number came from: one of this project's files (pinned to
        the version that is current NOW), a note, or a web link."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        line = _live_line(db, pid, lid)
        body = core.body()
        kind = core.one_of(body.get('kind'), ('file', 'note', 'link'), 'Source type')
        label = core.clean_text(body.get('label'), core.caps['short'], 'Label', line=True)
        text, url, fid, vid = '', '', None, None
        if kind == 'file':
            fid = core.to_int(body.get('file_id'), 'File')
            f = db.execute(
                f"""SELECT f.id, f.current_version_id FROM pm_files f
                     WHERE f.id = %s AND f.project_id = %s AND f.deleted_at IS NULL
                       AND {core.can_see_file_sql(c)}""", (fid, pid)).fetchone()
            if not f or not f['current_version_id']:
                raise _refuse(400, _NO_SUCH_FILE)
            vid = f['current_version_id']
            if db.execute('SELECT 1 FROM pm_budget_sources WHERE line_id = %s AND project_id = %s '
                          'AND file_id = %s AND version_id = %s', (lid, pid, fid, vid)).fetchone():
                raise _refuse(400, 'That file is a source of this line at this time.')
        elif kind == 'note':
            text = core.clean_text(body.get('body'), core.caps['comment'], 'Note')
            if not text and not label:
                raise _refuse(400, 'Write the note first.')
        else:
            url = _clean_url(body.get('url'))
        _source_room(db, pid, lid)
        sid = db.execute(
            'INSERT INTO pm_budget_sources (line_id, project_id, kind, file_id, version_id, label, '
            'body, url, created_by, creator_name) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) '
            'RETURNING id', (lid, pid, kind, fid, vid, label, text, url, uid, c.name)).fetchone()['id']
        rev = core.touch(db, pid)
        core.activity(db, c, 'added', 'budget_source', sid,
                      f"added a source to the budget line {core.quote(line['description'])}")
        db.commit()
        core.syslog('PM_BUDGET_SOURCE_ADD', pid, line_id=lid, source_id=sid)
        return jsonify({'success': True, 'rev': rev, 'source': _sources(db, pid, source_id=sid)[0]})

    @app.route('/api/projects/<int:pid>/budget/sources/<int:sid>', methods=['DELETE'],
               endpoint='pm_budget_source_delete')
    @core.wrap
    def pm_budget_source_delete(db, uid, pid, sid):
        """Removes the link only — a file that was a source stays in Files."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        core.url_id(sid)
        s = db.execute(
            """SELECT s.id, s.line_id, l.description FROM pm_budget_sources s
                 JOIN pm_budget_lines l ON l.id = s.line_id AND l.project_id = s.project_id
                WHERE s.id = %s AND s.project_id = %s AND l.deleted_at IS NULL""", (sid, pid)).fetchone()
        if not s:
            raise _refuse(404, _NOT_FOUND)
        db.execute('DELETE FROM pm_budget_sources WHERE id = %s AND project_id = %s', (sid, pid))
        rev = core.touch(db, pid)
        core.activity(db, c, 'removed', 'budget_source', sid,
                      f"removed a source from the budget line {core.quote(s['description'])}")
        db.commit()
        core.syslog('PM_BUDGET_SOURCE_REMOVE', pid, line_id=s['line_id'], source_id=sid)
        return jsonify({'success': True, 'rev': rev, 'deleted': sid, 'line_id': s['line_id']})

    @app.route('/api/projects/<int:pid>/budget/shows', methods=['GET'], endpoint='pm_budget_shows')
    @core.wrap
    def pm_budget_shows(db, uid, pid):
        """What the linked shows cost — loaded on demand, never stored. Every
        number comes from app.py's own report helpers (injected), for the
        CALLER: a figure their Reports permissions don't cover is null, and a
        show they can't open is not listed."""
        core.ctx(db, pid, 'budget')
        return jsonify(_show_figures(db, uid, pid))


def _source_room(db, pid, lid):
    n = db.execute('SELECT COUNT(*) AS n FROM pm_budget_sources WHERE line_id = %s AND project_id = %s',
                   (lid, pid)).fetchone()['n']
    if n >= core.limits['sources_per_line']:
        raise _refuse(400, f"A budget line can have a maximum of {core.limits['sources_per_line']} sources.")


def _linked_show_ids(db, uid, pid):
    """Linked shows the CALLER can open (the state bundle applies the same
    filter): a show they have no access to is not named anywhere here."""
    ids = [r['show_id'] for r in db.execute(
        'SELECT show_id FROM pm_shows WHERE project_id = %s ORDER BY id', (pid,)).fetchall()]
    return [s for s in ids if core.d['can_access_show'](uid, s)]


def _show_figures(db, uid, pid):
    figs = core.d['show_figures'](db, _linked_show_ids(db, uid, pid))
    return {'can': figs['can'], 'shows': figs['shows'], 'totals': figs['totals']}


# ─── Budget limits: the overall budget + per-category budgets (3.76.0) ───────
# Read = ctx 'budget', write = 'budget_edit'. Every amount write carries
# `base` = the amount the page showed (null = not set); a different stored
# amount → 409 {current}. Amounts are written ONLY to pm_budget_limit_history
# (never pm_activity / syslog); activity uses the entity 'budget_limit',
# which the sibling hides from members below the budget visibility.

def _limit_activity(db, c, verb, cid, detail):
    # projects_module lists 'budget_limit' in BUDGET_ENTITIES (3.76.0). Should
    # it ever be missing, fall back to an entity that IS hidden — never one
    # a member below the budget visibility could read (with no id: a
    # category id is not a line id).
    if 'budget_limit' in core.BUDGET_ENTITIES:
        core.activity(db, c, verb, 'budget_limit', cid, detail)
    else:
        core.activity(db, c, verb, 'budget_line', None, detail)


def _limit_amount(body, key='amount', label='Budget'):
    try:
        v = core.money(body.get(key), label)
    except OverflowError:
        raise _refuse(400, f'{label} is not a valid amount.')
    if v is not None and v < 0:
        raise _refuse(400, f'{label} can’t be negative.')
    return v


def _limit_base(body, current, current_payload):
    """The base check: `base` must be in the body and equal what is stored."""
    if 'base' not in body:
        raise _refuse(400, 'Load the page again and try again.')
    try:
        base = core.money(body.get('base'), 'Base')
    except OverflowError:
        base = float('nan')
    if base != _num(current):
        raise _refuse(409, 'A different user changed this budget while you edited it.',
                      current=current_payload)


def _limit_history(db, c, category, old, new, note):
    db.execute(
        'INSERT INTO pm_budget_limit_history (project_id, category, old_value, new_value, note, '
        'user_id, actor_name) VALUES (%s, %s, %s, %s, %s, %s, %s)',
        (c.pid, category, old, new, note, c.uid, c.name))


def _limits_out(db, pid):
    b = _budget(db, pid)
    return {'budget_total': b['budget_total'], 'categories': b['categories'], 'totals': b['totals']}


def _category_row(db, pid, cid, code=404):
    core.url_id(cid)
    r = db.execute('SELECT id, name, budget_amount, sort_order FROM pm_budget_categories '
                   'WHERE id = %s AND project_id = %s', (cid, pid)).fetchone()
    if not r:
        raise _refuse(code, _NOT_FOUND)
    return r


def _category_out(r):
    return {'id': r['id'], 'name': r['name'], 'budget_amount': _num(r['budget_amount'])}


def _category_clash(db, pid, name, not_id=None):
    return db.execute(
        'SELECT id, name, budget_amount FROM pm_budget_categories WHERE project_id = %s '
        'AND lower(name) = lower(%s) AND id <> %s', (pid, name, not_id or 0)).fetchone()


def _routes_limits(app):

    @app.route('/api/projects/<int:pid>/budget/total', methods=['PUT'], endpoint='pm_budget_total')
    @core.wrap
    def pm_budget_total(db, uid, pid):
        """{amount|null, note?, base} — the project's overall budget."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        body = core.body()
        amount = _limit_amount(body, label='Overall budget')
        note = core.clean_text(body.get('note'), core.caps['comment'], 'Note')
        cur = c.project.get('budget_total')
        _limit_base(body, cur, {'budget_total': _num(cur)})
        if amount == _num(cur):
            return jsonify(dict(_limits_out(db, pid), success=True, unchanged=True,
                                rev=c.project['rev']))
        db.execute('UPDATE pm_projects SET budget_total = %s WHERE id = %s', (amount, pid))
        _limit_history(db, c, '', _num(cur), amount, note)
        rev = core.touch(db, pid)
        _limit_activity(db, c, 'updated', None,
                      'cleared the overall budget' if amount is None else 'set the overall budget')
        db.commit()
        core.syslog('PM_BUDGET_TOTAL', pid)
        return jsonify(dict(_limits_out(db, pid), success=True, rev=rev))

    @app.route('/api/projects/<int:pid>/budget/categories', methods=['POST'],
               endpoint='pm_budget_category_create')
    @core.wrap
    def pm_budget_category_create(db, uid, pid):
        """{name, amount|null, note?} — a category row (budgeted or not). The
        name may be one lines already use (that is how a line category gets
        its budget). No base: a new row has nothing to drift from — an
        existing name is a 409 with the row as it is."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        body = core.body()
        name = core.clean_text(body.get('name'), core.caps['short'], 'Category', line=True,
                               required=True)
        amount = _limit_amount(body)
        note = core.clean_text(body.get('note'), core.caps['comment'], 'Note')
        clash = _category_clash(db, pid, name)
        if clash:
            raise _refuse(409, 'That category is in the list at this time.', current=_category_out(clash))
        n = db.execute('SELECT COUNT(*) AS n, COALESCE(MAX(sort_order), 0) AS top '
                       'FROM pm_budget_categories WHERE project_id = %s', (pid,)).fetchone()
        if n['n'] >= _CATEGORIES_MAX:
            raise _refuse(400, f'This project has the maximum of {_CATEGORIES_MAX} budget categories.')
        cid = db.execute(
            'INSERT INTO pm_budget_categories (project_id, name, budget_amount, sort_order, '
            'created_by, updated_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, name, amount, n['top'] + 10, uid, uid)).fetchone()['id']
        if amount is not None:
            _limit_history(db, c, name, None, amount, note)
        rev = core.touch(db, pid)
        _limit_activity(db, c, 'created', cid,
                      f'set the budget for {core.quote(name)}' if amount is not None
                      else f'added the budget category {core.quote(name)}')
        db.commit()
        core.syslog('PM_BUDGET_CATEGORY_CREATE', pid, category_id=cid)
        return jsonify(dict(_limits_out(db, pid), success=True, rev=rev, id=cid))

    @app.route('/api/projects/<int:pid>/budget/categories/<int:cid>', methods=['PUT'],
               endpoint='pm_budget_category_update')
    @core.wrap
    def pm_budget_category_update(db, uid, pid, cid):
        """Partial: {name?, amount?, base (with amount), note?}. A rename
        renames the category text of this project's matching live lines in
        the same transaction; a name another category row holds is a 409."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        cur = _category_row(db, pid, cid)
        body = core.body()
        note = core.clean_text(body.get('note'), core.caps['comment'], 'Note')
        new = {}
        if 'name' in body:
            name = core.clean_text(body['name'], core.caps['short'], 'Category', line=True,
                                   required=True)
            if name != cur['name']:
                clash = _category_clash(db, pid, name, cid)
                if clash:
                    raise _refuse(409, 'A different category has that name.',
                                  current=_category_out(clash))
                new['name'] = name
        if 'amount' in body:
            amount = _limit_amount(body)
            _limit_base(body, cur['budget_amount'], _category_out(cur))
            if amount != _num(cur['budget_amount']):
                new['budget_amount'] = amount
        if not new:
            return jsonify(dict(_limits_out(db, pid), success=True, unchanged=True,
                                rev=c.project['rev']))
        sets = ', '.join(f'{k} = %s' for k in new)       # keys from the two above
        db.execute(f'UPDATE pm_budget_categories SET {sets}, updated_by = %s, '
                   'updated_at = CURRENT_TIMESTAMP WHERE id = %s AND project_id = %s',
                   (*new.values(), uid, cid, pid))
        name = new.get('name', cur['name'])
        bits = []
        if 'name' in new:
            old_key = _cat_key(cur['name'])
            moved = [r for r in db.execute(
                'SELECT id, category FROM pm_budget_lines WHERE project_id = %s '
                'AND deleted_at IS NULL', (pid,)).fetchall() if _cat_key(r['category']) == old_key]
            if moved:
                ids = [r['id'] for r in moved]
                db.execute('UPDATE pm_budget_lines SET category = %s, updated_at = CURRENT_TIMESTAMP '
                           'WHERE project_id = %s AND id = ANY(%s)', (name, pid, ids))
                db.executemany(
                    'INSERT INTO pm_budget_history (line_id, project_id, user_id, actor_name, field, '
                    'old_value, new_value, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                    [(r['id'], pid, uid, c.name, 'category', r['category'] or '', name,
                      'Category renamed') for r in moved])
            bits.append(f"renamed the budget category {core.quote(cur['name'])} to {core.quote(name)}")
        if 'budget_amount' in new:
            _limit_history(db, c, name, _num(cur['budget_amount']), new['budget_amount'], note)
            bits.append(f'cleared the budget for {core.quote(name)}' if new['budget_amount'] is None
                        else f'set the budget for {core.quote(name)}')
        rev = core.touch(db, pid)
        _limit_activity(db, c, 'updated', cid, ', '.join(bits))
        db.commit()
        core.syslog('PM_BUDGET_CATEGORY_UPDATE', pid, category_id=cid)
        return jsonify(dict(_limits_out(db, pid), success=True, rev=rev))

    @app.route('/api/projects/<int:pid>/budget/categories/<int:cid>', methods=['DELETE'],
               endpoint='pm_budget_category_delete')
    @core.wrap
    def pm_budget_category_delete(db, uid, pid, cid):
        """Drops the category's budget row only — lines keep their category
        text. `base` (optional here) guards a budget someone just changed."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        cur = _category_row(db, pid, cid)
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        note = core.clean_text(body.get('note'), core.caps['comment'], 'Note')
        if 'base' in body:
            _limit_base(body, cur['budget_amount'], _category_out(cur))
        db.execute('DELETE FROM pm_budget_categories WHERE id = %s AND project_id = %s', (cid, pid))
        if cur['budget_amount'] is not None:
            _limit_history(db, c, cur['name'], _num(cur['budget_amount']), None, note)
        rev = core.touch(db, pid)
        _limit_activity(db, c, 'deleted', cid,
                      f"removed the budget category {core.quote(cur['name'])}")
        db.commit()
        core.syslog('PM_BUDGET_CATEGORY_DELETE', pid, category_id=cid)
        return jsonify(dict(_limits_out(db, pid), success=True, rev=rev, deleted=cid))

    @app.route('/api/projects/<int:pid>/budget/categories/order', methods=['PUT'],
               endpoint='pm_budget_category_order')
    @core.wrap
    def pm_budget_category_order(db, uid, pid):
        """{ids} = EVERY category row of the project, in the new order (a
        list that is not exactly the current set is a 409: reload)."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        raw = core.body().get('ids')
        if not isinstance(raw, list) or len(raw) > _CATEGORIES_MAX:
            raise _refuse(400, 'Bad request.')
        ids = [core.to_int(x, 'Category') for x in raw]
        rows = db.execute('SELECT id, sort_order FROM pm_budget_categories WHERE project_id = %s '
                          'ORDER BY sort_order, id', (pid,)).fetchall()
        cur_ids = [r['id'] for r in rows]
        if len(set(ids)) != len(ids) or set(ids) != set(cur_ids):
            raise _refuse(409, 'The categories changed. Load the page again and try again.',
                          current=cur_ids)
        if ids == cur_ids:
            return jsonify(dict(_limits_out(db, pid), success=True, unchanged=True,
                                rev=c.project['rev']))
        db.executemany('UPDATE pm_budget_categories SET sort_order = %s WHERE id = %s AND project_id = %s',
                       [((i + 1) * 10, x, pid) for i, x in enumerate(ids)])
        rev = core.touch(db, pid)
        _limit_activity(db, c, 'updated', None, 'reordered the budget categories')
        db.commit()
        core.syslog('PM_BUDGET_CATEGORY_ORDER', pid)
        return jsonify(dict(_limits_out(db, pid), success=True, rev=rev))

    @app.route('/api/projects/<int:pid>/budget/limits/history', methods=['GET'],
               endpoint='pm_budget_limit_history')
    @core.wrap
    def pm_budget_limit_history(db, uid, pid):
        core.ctx(db, pid, 'budget')
        rows = db.execute(
            'SELECT id, category, old_value, new_value, note, actor_name, '
            'created_at::timestamptz AS at_tz FROM pm_budget_limit_history WHERE project_id = %s '
            'ORDER BY id DESC LIMIT %s', (pid, _HISTORY_MAX)).fetchall()
        return jsonify({'history': [{
            'id': r['id'], 'category': r['category'] or '', 'overall': not (r['category'] or ''),
            'old_value': _num(r['old_value']), 'new_value': _num(r['new_value']),
            'note': r['note'] or '', 'actor': r['actor_name'] or 'Former user',
            'at': core.ts(r['at_tz'])} for r in rows]})


# ─── Line worksheets: the sub-calculation behind a line (3.76.0) ──────────────
# Row amount = qty × units × rate; a blank qty or units counts as 1, a blank
# rate leaves the row with NO amount ("—", never 0). Total = the sum of the
# row amounts, to the cent. With from_worksheet on, the line's estimate IS
# the total (set by the save, in the same transaction, with the normal
# pm_budget_history row) and the line PUT refuses an estimate change.

_WS_TEXT = (('label', 'short', 'Item', True), ('unit_label', 'short', 'Unit', True),
            ('note', 'comment', 'Note', False))
_WS_COLS = ('label', 'qty', 'units', 'unit_label', 'rate', 'note', 'position_id')


def _ws_limit():
    return core.limits.get('worksheet_rows', 100)


def _ws_num(v, label):
    if v is None or v == '':
        return None
    bad = _refuse(400, f'{label} must be a number from 0 to 1,000,000,000.')
    if isinstance(v, bool):
        raise bad
    if isinstance(v, str):
        try:
            v = float(v.strip().replace(',', ''))
        except ValueError:
            raise bad
    if isinstance(v, int) and abs(v) > 10 ** 12:
        raise bad
    if not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= _WS_NUM_MAX:
        raise bad
    return round(float(v), 4)


def _ws_amount(r):
    if r['rate'] is None:
        return None
    q = 1.0 if r['qty'] is None else float(r['qty'])
    u = 1.0 if r['units'] is None else float(r['units'])
    return round(q * u * float(r['rate']), 2)


def _ws_total(rows):
    return round(sum(a for a in (_ws_amount(r) for r in rows) if a is not None), 2)


def _ws_qty(v):
    """4 → '4', 2.5 → '2.5' (display text for the PDF)."""
    return f'{float(v):,.4f}'.rstrip('0').rstrip('.') if v is not None else ''


def _ws_rows(db, pid, line_id):
    return db.execute(
        'SELECT id, label, qty, units, unit_label, rate, note, position_id FROM pm_budget_worksheet_rows '
        'WHERE line_id = %s AND project_id = %s ORDER BY sort_order, id', (line_id, pid)).fetchall()


def _ws_token(rows, line):
    """What the page loaded: every row's content in order plus the line's
    worksheet flag and estimate. A save carrying any other token is a 409 —
    the ids alone missed an edit to an existing row or to the flag."""
    state = [[r['id'], r['label'] or '', None if r['qty'] is None else round(float(r['qty']), 4),
              None if r['units'] is None else round(float(r['units']), 4), r['unit_label'] or '',
              _num(r['rate']), r['note'] or '', r['position_id']] for r in rows]
    state.append([int(line['estimate_from_worksheet'] or 0), _num(line['estimate'])])
    return hashlib.sha256(json.dumps(state, separators=(',', ':')).encode()).hexdigest()[:32]


def _ws_positions(db):
    try:
        return core.d['crew_positions'](db) or []
    except Exception as e:      # display help only: a failure never blocks the worksheet
        core.log_failure('worksheet_positions', e)
        return []


def _ws_payload(db, c, line):
    rows = _ws_rows(db, c.pid, line['id'])
    positions = _ws_positions(db)
    pname = {p['id']: p['name'] for p in positions}
    out_rows = [{'id': r['id'], 'label': r['label'] or '', 'qty': r['qty'], 'units': r['units'],
                 'unit_label': r['unit_label'] or '', 'rate': _num(r['rate']), 'note': r['note'] or '',
                 'position_id': r['position_id'], 'position_name': pname.get(r['position_id'], ''),
                 'amount': _ws_amount(r)} for r in rows]
    out = {'line_id': line['id'], 'rows': out_rows, 'total': _ws_total(rows),
           'from_worksheet': bool(line['estimate_from_worksheet']),
           'estimate': _num(line['estimate']), 'base': [r['id'] for r in rows],
           'token': _ws_token(rows, line),
           'can_edit': bool(c.can_edit), 'can_rates': False}
    if c.can_edit:
        # The position helper: names for every editor; the BILL rate only
        # with the crew $ rule (budget visibility — ctx 'budget' already —
        # AND the app's labor-report permission).
        rates = {}
        dollars = bool(c.can_budget) and bool(core.d['can_report_labor']())
        reader = core.d.get('position_rates')
        if dollars and reader:
            try:
                rates = reader(db) or {}
            except Exception as e:
                core.log_failure('worksheet_position_rates', e)
                rates = {}
        out['can_rates'] = bool(dollars and reader)
        out['positions'] = [dict({'id': p['id'], 'name': p['name']},
                                 **({'rate': _num(rates.get(p['id']))} if out['can_rates'] else {}))
                            for p in positions]
    return out


def _ws_clean_rows(raw, cur_by_id, position_ids):
    if not isinstance(raw, list):
        raise _refuse(400, 'Bad request.')
    if len(raw) > _ws_limit():
        raise _refuse(400, f'A worksheet can have a maximum of {_ws_limit()} rows.')
    out, seen = [], set()
    for i, r in enumerate(raw, 1):
        if not isinstance(r, dict):
            raise _refuse(400, 'Bad request.')
        rid = r.get('id')
        if rid in (None, '', 0):
            rid = None
        else:
            rid = core.to_int(rid, 'Worksheet row')
            if rid not in cur_by_id or rid in seen:
                raise _refuse(400, 'That worksheet row is not on this line.')
            seen.add(rid)
        v = {'id': rid}
        for k, cap, label, line in _WS_TEXT:
            v[k] = core.clean_text(r.get(k), core.caps[cap], f'{label} (row {i})', line=line)
        v['qty'] = _ws_num(r.get('qty'), f'Qty (row {i})')
        v['units'] = _ws_num(r.get('units'), f'Units (row {i})')
        try:
            v['rate'] = core.money(r.get('rate'), f'Rate (row {i})')
        except OverflowError:
            raise _refuse(400, f'Rate (row {i}) is not a valid amount.')
        if v['rate'] is not None and v['rate'] < 0:
            raise _refuse(400, f'The rate (row {i}) cannot be negative.')
        pos = r.get('position_id')
        if pos in (None, '', 0):
            v['position_id'] = None
        else:
            pos = core.to_int(pos, f'Position (row {i})')
            # A position that has since been removed survives an unchanged save.
            if pos not in position_ids and not (rid and cur_by_id[rid]['position_id'] == pos):
                raise _refuse(400, f'That position (row {i}) was deleted.')
            v['position_id'] = pos
        a = _ws_amount(v)
        if a is not None and a > 1e12:
            raise _refuse(400, f'The total of row {i} is more than the maximum of this module.')
        out.append(v)
    return out


def _ws_same(cur, new):
    for k in _WS_COLS:
        a, b = cur[k], new[k]
        if k in ('label', 'unit_label', 'note'):
            if (a or '') != b:
                return False
        elif k == 'rate':
            if _num(a) != b:
                return False
        elif k in ('qty', 'units'):
            if (None if a is None else round(float(a), 4)) != b:
                return False
        elif a != b:
            return False
    return True


def _routes_worksheet(app):

    @app.route('/api/projects/<int:pid>/budget/lines/<int:lid>/worksheet', methods=['GET'],
               endpoint='pm_budget_worksheet')
    @core.wrap
    def pm_budget_worksheet(db, uid, pid, lid):
        c = core.ctx(db, pid, 'budget')
        return jsonify(_ws_payload(db, c, _live_line(db, pid, lid)))

    @app.route('/api/projects/<int:pid>/budget/lines/<int:lid>/worksheet', methods=['PUT'],
               endpoint='pm_budget_worksheet_save')
    @core.wrap
    def pm_budget_worksheet_save(db, uid, pid, lid):
        """{rows:[{id?, label, qty, units, unit_label, rate, note,
        position_id?}], base:[ids in order], token, from_worksheet, note?}
        replaces the line's rows and their order. `base` = the row ids the
        page loaded, in order; `token` = the GET's token for exactly what it
        showed (rows' content, the flag, the estimate) — anything else stored
        now → 409 {current}."""
        c = core.ctx(db, pid, 'budget_edit', lock=True)
        line = _live_line(db, pid, lid)
        body = core.body()
        cur = _ws_rows(db, pid, lid)
        cur_ids = [r['id'] for r in cur]
        base = body.get('base')
        if not isinstance(base, list) or len(base) > max(_ws_limit(), len(cur_ids)):
            raise _refuse(400, 'Load the page again and try again.')
        token = body.get('token')
        if [core.to_int(x, 'Base') for x in base] != cur_ids or token != _ws_token(cur, line):
            raise _refuse(409, 'Someone else changed this worksheet while you were editing it.',
                          current=_ws_payload(db, c, line))
        cur_by_id = {r['id']: r for r in cur}
        position_ids = {p['id'] for p in _ws_positions(db)}
        rows = _ws_clean_rows(body.get('rows'), cur_by_id, position_ids)
        flag = (core.to_flag(body['from_worksheet'], 'Use worksheet total')
                if 'from_worksheet' in body else int(line['estimate_from_worksheet'] or 0))
        why = core.clean_text(body.get('note'), core.caps['comment'], 'Reason')
        total = _ws_total(rows)
        if total > 1e12:
            raise _refuse(400, 'The worksheet total is more than the maximum of this module.')
        keep = {r['id'] for r in rows if r['id']}
        rows_same = ([r['id'] for r in rows] == cur_ids
                     and all(_ws_same(cur_by_id[r['id']], r) for r in rows))
        new_est = total if flag else _num(line['estimate'])
        est_changed = bool(flag) and new_est != _num(line['estimate'])
        flag_changed = flag != int(line['estimate_from_worksheet'] or 0)
        if rows_same and not est_changed and not flag_changed:
            return jsonify(dict(_ws_payload(db, c, line), success=True, unchanged=True,
                                rev=c.project['rev'], line=_budget(db, pid, lid)['lines'][0]))
        if not rows_same:
            gone = [i for i in cur_ids if i not in keep]
            if gone:
                db.execute('DELETE FROM pm_budget_worksheet_rows WHERE line_id = %s AND project_id = %s '
                           'AND id = ANY(%s)', (lid, pid, gone))
            pos_of = {r['id']: n for n, r in enumerate(cur)}
            for n, r in enumerate(rows):
                vals = (n * 10, r['label'], r['qty'], r['units'], r['unit_label'], r['rate'],
                        r['note'], r['position_id'])
                if r['id'] is None:
                    db.execute(
                        'INSERT INTO pm_budget_worksheet_rows (line_id, project_id, sort_order, label, '
                        'qty, units, unit_label, rate, note, position_id) '
                        'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)', (lid, pid, *vals))
                elif not _ws_same(cur_by_id[r['id']], r) or pos_of[r['id']] != n:
                    db.execute(
                        'UPDATE pm_budget_worksheet_rows SET sort_order = %s, label = %s, qty = %s, '
                        'units = %s, unit_label = %s, rate = %s, note = %s, position_id = %s, '
                        'updated_at = CURRENT_TIMESTAMP WHERE id = %s AND line_id = %s AND project_id = %s',
                        (*vals, r['id'], lid, pid))
        if est_changed or flag_changed:
            db.execute('UPDATE pm_budget_lines SET estimate_from_worksheet = %s, estimate = %s, '
                       'updated_at = CURRENT_TIMESTAMP WHERE id = %s AND project_id = %s',
                       (flag, new_est, lid, pid))
        if est_changed:
            db.execute(
                'INSERT INTO pm_budget_history (line_id, project_id, user_id, actor_name, field, '
                'old_value, new_value, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                (lid, pid, uid, c.name, 'estimate', _money_text(line['estimate']),
                 _money_text(new_est), 'From worksheet' + (f' — {why}' if why else '')))
        rev = core.touch(db, pid)
        core.activity(db, c, 'updated', 'budget_line', lid,
                      f"updated the worksheet of the budget line {core.quote(line['description'])}")
        if est_changed:
            _budget_alert(db, c, lid, _over(line['estimate'], line['actual']),
                          _over(new_est, _num(line['actual'])))
        db.commit()
        core.syslog('PM_BUDGET_WORKSHEET_SAVE', pid, line_id=lid)
        line = _live_line(db, pid, lid)
        return jsonify(dict(_ws_payload(db, c, line), success=True, rev=rev,
                            line=_budget(db, pid, lid)['lines'][0]))


# ─── Files: rows ──────────────────────────────────────────────────────────────

def _vcols(db, alias='v'):
    """A version row for file_store.read_bytes: every column except the three
    big ones, plus the `in_db` flag (the bytes are fetched only if the
    database copy is the one served)."""
    return (core.d['cols_except'](db, 'pm_file_versions',
                                  ('file_data', 'extracted_text', 'email_json'), alias)
            + ', ' + core.d['file_store'].in_db_col('module_files', alias))


def _file(db, c, fid, state='live', lock=False, code=404):
    """THE way to a pm_files row. For a member who may not see the budget a
    budget-only file does not exist (same 404 as a wrong id). state:
    'live' — not archived; 'archived' — archived only; 'any' — live, or
    archived for someone who can edit (archived files are an editor's view:
    restore / purge). code=400 for an id named in a request body."""
    if code == 400:
        fid = core.to_int(fid, 'File')
        miss = _refuse(400, _NO_SUCH_FILE)
    else:
        core.url_id(fid)
        miss = _refuse(404, _NOT_FOUND)
    f = db.execute(
        f"""SELECT f.* FROM pm_files f
             WHERE f.id = %s AND f.project_id = %s AND {core.can_see_file_sql(c)}
             {'FOR UPDATE' if lock else ''}""", (fid, c.pid)).fetchone()
    if not f:
        raise miss
    gone = f['deleted_at'] is not None
    if (state == 'live' and gone) or (state == 'archived' and not gone) or (
            state == 'any' and gone and not c.can_edit):
        raise miss
    return f


def _version(db, f, vid, extra=''):
    """A REAL version `vid` of file `f` (never a cached preview row)."""
    core.url_id(vid)
    v = db.execute(
        f"""SELECT {_vcols(db)}{extra} FROM pm_file_versions v
             WHERE v.id = %s AND v.file_id = %s AND v.project_id = %s AND v.preview_of IS NULL""",
        (vid, f['id'], f['project_id'])).fetchone()
    if not v:
        raise _refuse(404, _NOT_FOUND)
    return v


def _read(db, v):
    """The bytes of a version row, through file_store (S3 or the database,
    whichever the admin prefers, falling back to the other). The read-only
    transaction is ended first: nothing stays open across an S3 call."""
    db.rollback()
    fs = core.d['file_store']
    try:
        return fs.read_bytes('module_files', v)
    except fs.FileMissing:
        raise _refuse(404, _NOT_FOUND)
    except fs.FileUnavailable:
        raise _refuse(503, 'The system cannot connect to the file store at this time. Try again in a short time.')


def _files_out(db, c, archived=False, fid=None):
    """The Files list (or the one file `fid`, whatever its state). The
    comment count rides inside this SELECT on purpose: the row it sits on
    already carries `can_see_file_sql`, so the number can never be the one
    thing that says a budget-only file is there."""
    where = ['f.project_id = %s', core.can_see_file_sql(c)]
    args = [c.pid]
    if fid is not None:
        where.append('f.id = %s')
        args.append(fid)
    else:
        where.append('f.deleted_at IS NOT NULL' if archived else 'f.deleted_at IS NULL')
    rows = db.execute(
        f"""SELECT f.id, f.title, f.folder, f.budget_only, f.task_id, (f.deleted_at IS NOT NULL) AS archived,
                   (SELECT COUNT(*) FROM pm_file_versions x
                     WHERE x.file_id = f.id AND x.project_id = f.project_id
                       AND x.preview_of IS NULL) AS versions,
                   {core.file_comment_count_sql('f.id', 'f.project_id')} AS comment_count,
                   v.id AS v_id, v.version, v.filename, v.mime_type, v.kind, v.file_size,
                   v.uploader_name, v.created_at::timestamptz AS v_at, v.extract_status,
                   (COALESCE(octet_length(v.extracted_text), 0) > 0) AS has_text,
                   (v.email_json IS NOT NULL) AS is_email
              FROM pm_files f
              LEFT JOIN pm_file_versions v ON v.id = f.current_version_id AND v.file_id = f.id
                   AND v.project_id = f.project_id AND v.preview_of IS NULL
             WHERE {' AND '.join(where)}
             ORDER BY LOWER(f.folder), LOWER(f.title), f.id""", args).fetchall()
    used = {}
    if c.can_budget and rows:
        for r in db.execute(
                """SELECT DISTINCT s.file_id, s.line_id FROM pm_budget_sources s
                     JOIN pm_budget_lines l ON l.id = s.line_id AND l.project_id = s.project_id
                    WHERE s.project_id = %s AND s.kind = 'file' AND s.file_id IS NOT NULL
                      AND l.deleted_at IS NULL ORDER BY s.line_id""", (c.pid,)).fetchall():
            used.setdefault(r['file_id'], []).append(r['line_id'])
    out = []
    for r in rows:
        item = {
            'id': r['id'], 'title': r['title'] or r['filename'] or '', 'folder': r['folder'] or '',
            'budget_only': bool(r['budget_only']), 'archived': bool(r['archived']),
            'task_id': r['task_id'],
            'versions': r['versions'], 'comment_count': r['comment_count'],
            'current': None if r['v_id'] is None else {
                'id': r['v_id'], 'version': r['version'], 'filename': r['filename'],
                'mime': r['mime_type'] or 'application/octet-stream', 'kind': r['kind'],
                'size': r['file_size'] or 0, 'uploaded_by': r['uploader_name'] or '',
                'at': core.ts(r['v_at']), 'extract_status': r['extract_status'] or '',
                'has_text': bool(r['has_text']), 'is_email': bool(r['is_email'])}}
        if c.can_budget:            # which lines cite it is budget information
            item['used_by_lines'] = used.get(r['id'], [])
        out.append(item)
    return out


# ─── Files: comparing two versions (3.78.0) ──────────────────────────────────
# A diff of the extracted TEXT, paragraph by paragraph (one line each), with
# changed paragraphs also marked word by word. Bounded: each side is cut at
# _CMP_MAX_CHARS / _CMP_MAX_LINES (the answer says so) and unchanged runs are
# folded to _CMP_CONTEXT lines either side of a change.
_CMP_MAX_CHARS = 400_000
_CMP_MAX_LINES = 5000
_CMP_CONTEXT = 2
_CMP_SECONDS = 4.0               # then the rest shows as removed + added
_CMP_WORD_PAIR_MAX = 2000        # characters of a paragraph pair worth a word diff


def _compare_text(v):
    """The text compared for a version: an e-mail's body (its headers are
    in extracted_text only for search), else the extracted text."""
    if v['email_json']:
        try:
            e = json.loads(v['email_json'])
            if isinstance(e, dict) and e.get('body_text'):
                return str(e['body_text'])
        except ValueError:
            pass
    return v['extracted_text'] or ''


def _cmp_lines(text):
    lines = [' '.join(ln.split()) for ln in text[:_CMP_MAX_CHARS].replace('\r', '').split('\n')]
    lines = [ln for ln in lines if ln]
    cut = len(text) > _CMP_MAX_CHARS or len(lines) > _CMP_MAX_LINES
    return lines[:_CMP_MAX_LINES], cut


class _CompareTooSlow(Exception):
    pass


def _timed_matcher(a, b, deadline):
    """difflib's matcher, stopped at `deadline`: two long files that repeat a
    few lines take minutes (3.101.0)."""
    import difflib

    class Timed(difflib.SequenceMatcher):
        def find_longest_match(self, *args, **kw):
            if time.monotonic() > deadline:
                raise _CompareTooSlow()
            return super().find_longest_match(*args, **kw)
    return Timed(None, a, b, autojunk=False)


def _word_diff(a, b, deadline):
    """[[op, text]] for one changed paragraph pair: op '=' / '-' / '+'."""
    wa, wb = re.findall(r'\S+|\s+', a), re.findall(r'\S+|\s+', b)
    out = []
    for tag, i1, i2, j1, j2 in _timed_matcher(wa, wb, deadline).get_opcodes():
        if tag == 'equal':
            out.append(['=', ''.join(wa[i1:i2])])
            continue
        if i2 > i1:
            out.append(['-', ''.join(wa[i1:i2])])
        if j2 > j1:
            out.append(['+', ''.join(wb[j1:j2])])
    return out


def _text_diff(text_a, text_b):
    """{blocks, added, removed, changed, truncated, same}. A block is
    {t: 'eq', lines, skipped?} | {t: 'del'|'add', lines} | {t: 'chg', words}
    (one paragraph rewritten). Plain data; the page builds it with
    textContent."""
    a, cut_a = _cmp_lines(text_a)
    b, cut_b = _cmp_lines(text_b)
    blocks, added, removed, changed = [], 0, 0, 0
    deadline = time.monotonic() + _CMP_SECONDS
    # Only the part between the first and the last difference is compared.
    head = 0
    while head < min(len(a), len(b)) and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < min(len(a), len(b)) - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    timed_out = False
    ma, mb = a[head:len(a) - tail], b[head:len(b) - tail]
    try:
        mid = _timed_matcher(ma, mb, deadline).get_opcodes()
    except _CompareTooSlow:
        # Line by line when the lengths agree, else one block. The page says so.
        timed_out = True
        mid = ([('equal' if ma[i] == mb[i] else 'replace', i, i + 1, i, i + 1)
                for i in range(len(ma))] if len(ma) == len(mb)
               else [('replace', 0, len(ma), 0, len(mb))])
    ops = ([('equal', 0, head, 0, head)] if head else []) + [
        (op, i1 + head, i2 + head, j1 + head, j2 + head) for op, i1, i2, j1, j2 in mid]
    if tail:
        ops.append(('equal', len(a) - tail, len(a), len(b) - tail, len(b)))
    # Equal runs that meet at a seam are one run.
    joined = []
    for op in ops:
        if joined and op[0] == 'equal' and joined[-1][0] == 'equal':
            joined[-1] = ('equal', joined[-1][1], op[2], joined[-1][3], op[4])
        else:
            joined.append(op)
    ops = joined
    for n, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag == 'equal':
            run = a[i1:i2]
            first, last = n == 0, n == len(ops) - 1
            keep_head = 0 if first else _CMP_CONTEXT
            keep_tail = 0 if last else _CMP_CONTEXT
            if len(run) > keep_head + keep_tail + 1:
                if keep_head:
                    blocks.append({'t': 'eq', 'lines': run[:keep_head]})
                blocks.append({'t': 'eq', 'lines': [], 'skipped': len(run) - keep_head - keep_tail})
                if keep_tail:
                    blocks.append({'t': 'eq', 'lines': run[-keep_tail:]})
            else:
                blocks.append({'t': 'eq', 'lines': run})
            continue
        old, new = a[i1:i2], b[j1:j2]
        if tag == 'replace' and len(old) == len(new):
            for x, y in zip(old, new):
                try:
                    words = (_word_diff(x, y, deadline)
                             if len(x) + len(y) <= _CMP_WORD_PAIR_MAX else None)
                except _CompareTooSlow:
                    words = None
                if words:
                    blocks.append({'t': 'chg', 'words': words})
                    changed += 1
                else:
                    blocks.append({'t': 'del', 'lines': [x]})
                    blocks.append({'t': 'add', 'lines': [y]})
                    removed += 1
                    added += 1
            continue
        if old:
            blocks.append({'t': 'del', 'lines': old})
            removed += len(old)
        if new:
            blocks.append({'t': 'add', 'lines': new})
            added += len(new)
    return {'blocks': blocks, 'added': added, 'removed': removed, 'changed': changed,
            'truncated': cut_a or cut_b, 'timed_out': timed_out, 'same': not (added or removed or changed)}


# ─── Files: storing ───────────────────────────────────────────────────────────

def _s3_key(pid, fid, version, vid):
    """Ids only — the same key file_store's migration tool derives
    (KINDS['module_files']['s3_key_for'])."""
    return f'mf/{int(pid)}/{int(fid)}/v{int(version)}-{int(vid)}'


def _to_s3(db, pid, fid, vid, version, data, mime):
    """Steps 2 and 3 of an upload. Called with NO transaction open: put the
    object, then record its key in one short conditional UPDATE (the database
    copy is cleared unless dual-write keeps it). Nothing here can fail the
    request — the row committed in step 1 already holds the bytes, so an S3
    problem only means the file stays in the database."""
    s3 = core.d['s3_storage']
    try:
        if not s3.is_configured():
            return False
    except Exception:
        return False
    key = _s3_key(pid, fid, version, vid)
    try:
        s3.upload_file(key, data, mime or 'application/octet-stream')
    except Exception as e:
        _warn(f'S3_UPLOAD_FAILED table=pm_file_versions id={int(vid)} type={type(e).__name__}')
        return False
    try:
        keep = bool(core.d['file_store'].keep_db_copy())
        got = db.execute(
            'UPDATE pm_file_versions SET s3_key = %s, '
            'file_data = CASE WHEN %s THEN file_data ELSE NULL END '
            'WHERE id = %s AND file_id = %s AND project_id = %s AND s3_key IS NULL RETURNING id',
            (key, keep, vid, fid, pid)).fetchone()
        still = got or db.execute(
            'SELECT s3_key FROM pm_file_versions WHERE id = %s AND file_id = %s AND project_id = %s',
            (vid, fid, pid)).fetchone()
        db.commit()
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        core.log_failure('s3_record', e, version_id=int(vid))
        still = None
    if not still:
        # The row went away while we uploaded (the file was purged, the
        # project deleted) or could not be updated: nothing points at the
        # object, so it must not be left behind. (A row whose key is already
        # set — the migration tool copied it to this same key — keeps it.)
        core.s3_cleanup([key], pid)
        return False
    return bool(got)


def _warn(line):
    try:
        core.d['syslog_logger'].warning(line)
    except Exception:
        pass


_TASK_FILE_BUDGET = "The file of a task cannot be budget-only (all persons on the task use it)."


def _upload_ctx(db, pid, line_id=None, file_id=None, task_id=None, lock=False):
    """The ctx an upload runs under (3.78.0). Editors as before; budget
    sources need 'budget_edit'. Deliverable tasks add ONE widening: someone
    ASSIGNED to the task — viewers too — may upload a file to it, or a new
    version of a file already on it (they do the work; they hand it in).
    Not a read-only account, not an archived project. Returns (c, task row
    or None)."""
    if line_id is not None:
        if task_id is not None:
            raise _refuse(400, _TASK_FILE_BUDGET)
        return core.ctx(db, pid, 'budget_edit', lock=lock), None
    c = core.ctx(db, pid, 'view', lock=lock)
    tid = task_id
    if tid is None and file_id is not None:
        r = db.execute(f'SELECT f.task_id FROM pm_files f WHERE f.id = %s AND f.project_id = %s '
                       f'AND f.deleted_at IS NULL AND {core.can_see_file_sql(c)}',
                       (file_id, pid)).fetchone()
        tid = r['task_id'] if r else None
    task = db.execute('SELECT * FROM pm_tasks WHERE id = %s AND project_id = %s AND deleted_at IS NULL',
                      (core.to_int(tid, 'Task'), pid)).fetchone() if tid is not None else None
    if task_id is not None and task is None:
        raise _refuse(400, 'That task is not on this project.')
    if c.can_edit:
        return c, task
    if c.archived:
        raise _refuse(403, 'This project is archived.')
    if (not c.readonly and task is not None
            and c.uid in core.task_assignees(db, pid, task['id'])):
        return c, task
    raise _refuse(403, 'You have view-only access to this project.')


def _store(db, pid, data, filename, claimed_mime, *, title='', folder='', file_id=None,
           line_id=None, from_file=None, verb='uploaded', task_id=None):
    """Step 1 of an upload — ONE short transaction under the project lock:
    the pm_files row (or the lock on an existing one), the version row WITH
    its bytes, current_version_id, the budget source when `line_id` is given,
    rev + activity, COMMIT. Returns what steps 2–3 and the response need.

    `line_id` makes this a budget write (ctx 'budget_edit' — checked before
    anything is stored) and the file budget-only. `from_file` = the file an
    e-mail attachment is being saved out of: the new file inherits its
    budget_only flag and folder, and it must still be visible to the caller
    now that we hold the lock."""
    fs = core.d['file_store']
    if from_file is not None or (task_id is None and file_id is None):
        c, task = core.ctx(db, pid, 'budget_edit' if line_id is not None else 'edit', lock=True), None
    else:
        c, task = _upload_ctx(db, pid, line_id=line_id, file_id=file_id, task_id=task_id, lock=True)
    line = _live_line(db, pid, line_id, code=400) if line_id is not None else None
    if line is not None:
        _source_room(db, pid, line['id'])
    budget_only = 1 if line is not None else 0
    if from_file is not None:
        src = _file(db, c, from_file)
        budget_only = budget_only or int(src['budget_only'] or 0)
        folder = folder or (src['folder'] or '')
    info = project_docs.sniff(data, filename, claimed_mime)
    if file_id is not None:
        # A new version of an existing file: lock the file row too, so the
        # version number below can never be handed out twice.
        f = _file(db, c, file_id, lock=True, code=400)
        fid = f['id']
        if task_id is not None and f['task_id'] != task_id:
            raise _refuse(400, 'That file is the file of a different task.')
        if line is not None and f['task_id'] is not None:
            raise _refuse(400, _TASK_FILE_BUDGET)
        n = db.execute('SELECT COUNT(*) AS n FROM pm_file_versions WHERE file_id = %s '
                       'AND project_id = %s AND preview_of IS NULL', (fid, pid)).fetchone()['n']
        if n >= _MAX_VERSIONS:
            raise _refuse(400, f'A file can have a maximum of {_MAX_VERSIONS} versions.')
        if budget_only and not f['budget_only']:
            _make_budget_only(db, pid, fid)
        budget_only = budget_only or int(f['budget_only'] or 0)
        shown = f['title'] or filename
    else:
        n = db.execute('SELECT COUNT(*) AS n FROM pm_files WHERE project_id = %s AND deleted_at IS NULL',
                       (pid,)).fetchone()['n']
        if n >= core.limits['files']:
            raise _refuse(400, f"This project has the maximum of {core.limits['files']} files.")
        shown = title or filename
        fid = db.execute(
            'INSERT INTO pm_files (project_id, title, folder, budget_only, created_by, task_id) '
            'VALUES (%s, %s, %s, %s, %s, %s) RETURNING id',
            (pid, shown, folder, budget_only, c.uid, task['id'] if task is not None else None)).fetchone()['id']
    # The next version number counts REAL versions only (a cached preview is
    # a negative-numbered row of the same file).
    v = db.execute(
        """INSERT INTO pm_file_versions (file_id, project_id, version, filename, mime_type, kind,
                                         file_size, file_data, content_sha256, uploaded_by, uploader_name)
           SELECT %s, %s, COALESCE(MAX(version) FILTER (WHERE preview_of IS NULL), 0) + 1,
                  %s, %s, %s, %s, %s, %s, %s, %s
             FROM pm_file_versions WHERE file_id = %s AND project_id = %s
        RETURNING id, version""",
        (fid, pid, filename, info['mime'], info['kind'], len(data), data, fs.sha256_hex(data),
         c.uid, c.name, fid, pid)).fetchone()
    db.execute('UPDATE pm_files SET current_version_id = %s WHERE id = %s AND project_id = %s',
               (v['id'], fid, pid))
    sid = None
    if line is not None:
        sid = db.execute(
            'INSERT INTO pm_budget_sources (line_id, project_id, kind, file_id, version_id, '
            "created_by, creator_name) VALUES (%s, %s, 'file', %s, %s, %s, %s) RETURNING id",
            (line['id'], pid, fid, v['id'], c.uid, c.name)).fetchone()['id']
    rev = core.touch(db, pid)
    detail = (f'{verb} version {v["version"]} of the file {core.quote(shown)}' if file_id is not None
              else f'{verb} the file {core.quote(shown)}')
    if task is not None:
        detail += f' for the task {core.quote(task["title"])}'
    _file_activity(db, c, 'uploaded', fid, budget_only, detail)
    db.commit()
    return {'c': c, 'fid': fid, 'vid': v['id'], 'version': v['version'], 'rev': rev,
            'mime': info['mime'], 'source_id': sid}


def _make_budget_only(db, pid, fid):
    """A file becomes budget-only: its EARLIER history lines (which name it)
    become budget history too, or a member who may no longer see the file
    would still read its title in the activity list."""
    db.execute('UPDATE pm_files SET budget_only = 1 WHERE id = %s AND project_id = %s', (fid, pid))
    db.execute("UPDATE pm_activity SET entity = 'budget_source', entity_id = NULL "
               "WHERE project_id = %s AND entity = 'file' AND entity_id = %s", (pid, fid))
    core.withdraw_budget(db, pid)


def _finish_store(db, s, data):
    """Steps 2–3 (S3) and the hand-off to the extraction worker, then the
    JSON every upload-like route answers with."""
    _to_s3(db, s['c'].pid, s['fid'], s['vid'], s['version'], data, s['mime'])
    files = _files_out(db, s['c'], fid=s['fid'])
    if not files:
        # Stored — and then the project was deleted while we talked to S3
        # (no lock is held there, on purpose). It is simply gone.
        raise _refuse(404, _NOT_FOUND)
    _enqueue(s['c'].pid, s['fid'], s['vid'])
    out = {'success': True, 'rev': s['rev'], 'file': files[0]}
    if s['source_id']:
        out['source'] = _sources(db, s['c'].pid, source_id=s['source_id'])[0]
    return out


def _upload_max():
    try:
        return int(core.d['get_upload_max']())
    except Exception:
        return 20 * 1024 * 1024


def _too_large(mx):
    return _refuse(413, f'File too large (max {max(1, mx // (1024 * 1024))} MB).')


# ─── Files: text extraction (worker thread) ───────────────────────────────────
# One daemon thread per process works through a queue of (project, file,
# version) IDS — never bytes — so a burst of uploads costs one parser at a
# time and no memory while waiting. A process that dies loses its queue; the
# hourly retry_extractions() picks those rows up.

_queue = queue.Queue()
_pending = set()                # version ids queued or running in THIS process
_worker = None
_worker_lock = threading.Lock()


def _enqueue(pid, fid, vid):
    global _worker
    with _worker_lock:
        if vid in _pending:
            return False
        _pending.add(vid)
        _queue.put((int(pid), int(fid), int(vid)))
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name='pm-extract', daemon=True)
            _worker.start()
    return True


def _work():
    while True:
        pid, fid, vid = _queue.get()
        try:
            _extract_one(pid, fid, vid)
        except Exception as e:      # a database outage included: the row stays '' and is retried
            core.log_failure('extract', e, version_id=vid)
        finally:
            _pending.discard(vid)
            _queue.task_done()


def _extract_one(pid, fid, vid):
    """Read one version's text (and, for an e-mail, its header block) and
    store it. Three separate moments, no connection held in between: read
    the row; read + parse the bytes; then — under the project lock, the same
    order every route takes its locks in — the conditional UPDATE
    (`extract_status = ''`, so a second worker or a re-run changes nothing)
    and, when that changed a row, the project rev so open pages refetch.
    Returns True when it stored a result."""
    get_db = core.d['get_db']
    db = get_db()
    try:
        v = db.execute(
            f"""SELECT {_vcols(db)} FROM pm_file_versions v
                 WHERE v.id = %s AND v.file_id = %s AND v.project_id = %s
                   AND v.preview_of IS NULL AND v.extract_status = ''""", (vid, fid, pid)).fetchone()
    finally:
        db.close()
    if not v:
        return False
    text, info, status = '', None, 'error'
    try:
        data = core.d['file_store'].read_bytes('module_files', v)
        # In a child process with CPU / memory / time limits (a crafted PDF
        # or office file must not pin or kill this worker), and without the
        # app's secrets in its environment. Never raises, never logs; a
        # child that was stopped by a limit answers ok=False → 'error', which
        # the drawer shows as "could not be read" with Try again.
        text, info, ok = project_docs.extract_isolated(
            data, v['filename'], v['mime_type'] or '', want_email=v['kind'] == 'email',
            env=app_config.child_env())
        status = ('done' if (text or info) else 'none') if ok else 'error'
        if not ok:
            core.syslog('PM_EXTRACT_FAILED', pid, file_id=fid, version_id=vid)
        del data
    except Exception as e:
        core.log_failure('extract_read', e, version_id=vid)
        text, info, status = '', None, 'error'
    email_json = json.dumps(info, ensure_ascii=False) if info else None
    db = get_db()
    try:
        if not db.execute('SELECT id FROM pm_projects WHERE id = %s FOR UPDATE', (pid,)).fetchone():
            return False
        got = db.execute(
            "UPDATE pm_file_versions SET extracted_text = %s, email_json = %s, extract_status = %s "
            "WHERE id = %s AND file_id = %s AND project_id = %s AND extract_status = '' RETURNING id",
            (text or None, email_json, status, vid, fid, pid)).fetchone()
        if got:
            # rev only (no activity, updated_at untouched): reading a file is
            # not something a person did to the project.
            db.execute('UPDATE pm_projects SET rev = rev + 1 WHERE id = %s', (pid,))
        db.commit()
        return bool(got)
    finally:
        db.close()


def retry_extractions():
    """Called by projects_module.run_hourly() (leader-gated job, no request,
    no session). Re-runs up to 20 versions still waiting for their text 15
    minutes after upload — their worker's process restarted, or the database
    was away when it finished. A database outage propagates (the job skips
    the run); anything else about one file ends as status 'error' on that
    row, so nothing is retried forever. Returns how many rows got a result."""
    if core is None:
        return 0
    db = core.d['get_db']()
    try:
        rows = db.execute(
            "SELECT id, file_id, project_id FROM pm_file_versions "
            "WHERE extract_status = '' AND preview_of IS NULL "
            "AND created_at < NOW() - INTERVAL '15 minutes' ORDER BY id LIMIT 20").fetchall()
    finally:
        db.close()
    done = 0
    for r in rows:
        with _worker_lock:
            if r['id'] in _pending:     # this process is on it right now
                continue
        if _extract_one(r['project_id'], r['file_id'], r['id']):
            done += 1
    if done:
        core.syslog('PM_EXTRACT_RETRY', count=done)
    return done


# ─── Files: routes ────────────────────────────────────────────────────────────

def _routes_files(app):

    @app.route('/api/projects/<int:pid>/files', methods=['GET'], endpoint='pm_files')
    @core.wrap
    def pm_files(db, uid, pid):
        archived = request.args.get('archived') == '1'
        # Archived files are an editor's view (restore / purge live there).
        c = core.ctx(db, pid, 'edit' if archived else 'view')
        return jsonify({'files': _files_out(db, c, archived=archived)})

    @app.route('/api/projects/<int:pid>/files', methods=['POST'], endpoint='pm_file_upload')
    @core.wrap
    def pm_file_upload(db, uid, pid):
        """multipart: file (required), title?, folder?, file_id? (= a new
        version of that file), line_id? (= also a source of that budget line,
        and the file becomes budget-only)."""
        # Membership, then size, BEFORE the body is parsed: reading
        # request.form makes werkzeug spool the whole upload to a temp file.
        core.ctx(db, pid)
        db.rollback()
        mx = _upload_max()
        if (request.content_length or 0) > mx + _SIZE_SLACK:
            raise _too_large(mx)
        # Rights next (no lock, nothing stored): a member who may not edit —
        # or may not see the budget, when a line is named — is refused before
        # a byte of the file is kept.
        raw_line = (request.form.get('line_id') or '').strip() or None
        raw_file = (request.form.get('file_id') or '').strip() or None
        raw_task = (request.form.get('task_id') or '').strip() or None
        line_n = core.to_int(raw_line, 'Budget line') if raw_line is not None else None
        file_n = core.to_int(raw_file, 'File') if raw_file is not None else None
        task_n = core.to_int(raw_task, 'Task') if raw_task is not None else None
        _upload_ctx(db, pid, line_id=line_n, file_id=file_n, task_id=task_n)
        db.rollback()
        up = request.files.get('file')
        if up is None:
            raise _refuse(400, 'Select a file to upload.')
        data = up.read(mx + 1)
        if len(data) > mx:
            raise _too_large(mx)
        if not data:
            raise _refuse(400, 'That file is empty.')
        filename = _clean_filename(up.filename)
        title = core.clean_text(request.form.get('title'), core.caps['title'], 'Title', line=True)
        folder = core.clean_text(request.form.get('folder'), core.caps['short'], 'Folder', line=True)
        s = _store(db, pid, data, filename, up.mimetype or '', title=title, folder=folder,
                   file_id=file_n, line_id=line_n, task_id=task_n)
        core.syslog('PM_FILE_UPLOAD', pid, file_id=s['fid'], version_id=s['vid'],
                    **({'task_id': task_n} if task_n is not None else {}))
        return jsonify(_finish_store(db, s, data))

    @app.route('/api/projects/<int:pid>/files/<int:fid>', methods=['GET'], endpoint='pm_file_detail')
    @core.wrap
    def pm_file_detail(db, uid, pid, fid):
        """One file: its versions and — for the chosen version (default: the
        current one) — the e-mail header block or the first part of its text."""
        c = core.ctx(db, pid)
        f = _file(db, c, fid, 'any')
        raw = request.args.get('version')
        if raw is None:
            vid = f['current_version_id']
        elif re.fullmatch(r'\d{1,10}', raw):
            vid = int(raw)
        else:
            raise _refuse(404, _NOT_FOUND)
        v = _version(db, f, vid or 0, extra=(
            f', substr(v.extracted_text, 1, {_TEXT_PREVIEW}) AS text_head, '
            f'(char_length(v.extracted_text) > {_TEXT_PREVIEW}) AS text_more, v.email_json'))
        versions = db.execute(
            """SELECT v.id, v.version, v.filename, v.mime_type, v.kind, v.file_size, v.uploader_name,
                      v.created_at::timestamptz AS at_tz
                 FROM pm_file_versions v
                WHERE v.file_id = %s AND v.project_id = %s AND v.preview_of IS NULL
                ORDER BY v.version DESC""", (fid, pid)).fetchall()
        email, text, more = None, v['text_head'] or '', bool(v['text_more'])
        if v['email_json']:
            try:
                e = json.loads(v['email_json'])
            except ValueError:
                e = None
            if isinstance(e, dict):
                email = {k: str(e.get(k) or '') for k in
                         ('from', 'from_name', 'from_email', 'to', 'cc', 'date', 'subject')}
                # The attachment's type is what the SENDER claimed: not sent.
                email['attachments'] = [
                    {'index': a.get('index'), 'name': str(a.get('name') or ''), 'size': a.get('size') or 0}
                    for a in (e.get('attachments') or []) if isinstance(a, dict)]
                # For an e-mail the text IS the message body (the headers are
                # in `email`; extracted_text repeats them for search).
                body_text = str(e.get('body_text') or '')
                text, more = body_text[:_TEXT_PREVIEW], len(body_text) > _TEXT_PREVIEW
        # The drawer's own count (its thread fetches the comments itself).
        # `_file()` above already refused a file this reader may not see;
        # the join keeps `can_see_file_sql` at the site of the count anyway,
        # so no later edit here can become the read that leaks one.
        ncomments = db.execute(
            f"""SELECT {core.file_comment_count_sql('f.id', 'f.project_id')} AS n FROM pm_files f
                 WHERE f.id = %s AND f.project_id = %s AND {core.can_see_file_sql(c)}""",
            (fid, pid)).fetchone()['n']
        out = {
            'file': {'id': f['id'], 'title': f['title'] or v['filename'], 'folder': f['folder'] or '',
                     'budget_only': bool(f['budget_only']), 'archived': f['deleted_at'] is not None,
                     'task_id': f['task_id'],
                     'current_version_id': f['current_version_id'], 'comment_count': ncomments},
            'version_id': v['id'],
            'versions': [{'id': r['id'], 'version': r['version'], 'filename': r['filename'],
                          'mime': r['mime_type'] or 'application/octet-stream', 'kind': r['kind'],
                          'size': r['file_size'] or 0, 'uploaded_by': r['uploader_name'] or '',
                          'at': core.ts(r['at_tz'])} for r in versions],
            'email': email, 'text': text, 'text_more': more,
            'extract_status': v['extract_status'] or ''}
        if c.can_budget:
            out['file']['used_by_lines'] = [r['line_id'] for r in db.execute(
                """SELECT DISTINCT s.line_id FROM pm_budget_sources s
                     JOIN pm_budget_lines l ON l.id = s.line_id AND l.project_id = s.project_id
                    WHERE s.project_id = %s AND s.kind = 'file' AND s.file_id = %s
                      AND l.deleted_at IS NULL ORDER BY s.line_id""", (pid, fid)).fetchall()]
        return jsonify(out)

    @app.route('/api/projects/<int:pid>/files/<int:fid>/compare', methods=['GET'], endpoint='pm_file_compare')
    @core.wrap
    def pm_file_compare(db, uid, pid, fid):
        """Compare two versions' TEXT (3.78.0): ?a=<older vid>&b=<newer vid>.
        Works on whatever text extraction got out of them — Word, PDF, text,
        e-mail, slides; formatting / layout changes are not seen. Read-only.
        Answers {available: false, reason} when either side has no text yet."""
        c = core.ctx(db, pid)
        f = _file(db, c, fid, 'any')
        ids = []
        for k in ('a', 'b'):
            raw = request.args.get(k) or ''
            if not re.fullmatch(r'\d{1,10}', raw):
                raise _refuse(400, 'Select two versions to compare.')
            ids.append(int(raw))
        va, vb = (_version(db, f, i, extra=', v.extracted_text, v.email_json') for i in ids)
        if va['version'] > vb['version']:
            va, vb = vb, va
        head = {'a': {'id': va['id'], 'version': va['version'], 'filename': va['filename']},
                'b': {'id': vb['id'], 'version': vb['version'], 'filename': vb['filename']}}
        for v in (va, vb):
            if (v['extract_status'] or '') == '':
                return jsonify(dict(head, available=False,
                                    reason=f"The system continues to read version {v['version']}. Try again in a short time."))
            if not (v['extracted_text'] or '').strip():
                return jsonify(dict(head, available=False,
                                    reason=f"The system could not read text from version {v['version']} "
                                           "(a scan, an image or a type that it cannot read). Thus, you cannot compare it."))
        texts = _compare_text(va), _compare_text(vb)
        db.close()      # no connection is held while the texts are compared
        out = _text_diff(*texts)
        return jsonify(dict(head, available=True, **out))

    @app.route('/api/projects/<int:pid>/files/<int:fid>', methods=['PUT'], endpoint='pm_file_update')
    @core.wrap
    def pm_file_update(db, uid, pid, fid):
        """Rename / move / (with budget rights) change who can see the file."""
        c = core.ctx(db, pid, 'edit', lock=True)
        f = _file(db, c, fid)
        body, new = core.body(), {}
        if 'title' in body:
            new['title'] = core.clean_text(body['title'], core.caps['title'], 'Title',
                                           required=True, line=True)
        if 'folder' in body:
            new['folder'] = core.clean_text(body['folder'], core.caps['short'], 'Folder', line=True)
        if 'budget_only' in body:
            new['budget_only'] = core.to_flag(body['budget_only'], 'Budget only')
        if 'task_id' in body:
            t = core.live_task(db, pid, body['task_id']) if body['task_id'] is not None else None
            new['task_id'] = t['id'] if t else None
        new = {k: v for k, v in new.items()
               if (int(f[k] or 0) if k == 'budget_only' else
                   (f[k] if k == 'task_id' else (f[k] or ''))) != v}
        if new.get('budget_only') == 1 and new.get('task_id', f['task_id']) is not None:
            raise _refuse(400, _TASK_FILE_BUDGET)
        if new.get('task_id') is not None and int(new.get('budget_only', f['budget_only']) or 0):
            raise _refuse(400, _TASK_FILE_BUDGET)
        if 'budget_only' in new and not c.can_budget:
            raise _refuse(403, 'Only persons who can see the budget can change that.')
        if not new:
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'],
                            'file': _files_out(db, c, fid=fid)[0]})
        if new.get('budget_only') == 1:
            _make_budget_only(db, pid, fid)
        sets = ', '.join(f'{k} = %s' for k in new)          # keys from the four above
        db.execute(f'UPDATE pm_files SET {sets} WHERE id = %s AND project_id = %s',
                   (*new.values(), fid, pid))
        name = core.quote(new.get('title', f['title']))
        bits = []
        if 'title' in new:
            bits.append(f"renamed the file {core.quote(f['title'])} to {name}")
        if 'folder' in new:
            bits.append(f'moved the file {name}')
        if 'budget_only' in new:
            bits.append(f'made the file {name} ' + ('budget-only' if new['budget_only']
                                                     else 'visible to everyone on the project'))
        if 'task_id' in new:
            if new['task_id']:
                tt = core.live_task(db, pid, new['task_id'])
                bits.append(f"attached the file {name} to the task {core.quote(tt['title'])}")
            else:
                bits.append(f'detached the file {name} from its task')
        rev = core.touch(db, pid)
        _file_activity(db, c, 'updated', fid, new.get('budget_only', f['budget_only']), ', '.join(bits))
        db.commit()
        core.syslog('PM_FILE_UPDATE', pid, file_id=fid)
        return jsonify({'success': True, 'rev': rev, 'file': _files_out(db, c, fid=fid)[0]})

    @app.route('/api/projects/<int:pid>/files/<int:fid>', methods=['DELETE'], endpoint='pm_file_archive')
    @core.wrap
    def pm_file_archive(db, uid, pid, fid):
        """Deleting a file ARCHIVES it: the file and every version row
        (cached previews too) are stamped, each database copy is gzipped in
        place, and the S3 objects are KEPT. Only purge destroys bytes."""
        c = core.ctx(db, pid, 'edit', lock=True)
        f = _file(db, c, fid)
        for r in db.execute(
                'SELECT id FROM pm_file_versions WHERE file_id = %s AND project_id = %s '
                'AND file_data IS NOT NULL AND COALESCE(is_compressed, 0) = 0', (fid, pid)).fetchall():
            # One blob in memory at a time.
            raw = bytes(db.execute(
                'SELECT file_data FROM pm_file_versions WHERE id = %s AND file_id = %s '
                'AND project_id = %s', (r['id'], fid, pid)).fetchone()['file_data'])
            packed = gzip.compress(raw, compresslevel=6)   # 9 cost much more time under the project lock for ~1% size
            if len(packed) < len(raw):
                db.execute('UPDATE pm_file_versions SET file_data = %s, is_compressed = 1 '
                           'WHERE id = %s AND file_id = %s AND project_id = %s',
                           (packed, r['id'], fid, pid))
        db.execute('UPDATE pm_file_versions SET deleted_at = CURRENT_TIMESTAMP '
                   'WHERE file_id = %s AND project_id = %s', (fid, pid))
        db.execute('UPDATE pm_files SET deleted_at = CURRENT_TIMESTAMP, deleted_by = %s '
                   'WHERE id = %s AND project_id = %s', (uid, fid, pid))
        rev = core.touch(db, pid)
        _file_activity(db, c, 'archived', fid, f['budget_only'],
                       f"archived the file {core.quote(f['title'])}")
        db.commit()
        core.syslog('PM_FILE_ARCHIVE', pid, file_id=fid)
        return jsonify({'success': True, 'rev': rev, 'archived': fid})

    @app.route('/api/projects/<int:pid>/files/<int:fid>/restore', methods=['POST'],
               endpoint='pm_file_restore')
    @core.wrap
    def pm_file_restore(db, uid, pid, fid):
        c = core.ctx(db, pid, 'edit', lock=True)
        f = _file(db, c, fid, 'archived')
        n = db.execute('SELECT COUNT(*) AS n FROM pm_files WHERE project_id = %s AND deleted_at IS NULL',
                       (pid,)).fetchone()['n']
        if n >= core.limits['files']:
            raise _refuse(400, f"This project has the maximum of {core.limits['files']} files.")
        for r in db.execute(
                'SELECT id FROM pm_file_versions WHERE file_id = %s AND project_id = %s '
                'AND file_data IS NOT NULL AND COALESCE(is_compressed, 0) = 1', (fid, pid)).fetchall():
            packed = bytes(db.execute(
                'SELECT file_data FROM pm_file_versions WHERE id = %s AND file_id = %s '
                'AND project_id = %s', (r['id'], fid, pid)).fetchone()['file_data'])
            db.execute('UPDATE pm_file_versions SET file_data = %s, is_compressed = 0 '
                       'WHERE id = %s AND file_id = %s AND project_id = %s',
                       (gzip.decompress(packed), r['id'], fid, pid))
        # A row with no database copy has nothing compressed either way.
        db.execute('UPDATE pm_file_versions SET deleted_at = NULL, is_compressed = 0 '
                   'WHERE file_id = %s AND project_id = %s', (fid, pid))
        db.execute('UPDATE pm_files SET deleted_at = NULL, deleted_by = NULL '
                   'WHERE id = %s AND project_id = %s', (fid, pid))
        rev = core.touch(db, pid)
        _file_activity(db, c, 'restored', fid, f['budget_only'],
                       f"restored the file {core.quote(f['title'])}")
        db.commit()
        core.syslog('PM_FILE_RESTORE', pid, file_id=fid)
        return jsonify({'success': True, 'rev': rev, 'file': _files_out(db, c, fid=fid)[0]})

    @app.route('/api/projects/<int:pid>/files/<int:fid>/purge', methods=['POST'], endpoint='pm_file_purge')
    @core.wrap
    def pm_file_purge(db, uid, pid, fid):
        """The ONLY route that destroys a file's bytes: the owner, and only
        for a file that is already archived — so it can never hit a live
        one. The S3 objects go AFTER the commit that removed the rows (a
        rolled-back purge must not have lost them)."""
        c = core.ctx(db, pid, 'owner', lock=True)
        if c.archived:
            raise _refuse(403, 'This project is archived.')
        core.url_id(fid)
        f = db.execute('SELECT * FROM pm_files WHERE id = %s AND project_id = %s FOR UPDATE',
                       (fid, pid)).fetchone()
        if not f:
            raise _refuse(404, _NOT_FOUND)
        if f['deleted_at'] is None:
            raise _refuse(400, 'Archive the file first.')
        keys = [r['s3_key'] for r in db.execute(
            "SELECT s3_key FROM pm_file_versions WHERE file_id = %s AND project_id = %s "
            "AND s3_key IS NOT NULL AND s3_key <> ''", (fid, pid)).fetchall()]
        # Version rows cascade; a budget source that cited the file keeps its
        # row with file_id NULL (shown as "file missing"). Its COMMENTS do
        # not cascade — pm_comments.file_id is a plain INTEGER — so the sweep
        # is ours to call: the thread goes with the bytes, and the unread
        # mentions inside it go too (their link would land on nothing).
        # Archiving leaves both alone; only this route destroys anything.
        ncomments = core.purge_file_comments(db, pid, fid)
        db.execute('DELETE FROM pm_files WHERE id = %s AND project_id = %s', (fid, pid))
        rev = core.touch(db, pid)
        _file_activity(db, c, 'purged', fid, f['budget_only'],
                       f"permanently deleted the file {core.quote(f['title'])}")
        db.commit()
        core.s3_cleanup(keys, pid)
        core.syslog('PM_FILE_PURGE', pid, file_id=fid,
                    **({'comments': ncomments} if ncomments else {}))
        return jsonify({'success': True, 'rev': rev, 'purged': fid})

    @app.route('/api/projects/<int:pid>/files/<int:fid>/v/<int:vid>/reextract', methods=['POST'],
               endpoint='pm_file_reextract')
    @core.wrap
    def pm_file_reextract(db, uid, pid, fid, vid):
        """"Try again" for a file whose text could not be read: re-queued when
        its status is 'error', or still '' (waiting) more than 2 minutes
        after upload. Anything else answers queued: false — nothing to do."""
        c = core.ctx(db, pid, 'edit', lock=True)
        f = _file(db, c, fid)
        v = _version(db, f, vid, extra=", (v.created_at < NOW() - INTERVAL '2 minutes') AS stale")
        status, rev, queued = v['extract_status'] or '', c.project['rev'], False
        if status == 'error':
            db.execute("UPDATE pm_file_versions SET extract_status = '' WHERE id = %s AND file_id = %s "
                       "AND project_id = %s AND extract_status = 'error'", (vid, fid, pid))
            rev, status = core.touch(db, pid), ''
            db.commit()
            queued = True
        elif status == '' and v['stale']:
            db.rollback()
            queued = True
        if queued:
            _enqueue(pid, fid, vid)         # a no-op when this process is already on it
            core.syslog('PM_FILE_REEXTRACT', pid, file_id=fid, version_id=vid)
        out = {'success': True, 'rev': rev, 'queued': queued, 'extract_status': status}
        if rev == c.project['rev']:
            out['unchanged'] = True         # no rev was written: see PM.applyWrite
        return jsonify(out)

    @app.route('/api/projects/<int:pid>/files/<int:fid>/v/<int:vid>/attachments/<int:n>/save',
               methods=['POST'], endpoint='pm_file_attachment_save')
    @core.wrap
    def pm_file_attachment_save(db, uid, pid, fid, vid, n):
        """Save attachment `n` of a stored e-mail as a NEW project file (same
        folder, and budget-only when the e-mail is). The attachment's bytes
        are treated like any upload: its type is sniffed here — the type in
        the message is whatever the sender claimed."""
        c = core.ctx(db, pid, 'edit')
        f = _file(db, c, fid)
        v = _version(db, f, vid)
        if v['kind'] != 'email':
            raise _refuse(404, _NOT_FOUND)
        mx = _upload_max()
        # Parsed in the limited child (a crafted e-mail must not cost this
        # worker gigabytes or minutes); it refuses an attachment over mx.
        src = _read(db, v)
        got = project_docs.email_attachment_isolated(src, v['filename'], n, mx + 1,
                                                     env=app_config.child_env())
        del src
        if not got:
            raise _refuse(404, _NOT_FOUND)
        name, _claimed, data = got
        if len(data) > mx:
            raise _too_large(mx)
        name = _clean_filename(name)
        s = _store(db, pid, data, name, '', title=name[:core.caps['title']], from_file=fid, verb='saved')
        core.syslog('PM_FILE_ATTACHMENT_SAVE', pid, file_id=s['fid'], version_id=s['vid'], from_file_id=fid)
        return jsonify(_finish_store(db, s, data))

    @app.route('/projects/<int:pid>/files/<int:fid>/v/<int:vid>/download', methods=['GET'],
               endpoint='pm_file_download')
    @core.wrap
    def pm_file_download(db, uid, pid, fid, vid):
        """A version's bytes. A download unless `?inline=1` AND the stored
        type (sniffed from the bytes at upload, never the browser's claim) is
        one that is safe to show in place — a PDF, an image or plain text.
        html / svg / anything unknown was stored as application/octet-stream
        and can only ever be downloaded."""
        c = core.ctx(db, pid)
        f = _file(db, c, fid, 'any')
        v = _version(db, f, vid)
        data = _read(db, v)
        ctype, inline_ok = core.d['served_type'](v['mime_type'])
        inline = bool(request.args.get('inline') == '1' and inline_ok and v['kind'] in _INLINE_KINDS)
        return _doc_response(
            data, ctype,
            core.d['safe_content_disposition'](_header_name(v['filename'], v['id']), inline),
            sandbox=not (inline and v['kind'] in ('pdf', 'image')))

    @app.route('/projects/<int:pid>/files/<int:fid>/v/<int:vid>/preview.pdf', methods=['GET'],
               endpoint='pm_file_preview')
    @core.wrap
    def pm_file_preview(db, uid, pid, fid, vid):
        """A PDF to look at: a PDF version as it is; an office document
        converted by LibreOffice once and kept as a preview row (the one GET
        here that stores something — see the module docstring)."""
        c = core.ctx(db, pid)
        f = _file(db, c, fid, 'any')
        v = _version(db, f, vid)
        if v['kind'] == 'pdf':
            pdf = _read(db, v)
        elif v['kind'] == 'office' and _ext(v['filename']) in _OFFICE_EXTS:
            pdf = _office_preview(db, pid, fid, v)
        else:
            raise _refuse(404, _NO_PREVIEW)
        return _doc_response(
            pdf, 'application/pdf',
            core.d['safe_content_disposition'](f'preview_{int(vid)}.pdf', True), sandbox=False)


# Office previews cost a LibreOffice run (seconds, hundreds of MB). Per
# worker process (3.49.0 security review): at most _PREVIEW_SLOTS at once,
# ONE run per version at a time (a second viewer gets 503 "being prepared"
# and the drawer retries), and a version that could not be converted is not
# tried again for _PREVIEW_FAIL_TTL seconds — the drawer asks for the
# preview every time it opens. A successful run is cached as the preview row.
_PREVIEW_SLOTS = threading.BoundedSemaphore(2)
_PREVIEW_MU = threading.Lock()
_PREVIEW_BUSY = set()
_PREVIEW_FAILED = {}             # version id -> time.monotonic() of the failure
_PREVIEW_FAIL_TTL = 600
_PREVIEW_FAILED_MAX = 2000
_PREVIEW_BUSY_MSG = 'The system prepares the preview. Try again in a short time.'


def _office_preview(db, pid, fid, v):
    cached = db.execute(
        f"""SELECT {_vcols(db)} FROM pm_file_versions v
             WHERE v.preview_of = %s AND v.file_id = %s AND v.project_id = %s""",
        (v['id'], fid, pid)).fetchone()
    if cached:
        return _read(db, cached)
    vid = v['id']
    with _PREVIEW_MU:
        failed = _PREVIEW_FAILED.get(vid)
        if failed is not None and time.monotonic() - failed < _PREVIEW_FAIL_TTL:
            raise _refuse(404, _NO_PREVIEW)
        if vid in _PREVIEW_BUSY:
            raise _refuse(503, _PREVIEW_BUSY_MSG)
        if not _PREVIEW_SLOTS.acquire(blocking=False):
            raise _refuse(503, _PREVIEW_BUSY_MSG)
        _PREVIEW_BUSY.add(vid)
    try:
        src = _read(db, v)                   # ends the read transaction first
        try:
            # Only the extension reaches the converter (its temp file, its
            # process list) — never the person's filename.
            pdf = core.d['office_to_pdf'](src, 'file.' + _ext(v['filename']))
        except Exception as e:
            core.log_failure('office_preview', e, version_id=vid)
            pdf = None
        del src
        if not pdf and getattr(core.d['office_to_pdf'], 'was_busy', lambda: False)():
            # Every converter slot was taken: not a broken file — no
            # remembered failure, the page retries ("being prepared").
            raise _refuse(503, _PREVIEW_BUSY_MSG)
        if not pdf or bytes(pdf[:5]) != b'%PDF-':
            with _PREVIEW_MU:
                if len(_PREVIEW_FAILED) >= _PREVIEW_FAILED_MAX:
                    _PREVIEW_FAILED.clear()
                _PREVIEW_FAILED[vid] = time.monotonic()
            raise _refuse(404, _NO_PREVIEW)
    finally:
        with _PREVIEW_MU:
            _PREVIEW_BUSY.discard(vid)
        _PREVIEW_SLOTS.release()
    pdf = bytes(pdf)
    if len(pdf) <= _PREVIEW_CACHE_MAX:
        try:
            _cache_preview(db, pid, fid, v['id'], pdf)
        except core.d['db_unavailable']:
            raise
        except Exception as e:              # the person still gets their preview
            try:
                db.rollback()
            except Exception:
                pass
            core.log_failure('preview_cache', e, version_id=v['id'])
    return pdf


def _cache_preview(db, pid, fid, vid, pdf):
    """Keep a converted PDF as the preview row of version `vid` — the same
    three steps as an upload. INSERT … SELECT from the source row, so a
    version that was purged meanwhile inserts nothing; two people previewing
    at once: the unique index on preview_of lets one row in (ON CONFLICT DO
    NOTHING) and the other request simply serves the PDF it made. The row
    copies the source's deleted_at, so a preview made of an archived file is
    archived with it."""
    fs = core.d['file_store']
    # The project row first, like every module write: the INSERT's FK checks
    # would otherwise lock pm_files before pm_projects and could deadlock a
    # purge / project delete that holds them the other way round.
    db.execute('SELECT 1 FROM pm_projects WHERE id = %s FOR KEY SHARE', (pid,))
    got = db.execute(
        """INSERT INTO pm_file_versions (file_id, project_id, version, filename, mime_type, kind,
                                         file_size, file_data, content_sha256, extract_status,
                                         preview_of, deleted_at)
           SELECT v.file_id, v.project_id, -v.version, 'preview.pdf', 'application/pdf', 'pdf',
                  %s, %s, %s, 'none', v.id, v.deleted_at
             FROM pm_file_versions v
            WHERE v.id = %s AND v.file_id = %s AND v.project_id = %s AND v.preview_of IS NULL
        ON CONFLICT DO NOTHING RETURNING id, version""",
        (len(pdf), pdf, fs.sha256_hex(pdf), vid, fid, pid)).fetchone()
    db.commit()
    if got:
        _to_s3(db, pid, fid, got['id'], got['version'], pdf, 'application/pdf')


# ─── Notes ────────────────────────────────────────────────────────────────────

def _note(db, pid, nid):
    """The live note `nid` OF THIS PROJECT, or 404."""
    core.url_id(nid)
    n = db.execute(
        'SELECT n.*, n.updated_at::timestamptz AS updated_tz FROM pm_notes n '
        'WHERE n.id = %s AND n.project_id = %s AND n.deleted_at IS NULL', (nid, pid)).fetchone()
    if not n:
        raise _refuse(404, _NOT_FOUND)
    return n


def _safe_html(html):
    """Note HTML on its way OUT (JSON, PDF, Word): sanitized again, whatever
    the row holds. If it can not be sanitized it is sent as plain text."""
    try:
        return project_docs.sanitize_note_html(html or '')
    except Exception:
        return str(Markup.escape(project_docs.html_to_text(html or '')))


def _note_html_in(v):
    """body_html from a request → the sanitized HTML that is stored. Over the
    limit (before OR after sanitizing) is a 413 — never a truncation."""
    if not isinstance(v, str):
        raise _refuse(400, 'Note must be text.')
    if len(v) > project_docs.NOTE_HTML_MAX:
        raise _refuse(413, _TOO_LONG)
    try:
        out = project_docs.sanitize_note_html(v)
    except ValueError:
        raise _refuse(413, _TOO_LONG)
    try:
        out.encode('utf-8')
    except UnicodeEncodeError:      # a lone surrogate: PostgreSQL can't store it
        raise _refuse(400, 'The note has characters that the system cannot read.')
    return out


def _note_head(n, **over):
    return {'id': n['id'], 'title': over.get('title', n['title']), 'rev': over.get('rev', n['rev']),
            'updated_name': over.get('updated_name', n['updated_name'] or ''),
            'updated_at': core.ts(over.get('updated_tz', n['updated_tz']))}


def _note_full(n):
    return dict(_note_head(n), body_html=_safe_html(n['body_html']))


def _keep_version(db, n, uid, force=False):
    """Keep the note's CURRENT text — the text a save is about to replace —
    as a version, credited to whoever wrote it (the note's updated_by). Cut
    when the saver is someone else, when the newest version is more than 10
    minutes old, or when there is none (or always, for a restore): one
    person's typing leaves a version every ten minutes, not one per autosave.
    The newest 50 are kept. Returns True when a row was written."""
    if not force:
        last = db.execute(
            f"SELECT (created_at > NOW() - INTERVAL '{_NOTE_VERSION_GAP}') AS fresh "
            "FROM pm_note_versions WHERE note_id = %s AND project_id = %s ORDER BY id DESC LIMIT 1",
            (n['id'], n['project_id'])).fetchone()
        if last and last['fresh'] and n['updated_by'] == uid:
            return False
    db.execute(
        'INSERT INTO pm_note_versions (note_id, project_id, title, body_html, saved_by, saver_name) '
        'VALUES (%s, %s, %s, %s, %s, %s)',
        (n['id'], n['project_id'], n['title'], n['body_html'] or '', n['updated_by'],
         n['updated_name'] or ''))
    db.execute(
        'DELETE FROM pm_note_versions WHERE note_id = %s AND project_id = %s AND id NOT IN '
        '(SELECT id FROM pm_note_versions WHERE note_id = %s AND project_id = %s '
        'ORDER BY id DESC LIMIT %s)',
        (n['id'], n['project_id'], n['id'], n['project_id'], _NOTE_VERSIONS))
    return True


def _write_note(db, c, n, title, html):
    """The save itself: atomic on the note's own rev (`AND rev = %s`) — of
    two saves made from the same text exactly one matches."""
    return db.execute(
        'UPDATE pm_notes SET title = %s, body_html = %s, body_text = %s, rev = rev + 1, '
        'updated_by = %s, updated_name = %s, updated_at = CURRENT_TIMESTAMP '
        'WHERE id = %s AND project_id = %s AND deleted_at IS NULL AND rev = %s '
        'RETURNING rev, updated_at::timestamptz AS updated_tz',
        (title, html, project_docs.html_to_text(html), c.uid, c.name, n['id'], c.pid, n['rev'])).fetchone()


def _note_write_ctx(db, pid, nid):
    """ctx + the locked note for a write to note `nid` → (c, n).

    The need level comes from the NOTE (3.75.0): a meeting's notes
    (meeting_id set) may be written by every member, viewers included
    ('contribute' → c.can_note — the owner's decision); any other note stays
    'edit'. ctx runs before the note is known, so meeting_id is peeked
    first (scoped to the project, unlocked; a missing note asks for 'edit'
    and then 404s as before — a non-member gets ctx's 404 either way), and
    re-checked on the row read UNDER the project lock: a meeting deleted in
    between turns its note into an ordinary one (meeting_id NULL), which a
    viewer may no longer write."""
    core.url_id(nid)
    peek = db.execute('SELECT meeting_id FROM pm_notes WHERE id = %s AND project_id = %s '
                      'AND deleted_at IS NULL', (nid, pid)).fetchone()
    meeting = bool(peek and peek['meeting_id'])
    c = core.ctx(db, pid, 'contribute' if meeting else 'edit', lock=True)
    n = _note(db, pid, nid)
    if not (c.can_note if n['meeting_id'] else c.can_edit):
        raise _refuse(403, 'You have view-only access to this project.')
    return c, n


def _conflict(n):
    return _refuse(409, 'A different user changed this note.', current={
        'rev': n['rev'], 'title': n['title'], 'body_html': _safe_html(n['body_html']),
        'updated_name': n['updated_name'] or '', 'updated_at': core.ts(n['updated_tz'])})


def _routes_notes(app):

    @app.route('/api/projects/<int:pid>/notes', methods=['GET'], endpoint='pm_notes')
    @core.wrap
    def pm_notes(db, uid, pid):
        """Every live note, meeting notes included (3.75.0): they carry
        meeting_id / meeting_title / meeting_date so the Notes tab can chip
        them ("Meeting · <date>") and offer "Open meeting" — and search, PDF
        and Word work on them like on any note."""
        core.ctx(db, pid)
        rows = db.execute(
            'SELECT n.id, n.title, n.rev, n.updated_name, n.updated_at::timestamptz AS updated_tz, '
            '       mt.id AS meeting_id, mt.title AS meeting_title, mt.meeting_date '
            'FROM pm_notes n '
            'LEFT JOIN pm_meetings mt ON mt.id = n.meeting_id AND mt.project_id = n.project_id '
            'WHERE n.project_id = %s AND n.deleted_at IS NULL '
            'ORDER BY n.updated_at DESC, n.id DESC', (pid,)).fetchall()
        return jsonify({'notes': [dict(_note_head(r), meeting_id=r['meeting_id'],
                                       meeting_title=(r['meeting_title'] or '') if r['meeting_id'] else '',
                                       meeting_date=core.iso(r['meeting_date']))
                                  for r in rows]})

    @app.route('/api/projects/<int:pid>/notes', methods=['POST'], endpoint='pm_note_create')
    @core.wrap
    def pm_note_create(db, uid, pid):
        c = core.ctx(db, pid, 'edit', lock=True)
        title = core.clean_text(core.body().get('title'), core.caps['title'], 'Title', line=True) or 'Untitled'
        n = db.execute('SELECT COUNT(*) AS n FROM pm_notes WHERE project_id = %s AND deleted_at IS NULL',
                       (pid,)).fetchone()['n']
        if n >= core.limits['notes']:
            raise _refuse(400, f"This project has the maximum of {core.limits['notes']} notes.")
        nid = db.execute(
            'INSERT INTO pm_notes (project_id, title, updated_by, updated_name, created_by) '
            'VALUES (%s, %s, %s, %s, %s) RETURNING id', (pid, title, uid, c.name, uid)).fetchone()['id']
        rev = core.touch(db, pid)
        core.activity(db, c, 'created', 'note', nid, f'created the note {core.quote(title)}')
        db.commit()
        core.syslog('PM_NOTE_CREATE', pid, note_id=nid)
        return jsonify({'success': True, 'rev': rev, 'note': _note_full(_note(db, pid, nid))})

    @app.route('/api/projects/<int:pid>/notes/<int:nid>', methods=['GET'], endpoint='pm_note')
    @core.wrap
    def pm_note(db, uid, pid, nid):
        core.ctx(db, pid)
        n = _note(db, pid, nid)
        # meeting_id rides along so an editor opened from a link knows whose
        # rights apply (a meeting note: PM.can.note; else PM.can.edit).
        return jsonify({'note': dict(_note_full(n), meeting_id=n['meeting_id'])})

    @app.route('/api/projects/<int:pid>/notes/<int:nid>', methods=['PUT'], endpoint='pm_note_update')
    @core.wrap
    def pm_note_update(db, uid, pid, nid):
        """{title?, body_html?, base_rev} — the autosave. base_rev is the rev
        the editor loaded; anything else in the row means someone saved in
        between → 409 with their text (the client offers "load theirs" /
        "keep mine as a copy"; it never overwrites silently).

        Typing does NOT bump the project rev (every open page would refetch
        every few seconds) and writes history / syslog only when it cuts a
        version; a rename does bump it — the notes list shows titles.
        A meeting's notes take 'contribute' (viewers too), see _note_write_ctx."""
        c, n = _note_write_ctx(db, pid, nid)
        body = core.body()
        base = core.to_int(body.get('base_rev'), 'base_rev', lo=0)
        title, html = n['title'], n['body_html'] or ''
        if 'title' in body:
            title = core.clean_text(body['title'], core.caps['title'], 'Title', line=True) or 'Untitled'
        if 'body_html' in body:
            html = _note_html_in(body['body_html'])
        if base != n['rev']:
            raise _conflict(n)
        if title == n['title'] and html == (n['body_html'] or ''):
            return jsonify({'success': True, 'note': _note_head(n)})    # nothing to save
        cut = _keep_version(db, n, uid)
        row = _write_note(db, c, n, title, html)
        if not row:
            # Unreachable while every note write holds the project lock —
            # but the conditional UPDATE is the rule, so honour its answer.
            db.rollback()
            raise _conflict(_note(db, pid, nid))
        renamed = title != n['title']
        out = {'success': True}
        if renamed:
            out['rev'] = core.touch(db, pid)
            core.activity(db, c, 'updated', 'note', nid,
                          f"renamed the note {core.quote(n['title'])} to {core.quote(title)}")
        elif cut:
            core.activity(db, c, 'updated', 'note', nid, f'edited the note {core.quote(title)}')
        db.commit()
        if renamed or cut:
            core.syslog('PM_NOTE_SAVE', pid, note_id=nid)
        out['note'] = _note_head(n, title=title, rev=row['rev'], updated_name=c.name,
                                 updated_tz=row['updated_tz'])
        return jsonify(out)

    @app.route('/api/projects/<int:pid>/notes/<int:nid>', methods=['DELETE'], endpoint='pm_note_delete')
    @core.wrap
    def pm_note_delete(db, uid, pid, nid):
        """Soft delete. A meeting's notes are refused (409): they belong to
        the meeting — deleting the MEETING turns them into an ordinary note,
        so nothing typed is ever lost by accident."""
        c = core.ctx(db, pid, 'edit', lock=True)
        n = _note(db, pid, nid)
        if n['meeting_id']:
            raise _refuse(409, "These are the notes of a meeting. Delete the meeting. "
                               'Then its notes stay as a usual note.')
        db.execute('UPDATE pm_notes SET deleted_at = CURRENT_TIMESTAMP WHERE id = %s AND project_id = %s',
                   (nid, pid))
        rev = core.touch(db, pid)
        core.activity(db, c, 'deleted', 'note', nid, f"deleted the note {core.quote(n['title'])}")
        db.commit()
        core.syslog('PM_NOTE_DELETE', pid, note_id=nid)
        return jsonify({'success': True, 'rev': rev, 'deleted': nid})

    @app.route('/api/projects/<int:pid>/notes/<int:nid>/versions', methods=['GET'],
               endpoint='pm_note_versions')
    @core.wrap
    def pm_note_versions(db, uid, pid, nid):
        core.ctx(db, pid)
        _note(db, pid, nid)
        rows = db.execute(
            'SELECT id, title, saver_name, created_at::timestamptz AS at_tz FROM pm_note_versions '
            'WHERE note_id = %s AND project_id = %s ORDER BY id DESC LIMIT %s',
            (nid, pid, _NOTE_VERSIONS)).fetchall()
        return jsonify({'versions': [{'id': r['id'], 'title': r['title'] or '',
                                      'saver_name': r['saver_name'] or '', 'at': core.ts(r['at_tz'])}
                                     for r in rows]})

    def version_row(db, pid, nid, vid):
        core.url_id(vid)
        v = db.execute(
            'SELECT id, title, body_html, saver_name, created_at::timestamptz AS at_tz '
            'FROM pm_note_versions WHERE id = %s AND note_id = %s AND project_id = %s',
            (vid, nid, pid)).fetchone()
        if not v:
            raise _refuse(404, _NOT_FOUND)
        return v

    @app.route('/api/projects/<int:pid>/notes/<int:nid>/versions/<int:vid>', methods=['GET'],
               endpoint='pm_note_version')
    @core.wrap
    def pm_note_version(db, uid, pid, nid, vid):
        core.ctx(db, pid)
        _note(db, pid, nid)
        v = version_row(db, pid, nid, vid)
        return jsonify({'version': {'id': v['id'], 'title': v['title'] or '',
                                    'body_html': _safe_html(v['body_html']),
                                    'saver_name': v['saver_name'] or '', 'at': core.ts(v['at_tz'])}})

    @app.route('/api/projects/<int:pid>/notes/<int:nid>/versions/<int:vid>/restore', methods=['POST'],
               endpoint='pm_note_version_restore')
    @core.wrap
    def pm_note_version_restore(db, uid, pid, nid, vid):
        """Put an earlier text back. The text it replaces is kept as a version
        first (always), so a restore can itself be undone. Same rights as a
        save (a meeting's notes: 'contribute')."""
        c, n = _note_write_ctx(db, pid, nid)
        v = version_row(db, pid, nid, vid)
        title = v['title'] or 'Untitled'
        try:
            html = project_docs.sanitize_note_html(v['body_html'] or '')
        except ValueError:
            raise _refuse(413, _TOO_LONG)
        if title == n['title'] and html == (n['body_html'] or ''):
            return jsonify({'success': True, 'unchanged': True, 'rev': c.project['rev'], 'note': _note_full(n)})
        _keep_version(db, n, uid, force=True)
        if not _write_note(db, c, n, title, html):
            db.rollback()
            raise _conflict(_note(db, pid, nid))
        rev = core.touch(db, pid)
        core.activity(db, c, 'restored', 'note', nid,
                      f'restored an earlier version of the note {core.quote(title)}')
        db.commit()
        core.syslog('PM_NOTE_RESTORE', pid, note_id=nid)
        return jsonify({'success': True, 'rev': rev, 'note': _note_full(_note(db, pid, nid))})

    @app.route('/projects/<int:pid>/notes/<int:nid>/note.pdf', methods=['GET'], endpoint='pm_note_pdf')
    @core.wrap
    def pm_note_pdf(db, uid, pid, nid):
        c = core.ctx(db, pid)
        n = _note(db, pid, nid)
        db.rollback()
        body = _safe_html(n['body_html'])
        # WeasyPrint's time grows faster than linearly with the number of
        # elements: a note within the size limit made of ~50,000 tiny ones
        # (<br>, empty cells) held a worker thread for over a minute. Word
        # export has no such cost, so it is the way out for those.
        if body.count('<') > _NOTE_PDF_MAX_TAGS:
            raise _refuse(413, 'This note has too many lines and cells for a PDF. Use Word.')
        # A long run with no break opportunity makes WeasyPrint's line
        # breaking quadratic (100k characters: ~40 s of one thread). Offer a
        # break every 60 characters (_LONG_RUN), in TEXT only: the sanitizer's
        # output escapes < and > everywhere but real tags, so '>…<' spans are
        # text; entities are matched whole, so one is never split.
        body = _TEXT_SPAN.sub(lambda m: '>' + _LONG_RUN.sub(lambda k: k.group(0) + '<wbr>', m.group(1)), body)
        html = render_template(
            'pdf/project_note_pdf.html', title=n['title'], project=c.project['name'],
            # Sanitized AGAIN here: this is the one place the stored HTML is
            # rendered as markup on the server.
            body=Markup(body),
            updated_by=n['updated_name'] or '', updated=_fmt_stamp(n['updated_at']),
            generated=_fmt_stamp(datetime.now()), generated_by=c.name, logo=_logo())
        pdf = _render_pdf(html)
        core.syslog('PM_NOTE_PDF', pid, note_id=nid)
        return _doc_response(
            pdf, 'application/pdf',
            core.d['safe_content_disposition'](f'project_note_{int(nid)}.pdf', True), sandbox=False)

    @app.route('/projects/<int:pid>/notes/<int:nid>/download/docx', methods=['GET'], endpoint='pm_note_docx')
    @core.wrap
    def pm_note_docx(db, uid, pid, nid):
        core.ctx(db, pid)
        n = _note(db, pid, nid)
        db.rollback()
        data = project_docs.html_to_docx(n['title'], _safe_html(n['body_html']))
        if not data:                # python-docx missing: say so, never an empty file
            raise _refuse(503, 'Word export is not available on this server.')
        core.syslog('PM_NOTE_DOCX', pid, note_id=nid)
        return _doc_response(
            data, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            core.d['safe_content_disposition'](f'project_note_{int(nid)}.docx', False))


# ─── PDFs ─────────────────────────────────────────────────────────────────────

def _fmt_stamp(v):
    """'Dec 1, 2026 14:05' — a naive server-clock datetime, as printed on
    paper (no browser involved, so no timezone conversion)."""
    if not v:
        return ''
    return f'{_fmt_date(v.date())} {v.hour:02d}:{v.minute:02d}'


def _logo():
    """The app logo as a data: URL, or '' — anything else is not rendered
    (the PDF must never fetch a resource)."""
    try:
        logo = core.d['get_logo']() or ''
    except core.d['db_unavailable']:
        raise
    except Exception:
        return ''
    return logo if isinstance(logo, str) and logo.startswith('data:image/') else ''


def _data_only_fetcher():
    """WeasyPrint's URL fetcher for these PDFs: inline data: URLs (the logo)
    and NOTHING else — a note or a project text can never make the server
    request an address. Newer WeasyPrint takes a URLFetcher object (and
    refuses a plain function); older ones take a function."""
    try:
        from weasyprint.urls import URLFetcher
    except ImportError:
        from weasyprint import default_url_fetcher

        def data_only(url, *args, **kwargs):
            if str(url)[:5].lower() == 'data:':
                return default_url_fetcher(url, *args, **kwargs)
            raise ValueError('external resources are not loaded')
        return data_only
    return URLFetcher(allowed_protocols=('data',), allow_redirects=False)


def _render_pdf(html):
    """HTML → PDF bytes with the shared per-thread font configuration
    (CLAUDE.md "PDF rendering": without it every render leaks native memory)."""
    from weasyprint import HTML as WP_HTML
    return WP_HTML(string=html, url_fetcher=_data_only_fetcher()).write_pdf(
        font_config=core.d['pdf_font_config']())


def _capped(rows, cap=_PDF_LIST_MAX):
    """(rows shown, how many more)."""
    return rows[:cap], max(0, len(rows) - cap)


def _summary_meetings(db, pid, today, show_name):
    """The summary's Meetings block (3.75.0): the next 10 scheduled meetings
    and the last 10 held ones, each held one with its action items (tasks
    made from it: title + status). Plain facts only — never a note body or
    an agenda note. A show is named only when it is one of the linked shows
    the reader can open (`show_name`), like the Shows block. None when the
    project has neither, so the section is left out."""
    cols = ('id, title, meeting_date, start_time, end_time, show_id, series_id')
    up = db.execute(
        f"SELECT {cols} FROM pm_meetings WHERE project_id = %s AND status = 'scheduled' "
        'AND meeting_date >= %s ORDER BY meeting_date, start_time, id LIMIT %s',
        (pid, today, _PDF_SHORT_MAX)).fetchall()
    held = db.execute(
        f"SELECT {cols} FROM pm_meetings WHERE project_id = %s AND status = 'held' "
        'ORDER BY meeting_date DESC, start_time DESC, id DESC LIMIT %s',
        (pid, _PDF_SHORT_MAX)).fetchall()
    if not up and not held:
        return None
    items = {}
    if held:
        label_of = dict(core.TASK_STATUS_LABEL)
        for t in db.execute(
                'SELECT id, title, status, meeting_id FROM pm_tasks WHERE project_id = %s '
                'AND deleted_at IS NULL AND meeting_id = ANY(%s) ORDER BY sort_order, id',
                (pid, [m['id'] for m in held])).fetchall():
            items.setdefault(t['meeting_id'], []).append(
                {'title': t['title'], 'status': label_of.get(t['status'], t['status']),
                 'done': t['status'] == 'done'})

    def row(m, with_items):
        a, b = (m['start_time'] or ''), (m['end_time'] or '')
        its = items.get(m['id'], []) if with_items else []
        return {'date': _fmt_date(m['meeting_date']), 'time': f'{a} – {b}' if a and b else a,
                'title': m['title'], 'show': show_name.get(m['show_id'], '') if m['show_id'] else '',
                'series': bool(m['series_id']), 'actions': its[:_PDF_LIST_MAX],
                'actions_more': max(0, len(its) - _PDF_LIST_MAX)}
    return {'upcoming': [row(m, False) for m in up], 'held': [row(m, True) for m in held]}


def _summary_limits(b):
    """The Budget summary block of the PDF (3.76.0): the overall budget and
    each category's budget vs forecast, as display text. None when no
    overall budget and no category budget is set (the block is omitted)."""
    t, cats = b['totals'], b['categories']
    if t['budget_total'] is None and not any(x['budget_amount'] is not None for x in cats):
        return None

    def rem(v):
        return _fmt_money(v) if v is not None else '\u2014'
    rows = [{'name': x['name'], 'budget': _fmt_money(x['budget_amount']),
             'estimate': _fmt_money(x['estimate']), 'forecast': _fmt_money(x['forecast']),
             'remaining': rem(x['remaining']), 'over': bool(x['over']),
             'neg': x['remaining'] is not None and x['remaining'] < 0,
             'pct': _pct(x['estimate'] if x['by_estimate'] else x['forecast'], x['budget_amount'])
                    if x['budget_amount'] else 0,
             'has_budget': x['budget_amount'] is not None}
            for x in cats]
    return {'total': _fmt_money(t['budget_total']), 'has_total': t['budget_total'] is not None,
            'allocated': _fmt_money(t['allocated']),
            'unallocated': rem(t['unallocated']),
            'over_allocated': bool(t['over_allocated']),
            'estimate': _fmt_money(t['estimate']), 'forecast': _fmt_money(t['forecast']),
            'remaining': rem(t['remaining']),
            'neg': t['remaining'] is not None and t['remaining'] < 0,
            'over': bool(t['over']),
            'pct': _pct(t['estimate'] if t['by_estimate'] else t['forecast'], t['budget_total'])
                   if t['budget_total'] else 0,
            'rows': rows}


def _summary_worksheets(db, pid, lines):
    """Lines that have worksheet rows, each with its rows as display text
    ('Stagehand', '4', '10 hours', '$38.50', '$1,540.00'). At most
    _PDF_LIST_MAX lines (all of a printed line's rows — ≤ worksheet_rows)."""
    with_ws = [ln for ln in lines if ln.get('worksheet_count')]
    if not with_ws:
        return [], 0
    shown, more = with_ws[:_PDF_LIST_MAX], max(0, len(with_ws) - _PDF_LIST_MAX)
    by_line, raw = {}, {}
    for r in db.execute(
            'SELECT line_id, label, qty, units, unit_label, rate, note FROM pm_budget_worksheet_rows '
            'WHERE project_id = %s AND line_id = ANY(%s) ORDER BY line_id, sort_order, id',
            (pid, [ln['id'] for ln in shown])).fetchall():
        a = _ws_amount(r)
        raw.setdefault(r['line_id'], []).append(r)
        units = _ws_qty(r['units'])
        if r['unit_label']:
            units = (units + ' ' if units else '') + r['unit_label']
        by_line.setdefault(r['line_id'], []).append({
            'label': r['label'] or '', 'qty': _ws_qty(r['qty']), 'units': units,
            'rate': _fmt_money(r['rate']) if r['rate'] is not None else '',
            'amount': _fmt_money(a), 'note': r['note'] or ''})
    out = [{'description': ln['description'], 'category': ln['category'] or 'Uncategorized',
            'estimate': _fmt_money(ln['estimate']), 'from_worksheet': ln['from_worksheet'],
            'total': _fmt_money(_ws_total(raw.get(ln['id'], []))),
            'rows': by_line.get(ln['id'], [])} for ln in shown]
    return out, more


def _summary(db, c, uid):
    """Everything the executive summary prints, as plain display-ready values
    (the template does no arithmetic and autoescapes every string). The
    Budget block — and the linked shows' figures in it — exist only when the
    person generating the PDF can see the budget; each show figure only where
    their own Reports permissions cover it (same gates as …/budget/shows)."""
    p, pid, today = c.project, c.pid, date.today()
    tasks = core.tasks_out(db, pid)
    members = core.members_out(db, pid)
    names = {m['id']: m['name'] for m in members}

    def who(t):
        ids = t.get('assignee_ids') or ([t['assignee_id']] if t.get('assignee_id') else [])
        return ', '.join(names.get(a) or (core.user_name(db, a) + ' (not on project)') for a in ids)

    def d(v):
        return date.fromisoformat(v) if v else None

    total = len(tasks)
    done = sum(1 for t in tasks if t['status'] == 'done')
    statuses = [{'label': label, 'key': key, 'count': n, 'pct': _pct(n, total)}
                for key, label in core.TASK_STATUS_LABEL.items()
                for n in [sum(1 for t in tasks if t['status'] == key)]]
    open_tasks = [t for t in tasks if t['status'] != 'done']
    overdue = sorted((t for t in open_tasks if d(t['due_date']) and d(t['due_date']) < today),
                     key=lambda t: (t['due_date'], t['id']))
    horizon = today + timedelta(days=30)
    # Milestones have their own table: "Next 30 days" lists the work only.
    coming = sorted((t for t in open_tasks if not t['is_milestone']
                     and d(t['due_date']) and today <= d(t['due_date']) <= horizon),
                    key=lambda t: (t['due_date'], t['id']))
    label_of = dict(core.TASK_STATUS_LABEL)

    def task_row(t):
        return {'title': t['title'], 'assignee': who(t), 'due': _fmt_date(t['due_date']),
                'days': (today - d(t['due_date'])).days if d(t['due_date']) else 0}

    # Attention: WHICH tasks conflict or are blocked, and why — the first
    # thing a reader of "2 schedule conflicts" / "1 blocked" asks.
    title_of = {t['id']: t['title'] for t in tasks}
    conflict_rows = []
    for t in sorted((t for t in tasks if t['conflict']),
                    key=lambda t: (t['start_date'] or t['due_date'] or '9999', t['id'])):
        deps = [title_of[x] for x in t['conflict_with'] if x in title_of]
        why = ('Starts before \u201c' + deps[0] + '\u201d finishes' if len(deps) == 1 else
               f'Starts before \u201c{deps[0]}\u201d and {len(deps) - 1} more finish' if deps else
               'Starts before a task it depends on finishes')
        conflict_rows.append({'title': t['title'], 'why': why, 'assignee': who(t),
                              'start': _fmt_date(t['start_date'] or t['due_date'])})
    blocked_rows = []
    for t in tasks:
        if t['status'] != 'blocked':
            continue
        first = next((ln.strip() for ln in (t['description'] or '').splitlines() if ln.strip()), '')
        if len(first) > 160:
            first = first[:159].rstrip() + '\u2026'
        blocked_rows.append({'title': t['title'], 'assignee': who(t), 'why': first})

    miles = []
    for t in tasks:
        if not t['is_milestone']:
            continue
        when = d(t['due_date'] or t['start_date'])
        miles.append({'when': when, 'date': _fmt_date(when) or 'No date', 'title': t['title'],
                      'status': label_of.get(t['status'], t['status']), 'done': t['status'] == 'done',
                      'late': bool(when and when < today and t['status'] != 'done')})
    miles.sort(key=lambda m: (m['when'] is None, m['when'] or today, m['title'].lower()))

    shows = []
    show_ids = _linked_show_ids(db, uid, pid)
    # A task's show_id is only ever set by "Create a show from this task".
    from_task = {}
    for t in tasks:
        if t['show_id'] and t['show_id'] not in from_task:
            from_task[t['show_id']] = t['title']
    show_name = {}                      # linked shows THIS reader can open
    for s in (core.d['show_bars'](db, show_ids) if show_ids else []):
        show_name[s.get('id')] = s['name']
        a, b = _fmt_date(s.get('start')), _fmt_date(s.get('end'))
        shows.append({'name': s['name'], 'venue': s.get('venue') or '',
                      'kind': 'Event' if s.get('show_mode') == 'event' else 'Show',
                      'dates': (a if a == b or not b else f'{a} – {b}') or 'No date yet',
                      'past': bool(s.get('is_past')), 'from_task': from_task.get(s.get('id'), '')})

    budget = None
    if c.can_budget:
        b = _budget(db, pid)
        limits = _summary_limits(b)
        if b['lines']:
            def brow(name, t):
                var = t['variance']             # THE rule: _line_variance, summed by _budget
                return {'name': name, 'estimate': _fmt_money(t['estimate']),
                        'committed': _fmt_money(t['committed']), 'actual': _fmt_money(t['actual']),
                        'variance': _variance_text(var), 'over': var is not None and var < 0,
                        'remaining': _fmt_money(t['remaining_to_pay']),
                        'committed_pct': _pct(t['committed'], t['estimate']),
                        'actual_pct': _pct(t['actual'], t['estimate'])}
            budget = {'total': brow('Total', b['totals']),
                      'categories': [brow(x['category'] or 'Uncategorized', x) for x in b['by_category']],
                      'lines': len(b['lines']),
                      'over_lines': sum(1 for x in b['lines'] if x['variance'] is not None and x['variance'] < 0),
                      'figures': None}
        else:
            budget = {'total': None, 'categories': [], 'lines': 0, 'over_lines': 0, 'figures': None}
        budget['limits'] = limits
        budget['worksheets'], budget['worksheets_more'] = _summary_worksheets(db, pid, b['lines'])
        if show_ids:
            figs = core.d['show_figures'](db, show_ids)
            can = figs.get('can') or {}
            # Gear on an internal arts group's show is savings (3.99.0): its
            # own column, never in the Assets total.
            split = any(s.get('internal') for s in figs.get('shows') or [])
            gear = ((('assets_income', 'Asset income', 'assets'),
                     ('assets_savings', 'Asset savings', 'assets'))
                    if split else (('assets', 'Assets', 'assets'),))
            cols = [(k, label) for k, label, gate in gear + (
                ('external', 'External rentals', 'assets'),
                ('piano', 'Piano', 'piano'), ('fire', 'Fire watch', 'fire'), ('labor_estimate', 'Labor estimate', 'labor'),
                ('labor_actual', 'Labor actual', 'labor')) if can.get(gate)]
            if cols and figs.get('shows'):
                budget['figures'] = {
                    'cols': [label for _k, label in cols],
                    'rows': [{'name': s['name'] + (' [Internal]' if s.get('internal') else ''),
                              'settled': bool(s.get('settled')),
                              'cells': [_fmt_money(s.get(k)) for k, _l in cols]}
                             for s in figs['shows']],
                    # A column where no show has a figure yet (Labor actual
                    # before any settlement) totals "—", never "$0.00".
                    'totals': ['—' if all(s.get(k) is None for s in figs['shows'])
                               else _fmt_money((figs.get('totals') or {}).get(k)) for k, _l in cols]}
        if not budget['lines'] and not budget['figures'] and not budget['limits']:
            budget = None           # nothing to print: the section is omitted

    contacts = [{'name': k['name'], 'company': k['company'], 'role': k['role']}
                for k in core.contacts_out(db, pid)]
    # Timeline markers (feature A): dated notes that are not tasks. Ordered
    # like the Overview card: upcoming / running ones first (soonest first),
    # then past ones newest first — so the cap never hides an upcoming
    # closure behind a long tail of holidays already gone by.
    upcoming, past = [], []
    for m in core.markers_out(db, pid):
        last = d(m['end_date']) or d(m['date'])
        (past if last and last < today else upcoming).append(m)
    past.reverse()
    marker_rows, marker_more = _capped([
        {'dates': _fmt_date(m['date']) + (f" \u2013 {_fmt_date(m['end_date'])}" if m['end_date'] else ''),
         'label': m['label'], 'notes': m['notes'] or '', 'past': i >= len(upcoming)}
        for i, m in enumerate(upcoming + past)])
    meetings = _summary_meetings(db, pid, today, show_name)
    owner = next((m['name'] for m in members if m['role'] == 'owner'), '')
    over_rows, over_more = _capped([task_row(t) for t in overdue])
    next_rows, next_more = _capped([task_row(t) for t in coming], _PDF_SHORT_MAX)
    mile_rows, mile_more = _capped(miles)
    contact_rows, contact_more = _capped(contacts)
    conf_rows, conf_more = _capped(conflict_rows, _PDF_SHORT_MAX)
    block_rows, block_more = _capped(blocked_rows, _PDF_SHORT_MAX)
    start, end = _fmt_date(p['start_date']), _fmt_date(p['end_date'])
    about = (p['description'] or '').strip()
    if len(about) > _PDF_ABOUT_MAX:
        about = about[:_PDF_ABOUT_MAX - 1].rstrip() + '\u2026'
    return {
        'name': p['name'], 'status': _PROJECT_STATUS.get(p['status'], p['status']),
        'dates': f'{start} – {end}' if start and end else (start and f'From {start}') or (end and f'Until {end}') or '',
        'description': about, 'owner': owner,
        'summary_text': p['summary_text'] or '', 'risks_text': p['risks_text'] or '',
        'progress': {'total': total, 'done': done, 'pct': _pct(done, total), 'statuses': statuses,
                     'overdue': len(overdue), 'conflicts': sum(1 for t in tasks if t['conflict'])},
        'milestones': mile_rows, 'milestones_more': mile_more,
        'overdue': over_rows, 'overdue_more': over_more,
        'coming': next_rows, 'coming_more': next_more,
        'conflicts': conf_rows, 'conflicts_more': conf_more,
        'blocked': block_rows, 'blocked_more': block_more,
        'shows': shows, 'budget': budget,
        'markers': marker_rows, 'markers_more': marker_more,
        'meetings': meetings,
        'team': [{'name': m['name'], 'role': _ROLE.get(m['role'], m['role'])} for m in members],
        'contacts': contact_rows, 'contacts_more': contact_more,
    }


def _routes_summary(app):

    @app.route('/projects/<int:pid>/summary.pdf', methods=['GET'], endpoint='pm_summary_pdf')
    @core.wrap
    def pm_summary_pdf(db, uid, pid):
        c = core.ctx(db, pid)
        s = _summary(db, c, uid)
        logo = _logo()
        db.rollback()               # nothing open while WeasyPrint lays the pages out
        html = render_template('pdf/project_summary_pdf.html', s=s, logo=logo,
                               generated=_fmt_stamp(datetime.now()), generated_by=c.name)
        pdf = _render_pdf(html)
        core.syslog('PM_SUMMARY_PDF', pid)
        return _doc_response(
            pdf, 'application/pdf',
            core.d['safe_content_disposition'](
                f'project_summary_{int(pid)}_{date.today().isoformat()}.pdf', True), sandbox=False)


# ─── Invoice / quote (Budget tab) ─────────────────────────────────────────────
# One document built from the budget lines (and, optionally, the linked
# shows' own billing figures) for a chosen SCOPE: the whole project, some
# tasks, or the tasks in a date range (incremental billing). Rules:
# - Budget visibility: every route is ctx(…, 'budget') — 404 for a member
#   below budget_visibility, exactly like the other budget routes.
# - Read-only: nothing is stored, nothing locked, no rev bump. The options
#   arrive with each request.
# - No project text in a URL: the JSON preview and a GET of the PDF take
#   ids, dates and enum options only. The free text printed on the paper
#   (number, bill-to, notes) travels ONLY in the body of a POST of the PDF
#   route, and is never logged or kept.
# - Show money comes from app.py's own engines through `show_figures`, for
#   the CALLER (a figure their Reports permissions don't cover is left out
#   and the document says so) — never re-derived here.

_INV_DOCS = {'quote': 'Quote', 'invoice': 'Invoice'}
# Figure basis → (label, how the dialog / paper explains it).
_INV_BASIS = {
    'estimate': ('Estimate', 'The estimate on each budget line; shows at their labor estimate.'),
    'forecast': ('Forecast', 'The larger of committed and paid on each budget line (the forecast the '
                             'variance uses); shows at settled labor, else the labor estimate.'),
    'actual': ('Actual (paid)', 'What was actually paid on each budget line; shows at settled labor '
                                'only (an unsettled show bills no labor).'),
}
_INV_DEFAULT_BASIS = {'quote': 'estimate', 'invoice': 'actual'}
_INV_SCOPES = ('all', 'tasks', 'range')
_INV_GROUPS = ('category', 'task')
_INV_RULES = ('finish', 'overlap')
_INV_TASKS_MAX = 500
_INV_NUMBER_MAX = 60
_INV_ID_LIST = re.compile(r'^\d{1,10}(?:,\d{1,10}){0,%d}$' % (_INV_TASKS_MAX - 1))


def _inv_flag(v, default):
    if v is None or v == '':
        return default
    if v in ('1', 'true', 'on', 'yes'):
        return True
    if v in ('0', 'false', 'off', 'no'):
        return False
    raise _refuse(400, 'An option is not valid.')


def _inv_opts(db, pid, src):
    """The document's options from a GET query / POST form: ids, dates and
    enums only, every one validated (400 on anything else). Task ids are
    checked against THIS project's live tasks."""
    doc = core.one_of(src.get('doc') or 'quote', tuple(_INV_DOCS), 'Document type')
    basis = core.one_of(src.get('basis') or _INV_DEFAULT_BASIS[doc], tuple(_INV_BASIS), 'Figures')
    scope = core.one_of(src.get('scope') or 'all', _INV_SCOPES, 'Scope')
    group = core.one_of(src.get('group') or 'category', _INV_GROUPS, 'Group by')
    rule = core.one_of(src.get('rule') or 'finish', _INV_RULES, 'Date rule')
    o = {'doc': doc, 'basis': basis, 'scope': scope, 'group': group, 'rule': rule,
         'unassigned': _inv_flag(src.get('unassigned'), False),
         'shows': _inv_flag(src.get('shows'), True),
         'tasks': [], 'start': None, 'end': None}
    if scope == 'tasks':
        raw = (src.get('tasks') or '').strip()
        if not raw:
            raise _refuse(400, 'Select at least one task.')
        if not _INV_ID_LIST.match(raw):
            raise _refuse(400, 'The task list is not valid.')
        ids = sorted({core.to_int(x, 'Task') for x in raw.split(',')})
        live = {r['id'] for r in db.execute(
            'SELECT id FROM pm_tasks WHERE project_id = %s AND deleted_at IS NULL AND id = ANY(%s::int[])',
            (pid, ids)).fetchall()}
        if len(live) != len(ids):
            raise _refuse(400, 'A task that you selected is not on this project at this time.')
        o['tasks'] = ids
    elif scope == 'range':
        o['start'] = core.parse_date(src.get('start') or None, 'From')
        o['end'] = core.parse_date(src.get('end') or None, 'To')
        if not o['start'] and not o['end']:
            raise _refuse(400, 'Type a start date or an end date for the range.')
        if o['start'] and o['end'] and o['end'] < o['start']:
            raise _refuse(400, 'The end of the range is before its start.')
    return o


def _inv_text(src):
    """The free text of a POSTed PDF (never from a URL)."""
    number = core.clean_text(src.get('number'), _INV_NUMBER_MAX, 'Number', line=True)
    bill_to = core.clean_text(src.get('bill_to'), core.caps['comment'], 'Bill to')
    notes = core.clean_text(src.get('notes'), core.caps['comment'], 'Notes')
    return {'number': number, 'bill_to': bill_to, 'notes': notes}


def _inv_span(a, b):
    """(first, last) of a task / show from its two ends (either may be
    missing; both missing = undated → None)."""
    a, b = a or b, b or a
    if not a:
        return None
    return (min(a, b), max(a, b))


def _inv_in_range(span, o):
    """THE date rule (the dialog's help text says the same): 'finish' — the
    task / show FINISHES inside the range (so consecutive ranges never bill
    one twice); 'overlap' — any of its days is inside the range. Open ends
    of the range are unbounded. Undated → never."""
    if span is None:
        return False
    lo, hi = o['start'] or date.min, o['end'] or date.max
    first, last = span
    if o['rule'] == 'finish':
        return lo <= last <= hi
    return first <= hi and last >= lo


def _inv_line_amount(ln, basis):
    if basis == 'estimate':
        return ln['estimate']
    if basis == 'actual':
        return ln['actual']
    return _line_forecast(ln)


def _inv_dates(first, last):
    a, b = _fmt_date(first), _fmt_date(last)
    return (a if a == b or not b else f'{a} – {b}') if a else ''


def _invoice(db, c, uid, o):
    """Everything the preview shows and the PDF prints, as display-ready
    values plus the raw numbers (the template does no arithmetic)."""
    pid = c.pid
    tasks = []
    for r in db.execute(
            'SELECT id, title, start_date, due_date, show_id FROM pm_tasks '
            'WHERE project_id = %s AND deleted_at IS NULL ORDER BY sort_order, id', (pid,)).fetchall():
        span = _inv_span(core.d['as_date'](r['start_date']), core.d['as_date'](r['due_date']))
        tasks.append({'id': r['id'], 'title': r['title'], 'span': span, 'show_id': r['show_id']})
    order = {t['id']: i for i, t in enumerate(tasks)}
    by_id = {t['id']: t for t in tasks}

    scope = o['scope']
    if scope == 'all':
        picked = set(by_id)
    elif scope == 'tasks':
        picked = set(o['tasks']) & set(by_id)
    else:
        picked = {t['id'] for t in tasks if _inv_in_range(t['span'], o)}
    undated_skipped = (sum(1 for t in tasks if t['span'] is None) if scope == 'range' else 0)
    with_unassigned = scope == 'all' or o['unassigned']

    # ── Budget lines ──
    lines, missing = [], 0
    for ln in _budget(db, pid)['lines']:
        tid = ln['task_id']
        if not ((tid is not None and tid in picked) or (tid is None and with_unassigned)):
            continue
        amt = _inv_line_amount(ln, o['basis'])
        if amt is None:
            missing += 1
        t = by_id.get(tid) if tid else None
        lines.append({'id': ln['id'], 'description': ln['description'],
                      'category': ln['category'] or 'Uncategorized',
                      'task_id': t['id'] if t else None, 'task': t['title'] if t else '',
                      'amount': amt, 'amount_text': _fmt_money(amt)})

    groups, at = [], {}
    if o['group'] == 'task':
        lines.sort(key=lambda x: (x['task_id'] is None, order.get(x['task_id'], 0)))
    for ln in lines:
        if o['group'] == 'task':
            key = ln['task_id'] or 0
            name = ln['task'] or 'No task'
            t = by_id.get(ln['task_id'])
            sub = _inv_dates(*t['span']) if t and t['span'] else ''
        else:
            key, name, sub = ln['category'], ln['category'], ''
        if key not in at:
            at[key] = len(groups)
            groups.append({'name': name, 'sub': sub, 'lines': [], 'total': 0.0})
        g = groups[at[key]]
        g['lines'].append(ln)
        g['total'] += ln['amount'] or 0.0
    for g in groups:
        g['total'] = round(g['total'], 2)
        g['total_text'] = _fmt_money(g['total'])
    lines_total = round(sum(g['total'] for g in groups), 2)

    # ── Linked shows (the app's own billing engines, for the caller) ──
    shows_out, notes, can = [], [], {}
    shows_total = 0.0
    linked = _linked_show_ids(db, uid, pid)
    if o['shows'] and linked:
        # A cancelled show (archived before it happened) or a test / demo
        # show is never billed — the same rule as every report.
        unbilled = {r['id']: r for r in db.execute(
            'SELECT id, COALESCE(is_cancelled, 0) AS cancelled, COALESCE(is_test, 0) AS test '
            'FROM shows WHERE id = ANY(%s::int[]) '
            'AND (COALESCE(is_cancelled, 0) = 1 OR COALESCE(is_test, 0) = 1)',
            (list(linked),)).fetchall()}
        billable = [s for s in linked if s not in unbilled]
        bars = {s['id']: s for s in core.d['show_bars'](db, billable)} if billable else {}
        if scope == 'all':
            sel = list(billable)
            left_out = list(unbilled)
        elif scope == 'tasks':
            want = {by_id[t]['show_id'] for t in picked if by_id[t]['show_id']}
            sel = [s for s in billable if s in want]
            left_out = [s for s in unbilled if s in want]
        else:
            spans = {s: (_inv_span(core.d['as_date'](bars[s].get('start')),
                                   core.d['as_date'](bars[s].get('end'))) if s in bars else None)
                     for s in billable}
            sel = [s for s in billable if spans[s] is not None and _inv_in_range(spans[s], o)]
            left_out = list(unbilled)
            undated_shows = sum(1 for s in billable if spans[s] is None)
            if undated_shows:
                notes.append(f"{undated_shows} linked show{'s' if undated_shows != 1 else ''} "
                             f"without dates {'are' if undated_shows != 1 else 'is'} outside every "
                             f"date range — bill {'them' if undated_shows != 1 else 'it'} on a whole-project invoice.")
        n_canc = sum(1 for s in left_out if unbilled[s]['cancelled'])
        n_test = sum(1 for s in left_out if not unbilled[s]['cancelled'] and unbilled[s]['test'])
        if n_canc:
            notes.append(f"{n_canc} cancelled show{'s' if n_canc != 1 else ''} "
                         f"{'are' if n_canc != 1 else 'is'} left out (never billed).")
        if n_test:
            notes.append(f"{n_test} test / demo show{'s' if n_test != 1 else ''} "
                         f"{'are' if n_test != 1 else 'is'} left out (never billed).")
        if sel:
            figs = core.d['show_figures'](db, sel)
            can = figs.get('can') or {}
            if not any(can.get(k) for k in ('assets', 'piano', 'fire', 'labor')):
                figs['shows'] = []      # nothing this person may see: no rows, only the note
            for f in figs.get('shows') or []:
                b = bars.get(f['show_id']) or {}
                settled = bool(f.get('settled'))
                if o['basis'] == 'estimate':
                    labor, labor_note = f.get('labor_estimate'), 'Labor estimate'
                elif o['basis'] == 'actual':
                    labor = f.get('labor_actual') if settled else None
                    labor_note = 'Settled labor' if settled else 'Labor not settled yet'
                else:
                    labor = f.get('labor_actual') if settled else f.get('labor_estimate')
                    labor_note = 'Settled labor' if settled else 'Labor estimate (not settled)'
                # Our gear on an internal arts group's show is savings: shown,
                # never charged and never taken off another cost (3.100.0).
                savings = f.get('assets_savings') if f.get('internal') else None
                gear = f.get('assets')
                if f.get('internal') and gear is not None:
                    gear = 0.0
                parts = {'assets': gear, 'external': f.get('external'),
                         'piano': f.get('piano_billed'), 'fire': f.get('fire_billed'),
                         'labor': labor}
                total = round(sum(v for v in parts.values() if v is not None), 2)
                shows_total += total
                shows_out.append({
                    'id': f['show_id'],
                    'name': f['name'] + (' [Internal]' if f.get('internal') else ''),
                    'savings_note': (f'Asset savings {_fmt_money(savings)} (not in the total)'
                                     if savings else ''),
                    'dates': _inv_dates(b.get('start'), b.get('end')) or 'No date yet',
                    'venue': b.get('venue') or '',
                    **{k: v for k, v in parts.items()},
                    **{k + '_text': _fmt_money(v) if v is not None else '—' for k, v in parts.items()},
                    'labor_note': labor_note if can.get('labor') else '',
                    'total': total, 'total_text': _fmt_money(total)})
            hidden = [label for key, label in (('assets', 'assets and external rentals'),
                                               ('piano', 'piano tunings'), ('labor', 'labor'))
                      if not can.get(key)]
            if figs.get('fire_hidden'):
                hidden.append('fire watches')
            if len(hidden) >= 3 and not any(can.get(k) for k in ('assets', 'piano', 'fire', 'labor')):
                notes.append('Show costs are left out: they need Reports access to assets, '
                             'labor or piano.')
            elif hidden:
                notes.append('Show costs leave out ' + ', '.join(hidden) +
                             ': those figures need Reports access you don’t have.')
            if can.get('labor') and any(s['labor'] is None for s in shows_out):
                notes.append('Shows without a labor figure bill no labor here (not settled yet, '
                             'or the figure could not be worked out).')
    shows_total = round(shows_total, 2)
    if missing:
        notes.insert(0, f"{missing} budget line{'s' if missing != 1 else ''} "
                        f"{'have' if missing != 1 else 'has'} no {_INV_BASIS[o['basis']][0].lower()} "
                        f"amount and count{'' if missing != 1 else 's'} as $0.00.")
    if undated_skipped:
        notes.append(f"{undated_skipped} task{'s' if undated_skipped != 1 else ''} without dates "
                     f"{'are' if undated_skipped != 1 else 'is'} outside every date range.")

    if scope == 'all':
        scope_text = 'Whole project'
    elif scope == 'tasks':
        scope_text = f"{len(picked)} selected task{'s' if len(picked) != 1 else ''}"
    else:
        a, b = _fmt_date(o['start']), _fmt_date(o['end'])
        rng = f'{a} – {b}' if a and b else (f'From {a}' if a else f'Through {b}')
        scope_text = rng + (' (finishing in range)' if o['rule'] == 'finish' else ' (overlapping the range)')
    if scope != 'all':
        scope_text += ' · lines without a task included' if o['unassigned'] else ''
    if scope == 'range' and o['unassigned'] and any(ln['task_id'] is None for ln in lines):
        notes.append('Budget lines without a task have no date: they are on EVERY date-range '
                     'invoice, so incremental invoices bill them again each time.')

    has_labor_col = bool(can.get('labor'))
    return {
        'doc': o['doc'], 'doc_label': _INV_DOCS[o['doc']],
        'basis': o['basis'], 'basis_label': _INV_BASIS[o['basis']][0],
        'basis_help': _INV_BASIS[o['basis']][1],
        'scope_text': scope_text, 'group': o['group'],
        'project': c.project['name'],
        'tasks_included': len(picked), 'task_ids': sorted(picked),
        'groups': groups, 'line_count': len(lines), 'lines_missing': missing,
        'lines_total': lines_total, 'lines_total_text': _fmt_money(lines_total),
        'shows': shows_out, 'shows_total': shows_total, 'shows_total_text': _fmt_money(shows_total),
        'show_cols': {'assets': bool(can.get('assets')), 'piano': bool(can.get('piano')),
                      'fire': any(s['fire'] for s in shows_out),
                      'labor': has_labor_col},
        'include_shows': o['shows'], 'linked_shows': len(linked),
        'total': round(lines_total + shows_total, 2),
        'total_text': _fmt_money(lines_total + shows_total),
        'notes': notes,
    }


def _routes_invoice(app):

    @app.route('/api/projects/<int:pid>/budget/invoice', methods=['GET'], endpoint='pm_budget_invoice')
    @core.wrap
    def pm_budget_invoice(db, uid, pid):
        """The live preview: the same numbers the PDF prints. Read-only."""
        c = core.ctx(db, pid, 'budget')
        return jsonify(_invoice(db, c, uid, _inv_opts(db, pid, request.args)))

    @app.route('/projects/<int:pid>/budget/invoice.pdf', methods=['GET', 'POST'],
               endpoint='pm_budget_invoice_pdf')
    @core.wrap
    def pm_budget_invoice_pdf(db, uid, pid):
        """The PDF. GET = options only (ids / dates / enums in the query);
        POST = the same options plus the free text printed on the paper
        (number, bill-to, notes), from the form body — so project text never
        sits in a URL. Nothing is written by either."""
        c = core.ctx(db, pid, 'budget')
        src = request.form if request.method == 'POST' else request.args
        o = _inv_opts(db, pid, src)
        text = _inv_text(src) if request.method == 'POST' else _inv_text({})
        inv = _invoice(db, c, uid, o)
        logo = _logo()
        db.rollback()               # nothing open while WeasyPrint lays the pages out
        html = render_template('pdf/project_invoice_pdf.html', inv=inv, t=text, logo=logo,
                               issued=_fmt_date(date.today()),
                               generated=_fmt_stamp(datetime.now()), generated_by=c.name)
        pdf = _render_pdf(html)
        core.syslog('PM_INVOICE_PDF', pid, tasks=len(inv['task_ids']) if o['scope'] != 'all' else 0,
                    shows=len(inv['shows']))
        return _doc_response(
            pdf, 'application/pdf',
            core.d['safe_content_disposition'](
                f"project_{o['doc']}_{int(pid)}_{date.today().isoformat()}.pdf", True), sandbox=False)


# ─── Registration ─────────────────────────────────────────────────────────────

def register(app, core_ns):
    """Called once by projects_module.register() with its `core` namespace.
    Installs the budget, invoice / quote, file, note and summary routes (all under the URL
    trees that module's gate already owns)."""
    global core
    core = core_ns
    _routes_budget(app)
    _routes_limits(app)
    _routes_worksheet(app)
    _routes_files(app)
    _routes_notes(app)
    _routes_summary(app)
    _routes_invoice(app)
    return core
