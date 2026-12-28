"""ai_module — local Ollama per server, the AI job queue, the weekly post-show
report and its weekly e-mail (3.55.0).

Never imports app.py: ONE ai_module.register(app, **deps) call wires it in.
The rules (keep every one):

* Ollama has NO authentication, so each server only ever talks to the Ollama
  on its OWN machine (ollama_client.validate_url: localhost / 127.x / ::1).
  `OLLAMA_URL` in .env overrides the shared setting per machine and is held
  to the same rule. The one exception (3.61.0) is an AI NODE (ai_node/): a
  box with no database access running Ollama on its own loopback behind a
  pinned-HTTPS, signed front end. An app server whose .env sets AI_NODE_URL
  / AI_NODE_SECRET / AI_NODE_CERT_SHA256 sends its model calls there; it
  still claims the job, builds the prompt and writes every result itself.
* Each worker PROCESS probes its own Ollama (`probe_refresh`, every 60 s, NOT
  leader-gated: the answer is per machine) and the cluster heartbeat
  publishes it (cluster_instances.ai_state / ai_checked_at). Settings → AI
  lists every server: installed / running / version / model present.
* A server without a working Ollama NEVER calls one. All AI work is a row in
  `ai_jobs`, claimed (`FOR UPDATE SKIP LOCKED`) only by a worker whose own
  probe passes; the browser polls the job. Inference claims also take an
  `ai_sessions` slot in the SAME transaction under
  pg_advisory_xact_lock(hashtext('ai_sessions')) — that is the
  ai_max_sessions limit, cluster-wide, with no count-then-insert race.
  Slots carry test_mode (3.56.2) and every count / prune filters on it, so
  a TEST_MODE server sharing production's DB never uses or prunes
  production's slots.
* No connection or transaction is held across an Ollama call. Every progress
  write is guarded by `claimed_instance = <this process> AND status =
  'running'`, so a worker that lost its claim (stale-recovered) stops.
* A 'running' job whose heartbeat is > 4 min old is re-queued (twice at
  most, then 'interrupted'); a queued job nobody can take errors out
  ('no_ai_server'; 'ai_busy' when a capable server exists but every slot
  stayed busy). Weekly runs may hold at most limit-1 slots and extract is
  claimed first, so long runs never lock out AI Extract. Jobs carry test_mode: a TEST_MODE server only ever
  claims test jobs and production never claims them.
* Prompts, documents, notes, comments and model output never go to syslog,
  audit, a URL, localStorage or an e-mail subject (ids, counts and error
  codes only). Extract payloads/results are cleared when done / within the
  hour; weekly results are kept (re-download never re-runs the model).
* Weekly summary: labor $ only for viewers with labor-report permission (a
  manual run is created with_labor=1 only for them, and a with_labor run is
  404 for everyone else; the e-mail's run is with_labor=1 and each recipient
  gets the PDF their own access allows, 3.98.2); $ and headcounts are never sent to the model; amounts,
  e-mails, phone numbers and known names are scrubbed before the model sees
  text. A run has 3 min per show with notes + 5 min for the weekly call
  (at least 30 min, no cap; no show cap since 3.79.3): past it the rest falls back (partial),
  it never fails. Model output is shared by model_hash (labor-free), so the
  same week with / without labor (or the e-mail) runs the model once.
* Rental $ (3.58.0): every weekly run's facts carry billed in-house gear and
  external rentals per show (app.py `_report_rental_totals`, the Reports'
  own reader). Never sent to the model; the PDF prints them only when the
  VIEWER may see asset $ (`can_report_assets`; for an e-mail recipient,
  `_money_access`, 3.98.2).
* Transcripts (3.58.0): every model call (`_chat`) is recorded on the job
  (`transcript_json`: what was sent, the answer, time, error) for Settings →
  AI → History, admin only. Trimmed after _TX_KEEP_DAYS, dropped by
  on_show_delete, never logged or put in a URL.
* Guest survey review (3.63.0): one background job per import reads the
  comments the keyword filter in guest_survey.py already judged and places
  the ones whose show name it could not. It never overwrites that judgement
  (guest_comments_module owns the ai_* columns), it may only use the seven
  known area keys and the show ids the code itself computed, and a run that
  runs out of budget finishes 'done' partial with everything it wrote.
* The weekly e-mail is leader-gated, off by default, claimed once per week
  (ai_weekly_email_log, INSERT … ON CONFLICT DO NOTHING) before anything is
  enqueued, and delivered once (status queued → sending is the claim).
  Recipients are re-checked against the Reports permission at send. Mail
  goes only through the injected send_email (the TEST_MODE chokepoint).
"""
import hashlib
import json
from urllib.parse import urlparse
import re
import socket
import threading
import time
from datetime import date, datetime, timedelta, time as dtime

from flask import abort, jsonify, render_template, session, Response

import app_config
import db_adapter
import ollama_client as oc
import server_unit

_d = {}
HOST = socket.gethostname()

KIND_PULL = 'pull_model'
WEEKLY = 'weekly_postshow'
GUEST = 'guest_review'        # the guest-survey review pass (3.63.0)
# Projects → Meetings: AI-suggested action items from a meeting's notes
# (3.75.0). Project text stays OUT of ai_jobs: the payload is {pid, mid}, the
# executor reads the note at run time through projects_meetings_module and
# writes the suggestions onto pm_meetings; result_json holds a count and NO
# transcript is kept (_NO_TX_KINDS). Its own prompt version, like GUEST.
PM_ACTION = 'pm_action_items'
PM_PROMPT_VERSION = 1
# Settings → AI → Chat (3.96.0): one admin's own conversation with the local
# Ollama or the AI node. The text lives in ai_chat_messages (per user, private:
# no admin sees another's); the job carries {target} only and keeps NO
# transcript. A 'local' chat runs on the Ollama of the server the person is
# signed in to (target_host), a 'node' chat on the AI node — never failed over
# to the other side (the person picked it).
CHAT = 'ai_chat'
_CHAT_TEXT_MAX = 8000         # one message typed
_CHAT_KEEP = 400              # messages kept per person (oldest dropped)
_CHAT_CTX_MSGS = 40           # newest messages sent to the model (node cap: 50)
_CHAT_CTX_CHARS = 24000       # ... and at most this much text
_CHAT_SYSTEM = ('You are a helpful assistant inside 321Theater, a production-management tool '
                'for a performing arts center. Answer clearly and briefly. Plain text; short '
                'lists are fine.')
KINDS_INFER = ('extract', WEEKLY, GUEST, PM_ACTION, CHAT)
# Kinds whose model calls are never recorded in transcript_json (Settings →
# AI → History would not list them anyway, but the column is in every
# backup): the meeting notes the model read are a project's private text.
_NO_TX_KINDS = (PM_ACTION, CHAT)
PROMPT_VERSION = 9          # 3.59.0 context + analysis; 3.60.0 wording; 3.62.0 guest; 3.66.4 strict guest technical; 3.74.0 PM / guest sources; 3.86.0 short issue titles
# The guest-comment classifier has its OWN version from 3.74.0: it is stamped
# on every comment (ai_prompt_version) and an older stamp means "read it
# again", so a weekly-prompt change must not send every stored comment back
# through the model (and the discard after it). Bump this one only when the
# guest prompts change.
GUEST_PROMPT_VERSION = 6
                            # comments; 3.63.0 the guest review prompts
MAX_RANGE_DAYS = 14
MAX_LIVE_WEEKLY = 3
_WEEKLY_BUDGET_S = 1800       # one weekly run, all model calls together (at least)
_WEEKLY_PER_SHOW_S = 180      # one show's summary call(s); the run gets this per show,
                              # no overall cap (3.79.3: the AI box exists for this job)
_REDUCE_RESERVE_S = 300       # kept back from the per-show calls for the reduce
_GUEST_BUDGET_S = 900         # one guest review, all model calls together
_GUEST_BATCH = 25             # comments per classify call
_GUEST_BATCH_MIN = 5          # a failed batch is retried halved down to this (3.70.0)
_GUEST_ASK_MAX = 4            # times one comment is sent before a run gives up on it (3.74.0)
_GUEST_SWEEP_EVERY_S = 600    # how often a worker looks for unread guest comments (3.74.0)
_GUEST_SWEEP_GAP = '30 minutes'  # at most one automatic review per this long (3.74.0)
_GUEST_SWEEP_IDLE_GAP = '6 hours'  # ... after an automatic one that read nothing
_GUEST_TEXT_MAX = 600         # one comment, in the prompt
_GUEST_MATCH_MAX = 12         # comments per match call
_GUEST_CALL_MIN = 20          # below this much budget left, stop instead of starting a call
_PROBE_FRESH_S = 150          # a local probe older than this doesn't count
_PEER_FRESH_S = 180           # same for a peer's published probe
_MAX_LOCAL_RUNS = 2           # jobs one worker process runs at once
_WAIT_STAGE = 'Waiting for a free AI slot'
_JOB_COLS = ('id, kind, status, test_mode, requested_by, show_id, target_host, period_start, '
             'period_end, with_labor, auto, stage, progress_done, progress_total, claimed_by, '
             'claimed_instance, model, attempts, ai_session_id, input_hash, prompt_version, '
             'show_ids, payload_json, result_json, partial, error_code, message, cancel_requested, '
             'model_hash')

_STATE_LOCK = threading.Lock()
_STATE = {'enabled': False, 'checked': 0}
_RUN_LOCK = threading.Lock()
_RUNNING = [0]
_ENV_WARNED = set()


class _Cancelled(Exception):
    pass


class _Lost(Exception):
    """This worker no longer owns the job (recovered / cancelled elsewhere)."""


def _log():
    return _d['syslog_logger']


def set_instance_id(v):
    """This worker's own id (3.101.0: set after the fork). Every job claim is
    guarded by it, so two workers must never share one."""
    _d['instance_id'] = v


def _tm():
    return 1 if _d.get('test_mode') else 0


# ── settings ──────────────────────────────────────────────────────────────────

def _setting(k, default=''):
    return _d['get_app_setting'](k, default)


def enabled():
    try:
        return _setting('ollama_enabled', '0') == '1'
    except Exception:
        return False


def _env_model(key='OLLAMA_MODEL'):
    """This server's .env model override ('' = unset or invalid, logged once)."""
    try:
        m = (app_config.get(key) or '').strip()
    except Exception:
        return ''
    if m and not oc.valid_model(m):
        if (key, m) not in _ENV_WARNED:
            _ENV_WARNED.add((key, m))
            _log().error(f'CONFIG_INVALID key={key} reason=bad_name')
        return ''
    return m


def local_model():
    """The model THIS server's own Ollama runs (3.60.0): .env OLLAMA_MODEL,
    else the shared Settings → AI "Local model". Servers may differ (a
    small model on a test box, a larger one in production)."""
    env = _env_model()
    if env:
        return env
    m = (_setting('ollama_model', 'llama3.2') or '').strip()
    return m if oc.valid_model(m) else 'llama3.2'


def node_model():
    """The model this server asks the AI node for (3.61.1): .env
    AI_NODE_MODEL, else Settings → AI → AI node "Node model", else the
    local model (one model everywhere, as before)."""
    env = _env_model('AI_NODE_MODEL')
    if env:
        return env
    m = (_setting('ai_node_model', '') or '').strip()
    return m if oc.valid_model(m) else local_model()


def model():
    """The model a job claimed HERE now would run on: the AI node's model
    when the node is the first choice, else the local model. Stamped in
    ai_jobs.model at claim; output is reused only from a job that ran on
    the same model (a run that failed over to the other model is never
    reused — see _finish)."""
    t = _targets()
    return t[0][1] if t else local_model()


def model_source():
    return 'env' if _env_model() else 'settings'


def node_model_source():
    if _env_model('AI_NODE_MODEL'):
        return 'env'
    return 'settings' if oc.valid_model((_setting('ai_node_model', '') or '').strip()) else 'local'


def _env_url():
    try:
        return (app_config.get('OLLAMA_URL') or '').strip()
    except Exception:
        return ''


_NODE_KEYS = ('AI_NODE_URL', 'AI_NODE_SECRET', 'AI_NODE_CERT_SHA256')
_NODE_SETTING_KEYS = ('ai_node_enabled', 'ai_node_url', 'ai_node_secret', 'ai_node_cert_sha256')
_NODE_OFF = ('off', 'none', 'disabled', '0')
_NODE_CACHE = {'at': 0.0, 'val': None}
_NODE_CACHE_S = 15
_NODE_CACHE_LOCK = threading.Lock()


def clear_node_cache():
    with _NODE_CACHE_LOCK:
        _NODE_CACHE.update(at=0.0, val=None)


def node_settings():
    """(source, url, secret, fingerprint) of the AI node this server should
    use (3.61.1):
      'env'      — this server's .env sets AI_NODE_* (wins, per server)
      'env-off'  — .env AI_NODE_URL=off: this server never uses a node
      'settings' — Settings → AI → AI node (shared by every server on the DB)
      'none'     — no node.
    The DB values are cached 15 s per process (cleared on save here)."""
    try:
        env = [str(app_config.get(k) or '').strip() for k in _NODE_KEYS]
    except Exception:
        env = ['', '', '']
    if env[0].lower() in _NODE_OFF:
        return 'env-off', '', '', ''
    shared = env[0].lower() == 'shared'
    if shared:
        # AI_NODE_URL=shared (3.61.2): use the node from Settings → AI —
        # the explicit per-server opt-in a TEST_MODE server needs.
        env = ['', '', '']
    if any(env):
        # Partly set (e.g. a leftover secret with no URL) is 'env' too: _node
        # then refuses it and logs CONFIG_INVALID — never a silent fallback.
        return ('env',) + tuple(env)
    if _d.get('test_mode') and not shared:
        # A TEST_MODE server never joins the shared (production) node on its
        # own: only when its OWN .env names a node or says AI_NODE_URL=shared.
        return 'none', '', '', ''
    now = time.monotonic()
    with _NODE_CACHE_LOCK:
        if _NODE_CACHE['val'] is not None and now - _NODE_CACHE['at'] < _NODE_CACHE_S:
            return _NODE_CACHE['val']
    vals = {k: str(_setting(k, '') or '').strip() for k in _NODE_SETTING_KEYS}
    if vals['ai_node_enabled'] == '1' and vals['ai_node_url']:
        val = ('settings', vals['ai_node_url'], vals['ai_node_secret'], vals['ai_node_cert_sha256'])
    else:
        val = ('none', '', '', '')
    with _NODE_CACHE_LOCK:
        _NODE_CACHE.update(at=now, val=val)
    return val


def _node():
    """The AI node this server uses (normalized base URL), or None. Pushed
    into ollama_client.set_node (rebuilt only when the values change). A
    half-set or invalid configuration is NOT used (logged once per value) —
    the server then uses its own Ollama, if any."""
    src, url, secret, fp = node_settings()
    if src in ('none', 'env-off'):
        oc.set_node(None, None, None)
        return None
    if not url:
        ok, msg = False, 'AI_NODE_URL is empty but other AI_NODE_* keys are set (partial .env)'
    else:
        ok, msg = oc.set_node(url, secret, fp)
    if not ok:
        oc.set_node(None, None, None)
        k = ('n', src, url, hashlib.sha256(secret.encode()).hexdigest(), fp)
        if k not in _ENV_WARNED:
            _ENV_WARNED.add(k)
            _log().error(f'CONFIG_INVALID key=AI_NODE source={src} reason='
                         + re.sub(r'[^A-Za-z0-9_]+', '_', msg)[:60])
        return None
    return oc.node_base()


def node_source():
    return node_settings()[0]


def local_url():
    """This machine's Ollama: .env OLLAMA_URL (per server) else the shared
    setting; both localhost-only. An invalid value falls back (logged once)."""
    env = _env_url()
    if env:
        ok, _m, norm = oc.validate_url(env)
        if ok:
            return norm
        if env not in _ENV_WARNED:
            _ENV_WARNED.add(env)
            _log().error('CONFIG_INVALID key=OLLAMA_URL reason=not_localhost')
    ok, norm = _stored_url()
    return norm if ok else oc.DEFAULT_URL


def _ready(side, mdl):
    """A probed side (this machine's Ollama or the AI node) is ready for a
    model call: answering, has the model THIS server would ask it for, and
    (node) allowed to serve it."""
    return bool(side and side.get('running') and side.get('has_model')
                and side.get('model') == mdl and not side.get('not_allowed'))


def _targets():
    """[(base, model)] — where to send a model call, in order (3.61.1). The AI node first when
    its last probe found it answering with the model; this machine's Ollama
    next when it has the model; a node whose probe failed (or is unknown)
    last — so a node that is down costs no time while this server's own
    Ollama can do the work, and the node is still tried when nothing else
    can. A failover only happens when NOTHING reached a model (see _chat)."""
    st = local_state()
    nd = st.get('node') or {}
    nb = _node()
    lb, lm = local_url(), local_model()
    nm = node_model() if nb else ''
    ok_local, ok_node = _ready(st, lm), _ready(nd, nm)
    out = []
    if nb and ok_node:
        out.append((nb, nm))
    if ok_local:
        out.append((lb, lm))
    if nb and (nb, nm) not in out:
        out.append((nb, nm))
    if not nb and (lb, lm) not in out:
        out.append((lb, lm))
    return out


def _stored_url():
    """(valid, normalized) for the shared ollama_url setting. A value that
    fails the localhost rule (e.g. a GPU host saved before 3.55.0) is
    ignored — logged once per value and flagged on Settings → AI."""
    raw = _setting('ollama_url', oc.DEFAULT_URL) or oc.DEFAULT_URL
    ok, _m, norm = oc.validate_url(raw)
    if not ok and ('s', raw) not in _ENV_WARNED:
        _ENV_WARNED.add(('s', raw))
        _log().error('CONFIG_INVALID key=ollama_url reason=not_localhost')
    return ok, norm


def stored_url_ignored():
    """True when this server is using the default because the saved
    setting is not a localhost URL (and no .env OLLAMA_URL overrides it)."""
    return url_source() == 'settings' and not _stored_url()[0]


def url_source():
    """Where THIS machine's Ollama URL comes from (the node is separate)."""
    env = _env_url()
    return 'env' if env and oc.validate_url(env)[0] else 'settings'


# ── context window (3.66.7) ───────────────────────────────────────────────────
# Setting ai_num_ctx: 'auto' (default) = the model's OWN maximum context
# length (Ollama /api/show, read by the probe), or a fixed number of tokens.
# On the AI node it is capped by the node's NODE_MAX_CTX; on this server's
# own Ollama (CPU, shared with the app) by LOCAL_CTX_CAP. One fixed window
# per (target, model) on purpose: Ollama reloads a model whenever num_ctx
# changes, so the window never varies call to call - and a warm-up (Load
# now) uses the same one.
CTX_CHOICES = ('auto', '8192', '16384', '32768', '65536', '131072', '262144')
LOCAL_CTX_CAP = 32768
_CTX_FALLBACK = 32768          # model maximum unknown (an older node / Ollama)


def ctx_setting():
    v = str(_setting('ai_num_ctx', 'auto') or 'auto').strip().lower()
    return v if v in CTX_CHOICES else 'auto'


def window_for(base):
    """The num_ctx every call to `base` uses: (tokens, model_max, cap)."""
    st = local_state()
    is_node = oc.is_node(base)
    side = (st.get('node') or {}) if is_node else st
    model_max = side.get('ctx') if isinstance(side.get('ctx'), int) else None
    cap = side.get('max_ctx') if is_node else LOCAL_CTX_CAP
    cap = cap if isinstance(cap, int) and cap > 0 else (32768 if is_node else LOCAL_CTX_CAP)
    want = ctx_setting()
    n = (model_max or _CTX_FALLBACK) if want == 'auto' else int(want)
    if model_max:
        n = min(n, model_max)
    n = max(2048, min(n, cap))
    return n, model_max, cap


def slot_limit():
    try:
        n = int(str(_setting('ai_max_sessions', '2')).strip())
    except (TypeError, ValueError):
        n = 2
    return min(10, max(1, n))


def weekly_slot_limit():
    """Slots weekly runs may hold at once: all but one (so AI Extract is
    never locked out by long runs), or the only one when the limit is 1."""
    n = slot_limit()
    return n - 1 if n > 1 else 1


# ── local probe (per process) ─────────────────────────────────────────────────

_PROBE_LOCK = threading.Lock()


def probe_refresh():
    """Scheduler job, every 60 s in EVERY worker (not leader-gated).
    Single-flight per process: a probe already running answers for both."""
    if not _PROBE_LOCK.acquire(blocking=False):
        return local_state()
    try:
        return _probe_refresh()
    finally:
        _PROBE_LOCK.release()


def _probe_refresh():
    try:
        on = enabled()
        m = local_model()
        nb = _node()
        if not on:
            st = {'installed': oc.installed(), 'running': False, 'version': '', 'models': [],
                  'has_model': False, 'err': '', 'ms': None, 'checked': time.time()}
            st['node'] = None
        else:
            # Both, separately (3.61.1): this machine's Ollama AND the node,
            # so a node outage falls back to the local model.
            st = oc.probe(local_url(), m)
            if nb:
                nm = node_model()
                st['node'] = oc.probe(nb, nm)
                st['node']['model'] = nm
                # Installed is not enough: the node refuses (model_not_allowed)
                # any model outside its NODE_MODELS, so such a node is NOT
                # ready for this model (3.66.3). [] / None = any / unknown.
                al = st['node'].get('allowed')
                st['node']['not_allowed'] = bool(isinstance(al, list) and al
                                                 and not any(_node_allows(nm, a) for a in al))
            else:
                st['node'] = None
        st['via_node'] = bool(nb)
        st['node_source'] = node_source()
        st['enabled'] = on
        st['model'] = m
    except Exception as e:
        st = {'enabled': False, 'running': False, 'err': type(e).__name__, 'checked': time.time()}
    with _STATE_LOCK:
        prev = dict(_STATE)
        # The context window must not flicker with one failed probe (3.66.7
        # review): keep the last known model maximum / node cap for the same
        # model until a probe reads a new one, so every call keeps one num_ctx.
        if prev.get('model') == st.get('model') and not st.get('ctx') and prev.get('ctx'):
            st['ctx'] = prev['ctx']
        pn, nn = prev.get('node') or {}, st.get('node')
        if isinstance(nn, dict) and pn.get('model') == nn.get('model'):
            for k in ('ctx', 'max_ctx'):
                if not nn.get(k) and pn.get(k):
                    nn[k] = pn[k]
        _STATE.clear()
        _STATE.update(st)
    _log_transitions(prev, st)
    return st


def _log_transitions(prev, st):
    """Syslog when this server's own Ollama or its AI node stops / starts
    answering, or the model goes missing / comes back (codes only). Every
    worker probes; only the server's lead worker writes the line (3.101.0)."""
    if not st.get('enabled') or not server_unit.is_lead():
        return
    first = not prev.get('checked') or not prev.get('enabled')
    def _side(name, a, b):
        if b is None:                       # node removed from the configuration
            if a:
                _log().info(f'AI_{name}_REMOVED host={HOST}')
            return
        unknown = first or a is None        # no earlier observation of this side
        a, b = a or {}, b or {}
        if unknown and not b.get('running'):
            _log().error(f'AI_{name}_DOWN host={HOST} err={(b.get("err") or "unknown")[:40]}')
            return
        if bool(a.get('running')) != bool(b.get('running')):
            if b.get('running'):
                _log().info(f'AI_{name}_UP host={HOST} model={b.get("model") or ""} '
                            f'has_model={1 if b.get("has_model") else 0}')
            else:
                _log().error(f'AI_{name}_DOWN host={HOST} err={(b.get("err") or "unknown")[:40]}')
        elif b.get('running') and bool(a.get('has_model')) != bool(b.get('has_model')):
            _log().warning(f'AI_{name}_MODEL host={HOST} model={b.get("model") or ""} '
                           f'has_model={1 if b.get("has_model") else 0}')
    try:
        # The local side matters only where Ollama is installed (a node-only
        # server would log LOCAL_DOWN forever otherwise).
        if st.get('installed') or prev.get('installed'):
            _side('LOCAL', prev, st)
        if prev.get('node') is not None or st.get('node') is not None:
            _side('NODE', None if first else prev.get('node'), st.get('node'))
    except Exception:
        pass


def local_state():
    with _STATE_LOCK:
        return dict(_STATE)


def local_ok(kind='infer'):
    """Can THIS process run the job: its own Ollama or its AI node answers
    (with the model, for inference)?"""
    st = local_state()
    if not st.get('enabled'):
        return False
    if time.time() - (st.get('checked') or 0) > _PROBE_FRESH_S:
        return False
    nd = st.get('node') or {}
    if kind == KIND_PULL:
        return bool(st.get('running') or nd.get('running'))
    return _ready(st, local_model()) or _ready(nd, node_model())


def heartbeat_state():
    """(json text, utc datetime) for cluster_instances — no model list, no
    error text beyond a code."""
    st = local_state()
    if not st.get('checked'):
        return None, None
    doc = {'en': 1 if st.get('enabled') else 0, 'inst': 1 if st.get('installed') else 0,
           'run': 1 if st.get('running') else 0, 'ver': (st.get('version') or '')[:40],
           'model': (st.get('model') or '')[:200], 'has': 1 if st.get('has_model') else 0,
           'n': len(st.get('models') or []), 'err': (st.get('err') or '')[:40], 'ms': st.get('ms'),
           'node': 1 if st.get('via_node') else 0, 'ld': 1 if st.get('loaded') else 0,
           # local-only (3.61.1); run / has stay "can do AI" for 3.61.0 peers
           'lrun': 1 if st.get('running') else 0, 'lhas': 1 if st.get('has_model') else 0}
    nd = st.get('node')
    if nd and nd.get('running'):
        # Old (3.61.0) peers read only run / has: true when EITHER side can
        # do the work, so a node-only server still counts as capable there.
        doc['run'] = 1
        if nd.get('has_model') and not nd.get('not_allowed'):
            doc['has'] = 1
    if nd:                      # 3.61.1: the node's own state, beside the local one
        doc.update(nrun=1 if nd.get('running') else 0,
                   nhas=1 if (nd.get('has_model') and not nd.get('not_allowed')) else 0,
                   nna=1 if nd.get('not_allowed') else 0,
                   nmodel=(nd.get('model') or '')[:200],
                   nld=1 if nd.get('loaded') else 0,
                   # what is loaded on the node right now (3.96.0; names only)
                   nps=[str(x)[:80] for x in (nd.get('running_models') or [])][:6]
                       if nd.get('running_models') is not None else None,
                   # installed there (3.96.0; first few names, + count in nn)
                   nin=[str(x)[:80] for x in (nd.get('models') or [])][:6],
                   nn=len(nd.get('models') or []),
                   nver=(nd.get('version') or '')[:40], nerr=(nd.get('err') or '')[:40],
                   # Settings → Cluster lists the node as a member (3.88.0):
                   # its host name, node-script version, probe time, and
                   # where this server's node setting comes from.
                   nhost=re.sub(r'[^A-Za-z0-9._-]', '', nd.get('node_host') or '')[:64],
                   nnv=(nd.get('node_version') or '')[:16],
                   nms=nd.get('ms') if isinstance(nd.get('ms'), int) else None,
                   nsrc=(st.get('node_source') or '')[:10],
                   # the configured address's host — so a server that can't
                   # reach the node is still listed against that node
                   ncfg=node_configured()[1][:110])
    return json.dumps(doc, separators=(',', ':')), datetime.utcfromtimestamp(st['checked'])


