"""Guest survey exports: parsing, technical classification, show matching, report text.

PURE module — like readiness.py and project_docs.py it never imports app.py,
never touches a database, never looks at a request and never raises out of its
public functions. Everything here is a function of its arguments, so it can be
exercised without a server:

    python3 guest_survey.py            # self-test
    python3 guest_survey.py FILE.csv   # parse a real export and print a summary

WHAT IT IS FOR
The Guest Experience dashboard (Qualtrics) is exported to CSV once a week and
filtered to the last 9 days, so consecutive pulls OVERLAP — the same response
can appear in two exports. Every comment is therefore keyed by the response id
the export carries (`_recordId`) plus which question it answered, and the
importer de-duplicates on that pair.

PII — THE HARD RULE
A guest-survey export carries the respondent's name, e-mail address, IP address
and geo coordinates. None of that is ever read. `parse_csv()` resolves columns
by header name through an allow-list (`_META_EXACT` / `_META_PREFIX` /
`TEXT_HINTS`); `PII_HEADERS` is the explicit denial list and is asserted against
the resolved set, so a future column rename cannot quietly let one through. The
comment BODY is additionally run through `scrub_contact()`, which masks e-mail
addresses and phone numbers a guest typed into the free text. What is stored is
the comment, the venue, the show, the date and the sentiment — never who wrote
it.

CLASSIFICATION
`classify()` is the keyword engine that mirrors the hand process this replaces:
audio / acoustics / assistive listening / lighting / video / sightlines / other
technical, with a small set of guard patterns for the keywords that are
ordinarily about something else ("clean bright bathrooms", "light bites", "point
of view"). Sentiment prefers the sentiment Qualtrics already scored for that
answer and falls back to its own positive/negative reading. Purely-ticketing
comments are dropped, as the hand process does.

MATCHING
`choose_show()` scores candidate shows against one comment's venue + show name +
performance date. The export truncates the show name at `SHOW_NAME_TRUNC` (30)
characters, so a stored name is matched by equality OR by prefix — the existing
Prism matcher's `LOWER(name) = LOWER(%s)` would never find "Undertale:
Determination Symph". A tie is never guessed: it comes back unmatched with a
reason, for a person to assign.
"""

import csv
import datetime
import html
import io
import re
import sys
import unicodedata

# Bumped when parsing, classification or matching changes in a way that would
# give a different answer for the same export. Stored on each import run.
# 2: loose_key matching (punctuation-blind names, 4-character floor).
VERSION = 2

# The export truncates "Embedded Data - Show" at this many characters.
SHOW_NAME_TRUNC = 30

# Caps so a hostile or mangled upload can't exhaust the worker.
MAX_BYTES = 25 * 1024 * 1024
MAX_ROWS = 50000
MAX_COMMENT = 4000
MAX_FIELD = 1200


# ─── Columns ────────────────────────────────────────────────────────────────
# Headers that must NEVER be read. Checked against the resolved column map in
# parse_csv(), so renaming a wanted column can't accidentally select one.
PII_HEADERS = (
    'contact fields - recipient last name',
    'contact fields - recipient first name',
    'contact fields - recipient email',
    'contact fields - external reference',
    'survey metadata - ip address',
    'survey metadata - location latitude',
    'survey metadata - location longitude',
    'recipientlastname', 'recipientfirstname', 'recipientemail',
    'ipaddress', 'locationlatitude', 'locationlongitude', 'externaldatareference',
)

_META_EXACT = {
    'venue': ('embedded data - venue', 'venue'),
    'show': ('embedded data - show', 'show'),
    'show_dt': ('embedded data - date',),
    'response_id': ('_recordid', 'responseid'),
}
_META_PREFIX = {
    'recorded': ('survey metadata - recorded date', 'recordeddate'),
    'rating': ('q2 - how would you rate your overall experience',),
}

# (key, label, a fragment of the question text that identifies its column).
# The label is what a reader sees next to the comment.
TEXT_HINTS = (
    ('q3', 'What made it great',
     'so that we can keep providing incredible experiences'),
    ('q4', 'How we can improve',
     'our goal is to provide incredible experiences'),
    ('excellent', 'What made it great',
     'please let us know what contributed to your'),
    ('improve', 'How we can improve',
     'please let us know at least one way we can improve'),
    ('wellbeing', 'Change noticed',
     'please describe any change'),
    ('review', 'Online review', 'content'),
)
FIELD_LABELS = {k: lbl for k, lbl, _ in TEXT_HINTS}

# Qualtrics hangs these analytic columns off each text column. They share the
# text column's (differently truncated) header, so the base column is the one
# that ends in none of them.
_ATTR_SUFFIXES = (
    'topics', 'parent topics', 'sentiment', 'sentiment score',
    'sentiment polarity', 'topic sentiment label', 'topic sentiment score',
    'actionability', 'effort', 'effort numeric', 'emotion',
    'emotion intensity', 'topic hierarchy level 1',
)


def _norm_header(s):
    return ' '.join(html.unescape(str(s or '')).split()).strip().lower()


