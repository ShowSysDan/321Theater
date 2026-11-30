# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Guest survey comments — SANDBOXED module (3.62.0).

The Guest Experience dashboard (Qualtrics) is exported to CSV once a week and
filtered to the last 9 days. An admin drops that file on Settings → Guest
Comments; every free-text answer is stored once, classified as technical or
not, and filed under the show the guest attended. From there the comments
show on that show's Post Show tab (technical only), feed Reports → Guest
Comments, and go to the AI weekly summary.

All the reading of the file — columns, classification, show matching, report
text — is `guest_survey.py`, which is pure and has its own self-test. This
module is the database, the routes and the admin screen around it.

PII — THE HARD RULE
A guest-survey export carries the respondent's name, e-mail address, IP
address and geo coordinates. `guest_survey.parse_csv()` never reads those
columns and masks contact details a guest typed into the answer itself, so
what reaches this module is already clean. Keep it that way: comment text
never goes to syslog, to audit, into a URL or into an e-mail subject. Every
line this module logs carries ids, counts and codes only.

DE-DUPLICATION — `(response_id, field_key)`
Consecutive weekly pulls overlap, so the same response arrives again the next
week. The unique index on `(response_id, field_key)` is the identity, and
every insert is `ON CONFLICT … DO NOTHING RETURNING id`: a re-uploaded week
inserts nothing and — this is the point — NEVER overwrites a row. A show
somebody assigned by hand survives any number of re-imports.

MATCHING — date, then name, then venue
`guest_survey.choose_show()` scores each candidate show; a tie is never
guessed, it comes back unmatched with a reason for a person to resolve. The
candidates are built here with ONE query per import: every show with a
performance (or, for a show with no performance rows, its own `show_date`) on
a date in the file's span, minus test and cancelled shows — a survey answer
is about a performance that happened. `status` is deliberately NOT filtered:
by the time the export lands, last week's shows are usually archived.

The export spells venues its own way ('STEINMETZ HALL'), so `guest_venue_map`
maps the survey's venue string to the app's. A venue mapped `is_ignored = 1`
is dropped at import (this is how 'EVENT PARKING' rows stay out). The mapped
name is what matching compares against; `guest_comments.venue_raw` keeps the
SURVEY's own string, because that is what the weekly report has always
printed and what the unmapped-venues panel needs to find.

SANDBOX RULES (mirrors spot_module / security_module):
  * Never imports app.py: one `register(app, **deps)` call, everything else
    through the injected `_d`.
  * Owns `guest_survey_imports`, `guest_comments` and `guest_venue_map`.
    Nothing else is written — not even `shows`.
  * `guest_comments.show_id` is ON DELETE SET NULL on purpose: deleting a
    show must not destroy survey data, the comment simply becomes unmatched
    again. So the table is in app.py's merge-move list, NOT its purge list.
  * The module flag (Settings → Modules, key `guest_comments`, default OFF)
    gates the show route and the show-page UI. The settings page stays
    reachable for admins so the venue map can be set up first.
  * Every reader takes a `db` the caller owns and never closes it.

Syslog: GUEST_SURVEY_IMPORT, GUEST_SURVEY_IMPORT_DELETE, GUEST_COMMENT_ASSIGN,
GUEST_COMMENT_HIDE, GUEST_COMMENT_REMATCH, GUEST_VENUE_MAP.
"""

from datetime import date, datetime
from functools import wraps

from flask import abort, jsonify, render_template, request, session

import guest_survey

_d = {}

MODULE_KEY = 'guest_comments'

# The gate before a byte of the upload is parsed. guest_survey caps the parse
# itself as well (MAX_BYTES / MAX_ROWS); this one is what a person is told.
MAX_UPLOAD_BYTES = guest_survey.MAX_BYTES
UPLOAD_EXTENSIONS = ('.csv', '.txt')

PREVIEW_SAMPLE = 15      # comments shown with their match by "Check file"
MAX_UNMATCHED = 300      # unmatched comments listed on the settings page
MAX_HIDDEN = 200         # hidden comments listed, so a mis-click can be undone
MAX_SHOWS = 500          # shows offered in the assign picker
MAX_VENUES = 200         # survey venue strings listed in the mapping panel
MAX_HISTORY = 50         # import runs listed
MAX_REMATCH = 5000       # comments one Re-match pass reconsiders
MAX_IDS = 500            # ids one hide/unhide call may carry
_EXISTS_CHUNK = 1000     # response ids per duplicate probe statement


# ─── Module gate ──────────────────────────────────────────────────────────────

def enabled():
    """True when Settings → Modules has Guest Survey Comments switched on."""
    return bool(_d['module_enabled'](MODULE_KEY))


def _module_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not enabled():
            abort(404)
        return f(*args, **kwargs)
    return decorated


def _readonly_refusal():
    """A JSON 403 for a read-only account, or None.

    Raw `session['is_readonly']`, not `_readonly_guard`'s rule: these routes
    write show-linked data, so a read-only ADMIN is refused too (the
    Clone-show decision, 3.56.2). The admin exemption is for Settings
    CONFIGURATION, which an import is not."""
    if session.get('is_readonly'):
        return jsonify({'success': False, 'error': 'Read-only access.'}), 403
    return None


def _body():
    """The request's JSON body as a dict — {} for a missing, invalid or
    non-object body (a bare string / number / list), so a malformed body gets
    the route's own 400 instead of an AttributeError 500 (app.py `_json_obj`)."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