def cluster_nodes(peers):
    """The AI node(s) the cluster's servers reach, for Settings → Cluster
    (3.88.0). The node itself writes nothing to the database (it has no DB
    access by design), so it is listed from what the app servers publish in
    their heartbeat: each server's freshest probe of its node. `peers` =
    cluster_instances rows (dicts with ip, hostname, ai_state,
    ai_checked_at). One entry per node host; never raises; no URL, secret
    or error text beyond a code."""
    nodes = {}
    try:
        best = {}                   # (ip, hostname) -> (checked_at, doc)
        for p in peers or []:
            raw = p.get('ai_state')
            if not raw:
                continue
            try:
                doc = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            key = (p.get('ip') or '', p.get('hostname') or '')
            at = p.get('ai_checked_at')
            cur = best.get(key)
            if cur is None or (at and (cur[0] is None or at > cur[0])):
                best[key] = (at, doc)
        for (ip, hostname), (at, doc) in best.items():
            if not doc.get('en') or 'nrun' not in doc:
                continue            # AI off, or this server has no node
            host = str(doc.get('nhost') or '')[:64]
            cfg = str(doc.get('ncfg') or '')[:110]
            key = cfg or host or '?'
            n = nodes.setdefault(key, {
                'host': host, 'address': cfg, 'running': False, 'has_model': False,
                'not_allowed': False, 'loaded': False, 'models': set(),
                'running_models': None, 'installed': set(), 'installed_count': 0,
                'ollama_version': '', 'node_version': '', 'checked_at': None,
                'ms': None, 'servers': []})
            up = bool(doc.get('nrun'))
            n['servers'].append({'ip': ip, 'hostname': hostname, 'up': up,
                                 'err': str(doc.get('nerr') or '')[:40],
                                 'source': str(doc.get('nsrc') or '')[:10]})
            if up:
                n['running'] = True
                n['has_model'] = n['has_model'] or bool(doc.get('nhas'))
                n['loaded'] = n['loaded'] or bool(doc.get('nld'))
                n['ollama_version'] = n['ollama_version'] or str(doc.get('nver') or '')[:40]
                n['node_version'] = n['node_version'] or str(doc.get('nnv') or '')[:16]
                if isinstance(doc.get('nms'), int):
                    n['ms'] = doc['nms'] if n['ms'] is None else min(n['ms'], doc['nms'])
                # Loaded now / installed (3.96.0): the FRESHEST probe wins,
                # so a model that was unloaded drops off at the next check.
                if isinstance(doc.get('nps'), list) and (
                        n['running_models'] is None or (at and (n.get('_ps_at') is None or at > n['_ps_at']))):
                    n['running_models'] = [str(x)[:80] for x in doc['nps']][:6]
                    n['_ps_at'] = at
                if isinstance(doc.get('nin'), list):
                    n['installed'].update(str(x)[:80] for x in doc['nin'][:6])
                    if isinstance(doc.get('nn'), int):
                        n['installed_count'] = max(n['installed_count'], doc['nn'])
            n['host'] = n['host'] or host
            n['not_allowed'] = n['not_allowed'] or bool(doc.get('nna'))
            if doc.get('nmodel'):
                n['models'].add(str(doc['nmodel'])[:200])
            if at and (n['checked_at'] is None or at > n['checked_at']):
                n['checked_at'] = at
    except Exception:
        return []
    out = []
    for n in nodes.values():
        n['models'] = sorted(n['models'])
        n['installed'] = sorted(n['installed'])
        n.pop('_ps_at', None)
        n['servers'].sort(key=lambda x: (x['hostname'], x['ip']))
        at = n['checked_at']
        n['checked_at'] = at.isoformat() if hasattr(at, 'isoformat') else None
        out.append(n)
    out.sort(key=lambda n: (n['host'], n['address']))
    return out


def node_configured():
    """(source, 'host[:port]') of THIS server's AI node setting, for the
    Cluster page when no server has probed it yet (AI off, or just started).
    Never the secret or fingerprint."""
    try:
        src, url, _secret, _fp = node_settings()
        if src in ('none', 'env-off') or not url:
            return src, ''
        u = urlparse(url)
        return src, (u.hostname or '')[:100] + (f':{u.port}' if u.port else '')
    except Exception:
        return 'none', ''


def _peer_timeout():
    try:
        return max(5, int(_setting('cluster_peer_timeout_sec', '30')))
    except (TypeError, ValueError):
        return 30


def servers(db):
    """Live servers with their published AI state (freshest probe per server).
    Empty on a TEST_MODE install (it never reads peers)."""
    if _d.get('test_mode'):
        return []
    cutoff = datetime.utcnow() - timedelta(seconds=_peer_timeout())
    groups = {}
    for r in db.execute(
            'SELECT instance_id, ip, hostname, app_version, ai_state, ai_checked_at, last_seen '
            'FROM cluster_instances WHERE last_seen > %s', (cutoff,)).fetchall():
        key = (r['ip'] or '', r['hostname'] or '')
        g = groups.setdefault(key, {'ip': r['ip'], 'hostname': r['hostname'] or '', 'workers': 0,
                                    'is_self': False, 'app_version': r['app_version'] or '',
                                    'ai': None, 'ai_checked_at': None})
        g['workers'] += 1
        if r['instance_id'] == _d['instance_id']:
            g['is_self'] = True
        at = r['ai_checked_at']
        if r['ai_state'] and (g['ai_checked_at'] is None or (at and at > g['ai_checked_at'])):
            try:
                g['ai'] = json.loads(r['ai_state'])
                g['ai_checked_at'] = at
            except ValueError:
                pass
    out = sorted(groups.values(), key=lambda g: (g['hostname'], g['ip'] or ''))
    now = datetime.utcnow()
    for g in out:
        at = g.pop('ai_checked_at')
        g['checked_ago_s'] = int((now - at).total_seconds()) if at else None
        g['fresh'] = at is not None and (now - at).total_seconds() <= _PEER_FRESH_S
    return out


def any_capable(db, kind='infer', target_host=None):
    """Can some live server run this job? (This process, or a peer's
    published probe.) A TEST_MODE install only counts itself."""
    if local_ok(kind) and (target_host is None or target_host == HOST):
        return True
    for s in servers(db):
        a = s.get('ai') or {}
        if not s['fresh'] or not a.get('en'):
            continue
        if target_host and s['hostname'] != target_host:
            continue
        # Each server runs jobs on its own model (3.60.0), so a peer counts
        # when ITS model is ready, whatever this server's model is — on its
        # own Ollama or its AI node (3.61.1).
        if kind == KIND_PULL:
            ok = a.get('run') or a.get('nrun')
        else:
            ok = (a.get('run') and a.get('has')) or (a.get('nrun') and a.get('nhas'))
        if ok:
            return True
    return False


# ── AI session slots (the ai_max_sessions limit) ──────────────────────────────

# Slots are per test_mode (3.56.2): a TEST_MODE server sharing production's
# database neither counts, takes nor prunes production's slots (or v.v.).
_PRUNE_SQL = ("UPDATE ai_sessions SET status='timeout', ended_at=NOW() "
              "WHERE status='running' AND test_mode = %s "
              "AND COALESCE(heartbeat_at, started_at) < NOW() - INTERVAL '5 minutes'")


def count_active():
    db = _d['get_db']()
    try:
        db.execute(_PRUNE_SQL, (_tm(),))
        n = db.execute("SELECT COUNT(*) AS n FROM ai_sessions WHERE status='running' "
                       "AND test_mode = %s", (_tm(),)).fetchone()['n']
        db.commit()
        return int(n or 0)
    finally:
        db.close()


def _release_session(sid):
    if not sid:
        return
    try:
        db = _d['get_db']()
        try:
            db.execute("UPDATE ai_sessions SET status='done', ended_at=NOW() "
                       "WHERE id=%s AND status='running'", (sid,))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        _log().warning(f'AI_SLOT_RELEASE_FAILED err={type(e).__name__}')


# ── the queue ─────────────────────────────────────────────────────────────────

def enqueue(db, kind, *, requested_by=None, show_id=None, target_host=None, period=None,
            with_labor=0, auto=0, input_hash=None, payload=None, show_ids=None, model_name=None,
            stage='Queued', model_hash=None):
    """INSERT one queued job; the CALLER commits (then calls kick())."""
    ps, pe = period or (None, None)
    return db.execute(
        "INSERT INTO ai_jobs (kind, status, test_mode, requested_by, show_id, target_host, "
        " period_start, period_end, with_labor, auto, stage, input_hash, prompt_version, "
        " show_ids, payload_json, model, model_hash, queued_at) "
        "VALUES (%s, 'queued', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW()) "
        "RETURNING id",
        (kind, _tm(), requested_by, show_id, target_host, ps, pe, 1 if with_labor else 0,
         1 if auto else 0, stage, input_hash,
         (PROMPT_VERSION if kind == WEEKLY else GUEST_PROMPT_VERSION if kind == GUEST
          else PM_PROMPT_VERSION if kind == PM_ACTION else None),
         json.dumps(show_ids) if show_ids is not None else None,
         json.dumps(payload, default=str) if payload is not None else None, model_name,
         model_hash)
    ).fetchone()['id']


def kick():
    """Start a claim attempt right away when THIS process can do AI work."""
    if local_ok('infer') or local_ok(KIND_PULL):
        threading.Thread(target=_claim_and_run, daemon=True, name='ai-kick').start()


def worker_tick():
    """Scheduler job, every 10 s in EVERY worker (not leader-gated: the claim
    is atomic and only a worker whose own probe passes claims). With AI off
    it does nothing unless jobs are still queued / running (one cheap read)."""
    try:
        if not enabled() and not _jobs_pending():
            return
        _recover()
    except db_adapter.DatabaseUnavailable:
        _log().error('AI_WORKER_SKIPPED reason=database_unavailable')
        return
    except Exception as e:
        _log().warning(f'AI_RECOVER_FAILED err={type(e).__name__}')
    guest_review_sweep()
    _claim_and_run()


_sweep_lock = threading.Lock()
_sweep_next = [0.0]


def guest_review_sweep():
    """Queue a guest review when comments are still waiting for the AI
    (3.74.0, the owner's rule: "AI should always review things").

    A run can leave comments unread - its budget ran out, the model kept
    leaving one out, the AI was off or down when they were imported, or they
    landed while a run was already past its reading phase - and before this
    nothing ever came back for them: they stayed on the keyword filter's
    word. Each worker looks at most every _GUEST_SWEEP_EVERY_S; a review is
    queued only when AI and the module are on, some server can run it, none
    is queued / running, and the last one was CREATED more than
    _GUEST_SWEEP_GAP ago (so a model that cannot read a comment costs one
    run per gap, not a loop). enqueue_guest_review's advisory lock makes two
    workers finding the same gap queue one job. No requester, so no bell.
    Never on a TEST_MODE server (it may share production's comments). Never
    raises."""
    if _tm() or not enabled():
        return
    now = time.monotonic()
    with _sweep_lock:
        if now < _sweep_next[0]:
            return
        _sweep_next[0] = now + _GUEST_SWEEP_EVERY_S
    try:
        gcm = _guest_module()
        if gcm is None:
            return
        db = _d['get_db']()
        try:
            if not gcm.unread_exists(db, GUEST_PROMPT_VERSION):
                return
            last = db.execute(
                'SELECT status, requested_by, result_json, '
                f"       created_at > NOW() - INTERVAL '{_GUEST_SWEEP_GAP}' AS recent, "
                f"       created_at > NOW() - INTERVAL '{_GUEST_SWEEP_IDLE_GAP}' AS idle_recent "
                'FROM ai_jobs WHERE kind=%s AND test_mode=%s ORDER BY id DESC LIMIT 1',
                (GUEST, _tm())).fetchone()
            if last is not None:
                if last['status'] in ('queued', 'running') or last['recent']:
                    return
                # An automatic run that read nothing: the comments left are
                # ones the model cannot answer today - try again far later,
                # not every gap (an import or Review queues one at once).
                try:
                    read = int((json.loads(last['result_json'] or '{}') or {}).get('classified') or 0)
                except (ValueError, TypeError, AttributeError):
                    read = 0
                if last['requested_by'] is None and not read and last['idle_recent']:
                    return
            if not any_capable(db, 'infer'):
                return
            jid = enqueue_guest_review(db, None)
            db.commit()
        finally:
            db.close()
        _log().info(f'AI_GUEST_REVIEW_AUTO job={jid}')
        kick()
    except db_adapter.DatabaseUnavailable:
        return
    except Exception as e:
        _log().warning(f'AI_GUEST_SWEEP_FAILED err={type(e).__name__}')


def _jobs_pending():
    db = _d['get_db']()
    try:
        return db.execute("SELECT EXISTS (SELECT 1 FROM ai_jobs WHERE status IN ('queued', 'running') "
                          "AND test_mode=%s) AS x", (_tm(),)).fetchone()['x']
    finally:
        db.close()


def _recover():
    db = _d['get_db']()
    try:
        rows = db.execute(
            "UPDATE ai_jobs SET "
            " status = CASE WHEN attempts < 2 AND cancel_requested = 0 THEN 'queued' ELSE 'interrupted' END, "
            " stage = CASE WHEN attempts < 2 AND cancel_requested = 0 THEN 'Restarting (a server stopped)' "
            "              ELSE 'Interrupted' END, "
            " error_code = CASE WHEN attempts < 2 AND cancel_requested = 0 THEN NULL ELSE 'interrupted' END, "
            " message = CASE WHEN attempts < 2 AND cancel_requested = 0 THEN NULL "
            "                ELSE 'The server working on this stopped. Try again.' END, "
            " finished_at = CASE WHEN attempts < 2 AND cancel_requested = 0 THEN NULL ELSE NOW() END, "
            " payload_json = CASE WHEN attempts < 2 AND cancel_requested = 0 THEN payload_json ELSE NULL END, "
            # The next claimer runs it on ITS model (3.60.0); a pull keeps its target model.
            " model = CASE WHEN kind = 'pull_model' THEN model ELSE NULL END, "
            " queued_at = NOW(), claimed_by = NULL, claimed_instance = NULL "
            "WHERE status = 'running' AND test_mode = %s "
            # > the longest silent stretch of one call (extract: 200 s first
            # byte + a 60 s read) so a live job is never taken over.
            "  AND heartbeat_at < NOW() - INTERVAL '6 minutes' "
            "RETURNING id, ai_session_id, status", (_tm(),)).fetchall()
        sids = [r['ai_session_id'] for r in rows if r['ai_session_id']]
        if sids:
            db.execute("UPDATE ai_sessions SET status='timeout', ended_at=NOW() "
                       "WHERE id = ANY(%s) AND status='running'", (sids,))
        db.execute("UPDATE ai_jobs SET status='cancelled', stage='Cancelled', finished_at=NOW(), "
                   "payload_json=NULL WHERE status='queued' AND cancel_requested=1 AND test_mode=%s",
                   (_tm(),))
        gone = [dict(r, code='no_ai_server') for r in db.execute(
            "UPDATE ai_jobs SET status='error', error_code='no_ai_server', stage='Not started', "
            " message='No server with the AI model took this job. Check Settings → AI.', "
            " finished_at=NOW(), payload_json=NULL "
            "WHERE status='queued' AND test_mode=%s "
            " AND kind='pull_model' AND queued_at < NOW() - INTERVAL '10 minutes' "
            "RETURNING id", (_tm(),)).fetchall()]
        # A capable server exists → the job is only waiting for a free slot
        # (other jobs are running): give it longer, and say so if it expires.
        if any_capable(db, 'infer'):
            code, msg, ext, wk = ('ai_busy', 'The AI did other work for too long. '
                                  'Try again after some minutes.', '15 minutes', '120 minutes')
        else:
            code, msg, ext, wk = ('no_ai_server', 'No server with the AI model started this job. '
                                  'Examine Settings → AI.', '3 minutes', '30 minutes')
        gone += [dict(r, code=code) for r in db.execute(
            "UPDATE ai_jobs SET status='error', error_code=%s, stage='Not started', message=%s, "
            " finished_at=NOW(), payload_json=NULL "
            "WHERE status='queued' AND test_mode=%s AND ("
            " (kind IN ('extract', 'pm_action_items', 'ai_chat') AND queued_at < NOW() - %s::interval) OR "
            " (kind='weekly_postshow' AND queued_at < NOW() - %s::interval "
            # Behind a live weekly run it is only waiting its turn: a busy
            # week has no time cap (3.79.3), so never expire it meanwhile.
            "  AND NOT EXISTS (SELECT 1 FROM ai_jobs w WHERE w.kind='weekly_postshow' "
            "   AND w.status='running' AND w.test_mode=%s "
            "   AND w.heartbeat_at > NOW() - INTERVAL '6 minutes'))) "
            "RETURNING id", (code, msg, _tm(), ext, wk, _tm())).fetchall()]
        db.commit()
    finally:
        db.close()
    for r in rows:
        _log().warning(f"AI_JOB_RECOVERED job={r['id']} status={r['status']}")
    for r in gone:
        _log().error(f"AI_JOB_FAILED job={r['id']} stage=queued err={r['code']}")


_CLAIM_SQL = (
    "UPDATE ai_jobs SET status='running', claimed_by=%s, claimed_instance=%s, "
    " started_at=NOW(), heartbeat_at=NOW(), attempts=attempts+1, stage='Starting', "
    " model=COALESCE(model, %s) "
    "WHERE id = (SELECT id FROM ai_jobs WHERE status='queued' AND test_mode=%s "
    "            AND cancel_requested=0 AND {where} "
    # Interactive kinds first: AI Extract and meeting action items are
    # someone waiting on a page.
    "            ORDER BY (kind IN ('extract', 'pm_action_items', 'ai_chat')) DESC, id "
    "            LIMIT 1 FOR UPDATE SKIP LOCKED) "
    f"RETURNING {_JOB_COLS}")


def claim(infer_ok, pull_ok):
    """Atomically claim one job this process can run, or None."""
    db = _d['get_db']()
    try:
        st = local_state()
        # A pull / load job goes to the side it names (3.61.1): claimed only
        # by a worker that can reach THAT side right now.
        reach = (['local'] if st.get('running') else []) + \
            (['node'] if (st.get('node') or {}).get('running') and _node() else [])
        if pull_ok and reach:
            db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('ai_pull:' + HOST,))
            row = db.execute(_CLAIM_SQL.format(
                where="kind='pull_model' AND target_host=%s "
                      "AND COALESCE(payload_json::jsonb->>'target', 'local') = ANY(%s) AND NOT EXISTS ("
                      "SELECT 1 FROM ai_jobs r WHERE r.status='running' AND r.kind='pull_model' "
                      "AND r.target_host=%s)"),
                (HOST, _d['instance_id'], model(), _tm(), HOST, reach, HOST)).fetchone()
            db.commit()
            if row:
                return dict(row)
        if infer_ok:
            db.execute("SELECT pg_advisory_xact_lock(hashtext('ai_sessions'))")
            db.execute(_PRUNE_SQL, (_tm(),))
            n = db.execute("SELECT COUNT(*) AS n FROM ai_sessions WHERE status='running' "
                           "AND test_mode = %s", (_tm(),)).fetchone()['n']
            if int(n or 0) >= slot_limit():
                db.execute("UPDATE ai_jobs SET stage=%s WHERE status='queued' AND test_mode=%s "
                           "AND kind = ANY(%s) AND stage IS DISTINCT FROM %s",
                           (_WAIT_STAGE, _tm(), list(KINDS_INFER), _WAIT_STAGE))
                db.commit()
                return None
            # Weekly runs hold a slot for 30 min or more: they may use at most
            # limit-1 slots, so interactive AI Extract — and a guest review,
            # which is short like one — is never locked out by them.
            wk = db.execute("SELECT COUNT(*) AS n FROM ai_sessions WHERE status='running' "
                            "AND kind=%s AND test_mode = %s", (WEEKLY, _tm())).fetchone()['n']
            kinds = (list(KINDS_INFER) if int(wk or 0) < weekly_slot_limit()
                     else ['extract', GUEST, PM_ACTION, CHAT])
            # A chat names its side: 'local' = the Ollama of the server it
            # was sent from (target_host), 'node' = the AI node.
            nd = st.get('node') or {}
            chat_reach = (['local'] if _ready(st, local_model()) else []) + \
                (['node'] if _node() and _ready(nd, node_model()) else [])
            row = db.execute(_CLAIM_SQL.format(
                where="kind = ANY(%s) AND (kind <> 'ai_chat' OR ("
                      "payload_json::jsonb->>'target' = ANY(%s) AND "
                      "(payload_json::jsonb->>'target' = 'node' OR target_host = %s)))"),
                (HOST, _d['instance_id'], model(), _tm(), kinds, chat_reach, HOST)).fetchone()
            if not row:
                if WEEKLY not in kinds:
                    db.execute("UPDATE ai_jobs SET stage=%s WHERE status='queued' AND test_mode=%s "
                               "AND kind=%s AND stage IS DISTINCT FROM %s",
                               (_WAIT_STAGE, _tm(), WEEKLY, _WAIT_STAGE))
                db.commit()
                return None
            job = dict(row)
            sid = db.execute(
                "INSERT INTO ai_sessions (user_id, show_id, status, kind, heartbeat_at, test_mode) "
                "VALUES (%s, %s, 'running', %s, NOW(), %s) RETURNING id",
                (job['requested_by'], job['show_id'], job['kind'], _tm())).fetchone()['id']
            db.execute('UPDATE ai_jobs SET ai_session_id=%s WHERE id=%s', (sid, job['id']))
            db.commit()
            job['ai_session_id'] = sid
            return job
        return None
    finally:
        db.close()


def _claim_and_run():
    if not enabled():
        return
    infer_ok, pull_ok = local_ok('infer'), local_ok(KIND_PULL)
    if not (infer_ok or pull_ok):
        return
    for _ in range(_MAX_LOCAL_RUNS):
        with _RUN_LOCK:
            if _RUNNING[0] >= _MAX_LOCAL_RUNS:
                return
            _RUNNING[0] += 1
        try:
            job = claim(infer_ok, pull_ok)
        except db_adapter.DatabaseUnavailable:
            _log().error('AI_WORKER_SKIPPED reason=database_unavailable')
            job = None
        except Exception as e:
            _log().warning(f'AI_CLAIM_FAILED err={type(e).__name__}')
            job = None
        if not job:
            with _RUN_LOCK:
                _RUNNING[0] -= 1
            return
        threading.Thread(target=_run_job, args=(job,), daemon=True,
                         name=f"ai-job-{job['id']}").start()


def _guard_update(db, job, sets, params):
    """UPDATE the job only while this process still owns it; returns the
    row's cancel_requested or raises _Lost."""
    r = db.execute(
        f"UPDATE ai_jobs SET {sets}, heartbeat_at=NOW() "
        "WHERE id=%s AND claimed_instance=%s AND status='running' RETURNING cancel_requested",
        list(params) + [job['id'], _d['instance_id']]).fetchone()
    if not r:
        raise _Lost()
    if job.get('ai_session_id'):
        db.execute('UPDATE ai_sessions SET heartbeat_at=NOW() WHERE id=%s', (job['ai_session_id'],))
    return r['cancel_requested']


def _progress(job, stage=None, done=None, total=None):
    sets, params = ['stage = COALESCE(%s, stage)'], [stage[:120] if stage else None]
    if done is not None:
        sets.append('progress_done=%s')
        params.append(int(done))
    if total is not None:
        sets.append('progress_total=%s')
        params.append(int(total))
    db = _d['get_db']()
    try:
        cancel = _guard_update(db, job, ', '.join(sets), params)
        db.commit()
    finally:
        db.close()
    if cancel:
        raise _Cancelled()


def _canceller(job, every=5.0):
    """should_cancel() for a streaming call: at most every `every` seconds
    it refreshes the heartbeat and reads cancel_requested."""
    last = [time.monotonic()]

    def check():
        now = time.monotonic()
        if now - last[0] < every:
            return False
        last[0] = now
        db = _d['get_db']()
        try:
            c = _guard_update(db, job, 'stage = stage', [])
            db.commit()
        except _Lost:
            db.rollback()
            return True
        finally:
            db.close()
        return bool(c)
    return check


# ── transcript (3.58.0): what was sent to the model and what it answered ─────
# Kept on the job row (ai_jobs.transcript_json), shown only to admins in
# Settings → AI → History, trimmed after _TX_KEEP_DAYS and dropped with a
# deleted show (on_show_delete). Never logged, never in a URL.
_TX_MSG_MAX = 60000        # characters kept per message / reply
_TX_TOTAL_MAX = 3000000    # characters kept per job
_TX_KEEP_DAYS = 30


def _tx_cut(t):
    t = '' if t is None else str(t)
    return t if len(t) <= _TX_MSG_MAX else t[:_TX_MSG_MAX] + f'\n…[{len(t) - _TX_MSG_MAX} more characters not kept]'


def _tx_add(job, step, messages, reply=None, ms=0, error=None):
    # ONE place covers success, error and cancel: _finish writes job['_tx']
    # whenever it is set, so a kind that must keep no transcript (a
    # project meeting's notes) never starts one.
    if job.get('kind') in _NO_TX_KINDS:
        return
    tx = job.setdefault('_tx', [])
    ent = {'step': str(step)[:200], 'ms': int(ms), 'at': datetime.now().isoformat(timespec='seconds'),
           'sent': [{'role': str(m.get('role') or ''), 'content': _tx_cut(m.get('content'))}
                    for m in messages or []],
           'reply': None if reply is None else _tx_cut(reply), 'error': error}
    n = len(json.dumps(ent, default=str))
    if job.get('_tx_size', 0) + n > _TX_TOTAL_MAX:
        ent = {'step': ent['step'], 'ms': ent['ms'], 'at': ent['at'], 'sent': [], 'reply': None,
               'error': error, 'omitted': True}
        n = 200
    job['_tx_size'] = job.get('_tx_size', 0) + n
    tx.append(ent)


# Node answers that mean the request never reached a model, so the same call
# can safely go to this machine's Ollama instead (no double run). Everything
# OllamaUnavailable is also such an answer (refused / unreachable / pin
# mismatch / the node's Ollama down / the node busy).
_NODE_NOT_RUN = ('node_unauthorized', 'node_model_not_allowed', 'node_bad_model', 'node_ollama_http_404')
_FALLBACK_LOG = {'at': 0.0}


def _failover_ok(e, base):
    if isinstance(e, oc.OllamaUnavailable):
        return True
    return oc.is_node(base) and e.code in _NODE_NOT_RUN


