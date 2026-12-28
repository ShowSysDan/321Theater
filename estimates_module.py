# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Show estimates (3.92.0) — a rough cost estimate for a show, built from
templates before the show has dates, times or a venue.

Sandboxed like security_module: app.py makes ONE `register(app, **deps)`
call and never reaches inside; this file never imports app.py. Module key
`estimates` (APP_MODULES, default ON): while it is off every route here is a
plain 404 and the show page has no Estimate tab. Data is always kept.

The model
---------
* TESTERS ONLY while the feature is in test (the owner's call): the accounts
  on the tester list (app_setting `module_estimates_testers`, a JSON list of
  user ids) have ALL of it, whatever their role; every other account —
  admins included — gets the 404 of a feature that does not exist and no
  mention of it anywhere. `tester_access()` is THE rule: the guard here and
  app.py `_estimates_access()` (tab, nav, new-show option, catalog) both
  call it. No role bypass; "View site as" previews drop it. Read-only
  testers view, their writes are refused. Show access rules stay on top.
  The list is kept on Settings → Modules → Testers by ADMINS who are
  testers (`can_manage_testers()`); only while the list holds no usable
  admin may any admin open that page (first set-up / lock-out) — the page,
  never the feature. Going live still locks / seeds an estimate whoever
  confirms the show.
* Templates (Settings → Estimate Templates; every tester):
    - EXTERNAL LABOR  `estimate_labor_blocks` (3.102.0, the owner's call) —
      a named bucket (e.g. "IATSE load-in"): vendor, ONE flat fee and a note
      that says what it contains. It has NO link to the internal labor
      system: no job positions, no pay-level / position rates, no hours math.
      `flat_fee` NULL = not set, typed when the item is added. (Before
      3.102.0 a block was job position x quantity rows priced by the hour;
      init_db wrote those rows into the note once.)
    - EXTERNAL RENTALS are not a template here (3.93.0): they are the
      Asset Manager's external-rental catalog — asset types in a category
      flagged `asset_categories.is_external_rental` (vendor = supplier_name,
      `ext_rate` per flat / day / week = `ext_rate_basis`, `description`),
      read only through the injected `external_catalog` dep (app.py's one
      rule set: live, not a group heading, hide_from_pm honoured unless
      asset authority). The 3.92.0 `estimate_packages` table is gone; its
      rental rows were copied into that catalog once by init_db.
* An estimate = ONE `show_estimates` row per show (draft | locked) and its
  `show_estimate_lines`. Applying a template COPIES it into lines (name,
  vendor, fee, note; the catalog item's vendor / rate / description…): editing or deleting a template never
  changes an estimate. Every line keeps its own numbers and its amount is
  recomputed on the server only (`line_amount`).
    - labor  qty × flat fee. Labor lines made before 3.102.0 keep basis
      'hour' (qty × rate × hours/day × days, with OT past
      OT_HOURS_THRESHOLD per person per 7-day block): their numbers never
      change by themselves, but no new line can be made that way.
    - gear from the catalog (basis 'card'): the asset rate card's own
      day / week smart-cap (app.py `_compute_locked_price`, injected — never
      forked), over `days`; consumables flat per item.
    - flat / day / week: qty × rate (× days, × started weeks).
  A contingency % is added on top of the subtotal.
* Concurrency: every write locks the estimate row (FOR UPDATE) and carries
  the `rev` the page last saw — a different rev is a 409 with the current
  state (the page redraws), so two people never overwrite each other blind.
  A one-field edit (header / line / budget PUT) carries `base` = the value
  the page showed for that field instead, and is a 409 only when THAT field
  changed (`_base_check`) — someone else's edit of another field never
  throws a typed value away. The tab sends its writes one at a time.
* GOING LIVE leaves the numbers as they are. A tentative show's confirm
  (app.py `_confirm_tentative_show`, both the show page's and a project's)
  calls `lock()`; an ordinary show is locked with "Lock estimate". Locked =
  read-only, `locked_total` keeps the quoted total; a tester may reopen. The
  tab then compares the estimate with the show as the PM advances it
  (labor estimate, in-house gear, external rentals — the same engines the
  show's own estimates / invoices use, `current_figures`). "Copy gear to
  the Assets tab" (3.95.0; once, after the lock) adds the IN-HOUSE gear
  lines to the show's real gear — the server only claims it
  (`gear_copied_at`), the browser adds each line through the ordinary
  POST /shows/<id>/assets. External-rental lines never copy (on a show an
  external rental is always the real vendor PDF); `rentals_copied_at` is
  legacy history. A
  confirm the gear post-check rolls back unlocks again (`unlock_rollback`).
* Visibility: whoever can open the show (a tentative show's estimate is as
  private as the show — app.py's tentative guard 404s the show routes);
  writes refuse read-only / restricted accounts. A show merge keeps the
  keeper's estimate and moves the duplicate's only when the keeper has none
  (`on_show_merge`); a delete cascades. Clone never copies an estimate.
* Logging: audit SHOW_ESTIMATE_* (show-level actions), syslog verbs + ids.
* BUILT FROM (3.95.0, the owner's ask: "so we know what the estimate was
  generated against"). Two records, both shown in a "Built from" card on the
  builder and printed on the estimate PDF; `basis` in the state = 'rider'
  (a live rider document) | 'description' | None (not recorded):
    - RIDER DOCUMENTS `estimate_documents` (per show, several: a rider and
      its revisions), file_store kind `estimate_files`. Upload = three
      steps with NO transaction open across S3 (`_doc_upload`): pre-check
      (closed) → S3 under a key unique to this upload → one transaction that
      re-checks the estimate under its row lock and inserts; a refused /
      failed insert deletes the object it just uploaded. Types decided by
      the bytes (project_docs.sniff, `DOC_MIMES`); downloads are always
      attachments. Remove = ARCHIVE (`deleted_at` / `deleted_by`, a DB copy
      gzipped in place, the S3 object kept) — NEVER destroyed: no purge
      route, and a show delete leaves the S3 objects like every other show
      file. Removed ones stay listed (collapsed) and downloadable.
    - `show_estimates.basis_description` — the Programming department's
      show description, when there is no tech rider (≤ BASIS_DESC_MAX). A
      one-field PUT /estimate edit like the notes (per-field base, 409 on
      drift).
  Both are refused (409) while the estimate is LOCKED (lock / go-live
  leaves them as they are; reopen to change) and for read-only accounts;
  uploads need an estimate. Audit
  ESTIMATE_DOC_UPLOAD (metadata, never bytes) / ESTIMATE_DOC_ARCHIVE /
  SHOW_ESTIMATE_EDIT; syslog verbs + ids + byte counts. A merge always moves
  the duplicate's riders (archived when the keeper keeps its own
  estimate); discarding a draft archives the show's live riders. Not in find_module.

* PAST SHOWS beside the estimate (match, compare, copy): estimates_past.py.
  Lines copied from there carry `source_ref`.

Show budgets
------------
* ONE optional `show_budgets` row per show — a production budget that may
  come from elsewhere ("$40k total production", "$8k rentals / $15k
  labor"). Parts labor / gear / rental / other, each NULL = no budget for
  it; `total` NULL = not set. Overall = total when set, else the sum of the
  set parts (`overall()`). A show needs no estimate to have a budget.
* Same rights as the estimate (view: can open the show, not a document
  viewer; write: `_can_write()`), same rev / 409 model (`_budget_rev_check`;
  rev None = "the page saw no budget"). PUT is partial and creates the row;
  changing an amount makes `source` 'manual'. "From the estimate" copies the
  estimate's kind totals (contingency folded into other, total = its grand
  total — `budget_from_totals`), replacing an existing budget only with
  {replace: true}.
* `lock()` (go-live or "Lock estimate") seeds the budget from the estimate
  when the show has none and the estimate has lines, and returns what it did
  so `unlock_rollback()` can remove a budget a rolled-back confirm seeded. A
  budget still at source 'estimate' (no amount edited since) is refreshed
  to the new numbers when a reopened estimate is locked again. Kinds the
  estimate has no line of get no budget part (None, never $0).
* Progress (`progress()`, pure): actual to date = `current_figures` (labor
  from the settlement engine once the labor is settled, else the labor
  estimate engine; billed gear; external rentals, piano apart). Other has no
  actual. Status under / near (>= NEAR_PCT %) / over (> 100 %). The list page
  bounds the work (LIST_PROGRESS_MAX / LIST_LABOR_MAX).
* Audit SHOW_BUDGET_SET / SHOW_BUDGET_DELETE / SHOW_BUDGET_FROM_ESTIMATE
  (amounts in the detail — show data), syslog verbs + ids. Merge: the
  duplicate's budget moves only when the keeper has none. Clone never copies
  it; delete cascades.
"""

import gzip
import hashlib
import json
import math
import secrets
from datetime import date, timedelta

from flask import abort, g, has_request_context, jsonify, make_response, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from web_util import json_obj

_d = {}

KINDS = ('labor', 'gear', 'rental', 'other')
KIND_LABELS = {'labor': 'External labor', 'gear': 'In-house gear', 'rental': 'External rentals',
               'other': 'Other'}
BASES = ('flat', 'day', 'week')
BASIS_LABELS = {'flat': 'flat', 'day': 'per day', 'week': 'per week', 'hour': 'per hour',
                'card': 'rate card', 'consumable': 'each'}
STATUSES = ('draft', 'locked')

LIMITS = {
    'name': 200, 'label': 200, 'vendor': 200, 'note': 2000, 'notes': 5000,
    'lines': 300, 'templates': 500,
}
QTY_MAX = 999
HOURS_MAX = 24
DAYS_MAX = 366
RATE_MAX = 10_000_000
CONTINGENCY_MAX = 100

# What an estimate was built from (3.95.0).
BASIS_DESC_MAX = 20000          # the Programming description, characters
DOCS_MAX = 100                  # rider documents per show (live + removed)
# Accepted rider types (the bytes decide, project_docs.sniff — the client's
# MIME type is never trusted). Served only as downloads.
DOC_MIMES = frozenset({
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',
    'application/vnd.oasis.opendocument.spreadsheet',
    'text/csv', 'text/plain', 'image/png', 'image/jpeg',
})
DOC_TYPES_TEXT = ('a PDF, a Word document (.doc, .docx), a spreadsheet (.xlsx, .xls, .ods, '
                  '.csv), a text file or a PNG / JPEG image')


class Refuse(Exception):
    """A 400 with a plain message — never a 500, never a silent clamp."""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


# ── Pure math (no DB, no Flask) ──────────────────────────────────────────────

def num(v, lo, hi, what, integer=False, blank=None):
    """Parse one number in [lo, hi]; '' / None → `blank` (Refuse if None)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        if blank is not None:
            return blank
        raise Refuse(f'{what} is required.')
    if isinstance(v, bool):
        raise Refuse(f'{what} must be a number.')
    try:
        f = float(str(v).replace(',', '').replace('$', '').strip())
    except (TypeError, ValueError):
        raise Refuse(f'{what} must be a number.')
    if not math.isfinite(f) or f < lo or f > hi:
        raise Refuse(f'{what} must be between {lo:g} and {hi:g}.')
    if integer:
        if f != int(f):
            raise Refuse(f'{what} must be a whole number.')
        return int(f)
    return round(f, 4)


def text(v, limit, what, required=False):
    s = ' '.join(str(v or '').split()) if limit <= LIMITS['label'] else str(v or '').strip()
    if required and not s:
        raise Refuse(f'{what} is required.')
    if len(s) > limit:
        raise Refuse(f'{what} is too long (at most {limit} characters).')
    return s


def base_differs(cur, seen):
    """Does the stored value `cur` differ from `seen` (what the page last
    showed for that field, as text)? Numbers compare as numbers (cents),
    text with whitespace folded; None == ''."""
    a = '' if cur is None else str(cur)
    b = '' if seen is None else str(seen)
    try:
        fa, fb = float(a.replace(',', '')), float(b.replace(',', ''))
        if math.isfinite(fa) and math.isfinite(fb):
            return abs(fa - fb) > 0.005
    except ValueError:
        pass
    return ' '.join(a.split()) != ' '.join(b.split())


def _base_check(row, data, keys, what):
    """Per-field concurrency (instead of the whole-row rev): `base` = {key:
    the value the page last saw}. A 409 only when one of THOSE fields
    changed since — an edit of another field by someone else is no
    conflict, so it never throws a typed value away."""
    base = data.get('base')
    if not isinstance(base, dict):
        return False
    for k, v in base.items():
        if k in keys and k in data and base_differs(row[k], v):
            raise Refuse(f'A different user changed this {what}. The tab loaded it again.', 409)
    return True


def ot_hours(hours, days, threshold):
    """Overtime hours for ONE person working `hours` a day for `days`
    consecutive days, the threshold applying per 7-day block."""
    full, rem = divmod(int(days), 7)
    return full * max(0.0, 7 * hours - threshold) + max(0.0, rem * hours - threshold)


def line_amount(line, price_card=None, ot_threshold=40.0, ot_multiplier=1.5):
    """(amount, ot_hours_per_person) for one line dict. `price_card(daily,
    weekly, days, consumable)` = the asset rate card's per-unit price."""
    kind = line.get('kind')
    qty = float(line.get('quantity') or 0)
    days = int(line.get('days') or 1)
    rate = float(line.get('rate') or 0)
    basis = line.get('rate_basis') or 'flat'
    if kind == 'labor' and basis == 'hour':     # made before 3.102.0
        hours = float(line.get('hours') or 0)
        ot = ot_hours(hours, days, ot_threshold)
        amt = qty * rate * (hours * days + (ot_multiplier - 1.0) * ot)
        return round(amt, 2), round(ot, 2)
    if basis in ('card', 'consumable'):
        if price_card is None:
            raise ValueError('price_card needed for a rate-card line')
        unit = price_card(rate, float(line.get('weekly_rate') or 0), days, basis == 'consumable')
        return round(qty * unit, 2), 0.0
    if basis == 'day':
        return round(qty * rate * days, 2), 0.0
    if basis == 'week':
        return round(qty * rate * math.ceil(days / 7), 2), 0.0
    return round(qty * rate, 2), 0.0


def totals(lines, contingency_pct):
    """{labor, gear, rental, other, subtotal, contingency, total}."""
    out = {k: 0.0 for k in KINDS}
    for l in lines:
        out[l['kind'] if l['kind'] in out else 'other'] += float(l.get('amount') or 0)
    sub = sum(out[k] for k in KINDS)
    cont = round(sub * float(contingency_pct or 0) / 100.0, 2)
    out = {k: round(v, 2) for k, v in out.items()}
    out.update(subtotal=round(sub, 2), contingency=cont, total=round(sub + cont, 2))
    return out


BUDGET_PARTS = ('labor', 'gear', 'rental', 'other')
BUDGET_LABELS = {'total': 'Total production', 'labor': 'Labor', 'gear': 'In-house gear',
                 'rental': 'External rentals', 'other': 'Other'}
BUDGET_MAX = 100_000_000
BUDGET_NOTES_MAX = 4000
NEAR_PCT = 90.0
BUDGET_SOURCES = ('manual', 'estimate')


def overall(budget):
    """The overall budget: `total` when set, else the sum of the parts that
    are set; None when nothing is set (or no budget)."""
    if not budget:
        return None
    if budget.get('total') is not None:
        return round(float(budget['total']), 2)
    parts = [float(budget[k]) for k in BUDGET_PARTS if budget.get(k) is not None]
    return round(sum(parts), 2) if parts else None


def _one_progress(budget, actual):
    """{budget, actual, remaining, pct, status} — status under / near
    (>= NEAR_PCT %) / over (> 100 %); None pieces where unknown."""
    out = {'budget': budget, 'actual': actual, 'remaining': None, 'pct': None, 'status': None}
    if budget is None or actual is None:
        return out
    b, a = float(budget), float(actual)
    out['remaining'] = round(b - a, 2)
    if b > 0:
        out['pct'] = round(a / b * 100.0, 1)
    if a > b + 0.005:
        out['status'] = 'over'
    elif b > 0 and a / b * 100.0 >= NEAR_PCT:
        out['status'] = 'near'
    else:
        out['status'] = 'under'
    return out


def progress(budget, actual):
    """Progress toward a budget. `budget` = the show_budgets values (or None),
    `actual` = {labor, gear, rental} to date (labor may be None; or None).
    Returns {parts: {k: …}, overall: …} or None without a budget. 'other' has
    no actual; the overall actual = labor + gear + rental (None when any is
    unknown)."""
    if not budget:
        return None
    actual = actual or {}
    parts = {}
    for k in BUDGET_PARTS:
        b = budget.get(k)
        a = None if k == 'other' else actual.get(k)
        parts[k] = _one_progress(None if b is None else round(float(b), 2),
                                 None if a is None else round(float(a), 2))
    known = [actual.get(k) for k in ('labor', 'gear', 'rental')]
    tot_a = None if (not actual or any(v is None for v in known)) else round(sum(map(float, known)), 2)
    return {'parts': parts, 'overall': _one_progress(overall(budget), tot_a)}


def budget_from_totals(t, total=None, kinds=None):
    """The budget an estimate's totals give: its kind totals, contingency
    folded into other, total = the estimate's grand total. `kinds` = the
    kinds the estimate has lines of (None = all): a kind it never priced
    gets NO budget part (None), not $0 — a $0 part would read 'over' as
    soon as anything of that kind is booked. Other is set only with other
    lines or a contingency."""
    has = (lambda k: True) if kinds is None else (lambda k: k in kinds)
    out = {k: (round(float(t.get(k) or 0), 2) if has(k) else None)
           for k in ('labor', 'gear', 'rental')}
    cont = float(t.get('contingency') or 0)
    out['other'] = (round(float(t.get('other') or 0) + cont, 2)
                    if has('other') or cont > 0 else None)
    out['total'] = round(float(t['total'] if total is None else total), 2)
    return out


def _selftest():
    assert overall(None) is None
    assert overall({'total': None, 'labor': None, 'gear': None, 'rental': None, 'other': None}) is None
    assert overall({'total': None, 'labor': 100, 'rental': 50.5}) == 150.5
    assert overall({'total': 1000, 'labor': 100}) == 1000
    assert overall({'total': 0, 'labor': 100}) == 0
    p = progress({'labor': 1000, 'gear': None, 'rental': 100, 'other': 50, 'total': None},
                 {'labor': 950, 'gear': 10, 'rental': 120})
    assert p['parts']['labor']['status'] == 'near' and p['parts']['labor']['pct'] == 95.0, p
    assert p['parts']['labor']['remaining'] == 50
    assert p['parts']['rental']['status'] == 'over'
    assert p['parts']['gear']['status'] is None and p['parts']['gear']['actual'] == 10
    assert p['parts']['other']['actual'] is None and p['parts']['other']['status'] is None
    assert p['overall']['budget'] == 1150 and p['overall']['actual'] == 1080
    assert p['overall']['status'] == 'near', p['overall']
    p = progress({'total': 5000}, {'labor': None, 'gear': 1, 'rental': 1})
    assert p['overall']['actual'] is None and p['overall']['budget'] == 5000
    p = progress({'total': 0}, {'labor': 0, 'gear': 0, 'rental': 0})
    assert p['overall']['status'] == 'under' and p['overall']['pct'] is None
    p = progress({'gear': 0}, {'labor': 0, 'gear': 5, 'rental': 0})
    assert p['parts']['gear']['status'] == 'over'
    assert progress({'total': 100}, {'labor': 10, 'gear': 10, 'rental': 10})['overall']['status'] == 'under'
    assert progress(None, {}) is None
    b = budget_from_totals({'labor': 100, 'gear': 0, 'rental': 50, 'other': 5, 'contingency': 15.5,
                            'total': 170.5})
    assert b == {'labor': 100, 'gear': 0, 'rental': 50, 'other': 20.5, 'total': 170.5}, b
    b = budget_from_totals({'labor': 100, 'gear': 0, 'rental': 0, 'other': 0, 'contingency': 0,
                            'total': 100}, kinds={'labor'})
    assert b == {'labor': 100, 'gear': None, 'rental': None, 'other': None, 'total': 100}, b
    b = budget_from_totals({'labor': 100, 'gear': 0, 'rental': 0, 'other': 0, 'contingency': 10,
                            'total': 110}, kinds={'labor'})
    assert b['other'] == 10 and b['gear'] is None, b
    assert base_differs(50.0, '50') is False and base_differs(50.0, '50.5') is True
    assert base_differs('Truss', 'Truss') is False and base_differs(None, '') is False
    assert base_differs('a', 'b') is True and base_differs(3, '') is True
    assert ot_hours(10, 4, 40) == 0
    assert ot_hours(10, 5, 40) == 10
    assert ot_hours(12, 8, 40) == 7 * 12 - 40 + 0      # 1 extra day: 12 h, no OT
    a, ot = line_amount({'kind': 'labor', 'quantity': 7, 'hours': 10, 'days': 5, 'rate': 50,
                         'rate_basis': 'hour'})
    assert ot == 10 and a == 7 * 50 * (50 + 5), a
    # External labor is a flat fee: days (and any hours) never multiply it.
    assert line_amount({'kind': 'labor', 'quantity': 2, 'hours': None, 'days': 5, 'rate': 8500,
                        'rate_basis': 'flat'}) == (17000, 0.0)
    assert line_amount({'kind': 'rental', 'quantity': 2, 'days': 3, 'rate': 100,
                        'rate_basis': 'day'})[0] == 600
    assert line_amount({'kind': 'rental', 'quantity': 1, 'days': 8, 'rate': 1000,
                        'rate_basis': 'week'})[0] == 2000
    assert line_amount({'kind': 'other', 'quantity': 3, 'days': 9, 'rate': 10,
                        'rate_basis': 'flat'})[0] == 30
    card = lambda d, w, n, c: d if c else (n // 7) * w + min((n % 7) * d, w)
    assert line_amount({'kind': 'gear', 'quantity': 2, 'days': 10, 'rate': 100,
                        'weekly_rate': 400, 'rate_basis': 'card'}, card)[0] == 1400
    t = totals([{'kind': 'labor', 'amount': 100}, {'kind': 'rental', 'amount': 50}], 10)
    assert t == {'labor': 100, 'gear': 0, 'rental': 50, 'other': 0, 'subtotal': 150,
                 'contingency': 15, 'total': 165}, t
    for bad in ('x', '-1', '1000', True):
        try:
            num(bad, 0, 999, 'Qty')
            raise AssertionError(bad)
        except Refuse:
            pass
    assert num('1,200', 0, 5000, 'Rate') == 1200
    return True


# ── Helpers over the injected deps ───────────────────────────────────────────

def _db():
    return _d['get_db']()


def _log(msg):
    _d['syslog_logger'].info(msg)


def _user():
    return session.get('username')


# Audit capture (3.94.0): edits store only the fields that changed, old →
# new (a save that changed nothing is still logged, flagged no-change);
# creates carry the new row, deletes the full row as it was.
def _audit(db, *a, **kw):
    _d['log_audit'](db, *a, **kw)


def _audit_save(db, *a, **kw):
    fn = _d.get('log_audit_save')
    if fn is not None:
        return fn(db, *a, **kw)
    _d['log_audit'](db, *a[:3], show_id=kw.get('show_id'), detail=kw.get('detail'))
    return True


def _snap(db, table, row_id):
    fn = _d.get('snapshot_row')
    return fn(db, table, row_id) if fn is not None else None


def _line_label(l):
    return f"{l.get('kind') or ''} line: {l.get('label') or ''}".strip()


def _price_card(daily, weekly, days, consumable):
    start = date(2000, 1, 3)
    return float(_d['compute_locked_price'](daily, weekly, start.isoformat(),
                                            (start + timedelta(days=int(days) - 1)).isoformat(),
                                            consumable) or 0)


def _amount(line):
    return line_amount(line, _price_card, _d['ot_threshold'], _d['ot_multiplier'])


def _can_write():
    return not (session.get('is_readonly') or session.get('is_restricted'))


# ── Testers ──────────────────────────────────────────────────────────────────
# The key starts with module_ on purpose: app.py reads all module_* flags of a
# request in one query, so the rule costs a non-tester's page nothing.

TESTERS_KEY = 'module_estimates_testers'
TESTERS_MAX = 200
_USABLE = ('COALESCE(is_locked, 0) = 0 AND COALESCE(pending_approval, 0) = 0 '
           'AND COALESCE(is_document_viewer, 0) = 0')

# What app.py leaves out of the Audit Log for everyone else: these entity
# types, setting rows whose detail starts with AUDIT_DETAIL_PREFIX, and these
# keys inside an ordinary row (a show's SHOW_CREATE, a sidebar layout).
AUDIT_TYPES = ('show_estimate', 'show_estimate_line', 'show_budget', 'estimate_document',
               'estimate_labor_block', 'estimate_testers')
AUDIT_DETAIL_PREFIX = 'module_estimates_'
AUDIT_KEYS = frozenset(('estimate_created', 'estimate_locked', 'budget_seeded'))


def parse_testers(raw):
    """The user ids in the stored setting (bad JSON / values = nobody)."""
    try:
        v = json.loads(raw or '[]')
    except (TypeError, ValueError):
        return []
    if not isinstance(v, list):
        return []
    return list(dict.fromkeys(i for i in v if type(i) is int and i > 0))


def tester_access():
    """May this session see Show Estimates & Budgets? THE one rule."""
    uid = session.get('user_id')
    if (not uid or session.get('_view_as') or session.get('is_document_viewer')
            or not _d['module_enabled']('estimates')
            or uid not in parse_testers(_d['get_app_setting'](TESTERS_KEY, ''))):
        return False
    memo = g.get('_est_tester')
    if memo is None or memo[0] != uid:
        db = _db()
        try:
            ok = db.execute(f'SELECT 1 FROM users WHERE id = %s AND {_USABLE}', (uid,)).fetchone()
        finally:
            db.close()
        memo = g._est_tester = (uid, ok is not None)
    return memo[1]


def _stored_testers(db):
    r = db.execute('SELECT value FROM app_settings WHERE key = %s', (TESTERS_KEY,)).fetchone()
    return parse_testers(r['value'] if r else '')


def _admin_testers(db, ids):
    return {r['id'] for r in db.execute(
        f"SELECT id FROM users WHERE id = ANY(%s) AND role = 'admin' AND {_USABLE}",
        (list(ids),)).fetchall()} if ids else set()


def _may_manage(db):
    if session.get('user_role') != 'admin' or session.get('is_document_viewer'):
        return False
    admins = _admin_testers(db, _stored_testers(db))
    return not admins or session.get('user_id') in admins


def can_manage_testers():
    """May this admin see the module entry and the Testers page? Works with
    the module off too: that is where it is switched on again."""
    if session.get('user_role') != 'admin':
        return False
    db = _db()
    try:
        return _may_manage(db)
    finally:
        db.close()


def _testers_payload(db):
    ids = _stored_testers(db)
    rows = db.execute(
        "SELECT id, username, COALESCE(NULLIF(TRIM(display_name), ''), username) AS name, role, "
        f"COALESCE(is_readonly, 0) AS ro, ({_USABLE}) AS usable FROM users "
        f"WHERE id = ANY(%s) OR ({_USABLE}) ORDER BY LOWER(COALESCE(NULLIF(TRIM(display_name), ''), "
        "username)), id", (ids,)).fetchall()
    return {'users': [{'id': r['id'], 'name': r['name'], 'username': r['username'],
                       'role': r['role'], 'readonly': bool(r['ro']), 'usable': bool(r['usable']),
                       'tester': r['id'] in ids} for r in rows],
            'me': session.get('user_id'), 'has_admin': bool(_admin_testers(db, ids))}


def _testers_page():
    return render_template('estimate_testers.html', user=_d['get_current_user'](),
                           is_tester=tester_access(), module_on=_d['module_enabled']('estimates'))


def _testers_get():
    db = _db()
    try:
        return jsonify(_testers_payload(db))
    finally:
        db.close()


def _testers_save():
    """{add: user id} or {remove: user id}, one at a time. Two changes ask
    first (409 needs_confirm, then `confirm: true`): the one that would close
    this page to the person who makes it, and removing the last admin."""
    data = json_obj()
    add = type(data.get('add')) is int
    uid = data.get('add') if add else data.get('remove')
    if type(uid) is not int or not 0 < uid < 2**31:
        return jsonify({'success': False, 'error': 'Select a user.'}), 400
    db = _db()
    try:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('estimate_testers'))")
        if not _may_manage(db):
            abort(404)
        old = _stored_testers(db)
        new = [i for i in old if i != uid] + ([uid] if add else [])
        if add and not db.execute(f'SELECT 1 FROM users WHERE id = %s AND {_USABLE}',
                                  (uid,)).fetchone():
            return jsonify({'success': False, 'error': 'This account cannot be a tester. It is '
                            'locked, not approved, or a document viewer.'}), 400
        if len(new) > TESTERS_MAX:
            return jsonify({'success': False,
                            'error': f'The list can have {TESTERS_MAX} testers at most.'}), 400
        before, after = _admin_testers(db, old), _admin_testers(db, new)
        ask = None
        if before and not after:
            ask = ('This is the last admin on the list. If you remove it, all admins can see this '
                   'page and the module entry again, until an admin is on the list.')
        elif after and session.get('user_id') not in after:
            ask = ('You are not a tester. After this change, only the admins on the list can see '
                   'this page. You cannot open it again.')
        if ask and data.get('confirm') is not True:
            return jsonify({'success': False, 'needs_confirm': True, 'error': ask}), 409
        _d['put_app_setting'](db, TESTERS_KEY, json.dumps(new))
        _d['log_audit_save'](db, 'SETTINGS_CHANGE', 'estimate_testers', None,
                             before={TESTERS_KEY: old}, after={TESTERS_KEY: new},
                             detail=f"{'add' if add else 'remove'} user_id={uid}")
        out = _testers_payload(db) if _may_manage(db) else {'closed': True}
        db.commit()
    finally:
        db.close()
    _log(f"ESTIMATE_TESTERS {'add' if add else 'remove'} user_id={uid} by={_user()}")
    return jsonify({'success': True, **out})


def _ts(v):
    return _d['ts_out'](v) if v is not None else None


def _show_row(db, show_id):
    return db.execute(
        "SELECT id, name, venue, show_date, load_in_date, load_out_date, status, "
        "COALESCE(is_tentative, 0) AS is_tentative, tentative_owner_id, tentative_project_id, "
        "EXISTS (SELECT 1 FROM show_performances p WHERE p.show_id = shows.id "
        "        AND p.perf_date IS NOT NULL) AS has_perf "
        "FROM shows WHERE id = %s", (show_id,)).fetchone()


def _est_row(db, show_id, lock=False):
    return db.execute(
        # Sent to the browser through _ts(), so with their time zone.
        'SELECT *, locked_at::timestamptz AS locked_at, updated_at::timestamptz AS updated_at, '
        'gear_copied_at::timestamptz AS gear_copied_at, '
        'rentals_copied_at::timestamptz AS rentals_copied_at '
        'FROM show_estimates WHERE show_id = %s' + (' FOR UPDATE' if lock else ''),
        (show_id,)).fetchone()


def _lines(db, show_id):
    rows = db.execute(
        "SELECT * FROM show_estimate_lines WHERE show_id = %s "
        "ORDER BY CASE kind WHEN 'labor' THEN 0 WHEN 'gear' THEN 1 WHEN 'rental' THEN 2 ELSE 3 END, "
        "sort_order, id", (show_id,)).fetchall()
    out = []
    for r in rows:
        l = {k: r[k] for k in ('id', 'kind', 'section', 'label', 'asset_type_id',
                               'source_id', 'source_ref', 'vendor', 'quantity', 'hours', 'days', 'rate',
                               'weekly_rate', 'rate_basis', 'amount', 'note', 'sort_order')}
        for k in ('quantity', 'hours', 'rate', 'weekly_rate', 'amount'):
            if l[k] is not None:
                l[k] = float(l[k])
        l['ot_hours'] = (ot_hours(float(l['hours'] or 0), int(l['days'] or 1), _d['ot_threshold'])
                         if l['rate_basis'] == 'hour' else 0.0)
        out.append(l)
    return out


def basis_of(has_rider, description):
    """What an estimate was built from: 'rider' (a live rider document),
    else 'description' (the Programming description is filled), else None
    (not recorded)."""
    if has_rider:
        return 'rider'
    if str(description or '').strip():
        return 'description'
    return None


_DOC_COLS = (
    "d.id, d.file_name, d.mime_type, d.file_size, "
    "d.uploaded_at::timestamptz AS uploaded_at, d.deleted_at::timestamptz AS deleted_at, "
    "COALESCE(NULLIF(TRIM(u.display_name), ''), u.username) AS uploaded_by_name, "
    "COALESCE(NULLIF(TRIM(x.display_name), ''), x.username) AS deleted_by_name")


def _docs(db, show_id):
    """The show's rider documents, newest first (live and removed)."""
    rows = db.execute(
        f"SELECT {_DOC_COLS} FROM estimate_documents d "
        "LEFT JOIN users u ON u.id = d.uploaded_by LEFT JOIN users x ON x.id = d.deleted_by "
        "WHERE d.show_id = %s ORDER BY d.uploaded_at DESC, d.id DESC", (show_id,)).fetchall()
    return [{'id': r['id'], 'file_name': r['file_name'] or 'rider',
             'mime_type': r['mime_type'] or '', 'file_size': int(r['file_size'] or 0),
             'uploaded_at': _ts(r['uploaded_at']), 'uploaded_by': r['uploaded_by_name'],
             'removed': r['deleted_at'] is not None, 'removed_at': _ts(r['deleted_at']),
             'removed_by': r['deleted_by_name']} for r in rows]


def _state(db, show_id):
    """Everything the Estimate tab draws (read-only)."""
    show = _show_row(db, show_id)
    if not show:
        return None
    est = _est_row(db, show_id)
    s = {'id': show['id'], 'name': show['name'], 'venue': show['venue'] or '',
         'status': show['status'], 'tentative': bool(show['is_tentative']),
         'has_dates': bool(show['show_date'] or show['load_in_date'] or show['load_out_date']
                           or show['has_perf'])}
    s['can_confirm'] = bool(show['is_tentative'] and (show['status'] or 'active') == 'active'
                            and _d['tentative_can_manage'](db, show))
    out = {'show': s, 'estimate': None, 'lines': [], 'totals': totals([], 0),
           'can_edit': _can_write(), 'can_reopen': _can_write(),
           'can_assets': bool(_d['is_asset_authority']()),
           'kinds': KIND_LABELS, 'bases': BASIS_LABELS,
           'ot': {'threshold': _d['ot_threshold'], 'multiplier': _d['ot_multiplier']}}
    if est:
        who = None
        if est['locked_by']:
            u = db.execute("SELECT COALESCE(NULLIF(TRIM(display_name), ''), username) AS n "
                           "FROM users WHERE id = %s", (est['locked_by'],)).fetchone()
            who = u['n'] if u else None
        lines = _lines(db, show_id)
        out['estimate'] = {
            'id': est['id'], 'status': est['status'], 'days': est['days'] or 1,
            'contingency_pct': float(est['contingency_pct'] or 0), 'notes': est['notes'] or '',
            'rev': est['rev'] or 0, 'locked_at': _ts(est['locked_at']), 'locked_by': who,
            'locked_total': (float(est['locked_total']) if est['locked_total'] is not None else None),
            'rentals_copied_at': _ts(est['rentals_copied_at']),
            'gear_copied_at': _ts(est['gear_copied_at']),
            'updated_at': _ts(est['updated_at']),
            'basis_description': est['basis_description'] or ''}
        docs = _docs(db, show_id)
        out['documents'] = [d for d in docs if not d['removed']]
        out['documents_removed'] = [d for d in docs if d['removed']]
        out['basis'] = basis_of(bool(out['documents']), est['basis_description'])
        out['doc_limits'] = {'max_bytes': _d['upload_max'](), 'types': DOC_TYPES_TEXT}
        out['lines'] = lines
        out['totals'] = totals(lines, est['contingency_pct'])
        if est['status'] == 'locked' or s['has_dates']:
            out['current'] = _d['current_figures'](db, show_id)
    out.update(_budget_state(db, show_id, out.get('current')))
    return out


# ── Show budget (a production budget on a show) ─────────────────────────────

def _budget_row(db, show_id, lock=False):
    return db.execute(
        'SELECT *, updated_at::timestamptz AS updated_at FROM show_budgets '
        'WHERE show_id = %s' + (' FOR UPDATE' if lock else ''),
        (show_id,)).fetchone()


def _budget_out(db, b):
    who = None
    if b['updated_by']:
        u = db.execute("SELECT COALESCE(NULLIF(TRIM(display_name), ''), username) AS n "
                       "FROM users WHERE id = %s", (b['updated_by'],)).fetchone()
        who = u['n'] if u else None
    out = {k: (round(float(b[k]), 2) if b[k] is not None else None)
           for k in ('total',) + BUDGET_PARTS}
    out.update(id=b['id'], notes=b['notes'] or '',
               source=b['source'] if b['source'] in BUDGET_SOURCES else 'manual',
               rev=b['rev'] or 0, updated_at=_ts(b['updated_at']), updated_by=who)
    out['overall'] = overall(out)
    return out


def _budget_state(db, show_id, current=None):
    """{budget, progress, actual} for one show (read-only). `current` =
    current_figures already computed by the caller, else computed here only
    when the show has a budget."""
    b = _budget_row(db, show_id)
    if not b:
        return {'budget': None, 'progress': None, 'actual': None}
    bud = _budget_out(db, b)
    if current is None:
        current = _d['current_figures'](db, show_id)
    return {'budget': bud, 'progress': progress(bud, current), 'actual': current}


def _budget_amount(v, what):
    """A budget amount: blank → None (no budget for that part)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    return round(num(v, 0, BUDGET_MAX, what), 2)


def _budget_rev_check(b, data):
    """The rev the page saw vs the row (None = the page saw no budget)."""
    if 'rev' not in data:
        return
    seen = data.get('rev')
    if seen is None:
        if b is not None:
            raise Refuse('A different user set a budget for this show. The tab loaded it again.', 409)
        return
    try:
        seen = int(seen)
    except (TypeError, ValueError):
        seen = -1
    if b is None:
        raise Refuse('A user removed this budget. The tab loaded again.', 409)
    if seen != (b['rev'] or 0):
        raise Refuse('A different user changed this budget. The tab loaded it again.', 409)


def _budget_insert(db, show_id, vals, source, user_id):
    """INSERT a budget row (no conflict: None when one exists)."""
    return db.execute(
        'INSERT INTO show_budgets (show_id, total, labor, gear, rental, other, notes, source, '
        'created_by, updated_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) '
        'ON CONFLICT (show_id) DO NOTHING RETURNING id, rev',
        (show_id, vals.get('total'), vals.get('labor'), vals.get('gear'), vals.get('rental'),
         vals.get('other'), vals.get('notes') or '', source, user_id, user_id)).fetchone()


def _money_detail(vals):
    return ' '.join(f'{k}=' + ('-' if vals[k] is None else f'{vals[k]:.2f}')
                    for k in ('total',) + BUDGET_PARTS if k in vals)


def _estimate_budget_values(db, show_id, est=None):
    """The budget the show's estimate gives, or None without an estimate."""
    est = est or _est_row(db, show_id)
    if not est:
        return None
    lines = _lines(db, show_id)
    t = totals(lines, est['contingency_pct'])
    total = (est['locked_total'] if est['status'] == 'locked' and est['locked_total'] is not None
             else None)
    return budget_from_totals(t, total, {l['kind'] for l in lines})


def _refuse(e):
    return jsonify({'success': False, 'error': e.msg}), e.code


def _show_guard(show_id, write=False):
    """None, or the (response, code) refusing this request."""
    if not _d['can_access_show'](session['user_id'], show_id):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403
    if write and not _can_write():
        return jsonify({'success': False, 'error': 'Read-only access.'}), 403
    return None


def _touch(db, est_id):
    db.execute('UPDATE show_estimates SET rev = COALESCE(rev, 0) + 1, updated_by = %s, '
               'updated_at = CURRENT_TIMESTAMP WHERE id = %s', (session.get('user_id'), est_id))


def _write_start(db, show_id, data, need_draft=True, per_field=False):
    """Lock the estimate row and check the page's rev (`per_field`: a
    partial edit carrying `base` is checked field by field by the caller
    instead). Returns the row."""
    est = _est_row(db, show_id, lock=True)
    if not est:
        raise Refuse('This show has no estimate at this time.', 404)
    if per_field and isinstance(data.get('base'), dict):
        pass
    elif 'rev' in data and data.get('rev') is not None:
        try:
            seen = int(data.get('rev'))
        except (TypeError, ValueError):
            seen = -1
        if seen != (est['rev'] or 0):
            raise Refuse('A different user changed this estimate. The tab loaded it again.', 409)
    if need_draft and est['status'] != 'draft':
        raise Refuse('This estimate is locked. The show went live with these numbers.', 409)
    return est


def _respond_state(db, show_id, extra=None):
    st = _state(db, show_id)
    body = {'success': True, 'state': st}
    if extra:
        body.update(extra)
    return jsonify(body)


def _conflict(db, show_id, e):
    """A refusal that also carries the current state (409 redraws)."""
    db.rollback()
    body = {'success': False, 'error': e.msg}
    if e.code == 409:
        body['state'] = _state(db, show_id)
    return jsonify(body), e.code


# ── Public hooks for app.py ──────────────────────────────────────────────────

def lock(db, show_id, user_id, reason='confirmed'):
    """Lock a DRAFT estimate inside the caller's transaction (a tentative
    show's confirm, or "Lock estimate"). When the show has no budget yet and
    the estimate has lines, a budget is seeded from it (source 'estimate').
    Returns {'locked': bool, 'budget_id': id this call created or None,
    'budget_rev': its rev} — hand it to unlock_rollback() to undo."""
    info = {'locked': False, 'budget_id': None, 'budget_rev': None}
    est = db.execute("SELECT * FROM show_estimates "
                     "WHERE show_id = %s AND status = 'draft' FOR UPDATE", (show_id,)).fetchone()
    if not est:
        return info
    lines = _lines(db, show_id)
    t = totals(lines, est['contingency_pct'])
    tot = t['total']
    db.execute("UPDATE show_estimates SET status = 'locked', locked_at = CURRENT_TIMESTAMP, "
               "locked_by = %s, locked_total = %s, rev = COALESCE(rev, 0) + 1, "
               "updated_at = CURRENT_TIMESTAMP WHERE id = %s", (user_id, tot, est['id']))
    _audit(db, 'SHOW_ESTIMATE_LOCK', 'show_estimate', est['id'], show_id=show_id,
           before={'status': est['status'], 'locked_total': est['locked_total']},
           after={'status': 'locked', 'locked_total': tot, 'locked_by': user_id},
           detail=f'reason={reason} total={tot:.2f}')
    info['locked'] = True
    if lines:
        vals = budget_from_totals(t, tot, {l['kind'] for l in lines})
        row = _budget_insert(db, show_id, vals, 'estimate', user_id)
        if row:
            info['budget_id'], info['budget_rev'] = row['id'], row['rev'] or 0
            _audit(db, 'SHOW_BUDGET_FROM_ESTIMATE', 'show_budget', row['id'],
                   show_id=show_id, after=_snap(db, 'show_budgets', row['id']),
                   detail=f'reason={reason} ' + _money_detail(vals))
        else:
            # A budget seeded by an earlier lock (reopened, edited, locked
            # again) and never hand-edited since (an amount edit makes it
            # 'manual') follows the estimate's new numbers.
            b = _budget_row(db, show_id, lock=True)
            if b is not None and b['source'] == 'estimate' and any(
                    (None if b[k] is None else round(float(b[k]), 2)) != vals[k]
                    for k in ('total',) + BUDGET_PARTS):
                db.execute('UPDATE show_budgets SET total = %s, labor = %s, gear = %s, '
                           'rental = %s, other = %s, rev = COALESCE(rev, 0) + 1, updated_by = %s, '
                           'updated_at = CURRENT_TIMESTAMP WHERE id = %s',
                           (vals['total'], vals['labor'], vals['gear'], vals['rental'],
                            vals['other'], user_id, b['id']))
                info['budget_refreshed'] = b['id']
                _audit_save(db, 'SHOW_BUDGET_FROM_ESTIMATE', 'show_budget', b['id'],
                            show_id=show_id, before=dict(b),
                            after=_snap(db, 'show_budgets', b['id']),
                            detail=f'refreshed reason={reason} ' + _money_detail(vals))
    return info


def unlock_rollback(db, show_id, info=None):
    """A confirm that locked the estimate was rolled back (gear post-check):
    the show is tentative again, so is its estimate a draft again, and a
    budget that lock() itself seeded goes (unless someone edited it since).
    `info` = what lock() returned (None = the pre-budget call: unlock only)."""
    if info is None or info.get('locked'):
        r = db.execute("UPDATE show_estimates SET status = 'draft', locked_at = NULL, "
                       "locked_by = NULL, locked_total = NULL, rev = COALESCE(rev, 0) + 1 "
                       "WHERE show_id = %s AND status = 'locked' RETURNING id", (show_id,)).fetchone()
        if r:
            _audit(db, 'SHOW_ESTIMATE_UNLOCK', 'show_estimate', r['id'], show_id=show_id,
                   before={'status': 'locked'}, after={'status': 'draft', 'locked_total': None},
                   detail='confirm rolled back: the show is tentative again')
    if info and info.get('budget_id'):
        gone = _snap(db, 'show_budgets', info['budget_id'])
        r = db.execute("DELETE FROM show_budgets WHERE id = %s AND show_id = %s "
                       "AND COALESCE(rev, 0) = %s AND source = 'estimate' RETURNING id",
                       (info['budget_id'], show_id, info.get('budget_rev') or 0)).fetchone()
        if r:
            _audit(db, 'SHOW_BUDGET_DELETE', 'show_budget', r['id'], show_id=show_id,
                   before=gone, detail='confirm rolled back: the budget it seeded is removed')


def create_for_new_show(db, show_id, user_id):
    """The New Show form's "Start with a cost estimate" (caller commits)."""
    db.execute('INSERT INTO show_estimates (show_id, created_by, updated_by) VALUES (%s, %s, %s) '
               'ON CONFLICT (show_id) DO NOTHING', (show_id, user_id, user_id))


def on_show_merge(db, keeper_id, source_id):
    """A merge keeps the keeper's estimate and budget; the duplicate's move
    over only when the keeper has none (else they go with the duplicate)."""
    if not db.execute('SELECT 1 FROM show_estimates WHERE show_id = %s', (keeper_id,)).fetchone():
        db.execute('UPDATE show_estimates SET show_id = %s WHERE show_id = %s',
                   (keeper_id, source_id))
        db.execute('UPDATE show_estimate_lines SET show_id = %s WHERE show_id = %s',
                   (keeper_id, source_id))
        # What it was built from goes with it (live riders stay live).
        db.execute('UPDATE estimate_documents SET show_id = %s WHERE show_id = %s',
                   (keeper_id, source_id))
    else:
        # The keeper keeps its own estimate, so the duplicate's riders must
        # not become its basis — but they are never destroyed either (the
        # purge's FK cascade would take them): archive them, then move them
        # to the keeper, where they are listed under "Removed".
        _archive_live_docs(db, source_id, session.get('user_id') if has_request_context() else None)
        db.execute('UPDATE estimate_documents SET show_id = %s WHERE show_id = %s',
                   (keeper_id, source_id))
    if not db.execute('SELECT 1 FROM show_budgets WHERE show_id = %s', (keeper_id,)).fetchone():
        db.execute('UPDATE show_budgets SET show_id = %s WHERE show_id = %s',
                   (keeper_id, source_id))


# ── Show estimate routes ─────────────────────────────────────────────────────

def _estimate_get(show_id):
    g = _show_guard(show_id)
    if g:
        return g
    db = _db()
    try:
        st = _state(db, show_id)
    finally:
        db.close()
    if st is None:
        abort(404)
    return jsonify(st)


def _estimate_create(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            days = num(data.get('days'), 1, DAYS_MAX, 'Days', integer=True, blank=1)
        except Refuse as e:
            return _refuse(e)
        if not _show_row(db, show_id):
            abort(404)
        row = db.execute(
            'INSERT INTO show_estimates (show_id, days, created_by, updated_by) '
            'VALUES (%s, %s, %s, %s) ON CONFLICT (show_id) DO NOTHING RETURNING id',
            (show_id, days, session['user_id'], session['user_id'])).fetchone()
        if row:
            _audit(db, 'SHOW_ESTIMATE_CREATE', 'show_estimate', row['id'], show_id=show_id,
                   after=_snap(db, 'show_estimates', row['id']))
        else:
            cur = _est_row(db, show_id)
            _audit(db, 'SHOW_ESTIMATE_CREATE', 'show_estimate', cur['id'] if cur else None,
                   show_id=show_id, no_change=True, detail='the show already had an estimate')
        db.commit()
        if row:
            _log(f'SHOW_ESTIMATE_CREATE show_id={show_id} id={row["id"]} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


# Header fields a PUT /estimate may change (each checked against its own base).
_HEAD_KEYS = ('days', 'contingency_pct', 'notes', 'basis_description')


def _estimate_update(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data, per_field=data.get('apply_days') is not True)
            _base_check(est, data, _HEAD_KEYS, 'estimate')
            audit_before = {k: est[k] for k in _HEAD_KEYS}
            line_days_old, line_days_new = {}, {}
            sets, params = [], []
            if 'days' in data:
                sets.append('days = %s')
                params.append(num(data['days'], 1, DAYS_MAX, 'Days', integer=True))
            if 'contingency_pct' in data:
                sets.append('contingency_pct = %s')
                params.append(num(data['contingency_pct'], 0, CONTINGENCY_MAX, 'Contingency %',
                                  blank=0))
            if 'notes' in data:
                sets.append('notes = %s')
                params.append(text(data['notes'], LIMITS['notes'], 'Notes'))
            if 'basis_description' in data:
                # What the estimate was built against when there is no tech
                # rider (3.95.0). Kept as typed (line breaks too).
                sets.append('basis_description = %s')
                params.append(text(data['basis_description'], BASIS_DESC_MAX,
                                   'The show description'))
            if sets:
                params.append(est['id'])
                db.execute(f"UPDATE show_estimates SET {', '.join(sets)} WHERE id = %s", params)
            # "Use these days on every line": the duration typed once.
            if data.get('apply_days') is True:
                d = num(data.get('days', est['days']), 1, DAYS_MAX, 'Days', integer=True)
                for l in _lines(db, show_id):
                    if int(l['days'] or 1) != d:
                        line_days_old[str(l['id'])] = l['days']
                        line_days_new[str(l['id'])] = d
                    l['days'] = d
                    amt, _ot = _amount(l)
                    db.execute('UPDATE show_estimate_lines SET days = %s, amount = %s WHERE id = %s',
                               (d, amt, l['id']))
            _touch(db, est['id'])
            now = _est_row(db, show_id)
            # "Use these days on every line" lists each line whose days moved.
            _audit_save(db, 'SHOW_ESTIMATE_EDIT', 'show_estimate', est['id'], show_id=show_id,
                        before=dict(audit_before, line_days=line_days_old),
                        after=dict({k: now[k] for k in _HEAD_KEYS},
                                   line_days=line_days_new),
                        detail=(f'days applied to {len(line_days_new)} line(s)'
                                if data.get('apply_days') is True else None))
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_delete(show_id):
    """Discard a DRAFT estimate (a locked one is the quote of record)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
        except Refuse as e:
            return _conflict(db, show_id, e)
        gone = _snap(db, 'show_estimates', est['id']) or {}
        gone['lines'] = [dict(r) for r in db.execute(
            'SELECT * FROM show_estimate_lines WHERE estimate_id = %s ORDER BY id',
            (est['id'],)).fetchall()]
        # Riders are per show, not per estimate: archive the live ones so a
        # later estimate never reads as built from them (kept, downloadable
        # under "Removed").
        riders = _archive_live_docs(db, show_id, session['user_id'])
        gone['riders_archived'] = riders
        db.execute('DELETE FROM show_estimates WHERE id = %s', (est['id'],))
        _audit(db, 'SHOW_ESTIMATE_DELETE', 'show_estimate', est['id'], show_id=show_id,
               before=gone, detail=f"draft discarded with {len(gone['lines'])} line(s)"
                                   + (f', {len(riders)} rider file(s) archived' if riders else ''))
        db.commit()
        _log(f'SHOW_ESTIMATE_DELETE show_id={show_id} id={est["id"]} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _insert_line(db, show_id, est_id, l):
    """INSERT one line; returns its id."""
    amt, _ot = _amount(l)
    pos = db.execute('SELECT COALESCE(MAX(sort_order), 0) + 1 AS n FROM show_estimate_lines '
                     'WHERE show_id = %s', (show_id,)).fetchone()['n']
    return db.execute(
        'INSERT INTO show_estimate_lines (show_id, estimate_id, kind, section, label, '
        'asset_type_id, source_id, vendor, quantity, hours, days, rate, weekly_rate, rate_basis, '
        'amount, note, source_ref, sort_order) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '
        '%s, %s, %s, %s, %s, %s, %s) RETURNING id',
        (show_id, est_id, l['kind'], l.get('section') or '', l['label'],
         l.get('asset_type_id'), l.get('source_id'), l.get('vendor') or '', l['quantity'],
         l.get('hours'), l['days'], l['rate'], l.get('weekly_rate'), l['rate_basis'], amt,
         l.get('note') or '', l.get('source_ref') or '', pos)).fetchone()['id']


# A page loaded before 3.102.0 sends an hourly rate; read as a flat fee it
# would be a wrong price, so it is refused.
_OLD_LABOR_PAGE = ('Labor on an estimate is a flat fee now. Load this page again. Then add the '
                   'external labor.')


def _new_lines(db, data, est):
    """The lines one add request makes: an external labor item, an external rental
    from the catalog, an in-house catalog item or one custom line."""
    days = num(data.get('days'), 1, DAYS_MAX, 'Days', integer=True, blank=est['days'] or 1)
    if data.get('block_id') is not None:
        if 'hours' in data or 'multiplier' in data:
            raise Refuse(_OLD_LABOR_PAGE, 409)
        bid = num(data['block_id'], 1, 2**31 - 1, 'External labor', integer=True)
        blk = db.execute('SELECT * FROM estimate_labor_blocks WHERE id = %s', (bid,)).fetchone()
        if not blk:
            raise Refuse('A user deleted that external labor item.', 404)
        # A COPY: a later edit of the item never changes the estimate.
        return [{'kind': 'labor', 'source_id': bid, 'label': blk['name'],
                 'vendor': blk['vendor'] or '', 'note': blk['notes'] or '',
                 'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
                 'days': days, 'rate': num(data.get('rate'), 0, RATE_MAX, 'Flat fee',
                                           blank=blk['flat_fee']),
                 'rate_basis': 'flat'}]
    if data.get('rental_type_id') is not None:
        # An external rental from the Asset Manager's catalog: a COPY (name,
        # vendor, rate, basis, description) — no FK, a later catalog edit
        # never changes the estimate. The dep applies the catalog's rules
        # (live, not a heading, hidden only for asset authority).
        tid = num(data['rental_type_id'], 1, 2**31 - 1, 'External rental', integer=True)
        t = next((x for x in _d['external_catalog'](db) if x['id'] == tid), None)
        if not t:
            raise Refuse('Select the external rental from the catalog.', 404)
        return [{'kind': 'rental', 'asset_type_id': tid, 'label': t['name'],
                 'vendor': (t['vendor'] or '')[:LIMITS['vendor']],
                 'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
                 'days': days, 'rate': float(t['rate'] or 0),
                 'rate_basis': t['rate_basis'] if t['rate_basis'] in BASES else 'flat',
                 'note': (t['description'] or '')[:LIMITS['note']]}]
    if data.get('asset_type_id') is not None:
        tid = num(data['asset_type_id'], 1, 2**31 - 1, 'Item', integer=True)
        if _d['is_external_type'](db, tid):
            raise Refuse('That is an external rental. Add it as an External rental.')
        t = db.execute('SELECT id, name, rental_cost, weekly_rate, '
                       "COALESCE(description, '') AS notes, "
                       'COALESCE(is_consumable, 0) AS consumable, '
                       'COALESCE(hide_from_pm, 0) AS hidden, COALESCE(is_retired, 0) AS retired '
                       'FROM asset_types WHERE id = %s', (tid,)).fetchone()
        if not t or t['retired'] or (t['hidden'] and not _d['is_asset_authority']()):
            raise Refuse('Select the item from the catalog.', 404)
        return [{'kind': 'gear', 'asset_type_id': tid, 'label': t['name'],
                 'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
                 'days': days, 'rate': float(t['rental_cost'] or 0),
                 'weekly_rate': float(t['weekly_rate'] or 0),
                 'rate_basis': 'consumable' if t['consumable'] else 'card',
                 'note': (t['notes'] or '')[:LIMITS['note']]}]
    kind = data.get('kind')
    if kind not in KINDS:
        raise Refuse('Select what kind of line this is.')
    l = {'kind': kind, 'label': text(data.get('label'), LIMITS['label'], 'Description',
                                     required=True),
         'vendor': text(data.get('vendor'), LIMITS['vendor'], 'Vendor'),
         'quantity': num(data.get('quantity'), 0, QTY_MAX, 'Quantity', integer=True, blank=1),
         'days': days, 'note': text(data.get('note'), LIMITS['note'], 'Note')}
    if kind == 'labor':
        if 'hours' in data or 'position_id' in data:
            raise Refuse(_OLD_LABOR_PAGE, 409)
        l['rate'] = num(data.get('rate'), 0, RATE_MAX, 'Flat fee')
        l['rate_basis'] = 'flat'
    else:
        l['rate'] = num(data.get('rate'), 0, RATE_MAX, 'Rate')
        basis = data.get('rate_basis') or 'flat'
        if basis not in BASES:
            raise Refuse('Select flat, per day or per week.')
        l['rate_basis'] = basis
    return [l]


def _lines_add(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
            new = _new_lines(db, data, est)
            n = db.execute('SELECT COUNT(*) AS n FROM show_estimate_lines WHERE show_id = %s',
                           (show_id,)).fetchone()['n']
            if n + len(new) > LIMITS['lines']:
                raise Refuse(f'An estimate can have a maximum of {LIMITS["lines"]} lines.')
            for l in new:
                new_id = _insert_line(db, show_id, est['id'], l)
                _audit(db, 'SHOW_ESTIMATE_LINE_ADD', 'show_estimate_line', new_id,
                       show_id=show_id, after=_snap(db, 'show_estimate_lines', new_id),
                       detail=_line_label(l))
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        _log(f'SHOW_ESTIMATE_LINES_ADD show_id={show_id} count={len(new)} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _line_update(show_id, lid):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data, per_field=True)
            r = db.execute('SELECT * FROM show_estimate_lines WHERE id = %s AND show_id = %s',
                           (lid, show_id)).fetchone()
            if not r:
                raise Refuse('A user removed that line. The estimate loaded again.', 409)
            _base_check(r, data, ('label', 'vendor', 'note', 'section', 'quantity', 'days',
                                  'hours', 'rate', 'weekly_rate', 'rate_basis'), 'line')
            l = dict(r)
            if 'label' in data:
                l['label'] = text(data['label'], LIMITS['label'], 'Description', required=True)
            if 'vendor' in data:
                l['vendor'] = text(data['vendor'], LIMITS['vendor'], 'Vendor')
            if 'note' in data:
                l['note'] = text(data['note'], LIMITS['note'], 'Note')
            if 'section' in data:
                l['section'] = text(data['section'], LIMITS['label'], 'Group')
            if 'quantity' in data:
                l['quantity'] = num(data['quantity'], 0, QTY_MAX, 'Quantity', integer=True)
            if 'days' in data:
                l['days'] = num(data['days'], 1, DAYS_MAX, 'Days', integer=True)
            if 'hours' in data and l['rate_basis'] == 'hour':
                l['hours'] = num(data['hours'], 0.25, HOURS_MAX, 'Hours per day')
            if 'rate' in data:
                l['rate'] = num(data['rate'], 0, RATE_MAX, 'Rate')
            if 'weekly_rate' in data and l['rate_basis'] == 'card':
                l['weekly_rate'] = num(data['weekly_rate'], 0, RATE_MAX, 'Weekly rate', blank=0)
            if 'rate_basis' in data and l['kind'] != 'labor' and l['rate_basis'] in BASES:
                if data['rate_basis'] not in BASES:
                    raise Refuse('Select flat, per day or per week.')
                l['rate_basis'] = data['rate_basis']
            amt, _ot = _amount(l)
            db.execute(
                'UPDATE show_estimate_lines SET label = %s, vendor = %s, note = %s, section = %s, '
                'quantity = %s, days = %s, hours = %s, rate = %s, weekly_rate = %s, '
                'rate_basis = %s, amount = %s WHERE id = %s',
                (l['label'], l['vendor'] or '', l['note'] or '', l['section'] or '', l['quantity'],
                 l['days'], l['hours'], l['rate'], l['weekly_rate'], l['rate_basis'], amt, lid))
            _audit_save(db, 'SHOW_ESTIMATE_LINE_EDIT', 'show_estimate_line', lid, show_id=show_id,
                        before=dict(r), after=_snap(db, 'show_estimate_lines', lid),
                        detail=_line_label(dict(r)))
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        return _respond_state(db, show_id)
    finally:
        db.close()


def _line_delete(show_id, lid):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data)
            if data.get('section') is not None:     # a whole labor block
                sec = text(data['section'], LIMITS['label'], 'Group')
                gone = db.execute("DELETE FROM show_estimate_lines WHERE show_id = %s "
                                  "AND kind = 'labor' AND section = %s RETURNING *",
                                  (show_id, sec)).fetchall()
            else:
                gone = db.execute('DELETE FROM show_estimate_lines WHERE id = %s AND show_id = %s '
                                  'RETURNING *', (lid, show_id)).fetchall()
            for r in gone:      # the full line as it was, one row each
                _audit(db, 'SHOW_ESTIMATE_LINE_DELETE', 'show_estimate_line', r['id'],
                       show_id=show_id, before=dict(r), detail=_line_label(dict(r)))
            _touch(db, est['id'])
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_lock(show_id):
    """Lock an ORDINARY show's estimate (a tentative show locks by going
    live: the confirm route)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            _write_start(db, show_id, data)
            show = _show_row(db, show_id)
            if show['is_tentative']:
                raise Refuse('To lock the estimate, make the show live (confirm it).', 409)
            info = lock(db, show_id, session['user_id'], reason='manual')
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        _log(f'SHOW_ESTIMATE_LOCK show_id={show_id} reason=manual by={_user()}')
        if info['budget_id']:
            _log(f'SHOW_BUDGET_FROM_ESTIMATE show_id={show_id} id={info["budget_id"]} '
                 f'reason=manual by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _estimate_reopen(show_id):
    """Back to draft (a mistake at lock time)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data, need_draft=False)
            if est['status'] != 'locked':
                raise Refuse('This estimate is not locked.', 409)
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.execute("UPDATE show_estimates SET status = 'draft', locked_at = NULL, locked_by = NULL, "
                   "locked_total = NULL WHERE id = %s", (est['id'],))
        _touch(db, est['id'])
        _audit(db, 'SHOW_ESTIMATE_REOPEN', 'show_estimate', est['id'], show_id=show_id,
               before={'status': est['status'], 'locked_total': est['locked_total'],
                       'locked_by': est['locked_by'], 'locked_at': est['locked_at']},
               after={'status': 'draft', 'locked_total': None, 'locked_by': None,
                      'locked_at': None})
        db.commit()
        _log(f'SHOW_ESTIMATE_REOPEN show_id={show_id} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _copy_gear(show_id):
    """Once, after the lock: CLAIM copying the in-house gear lines (catalog
    gear with an asset type) to the show's real gear list (3.95.0, the
    owner's call). Only the claim happens here — `gear_copied_at` is set
    under the estimate row lock so two presses can't both copy — and the
    lines come back for the BROWSER to add one by one through the ordinary
    Assets-tab add (POST /shows/<id>/assets: the show's rental window,
    availability, pricing, asset approval). There is never a second,
    server-side booking path. External-rental lines are never copied: an
    external rental on a show is always the real vendor PDF.
    `{release: <claim>}` undoes a claim that added nothing."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            est = _write_start(db, show_id, data, need_draft=False)
            if est['status'] != 'locked':
                raise Refuse('Lock the estimate (go live) first.', 409)
            rel = data.get('release')
            if rel is not None:
                cur = _ts(est['gear_copied_at'])
                if not cur or str(rel) != cur:
                    raise Refuse('Nothing to undo.', 409)
                db.execute('UPDATE show_estimates SET gear_copied_at = NULL WHERE id = %s', (est['id'],))
                _touch(db, est['id'])
                _audit(db, 'SHOW_ESTIMATE_GEAR_COPY', 'show_estimate', est['id'], show_id=show_id,
                       before={'gear_copied_at': cur}, after={'gear_copied_at': None},
                       detail='no gear line could be added — copy released')
                db.commit()
                _log(f'SHOW_ESTIMATE_GEAR_COPY_RELEASE show_id={show_id} by={_user()}')
                return _respond_state(db, show_id)
            if est['gear_copied_at']:
                raise Refuse('The assets were copied to the Assets tab before.', 409)
            gear = [l for l in _lines(db, show_id) if l['kind'] == 'gear' and l['asset_type_id']]
            if not gear:
                raise Refuse('This estimate has no in-house asset lines.')
        except Refuse as e:
            return _conflict(db, show_id, e)
        row = db.execute('UPDATE show_estimates SET gear_copied_at = CURRENT_TIMESTAMP '
                         'WHERE id = %s RETURNING gear_copied_at::timestamptz AS gear_copied_at',
                         (est['id'],)).fetchone()
        _touch(db, est['id'])
        claim = _ts(row['gear_copied_at'])
        _audit(db, 'SHOW_ESTIMATE_GEAR_COPY', 'show_estimate', est['id'], show_id=show_id,
               before={'gear_copied_at': None}, after={'gear_copied_at': claim},
               detail=f'lines={len(gear)} (each added through the Assets tab, logged there)')
        db.commit()
        _log(f'SHOW_ESTIMATE_GEAR_COPY show_id={show_id} lines={len(gear)} by={_user()}')
        out = [{'line_id': l['id'], 'asset_type_id': l['asset_type_id'], 'label': l['label'],
                'quantity': max(1, int(round(float(l['quantity'] or 1))))} for l in gear]
        return _respond_state(db, show_id, {'claim': claim, 'gear': out})
    finally:
        db.close()


def _estimate_pdf(show_id):
    if not _d['can_access_show'](session['user_id'], show_id):
        abort(403)
    db = _db()
    try:
        st = _state(db, show_id)
        if st is None or not st['estimate']:
            abort(404)
        venue = st['show']['venue']
        logo = _d['get_logo_for_venue'](db, venue)
        colors = _d['get_venue_pdf_colors'](db, venue)
    finally:
        db.close()
    groups = []
    for k in KINDS:
        ls = [l for l in st['lines'] if l['kind'] == k]
        if ls:
            groups.append({'key': k, 'label': KIND_LABELS[k], 'lines': ls,
                           'total': st['totals'][k]})
    html = render_template('pdf/show_estimate_pdf.html', st=st, groups=groups, logo_data=logo,
                           pdf_colors=colors, bases=BASIS_LABELS,
                           generated_date=date.today().isoformat())
    from weasyprint import HTML as WP_HTML
    pdf = WP_HTML(string=html, base_url=request.host_url).write_pdf(
        font_config=_d['pdf_font_config']())
    from flask import make_response
    resp = make_response(pdf)
    resp.headers['Content-Type'] = 'application/pdf'
    name = ''.join(c if c.isalnum() or c in '-_' else '_' for c in st['show']['name'])[:80]
    resp.headers['Content-Disposition'] = _d['safe_content_disposition'](
        f'Estimate_{name or show_id}.pdf')
    _log(f'SHOW_ESTIMATE_PDF show_id={show_id} by={_user()}')
    return resp



# ── What the estimate was built from: rider documents (3.95.0) ──────────────
# The show's tech rider (and its revisions), file_store kind
# 'estimate_files'. Upload is three steps with no transaction open across S3:
# check the request (short read, closed) → upload the bytes to S3 under a key
# unique to this upload → ONE transaction that re-checks the estimate (row
# lock: exists, still a draft) and inserts the row. A refused or failed
# insert deletes the object it just uploaded. Remove = ARCHIVE (deleted_at /
# deleted_by, a DB copy gzipped in place, the S3 object KEPT) — these record
# what the estimate was built against, so nothing here destroys a file.

def _doc_check(f):
    """(data, name, mime) for an accepted upload, else Refuse."""
    import project_docs as _pd
    max_size = int(_d['upload_max']())
    data = f.read(max_size + 1)
    if len(data) > max_size:
        raise Refuse(f'File too large (max {max_size // (1024 * 1024)} MB).', 413)
    if not data:
        raise Refuse('The file is empty.')
    name = (secure_filename(f.filename or '') or 'rider')[:200]
    mime = (_pd.sniff(data, f.filename or name, f.mimetype or '') or {}).get('mime') or ''
    if mime not in DOC_MIMES:
        raise Refuse(f'The system does not accept that file type. Upload {DOC_TYPES_TEXT}.')
    return data, name, mime


def _doc_estimate(db, show_id, lock=False):
    """The estimate row a rider write needs (exists, still a draft)."""
    est = _est_row(db, show_id, lock=lock)
    if not est:
        raise Refuse('Start the estimate first. Then attach the rider.', 404)
    if est['status'] != 'draft':
        raise Refuse('This estimate is locked. Thus, you cannot change the items it was built from. '
                     'Reopen it first.', 409)
    return est


def _doc_meta(db, did):
    """The audit image of a rider row: metadata only, never bytes."""
    r = db.execute('SELECT id, show_id, file_name, mime_type, file_size, content_sha256, s3_key, '
                   'uploaded_by, uploaded_at, deleted_at, deleted_by '
                   'FROM estimate_documents WHERE id = %s', (did,)).fetchone()
    return dict(r) if r else None


def _s3_delete(key, show_id, why):
    try:
        _d['s3_storage'].delete_file(key)
    except Exception as e:
        _d['syslog_logger'].error(f'S3_DELETE_FAILED table=estimate_documents show_id={show_id} '
                                  f'reason={why} error={type(e).__name__}')


def _archive_live_docs(db, show_id, uid):
    """Archive every live rider of a show (gzip a DB copy in place, keep
    S3). Caller holds the transaction and commits. Returns [{id, file_name}]
    of the rows archived (metadata only)."""
    rows = db.execute('SELECT id, file_name, is_compressed, (file_data IS NOT NULL) AS in_db '
                      'FROM estimate_documents '
                      'WHERE show_id = %s AND deleted_at IS NULL ORDER BY id FOR UPDATE',
                      (show_id,)).fetchall()
    for r in rows:
        if r['in_db'] and not r['is_compressed']:
            # One file in memory at a time (3.101.0).
            raw = bytes(db.execute('SELECT file_data FROM estimate_documents WHERE id = %s',
                                   (r['id'],)).fetchone()['file_data'])
            packed = gzip.compress(raw)
            if len(packed) < len(raw):
                db.execute('UPDATE estimate_documents SET file_data = %s, is_compressed = 1 '
                           'WHERE id = %s', (packed, r['id']))
            del raw, packed
    if rows:
        db.execute('UPDATE estimate_documents SET deleted_at = CURRENT_TIMESTAMP, '
                   'deleted_by = %s WHERE show_id = %s AND deleted_at IS NULL',
                   (uid, show_id))
    return [{'id': r['id'], 'file_name': r['file_name']} for r in rows]


def _doc_upload(show_id):
    g = _show_guard(show_id, write=True)
    if g:
        return g
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify({'success': False, 'error': 'Select a file to attach.'}), 400
    try:
        data, name, mime = _doc_check(f)
    except Refuse as e:
        return _refuse(e)
    # 1. Cheap pre-check (no lock, closed again before any S3 work).
    db = _db()
    try:
        try:
            _doc_estimate(db, show_id)
        except Refuse as e:
            return _conflict(db, show_id, e)
    finally:
        db.close()
    # 2. S3 with nothing open. The key is unique to this upload.
    fs, s3 = _d['file_store'], _d['s3_storage']
    sha = fs.sha256_hex(data)
    s3_key = None
    if s3.is_configured():
        key = f'estimate-docs/{show_id}/{sha[:12]}-{secrets.token_hex(4)}/{name}'
        try:
            s3.upload_file(key, data, mime)
            s3_key = key
        except Exception as e:
            _d['syslog_logger'].warning(f'S3_UPLOAD_FAILED table=estimate_documents '
                                        f'show_id={show_id} error={type(e).__name__}')
    # 3. One short transaction: re-check under the estimate row lock, insert.
    blob = data if (s3_key is None or fs.keep_db_copy()) else None
    db = _db()
    try:
        try:
            est = _doc_estimate(db, show_id, lock=True)
            n = db.execute('SELECT COUNT(*) AS n FROM estimate_documents WHERE show_id = %s',
                           (show_id,)).fetchone()['n']
            if n >= DOCS_MAX:
                raise Refuse(f'This show has the maximum of {DOCS_MAX} rider files.')
            did = db.execute(
                'INSERT INTO estimate_documents (show_id, file_name, mime_type, file_size, '
                'file_data, s3_key, content_sha256, uploaded_by) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
                (show_id, name, mime, len(data), blob, s3_key, sha,
                 session['user_id'])).fetchone()['id']
            _audit(db, 'ESTIMATE_DOC_UPLOAD', 'estimate_document', did, show_id=show_id,
                   after=_doc_meta(db, did),
                   detail=f'{name} · {len(data):,} bytes (estimate #{est["id"]})')
            db.commit()
        except Refuse as e:
            if s3_key:
                _s3_delete(s3_key, show_id, 'refused')
            return _conflict(db, show_id, e)
        except Exception:
            db.rollback()
            if s3_key:
                _s3_delete(s3_key, show_id, 'insert_failed')
            raise
        _log(f'ESTIMATE_DOC_UPLOAD show_id={show_id} id={did} bytes={len(data)} '
             f"store={'s3' if s3_key else 'db'} by={_user()}")
        return _respond_state(db, show_id)
    finally:
        db.close()


def _doc_archive(show_id, did):
    """Remove a rider from the estimate = archive it (never destroyed)."""
    g = _show_guard(show_id, write=True)
    if g:
        return g
    db = _db()
    try:
        try:
            _doc_estimate(db, show_id, lock=True)
            row = db.execute('SELECT id, file_name, file_data, is_compressed, deleted_at '
                             'FROM estimate_documents WHERE id = %s AND show_id = %s FOR UPDATE',
                             (did, show_id)).fetchone()
            if not row:
                raise Refuse('That file is not on this estimate at this time. The tab '
                             'loaded again.', 409)
            if row['deleted_at'] is not None:
                raise Refuse('A user removed that file before. The tab loaded again.', 409)
        except Refuse as e:
            return _conflict(db, show_id, e)
        before = _doc_meta(db, did)
        if row['file_data'] is not None and not row['is_compressed']:
            raw = bytes(row['file_data'])
            packed = gzip.compress(raw)
            if len(packed) < len(raw):
                db.execute('UPDATE estimate_documents SET file_data = %s, is_compressed = 1 '
                           'WHERE id = %s', (packed, did))
        db.execute('UPDATE estimate_documents SET deleted_at = CURRENT_TIMESTAMP, '
                   'deleted_by = %s WHERE id = %s', (session['user_id'], did))
        # An edit of the row (3.94.0 rule): only the fields that changed,
        # old → new; the file is named in the detail (metadata, never bytes).
        _audit_save(db, 'ESTIMATE_DOC_ARCHIVE', 'estimate_document', did, show_id=show_id,
                    before=before, after=_doc_meta(db, did),
                    detail=f"{row['file_name'] or 'rider'} · {before.get('file_size') or 0:,} bytes · "
                           f"sha256 {(before.get('content_sha256') or '')[:12]} removed (archived, kept)")
        db.commit()
        _log(f'ESTIMATE_DOC_ARCHIVE show_id={show_id} id={did} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _doc_download(show_id, did):
    """A rider, live or removed — always as an attachment (never rendered)."""
    if not _d['can_access_show'](session['user_id'], show_id):
        abort(403)
    fs = _d['file_store']
    db = _db()
    try:
        row = db.execute(
            f"SELECT id, s3_key, file_name, mime_type, is_compressed, "
            f"{fs.in_db_col('estimate_files')} FROM estimate_documents "
            "WHERE id = %s AND show_id = %s", (did, show_id)).fetchone()
    finally:
        db.close()
    if not row:
        abort(404)
    try:
        data = fs.read_bytes('estimate_files', row)
    except fs.FileMissing:
        abort(404)
    except fs.FileUnavailable as e:
        _d['syslog_logger'].error(f'ESTIMATE_DOC_DOWNLOAD_FAILED show_id={show_id} id={did} '
                                  f'error={type(e).__name__}')
        abort(503)
    mime = (row['mime_type'] or '').lower()
    resp = make_response(data)
    resp.headers['Content-Type'] = mime if mime in DOC_MIMES else 'application/octet-stream'
    resp.headers['Content-Disposition'] = _d['safe_content_disposition'](
        row['file_name'] or 'rider', inline=False)
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


# ── Show budget routes ───────────────────────────────────────────────────────

def _budget_guard(show_id, write=False):
    if session.get('is_document_viewer'):
        return jsonify({'success': False, 'error': 'Access denied.'}), 403
    return _show_guard(show_id, write)


def _budget_get(show_id):
    g = _budget_guard(show_id)
    if g:
        return g
    db = _db()
    try:
        if not _show_row(db, show_id):
            abort(404)
        out = _budget_state(db, show_id)
        out['can_edit'] = _can_write()
        out['labels'] = BUDGET_LABELS
        return jsonify(out)
    finally:
        db.close()


def _budget_put(show_id):
    """Partial: only the keys present (amounts: blank = clear). Creates the
    row when the show has none. Changing an amount makes the source 'manual'."""
    g = _budget_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            if not _show_row(db, show_id):
                raise Refuse('Show not found.', 404)
            b = _budget_row(db, show_id, lock=True)
            if b is not None and isinstance(data.get('base'), dict):
                _base_check(b, data, ('total', 'notes') + BUDGET_PARTS, 'budget')
            else:
                _budget_rev_check(b, data)
            _bkeys = ('total',) + BUDGET_PARTS + ('notes', 'source')
            vals = {}
            for k in ('total',) + BUDGET_PARTS:
                if k in data:
                    vals[k] = _budget_amount(data[k], BUDGET_LABELS[k])
            notes = None
            if 'notes' in data:
                notes = text(data['notes'], BUDGET_NOTES_MAX, 'Notes')
            uid = session['user_id']
            if b is None:
                row = _budget_insert(db, show_id, dict(vals, notes=notes or ''), 'manual', uid)
                if not row:
                    raise Refuse('A different user set a budget for this show. The tab loaded it again.',
                                 409)
                bid, changed = row['id'], vals
                verb = 'created'
            else:
                bid = b['id']
                changed = {k: v for k, v in vals.items()
                           if (None if b[k] is None else round(float(b[k]), 2)) != v}
                sets, params = [], []
                for k, v in changed.items():
                    sets.append(f'{k} = %s')
                    params.append(v)
                if changed:
                    sets.append("source = 'manual'")
                if notes is not None and notes != (b['notes'] or ''):
                    sets.append('notes = %s')
                    params.append(notes)
                if not sets:
                    db.rollback()
                    # Nothing changed — still on record (3.94.0).
                    _audit(db, 'SHOW_BUDGET_SET', 'show_budget', bid, show_id=show_id,
                           no_change=True)
                    db.commit()
                    return _respond_state(db, show_id, {'unchanged': True})
                db.execute(f"UPDATE show_budgets SET {', '.join(sets)}, rev = COALESCE(rev, 0) + 1, "
                           "updated_by = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s",
                           params + [uid, bid])
                verb = 'edited'
            detail = verb + (' ' + _money_detail(changed) if changed else '') + \
                (' notes' if notes is not None and (b is None or notes != (b['notes'] or '')) else '')
            if b is None:
                _audit(db, 'SHOW_BUDGET_SET', 'show_budget', bid, show_id=show_id,
                       after=_snap(db, 'show_budgets', bid), detail=detail.strip())
            else:
                _audit_save(db, 'SHOW_BUDGET_SET', 'show_budget', bid, show_id=show_id,
                            before={k: b[k] for k in _bkeys},
                            after=_snap(db, 'show_budgets', bid), keys=_bkeys,
                            detail=detail.strip())
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        _log(f'SHOW_BUDGET_SET show_id={show_id} id={bid} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _budget_delete(show_id):
    g = _budget_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            b = _budget_row(db, show_id, lock=True)
            if b is None:
                raise Refuse('This show has no budget. The tab loaded again.', 409)
            _budget_rev_check(b, data)
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.execute('DELETE FROM show_budgets WHERE id = %s', (b['id'],))
        _audit(db, 'SHOW_BUDGET_DELETE', 'show_budget', b['id'], show_id=show_id, before=dict(b),
                        detail=_money_detail({k: (None if b[k] is None else float(b[k]))
                                              for k in ('total',) + BUDGET_PARTS}))
        db.commit()
        _log(f'SHOW_BUDGET_DELETE show_id={show_id} id={b["id"]} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


def _budget_from_estimate(show_id):
    """Copy the estimate's current kind totals into the budget (contingency
    folded into Other, total = the estimate's grand total). An existing
    budget is replaced only with {replace: true}."""
    g = _budget_guard(show_id, write=True)
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            if not _show_row(db, show_id):
                raise Refuse('Show not found.', 404)
            b = _budget_row(db, show_id, lock=True)
            _budget_rev_check(b, data)
            if b is not None and data.get('replace') is not True:
                raise Refuse('This show has a budget at this time.', 409)
            vals = _estimate_budget_values(db, show_id)
            if vals is None:
                raise Refuse('This show has no estimate to copy from.', 409)
            uid = session['user_id']
            if b is None:
                row = _budget_insert(db, show_id, vals, 'estimate', uid)
                if not row:
                    raise Refuse('A different user set a budget for this show. The tab loaded it again.',
                                 409)
                bid = row['id']
            else:
                bid = b['id']
                db.execute("UPDATE show_budgets SET total = %s, labor = %s, gear = %s, rental = %s, "
                           "other = %s, source = 'estimate', rev = COALESCE(rev, 0) + 1, "
                           "updated_by = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s",
                           (vals['total'], vals['labor'], vals['gear'], vals['rental'],
                            vals['other'], uid, bid))
            _bk = ('total',) + BUDGET_PARTS + ('notes', 'source')
            if b is None:
                _audit(db, 'SHOW_BUDGET_FROM_ESTIMATE', 'show_budget', bid, show_id=show_id,
                       after=_snap(db, 'show_budgets', bid), detail=_money_detail(vals))
            else:       # the amounts it overwrote, old → new
                _audit_save(db, 'SHOW_BUDGET_FROM_ESTIMATE', 'show_budget', bid,
                            show_id=show_id, before={k: b[k] for k in _bk},
                            after=_snap(db, 'show_budgets', bid), keys=_bk,
                            detail='replaced ' + _money_detail(vals))
        except Refuse as e:
            return _conflict(db, show_id, e)
        db.commit()
        _log(f'SHOW_BUDGET_FROM_ESTIMATE show_id={show_id} id={bid} by={_user()}')
        return _respond_state(db, show_id)
    finally:
        db.close()


# ── Estimates list page ──────────────────────────────────────────────────────

def _list_page():
    return render_template('estimates.html', user=_d['get_current_user'](),
                           can_create=_can_write())


LIST_PROGRESS_MAX = 200     # budgets whose actual-to-date the list computes
LIST_LABOR_MAX = 50         # … of which the labor engine runs for the newest


def _list_api():
    """Every show with an estimate OR a budget this person can see (newest
    first). Progress toward the budget: gear + rentals from one batched query
    for the LIST_PROGRESS_MAX most recently updated budgets, labor from the
    engines (current_figures) only for the newest LIST_LABOR_MAX of them —
    older rows show gear + rentals only (`labor_known` False)."""
    if session.get('is_document_viewer'):
        abort(403)
    status = request.args.get('status', 'all')
    db = _db()
    try:
        rows = db.execute("""
            SELECT s.id AS show_id, e.id AS est_id, e.status, e.contingency_pct, e.locked_total,
                   COALESCE(BTRIM(e.basis_description), '') <> '' AS has_desc,
                   COALESCE(dc.n, 0) AS rider_n,
                   e.updated_at::timestamptz AS updated_at, e.locked_at::timestamptz AS locked_at,
                   b.id AS budget_id, b.total AS b_total, b.labor AS b_labor, b.gear AS b_gear,
                   b.rental AS b_rental, b.other AS b_other, b.source AS b_source,
                   b.updated_at::timestamptz AS b_updated_at,
                   s.name, s.venue, s.show_date, s.status AS show_status,
                   COALESCE(s.is_tentative, 0) AS is_tentative, s.tentative_owner_id,
                   s.tentative_project_id, COALESCE(s.is_test, 0) AS is_test,
                   COALESCE(l.labor, 0) AS labor, COALESCE(l.gear, 0) AS gear,
                   COALESCE(l.rental, 0) AS rental, COALESCE(l.other, 0) AS other,
                   COALESCE(l.n, 0) AS n
              FROM shows s
              LEFT JOIN show_estimates e ON e.show_id = s.id
              LEFT JOIN show_budgets b ON b.show_id = s.id
              LEFT JOIN (SELECT show_id,
                                SUM(amount) FILTER (WHERE kind = 'labor') AS labor,
                                SUM(amount) FILTER (WHERE kind = 'gear') AS gear,
                                SUM(amount) FILTER (WHERE kind = 'rental') AS rental,
                                SUM(amount) FILTER (WHERE kind NOT IN ('labor', 'gear', 'rental')) AS other,
                                COUNT(*) AS n
                           FROM show_estimate_lines GROUP BY show_id) l ON l.show_id = s.id
              LEFT JOIN (SELECT show_id, COUNT(*) AS n FROM estimate_documents
                          WHERE deleted_at IS NULL GROUP BY show_id) dc ON dc.show_id = s.id
             WHERE e.id IS NOT NULL OR b.id IS NOT NULL
             ORDER BY GREATEST(e.updated_at, b.updated_at) DESC NULLS LAST, s.id DESC
             LIMIT 1000""").fetchall()
        uid = session['user_id']
        out = []
        for r in rows:
            if r['is_tentative'] and not _d['tentative_visible'](db, uid, r):
                continue
            if status in STATUSES and r['status'] != status:
                continue
            if status == 'budget' and r['budget_id'] is None:
                continue
            sub = float(r['labor']) + float(r['gear']) + float(r['rental']) + float(r['other'])
            tot = round(sub * (1 + float(r['contingency_pct'] or 0) / 100.0), 2)
            sd = r['show_date']
            bud = None
            if r['budget_id'] is not None:
                bud = {k: (round(float(r['b_' + k]), 2) if r['b_' + k] is not None else None)
                       for k in ('total',) + BUDGET_PARTS}
                bud['overall'] = overall(bud)
                bud['source'] = r['b_source'] or 'manual'
            has_est = r['est_id'] is not None
            out.append({'show_id': r['show_id'], 'name': r['name'], 'venue': r['venue'] or '',
                        'show_date': sd.isoformat() if hasattr(sd, 'isoformat') else None,
                        'show_status': r['show_status'], 'tentative': bool(r['is_tentative']),
                        'is_test': bool(r['is_test']), 'has_estimate': has_est,
                        'status': r['status'] if has_est else None, 'lines': int(r['n']),
                        'labor': round(float(r['labor']), 2), 'gear': round(float(r['gear']), 2),
                        'rental': round(float(r['rental']), 2), 'other': round(float(r['other']), 2),
                        'total': tot if has_est else None,
                        'locked_total': (float(r['locked_total']) if r['locked_total'] is not None
                                         else None),
                        'basis': (basis_of(int(r['rider_n']) > 0, 'x' if r['has_desc'] else '')
                                  if has_est else None),
                        'budget': bud, 'progress': None, 'labor_known': False,
                        'updated_at': _ts(max((t for t in (r['updated_at'], r['b_updated_at'])
                                               if t is not None), default=None)),
                        'locked_at': _ts(r['locked_at'])})
        # Actual-to-date for the newest budgets only (bounded work).
        with_b = [o for o in out if o['budget']][:LIST_PROGRESS_MAX]   # already newest first
        ids = [o['show_id'] for o in with_b]
        rt = _d['rental_totals'](db, ids) if ids else {}
        for i, o in enumerate(with_b):
            if i < LIST_LABOR_MAX:
                cur = _d['current_figures'](db, o['show_id'])
                o['labor_known'] = cur.get('labor') is not None
                o['labor_basis'] = cur.get('labor_basis')
            else:
                g, x = rt.get(o['show_id'], (0.0, 0.0))
                cur = {'labor': None, 'gear': round(g, 2), 'rental': round(x, 2)}
            o['actual'] = {k: cur.get(k) for k in ('labor', 'gear', 'rental')}
            o['progress'] = progress(o['budget'], cur)
    finally:
        db.close()
    return jsonify({'estimates': out, 'limits': {'progress': LIST_PROGRESS_MAX,
                                                 'labor': LIST_LABOR_MAX}})


# ── Templates (Settings → Estimate Templates) ────────────────────────────────

def _templates_payload(db):
    blocks = [{'id': b['id'], 'name': b['name'], 'vendor': b['vendor'] or '',
               'notes': b['notes'] or '',
               'flat_fee': float(b['flat_fee']) if b['flat_fee'] is not None else None}
              for b in db.execute('SELECT * FROM estimate_labor_blocks '
                                  'ORDER BY sort_order, LOWER(name), id').fetchall()]
    rentals = [{k: r[k] for k in ('id', 'name', 'category', 'group', 'vendor', 'description',
                                  'rate', 'rate_basis')}
               for r in _d['external_catalog'](db)]
    return {'blocks': blocks, 'rentals': rentals,
            'bases': {k: BASIS_LABELS[k] for k in BASES}}


def _templates_api():
    """The templates for the Estimate tab's pickers."""
    db = _db()
    try:
        return jsonify(_templates_payload(db))
    finally:
        db.close()


def _templates_page():
    return render_template('estimate_templates.html', user=_d['get_current_user'](),
                           can_edit=_can_write(), can_assets=_d['is_asset_authority'](),
                           can_testers=can_manage_testers())


def _tpl_write_guard():
    if not _can_write():
        return jsonify({'success': False, 'error': 'Access denied.'}), 403
    return None


def _block_clean(data):
    if 'rows' in data:          # a page loaded before 3.102.0
        raise Refuse(_OLD_LABOR_PAGE, 409)
    fee = data.get('flat_fee')
    blank = fee is None or (isinstance(fee, str) and not fee.strip())
    return {'name': text(data.get('name'), LIMITS['name'], 'Name', required=True),
            'vendor': text(data.get('vendor'), LIMITS['vendor'], 'Vendor'),
            'notes': text(data.get('notes'), LIMITS['note'], 'What it contains'),
            'flat_fee': None if blank else round(num(fee, 0, RATE_MAX, 'Flat fee'), 2)}


def _block_save(bid=None):
    g = _tpl_write_guard()
    if g:
        return g
    data = json_obj()
    db = _db()
    try:
        try:
            v = _block_clean(data)
            if bid is None:
                n = db.execute('SELECT COUNT(*) AS n FROM estimate_labor_blocks').fetchone()['n']
                if n >= LIMITS['templates']:
                    raise Refuse(f'You can have a maximum of {LIMITS["templates"]} external labor items.')
                bid = db.execute(
                    'INSERT INTO estimate_labor_blocks (name, vendor, notes, flat_fee, sort_order) '
                    'VALUES (%s, %s, %s, %s, %s) RETURNING id',
                    (v['name'], v['vendor'], v['notes'], v['flat_fee'], n)).fetchone()['id']
                verb = 'ADD'
            else:
                if not db.execute('SELECT 1 FROM estimate_labor_blocks WHERE id = %s FOR UPDATE',
                                  (bid,)).fetchone():
                    raise Refuse('A user deleted that external labor item.', 404)
                blk_before = _snap(db, 'estimate_labor_blocks', bid)
                db.execute('UPDATE estimate_labor_blocks SET name = %s, vendor = %s, notes = %s, '
                           'flat_fee = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s',
                           (v['name'], v['vendor'], v['notes'], v['flat_fee'], bid))
                verb = 'EDIT'
            if verb == 'ADD':
                _audit(db, 'ESTIMATE_BLOCK_ADD', 'estimate_labor_block', bid,
                       after=_snap(db, 'estimate_labor_blocks', bid), detail=v['name'])
            else:
                _audit_save(db, 'ESTIMATE_BLOCK_EDIT', 'estimate_labor_block', bid,
                            before=blk_before, after=_snap(db, 'estimate_labor_blocks', bid),
                            detail=v['name'])
        except Refuse as e:
            db.rollback()
            return _refuse(e)
        db.commit()
        _log(f'ESTIMATE_BLOCK_{verb} id={bid} by={_user()}')
        return jsonify({'success': True, 'id': bid, **_templates_payload(db)})
    finally:
        db.close()


def _block_delete(bid):
    g = _tpl_write_guard()
    if g:
        return g
    db = _db()
    try:
        gone = _snap(db, 'estimate_labor_blocks', bid)
        r = db.execute('DELETE FROM estimate_labor_blocks WHERE id = %s RETURNING name',
                       (bid,)).fetchone()
        if not r:
            return jsonify({'success': False, 'error': 'Not found.'}), 404
        _audit(db, 'ESTIMATE_BLOCK_DELETE', 'estimate_labor_block', bid, before=gone,
               detail=r['name'])
        db.commit()
        _log(f'ESTIMATE_BLOCK_DELETE id={bid} by={_user()}')
        return jsonify({'success': True, **_templates_payload(db)})
    finally:
        db.close()


# ── Registration ─────────────────────────────────────────────────────────────

def register(app, **deps):
    """Wire the module in. `deps`: get_db, login_required, can_access_show,
    module_enabled, get_app_setting, put_app_setting (db, key, value; the caller
    commits), log_audit, syslog_logger, get_current_user, ts_out,
    compute_locked_price,
    ot_threshold, ot_multiplier, current_figures (db, show_id → {labor, gear,
    rental, labor_settled, labor_basis, internal}), rental_totals (db, show_ids →
    {show_id: (gear, rental)}), tentative_can_manage (db, show row), tentative_visible (db,
    uid, row), is_asset_authority, can_schedule_labor, reset_asset_approval,
    get_logo_for_venue, get_venue_pdf_colors, pdf_font_config,
    safe_content_disposition, external_catalog (db → the external-rental
    catalog the CURRENT viewer may pick from: [{id, name, category, group,
    vendor, description, rate, rate_basis}]), is_external_type (db, type id
    → bool), upload_max (→ bytes), file_store, s3_storage (the modules); past_shows (db → the past
    shows this person can open), past_defaults (db, show_id → {name, group,
    groups}), past_figures (db, ids → {id: figures}), past_items (db, id →
    {gear, rentals, external_labor}), company_key."""
    _d.update(deps, app=app)
    login = deps['login_required']
    from functools import wraps

    def guard(view):
        @wraps(view)
        def wrapped(*a, **kw):
            # Everyone else gets the same 404 as with the module off.
            if not tester_access():
                abort(404)
            return view(*a, **kw)
        return login(wrapped)

    def rule(path, endpoint, view, methods=('GET',)):
        app.add_url_rule(path, endpoint, guard(view), methods=list(methods))

    def manage(view):
        @wraps(view)
        def wrapped(*a, **kw):
            if not can_manage_testers():
                abort(404)
            return view(*a, **kw)
        return login(wrapped)

    app.add_url_rule('/settings/estimate-testers', 'estimate_testers_page', manage(_testers_page))
    app.add_url_rule('/settings/estimate-testers/data', 'estimate_testers_data',
                     manage(_testers_get))
    app.add_url_rule('/settings/estimate-testers/data', 'estimate_testers_save',
                     manage(_testers_save), methods=['POST'])

    rule('/estimates', 'estimates_page', _list_page)
    rule('/api/estimates', 'estimates_list', _list_api)
    rule('/api/estimate-templates', 'estimate_templates_api', _templates_api)
    rule('/shows/<int:show_id>/estimate', 'estimate_get', _estimate_get)
    rule('/shows/<int:show_id>/estimate', 'estimate_create', _estimate_create, ('POST',))
    rule('/shows/<int:show_id>/estimate', 'estimate_update', _estimate_update, ('PUT',))
    rule('/shows/<int:show_id>/estimate', 'estimate_delete', _estimate_delete, ('DELETE',))
    rule('/shows/<int:show_id>/estimate/lines', 'estimate_lines_add', _lines_add, ('POST',))
    rule('/shows/<int:show_id>/estimate/lines/<int:lid>', 'estimate_line_update', _line_update,
         ('PUT',))
    rule('/shows/<int:show_id>/estimate/lines/<int:lid>', 'estimate_line_delete', _line_delete,
         ('DELETE',))
    rule('/shows/<int:show_id>/estimate/lock', 'estimate_lock', _estimate_lock, ('POST',))
    rule('/shows/<int:show_id>/estimate/reopen', 'estimate_reopen', _estimate_reopen, ('POST',))
    rule('/shows/<int:show_id>/estimate/copy-gear', 'estimate_copy_gear', _copy_gear,
         ('POST',))
    import estimates_past       # past shows beside the estimate (needs this module loaded)
    estimates_past.register(rule)
    rule('/shows/<int:show_id>/estimate.pdf', 'estimate_pdf', _estimate_pdf)
    rule('/shows/<int:show_id>/estimate/documents', 'estimate_doc_upload', _doc_upload,
         ('POST',))
    rule('/shows/<int:show_id>/estimate/documents/<int:did>/archive', 'estimate_doc_archive',
         _doc_archive, ('POST',))
    rule('/shows/<int:show_id>/estimate/documents/<int:did>/download', 'estimate_doc_download',
         _doc_download)
    rule('/shows/<int:show_id>/budget', 'show_budget_get', _budget_get)
    rule('/shows/<int:show_id>/budget', 'show_budget_put', _budget_put, ('PUT',))
    rule('/shows/<int:show_id>/budget', 'show_budget_delete', _budget_delete, ('DELETE',))
    rule('/shows/<int:show_id>/budget/from-estimate', 'show_budget_from_estimate',
         _budget_from_estimate, ('POST',))
    rule('/settings/estimate-templates', 'estimate_templates_page', _templates_page)
    rule('/settings/estimate-templates/blocks', 'estimate_block_add', lambda: _block_save(None),
         ('POST',))
    rule('/settings/estimate-templates/blocks/<int:bid>', 'estimate_block_edit',
         lambda bid: _block_save(bid), ('PUT',))
    rule('/settings/estimate-templates/blocks/<int:bid>', 'estimate_block_delete', _block_delete,
         ('DELETE',))


if __name__ == '__main__':
    print('estimates_module self-test:', 'ok' if _selftest() else 'FAILED')
