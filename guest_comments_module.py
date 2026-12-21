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

TWO OPINIONS, ONE ANSWER (3.63.0)
`guest_survey.classify()` reads keywords; an optional AI pass (ai_module, kind
`guest_review`) reads meaning. The model NEVER writes over the keyword answer:
it fills the `ai_*` columns, and every reader tests `_TECH_SQL` —
COALESCE(ai_technical, is_technical) = 1. So AI switched off, unreachable or
simply never run gives byte-for-byte 3.62.0's behaviour, and `clear_ai()` puts
a database that has been read back there in one statement. The model is also
boxed in: it classifies into the seven known area keys and nothing else, and
it may only place a comment on a show `match_queue()` already offered it for
that venue and date — `apply_matches()` re-derives that set from the database
rather than trusting the answer.

MATCHING — technical comments only (3.70.0), date, then name, then venue
Only a comment that is technical (keyword or AI verdict) is ever placed on a
show automatically; the rest are stored with no show. See `refile()`.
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
GUEST_COMMENT_HIDE, GUEST_COMMENT_REMATCH, GUEST_VENUE_MAP,
GUEST_COMMENT_AI_REVIEW, GUEST_COMMENT_AI_CLEAR, GUEST_COMMENT_DELETE,
GUEST_COMMENT_RESET.

BROWSE & DELETE (3.69.0)
Settings → Guest Comments → Browse & delete is the one place that lists
EVERY stored comment — what the importer filed under a show by itself
('auto'), what the AI placed ('ai'), what a person assigned ('manual'), what
has no show, hidden ones, and leftovers whose import row is gone (import_id
NULL: a deleted import keeps hand-assigned and hidden comments, and nothing
else could reach them afterwards). `_browse_where()` is THE filter, shared
by the list, the per-show summary and delete-matching, so what is deleted is
exactly what was listed. Deleting is PERMANENT (unlike Hide), admin-only,
refused for read-only accounts, and logs counts only — never comment text,
never the search words. Start over (`/reset`, typed DELETE) removes every
comment and the import history; the venue map is configuration and stays.
"""

import csv
import hashlib
import io
import json
from datetime import date, datetime
from functools import wraps

from flask import Response, abort, jsonify, render_template, request, session

import guest_survey

_d = {}

MODULE_KEY = 'guest_comments'

GUEST_REVIEW = 'guest_review'    # the ai_jobs kind; ai_module imports this name

# THE definition of "technical", now that there are two opinions. Every reader
# uses it; never write `is_technical = 1` again.
_TECH_SQL = 'COALESCE(ai_technical, is_technical) = 1'
_NOT_TECH_SQL = 'COALESCE(ai_technical, is_technical, 0) <> 1'

# ONLY TECHNICAL COMMENTS ARE FILED UNDER A SHOW (3.70.0, the owner's call:
# "we only care about technical comments"). The importer, Re-match and the AI
# match pass place technical comments only; a non-technical one is stored
# (the AI may still promote it, and de-duplication needs the row) but stays
# off every show. `refile()` keeps that true when a verdict changes. A show
# a PERSON assigned ('manual') is theirs and never touched.
_NOT_TECH_NOTE = 'Not technical: only technical comments are filed under a show'

# NON-TECHNICAL COMMENTS ARE DISCARDED (3.71.0, the owner's call: "after the
# AI sweep, anything non technical should be discarded"). A comment the AI has
# judged not technical (ai_technical = 0) is DELETED by
# `discard_non_technical()`; with AI switched off the keyword verdict decides,
# at import. `guest_comment_discards` keeps only (response_id, field_key) so
# next week's overlapping export does not bring the answer back. Until the AI
# has read it, a comment the keywords call non-technical is stored but out of
# sight: every reader and admin list filters on _TECH_SQL.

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
MAX_IDS = 500            # ids one hide/unhide/delete call may carry
BROWSE_PAGE = 100        # comments per page of Browse & delete (3.69.0)
MAX_BROWSE_OFFSET = 100000
MAX_SHOW_SUMMARY = 500   # shows listed in Browse & delete's "By show"
MAX_Q = 200              # characters of a Browse search
MAX_EXPORT = 50000       # rows one kept / discarded CSV may carry (3.73.0)
MAX_AI_CHANGES = 100     # rows in the page's "What the AI changed" panel
MAX_AI_MATCH = 300       # unmatched comments one AI match pass considers
AI_NOTE_MAX = 200        # the model's one line of reasoning, as stored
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
# clock default — so it is selected plainly, never `::timestamptz`. The ai_*
# columns ride along because _row_out answers with the EFFECTIVE verdict, not
# because any reader cares which of the two opinions it got.
_COLS = ('id, show_id, show_date, show_time, venue_raw, show_raw, comment_text, '
         'field_key, sentiment, is_technical, categories, keywords, recorded_at, '
         'match_method, match_note, is_hidden, ai_technical, ai_areas, ai_note')


def _area_keys(value):
    """A model's `areas` → the category keys it is allowed to have named, in
    CATEGORY_ORDER. Takes a list or a comma string; anything that is not one
    of the seven known keys is dropped, so the model cannot invent an area."""
    if isinstance(value, (list, tuple, set)):
        got = {str(a).strip().lower() for a in value if a}
    else:
        got = {a.lower() for a in _csv_list(value)}
    return [k for k in guest_survey.CATEGORY_ORDER if k in got]


def _row_out(r):
    """One `guest_comments` row → THE CommentDict every reader hands back.

    `is_technical`, `categories` and `areas` are the EFFECTIVE values: the
    AI's when a model has read this comment, the keyword engine's otherwise.
    One key, one meaning, everywhere — a reader never has to know which
    opinion is in force. `technical_by` and `keyword_technical` are for the
    one screen that shows what the model changed its mind about."""
    kw_tech = bool(r['is_technical'])
    ai_tech = r['ai_technical']
    by_ai = ai_tech is not None
    tech = bool(ai_tech) if by_ai else kw_tech
    if not tech:
        cats = []                      # nothing technical, nothing to file under
    elif by_ai:
        # The model promotes a comment precisely because none of the keywords
        # are in it, so `categories` is usually empty here: falling back to it
        # would print a technical comment under no area at all. OTHER
        # TECHNICAL is what the hand process this replaces called those.
        cats = _area_keys(r['ai_areas']) or _csv_list(r['categories']) or ['other_tech']
    else:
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
        'is_technical': tech,
        'keyword_technical': kw_tech,
        'technical_by': 'ai' if by_ai else 'keyword',
        'ai_note': ' '.join((r['ai_note'] or '').split()),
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
    # technical_only is kept for callers; since 3.71.0 nothing non-technical
    # is ever shown, whatever they pass.
    tech = f' AND {_TECH_SQL}'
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
    tech = f' AND {_TECH_SQL}'          # always, since 3.71.0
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
    rows = db.execute(f"""
        SELECT show_id, COUNT(*) AS total,
               COALESCE(SUM(CASE WHEN {_TECH_SQL} THEN 1 ELSE 0 END), 0) AS technical,
               COALESCE(SUM(CASE WHEN sentiment = 'negative' THEN 1 ELSE 0 END), 0) AS negative,
               COALESCE(SUM(CASE WHEN sentiment = 'positive' THEN 1 ELSE 0 END), 0) AS positive,
               COALESCE(SUM(CASE WHEN {_TECH_SQL} AND sentiment = 'negative'
                                 THEN 1 ELSE 0 END), 0) AS technical_negative
          FROM guest_comments
         WHERE show_id = ANY(%s) AND is_hidden = 0 AND {_TECH_SQL}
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
    conds = ['is_hidden = 0', _TECH_SQL]      # technical only, always (3.71.0)
    params = []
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
           WHERE COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0 AND COALESCE(s.is_tentative, 0) = 0
          UNION ALL
          SELECT s.id, s.name, s.venue, s.show_date, s.show_time
            FROM shows s
           WHERE COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0 AND COALESCE(s.is_tentative, 0) = 0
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


# ─── The AI review pass (3.63.0) ──────────────────────────────────────────────
# ai_module owns the model calls and knows nothing else about guest comments;
# these functions own every write. They COMMIT their own work on purpose: a
# review is a long run of small batches, and a batch that finished has to
# survive a later one failing or the budget running out — the weekly-summary
# rule, never throw away work already done. `notify_review_done` is the one
# exception (the caller commits it with whatever else it is writing).

def review_batch(db, limit, *, redo=False, prompt_version=0):
    """The next comments for the classifier: [{'id', 'field_label', 'text'}],
    oldest first.

    Normally the ones no model has read (`ai_at IS NULL`) plus any whose
    stored verdict came from an older prompt — a prompt change has to be
    allowed to change its mind. `redo=True` hands back everything. Hidden
    comments are read like the rest (3.72.0), so the discard that follows
    judges them instead of leaving them unread.

    A batch that is written comes back no more; a batch whose answer was
    dropped whole (unparseable, every id unknown) comes back unchanged, so
    the caller's loop must be bounded by its own budget, not by this."""
    # Hidden comments are read too (3.72.0): non-technical comments are
    # deleted after this read, so a hidden one left unread would wait for
    # ever — or, after Review again, be deleted unjudged.
    conds = ['TRUE']
    params = []
    if not redo:
        conds.append('(ai_at IS NULL OR COALESCE(ai_prompt_version, 0) < %s)')
        params.append(_int(prompt_version) or 0)
    params.append(max(1, _int(limit) or 1))
    rows = db.execute('SELECT id, field_key, comment_text FROM guest_comments '
                      f'WHERE {" AND ".join(conds)} ORDER BY id LIMIT %s',
                      tuple(params)).fetchall()
    return [{'id': r['id'],
             'field_label': guest_survey.FIELD_LABELS.get(r['field_key'],
                                                          r['field_key'] or ''),
             'text': r['comment_text'] or ''} for r in rows]


