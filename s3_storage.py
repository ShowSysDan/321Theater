# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
SeaweedFS / S3-compatible object storage for 321Theater.

Configuration comes from one of two sources, chosen by the admin
(Settings → System → Database → File Storage; `s3_config_source` app_setting):

  - 'ini' (the default, and the historical behavior): the server's own config
    — S3_* keys in the app's .env (3.4.0; S3_ENDPOINT may list several
    endpoints, comma-separated), each missing key falling back to the legacy
    [seaweedfs] section of db_config.ini (app_config.INI_PATH). The source is
    still called 'ini' because that value is stored in app_settings.
  - 'gui': app_settings rows (s3_endpoints JSON list, s3_access_key,
    s3_secret_key, s3_bucket) managed in the Settings UI and stored in the
    live database, supporting MULTIPLE endpoints.

app.py injects the GUI reader via set_settings_provider() — this module never
imports app.py. If the provider is unset, errors, or the source is 'ini',
the server config (.env, then db_config.ini) is used exactly as before, so
existing deployments keep working untouched.

Multiple endpoints (e.g. two SeaweedFS S3 gateways fronting one cluster) are
tried in order with automatic failover: the last endpoint that worked is
preferred for subsequent calls, and every failover / endpoint error is logged
through the 'showadvance' logger (S3_ENDPOINT_ERROR / S3_FAILOVER), which
app.py forwards to syslog.

Results are cached for 30 s to avoid re-reading config on every request.

Key naming scheme (single bucket):
  attachments/{show_id}/{aid}/{filename}
  exports/{show_id}/{export_type}/v{version}.pdf
  asset-photos/{type_id}-{random}
  external-rentals/{er_id}/[{random}-]{filename}
