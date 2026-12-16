#!/usr/bin/env python3
"""3·2·1→Theater AI node (3.61.0) — runs the AI model for the cluster.

A dedicated GPU box runs Ollama, bound to 127.0.0.1, and this small service
in front of it. The 321Theater app servers keep ALL the database work: they
claim AI jobs from the queue, build the prompt, and send only the model call
here. This box holds NO database login, no S3 keys and no 321Theater code,
and keeps nothing it is sent.

Python standard library only. Configuration comes from the environment
(systemd EnvironmentFile=/etc/321ai-node/node.env, see node.env.example):

  NODE_LISTEN          host:port to listen on            (0.0.0.0:11500)
  NODE_SECRET          shared secret, ≥ 32 characters     (required)
  NODE_CERT / NODE_KEY TLS certificate + key (PEM)        (/etc/321ai-node/node.crt|.key)
  NODE_OLLAMA_URL      the local Ollama, loopback only    (http://127.0.0.1:11434)
  NODE_MODELS          models allowed, comma-separated. Empty: chat with any
                       installed model, pulls refused. Set: chat AND pull
                       only these.
  NODE_ALLOW_IPS       app servers allowed to connect (IPs / CIDRs, comma-
                       separated). REQUIRED: empty = the node won't start.
  NODE_MAX_CONCURRENT  model calls at once                 (2)
  NODE_QUEUE_S         how long a call may wait for a free slot (600)
  NODE_MAX_CTX         largest num_ctx a caller may ask for (32768)

Security model:
  * HTTPS only. The app servers pin this certificate by its SHA-256
    fingerprint (AI_NODE_CERT_SHA256 in their .env), so no CA is involved
    and nothing is sent to a box that isn't this one.
  * Every request carries an HMAC-SHA256 signature over method, path,
    timestamp, nonce and the SHA-256 of the body (X-321-Node-* headers):
    ±60 s clock window, each nonce accepted once. Unsigned / wrong → 401.
  * Only seven routes, mirroring the parts of Ollama's API the app uses:
    GET /api/version, GET /api/tags, GET /api/ps (what is loaded),
    POST /api/chat, POST /api/pull, POST /api/load (warm up a model —
    an empty chat at the caller's num_ctx, allowed models only),
    POST /api/show (3.66.7: ONLY the model's context length, allowed
    models only).
    Ollama's delete / create / copy / push / generate / embed are not
    reachable. Chat bodies are rebuilt from an allow-list (roles, content,
    format json, a few clamped options); pulls only for NODE_MODELS.
  * Connections: ≤ 32 at once, ≤ 8 per address, and PRE_AUTH_S (15 s) from
    accept to a valid signature (a trickling client is cut off). A chat
    call waits for a slot / the first byte no longer than the caller does
    (node_first_byte_s in the signed body).
  * Logs carry method, path, status, time, client IP and an error code —
    never a prompt, an answer or a model's output.
"""
import hashlib
import hmac
import http.server
import ipaddress
import json
import logging
import os
import re
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

VERSION = '3'      # 2 (3.66.7): /api/show, max_ctx in tags, load takes num_ctx; 3 (3.70.0): chat passes think
SIG_WINDOW_S = 60
NONCE_TTL_S = 2 * SIG_WINDOW_S + 10
BODY_MAX = 2 * 1024 * 1024
CONN_MAX = 32
CONN_PER_IP = 8          # one address can't take every connection slot
PRE_AUTH_S = 15          # accept → a valid signature, at most (TLS + headers + body)
FIRST_BYTE_MAX_S = 900   # the caller's own first-byte budget (signed body) is used when smaller
FIRST_BYTE_MIN_S = 10
REFUSED_LOG_EVERY_S = 60
_LINE_MAX = 65536

log = logging.getLogger('321ai-node')
_HEX64 = re.compile(r'[0-9a-f]{64}')
_PRINTABLE = re.compile(r'[^\x21-\x7e]')