def clean_text(s, limit=MAX_FIELD):
    """Export cell → display text: HTML entities decoded, whitespace collapsed."""
    t = html.unescape(str(s or ''))
    t = t.replace(' ', ' ')
    t = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', t)
    t = re.sub(r'[ \t]*\r?\n[ \t]*', '\n', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    t = re.sub(r'[ \t]{2,}', ' ', t).strip()
    return t[:limit] if limit and len(t) > limit else t


def venue_key(s):
    """The app's venue comparison form — same rule as spot_module._vkey."""
    return ' '.join(html.unescape(str(s or '')).split()).lower()


def name_key(s):
    """The app's name comparison form — same rule as app.py _name_key."""
    return ' '.join(html.unescape(str(s or '')).split()).lower()


def _is_loose(ch):
    """A character the loose key keeps. `_loose_prep` has already lowercased."""
    return ('a' <= ch <= 'z') or ('0' <= ch <= '9')


def _loose_prep(s):
    """The text `loose_key` filters — kept separate because score_candidate's
    word-boundary test has to know what FOLLOWS a matched run, which the key
    itself has thrown away.

    Combining marks are dropped here rather than by the key's filter so the
    boundary test never trips over the accent NFKD left behind ('Café' is
    'cafe' followed by nothing, not by a mark).
    """
    t = unicodedata.normalize('NFKD', html.unescape(str(s or '')))
    t = ''.join(ch for ch in t if not unicodedata.combining(ch))
    for a, b in (('\u2018', "'"), ('\u2019', "'"), ('\u201c', '"'), ('\u201d', '"')):
        t = t.replace(a, b)
    t = ' '.join(t.split()).lower()
    t = re.sub(r'\s*&\s*', ' and ', t)
    if t.startswith('the '):
        t = t[4:]
    return t


def _loose_of(prepped):
    """The loose characters of an already-prepared (_loose_prep) string."""
    return ''.join(ch for ch in prepped if _is_loose(ch))


def loose_key(s):
    """A show name reduced to the letters and digits that carry meaning.

    The survey's names come from the ticketing system, 321Theater's are typed
    by a PM, so they drift in punctuation far more often than in words:
    'Handel's Messiah' vs 'Handel’s Messiah', 'Aaron Diehl & Timo Andres' vs
    '... and ...', 'Undertale: Determination Symph' vs 'Undertale -
    Determination Symphony'. Comparing on alphanumerics only settles all of
    those. (prism_module._venue_for_event's norm() is the same idea.)
    """
    return _loose_of(_loose_prep(s))


_EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
_PHONE_RE = re.compile(r'(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)')


def scrub_contact(text):
    """Mask contact details a guest typed into their answer.

    The export's own contact columns are never read; this covers the guest who
    writes "call me at 407-555-0100". Same intent as ai_module.scrub(), kept
    here so the stored comment is already clean.
    """
    t = str(text or '')
    t = _EMAIL_RE.sub('[contact]', t)
    t = _PHONE_RE.sub('[contact]', t)
    return t


# ─── Technical classification ───────────────────────────────────────────────
# (key, report heading, pattern). Order matters only for readability; a comment
# can land in several categories.
CATEGORIES = (
    ('acoustics', 'ACOUSTICS',
     r'acoustic\w*|reverb\w*|echo(?:y|ing|ed)?|room sound|\bresonan\w*'),
    ('audio', 'SPEAKERS/AUDIO',
     r'\bsound\w*|\baudio\b|\bmix(?:ed|ing)?\b|\bmic\b|\bmics\b|\bmiked?\b|'
     r'microphone\w*|speaker\w*|amplif\w*|\bbass\b|\btreble\b|\bvolume\b|'
     r'\bloud\w*|too quiet|\bmuffled?\b|\bfeedback\b|\bdistort\w*|\bstatic\b|'
     r'\bbalance[d]?\b|\bmonitor mix\b|\bsound system\b|\bsoundcheck\b|'
     r'(?:could\s*n\W?t|couldn\W?t|could not|can\W?t|can not|cannot|did\s*n\W?t|'
     r'hard|difficult|unable|strain\w*|struggl\w*)\s+(?:\w+\s+){0,3}hear|'
     r'\bhear (?:the|a|any|half|what|him|her|them|anything|everything|lyrics|'
     r'dialog\w*|words)\b|\binaudible\b|\bhearing\b'),
    ('assistive', 'ASSISTIVE LISTENING',
     r'hearing (?:impaired|loop|assist\w*|device\w*|aid\w*)|assistive listening|'
     r'listening (?:system|device)|closed caption\w*|\bsubtitle\w*|\bcaption\w*|'
     r'\bsupertitle\w*|\bsurtitle\w*'),
    ('lighting', 'LIGHTING',
     r'\blight(?:s|ing)?\b|\bspotlight\w*|\bstrobe\w*|\btoo bright\b|\btoo dark\b|'
     r'\bdim(?:ly|med|ming)?\b|illuminat\w*|\bglare\b|\bhouse lights\b|\bblinding\b'),
    ('video', 'VIDEO/SCREENS',
     r'\bvideo\b|\bscreen\w*|\bprojection\w*|\bprojector\w*|\bled wall\b|'
     r'\bmonitor\w*|\bdisplay\w*|\bcamera\w*|\bjumbotron\b'),
    ('sightlines', 'VISUAL/SIGHTLINES',
     # "blocked" only counts next to something you look at — a guest writing
     # "the parking lot was blocked off" is not a sightline comment.
     r'sight ?lines?|\bobstruct\w*|\bview\b|\bvisib\w*|'
     r'\bsee the stage\b|could\s*n\W?t see|couldn\W?t see|could not see|'
     r'\bpartial view\b|'
     r'\bblock(?:ed|ing|s)?\s+(?:\w+\s+){0,2}(?:view|sight\w*|seat\w*|stage|screen)\b|'
     r'\b(?:view|sight ?lines?|stage|screen)\s+(?:\w+\s+){0,2}block(?:ed|ing|s)?\b'),
    ('other_tech', 'OTHER TECHNICAL',
     r'\btechnical\w*|\btechnician\w*|\bequipment\b|malfunction\w*|\bglitch\w*|'
     r'\bproduction value\w*|\bspecial effects?\b|\bpyro\w*|\bhaze\b|\bfog machine\b'),
)
CATEGORY_LABELS = {k: lbl for k, lbl, _ in CATEGORIES}
CATEGORY_ORDER = [k for k, _, _ in CATEGORIES]
_CAT_RE = [(k, re.compile(p, re.I)) for k, _, p in CATEGORIES]

# A keyword that is usually about something else entirely. (keyword pattern,
# the surrounding text that defuses it.) Checked against the matched keyword
# and the whole comment.
_GUARDS = (
    (r'^bright$', r'bright (?:bathroom|restroom|lobby|smile|future|colou?rs?|clean|and clean)'
                  r'|clean,?\s+(?:and\s+)?bright|bright,?\s+clean'),
    (r'^light(?:s|ing)?$', r'light (?:fare|bite|snack|meal|food|rail|menu|lunch)|lighter fare'),
    (r'^view$', r'point of view|in view of|view ?point|\breview\w*|with a view of the'),
    (r'^monitors?$', r'monitor(?:ed|ing) (?:the|our|my)\b'),
    (r'^balance[d]?$', r'work[- ]life balance|balanced (?:meal|menu|diet)'),
    (r'^hearing$', r'hearing (?:about|from|that|of|good things|great things)'),
    (r'^display\w*$', r'display(?:ed|ing)? (?:of )?(?:art|artwork|flowers|merchandise)'),
)
_GUARD_RE = [(re.compile(a, re.I), re.compile(b, re.I)) for a, b in _GUARDS]

# A comment only about buying a ticket is not a technical comment — the hand
# process says so explicitly.
_TICKET_RE = re.compile(
    r'\bticket\w*|\bbox office\b|\bseat selection\b|\bticketmaster\b|\bfees?\b|'
    r'\brefund\w*|\bexchange\w*|\bpromo code\b', re.I)
_TECH_STRONG_RE = re.compile(
    r'acoustic|\bsound\b|\baudio\b|\bmic\b|microphone|speaker|amplif|\bvolume\b|'
    r'\bhear\b|hearing|\blight(?:s|ing)?\b|\bvideo\b|\bscreen\b|projector|'
    r'sight ?line|\btechnical\b|technician|equipment|malfunction', re.I)

_NEG_RE = re.compile(
    r'\b(?:way )?too\s+(?:loud|quiet|dark|bright|soft|low|high)\b|'
    r'could\s*n\W?t|couldn\W?t|\bcould not\b|\bcan\W?t\b|\bcan not\b|\bcannot\b|'
    r'\bdid\s*n\W?t\b|\bwas\s*n\W?t\b|\bunable\b|\bhard to\b|'
    r'\bdifficult\b|\bpoor\w*|\bterrible\b|\bawful\b|\bbad\b|\bissues?\b|'
    r'\bproblems?\b|\bimprove\w*|\bstrain\w*|\bmuffled?\b|\bdistort\w*|'
    r'\bdid\s*n\W?t work\b|\bnot (?:good|great|clear|working|able)\b|\bworse\b|'
    r'\bdisappoint\w*|\bfail(?:ed|ing|ure)?\b|\bshould (?:be|have)\b|'
    r'\bneeds? (?:to be|more|better|improvement)\b|\blacking\b|\bmissing\b|'
    r'\bunfortunate\w*|\bannoying\b|\bdistracting\b|\buncomfortable\b', re.I)
_POS_RE = re.compile(
    r'\b(?:great|excellent|amazing|superb|wonderful|fantastic|perfect|'
    r'outstanding|top notch|incredible|beautiful|awesome|stellar|loved?|'
    r'impressive|phenomenal|crisp|flawless|spot on|best|spectacular|'
    r'exceptional|terrific|marvelous|lovely|enjoyed)\b', re.I)

_SOURCE_SENTIMENT = {
    'very positive': 'positive', 'positive': 'positive',
    'very negative': 'negative', 'negative': 'negative',
    'mixed': 'mixed', 'neutral': 'neutral',
}
SENTIMENTS = ('positive', 'negative', 'mixed', 'neutral')


def _guarded(keyword, whole):
    for kw_re, ctx_re in _GUARD_RE:
        if kw_re.search(keyword) and ctx_re.search(whole):
            return True
    return False


def technical_hits(text):
    """[(category, keyword)] for every un-guarded technical keyword in `text`."""
    whole = ' ' + str(text or '') + ' '
    hits = []
    for key, pat in _CAT_RE:
        for m in pat.finditer(whole):
            kw = m.group(0).strip()
            if kw and not _guarded(kw, whole):
                hits.append((key, kw))
    return hits


def sentiment_of(text, source_sentiment=''):
    """Qualtrics' own sentiment for the answer when it scored one, else ours."""
    mapped = _SOURCE_SENTIMENT.get(_norm_header(source_sentiment))
    if mapped:
        return mapped
    neg, pos = bool(_NEG_RE.search(text or '')), bool(_POS_RE.search(text or ''))
    if neg and pos:
        return 'mixed'
    if neg:
        return 'negative'
    if pos:
        return 'positive'
    return 'neutral'



# ─── What a comment's OWN words can support (3.66.4) ─────────────────────────
#
# The AI second opinion may call a comment technical that no keyword above
# caught - that is its job ("we had difficulty understanding the words"). But
# a small model also called "the staff is always friendly" and "traffic
# leaving the theater is horrible" technical. So an AI verdict counts only
# for an area whose broad hint stems appear in the comment itself: far wider
# than the keyword list (paraphrase passes), but a comment that never touches
# hearing, seeing, light, screens, effects or equipment cannot be technical,
# whatever the model says. Measured on the 341 hand-labelled comments: 31 of
# the 33 technical ones keep an area (the two lost are "great production
# value" praise) and 257 of 307 non-technical ones are refused outright.
# The same rule picks the area, so the model cannot file lights under video.

def _hint(*stems):
    return re.compile(r'(?<![a-z])(?:' + '|'.join(stems) + ')', re.I)


AREA_HINTS = {
    # Stems name the THING (sound, light, screen), never the performers: "the
    # band / singer / orchestra was amazing" must not pass as audio.
    'acoustics': _hint(r'acoustic', r'echo', r'reverb', r'resonan', r'boom', r'muddy', r'muffl',
                       r'ring(?:ing|s)?\b', r'room sound'),
    'audio': _hint(r'sound', r'audio', r'hear', r'heard', r'listen', r'loud', r'quiet', r'soft(?:ly)?\b',
                   r'volume', r'mics?\b', r'microphone', r'mik(?:e|ed|ing)\b', r'speaker', r'mix', r'bass',
                   r'treble', r'vocals', r'lyric', r'words?\b', r'dialog', r'understand', r'make out',
                   r'mumbl', r'enunciat', r'muffl', r'distort', r'feedback', r'deaf', r'ears?\b',
                   r'ear(?:plug|split|drum)', r'decibel', r'db\b', r'amplif', r'drown', r'balance',
                   r'static', r'buzz', r'hum\b', r'crackl', r'garbl', r'inaudib', r'audib', r'noise', r'mut(?:e|ed|ing)\b',
                   r'noisy'),
    'assistive': _hint(r'hearing aid', r'hearing impair', r'hard of hearing', r'hearing loop', r'loop\b',
                       r'assistive', r'assisted listening', r'listening (?:device|system)', r'caption',
                       r'surtitle', r'supertitle', r'subtitle', r'interpreter', r'asl\b', r'sign language',
                       r'headset', r'cochlear', r'deaf'),
    'lighting': _hint(r'light', r'lit\b', r'dark', r'pitch[- ]?black', r'blackout', r'dim\b', r'dimm',
                      r'bright', r'glare', r'strobe', r'flash', r'blind', r'spot ?light', r'follow ?spot',
                      r'beam', r'laser', r'lamp', r'illumin', r'eyes?\b', r'migraine', r'seizure', r'epilep',
                      r'trip(?:s|ped|ping)?\b', r'fell\b', r'fall(?:s|ing|en)?\b'),
    'video': _hint(r'video', r'screens?\b', r'projection', r'projector', r'monitor', r'led\b', r'camera',
                   r'display', r'image', r'picture', r'feed\b', r'jumbotron', r'tv\b', r'televis', r'pixel',
                   r'resolution', r'lag', r'sync', r'frozen', r'freez', r'glitch'),
    'sightlines': _hint(r'see\b', r'seeing', r'saw\b', r'seen\b', r'view', r'sight', r'visib', r'block',
                        r'obstruct', r'pillar', r'column', r'railing', r'partial', r'stage', r'lean',
                        r'heads?\b', r'tall\b', r'angle'),
    'other_tech': _hint(r'haze', r'fog\b', r'smoke', r'pyro', r'effects?\b', r'confetti', r'glitch',
                        r'malfunction', r'technical', r'technician', r'equipment', r'cut out', r'went out',
                        r'outage', r'power', r'fail', r'broke', r'crash', r'interrupt', r'curtain',
                        r'tech\b', r'cue'),
}


def supported_areas(text):
    # The areas this comment's own words could be about, in CATEGORY_ORDER:
    # the hint stems above PLUS whatever the keyword engine itself finds, so
    # the AI guard can never refuse a comment the keywords call technical.
    # [] = nothing technical can be read into it.
    t = text or ''
    got = {k for k in CATEGORY_ORDER if k in AREA_HINTS and AREA_HINTS[k].search(t)}
    kw = classify(t)
    if kw:
        got |= set(kw.get('categories') or [])
    return [k for k in CATEGORY_ORDER if k in got]


def classify(text, source_sentiment=''):
    """Technical reading of one comment, or None when it is not technical.

    Returns {'categories': [...], 'keywords': [...], 'sentiment': ...}.
    """
    text = str(text or '')
    hits = technical_hits(text)
    if not hits:
        return None
    if _TICKET_RE.search(text) and not _TECH_STRONG_RE.search(text):
        return None            # a ticketing gripe that merely says "fees"
    cats = [c for c in CATEGORY_ORDER if any(h[0] == c for h in hits)]
    seen, kws = set(), []
    for _, kw in hits:
        low = kw.lower()
        if low not in seen:
            seen.add(low)
            kws.append(low)
    return {'categories': cats, 'keywords': sorted(kws),
            'sentiment': sentiment_of(text, source_sentiment)}


# ─── Parsing ────────────────────────────────────────────────────────────────
_MONTHS = {m: i + 1 for i, m in enumerate(
    ['jan', 'feb', 'mar', 'apr', 'may', 'jun',
     'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}
_SHOW_DT_RE = re.compile(
    r'^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\s+(\d{1,2}):(\d{2})\s*([AaPp])\.?[Mm]\.?$')
_ISO_DT_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})')


def parse_show_datetime(raw):
    """"Nov  8 2026  5:00PM" → (date(2026,11,8), '17:00'). (None, '') if unreadable.

    The export writes the performance's LOCAL wall-clock time, which is the
    same clock show_performances.perf_date / perf_time are stored on.
    """
    s = ' '.join(html.unescape(str(raw or '')).split())
    if not s:
        return None, ''
    m = _SHOW_DT_RE.match(s)
    if m:
        mon, day, year, hh, mm, ap = m.groups()
        month = _MONTHS.get(mon[:3].lower())
        if not month:
            return None, ''
        hour = int(hh) % 12 + (12 if ap.lower() == 'p' else 0)
        try:
            return datetime.date(int(year), month, int(day)), '%02d:%02d' % (hour, int(mm))
        except ValueError:
            return None, ''
    m = _ISO_DT_RE.match(s)
    if m:
        y, mo, d, hh, mm = m.groups()
        try:
            return datetime.date(int(y), int(mo), int(d)), '%s:%s' % (hh, mm)
        except ValueError:
            return None, ''
    return None, ''


def parse_recorded(raw):
    """The export's recorded-date column → naive datetime, or None."""
    s = ' '.join(str(raw or '').split())
    m = _ISO_DT_RE.match(s)
    if not m:
        return None
    try:
        rest = s[len(m.group(0)):]
        sec = int(rest[1:3]) if rest[:1] == ':' and rest[1:3].isdecimal() else 0
        return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                                 int(m.group(4)), int(m.group(5)), sec)
    except ValueError:
        return None


def _decode(data):
    if isinstance(data, str):
        return data
    for enc in ('utf-8-sig', 'utf-8', 'cp1252', 'latin-1'):
        try:
            return bytes(data).decode(enc)
        except (UnicodeDecodeError, ValueError):
            continue
    return bytes(data).decode('utf-8', 'replace')


def _common_prefix_len(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def resolve_columns(header):
    """Header row → ({name: index}, {text key: index}, {text key: sentiment index}).

    Resolution is by header NAME through the allow-lists above, never by
    position: Qualtrics reorders and re-truncates columns between exports.
    """
    norm = [_norm_header(h) for h in header]
    meta = {}
    for key, names in _META_EXACT.items():
        for i, h in enumerate(norm):
            if h in names and key not in meta:
                meta[key] = i
    for key, prefixes in _META_PREFIX.items():
        for i, h in enumerate(norm):
            if key not in meta and any(h.startswith(p) for p in prefixes):
                meta[key] = i

    def _is_attr(h):
        return any(h.endswith(' - ' + s) for s in _ATTR_SUFFIXES)

    texts = {}
    for key, _label, frag in TEXT_HINTS:
        cands = [i for i, h in enumerate(norm)
                 if frag in h and not _is_attr(h) and i not in texts.values()]
        if cands:
            texts[key] = min(cands, key=lambda i: len(norm[i]))

    sentiments = {}
    for key, base in texts.items():
        core = norm[base].rstrip('. ')
        best, best_len = None, -1
        for i, h in enumerate(norm):
            if not h.endswith(' - sentiment'):
                continue
            stem = h[:-len(' - sentiment')].rstrip('. ')
            n = _common_prefix_len(stem, core)
            if n > best_len and n >= 12:
                best, best_len = i, n
        if best is not None:
            sentiments[key] = best
    return meta, texts, sentiments


def parse_csv(data, max_rows=MAX_ROWS):
    """Parse a guest-survey export into comment rows.

    Returns a dict:
        ok              False when nothing usable could be read
        problems        [str] — what a person needs to be told
        columns         {'meta': {...}, 'texts': {...}}  (indexes, for the log)
        rows_read       responses in the file
        comments        [{response_id, field_key, field_label, text,
                          venue_raw, show_raw, show_date, show_time,
                          recorded_at, source_sentiment, sentiment,
                          is_technical, categories, keywords}]
        date_from/to    the performance-date span the comments cover
    """
    out = {'ok': False, 'problems': [], 'columns': {}, 'rows_read': 0,
           'comments': [], 'date_from': None, 'date_to': None}
    try:
        if data is None:
            out['problems'].append('No file.')
            return out
        if not isinstance(data, str) and len(data) > MAX_BYTES:
            out['problems'].append('File is larger than %d MB.' % (MAX_BYTES // (1024 * 1024)))
            return out
        text = _decode(data)
        if not text.strip():
            out['problems'].append('The file is empty.')
            return out
        reader = csv.reader(io.StringIO(text, newline=''))
        try:
            header = next(reader)
        except StopIteration:
            out['problems'].append('The file has no header row.')
            return out

        meta, texts, sentiments = resolve_columns(header)
        out['columns'] = {'meta': dict(meta), 'texts': dict(texts)}

        # The PII guard: nothing resolved may point at a contact column.
        norm = [_norm_header(h) for h in header]
        chosen = set(meta.values()) | set(texts.values()) | set(sentiments.values())
        leaked = sorted({norm[i] for i in chosen if i < len(norm) and norm[i] in PII_HEADERS})
        if leaked:
            out['problems'].append('Refused: a personal-details column was selected (%s).'
                                   % ', '.join(leaked))
            return out

        if 'response_id' not in meta:
            out['problems'].append(
                'No response-id column (_recordId / ResponseId) — without it the '
                'same response would be imported again every week.')
            return out
        if not texts:
            out['problems'].append('No comment columns found in this export.')
            return out
        for key in ('venue', 'show', 'show_dt'):
            if key not in meta:
                out['problems'].append(
                    'No "%s" column — comments from this file cannot be matched to a show.'
                    % {'venue': 'Venue', 'show': 'Show', 'show_dt': 'Date'}[key])

        width = len(header)
        seen = set()
        truncated = False
        for raw in reader:
            if out['rows_read'] >= max_rows:
                truncated = True
                break
            out['rows_read'] += 1
            if len(raw) < width:
                raw = list(raw) + [''] * (width - len(raw))

            def cell(key, src=meta):
                i = src.get(key)
                return raw[i] if i is not None and i < len(raw) else ''

            rid = clean_text(cell('response_id'), 120)
            if not rid:
                continue
            venue_raw = clean_text(cell('venue'), 200)
            show_raw = clean_text(cell('show'), 300)
            show_date, show_time = parse_show_datetime(cell('show_dt'))
            recorded = parse_recorded(cell('recorded'))
            for key, _label, _frag in TEXT_HINTS:
                if key not in texts:
                    continue
                body = clean_text(raw[texts[key]] if texts[key] < len(raw) else '', MAX_COMMENT)
                if not body:
                    continue
                if (rid, key) in seen:        # the same export listing a row twice
                    continue
                seen.add((rid, key))
                body = scrub_contact(body)
                src_sent = clean_text(raw[sentiments[key]], 40) if key in sentiments \
                    and sentiments[key] < len(raw) else ''
                cls = classify(body, src_sent)
                out['comments'].append({
                    'response_id': rid,
                    'field_key': key,
                    'field_label': FIELD_LABELS.get(key, key),
                    'text': body,
                    'venue_raw': venue_raw,
                    'show_raw': show_raw,
                    'show_date': show_date,
                    'show_time': show_time,
                    'recorded_at': recorded,
                    'source_sentiment': src_sent,
                    'sentiment': cls['sentiment'] if cls else sentiment_of(body, src_sent),
                    'is_technical': 1 if cls else 0,
                    'categories': cls['categories'] if cls else [],
                    'keywords': cls['keywords'] if cls else [],
                })
        if truncated:
            out['problems'].append('Stopped after %d responses — the rest of the file was '
                                   'not read.' % max_rows)
        dates = [c['show_date'] for c in out['comments'] if c['show_date']]
        if dates:
            out['date_from'], out['date_to'] = min(dates), max(dates)
        out['ok'] = bool(out['comments'])
        if not out['comments'] and not out['problems']:
            out['problems'].append('No comments in this file — every answer was blank.')
        return out
    except Exception as exc:                                  # never raise at a caller
        out['problems'].append('Could not read this file (%s).' % type(exc).__name__)
        return out


# ─── Show matching ──────────────────────────────────────────────────────────
# A candidate is a dict the caller builds from the DB:
#   {'id', 'name', 'venue', 'dates': {date, ...}, 'times': {(date, 'HH:MM'), ...}}
MATCH_MIN = 5          # a best score under this is "no confident match"
MATCH_MARGIN = 2       # the best must beat the runner-up by this much
# How much of a name a prefix has to carry. It is counted in LOOSE characters,
# so punctuation no longer pads it out, and it is lower than the 6 raw
# characters this started at because a candidate is already down to one venue
# on one date — 'BBMAK' has nothing else it could be that night.
LOOSE_MIN = 4


def _loose_prefix(prepped, long_loose, short_loose):
    """True when `short_loose` starts `long_loose` AND the longer name carries
    on at a word boundary.

    The boundary test is what makes a 4-character floor safe: 'common' IS the
    start of 'commonwealthjazznight', so without it the survey's "Common"
    would be read as "Commonwealth Jazz Night". The next character of the
    longer name — in the prepared text, before the key threw the punctuation
    away — has to be a space or a mark, not a letter or a digit. 'BBMAK - Back
    Here Live' passes, 'Commonwealth' does not.
    """
    if not short_loose or not long_loose.startswith(short_loose):
        return False
    seen = 0
    for i, ch in enumerate(prepped):
        if _is_loose(ch):
            seen += 1
            if seen == len(short_loose):
                nxt = prepped[i + 1:i + 2]
                return not nxt or not _is_loose(nxt)
    return False


def score_candidate(comment, cand):
    """(score, [reason]) for one candidate show. Score < 0 ⇒ disqualified."""
    reasons = []
    c_date = comment.get('show_date')
    dates = cand.get('dates') or set()
    times = cand.get('times') or set()
    if not c_date or c_date not in dates:
        return -1, ['no performance on %s' % (c_date or '?')]
    score = 1
    reasons.append('performance on %s' % c_date)
    c_time = (comment.get('show_time') or '').strip()
    if c_time and (c_date, c_time) in times:
        score += 2
        reasons.append('start time %s' % c_time)

    survey_raw = comment.get('show_raw') or ''
    survey_name, show_name = name_key(survey_raw), name_key(cand.get('name'))
    s_prep, d_prep = _loose_prep(survey_raw), _loose_prep(cand.get('name'))
    s_loose, d_loose = _loose_of(s_prep), _loose_of(d_prep)
    if not survey_name or not show_name:
        name_score = 0
    elif survey_name == show_name:
        name_score, why = 5, 'name matches'
    elif s_loose and s_loose == d_loose:
        name_score, why = 5, 'name matches apart from punctuation'
    elif (len(s_loose) >= LOOSE_MIN and d_loose.startswith(s_loose)
            and len(survey_raw) >= SHOW_NAME_TRUNC):
        # The export cuts the name off at SHOW_NAME_TRUNC, mid-word when it has
        # to ("Undertale: Determination Symph"), so this is the one prefix tier
        # that cannot ask for a word boundary — the cut IS inside a word.
        name_score, why = 4, 'name is the start of "%s"' % cand.get('name')
    elif len(s_loose) >= LOOSE_MIN and _loose_prefix(d_prep, d_loose, s_loose):
        name_score, why = 3, 'name is the start of "%s"' % cand.get('name')
    elif len(d_loose) >= LOOSE_MIN and _loose_prefix(s_prep, s_loose, d_loose):
        name_score, why = 3, 'show name is the start of the survey name'
    else:
        name_score = 0
    if name_score:
        score += name_score
        reasons.append(why)
    else:
        return -1, ['show name "%s" does not match "%s"'
                    % (comment.get('show_raw') or '?', cand.get('name') or '?')]

    v_survey, v_show = venue_key(comment.get('venue_raw')), venue_key(cand.get('venue'))
    if v_survey and v_show:
        if v_survey == v_show:
            score += 3
            reasons.append('venue matches')
        else:
            return -1, ['venue "%s" is not "%s"' % (comment.get('venue_raw'), cand.get('venue'))]
    return score, reasons


def choose_show(comment, candidates):
    """Pick the one show a comment belongs to.

    Returns (show_id or None, method, note). `method` is 'auto' or 'none';
    the note always says why, so an unmatched comment can be understood
    without re-running the match.
    """
    scored = []
    for cand in candidates or []:
        score, reasons = score_candidate(comment, cand)
        if score >= 0:
            scored.append((score, cand, reasons))
    if not scored:
        return None, 'none', 'no show with that name on that date'
    scored.sort(key=lambda t: (-t[0], t[1].get('id') or 0))
    best = scored[0]
    if best[0] < MATCH_MIN:
        return None, 'none', 'closest show scored too low (%s)' % '; '.join(best[2])
    if len(scored) > 1 and best[0] - scored[1][0] < MATCH_MARGIN:
        names = ', '.join(str(s[1].get('name') or s[1].get('id')) for s in scored[:3])
        return None, 'none', 'more than one show fits (%s)' % names
    return best[1].get('id'), 'auto', '; '.join(best[2])


# ─── The weekly report ──────────────────────────────────────────────────────
AREA_ORDER = ('ACOUSTICS', 'SPEAKERS/AUDIO', 'ASSISTIVE LISTENING',
              'LIGHTING', 'VIDEO/SCREENS', 'VISUAL/SIGHTLINES', 'OTHER TECHNICAL')


def _fmt_date(d):
    if isinstance(d, (datetime.date, datetime.datetime)):
        return d.strftime('%m/%d/%Y')
    return str(d or '')


def _fmt_long(d):
    if isinstance(d, (datetime.date, datetime.datetime)):
        return d.strftime('%b %-d, %Y') if sys.platform != 'win32' else d.strftime('%b %d, %Y')
    return str(d or '')


def subject_line(date_from, date_to, title='Technical Survey Comments'):
    """The e-mail subject the report is pasted under."""
    if date_from and date_to:
        span = ('%s – %s' % (_fmt_long(date_from), _fmt_long(date_to))
                if date_from != date_to else _fmt_long(date_from))
    else:
        span = 'no dates'
    return '%s — %s' % (title, span)


def report_text(comments, date_from=None, date_to=None, title='Technical Survey Comments'):
    """The whole report as plain text, ready to paste into an e-mail.

    `comments` are dicts with: show_date, venue, show, categories (keys),
    keywords, sentiment, text, field_label. This is THE builder — the Reports
    tab, its PDF and the copy button all print what this returns, so they
    cannot drift.
    """
    rows = list(comments or [])
    pos = [c for c in rows if c.get('sentiment') == 'positive']
    neg = [c for c in rows if c.get('sentiment') == 'negative']
    other = [c for c in rows if c.get('sentiment') not in ('positive', 'negative')]
    L = []
    L.append('Subject: ' + subject_line(date_from, date_to, title))
    L.append('')
    span = ('%s - %s' % (_fmt_date(date_from), _fmt_date(date_to))) if date_from and date_to else '—'
    L.append('%s (Date Range: %s)' % (title, span))
    L.append('Total: %d comment%s' % (len(rows), '' if len(rows) == 1 else 's'))
    L.append('Positive: %d | Negative: %d | Mixed/Neutral: %d' % (len(pos), len(neg), len(other)))
    L.append('')

    def block(heading, items, kw_label):
        L.append(heading)
        L.append('=' * len(heading))
        if not items:
            L.append('(none)')
            L.append('')
            return
        for c in sorted(items, key=lambda r: (str(r.get('show_date') or ''),
                                              str(r.get('venue') or ''))):
            L.append('%s | %s | %s' % (_fmt_date(c.get('show_date')),
                                       c.get('venue') or 'Unknown venue',
                                       c.get('show') or 'Unknown show'))
            kws = ', '.join(c.get('keywords') or [])
            L.append('%s: %s' % (kw_label, kws or ', '.join(
                CATEGORY_LABELS.get(k, k) for k in (c.get('categories') or []))))
            L.append('"%s"' % (c.get('text') or '').replace('\n', ' '))
            L.append('')

    block('POSITIVE TECHNICAL COMMENTS', pos, 'Technical aspects')
    block('NEGATIVE TECHNICAL COMMENTS', neg, 'Technical issues')
    if other:
        block('MIXED / NEUTRAL TECHNICAL COMMENTS', other, 'Technical aspects')

    L.append('SUMMARY BY TECHNICAL AREA')
    L.append('=' * len('SUMMARY BY TECHNICAL AREA'))
    areas = {}
    for c in rows:
        for key in (c.get('categories') or []):
            a = areas.setdefault(CATEGORY_LABELS.get(key, key.upper()),
                                 {'positive': 0, 'negative': 0, 'other': 0})
            s = c.get('sentiment')
            a['positive' if s == 'positive' else 'negative' if s == 'negative' else 'other'] += 1
    for name in AREA_ORDER:
        if name in areas:
            a = areas[name]
            L.append('%s: %d positive, %d negative, %d mixed/neutral'
                     % (name, a['positive'], a['negative'], a['other']))
    for name in sorted(k for k in areas if k not in AREA_ORDER):
        a = areas[name]
        L.append('%s: %d positive, %d negative, %d mixed/neutral'
                 % (name, a['positive'], a['negative'], a['other']))
    if not areas:
        L.append('(none)')
    L.append('')

    L.append('VENUE BREAKDOWN')
    L.append('=' * len('VENUE BREAKDOWN'))
    venues = {}
    for c in rows:
        v = venues.setdefault(c.get('venue') or 'Unknown venue',
                              {'total': 0, 'positive': 0, 'negative': 0, 'kw': {}})
        v['total'] += 1
        if c.get('sentiment') == 'positive':
            v['positive'] += 1
        elif c.get('sentiment') == 'negative':
            v['negative'] += 1
        if c.get('sentiment') == 'negative':
            for k in (c.get('keywords') or []):
                v['kw'][k] = v['kw'].get(k, 0) + 1
    for name in sorted(venues):
        v = venues[name]
        L.append('%s:' % name)
        L.append('- Total technical comments: %d' % v['total'])
        L.append('- Positive: %d | Negative: %d' % (v['positive'], v['negative']))
        top = sorted(v['kw'].items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        L.append('- Recurring issues: %s' % (', '.join('%s (%d)' % (k, n) for k, n in top)
                                             if top else 'none'))
        L.append('')
    if not venues:
        L.append('(none)')
        L.append('')
    return '\n'.join(L).rstrip() + '\n'


# ─── Self-test ──────────────────────────────────────────────────────────────
def self_test():
    ok = True

    def check(label, cond):
        nonlocal ok
        if not cond:
            ok = False
            print('FAIL  ' + label)
        return cond

    # Dates
    d, t = parse_show_datetime('Nov  8 2026  5:00PM')
    check('show datetime', (d, t) == (datetime.date(2026, 11, 8), '17:00'))
    check('midnight', parse_show_datetime('Nov 8 2026 12:00AM')[1] == '00:00')
    check('noon', parse_show_datetime('Nov 8 2026 12:30PM')[1] == '12:30')
    check('iso datetime', parse_show_datetime('2026-11-08 17:00:00')[1] == '17:00')
    check('junk datetime', parse_show_datetime('whenever') == (None, ''))
    check('recorded', parse_recorded('2026-11-16 19:28:46')
          == datetime.datetime(2026, 11, 16, 19, 28, 46))

    # Normalisers
    check('venue key', venue_key(' JUDSON&#39;S  LIVE ') == "judson's live")
    check('name key', name_key('Handel&#39;s   Messiah') == "handel's messiah")
    check('loose key', loose_key('Handel’s Messiah!') == 'handelsmessiah')
    check('loose key ampersand',
          loose_key('Aaron Diehl & Timo Andres') == loose_key('Aaron Diehl and Timo Andres'))
    check('loose key leading the', loose_key('The Golden Girls') == 'goldengirls')
    check('loose key accents', loose_key('Café Tacvbá') == 'cafetacvba')
    check('loose key punctuation only', loose_key('--- *** ...') == '')
    check('loose key entities', loose_key('Handel&#39;s Messiah') == 'handelsmessiah')
    check('scrub mail', scrub_contact('write me at a.b@c.com') == 'write me at [contact]')
    check('scrub phone', scrub_contact('call 407-555-0100 now') == 'call [contact] now')
    check('clean entities', clean_text('Handel&#39;s  Messiah') == "Handel's Messiah")

    # Classification — true positives
    for text, cat in (('Wonderful acoustics', 'acoustics'),
                      ('The sound was way too loud', 'audio'),
                      ("I couldn't hear the narrator", 'audio'),
                      ('Improve your listening system for hearing impaired', 'assistive'),
                      ('Better lighting please', 'lighting'),
                      ('the video screen was blurry', 'video'),
                      ('our view was obstructed by a pillar', 'sightlines'),
                      ('there were no technical problems', 'other_tech')):
        r = classify(text)
        check('technical: %s' % text, r and cat in r['categories'])

    # Classification — guarded false positives
    for text in ('Clean, bright bathrooms',
                 'They serve light bites before the show',
                 'From my point of view the staff were lovely',
                 'We prepaid for parking only to find it was blocked off for construction',
                 'I had been hearing good things about this place'):
        check('guarded: %s' % text, classify(text) is None)

    # Not technical at all
    check('plain praise', classify('The staff were friendly and the food was great') is None)
    check('ticket only', classify('The ticket fees were too high') is None)
    check('ticket + audio kept',
          classify('Ticket fees aside, the sound was terrible') is not None)

    # Sentiment
    check('source sentiment wins',
          sentiment_of('the sound was great', 'Very Negative') == 'negative')
    check('own sentiment neg', sentiment_of('I could not hear anything') == 'negative')
    check('own sentiment pos', sentiment_of('great acoustics') == 'positive')
    check('own sentiment mixed',
          sentiment_of('great show but the sound was poor') == 'mixed')
    check('own sentiment neutral', sentiment_of('I sat in row G') == 'neutral')

    # Parsing a small export
    sample = (
        'Survey Metadata - Recorded Date (+00:00 GMT),Contact Fields - Recipient Email,'
        '"Q3 - So that we can keep providing incredible experiences, please let us know wh...",'
        '"Q3 - So that we can keep providing incredible experiences, please let us know wh... - Sentiment",'
        'Q4 - Our goal is to provide incredible experiences for all our guests. Please le...,'
        'Embedded Data - Venue,Embedded Data - Show,Embedded Data - Date,'
        'Embedded Data - Show Type,_recordId\n'
        '2026-11-16 19:28:46,guest@example.com,Wonderful acoustics,Very Positive,'
        'The sound in the balcony was too quiet,STEINMETZ HALL,Handel&#39;s Messiah,'
        'Nov 15 2026  3:00PM,,R_abc\n'
        '2026-11-16 19:30:00,x@y.com,The staff were lovely,Positive,,'
        'JUDSON&#39;S LIVE,Tony Danza,Nov 13 2026  9:00PM,,R_def\n')
    res = parse_csv(sample)
    check('parse ok', res['ok'] and not res['problems'])
    check('parse rows', res['rows_read'] == 2)
    check('parse comments', len(res['comments']) == 3)
    check('parse show not show-type',
          all(c['show_raw'] in ("Handel's Messiah", 'Tony Danza') for c in res['comments']))
    c0 = res['comments'][0]
    check('parse entities', c0['show_raw'] == "Handel's Messiah")
    check('parse sentiment col', c0['source_sentiment'] == 'Very Positive')
    check('parse technical', c0['is_technical'] == 1 and 'acoustics' in c0['categories'])
    c1 = res['comments'][1]
    check('parse q4', c1['field_key'] == 'q4' and c1['is_technical'] == 1)
    check('parse q4 sentiment', c1['sentiment'] == 'negative')
    check('parse non-technical', res['comments'][2]['is_technical'] == 0)
    check('parse span', res['date_from'] == datetime.date(2026, 11, 13)
          and res['date_to'] == datetime.date(2026, 11, 15))
    check('no pii columns',
          all(k not in res['columns']['meta'] for k in ('email', 'first_name', 'last_name')))
    check('no email in text', all('@example.com' not in c['text'] for c in res['comments']))

    # A file whose comment column IS a contact column is refused
    bad = parse_csv('Contact Fields - Recipient Email,_recordId\nx@y.com,R_1\n')
    check('no comment cols refused', not bad['ok'] and bad['problems'])
    check('missing response id refused',
          not parse_csv('Q3 - so that we can keep providing incredible experiences\nhi\n')['ok'])
    check('empty file refused', not parse_csv('')['ok'])
    check('bytes input', parse_csv(sample.encode('utf-8'))['ok'])
    check('never raises', parse_csv(b'\xff\xfe\x00\x01')['ok'] is False)

    # Matching
    nov8 = datetime.date(2026, 11, 8)
    cands = [{'id': 1, 'name': 'Undertale: Determination Symphony',
              'venue': 'Walt Disney Theater', 'dates': {nov8}, 'times': {(nov8, '20:00')}},
             {'id': 2, 'name': 'Sonic Live In Concert', 'venue': 'Walt Disney Theater',
              'dates': {nov8}, 'times': {(nov8, '14:00')}}]
    truncated = {'show_raw': 'Undertale: Determination Symph', 'venue_raw': 'WALT DISNEY THEATER',
                 'show_date': nov8, 'show_time': '20:00'}
    sid, method, note = choose_show(truncated, cands)
    check('truncated name matches', (sid, method) == (1, 'auto'))
    exact = dict(truncated, show_raw='Sonic Live In Concert', show_time='14:00')
    check('exact name matches', choose_show(exact, cands)[0] == 2)
    wrong_venue = dict(truncated, venue_raw="JUDSON'S LIVE")
    check('venue mismatch refused', choose_show(wrong_venue, cands)[0] is None)
    wrong_day = dict(truncated, show_date=datetime.date(2026, 11, 9))
    check('wrong day refused', choose_show(wrong_day, cands)[0] is None)
    check('no candidates', choose_show(truncated, [])[0] is None)
    twins = [{'id': 3, 'name': 'Spamalot', 'venue': 'Walt Disney Theater',
              'dates': {nov8}, 'times': {(nov8, '19:30')}},
             {'id': 4, 'name': 'Spamalot', 'venue': 'Walt Disney Theater',
              'dates': {nov8}, 'times': {(nov8, '19:30')}}]
    sid, method, note = choose_show(
        {'show_raw': 'Spamalot', 'venue_raw': 'WALT DISNEY THEATER',
         'show_date': nov8, 'show_time': '19:30'}, twins)
    check('ambiguous refused', sid is None and 'more than one' in note)
    blank_venue = [{'id': 5, 'name': 'Spamalot', 'venue': '', 'dates': {nov8}, 'times': set()}]
    check('blank venue still matches',
          choose_show({'show_raw': 'Spamalot', 'venue_raw': 'WALT DISNEY THEATER',
                       'show_date': nov8, 'show_time': '19:30'}, blank_venue)[0] == 5)

    # Matching — the name drift the deterministic matcher used to fail on. One
    # candidate on one venue on one date, so the name test is all that decides.
    def name_case(survey, stored, want):
        cand = [{'id': 9, 'name': stored, 'venue': 'Walt Disney Theater',
                 'dates': {nov8}, 'times': {(nov8, '19:30')}}]
        got = choose_show({'show_raw': survey, 'venue_raw': 'WALT DISNEY THEATER',
                           'show_date': nov8, 'show_time': '19:30'}, cand)[0]
        check('name %s / %s -> %s' % (survey, stored, 'match' if want else 'no match'),
              (got == 9) == want)

    for survey, stored in (
            ('BBMAK', 'BBMAK - Back Here Live'),
            ("Handel's Messiah", 'Handel’s Messiah'),
            ('Undertale: Determination Symph', 'Undertale - Determination Symphony'),
            ('THE PHANTOM - Echoes of the', 'The Phantom: Echoes of the Opera'),
            ('Aaron Diehl & Timo Andres', 'Aaron Diehl and Timo Andres'),
            ('AARON DIEHL & TIMO ANDRES', 'Aaron Diehl and Timo Andres'),
            ('Django Festival All-Stars', 'Django Festival Allstars'),
            ('Golden Girls', 'The Golden Girls: The Laughs Continue'),
            ('Spamalot', 'Spamalot'),
            ('Cafe Tacvba', 'Café Tacvbá')):
        name_case(survey, stored, True)
    for survey, stored in (
            # Different name, same person — only the AI pass can place this one.
            ('Tony Danza', 'An Evening with Tony Danza'),
            # The risk the 4-character floor introduces: 'common' really is the
            # start of 'commonwealthjazznight'. The word boundary is the guard.
            ('Common', 'Commonwealth Jazz Night'),
            # Nothing left to compare after normalising must match nothing.
            ('--- ***', 'Spamalot'),
            ('Spamalot', '--- ***')):
        name_case(survey, stored, False)

    # Two candidates that both match loosely are still a refusal, not a guess.
    loose_twins = [{'id': 11, 'name': "Handel's Messiah", 'venue': 'Walt Disney Theater',
                    'dates': {nov8}, 'times': {(nov8, '19:30')}},
                   {'id': 12, 'name': 'Handel’s Messiah', 'venue': 'Walt Disney Theater',
                    'dates': {nov8}, 'times': {(nov8, '19:30')}}]
    sid, method, note = choose_show(
        {'show_raw': "Handel's Messiah", 'venue_raw': 'WALT DISNEY THEATER',
         'show_date': nov8, 'show_time': '19:30'}, loose_twins)
    check('loose ambiguity refused', sid is None and 'more than one' in note)

    # Report text
    txt = report_text([
        {'show_date': nov8, 'venue': 'Walt Disney Theater', 'show': 'Spamalot',
         'categories': ['audio'], 'keywords': ['sound'], 'sentiment': 'negative',
         'text': 'The sound was poor', 'field_label': 'How we can improve'},
        {'show_date': nov8, 'venue': "Judson's Live", 'show': 'Tony Danza',
         'categories': ['acoustics'], 'keywords': ['acoustics'], 'sentiment': 'positive',
         'text': 'Great acoustics', 'field_label': 'What made it great'},
    ], nov8, nov8)
    check('report subject', txt.startswith('Subject: Technical Survey Comments — '))
    check('report totals', 'Total: 2 comments' in txt and 'Positive: 1 | Negative: 1' in txt)
    check('report areas', 'SPEAKERS/AUDIO: 0 positive, 1 negative' in txt)
    check('report venues', "Judson's Live:" in txt and 'Walt Disney Theater:' in txt)
    check('report empty', 'Total: 0 comments' in report_text([]))
    check('subject no dates', 'no dates' in subject_line(None, None))

    # 3.66.4: the AI's verdict is bounded by what the words can support.
    check('hint: staff', supported_areas('We always have a wonderful time. The staff is always very friendly and helpful.') == [])
    check('hint: traffic', supported_areas('Traffic leaving the theater is horrible!') == [])
    check('hint: wine', supported_areas('The show was fantastic, Enjoyed the wine And food. The parking that we purchased through you made it easy.') == [])
    check('hint: performer', supported_areas('Excellent performance by Lindsey Stirling') == [])
    check('hint: lights', 'lighting' in supported_areas('all the white lights constantly in our faces'))
    check('hint: words', 'audio' in supported_areas('we had difficulty understanding the words'))
    check('hint: dark trip', 'lighting' in supported_areas('so dark I tripped on the stairs'))
    check('hint: screen', 'video' in supported_areas('the side screen kept freezing'))
    check('hint: loop', 'assistive' in supported_areas('the hearing loop did not work'))
    for bad in ('the band was amazing', 'the singer was wonderful', 'great performance, beautiful voices',
                'we enjoyed the music', 'the staff assisted us to our seats', 'accessible parking was full',
                'Michelle at the box office was lovely', 'booked it on tripadvisor', 'Spotless restrooms',
                'Black Violin was incredible', 'it took years to get here'):
        check('hint refuses: ' + bad, supported_areas(bad) == [])
    for good, area in (("couldn't make out what they were saying", 'audio'), ('the actors were mumbling', 'audio'),
                       ('I needed earplugs', 'audio'), ('pitch black in the aisles', 'lighting'),
                       ('the hall resonance was off', 'acoustics'), ('the supertitles were too small', 'assistive'),
                       ('the soloist was under-miked', 'audio'), ('she tripped in the dark', 'lighting')):
        check('hint keeps: ' + good, area in supported_areas(good))
    print('guest_survey self-test: ' + ('OK' if ok else 'FAILED'))
    return 0 if ok else 1


def _summarise(path):
    with open(path, 'rb') as fh:
        res = parse_csv(fh.read())
    print('%s\n  rows=%d comments=%d technical=%d span=%s..%s' % (
        path, res['rows_read'], len(res['comments']),
        sum(c['is_technical'] for c in res['comments']),
        res['date_from'], res['date_to']))
    for p in res['problems']:
        print('  ! ' + p)
    tech = [c for c in res['comments'] if c['is_technical']]
    print(report_text([dict(c, venue=c['venue_raw'], show=c['show_raw']) for c in tech],
                      res['date_from'], res['date_to']))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            _summarise(arg)
        sys.exit(0)
    sys.exit(self_test())