def _chat(job, step, messages, **kw):
    """oc.chat for this job, recorded in its transcript (errors too). Tries
    _targets() in order: the AI node, then this machine's Ollama (3.61.1).
    Moves on ONLY when nothing reached a model (see _failover_ok); a timeout
    or an error after the model started is final, as before."""
    targets = _targets()
    for i, (base, m) in enumerate(targets):
        t = time.monotonic()
        via = ' (AI node)' if oc.is_node(base) else (' (this server)' if len(targets) > 1 else '')
        try:
            ckw = dict(kw)              # each target its own window (a failover changes it)
            ckw.setdefault('num_ctx', window_for(base)[0])
            raw = oc.chat(base, m, messages, should_cancel=_canceller(job), **ckw)
        except oc.OllamaError as e:
            _tx_add(job, step + via, messages, None, (time.monotonic() - t) * 1000, error=e.code)
            if i + 1 < len(targets) and _failover_ok(e, base):
                job['_failovers'] = job.get('_failovers', 0) + 1
                # Why a call left the node / this server (codes only), for
                # the "ran on" line a job can show (3.66.1).
                fc = job.setdefault('_fail_codes', {})
                code = ('node:' if oc.is_node(base) else 'local:') + re.sub(r'[^a-z0-9_]', '_', e.code)[:40]
                fc[code] = fc.get(code, 0) + 1
                now = time.monotonic()
                # Each job's first failover is always logged; repeats at most
                # once a minute per worker (a long weekly run on a dead node).
                if job['_failovers'] == 1 or now - _FALLBACK_LOG['at'] > 60:
                    _FALLBACK_LOG['at'] = now
                    _log().warning(f"AI_FAILOVER job={job['id']} from={'node' if oc.is_node(base) else 'local'} "
                                   f"code={re.sub(r'[^a-z0-9_]', '_', e.code)[:40]}")
                # Re-probe now so the next calls skip the failed target (one
                # at a time — probe_refresh is single-flight).
                if not _PROBE_LOCK.locked():
                    threading.Thread(target=probe_refresh, daemon=True, name='ai-reprobe').start()
                continue
            raise
        _tx_add(job, step + via, messages, raw, (time.monotonic() - t) * 1000)
        side = 'node' if oc.is_node(base) else 'local'
        ran = job.setdefault('_via', {})
        ran[side] = ran.get(side, 0) + 1
        used = job.setdefault('_models', [])
        if m not in used:
            used.append(m)
        return raw
    raise oc.OllamaUnavailable('unreachable')


def used_model(job):
    """The model(s) that actually answered this job so far (3.61.1)."""
    used = job.get('_models') or []
    return ', '.join(used) if used else (job.get('model') or model())


def node_host_name():
    """The AI node's own host name (from its /api/tags, 3.61.3), else the
    host part of its URL."""
    nd = (local_state().get('node') or {})
    nb = _node()
    return (nd.get('node_host') or (urlparse(nb).hostname if nb else '') or '')[:120]


def ran_on(job):
    """Where this job's model calls were processed (3.66.5): 'AI node
    <host>', '<this server>' (its own Ollama) or both, from the calls that
    really answered. '' before any call answered."""
    via = job.get('_via') or {}
    out = []
    if via.get('node'):
        out.append('AI node ' + (node_host_name() or 'host'))
    if via.get('local'):
        out.append(HOST)
    return ' + '.join(out)[:200]


def _finish(job, status, **cols):
    allowed = {'result_json', 'partial', 'error_code', 'message', 'stage', 'progress_done'}
    # A pull / load keeps its payload ({target, action} — no text) so the
    # status list can still say WHERE it ran once it has finished (3.61.3).
    sets = ["status=%s", "finished_at=NOW()"] + ([] if job.get('kind') == KIND_PULL
                                                 else ["payload_json=NULL"])
    params = [status]
    for k, v in cols.items():
        if k in allowed:
            sets.append(f'{k}=%s')
            params.append(v)
    if job.get('_tx'):
        sets.append('transcript_json=%s')
        params.append(json.dumps(job['_tx'], default=str))
    where = ran_on(job)
    if where:
        sets.append('ran_on=%s')
        params.append(where)
    used = job.get('_models') or []
    if used and used != [job.get('model')]:
        # Ran (wholly or partly) on another model than the one stamped at
        # claim — the AI node failed over to this server's Ollama (3.61.1).
        # Record what really ran, and never offer it for reuse (its
        # model_hash names the claimed model).
        sets += ['model=%s', 'model_hash=NULL']
        params.append(', '.join(used)[:200])
    db = _d['get_db']()
    try:
        _guard_update(db, job, ', '.join(sets), params)
        db.commit()
    finally:
        db.close()


_ERR_TEXT = {
    'unreachable': 'The AI service on the server for this job stopped its answers.',
    'deadline': 'The AI model took too long.', 'read_timeout': 'The AI model took too long.',
    'first_byte': 'The AI model took too long to start its answer (busy, or it continues to load).',
    'reset': 'The AI service closed the connection. Try again.',
    'truncated': 'The AI answer stopped before it was complete. Try again.',
    'not_found': 'The AI model is not installed on that server.',
    'too_large': 'The AI answer is more than its size limit. Usually, the cause is a prompt that is longer than the context window of the model.', 'bad_json': 'The system cannot read the AI response. Try again or use a different model.',
    # AI node (3.61.0)
    'cert_mismatch': 'The certificate of the AI node does not agree with AI_NODE_CERT_SHA256. The system sent nothing.',
    'node_busy': 'The AI node was busy for too long. Try again.',
    'ollama_unreachable': 'The AI node operates, but its Ollama does not answer.',
    'node_unauthorized': 'The AI node did not accept the request (AI_NODE_SECRET is different, or the clocks have a difference of more than one minute).',
    'node_model_not_allowed': 'The AI node does not permit this model (NODE_MODELS on the node).',
    'node_ollama_http_404': 'The AI model is not installed on the AI node.',
}


def _run_job(job):
    t0 = time.monotonic()
    try:
        with _d['app'].app_context():
            first = (_targets() or [(None, '')])[0]
            via = 'node' if first[0] and oc.is_node(first[0]) else 'local'
            if job['kind'] == CHAT:     # a chat goes where the person sent it
                via = 'node' if '"node"' in (job.get('payload_json') or '') else 'local'
            _log().info(f"AI_JOB_START job={job['id']} kind={job['kind']} host={HOST} "
                        f"via={via} "
                        f"model={job.get('model') or first[1]}")
            if job['kind'] == 'extract':
                _exec_extract(job)
            elif job['kind'] == KIND_PULL:
                _exec_pull(job)
            elif job['kind'] == WEEKLY:
                _exec_weekly(job, t0)
            elif job['kind'] == GUEST:
                _exec_guest_review(job, t0)
            elif job['kind'] == PM_ACTION:
                _exec_pm_action_items(job, t0)
            elif job['kind'] == CHAT:
                _exec_chat(job)
            else:
                _finish(job, 'error', error_code='unknown_kind', message='Unknown job.')
            # One closing line for every finished job (ids, codes, timings only).
            _log().info(f"AI_JOB_DONE job={job['id']} kind={job['kind']} host={HOST} "
                        f"secs={int(time.monotonic() - t0)} model={used_model(job)}"
                        f" processed_on={re.sub(r'[^A-Za-z0-9_.+-]', '_', ran_on(job)) or '-'}"
                        f"{' failovers=' + str(job['_failovers']) if job.get('_failovers') else ''}")
    except _Lost:
        _log().warning(f"AI_JOB_LOST job={job['id']}")
    except _Cancelled:
        try:
            _finish(job, 'cancelled', stage='Cancelled')
        except Exception:
            pass
        _log().info(f"AI_JOB_CANCELLED job={job['id']}")
    except db_adapter.DatabaseUnavailable:
        _log().error(f"AI_JOB_FAILED job={job['id']} stage=run err=DatabaseUnavailable")
    except Exception as e:
        code = e.code if isinstance(e, oc.OllamaError) else type(e).__name__
        if isinstance(e, oc.OllamaError) and e.code == 'cancelled':
            try:
                _finish(job, 'cancelled', stage='Cancelled')
            except Exception:
                pass
            _log().info(f"AI_JOB_CANCELLED job={job['id']} kind={job['kind']} host={HOST}")
            return
        msg = _ERR_TEXT.get(code, 'The AI job failed. Try again.')
        # A pull carries no document text, so Ollama's own reason is safe to
        # show (admins only see pull jobs) and to log — without it a failed
        # pull said only "ollama_error". Never for extract / weekly jobs.
        detail = getattr(e, 'detail', '') if job['kind'] == KIND_PULL else ''
        if detail:
            msg = f'Ollama refused the download: {detail}'
        try:
            _finish(job, 'error', error_code=str(code)[:40], stage='Failed', message=msg)
        except Exception:
            pass
        _log().error(f"AI_JOB_FAILED job={job['id']} kind={job['kind']} host={HOST} err={code} "
                     f"secs={int(time.monotonic() - t0)} model={used_model(job)}"
                     f"{' failovers=' + str(job['_failovers']) if job.get('_failovers') else ''}"
                     + (f" ollama={detail[:200]!r}" if detail else ''))
    finally:
        _release_session(job.get('ai_session_id'))
        with _RUN_LOCK:
            _RUNNING[0] -= 1


# ── AI Extract (show page) ────────────────────────────────────────────────────

def _strip_fences(raw):
    s = (raw or '').strip()
    if s.startswith('```'):
        s = '\n'.join(s.split('\n')[1:])
        if s.rstrip().endswith('```'):
            s = s.rstrip()[:-3]
    return s.strip()


def _exec_extract(job):
    payload = json.loads(job['payload_json'] or '{}')
    fields = payload.get('fields') or {}
    _progress(job, stage='The AI model is reading the document')
    raw = _chat(job, 'AI Extract: ' + (payload.get('document') or 'document'),
                payload.get('messages') or [], deadline_s=240, first_byte_s=200, max_bytes=262144)
    try:
        extracted = json.loads(_strip_fences(raw))
        if not isinstance(extracted, dict):
            raise ValueError
    except (ValueError, RecursionError):
        raise oc.OllamaError('bad_json')
    suggestions = {}
    for k, v in extracted.items():
        if k in fields and v is not None and str(v).strip():
            suggestions[k] = {'value': str(v).strip()[:4000], 'label': fields[k]}
    result = {'suggestions': suggestions, 'model': used_model(job),
              'document': payload.get('document') or '', 'field_count': payload.get('field_count') or 0}
    _finish(job, 'done', stage='Done', result_json=json.dumps(result))
    _log().info(f"AI_EXTRACT show_id={job['show_id']} job={job['id']} "
                f"fields_found={len(suggestions)} model={used_model(job)} by={job['requested_by']}")


def enqueue_extract(show_id, user_id, messages, fields, document, field_count):
    """(response, status) for POST /shows/<id>/ai-extract: 202 with a job id,
    or the 429 / 503 the old synchronous call gave."""
    limit = slot_limit()
    if count_active() >= limit:
        return {'success': False,
                'error': f'All {limit} AI processing slots are busy. Try again in a short time.'}, 429
    db = _d['get_db']()
    try:
        if not any_capable(db, 'infer'):
            return {'success': False, 'error': _unreachable_text()}, 503
        jid = enqueue(db, 'extract', requested_by=user_id, show_id=show_id,
                      payload={'messages': messages, 'fields': fields, 'document': document,
                               'field_count': field_count})
        db.commit()
    finally:
        db.close()
    kick()
    return {'success': True, 'queued': True, 'job_id': jid}, 202


def _unreachable_text():
    if session.get('user_role') == 'admin':
        return (f"At this time, no server can connect to the AI model (this server: {HOST}). "
                "Refer to Settings → AI.")
    return 'The AI service is not available at this time. Tell an administrator to examine Settings → AI.'


def _job_out(r, with_result=False):
    out = {'id': r['id'], 'kind': r['kind'], 'status': r['status'], 'stage': r['stage'] or '',
           'done': r['progress_done'] or 0, 'total': r['progress_total'] or 0,
           'message': r['message'] or '', 'partial': bool(r['partial'])}
    if with_result and r['status'] == 'done' and r['result_json']:
        try:
            out['result'] = json.loads(r['result_json'])
        except ValueError:
            pass
    return out


def _job_view(job_id):
    db = _d['get_db']()
    try:
        r = db.execute(f'SELECT {_JOB_COLS} FROM ai_jobs WHERE id=%s', (job_id,)).fetchone()
    finally:
        db.close()
    uid = session.get('user_id')
    # A meeting's action-item job is read only through its project's own
    # route (/api/projects/<pid>/meetings/<mid>/ai, behind the membership
    # check): ai_module knows nothing about who may read a project.
    if not r or r['kind'] in (WEEKLY, PM_ACTION, CHAT) or r['test_mode'] != _tm():
        abort(404)
    is_admin = session.get('user_role') == 'admin'
    mine = r['requested_by'] == uid
    if not (mine or (r['kind'] in (KIND_PULL, GUEST) and is_admin)):
        abort(404)
    # A guest review's result is counts only (never a comment), so whoever
    # opens Settings → Guest Comments sees the progress, not only the person
    # who pressed Import. An extract's result is the document: owner only.
    return jsonify(_job_out(r, with_result=(r['kind'] == 'extract' and mine) or r['kind'] == GUEST))


def _job_cancel_view(job_id):
    uid = session.get('user_id')
    is_admin = session.get('user_role') == 'admin'
    db = _d['get_db']()
    try:
        r = db.execute(
            "UPDATE ai_jobs SET cancel_requested=1 WHERE id=%s AND test_mode=%s "
            "AND status IN ('queued', 'running') AND (requested_by=%s OR %s) RETURNING id, kind",
            (job_id, _tm(), uid, is_admin)).fetchone()
        db.commit()
    finally:
        db.close()
    if not r:
        return jsonify({'success': False, 'error': 'That job is not running.'}), 404
    _log().info(f'AI_JOB_CANCEL_REQUEST job={job_id} by={uid}')
    return jsonify({'success': True})


# ── model pull (Settings → AI) ────────────────────────────────────────────────

def _pull_payload(text):
    """A pull_model job's payload ({target, action}) as a dict — {} when it
    is missing or unreadable. Each reader applies its own defaults."""
    try:
        d = json.loads(text or '{}')
    except (ValueError, TypeError):
        return {}
    return d if isinstance(d, dict) else {}


def _exec_pull(job):
    pl = _pull_payload(job.get('payload_json'))
    target, action = pl.get('target'), pl.get('action')
    if target == 'node':
        base = _node()
        if not base:
            raise oc.OllamaUnavailable('unreachable')
        name = job['model'] or node_model()
    else:
        base = local_url()
        name = job['model'] or local_model()
    last_t = [0.0]

    def prog(status, done, total):
        now = time.monotonic()
        if now - last_t[0] < 1.0:
            return
        last_t[0] = now
        _progress(job, stage=status or 'Downloading', done=done // 1048576, total=total // 1048576)

    where = 'AI node' if target == 'node' else HOST
    if action == 'load':
        # Load (warm up) the model so the first real call doesn't wait for it
        # (3.61.1). Silent until done: kept under the 6-minute recovery limit.
        _progress(job, stage=f'Loading {name} into memory on {where}', done=0, total=0)
        oc.load(base, name, timeout=300, num_ctx=window_for(base)[0])
        _finish(job, 'done', stage='Loaded', message=f'{name} is loaded and ready on {where}.')
        _log().info(f"AI_MODEL_LOADED job={job['id']} host={HOST} target={target or 'local'} model={name}")
        probe_refresh()
        return
    _progress(job, stage=f'Pulling {name}', done=0, total=0)
    # Ollama can be silent for minutes while it verifies a large download
    # (kept under the 6-minute recovery threshold: no heartbeat while silent).
    last = oc.pull(base, name, prog, read_timeout=300, should_cancel=_canceller(job))
    if last != 'success':
        raise oc.OllamaError('pull_incomplete')
    _finish(job, 'done', stage='Done', message=f'{name} is installed on {where}.')
    _log().info(f"AI_MODEL_PULLED job={job['id']} host={HOST} target={target or 'local'} model={name}")
    probe_refresh()


# ══ Weekly post-show summary ══════════════════════════════════════════════════

_NOTE_KEYS = (('show_notes_tour', 'Show Notes (Tour/Client)'), ('house_notes', 'House Notes'),
              ('equipment_issues', 'Equipment / Maintenance Issues'),
              ('miscellaneous', 'Miscellaneous'))
_NOTE_MAX = 1500
_PM_NOTE_PDF_MAX = 12000     # one post-show note field, printed word for word in the weekly PDF (3.108.0)
_GUEST_NOTE_PDF_MAX = 6000   # one guest survey comment, printed word for word in the weekly PDF
_GUEST_NOTES_PDF_PER_SHOW = 100  # guest comments printed under one show (the rest are counted)
_COMMENT_MAX = 400
_COMMENTS_PER_SHOW = 15
_SHOW_PROMPT_MAX = 6000
_REDUCE_MAX = 16000
_GUEST_MAX = 220              # one guest survey comment in the per-show prompt
_GUEST_PER_SHOW = 12          # technical ones first, then negative non-technical

# Context both prompts share (3.59.0): the model has to know it is reading a
# performing-arts venue's notes, or "Used a 22 kick instead of an 18" comes
# back as "Used a 22".
_WS_CONTEXT = (
    "Context: the venue is a performing-arts center (concerts, Broadway tours, orchestra, dance, "
    "comedy, school shows, galas, private events). The notes are written in production shorthand. "
    "Read them that way: kick / snare / tom / cymbal = drum-kit parts and a number before them is a "
    "drum size in inches when it reads as one (\"22 kick\" = 22-inch kick drum; \"2 toms\" is a "
    "count); backline = band instruments and amps the "
    "venue supplies; FOH = front of house (the mix position, or the audience side); monitors / "
    "wedges / IEMs = performers' sound; DI, mic, console, desk, PA = sound gear; LX = lighting; "
    "SM = stage manager; PM = production manager (\"7:30 PM\" is a time; times stay as written); TD = technical director; A1 / A2 / L1 / V1 = "
    "audio / lighting / video operators; load-in / load-out = setting up / striking; hold = a "
    "delayed start; house = the audience or front-of-house staff; rider = the artist's "
    "requirements; advance = pre-show planning with the artist; re-advance = planning it again.\n"
    "Writing rules: report only what the text says; never invent facts, names, numbers, times or "
    "causes. Keep the concrete specifics the note gives (sizes, models, quantities, times, what "
    "was expected versus what happened) and expand the shorthand so a reader who was not there "
    "understands it, e.g. \"Used a 22-inch kick drum instead of the 18-inch\", never \"Used a "
    "22\". Initials or abbreviations you cannot expand with certainty (often a person's initials) "
    "stay exactly as written; never guess what they stand for. Refer to people by role, not by "
    "name. Never state dollar amounts, labor costs or headcounts; those are printed separately.\n"
    "Severity: high = safety, injury, damage, a stopped or held show, or a client complaint; "
    "medium = it noticeably affected the performance, the audience or the schedule, or needed a "
    "workaround; low = minor or internal, no audience impact.\n")

# Guest survey comments (3.62.0) are the AUDIENCE's own words, not the crew's:
# blunt, often about things production cannot control, and one annoyed guest is
# not a trend. The model is told that much or it reports every complaint as an
# incident.
_WS_GUEST = (
    "Guest comments: a [Guest comments] block is audience feedback from the post-show survey, "
    "quoted in the guest's own words and tagged with its technical area and sentiment, e.g. "
    "(SPEAKERS/AUDIO, negative) \"...\". It is blunt and often about things the crew cannot "
    "control (the programme, the price, the weather); report what it says, never argue with it. "
    "The same complaint from several guests is a stronger issue than one guest's; a complaint "
    "from one guest is a low issue unless it is about safety. A complaint is never a highlight. Never repeat a name from a guest comment.\n")

_WS_SHOW_PROMPT = (
    "You summarize one show's post-show report for a performing-arts center's production "
    "leadership. You receive the show's post-show notes and staff comments, and sometimes guest "
    "survey comments.\n" + _WS_CONTEXT + _WS_GUEST +
    "Sources: the post-show notes and staff comments are the production team's own report "
    "(source \"pm\"); the [Guest comments] block is the audience (source \"guest\"). Mark every "
    "highlight and issue with the source it rests on, never mix the two in one item, and never "
    "present what a guest said as something the crew reported.\n"
    "Return ONLY a JSON object:\n"
    '{"one_liner": string (<=160 chars, how the show went, with its most important specific, '
    'from the production team\'s notes when there are any),\n'
    ' "highlights": [{"text": string (<=140 chars, what went well: high praise from the client, the '
    'artist or the audience, or strong work by the team; never routine facts), '
    '"source": "pm"|"guest"}] (0-3),\n'
    ' "issues": [{"text": string (<=90 chars, a short headline of the problem and its effect, '
    'e.g. "Background lights too intense — guest had to cover their eyes"; never quote or retell '
    'a comment, the report prints the notes and guest comments in full), '
    '"severity": "high"|"medium"|"low", '
    '"category": "equipment"|"safety"|"house"|"crew"|"client"|"schedule"|"other", '
    '"source": "pm"|"guest"}] (0-4),\n'
    ' "follow_ups": [string] (0-3, <=140 chars, open actions the team’s notes explicitly mention; say '
    'what is to be done AND what it is about, e.g. "TP to find out why the video playback had no '
    'audio", never just "TP looking into why")}\n'
    "Use empty lists when nothing applies.")

_WS_WEEK_PROMPT = (
    "You are an analyst writing the weekly executive summary for a performing-arts center's "
    "production leadership, from per-show summaries. The input lists only the shows that had "
    "post-show notes; how many had none is in counts and is printed separately, so never make "
    "missing notes a highlight, issue or pattern. A show marked summary_unavailable has only the "
    "first line of its notes; use what it says and don't guess the rest.\n" + _WS_CONTEXT +
    "The report prints every show's notes and guest comments word for word below your text, so "
    "never quote or retell one. Staff comments are not printed: say what matters in them. Write each problem and each praise ONCE: an issue that is "
    "in issues does not come back in patterns, recommendations or follow_ups in other words, and "
    "the same problem at several shows is one issue with all their show_ids.\n"
    "Analyse the week, don't just repeat it: say what mattered most, connect problems that share "
    "a cause, a venue, a kind of gear or a kind of show, and say what leadership should act on. "
    "Every claim must be supported by the input. Refer to shows only by numeric id in show_ids. "
    "Each show's highlights and issues carry a source: \"pm\" = the production team's post-show "
    "notes and staff comments, \"guest\" = the audience's post-show survey. Keep them apart: give "
    "every highlight, issue, pattern and recommendation the source it rests on (\"both\" only when "
    "the team AND guests said it), and never present a guest's complaint as something the crew "
    "reported.\n"
    "Return ONLY JSON:\n"
    '{"headline": string (<=120, the single most important takeaway),\n'
    ' "summary": string (<=600, 3-4 sentences: how the week went overall, the most significant '
    'problems and their effect, and what stood out),\n'
    ' "highlights": [{"text": string <=160, "show_ids": [int], "source": "pm"|"guest"|"both"}] '
    '(0-4, high praise: what clients, artists or guests praised, or work by the team that stood out; '
    '[] when there is none),\n'
    ' "issues": [{"text": string <=110, "severity": "high"|"medium"|"low", "show_ids": [int], '
    '"source": "pm"|"guest"|"both"}] (0-6, most severe first, each one problem with its effect '
    'as a short headline, never a quoted comment),\n'
    ' "patterns": [{"text": string <=180, "show_ids": [int], "source": "pm"|"guest"|"both"}] '
    '(0-4, trends or repeated problems '
    'across two or more shows, venues or gear; [] when nothing repeats),\n'
    ' "recommendations": [{"text": string <=180, "show_ids": [int], "source": "pm"|"guest"|"both"}] '
    '(0-4, concrete, practical '
    'actions leadership could take to prevent or fix what the week showed; grounded in the '
    'input, never generic advice),\n'
    ' "labor_note": string (<=200, qualitative only; "" if none),\n'
    ' "follow_ups": [{"text": string <=160, "show_ids": [int]}] (0-6, open actions from the shows, '
    'each listed once, saying what is to be done and what it is about)}')

_RETRY_MSG = 'Your previous answer was not valid JSON for the schema. Answer again with JSON only.'

_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}')
_PHONE_RE = re.compile(r'(?<![\w])(?:\+?1[\s.\-]?)?(?:\(\d{3}\)|\d{3})[\s.\-]?\d{3}[\s.\-]?\d{4}(?![\w])')
_MENTION_RE = re.compile(r'(?<![\w@])@[A-Za-z][\w.\-]*')
_CTRL_RE = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')
_MONEY_RE = re.compile(r'[$€£]\s?\d')
# A number with "dollars" after it: matched only from the start of its run of
# digits and commas (a match from each digit made a long run very slow).
_AMOUNT_RE = re.compile(
    r'(?:[$€£]|\b(?:USD|EUR|GBP)\s?)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:[kKmM]|million|thousand)\b)?'
    r'|(?<![\d,]),*\d[\d,]*(?:\.\d+)?\s?(?:[kKmM]\s?)?(?:dollars|bucks|usd|euros?)\b', re.I)
_SEVERITIES = ('high', 'medium', 'low')
_CATEGORIES = ('equipment', 'safety', 'house', 'crew', 'client', 'schedule', 'other')


def scrub(text, names=()):
    """E-mail addresses / phone numbers → [contact]; money amounts →
    [amount]; @mentions and known names → [person]. Applied before the model
    AND before the PDF ($ is never sent to the model)."""
    t = str(text or '')
    t = _AMOUNT_RE.sub('[amount]', t)
    t = _EMAIL_RE.sub('[contact]', t)
    t = _PHONE_RE.sub('[contact]', t)
    t = _MENTION_RE.sub('[person]', t)
    for n in sorted({' '.join(str(x).split()) for x in names if x}, key=len, reverse=True):
        if len(n) >= 3:
            t = re.sub(r'(?<!\w)' + re.escape(n) + r'(?!\w)', '[person]', t, flags=re.I)
    return t


def _as_written(text, money=False):
    """A post-show note or guest comment for the PDF, word for word (3.108.0):
    line breaks and names stay; e-mail addresses / phone numbers are always
    masked, money amounts only when `money` (a team note can state a cost
    that the reader has no access to; a guest's ticket price is no secret)."""
    t = _CTRL_RE.sub(' ', str(text or '').replace('\r\n', '\n').replace('\r', '\n'))
    t = _PHONE_RE.sub('[contact]', _EMAIL_RE.sub('[contact]', t))
    if money:
        t = _AMOUNT_RE.sub('[amount]', t)
    t = '\n'.join(' '.join(x.split()) for x in t.split('\n'))
    return re.sub(r'\n{2,}', '\n', t).strip()


def _same_text(t):
    """Key for "the same comment again": case, spacing and a last . or ! do
    not count; all other punctuation and emoji do."""
    return ' '.join(t.casefold().split()).rstrip('.! ') or t


def _strip_money(t):
    if not _MONEY_RE.search(t):
        return t
    parts = re.split(r'(?<=[.!?])\s+', t)
    return ' '.join(p for p in parts if not _MONEY_RE.search(p)).strip()


def _clean(v, n):
    if not isinstance(v, str):
        return ''
    v = ' '.join(_CTRL_RE.sub(' ', v).split())
    v = scrub(_strip_money(v))           # drop a sentence the model gave a $ in
    if len(v) > n:
        v = v[:n - 1].rstrip() + '…'
    return v


def _cut(text, n):
    text = (text or '').strip()
    return text if len(text) <= n else text[:n].rstrip() + ' …[trimmed]'


def _first_sentence(text, n=140):
    t = ' '.join(str(text or '').split())
    if not t:
        return ''
    m = re.match(r'(.+?[.!?])(\s|$)', t)
    s = m.group(1) if m else t
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def _parse(raw):
    s = _strip_fences(raw)
    i, j = s.find('{'), s.rfind('}')
    if i < 0 or j <= i:
        return None
    try:
        d = json.loads(s[i:j + 1])
    except (ValueError, RecursionError):      # model output: deeply nested JSON too
        return None
    return d if isinstance(d, dict) else None


def _as_list(v):
    return v if isinstance(v, list) else []


_SRC_TAIL_RE = re.compile(r'\s*[(\[](?:guests?|pm|pm\s*\+\s*guests?|both|source:?\s*\w+)[)\]]\s*$', re.I)


