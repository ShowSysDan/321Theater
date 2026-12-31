# 321Theater — notes for Claude

3·2·1→Theater is a Flask production-advance / day-of-show management tool for
Dr. Phillips Center. Most of the app is in a single large `app.py`; HTML lives
in `templates/`, static assets in `static/`.

## EVERY session: bump the version and write a README changelog entry
Before committing ANY code/template/config change (docs-only changes exempt):
1. Bump `APP_VERSION` in `app.py` — semantic versioning: bug fix → PATCH,
   new feature → MINOR (reset PATCH to 0), breaking schema / re-init → MAJOR.
2. Update README.md: the **Current version** line near the top AND a new
   entry at the top of the **Version history** list describing what changed
   and why (match the existing entries' style; end with which deployment
   target(s) need redeploying).
3. Include the bump + README entry in the same commit as the change.
Full rules live in README.md → "Version Numbering". Do not skip this — the
version shows in every page's sidebar footer and is how the user verifies a
deploy actually took.

## EVERY text change: write it in Simplified Technical English (3.98.1)
All text people read in the app (help, hints, tooltips that are sentences,
confirm / alert / toast text, flash and JSON error / success messages) and
README.md (all but the Version history entries before 3.98.1) follow
ASD-STE100 Issue 9. `STE_STYLE.md` is the house guide: scope, the rules,
this app's glossary of technical nouns / verbs, and the word table that
`python3 tools/check_ste.py <files>` reads (static; a guide with false
positives on labels and code). Labels (buttons, tabs, headings, column
names) are kept as they are. Out of scope for now: PDF templates (a text
change cuts a new export version of every show), e-mail bodies, AI prompts,
log / audit text, code comments, this file. New Version history entries are
written in STE too.

## EVERY schema change: update DB_SCHEMA.md in the same commit
`DB_SCHEMA.md` documents every table and column (purpose, type / default /
FK, and a note on what it holds, allowed values, what NULL / 0 / 1 mean).
Any change that adds, drops, renames or re-purposes a table or column in
`init_db.py` (PG_SCHEMA or `_apply_column_migrations`) also updates
DB_SCHEMA.md — a new value or rule for an existing column too, not just new
names. Then run `python3 tools/check_schema_doc.py` (static, no DB needed;
exit 1 lists every missing / stale table or column) and fix anything it
reports before committing. It checks names only — keep types and notes right
by hand. A DB_SCHEMA.md-only edit is docs-only (no version bump).

## Database: PostgreSQL-native, PostgreSQL ONLY (3.0.0+)

**There is no SQLite anywhere.** The SQLite backend, the `advance.db`
bootstrap, `db_type`, the SQL-dialect translation layer and the silent
fallback connection were all removed in 3.0.0. Don't reintroduce any of them,
and don't write "portable" SQLite/PG code or `if backend == …` branches.

- **Config:** `PG_*` keys in the app's `.env` (3.4.0), resolved by
  `db_adapter.read_db_settings()` (cached 30 s) through `app_config.layered()`:
  each key comes from the process env, then the `.env` file, then (legacy,
  deprecated, per key) `db_config.ini [postgresql]` / `THEATER_DB_CONFIG`.
  That is the ONLY bootstrap: `app_settings` and all data live in PostgreSQL.
  See "Server config" below.
- **No fallback, fail loud:** `db_adapter.connect()` / `get_db()` RAISE
  `db_adapter.DatabaseUnavailable` when PG is unconfigured or unreachable.
  Requests get a 503 (app-level errorhandler; JSON for API/XHR). Background
  jobs catch it and skip the run with an ERROR log (see
  `run_scheduled_pdf_emails`, `run_no_labor_alerts`, prism auto-sync). The
  gateway OTP API fails closed via `_gateway_db()`. `get_app_setting()`
  returns the caller's default on an outage (logged), so a job can never act
  on stale settings; it only sees defaults and then fails at `get_db()`.
  Inside a GET/HEAD request (only) values are memoized in `g` (3.94.0,
  `_app_setting_memo`; module flags load in one query); `_put_app_setting`
  clears it. Never memoize outside a request or on a failed read.
  History: the old silent SQLite fallback made the scheduled-email job read
  `advance_email_enabled='0'` from the bootstrap and send nothing. That class
  of bug is now impossible. Keep it that way: **never catch
  DatabaseUnavailable and carry on with made-up data.**
- `get_db()` hands out a connection from a small **per-process pool**
  (3.3.0, `db_adapter._ConnectionPool`; search_path set via startup
  `options`), so it's safe from background threads. Always `close()` — that
  RETURNS it (rolled back first, so an uncommitted write is discarded exactly
  as a real close did). Opening a connection costs ~10 ms (TCP/TLS + SCRAM +
  backend fork) and cold backends run their first queries slowly; before the
  pool, connects were most of every page's time (show page: 10 connects,
  ~100 of its ~160 ms). Pool rules — keep them:
  - Nothing waits on the pool: empty → open a new connection; full → close
    the returned one. `PG_POOL_MAX_IDLE` in .env (legacy ini `pool_max_idle`) caps
    IDLE connections per process (default 4 → 16 per 4-worker server; 0 =
    the old connect-per-call behavior). Mind PG's `max_connections`
    (default 100) across servers + the sister apps sharing the DB.
  - A connection that touched SESSION state (session-level advisory lock,
    `SET`, `LISTEN`, temp table, `PREPARE`, or `.raw`) is closed, not pooled
    (`_leaves_session_state()`) — e.g. file_store's migration lock. Don't
    add session-state SQL expecting it to persist across `get_db()` calls.
  - A dead idle connection (PG restart) is replaced transparently on its
    FIRST statement only (safe: nothing in that transaction can have
    committed); later failures surface as before. A still-down PG raises
    DatabaseUnavailable from that reconnect, so outages still 503.
  - After `close()` the wrapper refuses all use (InterfaceError) — the real
    connection may already be lent to another thread.
  - Explicit-settings `db_adapter.connect(settings)` and `raw_connect()`
    (init_db migrations, tests) are never pooled.

### Writing SQL (native psycopg2, sent VERBATIM)
`db_adapter.DBConnection.execute()` hands SQL straight to psycopg2 (DictCursor
rows: `row['col']`, `row[0]`, `.get()`, `dict(row)`). No rewriting happens, so:
- Placeholders are `%s` (never `?`). IN-lists: `','.join(['%s'] * len(ids))`
  (NOT `'%s' * n`, which `join` splits into characters).
- Upserts: `INSERT … ON CONFLICT (cols) DO UPDATE SET c = EXCLUDED.c` or
  `ON CONFLICT DO NOTHING`. The conflict target must match a real unique
  index/PK.
- New ids: `INSERT … RETURNING id` then `cur.fetchone()['id']`. There is no
  `lastrowid` and no hidden `lastval()` call. NEVER re-find a new row with
  `SELECT … ORDER BY id DESC LIMIT 1` — with 4×4 workers it can return another
  request's row (eight such lookups were fixed in 3.0.1).
- **Types:** never use `REAL` — in PostgreSQL it's 32-bit float4 (~7 digits;
  SQLite's REAL was 64-bit). Money/rates/hours are `DOUBLE PRECISION` (what
  the Python float math expects; `NUMERIC` would hand back `Decimal` and break
  float arithmetic + JSON). Booleans stay `INTEGER` 0/1 (compare `= 1`).
