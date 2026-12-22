"""ollama_client — the ONE way 321Theater talks to Ollama (3.55.0).

Dependency-free (stdlib only) and it never imports app.py. Ollama has no
authentication, so the app only ever talks to the Ollama on ITS OWN machine:

  * validate_url() accepts http(s)://localhost / 127.x.x.x / [::1] only (any
    port), no userinfo / path / query / fragment. A name is re-checked at call
    time (every address it resolves to must be loopback), so an /etc/hosts
    entry can't point "localhost" somewhere else.
  * One opener: no environment proxy (ProxyHandler({})), no redirects (a 3xx
    is an error), response size caps, and an overall time.monotonic()
    deadline on top of the per-read socket timeout.
  * Errors carry a short generic CODE, never the response body or the prompt.
    Nothing here logs prompt or answer text.

A server WITHOUT Ollama never calls it: AI work goes through the ai_jobs queue
(ai_module.py) and is claimed only by a worker whose own probe() passed.

AI node (3.61.0): the ONE exception to "this machine only". A dedicated box
runs Ollama on ITS loopback behind ai_node/ai_node.py, and an app server whose
.env names it (AI_NODE_URL / AI_NODE_SECRET / AI_NODE_CERT_SHA256, set here by
set_node()) sends its model calls there instead:
  * https only, the node's certificate PINNED by SHA-256 — checked right after
    the TLS handshake, before a byte of the request is sent (no CA, no
    hostname check: the fingerprint is the identity);
  * every request signed (HMAC-SHA256 over method, path, time, nonce and the
    body's SHA-256 — ai_node.signature() is the other half);
  * the same opener rules (no env proxy, no redirects, caps, deadlines).
The node's base URL is accepted ONLY when it equals the configured one;
validate_url() stays loopback-only for everything else.
"""
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

DEFAULT_URL = 'http://127.0.0.1:11434'
_LINE_MAX = 65536                 # one NDJSON line
_TAGS_MAX = 1024 * 1024           # /api/tags body
_MODEL_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,199}$')
_INSTALL_PATHS = ('/usr/local/bin/ollama', '/usr/bin/ollama', '/bin/ollama')


class OllamaError(Exception):
    """A failure with a short, content-free code ('http_500', 'bad_json'…).
    `detail` = Ollama's own error text when it sent one (printable, ≤ 300
    chars). Callers show it only where it can't carry document text (model
    pulls — e.g. "pull model manifest: file does not exist")."""
    def __init__(self, code, detail=''):
        super().__init__(code)
        self.code = code
        self.detail = re.sub(r'[^\x20-\x7e]', ' ', str(detail or ''))[:300].strip()


class OllamaUnavailable(OllamaError):
    """Nothing was delivered: Ollama isn't listening / didn't answer the connect."""


class OllamaTimeout(OllamaError):
    pass


class OllamaTooLarge(OllamaError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):   # noqa: D401
        return None               # urllib then raises HTTPError for the 3xx


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


# ── AI node: pinned HTTPS + signed requests (3.61.0) ──────────────────────────

class _PinMismatch(OSError):
    """The node's certificate is not the pinned one (raised BEFORE sending)."""


class _PinnedConnection(http.client.HTTPSConnection):
    pin = b''

    def connect(self):
        super().connect()
        der = self.sock.getpeercert(binary_form=True)
        if not der or not hmac.compare_digest(hashlib.sha256(der).digest(), self.pin):
            try:
                self.sock.close()
            finally:
                self.sock = None
            raise _PinMismatch('cert_mismatch')


class _PinnedHandler(urllib.request.HTTPSHandler):
    def __init__(self, pin):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False          # identity = the pinned fingerprint
        ctx.verify_mode = ssl.CERT_NONE     # (checked in _PinnedConnection.connect)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        super().__init__(context=ctx)
        self._pin = pin

    def https_open(self, req):
        pin = self._pin

        def conn(host, **kw):
            c = _PinnedConnection(host, **kw)
            c.pin = pin
            return c
        return self.do_open(conn, req, context=self._context)


_NODE_LOCK = threading.Lock()
_NODE = {'key': None, 'base': None, 'secret': b'', 'opener': None}
_FP_RE = re.compile(r'^[0-9a-f]{64}$')


def normalize_fingerprint(fp):
    """'AB:CD:…' / 'abcd…' → 64 lower-case hex chars, or ''."""
    v = re.sub(r'[\s:]', '', str(fp or '')).lower()
    return v if _FP_RE.match(v) else ''


