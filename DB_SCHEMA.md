# 321Theater database schema

What every table and column in the 321Theater PostgreSQL database is for.

**Source of truth:** `init_db.py`. `PG_SCHEMA` (the `CREATE TABLE` / `CREATE INDEX` statements) plus
`_apply_column_migrations()` (the `ADD COLUMN IF NOT EXISTS` lines) are the whole schema. Both run on
every app start, so a fresh install and an upgraded database end up the same. This file explains the
schema; if the two ever disagree, `init_db.py` is right and this file needs fixing.

## Keeping this file current

Any change that adds, removes, renames or changes the meaning of a table or column updates this file
**in the same commit**:

1. Add a new table under the right section as a `### \`table_name\`` heading with a short purpose
   paragraph and a `| Column | Type | Notes |` table. Each column row starts with `` | `column` | ``.
2. Add a new column as a row in its table: type, `NOT NULL`, default and FK target as in `init_db.py`,
   plus a note on what it holds, its allowed values and what NULL / 0 / 1 means.
3. A column that changes meaning, a new allowed value or a new rule (such as "archive, never delete")
   gets its note updated too, not just new columns.
4. Run the checker. It reads `init_db.py` as text (no database needed) and lists every table or
   column that is missing here, or listed here but gone from `init_db.py`:

   ```bash
   python3 tools/check_schema_doc.py
   ```

   It checks names only. Types, defaults and notes are kept correct by hand.

## Conventions used throughout

- **Two schemas.** Tables marked *shared* live in the shared schema (`PG_SHARED_SCHEMA`, default
  `shared`) because other apps on the same database read them: `users`, `app_settings`,
  `app_sessions`, `password_reset_tokens`, `user_pending_registration`, `site_messages`,
  `site_message_dismissals`, `site_message_views`, `app_registry`, `app_access`
  (`init_db.SHARED_TABLES`). Everything else is in the
  app schema (`PG_APP_SCHEMA`, default `theater321`). The connection's `search_path` covers both.