def _untag(text):
    """The model sometimes ends an item with "(guest)" / "(PM)" though the
    source has its own field: the pill says it, so drop the tail (3.74.3)."""
    return _SRC_TAIL_RE.sub('', str(text or '')).rstrip() or str(text or '')


def _source(v, has_pm=True, has_guest=True, both=False):
    """'pm' | 'guest' (| 'both') for one model item (3.74.0), bounded by what
    the model was actually given: no guest block → always 'pm', guest text
    only → always 'guest'. Anything unrecognised reads as the team's ('pm')."""
    v = str(v or '').strip().lower()
    if v not in (('pm', 'guest', 'both') if both else ('pm', 'guest')):
        v = 'pm'
    if not has_guest:
        return 'pm'
    if not has_pm:
        return 'guest'
    return v


def validate_show(d, has_pm=True, has_guest=True):
    if not isinstance(d, dict):
        return None
    one = _clean(d.get('one_liner'), 160)
    if not one:
        return None
    issues = []
    for x in _as_list(d.get('issues')):
        if isinstance(x, dict):
            text = _clean(x.get('text'), 160)
            sev = x.get('severity') if x.get('severity') in _SEVERITIES else 'low'
            cat = x.get('category') if x.get('category') in _CATEGORIES else 'other'
            src = x.get('source')
        else:
            text, sev, cat, src = _clean(x, 160), 'low', 'other', None
        if text:
            issues.append({'text': _untag(text), 'severity': sev, 'category': cat,
                           'source': _source(src, has_pm, has_guest)})
    highs, seen = [], set()
    for x in _as_list(d.get('highlights')):
        text = _clean(x.get('text') if isinstance(x, dict) else x, 140)
        if text and _key(text) not in seen:
            seen.add(_key(text))
            highs.append({'text': _untag(text), 'source': _source(
                x.get('source') if isinstance(x, dict) else None, has_pm, has_guest)})
    return {'one_liner': one,
            'highlights': highs[:3],
            'issues': issues[:4],
            'follow_ups': _uniq(_clean(x, 140) for x in _as_list(d.get('follow_ups')))[:3],
            'ai': 1}


def _key(t):
    """Duplicate test for model lists: case, spacing and punctuation-blind."""
    return re.sub(r'[\W_]+', ' ', str(t).lower()).strip()


def _uniq(texts):
    out, seen = [], set()
    for t in texts:
        k = _key(t)
        if t and k not in seen:
            seen.add(k)
            out.append(t)
    return out


def _ids(v, valid):
    out = []
    for x in _as_list(v):
        try:
            i = int(x)
        except (TypeError, ValueError, OverflowError):   # 1e400 → inf
            continue
        if i in valid and i not in out:
            out.append(i)
    return out[:10]


def validate_week(d, valid_ids, guest_ids=None, pm_ids=None):
    """guest_ids (3.74.0): the shows whose summaries were given guest text.
    An item's source is bounded by it — none of its shows had guest text →
    'pm'; a week with no guest text at all → every item 'pm'. None = no
    bound (direct callers). pm_ids bounds the other side the same way: none
    of the item's shows had team text → 'guest'."""
    if not isinstance(d, dict):
        return None
    head = _clean(d.get('headline'), 120)
    if not head:
        return None

    def items(key, n, cap, sev=False, src=False):
        out, seen = [], {}
        for x in _as_list(d.get(key)):
            if isinstance(x, dict):
                text, ids = _clean(x.get('text'), cap), _ids(x.get('show_ids'), valid_ids)
                s = x.get('severity') if x.get('severity') in _SEVERITIES else 'low'
                so = x.get('source')
            else:
                text, ids, s, so = _clean(x, cap), [], 'low', None
            if not text:
                continue
            k = _key(text)
            if k in seen:                       # the model repeated itself: merge
                it = seen[k]
                it['show_ids'] = (it['show_ids'] + [i for i in ids if i not in it['show_ids']])[:10]
                if sev and _SEVERITIES.index(s) < _SEVERITIES.index(it['severity']):
                    it['severity'] = s
                continue
            it = {'text': _untag(text) if src else text, 'show_ids': ids}
            if sev:
                it['severity'] = s
            if src:
                g = True if guest_ids is None else bool(
                    guest_ids and (not ids or set(ids) & set(guest_ids)))
                p = True if pm_ids is None else bool(
                    pm_ids and (not ids or set(ids) & set(pm_ids)))
                it['source'] = _source(so, p, g, both=True)
            seen[k] = it
            out.append(it)
        if sev:
            out.sort(key=lambda i: _SEVERITIES.index(i['severity']))
        return out[:n]
    return {'headline': head, 'summary': _clean(d.get('summary'), 600),
            'highlights': items('highlights', 4, 160, src=True),
            'issues': items('issues', 6, 180, True, src=True),
            'patterns': items('patterns', 4, 180, src=True),
            'recommendations': items('recommendations', 4, 180, src=True),
            'labor_note': _clean(d.get('labor_note'), 200),
            'follow_ups': items('follow_ups', 6, 160), 'ai': 1}


def weekly_window(end=None, start=None):
    """(start, end) dates: default the 7 days ending yesterday."""
    end = end or (date.today() - timedelta(days=1))
    start = start or (end - timedelta(days=6))
    return start, end


def weekly_shows(db, start, end, access=None):
    """Shows that took place in [start, end] (a performance, the show date,
    or a load-in..load-out overlap), any status, never test / cancelled."""
    rows = db.execute("""
        SELECT s.id, s.name, s.venue, s.show_date, s.load_in_date, s.load_out_date,
               (SELECT MIN(p.perf_date) FROM show_performances p
                 WHERE p.show_id = s.id AND p.perf_date BETWEEN %s AND %s) AS first_perf,
               (SELECT MIN(p.perf_date) FROM show_performances p WHERE p.show_id = s.id) AS min_perf,
               (SELECT MAX(p.perf_date) FROM show_performances p WHERE p.show_id = s.id) AS max_perf
          FROM shows s
         WHERE COALESCE(s.is_test, 0) = 0 AND COALESCE(s.is_cancelled, 0) = 0 AND COALESCE(s.is_tentative, 0) = 0
           AND (EXISTS (SELECT 1 FROM show_performances p
                         WHERE p.show_id = s.id AND p.perf_date BETWEEN %s AND %s)
                OR s.show_date BETWEEN %s AND %s
                OR (s.load_in_date IS NOT NULL AND s.load_in_date <= %s
                    AND COALESCE(s.load_out_date, s.load_in_date) >= %s))
    """, (start, end, start, end, start, end, end, start)).fetchall()
    as_date = _d['as_date']
    out = []
    for r in rows:
        if access is not None and r['id'] not in access:
            continue
        cands = [as_date(r['first_perf'])]
        sd = as_date(r['show_date'])
        if sd and start <= sd <= end:
            cands.append(sd)
        li = as_date(r['load_in_date'])
        if li:
            cands.append(max(li, start))
        first = min([c for c in cands if c] or [end])
        out.append((first, (r['name'] or '').lower(), dict(r)))
    out.sort(key=lambda x: (x[0], x[1], x[2]['id']))
    return [(f, r) for f, _n, r in out]


def _fmt_d(d):
    return f"{d.strftime('%b')} {d.day}" if d else ''


def fmt_range(a, b):
    if not a:
        return ''
    if not b or a == b:
        return f'{_fmt_d(a)}, {a.year}'
    if a.year == b.year:
        return f'{_fmt_d(a)} – {_fmt_d(b)}, {b.year}'
    return f'{_fmt_d(a)}, {a.year} – {_fmt_d(b)}, {b.year}'


def build_inputs(db, start, end, with_labor, access=None):
    """(show_ids, facts, digests, counts, input_hash) — pure DB reads; no
    request needed (the weekly e-mail job calls it too). No show cap
    (3.79.3): a busy week gets a longer budget (`_weekly_budget`)."""
    as_date = _d['as_date']
    picked = weekly_shows(db, start, end, access)
    ids = [r['id'] for _f, r in picked]
    facts, digests = {}, []
    if not ids:
        return ids, facts, digests, {'shows': 0, 'performances': 0, 'settled': 0, 'unsettled': 0,
                                     'with_notes': 0, 'guest_comments': 0, 'guest_technical': 0,
                                     'guest_negative': 0, 'with_guest': 0}, ''
    internal = _d['postnotes_internal_keys']
    notes = {}
    for r in db.execute('SELECT show_id, field_key, field_value FROM post_show_notes '
                        'WHERE show_id = ANY(%s)', (ids,)).fetchall():
        if r['field_key'] not in internal:
            notes.setdefault(r['show_id'], {})[r['field_key']] = r['field_value'] or ''
    perfs = {}
    for r in db.execute('SELECT show_id, perf_date, perf_time FROM show_performances '
                        'WHERE show_id = ANY(%s) AND perf_date BETWEEN %s AND %s '
                        'ORDER BY perf_date, perf_time', (ids, start, end)).fetchall():
        d = as_date(r['perf_date'])
        perfs.setdefault(r['show_id'], []).append([d.isoformat() if d else '', (r['perf_time'] or '')[:20]])
    comments, ncomments = {}, {}
    for r in db.execute("""
        SELECT c.show_id, c.body, c.created_at, c.author_name, u.display_name, u.username
          FROM show_comments c LEFT JOIN users u ON u.id = c.user_id
         WHERE c.show_id = ANY(%s) AND c.deleted_at IS NULL
           AND c.created_at >= %s::date - INTERVAL '3 days'
           AND c.created_at < %s::date + INTERVAL '1 day'
         ORDER BY c.created_at DESC, c.id DESC""", (ids, start, end)).fetchall():
        ncomments[r['show_id']] = ncomments.get(r['show_id'], 0) + 1
        lst = comments.setdefault(r['show_id'], [])
        if len(lst) < _COMMENTS_PER_SHOW:
            lst.append(r)
    names = {}
    for r in db.execute("""
        SELECT lr.show_id, cm.name FROM labor_requests lr
          JOIN crew_members cm ON cm.id = lr.scheduled_crew_member_id WHERE lr.show_id = ANY(%s)
        UNION
        SELECT p.show_id, cm.name FROM post_show_labor p
          JOIN crew_members cm ON cm.id = p.crew_member_id WHERE p.show_id = ANY(%s)""",
            (ids, ids)).fetchall():
        names.setdefault(r['show_id'], set()).add(r['name'])
    unsettled = _d['unsettled_show_ids'](db, ids)
    try:
        gear = _d['asset_totals'](db, ids)
    except Exception as e:
        gear = {}
        _log().warning(f'AI_SUMMARY_ASSETS_FAILED err={type(e).__name__}')
    # 3.91.0: the same money billed INSIDE the week (partial-invoice rules:
    # gear by rental day, external rentals in the run's first period). The
    # PDF leads with these and shows the full-run figures beside them.
    gear_wk = None
    if 'asset_totals_period' in _d:
        try:
            gear_wk = _d['asset_totals_period'](db, ids, start, end)
        except Exception as e:
            _log().warning(f'AI_SUMMARY_ASSETS_FAILED err={type(e).__name__} part=week')
    pms = _d['pm_contacts_many'](db, ids)
    spot_on = _d['module_enabled']('spot')
    # Guest survey comments (3.62.0): ONE read for the window, through the
    # module's own reader. Wrapped like the spot block — an optional module
    # that is off, missing or unhappy must never fail the run, and only the
    # exception TYPE is logged (comment text never reaches syslog).
    guest = {}
    try:
        gcm = _guest_module()
        guest = gcm.comments_for_shows(db, ids) if gcm else {}
    except Exception as e:
        guest = {}
        _log().warning(f'AI_SUMMARY_GUEST_FAILED err={type(e).__name__}')
    labor = {}   # {show id: its labor facts}
    todo = [i for i in ids if i not in unsettled] if with_labor else []
    with _d['show_rows_batched'](todo):
        for sid in todo:
            lf = labor[sid] = {}
            try:
                lines, total = _d['calc_post_show_labor_cost'](db, sid)
                lf['labor_total'] = round(float(total or 0), 2)
                lf['labor_hours'] = round(sum(float(l.get('hours') or 0) for l in lines
                                              if not l.get('is_billable_extra')
                                              and not l.get('is_day_subtotal')), 2)
            except Exception as e:
                _log().warning(f'AI_SUMMARY_LABOR_FAILED show_id={sid} err={type(e).__name__}')
            # 3.91.0: lines worked inside the week (overtime still allocated
            # over the whole settlement — the partial-invoice engine).
            if 'labor_total' in lf and 'labor_cost_period' in _d:
                try:
                    lines, total = _d['labor_cost_period'](db, sid, start, end)
                    lf['labor_total_wk'] = round(float(total or 0), 2)
                    lf['labor_hours_wk'] = round(sum(float(l.get('hours') or 0) for l in lines
                                                     if not l.get('is_billable_extra')
                                                     and not l.get('is_day_subtotal')), 2)
                except Exception as e:
                    _log().warning(f'AI_SUMMARY_LABOR_FAILED show_id={sid} '
                                   f'err={type(e).__name__} part=week')
    total_perfs = 0
    for _first, s in picked:
        sid = s['id']
        n = notes.get(sid, {})
        pm = ((pms.get(sid) or {}).get('show_pm') or {}).get('name') or ''
        dates = [as_date(x) for x in (s['load_in_date'], s['load_out_date'], s['show_date'],
                                      s['min_perf'], s['max_perf'])]
        dates = [x for x in dates if x]
        settled = sid not in unsettled
        f = {'id': sid, 'name': s['name'] or f'Show #{sid}', 'venue': s['venue'] or '',
             'dates': fmt_range(min(dates), max(dates)) if dates else '',
             # The show's whole run (3.90.0), ISO — the PDF marks a show that
             # runs past the week (its billed figures cover the whole run).
             # Facts only: never part of what the model is given.
             'span': [min(dates).isoformat(), max(dates).isoformat()] if dates else None,
             'perfs': perfs.get(sid, []), 'pm': pm,
             'crew_called': (n.get('crew_called') or '')[:20],
             'cast_count': (n.get('cast_count') or '')[:10],
             'crew_count': (n.get('crew_count') or '')[:10],
             'comments': ncomments.get(sid, 0), 'settled': settled}
        # The team's own words, printed word for word under the show in the
        # PDF. Facts only — the model gets the same text through the digest,
        # never this copy. The same text typed in two boxes prints once,
        # under both labels.
        pm_notes = {}
        for key, label in _NOTE_KEYS:
            body = _cut(_as_written(n.get(key), money=True), _PM_NOTE_PDF_MAX)
            if body:
                pm_notes.setdefault(_same_text(body), [[], body])[0].append(label)
        f['pm_notes'] = [[' + '.join(labels), body] for labels, body in pm_notes.values()]
        total_perfs += len(f['perfs'])
        f.update(labor.get(sid, {}))
        # Rental $ (3.58.0): billed in-house gear and external rentals, from
        # the same reader the Reports use. Facts only, never sent to the
        # model; the PDF prints them only for viewers who can see asset $.
        a_in, a_ext = gear.get(sid, (0.0, 0.0))
        f['assets_in'], f['assets_ext'] = round(a_in, 2), round(a_ext, 2)
        if gear_wk is not None:
            w_in, w_ext = gear_wk.get(sid, (0.0, 0.0))
            f['assets_in_wk'], f['assets_ext_wk'] = round(w_in, 2), round(w_ext, 2)
        if spot_on:
            try:
                import spot_module
                peak = unit = mx = mx_unit = None
                for c in spot_module.captures_for_show(db, sid):
                    if not (start.isoformat() <= (c.get('date') or '') <= end.isoformat()):
                        continue
                    for m in c.get('monitors') or []:
                        st = m.get('stats') if isinstance(m.get('stats'), dict) else m
                        v = st.get('leq') if isinstance(st, dict) else None
                        u = ' '.join(str(m.get('unit') or '').split())[:12]
                        if isinstance(v, (int, float)) and (peak is None or v > peak):
                            peak, unit = v, u
                        # 3.74.0: the loudest moment too, printed beside the
                        # Leq (never sent to the model).
                        w = st.get('max') if isinstance(st, dict) else None
                        if isinstance(w, (int, float)) and (mx is None or w > mx):
                            mx, mx_unit = w, u
                if peak is not None:
                    f['peak_leq'] = round(float(peak), 1)
                    f['peak_leq_unit'] = unit or ''
                if mx is not None:
                    f['peak_max'] = round(float(mx), 1)
                    f['peak_max_unit'] = mx_unit or ''
            except Exception as e:
                _log().warning(f'AI_SUMMARY_SOUND_FAILED show_id={sid} err={type(e).__name__}')
        # Guest survey comments (3.62.0): the counts are facts (printed, and
        # sent to the reduce); the text itself goes to the model in its own
        # block below.
        gcs = guest.get(sid) or []
        g_tech = [c for c in gcs if c.get('is_technical')]
        f['guest_comments'] = len(gcs)
        f['guest_technical'] = len(g_tech)
        f['guest_negative'] = sum(1 for c in gcs if c.get('sentiment') == 'negative')
        # The guests' own words, printed word for word under the show in the
        # PDF. Facts only — the model gets its own (shorter) copy through the
        # digest; no respondent name is ever read. The same text twice (one
        # guest answered two questions with it, or two guests agree) prints
        # once with a count.
        same, gnotes = {}, []
        for c in gcs:
            body = _cut(_as_written(c.get('text')), _GUEST_NOTE_PDF_MAX)
            if not body:
                continue
            d = c.get('show_date')
            when = f'{d:%b} {d.day}' if hasattr(d, 'day') else ''
            areas = ', '.join(c.get('areas') or [])
            k = (when, _same_text(body))
            if k in same:
                same[k][3] += 1
                continue
            same[k] = [' · '.join(x for x in (when, areas) if x), c.get('sentiment') or '', body, 1]
            gnotes.append(same[k])
        f['guest_notes'] = gnotes[:_GUEST_NOTES_PDF_PER_SHOW]
        f['guest_notes_more'] = max(0, len(gnotes) - _GUEST_NOTES_PDF_PER_SHOW)
        facts[str(sid)] = f
        # ── text for the model (scrubbed; no names, no $, no headcounts) ──
        known = set(names.get(sid, ()))
        if pm:
            known.add(pm)
        for c in comments.get(sid, []):
            for k in ('display_name', 'username', 'author_name'):
                if c[k]:
                    known.add(c[k])
        sections = []
        for key, label in _NOTE_KEYS:
            txt = scrub(_cut(n.get(key, ''), _NOTE_MAX), known)
            if txt.strip():
                sections.append(f'[{label}]\n{txt}')
        clines = []
        for c in comments.get(sid, []):
            cd = as_date(c['created_at'])
            body = scrub(_cut(' '.join(str(c['body'] or '').split()), _COMMENT_MAX), known)
            if body:
                clines.append(f"- Staff comment ({cd.isoformat() if cd else ''}): {body}")
        glines = []
        for c in g_tech + [c for c in gcs if not c.get('is_technical')
                           and c.get('sentiment') == 'negative']:
            body = scrub(_cut(' '.join(str(c.get('text') or '').split()), _GUEST_MAX), known)
            if not body:
                continue
            areas = ', '.join(c.get('areas') or []) or ('Technical' if c.get('is_technical')
                                                        else 'General')
            glines.append(f'- ({areas}, {c.get("sentiment") or "neutral"}) "{body}"')
            if len(glines) >= _GUEST_PER_SHOW:
                break
        head = (f"Show: {f['name']} | Venue: {f['venue'] or '—'} | Dates: {f['dates'] or '—'} | "
                f"Performances this week: {len(f['perfs'])}")
        if f['crew_called']:
            head += f"\nCrew called: {f['crew_called']}"

        def _msg(cl, gl):
            parts = [head] + sections
            if cl:
                parts.append('[Comments, newest first]\n' + '\n'.join(cl))
            if gl:
                parts.append('[Guest comments]\n' + '\n'.join(gl))
            return '\n'.join(parts)
        msg = _msg(clines, glines)
        # Both lists shed their LAST line — staff comments are oldest-last,
        # guest comments least-technical-last — the longer list first, so a
        # week of guest comments can't push the staff's own notes out of the
        # prompt and neither block is cut off mid-sentence.
        while len(msg) > _SHOW_PROMPT_MAX and (clines or glines):
            drop = glines if (glines and len(glines) > len(clines)) else (clines or glines)
            drop.pop()
            msg = _msg(clines, glines)
        if len(msg) > _SHOW_PROMPT_MAX:
            msg = msg[:_SHOW_PROMPT_MAX] + ' …[trimmed]'
        has_text = bool(sections or clines or glines)
        fb = _first_sentence(scrub(n.get('show_notes_tour') or n.get('house_notes') or '', known))
        # A show whose only guest comments are non-technical praise sends the
        # model nothing (feeding it "loved it" lines makes them the week's
        # highlight), but the PDF still prints its guest count — so the canned
        # line has to say what those comments were, or the two contradict.
        digests.append({'show_id': sid, 'has_text': has_text, 'user': msg, 'fallback': fb,
                        'guest_quiet': 0 if has_text else len(gcs),
                        # What the model was given (3.74.0), so its PM / guest
                        # labels can be bounded by it.
                        'has_pm': bool(sections or clines), 'has_guest': bool(glines)})
    n_unsettled = len([i for i in ids if i in unsettled])
    counts = {'shows': len(ids), 'performances': total_perfs,
              'settled': len(ids) - n_unsettled, 'unsettled': n_unsettled,
              'with_notes': sum(1 for dg in digests if dg['has_text']),
              'guest_comments': sum((x.get('guest_comments') or 0) for x in facts.values()),
              'guest_technical': sum((x.get('guest_technical') or 0) for x in facts.values()),
              'guest_negative': sum((x.get('guest_negative') or 0) for x in facts.values()),
              'with_guest': sum(1 for x in facts.values() if x.get('guest_comments'))}
    h = hashlib.sha256(json.dumps({'pv': PROMPT_VERSION, 'model': model(), 's': start.isoformat(),
                                   'e': end.isoformat(), 'wl': 1 if with_labor else 0,
                                   'f': facts, 'd': digests}, sort_keys=True,
                                  default=str).encode()).hexdigest()
    return ids, facts, digests, counts, h


def model_hash(start, end, facts, digests, counts):
    """Hash of exactly what the MODEL is given (prompts, show ids, names /
    venues and counts of the reduce input) — never labor, so a with-labor and
    a without-labor run of the same week share the model's output."""
    return hashlib.sha256(json.dumps({
        'pv': PROMPT_VERSION, 'model': model(), 's': start.isoformat(), 'e': end.isoformat(),
        'd': [[d['show_id'], d['has_text'], d['user'], d['fallback']] for d in digests],
        # Every fact _reduce_input sends must be here (3.60.0: peak sound,
        # dates, performance count reach the model; 3.62.0: the guest counts).
        'n': {k: [f.get('name', ''), f.get('venue', ''), f.get('dates', ''),
                  len(f.get('perfs') or []), f.get('peak_leq'), f.get('guest_comments'),
                  f.get('guest_technical'), f.get('guest_negative')] for k, f in facts.items()},
        'c': {k: counts.get(k) for k in ('shows', 'performances', 'settled', 'unsettled',
                                         'guest_comments', 'guest_technical', 'guest_negative',
                                         'with_guest')},
        'p': [_WS_SHOW_PROMPT, _WS_WEEK_PROMPT]}, sort_keys=True, default=str).encode()).hexdigest()


def _reusable_result(db, mhash, exclude_id=None, mdl=None):
    """The newest complete (not partial) weekly result made from the same
    model input, or None."""
    if not mhash:
        return None
    # model = the model the job actually RAN on (the claimer's), which can
    # differ from the hashed one when servers run different models.
    r = db.execute("SELECT id, result_json FROM ai_jobs WHERE kind=%s AND status='done' "
                   "AND model_hash=%s AND test_mode=%s AND partial=0 AND result_json IS NOT NULL "
                   "AND model=%s AND id <> %s ORDER BY id DESC LIMIT 1",
                   (WEEKLY, mhash, _tm(), mdl or model(), exclude_id or 0)).fetchone()
    if not r:
        return None
    try:
        res = json.loads(r['result_json'])
    except ValueError:
        return None
    if not isinstance(res, dict) or not isinstance(res.get('shows'), dict) or not res.get('week'):
        return None
    res['_id'] = r['id']
    return res


def _derived_result(src, payload, with_labor):
    """A run's result built from another run's model output plus THIS
    run's own facts (its labor $ only if it was made with labor)."""
    digests = payload.get('digests') or []
    return {'v': 1, 'start': payload.get('start'), 'end': payload.get('end'),
            'with_labor': bool(with_labor), 'model': src.get('model') or model(),
            'order': [dg['show_id'] for dg in digests], 'facts': payload.get('facts') or {},
            'counts': payload.get('counts') or {}, 'shows': src['shows'], 'week': src['week'],
            'partial': 0, 'generated_at': src.get('generated_at') or
            datetime.now().isoformat(timespec='minutes'), 'reused_from': src['_id'],
            'ran_on': src.get('ran_on') or ''}


def _complete_from(db, jid, src, payload, with_labor):
    """Finish a just-enqueued (still queued, same transaction) weekly job
    from an existing result — no model call. The caller commits."""
    res = _derived_result(src, payload, with_labor)
    n = len(payload.get('digests') or []) + 1
    db.execute("UPDATE ai_jobs SET status='done', stage='Done', result_json=%s, partial=0, "
               "progress_done=%s, progress_total=%s, payload_json=NULL, model=%s, ran_on=%s, "
               "started_at=NOW(), finished_at=NOW() WHERE id=%s AND status='queued'",
               (json.dumps(res, default=str), n, n, res['model'], (res.get('ran_on') or None), jid))


def _ask(job, messages, validator, deadline, step='AI call'):
    """(validated dict or None, calls). One retry on bad JSON, inside the
    same `deadline` seconds. An Ollama error or timeout on this call → None
    (the caller falls back); unreachable (nothing delivered) or cancelled
    propagate."""
    calls = 0
    end = time.monotonic() + deadline

    def _check(raw):
        # Model output is untrusted (notes can carry prompt injection): a
        # validator that trips over it is a bad answer, never a failed run.
        try:
            return validator(_parse(raw))
        except Exception as e:
            _log().warning(f"AI_OUTPUT_REJECTED job={job['id']} err={type(e).__name__}")
            return None
    try:
        raw = _chat(job, step, messages, deadline_s=deadline, max_bytes=65536)
        calls += 1
        v = _check(raw)
        if v:
            return v, calls
        left = end - time.monotonic()
        if left < 15:
            return None, calls
        msgs = messages + [{'role': 'assistant', 'content': (raw or '')[:4000]},
                           {'role': 'user', 'content': _RETRY_MSG}]
        raw = _chat(job, step + ' (retry: the first answer was not usable)', msgs,
                    deadline_s=left, max_bytes=65536)
        calls += 1
        return _check(raw), calls
    except oc.OllamaUnavailable:
        raise
    except oc.OllamaError as e:
        if e.code == 'cancelled':
            raise _Cancelled()
        # Codes only: the step text names the show.
        _log().warning(f"AI_CALL_FAILED job={job['id']} kind={job['kind']} "
                       f"code={re.sub(r'[^a-z0-9_]', '_', e.code)[:40]}")
        job['_last_err'] = e.code       # in-memory only: lets a caller name the failure
        return None, calls + 1