# ─── Value coercion ───────────────────────────────────────────────────────────

def _as_date(v):
    """A DB or request value → `date`, or None. PostgreSQL hands back date /
    datetime objects, a JSON body hands back ISO strings — never assume
    either (app.py `_as_date`)."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _as_dt(v):
    """A DB value → `datetime`, or None."""
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    try:
        return datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def _iso(v):
    return v.isoformat() if hasattr(v, 'isoformat') else v


def _int(v):
    """A request value → int, or None. Never raises."""
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _csv_list(s):
    """'audio,acoustics' → ['audio', 'acoustics']."""
    return [p for p in (x.strip() for x in str(s or '').split(',')) if p]


def _csv_join(items):
    """Categories / keywords for storage, comma-joined. Each value is
    whitespace-collapsed and any comma of its own becomes a space, so
    `_csv_list()` is the exact inverse."""
    out = []
    for x in items or []:
        v = ' '.join(str(x).replace(',', ' ').split())
        if v:
            out.append(v)
    return ','.join(out)


def _hhmm(value):
    """A stored `perf_time` → 'HH:MM', or '' when it isn't a time.

    app.py's `_parse_24h_time` is not injected here, and `perf_time` holds
    free text ('7pm and 9pm', 'TBD') on legacy rows. An unreadable time
    simply contributes nothing: in `choose_show()` the time is only ever a
    tie-breaker on top of the date and the show name."""
    s = str(value or '').strip()
    if not s:
        return ''
    if ':' in s:
        parts = s.split(':')
        if len(parts) not in (2, 3):
            return ''
        try:
            h, m = int(parts[0]), int(parts[1])
        except ValueError:
            return ''
    elif s.isdigit() and len(s) in (3, 4):
        h, m = int(s[:-2]), int(s[-2:])
    else:
        return ''
    return '%02d:%02d' % (h, m) if 0 <= h <= 23 and 0 <= m <= 59 else ''


# ─── Readers ──────────────────────────────────────────────────────────────────
# Every reader is handed a `db` the caller owns and never closes it, and every
# one returns the same CommentDict through _row_out() so the show page,
# Reports, the weekly summary and this module's own screens cannot drift.
# `recorded_at` is a value the export carried, stamped from Python — not a DB
# clock default — so it is selected plainly, never `::timestamptz`.
_COLS = ('id, show_id, show_date, show_time, venue_raw, show_raw, comment_text, '
         'field_key, sentiment, is_technical, categories, keywords, recorded_at, '
         'match_method, match_note, is_hidden')


def _row_out(r):
    """One `guest_comments` row → THE CommentDict every reader hands back."""
    cats = _csv_list(r['categories'])
    d = _as_date(r['show_date'])
    return {
        'id': r['id'], 'show_id': r['show_id'],
        'show_date': d, 'show_time': (r['show_time'] or '').strip(),
        'date': d.isoformat() if d else '',
        'venue': r['venue_raw'] or '',
        'show': r['show_raw'] or '',
        'text': r['comment_text'] or '',
        'field_key': r['field_key'] or '',
        'field_label': guest_survey.FIELD_LABELS.get(r['field_key'], r['field_key'] or ''),
        'sentiment': r['sentiment'] or '',
        'is_technical': bool(r['is_technical']),
        'categories': cats,
        'areas': [guest_survey.CATEGORY_LABELS.get(c, c) for c in cats],
        'keywords': _csv_list(r['keywords']),
        'recorded_at': _as_dt(r['recorded_at']),
        'match_method': r['match_method'] or '',
        'match_note': r['match_note'] or '',
        'is_hidden': bool(r['is_hidden']),
    }


def comments_for_show(db, show_id, technical_only=True):
    """This show's guest comments, oldest first.

    The Post Show tab passes the default — the owner's decision is that only
    TECHNICAL comments render there; the rest are imported and counted but
    never shown on a show. Hidden comments are excluded, always."""
    tech = ' AND is_technical = 1' if technical_only else ''
    rows = db.execute(
        f'SELECT {_COLS} FROM guest_comments '
        f'WHERE show_id = %s AND is_hidden = 0{tech} '
        f'ORDER BY show_date, id', (show_id,)).fetchall()
    return [_row_out(r) for r in rows]


def comments_for_shows(db, show_ids, technical_only=False):
    """{show_id: [CommentDict]} for several shows in one query — the weekly
    summary reads every comment, technical or not. A show with none is absent
    from the dict."""
    if not show_ids:
        return {}
    tech = ' AND is_technical = 1' if technical_only else ''
    rows = db.execute(
        f'SELECT {_COLS} FROM guest_comments '
        f'WHERE show_id = ANY(%s) AND is_hidden = 0{tech} '
        f'ORDER BY show_date, id', (list(show_ids),)).fetchall()
    out = {}
    for r in rows:
        out.setdefault(r['show_id'], []).append(_row_out(r))
    return out


def counts_for_shows(db, show_ids):
    """{show_id: {'total', 'technical', 'negative', 'positive',
    'technical_negative'}} — one aggregate, zeros filled in for every show
    asked about, so a caller never has to guess at a missing key."""
    out = {int(s): {'total': 0, 'technical': 0, 'negative': 0, 'positive': 0,
                    'technical_negative': 0} for s in (show_ids or [])}
    if not out:
        return out
    rows = db.execute("""
        SELECT show_id, COUNT(*) AS total,
               COALESCE(SUM(CASE WHEN is_technical = 1 THEN 1 ELSE 0 END), 0) AS technical,
               COALESCE(SUM(CASE WHEN sentiment = 'negative' THEN 1 ELSE 0 END), 0) AS negative,
               COALESCE(SUM(CASE WHEN sentiment = 'positive' THEN 1 ELSE 0 END), 0) AS positive,
               COALESCE(SUM(CASE WHEN is_technical = 1 AND sentiment = 'negative'
                                 THEN 1 ELSE 0 END), 0) AS technical_negative
          FROM guest_comments
         WHERE show_id = ANY(%s) AND is_hidden = 0
         GROUP BY show_id""", (list(out),)).fetchall()
    for r in rows:
        out[r['show_id']] = {'total': int(r['total']), 'technical': int(r['technical']),
                             'negative': int(r['negative']), 'positive': int(r['positive']),
                             'technical_negative': int(r['technical_negative'])}
    return out


def comments_for_report(db, show_ids=None, d_from=None, d_to=None,
                        venue=None, technical_only=True):
    """The weekly report's rows.

    The filters are on the COMMENT, not on a show: `show_date` for the range
    and `venue_raw` for the venue, because a comment that could not be matched
    to a show must still appear — that is the whole point of the report.
    `show_ids` is the one show-shaped filter: pass a list and only comments
    matched to one of those shows come back (app.py uses it when a company or
    drill filter narrowed `_report_shows()`); pass None for no narrowing.

    A venue is matched case- and space-insensitively against the survey's own
    venue string AND against every survey venue `guest_venue_map` points at
    that venue, so a mapped spelling is found either way. `venue_raw` is
    stored whitespace-collapsed by `guest_survey.clean_text()`, which is what
    lets the comparison be a plain `lower()`."""
    conds = ['is_hidden = 0']
    params = []
    if technical_only:
        conds.append('is_technical = 1')
    if show_ids is not None:
        if not show_ids:
            return []
        conds.append('show_id = ANY(%s)')
        params.append(list(show_ids))
    if d_from:
        conds.append('show_date >= %s')
        params.append(_as_date(d_from))
    if d_to:
        conds.append('show_date <= %s')
        params.append(_as_date(d_to))
    if venue:
        want = guest_survey.venue_key(venue)
        keys = {want}
        for key, m in load_venue_map(db).items():
            if guest_survey.venue_key(m['venue']) == want:
                keys.add(key)
        conds.append('lower(venue_raw) = ANY(%s)')
        params.append(sorted(keys))
    rows = db.execute(
        f'SELECT {_COLS} FROM guest_comments WHERE {" AND ".join(conds)} '
        f'ORDER BY show_date, venue_raw, id', tuple(params)).fetchall()
    return [_row_out(r) for r in rows]


# ─── Venue map ────────────────────────────────────────────────────────────────

def load_venue_map(db):
    """{survey venue key: {'venue': the app's venue name, 'ignored': bool}}.

    `guest_venue_map.survey_venue` is stored in the `venue_key()` form, so
    the lookup is a plain dict hit — but it is normalised again on the way in
    so a hand-edited row can't go missing."""
    out = {}
    for r in db.execute('SELECT survey_venue, venue_name, is_ignored '
                        'FROM guest_venue_map').fetchall():
        key = guest_survey.venue_key(r['survey_venue'])
        if key:
            out[key] = {'venue': ' '.join((r['venue_name'] or '').split()),
                        'ignored': bool(r['is_ignored'])}
    return out


def _mapped_venue(comment_venue, vmap):
    """(keep?, venue to match on). The survey's venue string through the map:
    an ignored venue drops the row, a mapped venue is matched under the app's
    spelling, an unmapped one stands as it came."""
    m = vmap.get(guest_survey.venue_key(comment_venue))
    if m and m['ignored']:
        return False, ''
    return True, (m['venue'] if m and m['venue'] else (comment_venue or ''))


# ─── Candidate shows ──────────────────────────────────────────────────────────

def _candidates(db, d_from, d_to):
    """Every show a comment in [d_from, d_to] could belong to, as the dicts
    `guest_survey.choose_show()` scores: {'id', 'name', 'venue', 'dates',
    'times'}.

    ONE query for the whole import — the UNION ALL shape `spot_module.plan()`
    uses, so a show with no performance rows is still a candidate through its
    own `shows.show_date`. Test and cancelled shows are never candidates; any
    `status` is, because last week's shows are archived by the time the
    export arrives."""
    if not d_from or not d_to:
        return []
    rows = db.execute("""
        SELECT x.id, x.name, x.venue, x.d, x.t FROM (
          SELECT s.id, s.name, s.venue, p.perf_date AS d, p.perf_time AS t
            FROM shows s JOIN show_performances p ON p.show_id = s.id
           WHERE COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0
          UNION ALL
          SELECT s.id, s.name, s.venue, s.show_date, s.show_time
            FROM shows s
           WHERE COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0
             AND NOT EXISTS (SELECT 1 FROM show_performances p WHERE p.show_id = s.id)
        ) x
        WHERE x.d IS NOT NULL AND x.d BETWEEN %s AND %s
        ORDER BY x.d, x.id""", (d_from, d_to)).fetchall()
    out = {}
    for r in rows:
        c = out.get(r['id'])
        if c is None:
            c = out[r['id']] = {'id': r['id'], 'name': r['name'] or '',
                                'venue': r['venue'] or '', 'dates': set(), 'times': set()}
        d = _as_date(r['d'])
        if not d:
            continue
        c['dates'].add(d)
        t = _hhmm(r['t'])
        if t:
            c['times'].add((d, t))
    return list(out.values())


def _cand_json(cands):
    """The candidate shows for the assign picker: ids, names, venues and the
    dates they played, so the page can offer the shows that were on the day a
    comment is about."""
    out = [{'id': c['id'], 'name': c['name'], 'venue': c['venue'],
            'dates': sorted(d.isoformat() for d in c['dates'])}
           for c in cands]
    # Newest first before the cap: a long-lived unmatched row (a venue nobody
    # has mapped) stretches the span back months, and keeping the OLDEST 500
    # would drop exactly the shows this week's comments need.
    out.sort(key=lambda c: (c['dates'][-1] if c['dates'] else '', c['name'].lower()),
             reverse=True)
    return out[:MAX_SHOWS]


# ─── Reading an export ────────────────────────────────────────────────────────

def _read_upload():
    """The uploaded export as bytes: (data, filename, error). `error` is a
    plain sentence for the admin — never an exception string."""
    f = request.files.get('file')
    name = ' '.join(str((f.filename if f else '') or '').replace('\\', '/').split('/')[-1].split())
    if f is None or not name:
        return None, '', 'Choose the CSV export to read.'
    name = name[:200]
    if not name.lower().endswith(UPLOAD_EXTENSIONS):
        return None, name, ('Upload the .csv export Qualtrics gives you '
                            '(.csv or .txt).')
    raw = f.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        return None, name, ('That file is larger than %d MB.'
                            % (MAX_UPLOAD_BYTES // (1024 * 1024)))
    if not raw:
        return None, name, 'That file is empty.'
    return raw, name, None


def _existing_keys(db, response_ids):
    """The (response_id, field_key) pairs already stored, so the preview can
    say how much of the file is last week's overlap. Probed in chunks: a
    weekly export is small, but the parser allows 50 000 responses."""
    out = set()
    ids = sorted({r for r in response_ids if r})
    for i in range(0, len(ids), _EXISTS_CHUNK):
        for r in db.execute('SELECT response_id, field_key FROM guest_comments '
                            'WHERE response_id = ANY(%s)',
                            (ids[i:i + _EXISTS_CHUNK],)).fetchall():
            out.add((r['response_id'], r['field_key']))
    return out


def _prepare(db, parsed):
    """The parsed file turned into rows ready to insert, with the counts the
    preview and the import both report. Writes nothing.

    'new' / 'duplicate' here are what the file looks like against the data as
    it is now; the import's own `ON CONFLICT` is the authority and reports
    its real numbers. 'technical' / 'matched' / 'unmatched' count the NEW rows
    only — a duplicate changes nothing, by design."""
    vmap = load_venue_map(db)
    counts = {'found': len(parsed['comments']), 'ignored': 0, 'new': 0,
              'duplicate': 0, 'technical': 0, 'matched': 0, 'unmatched': 0}
    kept = []
    for c in parsed['comments']:
        keep, venue = _mapped_venue(c['venue_raw'], vmap)
        if not keep:
            counts['ignored'] += 1
            continue
        kept.append((c, venue))
    existing = _existing_keys(db, [c['response_id'] for c, _ in kept])
    cands = _candidates(db, parsed['date_from'], parsed['date_to'])
    rows, sample = [], []
    for c, venue in kept:
        show_id, method, note = guest_survey.choose_show(dict(c, venue_raw=venue), cands)
        is_new = (c['response_id'], c['field_key']) not in existing
        if is_new:
            counts['new'] += 1
            counts['technical'] += 1 if c['is_technical'] else 0
            counts['matched' if show_id else 'unmatched'] += 1
        else:
            counts['duplicate'] += 1
        rows.append({'c': c, 'show_id': show_id, 'method': method, 'note': note[:500]})
        if len(sample) < PREVIEW_SAMPLE:
            sample.append({
                'date': _iso(c['show_date']) or '',
                'venue': c['venue_raw'], 'show': c['show_raw'],
                'question': c['field_label'], 'sentiment': c['sentiment'],
                'is_technical': bool(c['is_technical']),
                'areas': [guest_survey.CATEGORY_LABELS.get(k, k) for k in c['categories']],
                'text': c['text'],
                'show_name': next((x['name'] for x in cands if x['id'] == show_id), ''),
                'match': note, 'is_new': is_new,
            })
    return {'counts': counts, 'rows': rows, 'sample': sample}


# ─── Routes: import ───────────────────────────────────────────────────────────

def _preview_view():
    """"Check file": parse the upload, say what it holds and what would be
    stored. Writes nothing — not even an import row."""
    raw, filename, err = _read_upload()
    if err:
        return jsonify({'success': False, 'error': err}), 400
    parsed = guest_survey.parse_csv(raw)
    if not parsed['ok']:
        return jsonify({'success': False, 'problems': parsed['problems'],
                        'error': (parsed['problems'] or
                                  ['Nothing could be read from that file.'])[0]}), 400
    db = _d['get_db']()
    try:
        prep = _prepare(db, parsed)
    finally:
        db.close()
    return jsonify({'success': True, 'filename': filename,
                    'rows_read': parsed['rows_read'],
                    'date_from': _iso(parsed['date_from']),
                    'date_to': _iso(parsed['date_to']),
                    'problems': parsed['problems'],
                    'counts': prep['counts'], 'sample': prep['sample']})


def _import_view():
    """Store the upload. The file itself is never kept — only the comments and
    one `guest_survey_imports` row of counts."""
    refused = _readonly_refusal()
    if refused:
        return refused
    raw, filename, err = _read_upload()
    if err:
        return jsonify({'success': False, 'error': err}), 400
    parsed = guest_survey.parse_csv(raw)
    if not parsed['ok']:
        return jsonify({'success': False, 'problems': parsed['problems'],
                        'error': (parsed['problems'] or
                                  ['Nothing could be read from that file.'])[0]}), 400
    db = _d['get_db']()
    try:
        prep = _prepare(db, parsed)
        # The import row first: every comment points at it.
        iid = db.execute("""
            INSERT INTO guest_survey_imports
              (filename, imported_by, parser_version, rows_read, comments_found,
               date_from, date_to, note)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (filename, session.get('user_id'), guest_survey.VERSION,
             parsed['rows_read'], prep['counts']['found'],
             parsed['date_from'], parsed['date_to'],
             '; '.join(parsed['problems'])[:500])).fetchone()['id']
        new = dup = technical = matched = 0
        for row in prep['rows']:
            c = row['c']
            got = db.execute("""
                INSERT INTO guest_comments
                  (import_id, response_id, field_key, comment_text, venue_raw,
                   show_raw, show_date, show_time, recorded_at, source_sentiment,
                   sentiment, is_technical, categories, keywords, show_id,
                   match_method, match_note)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (response_id, field_key) DO NOTHING
                RETURNING id""",
                (iid, c['response_id'], c['field_key'], c['text'], c['venue_raw'],
                 c['show_raw'], c['show_date'], c['show_time'], c['recorded_at'],
                 c['source_sentiment'], c['sentiment'], 1 if c['is_technical'] else 0,
                 _csv_join(c['categories']), _csv_join(c['keywords']),
                 row['show_id'], row['method'], row['note'])).fetchone()
            if got is None:
                # Last week's overlap. Never an UPDATE: a show assigned by
                # hand must survive every re-import.
                dup += 1
                continue
            new += 1
            technical += 1 if c['is_technical'] else 0
            matched += 1 if row['show_id'] else 0
        db.execute("""UPDATE guest_survey_imports
                         SET comments_new = %s, comments_duplicate = %s,
                             technical_new = %s, matched_new = %s
                       WHERE id = %s""", (new, dup, technical, matched, iid))
        _d['log_audit'](db, 'GUEST_SURVEY_IMPORT', 'guest_survey_import', iid,
                        detail=(f"{filename}: rows={parsed['rows_read']} "
                                f'found={prep["counts"]["found"]} new={new} '
                                f'duplicate={dup} technical={technical} '
                                f'matched={matched} ignored={prep["counts"]["ignored"]}'))
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(
        f"GUEST_SURVEY_IMPORT id={iid} rows={parsed['rows_read']} new={new} "
        f'dup={dup} technical={technical} matched={matched} '
        f'ignored={prep["counts"]["ignored"]} by={session.get("username")}')
    return jsonify({'success': True, 'import_id': iid, 'filename': filename,
                    'rows_read': parsed['rows_read'],
                    'date_from': _iso(parsed['date_from']),
                    'date_to': _iso(parsed['date_to']),
                    'problems': parsed['problems'],
                    'counts': {'found': prep['counts']['found'],
                               'ignored': prep['counts']['ignored'],
                               'new': new, 'duplicate': dup,
                               'technical': technical, 'matched': matched,
                               'unmatched': new - matched}})


def _import_delete_view(iid):
    """Undo a wrong file: drop the comments it brought in that nobody has
    assigned by hand, then the import row itself. A hand-assigned comment is
    KEPT — the response is real, only the run was wrong — and the answer says
    how many stayed."""
    refused = _readonly_refusal()
    if refused:
        return refused
    db = _d['get_db']()
    try:
        if not db.execute('SELECT 1 FROM guest_survey_imports WHERE id = %s',
                          (iid,)).fetchone():
            abort(404)
        # Hidden rows stay for the same reason hand-assigned ones do: both are
        # a person's decision about that comment. Dropping a hidden one would
        # bring it back, visible, on the next import of the same week.
        deleted = len(db.execute(
            "DELETE FROM guest_comments WHERE import_id = %s "
            "AND COALESCE(match_method, '') <> 'manual' AND is_hidden = 0 "
            "RETURNING id", (iid,)).fetchall())
        kept = db.execute('SELECT COUNT(*) AS n FROM guest_comments WHERE import_id = %s',
                          (iid,)).fetchone()['n']
        # The remaining comments' import_id goes NULL (ON DELETE SET NULL):
        # they keep their text and their show, they just lose the run.
        db.execute('DELETE FROM guest_survey_imports WHERE id = %s', (iid,))
        _d['log_audit'](db, 'GUEST_SURVEY_IMPORT_DELETE', 'guest_survey_import', iid,
                        detail=f'deleted={deleted} kept={kept}')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f'GUEST_SURVEY_IMPORT_DELETE id={iid} deleted={deleted} '
                             f"kept={kept} by={session.get('username')}")
    return jsonify({'success': True, 'deleted': deleted, 'kept': kept})


# ─── Routes: fixing up by hand ────────────────────────────────────────────────

def _assign_view():
    """Put one comment on a show, or take it off one: {id, show_id|null}.

    Either way the comment is stamped `manual`, which is what protects it
    from Re-match and from the delete of its import — a person deciding a
    comment belongs to nothing is a decision, not a gap."""
    refused = _readonly_refusal()
    if refused:
        return refused
    data = _body()
    cid = _int(data.get('id'))
    if cid is None:
        return jsonify({'success': False, 'error': 'Which comment?'}), 400
    raw_show = data.get('show_id')
    show_id = None if raw_show in (None, '', 'none') else _int(raw_show)
    if raw_show not in (None, '', 'none') and show_id is None:
        return jsonify({'success': False, 'error': 'Bad show id.'}), 400
    db = _d['get_db']()
    try:
        if not db.execute('SELECT 1 FROM guest_comments WHERE id = %s', (cid,)).fetchone():
            abort(404)
        if show_id is not None and not db.execute(
                'SELECT 1 FROM shows WHERE id = %s', (show_id,)).fetchone():
            return jsonify({'success': False, 'error': 'That show no longer exists.'}), 404
        note = ('assigned by hand' if show_id is not None else 'left unmatched by hand')
        db.execute("UPDATE guest_comments SET show_id = %s, match_method = 'manual', "
                   'match_note = %s WHERE id = %s', (show_id, note, cid))
        _d['log_audit'](db, 'GUEST_COMMENT_ASSIGN', 'guest_comment', cid,
                        show_id=show_id, detail=note)
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f'GUEST_COMMENT_ASSIGN id={cid} show={show_id} '
                             f"by={session.get('username')}")
    return jsonify({'success': True})


def _hide_view():
    """Hide or unhide comments: {ids: [...], hidden: bool}. A hidden comment
    is kept in full but excluded from every reader — the way a junk answer is
    taken out of the weekly report without destroying the response."""
    refused = _readonly_refusal()
    if refused:
        return refused
    data = _body()
    raw = data.get('ids')
    if not isinstance(raw, list) or not raw:
        return jsonify({'success': False, 'error': 'Which comments?'}), 400
    if len(raw) > MAX_IDS:
        return jsonify({'success': False,
                        'error': f'At most {MAX_IDS} comments at a time.'}), 400
    ids = sorted({i for i in (_int(x) for x in raw) if i is not None})
    if not ids:
        return jsonify({'success': False, 'error': 'Which comments?'}), 400
    hidden = 1 if data.get('hidden', True) in (True, 1, '1', 'true', 'on') else 0
    db = _d['get_db']()
    try:
        changed = len(db.execute('UPDATE guest_comments SET is_hidden = %s '
                                 'WHERE id = ANY(%s) AND is_hidden <> %s RETURNING id',
                                 (hidden, ids, hidden)).fetchall())
        if changed:
            _d['log_audit'](db, 'GUEST_COMMENT_HIDE', 'guest_comment', None,
                            detail=f'hidden={hidden} count={changed}')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f'GUEST_COMMENT_HIDE hidden={hidden} count={changed} '
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'changed': changed, 'hidden': bool(hidden)})


def _rematch_view():
    """Run the matcher again over every comment still unmatched — after the
    venue map was filled in, or after the show it belongs to was finally
    created. Comments stamped `manual` are left alone, and a comment that
    already has a show is never moved."""
    refused = _readonly_refusal()
    if refused:
        return refused
    db = _d['get_db']()
    try:
        rows = db.execute(
            "SELECT id, venue_raw, show_raw, show_date, show_time, match_note "
            "FROM guest_comments WHERE show_id IS NULL AND is_hidden = 0 "
            "AND COALESCE(match_method, '') <> 'manual' "
            "ORDER BY show_date DESC NULLS LAST, id DESC LIMIT %s", (MAX_REMATCH,)).fetchall()
        vmap = load_venue_map(db)
        dates = [d for d in (_as_date(r['show_date']) for r in rows) if d]
        cands = _candidates(db, min(dates), max(dates)) if dates else []
        matched = 0
        for r in rows:
            keep, venue = _mapped_venue(r['venue_raw'], vmap)
            if not keep:
                continue
            show_id, method, note = guest_survey.choose_show(
                {'show_raw': r['show_raw'], 'venue_raw': venue,
                 'show_date': _as_date(r['show_date']),
                 'show_time': (r['show_time'] or '').strip()}, cands)
            note = note[:500]
            if show_id is None and note == (r['match_note'] or ''):
                continue          # same answer as last time — don't write a row
            # The same predicate the SELECT used, on the WRITE: this pass can
            # run for thousands of rows, and the unmatched list's own Assign
            # buttons stay live while it does. Without it, a show someone
            # picked by hand mid-pass would be overwritten with None by a
            # decision taken before they picked it.
            wrote = db.execute(
                "UPDATE guest_comments SET show_id = %s, match_method = %s, "
                "match_note = %s WHERE id = %s AND show_id IS NULL "
                "AND COALESCE(match_method, '') <> 'manual' RETURNING id",
                (show_id, method, note, r['id'])).fetchall()
            if show_id and wrote:
                matched += 1            # a row someone claimed mid-pass isn't ours
        if rows:
            _d['log_audit'](db, 'GUEST_COMMENT_REMATCH', 'guest_comment', None,
                            detail=f'checked={len(rows)} matched={matched}')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f'GUEST_COMMENT_REMATCH checked={len(rows)} matched={matched} '
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'checked': len(rows), 'matched': matched})


def _venue_map_view():
    """One venue mapping: {survey_venue, venue_name, is_ignored} — or
    {survey_venue, delete: true}. A blank venue with 'ignore' off deletes the
    row, the same convention the venue-colors panel uses."""
    refused = _readonly_refusal()
    if refused:
        return refused
    data = _body()
    key = guest_survey.venue_key(data.get('survey_venue'))[:200]
    if not key:
        return jsonify({'success': False, 'error': 'Which survey venue?'}), 400
    venue = ' '.join(str(data.get('venue_name') or '').split())[:200]
    ignored = 1 if data.get('is_ignored') in (True, 1, '1', 'true', 'on') else 0
    drop = bool(data.get('delete')) or (not venue and not ignored)
    db = _d['get_db']()
    try:
        if drop:
            db.execute('DELETE FROM guest_venue_map WHERE survey_venue = %s', (key,))
        else:
            db.execute("""INSERT INTO guest_venue_map (survey_venue, venue_name, is_ignored)
                          VALUES (%s, %s, %s)
                          ON CONFLICT (survey_venue)
                          DO UPDATE SET venue_name = EXCLUDED.venue_name,
                                        is_ignored = EXCLUDED.is_ignored""",
                       (key, '' if ignored else venue, ignored))
        _d['log_audit'](db, 'SETTINGS_CHANGE', 'settings', None,
                        detail=('guest venue map: %s %s' %
                                (key, 'removed' if drop else
                                 ('ignored' if ignored else '→ ' + venue))))
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f'GUEST_VENUE_MAP venue={key!r} ignored={ignored} '
                             f"removed={1 if drop else 0} by={session.get('username')}")
    return jsonify({'success': True})


# ─── Routes: the settings page ────────────────────────────────────────────────

def _comment_json(c):
    """A CommentDict as JSON. `show_date` is dropped (the ISO `date` key is
    the one readers print) and `recorded_at` is ISO: jsonify() renders a naive
    datetime as an HTTP date labelled GMT, which it is not (3.3.3)."""
    out = dict(c)
    out.pop('show_date', None)
    out['recorded_at'] = _iso(c.get('recorded_at'))
    return out


def _settings_page_view():
    # `view_only` is raw `is_readonly`, NOT inject_version's `readonly_view`:
    # this page is admin-only, so readonly_view is always False here, while the
    # routes behind it refuse a read-only ADMIN too (`_readonly_refusal`). The
    # page has to hide exactly what the server refuses, so it gets its own flag
    # — the labor-scheduler rule (3.35.1).
    return render_template('guest_comments.html', user=_d['get_current_user'](),
                           module_on=enabled(),
                           view_only=bool(session.get('is_readonly')))


def _data_view():
    """Everything the settings page draws: the totals, the comments nobody
    could match, the shows to offer for them, the venue mapping with the
    survey venues seen in the data, and the import history."""
    db = _d['get_db']()
    try:
        stats = db.execute("""
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN is_technical = 1 AND is_hidden = 0
                                     THEN 1 ELSE 0 END), 0) AS technical,
                   COALESCE(SUM(CASE WHEN show_id IS NOT NULL AND is_hidden = 0
                                     THEN 1 ELSE 0 END), 0) AS matched,
                   COALESCE(SUM(CASE WHEN show_id IS NULL AND is_hidden = 0
                                     THEN 1 ELSE 0 END), 0) AS unmatched,
                   COALESCE(SUM(CASE WHEN is_hidden = 1 THEN 1 ELSE 0 END), 0) AS hidden,
                   MIN(show_date) AS first_date, MAX(show_date) AS last_date
              FROM guest_comments""").fetchone()
        unmatched = [_row_out(r) for r in db.execute(
            f'SELECT {_COLS} FROM guest_comments '
            f'WHERE show_id IS NULL AND is_hidden = 0 '
            f'ORDER BY show_date DESC NULLS LAST, id DESC LIMIT %s',
            (MAX_UNMATCHED,)).fetchall()]
        # Hidden comments are out of every reader, so this list is the only
        # way back from a mis-click on Hide — without it the row is gone from
        # the whole app with nothing offering to bring it back.
        hidden = [_row_out(r) for r in db.execute(
            f'SELECT {_COLS} FROM guest_comments WHERE is_hidden = 1 '
            f'ORDER BY show_date DESC NULLS LAST, id DESC LIMIT %s',
            (MAX_HIDDEN,)).fetchall()]
        dates = [c['show_date'] for c in unmatched if c['show_date']]
        shows = _cand_json(_candidates(db, min(dates), max(dates))) if dates else []
        seen = db.execute("""
            SELECT venue_raw, COUNT(*) AS n,
                   COALESCE(SUM(CASE WHEN show_id IS NULL THEN 1 ELSE 0 END), 0) AS unmatched
              FROM guest_comments GROUP BY venue_raw
             ORDER BY COUNT(*) DESC, venue_raw LIMIT %s""", (MAX_VENUES,)).fetchall()
        vmap = load_venue_map(db)
        venues = _d['get_distinct_venues'](db)
        history = db.execute("""
            SELECT i.id, i.filename, i.imported_at::timestamptz AS imported_at,
                   COALESCE(u.display_name, u.username, '') AS imported_by,
                   i.parser_version, i.rows_read, i.comments_found, i.comments_new,
                   i.comments_duplicate, i.technical_new, i.matched_new,
                   i.date_from, i.date_to, i.note
              FROM guest_survey_imports i
              LEFT JOIN users u ON u.id = i.imported_by
             ORDER BY i.id DESC LIMIT %s""", (MAX_HISTORY,)).fetchall()
    finally:
        db.close()
    counted = {}
    for r in seen:
        key = guest_survey.venue_key(r['venue_raw'])
        e = counted.setdefault(key, {'survey_venue': key, 'example': r['venue_raw'] or '',
                                     'comments': 0, 'unmatched': 0})
        e['comments'] += int(r['n'])
        e['unmatched'] += int(r['unmatched'])
    mapping = []
    for key in sorted(set(vmap) | set(counted)):
        m = vmap.get(key)
        e = counted.get(key, {})
        mapping.append({'survey_venue': key,
                        'example': e.get('example', '') or key,
                        'venue_name': m['venue'] if m else '',
                        'is_ignored': bool(m and m['ignored']),
                        'is_mapped': m is not None,
                        'comments': e.get('comments', 0),
                        'unmatched': e.get('unmatched', 0)})
    return jsonify({
        'module_on': enabled(),
        'readonly': bool(session.get('is_readonly')),
        'stats': {'total': int(stats['total']), 'technical': int(stats['technical']),
                  'matched': int(stats['matched']), 'unmatched': int(stats['unmatched']),
                  'hidden': int(stats['hidden']),
                  'first_date': _iso(_as_date(stats['first_date'])) or '',
                  'last_date': _iso(_as_date(stats['last_date'])) or ''},
        'unmatched': [_comment_json(c) for c in unmatched],
        'unmatched_capped': len(unmatched) >= MAX_UNMATCHED,
        'hidden': [_comment_json(c) for c in hidden],
        'hidden_capped': len(hidden) >= MAX_HIDDEN,
        'shows': shows,
        'venues': venues,
        'mapping': mapping,
        'imports': [{'id': r['id'], 'filename': r['filename'] or '',
                     'imported_at': _iso(r['imported_at']),
                     'imported_by': r['imported_by'] or '',
                     'parser_version': r['parser_version'],
                     'rows_read': r['rows_read'], 'comments_found': r['comments_found'],
                     'comments_new': r['comments_new'],
                     'comments_duplicate': r['comments_duplicate'],
                     'technical_new': r['technical_new'], 'matched_new': r['matched_new'],
                     'date_from': _iso(_as_date(r['date_from'])) or '',
                     'date_to': _iso(_as_date(r['date_to'])) or '',
                     'note': r['note'] or ''} for r in history],
    })


# ─── Route: the show page ─────────────────────────────────────────────────────

def _show_view(show_id):
    """The Post Show tab's Guest Comments section: this show's TECHNICAL
    comments, plus the counts so the header can say how many of everything
    came in. Anyone who can open the show can read them — the same audience
    as the rest of Post-Show Notes."""
    if not _d['can_access_show'](session['user_id'], show_id):
        abort(403)
    db = _d['get_db']()
    try:
        if not db.execute('SELECT 1 FROM shows WHERE id = %s', (show_id,)).fetchone():
            abort(404)
        comments = comments_for_show(db, show_id, technical_only=True)
        counts = counts_for_shows(db, [show_id])[show_id]
    finally:
        db.close()
    return jsonify({'comments': [_comment_json(c) for c in comments], 'counts': counts})


def register(app, **deps):
    """Wire the module in. deps: get_db, get_current_user, login_required,
    admin_required, can_access_show, module_enabled, log_audit, syslog_logger,
    db_adapter, get_distinct_venues, test_mode."""
    _d.update(deps, app=app)
    login, admin = deps['login_required'], deps['admin_required']

    app.add_url_rule('/shows/<int:show_id>/guest-comments', 'guest_comments_show',
                     login(_module_required(_show_view)))
    # Settings stay reachable while the module is off, so the venue map and a
    # first import can be done before anyone sees the show-page section.
    app.add_url_rule('/settings/guest-comments', 'guest_comments_settings_page',
                     admin(_settings_page_view))
    app.add_url_rule('/settings/guest-comments/data', 'guest_comments_data',
                     admin(_data_view))
    app.add_url_rule('/settings/guest-comments/preview', 'guest_comments_preview',
                     admin(_preview_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/import', 'guest_comments_import',
                     admin(_import_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/assign', 'guest_comments_assign',
                     admin(_assign_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/hide', 'guest_comments_hide',
                     admin(_hide_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/rematch', 'guest_comments_rematch',
                     admin(_rematch_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/venue-map', 'guest_comments_venue_map',
                     admin(_venue_map_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/imports/<int:iid>/delete',
                     'guest_comments_import_delete', admin(_import_delete_view),
                     methods=['POST'])
