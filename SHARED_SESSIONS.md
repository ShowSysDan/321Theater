# Shared DB-Backed Sessions

321Theater now stores Flask sessions in PostgreSQL instead of in signed
cookies. The session cookie holds only a random ID; the actual session data
lives in the `app_sessions` table inside the **shared** schema. Two apps that
point at the same PostgreSQL database and the same `shared` schema will share
login state automatically — sign in once, you're authenticated in both.

This document is the porting guide for the **other** Flask app that uses the
same login system. Follow these steps and the cookie issued by either app
will be honored by both.

> **Shared sign-in is not access.** Every 321Theater user arrives in your app
> already signed in. Your app must check on **each request** that the user may
> open it: follow **[APP_ACCESS_GUIDE.md](APP_ACCESS_GUIDE.md)**. Section 9 of
> that guide lists the security risks of a connected app and how to correct them.

---

## 1. Database

A new table lives in the shared schema:

```sql
CREATE TABLE IF NOT EXISTS app_sessions (
    sid         TEXT PRIMARY KEY,
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    data        TEXT NOT NULL DEFAULT '{}',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at  TIMESTAMP NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_app_sessions_expires ON app_sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_app_sessions_user    ON app_sessions(user_id);
```

321Theater creates this on startup via `migrate_db_postgres()`. As long as
both apps target the same PG database and have `shared` in their search path,
the second app will see the table without doing anything. If the other app
runs first or doesn't run migrations, just execute the `CREATE TABLE` above
against the shared schema once.

## 2. Cookie compatibility

Both apps must agree on:

| Setting                     | Value                                |
|-----------------------------|--------------------------------------|
| `SESSION_COOKIE_NAME`       | `session` (Flask default)            |
| `SESSION_COOKIE_DOMAIN`     | Same on both apps (or both unset)    |
| `SESSION_COOKIE_PATH`       | `/` (Flask default)                  |
| `SESSION_COOKIE_SAMESITE`   | `Lax`                                |
| `SESSION_COOKIE_HTTPONLY`   | `True`                               |
| `SESSION_COOKIE_SECURE`     | Leave unset; the code in section 3 marks the cookie Secure on each HTTPS request |
| `PERMANENT_SESSION_LIFETIME`| `timedelta(hours=12)` (Flask's default is 31 days, and each write by your app sets the end of the shared session) |

The cookie value is a random 256-bit token (no signing involved), so the
apps do **not** need to share `SECRET_KEY` for sessions to work — but you
should still set a stable `SECRET_KEY` per app for `flash()` messages and
other Flask internals.

## 3. Drop in the session interface

Copy the following into the other app, somewhere after `app = Flask(...)`:

```python
import os, re, json, secrets as _secrets_mod
from datetime import datetime, timedelta
from flask import request
from flask.sessions import (
    SessionInterface as _FlaskSessionInterface,
    SessionMixin as _FlaskSessionMixin,
)
from werkzeug.datastructures import CallbackDict as _CallbackDict

_SID_RE = re.compile(r'^[A-Za-z0-9_-]{20,128}$')


class _DBSession(_CallbackDict, _FlaskSessionMixin):
    def __init__(self, initial=None, sid=None, new=False):
        def _on_update(_self):
            _self.modified = True
        _CallbackDict.__init__(self, initial, _on_update)
        self.sid = sid
        self.new = new
        self.modified = False
        self.db_down = False


class _DBSessionInterface(_FlaskSessionInterface):
    """Server-side session backend that stores session data in the
    `app_sessions` table inside the shared PG schema."""

    def _new_sid(self):
        return _secrets_mod.token_urlsafe(32)

    def _load(self, sid):
        """The session data, or None for an unknown or expired id. Raises when
        the store can't be read: that is not the same as signed out."""
        db = get_db()                      # <-- replace with your DB accessor
        try:
            row = db.execute(
                "SELECT data, expires_at FROM app_sessions WHERE sid = %s", (sid,)
            ).fetchone()
            if not row:
                return None
            if row['expires_at'] < datetime.utcnow():
                db.execute("DELETE FROM app_sessions WHERE sid = %s", (sid,))
                db.commit()
                return None
            try:
                data = json.loads(row['data'] or '{}')
            except ValueError:
                data = {}
            return data if isinstance(data, dict) else {}
        finally:
            db.close()

    def open_session(self, app, request):
        cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')
        sid = request.cookies.get(cookie_name)
        if not sid or not _SID_RE.match(sid):
            return _DBSession(sid=self._new_sid(), new=True)
        try:
            data = self._load(sid)
        except Exception as e:
            app.logger.error(f'DB session read failed: {type(e).__name__}')
            session = _DBSession(sid=self._new_sid(), new=True)
            session.db_down = True         # theater_access.py answers 503 for this
            return session
        if data is None:
            # Never adopt a sid the store doesn't know: a planted cookie would
            # otherwise become the victim's session at their next sign-in.
            return _DBSession(sid=self._new_sid(), new=True)
        return _DBSession(data, sid=sid, new=False)

    def save_session(self, app, session, response):
        domain = self.get_cookie_domain(app)
        path = self.get_cookie_path(app)
        cookie_name = app.config.get('SESSION_COOKIE_NAME', 'session')

        if session.db_down:
            return                         # keep the browser's cookie: it can still be good
        if not session:
            if session.modified:
                try:
                    db = get_db()
                    try:
                        db.execute("DELETE FROM app_sessions WHERE sid = %s", (session.sid,))
                        db.commit()
                    finally:
                        db.close()
                except Exception:
                    pass
                response.delete_cookie(cookie_name, domain=domain, path=path)
            return

        if not session.modified and not session.new:
            return

        lifetime = app.permanent_session_lifetime
        expires_dt = datetime.utcnow() + lifetime
        try:
            data_json = json.dumps(dict(session), default=str)
        except (TypeError, ValueError):
            data_json = '{}'
        user_id = session.get('user_id')
        try:
            db = get_db()
            try:
                if session.new:
                    db.execute(
                        "INSERT INTO app_sessions (sid, user_id, data, last_seen, expires_at) "
                        "VALUES (%s, %s, %s, CURRENT_TIMESTAMP, %s)",
                        (session.sid, user_id, data_json, expires_dt))
                elif not db.execute(
                        "UPDATE app_sessions SET user_id = %s, data = %s, "
                        "last_seen = CURRENT_TIMESTAMP, expires_at = %s WHERE sid = %s",
                        (user_id, data_json, expires_dt, session.sid)).rowcount:
                    # Ended while this request ran (sign-out, password change,
                    # locked account): never bring it back.
                    return
                db.commit()
            finally:
                db.close()
        except Exception as e:
            app.logger.warning(f'DB session save failed: {e}')
            return

        response.set_cookie(
            cookie_name,
            session.sid,
            expires=expires_dt,
            httponly=self.get_cookie_httponly(app),
            domain=domain,
            path=path,
            # Never re-issue 321Theater's Secure cookie without Secure. Behind
            # a proxy, your app must honor X-Forwarded-Proto for is_secure.
            secure=self.get_cookie_secure(app) or request.is_secure,
            samesite=self.get_cookie_samesite(app),
        )


app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=12)   # the same as 321Theater
app.session_interface = _DBSessionInterface()
```

Notes:
- The placeholders are `%s` (psycopg2 / psycopg). `db.execute()` must return a
  cursor. With a plain connection, use `cur = db.cursor(); cur.execute(...)`.
- At sign-in, give the browser a new session id before you store the user:
  `session.clear(); session.sid = _secrets_mod.token_urlsafe(32); session.new = True`.
- When the store can't be read, `session.db_down` is `True`. The guard in
  `theater_access.py` then answers 503. If you do not use that file, do the same
  in your own `before_request`: do not send the user to the sign-in page.
- `get_db()` is whatever your app uses to open a DB connection. The
  connection's cursor row factory must return dict-like rows so
  `row['data']` and `row['expires_at']` work — or change the accessors to
  positional (`row[0]`, `row[1]`).

## 4. Things to double-check

1. **Same `users` table**: both apps must look users up in the shared
   `users` table. If the other app maintains a separate user table, sessions
   would still share IDs but the IDs would point at different people — fix
   the other app to read from `shared.users`.
2. **Search path**: when you connect to PG, make sure the search path
   includes the `shared` schema, e.g.
   `SET search_path TO "<app_schema>", "shared"`.
3. **Reverse proxy / domain**: cookies are scoped by domain. If the apps
   live on different hostnames (e.g. `theater.local` vs. `crew.local`),
   browsers will not share the cookie. Put them behind the same hostname
   with a different **port**. Do not use different paths: the browser then
   sees one site, and a fault in one app opens the pages of the other
   (item 17 of the guide's section 9). A shared `SESSION_COOKIE_DOMAIN` also works,
   but then EVERY host under that domain receives the live session.
4. **Clock skew**: `expires_at` is compared against `datetime.utcnow()` on
   whichever app is reading the row. If the two app servers' clocks drift,
   one may see a session as expired while the other doesn't. Keep them in
   sync with NTP.
5. **Logging out**: `session.clear()` in either app removes the row from
   the DB and deletes the cookie, which logs the user out of both apps at
   once. That's usually what you want — confirm it matches your UX
   expectation.

6. **Database rights are full trust**: a role that can read and write
   `app_sessions` can read the session id of every user and can make a
   session for any user, 321Theater admins included. Give this right only to
   an app that you trust as much as 321Theater itself.

## 5. The permission keys in the session belong to 321Theater

The apps share one JSON object per session. 321Theater keeps its role and
permission flags in it (`user_role`, `is_readonly`, `is_document_viewer`,
`viewer_venues`, `is_content_admin` and others).

- **321Theater never uses these keys to decide anything** (3.117.2). On every
  request it writes them again from `shared.users`, before it reads one. So at
  sign-in your app only needs to write `user_id` and `username`. (`_321t_auth`
  only tells 321Theater who the session was for and when it was last extended.)
- **321Theater refuses a session that it ended** (sign-out, new password, locked
  account, changed permissions), even when another app writes the row back, and
  a session that nobody used for 12 hours, whatever `expires_at` says.
- **Do not trust them in your app either.** They are 321Theater's rules, and
  they are as old as the last visit to 321Theater. Use the access check
  ([APP_ACCESS_GUIDE.md](APP_ACCESS_GUIDE.md)) on each request.
- **Do not write them, and never write `_321t_auth`.** If your app needs its
  own values in the session, use a prefix of its own, for example
  `crew_role`. That includes a "last checked" time: do not use
  `_role_checked_at`.
- When a different user signs in, call `session.clear()` first (section 3).

## 6. Expiry semantics & the expiry-warning watchdog (2.32.0)

How a session actually ages, since it's easy to misread from the code:

- `save_session` only writes (and only re-issues the cookie) when the session
  is **modified or new**. On its own that would make the 12-hour lifetime a
  hard deadline from login.
- In practice 321Theater (`_refresh_session_roles`) stores the session again
  on the first request after each 5-minute window, which marks it modified — so **any activity (including an open
  tab's background polls) slides `expires_at` forward** by the full lifetime.
  Sessions genuinely expire only after a real gap: laptop asleep, browser
  closed overnight, etc.
- Expired rows are deleted lazily when their sid is presented again (now with
  a `SESSION_EXPIRED` syslog line) and swept hourly by `run_hourly_maintenance`
  (`SESSION_HARVEST count=N`).

Client-facing endpoints added for the session-expiry warning banner:

- `GET /api/session/status` → `{authenticated, seconds_remaining,
  lifetime_seconds}`. **Deliberately read-only**: it never marks the session
  modified, never sets a cookie, and answers JSON even for logged-out callers
  (`authenticated: false` is the watchdog's signal that the session is dead).
  `seconds_remaining` is `null` under `DISABLE_DB_SESSIONS=1` (no server-side
  deadline exists to report).
- `POST /api/session/extend` (login required) → marks the session modified so
  `save_session` re-issues a fresh `expires_at`/cookie. Logs `SESSION_EXTEND`.

A sister app sharing `app_sessions` can implement the same pair against the
same table; extending in either app extends the shared session for both.

## 7. Rolling back

321Theater respects `DISABLE_DB_SESSIONS=1` in the environment — set it and
restart and Flask's default signed-cookie sessions come back. The
`app_sessions` rows remain in the DB harmlessly until they expire.