def _reduce_input(order, shows, facts, counts):
    """The weekly (reduce) call's input: only the shows that had notes —
    a show whose own summary failed is kept with its fallback line (the
    model reads the rest as a count — 3.59.0, it used to make "no notes for
    12 shows" the week's highlight), each with the non-$ facts that help
    the analysis (venue, performances, peak sound level, how many guest
    survey comments the show drew). Guest counts are listed only where there
    are any, so a week without them reads exactly as it did before 3.62.0."""
    def build(drop_fu, drop_low, max_hl):
        lst = []
        for sid in order:
            s, f = shows.get(str(sid)) or {}, facts.get(str(sid)) or {}
            if not s.get('ai') and not s.get('ai_failed'):
                continue                   # no notes at all
            it = {'show_id': sid, 'name': f.get('name', ''), 'venue': f.get('venue', ''),
                  'dates': f.get('dates', ''), 'performances': len(f.get('perfs') or []),
                  'one_liner': s.get('one_liner', ''),
                  'issues': [i for i in s.get('issues', []) if not drop_low or i.get('severity') != 'low']}
            if s.get('ai_failed'):         # had notes; its own summary failed
                it['summary_unavailable'] = True
            if f.get('peak_leq') is not None:
                it['peak_sound_leq_db'] = f['peak_leq']
            if f.get('guest_comments'):
                it['guest_comments'] = f.get('guest_comments') or 0
                it['guest_technical_comments'] = f.get('guest_technical') or 0
                it['guest_negative_comments'] = f.get('guest_negative') or 0
            if not drop_fu:
                it['follow_ups'] = s.get('follow_ups', [])
            if max_hl:
                it['highlights'] = s.get('highlights', [])[:max_hl]
            lst.append(it)
        n = counts.get('shows', 0)
        cn = {'shows': n, 'performances': counts.get('performances', 0),
              'shows_with_notes': len(lst), 'shows_without_notes': max(0, n - len(lst)),
              'labor_settled': counts.get('settled', 0),
              'labor_not_settled': counts.get('unsettled', 0)}
        if counts.get('guest_comments'):
            cn['guest_comments'] = counts.get('guest_comments', 0)
            cn['guest_technical_comments'] = counts.get('guest_technical', 0)
            cn['guest_negative_comments'] = counts.get('guest_negative', 0)
            cn['shows_with_guest_comments'] = counts.get('with_guest', 0)
        return json.dumps({'counts': cn, 'shows': lst}, ensure_ascii=False)
    # Praise goes last: the report has its own section for it (3.108.0).
    for step in ((False, False, 3), (True, False, 3), (True, True, 1), (True, True, 0)):
        txt = build(*step)
        if len(txt) <= _REDUCE_MAX:
            return txt
    # Still too long (a busy range — no show cap since 3.79.3): keep the
    # shows with the most serious issues whole and drop the rest, saying how
    # many were left out. Never cut the JSON text itself (that sent the model
    # half a document).
    data = json.loads(txt)
    rank = {'high': 0, 'medium': 1, 'low': 2}

    def weight(it):
        iss = it.get('issues') or []
        return (min([rank.get(i.get('severity'), 3) for i in iss] or [4]), -len(iss))
    keep = sorted(data['shows'], key=weight)
    while keep:
        keep.pop()
        data['counts']['shows_with_notes_not_listed'] = len(data['shows']) - len(keep)
        out = json.dumps({'counts': data['counts'],
                          'shows': [it for it in data['shows'] if it in keep]}, ensure_ascii=False)
        if len(out) <= _REDUCE_MAX:
            return out
    return json.dumps({'counts': data['counts'], 'shows': []}, ensure_ascii=False)


def _dg_has(dg, what):
    """Did this show's prompt carry team text ('pm') / guest text ('guest')?
    Digests queued before 3.74.0 lack the flags: read them off the prompt."""
    k = 'has_' + what
    if k in dg:
        return bool(dg[k])
    u = str(dg.get('user') or '')
    if what == 'guest':
        return '\n[Guest comments]\n' in u
    return bool(re.search(r'\n\[(?!Guest comments\])[^\]\n]+\]\n', u))


def _weekly_budget(digests):
    """Seconds one weekly run may spend on model calls: 3 min per show with
    notes plus the reduce's reserve (at least 30 min), no overall cap — a
    busy week simply runs longer. Past it the rest falls back (partial)."""
    n = sum(1 for dg in digests if dg.get('has_text'))
    return max(_WEEKLY_BUDGET_S, _WEEKLY_PER_SHOW_S * n + _REDUCE_RESERVE_S)


_FALLBACK_ITEMS = 12


def _fallback_week(order, shows, counts):
    """The top of the report when the weekly call gave nothing: what the
    per-show summaries found (nothing else in the report prints it)."""
    def pull(key):
        out = []
        for sid in order:
            for it in (shows.get(str(sid)) or {}).get(key) or []:
                it = it if isinstance(it, dict) else {'text': it}
                if it.get('text'):
                    out.append(dict(it, show_ids=[int(sid)]))
        return out
    issues = sorted(pull('issues'), key=lambda i: _SEVERITIES.index(i.get('severity'))
                    if i.get('severity') in _SEVERITIES else 2)
    text = 'The AI did not write a summary of the week. The lists below come from the summary of each show.'
    if len(issues) > _FALLBACK_ITEMS:
        text += f' The {_FALLBACK_ITEMS} most serious of {len(issues)} issues are listed.'
    return {'headline': f"{counts.get('shows', 0)} shows, {counts.get('performances', 0)} performances: "
                        f"{len(issues)} issue{'' if len(issues) == 1 else 's'} flagged",
            'summary': text if any((s or {}).get('ai') for s in shows.values()) else '',
            'highlights': pull('highlights')[:_FALLBACK_ITEMS], 'issues': issues[:_FALLBACK_ITEMS],
            'patterns': [], 'recommendations': [], 'labor_note': '',
            'follow_ups': pull('follow_ups')[:_FALLBACK_ITEMS], 'ai': 0}


def _exec_weekly(job, t0):
    payload = json.loads(job['payload_json'] or '{}')
    facts, digests, counts = payload.get('facts') or {}, payload.get('digests') or [], payload.get('counts') or {}
    n = len(digests)
    total = n + 1
    if not payload.get('fresh'):
        # Someone finished a run of the same model input meanwhile (e.g. the
        # same week with / without labor): reuse its output, no model call.
        db = _d['get_db']()
        try:
            src = _reusable_result(db, job.get('model_hash'), job['id'], job.get('model') or model())
        finally:
            db.close()
        if src:
            res = _derived_result(src, payload, job['with_labor'])
            _finish(job, 'done', stage='Done', progress_done=total, partial=0,
                    result_json=json.dumps(res, default=str))
            _log().info(f"AI_SUMMARY_REUSED job={job['id']} from={src['_id']}")
            return

    run_budget = _weekly_budget(digests)

    def left():
        return run_budget - (time.monotonic() - t0)
    shows, calls, partial = {}, 0, 0
    for i, dg in enumerate(digests):
        _progress(job, stage=f'Summarising show {i + 1} of {n}', done=i, total=total)
        sid = dg['show_id']
        if not dg.get('has_text'):
            n_g = dg.get('guest_quiet') or 0
            shows[str(sid)] = {
                'one_liner': (f'No post-show notes; {n_g} guest survey comment'
                              f'{"" if n_g == 1 else "s"}, none technical or negative.'
                              if n_g else 'No post-show notes or comments recorded.'),
                'highlights': [], 'issues': [], 'follow_ups': [], 'ai': 0}
            continue
        # Out of time → the remaining shows get the fallback text (partial),
        # never a failed run that throws away the summaries already made.
        budget = min(float(_WEEKLY_PER_SHOW_S), left() - _REDUCE_RESERVE_S)
        res, c = (None, 0) if budget < 20 else _ask(
            job, [{'role': 'system', 'content': _WS_SHOW_PROMPT},
                  {'role': 'user', 'content': dg['user']}],
            lambda d, _p=_dg_has(dg, 'pm'), _g=_dg_has(dg, 'guest'): validate_show(d, _p, _g), budget,
            step='Show summary: ' + str((facts.get(str(sid)) or {}).get('name') or f'Show #{sid}'))
        calls += c
        if not res:
            partial = 1
            res = {'one_liner': _clean(dg.get('fallback') or '', 140) or 'Summary unavailable.',
                   'highlights': [], 'issues': [], 'follow_ups': [], 'ai': 0, 'ai_failed': 1}
        shows[str(sid)] = res
    _progress(job, stage='Writing the weekly summary', done=n, total=total)
    order = [dg['show_id'] for dg in digests]
    valid = set(order)
    gids = {dg['show_id'] for dg in digests if _dg_has(dg, 'guest')}
    pids = {dg['show_id'] for dg in digests if _dg_has(dg, 'pm')}
    week = None
    if any(s.get('ai') for s in shows.values()) and left() >= 30:
        week, c = _ask(job, [{'role': 'system', 'content': _WS_WEEK_PROMPT},
                             {'role': 'user', 'content': _reduce_input(order, shows, facts, counts)}],
                       lambda d: validate_week(d, valid, gids, pids), min(float(_REDUCE_RESERVE_S), left()),
                       step='Weekly summary (all shows)')
        calls += c
    if not week:
        if any(s.get('ai') for s in shows.values()):
            partial = 1
        week = _fallback_week(order, shows, counts)
    result = {'v': 1, 'start': payload.get('start'), 'end': payload.get('end'),
              'with_labor': bool(job['with_labor']), 'model': used_model(job),
              'order': order, 'facts': facts, 'counts': counts, 'shows': shows, 'week': week,
              'partial': partial, 'generated_at': datetime.now().isoformat(timespec='minutes'),
              'ran_on': ran_on(job)}
    _finish(job, 'done', stage='Done', progress_done=total, partial=partial,
            result_json=json.dumps(result, default=str))
    _log().info(f"AI_SUMMARY_DONE job={job['id']} secs={int(time.monotonic() - t0)} "
                f"calls={calls} partial={partial}")


# ── guest survey review (3.63.0) ─────────────────────────────────────────────
# A background pass over a freshly imported Qualtrics export: classify, then
# place the comments whose show name the deterministic matcher could not
# resolve. The keyword filter in guest_survey.py scores 91% recall / 94%
# precision against two careful human readers who agreed with each other 340
# times out of 341, so this pass exists for the ~1.5 comments a week written
# with no technical vocabulary at all ("We had difficulty understanding the
# words") and for names that drift past the matcher.
#
# It NEVER overwrites the deterministic answer: guest_comments_module writes
# the model's verdict to its own ai_* columns and readers prefer it, so AI
# off / unreachable / never run is byte-for-byte the old behaviour, and
# "undo all AI" is one UPDATE.
#
# Safety is constraint, not permission. Classification may only use the seven
# area keys guest_survey already defines; a match may only name a show id the
# code itself computed for that venue on that date. Anything else the model
# says is dropped by the validator here, and the module re-checks the id
# against the database before writing — the validator is the first gate, not
# the only one.

_GUEST_CONTEXT = (
    "Context: you are reading one guest's own answer to a post-show survey at a performing-arts "
    "center (concerts, Broadway tours, orchestra, dance, comedy, family and school shows). "
    "Guests are not technical people and rarely use technical words; they write what they "
    "noticed, in their own words, and they are often blunt.\n")

_GUEST_CLASSIFY_PROMPT = (
    "You build a THEATRICAL TECHNICAL REPORT from guest survey comments for the production crew "
    "(sound, lighting, video, stage effects) of a performing-arts center.\n" + _GUEST_CONTEXT +
    "A comment is TECHNICAL only when the guest describes how the show SOUNDED or LOOKED to them, "
    "or a technical problem the crew could fix: not being able to hear or understand, too loud, "
    "too quiet, bad mix, echo, a hearing loop or captions that failed, lights in their eyes, "
    "strobes, too dark (to see the stage, or to find their seat - tripping or falling in the dark "
    "is lighting), too bright, a blocked or partial view, video screens glitching, lagging or "
    "missing, haze or smoke, an equipment failure. Praise for the SAME things counts too "
    "(\"the sound was crystal clear\", \"the lighting was stunning\").\n"
    "Judge what the guest MEANT, not single words: \"we had difficulty understanding the words\" "
    "is audio although it names no equipment.\n"
    "NOT technical - answer false, even when the comment is long or angry: staff, ushers, "
    "security, service, friendliness; parking, traffic, garages, exits, signage, getting in or "
    "out; tickets, prices, fees, the app, QR codes; food, drink, bars, wine; seats, comfort, "
    "legroom, temperature, restrooms, cleanliness; other guests' behaviour; and how good the "
    "show, cast, performers, music or production were (\"fantastic show\", \"excellent "
    "performance\", \"great production value\" are NOT technical). Mentioning that the guest "
    "\"heard\" or \"saw\" something is not technical unless it is about how it sounded or "
    "looked.\n"
    "Areas (one or more, only for a technical comment):\n"
    "  acoustics  - how the room itself sounds: echo, reverberation, boomy or dead sound.\n"
    "  audio      - amplified sound: speakers, microphones, the mix, volume, muffled or "
    "distorted, can't hear or understand speech, lyrics or dialogue.\n"
    "  assistive  - hearing loops, assistive-listening devices, captions, interpreters.\n"
    "  lighting   - stage, house and aisle lighting: lights in the audience's eyes, strobes, "
    "flashing, glare, too dark, too bright.\n"
    "  video      - screens, projection, cameras, LED walls, video playback.\n"
    "  sightlines - what the guest could or could not see of the stage: obstructed or partial view.\n"
    "  other_tech - haze, fog, smoke, pyro, effects, a visible equipment failure or glitch.\n"
    "Examples:\n"
    "  \"The staff is always very friendly and helpful.\" -> false\n"
    "  \"Traffic leaving the theater is horrible!\" -> false\n"
    "  \"The show was fantastic, enjoyed the wine and food.\" -> false\n"
    "  \"Excellent performance by the soloist.\" -> false\n"
    "  \"Exit signs led to a closed garage exit; an usher would not let us stand to watch the "
    "encore.\" -> false\n"
    "  \"The white lights flashing in our faces all night gave us migraines.\" -> true, "
    "[\"lighting\"]\n"
    "  \"Couldn't understand a word the actors said.\" -> true, [\"audio\"]\n"
    "  \"Too dark - my mother tripped on the stairs finding our seats.\" -> true, [\"lighting\"]\n"
    "  \"The side screens kept freezing.\" -> true, [\"video\"]\n"
    "  \"Sound was perfect from the balcony.\" -> true, [\"audio\"]\n"
    "When in doubt, answer false: a missed comment costs less than a report full of noise.\n"
    "Answer for EVERY id you are given, each exactly once, and never for an id you were not "
    "given. Return ONLY a JSON object:\n"
    '{"comments": [{"id": int, "technical": true|false, '
    '"areas": [one or more of the seven keys above; [] when technical is false], '
    '"note": string (<=120 chars, why, in plain words; "" when technical is false)}]}')

_GUEST_MATCH_PROMPT = (
    "You place guest survey comments against the shows that actually played.\n" + _GUEST_CONTEXT +
    "You are given one venue, one date, every show that played there that date with its id and "
    "start times, and the guest comments whose show the system could not place. The survey cuts "
    "a show name off at 30 characters and spells names differently from us - straight or curly "
    "apostrophes, \"&\" for \"and\", a subtitle dropped or added - so weigh the name, the "
    "start time the guest answered for, and what the comment itself says, together.\n"
    "Rules:\n"
    "- Give the id of the show a comment is about, or null.\n"
    "- Use ONLY the show ids listed. Never invent one, and never answer for a comment id you "
    "were not given.\n"
    "- If two of the listed shows both fit, answer null. Do not guess and do not pick the "
    "likelier one: a wrong show is worse than no show.\n"
    "- A comment that names no show, or names something that is plainly none of these shows, "
    "is null.\n"
    "Return ONLY a JSON object:\n"
    '{"picks": [{"id": <comment id>, "show_id": <one of the listed show ids, or null>, '
    '"note": string (<=120 chars, what made it that show; "" when show_id is null)}]}')


def _guest_module():
    """The data side of the review, imported lazily and only while the module
    is on - the same shape as the spot / guest blocks in build_inputs.
    ai_module must not import it at module level: it imports ai_module back."""
    if not _d['module_enabled']('guest_comments'):
        return None
    import guest_comments_module
    return guest_comments_module


def _guest_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return str(v or '').strip().lower() in ('1', 'true', 'yes', 'y')


def validate_guest_classify(d, ids, areas=None, texts=None):
    """[{'id', 'technical', 'areas', 'note'}] for the comments SENT.

    ids are clamped to the batch (each at most once), areas to
    guest_survey.CATEGORY_ORDER, the note cleaned like every other model
    string. Anything else the model made up is dropped. None - a bad answer,
    which _ask retries once - when nothing usable is left.

    With `texts` ({id: comment text}, 3.66.4) the verdict is bounded by the
    comment's own words (guest_survey.supported_areas): an area the words
    cannot support is dropped, a technical verdict with no area left falls
    back to the keyword engine's areas when it calls the comment technical,
    and is refused otherwise - whatever the model said. A small model
    called "the staff is friendly" technical; this is what stops it."""
    if not isinstance(d, dict):
        return None
    import guest_survey
    if areas is None:
        areas = set(guest_survey.CATEGORY_ORDER)
    out, seen = [], set()
    for x in _as_list(d.get('comments')):
        if not isinstance(x, dict):
            continue
        try:
            i = int(x.get('id'))
        except (TypeError, ValueError, OverflowError):     # 1e400 -> inf
            continue
        if i not in ids or i in seen:
            continue
        seen.add(i)
        tech = _guest_bool(x.get('technical'))
        got = []
        for a in _as_list(x.get('areas')):
            a = str(a or '').strip().lower()
            if a in areas and a not in got:
                got.append(a)
        if tech and texts is not None:
            txt = texts.get(i, '')
            sup = [a for a in guest_survey.supported_areas(txt) if a in areas]
            got = [a for a in got if a in sup]
            if not got:
                # None of the model's areas fits the words: that is the
                # strongest sign the verdict is wrong, so it is refused -
                # unless the keyword engine itself calls the comment
                # technical, whose areas then stand (never a guessed one).
                kw = guest_survey.classify(txt)
                got = [a for a in ((kw or {}).get('categories') or []) if a in areas]
            if not got:
                tech = False
        elif tech and not got and 'other_tech' in areas:
            # No texts to check against (direct callers / tests): an area
            # the model invented still files under OTHER TECHNICAL.
            got = ['other_tech']
        out.append({'id': i, 'technical': tech, 'areas': got[:4] if tech else [],
                    'note': _clean(x.get('note'), 120) if tech else ''})
    return out or None


def validate_guest_match(d, comment_ids, show_ids):
    """[{'comment_id', 'show_id' (int or None), 'note'}] for the comments SENT.

    A show id outside the candidate set this group was given is dropped whole
    - the model cannot reach a show that did not play that venue that day. A
    null pick is KEPT (apply_matches writes nothing for it) so an honest "I
    cannot tell" counts as a usable answer and is not retried."""
    if not isinstance(d, dict):
        return None
    out, seen = [], set()
    for x in _as_list(d.get('picks')):
        if not isinstance(x, dict):
            continue
        try:
            cid = int(x.get('id'))
        except (TypeError, ValueError, OverflowError):
            continue
        if cid not in comment_ids or cid in seen:
            continue
        sid = x.get('show_id')
        if sid is None or (isinstance(sid, str) and sid.strip().lower() in ('', 'null', 'none')):
            sid = None
        else:
            try:
                sid = int(sid)
            except (TypeError, ValueError, OverflowError):
                continue
            if sid not in show_ids:
                continue                       # not a candidate: drop the pick
        seen.add(cid)
        out.append({'comment_id': cid, 'show_id': sid,
                    'note': _clean(x.get('note'), 120) if sid else ''})
    return out or None


def _guest_text(v):
    return scrub(_cut(' '.join(str(v or '').split()), _GUEST_TEXT_MAX))


def _guest_classify_user(batch):
    lines = []
    for c in batch:
        q = ' '.join(str(c.get('field_label') or '').split())[:80]
        lines.append(f'{int(c["id"])}. ' + (f'({q}) ' if q else '') + f'"{_guest_text(c.get("text"))}"')
    return '\n'.join(lines)


def _guest_match_user(group):
    cands = []
    for c in group.get('candidates') or []:
        times = ', '.join(str(t) for t in (c.get('times') or []) if t)
        name = ' '.join(str(c.get('name') or '').split())[:120]
        cands.append(f'  {int(c["id"])}. "{name}"' + (f' ({c["venue"]})' if c.get('venue') else '')
                     + (f' at {times}' if times else ''))
    rows = []
    for c in group.get('comments') or []:
        named = ' '.join(str(c.get('show_raw') or '').split())[:120]
        t = ' '.join(str(c.get('show_time') or '').split())[:20]
        rows.append(f'  {int(c["id"])}. the guest answered for "{named}"'
                    + (f' at {t}' if t else '') + f' - "{_guest_text(c.get("text"))}"')
    return (f"Venue: {group.get('venue') or '-'} | Date: {group.get('date') or '-'}\n"
            'Shows that played:\n' + '\n'.join(cands) +
            '\nComments to place:\n' + '\n'.join(rows))


def enqueue_guest_review(db, requested_by=None, *, redo=False):
    """The id of the review job to watch: the queued / running one if there is
    one, else a new row. Serialized by an advisory lock, so two imports
    finishing together cannot queue two passes over the same comments. The
    CALLER commits, then calls kick()."""
    db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('ai_jobs:guest_review',))
    r = db.execute("SELECT id FROM ai_jobs WHERE kind=%s AND test_mode=%s "
                   "AND status IN ('queued', 'running') ORDER BY id DESC LIMIT 1",
                   (GUEST, _tm())).fetchone()
    if r:
        return r['id']
    return enqueue(db, GUEST, requested_by=requested_by, payload={'redo': 1 if redo else 0},
                   stage='Queued')