def _parse_base(url, schemes):
    """The structural checks validate_url and validate_node_url share, on a
    stripped URL: (err, scheme, host, port). err is None or one of 'url'
    (unparseable), 'scheme', 'userinfo', 'path'; host is lower-case ('' when
    absent), port None when not given. Each caller maps err to its own
    message and applies its own host rule, port check and default port."""
    try:
        p = urlparse(url)
        port = p.port
    except ValueError:
        return 'url', None, '', None
    if p.scheme not in schemes:
        return 'scheme', None, '', None
    if p.username or p.password or '@' in (p.netloc or ''):
        return 'userinfo', None, '', None
    if p.query or p.fragment or p.params or (p.path not in ('', '/')):
        return 'path', None, '', None
    return None, p.scheme, (p.hostname or '').lower(), port


def _base_url(scheme, host, port):
    h = f'[{host}]' if ':' in host else host
    return f'{scheme}://{h}:{port}'


def validate_node_url(url):
    """(ok, message, normalized_base) for AI_NODE_URL: https://host:port."""
    if not isinstance(url, str) or not url.strip() or len(url) > 200:
        return False, 'AI_NODE_URL is empty.', None
    err, scheme, host, port = _parse_base(url.strip(), ('https',))
    if err:
        return False, {'url': 'AI_NODE_URL is not a valid URL.',
                       'scheme': 'AI_NODE_URL must start with https://.',
                       'userinfo': 'AI_NODE_URL may not contain a user name or password.',
                       'path': 'AI_NODE_URL is just https://address:port (no path).'}[err], None
    if not host:
        return False, 'AI_NODE_URL has no address.', None
    if port is not None and not 1 <= port <= 65535:
        return False, 'AI_NODE_URL has an invalid port.', None
    return True, '', _base_url(scheme, host, port or 443)


def make_node(url, secret, fingerprint):
    """(ok, message, cfg) — a node configuration WITHOUT installing it (used
    by set_node, and by Settings → AI's "Test node" for unsaved values: pass
    cfg as `node=` to tags / version / probe)."""
    ok, msg, base = validate_node_url(url)
    if not ok:
        return False, msg, None
    if not isinstance(secret, str) or len(secret.strip()) < 32:
        return False, 'The AI node secret must be at least 32 characters.', None
    fp = normalize_fingerprint(fingerprint)
    if not fp:
        return False, 'The certificate fingerprint must be the 64-hex-digit SHA-256 fingerprint.', None
    key = (base, hashlib.sha256(secret.strip().encode()).hexdigest(), fp)
    return True, '', {'key': key, 'base': base, 'secret': secret.strip().encode(),
                      'opener': urllib.request.build_opener(
                          urllib.request.ProxyHandler({}), _NoRedirect,
                          _PinnedHandler(bytes.fromhex(fp)))}


def set_node(url, secret, fingerprint):
    """Configure (or with url=None clear) the AI node. (ok, message)."""
    if not url:
        with _NODE_LOCK:
            _NODE.update(key=None, base=None, secret=b'', opener=None)
        return True, ''
    ok, msg, base = validate_node_url(url)
    if not ok:
        return False, msg
    fp = normalize_fingerprint(fingerprint)
    key = (base, hashlib.sha256(str(secret or '').strip().encode()).hexdigest(), fp)
    with _NODE_LOCK:
        if _NODE['key'] == key and _NODE['opener'] is not None:
            return True, ''            # unchanged: keep the opener (no rebuild per call)
    ok, msg, cfg = make_node(url, secret, fingerprint)
    if not ok:
        return False, msg
    with _NODE_LOCK:
        _NODE.update(cfg)
    return True, ''


def node_base():
    return _NODE['base']


def is_node(base):
    return bool(base) and base == _NODE['base']


def _node_headers(secret, method, path, body):
    ts = str(int(time.time()))
    nonce = secrets.token_hex(16)
    msg = '\n'.join((method, path, ts, nonce, hashlib.sha256(body or b'').hexdigest())).encode()
    return {'X-321-Node-Time': ts, 'X-321-Node-Nonce': nonce,
            'X-321-Node-Sig': hmac.new(secret, msg, hashlib.sha256).hexdigest()}


# ── URL / model validation ────────────────────────────────────────────────────