A database -> S3 copy run (file_store) puts the content hash before the last part.
"""
import logging
import threading
import time

import app_config

_logger = logging.getLogger('showadvance')  # same logger app.py wires to syslog

# ─── Settings Cache ────────────────────────────────────────────────────────────
_settings_cache: dict = {}
_settings_ts: float = 0.0
_CACHE_TTL = 30  # seconds

_CONFIG_PATH = app_config.INI_PATH

# (settings key, .env key, legacy db_config.ini [seaweedfs] key, default).
S3_SETTINGS_SPEC = (
    ('endpoint',   'S3_ENDPOINT',   'endpoint',   ''),
    ('access_key', 'S3_ACCESS_KEY', 'access_key', ''),
    ('secret_key', 'S3_SECRET_KEY', 'secret_key', ''),
    ('bucket',     'S3_BUCKET',     'bucket',     '321theater'),
)

# Injected by app.py: a zero-arg callable returning a settings dict (see
# read_s3_settings for the shape) when the GUI source is active, or None to
# fall back to the server config. Kept as injection to avoid a circular import.
_settings_provider = None

# Index (into s3_endpoints) of the endpoint that most recently succeeded —
# preferred first on subsequent operations so a dead primary isn't retried
# on every single call. Benign under Gunicorn threads (worst case: one extra
# attempt against a dead endpoint).
_preferred_idx: int = 0


def set_settings_provider(fn) -> None:
    """Register the GUI-settings reader (called once by app.py at import)."""
    global _settings_provider
    _settings_provider = fn
    clear_settings_cache()


def _read_ini_settings() -> dict:
    """The historical config source, now the server config: S3_* in .env,
    each missing key falling back to db_config.ini [seaweedfs]. {} when
    neither configures S3."""
    values, _sources, present = app_config.layered(S3_SETTINGS_SPEC, _CONFIG_PATH, 'seaweedfs')
    if not present:
        return {}
    endpoints = [e.strip().rstrip('/') for e in values['endpoint'].split(',') if e.strip()]
    return {
        's3_endpoints':  endpoints,
        's3_access_key': values['access_key'],
        's3_secret_key': values['secret_key'],
        's3_bucket':     values['bucket'] or '321theater',
        's3_source':     'ini',
    }


def read_s3_settings() -> dict:
    """Return the active S3 settings (GUI source if selected, else ini).

    Shape: {'s3_endpoints': [url, ...], 's3_endpoint': first-url-or-'',
            's3_access_key', 's3_secret_key', 's3_bucket', 's3_source'}.
    Cached 30 s.
    """
    global _settings_cache, _settings_ts
    if _settings_cache and (time.time() - _settings_ts) < _CACHE_TTL:
        return _settings_cache
    cfg = None
    if _settings_provider is not None:
        try:
            cfg = _settings_provider()   # dict when GUI source active, else None
        except Exception as e:
            _logger.error(f'S3_SETTINGS_PROVIDER_ERROR error={e} — falling back to the server config (.env)')
            cfg = None
    if cfg is None:
        cfg = _read_ini_settings()
        cfg.setdefault('s3_source', 'ini')
    else:
        cfg = dict(cfg)
        cfg.setdefault('s3_source', 'gui')
    endpoints = [str(e).strip().rstrip('/') for e in (cfg.get('s3_endpoints') or []) if str(e).strip()]
    cfg['s3_endpoints'] = endpoints
    cfg['s3_endpoint'] = endpoints[0] if endpoints else ''   # legacy single-endpoint key
    cfg.setdefault('s3_access_key', '')
    cfg.setdefault('s3_secret_key', '')
    if not cfg.get('s3_bucket'):
        cfg['s3_bucket'] = '321theater'
    _settings_cache = cfg
    _settings_ts = time.time()
    return cfg


def clear_settings_cache():
    """Invalidate the settings cache (call after saving S3 settings)."""
    global _settings_cache, _settings_ts, _preferred_idx
    _settings_cache = {}
    _settings_ts = 0.0
    _preferred_idx = 0
    with _clients_lock:
        _clients.clear()


def is_configured() -> bool:
    """Return True if at least one endpoint plus credentials are configured."""
    cfg = read_s3_settings()
    return bool(cfg.get('s3_endpoints') and cfg.get('s3_access_key') and cfg.get('s3_secret_key'))


# One boto3 client per (endpoint, credentials), reused by every thread of the
# worker: building a client per call (every upload / download / delete) cost
# an endpoint resolver, event hooks and a fresh connection pool each time, and
# boto3's default session is not thread-safe while creating clients. The
# credentials are part of the key, so a settings change never reuses a stale
# client; clear_settings_cache() empties it.
_clients: dict = {}
_clients_lock = threading.Lock()
_CLIENTS_MAX = 16


def get_client(endpoint: str = None):
    """Return a boto3 S3 client pointed at *endpoint* (default: primary)."""
    cfg = read_s3_settings()
    key = (endpoint or cfg['s3_endpoint'], cfg['s3_access_key'], cfg['s3_secret_key'])
    with _clients_lock:
        client = _clients.get(key)
        if client is not None:
            return client
        import boto3
        from botocore.config import Config
        client = boto3.session.Session().client(
            's3',
            endpoint_url=key[0],
            aws_access_key_id=key[1],
            aws_secret_access_key=key[2],
            config=Config(signature_version='s3v4',
                          connect_timeout=10, read_timeout=60,
                          retries={'max_attempts': 1}),
        )
        if len(_clients) >= _CLIENTS_MAX:
            _clients.clear()
        _clients[key] = client
        return client


def _bucket() -> str:
    return read_s3_settings().get('s3_bucket', '321theater')


def _with_failover(op_name: str, fn):
    """Run *fn(client)* against each configured endpoint until one succeeds.

    The endpoint that last succeeded is tried first. All gateways front the
    same SeaweedFS cluster, so any endpoint is equivalent for reads, writes
    and deletes. Raises the last error when every endpoint fails.
    """
    global _preferred_idx
    endpoints = read_s3_settings().get('s3_endpoints') or []
    if not endpoints:
        raise RuntimeError('No S3 endpoints configured')
    start = _preferred_idx if _preferred_idx < len(endpoints) else 0
    order = [(i % len(endpoints)) for i in range(start, start + len(endpoints))]
    last_err = None
    for pos, idx in enumerate(order):
        ep = endpoints[idx]
        try:
            result = fn(get_client(ep))
            if pos > 0:
                _logger.warning(f'S3_FAILOVER op={op_name} endpoint={ep} '
                                f'(primary {endpoints[order[0]]} unavailable)')
            _preferred_idx = idx
            return result
        except Exception as e:
            _logger.error(f'S3_ENDPOINT_ERROR op={op_name} endpoint={ep} error={e}')
            last_err = e
    raise last_err


def upload_file(key: str, data: bytes, content_type: str = 'application/octet-stream') -> None:
    """Upload *data* to S3 at *key*.  Raises on failure of every endpoint."""
    import io

    def _op(client):
        client.put_object(
            Bucket=_bucket(),
            Key=key,
            Body=io.BytesIO(data),
            ContentType=content_type,
            ContentLength=len(data),
        )
    _with_failover('upload', _op)


def download_file(key: str) -> bytes:
    """Download and return bytes for *key*.  Raises on failure of every endpoint."""
    def _op(client):
        resp = client.get_object(Bucket=_bucket(), Key=key)
        return resp['Body'].read()
    return _with_failover('download', _op)


def delete_file(key: str) -> None:
    """Delete *key* from S3.  Raises on failure of every endpoint."""
    def _op(client):
        client.delete_object(Bucket=_bucket(), Key=key)
    _with_failover('delete', _op)


def test_connection() -> dict:
    """
    Verify connectivity by uploading, reading back, and deleting a test object
    on EVERY configured endpoint individually (no failover — a broken gateway
    must show as broken here even when its sibling covers for it in normal use).

    Returns {"success": bool, "message": str, "endpoint": str, "bucket": str,
             "source": "ini"|"gui", "endpoints": [{endpoint, success, message}]}.
    Top-level success is True when at least one endpoint works.
    """
    cfg = read_s3_settings()
    bucket = cfg.get('s3_bucket', '')
    source = cfg.get('s3_source', 'ini')
    if not is_configured():
        where = ('.env (S3_*) / db_config.ini' if source == 'ini'
                 else 'Settings → Database → File Storage')
        return {'success': False, 'message': f'S3 storage not configured in {where}.',
                'endpoint': cfg.get('s3_endpoint', ''), 'bucket': bucket,
                'source': source, 'endpoints': []}
    test_key = '_321theater_s3_test.txt'
    test_data = b'321Theater S3 connectivity test'
    results = []
    for ep in cfg['s3_endpoints']:
        try:
            client = get_client(ep)
            import io
            client.put_object(Bucket=bucket, Key=test_key, Body=io.BytesIO(test_data),
                              ContentType='text/plain', ContentLength=len(test_data))
            fetched = client.get_object(Bucket=bucket, Key=test_key)['Body'].read()
            client.delete_object(Bucket=bucket, Key=test_key)
            if fetched != test_data:
                results.append({'endpoint': ep, 'success': False,
                                'message': 'Data mismatch on read-back.'})
            else:
                results.append({'endpoint': ep, 'success': True, 'message': 'OK'})
        except Exception as e:
            results.append({'endpoint': ep, 'success': False, 'message': str(e)})
    ok = [r for r in results if r['success']]
    n = len(results)
    message = (f'{len(ok)}/{n} endpoint(s) OK.' if ok
               else (results[0]['message'] if n == 1 else f'All {n} endpoints failed.'))
    return {'success': bool(ok), 'message': message,
            'endpoint': cfg.get('s3_endpoint', ''), 'bucket': bucket,
            'source': source, 'endpoints': results}
