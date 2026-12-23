# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Security Sign-In Sheets — SANDBOXED module (per-show paperwork).

Generates the sign-in sheet that sits at the security desk on show day: a
venue-color-themed PDF headed with the show name/date, then one row per
expected person with a blank signature/time column, plus a few blank walk-up
rows at the end. A multi-day show/event (span = load-in → load-out ∪
performance dates, via the injected show_span_dates helper) instead prints
one initials column per calendar day, chunked MAX_DAY_COLS per table so a
long run wraps into a follow-on table with the same names.

PMs typically receive the personnel list pasted into an email, so entry is
built around bulk import: a paste box (one name per line, or a single
comma-separated line) and a CSV upload, both parsed by ONE server-side parser
(`_parse_names_payload`) so the two paths can never disagree. Individual rows
can still be edited/added/removed by hand before saving.

The editor UI lives on the show page as the Security tab (show.html's
`tab-security` pane, between Labor Requests and Assets); it talks only to
this module's JSON endpoints below.

SANDBOX RULES (mirrors prism_module / snapshot_module):
  * This module owns exactly one table — `security_signin_names` — and never
    writes any other app table (audit_log via the injected log_audit only).
  * The production manager on duty (3.35.0: printed under the org line, and
    shown on the tab via GET …/names) is read ONLY through the injected
    `pm_contacts_for_show` — never by querying advance_data / contacts /
    show_labor_days here.
  * app.py's only knowledge of it is one `register(app, **deps)` call, the
    module-enabled flag it reads through the injected `module_enabled`, and
    the show-page Security tab + export card (both gated on that flag).
  * The whole feature is toggleable in Settings → Modules
    (app_settings key `module_security_signin_enabled`). When disabled every
    route here 404s and the show-page tab/card disappear.

Routes (all show-scoped, all require show access; module must be enabled):
  GET  /shows/<id>/security            redirect to the show page Security tab
  GET  /shows/<id>/security/names      JSON list of saved names
  POST /shows/<id>/security/names      replace the saved list (editors only)
  POST /shows/<id>/security/parse      parse pasted text / uploaded CSV into
                                       names — read-only helper, saves nothing
  GET  /shows/<id>/security/sheet.pdf  the sign-in sheet PDF

Syslog events: SECURITY_SIGNIN_SAVE, SECURITY_SIGNIN_EXPORT.
"""

import csv
import io
import re
from datetime import date
from functools import wraps

from flask import (abort, jsonify, make_response, redirect, render_template,
                   request, session, url_for)
from werkzeug.utils import secure_filename

import db_adapter

# Filled by register() — mirrors prism_module's dependency-dict pattern.
_d = {}

MODULE_KEY = 'security_signin'

MAX_NAMES = 500          # hard cap on rows per show (also enforced client-side)
MAX_NAME_LEN = 200       # single name length cap
MAX_PARSE_BYTES = 512 * 1024  # pasted text / uploaded CSV size cap
BLANK_WALKUP_ROWS = 8    # extra empty rows printed after the named rows
MAX_DAY_COLS = 7         # per-day initials columns per table before wrapping
                         # into a follow-on table (multi-day shows, 2.44.0)

# Header cells that mean "this CSV column holds the name" (case-insensitive).
_NAME_HEADER_RE = re.compile(r'^\s*(full\s*)?names?\s*$', re.I)
_FIRST_HEADER_RE = re.compile(r'^\s*first(\s*name)?\s*$', re.I)
_LAST_HEADER_RE = re.compile(r'^\s*last(\s*name)?\s*$', re.I)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _enabled():
    return _d['module_enabled'](MODULE_KEY)


def _module_required(f):
    """404 every route in this module while it's switched off in Settings."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not _enabled():
            abort(404)
        return f(*args, **kwargs)
    return decorated


def _require_show(show_id):
    """Access check + fetch. Returns the show row or aborts (403/404).
    Caller owns no connection yet — this opens and closes its own."""
    if not _d['can_access_show'](session['user_id'], show_id):
        abort(403)
    db = _d['get_db']()
    try:
        show = db.execute('SELECT * FROM shows WHERE id=%s', (show_id,)).fetchone()
    finally:
        db.close()
    if not show:
        abort(404)
    return show


def _is_editor():
    """Anyone with show access may edit the list EXCEPT read-only and
    restricted users — same policy as the advance form."""
    return not (session.get('is_readonly') or session.get('is_restricted'))


def _clean_name(raw):
    """Collapse internal whitespace, strip, cap length. '' means drop."""
    name = ' '.join(str(raw or '').split())
    return name[:MAX_NAME_LEN]