- **Clocks:** `CURRENT_TIMESTAMP`/`NOW()` are the PG server's *local* time
  (SQLite's were UTC). A column must be written and compared on the SAME
  clock: DB-defaulted timestamps → compare with `NOW() - INTERVAL …`;
  columns you stamp from Python → compare with the same Python clock.
- **Sending timestamps to browser JS (3.3.3):** select the column as
  `col::timestamptz` (PG interprets the naive DB-clock value in its session
  zone) and serialize with `_ts_out()` → ISO with offset; parse in JS with
  `parseServerTime()` (app.js). Never append 'Z' to a server time in JS and
  never feed a jsonify'd naive datetime (its "GMT" label is false) to
  `new Date()`. Plain dates: send ISO (`_normalize_row_dates` /
  `_iso_dates_deep`). "Today" in JS = `localTodayIso()` / `localIsoDate(d)`
  (base.html head), never `new Date().toISOString().slice(0,10)` (UTC).
  Python-clock columns (cluster_instances, prism_sync_log.started_at,
  prism_events.last_synced_at) are compared only with the same Python clock.
- **Precision:** PG timestamps carry microseconds and `jsonify()` renders a
  datetime as a whole-second HTTP date — any timestamp used as a round-trip
  cursor must be sent as `isoformat()` (see `_sync_cursor()`), or `> since`
  keeps re-matching the last row.
- Time math: `NOW() - INTERVAL '60 seconds'`. String literals are
  single-quoted: `status="active"` is a COLUMN reference in PG (that bug 500'd
  the public show PDFs until 3.0.0). Case-insensitive match: `ILIKE`.
- **Literal `%` in SQL that also has params must be `%%`**, or better, bind
  the pattern (`LIKE %s` with `'prefix_%'`). With no params the adapter passes
  `None`, so param-less literals like `LIKE 'syslog_%'` are fine.
- A `?` in SQL text is now just a `?` (it used to be blindly rewritten), but
  bind user-facing text as a parameter anyway.
- PG returns `date`/`datetime`/`Decimal` objects. Coerce with `_as_date()` /
  `_as_dt()` (app.py) before date math, and `json.dumps` row snapshots with
  `default=str` (a bare dumps raises and, inside never-raise helpers like
  `log_audit`, the row silently vanishes; this dropped every
  snapshot-bearing EDIT/DELETE audit entry on PG until 2.18.0).
- Years past 9999 (PG allows them, Python doesn't): db_adapter's SAFE_*
  casters read such a DATE / TIMESTAMP as None (syslog
  `DB_DATE_OUT_OF_RANGE`) and app.py `_refuse_big_years` (before_request)
  400s any write carrying a 5+-digit-year date (3.79.2). Keep both.
- `DATE` columns can't be compared to `''` or `LIKE`d without a cast
  (`CAST(show_date AS TEXT) ILIKE %s`).
- Errors: any exception rolls the transaction back before re-raising (PG
  aborts the whole transaction on error). UniqueViolation →
  `db_adapter.DBIntegrityError`; other integrity errors are psycopg2's own.
- **Never-raise side helpers use `with db.savepoint():` (3.87.2)** —
  `log_audit`, `create_notification`, `notify_users`, mention sync, contact
  sync, save_advance's arts-group / field-alert steps. Inside a savepoint a
  failed statement rolls back to the savepoint only, so a swallowed audit /
  notification error can no longer silently discard the caller's save
  (before, the adapter rolled back the WHOLE transaction and the route still
  answered success). A new helper that swallows DB errors on the caller's
  connection must do the same.
- Shared small helpers (3.87.2): `_put_app_setting(db, key, value)` is the
  one app_settings overwrite upsert (caller commits); `_show_write_refusal(
  show_id)` is the JSON show-write preamble (access, then the raw read-only
  rule); `_is_asset_authority()` = admin / content admin / asset manager.

### Schema (init_db.py)
- Every table / column is documented in `DB_SCHEMA.md`; a schema change
  updates it in the same commit (see the rule at the top of this file).
- `PG_SCHEMA` (CREATE TABLE/INDEX IF NOT EXISTS) + `_apply_column_migrations`
  (ADD COLUMN IF NOT EXISTS …) are the whole schema. `migrate_db_postgres()`
  runs both on every startup. `python3 init_db.py` also seeds a FRESH
  install: seeds only go into EMPTY tables, and admin/admin123 only when
  `users` is empty (shared cross-app directory). Never make startup seed.
- **Startup migrations run in every worker on every start.** They're
  serialized by an advisory lock and must stay LOCK-FREE when there's nothing
  to do: `_already_applied()` skips any ADD COLUMN / DROP NOT NULL / CREATE
  INDEX / CREATE TABLE the catalog already shows, because PG takes the table
  lock before honouring `IF NOT EXISTS` (that deadlocked live requests and
  locked the cross-app `shared.users` on every restart until 3.0.1). New
  migration statements must be one of those recognised forms, or be a
  data backfill that only touches rows it changes, wrapped via `_backfill()`
  (savepoint). One-time backfills must be gated on "table just created" —
  the old every-start billable-items backfill silently re-enabled charges
  PMs had removed.
- New table → add to `PG_SCHEMA` (and `SHARED_TABLES` if it belongs in the
  shared schema). New column on an existing table → add it to the
  CREATE TABLE *and* an `ADD COLUMN IF NOT EXISTS` line, so fresh installs
  and upgrades converge (a fresh install and an upgraded DB were verified
  column-for-column identical in 3.0.0; keep it so).
- **`PG_SCHEMA` is split on `;` with no real parser.** Keep every statement
  self-contained and never put a `;` inside a string literal. Full-line `--`
  comments are stripped before the split (2.42.0). A `;` in 2.38.0's
  venue_colors comment once glued comment-tail onto the CREATE TABLE, so the
  table was never created ("Failed to load venue list").

### Verifying SQL changes
There's no SQLite to test against: test against a real PostgreSQL (the 3.0.0
work used a local PG 16). A cheap static check that catches syntax, unknown
tables/columns and bad ON CONFLICT targets is to `PREPARE` each statement
(with `%s` → `$n`) against a migrated schema.

## Server config: ONE file, `.env` (app_config.py, 3.4.0)
- Everything per-MACHINE lives in `.env` (path override `THEATER_ENV_FILE`):
  `SECRET_KEY`, `PG_*`, `S3_*`, `TEST_MODE`, gateway/proxy keys. Documented in
  `.env.example`. Read config through `app_config.get()/get_bool()` (process
  env first — systemd `EnvironmentFile=` — then the file, parsed with
  systemd's quoting rules so CLI and service agree), not `os.environ`.
  `app_config` must stay dependency-free (db_adapter/s3_storage import it).
- `db_config.ini` is a deprecated per-key FALLBACK so running installs don't
  break while porting (`CONFIG_LEGACY` log, Settings → Database lists the
  keys; `python3 app_config.py [--export]`). Keep the fallback until the
  user says every server is ported; don't add new keys to the ini.
- New per-machine setting → a `.env` key (+ `.env.example`), never
  `app_settings` if it must differ between servers sharing one DB.
- `.env` values are in the service's ENVIRONMENT, which children inherit.
  Any subprocess that doesn't need the app's secrets (anything touching
  uploaded files, third-party code) gets `env=app_config.child_env(...)`
  (drops PG_*/S3_*/SECRET_KEY/GATEWAY_SHARED_SECRET/PGPASSWORD): soffice,
  the Prism node bridge, pg_dump (+ PGPASSWORD) already do.
- `app_config.py --export` must stay print-only and decide from the .env
  FILE (never the shell env); it must never emit a key the file has.

## TEST_MODE (test/staging install, 3.4.0) — keep every gate
`TEST_MODE=1` in `.env` → `app.TEST_MODE` (read once at import). A test
server may share production's database, so it must never act for production:
- No cluster membership: `start_cluster_heartbeat()` no-ops,
  `get_cluster_status()` returns early (no peer read), `am_i_leader()` is
  False before anything else (even `cluster_force_leader=always`),
  `/internal/cluster/primary` → 503 `reason=test-mode`. Hence every
  leader-gated job skips — new side-effecting jobs just need the usual
  `am_i_leader()` gate. `run_hourly_maintenance` is the one exception: in
  TEST_MODE it runs host-locked (own DB housekeeping).
- Email: `_send_email()` is the single chokepoint — delivers only to
  `_test_mode_email_allowlist()` (reachable admin-ROLE accounts via
  `_audience_emails(db, ['admin'])` — never `is_app_admin` — plus
  `TEST_MODE_EMAIL_ALLOWLIST`), subject prefixed `TEST_INSTANCE_TAG`; the rest
  are logged to email_outbox_log as not sent; returns False when nobody is
  left so callers never write a "sent"/dedup row. Never add a send path that
  bypasses `_send_email()`.
- **Test shows never e-mail (3.106.2, the owner's call; all servers, not only
  TEST_MODE):** `_send_email()` refuses any send whose `error_context` names a
  show with `is_test = 1` (`_is_test_show`, logged as not sent). So EVERY show
  e-mail must pass `show_id` in its context. Planners skip test shows
  themselves, so no job retries one. Bells still work. Person-to-person inbox
  messages are not show e-mails and still go out.
- Syslog keeps forwarding; `_SYSLOG_FORMAT` (the message body both the
  stderr and the remote handler use) starts every message with
  `[TEST INSTANCE]`.
- UI: `test_mode` from `inject_version()` → badges in base.html (sidebar,
  rail, mobile header), login.html, `[TEST]` title prefix.

## Syslog — full header, app name 321Theater (3.6.3)
- `syslog_logger` is logger `'showadvance'`: the name is kept because
  db_adapter / app_config / s3_storage log through it by that name, and it
  never reaches the output. stderr line: `321Theater: ` + `_SYSLOG_FORMAT`.
- The remote handler is a UDP `SysLogHandler`, which adds only `<PRI>`, so
  `_SyslogWireFormatter` writes the rest of the header: `rfc3164` (default)
  `Mmm dd hh:mm:ss host 321Theater: body` or `rfc5424`
  `1 <ISO ts> host 321Theater <pid> - - body` (app_setting `syslog_format`,
  Settings → Server & Logs → Syslog). Without a timestamp + hostname a
  collector can't split out the app name: until 3.6.3 the APP column was
  blank and `showadvance:` sat in the message. Keep the name in
  `SYSLOG_APP_NAME`, month names English (never `%b`, it's locale-bound),
  `append_nul = False`.
- A save reconfigures only the worker that served it, so every worker
  re-reads the `syslog_%` settings once a minute (`syslog_settings_refresh`
  job, NOT leader-gated: the handler is per-process) and rebuilds only when
  they changed, under `_syslog_reload_lock`. A DB outage keeps the current
  handler; a handler that fails to build is retried every tick and logged
  once per settings value.

## LibreOffice conversions — `_libreoffice_convert_to_pdf` is the ONE way (3.49.0)
Every input is an upload (show attachments merged into the advance PDF,
Projects previews). The function: converts only real Office containers
(`_lo_prepare`: zip / OLE / RTF magic — HTML or XML under an office name made
LibreOffice fetch loopback URLs); neutralises RTF field / link control words
(`_RTF_NEUTRALIZE` — INCLUDEPICTURE embedded server-local files despite the
profile); runs with a fresh profile seeded with `_LO_HARDENED_XCU`, TMPDIR in
the work dir, `child_env()`, `prlimit` CPU / core limits, in its OWN process
group killed on timeout / error (/usr/bin/soffice is a shell script —
killing it alone orphaned soffice.bin at full CPU); at most `_LO_SLOTS` (3)
per SERVER (3.101.0, `server_unit.HostSlots`). Never call soffice any other way, and never `preexec_fn` (unsafe
in threaded workers).

## Form fields are RETIRED, never deleted (3.87.0) — no data loss, keep every rule
- `retired_at` on `form_sections`, `form_fields`, `schedule_meta_fields`.
  The delete routes RETIRE (`FIELD_RETIRE` / `SECTION_RETIRE` /
  `SCHED_FIELD_RETIRE`, undo-able update kinds); `…/restore`; `…/purge` = the
  only hard DELETE, refused unless retired AND no show holds data
  (`_adv_key_data_counts` / `_sched_key_data_counts`: non-blank value, live
  field attachment, pdf_submission). A section purge needs it EMPTY (the FK
  cascades fields). Never reintroduce a hard delete of a definition with data.
- A retired row keeps its key for good (UNIQUE): never make the index partial,
  never let a new field adopt old shows' values. `_ADV_PROTECTED_KEYS` can't
  be retired; nor an advance key a live schedule field mirrors.
- `get_form_fields_for_template(include_retired=False)` / `get_schedule_meta_fields(…)`
  default to the LIVE form (new input, pickers, `/api/form-fields`). Per-show
  surfaces load with `include_retired=True` and filter with
  `_adv_sections_for_show` / `_sched_meta_fields_for_show` (show page, schedule
  PDF: retired items appear only where the show has a value). The advance PDF
  passes everything (its template prints only fields with a value — keeps
  every other show's HTML / export hash identical). A field in a retired
  section counts as retired (`f['retired']`; SQL `_ff_live_sql(alias)`).
- A live schedule field may link only to a live advance field (`_sched_link_refusal`: add, edit, restore, Undo).
- Live-only readers: field-change alerts (retire also clears
  `field_alert_state`), AI Extract hints, arts-group auto-create, piano
  one-per-form, `_pm_show_progress`, readiness `counted` (retired stay `known`),
  clone (skips retired values). Readers that keep retired rows: history labels,
  `_schedule_meta_allowed` (legacy shows must still save / restore), reports
  (labelled "(retired)"), merge catalog, PDF designer catalog, find_module,
  pdf_form lookups, pdf_template delete guard. A NEW reader picks one side on
  purpose.
- Edits never hide data: `_adv_legacy_values()` → show.html renders a stored
  value the definition can't show as a "(no longer an option)" choice / legacy
  multi-select box (`.multi-check-legacy`, ignored by auto-select) / "Saved
  value" note; app.js `_advSetValue` + `_advKeepUnshowable` keep the poll from
  adopting a value the control can't show into the baseline (so no save
  posts the stand-in). Values with no definition at all (hard-deleted before
  3.87.0) are listed in Settings and `…/recover` recreates them retired.
- 3.87.1: a conditional (show_when) option hides / resets / clears a saved
  value ONLY when a trigger changed on this page (`_condTriggerEdited` vs
  `_advBaseline`; `el._condEdited`) — never on page load. `edit_form_field`
  409s a type change into / out of `_FIELD_TYPES_NO_SWITCH` while shows hold
  data. A retired schedule MIRROR field shows by its advance value only on
  shows created before `retired_at` (`_sched_meta_fields_for_show(…,
  show_created)` == `_sched_key_data_counts`, keep them equal). A field in a
  retired section is purgeable. Readiness enforces a retired required key /
  cue only where the show answered it (`live_known`). Orphan scan also covers
  attachments + pdf_submissions (`kind`). Show merge fills schedule_meta
  blanks and moves pdf_submissions the keeper lacks.

## Settings menu (3.57.0) — ONE grouped menu, nothing nested
- `templates/_settings_nav.html` is THE Settings navigation: groups You /
  People / Shows & Paperwork / Communication / Features / Activity / Server.
  Each entry = (key, label, href, in-page?, visible, description, search
  words); visibility mirrors the route's own rule (display only). The old
  22-tab strip and the System sub-tab row are gone; every former System
  pane is a top-level item. Pane keys = `#hash`es, unchanged (`#system` is
  an alias for `#messages`), so old links keep working.
- settings.html: `switchSettingsTab(name)` is the one pane switcher (list
  `ALL_STABS`; loaders per pane live there); `switchSystemTab` is an alias.
  A new pane = a `stab-<key>` div + its key in `ALL_STABS` + an entry in
  the menu. A new separate Settings page = an entry + `{% block main_class
  %} settings-shell{% endblock %}` + `settings_nav_open('<key>')` right
  after its `.page-header` and `settings_nav_close()` at the end of its
  content block; no "← Settings" button.
- Width: `.settings-shell` widens `.main-content` by the menu's width so
  content keeps its 1315px. Under 1360px, on phones (mobile.css), or when
  hidden with « (localStorage `settings.navHidden`), the menu folds into
  the one-line "Settings [jump ▾]" select above the content.
- "God Mode" is labelled **Who's Online** (pane key stays `godmode`).
- 3.97.0: Features group also lists `projects-access` (/settings/projects),
  `spot`, `prism` — those pages call `settings_nav_open('<own key>')`.
  Settings → Email: each card's Save posts ONLY its keys
  (`savePdfEmailSettings(group)`, `_PDF_EMAIL_GROUPS`); the route writes only
  keys it receives — keep both.

## Settings → About 321Theater + server dependencies (3.50.0)
- `/settings/about` (`about_page`, `templates/about.html`, admin) is a shell;
  its data is `/settings/about/data` (`about_data` → `_about_build()`),
  cached per worker `_ABOUT_TTL` (10 min) under `_ABOUT_LOCK`, `?refresh=1`
  re-runs. All facts come from `system_info.py` (dependency-free, never
  imports app.py, never raises; fixed argv, LANG=C, `child_env()`, no root:
  dpkg-query, `apt list --upgradable`, `apt-config`, `systemctl show`,
  /proc). Read-only: the app NEVER runs apt or anything that changes the
  server — updating is Debian's job (unattended-upgrades) or `sudo bash
  install.sh`. Debian-family only; elsewhere the package sections are empty.
- A new system program the app shells out to → an entry in
  `_SYSTEM_PROGRAMS` (binary, Debian packages, purpose, what breaks without
  it, level error / warn / info). A new requirements.txt package → a plain
  purpose in `_PY_PURPOSES`. Purposes must not name the Projects module.
- `_DEPS_PROBLEMS` (computed once per process at import: missing / too-old
  requirements, missing level-'error' programs) → `deps_alert` from
  `inject_version()` → a red banner in base.html for ADMINS only, and the
  `STARTUP_DEPS` / `STARTUP_DEPS_MISSING` syslog lines each worker writes
  at start. That is how a release needing `install.sh` shows itself after
  a plain git pull + restart.
- install.sh (root, Debian): `pkg_installed()` (dpkg status "ok installed" —
  never `dpkg -s`, which succeeds for removed-with-config packages);
  upgrades LibreOffice with `--only-upgrade`; installs `unattended-upgrades`
  and writes `/etc/apt/apt.conf.d/20auto-upgrades` ONLY when no such file
  existed before the script ran (an admin's own config is kept; one the
  package itself just wrote is replaced).

## Request bodies and small shared rules (3.49.0 review)
- JSON bodies: `web_util.py` (imports nothing of the app; app.py keeps the names `_json_obj` / `_json_body`).
  `json_body()` = the body as a dict, else a JSON 400: use it on every route that would write defaults from an
  empty body. `json_obj()` = a dict or {}: only where the route itself refuses or ignores {}. Never
  `request.get_json() or {}`. `like_pattern(q)` is THE LIKE / ILIKE escape.
- 3.106.1 shared helpers: role decorators = `_role_required(allowed)`; signed out = `_to_login()` (keeps the
  query string); rate limits = `@_rate_limit(...)` on the route. JS `_esc()` / `escJsAttr()` are defined once in
  the base.html head: never write a copy. PDFs from uploaded or typed content pass
  `url_fetcher=render_upload.data_only_fetcher()`. Whole-number app_settings = `_int_setting`. The db_config.ini
  path is `app_config.INI_PATH` only. Uploads are read with `_read_upload` (Settings size limit, optional PDF check).
- `str.isdecimal()`, not `isdigit()`, before `int()`. The app must parse on Python 3.11 (no nested same quotes in
  an f-string).
- Many shows for one user: `accessible_show_ids(user_id, ids)`, never `can_access_show()` in a loop.
- A session that cannot be READ sets `db_down` → 503 (`_refuse_without_session_store`, all but `login`); never
  treat a failed read as signed out. `/static/` does no session lookup.
- `_refuse_big_years` also refuses years before 1900. `_SPAN_FILL_MAX` (1098 days, `_schedule_span_dates`) ==
  show.html `_loadRangeDates`.
- A replaced file always gets a NEW S3 key; the old object is deleted after the commit (`_delete_s3_quietly`).
- init_db: an index on a MIGRATED column goes only in `_apply_column_migrations` after its ADD COLUMN; ADD COLUMN
  lines carry their REFERENCES; a removed index goes in `_DROPPED_INDEXES`.
- Small colored text uses `var(--ok-text / --warn-text / --bad-text / --info-text / --violet-text / --pink-text)`,
  never a raw light hex. A Settings pane that loads once goes in `_STAB_LOAD_ONCE`. `LaborDays.move` (app.js) is
  the one way to move a labor day's PM and notes.
- Page scripts of Reports, Overhead crew and Asset Approvals are in `static/js/reports.js`, `overhead_crew.js`,
  `asset_approvals.js` (server values: `window.RPT_DATA` / `window.OH_DATA`).
- Jobs that claim notification rows to e-mail use `… WHERE id IN (SELECT …
  FOR UPDATE SKIP LOCKED)` — never wait on a row someone is marking read
  (that deadlocked against "mark all read").
- `_purge_show` first sets `chat_threads.show_id = NULL` (thread locks
  before the show row: a message send locks the thread, then the show).
- Count-then-insert limits (saved reports: per-user cap, send de-dup) take
  `pg_advisory_xact_lock(hashtext('saved_reports:<uid>'))` first; recipients
  in sorted order. Transaction-scoped only (the pool keeps the connection).

## PDF rendering (WeasyPrint) — always pass the shared font config
Every `HTML(...).write_pdf(...)` must pass `font_config=_wp_font_config()`
(security_module gets it as the `pdf_font_config` dep). Without it WeasyPrint
builds a new FontConfiguration per render and leaks ~250 KB of native memory
per PDF (found by the 3.0.1 soak). It's per-THREAD on purpose (Pango font
maps aren't shared across threads). Reuse is only safe because no PDF
template uses `@font-face` — if one ever does, revisit this.

## Cross-app user flags (`is_app_user` / `is_app_admin`) — NEVER used in this app
Two columns on the (shared-schema) `users` table — `is_app_user` and
`is_app_admin` — exist **only** for OTHER applications that share this user
directory. 321Theater lets an admin set them (Settings → user list → Edit User
modal, persisted in `edit_user()`) and reads them back **only** to render their
badges + modal checkboxes. They carry **no** behavior in this app.
**Never gate any 321Theater logic on these flags** — not auth, routes, sessions,
`@*_required` decorators, background jobs, or feature visibility. They are not a
permission system for this app; treat them as opaque values owned by the sister
apps. For a 321Theater access change, use this app's own flags instead
(`role` / `is_readonly` / `is_scheduler` / `is_asset_manager` /
`is_document_viewer`), never `is_app_*`.

## Connected Apps (connected_apps.py, 3.110.0) — who may use each OTHER app
- ONE `register(app, **deps)`; never imports app.py. Shared tables
  `app_registry` (each app upserts its OWN row at start; 321T only reads it,
  an admin can remove it) and `app_access` (app_key, user_id; written only by
  321T: `/settings/connected-apps` and the Edit User dialog's `app_access`
  {add, remove}). The rule above holds: never gate 321T on them.
- **The view `shared.app_access_check` is THE rule and a contract with other
  apps** (`init_db._ACCESS_VIEW_SQL`): not locked, not pending, is_app_user or
  is_app_admin, and an app_access row. A change bumps `_ACCESS_VIEW_VERSION`
  and only ADDS columns at the end (a DROP loses the apps' GRANTs). `users`
  columns it reads can't be dropped or retyped.
- Access never starts by itself: a new or re-registered app has no users.
  Changes are add / remove, never whole lists; one USER_APP_ACCESS audit row
  per changed user. Lock order: users row, then the registry row.
- App names, descriptions and URLs are untrusted (textContent / autoescape,
  link only http(s)). Both tables are RESTORE_BLOCKED.
- `APP_ACCESS_GUIDE.md` + `sister_app/theater_access.py` (stdlib only, copied
  into other apps) must stay in step with the view and the registry's CHECKs.

## Runtime / deployment
- Served by **Gunicorn, 4 workers × 4 threads** (`start.sh`); each worker imports
  the module independently, so `start_scheduler()` runs once per worker.
- Background jobs use **APScheduler** (`start_scheduler()` in app.py) and are
  **leader-gated** via `am_i_leader()` (cluster heartbeat in `cluster_instances`)
  so only one worker fires side-effecting jobs. Jobs with external side effects
  (email/SMS) must start with `if not am_i_leader(): return`.
- **One server, one unit (3.101.0) — keep it.** `gunicorn.conf.py` loads the
  app ONCE (`preload_app`) and forks the workers; `THEATER_PRELOAD=0` = one
  load per worker. So: nothing at module import may start a thread, keep a DB
  connection or take a lock — per-worker things (scheduler, identity, syslog
  handler) start in `app.start_runtime()` after the fork (`post_worker_init`, not
  `post_fork`: a stop during start-up was lost), and the migration
  runs once in the parent. SERVER work (start-up log lines, backups,
  `STARTUP_DEPS`, upkeep) is gated on `server_unit.is_lead()` — an flock held
  by one worker, taken over by the next when it dies. `am_i_leader()` = this
  server is the cluster leader AND this worker is its lead. A start-up log
  line outside `is_lead()` posts four times: don't. Limits that mean "per
  server" use `server_unit.HostSlots`; sign-in limits count in PostgreSQL
  (`rate_store.py`, table `rate_limits`, in-memory only while the DB is down).
- `get_db()` is context-free (a pooled connection per call, never shared
  while checked out) — safe to call from background threads, not just
  request handlers.

## Scheduled auto-emails (advance / production schedule PDFs)
- Job: `run_scheduled_pdf_emails()` — cron, top of every hour; does work at or
  after `pdf_email_send_hour`.
- Planner: `_plan_scheduled_emails(db, target_date)` — shared by the job and the
  Settings preview so they never disagree. Trigger is "due" when
  `0 <= days_until <= trigger_days`; dedup is all-time per
  `(show, pdf_type, trigger_days)` via `email_send_log`.
- Preview endpoint: `GET /settings/pdf-emails/preview` (Settings → Email → "Next
  Scheduled Send"). NOTE: the preview only exercises the planner + settings read
  in a request context. It does **not** prove the background send path works.
- Actual send: `_send_pdf_email()`. SMTP/recipient failures are recorded in the
  `email_send_errors` table and the Settings "Email Send Errors" panel.

## Labor billing math lives in TWO shared engines — never fork it
- `_calc_labor_cost_for_show()` (estimates) and `_calc_post_show_labor_cost()`
  (settlement actuals) feed the show-page tables AND every labor PDF
  (labor-estimate, pre-show-estimate, post-show-invoice, combined-invoice).
  Change billing behavior there, not in a template or JS.
- **Overtime:** >40h per technician per Monday–Sunday work week (within a
  show/event; the accumulator resets each Monday) bills at 1.5×, split by
  `_allocate_overtime()` with tech identity from `_ot_shift_key()` (crew id →
  requested name → per-position day-slot; on settlement actuals the crew id is
  the line's "Worked by" `post_show_labor.crew_member_id`, falling back to
  the schedule link). The 1.5× premium applies to the
  labor rate ONLY — per-crew billable extras (parking), including the
  fold-into-rate "hidden" mode, ride on OT hours at 1× and must never be
  multiplied. Training shifts neither bill nor accrue OT hours.
- Labor Scheduler / Overhead (3.97.0): load on date change (debounced, valid
  dates, From ≤ To — no Load button) and keep `?from=&to=` in the URL
  (`history.replaceState`); `setDefaultRange()` reads it first.
- The Post-Show tab's on-page total is reconciled against
  `GET /shows/<id>/post-show-labor/cost` (server math) — don't reintroduce a
  JS-only total.
- **Partial invoices (3.83.0):** every invoice / estimate PDF takes `?from=&to=[&undated=]`
  (`_invoice_period_from_request` → `InvoicePeriod`, `_invoice_period_resolve`).
  Labor filtering is the engines' `period` arg (OT still allocated over the
  WHOLE show first; extras count only in-range crew) — never filter engine
  output elsewhere. Gear = `_asset_line_period_bill` (day proration with
  cumulative rounding; consumables whole on their start date). External
  rentals + undated lines only when `undated`. Invariant: back-to-back ranges
  sum EXACTLY to the full invoice; full invoices render as before (no period
  = no new template vars).
- Per-day covering PM + day notes live in `show_labor_days`
  (`GET/PUT /shows/<id>/labor-days`); cover PM stores the contact NAME, same
  convention as the `production_manager` advance field.
- **Labor day presets** (2.37.0): `labor_presets` + `labor_preset_rows`
  (position, quantity, times, notes) — authored in Settings → Job Positions
  (`@scheduler_required`), applied from a day-block header dropdown. Apply is
  a SERVER-side transaction (`POST /shows/<id>/labor-presets/<pid>/apply`)
  that appends `quantity`×rows to `labor_requests` — deliberately unlike
  schedule templates' client-side DOM apply, because labor rows autosave
  individually (no bulk form save exists to catch a half-applied day).
  Presets never delete or alter existing requests.
- **Settle Now (3.6.0) — never auto-snapshot the settlement again.** Nothing
  copies `labor_requests` into `post_show_labor` until a person presses
  Settle Now (`POST …/post-show-labor/settle`) or Re-sync (`…/pull`), both via
  `_pull_and_mark_settled()` (row-locks the show so a double press can't pull
  a line twice). The old first-access `_ensure_post_show_labor()` (show page,
  Final + Combined Invoice) snapshotted weeks early and later schedule changes
  never reached the settlement — it is gone; don't add a pull to any read
  path. "Settled" = `shows.labor_settled_at` set OR the pre-3.6.0 marker
  (`post_show_notes` `_PSL_INIT_KEY`) — `_post_show_settlement()` /
  `_unsettled_show_ids()`. An unsettled show's Final / Combined Invoice bills
  NO labor and prints "Labor not settled yet". The one-time upgrade
  (`init_db._settle_now_upgrade`, gated on `labor_settled_at` being created)
  cleared only untouched automatic snapshots on shows not yet happened
  (POST_SHOW_LABOR_RESET audit rows) and marked every other show with
  settlement data settled.
- **A settlement line that a person deleted stays out (3.106.1):** the delete stamps
  `labor_requests.settlement_removed_at`; `_pull_scheduled_into_post_show` skips it (`kept_out`). Undo of the delete
  and `_settlement_reopen()` clear it; every route that changes a request's shift must call `_settlement_reopen()`.
  Overhead lines / templates also use `_labor_times`; every labor position id goes through `_labor_position()`.
- **Worked by** = `post_show_labor.crew_member_id` on every line (added-hours
  lines already used it as their technician). Pulls pre-fill it with the
  scheduled crew member. Tracking only: never on paperwork, and changing it
  on a regular line never re-resolves the rate (added-hours lines still do).
- **Labor times always read like a shift, left to right: In → Lunch 1 start →
  Lunch 1 end → Lunch 2 start → Lunch 2 end → Out** — every grid, form, quick
  fill, preset modal, the Post-Show grid and the labor PDFs (In | Breaks |
  Out). The compact grids (Labor Requests tab, Labor Scheduler, Overhead
  Crew) stack each lunch's start (S) over its end (E) in one column per
  lunch; keep DOM/Tab order in that same sequence.

## Technicians archive, comments outlive users (3.25.0) — keep history intact
- `crew_members.is_archived` / `archived_at`: **Archive** (`POST
  /settings/crew-members/<id>/archive`, `{"restore": true}` restores) is how a
  technician is removed. Labor lines (`labor_requests.scheduled_crew_member_id`,
  `post_show_labor.crew_member_id`, `overhead_labor_requests.scheduled_crew_member_id`)
  have NO FK, and every name on a past shift/report/PDF is a JOIN to
  crew_members — so a hard delete blanks history and cascades away the
  qualifications. `…/delete` refuses (409) anyone `_crew_work_history()` finds.
- Archived techs stay in `/api/crew-members` (flagged, sorted last); pickers
  filter with app.js `crewForPicker(list, isSelected)` + `crewLabel()` (kept
  only where the line already names them). Post-Show *Worked by* lists them
  under an Archived group (settling a past show). Server schedule writes call
  `_archived_crew_refusal()`. Reports include them as "Name (archived)";
  skills coverage counts active only.
- 3.25.1 (the user's call): archived techs are NOT listed in Settings →
  Technicians or the Skill Tracker (both query active only). They live on
  ONE page, `/settings/technicians/archived` (`archived_technicians_page`,
  `@scheduler_required`): skills, notes, work history, Restore, Work history
  (→ `/reports?tab=lines&tech=<id>`), Delete only with no shifts.
- `show_comments.user_id` is `ON DELETE SET NULL` + `author_name` (stamped at
  post and again by `delete_user`); readers LEFT JOIN users and fall back to
  `author_name`. Never go back to CASCADE.

## Show tabs are multi-user LIVE (3.32.0) — the model, keep every rule
Every form on the show page follows the Advance Sheet's model: the browser
remembers what the SERVER holds per field/row (a baseline), a save posts
ONLY what differs from it, and a poll merges other people's saves into
anything with no unsaved edit here. Nothing posts a whole form or list.
- **Advance** (`_advBaseline`, `saveAdvance` → `_saveAdvanceNow`, serialized;
  focused field's remote value parked in `_advPending`, applied on focusout):
  changed keys only; `save_advance`
  already writes only changed rows. `/sync/advance` (2 s) returns every
  field with `updated_at > cursor − _SYNC_OVERLAP_S` (no cursor = all) —
  NO "skip the last saver" filter (it hid other users' edits and never
  delivered a person's edits to their other tab); echoes are no-ops on the
  client. A poll that raced a save (`_advSaveSeq`) is discarded. Never
  bump `_syncSince` past your own write again.
- **Schedule** rows carry `data-row-id`; `_schedRowBase` / `_schedOrderBase`
  / `_schedMetaBaseline` are the baseline; `_schedPending()` → `ops`
  (`upsert` with id + `changed` cell list, or `ref` for a new row; `delete`;
  `order` only for days flagged `data-reordered` whose order differs from
  the baseline — `_schedClearStaleReorder` drops a flag a no-op sort set;
  `place` for days with new rows: the server keeps its order and slots each
  new row after its listed predecessor, 3.32.3) →
  `_apply_schedule_ops()` (UPDATE writes only `changed` columns; a row that
  no longer exists anywhere is re-created). `/sync/schedule` (3 s; ONE SQL
  digest `_schedule_sync_hash` first, full state only on change) →
  `_schedMerge()`: CELL-level (`_schedMergeRow`: cells edited here keep the
  edit, the rest take the server's), the focused row/field is held in
  `_schedRemotePending` / `_schedMetaPending` and applied on focusout, and
  the hash is committed only when nothing was held back (`skipped`). Saves
  are serialized per form (`_serializedSave`); a lost response sets
  `_schedResyncNeeded` (also on a non-JSON error response) → `_schedResync()`
  adopts server rows by the signature SENT (`tr._sentSig`) before the next
  save. Declined clear → `_schedForgetDeletions()`. Caps:
  `_SCHED_OPS_MAX` per save, `_SCHED_ROWS_MAX_PER_SHOW`, 300 meta keys. `_schedNewRow()` is THE row
  builder; `_bindScheduleTimeParsing` the ONE blur normaliser. The
  whole-list `rows` path (`_schedule_legacy_rows_save`, 409 on stale
  `base_rev`) exists only for pages loaded before 3.32.0 — don't extend it.
  Emptying a schedule that had rows needs `allow_clear` (client confirms;
  server rolls back and 409s otherwise).
- **Post-Show notes** (`_notesBaseline`, `/sync/postnotes` 3 s, `_notesPending`
  for the focused field): same. `_POSTNOTES_INTERNAL_KEYS` (billing toggle,
  settlement marker) never enter a version, a restore or the poll.
- **Labor Requests**: `update_labor_request` writes only the columns in the
  body; `_laborRowChanges(tr)` diffs against `tr._laborBase` (set when the
  row is drawn, updated on save); a `<select>` that can't show the saved
  value is not a change. The show page never sends `notes` (scheduler's).
- **Sign-In Sheet**: POST carries `base` (the list this page loaded);
  `_merge_names(current, base, mine)` applies only this editor's adds /
  removes when someone saved in between.
- Versions (`_snapshot_form_history`) are built from the DB after the
  write (`_current_form_state` / `_schedule_state_snapshot`), never from
  the request. Skips identical saves; groups one user's saves into the
  version first saved <10 min ago ONLY while they purely add
  (`_history_pure_addition`: new rows / filled fields / continued typing —
  any removal or replacement starts a new version, 3.32.1); keeps 100;
  `note` marks restores/imports (the client sends `note` on the save after
  an import). The list reads `form_history.summary_json` (written by
  `_history_entry_summary` at save time). Restore is bound to the previewed
  state (`state_token` from `/diff?against=current` → `expected_state`,
  409 on drift), keeps ids of unchanged rows, validates like a save, and
  re-derives show_date/time from performances. Schedule meta keys are
  validated (`_schedule_meta_key_ok` — dark flags only on the show's days);
  `_schedule_save_reject` caps list sizes and refuses non-dates.
- Off-date rows: `_build_schedule_days(..., include_orphans=True)` keeps
  rows whose date left the load range / performances visible (⚠ OFF-DATE);
  never filter rows out of the editor render.
- **Schedule days = `_schedule_day_dates()` (3.81.1):** load-in → load-out ∪
  performance dates, else the single show_date (a date-only show). The
  editor, both schedule PDFs, the timeline and `_show_span_dates` use it —
  never call `_schedule_span_dates` alone for "the show's days" (the PDF
  dropped every row on a date-only show's date that way).
  A date-only show = no load dates and NO performance (an undated one
  counts); its day is `floating` and the editor saves its rows with no
  day (`_schedPaneDay`), so they follow the date.
- The heartbeat's "another user saved — reload" banner is suppressed on
  schedule/postnotes (they merge live); keep it for the other tabs.
- **Row highlight (3.104.0, fixed colors 3.106.0):** `schedule_rows.highlight` = a SLOT '1'–'4' ('' =
  none), never a hex: 1 yellow, 2 pink, 3 green, 4 blue for every venue (`--shl-*` in style.css; keep
  schedule_pdf.html in step; venue colors never affect them).
  In the editor it is `tr.dataset.hl`, the 7th value of `_schedCells` /
  `_schedSig` / `_SCHED_SIG_COLS` — so ops, merge, followers, History,
  templates, clone and import carry it like a cell; a NEW path that copies
  rows must too. A highlight alone is not content (`_sched_row_has_content`,
  `_schedHasText`). Versions carry the key only when set, and schedule_pdf.html
  renders byte-identically with no highlight (content hash). Managed rows (piano, fire watch): none.
- **Dark days (3.31.0):** schedule_meta `dark_day:<YYYY-MM-DD>`='1' (header
  checkbox `.sched-dark`); `_dark_day_dates()` drops those days from the
  schedule PDF only (Day numbers kept; never drop every day).
- **Next-day times:** `1+00:30` = 00:30 the day after the row's day (editor
  normalizes `+0030` / `24:30` to it — `_schedParseTime`). Sorts via
  `_schedTimeKey` (JS) / `_hhmm_minutes` past 24:00; every display of
  schedule times uses the `schedtime(day[, dual])` filter (prints
  `3/2 00:30`), never raw `dualtime`.
- Import-from-show and save-as-template are editor-side (DOM), written by
  the normal row-level autosave — don't add a server-side schedule write path.

## Devices per user (3.33.0) + wide tables on phones
- `user_clients` (app schema, one row per user × UA hash × screen): written
  only by `POST /api/client-info` (base.html beacon, once per browser per
  6 h via localStorage; in `_VIEWER_ALLOWED_ENDPOINTS` so viewers count),
  `_parse_ua()` → browser / OS / device class. Read by
  `GET /settings/users/<id>/clients` (admin; Settings → Users → Devices).
  180-day trim in `_hourly_maintenance_work`. Troubleshooting data only —
  never gate behaviour on it.
- Phones: cards are `overflow: hidden`, so a wide table must live in a
  sideways scroller. `_initMobileTableScroll()` (app.js, mobile only) wraps
  an overflowing table in `.m-scroll`, or adds `.m-wide` (natural width)
  when the table already sits in an `overflow-x: auto` body; the labor
  tables (`.lo-table`, `.sched-day-block table`, `.labor-day-table`,
  `.oh-summary-table`) are always treated this way with `nowrap` cells
  (mobile.css). New wide tables on phones: put them in a scroll box or add
  them to that selector list — never let a card clip them.

## Production schedule PDF is page-aware (3.6.0, 3.6.1)
- `_fit_schedule_pdf()` lays the schedule out with WeasyPrint, reads which
  page every day/row landed on from the box tree (`<table data-sched-day>`,
  `<tr data-sched-row>` in schedule_pdf.html), and fixes days in document
  order: a day spilling 1–4 rows is condensed a step at a time
  (`cz-1`…`cz-3`); a day that still splits (any spill, 3.6.1) moves whole to
  the next page (`pb-before`, condensed a step if it overhangs by ≤4) only
  if it then fits and nothing later gets worse — never day 1 (the header is
  above it) or a day already at the top of a page (`_shares_page`); a day
  earlier fixes pulled up into a split goes back to a fresh page. Invariant
  (fuzz-tested): no fix ever creates a new split, more spill, or an extra
  page. ≤10 layout passes.
- Rows carry `break-inside: avoid` (3.6.1), so a tall row moves whole
  instead of being cut in half across a page break. The footer's
  "Page N of M" (schedule, advance, post-show notes) is `white-space:
  nowrap` — a long footer-left squeezed it onto two lines.
- The content hash is taken on the UN-fitted HTML (the fit is a pure
  function of it), so export reuse still works. `page._page_box` is
  WeasyPrint-internal: an AttributeError falls back to the plain, un-fitted
  PDF — keep that fallback so an upgrade can't break schedule exports.

## Production schedule: drafts vs issued versions (3.81.0) — keep it
- Only three things ISSUE (cut / reuse a schedule version via
  `_build_schedule_pdf` without preview): `POST …/export/schedule/issue`
  (refuses read-only), `run_schedule_auto_issue` (hourly, leader-gated, once
  per `shows.schedule_auto_issued_for` = the first show date it issued for,
  `schedule_auto_issue_days` app_setting, default 15, 0 = off) and a schedule
  PDF e-mail. `GET …/export/schedule` (also /viewer and /public) serves the
  LATEST ISSUED file only — never make a GET build or version a schedule
  again. View draft = `…/export/schedule/draft.pdf` (`draft=True` → preview
  path, DRAFT mark, nothing written). schedule_pdf.html must render
  byte-identically with draft false (the export content hash is raw HTML).

## Show auto-archive grace + PAST badge (3.6.0)
- `auto_archive_past_shows()` archives when GREATEST(max perf date, load-out,
  show_date) < today − `auto_archive_days` (app_settings, default 3, 0–365,
  Settings → Shows, admin) and `shows.restored_on` (stamped by a manual
  restore) is older than that too. Undated performance or no dates → never.
  `_show_last_date()` / `_show_archive_on()` feed the dashboard PAST badge and
  the Shows list's "archives <date>" — keep them in step with the SQL.
- Past-dated active shows stay active for the grace days, so anything that
  selects `status='active'` sees them: side-effecting jobs must keep their own
  date guards (the email/no-labor planners require days_until ≥ 0).

## Delete show = hard archive (3.109.0, the owner's call) — nothing is destroyed
- `delete_show` adds 2 to `shows.is_tentative` (2 = was ordinary, 3 = was a draft; `_SHOW_DELETED`), stamps
  `deleted_at` / `deleted_by`, archives. No row and no file goes. `undelete_show` subtracts 2 → the archive.
  Never add a hard delete; `_purge_show` is only for merge and a failed clone.
- Queries that ask `is_tentative` = 0 or = 1 leave it out by themselves. A query that wants drafts AND shows
  uses `COALESCE(s.is_tentative, 0) < 2`. Never test `is_tentative` for truth in text or lists (`== 1` = draft).
  A child table read without its show (piano, fire watch, guest comments, venues, tags) needs the check too.
- `_tentative_guard`: admins may GET `/shows/<id>/…`; every write but `undelete_show` is a 409.
  `accessible_show_ids` / `can_access_show` say no for everyone where the show id comes from a body, a query
  string or a child row: a route by child id (`/piano-tunings/<tid>`…) must check the show itself.
- At the delete: chat tags cleared, schedule links detached both ways, waiting field alerts cleared, automatic
  guest matches undone (`on_show_deleted` / `on_show_restored`), live AI jobs cancelled, finished weekly runs
  hidden by `_RUN_LIVE_SQL`. Admin forensic tools (Audit Log, File Manager, DB Snapshots) still show the show.

## Show file attachments — deletion is ARCHIVE, never destroy (2.36.0)
- `show_attachments` soft-deletes: `deleted_at`/`deleted_by` stamp the row,
  DB-stored blobs are gzip-compressed in place (`is_compressed`; decompressed
  transparently on download and on restore), and the S3 object is KEPT.
  Only admin `…/purge` (Settings → System → Files) deletes bytes — and only
  for rows already archived, so a purge can never hit a live file. Don't
  reintroduce a direct hard delete, and never S3-delete on archive.
- ANY editor with show access may archive any file (PM team shares shows) —
  the uploader-only check is gone on purpose; readonly/restricted still 403.
- Every query that feeds users or PDFs must filter `deleted_at IS NULL`
  (show/field lists, the PDF attachment merge + its content-hash fingerprint,
  the migrate-to-S3 backfill — compressed bytes must never be uploaded as-is).
  The admin File Manager is the ONE surface that shows archived rows (sorted
  first — they're the designated first candidates when freeing space).
- Freshness: `attachments_rev` (`count:max(id)` of live rows —
  `_ATTACHMENTS_REV_COLS` selected inside each poll's one `FROM shows s`
  statement, indexed by `idx_show_attachments_show`) rides on the 2 s advance
  sync and 15 s heartbeat responses; app.js `_checkAttachmentsRev()` reloads file
  lists when it changes. This is also the cross-INSTANCE refresh path (all
  instances share one PostgreSQL) — keep it in both poll responses.
- Syslog: FILE_ARCHIVE / FILE_RESTORE / FILE_PURGE (+ existing FILE_UPLOAD).

## S3 / SeaweedFS storage (s3_storage.py) — config source + failover (2.39.0)
- Config source is chosen by `s3_config_source` app_setting: `ini` (default —
  the server config: `S3_*` in `.env`, comma-separated `S3_ENDPOINT` allowed,
  each missing key falling back to `db_config.ini [seaweedfs]`; the stored
  value stays 'ini' for compatibility) or
  `gui` (app_settings keys `s3_endpoints` JSON list / `s3_access_key` /
  `s3_secret_key` / `s3_bucket`, edited in Settings → System → Database →
  File Storage). app.py injects the GUI reader via
  `s3_storage.set_settings_provider(_s3_gui_settings)` — s3_storage must
  NEVER import app.py, and a provider failure falls back to the ini
  (logged `S3_SETTINGS_PROVIDER_ERROR`), so a DB hiccup can't break storage.
- Multiple endpoints = redundant SeaweedFS S3 gateways fronting ONE cluster:
  `upload/download/delete` go through `_with_failover()` (try in order,
  remember the last endpoint that worked; syslog `S3_ENDPOINT_ERROR` and
  `S3_FAILOVER`). `test_connection()` deliberately tests every endpoint
  WITHOUT failover so a dead gateway is visible while its sibling covers.
- Settings are cached 30 s; call `s3_storage.clear_settings_cache()` after
  writing S3 settings. The secret key is write-only in the UI (blank keeps).

## File redundancy S3 <-> PostgreSQL (file_store.py, 3.1.0)
- A stored file = a row in one of eight tables, each with a bytes column AND
  an S3 key column (`file_store.KINDS`: show_attachments.file_data/s3_key,
  export_log.pdf_data/s3_key, asset_types.photo/photo_s3_key,
  show_external_rentals.pdf_data/s3_key, show_external_labor.file_data/s3_key
  — kind `labor_files`, 3.93.0, estimate_documents.file_data/s3_key — kind
  `estimate_files`, 3.95.0, pdf_templates.pdf_data/s3_key,
  pm_file_versions.file_data/s3_key — kind `module_files`, 3.49.0) plus
  `content_sha256` (hash of the UNCOMPRESSED content). A row can have either
  copy or both. Don't add a central file table without being asked; the
  user chose the existing columns.
- **Every read goes through `file_store.read_bytes(kind, row)`**. It follows
  `file_read_preference` ('s3' default | 'db') and falls back to the other
  copy (syslog FILE_READ_FALLBACK). It raises FileMissing (→ 404) or
  FileUnavailable (→ 503). Never add a new `s3_storage.download_file()` /
  `bytes(row['pdf_data'])` read path. The row must carry both columns (and
  `id`; `is_compressed` for attachments that can be archived).
- **Write paths**: after a successful S3 upload, clear the DB copy ONLY when
  `file_store.keep_db_copy()` is False (dual-write off = pre-3.1.0 behavior).
  Export pushes use `_mark_export_in_s3()`. Always stamp `content_sha256`.
- Migration tool (`/settings/file-storage/*`, admin): COPY ONLY. It never
  clears or deletes the source copy; don't add a "move" mode without being
  asked (the old move-to-S3 route was removed on purpose). Runs are background
  threads holding pg advisory lock `MIGRATION_LOCK_KEY` on their own
  connection (one run cluster-wide; a dead worker frees it and the run reads
  'interrupted'). Progress/errors live in `file_migration_runs` (restore-blocked
  in snapshots). Duplicate-awareness = skip rows whose target exists +
  SHA-256 checks + conditional UPDATEs (`… AND key IS NULL AND md5(blob)=…`).
- Archived attachments are gzip in the DB: S3→DB stores them compressed
  (`is_compressed=1`), DB→S3 uploads decompressed bytes.
- `_advance_attachments_fingerprint()` must stay storage-independent (no
  s3_key / blob length), or a copy would cut a new advance version.
- No user file may live on an app server's local disk (a second instance
  couldn't reach it; audited 3.2.2, table in README → "Where stored data
  lives"). Logos (`app_settings.logo_data`, `venue_logos.logo_data`) are
  data-URL TEXT in PG only, not a file_store kind. Any new upload goes into
  one of the KINDS tables (or PG), never to disk.

## PDF paperwork theming (per-venue colors, 2.38.0)
- `venue_colors` table (venue_name PK, mirrors `venue_logos`) +
  `_get_venue_pdf_colors(db, venue)` → palette dict (primary/secondary plus
  derived tints via `_mix_hex`) or None. All 8 PDF builders pass `pdf_colors`;
  the combined invoice themes only when every billed show shares one venue.
- Templates in `templates/pdf/` define Jinja vars (`C1`, `C2`, `C1_BG`, …)
  at the top whose fallbacks are each template's ORIGINAL literal hexes —
  with no colors configured, output must stay byte-identical (this was
  verified by diffing rendered CSS). When adding a new color to a pdf
  template, use the vars (or add a tint to the helper), never a raw brand
  hex; and give any new var a fallback matching the un-themed look.
- Admin UI: Settings → System → Branding & Paperwork → the combined **Venue
  Branding** panel (2.42.0; since 3.6.2 a one-line-per-venue list + an Edit
  dialog `#venue-branding-modal` whose preview ports the palette math to JS
  as `_vcPalette()` — keep it in step with `_get_venue_pdf_colors`): ONE dataset (`GET /settings/venue-branding` —
  venues + logo + colors; the old venue-logos/venue-colors GET lists are
  gone) with the unchanged POSTs (`/settings/venue-logos[/delete]`,
  `/settings/venue-colors` — hex-validated, blank-both = delete row). Colors
  land in the rendered HTML, so the export content-hash correctly cuts a new
  PDF version when a venue's colors change.
- `venue_colors.banner_text_color` (3.6.0, '' = Auto): overrides the palette's
  `on_primary` (text on the primary bars) and derives `on_primary_soft` from
  it; used exactly as picked, even at low contrast (the panel warns). Every
  on-bar text in the templates must go through `C1_ON` / `C1_ON_SOFT` so the
  setting reaches it. Blank keeps today's automatic output byte-identical.

## AI / Ollama: localhost only, a DB job queue (ai_module.py + ollama_client.py, 3.55.0)
- **Ollama has no auth → each server talks ONLY to the Ollama on its own
  machine.** `ollama_client.validate_url` (localhost / 127.x / ::1, no path /
  userinfo; names re-resolved to loopback at call time) is the one
  validator — save, test and every call. `OLLAMA_URL` in `.env` overrides
  the shared `ollama_url` per server (same rule). Never add a LAN endpoint
  to Ollama itself, never forward AI calls between 321T instances.
- **AI node (3.61.0) — the ONE network path for model calls** (the owner's
  call: the GPU box must have NO PostgreSQL access). `ai_node/ai_node.py`
  (stdlib only, imports nothing of the app, keeps nothing, logs no text;
  its log stays in its own journal) fronts the node's loopback Ollama; app
  servers send calls there via `ollama_client.set_node`
  (`ai_module._node()`): https only, cert PINNED by SHA-256 in
  `_PinnedConnection.connect` BEFORE the request is sent, every request
  HMAC-signed (`_node_headers` ↔ `ai_node.signature`: method, path, ts
  ±60 s, one-time nonce, body SHA-256). The node exposes only SEVEN routes:
  version / tags (+ `max_ctx`) / ps (loaded models: names, sizes, unload
  time) / chat / pull / load (3.61.1: warm-up = an empty chat at the
  caller's `num_ctx`, allowed models only, takes a slot, waits no longer
  than the caller's signed budget) / show (3.66.7: ONLY the model's
  context_length, allowed models only); rebuilds chat
  bodies from an allow-list (`clean_chat`), pulls only `NODE_MODELS`
  (always refused when empty; load follows the chat allow-list), honours `NODE_ALLOW_IPS` before TLS. App servers still claim
  jobs, build prompts and write results — the node never gets DB access or a
  callback; keep it that way. Node codes `ollama_unreachable` / `node_busy` /
  `cert_mismatch` are OllamaUnavailable (nothing reached the model); others
  are `node_<code>`. `validate_url()` stays loopback-only — only the exact
  configured node base bypasses it. `AI_NODE_SECRET` is in
  `_CHILD_SCRUB_KEYS`. Signature / route changes need the node AND every app
  server redeployed in step (third deployment target; 3.61.1 was one — new
  routes + heartbeat fields). The client: no env proxy, no redirects, size
  caps, overall deadline; errors are content-free codes. `ollama_client` /
  `ai_module` never import app.py (ONE `ai_module.register`).
- **Node settings (3.61.1):** `node_settings()` → (source, url, secret, fp).
  Shared `app_settings` `ai_node_enabled/url/cert_sha256/model/secret`
  (Settings → AI → AI node panel; secret WRITE-ONLY: never returned, blank
  keeps, `ai_node_secret_clear` removes; cached `_NODE_CACHE_S` = 15 s per
  worker, `clear_node_cache()` on save). Per-server `.env` `AI_NODE_*` wins:
  any of the three set → 'env' (all three valid, else that server uses NO
  node + `CONFIG_INVALID key=AI_NODE source=…` once — never a silent
  fallback to the shared node); `AI_NODE_URL=off` → 'env-off'. A TEST_MODE
  server IGNORES the shared node unless its OWN .env opts in — its own trio,
  or `AI_NODE_URL=shared` (3.61.2: use the Settings node, no secret in .env)
  — keep that gate; the panel (`test_mode_skips_shared`) and Test node say
  so on a test server.
  Test node (`/settings/ai/node/test`) tests typed values from this server;
  a blank secret is allowed ONLY for the saved URL + fingerprint (the saved
  secret never goes to another address).
- **Two models, node first, failover only when nothing reached a model:**
  `local_model()` (.env `OLLAMA_MODEL` → `ollama_model`) for this server's
  Ollama, `node_model()` (.env `AI_NODE_MODEL` → `ai_node_model` → local
  model) for the node (must be in `NODE_MODELS`). `_targets()` orders
  [(base, model)]: node first when its probe has the node model, then local
  when it has the local model, then the node again as a last resort when its
  probe failed (so a failover can also be local → node).
  `_chat` moves on ONLY on `_failover_ok` (OllamaUnavailable, or a node
  `_NODE_NOT_RUN` code: `node_unauthorized` / model not allowed / bad model /
  `node_ollama_http_404`)
  — a timeout or error after the model started is final (never run a call
  twice); logs `AI_FAILOVER` (each job's first, then ≤ 1/min/worker).
  `model()` = the first target's model, stamped at claim; `_finish` writes
  the model(s) that REALLY answered and nulls `model_hash` when they differ
  from the stamp, and `_reusable_result` matches the job's stamped model —
  never reuse output from another model.
- **Context window (3.66.7):** every call's `num_ctx` = `ai_module.window_for(base)`
  — setting `ai_num_ctx` (`auto` = the model's own maximum from Ollama
  `/api/show`, read by the probe and cached an hour; or a fixed size),
  capped by the node's `NODE_MAX_CTX` (reported in tags) or `LOCAL_CTX_CAP`
  (32768) on a server's own Ollama. ONE fixed window per target/model on
  purpose — Ollama reloads a model whenever num_ctx changes — and Load now
  warms up at the same window. Never send a per-call varying num_ctx.
  `num_predict` caps every answer (`oc.answer_tokens`).
- **Probe both sides:** `probe_refresh` probes this machine's Ollama AND the
  node (single-flight per process, `_PROBE_LOCK`; the failover re-probe only
  starts when none runs). Heartbeat `ai_state`: `lrun` / `lhas` = local
  only, `nrun` / `nhas` / `nmodel` / `nld` = node; `run` / `has` stay "this
  server can do AI" (either side) so 3.61.0 peers keep counting it. Readers
  use `lrun` when present (local Pull) and `run+has` OR `nrun+nhas` for
  capability. Pull / load = `pull_model` jobs with payload target
  node|local + action pull|load, claimed only by a worker that can reach
  that target; ONE live model job per target_host (same one → returns it,
  different → 409). A pull_model job KEEPS its payload after `_finish`
  ({target, action}, no text; hourly_trim skips it) so `_pull_lines()` can
  say where it ran ("on AI node <host> (started from <server>)") and list
  only the newest attempt per (server, target, model, action). The node's
  /api/tags `node` block carries `allowed` (NODE_MODELS) + `host`
  (3.61.3, optional); `_pull_view` refuses a node pull of a model outside
  `allowed` before queueing.
- **AI syslog lines** (codes / ids / model names only): AI_JOB_START
  (via=node|local, model), AI_JOB_DONE / AI_JOB_FAILED (secs, model,
  failovers; a failed pull adds Ollama's reason — no document text in a
  pull), AI_JOB_CANCELLED, AI_CALL_FAILED (weekly per call, code only),
  AI_FAILOVER, AI_NODE_UP/DOWN/MODEL/REMOVED, AI_LOCAL_UP/DOWN/MODEL (only
  where Ollama is installed; logged per worker on each change), AI_MODEL_PULL_QUEUED /
  AI_MODEL_LOAD_QUEUED, AI_MODEL_PULLED / AI_MODEL_LOADED, AI_NODE_TEST,
  CONFIG_INVALID key=AI_NODE source=….
- **Probe + publish:** `ai_module.probe_refresh` (60 s, every worker, NOT
  leader-gated) probes this machine (and the AI node, above); the heartbeat writes it to
  `cluster_instances.ai_state` / `ai_checked_at` (Python utcnow, like
  last_seen) and never probes inline. Settings → AI → Servers and the
  Cluster table's AI column read it.
  3.96.0: the node block also carries `nps` (the node's LOADED models from
  its `ps` route; None = unknown), `nin` / `nn` (installed names / count);
  `cluster_nodes()` takes `nps` from the FRESHEST probe (so an unload drops
  off) — the AI NODE row shows "Running: …", never the configured name
  (`nmodel` falls back to the local model).
- **Settings → AI → Chat (3.96.0)** — kind `ai_chat`, `ai_chat_messages`
  (per user, PRIVATE: no admin bypass, snapshot PRIVATE_TABLES +
  RESTORE_BLOCKED, never audit / syslog text / AI History; `_NO_TX_KINDS`;
  `_job_view` 404s it). Payload `{target}` only: 'local' = the Ollama of the
  server it was SENT from (`target_host`), 'node' = the AI node; the claim's
  `chat_reach` filter sends it only to a worker that can reach that side,
  and `_exec_chat` calls `oc.chat` on that side directly — never a failover.
  One live chat job per user (advisory lock `ai_chat:<uid>`); Clear cancels
  it and the executor writes the answer only while it still owns the job and
  no cancel is set (same transaction). Routes `/settings/ai/chat[/clear]`
  (admin, 404 while AI is off).
- **Every AI call is an `ai_jobs` row** (kinds extract / weekly_postshow /
  pull_model), claimed `FOR UPDATE SKIP LOCKED` by `ai_module.claim()` only in
  a worker whose OWN probe passes (`local_ok`) — a server without Ollama
  never calls one. Inference claims take the `ai_sessions` slot in the SAME
  transaction under `pg_advisory_xact_lock(hashtext('ai_sessions'))` (the
  ai_max_sessions limit; slots stay alive via `heartbeat_at`). `worker_tick`
  (10 s, not leader-gated; with AI off it returns after one EXISTS read
  unless jobs are pending) also recovers: running + heartbeat > 6 min →
  re-queued (≤ 2 attempts) else interrupted; queued too long →
  `no_ai_server` only when NO server is capable, else `ai_busy` after a
  longer wait (15 min extract / 120 min weekly — it is only waiting for a
  slot). **Weekly runs may hold at most `weekly_slot_limit()` (= limit − 1)
  slots and extract claims first**, so long runs never lock out AI Extract;
  a non-admin may have one live weekly run at a time.
  `ollama_client.chat`: the first byte may take the whole call deadline
  (cold model load / Ollama's own queue), then `read_timeout` per read; a
  timeout after the request went out is `OllamaTimeout` (`first_byte` /
  `read_timeout`), `OllamaUnavailable` ONLY when nothing was delivered —
  `_ask` falls back per show on everything but that and cancel. Progress / finish writes are guarded by `claimed_instance
  AND status='running'` (`_Lost` stops a worker that lost its claim). Never
  hold a connection across an Ollama call. Jobs carry `test_mode`: a test
  server claims only its own. So do slots (3.56.2): `ai_sessions.test_mode`
  is stamped in `claim()`, and every running-slot count / prune
  (`_PRUNE_SQL`, `count_active`, both counts in `claim`) filters on
  `test_mode = _tm()` — a test server must never use or prune
  production's slots. The browser polls (`/api/ai/jobs/<id>`,
  `/api/reports/weekly-summary/runs/<id>`); AI Extract returns 202 + job id.
- **Privacy:** prompts, documents, notes, comments and model output never
  reach syslog / audit / URLs / e-mail subjects (ids, counts, codes only).
  Payloads are nulled when a job ends; extract results within the hour.
- **Weekly summary** (Reports → Weekly Summary, `_can_view_reports`, 404
  while AI is off; not a saved-report / `_RPT_PDF` tab): shows per
  `weekly_shows()` (perf / show date / load-in range in the window; never
  is_test / is_cancelled; any status). `build_inputs()` is pure (the e-mail
  job uses it too): facts from the DB (labor only for `with_labor` runs, via
  `_calc_post_show_labor_cost`), text scrubbed (`scrub()`: e-mail, phone,
  @mention, known names) — the model never gets $, headcounts or names.
  `scrub()` also masks money amounts as `[amount]` on the way IN.
  Model output is whitelisted / clamped / money-stripped (`validate_show` /
  `validate_week`), one retry, deterministic fallback (`partial`). A run
  has `_weekly_budget`: `_WEEKLY_PER_SHOW_S` (180 s) per show with notes +
  `_REDUCE_RESERVE_S` (300 s), at least 30 min, NO overall cap and NO show
  cap (3.79.3, the owner's call: the AI box exists for this — don't add one back;
  `_reduce_input` drops whole lowest-severity shows, never cuts the JSON,
  when it is over `_REDUCE_MAX`): when it runs out the remaining
  shows / the reduce use the fallback and the run still finishes 'done'
  (partial) — never fail a run and throw its summaries away. Model output
  is reused by `ai_jobs.model_hash` (`model_hash()`: exactly what the model
  is given — never labor): a run whose twin (other with_labor value, the
  weekly e-mail) already finished non-partial copies its shows/week and
  attaches its OWN facts (`_derived_result`); `force` (Regenerate) skips
  that. A
  `with_labor` run is 404 for anyone without labor-report permission. The
  PDF (`/reports/weekly-summary/<id>/<pdf_filename()>.pdf` — the name is
  cosmetic, the old `<id>.pdf` still works; `no-prefetch`) is rendered from
  the stored `result_json` (no bytes stored, never re-runs the model),
  `font_config` passed, condensed only when that makes it one page
  (3.108.0) — nothing dropped.
- **Per-server model (3.60.0):** `local_model()` = `.env` `OLLAMA_MODEL`,
  else the shared `ollama_model` (`model()` = the claimer's first target's
  model since 3.61.1, see above). A job runs on the CLAIMER's model (claim
  stamps `ai_jobs.model`); `any_capable` counts a peer whose OWN model (local
  or node) is ready; weekly reuse (input_hash and `_reusable_result`) also
  requires the same model — never reuse output from a different model.
  `model_hash` must cover every fact `_reduce_input` sends.
- **Prompts (3.59.0):** both weekly prompts share `_WS_CONTEXT` (venue
  shorthand glossary, keep-the-specifics rule, never guess initials,
  severity definitions). Any prompt change bumps `PROMPT_VERSION` (it is
  in both hashes, so old output is never reused). The reduce input
  (`_reduce_input`) carries only shows with notes (AI text, or the fallback
  line of an `ai_failed` one, flagged `summary_unavailable`) + a with/without-notes
  count — never put the "no notes" shows back in (the model made them the
  week's highlight). Week JSON adds `patterns` / `recommendations`;
  readers must treat them as optional (older stored results lack them).
- **Rental $ + AI History (3.58.0):** weekly facts carry `assets_in` /
  `assets_ext` per show from app.py `_report_rental_totals` (the Reports'
  reader — never fork it); the PDF prints them (and a Billed column /
  total) only when the VIEWER passes `can_report_assets`; the weekly e-mail
  never does. Every model call goes through `ai_module._chat`, which records
  it in `ai_jobs.transcript_json` (sent messages, answer, ms, error; size
  caps `_TX_*`), saved by `_finish`; Settings → AI → History
  (`/settings/ai/history[/<id>]`, admin) shows it with textContent only.
  Trimmed after `_TX_KEEP_DAYS` (30) in `hourly_trim`; `on_show_delete`
  clears it. Never send a transcript to syslog / audit / a URL.
- **A deleted show takes its AI output with it (3.56.2):** `_purge_show`
  (delete + merge) calls `ai_module.on_show_delete()` — every job naming the
  show (`show_id`, or `show_ids` by a digit-bounded regex, never a `::jsonb`
  cast) loses payload / result / input + model hash; a finished one reads
  as an error ("run it again"), a live one is cancelled. Never keep a
  stored result that quotes a show that no longer exists.
- **Weekly e-mail** (off by default): `weekly_email_tick` is leader-gated,
  claims the week in `ai_weekly_email_log` (INSERT … ON CONFLICT DO NOTHING)
  before enqueueing, delivers on queued → sending (the claim), recipients
  re-checked AT SEND (3.98.0: any account app.py `_audience_people` lists —
  not locked, approved, e-mail confirmed — picked by id in
  `weekly_summary_email_recipients` OR in a group of
  `weekly_summary_email_groups` (AUDIENCE_GROUPS keys, read at send so new
  members get it); one copy per address), only via `_mail` +
  `_send_email`, never labor or rental $ (recipients need not have Reports
  access). **Wait for guest comments (3.85.0):** the
  week's row is inserted `waiting` and CLAIMED by `UPDATE … WHERE
  status='waiting' RETURNING` once `_guest_ready()` (a guest_survey_imports
  row after the week's end AND no live guest_review job; true when the
  module is off) or send time + `wait_hours` passed (then note "sent
  without"); claim window = 24 h + the hold.
- **Install:** the app never installs anything. `sudo bash install.sh
  --with-ollama` runs Ollama's installer and writes ONE drop-in
  (`ollama.service.d/50-321theater-localhost.conf`, OLLAMA_HOST=127.0.0.1)
  — never an admin's own file — then warns if the effective host isn't
  loopback. `ollama` is in `_SYSTEM_PROGRAMS` (level info).

## Optional feature modules (`APP_MODULES` + Settings → Modules)
- `APP_MODULES` registry + `module_enabled(key)` in app.py; flags live in
  `app_settings` as `module_<key>_enabled` ('1'/'0', missing = the entry's
  default), toggled at runtime by an admin (`GET/POST /settings/modules`,
  syslog `MODULE_TOGGLE`) — no restart, all instances. A disabled module's
  routes 404 (checked per request) and its UI hides; data is always kept.
- Settings → **Modules** (Features group of the Settings menu): each
  entry's `settings_endpoint` gives an "Open settings →" child page (Piano
  Tuning, Spot); `APP_INTEGRATIONS` lists non-toggle integrations (Prism)
  the same way. A module's own settings page wraps itself in the Settings
  menu with `settings_nav_open('modules')` (see "Settings menu").
- First module: **Security Sign-In Sheets** (`security_module.py`, 2.41.0;
  key `security_signin`, default ON). Sandboxed like Prism/Snapshots: one
  `register(app, **deps)` call, owns only `security_signin_names` (included
  in show merge moves, FK-cascade delete, snapshot per-show restore). Editor
  UI = show page **Sign-In Sheet tab** (labelled "Security" until 3.19.2;
  key/pane id/`?tab=` stay `security`) (show.html `tab-security` pane, between
  Labor Requests and Assets; also in base.html's mobile `m-showtabs`), which
  only talks to the module's JSON endpoints (`/shows/<id>/security/*`);
  paste + CSV import share ONE server parser (`…/security/parse`). The PDF
  (`…/security/sheet.pdf`) themes via `pdf_colors` like all paperwork.
  Syslog: SECURITY_SIGNIN_SAVE / SECURITY_SIGNIN_EXPORT.

## Daily security rundown (security_rundown.py, 3.103.0) — the security framework
- One e-mail a day: the day's shows + their documents. Never imports app.py
  (ONE `register(app, **deps)`). `SECTIONS` is THE registry (key, label, hint,
  available / check / attach / day): a new security feature = one entry there;
  the settings page draws its checkboxes from it, so it needs no change.
- `/settings/security` + `…/rundown[/preview|/test]`, `@admin_required`;
  app_settings `security_rundown_*`, OFF by default. `since` = the first date
  it may send for (set when it is turned on / the time changes, so a late
  switch-on never mails at once).
- `tick()` (cron */5) is leader-gated, claims the day in `security_rundown_log`
  (send_date PK) before building; preparing → sending → sent / failed /
  skipped / stopped. A row in `sending` or `stopped` is NEVER retried (the
  mail may have gone; `_send_email` reports it through
  `error_context['outcome']['uncertain']`);
  ≤ 3 attempts; nothing > 3 h late. No DB connection across PDFs / SMTP. The
  table is RESTORE_BLOCKED.
- `top: True` on a section = its `day` blocks go above the shows (Fire Watch, the owner's call, 3.117.0).
- Shows = real shows only (`_real_show_sql`, no test / cancelled / archived).
  A performance is never hidden: not by a dark flag, a blank time or a missing
  performance date. Sign-in names go in the PDF only, never in the body / syslog / audit.
  A sent rundown ISSUES a schedule version when it changed (like every
  schedule e-mail); preview and test never do (drafts; test mails only the
  asking admin).
- `security_module.build_sheet()` is the one sign-in PDF builder (request-free).

## Maintenance notices & message audiences (3.2.0)
- Settings → System → Messages. `maintenance_notices` (app schema) owns the
  notice; its banners are ordinary `site_messages` rows linked by
  `message_id` (maintenance banner) / `completion_message_id` (24 h
  "complete" banner), both ON DELETE SET NULL, so an admin deleting a banner
  under Site-Wide Messages can't break the notice. Routes:
  `/settings/maintenance[/<id>[/complete]]` + `/settings/maintenance/audience`
  (per-group counts), all `@admin_required`.
- **Audience groups** (`AUDIENCE_GROUPS` in app.py): admin / staff / user /
  viewer. `_audience_group_of(role, is_document_viewer)` — the viewer FLAG
  wins over the role. Never use `is_app_*` for this. `site_messages.audience`
  is a JSON list, **NULL = everyone** (the shared table may be read by other
  apps; all four groups are stored as NULL on purpose).
  `get_active_messages()` filters by the session's group; doc viewers reach
  `/api/messages` via `_VIEWER_ALLOWED_ENDPOINTS`.
- Message `scheduled_for` / `expires_at` are local wall-clock (datetime-local
  input) → compare with `datetime.now()`, never `utcnow()`.
- **Sign-in page messages** (3.2.1): `site_messages.show_on_login = 1` AND
  `audience IS NULL` → rendered on login.html via `_login_page_messages()`
  (all login renders go through `_render_login()`). Pre-auth there is no
  group, so a targeted message must NEVER appear there; the create/edit routes
  and `_maint_banner_upsert()` force the flag to 0 unless audience is NULL.
  An outage returns no messages (display-only) so the sign-in page never
  503s; don't extend that catch to anything that acts on data.
- Sends are synchronous admin actions (no leader gate), BCC'd in batches of
  `_MAINT_EMAIL_BATCH`, recipients from `_audience_emails()` (skips locked /
  pending / unconfirmed) + validated extras. The DB connection is closed
  across the SMTP round-trips. `_send_email(..., high_priority=True)` sets
  X-Priority / Importance / X-MSMail-Priority on both providers.
- `error_context` keys are splatted into `_log_email_error()`, so any new key
  must be accepted there (`purpose` was missing until 3.2.0 and turned every
  failed send with a purpose into a TypeError).

## Asset availability — batch it in loops (3.3.2)
- `_get_asset_availability_many(db, type_ids, start, end)` and
  `_component_demand_many(db, type_ids, start, end)` answer any number of
  types in ≤5 / 2 queries; the single-type `_get_asset_availability` /
  `_component_demand` are wrappers over them (keep it that way, so single
  and batched can't drift). Anything that loops over types, lines or shows
  must call the `_many` form (group by date window when windows differ)
  and `_show_rental_windows()` for many shows. Test/demo shows stay
  excluded inside the demand query.
- **In use = PEAK single-day demand inside the window (3.20.1)** —
  `_peak_daily_demand()` clipped to [start, end], never the sum of every
  overlapping line (that read two different-day bookings as 2 in use).
  No window → plain sum. Per-UNIT conflicts stay any-overlap. The edit
  route's self back-out can over-credit under peak math; the post-commit
  re-check is what guarantees no overbooking — keep it.
- **Override** = `override_availability` on `POST /shows/<id>/assets`,
  honoured only for admin / content admin / asset manager (the Approvals
  add dialog sends it after its warning + confirm). It skips the count +
  component checks (pre and post), never the pinned-unit conflict; audit
  `availability_override=1`, syslog ASSET_AVAILABILITY_OVERRIDE.

## Audit-log Undo — explicit list only (3.3.1)
- `audit_undo()` reverses only actions in `_UNDO_ACTIONS` (action → (entity_type,
  kind)). Never go back to guessing the kind from the action suffix: that made
  ASSET_MEMBER_ADD (logged against the PARENT system type) delete the system
  and ASSET_ITEM_ADD (TYPE id logged as the item id) delete an unrelated item.
  To add an action: its entity_id must be the row it created/changed in
  `UNDO_TABLE_MAP[entity_type]`, and for update/delete `before=` must be
  `_snapshot_row()` of that row.
- Create-undo is refused while any FK row references the target
  (`_undo_blocking_refs`, catalog-driven; only `_UNDO_INCIDENTAL_REFS` are
  ignored). `_snapshot_row()` omits BYTEA columns; restores write only real
  non-BYTEA columns. Syslog: AUDIT_UNDO / AUDIT_UNDO_REFUSED / AUDIT_UNDO_FAILED.

## Audit capture: every change old → new, no-change saves too (3.94.0) — keep it
The owner's need: "people say they did something and we need to look back to
see what was actually updated or info entered." Every write path records it.
- **Writers:** `log_audit` (never raises; works OUTSIDE a request — then user
  'system', no IP; `as_system=True` for automatic work a page load merely
  triggered, e.g. auto-archive; stamps `show_name`; returns the new id or
  None), `log_audit_save` (EDITS: stores ONLY the changed fields, old in
  before_json / new in after_json — exactly what an update-kind Undo puts
  back; nothing changed → a row flagged `no_change=1`, before/after NULL),
  `audit_diff` (values normalized by `_audit_norm`: dates ISO, Decimal →
  float; `_AUDIT_DIFF_IGNORE` = updated_at & co.), `audit_settings_save`
  (Settings saves: `_settings_values` read BEFORE the writes, `defaults=` so
  a never-stored key equal to its default is no change; secrets read
  "(changed)").
- **Conventions for a NEW write path:** edit → read the row before the
  write (after the route's lock) and after it, `log_audit_save`; create →
  `log_audit(after=_snapshot_row(new id))` with RETURNING id, one row per
  created record (bulk adds too, plus any summary row); delete →
  `before=_snapshot_row` taken first, and no row when nothing was deleted;
  always `show_id` for show data; the audit call runs BEFORE the commit, in
  the same transaction. A route whose own "nothing changed" branch returns
  early still logs the no_change row. Keep automatic / per-poll / blur
  paths from writing rows: the client sends only real changes (Labor
  Scheduler Save All compares each row with `tr._schedBase`; notes boxes
  skip an unchanged blur).
- **Never in audit (before / after / detail):** chat bodies of private
  threads, Projects text (the `_pm_crew_*` deps log labor columns + ids
  only), AI prompts / output, guest comment text, file bytes, secrets.
  `_audit_redact` hides values of keys matching `_AUDIT_SECRET_RE` (flags
  like `must_change_password` are exempt via `_AUDIT_FLAG_PREFIX_RE`).
- **Schema:** `audit_log.show_id` has NO FK (a deleted / merged-away show
  keeps its history; never add one back), `show_name`, `no_change`;
  indexes (entity_type, entity_id) and (show_id, timestamp). Kept forever.
- **Syslog:** each row becomes ONE `AUDIT id= action= entity=type:id show=
  user= uid= ip= change=create|edit|delete|event|none [fields=a,b]` line,
  sent via `db.after_commit` (db_adapter; dropped on rollback / a failed
  savepoint block) — field NAMES only, never values or detail text.
  `syslog_audit` app_setting ('1' default), refreshed with the syslog_*
  settings each minute into `_SYSLOG_AUDIT`.
- **Audit Log page** (`audit_log_view`): field-level change table (raw JSON
  behind a toggle), No changes badge + Saves filter, entity type + # filter
  (labor lines link here from the `#123` that app.js `laborReqNo` draws on
  the Labor tab, Post-Show grid and Labor Scheduler), search over detail /
  user / show name bounded to `_AUDIT_Q_DAYS` (90) without a From date and
  with no COUNT (limit+1 paging), deleted shows listed by their stored
  name, user "System". Admins see an "Audit log" button on the show page.
- **Undo preview:** `_undo_plan` is shared by `GET /admin/audit/<id>/undo/
  preview` (dry run, always rolled back) and the POST, which requires
  `expected` = `_undo_token(plan)` (409 + fresh preview on drift). A
  read-only session is refused for show-data / overhead tables
  (`_UNDO_SHOW_DATA_TABLES`). Labor kinds: LABOR_REQUEST_EDIT / DELETE,
  LABOR_SCHEDULED, POST_SHOW_LABOR_EDIT / DELETE, OVERHEAD_REQUEST_EDIT /
  DELETE — a settlement line pulled again is never re-created twice, a
  re-created labor request is re-linked to its settlement lines
  (`settlement_lines` in the delete snapshot), a removed project-crew group
  refuses. ACTION_UNDONE goes through `log_audit`. Refusals name things in
  words (`_undo_ref_text`), never table names; errors via
  `_client_error_text`.

## Per-page performance stats (admin Settings → Performance)
- `db_adapter.query_timer_hook` stopwatches every `execute()`/`executemany()`;
  app.py's collector (`_perf_record_query` / `_perf_finish_request` /
  `_perf_flush`) rolls finished requests up per `(day, endpoint)` in memory and
  flushes ~once a minute per worker with an ADDITIVE upsert into
  `perf_page_stats`, plus individual queries ≥ `perf_slow_query_ms` (default
  100 ms) into `perf_slow_queries`. Admin UI: `/admin/performance`.
- The upsert merges (counters add, min/max/slowest compare) so concurrent
  workers can flush the same row — don't replace it with INSERT OR REPLACE,
  which would clobber. A flush that can't reach PostgreSQL drops its batch. Retention is trimmed in `run_hourly_maintenance`.
- Background-job queries (no request context) are intentionally not tracked.
  Keep the hook path allocation-free and never let it raise.
- 3.14.0: the buffer is keyed (day, HOUR, endpoint); each flush writes
  `perf_hourly_stats` (Day / hours view, 90 days) and rolls up into the
  daily table (`_perf_rollup_daily`) — both additive upserts.
- **Live view** (`perf_request_log`, 2 days): OFF unless an admin has the
  Live page open. The page POSTs `/admin/performance/live/control` every
  minute, which sets app_setting `perf_live_until` (epoch, Python clock) to
  now + `_PERF_LIVE_TTL`; capture lapses on its own. Workers re-read it at
  most every 5 s (`_perf_live_on`) and write their buffer at most every 2 s
  (one executemany, capped at 500 rows). The feed/control endpoints are in
  `_PERF_LIVE_SKIP` so watching doesn't record itself. Never make capture
  always-on or drop the TTL: it is a write per request cluster-wide.
- `POST /admin/performance/reset` (range or all) deletes from all four perf
  tables; audit PERF_STATS_RESET + syslog.

## DB snapshot inspection & recovery (Settings → DB Snapshots)
- `snapshot_module.py` + `templates/snapshots.html`, wired by one
  `snapshot_module.register(app, …)` call next to the Prism registration.
  Reads the hourly/daily backups written by `run_hourly_backup` /
  `run_daily_backup` (plain `pg_dump` .sql.gz, per-server local disk; legacy
  SQLite-era .db files are ignored).
- Dumps are parsed in **pure Python** (streaming COPY-block parser) — a
  snapshot is never loaded into the PostgreSQL server. Diff is keyed on the
  table's primary key (parsed from the dump); values are normalized
  to COPY text form before comparing.
- Restore is preview → confirm → apply: apply re-derives the plan and
  compares its hash against the previewed one (409 on drift), runs in ONE
  transaction, audit-logs every row with before-images, and re-syncs
  id sequences after inserts. Two modes: per-show rollback/resurrection
  (`shows` row + `SHOW_CHILD_TABLES`) and row cherry-pick from the diff view.
- `RESTORE_BLOCKED` tables (users/sessions/tokens/audit/email_send_log/
  perf/cluster) are inspect-only — don't widen without being asked; restoring
  `email_send_log` would re-send advance emails, `audit_log` would falsify
  history, `users` is the shared cross-app directory.

## Prism FM integration (SANDBOXED — keep it that way)
Prism is the building's primary scheduling system. The integration lives in
`prism_module.py` + `prism_bridge/` + `templates/prism.html`, wired into
app.py by ONE `prism_module.register(app, …)` call near the bottom plus the
`prism_auto_sync` scheduler job. Rules:
- The module only writes to its own tables (`prism_events`, `prism_sync_log`,
  `prism_venues`) and `prism_*` keys in `app_settings`. It touches main-app
  tables (`shows` / `show_performances` / `advance_data`) **only** inside
  `import_staged_events()` — manual import on `/prism`, or every pending NEW
  event when the opt-in `prism_auto_import_enabled` setting is on — plus ONE
  sanctioned sync write-through: `shows.prism_status` (the Hold/Confirmed tag
  on homepage cards) is kept current for linked shows. Don't widen that
  write-through surface without being asked.
- Prism's SDK is Node-only (GraphQL under the hood) — Python shells out to
  `prism_bridge/*.js` subprocesses (pattern validated in the PrismSDKTest
  repo). The SDK itself is installed from a vendor tarball and gitignored;
  see `prism_bridge/README.md`. `prism_bridge_dir` in settings can point at
  a stub directory for testing without credentials.
- Dedup is by `prism_events.prism_event_id` (unique). Re-syncs upsert;
  `content_hash` drives the "changed since import" badge.
- The scheduled job follows the background-job rules above: leader-gated AND
  skips the run (logged) when PostgreSQL is unreachable. Manual sync, settings, and import are admin-only routes.
- Debugging: every sync writes a `prism_sync_log` row with a capped debug
  log; the `/prism` page shows env checks (node/SDK/token/DB), sync history,
  and a raw-payload viewer per staged event.

## Sessions & the expiry watchdog (two clocks — don't conflate them)
- **App session** (DB-backed, `app_sessions`, 12 h): SLIDES with activity —
  the 5-minute store in `_refresh_session_roles` marks the session
  modified, which rewrites `expires_at = now + 12 h` and re-issues the cookie.
  Any open tab's polls keep it alive; it only runs out after a real gap
  (sleep/closed tab).
- **Gateway cookie** (`__Host-321gate`, signed, HttpOnly, 12 h): HARD deadline
  from the email-code verify. By design it cannot be extended in place — only
  re-verified. Don't add sliding behavior to it.
- **Watchdog** (`_initSessionWatch` at the bottom of `static/js/app.js`, active
  on any page with `.app-layout`): resyncs both clocks on load / tab focus /
  every 5 min via `GET /api/session/status` (app) and `GET /__gate/status`
  (gateway; HTTPS origins only — LAN would just 404), warns at 15/10/5 min,
  red under 60 s, verifies with the server then auto-reloads at zero (20 s
  cancellable grace). "Stay signed in" → `POST /api/session/extend`.
- **Keep `/api/session/status` side-effect-free**: it must never mark the
  session modified or set cookies — it's polled by idle tabs and must not
  keep sessions alive by itself (`/api/*` is also excluded from hover
  prefetch; keep it that way). Since 3.35.0 `_refresh_session_roles` never
  stores the session on that endpoint (it only ENDS a deleted/locked
  account's session there), so the watchdog's own poll no longer slides it.
- **A permission in the session is NEVER an answer (3.117.2, the owner's rule: 321T's security is on 321T's side).**
  Linked apps write the same `app_sessions` rows. `_load()` reads the `users` row (`_SESSION_USER_COLS`) in the same
  statement as the session, and `_refresh_session_roles` (every request, first before_request) writes every flag from it
  through `_populate_session_from_user`; a failed read refuses the request. So a new session flag that gates anything is
  written THERE, its column joins `_SESSION_USER_COLS`, and nothing may read a gating key that is not. `_321t_auth` =
  {uid, at} is bookkeeping only (linked sign-in, 5-minute slide). A poll endpoint never stores the session.
  `must_change_password` too comes from the row on every request; the forced-change page asks for no current password,
  so setting the flag must end the user's sessions (`_end_other_sessions`).
- End a session only with `_end_sessions()` (it also fills `ended_sessions`, so a linked app that writes the row back is
  refused: `SESSION_REVIVED`), never a bare `DELETE FROM app_sessions` (expired rows excepted).
- `APP_ACCESS_GUIDE.md` section 9 = the security list for ALL connected apps (never one app); README → Connected Apps →
  "Security of connected apps" = the admin view. Keep both in step with what `_load` / the view really do.
- 3.117.1, keep: `_csrf_protect` is registered AFTER `_refresh_session_roles`; `_origin_matches()` compares host AND
  port (login too); a password change gives the current browser a new sid (`_end_other_sessions`); an IP `Host` is
  trusted for mail links only when it is this server's (`_request_host_trusted`).
- Viewer allow-lists: [] = ALL, so decode them with `_decode_viewer_list()` (unreadable = nothing), never
  `_decode_json_list`; a page granted to viewers applies `get_document_viewer_settings()` venues itself. A new viewer
  column joins `perms_changed` in `edit_user`.
- Syslog events: `SESSION_FROM_LINKED_APP` (a session of a linked app), `SESSION_REVIVED`, `SESSION_EXPIRED` (expired sid presented, fires once),
  `SESSION_HARVEST count=N` (hourly sweep), `SESSION_EXTEND`, and
  `GATE_SESSION_EXPIRED` in the gateway journal (HTML navigations only —
  XHR polls stay silent).

## Cross-server sign-in (3.56.0) — cookie domain + "Switch server" hand-off
- `SESSION_COOKIE_DOMAIN` (.env): `_DBSessionInterface.get_cookie_domain()` →
  `_request_cookie_domain()` returns it ONLY when the request host is the
  domain or under it (never an IP; else host-only + one CONFIG line per
  host) AND the request did not come through the gateway (3.56.1: gateway
  requests always get a host-only cookie). Logout / re-issue also expire a host-only twin; `open_session`
  tries every presented sid (≤3) — NEWEST first while a Domain cookie is in
  effect (3.56.2: browsers send the old host-only twin first, and adopting
  it rewrote that old sid into the shared Domain cookie). Never put a Domain on the `__Host-`
  gateway cookie.
- Hand-off: `CLUSTER_SELF_URL` (.env, normalised by
  `_normalize_instance_url`) → `cluster_instances.public_url` in the
  heartbeat → `_handoff_peers()` (20 s cache) → base.html footer
  `.srv-switch` (POST `/auth/handoff/start`) → `session_handoffs` row
  (SHA-256 only, 120 s DB clock, user, sid, target, next, requester IP) →
  303 to `<target>/auth/handoff#t=` (3.56.1: the FRAGMENT — never put the
  token in a query string, gunicorn's access log records it; a legacy `?t=`
  is spent + refused) → auth_handoff.html's script POSTs it same-origin
  (`_origin_matches()` enforced in the route, since `_csrf_protect` skips
  signed-out browsers) → `_handoff_check` (target == own URL, same client
  IP, user unlocked / not pending, session row live) → a **"Continue as
  <name>?"** page (names any other account it would sign out here; skipped
  only when this browser is already signed in here as the same user —
  the same-IP check alone fails behind a terminal server / NAT) → the
  confirm POST claims atomically FIRST (UPDATE … RETURNING), re-checks →
  SAME sid on this host. Cancel spends the token. Never delete the
  browser's existing session here without that confirm. Target URLs come
  only from heartbeat rows; next = `_safe_local_path`. Never log the token.
  The menu is hidden without a DB session (`DISABLE_DB_SESSIONS`).
  Off (404 + hidden) through the gateway and in TEST_MODE. Both endpoints
  are in `_VIEWER_ALLOWED_ENDPOINTS`; the redeem is allowed past the
  forced-password-change gate.

## Who's Online, every page (3.89.0)
- `user_presence` (one row per open page LOAD, random `page_key`): written
  only by `POST /api/presence` (app.js `_initPresence`, every `.app-layout`
  page except `embed-view` frames: on load, 30 s visible / 60 s hidden, on
  visibility change) and TOMBSTONED (`left_at`) by `/api/presence/leave`
  (pagehide keepalive fetch; the upsert skips a left row, so a late ping
  can't revive it; bfcache restore takes a new key). Pruned after 10 min. Read only by Settings → Who's Online
  (`api_god_mode` `pages`) and the Update pane warning. Both endpoints are in
  `_VIEWER_ALLOWED_ENDPOINTS`, `_PERF_LIVE_SKIP`, and the `status_poll` set of
  `_refresh_session_roles` — a presence ping must never slide the session.
- A STATE only: path (show `?tab=` at most — `_presence_path` drops every
  query string, which can carry search text), title (blank under
  `/projects`), activity / idle from `_presenceActivity`. Never keys, field
  values or search text. In `snapshot_module.RESTORE_BLOCKED`.

## Advance sync & field presence (polling — no websockets anywhere)
- The show page's multi-user behavior is ALL HTTP polling from app.js:
  advance tab → `GET /shows/<id>/sync/advance` every **2 s** (merges other
  users' field values, returns presence); other tabs → `POST /shows/<id>/
  heartbeat` every 15 s (presence + "someone saved" banner only).
- **2 s is the floor, not a dial**: saves are debounced 1.5 s so faster
  polling can't deliver edits sooner, and every poll WRITES (presence upsert
  into `active_sessions`; the 3-minute prune (60 s before 3.88.0) runs at most every 30 s per
  worker). Don't lower it; don't remove the `_syncInFlight` overlap guard.
- Each poll reads all its state in ONE `FROM shows s` statement (changed
  fields as `json_object_agg`, the cursor's MAX(updated_at), last-saved,
  attachments_rev) — one snapshot, so a save committing mid-poll can't move
  the cursor past an edit the client never got. A deleted show → 404 (the
  presence upsert would 500 on the FK). `save_advance` writes only fields
  whose value changed (one `unnest` upsert), so `updated_at` — and thus what
  other tabs receive — moves only for real edits; keep it that way.
- Per-field presence: focusin/focusout in `bindAdvanceForm()` sets
  `_focusedField`, which rides on every poll into
  `active_sessions.focused_field` (one row per user per show — one focused
  field per user by design) and renders on other clients as the chip +
  typing dots in `_renderFieldIndicators()`. That renderer must keep
  removing `.field-presence-row` containers each poll (removing only the
  chips leaks empty rows), and keep `CSS.escape()` on the incoming field
  key. Server side, `_upsert_active_session()` clamps client-supplied
  tab/focused_field — it's the single choke point for both callers; keep it.
- Presence visibility window is 45 s (prune at 3 min since 3.88.0): someone closing their
  tab mid-focus leaves a chip for up to ~45 s. Known/accepted.
- Conflict model is still last-write-wins with NO per-field versioning; the
  "don't echo my own writes" filter is per-show (`shows.last_saved_by`),
  not per-field. Any future live-typing work needs per-field authorship
  first — see the 2.34.0 README entry before touching this.

## Mobile view (shared templates + mobile.css) — check EVERY UI change in both modes
The site has a mobile presentation (iPhone is the reference device). It is NOT
a separate set of templates — the same Jinja templates render both modes, and
that is deliberate (no dual-maintenance drift). What switches:
- `_resolve_view_mode()` in app.py picks `mobile`/`desktop` per request:
  `?site=mobile|desktop` (one-off, prefetch-safe, no cookie) → `view_mode`
  cookie (set by POST `/account/view-mode`; `auto` clears it) → User-Agent
  sniff (phones yes, iPads deliberately desktop).
- In mobile mode base.html adds `class="mobile-view"` on `<html>`, loads
  `static/css/mobile.css`, and renders extra chrome: fixed top header
  (`m-header`), show-page tab strip (`m-showtabs`), bottom tab bar
  (`m-tabbar`), and reuses the desktop sidebar as a slide-in drawer
  (`m-drawer-open` on `<html>`). The desktop rail/collapse script and
  `force-rail` are skipped entirely in mobile mode.
- ALL mobile styling lives in `static/css/mobile.css` and every rule is
  scoped under `html.mobile-view` — don't put phone tweaks in style.css and
  don't put desktop styles in mobile.css.
- The "Switch to mobile/desktop site" links live in the sidebar/drawer
  footer next to the version number (`setSiteMode()` in base.html).
- The mobile tab strip calls `switchTab()` directly, never the desktop
  `.tab-btn` buttons — so show-page lazy init must hook `switchTab()` (see
  `_lazyInitShowTab` in show.html, 3.6.0). Hooking only `.tab-btn` clicks left
  the Labor and Post-Show grids empty on phones.

**Rule for future UI changes: any change to templates, style.css, or app.js
UI behavior must be checked in BOTH modes** (append `?site=mobile` /
`?site=desktop` to the URL to flip without a phone). New page chrome,
modals, or wide tables usually need a companion rule in mobile.css. Do not
gate features by view mode — mobile hides nothing; it only restyles.

## Page weight, help, polling (3.101.0)
- `_gzip_response` (after_request) compresses HTML / JSON / JS / CSS over 1 KB
  for clients that accept gzip; static files keep their ETag / 304. Never gzip
  twice, a stream or a range.
- Help text lives in `static/js/help.js` (+ `projects_assets/projects_help.js`,
  gated), loaded on the first `openHelp()`; base.html holds only the stub.
  Never inline help tables in a template again (107 KB on every page).
- Show-tab polls go through `_pollDue()`: a hidden tab polls every 30 s and at
  once when it is shown again (45 s presence window). 2 s stays the floor.
- `fetchOk(url, opts)` (app.js) = fetch that alerts the server's error and
  returns false: use it wherever a refused write would otherwise look done.

## Uploaded files in PDFs — every reader is bounded (3.101.0)
- PDFs: `_pdf_reader(data)` (inflate budget per file), never `PdfReader()`
  direct; owner-password files are decrypted (`_pdf_plain`) or listed. Text /
  CSV / log: `_wrap_text_html` (character + line cap, zero-width breaks). Every SVG, long
  text and large picture is laid out in `render_upload.py` (a child with CPU /
  memory limits), never in the worker — a name filter on SVG tags can't work.
  What can't be added is NAMED on a page (`_pdf_left_off_page`), never dropped
  silently. Never `fitz.open()` an upload in the worker to
  repair / decrypt it: `render_upload.repair` (PyMuPDF inflates without limit
  and ignores filetype='pdf' for HTML / Office content). A file left out only
  because the server was busy (`_PDF_LEFT_OUT`) makes the export not reusable.
  `_pdf_extra_pages` proves each attachment alone (write + re-read)
  before the merge: pdfrw reads lazily, and one damaged file took them all.
- Office containers: `_office_zip_ok` (expanded size) before LibreOffice; the
  .docx text fallback is `project_docs.extract_isolated`, never python-docx
  in the worker.
- `_store_show_attachment` uploads to S3 BEFORE the INSERT, with no show lock
  held. Archive / purge select metadata only, never the bytes.
- Invoices read paperwork with the DB open and convert / merge after
  `db.close()`.

## Bulk reads and claims (3.101.0)
- Many shows in one report → `_show_rows_batched(ids)` around the labor
  engines (same math, one query per table). Never loop an engine without it.
- Hourly backups tick every 10 min and act on the AGE of the newest file, so a
  new lead never skips one; other lead / leader jobs use cron, not interval.
- A job that mails CLAIMS its rows first (`email_send_log` recipient_count -1,
  or a conditional UPDATE … RETURNING); a crash after the claim means no mail,
  never two.
- A technician's BILLED rate is a client-facing number (the owner's call,
  3.106.2): every user who can open the show sees it on the labor estimate and
  the settlement. Don't hide it there. Overhead & Project Crew still drops
  rates and costs for non-schedulers (`_hide_pay`, `pay_hidden`), and training
  notes leave the server only for `_can_schedule_labor()`.
- PDF forms save `{changes, defaults}` (merged under the row lock); `values`
  = a page from before 3.101.0. The template snapshot counts only while
  `submission.template_id` is the field's template.
- Show merge: `_merge_day_data` / `_merge_schedule_split` keep the duplicate's
  day PMs, notes and rows on days the keeper has not planned; `_merge_warnings`
  names the rest in the preview. A new per-day table must join both.

## Hover preloading (Speculation Rules)
Logged-in pages carry a `<script type="speculationrules">` block (base.html)
that prefetches same-origin links on hover so navigation feels instant on
Chromium — but ONLY in a secure context (HTTPS via the gateway, or
localhost). Plain-HTTP LAN access (http://10.x.x.x) is served by the
`<link rel=prefetch>` hover fallback in app.js (also used by Firefox), and
`_prefetch_cache_window` in app.py marks prefetch-purpose responses
(`Sec-Purpose: prefetch`) privately cacheable for 30 s so the click can
reuse the hover's copy — don't widen that window or its conditions. Rules:
- Prefetch fetches HTML only — no JS runs on hover, so sync polls, presence,
  heartbeats, and read receipts are never triggered by a hover.
- **Any new GET route with side effects or expensive generation (PDFs,
  downloads, exports) must be added to BOTH exclusion lists** — the
  speculationrules block in base.html and the EXCLUDE regexes in app.js's
  `_initHoverPrefetch` — or given `class="no-prefetch"` on its links. (Better:
  make mutating routes POST, as the rest of the app does.)
- Multi-user staleness is handled two ways: the advance tab's first sync poll
  silently merges the freshest field values, and app.js reloads once any page
  served from a prefetch older than 30 s — measured by comparing the
  `page_rendered_at` stamp (context processor in app.py) against a HEAD
  request's Date header, both server clocks, so client clock skew can't
  cause false reloads. Don't remove the stamp from `inject_version()`.
- Ordinary responses must stay non-cacheable (no Cache-Control on HTML) —
  the ONLY exception is the 30 s prefetch-purpose window above. Chrome's
  speculation prefetch cache is separate and capped at ~5 min. Don't add
  Set-Cookie to ordinary GETs — a cookie change invalidates pending
  prefetches (the DB session interface already only sets cookies when the
  session changes).

## VPS gateway (gateway/) — status, routing, edge rules (3.5.0)
- **Public status is ONE word.** `/__gate/uplink` → `{"state": online|offline|unknown}`
  and the pill on gate pages. Never put an address, port, exception text,
  HTTP code or server count in anything a visitor can see (journal only).
  Visitors must never be able to trigger a probe: pages/endpoints read the
  monitor's cached state only.
- **Tell the visitor "offline" only when the payload was never delivered**
  (`UplinkDown`: `_never_delivered()` = connect timeout / urllib3
  `NewConnectionError`, or no primary). Anything that reached an app stays
  generic, or it becomes an account-existence / code-correctness oracle.
  `GATE_OTP_UNSENT` / `GATE_OTP_UNCHECKED` must never match fail2ban's
  `GATE_OTP_FAIL ip=` regex.
- **One app instance at a time.** Codes, guesses, the health probe and the
  log relay go to `_pick_upstream()` (the primary) only; other servers get
  only the unauthenticated `/internal/cluster/primary` discovery probe. Never
  re-send a payload a server received (second code mailed / second guess
  spent); fail over only on `_never_delivered()`. No primary → send nothing.
- All tunnel HTTP goes through `_tunnel()` (trust_env=False) with
  `allow_redirects=False`: the secret header must not follow a redirect or
  go through an env proxy.
- `_client_ip()` = RIGHTMOST `X-Forwarded-For` entry, validated as an IP.
  `_safe_next()` (gateway) and `_safe_local_path()` (app) refuse `//`,
  backslash and control characters: browsers strip tab/CR/LF, so
  `/<TAB>/evil.com` becomes `//evil.com`.
- **Caddyfile: blocking must be a `handle`.** Caddy orders directives
  (`handle` before `respond`), so a bare `respond @blocked 404` next to a
  catch-all `handle` never runs. Verify edge changes with `caddy adapt`
  (route order) and a live Caddy, not by reading the file.
- **Caddy is SHARED (3.28.0)** with glow.lighting on cyclorama. Main
  `/etc/caddy/Caddyfile` = global options + `import /etc/caddy/sites.d/*.caddy`;
  321T owns ONLY `sites.d/321theater.caddy`. install.sh must never rewrite the
  main Caddyfile wholesale or touch another app's file, must `caddy validate`
  the whole config before reloading, and restores its files if Caddy rejects
  them. `--rewrite-caddy` regenerates only `321theater.caddy`.
- The offline page (`gateway/offline/unavailable.html`) is served by CADDY
  (`handle_errors`) so it works with the gateway down: keep it
  self-contained (inline CSS/logo, no script) and branded; it must never
  say "can't reach the theater". Flask must not serve it (not in static/).
- **Log relay:** the gateway's `log` records are queued and POSTed to the
  primary's `/internal/gateway/log` → `syslog_logger`. Relay trouble is
  noted on the separate `gateway_relay` logger, never on `log` (it would
  re-queue itself). Don't give the VPS direct access to the internal
  syslog server; the WireGuard rule confines it to the app's port.
- App errors reaching the browser via the gateway use `_client_error_text()`
  (raw exception text can carry internal hosts).

## My Shows (3.7.0)
- `/my-shows` = the Shows board (`_render_show_board(mine=True)`) narrowed to
  ACTIVE shows where the user is the `production_manager` advance value or
  a `show_labor_days.cover_pm`. Both store the contact NAME, matched
  case/space-insensitively against the contacts linked to the user
  (`contacts.user_id`, kept in sync by `_sync_contact_for_user`; display name
  as fallback) — `_my_pm_show_ids()`. No archive section.

## Performance Company asset rates (3.8.0)
- `asset_company_rates` (asset_type_id, company) = special day/week rates;
  companies come from the Arts Groups list (`arts_groups` — the field is an
  arts_group_dropdown storing the NAME) plus any plain dropdown options
  (`_performance_company_options`), matched via `_company_key()`.
  `_price_asset_line()` is THE pricing call for add + re-date (company rate
  if the type has one, else standard; same `_compute_locked_price` math);
  `show_assets.rate_company` records which card priced the line.
- An approver's typed price is an override only if it differs from the
  computed price AND (on a company-rated line) from the standard price — a
  client echoing the standard rate must not knock a line off its company
  rate. The approvals add preview must mirror `_compute_locked_price`.
- **Pinned units (3.16.2):** any surface that lists show gear must show the
  pinned unit (`sa.asset_item_id` + `LEFT JOIN asset_items ai` →
  `unit_barcode`, label `Unit <barcode>` / `#id`): Assets tab, Approvals,
  asset/final/combined invoice + advance PDFs, dashboards, Rental Lines.
  `_compute_asset_snapshot_hash` appends the unit id ONLY for pinned lines,
  so unpinned lines hash as before — keep it that way (changing every
  tuple would un-approve every show on its next edit).
- Company changes never silently re-price: the Assets tab offers Re-price
  (`…/assets/apply-company-rates`) for lines whose `rate_company` doesn't
  match, skipping hand-priced lines (`_asset_line_hand_priced`).
- **Rate periods (3.19.0):** `asset_company_rates` is keyed by `id` with
  `start_month` / `end_month` (1st of the month, NULL = open; end runs to
  that month's last day). One company may hold several NON-overlapping
  periods per type (`_save_company_rates` refuses overlaps). A line takes the
  card in effect on its RENTAL START — always via `_company_rate_on(cards,
  date)` over `_show_company_rates()`'s `{type: [cards]}`; never index a
  single card per type. The show-assets JSON keeps `company_rates` (card on
  the default rental start, for old tabs) and adds `company_rate_periods`
  (show.html / asset_approvals.html pick by start date). Asset Manager →
  **Company Rates** lists every rate (`/settings/asset-company-rates/all`,
  CSV `…/export`, syslog ASSET_COMPANY_RATES_EXPORT).

## Piano Tuning module (3.9.0)
- Optional module `piano_tuning` (APP_MODULES). `piano_tunings` table; the
  manager = admin or `users.is_piano_manager` (`_is_piano_manager()`,
  `@piano_manager_required`) — a 321Theater flag, never `is_app_*`.
- Statuses (3.10.2): requested → scheduled (= sent to the vendor; a tuning
  date also moves it there) → completed, plus cancelled. 3.21.0 adds
  **seen** ("Seen / In progress", between requested and scheduled;
  `PIANO_OPEN_STATUSES`): bells the requester, leaves the nav badge (badge
  = unseen requests + cancel requests), and for the PM behaves like
  requested — a PM edit keeps it 'seen' (a submitted 'requested' is read
  as the current status). 'sent' is gone
  (migrated; an incoming 'sent' is read as 'scheduled'). Start time only —
  `tuning_end` is legacy, never set or shown. Vendors = `piano_vendors`
  (typical price fills an EMPTY cost client-side); tunings keep
  `piano_vendor_id` + a `vendor` name snapshot; vendors archive, never delete.
- A tuning with a tuning_date (not cancelled) owns ONE schedule row
  (`schedule_rows.piano_tuning_id`). `_sync_managed_schedule_rows()` is the
  only writer of those rows and MUST run after anything that rewrites
  schedule_rows (save_schedule, history restore, show merge) — the browser
  rebuilds the schedule wholesale, so without it a stale tab drops the row.
  Every sync deletes and re-inserts each row in time order within its day
  (day = `day_date` rows + legacy perf_id rows of that date); placing only on
  first insert stranded it when the time changed.
  The editor renders them read-only (`.piano-sched-row`, `data-piano-id`);
  copy-day / template-replace skip them.
- Piano = an asset type under a GROUP (parent type) or in a category named
  like 'Piano' — groups with children are headings, excluded (3.11.0)
  (`_piano_asset_types`; stored as `piano_asset_type_id` + name snapshot in
  `piano`); free text only when no such category exists. No location field
  (always the stage). "Not on Assets tab" warning = `_piano_booked()` (direct
  line or system component) — a warning, never a block.
- Cost + paperwork (3.10.0) live on ONE linked `show_external_rentals` row
  (`piano_tuning_id`), kept by `_sync_piano_external_rental()` (exists while
  not cancelled and cost or PDF present; cancel deletes it + its file). So it
  shows on the Assets tab / Asset Estimate / Final / Combined Invoice like any
  external rental — never add a second billing path. The external-rental
  edit/delete routes 409 on these rows, and they're excluded from
  `_compute_asset_snapshot_hash`, the Approvals page list and its pending
  count — the piano manager owns the charge, asset approval never sees it.
- The PIANO is gear: a PM request for a piano not on the show books it first
  via the ordinary `POST /shows/<id>/assets` (client-side in show.html's
  `savePianoRequest`), so availability/pricing/asset approval apply. Don't add
  a second, server-side booking path. The one server-side asset write is
  `_piano_pin_unit()` (3.21.0): every tuning save (create + update) pins the
  tuning's unit on the show's ONE unpinned qty-1 line of that model (type
  allows units, unit not retired/maintenance, no other line holding it over
  that line's dates), then `_reset_asset_approval`. It never adds a line;
  anything ambiguous stays a warning. `_piano_on_show(..., unpinnable=)`
  never reports 'other_unit' for a model that can't pin units.
  3.34.0 widened it: `_reset_asset_approval()` runs it for every open
  tuning (`_piano_pin_open_tunings`, re-entrancy guarded, `reset=False`
  inside; DB-tools callers pass `pin_tunings=False` so an admin's un-pin
  sticks) so a piano booked AFTER the request picks up the S/N; ranking:
  covers the tuning date, then qty 1, then id; a qty-N line is SPLIT
  (N-1 + one pinned qty-1 copy — still never a new booking). It returns
  (sa_id, reason); `POST /piano-tunings/<id>/pin-unit` ("Pin unit" button)
  shows the reason (`_PIANO_PIN_REASONS`). "Any unit" →
  `_piano_default_unit()` (the one unit pinned on the show, else the
  model's only unit), server and form.
  Paperwork uploads (`/piano-tunings/<id>/paperwork`) go to that row via
  S3/DB like other rental PDFs.
- 3.10.3 rules: S3 deletes are collected (`s3_deletes`) and run by
  `_piano_s3_cleanup()` only AFTER `db.commit()`. `_sync_managed_schedule_rows`
  locks the show row first and compacts sort_order. History restore skips
  rows carrying `piano_tuning_id` (the sync re-adds them). A PM may edit/cancel
  only while 'requested'/'seen' AND the manager hasn't set vendor/cost/paperwork. A
  submitted piano/vendor equal to the stored one is accepted unvalidated (so
  retired/legacy values survive a Save). Non-managers never get
  manager_notes / sent_by / updated_by from the show endpoint. Piano rows are
  locked on the rental routes only while the module is on.
- **Unit-aware (3.17.0):** `piano_tunings.piano_asset_item_id` = the exact
  unit (S/N = the unit's barcode, `_piano_unit_label`). `_piano_asset_types`
  returns each model's live `units` + `allow_unit_selection`;
  `_piano_resolve(db, vals, require, cur)` validates the unit belongs to the
  model and writes the name snapshot `"<model> · S/N <barcode>"` — every
  display (schedule row, external-rental line, emails, lists, reports) reads
  that snapshot, so don't add per-surface unit lookups. A model change clears
  the unit; an unchanged stored unit is accepted unvalidated. On-show check =
  `_piano_on_show()` (True / False / None / 'other_unit' via
  `_piano_pinned()`); the PM booking pins the unit only when the type allows
  unit selection.
  Schedule row (3.18.2): a tuning at "Any unit" appends the S/N(s) pinned
  for its model on the show (`_piano_show_pins` → `_piano_schedule_text`);
  `_reset_asset_approval` calls `_piano_schedule_refresh` so a pin change
  re-syncs the row (no-op when the text already matches).
- **House tunings (3.18.0):** `piano_tunings.show_id` NULL = a show-less
  tuning (maintenance…; `purpose`), created by the manager via
  `POST /api/piano-tunings`. They NEVER get a schedule row or an
  external-rental charge (the update route skips both syncs when show_id is
  NULL; `_sync_piano_external_rental` requires a show), no PM edit or
  cancel-request, no paperwork upload. Lists/counts use LEFT JOIN shows;
  `_piano_on_show` returns None. Reports → Piano include them by their own
  date only when no venue/company/drill filter is set.
- **The show-page panel is the `piano_tuning` FORM FIELD TYPE (3.16.0)** —
  rendered by `render_adv_field()` (show.html) via the `piano_tuning_panel()`
  macro wherever the field sits; never re-add a hard-coded placement. One per
  form: the add/edit routes refuse a second, and the template renders only
  the first (`_piano_ns`; the panel's ids/JS are single-instance — keep
  `#piano-tuning-section`, notifications deep-link to it). Screen only:
  skipped by advance_pdf.html and the change-alert query. The upgrade seeds
  one field ONCE (marker `piano_tuning_field_seeded:<app_schema>` in shared
  app_settings) at the end of backline_section; FORM_FIELDS_SEED has it for
  fresh installs.
- **Service record (3.19.0):** a COMPLETED tuning owns one `asset_logs` row
  (type 'service', `asset_logs.piano_tuning_id`) on the unit that was tuned —
  `_sync_piano_service_log()` is its only writer (piano update route + house
  create): explicit unit → the one pinned unit of the model on the show →
  the model's only live unit → the unit an earlier entry sits on. None →
  no entry (the Manage dialog warns). Leaving 'completed' removes it; edits
  rewrite unit/date/text. init_db's one-time backfill mirrors the first
  three rules and `_piano_service_body`. Syslog PIANO_SERVICE_LOG.
- Cancellation request (3.11.0): once the manager is on it, a PM only ASKS
  (`/piano-tunings/<id>/cancel-request` POST; DELETE = withdraw / manager
  decline) — `cancel_pending` = flag set and status in PIANO_OPEN_STATUSES. The
  manager cancels through the normal status change. Refusals syslog
  `PIANO_TUNING_DENIED reason=…`; every write route syslogs.

- **Auto-complete (3.92.0):** app_settings `piano_complete_mode` manual
  (default) | auto + `piano_complete_days` (0–60), edited by the piano
  manager (`/api/piano-tunings/settings`). `run_piano_auto_complete`
  (hourly :45, leader-gated, module on, mode auto) completes ONLY
  'scheduled' tunings whose `_PIANO_DONE_DATE_SQL` (show's last day, house
  tuning's own date) is N days past; each is claimed with a conditional
  UPDATE, then `_sync_piano_service_log` + `_piano_bell_done`, audit
  username 'system', syslog PIANO_AUTO_COMPLETE. Never auto-complete
  requested / seen (nobody booked the tuner).

## Fire Watch (fire_watch_module.py, 3.106.0) — sandboxed, module `fire_watch`
- ONE `register(app, **deps)`; never imports app.py. Manager = admin or `users.is_fire_watch_manager` (never `is_app_*`). `fire_watches.show_id` NULL = house watch: never a schedule row or a charge.
- MANAGED rows: a `schedule_rows` / `show_external_rentals` row with `piano_tuning_id` OR `fire_watch_id`. Every query that means "ordinary rows" uses `_UNMANAGED_SQL` / `_UNMANAGED_SR` / `_UNMANAGED_ER`. `_sync_managed_schedule_rows` is the only writer of managed schedule rows and must run after anything that rewrites schedule_rows. It writes only when something changed (a fire watch can own hundreds of rows). In app.js use `_schedManaged(r)`; one watch has MANY rows, so a row is named by `fire_key` / `data-fire-key` (id:date:start), never by the id; `.piano-sched-row` = any managed row, `.fire-sched-row` = fire watch.
- A fire watch makes its own day in the editor and the schedule PDF when its date is outside the run, and it prints on a dark day. In the PDF builder the "show with no dates" fallback runs BEFORE those off-run days are added, or the undated rows vanish.
- A show with no dates always has ONE floating dateless day in the editor (`NO_DATE_DAY` = `'__null_day'`, app.js `_SCHED_NO_DATE`); `_build_schedule_days(include_orphans=True)` never returns an empty list. When the show gets a date, `_renderScheduleDays` promotes that pane to the first day. Never let an off-date day be the only pane: new rows would take its date.
- An off-date day carries `watch`: 'only' (just a fire watch: FIRE WATCH tab, "it prints" note, no Add Row / Tools), 'some' (other rows beside it, which do not print) or ''. The pane keeps it in `data-watch` ('none' for ''); `_schedMerge` redraws the days when it changes. show.html and app.js `_setOrphanNote` / `_schedDayLabel` render the same words: change both.
- **One permit + one form per SHOW (3.113.0, the owner's call; 3.111.0's one-per-day was a mistake):** a show has at most ONE open watch (`_other_open`, under the show row lock: create, reopen; older shows and merged shows can have more and keep them, the merge preview warns). The watch has a list of TIMES: `fire_watches.times`, one `YYYY-MM-DD HH:MM-HH:MM` a line, end <= start = next day, never overlapping. Read them ONLY with `_times(w)` (it also reads the rows from before 3.113.0); write them only with `_time_cols()`, which keeps `watch_date` / `start_time` / `last_end` in step. A times write sends `base_times` (409 on drift).
- Suggestions (`_plan`, in the panel GET, read-only): performances, schedule rows that name an effect, rehearsals; effects from the Advance Sheet, gear names and schedule rows (`_EFFECT_WORDS`; `_named()` reads "No haze, fog, or lasers" and "No pyro, four candles"). They only fill the form; the server never books a time by itself.
- **The schedule for the inspectors** (`templates/pdf/fire_watch_schedule_pdf.html`) = 321T paperwork look with the venue's logo + colors (the owner's call). `_make_pdf` adds it as the last page(s) of the form and raises when it can't. Left off only for a ONE-DAY watch whose form prints the date and every time (`_times_on_form`, 3.116.0, the owner's call); one date / time box changed by hand, or a list of times too wide for its box (`_fit_size`), brings the page back. `/fire-watches/<id>/schedule.pdf` = it alone, for all who can open the show.
- Cost = permit (short / standard by notice to the FIRST date) + the times by the setting `price_mode` (3.116.0, the owner toggles it): 'block' (default) = full 4-hour blocks, each time by itself; 'hour' = first 4 hours (the minimum) + each hour after 4 (a part counts). Read a row's mode ONLY with `_mode()`. `price_mode` / `permit_amount` / `first_amount` / `hour_amount` are snapshots: settings never reprice a watch (only a changed permit type or the manager's `reprice`). Each day keeps the day it was requested (`notices`: a day a PM adds = today, a day the manager adds = the notice_date then); `notice_date` = the entry of the first date. Rows from before 3.111.0 keep their old cost until their times change.
- Billing: `_ER_BILLED_SQL` covers fire watch lines (`bill_on_invoice`). Never add a second billing path.
- Send: claim `email_state` ('sending') and commit before the mail; no DB connection across PDF / SMTP; only a good send sets Sent; a repeat needs `resend`; 'uncertain' is never retried automatically. While a claim is live (< `STUCK_SEND_MIN`) every write to the watch or its form is a 409 (`_sending`), so the form that went out always matches the watch. A new write route must call it under the row lock.
- **Filed form (3.116.0, the owner's call):** `_file_form()` puts the form in `show_attachments` (through the injected `_store_show_attachment` / `_archive_show_attachment`, never a second path) after a good send (the mailed bytes) and when the manager moves requested / seen to Sent / Completed by hand. AFTER the commit, so a failure never undoes Sent; it answers `filed` true / false / null. `attachment_id` = the last one; a new one or a cancellation archives it (`_archive_form`). House watches: none.
- Opening a closed watch or tuning again clears its cancel request columns.
- Time dates and the rundown preview day are limited to 2000–2100 (the end time and the 7-day window add days).
- `fw:` source keys are stored in PDF templates: never rename one. A template used by Fire Watch can't be deleted.
- **Box links (3.112.0):** `static/js/pdf_link.js` (pure; `node static/js/pdf_link.js` = self-test, add a case with every rule) guesses a box's source from its label / the printed text near it. Only the BUILDER calls it and writes `source_key`, where a person sees it: never guess at print time. In doubt = no link; a link made by hand is never changed. A new `fw:` source needs a rule there. Box names are unique (`unique_box_names`): values are kept by name. A builder save answer never replaces edits made while it ran (`_edits`).
- `manager_notes`, form values and e-mail details go to managers only and are never searchable.
- `_PANEL_FIELD_TYPES` = one-per-form panel fields. The advance PDF drops fire_watch fields in the loop itself: the blank lines of a skipped field are part of the export hash.
- security_rundown SECTIONS may have `busy(db, day)`: True = send the day even with no show.
- The Home timeline reads schedule rows of the viewed day and the TWO days before (a row from before 3.113.0 can run 48 h).
- Nav key stays `piano_tuning` (saved layouts); badge `external` reads `/api/external-services/pending-count`.

## External Services + Fire Watch UI
- `/external-services` (`external_services.html`) = `_piano_column.html` (left, `#xs-piano`) + the fire watch column (right, `#xs-fire`). Each column renders only for its own manager with its module on; both off = 404. `/piano-tuning?…` redirects with its query. Deep links: `?open=<tuning id>`, `?fire=<watch id>`.
- Lists are `.xs-table` inside `.xs-list` (a CSS size container): a table when the COLUMN is wide, cards when it is narrow. A new column needs `data-l="Label"` or an `xc-*` class. Never put a dialog inside `.xs-list`: containment breaks `position: fixed`.
- `static/js/fire_watch.js` is one file for the show panel and the manager page. DOM only through `h()` (textContent); the one innerHTML is `renderTaggedText`, which escapes. `watchFields()` is THE form for the PM, manager and house dialogs (`setPlan()` gives it the suggestions). `replaceChildren` / `append` print `null` as text: filter optional nodes.
- `price()` and `span()` in that file only preview the server's `_price` / `_time` (fire_watch_module.py). Change both together; the server's number is what is saved.
- Every status write sends `base_status` (409 on drift). Sent goes through `saveSent()`: it names the addresses before an automatic e-mail, and a resend always needs a confirm.
- Fire rows are read-only everywhere and marked red: `.fire-sched-row` (editor), schedule_pdf.html, `.tl-fire` (Home timeline; its rule must stay more specific than the `.tl-sched` lane tint). A new surface that lists schedule rows must mark them too. In the editor the visible note is `.fire-note` text; the `.sched-cell` beside it is hidden and `_schedSetCells` updates both.
- The panel is a form field type (`fire_watch`), one per form, screen only. The form preview renders it with no `show`, so the script must do nothing without `data-show`.

## PDF form stamping (`_stamp_pdf_form`) — nothing is dropped silently
- `insert_textbox` draws NOTHING when the text is too long (negative result). Text that does not fit gets a smaller font (to 6 pt), then the part that fits plus a page at the end with the full text (`_wrap_for_box`). Text that fits must keep the old drawing calls.
- **Plain text (3.114.0):** a box of type `label` prints its own `text`. It is not a field: every reader of `fields_json` / `template_fields_snapshot` must leave it out where a person fills or counts boxes (filler, Fire Watch form, `field_count`, automatic links) and keep it where the form is stamped (`_make_pdf` drops blank boxes, never labels). It never takes a value or a source.
- `_clean_pdf_fields()` is the one check of the builder's boxes (save and preview). `POST /settings/pdf-templates/<id>/preview` uses the real stamper and writes nothing: never draw a second version of the output in the browser.
- **Export / import (3.115.0):** the file is JSON (`_PDF_TEMPLATE_FILE`, version, PDF base64, boxes) and holds no database ids. An import is always a NEW row through `_create_pdf_template()` and `_clean_pdf_fields()`; it never overwrites. A new template column that matters goes in both routes.
- Builder numbers are PDF points from the top left. The grid is per browser (localStorage `pdfBuilder.grid`) and never stored on the template.

## Inbox: Messages, reminders, mentions (chat_module.py, 3.47.0) — SANDBOXED
- `chat_module.py` never imports app.py: ONE `chat_module.register(app, …)`.
  Module key `messages` (default ON). It owns `chat_threads` /
  `chat_participants` / `chat_messages` and writes to ONE main-app table:
  `show_comments` (`chat_thread_id` marks the origin), only for a thread
  whose `post_to_comments` is on. UI = base.html `#inbox-panel` +
  `static/js/chat.js` (floating `#inbox-fab` on desktop, `#m-inbox-tab` in
  the phone tab bar; the old bell panel is gone — `#notif-panel-list` lives
  in the inbox and `toggleNotifPanel()` opens its Notifications tab).
- A thread = sorted participant ids (`member_key`) + optional `show_id`; the
  same people + show reuse it (find-or-create under
  `pg_advisory_xact_lock`). Own-only thread = "Notes to self". New threads
  tag ACTIVE shows only. No add/remove-participant route exists — don't add
  one without thinking about who then reads the history.
- **PRIVATE: keep every rule.** Every route goes through `_member()`
  (chat_participants); no admin bypass. Never index chat text in
  find_module's `_sources_sql`, never put a body in audit before/after or
  syslog, never add the tables to snapshot inspection
  (`snapshot_module.PRIVATE_TABLES`: not listed, diff 403, also
  RESTORE_BLOCKED). Emails quoting messages are `sensitive: True`.
- **Post to comments is never implicit.** Thread-level switch
  (`…/comments-mode`, any participant, needs a show + a non-read-only
  account) that writes a `kind='system'` line into the thread. Every send
  carries the sender's on-screen belief (`post_to_comments`); a mismatch (or
  a missing flag) is a 409 `comments_mode_changed` and NOTHING is sent.
  Composing "private" into a thread that already posts → 409
  `thread_is_public`; chat.js opens it with the text as a draft. Keep the
  banner, the orange composer and the "Send + post to comments" label —
  they are the user's requirement that nobody is caught off guard. Read-only
  accounts can't send in a posting thread (the show-comment rule).
- **A draft is sent only in the mode it was written under (3.48.1).**
  chat.js `_draftPub` records the mode when typing starts; `send()` refuses
  ONCE with a notice when the mode differs at Send (the poll may have
  redrawn the banner a moment before Enter) — the server 409 covers only
  the case where the poll hasn't arrived. Keep both. Drafts belong to a
  LOADED thread (`!S.thread.loading`); the poll never rebuilds a row that
  holds an open time picker (`S.redrawPending`, `drawDue` signature).
- "Public" always means `post_to_comments` AND a `show_id` (a deleted show
  leaves `show_id` NULL with the flag still set). `is_self` comes from
  `member_key == str(uid)`, never from "no one else is left" (a deleted
  account's conversation is not a note to self).
- Reminders: `chat_messages.remind_at` is TIMESTAMPTZ (the browser sends
  UTC ISO), compared with `NOW()`; private to the author (`_msg_out` only
  returns it for `mine`); due ones count in the badge until Done. No job
  computes "due" — the status poll does.
- Polling: ONE `/api/chat/status` poll (30 s, visible tabs) paints every
  badge incl. the sidebar bell (app.js skips its own bell poll when
  `#inbox-panel` exists); the open thread polls 5 s; all GETs are
  side-effect free — reading is `POST …/read`. chat.js builds everything
  with textContent.
- **@mentions** (links carry `&comment=<id>`; app.js renderComments() lands
  on and highlights that comment on the FIRST render only, then drops the
  param so polls keep sticking to the bottom): `_notify_comment_mentions()` (post + edit of a comment, and
  public chat messages via the injected dep) → `notify_users(kind='mention')`.
  `_mention_user_ids()`: longest names first and consumed (locked / pending /
  viewer names consume too, they just aren't notified), and a mention needs
  a non-word character on BOTH sides (`x@steve.com` is not one). The
  notification carries `field_key='comment:<id>'`;
  `_mention_notifications_sync()` withdraws / corrects unseen ones when the
  comment is deleted / edited.
- **Email**: `user_notify_prefs` (app schema, missing row = all on; My
  Account → Email notifications, `/account/notify-prefs`). `run_inbox_emails`
  (5 min, leader-gated, skips on DatabaseUnavailable): messages unread for
  `_INBOX_EMAIL_DELAY_MIN`, due reminders (`chat_module.pending_email_items`,
  which stamps `emailed_up_to_id` / `remind_emailed_at`), unread mentions
  (`notifications.emailed_at`). Stamps commit BEFORE sending — at most once,
  never a retry loop. Every claim is ATOMIC (`FOR UPDATE … SKIP LOCKED` on
  chat_participants, `UPDATE … RETURNING` for reminders and mentions):
  `am_i_leader()` is true in every worker when the leader is forced or the
  heartbeat is off, so the job must be safe to run several times at once. Always through `_send_email` (TEST_MODE chokepoint).
- `_ER_BILLED_SQL` (piano, 3.47.0): a piano tuning's external-rental line is
  billed (invoice line, totals, appended paperwork) only when
  `piano_tunings.bill_on_invoice = 1` (default 0, manager-only field). Every
  BILLING query filters with it; the Assets tab and Reports do not (the cost
  stays a visible show expense). Don't add a billing read that skips it.

## Projects module (projects_module.py + projects_docs_module.py, 3.49.0) — SANDBOXED, PRIVATE, ROLLING OUT (3.66.0)
Private projects (a festival, a PA install…): tasks with dependencies, a
Gantt timeline, linked / generated shows, contacts, comments with @mentions,
budgets with sources, versioned files with in-page preview, rich-text notes,
a summary PDF. Read the two module docstrings first — they state the rules
in full. Module key `projects`, default OFF.
- **Files:** `projects_module.py` (the gate, `core`, projects / members /
  tasks / comments / shows / contacts / search / admin), `projects_docs_module.py`
  (budget, files, notes, PDFs — registers through `core`), `project_docs.py`
  (pure helpers: text extraction, .eml/.msg parsing, type sniffing, the note
  HTML sanitizer, html→docx; `python3 project_docs.py` runs its self-test),
  `templates/projects/`, `templates/pdf/project_*.html`, and
  `projects_assets/` (ALL the module's CSS + JS). Neither module imports
  app.py: ONE `projects_module.register(app, **deps)`. Tables are `pm_*`
  ("project" already means Overhead & Project Crew).
- **ROLLING OUT (the owner's call, 3.66.0): the module's EXISTENCE no longer
  needs hiding.** It is being rolled out, so new work should not contort
  itself to conceal that Projects exists — a Project's name may appear where
  the owner puts it (e.g. on crew it requested, on the Labor Scheduler, the
  Home timeline and Labor Overview, 3.66.0). What has NOT changed, and still
  binds every change: ACCESS (module switch + a `pm_access` grant; the owner
  said leave permissions alone), PER-PROJECT PRIVACY (a project's contents —
  tasks, files, notes, budget, comments — are for its members only, no admin
  bypass), `budget_visibility`, and the module's OWN logging (its code writes
  verbs + integer ids to syslog, never project text, and nothing to
  `log_audit`). Text the owner chose to publish onto a main-app record — the
  name of a project's crew bucket in Overhead & Project Crew, a crew group
  named after a task — is that record's data and follows its normal logging
  (overhead logs names); that is a consequence of publishing it, not a leak.
  The concealment machinery below (uniform 404s,
  the updater / perf filters, snapshot unlisting) is still in place and still
  works; leave it until the owner asks for it to be removed. A link into a
  project for someone who is not a member still 404s — show a name, link only
  for members.
- **HIDDEN (3.49.0 – 3.65.x) — the rules as originally built.** Nobody
  without access could tell it existed — except that every ADMIN sees its
  master switch in Settings → Modules (the owner's call, 3.49.0). Read the
  list below as the concealment that EXISTS, not as a bar on new work naming
  the module:
  - Access = module ON **and** a `pm_access` row (`has_access()`; granted by
    an admin at `/settings/projects`, which also holds the on/off switch).
    The role does not matter: an admin without a row has no access.
  - ONE `before_request` gate (`_pm_gate`): any path equal to or under
    `/projects`, `/api/projects`, `/settings/projects` — routed or not, any
    method — is a plain `abort(404)` for anyone else, so the answer is the
    same as for a URL that does not exist (no 405, no OPTIONS `Allow`).
    The admin trees (`/settings/projects`, `/api/projects/admin`) answer to
    any admin, with the module off too. Never add a module URL outside those
    three trees.
  - Nothing of the module lives under `static/`: CSS / JS are in
    `projects_assets/` and served only by the gated
    `/projects/assets/<name>` (fixed allow-list `_ASSETS` — a new file must
    be added there). The module's phone rules (`html.mobile-view …`) and
    light-theme rules live in ITS css files, not mobile.css / style.css —
    the one sanctioned exception to "all mobile styling lives in mobile.css".
  - Shared templates render module markup only inside
    `{% if _proj_on %}` (base.html sets it once from `projects_enabled()`)
    or `{% if projects_enabled() %}` (settings.html notify prefs). `static/js/app.js`
    must never contain the word: the sidebar search extension is the generic
    `window.NavSearchExtra` hook, filled by `projects_nav.js` (loaded only
    for people with access). With access the sidebar says **My Work** and
    `/my-shows` adds the tasks / projects block (`templates/projects/_my_work.html`
    via `projects_module.my_work()`); without it the page is byte-identical
    to before ("My Shows").
  - The `APP_MODULES` entry is listed (its "Open settings →" is the access
    page); the `'unlisted'` mechanism (`_modules_see_unlisted`) remains but
    nothing uses it. `_NOTIFY_PREF_GATED` (`email_tasks`)
    is neither returned to nor accepted from a user without access, and the
    notify-prefs POST is partial (an absent key keeps its stored value).
  - Admin screens must not name it either (review, 3.49.0):
    the only Audit Log row is the master switch's SETTINGS_CHANGE (same as
    any module); grants / revokes / orphan deletes are syslog only (every
    admin reads the Audit Log). `snapshot_module.UNLISTED_TABLES` (every
    `pm_*` table; the tool behaves as if they did not exist — a NEW pm table
    must be added) and `ROW_FILTERS` (notifications `kind='project'`) sit in
    the four row readers. The
    perf collector records nothing for endpoints starting `pm_`
    (`_PERF_LIVE_SKIP_PREFIX` — every module endpoint name must start
    `pm_`) and never keeps SQL text naming a ` pm_` table
    (`_PERF_PRIVATE_SQL`). The in-app updater filters module paths and
    commit subjects (`_update_private` / `_update_public`). Commit messages
    and the README MAY name the module (the owner's call, 3.56.2: the goal is
    that APP USERS don't learn of it before it's tested — the repo is not
    shown to them); what must stay hidden is everything the running app
    shows, so keep that updater filter. File storage kind key is `module_files`, S3
    prefix `mf/`, label "Module files". Accepted, documented limits: that
    File Storage row, `PM_*` verbs + integer ids in syslog, the
    `user_notify_prefs.email_tasks` column name in a snapshot diff.
  - `projects_enabled()` (base.html, every page, error pages too) returns
    False on ANY exception (logged once per process): a missing pm_ table
    must never take the site down for a module that is off.
- **PRIVATE — members, plus admin support access (3.75.0, the owner's
  call).** `core.ctx(db, pid, need, lock)` is the one door (`need` = view /
  comment / contribute / edit / budget / owner): a non-member gets the same
  404 as a missing project — EXCEPT an app admin (role admin, not a document
  viewer) while the module is on: `support_active()` → role **'support'**,
  editor-like rights (`can_edit` / `can_comment` / `can_note` /
  `can_budget`), never `can_manage` (no member add / transfer / delete /
  settings); a member admin keeps their member role; a read-only admin stays
  view-only. No session, no expiry, no activity row (the owner's call):
  Settings → Projects lists every project with an Open link. `has_access()`
  is NOT widened — nav, My Work, the project list / create / sidebar search
  and notifications stay pm_access + membership only (a support admin is
  never notified, assignable or an attendee). The gate / `wrap` /
  `pm_asset` / `pm_api_rev` admit support via `_may_enter()`. EVERY child row is read with
  `AND project_id = %s`. Project text never reaches `log_audit`, syslog
  (`core.syslog` = verb + ids; failures log the exception TYPE only), a URL,
  an e-mail subject, or DB-snapshot inspection. The project's own history is
  `pm_activity`. E-mails are `sensitive: True`. An ownerless project can be
  claimed by its next member (`claim-owner`); an admin can only delete a
  project with NO members (`/api/projects/admin/orphans/<pid>/delete`).
- **Roles:** owner / editor / viewer. Viewers may comment (owner can switch
  that off) and may change the STATUS of a task assigned to them — nothing
  else. A read-only ACCOUNT never writes, whatever its project role. An
  archived project is read-only for everyone until restored — its member
  list too (add / role / transfer / remove refused; a member may still
  leave).
  "Can use the module" = `_access_sql()`: a pm_access row on an account that
  is not a document viewer, not LOCKED and not pending approval (locking is
  how people are offboarded; they keep their rows). A locked / revoked owner
  makes the project ownerless (`_acting_owner_id`): the member first in line
  (`_first_in_line`) may claim it and the old owner row becomes editor.
  `budget_visibility` = members / editors / owner: a member below it gets
  404 from every budget route, never sees `budget_only` files, budget
  activity (`BUDGET_ENTITIES`), budget search hits or budget pages of the
  summary PDF.
- **Writes:** every mutating route takes `ctx(…, lock=True)` (the project
  row, FOR UPDATE), then writes → `core.touch` (bumps `pm_projects.rev`) →
  `core.activity` → commit → `core.syslog`. PUTs are partial (only keys in
  the body). GETs never lock or write (sanctioned exception: `preview.pdf`
  caches the converted PDF). Open pages poll `GET …/rev` (10 s; it also
  returns `today`, so a page left open overnight reloads) and refetch the
  bundle when it moved. A write that changed nothing answers
  `"unchanged": true` with the CURRENT rev — PM.applyWrite never adopts that
  rev as its own (it may be someone else's write); keep the flag on every
  no-op answer. Summary / Risks autosave sends `base` = the text it started
  from; the server 409s with `current` when someone saved in between and the
  page asks Load theirs / Keep mine — never write a whole text field without
  a base check. Bad input is a 400 with a plain message through
  `core.Refuse` — never a 500, never a silent truncation (`LIMITS`, `CAPS`).
- **Dependencies never move a date by themselves.** Finish-to-start, gap 0
  for a milestone else 1 day. A save that leaves a dependent starting too
  early is REPORTED (`conflict` on the task, `new_conflicts` in the write
  response, a notification). Dates move only via `shift-preview` →
  `{moves, token}` → `shift {token}` (the token is a hash of the exact
  moves; a plan that changed in between is a 409). Keep it that way — it is
  the owner's decision ("warning with an option to approve the shift").
- **Shows:** app.py calls `on_show_merge` (merge), `on_show_delete`
  (`_purge_show`) and `on_user_delete` (`delete_user`). Hooks take the
  project row locks FIRST, in id order (`_lock_projects`) — the order every
  module write uses; the other order deadlocked a merge against a task save.
  Linking needs `can_access_show`; "New show" goes through the
  injected `create_show` (app.py `_pm_create_show`, the same inserts
  `new_show` makes, gated by `_pm_can_create_show`). The result is an
  ORDINARY show, visible to everyone, and nothing on it (audit, syslog,
  fields) names the project. `on_show_merge()` follows a show merge. Show
  costs on the Budget tab come from `_pm_show_figures` (the app's own
  billing engines, each block only if the VIEWER has that report permission).
- **Files** follow "File redundancy" above: bytes on `pm_file_versions`
  (file_store kind `project_files`), reads only via `file_store.read_bytes`,
  delete = archive (gzip, keep S3), bytes destroyed only by the owner's purge
  of an archived file, S3 deletes after commit. Upload is three steps (short
  transaction → S3 with nothing open → conditional UPDATE); no transaction
  or project lock is ever held across S3, LibreOffice or a parser. A cached
  office→PDF preview is a version row with `preview_of` set (negative
  version): every list / count / download query says `preview_of IS NULL`.
  Uploaded content is never served as active content (downloads are
  attachments; inline only for the sniffed safe types). Saving an
  attachment out of a stored e-mail runs `email_attachment_isolated()` (same
  child, `--extract` with an `attachment` job) — never parse an uploaded
  e-mail in the web process. Office previews (`_office_preview`): per
  worker at most `_PREVIEW_SLOTS`, one run per version at a time (others get
  503 "being prepared"; projects_docs.js retries), failures remembered for
  `_PREVIEW_FAIL_TTL`. Text extraction runs
  `project_docs.extract_isolated()`: a child process (`python project_docs.py
  --extract`, `child_env()`, RLIMIT_CPU 60 s / RLIMIT_AS 1.5 GB, 120 s wall)
  — the readers bound their OUTPUT but not one pathological page (a 2 KB PDF
  of nested form XObjects ran for minutes in-process). A stopped child =
  status 'error' + syslog PM_EXTRACT_FAILED. Office previews go through
  app.py `_libreoffice_convert_to_pdf`, whose profile (`_LO_HARDENED_XCU`)
  blocks external / file:// references and macros — without it an uploaded
  .odt made the server fetch internal URLs and embed a local image.
  note.pdf refuses (413) a note with more than `_NOTE_PDF_MAX_TAGS` tags
  (WeasyPrint time grows super-linearly; Word export has no such cost) and
  inserts `<wbr>` every 60 characters of an unbroken run (`_LONG_RUN`,
  entities counted whole) — one 100k-character word took ~40 s.
- **Notes** are sanitized HTML: `project_docs.sanitize_note_html()` REBUILDS
  from an allow-list (never strips) on every write and again when served or
  rendered; the client's paste cleaner is a convenience, the server is the
  authority. A save is atomic on the note's own `rev` (409 returns the
  current text); note-body saves do NOT bump the project rev (typing must
  not make everyone refetch). projects_docs.js lifts blocks out of
  paragraphs (`liftBlocks`) after every command — Chrome nests `<ul>` in `<p>`.
- **Notifications** go through `core.notify` → the injected `notify_users`
  (`kind='project'`, coalesced per key, actor never notified). `notify()`
  locks the recipients' pm_members / pm_access rows FOR SHARE, so a revoke /
  removal waits and its scrub sees the new row. Withdrawn when no longer
  true: `_withdraw_task` (reassigned → the old assignee's assign / due /
  overdue; done → due / overdue; deleted → everything, incl. mentions in its
  comments), `_withdraw_budget` (after an owner, role or budget-visibility
  change), `_scrub` (removed member, revoked access, deleted project or user).
  "Assigned to you" is ONE notice per assignee per project (key
  `pm:<pid>:a:<uid>`, title = the task or "N tasks"): the tasks it counts are
  `pm_task_alerts` rows of kind 'assign' (ref = assignee id, created_at on the
  DB clock, compared with the notice's read_at — same clock); every write
  that takes a task out of that set recounts via `_assign_notice` (a recount
  never creates or re-raises a notice). The body names the actor
  ('<Project> · by <name>').
- **Budget variance** = estimate − forecast, forecast = max(committed,
  actual) per line; '—' unless the line / category has an estimate AND a
  committed or actual. projects_docs.js `variance()` and the PDF builder in
  projects_docs_module.py must use the same rule (they disagreed once). The hourly job
  `pm_hourly` (`run_hourly()`; app.py wrapper is leader-gated and skips on
  DatabaseUnavailable) sends due / overdue alerts — each CLAIMED in
  `pm_task_alerts` with `INSERT … ON CONFLICT DO NOTHING RETURNING` — and
  retries stuck text extractions. E-mail digests ride on `run_inbox_emails`
  (`pending_email_items`, pref `email_tasks`).
- **Front end** (`window.PM`, contract in the header of
  `projects_assets/projects.js`): tabs register with `PM.registerTab`;
  every dialog / drawer is `PM.dialog`; DOM is built with
  createElement / textContent ONLY (the single HTML sink is a note's
  server-sanitized body); no project text in a URL or in localStorage (ids
  and hashes only); on a `state` event never rebuild what the user is
  editing, and nothing redraws under an open dialog. View-only, read-only
  and archived = no write controls AND no-op handlers (`PM.can`). The
  Timeline drags only for editors with a fine pointer; phones tap to open.
  Don't put a `ToolsMenu` inside the project page header (its
  backdrop-filter breaks the fixed panel) and don't use `position:absolute`
  without a positioned ancestor inside a sideways scroll box (it widened
  the phone layout).
- **Every GET that generates a file** (`…/summary.pdf`, `…/note.pdf`,
  `…/download/docx`, `…/download`, `…/preview.pdf`) ends in a shape the
  GENERIC hover-prefetch exclusions already cover (`*.pdf`, `*/download`,
  `*/download/*` in base.html and app.js — never add a module-specific entry
  there, it would name the module on every page) and its link carries
  `class="no-prefetch"`. A new file route must keep one of those shapes.
  Every `write_pdf` passes `font_config`; soffice runs with
  `app_config.child_env()` (via the injected `office_to_pdf`).
- New dependency `extract-msg` (reading Outlook `.msg`); without it a .msg
  uploads and downloads but has no preview.
- Verifying: the module's test suites are not in the repo; at minimum
  re-check after any change that (a) a user without access gets
  byte-identical 404s (an admin now gets support access, above) and no mention on any page, the
  Audit Log, Performance, DB Snapshots or the updater, (b) a non-member gets
  404 on every route of someone else's project, (c) fresh install == upgrade.

- **Project crew (3.66.0)** — labor requested from a project, scheduled in
  Overhead & Project Crew. ONE bucket per project
  (`overhead_projects.pm_project_id`, partial unique; never adopted by
  name), optional task link on a sub-group (`overhead_labor_groups.pm_task_id`).
  Members edit only unscheduled lines (409 otherwise); crew $ only for
  budget_visibility AND labor-report rights. Lock order = project row first:
  every overhead write (lines, groups, days, project PUT/DELETE, template
  PUT/generate, audit_undo) calls `_oh_crew_lock` before writing; a route
  that moves lines between groups must lock both buckets. The `.pm-proj-tag`
  badge shows on Overhead, Labor Scheduler, Labor Overview and the Home
  timeline — a link only for members. Project delete unlinks the bucket and
  keeps its shifts. Full rules: the projects_module.py docstring.
- **Assignees, teams, accepted overlaps (3.67.0)** — `pm_task_assignees` is THE list of a task's people (bundle `assignee_ids`; `pm_tasks.assignee_id` = the first, kept in step by `_set_assignees` for older readers — never read it for who to notify). Every reader that meant "the assignee" (assign notice, due/overdue job, conflict/shift notices, My Work, own-status rule, summary PDF) uses the list. `pm_teams` / `pm_team_members` are a SHORTCUT: assigning a team copies its members onto the task; editing a team never touches tasks; removing a member deletes their team rows. `pm_task_deps.overlap_days` + `overlap_note` = an ACCEPTED overlap on one edge: conflict iff begin < finish + gap − overlap_days (`_edges` / `_conflicts` / `_overlaps_ok`, and `_shift_plan` uses the same allowance) — a note is required; it never moves dates; overlap beyond it is a conflict again. Discussion feed `?activity=0` = comments only (the tab's default view); bundle `comment_count` is its badge. Group colour UI = `PM.editGroupColor` / `PM.groupColor` (projects.js, shared with the Timeline); the Timeline's "Bars: group colour" is a per-browser view option.
- **Crew requests (3.68.0)** — `POST …/crew` takes `quantity` (1–50), `requested_names` (one line each; count rises to cover them, case-insensitive dedupe) and `through_date` (≤ `_CREW_DAYS_MAX` 31 days); `…/crew/preset` applies a `labor_presets` row set (adds only); `…/crew/copy-day` copies a day's lines as NEW unscheduled requests (never the scheduled tech). Every batch goes through `crew_batch` (≤ `_CREW_BATCH_MAX` 100, all-or-nothing, `LIMITS['crew_lines']`). Technician picker = dep `crew_techs(db, pid)` (app.py `_pm_crew_techs`: active techs + archived only when a line of THIS bucket names them; names + qualifications, never rates) — editors only, like `crew_presets`. Crew times include `break2_*` (`_PM_CREW_TIME_KEYS`); a day with any second lunch renders `.has-l2` (7 slots).
- **Meetings (3.75.0)** — `projects_meetings_module.py` (registers through `core` after the docs module; read its docstring) + `projects_assets/projects_meetings.{js,css}` (Meetings tab). Tables `pm_meeting_series`, `pm_meetings`, `pm_meeting_attendees`, `pm_meeting_agenda` (all in `snapshot_module.UNLISTED_TABLES`); `pm_notes.meeting_id` (partial unique: one note per meeting) and `pm_tasks.meeting_id` (= an ACTION ITEM). Meetings are NOT tasks: never read by dependencies, conflicts, shift plans, alerts or task counts. Need levels: structure / agenda order / held / delete = 'edit'; meeting NOTES + agenda item notes = **'contribute'** (any member incl. viewers and support; not read-only, not archived; `me.can_note` / `PM.can.note`) — the note routes pick the level from `meeting_id`; a meeting note can't be deleted from Notes (409). Deleting a meeting turns its note into an ordinary note and keeps its action-item tasks (meeting_id NULL). Series are materialized (≤ 104; weekly / biweekly / monthly Nth weekday, a missing 5th weekday skips the month); a scope 'one' edit or a date change detaches an occurrence, a status change never does; 'following' touches only later, non-detached, non-held, non-cancelled occurrences with no note content, copies both times together, and copies only current members / live contacts. Agenda PUT carries `base` (ids in order) → 409 on drift; agenda notes `{notes, base}` → 409 `current`. 'Held' snapshots each task item. Call-from-groups: `…/meetings/from-groups[/preview]` (preview == create; attendees = assignees ∩ members). `data-task` (digits) on note blocks marks a line made into a task — allowed by BOTH `_NoteSanitizer` and projects_docs.js `cleanInto`/`scrubLive` (keep the pair matched). The editor is the component `PM.noteEditor` (projects_docs.js; Notes tab and meetings both use it; a live-instance registry replaces global listeners). My Work lists scheduled meetings the user attends in the next 14 days. No calendar invites / e-mail (the owner's call). Notify codes `meeting` / `meeting_ai`.
- **Meeting AI action items (3.75.0, optional)** — ai_module kind `pm_action_items` (only while Settings → AI is on; every route 404s otherwise): payload ids only, the executor reads the note via `meeting_ai_input` (session-free) with the connection closed before the model call, members sent as tokens P1..Pn, validator whitelists owners to those tokens, result stored on `pm_meetings.ai_items_json` by `meeting_ai_store` (project row lock first, conditional on `ai_job_id`); `_tx_add` skips this kind (NO transcript), `_job_view` 404s it, `ROW_FILTERS` hides its ai_jobs rows from snapshots. Suggestions never create tasks: a person accepts each through the normal Make-task dialog.
- **Budget limits (3.76.0)** — `pm_projects.budget_total` + `pm_budget_categories` (budget per category, UNIQUE (project_id, lower(name)); lines keep free-text `category`, matched trimmed / space-folded / case-insensitive by `_cat_key`; renaming a category renames its lines with a pm_budget_history row each; deleting drops only the budget) + `pm_budget_limit_history` (the ONLY place limit amounts are kept). Routes `…/budget/total`, `…/budget/categories[/<cid>|/order]`, `…/budget/limits/history` (read 'budget', write 'budget_edit'); every amount write carries `base` → 409 `{current}`. Activity entity `budget_limit` (in `BUDGET_ENTITIES`, never an amount). Payload `totals.remaining` = overall budget − forecast (null without a total); the old "remaining to pay" is `totals.remaining_to_pay`. Forecast = `_line_forecast` (max(committed, actual)); "over" = `_limit_over` with `_limit_by_estimate` (estimate rule only while NO line of the set has committed / actual, 0 counts) — the tab's bar/badge and the PDF read the server's `over` / `by_estimate`, never their own rule. A limit is never billed (invoice unchanged).
- **Line worksheets (3.76.0)** — `pm_budget_worksheet_rows` (label, qty, units, unit_label, rate, note, position_id plain int) + `pm_budget_lines.estimate_from_worksheet`. Amount = qty × units × rate (blank qty / units = 1, blank rate = no amount), total rounded to cents; rates are money (≤ 2 decimals, the JS refuses more). `PUT …/budget/lines/<lid>/worksheet` carries a content TOKEN of rows + flag + estimate (not just ids) → 409 `{current}`; with the flag on the server sets the estimate (pm_budget_history note "From worksheet") and the line PUT 409s an estimate change. Position rates (dep `position_rates` = app.py `_pm_position_rates`: override_rate else `_estimate_hourly_rate`) only for budget visibility AND `can_report_labor`; copied into the row. ≤ `LIMITS['worksheet_rows']` (100).
- **Teams info (3.76.0)** — `pm_meetings.online_info` / `pm_meeting_series.online_info` (plain text ≤ 5000, the pasted Outlook block; copied like location). `parse_online_info()` (pure, `_selftest()`): Safe Links unwrapped, join_url only for https Teams hosts (exact / dot-suffix allow-list, no userinfo), meeting id / passcode / `+`-prefixed dial lines → `tel:` / conference id. Links are drawn ONLY from the parsed join_url. Never put online_info in search, activity, notifications, the summary PDF or AI input. Bundle rows `has_online` / `join_url`; My Work `join_url`.
- **Deliverable tasks + file compare (3.78.0)** — `pm_tasks.requires_file` + `pm_files.task_id` (ON DELETE SET NULL). Done is refused (409 `_NEEDS_FILE`) while `_task_file_count` (live, non-budget files with a version on the task — the same rule as bundle `file_count`) is 0; checked in task create + update only (the only status writers). Uploads go through `_upload_ctx` (projects_docs_module): editors as before, PLUS the task's ASSIGNEES (viewers too; not read-only, not archived) may upload a file to THAT task or a new version of a file already on it — the one sanctioned widening; the drawer mirrors it with `canAddVersion`. A task's file is never budget-only (refused both ways). `GET …/files/<fid>/compare?a=&b=` diffs the two versions' EXTRACTED text (`_text_diff`: paragraphs via difflib, word diff on rewritten paragraphs, capped `_CMP_*`, unchanged runs folded) — read-only, `{available: false, reason}` until both are extracted; formatting is never compared (the dialog says so). Front end: `PM.taskFilesPanel` / `PM.openFile` (projects_docs.js), used by the task dialog.
- **Admin owner change (3.78.0)** — `POST /api/projects/admin/projects/<pid>/owner` (`pm_admin_set_owner`, any admin, works with the module off / archived, refused for read-only admins): new owner = anyone passing `_access_sql` + usable + not read-only, inserted as owner if not a member; the old owner row → editor FIRST (one-owner index). Activity names the admin; syslog `PM_OWNER_ADMIN_SET`; no audit row. Support access itself still never gets `can_manage`.
- **Markers by drag (3.78.0)** — on the Timeline Markers row a mouse/pen drag across empty dates (`startMarkerDrag`, `mkDrag` counts in `busyNow`) opens New marker with date + end_date; a click still adds one day; a press on a chip never starts it.
- **Markers (3.53.0)** `pm_markers` (date + optional inclusive end, label, colour, notes; hard delete, activity line kept): bundle key `markers`, routes `pm_marker_*`, Timeline Markers row + line/band, Overview card, search, summary PDF. Markers are NOT tasks: never read by dependencies, conflicts, shift plans, My Work, alerts or counts — keep it so.
- **Linking shows (3.53.0)**: `POST …/shows` takes `{show_ids: [...]}` (≤ `LIMITS['link_shows']`, all-or-nothing validation, already-linked skipped; `{show_id}` / `{new}` still work).
- **Invoice / Quote (3.53.0)** on the Budget tab (`_invoice` in projects_docs_module.py, budget-visibility gated like every budget route): basis estimate / forecast / actual, scope all / tasks / range (task span overlaps the range), show costs only via the injected `_pm_show_figures` (never fork billing; cancelled + test shows never billed). The query string carries only ids / dates / enums; bill-to, number and notes come ONLY from a POST form body and are never stored or logged.

## Tentative shows, show tasks, follower schedules (3.79.0) — keep every gate
- **Tentative show** = a real `shows` row with `is_tentative = 1`, an owner
  (`tentative_owner_id`) and, when made in a project,
  `tentative_project_id`. Visible ONLY to the owner, admins (role admin, not
  a document viewer) and that project's members
  (`_tentative_visible` → `projects_module.can_see_project`). `can_access_show`
  applies it, and `_tentative_guard` (before_request) 404s ANY route with a
  `show_id` view arg for anyone else — keep both.
- **Everywhere else it doesn't exist:** every query that lists / counts /
  schedules / books / mails across shows carries `_SHOW_REAL_SQL` /
  `_real_show_sql(alias)` / `COALESCE(x.is_tentative, 0) = 0` — wherever a
  query excludes `is_test` / `is_cancelled` for reporting, demand, the
  timeline or jobs, it must exclude `is_tentative` too (same list, plus the
  board, My Shows PM matching, Archived, calendar, public pages, `/api/shows`,
  Labor Scheduler / Overview / no-labor, approvals + pending count, unit
  clash checks, find_module `_sources_sql` (per-branch NOT EXISTS) +
  `_show_rows`, chat show picker / thread tag, guest matching + assign,
  Spot `plan`, ai_module `weekly_shows`). A NEW cross-show query needs it.
  Deliberately NOT filtered: Prism's duplicate guard (a draft blocks a
  doubled import) and admin-only tools (audit log, Who's Online, File
  Manager, DB snapshots, AI history).
- No side effects while tentative: `_reset_asset_approval` /
  `_notify_asset_change` skip it, `_send_pdf_email` / `email_pdf` refuse,
  `_stage_field_alerts` + `run_field_change_alerts` skip, mentions only
  notify people who can see it, no arts-group auto-create, approve → 409,
  piano request → 409, clone / merge refuse it. Gear add / edit skip the
  COUNT checks on a draft (`skip_counts` / `draft`) — never the pinned-unit
  clash against real shows.
- **Confirm** = `_confirm_tentative_show` (routes `/shows/<id>/tentative/confirm`
  for owner / admin, `pm_show_confirm` for project editors via dep
  `confirm_show`): `projects_module.on_show_confirmed` FIRST (project row
  locks before the show), clear flag + owner + project, then
  `_show_gear_shortages` (clash → 409; shortage → 409 `needs_override` unless
  override by admin / content admin / asset manager), audit SHOW_CREATE
  ("confirmed tentative show"; creation logged SHOW_CREATE_TENTATIVE), then
  `_reset_asset_approval(…, 'show_confirmed')`. After the COMMIT both
  routes call `_confirm_postcheck` (dep `confirm_recheck`): a clash, or a
  shortage the confirmer did not override, puts the show back to tentative
  (same owner / project; audit SHOW_CONFIRM_ROLLBACK) and 409s — the asset
  post-commit rule. Owner reassignment:
  `/shows/<id>/tentative/owner` (admin, not read-only; Settings → Shows
  Tentative list). Deleting the owner nulls `tentative_owner_id`; deleting
  a project nulls `tentative_project_id`; unlinking a draft from its project
  nulls it too (owner-only again). A draft is linkable only to its own
  project, or (no project yet) by its owner, which adopts it.
- **Show tasks:** `pm_tasks.kind` task | schedule | advance (`TASK_KINDS`).
  The task dialog embeds `/shows/<id>?tab=schedule|advance&embed=1`
  (`embed` → `html.embed-view` + `<base target="_top">`; CSS hides the
  chrome in style.css / mobile.css) — THE show page, never a copy. The
  parent calls the frame's `window.embedFlush()` (app.js) before closing so a
  debounced save isn't dropped. Phones get a full-screen link instead.
  Progress = dep `show_progress` (`_pm_show_progress`, counts only) on
  bundle `shows[].progress`. Routes: `pm_task_set_show` (PUT; linked shows
  only), `pm_show_link {new, task_id}`, `pm_task_to_show {tentative}`.
- **Followers:** `shows.schedule_follows_show_id` + `schedule_follow_offset`
  (days). `_copy_schedule_to_follower` rewrites the follower's non-piano
  rows (dates shifted, legacy perf rows take the performance date) and its
  schedule_meta (dark_day keys shifted), then piano sync. It runs after
  every primary save, history restore and merge (`_sync_schedule_followers`)
  — any NEW schedule write path must call it. A follower's own schedule save
  / restore is a 409 (`_follow_refusal`); its page renders the tab view-only
  (`restricted` widened for that tab only; app.js `_schedRO()` /
  `window.SCHED_FOLLOWS`). No chains (`_set_schedule_follow`). Lock order:
  primary, then follower (as a save + sync takes them). A tentative
  primary may only be followed by a tentative show of the SAME project (a
  copy would publish the draft). Every copy also snapshots the follower's
  history. A merge re-points the duplicate's followers to the keeper
  (detaches them when the keeper itself follows). Detach =
  `/shows/<id>/schedule-follow/detach` or `pm_task_follower_detach`.
  Schedule only — advance does not follow (not asked for yet).
- Colour: `--tentative` (#A78BFA dark / #7C3AED light): orange = show, teal
  = event, slate = past, purple = draft. `.show-card-tentative` has a dashed
  edge.

## Guest Comments browse & delete (guest_comments_module.py, 3.69.0)
- Settings → Guest Comments → Browse & delete: `_browse_where()` is THE filter (show / how = auto | ai | manual | on_show | unmatched / technical / hidden / import_id incl. `none` = left over / dates / q) for the list (`/browse`), and `/delete-matching` (which deletes only when the same filters still give the SAME set: `expected` count AND `sig` = md5 of the sorted ids, `_SET_SIG` / hashlib — else 409; the page sends the filters behind the list on screen, `B.f`, never the live controls). `/delete` = ids (≤ MAX_IDS); `/reset` = every comment + import history (typed DELETE), venue map kept; import delete takes `{everything: true}` to drop hand-set / hidden ones too. All admin, `_readonly_refusal()` on writes. Delete is permanent (Hide is the soft way). Audit/syslog: counts + filter NAMES only — never comment text or search words. The show page's Manage link (`?show=<id>`) is applied once, on first load.

- **Kept / discarded CSV (3.73.0)** `/settings/guest-comments/export` (admin GET, a `*/export` path — prefetch-excluded; the page FETCHES it so errors show as text): KEPT = stored comments (Browse filters apply), DISCARDED = `guest_comment_discards` rows that carry a copy (comment_text etc., written by `discard_non_technical` and the AI-off import discard — older key-only rows are skipped; never read by any show / report / AI path). `ai=last_run` = newest guest_review job (this test_mode) whose created_at..finished_at window holds an ai_at on either side (created_at, not started_at: a re-queue rewrites started_at); `reviewed`; none. `result=kept|discarded`. Show / how / hidden / import filters drop the discard side; dates + q apply to both. `_csv_cell` formula guard, BOM, ≤ `MAX_EXPORT`. Audit GUEST_COMMENT_EXPORT = counts + filter names only. Start over clears the discard copies.

- **Page layout (3.72.0):** templates/guest_comments.html = summary tiles + five tabs (`.gc-tab` / `.gc-pane`, `gcTab(name)`, localStorage `gc.tab`; `?show=` opens `all`): import / needs / ai / all / setup. Keep every element id the script binds (`gc-b-*`, `gc-ai-*`, …); a removed control must leave the listener lists too (a stray `gc-b-tech` killed Browse in 3.71.0).
- **Non-technical is DISCARDED (3.71.0, the owner's call):** `discard_non_technical(db, ai_on)` DELETEs every `ai_technical = 0` row (manual / hidden too — `review_batch` reads hidden rows as well, 3.72.0); with `ai_on` False (`_ai_will_review()`: module AND Settings → AI on) every unread keyword-non-technical row too, and `_prepare` drops them at import. `guest_comment_discards` (response_id, field_key — never text) makes imports skip them; Start over clears it. Runs after each AI classification batch and in Match again. Until then a keyword-non-technical row waits for the AI OUT OF SIGHT: every reader / admin list / count filters `_TECH_SQL` (`technical_only` params are ignored; Reports has no "all" scope). Never show or report a non-technical comment.
- **Every comment is read (3.74.0):** `_exec_guest_review` re-asks a comment the model's answer left out (`asks`, singly after 2 misses, given up at `_GUEST_ASK_MAX`); `guest_review_sweep()` (from `worker_tick`, per-process every `_GUEST_SWEEP_EVERY_S`, never TEST_MODE) queues a review via `enqueue_guest_review` when `unread_exists()` and none is live / none created within `_GUEST_SWEEP_GAP` (`_GUEST_SWEEP_IDLE_GAP` after an automatic run that read nothing). The classifier's stamp is `GUEST_PROMPT_VERSION`, NOT `PROMPT_VERSION` — bump it only when the guest prompts change (an older stamp re-reads every comment).
- **Weekly sources + sound (3.74.0):** per-show highlights / issues and week highlights / issues / patterns / recommendations carry `source` pm | guest (| both on the week), bounded by `_source()` against what the prompt held (digest `has_pm` / `has_guest`, `_dg_has` reads older digests). Per-show highlights are objects now. Facts add `peak_leq_unit`, `peak_max`, `peak_max_unit` (PDF only, never the model). Readers treat all of them as optional (older stored results lack them).
- **Technical only (3.70.0):** only a comment that passes `_TECH_SQL` is ever placed on a show by the importer (`_prepare`), `_rematch`, `match_queue` / `apply_matches`. `refile()` (unfile non-technical auto/AI rows + re-match technical ones) runs after the AI review's classification phase, in `clear_ai` and in Match again; `manual` rows are never touched. Ollama calls send `think: false` (a thinking model spent `num_predict` on reasoning → `too_large`); the AI node's `clean_chat` passes a bool `think` (node VERSION 3).

## Clone show (Settings → Shows, 3.53.0)
`clone_show` (`POST /settings/shows/<id>/clone`, admin and not read-only) + `clone-info` (GET, read-only). The header comment above them is THE copy / shift / skip decision for every table with a show_id — a new show child table must be added there. Dates move by one offset (new start − source's earliest date) except days that hold a moved performance; show_date/time re-derived with `_sync_show_primary_date`. Gear re-priced via `_price_asset_line` (hand-priced lines kept), units unpinned, `_reset_asset_approval`; over-booking is a 409 unless `override_availability` (audit `availability_override=1`); `_clone_shortages()` runs before the commit AND again after it (3.56.2, the post-commit rule: a short found then purges the clone, audit SHOW_CLONE_ROLLBACK, same 409 `needs_override`). Folded days keep the first dark_day / Day PM row (`ON CONFLICT DO NOTHING`, `seen_days`). Never copies comments, files, history, settlement, piano tunings, Prism links or project links.

## Reports (3.12.0)
- `/reports` (`reports_page`, `templates/reports.html`) is its own nav
  section (nav key `reports`, audience `reports` = `_can_view_reports()`).
  The old `/reports/assets` redirects to `?tab=rentals`; its data endpoint
  `/api/reports/assets` is the Rental Lines tab.
- Every tab shares `_report_shows()` (effective date = show date → load-in →
  first performance; venue; company via `_company_key`; `is_test` excluded).
  **Date range = overlap (3.90.0):** a show is in when any day of its run
  (load-in / load-out / show date / performances, first to last) is in
  From–To — the weekly summary's `weekly_shows` rule; keep the two in step.
  Figures stay whole-show; shows with `extends` (run outside the range) are
  listed by `/api/reports/range-note` above every tab except guest / weekly
  (`_RPT_NO_RANGE_NOTE`), and in report PDFs (`range_note`). The weekly PDF
  marks them (`runs_past`, facts `span`; `_fill_spans` reads it for older
  stored runs).
  **Weekly PDF money = the week's share first (3.91.0):** facts `*_wk`
  from `_report_rental_totals_period` / `_report_labor_cost_period`
  (partial-invoice rules; `_report_period` puts undated charges only in the
  period holding the show's first day — back-to-back weeks sum to the full
  run); whole-run figures print small as "Full run(s)". Runs without `*_wk`
  facts render the old whole-run layout (`has_wk`).
  Each `/api/reports/*` endpoint gates itself: assets/arts-groups/rentals →
  `_can_report_assets`, labor → `_can_report_labor`, piano →
  `_can_report_piano`. Add a tab = add an endpoint with its own gate.
- Labor $ only from `_calc_post_show_labor_cost` for SETTLED shows; hours via
  `_calc_hours`. Never fork billing math into a report. Asset lines exclude
  `is_hidden` (matches invoices); piano $ = the piano-linked external lines.
- Client tables escape every value; CSV prefixes formula-leading cells.
- **Drill filters (3.14.0)** `show / has_type / has_category / position /
  tech` (`_report_drill()`) narrow the show set inside `_report_shows()` via
  `_report_drill_show_ids()` (has_type includes child types of a group and
  system/package components), so every tab honours them; Rental Lines adds
  `s.id = ANY(...)` when any is set. Labor Lines / Break Exceptions also
  apply position + tech per LINE (`_report_line_filter`).
- **Item History (3.18.0)** `/api/reports/item-shows?type_id=&unit_id=`
  (assets gate, `items` in `_RPT_PDF`): direct lines of the type (+ child
  types of a group) and, without a unit, system/package component lines
  (no $ — priced on the system line); filtered by `_report_shows()`.
- Break Exceptions compare `post_show_labor.sched_break*` (snapshot at
  Settle Now) with the actual `break*`; Estimate vs Settlement calls both
  billing engines (`_calc_labor_cost_for_show` vs
  `_calc_post_show_labor_cost`) — never re-derive either.
- **Several items / units (3.47.0):** `item-shows` takes `type_ids` /
  `unit_ids` (comma lists via `_report_id_list`; the old single `type_id` /
  `unit_id` still work) and returns `by_unit` (idle units included, pool
  bookings on a "(no unit picked)" row), `by_item`, `unit_choices`.
  `asset-types` takes `types` + `types_mode=exclude`. reports.js's
  `rptMulti()` is THE multi-select picker (textContent only; applies on
  close).
- **Sound Levels (3.47.0)** `/api/reports/sound` (any Reports user; 404
  while module `spot` is off; `sound` in `_RPT_PDF`): rows come ONLY from
  `spot_module.captures_for_report()` (read-only). `group` = sensor / venue /
  company / show / month / weekday / hour / `field:<advance key>`; Leq
  averages are ENERGY averages (`_db_energy_avg`) and units are never mixed
  (the group key includes the unit) — keep both.
- Every `table()` with > 8 rows gets a "Find in table" box (`rptFind`); the
  CSV exports the rows shown.
- **Saved reports (3.48.0):** `saved_reports` (app schema, per user, ≤ 100)
  holds `view_json` = {tab, preset, params, show_text}, always passed
  through `_saved_report_clean_view` (tab whitelist `_SAVED_RPT_TABS`, param
  whitelist `_SAVED_RPT_PARAMS`, short strings) on the way in AND out. A
  view is filter DATA only — nothing ever stores or replays report results.
  A new tab filter = add its param to `_SAVED_RPT_PARAMS`, to reports.js
  `tabExtras()` (the ONE builder of a tab's extra params, shared with the
  PDF) and to `applyView()`. A named date preset is stored as the preset
  and resolved when opened (`_saved_report_preset_dates` mirrors
  reports.html `preset()` — keep the two in step). `applyView()` must SAY
  which saved filter no longer exists (a select set to a missing option
  silently widens the report). Single-id params must be digits and id
  lists keep WHOLE ids (never cut text at a length); the page never builds
  a RegExp or a selector from a stored value. Rental Lines / Break
  Exceptions keep their filters in `_rent` / `_brk`: their controls sit
  inside `#rpt-body`, which `rptLoad` wipes BEFORE the loader runs, so a
  loader must never read its own controls.
  - **Send** copies the row into each recipient's list (`sent_by`,
    `sent_by_name`) + `create_notification(kind='report_shared')` with a
    link built server-side from the int id. Recipients =
    `_saved_report_recipient_sql()` (mirrors `_can_view_reports()`;
    321Theater flags only). An identical re-send reuses the copy, the
    notification coalesces per sender, and received copies have their own
    limits — they never use up the recipient's own 100.
  - **Dashboard widget** `{type:'saved_report', saved_report_id}`
    (dashboard_view.html `loadSavedReportWidget`): `…/saved/<id>/widget`
    (owner, or a signed-in non-viewer when the owner put it on a PUBLIC
    dashboard; one 404 for "gone" and "not yours") returns today's query;
    `/api/reports/render` → `_rpt_assemble(key, row_cap)` — shared with
    `/reports/pdf` — calls the tab's own view function, so the gates run
    for whoever is LOOKING. Never add either endpoint to
    `_PUBLIC_DASH_DATA_ENDPOINTS` / `_VIEWER_ALLOWED_ENDPOINTS`, and never
    compute a widget with the owner's permissions: report data is not
    public. The widget makes no request at all when `ANON`.
    `dashboard_edit` keeps a stored saved-report widget the saving page
    never knew of (`base_saved`), so a dashboard tab opened before the pin
    can't wipe it.
- **By Venue (3.107.0)** `/api/reports/by-venue?detail=brief` (any Reports user,
  `venues` in `_RPT_PDF`): `_venue_ov_details()` is the ONE reader of a show's PM /
  crew / gear / notes / comments, shared with the dashboard's Shows by Venue
  widget. No readiness here (admin-only beta). The PDF prints one table per
  venue (`_rpt_assemble(split=True)`, `_RPT_SPLIT`); widgets keep one table.
- **Weekly e-mail of a saved report (3.107.0, `report_emails.py`, sandboxed: ONE
  `register`)**: owner only, `saved_report_emails` + `saved_report_email_log`
  (both RESTORE_BLOCKED; one claimed row per report / date / person). The
  report runs with the RECIPIENT's access (`_report_email_render`: own request
  context + `_populate_session_from_user`), never the owner's; people share a
  render only when `_report_email_access_key` matches: a new flag that a
  report view reads must join that key. The owner must still be able to open it.
  'sending' / 'stopped' are never retried. A new preset goes in
  `_SAVED_RPT_PRESETS`, `_saved_report_preset_dates`, reports.js `preset()` +
  `PRESET_LABEL` and a button.
- **Advance Fields (3.20.0)** `/api/reports/advance-field?field=&answer=&q=&include=`
  (any Reports user, `advance` in `_RPT_PDF`): one form field's value per
  `_report_shows()` show. `_report_adv_values()` is the one decoder of
  stored values (multi-select JSON list, checkbox 'true', yes/no '-' =
  unanswered); `_RPT_ADV_SKIP_TYPES` (notes/piano/pdf_form/file_upload) are
  never offered.
- **PDFs:** `GET /reports/pdf?report=<key>&<filters>` calls the tab's own
  JSON view function (`app.view_functions[...]`, same request args, so its
  gate applies) and renders `templates/pdf/report_pdf.html` from the
  declarative `_RPT_PDF` spec (cards + tables, `_rpt_fmt`). A new tab = a
  new `_RPT_PDF` entry (+ `PDF_KEY` in reports.js). Rows capped at
  `_RPT_PDF_ROW_CAP`; passes `font_config=_wp_font_config()`. `/reports/pdf`
  is covered by the `*/pdf` hover-prefetch exclusions.
- **Post-Show Notes (3.105.0)** `/api/reports/post-show-notes?note=&note_q=&note_shows=`
  (any Reports user, `postnotes` in `_RPT_PDF`): one row per note, note boxes =
  `find_module._POSTNOTE_LABELS` only (never the internal keys). Its params have
  their own names because Advance Fields owns `q` / `include` in the URL.
  `_RPT_PDF` fmt `n` = long text that keeps its line breaks.
- **Missing Info (3.89.0)** `/api/reports/missing-info?missing=&when=&undated=`
  (any Reports user, `missing` in `_RPT_PDF`): `_report_missing_info()` is the
  one rule set (date / time / length / schedule / pm, per performance; length
  = a schedule row that day starting at the show time WITH an end — Spot's
  `plan()` rule). `_report_shows(keep_undated=True)` keeps dateless shows
  inside a From / To range; `undated=0` drops them.
- TEST_MODE: `html.test-mode` + `.test-mode-frame` (base.html, style.css;
  label hidden on mobile). Keep it `pointer-events: none`.

## Archived shows page + nav badges + glass layer (3.13.0)
- The Shows board (`_render_show_board`, at `/shows` since 3.35.0) no longer renders archived cards — only
  `archived_count` for the **Archived** button; `/shows/archived`
  (`archived_shows_page`, `archived_shows.html`) is the archive with its own
  client-side search/date/venue filters and Restore/Delete forms.
- Nav badges are NAMED: catalog `'badge': 'approvals' | 'piano'` → base.html
  renders `#nav-<name>-badge` and a poller per name
  (`/api/asset-approvals/pending-count`, `/api/piano-tunings/pending-count`).
  Keep each count endpoint one cheap aggregate (polled every 60 s per tab).
- The "Light glass refresh" block near the END of style.css (+ one m-header
  rule in mobile.css) holds the `--hl` / `--lift` tokens; the 3.14.0
  "WebRetriever2 colour layer" was REPLACED in 3.15.0 by the UI refresh
  block below (the guide allows one texture only).

## UI refresh (3.15.0) — the change guide's rules
- All of it lives in the "UI refresh (3.15.0)" block at the END of style.css
  (+ a short block at the end of mobile.css). Content tokens there: `--bg`
  #17181b / `--bg-card` / `--ink` / `--text` / `--text-dim` / `--orange-text`
  / `--glass` / `--grain-img`, with light values on `html[data-theme="light"]`.
- **Never change the sidebar blue** (the `.sidebar` gradient) — same in both
  themes. `.sidebar` re-declares the text/line tokens for itself, so nothing
  in it may read the content colours; light mode only changes the content.
- **One texture only:** the grain (an SVG feTurbulence data-URI on `body`,
  covered by the sidebar). No aurora, glows or gradients on surfaces.
- Orange = action (New Show, active nav bar, active tab, time icons). Orange
  as TEXT in light mode is `--orange-text` (#B85A12, 4.5:1), never the fill.
- Nav tiles are CSS-only: the link's own `<svg>` is the tile, `::after` the
  chevron, `.active::before` the orange bar (not on sub rows), `.sub::before`
  the tree connector. Keep `aria-current="page"` beside every `active` class.
- **Fonts are bundled** in `static/fonts/` (Poppins 400 + 600, JetBrains Mono
  variable; Latin + Latin-Ext woff2, OFL files alongside). Never add a Google
  Fonts / CDN link back. No Poppins 500/700 file ships — the browser maps them
  to 400/600. These @font-face rules are web-only; PDF templates still use no
  @font-face (see the WeasyPrint font-config rule).
- The header bar = `.phead` (dashboard, My Shows, archived: title tile +
  tabs) and every other page's `.page-header` (3.15.1), sticky at top 0.
  `.main-content` has NO top padding; the bar's side margins (-48px desktop,
  -12px phones) MUST equal the column's side padding. Its tint + hairline +
  shade are a `border-image` with a 100vw right outset, so it reaches the
  window edge past the column max-width without scroll overflow — keep the
  background transparent (a background would double the tint). On phones
  only `.phead` pins (under the m-header); `.page-header` scrolls.
- Sidebar sub-item connectors are `.nav-item.sub::before`, drawn OUTSIDE the
  row (rounded corners clipped the old in-row lines); rows touch (margin 0)
  and the last of a run uses `:not(:has(+ .nav-item.sub))` for the └.
- **Card colour flags (3.19.3, the user asked for them back):** show/today
  cards carry a 3px left edge in the card's `--accent-dim` (→ `--accent` on
  hover): orange = show, teal = event (`.show-card-event` /
  `.today-card-event`), slate = past (`.show-card-past` from `s.is_past`,
  `--past` / `--past-dim`; declared after the event rule so past wins). The
  colour comes ONLY from those `--accent` swaps — don't re-add per-state
  border rules, and don't remove the flags as "status = tags".
- **Sign-in pages** (`.login-page` / `.login-card`: login, register, forgot,
  forced change) paint no background of their own — the body's grey + grain
  shows — and the card uses `var(--hl), var(--lift-hover)`. No glow.
- Theme: `users.theme` = dark | light | auto. Auto is resolved before first
  paint by the head script in base.html (`data-theme-pref`) and follows the
  OS live; the toggle cycles dark → light → auto. New accounts get 'auto'.

## In-app notifications (bell) for managers (3.14.0)
- `notify_users(db, user_ids, ..., coalesce_key=)` (caller commits, never
  raises): with a key, a user's UNREAD row of the same kind + show +
  `field_key` is refreshed instead of stacking a new one per edit.
  `_role_user_ids(db, 'is_asset_manager'|'is_piano_manager')` = flagged,
  unlocked, approved users, falling back to admins (321Theater flags only —
  never `is_app_*`). The actor never notifies themself.
- Assets: `_notify_asset_change()` from `_reset_asset_approval()` (every gear
  write path already calls it) — kind `asset_approval`, key
  `asset_approval`, link `/shows/<id>?tab=assets`; approve marks every
  manager's item read. Test/demo shows are skipped.
- Piano: `_piano_bell()` — managers get kind `piano_tuning`, key
  `piano:<tid>`, link `/piano-tuning?open=<tid>` (piano_tuning.html opens
  that dialog, widening to All); `_piano_bell_done()` marks it read when the
  manager changes status or declines a cancel. Requesters get key
  `piano_req:<tid>` linking to `#piano-tuning-section` on the show.
- Link URLs are relative paths (no url_for — keeps it usable from jobs).

## Sidebar nav placement + footer (3.18.1)
- Piano Tuning sits under Dashboards in SYSTEM (`nav_layout.DEFAULT_ENTRIES`).
  Saved layouts (`nav_layout` app_setting) override defaults, so a one-time
  migration (marker `nav_piano_moved:<app_schema>`) used
  `nav_layout.move_item_after()`; it never re-runs over an admin's arrangement.
  Reuse that helper + a new marker for any future default move.
- The collapse caret (`#sidebar-collapse-btn`) lives INSIDE `.sidebar-brand`
  (3.19.1; under the logo on the rail, hidden on mobile). The brand text is
  `nowrap` — keep the caret small or the tagline overflows.
- Footer = view-as select, user row + buttons, then ONE `.sidebar-meta` line
  (version · TEST · Mobile/Desktop site). The licence text lives in the version
  tooltip (login page still shows it). The rail shows the `.rail-only`
  TEST INSTANCE tag instead; keep the footer to these three rows.

## System emails — one branded layout (3.22.0)
- Build every email with `_mail(title, eyebrow=, intro=, facts=, blocks=,
  button=, links=, note=, preheader=)` → (text, html) — `email_layout.build()`
  underneath (dependency-free; tables + inline styles + system fonts; the
  only image is the cid: header logo, so Outlook desktop/web/phone render
  it). One brand look: no per-email colour bars (3.22.1, the user's call) —
  `eyebrow` is orange caps text in the card; the Added/Removed/Changed
  `tone` flags on change lists are the only colour coding. Pass BOTH parts to `_send_email`.
  A text-only send still gets wrapped by `_send_email` as a safety net, but
  new emails should use `_mail`. The header logo is a cid: inline image
  (`email_layout.LOGO_CID`, attached by `_build_mime_message` when the HTML
  references it) — never a linked or data: image, and no web fonts
  (Outlook drops them; a missing first font falls back to Times). Links via `_mail_url(path)` (public base
  URL, else request host, else '' → dropped). `_show_mail_facts(db, id)` is
  the standard show/dates/venue/PM block. Never put user text into
  `{'html': …}` blocks unsanitized — every other block escapes.
- Asset re-approval email diffs `shows.assets_approval_lines` (stored at
  approve by `_asset_approval_state()`, cleared on revoke; init_db
  backfilled approved shows once) against the gear now via
  `_asset_state_diff()`. Keep the state shape in step with init_db's
  backfill.

## Email log, message store + resend (3.23.0)
- `_send_email` stores every send in `email_messages` (+ gzip'd
  `email_message_attachments`) via `_store_email_message()` BEFORE the
  TEST_MODE tag, and its error_context gains `collector` / `message_id`
  (both splatted into `_log_email_error`, which must keep accepting them).
  The collector is how a partially refused send logs exactly the refused
  recipients failed in `email_outbox_log` — keep both providers reporting
  per-recipient refusals through `_log_email_error`.
- **`sensitive: True` in error_context = body never stored, never
  resendable** — sign-in codes, password reset, email confirm. Any new email
  carrying a credential/link token MUST set it.
- Bodies purge after `email_body_retention_days` (default 60; picker
  `EMAIL_RETENTION_CHOICES`, `POST /settings/email-retention`) in
  `_hourly_maintenance_work` (DB clock: `created_at < NOW() - …`).
  **`email_outbox_log` rows are kept forever** (3.23.1, the user's call):
  no clear button, no retention trim — don't add one without being asked.
- Resend = `POST /settings/email-messages/<mid>/resend` (admin) → a normal
  `_send_email` with `message_id` + `resend_of`, so it's logged/audited like
  any send. Failure reasons: `_email_error_explain(code, msg)` rules table;
  type labels: `_EMAIL_PURPOSE_LABELS` (add one for a new purpose).

## Spot sound levels (spot_module.py, 3.27.0) — SANDBOXED, pull-only
- Optional module `spot` (default OFF). Talks to Spot ONLY over its HTTP API
  v1 (ShowSysDan/Spot docs/API.md); never reads Spot's DB. Owns
  `spot_venue_monitors` (venue → Spot monitor ids, matched to shows.venue
  case/space-insensitively), `spot_captures` (one row per performance,
  `perf_key` 'perf:<id>' / 'show:<id>', UNIQUE alone so merges move rows) and
  `spot_*` app_settings. Settings page `/settings/spot` (admin) stays
  reachable while the module is off; show routes 404 then.
- `plan()` is THE window planner (job, settings queue, show page): start =
  performance date+time, end = the schedule row starting at that time, else
  start + `spot_default_minutes`. `_state()` decides due/stale/retry.
- `run_spot_capture` (5-min interval) is LEADER-GATED and skips in TEST_MODE
  (even an admin's forced run). `capture()` CLAIMS the row with a conditional
  UPDATE (status 'running', stale after 10 min) before any HTTP, and never
  holds a transaction across HTTP. Keep both — they're what stops several
  instances pulling/filing the same show twice.
- Pull, not Spot's push callback: don't add an inbound webhook without being
  asked (it would be an unauthenticated upload endpoint).
- The API key is write-only: never render/return it; the connection test
  sends the SAVED key only to the SAVED URL. `spot_call()` uses its own
  opener: no env proxy, no redirects, size caps. Spot error text is shown to
  admins only.
- Spot's PDF goes into `show_attachments` via app.py's
  `_store_show_attachment` (shared with the upload route — S3/dual-write)
  and a re-pull ARCHIVES the old one via `_archive_show_attachment`. Never
  add a second storage path.
- Post-Show Notes PDF: `sound_levels` joins the section list ONLY when there
  are captures, so other post-show PDFs stay byte-identical (export reuse).

## Home day timeline + Shows board (3.35.0)
- `/` = `index` (home.html + `static/js/home_timeline.js`, the day timeline);
  the show board is endpoint `dashboard` at **`/shows`** (name kept so every
  "back to the board" link works); `/dashboard` only redirects. "Land
  somewhere" redirects (post-login, forced password change, viewer bounce,
  error page, m-brand / m-tabbar) use `url_for('index')`. Sidebar order is
  search box · Home · Shows · My Shows, hard-coded with `aria-current`
  (3.44.0: the Search link became the `.nav-search` box + "Advanced
  search" link; `.nav-search-rail` is the plain tile on the icon rail).
- Sidebar search (3.44.0, app.js `_initNavSearch`): quick matches from
  `/api/search` (`q` or `tag`, limit 8, status all — metadata only, never
  `content=1`, which is the expensive scan); results popover on `<body>`
  (the mobile drawer's transform); textContent only; fetches aborted +
  seq-guarded. Enter with nothing highlighted → `/search?q=` (or `tag=`).
- Data: `GET /api/timeline?date=&include_test=` → `_timeline_day()`
  (read-only, `_viewer_gate` blocks viewers — don't allowlist it). Times are
  minutes from the viewed day's midnight; `1+HH:MM` / `24:30` = next day; an
  end before its start crosses midnight; crew out ≤ in = overnight (same rule
  as `_calc_hours`). Archived shows are left out when the viewed day is today
  or later, or is after `shows.archived_on` (3.51.0: archived before a day =
  cancelled, it never happened; NULL = no record, treated as happened). Every
  write that archives a show stamps `archived_on`; restore clears it.
  **`shows.is_cancelled` (3.52.0)** = an archived show that never happened:
  set by a manual archive before the show's first date
  (`_SHOW_ARCHIVE_SET_SQL` / `_SHOW_FIRST_DATE_SQL`, mirrored by init_db's
  one-time backfill), toggled by `POST /shows/<id>/cancelled` (archived
  shows only), cleared by restore; never by the auto-archiver. Wherever a
  query excludes `is_test` for reporting / asset demand / the timeline it
  must exclude `is_cancelled` too (`_report_shows`, `_component_demand_many`,
  asset reports, spot `plan()`). The
  previous day's still-running items come along
  (`from_prev`), so the candidate query looks at D−1 and D. Rows group
  EXACTLY as the Schedule tab groups them (only shows with legacy
  no-day_date rows go through `_build_schedule_days`). PM = `_pm_contacts_many`.
- Page: ONE `.tl-scroll` box (sticky header + sticky axis need one scroll
  container); ONE 30 s interval, stopped while hidden / on pagehide;
  fetches sequence-guarded + aborted; render only when `data.date` is the
  day shown. The axis stops at 06:00 next day (`RANGE_CAP`); items past it
  are listed in the lane header, never drawn. Item links carry
  `.no-prefetch`. No PM call / email buttons in lane headers (removed 3.44.2,
  the user's call); phone + email live in the PM name's tooltip.
- Width (3.36.0): a lane draws only the sub-columns it has items for (the
  header says "No crew" / "No schedule"); a lane with nothing timed in the
  current view is `empty` (one `W.empty` column, sorted after everything,
  Overhead included). The Show filter (`#tl-show`, All / Schedule / Crew,
  localStorage `home_tl_show`) decides which items exist BEFORE
  `computeRange` and the empty test; Schedule hides the Overhead lane.
  Width constants live in `W` (`minLane` keeps one-column headers readable).
- Folding lanes (3.42.0 — the 3.37–3.41 clock-based "Wrapped" fold is
  GONE, the user's call: only scroll folds). `applyWrapped()` (scroll, once
  per frame; also from updateNow/render) folds a non-empty lane whose
  `lastEnd` (items' t_end AND performance minutes) ≤ the minute at the top
  of the box (`scrollTopMinute()`), with hysteresis `FOLD_SLACK` (fold 20
  min past, open as soon as it's back). Folded = `W.rail` rail
  (`.tl-done`, name vertical, ↑ badge), parked at the far right via flex
  `order` on head + body (`laneOrder`: `parked` 2, empty 1, busy 0; DOM
  order = original sort so it returns home). Animation = Web Animations
  API only (no CSS width transitions on lanes): fold = squeeze width
  in place (320 ms) THEN `reorderLanes('slide')` FLIP; open = full width +
  FLIP slide back; reduced motion = 'fade'; a `.tl-noanim` render = 'none'.
  `parked` is set only when the slide starts, so a lane still squeezing
  never jumps. Click a rail → smooth-scroll up to its last block.
  NO-FLICKER RULES (3.38.1): a fold must never change the grid's vertical
  geometry, or the browser re-anchors the scroll and the fold flips back in
  a loop. So: the header row gets `min-height` = its all-open height at
  render; `.tl-scroll` has `overflow-anchor: none`; `FOLD_SLACK`; and if
  the open grid overflowed sideways, `.tl-inner` stays wider than the box
  so the horizontal scrollbar can't vanish. Lanes/heads are `overflow:
  clip`, never `hidden` (hidden breaks the items' sticky labels). Keep all.
  Lane headers (3.39.0) are compact: `.tl-lh-meta` (badges + venue),
  `.tl-lh-pm` (PM + contacts + `.tl-lh-perf`), each one nowrap line with
  ellipsis + `title`; the missing-column note lives in the label row.
  Default zoom index 1 (48 px/h).
- Look (3.44.0): lane headers tint with the lane colour and use the Shows
  board's venue / person / ▶ glyphs; schedule blocks are lane-tinted, the
  row starting exactly at a performance minute gets `.tl-showtime` (filled);
  crew bars stay neutral. Flat `color-mix` tints only — no gradients.
- The `.tl-*` class names are shared with dashboard_view.html's Reservation
  Timeline: Home's rules on those names are scoped `:where(.tl-phead)` /
  `:where(.tl-scroll)` in style.css and mobile.css — keep new ones scoped.

## #Tags + Search (find_module.py, 3.35.0) — sandboxed, query-time, read-only
- `find_module.py` never imports app.py: ONE `find_module.register(app, …)`
  (deps incl. `module_enabled`). It owns no table and never writes; all
  routes are login_required GETs (/tags, /tags/<tag>, /search, /api/tags,
  /api/shows/<id>/tags, /api/search, /api/search/editors), NOT in
  `_VIEWER_ALLOWED_ENDPOINTS` (`tagify` prints plain text for viewers).
- Tag grammar is identical in `TAG_RE` (Python), `TAG_PG_PATTERN` (PG, always
  a bound parameter) and tags.js `tagRe()` (no lookbehind — old Safari);
  `_tag_exact_re` / `_tag_exact_pg` test for ONE known tag. Change all
  together and fuzz both engines. '#' + letter + [A-Za-z0-9_]* + '-word'
  groups, not after [A-Za-z0-9_&/#], lowercased, ≤ 50 chars.
- `_sources_sql()` is THE inventory of tagged/searchable text (one UNION
  ALL). A new free-text field = a branch there + a FOCUS kind in tags.js.
  Never index manager-only text (piano manager_notes), derived text (piano
  schedule rows / rental lines, advance mirrors), hidden asset lines
  (`is_hidden`), or piano notes while that module is off.
- Bounded work: `_snippet` scans only its window; /tags renders at most
  `TAGS_INDEX_MAX` pills; the show strip gets ≤ 40 tags + total; chips ≤ 30
  per box; tag pages cap at 1000 newest occurrences; only the all-tags list
  is cached (30 s, per process).
- Deep links `/shows/<id>?tab=&focus=<kind>:<ref>` (`occ_link` ↔ tags.js
  `FOCUS`, own-property lookup only). show_page whitelists `?tab=` via
  `_SHOW_TABS` — a new show tab must be added there.
- Chip strips (`div.tag-chips`) never carry data-key / .adv-field /
  .sched-cell / .notes-field (sync + save code would read them); ONE
  delegated input listener + ONE 2 s sweep (skipped while hidden).
- Search: PM via `_pm_contacts_many` + `_name_key`; "Edited by" = audit_log
  (minus FORM_SAVE) ∪ form_history.saved_by, only for unlocked approved
  users; LIKE input escaped; q ≤ 200, ≤ 5 tags, ≤ 500 results.

## Tools menus (3.35.0) — one action-menu component
- `window.ToolsMenu` (app.js) is THE dropdown: JS `ToolsMenu.html()` and the
  `tools_menu()` macro in show.html render identical markup — change both.
  Items are built when the menu OPENS by a registered provider (never
  pre-render option lists — that's how the old selects went stale); labels
  via textContent only. The panel is `position:fixed` inside the header DOM
  (escapes `overflow:hidden`; no transform/filter on ancestors); z-index
  1350. ONE set of delegated global listeners for every menu.
  `ToolsMenu.setBusy()` for busy state.
- Who gets menus: `show_tools_ok` / `window.CAN_USE_SHOW_TOOLS`.
- Schedule tab menu: Import / Save day as template / History. Day menu:
  Templates ▸ (a `{submenu: [...]}` item, 3.44.0) / Copy from day / Pull
  show time(s) / Sort by time. Submenus fly out right (else left) of the
  panel; with no room either side (phones) they cover it with a "‹ Back"
  row. Hover (mouse only), click, Enter or → opens; ← / Esc goes back. Labor
  day menu: Apply preset / Clone to… / Sort by call time / Delete Day. Every
  item calls the original handler.
- **Sort by call time is per day**: `POST …/labor-requests/reorder` takes
  `{work_date, request_ids}` for ONE day; the server locks the show, 409s
  unless the ids are exactly that day's rows, and slots them into ITS
  order. Never post the whole show's order (a stale tab would undo other
  days).
- Delete Day reports failed DELETEs, keeps the block, and clears that day's
  Day PM / notes (it re-reads /labor-days first and deletes nothing if it
  can't). The Labor tab shows a block for every date with a Day PM / notes.

## Labor times are HH:MM (3.35.0)
- Every `labor_requests` / `labor_preset_rows` time write goes through
  `_labor_time()` / `_labor_times()`: 'HH:MM', '' or a 400 naming the column
  (show add/update, preset add/edit/apply, Labor Scheduler add + PUT).
  `_normalize_perf_time()` returns unreadable text unchanged — never store
  its output directly. Legacy free text already stored is tolerated, not
  rewritten. Client: app.js `laborTimeHHMM()` is the ONE parser. Every
  display escapes labor times (they reached `value="…"` raw before).

## Day PM + PM contact cards (3.35.0)
- ONE value, two pickers: the schedule's Day PM bar and the Labor tab's Day
  PM are `show_labor_days.cover_pm` (a contact NAME), written only by
  `PUT /shows/<id>/labor-days` (serialized per show with `FOR UPDATE`,
  ≤ 400 days per show). Never schedule meta: `.sched-daypm-select` has no
  `.sched-meta`, and `bindScheduleForm` routes its events away from
  `scheduleSave`. `_schedDayPmToLabor` / `window.schedDayPmExternal` keep the
  two tabs in step.
- PM resolution is ONLY `_pm_contacts_many` / `_pm_contacts_for_show`
  (cover PM for the day, else the advance
  `production_manager`; '' / '-' = none). Names match contacts by
  `_name_key`; in SQL use `init_db.pg_name_key(expr)` (Python's whitespace
  set spelled out — `[[:space:]]` misses NBSP), which `idx_contacts_name_key`
  indexes exactly.
- `_schedule_sync_hash` covers cover PMs, the advance PM and the matched
  contacts' title/phone/email, so contact edits reach open editors.
- Links: Jinja `tel_href` / `mailto_href` and app.js `LaborDays.telHref` /
  `mailtoHref` must give identical output for any input (shared
  `_link_text` / `_linkText` normalisation, length caps — the old regex was
  quadratic); contact text via `LaborDays.contactInto` (textContent only).
- Schedule PDF: the PM is resolved in `_build_schedule_pdf` before any
  render, printed as `<tr class="day-pm-row">` in a day's thead (never
  `data-sched-row`) ONLY when that day has a covering PM who isn't the show
  PM (3.43.0, the user's call — the show PM is in the header block); every
  other day prints nothing; layout section `day_pm`. Sign-In Sheet: security_module
  reads the PM only via the injected `pm_contacts_for_show` dep.

## Add Asset browser (3.35.0) — search-first, browsable, PM-safe
- `#asset-search-modal`: a non-empty query = one ranked list; empty = the
  Categories → Groups → Items → Details browser. The catalog is ONLY
  `GET /api/asset-types` with NO params (filters hide_from_pm for everyone,
  managers too); never `include_hidden` or the manager-only lists from the
  show page. Without a manager's include_hidden it returns only
  `_ASSET_PICKER_COLS` (no supplier / S3 keys / hashes).
- Kit = `is_system || is_package` everywhere (a package is never
  "Consumable"). `GET /api/asset-types/<id>/components` returns picker-level
  fields only (hidden components listed by name; a hidden/retired KIT 404s
  for non-managers). `used-in` hides retired / hide_from_pm kits from
  non-managers.
- Unit `<option>` text is user data: always escape it (Chromium's
  customizable `<select>` keeps `<img>` inside an option). Every path that
  shows no fetched availability bumps the fetch seq (`_availFetchSeq`,
  `_apprAvailSeq`) so a late response can't rewrite the dialog.
- ONE delegated listener set bound once (`_abBind`); only the last
  category/group persists (`localStorage['show.assetBrowser.v1']`, try/catch).

## Document viewers + background requests (3.35.0)
- Anything base.html / app.js requests on EVERY signed-in page must be in
  `_VIEWER_ALLOWED_ENDPOINTS` or not run for viewers. Allowed:
  `api_session_status`, `api_session_extend`, `set_view_mode` (no show
  data). Viewers get no notification bell and no "View site as"; app.js
  starts the bell poll only when `#notif-bell-btn` exists.

## PDF Designer preview (3.35.0)
- The advance / schedule / post-show builders return a 6-tuple and take
  `preview=True`: render the current content with the SAVED layout and
  write nothing (no export_log row, no version bump, no stored-export
  reuse). The designer preview must always pass it.

## Public dashboards + read-only accounts (3.35.0)
- `_dashboard_data_access_ok('<widget type>')`: a slug opens only the widget types on that dashboard
  (`g.dash_widgets`); a new widget endpoint passes its type and joins `_DASH_OWN_DATA`.
- `/d/<slug>` (`public_dashboard`): signed out — and for document viewers,
  who get the same anonymous render — base.html renders `auth_content`, so
  dashboard_view.html renders its body via `{{ self.content() }}` inside
  `<main class="main-content public-dash">` (never `.app-layout`: that starts
  app.js's session watchdog). The anonymous page gets only
  `_PUBLIC_DASH_TYPE_KEYS` from asset_types (never costs / supplier /
  storage); `ANON` renders show names and asset links as plain text;
  `saveWidgets()` runs only with `CAN_EDIT`. Viewers reach the widget data
  endpoints (`_PUBLIC_DASH_DATA_ENDPOINTS`) only with a `?slug=`, and
  `_dashboard_full_access()` (signed in AND not a viewer) decides the full
  data shape. `localIsoDate()` / `localTodayIso()` are defined in base.html's
  head for signed-out pages too.
- Read-only: `show_page` / `_render_show_board` compute
  `restricted = is_restricted or is_readonly` (is_restricted_user() is always
  False), which drives Jinja `restricted` and the JS `RESTRICTED` — every use
  of it gates an EDIT control. Role-gated buttons use the route's own rule
  (`can_restore`, Mark as test, Settings → Shows `can_write`). View-only text
  fields are `readonly` (scroll / select / copy), not `disabled`; blur
  parsers and presence handlers skip readOnly targets. Never gate on
  `is_app_*`.

## View-only manager pages (3.35.1) — match each page to its routes' rule
- `readonly_view` (inject_version) = `_readonly_guard`'s rule: is_readonly AND
  not admin. Exposed as Jinja `readonly_view`, `window.READONLY_VIEW`,
  `html.readonly-view` and the `.rv-hide` utility. Display only — the server
  stays the authority.
- A read-only account may still carry is_scheduler / is_asset_manager /
  is_piano_manager, which opens those pages. Each such page hides its write
  controls in Jinja AND turns its write handlers into no-ops under
  `window.READONLY_VIEW`, shows `<span class="rv-badge">VIEW ONLY</span>`
  (Settings tabs: a `.rv-note` line) — the shared rules in style.css, never a
  per-page copy. Searches / filters / exports stay live.
- **The app has two read-only rules — keep each page on its routes' one.**
  `_readonly_guard` (role decorators) exempts admins; raw
  `session.get('is_readonly')` checks (Labor Scheduler row PUT + create-show,
  `/shows/<id>/labor-notes`, `/labor-days`, `_overhead_write_check`,
  `show_advance_editor_required`, ~40 show-data routes) refuse read-only
  admins too. So labor_scheduler.html `sched_view_only` / no-labor
  `nl_view_only` = `readonly_view or session.is_readonly`, and overhead's
  `can_edit = not is_readonly`. Pay-rate routes are `@admin_required`, so
  their controls gate on `user.role == 'admin'`. Known gap (the owner's call,
  not decided): a read-only admin on Asset Approvals still sees edits whose
  routes 403, and the scheduler's add/DELETE line routes still let them write.
  Which rule a NEW admin route takes (decided in 3.56.2, kept as built): a
  write of SHOW DATA refuses a read-only admin (Clone show,
  `_clone_admin_refusal`); Settings CONFIGURATION (`@admin_required`:
  readiness knobs, Settings → AI incl. weekly e-mail / pull / probe, like
  every other Settings save) follows `_readonly_guard` — admins exempt. Don't
  mix the two inside one kind of route.
- Piano: the three `@login_required` write routes (update / pin-unit /
  cancel-request) call `_piano_readonly_refusal()` first, because
  `_is_piano_manager()` never looks at is_readonly.
- Asset Manager: `_roLockFields()` locks fields for read-only accounts and
  turns an EMPTY date/month input into text showing "—" — only call it on
  DOM rebuilt on each open.

## Show readiness (readiness.py, 3.54.0) — admin-only beta, read-only
- 3.92.0: APP_MODULES key `readiness` (default ON). Off = every readiness
  route 404s (`@module_required('readiness')`), the Settings entry hides
  and the venue-overview widget gets no `readiness`. Keep new readiness
  surfaces behind `module_enabled('readiness')`.
- `/settings/readiness` (`readiness_page`, `templates/readiness.html`) +
  `/data`, `/show/<id>` (GETs, side-effect free), `/preview` (POST, unsaved
  knobs, writes nothing), `/config` (POST save / `{reset:true}`; audit
  SETTINGS_CHANGE, syslog READINESS_CONFIG). All `@admin_required`; the only
  entry point is the Settings menu (Features → Readiness). One other surface
  (3.82.0, the owner's call): the Shows by Venue dashboard widget, for
  signed-in ADMINS only (`/api/dashboard/venue-overview` adds `readiness`
  only when `user_role == 'admin'` — never read-only non-admins, viewers or
  public links). No show-page / board / nav surface until the owner asks
  (rollout: APP_MODULES key, then show card).
- `readiness.py` is PURE (never imports app.py, no DB, never raises):
  `DEFAULTS` / `RANGES` / `PENALTY_CODES`, `clean_knobs(raw, strict)`,
  `score(facts, knobs, today, fields)`; `python3 readiness.py` = self-test.
  Facts come only from `_readiness_facts_many()` (fixed ~10 `= ANY(%s)`
  statements; `_build_schedule_days` only for legacy no-day_date shows);
  `_show_readiness()` is a wrapper over `_show_readiness_many()` — keep it so.
- Reads the STORED asset approval columns only — never `_reset_asset_approval`,
  `auto_archive_past_shows` or the assets GET. Advance answers via
  `_report_adv_values`. Engagement days = `_schedule_span_dates` (show_date
  fallback) minus dark days; a dark flag never removes a performance,
  load-in or load-out day (DARK_PERF_DAY / DARK_LOAD_DAY warn instead).
- Scheduler-gap penalties (`SCHEDULER_GAP_CODES`) are trimmed so a show never
  scores below the same show with no scheduler work (`score()` re-scores the
  bare facts; `scheduler_floor` in the result). Every penalty has an owning
  component (`PENALTY_OWNER`): weight 0 → its penalties are worth 0.
  `labor_cue_keys` is POSITIONAL (load-in, show call, load-out).
- Config save stores only knobs that differ from the effective default
  (`_readiness_knobs` → defaults; labor_grace_days follows
  `no_labor_alert_days_1` until set); a save that changed nothing writes
  a no_change audit row (3.94.0) and no READINESS_CONFIG syslog line.
- No opt-out checkbox (the owner's requirement): labor is N/A only when the
  advance answers 'No' to every labor cue question, or before
  `labor_grace_days` out; gear N/A only with no gear lines. Knobs live in
  app_settings `readiness_<name>`; a new knob = DEFAULTS + RANGES + the form
  (GROUPS in readiness.html).

## Show estimates (estimates_module.py, 3.92.0) — sandboxed, module `estimates`
- ONE `estimates_module.register(app, **deps)`; never imports app.py. Owns
  `estimate_labor_blocks` (external labor templates; `estimate_packages` was
  retired in 3.93.0 — rental templates are the External Rentals catalog,
  Settings → Estimate Templates) and
  `show_estimates` (one per show) / `show_estimate_lines`.
- **TESTERS ONLY.** `estimates_module.tester_access()` is THE rule (module on, not in view-as, not a document viewer, on the list, account usable). No role bypass. app.py `_estimates_access()`, the Jinja global `estimates_access`, the nav audience and every route guard call it; a new estimate / budget surface must too, never `module_enabled('estimates')` or `role == 'admin'`. List = app_setting `module_estimates_testers` (JSON user ids). Page `/settings/estimate-testers`, gated by `can_manage_testers()`: admins who are testers, or any admin while the list holds no usable admin.
- **No trace for non-testers:** the module entry (`_listed_modules`), Audit Log rows and filters (`AUDIT_TYPES` / `AUDIT_KEYS`; a new estimate audit entity type joins them), presence (`_presence_path`, tab 'estimate' stored as 'advance'), the confirm-tentative response, the nav editor and Search "Edited by" all filter it. Accepted residuals: Performance, DB Snapshots, File Storage labels, DB tools, updater, syslog, the External Rentals category.
- Go-live still locks and seeds the estimate whoever confirms.
- **Past shows (`estimates_past.py`, registered by estimates_module; UI `static/js/estimates_past.js`):** shows only from dep `past_shows` (real shows the viewer can open, last day before today). Money only from the app's engines through dep `past_figures`; unsettled labor is None, never 0; internal-group gear is savings, never in a total, and the page leaves gear out of the difference for such a show (an estimate counts gear at its value). `people` = different persons per position and day by `_ot_shift_key` (`who`, server-side only: never send it to the browser). Reads are side-effect-free GETs. `POST …/estimate/past/import` takes ids only and re-reads everything under the estimate row lock: labor = ONE flat fee (house crew only, external labor lines come over one by one), gear through `_new_lines` at today's rate card with the past line's quantity and days, rentals / external labor as flat past cost. `show_estimate_lines.source_ref` (`past:<show>:<kind>:<id>`, no FK) only makes a second copy need `again: true`.
- **Name match:** needs one distinctive word (`_GENERIC` words, compared as stems, never match alone). A match that rests only on words of the group's own name, or on words that `_COMMON_NAMES` (5) or more DIFFERENT past names have, is `loose`: ranked after the group matches and not counted by the New Show hint. Order: both, name, group, loose. The self-test (`python3 estimates_past.py`) holds the cases; add one with every change to the rule.
- **Labor on an estimate = EXTERNAL labor, a flat fee + a note (3.102.0, the
  owner's call).** Vendor, one fee, "what it contains"; line amount = qty ×
  fee. Never put job positions, position / pay-level rates or hours math back
  into estimates or their templates. Lines made before 3.102.0 keep
  `rate_basis = 'hour'` and their numbers (own table on the tab and PDF); no
  route makes a new one, and requests shaped like the old page are a 409.
- A line is a COPY: vendor, rate, days, basis, note are stored on it; template
  / asset ids are plain refs (no FK). Applying a template never links back;
  editing a template never changes an estimate. `amount` is computed ONLY by
  the server (`line_amount`; gear card = app.py `_compute_locked_price` via
  the dep). Never feed an estimate into invoices, reports or readiness.
- Every write takes the estimate row FOR UPDATE and bumps rev; the tab
  sends `rev` with each write (409 + current state on drift). A locked estimate refuses line /
  header writes.
- Go-live: `_confirm_tentative_show` calls `estimates_module.lock()`
  (locked_total = total then) and `_confirm_postcheck` calls
  `unlock_rollback()` when it puts the show back to tentative. Lock by hand
  only for ordinary shows; reopen = admin. `copy-gear` (3.95.0, the
  owner's call; locked, ONCE): the server only CLAIMS (`gear_copied_at`
  under the row lock; `{release: claim}` undoes a claim that added nothing)
  and returns the in-house gear lines; the BROWSER adds each through the
  ordinary `POST /shows/<id>/assets` (show window, availability, pricing,
  approval) — never a server-side booking path. Rental lines never copy
  (the old `copy-rentals` route is gone; `rentals_copied_at` is history);
  labor never copies.
  `current` on the tab = dep `current_figures` (app.py
  `_estimate_current_figures`: `_calc_labor_cost_for_show`, gear and
  rental totals from `_report_rental_totals`) — never fork that math.
- **Built from (3.95.0)** — what the estimate was built against: rider
  documents `estimate_documents` (per show, file_store kind
  `estimate_files`, S3 prefix `estimate-docs/`) and
  `show_estimates.basis_description` (Programming's show description, ≤
  20000). State `basis` = rider | description | None; the "Built from" card
  sits right under the estimate head; the PDF prints it. Upload =
  pre-check (closed) → S3 (unique key, nothing open) → one transaction
  re-checking the estimate under its row lock (a refused / failed insert
  deletes the object). Remove = ARCHIVE (deleted_at / by, DB copy gzipped,
  S3 kept), NEVER destroyed — no purge route; removed ones stay listed and
  downloadable. Downloads always as attachments (`DOC_MIMES` decided by
  project_docs.sniff). Both refused (409) while LOCKED and for read-only;
  admin only. Audit ESTIMATE_DOC_UPLOAD (metadata only) /
  ESTIMATE_DOC_ARCHIVE; description via SHOW_ESTIMATE_EDIT. Not in
  find_module.
- Merge: `on_show_merge` moves the duplicate's estimate when the keeper
  has none. Its rider documents ALWAYS move (the purge's FK cascade would
  destroy them): live with the estimate, else archived first
  (`_archive_live_docs`). Discarding a draft estimate archives the show's
  live riders too (riders are per show, so a later estimate must not read
  as built from them). Clone never copies. Tables are in snapshot SHOW_CHILD_TABLES.
  Tentative visibility comes from `can_access_show` (tentative-aware);
  `/api/estimates` skips tentative shows the viewer can't see
  (`tentative_visible`).
- Sidebar item `estimates` (audience `estimates`); a saved nav layout got
  it once via `nav_layout.insert_item_after` (marker
  `nav_estimates_added:<app_schema>`). Show tab key `estimate` is in
  `_SHOW_TABS`; tab UI = `static/js/estimates.js` (textContent only),
  phone tables in `.est-scroll` (mobile.css). `estimate.pdf` passes
  font_config.

## External Rentals catalog (3.93.0) — never inventory
- `asset_categories.is_external_rental = 1` makes its `asset_types` rented-in
  items (vendor, `ext_rate` + `ext_rate_basis` flat|day|week, notes) — NOT
  inventory: no units, availability, kits / members, company rate cards,
  show_assets lines. Every inventory reader / picker filters with
  `_inv_cat_sql(alias)` / `_inv_type_sql(alias)`; every inventory WRITE path
  refuses `_is_external_type(db, tid, lock=True)` (FOR SHARE on the category,
  so it serializes with the category flip's FOR UPDATE). A NEW inventory
  query or write path must do the same. A category / type may switch sides
  only while `_type_inventory_use()` is empty — edit route, audit Undo and DB
  Tools (cross-check + type merge) all enforce it.
- **ESTIMATES ONLY (3.95.0, the owner's call):** the catalog is used only by
  estimates (`rental_type_id` lines, dep `external_catalog`; the line is a
  COPY). The show Assets tab's External rental dialog and Approvals have NO
  catalog picker — an external rental on a show is always the real vendor
  quote / PDF, typed in; estimates read the catalog
  only through `_external_rental_catalog()`. Never put a catalog prefill back on
  the Assets tab / Approvals. A locked estimate copies only its in-house GEAR
  lines to the show (see "Show estimates" → copy-gear), never its rentals.
- **Overbooked = today onward (3.95.0):** `_find_overbooked_types` drops
  bookings that ended before today and counts the rest from today; a show's
  gear line whose rental ended before today is never `_avail_overbooked`; the
  Asset Manager calendar greys past overbooked days (`.overbooked-past`).
  Past overbookings clear themselves — no dismiss table, data never changed.
- **Asset Manager groups (3.95.0):** a top-level type with no children is an
  ITEM on its own (◈ in the Groups column, opens its details), a folder only
  when something sits under it; the type dialog's **Group** picker lists
  top-level non-kit types of the chosen category (current value always kept)
  and is locked for a type that already has children; the Types column's
  + Add presets the selected group.
- `asset_types.description` = **Notes** for EVERY type (`_asset_notes`, ≤
  4000): Asset Manager, the Add Asset browser (PMs see it — escaped), copied
  onto estimate gear lines. Partial edit: only written when the key is sent.

## External / IATSE labor (3.93.0)
- `show_external_labor` (description, vendor, optional `work_date`, cost,
  paperwork in file_store kind `labor_files`: PDF / Excel / ODS / CSV, real
  mime stored). Routes `/shows/<id>/external-labor[/<xid>[/download]]` +
  `…/read-total` (child-process extraction via `project_docs.extract_isolated`,
  ≤ `_XL_READ_SLOTS` (2) per worker, non-blocking → 503, ≤ 25 MB; a
  SUGGESTION only, never saved).
- Edit / delete carry `base` (`_ext_labor_base`: updated_at to the
  microsecond) → 409 + current row on drift; the dialog keeps typed values.
  S3 key per upload `_ext_labor_s3_key` (random part in the key, old object
  deleted after commit). Work dates outside the run are refused
  (`_ext_labor_date_refusal`; only when the date changes on edit).
- Billing: BOTH engines append `_external_labor_lines` (`xl-<id>`, hours 0,
  after the day subtotals; period rule `_in_invoice_period`). Final /
  Combined Invoice only once settled (the settlement gate). Paperwork:
  `_billed_external_labor_files` reads with the DB open, `_external_labor_pdfs`
  converts AFTER `db.close()` (per-worker SHA cache) and returns the names it
  couldn't attach — the invoice prints them. Readiness + no-labor alert
  count it as labor. Hard delete; not in find_module; clone never copies.

## Show budgets (estimates_module.py, 3.93.0)
- `show_budgets` (one per show; total / labor / gear / rental / other, NULL =
  unset; notes; source manual | estimate; rev). Routes `/shows/<id>/budget`
  GET / PUT / DELETE + `…/from-estimate`. PUTs are per-FIELD checked
  (`_base_check` / `base_differs`: 409 only when a field the page sent
  changed under it); the tab queues writes one at a time and keeps a refused
  typed value (marked unsaved). Never compare a whole-row rev for a
  one-field edit again.
- `lock()` seeds a budget from the estimate (`budget_from_totals`: only the
  kinds the estimate has, Other only with other lines / contingency) when
  none exists, refreshes one still `source='estimate'` on re-lock, never
  touches a hand-edited one; `unlock_rollback` removes only a budget that
  confirm seeded and nobody changed. Lock runs only while the module is on.
  Progress = dep `current_figures` (`_estimate_current_figures`: labor via
  the estimate engine, the settlement engine once settled; rentals via
  `_estimate_rental_totals` = `_report_rental_totals` + billed piano lines).

## Arts groups: rename / merge / delete-with-reassign (3.93.0)
- **3.117.0 (the owner's call): people read "Performance Companies" / "Performance Company" everywhere**, never
  "Arts Groups". Table, column, field type, route, pane and audit names stay `arts_group*`.
- `_arts_group_reassign(db, old, new)` is THE rewrite: advance
  arts_group_dropdown fields + performance_company, schedule_meta mirrors,
  `shows.performance_company`, `field_alert_state`, `asset_company_rates`
  (target card kept on overlap; asset_types rows locked FOR UPDATE in id
  order first), `show_assets.rate_company` — matched by `_company_key`,
  every UPDATE conditional on the OLD value (a concurrent save wins), history
  versions only for rows really changed, advance `updated_at` =
  `clock_timestamp()` so open editors' polls see it. Rename, merge, delete
  `{anyway}`/reassign and audit Undo all go through it. Rename / merge refuse
  read-only ADMINS too (it writes show data); Undo refuses a rename that
  would create a `_company_key` twin. `_save_company_rates` refuses a
  company that is neither a group / option nor already on that type.

## Internal arts groups: income vs savings (3.99.0) — never add the two
- `arts_groups.is_internal` is the ONLY flag; nothing is copied onto shows.
  Read live by `_company_key` through `_internal_company_keys(db)` /
  `_internal_show_ids(db, ids)` (so marking a group relabels past shows).
  Merge: the TARGET's flag wins (the dialog warns). Edit without the key keeps
  it. Delete refuses an internal group in use even with `anyway`.
- In-house gear on an internal show = **savings**, else **income**. Existing
  keys (`assets`, `revenue`, `total_revenue`, …) mean INCOME only; `savings` /
  `total_savings` sit beside them and no total ever sums both. External
  rentals, labor and piano stay costs / billed for every show.
- **Invoices (3.100.0, the owner's call):** gear on an internal show is LISTED
  with its value and charged $0. `_fetch_show_assets_and_externals` is the one
  place that decides (assets_subtotal = the charge, 5th value `gear_savings` =
  display only, None when not internal); savings are never subtracted from
  labor / externals or put in any total. Same rule in the project invoice
  (`_invoice`) and budget progress (`_estimate_rental_totals`). A new billing
  read of gear must follow it. The builder estimate (`show_estimates`) does
  not read the flag.
- Every report row that names a show carries `internal` (`_report_shows()`
  sets it); reports.html draws the mark centrally (`table()`, CSV) and PDFs via
  `_rpt_assemble` (`_RPT_INTERNAL_MARK`). A new report tab / PDF spec / show
  list must keep both.
- `/api/reports/income-savings` (tab key `income`, assets gate): `*_in` = the
  part inside From–To by the partial-invoice rules
  (`_report_rental_totals_period`) — never a second proration.
- **Weekly PDF: AI text only above the show table (3.108.0, the owner's call).** The table prints facts + PM notes +
  guest comments WORD FOR WORD (`_as_written`: e-mail / phone masked, money masked in PM notes only; identical text
  once, with a count). Never put `one_liner` / per-show issues back in a row (they are only the weekly call's
  input). `_said_once()` drops an item that an earlier weekly list already says; the header's issue counts = the
  issues listed. A weekly call that failed = `_fallback_week()` (nothing else prints the per-show findings).
  Condensed only for ONE page, or to keep the AI text (`#top-end`) on page 1.
- Weekly PDF: `ai_module._fill_internal` stamps facts when the PDF is made;
  never stored, never sent to the model.

## Form preview + conditions (3.99.0) — one parser, one set of partials
- The advance form body is `templates/_adv_form.html` (`adv_form_sections`,
  `render_adv_field`, `piano_tuning_panel`; import `with context`), a schedule
  meta field is `_sched_fields.html`. show.html AND form_preview.html use them;
  never fork the markup.
- app.js `parseShowWhenGroups()` is THE condition parser (evaluator +
  `static/js/form_conditions.js`), `_condValues()` THE reader of a trigger's
  answer (multi-select = its picks). `FormCond.analyze()` must agree with
  `evaluateAllConditionals()` for closed-choice triggers (fuzzed 1500
  conditions × all answers); change both together and fuzz again.
- `_condition_catalog()` (app.py) is the checker's data: keys, labels, types,
  choices — no show data. Both routes are `@content_admin_required` GETs.
- Preview = the show page's own bindings with `SHOW_ID` null: nothing saves or
  polls. A new control in the partials that calls a show endpoint must be added
  to the preview's `STOP` selector. Phone view = the same page in an iframe
  (`?embed=1&site=mobile`).
- **Builder + OR (3.106.0):**
  - app.js `parseShowWhenGroups()` is THE condition parser: groups joined by `||` (ANY), clauses joined by `&&` (ALL). `parseShowWhen()` is its flat list, only for readers that need the triggers. `||` is an operator ONLY when a rule (`key=` / `key!=`) follows it (`_COND_OR`), so stored answers with `||` keep their meaning. The value `""` = no answer ('' in `values`). `key=` with nothing is still never true and `key!=` always true: do not give them a new meaning.
  - Evaluator: a clause with no operator or no trigger on the page is skipped. A group with no live clause is ignored (neither true nor false). No live group = leave the element alone.
  - `FormCond.analyze()` is exact for closed-choice triggers (`alwaysTrue` enumerates the combinations, limit 50,000, then it claims 'always' only when one group alone proves it). Change the parser, evaluator and analyzer together and fuzz again: old grammar old-vs-new, and new grammar analyzer-vs-evaluator.
  - Builder `mount()`: text that the user did not change is never written back. A rule SAVED without its answer / key is kept and never blocks a save until a control changes it (`r.raw` = its text, set to '' by every control's change handler; `refresh(true)` = the box now holds the saved text). A new control must clear `r.raw`. `serialize()` puts a rule with a key first after `||`. Its radios have a `name`, and `saveField` skips radios. Every redraw gives the focus back (`focus()` has a fallback): a control that redraws itself must pass an id to `draw()`.
  - Options: form_conditions.js `_opts` is the truth, the textarea is a view of it. `getOptions()` posts an untouched option as it was stored (blank ones and 'A|B' too). `readText()` keeps the same option object for a changed line, so its open rules and selection stay. `settle()` reads 'Label | condition' typed in a row as the text box does (no redraw on blur: the click that took the focus must find its button). `canLeave()` is THE check before an open rule panel is replaced; use it for any new way to close one. `saveField` refuses to run without FormCond (it would clear the options) and while `FormCond.unfinished()` returns text.

## Idle tentative drafts (3.93.0) — archive, never delete
- app_settings `stale_tentative_days` (default 365, 0 = off) +
  `stale_tentative_email`. Last activity = `_TENTATIVE_LAST_ACTIVITY_SQL`
  (GREATEST over the show and every child table that can change — add a new
  show child table there). `run_stale_tentative_alerts` (daily, leader-gated)
  bells admins once per idle spell (`shows.tentative_stale_alerted_at`).
  `/settings/shows/tentative/archive` archives via `_SHOW_ARCHIVE_SET_SQL`
  (stays tentative = stays private); restore is the ordinary restore;
  `_confirm_tentative_show` 409s an archived draft. Never add a bulk delete.

## Deployment targets — ALWAYS tell the user what to redeploy
This project ships to **two** machines (three with an AI node), and a change often only affects one.
At the end of any change that touches code/config, **state plainly which
side(s) need to be redeployed** and give the commands. Never leave the user
to guess.

- **Main app** (internal server, e.g. `10.201.2.101`): anything in `app.py`,
  `init_db.py`, `db_adapter.py`, `templates/`, `static/`, `prism_*`,
  `start.sh`, `install.sh`, `app_config.py`, or the app's `.env`.
  → `cd <app dir> && git pull && sudo systemctl restart 321theater`
  (schema migrations auto-apply on startup — no manual `init_db --migrate`).

- **VPS gateway** (public box `cyclorama`): anything under `gateway/`
  (`gateway_app.py`, its templates/static, `Caddyfile.example`,
  `321gateway.service`, `install.sh`, `gateway.env.example`), or the VPS's
  `/etc/321gateway/gateway.env`.
  → `cd /opt/321gateway-src && git pull && sudo bash gateway/install.sh`
  (add `--rewrite-caddy` only when the `GATE_APP_INTERNAL_URLS` server list
  changed).

- **Both**: a change spanning the internal OTP API *and* the gateway client,
  or a shared secret / cookie-name / server-list change — say so and give
  both command blocks, and flag anything that must stay in sync between the
  two `.env` files (`GATEWAY_SHARED_SECRET` == `GATE_SHARED_SECRET`).

- **AI node** (the GPU box, 3.61.0): anything under `ai_node/`, or its
  `/etc/321ai-node/node.env`.
  → `cd /opt/321ai-node-src && sudo git pull && sudo bash ai_node/install.sh`
  (the checkout is root-owned: plain `git pull` fails with "dubious ownership")
  A change to the request signing / routes must ship to the node AND every
  app server together; `AI_NODE_SECRET` == the node's `NODE_SECRET`.

- **Neither / docs-only**: say that too, so the user knows no redeploy is
  needed.

## Git
Develop on the branch you were assigned; commit with clear messages; push with
`git push -u origin <branch>`. Do not open a PR unless explicitly asked.
