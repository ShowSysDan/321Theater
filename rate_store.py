"""Shared counters for the sign-in rate limits (3.101.0).

Flask-Limiter's memory storage counts per process, so with four workers the
real limit was up to four times the configured one, and differed from request
to request. This storage keeps the counters in PostgreSQL (`rate_limits`):
one count for every worker on every server.

Never imports app.py. If the database does not answer, Flask-Limiter falls
back to per-process counting (in_memory_fallback_enabled in app.py), so an
outage never removes the limit.
"""
from limits.storage import Storage

import db_adapter


class PgRateStorage(Storage):
    STORAGE_SCHEME = ['theaterpg']

    def __init__(self, uri=None, wrap_exceptions=False, **options):
        super().__init__(uri, wrap_exceptions=wrap_exceptions, **options)

    @property
    def base_exceptions(self):
        return Exception

    def _run(self, sql, params=(), commit=False):
        db = db_adapter.connect()
        try:
            cur = db.execute(sql, params)
            row = cur.fetchone() if cur.description else None
            if commit:
                db.commit()
            return row
        finally:
            db.close()

    def incr(self, key, expiry, amount=1):
        return int(self._run("""
            INSERT INTO rate_limits AS r (key, hits, expires_at)
            VALUES (%s, %s, NOW() + %s * INTERVAL '1 second')
            ON CONFLICT (key) DO UPDATE SET
                hits = CASE WHEN r.expires_at <= NOW() THEN EXCLUDED.hits
                            ELSE r.hits + EXCLUDED.hits END,
                expires_at = CASE WHEN r.expires_at <= NOW() THEN EXCLUDED.expires_at
                                  ELSE r.expires_at END
            RETURNING hits
        """, (key, int(amount), int(expiry)), commit=True)[0])

    def get(self, key):
        row = self._run('SELECT hits FROM rate_limits WHERE key = %s AND expires_at > NOW()', (key,))
        return int(row[0]) if row else 0

    def get_expiry(self, key):
        row = self._run('SELECT EXTRACT(EPOCH FROM COALESCE((SELECT expires_at FROM rate_limits '
                        'WHERE key = %s AND expires_at > NOW()), NOW()))', (key,))
        return float(row[0])

    def check(self):
        try:
            self._run('SELECT 1 FROM rate_limits LIMIT 1')
            return True
        except Exception:
            return False

    def reset(self):
        self._run('DELETE FROM rate_limits', commit=True)
        return None

    def clear(self, key):
        self._run('DELETE FROM rate_limits WHERE key = %s', (key,), commit=True)