def _fetch_names(db, show_id):
    return [r['name'] for r in db.execute(
        'SELECT name FROM security_signin_names WHERE show_id=%s '
        'ORDER BY sort_order, id', (show_id,)).fetchall()]


def _day_label(iso):
    """'Mon 3/2' for an ISO date (the per-day column label format)."""
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f'{d.strftime("%a")} {d.month}/{d.day}'
    except (ValueError, TypeError):
        return str(iso)


def _pm_payload(db, show, span):
    """Who security calls (3.35.0): (show_pm, by_date, runs). Read only
    through the injected `pm_contacts_for_show` (app.py's shared resolver —
    this module never queries advance_data / contacts / show_labor_days).
    by_date = {iso: card|None}, the PM on duty each sheet day (covering PM,
    else the show PM); runs = consecutive days with the same PM collapsed:
    [{'first', 'last', 'label', 'pm': card|None}]. card = {name, title,
    phone, email, is_cover, ...}."""
    resolve = _d.get('pm_contacts_for_show')
    if not resolve:
        return None, {}, []
    pm = resolve(db, show['id'], list(span)) or {}
    by_date = pm.get('days') or {}
    runs = []
    for iso in span:
        c = by_date.get(iso)
        key = (c['name'].lower(), bool(c['is_cover'])) if c else None
        if runs and runs[-1]['_key'] == key:
            runs[-1]['last'] = iso
        else:
            runs.append({'first': iso, 'last': iso, '_key': key, 'pm': c})
    for r in runs:
        r.pop('_key')
        r['label'] = (_day_label(r['first']) if r['first'] == r['last']
                      else f"{_day_label(r['first'])} – {_day_label(r['last'])}")
    return pm.get('show_pm'), by_date, runs


# ─── Name parsing (paste box + CSV upload share this) ────────────────────────

def _parse_names_text(text):
    """Pasted plain text → names.
    Multiple lines → one name per line (kept as-is, so 'Last, First' lines
    survive). A single line → treat as a comma/semicolon-separated email list
    ('Ann Lee, Bo Ray, Cy Cruz'). Semicolons split even multi-line input —
    Outlook address lines use them and never appear inside a single name."""
    if ';' in text:
        parts = []
        for line in text.splitlines():
            parts.extend(line.split(';'))
        return [_clean_name(p) for p in parts if _clean_name(p)]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) <= 1:
        single = lines[0] if lines else ''
        parts = single.split(',') if single.count(',') >= 2 else [single]
        return [_clean_name(p) for p in parts if _clean_name(p)]
    return [_clean_name(ln) for ln in lines if _clean_name(ln)]


def _parse_names_csv(text):
    """CSV file content → names.
    Header row containing a name-ish column ('name', or 'first'+'last') picks
    the column(s); with no header, two-column rows are joined 'first last',
    otherwise the first non-empty cell wins."""
    # NULs and one endless cell are csv.Error: the caller answers 400.
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if not rows:
        return []

    header = rows[0]
    name_col = first_col = last_col = None
    for i, cell in enumerate(header):
        if name_col is None and _NAME_HEADER_RE.match(cell):
            name_col = i
        if first_col is None and _FIRST_HEADER_RE.match(cell):
            first_col = i
        if last_col is None and _LAST_HEADER_RE.match(cell):
            last_col = i
    has_header = name_col is not None or (first_col is not None and last_col is not None)

    names = []
    for row in (rows[1:] if has_header else rows):
        if name_col is not None:
            cell = row[name_col] if name_col < len(row) else ''
            name = _clean_name(cell)
        elif first_col is not None and last_col is not None:
            first = row[first_col] if first_col < len(row) else ''
            last = row[last_col] if last_col < len(row) else ''
            name = _clean_name(f'{first} {last}')
        elif len([c for c in row if c.strip()]) == 2 and len(row) == 2:
            name = _clean_name(f'{row[0]} {row[1]}')
        else:
            name = next((_clean_name(c) for c in row if c.strip()), '')
        if name:
            names.append(name)
    return names


def _json_obj():
    """The JSON body as a dict, or {} (a list / string body must not 500)."""
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _parse_names_payload():
    """The shared parser behind POST .../security/parse: multipart `file`
    (CSV) or JSON {'text': ...} (paste box). Returns (names, error)."""
    if 'file' in request.files:
        f = request.files['file']
        raw = f.read(MAX_PARSE_BYTES + 1)
        if len(raw) > MAX_PARSE_BYTES:
            return None, 'The file is too large (maximum 512 KB).'
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                text = raw.decode('latin-1')
            except Exception:
                return None, 'The system cannot read that file as text or CSV.'
        try:
            return _parse_names_csv(text), None
        except csv.Error:
            return None, 'The CSV file is not correct.'

    data = _json_obj()
    text = str(data.get('text') or '')
    if len(text) > MAX_PARSE_BYTES:
        return None, 'The pasted text is too large (maximum 512 KB).'
    return _parse_names_text(text), None