def unread_exists(db, prompt_version=0):
    """Is any comment still waiting for the classifier - the same rule as
    review_batch (never read, or read under an older prompt; hidden ones
    too)? One indexed-or-tiny EXISTS; ai_module's sweep asks it (3.74.0)."""
    return bool(db.execute(
        'SELECT EXISTS (SELECT 1 FROM guest_comments '
        'WHERE ai_at IS NULL OR COALESCE(ai_prompt_version, 0) < %s) AS x',
        (_int(prompt_version) or 0,)).fetchone()['x'])


def apply_classification(db, verdicts, model, prompt_version):
    """Store the model's reading of one batch:
    [{'id', 'technical': bool, 'areas': [key], 'note': str}].

    Writes the `ai_*` columns ONLY — `is_technical` and `categories` keep the
    keyword answer for ever, which is what makes this undoable and what makes
    "the AI has not run" the same thing as "the AI said nothing".

    Returns {'written', 'promoted', 'demoted'}, where promoted / demoted count
    the rows the model DISAGREED with the keywords about: that difference is
    the whole of what a person has to look at. An id this module did not hand
    out and an area outside `guest_survey.CATEGORY_ORDER` are dropped without
    comment — a model's answer is input, never instruction."""
    out = {'written': 0, 'promoted': 0, 'demoted': 0}
    byid = {}
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        cid = _int(v.get('id'))
        if cid is not None:
            byid[cid] = v
    if not byid:
        return out
    keyword = {r['id']: bool(r['is_technical']) for r in db.execute(
        'SELECT id, is_technical FROM guest_comments WHERE id = ANY(%s)',
        (sorted(byid),)).fetchall()}
    model = str(model or '')[:200]
    pv = _int(prompt_version) or 0
    for cid, v in sorted(byid.items()):
        if cid not in keyword:
            continue
        tech = 1 if v.get('technical') in (True, 1, '1', 'true', 'on') else 0
        # Areas are filed only against a technical verdict: the column then
        # means exactly what `_row_out` reads it as.
        areas = _csv_join(_area_keys(v.get('areas'))) if tech else ''
        note = ' '.join(str(v.get('note') or '').split())[:AI_NOTE_MAX]
        # ai_at is the DB clock, like created_at and imported_at, because the
        # page reads it back as ::timestamptz for the browser (3.3.3).
        db.execute('UPDATE guest_comments SET ai_technical = %s, ai_areas = %s, '
                   'ai_note = %s, ai_model = %s, ai_prompt_version = %s, '
                   'ai_at = CURRENT_TIMESTAMP WHERE id = %s',
                   (tech, areas, note, model, pv, cid))
        out['written'] += 1
        if tech and not keyword[cid]:
            out['promoted'] += 1
        elif not tech and keyword[cid]:
            out['demoted'] += 1
    db.commit()
    return out


def _group_candidates(vkey, day, cands):
    """The shows the model may be offered for one venue on one date.

    The same constraint `guest_survey.score_candidate()` applies, minus the
    name test — the name is the part the model is there to do. A comment whose
    venue is blank or unmapped takes every show that day, exactly as scoring
    skips a venue comparison it cannot make."""
    out = []
    for c in cands:
        if day not in (c.get('dates') or set()):
            continue
        ck = guest_survey.venue_key(c.get('venue'))
        if vkey and ck and vkey != ck:
            continue
        out.append({'id': c['id'], 'name': c['name'] or '', 'venue': c['venue'] or '',
                    'times': sorted(t for (d, t) in (c.get('times') or set()) if d == day)})
    out.sort(key=lambda x: (x['name'].lower(), x['id']))
    return out


def match_queue(db, limit):
    """What the matching phase has to ask about — the comments the
    deterministic matcher could not place, grouped by the venue and date they
    name, each with the shows that actually played there that day:

      [{'venue', 'date', 'comments':   [{'id', 'show_raw', 'show_time', 'text'}],
                         'candidates': [{'id', 'name', 'venue', 'times'}]}]

    The grouping is the safety as much as the economy: every comment in a
    group is offered the SAME ids, so one call answers all of them and
    `apply_matches` can re-derive the set it checks against. `limit` caps one
    GROUP (one call); a group with more comments than that is finished on the
    next pass. A group whose date and venue had no show is not returned —
    there is nothing to ask."""
    cap = max(1, _int(limit) or 1)
    rows = db.execute(
        'SELECT id, venue_raw, show_raw, show_date, show_time, comment_text '
        'FROM guest_comments WHERE show_id IS NULL AND is_hidden = 0 '
        "AND COALESCE(match_method, '') <> 'manual' AND show_date IS NOT NULL "
        f'AND {_TECH_SQL} '
        'ORDER BY show_date DESC, id DESC LIMIT %s', (MAX_AI_MATCH,)).fetchall()
    if not rows:
        return []
    vmap = load_venue_map(db)
    groups = {}
    for r in rows:
        keep, venue = _mapped_venue(r['venue_raw'], vmap)
        day = _as_date(r['show_date'])
        if not keep or not day:
            continue
        g = groups.setdefault((guest_survey.venue_key(venue), day),
                              {'venue': venue, 'date': day.isoformat(), 'comments': []})
        if len(g['comments']) < cap:
            g['comments'].append({'id': r['id'], 'show_raw': r['show_raw'] or '',
                                  'show_time': (r['show_time'] or '').strip(),
                                  'text': r['comment_text'] or ''})
    if not groups:
        return []
    days = [d for _, d in groups]
    cands = _candidates(db, min(days), max(days))
    out = []
    for (vkey, day), g in groups.items():
        g['candidates'] = _group_candidates(vkey, day, cands)
        if g['candidates']:
            out.append(g)
    out.sort(key=lambda g: (g['date'], g['venue']), reverse=True)
    return out


def apply_matches(db, picks, model):
    """File the comments the model placed: [{'comment_id', 'show_id' (int or
    None), 'note'}]. Returns how many were assigned.

    A pick is written ONLY when that show is one `match_queue` would offer for
    that comment — the candidate set is re-derived here from the database,
    never read back out of the answer, so nothing can reach a show that did
    not play that venue that day. `show_id: None` writes nothing at all: the
    comment simply stays in the queue, for a person or a later pass.

    The UPDATE repeats the SELECT's predicate, the way `_rematch_view` does:
    an admin assigning a comment by hand while the run is in flight has to
    beat a decision the model took before they clicked."""
    want = {}
    for p in picks or []:
        if not isinstance(p, dict):
            continue
        cid, sid = _int(p.get('comment_id')), _int(p.get('show_id'))
        if cid is not None and sid is not None:
            want[cid] = (sid, ' '.join(str(p.get('note') or '').split())[:500])
    if not want:
        return 0
    rows = db.execute(
        'SELECT id, venue_raw, show_date FROM guest_comments '
        'WHERE id = ANY(%s) AND show_id IS NULL AND is_hidden = 0 '
        "AND COALESCE(match_method, '') <> 'manual' AND show_date IS NOT NULL "
        f'AND {_TECH_SQL}', (sorted(want),)).fetchall()
    days = [d for d in (_as_date(r['show_date']) for r in rows) if d]
    if not days:
        return 0
    vmap = load_venue_map(db)
    cands = _candidates(db, min(days), max(days))
    model = str(model or '')[:200]
    assigned = 0
    for r in rows:
        keep, venue = _mapped_venue(r['venue_raw'], vmap)
        day = _as_date(r['show_date'])
        if not keep or not day:
            continue
        sid, note = want[r['id']]
        if sid not in {c['id'] for c in _group_candidates(
                guest_survey.venue_key(venue), day, cands)}:
            continue
        wrote = db.execute(
            "UPDATE guest_comments SET show_id = %s, match_method = 'ai', "
            "match_note = %s, ai_model = COALESCE(NULLIF(%s, ''), ai_model) "
            "WHERE id = %s AND show_id IS NULL "
            f"AND COALESCE(match_method, '') <> 'manual' AND {_TECH_SQL} RETURNING id",
            (sid, note or 'matched by AI', model, r['id'])).fetchall()
        if wrote:
            assigned += 1
    db.commit()
    return assigned


