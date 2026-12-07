# Projects → show tasks (Schedule / Advance) — design for review

Status: **built in 3.79.0** (all three phases). This file is the original
proposal; where the build differs, the code and CLAUDE.md → "Tentative
shows, show tasks, follower schedules" are the truth. Differences from the
proposal: a tentative show has an OWNER and is visible to the owner, admins
and (when made in a project) that project's members, so a draft can also
be made outside a project (My Work → New draft show); its gear is never
refused for a shortage while it's a draft (checked at Confirm); a task
points at its show through the existing `pm_tasks.show_id` (no
`pm_task_shows` table) and followers live on the show
(`shows.schedule_follows_show_id`); only the schedule follows (not the
advance); Done is not gated on the schedule.

## What was asked

- A project task can be "Advance a show" or "Build the production schedule",
  and the task box shows those fields for tracking.
- It must be the **same** Schedule / Advance module the show page uses, and
  any future change to the show workflow must reach the project side too.
- Generating a show from the project, or linking one, picks which
  "Production Schedule task" belongs to it (festivals: show 1 task, show 2
  task…).
- Info is often gathered **before we know a show exists for sure**. The show
  should exist quietly in the project, not in the main 321T screens yet.
- One schedule task may serve **two shows** that are a week apart but
  otherwise the same.

The owner chose **one copy of the data, kept on the show** (no second copy in
the task, so nothing has to be synced).

## The model in one paragraph

A schedule or advance task always points at a real `shows` row. If the show
isn't confirmed yet, that row is a **tentative show**: a real show that only
the project's members can see. Everywhere else in 321T it doesn't exist (not
on the board, Home, reports, labor, asset demand, e-mails, Prism, search).
The task box shows the show page's own Schedule / Advance editor, so it is
literally the same code. **Confirm show** turns the tentative show into an
ordinary one. From then on it's a normal show, and the task keeps pointing
at it.

## Pieces

### 1. Task kinds
`pm_tasks.kind`: `task` (today) | `schedule` | `advance`. A task can only
link to shows of its own project. Many-to-many link table
`pm_task_shows (task_id, show_id, role)` with `role` = `primary` | `follower`
(see 5). `pm_tasks.show_id` stays for the existing "Make a show from this".

### 2. The editor inside the task: embed, don't copy
The task dialog gets a **Schedule** (or **Advance**) panel. It holds an
iframe of `/shows/<id>?tab=schedule&embed=1`. In embed mode show.html renders
only that tab: no sidebar, no header, no other tabs. All its existing rules
still apply: live multi-user merge, row-level autosave, history, dark days,
Day PM, PDFs. Because it's the same page, **every future change to the show
workflow is automatically the project workflow**. That was the main
requirement, and it means no rule is needed to keep two editors in step.

Phones get a full-screen "Open schedule" button (an iframe in a phone
dialog is cramped). It opens the same embed URL.

Tracking on the task card / list: a small progress line computed from
`readiness.py` facts we already have, e.g. *"Schedule: 4 days, 37 rows, last
edited Dec 6 by Dan"* / *"Advance: 41 of 58 answered"*. The task's status
stays the person's call. Optionally "Done" could be refused while the
schedule is empty, the same way 3.78.0 refuses Done without a file.

### 3. Tentative shows (the cross-cutting part, and the risk)
`shows.tentative_project_id INTEGER NULL` (NULL = ordinary show).

- **Who can open it:** `can_access_show` → a tentative show is visible only to
  members of that project (and admins in support). Everyone else gets the
  same 404 as a missing show.
- **Hidden everywhere else:** like `is_test` / `is_cancelled` today, one shared
  SQL predicate (`_SHOW_REAL_SQL`) is added to every query that lists or
  counts shows: Shows board, My Shows, Home timeline, archive, search/tags,
  Reports (`_report_shows`), Labor Scheduler / Overview / no-labor alerts,
  asset demand (`_component_demand_many`), approvals, scheduled PDF e-mails,
  auto-archive, Prism sync, Spot, readiness, weekly AI summary, dashboards,
  show merge pickers. There are about 60 call sites today (`is_test` appears
  37 times in app.py, `is_cancelled` 23). Each one is checked off in the PR,
  and a test asserts that a tentative show is absent from every list
  endpoint.
- **No side effects while tentative:** labor requests and gear may be drafted
  (it's information gathering), but a tentative show's labor isn't
  schedulable, its gear doesn't book inventory, and no e-mail goes out about
  it. All of these come from the predicate above.
- **Confirm show** (`POST …/tasks/<tid>/confirm-show`, editors): clears the
  column. It writes the same audit row `new_show` writes (so the audit log
  stays the same as today) and runs asset availability on its gear (a short →
  the existing override flow). From then on it's ordinary.
- **Drop it:** deleting a tentative show (or the project) purges it like any
  show (`_purge_show`). A project delete asks first if it holds tentative
  shows.

### 4. Generating / linking a show — picking the task
- **"New show from project"** (Shows tab) gets a picker: *Link these tasks*,
  listing the project's schedule / advance tasks that have no show yet.
- **A schedule/advance task with no show** shows *"Start the schedule"*. It
  creates the tentative show right then (name = task title, dates from the
  task) so the person can start typing. This is the "gather information
  before we know the show exists" path.
- **Linking an existing (real) show to a task that already has a tentative
  draft:** offer *Use the show's schedule* (the draft is deleted) or *Copy my
  draft into the show*. The copy reuses the schedule's existing "Import from
  show" (editor-side), so there's no new server write path. The tentative
  show is then purged.

### 5. One schedule → two shows (followers)
A task has one **primary** show (edited) and any number of **followers**.
A follower's schedule is kept equal to the primary's, shifted by the gap
between their first dates. It's re-copied server-side after every primary
schedule save, through the same `_apply_schedule_ops` path. On the follower
the schedule tab is read-only, with a banner: *"This schedule follows Show 1
(+7 days). Edit it there, or Detach."* **Detach** makes the follower an
independent copy. Only one direction and only one editable copy, so there
are never conflicts. Advance follows the same pattern if wanted (field
values copied as-is).

## Build order (each phase ships on its own)

1. **Phase A — show tasks on real shows:** `kind`, `pm_task_shows`, the
   embedded editor + progress line, task picker on "New show" / link. No
   tentative shows yet. Low risk: no main-app query changes.
2. **Phase B — tentative shows:** the column, the predicate everywhere, the
   access rule, Confirm. This is the large, careful PR.
3. **Phase C — followers.**

## Questions for the owner

1. **Who sees a tentative show?** Project members only (proposed), or also
   schedulers / asset managers (e.g. to warn about a likely conflict)?
2. **Labor and gear on a tentative show:** draft allowed but not booked
   (proposed), or not editable at all until confirmed?
3. **Should Done on a schedule task require something** (e.g. at least one
   row on every engagement day)? Or is the status left to the person?
4. **Followers:** should Advance follow too, or only the schedule?
5. **Is Phase A alone useful first** (show tasks linked to real shows), with
   tentative shows following?