# ─── Views ────────────────────────────────────────────────────────────────────

def _page_view(show_id):
    """The editor moved onto the show page itself (Security tab, 2.42.0).
    Keep the old standalone URL working as a redirect for bookmarks."""
    _require_show(show_id)
    return redirect(url_for('show_page', show_id=show_id, tab='security'))


def _names_get_view(show_id):
    show = _require_show(show_id)
    db = _d['get_db']()
    try:
        names = _fetch_names(db, show_id)
        # The tab's read-only "Production contact for security" section
        # (3.35.0) — the same PM data the PDF prints.
        show_pm, _by_date, runs = _pm_payload(db, show, _d['show_span_dates'](db, show))
    finally:
        db.close()
    return jsonify({'success': True, 'names': names,
                    'show_pm': show_pm, 'pm_days': runs})


def _names_save_view(show_id):
    show = _require_show(show_id)
    if not _is_editor():
        abort(403)
    data = _json_obj()
    raw = data.get('names')
    if not isinstance(raw, list):
        return jsonify({'success': False, 'error': 'names must be a list.'}), 400
    if isinstance(data.get('base'), list) and len(data['base']) > MAX_NAMES:
        return jsonify({'success': False, 'error': 'base is too long.'}), 400
    names = [n for n in (_clean_name(x) for x in raw) if n]
    if len(names) > MAX_NAMES:
        return jsonify({'success': False,
                        'error': f'There are too many names (maximum {MAX_NAMES}).'}), 400

    db = _d['get_db']()
    merged = False
    try:
        db.execute('SELECT 1 FROM shows WHERE id=%s FOR UPDATE', (show_id,))
        before = _fetch_names(db, show_id)
        base = data.get('base')
        if isinstance(base, list):
            base = [n for n in (_clean_name(x) for x in base) if n]
            if base != before:
                # Someone saved since this editor loaded the list (3.32.0):
                # apply only THIS editor's removals and additions to the
                # current list, so their names survive. Without `base` (old
                # pages) the posted list replaces the list as before.
                names = _merge_names(before, base, names)
                merged = True
                if len(names) > MAX_NAMES:
                    return jsonify({'success': False,
                                    'error': f'With the names that a different user saved, there would be '
                                             f'{len(names)} names. The sheet holds {MAX_NAMES}.'}), 409
        db.execute('DELETE FROM security_signin_names WHERE show_id=%s', (show_id,))
        for i, name in enumerate(names):
            db.execute(
                'INSERT INTO security_signin_names (show_id, name, sort_order, created_by) '
                'VALUES (%s,%s,%s,%s)',
                (show_id, name, i, session.get('user_id')))
        if names != before:
            _d['log_audit'](db, 'SECURITY_SIGNIN_SAVE', 'security_signin', show_id,
                            show_id=show_id,
                            before={'names': before}, after={'names': names},
                            detail=f'{len(before)} → {len(names)} names')
        else:
            # Saved with no changes (3.94.0): still on record, flagged.
            _d['log_audit'](db, 'SECURITY_SIGNIN_SAVE', 'security_signin', show_id,
                            show_id=show_id, detail=f'{len(names)} names, no changes',
                            no_change=True)
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()
    _d['syslog_logger'].info(
        f"SECURITY_SIGNIN_SAVE show_id={show_id} count={len(names)} "
        f"by={session.get('username')}")
    return jsonify({'success': True, 'names': names, 'merged': merged})


def _merge_names(current, base, mine):
    """Three-way merge of name lists: current minus what this editor removed
    from its base, plus what it added (by count, so duplicate names work)."""
    from collections import Counter
    removed = Counter(base) - Counter(mine)
    # Names this editor added that someone else added meanwhile count once.
    added = (Counter(mine) - Counter(base)) - (Counter(current) - Counter(base))
    out = []
    for n in current:
        if removed[n] > 0:
            removed[n] -= 1
        else:
            out.append(n)
    for n in mine:
        if added[n] > 0:
            out.append(n)
            added[n] -= 1
    return out


def _parse_view(show_id):
    _require_show(show_id)
    if not _is_editor():
        abort(403)
    names, err = _parse_names_payload()
    if err:
        return jsonify({'success': False, 'error': err}), 400
    return jsonify({'success': True, 'names': names[:MAX_NAMES]})