def review_stats(db):
    """What the AI has done so far, in counts: {'reviewed', 'promoted',
    'demoted', 'ai_matched', 'pending_review', 'pending_match', 'model',
    'last_at'}.

    Counts only — this is what the settings page and the bell notification
    are allowed to say about a body of text nobody but an admin may read.
    Hidden comments are left out of all of it, so 'reviewed' + 'pending_review'
    is the live total and the page's arithmetic works."""
    r = db.execute(f"""
        SELECT COALESCE(SUM(CASE WHEN ai_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS reviewed,
               COALESCE(SUM(CASE WHEN ai_technical = 1 AND COALESCE(is_technical, 0) = 0
                                 THEN 1 ELSE 0 END), 0) AS promoted,
               COALESCE(SUM(CASE WHEN ai_technical = 0 AND COALESCE(is_technical, 0) = 1
                                 THEN 1 ELSE 0 END), 0) AS demoted,
               COALESCE(SUM(CASE WHEN match_method = 'ai' AND show_id IS NOT NULL
                                 THEN 1 ELSE 0 END), 0) AS ai_matched,
               COALESCE(SUM(CASE WHEN ai_at IS NULL THEN 1 ELSE 0 END), 0) AS pending_review,
               COALESCE(SUM(CASE WHEN show_id IS NULL AND show_date IS NOT NULL
                                 AND COALESCE(match_method, '') <> 'manual'
                                 AND {_TECH_SQL}
                                 THEN 1 ELSE 0 END), 0) AS pending_match,
               MAX(ai_at)::timestamptz AS last_at
          FROM guest_comments WHERE is_hidden = 0""").fetchone()
    disc = db.execute('SELECT COUNT(*) AS n FROM guest_comment_discards').fetchone()
    m = db.execute("SELECT ai_model FROM guest_comments WHERE COALESCE(ai_model, '') <> '' "
                   'ORDER BY ai_at DESC NULLS LAST, id DESC LIMIT 1').fetchone()
    return {'reviewed': int(r['reviewed']), 'promoted': int(r['promoted']),
            'demoted': int(r['demoted']), 'ai_matched': int(r['ai_matched']),
            'pending_review': int(r['pending_review']),
            'pending_match': int(r['pending_match']),
            'discarded': int(disc['n']),
            'model': (m['ai_model'] if m else '') or '',
            'last_at': _iso(r['last_at']) or ''}


def ai_changes(db, limit):
    """What the model actually changed, newest first: the comments it
    disagreed with the keyword filter about and the ones it placed on a show,
    as CommentDicts with two extra keys — `change` ('promoted' | 'demoted' |
    'matched') and `show_name`.

    This is the list behind "What the AI changed", and the only screen in the
    app that shows both opinions at once; everywhere else `is_technical` is
    simply the answer."""
    rows = db.execute(
        f'SELECT {_COLS} FROM guest_comments WHERE is_hidden = 0 AND {_TECH_SQL} '
        'AND ((ai_technical IS NOT NULL AND ai_technical <> COALESCE(is_technical, 0)) '
        "     OR (match_method = 'ai' AND show_id IS NOT NULL)) "
        'ORDER BY ai_at DESC NULLS LAST, id DESC LIMIT %s',
        (max(1, _int(limit) or 1),)).fetchall()
    sids = sorted({r['show_id'] for r in rows if r['show_id']})
    names = {r['id']: r['name'] or '' for r in db.execute(
        'SELECT id, name FROM shows WHERE id = ANY(%s)', (sids,)).fetchall()} if sids else {}
    out = []
    for r in rows:
        c = _row_out(r)
        kw, ai = bool(r['is_technical']), r['ai_technical']
        # A row can be both promoted and placed. The change of opinion is the
        # one a person has to judge, so it wins the label.
        c['change'] = ('promoted' if (ai == 1 and not kw)
                       else 'demoted' if (ai == 0 and kw) else 'matched')
        c['show_name'] = names.get(r['show_id'], '')
        out.append(c)
    return out


def _clear_ai_verdicts(db, ids=None):
    """Forget the model's CLASSIFICATION — the six ai_* columns — and leave
    the shows it matched alone. Caller commits.

    This is what "Review again" does before it queues: a re-read is about the
    verdicts, and a comment the model already placed on a show is right or
    wrong about that independently of them (and is re-offered anyway if it is
    still unmatched). `clear_ai` is the full undo."""
    where, params = '', []
    if ids is not None:
        where, params = ' AND id = ANY(%s)', [ids]
    return len(db.execute(
        'UPDATE guest_comments SET ai_technical = NULL, ai_areas = NULL, ai_note = NULL, '
        'ai_model = NULL, ai_prompt_version = NULL, ai_at = NULL '
        "WHERE (ai_at IS NOT NULL OR ai_technical IS NOT NULL "
        f"OR COALESCE(ai_model, '') <> ''){where} RETURNING id",
        tuple(params)).fetchall())


def clear_ai(db, comment_ids=None):
    """Undo the AI — for some comments, or for all of them (ids=None).

    The verdict goes back to NULL, so every reader falls straight back to the
    keyword answer, and the comments the model placed go back to unmatched
    with `match_method` cleared, so the ordinary Re-match may reconsider them.
    A comment a PERSON assigned is never touched: its match_method is
    'manual', not 'ai'. Nothing is lost, because nothing was overwritten.
    Returns {'cleared', 'unmatched'}."""
    ids = None
    if comment_ids is not None:
        ids = sorted({i for i in (_int(x) for x in comment_ids) if i is not None})
        if not ids:
            return {'cleared': 0, 'unmatched': 0}
    where, params = '', []
    if ids is not None:
        where, params = ' AND id = ANY(%s)', [ids]
    # match_method back to '' (not 'none'), so the ordinary Re-match pass and
    # the next AI pass both pick the comment up again; the note says why it is
    # back in the unmatched list, where the page prints it.
    unmatched = len(db.execute(
        "UPDATE guest_comments SET show_id = NULL, match_method = '', "
        "match_note = 'AI match undone' "
        f"WHERE match_method = 'ai'{where} RETURNING id", tuple(params)).fetchall())
    cleared = _clear_ai_verdicts(db, ids)
    # The keyword verdict is back in force: a comment it calls technical goes
    # back on its show, one it does not comes off (3.70.0).
    refile(db)
    db.commit()
    return {'cleared': cleared, 'unmatched': unmatched}


def notify_review_done(db, user_id, stats):
    """Tell whoever started the review that it has finished. Counts only —
    never a word a guest wrote. Coalesced on one key, so next week's run
    refreshes the notice instead of stacking a second one. Caller commits."""
    if not user_id:
        return
    s = stats or {}

    def n(k):
        return _int(s.get(k)) or 0

    bits = ['%d comment%s read' % (n('classified'), '' if n('classified') == 1 else 's')]
    if n('promoted'):
        bits.append('%d now technical' % n('promoted'))
    if n('demoted'):
        bits.append('%d no longer technical' % n('demoted'))
    if n('matched'):
        bits.append('%d matched to a show' % n('matched'))
    if n('discarded'):
        bits.append('%d non-technical discarded' % n('discarded'))
    _d['notify_users'](
        db, [user_id],
        title=('Guest comments: the AI review stopped early' if s.get('partial')
               else 'Guest comments: the AI review finished'),
        body='; '.join(bits) + '.', link_url='/settings/guest-comments',
        kind='system', coalesce_key='guest_review')


def _ai_module():
    """ai_module, imported late. The two modules know each other only through
    this and `GUEST_REVIEW`: ai_module imports THIS module inside its job the
    same way, so neither sits on the other's import path and app.py stays off
    both."""
    import ai_module
    return ai_module


def _ai_enabled():
    """True when Settings → AI is on. Never raises: the Guest Comments page
    must draw whatever the AI side is doing."""
    try:
        return bool(_ai_module().enabled())
    except Exception:
        return False


def _live_review_job(db):
    """The review job a person is waiting on: the newest queued or running one
    for THIS instance's test_mode (a test server never shows production's).

    Read straight from `ai_jobs`, because the job outlives the page — that is
    the whole point of doing the work in the queue, and an admin who closed
    the tab and came back has to find the progress bar still there."""
    return db.execute(
        'SELECT id, status, stage, progress_done, progress_total FROM ai_jobs '
        "WHERE kind = %s AND test_mode = %s AND status IN ('queued', 'running') "
        'ORDER BY id DESC LIMIT 1',
        (GUEST_REVIEW, 1 if _d.get('test_mode') else 0)).fetchone()


def _job_json(r):
    return {'id': r['id'], 'status': r['status'] or '', 'stage': r['stage'] or '',
            'done': int(r['progress_done'] or 0), 'total': int(r['progress_total'] or 0)}


# ─── Reading an export ────────────────────────────────────────────────────────