def _exec_guest_review(job, t0):
    """Classify every comment the AI has not read, then place what is still
    unmatched. Each batch is WRITTEN before the next call, so running out of
    budget - or an AI that goes away half way - leaves every verdict already
    made (the weekly rule: never fail a run and throw away its work)."""
    gcm = _guest_module()
    if gcm is None:
        _finish(job, 'error', error_code='module_off', stage='Failed',
                message='Guest comments are off.')
        return
    import guest_survey
    areas = set(guest_survey.CATEGORY_ORDER)
    redo = bool((json.loads(job['payload_json'] or '{}')).get('redo'))

    def left():
        return _GUEST_BUDGET_S - (time.monotonic() - t0)

    db = _d['get_db']()
    try:
        st = gcm.review_stats(db) or {}
    finally:
        db.close()
    to_read = int(st.get('pending_review') or 0) + (int(st.get('reviewed') or 0) if redo else 0)
    total = max(1, to_read + int(st.get('pending_match') or 0))
    classified = promoted = demoted = matched = calls = unfiled = discarded = 0
    done, partial, wrote, stop, fails = 0, 0, False, False, 0
    size = _GUEST_BATCH          # shrinks when a batch's answer is unusable (3.70.0)
    # 3.74.0 — every comment gets read. `answered` = written this run;
    # `asks` counts how often a comment was SENT without coming back with a
    # verdict (left out of the model's answer, or in a batch whose answer was
    # unusable). Such a comment is asked again in a later batch — singly once
    # it has been missed twice — until _GUEST_ASK_MAX; only then is it given
    # up (`given_up`) and left for the next run (guest_review_sweep).
    answered, given_up, asks = set(), set(), {}
    while not stop:
        if left() < _GUEST_CALL_MIN:
            partial = 1
            break
        _progress(job, stage='Reading guest comments', done=done, total=max(total, done))
        db = _d['get_db']()
        try:
            # Written rows leave the queue (ai_at set) except on a redo, which
            # hands back everything: ask for that many extra, plus the given-up
            # ones, and step over them below — or the phase would end early.
            rows = gcm.review_batch(db, _GUEST_BATCH + len(given_up) + (len(answered) if redo else 0),
                                    redo=redo, prompt_version=GUEST_PROMPT_VERSION)
        finally:
            db.close()
        # A comment this run has already answered for (or given up on) never
        # comes round again, whatever the queue hands back - a redo that keeps
        # returning the same oldest rows would otherwise loop for the whole
        # budget.
        cand = [c for c in (rows or []) if int(c['id']) not in answered
                and int(c['id']) not in given_up]
        if not cand:
            break
        # A comment missed twice is asked about on its own: whatever about
        # its neighbours confused the model, it is not there any more.
        if asks.get(int(cand[0]['id']), 0) >= 2:
            batch = cand[:1]
        else:
            batch = [c for c in cand if asks.get(int(c['id']), 0) < 2][:size] or cand[:1]
        ids = {int(c['id']) for c in batch}
        texts = {int(c['id']): str(c.get('text') or '') for c in batch}
        try:
            verdicts, c = _ask(
                job, [{'role': 'system', 'content': _GUEST_CLASSIFY_PROMPT},
                      {'role': 'user', 'content': _guest_classify_user(batch)}],
                lambda d: validate_guest_classify(d, ids, areas, texts), min(150.0, left()),
                step=f'Guest comments: reading {len(batch)}')
        except oc.OllamaUnavailable:
            # Nothing reached a model. Before anything was written that is a
            # failed run (as everywhere else); after, it is a partial one.
            if not wrote:
                raise
            partial, stop = 1, True
            break
        calls += c
        if not verdicts and size > _GUEST_BATCH_MIN and len(batch) > _GUEST_BATCH_MIN:
            # A long batch is the usual reason an answer is unusable (it ran
            # past its cap, or the model lost its place): ask again for the
            # same comments in smaller pieces before counting it as a miss.
            size = max(_GUEST_BATCH_MIN, size // 2)
            continue
        got = {int(v['id']) for v in (verdicts or [])}
        for i in ids - got:
            asks[i] = asks.get(i, 0) + 1
            if asks[i] >= _GUEST_ASK_MAX:
                given_up.add(i)
        if not verdicts:
            # Unusable even after _ask's own retry. Its comments are asked
            # again (above); four unusable answers in a row means the model is
            # not going to do this job today - stop, keeping everything already
            # written, and let the next run pick the rest up. A miss that is
            # asked again and answered later leaves nothing behind, so only
            # that stop (and given_up, below) makes the run partial.
            fails += 1
            if fails >= 4:
                partial = 1
                break
            continue
        fails = 0
        db = _d['get_db']()
        try:
            r = gcm.apply_classification(db, verdicts, used_model(job), GUEST_PROMPT_VERSION) or {}
            # 3.71.0: a comment the model judged NOT technical is deleted
            # (only its survey ids are kept, so next week's export skips it).
            # Same batch, so nothing non-technical outlives the run.
            discarded += int(gcm.discard_non_technical(db, ai_on=True) or 0)
            db.commit()
        finally:
            db.close()
        wrote = True
        answered |= got
        classified += int(r.get('written') or 0)
        promoted += int(r.get('promoted') or 0)
        demoted += int(r.get('demoted') or 0)
        done += len(got)
    if given_up:
        partial = 1
    if wrote:
        # Only TECHNICAL comments sit on a show (3.70.0): with the verdicts
        # just written, take the non-technical ones off and run the ordinary
        # matcher over newly technical ones before asking the model to place
        # anything.
        db = _d['get_db']()
        try:
            rf = gcm.refile(db) or {}
            db.commit()
        finally:
            db.close()
        unfiled = int(rf.get('unfiled') or 0)
        matched += int(rf.get('matched') or 0)
    if not stop and left() >= _GUEST_CALL_MIN:
        _progress(job, stage='Placing comments against shows', done=done, total=max(total, done))
        db = _d['get_db']()
        try:
            groups = gcm.match_queue(db, _GUEST_MATCH_MAX) or []
        finally:
            db.close()
        # ONE read: match_queue hands back every group it has (each capped at
        # _GUEST_MATCH_MAX comments). Re-reading it in a loop would return the
        # same comments, because one the model answered null for is still
        # unmatched - they wait for the next run instead.
        for g in groups:
            if left() < _GUEST_CALL_MIN:
                partial = 1
                break
            cands = {int(x['id']) for x in (g.get('candidates') or [])}
            cids = {int(x['id']) for x in (g.get('comments') or [])}
            if not cands or not cids:
                continue
            try:
                picks, c = _ask(
                    job, [{'role': 'system', 'content': _GUEST_MATCH_PROMPT},
                          {'role': 'user', 'content': _guest_match_user(g)}],
                    lambda d: validate_guest_match(d, cids, cands), min(120.0, left()),
                    step=f'Guest comments: placing {len(cids)}')
            except oc.OllamaUnavailable:
                if not wrote:
                    raise
                partial = 1
                break
            calls += c
            if picks:
                db = _d['get_db']()
                try:
                    matched += int(gcm.apply_matches(db, picks, used_model(job)) or 0)
                    db.commit()
                finally:
                    db.close()
                wrote = True
            done += len(cids)
            _progress(job, stage='Placing comments against shows', done=done, total=max(total, done))
    elif not stop and int(st.get('pending_match') or 0):
        partial = 1          # the budget ran out with comments still to place
    result = {'classified': classified, 'promoted': promoted, 'demoted': demoted,
              'matched': matched, 'unfiled': unfiled, 'discarded': discarded, 'batches': calls, 'partial': partial,
              # Where the calls ran and, when any left the AI node, why
              # (content-free codes) — the page says so (3.66.1).
              'via': dict(job.get('_via') or {}), 'fallback': dict(job.get('_fail_codes') or {}),
              'node_configured': bool(_node())}
    _finish(job, 'done', stage='Done', progress_done=done, partial=partial,
            result_json=json.dumps(result))
    _log().info(f"AI_GUEST_REVIEW job={job['id']} classified={classified} promoted={promoted} "
                f"demoted={demoted} matched={matched} unfiled={unfiled} discarded={discarded} calls={calls} partial={partial} "
                f"secs={int(time.monotonic() - t0)} model={used_model(job)} "
                f"node_calls={(job.get('_via') or {}).get('node', 0)} local_calls={(job.get('_via') or {}).get('local', 0)}")
    if job.get('requested_by'):
        db = _d['get_db']()
        try:
            gcm.notify_review_done(db, job['requested_by'], result)
            db.commit()
        except Exception as e:
            db.rollback()
            _log().warning(f"AI_GUEST_NOTIFY_FAILED job={job['id']} err={type(e).__name__}")
        finally:
            db.close()


# ── weekly: request side ──────────────────────────────────────────────────────

def _need_reports():
    if not enabled():
        abort(404)
    if not _d['can_view_reports']():
        abort(404)


def _parse_day(v):
    v = (v or '').strip()[:10] if isinstance(v, str) else ''
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValueError('Dates must be YYYY-MM-DD.')


def _access():
    acc = _d['get_accessible_shows'](session.get('user_id'))
    return None if acc is None else set(acc)


def _weekly_start_view():
    _need_reports()
    body = _d['json_obj']()
    try:
        end = _parse_day(body.get('end_date'))
        start = _parse_day(body.get('start_date'))
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    start, end = weekly_window(end, start)
    if end > date.today():
        return jsonify({'error': 'The end of the week cannot be after today.'}), 400
    if start > end or (end - start).days >= MAX_RANGE_DAYS:
        return jsonify({'error': f'Select a range of 1–{MAX_RANGE_DAYS} days.'}), 400
    force = bool(body.get('force'))
    wl = 1 if _d['can_report_labor']() else 0
    uid = session.get('user_id')
    db = _d['get_db']()
    try:
        ids, facts, digests, counts, h = build_inputs(db, start, end, wl, _access())
        if not ids:
            return jsonify({'error': 'No shows occurred in that range.'}), 400
        db.execute("SELECT pg_advisory_xact_lock(hashtext('ai_jobs:weekly'))")
        if not force:
            r = db.execute("SELECT id FROM ai_jobs WHERE kind=%s AND status='done' AND input_hash=%s "
                           "AND test_mode=%s AND with_labor=%s AND model=%s ORDER BY id DESC LIMIT 1",
                           (WEEKLY, h, _tm(), wl, model())).fetchone()
            if r:
                db.commit()
                return jsonify({'run_id': r['id'], 'reused': True})
        r = db.execute("SELECT id FROM ai_jobs WHERE kind=%s AND status IN ('queued', 'running') "
                       "AND period_start=%s AND period_end=%s AND with_labor=%s AND test_mode=%s "
                       "ORDER BY id DESC LIMIT 1", (WEEKLY, start, end, wl, _tm())).fetchone()
        if r:
            db.commit()
            return jsonify({'run_id': r['id'], 'existing': True}), 202
        mh = model_hash(start, end, facts, digests, counts)
        payload = {'start': start.isoformat(), 'end': end.isoformat(), 'facts': facts,
                   'digests': digests, 'counts': counts}
        src = None if force else _reusable_result(db, mh)
        if src:
            jid = enqueue(db, WEEKLY, requested_by=uid, period=(start, end), with_labor=wl,
                          input_hash=h, show_ids=ids, payload=payload, model_hash=mh)
            _complete_from(db, jid, src, payload, wl)
            db.commit()
            _log().info(f"AI_SUMMARY_REUSED job={jid} from={src['_id']} by={uid}")
            return jsonify({'run_id': jid, 'reused': True, 'derived': True})
        live = db.execute("SELECT COUNT(*) AS n FROM ai_jobs WHERE kind=%s AND test_mode=%s "
                          "AND status IN ('queued', 'running')", (WEEKLY, _tm())).fetchone()['n']
        if live >= MAX_LIVE_WEEKLY:
            db.rollback()
            return jsonify({'error': 'Summaries are in progress at this time. Try again in a short time.'}), 409
        if session.get('user_role') != 'admin' and db.execute(
                "SELECT 1 FROM ai_jobs WHERE kind=%s AND test_mode=%s AND requested_by=%s "
                "AND status IN ('queued', 'running') LIMIT 1", (WEEKLY, _tm(), uid)).fetchone():
            db.rollback()
            return jsonify({'error': 'The system makes a summary for you at this time. '
                                     'Wait until it is complete.'}), 409
        if not any_capable(db, 'infer'):
            db.rollback()
            return jsonify({'error': 'At this time, no server can connect to the AI service.'}), 503
        if force:
            payload['fresh'] = True
        jid = enqueue(db, WEEKLY, requested_by=uid, period=(start, end), with_labor=wl,
                      input_hash=h, show_ids=ids, payload=payload, model_hash=mh)
        db.commit()
    finally:
        db.close()
    _log().info(f'AI_SUMMARY_QUEUED job={jid} shows={len(ids)} by={uid}')
    kick()
    return jsonify({'run_id': jid}), 202


def _run_visible(r):
    if not r or r['kind'] != WEEKLY or r['test_mode'] != _tm():
        return False
    if r['with_labor'] and not _d['can_report_labor']():
        return False
    acc = _access()
    if acc is not None:
        try:
            ids = json.loads(r['show_ids'] or '[]')
        except ValueError:
            return False
        if any(i not in acc for i in ids):
            return False
    return True


_RUN_COLS = ('id, kind, status, test_mode, requested_by, period_start, period_end, with_labor, auto, '
             'stage, progress_done, progress_total, partial, message, show_ids, claimed_by, '
             'created_at::timestamptz AS created_at, finished_at::timestamptz AS finished_at')


def _run_out(r):
    is_admin = session.get('user_role') == 'admin'
    try:
        n = len(json.loads(r['show_ids'] or '[]'))
    except ValueError:
        n = 0
    out = {'id': r['id'], 'status': r['status'], 'stage': r['stage'] or '',
           'done': r['progress_done'] or 0, 'total': r['progress_total'] or 0,
           'partial': bool(r['partial']), 'message': r['message'] or '',
           'start': r['period_start'].isoformat() if r['period_start'] else '',
           'end': r['period_end'].isoformat() if r['period_end'] else '',
           'label': fmt_range(r['period_start'], r['period_end']),
           'with_labor': bool(r['with_labor']), 'auto': bool(r['auto']), 'shows': n,
           'pdf': pdf_url(r) if r['status'] == 'done' else '',
           'mine': r['requested_by'] == session.get('user_id'),
           'created_at': _d['ts_out'](r['created_at']), 'finished_at': _d['ts_out'](r['finished_at'])}
    if is_admin:
        out['claimed_by'] = r['claimed_by'] or ''
    return out


def _weekly_runs_view():
    _need_reports()
    db = _d['get_db']()
    try:
        rows = db.execute(f"SELECT {_RUN_COLS} FROM ai_jobs WHERE kind=%s AND test_mode=%s "
                          "AND (with_labor=0 OR %s)" + _RUN_LIVE_SQL + " ORDER BY id DESC LIMIT 60",
                          (WEEKLY, _tm(), bool(_d['can_report_labor']()))).fetchall()
    finally:
        db.close()
    out = [_run_out(r) for r in rows if _run_visible(r)][:20]
    return jsonify({'runs': out, 'default_end': weekly_window()[1].isoformat()})


def _load_run(run_id, cols=_RUN_COLS):
    db = _d['get_db']()
    try:
        r = db.execute(f'SELECT {cols} FROM ai_jobs WHERE id=%s' + _RUN_LIVE_SQL, (run_id,)).fetchone()
    finally:
        db.close()
    if not _run_visible(r):
        abort(404)
    return r


def _weekly_run_view(run_id):
    _need_reports()
    return jsonify(_run_out(_load_run(run_id)))


def _weekly_cancel_view(run_id):
    _need_reports()
    r = _load_run(run_id)
    uid = session.get('user_id')
    if not (r['requested_by'] == uid or session.get('user_role') == 'admin'):
        abort(404)
    db = _d['get_db']()
    try:
        db.execute("UPDATE ai_jobs SET cancel_requested=1 WHERE id=%s AND status IN ('queued','running')",
                   (run_id,))
        db.execute("UPDATE ai_jobs SET status='cancelled', stage='Cancelled', finished_at=NOW(), "
                   "payload_json=NULL WHERE id=%s AND status='queued'", (run_id,))
        db.commit()
    finally:
        db.close()
    _log().info(f'AI_SUMMARY_CANCEL job={run_id} by={uid}')
    return jsonify({'success': True})


def pdf_filename(start, end, with_labor=False, run_id=None):
    """A descriptive download name (3.59.0), e.g.
    Weekly-Post-Show-Summary_2026-11-06_to_2026-11-12_with-labor.pdf.
    ASCII only (it goes into a URL and a Content-Disposition header)."""
    as_date = _d['as_date']
    a, b = as_date(start), as_date(end)
    if a and b:
        span = a.isoformat() if a == b else f'{a.isoformat()}_to_{b.isoformat()}'
    else:
        span = f'run-{int(run_id or 0)}'
    return f"Weekly-Post-Show-Summary_{span}{'_with-labor' if with_labor else ''}.pdf"


def pdf_url(r):
    """/reports/weekly-summary/<id>/<descriptive name>.pdf — the browser's
    PDF viewer saves under the URL's last segment, so the name lives there
    too. The name part is cosmetic; the id decides (the old <id>.pdf URL
    still works)."""
    return (f"/reports/weekly-summary/{int(r['id'])}/"
            f"{pdf_filename(r['period_start'], r['period_end'], r['with_labor'], r['id'])}")


def _weekly_pdf_view(run_id, slug=None):
    _need_reports()
    r = _load_run(run_id, _RUN_COLS + ', result_json')
    if r['status'] != 'done' or not r['result_json']:
        abort(404)
    pdf = build_pdf(json.loads(r['result_json']), show_assets=_d['can_report_assets']())
    _log().info(f"AI_SUMMARY_PDF job={run_id} by={session.get('user_id')}")
    fname = pdf_filename(r['period_start'], r['period_end'], r['with_labor'], run_id)
    return Response(pdf, mimetype='application/pdf',
                    headers={'Content-Disposition': f'inline; filename="{fname}"',
                             'Cache-Control': 'private, no-store'})


# ── PDF ───────────────────────────────────────────────────────────────────────

_STOP_WORDS = frozenset('a an and are as at be but by for from had has have in into is it its of on or '
                        'that the their there this to too was were with'.split())
# One of these in only one of two items makes them different.
_TURN_WORDS = frozenset('not no never without left right loadin loadout out off up down loud quiet high low early late '
                        'before after first second open closed front back upstage downstage hot cold more less '
                        'good bad'.split())


def _same_point(a, b):
    """True when two of the model's items say the same thing in nearly the
    same words. A different number, side or direction = not the same."""
    a, b = [{w for w in re.sub(r'\bload (in|out)\b', r'load\1', _key(x)).split()
             if w not in _STOP_WORDS} for x in (a, b)]
    if any(w in _TURN_WORDS or any(c.isdigit() for c in w) for w in a ^ b):
        return False
    return bool(a) and len(a & b) >= 0.8 * len(a | b)


def _said_once(*lists):
    """The weekly lists without repeats (3.108.0): an item that says what an
    earlier list already said about the same shows is left out. Older stored
    runs get this too."""
    seen, out = [], []
    for lst in lists:
        keep = []
        for it in lst:
            ids = set(it.get('show_ids') or [])
            if any(ids <= i and _same_point(it.get('text'), t) for t, i in seen):
                continue
            seen.append((it.get('text'), ids))
            keep.append(it)
        out.append(keep)
    return out


def _short_dates(text, end):
    """A row's date range without the report's own year (3.86.0: the header
    already gives the week, and ", 2026" made the Dates column wrap to three
    lines). Another year stays, so a run into January still says so."""
    d = _d['as_date'](end) if end else None
    if not text or not d:
        return text or ''
    return re.sub(r',\s*%d(?!\d)' % d.year, '', str(text))


def _pdf_context(res, show_assets=False):
    as_date = _d['as_date']
    facts, shows, week = res.get('facts') or {}, res.get('shows') or {}, res.get('week') or {}
    order = [str(i) for i in res.get('order') or []]
    if week.get('ai') == 0:             # also runs stored before 3.108.0
        week = _fallback_week(order, shows, res.get('counts') or {})
    wl = bool(res.get('with_labor'))
    def mark(f):
        return ' (Internal)' if f.get('internal') else ''
    names = {int(k): (f.get('name') or f'Show #{k}') + mark(f) for k, f in facts.items()}

    def label(ids):
        return ', '.join(names.get(i, f'#{i}') for i in ids or [])

    def items(key, untag=True):
        """A week list with each item's show names (and tag-free text)."""
        return [dict(i, **({'text': _untag(i.get('text'))} if untag else {}),
                     shows=label(i.get('show_ids'))) for i in week.get(key) or []]
    # An action is no repeat of its problem: two separate pairs.
    issues, patterns = _said_once(items('issues'), items('patterns'))
    recs, follow_ups = _said_once(items('recommendations'), items('follow_ups', untag=False))
    rows = []
    # The header counts the issues that the report lists (3.108.0).
    sev = {'high': 0, 'medium': 0, 'low': 0}
    for it in issues:
        sev[it.get('severity') if it.get('severity') in sev else 'low'] += 1
    labor_total, labor_hours = 0.0, 0.0
    # Rental $ only where the stored facts carry it (runs from 3.58.0 on).
    show_assets = bool(show_assets) and any('assets_in' in (facts.get(k) or {}) for k in order)
    gear_total, ext_total, billed_total = 0.0, 0.0, 0.0
    gear_total_full, ext_total_full, billed_total_full = 0.0, 0.0, 0.0
    labor_total_full, labor_hours_full = 0.0, 0.0
    savings_total, savings_total_full = 0.0, 0.0
    # Week-share facts exist (runs from 3.91.0 on).
    has_wk = any('assets_in_wk' in (facts.get(k) or {}) or 'labor_total_wk' in (facts.get(k) or {})
                 for k in order)
    sd, ed = as_date(res.get('start')), as_date(res.get('end'))

    def runs_past(f):
        """True when the show's run (facts 'span', 3.90.0) starts before or
        ends after the report's week. Older stored runs without a span:
        build_pdf fills it in from the shows table."""
        sp = f.get('span')
        if not (isinstance(sp, (list, tuple)) and len(sp) == 2 and sd and ed):
            return False
        a, b = as_date(sp[0]), as_date(sp[1])
        return bool(a and b and (a < sd or b > ed))

    def money(v):
        return f'${v:,.2f}'

    def guest_cell(f):
        """'3 (1 neg)' — '' for a show with no guest comments, and for every
        run made before 3.62.0 (the facts simply lack the keys). No "tech"
        count since 3.86.0: only technical comments are kept (3.71.0), so it
        always equalled the total."""
        n = int(f.get('guest_comments') or 0)
        if not n:
            return ''
        neg = int(f.get('guest_negative') or 0)
        return f'{n} ({neg} neg)' if neg else str(n)
    def sound_cell(f):
        """{'leq', 'unit', 'max'} for the Sound column (3.74.0) — None for a
        show with no capture. Runs before 3.74.0 stored no unit or max."""
        v = f.get('peak_leq')
        if not isinstance(v, (int, float)):
            return None
        unit = f.get('peak_leq_unit') or 'dB'
        mx = f.get('peak_max')
        return {'leq': f'{float(v):.1f}', 'unit': unit,
                'max': (f"{float(mx):.1f} {f.get('peak_max_unit') or unit}"
                        if isinstance(mx, (int, float)) else ''), 'v': float(v)}
    for sid in order:
        f, s = facts.get(sid) or {}, shows.get(sid) or {}
        # 3.91.0: lead with what was billed INSIDE the week (`*_wk` facts —
        # gear by rental day, labor by work date, external rentals in a
        # run's first period) and keep the whole-run figure beside it. Runs
        # stored before 3.91.0 have no week facts: whole-run figures only.
        lab_full = float(f['labor_total']) if (wl and f.get('labor_total') is not None) else None
        lab = lab_full
        hrs_full = float(f.get('labor_hours') or 0)
        hrs = hrs_full
        if has_wk and lab_full is not None and f.get('labor_total_wk') is not None:
            lab, hrs = float(f['labor_total_wk']), float(f.get('labor_hours_wk') or 0)
        if wl and f.get('settled') and lab is not None:
            labor_total += lab
            labor_hours += hrs
            labor_total_full += lab_full
            labor_hours_full += hrs_full
        gin_full, gext_full = float(f.get('assets_in') or 0), float(f.get('assets_ext') or 0)
        gin, gext = gin_full, gext_full
        if has_wk and 'assets_in_wk' in f:
            gin, gext = float(f.get('assets_in_wk') or 0), float(f.get('assets_ext_wk') or 0)
        # In-house gear on an internal arts group's show is a saving (3.99.0):
        # it leaves every billed figure and prints on its own.
        internal = bool(f.get('internal'))
        sav, sav_full = (gin, gin_full) if internal and show_assets else (0.0, 0.0)
        if internal:
            gin = gin_full = 0.0
        savings_total += sav
        savings_total_full += sav_full
        billed = (gin + gext if show_assets else 0.0) + (lab or 0.0)
        billed_full = (gin_full + gext_full if show_assets else 0.0) + (lab_full or 0.0)
        if show_assets:
            gear_total += gin
            ext_total += gext
            gear_total_full += gin_full
            ext_total_full += gext_full
        billed_total += billed
        billed_total_full += billed_full
        # 3.86.0: only the parts that carry money; "Labor not settled" stays
        # (it is what the reader needs to know about a $0 line).
        parts, unsettled_part = [], False
        if show_assets and gin:
            parts.append(f'Gear {money(gin)}')
        if show_assets and gext:
            parts.append(f'External {money(gext)}')
        if wl:
            if lab:
                parts.append(f'Labor {money(lab)}')
            elif lab is None and not f.get('settled'):
                unsettled_part = True
        rows.append({'billed': money(billed), 'billed_parts': parts, 'labor_unsettled': unsettled_part,
                     'runs_past': runs_past(f), 'internal': internal,
                     'savings': money(sav) if round(sav_full, 2) or round(sav, 2) else '',
                     'savings_full': (money(sav_full) if has_wk
                                      and round(sav_full, 2) != round(sav, 2) else ''),
                     # The whole run's billing, printed small under the
                     # week's figure when the two differ (3.91.0).
                     'billed_full': (money(billed_full)
                                     if has_wk and round(billed_full, 2) != round(billed, 2) else ''),
                     'name': f.get('name', ''), 'venue': f.get('venue', ''),
                     'dates': _short_dates(f.get('dates', ''), res.get('end')),
                     'perfs': len(f.get('perfs') or []), 'pm': f.get('pm', ''),
                     'settled': f.get('settled'),
                     'labor': (f"${float(f['labor_total']):,.2f}" if f.get('labor_total') is not None
                               else ('Not settled' if not f.get('settled') else '—')),
                     # Runs before 3.84.0 stored no comment text: with no
                     # notes either, their AI line is all there is to print.
                     'old_line': (s.get('one_liner', '') if 'guest_notes' not in f and not f.get('pm_notes')
                                  and (s.get('ai') or s.get('ai_failed')) else ''),
                     'staff_only': (int(f.get('comments') or 0) if 'guest_notes' in f
                                    and not f.get('pm_notes') and not f['guest_notes'] else 0),
                     'pm_notes': [x for x in (f.get('pm_notes') or [])
                                  if isinstance(x, (list, tuple)) and len(x) == 2 and x[1]],
                     # Guest comments in full (3.84.0; older runs have none).
                     'guest_notes': [{'label': str(x[0] or ''), 'neg': x[1] == 'negative',
                                      'text': str(x[2]), 'n': int(x[3]) if len(x) > 3 else 1}
                                     for x in (f.get('guest_notes') or [])
                                     if isinstance(x, (list, tuple)) and len(x) in (3, 4) and x[2]],
                     'guest_notes_more': int(f.get('guest_notes_more') or 0),
                     'peak_leq': f.get('peak_leq'),
                     'sound': sound_cell(f),
                     'guest': guest_cell(f)})
    counts = res.get('counts') or {}
    past_billed = [r for r in rows if r['runs_past'] and (r['billed'] != money(0) or r['billed_full'] or r['savings'])]

    def full(week_v, full_v, fmt=money):
        """The whole-run figure for a tile, '' when it equals the week's."""
        return fmt(full_v) if has_wk and round(full_v, 2) != round(week_v, 2) else ''
    return {
        'title': 'Post-Show Executive Summary', 'period': fmt_range(sd, ed),
        'generated': res.get('generated_at', '').replace('T', ' '), 'model': res.get('model', ''),
        'ran_on': res.get('ran_on', ''),
        'week': week, 'rows': rows, 'with_labor': wl, 'sev': sev, 'counts': counts,
        'labor_total': f'${labor_total:,.2f}', 'labor_hours': f'{labor_hours:,.1f}',
        'show_assets': show_assets, 'show_money': show_assets or wl,
        'gear_total': money(gear_total), 'ext_total': money(ext_total), 'billed_total': money(billed_total),
        'has_wk': has_wk,
        'gear_total_full': full(gear_total, gear_total_full),
        'ext_total_full': full(ext_total, ext_total_full),
        'show_savings': any(r['savings'] for r in rows),
        'savings_total': money(savings_total),
        'savings_total_full': full(savings_total, savings_total_full),
        'billed_total_full': full(billed_total, billed_total_full),
        'labor_total_full': full(labor_total, labor_total_full),
        'labor_hours_full': full(labor_hours, labor_hours_full, lambda v: f'{v:,.1f}'),
        # 3.90.0: billed shows whose run reaches outside the week — their
        # whole-run figures are in the totals above (the Billing note).
        'runs_past_billed': len(past_billed),
        'unsettled': [r['name'] for r in rows if not r['settled']],
        'unsettled_groups': _unsettled_groups(rows),
        'issues': issues,
        'patterns': patterns,
        'recommendations': recs,
        # Guest counts (3.62.0): a result from an older run has none.
        'guest_total': counts.get('guest_comments') or 0,
        'guest_technical': counts.get('guest_technical') or 0,
        'guest_negative': counts.get('guest_negative') or 0,
        'with_guest': counts.get('with_guest') or 0,
        'show_guest': any(r['guest'] for r in rows),
        # Sound levels (3.74.0): their own column (the loudest-show tile
        # was dropped in 3.74.2 — per show only).
        'show_sound': any(r['sound'] for r in rows),
        'show_src_legend': bool(counts.get('guest_comments')) and any(
            (i.get('source') in ('guest', 'both'))
            for k in ('highlights', 'issues', 'patterns', 'recommendations') for i in week.get(k) or []),
        'sound_lines': [f"{r['name']}{mark(r)}: {r['sound']['leq']} {r['sound']['unit']} Leq"
                        + (f" (max {r['sound']['max']})" if r['sound']['max'] else '')
                        for r in rows if r['sound']],
        # Notes coverage: runs before 3.59.0 have no count — work it out.
        'with_notes': counts.get('with_notes', sum(
            1 for k in order if (shows.get(k) or {}).get('ai') or (shows.get(k) or {}).get('ai_failed'))),
        'highlights': items('highlights'),
        'follow_ups': follow_ups,
        'partial': bool(res.get('partial')),
        'venues': sorted({r['venue'] for r in rows if r['venue']}),
    }


def _unsettled_groups(rows):
    """Shows whose labor is not settled, by venue (3.86.0): [{'venue', 'n',
    'names', 'more'}], largest first. A venue is grouped by the part before
    ' - ' ('Front Yard - FYHF Chalet' and 'Front Yard' are one line); at most
    three names are printed per line, the rest counted."""
    groups = {}
    for r in rows:
        if r['settled']:
            continue
        v = (r['venue'] or '').split(' - ')[0].strip() or 'No venue'
        groups.setdefault(v, []).append(r['name'] + (' (Internal)' if r.get('internal') else ''))
    out = [{'venue': v, 'n': len(ns), 'names': ns if len(ns) <= 4 else ns[:3],
            'more': 0 if len(ns) <= 4 else len(ns) - 3} for v, ns in groups.items()]
    out.sort(key=lambda g: (-g['n'], g['venue'].lower()))
    return out


_SRC_LABEL = {'pm': 'PM', 'guest': 'Guest', 'both': 'PM + Guest'}


def _src_tag(item, lead=False):
    """' · PM' / 'PM · ' for the e-mail's plain lists (3.74.0); '' for an
    item from a run made before sources existed."""
    lbl = _SRC_LABEL.get(item.get('source') or '')
    if not lbl:
        return ''
    return f'{lbl} · ' if lead else f' · {lbl}'


def _fill_internal(db, res):
    """Mark the shows of an internal arts group (3.99.0): facts 'internal',
    read LIVE each time a PDF is made, like every other report — never stored
    in the run, never given to the model (so no stored summary is stale).
    Their in-house gear prints as savings, not in the billed figures."""
    facts = res.get('facts') or {}
    ids = [int(k) for k, f in facts.items() if isinstance(f, dict) and str(k).isdecimal()]
    if not ids or 'internal_show_ids' not in _d:
        return
    internal = _d['internal_show_ids'](db, ids)
    for k, f in facts.items():
        if isinstance(f, dict) and str(k).isdecimal():
            f['internal'] = int(k) in internal


def _fill_spans(db, res):
    """Runs stored before 3.90.0 carry no facts 'span': read each show's run
    (load-in / load-out / show date / performances) from the shows table so
    their PDF can still mark shows that run past the week. Read-only; the
    stored result is not changed. A show that no longer exists is skipped."""
    facts = res.get('facts') or {}
    need = [int(k) for k, f in facts.items()
            if isinstance(f, dict) and 'span' not in f and str(k).isdecimal()]
    if not need:
        return
    for r in db.execute("""
        SELECT s.id,
               LEAST(s.show_date, s.load_in_date, s.load_out_date, MIN(p.perf_date)) AS a,
               GREATEST(s.show_date, s.load_in_date, s.load_out_date, MAX(p.perf_date)) AS b
          FROM shows s LEFT JOIN show_performances p ON p.show_id = s.id
         WHERE s.id = ANY(%s) GROUP BY s.id""", (need,)).fetchall():
        a, b = _d['as_date'](r['a']), _d['as_date'](r['b'])
        f = facts.get(str(r['id'])) or facts.get(r['id'])
        if isinstance(f, dict) and a and b:
            f['span'] = [min(a, b).isoformat(), max(a, b).isoformat()]


def build_pdf(res, show_assets=False):
    """Letter PDF from a stored result (no model call, nothing written).
    Condensed only when that gets it onto one page, or gets all the AI text
    (down to #top-end) onto the first; else the normal size on as many pages
    as it needs — never drops anything. show_assets: print rental $
    (the viewer may see asset $; for the weekly e-mail, the recipient may)."""
    from weasyprint import HTML
    db = _d['get_db']()
    try:
        _fill_spans(db, res)
        _fill_internal(db, res)
        ctx = _pdf_context(res, show_assets)
        venue = ctx['venues'][0] if len(ctx['venues']) == 1 else ''
        ctx['logo'] = _d['get_logo_for_venue'](db, venue)
        ctx['vc'] = _d['get_venue_pdf_colors'](db, venue) if venue else None
    finally:
        db.close()
    fc = _d['wp_font_config']()
    first = best = None
    for level in range(3):
        html = render_template('pdf/weekly_summary_pdf.html', cz=level, **ctx)
        doc = HTML(string=html, base_url=_d['app'].root_path).render(font_config=fc)
        if len(doc.pages) <= 1:
            return doc.write_pdf()
        first = first or doc
        if best is None and 'top-end' in doc.pages[0].anchors:
            best = doc
        if best and len(doc.pages) > 2:          # no condense step can save two pages
            break
    return (best or first).write_pdf()


# ══ weekly e-mail (leader-gated) ══════════════════════════════════════════════

def email_settings():
    try:
        rec = json.loads(_setting('weekly_summary_email_recipients', '[]') or '[]')
        rec = [int(x) for x in rec if str(x).isdecimal()][:_REC_MAX]
    except (ValueError, TypeError):
        rec = []
    try:
        grp = json.loads(_setting('weekly_summary_email_groups', '[]') or '[]')
        grp = [g for g in _group_keys() if isinstance(grp, list) and g in grp]
    except (ValueError, TypeError):
        grp = []

    def _int(k, d, lo, hi):
        try:
            v = int(_setting(k, str(d)))
        except (TypeError, ValueError):
            v = d
        return v if lo <= v <= hi else d
    return {'enabled': _setting('weekly_summary_email_enabled', '0') == '1',
            'day': _int('weekly_summary_email_day', 0, 0, 6),
            'hour': _int('weekly_summary_email_hour', 7, 0, 23), 'recipients': rec,
            # 3.98.0: whole member groups (admin / staff / user / viewer) —
            # read at SEND time, so people added to a group later get it.
            'groups': grp,
            # 3.85.0: hold the week until that week's guest survey export has
            # been imported (and the AI has finished reading it), at most
            # wait_hours past the send time - then it goes anyway.
            'wait_guest': _setting('weekly_summary_email_wait_guest', '0') == '1',
            'wait_hours': _int('weekly_summary_email_wait_hours', WAIT_HOURS_DEFAULT,
                               1, WAIT_HOURS_MAX)}


_REC_MAX = 1000             # individually picked recipients kept


def _group_keys():
    return [k for k, _ in (_d.get('audience_groups') or ())]


WAIT_HOURS_DEFAULT = 36     # Monday 07:00 send -> Tuesday 19:00 at the latest
WAIT_HOURS_MAX = 120


def _guest_ready(db, end):
    """Is the week ending `end` ready to summarise, guest-comment-wise
    (3.85.0)? Yes when the Guest Comments module is off (nothing to wait
    for); otherwise only once a survey export was imported AFTER the week
    ended (the weekly pull covers the last 9 days, so an import on or after
    the day after `end` holds that week) and no guest review job is still
    queued / running (so the AI's technical / non-technical reading and its
    show placement are in before the week is read). Both on the DB clock."""
    if _guest_module() is None:
        return True
    imp = db.execute('SELECT EXISTS (SELECT 1 FROM guest_survey_imports '
                     'WHERE imported_at >= %s) AS x', (end + timedelta(days=1),)).fetchone()['x']
    if not imp:
        return False
    live = db.execute("SELECT EXISTS (SELECT 1 FROM ai_jobs WHERE kind=%s AND test_mode=%s "
                      "AND status IN ('queued', 'running')) AS x", (GUEST, _tm())).fetchone()['x']
    return not live


def _recipient_rows(db, ids, groups=()):
    """Who the weekly e-mail goes to (3.98.0): every reachable account
    (not locked, approved, e-mail confirmed — app.py _audience_people)
    picked by name OR in a picked member group, with a usable address;
    one row per address."""
    ids, groups = set(ids or ()), set(groups or ())
    if not ids and not groups:
        return []
    seen, out = set(), []
    for p in _d['audience_people'](db):
        if not p['email'] or (p['id'] not in ids and p['group'] not in groups):
            continue
        if p['email'].lower() in seen:
            continue
        seen.add(p['email'].lower())
        out.append({'id': p['id'], 'email': p['email']})
    acc = _money_access(db, [r['id'] for r in out])
    for r in out:
        r['labor'], r['assets'] = acc.get(r['id'], (False, False))
    return out


_LABOR_FACT_KEYS = ('labor_total', 'labor_hours', 'labor_total_wk', 'labor_hours_wk')


def _money_access(db, user_ids):
    """{user_id: (labor, assets)} — what each e-mail recipient may see in
    the PDF (3.98.2). The same rules as app.py _can_report_labor
    (_can_schedule_labor: admin / staff role or the per-user scheduler
    flag) and _can_report_assets (admin / staff — content admin — or the
    asset-manager flag), read from the users row because no session exists
    at send time. Unknown ids: no money."""
    if not user_ids:
        return {}
    out = {}
    for r in db.execute('SELECT id, role, COALESCE(is_scheduler, 0) AS sch, '
                        'COALESCE(is_asset_manager, 0) AS am FROM users WHERE id = ANY(%s)',
                        (list(user_ids),)).fetchall():
        staff = r['role'] in ('admin', 'staff')
        out[r['id']] = (staff or bool(r['sch']), staff or bool(r['am']))
    return out


def _money_view(res, labor):
    """A copy of a stored result for a reader WITHOUT labor access: the
    labor $ / hours facts are removed, not only hidden (3.98.2)."""
    if labor or not res.get('with_labor'):
        return res
    facts = {k: {fk: fv for fk, fv in (f or {}).items() if fk not in _LABOR_FACT_KEYS}
             for k, f in (res.get('facts') or {}).items()}
    return dict(res, with_labor=False, facts=facts)


def weekly_email_tick(now=None):
    """Scheduler job (every 15 min). Leader-gated: enqueues the week's
    summary once, at/after the configured day + hour (within 24 h), and
    mails it once a capable worker has generated it. With "Wait for guest
    comments" on (3.85.0) the week's ledger row sits 'waiting' until
    _guest_ready() (an import after the week ended, no live guest review) or
    the send time + wait_hours, whichever comes first."""
    if not _d['am_i_leader']():
        return
    try:
        _weekly_email_work(now or datetime.now())
    except db_adapter.DatabaseUnavailable:
        _log().error('AI_WEEKLY_EMAIL_SKIPPED reason=database_unavailable')


def _weekly_email_work(now):
    cfg = email_settings()
    if not enabled() or not cfg['enabled']:
        return
    back = (now.weekday() - cfg['day']) % 7
    slot = datetime.combine(now.date() - timedelta(days=back), dtime(cfg['hour']))
    if slot > now:
        slot -= timedelta(days=7)
    wait = timedelta(hours=cfg['wait_hours']) if cfg['wait_guest'] else timedelta(0)
    db = _d['get_db']()
    try:
        # The claim window: 24 h from the send time, plus the guest hold.
        if now - slot < timedelta(hours=24) + wait:
            end = slot.date() - timedelta(days=1)
            start = end - timedelta(days=6)
            # 3.85.0: the week's row is created 'waiting' and CLAIMED by the
            # conditional UPDATE below (one claimer, as the INSERT was).
            db.execute("INSERT INTO ai_weekly_email_log (period_end, period_start, status) "
                       "VALUES (%s, %s, 'waiting') ON CONFLICT (period_end) DO NOTHING", (end, start))
            note = ''
            go = True
            if wait:
                go = _guest_ready(db, end)
                if not go and now >= slot + wait:
                    go, note = True, ('Sent without the guest comments of that week. '
                                      'No comments were imported before the deadline.')
                elif not go:         # shown under the settings; written once
                    wm = _wait_msg(slot + wait)
                    db.execute("UPDATE ai_weekly_email_log SET message=%s WHERE period_end=%s "
                               "AND status='waiting' AND message IS DISTINCT FROM %s", (wm, end, wm))
            got = db.execute("UPDATE ai_weekly_email_log SET status='preparing', message=%s "
                             "WHERE period_end=%s AND status='waiting' RETURNING period_end",
                             (note, end)).fetchone() if go else None
            if got:
                if note:
                    _log().info(f'AI_WEEKLY_EMAIL_NO_GUEST end={end.isoformat()}')
                # 3.98.2: with labor, as a manual run by a labor viewer is —
                # _send_weekly gives each recipient only the $ their own
                # access allows (_money_access / _money_view).
                ids, facts, digests, counts, h = build_inputs(db, start, end, 1, None)
                if ids == []:
                    db.execute("UPDATE ai_weekly_email_log SET status='skipped', "
                               "message='No shows that week.' WHERE period_end=%s", (end,))
                elif ids:
                    mh = model_hash(start, end, facts, digests, counts)
                    payload = {'start': start.isoformat(), 'end': end.isoformat(),
                               'facts': facts, 'digests': digests, 'counts': counts}
                    jid = enqueue(db, WEEKLY, requested_by=None, period=(start, end), with_labor=1,
                                  auto=1, input_hash=h, show_ids=ids, payload=payload,
                                  model_hash=mh)
                    src = _reusable_result(db, mh)
                    if src:          # someone already generated this week: no model work
                        _complete_from(db, jid, src, payload, 1)
                    db.execute("UPDATE ai_weekly_email_log SET status='queued', job_id=%s "
                               "WHERE period_end=%s", (jid, end))
                    _log().info(f'AI_WEEKLY_EMAIL_QUEUED job={jid} shows={len(ids)} '
                                f"reused={src['_id'] if src else 0}")
            db.commit()
        failed = db.execute(
            "UPDATE ai_weekly_email_log l SET status='failed', message='The summary could not be generated.' "
            "FROM ai_jobs j WHERE l.job_id = j.id AND l.status='queued' "
            "AND j.status IN ('error', 'cancelled', 'interrupted') RETURNING l.job_id").fetchall()
        due = db.execute(
            "UPDATE ai_weekly_email_log l SET status='sending' FROM ai_jobs j "
            "WHERE l.job_id = j.id AND l.status='queued' AND j.status='done' "
            "RETURNING l.period_end, l.job_id").fetchall()
        db.commit()
    finally:
        db.close()
    for r in failed:
        _log().error(f"AI_WEEKLY_EMAIL_FAILED job={r['job_id']} reason=generation")
    if due:
        kick()
    for r in due:
        _send_weekly(r['period_end'], r['job_id'])


def _wait_msg(deadline):
    return ('The email waits for the guest comments of that week (import + AI review). The system sends it without them at '
            + deadline.strftime('%Y-%m-%d %H:%M') + '.')


def _send_weekly(period_end, job_id):
    status, msg, n = 'failed', '', 0
    try:
        db = _d['get_db']()
        try:
            row = db.execute('SELECT result_json FROM ai_jobs WHERE id=%s', (job_id,)).fetchone()
            es = email_settings()
            rec = _recipient_rows(db, es['recipients'], es['groups'])
        finally:
            db.close()
        emails = sorted({r['email'] for r in rec})
        if not row or not row['result_json']:
            msg = 'Summary missing.'
        elif not emails:
            es_ = email_settings()
            msg = ('No recipients selected.' if not es_['recipients'] and not es_['groups']
                   else 'No recipient has an e-mail address.')
        else:
            res = json.loads(row['result_json'])
            # 3.98.2: one send for each (labor, assets) access level, so a
            # recipient gets the money that Reports would show them.
            levels = {}
            for r in rec:
                levels.setdefault((bool(r.get('labor')), bool(r.get('assets'))), set()).add(r['email'])
            with _d['app'].app_context():
                db = _d['get_db']()
                try:
                    _fill_internal(db, res)
                finally:
                    db.close()
                ctx = _pdf_context(res)
                wk = res.get('week') or {}
                blocks = []
                if wk.get('summary'):
                    blocks.append({'text': wk['summary']})
                if ctx['highlights']:
                    blocks.append({'heading': 'High praise', 'items': [
                        _src_tag(i, lead=True) + i['text'] + (f" ({i['shows']})" if i['shows'] else '')
                        for i in ctx['highlights']]})
                if ctx['issues']:
                    blocks.append({'heading': 'Issues', 'items': [
                        f"{i['severity'].upper()}{_src_tag(i)}: {i['text']}"
                        + (f" ({i['shows']})" if i['shows'] else '')
                        for i in ctx['issues']]})
                if ctx['patterns']:
                    blocks.append({'heading': 'Patterns',
                                   'items': [_src_tag(i, lead=True) + i['text'] for i in ctx['patterns']]})
                if ctx['recommendations']:
                    blocks.append({'heading': 'Recommendations',
                                   'items': [_src_tag(i, lead=True) + i['text']
                                             for i in ctx['recommendations']]})
                if ctx['sound_lines']:
                    blocks.append({'heading': 'Sound levels', 'items': ctx['sound_lines']})
                if ctx['follow_ups']:
                    blocks.append({'heading': 'Follow-ups', 'items': [i['text'] for i in ctx['follow_ups']]})
                text, html = _d['mail'](
                    'Weekly post-show summary', eyebrow='Reports', intro=wk.get('headline', ''),
                    facts=[('Week', ctx['period']), ('Shows', str(ctx['counts'].get('shows', 0))),
                           ('Performances', str(ctx['counts'].get('performances', 0)))],
                    blocks=blocks, button=('Open Reports', _d['mail_url']('/reports?tab=weekly')),
                    note='AI-assisted draft. Verify against each show’s Post-Show tab. '
                         'The Reports link needs Reports access.')
                ok, sent = True, 0
                for (lab, ast), group in sorted(levels.items()):
                    view = _money_view(res, lab)
                    pdf = build_pdf(view, show_assets=ast)
                    g_ok, _smsg = _d['send_email'](
                        f"Weekly post-show summary · {ctx['period']}", sorted(group), text, html,
                        attachments=[{'filename': pdf_filename(res.get('start'), period_end, lab),
                                      'data': pdf, 'mimetype': 'application/pdf'}],
                        error_context={'purpose': 'weekly_summary', 'triggered_by': 'schedule'})
                    if g_ok:
                        sent += len(group)
                    ok = ok and g_ok
            n = sent
            status = 'sent' if ok else 'failed'
            msg = '' if ok else 'The send was not successful (refer to Email Send Errors).'
    except Exception as e:
        msg = 'Sending failed.'
        _log().error(f'AI_WEEKLY_EMAIL_FAILED job={job_id} err={type(e).__name__}')
    db = _d['get_db']()
    try:
        # A successful send keeps the claim's note ("sent without guest
        # comments"); a failure replaces it with the reason.
        db.execute("UPDATE ai_weekly_email_log SET status=%s, "
                   "message=CASE WHEN %s='sent' THEN COALESCE(NULLIF(%s, ''), message) ELSE %s END, "
                   "recipients=%s, "
                   "sent_at=CASE WHEN %s='sent' THEN NOW() ELSE sent_at END WHERE period_end=%s",
                   (status, status, msg, msg, n, status, period_end))
        db.commit()
    finally:
        db.close()
    _log().info(f'AI_WEEKLY_EMAIL status={status} job={job_id} recipients={n}')


# ── a show is deleted (app.py _purge_show: delete + merge) ────────────────────

# A stored run that names a deleted show is out of sight until a restore.
_RUN_LIVE_SQL = (" AND NOT EXISTS (SELECT 1 FROM shows d WHERE d.is_tentative >= 2 "
                 "AND ai_jobs.show_ids ~ ('(^|[^0-9])' || d.id || '([^0-9]|$)'))")


def on_show_delete(db, show_id, keep_done=False):
    """Forget AI output built from a show that is being deleted (3.56.2).
    A stored weekly result keeps the show's name, venue, PM and the model's
    summary of its notes / comments; ai_jobs.show_id going NULL does not
    touch that. Every job of ANY test_mode that names the show loses its
    payload + result; a finished one reads as an error ("run it again"), a
    queued / running one is cancelled (the worker's guarded writes then stop
    it and its slot is released). Its hashes go too, so nothing reuses it.
    keep_done (Delete show, 3.109.0: nothing is destroyed): only cancel what
    still runs; _RUN_LIVE_SQL hides the finished ones.
    Caller commits (inside the purge's transaction)."""
    sid = int(show_id)
    # show_ids is a JSON list of ints: a digit-bounded match, never a
    # ::jsonb cast (one malformed row must not fail a show delete).
    hit = "(show_id = %s OR show_ids ~ %s)"
    args = (sid, r'(^|[^0-9])' + str(sid) + r'([^0-9]|$)')
    db.execute(
        "UPDATE ai_jobs SET status='cancelled', stage='Cancelled', finished_at=NOW(), "
        " cancel_requested=1, payload_json=NULL, result_json=NULL, input_hash=NULL, "
        " model_hash=NULL, transcript_json=NULL, message='A show in this run was deleted.' "
        f"WHERE status IN ('queued', 'running') AND {hit}", args)
    if keep_done:
        return
    db.execute(
        "UPDATE ai_jobs SET status=CASE WHEN status='done' THEN 'error' ELSE status END, "
        " error_code=CASE WHEN status='done' THEN 'show_deleted' ELSE error_code END, "
        " message=CASE WHEN status='done' THEN 'A show in this summary was deleted. Run it again.' "
        "              ELSE message END, "
        " payload_json=NULL, result_json=NULL, input_hash=NULL, model_hash=NULL, transcript_json=NULL "
        f"WHERE status NOT IN ('queued', 'running') AND {hit} "
        " AND (result_json IS NOT NULL OR payload_json IS NOT NULL OR status='done' "
        "      OR input_hash IS NOT NULL OR model_hash IS NOT NULL OR transcript_json IS NOT NULL)", args)


# ── housekeeping (from app.py's hourly maintenance) ───────────────────────────

def hourly_trim(db):
    # Scoped to this server's test_mode: a test server sharing production's
    # database must never trim (or evict) production's jobs, and vice versa.
    tm = _tm()
    db.execute("UPDATE ai_jobs SET transcript_json=NULL WHERE transcript_json IS NOT NULL AND test_mode=%s "
               "AND COALESCE(finished_at, created_at) < NOW() - %s * INTERVAL '1 day'", (tm, _TX_KEEP_DAYS))
    db.execute("DELETE FROM ai_sessions WHERE test_mode=%s "
               "AND started_at < NOW() - INTERVAL '30 days'", (tm,))
    db.execute("UPDATE ai_jobs SET payload_json=NULL WHERE payload_json IS NOT NULL AND test_mode=%s "
               "AND kind <> 'pull_model' "
               "AND status NOT IN ('queued', 'running')", (tm,))
    db.execute("UPDATE ai_jobs SET result_json=NULL WHERE kind='extract' AND result_json IS NOT NULL "
               "AND test_mode=%s AND finished_at < NOW() - INTERVAL '1 hour'", (tm,))
    # pm_action_items: the suggestions live on pm_meetings; the job row is
    # only the queue entry (the meeting tolerates a missing one).
    db.execute("DELETE FROM ai_jobs WHERE kind IN ('extract', 'pull_model', 'pm_action_items', 'ai_chat') "
               "AND test_mode=%s "
               "AND status NOT IN ('queued', 'running') AND created_at < NOW() - INTERVAL '7 days'", (tm,))
    for kind in ('weekly_postshow', 'guest_review'):
        db.execute("DELETE FROM ai_jobs WHERE kind=%s AND test_mode=%s "
                   "AND status NOT IN ('queued', 'running') "
                   "AND id NOT IN (SELECT id FROM ai_jobs WHERE kind=%s AND test_mode=%s "
                   "ORDER BY id DESC LIMIT 100)", (kind, tm, kind, tm))


# ── Projects → Meetings: AI action items (3.75.0) ────────────────────────────
# A person on a meeting's page asks for suggested action items; nothing is
# ever created from them — each one is a pre-filled "Make task" a person
# accepts (the owner's call). Keep project text out of ai_jobs: the payload
# is {pid, mid}, the note is read here at run time through the meetings
# module (session-free helpers that re-check the module switch and that the
# meeting still exists), the suggestions are written onto pm_meetings, the
# job's result_json is a count, and no transcript is kept (_NO_TX_KINDS).
# Member NAMES are sent as tokens P1..Pn with their names (an owner can only
# be mapped back from a token we sent); the AI node keeps nothing.

_PM_TEXT_MAX = 12000          # characters of note text in the prompt
_PM_ITEMS_MAX = 15
_PM_DEADLINE_S = 180

_PM_ACTION_PROMPT = (
    "You read the notes of a project meeting and list the ACTION ITEMS in them: concrete "
    "things someone agreed to do after the meeting.\n"
    "Rules:\n"
    "- Only what the notes say. Never invent a task, a person or a date.\n"
    "- Each item is one short imperative sentence (3 to 200 characters), e.g. "
    "\"Send the rigging plot to the venue\".\n"
    "- owner: the token (P1, P2, ...) of the ONE listed person the notes give the item to, "
    "or null when the notes name nobody, name someone not in the list, or name several "
    "people. Never guess from initials.\n"
    "- due: the date the notes give for it as YYYY-MM-DD (work out words like \"next "
    "Friday\" from the meeting date), or null when the notes give none.\n"
    "- A line already marked done, or a plain statement of fact, is not an action item.\n"
    "- At most 15 items, in the order they appear in the notes. None found = an empty list.\n"
    "Return ONLY a JSON object:\n"
    '{"items": [{"text": string, "owner": "P1" | null, "due": "YYYY-MM-DD" | null}]}')


def _pm_meetings_module():
    """The meetings data side, imported lazily and only while the Projects
    module is on (the _guest_module shape). None = switched off."""
    try:
        if not _d['module_enabled']('projects'):
            return None
    except Exception:
        return None
    import projects_meetings_module
    return projects_meetings_module


def _pm_text(v, lo, hi):
    """Model text → one clean line, or '' when shorter than `lo`; longer than
    `hi` is clamped (model output, not a person's input)."""
    if not isinstance(v, str):
        return ''
    v = ' '.join(_CTRL_RE.sub(' ', v).split())
    if len(v) < lo:
        return ''
    if len(v) > hi:
        v = v[:hi - 1].rstrip() + '…'
    return v


def validate_pm_actions(d, tokens, today=None):
    """Whitelist the model's answer. `tokens` = {'P1': user id, …} — the ONLY
    owners accepted (anything else → None); due = a real ISO date within two
    years either side of today, else None; at most _PM_ITEMS_MAX items, text
    3..200 characters, exact duplicates dropped. Raises on a non-object (the
    _ask contract: a bad answer, retried once)."""
    if not isinstance(d, dict) or not isinstance(d.get('items'), list):
        raise ValueError('shape')
    today = today or date.today()
    lo, hi = today - timedelta(days=731), today + timedelta(days=731)
    out, seen = [], set()
    for it in d['items']:
        if len(out) >= _PM_ITEMS_MAX:
            break
        if not isinstance(it, dict):
            continue
        text = _pm_text(it.get('text'), 3, 200)
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        owner = it.get('owner')
        owner_id = tokens.get(owner.strip().upper()) if isinstance(owner, str) else None
        due = None
        if isinstance(it.get('due'), str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', it['due'].strip()):
            try:
                dd = date.fromisoformat(it['due'].strip())
                if lo <= dd <= hi:
                    due = dd.isoformat()
            except ValueError:
                pass
        out.append({'text': text, 'owner_id': owner_id, 'due': due})
    return {'items': out}


def _exec_pm_action_items(job, t0):
    pm = _pm_meetings_module()
    if pm is None:
        _finish(job, 'error', error_code='module_off', stage='Failed',
                message='Projects is off.')
        return
    try:
        p = json.loads(job['payload_json'] or '{}')
        pid, mid = int(p['pid']), int(p['mid'])
    except (ValueError, TypeError, KeyError):
        _finish(job, 'error', error_code='bad_payload', stage='Failed', message='Unknown job.')
        return
    db = _d['get_db']()
    try:
        src = pm.meeting_ai_input(db, pid, mid)
    finally:
        db.close()          # never hold a connection across a model call
    if not src or not (src.get('text') or '').strip():
        _finish(job, 'error', error_code='gone', stage='Failed',
                message='A user deleted the meeting or its notes.')
        return
    tokens = {m['token']: int(m['id']) for m in src.get('members') or ()}
    people = '\n'.join(f"{m['token']} = {m.get('name') or 'member'}"
                       for m in src.get('members') or ()) or '(none listed)'
    text = src['text']
    if len(text) > _PM_TEXT_MAX:
        text = text[:_PM_TEXT_MAX].rstrip() + '\n…[the rest of the notes was not included]'
    user = (f"Meeting date: {src.get('meeting_date') or date.today().isoformat()}\n"
            f"Today: {date.today().isoformat()}\n"
            f"People (owner tokens):\n{people}\n\n[Meeting notes]\n{text}")
    _progress(job, stage='The AI model is reading the notes', done=0, total=1)
    out, calls = _ask(job, [{'role': 'system', 'content': _PM_ACTION_PROMPT},
                            {'role': 'user', 'content': user}],
                      lambda d: validate_pm_actions(d, tokens), _PM_DEADLINE_S, step='Action items')
    if out is None:
        # A model error / timeout is reported as itself, not as a bad answer.
        code = job.pop('_last_err', None) or 'bad_json'
        _finish(job, 'error', error_code=code, stage='Failed',
                message=_ERR_TEXT.get(code, 'The AI job failed. Try again.'))
        return
    db = _d['get_db']()
    try:
        stored = pm.meeting_ai_store(db, pid, mid, job['id'], out['items'], src.get('rev'),
                                     job.get('requested_by'))     # commits
    finally:
        db.close()
    n = len(out['items']) if stored else 0
    _finish(job, 'done', stage='Done', progress_done=1,
            result_json=json.dumps({'items': n, 'stored': bool(stored)}))     # counts only
    _log().info(f"AI_PM_ACTIONS job={job['id']} project_id={pid} meeting_id={mid} items={n} "
                f"stored={1 if stored else 0} calls={calls}")


# ── Settings → AI (admin) ─────────────────────────────────────────────────────

def install_command():
    return f"cd {_d['app_dir']} && sudo bash install.sh --with-ollama"


# ── Settings → AI → History (3.58.0, admin) ──────────────────────────────────

_HIST_KINDS = {'extract': 'AI Extract', WEEKLY: 'Weekly summary', GUEST: 'Guest comments'}


def _hist_row(r):
    def secs(a, b):
        try:
            return int((b - a).total_seconds()) if a and b else None
        except TypeError:
            return None
    if r['kind'] == 'extract':
        what = r['show_name'] or (f"Show #{r['show_id']}" if r['show_id'] else '')
    elif r['kind'] == GUEST:
        what = 'Guest survey comments'          # a review has no show and no period
    else:
        what = fmt_range(r['period_start'], r['period_end'])
    return {'id': r['id'], 'kind': r['kind'], 'kind_label': _HIST_KINDS.get(r['kind'], r['kind']),
            'what': what, 'show_id': r['show_id'], 'status': r['status'], 'partial': bool(r['partial']),
            'auto': bool(r['auto']), 'with_labor': bool(r['with_labor']),
            'by': r['by_name'] or ('Weekly e-mail' if r['auto'] else ''),
            # Processed on = where the model answered (the AI node's host
            # when it did); the app server that ran the job is kept beside it.
            'server': r['ran_on'] or r['claimed_by'] or '', 'claimed_by': r['claimed_by'] or '',
            'model': r['model'] or '',
            'error': r['error_code'] or '', 'message': r['message'] or '',
            'has_transcript': bool(r['has_tx']),
            'created_at': _d['ts_out'](r['created_at']),
            'took_s': secs(r['started_at'], r['finished_at'])}


_HIST_SQL = ("SELECT j.id, j.kind, j.status, j.partial, j.auto, j.with_labor, j.show_id, "
             "j.period_start, j.period_end, j.claimed_by, j.ran_on, j.model, j.error_code, j.message, "
             "j.created_at::timestamptz AS created_at, j.started_at, j.finished_at, "
             "(j.transcript_json IS NOT NULL) AS has_tx, s.name AS show_name, "
             "COALESCE(NULLIF(u.display_name, ''), u.username) AS by_name "
             "FROM ai_jobs j LEFT JOIN shows s ON s.id = j.show_id "
             "LEFT JOIN users u ON u.id = j.requested_by ")


def _history_view():
    kinds = list(_HIST_KINDS)
    from flask import request
    k = request.args.get('kind', '')
    if k in _HIST_KINDS:
        kinds = [k]
    db = _d['get_db']()
    try:
        rows = db.execute(_HIST_SQL + "WHERE j.test_mode = %s AND j.kind = ANY(%s) "
                          "ORDER BY j.id DESC LIMIT 100", (_tm(), kinds)).fetchall()
    finally:
        db.close()
    return jsonify({'jobs': [_hist_row(r) for r in rows], 'keep_days': _TX_KEEP_DAYS})


def _history_job_view(job_id):
    db = _d['get_db']()
    try:
        r = db.execute(_HIST_SQL + "WHERE j.id = %s AND j.test_mode = %s AND j.kind = ANY(%s)",
                       (job_id, _tm(), list(_HIST_KINDS))).fetchone()
        extra = db.execute('SELECT transcript_json, result_json FROM ai_jobs WHERE id = %s',
                           (job_id,)).fetchone() if r else None
    finally:
        db.close()
    if not r:
        abort(404)
    out = _hist_row(r)
    try:
        out['steps'] = json.loads(extra['transcript_json']) if extra['transcript_json'] else []
    except ValueError:
        out['steps'] = []
    res = {}
    try:
        res = json.loads(extra['result_json']) if extra['result_json'] else {}
    except ValueError:
        pass
    if r['kind'] == WEEKLY:
        out['reused_from'] = res.get('reused_from')
        out['pdf'] = pdf_url(r) if r['status'] == 'done' and extra['result_json'] else ''
    else:
        sug = res.get('suggestions') or {}
        out['found'] = [{'label': v.get('label') or k, 'value': v.get('value') or ''}
                        for k, v in sug.items()][:200]
    _log().info(f"AI_HISTORY_VIEW job={job_id} by={session.get('user_id')}")
    return jsonify(out)


def _status_view():
    st = local_state()
    db = _d['get_db']()
    try:
        srv = servers(db)
        pulls = db.execute(
            "SELECT id, status, stage, progress_done, progress_total, target_host, model, message, "
            "payload_json "
            "FROM ai_jobs WHERE kind='pull_model' AND test_mode=%s "
            "AND (status IN ('queued', 'running') OR finished_at > NOW() - INTERVAL '10 minutes') "
            "ORDER BY id DESC LIMIT 10", (_tm(),)).fetchall()
        log = db.execute("SELECT period_start, period_end, status, recipients, message, "
                         "sent_at::timestamptz AS sent_at FROM ai_weekly_email_log "
                         "ORDER BY period_end DESC LIMIT 5").fetchall()
    finally:
        db.close()
    local = {'hostname': HOST, 'enabled': bool(st.get('enabled')), 'installed': bool(st.get('installed')),
             'running': bool(st.get('running')), 'version': st.get('version') or '',
             'has_model': bool(st.get('has_model')), 'models': (st.get('models') or [])[:50],
             'err': st.get('err') or '', 'via_node': bool(st.get('via_node')),
             'loaded': st.get('loaded'), 'loaded_until': st.get('loaded_until') or '',
             'ctx': dict(zip(('used', 'model_max', 'cap'), window_for(local_url()))),
             'ctx_setting': ctx_setting(),
             'checked_ago_s': int(time.time() - st['checked']) if st.get('checked') else None}
    nd = st.get('node') or {}
    src = node_source()
    node = {
        'source': src,                     # env / env-off / settings / none
        # A test server that is NOT using the node enabled in Settings (3.61.2):
        # the page says so, and how to opt in.
        'test_mode_skips_shared': bool(_d.get('test_mode') and src == 'none'
                                       and _setting('ai_node_enabled', '0') == '1'),
        'base': oc.node_base() if _node() else '',
        'model': node_model(), 'model_source': node_model_source(),
        'running': bool(nd.get('running')), 'has_model': bool(nd.get('has_model')),
        'version': nd.get('version') or '', 'err': nd.get('err') or '',
        'host': nd.get('node_host') or '', 'allowed': nd.get('allowed'),
        'not_allowed': bool(nd.get('not_allowed')),
        'loaded': nd.get('loaded'), 'loaded_until': nd.get('loaded_until') or '',
        'loaded_vram_mb': int((nd.get('loaded_vram') or 0) // 1048576),
        'ctx': (dict(zip(('used', 'model_max', 'cap'), window_for(_node()))) if _node() else None),
        # The SHARED settings (Settings → AI → AI node). Never the secret:
        # only whether one is saved.
        'settings': {'enabled': _setting('ai_node_enabled', '0') == '1',
                     'url': _setting('ai_node_url', '') or '',
                     'cert_sha256': _setting('ai_node_cert_sha256', '') or '',
                     'model': _setting('ai_node_model', '') or '',
                     'secret_set': bool(_setting('ai_node_secret', ''))},
    }
    return jsonify({
        'local': local, 'servers': srv, 'model': local_model(), 'url': local_url(),
        'url_source': url_source(), 'stored_url_ignored': stored_url_ignored(),
        'model_source': model_source(),
        'node': node['base'], 'ai_node': node,
        'test_mode': bool(_d.get('test_mode')),
        'install_command': install_command(),
        'pull_command': f'ollama pull {local_model()}',
        'slots': {'limit': slot_limit()},
        'pulls': _pull_lines(pulls, nd),
        'email_log': [{'start': r['period_start'].isoformat() if r['period_start'] else '',
                       'end': r['period_end'].isoformat(), 'status': r['status'],
                       'recipients': r['recipients'] or 0, 'message': r['message'] or '',
                       'sent_at': _d['ts_out'](r['sent_at'])} for r in log],
    })


def _node_allows(name, a):
    """The node's NODE_MODELS rule (ai_node.model_allowed): 'x' also allows
    'x:latest' and the other way round."""
    return name == a or (':' not in a and name == a + ':latest') or \
        (':' not in name and a == name + ':latest')


def _pull_lines(rows, nd):
    """The Pull / Load status lines (3.61.3): each says WHERE the model goes
    — the AI node (by its host name) or a server's own Ollama — and only the
    newest attempt per (server, target, model, action) is listed, so an old
    failure never sits under the retry that is now working."""
    node_name = (nd or {}).get('node_host') or ''
    if not node_name:
        nb = oc.node_base() or ''
        node_name = (urlparse(nb).hostname or '') if nb else ''
    out, seen = [], set()
    for p in rows:                                   # newest first
        pl = _pull_payload(p['payload_json'])
        target = 'node' if pl.get('target') == 'node' else 'local'
        action = pl.get('action') or ('load' if (p['stage'] or '').startswith(('Load', 'Waiting to load'))
                                      else 'pull')
        key = (p['target_host'], target, p['model'], action)
        if key in seen:
            continue
        seen.add(key)
        where = (f"AI node {node_name}".strip() + f" (started from {p['target_host'] or '?'})"
                 if target == 'node' else (p['target_host'] or ''))
        out.append({'id': p['id'], 'status': p['status'], 'stage': p['stage'] or '',
                    'action': 'Load' if action == 'load' else 'Pull', 'target': target,
                    'where': where, 'done': p['progress_done'] or 0, 'total': p['progress_total'] or 0,
                    'host': p['target_host'] or '', 'model': p['model'] or '',
                    'message': p['message'] or ''})
    return out


def _probe_now_view():
    st = probe_refresh()
    return jsonify({'success': True, 'running': bool(st.get('running')),
                    'has_model': bool(st.get('has_model'))})


def _pull_view():
    if not enabled():
        return jsonify({'success': False, 'error': 'Turn on AI first.'}), 400
    body = _d['json_obj']()
    target = 'node' if body.get('target') == 'node' else 'local'
    action = 'load' if body.get('action') == 'load' else 'pull'
    host = body.get('hostname') if isinstance(body.get('hostname'), str) else HOST
    host = host.strip()[:255] or HOST
    name = local_model()
    if target == 'node':
        # The node is shared: THIS server pulls on it, with this server's
        # node model (3.61.1). The node pulls only models in NODE_MODELS.
        host = HOST
        nd = local_state().get('node') or {}
        if not _node() or not nd.get('running'):
            return jsonify({'success': False,
                            'error': 'At this time, this server cannot connect to the AI node.'}), 409
        name = node_model()
        allowed = nd.get('allowed')
        if action == 'pull' and isinstance(allowed, list) and \
                not (allowed and any(_node_allows(name, a) for a in allowed)):
            # Say it BEFORE queueing (the node would refuse it anyway).
            return jsonify({'success': False, 'error': (
                f'The AI node downloads only the models in NODE_MODELS, and {name} is not '
                f'in the list{" (the list is empty)" if not allowed else ""}. On the node, add the model to NODE_MODELS '
                f'in /etc/321ai-node/node.env. Then run sudo systemctl restart 321ai-node.')}), 409
    db = _d['get_db']()
    try:
        if target == 'local':
            # That server's OWN Ollama must be answering (its AI node doesn't
            # count here), and it pulls its own local model (3.60.0).
            if host == HOST:
                running = bool(local_state().get('running'))
            else:
                running = False
                for sv in servers(db):
                    a = sv.get('ai') or {}
                    if sv['hostname'] != host or not sv['fresh']:
                        continue
                    running = bool(a.get('lrun') if 'lrun' in a else a.get('run'))
                    pm = a.get('model') or ''
                    if oc.valid_model(pm):
                        name = pm
                    break
            if not running:
                return jsonify({'success': False,
                                'error': 'Ollama does not operate on that server.'}), 409
        r = db.execute("SELECT id, payload_json FROM ai_jobs WHERE kind='pull_model' AND target_host=%s "
                       "AND test_mode=%s AND status IN ('queued', 'running') ORDER BY id LIMIT 1",
                       (host, _tm())).fetchone()
        if r:
            db.commit()
            pl = _pull_payload(r['payload_json'])
            if (pl.get('target') or 'local') == target and (pl.get('action') or 'pull') == action:
                return jsonify({'success': True, 'job_id': r['id'], 'existing': True})
            return jsonify({'success': False, 'error': 'A different model download or load is in progress '
                                                       'for that server. Try again when it is complete.'}), 409
        jid = enqueue(db, KIND_PULL, requested_by=session.get('user_id'), target_host=host,
                      model_name=name, payload={'target': target, 'action': action},
                      stage=f"{'Waiting to load' if action == 'load' else 'Waiting'} on "
                            f"{host}{' (AI node)' if target == 'node' else ''}")
        db.commit()
    finally:
        db.close()
    _log().info(f"AI_MODEL_{action.upper()}_QUEUED job={jid} host={re.sub(r'[^A-Za-z0-9._:-]', '?', host)} "
                f"target={target} model={name} by={session.get('username')}")
    kick()
    return jsonify({'success': True, 'job_id': jid}), 202


def _email_get_view():
    db = _d['get_db']()
    try:
        people = _d['audience_people'](db)
    finally:
        db.close()
    counts = {}
    for p in people:
        counts[p['group']] = counts.get(p['group'], 0) + 1
    return jsonify({'settings': email_settings(),
                    'groups': [{'key': k, 'label': lbl, 'count': counts.get(k, 0)}
                               for k, lbl in _d['audience_groups']],
                    'people': [{'id': p['id'], 'name': p['name'], 'group': p['group'],
                                'has_email': bool(p['email'])} for p in people]})


def _email_save_view():
    body = _d['json_obj']()
    vals = {}
    if 'enabled' in body:
        vals['weekly_summary_email_enabled'] = '1' if body.get('enabled') in (True, 1, '1') else '0'
    for k, lo, hi in (('day', 0, 6), ('hour', 0, 23)):
        if k in body:
            try:
                v = int(body.get(k))
            except (TypeError, ValueError):
                return jsonify({'success': False, 'error': f'The {k} is not correct.'}), 400
            if not lo <= v <= hi:
                return jsonify({'success': False, 'error': f'The {k} is not correct.'}), 400
            vals[f'weekly_summary_email_{k}'] = str(v)
    if 'wait_guest' in body:
        vals['weekly_summary_email_wait_guest'] = '1' if body.get('wait_guest') in (True, 1, '1') else '0'
    if 'wait_hours' in body:
        try:
            v = int(body.get('wait_hours'))
        except (TypeError, ValueError):
            v = 0
        if not 1 <= v <= WAIT_HOURS_MAX:
            return jsonify({'success': False,
                            'error': f'The wait must be 1 to {WAIT_HOURS_MAX} hours.'}), 400
        vals['weekly_summary_email_wait_hours'] = str(v)
    if 'recipients' in body:
        rec = body.get('recipients')
        if not isinstance(rec, list) or len(rec) > _REC_MAX:
            return jsonify({'success': False, 'error': 'The recipient list is not correct.'}), 400
        ids = []
        for x in rec:
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                return jsonify({'success': False, 'error': 'The recipient list is not correct.'}), 400
        db = _d['get_db']()
        try:
            ok = {p['id'] for p in _d['audience_people'](db)}
        finally:
            db.close()
        # A picked account that was since locked / removed is dropped
        # quietly (the page may be older than that change); the send
        # re-checks anyway.
        vals['weekly_summary_email_recipients'] = json.dumps(sorted({i for i in ids if i in ok}))
    if 'groups' in body:
        grp = body.get('groups')
        if not isinstance(grp, list) or any(g not in _group_keys() for g in grp):
            return jsonify({'success': False, 'error': 'The group list is not correct.'}), 400
        vals['weekly_summary_email_groups'] = json.dumps([g for g in _group_keys() if g in grp])
    if not vals:
        return jsonify({'success': False, 'error': 'Nothing to save.'}), 400
    db = _d['get_db']()
    try:
        before = _d['settings_values'](db, list(vals))
        for k, v in vals.items():
            db.execute('INSERT INTO app_settings (key, value) VALUES (%s, %s) '
                       'ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value', (k, v))
        _d['audit_settings_save'](db, before, detail='weekly_summary_email', defaults=dict(
            {f'weekly_summary_email_{k}': '0' for k in ('enabled', 'day', 'wait_guest')},
            weekly_summary_email_hour='7', weekly_summary_email_recipients='[]',
            weekly_summary_email_groups='[]', weekly_summary_email_wait_hours=str(WAIT_HOURS_DEFAULT)))
        db.commit()
    finally:
        db.close()
    _log().info(f"SETTINGS_CHANGE key=weekly_summary_email by={session.get('username')}")
    return jsonify({'success': True, 'settings': email_settings()})


# ── wiring ────────────────────────────────────────────────────────────────────

# ── Settings → AI → Chat (3.96.0) ────────────────────────────────────────────

def _chat_sides():
    """What this server can offer the chat right now: {local, node} each
    {ok, model, host}. 'local' is THIS machine's Ollama."""
    st = local_state()
    nd = st.get('node') or {}
    fresh = time.time() - (st.get('checked') or 0) <= _PROBE_FRESH_S
    nb = _node()
    return {
        'local': {'ok': bool(fresh and _ready(st, local_model())), 'model': local_model(),
                  'host': HOST},
        'node': {'ok': bool(fresh and nb and _ready(nd, node_model())),
                 'model': node_model() if nb else '', 'host': node_host_name() if nb else '',
                 'configured': bool(nb)},
    }


def _exec_chat(job):
    try:
        target = (json.loads(job['payload_json'] or '{}') or {}).get('target')
    except (ValueError, TypeError, AttributeError):
        target = None
    if target not in ('local', 'node'):
        _finish(job, 'error', error_code='bad_payload', stage='Failed', message='Unknown job.')
        return
    uid = job['requested_by']
    db = _d['get_db']()
    try:
        rows = db.execute(
            "SELECT role, content FROM ai_chat_messages WHERE user_id=%s "
            "AND role IN ('user', 'assistant') ORDER BY id DESC LIMIT %s",
            (uid, _CHAT_CTX_MSGS)).fetchall()
    finally:
        db.close()          # never hold a connection across a model call
    msgs, size = [], 0
    for r in rows:          # newest first, until the text budget runs out
        c = r['content'] or ''
        if msgs and size + len(c) > _CHAT_CTX_CHARS:
            break
        size += len(c)
        msgs.append({'role': r['role'], 'content': c[-_CHAT_CTX_CHARS:]})
    msgs.reverse()
    while msgs and msgs[0]['role'] != 'user':
        msgs.pop(0)
    if not msgs:
        _finish(job, 'error', error_code='gone', stage='Failed',
                message='The conversation was cleared.')
        return
    base = _node() if target == 'node' else local_url()
    if not base:
        raise oc.OllamaUnavailable('unreachable')
    mdl = node_model() if target == 'node' else local_model()
    _progress(job, stage='Thinking')
    raw = oc.chat(base, mdl, [{'role': 'system', 'content': _CHAT_SYSTEM}] + msgs, fmt=None,
                  options={'temperature': 0.6}, deadline_s=300, first_byte_s=240,
                  max_bytes=65536, should_cancel=_canceller(job), num_ctx=window_for(base)[0])
    job['_via'] = {target: 1}
    job['_models'] = [mdl]
    text = (raw or '').strip() or '(no answer)'
    db = _d['get_db']()
    try:
        # Written only while this worker still owns the job and nobody
        # pressed Clear (which cancels it) — the answer is never added to a
        # conversation that was cleared meanwhile.
        if _guard_update(db, job, "stage='Answered'", []):
            db.rollback()
            raise _Cancelled()
        db.execute("INSERT INTO ai_chat_messages (user_id, role, content, target, model) "
                   "VALUES (%s, 'assistant', %s, %s, %s)", (uid, text[:65536], target, mdl[:200]))
        db.commit()
    finally:
        db.close()
    _finish(job, 'done', stage='Done', result_json=json.dumps({'chars': len(text)}))


def _chat_job(db, uid):
    r = db.execute(
        "SELECT id, status, stage, message, created_at::timestamptz AS created_at FROM ai_jobs "
        "WHERE kind=%s AND requested_by=%s AND test_mode=%s ORDER BY id DESC LIMIT 1",
        (CHAT, uid, _tm())).fetchone()
    if not r:
        return None
    return {'id': r['id'], 'status': r['status'], 'stage': r['stage'] or '',
            'message': r['message'] or '', 'at': _d['ts_out'](r['created_at']),
            'live': r['status'] in ('queued', 'running')}


def _chat_state_view():
    if not enabled():
        # 200, not 404: the Settings → AI pane asks on every open, and the
        # page says "turn on AI" instead of logging a failed request.
        return jsonify({'off': True, 'messages': [], 'job': None, 'sides': None})
    uid = session.get('user_id')
    db = _d['get_db']()
    try:
        rows = db.execute(
            "SELECT id, role, content, target, model, created_at::timestamptz AS created_at "
            "FROM ai_chat_messages WHERE user_id=%s ORDER BY id DESC LIMIT 200", (uid,)).fetchall()
        job = _chat_job(db, uid)
    finally:
        db.close()
    msgs = [{'id': r['id'], 'role': r['role'], 'content': r['content'] or '',
             'target': r['target'] or '', 'model': r['model'] or '',
             'at': _d['ts_out'](r['created_at'])} for r in reversed(rows)]
    return jsonify({'messages': msgs, 'job': job, 'sides': _chat_sides()})


def _chat_send_view():
    if not enabled():
        abort(404)
    body = _d['json_obj']()
    text = body.get('text') if isinstance(body.get('text'), str) else ''
    text = text.strip()
    target = body.get('target')
    if target not in ('local', 'node'):
        return jsonify({'success': False, 'error': 'Select this server or the AI node.'}), 400
    if not text:
        return jsonify({'success': False, 'error': 'Type a message first.'}), 400
    if len(text) > _CHAT_TEXT_MAX:
        return jsonify({'success': False,
                        'error': f'That message is too long (maximum {_CHAT_TEXT_MAX} characters).'}), 400
    side = _chat_sides()[target]
    if not side['ok']:
        return jsonify({'success': False, 'error': (
            'At this time, the AI node and its model are not prepared.' if target == 'node' else
            f'This server ({HOST}) has no Ollama with a prepared model.')}), 409
    uid = session.get('user_id')
    db = _d['get_db']()
    try:
        # One answer at a time per person (serialized on the user).
        db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (f'ai_chat:{uid}',))
        live = db.execute("SELECT 1 FROM ai_jobs WHERE kind=%s AND requested_by=%s AND test_mode=%s "
                          "AND status IN ('queued', 'running')", (CHAT, uid, _tm())).fetchone()
        if live:
            db.rollback()
            return jsonify({'success': False, 'error': 'Wait for the answer first.'}), 409
        db.execute("INSERT INTO ai_chat_messages (user_id, role, content, target, model) "
                   "VALUES (%s, 'user', %s, %s, %s)", (uid, text, target, side['model'][:200]))
        db.execute("DELETE FROM ai_chat_messages WHERE user_id=%s AND id NOT IN ("
                   "SELECT id FROM ai_chat_messages WHERE user_id=%s ORDER BY id DESC LIMIT %s)",
                   (uid, uid, _CHAT_KEEP))
        jid = enqueue(db, CHAT, requested_by=uid, target_host=HOST if target == 'local' else None,
                      payload={'target': target}, model_name=side['model'][:200],
                      stage='Waiting for the AI')
        db.commit()
    finally:
        db.close()
    kick()
    # Ids and sizes only — never the text.
    _log().info(f'AI_CHAT_SEND job={jid} by={uid} target={target} chars={len(text)}')
    return jsonify({'success': True, 'job_id': jid})


def _chat_clear_view():
    if not enabled():
        abort(404)
    uid = session.get('user_id')
    db = _d['get_db']()
    try:
        db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (f'ai_chat:{uid}',))
        db.execute("UPDATE ai_jobs SET cancel_requested=1 WHERE kind=%s AND requested_by=%s "
                   "AND test_mode=%s AND status IN ('queued', 'running')", (CHAT, uid, _tm()))
        n = db.execute("DELETE FROM ai_chat_messages WHERE user_id=%s RETURNING id",
                       (uid,)).fetchall()
        db.commit()
    finally:
        db.close()
    _log().info(f'AI_CHAT_CLEAR by={uid} messages={len(n)}')
    return jsonify({'success': True})


def register(app, **deps):
    """deps: get_db, get_app_setting, syslog_logger,
    login_required, admin_required, test_mode, am_i_leader, json_obj, ts_out,
    as_date, can_view_reports, can_report_labor, can_report_assets, asset_totals,
    asset_totals_period, internal_show_ids, labor_cost_period, get_accessible_shows,
    calc_post_show_labor_cost, unsettled_show_ids, pm_contacts_many,
    module_enabled, wp_font_config, get_logo_for_venue, get_venue_pdf_colors,
    mail, mail_url, send_email, recipient_sql, audience_people, audience_groups,
    postnotes_internal_keys,
    instance_id, log_audit, app_dir."""
    _d.update(deps, app=app)
    login, admin = deps['login_required'], deps['admin_required']
    app.add_url_rule('/api/ai/jobs/<int:job_id>', 'ai_job_status', login(_job_view))
    app.add_url_rule('/api/ai/jobs/<int:job_id>/cancel', 'ai_job_cancel', login(_job_cancel_view),
                     methods=['POST'])
    app.add_url_rule('/api/reports/weekly-summary', 'weekly_summary_start', login(_weekly_start_view),
                     methods=['POST'])
    app.add_url_rule('/api/reports/weekly-summary/runs', 'weekly_summary_runs', login(_weekly_runs_view))
    app.add_url_rule('/api/reports/weekly-summary/runs/<int:run_id>', 'weekly_summary_run',
                     login(_weekly_run_view))
    app.add_url_rule('/api/reports/weekly-summary/runs/<int:run_id>/cancel', 'weekly_summary_cancel',
                     login(_weekly_cancel_view), methods=['POST'])
    app.add_url_rule('/reports/weekly-summary/<int:run_id>.pdf', 'weekly_summary_pdf',
                     login(_weekly_pdf_view))
    app.add_url_rule('/reports/weekly-summary/<int:run_id>/<slug>.pdf', 'weekly_summary_pdf_named',
                     login(_weekly_pdf_view))
    app.add_url_rule('/settings/ai/status', 'ai_settings_status', admin(_status_view))
    app.add_url_rule('/settings/ai/history', 'ai_settings_history', admin(_history_view))
    app.add_url_rule('/settings/ai/history/<int:job_id>', 'ai_settings_history_job',
                     admin(_history_job_view))
    app.add_url_rule('/settings/ai/probe', 'ai_settings_probe', admin(_probe_now_view), methods=['POST'])
    app.add_url_rule('/settings/ai/pull', 'ai_settings_pull', admin(_pull_view), methods=['POST'])
    app.add_url_rule('/settings/ai/chat', 'ai_chat_state', admin(_chat_state_view))
    app.add_url_rule('/settings/ai/chat', 'ai_chat_send', admin(_chat_send_view), methods=['POST'])
    app.add_url_rule('/settings/ai/chat/clear', 'ai_chat_clear', admin(_chat_clear_view),
                     methods=['POST'])
    app.add_url_rule('/settings/ai/weekly-email', 'ai_weekly_email_get', admin(_email_get_view))
    app.add_url_rule('/settings/ai/weekly-email', 'ai_weekly_email_save', admin(_email_save_view),
                     methods=['POST'])