- **Booleans are `INTEGER` 0 / 1** (compare with `= 1`), never `BOOLEAN`.
- **Money, rates and hours are `DOUBLE PRECISION`.** Never `REAL` (32-bit in PostgreSQL) and never
  `NUMERIC` (it returns `Decimal` and breaks the app's float math and JSON).
- **Clocks.** `CURRENT_TIMESTAMP` / `NOW()` defaults are the PostgreSQL server's local time. A few
  columns are stamped from Python instead (noted where they occur, such as `cluster_instances.last_seen`).
  A column is always compared with the same clock that wrote it.
- **Times of day** in schedule and labor tables are `TEXT` `HH:MM`. Schedule times may be
  `1+HH:MM`, meaning that time on the next day.
- **Show children cascade.** Most per-show tables reference `shows(id) ON DELETE CASCADE`. User
  references are usually `ON DELETE SET NULL`, so history outlives the account. Several tables
  also keep a name snapshot for that reason.
- **Soft delete / archive.** Many records are archived, retired or soft-deleted rather than deleted
  (show files, form fields, technicians, piano vendors, project files). The notes say which.
- **Stored files** have both a bytes column (`BYTEA`) and an `s3_key`, plus `content_sha256`. Either or both
  copies may be present. All reads go through `file_store.read_bytes()`.
- **No `pm_*` text in logs.** Projects tables are private to each project's members. See CLAUDE.md
  → Projects module.

## Contents

- [Accounts, sessions, settings & system](#accounts-sessions-settings--system) (27 tables): [`active_sessions`](#active_sessions), [`app_sessions`](#app_sessions), [`app_settings`](#app_settings), [`audit_log`](#audit_log), [`cluster_instances`](#cluster_instances), [`ended_sessions`](#ended_sessions), [`gateway_otp_codes`](#gateway_otp_codes), [`maintenance_notices`](#maintenance_notices), [`notifications`](#notifications), [`password_reset_tokens`](#password_reset_tokens), [`perf_hourly_stats`](#perf_hourly_stats), [`perf_page_stats`](#perf_page_stats), [`perf_request_log`](#perf_request_log), [`perf_slow_queries`](#perf_slow_queries), [`rate_limits`](#rate_limits), [`saved_reports`](#saved_reports), [`saved_report_emails`](#saved_report_emails), [`saved_report_email_log`](#saved_report_email_log), [`session_handoffs`](#session_handoffs), [`site_message_dismissals`](#site_message_dismissals), [`site_message_views`](#site_message_views), [`site_messages`](#site_messages), [`user_clients`](#user_clients), [`user_notify_prefs`](#user_notify_prefs), [`user_pending_registration`](#user_pending_registration), [`user_presence`](#user_presence), [`users`](#users)
- [Shows, advance forms, schedules & paperwork](#shows-advance-forms-schedules--paperwork) (30 tables): [`advance_data`](#advance_data), [`advance_reads`](#advance_reads), [`arts_group_contacts`](#arts_group_contacts), [`arts_groups`](#arts_groups), [`comment_versions`](#comment_versions), [`contacts`](#contacts), [`estimate_documents`](#estimate_documents), [`export_log`](#export_log), [`field_alert_state`](#field_alert_state), [`form_fields`](#form_fields), [`form_history`](#form_history), [`form_sections`](#form_sections), [`pdf_submissions`](#pdf_submissions), [`pdf_templates`](#pdf_templates), [`post_show_notes`](#post_show_notes), [`schedule_meta`](#schedule_meta), [`schedule_meta_fields`](#schedule_meta_fields), [`schedule_rows`](#schedule_rows), [`schedule_template_rows`](#schedule_template_rows), [`schedule_templates`](#schedule_templates), [`security_signin_names`](#security_signin_names), [`show_attachments`](#show_attachments), [`show_budgets`](#show_budgets), [`show_comments`](#show_comments), [`show_estimate_lines`](#show_estimate_lines), [`show_estimates`](#show_estimates), [`show_performances`](#show_performances), [`shows`](#shows), [`venue_colors`](#venue_colors), [`venue_logos`](#venue_logos)
- [Labor: technicians, positions, requests & settlement](#labor-technicians-positions-requests--settlement) (18 tables): [`crew_members`](#crew_members), [`crew_qualifications`](#crew_qualifications), [`estimate_labor_blocks`](#estimate_labor_blocks), [`job_positions`](#job_positions), [`labor_billable_items`](#labor_billable_items), [`labor_preset_rows`](#labor_preset_rows), [`labor_presets`](#labor_presets), [`labor_requests`](#labor_requests), [`overhead_labor_groups`](#overhead_labor_groups), [`overhead_labor_requests`](#overhead_labor_requests), [`overhead_labor_templates`](#overhead_labor_templates), [`overhead_projects`](#overhead_projects), [`pay_rate_levels`](#pay_rate_levels), [`position_categories`](#position_categories), [`post_show_labor`](#post_show_labor), [`show_external_labor`](#show_external_labor), [`show_labor_billable_items`](#show_labor_billable_items), [`show_labor_days`](#show_labor_days)
- [Assets (gear) & piano tuning](#assets-gear--piano-tuning) (14 tables): [`asset_categories`](#asset_categories), [`asset_company_rates`](#asset_company_rates), [`asset_dashboards`](#asset_dashboards), [`asset_items`](#asset_items), [`asset_logs`](#asset_logs), [`asset_maintenance`](#asset_maintenance), [`asset_type_system_members`](#asset_type_system_members), [`asset_types`](#asset_types), [`fire_watches`](#fire_watches), [`piano_tunings`](#piano_tunings), [`piano_vendors`](#piano_vendors), [`show_assets`](#show_assets), [`show_external_rentals`](#show_external_rentals), [`warehouse_locations`](#warehouse_locations)
- [E-mail, file storage, integrations, AI, guest comments & Inbox](#e-mail-file-storage-integrations-ai-guest-comments--inbox) (23 tables): [`ai_chat_messages`](#ai_chat_messages), [`ai_jobs`](#ai_jobs), [`ai_sessions`](#ai_sessions), [`ai_weekly_email_log`](#ai_weekly_email_log), [`chat_messages`](#chat_messages), [`chat_participants`](#chat_participants), [`chat_threads`](#chat_threads), [`email_message_attachments`](#email_message_attachments), [`email_messages`](#email_messages), [`email_outbox_log`](#email_outbox_log), [`email_send_errors`](#email_send_errors), [`email_send_log`](#email_send_log), [`file_migration_runs`](#file_migration_runs), [`guest_comment_discards`](#guest_comment_discards), [`guest_comments`](#guest_comments), [`guest_survey_imports`](#guest_survey_imports), [`guest_venue_map`](#guest_venue_map), [`prism_events`](#prism_events), [`prism_sync_log`](#prism_sync_log), [`prism_venues`](#prism_venues), [`security_rundown_log`](#security_rundown_log), [`spot_captures`](#spot_captures), [`spot_venue_monitors`](#spot_venue_monitors)
- [Projects module (`pm_*`)](#projects-module-pm_) (29 tables): [`pm_access`](#pm_access), [`pm_activity`](#pm_activity), [`pm_budget_categories`](#pm_budget_categories), [`pm_budget_history`](#pm_budget_history), [`pm_budget_limit_history`](#pm_budget_limit_history), [`pm_budget_lines`](#pm_budget_lines), [`pm_budget_sources`](#pm_budget_sources), [`pm_budget_worksheet_rows`](#pm_budget_worksheet_rows), [`pm_comments`](#pm_comments), [`pm_contacts`](#pm_contacts), [`pm_file_versions`](#pm_file_versions), [`pm_files`](#pm_files), [`pm_markers`](#pm_markers), [`pm_meeting_agenda`](#pm_meeting_agenda), [`pm_meeting_attendees`](#pm_meeting_attendees), [`pm_meeting_series`](#pm_meeting_series), [`pm_meetings`](#pm_meetings), [`pm_members`](#pm_members), [`pm_note_versions`](#pm_note_versions), [`pm_notes`](#pm_notes), [`pm_projects`](#pm_projects), [`pm_shows`](#pm_shows), [`pm_task_alerts`](#pm_task_alerts), [`pm_task_assignees`](#pm_task_assignees), [`pm_task_deps`](#pm_task_deps), [`pm_task_groups`](#pm_task_groups), [`pm_tasks`](#pm_tasks), [`pm_team_members`](#pm_team_members), [`pm_teams`](#pm_teams)

## Accounts, sessions, settings & system

Users and login state (mostly the SHARED schema), app settings, site messages, notifications, audit, cluster heartbeat, the gateway sign-in codes and the Performance stats.

### `active_sessions`

*Schema:* app

Live presence on show pages: one row per user per show, upserted by the 2 s advance sync poll and the 15 s heartbeat via `_upsert_active_session()`. Drives the 'who's here' chips and per-field typing indicators. Rows idle over 3 minutes are pruned (3.88.0, was 60 s; readers show the last 45 s, Who's Online up to 5 min).

| Column | Type | Notes |
|---|---|---|
| `user_id` | INTEGER PK, → users.id (CASCADE) | User on the show page. |
| `show_id` | INTEGER PK, → shows.id (CASCADE) | Show being viewed. |
| `tab` | TEXT, NOT NULL, default `'advance'` | Show tab the user is on (e.g. 'advance', 'schedule'); clamped to 40 chars. |
| `focused_field` | TEXT | Advance field key the user has focused; NULL = none. Clamped to 80 chars. |
| `last_seen` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last poll/heartbeat (DB clock). |
| `activity` | TEXT | (3.88.0) What the browser reported with that poll, for Settings → Who's Online: `typing` (a key / edit in a field within ~10 s), `active` (mouse / key / scroll / touch within 60 s, window focused), `idle` (window focused, no input for 60 s+), `away` (tab hidden or another window focused). NULL = a page loaded before 3.88.0. A state only — never key presses or field contents. |
| `idle_secs` | INTEGER | (3.88.0) Seconds since the last input in that tab, clamped 0–86400; NULL = not reported. |

*Keys / constraints:* `PRIMARY KEY (user_id, show_id)`

### `app_access`

*Schema:* **shared** (cross-app)

Who may use which connected app: one row = this user may use this app (3.110.0). Written ONLY by 321Theater (Settings → Connected Apps, Users → Edit; `connected_apps.py`, audit USER_APP_ACCESS). The other apps never read it directly: they read the view `app_access_check`. A row alone is not enough, the account also needs is_app_user or is_app_admin. Never used for any 321Theater permission. Restore-blocked in DB Snapshots.

The view **`app_access_check`** (shared schema, `init_db._ACCESS_VIEW_SQL`, versioned by its COMMENT, `_ACCESS_VIEW_VERSION`) has one row per app × user: `app_key`, `user_id`, `can_access` (1 / 0), `is_admin` (1 only when can_access = 1 and users.is_app_admin = 1), `reason` ('locked' \| 'pending' \| 'not_app_user' \| 'no_access' \| 'ok', first match), `must_change_password`. It is a contract with other apps (APP_ACCESS_GUIDE.md): columns may only be added at the end.

| Column | Type | Notes |
|---|---|---|
| `app_key` | TEXT, NOT NULL, → app_registry.app_key (CASCADE) | The app. Removing the app removes all its rows. |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | The user who may use it. |
| `granted_by` | INTEGER, → users.id (SET NULL) | Admin who gave the access. |
| `granted_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When (DB clock). |

*Keys / constraints:* `PRIMARY KEY (app_key, user_id)`; index `idx_app_access_user (user_id)`

### `app_registry`

*Schema:* **shared** (cross-app)

The other apps on this user directory (3.110.0). Each app upserts ITS OWN row when it starts; 321Theater never adds or edits one, an admin can only remove it (audit CONNECTED_APP_REMOVE). Every text here comes from the other app: untrusted on output. 321Theater has no row. Restore-blocked in DB Snapshots.

| Column | Type | Notes |
|---|---|---|
| `app_key` | TEXT PK | Permanent id, CHECK `^[a-z][a-z0-9_-]{1,39}$`. |
| `name` | TEXT, NOT NULL | Name shown to admins, CHECK 1–80 characters. |
| `description` | TEXT, NOT NULL, default `''` | One sentence, ≤ 300. |
| `url` | TEXT, NOT NULL, default `''` | Address of the app, ≤ 300; linked only when http(s). |
| `version` | TEXT, NOT NULL, default `''` | The app's own version, ≤ 40. |
| `registered_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | First registration (DB clock). |
| `last_seen_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last start of the app (DB clock). |

### `app_sessions`

*Schema:* **shared** (cross-app)

Server-side Flask sessions (shared schema, so one sign-in can cover every instance/app on the DB). The cookie carries only the random sid; the row holds the session dict. Sessions slide: an active session's expires_at is pushed out (12 h) on save. Expired rows are deleted when presented and swept hourly by the leader-gated maintenance job (SESSION_HARVEST).

| Column | Type | Notes |
|---|---|---|
| `sid` | TEXT PK | Random 256-bit session id (the cookie value). |
| `user_id` | INTEGER, → users.id (CASCADE) | Signed-in user; NULL for an anonymous session. |
| `data` | TEXT, NOT NULL, default `'{}'` | JSON of the Flask session dict (user id, role flags, view-as, etc.). Linked apps write it too, so 321Theater never uses a permission from here: it writes them from `users` on every request (3.117.2). `_321t_auth` = {uid, at}: bookkeeping only (who, and when the session was last extended). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was first written (DB clock). |
| `last_seen` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last time the session was saved (DB clock). |
| `expires_at` | TIMESTAMP, NOT NULL | Expiry, stamped from Python UTC (utcnow + lifetime); compared with utcnow. |

### `app_settings`

*Schema:* **shared** (cross-app)

Key/value store of app-wide settings edited in Settings (SMTP, modules `module_<key>_enabled`, syslog, AI, readiness knobs, logos, one-time migration markers...). Lives in the shared schema, so every server sharing the DB sees the same values; per-machine config belongs in `.env` instead. Read via `get_app_setting()`, which returns the caller's default on a DB outage.

| Column | Type | Notes |
|---|---|---|
| `key` | TEXT PK | Setting name (e.g. `pdf_email_send_hour`, `module_spot_enabled`; `module_estimates_testers` = JSON list of the user ids that may see Show Estimates & Budgets while it is in test, missing = nobody). |
| `value` | TEXT, default `''` | Setting value as text ('1'/'0' for switches, JSON for lists, data-URL for logos). |

### `audit_log`

*Schema:* app

Append-only audit trail of user actions (Settings → Audit Log), written by `log_audit()` / `log_audit_change()` / `log_audit_save()` (3.94.0: field-level old → new for edits) which never raise. Indexes on (entity_type, entity_id) — "Labor request #N" history — and (show_id, timestamp). Kept forever (no trim). Snapshots enable Undo for actions listed in `_UNDO_ACTIONS`; an undo stamps the undone_* columns and writes its own row. Inspect-only in DB Snapshots (never restored); no project-module text is ever written here.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `timestamp` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the action happened (DB clock). |
| `user_id` | INTEGER, → users.id (SET NULL) | Acting user; NULL for jobs or deleted users. |
| `username` | TEXT, NOT NULL, default `''` | Acting username at the time (kept after user deletion); `system` for a scheduled job / background thread (3.94.0 — such rows used to be dropped). |
| `action` | TEXT, NOT NULL | Action code, e.g. SHOW_CREATE, FORM_SAVE, USER_APPROVED, ASSET_AVAILABILITY_OVERRIDE. |
| `entity_type` | TEXT, NOT NULL | Kind of record affected (e.g. 'show', 'user', 'maintenance_notice'). |
| `entity_id` | TEXT | Id of the affected record, as text. |
| `show_id` | INTEGER (no FK since 3.94.0) | Related show; NULL if none. Kept after the show is deleted or merged away (the old ON DELETE SET NULL detached a deleted show's whole history). |
| `show_name` | TEXT | (3.94.0) The show's name when the row was written (stamped by `log_audit`), so a deleted show's rows stay readable; NULL = no show. Backfilled once for rows linked to a show. |
| `before_json` | TEXT | JSON before the change (BYTEA columns omitted); used by Undo. An edit logged by `log_audit_save` (3.94.0) holds ONLY the changed fields' old values, so an update Undo restores just those; creates hold nothing, deletes the whole row. |
| `after_json` | TEXT | JSON after the change — for `log_audit_save` edits the changed fields' new values only. |
| `ip_address` | TEXT | Client IP of the request. |
| `detail` | TEXT | Free-text summary of the action. |
| `no_change` | INTEGER, NOT NULL, default `0` | (3.94.0) 1 = a save that changed nothing (logged so "I saved it" can be checked); before/after are NULL then. 0 = an ordinary row. |
| `undone_at` | TIMESTAMP | When this action was undone (DB clock); NULL = not undone. |
| `undone_by` | INTEGER, → users.id (SET NULL) | User who undid it. |
| `undone_by_log_id` | INTEGER, → audit_log.id (SET NULL) | Audit row recording the undo. |

### `cluster_instances`

*Schema:* app

Cluster heartbeat: one row per running app worker process (each Gunicorn worker is its own instance), upserted every ~10 s. Peers are rows seen within the peer timeout; the leader (lowest IP, then instance_id) runs leader-gated jobs. Graceful exit deletes the row; stale rows are simply ignored. TEST_MODE servers never write a row.

| Column | Type | Notes |
|---|---|---|
| `instance_id` | TEXT PK | UUID generated once per worker process. |
| `ip` | TEXT, NOT NULL | Server's local IP (used for leader election ordering). |
| `hostname` | TEXT | Server hostname. |
| `port` | INTEGER | App port (app_setting app_port, default 5400). |
| `app_version` | TEXT | APP_VERSION of the running code. |
| `started_at` | TIMESTAMP | When this worker process started (Python UTC). |
| `last_seen` | TIMESTAMP, NOT NULL | Last heartbeat (Python UTC). |
| `ai_state` | TEXT | JSON of this worker's last Ollama / AI-node probe (run/has/model flags, lrun/lhas, nrun/nhas...); NULL before a probe. |
| `ai_checked_at` | TIMESTAMP | When ai_state was probed (Python UTC). |
| `public_url` | TEXT | This server's CLUSTER_SELF_URL, used by 'Switch server' hand-off; NULL if unset. |

### `ended_sessions`

*Schema:* app

Ids of the sessions that 321Theater ended (sign-out, new password, lock, changed permissions; 3.117.2). `app_sessions` is shared: a linked app that saves such a session later can put its row back. A session whose id is here is refused and its row is deleted (syslog SESSION_REVIVED). Hourly maintenance deletes rows after 90 days.

| Column | Type | Notes |
|---|---|---|
| `sid_hash` | TEXT PK | SHA-256 of the session id (the id itself is not stored). |
| `ended_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When 321Theater ended it (DB clock). |

### `gateway_otp_codes`

*Schema:* app

One-time email sign-in codes for the public VPS gateway pre-auth, issued via the internal `/internal/gateway/otp/request` API. Keyed by email (no FK: users.email isn't unique). Codes last 10 minutes, allow 5 guesses, are rate-limited per email and IP, and rows older than a day are deleted on each request.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `email` | TEXT, NOT NULL | Lower-cased email the code was sent to. |
| `code_hash` | TEXT, NOT NULL | Password hash of the 6-digit code (code never stored). |
| `client_ip` | TEXT, default `''` | Requesting client IP as reported by the gateway; used for per-IP rate limits. |
| `expires_at` | TIMESTAMP, NOT NULL | Expiry (Python UTC; 10 minutes after issue). |
| `attempts` | INTEGER, default `0` | Guesses consumed (max 5, counted before comparing). |
| `used` | INTEGER, default `0` | 1 = redeemed, burned or superseded by a newer code. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When issued (Python UTC, set explicitly by the request route). |

### `maintenance_notices`

*Schema:* app

Maintenance announcements (Settings → Messages, admin): an email to audience groups (optionally high priority) plus an optional site_messages banner, later closed out with a 'work completed' email and 24 h banner. Banners are ordinary site_messages rows linked here (SET NULL if deleted). Sends are synchronous admin actions, BCC'd in batches.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Notice id. |
| `title` | TEXT, NOT NULL, default `''` | Notice title. |
| `body_html` | TEXT, NOT NULL, default `''` | Notice body (sanitized HTML) used in email and banner. |
| `window_start` | TIMESTAMP | Maintenance window start (local wall-clock from a datetime-local input). |
| `window_end` | TIMESTAMP | Maintenance window end (local wall-clock). |
| `audience` | TEXT, NOT NULL, default `'[]'` | JSON list of groups to email ('admin', 'staff', 'user', 'viewer'). |
| `extra_recipients` | TEXT, NOT NULL, default `''` | Additional email addresses, free text (comma/semicolon/space separated). |
| `email_subject` | TEXT, NOT NULL, default `''` | Notice email subject; blank = 'Scheduled Maintenance: <title>'. |
| `high_priority` | INTEGER, default `1` | 1 = send the notice email with high-priority headers. |
| `message_id` | INTEGER, → site_messages.id (SET NULL) | The maintenance banner this notice posted; NULL if none or deleted. |
| `notice_sent_at` | TIMESTAMP | When the notice email was last sent (DB clock). |
| `notice_sent_by` | INTEGER, → users.id (SET NULL) | Admin who sent it. |
| `notice_sent_count` | INTEGER, default `0` | Recipients the notice email was delivered to. |
| `notice_send_error` | TEXT, NOT NULL, default `''` | Joined send errors from the last notice send ('' = none). |
| `completed_at` | TIMESTAMP | When marked complete (DB clock); NULL = still open. |
| `completed_by` | INTEGER, → users.id (SET NULL) | Admin who marked it complete. |
| `completion_subject` | TEXT, NOT NULL, default `''` | Completion email subject. |
| `completion_body_html` | TEXT, NOT NULL, default `''` | Completion email/banner body (sanitized HTML). |
| `completion_audience` | TEXT, NOT NULL, default `'[]'` | JSON list of groups for the completion email. |
| `completion_extra_recipients` | TEXT, NOT NULL, default `''` | Additional addresses for the completion email. |
| `completion_high_priority` | INTEGER, default `1` | 1 = completion email sent high priority. |
| `completion_message_id` | INTEGER, → site_messages.id (SET NULL) | The 24 h 'complete' banner; NULL if none or deleted. |
| `completion_sent_at` | TIMESTAMP | When the completion email was sent (DB clock). |
| `completion_sent_count` | INTEGER, default `0` | Recipients the completion email was delivered to. |
| `completion_send_error` | TEXT, NOT NULL, default `''` | Joined send errors from the completion send. |
| `created_by` | INTEGER, → users.id (SET NULL) | Admin who created the notice. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last edited (DB clock). |

### `notifications`

*Schema:* app

In-app notifications (the bell / Inbox Notifications tab), one row per recipient. Written via `create_notification()` / `notify_users()`; with a coalesce key an unread row of the same kind + show + key is refreshed instead of stacking. Mentions and project notices are withdrawn/corrected when no longer true. user_id has no FK (users is in the shared schema).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `user_id` | INTEGER, NOT NULL | Recipient user id. |
| `kind` | TEXT, NOT NULL, default `'system'` | Source, e.g. 'system' \| 'field_alert' \| 'no_labor_alert' \| 'asset_approval' \| 'piano_tuning' \| 'fire_watch' \| 'mention' \| 'report_shared' \| 'project' \| 'tentative_stale' (admins: a draft show idle `stale_tentative_days`; field_key 'tentative_stale'; marked read once the draft is no longer an active draft). |
| `title` | TEXT, NOT NULL | Headline shown in the list. |
| `body` | TEXT, default `''` | Detail text. |
| `link_url` | TEXT | Relative app path the notification opens; NULL = no link. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Related show; NULL if none or the show was deleted. |
| `field_key` | TEXT | Advance field key for field alerts, else the coalesce key (e.g. 'asset_approval', 'piano:<id>', 'fire:<id>', 'comment:<id>', 'pm:<pid>:a:<uid>'). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created or last coalesced/refreshed (DB clock). |
| `read_at` | TIMESTAMP | When the user read it (DB clock); NULL = unread. |
| `emailed_at` | TIMESTAMP | When included in an inbox email (mentions, project tasks); NULL = not emailed. Stamped before sending. |

### `password_reset_tokens`

*Schema:* **shared** (cross-app)

One row per 'forgot password' link emailed to a user. Requesting a new link marks the user's older unused tokens used; the reset page accepts only an unused, unexpired token and marks it used. A password change, an admin reset or a lock of the account marks the waiting ones used too (3.110.1).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | Account being reset. |
| `token` | TEXT, NOT NULL | Random URL-safe token carried in the emailed link. |
| `expires_at` | TIMESTAMP, NOT NULL | Expiry (Python UTC; 2 hours after issue). |
| `used` | INTEGER, default `0` | 1 = token spent, superseded by a newer request, or cancelled by a password change / admin reset / lock. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the token was issued (DB clock). |

*Keys / constraints:* `UNIQUE (token)`

### `perf_hourly_stats`

*Schema:* app

Per-hour, per-endpoint request timing rollups (3.14.0) for Settings → Performance's day/hour view. Each worker flushes its in-memory buffer about once a minute with an additive upsert (counters add, min/max merge), then rolls up into perf_page_stats. Kept 90 days (hourly maintenance).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `stat_date` | DATE, NOT NULL | Day (app server local date). |
| `stat_hour` | INTEGER, NOT NULL | Hour of day 0–23 (app server local time). |
| `endpoint` | TEXT, NOT NULL | Flask endpoint name. |
| `request_count` | INTEGER, NOT NULL, default `0` | Requests in this hour. |
| `total_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Summed wall time of those requests (ms). |
| `min_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Fastest request (ms). |
| `max_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Slowest request (ms). |
| `db_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Summed DB query time (ms). |
| `db_query_count` | INTEGER, NOT NULL, default `0` | Total DB queries run. |
| `db_max_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Slowest single DB query (ms). |

*Keys / constraints:* `UNIQUE (stat_date, stat_hour, endpoint)`

### `perf_page_stats`

*Schema:* app

Per-day, per-endpoint request timing rollups for Settings → Performance, merged additively by every worker's flush so concurrent writers never clobber. Background-job queries and the private module's endpoints are not recorded. Kept 3 years.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `stat_date` | DATE, NOT NULL | Day (app server local date). |
| `endpoint` | TEXT, NOT NULL | Flask endpoint name. |
| `request_count` | INTEGER, NOT NULL, default `0` | Requests that day. |
| `total_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Summed wall time (ms). |
| `min_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Fastest request (ms). |
| `max_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Slowest request (ms). |
| `db_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Summed DB query time (ms). |
| `db_query_count` | INTEGER, NOT NULL, default `0` | Total DB queries run. |
| `db_max_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Slowest single DB query (ms). |
| `slow_sql` | TEXT, default `''` | SQL snippet of the slowest query seen that day. |
| `slow_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Duration of that slowest query (ms). |
| `slow_path` | TEXT, default `''` | Request path where the slowest query ran. |
| `slow_at` | TIMESTAMP | When the slowest query ran (app server local time). |

*Keys / constraints:* `UNIQUE (stat_date, endpoint)`

### `perf_request_log`

*Schema:* app

Live request feed (3.14.0): individual requests captured ONLY while an admin has Settings → Performance → Live open (app_setting `perf_live_until`, a short TTL). Workers batch-write at most every 2 s; the feed/control endpoints themselves are skipped. Kept 2 days.

| Column | Type | Notes |
|---|---|---|
| `id` | BIGSERIAL PK | Row id. |
| `occurred_at` | TIMESTAMP, NOT NULL | When the request finished (app server local time). |
| `endpoint` | TEXT, default `''` | Flask endpoint name. |
| `method` | TEXT, default `''` | HTTP method. |
| `path` | TEXT, default `''` | Request path. |
| `status` | INTEGER, default `0` | HTTP status code. |
| `total_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Wall time (ms). |
| `db_ms` | DOUBLE PRECISION, NOT NULL, default `0` | DB time (ms). |
| `db_queries` | INTEGER, NOT NULL, default `0` | Number of DB queries. |
| `username` | TEXT, default `''` | Signed-in username ('' if none). |
| `worker` | TEXT, default `''` | Serving worker as '<hostname>:<pid>'. |

### `perf_slow_queries`

*Schema:* app

Individual DB queries at or above `perf_slow_query_ms` (default 100 ms) during requests, buffered per worker (≤ 10 per request) and flushed about once a minute. SQL naming the private module's tables is never kept. Kept 90 days.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `occurred_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the request finished (app server local time). |
| `endpoint` | TEXT, default `''` | Flask endpoint name. |
| `path` | TEXT, default `''` | Request path. |
| `duration_ms` | DOUBLE PRECISION, NOT NULL, default `0` | Query duration (ms). |
| `sql_text` | TEXT, default `''` | SQL snippet (truncated). |

### `rate_limits`

*Schema:* app

Counters of the sign-in rate limits (login, register, forgot password, server hand-off; `rate_store.py`). One count for all workers and servers. The hourly maintenance deletes expired rows. A snapshot restore never writes this table.

| Column | Type | Notes |
|---|---|---|
| `key` | TEXT PK | Flask-Limiter's key: client IP + endpoint + the limit. |
| `hits` | INTEGER, NOT NULL, default 0 | Requests counted in the current window. Starts again at the first request after `expires_at`. |
| `expires_at` | TIMESTAMPTZ, NOT NULL | End of the current window (DB clock). |

### `saved_reports`

*Schema:* app

Saved Reports views (3.48.0): a Reports tab plus its filters kept under a name by one user (≤ 100 own rows). Stores filter data only, never results; `view_json` is always cleaned by `_saved_report_clean_view`. Sending a report copies it as a separate row in each recipient's list, so the sender's later edits/deletes don't affect it.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | Owner of this saved view (the recipient for sent copies). |
| `name` | TEXT, NOT NULL | User-chosen name. |
| `tab` | TEXT, NOT NULL | Reports tab key from `_SAVED_RPT_TABS` (e.g. 'overview', 'labor', 'rentals', 'sound'). |
| `view_json` | TEXT, NOT NULL, default `'{}'` | JSON {tab, preset, params, show_text}: filters only; a named date preset is resolved when opened. |
| `sent_by` | INTEGER | User id who sent this copy; NULL = the user's own report. |
| `sent_by_name` | TEXT, default `''` | Sender's name at send time. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When saved/received (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |

### `saved_report_emails`

*Schema:* app

Weekly e-mail schedule of a saved report (3.107.0, `report_emails.py`). One row per report that ever had one; set by the report's owner.

| Column | Type | Notes |
|---|---|---|
| `report_id` | INTEGER PK, → saved_reports.id (CASCADE) | The saved report. |
| `enabled` | INTEGER, NOT NULL, default 0 | 1 = send each week. |
| `weekday` | INTEGER, NOT NULL, default 0 | 0 = Monday … 6 = Sunday. |
| `send_time` | TEXT, NOT NULL, default `'07:00'` | 'HH:MM', app server local time. |
| `recipients` | TEXT, NOT NULL, default `'[]'` | JSON list of user ids (≤ 25). Access and address are read again at each send. |
| `skip_empty` | INTEGER, NOT NULL, default 0 | 1 = no e-mail when the report has no rows. |
| `since` | TIMESTAMP | When the schedule was turned on or its day / time changed (Python clock). A send time before it is never acted on. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |

### `saved_report_email_log`

*Schema:* app

One row per report, send date and person (3.107.0): the claim that stops a double send, and the result shown in the Saved reports dialog. Rows older than 400 days are deleted by the hourly maintenance.

| Column | Type | Notes |
|---|---|---|
| `report_id` | INTEGER, NOT NULL, PK part, → saved_reports.id (CASCADE) | The saved report. |
| `send_date` | DATE, NOT NULL, PK part | The scheduled day. |
| `user_id` | INTEGER, NOT NULL, PK part, → users.id (CASCADE) | The recipient. |
| `status` | TEXT, NOT NULL | 'sending' (claimed; never retried), 'sent', 'failed' (retried, ≤ 3 attempts), 'stopped' (the mail server did not confirm; never retried), 'skipped' (no access, no address, no rows). |
| `attempts` | INTEGER, NOT NULL, default 1 | Claims taken. |
| `message` | TEXT | Reason when not sent. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |

### `session_handoffs`

*Schema:* app

'Switch server' hand-off tokens (3.56.0): one row per click moving a signed-in browser to another instance with the same session. Only the SHA-256 of the token is stored; it lives 120 s (DB clock), is redeemable once, only on the target server and from the same client IP, after a 'Continue as …' confirm. Hourly maintenance deletes rows a day past expiry.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `token_hash` | TEXT, NOT NULL | SHA-256 of the one-time token (the token itself is never stored or logged). |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | User being handed off. |
| `sid` | TEXT, NOT NULL | Session id to adopt on the target server. |
| `target_url` | TEXT, NOT NULL | Public URL of the target instance (from cluster_instances.public_url). |
| `from_url` | TEXT, default `''` | This instance's CLUSTER_SELF_URL ('' if unset). |
| `next_path` | TEXT, default `'/'` | Local path to land on after redeeming (validated by `_safe_local_path`). |
| `requester_ip` | TEXT, default `''` | Client IP that started the hand-off; redeem must match. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When issued (DB clock). |
| `expires_at` | TIMESTAMP, NOT NULL | NOW() + 120 s at issue (DB clock). |
| `used_at` | TIMESTAMP | When redeemed or cancelled (DB clock); NULL = still unspent. |
| `used_ip` | TEXT, default `''` | Client IP that redeemed/spent the token. |

*Keys / constraints:* `UNIQUE (token_hash)`

### `site_message_dismissals`

*Schema:* **shared** (cross-app)

Records that a user dismissed a site message so it is no longer shown to them. Inserted by the dismiss endpoint (ON CONFLICT DO NOTHING); cascades away with the message or user. Also listed in the admin read-receipt report.

| Column | Type | Notes |
|---|---|---|
| `message_id` | INTEGER PK, → site_messages.id (CASCADE) | Dismissed message. |
| `user_id` | INTEGER PK, → users.id (CASCADE) | User who dismissed it. |
| `dismissed_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When dismissed (DB clock). |

*Keys / constraints:* `PRIMARY KEY (message_id, user_id)`

### `site_message_views`

*Schema:* **shared** (cross-app)

First time each user was served each site message as a banner (written by GET /api/messages, first-seen wins). Feeds the seen counts and the admin read-receipt report in Settings → Messages.

| Column | Type | Notes |
|---|---|---|
| `message_id` | INTEGER PK, → site_messages.id (CASCADE) | Message shown. |
| `user_id` | INTEGER PK, → users.id (CASCADE) | User it was shown to. |
| `seen_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | First time it was delivered to that user (DB clock). |

*Keys / constraints:* `PRIMARY KEY (message_id, user_id)`

### `site_messages`

*Schema:* **shared** (cross-app)

Site-wide banners (MOTD / maintenance / alert) managed in Settings → Messages; shared schema, so sister apps may read/write it (body HTML is re-sanitized on output). Maintenance notices post their banners here. Shown when active, past scheduled_for and before expires_at, filtered by audience group; only audience-NULL messages may appear on the sign-in page.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Message id. |
| `title` | TEXT, NOT NULL, default `''` | Banner title. |
| `body_html` | TEXT, NOT NULL, default `''` | Banner body (sanitized HTML). |
| `msg_type` | TEXT, NOT NULL, default `'motd'` | 'motd' \| 'maintenance' \| 'alert' (controls styling). |
| `is_active` | INTEGER, default `1` | 1 = message is live; 0 = turned off. |
| `show_on_login` | INTEGER, default `0` | 1 = also shown on the sign-in page; forced to 0 unless audience is NULL. |
| `dismissible_by` | TEXT, default `'user'` | 'user' = any viewer may dismiss it; 'admin' = only admins can dismiss. |
| `expires_at` | TIMESTAMP | Stop showing after this local wall-clock time; NULL = never expires. |
| `scheduled_for` | TIMESTAMP | Start showing at this local wall-clock time; NULL = immediately. |
| `created_by` | INTEGER, → users.id (SET NULL) | Admin who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `audience` | TEXT | JSON list of groups ('admin', 'staff', 'user', 'viewer'); NULL = everyone (all four groups are stored as NULL). |

### `user_clients`

*Schema:* app

Browsers/devices each user signs in from (3.33.0), for troubleshooting only (Settings → Users → Devices). Written only by the base.html beacon POST /api/client-info (at most once per browser per 6 h); one row per user × UA hash × screen size. Rows unused for 180 days are trimmed hourly. Never gates behavior.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | Account using this browser. |
| `ua_hash` | TEXT, NOT NULL | First 16 hex chars of SHA-1 of the User-Agent. |
| `user_agent` | TEXT, default `''` | Raw User-Agent header (≤ 500 chars). |
| `browser` | TEXT, default `''` | Browser parsed from the UA by `_parse_ua()`. |
| `os` | TEXT, default `''` | Operating system parsed from the UA (e.g. 'macOS 10.15', 'iOS 17.2'). |
| `device` | TEXT, default `''` | Device class: 'desktop' \| 'phone' \| 'tablet'. |
| `screen_w` | INTEGER, default `0` | Screen width in CSS px. |
| `screen_h` | INTEGER, default `0` | Screen height in CSS px. |
| `viewport_w` | INTEGER, default `0` | Browser viewport width at last report (CSS px). |
| `viewport_h` | INTEGER, default `0` | Browser viewport height at last report (CSS px). |
| `dpr` | DOUBLE PRECISION, default `1` | Device pixel ratio (0.25–8). |
| `touch` | INTEGER, default `0` | 1 = touch-capable device. |
| `view_mode` | TEXT, default `''` | Site mode served: 'mobile' \| 'desktop'. |
| `lang` | TEXT, default `''` | Browser language (e.g. 'en-US'). |
| `tz` | TEXT, default `''` | Browser IANA time zone. |
| `first_seen` | TIMESTAMP, default `CURRENT_TIMESTAMP` | First report (DB clock). |
| `last_seen` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Most recent report (DB clock); drives the 180-day trim. |
| `hits` | INTEGER, default `1` | Number of reports merged into this row. |

*Keys / constraints:* `UNIQUE (user_id, ua_hash, screen_w, screen_h)`

### `user_notify_prefs`

*Schema:* app

Per-user email switches for the inbox (My Account → Email notifications, /account/notify-prefs). A missing row means every switch is on. Read by the leader-gated `run_inbox_emails` job. 321Theater's own table, kept off the shared users table.

| Column | Type | Notes |
|---|---|---|
| `user_id` | INTEGER PK, → users.id (CASCADE) | Account these preferences belong to. |
| `email_messages` | INTEGER, default `1` | 1 = email about chat messages left unread. |
| `email_mentions` | INTEGER, default `1` | 1 = email about unread @mentions. |
| `email_reminders` | INTEGER, default `1` | 1 = email when a message reminder comes due. |
| `email_tasks` | INTEGER, default `1` | 1 = email about project tasks (Projects module); only shown/accepted for users with module access. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |

### `user_pending_registration`

*Schema:* **shared** (cross-app)

A self-registration awaiting email confirmation and admin approval. Admin approval (Settings → pending registrations) creates the real users row and deletes this one; deny also deletes it, as does an expired confirm link.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `username` | TEXT, NOT NULL | Requested username (unique among pending registrations). |
| `display_name` | TEXT, default `''` | Requested display name. |
| `email` | TEXT, NOT NULL | Email address to confirm. |
| `password_hash` | TEXT, NOT NULL | Hash of the chosen password; copied to users on approval. |
| `confirm_token` | TEXT, NOT NULL | Random token in the confirmation email link. |
| `token_expires` | TIMESTAMP, NOT NULL | Confirm-link expiry (Python UTC; 24 hours after registering). |
| `email_confirmed` | INTEGER, default `0` | 1 = the confirmation link was used. |
| `admin_approved` | INTEGER, default `0` | Always 0 in practice: approval deletes the row; the pending list filters admin_approved = 0. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the registration was submitted (DB clock). |

*Keys / constraints:* `UNIQUE (confirm_token)`; `UNIQUE (username)`

### `user_presence`

*Schema:* app

(3.89.0) Who's Online on EVERY signed-in page: one row per open page load, written only by `POST /api/presence` (app.js `_initPresence`: on load, every 30 s while visible, 60 s in a background tab, and on a visibility change) and marked left by the page's close beacon (`POST /api/presence/leave`). Rows not seen for 10 minutes are pruned (at most once a minute per worker). Read only by Settings → Who's Online and the Update pane's "people online" warning. The ping never slides the sign-in session. A state only — never key presses, field contents or query strings.

| Column | Type | Notes |
|---|---|---|
| `user_id` | INTEGER PK, → users.id (CASCADE) | Signed-in user the page belongs to. |
| `page_key` | TEXT PK, NOT NULL | Random id the browser picks for this page load (8–32 letters / digits); a reload or navigation is a new key. |
| `path` | TEXT, default `''` | URL path of the page (plus only the show page's `?tab=`), clamped to 200 chars. |
| `title` | TEXT, default `''` | The page's document title, clamped to 120 chars. |
| `activity` | TEXT | `typing` / `active` / `idle` / `away`, the same states as `active_sessions.activity`; NULL = not reported. |
| `idle_secs` | INTEGER | Seconds since the last input on that page, clamped 0–86400; NULL = not reported. |
| `server` | TEXT, default `''` | Hostname of the app server that answered the last ping (which server an update / restart would affect). |
| `conn` | TEXT, default `''` | How the ping arrived: `gateway` (public VPS gateway) or `internal` (LAN / direct). |
| `ip` | TEXT, default `''` | Client IP of the last ping, clamped to 64 chars. |
| `started_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When this page load first checked in (DB clock). |
| `last_seen` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last ping (DB clock). |
| `left_at` | TIMESTAMP | When the page's close beacon arrived (DB clock); NULL = still open. A tombstone: a late ping never updates a left row, and readers skip it. |

*Keys / constraints:* `PRIMARY KEY (user_id, page_key)`; index `idx_user_presence_seen (last_seen)`

### `users`

*Schema:* **shared** (cross-app)

One row per sign-in account in the SHARED cross-app user directory (sister apps read the same table). Created by an admin in Settings → Users or by approving a self-registration (user_pending_registration). Accounts are offboarded by locking (is_locked), never by deleting history; 321Theater's own permission flags are role / is_readonly / is_scheduler / is_asset_manager / is_piano_manager / is_document_viewer — never is_app_user / is_app_admin.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | User id; referenced across both schemas (audit, comments, sessions, notifications...). |
| `username` | TEXT, NOT NULL | Unique sign-in name. |
| `password_hash` | TEXT, NOT NULL | Werkzeug password hash. |
| `display_name` | TEXT | Name shown in the UI; also used for @mentions and matching the user's contact. |
| `role` | TEXT, default `'user'` | 'user' \| 'staff' \| 'admin'. Also decides the site-message audience group (viewer flag wins). |
| `theme` | TEXT, default `'dark'` | UI theme: 'dark' \| 'light' \| 'auto' (follows the OS). New accounts get 'auto'. |
| `last_login` | TIMESTAMP | When the user last signed in with a password (DB clock). |
| `last_conn_path` | TEXT, default `''` | How the last connection arrived: 'gateway' (public VPS gateway) or 'internal' (LAN/direct). |
| `last_conn_ip` | TEXT, default `''` | Client IP of the last connection (truncated to 64 chars). |
| `last_conn_at` | TIMESTAMP | When last_conn_path / last_conn_ip were recorded (DB clock). |
| `must_change_password` | INTEGER, default `0` | 1 = user is forced to change password before using the app. Add User sets 1 unless the admin clears the checkbox (3.110.1). |
| `email` | TEXT, default `''` | Email address; used for notifications, password reset and gateway sign-in codes. Not unique. |
| `is_readonly` | INTEGER, default `0` | 1 = read-only account: no writes (admins exempt only from the decorator-based guard). |
| `email_confirmed` | INTEGER, default `1` | 1 = email address confirmed; unconfirmed accounts are skipped as email recipients. |
| `pending_approval` | INTEGER, default `0` | 1 = account awaiting approval: refused sign-in and excluded from recipients/pickers. Not set by this app's code (read only). |
| `is_scheduler` | INTEGER, default `0` | 1 = may use scheduler tools (Labor Scheduler, Job Positions / labor presets, archived technicians). |
| `is_asset_manager` | INTEGER, default `0` | 1 = Asset Manager rights (catalog, asset approvals, availability override); gets gear-change notifications. |
| `is_piano_manager` | INTEGER, default `0` | 1 = Piano Tuning manager (module piano_tuning); gets piano request notifications. |
| `is_fire_watch_manager` | INTEGER, default `0` | 1 = Fire Watch manager (module fire_watch); gets fire watch request notifications. Admins count as managers too. |
| `is_document_viewer` | INTEGER, default `0` | 1 = document viewer: sees only the /viewer document pages (PDFs) for allowed venues / doc types. |
| `viewer_venues` | TEXT | JSON list of venue names a document viewer may see; NULL/empty = all venues. |
| `viewer_doc_types` | TEXT | JSON list of document types a viewer may open ('advance' \| 'schedule' \| 'postnotes'); NULL/empty = all. |
| `viewer_labor_overview` | INTEGER, default `0` | 1 = document viewer may also open the read-only Labor Overview page. |
| `viewer_show_calendar` | INTEGER, default `0` | 1 = document viewer also gets a Show Calendar limited to their allowed venues. |
| `home_layout` | TEXT, default `'columns'` | Shows board layout preference: 'columns' \| 'stacked'. |
| `home_density` | TEXT, default `'normal'` | Shows board card density: 'normal' \| 'slim'. |
| `is_app_user` | INTEGER, default `0` | 1 = a user in each connected app it has access to (`app_access`). Read by the other apps through `app_access_check`; 321Theater only displays/edits it and never gates behavior on it. |
| `is_app_admin` | INTEGER, default `0` | 1 = an administrator in each connected app it has access to (`app_access`); never used for any 321Theater permission. |
| `is_locked` | INTEGER, default `0` | 1 = account locked: sign-in refused and sessions ended on next role refresh; authored data kept. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the account was created (DB clock). |

*Keys / constraints:* `UNIQUE (username)`

## Shows, advance forms, schedules & paperwork

The show itself and everything typed on the show page: advance sheet values and their form definitions, production schedule, post-show notes, comments, files, exported PDFs, contacts and venue branding.

### `advance_data`

*Schema:* app

The Advance Sheet's values: one row per show × form field key (EAV). Written by `save_advance` only for fields whose value actually changed (one unnest upsert), so `updated_at` drives the 2 s `/sync/advance` poll that merges other users' edits. Values outlive retired field definitions.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Owning show. |
| `field_key` | TEXT, NOT NULL | form_fields.field_key the value belongs to (may name a retired field, or a definition-less legacy key). |
| `field_value` | TEXT, default `''` | Stored value as text: multi-select = JSON list, checkbox 'true'/'false', yes/no '-' = unanswered, pdf_form marker '[pdf_form]'. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the value last changed (DB clock); the sync cursor. |

*Keys / constraints:* `UNIQUE (show_id, field_key)`

### `advance_reads`

*Schema:* app

Read receipts for the Advance: one row per show × user recording which advance PDF version the user marked read (POST /shows/<id>/read). Shown in the show's reads list.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show read. |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | User who read it. |
| `version_read` | INTEGER, default `0` | shows.advance_version at the time the user marked it read. |
| `read_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was marked read (DB clock). |

*Keys / constraints:* `UNIQUE (show_id, user_id)`

### `arts_group_contacts`

*Schema:* app

Additional contacts for an arts group, beyond its primary contact.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `arts_group_id` | INTEGER, NOT NULL, → arts_groups.id (CASCADE) | Owning arts group. |
| `name` | TEXT, default `''` | Contact name. |
| `email` | TEXT, default `''` | Contact e-mail. |
| `phone` | TEXT, default `''` | Contact phone. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |

### `arts_groups`

*Schema:* app

The **Performance Companies** list (Settings; its name in the app since 3.117.0, the database and code still say arts group), feeding the arts_group_dropdown advance field (which stores the name), shows.performance_company, company asset rates and reports. New names typed on a show are auto-created (not for tentative shows).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Group id. |
| `name` | TEXT, NOT NULL | Unique group name (case-sensitive UNIQUE; a rename to a name equal to another group's under `_company_key` is refused — Merge instead). Referenced everywhere by NAME, so a rename / merge rewrites every live use via `_arts_group_reassign()`: arts_group_dropdown + `performance_company` advance values, mirroring schedule_meta values, `shows.performance_company`, field_alert_state values, `asset_company_rates.company`, `show_assets.rate_company`. History, exports, audit and saved-report filters keep the old name. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `primary_contact_name` | TEXT, default `''` | Primary contact's name. |
| `primary_contact_email` | TEXT, default `''` | Primary contact's e-mail. |
| `primary_contact_phone` | TEXT, default `''` | Primary contact's phone. |
| `notes` | TEXT, default `''` | Free-text notes. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `is_internal` | INTEGER, default `0` | 1 = an internal group (3.99.0). In Reports the value of in-house gear on its shows is savings, never income, and each show has an Internal mark. 0 / NULL = not internal. A show gets it by name (`_company_key`: advance `performance_company`, else `shows.performance_company`), read live and never stored on the show. It never changes a price or an invoice. |

*Keys / constraints:* `UNIQUE (name)`

### `comment_versions`

*Schema:* app

Prior bodies of an edited show comment: a row is written with the old text each time a comment is edited or restored to an earlier version.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `comment_id` | INTEGER, NOT NULL, → show_comments.id (CASCADE) | Comment the version belongs to. |
| `body` | TEXT, NOT NULL | The comment text before that edit. |
| `edited_by` | INTEGER, → users.id (SET NULL) | User who made the edit that replaced it. |
| `edited_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was replaced (DB clock). |

### `contacts`

*Schema:* app

Staff contact directory (Settings → Contacts): names, titles, departments, phone/e-mail, and which PDF e-mails each receives. Used by contact dropdowns, PM cards, field-change alerts and scheduled PDF e-mails. A contact can be linked to a user account (at most one per user, kept in sync by `_sync_contact_for_user`).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Contact id. |
| `name` | TEXT, NOT NULL | Contact name (also matched by name key for PM / Day PM). |
| `title` | TEXT, default `''` | Job title. |
| `department` | TEXT, default `''` | Department (from the app's DEPARTMENTS list); drives contact_dropdown and alert departments. |
| `phone` | TEXT, default `''` | Phone. |
| `email` | TEXT, default `''` | E-mail address. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `report_recipient` | INTEGER, default `0` | 1 = receives every show PDF e-mail type. |
| `advance_recipient` | INTEGER, default `0` | 1 = receives Advance PDF e-mails. |
| `production_recipient` | INTEGER, default `0` | 1 = receives Production Schedule PDF e-mails. |
| `postnotes_recipient` | INTEGER, default `0` | 1 = receives Post-Show Notes PDF e-mails. |
| `system_recipient` | INTEGER, default `0` | Legacy flag; only ever inserted as 0, not read by current code. |
| `venue_filter` | TEXT | JSON list of venues the contact gets e-mails for; NULL/empty = all venues. |
| `mode_filter` | TEXT | 'show' \| 'event' to limit e-mails to that show_mode; NULL = both. |
| `user_id` | INTEGER | Linked user account (no FK); NULL = no account. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |

*Keys / constraints:* `UNIQUE (user_id) WHERE (user_id IS NOT NULL)`

### `estimate_documents`

*Schema:* app

What a show estimate was built from (3.95.0, module `estimates`, testers only): the show's tech rider and its revisions, uploaded in the "Built from" card of the Budget & Estimate tab and listed on the estimate PDF. Bytes are file_store kind `estimate_files` (S3 and / or the DB copy; read only via file_store.read_bytes). Removing one ARCHIVES it (`deleted_at` / `deleted_by` set, a DB copy gzipped in place, the S3 object kept) — never destroyed, there is no purge: the point is the record of what the estimate was built against. Uploads and removals are refused while the estimate is locked. Keyed by show (the estimate is one per show): cascades with the show; always moves to the keeper on a show merge (archived first when the keeper keeps its own estimate); discarding a draft estimate archives the show's live rows; never copied by Clone show; not indexed by search.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, FK → shows(id) ON DELETE CASCADE | The show whose estimate it belongs to. |
| `file_name` | TEXT, default `''` | Stored (secure_filename) name, ≤ 200 characters. |
| `mime_type` | TEXT, default `''` | Type decided from the bytes at upload (project_docs.sniff): application/pdf, Word (.doc / .docx), Excel / ODS, text/csv, text/plain, image/png or image/jpeg. Always served as a download. |
| `file_size` | INTEGER, default `0` | Size in bytes of the uncompressed file. |
| `file_data` | BYTEA | DB copy of the bytes (gzip when `is_compressed` = 1); NULL when only in S3. |
| `s3_key` | TEXT | S3 object key `estimate-docs/<show_id>/<sha256 prefix>-<random>/<name>` (unique per upload); NULL = no S3 copy. |
| `content_sha256` | TEXT | SHA-256 of the uncompressed content, for S3 <-> DB verification. |
| `is_compressed` | INTEGER, NOT NULL, default `0` | 1 = `file_data` holds gzip (an archived document); 0 = plain. |
| `uploaded_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Who uploaded it; NULL once that account is deleted. |
| `uploaded_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was uploaded (DB clock). |
| `deleted_at` | TIMESTAMP | When it was removed (archived) from the estimate (DB clock); NULL = live. |
| `deleted_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Who removed it; NULL while live or once that account is deleted. |

### `export_log`

*Schema:* app

Issued PDF versions of a show's paperwork (advance, schedule, post-show notes): one row per cut version with its bytes (DB and/or S3, a file_store kind). A new export reuses the previous row when the content hash is unchanged.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show; NULL if the show was deleted. |
| `export_type` | TEXT | 'advance' \| 'schedule' \| 'postnotes'. |
| `version` | INTEGER | Version number cut (matches shows.*_version). |
| `exported_by` | INTEGER, → users.id (SET NULL) | User who issued it. |
| `exported_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When issued (DB clock). |
| `filename` | TEXT, default `''` | Download file name. |
| `pdf_data` | BYTEA | DB copy of the PDF; NULL when only in S3. |
| `s3_key` | TEXT | S3 object key; NULL = no S3 copy. |
| `content_hash` | TEXT | Hash of the rendered HTML (+ attachment fingerprint) used to reuse an unchanged export. |
| `content_sha256` | TEXT | SHA-256 of the PDF bytes, for copy verification. |

### `field_alert_state`

*Schema:* app

Debounce state for advance field-change alerts: one row per show × alert-enabled field. A save stages the new value as pending (`_stage_field_alerts`); the leader-gated `run_field_change_alerts` job (every 10 min) e-mails/notifies once the value has been quiet 5 minutes, then records it as last alerted. Retiring a field clears its rows.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show. |
| `field_key` | TEXT, NOT NULL | Alerting form field key. |
| `last_alerted_value` | TEXT | Value included in the last sent alert. |
| `last_alerted_hash` | TEXT | SHA-1 of the last alerted value (trimmed); a pending value equal to it is dropped. |
| `last_alerted_at` | TIMESTAMP | When the last alert was sent (DB clock). |
| `pending_value` | TEXT | Changed value awaiting the quiet window; NULL = nothing pending. |
| `pending_prev_value` | TEXT | Value before the pending change (shown as 'from'). |
| `pending_hash` | TEXT | SHA-1 of pending_value; NULL = nothing pending. |
| `pending_updated_at` | TIMESTAMP | Time of the latest pending edit (DB clock), compared with NOW() for the quiet window. |
| `pending_updated_by` | INTEGER | User who made the pending edit (no FK). |

*Keys / constraints:* `UNIQUE (show_id, field_key)`

### `form_fields`

*Schema:* app

Field definitions of the Advance Sheet form (one per field_key), edited by admins in Settings. Fields are RETIRED, never deleted while shows hold data; a retired row keeps its key forever so values are never re-adopted. Readers pick live-only or include-retired on purpose (see CLAUDE.md).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Field id. |
| `section_id` | INTEGER, NOT NULL, → form_sections.id (CASCADE) | Section the field sits in. |
| `field_key` | TEXT, NOT NULL | Stable unique key; the advance_data / pdf_submissions / attachment key. |
| `label` | TEXT, NOT NULL | Field label on form and PDF. |
| `field_type` | TEXT, NOT NULL, default `'text'` | 'text' \| 'textarea' \| 'date' \| 'time' \| 'number' \| 'select' \| 'yes_no' \| 'checkbox' \| 'contact_dropdown' \| 'arts_group_dropdown' \| 'file_upload' \| 'notes' \| 'pdf_form' \| 'piano_tuning' \| 'fire_watch'. |
| `sort_order` | INTEGER, default `0` | Order within the section. |
| `options_json` | TEXT | JSON list of option strings for select fields; an option with a condition is {"value": …, "show_when": …}, same grammar as `conditional_show_when`. |
| `contact_dept` | TEXT | contact_dropdown only: department whose contacts fill the list. |
| `conditional_show_when` | TEXT | Show-when rule: 'key=A,B' (one of), 'key!=X' (none of), 'key=""' / 'key!=""' (no answer / has an answer); rules joined with && (AND), groups of rules joined with \|\| (OR, && binds first; an operator only when a rule follows it). NULL = always shown. |
| `help_text` | TEXT | Help text shown under the field. |
| `placeholder` | TEXT, default `''` | Input placeholder text. |
| `width_hint` | TEXT, default `'full'` | 'full' \| 'half' \| 'third' \| 'quarter' \| 'sixth' layout width. |
| `is_notes_field` | INTEGER, default `0` | 1 = renders in the collapsible notes area. |
| `ai_hint` | TEXT | Hint telling AI Extract what to pull into this field; NULL/'' = not extracted. |
| `display_as` | TEXT | yes_no only: NULL = dropdown, 'toggle' = button toggle. |
| `allow_multi` | INTEGER, default `0` | 1 = select allows multiple choices (stored as JSON list). |
| `auto_select_visible` | INTEGER, default `0` | 1 = multi-select pre-checks options when conditions narrow the list to 1-2. |
| `hide_from_pdf` | INTEGER, default `0` | 1 = collected on screen but omitted from the advance PDF. |
| `upload_button_only` | INTEGER, default `0` | file_upload only: 1 = hide the description input. |
| `notes_content` | TEXT | notes type only: the read-only instruction text shown on screen (never printed). |
| `alert_departments` | TEXT | JSON list of contact departments e-mailed/notified when this field changes; NULL = none. |
| `alert_contact_ids` | TEXT | JSON list of contact ids alerted when this field changes; NULL = none. |
| `pdf_template_id` | INTEGER | pdf_form only: pdf_templates id the popup fills (no FK). |
| `retired_at` | TIMESTAMP | When the field was retired; NULL = live. |

*Keys / constraints:* `UNIQUE (field_key)`

### `form_history`

*Schema:* app

Version history of a show's forms: a snapshot of the whole form state taken from the DB after each save (`_snapshot_form_history`), used by the History list, diff and Restore. Identical saves are skipped, one user's pure additions within 10 min are grouped, and only the newest 100 per form are kept.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Version id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show the version belongs to. |
| `form_type` | TEXT, NOT NULL | 'advance' \| 'schedule' \| 'postnotes'. |
| `saved_by` | INTEGER, → users.id (SET NULL) | User whose save produced (or last extended) this version. |
| `saved_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the version was saved (DB clock). |
| `snapshot_json` | TEXT, NOT NULL | JSON of the full form state after the save. |
| `note` | TEXT | Why the version exists (e.g. restored / imported); NULL for ordinary saves. |
| `summary_json` | TEXT | Change summary for the version list, computed at save time by `_history_entry_summary`. |

### `form_sections`

*Schema:* app

Sections (headed groups) of the Advance Sheet form, edited in Settings → advance form. Sections are RETIRED (retired_at), never hard-deleted while any show holds data; purge only when empty.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Section id. |
| `section_key` | TEXT, NOT NULL | Stable unique key for the section. |
| `label` | TEXT, NOT NULL | Heading shown on the form and PDF. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `collapsible` | INTEGER, default `1` | 1 = section can be collapsed on the show page. |
| `icon` | TEXT, default `'◈'` | Glyph shown in the section header. |
| `default_open` | INTEGER, default `1` | 1 = section starts expanded. |
| `asset_category_id` | INTEGER, → asset_categories.id (SET NULL) | Asset category whose rented gear is listed in this section on the advance PDF; NULL = none. |
| `retired_at` | TIMESTAMP | When the section was retired; NULL = live. Fields in a retired section count as retired. |

*Keys / constraints:* `UNIQUE (section_key)`

### `pdf_submissions`

*Schema:* app

A show's filled-in answers for one pdf_form advance field (one row per show × field_key). Saving also writes a '[pdf_form]' marker into advance_data so 'has answers' checks see it.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show. |
| `field_key` | TEXT, NOT NULL | pdf_form field key. |
| `template_id` | INTEGER, → pdf_templates.id (SET NULL) | Template filled; NULL if deleted. |
| `template_fields_snapshot` | TEXT | Template fields_json copied at first save so later template edits don't break this submission. |
| `values_json` | TEXT, default `'{}'` | JSON object of field name → value. |
| `status` | TEXT, default `'draft'` | 'draft' is the only value current code writes; 'submitted' is checked for in readers but never set. |
| `last_saved_by` | INTEGER | User of the last save (no FK). |
| `last_saved_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last save time (DB clock). |

*Keys / constraints:* `UNIQUE (show_id, field_key)`

### `pdf_templates`

*Schema:* app

Fillable PDF templates (Settings → PDF Form Templates) used by pdf_form advance fields: the blank PDF plus the overlay field layout. A file_store kind; delete is refused while a field or submission uses it.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Template id. |
| `name` | TEXT, NOT NULL | Template name. |
| `description` | TEXT, default `''` | Admin description. |
| `pdf_data` | BYTEA | DB copy of the blank PDF; NULL when only in S3. |
| `s3_key` | TEXT | S3 object key; NULL = no S3 copy. |
| `content_sha256` | TEXT | SHA-256 of the PDF bytes. |
| `fields_json` | TEXT, default `'[]'` | JSON list of overlay fields (name, label, type, page, x, y, w, h, font_size, optional source_key advance field to pre-fill). x / y / w / h are PDF points from the top left of the page. type 'label' = plain text: prints its own `text` (≤ 2000 characters) on every form, has no value and no source_key. |
| `page_count` | INTEGER, default `1` | Pages in the PDF. |
| `created_by` | INTEGER | Uploading user (no FK). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Upload time (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last change to file or field layout (DB clock). |

### `post_show_notes`

*Schema:* app

Post-Show Notes form values: one row per show × key (EAV), live-merged like the advance. Also holds internal keys (`hide_billable_in_rate`, `_post_show_labor_initialized`) that never enter versions or the poll.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Owning show. |
| `field_key` | TEXT, NOT NULL | Post-show field key, or an internal key (see purpose). |
| `field_value` | TEXT, default `''` | Stored value as text. |

*Keys / constraints:* `UNIQUE (show_id, field_key)`

### `schedule_meta`

*Schema:* app

Per-show Production Schedule header values (EAV, one row per show × key): the Venue & Tech / contacts header fields, `security_email`, and `dark_day:<YYYY-MM-DD>` flags. Keys are validated by `_schedule_meta_key_ok`.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Owning show. |
| `field_key` | TEXT, NOT NULL | schedule_meta_fields key, 'security_email', or 'dark_day:<date>'. |
| `field_value` | TEXT, default `''` | Stored value; '1' for a dark-day flag. |

*Keys / constraints:* `UNIQUE (show_id, field_key)`

### `schedule_meta_fields`

*Schema:* app

Definitions of the Production Schedule's header fields (Venue & Tech info / Show Contacts), edited in Settings. Retired, never deleted while shows hold data; a field may mirror an advance field read-only.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Field id. |
| `field_key` | TEXT, NOT NULL | Stable unique key (schedule_meta key). |
| `label` | TEXT, NOT NULL | Label on the schedule and PDF. |
| `field_type` | TEXT, default `'text'` | 'text' \| 'textarea'. |
| `advance_field_key` | TEXT | Advance field this one mirrors read-only; NULL = editable on the schedule. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `width_hint` | TEXT, default `'half'` | 'half' \| 'full'. |
| `show_in_contacts` | INTEGER, default `0` | 1 = shown in the Show Contacts section, 0 = Venue & Tech info. |
| `retired_at` | TIMESTAMP | When retired; NULL = live. |

*Keys / constraints:* `UNIQUE (field_key)`

### `schedule_rows`

*Schema:* app

Rows of a show's Production Schedule (time, description, notes), one per line per day. Saved row-by-row by the live schedule editor (`_apply_schedule_ops`); piano tuning and fire watch rows ("managed" rows) are owned by `_sync_managed_schedule_rows`, and follower shows get copies via `_copy_schedule_to_follower`.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id (the editor's data-row-id). |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Owning show. |
| `perf_id` | INTEGER | Legacy: performance the row belonged to before day_date existed; NULL on current rows. |
| `day_date` | TEXT | Day the row is on ('YYYY-MM-DD' text); NULL = legacy perf_id row, or a floating row on a date-only show. |
| `sort_order` | INTEGER, default `0` | Order within the day. |
| `start_time` | TEXT, default `''` | Start time 'HH:MM'; '1+HH:MM' = next day. |
| `end_time` | TEXT, default `''` | End time, same format; '' = none. |
| `description` | TEXT, default `''` | What happens (row text). |
| `notes` | TEXT, default `''` | Row notes. |
| `piano_tuning_id` | INTEGER | Piano tuning this row was generated for (read-only in the editor); NULL = not a piano row. |
| `fire_watch_id` | INTEGER | Fire watch this row was generated for (read-only in the editor, red border); NULL = not a fire watch row. A row with neither id is an ordinary row. |
| `highlight` | TEXT, default `''` | Highlight color of the row: '1' = yellow, '2' = pink, '3' = green, '4' = blue (`SCHED_HIGHLIGHTS`); '' or NULL = none. The number is kept, never a hex. |

### `schedule_template_rows`

*Schema:* app

The rows of a schedule day template; copied into a day by the editor and saved through the normal schedule autosave.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `template_id` | INTEGER, NOT NULL, → schedule_templates.id (CASCADE) | Owning template. |
| `sort_order` | INTEGER, default `0` | Order within the template. |
| `start_time` | TEXT, default `''` | Start time 'HH:MM' (or '1+HH:MM'). |
| `end_time` | TEXT, default `''` | End time or ''. |
| `description` | TEXT, default `''` | Row text. |
| `notes` | TEXT, default `''` | Row notes. |
| `highlight` | TEXT, default `''` | Highlight color '1'–'4', '' = none; same as schedule_rows.highlight, copied with the row. |

### `schedule_templates`

*Schema:* app

Named schedule day templates (made with 'Save day as template'), applied client-side to a schedule day from the day's Templates menu.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Template id. |
| `name` | TEXT, NOT NULL | Template name. |
| `sort_order` | INTEGER, default `0` | Display order in the menu. |

### `security_signin_names`

*Schema:* app

Expected people on a show's Security Sign-In Sheet (security_module, Sign-In Sheet tab): one row per name, printed with a blank signature column. Owned by the module; moves with show merges and cascades on delete.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show. |
| `name` | TEXT, NOT NULL | Person's name as printed. |
| `sort_order` | INTEGER, default `0` | Order on the sheet. |
| `created_by` | INTEGER | User who added it (no FK). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When added (DB clock). |

### `show_attachments`

*Schema:* app

Files uploaded to a show (general files or a file_upload field's attachments), a file_store kind. Deletion is ARCHIVE: deleted_at stamps the row, DB bytes are gzip-compressed in place and the S3 copy is kept; only an admin purge of an archived row removes bytes. All user/PDF reads filter deleted_at IS NULL.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Attachment id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Owning show. |
| `uploaded_by` | INTEGER, → users.id (SET NULL) | Uploader. |
| `filename` | TEXT, NOT NULL | Original file name. |
| `mime_type` | TEXT, default `'application/octet-stream'` | Content type. |
| `file_data` | BYTEA | DB copy of the bytes (gzip when is_compressed=1); NULL when only in S3. |
| `file_size` | INTEGER, default `0` | Size in bytes of the uploaded file. |
| `s3_key` | TEXT | S3 object key; NULL = no S3 copy. |
| `field_key` | TEXT | file_upload form field it belongs to; NULL = general show file. |
| `description` | TEXT, default `''` | Uploader's description. |
| `deleted_at` | TIMESTAMP | When archived; NULL = live. |
| `deleted_by` | INTEGER, → users.id (SET NULL) | User who archived it. |
| `is_compressed` | INTEGER, default `0` | 1 = file_data is gzip-compressed (archived); decompressed on download/restore. |
| `content_sha256` | TEXT | SHA-256 of the uncompressed content, for S3/DB copy verification. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Upload time (DB clock). |

### `show_budgets`

*Schema:* app

A show's production budget (module `estimates`, show page **Estimate & Budget** tab, Estimates & Budgets page) — a figure that may come from elsewhere ("$40,000 total production", or "$8,000 rentals / $15,000 labor"), or copied from the show estimate. One per show, optional; a show needs no estimate to have one. The tab shows progress toward it: actual-to-date labor (settled actuals once the show's labor is settled, else the scheduled crew estimate), in-house gear and external rentals (the Reports' rule, piano lines apart); `other` has no actual. **Overall budget** = `total` when set, else the sum of the parts that are set (none set = no overall). Seeded from the estimate when the estimate is locked (manual lock or a tentative show going live) and the show has no budget yet, and only when the estimate has lines; a confirm the gear post-check rolls back removes a budget the confirm itself seeded. Cascades with the show; on a show merge the duplicate's moves to the keeper only when the keeper has none. Never copied by Clone show.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, UNIQUE, FK → shows(id) ON DELETE CASCADE | The show. |
| `total` | DOUBLE PRECISION | Total production budget; NULL = not set (the overall is then the sum of the set parts). 0–100,000,000. |
| `labor` | DOUBLE PRECISION | Labor budget; NULL = no budget for labor. |
| `gear` | DOUBLE PRECISION | In-house gear budget; NULL = none. |
| `rental` | DOUBLE PRECISION | External rentals budget; NULL = none. |
| `other` | DOUBLE PRECISION | Other costs budget (no actual-to-date is tracked for it); NULL = none. Copied from the estimate it is Other + contingency. |
| `notes` | TEXT, default `''` | Where the number came from / what it covers (≤ 4000 characters). |
| `source` | TEXT, default `'manual'` | `estimate` = copied from the show estimate (From the estimate, or seeded at lock); `manual` = typed. Changing any amount by hand sets it back to `manual`; a notes edit doesn't. |
| `rev` | INTEGER, default `0` | Bumped by every write; writes carry the rev they started from (409 on drift). |
| `created_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Creator. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |
| `updated_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Last editor. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |

### `show_comments`

*Schema:* app

Comments on a show's comment feed (with @mentions). Soft-deleted (deleted_at) and restorable; edits keep prior bodies in comment_versions. A comment outlives its author's account (user_id SET NULL, author_name kept).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Comment id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show commented on. |
| `user_id` | INTEGER, → users.id (SET NULL) | Author; NULL if the account was deleted. |
| `author_name` | TEXT, default `''` | Author's display name stamped at post (and on user delete); fallback when user_id is NULL. |
| `body` | TEXT, NOT NULL | Comment text. |
| `deleted_at` | TIMESTAMP | When soft-deleted; NULL = visible. |
| `deleted_by` | INTEGER, → users.id (SET NULL) | User who deleted it. |
| `edited_at` | TIMESTAMP | Last edit time; NULL = never edited. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When posted (DB clock). |
| `chat_thread_id` | INTEGER | Messages (chat_module) thread it was posted from when the thread posts to comments; NULL = posted directly. |

### `show_estimate_lines`

*Schema:* app

One line of a show estimate (3.92.0). Every number is the line's OWN copy — template / catalog / position ids are plain references (no FK), so a line outlives what it came from and never re-prices by itself. `amount` is always computed by the server (`estimates_module.line_amount`). Cascades with the show and the estimate. Never copied by Clone show.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, FK → shows(id) ON DELETE CASCADE | The show. |
| `estimate_id` | INTEGER, NOT NULL, FK → show_estimates(id) ON DELETE CASCADE | The estimate. |
| `kind` | TEXT, NOT NULL, default `'other'` | `labor` / `gear` / `rental` / `other`. |
| `section` | TEXT, default `''` | Group label of `hour` labor lines made before 3.102.0 (the labor block name; removing a section removes its lines); '' on newer lines. |
| `label` | TEXT, default `''` | Line text (external labor / item name, or typed). |
| `position_id` | INTEGER | LEGACY: the job position of labor lines made before 3.102.0, no FK. Never read; NULL on newer lines. |
| `asset_type_id` | INTEGER | The asset_types row the line was copied from, no FK: an inventory type on `gear` lines (Catalog gear), an external-rental catalog type (category with `is_external_rental = 1`) on `rental` lines (3.93.0); NULL = typed / labor. |
| `source_id` | INTEGER | The estimate_labor_blocks row a labor line came from, no FK; NULL = not from a block. Rental lines made on the 3.92.0 branch may hold an id of the retired estimate_packages table (meaningless now, never read). |
| `vendor` | TEXT, default `''` | Vendor (labor, rental and other lines). |
| `quantity` | INTEGER, default `1` | Count. |
| `hours` | DOUBLE PRECISION | Hours per day of `hour` labor lines (before 3.102.0); NULL on all others. |
| `days` | INTEGER, default `1` | Days. |
| `rate` | DOUBLE PRECISION, default `0` | Flat fee (labor), daily rate (gear card), or price per basis unit; the hourly rate on `hour` lines. |
| `weekly_rate` | DOUBLE PRECISION | Weekly rate of a gear card line; NULL otherwise. |
| `rate_basis` | TEXT, default `'flat'` | `flat` (all labor lines since 3.102.0: qty × rate), `hour` (labor lines made before 3.102.0 only: qty × rate × hours × days, +0.5× for hours past 40 per 7-day block), `card` (gear rate card), `consumable`, `day`, `week`, `flat`. |
| `amount` | DOUBLE PRECISION, default `0` | Computed line total. |
| `note` | TEXT, default `''` | What the line contains (≤ 2000), editable on every line and printed on the PDF. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |
| `source_ref` | TEXT, default `''` | The past-show item the line was copied from: `past:<show id>:labor` (the settled house crew as one flat fee), `past:<show id>:gear:<show_assets id>`, `…:rentals:<show_external_rentals id>` or `…:external_labor:<show_external_labor id>`. Plain text, no FK (the item may be gone); it only makes a second copy ask first. '' = any other line. |

### `show_estimates`

*Schema:* app

The cost estimate of a show (3.92.0, show page Estimate tab; module `estimates`) — mainly for tentative shows that have no dates / venue yet. One per show. Locked automatically when a tentative show is confirmed ("pulled live") and by hand for an ordinary show: the quoted numbers stay as they were and the tab compares them with the show's real labor / gear / rental figures as the PM advances it. Cascades with the show; moved to the keeper on a show merge when the keeper has none.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, UNIQUE, FK → shows(id) ON DELETE CASCADE | The show. |
| `status` | TEXT, NOT NULL, default `'draft'` | `draft` (editable) or `locked` (read-only; an admin may reopen). |
| `days` | INTEGER, default `1` | Engagement days the estimate assumes (default for new lines; "apply to all" rewrites lines). |
| `contingency_pct` | DOUBLE PRECISION, default `0` | Contingency % added on top of the line subtotal (0–100). |
| `notes` | TEXT, default `''` | Assumptions / notes. |
| `basis_description` | TEXT, default `''` | The show description from the Programming department the estimate was built against when there is no tech rider (3.95.0; ≤ 20000 characters, line breaks kept); '' = none. With a live estimate_documents row the estimate counts as "built from the tech rider", else from this description when it is filled, else "not recorded". Refused while locked. |
| `rev` | INTEGER, default `0` | Bumped by every write; writes carry the rev they started from (409 on drift). |
| `locked_at` | TIMESTAMP | When it was locked (DB clock); NULL while draft. |
| `locked_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Who locked it (the confirmer at go-live). |
| `locked_total` | DOUBLE PRECISION | Grand total at lock; NULL while draft. |
| `rentals_copied_at` | TIMESTAMP | LEGACY (3.92.0–3.94.x): when its rental lines were copied into show_external_rentals. Nothing sets it since 3.95.0 — rental lines stay on the estimate (an external rental on a show is always the real vendor PDF). Kept as history. |
| `gear_copied_at` | TIMESTAMP | When the in-house gear lines of a LOCKED estimate were copied to the show's gear (3.95.0, once; claimed under the row lock before the browser adds each line through the ordinary Assets-tab add, released again when none could be added); NULL = not copied. |
| `created_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Creator. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |
| `updated_by` | INTEGER, FK → users(id) ON DELETE SET NULL | Last editor. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |

### `show_performances`

*Schema:* app

One row per performance of a show (date + time). Edited on the show page; the earliest one sets shows.show_date/show_time, and performance dates are part of the schedule days. Cascades with the show.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Performance id (referenced by legacy schedule_rows.perf_id and Spot capture keys). |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Owning show. |
| `perf_date` | DATE | Performance date; NULL = undated performance. |
| `perf_time` | TEXT, default `''` | Curtain time 'HH:MM' or ''. |
| `sort_order` | INTEGER, default `0` | Display order within the show. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `shows`

*Schema:* app

One row per show or event: its name, dates, venue and lifecycle flags. Created on the Shows board (or by Prism import, clone, a project) and archived rather than deleted (status 'archived', auto-archived by `auto_archive_past_shows` after the grace days); nearly every show-scoped table cascades from it. Test, cancelled and tentative shows are excluded from reports, asset demand, the timeline and jobs.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Show id. |
| `name` | TEXT, NOT NULL | Show / event title. |
| `show_date` | DATE | Primary date; kept equal to the earliest performance by `_sync_show_primary_date` (a date-only show has just this). |
| `show_time` | TEXT, default `''` | Primary time 'HH:MM' (earliest performance's time); '' = none. |
| `load_in_date` | DATE | First load-in day; NULL = none. Schedule days run load-in → load-out. |
| `load_in_time` | TEXT, default `''` | Load-in time 'HH:MM' or ''. |
| `load_out_date` | DATE | Last load-out day; NULL = none. |
| `load_out_time` | TEXT, default `''` | Load-out time 'HH:MM' or ''. |
| `venue` | TEXT, default `''` | Venue name (free text, matched case/space-insensitively for branding, contacts, Spot, reports). |
| `status` | TEXT, default `'active'` | 'active' \| 'archived'. |
| `advance_version` | INTEGER, default `0` | Last issued Advance PDF version number (bumped when a new export is cut; 0 = never exported). Read receipts compare against it. |
| `schedule_version` | INTEGER, default `0` | Last issued Production Schedule PDF version number. |
| `postnotes_version` | INTEGER, default `0` | Last issued Post-Show Notes PDF version number. |
| `cast_count` | INTEGER | Cast headcount mirrored from the post-show notes form for reporting; NULL = not given. |
| `crew_count` | INTEGER | Crew headcount mirrored from the post-show notes form for reporting; NULL = not given. |
| `performance_company` | TEXT, default `''` | Performing company / arts group name (stores the NAME); drives company asset rates and reports. |
| `is_test` | INTEGER, default `0` | 1 = test/demo show, excluded from reports, demand, timeline and e-mails. |
| `prism_status` | TEXT | Prism event status tag ('Hold', 'Confirmed', ...) kept current by the Prism sync; NULL = not a Prism import. |
| `show_mode` | TEXT, default `'show'` | 'show' \| 'event'. Drives card accent colour and contacts' show/event e-mail filter. |
| `restored_on` | DATE | Date a user last restored the show from the archive; the auto-archiver restarts its grace period from it. |
| `archived_on` | DATE | Date the show was archived; cleared by restore. NULL on an archived show = archived before 3.51.0. |
| `is_cancelled` | INTEGER, default `0` | 1 = archived show that never happened (archived before its first date, or set by hand). Cleared on restore. |
| `schedule_auto_issued_for` | DATE | First show date the production schedule was auto-issued for by `run_schedule_auto_issue`; NULL = not yet. |
| `is_tentative` | INTEGER, default `0` | 0 = ordinary show. 1 = tentative (private draft) show, visible only to its owner, its project's members and admins; no side effects until confirmed. 2 / 3 = DELETED show (3.109.0) that was ordinary / a draft: all data and files kept, admins only, view-only until restored. |
| `deleted_at` | TIMESTAMP | When the show was deleted (DB clock); NULL = not deleted. The state itself is `is_tentative` >= 2. |
| `deleted_by` | INTEGER | User who deleted the show (no FK); NULL = not deleted. |
| `tentative_owner_id` | INTEGER | User who owns the tentative draft (no FK); NULL once confirmed or owner deleted. |
| `tentative_project_id` | INTEGER | Projects-module project the draft belongs to (no FK); NULL = owner-only. |
| `schedule_follows_show_id` | INTEGER, → shows.id (SET NULL) | Primary show whose schedule this show copies read-only (follower); NULL = own schedule. No chains. |
| `schedule_follow_offset` | INTEGER, default `0` | Days added to the primary's dates when copying its schedule to this follower. |
| `tentative_stale_alerted_at` | TIMESTAMP | When admins were last told this tentative draft had sat idle `stale_tentative_days` (app_setting, default 365; DB clock, set by `run_stale_tentative_alerts`). NULL = never. Re-alerted only when the draft's last activity is newer than this stamp and it has gone idle again. |
| `labor_settled_at` | TIMESTAMP | When post-show labor was settled via Settle Now (DB clock); NULL = not settled, invoices bill no labor. |
| `labor_settled_by` | INTEGER, → users.id (SET NULL) | User who pressed Settle Now. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created the show. |
| `last_saved_by` | INTEGER, → users.id (SET NULL) | User of the latest form save; used to label 'last saved by' and the heartbeat's 'someone saved' banner. |
| `last_saved_at` | TIMESTAMP | When the latest form save happened (DB clock). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the show was created (DB clock); also decides which retired form fields still apply to it. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last time show-level data changed (DB clock). |
| `assets_approved` | INTEGER, default `0` | 1 = show gear is currently approved by an asset manager; reset when the gear changes from the approved state. |
| `assets_approved_by` | INTEGER | User who approved the gear (no FK). |
| `assets_approved_at` | TIMESTAMP | When gear was approved (DB clock). |
| `assets_approval_snapshot` | TEXT | SHA-256 of approval-relevant gear at approval (`_compute_asset_snapshot_hash`); matching hash restores approval. |
| `assets_approval_lines` | TEXT | JSON of the approved gear ({a: asset lines, x: external rentals}) so the re-approval e-mail can diff it; cleared on revoke. |
| `labor_notes` | TEXT, default `''` | Show-level labor notes shared between requesters and schedulers (PUT /shows/<id>/labor-notes). |

### `venue_colors`

*Schema:* app

Per-venue paperwork colours (Settings → Venue Branding); `_get_venue_pdf_colors` derives the palette all PDF builders use. Blank colours on both = row deleted; with no row the PDFs render with default colours.

| Column | Type | Notes |
|---|---|---|
| `venue_name` | TEXT PK | Venue name (matches shows.venue). |
| `primary_color` | TEXT, NOT NULL, default `''` | '#rrggbb' primary colour; '' = app default. |
| `secondary_color` | TEXT, NOT NULL, default `''` | '#rrggbb' secondary colour; '' = app default. |
| `banner_text_color` | TEXT, NOT NULL, default `''` | '#rrggbb' text on primary bars; '' = automatic contrast. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last change (DB clock). |

### `venue_logos`

*Schema:* app

Per-venue logo override for PDF paperwork headers, edited in Settings → Venue Branding. Stored as data-URL text in PostgreSQL (not a file_store kind).

| Column | Type | Notes |
|---|---|---|
| `venue_name` | TEXT PK | Venue name (matches shows.venue). |
| `logo_data` | TEXT, NOT NULL, default `''` | Logo image as a data: URL. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last change (DB clock). |

## Labor: technicians, positions, requests & settlement

Crew roster, job positions and pay rates, per-show labor requests (estimates), post-show settlement lines (actuals), and the Overhead & Project Crew scheduler.

### `crew_members`

*Schema:* app

One technician (crew member) who can be scheduled onto show, overhead and project labor lines. Managed in Settings → Technicians. Technicians are ARCHIVED, never deleted once they have work history (3.25.0): labor lines reference them by plain id with no FK, so every name on past shifts, reports and PDFs is a JOIN here; `…/delete` refuses (409) anyone with shifts.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id; referenced (no FK) by labor_requests, post_show_labor and overhead_labor_requests. |
| `name` | TEXT, NOT NULL | Technician's display name, shown on schedules, reports and paperwork. |
| `rate_level_id` | INTEGER, → pay_rate_levels.id (SET NULL) | The technician's pay-rate level; its hourly_rate prices their labor lines. NULL = no level. |
| `sort_order` | INTEGER, default `0` | Display order in technician lists. |
| `training_notes` | TEXT, default `''` | Free-text training notes; returned only to people who can schedule labor. |
| `is_archived` | INTEGER, default `0` | 1 = archived (removed from active pickers, Settings → Technicians and the Skill Tracker; listed on the Archived technicians page); 0 = active. |
| `archived_at` | TIMESTAMP | When the technician was archived; NULL while active. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `crew_qualifications`

*Schema:* app

Which job positions a technician is qualified (or in training) for: one row per technician × position. Written by the Skill Tracker / technician qualification toggle; clearing a qualification deletes the row. Rows cascade away if the technician or position is hard-deleted, which is one reason technicians are archived instead.

| Column | Type | Notes |
|---|---|---|
| `crew_member_id` | INTEGER PK, → crew_members.id (CASCADE) | The technician. |
| `position_id` | INTEGER PK, → job_positions.id (CASCADE) | The job position. |
| `status` | INTEGER, default `2` | 1 = in training, 2 = fully qualified (NULL read as 2). 'Not qualified' (0) is stored as no row. Skills coverage counts status 2 only. |

*Keys / constraints:* `PRIMARY KEY (crew_member_id, position_id)`

### `estimate_labor_blocks`

*Schema:* app

An external labor item for show estimates (Settings → Estimate Templates; module `estimates`), e.g. "IATSE load-in crew": a vendor, ONE flat fee and a note of what it contains (3.102.0). It has no link to job positions, pay rates or labor requests. Adding one to an estimate copies one `labor` line; later edits never change an estimate. Before 3.102.0 a block was job position × quantity rows in `estimate_labor_block_rows`; the upgrade wrote those rows into `notes` once. An upgraded database keeps that old table (nothing reads it); a fresh install does not have it.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Item name. |
| `vendor` | TEXT, default `''` | Labor vendor (3.102.0), copied onto the line; '' = none. |
| `flat_fee` | DOUBLE PRECISION | Flat fee (3.102.0). NULL = not set: it must be typed when the item is added. Upgraded blocks start at NULL. |
| `notes` | TEXT, default `''` | What the item contains (≤ 2000), copied onto the line's `note`. |
| `default_hours` | DOUBLE PRECISION, default `10` | LEGACY (before 3.102.0), never read. |
| `default_days` | INTEGER, default `1` | LEGACY (before 3.102.0), never read. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | DB clock, stamped on edit. |

### `job_positions`

*Schema:* app

The catalog of labor positions (e.g. stagehand roles) that labor requests, presets, templates and qualifications point at. Edited in Settings → Job Positions by content admins / schedulers. A position may be limited to one venue and may carry its own billing rate.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `category_id` | INTEGER, → position_categories.id (SET NULL) | Position category it is grouped under. NULL = uncategorised. |
| `name` | TEXT, NOT NULL | Position name shown in pickers, schedules and labor PDFs. |
| `override_rate` | DOUBLE PRECISION | Special hourly rate for this position; when set it is used instead of the pay-rate-level rate in labor billing. NULL = no override. |
| `sort_order` | INTEGER, default `0` | Display order within its category. |
| `is_training` | INTEGER, default `0` | 1 = training position: left out of the show page's Labor Requests position picker. 0 = normal. |
| `venue` | TEXT | Venue name this position applies to; the show page offers it only for shows at that venue. NULL/'' = all venues ('All'). |

### `labor_billable_items`

*Schema:* app

Catalog of per-crew billable extras (e.g. parking) charged per technician on labor billing, managed in Settings. Which items apply to a show is chosen per show in show_labor_billable_items. Extras ride on overtime hours at 1× and are never multiplied.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Item name printed on invoices (or folded into the rate in hidden mode). |
| `cost_per_crew` | DOUBLE PRECISION, default `0.0` | Charge in dollars per crew member. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `labor_preset_rows`

*Schema:* app

One position call inside a labor preset; on apply it expands into `quantity` labor_requests rows with these times and notes. Cascades with its preset.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `preset_id` | INTEGER, NOT NULL, → labor_presets.id (CASCADE) | The preset this row belongs to. |
| `sort_order` | INTEGER, default `0` | Order of rows within the preset. |
| `position_id` | INTEGER, → job_positions.id (SET NULL) | Job position to request. NULL if the position was deleted. |
| `quantity` | INTEGER, default `1` | How many identical labor lines this row creates when applied. |
| `in_time` | TEXT, default `''` | Call time. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `out_time` | TEXT, default `''` | Out time. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_start` | TEXT, default `''` | Lunch 1 start. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_end` | TEXT, default `''` | Lunch 1 end. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break2_start` | TEXT, default `''` | Lunch 2 start. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break2_end` | TEXT, default `''` | Lunch 2 end. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `notes` | TEXT, default `''` | Notes copied onto the created lines. |

### `labor_presets`

*Schema:* app

Named labor day presets (2.37.0): a reusable set of standing position calls authored in Settings → Job Positions (scheduler-only). Applying one to a show day is a server-side transaction that appends quantity × rows to labor_requests; presets never delete or alter existing requests. Also usable from Projects crew requests.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Preset name shown in the day-block 'Apply preset' menu. |
| `sort_order` | INTEGER, default `0` | Display order. |

### `labor_requests`

*Schema:* app

One requested crew shift on a show (Labor Requests tab), later filled by the scheduler on the Labor Scheduler. These lines feed the estimate billing engine (_calc_labor_cost_for_show) and are copied into post_show_labor only when someone presses Settle Now / Re-sync. Writes update only the columns in the request body; times go through _labor_time(). Cascades with the show.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | The show the shift is for. |
| `position_id` | INTEGER, → job_positions.id (SET NULL) | Job position requested. NULL if the position was deleted. |
| `work_date` | DATE | Date of the shift. |
| `in_time` | TEXT, default `''` | Call (start) time. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `out_time` | TEXT, default `''` | Out (end) time; out ≤ in means overnight. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_start` | TEXT, default `''` | Lunch 1 start. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_end` | TEXT, default `''` | Lunch 1 end. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `requested_name` | TEXT, default `''` | Technician name the PM requested (free text), if any; also feeds OT identity when no crew is scheduled. |
| `is_scheduled` | INTEGER, default `0` | 1 = the scheduler has marked the line scheduled/confirmed; 0 = still a request. |
| `is_training_shift` | INTEGER, default `0` | 1 = training shift: neither bills nor accrues overtime hours; 0 = normal. |
| `scheduled_crew_member_id` | INTEGER | Technician scheduled onto the line (crew_members.id, no FK so history survives). NULL = unfilled. |
| `scheduled_by` | INTEGER, → users.id (SET NULL) | User who last set the scheduled technician. |
| `scheduled_at` | TIMESTAMP | When the technician was last set (DB clock). |
| `settlement_removed_at` | TIMESTAMP | When a person deleted this request's line from the settlement (DB clock): Re-sync does not add it again. Cleared by an audit Undo of that delete, or when the technician, position, date, times or scheduled mark of the request change. NULL = not deleted. |
| `sort_order` | INTEGER, default `0` | Order of lines within a day; 'Sort by call time' rewrites it per day. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `break2_start` | TEXT, default `''` | Lunch 2 start. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break2_end` | TEXT, default `''` | Lunch 2 end. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `notes` | TEXT, default `''` | Scheduler's notes on the line; the show page never sends this column. |

### `overhead_labor_groups`

*Schema:* app

One crew group on one date in Overhead & Project Crew: a named block (e.g. 'General', 'Overhead') holding overhead_labor_requests lines, optionally under an overhead project and, for project crew, a project task. Contact fields are per-group copies. Writes take the project row lock first (_oh_crew_lock).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `work_date` | DATE, NOT NULL | Date of the group's work. |
| `project_id` | INTEGER, → overhead_projects.id (SET NULL) | Overhead project / bucket it rolls up to; NULL = none. |
| `name` | TEXT, NOT NULL, default `'General'` | Group name; generated groups are found by (date, name). |
| `contact_name` | TEXT, default `''` | On-site contact name for the group. |
| `contact_email` | TEXT, default `''` | Contact e-mail. |
| `contact_phone` | TEXT, default `''` | Contact phone. |
| `project_notes` | TEXT, default `''` | Free-text notes for the group. |
| `sort_order` | INTEGER, default `0` | Order of groups within the day. |
| `pm_task_id` | INTEGER | Optional Projects task this crew is for (pm_tasks.id, no FK; a stale id is tolerated). NULL = none. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `overhead_labor_requests`

*Schema:* app

One crew shift line inside an overhead labor group (non-show work), requested and scheduled like show labor_requests but also carrying actual times and a rate snapshot. Created by hand, by project crew requests, or by overhead templates (template_id). Counts toward technicians' hours in reports. Cascades with its group.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `group_id` | INTEGER, NOT NULL, → overhead_labor_groups.id (CASCADE) | The overhead labor group (date + bucket) this line belongs to. |
| `template_id` | INTEGER | Overhead template that generated it (no FK; stale ids harmless, used to scope template prunes/re-syncs). NULL = manual. |
| `work_date` | DATE, NOT NULL | Date of the shift. |
| `position_id` | INTEGER, → job_positions.id (SET NULL) | Job position. |
| `in_time` | TEXT, default `''` | Scheduled call time. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `out_time` | TEXT, default `''` | Scheduled out time. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_start` | TEXT, default `''` | Scheduled lunch 1 start. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_end` | TEXT, default `''` | Scheduled lunch 1 end. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `requested_name` | TEXT, default `''` | Technician requested by name (free text), if any. |
| `is_scheduled` | INTEGER, default `0` | 1 = scheduled/confirmed; 0 = request only. Project members may edit only unscheduled lines. |
| `is_training_shift` | INTEGER, default `0` | 1 = training shift (no billing / OT); 0 = normal. |
| `scheduled_crew_member_id` | INTEGER | Scheduled technician (crew_members.id, no FK). NULL = unfilled. |
| `scheduled_by` | INTEGER, → users.id (SET NULL) | User who last set the technician. |
| `scheduled_at` | TIMESTAMP | When the technician was last set (DB clock). |
| `pay_rate_snapshot` | DOUBLE PRECISION | Technician's level hourly rate captured when scheduled; cleared when unscheduled. Keeps historic cost stable. |
| `pay_rate_level_id_snapshot` | INTEGER | Pay-rate level id captured with the rate snapshot. |
| `actual_in_time` | TEXT, default `''` | Actual start time; when actual in+out are set, hours use actuals instead of scheduled times. |
| `actual_out_time` | TEXT, default `''` | Actual end time. |
| `actual_break_start` | TEXT, default `''` | Actual lunch 1 start. |
| `actual_break_end` | TEXT, default `''` | Actual lunch 1 end. |
| `notes` | TEXT, default `''` | Free-text notes on the line. |
| `sort_order` | INTEGER, default `0` | Order within the group. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created the line. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `break2_start` | TEXT, default `''` | Scheduled lunch 2 start. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break2_end` | TEXT, default `''` | Scheduled lunch 2 end. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `actual_break2_start` | TEXT, default `''` | Actual lunch 2 start. |
| `actual_break2_end` | TEXT, default `''` | Actual lunch 2 end. |

### `overhead_labor_templates`

*Schema:* app

A recurring overhead shift pattern (position × quantity on chosen weekdays within a date range). 'Generate' creates overhead_labor_requests (and groups/projects by default_group_name) for every matching date in a requested range, idempotently skipping duplicates, and records how far it has generated.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Template name. |
| `position_id` | INTEGER, → job_positions.id (SET NULL) | Job position the generated lines request. |
| `quantity` | INTEGER, default `1` | Number of lines created per matching day. |
| `days_of_week` | TEXT, default `''` | CSV of weekday digits, 0=Sun … 6=Sat; empty = generates nothing. |
| `start_date` | DATE | First date the template applies; NULL = open. |
| `end_date` | DATE | Last date the template applies; NULL = open. |
| `in_time` | TEXT, default `''` | Call time for generated lines. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `out_time` | TEXT, default `''` | Out time for generated lines. Shift time 'HH:MM' or '' (written via _labor_time()); legacy free text tolerated. |
| `break_start` | TEXT, default `''` | Lunch 1 start for generated lines. |
| `break_end` | TEXT, default `''` | Lunch 1 end for generated lines. |
| `default_group_name` | TEXT, default `'Overhead'` | Group (and overhead project) name the lines land in; created on first generate if missing. |
| `default_contact_name` | TEXT, default `''` | Contact name given to auto-created groups/projects. |
| `default_contact_email` | TEXT, default `''` | Contact e-mail for auto-created groups/projects. |
| `default_contact_phone` | TEXT, default `''` | Contact phone for auto-created groups/projects. |
| `default_project_notes` | TEXT, default `''` | Notes for auto-created groups/projects. |
| `is_active` | INTEGER, default `1` | 1 = applied by 'generate all'; 0 = paused. |
| `last_generated_through` | DATE | Latest date a generate run has covered; bumped forward only. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `break2_start` | TEXT, default `''` | Lunch 2 start for generated lines. |
| `break2_end` | TEXT, default `''` | Lunch 2 end for generated lines. |

### `overhead_projects`

*Schema:* app

A bucket of non-show crew work in Overhead & Project Crew (house overhead, a client project, or, since 3.66.0, the crew bucket of one Projects-module project). Overhead labor groups point at it for roll-up and colour; templates auto-create one by group name. Deleting the linked project nulls pm_project_id and keeps the bucket, since its shifts are technicians' work history.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Unique project/bucket name; groups are linked to it by name. |
| `description` | TEXT, default `''` | Free-text description. |
| `client_name` | TEXT, default `''` | Client the work is for, if any. |
| `billing_code` | TEXT, default `''` | Free-text billing/account code. |
| `contact_name` | TEXT, default `''` | Default contact name for the work. |
| `contact_email` | TEXT, default `''` | Default contact e-mail. |
| `contact_phone` | TEXT, default `''` | Default contact phone. |
| `project_notes` | TEXT, default `''` | Free-text notes. |
| `color` | TEXT, default `''` | Display colour (hex) used on the Labor Scheduler and Home timeline; '' = default. |
| `archived` | INTEGER, default `0` | 1 = archived (hidden from active lists); 0 = active. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `pm_project_id` | INTEGER | Projects-module project this is the crew bucket for (pm_projects.id, no FK, unique when set). NULL = ordinary overhead. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

*Keys / constraints:* `UNIQUE (name)`; `UNIQUE (pm_project_id) WHERE (pm_project_id IS NOT NULL)`

### `pay_rate_levels`

*Schema:* app

Named technician pay/billing rate levels (each technician points at one). Pay-rate routes are admin-only. A line's cost uses the assigned technician's level rate (snapshotted on settlement / overhead lines); unassigned lines are estimated at the highest level flagged include_in_estimate.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Level name. |
| `hourly_rate` | DOUBLE PRECISION, default `0.0` | Billable hourly rate in dollars for technicians at this level (overtime at 1.5×). |
| `include_in_estimate` | INTEGER, default `1` | 1 = counts toward the 'highest rate' used to estimate unassigned lines (_estimate_hourly_rate); 0 = ignored there (e.g. test/placeholder levels). |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `position_categories`

*Schema:* app

Named groups that organise job positions in Settings → Job Positions and position pickers. Ordered by sort_order.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Category name. |
| `is_venue` | INTEGER, default `0` | 1 = category is left out of the Settings → Job Positions category list; no current app.py code sets it (only filters on it). 0/NULL = normal. |
| `sort_order` | INTEGER, default `0` | Display order. |

### `post_show_labor`

*Schema:* app

The labor settlement: billable ACTUAL lines for a show, copied from labor_requests only when someone presses Settle Now or Re-sync (_pull_and_mark_settled; never auto-snapshotted since 3.6.0). The PM edits actual times here without touching the scheduler; _calc_post_show_labor_cost bills it on the Final / Combined Invoice. Also holds manually added-hours lines.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | The show being settled. |
| `source_request_id` | INTEGER, → labor_requests.id (SET NULL) | The labor_requests line this was pulled from; NULL for added-hours lines or if the request was deleted. |
| `position_id` | INTEGER, → job_positions.id (SET NULL) | Job position billed. |
| `work_date` | DATE | Date worked. |
| `sched_in_time` | TEXT, default `''` | Scheduled call time at pull (read-only reference). 'HH:MM' or ''. |
| `sched_out_time` | TEXT, default `''` | Scheduled out time at pull (read-only reference). |
| `sched_break_start` | TEXT, default `''` | Scheduled lunch 1 start at pull; compared with actuals in Reports → Break Exceptions. |
| `sched_break_end` | TEXT, default `''` | Scheduled lunch 1 end at pull. |
| `sched_break2_start` | TEXT, default `''` | Scheduled lunch 2 start at pull. |
| `sched_break2_end` | TEXT, default `''` | Scheduled lunch 2 end at pull. |
| `sched_crew_name` | TEXT, default `''` | Scheduled technician's name at pull (reference). |
| `in_time` | TEXT, default `''` | Actual billable start time; blank actuals compute 0 hours. |
| `out_time` | TEXT, default `''` | Actual billable end time. |
| `break_start` | TEXT, default `''` | Actual lunch 1 start. |
| `break_end` | TEXT, default `''` | Actual lunch 1 end. |
| `break2_start` | TEXT, default `''` | Actual lunch 2 start. |
| `break2_end` | TEXT, default `''` | Actual lunch 2 end. |
| `pay_rate_snapshot` | DOUBLE PRECISION | Hourly rate frozen at pull time so later rate edits don't rewrite the invoice. |
| `notes` | TEXT, default `''` | PM's notes on the line. |
| `is_added_hours` | INTEGER, default `0` | 1 = manually added hours line (prep work etc., 2.44.0) billed from manual_hours, not times, and excluded from OT allocation; 0 = pulled line. |
| `manual_hours` | DOUBLE PRECISION | Hours billed on an added-hours line; NULL on ordinary lines. |
| `crew_member_id` | INTEGER | 'Worked by' technician (no FK); pre-filled with the scheduled tech, tracking + OT identity only, never printed on paperwork. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `show_external_labor`

*Schema:* app

External / IATSE labor on a show (3.92.0): a vendor's labor bill (an IATSE call, an outside crew company) with an optional paperwork file, entered on the Labor Requests tab. Counted as LABOR, never as a rental: both billing engines (_calc_labor_cost_for_show and _calc_post_show_labor_cost) append these rows through _external_labor_lines, so they reach the Labor tab's cost summary, the labor estimate / pre-show estimate / Final / Combined invoices (Final and Combined only once the show's labor is settled), reports, variance, the weekly summary and Projects figures without being added anywhere else. Partial invoices bill a row by work_date (undated only with the undated charges). The paperwork (file_store kind `labor_files`) is appended to the pre-show estimate and settled Final / Combined invoices (PDF as-is, Excel / ODS converted by LibreOffice, CSV never). Writes never touch asset approval. Hard delete; cascades with the show; moves with a show merge; never copied by Clone show.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show the labor was billed to. |
| `description` | TEXT, NOT NULL, default `''` | What the line is (e.g. "IATSE load-in crew"); required, ≤ 500 characters. |
| `vendor` | TEXT, default `''` | Who billed it (union local, crew company); '' = not given. |
| `work_date` | DATE | Day the labor was worked; NULL = undated (billed with a partial invoice's undated charges). |
| `cost` | DOUBLE PRECISION, default `0` | Amount billed in dollars (≥ 0, rounded to cents). |
| `file_data` | BYTEA | Paperwork bytes (DB copy); NULL when only in S3 or no file. Read only via file_store.read_bytes('labor_files', …). |
| `file_name` | TEXT, default `''` | Stored (secure_filename) name of the paperwork; '' = no file. |
| `mime_type` | TEXT, default `''` | Type decided from the file's bytes at upload (project_docs.sniff): application/pdf, an Excel / ODS spreadsheet type, or text/csv; '' = no file. |
| `s3_key` | TEXT | S3 object key `external-labor/<id>/<name>`; NULL = no S3 copy. |
| `content_sha256` | TEXT | SHA-256 of the file's content, for S3 <-> DB verification; NULL = no file. |
| `sort_order` | INTEGER, default `0` | Order of entry on the show (lines list by work date, then this). |
| `created_by` | INTEGER, → users.id (SET NULL) | Who added the line; NULL once that account is deleted. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last edit (DB clock). |

### `show_labor_billable_items`

*Schema:* app

Which billable extras apply to a show: one row per show × item (row present = selected). Replaced wholesale when the PM saves the selection; copied by clone show and merge. Cascades with the show or the item.

| Column | Type | Notes |
|---|---|---|
| `show_id` | INTEGER PK, → shows.id (CASCADE) | The show. |
| `billable_item_id` | INTEGER PK, → labor_billable_items.id (CASCADE) | The billable extra selected for this show. |

*Keys / constraints:* `PRIMARY KEY (show_id, billable_item_id)`

### `show_labor_days`

*Schema:* app

Per-show, per-date labor info: the PM covering that day and day-specific notes. Written only by PUT /shows/<id>/labor-days (serialized per show); the schedule's Day PM bar and the Labor tab's Day PM are this one value. Shown on Labor Overview, Labor Scheduler, the show's labor tab and the schedule PDF.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | The show. |
| `work_date` | DATE, NOT NULL | The day these notes apply to (one row per show per date). |
| `cover_pm` | TEXT, default `''` | Covering production manager's contact NAME (matched to contacts by _name_key); '' = the show PM. |
| `day_notes` | TEXT, default `''` | Free-text notes for that day's labor. |
| `updated_by` | INTEGER | User id of the last editor (no FK). |
| `updated_at` | TIMESTAMP | When last saved. |

*Keys / constraints:* `UNIQUE (show_id, work_date)`

## Assets (gear) & piano tuning

Asset catalog (categories → types → units), show rental lines, external rentals, maintenance / service logs, company rates, asset dashboards and the Piano Tuning module.

### `asset_categories`

*Schema:* app

Top level of the Asset Manager catalog (Categories → Groups → Items). Each asset type belongs to one category; deleting a category cascades to its types. A category named like 'Piano' also marks piano models for the Piano Tuning module (inventory categories only).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Category name shown in the Asset Manager and Add Asset browser. |
| `sort_order` | INTEGER, default `0` | Display order (ascending). |
| `is_external_rental` | INTEGER, default `0` | 1 = an External Rentals category (3.93.0): its types are priced vendor items, NOT inventory — no units, show_assets lines, system / package links or company rates; left out of every inventory picker / availability / dashboard / report (app.py `_inv_cat_sql` / `_inv_type_sql`) and read only by estimates (`_external_rental_catalog()`). 0 = inventory. Changing it is refused while any of its types has units, show lines, system links or company rates. Not editable in DB Tools. |

### `asset_company_rates`

*Schema:* app

Special asset rates for a Performance Company (3.8.0): per type and company, optionally limited to a month range (3.19.0), so one company may hold several non-overlapping periods per type (_save_company_rates refuses overlaps). A show line takes the card in effect on its rental start via _company_rate_on; pricing goes through _price_asset_line. Listed in Asset Manager → Company Rates.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `asset_type_id` | INTEGER, NOT NULL, → asset_types.id (CASCADE) | Asset type the special rate applies to. |
| `company` | TEXT, NOT NULL | Performance Company name (Arts Group / dropdown value), matched case/space-insensitively via _company_key. |
| `rental_cost` | DOUBLE PRECISION, default `0.0` | Special daily rate in dollars. |
| `weekly_rate` | DOUBLE PRECISION, default `0.0` | Special weekly rate in dollars. |
| `start_month` | DATE | 1st of the first month in effect; NULL = open start. |
| `end_month` | DATE | 1st of the last month in effect (runs to that month's end); NULL = open end. |
| `updated_by` | INTEGER | User id who last saved the rate. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last saved (DB clock). |

### `asset_dashboards`

*Schema:* app

User-built dashboards (Dashboards page) made of widgets such as asset availability, by category / by show, reservation timeline, venue overview and saved reports. Owned by one user; may be published at /d/<slug> as a view-only public page (read-only accounts cannot publish).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | Owner. |
| `name` | TEXT, NOT NULL, default `'My Dashboard'` | Dashboard name. |
| `is_public` | INTEGER, default `0` | 1 = published at /d/<public_slug> (readable without sign-in). |
| `public_slug` | TEXT | Random URL token for the public link; NULL when not public (cleared on unpublish). |
| `layout` | TEXT, default `'combined'` | Legacy single-view type (e.g. 'combined', 'by_category', 'by_show'); kept as the first widget's type and used when config has no widgets. |
| `config_json` | TEXT, default `'{}'` | JSON config; 'widgets' = list of widget dicts (type, saved_report_id, …), max 40. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last saved (DB clock). |

*Keys / constraints:* `UNIQUE (public_slug)`

### `asset_items`

*Schema:* app

One physical unit of an asset type (identified by barcode / serial). Units drive availability counts (non-retired minus maintenance minus reserve) and can be pinned to show lines. Managed in the Asset Manager; retiring sets status 'retired' rather than deleting, and DB Tools refuses deletes that would orphan history.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `asset_type_id` | INTEGER, NOT NULL, → asset_types.id (CASCADE) | The type / model this unit is. |
| `barcode` | TEXT, default `''` | Unit barcode / serial; shown as 'Unit <barcode>' (piano S/N). |
| `status` | TEXT, default `'available'` | 'available' \| 'maintenance' (open asset_maintenance record) \| 'retired'. |
| `condition` | TEXT, default `'good'` | 'excellent' \| 'good' \| 'fair' \| 'poor' \| 'retired'. |
| `year_purchased` | INTEGER | Purchase year; NULL = unknown. |
| `purchase_value` | DOUBLE PRECISION | Purchase price in dollars; NULL = unknown. |
| `depreciation_years` | INTEGER | Depreciation period in years; NULL = not set. |
| `warranty_expires` | DATE | Warranty end date; NULL = none / unknown. |
| `depreciation_start_date` | DATE | Date depreciation starts; NULL = not set. |
| `replacement_cost` | DOUBLE PRECISION | Replacement cost in dollars; NULL = not set. |
| `is_container` | INTEGER, default `0` | 1 = this unit is a container (case / rack) that other units can sit in. |
| `container_item_id` | INTEGER, → asset_items.id (SET NULL) | Container unit this unit is stored in; NULL = not in a container. |
| `system_type_id` | INTEGER, → asset_types.id (SET NULL) | System / Package type this unit is assigned to as a component; NULL = unassigned (counted per system in the members list). |
| `sort_order` | INTEGER, default `0` | Display order within its type. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `asset_logs`

*Schema:* app

Per-unit history log (notes, damage, service, usage) shown on the unit in the Asset Manager. Written by asset managers; one 'service' entry per COMPLETED piano tuning is owned by _sync_piano_service_log (linked by piano_tuning_id) and removed if the tuning leaves 'completed'.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `asset_item_id` | INTEGER, NOT NULL, → asset_items.id (CASCADE) | Unit the entry is about. |
| `user_id` | INTEGER, → users.id (SET NULL) | Who wrote the entry; NULL if the user was deleted. |
| `log_date` | DATE, NOT NULL | Date the entry refers to. |
| `log_type` | TEXT, NOT NULL, default `'note'` | 'note' \| 'damage' \| 'service' \| 'usage'. |
| `body` | TEXT, NOT NULL, default `''` | Entry text. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `piano_tuning_id` | INTEGER | Completed piano tuning that owns this service entry; NULL = an ordinary manual entry. |

### `asset_maintenance`

*Schema:* app

Maintenance records: a unit taken out of service. Starting maintenance resolves any open record, inserts an 'in_progress' one and sets asset_items.status='maintenance'; resolving closes it and returns the unit to 'available'. Asset-manager actions, audited (ASSET_MAINT_START / ASSET_MAINT_RESOLVE).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `asset_item_id` | INTEGER, NOT NULL, → asset_items.id (CASCADE) | Unit in maintenance. |
| `removed_by` | INTEGER, → users.id (SET NULL) | User who took the unit out of service; NULL if deleted. |
| `reason` | TEXT, default `''` | Why it was removed. |
| `notes` | TEXT, default `''` | Notes; resolving may replace them with resolution notes. |
| `status` | TEXT, default `'in_progress'` | 'in_progress' \| 'resolved'. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When maintenance started (DB clock). |
| `resolved_at` | TIMESTAMP | When resolved (DB clock); NULL while in progress. |

### `asset_type_system_members`

*Schema:* app

Bill of materials for System / Package kit types: one row per component type in a kit. A show line booking a kit creates indirect demand on each component (_component_demand_many). Edited in Asset Manager → Systems & Packages.

| Column | Type | Notes |
|---|---|---|
| `system_type_id` | INTEGER PK, → asset_types.id (CASCADE) | The kit (System / Package) type. |
| `component_type_id` | INTEGER PK, → asset_types.id (CASCADE) | A component type included in the kit. |
| `sort_order` | INTEGER, default `0` | Display order of components within the kit. |
| `quantity` | INTEGER, default `1` | How many of the component one kit contains. |

*Keys / constraints:* `PRIMARY KEY (system_type_id, component_type_id)`

### `asset_types`

*Schema:* app

One row per rentable gear model (an 'item' in the catalog), a group heading (a type other types point at via parent_type_id), or a kit (System / Package whose contents live in asset_type_system_members). Edited by asset managers in the Asset Manager; types are retired, not deleted, so past show lines keep their names. Photo bytes follow the file_store redundancy rules (kind asset_types: photo / photo_s3_key).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `category_id` | INTEGER, NOT NULL, → asset_categories.id (CASCADE) | Category this type belongs to. |
| `parent_type_id` | INTEGER, → asset_types.id (SET NULL) | Group (parent type) this item sits under; NULL = top level. A type with children is a group heading, not bookable as an item. |
| `name` | TEXT, NOT NULL | Type / model display name. |
| `manufacturer` | TEXT, default `''` | Manufacturer, free text. |
| `model` | TEXT, default `''` | Model number / name, free text. |
| `photo` | BYTEA | Photo bytes (DB copy); may be NULL when only the S3 copy exists. Read via file_store.read_bytes. |
| `photo_mime` | TEXT, default `''` | MIME type of the photo. |
| `photo_s3_key` | TEXT | S3 object key of the photo; NULL = no S3 copy. |
| `content_sha256` | TEXT | SHA-256 of the photo's uncompressed content, used to verify S3 <-> DB copies. |
| `storage_location` | TEXT, default `''` | Where the gear is stored; picked from warehouse_locations names (stored as text). Hidden from public / PM catalogs. |
| `rental_cost` | DOUBLE PRECISION, default `0.0` | Standard daily rate in dollars (for consumables: flat per-item price). |
| `weekly_rate` | DOUBLE PRECISION, default `0.0` | Standard weekly rate in dollars; feeds the smart-cap pricing in _compute_locked_price. |
| `reserve_count` | INTEGER, default `0` | Units held back as spares, subtracted from availability. |
| `is_consumable` | INTEGER, default `0` | 1 = consumable (bought/used, billed flat per item, not by rental window). |
| `is_system` | INTEGER, default `0` | 1 = System kit made of component types (asset_type_system_members). |
| `is_package` | INTEGER, default `0` | 1 = Package kit made of component types; treated like a System for demand (kit = is_system or is_package). |
| `is_kit` | INTEGER, default `0` | Not read by current app code (only defined in init_db). |
| `track_quantity` | INTEGER, default `1` | 1 = stock is counted; 0 on a consumable = unlimited stock (availability not tracked). |
| `supplier_name` | TEXT, default `''` | Supplier name; manager-only (never sent to PM / public catalogs). |
| `supplier_contact` | TEXT, default `''` | Supplier contact info; manager-only. |
| `is_retired` | INTEGER, default `0` | 1 = retired type: hidden from pickers, kept for history. |
| `retired_at` | TIMESTAMP | When the type was retired (DB clock); NULL = live. |
| `hide_from_pm` | INTEGER, default `0` | 1 = hidden from the show-page Add Asset picker for everyone; does not hide lines already on a show. |
| `allow_unit_selection` | INTEGER, default `0` | 1 = a show line may pin a specific unit (asset_items row); enables per-unit availability. |
| `sort_order` | INTEGER, default `0` | Display order within its category / group. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `ext_rate` | DOUBLE PRECISION, default `0` | External-rental items only (category `is_external_rental = 1`, 3.93.0): the vendor price per `ext_rate_basis` unit. Unused (0) on inventory types. |
| `ext_rate_basis` | TEXT, default `'flat'` | External-rental items only: `flat` (once × qty), `day` (× days) or `week` (× ceil(days / 7)). |
| `description` | TEXT, default `''` | The item's **Notes** (3.93.0, every type, ≤ 4000): what it includes / what a price assumes. Shown in the Asset Manager details, the show's Add Asset browser (picker column) and the external-rental pickers, and copied as an estimate line's note (rental and catalog-gear lines). On an external item `supplier_name` is the VENDOR shown to PMs in the external-rental catalog (supplier_contact stays manager-only); the inventory flags are forced off (not a kit, no unit picking, track_quantity 0, reserve 0, no storage location). |

### `fire_watches`

*Schema:* app

Fire Watch module (module key fire_watch, `fire_watch_module.py`): one fire watch = one special effects permit + one PDF form for a show, ONE person, and a list of `times` (a show has at most one open = requested / seen / sent; checked by the app, no constraint; shows from before 3.113.0 can have more). A PM requests it on a show, or the fire watch manager adds a show-less 'House' one (show_id NULL). Status flow requested (shown as "Submitted") → seen → sent → completed, or cancelled. A show watch that is not cancelled owns one read-only schedule row for each time (schedule_rows.fire_watch_id) and, when it has a cost, one show_external_rentals line. Settings are the `fire_watch_*` keys of app_settings (permit fees `permit_short` / `permit_standard`, watch prices `rate_first` / `rate_hour`, `price_mode` = `block` (default) or `hour` for the price of new watches; the old `rate_short` / `rate_standard` are not read since 3.111.0; notice days, `lead_min` / `after_min` / `show_min` = minutes for the suggested times, effect list, PDF form, recipients, auto-complete). Writes syslog FIRE_WATCH_*.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, → shows.id (CASCADE) | Show the watch is for; NULL = House fire watch (no schedule row, no charge). |
| `purpose` | TEXT, default `''` | What a House watch is for (free text); '' for show watches. |
| `venue` | TEXT, default `''` | Venue / room of the watch (starts as the show's venue). |
| `watch_date` | DATE, NOT NULL | Date of the first time in `times` (kept in step by the app; for sort, search and the notice). |
| `start_time` | TEXT, default `''` | Start 'HH:MM' of the first time in `times`. |
| `blocks` | INTEGER, NOT NULL, default `1` | Legacy (before 3.111.0): number of 4-hour blocks, 1–12. Read only when `hours` is NULL; never written. |
| `hours` | INTEGER | Legacy (3.111.0–3.112.0): length in hours. Read only when `times` is ''; NULL = blocks × 4. Set to NULL when `times` is written. |
| `times` | TEXT, default `''` | When the guard is there: one `YYYY-MM-DD HH:MM-HH:MM` on each line, in order, never overlapping. An end at or before the start is on the next day. '' = a row from before 3.113.0: one time from watch_date, start_time and hours / blocks. |
| `last_end` | TIMESTAMP | End of the last time (local wall clock); NULL when `times` is ''. For automatic completion and the rundown. |
| `notices` | TEXT, default `''` | JSON object {day of a time: day it was requested}, both ISO dates; a day that is not listed (or '') = notice_date. Thus, a day that a PM adds and removes again does not lose the notice of the other days. |
| `effect` | TEXT, default `''` | Types of effect, as picked from the effect list then (name snapshot), joined with ' + '. |
| `notes` | TEXT, default `''` | PM's notes. |
| `status` | TEXT, NOT NULL, default `'requested'` | 'requested' (shown as Submitted) \| 'seen' \| 'sent' \| 'completed' \| 'cancelled'. |
| `notice_date` | DATE | Day the notice counts from (Python local date): the request date, or the entry of the first date in `notices`. watch_date − notice_date ≤ the notice days → short-notice permit. |
| `rate_type` | TEXT, default `''` | 'short' \| 'standard': the permit type (before 3.111.0: the rate) that applied when the cost was last calculated. |
| `rate_amount` | DOUBLE PRECISION | Legacy (before 3.111.0): the rate for one 4-hour block. NULL on a row priced by the permit rule. |
| `permit_amount` | DOUBLE PRECISION | Special effects permit fee, as it was when priced; NULL = not set, or an old row. A settings change never rewrites it. |
| `first_amount` | DOUBLE PRECISION | Price of one 4-hour block (`price_mode` 'block'), or of the first 4 hours of each time, the minimum ('hour'), as it was when priced; NULL as above. |
| `hour_amount` | DOUBLE PRECISION | Price of each hour of a time after 4 (a part counts as an hour), as it was when priced; NULL as above, and always NULL when `price_mode` is 'block'. |
| `price_mode` | TEXT, default `''` | How the times are priced (3.116.0), as it was when priced: 'block' = each time costs full 4-hour blocks, a part counts as a block; 'hour' or '' = the first 4 hours, then each hour. A settings change never rewrites it. Read it with `_mode()`: 'block' with an hour_amount is an old backup and reads as 'hour'. |
| `attachment_id` | INTEGER | show_attachments.id of the last form that the app put in the show's files (3.116.0); a newer form or a cancellation archives it. Plain ref, no FK: the file can be archived or purged. NULL = none (House, not sent, or no PDF form). |
| `cost` | DOUBLE PRECISION | Cost in dollars; NULL = not known (a price is not set). |
| `cost_override` | INTEGER, default `0` | 1 = the manager typed the cost; 0 = cost is permit_amount + (number of times) × first_amount + (hours after 4 of each time) × hour_amount, or with `price_mode` 'block' permit_amount + (4-hour blocks of all times) × first_amount (old rows: blocks × rate_amount). |
| `bill_on_invoice` | INTEGER, default `0` | 1 = the cost is billed on the show's invoices; 0 = shown as a show expense only. Manager-only. |
| `manager_notes` | TEXT, default `''` | Fire watch manager's private notes; never returned to non-managers or indexed in search. |
| `form_values` | TEXT, default `'{}'` | JSON object {PDF field name: value}: boxes of the PDF form the manager changed by hand ('' = printed blank). A box not listed prints its mapped value. |
| `requested_by` | INTEGER | User id who made the request. |
| `requested_by_name` | TEXT, default `''` | Name of that person when the request was made (outlives the account). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was requested (DB clock). |
| `seen_at` | TIMESTAMP | When it first left 'requested' (DB clock); cleared when it goes back. |
| `sent_at` | TIMESTAMP | When it first went to sent / completed (DB clock); cleared when it goes back to requested / seen. |
| `sent_by` | INTEGER | User id who moved it to sent. |
| `completed_at` | TIMESTAMP | When marked completed (DB clock); cleared if it leaves completed. |
| `cancel_requested_at` | TIMESTAMP | When the PM asked for cancellation (DB clock); NULL = no pending request. |
| `cancel_requested_by` | INTEGER | User id who asked for cancellation. |
| `cancel_request_note` | TEXT, default `''` | PM's note with the cancellation request. |
| `email_state` | TEXT, default `''` | E-mail of the PDF form: '' (never) \| 'sending' (claimed; older than 10 minutes = treated as 'uncertain') \| 'sent' \| 'failed' \| 'uncertain' (the mail server did not confirm). |
| `email_state_at` | TIMESTAMP | When email_state last changed (DB clock). |
| `emailed_at` | TIMESTAMP | When the form was last e-mailed (DB clock); NULL = never. |
| `emailed_by` | INTEGER | User id who e-mailed it. |
| `emailed_to` | TEXT, default `''` | Addresses it was e-mailed to, comma-separated. |
| `updated_by` | INTEGER | User id of the last editor. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last edited (DB clock). |

### `piano_tunings`

*Schema:* app

Piano Tuning module (module key piano_tuning): a tuning request from a PM on a show, or a show-less 'house' tuning (show_id NULL) created by the piano manager. Status flow requested → seen → scheduled → completed, or cancelled. A dated non-cancelled show tuning owns one read-only schedule row (schedule_rows.piano_tuning_id) and, with cost or paperwork, one show_external_rentals line; a completed one owns one asset_logs service entry. Writes syslog PIANO_*.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, → shows.id (CASCADE) | Show the tuning is for; NULL = house tuning (no schedule row, no charge). |
| `purpose` | TEXT, default `''` | House tuning purpose: 'Maintenance' \| 'Rehearsal' \| 'Recording' \| 'Event' \| 'Seasonal' \| 'Other'; '' for show tunings. |
| `status` | TEXT, NOT NULL, default `'requested'` | 'requested' \| 'seen' \| 'scheduled' \| 'completed' \| 'cancelled' (legacy 'sent' read as 'scheduled'). |
| `location` | TEXT, default `''` | Legacy; no longer set or shown (a tuning is always on the stage). |
| `piano` | TEXT, default `''` | Name snapshot of the piano: '<model> · S/N <barcode>' when a unit is picked; free text only when no Piano category exists. Every display reads this. |
| `piano_asset_type_id` | INTEGER | Piano model (asset type) picked. |
| `piano_asset_item_id` | INTEGER | Specific piano unit (S/N); NULL = any unit. Cleared when the model changes. |
| `piano_vendor_id` | INTEGER | Vendor picked from piano_vendors. |
| `cancel_requested_at` | TIMESTAMP | When the PM asked for cancellation (DB clock); NULL = no pending request. |
| `cancel_requested_by` | INTEGER | User id who asked for cancellation. |
| `cancel_request_note` | TEXT, default `''` | PM's note with the cancellation request. |
| `requested_date` | DATE | Date the PM asked for. |
| `requested_time` | TEXT, default `''` | Time the PM asked for (HH:MM text). |
| `notes` | TEXT, default `''` | PM's request notes. |
| `vendor` | TEXT, default `''` | Vendor name snapshot at time of picking. |
| `tuning_date` | DATE | Scheduled tuning date (set by the manager); setting it moves the status to scheduled. |
| `tuning_start` | TEXT, default `''` | Scheduled start time (HH:MM text). |
| `tuning_end` | TEXT, default `''` | Legacy end time; no longer set or shown. |
| `cost` | DOUBLE PRECISION | Tuning cost in dollars; NULL = not set. |
| `bill_on_invoice` | INTEGER, default `0` | 1 = the cost is billed on the Final / Combined Invoice; 0 = shown as a show expense only. Manager-only. |
| `manager_notes` | TEXT, default `''` | Piano manager's private notes; never returned to non-managers or indexed in search. |
| `requested_by` | INTEGER | User id who made the request. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the request was created (DB clock). |
| `sent_at` | TIMESTAMP | When it first went to scheduled/completed (sent to vendor, DB clock); cleared if moved back to requested/seen. |
| `sent_by` | INTEGER | User id who moved it to scheduled. |
| `completed_at` | TIMESTAMP | When marked completed (DB clock); cleared if it leaves completed. |
| `updated_by` | INTEGER | User id of the last editor. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last edited (DB clock). |

### `piano_vendors`

*Schema:* app

Piano tuning vendors maintained by the piano manager on /piano-tuning. Tunings store the picked id plus a name snapshot (piano_tunings.vendor). Vendors are archived (is_active = 0), never deleted.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Vendor name. |
| `typical_price` | DOUBLE PRECISION | Typical tuning price in dollars; fills an empty cost in the tuning form (client-side). NULL = none. |
| `contact` | TEXT, default `''` | Vendor contact details. |
| `notes` | TEXT, default `''` | Notes about the vendor. |
| `is_active` | INTEGER, default `1` | 1 = active; 0 = archived (hidden from pickers). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

### `show_assets`

*Schema:* app

Gear lines on a show's Assets tab: a type (and optionally a pinned unit) booked for a rental window at a locked per-unit price. Every write path calls _reset_asset_approval (re-approval + manager notification); availability is checked before and after commit. Billed on asset / final / combined invoices (line total = locked_price × quantity), except is_hidden lines.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show the line belongs to. |
| `asset_type_id` | INTEGER, NOT NULL, → asset_types.id (CASCADE) | Booked type (may be a System / Package kit). |
| `asset_item_id` | INTEGER, → asset_items.id (SET NULL) | Pinned unit; NULL = any unit of the type. Pinned lines always have quantity 1. |
| `quantity` | INTEGER, default `1` | Number of units booked. |
| `rental_start` | DATE | First rental day; NULL falls back to a 1-day window in pricing. |
| `rental_end` | DATE | Last rental day (inclusive). |
| `locked_price` | DOUBLE PRECISION, default `0.0` | Per-unit price in dollars for the whole window, locked at add / re-date (or an approver's override). |
| `original_locked_price` | DOUBLE PRECISION | Price computed at add / last re-price; differs from locked_price when hand-priced (_asset_line_hand_priced). |
| `is_hidden` | INTEGER, default `0` | 1 = line hidden (not billed, not in search / tags); set by the user from the Assets tab. |
| `notes` | TEXT, default `''` | Line notes (taggable). |
| `added_by` | INTEGER, → users.id (SET NULL) | User who added the line; NULL if deleted. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the line was added (DB clock). |
| `rate_company` | TEXT | Performance Company whose special rate priced this line; NULL = standard rate. |

### `show_external_rentals`

*Schema:* app

Gear rented from outside suppliers for a show: a description, cost and optional PDF quote/invoice (file_store kind show_external_rentals: pdf_data / s3_key). Shown on the Assets tab and billed on asset estimate / final / combined invoices. A row with piano_tuning_id is the piano tuning's charge + paperwork, kept only by _sync_piano_external_rental; a row with fire_watch_id is a fire watch's charge (no paperwork), kept only by fire_watch_module.sync_charge. The normal edit/delete routes 409 on both and they are billed only when bill_on_invoice = 1 on the tuning / the watch.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show the rental belongs to. |
| `description` | TEXT, NOT NULL, default `''` | What was rented (or the piano tuning text). |
| `cost` | DOUBLE PRECISION, default `0.0` | Cost in dollars. |
| `pdf_data` | BYTEA | Attached PDF bytes (DB copy); NULL when only in S3 or no file. Read via file_store.read_bytes. |
| `pdf_filename` | TEXT, default `''` | Original filename of the attached PDF; '' = none. |
| `s3_key` | TEXT | S3 object key of the PDF; NULL = no S3 copy. |
| `content_sha256` | TEXT | SHA-256 of the PDF's uncompressed content, for S3 <-> DB verification. |
| `sort_order` | INTEGER, default `0` | Display order on the show. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |
| `piano_tuning_id` | INTEGER | Piano tuning this line represents; NULL = not a piano line. |
| `fire_watch_id` | INTEGER | Fire watch this line represents; NULL = not a fire watch line. A line with neither id is an ordinary external rental. |

### `warehouse_locations`

*Schema:* app

Admin-maintained list of storage locations offered when setting an asset type's storage location. Types store the location NAME as text (asset_types.storage_location), not an id.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Location name (unique). |
| `sort_order` | INTEGER, default `0` | Display order (ascending). |

*Keys / constraints:* `UNIQUE (name)`

## E-mail, file storage, integrations, AI, guest comments & Inbox

E-mail logs and stored messages, file-storage migration runs, Prism and Spot integrations, the AI job queue, Guest Comments and the private Inbox (chat).

### `ai_jobs`

*Schema:* app

AI job queue (ai_module.py, 3.55.0): every AI call is a row here — kinds extract, weekly_postshow, guest_review, pm_action_items, pull_model. Claimed FOR UPDATE SKIP LOCKED only by a worker whose own probe passes (inference claims also take an ai_sessions slot); stale running jobs are re-queued (≤ 2 attempts) or interrupted, queued ones nobody takes error out. All timestamps are the DB clock. Privacy: payloads are nulled when a job ends, extract results within the hour, transcripts after 30 days; text never goes to syslog/audit. `hourly_trim` deletes old non-weekly jobs after 7 days and keeps the newest 100 weekly runs; deleting a show wipes jobs naming it.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id (job id the browser polls). |
| `kind` | TEXT, NOT NULL | 'extract' \| 'weekly_postshow' \| 'guest_review' \| 'pm_action_items' \| 'ai_chat' (Settings → AI → Chat, 3.96.0: payload {target} only, no transcript) \| 'pull_model'. |
| `status` | TEXT, NOT NULL, default `'queued'` | 'queued' \| 'running' \| 'done' \| 'error' \| 'cancelled' \| 'interrupted'. |
| `test_mode` | INTEGER, NOT NULL, default `0` | 1 = created on a TEST_MODE server; only test servers claim it (and vice versa). |
| `requested_by` | INTEGER, → users.id (SET NULL) | User who asked for it; NULL for automatic runs (e.g. the weekly e-mail). |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the job concerns (e.g. AI Extract); NULL for multi-show / non-show jobs. |
| `target_host` | TEXT | pull_model only: the server host name that must run the pull/load. |
| `period_start` | DATE | Weekly summary: first date of the week. |
| `period_end` | DATE | Weekly summary: last date of the week. |
| `with_labor` | INTEGER, NOT NULL, default `0` | Weekly summary: 1 = includes labor $ (only for viewers with labor-report rights). |
| `auto` | INTEGER, NOT NULL, default `0` | 1 = created automatically (weekly e-mail job), not by a person. |
| `stage` | TEXT | Human-readable progress stage shown in the UI (e.g. 'Starting', 'Done', 'Failed'). |
| `progress_done` | INTEGER, default `0` | Progress units completed (e.g. shows summarised). |
| `progress_total` | INTEGER, default `0` | Total progress units. |
| `claimed_by` | TEXT | Host name of the app server that claimed and ran the job. |
| `claimed_instance` | TEXT | Process instance id of the claiming worker; progress writes are guarded on it. |
| `model` | TEXT | Model stamped at claim; rewritten to the model(s) that really answered if different. |
| `ran_on` | TEXT | Where model calls were processed: 'AI node <host>', the app server's host, or both (3.66.5). |
| `attempts` | INTEGER, NOT NULL, default `0` | Times the job has been claimed; > 2 stale recoveries ends it as 'interrupted'. |
| `ai_session_id` | INTEGER | The ai_sessions slot this job holds while running (no FK). |
| `input_hash` | TEXT | Weekly summary: hash of the run's inputs, used to reuse an identical finished run. |
| `prompt_version` | INTEGER | Prompt version used: PROMPT_VERSION (weekly), GUEST_PROMPT_VERSION or PM_PROMPT_VERSION; NULL otherwise. |
| `show_ids` | TEXT | JSON list of show ids the job covers (weekly); used to wipe output when a show is deleted. |
| `payload_json` | TEXT | Job input (JSON); nulled when the job ends (pull_model keeps {target, action}). |
| `result_json` | TEXT | Job output (JSON); extract results cleared within the hour, weekly kept. |
| `partial` | INTEGER, NOT NULL, default `0` | 1 = finished 'done' but some parts used the deterministic fallback (budget ran out). |
| `error_code` | TEXT | Short error code on failure (e.g. 'no_ai_server', 'ai_busy', 'interrupted', 'module_off', 'show_deleted'). |
| `message` | TEXT | User-facing status / error message. |
| `cancel_requested` | INTEGER, NOT NULL, default `0` | 1 = a user asked to cancel; the worker stops at its next check. |
| `model_hash` | TEXT | Weekly: hash of exactly what the model is given (never labor), so with/without-labor runs and the e-mail share output; NULL if run on another model. |
| `transcript_json` | TEXT | Per-call record (messages sent, answer, ms, error) for Settings → AI → History; admin only, trimmed after 30 days, never kept for pm_action_items. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the job row was created (DB clock). |
| `queued_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was (re)queued (DB clock); queue timeouts compare against it. |
| `started_at` | TIMESTAMP | When it was last claimed (DB clock). |
| `heartbeat_at` | TIMESTAMP | Last progress heartbeat of the running worker (DB clock); stale → recovered. |
| `finished_at` | TIMESTAMP | When it reached a final status (DB clock). |

### `ai_sessions`

*Schema:* app

AI processing slots: one row per running inference job, inserted by `ai_module.claim()` in the same transaction as the job claim under `pg_advisory_xact_lock(hashtext('ai_sessions'))` — counting running rows enforces the cluster-wide `ai_max_sessions` limit. Kept alive by heartbeat; pruned to 'timeout' after 5 min silence. Counts and prunes are scoped by test_mode. Rows older than 30 days are deleted hourly.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id (referenced by ai_jobs.ai_session_id). |
| `user_id` | INTEGER, → users.id (SET NULL) | User who requested the job, if any. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the job concerns, if any. |
| `started_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the slot was taken (DB clock). |
| `ended_at` | TIMESTAMP | When it was released or timed out (DB clock). |
| `status` | TEXT, default `'running'` | 'running' \| 'done' \| 'timeout'. |
| `kind` | TEXT, default `'extract'` | The job kind holding the slot (e.g. 'extract', 'weekly_postshow'); weekly runs may hold at most limit − 1 slots. |
| `heartbeat_at` | TIMESTAMP | Last heartbeat from the job's worker (DB clock). |
| `test_mode` | INTEGER, NOT NULL, default `0` | 1 = slot of a TEST_MODE server; never counted or pruned by production (3.56.2). |

### `ai_chat_messages`

*Schema:* app

Settings → AI → Chat (3.96.0): one message of an admin's OWN conversation with an AI model. Each person sees only their own rows (no admin bypass); the text never reaches audit, syslog, URLs or DB-snapshot inspection (snapshot PRIVATE_TABLES + RESTORE_BLOCKED). The answer is written by the `ai_chat` ai_jobs run, which carries only `{target}` and keeps no transcript. At most 400 rows per person (oldest dropped on send); Clear deletes them all.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id (conversation order). |
| `user_id` | INTEGER, NOT NULL, → users.id (CASCADE) | Whose conversation. |
| `role` | TEXT, NOT NULL | 'user' (typed) \| 'assistant' (the model's answer). |
| `content` | TEXT, NOT NULL, default `''` | The message text (typed ≤ 8000 characters; answers ≤ 64 KB). |
| `target` | TEXT | Where it was sent / answered: 'local' (the Ollama of the server the person used) \| 'node' (the AI node). |
| `model` | TEXT | Model name asked / that answered. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When written (DB clock). |

### `ai_weekly_email_log`

*Schema:* app

Weekly AI summary e-mail ledger: one row per week, created by the leader-gated `weekly_email_tick` with INSERT … ON CONFLICT DO NOTHING and claimed by conditional status UPDATEs so the week is generated and delivered at most once. Since 3.85.0 it can wait for that week's guest comments before sending.

| Column | Type | Notes |
|---|---|---|
| `period_end` | DATE PK | Last date of the summarised week (the claim key). |
| `period_start` | DATE | First date of the week. |
| `job_id` | INTEGER, → ai_jobs.id (SET NULL) | The weekly_postshow ai_jobs run generating the summary. |
| `status` | TEXT, NOT NULL, default `'preparing'` | 'waiting' \| 'preparing' \| 'queued' \| 'sending' \| 'sent' \| 'skipped' (no shows) \| 'failed'. |
| `recipients` | INTEGER, default `0` | Number of recipients the e-mail went to. |
| `message` | TEXT | Status note (waiting deadline, 'sent without guest comments', failure reason). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the week's row was created (DB clock). |
| `sent_at` | TIMESTAMP | When it was sent (DB clock); NULL until sent. |

### `chat_messages`

*Schema:* app

One message in a Messages thread. Private like its thread (body never in audit, syslog or snapshots). A message in a posting thread also creates a show_comments row (comment_id). The author can set a private reminder on their own message; due reminders show in the badge and may be e-mailed once.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `thread_id` | INTEGER, NOT NULL, → chat_threads.id (CASCADE) | The thread it belongs to. |
| `user_id` | INTEGER, → users.id (SET NULL) | Author; NULL after the account is deleted. |
| `author_name` | TEXT, default `''` | Author's display name, stamped at send (shown when the user is gone). |
| `kind` | TEXT, NOT NULL, default `'message'` | 'message' (a person's message) \| 'system' (e.g. post-to-comments switched on/off). |
| `body` | TEXT, NOT NULL | Message text. |
| `comment_id` | INTEGER | show_comments id created from this message when the thread posts to comments; NULL otherwise. |
| `remind_at` | TIMESTAMPTZ | Author's private reminder time (absolute instant, compared with NOW()); NULL = none. |
| `remind_done_at` | TIMESTAMP | When the author marked the reminder Done (DB clock). |
| `remind_emailed_at` | TIMESTAMP | When the due reminder was e-mailed (DB clock); at most once. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was sent (DB clock). |

### `chat_participants`

*Schema:* app

Membership of a Messages thread: one row per user per thread, checked by `_member()` on every route. Tracks each person's read position and how far the inbox e-mail job has e-mailed them; cascade-deleted with the thread or user.

| Column | Type | Notes |
|---|---|---|
| `thread_id` | INTEGER PK, → chat_threads.id (CASCADE) | The thread. |
| `user_id` | INTEGER PK, → users.id (CASCADE) | The participant. |
| `last_read_id` | INTEGER, default `0` | Highest message id this user has read; unread = others' messages above it. |
| `emailed_up_to_id` | INTEGER, default `0` | Highest message id already covered by an unread-messages e-mail (`run_inbox_emails`). |

*Keys / constraints:* `PRIMARY KEY (thread_id, user_id)`

### `chat_threads`

*Schema:* app

Inbox Messages conversation (chat_module.py, 3.47.0): a set of people (member_key) plus an optional tagged show; the same people + show reuse the thread. PRIVATE: only participants can read it (no admin bypass), not in search, audit bodies, syslog or snapshot inspection. With post_to_comments on (and a show), every message is also posted as a show comment.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Tagged show, if any; a deleted show leaves NULL. |
| `member_key` | TEXT, NOT NULL, default `''` | Participants' user ids, sorted and joined; equals the own id for "Notes to self". |
| `post_to_comments` | INTEGER, default `0` | 1 = messages are also inserted into the show's comments (only effective with a show_id); toggled by any participant. |
| `created_by` | INTEGER | User id who created the thread (no FK). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the thread was created (DB clock). |
| `last_message_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Time of the latest message (DB clock); sorts the inbox. |
| `last_message_id` | INTEGER, default `0` | Id of the latest message; caps read markers. |

### `email_message_attachments`

*Schema:* app

Attachments of a stored email (`email_messages`), gzip-compressed, so a resend can re-attach them. Not written for sensitive sends. Deleted by the hourly retention purge together with the message bodies, and cascade-deleted with the message.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `message_id` | INTEGER, NOT NULL, → email_messages.id (CASCADE) | The stored email this attachment belongs to. |
| `filename` | TEXT, NOT NULL, default `''` | Attachment file name as sent. |
| `mimetype` | TEXT, NOT NULL, default `'application/octet-stream'` | MIME type as sent. |
| `size_bytes` | INTEGER, default `0` | Uncompressed size in bytes. |
| `data_gz` | BYTEA | Gzip-compressed attachment bytes. |

### `email_messages`

*Schema:* app

One row per email send (3.23.0): subject and text/HTML bodies, kept so Settings → Email can preview and resend it. Written best-effort by `_store_email_message()` inside `_send_email` (before the TEST_MODE subject tag); every recipient's `email_outbox_log` row points at it. Sensitive sends (sign-in codes, password reset / confirm links) keep only the subject. Bodies and attachments are purged after `email_body_retention_days` (default 60) by hourly maintenance; the row itself is kept.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id; referenced by email_outbox_log / email_send_errors.message_id. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the send was stored (DB clock); retention purge compares against it. |
| `subject` | TEXT, NOT NULL, default `''` | Subject as sent (before the TEST_MODE prefix), capped at 500 chars. |
| `purpose` | TEXT, NOT NULL, default `''` | Email type: the PDF type or `purpose` from error_context (e.g. 'advance', 'schedule'); labels in `_EMAIL_PURPOSE_LABELS`. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the email was about, if any. |
| `body_text` | TEXT | Plain-text body; NULL for sensitive sends or after the retention purge. |
| `body_html` | TEXT | HTML body; NULL for sensitive sends or after the retention purge. |
| `high_priority` | INTEGER, default `0` | 1 = sent with X-Priority / Importance headers (e.g. maintenance notices). |
| `sensitive` | INTEGER, default `0` | 1 = carried a credential / link token; body never stored and never resendable. |
| `body_purged_at` | TIMESTAMP | When the retention job cleared the bodies and attachments (DB clock); NULL = still stored. |

### `email_outbox_log`

*Schema:* app

General outgoing-email log: one row per recipient per attempted send, success or failure, written by `_send_email`'s outbox logging. A partially refused send marks exactly the refused recipients failed (via the error collector). Kept forever by design (3.23.1): no clear button and no retention trim. Shown in Settings → Email as the searchable email log.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `sent_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the send was attempted (DB clock). |
| `recipient` | TEXT, NOT NULL | Recipient address (capped at 255 chars). |
| `subject` | TEXT, NOT NULL, default `''` | Subject line (capped at 255 chars); the body lives in email_messages. |
| `purpose` | TEXT, NOT NULL, default `''` | Email type / purpose key (e.g. PDF type); see `_EMAIL_PURPOSE_LABELS`. |
| `success` | INTEGER, NOT NULL, default `0` | 1 = delivered to the mail provider for this recipient, 0 = failed or not sent (e.g. filtered by TEST_MODE). |
| `error_message` | TEXT, default `''` | Failure reason for this recipient; '' on success. |
| `triggered_by` | INTEGER, → users.id (SET NULL) | User who caused the send; NULL for background jobs. |
| `message_id` | INTEGER, → email_messages.id (SET NULL) | The stored email (body/attachments) this send used; NULL if storing failed or rows predate 3.23.0. |
| `smtp_code` | TEXT, default `''` | SMTP/provider response code for a refused recipient, if any. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the email was about, if any. |
| `resend_of` | INTEGER | For an admin resend: the email_messages id being resent; NULL for an original send. |

### `email_send_errors`

*Schema:* app

One row per recipient address that failed to deliver (bounce, invalid address, SMTP error), written by `_log_email_error()`. Feeds the Settings → Email "Email Send Errors" panel, where an admin can mark rows resolved or delete resolved ones.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `sent_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the failure was logged (DB clock). |
| `recipient` | TEXT, default `''` | Address that failed. |
| `subject` | TEXT, default `''` | Subject of the failed email (capped at 200 chars). |
| `error_msg` | TEXT, default `''` | Error text from the provider / SMTP server. |
| `smtp_code` | TEXT, default `''` | SMTP/provider error code, if known. |
| `pdf_type` | TEXT, default `''` | PDF type or purpose of the email (e.g. 'advance', 'schedule'), capped at 50 chars. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the email was about, if any. |
| `triggered_by` | TEXT, default `''` | Username that caused the send, or 'system' for background jobs (text, not a user id). |
| `resolved` | INTEGER, default `0` | 1 = an admin marked the error resolved. |
| `resolved_at` | TIMESTAMP | When it was marked resolved (DB clock). |
| `resolved_by` | INTEGER, → users.id (SET NULL) | Admin who marked it resolved. |
| `message_id` | INTEGER, → email_messages.id (SET NULL) | The stored email (email_messages) that failed, for preview / resend. |

### `email_send_log`

*Schema:* app

Dedup ledger for show emails: one row per successful advance / schedule PDF email and per no-labor alert trigger. `_plan_scheduled_emails` treats a (show, pdf_type, trigger days) with a 'scheduled' row as already sent, all-time, so a trigger never fires twice; superseded triggers are logged with recipient_count 0 so they don't fire later. A row with recipient_count -1 is the CLAIM a job takes before it sends (3.101.0); it becomes the real count after the send. Cascade-deleted with the show.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show the email was sent for. |
| `pdf_type` | TEXT, NOT NULL | What was sent: 'advance' \| 'schedule' (PDF emails) or 'no_labor_alert'. |
| `trigger_type` | TEXT, NOT NULL | 'scheduled' (hourly auto-email job) \| 'manual' (sent from the UI) \| 'no_labor' (no-labor alert job). |
| `days_before` | INTEGER | The trigger's days-before-show value the send satisfied; NULL for manual sends. |
| `sent_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was sent (DB clock). |
| `sent_by` | TEXT, default `''` | Username that sent it, or 'system' for background jobs. |
| `recipient_count` | INTEGER, default `0` | Number of recipients; 0 for a superseded trigger recorded only for dedup. |

### `file_migration_runs`

*Schema:* app

One row per run of the admin file-storage migration tool (Settings → File Storage, file_store.py): copy S3 → database, database → S3, or verify both copies. Copy only, never deletes a source. A run is a background thread holding pg advisory lock `MIGRATION_LOCK_KEY` (one run cluster-wide); progress is flushed here so any worker/instance can display it, and a leftover 'running' row is marked 'interrupted' when the next run starts.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id (run number). |
| `direction` | TEXT, NOT NULL | 's3_to_db' \| 'db_to_s3' \| 'verify' (file_store.DIRECTIONS). |
| `kinds` | TEXT, default `''` | Comma-separated file_store kinds included (e.g. show_attachments, export_log). |
| `status` | TEXT, NOT NULL, default `'running'` | 'running' \| 'completed' \| 'cancelled' \| 'failed' \| 'interrupted' (worker died mid-run). |
| `started_by` | INTEGER | User id of the admin who started it (no FK). |
| `started_by_name` | TEXT, default `''` | Username of the admin who started it. |
| `instance` | TEXT, default `''` | App instance id of the worker running it. |
| `started_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the run started (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last progress flush (DB clock). |
| `finished_at` | TIMESTAMP | When it ended; NULL while running. |
| `total` | INTEGER, default `0` | Number of candidate rows found for the run. |
| `processed` | INTEGER, default `0` | Rows handled so far. |
| `copied` | INTEGER, default `0` | Rows whose bytes were copied to the target. |
| `skipped` | INTEGER, default `0` | Rows skipped (target copy already present, or row changed mid-copy). |
| `verified` | INTEGER, default `0` | Rows whose copies / SHA-256 checked out (verify direction). |
| `mismatched` | INTEGER, default `0` | Rows whose copies or recorded SHA-256 disagree. |
| `failed` | INTEGER, default `0` | Rows that errored (unreadable copy, upload failure, etc.). |
| `bytes_copied` | BIGINT, default `0` | Total bytes copied. |
| `current_item` | TEXT, default `''` | Name of the item being processed now ('' when idle), ≤ 300 chars. |
| `cancel_requested` | INTEGER, default `0` | 1 = an admin pressed Cancel; the run stops at its next flush. |
| `per_kind_json` | TEXT, default `'{}'` | JSON of the same counters per kind (plus single_copy for verify). |
| `errors_json` | TEXT, default `'[]'` | JSON list of failed/mismatched items (kind, id, show_id, name, outcome, error), capped. |
| `message` | TEXT, default `''` | Final outcome text (e.g. cancel / interruption / abort reason). |

### `guest_comment_discards`

*Schema:* app

Guest comments ruled NOT technical (by the AI, or by the keyword filter when AI is off) are deleted from guest_comments and remembered here (3.71.0) by (response_id, field_key), so the next overlapping export doesn't bring them back. Since 3.73.0 a copy of the text and verdicts is kept for the admin "Kept / discarded" CSV only — never shown on a show, in a report or to the AI. Start over clears it; pre-3.73.0 rows have only the key.

| Column | Type | Notes |
|---|---|---|
| `response_id` | TEXT PK | Survey response id (key with field_key). |
| `field_key` | TEXT PK | Survey question key of the answer. |
| `discarded_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was discarded (DB clock). |
| `comment_text` | TEXT, default `''` | Copy of the comment text ('' on pre-3.73.0 rows). |
| `venue_raw` | TEXT, default `''` | Survey venue string, as given. |
| `show_raw` | TEXT, default `''` | Survey show string, as given. |
| `show_date` | DATE | Performance date from the survey. |
| `show_time` | TEXT, default `''` | Performance time from the survey, as text. |
| `sentiment` | TEXT, default `''` | Classifier sentiment at discard time. |
| `keyword_technical` | INTEGER | Keyword verdict at discard (0/1). |
| `ai_technical` | INTEGER | AI verdict at discard (0/1); NULL if no model read it. |
| `ai_note` | TEXT, default `''` | The model's reason, if the AI decided. |
| `ai_model` | TEXT, default `''` | Model that decided, if any. |
| `ai_at` | TIMESTAMP | When the AI read it, if it did. |
| `discarded_by` | TEXT, default `''` | 'ai' or 'keywords' — which verdict discarded it. |
| `import_id` | INTEGER | The guest_survey_imports upload it came from (no FK). |

*Keys / constraints:* `PRIMARY KEY (response_id, field_key)`

### `guest_comments`

*Schema:* app

One row per free-text answer from the weekly Qualtrics guest-survey export (guest_comments_module.py, 3.62.0), deduped on (response_id, field_key): a re-upload inserts nothing and never overwrites, so a hand assignment survives. Holds the keyword classifier's verdict and, beside it, the AI review's (`ai_*`, never overwriting); "technical" = COALESCE(ai_technical, is_technical) = 1 (`_TECH_SQL`), and only technical comments are filed under a show. Non-technical ones are DELETED into guest_comment_discards (3.71.0). show_id is SET NULL on show delete (not purged) and moved on merge. Comment text never goes to syslog or audit.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `import_id` | INTEGER, → guest_survey_imports.id (SET NULL) | The guest_survey_imports upload that brought it; NULL = its import was deleted (kept because hand-set or hidden). |
| `response_id` | TEXT, NOT NULL | Survey response id (dedup key with field_key). |
| `field_key` | TEXT, NOT NULL | Which survey question the answer is from (e.g. 'q3' what made it great, 'q4' how we can improve). |
| `comment_text` | TEXT, default `''` | The guest's answer, with contact details scrubbed. |
| `venue_raw` | TEXT, default `''` | Venue string as the survey gave it (matched via guest_venue_map). |
| `show_raw` | TEXT, default `''` | Show name string as the survey gave it. |
| `show_date` | DATE | Performance date parsed from the survey. |
| `show_time` | TEXT, default `''` | Performance time parsed from the survey, as text. |
| `recorded_at` | TIMESTAMP | When the survey response was recorded, from the export. |
| `source_sentiment` | TEXT, default `''` | The survey's own sentiment label for the answer, as given. |
| `sentiment` | TEXT, default `''` | Classifier sentiment: 'positive' \| 'negative' \| 'mixed' \| 'neutral'. |
| `is_technical` | INTEGER, default `0` | Keyword classifier verdict: 1 = technical. Never overwritten by the AI. |
| `categories` | TEXT, default `''` | Keyword classifier area keys, comma-joined (fixed vocabulary, e.g. acoustics, audio). |
| `keywords` | TEXT, default `''` | Keywords that matched, comma-joined. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the comment is filed under; NULL = unmatched. |
| `match_method` | TEXT, default `''` | How it got its show: 'auto' / 'none' / '' (importer), 'ai' (AI match pass), 'manual' (a person; never touched by automation). |
| `match_note` | TEXT, default `''` | Explanation of the match / non-match (e.g. not technical, AI match undone). |
| `is_hidden` | INTEGER, default `0` | 1 = hidden by an admin (soft); kept but left off show/report readers. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was imported (DB clock). |
| `ai_technical` | INTEGER | AI verdict: 1 technical, 0 not; NULL = no model has read it (keyword verdict applies). |
| `ai_areas` | TEXT, default `''` | AI-chosen area keys, comma-joined like categories. |
| `ai_note` | TEXT, default `''` | The model's one-line reason (admin-only; never e-mailed or logged). |
| `ai_model` | TEXT, default `''` | Model that produced the AI verdict / match. |
| `ai_prompt_version` | INTEGER | Guest prompt version (GUEST_PROMPT_VERSION) of the verdict; older ones are re-read. |
| `ai_at` | TIMESTAMP | When the AI read it (DB clock); NULL = unread. |

*Keys / constraints:* `UNIQUE (response_id, field_key)`

### `guest_survey_imports`

*Schema:* app

One row per upload of the weekly Qualtrics "Guest Experience Dashboard" export (3.62.0). Counts only — never comment text — so the history panel can say what a file brought in and Delete can undo a wrong file. A finished import after a week's end also lets the weekly AI e-mail stop waiting for guest comments.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id (referenced by guest_comments.import_id). |
| `filename` | TEXT, default `''` | Uploaded file name. |
| `imported_by` | INTEGER | User id of the admin who uploaded it (no FK). |
| `imported_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it was imported (DB clock). |
| `parser_version` | INTEGER, default `0` | guest_survey.VERSION of the classifier that parsed it. |
| `rows_read` | INTEGER, default `0` | Survey response rows read from the file. |
| `comments_found` | INTEGER, default `0` | Free-text answers found. |
| `comments_new` | INTEGER, default `0` | Answers newly stored. |
| `comments_duplicate` | INTEGER, default `0` | Answers already present (skipped by the dedup key). |
| `technical_new` | INTEGER, default `0` | New answers classified technical. |
| `matched_new` | INTEGER, default `0` | New answers matched to a show. |
| `date_from` | DATE | Earliest performance date the file's comments cover. |
| `date_to` | DATE | Latest performance date the file's comments cover. |
| `note` | TEXT, default `''` | Parser problems reported for the file, joined with '; '. |

### `guest_venue_map`

*Schema:* app

Maps the guest survey's venue spelling (e.g. 'STEINMETZ HALL') to the app's own venue name for show matching. An admin edits it in Settings → Guest Comments; it is configuration and survives Start over.

| Column | Type | Notes |
|---|---|---|
| `survey_venue` | TEXT PK | Survey venue string in `venue_key()` form (lowercased, whitespace collapsed). |
| `venue_name` | TEXT, default `''` | The app venue name it maps to. |
| `is_ignored` | INTEGER, default `0` | 1 = drop every comment from this survey venue at import (e.g. EVENT PARKING). |

### `prism_events`

*Schema:* app

Staging table for events pulled from Prism (the building's scheduling system), one row per Prism event, upserted by `prism_module` on each manual or daily (leader-gated) sync, deduped on `prism_event_id`. Admins import a row into a 321T show on `/prism` (or auto-import when enabled), or ignore it. The module's only write to main-app data from sync is the `shows.prism_status` write-through for linked shows.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `prism_event_id` | INTEGER, NOT NULL | Prism's own event id (dedup key). |
| `name` | TEXT, NOT NULL, default `''` | Event name from Prism. |
| `event_status` | TEXT, default `''` | Status label (e.g. 'Hold', 'Confirmed', 'In Settlement', 'Settled'); flows to shows.prism_status for imported events. |
| `event_status_code` | TEXT, default `''` | Prism's numeric status code as text ('0' Hold, '2' Confirmed, '3' In Settlement, '4' Settled). |
| `first_date` | DATE | Event's first date. |
| `last_date` | DATE | Event's last date. |
| `venue_name` | TEXT, default `''` | Prism venue name. |
| `stage_names` | TEXT, default `''` | Comma-separated Prism stage names; used with venue_name for venue filtering/matching. |
| `tour_name` | TEXT, default `''` | Tour name from Prism. |
| `number_of_shows` | INTEGER, default `0` | Number of shows Prism reports for the event. |
| `is_rental` | INTEGER, default `0` | 1 = Prism marks the event as a rental. |
| `dates_json` | TEXT, default `'[]'` | JSON list of the event's dates (date, start/end time, stage, all-day) as returned by the bridge. |
| `raw_json` | TEXT, default `'{}'` | Full raw event payload from the bridge (shown in the raw-payload viewer). |
| `content_hash` | TEXT, default `''` | SHA-256 of the operator-relevant fields (excludes Prism's last-updated stamp); a change drives the "changed since import" badge. |
| `prism_last_updated` | TEXT, default `''` | Prism's own last-updated stamp, as text. |
| `import_state` | TEXT, default `'new'` | 'new' (not acted on) \| 'imported' (show created, see imported_show_id) \| 'ignored' (dismissed, or auto-ignored hidden venue). |
| `imported_show_id` | INTEGER, → shows.id (SET NULL) | The 321T show created from this event. |
| `imported_at` | TIMESTAMP | When it was imported (DB clock). |
| `imported_by` | INTEGER, → users.id (SET NULL) | User who imported it. |
| `first_seen_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the event first appeared in a sync (DB clock). |
| `last_synced_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Start of the last sync run that saw it (APP/Python clock); older than the last good run = "missing in Prism". |
| `last_changed_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When a sync last found its content_hash changed (DB clock). |

*Keys / constraints:* `UNIQUE (prism_event_id)`

### `prism_sync_log`

*Schema:* app

One row per Prism sync run (manual button or the daily leader-gated `prism_auto_sync` job) with counts and a capped debug log, shown in the /prism page's sync history for troubleshooting. Stale 'running' rows are flipped to 'error' by the next run.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `started_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Run start, stamped from the APP (Python) clock, not the column default. |
| `finished_at` | TIMESTAMP | When the run ended (DB clock); NULL while running. |
| `trigger_type` | TEXT, default `'manual'` | 'manual' \| 'scheduled'. |
| `triggered_by` | TEXT, default `''` | Username for manual runs; 'system' for scheduled ones. |
| `window_start` | DATE | First date of the fetch window (today). |
| `window_end` | DATE | Last date of the fetch window (today + prism_lookahead_days). |
| `status` | TEXT, default `'running'` | 'running' \| 'ok' \| 'error'. |
| `events_fetched` | INTEGER, default `0` | Events returned by Prism in the window. |
| `events_new` | INTEGER, default `0` | Events inserted as new staged rows. |
| `events_updated` | INTEGER, default `0` | Events whose content changed. |
| `events_unchanged` | INTEGER, default `0` | Events with no content change. |
| `error_text` | TEXT, default `''` | Error message when status is 'error'. |
| `debug_log` | TEXT, default `''` | Capped step-by-step debug log of the run. |

### `prism_venues`

*Schema:* app

Catalogue of Prism venues and their stages, refreshed (upserted on `prism_venue_id`) at each Prism sync. Used by the /prism page's venue/stage filter panel; owned by prism_module.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `prism_venue_id` | INTEGER, NOT NULL | Prism's own venue id (dedup key). |
| `name` | TEXT, NOT NULL, default `''` | Venue name. |
| `city` | TEXT, default `''` | Venue city. |
| `state` | TEXT, default `''` | Venue state. |
| `capacity` | INTEGER | Venue capacity reported by Prism; NULL if not given. |
| `is_active` | INTEGER, default `1` | 1 = active in Prism, 0 = Prism marks it inactive. |
| `stages_json` | TEXT, default `'[]'` | JSON list of the venue's stages ({name, capacity}). |
| `raw_json` | TEXT, default `'{}'` | Raw venue payload from the bridge. |
| `first_seen_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the venue first appeared (DB clock). |
| `last_synced_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last refresh that saw it (DB clock). |

*Keys / constraints:* `UNIQUE (prism_venue_id)`

### `security_rundown_log`

*Schema:* app

Daily security rundown ledger (3.103.0, security_rundown.py): one row per date the rundown was due. The row is claimed before the PDFs are made, so a day is mailed at most once. Restore-blocked in DB snapshots.

| Column | Type | Notes |
|---|---|---|
| `send_date` | DATE PK | The date of the send time (server clock). The claim key. |
| `rundown_date` | DATE, NOT NULL | The day the rundown is about: `send_date`, or the day after when "the next day" is set. |
| `status` | TEXT, NOT NULL, default `'preparing'` | 'preparing' (claimed, making the PDFs; may be retaken after 20 minutes) \| 'sending' (never retaken) \| 'sent' \| 'failed' (retried until `attempts` = 3) \| 'skipped' (no shows that day) \| 'stopped' (the connection failed during the send: the mail may have gone out; never retried). |
| `attempts` | INTEGER, NOT NULL, default `1` | How many times the day was claimed. Also the fence: a run writes only while the number is still its own. |
| `shows` | INTEGER, default `0` | Shows in the rundown. |
| `recipients` | INTEGER, default `0` | Addresses it was sent to. |
| `message` | TEXT | Why it failed or was skipped. NULL / '' otherwise. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | First claim (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | Last status change (DB clock). |

### `spot_captures`

*Schema:* app

One row per performance whose sound levels were pulled from Spot (spot_module.py, 3.27.0, pull-only over Spot's HTTP API). The leader-gated `run_spot_capture` job (5 min, skipped in TEST_MODE) or a user CLAIMS the row with a conditional UPDATE before any HTTP; the window + sensors asked for are stored so a change marks the capture stale and it is pulled again. Spot's PDF report goes into show_attachments; a re-pull archives the old one.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Show the performance belongs to (moved on show merge). |
| `perf_id` | INTEGER | show_performances id; NULL for a show with no performance rows. |
| `perf_key` | TEXT, NOT NULL | 'perf:<performance id>' or 'show:<show id>'; unique on its own so merges can move rows. |
| `status` | TEXT, NOT NULL, default `'pending'` | 'pending' \| 'running' (claimed) \| 'captured' \| 'no_data' \| 'error': how the LAST pull ended. A failed or empty re-pull keeps the readings, window and PDF stored before. |
| `error` | TEXT | Last error text (admin-visible); NULL after success. |
| `attempts` | INTEGER, default `0` | Failed/no-data attempts so far (reset to 0 on capture); retries stop at spot_max_attempts, with backoff. |
| `claimed_at` | TIMESTAMP | When a worker claimed it (DB clock); a claim older than 10 min is stale. |
| `last_attempt_at` | TIMESTAMP | When the last pull attempt finished (DB clock). |
| `sched_start` | TEXT | Requested window start (ISO text): performance date + time. |
| `sched_end` | TEXT | Requested window end (ISO text): matching schedule row, else start + spot_default_minutes. |
| `end_source` | TEXT | How sched_end was chosen: 'schedule' \| 'default'. |
| `monitor_ids` | TEXT | Comma-separated, sorted Spot monitor ids requested. |
| `report_start` | TEXT | Start of the window Spot actually reported (after curtain detection), as text. |
| `report_end` | TEXT | End of the window Spot actually reported, as text. |
| `stats_json` | TEXT | JSON list of per-monitor stats as Spot returned them (id, name, unit, location, stats). Reports show every row with readings in here, whatever `status` says. |
| `detection_json` | TEXT | Spot's curtain up/down auto-detection result (JSON), if any. |
| `attachment_id` | INTEGER, → show_attachments.id (SET NULL) | The show_attachments row holding Spot's PDF report. |
| `captured_at` | TIMESTAMP | When the pull that stored the values in this row completed (DB clock). |
| `captured_by` | TEXT | 'auto' for the scheduled job, else the username who pulled it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the row was created (DB clock). |

*Keys / constraints:* `UNIQUE (perf_key)`

### `spot_venue_monitors`

*Schema:* app

Which Spot sensors (monitor ids from Spot's API) belong to each venue, edited by an admin at /settings/spot. A show's venue is matched to venue_name case- and space-insensitively; saving a venue replaces all its rows.

| Column | Type | Notes |
|---|---|---|
| `venue_name` | TEXT PK | App venue name the sensors belong to. |
| `monitor_id` | INTEGER PK | Spot monitor id. |
| `monitor_name` | TEXT, default `''` | Monitor display name from Spot. |
| `unit` | TEXT, default `''` | Measurement unit Spot reports for the monitor (e.g. dB variant). |
| `is_detect_ref` | INTEGER, default `0` | 1 = the monitor Spot uses to detect real curtain up/down; 0 everywhere = Spot's default (first dB monitor). |

*Keys / constraints:* `PRIMARY KEY (venue_name, monitor_id)`

## Projects module (`pm_*`)

The Projects module: projects, members, tasks, dependencies, budget, files, notes, meetings. Contents are private to each project's members (see CLAUDE.md → Projects module).

### `pm_access`

*Schema:* app

Who may use the Projects module at all. A row is a grant made by an admin on /settings/projects; access also requires the module switch on and an account that is not a document viewer, locked or pending. Kept in the app schema on purpose (the shared users table is read by other apps). Grants/revokes go to syslog only, never the Audit Log.

| Column | Type | Notes |
|---|---|---|
| `user_id` | INTEGER PK, → users.id (CASCADE) | The user granted access (one row per user). |
| `granted_by` | INTEGER, → users.id (SET NULL) | Admin who granted it; NULL if that account was deleted. |
| `granted_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When access was granted (DB clock). |

### `pm_activity`

*Schema:* app

The project's own history feed (project writes never go to the app's admin-readable audit_log). Written by `core.activity` on every mutating route, in the same transaction. Budget entities are hidden from members below the project's budget_visibility.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `user_id` | INTEGER, → users.id (SET NULL) | Acting user; NULL once the account is deleted. |
| `actor_name` | TEXT, default `''` | Actor's display name stamped at write time (survives account deletion). |
| `verb` | TEXT, NOT NULL | Action verb (e.g. created, updated, deleted). |
| `entity` | TEXT, NOT NULL, default `''` | What was acted on, e.g. task, file, note, budget_line, budget_source, budget_limit; '' for the project itself. |
| `entity_id` | INTEGER | Id of the acted-on row, when there is one. |
| `detail` | TEXT, default `''` | Server-built plain-text fragment read after the actor's name; may hold titles, NEVER an amount; capped ~300 chars. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When it happened (DB clock). |

### `pm_budget_categories`

*Schema:* app

A budget category of a project with an optional budget limit (3.76.0). Exists independently of lines; lines keep free-text `category` and match a row trimmed / space-folded / case-insensitively (unique on lower(name)). Renaming renames matching lines (with pm_budget_history rows); deleting drops only the budget. Amount changes are logged in pm_budget_limit_history.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `name` | TEXT, NOT NULL | Category name; unique per project case-insensitively. |
| `budget_amount` | DOUBLE PRECISION | The category's budget limit; NULL = no limit set. |
| `sort_order` | INTEGER, default `0` | Display order on the Budget tab. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_by` | INTEGER, → users.id (SET NULL) | User who last changed it. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |

*Keys / constraints:* `UNIQUE (project_id, lower(name))`

### `pm_budget_history`

*Schema:* app

Per-field change log of a budget line: one row per changed field of a save, with old/new as text and the save's optional reason. Also written by category renames ('Category renamed') and worksheet-driven estimate changes ('From worksheet'). Visible only to members allowed to see the budget.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `line_id` | INTEGER, NOT NULL, → pm_budget_lines.id (CASCADE) | Budget line that changed. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `user_id` | INTEGER, → users.id (SET NULL) | User who did it; NULL once the account is deleted. |
| `actor_name` | TEXT, default `''` | Saver's display name stamped at write time. |
| `field` | TEXT, NOT NULL | Line column that changed (e.g. estimate, committed, actual, category, description). |
| `old_value` | TEXT | Previous value as text (money formatted). |
| `new_value` | TEXT | New value as text. |
| `note` | TEXT, default `''` | Optional 'why' note of the save, or a system note such as 'Category renamed' / 'From worksheet'. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the change was saved (DB clock). |

### `pm_budget_limit_history`

*Schema:* app

Every change of a budget limit (3.76.0) - the overall project total or a category budget. The ONLY place limit amounts are kept (never in pm_activity or syslog).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `category` | TEXT, default `''` | Category name the limit belongs to; '' = the overall project total. |
| `old_value` | DOUBLE PRECISION | Previous limit; NULL = was not set. |
| `new_value` | DOUBLE PRECISION | New limit; NULL = cleared. |
| `note` | TEXT, default `''` | Optional reason given with the change. |
| `user_id` | INTEGER, → users.id (SET NULL) | User who did it; NULL once the account is deleted. |
| `actor_name` | TEXT, default `''` | Changer's display name stamped at write time. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the change was saved (DB clock). |

### `pm_budget_lines`

*Schema:* app

One budget line of a project (Budget tab). The three amounts are NULL when not entered ('no estimate yet' is not zero). Forecast = max(committed, actual); variance = estimate - forecast. Soft-deleted via deleted_at. Only members at or above the project's budget_visibility can see them.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `category` | TEXT, default `''` | Free-text category; matched to pm_budget_categories by trimmed, case-insensitive name. |
| `description` | TEXT, NOT NULL, default `''` | What the line is for. |
| `estimate` | DOUBLE PRECISION | Estimated cost; NULL = not entered. |
| `committed` | DOUBLE PRECISION | Amount committed (e.g. ordered/contracted); NULL = not entered. |
| `actual` | DOUBLE PRECISION | Amount actually spent; NULL = not entered. |
| `contact_id` | INTEGER, → pm_contacts.id (SET NULL) | Project contact (vendor) the line relates to, if any. |
| `task_id` | INTEGER, → pm_tasks.id (SET NULL) | Task the line relates to, if any. |
| `notes` | TEXT, default `''` | Free-text notes. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created the line. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |
| `deleted_at` | TIMESTAMP | Set = line deleted (soft delete); NULL = live. |
| `estimate_from_worksheet` | INTEGER, default `0` | 1 = estimate is the line's worksheet total (kept in step by the worksheet save, read-only in the line editor); 0 = typed by hand. |

### `pm_budget_sources`

*Schema:* app

Where a budget line's figure came from: a pinned file version, a note, or a link. Several per line.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `line_id` | INTEGER, NOT NULL, → pm_budget_lines.id (CASCADE) | Budget line this source backs up. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `kind` | TEXT, NOT NULL | 'file' \| 'note' \| 'link'. |
| `file_id` | INTEGER, → pm_files.id (SET NULL) | For kind 'file': the project file; NULL if the file was purged. |
| `version_id` | INTEGER | For kind 'file': the pm_file_versions id it was pinned to (plain integer, no FK). |
| `label` | TEXT, default `''` | Display label (note / link kinds). |
| `body` | TEXT, default `''` | Note text (kind 'note'). |
| `url` | TEXT, default `''` | Link URL (kind 'link'). |
| `created_by` | INTEGER, → users.id (SET NULL) | User who added it. |
| `creator_name` | TEXT, default `''` | Adder's display name stamped at write time. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When added (DB clock). |

### `pm_budget_worksheet_rows`

*Schema:* app

A row of a budget line's worksheet (3.76.0), the sub-calculation behind its estimate. Row amount = qty x units x rate (blank qty / units count as 1, blank rate = no amount); the total is rounded to cents. Saved as a whole set by `PUT .../worksheet` with a content token (409 on drift); max 100 rows per line.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `line_id` | INTEGER, NOT NULL, → pm_budget_lines.id (CASCADE) | Budget line the worksheet belongs to. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `sort_order` | INTEGER, default `0` | Row order within the worksheet. |
| `label` | TEXT, default `''` | Row description. |
| `qty` | DOUBLE PRECISION | Quantity (e.g. people); NULL counts as 1. |
| `units` | DOUBLE PRECISION | Number of units (e.g. hours, days); NULL counts as 1. |
| `unit_label` | TEXT, default `''` | Name of the unit (e.g. 'hrs', 'days'). |
| `rate` | DOUBLE PRECISION | Money per unit (at most 2 decimals); NULL = row has no amount. |
| `note` | TEXT, default `''` | Free-text note. |
| `position_id` | INTEGER | Job position the rate was taken from (job_positions id, display only; plain integer, rate is copied). |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |

### `pm_comments`

*Schema:* app

A comment in a project: on a task, on a file, or (both NULL) in the project's Discussion feed. Comments outlive their author (SET NULL + author_name) and support @mentions. Soft-deleted via deleted_at; a file purge deletes that file's comments itself.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `task_id` | INTEGER, → pm_tasks.id (CASCADE) | Task commented on; NULL with file_id NULL = project discussion post. |
| `file_id` | INTEGER | Project file commented on (plain integer, no FK; pm_file_purge deletes these rows). |
| `user_id` | INTEGER, → users.id (SET NULL) | Author; NULL once the account is deleted. |
| `author_name` | TEXT, default `''` | Author's display name stamped at post time. |
| `body` | TEXT, NOT NULL | Comment text. |
| `edited_at` | TIMESTAMP | When last edited; NULL = never edited. |
| `deleted_at` | TIMESTAMP | Set = comment deleted (soft delete). |
| `deleted_by` | INTEGER, → users.id (SET NULL) | User who deleted it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When posted (DB clock). |

### `pm_contacts`

*Schema:* app

A project's own address book entry. May be copied from the app's contacts list (a copy, never a live link). Soft-deleted via deleted_at. Referenced by tasks, budget lines and meeting attendees.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `name` | TEXT, NOT NULL | Contact's name. |
| `company` | TEXT, default `''` | Company / organisation. |
| `role` | TEXT, default `''` | Role on the project. |
| `email` | TEXT, default `''` | E-mail address. |
| `phone` | TEXT, default `''` | Phone number. |
| `notes` | TEXT, default `''` | Free-text notes. |
| `source_contact_id` | INTEGER | App contacts row it was copied from (plain integer, no FK); NULL = entered directly. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who added it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When added (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |
| `deleted_at` | TIMESTAMP | Set = contact removed (soft delete). |

### `pm_file_versions`

*Schema:* app

One stored version of a project file - file_store kind 'module_files' (bytes in file_data and/or S3 at s3_key, S3 prefix mf/). Real versions have version >= 1 and preview_of NULL; a cached office-to-PDF preview is a row with preview_of set and a negative version, so every list/count/search query adds 'preview_of IS NULL'. Reads go only through file_store.read_bytes; archive gzips DB bytes in place and keeps S3; bytes are destroyed only by the owner's purge of an archived file.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `file_id` | INTEGER, NOT NULL, → pm_files.id (CASCADE) | The pm_files row this is a version of. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `version` | INTEGER, NOT NULL | Version number (1, 2, ...); for a preview row, -(source version number). |
| `filename` | TEXT, NOT NULL | Original uploaded filename. |
| `mime_type` | TEXT, default `'application/octet-stream'` | Content type served with the file. |
| `kind` | TEXT, NOT NULL, default `'other'` | Sniffed type: 'pdf' \| 'image' \| 'office' \| 'email' \| 'text' \| 'other'. |
| `file_size` | INTEGER, default `0` | Size in bytes of the uncompressed content. |
| `file_data` | BYTEA | DB copy of the bytes; NULL when only in S3 (gzip when is_compressed = 1). |
| `s3_key` | TEXT | S3 object key of the copy in object storage; NULL when only in the DB. |
| `is_compressed` | INTEGER, default `0` | 1 = file_data is gzip-compressed (archived); 0 = plain. |
| `content_sha256` | TEXT | SHA-256 of the UNCOMPRESSED content. |
| `extracted_text` | TEXT | Plain text extracted (in an isolated child process) for search and version compare. |
| `extract_status` | TEXT, NOT NULL, default `''` | '' = pending, then 'done' \| 'none' (nothing to extract) \| 'error'. |
| `email_json` | TEXT | For .eml/.msg uploads: parsed headers / body / attachment list as JSON; NULL otherwise. |
| `preview_of` | INTEGER | Set = this row is a cached PDF preview of that version id (at most one per source); NULL = a real version. |
| `uploaded_by` | INTEGER, → users.id (SET NULL) | Uploader; NULL once the account is deleted. |
| `uploader_name` | TEXT, default `''` | Uploader's display name stamped at upload. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When uploaded (DB clock). |
| `deleted_at` | TIMESTAMP | Set = archived together with its file. |

*Keys / constraints:* `UNIQUE (file_id, version)`; `UNIQUE (preview_of) WHERE (preview_of IS NOT NULL)`

### `pm_files`

*Schema:* app

A project file: a title plus its versions (pm_file_versions). Deletion is ARCHIVE (deleted_at here and on every version); only the owner's purge of an archived file destroys bytes. budget_only files are visible only to members allowed to see the budget. A file may be a task's deliverable (task_id).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `title` | TEXT, NOT NULL, default `''` | Display title (defaults to the filename). |
| `folder` | TEXT, default `''` | Free-text folder name for grouping; '' = no folder. |
| `current_version_id` | INTEGER | Newest REAL version's pm_file_versions id (no FK; the tables point at each other). |
| `budget_only` | INTEGER, default `0` | 1 = visible only to members who may see the budget; 0 = all members. Never 1 on a task's file. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created the file. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `deleted_at` | TIMESTAMP | Set = archived; NULL = live. |
| `deleted_by` | INTEGER, → users.id (SET NULL) | User who archived it. |
| `task_id` | INTEGER, → pm_tasks.id (SET NULL) | Task this file was delivered on (deliverable tasks, 3.78.0); NULL = not attached to a task. |

### `pm_markers`

*Schema:* app

A Timeline marker (3.53.0): a dated note that is not a task, e.g. a holiday or building closure. Never read by dependencies, conflicts, shift plans, alerts, My Work or task counts. Hard delete (the activity row remains).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `marker_date` | DATE, NOT NULL | First (or only) day of the marker. |
| `end_date` | DATE | Inclusive last day; NULL = one day only. |
| `label` | TEXT, NOT NULL, default `''` | Marker text shown on the Timeline. |
| `color` | TEXT, default `''` | Hex colour '#rrggbb'; '' = default. |
| `notes` | TEXT, default `''` | Free-text notes. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_by` | INTEGER, → users.id (SET NULL) | User who last changed it. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |

### `pm_meeting_agenda`

*Schema:* app

One agenda item of a meeting (3.75.0): either a free-text item or a task. Order and structure need 'edit'; item notes may be written by any contributing member. Agenda saves carry the id order as `base` (409 on drift).

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `meeting_id` | INTEGER, NOT NULL, → pm_meetings.id (CASCADE) | Meeting the item belongs to. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `sort_order` | INTEGER, default `0` | Position on the agenda. |
| `task_id` | INTEGER, → pm_tasks.id (SET NULL) | Task discussed; NULL = free-text item (or the task was deleted). |
| `text` | TEXT, default `''` | Item text; for a task item, the task title snapshot. |
| `notes` | TEXT, default `''` | Short discussion note for the item. |
| `snapshot_json` | TEXT, default `''` | JSON of the task's status / due / assignees when the meeting was marked held; '' before that. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When added (DB clock). |

### `pm_meeting_attendees`

*Schema:* app

Who is invited to a meeting: one row per attendee, either a project member (user_id) or a project contact (contact_id). Rows die with the user or contact. Attendees from the AI/call-from-groups path are limited to current members.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `meeting_id` | INTEGER, NOT NULL, → pm_meetings.id (CASCADE) | Meeting invited to. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `user_id` | INTEGER, → users.id (CASCADE) | Invited project member; NULL when the row is a contact. |
| `contact_id` | INTEGER, → pm_contacts.id (CASCADE) | Invited project contact; NULL when the row is a member. |

*Keys / constraints:* `UNIQUE (meeting_id, contact_id) WHERE (contact_id IS NOT NULL)`; `UNIQUE (meeting_id, user_id) WHERE (user_id IS NOT NULL)`

### `pm_meeting_series`

*Schema:* app

The template of a recurring project meeting (3.75.0). Its occurrences are materialized pm_meetings rows (series_id), at most 104. 'This and following' edits copy to later, non-detached, non-held, non-cancelled occurrences with no note content. Meetings are their own entity - never read by task dependencies, conflicts, alerts or counts.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `title` | TEXT, NOT NULL, default `''` | Meeting title. |
| `freq` | TEXT, NOT NULL, default `'weekly'` | 'weekly' \| 'biweekly' \| 'monthly' (monthly = same Nth weekday as start_date; a missing 5th weekday skips the month). |
| `start_date` | DATE, NOT NULL | Date of the first occurrence. |
| `until_date` | DATE | Inclusive last date; NULL = use occurrences. |
| `occurrences` | INTEGER | Number of occurrences (1..104) when until_date is NULL. |
| `start_time` | TEXT, default `''` | Start time 'HH:MM' or ''. |
| `end_time` | TEXT, default `''` | End time 'HH:MM' or ''. |
| `location` | TEXT, default `''` | Room / place. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Show the meetings relate to, if any. |
| `agenda_groups` | TEXT, default `'[]'` | JSON list of task group names used as standing agenda groups. |
| `attendee_json` | TEXT, default `'{}'` | JSON object with 'users' and 'contacts' id lists to invite. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created the series. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |
| `online_info` | TEXT, default `''` | Teams / online invite text pasted from Outlook (plain text <= 5000), copied to occurrences; parsed for a join link; never in search, activity, notifications, PDFs or AI input. |

### `pm_meetings`

*Schema:* app

One project meeting (3.75.0), standalone or an occurrence of a series. May own one meeting note (pm_notes.meeting_id) and action-item tasks (pm_tasks.meeting_id). Deleting it turns its note into an ordinary note and keeps its tasks. Optional AI action-item suggestions are stored here; they never create tasks by themselves.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `series_id` | INTEGER, → pm_meeting_series.id (SET NULL) | Series this is an occurrence of; NULL = one-off (or series deleted). |
| `detached` | INTEGER, default `0` | 1 = edited on its own, so 'this and following' series edits skip it; 0 = follows the series. |
| `title` | TEXT, NOT NULL, default `''` | Meeting title. |
| `meeting_date` | DATE, NOT NULL | Date of the meeting. |
| `start_time` | TEXT, default `''` | Start time 'HH:MM' or ''. |
| `end_time` | TEXT, default `''` | End time 'HH:MM' or ''. |
| `location` | TEXT, default `''` | Room / place (online details are in online_info). |
| `show_id` | INTEGER, → shows.id (SET NULL) | Related show, if any. |
| `status` | TEXT, NOT NULL, default `'scheduled'` | 'scheduled' \| 'held' \| 'cancelled'. |
| `agenda_groups` | TEXT, default `'[]'` | JSON list of task group names pulled onto the agenda. |
| `held_at` | TIMESTAMP | When marked held; NULL = not held. |
| `held_by` | INTEGER, → users.id (SET NULL) | User who marked it held. |
| `ai_job_id` | INTEGER | ai_jobs id of the latest action-item suggestion run (bare integer; ai_jobs rows are trimmed). |
| `ai_items_json` | TEXT, default `''` | Stored AI action-item suggestions (JSON); '' = none. |
| `ai_at` | TIMESTAMP | When the AI suggestions were stored. |
| `ai_notes_rev` | INTEGER | Meeting note rev the suggestions were made from. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_by` | INTEGER, → users.id (SET NULL) | User who last changed it. |
| `updated_name` | TEXT, default `''` | Last editor's display name stamped at write time. |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |
| `online_info` | TEXT, default `''` | Teams / online invite text pasted from Outlook (plain text <= 5000); parsed for an https Teams join link; never in search, activity, notifications, PDFs or AI input. |

### `pm_members`

*Schema:* app

Membership of a user in a project with a role. At most one owner per project (partial unique index; a transfer demotes then promotes in one transaction). Membership plus a pm_access grant is what lets a user see a project; admins may additionally get 'support' access, which is not stored here.

| Column | Type | Notes |
|---|---|---|
| `project_id` | INTEGER PK, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `user_id` | INTEGER PK, → users.id (CASCADE) | Member user. |
| `role` | TEXT, NOT NULL, default `'viewer'` | 'owner' \| 'editor' \| 'viewer'. |
| `added_by` | INTEGER, → users.id (SET NULL) | User who added the member. |
| `added_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When added (DB clock). |

*Keys / constraints:* `PRIMARY KEY (project_id, user_id)`; `UNIQUE (project_id) WHERE (role = 'owner'::text)`

### `pm_note_versions`

*Schema:* app

Earlier text of a project note, kept when a save replaces it: cut when a different person saves, when the newest version is over 10 minutes old, or on restore. The newest 50 per note are kept.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `note_id` | INTEGER, NOT NULL, → pm_notes.id (CASCADE) | Note this is a version of. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `title` | TEXT | Note title at that point. |
| `body_html` | TEXT | Sanitized note HTML at that point. |
| `saved_by` | INTEGER, → users.id (SET NULL) | User who wrote this text (the note's updated_by at the time). |
| `saver_name` | TEXT, default `''` | That user's display name stamped at write time. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the version was kept (DB clock). |

### `pm_notes`

*Schema:* app

A project rich-text note (Notes tab), or a meeting's notes when meeting_id is set (at most one per meeting). HTML is rebuilt from an allow-list on every write and again when served. Saves are atomic on the note's own rev (409 with the current text on conflict) and do NOT bump the project rev. Soft-deleted via deleted_at; a meeting note can't be deleted from Notes.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `title` | TEXT, NOT NULL, default `'Untitled'` | Note title. |
| `body_html` | TEXT, default `''` | Sanitized note HTML (server-sanitized allow-list). |
| `body_text` | TEXT, default `''` | Plain text of the body, for search. |
| `rev` | INTEGER, NOT NULL, default `1` | The note's own save counter; a save names the rev it was based on. |
| `updated_by` | INTEGER, → users.id (SET NULL) | User who last saved. |
| `updated_name` | TEXT, default `''` | Last saver's display name stamped at write time. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last saved (DB clock). |
| `deleted_at` | TIMESTAMP | Set = deleted (soft delete). |
| `meeting_id` | INTEGER, → pm_meetings.id (SET NULL) | Set = this is that meeting's notes; NULL = ordinary note. |

*Keys / constraints:* `UNIQUE (meeting_id) WHERE (meeting_id IS NOT NULL)`

### `pm_projects`

*Schema:* app

A private project in the Projects module (a festival, an install...). Contents are visible only to members (plus admin support access). Every write to the project or anything in it bumps rev, which open pages poll; mutating routes lock this row FOR UPDATE first. Status 'archived' makes the project read-only for everyone until restored.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `name` | TEXT, NOT NULL | Project name. |
| `description` | TEXT, default `''` | Short description. |
| `status` | TEXT, NOT NULL, default `'active'` | 'planning' \| 'active' \| 'on_hold' \| 'done' \| 'archived' (archived = read-only). |
| `color` | TEXT, default `''` | Hex colour '#rrggbb'; '' = default. |
| `start_date` | DATE | Planned start date; NULL = unset. |
| `end_date` | DATE | Planned end date; NULL = unset. |
| `budget_visibility` | TEXT, NOT NULL, default `'members'` | Who may see the budget: 'members' \| 'editors' \| 'owner'. |
| `viewers_can_comment` | INTEGER, default `1` | 1 = viewers may comment (default); 0 = owner switched it off. |
| `summary_text` | TEXT, default `''` | Overview summary text (autosaved with a base check, 409 on concurrent change). |
| `risks_text` | TEXT, default `''` | Overview risks text (same base-checked autosave). |
| `rev` | INTEGER, NOT NULL, default `0` | Change counter bumped by every write in the project; pages poll it to refetch. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created the project. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When last changed (DB clock). |
| `budget_total` | DOUBLE PRECISION | Overall budget limit (3.76.0); NULL = not set. |

### `pm_shows`

*Schema:* app

A link between a project and an ordinary show (linked or generated from the project). Unlinking deletes only this row, never the show. Linking needs show access; nothing on the show itself names the project.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `show_id` | INTEGER, NOT NULL, → shows.id (CASCADE) | Linked show; the row is deleted with the show. |
| `linked_by` | INTEGER, → users.id (SET NULL) | User who linked it. |
| `linked_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When linked (DB clock). |

*Keys / constraints:* `UNIQUE (project_id, show_id)`

### `pm_task_alerts`

*Schema:* app

Dedup/claim markers for task notifications. Due/overdue alerts: one row per alert already sent, claimed by the hourly job with INSERT ... ON CONFLICT DO NOTHING RETURNING so workers never send twice. 'assign' rows mark which tasks the single 'Assigned to you' notice counts.

| Column | Type | Notes |
|---|---|---|
| `task_id` | INTEGER PK, → pm_tasks.id (CASCADE) | Task the alert is about. |
| `kind` | TEXT PK | 'due' \| 'overdue' \| 'assign'. |
| `ref` | TEXT PK | For due/overdue: '<due date>:<user id>' of the recipient; for 'assign': the assignee's user id. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When sent / when assigned (DB clock; compared with the notice's read time). |

*Keys / constraints:* `PRIMARY KEY (task_id, kind, ref)`

### `pm_task_assignees`

*Schema:* app

THE list of people a task is assigned to (3.67.0); pm_tasks.assignee_id is kept = the first of these for older readers. Every 'who is assigned' reader (notices, due jobs, My Work, status rule) uses this table. A member who leaves keeps their rows ('(not on project)').

| Column | Type | Notes |
|---|---|---|
| `task_id` | INTEGER PK, → pm_tasks.id (CASCADE) | Task. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `user_id` | INTEGER PK, → users.id (CASCADE) | Assigned user. |
| `position` | INTEGER, NOT NULL, default `0` | Order the assignees were added (0 = first). |

*Keys / constraints:* `PRIMARY KEY (task_id, user_id)`

### `pm_task_deps`

*Schema:* app

A finish-to-start dependency: task_id cannot start until depends_on_id finishes (gap 0 for a milestone, else 1 day). Both tasks are in the same project. Dependencies never move dates by themselves; violations are reported as conflicts, and dates move only via an approved shift plan. An edge may carry an accepted overlap.

| Column | Type | Notes |
|---|---|---|
| `task_id` | INTEGER PK, → pm_tasks.id (CASCADE) | Dependent task. |
| `depends_on_id` | INTEGER PK, → pm_tasks.id (CASCADE) | Task it depends on (must finish first). |
| `overlap_days` | INTEGER, NOT NULL, default `0` | Accepted overlap: days the dependent may start earlier than the rule without a conflict; 0 = plain rule. |
| `overlap_note` | TEXT, default `''` | Required justification for an accepted overlap. |
| `overlap_by` | INTEGER, → users.id (SET NULL) | User who accepted the overlap. |
| `overlap_name` | TEXT, default `''` | That user's display name stamped at write time. |
| `overlap_at` | TIMESTAMP | When the overlap was accepted. |

*Keys / constraints:* `PRIMARY KEY (task_id, depends_on_id)`

### `pm_task_groups`

*Schema:* app

A colour override for a task group on the Timeline. Groups are free text on pm_tasks.group_name; a group with no row here gets a stable auto-colour from the palette. No row = no opinion.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `name` | TEXT, NOT NULL | Group name (matches pm_tasks.group_name); unique per project. |
| `color` | TEXT, default `''` | Override colour '#rrggbb'; '' = auto. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who set it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |

*Keys / constraints:* `UNIQUE (project_id, name)`

### `pm_tasks`

*Schema:* app

A project task (with dates for the Gantt timeline, dependencies, assignees, comments). Soft-deleted via deleted_at. A task may be a show task (kind schedule/advance editing a linked show in place), a meeting action item, or a deliverable that can't be Done without a file. updated_* move only for writes to the task's own columns or dependencies.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `title` | TEXT, NOT NULL | Task title. |
| `description` | TEXT, default `''` | Task description. |
| `status` | TEXT, NOT NULL, default `'todo'` | 'todo' \| 'doing' \| 'blocked' \| 'done'. |
| `priority` | INTEGER, NOT NULL, default `1` | 0 low, 1 normal, 2 high, 3 urgent. |
| `assignee_id` | INTEGER, → users.id (SET NULL) | Legacy single assignee = first row of pm_task_assignees; don't use it to decide who to notify. |
| `group_name` | TEXT, default `''` | Free-text group (Timeline grouping/colour; see pm_task_groups). |
| `start_date` | DATE | Start date; NULL = unscheduled. |
| `due_date` | DATE | Due / finish date; drives due and overdue alerts. |
| `is_milestone` | INTEGER, default `0` | 1 = the whole task is a key date (no span); 0 = normal task. |
| `milestone_date` | DATE | A key moment inside start..due drawn as a diamond on the bar; NULL = none. |
| `sort_order` | INTEGER, default `0` | Display order. |
| `show_id` | INTEGER, → shows.id (SET NULL) | Linked show (for show tasks, the show whose schedule/advance is edited). |
| `contact_id` | INTEGER, → pm_contacts.id (SET NULL) | Related project contact, if any. |
| `completed_at` | TIMESTAMP | When set to done; NULL = not done. |
| `completed_by` | INTEGER, → users.id (SET NULL) | User who marked it done. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
| `updated_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When the task's own fields/dependencies last changed (DB clock). |
| `updated_by` | INTEGER, → users.id (SET NULL) | User who last changed it. |
| `updated_name` | TEXT, default `''` | Last editor's display name stamped at write time. |
| `deleted_at` | TIMESTAMP | Set = deleted (soft delete). |
| `deleted_by` | INTEGER, → users.id (SET NULL) | User who deleted it. |
| `deleted_name` | TEXT, default `''` | Deleter's display name stamped at delete time. |
| `meeting_id` | INTEGER, → pm_meetings.id (SET NULL) | Meeting this task came from (an action item); NULL = ordinary task. |
| `requires_file` | INTEGER, default `0` | 1 = deliverable: can't be set done until a live file with a version is attached (pm_files.task_id); 0 = no requirement. |
| `kind` | TEXT, default `'task'` | 'task' \| 'schedule' \| 'advance': schedule/advance = a show task editing show_id's Production Schedule / Advance inside the task. |

### `pm_team_members`

*Schema:* app

Membership of a project member in a team. Removing someone from the project deletes their team rows; editing a team never changes tasks already assigned.

| Column | Type | Notes |
|---|---|---|
| `team_id` | INTEGER PK, → pm_teams.id (CASCADE) | Team. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `user_id` | INTEGER PK, → users.id (CASCADE) | Member user. |

*Keys / constraints:* `PRIMARY KEY (team_id, user_id)`

### `pm_teams`

*Schema:* app

A named set of a project's members (3.67.0), a shortcut for assigning several people at once: assigning a team copies its current members into pm_task_assignees. Changing a team later never touches existing tasks.

| Column | Type | Notes |
|---|---|---|
| `id` | SERIAL PK | Row id. |
| `project_id` | INTEGER, NOT NULL, → pm_projects.id (CASCADE) | Project this row belongs to. |
| `name` | TEXT, NOT NULL | Team name. |
| `created_by` | INTEGER, → users.id (SET NULL) | User who created it. |
| `created_at` | TIMESTAMP, default `CURRENT_TIMESTAMP` | When created (DB clock). |
