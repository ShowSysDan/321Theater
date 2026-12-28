# 3·2·1→Theater
# © 2026 Dr. Phillips Center for the Performing Arts; portions © 2026 Thauma Systems, LLC.
# MIT Licensed — see LICENSE for details.
"""
Connected Apps (3.110.0) — SANDBOXED module, Settings → Connected Apps.

321Theater is the user manager for a family of apps that share one user
directory (the `shared` schema). This module decides nothing for 321Theater
itself: it keeps, for the OTHER apps, the list of who may use each one.

    app_registry      one row per other app. The app writes and updates its own
                      row when it starts (APP_ACCESS_GUIDE.md). This module
                      only reads it, and deletes a row an admin removes.
    app_access        one row = this user may use this app. Written only here.
    app_access_check  the view the other apps read (init_db._ACCESS_VIEW_SQL).
                      THE rule: not locked, not pending, App User or App Admin,
                      and a row in app_access.

Rules to keep:
  * Never gate anything in 321Theater on these tables, nor on is_app_*.
  * A new app starts with no users. Nothing here ever gives access by itself.
  * Changes are sent as add / remove, never as a whole list, so two admins (or
    an app that registered after the page was opened) can't undo each other.
  * The app wrote its own name, description and address: treat them as
    untrusted text (textContent / autoescape; a link only for http/https).

SANDBOX: never imports app.py; one `register(app, **deps)`.
"""
import re

from flask import jsonify, render_template, session

_d = {}

KEY_RE = re.compile(r'[a-z][a-z0-9_-]{1,39}')
MAX_CHANGES = 5000
_GONE = 'This app is not in the list. Load the page again.'


class Refuse(Exception):
    """A plain message for the person who made the change."""


def list_apps(db):
    return [dict(r) for r in db.execute(
        'SELECT app_key, name FROM app_registry ORDER BY LOWER(name), app_key').fetchall()]


def access_by_user(db):
    """{user id: [app keys]}"""
    out = {}
    for r in db.execute('SELECT user_id, app_key FROM app_access ORDER BY app_key').fetchall():
        out.setdefault(r['user_id'], []).append(r['app_key'])
    return out


def _ids(value, what, ok):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_CHANGES or not all(ok(v) for v in value):
        raise Refuse(f'The list of {what} is not correct. Load the page again.')
    return sorted(set(value))