class _Deadline:
    """Cuts a connection that hasn't authenticated in time. It holds its OWN
    dup of the socket (ssl.wrap_socket detaches the original object), so
    shutting it ends a TLS handshake or a read in progress, and the fd it
    acts on can never be one the kernel has reused for another connection:
    it is closed only by cancel(), under the lock."""

    def __init__(self, raw, seconds):
        self._lock = threading.Lock()
        self._sock = socket.socket(fileno=os.dup(raw.fileno()))
        self._timer = threading.Timer(seconds, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self):
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def cancel(self):
        self._timer.cancel()
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None


class ConfigError(Exception):
    pass


def _env(k, default=''):
    return (os.environ.get(k) or default).strip()


def _loopback_url(url):
    p = urlparse(url)
    host = (p.hostname or '').lower()
    if p.scheme != 'http' or p.path not in ('', '/') or p.query or p.username:
        return False
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def load_config():
    secret = _env('NODE_SECRET')
    if len(secret) < 32:
        raise ConfigError('NODE_SECRET must be at least 32 characters')
    listen = _env('NODE_LISTEN', '0.0.0.0:11500')
    host, _, port = listen.rpartition(':')
    try:
        port = int(port)
        assert 1 <= port <= 65535
    except (ValueError, AssertionError):
        raise ConfigError('NODE_LISTEN must be host:port')
    ollama = _env('NODE_OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
    if not _loopback_url(ollama):
        raise ConfigError('NODE_OLLAMA_URL must be http://127.0.0.1:<port> (Ollama has no password)')
    nets = []
    if not _env('NODE_ALLOW_IPS'):
        # Without it any LAN host can hold every connection slot (no secret
        # needed for that) and lock the app servers out.
        raise ConfigError('NODE_ALLOW_IPS is required: list the app servers\' IPs / CIDRs')
    for part in _env('NODE_ALLOW_IPS').split(','):
        part = part.strip()
        if part:
            try:
                nets.append(ipaddress.ip_network(part, strict=False))
            except ValueError:
                raise ConfigError(f'NODE_ALLOW_IPS: not an IP or CIDR: {part[:60]}')

    def _int(k, d, lo, hi):
        try:
            return max(lo, min(hi, int(_env(k, str(d)))))
        except ValueError:
            raise ConfigError(f'{k} must be a number')
    return {
        'secret': secret.encode(), 'host': host.strip('[]') or '0.0.0.0', 'port': port,
        'cert': _env('NODE_CERT', '/etc/321ai-node/node.crt'),
        'key': _env('NODE_KEY', '/etc/321ai-node/node.key'),
        'ollama': ollama, 'allow': nets,
        'models': [m.strip() for m in _env('NODE_MODELS').split(',') if m.strip()],
        'max_concurrent': _int('NODE_MAX_CONCURRENT', 2, 1, 16),
        'queue_s': _int('NODE_QUEUE_S', 600, 1, 3600),
        'max_ctx': _int('NODE_MAX_CTX', 32768, 2048, 262144),
    }


# ── request signing (the app side is ollama_client._node_headers) ─────────────

def signature(secret, method, path, ts, nonce, body):
    msg = '\n'.join((method.upper(), path, str(ts), nonce,
                     hashlib.sha256(body or b'').hexdigest())).encode()
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


class NonceCache:
    def __init__(self, cap=20000):
        self._seen = {}
        self._lock = threading.Lock()
        self._cap = cap

    def add(self, nonce, now):
        """True when the nonce is new (and is now remembered)."""
        with self._lock:
            if len(self._seen) > self._cap // 2:
                for k in [k for k, exp in self._seen.items() if exp < now]:
                    del self._seen[k]
            if nonce in self._seen or len(self._seen) >= self._cap:
                return False
            self._seen[nonce] = now + NONCE_TTL_S
            return True


def model_allowed(name, allowed):
    """'llama3.2' allows 'llama3.2' and 'llama3.2:latest'."""
    if not allowed:
        return True
    for a in allowed:
        if name == a or (':' not in a and name == a + ':latest') or \
                (':' not in name and a == name + ':latest'):
            return True
    return False


_MODEL_OK = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:/+-')


def _valid_model(m):
    return isinstance(m, str) and 0 < len(m) <= 200 and m[0].isalnum() and set(m) <= _MODEL_OK


def clean_chat(body, cfg):
    """The /api/chat body Ollama gets: rebuilt from an allow-list. Raises
    ValueError(code) on anything else."""
    if not isinstance(body, dict):
        raise ValueError('bad_body')
    model = body.get('model')
    if not _valid_model(model):
        raise ValueError('bad_model')
    if not model_allowed(model, cfg['models']):
        raise ValueError('model_not_allowed')
    msgs = body.get('messages')
    if not isinstance(msgs, list) or not 0 < len(msgs) <= 50:
        raise ValueError('bad_messages')
    out = []
    for m in msgs:
        if not isinstance(m, dict) or m.get('role') not in ('system', 'user', 'assistant') \
                or not isinstance(m.get('content'), str):
            raise ValueError('bad_messages')
        out.append({'role': m['role'], 'content': m['content']})
    opts_in = body.get('options') if isinstance(body.get('options'), dict) else {}
    opts = {}
    for k, lo, hi, typ in (('temperature', 0.0, 2.0, float), ('top_p', 0.0, 1.0, float),
                           ('num_ctx', 512, cfg['max_ctx'], int), ('seed', 0, 2 ** 31 - 1, int),
                           ('num_predict', 1, 32768, int)):
        v = opts_in.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        opts[k] = typ(max(lo, min(hi, v)))
    payload = {'model': model, 'messages': out, 'stream': True, 'options': opts}
    if body.get('format') == 'json':
        payload['format'] = 'json'
    if isinstance(body.get('think'), bool):
        payload['think'] = body['think']     # 3: thinking on/off, a bool only
    return payload


# ── upstream (the local Ollama) ───────────────────────────────────────────────

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


class Upstream(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def ollama_open(cfg, path, payload=None, timeout=10.0):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(cfg['ollama'] + path, data=data,
                                 method='POST' if data else 'GET',
                                 headers={'Content-Type': 'application/json',
                                          'User-Agent': '321ai-node'})
    try:
        return _OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        try:
            e.close()
        except Exception:
            pass
        raise Upstream(502, f'ollama_http_{e.code}')
    except urllib.error.URLError:
        # Ollama never got the request: the app treats this as "unavailable"
        raise Upstream(503, 'ollama_unreachable')
    except (socket.timeout, TimeoutError):
        raise Upstream(504, 'ollama_timeout')
    except OSError:
        raise Upstream(502, 'ollama_reset')


# ── HTTP server ───────────────────────────────────────────────────────────────

class Handler(http.server.BaseHTTPRequestHandler):
    server_version = '321ai-node/' + VERSION
    sys_version = ''
    protocol_version = 'HTTP/1.0'          # one request per connection; body ends at close

    def setup(self):
        raw = self.request
        raw.settimeout(30)
        # The socket timeout restarts on every byte, so a trickling client
        # could hold a slot for ever: one overall deadline until the request
        # is authenticated (cancelled in _auth), enforced by shutting the
        # raw socket, which also ends a handshake or a read in progress.
        self._authed = False
        self._deadline = _Deadline(raw, PRE_AUTH_S)
        try:
            self.request = self.server.tls.wrap_socket(raw, server_side=True)
            super().setup()
        except BaseException:
            self._deadline.cancel()        # finish() never runs after a failed setup()
            raise

    def finish(self):
        try:
            self._deadline.cancel()
        except AttributeError:
            pass
        try:
            super().finish()
        finally:
            try:
                self.request.close()       # the TLS socket (setup() replaced the raw one)
            except OSError:
                pass

    def log_message(self, fmt, *args):     # the stdlib access log: replaced by _done()
        pass

    def _done(self, status, code=''):
        log.info('%s %s %s %dms ip=%s%s', self.command,
                 _PRINTABLE.sub('?', self.path.split('?', 1)[0][:40]), status,
                 int((time.monotonic() - self._t0) * 1000), self.client_address[0],
                 f' code={code}' if code else '')

    def _json(self, status, obj, code=''):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        if code:
            self.send_header('X-321-Node-Error', code)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass
        self._done(status, code)

    def _err(self, status, code):
        self._json(status, {'error': code}, code)

    def _auth(self, body):
        h = self.headers
        ts, nonce, sig = h.get('X-321-Node-Time', ''), h.get('X-321-Node-Nonce', ''), \
            h.get('X-321-Node-Sig', '')
        try:
            t = int(ts)
        except ValueError:
            return False
        now = time.time()
        if abs(now - t) > SIG_WINDOW_S or not (16 <= len(nonce) <= 64) or not nonce.isalnum():
            return False
        if not _HEX64.fullmatch(sig):
            return False
        want = signature(self.server.cfg['secret'], self.command, self.path, t, nonce, body)
        if not hmac.compare_digest(want.encode(), sig.encode('ascii')):
            return False
        if not self.server.nonces.add(nonce, now):  # only a VALID request spends a nonce
            return False
        self._deadline.cancel()
        self._authed = True
        return True

    def _body(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            return None
        if n < 0 or n > BODY_MAX:
            return None
        return self.rfile.read(n) if n else b''

    def do_GET(self):
        self._t0 = time.monotonic()
        if self.path not in ('/api/version', '/api/tags', '/api/ps'):
            return self._err(404, 'not_found')
        if not self._auth(b''):
            return self._err(401, 'unauthorized')
        try:
            with ollama_open(self.server.cfg, self.path, timeout=10) as r:
                data = r.read(1024 * 1024 + 1)
        except Upstream as e:
            return self._err(e.status, e.code)
        if len(data) > 1024 * 1024:
            return self._err(502, 'too_large')
        try:
            obj = json.loads(data or b'{}')
        except ValueError:
            return self._err(502, 'bad_json')
        if self.path == '/api/tags':
            names = []
            for m in (obj.get('models') if isinstance(obj, dict) else None) or []:
                n = m.get('name') if isinstance(m, dict) else None
                if isinstance(n, str) and n and len(n) <= 100:
                    names.append({'name': n})
            obj = {'models': names[:100], 'node': {'version': VERSION,
                                                   'allowed': self.server.cfg['models'][:50],
                                                   # the largest num_ctx this node grants (3.66.7)
                                                   'max_ctx': self.server.cfg['max_ctx'],
                                                   # shown in Settings → AI (3.61.3)
                                                   'host': _PRINTABLE.sub('', socket.gethostname())[:64]}}
        elif self.path == '/api/ps':
            # Which models are loaded in memory right now, and until when —
            # names, sizes and the unload time only (3.61.1).
            loaded = []
            for m in (obj.get('models') if isinstance(obj, dict) else None) or []:
                if not isinstance(m, dict):
                    continue
                n = m.get('name')
                if not (isinstance(n, str) and n and len(n) <= 100):
                    continue
                def _int(v):
                    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
                exp = m.get('expires_at')
                loaded.append({'name': n, 'size': _int(m.get('size')),
                               'size_vram': _int(m.get('size_vram')),
                               'expires_at': exp[:40] if isinstance(exp, str) else ''})
            obj = {'models': loaded[:50]}
        else:
            obj = {'version': str((obj or {}).get('version') or '')[:40]}
        self._json(200, obj)

    @staticmethod
    def _req_model(req, cfg, require_list=False):
        """(model, None) or (None, (status, code)) for a body naming one
        model. require_list: refuse while NODE_MODELS is empty (pull)."""
        m = req.get('model') if isinstance(req, dict) else None
        if not _valid_model(m):
            return None, (400, 'bad_model')
        if (require_list and not cfg['models']) or not model_allowed(m, cfg['models']):
            return None, (403, 'model_not_allowed')
        return m, None

    @staticmethod
    def _first_byte_budget(req, default, cap):
        """The caller's own first-byte budget from the SIGNED body
        (node_first_byte_s), clamped to [FIRST_BYTE_MIN_S, cap]."""
        want = req.get('node_first_byte_s')
        if isinstance(want, (int, float)) and not isinstance(want, bool) and want == want:
            return max(FIRST_BYTE_MIN_S, min(cap, float(want)))
        return default

    def do_POST(self):
        self._t0 = time.monotonic()
        body = self._body()                  # read first, so a refusal isn't a reset
        if body is None:
            return self._err(413, 'too_large')
        if self.path not in ('/api/chat', '/api/pull', '/api/load', '/api/show'):
            return self._err(404, 'not_found')
        if not self._auth(body):
            return self._err(401, 'unauthorized')
        try:
            req = json.loads(body or b'{}')
        except (ValueError, RecursionError):
            return self._err(400, 'bad_json')
        cfg = self.server.cfg
        if self.path == '/api/pull':
            m, refused = self._req_model(req, cfg, require_list=True)
            if refused:
                return self._err(*refused)
            return self._stream('/api/pull', {'model': m, 'stream': True}, 120)
        if self.path == '/api/show':
            # A model's own maximum context length (3.66.7) - the ONE number
            # the app needs from Ollama's /api/show; nothing else of it
            # (template, licence, parameters) leaves the node.
            m, refused = self._req_model(req, cfg)
            if refused:
                return self._err(*refused)
            try:
                with ollama_open(cfg, '/api/show', {'model': m}, timeout=15) as r:
                    data = r.read(16 * 1024 * 1024 + 1)
            except Upstream as e:
                return self._err(e.status, e.code)
            if len(data) > 16 * 1024 * 1024:
                return self._err(502, 'too_large')
            try:
                info = (json.loads(data or b'{}') or {}).get('model_info') or {}
            except (ValueError, AttributeError):
                return self._err(502, 'bad_json')
            n = 0
            for k, v in (info.items() if isinstance(info, dict) else []):
                if str(k).endswith('.context_length') and isinstance(v, int) and not isinstance(v, bool):
                    n = max(n, v)
            return self._json(200, {'context_length': n, 'max_ctx': cfg['max_ctx']})
        if self.path == '/api/load':
            # Load (warm up) a model so the first real call doesn't wait for
            # it (3.61.1). Ollama loads a model on an EMPTY chat; same model
            # rule as chat; takes a model slot like any call.
            m, refused = self._req_model(req, cfg)
            if refused:
                return self._err(*refused)
            # Wait no longer than the caller does (its budget is in the
            # signed body, as for chat), so an abandoned load frees its slot.
            fb = self._first_byte_budget(req, 300.0, 600.0)
            t0 = time.monotonic()
            sem = self.server.slots
            if not sem.acquire(timeout=min(cfg['queue_s'], fb)):
                return self._err(503, 'node_busy')
            try:
                left = fb - (time.monotonic() - t0)
                if left < 1:
                    return self._err(503, 'node_busy')
                try:
                    # Load at the window the calls will use (3.66.7): Ollama
                    # reloads a model whenever num_ctx changes, so a warm-up
                    # at its default size was undone by the first real call.
                    body = {'model': m, 'messages': [], 'stream': False}
                    nc = req.get('num_ctx')
                    if isinstance(nc, int) and not isinstance(nc, bool):
                        body['options'] = {'num_ctx': max(512, min(cfg['max_ctx'], nc))}
                    with ollama_open(cfg, '/api/chat', body, timeout=left) as r:
                        r.read(65536)
                except Upstream as e:
                    return self._err(e.status, e.code)
                except (socket.timeout, TimeoutError):
                    return self._err(504, 'ollama_timeout')
                except OSError:
                    return self._err(502, 'ollama_reset')
            finally:
                sem.release()
            return self._json(200, {'loaded': True})
        try:
            payload = clean_chat(req, cfg)
        except ValueError as e:
            code = str(e)
            return self._err(403 if code == 'model_not_allowed' else 400, code)
        # The caller's own first-byte budget (in the SIGNED body): once it
        # has given up, nothing should keep waiting for a slot or hold the
        # model for it (the app would count that capacity as free).
        fb = self._first_byte_budget(req, FIRST_BYTE_MAX_S, FIRST_BYTE_MAX_S)
        t0 = time.monotonic()
        sem = self.server.slots
        if not sem.acquire(timeout=min(cfg['queue_s'], fb)):
            return self._err(503, 'node_busy')
        try:
            left = fb - (time.monotonic() - t0)
            if left < 1:
                return self._err(503, 'node_busy')
            return self._stream('/api/chat', payload, left)
        finally:
            sem.release()

    def _stream(self, path, payload, first_byte_s):
        """Relay Ollama's NDJSON stream line by line. A caller that hangs up
        closes the upstream request, which stops the generation."""
        try:
            resp = ollama_open(self.server.cfg, path, payload, timeout=first_byte_s)
        except Upstream as e:
            return self._err(e.status, e.code)
        status, code = 200, ''
        with resp:
            try:
                resp.fp.raw._sock.settimeout(300)
            except Exception:
                pass
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-ndjson')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.request.settimeout(300)
            try:
                while True:
                    line = resp.readline(_LINE_MAX + 1)
                    if not line:
                        break
                    if len(line) > _LINE_MAX:
                        code = 'line_too_large'
                        break
                    self.wfile.write(line)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                code = 'client_gone'
            except (socket.timeout, TimeoutError):
                code = 'ollama_read_timeout'
            except OSError:
                code = 'stream_error'
        self._done(status, code)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, cfg, tls):
        self.cfg, self.tls = cfg, tls
        self.per_ip, self.per_ip_lock = {}, threading.Lock()
        self.refused_logged = {}
        self.nonces = NonceCache()
        self.slots = threading.BoundedSemaphore(cfg['max_concurrent'])
        self.conns = threading.BoundedSemaphore(CONN_MAX)
        fam = socket.AF_INET6 if ':' in cfg['host'] else socket.AF_INET
        self.address_family = fam
        super().__init__((cfg['host'], cfg['port']), Handler)

    def verify_request(self, request, client_address):
        """Before any TLS: drop addresses outside NODE_ALLOW_IPS."""
        nets = self.cfg['allow']
        if not nets:
            return True
        try:
            ip = ipaddress.ip_address(client_address[0].split('%', 1)[0])
            if ip.version == 6 and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
        except ValueError:
            return False
        if any(ip in n for n in nets):
            return True
        self.refused(client_address[0], 'not_allowed')
        return False

    def refused(self, ip, reason, verb='REFUSED'):
        """Log a refusal at most once a minute per (ip, reason), so a flood
        of connections can't flood the journal too."""
        now = time.monotonic()
        key = (verb, ip, reason)
        with self.per_ip_lock:
            if now - self.refused_logged.get(key, -1e9) < REFUSED_LOG_EVERY_S:
                return
            if len(self.refused_logged) > 1000:
                self.refused_logged.clear()
            self.refused_logged[key] = now
        if verb == 'REFUSED':
            log.warning('REFUSED ip=%s reason=%s', ip, reason)
        else:
            log.warning('%s ip=%s err=%s', verb, ip, reason)

    def process_request(self, request, client_address):
        ip = client_address[0]
        with self.per_ip_lock:
            if self.per_ip.get(ip, 0) >= CONN_PER_IP:
                busy = 'too_many_from_ip'
            elif not self.conns.acquire(blocking=False):
                busy = 'too_many_connections'
            else:
                busy = ''
                self.per_ip[ip] = self.per_ip.get(ip, 0) + 1
        if busy:
            self.refused(ip, busy)
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._release(ip)
            raise

    def _release(self, ip):
        with self.per_ip_lock:
            n = self.per_ip.get(ip, 0) - 1
            if n > 0:
                self.per_ip[ip] = n
            else:
                self.per_ip.pop(ip, None)
            self.conns.release()

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release(client_address[0])

    def handle_error(self, request, client_address):
        e = sys.exc_info()[1]
        self.refused(client_address[0] if client_address else '?', type(e).__name__, 'CONN_ERROR')


def tls_context(cfg):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cfg['cert'], cfg['key'])
    return ctx


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format='%(levelname)s %(message)s')
    try:
        cfg = load_config()
        tls = tls_context(cfg)
    except (ConfigError, OSError, ssl.SSLError) as e:
        log.error('CONFIG_INVALID %s', e)
        sys.exit(2)
    srv = Server(cfg, tls)
    log.info('START listen=%s:%s ollama=%s models=%s max_concurrent=%s', cfg['host'], cfg['port'],
             cfg['ollama'], ','.join(cfg['models']) or '(any installed)', cfg['max_concurrent'])
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