def _read_upload():
    """The uploaded export as bytes: (data, filename, error). `error` is a
    plain sentence for the admin — never an exception string."""
    f = request.files.get('file')
    name = ' '.join(str((f.filename if f else '') or '').replace('\\', '/').split('/')[-1].split())
    if f is None or not name:
        return None, '', 'Select the CSV export to read.'
    name = name[:200]
    if not name.lower().endswith(UPLOAD_EXTENSIONS):
        return None, name, ('Upload the export file from Qualtrics '
                            '(.csv or .txt).')
    raw = f.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        return None, name, ('That file is larger than %d MB.'
                            % (MAX_UPLOAD_BYTES // (1024 * 1024)))
    if not raw:
        return None, name, 'That file is empty.'
    return raw, name, None


def _keys_in(db, table, response_ids):
    """The (response_id, field_key) pairs of `response_ids` present in
    `table` (guest_comments or guest_comment_discards), probed in chunks."""
    assert table in ('guest_comments', 'guest_comment_discards')
    out = set()
    ids = sorted({r for r in response_ids if r})
    for i in range(0, len(ids), _EXISTS_CHUNK):
        for r in db.execute(f'SELECT response_id, field_key FROM {table} '
                            'WHERE response_id = ANY(%s)',
                            (ids[i:i + _EXISTS_CHUNK],)).fetchall():
            out.add((r['response_id'], r['field_key']))
    return out


def _existing_keys(db, response_ids):
    """The (response_id, field_key) pairs already stored, so the preview can
    say how much of the file is last week's overlap. Probed in chunks: a
    weekly export is small, but the parser allows 50 000 responses."""
    return _keys_in(db, 'guest_comments', response_ids)


def _prepare(db, parsed):
    """The parsed file turned into rows ready to insert, with the counts the
    preview and the import both report. Writes nothing.

    'new' / 'duplicate' here are what the file looks like against the data as
    it is now; the import's own `ON CONFLICT` is the authority and reports
    its real numbers. 'technical' counts the NEW rows; 'matched' / 'unmatched'
    the new TECHNICAL ones (nothing else is placed on a show, 3.70.0) — a
    duplicate changes nothing, by design."""
    vmap = load_venue_map(db)
    counts = {'found': len(parsed['comments']), 'ignored': 0, 'new': 0,
              'duplicate': 0, 'technical': 0, 'matched': 0, 'unmatched': 0,
              'discarded': 0}
    # 3.71.0: with no AI to read them, a comment the keywords call
    # non-technical is discarded here and never stored; an answer discarded
    # before (by the AI or so) is skipped either way.
    hold_for_ai = _ai_will_review()
    kept = []
    for c in parsed['comments']:
        keep, venue = _mapped_venue(c['venue_raw'], vmap)
        if not keep:
            counts['ignored'] += 1
            continue
        kept.append((c, venue))
    existing = _existing_keys(db, [c['response_id'] for c, _ in kept])
    discarded = _discarded_keys(db, [c['response_id'] for c, _ in kept])
    cands = _candidates(db, parsed['date_from'], parsed['date_to'])
    rows, sample = [], []
    for c, venue in kept:
        key = (c['response_id'], c['field_key'])
        if key in discarded or (not c['is_technical'] and not hold_for_ai
                                and key not in existing):
            counts['discarded'] += 1
            rows.append({'c': c, 'discard': True})
            continue
        if c['is_technical']:
            show_id, method, note = guest_survey.choose_show(dict(c, venue_raw=venue), cands)
        else:
            show_id, method, note = None, 'none', _NOT_TECH_NOTE
        is_new = (c['response_id'], c['field_key']) not in existing
        if is_new:
            counts['new'] += 1
            if c['is_technical']:
                counts['technical'] += 1
                counts['matched' if show_id else 'unmatched'] += 1
        else:
            counts['duplicate'] += 1
        rows.append({'c': c, 'show_id': show_id, 'method': method, 'note': note[:500]})
        if len(sample) < PREVIEW_SAMPLE and c['is_technical']:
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

def _read_and_parse():
    """The uploaded CSV, parsed: (parsed, filename, None), or (None, None,
    400 response) when there is no readable file or nothing parses."""
    raw, filename, err = _read_upload()
    if err:
        return None, None, (jsonify({'success': False, 'error': err}), 400)
    parsed = guest_survey.parse_csv(raw)
    if not parsed['ok']:
        return None, None, (jsonify({'success': False, 'problems': parsed['problems'],
                                     'error': (parsed['problems'] or
                                               ['The system cannot read data from that file.'])[0]}), 400)
    return parsed, filename, None


def _preview_view():
    """"Check file": parse the upload, say what it holds and what would be
    stored. Writes nothing — not even an import row."""
    parsed, filename, err = _read_and_parse()
    if err:
        return err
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


def _queue_review():
    """Hand the comments just imported to the AI queue: (job id, the reason
    there is none).

    Runs on its OWN connection, AFTER the import has committed. Two reasons,
    both learned the hard way: an exception inside the import's transaction
    would roll the whole import back (PostgreSQL aborts the transaction on
    error), and an import that is stored must stay stored whatever the AI
    side is doing. So everything here is caught and reported as one line on
    the page. Privacy: the log gets the exception TYPE, never its text."""
    if not enabled():
        return None, 'Guest Survey Comments is off.'
    try:
        ai = _ai_module()
        if not ai.enabled():
            return None, 'AI is off. The system does not read the comments again.'
        db = _d['get_db']()
        try:
            jid = ai.enqueue_guest_review(db, session.get('user_id'))
            db.commit()
        finally:
            db.close()
        ai.kick()
        return jid, ''
    except Exception as e:
        _d['syslog_logger'].warning(f'GUEST_COMMENT_AI_QUEUE_FAILED err={type(e).__name__}')
        return None, 'The system cannot put the AI review in the queue.'


def _import_view():
    """Store the upload. The file itself is never kept — only the comments and
    one `guest_survey_imports` row of counts.

    The AI review is queued after the commit and the answer carries its job
    id, so the page can show progress — and the admin can close the tab,
    which is the point of doing it in the queue at all."""
    refused = _readonly_refusal()
    if refused:
        return refused
    parsed, filename, err = _read_and_parse()
    if err:
        return err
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
            if row.get('discard'):
                # Never stored as a comment; remembered so the next
                # overlapping week skips it too.
                # 3.73.0: with a copy for the kept / discarded CSV. An answer
                # discarded before keeps its first record (DO NOTHING).
                db.execute('INSERT INTO guest_comment_discards (response_id, field_key, comment_text, '
                           'venue_raw, show_raw, show_date, show_time, sentiment, keyword_technical, '
                           'discarded_by, import_id) '
                           "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'keywords', %s) ON CONFLICT DO NOTHING",
                           (c['response_id'], c['field_key'], c['text'], c['venue_raw'], c['show_raw'],
                            c['show_date'], c['show_time'], c['sentiment'],
                            1 if c['is_technical'] else 0, iid))
                continue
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
                                f'matched={matched} ignored={prep["counts"]["ignored"]} '
                                f'discarded={prep["counts"]["discarded"]}'))
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(
        f"GUEST_SURVEY_IMPORT id={iid} rows={parsed['rows_read']} new={new} "
        f'dup={dup} technical={technical} matched={matched} '
        f'ignored={prep["counts"]["ignored"]} by={session.get("username")}')
    ai_job_id, ai_reason = _queue_review()
    return jsonify({'success': True, 'import_id': iid, 'filename': filename,
                    'ai_queued': ai_job_id is not None,
                    'ai_job_id': ai_job_id, 'ai_reason': ai_reason,
                    'rows_read': parsed['rows_read'],
                    'date_from': _iso(parsed['date_from']),
                    'date_to': _iso(parsed['date_to']),
                    'problems': parsed['problems'],
                    'counts': {'found': prep['counts']['found'],
                               'ignored': prep['counts']['ignored'],
                               'new': new, 'duplicate': dup,
                               'technical': technical, 'matched': matched,
                               'unmatched': technical - matched,
                               'discarded': prep['counts']['discarded']}})


def _import_delete_view(iid):
    """Undo a wrong file: drop the comments it brought in that nobody has
    assigned by hand, then the import row itself. A hand-assigned comment is
    KEPT — the response is real, only the run was wrong — and the answer says
    how many stayed. With {everything: true} (3.69.0) the hand-assigned and
    hidden ones go too: a clean slate."""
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
        everything = _body().get('everything') is True
        keep = '' if everything else "AND COALESCE(match_method, '') <> 'manual' AND is_hidden = 0 "
        deleted = len(db.execute(
            f"DELETE FROM guest_comments WHERE import_id = %s {keep}"
            "RETURNING id", (iid,)).fetchall())
        kept = db.execute('SELECT COUNT(*) AS n FROM guest_comments WHERE import_id = %s',
                          (iid,)).fetchone()['n']
        # The remaining comments' import_id goes NULL (ON DELETE SET NULL):
        # they keep their text and their show, they just lose the run.
        db.execute('DELETE FROM guest_survey_imports WHERE id = %s', (iid,))
        _d['log_audit'](db, 'GUEST_SURVEY_IMPORT_DELETE', 'guest_survey_import', iid,
                        detail=f'deleted={deleted} kept={kept} everything={int(everything)}')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f'GUEST_SURVEY_IMPORT_DELETE id={iid} deleted={deleted} '
                             f"kept={kept} by={session.get('username')}")
    return jsonify({'success': True, 'deleted': deleted, 'kept': kept})


# ─── Routes: browse & delete (3.69.0) ─────────────────────────────────────────

_HOW = {
    # how a comment got where it is — match_method as written by the importer
    # ('auto' / 'none' / ''), the AI pass ('ai') and a person ('manual').
    'auto': "show_id IS NOT NULL AND COALESCE(match_method, '') NOT IN ('manual', 'ai')",
    'ai': "show_id IS NOT NULL AND match_method = 'ai'",
    'manual': "match_method = 'manual'",
    'on_show': 'show_id IS NOT NULL',
    'unmatched': 'show_id IS NULL',
}


def _like(q):
    """`q` as a LIKE pattern matching it anywhere, its own % _ \\ escaped."""
    return '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