def _day_columns(iso_dates):
    """Per-day column headers for a multi-day show, chunked so each printed
    table carries at most MAX_DAY_COLS day columns (a long run repeats the
    name list in a follow-on table for the remaining days). Returns [] for
    0–1 dates — the single-day sheet keeps its Signature / Time In layout."""
    if len(iso_dates) <= 1:
        return []
    cols = [{'iso': iso, 'label': _day_label(iso)} for iso in iso_dates]
    return [cols[i:i + MAX_DAY_COLS] for i in range(0, len(cols), MAX_DAY_COLS)]


def build_sheet(show_id):
    """The sign-in sheet PDF of one show: (show row, name count, bytes).
    Needs an app context only, no request: also used by the daily security
    rundown (3.103.0). Raises LookupError when the show is gone, and
    whatever WeasyPrint raises."""
    db = _d['get_db']()
    try:
        show = db.execute('SELECT * FROM shows WHERE id=%s', (show_id,)).fetchone()
        if not show:
            raise LookupError('show')
        names = _fetch_names(db, show_id)
        pdf_colors = _d['get_venue_pdf_colors'](db, show['venue'])
        logo_data = _d['get_logo_for_venue'](db, show['venue'])
        # Multi-day shows get one initials column per calendar day (span
        # computed by the injected app helper — load-in→load-out ∪ perf dates).
        span = _d['show_span_dates'](db, show)
        # Production manager on duty (3.35.0) — printed under the org line
        # so the desk knows who to call.
        show_pm, pm_by_date, pm_runs = _pm_payload(db, show, span)
    finally:
        db.close()

    day_groups = _day_columns(span)
    html_str = render_template(
        'pdf/security_signin_pdf.html',
        show=dict(show),
        names=names,
        blank_rows=BLANK_WALKUP_ROWS,
        day_groups=day_groups,
        span_first=span[0] if day_groups else '',
        span_last=span[-1] if day_groups else '',
        # single-day sheet: that day's PM (no dates at all → the show PM)
        pm_single=(pm_by_date.get(span[0]) if span else show_pm),
        pm_runs=pm_runs,
        pm_by_date=pm_by_date,
        pdf_colors=pdf_colors,
        logo_data=logo_data,
        generated_date=date.today().isoformat(),
    )
    from weasyprint import HTML as WP_HTML
    _fc = _d.get('pdf_font_config')
    # Every image in the template is a data: URL, so the base is never used.
    pdf_bytes = WP_HTML(string=html_str, base_url='/').write_pdf(
        font_config=_fc() if _fc else None)
    return show, len(names), pdf_bytes


def sheet_filename(show):
    return f"Security_SignIn_{secure_filename(show['name'] or '') or 'show_%d' % show['id']}.pdf"


def _pdf_view(show_id):
    _require_show(show_id)
    try:
        show, count, pdf_bytes = build_sheet(show_id)
    except LookupError:
        abort(404)
    except db_adapter.DatabaseUnavailable:
        raise
    except Exception as e:
        _d['app'].logger.error(
            f'WeasyPrint security-signin error show_id={show_id}: {e}')
        return 'PDF generation failed.', 500

    _d['syslog_logger'].info(
        f"SECURITY_SIGNIN_EXPORT show_id={show_id} count={count} "
        f"by={session.get('username')}")
    resp = make_response(pdf_bytes)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = \
        _d['safe_content_disposition'](sheet_filename(show))
    return resp


# ─── Registration ─────────────────────────────────────────────────────────────

def register(app, **deps):
    """
    Wire the module into the Flask app. `deps` must provide:
      get_db, login_required, can_access_show,
      module_enabled, log_audit, syslog_logger, get_venue_pdf_colors,
      get_logo_for_venue, safe_content_disposition, show_span_dates,
      pdf_font_config (the shared WeasyPrint FontConfiguration getter), and
      pm_contacts_for_show (3.35.0 — app.py's PM contact-card resolver:
      (db, show_id, dates) → {'show_pm': card, 'days': {iso: card}}).
    Called once from app.py; everything else in this file is self-contained.
    """
    _d.update(deps, app=app)
    login = deps['login_required']

    def _guard(view):
        return login(_module_required(view))

    app.add_url_rule('/shows/<int:show_id>/security',
                     'security_signin_page', _guard(_page_view))
    app.add_url_rule('/shows/<int:show_id>/security/names',
                     'security_signin_names', _guard(_names_get_view))
    app.add_url_rule('/shows/<int:show_id>/security/names',
                     'security_signin_save', _guard(_names_save_view),
                     methods=['POST'])
    app.add_url_rule('/shows/<int:show_id>/security/parse',
                     'security_signin_parse', _guard(_parse_view),
                     methods=['POST'])
    app.add_url_rule('/shows/<int:show_id>/security/sheet.pdf',
                     'security_signin_pdf', _guard(_pdf_view))
