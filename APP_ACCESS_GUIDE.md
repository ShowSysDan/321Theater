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