def _browse_where(src):
    """(sql, params, error) for the Browse filters in `src` (request.args or a
    JSON body — any mapping). Every key is optional; an empty value is no
    filter. Column names are qualified `gc.` (the list joins shows)."""
    conds, params = [], []
    g = lambda k: str(src.get(k) if src.get(k) is not None else '').strip()
    q = g('q')
    if len(q) > MAX_Q:
        return None, None, f'Search for a maximum of {MAX_Q} characters.'
    if '\x00' in q:
        return None, None, 'Bad search.'
    if q:
        conds.append("(gc.comment_text ILIKE %s ESCAPE '\\' OR gc.show_raw ILIKE %s ESCAPE '\\' "
                     "OR gc.venue_raw ILIKE %s ESCAPE '\\' OR s.name ILIKE %s ESCAPE '\\')")
        params += [_like(q)] * 4
    if g('show_id'):
        sid = _int(g('show_id'))
        if sid is None:
            return None, None, 'Bad show.'
        conds.append('gc.show_id = %s')
        params.append(sid)
    for key, op in (('d_from', '>='), ('d_to', '<=')):
        if g(key):
            d = _as_date(g(key))
            if d is None:
                return None, None, 'Dates are YYYY-MM-DD.'
            conds.append(f'gc.show_date {op} %s')
            params.append(d)
    how = g('how')
    if how:
        if how not in _HOW:
            return None, None, 'Bad filter.'
        conds.append(_HOW[how].replace('show_id', 'gc.show_id').replace('match_method', 'gc.match_method'))
    # Technical only, always (3.71.0): a non-technical comment is either
    # discarded already or waiting, out of sight, for the AI. The old
    # `technical` filter is accepted and ignored ('0' simply finds nothing).
    conds.append(_GC_TECH_SQL)
    if g('technical') == '0':
        conds.append('FALSE')
    elif g('technical') not in ('', '1'):
        return None, None, 'Bad filter.'
    hid = g('hidden')
    if hid in ('1', '0'):
        conds.append('gc.is_hidden = %s')
        params.append(int(hid))
    elif hid:
        return None, None, 'Bad filter.'
    imp = g('import_id')
    if imp == 'none':
        conds.append('gc.import_id IS NULL')
    elif imp:
        iid = _int(imp)
        if iid is None:
            return None, None, 'Bad import.'
        conds.append('gc.import_id = %s')
        params.append(iid)
    return (' AND '.join(conds) or 'TRUE'), params, None


_BROWSE_FROM = 'FROM guest_comments gc LEFT JOIN shows s ON s.id = gc.show_id'
_GC_TECH_SQL = _TECH_SQL.replace('ai_technical', 'gc.ai_technical').replace('is_technical', 'gc.is_technical')
_GC_COLS = ', '.join('gc.' + c.strip() for c in _COLS.split(','))
# The EXACT set a filter matches, as one value: Browse hands it out, and
# delete-matching deletes only when the same filters still give the same set
# — a count alone could not tell two equal-sized sets apart.
_SET_SIG = "md5(COALESCE(string_agg(gc.id::text, ',' ORDER BY gc.id), ''))"


def _browse_view():
    """One page of Browse & delete: the comments matching the filters, newest
    show date first, with their show's name, and the total that matches."""
    where, params, err = _browse_where(request.args)
    if err:
        return jsonify({'success': False, 'error': err}), 400
    offset = _int(request.args.get('offset')) or 0
    if not 0 <= offset <= MAX_BROWSE_OFFSET:
        return jsonify({'success': False, 'error': 'Bad page.'}), 400
    cols = _GC_COLS
    db = _d['get_db']()
    try:
        head = db.execute(f'SELECT COUNT(*) AS n, {_SET_SIG} AS sig {_BROWSE_FROM} WHERE {where}',
                          tuple(params)).fetchone()
        total = head['n']
        rows = db.execute(
            f'SELECT {cols}, gc.import_id, s.name AS show_name, s.status AS show_status '
            f'{_BROWSE_FROM} WHERE {where} '
            f'ORDER BY gc.show_date DESC NULLS LAST, gc.id DESC LIMIT %s OFFSET %s',
            tuple(params) + (BROWSE_PAGE, offset)).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        c = _comment_json(_row_out(r))
        c['import_id'] = r['import_id']
        c['show_name'] = r['show_name'] or ''
        c['show_archived'] = (r['show_status'] or '') == 'archived'
        out.append(c)
    return jsonify({'success': True, 'total': int(total), 'offset': offset,
                    'page': BROWSE_PAGE, 'comments': out, 'sig': head['sig']})


def _browse_shows_view():
    """"By show": every show that has guest comments filed under it, with how
    they got there, newest first — plus the counts for comments with no show
    and for leftovers whose import is gone."""
    db = _d['get_db']()
    try:
        rows = db.execute(f"""
            SELECT gc.show_id, s.name, s.status, MIN(gc.show_date) AS first_date,
                   MAX(gc.show_date) AS last_date, COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN {_GC_TECH_SQL}
                                     THEN 1 ELSE 0 END), 0) AS technical,
                   COALESCE(SUM(CASE WHEN gc.is_hidden = 1 THEN 1 ELSE 0 END), 0) AS hidden,
                   COALESCE(SUM(CASE WHEN gc.match_method = 'manual' THEN 1 ELSE 0 END), 0) AS manual,
                   COALESCE(SUM(CASE WHEN gc.match_method = 'ai' THEN 1 ELSE 0 END), 0) AS ai
              FROM guest_comments gc JOIN shows s ON s.id = gc.show_id
             WHERE {_GC_TECH_SQL}
             GROUP BY gc.show_id, s.name, s.status
             ORDER BY MAX(gc.show_date) DESC NULLS LAST, gc.show_id DESC
             LIMIT %s""", (MAX_SHOW_SUMMARY,)).fetchall()
        other = db.execute(f"""
            SELECT COALESCE(SUM(CASE WHEN show_id IS NULL THEN 1 ELSE 0 END), 0) AS unmatched,
                   COALESCE(SUM(CASE WHEN import_id IS NULL THEN 1 ELSE 0 END), 0) AS leftover,
                   COUNT(*) AS total
              FROM guest_comments WHERE {_TECH_SQL}""").fetchone()
        imports = db.execute('SELECT id, filename, imported_at::timestamptz AS at '
                             'FROM guest_survey_imports ORDER BY id DESC LIMIT %s',
                             (MAX_HISTORY,)).fetchall()
    finally:
        db.close()
    return jsonify({'success': True, 'shows': [{
        'show_id': r['show_id'], 'name': r['name'] or '', 'archived': (r['status'] or '') == 'archived',
        'first_date': _iso(_as_date(r['first_date'])) or '', 'last_date': _iso(_as_date(r['last_date'])) or '',
        'total': int(r['total']), 'technical': int(r['technical']), 'hidden': int(r['hidden']),
        'manual': int(r['manual']), 'ai': int(r['ai']),
        'auto': int(r['total']) - int(r['manual']) - int(r['ai'])} for r in rows],
        'shows_capped': len(rows) >= MAX_SHOW_SUMMARY,
        'unmatched': int(other['unmatched']), 'leftover': int(other['leftover']),
        'total': int(other['total']),
        'imports': [{'id': r['id'], 'filename': r['filename'] or '', 'imported_at': _iso(r['at'])}
                    for r in imports]})


def _filter_keys(src):
    """Which filters were set — the NAMES only, for the audit line (a search
    word could be a guest's words; it never goes to the log)."""
    return ','.join(k for k in ('q', 'show_id', 'd_from', 'd_to', 'how', 'technical',
                                'hidden', 'import_id') if str(src.get(k) or '').strip()) or 'none'


# ─── Route: the kept / discarded CSV (3.73.0) ───────────────────────────────────
# What an AI review decided, as a spreadsheet. KEPT = a stored comment (every
# stored comment is technical since 3.71.0, or waiting for the AI); DISCARDED
# = a `guest_comment_discards` row, which since 3.73.0 carries a copy of the
# comment and its verdicts (older discards have only the key and are left
# out). Scope `ai`: 'last_run' = everything the newest guest review that
# actually wrote a verdict read — its window starts at the job's created_at
# (a re-queued attempt rewrites started_at; created_at survives) and only one
# guest review is ever live, so nothing else writes ai_at inside it;
# 'reviewed' = everything any model has read; '' = everything stored and
# discarded. `result` = kept | discarded. The Browse filters narrow the KEPT
# side only (discards are on no show). Audit / syslog: counts + filter NAMES.

_EXPORT_COLS = (
    'Result', 'Decided by', 'Keyword filter said', 'AI said', 'AI changed it', 'Areas',
    'AI reason', 'AI model', 'AI read it', 'Show date', 'Show time', 'Survey venue',
    'Survey show', 'Show it is on', 'How it got there', 'Question', 'Sentiment', 'Hidden',
    'Import', 'Comment')


def _csv_cell(v):
    """One CSV cell as text — never a formula: a value starting with
    = + - @ (or a tab / CR) gets a leading ' so a spreadsheet shows it."""
    v = '' if v is None else str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@', '\t', '\r') else v


def _last_run_window(db):
    """(from, to) of the newest guest review on THIS instance's side that
    wrote at least one verdict (kept or discarded), or None."""
    tm = 1 if _d.get('test_mode') else 0
    r = db.execute(
        """SELECT j.created_at AS a, COALESCE(j.finished_at, NOW()) AS b FROM ai_jobs j
            WHERE j.kind = %s AND j.test_mode = %s AND j.started_at IS NOT NULL
              AND (EXISTS (SELECT 1 FROM guest_comments g
                            WHERE g.ai_at BETWEEN j.created_at AND COALESCE(j.finished_at, NOW()))
                   OR EXISTS (SELECT 1 FROM guest_comment_discards x
                               WHERE x.ai_at BETWEEN j.created_at AND COALESCE(j.finished_at, NOW())))
            ORDER BY j.created_at DESC, j.id DESC LIMIT 1""", (GUEST_REVIEW, tm)).fetchone()
    return (r['a'], r['b']) if r else None


