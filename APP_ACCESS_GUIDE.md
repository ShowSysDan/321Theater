# Connect your app to the 321Theater user manager

For developers of the other apps that use the shared user directory.

321Theater is the user manager for all apps on the same PostgreSQL database.
Your app adds its name to a shared list. An admin then selects, in 321Theater,
who can open your app. Your app asks the database for the answer.

You must do three things:

1. **Register**: write your app into `shared.app_registry` when it starts.
2. **Check at sign-in**: read `shared.app_access_check` for the user.
3. **Check on each request**: the same read, because people can arrive with a
   session that a different app made, and an admin can remove access at any time.

A Flask app can copy one file for all three: [`sister_app/theater_access.py`](sister_app/theater_access.py).

Then do the **[security check in section 9](#9-security-risks-and-corrections)**. It is
necessary for each connected app, new or old, in each language. A connected app uses
the accounts of 321Theater: a weak point in it is a weak point for all apps.

---

## 1. The rule

A user can open your app only when **all** of these are true:

| Condition | Set in 321Theater |
|---|---|
| The account is not locked and does not wait for approval | Settings → Users → Lock, Settings → Registrations |
| The account has **App User** or **App Admin** (`users.is_app_user`, `users.is_app_admin`) | Settings → Users → Edit |
| The account has access to **your** app (a row in `app_access`) | Settings → Connected Apps, or Settings → Users → Edit |

- **App Admin** makes the user an administrator in each app that they can open.
  It does not open an app by itself: an App Admin also needs access to your app.
- The 321Theater role (`users.role` = `admin`, `staff`, `user`) and the other
  `users.is_*` columns are for 321Theater only. Do not use them in your app.
- A new app has no users. Until an admin selects some, the answer is "no" for all.

## 2. What is in the shared schema

321Theater makes and updates these objects (version 3.110.0 and later). **Do
not create or alter them from your app.** The schema name is `shared` unless
the server has a different `PG_SHARED_SCHEMA`.

| Object | Your app |
|---|---|
| `app_registry` | Writes **its own row only** |
| `app_access` | Does not touch it. 321Theater writes it |
| `app_access_check` (view) | **Reads it.** This is the only thing to ask |

`app_registry`:

| Column | Content |
|---|---|
| `app_key` | The permanent id of your app: 2 to 40 characters, `a-z 0-9 _ -`, first a letter. **Never change it.** A new key is a new app with no users |
| `name` | The name that admins see, 1 to 80 characters |
| `description` | One sentence, 300 characters maximum |
| `url` | The address of your app, `http://` or `https://`, 300 characters maximum |
| `version` | The version of your app, 40 characters maximum |
| `registered_at`, `last_seen_at` | First start and last start |

`app_access_check` has one row for each app and user:

| Column | Content |
|---|---|
| `app_key`, `user_id` | What you filter by. `user_id` is `shared.users.id` |
| `can_access` | `1` = the user can open the app, `0` = they cannot |
| `is_admin` | `1` = and they are an administrator in it. Always `0` when `can_access` is `0` |
| `reason` | `ok`, `locked`, `pending`, `not_app_user` or `no_access`. For your log and your message |
| `must_change_password` | `1` = the user has a temporary password (refer to section 4) |

**No row** means: the user does not exist, or your app is not in the list. The answer is "no".

Do not build the rule again from `users` and `app_access`. If the rule changes,
the view changes, and your app stays correct without an update. New columns can
come at the end of the view, so select columns by name, not `*`.

## 3. Database role

If your app has its own PostgreSQL role (recommended), the database owner runs
this once. Replace `crew_portal` with your role:

```sql
GRANT USAGE ON SCHEMA shared TO crew_portal;
GRANT SELECT ON shared.app_access_check TO crew_portal;
GRANT SELECT, INSERT, UPDATE ON shared.app_registry TO crew_portal;
-- Only if your app has its own sign-in form:
GRANT SELECT (id, username, password_hash, display_name, email) ON shared.users TO crew_portal;
-- Only if your app shares sessions (SHARED_SESSIONS.md):
GRANT SELECT, INSERT, UPDATE, DELETE ON shared.app_sessions TO crew_portal;
```

The view reads `users` and `app_access` with the rights of its owner, so your
role needs no rights on them. **Do not give your role write rights on
`app_access` or `users`.** An app that connects with the same role as
321Theater can change its own access: the rule then depends on your code only.

The right on `app_registry` is for all rows: the database does not stop your app if
it changes the row of a different app. Write only the row with your key. Admins must
examine the address of an app in **Settings → Connected Apps** before they open it.

The two optional rights give much more than access to your app:

- **`shared.app_sessions`**: your role can read the session ID of each user and
  can make a session for each user, 321Theater admins included. This is equal to
  321Theater admin rights. Give it only to an app that you trust fully.
- **`shared.users`**: your role can read the password hash of **each** account,
  also of admins and of people who have no access to your app. Leave out `email`
  if your app does not use it.

## 4. Flask apps: copy the file

Copy `sister_app/theater_access.py` into your app. It needs nothing but your
database driver.

```python
import psycopg2
from flask import Flask, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from theater_access import AccessUnavailable, TheaterAccess

app = Flask(__name__)

def connect():
    # Always with timeouts: a database that does not answer must give an error.
    return psycopg2.connect(DSN, connect_timeout=5, options='-c statement_timeout=5000')

access = TheaterAccess(connect, 'crew-portal', 'Crew Portal',
                       description='Crew calls and time sheets.',
                       url='https://crew.example.org', version='2.4.0')
access.register()
access.init_flask(app, public_endpoints={'login', 'logout', 'health'})
```

`register()` never stops your app: if the database is down, it returns `False`
and tries again later. `init_flask()` checks each request of a signed-in user
(`session['user_id']`). It answers **403** when the user has no access or has a
temporary password (`must_change_password`), and **503** when the database gives no answer. An answer is kept for 30 seconds
(`cache_seconds`), so a removed user is out in half a minute or less.

**The guard reads only `session['user_id']`.** If your app uses a different key
(Flask-Login uses `_user_id`), set `session['user_id']` at sign-in too. If you do
not, the guard sees a signed-out visitor and does **not** check the user.

**A new password in 321Theater does not stop the sessions that your app keeps
itself.** If a session was stolen, remove the access of the user or lock the
account until the sessions of your app expire. Shared sessions do stop.

**If your app has its own sign-in form,** check after the password is correct,
never before. If not, the message tells a stranger which accounts exist. Also put
a limit on the number of attempts (321Theater permits 15 in a minute for each
address, for example with Flask-Limiter): these are the 321Theater passwords.

```python
NO_USER_HASH = generate_password_hash('no such user')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = find_user(request.form.get('username', ''))   # id, username, password_hash
        # Always do the slow hash check: a fast answer tells which names exist.
        good = check_password_hash(user['password_hash'] if user else NO_USER_HASH,
                                   request.form.get('password', ''))
        if not user or not good:
            app.logger.warning('sign-in failed from %s', request.remote_addr)
            flash('The username or password is not correct.')
            return render_template('login.html'), 401
        try:
            answer = access.check(user['id'], fresh=True)
        except AccessUnavailable:
            return 'The system is not available. Try again later.', 503
        if not answer.allowed:
            flash('Your account has no access to this app. Contact an administrator.')
            return render_template('login.html'), 403
        if answer.must_change_password:
            flash('Sign in to 321Theater first and set a new password.')
            return render_template('login.html'), 403
        session.clear()          # with shared sessions, also make a new session id
        session['user_id'] = user['id']
        session['username'] = user['username']
        return redirect(url_for('index'))
    return render_template('login.html')
```

**If your app shares sessions with 321Theater**
([SHARED_SESSIONS.md](SHARED_SESSIONS.md)), a user who signed in to 321Theater
is already signed in to your app and never sees your sign-in form. The check on
each request is then the **only** check. When it refuses, show a "no access"
page. Do not clear the session (that also signs the user out of 321Theater) and
do not redirect to your sign-in page (that makes a redirect loop).

```python
@app.errorhandler(403)
def no_access(e):
    # With a link back to 321Theater. When reason is 'must_change_password', tell
    # the user to set a new password there first.
    return render_template('no_access.html', reason=g.app_access.reason), 403
```

**For administrator pages,** use the answer of this request:

```python
from functools import wraps
from flask import abort

def app_admin_required(f):
    @wraps(f)
    def inner(*args, **kwargs):
        if not g.app_access.is_admin:
            abort(403)
        return f(*args, **kwargs)
    return inner
```

The guard does not replace your `login_required`: a signed-out visitor passes it.
Also call `access.check()` where there is no request, for example in an API with
its own tokens or in a job that acts for a user.

## 5. Other languages and frameworks

Two statements are the full contract. Bind the values as parameters.

When the app starts:

```sql
INSERT INTO shared.app_registry (app_key, name, description, url, version)
VALUES ($1, $2, $3, $4, $5)
ON CONFLICT (app_key) DO UPDATE
   SET name = EXCLUDED.name, description = EXCLUDED.description,
       url = EXCLUDED.url, version = EXCLUDED.version,
       last_seen_at = CURRENT_TIMESTAMP;
```

At sign-in and on each request:

```sql
SELECT can_access, is_admin, reason, must_change_password
  FROM shared.app_access_check
 WHERE app_key = $1 AND user_id = $2;
```

- Always filter by **both** columns. The view has a row for every app and user.
- Let the user in only if there is a row **and** `can_access = 1`.
- When `must_change_password = 1`, do not let the user in. Send them to 321Theater
  to set a new password.
- An error or a timeout is not a "yes". Refuse the request (503). Set a connect
  timeout and a statement timeout of a few seconds.
- Keep an answer in memory for 60 seconds at most. Do not put it in the session:
  the session can live for 12 hours after an admin removes the access.
- Passwords in `users.password_hash` are Werkzeug hashes (`scrypt:` or `pbkdf2:`).

## 6. Put it into an app that people use now

The check refuses everybody until an admin selects the users. Do it in this order:

1. 321Theater is at version 3.110.0 or later.
2. Release your app with `register()` and `init_flask(..., enforce=False)`. Nobody
   is refused. The log shows who would be (`access refused ... enforce=False`).
   `enforce` controls only the check on each request. **Do not add the check in
   your sign-in form or `app_admin_required` yet**: they refuse everybody while
   the app has no users. Keep your old tests until step 4.
3. An admin opens **Settings → Connected Apps** in 321Theater, finds your app and
   selects its users. **Select all shown** selects all App Users and App Admins.
4. When the log shows only people who must not have access, release with
   `enforce=True`. In the same release, add the check in your sign-in form and
   `app_admin_required`, and remove your old tests of `is_app_user` / `is_app_admin`.

## 7. Test before you release

| Do this in 321Theater | Your app must |
|---|---|
| Start your app | Show in Settings → Connected Apps with the correct name and version |
| App User on, no access to your app | Refuse (`no_access`) |
| App User on, access on | Let the user in, not as an administrator |
| App Admin on, access on | Let the user in as an administrator |
| App Admin on, access off | Refuse (`no_access`) |
| Access on, App User and App Admin off | Refuse (`not_app_user`) |
| Remove the access while the user has a page open | Refuse in 30 seconds or less |
| Lock the account | Refuse (`locked`) |
| Give the user a temporary password | Refuse (`must_change_password`) until they set a new one in 321Theater |
| Stop the database for your app | Answer 503, not let anybody in |

## 8. Questions

**The app does not show in the list.** Look for `app ... not registered` in your
log. `UndefinedTable`: 321Theater is older than 3.110.0, or the schema name is
different. `InsufficientPrivilege`: refer to section 3. `CheckViolation`: the key,
name or a length is not correct.

**An admin removed the app from the list.** All its users lose access. The app
adds itself again at its next start, with no users.

**Can two servers of one app use the same key?** Yes. They are one app. A test
copy that needs other users must have its own key, for example `crew-portal-test`.

**Can my app have more levels than user and administrator?** Yes, in your own
tables, by `user_id`. 321Theater decides who gets in and who is an administrator.

## 9. Security risks and corrections

Use this list for **each** connected app. Each item gives the risk, the correction
and a test. Items 1 to 11 are necessary for all apps. Items 12 to 17 are necessary
only for apps that share sessions ([SHARED_SESSIONS.md](SHARED_SESSIONS.md)).

### What each side does

| 321Theater does this itself | Your app must do this |
|---|---|
| Reads the role, the viewer limits and the manager permissions from its user directory on **each request**. It never uses a permission that is in the session | Do the same for its own permissions |
| Refuses locked accounts, accounts that wait for approval and temporary passwords, on the next request | Ask `app_access_check` on each request |
| Refuses a session that it ended, also if a different app writes it back | Not write an ended session back |
| Refuses a session with no activity for 12 hours, also if a different app stored a longer time | Use a 12 hour lifetime |
| Refuses writes that come from a different site or a different port | Do the same check on its own writes |

**The limit:** with shared sessions, 321Theater believes your app about **who** the
user is, but not about **what they can do**. An app that can write
`shared.app_sessions` can sign in as any user, admins included. No check in
321Theater can prevent this. Thus, only give that right to an app that you trust
fully. If your app does not need the shared sign-in, use its own sessions.

### All connected apps

**1. The access check is off, or is only at sign-in.**
Risk: locked accounts, accounts that wait for approval, users with a temporary
password and users without access can use your app.
Correction: check at sign-in **and** on each request, with `enforce=True`. The
period with `enforce=False` (section 6) must be short. If the setting is missing,
the app must refuse.
Test: section 7, all rows.

**2. A route has no check.**
Risk: a user without access gets the data from an API, a download, an export, a
WebSocket or a page with its own token.
Correction: put the check before all routes and make a short list of the public
ones. A signed-out visitor passes the guard, so each route also needs your
`login_required`. If a route uses an API key and no key is set, the route must
refuse. Compare keys with `hmac.compare_digest`.
Test: open each route signed out, and as a user without access.

**3. The page hides data, but the server sends it.**
Risk: a user with a limit (for example, some venues only) reads other data in the
page source, in an API answer or by a different ID in the address.
Correction: apply the limit in the query on the server, in each route and for each
record. An empty or damaged list of permitted items must not become "all".
Test: change the ID in the address to a record that the user must not see.

**4. An error becomes a "yes".**
Risk: when the database does not answer, the app continues with old or initial
permissions.
Correction: answer 503. Do not continue, and do not send the user to the sign-in
page.
Test: stop the database for your app, then open a page.

**5. The sign-in form helps a person who guesses passwords.**
Risk: these are the 321Theater passwords. A form without a limit is a way to get
them for all apps.
Correction: use the form in section 4: one message for all failures, the same time
for a name that does not exist, a limit on attempts, and a log line with the IP
address. Never write a password to a log. Behind a proxy, use the client address
from the proxy only if the request comes from that proxy.
Test: 20 incorrect passwords in one minute. The app must refuse the last ones.

**6. `next` sends the user to a different site.**
Risk: a link to your sign-in page can send the user to a copy of it on a different
site. A test for `//` is not sufficient: browsers remove a tab or a line break from
an address, and read `\` as `/`.
Correction: use `safe_next()` below.
Test: `/login?next=/%09/example.com`, `/login?next=//example.com` and
`/login?next=/%5Cexample.com` must stay in your app.

**7. A different site, or a different app on the same server, sends a write.**
Risk: the browser adds the cookie of the user to the request. `SameSite=Lax` does
not stop a different **port** of the same host.
Correction: for each POST, PUT, PATCH and DELETE, and also for the sign-in form,
use a CSRF token, or compare the host **and the port** of the `Origin` header
(`same_origin()` below). Do not change data in a GET.
Test: send a POST with `Origin: http://example.com`, and one with the correct host
and a different port. The answer must be 403.

**8. The app shows text from the shared directory without escape.**
Risk: names and e-mail addresses come from users. A script in a name runs in the
browser of an admin, with their rights.
Correction: escape all text (Jinja does this in `.html` templates; do not use
`|safe`). In JavaScript use `textContent`, not `innerHTML`.
Test: a user with the display name `<b>x</b>` must show as that text.

**9. The database role has too many rights.**
Risk: a fault in your app opens the data of all apps.
Correction: use a role for your app only, with the rights in section 3 and no more.
Do not use the role of 321Theater, a superuser or the database owner. No write
rights on `users` or `app_access`. Bind all values as parameters.
Test: connect as your role. `UPDATE shared.users SET role = role` must fail.

**10. Your app changes passwords or sends reset links itself.**
Risk: the sessions and links that 321Theater must end stay good. A reset link with
the host name from the request can go to a different server.
Correction: send the user to 321Theater for a new password and for a reset. If you
make links in e-mails, use a fixed address from your settings, not the `Host` header.
Test: look for `password_hash` in your code. Only the sign-in form reads it.

**11. The server shows or sends more than it must.**
Risk: debug mode runs code from the browser. A log or an error page can show
passwords, session IDs and database addresses. A cookie on HTTP can be read on the
network.
Correction: debug mode off in production. Secrets only in the server settings, not
in the repository. No session ID, password or token in logs or addresses. Cookies
with `HttpOnly`, `SameSite=Lax`, and `Secure` when the request uses HTTPS.
Test: cause an error. The page must not show code or addresses.

### Apps that share sessions

**12. The app uses the 321Theater permissions in the session.**
Risk: `user_role`, `is_readonly`, `viewer_venues` and the other keys can be old, or
from a different app. They are also the rules of a different app.
Correction: read only `user_id` from the session. Get the permissions from
`app_access_check` and your own tables on each request.
Test: change `user_role` to `admin` in the session row. Nothing must change in your app.

**13. The app writes the 321Theater keys.**
Risk: a user can get the incorrect pages in an app that believes them. 321Theater
does not, but a different app can.
Correction: at sign-in write only `user_id` and `username`. Give your own keys a
prefix, for example `crew_role`. Never write `_321t_auth`.
Test: sign in to your app, then read the `data` column of the new row.

**14. An ended session comes back.**
Risk: 321Theater deletes the session (sign-out, new password, locked account) while
a request runs in your app. If your app saves with an upsert (`ON CONFLICT DO
UPDATE`), the session is good again in all apps that do not keep their own list.
Correction: `INSERT` for a new session, `UPDATE` for an existing one. If the
`UPDATE` changes no row, stop and send no cookie (the code in SHARED_SESSIONS.md).
Test: delete the row while a slow request runs. The row must not come back.

**15. The session ID stays the same at sign-in.**
Risk: a person who knows the ID from before the sign-in is then signed in too.
Correction: at sign-in, clear the session and make a new ID. Never accept an ID
that is not in the table.
Test: compare the cookie before and after sign-in. It must change.

**16. The session lives too long, or is not cleared.**
Risk: Flask keeps a session for 31 days if you do not set a time. Data of the user
before can stay for the next user of the browser.
Correction: 12 hours. Call `session.clear()` at sign-out and before each sign-in.
Write the user ID in the data **and** in the `user_id` column: 321Theater finds the
sessions that it must end by that column.
Test: read `expires_at` and `user_id` of a new row.

**17. The cookie goes to more servers than necessary.**
Risk: with a shared cookie domain, each server below that domain gets the live
session. Apps on different paths of one address can also read each other's pages in
the browser.
Correction: leave the cookie domain empty if you can. Use a different port or host
for each app, not a path. Never send the cookie again without `Secure` if the
request uses HTTPS.
Test: look at the `Set-Cookie` header on HTTPS.

### Code for items 6 and 7

```python
import re
from urllib.parse import urlsplit
from flask import abort, request

def safe_next(target, default='/'):
    """A path in this app, or `default`."""
    if (not target or not target.startswith('/') or target.startswith('//')
            or '\\' in target or re.search(r'[\x00-\x20\x7f]', target)):
        return default
    return target

def same_origin():
    """Does this request come from a page of this app (host and port)?"""
    source = request.headers.get('Origin') or request.headers.get('Referer')
    if not source:
        return False      # a program without a browser: use a token there
    try:
        theirs, ours = urlsplit(source), urlsplit('//' + request.host)
        port = {'http': 80, 'https': 443}.get(theirs.scheme)
        return (bool(theirs.hostname) and theirs.hostname == ours.hostname
                and (theirs.port or port) == (ours.port or port))
    except ValueError:
        return False

@app.before_request
def refuse_other_sites():
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and not same_origin():
        abort(403)
```

A proxy in front of your app must send the `Host` header with its port. If not,
`same_origin()` refuses all writes.

### Do the check with an AI assistant

Open the repository of your app, supply this file and `SHARED_SESSIONS.md`, and use
this text:

> This app is a connected app of 321Theater. Read APP_ACCESS_GUIDE.md and
> SHARED_SESSIONS.md. Examine this app for each item of section 9 (items 12 to 17
> only if it shares sessions). For each item, tell me: correct, not correct or not
> applicable, with the file and line. Prove each fault with a test before you change
> the code. Then make the corrections, add the tests, and tell me which settings on
> the server I must change. Before you set the access check to refuse users, tell me
> to select the users in 321Theater, Settings → Connected Apps.