def _is_loopback_literal(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_url(url):
    """(ok, message, normalized_base). Localhost only — Ollama has no auth."""
    if not isinstance(url, str):
        return False, 'The Ollama URL must be text.', None
    url = url.strip()
    if not url or len(url) > 200:
        return False, 'Enter an Ollama URL such as http://127.0.0.1:11434.', None
    err, scheme, host, port = _parse_base(url, ('http', 'https'))
    if err:
        return False, {'url': 'That is not a valid URL.',
                       'scheme': 'The Ollama URL must start with http:// or https://.',
                       'userinfo': 'The Ollama URL may not contain a user name or password.',
                       'path': 'The Ollama URL is just the address and port (no path).'}[err], None
    if host != 'localhost' and not _is_loopback_literal(host):
        return False, ('Ollama is reached on this server only (it has no password): '
                       'use localhost, 127.0.0.1 or [::1].'), None
    if port is not None and not (1 <= port <= 65535):
        return False, 'The port must be 1–65535.', None
    return True, '', _base_url(scheme, host, port or (443 if scheme == 'https' else 80))


def valid_model(name):
    return isinstance(name, str) and bool(_MODEL_RE.match(name.strip()))


def model_matches(model, names):
    """True when `model` is among the installed names ('llama3.2' matches
    'llama3.2:latest'; a tagged name must match exactly)."""
    model = (model or '').strip()
    if not model:
        return False
    for n in names or ():
        if n == model:
            return True
        if ':' not in model and n.split(':', 1)[0] == model and n.endswith(':latest'):
            return True
    return False


def installed():
    """Is the ollama binary on this machine? (PATH, then the usual places —
    a systemd service's PATH may not include /usr/local/bin.)"""
    if shutil.which('ollama'):
        return True
    return any(os.path.isfile(p) and os.access(p, os.X_OK) for p in _INSTALL_PATHS)


# ── HTTP ──────────────────────────────────────────────────────────────────────

def _check_host(base):
    """Every address the host resolves to must be loopback."""
    host = urlparse(base).hostname or ''
    if _is_loopback_literal(host):
        return
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise OllamaUnavailable('dns')
    addrs = {i[4][0].split('%', 1)[0] for i in infos}
    if not addrs or not all(_is_loopback_literal(a) for a in addrs):
        raise OllamaError('not_loopback')


def _open(base, path, payload=None, timeout=5.0, read_timeout=None, node=None):
    """Open a request. `timeout` covers the connect AND the wait for the
    response headers (Ollama sends none until the model is loaded, the prompt
    evaluated, or a queued request got a runner); `read_timeout`, when given,
    then applies to each later read of the stream.

    OllamaUnavailable ('unreachable') = nothing was delivered (refused /
    connect or send failed). A timeout AFTER the request went out is an
    OllamaTimeout ('first_byte'); a reset after it went out is 'reset'."""
    if node is None:
        with _NODE_LOCK:
            node = dict(_NODE) if is_node(base) else None
    if node and path in ('/api/chat', '/api/load') and isinstance(payload, dict):
        # The node stops waiting for a slot / the first byte when we do, so a
        # call we gave up on never holds its model (ai_node.py reads this
        # from the signed body; Ollama never sees it).
        payload = dict(payload, node_first_byte_s=max(1, int(float(timeout))))
    data = json.dumps(payload).encode() if payload is not None else None
    method = 'POST' if data else 'GET'
    headers = {'Content-Type': 'application/json', 'User-Agent': '321Theater'}
    if node:
        norm, opener = node['base'], node['opener']
        headers.update(_node_headers(node['secret'], method, path, data))
    else:
        ok, _m, norm = validate_url(base)
        if not ok:
            raise OllamaError('bad_url')
        _check_host(norm)
        opener = _OPENER
    req = urllib.request.Request(norm + path, data=data, method=method, headers=headers)
    try:
        resp = opener.open(req, timeout=max(0.5, float(timeout)))
    except urllib.error.HTTPError as e:
        try:
            e.close()
        except Exception:
            pass
        if 300 <= e.code < 400:
            raise OllamaError('redirect')
        code = ''
        try:
            code = (e.headers.get('X-321-Node-Error') or '') if node else ''
        except Exception:
            pass
        code = re.sub(r'[^a-z0-9_]', '', code.lower())[:40]
        if node and code in ('ollama_unreachable', 'node_busy'):
            # the node answered, but the MODEL never got the request
            raise OllamaUnavailable(code)
        if code:
            raise OllamaError('node_' + code if not code.startswith('node_') else code)
        if e.code == 404:
            raise OllamaError('not_found')
        raise OllamaError(f'http_{e.code}')
    except urllib.error.URLError as e:
        if isinstance(getattr(e, 'reason', None), _PinMismatch):
            raise OllamaUnavailable('cert_mismatch')
        # urllib wraps every connect / send failure (refused, connect
        # timeout): nothing was delivered
        raise OllamaUnavailable('unreachable')
    except (socket.timeout, TimeoutError):
        # raised bare by getresponse(): the request went out, Ollama is busy
        # (loading the model / queued) and did not answer in time
        raise OllamaTimeout('first_byte')
    except (ConnectionError, OSError):
        raise OllamaError('reset')
    if read_timeout is not None:
        try:
            resp.fp.raw._sock.settimeout(max(0.5, float(read_timeout)))
        except Exception:
            pass                  # reads keep `timeout`; the deadline still applies
    return resp


def _read_capped(resp, cap):
    try:
        data = resp.read(cap + 1)
    except (socket.timeout, TimeoutError):
        raise OllamaTimeout('read_timeout')
    except (OSError, http.client.HTTPException):
        raise OllamaError('reset')
    if len(data) > cap:
        raise OllamaTooLarge('too_large')
    return data


def version(base, timeout=3.0, node=None):
    with _open(base, '/api/version', timeout=timeout, node=node) as r:
        try:
            v = json.loads(_read_capped(r, 4096) or b'{}').get('version')
        except (ValueError, AttributeError):
            raise OllamaError('bad_json')
    return str(v)[:40] if v else ''


def tags(base, timeout=4.0, node=None, meta=None):
    """Installed model names (≤100, each ≤100 chars). From an AI node,
    `meta` (a dict) is filled with its allow-list and host name."""
    with _open(base, '/api/tags', timeout=timeout, node=node) as r:
        try:
            body = json.loads(_read_capped(r, _TAGS_MAX) or b'{}')
        except ValueError:
            raise OllamaError('bad_json')
    if meta is not None and isinstance(body, dict) and isinstance(body.get('node'), dict):
        nb = body['node']
        al = nb.get('allowed')
        meta['allowed'] = [a for a in al if isinstance(a, str) and valid_model(a)][:50] \
            if isinstance(al, list) else None
        h = nb.get('host')
        meta['host'] = re.sub(r'[^A-Za-z0-9._-]', '', h)[:64] if isinstance(h, str) else ''
        mc = nb.get('max_ctx')
        meta['max_ctx'] = mc if isinstance(mc, int) and not isinstance(mc, bool) and mc > 0 else None
        nv = nb.get('version')
        # the node script's own protocol version (ai_node.VERSION) — shown on
        # Settings → Cluster beside the node's host
        meta['node_version'] = re.sub(r'[^A-Za-z0-9._-]', '', str(nv))[:16] \
            if isinstance(nv, (str, int)) and not isinstance(nv, bool) else ''
    out = []
    for m in (body.get('models') if isinstance(body, dict) else None) or []:
        n = m.get('name') if isinstance(m, dict) else None
        if isinstance(n, str) and n and len(n) <= 100:
            out.append(n)
        if len(out) >= 100:
            break
    return out


_SHOW_CACHE = {}          # (base, model) -> (context_length, at); /api/show is big


def model_context(base, model, timeout=15.0, node=None):
    """The model's own maximum context length in tokens (Ollama /api/show
    model_info '<arch>.context_length'), or None when unknown (an older
    node without /api/show, or no such key). Cached for an hour per (base,
    model). Raises nothing."""
    key = (base, model)
    hit = _SHOW_CACHE.get(key)
    if hit and time.monotonic() - hit[1] < 3600:
        return hit[0]
    n = None
    try:
        with _open(base, '/api/show', {'model': model}, timeout=timeout, node=node) as r:
            body = json.loads(_read_capped(r, 16 * 1024 * 1024) or b'{}')
        if isinstance(body, dict):
            if isinstance(body.get('context_length'), int):          # the AI node's answer
                n = body['context_length']
            info = body.get('model_info')
            if isinstance(info, dict):                                # a local Ollama's
                for k, v in info.items():
                    if str(k).endswith('.context_length') and isinstance(v, int) and not isinstance(v, bool):
                        n = max(n or 0, v)
        n = n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else None
    except Exception:
        n = None
    # A failure is remembered for a minute only (the next probe retries):
    # caching it for an hour pinned this worker to the fallback window while
    # its siblings used the real one, and Ollama reloads on every change.
    _SHOW_CACHE[key] = (n, time.monotonic() if n else time.monotonic() - 3600 + 60)
    return n


def ps(base, timeout=4.0, node=None):
    """Models loaded in memory now: [{name, size_vram, expires_at}] (≤50).
    Works on a local Ollama and on the AI node (3.61.1)."""
    with _open(base, '/api/ps', timeout=timeout, node=node) as r:
        try:
            body = json.loads(_read_capped(r, _TAGS_MAX) or b'{}')
        except ValueError:
            raise OllamaError('bad_json')
    out = []
    for m in (body.get('models') if isinstance(body, dict) else None) or []:
        if not isinstance(m, dict):
            continue
        n = m.get('name')
        if isinstance(n, str) and n and len(n) <= 100:
            v = m.get('size_vram')
            e = m.get('expires_at')
            out.append({'name': n,
                        'size_vram': v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0,
                        'expires_at': e[:40] if isinstance(e, str) else ''})
        if len(out) >= 50:
            break
    return out


def load(base, model, timeout=600.0, node=None, num_ctx=None):
    """Load (warm up) `model` so the next call doesn't wait for it. On the
    AI node: POST /api/load; on a local Ollama: an empty chat (Ollama's own
    way to load a model). Raises OllamaError on failure."""
    if not valid_model(model):
        raise OllamaError('bad_model')
    is_n = bool(node) or is_node(base)
    path = '/api/load' if is_n else '/api/chat'
    payload = {'model': model} if is_n else {'model': model, 'messages': [], 'stream': False}
    if num_ctx:
        if is_n:
            payload['num_ctx'] = int(num_ctx)
        else:
            payload['options'] = {'num_ctx': int(num_ctx)}
    with _open(base, path, payload, timeout=timeout, node=node) as r:
        _read_capped(r, 65536)
    return True


def probe(base, model, node=None):
    """This machine's Ollama (or the AI node: `base` = the installed node, or
    an explicit `node` cfg from make_node): {installed, running, version,
    models, has_model, err (code only), ms, checked}. Never raises."""
    t0 = time.monotonic()
    st = {'installed': False if (node or is_node(base)) else installed(), 'running': False,
          'version': '', 'models': [], 'has_model': False, 'err': '', 'ms': None,
          'checked': time.time()}
    try:
        meta = {}
        names = tags(base, node=node, meta=meta)
        if node or is_node(base):
            st['allowed'] = meta.get('allowed')     # None = unknown; [] = any model (no pulls)
            st['node_host'] = meta.get('host') or ''
            st['node_version'] = meta.get('node_version') or ''
        st['running'] = True
        st['models'] = names[:50]
        st['has_model'] = model_matches(model, names)
        try:
            loaded = ps(base, node=node)
            # Every model loaded there NOW (3.96.0) — the Cluster page shows
            # what really runs on the node, not only the configured model.
            st['running_models'] = [m['name'] for m in loaded][:8]
            hit = next((m for m in loaded if model_matches(model, [m['name']])), None)
            st['loaded'] = bool(hit)
            st['loaded_until'] = hit['expires_at'] if hit else ''
            st['loaded_vram'] = hit['size_vram'] if hit else 0
        except OllamaError:
            st['loaded'] = None          # unknown (an older node without /api/ps)
        try:
            st['version'] = version(base, node=node)
        except OllamaError:
            pass
        if node or is_node(base):
            st['max_ctx'] = meta.get('max_ctx')
        if st['has_model']:
            st['ctx'] = model_context(base, model, node=node)
        if st['running']:
            st['installed'] = True    # it answers, so it is installed (maybe a container)
    except OllamaError as e:
        st['err'] = e.code
    except Exception as e:            # never raise from a probe
        st['err'] = type(e).__name__
    st['ms'] = int((time.monotonic() - t0) * 1000)
    return st


def _iter_lines(resp, deadline, max_bytes, should_cancel=None):
    total = 0
    while True:
        if time.monotonic() > deadline:
            raise OllamaTimeout('deadline')
        if should_cancel and should_cancel():
            raise OllamaError('cancelled')
        try:
            line = resp.readline(_LINE_MAX + 1)
        except (socket.timeout, TimeoutError):
            raise OllamaTimeout('read_timeout')
        except (OSError, http.client.HTTPException):
            raise OllamaError('reset')      # the caller falls back for this call only
        if not line:
            return
        if len(line) > _LINE_MAX:
            raise OllamaTooLarge('line_too_large')
        total += len(line)
        if total > max_bytes:
            raise OllamaTooLarge('too_large')
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            raise OllamaError('bad_stream')
        if not isinstance(obj, dict):
            raise OllamaError('bad_stream')
        if obj.get('error'):
            raise OllamaError('ollama_error', obj.get('error'))
        yield obj


def answer_tokens(max_bytes):
    """num_predict for an answer allowed max_bytes characters: a quarter of
    the byte cap in tokens (65 536 -> 4096 tokens, ~16 KB of JSON - several
    times any real answer), at most 8192. Kept modest because it is also
    reserved inside the context window."""
    return int(max(512, min(8192, int(max_bytes) // 16)))


def chat(base, model, messages, *, fmt='json', options=None, deadline_s=180.0,
         max_bytes=262144, read_timeout=60.0, first_byte_s=None, should_cancel=None, num_ctx=None):
    """Stream /api/chat and return the concatenated answer text. The first
    byte may take up to `first_byte_s` (default: the whole deadline — a cold
    model load or a queued request answers late); after that each read waits
    ≤ read_timeout and the overall deadline is enforced between chunks."""
    if not valid_model(model):
        raise OllamaError('bad_model')
    # num_ctx: the caller's ONE fixed window per target (ai_module.window_for,
    # 3.66.7 - Ollama reloads a model whenever it changes); 32768 if none.
    opts = {'temperature': 0.2, 'num_ctx': int(num_ctx) if num_ctx else 32768,
            # Stop a runaway answer at the token level (3.66.6): a model that
            # loses the thread can stream for minutes before max_bytes trips.
            'num_predict': answer_tokens(max_bytes)}
    opts.update(options or {})
    # think: false (3.70.0). A thinking model (gemma4, qwen3…) otherwise
    # spends num_predict on hidden reasoning before the first answer byte:
    # a 12-comment answer then stopped at the token cap ("too_large") and the
    # calls ran so long the guest review kept stopping early. Every prompt
    # here asks for plain JSON. Ollama refuses only think: TRUE on a model
    # without thinking; false is accepted (and ignored by older versions).
    payload = {'model': model, 'messages': messages, 'stream': True, 'options': opts,
               'think': False}
    if fmt:
        payload['format'] = fmt
    deadline = time.monotonic() + float(deadline_s)
    ttfb = float(deadline_s) if first_byte_s is None else min(float(first_byte_s), float(deadline_s))
    resp = _open(base, '/api/chat', payload, timeout=ttfb,
                 read_timeout=min(float(read_timeout), float(deadline_s)))
    out = []
    size = 0
    saw_done = False
    with resp:
        for obj in _iter_lines(resp, deadline, max_bytes * 4, should_cancel):
            piece = (obj.get('message') or {}).get('content') or ''
            if piece:
                size += len(piece)
                if size > max_bytes:
                    raise OllamaTooLarge('too_large')
                out.append(piece)
            if obj.get('done'):
                saw_done = True
                if obj.get('done_reason') == 'length':
                    # Stopped by num_predict: the answer ran on past its
                    # cap - report it as too long, never as a complete
                    # (half-JSON) answer that then reads as bad_json.
                    raise OllamaTooLarge('too_large')
                break
    if not saw_done:
        # A stream cut short (node / Ollama died, connection reset without a
        # TLS close) must not pass as a complete answer.
        raise OllamaError('truncated')
    return ''.join(out)


def pull(base, model, progress=None, *, deadline_s=3 * 3600.0, read_timeout=120.0,
         should_cancel=None):
    """Stream /api/pull. progress(status, completed, total) is called for
    each update. Returns the last status ('success' when done)."""
    if not valid_model(model):
        raise OllamaError('bad_model')
    deadline = time.monotonic() + float(deadline_s)
    resp = _open(base, '/api/pull', {'model': model, 'stream': True}, timeout=read_timeout)
    last = ''
    with resp:
        for obj in _iter_lines(resp, deadline, 64 * 1024 * 1024, should_cancel):
            st = str(obj.get('status') or '')[:80]
            last = st or last
            if progress:
                def _n(v):
                    try:
                        return max(0, int(v))
                    except (TypeError, ValueError):
                        return 0
                progress(st, _n(obj.get('completed')), _n(obj.get('total')))
    return last