def _export_view():
    where, params, err = _browse_where(request.args)
    if err:
        return jsonify({'success': False, 'error': err}), 400
    scope = (request.args.get('ai') or '').strip()
    result = (request.args.get('result') or '').strip()
    if scope not in ('', 'reviewed', 'last_run') or result not in ('', 'kept', 'discarded'):
        return jsonify({'success': False, 'error': 'Bad filter.'}), 400
    # Discards are on no show: a show / how / hidden / import filter leaves
    # them out; dates and the search apply to them like to the kept ones.
    a = request.args
    narrowed = any(str(a.get(k) or '').strip() for k in ('show_id', 'how', 'hidden', 'import_id'))
    kconds, kargs = [where], list(params)
    dconds, dargs = ["COALESCE(x.comment_text, '') <> ''"], []
    for key, op in (('d_from', '>='), ('d_to', '<=')):
        if str(a.get(key) or '').strip():
            dconds.append(f'x.show_date {op} %s')
            dargs.append(_as_date(a.get(key)))       # _browse_where already refused a bad date
    q = str(a.get('q') or '').strip()
    if q:
        dconds.append("(x.comment_text ILIKE %s ESCAPE '\\' OR x.show_raw ILIKE %s ESCAPE '\\' "
                      "OR x.venue_raw ILIKE %s ESCAPE '\\')")
        dargs += [_like(q)] * 3
    db = _d['get_db']()
    try:
        if scope == 'reviewed':
            kconds.append('gc.ai_technical IS NOT NULL')
            dconds.append('x.ai_technical IS NOT NULL')
        elif scope == 'last_run':
            win = _last_run_window(db)
            if not win:
                return jsonify({'success': False,
                                'error': 'No AI review has recorded a verdict yet.'}), 404
            kconds.append('gc.ai_technical IS NOT NULL AND gc.ai_at BETWEEN %s AND %s')
            kargs += [win[0], win[1]]
            dconds.append('x.ai_technical IS NOT NULL AND x.ai_at BETWEEN %s AND %s')
            dargs += [win[0], win[1]]
        cols = _GC_COLS
        kept = [] if result == 'discarded' else db.execute(
            f'SELECT {cols}, gc.import_id, gc.ai_model, gc.ai_at, gi.filename AS import_file, '
            f's.name AS show_name {_BROWSE_FROM} '
            f'LEFT JOIN guest_survey_imports gi ON gi.id = gc.import_id '
            f"WHERE {' AND '.join(kconds)} ORDER BY gc.show_date NULLS LAST, gc.id LIMIT %s",
            tuple(kargs) + (MAX_EXPORT + 1,)).fetchall()
        gone = [] if (result == 'kept' or narrowed) else db.execute(
            f"""SELECT x.*, gi.filename AS import_file FROM guest_comment_discards x
                  LEFT JOIN guest_survey_imports gi ON gi.id = x.import_id
                 WHERE {' AND '.join(dconds)}
                 ORDER BY x.show_date NULLS LAST, x.response_id, x.field_key LIMIT %s""",
            tuple(dargs) + (MAX_EXPORT + 1,)).fetchall()
        if len(kept) + len(gone) > MAX_EXPORT:
            return jsonify({'success': False, 'error': f'More than {MAX_EXPORT} comments match. '
                                                       'Make the dates or filters more specific.'}), 400
        _d['log_audit'](db, 'GUEST_COMMENT_EXPORT', 'guest_comment', None,
                        detail=f'kept={len(kept)} discarded={len(gone)} ai={scope or "any"} '
                               f'result={result or "any"} filters={_filter_keys(request.args)}')
        db.commit()
    finally:
        db.close()
    verdict = lambda v: 'Not read' if v is None else ('Technical' if v else 'Not technical')
    stamp = lambda v: _as_dt(v).strftime('%Y-%m-%d %H:%M') if _as_dt(v) else ''
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(_EXPORT_COLS)
    for r in kept:
        c = _row_out(r)
        ai = r['ai_technical']
        how = ('Not on a show' if not c['show_id'] else
               {'manual': 'Set by hand', 'ai': 'Placed by the AI'}.get(c['match_method'], 'Matched automatically'))
        w.writerow([_csv_cell(x) for x in (
            'Kept', 'AI' if ai is not None else 'Keyword filter', verdict(c['keyword_technical']),
            verdict(ai), ('Yes' if bool(ai) != c['keyword_technical'] else 'No') if ai is not None else '',
            ', '.join(c['areas']), c['ai_note'], r['ai_model'] or '', stamp(r['ai_at']),
            c['date'], c['show_time'], c['venue'], c['show'], r['show_name'] or '', how,
            c['field_label'], c['sentiment'], 'Yes' if c['is_hidden'] else 'No',
            r['import_file'] or '', c['text'])])
    for r in gone:
        ai, kw = r['ai_technical'], r['keyword_technical']
        d = _as_date(r['show_date'])
        w.writerow([_csv_cell(x) for x in (
            'Discarded', 'AI' if (r['discarded_by'] == 'ai' or ai is not None) else 'Keyword filter',
            verdict(kw), verdict(ai),
            ('Yes' if (kw is not None and bool(ai) != bool(kw)) else 'No') if ai is not None else '',
            '', ' '.join((r['ai_note'] or '').split()), r['ai_model'] or '', stamp(r['ai_at']),
            d.isoformat() if d else '', (r['show_time'] or '').strip(), r['venue_raw'] or '',
            r['show_raw'] or '', '', 'Discarded — on no show',
            guest_survey.FIELD_LABELS.get(r['field_key'], r['field_key'] or ''),
            r['sentiment'] or '', '', r['import_file'] or '', r['comment_text'] or '')])
    _d['syslog_logger'].info(f"GUEST_COMMENT_EXPORT kept={len(kept)} discarded={len(gone)} "
                             f"ai={scope or 'any'} result={result or 'any'} by={session.get('username')}")
    name = ('guest-comments-' + {'last_run': 'last-ai-run', 'reviewed': 'ai-reviewed'}.get(scope, 'all')
            + (('-' + result) if result else '') + '-' + date.today().isoformat() + '.csv')
    return Response('﻿' + buf.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{name}"',
                             'Cache-Control': 'no-store'})


def _ids_from(data):
    """{ids: [...]} of a hide / delete / AI-clear call → (sorted unique ids,
    None), or (None, 400 response)."""
    which = (jsonify({'success': False, 'error': 'Which comments?'}), 400)
    raw = data.get('ids')
    if not isinstance(raw, list) or not raw:
        return None, which
    if len(raw) > MAX_IDS:
        return None, (jsonify({'success': False,
                               'error': f'A maximum of {MAX_IDS} comments at one time.'}), 400)
    ids = sorted({i for i in (_int(x) for x in raw) if i is not None})
    if not ids:
        return None, which
    return ids, None


def _delete_view():
    """Delete comments for good: {ids: [...]} (≤ MAX_IDS). Unlike Hide there
    is no way back — the next import of the same week would bring an
    automatically matched one back as new, which is the point for a clean
    slate."""
    refused = _readonly_refusal()
    if refused:
        return refused
    ids, err = _ids_from(_body())
    if err:
        return err
    db = _d['get_db']()
    try:
        n = len(db.execute('DELETE FROM guest_comments WHERE id = ANY(%s) RETURNING id',
                           (ids,)).fetchall())
        if n:
            _d['log_audit'](db, 'GUEST_COMMENT_DELETE', 'guest_comment', None,
                            detail=f'count={n} by=selection')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f"GUEST_COMMENT_DELETE count={n} by_selection=1 by={session.get('username')}")
    return jsonify({'success': True, 'deleted': n})


def _delete_matching_view():
    """Delete EVERY comment matching the Browse filters in the body. The body
    carries `expected` — the count the person was shown — and the delete
    happens only if the same filters still match exactly that many rows
    (409 with the new count otherwise), so an import landing in between can
    never widen what goes."""
    refused = _readonly_refusal()
    if refused:
        return refused
    body = _body()
    where, params, err = _browse_where(body)
    if err:
        return jsonify({'success': False, 'error': err}), 400
    expected = _int(body.get('expected'))
    if expected is None or expected < 1:
        return jsonify({'success': False, 'error': 'There is nothing to delete.'}), 400
    sig = body.get('sig')
    if not isinstance(sig, str) or len(sig) != 32:
        return jsonify({'success': False, 'error': 'Load the list again before you delete.'}), 400
    db = _d['get_db']()
    try:
        ids = sorted(r['id'] for r in db.execute(
            f'SELECT gc.id {_BROWSE_FROM} WHERE {where} FOR UPDATE OF gc',
            tuple(params)).fetchall())
        now = hashlib.md5(','.join(str(i) for i in ids).encode('ascii')).hexdigest()
        if len(ids) != expected or now != sig:
            db.rollback()
            return jsonify({'success': False, 'count': len(ids),
                            'error': f'Those filters now match {len(ids)} comment'
                                     f"{'' if len(ids) == 1 else 's'}"
                                     + (f', not {expected}' if len(ids) != expected else
                                        ', but they are not the comments on your screen')
                                     + '. Examine the list again before you delete.'}), 409
        n = len(db.execute('DELETE FROM guest_comments WHERE id = ANY(%s) RETURNING id',
                           (ids,)).fetchall())
        _d['log_audit'](db, 'GUEST_COMMENT_DELETE', 'guest_comment', None,
                        detail=f'count={n} by=filter filters={_filter_keys(body)}')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f"GUEST_COMMENT_DELETE count={n} filters={_filter_keys(body)} "
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'deleted': n})