def _is_uid(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 31


def _is_key(v):
    return isinstance(v, str) and bool(KEY_RE.fullmatch(v))


def _change(db, pairs_add, pairs_remove):
    """Write the changes; returns {user id: (added keys, removed keys)} with
    only what really changed. The caller commits."""
    done = {}
    for key, uid in pairs_remove:
        if db.execute('DELETE FROM app_access WHERE app_key=%s AND user_id=%s',
                      (key, uid)).rowcount:
            done.setdefault(uid, ([], []))[1].append(key)
    for key, uid in pairs_add:
        if db.execute('INSERT INTO app_access (app_key, user_id, granted_by) VALUES (%s, %s, %s) '
                      'ON CONFLICT DO NOTHING', (key, uid, session.get('user_id'))).rowcount:
            done.setdefault(uid, ([], []))[0].append(key)
    return done


def _audit(db, done, names):
    """One audit row for each user whose access changed: the full list of apps
    before and after."""
    now = {}
    for r in db.execute('SELECT user_id, app_key FROM app_access WHERE user_id = ANY(%s)',
                        (list(done),)).fetchall():
        now.setdefault(r['user_id'], set()).add(r['app_key'])
    for uid, (added, removed) in sorted(done.items()):
        after = now.get(uid, set())
        before = (after - set(added)) | set(removed)
        _d['log_audit_save'](db, 'USER_APP_ACCESS', 'user', uid,
                             before={'connected_apps': ', '.join(sorted(before))},
                             after={'connected_apps': ', '.join(sorted(after))},
                             detail=f"{names.get(uid, '')} added={','.join(added) or '-'} "
                                    f"removed={','.join(removed) or '-'}")


def change_for_user(db, uid, username, body):
    """The Edit User dialog: body = {'add': [app keys], 'remove': [app keys]}.
    The caller holds the users row and commits. Raises Refuse."""
    if not isinstance(body, dict):
        raise Refuse('The list of apps is not correct. Load the page again.')
    add = _ids(body.get('add'), 'apps', _is_key)
    remove = _ids(body.get('remove'), 'apps', _is_key)
    if set(add) & set(remove):
        raise Refuse('The list of apps is not correct. Load the page again.')
    if add:
        # KEY SHARE: an admin who removes the app at this moment waits.
        found = db.execute('SELECT app_key FROM app_registry WHERE app_key = ANY(%s) '
                           'ORDER BY app_key FOR KEY SHARE', (add,)).fetchall()
        if len(found) != len(add):
            raise Refuse(_GONE)
    done = _change(db, [(k, uid) for k in add], [(k, uid) for k in remove])
    if done:
        _audit(db, done, {uid: username})
        a, r = done[uid]
        db.after_commit(lambda: _d['syslog_logger'].info(
            f"APP_ACCESS_CHANGE user_id={uid} added={','.join(a) or '-'} "
            f"removed={','.join(r) or '-'} by={_d['actor']()}"))


def _page():
    return render_template('connected_apps.html', user=_d['get_current_user']())


def _data(db):
    apps = db.execute(
        'SELECT app_key, name, description, url, version, '
        '       registered_at::timestamptz AS registered_at, '
        '       last_seen_at::timestamptz AS last_seen_at '
        'FROM app_registry ORDER BY LOWER(name), app_key').fetchall()
    people = db.execute(
        "SELECT id, username, COALESCE(NULLIF(display_name, ''), username) AS name, "
        '       COALESCE(is_app_user, 0) AS app_user, COALESCE(is_app_admin, 0) AS app_admin, '
        '       COALESCE(is_locked, 0) AS locked, COALESCE(pending_approval, 0) AS pending '
        'FROM users ORDER BY LOWER(display_name), username').fetchall()
    given = {}
    for uid, keys in access_by_user(db).items():
        for k in keys:
            given.setdefault(k, []).append(uid)
    out = _d['ts_out']
    return {'success': True,
            'apps': [{'key': a['app_key'], 'name': a['name'], 'description': a['description'],
                      'url': a['url'] if re.match(r'https?://', a['url'], re.I) else '',
                      'version': a['version'], 'registered_at': out(a['registered_at']),
                      'last_seen_at': out(a['last_seen_at']),
                      'users': given.get(a['app_key'], [])} for a in apps],
            'people': [{'id': p['id'], 'name': p['name'], 'username': p['username'],
                        'app_user': bool(p['app_user']), 'app_admin': bool(p['app_admin']),
                        'blocked': bool(p['locked'] or p['pending'])} for p in people]}


def _with_db(f):
    db = _d['get_db']()
    try:
        return f(db)
    except Refuse as e:
        db.rollback()
        return jsonify({'success': False, 'error': str(e)}), 409
    finally:
        db.close()


def _data_view():
    return _with_db(lambda db: jsonify(_data(db)))


def _save_access(key):
    body = _d['json_obj']()

    def run(db):
        add = _ids(body.get('add'), 'users', _is_uid)
        remove = _ids(body.get('remove'), 'users', _is_uid)
        if set(add) & set(remove):
            raise Refuse('The list of users is not correct. Load the page again.')
        # Users first, then the app: the order of the Edit User dialog.
        names = {r['id']: r['username'] for r in db.execute(
            'SELECT id, username FROM users WHERE id = ANY(%s) ORDER BY id FOR KEY SHARE',
            (add + remove,)).fetchall()}
        if set(add) - set(names):
            raise Refuse('A user in this list was deleted. Load the page again.')
        app_row = db.execute('SELECT name FROM app_registry WHERE app_key=%s FOR KEY SHARE',
                             (key,)).fetchone()
        if not app_row:
            raise Refuse(_GONE)
        done = _change(db, [(key, u) for u in add], [(key, u) for u in remove])
        if done:
            _audit(db, done, names)
        else:
            _d['log_audit'](db, 'USER_APP_ACCESS', 'connected_app', key,
                            detail=app_row['name'], no_change=True)
        data = _data(db)
        db.commit()
        _d['syslog_logger'].info(
            f"APP_ACCESS_CHANGE app={key} added={sum(len(a) for a, _ in done.values())} "
            f"removed={sum(len(r) for _, r in done.values())} by={_d['actor']()}")
        return jsonify(data)
    return _with_db(run)


def _remove_app(key):
    """Take an app off the list, with the access of all its users. An app that
    is still in use writes its row again when it starts, with no users."""
    body = _d['json_obj']()

    def run(db):
        row = db.execute('SELECT * FROM app_registry WHERE app_key=%s FOR UPDATE', (key,)).fetchone()
        if not row:
            raise Refuse(_GONE)
        users = [r['user_id'] for r in db.execute(
            'SELECT user_id FROM app_access WHERE app_key=%s ORDER BY user_id', (key,)).fetchall()]
        if body.get('expected') != len(users):
            raise Refuse('The users of this app changed. Load the page again.')
        _d['log_audit'](db, 'CONNECTED_APP_REMOVE', 'connected_app', key, detail=row['name'],
                        before={**dict(row), 'user_ids': users})
        db.execute('DELETE FROM app_registry WHERE app_key=%s', (key,))
        data = _data(db)
        db.commit()
        _d['syslog_logger'].info(
            f"CONNECTED_APP_REMOVE app={key} users={len(users)} by={_d['actor']()}")
        return jsonify(data)
    return _with_db(run)


def register(app, **deps):
    """deps: get_db, admin_required, json_obj, log_audit, log_audit_save,
    syslog_logger, ts_out, get_current_user, actor (() -> username)."""
    _d.update(deps)
    adm = deps['admin_required']
    base = '/settings/connected-apps'
    app.add_url_rule(base, 'connected_apps_page', adm(_page))
    app.add_url_rule(base + '/data', 'connected_apps_data', adm(_data_view))
    app.add_url_rule(base + '/<key>/access', 'connected_apps_access', adm(_save_access),
                     methods=['POST'])
    app.add_url_rule(base + '/<key>/remove', 'connected_apps_remove', adm(_remove_app),
                     methods=['POST'])
