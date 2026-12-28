"""Small request / SQL helpers that app.py and its modules share.
Imports nothing of the app."""
from flask import abort, jsonify, make_response, request


def _read():
    try:
        data = request.get_json(force=True, silent=True)
    except RecursionError:      # absurd nesting
        return None
    return data if isinstance(data, dict) else None


def json_obj():
    """The request's JSON body as a dict — {} for a missing, invalid or
    non-object body. Only for a route that refuses or ignores an empty body;
    one that would write its defaults from {} uses json_body()."""
    return _read() or {}


def json_body():
    """json_obj(), but a missing, invalid or non-object body is a 400."""
    data = _read()
    if data is None:
        abort(make_response(jsonify({'success': False,
                                     'error': 'The request is not correct.'}), 400))
    return data


def like_pattern(q):
    """A bound LIKE / ILIKE pattern that matches `q` anywhere, its own
    % _ \\ taken literally."""
    return '%' + str(q).replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