def _reset_view():
    """Start over: every guest comment and the whole import history go; the
    venue map (configuration) stays. Needs {confirm: 'DELETE'}."""
    refused = _readonly_refusal()
    if refused:
        return refused
    if _body().get('confirm') != 'DELETE':
        return jsonify({'success': False, 'error': 'Type DELETE to make sure.'}), 400
    db = _d['get_db']()
    try:
        n = len(db.execute('DELETE FROM guest_comments RETURNING id').fetchall())
        runs = len(db.execute('DELETE FROM guest_survey_imports RETURNING id').fetchall())
        # A clean slate means the next import is read afresh: forget which
        # answers were discarded as non-technical too (3.71.0).
        db.execute('DELETE FROM guest_comment_discards')
        _d['log_audit'](db, 'GUEST_COMMENT_RESET', 'guest_comment', None,
                        detail=f'comments={n} imports={runs}')
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f"GUEST_COMMENT_RESET comments={n} imports={runs} "
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'deleted': n, 'imports': runs})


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
        return jsonify({'success': False, 'error': 'The show id is not correct.'}), 400
    db = _d['get_db']()
    try:
        prev = db.execute('SELECT show_id, match_method FROM guest_comments WHERE id = %s',
                          (cid,)).fetchone()
        if not prev:
            abort(404)
        if show_id is not None and not db.execute(
                'SELECT 1 FROM shows WHERE id = %s AND COALESCE(is_tentative, 0) = 0',
                (show_id,)).fetchone():
            return jsonify({'success': False, 'error': 'That show is not in the system.'}), 404
        note = ('assigned by hand' if show_id is not None else 'left unmatched by hand')
        db.execute("UPDATE guest_comments SET show_id = %s, match_method = 'manual', "
                   'match_note = %s WHERE id = %s', (show_id, note, cid))
        # Old show + method → new (ids / method names only, never text).
        # Logged on the show it now sits on; when it was taken OFF another
        # show, that show gets its own row too, so its history shows it.
        before = {'show_id': prev['show_id'], 'match_method': prev['match_method']}
        after = {'show_id': show_id, 'match_method': 'manual'}
        _d['log_audit_save'](db, 'GUEST_COMMENT_ASSIGN', 'guest_comment', cid,
                             show_id=show_id if show_id is not None else prev['show_id'],
                             before=before, after=after, detail=note)
        if prev['show_id'] is not None and show_id is not None and prev['show_id'] != show_id:
            _d['log_audit'](db, 'GUEST_COMMENT_UNASSIGN', 'guest_comment', cid,
                            show_id=prev['show_id'], before=before, after=after,
                            detail=f'moved to show #{show_id} by hand')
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
    ids, err = _ids_from(data)
    if err:
        return err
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


def _rematch(db):
    """Run the matcher again over every TECHNICAL comment still unmatched.
    Comments stamped `manual` are left alone, and a comment that already has
    a show is never moved. Caller commits. Returns {'checked', 'matched'}."""
    rows = db.execute(
        "SELECT id, venue_raw, show_raw, show_date, show_time, match_note "
        "FROM guest_comments WHERE show_id IS NULL AND is_hidden = 0 "
        f"AND COALESCE(match_method, '') <> 'manual' AND {_TECH_SQL} "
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
    return {'checked': len(rows), 'matched': matched}


def unfile_non_technical(db):
    """Take every NON-technical comment the importer or the AI put on a show
    back off it (3.70.0). A person's assignment ('manual') stays. Caller
    commits. Returns how many came off."""
    return len(db.execute(
        "UPDATE guest_comments SET show_id = NULL, match_method = 'none', match_note = %s "
        "WHERE show_id IS NOT NULL AND COALESCE(match_method, '') <> 'manual' "
        f"AND {_NOT_TECH_SQL} RETURNING id", (_NOT_TECH_NOTE,)).fetchall())


def discard_non_technical(db, ai_on=True):
    """DELETE the comments that are not technical (3.71.0) and remember their
    (response_id, field_key) in `guest_comment_discards`, so a later import
    of the same week skips them. Caller commits. Returns how many went.

    Always: every comment the AI has judged not technical (ai_technical = 0),
    hidden or not, wherever it was filed — the owner wants none kept. With
    `ai_on` False (Settings → AI or this module switched off, so no AI will
    ever read them) the keyword verdict is final too: unread rows the
    keywords call non-technical go as well. With AI on those wait, out of
    sight, for the model — it reads meaning, and promotes the ones the
    keywords miss."""
    # Hidden rows are judged like any other: the review reads them too
    # (review_batch), so a hidden comment the AI calls technical stays
    # hidden — never deleted just for being hidden (3.72.0 review fix).
    cond = 'ai_technical = 0'
    if not ai_on:
        cond = '(ai_technical = 0 OR (ai_technical IS NULL AND COALESCE(is_technical, 0) <> 1))'
    gone = db.execute(f'DELETE FROM guest_comments WHERE {cond} '
                      'RETURNING response_id, field_key, comment_text, venue_raw, show_raw, '
                      'show_date, show_time, sentiment, is_technical, ai_technical, ai_note, '
                      'ai_model, ai_at, import_id').fetchall()
    if gone:
        # 3.73.0: the key keeps the answer out of later imports; the copy is
        # for the "Kept / discarded" CSV only (never a show, a report or the AI).
        db.executemany(
            'INSERT INTO guest_comment_discards (response_id, field_key, comment_text, venue_raw, '
            'show_raw, show_date, show_time, sentiment, keyword_technical, ai_technical, ai_note, '
            'ai_model, ai_at, discarded_by, import_id) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING',
            [(r['response_id'], r['field_key'], r['comment_text'] or '', r['venue_raw'] or '',
              r['show_raw'] or '', r['show_date'], r['show_time'] or '', r['sentiment'] or '',
              r['is_technical'], r['ai_technical'], r['ai_note'] or '', r['ai_model'] or '',
              r['ai_at'], 'ai' if r['ai_technical'] is not None else 'keywords', r['import_id'])
             for r in gone])
    return len(gone)


def _ai_will_review():
    """True when an AI review will read new comments: this module and
    Settings → AI both on. Decides whether a keyword-non-technical comment is
    held for the AI or discarded straight away."""
    return enabled() and _ai_enabled()


def _discarded_keys(db, response_ids):
    """The (response_id, field_key) pairs discarded before, so an import
    does not store them again."""
    return _keys_in(db, 'guest_comment_discards', response_ids)


def refile(db):
    """Make "only technical comments sit on a show" true again after the
    verdicts changed: unfile the non-technical ones, then run the ordinary
    matcher over the technical ones without a show (an AI promotion, or a
    demotion undone). Caller commits. Returns {'unfiled', 'checked',
    'matched'}."""
    unfiled = unfile_non_technical(db)
    out = _rematch(db)
    out['unfiled'] = unfiled
    return out


def _rematch_view():
    """"Match again": take non-technical comments off shows, then run the
    matcher over every technical comment still unmatched — after the venue
    map was filled in, or after the show it belongs to was finally created."""
    refused = _readonly_refusal()
    if refused:
        return refused
    ai_on = _ai_will_review()
    db = _d['get_db']()
    try:
        discarded = discard_non_technical(db, ai_on=ai_on)
        res = refile(db)
        res['discarded'] = discarded
        if res['checked'] or res['unfiled'] or discarded:
            _d['log_audit'](db, 'GUEST_COMMENT_REMATCH', 'guest_comment', None,
                            detail=(f"checked={res['checked']} matched={res['matched']} "
                                    f"unfiled={res['unfiled']} discarded={discarded}"))
        db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f"GUEST_COMMENT_REMATCH checked={res['checked']} "
                             f"matched={res['matched']} unfiled={res['unfiled']} "
                             f"discarded={res['discarded']} "
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'checked': res['checked'], 'matched': res['matched'],
                    'unfiled': res['unfiled'], 'discarded': res['discarded']})


def _review_view():
    """Queue an AI pass now. `{"redo": true}` forgets the stored verdicts
    first, so every comment is read again — what you press after the prompt
    or the model has changed."""
    refused = _readonly_refusal()
    if refused:
        return refused
    if not enabled():
        return jsonify({'success': False, 'error': 'First, set Guest Survey Comments to on '
                                                   '(Settings → Modules).'}), 404
    if not _ai_enabled():
        return jsonify({'success': False,
                        'error': 'AI is off (Settings → AI).'}), 404
    redo = _body().get('redo') in (True, 1, '1', 'true', 'on')
    ai = _ai_module()
    db = _d['get_db']()
    try:
        live = _live_review_job(db)
        if live:
            # One review at a time: a second would read the same comments and
            # hold a second AI slot for nothing.
            return jsonify({'success': False, 'error': 'A review runs at this time.',
                            'ai_job_id': live['id'], 'job': _job_json(live)}), 409
        # Redo is done HERE, by forgetting the verdicts, rather than by a flag
        # on the job: a comment with no verdict is a comment to read, so the
        # job needs no special case and an undo is all a re-read ever was.
        # The shows the model matched are deliberately left alone
        # (`_clear_ai_verdicts`) — "read it again" is not "forget where it
        # belongs"; Undo all AI is the button for that.
        recheck = _clear_ai_verdicts(db) if redo else 0
        jid = ai.enqueue_guest_review(db, session.get('user_id'))
        db.commit()
    finally:
        db.close()
    ai.kick()
    _d['syslog_logger'].info(f'GUEST_COMMENT_AI_REVIEW job={jid} redo={1 if redo else 0} '
                             f"recheck={recheck} by={session.get('username')}")
    return jsonify({'success': True, 'ai_job_id': jid, 'redo': bool(redo),
                    'recheck': recheck})


def _ai_clear_view():
    """Undo the AI: {"ids": [...]} for some comments, {"all": true} for every
    one. The keyword classification was never overwritten, so this restores
    rather than reverts — there is nothing to lose by pressing it."""
    refused = _readonly_refusal()
    if refused:
        return refused
    data = _body()
    want_all = data.get('all') in (True, 1, '1', 'true', 'on')
    ids = None
    if not want_all:
        ids, err = _ids_from(data)
        if err:
            return err
    db = _d['get_db']()
    try:
        res = clear_ai(db, ids)
        if res['cleared'] or res['unmatched']:
            _d['log_audit'](db, 'GUEST_COMMENT_AI_CLEAR', 'guest_comment', None,
                            detail=('all' if want_all else f'ids={len(ids)}') +
                                   f" cleared={res['cleared']} unmatched={res['unmatched']}")
            db.commit()
    finally:
        db.close()
    _d['syslog_logger'].info(f"GUEST_COMMENT_AI_CLEAR all={1 if want_all else 0} "
                             f"cleared={res['cleared']} unmatched={res['unmatched']} "
                             f"by={session.get('username')}")
    return jsonify({'success': True, 'cleared': res['cleared'],
                    'unmatched': res['unmatched']})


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
        return jsonify({'success': False, 'error': 'Select the survey venue.'}), 400
    venue = ' '.join(str(data.get('venue_name') or '').split())[:200]
    ignored = 1 if data.get('is_ignored') in (True, 1, '1', 'true', 'on') else 0
    drop = bool(data.get('delete')) or (not venue and not ignored)
    db = _d['get_db']()
    try:
        _old = db.execute('SELECT venue_name, is_ignored FROM guest_venue_map '
                          'WHERE survey_venue = %s', (key,)).fetchone()
        if drop:
            db.execute('DELETE FROM guest_venue_map WHERE survey_venue = %s', (key,))
        else:
            db.execute("""INSERT INTO guest_venue_map (survey_venue, venue_name, is_ignored)
                          VALUES (%s, %s, %s)
                          ON CONFLICT (survey_venue)
                          DO UPDATE SET venue_name = EXCLUDED.venue_name,
                                        is_ignored = EXCLUDED.is_ignored""",
                       (key, '' if ignored else venue, ignored))
        _d['log_audit_save'](db, 'SETTINGS_CHANGE', 'settings', None,
                        before={'venue_name': _old['venue_name'] if _old else None,
                                'is_ignored': _old['is_ignored'] if _old else None},
                        after=(None if drop else {'venue_name': '' if ignored else venue,
                                                  'is_ignored': ignored}),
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


def _ai_state(db):
    """(the AI panel's data, the rows the model changed).

    Wrapped whole: the Guest Comments page has to draw when the AI side is
    unreachable or an ai_* column has not been migrated yet. The comments are
    the page; the review is an extra on top of them."""
    ai = {'reviewed': 0, 'promoted': 0, 'demoted': 0, 'ai_matched': 0, 'discarded': 0,
          'pending_review': 0, 'pending_match': 0, 'model': '', 'last_at': '',
          'enabled': False, 'job': None}
    try:
        ai.update(review_stats(db))
        ai['enabled'] = _ai_enabled()
        job = _live_review_job(db)
        ai['job'] = _job_json(job) if job else None
        ai['last_run'] = _last_run_where(db)
        return ai, ai_changes(db, MAX_AI_CHANGES)
    except Exception as e:
        _d['syslog_logger'].warning(f'GUEST_COMMENT_AI_STATE_FAILED err={type(e).__name__}')
        return ai, []


def _last_run_where(db):
    """Where the newest finished review's model calls ran: {'node': n,
    'local': n, 'fallback': {code: n}, 'node_configured': bool} or None
    (runs from before 3.66.1 never recorded it). Codes and counts only."""
    r = db.execute(
        "SELECT result_json FROM ai_jobs WHERE kind = %s AND test_mode = %s "
        "AND status = 'done' AND result_json IS NOT NULL ORDER BY id DESC LIMIT 1",
        (GUEST_REVIEW, 1 if _d.get('test_mode') else 0)).fetchone()
    try:
        res = json.loads(r['result_json']) if r else None
    except (TypeError, ValueError):
        return None
    if not isinstance(res, dict) or not isinstance(res.get('via'), dict):
        return None
    num = lambda d: {str(k)[:40]: int(v) for k, v in (d or {}).items()
                     if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return {'via': num(res.get('via')), 'fallback': num(res.get('fallback')),
            'node_configured': bool(res.get('node_configured'))}


def _data_view():
    """Everything the settings page draws: the totals, the comments nobody
    could match, the shows to offer for them, the venue mapping with the
    survey venues seen in the data, the import history, and what the AI
    review has made of it all."""
    db = _d['get_db']()
    try:
        stats = db.execute(f"""
            SELECT COALESCE(SUM(CASE WHEN {_TECH_SQL} THEN 1 ELSE 0 END), 0) AS total,
                   COALESCE(SUM(CASE WHEN {_TECH_SQL} AND is_hidden = 0
                                     THEN 1 ELSE 0 END), 0) AS technical,
                   COALESCE(SUM(CASE WHEN {_NOT_TECH_SQL} THEN 1 ELSE 0 END), 0) AS pending_ai,
                   COALESCE(SUM(CASE WHEN show_id IS NOT NULL AND is_hidden = 0
                                     AND {_TECH_SQL}
                                     THEN 1 ELSE 0 END), 0) AS matched,
                   COALESCE(SUM(CASE WHEN show_id IS NULL AND is_hidden = 0
                                     AND {_TECH_SQL}
                                     THEN 1 ELSE 0 END), 0) AS unmatched,
                   COALESCE(SUM(CASE WHEN is_hidden = 1 AND {_TECH_SQL}
                                     THEN 1 ELSE 0 END), 0) AS hidden,
                   MIN(show_date) AS first_date, MAX(show_date) AS last_date
              FROM guest_comments""").fetchone()
        unmatched = [_row_out(r) for r in db.execute(
            f'SELECT {_COLS} FROM guest_comments '
            f'WHERE show_id IS NULL AND is_hidden = 0 AND {_TECH_SQL} '
            f'ORDER BY show_date DESC NULLS LAST, id DESC LIMIT %s',
            (MAX_UNMATCHED,)).fetchall()]
        # Hidden comments are out of every reader, so this list is the only
        # way back from a mis-click on Hide — without it the row is gone from
        # the whole app with nothing offering to bring it back.
        hidden = [_row_out(r) for r in db.execute(
            f'SELECT {_COLS} FROM guest_comments WHERE is_hidden = 1 AND {_TECH_SQL} '
            f'ORDER BY show_date DESC NULLS LAST, id DESC LIMIT %s',
            (MAX_HIDDEN,)).fetchall()]
        dates = [c['show_date'] for c in unmatched if c['show_date']]
        shows = _cand_json(_candidates(db, min(dates), max(dates))) if dates else []
        seen = db.execute(f"""
            SELECT venue_raw, COUNT(*) AS n,
                   COALESCE(SUM(CASE WHEN show_id IS NULL AND {_TECH_SQL}
                                     THEN 1 ELSE 0 END), 0) AS unmatched
              FROM guest_comments WHERE {_TECH_SQL} GROUP BY venue_raw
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
        ai, changes = _ai_state(db)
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
                  'pending_ai': int(stats['pending_ai']),
                  'first_date': _iso(_as_date(stats['first_date'])) or '',
                  'last_date': _iso(_as_date(stats['last_date'])) or ''},
        'unmatched': [_comment_json(c) for c in unmatched],
        'unmatched_capped': len(unmatched) >= MAX_UNMATCHED,
        'hidden': [_comment_json(c) for c in hidden],
        'hidden_capped': len(hidden) >= MAX_HIDDEN,
        'shows': shows,
        'venues': venues,
        'mapping': mapping,
        'ai': ai,
        'ai_changes': [_comment_json(c) for c in changes],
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
    admin_required, can_access_show, module_enabled, log_audit, log_audit_save,
    syslog_logger, db_adapter, get_distinct_venues, notify_users, test_mode."""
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
    app.add_url_rule('/settings/guest-comments/review', 'guest_comments_review',
                     admin(_review_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/ai-clear', 'guest_comments_ai_clear',
                     admin(_ai_clear_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/venue-map', 'guest_comments_venue_map',
                     admin(_venue_map_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/browse', 'guest_comments_browse',
                     admin(_browse_view))
    app.add_url_rule('/settings/guest-comments/browse/shows', 'guest_comments_browse_shows',
                     admin(_browse_shows_view))
    app.add_url_rule('/settings/guest-comments/export', 'guest_comments_export',
                     admin(_export_view))
    app.add_url_rule('/settings/guest-comments/delete', 'guest_comments_delete',
                     admin(_delete_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/delete-matching', 'guest_comments_delete_matching',
                     admin(_delete_matching_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/reset', 'guest_comments_reset',
                     admin(_reset_view), methods=['POST'])
    app.add_url_rule('/settings/guest-comments/imports/<int:iid>/delete',
                     'guest_comments_import_delete', admin(_import_delete_view),
                     methods=['POST'])
