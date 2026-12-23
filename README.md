# 3·2·1→THEATER — Production Management System

3·2·1→THEATER (321Theater) is a web-based tool for production advance and day-of-show work. It was made for Dr. Phillips Center for the Performing Arts (dpc). It is one central location where you can:
- fill in advance forms,
- make production schedules,
- record post-show notes,
- control labor requests,
- record inventory and rentals,
- send schedule emails,
- share documents with crew and clients.

---

## Version Numbering

**Current version: `3.105.0`**

This project uses **semantic versioning**: `MAJOR.MINOR.PATCH`

| Segment | When to increase it |
|---------|------------------|
| **MAJOR** | Schema changes that break compatibility, a large change to the architecture, or changes that make a full DB re-init necessary |
| **MINOR** | New sets of functions (for example, the asset manager, user system improvements, the messaging system) |
| **PATCH** | Bug corrections, security patches, small UI changes, text changes |

### Rules for AI coding sessions

> **IMPORTANT for future AI sessions:** before you commit a change, find which version segment to increase. Then update `APP_VERSION` in `app.py`. The format is `'MAJOR.MINOR.PATCH'`, as a string constant near the top of the file. Do not omit this step. The sidebar footer of each page shows the version.
>
> - New function → increase MINOR (set PATCH to 0)
> - Bug correction only → increase PATCH
> - Schema changes that make a migration necessary →
 select MAJOR or MINOR from the effect of the change
> - Always commit the version change in the same commit as the function or the correction
Version history:
- `3.105.0` — **Reports → Post-Show Notes: read the notes of all shows on one page.** Before, you had to open each show to read its post-show notes. The new tab shows the full text of the notes for the dates, venue and Arts Group that you select. The notes are in groups by venue, with the most recent show first. **Note type** shows only one type, for example *Equipment / Maintenance Issues*. **Note contains** finds a word. **Shows** can also list the completed shows that have no notes. CSV, PDF, saved reports and the dashboard widget operate as on the other tabs. All users with Reports can see the tab. *Correction:* on some tabs (Missing Info, Advance Fields, Assets, Item History, Sound Levels), the filters of the tab sometimes did not operate after the page loaded. This occurred when the list of shows with days not in the dates loaded last. No schema change. Redeploy the **main app**.
- `3.104.1` — **Corrections after a review of 3.102.0, 3.103.0 and 3.104.0.** *Security rundown:* if the mail server does not confirm a send, the system does not send the e-mail again. Before, each person could get it three times. A performance without a time shows as "no time entered", not as "No performance". A show that has only a show date uses the show time. A dark day does not hide a performance or its sign-in sheet. *Highlights:* the picker shows the names of the colors. History and the import dialog use the colors of the venue. On a phone, the picker opens in front of the day template dialog. That dialog asks before it discards a highlight. A highlight on a row that does not print does not make a new PDF version. *Estimates:* the custom line form keeps your text when the tab loads again. A long link in a note does not push the amounts off the PDF page. Redeploy the **main app**.
- `3.104.0` — **Highlight rows of the production schedule.** Each row on the Schedule tab has a ○ button. Click it and select one of four colors, or remove the highlight. The row gets the color for all users immediately, and the schedule PDF prints it. The app makes the four colors from the paperwork colors of the venue: the two colors of the venue and two colors that complement them. If a venue has no colors, the app uses its own orange, teal, blue and violet. The colors are always light enough for the text on the row. A row keeps the number of the color. Thus, if an admin changes the colors of a venue, the highlighted rows change also. Day templates, *Copy from day*, *Import from another show*, Clone show, shows that follow a schedule, and History keep the highlights. You can also highlight the rows of a day template in Settings. The PDF of a schedule without highlights does not change. Schema: new column `highlight` on `schedule_rows` and `schedule_template_rows` (the app adds it on restart). Redeploy the **main app**.
- `3.103.0` — **Daily security rundown by email.** Each day at a set time, the app sends one email with the shows of the day. For each show, it gives the venue and the performance times. It attaches the production schedule PDF and the security sign-in sheet PDF, if they have data. Admins set it in **Settings → Security**: on or off, the send time, the same day or the next day, the contents, the recipients, and an email on days with no shows. The same page shows a preview for each day, sends a test to you only, and lists the last rundowns. **The rundown is off until an admin turns it on.** If a schedule changed after its last issued version, the rundown issues a new version, the same as the other schedule emails. Only the leader server sends it, one time for each day. A test server does not send it. Schema: new table `security_rundown_log` (the app makes it on restart). Redeploy the **main app**.
- `3.102.0` — **Labor on a show estimate is external labor with a flat fee.** An estimate does not use the job positions or the pay rates of the app. In Settings → Estimate Templates, *External labor* replaces *Labor blocks*. Each item has a name, a vendor, one flat fee and a note that tells what it contains. On the Budget & Estimate tab, you add the item and can change its fee, vendor and note. The amount is the quantity multiplied by the flat fee. Hours and days have no effect on it. Each line of an estimate now has a note that you can edit, and the estimate PDF shows it. **Upgrade:** the app writes the positions of each labor block into its note. The fee stays empty, because the app cannot know the price of the vendor. Set the fee in Settings, or type it when you add the item. Labor lines by the hour on an estimate that you made before keep their amounts, and show in a different table. You can edit them or replace them. The labor cost to date of a budget did not change: it includes the house crew and external labor. Redeploy the **main app**.
- `3.101.0` — **One server operates as one unit. This version also has a security and bug check of the full app, uses less memory, and has faster pages.** **One unit:** the service loads the app one time and makes the four workers from that copy. Thus, each restart does the database migration one time. It also writes each start-up line to syslog one time, not four times. One worker, the lead, does the work of the server: backups, start-up checks and maintenance. If the lead stops, a different worker becomes the lead. The sign-in limit is one count for all workers and servers. Before, each worker had a different count. The limit for LibreOffice is one limit for the server. **Memory and speed:** the workers use the same copy of the code in memory. The app compresses its pages and scripts. For example, the show page is about 100 KB on the network, before 420 KB. The help text loads only when you open Help. A page in a hidden browser tab gets changes from the server less frequently. **Hover preload:** more links preload, for example the dashboards. PDF and export links do not preload. Safari and iPhone have a trial of preload, and it stops if Safari does not use the copy. **Security:** the check did not find a procedure that lets a person on the network start code on the server. The minimum versions of the Python packages that read files are higher, because the previous minimums included versions with known faults. The app makes PDF pages from large text files and all SVG files in a different process that has time and memory limits. An Office file that expands to too much data does not go to LibreOffice. Only schedulers and content admins get the pay rates and training notes of technicians. **Files:** an upload does not lock its show while the file goes to storage. If a PDF is damaged or has a password, the document shows a page for it, and all other attached files stay. A long text file shows its first 3,000 lines. **Shows:** a merge of shows keeps the Day PMs, the day notes, the dark days, the schedule and the settlement of the duplicate. Before the merge, the preview shows what the merge cannot keep. Two persons can fill in the same PDF form at the same time. **Labor:** the app deducts a break that continues after midnight. Thus, the total of an earlier show with such a break can decrease. A template for overhead crew can have a maximum of 200 technicians. **Assets:** a unit on a cancelled or test show does not block a different show. You can change a line after an approved overbooking. **E-mail:** each automatic e-mail goes out one time, also when more than one worker starts the job. **Updates page:** the update restarts the service and shows its status correctly. If a step is not successful, the app goes back to the full version from before the update. **Snapshots:** you can restore records that a person deleted and made again. **Reports** with many settled shows load faster. New table: `rate_limits` (the app adds it when it starts). New optional `.env` key: `THEATER_PRELOAD`. Python 3.11 or later is necessary. Do the install script one time for the new package versions: `cd <app dir> && git pull && sudo bash install.sh && sudo systemctl restart 321theater`. Redeploy the **main app** and the **VPS gateway**.
- `3.100.0` — **Invoices do not charge our gear to internal shows.** For a show of an internal arts group, the invoice still lists our gear with its value, but the asset charge is $0. The value shows as **Asset Savings**, for information only. No total includes it, and it does not decrease labor, external rentals or other costs. The show also has an Internal mark on the invoice. This applies to the Final Invoice, partial invoices, the Combined Invoice, the Asset Estimate, the Pre-Show Estimate and the project invoice / quote. The budget progress of the show counts that gear as $0, because it agrees with the invoice. External rentals and labor stay charged. Shows that are not internal do not change. A copy of an invoice that you make again for a past internal show uses the new rule. Redeploy the **main app**.
- `3.99.0` — **Form preview, help with form conditions, internal arts groups, and asset savings apart from asset income.** (1) Settings → Form Fields has **Preview form**. It shows the Advance Sheet and the Production Schedule as a new, empty show gets them, from the same templates as the show page. The app does not save what you enter there. **Show hidden fields** shows each conditional field and why it is hidden. **Phone view** shows the form on a phone. (2) A new **Conditions** sub-tab lists all conditions on the advance form in plain words, by field or by trigger. It finds problems (an unknown key, an answer that the field does not have, `||`, two rules that do not agree) and gives a correction where it can. You can also paste a condition to examine it, or make one from lists. The field dialog has the same help. (3) An arts group can be **Internal** (Settings → Arts Groups → Edit). Its shows have an Internal mark on all reports, their PDFs and CSV files, the Assets tab and Asset Approvals. (4) The value of our gear on an internal show is **asset savings**, because no rental was necessary. It is not asset income. The new report **Income & Savings** shows the two figures apart, by show, month, arts group and venue. With From / To dates it also shows the part in those dates. The other reports, the project budget and the weekly summary PDF also keep them apart. External rentals stay a cost. Prices and invoices do not change. (5) Corrections: a condition that uses a multi-select field or an arts group field operates correctly (before, it was always false). A collapsible notes field obeys its condition. Schema: `arts_groups.is_internal` (the app adds it when it starts). Redeploy the **main app**.
- `3.98.2` — **The automatic weekly post-show summary email now has the financials.** Before this change, the scheduled email made its summary without labor dollars and printed no rental dollars. A summary that you made on Reports → Weekly Summary had them. Thus the Monday email showed only the notes and guest comments. Now the scheduled run collects the labor dollars, as a manual run does. At the send, the app makes one PDF for each access level. Each recipient gets the labor and rental dollars that their own Reports access lets them see. A recipient without labor access gets a PDF without the labor figures. The app removes these figures from the data, and does not only hide them. The automatic run is now a run with labor. Thus, on Reports → Weekly Summary, only persons with labor access see it in the list. Redeploy the **main app**.
- `3.98.1` — **The text in the app and in this README obeys ASD-STE100 Simplified Technical English (Issue 9).** This change includes the help panels, hints, tooltips, confirmation dialogs and toasts. It also includes the error and success messages from the server. They use approved words, short sentences and the active voice. Instructions use the imperative. The README sections after the Version history have the same changes. The README headings did not change, but two headings use American spelling: "Form Field Customization" and "Organization Logo". Labels (buttons, tabs, headings, column names) did not change. The earlier entries of this Version history are a record and did not change. New file `STE_STYLE.md` is the house guide: the scope, the rules, the glossary of this app and a table of words to replace. New tool `python3 tools/check_ste.py <files>` reads that table and shows each word that is not approved and each sentence that is too long. These items did not change: PDF paperwork (a change to the text makes a new version of the PDF of each show), e-mail text, AI prompts, and log and audit text. The code did not change: a token comparison of each changed Python and JavaScript file shows changes in text only. Redeploy the **main app**. Redeploy the **VPS gateway** also, because the messages of the sign-in gateway changed.
- `3.98.0` — **Weekly summary e-mail: pick anyone, or whole groups.** Settings → AI → Weekly summary e-mail listed only people who could open Reports, so most users couldn't be picked. The recipient picker now lists every active account (not locked, approved, e-mail confirmed), grouped under Admins / Staff / Users / Doc Viewers, with a *Find person…* box and *Select all* / *Clear* (they act on the people the find box shows). New **Send to whole groups** ticks: everyone in a ticked group gets the e-mail, including people added to that group later (the group is read when the e-mail is sent); people a ticked group already covers show as ticked *via group*. A line under the list says how many people it goes to and how many are skipped for having no e-mail address. Each address gets one copy even when a person is both picked and in a group. Document viewers can be picked (the Doc Viewers group's tooltip notes they can't open Reports, so the e-mail is all they see); the e-mail still never carries labor or rental dollars, and its note now says the Reports link needs Reports access. The send log says *No recipients selected* when nobody is picked. Saved picks are kept, except accounts that are locked, pending approval or have an unconfirmed e-mail address — those are skipped at send and dropped on the next save. Redeploy: **main app** only.
- `3.97.1` — **Job Position categories can't be duplicated.** Settings → Job Positions accepted a second category with a name already in use ("Lighting" twice), so the position category pickers listed two identical entries and positions were split between them. Adding or renaming a category now refuses a name another category already has — capitals and spacing ignored, so "lighting" or "Lighting  " count as "Lighting" — with a message naming the existing one; two saves at the same moment can't both get through. Renaming a category to a different capitalisation of its own name still works. Categories already duplicated are left as they are (rename or delete one by hand). Redeploy: **main app** only.
- `3.97.0` — **UI sweep: leaner pages, shorter text, fewer clicks.** A review of every main area. These changes only reword, merge or move controls within a page; nothing changed about what is saved or who may do what. **Settings:** *Email* — Advance auto-email, Production schedule auto-email and the send hour are one *Scheduled PDF emails* card with the next-send preview inside it, and every card's **Save** now saves only that card (before, three buttons each saved all five cards). *Users* — the list comes first, with a *Find user…* box; adding is behind **+ Add User**. *Spot Sound Levels*, *Prism Sync* and *Projects Access* have their own entries in the Settings menu and in *Find a setting* (and Projects Access now sits inside the menu instead of behind a *← Modules* button); Spot and Guest Comments get a **Turn module on** button while off. Module descriptions are one line each; *My Account* says what it really holds (password + e-mail notifications; theme is the sidebar ☀/☾). *AI* — the AI node panel and the Ollama install command fold away once set up (the summary line still shows the node's state). *Server & Logs* — the syslog text is one line, with *What gets logged* folded. *Job Positions* — positions first, the read-only Venues list folded. The menu fades at the bottom when more items are below. **Show page:** shorter tab labels so all nine fit on one row (Advance · Schedule · Labor · Sign-In · Assets · Post Show · Budget · Comments · Files; full names on hover, links unchanged); the Schedule tools menu (*Schedule ▾*) sits on the day-tabs row; phone schedule rows scroll sideways instead of cutting times off; **Comments** — the thread scrolls with the page and the *Add a comment* box stays on screen (opening the tab or posting goes to the newest comment; editing an older one keeps your place); the admin *History* chip shows only on edited / deleted comments; *Sign-In* — two cards instead of four; *Labor* — **Quick fill times** is a button that opens by itself when you tick rows, each day has **+ Add Line** in its header, the cost card's PDF is a plain *Estimate PDF*; *Post Show* — one Settle Now button while unsettled; Form Fields hints only for people who can edit fields; consistent Files-tab labels. **Assets:** overbooked items are flagged where you look — a ⚠ on the item in the Asset Manager with *N over on <date>* and links straight to each show's line, red chips on the affected lines in **Asset Approvals**, and the Overbooked list links to the exact line and the calendar month; Approvals has Expand all / Collapse all and opens up to five pending shows by itself; *Show retired* sits in the search bar. **Estimates:** one sentence per card, the add bar opens on the kind that has something to add, a *Templates* button on the Estimates list. **Labor pages:** Labor Scheduler and Overhead load as soon as a date changes (no Load button) and keep the range in the address bar (so a reload or a shared link shows the same days); Labor Overview has **Edit in Scheduler →** for the week; the Scheduler's *Save All* became a *Retry unsaved* button that appears only after a save failed (every edit already saves itself); Skill Tracker has a Sort menu and *Find technician…*. **Navigation, Reports, help:** the phone header's search opens quick search in place; the sidebar name opens My Account; *Happening Today* cards open the show's Schedule; on phones the board's search row sits above Happening Today; **Reports** — saved reports open from a **Saved ▾** menu in one click, and the page reopens on the tab you used last; Timeline and Reports help rewritten (two wrong statements fixed); the Inbox guide under every page's help is folded. Also: Settings → AI's chat no longer logs a failed request while AI is off. Redeploy: **main app** only.
- `3.96.0` — **Settings → AI gets a small chat, and the Cluster page shows what the AI node is really running.** **My AI chat** (Settings → AI, admins): type a question and get an answer from the model, picking where it runs — *This server* (the Ollama on the server you're signed in to) or the *AI node* (the shared GPU box); a side that isn't ready right now is greyed out in the picker. Basic on purpose: one conversation per person (other admins never see yours), the last 40 messages go along as context, Enter sends (Shift+Enter for a new line), one answer at a time, and **Clear history** deletes your whole conversation (an answer still being written is cancelled and never added). Each answer is an ordinary queued AI job (it waits for a free AI slot like AI Extract, and never fails over to the other side — you picked it), but it keeps no transcript and is not listed in AI History; the text never reaches the audit log, syslog (ids and character counts only) or DB Snapshots. Up to 400 messages are kept per person. **Cluster display:** the AI NODE row used to show the node's *configured* model — which falls back to this server's local model name — not what the node actually had loaded. Each server's 60-second AI check now reads the node's loaded models (its `ps` route, which the node already had) and publishes them in the heartbeat; the row says **Running: <models>** (or *Nothing loaded*), from the freshest check among the servers, so a model the node unloads drops off within a minute; the tooltip adds the configured model and what is installed. Schema: new table `ai_chat_messages` (auto-migrates on start). No AI node change. Redeploy: **main app** only.
- `3.95.0` — **An estimate now records what it was built from: the show's tech rider, or the Programming department's show description.** In the show page's *Budget & Estimate* tab, right under the estimate's heading, a new **Built from** card says at a glance what the numbers rest on — *Built from the tech rider*, *Built from the Programming description*, or a warning *Not recorded yet*. **Tech rider:** *+ Attach the rider* uploads the rider (PDF, Word .doc / .docx, Excel / ODS / CSV, a text file or a PNG / JPEG image — the file's own bytes decide the type, up to the usual upload size); a later revision is attached next to it (*+ Attach a revision*), newest first, each with its size and who uploaded it when, and a *Download* button. *Remove* does not delete: the file moves to a folded **Removed** list (who removed it, when) and can still be downloaded, because the point is to know what the estimate was built against — there is no way to destroy one (its database copy is compressed, its S3 copy kept). **Show description (from Programming):** when there is no tech rider, paste the description the estimate was built against; it saves like the estimate's notes (one field at a time, someone else's newer edit of it is never overwritten blind). Both are fixed once the estimate is **locked** (by hand or by pulling the show live) — reopen it to change them — and read-only accounts only see them. The **estimate PDF** gains a *Built from* section (the rider file names and upload dates and / or the description; *Not recorded* when there is neither), and the **Estimates & Budgets** list a *Built from* column (Rider / Description / —). Admin only, like the rest of estimates. Under the hood: new table `estimate_documents` and column `show_estimates.basis_description` (both auto-migrate on start); file storage kind *Estimate riders* (S3 prefix `estimate-docs/`) in the File Redundancy copy / verify tool; the upload never holds a database transaction open while it talks to S3; a show merge always keeps the duplicate's riders (they move with its estimate, or are moved over as *Removed* when the keeper keeps its own estimate), discarding a draft estimate moves its riders to *Removed* so a later estimate never reads as built from them, a show delete takes them with it, Clone show never copies them, and they are in the DB Snapshots per-show restore and the idle-draft activity check. Audit *ESTIMATE_DOC_UPLOAD* / *ESTIMATE_DOC_ARCHIVE* (file name, size, type and SHA-256 — never the bytes) and the description's old → new in *SHOW_ESTIMATE_EDIT*; syslog lines carry ids and byte counts only. **Also in 3.95.0 —** **Copy gear, not rentals:** a locked estimate's *Copy rentals to the Assets tab* is now **Copy gear to the Assets tab**: its in-house gear lines (catalog items without the External Rentals designation) are added to the show's real gear list once, each through the normal Assets-tab add, so they take the show's dates, are checked for availability, priced from the rate card and need asset approval (lines that can't be added are listed). External rentals never copy. **External Rentals catalog = estimates only:** the show Assets tab's *External rental* dialog and Approvals no longer offer the catalog picker; an external rental on a show is always the real vendor quote / PDF. **Past overbookings clear themselves:** the Asset Manager's *Overbooked* badge and list only look at today onward, a past show's gear line no longer shows OVERBOOKED, and the availability calendar greys past overbooked days instead of marking them red (the bookings themselves are never changed). **Asset Manager groups:** *+ Add* inside a group now pre-selects that group (leaving it blank used to create a new top-level entry that looked like an empty folder); an item with nothing under it shows as an item (◈) and opens its details instead of an empty folder; the dialog's *Group* field lists only that category's groups, and a group that holds items can't be moved under another. Schema: new column `show_estimates.gear_copied_at`. Redeploy: **main app** only.
- `3.94.2` — **Show Estimates & Budgets are admin-only for now.** Only admins (not document viewers) see the show page's *Budget & Estimate* tab, the *Estimates & Budgets* sidebar page, Settings → *Estimate Templates* (before: also content admins, asset managers and labor schedulers) and the new-show *Start with a cost estimate* option; every estimate, budget and template address answers "not found" for anyone else, including a form that asks for an estimate anyway. Read-only admins can look but not change. Confirming a draft show still locks its estimate and seeds its budget whoever confirms it, so nothing is lost while access is narrowed. The External Rentals catalog (Asset Manager) and External / IATSE labor (Labor Requests tab) are not part of this and are unchanged. Redeploy: **main app** only.
- `3.94.1` — **The show page's Budget & Estimate tab now reads as two clearly separate parts.** On top, the **live budget** (a teal *LIVE* badge and edge): the figures this show is tracked against, with its progress filling in from the show's labor, gear and rentals as it gets advanced, and whether the budget was typed in by hand or taken from the estimate. Below it, in its own outlined area, the **Estimate builder** (*PLANNING*): a short note says it is a planning tool — labor blocks, external rentals and catalog gear priced roughly, nothing booked or invoiced — and when its totals reach the live budget (locking the estimate or pulling the show live, unless the budget was typed in by hand, or any time with *From the estimate*). The estimate's own heading reads *Working estimate* (draft) / *Quoted estimate* (locked). The tab is renamed *Budget & Estimate* (same link, `?tab=estimate`) to match the order on the page. Display only: nothing about how budgets or estimates are stored or calculated changed. Redeploy: **main app** only.
- `3.94.0` — **The Audit Log now records what was actually changed — old → new — for everything people save, including saves that changed nothing, and Undo shows exactly what it will do first.** **What is captured:** every save on the show page and across the app now records the fields it changed with their old and new values (like the Sign-In Sheet already did): advance answers, schedule rows and cells (added / removed / changed rows, day order, dark days), post-show notes, history restores and follower copies, performances, comments (post, edit, delete, restore), files (name, size, type, which field — never the file itself), PDF forms, show archive / restore / cancel / delete / merge / clone / confirm, schedule issues; every labor line by its number (add, edit, delete, preset applies — one entry per line created — the Labor Scheduler, Post-Show settlement lines, Settle / Re-sync, labor notes and Day PM, billable items, Overhead & Project Crew); gear lines, approvals, company re-pricing, external rentals, external / IATSE labor, piano tunings, estimates and budgets, the asset catalog; users, contacts, settings (old → new; passwords and keys read "(changed)", never their value), form fields, templates and presets, positions, technicians, arts groups (with each affected show), site messages, e-mail error clean-ups. **A save that changed nothing is logged too**, marked *No changes*, so "I saved it" can be checked either way (automatic and repeated saves are kept out: the Labor Scheduler's *Save All* now sends only rows that changed, and a notes box no longer saves when you only click in and out). Scheduled jobs (Prism auto-import, Spot captures, e-mailed PDFs, auto-archive, schedule auto-issue, piano auto-complete) write their entries as **System** — before, those entries were silently lost. **A deleted show keeps its history** (entries keep the show's number and name). **Labor request #:** every labor line shows its number (Labor Requests tab, Post-Show grid, Labor Scheduler); for admins it links to that line's full history. **Audit Log page** (Settings → Audit Log): a Field / Before / After table for each entry instead of raw data (raw data still one click away), a *Saves* filter (changes only / no-change saves only), a record filter (e.g. *Labor request* + 123), a search box (detail, user, show name; the last 90 days unless a From date is set), System and deleted shows in the user / show lists; admins also get an **Audit log** button on each show. **Undo preview:** Undo opens a window that says in plain words what it will do — the fields it will put back (and which of them were changed again since, which it would overwrite), the line it will delete or re-create — and nothing happens until you confirm; if the data moved while the window was open it asks you to look again. Labor line edits and deletes, scheduling changes, settlement line edits and deletes, and Overhead line edits and deletes can now be undone; a settlement line already pulled again is never re-created twice, and a re-created labor line is linked back to its settlement lines. Read-only admins can't Undo show data (the same rule as the labor screens). **Syslog:** every Audit Log entry is also sent to the syslog server as one `AUDIT` line once it is saved — entry #, action, record, show #, user, IP and the *names* of the fields that changed (never their values); Settings → Server & Logs → Syslog → *Send the audit log too* (on by default); a save that is rolled back sends nothing. **Review before release** (security, efficiency, memory, help text — each finding re-checked by a second reviewer; 37 confirmed, all fixed): the Audit Log's deleted-show list and search no longer scan the whole log (7.7 s → 5 ms and 1.9 s → 70 ms on a million entries); settings are read once per page instead of several times (show page 13 → 7 queries); show polls read a draft's privacy columns once; *Email PDF* sends run on two reused threads per worker instead of a new thread each (each new thread kept ~330 KB of font data for good); a failed database commit can no longer fire later syslog lines; several gear and warehouse entries are now written in the same transaction as the change; a contact synced at startup is no longer logged once per worker; search's *Edited by* ignores no-change saves; the Audit Log help, the labor help panels and the syslog settings text describe the new behaviour. Schema: `audit_log` gains `show_name` and `no_change`, two indexes, and its show link no longer clears when a show is deleted (all applied automatically on startup). Redeploy: **main app** only.
- `3.93.0` — **An External Rentals catalog, external / IATSE labor bills, show budgets, Notes on every asset, arts-group merge, and reminders about forgotten draft shows.** **External Rentals catalog:** an Asset Manager category can be ticked *External rentals*; its items are things you rent in (RF package, video wall, 15k / 20k / 40k projector…) with a vendor, a rate (flat / per day / per week) and notes. They are never inventory: no units, no availability, no kits, no company rate cards, never on the Assets tab as gear (every inventory path refuses them, and a category can only switch sides while its items have no inventory use). They are what estimates quote from (*Add external rental*) and they prefill the Assets tab's **External rental** dialog and Approvals. The 3.92.0 estimate *packages* were moved into an *External Rentals* category once on upgrade; Settings → Estimate Templates keeps only the labor blocks. **Notes on every asset type** (Asset Manager → Notes, up to 4,000 characters — e.g. *"for a roughly 16:9 wall, 50' wide, includes processing and a video wall tech"*): shown in the item's detail pane and in the show page's Add Asset browser (PMs see them), and copied onto an estimate line. **External / IATSE labor** (Labor Requests tab → *External labor*): a line per crew bill — description, vendor, optional work date, cost, and the paperwork (PDF, Excel, ODS or CSV; *Read total* suggests the amount from the file, a person confirms it). It is labor: both labor engines add it after the day subtotals, so it reaches the labor estimate / pre-show estimate PDFs and, **once labor is settled**, the Final and Combined Invoice (its paperwork appended; Excel converted to PDF, and a file that can't be converted is named on the invoice instead of silently missing). On a partial invoice a dated line bills in the range holding its work date and an undated one only where undated charges are included, like other undated charges (work dates outside the show's run are refused). Readiness and the no-labor alert count it as labor. File stored like every other file (new File Redundancy type *External labor paperwork*). **Show budgets** (Estimate tab → now *Estimate & Budget*): a total and / or labor, gear, rentals and other figures — typed in when the number came from elsewhere, or taken from the estimate. Confirming a tentative show with an estimate **seeds** the budget from it (only the parts the estimate has; re-locking a reopened estimate refreshes a budget still taken from it, never a hand-edited one), and the tab shows **progress**: the show's current labor (settled figures once settled), gear and rentals against each budget figure. The Estimates page (now *Estimates & Budgets*) lists both. **Arts groups** (Settings → Arts Groups): renaming a group renames it everywhere it is used (advance answers, schedule, rate cards, gear lines priced on its card), **Merge into…** folds a duplicate into another group (with a *Find duplicates* list), and deleting a group that is in use asks where its uses should go. Only values still equal to the old name are changed, so a PM typing in the same field at that moment keeps their edit; read-only admins can't rename or merge; Undo reverses a rename. **Forgotten drafts:** Settings → Shows → *Remind admins about draft shows idle N days*: after N days (default 365, 0 = off) without any activity, a tentative show raises a notification for the admins (daily job, leader-gated; optional one digest e-mail) and the Tentative shows list marks them IDLE, with **Archive** / **Archive all idle** — drafts are archived, never deleted, so they can still be looked up and restored; an archived draft must be restored before it can be confirmed. **Review before release** (security, multi-user / cluster, billing workflow, data rules — each finding re-checked by a second reviewer; 29 fixed): two people editing the same external labor line, estimate or budget from different servers now get a *changed by someone else* answer with their typed value kept, never a silent overwrite (writes queue one at a time; each field is checked against the value the page last saw); an arts-group rename never overwrites a value saved at the same moment; *Read total* runs at most two at a time per worker and takes files up to 25 MB; Excel → PDF conversion no longer holds a database connection; the Piano Tuning dialog can't put back a status that changed since it opened (e.g. auto-completed); piano auto-complete skips cancelled and test shows; the estimate's compare lines up like with like and counts billed piano tuning charges as rentals; Copy rentals skips lines already on the Assets tab; a labor block applied twice can be removed on its own; Undo and DB Tools can't move an item across the inventory / external-rental line once it is used as inventory. An end-to-end test of every feature on PostgreSQL (about 320 server checks and 170 browser checks, desktop and phone) then led to: a restored draft starts a new idle period (it could stop being reported); an archived draft no longer offers *Confirm show*; saving the reminder days alone keeps the e-mail choice; leaving the Estimate tab with an unsaved refused edit asks first; the labor-block position picker is usable on phones. Schema: new tables `show_external_labor` and `show_budgets`; new columns `asset_categories.is_external_rental`, `asset_types.ext_rate` / `ext_rate_basis` / `description`, `shows.tentative_stale_alerted_at`; table `estimate_packages` retired (its rows copied once into the catalog). All applied automatically on startup. Redeploy: **main app** only.
- `3.92.0` — **Show estimates, piano tunings that complete themselves, and a switch for Readiness.** **Show estimates** (new module `estimates`, on by default, Settings → Modules): a show — usually a tentative one, which can now be created with no date, time or venue — gets an **Estimate** tab (New Show has a *Start with a cost estimate* box). Add a **labor block** (e.g. *IATSE 7 LX / Carp / 2 Fly*: type hours per day, days and how many crews; each position is priced at its special rate, else the highest included technician rate, with overtime past 40 h a week at 1.5×), a **package** (*Small RF package*, *Big video wall*, *20k projector + lenses*… priced flat, per day or per week — since 3.93.0 these are External Rentals items in the Asset Manager, see 3.93.0), an item from the gear **catalog** (its day / week rate card), or a custom line; then a contingency % and notes. Every line keeps its own copy of the numbers, so editing a template never changes an estimate, and anything on a line can be adjusted by hand. Templates live in **Settings → Estimate Templates** (admins, content admins, asset managers and labor schedulers edit; others view). **Pulling the show live** (Confirm show, from the tab or anywhere else) **locks** the estimate as quoted — the numbers stay as they were — and the tab then compares the quote with the show's real labor, gear and rental figures as the PM advances it; **Copy rentals to Assets** (once) turns the estimate's external rentals into ordinary external rentals for the PM to adjust. Labor and gear are not copied (they need real dates). An ordinary show's estimate can be locked by hand; an admin can reopen one. A new **Estimates** page in the sidebar (System) lists every estimate you can see with its totals; estimate PDF from the tab. Writes are rev-checked (two people editing get a reload, never a silent overwrite); a confirm that is rolled back (gear clash) also unlocks the estimate. Clone show does not copy estimates; a merge moves the duplicate's estimate to the keeper when it has none. **Piano tuning completion:** Piano Tuning → *Completion* chooses **Manual** (as before, the default) or **Automatic: N days after the show** (0–60). The hourly job (leader-gated) marks a *Scheduled* tuning Completed once its show's last day (or a house tuning's own date) is N days past — same service-log entry and bell clean-up as a manual completion, audit by `system`, syslog `PIANO_AUTO_COMPLETE`. Requested / seen tunings are never auto-completed (nobody has booked the tuner). **Readiness** now has its own switch in Settings → Modules (on by default): off hides the Settings entry, 404s its pages and drops the readiness flag from the Shows by Venue widget. Schema: new tables `estimate_labor_blocks`, `estimate_labor_block_rows`, `estimate_packages` (replaced by the External Rentals catalog in 3.93.0), `show_estimates`, `show_estimate_lines` (applied automatically on startup; the sidebar's Estimates link is added once to a saved sidebar layout). Redeploy: **main app** only.
- `3.91.0` — **Weekly summary PDF: the week's own figures first, the full runs beside them.** 3.90.0 only flagged shows running past the week; their whole-run money still filled the totals (a 5-week Nutcracker put all $9,000 of its gear in every week). Now the Billing and Labor tiles and each show's Billed cell lead with what was billed INSIDE the week, using the partial-invoice rules (3.83.0) — gear prorated by rental day (flat-charge consumables on their start date), settled labor by day worked (overtime still worked out over the whole show), external rentals in the week that holds the run's first day — and print the whole-run figure small underneath ("Full runs $…" / "Full run $…") wherever the two differ. Back-to-back weeks add up exactly to the full run. New app.py helpers `_report_rental_totals_period` / `_report_labor_cost_period` (thin wrappers over `_asset_line_period_bill` and the settlement engine; `_report_period` bills undated charges only in the period holding the show's first day, so weeks before a run never double-count them) feed new facts `assets_in_wk` / `assets_ext_wk` / `labor_total_wk` / `labor_hours_wk` (facts only, never sent to the model). Summaries made before this keep the old whole-run layout; press **Generate** (not Regenerate) on that week to get the new figures — the AI text is reused, no new model call. Redeploy: **main app** only.
- `3.90.0` — **Reports: a date range now includes every show running in it, with a note on the ones that run past it.** The Reports filter used to place each show on ONE date (show date → load-in → first performance), so a show that started before From was left out even while it was on stage. The weekly summary already took every show whose load-in → load-out or performances overlap the week, which is why its In-house gear total ($23,719 for Dec 7–13) didn't match Rental Lines ($14,595): the Nutcracker run (Nov 23 – Dec 28, $9,000) and Death Becomes Her (Nov 30 – Dec 7, $225) were only in the summary. **Now:** `_report_shows()` takes a show when ANY day of its run (load-in, load-out, show date, performances, first to last) falls in From–To, the same rule as the weekly summary, on every Reports tab. Figures stay whole-show (no proration). **Note on shows that run past the range:** the Reports page prints "N shows also run outside these dates" with each show's run above every tab built on that show set (not Guest Comments / Weekly Summary; new `/api/reports/range-note`); Rental Lines adds a **Show runs** column (CSV too) and "Runs past these dates" under the show name; report PDFs print the same note under the filters. The weekly summary PDF marks those rows "Runs past this week" and adds "Includes the full run of N shows that run past this week" under Billing. New runs store each show's run (`span`, facts only, never sent to the model); older stored runs read it from the shows table when the PDF is opened, so last week's PDF gets the note without re-running the AI. Redeploy: **main app** only.
- `3.89.2` — **Hints and footnotes: shorter, and nothing that reads the wrong way.** A pass over the help text, footnotes and tooltips across the app (Settings, the show page, Reports, Guest Comments, Spot, Search, Shows, Projects). **Removed:** notes that only explained the plumbing (how often Who's Online pages check in, the worker-ID essay on Cluster, what the AI node and gateway don't do), "never an outside service" / "no name is ever stored" style reassurances that read as if the opposite were possible, version numbers in user-facing text ("deleted before 3.87.0"), an audit-action list naming actions the app no longer logs, and redundant asides ("15 = two weeks + one day", "It is issued ahead of the show"). **Simplified:** the advance save delay, the timeline's NOW line, sidebar "Visible to", the show-time hint, the Search tags label ("must have every tag"). **Corrected:** "Undo all AI" no longer claims nothing is lost (comments the AI already discarded don't come back); the venue list note pointed at the wrong tab; budget Variance now says when it shows "—" (the old text said "lines that have both", which wasn't the rule); the Projects pages now say administrators can open a project for support, matching how access already works. Text only — no behaviour change. Redeploy: **main app** only.
- `3.89.1` — **Who's Online: dropped the "no keystrokes are recorded" notes.** The footnotes under both Who's Online tables said what is NOT recorded; read on screen, that line suggested the opposite. They now just say how often pages check in. Nothing about what is collected changed. Redeploy: **main app** only.
- `3.89.0` — **Who's Online covers every page; a Missing Info report; clearer show-time entry.** **Who's Online (Settings):** a new **People online · every page** panel lists every signed-in page that is open anywhere in the app — not just show pages — with who, which page (title + path, a link), Typing / Active / Idle / Other tab / Gone, which app SERVER answered it (and gateway vs internal + IP), how long it's been open and when it last checked in, plus a summary (people, open pages, how many are active right now, and a count per server). Each page checks in every 30 s (once a minute in a background tab) and says goodbye when it closes (new `user_presence` table, `POST /api/presence` + `/api/presence/leave`; rows pruned after 10 minutes). Like the show-page activity, it sends a state only — the path (a show's `?tab=` at most, never a query string), the page title (blank for project pages) and when input last happened — never keys, field contents or search text; the ping never keeps a sign-in session alive. The show-page panel stays below for the tab and field. **Settings → Update** now says, before you press Apply, who has a page open on THIS server (the one the update restarts), who is typing or active right now, and who is on other servers; the Apply confirmation repeats the count. Pages loaded before this version only appear once reloaded. **Reports → Missing Info (new tab):** how many shows / events have no show date, no show time, no show length, no production schedule or no PM — with a percentage per check (click one to list just those shows), a ✗ / ✓ grid per show, a When filter (past / upcoming) and a switch to leave out shows with no date at all; it follows every Reports filter, has CSV + PDF, and saves like any report. Show length = for every timed performance, a schedule row that day starting at the show time with an end time (the same rule sound-level capture uses to find when a show ended). **Advance → Add a show time:** the field no longer shows "19:00" as grey example text (it read like a time already filled in); it says **HH:MM**, accepts 7:30pm / 1930 / 19:30, and refuses text that isn't a time instead of saving it. Redeploy: **main app** only (schema migration auto-applies on restart; no AI-node or gateway change).
- `3.88.0` — **Cluster shows the AI node; Audit Log names what it changed; Who's Online shows activity; friendlier Asset DB Tools.** **Settings → Cluster:** the AI node is now listed as a member (purple **AI NODE** row) beside the app servers: its host name, node-script and Ollama versions, whether it has the model (and whether it's loaded in GPU memory), when it was last checked, and how many servers reach it (hover for which ones, and why a server can't). The node has no database access by design, so the row is built from what the servers already report about it every minute (heartbeat `ai_state` gains `nhost` / `nnv` / `nms` / `nsrc`); before any server has probed it, this server's configured node is shown with the reason. The VPS gateway is deliberately not listed — it does no processing. The "Worker ID" line now explains why it changes: each refresh is answered by whichever of the server's workers is free (it is not tied to a person or session). **Audit Log:** the ENTITY column now shows the NAME under the id (technician, asset type, unit with its serial, gear line, show, labor line, user, contact, field…) with the details on hover; asset entries link straight to the matching row in Asset DB Tools, shows to the show. One batched query per entity type on the page; a row deleted since shows the name from the entry's own snapshot, marked "(deleted)". ASSET_ITEM_ADD (which logs the TYPE id) is labelled as that type. Display only — the log itself is unchanged. **Who's Online:** each show-page session now shows **Typing / Active / Idle (for how long) / Other tab / Gone** and the field (by label) the person is in, and the pane refreshes itself every 10 s while open. The page reports a state with the check-in it already sends (no new requests) and keeps only timestamps — never keys or field contents (new `active_sessions.activity` / `idle_secs`). **Asset DB Tools:** the dialogs were transparent (they used a class with no styling) — they are now the app's normal solid cards, with Esc to close; the edit dialog uses plain-language field names (the column name stays small beside each), highlights what you changed with the old value, and counts the changes before you save; each table has a one-line explanation and a matching search hint; every `#id` reference (type, unit, category, container, system) is a link that opens that row, the show name opens the show; the merge dialog has a filter box; `?table=…&q=…` opens a table already searched. The Asset Manager's Overbooked dialog had the same transparent-card bug and is fixed too. Redeploy: **main app** only (no AI-node or gateway change).
- `3.87.2` — **Full streamline pass: security fixes, leaks, dead code and duplicated code.** A repo-wide sweep (every module, script and template) with each finding re-checked before and after the fix. No remote-code-execution hole was found. **Security:** accounts still awaiting approval can no longer sign in by password or request a gateway code, and a session flagged pending ends on its next role refresh. Several places that put user-entered text into the page unescaped are fixed (Estimated Labor Cost position / technician / level names, comment avatars, the performance row redrawn after a save, the Skill Tracker position name, the in-app updater's commit list and log). The advance PDF no longer lets an uploaded image (SVG) make the server fetch other URLs. Raw error text is no longer returned to the browser (merge, invoices, sign-in sheet PDF, asset members). The in-app updater only restarts the app's own service. Public dashboard widgets cap their date range. DB Snapshots read only this app's two schemas from a dump. A read-only admin can no longer delete an orphan project. **Bugs:** a swallowed audit or notification error could silently discard the save it belonged to while the page reported success; those helpers now run in a savepoint (`db.savepoint()`). Bulk show delete now goes through the normal purge (AI output, stored PDFs, project and chat links). Concurrent advance / post-show exports can no longer issue the same version number. Post-Show notes ignore the internal settlement / billing keys if a client sends them. Delete comment refuses read-only accounts like post and edit do. Performance dates and times, settlement times, asset counts and coordinates are validated (400 instead of a 500), and a JSON body that is not an object now gets the route's own answer everywhere. An asset type can't become its own parent. Asset approval e-mails skip locked and pending accounts. The updater clears its running flag (a second Apply no longer gets 409 until a restart), runs migrations with the app's own Python and checks the result. Port change restarts `321theater` (it named the old service). Forgot-password matching ignores case. The Rental Lines report filters company, venue and dates like every other report tab. Concurrent Prism imports can no longer create the same show twice. A pending S3 delete now waits for the database commit (PDF templates, external rentals). Who's Online shows times again. File-storage totals over 2 GiB, the public-dashboard Copy button and S3 settings containing quotes work again. A project date shift withdraws stale due / overdue notices. **Leaks / load:** the PDF form filler releases its pdf.js worker; the AI slot poll and the inbox poll pause in hidden tabs and resume after back / forward; S3 clients are reused instead of built per call; the SMTP test closes its socket; DB Snapshots stream large rows without quadratic buffering and no longer load every show's file bytes into memory for a per-show restore; a few connection paths gained try/finally. **Dead code removed:** the orphaned `asset_reports.html` template, unused helpers, constants, imports and routes with no caller anywhere in the app (crew-member reorder, the `/api/pay-rate-levels` list, asset-item contents / set-container, contact recipient toggle, job-position reorder), and the old bell-panel fallback. Duplicated code folded into shared helpers: `_put_app_setting`, `_show_write_refusal`, `_is_asset_authority`, `_pdf_email_send_hour` (the jobs now clamp the hour 0–23 like the preview), `_first_perf_dates`, the drag-to-reorder binders, the gateway's authenticated tunnel call, `db_adapter.read_app_port` (start.sh / install.sh), and more. No schema change. **Redeploy: main app, VPS gateway and AI node** (no signing or route change, so the three can update independently).
- `3.87.1` — **No-data-loss follow-up: closes the gaps a review of 3.87.0 found.** (1) **Opening an older show could overwrite a saved answer.** A dropdown option or multi-select pick that is hidden by a condition ("show when…") was reset or cleared as soon as the page opened, and the change autosaved. That happened whenever the show's saved answer sat under a condition that is false for it: older data, or a condition added later. Now a hidden option only resets or clears when someone changes the trigger field on that page. A saved answer stays exactly as saved. (2) **A field's type can no longer change to or from File upload, PDF form, Notes or Piano tuning while shows hold data for it.** Those types keep their data elsewhere or show no value, so the change hid every show's answer. The save now refuses and says to retire the field and add a new one. Other type changes still work, with the 3.87.0 "Saved value" note. (3) A retired schedule header field that **mirrors an advance field** now stays only on shows created before it was retired (or that hold their own value for it). Before, every new show that filled the advance field brought the retired header back. "Shows with data" in the Retired list uses the same rule. (4) **Readiness** no longer marks a show down for a retired field listed as required, or a retired labor question, that the show can't even see. Shows that answered it still count it. (5) The show page no longer stops working (comments, schedule and post-show tabs dead) when a multi-select holds a plain number or yes/no left over from a type change. (6) The production schedule PDF's full-width and contact-grid header fields linked to an advance field fall back to the field's own value, as the info bar already did. (7) A field that is retired because its section was retired can now be deleted permanently (when no show has data). Before, a retired section with fields could never be cleaned up. (8) Audit-log Undo of a field or section retire refuses if the form would end up with two Piano Tuning panels, like Restore does. (9) The live Schedule tab mirror keeps showing the field's own value instead of switching to "—". (10) **Values with no field** now also lists files and filled PDF forms left by upload / PDF form fields deleted before 3.87.0, and **Recover** recreates them as the right field type, so the files show again. (11) Older, separate bug: **merging two shows** dropped the duplicate's schedule header values and filled PDF forms. Both now carry over to the kept show, filling only what it lacks (dark-day flags stay with the duplicate's dates). No schema change. **Redeploy: main app only.**
- `3.87.0` — **Removing or editing a form field never loses a show's data.** Settings → Form Fields: **removing** an advance field, a whole section, or a production-schedule header field now *retires* it instead of deleting it. New shows don't get it. Any show that already holds a value keeps showing it on the show page (tagged **Retired**, still editable; clear it and it goes away) and on its advance or schedule PDF, so older shows keep working as they did. Before, the definition was deleted outright: the value stayed in the database but vanished from the page and PDF, a section delete took every field in it along, and a new field with the same key quietly took over old shows' values. Each Settings tab now has a collapsible **Retired fields** list with **Restore** (it goes back where it was) and **Delete permanently**. Delete permanently is offered only when no show has a value; a retired section can be deleted only once it is empty. A retired field keeps its key, so nothing new can reuse it. Fields the app relies on (show name, dates, venue, Production Manager, Performance Company, load-in / load-out) can't be removed. Neither can an advance field that the schedule header mirrors (unlink that first). **Editing** a field is safe too. If an option is removed from a dropdown or multi-select, a contact leaves a department, or a field's type changes, a show that holds the old value shows it as an extra "(no longer an option)" choice or a "Saved value" note, and the live sync never writes the control's stand-in over it. Before, the page quietly showed a different option, and the next save of any field could overwrite the stored value. **Recovery:** values left behind by fields deleted before this release are listed under "Values with no field" with a **Recover** button. It recreates the field as a retired field, so those shows show the value again. Retired fields don't count in Readiness or project progress. AI Extract never fills them, they stop sending field-change alerts, and a cloned show doesn't copy them. Reports still list them, labelled "(retired)", because reports cover past shows. Audit-log Undo flips a retire / restore back, and won't hard-delete a field that shows hold data for. New columns `retired_at` on form_sections / form_fields / schedule_meta_fields (added automatically on start). Also fixed: the app-wide venue list dropped every option when the Venue field had a conditional option. **Redeploy: main app only.**
- `3.86.1` — **Weekly summary PDF: no more overlapping cells.** In the Shows table the dB badge spilled out of the narrow Sound column onto How it went, and Billed sat tight against Guest. Sound and Billed are wider, every column gets more side padding, and row dates drop the report's own year ("Dec 9 – Dec 10" instead of "Dec 9 – Dec 10, 2026"; another year still prints), so Dates no longer wraps to three lines. **Redeploy: main app only.**
- `3.86.0` — **Weekly summary PDF rebalanced.** Page 1 now reads as an executive summary: Highlights beside Issues & incidents, with Recommendations & follow-ups under the issues; Patterns & trends beside a new **Labor not settled** box that groups the unsettled shows by venue (count + names) instead of one long sentence. The separate Guest feedback / Post-show survey blocks on page 1 are gone — the full guest comments and PM notes already print under each show in the Shows table, so page 1 no longer repeats them. Issues are now short headlines ("Background lights too intense — guest covered their eyes") rather than quoted comments; the full text stays in the show's notes band. The Shows table uses fixed column widths (venue, dates and show names no longer squeeze How it went / Issues), quiet shows print "—" instead of a sentence saying nothing happened, Billed lists only non-zero parts and says *Labor not settled* where that is why labor is missing, and the Guest column shows comments (and negatives) without the "tech" count. The guest survey KPI now counts shows with comments. Prompt change: `PROMPT_VERSION` 8, so the next run of a week regenerates its AI text instead of reusing the older wording. No schema change. **Redeploy: main app only.**
- `3.85.0` — **Weekly summary e-mail can wait for guest comments.** Settings → AI → Weekly post-show summary e-mail has a new **Wait for guest comments** option. With it on, the e-mail is not built at the chosen day and hour; it waits until that week's guest survey export has been imported (an import made after the week ended — the weekly pull covers the last 9 days) and no AI guest review is still queued or running, then goes out within 15 minutes, so the summary includes the week's guest feedback. **Send anyway after** (12–120 hours, default 36: a Monday 07:00 send goes by Tuesday 19:00 at the latest) caps the hold; a week sent at the deadline without an import says so in the send log ("Sent without that week's guest comments"). While it waits, the log line under the settings reads *waiting* with the deadline. No effect while Guest Comments is switched off, and off by default, so nothing changes until you tick it. How: the week's `ai_weekly_email_log` row is now created `waiting` and claimed by a conditional UPDATE (still exactly one claimer); new app_settings `weekly_summary_email_wait_guest` / `weekly_summary_email_wait_hours`; a successful send keeps the claim's note. No schema change. **Redeploy: main app only.**
- `3.84.0` — **Weekly summary PDF: every guest comment in full under its show.** The AI summary at the top is unchanged; in the Shows table, a show with guest survey comments now gets a full-width **Guest comments** line under its row (below the PM notes line, same layout), one comment per line, labelled with the performance date and area (e.g. "Dec 12 · Lighting") and flagged *negative* where it was. Comments are the technical ones the report already counts (same reader, `comments_for_shows`); contacts and money are masked like the PM notes, no respondent name is ever read, each comment is capped at 1,500 characters and a show prints at most 40 (the rest are counted with a pointer to Reports → Guest Comments). The text is stored in the run's facts (`guest_notes`), never sent to the model, so the model's output is reused: generating the week again picks up the new section at once without waiting on the AI. Runs made before 3.84.0 print as before. Redeploy: **main app** only.
- `3.83.0` — **Partial invoices: bill a long run by date range.** A month-long show can now be invoiced in pieces. The Export tab has a **Partial Invoice PDF** card: pick From / To and the document (Partial Invoice = actual labor + gear, or the Pre-Show / Asset / Labor Estimate). The Combined Invoice page has the same option ("Partial invoice — bill only a date range"), applied to every picked show. Every invoice / estimate PDF route takes `?from=YYYY-MM-DD&to=YYYY-MM-DD[&undated=0|1]`. **Labor** bills by work date. Overtime is still worked out over the whole run (the 40 h Monday–Sunday week does not restart at an invoice boundary), and per-crew extras count only the crew billed in the range. The range lives in the two billing engines (`period` on `_calc_post_show_labor_cost` / `_calc_labor_cost_for_show`), not in a template. **Gear** is prorated by day: line total × rental days inside the range ÷ rental days, with cumulative rounding, so the pieces add up to the cent. A line without rental dates uses the show's production window; a consumable (flat charge) bills whole on the invoice that holds its date. Each line notes what was billed ("billed 11/10 – 11/16 (7 of 30 days)"). **External rentals and undated charges** (their paperwork too) go on one invoice only: by default the one whose range starts on or before the show's first day, or by the checkbox / select. Back-to-back partial invoices covering the run add up exactly to the full Final Invoice (checked on PostgreSQL with 60 random splits of a 30-day run with overtime, prorated gear, a consumable, an external rental and per-crew extras). Labor still needs **Settle Now** before it bills; you can settle early and Re-sync as the run goes on. Full (non-partial) invoices are unchanged (same text, checked against 3.82.0). Partial PDFs are titled "Partial Invoice", show the range in the header, and the file name carries the dates. Syslog `PARTIAL_INVOICE_EXPORT` / `PARTIAL_COMBINED_INVOICE_EXPORT`. Redeploy: **main app** only.
- `3.82.0` — **Shows by Venue: a real one-venue dashboard, with Readiness.** With one venue picked (or only one in range), the widget is no longer a single long column. It is a dashboard. **Summary tiles:** shows, in house now, arriving in the next 7 days, performances, days booked (%), no PM assigned, crew scheduled (shifts with a tech / requested) and average readiness. **Occupancy timeline:** one bar per show across the range (load-in → load-out, performance days marked, today and weekends shaded); hover shows the dates. **Show table:** dates, PM (+ covering PMs), crew x/y with a meter, gear (Approved / Pending, line count), schedule (issued vN / Not issued), notes and comment counts, and readiness. Click a row for its advance notes, latest comments, the readiness breakdown + top issues, and links to Advance / Schedule / Labor / Comments. **Side panels:** next 7 days day by day (load-in / show / load-out / in house / dark), PM workload, and recent comments across the venue. "All venues" keeps the per-venue cards. **Readiness** (the admin-only beta from Settings → Readiness, `_show_readiness_many`, read-only) is shown, marked BETA, ONLY to signed-in admins. Read-only accounts, document viewers and public-link visitors get the same dashboard without it. Visitors and viewers still get only show names and dates (no PM, notes, crew, gear or comments). Everything is built with textContent. Phones: two tiles per row; the timeline and table scroll sideways inside their cards. Redeploy: **main app** only.
- `3.81.2` — **Date-only schedule day: follow-ups from review.** (1) A show with an *undated* performance plus a typed show date no longer gets an extra synthetic day: only a show with no performance at all falls back to its show date (`_date_only_day`). Its PDF is byte-identical to 3.81.0 again. (2) That day now **floats**: the editor saves rows added there with no day (`data-floating`, as the old no-days pane did), so they follow the show date, and later the first real day, when either moves. They don't go OFF-DATE and stop printing. Rows already saved with a date are left as they are. When the day stops or starts floating while the tab is open (a load date or performance added), the rows' baseline follows, so nothing is re-saved. Redeploy: **main app** only.
- `3.81.1` — **Schedule PDF no longer drops rows on date-only shows.** A show can have a SHOW DATE and nothing else: no performance and no load-in / load-out. That happens when the date is typed on the Advance tab or applied by AI Extract, after the last performance is deleted, or on legacy / merged shows. Such a show had no schedule day. The Schedule tab listed rows dated on the show date as ⚠ OFF-DATE ("these rows don't print"). The schedule PDF and the Post-Show Notes PDF printed only the undated legacy rows, so every row dated on the show date silently vanished, and Issue kept returning the same version. Now, when a show has no load dates and no dated performance, its show date is its one schedule day: DAY 1 in the editor, on both PDFs and on the Home timeline. The rule lives in one helper, `_schedule_day_dates` (also behind `_show_span_dates`). The live-sync digest now includes the show date, so an open Schedule tab picks up a SHOW DATE change. Only affected shows render differently: every other show's schedule / post-show HTML is byte-identical (checked on PostgreSQL), so nothing else cuts a new version. Off-date rows on shows with real days still don't print, as before. Redeploy: **main app** only.
- `3.81.0` — **Production schedule: View draft, Issue, and automatic issue two weeks + one day out.** Opening the schedule PDF used to build it, and any edit since the last build cut a new version, so early in the process the V# climbed with every look. Read-only accounts and document viewers opening it bumped it too. Now: **View draft** (Export tab, and Schedule tab → Tools) shows the schedule as it stands now, marked DRAFT on every page, with no version number and nothing recorded. Read-only accounts can use it too. **Issue** (Export tab, Tools → Issue PDF…) makes the next version, or keeps the latest one when nothing changed. Read-only accounts can't issue. **Download vN** opens the latest *issued* version. It is what read-only accounts, document viewers (`/viewer`, which now shows "v3, issued Dec 8" or "Not issued yet") and the public page get. Downloading never builds or versions anything. The schedule is also **issued automatically** once per show, 15 days (two weeks + one day) before its first show date (show date / first performance, else load-in). It is issued again if that date moves, and the number of days is set in Settings → Shows (0 = off). The job is hourly, leader-gated, skips archived / cancelled / test / tentative shows, and skips the run while PostgreSQL is down. A schedule PDF e-mail still issues the current schedule. An issued PDF is byte-identical to before (the export content hash is unchanged), so no show jumps a version on upgrade. The version bump is now one atomic UPDATE. New column `shows.schedule_auto_issued_for`, auto-migrated. Syslog: `SCHEDULE_DRAFT_VIEW`, `SCHEDULE_ISSUE`, `SCHEDULE_AUTO_ISSUE` / `_FAILED` / `_SKIPPED`. Redeploy: **main app** only.
- `3.80.0` — **Dashboards: new "Shows by Venue" widget.** Add it from a dashboard's **+ Add Widget** (or as a new dashboard's layout). It lists the next two months of shows (date range adjustable; any show whose load-in, performances or load-out fall in the range), one card per venue, with a **Venue** filter (remembered for the dashboard's owner). Each show shows its load-in / performance / load-out dates, how soon it is ("In 12 days", "In house now"), its **PM** (phone / e-mail on hover; covering PMs for single days listed too), the advance form's **notes fields** that have been filled in, and its **latest three comments**, with links to the **Advance form** and the show's **Comments** tab. Only active shows count: archived, cancelled, test and tentative (draft) shows are left out. The PM, notes and comments are internal: a **public** dashboard link (`/d/<slug>`) and document viewers see only show names, dates and venues, like the Shows Calendar widget. Read-only accounts see the full widget, and every public dashboard in their Dashboards list (this was already the case, and is now checked against a real database). The Dashboards list now names its widgets ("Shows by Venue, Shows Calendar") instead of internal type keys, and the page is titled **Dashboards**. New endpoint `GET /api/dashboard/venue-overview` (read-only; signed in, or the slug of a public dashboard). Redeploy: **main app** only.
- `3.79.4` — **Weekly Summary: 3 minutes per show, no overall time limit.** The run's time budget now grows with the week: up to 3 minutes per show with notes (before: at most 2½ minutes each inside a fixed 30 minutes for the whole run) plus 5 minutes for the final weekly call, with no overall cap, so a busy week takes longer instead of running out of time. A weekly run queued behind it waits for as long as it keeps going (before: it gave up as "AI busy" after 2 hours). Only a show whose own call fails or runs past its 3 minutes gets the usual fallback line (partial). The AI server exists for this work, so a long run is fine. No schema change. Redeploy: **main app** only.
- `3.79.3` — **Weekly Summary: no limit on the number of shows.** A busy week was refused with "Too many shows" (at most 40), and the weekly e-mail recorded such a week as failed. The cap is gone: every show in the range is summarised. To keep a busy run from running out of time, its budget became 30 minutes or 45 seconds per show with notes, whichever is longer (at most 4 hours; replaced in 3.79.4). When the week's notes are too long for the final weekly call, the shows with the most serious issues are kept and the model is told how many were left out. Before, the text was cut mid-document. The PDF lists every show (the table runs onto further pages). No schema change. Redeploy: **main app** only.
- `3.79.2` — **Fix: a mistyped five- or six-digit year took pages down.** A show date had been saved as the year 62026 (the browser's date box accepts six-digit years and PostgreSQL stores them), and every page that read it, starting with Reports, failed with a 500 ("year 62026 is out of range": Python dates stop at 9999). Now such a stored value reads as an empty date (the page loads and the field can be retyped; syslog `DB_DATE_OUT_OF_RANGE` names the value once per worker), and every save refuses a date whose year has more than four digits with a plain message (syslog `DATE_YEAR_REFUSED`). No schema change. Redeploy: **main app** only.
- `3.79.1` — **Review fixes for 3.79.0 (drafts and shared schedules).** A draft show's schedule could be copied onto an ordinary show through "Shows that copy this schedule", which would have shown the draft's schedule to everyone; now a draft can only be followed by another draft of the same project. Linking a follower took the two show locks in id order while a schedule save takes them primary-first, so the two could deadlock; both now lock the primary first. Merging a show deleted the duplicate's follower links silently; its followers now follow the show it merged into (or are detached when that show itself follows another). Confirm is re-checked after it saves, like every gear booking: when someone else took the same gear at the same moment and nobody overrode it, the show goes back to tentative with a message instead of staying over-booked. A follower's copied schedule is kept in its own version history, so Detach can still go back to any copied state. In a project task, "Close anyway" after a failed save in the embedded editor didn't close the dialog. Adding a follower checks the task's own show is still linked to the project. Settings → Shows: a draft whose owner can no longer sign in shows that owner instead of a blank picker. No schema change. Redeploy: **main app** only.
- `3.79.0` — **Show tasks in Projects, tentative (draft) shows, and one schedule for two shows.** **Show tasks:** a project task now has a **What it is** choice: *Task*, *Production schedule* or *Advance*. A schedule / advance task points at a show, and its dialog shows **that show's own editor** (the Production Schedule or Advance Sheet tab, opened in the dialog with the show page's live merge, autosave, history and PDFs), so any future change to the show workflow is the project's too. On phones it's an **Open the production schedule** button that opens it full screen. The task list and the dialog show a progress line (*Schedule: 2 days, 37 rows, last edited Dec 6 by Dan* / *Advance: 41 of 58 answered*). A task can be pointed at any show linked to the project, or unlinked, and **New show** in a project has a **For task** picker. **Tentative shows:** a show can be created as a **private draft**: a long advance, a production cost estimate, or a show a project isn't sure of yet. Use My Work → **New draft show**, the *Tentative* box on New Show, or in a project *Start a draft show…* / the New show dialog's *Tentative* box. Only its owner, admins and (when made in a project) that project's members can open it; for everyone else it is a 404. It is left out of the Shows board, Home, Archived, the calendar, search / tags, Reports, readiness, the AI weekly summary, Spot, guest-comment matching, Messages' show picker, the PDF e-mails, no-labor alerts, field-change alerts and auto-archive. Its **labor requests and gear may be drafted**, but they don't appear on the Labor Scheduler / Labor Overview, gear books no inventory (asset demand, availability and unit clashes ignore it, and a draft is never refused for a shortage), it can't be asset-approved and it can't request a piano tuning. Drafts are **purple** (a dashed purple edge and a TENTATIVE badge); the show page says so in a banner. **Confirm show** (owner, admin, a project editor, or Settings → Shows) makes it an ordinary show: the gear is checked then (a shortage needs an asset approver's override, as on Approvals), the audit log gets its SHOW_CREATE at that moment (creating the draft logs SHOW_CREATE_TENTATIVE), and gear approval starts. Prism's duplicate check still sees drafts, so an import can't double a show someone is drafting. **Settings → Shows** has a **Tentative shows** list for admins: owner (reassignable), project, labor / gear counts, Confirm and Delete. A deleted owner's or project's drafts stay for an admin to reassign. **One schedule, two shows:** on a schedule task, **Shows that copy this schedule** → pick another show linked to the project (gap in days, default = the gap between their first dates). That show's production schedule becomes a shifted, **read-only copy** that is rewritten every time the first schedule is saved (or restored from history); its old schedule stays in its version history. Its show page says so and has **Detach** (the copy becomes its own). No chains: a show that follows can't be followed, and a draft's schedule can only be copied onto another draft of the same project (never onto a show everyone can see). Merging a show moves its followers to the show it merged into. If two people confirm / book the same gear at the same moment, the confirm is re-checked after it saves and, when the gear came up short, the show goes back to tentative with a message. **Show costs:** a project show's costs were already on the project's Budget tab (from the app's own billing); a draft show is listed there like any linked show. Schema: `shows.is_tentative`, `tentative_owner_id`, `tentative_project_id`, `schedule_follows_show_id`, `schedule_follow_offset`, `pm_tasks.kind` (+ two partial indexes), applied automatically on startup. Redeploy: **main app** only.
- `3.78.0` — **Projects: deliverable tasks with file versions + compare, multi-day markers by drag, admins can change a project's owner.** **Deliverable tasks:** a task can be marked **Needs a file** (task dialog → Deliverable). Its new **Files** panel lists the files uploaded to the task. Drafts can go up any time to show progress, and the **people assigned to the task (viewers too)** may upload a file or a new version to that task, so the person doing the work can hand it in. A task that needs a file can't be set to Done until a file is on it (server-checked, 409 with a plain message), and the task list shows a 📎 count. Files keep every version as before. The file drawer and the task panel now have **Compare versions**: a paragraph-by-paragraph diff of the text in any two versions, with changed words highlighted. It works for Word, PDF, text and e-mail files. Formatting, images and layout changes are not shown (the dialog says so). A task's file can't be budget-only. Files on a task carry a "Task: …" badge on the Files tab, and an editor can move a file to another task. Schema: `pm_tasks.requires_file`, `pm_files.task_id` (+ index), applied automatically on startup. **Markers:** multi-day markers already existed (the marker dialog's *Until* field). The Timeline's Markers row now also lets you **drag across dates** (mouse / pen) to create one for an out-of-office or work-from-home week, and the dialog labels the field *Until (multi-day)*. **Owner change:** Settings → Projects → each project has **Change owner**. An admin can hand the project to anyone with Projects access (added as owner if they weren't on it). The old owner stays as an editor. This works when the old owner was removed, locked out or left, and also on archived projects. It's refused for read-only admins. The project's own history names the admin; syslog `PM_OWNER_ADMIN_SET` (ids only); no audit row. Redeploy: **main app** only.
- `3.77.0` — **Backup retention in `.env` (for small test boxes).** Each server keeps its own local `pg_dump` backups (24 hourly + 30 daily), which fills a test server's disk fast. Two new per-server `.env` keys set how many to keep: `BACKUP_HOURLY_KEEP` (default 24) and `BACKUP_DAILY_KEEP` (default 30); `0` turns that schedule off. Lowering a count prunes the extra files at that schedule's next run; turning a schedule off makes no new backups but deletes nothing (remove `backups/hourly/` by hand to free the space). Settings → Backups' "Back up now" still works with hourly off. An unreadable value keeps the default and logs `CONFIG_INVALID` once. Nothing changes on a server that doesn't set them. Redeploy: **main app** only (then set the keys in that server's `.env` and restart).
- `3.76.0` — **Projects: budget limits, line worksheets, and Teams details on meetings.** **Budget limits:** the Budget tab now opens with a **Budget summary**. Set an **overall project budget** at any time (also after you've already added lines), and a **budget per category** — a category can be budgeted before it has any lines (e.g. "Consumables"). The summary shows the overall budget, how much is given to categories and how much is left unallocated, the estimate, the forecast (the larger of committed and paid, per line, as before) and what remains (budget minus forecast, red when negative); each category row shows its budget, estimate, forecast, actual, what remains and a bar, and says **Over budget** when the forecast passes it (or, before anything is committed or paid, when the estimate does). Renaming a category renames it on its lines; removing one removes only its budget. Every limit change is kept in a **History** (who, when, old → new, optional note); the project's activity feed only says that a budget was set, never the amount, and people who can't see the budget see none of it. A budget is a limit, never a charge: the invoice / quote is unchanged. **Line worksheets ("show the work"):** every budget line can have a **Worksheet** — rows of Item × Qty × Units (hours, days, each…) × Rate = Amount, with a note per row (e.g. Stagehand · 4 × 10 hours × $38.50 = $1,540.00). Pick a labor position to fill in the item; its estimate billing rate fills in only for people allowed to see labor costs. Tick **Use worksheet total as this line's estimate** and the estimate follows the worksheet (each change is in the line's history, and the estimate can't be typed over until you untick it). Two people saving the same worksheet can't overwrite each other: the second one is asked to load the other's version or keep theirs. Worksheets print under their line on the summary PDF's budget pages. **Teams on meetings:** a meeting has a **Teams / online meeting** box — paste the Teams block from the Outlook invite — next to **Room / location**. The meeting then shows a **Join Teams meeting** button (Outlook's Safe Links are unwrapped; only real Microsoft Teams addresses become a button), the Meeting ID and Passcode with Copy buttons, and the dial-in numbers as tap-to-call links. Upcoming meetings with a Teams link get a **Join** link in the Meetings list, the Overview card and My Work. The pasted text (it contains the passcode) is kept out of search, the activity feed, notifications, the summary PDF and AI. Redeploy: **main app** only (schema changes apply on startup).
- `3.75.0` — **Projects: Meetings, and admins can open any project.** **Meetings** get their own tab in a project: date, start/end time, location, an optional linked show, attendees (members and contacts), and a status (scheduled / held / cancelled). **Recurring meetings:** weekly, every 2 weeks or monthly on the Nth weekday, until a date or for N times (up to 104). Editing one occurrence asks "this meeting" or "this and following"; held, cancelled and already-noted occurrences are never changed by a series edit. **Meeting notes** use the project's notes editor, and **every member, viewers included, may type in them** (not read-only accounts, not archived projects). **Make task:** select a line in the notes (or put the cursor on it) and press Make task; the task dialog opens prefilled, the new task remembers the meeting it came from ("From meeting …"), the line is marked ✓ Task, and the meeting lists its **action items**, plus open items from earlier meetings in the same series. **Call a meeting from task groups:** pick one or two groups and which tasks to talk about (due in the next N days, overdue, blocked, dependency conflict, unassigned, all open); the agenda is built from those tasks and the people assigned to them are invited. On the agenda you can change a task's status or due date during the meeting; marking the meeting **held** records how each task stood, so later you can see "was → now". Meetings show on the **Timeline** (their own row), the **Overview** ("Next meetings") and in **My Work** (meetings you attend in the next 14 days). Deleting a meeting never loses its notes: they become an ordinary note. No calendar invites are sent. **AI action items (optional):** with Settings → AI on, "Suggest action items" asks the AI for a list from the meeting notes; each suggestion is accepted (through the normal Make-task dialog) or dismissed by a person, nothing is created by itself, and the notes are not kept in the AI history. **Admins and projects:** projects are no longer hidden from administrators. Settings → Projects lists every project with an **Open** link, and an admin can work in any project (like an editor, but cannot change its members or settings) to help someone out; inside, a banner says they are viewing it as an administrator. A read-only admin can look but not change anything. Admins still don't get project notifications, and only projects they belong to appear in their own project list and My Work. Redeploy: **main app** only (schema changes apply on startup).
- `3.74.3` — **Weekly report: the PM's own notes, under each show.** "How it went" stays the AI's one-line summary, and under each show's row the PDF now prints what the PM actually wrote on the Post-Show tab (Show Notes, House Notes, Equipment / Maintenance Issues, Miscellaneous — each up to 600 characters, e-mail addresses / phone numbers / dollar amounts masked as elsewhere in this report), marked **PM notes**. A show's row and its notes stay together across a page break. Also: the AI sometimes ended an item with "(guest)" or "(PM)" although the pill already says it; that tail is dropped (stored summaries too). Summaries made before this release have no copy of the notes — run the week again to get them. Redeploy: **main app** only.
- `3.74.2` — **Weekly report header tidied.** The row of loose figure tiles at the top of the weekly PDF is now a set of labelled groups: **This week** (shows, performances, shows with notes), **Issues** (high / medium / low, with their colour dots), **Guest survey** (comments, technical, negative — only when there are any), **Labor** (shows settled, plus settled labor $ and hours on a with-labor run) and **Billing** (in-house gear, external rentals and the billed total — only when the viewer may see them). The **Loudest show** tile is gone; sound levels are shown per show in the Sound column. Redeploy: **main app** only.
- `3.74.1` — **Review fixes for 3.74.0.** **No false "stopped early":** a guest review whose batch got one unusable answer was flagged as stopped early (bell notice, and the page asking you to press Review again) even when the retry then read every comment; it is now flagged only when it really leaves comments unread. **Week-level PM / Guest labels checked on both sides:** an item about a show whose notes held only guest comments could still print as PM (or PM + Guest) in the week's highlights, issues, patterns and recommendations; it now prints as Guest, the same rule the per-show items already had. **Loudest show per unit:** the tile no longer compares a dBA reading with a dBC one; when shows were measured in different units there is one Loudest show tile per unit. Note: **Undo AI** is not permanent. Since 3.74.0 the automatic review re-reads undone comments within about 30 minutes (the next import already did this before). Redeploy: **main app** only.
- `3.74.0` — **The AI reads every guest comment, and the weekly report separates PM notes from guest comments and puts sound levels up front.** **Every guest comment gets read by the AI.** A review used to leave comments unread in three ways, and once a run finished nothing came back for them, so they stayed on the keyword filter's word (in the kept / discarded CSV: "AI said: Not read"). (1) When the model's answer left a comment or two out of a batch, those comments were never asked about again in that run. They are now asked again in a later batch, on their own once they have been missed twice, up to four times; only a comment the model still won't answer is left for the next run. (2) A batch whose answer was unusable at the smallest size was skipped; its comments are now asked again too, and a run stops only after four unusable answers in a row (it was two). (3) **A review now starts by itself** when comments are still waiting: unread ones, ones left over by an earlier run, ones imported while the AI was off or down, or ones that arrived while a run was already past its reading step. Each server checks every 10 minutes; a review is queued only when AI and Guest Comments are on, some server can run it, none is already queued or running and the last one started more than 30 minutes ago (6 hours after an automatic run that read nothing, so a comment the model can't answer doesn't keep the AI busy). It sends no bell notification, and a TEST_MODE server never starts one. The guest classifier has its own prompt version now (`GUEST_PROMPT_VERSION`, still 6), so a change to the weekly prompts no longer sends every stored comment back through the AI. **Weekly report: PM vs Guest.** The AI now marks every highlight and issue (per show and for the week), every pattern and every recommendation with where it came from: **PM** (the production team's post-show notes and staff comments), **Guest** (the audience survey) or **PM + Guest**. The PDF prints a pill on each one, with a legend under the tiles, and the weekly e-mail prefixes its items the same way. The labels are checked against what the model was actually given: a show with no guest comments can't produce a Guest item, and one with only guest comments can't produce a PM one. **Sound levels stand out.** The shows table has its own **Sound** column (a dark badge with the highest Leq, its unit, e.g. dBA, and the loudest reading — "max" — under it), there is a **Loudest show** tile, and the e-mail has a Sound levels list. Runs made before this release print without pills, unit or max; nothing else changes on them. The weekly prompt version moved (6 → 7), so the next weekly run makes fresh summaries instead of reusing older ones. Redeploy: **main app** only.
- `3.73.0` — **Guest Comments: a CSV of what the AI kept and what it discarded, and Delete all matching made exact.** **Kept / discarded CSV** (Guest Comments → AI changes): **Last AI run**, **Everything the AI read** and **Discarded only**, plus **Export CSV** on All comments for whatever its filters list. One row per comment: Result (Kept / Discarded), who decided (AI or keyword filter), what the keyword filter said, what the AI said, whether the AI changed it, areas, the AI's one-line reason, model and when it read it, date, survey venue / show, the show it is on and how it got there, question, sentiment, hidden, import file and the comment. Since 3.71.0 a discarded comment is deleted, so to list it **a discard now keeps a copy** of the comment and its verdicts in `guest_comment_discards` (new columns; the key still keeps it out of later imports, and it is never shown on a show, in a report or to the AI). Discards from before this release have only the key and can't be listed. **Start over** clears the copies with everything else. "Last AI run" = the newest guest review that recorded a verdict, from the job's creation (a retried run keeps its first attempt's comments). Downloads are fetched, so a refusal (nothing reviewed yet, over 50,000 rows) shows as a message, not a broken file. Excel-safe (UTF-8 BOM, formula-looking cells prefixed with '). Admin only; audit / syslog carry counts and filter names, never comment text. **Also (re-applied on top of 3.72.0):** Delete all matching deletes only the exact set the list showed (a signature of the listed comments, checked again before deleting; the button is off while the list reloads), a search with a NUL character is a 400, the show page's Manage filter survives a failed summary load, a part-failed selection delete reports what went and refreshes, and an emptied last page steps back. Redeploy: **main app** only (the new columns are added on restart).
- `3.72.0` — **Guest Comments page reworked, and two fixes.** The settings page was eleven stacked panels with long explanations. It is now: a row of **summary tiles** (technical comments, filed under a show, need a show, waiting for the AI — shown only when some are — and the dates covered; click a tile to jump to its tab), a short numbered **How this works** that opens on demand, and five **tabs**: **Import** (drop the file, 1 · Check file, 2 · Import, with the AI review card and its *Review with AI* button underneath), **Needs a show** (the comments to assign, with *Match again*; hidden comments fold away at the bottom), **AI changes** (what the AI changed, with Undo), **All comments** (search and filters — the rarely used Hidden / Import filters sit under *More filters* — the table, deleting, and a folded *Comments per show* summary) and **Setup** (venue names, import history, start over). Tabs show counts, and the page remembers the last tab in this browser; the show page's Manage link opens *All comments*. Every row is technical now, so the TECH tags are gone. Checked in desktop and mobile view. **Fix: All comments (Browse & delete) did not load in 3.71.0** — removing the Technical filter left one reference to it, which stopped the page script, so search, filters, paging and delete did nothing. **Fix: a hidden technical comment could be deleted.** After *Review again* or *Undo AI*, a hidden comment the AI had called technical lost its verdict. The AI never re-read hidden comments, so the next sweep deleted it as unread. The AI now reads hidden comments like the rest (they stay hidden), and nothing is deleted just for being hidden. Redeploy: **main app** only.
- `3.71.0` — **Guest Comments: non-technical comments are discarded, not kept.** 3.70.0 only stopped non-technical comments being filed under a show; they still sat in Browse & delete, the counts, Reports' "All comments" and the AI weekly summary. Now only technical comments are kept. **Once the AI has read a comment and judges it not technical, it is deleted** — whoever filed it, hand-assigned and hidden ones too — straight after each batch of the review. Only the survey's answer id and question key are remembered (new table `guest_comment_discards`, never the text), so next week's overlapping export skips it instead of bringing it back to be read again. **Before the AI has read it**, a comment the keyword filter calls non-technical is stored but out of sight everywhere (it is the AI that rescues the technical comments the keywords miss); the page's summary line says how many are "waiting for the AI". **With AI switched off** (Settings → AI, or this module), the keyword verdict is final: the import discards those comments instead of storing them, and **⟳ Match again** discards any still waiting. Every list and count — Browse & delete (its Technical filter is gone), By show, hidden list, totals, the show page, Reports → Guest Comments (the "All comments" choice is gone; old links get technical) and the AI weekly summary — is technical only. The import result shows a "Not technical (discarded)" count. **Start over** also forgets the discarded ids, so a re-import is read afresh. Deleting is permanent: *Undo all AI* now only restores the keyword answer for comments that are still there. **To clear what is stored today: press Review with AI** (it reads the unread comments and discards the non-technical ones) **or ⟳ Match again** (discards every comment the AI has already judged non-technical). Redeploy: **main app** only (the new table is created on restart).
- `3.70.0` — **Guest Comments: only technical comments are filed under a show, and the AI review stops stopping.** **Technical only:** the importer, **Match again** and the AI's matching pass placed EVERY survey comment on its show — "our server was kind", "great drinks" — though only technical comments matter there (the Post Show tab only ever showed those). Now only a comment that is technical (the keyword filter's verdict, or the AI's when it has read it) is placed on a show; the rest are still stored (the AI may still promote one, and the next week's overlap needs the row) but sit on no show. When a verdict changes, the AI review — and Undo AI — re-file: a comment the AI calls non-technical comes off its show, one it promotes is matched. A show a person assigned by hand is never touched. The Comments-without-a-show list and its count now list technical comments only. **To clean up what is already filed, press ⟳ Match again once** on Settings → Guest Comments (it takes non-technical comments the importer or AI placed back off their shows and says how many). **The review kept stopping ("No answer: too large"):** gemma4 is a thinking model, and Ollama counts its hidden reasoning against the answer cap — so a 12-comment answer hit the cap before writing a word, each call ran long, two failures in a row ended the run, and the budget ran out. Every model call now sends `think: false` (all prompts ask for plain JSON; Ollama ignores it on models that don't think). The AI node passes the flag through (node version 3; an older node drops it, so update the node too). A guest-review batch whose answer is unusable is now retried in smaller pieces (25 → 12 → 6 → 5) before it is skipped, and the page no longer says "with nothing left to change" about a run that read nothing. Redeploy: **main app AND AI node**.
- `3.69.0` — **Guest Comments: see everything that was filed under a show, and delete it.** Deleting an import (the CSV) removed most of its comments but deliberately kept the ones a person had put on a show by hand or hidden — and once the import row was gone nothing could reach those leftovers again, so a clean slate for testing the AI was impossible. **Settings → Guest Comments → Browse & delete** lists every stored comment with filters: show, **how it got there** (matched automatically / placed by the AI / set by hand / not on a show), technical, hidden, which import (including **Left over** — comments whose import was deleted), dates and a text search. Delete one, the ones you tick, or **all that match** (the server deletes only if the filters still match exactly the number you were shown, so an import landing meanwhile can't widen it). **By show** lists every show with comments and how they got there (automatic / AI / by hand / technical / hidden), with View. **Start over** (type DELETE) removes every guest comment and the import history; the venue names you mapped are kept. Deleting an import now also asks whether to take the hand-set and hidden ones with it. Admins get a **Manage** link on a show's Guest Comments section (Post Show tab) that opens the list filtered to that show. Deleting is permanent (Hide still exists for keeping a comment out of reports); an automatically matched comment comes back if the same week is imported again. Audit / syslog carry counts and filter NAMES only — never comment text or search words. Read-only accounts can browse but not delete. Redeploy: **main app** only.
- `3.68.1` — **Review fixes for 3.67.0 / 3.68.0 (Projects).** **Due-soon / overdue alerts are per person:** the alert used to be claimed once per task, so someone put on a task after its alert went out (now easy — a whole team in one click) never got it; the claim is now per recipient (`pm_task_alerts.ref` = `<date>:<user id>`; a claim from before this release still covers its task, so nobody is alerted twice). **Deleting a user** took the project locks after clearing their notifications, the reverse of every other project write, so it could deadlock with a task save that was notifying them; the locks come first now. **Teams:** after the owner removed someone, editing a team they were in kept them in the save and it was refused until the page was reloaded; removed people are no longer carried, and removing a member now returns the teams. **Timeline:** view-only members can hover an accepted overlap's green arrow for its reason (only editors could). **Crew:** a hand-made request with a non-text technician name was a 500 instead of a 400. Redeploy: **main app** only.
- `3.68.0` — **Projects: requesting crew works like the rest of the app's labor screens.** The request dialog asked for one technician at a time and the technician was a free-text box. **Several at once:** "How many technicians" (1–50) makes that many lines in one go, and an optional **Through** date repeats the request on every day up to it (31 days at most, 100 lines per request); the dialog says what it will make ("3 technicians on each of 3 days = 9 crew lines — 2 by name, 1 open for the scheduler to fill"). **Ask for people by name from a list:** pick technicians from the same list the show page and Overhead & Project Crew use — those fully qualified for the chosen position first, then everyone else; archived technicians are offered only where a line already names them. Each named technician gets their own line and the count rises to cover them. Editing a line picks its requested technician from the list too (a name typed before this release stays as it was). The list carries names and qualifications only, never rates. **From a preset:** the labor day presets from Settings → Job Positions (the ones the show page's Labor tab applies) can be requested on a date, with a task, from the Crew tab or a task. **Copy to…** on a Crew day copies all of that day's lines to another day as new requests (same positions, times, tasks, requested names and notes — never the scheduled technician). **Second lunch:** the request has In → Lunch 1 → Lunch 2 → Out like every other labor grid (presets carry a second lunch, which was dropped before), and a Crew day with any second lunch lays its times out in seven aligned slots (short L1 / L2 labels) — it used to wrap into the status. **From the task:** the task dialog's Crew section has **+ Request crew** (filled with the task and its dates: first day = start, through = due) and **From a preset…**, and each open line has **Edit**; before, it was a read-only list with a link to the Crew tab. Also: Teams stay per project (as built in 3.67.0). Redeploy: **main app** only.
- `3.67.0` — **Projects: several people per task, teams, accepted overlaps, group colours you can pick, and a chat-only Discussion.** **Several people on a task:** "Assigned to" is now a list — chips for the people on it and one menu that adds a person or a whole team. They are stored in a new `pm_task_assignees` table (the old single `pm_tasks.assignee_id` is kept as the first of them for older readers, and each task's existing assignee was copied over once on upgrade). Every assignee gets the "Assigned to you" notice, the due / overdue alerts (the owner only when none of them can receive it), conflict and shift notices, sees the task under Mine and on My Work, and may tick its status like the single assignee could. **Teams:** a named set of a project's members (Tasks → Tools → Teams…, Settings → People → Teams…, or "Make a team…" in the assign menu; editors manage them). Picking a team adds its members to the task — a shortcut, so editing a team later never changes tasks it was already used on; someone removed from the project leaves its teams. **Accepting an overlap:** a training that depends on a three-day install but runs on its last day was a red conflict with no way to say it was intended. A conflict can now be **accepted with a reason** ("It's fine — accept the overlap…" in the task, or "Or keep the dates" in the shift review): you say how many days of overlap are fine and why. It then stops counting as a conflict, the task shows a green note with who accepted it and the reason, its dependency chip carries a ≈ mark, and the Timeline draws that arrow dashed green with the reason in its tooltip. If the dates later make the overlap bigger than what was accepted it is a conflict again, and "Review shift" only moves tasks as far as the accepted overlap requires. Stored per dependency on `pm_task_deps` (`overlap_days`, `overlap_note`, who and when); taking it back is one click. **Group colours:** the per-group colour override existed on the server since 3.65.0 but had no control. Editors now click the ● on a group heading (Timeline or Tasks list) to pick a colour, an automatic one, or any colour; and the Timeline has a **Bars: status colour / group colour** switch (remembered per browser) that fills each bar with its group's colour — status then reads from the dot beside the name, the ✓ / ⊘ glyphs and the faded done bar, and the legend changes to say so. **Discussion:** opens as comments only, with a **Show activity** toggle (remembered per browser) for the old combined stream; the server leaves activity out of the feed entirely (`?activity=0`) so paging stays right, and the tab badge counts what is shown. New tables `pm_task_assignees`, `pm_teams`, `pm_team_members` (listed in DB Snapshots' hidden module tables). Redeploy: **main app** only (migrations apply on restart).
- `3.66.8` — **Review fixes for 3.66.6 / 3.66.7.** **One window, really:** a single failed probe (or one failed read of the model's maximum, which was remembered for an hour) made that worker fall back to a 32,768 window while the other workers used the real one; calls to the same model then alternated between two sizes and Ollama reloaded it each time — exactly what the fixed window is meant to prevent. A probe that cannot read the model maximum or the node's cap now keeps the last known value for the same model, and a failed read is retried within a minute instead of an hour. **An answer cut off at the length cap** (Ollama's `done_reason: length`) was returned as if complete, so it failed as "unparseable" and spent its retry on the same cap; it is now reported as too long (`too_large`). Redeploy: **main app** only.
- `3.66.7` — **AI calls use the model's whole context window.** 3.66.6 sized the window to each prompt in steps; now one window is used for every call to a target, and by default (**Settings → AI → Context window: Auto**) it is the model's OWN maximum, read from Ollama's `/api/show` (gemma4:26b reports its own figure). It is capped by `NODE_MAX_CTX` in the AI node's `node.env` (default 32,768 — raise it to give the model more; the node status line shows the window in use, the model's maximum and when NODE_MAX_CTX is the limit) and at 32,768 on a server's own Ollama (CPU memory on the app server). A fixed size (8K–256K) can be chosen instead. The window is the same for every call on purpose — Ollama reloads a model whenever the window changes — and **Load now** now warms the model up at that same window (before, a warm-up at Ollama's default size was thrown away by the first real call, which reloaded it). The answer cap from 3.66.6 stays. **AI node:** a new read-only `POST /api/show` that returns ONLY the model's context length (allowed models only), `max_ctx` in its tags answer, and `/api/load` takes `num_ctx`; node version 2. An app server on 3.66.7 still works with an older node (Auto then falls back to 32,768 and warm-up uses Ollama's default). Redeploy: **main app AND AI node** — then, on the node, set `NODE_MAX_CTX` as high as the GPU allows (e.g. `NODE_MAX_CTX=131072`) and restart `321ai-node`.
- `3.66.6` — **Weekly summaries no longer fail with "No answer: too large".** Every model call asked Ollama for a fixed 8192-token context window and set no limit on the answer. Ollama does not refuse a prompt longer than the window — it silently cuts it from the FRONT, which drops the system instructions first; the model then wandered on until the 64 KB answer cap tripped (`too_large`). Weekly per-show prompts grew past the window once guest comments joined them (3.62.0). Now `ollama_client.chat` sizes the window to the prompt in three fixed steps (8192 / 16384 / 32768 — fixed so Ollama reloads the model only when a prompt actually needs more; anything that fitted before still gets 8192) and caps the answer with `num_predict` (a quarter of the byte cap in tokens, ≤ 8192), so a model that loses its place stops within seconds and gets the usual retry instead of streaming for minutes. The AI node already allows windows up to `NODE_MAX_CTX` (32768 by default). The History message for `too_large` now says what it usually means. Redeploy: **main app** only.
- `3.66.5` — **AI jobs say where they were actually processed, and the guest-comments check is tighter.** **Processed on:** Settings → AI → History's Server column (and the job detail) showed the app server that ran the job even when every model call went to the AI node, so it looked as if this server did the work. Each finished job now records `ai_jobs.ran_on` — "AI node <its host name>" when the node answered, this server's name only for its own Ollama, both when a job used both — and History shows it as **Processed on** (the app server stays in the detail and the cell's tooltip). The weekly summary PDF's footer prints it after the model ("model gemma4:26b on AI node …"), and the AI_JOB_DONE syslog line carries `processed_on=`. **Guest comments check (review of 3.66.4):** the word list let performer praise through ("the band / singer / orchestra was amazing", "beautiful voices", "the staff assisted us", "accessible parking") and missed real complaints ("couldn't make out what they said", "mumbling", "earplugs", "pitch black", "under-miked", "resonance", "supertitles"). Stems now name the thing, not the performers; every keyword-engine area also counts as supported, so the AI can never demote a comment the keywords flag; and when none of the model's areas fits the words the verdict is refused (or the keyword areas stand) instead of a guessed area being swapped in. On the 341 hand-checked comments: 33 of 34 technical kept (the one lost is "top notch production" praise), 282 of 307 non-technical refused before the model's opinion counts. The self-test runs its new checks before it prints OK. Redeploy: **main app** only.
- `3.66.4` — **Guest comments: the AI flags only theatrical technical comments.** The AI second opinion (run on the small local model while the node was refusing its model) called "the staff is always friendly", "traffic leaving is horrible", "enjoyed the wine" and "excellent performance by …" technical, and filed a lights-in-our-faces comment under Video. Two changes. **The prompt** is rewritten around the weekly technical report it replaces: technical means how the show sounded or looked to the guest, or a problem the crew could fix (can't hear or understand, too loud, lights in faces, too dark to see or to find a seat, blocked view, video glitches, haze, equipment failure — and praise for the same); staff, ushers, parking, traffic, exits, tickets, food and drink, seats and how good the show or performers were are listed as NOT technical, with worked examples, and "when in doubt, false". **A check the model cannot argue with:** a comment can be technical only if its own words touch hearing, seeing, lights, screens, effects or equipment (`guest_survey.supported_areas` — broad stems, so paraphrase still passes), and each area must be backed by those words; an area the words don't support is replaced by one they do, and a comment with none is not technical whatever the model said. On the 341 hand-checked comments this keeps 32 of the 34 technical ones (the two lost are "great production value" praise) and refuses 260 of the 307 non-technical ones before the model's opinion counts. `PROMPT_VERSION` moves to 6, so the next **Review with AI** re-reads every comment under the new rules (and the weekly summary's cached AI output is not reused). The keyword filter is unchanged. Redeploy: **main app** only.
- `3.66.3` — **An AI node that refuses the model is no longer shown as Ready.** The node only answers for models listed in `NODE_MODELS` in its `/etc/321ai-node/node.env`; a model that is installed there but not listed is turned away (`node_model_not_allowed`). Settings → AI only checked "installed", so it showed the node as Ready while every job quietly ran on this server's own Ollama — found through 3.66.1's "ran on" line on Guest Comments. Each server's probe now also checks the node's allow-list: such a node is not ready (jobs go to this server's model without first being refused), the node status says plainly "the node REFUSES it" with the list it allows and the line to add, and the Servers table shows "not in NODE_MODELS" instead of Ready. The fix itself is on the node: add the model to `NODE_MODELS` and restart `321ai-node`. Redeploy: **main app** only.
- `3.66.2` — **Review fixes for 3.66.1.** A task that is a whole-day Milestone and also had a key date stored (possible when two people edited at once) made its dialog report unsaved changes on open, and any save quietly cleared that key date; the dialog now leaves a stored value alone unless you tick Milestone yourself, and the server clears the key date whenever a task becomes a Milestone, so the two can no longer coexist. The guest-comments "ran on" line could blame the AI node when it was this server's own model that failed and the node that answered; each fallback now records which side failed. My Work no longer prints the same date twice ("Starts" and "On") for an upcoming one-day milestone. Redeploy: **main app** only.
- `3.66.1` — **A task's key date can finally be set, My Work explains its dates, and the guest-comments AI says where it ran.** **Key date:** 3.65.0 added the date inside a task's span (the ◆ drawn on its bar) on the server and the Timeline, but the task dialog never got a field for it — there was no way to set one. The dialog now has **Key date (◆ on the bar)** beside Start and Due, limited to the task's own dates, with a warning while it sits outside them; the old Milestone box is reworded ("The whole task is one day") so the two are not confused, and a whole-day milestone clears any key date. The Tasks list shows the key date next to the task, and the activity line, error message and Timeline tooltip now say "key date". **My Work:** the task list had a bare date with no label. It now has a short legend (status colours, Due, Overdue, Starts, ◆ milestone vs ◆ key date), each date is labelled (Due / On / Overdue) with how far away it is ("in 6 weeks", "3 days overdue"), a task that hasn't started says when it starts, and its group and key date are shown. **Guest comments AI:** the review uses the same routing as every AI job — the AI node first, this server's own model only when the node is busy or unreachable — but nothing said which one ran. A finished review now records where each model call went and, when one left the node, the reason code; the Guest Comments page shows it ("Ran on the AI node (12 calls)" / "Ran on this server's own model … because the AI node was busy"), and the AI_GUEST_REVIEW syslog line carries node_calls / local_calls. The page's description no longer says "a local model". Redeploy: **main app** only.
- `3.66.0` — **Projects can request crew, and the request and the schedule now see each other.** A project's new **Crew** tab asks for labor (day, position, In → Lunch 1 → Lunch 2 → Out, optional task); the lines land in the project's own bucket under **Overhead & Project Crew**, where the scheduler staffs them as usual. Both ways: every scheduling surface (Overhead & Project Crew, Labor Scheduler, Labor Overview, the Home timeline) tags the work with the project's name — a link for project members, plain text for everyone else — and the Crew tab shows which lines are scheduled and who is on them. Project members can change or withdraw only lines nobody has scheduled yet. Crew hours and cost feed the project's Budget tab; cost is shown only to members who can see the budget AND have labor-report rights. Deleting a project keeps its scheduled shifts (payroll history) and just unlinks them. Locking: a project write and a scheduler write on the same bucket queue behind each other instead of deadlocking (tested with both held at once). Also: the Projects module's existence is no longer concealed — it is rolling out — while access, per-project privacy and budget visibility are unchanged. Redeploy: **main app** only.
- `3.65.1` — **Upgrading past 3.63.2 no longer prints "PostgreSQL init failed" on the first start.** 3.63.2 added an index on the new `pm_comments.file_id` column inside `PG_SCHEMA`, but `PG_SCHEMA` runs before the column migrations, so on an existing database the index met a column that did not exist yet. Nothing broke — the app still started, the column was still added, and a later worker usually created the index during the same restart — but the first start after deploying printed a failure line that reads like a failed deploy. Indexes on a migrated column now live in the migration list right after their `ADD COLUMN`, the way `idx_show_assets_item` and others already did. Verified on a database upgrading from 3.63.1, one upgrading from 3.65.0, and a fresh install: no failure lines, every column and index present, and a second start is a no-op. Also adds two unused columns for the next release's project crew (`overhead_projects.pm_project_id`, `overhead_labor_groups.pm_task_id`). Redeploy: **main app** only.
- `3.65.0` — **The project Timeline reads in date order, a task can carry a key date inside its span, task groups have colours, and a file carries its own discussion.** **Timeline order:** the chart opened in the project's manual order, so a February group could sit above a November one and the bars read as noise. It now opens soonest-first with a sort control beside the zoom buttons (the Tasks tab's own comparators, shared rather than copied), and the ordering applies to the **groups as well as the rows inside them** — a list reads top-down but a chart reads diagonally, and sorting only within a group left the chart looking unsorted. The choice is remembered per project; "my order" still means exactly the project's order. **Milestone date:** `pm_tasks.milestone_date` marks a key moment INSIDE a task's range and draws the existing diamond on the bar at that date — distinct from `is_milestone`, which means the whole task is the date and has no span to mark. A date typed outside the range is refused; moving a task carries its milestone along, and a resize that would orphan it clamps it rather than dropping it. **Group colours:** every task group gets a stable colour from a fixed palette the moment you name it, with no setup, and an override can be stored per group. The colour is an accent — status still decides the bar, because the legend maps status to colour. **Files:** a file row shows its comment count and the file drawer carries the thread, which is the entry point 3.64.0's server work was waiting for; purging a file deletes its comments and their mention notifications, archiving leaves them readable. **Also fixed:** the new Discussion feed is newest-first, but its composer had stayed at the bottom of the list — on a busy project you scrolled past everything to say anything. It is above the feed now. Redeploy: **main app** only.
- `3.64.0` — **A project's Discussion is now everything that happened in the project, in one stream.** It used to show only posts made at project level; a comment left on a task lived on that task and nowhere else. Discussion is now the project-wide feed: every comment from anywhere in the project interleaved with the project's own activity, newest first, each row saying what it is about and opening it. Comments can now hang off a **file** as well as a task or the project (`?file_id=`), which is the other half of the same request — the Files tab's own entry point follows in the next release. The feed merges two tables with independent id sequences, so paging uses a per-item composite cursor rather than a plain `before=<id>`; walked from all 14 positions over ten rows sharing one timestamp, it skips and repeats nothing. **A pre-existing leak is closed on the way past:** a project activity row pointing at a `budget_only` file named that file in its text to members below the project's budget visibility, who are not supposed to know it exists. Every read of a file-scoped comment or activity row — the feed, a file's thread, search, counts and notification links — now re-applies the file's own visibility, and a file you may not see answers 404, not 403. **Note:** the Discussion badge has changed meaning, from project-level posts to the whole feed, so expect a larger number. Redeploy: **main app** only.
- `3.63.2` — **Schema groundwork for the next Projects release.** Three additive changes that nothing reads yet: `pm_comments.file_id` (so a comment can hang off a file, not just a task or the project), `pm_tasks.milestone_date` (a key moment inside a task's date range, as opposed to `is_milestone`, which means the whole task is the date), and `pm_task_groups`, which stores a task group's Timeline colour **only** when someone overrides the automatic one. `file_id` is deliberately a plain INTEGER rather than a foreign key: `pm_files` is created later in `PG_SCHEMA` and a forward reference fails on PostgreSQL — the same reason `overhead_labor_requests.template_id` is bare — and a plain column is also what keeps a fresh install and an upgraded database identical, since the migration can only add one. Purging a file will therefore delete its comments explicitly; `ON DELETE SET NULL` would have been actively wrong, because 'no task, no file' is exactly how a project-level discussion post is recognised. Verified both ways: a fresh install and a 3.63.1 database end up with the same columns. Redeploy: **main app** only; the migration runs on startup.
- `3.63.1` — **Hovering a marker on a project Timeline shows its notes.** The tooltip text was already right and the chip in the Markers row already used it, but the band (or dashed line) drawn down the chart — the thing you actually point at — carried no `title`, and the whole background layer it lives in is `pointer-events: none` so it could not be hovered either. Both now carry the same label · dates · notes tooltip and opt back into pointer events; anything drawn on top of them, a task bar included, still wins the hover, so bars stay clickable and draggable. Redeploy: **main app** only.
- `3.63.0` — **Upload the guest-survey CSV and walk away: the AI reads what the keywords miss, and show names no longer have to match character for character.** Two things were wrong with 3.62.0. First, the keyword classifier was measured against two independent careful readings of the owner's 341 real comments (the two readers agreed with each other 340 times, so the task has a right answer): **91% recall, 94% precision** — about one and a half real technical comments a week slip past, always the ones written without any technical word in them (*"We had difficulty understanding the words"*, *"Muting the lobby/concessions music after a performance starts"*). Second, the show matcher compared names too literally and failed on ordinary drift between the ticketing system's spelling and the one a PM types: a curly apostrophe (`Handel's` vs `Handel’s`), `&` vs `and`, `:` vs `-`, or a name under its prefix floor (`BBMAK` vs `BBMAK - Back Here Live`) — five of ten realistic pairs did not match. **Matching** now compares names on their letters and digits (`guest_survey.loose_key`, the idea `prism_module`'s venue matcher already used), so all of those place correctly, while a prefix still has to end on a word boundary so `Common` never matches `Commonwealth Jazz Night`. No AI involved, and on the existing data it changes nothing — it is insurance against the next name that drifts. **The AI pass** is a background job (`ai_jobs` kind `guest_review`) queued by the import itself: close the tab, it keeps going, and Settings → Guest Comments shows the progress when you come back. It re-reads every comment, then tries to place the ones still without a show. The model is handed only the shows that played that venue on that date and must answer with one of their ids or nothing, so it cannot invent a show or reach one that was not playing; areas are restricted to the seven known keys. Everything it decides lands in new `ai_*` columns — the keyword verdict is never overwritten, **What the AI changed** lists every promotion, demotion and match with its one-line reason, each is undoable, and **Undo all AI** is one click. With AI off, unreachable, or simply never run, every reader behaves exactly as 3.62.0 did (verified by diffing every endpoint's output before and after). `PROMPT_VERSION` moves to 5, so the next weekly summary will not reuse output made under the old prompts — expected, and it costs one regeneration. Redeploy: **main app** only (`git pull && sudo systemctl restart 321theater`); the six new columns migrate on startup. The gateway and the AI node do not change.
- `3.62.0` — **Guest survey comments: the weekly export files itself under the shows it is about, and the AI weekly summary reads it.** Every Monday the Guest Experience dashboard is exported to CSV and filtered to the last 9 days, then read by hand for anything technical — "the sound in the balcony could be louder", "improve your listening system for hearing impaired", "wonderful acoustics". That is now the app's job. A new optional module (**Settings → Modules → Guest Survey Comments**, off by default) adds **Settings → Guest Comments**, where an admin drops the CSV in: **Check file** says what is in it before anything is stored, then **Import** keeps every comment once. Consecutive weekly pulls overlap, so a comment is keyed by the response id the export carries plus which question it answered — re-uploading the same week adds nothing and never overwrites an assignment made by hand. Each comment is classified against the technical keyword list (acoustics, speakers / audio, assistive listening, lighting, video / screens, visual / sightlines, other technical), given a sentiment (Qualtrics' own where it scored one), and matched to the show the guest attended by performance date, show name and venue — the export truncates a show name at 30 characters, so a stored name matches by prefix too, and two shows that fit equally well are never guessed at: they wait in **Comments without a show** with a one-line reason and a picker. A venue spelled differently in the survey is mapped once in **Venue names** (or marked ignore, which is how parking comments stay out). **On a show:** the Post Show tab grows a read-only **Guest Comments** section listing that show's *technical* comments — date, venue, which question, a sentiment pill and the area. It is screen only: no post-show PDF changes, so exported paperwork stays byte-identical and export reuse is untouched. **Reports → Guest Comments** is the weekly read itself: totals, a breakdown by technical area, by venue and by show, every comment with a link to its show, a PDF, CSV, and a **Copy for e-mail** block that is the whole report ready to paste — subject line included. The tab opens on the last 9 days. **AI Weekly Summary:** the guest comments now go to the model with the post-show notes (technical ones first, then the negative rest), so a week's summary says what guests said, and the week gets a **Guest feedback** section in the page, the PDF and the weekly e-mail. `PROMPT_VERSION` is bumped, so no run reuses an answer made without them. **Privacy:** the respondent's name, e-mail address, IP and location columns in the export are never read — the importer resolves columns by name through an allow-list and refuses a file whose comment column would be one of them — and an e-mail address or phone number a guest typed into their answer is masked on the way in. Comment text never reaches syslog, the audit log, a URL or an e-mail subject. The CSV itself is not kept. Deleting a show leaves its guest comments in place, unmatched; a merge moves them to the show that is kept. Redeploy: **main app** only (`git pull && sudo systemctl restart 321theater`) — the schema migrates on startup. The gateway and the AI node do not change.
- `3.61.3` — **Pull / Load status says where the model goes, and old failures no longer linger.** In Settings → AI, a **Pull on AI node** read "Pull qwen2.5:14b on headset…" — the app server that started it — although the download runs on the AI node, and an earlier refused attempt ("The AI node does not allow this model") stayed listed for 10 minutes under the retry that was now downloading. Now each line names the target: *"Pull qwen2.5:14b on AI node decibel (started from headset)"* or a server's own name for a local pull; only the newest attempt per server + target + model is listed; and a pull or load job keeps its target after it finishes (the `{target, action}` payload, no text). The node reports its host name and its `NODE_MODELS` list in its model-list answer, so the AI node checklist shows *"Reachable from this server: AI node decibel"* and, when the node model isn't in `NODE_MODELS`, says so with the fix (add it in `/etc/321ai-node/node.env`, restart `321ai-node`) — and **Pull on AI node** refuses up front with that message instead of queueing a job the node would refuse. Redeploy: **main app** (`git pull && sudo systemctl restart 321theater`); **AI node** for the host name (`cd /opt/321ai-node-src && sudo git pull && sudo bash ai_node/install.sh`) — an older node still works, the line then shows the node's address instead of its name. The gateway does not change.
- `3.61.2` — **A test server can use the AI node on purpose, and the page now says when it isn't.** Since 3.61.1 a `TEST_MODE` server ignores the AI node saved in Settings → AI, so a test box sharing production's database never sends its work to production's GPU by accident. But nothing on screen said so: **Test node** passed (it tests the typed values), while the test server's jobs quietly ran on its own Ollama. Now: (1) **`AI_NODE_URL=shared`** in a server's `.env` opts it in to the node from Settings → AI (no secret copied into `.env`); its IP must also be in the node's `NODE_ALLOW_IPS`. (2) On a test server that hasn't opted in, the AI node checklist shows ✗ "This is a TEST server: its AI jobs ignore the node in Settings…" with the fix, and **Test node** adds the same note. (3) `python3 app_config.py` prints a NOTE for `AI_NODE_URL=shared` instead of a partial-set warning. Docs: README (AI section, Server Config, Test Server table, troubleshooting), `ai_node/README.md`, `.env.example`. Redeploy: **main app** (the test server, and any others when convenient): `git pull && sudo systemctl restart 321theater`, then add `AI_NODE_URL=shared` to the test server's `.env` and restart it. The AI node and the gateway do not change.
- `3.61.1` — **Pre-deployment review of the AI node, the AI job queue and server config: security fixes, and new `.env` settings are added for you without overwriting anything.** **AI node (GPU box):** (1) `NODE_ALLOW_IPS` is now REQUIRED: the node refuses to start while it is empty (before, any LAN host could open 32 idle connections, without the secret, and lock every app server out of AI). (2) A connection must present a valid signature within 15 s of connecting, or it is cut (a client trickling one byte at a time used to hold a slot indefinitely), and one address may hold at most 8 of the 32 connections. Refusals and connection errors are logged at most once a minute per address, so a flood cannot flood the journal. (3) A chat call waits for a free model slot and for the first byte no longer than the app server itself waits (sent in the signed request body), so a call the app gave up on no longer holds the GPU for up to 15 minutes while the app counts that capacity as free. (4) An answer cut off mid-stream is now an error ("The AI answer was cut off before it finished") instead of being accepted as complete. (5) Malformed signature headers or deeply nested JSON get a clean 401/400 instead of an internal error; the logged request path has control characters replaced; `AI_NODE_URL` with port 0 is refused. (6) The systemd unit gains a system-call filter and more sandboxing (`SystemCallFilter=@system-service`, `RestrictNamespaces`, `ProtectProc=invisible`, `ProtectClock`, `UMask=0077`, `TasksMax`…). (7) `ai_node/install.sh` prints `AI_NODE_SECRET` only when it creates it (or with `--show-secret`), so updates don't leave it in terminal scrollback. **AI job queue (app servers):** (8) AI Extract no longer parses uploaded documents inside the web worker: it uses the same limited child process as Projects file previews (CPU / memory / time limits, no app secrets in its environment), caps uploads at 25 MB, refuses read-only accounts (their suggestions could not be saved anyway) and no longer returns raw parser error text. A hostile PDF or a zip-bomb spreadsheet could previously pin or crash a web worker. (9) Model output that trips the weekly summary's validators (e.g. a huge number or deeply nested JSON, which prompt injection through notes could produce) is treated as an unusable answer (retry, then fallback) instead of failing the whole weekly run. (10) A job re-queued after its server stopped now runs on the NEW server's model (per-server models, 3.60.0) instead of failing with "model not installed"; recovery waits 6 minutes of silence (was 4) so a slow-starting AI Extract is never taken over while still running. (11) A test server's hourly AI housekeeping now only touches its own (test) jobs and slots; before it could trim or evict production's AI results on a shared database. (12) Model pulls tolerate up to 5 minutes of silence from Ollama while it verifies a large download. **Projects:** (13) Saving a note containing a large table (thousands of cells) took seconds per autosave while holding the project lock — the text step was quadratic; it is now linear (80k empty cells: ~10 s → 0.3 s). (14) Caching an Office preview takes the project lock first like every other write, so it can no longer deadlock with a file purge or project delete. (15) An Office preview requested while every converter was busy now says "being prepared" and retries, instead of showing "No preview available" for that file for 10 minutes. (16) Archiving a file with many versions compresses faster (gzip level 6), so it holds the project lock for less time. (17) "Due soon" / "Overdue" notices are withdrawn when a task's due date changes. (18) The sidebar's "All matches in my projects" link carries the search words in the URL fragment, so they never reach the server log. (19) Making a show from a task respects the 500-linked-shows limit. (20) My Work dates always use English month names. **Installer:** (21) `install.sh`'s closing message gave the default login as `admin / admin`; a fresh install actually seeds `admin / admin123` (forced change at first sign-in). (22) The field-change alerts and hourly maintenance jobs now skip a run with a logged `FIELD_ALERTS_SKIPPED` / `HOURLY_MAINTENANCE_SKIPPED` line when PostgreSQL is unreachable, like every other background job, instead of failing with a traceback. (23) A failed **Pull model** now shows Ollama's own reason ("Ollama refused the download: …", also in the `AI_JOB_FAILED … ollama='…'` log line) instead of only `ollama_error`; pull jobs only, since they carry no document text. (24) **AI node: shared settings, its own model, local fallback, and "is it ready?" feedback.** The AI node can now be set up once in Settings → AI → **AI node** (URL, certificate fingerprint, write-only secret, node model), shared by every server on the database; a server's `.env` `AI_NODE_*` still overrides it, and `AI_NODE_URL=off` keeps a server off the node. Each server checks BOTH its own Ollama and the node every minute, sends calls to the node when it is ready, and **falls back to its own Ollama** when the node can't be reached (only when nothing reached a model, so no call runs twice). The local Ollama and the node each have their own model (**Local model** / **Node model**, `.env` `OLLAMA_MODEL` / `AI_NODE_MODEL`); a run that failed over is recorded with the model that really answered and is never reused as another model's output. The node panel shows a checklist from this server (reachable → model installed → loaded in GPU memory, with how long it stays loaded) with **Pull on AI node** and **Load now** (warm-up) buttons; the node gains `GET /api/ps` and `POST /api/load` for this. A TEST_MODE server ignores the shared node (it uses one only via its own `.env`); **Test node** sends the saved secret only to the saved URL + fingerprint; a call also falls back when the node rejects the secret / clock or doesn't have the model. New syslog lines: `AI_JOB_START` (route + model), `AI_JOB_DONE` / `AI_JOB_FAILED` (model, failovers), `AI_JOB_CANCELLED`, `AI_CALL_FAILED` (weekly per-call, code only), `AI_FAILOVER`, `AI_NODE_UP` / `AI_NODE_DOWN` / `AI_NODE_MODEL` / `AI_NODE_REMOVED`, `AI_LOCAL_UP` / `AI_LOCAL_DOWN`, `AI_MODEL_LOADED`, `AI_NODE_TEST`, and `CONFIG_INVALID key=AI_NODE source=…` for a partial `.env`. **Upgrade the AI node and every app server together** (the node has new routes; older app servers can't see a node-only server's state). **Documentation:** a full README audit (65 confirmed gaps) brought the admin guide up to date: the AI section (per-server model, AI node, concurrency, AI History, test servers, what users see when AI can't run), the weekly summary, a new AI Node section and a revised `ai_node/README.md` (error table, secret / certificate rotation, clock sync), the Projects guide, System Requirements, Installation / Updating, a new Deployment Targets section, a complete `.env` key reference, Test Server and Load-Balancer notes, Cross-Server Sign-In, Settings at a Glance for the 3.57.0 menu, Feature Modules, Reports, Clone a Show, Show Readiness, About, the Inbox, and the Table of Contents. **Server config:** New `.env` settings are added for you, never overwriting what is there. `python3 app_config.py --add-missing` (add `--dry-run` to preview) appends every setting documented in `.env.example` that your `.env` doesn't mention yet (set or commented out), with its explanation, all COMMENTED OUT, so nothing about how the server runs changes. The file is backed up first (`.env.bak-<time>`, chmod 600) and then only appended to: owner, permissions and every existing line stay byte-for-byte as they were; a key you commented out on purpose is never re-added; running it twice adds nothing. `install.sh` now runs it. `ai_node/install.sh` does the same for an existing `/etc/321ai-node/node.env` against `node.env.example`. `python3 app_config.py` now also lists `OLLAMA_URL`, `OLLAMA_MODEL` and the `AI_NODE_*` keys (secret masked) and warns when only some of the three `AI_NODE_*` keys are set (the app ignores the node until all three are). Redeploy: **main app** on every server (`git pull && sudo systemctl restart 321theater`, then `sudo -u <service user> venv/bin/python app_config.py --add-missing` or re-run `sudo bash install.sh`); **AI node** (`cd /opt/321ai-node-src && git pull && sudo bash ai_node/install.sh`) — set `NODE_ALLOW_IPS` in `/etc/321ai-node/node.env` FIRST, or the node will not start; then enter the node once in Settings → AI → AI node (the `.env` `AI_NODE_*` lines become optional per-server overrides). Ship the node and the app servers together (the app now sends its first-byte budget to the node; an old node ignores it, an old app just gets the node's 15-minute cap).
- `3.61.0` — **AI node: one GPU box runs the AI for every app server, with no database access.** A new, separate program (`ai_node/`, standard-library Python, its own install script and systemd unit) runs on a dedicated AI box in front of that box's Ollama, which stays on 127.0.0.1. App servers whose `.env` sets `AI_NODE_URL`, `AI_NODE_SECRET` and `AI_NODE_CERT_SHA256` send their AI calls there instead of to a local Ollama. They still do all the database work: claim jobs from the queue, build the prompt and store the results. The node gets only the model call and keeps nothing. It has no database login, no S3 keys and no app code. Security on the LAN, without the gateway or WireGuard: HTTPS with a self-signed certificate that the app servers pin by fingerprint (checked before anything is sent); every request signed with a shared secret (±60 s window, each request usable once); an allow-list of app server IPs; only four routes (version, model list, chat, pull: Ollama's delete / create / copy are unreachable); chat requests rebuilt from an allow-list; pulls only for models listed in `NODE_MODELS`; and no prompt or answer text in the node's log. Settings → AI → Servers shows a server "via AI node", **Test this server** tests the node end to end, and clear messages name the cause when it fails (certificate mismatch, wrong secret or clock skew, model not allowed, the node's Ollama down, the node busy). `AI_NODE_SECRET` is kept out of the environment of child processes (LibreOffice, the Prism bridge). The queue, AI slots, recovery, AI History, privacy rules and test/production separation are unchanged. Setup: `ai_node/README.md`. Redeploy: **main app** on every server (`cd <app dir> && git pull && sudo systemctl restart 321theater`), then add the three `AI_NODE_*` lines to the `.env` of each server that should use the node and restart it. **AI node** (new, on the AI box): `sudo bash ai_node/install.sh --with-ollama` (see its README). The gateway does not change.
- `3.60.0` — **Each server can run its own AI model; weekly summary review fixes.** (1) **Per-server model.** New `.env` key `OLLAMA_MODEL` sets the model for that server only, overriding the model in Settings → AI (which now says "all servers, unless overridden" and suggests sizes: `llama3.2` small and fast, `llama3.1:8b` / `qwen2.5:14b` better summaries). So a small test box can keep `llama3.2` while production runs a larger model, even on a shared database. Each server runs the AI jobs it picks up on its own model, and the job and its PDF record which model wrote it. A finished summary is reused only by a server running the same model. The Servers table shows each server's own model, **Pull model** pulls that server's model, and **Test this server** tests the `.env` model when one is set. An invalid name in `.env` is ignored (logged `CONFIG_INVALID key=OLLAMA_MODEL`). To switch production to a larger model: `ollama pull llama3.1:8b` on each AI server (or **Pull model**), then set the model in Settings → AI, or `OLLAMA_MODEL=` in that server's `.env` plus a restart. (2) **Weekly summary fixes from review of 3.59.0.** A show that had notes but whose own AI summary failed (timeout, unusable answer) is again passed to the weekly step, using the first line of its notes. In 3.59.0 it was dropped and counted as "no notes". Facts the weekly step now sees (dates, performance count, peak sound level) are part of the reuse check, so a summary isn't reused once those change. The AI is also told that "7:30 PM" is a time (not a production manager) and that "2 toms" is a count (not a drum size). Summaries made by 3.59.0 are not reused; Regenerate. Redeploy: **main app** on every server (`cd <app dir> && git pull && sudo systemctl restart 321theater`; add `OLLAMA_MODEL=` to a server's `.env` first if it should differ). The gateway does not change.
- `3.59.0` — **Weekly AI summary: clearer, more specific, more analysis.** (1) **Descriptive file name.** The PDF now opens at `/reports/weekly-summary/<id>/Weekly-Post-Show-Summary_2026-11-06_to_2026-11-12.pdf` (plus `_with-labor` when it carries labor $), so saving it from the browser keeps that name instead of `3.pdf`; the e-mail attachment uses the same name. Old `/reports/weekly-summary/<id>.pdf` links still work. (2) **The AI now knows it is reading a performing-arts venue's notes.** Its instructions carry the production shorthand it meets (kick / snare = drum sizes, backline, FOH, monitors, IEM, LX, SM / PM / TD, A1, load-in, hold, house, rider, re-advance) and tell it to keep the specifics a note gives and spell out the shorthand: a note like "Used a 22 kick instead of an 18" should come back as "Used a 22-inch kick drum instead of the 18-inch", not "Used a 22". Initials it can't expand (such as "TP") are kept as written rather than guessed, and follow-ups must say what is to be done and what it is about ("TP to find out why the video playback had no audio", not "TP looking into why"). (3) **Clearer severity.** The tile reads "Issues high / med / low" and the Issues list has a High / Medium / Low colour legend; the AI is told what each means (high = safety, damage, a stopped or held show, client complaint; medium = it affected the performance, audience or schedule or needed a workaround; low = minor, no audience impact). (4) **More analysis.** Two new sections, **Patterns & trends** (problems or trends repeated across shows, venues or gear) and **Recommendations** (concrete actions grounded in that week's notes), a longer summary, room for more issues and follow-ups, and repeated items merged into one. The weekly step now sees only the shows that had notes, with each show's venue, performance count and peak sound level, so "no notes recorded" is no longer reported as the week's highlight; a new **Shows with notes** tile shows that coverage instead, and "No post-show notes" rows are greyed. The weekly e-mail adds the Patterns and Recommendations lists. (5) The "AI-assisted draft" line at the top of the PDF is gone. Summaries made before this version still open (without the new sections); **Regenerate** one to get them, since the AI instructions changed a new run doesn't reuse old output. Better results still depend on the model: a small model such as llama3.2 (3B) follows these instructions far less reliably than an 8B+ model. Redeploy: **main app** on every server that runs AI (`cd <app dir> && git pull && sudo systemctl restart 321theater`). The gateway does not change.
- `3.58.0` — **Weekly AI summary shows rental $; Settings → AI keeps a history of every AI conversation.** (1) The weekly summary PDF now has a **Billed** column per show and totals for **in-house gear**, **external rentals** and the **billed total**, next to settled labor, so the week's money is on one page. Gear $ uses the same figures as Reports (non-hidden lines at their locked price × quantity; external rentals without piano tuning lines) and is each show's total, not just that week's. Who sees it: gear and rental $ print only for people who can see asset reports, labor $ only for people who can see labor reports (as before). The figures are added after the AI writes its text; the AI still never sees dollar amounts. The weekly e-mail still carries no dollars. Summaries made before this version have no rental figures; Regenerate one to add them. (2) **Settings → AI → AI History** lists the last 100 AI jobs (AI Extract and weekly summaries): when, for what, who asked, result, time taken and server. **View** opens the full conversation step by step: the instructions and request 321Theater sent the model, what the model answered, how long each call took, and any timeout or error, plus the PDF a weekly summary produced or the fields AI Extract filled. Conversations are kept 30 days, are visible to admins only, never go to the syslog or audit log, and are removed when their show is deleted. Jobs from before this version show no conversation. Redeploy: **main app** on every server (`cd <app dir> && git pull && sudo systemctl restart 321theater`; the new column is added automatically on start). The gateway does not change.
- `3.57.0` — **Settings has one grouped menu instead of two rows of tabs.** The 22-tab strip and the nested System row are replaced by a menu down the left side, in seven groups: You, People, Shows & Paperwork, Communication, Features, Activity and Server. Nothing is nested any more: the old System pages sit with what they belong to (Branding & Paperwork under Shows & Paperwork, AI under Features, Messages as *Site Messages* under Communication, and Backups, Files, Database, Cluster, Updates and Server & Logs under Server next to DB Snapshots and About). The menu has a **Find a setting…** filter (it matches common words too, like "smtp", "logo" or "restore"), and it stays on the pages that open separately (Audit Log, Performance, DB Snapshots, About, PDF Designer, Sidebar Editor, Merge Duplicates, Readiness, Shows, Prism, Spot, PDF Form Templates, Archived Technicians), so the "← Settings" buttons are gone. Page width: on Settings pages the content column widens by the menu's width, so the content keeps the room it had; on windows under 1360px, on phones, or after **«** hides it, the menu becomes a one-line *Settings* dropdown above the page. The page title now names the page you're on. *God Mode* is now called **Who's Online**. Old links such as `/settings#backups` or `#cluster` still open the same page (`#system` opens Site Messages). Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`). The gateway does not change.
- `3.56.3` — **Shorter, clearer on-page text across the app.** Every page's hints, banners, tooltips, empty states and confirm messages were reviewed: wording that over-explained or described how the server works inside (cluster leader, workers, version numbers) was cut to a sentence or two that says what you need to know or do; warnings about deletes, privacy (who will see a message or file) and billing are kept, just shorter. Examples: the Settings → AI weekly-email hint, the Prism and Spot help, the TEST server badge, the 404 page, the inbox's posts-to-comments notices (still shown, shorter). Also fixed: the advance auto-email hint said it goes to "all report recipients" (it goes to its own recipients); the Labor Overview headers said "Meal" where every other labor grid says "Lunch". No behavior changes. Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`). The gateway does not change.
- `3.56.2` — **Review fixes for Clone show, the AI queue and cross-server sign-in.** (1) **Clone show no longer fails when two performances move to the same day.** If both source days were marked dark, the clone stopped with "Clone failed" and nothing was created; the new day now keeps one dark flag. (2) **Clone show re-checks gear after it saves, like adding gear on the Assets tab.** If someone else booked the same gear between the check and the save, the new show is removed again and the dialog shows the shortage list so you can confirm the override, instead of leaving the gear double-booked with no record of an override. (3) **A test server no longer uses production's AI slots.** AI slots (the *Max AI sessions* limit) are now kept apart for a test server that shares production's database, as AI jobs already were. Before, a weekly summary running on the test server could hold production's weekly slot, delay production's AI Extract, and make production's weekly e-mail fail as "busy"; the test server could also clear production's slot records. (4) **Deleting a show removes it from stored weekly AI summaries.** A summary that included the show (its name, venue, PM and the AI's summary of its notes and comments) stayed readable on Reports → Weekly Summary until 100 newer runs pushed it out. Such a summary now shows as an error ("A show in this summary was deleted. Run it again."), a run still in progress is cancelled, and no later run reuses its text. This also applies to the duplicate removed by Merge Shows. (5) **Signing in after `SESSION_COOKIE_DOMAIN` was set: the older cookie no longer wins.** A browser that still held a per-address cookie from before the domain was configured could carry that old sign-in over to the other servers, replacing the newer one. The shared cookie is now preferred. No change to read-only admins: Clone show (which creates show data) still refuses them, and Settings pages (Readiness scoring, Settings → AI, weekly e-mail) follow the same rule as every other Settings page. Redeploy: **main app** on every server (`cd <app dir> && git pull && sudo systemctl restart 321theater`; the new column is added automatically on start). The gateway does not change.
- `3.56.1` — **Server switching and the shared cookie domain, tightened after review.** (1) A sign-in through the VPS gateway now always gets a per-address cookie, even when `SESSION_COOKIE_DOMAIN` covers the public name: before, it was issued for the whole domain (and marked Secure), so every other host under that domain received a live 321Theater session and plain-HTTP servers under it could no longer keep one. `.env.example` now says to pick a domain that is not a parent of the gateway's name or of anything run by another app, and to reach every host under it with one scheme. (2) The one-time "Switch server" link no longer travels in the query string, which the access log recorded (a link refused before use — rate limit, database outage — sat in the journal still valid): it rides in the URL fragment, which no server, proxy or log sees, and the landing page posts it. A link from a server still on 3.56.0 is spent and refused. (3) The receiving server now asks **"Continue as <name>?"** (and says which account it would sign out there) before signing anyone in, unless the browser is already signed in there as that same person; Cancel spends the link. Before, a link opened by a colleague behind the same address (terminal server, NAT) signed them straight into someone else's account and deleted their own session there. The link now lasts 2 minutes to leave time for that click. (4) "Switch server" is no longer shown on a server running signed-cookie sessions (`DISABLE_DB_SESSIONS=1`), where every entry led to a 404. Redeploy: **main app** on every server (`cd <app dir> && git pull && sudo systemctl restart 321theater`). The gateway does not change.
- `3.56.0` — **Move between servers without signing in again: a shared cookie domain, and "Switch server" in the sidebar footer.** Sign-ins already live in the shared database, but a browser keeps one cookie per address, so going from one 321Theater server to another (another IP or name) asked you to sign in again. Two fixes, either or both: **(1) `SESSION_COOKIE_DOMAIN`** (new per-server `.env` key, e.g. `theater.example`): when every server is reached under that one parent domain, the session cookie is issued for the domain, so one sign-in covers all of them. It is used only when the address in the browser is that domain or a name under it — never for an IP, a bare name or another domain (those keep the old per-address cookie, and the server logs a `CONFIG` line once per address); an invalid value is ignored with a `CONFIG` line. Sign-out clears both the domain cookie and any old per-address one, and a stale old cookie can no longer hide the live one. The gateway's own cookie is untouched. **(2) "Switch server ▸"** in the sidebar footer (desktop and the phone drawer): lists the other live servers and opens the same page there, still signed in, as the same session (signing out on either signs out both). Each server announces its own address in the cluster heartbeat from a new `.env` key **`CLUSTER_SELF_URL`** (`http(s)://host[:port]`, no path); a server without it is not listed and can't receive a switch. A click is a same-origin POST that creates a one-time link: 256-bit random, only its SHA-256 stored (new table `session_handoffs`), good for 60 seconds (2 minutes since 3.56.1), once, only on the server it was made for, only from the same client address (so a link made for one person's account can't sign a colleague in as them), only while the account is unlocked / approved and the session still live; it then goes to the page you were on (same-site paths only). Server addresses come only from the heartbeat, never from the request, so it can't be turned into a redirect elsewhere. Off through the VPS gateway (hidden; both addresses 404 — the public name reaches the primary only, and internal addresses must not show on the internet; the gateway's email-code check runs before the app anyway) and on a `TEST_MODE` server. Logged as `SESSION_HANDOFF user_id from to` (+ `_START`, `_FAIL reason=`) and an Audit Log row — the link itself is never logged (until 3.56.1 it did appear in the access log's request line). Old links are trimmed hourly. Redeploy: **main app** on every server (`cd <app dir> && git pull && sudo systemctl restart 321theater`); add `CLUSTER_SELF_URL` (and optionally `SESSION_COOKIE_DOMAIN`) to each server's `.env` first — see `.env.example`. The gateway does not change.
- `3.55.0` — **Local AI on each server (Ollama, localhost only), an AI job queue across the cluster, and a weekly AI post-show 1-sheet on Reports.** **(1) Ollama stays on its own machine.** Ollama has no password, so each server now only ever talks to the Ollama on *its own* machine (`localhost` / `127.0.0.1` / `[::1]` — anything else is refused when saved and when called); `OLLAMA_URL` in a server's `.env` overrides the shared setting for that server. The HTTP client (`ollama_client.py`) ignores any environment proxy, refuses redirects, caps answer sizes and has an overall deadline. **(2) Servers say what they have.** Every server checks its own Ollama once a minute and reports it with the cluster heartbeat; **Settings → AI → Servers** lists each server: installed / running / version / model present, a **Pull model** button with progress (it runs on the server that has Ollama, even if you are on the other one), and the exact command to install it. Settings → Cluster gets an **AI** column. **(3) A server without Ollama never calls one.** All AI work — **AI Extract** on the show page included — is now a queued job taken only by a server whose own Ollama answers (the page waits for it as before). The *max concurrent AI sessions* limit now holds exactly across every server and worker (it could be overshot by simultaneous requests), long jobs keep their slot alive, a job left by a server that stopped is picked up again, and a job nobody can take fails with a clear message instead of a generic error. **(4) Weekly post-show summary.** **Reports → Weekly Summary** (anyone who can open Reports, while AI is on): pick the week (default: the 7 days ending yesterday), **Generate**, watch the progress, then **Open PDF** — a one-page executive summary of every show that took place that week (test / cancelled shows left out): counts, headline, highlights, issues by severity, follow-ups, labor settlement status and a table of shows. The AI reads the post-show notes and comments only; e-mail addresses, phone numbers, @mentions and known names are removed first, and it never sees dollar amounts. Labor dollars and hours are printed (from the settlement engine) only for people who may see labor reports — a summary made with them is invisible to everyone else. Summaries are kept, so opening one again doesn't re-run the model. **(5) Weekly e-mail** (off by default): Settings → AI → choose the day, hour and recipients (only people who can open Reports, re-checked every send); the leader queues last week's summary once, a server with Ollama writes it, and it is mailed once with the PDF (no labor dollars). **Review fixes (before release):** long weekly runs can no longer use up every AI slot — they may hold all but one, AI Extract is served first, and a non-admin can run one summary at a time; a job waiting for a slot now says the AI is busy (and waits longer) instead of the false *no server with the AI model*; a slow first answer from Ollama (cold model load on a CPU-only server, or Ollama's own queue) is no longer reported as *stopped answering*, and a slow or failed show call or a run past its 30-minute budget now falls back for that show (the summary is marked partial) instead of failing the whole run and losing that week's e-mail; the same week with and without labor (and the weekly e-mail) now runs the model once and shares the result; dollar amounts in notes and comments are masked before the AI sees them; a saved Ollama URL that is not on the server (e.g. a GPU host from before this release) is logged and flagged on Settings → AI instead of being silently ignored; the 10-second AI worker check does nothing while AI is off; `install.sh --with-ollama` no longer stops halfway when Ollama has no OLLAMA_HOST set, and it checks the socket Ollama actually listens on. **(6) Fixes:** the AI settings are validated (URL, model name, 1–10 sessions, prompt length) and audit-logged without the prompt text; a malformed request body gets a 400, not a 500; the cluster table's *Version* column was always blank; AI session rows were never deleted (30 days now). **Install Ollama on a server:** `sudo bash install.sh --with-ollama` (installs Ollama, pins it to 127.0.0.1 with a systemd drop-in, starts it; safe to re-run; never edits your own Ollama config) — the app never installs anything itself. Redeploy: **main app on both servers** (`git pull && sudo systemctl restart 321theater`; migrations auto-apply), plus `sudo bash install.sh --with-ollama` on the ONE server that should run Ollama, then **Settings → AI → Servers → Pull model** for that server (the other server hands its AI work to it). The VPS gateway is unchanged.
- `3.54.0` — **Show readiness % (admin-only beta).** New **Settings → Readiness (beta)** page (admins only; nothing on the show page, board or sidebar yet): every upcoming active show (test and cancelled shows left out) with a "This show is NN% ready for showtime!" score, filter / search, and a per-show card — big %, band, a display-only pace chip (On track / Behind / At risk; it never changes the %), the five parts with plain-language facts (Advance, Schedule, Labor requests, Crew / scheduler, Gear), the scheduler's status (Awaiting / Responded · X of N / All scheduled), a day-by-day strip and a "What to fix" list linking to the show tab. Rules: the advance counts as full at 30% answered (adjustable); an N-day engagement expects N days of schedule and labor (dark days excepted — never a performance, load-in or load-out day, which instead raise a warning); ticked checkboxes count toward the advance only up to 10% of the questions and a '-' / 'N/A' typed into a text box is not an answer; the labor question keys are positional (load-in, show call, load-out); labor and gear are passively N/A — no labor when the advance answers 'No' to every labor question (or, until the no-labor alert window, simply none yet), no gear when nothing is booked — there is no opt-out checkbox; a day the scheduler partly scheduled, or skipped while other days are done, costs points — but those points never drop a show below what it scores with nothing scheduled, so starting the work never lowers the %; a part turned off (weight 0) takes its penalties with it. Every weight, the 30% target, schedule rows per day, labor window / floor and each penalty are editable on the page (`readiness_*` app_settings; Preview re-scores the list with unsaved values, Save / Reset to defaults are audited `SETTINGS_CHANGE` + syslog `READINESS_CONFIG` — only when something changed; only values that differ from their default are stored, so the labor window keeps following the no-labor alert setting until it is set here). The math is the pure `readiness.py` (`python3 readiness.py` self-test); facts are gathered in ~10 batched queries whatever the number of shows; read-only. No schema change. Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`).
- `3.53.0` — **Projects: several shows at once + timeline markers; project invoices / quotes; admin Clone show.** **Projects:** *Link shows* is now a multi-select (tick several, one request, already-linked shows skipped) and *New show* has **Create and add another**. The Timeline gains **markers** — a date or a span that is not a task ("Labor Day", "Building closed for fumigating"): a Markers row at the top (click an empty date, or double-click the date axis, to drop one), a dashed line / tinted band across the chart, a Timeline markers card on the Overview, project search, and a section in the summary PDF. Markers never take part in dependencies, shifts, alerts or My Work. The Budget tab gains **Invoice / Quote**: Quote or Invoice, figures = estimate / forecast / actual, scope = whole project, selected tasks, or tasks in a date range (for incremental billing), grouped by category or task, optionally with the linked shows' costs from the app's own billing engines (cancelled and test shows are never billed; undated shows and task-less lines are called out). Live preview + PDF; bill-to / number / notes travel only in a POST body. **Settings → Shows → Clone** (admins, not read-only): asks for the new name and dates up front (new start date shifts everything; each performance editable, add / remove), then copies the advance, schedule, labor requests (no crew assignments) and gear (re-priced at today's rates unless hand-priced, units unpinned, approval reset; over-booking needs an explicit override) — never comments, files, settlement, piano tunings or history. Audit + syslog `SHOW_CLONE`. Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`; the `pm_markers` table is created on startup).
- `3.52.0` — **Cancelled shows: an archived show can be marked CANCELLED, and cancelled shows are left out of reports.** A show archived by hand before its show date (show date / first performance, else load-in) is now marked cancelled automatically — the archive message says so — and shows archived that way before this release are marked during the upgrade (one time, from the archive date). A cancelled show gets a CANCELLED badge (show page, Archived shows, Settings → Shows) and, like a test show, is left out of every Reports tab and the report show picker, the asset reports and dashboard demand, asset availability (its gear no longer counts as in use), Sound Levels and the Home timeline. The flag can be changed by hand on any archived show: **Mark as cancelled / Unmark cancelled** in the show page header and in **Settings → Shows**, which also gains **Mark as test / Unmark test** on every row (admins and staff; audit `SHOW_CANCELLED_FLAG`). Only archived shows can be cancelled; restoring a show clears the flag. Archived shows that happened are reported exactly as before. Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`; the new column is added on startup).
- `3.51.0` — **Home timeline: a show archived before its date is treated as cancelled and stays off the timeline for good; a show archived after it happened is still shown.** Shows now record the date they were archived (`shows.archived_on`, set by Archive, bulk archive and the automatic archiver; cleared by Restore). On the Home day timeline an archived show appears only on days up to and including the day it was archived: a show archived ahead of its dates never appears on them, also when you look back at those days later (3.50.1 hid it only until the dates had passed). A multi-day show archived part-way keeps the days before the archive and loses the rest. A show archived on or after its last day — the normal case, including every automatic archive — is shown on its days with the ARCHIVED badge as before. Shows archived by hand before this release get their archive date from the audit log during the upgrade (one time); archived shows with no record of when are treated as having happened. Restoring a show clears the date and brings back all its days. Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`; the new column is added on startup).
- `3.50.1` — **Home timeline: an archived show no longer appears on today or any future day.** A show archived ahead of its dates (cancelled, or archived by hand before it happened) still had its lane, schedule and scheduled crew drawn on the Home day timeline with an ARCHIVED badge, so it looked like it was happening. The timeline now leaves archived shows out whenever the day being viewed is today or later; days already past still show them (that is the record of what happened, with the ARCHIVED badge). Restoring the show brings it back at once. Redeploy: **main app** (`cd <app dir> && git pull && sudo systemctl restart 321theater`).
- `3.50.0` — **Settings → About 321Theater: one page about this server, and Debian's automatic security updates switched on.** Admins open it from **Settings → About** or by clicking the version number in the sidebar. It shows: the release (version, git commit, branch); the service (systemd unit name and state, app folder, the account it runs as, each gunicorn worker and its memory, the venv's Python); the server (host name, Debian release, kernel, CPU, memory, swap, load, uptime, free space for the app folder / backups / temp files); the database (PostgreSQL version, size, connections in use of the server's maximum); every package in `requirements.txt` checked against the venv (**Missing** / **Too old** / OK); and the system programs the app runs — LibreOffice, the PostgreSQL client (`pg_dump`, flagged when it is older than the database server, which makes backups fail), Python 3, Pango (PDF text), `prlimit`, git, Node.js (Prism only) — with their Debian package versions and whether Debian has an update (or a **security** update) waiting for them; plus whether **unattended-upgrades** is installed and on, the apt timers, when it last ran and how fresh the package lists are. A **Status** box at the top lists what needs action. Nothing on the page changes the server; checks are read-only, need no root, and are kept for 10 minutes (**Check again** re-runs them). **On every restart** each worker logs `STARTUP_DEPS` (LibreOffice and pg_dump versions) to syslog, and when a required Python package or program is missing or too old, admins see a red banner on every page saying to run `sudo bash install.sh` (and the log says it too) — so a release that needs the install script can't go unnoticed after a plain `git pull` + restart. **install.sh** now (run as root, Debian): brings LibreOffice up to date (`apt-get install --only-upgrade`) and installs + switches on `unattended-upgrades` (Debian's daily security updates for the whole server — LibreOffice included — run by the system, not the app); an existing `/etc/apt/apt.conf.d/20auto-upgrades` is left exactly as it is. The app itself never runs apt and never needs root: a LibreOffice update takes effect for the next conversion without a restart (every conversion starts a fresh LibreOffice). Redeploy: **main app**, and run the install script once (it also covers 3.49.0's new package): `cd <app dir> && git pull && sudo bash install.sh && sudo systemctl restart 321theater`.
- `3.49.0` — **Projects: a private project workspace (new optional module, off by default and invisible until you grant it).** For work bigger than one show — a festival, a PA install, a season. **Access is per person:** an admin switches it on in **Settings → Modules → Projects** and ticks who has it under that row's **Open settings →** (`/settings/projects`). Everyone else sees nothing: no sidebar link, no page (every module address answers exactly like an address that doesn't exist), no notification, no Help text; admins without access see only the switch — nothing about who uses it or what is in it reaches the Audit Log, the Performance pages, DB Snapshots or *Check for updates*. **Private projects:** a project is seen only by its members — owner, editors, view-only members — and **not by administrators**. **What a project has:** (1) **Tasks** — list or board, assignee, start / due dates, groups, priority, milestones, and *depends on*; a task that would start before something it depends on is finished is flagged ⚠ and **nothing moves by itself**: *Review shift…* shows exactly which tasks would move to which dates and applies it only when you approve. (2) **Timeline** — a Gantt chart of tasks and linked shows (Day / Week / Month, drag to move or resize with a mouse, dependency arrows, red = conflict). (3) **Shows** — link an existing show, or create a real show (visible to everyone, like any show) from the Overview or from a task; it appears on the timeline. (4) **Budget** — lines with estimate / committed / actual, each with its **sources** (an uploaded quote, a saved Outlook e-mail, a text note or a link) and a full change history; the owner chooses who sees the budget (everyone on the project / editors / only the owner); *From linked shows* adds the asset, labor and piano figures each person is allowed to see in Reports. (5) **Files** — versioned, previewed in the page (PDF, Word / Excel / PowerPoint, images, `.eml` and Outlook `.msg` e-mails with their attachments), searchable by their text; removing archives, only the owner deletes for good. (6) **Notes** — shared rich-text pages that save as you type, keep versions, and export to PDF or Word. (7) **Contacts** (vendors and other outside people), **Discussion** and per-task comments with **@mentions**. (8) **Summary PDF** — a one-look executive summary (status, progress, upcoming deadlines, conflicts, risks, budget if you may see it, team). (9) **Search** inside a project, and the sidebar search finds your projects and tasks. **My Shows becomes My Work** for people with access (your shows, then your projects and the tasks assigned to you); for everyone else it is unchanged. **Notifications** — being added, assigned, mentioned, a task due / overdue, a schedule conflict, a budget line over its estimate — go to the bell and, per person, by e-mail (*My Account → Email notifications → Tasks and projects*); they are withdrawn when they stop being true. An independent review before release found and fixed, among others: Summary / Risks could overwrite a colleague's newer text (now *Load theirs / Keep mine*, checked by the server), an Office-file preview could make the server fetch internal addresses or embed a local image (LibreOffice now runs with outside references blocked — this also hardens the existing show-attachment conversions), a crafted PDF could tie up a worker (text is now read in a separate process with CPU / memory / time limits), and locked accounts still counted as active members. A usability review then tightened Projects: the budget *variance* compares the estimate with what is committed or paid (it no longer reads as savings when money is only unpaid) and the screen and PDF agree; a comment typed in a task dialog is no longer lost on Save; the Summary PDF lists what needs attention (conflicted and blocked tasks) and the project description; contacts' phone and e-mail can be tapped; notifications say who did it and assignments to one person collapse into one notice; the sidebar search links to all matches in your projects; a tighter phone layout. **Also in this release, for everyone** (from a usability review of the 3.47–3.48 features): an @mention notification now opens the show's Comments tab AT the comment and highlights it, and the whole mentioned name is highlighted; the inbox — a public conversation gives the message box the full width, the phone back gesture closes the inbox instead of leaving the page, a click on the page no longer closes an open conversation, group conversations say who is in them, starting a message to people you already talk with about that show says it continues that conversation (and if ticking *post to comments* would make it public), read-only members are named when a conversation posts to comments (they can't reply then), **Remind me** works on other people's messages too (it saves a private note to self), larger tap targets on phones, the search box says what it searches (people and shows); Reports — Venue, Arts Group and date changes re-run the report at once (so a saved report is what was on screen; *Run* is now *Refresh*), *Send to…* marks people who can't open that kind of report and skips them, a saved filter that no longer exists is named, Sound Levels has separate Leq and Peak flag levels, dates / times / barcodes no longer break across lines, Esc cancels the item picker and Enter saves a report, a missed lunch reads red in Break Exceptions, negative money prints −$, deleting a saved report also removes it from your dashboards, and the phone layout of the filters and pickers is tighter. And: saving *My Account → Email notifications* from a page opened before an upgrade no longer switches off a setting that page didn't know about. **Security review of everything in 3.47–3.49 (six areas: injection, cross-site scripting, who-can-see-what, memory / resource use, uploaded files, concurrency), each finding re-tested by a second reviewer:** no SQL injection, no cross-site scripting and no privacy leak between users were found. Fixed: (1) **Office-file conversion (LibreOffice) — also the existing show-attachment → advance-PDF path:** only real Office files are converted (HTML or XML saved under a .docx / .rtf name is refused — LibreOffice fetched addresses on the server itself for it); RTF fields that pull in another file (INCLUDEPICTURE / INCLUDETEXT) are neutralised — a crafted .rtf could embed an image or PDF stored on the server into the preview; a conversion that runs out of time is killed with all its processes (they used to keep running at full CPU); at most two conversions run at once per worker; (2) a project preview that failed is not retried for 10 minutes and the same file is converted once even with several viewers; (3) saving an attachment out of an uploaded e-mail runs in the same limited child process as text extraction (a crafted e-mail could take gigabytes of memory); (4) a note made of one enormous word no longer ties up the PDF export for minutes; (5) two rare deadlocks (sending a message while an admin deletes that show; the inbox e-mail job vs *mark all read*) and two double-click races on saved reports; (6) an archived project is read-only for its member list too; (7) wrong-shaped requests get a plain error instead of a server error; (8) the inbox e-mail subject and the updater's error log no longer reveal who uses Projects. **Install once:** new Python dependency `extract-msg` (reads Outlook `.msg` files) — run `sudo bash install.sh`; without it a `.msg` still uploads and downloads but has no preview. Schema: 17 new `pm_*` tables (created automatically on start). Known limits: syslog carries `PM_*` event names with numeric ids (never names or text); a test server that shares production's database shares the module switch. Redeploy: **main app** (`cd <app dir> && git pull && sudo bash install.sh && sudo systemctl restart 321theater`).
- `3.48.1` — **Fixes from an independent review of the inbox, mentions and report work (3.47.0 – 3.48.0), plus the missing Help text.** None of these let anyone outside a conversation read it. **(1) A message typed as private can no longer be posted to show comments by a late switch.** If someone turned on *Also post to the show's comments* while you were typing, the banner changed and a quick Enter sent your text to the comments. The inbox now remembers the mode a draft was written under: the first Send after a change is stopped with a notice (text kept), and only a second, deliberate Send goes out — the same applies the other way round. **(2) Inbox emails are sent once.** With the cluster leader forced on, or the heartbeat off, every worker ran the email job and could mail the same unread messages or reminder several times; each item is now claimed by exactly one run. **(3) @mentions.** An address such as `booking@steve.com` no longer notifies a user called *steve*; `@Dan Lupo` no longer notifies a user called *Dan* when Dan Lupo's account is locked; deleting a comment withdraws its unseen mention notifications (and their email), and editing one corrects them. **(4) Conversations.** After a show was deleted, a conversation that had posted to its comments blocked new messages to the same people ("already posts to the show's comments"); it is now an ordinary private conversation. A conversation whose other person's account was deleted is titled *Former user* instead of showing up as a second *Notes to self*. **(5) Inbox behaviour.** The reminder time picker no longer vanishes every five seconds while you pick; unsent text is no longer filed under the wrong conversation or left behind after it was sent; a reminder set on the New message form survives being redirected into an existing conversation. **(6) Reports.** Sound Levels no longer keeps filtering by a sensor that has no readings for the new dates while the picker says *All sensors*. Item History: picking a group no longer adds an empty row for the group itself, and with units picked the per-item utilization is worked out over those units. A malformed id in a report link is ignored instead of causing an error page. **(7) Help.** The Help button now explains the inbox (on every page), saved reports, Sound Levels, the item / unit pickers, *Find in table*, email notifications under My Account and the *✉ message to …* tag on comments. Also checked: a database on 3.46.0 upgrades to this version in one start and matches a fresh install. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.48.0` — **Saved reports: keep a report's tab and filters under a name, send it to someone, pin it to a dashboard.** **(1) Save.** Reports → **Saved reports** saves what is on screen — the tab, the date range, venue, Arts Group, the More filters and that tab's own filters (picked items and units, advance field and answer, sound comparison and limit, rental category, break minutes…) — under a name. Click a saved report to bring it all back; the page shows a **Saved report** bar with its name, flags **filters changed** when you alter something, and **Update** writes the change back. A range picked with a preset button (This month / This year / Last 12 months / Next 12 months / All time) is saved as that preset, so "This year" is still this year in January; dates you type are saved as typed. The page address carries `?saved=<id>`, so a bookmark re-opens it. If a saved filter no longer exists (a renamed venue, a retired item), the page says which one instead of quietly showing more. Up to 100 per person; saving under an existing name asks before replacing. **(2) Send to…** gives each person you pick their own copy in their Saved reports plus an inbox notification that opens it. Only the tab and filters travel: the recipient sees what their own access allows (a labor report sent to someone without labor access tells them so). Their copy is theirs — your later changes or delete don't touch it. The picker lists accounts that can open Reports. **(3) Add to dashboard…** pins the report to one of your dashboards (or a new one) as a **Saved Report** widget: its summary figures and the first rows of its tables, run fresh each time the dashboard opens, with **Open in Reports →**. On a dashboard you made public, another signed-in person sees the widget with their own report access; a visitor who is not signed in, or a document viewer, sees only a "sign in" note — report data is never public. Deleting a saved report leaves the widget saying it is gone. **(4) Under the hood.** New table `saved_reports`; `/api/reports/render` returns any report as summary cards + first rows using the same layout table as the PDFs (`_rpt_assemble`, shared with `/reports/pdf`), always by calling the tab's own endpoint under the requester's session. The dashboard Refresh button now reloads widgets added since the page opened. **(5) Also fixed: Rental Lines' Category / Item type filter.** Its **Apply** button did nothing — the report always listed every category — because the page read the two pickers after it had already cleared them. They now filter, and are part of a saved report. Sending the same report to the same person twice doesn't stack copies, and reports other people send you don't count toward your own 100. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.47.0` — **Inbox: messages between users, notes to self and reminders; @mentions notify; piano tunings off the invoices by default; asset reports for several items / units; a Sound Levels report.** **(1) Inbox.** A floating envelope button sits bottom right on every page (on phones: an **Inbox** tab in the bottom bar, opening full screen). It has two tabs: **Messages** and **Notifications** (the list the sidebar bell used to pop out — the bell now opens this tab; one badge counts both). *Messages* are private conversations between users (new module `chat_module.py`, tables `chat_threads` / `chat_participants` / `chat_messages`; Settings → Modules → **Messages**, on by default). **+ New**: pick one or more people, optionally tag an **active show or event**, write, send. The same people + the same show always continue the same conversation, and **By show** groups the list under each show. Started from a show page, the show is pre-tagged. **(2) Also post to the show's comments.** With a show tagged, a conversation can be set to post to that show's comments: every message sent in it from then on — by anyone in it — is also added to the show's Comments tab (tagged *✉ message to Steve Smith*), so the question and the answers are on the show for everyone. It is never silent: the new-message form shows an orange *Public* notice and the button reads **Send + post to comments**; the conversation carries an orange banner, an orange composer and the same button for everyone in it; switching it on or off asks first and leaves a notice line in the conversation that counts as unread; each posted message is marked *in show comments*. Every send also tells the server what the sender's screen showed, and the server refuses (nothing sent, text kept) when the setting changed underneath them — so a stale tab can't publish a message its writer thought was private. Earlier messages stay private; read-only accounts can read such a conversation but not send in it. **(3) Notes to self + reminders.** Leave *To* empty for a note only you see. Any message of your own can carry **Remind me** (quick picks or a date and time): when it comes due it counts in the badge and is pinned above the composer until you press **Done** (or **Later…**). A reminder is visible only to its author. **(4) @mentions notify.** Typing @name in a show comment (or in a conversation that posts to comments) now puts a notification in that person's inbox, linking to the show's comments. **(5) Email, per user.** Settings → My Account → **Email notifications**: three switches (new messages, @mentions, reminders), all on by default. Email goes out only for what you haven't seen in the app: a message still unread after 10 minutes (one email covers everything unread), a mention unread after 3 minutes, a reminder when it comes due — each at most once (job `run_inbox_emails`, every 5 minutes, leader-gated). These emails are never stored in the Email log (they quote private messages). **(6) Privacy.** Only the people in a conversation can read it — every route checks membership and admins get no bypass. Private messages are not searched or #tag-indexed, never written to the audit log, and their tables are hidden from Settings → DB Snapshots (not listed, not diffable, not restorable). Message bodies are stored as plain text in PostgreSQL like comments are, so they are in database backups; someone with direct database access can read them. **(7) Piano tuning costs are off the invoices by default.** A tuning's cost and paperwork still go on the show (Assets tab, tagged *not on invoice*, and Reports → Overview / Arts Groups / Piano Tuning) as a show expense, but they are no longer billed on the Asset Estimate, Final Invoice or Combined Invoice, and the paperwork PDF is no longer appended. The piano manager can tick **Bill on the show's invoices** on a tuning to put it back. **This applies to existing tunings too:** a show with a costed tuning will print an invoice total lower by that amount the next time it is exported, unless the box is ticked. The Assets tab total shows the billed amount and lists the rest as *not on invoice*. **(8) Reports → Item History takes several items and units.** Pick any number of items, then (optionally) just some of their units — e.g. three of the four projectors. A new **Usage by unit** table gives each unit's times rented, shows, days rented, utilization (with a date range), income and last show, idle units included; bookings from the general pool are on a *(no unit picked)* row. **Usage by item** compares the items when several are picked. Older single-item links still work. **Reports → Assets** can show only chosen items or leave chosen items out. **(9) Reports → Sound Levels** (when the Spot module is on): every performance Spot measured, per sensor — Leq, peak and when, L10 / L50 / L90, minutes measured — with a **Flag at** level that marks performances at or over it, and a **Compare by** table: sensor, venue, Arts Group, show, month, day of week, start hour or the answers to any advance-sheet field. The shared filters narrow it like every tab, so *Had item booked*, *Job position* and *Technician* answer "how loud are shows with X / mixed by Y". Averages are energy averages (decibels are logarithmic) and dBA / dBC are never mixed. **(10) Every report table** longer than 8 rows has a **Find in table** box; the CSV exports what is shown. New `.env` keys: none. Schema: three chat tables, `user_notify_prefs`, and three columns (`notifications.emailed_at`, `show_comments.chat_thread_id`, `piano_tunings.bill_on_invoice`), all added on startup. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.46.0` — **"Home" is now called "Timeline".** The day timeline at `/` is labelled **Timeline** in the sidebar, the page header, the browser tab title, the phone's bottom tab bar and the page's help text (and the help texts that pointed to it — Shows board, show tools, sidebar layout). Only the name changed: the address is still `/`, it is still where you land after signing in, and bookmarks keep working. Document viewers' bottom tab bar still says Home, since theirs goes to the viewer home page, not the timeline. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.45.0` — **Advance → Engagement is dates only: First Call and Final Out times removed.** The two time boxes next to the First Call / Final Out dates were display-only. Nothing in the app used them: rental windows, schedule days, auto-archive, the Home timeline, reports, scheduled emails and labor billing all work from the dates. Real call times belong on the production schedule (e.g. a *Load in 08:00* row), which is where the timeline and crew calls already read them. The Engagement section is now two date pickers, **First Call** and **Final Out**. The times are also gone from the Production Schedule tab's read-only First Call / Final Out boxes, the Production Schedule PDF's info bar, the Asset Approvals list and Merge Shows' fill-blanks list. **No data is deleted.** `shows.load_in_time` / `load_out_time` stay in the database, untouched and unused, so the change can be reversed, and a stale open tab can't write them. Shows that had a time filled in get a new Schedule PDF version on their next export (the info bar changed). Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.44.2` — **Home timeline: block text steers around the show / event time, and a tidier header.** **(1) Text dodges the show-time line.** When the dashed show / event time line (and its *EVENT 17:30* pill) crossed a block, it sat on that block's text. That was worst on narrow crew bars, where the text runs down the bar. A block the line crosses now keeps its text entirely above the line when it fits there, and otherwise moves it below the line. The text stays on its side while you scroll. The fit is measured from the real label, so a two-line schedule row isn't cut short. **(2) Phone crew bars.** Their sideways text was trimmed along one edge (a 30 px bar has ~19 px inside for a ~28 px two-line label). Narrow bars now have thinner sides and tighter lines, so both lines show in full. **(3) No call / email buttons** next to the PM in lane headers; hover the PM name for their phone and email. **(4) The Test shows checkbox is gone.** Test / demo shows are always left off Home (Search can still include them). CSS / JS / template only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.44.1` — **Fix: the Home timeline's show / event time disappeared under crew bars.** The dashed show-time line was drawn behind the timeline's blocks, so wherever crew bars covered that time the line vanished. Its *EVENT 17:30* / *PERF 19:30* label then floated over the bars' text. The marker is now drawn above the blocks: a bolder dashed line in the lane's colour, with the label as a solid pill in that colour (a thin outline keeps it readable over any bar). Hovering a block still lifts it above the line. The schedule row that starts at that time now begins its text just below the pill instead of under it. CSS only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.44.0` — **Home timeline restyle, a search box in the sidebar, a Templates submenu, and shorter on-page text.** **(1) Home timeline.** It now uses the same look as the Shows board instead of flat grey boxes. Each lane header is tinted in the lane's colour (orange show, teal event) and uses the board's venue / person / ▶ icons. Schedule blocks are tinted in their lane's colour. The row that starts at a performance or event time is filled in and marked ▶, so the show itself stands out. Crew bars stay neutral. Hour labels are bold with quieter minutes, and the NOW line has a dot at the axis. The legend gained a *Performance / event* key. Works in dark, light and on phones. **(2) Sidebar search.** The *Search* link is replaced by a search box at the top of the sidebar, above Home. Press **/** anywhere to jump to it. As you type, the 8 best matches drop down (show name, venue, Arts Group or PM; `#tag` searches a tag). ↑ ↓ and Enter open a show; Enter with nothing highlighted, or *Open in Search*, opens the Search page with your words filled in. **Advanced search** under the box opens the full Search page with every filter. On the collapsed icon rail it's a plain Search icon. **(3) Production Schedule day Tools menu.** The template list is now one **Templates ▸** entry with the templates in a submenu (hover, click, Enter or → opens it; ← / Esc goes back). On a phone it opens over the menu with a *‹ Templates* back row. The menu component (`ToolsMenu`) supports submenus generally now. **(4) Shorter text.** Wordy always-visible intros and hints were cut to about a line each across ~30 pages (Piano Tuning's header, Settings panels, show tabs, Reports, Search, Assets, Prism, Spot, Snapshots and more). Warnings (overbooking, settlement, file copies) are kept. The opt-in **?** help panels are unchanged. Client-side and templates only, no schema change. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.43.1` — **Fix: long pop-up dialogs ran off the screen, so Save couldn't be reached.** Dialogs had no height limit and clipped whatever didn't fit, so a Schedule Day Template with many rows (and any other tall dialog that hadn't been patched one by one) pushed its footer, and the Save button, below the window with no way to scroll to it. Every dialog now fits the window: the title bar and the Cancel / Save footer stay put and the middle scrolls (a dialog without the standard body section scrolls as a whole). The ~25 dialogs that already capped their own height behave as before. CSS only. Redeploy: **main app** only.
- `3.43.0` — **Production Schedule PDF: the PM prints only on days someone is covering.** Since 3.35.0 every day's header on the schedule PDF carried a "PM on duty" strip, even though it was the show's own PM on nearly every day (and that PM is already in the header block). Now a day gets the strip only when it has a **covering PM** (the Day PM set on the Schedule / Labor tab) who isn't the show PM; it reads **Covering PM: Name · phone · email**. Days the show PM works print no strip, so the schedule is shorter. A saved PDF Designer label for the section still wins (Settings → PDF Designer → "Covering PM (per day)"). Shows with a show PM get a new schedule PDF version on their next export. The Sign-In Sheet is unchanged. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.42.0` — **Home timeline: lanes fold only when scrolled out of view, with a fold animation you can see.** **(1) No more clock-based folding.** The grey ✓ "day is over" fold (and its open / ✕ fold buttons) is gone. A lane collapses only when everything it draws (blocks and show time) has scrolled out of view above. Scroll back up and its blocks are right there. **(2) The animation.** Until now the lane snapped narrow in a single frame and then nudged sideways, which was easy to miss. If the computer has animations switched off (Windows: Accessibility → Visual effects → Animation effects; browsers report that as *reduce motion*), it was skipped entirely. A fold is now two clear steps, run with the browser's Web Animations API: the lane squeezes shut where it stands while its neighbours close in (0.3 s), then slides to the far right as a thin rail while the others glide over (0.5 s). Opening reverses it: the lane slides back to its own place at full width. With *reduce motion* on, lanes move straight to their new spot with a short fade instead of being silently skipped. Rails keep the lane's colour and an **↑** badge; hover for the show name and end time; click to scroll up to it. Client-side only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.41.0` — **Home timeline: the hatched "Wrapped" column is gone; finished lanes just collapse to the right.** A lane whose day is over (NOW past its last block) now folds exactly like a lane you've scrolled past: a thin rail at the far right with the show name running down it. The only difference is the badge: a grey **✓** when its day is over, a coloured **↑** when it's only scrolled past. No diagonal hatching on any folded lane. Click a ✓ rail to open that lane again (until you reload); click an ↑ rail to scroll up to it. Hover a rail for its name and end time. Client-side only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.40.0` — **Home timeline: folded lanes move to the far right.** A lane that folds (scrolled past, or wrapped for the day) now leaves its spot and slides to the right-hand end, after the busy lanes and the shows with nothing timed. The shows still in play close up together on the left. It slides back to its original place when it opens again (scroll back up, or click it). The lane that's moving rides above the others with a soft shadow while it slides; the rest glide over to make room. Lanes that are already folded when the page loads simply start at the right. No sliding with the OS *Reduce motion* setting. Client-side only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.39.0` — **Home timeline: compact lane headers, zoomed-out default, and finished overnight shows get out of the way.** **(1) Headers** were up to ~200 px tall: every badge, the venue, the PM, the contact buttons and the show time each took a line (or several, in a narrow lane). Each header is now three single lines (show name / badges + venue / PM + call & email + show time) plus the column labels, about 90 px. Anything too long for the lane ends in "…", and hovering shows the full text. *No crew* / *No schedule* moved into the column-label row ("SCHEDULE · no crew"). The ✕ that folds a finished-but-reopened lane is a small corner button. **(2) Default zoom** is 48 px per hour (was 72 desktop / 60 phones), so more of the day fits without scrolling. A zoom you picked with − / + is still remembered per browser (to get the new default, zoom out to it once). **(3) Overnight shows** (e.g. a concert whose load-out ended at 01:00): a lane that has wrapped AND whose blocks are above what's on screen is now the thin rail instead of the 132 px *Wrapped* column. The rail wins whenever a lane's day is out of view; the *Wrapped* column is only for finished lanes whose blocks are still on screen. Client-side only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.38.1` — **Fix: the Home timeline flickered open/closed while scrolling, and lanes didn't stay folded.** Folding a lane hides its header lines, so the header row got shorter and the whole grid moved up under the scroll position. The browser then nudged the scroll position to keep its place, which put the lane's last block back on screen, which unfolded the lane, which made the header taller again, and so on. That loop showed as the table rapidly opening and closing, and lanes never settled folded. Fixes: the header row is frozen at its all-open height for each draw; the timeline box no longer lets the browser re-anchor the scroll (`overflow-anchor: none`); a lane now folds once you're 20 minutes past its last block and opens as soon as that block is back on screen (a dead zone, so it can't flip at one exact point); and if the open grid needed a sideways scrollbar, the scrollbar stays while lanes fold (it appearing / vanishing also changed the box's height). Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.38.0` — **Home timeline: lanes fold out of the way as you scroll past them.** Scroll down the day and any show or event whose last block (or its performance / event start time) is above what's on screen slides shut to a thin rail (38 px desktop, 30 px phones) with the show name running down it and a coloured **↑** badge. The shows still running get the width. Scroll back up and it slides open again. Clicking the rail scrolls up to the lane's last block (which opens it). The 3.37.0 time-based fold stays: once NOW is past a lane's last block it becomes the slim **✓ Wrapped** column. That one's click still opens/folds it in place. A lane now also counts its performance / event start time as part of its day, so it never folds while its show time is still ahead. Folds animate (width slide + fade), honour *Reduce motion*, and never change the vertical scroll position. Client-side only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.37.0` — **Home timeline: finished shows fold away.** Once everything a lane draws has ended (the NOW line is past its last block), the lane slides shut to a slim **✓ Wrapped 22:00** column: the width animates closed, its blocks fade out, and a check mark pops in, so the shows still running get the room. The header keeps the show name and venue with a **✓ Wrapped hh:mm** pill. Click the pill or the slim column to open the lane again (the pill becomes **✕ Fold**). Reopened lanes stay open until the page is reloaded. Lanes fold only against a real NOW (today, or yesterday's after-midnight hours), so browsing a past day shows every lane open. The All / Schedule / Crew filter decides what counts (on *Crew*, a show folds when its last shift ends). No animation with the OS *Reduce motion* setting. On phones the pill shows just the time. Client-side only. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.36.1` — **Home timeline: the show / event time line is labelled.** Each lane's dashed performance marker (teal for events, orange for shows) had no label and wasn't in the legend, so it read as a stray line across the grid. It now carries a small **PERF 19:30** / **EVENT 19:30** tag, drawn above any block it crosses (the line itself stays behind them), and the legend lists **Show / event time**. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.36.0` — **Home timeline is much narrower: slim schedule columns, quiet shows parked at the right, and a Schedule / Crew filter.** With several shows on, the day timeline ran far off the right edge of the screen. Three changes: **(1) Narrower lanes.** Production-schedule columns are now as narrow as the crew columns (112 px instead of 190 px; overlapping rows 84 px each instead of 128 px). Long descriptions wrap, and narrow, tall blocks run their label down the bar the way crew bars already did. A show with schedule rows but no crew (or crew but no schedule) no longer draws an empty sub-column; its header says *No crew* / *No schedule* instead. When there's spare room, busy lanes still widen to fill the screen, up to 640 px (was 1,100 px). **(2) Shows with nothing to draw move to the right.** A show or event with nothing timed in the current view becomes a single narrow lane at the right-hand end, after the Overhead & Project Crew lane. Its header (name, venue, PM, any rows without a time) is still there. **(3) Show filter: All · Schedule · Crew** in the toolbar. *Schedule* draws production-schedule rows only (Overhead lane hidden); *Crew* draws crew shifts only. Lanes left empty by the filter move to the right as in (2), and the time axis fits what's drawn. The choice is remembered per browser, like the venue chips and zoom. Example with six shows on one day: the grid went from 1,852 px to about 1,460 px wide (All), and about 1,210 px with Schedule or Crew. Client-side only: no API, schema or server change. Checked in desktop and mobile (`?site=mobile`). Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.35.1` — **Read-only accounts get honest view-only pages; a piano permission hole closed; no sideways scroll on narrow desktop windows.** **(1) View only:** a read-only account that also carries the Scheduler, Asset Manager or Piano Manager flag could open those pages but was shown every editor, and each save came back "Read-only access" (403); one normal session on the Labor Scheduler sent 74 refused saves. These pages now show a grey **VIEW ONLY** badge with every add / edit / delete / approve control removed, fields read-only (empty ones show "—") and the write functions turned into no-ops: Labor Scheduler, Shows Without Labor ("Open show ↗" instead of "Add labor ↗"), Skill Tracker (✎ becomes **View**), Overhead & Project Crew (projects and templates open with **View**), Archived Technicians, Settings → Contacts / Form Fields (advance + schedule fields, day templates) / Arts Groups / Job Positions / Technicians (presets, day templates and arts groups open with **View**), Asset Manager / Retired Assets / Asset DB Tools (browsing, the integrity scan and CSV exports still work), Asset Approvals (filters, paging, Open show and quote PDFs still work) and Piano Tuning (list, tuning details and the Vendors list still open). Searching and filtering stay live everywhere. Editors see no change. A read-only **admin** keeps editing wherever the server lets them; the Labor Scheduler, Shows Without Labor and Overhead pages are view-only for them too, because those pages' saves refuse every read-only account, admins included. **(2) Piano permission fix:** three piano write routes (edit a tuning, Pin unit, cancel request) checked only the Piano Manager flag, so a read-only piano manager could still change tunings by calling them directly. They now refuse read-only accounts (403, syslog `PIANO_TUNING_DENIED reason=readonly`); admins are unchanged. **(3) Smaller fixes:** Pay Rate Levels show their add / edit / delete controls only to admins (the routes were always admin-only); non-admin asset managers no longer see the admin-only Audit Log link on the Asset Manager; the Settings → Arts Groups table shows each group's primary contact again (it showed "—" for every group); on phones Asset Approvals' date and price boxes are wide enough to show their values ("10/31/202…" was cut off) and its line tables scroll sideways inside their card, and Job Positions stacks into one column; on desktop windows 900 px wide or narrower, the sticky page header no longer makes every page scroll 32 px sideways (its bleed now matches the column's 16 px padding). Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.35.0` — **A day-at-a-glance Home, #tags and Search, Tools menus, Day PM on the schedule and paperwork, and a browsable Add Asset dialog — plus a security review of all of it.** **(1) Home is a day timeline** (`/`): every show and event with anything on the chosen day gets a lane side by side on one top-to-bottom time axis — its production schedule rows as blocks (overlaps side by side) and one bar per crew shift (lunches hatched, dashed = not confirmed, red = unfilled), with a red **NOW** line across the page. Lane headers stay put and show the venue, Day n of N, badges, the day's PM (the covering PM when one is set) with call / email buttons, and performance times; Overhead & Project Crew get their own lane. Next-day times (`1+01:30`) and overnight shifts run past midnight, and anything still running from the day before shows at the top. Clicking a block opens that schedule row; a crew bar opens the show's labor. ‹ Today ›, a date picker (`?date=` bookmarks a day), venue chips, a test-show toggle and zoom; it refreshes itself every minute. **(2) The old board is now Shows** (`/shows`; `/dashboard` still redirects), between Home and My Shows; its Happening Today also counts load-in-only days and shows the covering PM. **(3) #tags:** type `#` and a word in almost any show text box (Advance text/notes, schedule rows and Venue & Tech info, labor notes and day notes, Post Show notes, comments, asset line notes, external rentals, piano notes, file descriptions). Tagged boxes get clickable chips, a **Tags** line sits under the show name, **Tags** (`/tags`) lists every tag, and a tag's page lists every place it's used — each line opens the show at that exact field, row or comment. Tags are read live from the text (nothing to maintain). **(4) Search** (sidebar, and a magnifier in the phone header) finds active and archived shows by name / venue / Arts Group / PM, optionally inside every show's text, by **PM** (show PM or a day's cover PM, or "Me"), **Edited by**, one or more **#tags**, venue, dates and status, and says why each show matched. **(5) Tools ▾ menus:** the Production Schedule's copy / pull / import / sort / template tools and the Labor Requests day tools (Apply preset, Clone to…, new **Sort by call time**, Delete Day) moved into one Tools menu per tab and per day; "+ Add Row" / "+ Add Request" stay as buttons. Read-only accounts get no menus. **(6) Day PM on the Production Schedule:** each dated day has a Day PM bar with that PM's title, phone and email — the same setting as the Labor tab's Day PM, kept in step live. The PM on duty now prints in each day's header on the **Production Schedule PDF** (Settings → PDF Designer → "PM on Duty (per day)" to hide or relabel it) and on the **Security Sign-In Sheet** (PDF strip + the tab), so the desk knows who to call. Shows with a PM get a new schedule PDF version on their next export. **(7) Add Asset dialog:** search stays first (ranked results; ↑↓ / Enter / Esc), and with an empty search it's a browser like the Asset Manager — Categories → Groups → Items → Details (photo, rate this show pays, live availability for its dates, units, "part of", a kit's contents and how many it can supply). One pane at a time on phones. Gear hidden from the picker stays hidden; a package is no longer treated as "Consumable — unlimited stock". **(8) Security / bug / memory review** of all of the above (34 reproduced findings, every fix re-attacked by a second reviewer), fixed here: stored XSS through labor times (labor times are now HH:MM or blank, enforced on the server for every writer and escaped everywhere) and through show names / barcodes in the Add Asset unit picker (also on the Approvals page); hidden asset-line notes no longer appear in tags or search; a huge tagged note can no longer stall the server or freeze a show page (tag pages, chips, the Tags list and strip are bounded); a long contact phone can't stall pages (tel:/mailto: links rebuilt identically on server and browser, Unicode-dash numbers dial correctly); Sort by call time is per day (a stale tab can't undo another day); Delete Day reports failures and clears the day's Day PM / notes; Day PM and day-notes saves can't overwrite each other; the Home timeline's styles no longer restyle the Dashboards reservation timeline; the PM catalog the picker loads no longer carries supplier fields; and smaller fixes (tag-page order, focus links, the timeline after sleep and past 06:00, contact edits reaching open schedules live). **(9) Fixes found along the way:** **public dashboard links** (`/d/<slug>`) show their widgets again to signed-out visitors (and to document viewers) instead of a blank page — view-only, without the app's menu and without internal asset details (costs, supplier contacts, storage); signed-in users see the same view-only dashboard in their usual menu. **Read-only accounts** no longer see edit controls the server refuses (Save, Show Mode, + Add Row, Tools menus, Labor inputs and Day PM, Post / comment Edit, Email, attach, New Show, Restore / Archive) — text in view-only fields can still be scrolled and copied and multi-select lists still open — and Restore / Mark as test show only for the roles allowed to use them. The **PDF Designer** live preview works again for Advance / Schedule / Post-Show (it 500'd) and never cuts an export version; **document viewers** no longer get background 403s (no bell for them; the sign-out warning and Mobile/Desktop switch now work for them), and the session-status check no longer extends a session by itself; an empty notification bell no longer shows "0"; the Assets tab, Sidebar Editor and Skill Tracker no longer scroll sideways on phones. **(10) Documentation:** every page's in-app help and the README User / Admin guides were checked page by page and brought up to date (new sections for Home, Shows, Search & Tags, Labor Overview, Skill Tracker, Overhead Crew, Combined Invoice, Approvals, DB Tools, Spot, Merge Shows, Navigation editor, PDF Designer, Snapshots and more). New indexes `idx_form_history_saved_by` and `idx_contacts_name_key` are created automatically on startup. Redeploy: **main app** only (`cd <app dir> && git pull && sudo systemctl restart 321theater`); the VPS gateway is unaffected.
- `3.34.1` — **Review fixes to 3.34.0's piano S/N pinning.** An adversarial review of 3.34.0 confirmed four problems, all fixed: **(1)** With several piano lines, a single-quantity line that *didn't* cover the tuning date was picked over the line that did, so the S/N could be reserved for the wrong week; the line covering the tuning date now always wins. **(2)** "Any unit" could fill in a unit pinned on the show but since retired, which made the request (and every later manager save of it) fail with "Pick the piano's unit"; retired units are skipped. **(3)** Clearing a unit with the Asset Manager's DB tools was immediately undone by the auto-pin while a tuning was open; DB-tools edits, deletes and merges no longer trigger it. **(4)** The Pin unit button locked the show before the asset lines, the reverse of every other path, which could deadlock against a simultaneous save; it no longer takes that lock. Redeploy: **main app** only.
- `3.34.0` — **Piano tunings carry their S/N onto the show's Assets reservation — reliably.** Tunings kept showing "⚠ unit not pinned on Assets tab" because the 3.20.1 auto-pin only ran when a tuning was saved, only when the show held exactly one unpinned single-quantity line of that model, and failed silently otherwise. Now: **(1)** *Every* gear change on a show (piano added on the Assets tab after the request, a line edited or removed, an external rental…) pins each open tuning's unit onto a matching unpinned line, so a piano booked later picks up the S/N at once. **(2)** Several unpinned lines of the model → the one whose rental dates cover the tuning (else the oldest) takes the unit; a quantity-N line is split into N-1 unchanged plus one line naming the unit (same dates, price, rate card, notes — count and total unchanged). **(3)** A request left at "Any unit" names the unit when only one can be meant (the one unit of that model already pinned on the show, else the model's only unit), in the request form and on the server — so the S/N reaches the request, its schedule row and the booking it adds. **(4)** Older requests: a **Pin unit** button beside the warning (show page Piano Tuning panel and the Piano Tuning list) does it now, or says exactly why it can't (model doesn't allow unit selection, unit booked on another show for those dates, only booked inside a system/package, every line already names another unit…; syslog `PIANO_UNIT_PIN_REFUSED reason=…`). The show page also gets **Add to Assets** beside "⚠ not on Assets tab" for a request whose booking didn't go through. Pinning still follows the pinned-add rules (unit bookable, no double-booking) and, as before, an approved show goes back for asset re-approval when its piano line gains a unit. Redeploy: **main app** only.
- `3.33.0` — **Devices per user (browser / OS / screen) for troubleshooting; wide tables scroll on phones.** **Devices:** every signed-in page now reports its browser once per browser per 6 hours (`POST /api/client-info`: screen size, window size, pixel ratio, touch, language, time zone; the server adds the User-Agent and parses it into browser + version, OS + version and phone / tablet / desktop). One row per user × browser × screen in the new `user_clients` table (auto-created; rows age out after 180 days of no use). Settings → Users → **Devices** shows them newest first with first/last seen and visit counts; hover a row for the raw user-agent string. Document viewers are recorded too. **Phones:** several pages with wide tables — Labor Overview, the Labor Scheduler's day blocks, the show page's Labor Requests days, Overhead crew — were cut off at the right edge with no way to reach the rest, because their cards clip their contents and a `width: 100%` table either squeezed every column to a word per line or overflowed into the clipped area. On phones those tables now keep their natural width inside a sideways-scrolling box (`_initMobileTableScroll` in app.js wraps any table that overflows its card, or lets a table that already sits in a scroll box stop squeezing), and the scheduler's day header wraps instead of running off the edge. **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`).
- `3.32.3` — **Third review round on the live schedule editor: row order follows everyone, added rows never undo a drag, and a few edge cases.** Found by the second adversarial review (its finder ran before the account's usage limit cut off the verifiers, so each was confirmed by hand): **(1)** Editing a start time runs the auto-sort, which flagged the day as "reordered here" even when nothing moved — from then on that tab stopped following other people's drags on that day and its next unrelated save put the old order back. The flag is now dropped whenever the day's order matches what's saved. **(2)** Adding a row sent the whole day's order, so a tab holding a new (or edited) row undid a drag someone else had just saved. New rows are now *placed* (after the row listed before them) and the saved order is kept; a tab also adopts the saved order even when it just received someone's new row. **(3)** After a lost save response, the re-sync matched a new row by its *current* text, so typing after the send still produced a duplicate; it now matches what was actually sent, and a gateway error page (no JSON) is treated as a possibly-committed save too. **(4)** When the first performance date was added while someone was typing in a row of a date-less show, the re-baseline used the unsaved text and the edit never saved; only the day part is rewritten now. **(5)** A value parked for a focused row/field was still applied after the server had changed back, leaving a phantom value; parked values are dropped when the server returns to the baseline. **(6)** Declining "save it empty?" after blanking (not removing) a row's cells didn't restore the text and the next edit erased it; the text comes back. **(7)** A restore checked the previewed state before taking the show lock, so a save committing in that gap could be overwritten; the lock is taken first. **(8)** Restoring from a page with unsaved edits always failed once (its own flush changed the state); the token is re-read after the flush. 62 server-side checks; browser scenarios for the stale-flag and added-row cases. **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`).
- `3.32.2` — **Second review round on the live-editing work: cell-level schedule edits, focused rows catch up, saves never double, and more.** A 138-agent adversarial review of the branch (every finding independently re-verified) turned up these, all fixed and covered by tests: **Schedule — same row, different cells:** two people editing different cells of one row no longer overwrite each other; a row save writes only the cells that changed, and incoming changes merge cell by cell around your edits (previously the later save won the whole row). **Focused row / field:** a row or field you were sitting in (cursor there, nothing typed) stopped receiving other people's changes and would later put your stale copy back; it now catches up the moment you leave it, and the live poll keeps re-delivering until it has. Same for Post-Show notes and Advance fields. **Rows on a new day:** rows someone adds on a day your page hadn't built yet arrive as soon as the day appears. **Saves never overlap:** queued autosaves run one after another (a slow save plus the 30 s safety net could post a new row twice); after a lost response the page re-adopts rows the server did create instead of inserting them again. **Row order:** a day's order is only sent when you reordered it, so an unrelated save can't undo someone else's drag. **Declined clear:** answering No to "save it empty?" now brings the rows back and never deletes them on the next edit. **Restore:** bound to the exact state you previewed (a save in between → the preview refreshes instead of being overwritten); unchanged rows keep their ids so a live tab editing one doesn't duplicate it; your own unsaved edits are flushed first; an Advance restore no longer writes the show's date/time over the Performances panel; Post-Show restore and versions leave the billing toggle and settlement marker alone; old versions are validated like a save. **Labor:** picking a technician for a row whose saved name no longer matches a current technician is saved (it was silently dropped); an edit to a request someone deleted says so. **Sign-In:** a merge that would exceed the 500-name cap says so instead of dropping names. **Limits:** 2,000 schedule rows per show, 300 fields per save, dark-day flags only on the show's own days; the Post-Show Notes PDF prints the same days as the schedule PDF (no dark / off-date rows); off-date days sort after the real days so Day 1 is always a real day; the History list reads a summary stored at save time instead of diffing 100 versions per open (`form_history.summary_json`, auto-migrates); the 3 s schedule poll is one SQL digest unless something changed; the import dialog's search shows the latest query and its dialogs don't trip the unsaved-changes guard; input cells cap at the server's limits. 61 server-side checks, two-browser tests (including a focused-row test and the declined clear), desktop + mobile, memory soak flat. **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`).
- `3.32.1` — **Security-review fixes to 3.32.0.** A fresh-eyes review of the branch found five things, all fixed: **(1)** History grouped a person's saves within 10 minutes by *how much* content they held, so a save that replaced or removed something while adding at least as much (Import → Replace, delete-one-add-one in the same pause, retyping a field) could overwrite the previous version in place — the opposite of the "stays in History" promise. A save is now grouped into the previous version only when it purely adds (new rows, filled fields, text that continues what was there); anything removed or replaced always starts a new version, and the 10-minute window is anchored to the version's first save instead of sliding. The save right after an Import is labelled ("Imported 12 rows from …"). **(2)** The schedule save accepted any number of arbitrary Venue & Tech keys; only this install's configured fields, `security_email` and valid `dark_day:<date>` flags are written now, and the per-day order list, legacy row list and sign-in `base` list are capped like the row list. **(3)** A date-shaped string that isn't a date (`2026-13-45`) was stored and then rendered on no day at all — refused with 400. **(4)** Editing a row id that belongs to another show, or a piano row, re-created it as an editable row in your show; now only a row that no longer exists anywhere is re-created. **(5)** Two people adding the same name to the Sign-In Sheet at the same time produced it twice. 45 server-side checks now cover all of this. **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`).
- `3.32.0` — **Every show tab is now multi-user live, the way the Advance Sheet was meant to be — and two more silent-overwrite bugs are fixed.** Until now only the Advance Sheet merged other people's edits as you worked; the Production Schedule, Post-Show Notes, Labor Requests and Sign-In Sheet each saved a whole copy of what that page had loaded, so a second person (or your own second tab) could put old values back over newer ones with no warning. **Production Schedule:** saves are row by row. Each row has an id; a save sends only the rows you added, changed or deleted (and the order of a day you reordered), so two people editing different rows both keep their work, and a stale tab can't delete or revert a row it never touched. Every 3 s the tab pulls the saved rows and Venue & Tech fields and merges them into anything you have no unsaved edit in — other people's rows appear (amber flash), their deletions vanish, and a row someone deletes while you're editing it is re-created from your edit rather than lost. This replaces 3.30.0's "refuse the stale tab" check and 3.31.0's "reload" warning; both are gone, nothing is ever refused except emptying the whole schedule, which still asks. **Advance Sheet:** saves post only the fields you changed (they used to post every field, so a stale tab re-wrote all of them) and the 2 s sync no longer skips edits by whoever saved last — which also means your own second tab finally receives your edits — and reaches 10 s back so a save committing mid-poll can't be missed; a page opened on an empty form now gets the first field someone else types. **Post-Show Notes:** changed-fields-only saves plus a 3 s live merge like the schedule. **Labor Requests (bug):** every save from the show page — any row edit, Save All, re-dating a day — wrote all of the row's columns including `notes`, which the show page doesn't have, so it blanked the Labor Scheduler's notes on that row every time; Save All also re-wrote every row on the page over anyone else's newer times. Saves now send only the fields that changed from what the page loaded (a dropdown that can't show the saved value is not counted as a change). **Sign-In Sheet (bug):** the list was deleted and re-inserted on save, so a stale page's save dropped names someone else had just added; the page now sends the list it loaded, and the server applies only that editor's additions and removals on top of the current list (the message says when it merged). The "another user saved — reload" banner is kept only on tabs that don't merge live. Also tidied: one row builder and one time-normaliser in the schedule editor (there were five copies and two blur handlers), the whole-list save route folded into one helper that only pre-3.32.0 pages still hit. Verified with two browsers editing the same show at once on all three forms, 31 server-side checks (partial saves, merges, refusals, read-only and anonymous access), a 300-cycle memory soak (RSS flat) and a browser heap check of the polling loops. **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`); no schema change.
- `3.31.0` — **Dark days left off the printed schedule; a second tab is warned when its schedule goes stale.** **Dark day:** on a multi-day run, each day's Timeline header has a **Dark day — omit from print** checkbox. A dark day is dimmed with a **· DARK** tab marker (and a note if it still has rows), and the production schedule PDF leaves that day out instead of printing an empty header. The remaining days keep their Day numbers so the gap shows, and the header reads e.g. "7 days (1 dark)". It's saved as a schedule field (`schedule_meta` `dark_day:<date>`), so it goes through the same checked autosave and shows in History as "Dark day 4/2". With no dark days the PDF is unchanged. **Two tabs, same person:** the "another user saved" notice ignores your own saves on purpose, so a second tab of the same person was never warned and, before 3.30.0, could overwrite the first tab's schedule. 3.30.0's revision check already refuses that save; now the Schedule tab's 15 s heartbeat also returns the schedule revision, and a tab whose copy went stale (another person *or* your other tab) shows **This production schedule was changed somewhere else — Reload** before anything is typed. **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`); no schema change.
- `3.30.0` — **Production schedules can't silently clear themselves anymore; History says what changed; import a schedule from another show; save a day as a template; after-midnight times stay on their show day; Modules + God Mode reorganized in Settings.** Two "schedule emptied itself" reports were traced to two real bugs. **(1) Rows on a date that left the show's range were deleted.** The editor renders one timeline per performance date / load-in → load-out day and autosave posts back only what it rendered. When a load-in/load-out or performance date changed (a year typo on load-in moved *every* day), rows saved on the old dates were invisible and the next autosave of the Schedule tab — even a Venue & Tech field edit or the 30 s safety-net save — deleted them for good. Such rows now show on a red **⚠ OFF-DATE** day tab with a note, until someone copies them to a real day or deletes them (they don't print on the PDF). A legacy row tied to a deleted performance lands on the first day instead of vanishing. **(2) A stale tab overwrote everyone.** A save replaced the whole schedule with whatever that tab had, so a page opened before someone else built the schedule wiped their work on its next keystroke. Each page now carries a revision of the rows it loaded; a row save against an older revision is refused (409, `SCHEDULE_SAVE_CONFLICT` in syslog) and the page shows **Your schedule changes were NOT saved** with Reload / View history / Keep mine. **Also:** rows are posted only when they actually changed and Venue & Tech fields only when edited (so a meta edit or a no-op save can't rewrite them, and no-op saves no longer stamp "last saved"); emptying the schedule asks first and the server refuses an un-confirmed clear (`SCHEDULE_CLEAR_REFUSED`); saves never overlap; every schedule save logs `rows=N was=M`. **History (Advance, Schedule, Post-Show):** autosaves used to record a version every 1.5 s, so the 50 kept versions covered minutes and a good version could be pushed out right after a wipe. Identical saves record nothing, one person's edits within 10 minutes are grouped into one version, but a save that removes content always starts a new version, and 100 are kept. Each version shows who/when (local time — the old list showed a garbled date with no time) and a summary (+3 rows · −1 removed · 2 edited / fields changed); big removals are flagged red. **Changes** expands exactly what that version changed, **View** shows it day by day, and **Restore…** first shows what restoring would change *now* (replacing the raw-JSON conflict dialog), then records the restore as its own version (`form_history.note`). Fixed: version previews inserted saved text as HTML (stored XSS), and restoring an Advance version didn't put back the show's name/date/venue/load-in/out columns. **New:** Schedule tab → **⇩ Import from another show…** (search shows, map their days onto this show's days, add or replace) and **☆ Save day as template…** (content admins; same name replaces that template). Both work in the editor like Apply template, so the normal checked autosave writes them. **Next-day times on a show day:** an after-midnight item that still belongs to the show day (e.g. load-out at 00:30 after a 3/1 show) is typed `1+00:30` in the Start/End cell (`+0030` and `24:30` are turned into that). It sorts after 23:59 instead of jumping to the top, and the schedule PDF, Post-Show Notes PDF and on-screen reference table print it with the real date — `3/2 00:30` — with no extra schedule day. A tip sits on the Schedule toolbar. **Settings:** God Mode is now a top-level tab beside Audit Log (Audit Log links to it), and **Modules** is a top-level tab: each module's on/off switch plus **Open settings →** to its own page (Piano Tuning, Spot Sound Levels, and Prism Sync, which moved out of the top row); those pages link back to Modules. Schema: `form_history.note` (auto-migrates). **Redeploy: main app only** (`cd <app dir> && git pull && sudo systemctl restart 321theater`); no gateway change.
- `3.29.0` — **Security sweep: stored-XSS paths to admin closed, reset links can't be pointed at another host, demotions take effect at once.** A full audit of the app, the gateway and the network flows found these, all fixed here: **(1) Password-reset link poisoning (high).** Reset, email-confirm and registration-review links were built from the request's `Host` header, so anyone on the LAN could post `/forgot-password` for `admin` with `Host: evil.example` and the real SMTP server mailed a genuine reset link to evil.example. Emailed links now use Settings' public base URL; without it they use the request's address only when it's an IP, localhost, a gateway request, or a name in the new `.env` key `ALLOWED_HOSTS`. Otherwise no reset mail is sent and `PASSWORD_RESET_NO_URL` is logged. **(2) Uploads served as HTML (high).** Attachments and asset photos were served with whatever Content-Type the uploader's browser claimed, inline, so an `.html` or `.svg` upload ran script as whoever opened it (any editor → admin). Downloads are inline now only for an allowlist of safe types (PDF, raster images, plain text/CSV, common audio/video); anything else downloads as `application/octet-stream`. Asset photos must be PNG/JPEG/GIF/WebP/BMP. Archived attachments no longer download from the show route (File Manager only, as intended). **(3) Stored XSS into admin pages (high).** Registration display name/email/username (pre-auth, shown in Settings → Registrations), show names and file names (Settings → Files), God Mode users/sessions, the @mention dropdown (a quote in a display name broke out of `onclick`), the PDF-form button label, and site-message titles are all escaped now. `/register` also rejects `<`/`>` in display names and malformed emails, and a junk `captcha_score` no longer 500s. **(4) HTML sanitizer bypass.** `java&#9;script:` slipped past the link check; links are now limited to http(s), mailto and relative URLs, judged with control characters removed. Site-message HTML is re-sanitized when served (login page and banners), since `site_messages` is shared with sister apps. **(5) pdf.js CVE-2024-4367.** Both PDF viewers open documents with `isEvalSupported: false`. **(6) Demotion and "view as".** Changing a user's role or any permission flag now ends their sessions immediately (your own edit re-reads your role instead). View-as can no longer restore an admin role the database no longer grants: the reset re-reads the user from the database, and the 5-minute refresh ends a preview whose real role isn't admin. **(7) Password change / reset** signs the account out everywhere else. **(8) Read-only accounts** can't write through the scheduler / asset-manager / content-admin / piano-manager / staff routes even with those flags set, can't email PDFs to the distribution list, and can't publish a public dashboard. **(9) Secrets and data.** The SMTP password is write-only (blank keeps it; the test reuses it only for the saved host and user). `/api/crew-members` gives pay rates and training notes only to schedulers. Pending-registrations JSON no longer includes password hashes or confirm tokens. A pasted logo must be a `data:image/…` URI, since a URL there was fetched by WeasyPrint from the server. **(10) Hardening.** `LOGIN_FAIL ip=… user=…` is logged on every failed sign-in, so fail2ban can see guessing. Gateway codes are capped at 10 per email per 24 h, which limits guessing to 50 per day per address. The gateway's rate bucket can no longer be flushed by an attacker with many addresses. A non-ASCII gateway secret header gets the 404, not a 500. Requests are capped at 512 MB (`MAX_CONTENT_LENGTH`). Baseline CSP `object-src 'none'; base-uri 'self'; frame-ancestors 'self'` is sent. pg_dump backups are written 0600 and `install.sh` makes `backups/` owner-only. The unit gets `UMask=0027` + `PrivateTmp`. Dependency floors are raised past known CVEs (Flask 3.1, Werkzeug 3.1, gunicorn 23, Pillow 10.3); re-run `install.sh` to pick them up. **Redeploy: main app** (`cd <app dir> && git pull && sudo bash install.sh` for the new dependency floors, unit settings and backup permissions, or at least `git pull && sudo systemctl restart 321theater`). **VPS gateway** (rate-bucket change in `gateway_app.py`): `cd /opt/321gateway-src && git pull && sudo bash gateway/install.sh`.
- `3.28.0` — **The VPS gateway's Caddy can be shared with other apps (glow.lighting): 321T's site moves to its own file, `/etc/caddy/sites.d/321theater.caddy`.** glow.lighting (PhoneLight, same team) needs its own public site, `https://glow.lighting`, on cyclorama, and only one program can own ports 80/443. Caddy serves both side by side; the problem was `gateway/install.sh`, which treated the whole `/etc/caddy/Caddyfile` as 321T's: `--rewrite-caddy` (or a Caddyfile without `dpc.321.theater`) regenerated the whole file and deleted any other app's site. **New convention (both apps):** the main Caddyfile holds only global options plus `import /etc/caddy/sites.d/*.caddy`; each app writes only its own file in `sites.d/`. **What install.sh does now:** (1) on the first run it moves the `dpc.321.theater { … }` block out of the main Caddyfile into `sites.d/321theater.caddy` word for word (hand edits survive; braces inside comments are ignored), drops the old template's header comment, keeps everything else in the main file, and adds the `import` line (after a global options block, if there is one). (2) A normal re-run leaves `321theater.caddy` alone; `--rewrite-caddy` regenerates only that file, never the main Caddyfile or another app's file. (3) It validates the **whole** config (every app's site) before reloading; if Caddy rejects it, both files are put back exactly, nothing is reloaded, and copies are kept. Backups are kept only when a run had to roll back (no more `Caddyfile.bak.*` on every rewrite). Debian's stock welcome-page Caddyfile is replaced on a fresh VPS. Nothing about how dpc.321.theater behaves changes: same block, upstreams, edge rules, offline page and certificate. Verified with Caddy 2.6.2 (Debian 12's): today's VPS layout with glow.lighting installed beside it (block moved byte-for-byte; Caddy serves dpc.321.theater, glow.lighting, www.glow.lighting), re-run (no file changes), `--rewrite-caddy` with two servers (only `321theater.caddy` regenerated, health-checked block), a template Caddy rejects (files restored, no reload), a fresh Debian VPS, no Caddyfile at all, and a Caddyfile with a global options block. **Shared now:** `systemctl stop caddy` (the emergency off switch) takes glow.lighting offline too; to take only 321T off, `systemctl stop 321gateway` (visitors get the branded offline page). Debian's Caddy 2.6 closes open WebSockets on every reload; 321T doesn't use them but glow's phones do, so avoid reloading Caddy during a glow show. Deploy: **VPS gateway only** (`cd /opt/321gateway-src && git pull && sudo bash gateway/install.sh`, no `--rewrite-caddy` needed); the app server is unaffected.
- `3.27.1` — **Fix: the Post-Show Notes PDF now uses the venue's paperwork colors.** It was the one venue paperwork never connected to Settings → Branding & Paperwork → Venue Branding: its header rule, section bars (*Post-Show Notes*, *Sound Levels*, *Production Schedule Timeline*), table header rows and info bar were hard-coded black and grey, while the Final Invoice and the rest of the paperwork picked up the venue's colors. They now use the venue's primary color (text on the bars follows its *Banner text* setting), with the info bar in the matching light tint. Venues with no colors set print exactly as before (byte-identical output, so earlier exports are still reused); a venue with colors gets a new Post-Show Notes version on its next export. Deploy: main app only.
- `3.27.0` — **Spot sound levels: link dB meters to venues, and each performance's levels land in Post Show notes + Files automatically.** New optional module **Spot Sound Levels** (Settings → System → Modules, off by default) talks to the Spot server over its API v1 (`docs/API.md` in the Spot repo). **Settings → Spot Sound Levels** (admin): Spot URL, API key (write-only — never sent back to a browser; blank keeps it, *Clear stored key* removes it), venue timezone, **Test Connection**, and automation settings: pull automatically, file Spot's PDF under the show's Files, take the end time from the production schedule, detect the actual curtain up/down (± search window, minimum dB step), grace period after the end, default show length, days to catch up, and max attempts. **Venue Sensors:** *Load sensors from Spot* lists Spot's monitors (unit, location, latest reading). Tick the ones that belong to each venue, and optionally ★ the one whose levels decide the curtain times; venues match the show's venue ignoring case and extra spaces. **Window:** start = each performance's date + time from the advance form (a show with no performance rows uses its show date/time); end = the end of the production-schedule row on that day that starts at the performance time, else start + the default length (past midnight rolls to the next day). **Automatic pull:** every 5 minutes the cluster **primary only** (`am_i_leader()`; a TEST_MODE server never pulls) asks Spot for `/stats` and `/report.pdf` for every performance that ended more than the grace period ago (plus the detection window when detection is on). Each performance is claimed in `spot_captures` before it's fetched, so a manual pull on another server or a leader change can't fetch it twice. A pulled performance isn't pulled again unless its window or sensors change (then it re-pulls and the earlier PDF is archived, never deleted). Failures retry with back-off (5, 10, 20… min) up to the attempt limit; test/demo shows are skipped. **Where it shows:** the show's **Post Show** tab gets a **Sound Levels (Spot)** section (per performance: window, status, Leq / Max / L10 / L50 / L90 / Avg / time of max per sensor, link to the Spot PDF, *Pull now* / *Re-pull* for editors after the show ends, one per minute); the **Post-Show Notes PDF** gets a *Sound Levels (Spot)* section (movable/hideable in the PDF Designer). Post-show PDFs for shows without Spot data stay byte-identical, so earlier exports are still reused. Spot's PDF is filed as an ordinary show file through the same S3/DB storage path as uploads (`_store_show_attachment`, now shared with the upload route; archiving via the shared `_archive_show_attachment`). Settings → Spot also lists every performance in the window with its state (due / waiting / pulled / failed…) with *Pull now*, *Pull Due Now* for the whole queue, and the last 50 pulls with Spot's error text (error detail is admin-only; show users see a generic message). **Security:** all Spot calls are server-side, http(s) only, no env proxy, no redirects followed (the key never follows a 3xx), and responses are size-capped; a connection test against an unsaved URL needs the key typed again, so the stored key can only go to the saved Spot URL; there is no inbound callback endpoint (pull, not Spot's push). New tables `spot_venue_monitors`, `spot_captures` (moved by show merge, restorable per show in DB Snapshots); syslog `SPOT_CAPTURE`, `SPOT_CAPTURE_FAILED`, `SPOT_JOB`, `SPOT_SETTINGS_SAVE`, `SPOT_MAPPING_SAVE`. Spot side: create an API key in Spot → Setup → API keys; nothing else to configure there. Deploy: main app only (tables are created on restart).
- `3.26.0` — **Labor Overview opens on today, and keeps yesterday on top until its overnight shift is over.** The page used to open on the Monday–Sunday week, so by the weekend you scrolled past several finished days to find today. It now opens on a rolling 7 days that starts on the *active day*: today, or yesterday while any shift worked yesterday runs past midnight and hasn't ended yet (e.g. a call ending at 2:00 AM keeps yesterday at the top until 2:00 AM; overnight = Wrap at or before Call, the same rule the billing math uses). Today's block is outlined and tagged **Today**. **← Prev Week / Next Week →** still step 7 days from whatever is showing (`?from=<date>`), **Today** returns to the default view, and **Jump to** still shows the Monday–Sunday week holding the picked date (`?start=<date>`, as before). Redeploy: main app only.
- `3.25.1` — **Archived technicians get their own page and no longer show in the technician list or the Skill Tracker.** In 3.25.0 archived technicians stayed in Settings → Technicians (behind *Show archived*) and in the Skill Tracker (behind an *Active / Archived / All* filter). Both now list active technicians only, and the Skill Tracker is back to how it was before 3.25.0. Settings → Technicians has an **Archived technicians (N)** button that opens the new **Archived Technicians** page (`/settings/technicians/archived`, same access as managing technicians). It shows one card per archived technician: rate level, the date they were archived, their skills (in-training ones marked), training notes, and their work history (shows worked, overhead shifts, first and last date). Each card has **Restore**, **Work history** (opens Reports → Labor Lines filtered to that technician, all dates; Reports now accepts `?tech=<id>`) and, only for someone who never worked a shift, **Delete**. Active rows in Settings keep **Archive**, plus **×** for deleting a mistaken entry (refused for anyone with shifts, as in 3.25.0). Nothing else changed: archived technicians still show by name on past shifts, stay out of the scheduling pickers, and stay in Reports. No schema change. Deploy: main app only.
- `3.25.0` — **Technicians are archived, not deleted; a deleted user's show comments are kept.** **Technicians:** removing a technician (Settings → Technicians) used to delete them for good. Their skill qualifications went with them, and every past shift still pointed at the missing technician, so "Scheduled" / "Worked by" went blank on old shows, in the Labor reports and on the paperwork, and Reports could no longer filter by that person. The **×** is now **Archive**. An archived technician leaves the scheduling pickers (show Labor tab, Labor Scheduler, Overhead Crew) and the active lists, but keeps their skills and training notes, still shows by name on every shift they worked, and stays in Reports (labelled *(archived)* in the technician filter and the Labor tab). **Restore** brings them back. Settings → Technicians hides them behind *Show archived (N)*. The Skill Tracker gets an *Active / Archived / All* filter, and an archived technician's qualifications show read-only there. The skills-coverage dashboard counts active technicians only. Archived technicians can't be newly scheduled (server-side too, a 409 with how to restore them). A line that already names one keeps them, shown as *Name (archived)*, and Post-Show *Worked by* still lists them under an *Archived* group, because settling a past show may need them. **Delete** (on an archived row) is now only for a technician who never appears on any labor line (e.g. a typo); anyone with work history gets a 409 telling you to archive instead. Audit `CREW_MEMBER_ARCHIVE` / `CREW_MEMBER_RESTORE` (both undoable), syslog `TECHNICIAN_ARCHIVE` / `TECHNICIAN_RESTORE` / `TECHNICIAN_DELETE_REFUSED`. **Recovering earlier deletions:** on upgrade, each technician deleted before this version who still appears on a labor line comes back once as an archived technician, with the name and rate level from the deletion's audit record, or as *Removed technician #id* if there's no record (rename it in Settings). Their qualifications were deleted at the time and can't be recovered. **Users:** deleting a user also deleted every comment they had left on any show. Comments now outlive the account: each one stores its author's name (`show_comments.author_name`, filled in once for existing comments), and deleting the user keeps the comment under that name. The comment's link to the user is now `ON DELETE SET NULL` instead of `CASCADE` (swapped once on startup), so a user deleted by a sister app sharing the directory doesn't take comments with it either. Everything else already survived a user or contact deletion: shows are never deleted with a user, and the PM / cover PM / contact fields on shows store names as text, so archived shows and reports still show them. **Lock** stays the non-destructive way to remove someone's access. New columns `crew_members.is_archived / archived_at`, `show_comments.author_name` (applied on restart). Deploy: main app only.
- `3.24.0` — **"Show Start / Show End" is now the Engagement: First Call → Final Out, and it comes first on the Advance Sheet.** People read *Show Start / Show End* as the performance. It is really the whole time the production is in the building, from the first billed call or shift through the end of load-out. The advance section is now **ENGAGEMENT** with **First Call date/time** and **Final Out date/time**, and it sits *above* Show Dates & Times. It is set first, and the performances fall inside it. The note under it says so. The same names now appear on the Production Schedule's read-only copy, the schedule PDF header, the Approvals page's show line and rental-date tooltips, the out-of-range banner (*…outside the engagement (First Call → Final Out)*), the rental-period error, the merge preview and the Help panel. Only the labels changed: the stored fields are still `load_in_*` / `load_out_*`, so nothing needs migrating. The timeline's *SHOW START* row (Pull time(s)), which marks the performance itself, is unchanged. The calendar's Load-In / Load-Out day chips are unchanged too. No schema change. Deploy: main app only.
- `3.23.3` — **Email now checks the mail server's certificate.** The SMTP connection (STARTTLS on 587 or SSL on 465, plus Settings → Email → *Send test*) was encrypted but never checked the server's certificate or host name. That is Python's default when no TLS context is passed. Anyone on the network path could have posed as the mail server and collected the SMTP password and every message, sign-in codes included. It now verifies against the server's CA bundle like a browser does (`_smtp_tls_context()`). Fastmail (`smtp.fastmail.com`) passes as is. The SMTP host must be the name on the server's certificate (not an IP address or an alias). A failed check sends nothing and shows up in Email Activity / Send Errors as *Mail server certificate not trusted* with what to fix. Direct delivery to recipients' MX servers (used only when no SMTP relay is configured) stays opportunistic on purpose, since port-25 servers often carry certificates that don't match their name. No schema change. Deploy: main app only.
- `3.23.2` — **Asset approval email no longer says "again".** The email sent to asset managers when gear changes on an approved show now reads *Assets need approval — <show>* (was *Assets need re-approval*), and its intro ends "…so it is waiting for asset approval." (the trailing "again" is gone). The subject line (*Show Waiting for Asset Approval*), the Added/Removed/Changed lists and the in-app bell are unchanged. Deploy: main app only.
- `3.23.1` — **Email send history is kept for good; you choose how long message content is kept.** The **Clear log** button (and its route) is gone from Settings → Email → Email Activity, so the send log (who got what, when, the result and why it failed) is never wiped. Only the stored message *content* (used for preview and resend) expires. Its period is now a picker in the panel's description: 30, 60 (default), 90 or 180 days, or 1 year (`email_body_retention_days`; audit `EMAIL_RETENTION_CHANGED` + syslog). Shortening it deletes older content at the next hourly housekeeping run; lengthening it can't bring back content that is already gone. The Email Send Errors panel's *Clear reviewed* still works. It only tidies that triage list, and those sends stay in the Email Activity history. Deploy: main app only.
- `3.23.0` — **Settings → Email: search the email log, see why a send failed, preview and resend.** **Email Activity** (formerly *Recent Email Activity*) gets a filter bar: search by recipient or subject, result (delivered / failed), type (Advance PDF, Production schedule PDF, Asset approval, Piano tuning, No-labor alert, Advance change alert, Account, Maintenance…), and a date range. Results page in 100s with **Load more**, and the count shows how many match. **Click any row** for its details: who it went to, when, type, show, who triggered it, and that address's history (*N emails logged · N failed · last delivered …*), with **All emails to this address** to filter the log to that recipient. A failed send now explains itself in plain English with what to do about it. Covered: address rejected / doesn't exist, mailbox full, rejected as spam or by policy, SMTP login failed, can't reach / timed out, TLS mismatch, direct delivery blocked, temporary failure, not set up, and suppressed on a test server. The raw server error and SMTP code are shown underneath. The failed rows in the list and the **Email Send Errors** panel show the short reason too. **Preview + resend:** the dialog shows the message exactly as it was sent (attachments listed), and **Resend** sends it again (same subject, body and attachments) to the original address or to corrected or extra addresses. The Send Errors panel has a **↻ Resend** button that lets you fix the address first. A resend is logged as a new row linked to the original (the dialog lists its resends), audited as `EMAIL_RESEND` and syslogged. To make this possible every send now keeps its message (new tables `email_messages` + `email_message_attachments`, attachments gzip'd) for **60 days**, then the hourly housekeeping removes the content and keeps the log row (app setting `email_body_retention_days`). Sign-in codes, password-reset and email-confirmation emails are **never** stored or resendable, because their content is a credential; the dialog tells you to have the person request a new one. Emails sent before this version have no stored content. **More accurate log:** when a mail server refused some recipients of a send but took the rest, every recipient used to be logged as delivered; now each refused address is logged failed with its own error and SMTP code. Account, piano tuning and asset approval emails are now tagged with a type and record who triggered them (they used to show no type and no user). New columns `email_outbox_log.message_id / smtp_code / show_id / resend_of` and `email_send_errors.message_id` (applied on restart); the new tables are inspect-only in DB Snapshots. Deploy: main app only.
- `3.22.1` — **Email header gets the stagelight logo; the coloured label bars are gone.** The sidebar's stagelight icon now sits beside the 3·2·1→THEATER wordmark in every system email's blue header. Outlook can't show SVG, so it is a small PNG (`static/img/email-logo.png`, rendered from the sidebar SVG at 3× for sharp phone screens). It travels inside the message as an embedded inline image, so it shows without Outlook's "download pictures" prompt; if the file were ever missing, the header simply goes without it. The red, orange, green and grey label bars under the header are replaced by one thin brand-orange rule on every email. The label (*Asset approval*, *Piano tuning*…) now sits in small orange caps above the title inside the card. The Added / Removed / Changed colour flags in change lists stay. Fonts stay Segoe UI / the system font: mail apps (Outlook desktop and Gmail especially) don't load the app's bundled Poppins. Deploy: main app only.
- `3.22.0` — **System emails are branded like the app, and the asset re-approval email says exactly what changed.** **Asset approval:** when gear on an approved show changes, the *Show Waiting for Asset Approval* email used to say only `Trigger: asset_added`. It now lists the changes since approval, colour-flagged: **Added** (green), **Removed** (red) and **Changed** (amber, e.g. *Steinway D · Unit 607504: dates Oct 27 – Oct 28 → Oct 26 – Oct 29, price $250.00 → $400.00*), covering asset lines (item, pinned unit, qty, dates, unit price, hidden) and external rentals (cost, PDF). It also shows the show's dates, venue and PM, who changed it, and when and by whom it was approved, with a **Review on Approvals** button and a link to the show's Assets tab. To make that possible, approving now stores the approved gear (`shows.assets_approval_lines`, JSON). Shows already approved when you upgrade get their current gear recorded as the approved set once, so their next change is listed too; revoking approval clears it. The *Show Assets Approved* email now includes a table of the approved gear with line amounts and a total. **Every system email** now uses one layout (`email_layout.py`): the sidebar-blue header with the 3·2·1→THEATER wordmark, a coloured label bar, a white card with a key-facts box, and an orange button. It is built from tables with inline styles and system fonts, with no images, so it renders the same in Outlook desktop, Outlook on the web and phone mail apps, with no horizontal scrolling at phone width; every message keeps a matching plain-text part. Content added along the way: **scheduled/sent PDFs** (advance, schedule, post-show) list show, date, venue and PM plus the attachment name and size (your custom body template is still the message; no app link, since these reach outside contacts); the **no-labor digest** is a table of show (linked), date, when and venue with a button to *Labor Scheduler → No labor*; **advance field-change alerts** show the show facts, who changed it, and a red *Was* and green *Now* (multi-select lists and checkboxes read as text, not JSON); **piano tuning** request, scheduled, cancellation-requested and will-go-ahead emails get show facts, readable dates and a button to the tuning or show; **account emails** (confirm email, new registration for admins, approved, declined, password reset) get proper buttons with the raw link as a fallback; the **sign-in access code** and **maintenance notices** keep their content in the new layout, and the **email test** in Settings shows a sample. Any email still sent as plain text (including a custom PDF-email body template) is wrapped in the same layout automatically. Links use Settings' public base URL (else the request's host) and are left out when neither is known. New column `shows.assets_approval_lines` (applied on restart). Deploy: main app only.
- `3.21.0` — **Piano Tuning: a "Seen / In progress" status, and the requested S/N now reaches the Assets tab.** **Seen / In progress:** a new status between *Requested* and *Scheduled* so the requester knows the piano tuning manager has seen the request and is working on it, even before anything is booked. On the Piano Tuning list a requested tuning gets a **Mark seen** button (next to *Mark scheduled*, which now also shows on seen tunings), and it is in the Manage dialog's Status list and the **Open** filter. The requester gets a bell notification (*Piano tuning request seen — in progress*) and the show page shows the blue *Seen / In progress* tag. A seen request still counts as open but drops off the nav badge, which now counts only unseen requests and cancellation requests. For the PM a seen request works like a requested one: they can still edit or cancel it until the manager sets a vendor, cost or paperwork, and their edits keep it *Seen*. Setting a tuning date still moves it to *Scheduled*. **S/N to Assets:** the request form only pinned the unit when it was adding the piano model to the show. If the model was already on the Assets tab, or the unit was picked or changed later (by the PM or in the manager's Manage dialog), the S/N never reached the Assets line, and the manager saw *⚠ unit not pinned on Assets tab*. Now every save of a tuning pins its unit on the show's Assets line for that model. That needs exactly one unpinned single-quantity line, a model that allows unit selection, and the unit not in maintenance or booked elsewhere for that line's dates; otherwise the warning stays for the asset manager. It only pins an existing line and never adds one; asset approval resets as for any line edit (audit ASSET_SHOW_EDIT `pinned_unit_id=…`, syslog `PIANO_UNIT_PINNED`). Tunings already showing the warning are fixed by opening them in **Manage** and pressing **Save**. A model that doesn't allow unit selection no longer shows the warning at all, since no line can name its unit. No schema change. Deploy: main app only.
- `3.20.1` — **Asset availability counts the busiest day, not every overlapping booking; the Approvals overbook override actually works.** **Availability:** an item's "in use" count for a rental window added up every line that overlapped any part of the window. Two units of a 2-unit projector booked on *different* days (one on the 27th, one on the 28th) read as 2 allocated / 0 available for a 26th–29th window, though a unit was free every day, so the add was refused. It now counts the highest number booked on any single day inside the window (the same peak-day rule the Asset Manager's overbooked scan already used), so that case shows 1 available and adds. This applies everywhere availability shows or is checked: the add dialogs' stock line, the Assets tab's OVERBOOKED flags, System/Package component checks and the server-side add/edit guards. A specific unit pinned on any day of the window still blocks that unit. **Override:** the Approvals page's add dialog showed the *Availability Override* warning but still sent a normal add, which the server refused ("Not enough units available"). Adding with the warning showing now asks for confirmation and sends an override, honoured only for admins / content admins / asset managers; it skips the count checks (not a pinned unit's double-booking), notes `availability_override=1` on the ASSET_ADDED_TO_SHOW audit entry and syslogs `ASSET_AVAILABILITY_OVERRIDE`. No schema change. Deploy: main app only.
- `3.20.0` — **Reports → Advance Fields: one advance form field across every show.** New Reports tab, available to everyone who can open Reports. Pick **any advance form field** (grouped by form section, e.g. *Runner needed?*), then use the usual **From / To dates**, **Venue**, **Arts Group** and **More filters** to list every show's answer: date, show, venue, Arts Group, the answer, and when it was last edited. Narrow the list with **Answer** (the field's own options plus anything shows have typed, each with its show count; a multi-select matches when the answer is one of its picks), **Answer contains** (any text), and **Shows**: *With an answer* (default), *All*, or *Not answered*, e.g. Runner needed? = Yes at Walt Disney Theater for November. An **Answers** table counts every answer given across the filtered shows. A yes/no left on "—" and an unticked checkbox count as not answered; an explicit "—" (N/A) on other dropdowns lists as *N/A*. Notes, piano tuning, PDF form and file upload fields aren't listed (they hold no answer). CSV and PDF work as on every tab, and the pick stays in the address (`?tab=advance&field=…&answer=…`) so a report can be bookmarked or shared. New endpoint `GET /api/reports/advance-field`; no schema change. Deploy: main app only.
- `3.19.3` — **Colour flags are back on the show cards (now with a Past colour), and the sign-in page matches the app.** **Show cards:** the 3.15.0 refresh removed the coloured left edge from the cards. It is back: a 3 px edge that brightens on hover, **orange** for shows and **teal** for events, on Home, My Shows and the Happening Today cards. **Past shows and events** (dates gone by, still on the board for the auto-archive grace days) now flag **slate grey**. Their existing **PAST** tag is restyled to the same slate, so it stands out instead of reading as plain grey text. Past wins over teal on a past event; its EVENT tag still says it's an event. Archived cards (the Archived page, under their usual dimming) flag orange or teal too; before, the Archived page didn't mark events at all. **Sign-in pages** (sign in, request an account, forgot password, forced password change): the page no longer paints its own background with an orange glow. It now shows the same grey and grain texture as every other page, and the form sits in one centred card with the cards' soft shadow and 14 px corners. The logo, name and an uppercase *Advance to stage in 3-2-1* tagline (as in the sidebar) sit above a hairline. *Request an Account* uses the accessible orange text colour in light mode. Fields, buttons and links work as before. Deploy: main app only.
- `3.19.2` — **The show page's "Security" tab is now called "Sign-In Sheet".** That's what it holds (the security desk's sign-in sheet), and "Security" read like a permissions page. The new name shows on the desktop tab bar, the phone tab strip, the Export & Files card's note and the tab's Help title. Only the label changed: links and bookmarks with `?tab=security` (and the old `/shows/<id>/security` redirect) still open it, and the module is still Settings → System → Modules → Security Sign-In Sheets. Deploy: main app only.
- `3.19.1` — **Roomier item editor; sidebar caret moves up by the logo.** **Asset Manager → item → Edit** was one narrow 480px column about 1,900px tall, with 10–11px all-caps labels. It is now a wider two-column dialog: **Details**, **Inventory & supplier**, **Options** and **Photo** on the left, **Standard pricing** and **Company rates** on the right. Labels are larger, in sentence case, and each option checkbox has a one-line explanation under it. Each company rate is its own small card (company + Remove, day/week rates, From/Through months). The title bar and the Retire / Cancel / Save bar stay put while the middle scrolls. It drops to one column in narrow windows and on phones. Nothing about what's saved changed. **Sidebar:** with the search gone, the collapse caret now sits in the logo row (under the logo on the icon rail), so the nav starts about 30px higher. Deploy: main app only.
- `3.19.0` — **Completed piano tunings go into the piano's service record; company rates get effective months and their own list; the sidebar search is gone.** **Piano service record:** marking a tuning **Completed** (the list's *Completed* button, the Manage dialog, or a house tuning added as completed) now adds a **Service** entry to that piano unit's log (Asset Manager → the unit → **Log** tab), dated the tuning date, e.g. *Piano tuning #42 — Nutcracker · Acme Piano · $185.00* (house tunings read *House: Maintenance*). The unit is the S/N the tuning names; at *Any unit* it is the one unit of that model pinned on the show, or the model's only unit. If it can't tell which piano was tuned, the Manage dialog says so (⚠ pick the unit and Save to log it); when it is logged, the dialog says which S/N's record holds it. The entry follows the tuning: changing the unit, date, vendor or cost later updates it, and re-opening or cancelling the tuning removes it. On upgrade, tunings already completed are logged once the same way. New column `asset_logs.piano_tuning_id`; syslog `PIANO_SERVICE_LOG action=added|updated|removed`. **Company rate periods:** each Performance Company rate on an asset (Asset Manager → item → Edit → Company Rates) now has optional **From** and **Through** months (blank = open-ended). A rate applies to show lines whose rental **starts** inside its period, so a contracted rate can be entered before it takes effect, and one company can have several periods on one item as long as they don't overlap (Save refuses overlaps and an end before the start). Adding or re-dating a line picks the period for its start date, the show page's and Approvals' add previews do the same, and *Re-price* on the Assets tab uses it too. Existing rates become open-ended, so nothing is re-priced by the upgrade. `asset_company_rates` is now keyed by a new `id` (the old item + company key is swapped once at startup) with `start_month` / `end_month`. **Company Rates list:** a new **Company Rates** button in the Asset Manager header lists every item with special company pricing (company, item, company vs standard rate, period and whether it is current, upcoming or expired), filterable by company, period status and text; click an item to open it, or **Edit** for its rates. **Download CSV** exports the filtered list (syslog `ASSET_COMPANY_RATES_EXPORT`). **Sidebar search removed:** the search box under the logo (and the phone tab bar's Search button, the **/** and **Ctrl+K** shortcuts, and its `/api/search` endpoint) is gone. Every page keeps its own search/filter. Deploy: main app only (the schema changes apply on restart).
- `3.18.5` — **Show cards get a small drop shadow.** Since the 3.15.0 refresh, the Shows board (show cards on Home, My Shows and Archived, the Happening Today cards and the Happening Today panel) was flat until hovered, while every other content panel (show-page sections, Settings panels, report cards) already had a soft shadow. The board now uses that same small shadow at rest, so all content surfaces match and the cards stand off the grain the way the sidebar does. Hover still lifts the card further with a bigger shadow. The shadow is easiest to see in light mode; in dark mode it is faint, and the lighter card colour and border do most of the work. Deploy: main app only.
- `3.18.4` — **Slightly bigger grain on the page background.** Following 3.18.3, the grain's specks are now a touch larger, so the texture reads as grain instead of a faint haze. The noise frequency went from 0.85 to 0.65 in both themes; strength stays at 10% dark / 7% light. Nothing else changed. Deploy: main app only.
- `3.18.3` — **A little more grain on the page background.** The fine monochrome grain behind the content (the one texture from the 3.15.0 refresh) was hard to see on most screens. It is now stronger: 10% in dark mode (was 6%) and 7% in light mode (was 4%, still multiplied). It is the same texture and size; only its strength changed. The sidebar blue still covers it, and cards, tables and dialogs are unchanged. Deploy: main app only.
- `3.18.2` — **Fix: the production schedule's piano tuning row now names the pinned piano (S/N).** A tuning left at *Any unit* showed only the model on the production schedule (e.g. "Piano Tuning — Steinway Model D"), even when the show's Assets tab had a specific unit pinned. Everyone reading the schedule couldn't tell which instrument was being tuned. The row now adds the S/N pinned for that model on the show ("Piano Tuning — Steinway Model D · S/N 607504"; several pinned units are listed, comma-separated). The schedule row updates itself when a unit is pinned, swapped or removed on the Assets tab. A tuning that names its own unit keeps showing that unit. The schedule tab and the schedule PDF both read the row, so both now show it. Deploy: main app only.
- `3.18.1` — **Piano Tuning moves up under Dashboards, and a slimmer sidebar footer.** **Navigation:** Piano Tuning isn't a setting, so it now sits in SYSTEM right under **Dashboards**, near the top, instead of in its own section at the bottom. A sidebar that was arranged in Settings → Navigation is moved once on the first start (keeping any custom label; the emptied Services section is dropped). After that, an admin's arrangement is never changed again. **Footer:** cut from seven rows to three. The *View site as* label is gone (the dropdown says "View site as…" itself). The name/role row and the four buttons are a bit tighter. Version, the TEST tag and the Mobile/Desktop site switch share one small line. The copyright/licence text moved into the version's tooltip (it is still on the sign-in page). The collapsed rail keeps its TEST INSTANCE tag. Deploy: main app only.
- `3.18.0` — **Reports → Item History, and House piano tunings.** **Item History** (new Reports tab, for asset report users): pick any item, such as a hazer, a piano or a projector, and see **every show that rented it**: show date, show, venue, Arts Group, item, unit, rental dates, quantity and line total, plus a By Arts Group summary and totals (shows, lines, units out, unit-days, revenue, last show). Pick a **group** to include every item under it (e.g. *Piano* → every Steinway and Yamaha), or narrow to **one unit** (S/N / barcode) to follow a specific instrument. Lines that booked a system or package containing the item are listed too, marked "in <system>". The usual date, venue, Arts Group and More filters still apply, and CSV and PDF work as on every tab. From **Assets → click an item**, the new *Every show that rented … →* button, or a click on one of its units, jumps straight here. The pick stays in the address (`?tab=items&item=…&unit=…`), so it can be bookmarked or shared. **House tunings** (Piano Tuning page → **+ Add House Tuning**): log a tuning that isn't for a show, such as maintenance, a rehearsal, a recording or a seasonal tuning. Each one has a piano (and unit), a purpose, date and start time, vendor, cost, status and notes. It is listed with a 🏠 House tag and can be managed, completed or cancelled like any tuning. Being show-less, it puts no row on any production schedule, no charge on any show and has no PM cancellation flow; paperwork upload is show-only, so note the invoice number in Manager notes. Its cost counts in **Reports → Piano Tuning** (by vendor, month and piano, and as *House — <purpose>* under By Arts Group) whenever no venue, Arts Group or More filter is set, and in each unit's tuning history. `piano_tunings.show_id` is now optional (NULL = house tuning), plus a new column `purpose`. Deploy: main app only.
- `3.17.0` — **Piano Tuning is now unit-aware (S/N), not just piano model.** A tuning can now name the exact instrument, not only the model. **Request / Manage dialogs:** after the piano, a **Unit (S/N)** dropdown lists that model's units (the unit's barcode is its S/N; retired units are left out, units in maintenance are marked). *Any unit* is still allowed. A new request defaults to the unit already pinned on the show's Assets tab. **Everywhere the piano is named** (the show's panel, the Piano Tuning list and its search, the production-schedule row, the external-rental charge on the Assets tab and invoices, emails, notifications, and Reports → Piano Tuning "By piano") it now reads e.g. *Steinway Model D · S/N 607504*, so tuning history is per instrument. **Booking:** when the PM's request books a piano that isn't on the show yet, it books that exact unit if the item allows unit selection (Asset Manager → the item's *Allow unit selection*). Otherwise it books from the pool. **Unit-aware warning:** besides "not on Assets tab", a tuning now warns ⚠ *unit not pinned on Assets tab* when the show books the model but not the unit the tuning names (a pool booking, or a different S/N). **Reports → Assets → item → units** shows each unit's **Piano tunings** count and **Last tuned** date (also in its PDF). Changing the model clears the unit; a stored unit that has since been retired is kept on its tuning. New column `piano_tunings.piano_asset_item_id`. Deploy: main app only.
- `3.16.2` — **A pinned unit shows up everywhere, and pinning one sends the show back for approval.** When a specific unit / barcode is picked for a line, it is now shown on every page and document that lists the gear, not only the show's Assets tab. That covers the **Approvals** page (a UNIT badge, like the Assets tab), the **Asset Estimate**, **Final Invoice** and **Combined Invoice** PDFs ("Unit 607504" under the item), the **advance PDF**'s rented-gear lines, the asset dashboards (the by-show table, and the reservation timeline bar plus its tooltip), and **Reports → Rental Lines** (a new Unit column, in the table, CSV and PDF). **Approval:** the approval snapshot didn't include which unit was pinned, so pinning or swapping a unit on an already-approved show never reset its approval, and the show never came back to the Approvals queue or notified the asset managers. The pinned unit is now part of what gets approved. Unpinned lines hash exactly as before, so existing approvals are untouched; a show that already had a pinned unit asks for approval once, on its next gear change. Deploy: main app only.
- `3.16.1` — **Fix: picking a specific unit / barcode when adding gear to a show.** Adding an item with a specific unit picked (e.g. *Steinway Model D → unit 607504*) always failed with "Selected unit does not belong to this asset type", even for the right unit. The Add dialog sent the item type's id as text, and the server compared it with the unit's numeric type id, so the two never matched. The server now converts the id to a number before any check (and the dialog sends a number), so pinned-unit bookings work again. Picking a unit from a different item is still refused. Deploy: main app only.
- `3.16.0` — **Piano Tuning is now a form field type you can place anywhere on the Advance Sheet.** Until now the Piano Tuning panel was forced in right after the Backline section. It is now the new **`piano_tuning`** field type (Settings → Form Fields → field type *piano_tuning*), so an admin can move it to any section and position, rename it (the field's label is the panel title) and give it help text. A show-when condition works too, for example showing it only when *PIANO TUNING NEEDED? = Yes*. The panel itself is unchanged: the show's tunings, **+ Request Tuning**, cancellation requests and the manager's link. It is screen only (never printed on the advance PDF, and no change alerts), shows nothing while the Piano Tuning module is off, and a form can have only one (adding a second is refused). **Upgrade:** on first start, one *PIANO TUNING* field is added at the end of the Backline section, where the panel used to sit, so nothing moves until you move it. This happens once per install: if you delete the field, it is not re-added. Fresh installs get it in the default form. Deploy: main app only.
- `3.15.2` — **Sidebar footer: the name on its own line, the four buttons underneath.** The user's name and role now get the full width of the footer, so it's no longer cut off ("Dani…"). The notifications bell, theme, help and log-out buttons sit in an evenly spaced row below. The collapsed icon rail keeps its single column. Deploy: main app only.
- `3.15.1` — **The header bar on every page, full width; tidier sidebar tree lines.** **Every page** now has the frosted header bar the Shows page got in 3.15.0: the show page, labor, assets, settings, reports and the rest (any page with a standard title header). It pins to the top while you scroll, so a page's title and buttons stay in reach (for example the show page's Save). On phones, the Shows header still pins; other pages keep the bar look but scroll away, since a stacked phone header would take too much of the screen. The content column no longer has top padding, so the bar sits flush at the top; flash messages and site-wide banners keep their spacing. **Full width:** the bar's tint, bottom hairline and soft shade now run to the right edge of the window, instead of stopping where the content column's maximum width ends on wide screens. **Sidebar tree lines:** each sub-item drew its own fixed-height "L", so the line broke between rows (worst where a label wraps onto two lines). It is now one continuous line drawn just outside the rows, with an elbow to each item and a curved └ on the last one. The indent lines it up under the parent's icon and gives the labels a little more room. Deploy: main app only.
- `3.15.0` — **UI refresh, from the "321 Theater UI refresh" change guide.** The brand blue and layout stay; depth now comes from tone, hairlines and one texture. **Fonts are bundled:** Poppins (Regular 400 and SemiBold 600) and JetBrains Mono (one variable file) now ship in `static/fonts/` as Latin and Latin-Extended woff2 subsets, with their SIL OFL licence files. The app no longer makes any request to Google Fonts. Headings and UI labels use Poppins 600, body text Poppins 400, and dates, counts, section labels and times use JetBrains Mono. **Page:** the content area is flat dark grey `#17181b` with a fine monochrome grain (6%; 4% multiplied in light mode). That grain is the only texture; 3.14.0's orange/blue aurora and glowing tab underlines are gone. **Sidebar:** the blue gradient is unchanged in both themes. The sidebar gains a dark seam with an inner highlight and a short cast shadow on its right edge, and a recessed logo strip and footer with hairlines. The search field is recessed and shows a `/` hint (press `/` anywhere outside a text field to jump to it). The footer buttons are 36 px hit targets with a hover fill. Nav links are **tiles**: the icon sits in a rounded tile, a chevron slides in on hover, and the active link gets a white tile with a blue icon, a 4 px orange bar on the left edge, and `aria-current="page"`. Section labels are mono with a hairline rule. Sub-items hang off a curved tree connector with a smaller tile. Keyboard focus shows a white outline. The collapsed icon rail keeps just the tiles. **Shows header** (Home, My Shows, Archived): a frosted glass bar that pins to the top while the board scrolls under it. It has a blue title tile, "Shows" at 34 px, a context line ("Friday, October 2 · 2 on the boards today", from the same data as Happening Today) and a 46 px New Show button. **Active / Archived tabs**, each with a mono count pill and an orange underline on the selected tab, replace the "N active · N archived" text and the separate Archived button. **Cards:** flat, with 10 px corners. On hover they rise 2 px with a lighter surface, a stronger border and a soft shadow, and keyboard focus shows an orange outline. The coloured left edges are gone, so status lives only in the tags. On Happening Today cards, call and performance times are 15 px mono in white with an orange icon, and "No crew calls" is muted italic. The Happening Today panel is flat, with its orange border line and orange title. **Light mode** changes only the content area: page `#f3f4f6`, white cards, darker text, orange text `#B85A12` (passes 4.5:1 on white), tag chips as dark text on 14% tints, and white venue chips. The sidebar looks the same in both modes. **Theme:** the sidebar's theme button now cycles Dark → Light → **Auto**. Auto follows the device's light/dark setting and switches live, and the choice is saved to your account. New accounts and the sign-in page default to Auto; existing accounts keep their saved theme. Deploy: main app only.
- `3.14.0` — **Reports: drill-down filters, PDFs, Labor Lines, Break Exceptions and Estimate vs Settlement; Performance: Live, Day/hour views and Reset; notifications for asset and piano managers; more WebRetriever colour.** **Reports → More filters** narrows every tab to shows that match: one **Show**, **Had item booked** (an item group counts its child items, and a system or package counts its components), **Had category booked**, **Job position**, and **Technician**. **Labor Lines** (new tab) lists every requested shift on the matching shows: date, show, position, scheduled tech, scheduled times and hours, and, once settled, the actual times, worked hours and **Worked by** (bold when someone other than the scheduled tech worked it). It also lists settlement-only lines. Example: *Had item booked* = a projector plus *Job position* = Video Tech lists who was the video tech on those shows. **Break Exceptions** (new tab) compares each settled shift's lunches with the lunches that were scheduled: **Not taken**, **Shorter** or **Longer** (by at least 1, 5, 10, 15 or 30 minutes, which you choose), **Added**, or **Moved** (same length, started 30 or more minutes off). Results are broken down by technician, position and show. **Estimate vs Settlement** (new tab) puts, for each settled show, the labor estimate next to the Final Invoice labor, with the dollar and percent difference and estimated against worked hours, biggest increases first. Both figures come from the existing billing engines. **PDF:** a **PDF** button next to Run renders the current tab with its filters on the server, from the same data the screen shows: branded header, filter summary, totals, and every table, in landscape when the tables are wide. The Arts Group and asset-unit drill-downs have their own PDF button. **Overview** now also lists the matching shows. **Performance (Settings → Performance):** the existing History view adds Today and a custom from/to range. **Day / hours** shows one day hour by hour (any hour window), from a new hourly rollup. **Live** shows every request as it happens, from every worker on every server: time, page, path, status, total time, DB time, query count, user and worker. It has a filter, a Hide polling option, a ≥ 250 ms filter, Pause, Clear, and running avg/p95. Capture runs only while the Live page is open: the page renews it every minute and it switches itself off 10 minutes after the page closes. **Reset stats…** deletes the collected stats for a date range or everything, and is audit-logged. New tables `perf_hourly_stats` (kept 90 days) and `perf_request_log` (kept 2 days). Syslog: PERF_LIVE START/STOP, PERF_STATS_RESET, REPORT_PDF. **Notifications:** the bell now does something for managers. **Asset managers** (users with the Asset Manager permission, or the admins when nobody has it) get one item per show when gear is requested or changed on a show that isn't approved, or that loses its approval. Further edits refresh that same item rather than stacking new ones, a click opens the show's Assets tab, and approving the show clears it for everyone. **Piano tuning managers** get an item for a new request, a PM's change or withdrawal, and a cancellation request. A click opens that tuning on the Piano Tuning page (`/piano-tuning?open=<id>`), and the item clears when the manager acts on it. **Requesters** get an item when their tuning is scheduled, moved, completed or cancelled, or their cancellation is declined; it links to the show's piano panel. The bell shows readable kinds (Asset approval, Piano tuning, …). **Styling (WebRetriever2, step two, still subtle):** a faint fixed orange/blue "aurora" behind the page, a top sheen on cards and tiles, a glowing gradient underline on active tabs, a lit section icon, recessed inputs in dark mode, glowing badges, and a 1 px lift on show-card hover (skipped with reduced motion). Layout and spacing are unchanged. Deploy: main app only.
- `3.13.0` — **Archived shows get their own page, a Piano Tuning nav badge, and a light visual refresh.** **Archived Shows:** archived shows no longer sit in a long list at the bottom of Home. An **Archived (N)** button next to New Show (and the "N archived" count under the title) opens `/shows/archived`. That page lists every archived show newest first, with search (name, venue, Arts Group), a date range, venue pills, and Restore (plus Delete for admins). Home's search now covers the active board; when it finds nothing, it offers **Search the archive →** with the same words. **Piano Tuning badge:** the sidebar's Piano Tuning link now shows a count, the same way Approvals does. The count is new requests not yet scheduled plus open cancellation requests, and it turns red and pulses when one is needed within 7 days or a cancellation is waiting. It refreshes every minute and on returning to the tab. **Visual refresh (a first, small step toward the WebRetriever2 look):** cards, show cards and report tiles get a faint top highlight and a soft two-layer shadow, hovered show cards lift a little, dialogs sit on a blurred glass backdrop with a deeper shadow, primary buttons get a soft glow, and the sidebar and phone header get a subtle edge highlight. Light theme uses lighter values. No layout, colour or spacing changes. Deploy: main app only.
- `3.12.0` — **New Reports area, and a red frame on test servers.** **Reports** is now its own sidebar section (*REPORTS → Reports*, `/reports`) instead of a page nested under Assets. One filter bar sets the date range (on each show's date; presets for this month, this year, last or next 12 months, all time), venue and Arts Group, and it applies to every tab. Test/demo shows are left out. You see the tabs your permissions allow. **Overview** shows counts by venue, month and status, plus the money by area: asset rentals, external costs, settled labor and piano tunings. **Arts Groups** gives, for each company, its shows, how often it rented gear (lines, units, unit-days), the items it rents most, and what it spent (assets, external, piano, settled labor). Click a group for every item it rented (including how many at its company rate) and its shows. **Assets** gives, for each item type, how often it was rented, the shows and Arts Groups, units out, unit-days, units owned, utilization (with a date range), revenue and last use. Never-rented gear is listed (dimmed), so idle items show up. Click an item for its individual units: bookings pinned to that unit, status and condition, maintenance and log counts, with pool bookings counted separately. **Rental Lines** is the old Asset Reports page, with its category and type filters; `/reports/assets` redirects here. **Labor & Techs** gives, for each technician, shows, scheduled shifts and hours, settled shifts and worked hours (from the settlement's Worked by), training shifts, and overhead/project shifts and hours. For each position it shows shifts requested against filled (fill rate), plus unfilled upcoming shifts. **Piano Tuning** breaks tunings and cost down by vendor (with average), by month (a count/cost/average trend), by Arts Group, by who requested them, and by piano. Labor money is always the settlement figure, so only settled shows count, and hours use the same math as the labor grids. Every table sorts by column and exports to CSV; cells that start with = + - @ are made safe for spreadsheets. Also fixed: the old asset report put show names and Arts Groups into the page without escaping them. If you saved a custom sidebar layout, the old Assets → Reports link is gone and the new Reports link is added at the bottom; move it in the Sidebar Editor. **Test servers** now get a red frame around the whole window, with a "TEST INSTANCE — not production" tab at the top (on phones, the frame plus the header's TEST badge). It is click-through, so nothing underneath is blocked. Deploy: main app only.
- `3.11.0` — **Piano Tuning: Request cancellation, the piano dropdown works with asset groups, company rates find your Arts Groups; no New Show on My Shows.** **Request cancellation:** once the piano tuning manager has started on a tuning (scheduled it, or added a vendor, cost or paperwork), the PM can no longer cancel it outright. Instead the show's Piano Tuning panel offers **Request cancellation**, with an optional reason. The managers are emailed, and the Piano Tuning list flags it as ⚠ Cancellation requested, showing the reason, with **Cancel tuning** (once it's off with the vendor) and **Decline cancel** (the PM is emailed that it's still on). The PM can withdraw the request while it's open. **Piano dropdown:** pianos were only found in a *category* named Piano, so a Category → **Piano group** → Steinway / Baldwin / Yamaha layout found none and the dialog fell back to a text box. Types under any group named like "Piano" now count too (the group itself is a heading, not a piano). **Company Rates:** the Performance Company field is an Arts Group field, and the Asset Manager's Company Rates looked only at plain dropdown options, so it said no companies existed. It now lists the **Arts Groups** (Settings → Arts Groups). **My Shows** no longer shows the New Show button. **Syslog:** every new Piano Tuning action logs an event (PIANO_TUNING_REQUEST / _EDIT / _PAPERWORK / _PAPERWORK_REMOVE / _CANCEL_REQUEST / _CANCEL_WITHDRAWN / _CANCEL_DECLINED, PIANO_VENDOR_ADD / _EDIT / _ARCHIVE / _RESTORE). Refused attempts, such as a PM trying a manager-only change, now log `PIANO_TUNING_DENIED reason=…` as a warning. New columns `piano_tunings.cancel_requested_at / cancel_requested_by / cancel_request_note`. Deploy: main app only.
- `3.10.3` — **Piano Tuning review fixes (bugs, data safety, privacy).** A full review of the Piano Tuning feature found no security hole: access checks, document-viewer blocking, CSRF, escaping and TEST_MODE email all hold. It did find these problems, now fixed. **Restoring a schedule version duplicated tuning rows:** the restore left an editable copy of the tuning row next to the real one, and that copy stayed even after the tuning moved or was cancelled. Restores now skip tuning rows and re-create them. They also keep each row's day, where before every day's rows were piled onto Day 1 (an older bug). **A PM could wipe the manager's work:** a PM could cancel a request that was still marked Requested even after the manager had added a vendor, cost or paperwork, which deleted the charge and the PDF. Once the manager has started, the PM's Edit/Cancel are gone and the server refuses them. **Manager Save failed on older requests:** saving a 3.9 request (free-text piano), or one whose piano was since retired, failed with "Pick the piano from the list", and every save erased an old free-text vendor name. The stored piano and vendor are now kept unless the manager actually picks a different one. **Piano booked even when the request failed:** the piano is now booked on the Assets tab only after the request saves. **Paperwork could be lost if a save failed:** S3 files are deleted only after the database change commits, so a failed save can't leave the record pointing at a deleted PDF. **Also fixed:** two saves landing at once could leave a duplicate schedule row (the show is now locked during the sync); schedule row numbering no longer creeps upward; tuning rows no longer show a drag handle that never stuck; a PM's edit no longer auto-schedules a request or stamps them as the sender; moving a request back to Requested clears its "sent" stamp. Manager notes and who-did-what stay on the Piano Tuning page instead of going to everyone with show access. Request emails go to the admins when nobody has the Piano Tuning Manager permission yet. With the module switched off, a piano charge line can be edited or removed like any other rental. New index on `show_external_rentals.piano_tuning_id`. Deploy: main app only.
- `3.10.2` — **Piano Tuning: right slot on the schedule, one Scheduled step, a vendor list, start time only.** **Schedule slot fixed:** the tuning row was placed in time order only when it was first created. If the tuning time changed later, or the day's other rows were added afterwards, it stayed stranded (usually at the bottom). It is now re-placed in time order on every save, including on days whose rows were saved by older versions without a date. **"Sent to Vendor" and "Scheduled" are now one status, Scheduled.** The statuses are Requested → Scheduled → Completed, plus Cancelled. Existing "sent" requests are converted on startup, and a one-click **Mark scheduled** replaces "Sent to vendor". The requester is emailed when it's scheduled and whenever the tuning date or time changes. **Vendors:** a new **Vendors** button on the Piano Tuning page keeps the list of tuning vendors with each one's typical price, contact and notes. Archive a vendor to drop it from the list; past tunings keep it. In Manage the vendor is now a dropdown, and picking one fills an empty cost with that vendor's typical price (it never overwrites a cost already entered). **Start time only:** the tuning end time is gone from the dialog, the lists, the schedule row and the emails. New table `piano_vendors` and column `piano_tunings.piano_vendor_id`. Deploy: main app only.
- `3.10.1` — **Piano Tuning: the charge skips asset approval, and the piano itself goes through it.** A tuning's charge (its 🎹 External Rentals line) no longer appears on the asset Approvals page or counts toward its pending-approval badge. The piano tuning manager sets that charge, and it never needs asset-manager sign-off. The piano, on the other hand, is gear: when a PM sends (or edits) a request for a piano that isn't on the show yet, it is now booked on the show's Assets tab first, through the normal add-asset path. That means show dates, the availability check, rate-card and company pricing, and asset approval. If it can't be booked (for example, no unit is free), the PM sees why and can still send the request; the "not on Assets tab" warning then stays. Deploy: main app only.
- `3.10.0` — **Piano Tuning: pick the piano from the asset list, warn when it isn't booked, paperwork, and the charge shows on the Assets tab right away.** The request dialog no longer asks for a location, since a tuning is always on the stage. **Piano** is now a dropdown of the Asset Manager's **Piano** category (any category with "Piano" in its name; retired types left out), and pianos already on the show are marked *(on this show)*. If the picked piano isn't on the show's Assets tab, the dialog, the show's Piano Tuning panel and the manager's list all warn "not on Assets tab". Requests are still allowed, because the PM may add the piano afterwards. If no Piano category exists, the field stays free text. The piano tuning manager can now attach the vendor's **paperwork (PDF)** in the Manage dialog. A tuning's cost and paperwork now live on a linked **External Rental** line on the show's Assets tab, so the charge is listed (and appears on the Asset Estimate, with the PDF attached) as soon as the manager enters it, without waiting for the post-show settlement. The Final and Combined Invoices bill it from that same line, so it is never counted twice. PMs can't edit or remove that line (it's tagged 🎹 Piano Tuning; the manager changes it), and it never resets the show's asset approval. Cancelling a tuning removes its schedule row, charge and paperwork. Costs entered under 3.9.0 are moved onto external-rental lines once, automatically, on startup. New columns `piano_tunings.piano_asset_type_id` and `show_external_rentals.piano_tuning_id`. Deploy: main app only.
- `3.9.0` — **New Piano Tuning module.** PMs request tunings from the show page, a piano tuning manager handles them, the tuning lands on the production schedule and its cost is billed on the settlement. **Requesting:** the show's Advance tab has a **Piano Tuning** panel under Backline. **+ Request Tuning** asks for the event/show location, the piano, the date and time it's needed by, and notes. The venue and the advance sheet's Piano Details are filled in for you. The PM can edit or cancel the request until the manager sends it to the vendor, and the managers are emailed. **Managing:** a new permission, **Piano Tuning Manager** (Settings → Users → Edit User; admins always have it), and a **Piano Tuning** page in the sidebar under *Services*. The page shows the running list of requests with status filters (Open / Requested / Sent to Vendor / Scheduled / Completed / Cancelled / All) and a search. Managers can mark a request **Sent to vendor** in one click, or **Manage** it to set the vendor, the tuning date with start and end times, the cost and manager notes. Setting the tuning date marks the request **Scheduled** and emails the requester. It also puts a read-only 🎹 row on that day of the show's production schedule (and the schedule PDF). Changes and cancellations update or remove that row. A schedule tab left open in another browser can't drop the row on its next save, and *Copy from* / *Apply template* leave it alone. **Billing:** a tuning's cost goes on the show's **Final Invoice** and the **Combined Invoice** under External Assets & Costs. Cancelled tunings are never billed, and the Asset Estimate is unchanged. The module can be switched off under Settings → System → Modules (on by default). New table `piano_tunings` and columns `users.is_piano_manager` and `schedule_rows.piano_tuning_id`, added automatically on startup. If you saved a custom sidebar layout in the Sidebar Editor, the Piano Tuning link is added at the bottom; move it wherever you like. Deploy: main app only.
- `3.8.0` — **Special asset rates per Performance Company.** In the Asset Manager, the Edit Item Type dialog has a new **Company Rates** section. Add a row, pick a company from the advance form's **Performance Company** dropdown (nothing is typed, so the names always match) and enter that company's day and week rates. They use the same day/week math as the standard rates, or a per-item price for consumables. When a show's Performance Company has a rate for an item, adding that item to the show prices it at the company rate. The add dialog says so, and the line gets a green **COMPANY RATE** tag. Changing a line's rental dates re-prices it on the company rate too. Prices stay locked when added, so changing the show's Performance Company afterwards doesn't silently change existing lines. Instead the Assets tab shows a banner offering to **Re-price** the lines that were priced for a different company. Lines an approver priced by hand are left alone, and re-pricing resets the asset approval like any other price change. Item cards show "+ N company rates". Company names match regardless of capitals and spacing. New table `asset_company_rates` and column `show_assets.rate_company`, added automatically on startup. Also fixed: the Approvals portal's add dialog previewed a different price than the server bills for items with both daily and weekly rates (10 days at $100/day + $400/wk showed $800 instead of $700). That previewed price was then locked in as if the approver had typed it. The preview now uses the same formula as the server. Deploy: main app only.
- `3.7.0` — **New My Shows tab.** A **My Shows** link now sits under Home in the sidebar (and the mobile menu). It shows the same board as Home, narrowed to the *active* shows where you are the **Production Manager** on the Advance Sheet or the **covering PM** on any labor day. Search, the date pickers, venue pills and layout all work the same; archived shows are left out. A show counts as yours when its PM name matches the contact linked to your user account (every account has one, kept in step with your display name; capitals and extra spaces are ignored). If you have no linked contact, your display name is used instead. Deploy: main app only.
- `3.6.3` — **Syslog lines arrive as 321Theater, with the app name in its own column.** The app sent each line to the syslog server as `showadvance: INFO …` directly after the priority, with no timestamp or hostname. A syslog server can't pick an app name out of a line like that, so the APP column stayed blank, HOSTNAME fell back to the IP address, and `showadvance:` sat at the front of every message. Each line now starts with a complete syslog header: the time, the sending server's hostname and the app name **321Theater**. The message itself then starts at the event (`INFO LOGIN …`, or `[TEST INSTANCE] INFO …` on a test server). New **Message Format** choice under Settings → System → Server & Logs → Syslog: **BSD (RFC 3164)**, the default and what most syslog servers expect, or **IETF (RFC 5424)**, which adds milliseconds, the UTC offset and the worker's process id. If the APP column is still blank after the deploy, switch the format. Journal lines (`journalctl -u 321theater`) now start with `321Theater:` instead of `showadvance:`. Also fixed: saving the syslog settings only reconfigured the one worker process that handled the save. The other workers kept sending to the old address (or not at all) until the next restart. Every worker now re-reads the settings once a minute and rebuilds its connection only when something changed. A database outage at startup no longer leaves forwarding off until the next restart, and a syslog host that doesn't resolve is retried every minute (logged once). Update any syslog-server filters that matched `showadvance` in the message text to match the app name instead. Deploy: main app only.
- `3.6.2` — **Venue Branding panel redesigned: one summary line per venue, with an Edit dialog.** 3.6.1 lined the controls up, but every venue still showed its whole editor at once (file picker, three color pickers, preview, contrast note, Save Colors and Reset), so the panel was a wall of controls. Now each venue is one quiet line: its logo, its name, "Custom/Default logo · Custom/Default colors", a small sample of its colored bar, and an **Edit** button. Venues with no logo of their own show the organization logo, faded, since that's what their PDFs print. **Edit** opens a dialog for that venue alone: the logo (choose a file, or Remove logo), the three colors (Primary, Secondary, Banner text with Auto), and a miniature Production Schedule page (doc-type label, show-name rule, day banner, column legend, two rows) colored exactly as the PDF will be. It uses the same palette math as the PDFs, including the derived accent and legend shades. One **Save** stores the logo and the colors together. Colors are only saved when you changed them, so opening a venue on the default theme and saving never creates an override. **Reset colors** (only shown when the venue has custom colors), Cancel, the ×, a click outside and Escape all work as expected. The low-contrast warning is red again (it used an undefined color variable, so it showed in plain text). The panel's description is cut to two lines. On phones the list puts the color sample under the venue name and the dialog stacks its controls. No server or PDF changes; the same endpoints are used. Deploy: main app only.
- `3.6.1` — **Production schedule days no longer split across pages when they fit on one, rows are never cut in half, and the venue color picker lines up.** (1) **Split days.** 3.6.0 only fixed a day that spilled 4 or fewer rows onto the next page. A day that spilled more, e.g. a 10-row day with 6 rows at the foot of page 3 and 4 on page 4, was left split even though it fit whole on page 4. Now any day that would be split moves whole to the next page, as long as it fits there and nothing after it gets worse (no extra page, no later day split worse). Days of 4 or fewer spilled rows are still tightened first, so they stay where they started when they can. A day that is taller than a page, the first day (the header is above it), and a day already at the top of a page keep the normal page break. (2) **Rows cut in half.** A row with a two-line note could be split by the page break (the top half at the foot of one page, the rest on the next), which read as two items. Schedule rows now never break inside; the whole row moves to the next page. (3) **Footer.** With a long show name, the footer's "Page 3 of 4" was squeezed onto two lines ("Page 3 of" / "4"). It now always stays on one line, in the same font as the rest of the footer, on the Production Schedule, Advance and Post-Show Notes PDFs. (4) **Venue Branding panel (Settings → System → Branding & Paperwork).** The logo and color controls shifted from venue to venue: the color group was pushed to the right edge, so its position depended on whether that venue had a Reset button and how long its contrast message was. Every row now uses the same fixed layout: the logo thumbnail and upload on one line, then Primary, Secondary, Banner text (with Auto), a fixed-width Preview and the Save Colors / Reset buttons on the next, all at the same positions on every row. Reset keeps its space even when a venue has nothing to reset. The Auto banner-text swatch now shows the color that will be used, with a dashed border, instead of a greyed-out swatch. On phones the buttons span the row and the controls wrap. Existing exported PDFs are unchanged; the next export of a schedule, advance or post-show notes PDF is a new version because the templates changed. Deploy: main app only.
- `3.6.0` — **Seven asks: Settle Now for post-show labor (plus who actually worked each line), a page-aware production schedule, spelled-out show dates on the Advance/Schedule PDFs, a banner-text color per venue, a later auto-archive with a PAST badge, a "show only this venue" filter, and labor times in shift order everywhere.** (1) **Settle Now.** The settlement used to be copied from the labor schedule the first time anyone opened the show page (often weeks before the show), and later changes to people or times never reached it; the workaround was deleting lines and re-syncing. Now nothing is copied until someone presses **Settle Now** on the Post-Show tab (normally once the show is over): it pulls every scheduled line with position, technician and times filled in, and records who settled and when ("✓ Settled Sep 28 by …"). After that the button is **Re-sync from Schedule** (lines scheduled since). Until a show is settled its **Final Invoice bills no labor** and says "Labor not settled yet"; the Export & Files card, the Combined Invoice builder (a **NOT SETTLED** tag and a warning on the selection) and the Combined Invoice PDF ("not settled" in the summary) say so too. **Upgrade:** a one-time step (it runs in the migration that adds `shows.labor_settled_at`) cleared the automatic snapshot only on shows that **haven't happened yet** and that **nobody ever touched** (no labor add/edit/delete/re-sync in the audit log, every line still an exact copy of the schedule); those shows get the Settle Now button, each with a `POST_SHOW_LABOR_RESET` entry in the Audit Log. Past shows, and any settlement someone filled out, are untouched and marked settled. (2) **Worked by** on every settlement line: a technician picker, pre-filled with the scheduled tech, to record who actually worked it. Tracking only: it's never printed on paperwork and doesn't change the rate, but overtime (40 h per tech per week) is counted per technician, so it follows this pick (verified: moving a 13 h Sunday from Bob to Carol removes Bob's 12 h of overtime). (3) **Page-aware production schedule:** a day whose table would spill **4 or fewer rows** onto the next page has its text and spacing tightened (up to three steps) until it fits on its own page, and a short day stranded at the foot of a page moves whole to the next page. Every fix is measured on the real WeasyPrint layout, never guessed, and never splits another day, adds spill or adds a page (checked over 50+ generated schedules). Single-day schedules of 23–26 rows now print on one page, and some multi-day runs lose a page. If WeasyPrint's internals ever change, the export falls back to the plain layout instead of failing. (4) **Spelled-out show dates** in the Advance Sheet and Production Schedule PDF headers, back-to-back days collapsed into ranges: "Friday, October 2 – Sunday, October 4 & Friday, October 9, 2026" (it was "Friday, 10/2/26"). (5) **Banner text color per venue** (Settings → System → Branding & Paperwork → Venue Branding): picks the text printed on the primary-colored bars. **Auto** (default) keeps the contrast-picked white/black; a live preview swatch shows the banner, with a warning under 4.5:1 contrast. New column `venue_colors.banner_text_color`; with it blank every PDF is byte-identical to 3.5.0 (verified for all nine templates). (6) **Auto-archive waits** `auto_archive_days` days (default **3**; admins set it on Settings → Shows) after a show's last date, now the later of its last performance and load-out. Until then the card shows a **PAST** badge whose tooltip gives the archive day, and Settings → Shows lists it too. Also fixed: restoring a past show from the archive used to re-archive it within a minute; a restore now gets the same grace again (`shows.restored_on`). (7) **Venue pills on the Shows page:** everything shows by default (**All venues** lit); clicking a venue shows **only** that venue, more clicks add venues, and the archived list and its count follow. (8) **Labor times read like a shift, left to right**: In → Lunch 1 start → Lunch 1 end → Lunch 2 start → Lunch 2 end → Out. That covers the Post-Show grid (it had In/Out first), the labor presets modal, the Overhead template form, the labor/estimate/invoice PDFs (now In · Breaks · Out), and the Labor Requests / Labor Scheduler / Overhead Crew grids. Those grids stay compact but now stack each lunch's start over its end (was all starts over all ends), and the Tab key follows the same order. (9) **Mobile fix found while testing:** tapping Labor or Post Show in the phone's tab strip left those grids empty (they only loaded from the desktop tab buttons); they now load from any tab switch. In-app Help and this README are updated. Verified against PostgreSQL 16 with a real Chromium (desktop and `?site=mobile`), including the upgrade step on staged data (reset / touched / past / hand-typed / marker-only shows). Deploy: main app only (schema changes auto-apply on restart).
- `3.5.0` — **Gateway status indicator ("Gateway online / offline"), gateway logs in the app's syslog, a branded offline page, and a security audit of the public gateway: the Caddy rule meant to block `/internal/*` and `/register` had never worked, and there was an open redirect after the email code.** Prompted by the building's internet going down: the VPS's WireGuard tunnel drops with it, and the email code step failed **silently**. The gateway showed "check your email" whatever happened, so people waited for a code that was never coming. **(1) Status indicator.** Every gateway page (email, code, sign-out) now shows a **Gateway online / Gateway offline** pill under the logo. When offline, a notice says codes can't be sent right now. The page updates by itself (it checks again every 10 s while offline, 30 s while online) with no reload. A background thread on the VPS probes the new secret-protected `GET /internal/gateway/health` on the app every 10–30 s. A 200 proves the whole chain a code needs, short of SMTP: tunnel up, app up, the shared secret matching, PostgreSQL reachable. So it also catches a mismatched `GATE_SHARED_SECRET`, the other way codes silently stopped. **Security:** the public side is one word (`GET /__gate/uplink` → `{"state":"online"}`, `offline` or `unknown`, `no-store`). No address, port, error text or server count ever reaches a visitor; those go to the VPS journal (`GATE_UPLINK state=offline http://…=no-answer`: `no-answer` = tunnel down, `refused` = app not listening, `http-404` = secret mismatch or an app older than 3.5.0, `http-503` = database down, `no-primary`). Visitors can't make the gateway probe anything: the page and endpoint only read the cached result. **(2) No more silent failures.** If the gateway can't deliver a request to the app at all, the email form now says **"No code was sent: the 3·2·1→Theater gateway is offline right now"** (503, the email stays filled in). The code form says the code couldn't be checked, and the guess doesn't count against the 5 attempts or toward a fail2ban ban (`GATE_OTP_UNSENT` / `GATE_OTP_UNCHECKED`, not `GATE_OTP_FAIL`). This can't reveal whether an email has an account: it's only said when the request never reached any app, which is decided before any app sees the email. A connect timeout now costs 4 s, not 10. **(3) Branded offline page.** When Caddy itself can't complete a request (tunnel down, no server holding the primary role, or the gateway process down), people used to get a blank 502. Caddy now serves a branded **"The 3·2·1→Theater gateway is offline"** page (logo, same look as the gate) from `gateway/offline/unavailable.html`. It's self-contained (inline CSS and logo, no script, strict CSP), so it works even when the gateway process is dead. A GET retries itself every 30 s; after a failed form POST it says the submission was *not* delivered and does not auto-retry. App fetch/XHR calls get `{"error":"unavailable"}`. **(4) Gateway logs reach the app's syslog server.** The VPS can't reach the internal syslog server, and shouldn't: the WireGuard firewall rule confines it to the app's port. So every gateway event (`GATE_OTP_*`, `GATE_SESSION_EXPIRED`, `GATE_UPLINK`, `GATE_UPSTREAM`, errors) is relayed over the tunnel to the primary app, into new `POST /internal/gateway/log`. The app writes them through its own syslog logger (its journal plus the remote server in Settings → Server & Logs), tagged `src=gateway at=<original UTC time>`. Events logged during an outage wait in a bounded queue on the VPS and arrive when the link returns, so the outage itself is recorded. If more than 2,000 events pile up, the oldest are dropped and the loss is reported as `GATE_LOG_RELAY dropped=N`. The endpoint needs the shared secret. It flattens control characters so a relayed line can't forge extra syslog lines, caps size, and refuses a whole batch (429, retried later) past 1,200 events per minute per worker. The VPS journal keeps its own copy. The gunicorn access log is not relayed. **(5) Only one app instance at a time.** With several 321T servers the gateway now sends codes, guesses, its health probe and relayed logs to the current primary **only**. The other servers only get the read-only, unauthenticated primary probe, and never the shared secret or any visitor data. Before, any error (even a 500 the app returned after acting) re-sent the same email or code to every other server in turn. That could mail a second code, voiding the first, or spend a second guess against the attempt cap. Now a request fails over only when it was never delivered (connect failure, verified against urllib3's own exception types), once, to a freshly discovered primary. When no server claims the primary role (mid-failover, database down), the gateway sends nothing and says so, instead of picking one anyway. Caddy follows the election every 5 s (was 10) and never retries a request against a second server. **(6) Security fixes found by the audit (run against a real Caddy 2.6.2).** *Edge block never worked:* Caddy runs `handle` before `respond` whatever the file order, so the catch-all `handle` claimed every request and `respond @blocked 404` never ran. `/internal/*`, `/register` and `/confirm-email/*` were reachable by anyone past the email gate (the OTP endpoints still required the shared secret). It's now a `handle @blocked` block, and 26 spellings (case, `//`, `/./`, `/../`, `%2F`, `%69`…) × GET/POST were tested: none reach an app route. *Open redirect:* a `next=` containing a tab passed both the gateway's and the app login's guards. Browsers strip tabs from URLs, so `/<TAB>/evil.com` became `//evil.com` and landed off-site after the email code, which would let a phishing link bounce someone to a fake login page (verified in Chromium). A newline made the gateway 500 *after* the code was already spent. Control characters are now refused, and the app login also refuses backslashes (shared `_safe_local_path()`). *Forged client IP:* the gateway took the leftmost `X-Forwarded-For` entry, which the visitor controls; it now uses the address Caddy saw, validated as an IP, so nobody can dodge the rate limit or get an innocent address banned by fail2ban. *Secret handling:* tunnel calls ignore proxy environment variables and `.netrc`, and never follow redirects (requests would carry `X-Gateway-Secret` along). *Headers:* gateway pages send a strict CSP (`script-src 'self'`, so the new `static/gate.js` is external), `X-Frame-Options: DENY`, `nosniff` and `Referrer-Policy`; request bodies are capped at 16 KB. *Internal addresses in app errors:* the 500 handler's JSON `detail` and AI Extract's error returned raw exception text, which can carry internal addresses (psycopg2, S3, requests), to any signed-in user through the gateway. Requests arriving via the gateway now get "details are in the server log"; LAN users keep the detail. Verified: 71 checks in-process against the real app and PostgreSQL 16 (dead tunnel, app down, wrong secret, database down, recovery, multiple servers, relay queued and delivered, no internal detail in any page, header or endpoint); 72 checks on the full stack (real Caddy 2.6.2 with the `install.sh`-generated Caddyfile, gateway under gunicorn, two stand-in instances logging every request they receive); direct tests of the two new app endpoints; screenshots at desktop and iPhone widths. Deploy: **both**, **app server(s) first**, then the VPS with `install.sh --rewrite-caddy`. The rewrite is needed this time for the edge-block fix, the offline page and the 5 s health check; it backs up the old Caddyfile, and any hand edits must be re-applied. A gateway updated before its app server shows "Gateway offline" (the health endpoint doesn't exist there yet) until the app is updated.
- `3.4.1` — **Config port tool made loss-proof; the app's secrets no longer reach LibreOffice or the Prism bridge.** (1) **`app_config.py --export` hardening.** It still only prints (you append it with `>>`), never writes, and never touches `db_config.ini`. Three edge cases could have lost or overridden a value, and all are fixed. It now decides what to export from the `.env` *file* only. Before, a `PG_*` variable exported in your shell made it skip that key, and deleting `db_config.ini` would then have lost it; the status report now flags shell-only variables. Output starts with a blank line, so a `.env` whose last line has no newline can't get its last value (e.g. `SECRET_KEY`) glued to the first exported line. If `.env` exists but can't be read, it refuses (exit 1, prints nothing). Before, it would re-export keys already in the file, and those later duplicates would override the file's newer values. It also refuses values containing a line break, stamps the port date in the comment header, and `python3 app_config.py` ends with a verdict: "db_config.ini can be deleted" or "STILL NEEDED for: …". It also notes any key where `.env` and `db_config.ini` disagree (`.env` already wins). (2) **Secrets scrubbed from child processes.** systemd loads `.env` into the service's environment, and every subprocess inherited it. After porting, that would include `PG_PASSWORD` and `S3_SECRET_KEY` in LibreOffice (which parses user-uploaded Office files) and the Prism node SDK. New `app_config.child_env()` drops every `PG_*`/`S3_*` key, `SECRET_KEY`, `GATEWAY_SHARED_SECRET` and `PGPASSWORD`. LibreOffice and the Prism bridge get that scrubbed environment (the bridge plus its `PRISM_TOKEN`), and `pg_dump` gets it plus `PGPASSWORD`. Verified: 17 port scenarios on realistic files (original `.env` bytes always intact, `db_config.ini` unmodified, identical PG + S3 settings after the ini is removed, including passwords containing `#`, `$`, `\`, `'` and `"`); a node child sees only `PATH` and `PRISM_TOKEN`; a real LibreOffice `.docx` → PDF conversion and a real `pg_dump` backup both work with the scrubbed environment. Deploy: main app only (all app servers).
- `3.4.0` — **One config file (`.env`), and a `TEST_MODE` switch for test servers.** (1) **`.env` is now the only config file.** The PostgreSQL connection (`PG_HOST`, `PG_PORT`, `PG_DBNAME`, `PG_USER`, `PG_PASSWORD`, `PG_APP_SCHEMA`, `PG_SHARED_SCHEMA`, `PG_POOL_MAX_IDLE`) and S3 storage (`S3_ENDPOINT` (comma-separated for several gateways), `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET`) now live in `.env` next to `SECRET_KEY` and the gateway settings. See the new `.env.example`. **Nothing breaks on upgrade:** each key missing from `.env` is still read from `db_config.ini`, key by key, so a server that hasn't ported yet runs exactly as before. The keys still coming from `db_config.ini` are logged once per worker (`CONFIG_LEGACY`) and listed in Settings → System → Database. To port: `python3 app_config.py --export >> .env` (prints the missing `PG_*`/`S3_*` lines, quoted so systemd reads them back unchanged), restart, check `python3 app_config.py` (shows where every value comes from, secrets masked), then delete `db_config.ini`. The loader is the new `app_config.py`. It reads the process environment (systemd's `EnvironmentFile=`) first, then the `.env` file itself with systemd's quoting rules, so CLI runs (`init_db.py`, `install.sh`) see the same values as the service. `install.sh` now accepts either file, fills in a blank `SECRET_KEY=` line in place, and always makes `.env` `chmod 600` (it now holds the DB password). (2) **`TEST_MODE=1` in `.env` marks a test server.** It is in `.env`, not the database, on purpose: a test server often runs on a copy of (or the same) database as production, and a database flag would travel with the data. A test server: **never joins the cluster** (writes no `cluster_instances` heartbeat, is never leader even if the shared DB says `cluster_force_leader=always`, and `/internal/cluster/primary` answers 503, so the gateway never routes public traffic to it and it can't take over production's jobs); **runs no leader-only jobs** (scheduled PDF emails, field-change alerts, no-labor alerts, Prism auto-sync). That also means it never writes their `email_send_log` dedup rows, which on a shared database would make production skip a real send. **Emails only admins:** accounts with the 321Theater admin role (not the cross-app `is_app_admin` flag; locked, pending and unconfirmed accounts are skipped), plus any exact addresses in `TEST_MODE_EMAIL_ALLOWLIST`, with the subject prefixed `[TEST INSTANCE]`. Everyone else is suppressed, shows as "not sent" in Settings → Email Log, and syslog gets `TEST_MODE_EMAIL_SUPPRESSED`. A send with nobody left returns a clear "Test mode: email not sent" message. **Still forwards syslog,** with every line prefixed `[TEST INSTANCE]`. It shows a red **TEST INSTANCE** badge in the sidebar footer (a "TEST" pill on the collapsed rail), in the mobile header and on the sign-in page, and browser tabs read `[TEST] …`. Local backups and the hourly DB housekeeping (session harvest) still run. **Caution:** point a test server at its own S3 bucket (`S3_BUCKET`). S3 keys are built from row ids, so a copied database writing into production's bucket could overwrite production's files. Verified against PostgreSQL 16: a legacy `db_config.ini`-only install, a partly ported one and a fully ported one (including a password containing `#`, `$` and `\`) all connect. `--export` output reconnects after the ini is removed. In `TEST_MODE`, with a live production peer heartbeating into the same DB: no heartbeat row, not leader, primary 503, leader jobs skipped, admin + allowlisted recipients delivered with the tagged subject, a locked admin and non-admins suppressed. In normal mode, heartbeat, leader election, primary probe, email and syslog are unchanged. Settings, Home and sign-in were checked in desktop and mobile. Deploy: main app only (all app servers). No config change is needed to upgrade; port `db_config.ini` to `.env` whenever convenient.
- `3.3.3` — **Times shown by the browser are no longer 4–5 hours off, "today" no longer flips to tomorrow in the evening, and raw "Mon, 05 Oct 2026 00:00:00 GMT" dates are gone.** Background: PostgreSQL's `CURRENT_TIMESTAMP` stores the database server's *local* wall-clock time (SQLite stored UTC), but several screens still assumed UTC. They added a "Z" or trusted Flask's "GMT" label, so on a database server running US-Eastern time they showed times 4 hours early (5 in winter). A notification received a minute ago read "4 h ago". **(1) Timestamps now travel with their UTC offset:** the server selects them as `::timestamptz`, so PostgreSQL itself interprets each stored time in the zone it was written in, and sends ISO 8601 with the offset, e.g. `2026-09-25T09:00:00-04:00` (`_ts_out()` in app.py). The browser parses it with one shared helper, `parseServerTime()` in app.js. Fixed: the notification bell ("x min ago"), show comments, the "Another user saved this form at HH:MM" banner, the history-restore "a newer version was saved at…" warning, and Settings → Email → Recent Email Activity. Verified against PostgreSQL set to America/New_York (old code exactly 4.00 h off on every one, now exact) and to UTC (still exact). **(2) Show comments were sorted by weekday name** whenever the list was re-sorted (e.g. an admin viewing deleted comments): the browser string-compared "Fri, 25 Sep…" with "Mon, 21 Sep…". They now sort by real time. **(3) "Today" was the UTC date:** eleven places used `new Date().toISOString().slice(0,10)`, which after about 8 pm in Orlando (7 pm in winter) is already tomorrow. That moved the Asset Manager calendar's today marker, the asset-log entry date default, the asset-dashboard widgets' today and default ranges, the Asset Reports and Approvals default ranges, the overhead-crew and add-labor-day defaults, and PDF-form "today" fields. New `localTodayIso()` / `localIsoDate()` helpers (defined in base.html's `<head>` so every page's scripts can use them) use the browser's own date. **(4) Dates as ISO, not HTTP-date text:** the Staffing tab's labor cost table and the post-show cost lines (the billing engines still hand the PDFs real dates; only the JSON is converted), Asset Reports (page and CSV export, now also undated-last), asset log entries, the move-file show picker (`/api/shows`) and the merge-shows preview. **(5) Prism "missing in Prism" badge:** it compared each event's `last_synced_at` (database clock) with the last good sync's start (app-server clock, on purpose, for the daily-sync checks). With the two servers in different zones every event read as missing, or none did. Each event touched by a sync is now stamped with that run's own start time, one clock throughout. Verified with the database on Eastern and the app on UTC: the old code flagged both test events missing, the new code flags only the one that disappeared. **Unchanged, on purpose:** the cluster panel (its times are stamped from the app's UTC clock and were already right), and times printed directly into pages by the server, which show the database server's local time. Keep PostgreSQL's `timezone` set to the local zone (America/New_York) and don't change it on a live system: stored times are read in whatever zone it is set to. Checked in a real browser (Chromium, New York time zone) in desktop and mobile mode across 11 pages with no script errors. Deploy: main app only.
- `3.3.2` — **Asset availability is calculated in a handful of queries instead of 4–6 per asset type or line, so the asset pages no longer slow down as the catalog grows.** Every "how many of this are free?" answer (the Asset Manager's overbooking check, the availability dashboard widget, the show Assets tab's overbooked-line flags, the Asset Approvals page and the System/Package component check when adding or resizing a line) used to run its own set of queries for each asset type, or each show on the Approvals page. They now share two batched building blocks: `_component_demand_many` (direct + System/Package demand for any number of types: 2 queries) and `_get_asset_availability_many` (flags, grouped item counts, demand and units for any number of types over one date window: at most 5 queries). The single-type functions `_component_demand` and `_get_asset_availability` are now thin wrappers around them, so the single and batched answers can never disagree. Also batched: the Approvals page's per-show asset lines, external rentals and rental windows (new `_show_rental_windows`), and the dashboard widget's per-show asset lists. Measured on a seeded catalog of 46 types, 6 systems and 14 shows, before → after: Asset Manager overbooked check 71 ms / 182 queries → 6.4 ms / 5; availability widget 75 ms / 265 queries → 6.9 ms / 9; Asset Approvals (4-month window) 62 ms / 127 queries → 23 ms / 6. The Assets tab now costs one batch per distinct rental window instead of per line. The savings grow with the catalog: the old cost was per type. **Nothing changes in the answers:** 517 outputs were captured from the previous version and this one against the same seeded data and compared, all identical. They covered availability and demand for every type over four date windows, component shortages for every system × quantity × window × back-out, the overbooked list, rental windows, the widget JSON with and without dates, every show's Assets tab and the Approvals page. The only byte that differed was the static-file cache-buster. Adding, resizing and over-booking a System gives the same results and messages. (Tied bookings now have a fixed order, by id.) No schema change. Deploy: main app only.
- `3.3.1` — **Audit-log Undo works again, and can no longer delete the wrong thing. Backup failures and database reconnects now reach syslog.** (1) **Undo always failed** for "added" and "edited" entries (e.g. Contact added, Crew member edited, Labor request added): the undo tried to save the row's `created_at` timestamp into its own audit entry without converting it to text, crashed with *Object of type datetime is not JSON serializable*, and rolled back. Only undoing a *delete* worked. Fixed. **(2) Two undos would have deleted the wrong records once (1) was fixed**, so they're now blocked: *Asset member added* is logged against the parent System, so undoing it would have deleted the whole System asset type (and, through the database's cascades, its show bookings). *Asset item added* is logged with the asset *type's* id, so undoing it would have deleted whichever unrelated asset *item* happened to have that number. The old rule guessed what an undo should do from the last word of the action name (`…_ADD` = delete the row). It's replaced by an explicit list of 43 actions, each checked against the code that writes it (`_UNDO_ACTIONS` in app.py). Anything not on the list shows no Undo button. That also retires the RETIRE "undo", which tried to re-insert an asset type that still existed. **(3) Undoing an "added" entry is refused while the record is in use.** Deleting a row takes its dependents with it or blanks them: an asset category takes every asset type in it (and their items and show bookings), and a job position disappears from labor requests. Undo now checks every table that points at the row first and answers e.g. *Can't undo: asset category #11 is in use (2 in asset_types)*. Per-user read receipts of a site message don't count. **(4) File bytes are never part of an undo:** audit snapshots now leave out stored-file columns (asset photos, rental and template PDFs). They used to be saved as the text `<memory at 0x…>`, which an undo would have written back as the file. Restoring a deleted row writes only real columns. Undoing an add of a row that's already gone, or a delete of a row that's back, gets a clear message instead of a 500. **(5) Syslog:** new `AUDIT_UNDO` (success: action, kind, entity, the new audit entry id, who), `AUDIT_UNDO_REFUSED` (with the reason) alongside the existing `AUDIT_UNDO_FAILED`. New `BACKUP_FAILED` (type, file, elapsed, the pg_dump error): a scheduled backup that failed (pg_dump error, the 45-minute timeout, full disk) used to reach only the scheduler's own log, never syslog. New `DB_POOL_RECONNECT` (warning) when the 3.3.0 connection pool finds an idle connection died, e.g. after a PostgreSQL restart, and replaces it. **(6) "Run Backup Now" no longer claims success when it did nothing:** if another worker on the same server was mid-backup it silently skipped and still said *Backup created successfully*. It now says a backup is already running. Verified against PostgreSQL 16: undo of contact add/edit/delete, message create (with read receipts), in-use category and job position (refused), unused job position (undone), both asset actions (no Undo), double undo (refused), a legacy entry with non-column keys, a failing pg_dump, a busy backup lock and a killed pooled connection. Deploy: main app only.
- `3.3.0` — **Performance: a database connection pool, no more file bytes pulled out of PostgreSQL on list pages, and the missing show indexes.** Prompted by the Performance page's average DB time per request rising from ~9 ms (30-day) to ~20 ms (today). Measured against PostgreSQL 16 with the Flask test client. **(1) Connection pool (the big one):** every `get_db()` used to open a brand-new PostgreSQL connection (TCP/TLS + SCRAM auth + a server backend fork, ~10 ms), and a page view made several: 10 for the show page, 5 for Home, 2 for each 2 s advance poll. A brand-new backend also runs its first queries against cold caches, which inflated the "DB time" figure itself. `db_adapter` now keeps a small per-worker pool (default 4 idle connections per worker, `pool_max_idle` in `db_config.ini`, `0` = old behavior). Before → after, total request time (DB time): show page 163 → 42 ms (24 → 9 ms), Home 76 → 17 ms (11 → 3.6 ms), 2 s advance poll 29 → 4.6 ms (7 → 2.4 ms), 15 s heartbeat 33 → 3.7 ms, `/api/messages` 26 → 2 ms, session status 25 → 1 ms. A returned connection is rolled back (same as closing it did), a connection that took a session-level advisory lock or ran `SET` is closed rather than reused, a connection killed by a PostgreSQL restart is replaced on its first statement, and a PostgreSQL outage still returns 503. Tested: 12 threads × 200 borrows never shared a connection, PG stop/start mid-run, killed backends, fork safety. **(2) File bytes were being pulled for nothing (likely today's jump):** since 3.1.0 keeps database copies of files, any `SELECT *` on a file table drags the file out of PostgreSQL. The worst was the show page's Export History, which fetched the last 10 exported PDFs on every show page view (and every hover-prefetch of one) just to decide whether to show a Download button: with ten 2 MB PDFs that one query went from 93 ms to 0.3 ms. Also fixed: the asset type lists (`/api/asset-types`, Asset Manager, Retired Assets, asset dashboards) fetched every photo; the availability check fetched a photo per call, in loops; the Assets tab fetched every rental PDF; each export click fetched the previous PDF to compare hashes. **(3) Downloads fetch the database copy only when it's the one served:** with the default S3 read preference and dual-write on, every download, public PDF link, advance attachment merge, rental PDF, asset photo and PDF template pulled the file from PostgreSQL, threw it away and downloaded it from S3. `file_store.read_bytes()` now takes an `in_db` flag (`file_store.in_db_col()`) and loads the DB copy lazily, only when it serves it (DB preference or S3 failure). The advance PDF merge now holds one attachment in memory at a time instead of all of them. **(4) Twelve missing indexes:** nine show child tables had no `show_id` index (show_performances, schedule_rows, labor_requests, post_show_labor, export_log, form_history, show_comments, show_external_rentals, notifications), plus `post_show_labor.source_request_id`, `comment_versions.comment_id` and `overhead_labor_groups(project_id)`. On a seeded ~8-year dataset: Home's archived-shows query 4.9 s → 20 ms, Settings → Shows 10 s → 25 ms, the per-save form-history prune 89 → 0.3 ms, show-page labor 21 → 0.4 ms, deleting a show 341 → 15 ms. Two "shows with no labor" queries and the Labor Overview's overhead query were rewritten so the planner can use the indexes. Each index builds once on the first restart, in well under a second at that scale. A fresh install and an upgraded database have identical index sets. **(5) Hot paths:** the 2 s advance poll reads everything in one statement (8 → 5 statements). As a bonus, a save landing mid-poll can no longer move the poller's cursor past an edit it never received, and a show nobody has saved yet (`last_saved_by` NULL) now syncs. An advance save wrote every field on the form one statement at a time and re-stamped unchanged fields, so everyone else's next poll re-downloaded the whole form. It now writes only changed fields, in one statement: a 159-field save went from ~180 statements to 11, and other viewers receive just the edited field. The presence prune runs at most every 30 s per worker instead of on every poll, and Home's auto-archive `UPDATE` runs at most once a minute per worker instead of on every view and hover. **(6) Backups:** `pg_dump` now writes and gzips the file itself instead of the worker holding the whole dump in RAM (with files in the database that was a multi-GB allocation every hour). The timeout is 45 min instead of 5, so a larger dump can't silently stop backups, and `BACKUP_CREATED` logs the size and duration. **Heads-up:** hourly and daily backups now include every file you've copied into the database, so watch backup disk use (24 hourly + 30 daily copies per server). **(7) Bugs fixed along the way:** Asset Manager thumbnails never showed (the API stripped `photo` but the page checked `t.photo`; it now sends `has_photo`). Field-change alert emails skipped their 5-minute "quiet" window (a PG local-time stamp was compared with UTC), so an alert could go out mid-edit; the window is now measured with `NOW()`. The advance poll and heartbeat for a deleted show 500'd on a foreign key; they now return 404. Rental PDF links (`…/external-rentals/<id>/pdf`) and PDF-form exports were hover-prefetched; both exclusion lists now skip `*/pdf` and `*/export`. A per-show snapshot restore read every show's file bytes to restore one show; it now reads only that show's rows. **(8) Date bugs found by a PostgreSQL audit (the SQL itself was clean):** saving an asset item on the Asset Manager detail panel silently erased its warranty and depreciation dates (the API sent `Sun, 03 Jan 2027 00:00:00 GMT`, which a date input rejects, so the save sent them back empty), and it un-marked containers, because the panel never sends that flag. Both now round-trip: dates are ISO, and the flag is only changed when sent. Changing the rental dates of an asset line on a show 500'd (`date >= str`). The Asset Manager availability calendar never marked a day as booked, and the Overbooked list printed HTTP-date strings; both now get ISO dates. Undated shows no longer sort ahead of dated ones in global search, the PDF designer's recent shows, or the move-file show picker. **Reading the Performance page after this deploy:** DB time per request will drop sharply at the deploy point, because pooled connections no longer pay the cold-backend cost. Compare pages from the deploy onward. Downloads served from the database copy still (correctly) count their transfer as DB time. Verified: 127 GET routes crawled with identical status codes on old and new code (no 500s), every PDF/export/invoice/download path, dual-write + S3/DB read preferences + S3 outage fallback + archived (gzip) attachments, the two-user advance sync, and the index migration on both a fresh and an upgraded database. Deploy: main app only (all app servers); indexes build automatically on restart.
- `3.2.2` — **Audit: nothing a user uploads is stored on an app server's own disk, and AI Extract now reads files the same way downloads do.** Checked before bringing up the second (redundant) instance, because an instance can't serve files that are only on another server's disk. Every upload route and every place the app writes a file was checked. **Already in the database:** the global logo and per-venue logos (stored inline in PostgreSQL as data URLs in `app_settings.logo_data` / `venue_logos.logo_data`, never on disk or S3), venue paperwork colors, PDF/nav layouts, all settings, and sessions. The five stored-file types (show attachments, exported PDF versions, asset type photos, external rental PDFs, PDF form templates) are rows whose bytes are in PostgreSQL, S3, or both. Security sign-in CSV imports and AI Extract uploads are read in memory and never kept as files. **On local disk, by design, and not user files:** `backups/` (each server's own `pg_dump`s and the in-app updater's `pre_update_*` archives), `db_config.ini` / `.env`, the Prism SDK in `prism_bridge/node_modules/`, and temp files that are deleted right after use. **Fixed:** AI Extract on an existing attachment read the database column directly, skipping the S3/DB reader added in 3.1.0. An attachment stored only in S3 failed with a 500 ("cannot convert 'NoneType' object to bytes"), and an archived attachment could still be read (as gzip bytes). It now uses `file_store.read_bytes()` like downloads do: whichever copy exists, in your read order, falling back to the other; 404 if there's no copy or the file is archived; 503 if storage can't be reached. The README's Multi-Server section also said sessions were signed cookies and uploads always went to S3; it now has a table of where each kind of data is stored and the steps to finish the S3 → DB move. Verified against PostgreSQL 16: AI Extract on a DB-only, S3-only, S3-down and archived attachment (the old code 500'd on the S3 cases and read the archived one). Deploy: main app only.
- `3.2.1` — **"Show on login" now actually shows the message on the sign-in page.** The checkbox on site messages was saved but never read, so it did nothing (the README has described it as "display prominently on the login page" since 2.1.0). Flagged messages now appear on the login screen itself, above the username field, before anyone signs in, colored by type (maintenance = amber, alert = red, MOTD = blue). They still show as normal banners after sign-in. The same active / show-from / expires rules apply, on local time; they show again after a failed sign-in, and at most 5 are shown. **Only messages shown to All users can appear there**, since nobody is signed in yet and there's no group to match; a message aimed at Admins or Staff never shows before sign-in. The checkbox (now labelled "Also show on the sign-in page") is disabled unless All users is picked, and the server drops the flag for narrower audiences. **Maintenance notices** got the same option, "Also show it on the sign-in page (All users only)", so people trying to sign in during a maintenance window see the notice. The 24-hour "maintenance complete" banner inherits it, and Work Complete swaps one for the other. If PostgreSQL is down, the sign-in page still renders, just without notices (signing in still fails loudly as before). Also fixed the message modal's Active / sign-in checkboxes, which were stacked and centered. Deploy: main app only.
- `3.2.0` — **Maintenance notices: email them (optionally high priority), post them as a banner, and close them out with a work-completed email — to the groups you pick.** New **Settings → System → Messages → Maintenance Notices** panel (admin). A notice has a title, an optional maintenance window (start/end), details (plain text or basic HTML — line breaks are kept), an **audience** and optional extra outside addresses. Saving can (a) **post it as a banner** (a `maintenance` site message, amber) for the same groups until the work is marked complete, users-can-dismiss optional, and (b) **email it**; editing a notice can re-send it as an update. **Work Complete** takes the banner down, optionally posts a "maintenance complete" banner for 24 hours, and emails a work-completed notice (your message + the original notice's title/window/details); running it again on a completed notice re-sends. **High priority:** both emails can be flagged high importance (`X-Priority: 1`, `Importance: High`, `X-MSMail-Priority: High` — shown as Important in Outlook / Apple Mail); `_send_email()` and both providers (SMTP relay and direct MX) gained a `high_priority` flag. Sends are BCC'd in batches of 50, de-duplicated across groups/extras, logged in the email outbox (purpose `maintenance_notice` / `maintenance_complete`) and Email Send Errors, and the list shows sent counts, a ⚠ on failures and a "!" for high priority. **Audience groups:** Admins, Staff, Users and **Doc Viewers** (its own group even though viewers usually have the `user` role), or All users; locked, pending-approval and unconfirmed-email accounts are never emailed. Regular site-wide messages got the same **Show to** picker. New table `maintenance_notices` (app schema); new column `site_messages.audience` (shared schema; JSON list, NULL = everyone, so older apps sharing the table keep showing every message). Syslog: `MAINT_NOTICE_CREATE` / `MAINT_NOTICE_EDIT` / `MAINT_NOTICE_SEND` / `MAINT_NOTICE_COMPLETE` / `MAINT_COMPLETE_SEND` / `MAINT_NOTICE_DELETE`. **Fixes found along the way:** (1) **Doc viewers never saw any banner:** the viewer gate 403'd `/api/messages`; it and the dismiss endpoint are now allowed (still audience-filtered), so viewers now see banners meant for everyone. (2) **Scheduled / expiring messages were off by the UTC offset:** "show from" and "expires at" (typed in local time) were compared with UTC, so they showed and expired 4–5 hours early; the server and the Settings status column now use local time. (3) **A failed test email / no-labor alert / field-change alert raised instead of reporting:** those callers pass `purpose` in `error_context`, which `_log_email_error()` didn't accept (TypeError on the failure path, a 500 for Send Test Email); it now takes `purpose`. (4) The message and read-receipt modals used an unstyled `modal-box` class (no card background) and now use the standard modal card; admin-table message titles are HTML-escaped. Verified against PostgreSQL 16: fresh-install and upgraded schemas are column-for-column identical, a second start applies 0 migrations, and an end-to-end test (captured SMTP) covers group targeting, de-duplication, extras validation, high-priority headers, batching, banner visibility per group, completion/resend, failure reporting and delete; UI checked in desktop and mobile view. Deploy: main app only.
- `3.1.0` — **File redundancy: store files in S3, the database, or both, plus a copy/verify tool between them.** Groundwork for eventually moving file storage from SeaweedFS S3 into PostgreSQL. With the defaults, the app runs exactly as before. Every stored file already lives on a row of one of five tables (show attachments, exported PDF versions, asset type photos, external rental PDFs, PDF form templates), each with both a database column for the bytes and an S3 key. So there is no new file table: the row keeps its show association, file type and name, and gains a new `content_sha256` column holding the SHA-256 of the uncompressed content. New module `file_store.py` (wired by one `register()` call, like the other modules) + a **Settings → System → Database → File Redundancy** panel: (1) **Dual-write** (`file_dual_write_enabled`, default off). When on, uploads and generated PDFs keep their database copy after the S3 upload succeeds instead of clearing it; PDF form templates, which have always been database-only, are also mirrored to S3. (2) **Read order** (`file_read_preference`: S3 first (default) or database first). Every download and PDF-merge path now goes through one reader, `file_store.read_bytes()`. It tries the preferred copy and falls back to the other (syslog `FILE_READ_FALLBACK`), so a file stored in both places still downloads while S3 is down. That covers attachment downloads, export history, public show PDFs, asset photos, rental PDFs, PDF templates, and the advance/rental PDF merges. (3) **Migration tool:** *Copy S3 → Database*, *Copy Database → S3* and *Verify Both Copies*, for any mix of the five file types. Runs happen in a background thread, with progress kept in the new `file_migration_runs` table so the panel shows it live from any worker. **Copy only:** a run never deletes or clears the source. **Re-runs skip duplicates:** rows whose target copy already exists are skipped. Each copy is checked against its SHA-256 (DB → S3 downloads the object again and compares). A conditional UPDATE refuses to write if a user changed the file mid-copy. **One run at a time across the cluster** (PostgreSQL advisory lock). A run whose worker died shows as *interrupted*, and running it again picks up where it stopped. Cancel is supported. Archived attachments stay gzip-compressed in the database, and DB → S3 always uploads the decompressed bytes. *Verify* re-reads both copies and flags mismatches, unreadable copies, or content that doesn't match the recorded hash. Syslog: `FILE_MIGRATE_START` / `FILE_MIGRATE_ITEM` (per copied or failed file) / `FILE_MIGRATE_PROGRESS` / `FILE_MIGRATE_DONE` / `FILE_MIGRATE_CANCEL`, plus `FILE_STORAGE_SETTINGS`. The File Manager gained a **Stored In** column (S3 / DB / S3+DB). **Removed:** the old one-way `POST /admin/migrate-files-to-s3` route. No UI called it, and it *moved* files, clearing the database copy, which is the opposite of redundancy. **Changed:** the advance PDF's attachment fingerprint no longer includes where a file is stored, so an S3 ↔ DB copy can't cut a new advance version with identical content. One-time side effect: for shows that have attachments, the next advance export after this deploy cuts one new version (same content, version number +1). Scheduled emails aren't re-sent, because their dedup doesn't depend on the version. **Sizing note:** database copies grow the PostgreSQL database *and* every hourly/daily `pg_dump` backup by the size of the copied files (the panel shows the database size per file type). Check backup disk space before turning dual-write on or copying S3 → DB. Verified against PostgreSQL 16 + an S3 emulator: fresh-install and upgraded schemas are identical, restarts apply 0 migrations, and end-to-end tests cover both copy directions, duplicate-skipping re-runs, verify catching a corrupted S3 object, S3-down fallback on every download route, the one-run lock, cancel/resume and dead-worker detection. Deploy: main app only.
- `3.0.2` — **Hardened the one-time REAL → DOUBLE PRECISION conversion for production, and proved it's lossless.** Proof first: 28,282 values across all 13 money/rate/hours columns (edge cases like $0.10, $18.33, 3-decimal rates, $12,345.67, $999,999.99, plus 2,000 random amounts) read back **bit-for-bit identical** to what the app read before the conversion, under both PostgreSQL ≥12 and simulated ≤11 float output. No rows or values change, so invoice math can't change (all totals are computed in Python from those values). Hardening: each column now converts in its own savepoint with a 5 s lock timeout, so a column that can't convert right now (a table locked by a long transaction, or a view a sister app created on it) is skipped with a clear `[migrate_pg] could not widen …` log line and retried on the next restart. It stays REAL and fully working meanwhile, and the restart and every other column proceed. Views are no longer mistaken for convertible tables. Verified: with a held lock + a dependent view, the restart completes (exit 0), converts everything else, and converts the previously locked columns on the next start. Deploy: main app only.
- `3.0.1` — **Memory-leak, security and data-type audit of 3.0.0, and the fixes it turned up.** Tested against a real PostgreSQL 16 with a 14-minute production-shaped soak (gunicorn 4×4, 8 users, 56k requests, a deliberate 45 s PG outage mid-run), browser heap tracking, SQL-injection fuzzing and a schema/type audit. **What was clean:** no DB connection/cursor leaks (PG connections return to 0 after load and after the outage; FDs flat); every hot endpoint (2 s advance sync, heartbeat, saves, search, dashboard) retains zero Python objects per request; the browser UI is flat over 10 min of live multi-user presence + 160 tab switches (heap, DOM nodes, listeners unchanged; the only growth was Chromium's own per-field undo history, reproduced on a blank page); SQL injection: 8 payload families × every route produced zero SQL-syntax errors and zero blind-timing hits (all errors were PG rejecting *bound* values), dynamic identifiers are all whitelisted, authz/CSRF/fail-closed-on-outage checks pass. **Fixed:** (1) **PDF memory leak** — every WeasyPrint render built a fresh `FontConfiguration` whose native fontconfig/Pango memory is never freed (~250 KB leaked per PDF; this was essentially all of a worker's steady RSS growth). PDFs now reuse one per thread (`_wp_font_config()`), cutting it ~87% (the remaining ~36 KB/PDF is inside WeasyPrint itself). (2) **Restart deadlocks + a shared-`users` lock** — every worker ran the 164-statement startup migration concurrently, and PostgreSQL takes the table lock *before* honouring `IF NOT EXISTS`, so each restart locked ~40 hot tables (including the cross-app `shared.users`) and deadlocked live requests (`DeadlockDetected` 500s). Migrations are now serialized by an advisory lock and skip anything the catalog already shows — a normal restart takes no table locks (verified: the old migration blocked behind one open transaction; the new one finishes in 0.1 s). (3) **Billing: removed billable items came back after every restart** — a one-time backfill (`show_labor_billable_items` CROSS JOIN) ran on every startup, re-enabling e.g. a parking charge a PM had unchecked on a show. It now runs only when that table is first created. (4) **PostgreSQL `REAL` is 32-bit** (SQLite's is 64-bit): 13 money/rate/hours columns couldn't hold cents above ~$262k and SQL-side sums drifted (1000 × $0.10 = $99.99905). All are now `DOUBLE PRECISION`; the one-time conversion goes via `::text` so stored values keep exactly what was typed. (5) **Advance sync re-sent the latest edit every 2 s** — its `since` cursor went through JSON as a whole-second HTTP date, so PG's microsecond timestamps always compared as newer; the cursor is now full-precision ISO (old-format cursors still accepted). (6) **AI concurrency limit silently off on a non-UTC server** — session timeouts compared the DB clock against Python's UTC clock; now compared on the DB clock. Prism sync's stale-run/daily checks likewise now share one clock. (7) Eight "`SELECT … ORDER BY id DESC LIMIT 1` after INSERT" id lookups (asset types/items/categories, show assets, external rentals, site messages, dashboards, AI sessions) could return another worker's row under concurrency; all now use `INSERT … RETURNING id`. Re-verified: 921 statements PREPARE-checked, differential fuzz of every route identical to 3.0.0, fresh-install and upgraded schemas identical (incl. index definitions). **Upgrade note:** the first restart converts the 13 REAL columns (a one-time, quick rewrite of those tables); later restarts do nothing. Deploy: main app only.
- `3.0.0` — **PostgreSQL-native: the SQLite adapter is retired.** The app has always run on PostgreSQL in production, but every query still went through a SQLite-dialect translation layer, and a silent SQLite "bootstrap" fallback kicked in whenever PG was unreachable. That fallback caused real bugs: background jobs read stale bootstrap settings and did nothing. Both are gone. (1) **Native SQL everywhere:** all ~950 statements in app.py, init_db.py, prism/security/snapshot modules and import_assets.py were converted at the source to native psycopg2 SQL: `%s` placeholders, explicit `INSERT … ON CONFLICT (…) DO UPDATE/NOTHING` upserts (was `INSERT OR REPLACE/IGNORE`), `NOW() - INTERVAL` (was `datetime('now', …)`), and `INSERT … RETURNING id` for new ids (was a hidden `SAVEPOINT` + `SELECT lastval()` round-trip after *every* INSERT). The conversion was mechanical and verified byte-for-byte against what the old adapter emitted, so production SQL is unchanged. `db_adapter.py` now passes SQL to psycopg2 verbatim, which also kills the old "a literal `?` anywhere in SQL gets rewritten" trap. (2) **No fallback, ever:** `db_adapter.connect()` raises `DatabaseUnavailable` when PG is down. Requests get a clean **503** (JSON for API calls), scheduled emails / no-labor alerts / Prism auto-sync skip the run with a logged reason, and the gateway OTP API fails closed. The `_is_stale_pg_fallback` guards are gone because the state they guarded against can no longer happen. Connections set `search_path` via startup options (one fewer round-trip per connection; schema creation moved to init). (3) **Config = `db_config.ini` only.** `advance.db` is no longer read or written (safe to delete after upgrading). `db_type`, the Settings → Database backend switch, and the "Migrate from SQLite" button/route are removed. The Settings → Database panel now shows the *real* host/db/schemas (it was showing defaults: it read `pg_*` from app_settings, where they never lived). The `THEATER_DB_CONFIG` env var can point at a different ini. (4) **`init_db.py` rewritten PostgreSQL-only:** `python3 init_db.py` creates schemas + tables, applies column migrations, and seeds a *fresh* install (form sections/fields, app settings, job positions, schedule meta fields, contacts). Seeds only go into empty tables, and `admin/admin123` (now correctly forced to change password; the old PG init skipped that) is only created when the shared `users` table is completely empty. `--migrate` = schema only (also runs on every startup); `--reset` drops both schemas after a YES prompt. The 1,100-line SQLite schema, the SQLite migrator and `migrate_sqlite_to_postgres` are deleted. A fresh install and an upgraded 2.47 database were verified to produce identical schemas (all 852 columns + indexes). (5) **Backups/snapshots:** always `pg_dump` .sql.gz. The SQLite file-copy branch and `.db` snapshot reading are removed. (6) **`start.sh` / `install.sh` read `app_port` from PostgreSQL:** they were reading the SQLite file, so a port changed in Settings never reached `start.sh` on a PG deployment. install.sh now requires `db_config.ini` and runs `init_db.py`. `import_assets.py` writes to PG in one transaction. (7) **Pre-existing PostgreSQL bugs found by the audit and fixed:** public show links `/public/shows/<id>/advance|schedule` 500'd on PG (`status="active"` is a column name in PG, a string only in SQLite). The no-labor alert queried a nonexistent `users.is_active` column, so it never sent (it now targets unlocked, approved schedulers). Adding an asset log entry 500'd after committing (`last_insert_rowid()` is SQLite-only). Global search (`/api/search`) was case-sensitive on PG (SQLite `LIKE` isn't) and now uses `ILIKE`. **Verification:** every static SQL statement (916) was `PREPARE`d against a live PostgreSQL 16 schema. A differential fuzz of all ~220 write routes + every GET route was run against the old and new code: identical status codes on every request except the two fixed public-PDF routes. Also tested: gunicorn multi-worker boot, every background job, the snapshot inspect/diff/restore round-trip, and PG-down behaviour. **Upgrade:** nothing to do beyond the normal pull + restart (your existing `db_config.ini` is all that's needed). Deploy: main app only.
- `2.47.0` — **Document-viewer My Account page + show-calendar layout fixes.** (1) **Viewers can finally change their own password:** document-viewer accounts had no path to any account UI — the viewer gate blocks /settings (where everyone else's Settings → My Account tab lives), and the sidebar's viewer block had no account link, even though the `change_own_password` endpoint itself was always viewer-whitelisted. New **My Account** item in the viewer sidebar (and mobile drawer) → new `/viewer/account` page (`viewer_account.html`) with the same change-password form, live rule checklist, and `/account/change_password` call as the Settings tab; endpoint added to `_VIEWER_ALLOWED_ENDPOINTS`, per-page Help entry included. (2) **Calendar columns no longer blow out on long show names:** the 7-column grids in the viewer Show Calendar and the dashboard shows-calendar widget used `repeat(7, 1fr)`, and a `1fr` track still respects a nowrap chip's min-content width — one long show name (e.g. "Orlando Philharmonic: Opening Night…") made its weekday's column several times wider than the rest and the chip spill across neighboring days. Now `repeat(7, minmax(0, 1fr))` + `min-width:0; overflow:hidden` on the cells, so all seven columns stay equal and chips truncate with an ellipsis (full name stays on the hover tooltip). (3) **Week at a Glance shows the week that matters:** the strip rendered the first 7 days of the selected range — a month view in mid-September showed Sept 1–7, all zeros. It now anchors on **today** when today falls inside the range (pulled back so a full 7 days still fit when today is near the range's end), falling back to the range's first week otherwise. (4) Day keys and the "today" highlight in both calendars now use the local calendar date instead of `toISOString()` (UTC), which rolled to tomorrow after ~8 PM Eastern and shifted the highlight and week strip off by one. Same templates serve desktop and mobile. Deploy: main app only.
- `2.46.0` — **Daily subtotals on labor estimates and show settlements.** Multi-day shows now show what each work day costs: a **Day subtotal** row (billable hours + dollars) closes each day's block on the Labor Estimate PDF, the Pre-Show Estimate's labor section, the Final Invoice PDF, the Combined Invoice's per-show labor tables, the show page's Estimated Labor Cost table, and the Post-Show tab's Actual Labor grid. Computed in ONE place — a new `_insert_labor_day_subtotals()` helper that both billing engines (`_calc_labor_cost_for_show` / `_calc_post_show_labor_cost`) run on their output, emitting synthetic `is_day_subtotal` lines — so every surface shows identical figures and none re-derives the math (per the never-fork-the-billing-engines rule; the subtotal amounts duplicate the day's lines, so anything summing lines must skip the flag). A day's subtotal includes its Overtime (1.5×) lines and any folded-in per-crew spread — it is the day's true billed cost; training lines contribute no hours and no dollars; the undated Added Hours block subtotals as its own group; the per-crew "Additional Charges" stay outside (they're per-show, not per-day). Single-day shows are untouched — no subtotal row appears, since it would just repeat the labor total. On the Post-Show grid the row first shows the instant local sum, then the overtime reconcile pass paints the server's authoritative figure over it (`date_key` match), exactly like the grid total. Verified end-to-end on SQLite (engines + all four PDF templates render; day subtotals sum to the labor total); same templates serve desktop and mobile. Deploy: main app only.
- `2.45.3` — **Bug fix: an asset name containing a quote broke "add asset to show".** An asset type named e.g. `Macbook Air (13")` could be created fine in the asset list, but clicking its card in the show page's Add Asset search modal threw `Uncaught SyntaxError: Invalid or unexpected token` and the add modal never opened. Cause: the search-result cards inline the asset name into an `onclick="selectAssetType(…, '<name>')"` attribute, and show.html's `esc()` helper didn't escape double quotes — the `"` in the name terminated the HTML attribute early, leaving a truncated, unparseable handler. The same pattern had sibling variants: asset_approvals.html's picker broke on names with *apostrophes* (its `_esc` entity-encoded `'` before the JS-escape ran), and the show page's external-rental Edit button broke on descriptions with apostrophes (raw `JSON.stringify` in a single-quoted attribute). Fix: `esc()` now escapes all five HTML-special characters, and a new `escJsAttr()` helper (JS-escape backslash+quote first, THEN HTML-escape — order matters) is used everywhere a name is embedded in an inline handler's JS string, in show.html, asset_approvals.html, and assets.html's category-edit button; the external-rental Edit button HTML-escapes its JSON payload. Round-trip verified for names with `"`, `'`, `\`, `<`, `&`. Same templates serve desktop and mobile, so both modes are covered. Deploy: main app only.
- `2.45.2` — **PDF filenames now consistently lead with the document type.** Five generated documents named their file "show name first" (`MyShow_labor_estimate.pdf`), unlike the Advance/Schedule/Post-Notes exports which already led with the type — so a downloads folder didn't sort by document kind. Flipped to match the existing convention: `Asset_Estimate_<show>.pdf`, `Labor_Estimate_<show>.pdf`, `Pre_Show_Estimate_<show>.pdf`, `Post_Show_Invoice_<show>.pdf`, `Security_SignIn_<show>.pdf`, and the multi-show combined invoice is now `Combined_Invoice_<company>_<date>.pdf` (`Combined_Invoice_<date>.pdf` when it spans companies). Download filenames only (Content-Disposition) — routes, export-log names, and S3 keys are unchanged, so nothing breaks for links or stored history. Deploy: main app only.
- `2.45.1` — **Bug fix: the show page's Requested Technician dropdown always showed "— Any technician —" and lost saved requests on re-save.** 2.44.0's Add Hours feature (Post-Show tab) introduced a *second* function named `_loadCrewMembers` in show.html's main script block; since the whole page is one script scope, the later declaration hoisted over the labor tab's original, so the crew list the Labor Requests tab renders its Requested Technician selects from (`_crewMembers`) was never populated — every select contained only the "— Any technician —" option, saved `requested_name` values displayed as blank, and any edit to such a row then re-saved the empty select over the stored name. (Overhead/Project Crew was unaffected — it has its own page and copy of the picker.) Fix: the post-show copy is renamed `_loadPsCrewList` (its two Add Hours call sites updated), the original carries a comment warning about the single-scope shadowing trap, and `_buildTechnicianSelect` is hardened so a saved requested name is always inserted and shown as selected even if the crew list fails to load or comes back empty — a transient `/api/crew-members` failure can no longer masquerade a real request as "Any technician". Deploy: main app only.
- `2.45.0` — **Last Active column on the Settings user list.** Settings → Users now shows when each account was last seen: a new **Last Active** column displaying `last_conn_at` (already refreshed at most every 5 minutes by the session role-refresh middleware while a user has any tab open) as a relative time via the new `reltime` Jinja filter ("just now", "12 min ago", "3 h ago", "yesterday", "5 days ago", then the plain date), falling back to `last_login` for accounts that pre-date connection tracking and to "never" for accounts that have never signed in. Hovering the cell shows the exact last-activity timestamp, the last login, and the connection path (internal vs gateway) — the same fields the admin God Mode API already exposed, now visible where user management actually happens. `reltime` computes the delta against both the UTC and local clocks and takes the smaller magnitude, since `CURRENT_TIMESTAMP` is UTC on SQLite but server-local on PostgreSQL — so the display is correct on both backends without guessing the server timezone. No schema changes (`last_login` / `last_conn_at` / `last_conn_path` already existed); in-app Help's Settings → Users bullet updated. Deploy: main app only.
- `2.44.0` — **Six evening asks: contrast-aware paperwork colors, real dates on schedule day banners, a legible MOTD close button, multi-day sign-in sheets, manually added billable hours, and break times on labor estimates.** (1) **Contrast-aware PDF text colors:** text printed on top of a venue's paperwork colors now picks a contrasting shade automatically (a grey secondary on a red primary made the estimate total unreadable). `_get_venue_pdf_colors()` grew WCAG-based helpers (`_rel_luminance`/`_contrast_ratio`/`_contrast_text`/`_ensure_contrast`) and new palette keys — `on_primary`, `on_primary_soft`, `on_primary_accent` (the on-bar accent, min 3.0:1), `primary_text`, `secondary_text` (colored text on white), and a re-checked `secondary_dark` (4.5:1 on its tint) — each starting from the historical tint and nudged toward white/black only as far as contrast requires, so the default navy/gold reproduces its exact old values (verified programmatically). All 9 PDF templates now use the new `C1_ON`/`C1_ON_SOFT`/`C2_ON`/`C1_TEXT`/`C2_TEXT` vars wherever text sits on a themed color, with fallbacks equal to the original literals — un-themed output stays byte-identical. (2) **Production schedule day banners** now read "Sunday - June 14th 2026" (new `dowlongdate` filter) instead of "Day 1"; the day number moved to the banner's right side next to the performance time, and a dateless day still falls back to "Day N". (3) **MOTD banner close button:** the × is now red (`#EF4444`) with the word **Close** next to it in the banner's own color, replacing the low-contrast blue × (base.html's site-message renderer). (4) **Multi-day security sign-in sheets:** when a show/event spans multiple days (load-in → load-out ∪ performance dates, via the new injected `show_span_dates` helper — new `_show_span_dates()` in app.py), the sheet prints one **initials column per day** (e.g. "Thu 6/11") instead of Signature/Time In, the masthead shows the date range, and runs longer than 7 days wrap into a follow-on table with the same names; single-day sheets are unchanged. (5) **Manually added billable hours** (Post-Show tab **+ Add Hours**): bill arbitrary hours — e.g. prep work weeks before load-in — with a technician + position (rate resolves via `_resolve_labor_rate`, and re-resolves if either changes), a direct hours figure, and a **required justification**. New `post_show_labor` columns `is_added_hours`/`manual_hours`/`crew_member_id` (SQLite + PG migrations); justification lives in `notes`. Added hours always bill at straight time: they're excluded from the Mon–Sun overtime accumulator in both directions (never 1.5× themselves, never push regular shifts past 40 h), don't count as billed crew for per-crew extras, and never absorb the fold-into-rate spread. They print on the Final/Combined Invoice tagged "added hours" with the justification under the position. (6) **Break times on labor estimates:** `_calc_labor_cost_for_show()` lines now carry the formatted lunch/break windows (`_format_break_windows`, same as the Final Invoice) and both `labor_estimate_pdf.html` and `pre_show_estimate_pdf.html` gained the **Breaks** column plus an "unpaid, already deducted" sentence in the estimate note — Out−In vs Hours now reconciles on the document. Docs: in-app Help updated (new Security tab entry; Labor Requests, Post Show and Settings entries extended). Deploy: main app only.
- `2.43.1` — **The "`!=` turns into `≠`" mystery solved — it was a font ligature, and it's now disabled.** The Conditional Show When input (and only it, among the field-editor inputs) appeared to convert a typed `!=` into `≠`. Nothing was converting anything: that input is the one styled with the app's monospace font, **JetBrains Mono**, which ships *programming ligatures* that draw the two characters `!=` as a single ≠-looking glyph — the stored text was always the real two-character `!=` (which is why 2.43.0's normalization "didn't help": there was nothing to normalize). The same ligature also mis-drew the `!=` examples inside the syntax help popover itself. Fix: `font-variant-ligatures: none` + `font-feature-settings 'liga'/'calt'/'dlig' off` app-wide in style.css (applied to form controls explicitly, since they don't reliably inherit font properties) — `!=` now displays as the two characters you typed, everywhere, both desktop and mobile (mobile shares style.css). The 2.43.0 save/evaluate normalization stays as a belt-and-suspenders for a *real* `≠` (Option+= on a Mac) or smart-punctuation curly quotes. Docs: the syntax popover's note now explains the display quirk is fixed, and the per-page Help entry for the Advance Sheet mentions that conditions can be combined with `&&`. Deploy: main app only.
- `2.43.0` — **Conditional show-when: multiple AND conditions, plus smart-punctuation immunity.** (1) **AND conditions:** a field's (or a select option's) "Conditional show when" expression can now combine several conditions with `&&` — e.g. `video_projector_needed=Yes && venue!=Judson's Live` shows the field only when *every* condition matches. Previously the evaluator parsed exactly one `key=values` / `key!=values` condition, so a combined expression silently degraded into a value that never matched and the field stayed permanently hidden. Each clause still supports comma-separated value lists and `!=` inversion; a clause whose trigger field isn't on the form is ignored (same lenient behavior as before). Implemented in the one shared client-side evaluator (`_evaluateAllConditionalsImpl` in app.js), so field-level and option-level conditions behave identically. (2) **Smart punctuation can't break conditions anymore:** Mac/iOS keyboards silently substitute `≠` for a typed `!=` (and curly quotes for straight apostrophes — deadly for values like `Judson's Live`), which the evaluator would never match. Conditions are now normalized to the ASCII forms in BOTH places: on save (`_normalize_show_when()` in app.py, applied to the field-level expression and every option-level `show_when`) and again at evaluation time client-side (covers expressions already stored with `≠`/curly quotes; the trigger field's *current value* is normalized the same way before comparing, so a curly apostrophe typed into a text field still matches a straight one in the condition). The condition input also sets `autocorrect`/`autocapitalize`/`spellcheck` off, and the "?" syntax popover + options hint document the new `&&` syntax. Note: previously-saved space-separated combos (there was no combining syntax before) must be re-saved with `&&` between the conditions. Deploy: main app only.
- `2.42.0` — **PG venue-colors bug fixed, one combined Venue Branding panel, and the sign-in sheet moves onto the show page as its own Security tab.** (1) **Bug fix — "Failed to load venue list" under Per-Venue Paperwork Colors on PostgreSQL:** the 2.38.0 schema comment above `venue_colors` contained a semicolon (`'#rrggbb'; empty = …`), and `_apply_pg_schema` splits `PG_SCHEMA` on `;` with no real parser — the split cut the comment in half and glued its tail onto the `CREATE TABLE venue_colors` statement, which then failed on every retry pass, so **the table was never created on PostgreSQL** (SQLite parses comments properly, which is why testing passed). Fixed the comment AND hardened the splitter: full-line `--` comments are now stripped before splitting, killing that whole trap class. No manual SQL needed — the startup migration creates the missing table on the next service restart. Verified end-to-end against a real dual-schema PostgreSQL. (2) **Venue Branding combined:** the separate PER-VENUE LOGOS and PER-VENUE PAPERWORK COLORS panels merged into one **VENUE BRANDING** panel (Settings → System → Branding & Paperwork) — each venue is one row with its logo preview/upload/remove and its primary/secondary color pickers side by side, fed by ONE dataset (`GET /settings/venue-branding`, replacing the two old GET lists) so the two halves can never disagree about which venues exist; the save/upload/delete POST endpoints are unchanged. (3) **Security tab on the show page:** the sign-in sheet editor moved from its standalone page into the show page itself as a **Security** tab between Labor Requests and Assets (desktop tab strip + mobile tab bar) — same bulk paste box, CSV import, row editor, Save, and Export PDF, now living with the rest of the show's tabs; names lazy-load from the module's JSON API on first tab activation, the old `/shows/<id>/security` URL 301s to the tab for bookmarks, and the Export & Files card now jumps to the tab. The tab (like the card) disappears when the module is off in Settings → System → Modules. Deploy: main app only.
- `2.41.0` — **Security Sign-In Sheets (new sandboxed module) + Settings → System → Modules on/off switchboard.** New per-show paperwork: the sign-in sheet that sits at the security desk on show day. (1) **The sheet** (`GET /shows/<id>/security/sheet.pdf`): venue-color-themed masthead (same `venue_colors` palette as the rest of the paperwork, venue logo included) headed with the show name/date/venue, then one numbered row per expected person — name printed, blank **Signature** and **Time In** cells — plus 8 blank "Additional personnel" walk-up rows; the header row repeats on every page. (2) **Entry page** (`/shows/<id>/security`, linked from the show's Export & Files tab): individual editable row inputs, plus bulk import built for the PM copy/paste-from-email workflow — a paste box (one name per line, a single comma-separated line, or Outlook-style semicolon lists) and a CSV upload (uses a `Name` or `First`+`Last` header column when present); both paths go through ONE server-side parser (`POST …/security/parse`, parse-only) so they can never disagree, and nothing saves until the explicit Save (replace-all in one transaction, 500-name/200-char caps, audit-logged with before/after lists). Anyone with show access can edit except read-only/restricted (view + export only). (3) **Sandboxed module** (`security_module.py` + `templates/security_signin.html` + `templates/pdf/security_signin_pdf.html`): wired by one `register(app, **deps)` call like Prism/Snapshots, owns only the new `security_signin_names` table (added to `PG_SCHEMA` + auto-created by the startup migration; included in show merge/move and snapshot per-show restore). (4) **Module management, the start of the pull-things-out-into-modules effort:** new `APP_MODULES` registry + `module_enabled()` in app.py and a **Settings → System → Modules** panel (admin) that switches optional modules on/off at runtime — no restart; a disabled module 404s all its routes and hides its show-page card, keeping its data. Flag stored as `module_security_signin_enabled` in `app_settings` (default ON). Syslog: `SECURITY_SIGNIN_SAVE`, `SECURITY_SIGNIN_EXPORT`, `MODULE_TOGGLE`. Deploy: main app only.
- `2.40.0` — **Settings → System reorganized — the "Syslog" sub-tab no longer hides half the app's config.** That sub-tab had accreted the server port, WiFi defaults, paperwork time format, the organization logo, both per-venue branding panels, and the upload size limit alongside the actual syslog settings. New layout: (1) a new **Branding & Paperwork** sub-tab holds everything that shapes generated output — organization logo, per-venue logos, per-venue paperwork colors, WiFi defaults (they print on schedule PDFs), and the 12-hour time-format toggle; (2) the old tab is relabeled **Server & Logs** and keeps only what it was named for — the app port and remote-syslog configuration; (3) the **upload size limit** moved to the Files sub-tab next to the File Manager it governs. Zero route, permission, or storage changes — every pane stays inside the admin-only System tab, all forms post to the same endpoints, and the pane's element id stays `syslog` so existing `#syslog` deep links still land on Server & Logs (a new `#branding` hash deep-links to the new sub-tab; opening it refreshes both venue panels). The per-page Help entry for Settings was updated to match. Deploy: main app only.
- `2.39.0` — **S3/SeaweedFS settings in the app, with multiple gateway endpoints + automatic failover.** Prep for the two-gateway redundant SeaweedFS deployment. (1) **Config source toggle — nothing breaks:** a new `s3_config_source` setting picks where S3 config comes from: **`ini`** (the default — `db_config.ini [seaweedfs]`, byte-for-byte the historical behavior, so every existing deployment is untouched) or **`gui`** (values saved in the new Settings panel, stored in `app_settings` in the live database like every other setting). app.py injects the GUI reader into `s3_storage` via `set_settings_provider()` (no circular import), and any settings-read failure falls back to the ini silently-but-logged (`S3_SETTINGS_PROVIDER_ERROR`) — a database hiccup can never take file storage down harder than before. (2) **Multiple endpoints with failover:** GUI mode accepts up to 4 S3 gateway URLs (`s3_endpoints` JSON, validated http(s)); `upload_file`/`download_file`/`delete_file` try them in order through a shared `_with_failover()` — all gateways front the same SeaweedFS cluster, so any of them is equivalent — remembering the last endpoint that worked so a dead primary isn't re-probed on every call (boto3 timeouts tightened: 10 s connect / 1 attempt, so failover is fast). Every endpoint error and failover hits syslog: `S3_ENDPOINT_ERROR`, `S3_FAILOVER`. (3) **Settings UI:** Settings → System → Database → new **FILE STORAGE (SeaweedFS / S3)** panel — source radio (showing the live ini summary next to it), ordered endpoint list with "+ Add endpoint", access key, write-only secret key (blank keeps the saved one), bucket, an "active right now" summary line, Save (audit + `S3_SETTINGS_CHANGE` syslog; takes effect within the 30 s settings cache on **all** instances since it lives in the shared database) and a **Test Connection** that exercises every endpoint individually and reports per-endpoint ✅/❌ — a broken gateway shows as broken even while its sibling covers for it (`/admin/s3-test` now returns the per-endpoint list). (4) **Multi-instance note:** 321Theater instances already coordinate through the shared PostgreSQL + `cluster_instances` heartbeat (Settings → System → Cluster); file changes made on one instance reach the other's open tabs via the attachments-revision poll shipped in 2.36.0, so no extra instance-to-instance channel is needed. Deploy: main app only (all app servers).
- `2.38.0` — **Per-venue paperwork colors — each venue can have its own primary/secondary accent on every generated PDF instead of the one blue theme.** New `venue_colors` table (venue_name PK, mirrors `venue_logos`; auto-migrated on both backends) with an admin panel in Settings → next to Per-Venue Logos: a **PER-VENUE PAPERWORK COLORS** section listing every show venue with two native color pickers (primary = the structural navy, secondary = the accent gold), a CUSTOM/default badge, Save, and Reset-to-default (`GET/POST /settings/venue-colors`, hex-validated server-side; changes audit-log and syslog as `SETTINGS_CHANGE venue_colors_set/clear`). Rendering: a new `_get_venue_pdf_colors()` helper (the color sibling of `_get_logo_for_venue()`) resolves the show's venue to a full palette — the two chosen hues plus **derived tints** computed by mixing toward white/black (`_mix_hex`): banner sub-text, row backgrounds, borders, the grand-total amount, overtime-row shades — so every shade tracks the chosen colors, and it's threaded through **all eight PDF builders**: advance sheet, production schedule (public/emailed copies included, since both share the builders), post-show notes (its deliberately monochrome look keeps the black header; only the gold accent recolors), labor estimate, pre-show estimate, post-show final invoice, asset estimate, and the combined invoice (which themes only when every billed show shares one venue — mixed-venue invoices keep the default). The templates' 60+ hardcoded hex literals were replaced with Jinja variables whose per-template fallbacks are the **exact previous values** — verified by rendering each style block with no colors configured and comparing byte-for-byte against the old CSS — so **nothing changes anywhere until an admin actually saves colors for a venue** (this also preserves the two asset-invoice docs' historical `#194980`/`#F57F20` look as their default). Because PDF content hashes are computed from the rendered HTML, saving new venue colors correctly cuts a new export version instead of reusing a cached PDF. Deploy: main app only.
- `2.37.0` — **Labor day presets — save the positions a day always needs and apply them to any show day with one click.** The labor counterpart of schedule day templates: a preset is a named set of standing position calls — position, **quantity** (expands to that many request lines, since one labor row = one person-slot), in/out, both break windows, and per-line notes. **Authoring** lives in Settings → Job Positions → new "Labor Day Presets" panel (visible/usable by admins, staff and schedulers, matching the position catalog's `@scheduler_required` guard): a modal editor with a name field and a position-row table whose POSITION dropdown groups by category and excludes training-only positions. New tables `labor_presets` / `labor_preset_rows` (auto-migrated on both backends, included in the SQLite→PG copy + sequence sync), routes `GET /api/labor-presets[/id]` and `POST /settings/labor-presets/{add,<id>/edit,<id>/delete}`; edits are undo-capable audit entries (`labor_preset` added to `UNDO_TABLE_MAP`). **Applying** happens on the show's Labor Requests tab: each day-block header gains an "Apply preset…" dropdown (hidden when no presets exist) that, after a confirm, **appends** the preset's expanded rows to that day — existing requests are never touched, and an Unscheduled block asks for a date first. Because labor rows autosave individually (there is no bulk form save like the schedule tab), apply is a **server-side transaction** — `POST /shows/<id>/labor-presets/<pid>/apply` inserts every row at once and the client re-renders from the server, so a mid-apply failure can't leave a half-applied day. Quantities are clamped 1–50, times normalized through the shared `_normalize_perf_time()`. The day header now wraps on narrow screens so the new control stays reachable in mobile view. Syslog: `LABOR_PRESET_ADD/EDIT/DELETE/APPLY` (apply logs show, preset, date and row count); audit: same actions, with apply recorded on the show. Deploy: main app only.
- `2.36.0` — **Show files: anyone can remove, nothing is lost — deletion is now archive (soft delete) with admin restore/purge, plus live file-list refresh across tabs and instances.** (1) **Anyone with edit access can remove a file** — the PM team works across shared shows, so `POST /shows/<id>/attachments/<aid>/delete` no longer requires being the uploader (read-only/restricted accounts still get 403, matching upload); the × button now renders only for users the server would actually allow (new `CAN_EDIT_FILES` page global). (2) **Removal archives instead of destroying:** the row is stamped with new `show_attachments.deleted_at`/`deleted_by` columns (auto-migrated, both backends), DB-stored bytes are **gzip-compressed in place** (new `is_compressed` flag; decompressed transparently on download and on restore) to shrink the archived footprint, and **S3/SeaweedFS objects are left in place** — the old behavior deleted the S3 object immediately and unrecoverably. Archived files disappear from the show page, per-field lists, and generated PDFs (attachment-merge queries and the export fingerprint exclude them, so an archive correctly cuts a new PDF version), and are excluded from the migrate-files-to-S3 backfill so compressed bytes are never uploaded as-is. (3) **Settings → File Manager is the recovery/cleanup surface:** archived files sort FIRST tagged with a red ARCHIVED badge (who archived + when on hover) — they are deliberately the first candidates when freeing up space — with **↩ Restore** (back on the show, bytes decompressed) and **✕ Purge** (permanent: S3 object + row; only *archived* files can be purged, so a purge can never destroy something still visible on a show page). The header now reads "N archived (X MB reclaimable by purging)". Admin-only routes `POST /shows/<id>/attachments/<aid>/restore` and `/purge`. (4) **File lists stay fresh everywhere:** a cheap live-attachment fingerprint (`count:max(id)`, backed by a new `idx_show_attachments_show` index) rides on the existing 2 s advance sync and 15 s heartbeat polls; any open tab refreshes its attachment/per-field file lists when someone uploads, archives, restores or moves a file — including tabs served by a *second 321Theater instance*, since all instances share the same PostgreSQL. New syslog events: `FILE_ARCHIVE`, `FILE_RESTORE`, `FILE_PURGE` (upload keeps `FILE_UPLOAD`; the destructive `FILE_DELETE` event no longer occurs); audit entries use the same action names with the filename as detail. Deploy: main app only.
- `2.35.0` — **Paperwork times now print with a 12-hour hint — `17:15 (5:15 PM)` — with a Settings toggle.** Other departments kept misreading 24-hour times on printed paperwork, so every PDF now shows the 12-hour equivalent in smaller, dimmer type right after the 24-hour time; the app itself deliberately stays 24-hour-only (the hint is a teaching crutch on the printouts, not a mode switch). Implemented as a new `dualtime` Jinja filter in app.py used ONLY by the `templates/pdf/` templates: production schedule (day banners, start/end columns — where the hint stacks under the time so the narrow columns don't crowd Description — Show Start/End, crew call times), advance sheet (header show time, the fallback Show Info table, and any dynamic advance field whose field_key contains `time`), post-show notes (header, info bar, schedule timeline), and the four labor/invoice PDFs' In/Out columns (labor estimate, pre-show estimate, post-show invoice, combined invoice). The filter only annotates values that parse as a clean 24-hour time (`17:15`, `1715`, `915`, `17:15:00`); free text like `7pm and 9pm` or `TBD` passes through untouched, so nothing mis-renders. Toggle: **Settings → System → Paperwork Time Format** (new admin-only `POST /settings/paperwork-time`, app_settings key `paperwork_dual_time`, default ON) — turning it off restores plain 24-hour output on the next export. The setting is read once per render (cached on flask.g), and because PDF content hashes are computed from the rendered HTML, flipping the toggle correctly produces a new document version instead of reusing a cached export. Also refactored `hhmm` to share the new `_parse_24h_time()` parser, which now also normalizes `HH:MM:SS` values. Deploy: main app only.
- `2.34.4` — **Bug fix: email password-reset link (and registration confirm link) 500'd on PostgreSQL.** Opening the `/reset-password/<token>` link from a "Forgot password" email crashed with `TypeError: fromisoformat: argument must be str` — a classic PG-vs-SQLite trap (see CLAUDE.md): `password_reset_tokens.expires_at` is a TIMESTAMP column, so psycopg2 returns a `datetime` object where SQLite returns an ISO string, and the route parsed it with `datetime.fromisoformat()` unconditionally. `/confirm-email/<token>` (public registration) had the identical bug on `user_pending_registration.token_expires`. Both now go through a new shared `_as_dt()` coercion helper (the TIMESTAMP sibling of `_as_date()`), which accepts either form and returns `None` on junk so expiry checks fail closed — an unparseable timestamp reads as expired, never as valid. All other TIMESTAMP expiry checks compare in SQL or already coerced (`_session_expires_dt`, field-alert quiet-period), so these were the only two sites. Deploy: main app only.
- `2.34.3` — **Bug fix: forced password change screen rendered blank.** When an admin set "Require PW Change" (or reset a password with "must change at next login"), the user's next login redirected to `/change-password` and got an empty page, leaving no way to complete the change short of an admin clearing the flag. Cause: `templates/force_change_password.html` fills base.html's `auth_content` block (the standalone login-card layout), but base only renders that block when `user` is falsy — and `force_change_password()` passed the freshly-logged-in user, so base took the app-layout branch instead, whose `content` block the template doesn't fill → nothing rendered. The route now passes `user=None` on all three render paths, matching how `forgot_password` (the other logged-out-style page) already does it; the form, live password-rule checklist and flash messages all appear, and the app.js `pwRulesBind` helper loads regardless of layout branch. Deploy: main app only.
- `2.34.2` — **Bug fix: in-training crew no longer counted as qualified in schedule / labor request pickers.** The Crew Skill Tracker's in-training status (`crew_qualifications.status=1`, the half-filled dot) was treated identically to fully qualified (status 2) everywhere outside the tracker: `GET /api/crew-members` returned every qualification row without checking status, so the Labor Scheduler, show-page Labor Requests, and Overhead & Project Crew technician pickers all listed trainees in their "Qualified" group. That endpoint now filters to `COALESCE(status, 2) = 2` (the COALESCE keeps pre-status legacy rows counting as qualified), dropping trainees into the "Other technicians" group until they're marked fully trained. The dashboard skills-summary widget (`/api/dashboard/skills-summary`) had the same flaw in its per-position qualified counts and got the same filter. The Crew Skill Tracker page itself is unchanged — it still renders in-progress dots alongside full qualifications. Deploy: main app only.
- `2.34.1` — **Dashboard search now hides empty sections.** Searching (or date-filtering) on the home screen used to leave every venue column on screen — most showing only a "No matching shows" placeholder — and finding an archived show still meant scrolling to the bottom and expanding the ARCHIVED section by hand. While a filter is active, `filterDash()` (templates/dashboard.html) now collapses venue columns with zero matching shows entirely, hides the whole ARCHIVED section when nothing archived matches, and auto-expands it when something does — collapsing it back when the filter clears, but only if the search was what opened it (a manually expanded section is left alone). Re-enabling a venue pill mid-search re-applies the filter so an empty column doesn't reappear, and the "No matching shows" placeholder is reserved for a venue that is genuinely empty with no filter active. Same behavior in desktop and mobile views (bigger win on the phone's stacked layout, where empty venues pushed results off screen). Deploy: main app only.
- `2.34.0` — **Per-field presence indicators (“who’s in this field” chips + typing dots) and a faster advance sync.** When two people have the same show’s Advance Sheet open, each now sees a small colored initials chip with an animated typing indicator on any field the other person currently has focused, alongside the existing “N people also here” header badge — so simultaneous edits to the same field stop happening by accident instead of by conflict. The chip UI had shipped with the original sync feature but was dead code (the client never reported which field was focused); this release wires `focusin`/`focusout` tracking in `bindAdvanceForm()` (`_focusedField` → the sync poll → `active_sessions.focused_field` → other clients’ `_renderFieldIndicators()`), fixes a DOM leak in the chip renderer before enabling it (it appended a new `.field-presence-row` container every poll without removing the old one), and adds a 400 ms debounced immediate poll on focus change so chips appear for others in about 1.5 s instead of a full poll cycle. The advance-tab sync poll drops from 3 s to **2 s** — measured end-to-end with two sessions: chip visible in 1.55 s, another user’s edit merged in 1.79 s, chip cleared in 2.04 s. 2 s is deliberately the floor: saves are debounced 1.5 s so faster polling can’t deliver edits any sooner, and every poll performs a presence write on the server. Hardening in the same pass: client-supplied `tab`/`focused_field` are clamped to short plain strings at the single `_upsert_active_session()` choke point (they round-trip to other users’ browsers), the other user’s field key is `CSS.escape()`d before use in a selector, an in-flight guard prevents overlapping polls on slow networks, and `POST /account/view-mode` gained a same-origin check (it has no login gate, so that check is its CSRF guard). Deploy: main app only.
- `2.33.0` — **Mobile site (iPhone-first) with a force toggle, and a fully rewritten per-page Help.** (1) **Mobile view:** the same Jinja templates now serve two presentations — there is deliberately **no separate mobile template set** to keep in sync. `_resolve_view_mode()` (app.py) picks the mode per request: a `?site=mobile|desktop` URL override (one-off, great for testing) → the `view_mode` cookie set by the new **“Switch to mobile/desktop site” links in the sidebar footer** (`POST /account/view-mode`; an “(auto)” link clears it) → User-Agent auto-detection (phones get mobile; iPads intentionally get desktop). In mobile mode `base.html` adds `class="mobile-view"` on `<html>`, loads the new `static/css/mobile.css` (every rule scoped under `html.mobile-view`), and renders phone chrome: a fixed top header, a sticky per-show tab strip (Advance / Schedule / Labor / Assets / Post Show / Comments / Export — switches tabs client-side), a bottom Home / Search / Menu tab bar, and the desktop sidebar reused as a slide-in drawer. Phone affordances: 42px+ touch targets, 16px inputs (stops iOS focus-zoom), single-column forms and venue board, wide tables scrolling inside their cards, bottom-sheet modals, iPhone safe-area insets; the desktop icon-rail logic is skipped entirely in mobile view. Verified at iPhone dimensions (390×844) and as forced-mobile in a desktop window; desktop rendering is unchanged. **Rule for future changes (also in CLAUDE.md): check every UI change in both modes** — append `?site=mobile` / `?site=desktop` to flip instantly. (2) **Help modal:** the (?) help was four stale entries; it’s now 30+ accurate per-page entries written from a fresh audit of every template — covering the labor suite, asset suite, admin tools (Audit, Performance, Snapshots, Prism, Sidebar Editor, PDF Designer), viewer pages, and **per-tab help on show pages** that follows client-side tab switches. Fixed wrong content that had drifted from reality (Settings tab names, “AI Import — paste a rider” → AI Extract with file upload, “auto-save on blur” → 1.5 s debounce + Ctrl/Cmd+S, dashboards described as show schedules when they are availability boards) and the dead `/dashboard/` route match; a longest-prefix routing table replaces the old if/else chain, with a maintenance note telling future sessions to update a page’s entry when they change the page. Deploy: main app only.
- `2.32.0` — **Session-expiry warning banner (app login + 12 h gateway) with auto-reload at zero, plus dead-session syslog events.** Nobody should find out their session died by losing a half-typed form. Every logged-in page now runs a client-side **session watchdog** (`_initSessionWatch` in `static/js/app.js`) that tracks the two clocks that can end a working session and warns before either runs out: **(1) the app's DB-backed session** — new read-only `GET /api/session/status` reports the real server-side deadline from `app_sessions.expires_at` (this clock normally *slides*: the existing 5-minute role refresh rewrites `expires_at = now + 12 h` on activity, so it only runs low after a genuine gap — laptop asleep, tab closed overnight); and **(2) the VPS gateway's email-code cookie** — new pre-auth `GET /__gate/status` on the gateway app reads the seconds remaining out of the HttpOnly signed cookie's timestamp (page JS otherwise has no way to see that 12 h *hard* deadline coming). The watchdog **resyncs to the server clocks on every page load, on tab focus/visibility, and every 5 minutes**, and counts down locally in between — so a tab left open keeps aging, and someone returning to it is warned (or bounced) instead of typing into a dead session; background-tab timer throttling is corrected by the focus resync, and expiry is never declared on the local clock alone (it's re-verified against the server, and never while offline). **Warnings appear as a dismissible toast at 15, 10 and 5 minutes remaining** (dismissing snoozes it until the next threshold; it turns red under 60 s). When the app session is the one expiring, the toast offers **"Stay signed in"** — new `POST /api/session/extend` marks the session modified so it re-issues for a fresh 12 h. When the gateway cookie is the one expiring, it offers **"Get new code"**, which opens the email-code form in a second tab — completing it there re-mints the shared cookie and the original tab's next resync clears the warning with no work lost (the gateway clock deliberately cannot be extended in place; periodic re-verification is its design). **At zero the toast flips to "Session ended" and auto-reloads after a 20 s cancellable countdown** — the reload lands on the app login / email gate with `next=` back to the same page; the cancel (×) exists so unsaved text can be copied out first (the existing unsaved-changes `beforeunload` guard also still interposes). The status endpoints are deliberately side-effect-free (no cookie writes, `Cache-Control: no-store`, answer JSON even logged-out so the watchdog gets a clean `authenticated:false` signal instead of a redirect), and the gateway probe only fires on HTTPS origins (plain-HTTP LAN can't be behind the gateway, so it skips the guaranteed 404). **New syslog events** (via the existing `showadvance` logger → journal + optional remote syslog): `SESSION_EXPIRED user_id=… sid=… ip=…` when a browser presents a session that ran out (fires once — the row is deleted), `SESSION_HARVEST count=N` when the hourly maintenance sweep collects sessions that died unnoticed, `SESSION_EXTEND user=…` for the stay-signed-in button, and `GATE_SESSION_EXPIRED ip=…` in the gateway's journal when a previously-valid gate cookie expires on a page navigation (fetch/XHR polls stay silent to avoid spam). Deploy: **both** the main app and the VPS gateway.
- `2.31.0` — **Overtime now accrues per work week (Monday–Sunday), not per whole show.** The 40-hour overtime threshold introduced in 2.25.0 accumulated one technician's hours across the entire show/event, so a long multi-week run hit time-and-a-half far too early. The shared allocator (`_allocate_overtime`) now buckets each technician's shifts by the Monday–Sunday work week containing the shift date (`_ot_week_key`) and resets the accumulator every Monday — hours never carry from one week into the next. Everything downstream inherits the fix automatically because both cost engines (`_calc_labor_cost_for_show` estimates and `_calc_post_show_labor_cost` settlement actuals) share the allocator: the Labor Requests estimate box, the Labor Estimate / Pre-Show Estimate PDFs, the Post-Show tab grid and total, and the Final/Combined Invoice PDFs. All other OT rules are unchanged: 1.5× applies to the labor rate only (per-crew extras such as parking stay 1× even when folded into the rate), training shifts neither bill nor accrue, undated lines still pool together, and the crossing shift is still split with a highlighted "Overtime (1.5×)" line right after it. UI/PDF wording updated to say "per work week (Mon–Sun)".
- `2.29.0` — **Connection-path awareness (internal vs VPS gateway) + gateway-aware logout.** The app now records how each user reached it — `internal` (LAN/direct) or `gateway` (through the public VPS) — plus the real client IP and time, on every login and on the 5-minute session refresh (so it stays current if someone moves between the LAN and the gateway mid-session). Detection uses the trusted-proxy signal (`werkzeug.proxy_fix.orig_remote_addr`, only stamped when the socket peer is a configured `TRUSTED_PROXY_IPS`), so it can't be forged from the LAN. Surfaced in **Settings → System → God Mode** as a new "Last Connect" column (amber GATEWAY / green INTERNAL badge + IP + time), and added to the `LOGIN` audit-log detail and syslog line (`via=gateway|internal`). New `users` columns `last_conn_path` / `last_conn_ip` / `last_conn_at` (auto-migrated). **Logout now evicts the gateway session too:** when a gateway user logs out of the app, `/logout` also expires the gateway cookie (`__Host-321gate`, same public origin), so they land back at the email-code gate instead of the app login behind a still-valid pre-auth. No effect on LAN logouts (the deletion only emits when the gateway cookie is actually present).
- `2.28.0` — **Full-app audit fixes: read-only enforcement, connection-leak hardening, unauth API gating, session/backup/heartbeat hygiene.** From a whole-codebase leak + memory + security sweep (findings unrelated to the 2.27.0 gateway). **Security:** the read-only role is now actually read-only — `is_restricted_user()` was hardwired to `False` when restricted user-groups were removed, so ~16 write routes (save advance/schedule/post-notes, performances, history restore, comments, attachments, pdf-form save, labor requests, new show) guarded only the dead `is_restricted` flag and let `is_readonly=1` accounts write; they now also check `is_readonly`. The dashboard/asset widget-data endpoints (`/api/dashboard/{shows-calendar,skills-summary,asset-calendar,reservation-timeline}` and `/api/assets/availability`) were unauthenticated — they now require a login **or** a valid public-dashboard `?slug=` via one shared `_dashboard_data_access_ok()` gate (the public `/d/<slug>` view passes its slug, so it keeps working). **Connection leaks:** fixed 4 deterministic leaks that skipped `db.close()` on normal flow (`_register_route` duplicate-username, `external_rental_add` validation, `show_page` 404, `show_asset_invoice` PDF-fail), the `db_adapter.connect()` PG-fallback path that leaked a live connection when a post-connect step raised, the `run_field_change_alerts` per-row loop, and the `_send_pdf_email` inner connections. **SMTP:** `_send_email_smtp`/`_send_email_direct` now `quit()` the socket on every path (an `ehlo`/`starttls`/`login` failure used to leak it). **Memory/scheduler:** expired `app_sessions` rows are now harvested by a new leader-gated `run_hourly_maintenance` job (they previously accumulated forever — the login sid-rotation orphaned rows that the per-sid expiry check never reached); the hourly/daily DB backups are gated to one worker per host via a file lock (was 4 simultaneous in-RAM `pg_dump`s per server, overwriting one file); and `stop_cluster_heartbeat()` now joins the old thread so a settings-save stop-then-start can't silently leave a worker with no heartbeat. Deferred by design: the broad try/finally sweep of the remaining ~325 `get_db()` sites that leak only on a raised query, and data-retention policies for `audit_log`/`notifications`.
- `2.27.0` — **VPS gateway pre-auth (email one-time codes) for public access.** New internal API (`POST /internal/gateway/otp/request|verify`) consumed by the companion gateway app in `gateway/`, which runs on a public VPS and requires visitors to receive and enter a 6-digit emailed code — validated against the `users` table (any active account email qualifies) — before any traffic is reverse-proxied over the WireGuard tunnel to the app, where the normal username/password login remains the second factor. Everything is **env-gated and off by default**: the endpoints answer 404 unless `GATEWAY_SHARED_SECRET` is set (constant-time header check + optional `GATEWAY_PEER_IPS` raw-socket-peer allowlist), so LAN deployments are byte-for-byte unchanged. Codes are stored hashed (never plaintext) in the new `gateway_otp_codes` table, expire in 10 minutes, are single-use, and burn after 5 attempts (the attempt is consumed *before* comparison, so parallel guessing across gunicorn workers can't exceed the cap); rate limits (3/email, 10/IP per 15 min) are enforced in the database, not the per-worker memory limiter. Responses never reveal whether an email has an account (constant shape, dummy-hash timing equalization, truncated email hashes in syslog), and the endpoints fail closed on the stale-SQLite-fallback condition like the email scheduler. OTP email send failures appear in Settings → Email → Send Errors (`gateway_otp` rows). Also new: `TRUSTED_PROXY_IPS` middleware honoring `X-Forwarded-For`/`-Proto` only from listed socket peers (bare ProxyFix would let LAN clients forge audit-log IPs and limiter keys), and the session cookie now gains the `Secure` flag per-request when the request arrived over HTTPS — plain-HTTP LAN logins keep today's cookie exactly. New syslog events: `GATEWAY_OTP_REQUEST`, `GATEWAY_OTP_THROTTLED`, `GATEWAY_OTP_OK`, `GATEWAY_OTP_FAIL` (emitted through the existing `showadvance` logger, so they forward to a remote syslog server when Settings → System → Syslog is enabled). Multi-instance redundancy is supported: every server answers `GET /internal/cluster/primary` (200 only while it holds the host-level primary role per the existing cluster election; 503 when secondary or when PostgreSQL is unreachable), and both the gateway's OTP calls and the generated Caddy upstream health checks follow that probe, so public traffic fails over with the election. The gateway ships with a standalone idempotent installer (`gateway/install.sh`, also the update path) that generates the Caddyfile from the `GATE_APP_INTERNAL_URLS` server list. See `GATEWAY_DESIGN.md` (architecture) and `gateway/README.md` (VPS theory of operation, install runbook, and a plain-English handoff guide).
- `2.26.1` — **Overhead & Project Crew: "Change Date" is now per sub-group (project), not per day.** The day header's Change Date button moved every sub-group on that date at once; it has been replaced by a Change Date button on each sub-group's title row (next to Quick Fill / + Add Labor Line), so a single project — e.g. one of three sub-groups on a Thursday — can be moved to another day without dragging the rest of the day along. The prompt names the project being moved, the From/To filter auto-widens so the moved group stays visible, and the server (unchanged `PUT /api/overhead-crew/groups/<id>`) still cascades the new `work_date` to every labor line under the group. Also hardened that endpoint's connection handling with `try/finally` (same leak-hardening pattern as 2.18.0/2.19.2) — previously an exception mid-update leaked a PostgreSQL connection per failed request.
- `2.26.0` — **Editable asset rental periods (date-only, bounded to the show window) + repricing.** The RENTAL PERIOD of an asset line can now be edited in place — on the show's Assets tab and on the Asset Approvals portal — instead of being fixed at add time. Periods are plain **date ranges**: the API now serialises rental dates as ISO dates (no more "Fri, 24 Jul 2026 00:00:00 GMT" timestamps, which PostgreSQL date columns produced through Flask's JSON encoder). Rental dates are **bounded to the show's production window** (load-in → load-out from the advance page, falling back to performance dates then the show date): the date pickers carry min/max and the server rejects out-of-window dates on both add and edit (a new shared `_show_rental_window()`/`_clean_rental_dates()` pair — the same window that supplies the rental defaults). Because the per-unit locked price is the rate-card formula over the rental duration, **changing the window re-locks the price** for the new duration (smart-cap daily/weekly math, consumables unaffected); any manual approver override was priced for the old window, so it is cleared and the usual approval reset flags the line for re-review — the approvals page updates the price cell, restore button and line total in place. Editing keeps all existing server-side enforcement: per-type availability, unit-pinned booking conflicts, System/Package component shortages, and the concurrent-writer rollback paths (which now also restore the price columns). Range edits are fluid: dragging start past end pulls end along (and vice versa) rather than erroring. Qty/notes edits on legacy lines whose dates predate the current show window are still allowed — the window check only runs when dates are actually being changed.
- `2.25.0` — **Technician overtime (40h per show/event) + per-day covering PM & day notes.** (1) **Overtime:** hours one technician works beyond **40 on a single show/event** now bill at **time and a half**, accumulated by total hours (never by days worked). The split is computed in the shared cost engines (`_calc_labor_cost_for_show` for estimates, `_calc_post_show_labor_cost` for settlement actuals), so it appears everywhere automatically: the Labor Requests estimate box, the Labor Estimate & Pre-Show Estimate PDFs, the Post-Show tab, and the Final/Combined Invoice PDFs — each OT portion as its own highlighted **"Overtime (1.5×)"** line right after the shift that crosses 40. Before scheduling, lines are grouped into technician tracks by scheduled crew member, else requested name, else per-position slot (the Nth line of a position each day is assumed to be the same tech across the run); settlement groups by the actual scheduled crew. The 1.5× premium applies to the **labor rate only** — per-crew pass-through charges (e.g. parking passes), including when folded invisibly into the hourly rate, ride on OT hours at 1× and are never multiplied. Training shifts never accrue OT. The Post-Show tab now reconciles its on-page grid and total against a new authoritative endpoint (`GET /shows/<id>/post-show-labor/cost`) so the page always matches the invoice PDF. (2) **PM on duty per day:** a new `show_labor_days` table stores, per show per work-date, a **covering PM** (picked from the same Production contacts pool as the show's PRODUCTION MANAGER field) and **day notes**. Both are editable from each day-block header on the show's Labor Requests tab and on the Labor Scheduler, travel with the day when it's re-dated, and surface on the **Labor Overview** (covering PM replaces the show PM with a "day" badge; day notes render alongside the show's labor notes) and in the scheduler API (`labor_days` per show). Endpoints: `GET/PUT /shows/<id>/labor-days`, `GET /api/production-managers`.
- `2.24.0` — **MOTD / site-message read receipts, plus a duplicate-banner fix.** (1) **Who has seen & dismissed each message:** a new `site_message_views` table records the first time each user is served a banner (tracked in `/api/messages`, the endpoint the browser actually renders from, via idempotent `INSERT OR IGNORE` so the original `seen_at` wins). Dismissals were already tracked in `site_message_dismissals`; this adds the missing "seen" half. Settings → Site-Wide Messages now shows a **"👁 seen · ✓ dismissed"** count per message, and a new admin-only endpoint (`GET /settings/messages/<id>/receipts`) powers a **Read Receipts** modal listing exactly which users viewed and which dismissed each message, with timestamps. (2) **Bug fix — MOTD showed twice on the home screen:** the dashboard rendered site messages server-side *and* `base.html` rendered the same messages globally into `#site-msg-container` (loaded via `/api/messages`), so every banner appeared twice on `/dashboard`. The dashboard's redundant server-side block (and its `dismissMotd` handler / `motd_messages` route argument) is removed; the single global banner path is now the only renderer.
- `2.23.0` — **Pre-show labor & asset estimating (client quoting before anything is scheduled).** Previously a show's labor carried no dollar value until a technician was scheduled, so there was no way to quote a client up front. This release adds a full estimate path. (1) **Estimate rate resolution:** the Staffing tab's "Estimated Labor Cost" box now produces real numbers before scheduling. Each labor line is priced by its position's **special rate** (`job_positions.override_rate`) when set, otherwise the **highest standard technician rate** — `_estimate_hourly_rate()` = `MAX(hourly_rate)` across pay-rate levels flagged for estimating. Once a tech is actually scheduled, that line switches to the assigned tech's real rate; still-unscheduled lines are tagged **"est."** in the table and PDFs. (2) **Include/exclude rate levels from estimates:** a new `pay_rate_levels.include_in_estimate` column (default on) with an **"In Estimate"** toggle column in Settings → Pay Rate Levels, so test/placeholder levels (e.g. an $834/hr "Super Technician") can stay in the system for testing without ever becoming the rate an estimate reaches for. Toggling writes a `PAY_LEVEL_ESTIMATE_TOGGLE` syslog line (and a `PAY_LEVEL_EDIT` audit entry). (3) **Per-crew billable extras + "fold into hourly rate" on the estimate:** the picker and fold toggle (previously only on the Post-Show tab) are surfaced next to the estimate box, sharing the same per-show settings — the estimate now honours both, using `_calc_labor_cost_for_show()` which was extended with the fold branch and now counts every chargeable (non-training) requested line as crew rather than only scheduled ones. (4) **Labor Estimate PDF:** an export button in the estimate box generates a branded labor estimate quote (`/shows/<id>/labor-estimate.pdf`, `LABOR_ESTIMATE_EXPORT` syslog). (5) **Pre-Show Estimate PDF:** a 5th card under Export & Files generates a **combined labor + asset estimate/quote** (`/shows/<id>/pre-show-estimate.pdf`, `PRE_SHOW_ESTIMATE_EXPORT` syslog). (6) **Assets "Invoice PDF" → "Asset Estimate PDF":** the Assets-tab button, the PDF's title/subtitle, and its download filename are relabelled as an estimate (route path and internal `asset_invoice` layout key unchanged). (7) **UI polish:** the Export History re-download control is now a labelled "↓ Download" primary button instead of a bare glyph; and the Post-Show Actual Labor "billed @ rate" (the folded effective rate) is rendered large, bold and in the accent color instead of tiny grey text.
- `2.22.0` — **Four scheduler/billing improvements plus a post-show labor fix.** (1) **Asset Approvals — "Hide shows with no requests" filter:** a toolbar checkbox on `/assets/approvals` collapses the "No requests" empty shows out of the list so the approver sees only shows that actually have assets/external rentals to review. Purely client-side, persisted in `sessionStorage` so it survives the full-page reloads that approve/add/remove trigger. (2) **No-labor alerts for schedulers:** a new leader-gated APScheduler job (`run_no_labor_alerts`, top of every hour, acts during the shared `pdf_email_send_hour`) warns schedulers about active shows approaching their date with **no labor requested yet**. Two independent, configurable windows (default 14 days and 7 days out), each firing once per show via all-time dedup in `email_send_log` (`trigger_type='no_labor'`); delivery is **both** a single digest email to all schedulers that lists every due show (the breakdown) and a per-show in-app notification linking to that show's Labor Requests. Settings live in Settings → Email → "Labor — No-Request Alerts" (enable + two day thresholds). Mirrors the scheduled-PDF-email architecture exactly, including the stale-SQLite-fallback guard. Adds the `NO_LABOR_ALERT_SENT` syslog action. A **"Shows without labor" subpage** (`/labor-scheduler/no-labor`, linked from the Labor Scheduler header) shows the same backlog as a live list any time — every active show with no labor requested, with its date, days-out, venue and PM, and an "Add labor" link straight to each show (upcoming + undated by default; a toggle includes past-dated shows). (3) **Load-in/out auto-fill:** on a show's advance, when the load-in/out window is blank but the show has performance dates, the earliest show date is assumed as load-in and the latest as load-out (a single show date makes them the same day); and typing a load-in date auto-fills a still-blank load-out to match. Both only fire when the field is blank, so they never overwrite a window someone set. (4) **Paperwork branding:** the Advance Sheet and Post-Show Final Invoice PDFs now match the Production Schedule's branding — navy `#1a4a7a` structural color, gold `#B8840A` accent, Arial, the Dr. Phillips Center identity and logo treatment (the invoice previously used an off-brand orange `#F57F20` / `3·2·1→THEATER` look). (5) **Bug fix — post-show labor re-sync now backfills a missing crew name/rate:** a labor line flagged scheduled before a tech was assigned snapshotted into the Post-Show "Actual Labor" table with a blank tech name and unresolved rate; "Re-sync from Schedule" previously only inserted new lines, so the gap was unrecoverable. Re-sync now also refreshes already-pulled lines that have since gained a crew assignment (backfilling the name, and the rate only when the PM hasn't already entered one), and reports how many lines it updated.
- `2.21.0` — **Labor Scheduler now groups each show by date.** A show that spans multiple days now renders one day-block per work date inside its section (mirroring the show staffing view) instead of cramming every date into a single table — each block has a date header, its own "+ Add Line" (new lines inherit that day's date), and an editable date input that re-dates every line in the block at once (the way to correct mis-dated lines). A "+ Add Day" button on the show header adds a new empty day-block, and the redundant per-row DATE column is dropped from show blocks (the block header carries the date; overhead sections keep their inline date column). Backend: the labor-request PUT now accepts `work_date` so a line/day can be re-dated. Shows with no lines still get one empty day-block so the first line can be added.
- `2.20.0` — **Labor Scheduler week navigation + responsive layout, plus two fixes.** (1) New ← Prev Week / This Week / Next Week → controls on the Labor Scheduler snap the From/To range to a whole Monday–Sunday work week (mirrors Labor Overview's week jump); the From/To inputs stay editable for custom multi-week ranges. (2) **Bug fix:** "+ Add Line" now dates a new labor line to the *show's own date* instead of the loaded range's start date, which previously mis-dated lines for any show that wasn't on the first day of the window (the row's date is still editable, and an undated show still falls back to the range start). (3) **Layout fix:** wide tables (scheduler / overview) now scroll horizontally inside their card instead of being clipped off the right edge on smaller windows, so the far-right columns — including the per-row delete × (which already existed but was getting cut off) — stay reachable; the sidebar is now collapsible to an icon rail (chevron at the top, preference saved in localStorage) and on narrow viewports (≤900px) it shrinks to that rail instead of disappearing entirely, handing the freed width to page content.
- `2.19.5` — Merge Duplicates moved off the homepage: the admin-only Merge Duplicate Shows tool now lives in the Settings tab bar (next to Prism Sync / Sidebar Editor, same admin-only route), the homepage header keeps just New Show, and the merge page's back link points to Settings.
- `2.19.4` — Combined Invoice… button removed from the Post Show tab as well — the sidebar entry (under Settings) is now the single way in. The page's `?preselect=` parameter still works for direct links/bookmarks.
- `2.19.3` — Export & Files polish: the four export cards (Advance, Schedule, Post-Show Report, Final Invoice) now sit in one row of four instead of 3 + 1 (two-up below 1200px, single column below 900px as before), and the Combined Invoice… link is removed from the Final Invoice card — it remains on the Post Show tab and in the sidebar under Settings.
- `2.19.2` — **Bug fix: sidebar global search dead on PostgreSQL.** Every query to `/api/search` 500'd with `operator does not exist: date ~~ unknown` because the shows query ran `show_date LIKE ?` against a `DATE` column — fine on SQLite (dates are stored as text), invalid on PG — so the search box silently did nothing after the PostgreSQL migration (the frontend swallowed non-OK responses). Fixed with `CAST(show_date AS TEXT) LIKE ?` (portable, date-fragment searches like "2026-07" work again); also fixed the latent crash right behind it (PG returns `date` objects, so the result sub-label `join` would have raised `TypeError`), the endpoint now closes its DB connection in `try/finally` (same leak-hardening as 2.18.0), and a failed search now shows "Search isn't responding" in the results panel instead of failing silently. Verified end-to-end on PostgreSQL 16 (reproduced the 500, then name/venue/date/contact/barcode-path searches green, both access-control branches) and on SQLite.
- `2.19.1` — Combined Invoice builder now defaults to **Active** shows: the status filter starts on Active instead of All statuses, so archived shows are hidden until you ask for them. Exception: arriving with an archived show preselected (via a show's "Combined Invoice…" button) automatically widens the filter back to all statuses so the preselected show isn't hidden. Archived shows remain fully searchable and billable — only the default filter changed.
- `2.19.0` — Asset DB Tools + phantom "group" assets fixed in the show picker: (1) **Bug fix — group rows no longer appear as pickable assets**: a parentless asset type that has children is really a tree *group* (the middle column of /assets), but `/api/asset-types` still returned it, so the show page's Add Asset search offered it as a bogus $0.00/day duplicate of its own children — exactly what happened when a type was created without a group and the real type was later parented under it (two "Vibraphone" cards, one real). Group rows are now excluded server-side using the same parentless-with-children rule the Asset Manager search already used client-side; standalone parentless types (no children) remain pickable. (2) **Asset DB Tools** (`/assets/db-tools`, linked from the Asset Manager header, asset-manager/content-admin/admin only) — raw but column-whitelisted access to every asset-side table (`asset_categories`, `asset_types`, `asset_items`, `show_assets`, `asset_type_system_members`, `warehouse_locations`, `asset_logs`, `asset_maintenance`) for fixing rows the finder can't reach: browse/search any row including retired and malformed ones (with role badges GROUP/LEAF/STANDALONE/SYSTEM and live reference counts), edit whitelisted columns with FK validation and parent-cycle protection, hard-delete with reference guards (rows referenced by show lines or child types are blocked with an explanation; cascade-style deletes require an explicit Force step that spells out what goes), **Merge** a duplicate type into the real one (units, show lines with locked prices, system links and memberships repointed, then the stray row deleted), and **Move children** to re-home everything filed under an accidental group. (3) **Integrity scan** on the same page — one-click anomaly report: group rows that also look like assets (the Vibraphone case), duplicate names within a category, types stranded under retired groups, types with missing categories/parents, available units under retired types, orphaned units/show lines, and broken system-member links — each finding jumps straight to the offending rows. (4) Every DB Tools mutation writes audit entries with before/after snapshots under the standard entity types (asset_log/asset_maintenance added to the undo map), so edits and deletes are undoable from /admin/audit; show-line edits/deletes also re-run the asset-approval reconciliation so approval state stays honest. Verified end-to-end on PostgreSQL 16 and SQLite (44-check scenario suite reproducing the original bug report).
- `2.18.2` — Sidebar polish: (1) **Anchored footer** — the user/logout footer (and the brand + search header) no longer scroll with the nav; scrolling moved from `.sidebar` to `.sidebar-nav`, so on short windows the links scroll behind the pinned footer (thin translucent scrollbar styled for the blue gradient). (2) **Compact link spacing** — sidebar links pack tighter by default; a new **Spacing** setting in the Sidebar Editor (Compact / Comfortable) controls it for everyone, stored as `density` in the `nav_layout` JSON (older saved layouts without the key coerce to compact; invalid values coerce too, never reject).
- `2.18.1` — Sidebar cleanup: **Prism Sync**, **PDF Designer**, and the **Sidebar Editor** are no longer sidebar items — they're admin tools, so they now live in the Settings tab bar instead (Prism Sync and Sidebar Editor for admins, PDF Designer for content admins, matching each page's existing route permission — page URLs and permissions unchanged). The three entries are removed from the sidebar catalog entirely, so any saved sidebar layout prunes them automatically on next load; the default sidebar shrinks to Dashboards / Labor / Assets / Settings (with Combined Invoice still nested under Settings). README Prism guide updated (Settings → Prism Sync).
- `2.18.0` — Final Invoice on Export & Files + arts-group PostgreSQL fixes: (1) **Final Invoice export card** — the show's Export & Files tab gains a Final Invoice PDF card (Export + Combined Invoice… link) so the post-show billing invoice is reachable from the same place as the other PDFs; the Post Show tab buttons are unchanged. (2) **Bug fix — Arts Groups settings 500'd on PostgreSQL**: adding a group returned "Internal server error" and opening the edit dialog showed "Failed to load group" because the contact/notes columns (`primary_contact_*`, `notes`) and the `arts_group_contacts` table had only ever been added to the SQLite schema/migrations — never to `PG_SCHEMA` or `migrate_db_postgres()` (syslog showed `UndefinedColumn: primary_contact_name`). Existing PG databases heal automatically on the next startup via idempotent `ADD COLUMN IF NOT EXISTS` backfills + table create; both arts tables are also now included in the SQLite→PostgreSQL data-copy order so a fresh migration no longer silently drops them. Verified against a real PostgreSQL 16 instance (reproduced the error, ran the migration twice, exercised every endpoint's SQL through db_adapter). (3) **Stability — connection-leak hardening**: every arts-group route and the Final Invoice generator now close their DB connection in `try/finally`; previously any exception (like the UndefinedColumn above) leaked a PostgreSQL connection per failed request until garbage collection. (4) **Syslog/audit coverage** — arts-group *contact* add/edit/delete now write `ARTS_GROUP_CONTACT_ADD/EDIT/DELETE` audit entries (with before/after snapshots, undo-capable) and syslog lines, matching the existing `ARTS_GROUP_*` actions. (5) **Latent bug fix — EDIT/DELETE audit rows silently dropped on PostgreSQL**: end-to-end testing revealed that any audit entry carrying a before/after row snapshot was never written on PG — snapshots contain `datetime` objects there (SQLite returns strings), `json.dumps` raised, and `log_audit`'s never-raise guard swallowed it, so every snapshot-bearing EDIT/DELETE audit entry (and its undo capability) was lost while plain ADD entries and syslog lines still appeared. `log_audit` now serialises with `default=str`, restoring audit/undo coverage for all entity types on PG. Both fixes verified end-to-end through the real Flask app against PostgreSQL 16 (startup self-heal, all endpoints, audit rows with snapshots, no connection growth across 150 requests including error paths) and smoke-tested on SQLite.
- `2.17.2` — Labor Scheduler: Overhead & Project Crew sections are now interleaved with show sections in one top-to-bottom chronological list (previously all shows rendered first with overhead dumped at the bottom behind a banner). Each section sorts by its earliest labor date in the range (shows added via "add labor to existing show…" with no lines yet still surface at the top); same-date ties render shows before overhead. Overhead sections keep their identity inline via a purple **OH / PROJECT** badge and a distinct section icon in place of the old banner.
- `2.17.1` — Bug fix: Document Viewer edit dialog opened with all saved venue/doc-type selections blank once a user had venues saved. `|tojson` emits double quotes, and the Edit button carried its `data-venues` / `data-doc-types` payloads inside double-quoted attributes — the browser truncated them at the first quote (`data-venues="["`) and the dialog's `JSON.parse` silently fell back to empty, so reopening showed nothing checked (and re-saving from that state would wipe the selections). Attributes are now single-quoted (same class of bug as the 2.16.1 Prism checkbox fix); also fixed the identical latent pattern on the Skill Tracker's `data-quals` attribute. Verified by HTML-parsing the rendered page: full JSON arrays now reach the browser intact.
- `2.17.0` — Prism status tags on shows + optional auto-import: (1) **Status tag** — new `shows.prism_status` column; importing a Prism event stamps the show with its event status, shown as a colored tag (HOLD amber, CONFIRMED green, settlement states dim) on homepage show cards and today cards, and the sync keeps it current — when a hold is confirmed in Prism, the next sync flips the tag and reports "updated the Prism status tag on N show(s)". A one-time backfill fills the tag on shows imported before this release. This is the single sanctioned field the sync writes to a real show (documented in CLAUDE.md). (2) **Auto-import** — new opt-in `prism_auto_import_enabled` setting: each sync imports every future-dated NEW staged event as a 321T show exactly like a manual Import (hidden venues excluded — they arrive pre-ignored; name+date duplicates are auto-ignored instead of retried forever; capped at 200/run), attributed to `auto-import`. (3) Help panel, README guide section, and sync result messages updated to match.
- `2.16.1` — Prism fixes + documentation: (1) **Bug fix — venue Visible checkboxes did nothing**: the checkbox handler used `|tojson` (which emits double quotes) inside a double-quoted HTML attribute, so the browser truncated the handler and clicks were silently lost; attribute is now single-quoted per the Flask-documented pattern. (2) Renamed the events-toolbar *Restore* button to **Restore to New** with tooltips on all three actions (it moves selected IGNORED events back to NEW — the undo for Ignore; it never touches shows). (3) New collapsible **"How this page works"** panel on /prism documenting the sync model, the NEW/IMPORTED/IGNORED lifecycle, buttons, badges, venue-visibility semantics (including why panel counts don't drop when hiding), and the troubleshooting tools. (4) README gains a full **Prism FM Integration** section under the Admin & Settings Guide.
- `2.16.0` — Prism venue catalog + per-venue visibility filter: every sync now also pulls Prism's venues API into a new `prism_venues` staging table (name, city/state, stages with capacities, active flag, raw payload) and the `/prism` page gains a collapsible **Venues & Stages** panel documenting everything found — catalogued stages, stage-less pseudo-venues (Prism reports things like "Holidays" as venues), and any venue names seen only on events — each with its staged-event count. Unchecking *Visible* on an entry filters its events from the staged list, sweeps its not-yet-imported NEW events to Ignored, and makes future syncs stage its events pre-ignored, so junk venues disappear in one click without ever losing data (imported rows are never touched; "Show hidden venues" + Restore reverses everything). The hidden set persists in `app_settings.prism_hidden_stages` (auto-saved, audited); sync results report an auto-ignored count.
- `2.15.2` — Prism API troubleshooting tools: (1) **`prism_bridge/fix_sdk_remove_genres.js`** — one-command workaround for Prism's API rejecting SDK 1.1.2's events query (`Unknown argument "genres" on field "emsList"`); strips the two `genres` lines from the installed bundle with a `.orig` backup, idempotent, refuses on unexpected SDK contents. Prefer a newer vendor tarball when available (see prism_bridge/README.md → Troubleshooting). (2) **"Raw API Fetch" button on /prism** — live 7-day events fetch returning the exact request arguments, the bridge/SDK exchange trace (timing, sizes, stderr chatter), and the raw JSON response, without writing to staging. (3) Sync debug logs and Test Connection now record the full bridge exchange (request args, duration, response bytes, SDK stderr) instead of stderr-on-failure only.
- `2.15.1` — PostgreSQL fixes for the Prism module + two latent infrastructure bugs it exposed, all verified against a real PostgreSQL 16 instance: (1) `/prism` 500'd on PG because psycopg2 interprets a literal `%` (`LIKE 'prism_%'`) as a placeholder when a params tuple is passed — the pattern is now bound as a parameter, **and** `db_adapter.execute()` passes `None` to psycopg2 when there are no params, which also repairs `reload_syslog_handler()` (same literal-`%` query — syslog settings had been silently failing to load on PG deployments). (2) The Prism stale-row cleanup contained a literal `?` inside a SQL string ("worker died?") that db_adapter blindly rewrote to `%s` — message now bound as a parameter, and the sync's preflight phase is wrapped so any failure returns a clean JSON error instead of a 500. (3) `init_db.py`: fresh `--init-postgres` could never complete because `PG_SCHEMA` isn't FK-ordered and a single-transaction pass rolled back all prior creates on each failure — schema statements are now applied with per-statement commits and multi-pass retry (`_apply_pg_schema`), used by both init and `migrate_db_postgres()`; also removed a semicolon inside a schema comment that the naive `;`-split turned into a syntax error, which had silently prevented `prism_events` from being created. CLAUDE.md documents all three PG-only traps.
- `2.15.0` — **Prism FM integration (sandboxed)**: new admin-only `/prism` page pulls the building schedule from Prism (the venue's primary scheduling system) into a staging area — a manual **Sync Now** button and an optional once-daily auto-sync each look `prism_lookahead_days` (default 365) ahead and upsert events into a new `prism_events` table keyed on Prism's event ID, so re-syncs update in place and never duplicate. Staged events are listed with search/state/past filters and NEW / IMPORTED / IGNORED states plus debug badges (CHANGED IN PRISM after import, NOT IN LAST SYNC for events that vanished from the feed); selected rows can be explicitly **imported** into 321T — creating a normal show with per-date performances (times included), advance-sheet seeds, venue mapped against the Settings venue list, and a SHOW_CREATE audit entry — with a duplicate guard that skips events matching an existing show's name + date. Nothing outside the staging tables is touched until an import is clicked. The module is isolated in `prism_module.py` + `prism_bridge/` (Node bridge scripts wrapping the official `@prismfm/prism-sdk`, architecture validated in the PrismSDKTest project; see `prism_bridge/README.md` for the one-time SDK install) and wired into `app.py` by a single `register()` call plus one leader-gated scheduler job that refuses to run on a stale SQLite fallback (same safety pattern as scheduled PDF emails). Every sync writes a `prism_sync_log` row with counts and a capped debug log, surfaced in the page's Sync History panel together with an Environment panel (Node.js / SDK / token / DB checks) and a live **Test Connection** button. Settings (enable, API token, schedule hour, lookahead, event-status filter, bridge dir/timeout) live in `app_settings` and are edited on the page itself. Requires Node.js ≥ 18 on the server only if the integration is enabled.
- `1.x` — Initial release through security hardening and red team audit
- `2.0.0` — Asset Manager (inventory tracking, rental pricing, show reservations, external rentals), Performance Company field, version numbering system
- `2.1.0` — User registration with CAPTCHA, password recovery via email, pending registration approval workflow, in-app git update system with rollback, site-wide messaging (MOTD/maintenance/alerts with dismissal), AI session concurrency management, asset availability dashboards (public/private), asset usage reports by company/date range, Dashboards and Asset Reports in sidebar nav
- `2.2.0` — Asset invoice PDF export, MOTD cards on dashboard home page, admin email notifications (new registration + asset over-allocation), password strength meter on register/reset, scheduled_for field in site messages, message Scheduled/Expired status display, read-only badge in users table, email + is_readonly in Add User form
- `2.2.1` — Security hardening: HTML sanitizer on message body_html (prevents stored XSS), access control on /api/assets/availability (respects show permissions for restricted users), unified registration error messages (prevents username enumeration), rate limiting on /register (10/min) and /forgot-password (5/min), exception details no longer exposed to users
- `2.3.0` — Asset Manager enhancements: condition rating (excellent/good/fair/poor/retired) per unit, supplier/vendor name and contact per item type, warranty expiry date, year purchased, purchase value, straight-line depreciation with live remaining-capital calculator, per-unit maintenance log (note/damage/service/usage entries with date, author, and body)
- `2.4.0` — Admin "View As" role switcher: admins can preview the site as Content Admin, User, or Read-only without logging out; amber preview banner shown while in preview mode; one-click return to admin
- `2.4.1` — Soft-retire instead of hard delete: asset types and individual units can only be retired (never deleted); full history preserved permanently; dedicated Retired Assets archive page (/assets/retired); show/hide retired toggle in Asset Manager; category delete blocked while types exist
- `2.4.2` — Asset Manager sort and search: sort type tree by name, unit count, or rental cost (asc/desc); filter units in items modal by barcode with leading-zero tolerance (normBarcode)
- `2.5.0` — Global site-wide search: persistent search box in sidebar (/ or Ctrl+K to focus) searches shows (access-controlled), contacts, asset types, and barcodes; grouped results panel with keyboard navigation (↑↓ Enter Escape); `<mark>` highlight on matching text; leading-zero barcode tolerance client- and server-side
- `2.5.1` — Security patch: XSS fix in Retired Assets JS template literals (esc() helper); rate limiting on /api/search (60/min); max query length guard; log_date ISO format validation; syslog coverage for ADMIN_VIEW_AS, ADMIN_VIEW_AS_RESET, ASSET_LOG_ADD, ASSET_LOG_DELETE
- `2.6.0` — RentalWorks bulk import script (`import_assets.py`): one-time migration from RentalWorks exports into Asset Manager with full 3-tier hierarchy, container/kit linking, daily+weekly rates, depreciation dates, and replacement costs. Kit/container feature: items can be flagged as containers and linked to their contents. Load-in/load-out dates on shows for smart asset rental pricing (weekly rate applies when load period ≥ 7 days; daily × days otherwise). Sidebar redesign: gradient background, scaled-up nav items, pill-style active state.
- `2.7.0` — PostgreSQL dual-schema support: user/auth tables live in a `shared` schema (reusable across apps) while theater-specific tables live in an `app` schema (default `theater321`). Database credentials stored in gitignored `db_config.ini`. CLI commands for schema init and SQLite→PostgreSQL data migration. Settings UI simplified to read-only database status. Fixed schema creation bug that prevented PostgreSQL init.
- `2.8.0` — Labor Scheduler: new cross-show scheduler view (`/labor-scheduler`) aggregates labor requests across every show in a chosen date range, grouped by show. Schedulers tick a per-row checkbox as positions are confirmed (TCO'd) and pick the actual technician from the crew roster (qualified-first dropdown) — stored separately from the PM's originally-requested name. Scheduled status and scheduled tech flow back to each show's Labor Requests tab as read-only columns so PMs can see progress. Per-request `work_date` lets multi-day runs track one labor request per day. New `scheduler_group` user-group type so admins can grant scheduler access without giving full staff privileges. Adds `LABOR_SCHEDULED` audit action with syslog coverage.
- `2.8.1` — Labor Requests UX: reorganised the Labor Requests tab so labor is grouped into **day blocks** instead of a wide table with a date column on every row. Each day block has its own date picker in the header that retimes every row under it, **+ Add Request** to append rows inside the day, **Clone to…** to duplicate a fully-populated day to another date (for multi-day runs), and **Delete Day** to drop the day plus its rows. Quick Fill continues to apply across rows in any day. No schema change — rows still carry `work_date` internally; the UI just groups them.
- `2.9.0` — Nine feature updates and fixes: (1) Per-contact email-type flags (Advance, Production, System) replacing single Recipient toggle — `_send_pdf_email()` selects recipients by type; (2) Pay Rate Levels admin UI in Settings → Technicians, per-technician level assignment, per-position rate override, estimated labor cost summary on Labor Requests tab, combined post-show invoice PDF (assets + external rentals + labor); (3) Job positions nested by venue — venue list in Settings syncs position categories automatically; (4) Registration bug fix — pending registrations shown regardless of email confirmation status; (5) User management edit — name/email/role/readonly editable inline; (6) Hide from PM moved from show add-asset flow to per-asset-type admin setting in Asset Manager; (7) Dashboard nav renamed to Home; (8) Dashboard availability API auth fix (public dashboards no longer error with "unexpected token"); (9) Asset usage report gains venue, asset category, and asset type filters.
- `2.14.1` — Internal cleanup (no behavior change): extracted the duplicated assets+external-rentals fetch/subtotal logic and the performance-company lookup shared by the asset invoice and the final invoice into `_fetch_show_assets_and_externals()` / `_show_performance_company()`; expanded the `app.py` module header documenting the file's responsibilities and conventions.
- `2.14.0` — Post-show billing + duplicate-show tools: (1) **Actual Labor on the Post-Show tab** — scheduled labor lines are auto-snapshotted into a separate `post_show_labor` table (pre-filled with their scheduled in/out/lunch times) the first time the post-show data is opened, so PMs tweak actuals to bill instead of starting from scratch; the labor scheduler is never mutated, add/delete is per-show, and the snapshot runs once so edits survive reloads. A "Re-sync from Schedule" button pulls in lines scheduled later. (2) **Final Invoice** — the combined post-show invoice now bills *actual* labor, hides the technician name, shows position/hours/breaks → cost, and is organised into Internal Assets, External Assets & Costs, actual labor, and a grand total. (3) **Merge Duplicate Shows** (`/admin/merge-shows`, admin only) — when one event was entered twice, move the duplicate's labor, post-show labor, assets, external rentals, performances, comments and files onto the keeper (labor keeps its date so a second day becomes its own day block), fill only the keeper's *blank* advance fields from the duplicate (side-by-side compare shown first), then delete the duplicate. (4) **Move a file to another show** — per-attachment "Move to another show" action (admin). Adds `POST_SHOW_LABOR_*`, `SHOW_MERGE`, and `ATTACHMENT_MOVE` audit/syslog coverage. Schema migrations are idempotent (`post_show_labor` created on startup via `migrate_db` / `migrate_db_postgres`).
- `2.11.0` — Six changes: (1) **DB-backed sessions** — Flask sessions moved from signed cookies to a server-side `app_sessions` table in the shared schema; the cookie now carries only a 256-bit random sid. Two apps pointed at the same PostgreSQL database share login state. Set `DISABLE_DB_SESSIONS=1` to revert; set `SESSION_COOKIE_SECURE=1` on HTTPS deployments. Sid is rotated on login (session-fixation defense) and the server never adopts client-supplied sids it doesn't already know. See `SHARED_SESSIONS.md` for the porting guide for the companion app. (2) **Schedule template apply prompt** — picking a template when the day already has timeline entries now asks Replace / Merge / Cancel instead of silently wiping them. (3) **Empty timeline cleanup** — removed the auto-generated "15:00 — 16:00 — Crew Called" placeholder row that used to appear whenever a day had no labor entries. Timeline rows now auto-sort by start time on edit and after a template is applied. (4) **Multi-select auto-check** — new per-field `auto_select_visible` toggle: when conditional filtering narrows a multi-select to ≤ 2 options, those options are pre-checked (won't override choices the user already toggled). (5) **Labor Scheduler — Add Show / Pick Show** — two new entry points in the scheduler header: a modal that creates a barebones show (name, PM, date, time, venue) so labor can be scheduled before the PM advances it, plus a dropdown of active shows in the visible range that have no labor entries yet. The labor-scheduler list API gained an `include_show_ids=` param to pull in such shows as empty sections. (6) **Document Viewer role** — `users.is_document_viewer` is a stricter variant of read-only with two JSON allow-lists (`viewer_venues`, `viewer_doc_types`). A `@before_request` gate redirects viewers to `/viewer` and the sidebar collapses to "Documents" + "Log out". Viewers see only PDFs whose venue and doc-type match both allow-lists. Document access writes a `VIEWER_DOC_ACCESS` syslog entry. Flipping the flag in admin invalidates the user's existing sessions so the new gate takes effect immediately. Adds the `auto_select_visible` and `is_document_viewer` / `viewer_venues` / `viewer_doc_types` columns; schema migrations are idempotent.

---

## Table of Contents

1. [Version Numbering](#version-numbering)
   - [Rules for AI coding sessions](#rules-for-ai-coding-sessions)
2. [System Requirements](#system-requirements)
   - [WeasyPrint system dependencies (Ubuntu/Debian)](#weasyprint-system-dependencies-ubuntudebian)
3. [Installation](#installation)
   - [Updating](#updating)
4. [Deployment Targets](#deployment-targets)
5. [First Login](#first-login)
6. [User Guide](#user-guide)
   - [Home (Day Timeline)](#home-day-timeline)
   - [Shows Board](#shows-board)
   - [Search & Tags](#search--tags)
   - [Advance Sheet](#advance-sheet)
   - [Production Schedule](#production-schedule)
   - [Post-Show Notes](#post-show-notes)
   - [Labor Requests](#labor-requests)
   - [Labor Scheduler](#labor-scheduler)
   - [Labor Overview](#labor-overview)
   - [Skill Tracker](#skill-tracker)
   - [Overhead & Project Crew](#overhead--project-crew)
   - [Assets Tab](#assets-tab)
   - [Asset Availability Dashboards](#asset-availability-dashboards)
   - [Piano Tuning](#piano-tuning)
   - [Comments](#comments)
   - [Inbox: Messages, Reminders & Mentions](#inbox-messages-reminders--mentions)
   - [Export & Files](#export--files)
   - [Combined Invoice](#combined-invoice)
   - [Security Sign-In Sheet](#security-sign-in-sheet)
   - [Daily Security Rundown](#daily-security-rundown)
   - [Email](#email)
   - [Public Show Page](#public-show-page)
7. [Admin & Settings Guide](#admin--settings-guide)
   - [Settings at a Glance](#settings-at-a-glance)
   - [Asset Manager](#asset-manager)
   - [Asset Approvals](#asset-approvals)
   - [Importing from RentalWorks](#importing-from-rentalworks)
   - [Asset Financial Tracking](#asset-financial-tracking)
   - [Asset Maintenance Log](#asset-maintenance-log)
   - [Retired Assets](#retired-assets)
   - [Asset DB Tools](#asset-db-tools)
   - [Reports](#reports)
   - [Pay Rate Levels & Labor Estimating](#pay-rate-levels--labor-estimating)
   - [Job Positions & Categories](#job-positions--categories)
   - [Labor Day Presets](#labor-day-presets)
   - [Technicians & the Archive](#technicians--the-archive)
   - [Contacts](#contacts)
   - [Arts Groups](#arts-groups)
   - [Users & Roles](#users--roles)
   - [Devices per User](#devices-per-user)
   - [View As (Role Preview)](#view-as-role-preview)
   - [Registration Approval](#registration-approval)
   - [Show Archiving](#show-archiving)
   - [Clone a Show](#clone-a-show)
   - [Form Field Customization](#form-field-customization)
   - [Schedule Day Templates](#schedule-day-templates)
   - [PDF Form Templates](#pdf-form-templates)
   - [Notification Bell](#notification-bell)
   - [Performance Stats](#performance-stats)
   - [Contacts ↔ Users](#contacts--users)
   - [Test Mode & Bulk Archive / Delete](#test-mode--bulk-archive--delete)
   - [Venues](#venues)
   - [WiFi Defaults](#wifi-defaults)
   - [Paperwork Time Format](#paperwork-time-format)
   - [Organization Logo](#organization-logo)
   - [Venue Branding (Logos & Paperwork Colors)](#venue-branding-logos--paperwork-colors)
   - [Upload Size Limit](#upload-size-limit)
   - [Email Settings](#email-settings)
   - [Email Activity, Send Errors & Resend](#email-activity-send-errors--resend)
   - [AI Extraction (Ollama)](#ai-extraction-ollama)
     - [AI Session Concurrency](#ai-session-concurrency)
   - [Weekly Post-Show Summary (AI)](#weekly-post-show-summary-ai)
   - [Site-Wide Messages](#site-wide-messages)
   - [In-App Updates](#in-app-updates)
   - [Audit Log & Undo](#audit-log--undo)
   - [Syslog Settings](#syslog-settings)
   - [Database Backups](#database-backups)
   - [File Manager](#file-manager)
   - [Who's Online (God Mode)](#whos-online-god-mode)
   - [Feature Modules](#feature-modules)
   - [Show Readiness (beta)](#show-readiness-beta)
   - [About 321Theater & Server Dependencies](#about-321theater--server-dependencies)
   - [Prism FM Integration](#prism-fm-integration)
   - [Spot Sound Levels](#spot-sound-levels)
   - [Projects](#projects)
   - [Database & File Storage](#database--file-storage)
   - [Public Dashboards (admin list)](#public-dashboards-admin-list)
   - [DB Snapshots](#db-snapshots)
   - [Merge Duplicate Shows](#merge-duplicate-shows)
   - [Sidebar Editor (Navigation)](#sidebar-editor-navigation)
   - [PDF Designer](#pdf-designer)
8. [Database Configuration](#database-configuration)
   - [PostgreSQL (Dual-Schema)](#postgresql-dual-schema)
   - [Server Config (.env)](#server-config-env)
   - [Writing SQL (PostgreSQL-native)](#writing-sql-postgresql-native)
9. [Multi-Server Deployment](#multi-server-deployment)
   - [Cluster Heartbeat & Leader Election](#cluster-heartbeat--leader-election)
   - [Cross-Server Sign-In (Switch server)](#cross-server-sign-in-switch-server)
   - [Adding a New Scheduled Task](#adding-a-new-scheduled-task)
   - [Test Server (TEST_MODE)](#test-server-test_mode)
   - [Load-Balancer / VRRP Setup Notes](#load-balancer--vrrp-setup-notes)
   - [AI Node (Dedicated GPU Box)](#ai-node-dedicated-gpu-box)
   - [Where stored data lives](#where-stored-data-lives)
10. [Security](#security)
11. [Troubleshooting](#troubleshooting)
    - [AI / AI node](#ai--ai-node)
12. [Transition Notes (ShowAdvance → 321Theater)](#transition-notes-showadvance--321theater)
13. [License](#license)

---

## System Requirements

| Component | Minimum |
|-----------|---------|
| Python | 3.9+ (3.11 recommended) |
| OS | Linux with systemd. For all of the root steps, `install.sh` must have a **Debian-family** system (Debian / Ubuntu, `apt-get`). On other systems, it makes the venv and the database, and you install the system packages yourself |
| RAM | 512 MB |
| Disk | 1 GB (for the database and backups) |
| Network | LAN access for crew devices |
| Database | PostgreSQL 13+ (necessary), and `pg_dump` on the app server for backups (Debian package `postgresql-client-<version>`). The `pg_dump` version must be the same as or newer than the database server. If not, backups are not successful |
| LibreOffice | Recommended (`libreoffice-core`, `-writer`, `-calc`, `-impress`). It changes Word / Excel / PowerPoint / RTF uploads into PDF pages for the advance PDF and document previews. `sudo bash install.sh` installs and updates it. Without LibreOffice, the app lists Office files as "not embedded" and does not change them |
| Pango | Necessary for WeasyPrint, to make the layout of all PDFs (refer to the text below) |
| `prlimit` (util-linux) | Recommended. It sets a limit on the CPU time of LibreOffice conversions |
| git | Optional. Only for Settings → **Updates** (in-app updates) |
| Node.js | 18+ (optional — only for the Prism FM integration, refer to `prism_bridge/README.md`) |
| Ollama | Optional. Local AI for AI Extract and the weekly post-show summary. `sudo bash install.sh --with-ollama` installs it on 127.0.0.1. Or use a different AI node (`ai_node/README.md`) |

The installer installs these Python packages into the venv automatically (from `requirements.txt`):
- Flask + Werkzeug (web framework),
- gunicorn (the web server of the service),
- WeasyPrint (makes PDFs),
- APScheduler (background jobs: backups, e-mails),
- flask-limiter (limits the rate of sign-in tries),
- qrcode[pil] + Pillow (QR codes, photos, logos),
- psycopg2-binary (PostgreSQL driver),
- pdfplumber + PyMuPDF + pdfrw (read and merge PDFs),
- python-docx + openpyxl + xlrd + striprtf (Word / Excel / RTF import and AI Extract),
- extract-msg (Outlook `.msg` e-mail files),
- dnspython (MX lookups for Direct Send),
- boto3 (S3 / SeaweedFS file storage).

Settings → **About** shows, for each server, all packages in `requirements.txt`, with a check against the venv (**Missing** / **Too old**). It also shows each system program above, with its Debian package version and updates that are not installed. Sometimes a necessary Python package is not installed, or its version is earlier than necessary. Or, a necessary program, such as `pg_dump`, is not installed.
 In these conditions, admins see a red banner on each page. The banner tells them to use `sudo bash install.sh`.

### WeasyPrint system dependencies (Ubuntu/Debian)

`install.sh` does not install these:

```bash
sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libffi-dev libcairo2
```

## Installation

```bash
# Clone to a sensible location, then install:
git clone https://github.com/ShowSysDan/ShowAdvance 321theater
cd 321theater

# Create the PostgreSQL database + role first, then point the app at it
# (see Database Configuration below):
cp .env.example .env && chmod 600 .env && nano .env

# Full install with systemd service (recommended):
sudo ./install.sh

# Also install Ollama (local AI) on THIS server, bound to 127.0.0.1:
sudo ./install.sh --with-ollama

# Without root (manual start only):
./install.sh
```

You can use the installer again safely (it is also the update script). Each time, it does these steps:

- It makes sure that Python 3.11+ is installed. It makes the Python venv (`venv/`) if it is not there, upgrades pip and installs `requirements.txt`.
- It makes the backup directories (`backups/hourly`, `backups/daily`, owner-only).
- It initializes or migrates the PostgreSQL database that `.env` sets (`python3 init_db.py`). This step is idempotent. It adds the default data only on a new installation. If `PG_*` is not set, the script stops with an error.
- It shows a warning if there is a legacy `db_config.ini` (refer to [Porting from db_config.ini](#porting-from-db_configini)).

**As root (`sudo`)**, the script also does these steps:

- It writes the systemd unit `321theater`, and enables and starts (or restarts) the service.
  - The service operates as the user who used `sudo`.
  - It loads `.env` through `EnvironmentFile=`.
  - It starts through `start.sh`. Thus, it reads the port from the database at each restart.
- It writes a sudoers entry that lets that user do `systemctl restart 321theater` (for the restart after a port change in Settings).
- It makes a `SECRET_KEY` in `.env` if there is none. It sets `.env` to `chmod 600`, with the service user as owner.
- It uses `app_config.py --add-missing`. This step first makes a `.env.bak-<time>` backup. Then it adds each setting from `.env.example` that your `.env` does not have, **all as comments**. It does not change the lines that are in `.env` (refer to [Server Config (.env)](#server-config-env)).
- It adds lines with comments for the gateway keys (`GATEWAY_SHARED_SECRET`, `GATEWAY_PEER_IPS`, `TRUSTED_PROXY_IPS`) and `TEST_MODE`, if `.env` does not have them.

**Changes to all of the server (root).** These changes have an effect on all of the server, not only on the app. LibreOffice and the automatic updates must have a Debian-family system with `apt-get`.

- **LibreOffice:** if `libreoffice-writer` is not installed, the script installs `libreoffice-core`, `-writer`, `-calc` and `-impress` (no recommends). Then it updates the installed LibreOffice packages (`apt-get update` + `apt-get install --only-upgrade`). This is important because LibreOffice changes files that users upload.
- **Automatic security updates:** the script installs `unattended-upgrades` and enables the `apt-daily` / `apt-daily-upgrade` timers. It writes `/etc/apt/apt.conf.d/20auto-upgrades` (daily package lists + unattended upgrade) **only if that file was not there before the script started**. Thus, the script keeps the configuration of an admin. This turns on the default policy of Debian: daily security updates for all packages on the server. The system does these updates, not the app. Settings → **About** shows if this function is on and when it last operated.
- **`--with-ollama` (optional; you must use root and systemd):**
  - The script downloads and starts the official installer of Ollama (if Ollama is not installed).
  - It adds ONE systemd drop-in file (`/etc/systemd/system/ollama.service.d/50-321theater-localhost.conf`, `OLLAMA_HOST=127.0.0.1:11434`) and starts Ollama.
  - It shows a warning if the effective address of Ollama, or the socket where Ollama listens, is not loopback (Ollama has no password).
  - It does not edit your drop-in files.

  Then get the model from Settings → **AI** (**Pull model**) or with `ollama pull <model>`.

Without root, the script makes only the venv and the database. It tells you how to start the app manually. It does not do the service, the `.env` updates or the steps for all of the server. It shows a warning that it did not examine the automatic security updates. The script does not install the WeasyPrint system libraries or the PostgreSQL client (`pg_dump`) at any time (refer to [System Requirements](#system-requirements)). For the PostgreSQL setup, refer to [Database Configuration](#database-configuration).

After the installation, the app is available at `http://<server-ip>:<port>` (default port **5400**).

**Useful service commands:**
```bash
systemctl status 321theater
journalctl -u 321theater -f
sudo systemctl restart 321theater
```

### Updating

Schema migrations apply automatically at startup. No data goes away, and there is no different migrate step. For most releases, a pull and a restart are sufficient:

```bash
cd /opt/321theater          # the app directory
git pull && sudo systemctl restart 321theater
```

Use the installer again (`sudo bash install.sh`, which also restarts the service) in these conditions:

- The release notes tell you to do it. For example, there is a new Python package in `requirements.txt` or a new system package (`extract-msg` in 3.49.0, LibreOffice updates in 3.50.0).
- After a restart, admins see the red banner **"This server is missing something 321Theater needs … Run `sudo bash install.sh` on this server"**. The server examines its Python packages and necessary programs one time when the service starts. It writes syslog `STARTUP_DEPS`, and a `STARTUP_DEPS_MISSING` warning with the names of the items that are not installed. Settings → **About** lists the items that are not installed or that have a version earlier than necessary.

**New `.env` settings.** A `git pull` and restart do not change `.env`. Thus, `.env` does not get the settings from a newer release (for example, `CLUSTER_SELF_URL`, `OLLAMA_MODEL`, `AI_NODE_*`). `sudo bash install.sh` adds them for you. Or, do only that step, as the service user (or with sudo), from the app directory:

```bash
sudo -u <service user> venv/bin/python app_config.py --add-missing --dry-run   # preview, writes nothing
sudo -u <service user> venv/bin/python app_config.py --add-missing             # append them
```

The command adds each key from `.env.example` that `.env` does not have (as a setting or as a comment). Each key has its explanation and is **a comment**. Thus, the server operates the same until you remove the comment character and restart. First, the command makes a backup of the file (`.env.bak-<YYYYmmdd-HHMMSS>`, chmod 600). Then it only adds lines to the end. The owner, the permissions and all lines that are in the file do not change. If you made a key into a comment intentionally, the command does not add it again. If you use the command two times, the second time adds nothing.

For more than one server, the VPS gateway or an AI node, refer to [Deployment Targets](#deployment-targets). It tells which machines a change has an effect on.


## Deployment Targets

You can install 321Theater on a maximum of **three types of machine**. Frequently, a change has an effect on only one of them. Each Version history entry tells at the end which machines you must redeploy.

| Target | What is part of it | Redeploy |
|---|---|---|
| **Main app** — each internal app server (for example, `10.201.2.101`) | `app.py` and the other Python modules at the top level (`init_db.py`, `db_adapter.py`, `app_config.py`, `ai_module.py`, `prism_*`, …), `templates/`, `static/`, `start.sh`, `install.sh`, and the `.env` of that server | `cd <app dir> && git pull && sudo systemctl restart 321theater` (or `sudo bash install.sh`, refer to [Updating](#updating)). Do this on each server. Schema migrations apply at startup. You do not do a manual `init_db --migrate` |
| **VPS gateway** — the public box | All files in `gateway/` (`gateway_app.py`, its templates / static, `Caddyfile.example`, `321gateway.service`, `install.sh`, `gateway.env.example`) and the `/etc/321gateway/gateway.env` of the VPS | `cd /opt/321gateway-src && git pull && sudo bash gateway/install.sh`. Add `--rewrite-caddy` only when the `GATE_APP_INTERNAL_URLS` server list changed. Setup: `gateway/README.md` |
| **AI node** — the GPU box (3.61.0, optional) | All files in `ai_node/` and the `/etc/321ai-node/node.env` of the node | `cd /opt/321ai-node-src && sudo git pull && sudo bash ai_node/install.sh`. The script does not replace `node.env` or the certificate. It only adds the settings that the file does not have, as comments. It shows the secret only when it makes the secret, or with `--show-secret`. You must set `NODE_ALLOW_IPS` in `node.env`. If not, the node does not start. Setup: `ai_node/README.md` |

For a change to documents only, a redeploy is not necessary.

**Values that must be the same on the different machines:**

- `GATEWAY_SHARED_SECRET` in the `.env` of each app server **==** `GATE_SHARED_SECRET` in the `gateway.env` of the VPS. `GATEWAY_COOKIE_NAME` (app, default `__Host-321gate`) must be equal to `GATE_COOKIE_NAME` of the gateway (same default).
- The secret and certificate fingerprint of the AI node in Settings → AI → AI node **==** the `NODE_SECRET` of the node and its certificate fingerprint. `ai_node/install.sh` shows them. A server can override the Settings values with `AI_NODE_SECRET` / `AI_NODE_CERT_SHA256` in its `.env`.
  - To change the secret, change it on the node (restart `321ai-node`) and in Settings → AI. Also change each `.env` override, and restart that server.
  - A new certificate must have the new fingerprint in the same locations.
- The IP of each app server in the `NODE_ALLOW_IPS` of the node.

**Ship together:** some changes must go to more than one type of machine at the same time.
- A change to the internal gateway OTP API of the app *and* to the gateway client must go to all app servers and the VPS.

- A change to the request signing or routes of the AI node must go to the node and all app servers together. Version 3.61.1 is an example. The node got `/api/ps` and `/api/load`, and app servers publish new AI heartbeat fields that all servers read. Thus, you must update the node and **all** app servers at the same time.

## First Login

Default credentials: **admin / admin123**

**Change the admin password immediately** in Settings → My Account → Change Password.

---

## User Guide

### Home (Day Timeline)

`/` — all of the activities of one day, on one page (3.35.0). The list of shows moved to the [Shows Board](#shows-board) at `/shows`. Each show or event with an activity on the day gets a column ("lane"). An activity is a day in its load-in → load-out span, a performance, production-schedule rows, or crew. The lanes are adjacent to each other on one time axis. Thus, you can easily see overlaps.

- **Time axis** — goes from top to bottom, from 06:00 to midnight. It starts before 06:00 if an item starts before that time. It continues after midnight when the day continues late (to a maximum of 06:00 the next morning). The axis and the lane headers stay in position while you scroll down or to the side.
- **Lane header** — the lane header shows:
  - the show name (click it to open the show),
  - the venue,
  - *Day n/m* of the schedule of the show,
  - badges (EVENT, TEST, DARK when the day has the dark setting on the Schedule tab, the Prism status),
  - the PM of the day (the covering PM when there is one for that day, with the tag COVER),
  - the performance or event times.

  The lane lists schedule rows and crew lines that do not have a usable time (TBD…) below *N without a time*.
- **Schedule** blocks are the production-schedule rows of the day. **Crew** bars are its labor lines (position · technician, in → out, with hatched lunches). Items at the same time are adjacent to each other. A dashed line shows an item that is not confirmed. This is a schedule row with no end time, or a crew line that is not scheduled or filled. Click a schedule block to open that row on the Production Schedule of the show. A crew bar opens the Labor Requests of the show.
- **Overhead & Project Crew** — the overhead and project lines of the day get a different lane (hidden while a venue filter is on). Its blocks open the Overhead & Project Crew page.
- Items from the day before that continue after midnight show at the top, with the tag *from the previous day*. Times on a different day show their date (`11/2 01:30`).
- **NOW** — a red line at the time of your device while you look at today (it moves each 30 s). Completed items become pale. The page loads its data again each minute while it is open (it stops in a background tab). If the page shows today, it changes to the next day at 06:00.
- **‹ Today ›** and the date picker change the day. The address keeps `?date=YYYY-MM-DD`. Thus, you can bookmark or share a day.
- **Venue** chips (they show when two or more venues have activities on that day) operate the same as the venue pills of the Shows Board. **Test shows** is off by default, and shows how many test shows are hidden. **− / +** zoom changes the height of each hour. The browser keeps these three settings.
- Put the pointer on a block, or go to it with Tab, to see all its details. A day with no activities shows a message and a link to the Shows Board. On phones, the Home header scrolls out of view. Thus, the timeline gets all of the screen.

### Shows Board

`/shows` — the show board. This was the home page until 3.35.0 (the previous `/dashboard` address also opens this page). Each active show is a card in the column of its venue (shows with no venue are in *Unassigned*). Click a card to open the show.

- **Header** — the date of today and how many shows are on the boards today, the **Active** / **Archived** tabs with their counts, and **New Show** (read-only accounts cannot make shows).
- **Happening Today** — the shows with an activity today: a day from load-in to load-out, or a performance. Each card has a tag:
  - *Show Day*, *Performance*, *Load-In*, *In Production* (a day between load-in and load-out) or *Load-Out*,
  - and also EVENT / TEST / the Prism status.

  Each card lists the venue, the PM of today (the covering PM when there is one for today, with the tag *cover*), the performance times (▷) and the crew call times of today (◷).
- **Search box** — filters the cards by show name or venue while you type. If no card agrees with the words, **Search the archive →** finds the same words in archived shows. **Search everything →** opens [Search](#search--tags).
- **Date range** — shows only the cards with a show date in the range.
- **Venue filter** — at first, the board shows all venues (the **All venues** pill is on).
  - Click a venue pill to show **only** that venue.
  - Click more pills to add venues.
  - Click a pill that is on to remove its venue.
  - Click **All venues** to show all venues again.

  The venue filter operates together with the search box and the date range.
- **Layout** — *Columns (scroll)* (venues adjacent to each other, with a second scrollbar above the columns) or *Stacked (top→bottom)*, and *Normal* or *Slim* cards. The app saves this setting to your account. The mobile site always uses the stacked layout.
- **Cards** — the show name and its dates and times (all performances of a show with more than one performance). The card has a colored left edge: orange = show, teal = event, slate = a show with a last date before today. A dashed edge shows a test show. Badges: **EVENT**, **TEST** (reports do not include it), the Prism Hold/Confirmed tag, and **PAST**.

**PAST badge:** the last date of a show is its last performance or load-out (the later of the two). After that date, the show stays on the board with the badge **PAST**. Put the pointer on the badge to see the day when the show goes to the archive. Refer to [Show Archiving](#show-archiving).

**New Show** (`/shows/new`) shows only a field for the show name. **Create Show →** opens the Advance Sheet of the new show, where you fill in all other data. Schedulers can also make a show quickly from the [Labor Scheduler](#labor-scheduler).

**My Shows** (`/my-shows`, in the sidebar) is the same board, but with only some *active* shows. These are the shows where you are the **Production Manager** on the Advance Sheet, or the covering **Day PM** on a labor day.
- The page finds your name through the contact that is connected to your user account (refer to [Contacts ↔ Users](#contacts--users)). If no contact is connected, it uses your display name.
- If a show that you are the PM of is not on the page, examine the PM name on its Advance Sheet.
- Happening Today lists only your shows. There is no Archived tab and no New Show button.

**Archived shows** (`/shows/archived`, the **Archived** tab of the board) lists all archived shows, the newest first. It has a search box (show name, venue, Arts Group), a date range and venue pills.
- **View** opens the show (with the tag ARCHIVED).
- **Restore** (staff and admins) puts the show back on the board, and starts its archive time again.
- Admins can also **Delete** a show for all time, with all of its data (the app shows a confirmation message first).

**My Work:** users with [Projects](#projects) access see the sidebar item as **My Work**, not *My Shows*. It is the same board with two more lists below it:
- **My projects**: the projects that you are on and that are not archived, with **All projects →**.
- **My tasks**: open tasks that are given to you, with overdue tasks first. Click a task to open it in its project.

For all other users, the page does not change.

### Search & Tags

**Search** (`/search`, in the sidebar; the 🔍 in the phone header) finds all shows, active or archived. Each filter that you set makes the results smaller. The address bar keeps the filters. Thus, you can bookmark or share a search, and Back goes through your changes. Document viewers do not have Search or Tags.

- **Search box** — finds the show name, venue, Arts Group and PM names. The show must have all of the words.
  - Select **Also search inside show content** to also find text in the show. This includes Advance text and notes fields, schedule rows and Venue & Tech info, labor and Post Show notes, and comments. It also finds asset line notes, external rental descriptions, piano tuning notes and file descriptions.
  - Each result shows a snippet. Click the snippet to open the show at that location.
- **PM** — the Production Manager of the show, *or* a covering Day PM on a labor day. **Me** = the contact that is connected to your account.
- **Edited by** — the shows that person changed (forms, comments, labor, assets, files…), with the number of edits and the time of the last edit. If a person opens a show and changes nothing, this does not count. The app counts Advance, Schedule and Post Show changes from their version history. The version history keeps the last 100 versions of each show.
- **Tags** — a maximum of five `#tags`. The page shows tags while you type (Enter, space or comma adds a tag. × or Backspace removes a tag). A show must have all of the tags.
- **Venue** and **From / To** — a show agrees with the dates when its load-in → load-out span or a performance touches the range.
- **Active / Archived / All** (default All), **Include test shows** (default off), **Sort** and **Clear all**. **Sort** has newest first, oldest first, name, or last edited. Last edited is the default when Edited by is set.
- Each result card tells *why* the show is in the results: PM, edits, tags, text snippets, "+N more matches inside". The page lists a maximum of 200 shows. When you see "Showing the first …", add more filters. On phones, the filters are behind a **Filters** button that shows how many are set.

**#tags.** Type `#` and a word in a free-text box of a show. These boxes are:
- Advance text and notes fields, schedule rows and Venue & Tech info,
- the labor notes of the show, labor day notes and labor request notes,

- Post Show notes and the notes of settlement labor lines,
- comments, Assets line notes, external rental descriptions, piano tuning notes and file descriptions.

A tag is a letter, followed by letters, digits, `_` or `-` (`#pyro`, `#load-in`). It can have a maximum of 50 characters. Capital letters are not important (`#Pyro` = `#pyro`). These are not tags:
- a `#` directly after a letter or digit (`Truck #2`, `x#1`),
- a `#` in a web address,
- a `#` followed by a digit.

Tags show as chips that you can click, below the box. The **Tags** line below the show name lists all tags in the show with their count. The app does not keep tags in a different location. It reads them from the text. Thus, if you edit or delete the text, the tag goes away.

- **All tags** (`/tags`, the **All tags** button on Search) — all tags, with the number of times that each tag is used. Put the pointer on a tag to see the number of shows. The page has a filter box, and **Most used / A–Z** sorting (the browser keeps this setting). For a new tag, the counts can be up to 30 seconds late.
- **The page of a tag** (`/tags/<tag>`, click a tag chip) — each location where the tag is used, in groups by show. The newest show is first. Archived and test shows have badges. Each line tells where the tag is (for example, *Advance › Special Notes*, *Schedule › Sun 11/1 19:30*, *Labor › Show labor notes*, *Comment by …*) and shows the text near it. Click a line to open the show at that location. The tab opens, and the field or row scrolls into view and flashes. **Search with this tag** opens Search with this tag as a filter. You can then add a PM, dates or more tags.

### Advance Sheet

All of the pre-show data for one show. This includes engagement and show dates, show details, contacts, arrival and parking, and security. It also includes hospitality, audio, video, backline, stage, wardrobe, special elements, and more. Admins set up the sections and fields in [Form Field Customization](#form-field-customization).

**Show header (on each tab):** the show name with its date, venue and badges (ARCHIVED, TEST), *Last saved by …*, and the **Tags** line (each `#tag` in the show — refer to [Search & Tags](#search--tags)). It also shows avatars of the other users who have the show open, and these buttons:

- **History** — saved versions of the Advance Sheet, Production Schedule or Post-Show Notes. It opens on the tab that you are on. A picker at the top changes the form.
  - Each version shows who saved it, when, and a summary (fields changed, rows added / removed / edited).
  - **Changes ▾** lists all changes. **View** shows all of the version. **Restore…** shows the changes of the restore before you make the restore.
  - The app puts the additions that one person makes in a short time into one version. Each removal or replacement starts a new version. A large removal has a flag.
  - The app keeps the last 100 versions.
- **Show Mode / Event Mode** — changes the show to an event. Home and the Shows Board then show a teal accent and an EVENT badge. Contacts that get only show emails or only event emails (Settings → Contacts) follow this mode.
- **Mark as test / Unmark test** (admins, staff and content admins) — sets a flag for a test or demo show. The show gets a TEST badge, and reports do not include it. Home and Search do not show it, unless you include test shows.
- **AI Extract** (only when AI is enabled) — upload a rider or technical specification, or select an attached file. Then examine the values that the AI gives, and apply the values that you want. Refer to [AI Extraction (Ollama)](#ai-extraction-ollama).
- **Save** — saves immediately (Ctrl+S / Cmd+S also saves).

**Saving:** the app saves changes automatically about 1.5 s after you stop typing. On desktop, a **Sections** rail on the right edge goes to each section. The last item is 💾 *Save Advance*.

**Engagement (First Call → Final Out):** all of the time in the building, from the first billed crew call to the end of load-out. The app keeps it as the load-in / load-out date and time. Set it first, because the app uses it for these items:
- the days of the Production Schedule and the labor list,
- the limits of the show dates and asset rental dates,
- the price of rentals (the weekly rate applies at 7 or more days).

If a show date is not in the engagement, the page shows a warning. The engagement can be blank while the show has performance dates. In this condition, the app uses the first show date as First Call and the last as Final Out.
 (If there is only one date, the two are the same day.) When you select a First Call date, the app also fills a blank Final Out date. The app fills only blank fields. Thus, it does not change dates that you set.

**Show Dates & Times:** **+ Add Show Time** adds a performance (date and 24-hour time). Two shows on one day are two rows. Each row has **Edit** and **×**.

**Sections and fields:** click a section heading to close or open the section. The browser keeps this setting. A section with data opens automatically. Notes boxes open from their **▸ label**. Types of fields:
- Text, dates and numbers. **Yes / No** as a dropdown or as a NO–YES slider. Checklists where you select more than one item.
- **Contact pickers** — they use the Contacts list in Settings (for each department). **Venues / Radio Channels** become dropdowns when they are set up in Settings.
- **Arts Group** — select one, or select **+ Add new…** and type a name. When the form saves, the app adds new names to the Arts Groups list. Usually, the *Performance Company* field is this picker. Its value sets the [company asset rates](#assets-tab).
- **Instruction blocks** — gray read-only text from the admins (only on the screen, not printed).
- **File fields** — **⤴ Upload file** (with an optional description). On export, the app attaches PDFs, images and Word documents to the end of the Advance Sheet PDF. The files also show in Export & Files → Attachments.
- **PDF forms** — **Fill out form →** opens a fillable PDF in a dialog. The status shows *Not started*, *Draft saved* or *Filled*. **Download filled PDF** gets the stamped copy. Refer to [PDF Form Templates](#pdf-form-templates).
- **Piano Tuning panel** — refer to [Piano Tuning](#piano-tuning).

**Conditional fields:** fields (and dropdown items) show or go out of view because of other answers. For example, "Rentalworks Order #" shows when "Rental Works?" = Yes.

**Real-time collaboration:** more than one person can work on the same show at the same time. Each 2 seconds, the saved edits of other users merge into your form, and the changed field flashes. If you type in a field, their value comes into it when you go out of the field, unless you changed it. A name chip with typing dots shows the field that a different person is in.
### Production Schedule

The timeline of the day, the venue and technical data, and the show contacts. The app saves edits automatically, and more than one person can edit at the same time. Changes from other users merge in after some seconds, cell by cell. A cell that you changed keeps your edit. The row or field that you are in gets their change when you go out of it.

**Venue & Tech Info** — the WiFi network and code (from the global WiFi settings), and parking and security data. Also other fields that an admin adds in Settings → Form Fields → Schedule Fields. Fields with the tag *From Advance Sheet* (Radio Channel, Mix Position, First Call, Final Out…) are read-only copies. Edit them on the Advance tab.

**Day tabs** — one timeline for each calendar date of the engagement and the performances (**DAY 1 · 10/31**, **DAY 2 · 11/01**…). Each tab has the heading *TIMELINE — DAY n: date* and the performance times of that day. Sometimes rows have a date that is not one of the days of the show at this time (because the dates changed). In this condition, a **⚠ OFF-DATE** tab shows. The app keeps those rows, and thus no data goes away. But the app does not print them. Copy them to a day of the show (use **Tools → Copy from day** of that day), or delete them.

**Day PM** — the bar below the heading of each dated day sets the production manager on duty for that day.
- If it is blank, the PM is the PM of the show from the Advance Sheet. Or, select a covering PM from the Production contacts.
- It shows the title, phone and email of the PM (with the tag *covering* for a covering PM).
- The app saves it immediately when you select a PM, and it changes live for all users.
- It is the same setting as **Day PM** on the [Labor Requests](#labor-requests) tab. If you change it on one tab, it changes on the two tabs.
- A covering PM prints on the Production Schedule PDF, as a "Covering PM" line on that day only. Days when the PM of the show works print nothing. Content admins can hide or change the label of that line in PDF Designer.
- A covering PM also prints on the [Security Sign-In Sheet](#security-sign-in-sheet).
- Read-only users can see it, but cannot change it.

**Timeline rows** — Start, End, Description, Notes.
- When you go out of a time cell, the app changes the time to 24-hour format (for example, "4pm" → "16:00", "1600" → "16:00").
- When you change a Start, the app sorts the day again. Thus, the timeline is always in sequence.
- Drag the ⠿ handle to change the sequence. **×** deletes a row. **+ Add Row** (in the day header and below the table) adds a row at the end.
- Empty days show no empty row.
- If you empty a schedule that had rows, the app shows a confirmation message first.

**After midnight** — for a time after midnight on the same show day, type `1+00:30` (the app also changes `+0030` and `24:30` to this format). The row sorts after the rows of the night before. It prints with the next date (`11/2 00:30`) on the PDF, on Home and on all other pages with schedule times.

**Piano tuning rows** — a scheduled [piano tuning](#piano-tuning) puts a read-only 🎹 row on its day. Only a change to the tuning can change this row.

**Tools ▾ above the day tabs** (the line adjacent to it shows the `1+00:30` format; read-only accounts do not get Tools menus):
- **Import from another show…** — find a show that has a production schedule. Select which of its days go onto which days of this show (**Show rows** shows them first). Then select if the rows **add to** or **replace** the rows on these days.
- **Save day as template…** (admins and content admins) — save the rows of one day as a day template with a name. If you use the name of a template that is in the list, the app replaces that template.
- **History** — all saved versions of the schedule, with the changes (the same list as the **History** in the header).

**Tools ▾ in the header of each day:**
- **Apply template** — add a saved day template. If the day has rows, select **Replace existing** (remove them) or **Merge (append)** (add the template rows, then sort again by start time). You control templates in Settings → Form Fields → Day Templates. You can also save them from a day here.
- **Copy from day** — replace the rows of this day with a copy of the rows of a different day (piano tuning rows stay).
- **Pull show time(s)** — add a SHOW START row for each performance on that day (only on days with performance times).
- **Sort by time** — put the rows of the day in sequence by start time.

The menus also operate from the keyboard: Enter or ↓ opens a menu, ↑ / ↓ move, Esc closes. (Before 3.35.0, these were different *Apply template…*, *Copy from…* and *⇅ Sort* controls on each day.)

**Highlight a row** — click the ○ button at the end of a row and select one of four colors, or remove the highlight. The colors come from the paperwork colors of the venue (Settings → Branding & Paperwork). A venue without colors uses the standard colors of the app. The schedule PDF prints the highlight. Piano tuning rows cannot have a highlight.

**Dark day — omit from print** (shows with more than one day) — a checkbox in the day header. When it is selected, the printed Production Schedule does not include that day. The other days keep their Day numbers. The day shows a DARK badge on Home.

**Show Contacts** — the contact fields of the artist or tour (Schedule Fields that an admin set to "Render in the Show Contacts section"). Also the dpc contacts (PM, Hospitality, Programming, Event Manager, Education, Guest Services, Runner). These are read-only and come from the Advance Sheet. The **Security Email** field is editable.

**PDF header dates** — the header of the Production Schedule and Advance Sheet PDFs gives each show (performance) date in full words. Consecutive days become one range: *Friday, October 2, 2026*. *Friday, October 2 – Sunday, October 4, 2026*. *Friday, October 2 – Sunday, October 4 & Friday, October 9, 2026*. If all dates have the same year, the year prints one time. If the dates go across New Year, the year prints on each date.

**Page-aware PDF** — the app makes sure that the days of the schedule fit on the pages:
- The table of a day can go onto the next page by **4 rows or less**. In this condition, the app makes the text and spaces of that day smaller. It does this one step at a time (maximum three steps), until the day fits on its first page.
- If the day continues to go across two pages (more rows go onto the next page, or the smaller text is not sufficient), the app moves all of the day to the next page. It does this only if the day then fits there, and if no day after it becomes worse (no more pages, and no day after it that goes across more pages).
- A day that is taller than a page, or that starts at the top of a page, keeps the usual page break.
- The app does not cut a row at a page break. It moves all of the row to the next page.
- The app measures each change on the layout of the PDF. A change does not make a day after it go across two pages.


### Post-Show Notes

The **Post Show** tab records what occurred, and settles the labor invoice.

**Notes** — the production manager (read-only, from the Advance Sheet), Crew Called, Cast Count and Crew Count. There are also four notes areas: Show Notes (Tour/Client), House Notes, Equipment / Maintenance Issues and Miscellaneous. The app saves them automatically. Edits from other users merge in live. The **History** in the header keeps their versions. A **Production Schedule (Reference)** section, which you can open and close, is at the bottom of the tab.

**Header buttons** — **Final Invoice PDF**, **Export PDF** (the Post-Show Notes report) and **Email** (makes the report and sends it to its recipients from Settings → Contacts).

**Sound Levels (Spot)** — only when an admin turned on the Spot module ([Feature Modules](#feature-modules)). After the show, the app gets the sound levels for each performance from the Spot sensors of the venue automatically. It shows:
- the measured window,
- for each sensor: Leq, Max, L10, L50, L90, Avg and the time of the maximum,
- a **Spot PDF** in Export & Files.

**Pull now** / **Re-pull** gets the levels again (not for read-only accounts). If there are levels, the app adds them to the Post-Show Notes PDF.

**Per-Crew Billable Extras** — this section shows only when extras (for example, parking) are set up in Settings. Select the charges for each crew member that apply to this show. **Fold extras into the hourly rate** hides those charge lines. The app then divides each charge across the worked hours of the crew member, here and on the Final Invoice PDF. It is the same setting as on the estimate of the Labor Requests tab.

The **Actual Labor (billing)** grid of the tab bills the settlement from the hours that the crew worked.

**Settle Now:** the app copies nothing from the labor schedule into the settlement until a person clicks **Settle Now** on this tab. Usually, a person does this after the show. Thus, the settlement always starts from the *last* schedule. (Before 3.6.0, the app copied the schedule the first time that a person opened the show. This was frequently weeks before the show, and the settlement did not get the changes to persons or times after that.)

Settle Now gets each scheduled line that has a position, technician and times. It records who settled the show and when. After that, the button becomes **Re-sync from Schedule**. This button adds only the lines that were scheduled after that time, and keeps your edits.

Until a show is settled, its Final Invoice (and its part of a Combined Invoice) bills **no labor** and shows "Labor not settled yet". The Export & Files card and the Combined Invoice builder also show a warning.

**Editing lines:** change the lines to agree with what occurred. The app calculates the times, hours, rate and cost again. **✕** removes a line. **+ Add Line** adds a line for more crew. Edits here bill the client, and do not change the labor schedule.

**+ Add Hours:** bills hours that a technician worked out of the schedule (for example, preparation work weeks before the show). Select the technician and position (the app finds the rate automatically), the date and the hours. Type a **justification** (necessary). The app always bills added hours at straight time. They do not count toward the 40-hour overtime week.

**Worked by:** each line has a **Worked by** technician picker, which shows the scheduled technician at first. Use it to record who did the work. The app uses this field only for records. It does not print it on paperwork, and a change does not change the rate of the line. But the app counts overtime for each technician. Thus, overtime uses this selection.

The time fields read as a shift, left to right: **In, Lunch 1 start, Lunch 1 end, Lunch 2 start, Lunch 2 end, Out**.

The hours of one technician can be more than **40 hours in one Monday–Sunday work week** on the show or event. In this condition, the hours above 40 bill at **time and a half**.
 The grid shows the straight-time part of each applicable shift and adds a read-only **Overtime (1.5×)** block. The total on the page always agrees with the Final Invoice PDF (the two come from the same calculation on the server). Hidden charges for each crew member (for example, parking in the rate) bill one time only, at 1×. The overtime premium does not change them.

### Labor Requests

The tab puts labor into **day blocks**. Click **+ Add Day** and select a work date. Then click **+ Add Request** in the day to add labor rows (position, in time, lunch 1, lunch 2, out time, requested technician). Each lunch column shows its start (S) above its end (E). Thus, a row reads as a shift from left to right, and the Tab key goes in the same sequence. The Labor Scheduler and Overhead & Project Crew grids use the same layout. The app saves each row when you edit it. **×** deletes a row. The **Requested Tech** picker shows *— Any technician —* at first, and lists first the technicians who are qualified for the position of the row. The header of each day block has a date picker. If you change the date, all rows of that day move.

**Day Tools ▾ menu** (in the header of each day; 3.35.0 — these were different buttons before):
- **Apply preset** — add the standard positions of a labor preset to the day (you set up presets in Settings → Job Positions). The rows of the day stay.
- **Clone to…** — for shows with more than one day, fill in all of day 1. Then copy all rows (position, times, requested technician) to day 2 / 3 / ….
- **Sort by call time** — put the requests of the day in sequence by In time. Blank times are last. The app saves the sequence for all users.
- **Delete Day** — remove the day and all its rows (the app shows a confirmation message first).

**Quick Fill** — the bar at the top. Type the In / Lunch / Out times one time. Select the rows to change (the checkbox in the header of a day selects all of the day). Then click **Apply to Selected**, or **Apply to All** for all rows on the tab.

**Show Labor Notes** — text for split-shift instructions, task lists and other notes for the scheduler. The app saves the notes when you go out of the box. The Labor Scheduler and Labor Overview show the notes.

The **SCHED** checkbox and the **SCHEDULED TECH** column in each day are read-only. The scheduler sets them on the [Labor Scheduler](#labor-scheduler) page. PMs can see which technician has confirmation for each position, but cannot edit the entries of the scheduler. Read-only users can see labor requests, but cannot change them.

**Estimated Labor Cost (a quote for the client before scheduling):** below the day blocks, the **Estimated Labor Cost** box gives the price of the labor requests. It does this before the scheduler schedules a technician. You can use it to give a quote to a client.
- Each line bills at the **special rate** of its position, if the position has one. If not, it bills at the **highest standard technician rate** (refer to [Pay Rate Levels & Labor Estimating](#pay-rate-levels--labor-estimating) for the rates that the app uses).
- Lines that are not scheduled have the tag **"est."**. When a technician is scheduled on a line, the line shows the rate of that technician automatically.
- Day subtotals and the estimated total follow. **Refresh** calculates the values again.
- If extras are set up, the **Per-Crew Billable Extras** picker and the **Fold extras into the hourly rate** switch are directly above the box (the same settings as on the Post-Show tab). Thus, the estimate includes extras such as parking.
- To export the estimate as a branded quote, use **Labor Estimate PDF** in the header of the box.

**Overtime (40 hours for each work week):** one technician can work more than **40 hours in one Monday–Sunday work week** on a show or event. In this condition, the hours above 40 bill at **time and a half**. The app adds the total hours in the week, not the days worked. The total goes back to zero each Monday. The estimate divides the shift that goes above 40 hours, and adds an **Overtime (1.5×)** line with a highlight directly below it. The Labor Estimate and Pre-Show Estimate PDFs show the same division. Before the scheduler schedules technicians, the app thinks that each position slot is "one technician". That is, the Nth line of a position on each day is the same technician for all days. A requested name or a scheduled crew member makes the groups correct. The 1.5× premium applies only to the labor rate. Per-crew extras such as parking are flat charges, also when they are in the hourly rate. The app does not multiply them.

**PM on duty and day notes (for each day):** the header of each day block also has a **Day PM** picker and a **day notes** field.
- Use Day PM when a different PM does the show for one day (long shows, or the PM is not there for a day). The picker uses the same Production contacts as the PRODUCTION MANAGER field of the show. If it is blank, the PM of the show is on duty.
- It is the same setting as the **Day PM** bar on the [Production Schedule](#production-schedule) tab (3.35.0: change it on one of the two tabs).
- A covering PM prints on that day of the Production Schedule PDF. The PM on duty prints on the [Security Sign-In Sheet](#security-sign-in-sheet).
- The two values move with the day if you change its date. They show on the [Labor Scheduler](#labor-scheduler) and the Labor Overview. There, the covering PM replaces the PM of the show (with a "day" badge), and the day notes show adjacent to the labor notes of the show.
- A covering PM also puts the show on **My Shows** of that person. The show also shows in Home and in Happening Today of the Shows Board for that day.

### Labor Scheduler

Admins, staff, content admins and users with the **Scheduler** flag (Settings → Users) can open it from the sidebar (**LABOR** section). Select a **From** and **To** date and click **Load**. Or use **← Prev Week / This Week / Next Week →**, which go to the previous or next Monday–Sunday work week. The page loads all labor requests that have a `work_date` in that range. It puts them in groups by show and then by day. The count adjacent to the buttons tells how many requests and how many shows there are.

Each row reads as a shift, left to right: **SCHED ✓**, **IN TRAINING**, Position, In, Lunch 1 and Lunch 2 (start **S** above end **E**), Out, and **TECH**. The scheduler can:
- Select the **SCHED ✓** checkbox when the position has confirmation (TCO'd). The position then counts as staffed.
- Set **IN TRAINING** for a different person who learns the position from the technician. A training shift does not replace the staffed technician and does not bill. It shows a *Training* badge on the Labor Overview.
- Select the **SCHED** technician from the crew roster. The dropdown has two groups, "Qualified" and "Others". The groups come from the position and the qualifications of the crew member on the [Skill Tracker](#skill-tracker). The list does not include archived technicians, unless the line has the name of one. The requested name of the PM (**REQ**) is above the dropdown and is read-only.
- Change the position or the times, remove a line (**×**), add a line to a day (**+ Add Line**) or add a day to a show (**+ Add Day**).

The app saves each change immediately (a toast message tells you). **Save All** in the header saves all rows on the page again. These rows are the same rows as on the Labor Requests tab of the show. Thus, edits show there, where the SCHED checkbox and the scheduled technician are read-only columns.

Each show section has a header with the PM, **Open show →** and **+ Add Day**, and a **Show labor notes** box. These are the same notes as on the show page, and they also show on the Labor Overview. The header of each day block has:
- the work date. If you change it, the app shows a confirmation message, then moves all lines of that day.
- the same **Day PM** picker (the covering PM for that date) and **day notes** field as the Labor Requests tab of the show,
- **+ Add Line**.

The app saves Day PM and day notes immediately. They show on the [Labor Overview](#labor-overview).

The page also shows the [Overhead & Project Crew](#overhead--project-crew) lines in the range, as **OH / PROJECT** sections. These sections have a date column and project notes. You schedule the technicians of these lines here.

On a phone, the grids scroll to the side. For rows with no `work_date` (previous data), the range filter uses the primary date of the show. Scheduling changes write a `LABOR_SCHEDULED` entry to the audit log and syslog.

**How to add shows from the scheduler:** the page header has two more items for a show that does not have an advance:

- **+ Add show** — opens a dialog with fields for name, PM, date, time and venue. **Create & add labor** makes a show with minimum data. It also adds the applicable `advance_data` rows. Thus, when the PM does the advance of the show after this, some fields have values.
 The new show is an empty section in the scheduler, and you can add labor to it immediately.
- **+ Add labor to existing show…** — a dropdown of active shows in the date range on the screen that have no labor entries. When you select one, the scheduler shows it as an empty section.

The scheduler endpoint accepts the query parameter `include_show_ids=` to show these shows with no labor. The page adds this parameter automatically.

**Shows without labor:** the **Shows without labor** link in the header opens a subpage (`/labor-scheduler/no-labor`). It lists all active shows that have no labor requests. Each show has its date, the time until the date (Today, Tomorrow, in N days, N days ago, No date), venue and PM. It also has an **Add labor ↗** link to the Labor Requests of that show. At first, the page shows shows with a date in the future and shows with no date. **Include past shows** adds previous shows. A venue picker shows only one venue. Or, with *All venues*, use the **Hide** chips to remove the venues that you select. This is the live list of the shows that the scheduled no-labor alert emails tell about.

### Labor Overview

**LABOR → Labor Overview** (`/labor-overview`): a read-only list of all scheduled labor lines for seven days. It shows show crews and [Overhead & Project Crew](#overhead--project-crew) lines together, with one card for each day. All users who are signed in can open it (document viewers only when their account lets them; refer to [Document Viewer](#document-viewer)).

- It opens on **today** and shows the next 7 days. A shift from yesterday can continue after midnight (its out time is before its in time, and that time is in the future). In this condition, the page starts on yesterday. Thus, the crew at work stays at the top. The card of today has an outline and the tag **TODAY**.
- **← Prev Week / Next Week →** go back or forward 7 days. **Today** goes back to the start. **Jump to** + **Go** shows the Monday–Sunday week that contains the selected date.
- Each line shows Show / Project, Venue / Client, Role, Call, Meal 1 start/end, Meal 2 start/end, Wrap, Tech Name (*unassigned* when no technician is scheduled) and PM / Contact. A day with no scheduled labor shows *No labor scheduled*.
- Show lines have an orange edge. Overhead lines have a gray edge and an **OH** badge. Training shifts have a blue **Training** badge. When a show has a covering **Day PM** for that date, this PM replaces the PM of the show, with a **day** badge.
- The labor notes of the show and the notes of that day show as rows with a highlight above its lines.
- Click a show name to open its Labor Requests tab. Click a project name to open Overhead & Project Crew.

### Skill Tracker

**LABOR → Skill Tracker** (`/crew`): a grid of all active technicians and all job positions, in groups by position category.

- **Dots:** empty = not qualified, half blue = **in training**, full orange = **qualified**. The Labor Scheduler lists qualified technicians first for a position. The Skill Coverage widget of Dashboards counts them.
- **✎** adjacent to a technician (admins, schedulers and content admins) opens **Edit Qualifications**. Click a position to change it from none to in training to qualified. The app saves each click immediately. The app saves the **Training notes** box at the bottom (class progress, next session…) while you type.
- **Sort A–Z / Sort Z–A / Sort by Category** change the sequence of the rows. The positions filter shows *All positions*, *Show positions only* or *Training / classes only*. The skill filter shows only the technicians who are qualified for one position.
- Training and class positions (columns with a blue tint) are only on this page. They do not show in labor requests or the scheduler.
- **Manage Technicians** / **Manage Positions** open Settings → Technicians / Job Positions.

**Archived technicians:** when a technician leaves, you **archive** the technician, and do not delete them (Settings → Technicians → **Archive**). Archived technicians go out of the technician list, the Skill Tracker and all scheduling pickers. But the app keeps their skills, notes and all their shifts. Reports continue to show them (as "Name (archived)"), and previous shifts show their names. They are on one page, **Archived technicians** (`/settings/technicians/archived`, with a link from Settings → Technicians, for schedulers only). The page has a search box and one card for each technician. Each card shows the pay level, archive date, skills, how many shows and overhead shifts the technician worked and on which dates, and training notes. **Work history** opens Reports → Labor Lines with a filter for the technician. **Restore** puts the technician back. **Delete** shows only for a technician who did not work a shift.

### Overhead & Project Crew

**LABOR → Overhead & Project Crew** (`/overhead-crew`): labor that is not for a show — internal work, building maintenance, capital projects. Each line is in a shared **project** catalog. The page lists days with the nearest date first. To change the range, set **From / To** and click **Load**.

- **Projects** — the catalog: name, client / department, billing code, color, active, description, default contact (name / email / phone) and project notes. **Archive** removes a project from the pickers. Days that use the project keep their data.
- **+ Add Day** shows a field for a work date. Then it shows a field for a project (or **+ Add new project…**) for the first **sub-group** of the day. Each day header shows its lines, hours and cost, and has **+ Sub-group** and **Delete Day**.
- Each **sub-group** (one project on one day) has:
  - **↺ Project** (connect it to a different project),
  - **▾ Quick Fill** (set the same in / lunch / out times on all lines),
  - **+ Add Labor Line**,
  - **Change Date** (moves the sub-group and its lines),
  - **×** (delete),
  - a contact and notes (if blank, the app uses the data of the project).
- Each **line**: position, In, Lunch 1 and Lunch 2 (start **S** above end **E**), Out, planned hours and the requested technician (**REQ**). You set the **✓** and the scheduled technician (**SCHED**) on the [Labor Scheduler](#labor-scheduler). They are read-only here.
- **Recurring Templates** — for example, "2× Overhead Tech, Mon–Fri 08:00–17:00". A template has a project, position, quantity, times, days of the week, optional start / end dates and an Active switch. **Run Now** adds the lines of one template on the applicable weekdays in the From / To range. **Generate from Templates** does this for all active templates. When you delete a template, the app keeps the lines that it made.
- **Project Hour Totals** — a summary for each project, which you can open and close. Range numbers use the From / To filter. Lifetime numbers include all days in the database.
- Line, sub-group and day totals (lines / hours / cost) change while you edit. Read-only accounts can see all data, but cannot change it.

The [Labor Overview](#labor-overview) (with an **OH** badge) and Reports → Labor & Techs also show overhead lines.

### Assets Tab

The **Assets** tab lists the assets of the show (internal assets) and its external rentals. Each person who can edit the show can change it. Read-only accounts can only see the list. The header shows:
- the **approval badge**: *⚠ AWAITING APPROVAL*, or *✓ APPROVED* with who and when. Each change to the assets resets it.
- the **Total** (assets and external rentals). It changes while you edit.
- **Asset Estimate PDF**: a branded estimate or quote of the internal assets and external rentals for the client (the previous name was "Invoice PDF").
- **+ Add Asset** and **+ External Rental**.

**+ Add Asset** opens a catalog browser (3.35.0; it replaced the previous flat search list). The header shows the rental window of the show (First Call → Final Out).
- **Search** — the box at the top finds item names, models, manufacturers and categories. The best results are first. **↑ / ↓** move the selection. **Enter** opens the add step for the selected item. **Esc** clears the search. Push **Esc** again to close the dialog.
- **Browse** — when the search is empty, go through **Categories → Groups → Items**. This is the same tree as in the Asset Manager. Items with no group are in *Individual items*. Systems and packages are in *Systems & Packages*. On a phone, the dialog shows one list at a time with a back button. The dialog keeps the last category and group that you used.
- **Details** — when you select an item, the dialog shows its photo, manufacturer · model, storage location, and the rate for this show (its Performance Company rate, if there is one). It also shows the live availability for the rental window, its units (S/N), and the systems that include it. A system or package lists its components and how many it can supply. Items that the show has booked show *N on show*.
- **Add to show…** (or double-click, **Enter**, or the **+** of the row) opens the add step. You can pin one unit (S/N). Set the quantity, rental start / end and notes. The app fills in the unit price from the rate card and locks it. The dialog shows the price breakdown and the availability. The app stops an add that overbooks.
- The asset manager can keep some assets out of this picker (*Hide from Advance Picker* in the Asset Manager). If you cannot find an item, speak to the asset manager.

**On the list:**
- You can change the **Qty** and the **rental period** in the list. A line pinned to one unit stays at quantity 1. The dates must be in the engagement of the show (First Call → Final Out from the Advance Sheet). The picker and the server apply this limit. When you change the period, the app **locks the unit price again** for the new duration with the rate-card formula. It also does the availability and unit-conflict checks again, and resets approval. The Asset Approvals portal has the same date editors on each requested line.
- The app **locks the unit price** when you add the line. Changes to the rate card after that do not change the lines on the show. The price is read-only here. Only the Asset Approvals portal (sidebar → Asset Manager → Approvals) can change it for each show.
- **Hide / Show** — the Advance PDF, the Asset Estimate, invoices and the Approvals list do not show a hidden line. Only admins can see it on this tab (with the tag HIDDEN).
- **✕** removes a line.
- Line tags:
  - **UNIT …**: the line is pinned to that unit / S/N.
  - **COMPANY RATE**: the line has the Performance Company rate of the show.
  - **HIDDEN**.
  - **⚠ OVERBOOKED**: there are not sufficient items of the type for those dates. The row is red.

**Company rates:** the *Performance Company* of the show (Advance Sheet) can have special rates in the Asset Manager. In this condition, new lines get these rates and the tag **COMPANY RATE**. If the company changes after this, a banner shows **Re-price** for the lines with the rate of a different company. Re-price does not change prices that an approver set. Approval resets.

**External rentals:** **+ External Rental** adds a description, a cost and an optional rental PDF (vendor quote, contract…). **✎** edits a rental and **✕** removes it. **View PDF** opens its file. A *🎹 Piano Tuning* line is the charge for a piano tuning. The piano tuning manager sets its cost and paperwork. It is not part of asset approval.

When you add items, the app does the availability check immediately. The status of items that are overallocated or in maintenance is clear.

**How the app counts availability (3.20.1):** for a rental window, *in use* is the highest number of units booked on one **day** in the window. It is not the sum of all bookings in the window. For example, there are 2 projectors. One is booked on the 27th and one on the 28th. A window from the 26th to the 29th has 1 free projector, because no day has the two projectors out. *Available* = units in the inventory − units in maintenance − units in reserve − the count of the busiest day. This rule applies at all locations:
- the stock line in the add dialogs,
- the OVERBOOKED flags on the Assets tab,
- the checks of System/Package components,
- the add and edit checks on the server,
- the overbooked scan of the Asset Manager.

A **pinned unit** (one barcode/S/N) is different. If it is booked on one day of the window, it is not available for all of the window.

**Overbooking on purpose:** you can overbook intentionally only from the **Approvals** page. When an add makes the count less than zero, its dialog shows an *Availability Override* warning. **Add to Show** then shows a confirmation message, and books the item if you confirm. Only admins, content admins and Asset Managers can do this. You cannot book a pinned unit two times at the same time. The audit entry records each override (`availability_override=1`) and syslog also records it (`ASSET_AVAILABILITY_OVERRIDE`). From the show page, the app always refuses an add that is overallocated.

### Asset Availability Dashboards

Open it with **SYSTEM → Dashboards** (`/dashboards`). Make personal or public boards of live widgets for asset availability and skill coverage. The list shows your dashboards first, then the public dashboards of other users (with the name of the owner). Each card gives the names of its widgets and, if the dashboard is public, its link. Click a card to open it. **×** deletes a dashboard that you own.

**+ New Dashboard** shows fields for a name, the first widget, and if the dashboard is **publicly accessible**. In a dashboard, its owner adds more widgets with **+ Add Widget**. The owner removes a widget with the **×** in its corner (a dashboard must have one or more widgets). **Refresh** loads all widgets again. Most widgets have a **Date range** (at first, today + 90 days; the Shows Calendar starts on the month of today).

| Widget | Shows |
|---|---|
| Reservation Timeline | A Gantt bar for each reservation (show and quantity) for its rental window. The bars are in groups by category. **−** / **+** zoom, **Fit** fits the range, **Today** scrolls to today. Click a bar to open the show |
| Asset Type Calendar | One item at a time (select it from the list). A month grid shows how many items are free on each day: *N avail*, *N left* when the number is low, *FULL*. Click a day with reservations to see which shows have them. ‹ › change the month |
| All Assets (Combined) | All items: total units, units in maintenance, reserved and available units for the range |
| Assets by Category | The same data, one table for each category |
| Assets by Show | Each show in the range, with its asset lines, quantities and prices |
| Shows Calendar | The number of shows for each day of a week. A month grid with Load-In (↓), Show day (★) and Load-Out (↑) chips |
| Skill Coverage | For each job position, how many technicians are qualified (from the [Skill Tracker](#skill-tracker)), and the positions that have no qualified technician |

**Public dashboards** get a URL that you can share. A login is not necessary for the URL (`/d/<slug>`).
 The URL shows below the card and in a banner on the dashboard. This is useful for tour managers and external clients. The public page shows only the widgets (no edit controls, no app navigation). The link itself gives permission to see the widget data. Read-only accounts cannot make a dashboard public. Admins can see all public dashboards in **Settings → Dashboards** (**Load**), with **Copy** for the link, **View**, and **Make Private** to stop a link.

### Piano Tuning

This is an optional module (Settings → Modules, on by default). PMs send tuning requests from the show page. The **Piano Tuning manager** (admins, and users with the Piano Tuning Manager permission) does the work on the requests from **SYSTEM → Piano Tuning** (`/piano-tuning`).

**Requests (PMs):** the *Piano Tuning* panel is at the position of the `piano_tuning` field on the advance form. **+ Request Tuning** shows fields for:
- the piano (model, and if necessary the unit / S/N),
- the date and time when the tuning must be complete,
- notes.

If the Assets tab of the show does not have the model, the app books it there first when you send the request. If the item lets you select a unit, the app pins the booking to the selected S/N. The booking goes through the usual availability check, pricing and asset approval.

**The S/N goes to the Assets tab (3.21.0):** the PM or the manager can save a tuning. Each time, the app pins its unit on the Assets line of the show for that model. It does this only when all of these conditions are true:
- the show has only one unpinned line of the model with a quantity of one,
- the model lets you select a unit,
- the unit is not in maintenance and is not booked on a different show for the dates of that line.

The pin resets asset approval, the same as a line edit. If the conditions are not clear, the app does not pin the unit, and the asset manager must do it. Until then, the tuning shows *⚠ unit not pinned on Assets tab*. A model that does not let you select a unit does not show that warning.

**Statuses:**

| Status | Meaning |
|---|---|
| Requested | A new request. It counts on the Piano Tuning badge in the sidebar |
| Seen / In progress | (3.21.0) The manager saw the request and does the work on it, but has not booked the tuner. The requester gets a bell notice, and the request goes out of the badge count |
| Scheduled | The manager sent the request to the vendor. When you set a tuning date, the request also gets this status. The tuning gets one read-only row on the production schedule of the show |
| Completed | The tuning is done. The app adds a Service entry to the log of that piano unit |
| Cancelled | The app removes the schedule row and the charge |

While a request is *Requested* or *Seen*, the PM can edit or cancel it. This stops when the manager sets a vendor, cost or paperwork. After that, the PM can only **Request cancellation**. The manager accepts or declines the cancellation. The cost and paperwork bill as one *External Rentals* line on the invoices of the show. Asset approval does not see this line.

**The page of the manager** (`/piano-tuning`):

- **Filter buttons** with counts: **Open** (Requested, Seen / In progress and Scheduled — the default), one button for each status, and **All**. The search box finds show, piano, vendor and PM.
- Each row shows the status, the show (or 🏠 **House** and its purpose) and the piano. It also shows when the tuning must be complete, when it is scheduled, the vendor, the cost (with a 📄 PDF link to the paperwork) and the requester. Warnings:
  - *⚠ not on show's Assets tab*: the show did not book the piano.
  - *⚠ unit not pinned on Assets tab*, with a **Pin unit** button. This button gives the unit on the Assets line of the show if the app can do this safely. If not, it tells you why.
- Row buttons: **Mark seen**, **Mark scheduled**, **Completed** (on a scheduled tuning), and **Manage**. A *⚠ Cancellation requested* row (with the cause from the PM) adds **Cancel tuning** and **Decline cancel** (the app emails the requester).
- **Manage** dialog: status, vendor, piano and unit (S/N), the needed-on date and tuned-by time, and the tuning date and start time. It also has the cost, the paperwork PDF (upload / remove), the notes of the PM and the notes of the manager.
 When you select a vendor, the app puts its typical price into an empty cost field. When you set a tuning date, the tuning gets the status Scheduled and goes on the production schedule of the show.
- **Vendors** — the vendor list: name, typical price, contact and notes. **Edit**, and **Archive** / **Restore** (previous tunings keep the vendor name).
- **+ Add House Tuning** — a tuning with no show (maintenance, a rehearsal, a recording…), with a purpose and not a show. House tunings get no schedule row and no show charge. Reports → Piano Tuning continues to include their cost.
- Admins also get **← Modules**, which goes back to Settings → Modules. The bell tells managers about new requests, PM edits and cancellation requests. A notification opens the dialog of that tuning (`/piano-tuning?open=<id>`).

### Comments

Each show has a discussion thread (the **Comments** tab, with a count badge). The oldest comment is first. All persons who can open the show can see the comments.

- Type in the box and click **Post** (maximum 2,000 characters). Read-only accounts can read comments, but cannot post.
- Type **@** and a name to see a list of users. The comment shows the `@name` with a highlight. Since 3.47.0, a mention sends a **notification** to that person:
  - a *mention* notification in their inbox ("<you> mentioned you — <show>", with an excerpt). It opens the show at that comment.
  - an e-mail, if they do not open the notification and have **@mentions** on in their e-mail notifications.

  If you edit a comment, the app tells only the persons with new mentions. If you delete the comment or remove the name, the app removes the notification. It does this only if the person did not see it and the app did not e-mail it. The app does not tell you about a mention of yourself. It does not tell locked, pending and document-viewer accounts. Refer to [Inbox: Messages, Reminders & Mentions](#inbox-messages-reminders--mentions).
- A `#tag` in a comment becomes a link to the page of that tag (refer to [Search & Tags](#search--tags)). Web addresses stay plain text.
- Authors can edit (✏) and delete (×) their comments. An edited comment shows *(edited)*. When you delete a comment, the app keeps it in the database.
- Admins can edit or delete each comment. They can see deleted comments (with a line through them, and the name of the person who deleted them) and **Restore** them. They can also open the edit **History** of a comment and put back a previous version.
- When an admin deletes a user account, the comments of that user stay, with the name that the user had.

### Inbox: Messages, Reminders & Mentions

The **inbox** is the envelope button at the bottom right of each page (on the mobile site, the **Inbox** tab in the bottom bar). The bell in the sidebar footer also opens it. Its badge counts unread messages, reminders at their time, and unread notifications. It has two tabs:

- **Messages** — your conversations, the newest first. **Search people or shows…** filters them. **By show** puts them in groups by their show.
- **Notifications** — mentions, asset approvals, piano tunings, shared reports and the other notifications in the app (refer to [Notification Bell](#notification-bell)), with **Mark all read**.

Document-viewer accounts do not have the inbox. Messages is a module (**on** by default). When the module is off, the inbox shows only notifications, and the app keeps the conversations ([Feature Modules](#feature-modules)).

**Sending.** **+ New** opens a message:
1. In **To**, select one or more persons. If you select nobody, the message is a **note to self**.
2. If necessary, tag an **active** show.
3. Write the message (maximum 2,000 characters).

A conversation is a set of persons, and possibly a show. When you write to the same persons about the same show, the message always goes into the same conversation (the dialog tells you). Thus, the same persons can have one conversation for each show. Your conversation with nobody else is **Notes to self**. An open conversation loads again after some seconds. Badges load again each 30 seconds.

**Private, if you do not change it.** Only the persons in a conversation can read it. **Admins also cannot** read it. Messages do not show in Search or #tags, the Audit Log or DB Snapshots. The app records the e-mails about messages without their content. Thus, you cannot see or send these e-mails again.

**Posting to a show's comments.** A conversation with a show tag can also go to the **Comments** of that show. There, all persons with access to the show can read it:

- To turn it on, use **Also post to show comments…** in the conversation (or the **Also post to the show's comments** box in a new message). The app shows a confirmation message first. After this, the app also posts **each** message in that conversation as a comment, from you and from the other persons. Earlier messages stay private. A line in the conversation records the change for all persons in it.
- While it is on, the conversation shows an orange **Posting to show comments** banner. The composer becomes orange, and the button shows **Send + post to comments**. **Stop posting to comments** (on the banner) makes new messages private again. Comments that the app posted stay on the show.
- The app always sends a message in the mode that was on when you wrote it. Thus, nobody gets a surprise. A person can change the mode while you type. In this condition, **Send** stops and shows a notice ("Not sent — this conversation now posts to the show's comments…"). Make sure of the mode, then send again. Sometimes you write a new private message to persons whose conversation posts to comments. In this condition, the app opens that conversation with your text as a draft and does not send it.
- Read-only accounts cannot turn it on. In a conversation that posts to comments, they can read, but cannot send.

**Reminders.** Click **⏰ Remind me** on your message (or note) and select a time. The times are *In 1 hour*, *Today 4 PM* (while this time is more than 90 minutes in the future), *Tomorrow 9 AM*, *Monday 9 AM* or a date and time. On the message of a different person, it saves a private **note to self** ("Follow up: …"). The note reminds you. The note has the same show tag while that show is active. The app sends nothing to other persons. A reminder is private to you. When the time of the reminder comes, the reminder counts in the inbox badge. It shows above the message box of its conversation with **Done** and **Later…** until you select one. Before that time, use **Change** / **Remove reminder** to edit it.

**@mentions.** Type **@** and a name in a show comment, or in a message that posts to comments. The app then sends a notification to that person (a *mention* notification that opens the show at that comment). If you edit a comment to add a name, the app also sends a notification. If you delete the comment or remove the name, the app removes a notification that the person did not see. A mention must have a space or punctuation on the two sides (`x@steve.com` is not a mention). The app does not tell locked, pending and document-viewer accounts.

**E-mail.** The inbox always shows all of the items above. In **Settings → My Account → Email notifications**, select which items the app *also* e-mails to you if you did not see them in the app. At first, all items are on:

- **New messages** — a message that is unread after 10 minutes. One e-mail includes all unread messages.
- **@mentions** — a mention with a notification that you did not open.
- **Reminders** — a reminder at its time.


A background job sends the e-mails each 5 minutes, one time only for each item (Email Activity shows them as *Inbox (messages / mentions / reminders)*). Your account must have an e-mail address. If it has no address, the page tells you.

### Export & Files

| Action | Description |
|--------|-------------|
| Export Advance → vN | Makes the Advance Sheet PDF. The app attaches the files from the file fields of the Advance Sheet to the end |
| Export Schedule → vN | Makes the Production Schedule PDF with the timeline, contacts, WiFi QR code and logo. A day with a covering PM prints that PM. The PDF does not include days with the **Dark day** setting |
| Export Post-Show Report → vN | Makes the Post-Show Notes PDF (the same as **Export PDF** on the Post Show tab) |
| Email (Advance / Schedule / Post-Show cards) | Makes the PDF and emails it to the recipients that Settings → Contacts sets for that document (with filters for venue and for Show / Event mode) |
| Final Invoice PDF | Makes the post-show billing invoice (internal and external assets, settled labor and costs). It is also on the Post Show tab. Until the labor of the show is settled (Post Show → **Settle Now**), the invoice bills no labor and shows "Labor not settled yet". The card also shows a warning. To bill more than one show on one invoice, use Combined Invoice in the sidebar (in the Settings group). Its show list shows **NOT SETTLED** for unsettled shows |
| Generate Pre-Show Estimate | Makes a PDF with a **labor and asset estimate/quote** for the client. It is the equivalent of the Final Invoice, before the scheduling of labor. Labor uses the special rates of positions or the highest standard technician rate. Assets use reserved quantities and locked prices |
| Security Sign-In Sheet | **Export PDF** prints the sign-in sheet PDF for the security desk. **Edit Names** opens the **Sign-In Sheet** tab of the show (refer to [Security Sign-In Sheet](#security-sign-in-sheet)). The card and the tab show only while the module is enabled in Settings → Modules |
| ↓ Download (history) | Downloads a PDF that the app made before |

**Versions:** if nothing changed and you export again, the app gives you the same stored PDF and version number. If the content of the PDF changes, the next export makes the next version. The **vN** badge of the tab shows the highest Advance / Schedule version.

**Export History** lists the last 10 exports (type, version, who, when). If S3 (SeaweedFS) is set up, the app keeps PDFs in S3. If not, it keeps them in the database. To download a PDF again without a new version, use the **↓ Download** button in Export History.

**Attachments:** drag a file to the box, or click **+ Attach File**.
 A progress bar shows the upload. Each file shows its size, the user who uploaded it and the date. It also shows its description and a *↳ field* badge if it came from a file field of the Advance Sheet. If S3 is set up, the app keeps files in S3. If not, it keeps them in the database. Each person who can edit the show can remove a file (**×**). When you remove a file, the app **archives** it and does not delete it. An admin can restore or purge it in Settings → Server → Files. Admins can also move a file to a different show (**⇄**).

**File redundancy (admin, Settings → Server → Database → File Redundancy):** the app can keep files in S3, in the database, or in the two.
- *Save new files to both* keeps a database copy of each new upload and PDF.
- *Read files from* sets which copy the app tries first. If that copy is not available, the app uses the other copy automatically.
- The **Copy S3 → Database**, **Copy Database → S3** and **Verify Both Copies** tools operate in the background. They only copy files and do not delete the source. They do not copy files that have a copy. They examine each copy with SHA-256, and record each step in syslog as `FILE_MIGRATE_*`.

Database copies also make each `pg_dump` backup larger.

**Read Receipts:** the **Advance Read By** box lists the users who opened the Advance Sheet, and the version that they opened.

### Combined Invoice

**SETTINGS → Combined Invoice** (`/combined-invoice`, in the Settings group of the sidebar) bills more than one show or event on **one** invoice. For example, a mainstage performance in one venue and an after-party in a different venue.

1. In the **All Shows** table (show, company / client, venue, dates, status), select each show that is on the invoice. The search box finds name, company, venue or year. The venue and status filters make the list shorter. The status filter starts on *Active*. To bill an older show, select *Archived* or *All statuses*.
2. The selected shows show as chips below **Selected Shows**. You can remove each chip. **Clear selection** removes all chips.
3. **Generate Combined Invoice** opens the PDF in a new tab. The PDF shows the shows in date sequence. Each show has its settled labor, internal assets and external costs (with piano tunings), and a subtotal. The PDF has one grand total for all shows. The app attaches the rental PDFs of third parties on those shows at the end. The PDF uses the paperwork colors of a venue only when all shows are at that venue.

**NOT SETTLED** shows a show with labor that is not settled (Post Show → **Settle Now**). The invoice bills no labor for that show and prints "Labor not settled yet". **TEST** shows a test or demo show.

### Security Sign-In Sheet

The security desk keeps this printed sign-in sheet on the day of the show. At
the top, it shows the show name, date and venue (in the paperwork colors of
the venue, with the venue logo). Then there is one numbered row for each
person on the list, with blank **Signature** and **Time In** columns. After these
rows, there are eight blank "Additional personnel" rows for persons who are
not on the list. On a long list, the column header shows again on each
printed page.

**Multi-day shows and events** print one initials column for each day, not
Signature / Time In. The days come from the engagement (First Call → Final
Out) and the performance dates. If there are very many days, the sheet continues in a second table.

**Production contact for security (3.35.0):** the top of the sheet shows the
production manager on duty, with name, phone and email. Thus, the desk knows
whom to telephone. This is the PM of the show from the Advance Sheet. Or, it
is the covering PM for a day, which you set with **Day PM** on the
[Production Schedule](#production-schedule) or
[Labor Requests](#labor-requests) tab. A multi-day sheet lists each group of
days with its PM. In the column of a covered day, it shows the name of the
covering PM. The tab shows the same data as read-only text in its
**Production Contact for Security** box (with the tag COVERING for a covering
PM).

The sheet is on the show page, on the **Sign-In Sheet** tab (between Labor
Requests and Assets, also on the mobile tab strip). The **Export & Files** tab
also has a Security Sign-In Sheet card. Its **Export PDF** button prints the
saved list directly. Its **Edit Names** button opens the tab.

**How to enter names — you can copy and paste them from an email:**

1. **Paste the list** from the email into the **Bulk Add Names** box. Click
   **Add Pasted Names**. The box accepts these formats:
   - one name on each line (a `Last, First` line stays one name),
   - one line of names with commas between them (`Jane Doe, John Smith, Alex Roe`),
   - lists with semicolons between the names (Outlook-style `Jane Doe; John Smith`).
2. **Or import a CSV** with **Import CSV file…**. If the file has a header
   row, the app uses a `Name` column (or `First` + `Last` columns). If there
   is no header, the app joins rows with two columns as `First Last`. For
   other rows, it uses the first cell.
3. The app **adds the names to the list below**. It does not save them at
   this time. Examine the names. You can edit a row in the list, remove rows
   with **×**, add more names with **+ Add Row**, or start again with
   **Clear All**.
4. Click **Save**. The app keeps one list for each show (maximum 500 names).
   When the list on the screen is different from the saved list, the page
   shows an "Unsaved changes" note and a `Save *` marker. A different person can
   save the list after you open the tab. In this condition, your save adds
   only your additions and removals to their list. The PDF always prints the
   **saved** list. If you export with unsaved changes, the page shows a
   warning first.
5. Click **Export PDF** (at the top of the Sign-In Sheet tab, or on the
   Export & Files card) and print.

**Permissions:** each person with access to the show can edit the list.
Read-only and restricted users can see and export the list, but cannot edit
it. The audit log records each save with the list before and after. Syslog
also records exports and saves (`SECURITY_SIGNIN_SAVE`,
`SECURITY_SIGNIN_EXPORT`).

**Notes:** the names move with a show merge. You can restore them with the
show restore of DB Snapshots. When you delete the show, the app deletes
the names. You can turn off this function in [Feature Modules](#feature-modules).
Then the tab, the card and the endpoints go out of view. The app keeps the
saved lists, and shows them again when you enable the module again.

### Daily Security Rundown

Settings → Features → **Security** (admins only). Each day at a set time, the
app sends one email that lists the shows of that day. It is off until an admin
turns it on.

- **Contents:** for each show, the venue and the performance times. The email
  has the production schedule PDF if the show has a schedule, and the sign-in
  sheet PDF if the show has names on its Sign-In Sheet tab. If a document has
  no data, the email tells it. A dark day shows as a dark day, without files.
- **Which shows:** all shows with a schedule day on that date. The rundown
  does not include test, canceled, archived or tentative shows.
- **Send time:** the time of the server. **Shows of** sets the same day or the
  next day. If you turn on the rundown after the send time, it starts the
  next day. If the server is stopped at the send time, it sends the rundown
  up to 3 hours late. After that, it does not send the rundown of that day.
- **Recipients:** groups, persons and other addresses, for example the
  security desk. Each address gets one copy. The sign-in sheets contain names
  of persons, so select the recipients carefully.
- **Schedule versions:** if the schedule changed after its last issued
  version, the rundown issues a new version.
- **Preview** shows the rundown of a day. **Send me a test** sends it only to
  you, with drafts of the schedules.
- **Last rundowns** shows the status of each day. After a failure, the app
  tries again, 3 times maximum.

### Email

You can send production schedule PDFs to contacts directly from the app. The app also sends system emails (asset approvals, piano tuning, advance change alerts, no-labor alerts, account emails, maintenance notices). All emails use one branded layout (3.22.0). The layout has the blue header with the stagelight logo and the 3·2·1→THEATER name. It also has a label and title, a box with the important data, and an orange button.
 The layout looks the same in Outlook desktop, Outlook on the web and phone mail apps. Each email also has a plain-text copy. The asset re-approval email lists the assets that somebody **added**, **removed** or **changed** after the approval of the show. There are two delivery methods:

- **SMTP relay** — the app sends through a mail server that you set (Gmail, Outlook and other servers).
- **Direct MX delivery** — the app sends directly to the mail server of the recipient (no relay is necessary, but DNS/MX access is necessary).

Set the email settings in Settings → Email. A test button makes sure that the connection operates before you send.

### Public Show Page

`/public` — no login is necessary. This page lists all active shows (name, date, time, venue) in date sequence. Each show has an **Advance vN** and a **Schedule vN** button. The button opens the last *exported* PDF of that document in a new tab. If the document was not exported, the button shows **No Advance** / **No Schedule**. The page does not make a new version at any time. Thus, after you export the PDFs, you can share the page with clients, tour managers and crew who do not have an account. Archived shows go out of the list, and their links stop.

For asset pages that you can share, refer to public [Asset Availability Dashboards](#asset-availability-dashboards) (`/d/<link>`).

---

## Admin & Settings Guide

### Settings at a Glance

**Settings** is in the sidebar for all users. An admin can move it in the
Sidebar Editor, but cannot hide it. Since 3.57.0, Settings has **one menu with
groups** on the left side. There are seven groups: **You**, **People**,
**Shows & Paperwork**, **Communication**, **Features**, **Activity** and
**Server**. No entry is in a different entry. You see only the entries that
you can use. Each entry uses the same rule as the page that it opens (the
server makes the decision). If a group has no entries for you, the menu does
not show the group.

- **Find a setting…** at the top filters the menu while you type. It finds
  the label, the group and also usual words ("smtp", "logo", "restore",
  "god mode" …).
- Most entries change the pane on the Settings page. The URL hash is the
  pane, for example `/settings#backups`. Previous links continue to work, and
  `#system` opens Site Messages. The other entries are different pages
  (Shows, Merge Duplicates, PDF Designer, Sidebar Editor, Readiness, Audit
  Log, Performance, DB Snapshots, About, and also Prism, Spot, PDF Form
  Templates and Archived Technicians). These pages keep the menu. Thus, they
  have no "← Settings" buttons.
- **«** hides the menu to give more space (the browser keeps this setting).
  **»** shows the menu again. If the window is less than 1360px wide, on
  phones, or while the menu is hidden, the menu changes into a one-line
  **Settings** dropdown above the page. The dropdown goes to each entry.
- The **?** button of each page (sidebar footer) shows a short help entry.
  The help for Settings has a line for each item.

"Staff" = the `staff` role (it has the permissions of a content admin).
"Schedulers" = the Scheduler flag (refer to [Users & Roles](#users--roles)).

| Group | Item | Who | What it has | Details |
|-------|------|-----|--------------|---------|
| You | My Account | All users | Change your password, and **Email notifications** (which inbox items the app also emails to you) | — |
| People | Users | All users (admins edit) | Accounts, roles, more permissions, password resets, devices, lock / delete | [Users & Roles](#users--roles), [Devices per User](#devices-per-user) |
| People | Registrations | Admins | Accounts that users registered, which wait for approval (the item shows the count) | [Registration Approval](#registration-approval) |
| People | Contacts | Staff, admins | The shared contact directory. Admins set which contacts get which PDF emails | [Contacts](#contacts) |
| People | Technicians | Schedulers, staff, admins | Pay rate levels, the technician list and archive, per-crew billable items | [Technicians & the Archive](#technicians--the-archive), [Pay Rate Levels & Labor Estimating](#pay-rate-levels--labor-estimating) |
| Shows & Paperwork | Shows → | Staff, admins | The Manage Shows page: archive / restore, auto-archive days, **Clone** (admins) | [Show Archiving](#show-archiving) |
| Shows & Paperwork | Merge Duplicates → | Admins | Put a duplicate show into the correct show | [Merge Duplicate Shows](#merge-duplicate-shows) |
| Shows & Paperwork | Form Fields | Staff, admins | Advance Fields, Schedule Fields, Day Templates, PDF Form Templates → | [Form Field Customization](#form-field-customization), [Schedule Day Templates](#schedule-day-templates), [PDF Form Templates](#pdf-form-templates) |
| Shows & Paperwork | Arts Groups | Staff, admins | Touring companies, resident groups and their contacts | [Arts Groups](#arts-groups) |
| Shows & Paperwork | Job Positions | Schedulers, staff, admins | Venues (read-only), skill categories, positions, Labor Day Presets | [Job Positions & Categories](#job-positions--categories), [Labor Day Presets](#labor-day-presets) |
| Shows & Paperwork | PDF Designer → | Staff, admins | Section sequence, labels, font sizes and page breaks of exported PDFs | [PDF Designer](#pdf-designer) |
| Shows & Paperwork | Branding & Paperwork | Admins | Logos, venue colors, WiFi defaults, PDF time format | [WiFi Defaults](#wifi-defaults), [Paperwork Time Format](#paperwork-time-format), [Organization Logo](#organization-logo), [Venue Branding](#venue-branding-logos--paperwork-colors) |
| Communication | Email | Admins | Send method and SMTP, auto-emails, send hour, no-labor alerts, message content, Next Scheduled Send, Email Send Errors, Email Activity | [Email Settings](#email-settings), [Email Activity, Send Errors & Resend](#email-activity-send-errors--resend) |
| Communication | Site Messages | Admins | Banners for all of the site, and maintenance notices | [Site-Wide Messages](#site-wide-messages), [Maintenance Notices](#maintenance-notices) |
| Features | Modules | Admins | Optional modules on / off, and **Open settings →** for Piano Tuning, Spot Sound Levels, Projects and Prism Sync | [Feature Modules](#feature-modules) |
| Features | Security → | Admins | The daily security rundown: time, contents, recipients, preview | [Daily Security Rundown](#daily-security-rundown) |
| Features | AI | Admins | The local Ollama for AI Extract and the weekly summary. Servers, model, weekly email | [AI Extraction (Ollama)](#ai-extraction-ollama), [Weekly Post-Show Summary (AI)](#weekly-post-show-summary-ai) |
| Features | Dashboards | Admins | All dashboards with a public link: Copy, View, Make Private | [Public Dashboards (admin list)](#public-dashboards-admin-list) |
| Features | Sidebar Editor → | Admins | Change the sequence, groups, names, indent or visibility of sidebar items | [Sidebar Editor (Navigation)](#sidebar-editor-navigation) |
| Features | Readiness (beta) → | Admins | How prepared each upcoming show is, and the scoring settings | [Show Readiness (beta)](#show-readiness-beta) |
| Activity | Audit Log → | Admins | All recorded changes, with the differences and Undo | [Audit Log & Undo](#audit-log--undo) |
| Activity | Who's Online | Admins | Who is on a show page at this time. The last login and connection of each user (the previous name was *God Mode*) | [Who's Online (God Mode)](#whos-online-god-mode) |
| Activity | Performance → | Admins | Page and query times: History, Day / hours, Live | [Performance Stats](#performance-stats) |
| Server | Server & Logs | Admins | Server settings and syslog forwarding | [Syslog Settings](#syslog-settings) |
| Server | Updates | Admins | Find and install app updates | [In-App Updates](#in-app-updates) |
| Server | Backups | Admins | Hourly and daily database backups | [Database Backups](#database-backups) |
| Server | DB Snapshots → | Admins | Examine backups, compare them with live data, restore rows or a show | [DB Snapshots](#db-snapshots) |
| Server | Files | Admins | Upload limit, file manager, archived files | [Upload Size Limit](#upload-size-limit), [File Manager](#file-manager) |
| Server | Database | Admins | Database status and file storage (S3) | [Database & File Storage](#database--file-storage) |
| Server | Cluster | Admins | The servers that use this database | [Cluster Heartbeat & Leader Election](#cluster-heartbeat--leader-election) |
| Server | About → | Admins | This server, the service and its dependencies | [About 321Theater & Server Dependencies](#about-321theater--server-dependencies) |

→ = opens as a different page (the menu stays). The theme toggle is the sun
button in the sidebar. On the mobile site, wide tables scroll to the side.

### Asset Manager

**ASSETS → Asset Manager** (`/assets`) — admins, content admins and users with the **Asset Manager** flag. The catalog is a finder with four columns on the **Assets** tab:

```
Category (e.g. Audio)
  └── Group (e.g. Microphones)            ← a parent type
        └── Item Type (e.g. Shure SM58)
              └── Individual Unit (ID:42, barcode: X1234)
```

Each column has **+ Add**. **+ New Category** is also in the header. A type with no group is directly in its category. A second tab, **Systems & Packages**, lists the bundles (refer to the text below).

**Item types** — select a type to see:
- its photo, rate (and "+ N company rates"), storage location, and the unit and reserved counts,
- **Edit Type**,
- **📅 Calendar** (availability for each day, ‹ Prev / Next › by month),
- *Part of* (the systems and packages that include the type, with **View →**).

**Edit Type** has these fields:
- Name, category, parent group, manufacturer, model, storage location (from **Warehouse Locations**), **reserve count** (units that you keep as spares), supplier and supplier contact.
- Settings for the type:
  - **Consumable**: the app bills it one time for each item, not for each day.
  - **Track by quantity**: the app counts units for availability and overbooking.
  - **Allow unit selection**: a PM can pin one unit / S/N.
  - **System** and **Package**.
  - **Hide from advance picker**: only asset managers can add the type to a show, from Approvals. After they add it, the line shows as usual.
- Photo, **daily rate** and **weekly rate**. Full weeks bill at the weekly rate. The days that are left bill at the daily rate, but not more than one week. With a $0 daily rate, the app bills only by the week.
- **Company rates** — special day and week rates for each *Performance Company* (the Arts Groups list). Each rate can have **From / Through** months. A company can have more than one period, but the periods must not overlap. If the Performance Company of a show is the same, the app uses the rate that applies on the rental start of the line. Lines that are on a show keep their price until a person clicks *Re-price* on the Assets tab of the show.
- **Retire This Type…**

**Individual units**: the app gives each unit a database ID. The ID is always unique, also without a barcode. Barcodes are optional. In the unit list, you can add units (count and an optional barcode), find units by barcode (leading zeros are not important), and sort by ID, barcode, status or condition. Click a unit to see its **Info** tab (barcode / serial, condition, and the [financial fields](#asset-financial-tracking)) and its **Log** tab ([maintenance log](#asset-maintenance-log)).

**Search & Sort:** the search bar filters types by name, manufacturer or model. The sort menu sorts by name, unit count or rental cost.

**Maintenance:** **Maintenance…** removes a unit from service. Type the cause and notes. **Back in Service** puts it back into service. The Audit Log and syslog record the two actions.

**Retiring:** you cannot delete asset types and units. You can only retire them. When you retire a type, the app also retires all its available units. Select **Show Retired** to see retired entries in the list. The **Retired Archive** button opens the full [retired-assets history](#retired-assets).

**Header tools:**
- **Retired Archive**.
- **DB Tools** ([Asset DB Tools](#asset-db-tools)).
- **Warehouse Locations**: the central list of storage locations that you can select when you edit a type.
- **Company Rates**: all special rates in one list. Filter by company and by period (*Current / Upcoming / Expired / Current + upcoming / All*), find rates, and use **Download CSV**.
- **⚠ Overbooked**: this button shows only when the demand on the busiest day for an item, for all shows, is more than its usable units. It lists those items.

**✎ Bulk: Hide from Advance Picker:** this button puts checkboxes in the finder. Select types, or select a full category or group to select all of its types (— shows a mixed selection). Then click **Save**. The Add Asset dialog on the show page does not show the selected types. Only the [Asset Approvals](#asset-approvals) page can add them. That dialog continues to list the components of a system or package by name, because they are rented as part of the kit.

**Systems & Packages:** a *system* is a type that has component types, with a quantity for each component (for example, a podium package). A *package* is a bundle or a quote line. **+ New** opens the type editor with System selected. Select a system to see its components, to **+ Add** a component type, or to go to a component. When you book a system, the app also books its components and does an availability check on them.

**Availability:** when you add an item to a show, the app does an availability check for the rental period. The check includes units in maintenance, reserved spares and the bookings of other shows. *In use* is the busiest day in the window (refer to [Assets Tab](#assets-tab)). From the show page, the app refuses an add that overbooks. Only the Approvals page lets you overbook intentionally.

**Rental pricing:** when you add an item to a show, the app **locks** the price immediately. If the rate card changes after this, the reservations on shows keep the initial price. New reservations use the price at that time (or the applicable company rate).

### Asset Approvals

**ASSETS → Approvals** (`/assets/approvals`) — admins, content admins and Asset Managers give approval to the assets of each show before the assets go out. The badge in the sidebar counts the shows that wait for approval and have a load-in from today to six weeks after today.

- **Window:** the page lists shows by the load-in (First Call) date. To set the window, do one of these steps:
  - Set **FROM / TO** and click **Apply**.
  - Use a preset (**↻ Past 3 weeks**, **↻ Today + 3 weeks**, **↻ Today + 6 weeks** — the default).
  - Go to the previous or next window with **« Prev / Next »**. Each step is the length of the window.

  **Hide shows with no requests** removes shows that have no asset requests.
- **Show cards** show a status and the total. The status is one of these: **Approved** (put the pointer on it to see who gave approval and when), **⚠ Pending**, **No requests**, or violet **Past** after the load-in date. In the card: **Open show ↗**, **+ Add Asset**, **+ External Rental** (description, cost, optional invoice or quote PDF), and **✓ Approve** or **Unapprove**.
- **Lines** show the item (with **UNIT &lt;barcode&gt;** when a unit is pinned), quantity, rental dates and unit price. You can edit the dates in the line, in the engagement of the show (First Call → Final Out). You can change the **unit price** for this show only. This is the *only* page where you can change prices. **↻** puts back the price that the app recorded when the line was added. **×** removes a line or an external rental.
- **+ Add Asset** finds all items by name, category or manufacturer (or filter by category). This includes items that the picker on the show page does not show. Then the dialog shows fields for a unit (or *any available unit*), quantity, unit price (from the rate card), rental dates and notes. If the add overbooks, an **Availability Override** warning shows, and **Add to Show** shows a confirmation message. Refer to [Assets Tab](#assets-tab).
- **After approval:** each change to the assets of a show after approval sends the show back to **Pending**. This includes changes from the show page, from this page, or from a piano-tuning pin. The app emails the approvers a list of the assets that were added, removed or changed. Asset Managers also get a bell notification. If a person puts the assets back to the condition at approval,
 the show gets approval again automatically. **Unapprove** removes the approval.
- You can edit previous shows, to correct costs at the last minute.

### Importing from RentalWorks

If your organization used **RentalWorks** before (rental management software by Wynne Systems / HelixIntel), you can import all of your inventory into the Asset Manager in one step. Use the migration script `import_assets.py` that comes with the app.

#### What you need

Two Excel exports from RentalWorks (export them from its reporting module):

| Export | File naming pattern | Contents |
|--------|--------------------|-|
| Rental Inventory | `RentalInventory_<date>.xlsx` | Item types: name, category, manufacturer, part number, daily/weekly rates, active/inactive |
| Items | `Item_<date>.xlsx` or `Items_<date>.xlsx` | Physical units: barcode, serial number, status, purchase date, replacement cost, depreciation date |

#### What gets imported

| Source | Destination | Notes |
|--------|------------|-------|
| `InventoryType` | `asset_categories.name` | Top-level groups (for example, Audio, Video, Lighting) |
| `Category` | `asset_types` (parent tier) | Mid-level categories in each type |
| `Description` | `asset_types` (leaf tier) | Make and model names |
| `Manufacturer` | `asset_types.manufacturer` | |
| `ManufacturerPartNumber` / `SubCategory` | `asset_types.model` | The script uses the part number first. If there is no part number, it uses SubCategory |
| `DailyRate` | `asset_types.rental_cost` | Rental price for each day |
| `WeeklyRate` | `asset_types.weekly_rate` | Rental price for each week (shows use it in the weekly rate calculation) |
| `Inactive` | `asset_types.is_retired` | Active inventory does not show retired types |
| `BarCode` / `SerialNumber` | `asset_items.barcode` | The barcode, if RentalWorks records the item by barcode. If not, the serial number |
| `InventoryStatus` | `asset_items.status` | IN / IN CONTAINER / STAGED → `available`. IN REPAIR → `maintenance` |
| `PurchaseDate` | `asset_items.year_purchased` | The year from the date |
| `DepreciationStartDate` | `asset_items.depreciation_start_date` | |
| `ReplacementCost` | `asset_items.replacement_cost` | |
| Container assignments | `asset_items.container_item_id` | Physical cases and racks, connected to their contents through `ContainerBarCode` |

#### Running the import

```bash
# From the ShowAdvance directory:
python3 import_assets.py \
  --inventory /path/to/RentalInventory_2026-03-30.xlsx \
  --items     /path/to/Items_2026-03-30.xlsx

# Options:
#   --inventory PATH   Path to RentalInventory export (required)
#   --items PATH       Path to Items export (required)
#   --force            Skip duplicate-data guard (use if re-running)
#   --dry-run          Print what would be imported without writing anything
```

Example output (your numbers are different):

```
[1/4] Categories:   9 created
[2/4] Parent types: 46 created
[3/4] Leaf types:   334 created
[4/4] Items:        1503 created  (0 warnings)
      Containers:   99 assigned
Done. Import complete.
```

#### Notes

- The script writes to the PostgreSQL database that `.env` sets, in ONE transaction. If there is an error, the database rolls back all of the import. (To have a restore point, make a `pg_dump` first, or use Settings → Server → Backups → Run Backup Now.)
- Use `python3 import_assets.py --dry-run` first. It shows the import and does not change the database.
- If the Asset Manager has data, the script stops. To continue, use `--force`.
- With `--force`, the script does not add rows that make duplicate category or type names. It does not change the records that are in the database.
- The three-level hierarchy (`InventoryType → Category → Description`) agrees with the structure of the Asset Manager through `parent_type_id`. No change to the schema is necessary for the hierarchy.

---

### Asset Financial Tracking

Each unit can keep financial data:

| Field | Description |
|-------|-------------|
| Condition | excellent / good / fair / poor / retired |
| Year Purchased | The calendar year when you bought the unit |
| Purchase Value | The initial cost in dollars |
| Depreciation (years) | The time for straight-line depreciation |
| Warranty Expires | The date when the warranty stops |

When **Purchase Value** and **Depreciation Years** have values, the unit detail panel shows the live **remaining capital value** with a color bar. The bar changes from green to amber to red as the asset gets near full depreciation. The calculation is straight-line: `remaining = max(0, value − (value ÷ years) × age)`.

### Asset Maintenance Log

Each unit has a log that records its history. Open it from the **Log** tab in the unit detail pane.

| Log Type | Use for |
|----------|---------|
| `note` | General observations |
| `damage` | Damage that you see during use or inspection |
| `service` | Repairs, cleaning, calibration |
| `usage` | Important events during use |

Each entry records a date, the author (the user who is logged in) and a text. To add an entry, select the type and date, type the entry and click **+**. Each person who can open the Asset Manager can delete an entry (**✕**). The app keeps entries for all time, also after a unit is retired. A completed [piano tuning](#piano-tuning) adds a `service` entry on the unit that the tuner tuned, and keeps the entry up to date.

### Retired Assets

Open it with the **Retired Archive** button in Asset Manager, or with **ASSETS → Retired Archive** in the sidebar (`/assets/retired`; admins, content admins and Asset Managers).

The page has two sections for retired assets:

1. **Retired Item Types** — somebody retired the full type. **View Units** opens a row and shows all units of that type.
2. **Individually Retired Units** — the parent type is active, but somebody retired this unit. The table shows condition, purchase value, warranty, and a link (*N entries*) that opens the log history of the unit in the table.

All records are **read-only**, and the app keeps them for all time. **← Asset Manager** goes back.

### Asset DB Tools

**DB Tools** in the Asset Manager header (`/assets/db-tools`; admins, content admins and Asset Managers) gives direct, audited access to the asset tables. Use it to repair rows that the usual finder cannot get to: a type with no group, a duplicate type, or a broken reference.

- **Integrity Scan** does a set of checks. Each check has a tag (ERROR / WARN / INFO) and a count. The checks find:
  - types that point to a parent or category that is not in the database,
  - units that point to a type that is not in the database,
  - show lines with broken references,
  - available units in retired types,
  - active types in a retired group,
  - system member links with problems,
  - duplicate type names in a category,
  - group rows that also have the data of an asset,
  - components that are also systems,
  - systems or packages that are also groups, or that have no components,
  - types that are not in a group.

  **details** goes to the rows. **↻ Re-run** does the scan again.
- **Browse & Edit** — select a table (categories, types, units, show lines, system members, warehouse locations, logs, maintenance). Find rows by name, barcode or id, and go to other pages with **‹ Prev / Next ›**. Type rows show a role badge (GROUP / LEAF / STANDALONE / SYSTEM) and their reference counts (units, children, show lines, memberships).
- **Row actions:**
  - **✎ Edit** changes columns from an approved list, with reference checks.

  - **⇄ Merge** puts a duplicate type into the correct type. Its units, show lines (with their locked prices) and system links move to the correct type.
  - **⤵ Move children** moves the children to a different group.
  - **✕** deletes a row. The app does not delete a row while other rows refer to it. A different **Force Delete** step tells you all the data that it also deletes.
- The Audit Log records each change with before and after snapshots. You can undo the change there (**Audit Log** button in the header). When you edit a show line, the app does the asset approval check for that show again.

### Reports

**REPORTS → Reports** (`/reports`). One filter bar applies to all tabs:
- A **FROM / TO** date range on the effective date of each show (the show date, if not, the load-in, if not, the first performance).
- **Venue** and **Arts Group**.
- Presets — *This month*, *This year*, *Last 12 months*, *Next 12 months*, *All time* — fill the dates. **Run** loads the tab again.
- **More filters** gives more filters. **Clear** resets them. The button shows how many are set. The filters are:
  - one **Show** (type to find it),
  - shows that **had an item booked** (a group counts its child items, and systems and packages count their components),
  - shows that **had a category booked**,
  - shows that used a **Job position** or **Technician**.

Reports do not include test or demo shows at any time. You can link to a tab with `?tab=<key>`. For example, the **Work history** of an archived technician opens `?tab=lines&tech=<id>`.

Any person who can see one or more tabs can open the page. You see only the tabs that your permissions let you see:
- Overview, Advance Fields and Post-Show Notes: all users with Reports.
- Arts Groups, Assets, Item History and Rental Lines: admins, content admins and Asset Managers.
- The four labor tabs: labor schedulers (admins, staff, content admins, Scheduler flag).
- Piano Tuning: Piano Tuning managers, while the module is on.
- **Sound Levels**: all users with Reports, while the Spot Sound Levels module is on.
- **Weekly Summary**: all users with Reports, while AI is on.

| Tab | What it tells you |
|---|---|
| Overview | Shows by venue, month and status. The money by area (assets, external costs, settled labor, piano). The list of shows that agree with the filters, and if their labor is settled |
| Advance Fields | Select one field of the advance form. The tab shows the answer of each show that agrees with the filters. Use **Answer** (the answers, with the number of shows for each) or **Answer contains** to make the list shorter. List shows *With an answer*, *All* or *Not answered*. For example: Runner = Yes at one venue for a season. Notes, file-upload, PDF-form and piano fields are not in the list |
| Post-Show Notes | The full post-show notes of each show, in groups by venue, with the most recent show first. **Note type** shows only one of: Show Notes (Tour/Client), House Notes, Equipment / Maintenance Issues, Miscellaneous. **Note contains** finds text. **Shows** lists shows with notes, all shows, or past shows with no notes. Click a show to open its Post-Show tab |
| Income & Savings | Asset income (shows that are not internal) and asset savings (shows of an [internal arts group](#arts-groups)), always as two figures, with the external cost. By show, month, Arts Group and venue. With From / To dates, also the part in those dates |
| Arts Groups | For each company: shows, rentals, the items that it rents most, and spend. Click a company to see its items and shows |
| Assets | For each item: times rented, shows, Arts Groups, units out, unit-days, units owned, utilization, revenue, last use. Click an item to see its units and a link to its Item History |
| Item History | Select one or more items (a group counts its child items). You can also select some of their units. The tab shows all shows that rented them, with dates, Arts Group and revenue, for each unit (also units with no rentals) and for each item |
| Rental Lines | All rental lines, with category and item filters. This was the previous Asset Reports page (`/reports/assets` goes to this tab) |
| Labor & Techs | For each technician: scheduled, settled, training and overhead shifts and hours. For each position: fill rate |
| Labor Lines | All shifts in labor requests, with the scheduled technician. When the show is settled, also the settled times, hours and Worked by |
| Break Exceptions | Settled shifts where the lunch did not occur, was shorter or longer than scheduled, was added, or moved |
| Estimate vs Settlement | For each settled show: the labor estimate compared with the labor on the Final Invoice, in dollars, percent and hours |
| Piano Tuning | Tunings and cost by vendor, month, Arts Group, requester and piano |
| Sound Levels | The dB readings that Spot recorded for each performance ([Spot Sound Levels](#spot-sound-levels)). **Compare by** Sensor, Venue, Arts Group, Show, Month, Day of week, Start hour or the answer to an advance field. Select **Sensors**. **Flag Leq at** and **Flag peak at** count the readings at or above these values. For each group: performances, shows, average / quietest / loudest Leq, average and highest peak. Then each recording with Leq, peak, L10 / L50 / L90. Leq averages are energy averages. The tab does not mix readings in different units |
| Weekly Summary | The AI summary of the post-show notes of a week. Refer to [Weekly Post-Show Summary (AI)](#weekly-post-show-summary-ai) |

Click a column heading to sort. You can export each table to **CSV**. A table with more than 8 rows gets a **Find in table** box (the CSV contains the rows on the screen). **PDF** makes a PDF of the tab with its filters on the server, from the same data as the screen. The Arts Group and asset-unit details also have a PDF button. Labor money comes only from the settlement engine (settled shows), and estimates come from the Labor Estimate engine. Thus, a report agrees with the paperwork.

**Saved reports** (the button in the filter bar, with your count) keeps a tab and its filters with a name. Each person can have 100 saved reports. A date range with a name, such as *This year*, is relative: the app calculates it again each time that you open the report. Dates that you type do not change.
 The app saves only the filters, not the results. When you open a saved report, it uses the data of today.

While a saved report is on the screen, a **Saved report** bar shows its name. The bar shows *filters changed* if you changed the filters. **Update** saves the filters on the screen into the report. **×** stops the link to the saved report. Sometimes a saved filter has no data at this time (somebody removed an item, venue or field). In this condition, the page tells you. It does not make the report wider without a message. In the list, each report has **Open**, **Rename**, **Delete** and:

- **Send to…** — gives each selected person (a person who can open Reports) a copy and a notification with a link to it. If you send the same report again, the app uses their copy again. Received copies are not part of their limit of 100.
- **Add to dashboard…** — shows the report as a widget on one of your dashboards. The widget always uses the permissions of the person who **looks** at it. If that person cannot open the tab, the widget shows nothing. On a public dashboard, visitors who are not signed in get no report data.

You cannot save weekly summaries as reports. To open a previous weekly summary, use the list on the Weekly Summary tab.

### Pay Rate Levels & Labor Estimating

Settings → **Technicians** (pay rate levels, per-crew billable items) and
Settings → **Job Positions** (positions) control the data for labor costs:

- **Pay Rate Levels** — hourly rates with names (for example, L1, L2, External) that you give to technicians. Each level has an **In Estimate** checkbox. When the checkbox is on (the default), the pre-show labor estimate can use the rate of the level. The estimate bills each unscheduled position at the **highest** rate of the selected levels, unless the position has a special rate. Clear the checkbox to keep a level for tests but not let it make estimates higher. An example is a "Super Technician" test level with a very high rate. Only admins can change the checkbox. The Audit Log and syslog record each change (`PAY_LEVEL_ESTIMATE_TOGGLE`).
- **Job Positions** — the **Rate ($/hr)** of a position is its *special rate*. This rate is optional. When it is set, the app uses it for that position and not the pay-level or estimate rate. This applies to estimates and to the settlement invoice.
- **Per-Crew Billable Items** — flat charges for each crew member (for example, parking). You select them for each show. They show on the Labor Requests estimate and on the Post-Show invoice. An optional mode puts them into the hourly rate.
- **Overtime** — a technician can work more than **40 hours in one work week (Monday–Sunday)** on a show or event. In this condition, the hours
 above 40 bill at **1.5×** the labor rate. Estimates and invoices show them as different "Overtime (1.5×)" lines. The overtime premium does not apply to per-crew billable items. These items stay at 1×, also when they are in the hourly rate.

Refer to [Labor Requests](#labor-requests) for how these items go into the estimate of a show. Refer to the **Pre-Show Estimate PDF** on the Export tab for the labor and asset quote.

### Job Positions & Categories

Settings → **Job Positions** (schedulers, staff and admins).

- **Venues** — read-only. The app gets this list from the venues on the shows
  in the database.
- **Categories** — skill groups (Audio, Lighting, Video…). Type a name and
  click **Add**. **✎** changes the name and **×** deletes a category.
- **Job Positions** — add a position with its **venue** (or All Venues),
  **category**, name and an optional **rate ($/hr)**. This rate is the special
  rate of the position (refer to [Pay Rate Levels & Labor Estimating](#pay-rate-levels--labor-estimating)).
  Select **Training / class only** for a position that the Skill Tracker
  records, but that labor requests and the scheduler do not show. The TYPE
  column shows *Training* for these positions. **✎** edits a row and
  **×** deletes a row.
- **Labor Day Presets** — on the same tab. Refer to the section below.

### Labor Day Presets

Settings → Job Positions → **Labor Day Presets** (schedulers, staff and
admins). A preset is a standard set of positions and call times, for example the crew
that a show night always must have. On the Labor Requests tab of a show, use
**Tools ▾ → Apply preset** to add a preset to a day.

- **+ New Preset** (or **Edit** on a preset in the list) opens the editor. Type
  a name. Then add one row for each position with **Qty**, **In**, **Lunch 1**
  start/end, **Lunch 2** start/end, **Out** and **Notes**. Use 24-hour times.
  To fill in the times on the show, keep them blank. Use **+ Add Position**,
  **×** to remove a row, and **Save Preset**. **Delete** removes a preset.
- When you apply a preset, the app adds *quantity* labor request lines for each row
  to that day. It does not change or remove the labor requests that the day
  has. The Audit Log records presets, and you can undo them from the Audit
  Log.

### Technicians & the Archive

Settings → **Technicians** (schedulers, staff and admins) has three panels:

- **Pay Rate Levels** — a name and an hourly rate, **Add Level**. ✎ edits and × deletes a level.
  Refer to the **In Estimate** checkbox in
  [Pay Rate Levels & Labor Estimating](#pay-rate-levels--labor-estimating).
- **Technicians** — add a technician by name, with a rate level if necessary.
  **✎** changes the name or the level in the row.
  - Use **Archive** to remove a technician who left. The technician goes out of
    this list, the Skill Tracker and all scheduling pickers. But all previous
    shifts, reports and PDFs continue to show the name (Reports show
    *Name (archived)*), and the app keeps the skills.
  - Use **×** (delete) only for an incorrect entry. The app does not let you
    delete a technician who worked a shift.
  - **Archived technicians (n)** opens `/settings/technicians/archived`. This
    page has a card for each archived technician, and a search box. Each card
    shows the rate level, archive date, skills (and training), notes, and how
    many shows and overhead shifts the technician worked, with the dates.
    **Work history** opens Reports → Labor Lines with a filter for the
    technician (for Reports users). **Restore** puts the technician back in
    the list and in scheduling. **Delete** shows only for a technician with
    no shifts. The *Worked by* picker on the Post-Show tab continues to list
    archived technicians (in the *Archived* group). Thus, you can settle a
    previous show.
- **Per-Crew Billable Items** — flat charges for each crew member (for
  example, parking): a name and a cost for each crew member, **Add Item**,
  ✎ / ×. Each show selects the items on its Post-Show tab. A selected item
  bills its cost multiplied by the number of crew members with settled hours.

### Contacts

Settings → **Contacts** (staff and admins). This is the dpc contact
directory: name, title, department, phone and email. Contacts fill the
contact dropdowns on the advance and schedule forms. The PDF emails go to
contacts.

- **Search** and the **department** filter make the list shorter. Use
  **+ Add Contact**, **✎** (edit) and **×** (delete).
- A **USER** badge shows a contact that is a copy of a user account (refer to
  [Contacts ↔ Users](#contacts--users)). The name and email of this contact
  change when the user changes.
- **Email recipients (admin only).** The **ALL / ADVANCE / PROD / POST**
  columns show which PDF emails a contact gets: all of them (the previous
  general recipient), Advance Sheet, Production Schedule or Post-Show report.
  Set them in the ✎ dialog. In the same dialog, you can set two filters:
  - A **venue filter**: the contact gets emails only for shows at the selected
    venues. If you select no venue, the contact gets emails for all venues.
    The list shows a *VENUES: n* tag.
  - A **show / event filter**: the contact gets advance and production
    schedule emails only for shows or only for events. The list shows
    *SHOWS ONLY* or *EVENTS ONLY*.

  A contact must have an email address *and* a selected column to get an
  email.
- The **?** adjacent to *Contacts Directory* opens the email-routing table.
  This table shows which email goes to which persons, and which emails go to
  users and not to contacts.

### Arts Groups

Settings → Arts Groups. This page controls the list of touring companies and resident artists that `arts_group_dropdown` form fields use. When a user types a new value into one of these fields, the app adds the value to this list when the form saves.

Each group keeps a primary contact (name, email, phone), notes, and more contacts if necessary (name / email / phone rows in the same Add/Edit dialog). The Audit Log records group and contact changes, and you can undo them there. Syslog records them as `ARTS_GROUP_*` / `ARTS_GROUP_CONTACT_*` actions. When you delete a group, the app also deletes its other contacts. You must have content-admin access to make changes.

**Internal group** (3.99.0): select this in the Edit dialog for a group that is part of our organization.
- Its shows have an **Internal** mark on all reports.
- The value of our gear on its shows is **asset savings**, because no rental was necessary. It is not asset income. The reports do not add the two figures. External rentals stay a cost.
- The mark applies to past shows also, because the reports read it from the group each time.
- Prices and invoices do not change.
- You cannot delete an internal group that shows use. First move its shows to a different group, or clear the mark.

### Users & Roles

| Role | Access |
|------|--------|
| `admin` | Full access: all shows, all settings, and control of user accounts |
| `staff` | The same as `user`, plus content-admin access (contacts, form fields, arts groups, PDF Designer, technicians, Manage Shows) and the Labor Scheduler |
| `user` | Can see and edit all shows (Advance Sheet, production schedule, labor requests, assets, notes) |
| Read-only | You select it as a role in the dialogs. The app keeps it as `user` + the `is_readonly` flag |

**Extra permission flags** (set for each user in the Edit User dialog, not related to the role):

| Flag | Effect |
|------|--------|
| `is_readonly` | The user can only see data. Endpoints that change data send 403 |
| `is_scheduler` | Gives access to the Labor Scheduler page, the Job Positions / Technicians settings and the labor presets |
| `is_asset_manager` | Gives access to Asset Manager, Approvals, Retired Archive, Asset DB Tools and the asset tabs of Reports |
| `is_piano_manager` | Piano Tuning Manager: does the work on the Piano Tuning request list (vendor, schedule, cost) |
| `is_document_viewer` | A read-only viewer that can open `/viewer` only. The viewer sees only the permitted venues and PDF types (and, if the admin sets it, the Labor Overview and a Show Calendar) |

**Settings → Users.** An admin adds an account at the top of the page. Give
a username, a display name, an email, a temporary password and a role. The
password must have a minimum of 8 characters, with an uppercase letter and a
punctuation mark. Each row shows:

- the role and flag badges (Scheduler, Asset Mgr, Piano Mgr, Doc Viewer, the
  other-app flags, Locked, must-change-password)
- the date that the account was made
- **Last Active**. Put the pointer on it to see the accurate time of the last
  activity, the last login, and if the person came in on the internal network
  or through the gateway.

Admin buttons on each row:

- **Edit**: display name, email, role, the permission flags above, the
  Document Viewer limits (below) and the *Other applications* flags.
- **Reset PW**: set a new password for the person.
- **Devices**: the browsers and screens that the person used (refer to
  [Devices per User](#devices-per-user)).
- **Require PW Change** / **Cancel PW Change**: the person must select a new
  password at their next sign-in.
- **Lock** / **Unlock**: a locked account cannot sign in. The app keeps its data.
- **Delete**: removes the account. The app keeps the show comments of the
  person, with their name.

You cannot lock or delete your account. You cannot make a password change
necessary on your account. Users that are not admins see the user list
without these buttons.

#### Cross-application account flags (`is_app_user` / `is_app_admin`)

The `users` table is a **shared user directory**. On PostgreSQL, it is in the
`shared` schema (a different schema from the `theater321` schema of this app).
Thus, a number of apps that use the same database can use the same accounts
for sign-in. Two columns are there only for those *other* apps to read:

| Column | Meaning |
|--------|---------|
| `is_app_user`  | The account is a user of the shared application |
| `is_app_admin` | The account is an administrator of the shared application |

- Set them for each user in the Edit User dialog, below **OTHER APPLICATIONS**.
- **321Theater does not read these columns.** The app does not load them into
  the session, and they do not control access to a route. They have no effect
  on this app. They are data storage only. This page shows them because this
  app is the shared user manager.
- The two flags have the initial value `0`. A different app reads them directly
  from the shared `users` row, for example
  `SELECT is_app_user, is_app_admin FROM users WHERE username = %s`.

#### Document Viewer

A Document Viewer is a stricter type of read-only user. It is for persons who are
not in the organization (touring crew, vendors, FOH supervisors) who must see
only some PDFs.

- Set **Document Viewer** in the Edit User dialog. This checkbox also sets `is_readonly`.
- Select **Allowed Venues** (multi-select, empty = all venues) and **Allowed Document Types** (Advance, Production Schedule, Post-show Notes, empty = all).
- The same box has two more settings that you can select:
  - **Also allow read-only access to the Labor Overview page**: the [Labor Overview](#labor-overview), with show names as plain text, not as links.
  - **Also show a Show Calendar page**: only the shows that the viewer can see.
- After login, viewers go to **Documents** (`/viewer`). This page shows the shows that they can open, in groups by venue, with the date and time. It has a search box for all venues. The permitted venues and PDF types are below the title. **Open →** goes to the page of the show, which lists each permitted PDF. Click one to open that PDF in a new tab.
- **Show Calendar** (`/viewer/calendar`, if permitted): a *Week at a glance* show count, and a month grid. The grid has chips for ↓ Load-In (blue), ★ Show day (green) and ↑ Load-Out (amber). A chip opens the PDFs of the show. Use **‹ Prev / Next ›** to go by month, **Today**, or a From / To range.
- **My Account** (`/viewer/account`): the viewer can change their password (the password at this time, then the new password two times). The button is enabled when the new password obeys all the rules.
- The sidebar has only **Documents**, **Show Calendar** and **Labor Overview** (if permitted), **My Account** and **Log out**. The `@before_request` gate sends all other endpoints back to `/viewer`. API calls send 403 JSON.
- The app records each PDF download in syslog as `VIEWER_DOC_ACCESS`, with the show id, the PDF type, the viewer, and the source IP.
- When an admin changes the doc-viewer flag, the app stops all active sessions of that user. Thus, the change has an effect on the next request of the user (no 5-minute wait).
- An admin cannot set the flag on for **their** account. This prevents a lockout of the admin.

The PDF route of the viewer uses the `export_advance` / `export_schedule` / `export_postnotes` builders again. The PDFs and their content are the same. The only difference: the route also checks the group ACL of the user. It also checks the permitted venues and PDF types of the viewer.

### Devices per User

Settings → Users → **Devices** (admin) lists the browsers and screens that a
person used. There is one row for each browser and screen size. The row shows:

- the browser, operating system and device type (phone / tablet / desktop)
- the screen and window size, the display scale, and touch
- the site mode that it used (mobile / desktop), the locale and the time zone
- when the app saw it last and first, and the number of visits.

Put the pointer on a row to see the full user-agent string. Each browser
sends its data when the person opens the app, a maximum of one time in 6
hours. The app keeps the rows for 180 days. This information is only for
troubleshooting ("it looks incorrect on my phone"). It does not change what a
user can do.

### View As (Role Preview)

Admins can see the site as a different role sees it, without a log out. The **View site as…** dropdown is at the bottom of the sidebar, above your name (admin only).

| Preview Mode | Shows the site as |
|---|---|
| **Staff** | Staff / content admin (contacts, form fields, technicians, Manage Shows, Labor Scheduler) |
| **Regular User** | A standard user |
| **Read-only** | A read-only user (see only, no edits) |
| **Scheduler** | A user with the Scheduler permission |
| **Asset Manager** | A user with the Asset Manager permission |
| **Piano Tuning Manager** | A user with the Piano Tuning Manager permission |

In preview mode, an amber banner shows at the top of each page. The sidebar shows *viewing as …* below your name. All changes that you make have an effect as if you had that role. To get full admin access again, click **Exit Preview** (or **↩ RETURN TO ADMIN** in the sidebar). The app keeps your real session. The role in the database does not change.

### Registration Approval

New users can register at `/register`. The procedure:
1. The user fills in the registration form and completes the Dino CAPTCHA (a score of 1 or more is necessary).
2. The app sends a confirmation email. The user must click the link to make sure that the address is correct.
3. The admin sees the requests that wait for approval in Settings → Registrations (with a badge count). Each request shows the username, display name, email, the time of the request and if the user confirmed the email. **↻ Refresh** loads the list again.
4. The admin selects a role (User / Staff / Admin) and clicks **Approve** (or **Deny**).
5. The user gets an approval email and can log in.

**Forgot password:** Go to `/forgot-password`. The app sends a reset link by email. The link stays correct for 2 hours. This page also has a CAPTCHA.

### Show Archiving

When you archive a show, the app removes it from the **Shows** board (`/shows`).
The app does not delete data. You can restore an archived show at any time.

- **Automatic**: the app archives a show a set number of days after its last
  date. The last date is the latest of the performance dates, the load-out date
  and the legacy show date. Set the number of days at the top of Settings →
  **Shows** (admin, `auto_archive_days`, default **3**, 0 = the day after the
  last date). Until then, the show stays on the Shows board with the mark
  **PAST**. The tooltip of the badge (and the Manage Shows list) gives the day
  that the app will archive it. The app does not archive a show automatically
  if it has a performance with no date, or no dates.
- **Manual**: Settings → **Shows** (the **Manage Shows** page, admin/staff)
  lists all shows, active and archived. It has:
  - a search box (name, venue, year) and a status filter
  - a TEST badge on test/demo shows
  - the date(s), the number of performances, and the user who made the show
  - **Archive** / **Restore** buttons for each show.

  The **Archived** tab of the board (`/shows/archived`) also lists archived
  shows, with **Restore** (and, for admins, **Delete**). When you restore a
  show, it gets the same number of days again, counted from the restore
  (`shows.restored_on`). Before 3.6.0, the app archived a restored show again in one
  minute if its dates were before today.

Manage Shows has no delete. Only an admin can delete a show for all time
(**Delete** on the Archived page, or the bulk API with an explicit
confirmation).

### Clone a Show

Settings → **Shows** (the Manage Shows page) has a **Clone** button on each show for **admins**. A read-only admin does not get the button, and the server refuses a read-only admin (403). A clone makes a **new** show from a show that is there, in one step. The app does not change the initial show.

**The dialog** has these fields:

- **New show name** (default: the name of the initial show + " (copy)", a maximum of 200 characters).
- **New start date.** All dates move by the same number of days: the new start minus the first date of the initial show. The first date is the earliest of the load-in, the show date and the first performance.
  - **First Call (load-in)**, **Final Out (load-out)** and each performance move with the start date. If you edit one of them, it stays as you set it.
  - You can change, add (**+ Add performance**) or remove performances (a maximum of 200).
  - If a day has a performance that you moved by a different number of days, that day moves with that performance.
  - The app calculates the date and time of the new show from its performances.
- **Also copy (dates move with the show)**: three boxes. All three are selected by default:
  - **Production schedule**: the schedule rows, on their new days (the app does not copy piano-tuning rows).
  - **Labor requests + Day PMs**: the labor requests and the covering PM / notes of each day, on their new days. The app gives **no technicians** to the labor requests, and does not mark them as scheduled.
  - **Gear**: asset lines and external rentals.
    - The rental windows of the assets move with the show (in the dates of the new show).
    - The app sets the price of each line again **at the rates of today**. A line with a price that a person changed keeps that price.
    - The app **unpins** pinned **units** and does not copy retired items.
    - The show must get **asset approval again**.
    - External rentals copy their description and cost only (no paperwork file). The app does not copy piano-tuning charges.

**The app always copies:**

- the Advance Sheet. It does not copy file-upload, PDF-form and piano-tuning fields, because they refer to the files and tunings of the initial show. Other date fields move by the offset.
- the venue, show mode, Arts Group, cast and crew counts, and labor notes.
- the settings of the Schedule tab. Dark days move to their new date. If that date is not a day of the clone, the app does not copy the dark day.
- the Sign-In Sheet names, and the billable-extras selection of the show.

The clone of a test/demo show is also a test show.

**The app does not copy:**

- comments, files, PDF exports and versions, history
- post-show notes and the labor settlement
- piano tunings and sound-level captures
- e-mail logs (thus the app sends the advance e-mails of the clone as usual)
- notifications and inbox conversations
- Prism links and project links.

The clone starts active, unsettled and not approved.

**Gear that is not available on the new dates:** the app does not make the clone. The dialog lists the over-booked items (an item, or a component of a kit). You can:

- change the dates
- clear **Gear**
- click **Book anyway**. This books the gear as an availability override. The app records each line (audit `availability_override=1`, syslog `ASSET_AVAILABILITY_OVERRIDE`).

Each change in the dialog removes the **Book anyway** selection. The app checks availability again immediately after it saves the clone. If a different person booked the gear at that time (and you did not select **Book anyway**), the app removes the clone (audit `SHOW_CLONE_ROLLBACK`). The dialog then shows the same selection again.

When the app completes the clone, the dialog shows the number of performances, schedule rows, labor requests, asset lines and external rentals that the app copied. It also shows the items to examine on the new show. The app records each clone in the audit log and in syslog (`SHOW_CLONE`).

### Form Field Customization

Settings → Form Fields (admin or content_admin). There are five sub-tabs:
**Advance Fields**, **Schedule Fields**, **Conditions**, **Day Templates** (refer to
[Schedule Day Templates](#schedule-day-templates)) and **PDF Form Templates →**
(a different page, refer to [PDF Form Templates](#pdf-form-templates)).

**Advance Fields:**

- **+ Add Section**. Each section has **Edit** and **Delete**. **Edit** sets
  the label, key, icon, if the section can collapse, if it is open or closed
  by default, and an optional linked asset category.
- Drag the **⠿** handle to change the sequence of sections or fields.
- Each field row shows its label, key, type and condition, with **Edit** and
  **×**.
- The settings of a field:
  - label, key, type, section
  - options (one on each line, for dropdowns), placeholder
  - **width hint** (full, half, third, quarter, sixth)
  - **conditional show-when**, **change alerts**, an **AI hint** for AI Extract
  - *collapsible notes field*, **Hide from PDF exports**
  - more settings for some types: a yes/no can show as a button toggle, a
    contact dropdown can show only one department, a file upload can show as a
    button only.
- Changes apply to all shows immediately.

**Schedule Fields** are the *Venue & Tech Info* fields on each Production
Schedule (and its PDF). Each field has:

- **+ Add Field**, label, key, type (text or textarea), half / full width
- an optional **link to an advance field**. Then the app copies the value from
  the Advance Sheet, and the value is read-only on the production schedule.
- *Render in the Show Contacts section*: the field shows in the list adjacent
  to the dpc contacts, not in its usual position.

Drag ⠿ to change the sequence.

Field types: `text`, `textarea`, `date`, `time`, `number`, `yes_no`, `select`, `checkbox`, `contact_dropdown`, `arts_group_dropdown`, `file_upload`, `notes`, `pdf_form`, `piano_tuning`

**Preview form** (3.99.0): opens the Advance Sheet and the Production Schedule as a new, empty show gets them. Enter answers to see the conditional fields show and hide. The app does not save them. **Show hidden fields** shows the hidden fields and why they are hidden. **Phone view** shows the form on a phone.

**Conditions** (*conditional show-when*): `field_key=Value`, for example `runner_needed=Yes`.

| Write | It is true when |
|---|---|
| `key=Yes` | the answer is Yes |
| `key=A,B` | the answer is A or B |
| `key!=A` | the answer is not A (no answer is also OK) |
| `key1=A && key2=B` | the two rules are true |

- There is no OR between two different fields. An answer that has a comma cannot be in a condition.
- An option of a dropdown can have its own condition: `Option | key=Value`.
- The **Conditions** sub-tab (3.99.0) tells you in plain words what each condition does and shows the problems. **Check a condition** examines a condition that you paste, or lets you make one from lists. The field dialog has the same help.
- A condition only hides a field on the page. The field keeps its saved value, and the advance PDF prints that value.

**Multi-select fields** have two more settings:
- **Allow multiple selections**: the field shows as a checkbox popover, not as a dropdown with one selection. The app keeps the values as a JSON array.
- **Auto-check visible options when 2 or fewer are shown**: when a conditional filter shows only 1 or 2 options, the app selects those options. It does not change a selection that the user made.

**`notes` field type**: a read-only block of text on the Advance Sheet for instructions, links and other items. The text is in the field configuration (Notes Body). The app makes links from URLs automatically. The block does not print on the advance PDF.

**`pdf_form` field type**: refers to a PDF template (refer to *PDF Form Templates* below). On the Advance Sheet, the field shows as a "Fill out form →" button. Click it to open a dialog with the PDF and an input at the position of each placed field. The app saves the values automatically. The export endpoint puts them into a filled PDF that you can download.

**`yes_no` on the PDF**: the advance PDF prints only `Yes` answers. It does not print blank or `No` answers. This keeps the paperwork clear.

**`piano_tuning` field type** (3.16.0): the full Piano Tuning request panel (the tunings of the show, **+ Request Tuning**, cancellation requests, the link of the manager to the Piano Tuning list).
- Put it in a section, at a position, the same as a different field. Its label is the panel title, and its help text shows below the title.
- It shows on the screen only. It does not print on the advance PDF.
- It does not show when the Piano Tuning module is off.
- A form can have only one.

**Change Alerts (for each field)**: you can set a field to send an alert to one or more **departments** and/or named **contacts** when its value changes. This is not possible for `notes`, `pdf_form` and `piano_tuning` fields. The alerts have a debounce: a background job starts each 10 minutes. It sends an alert only when the value did not change for 5 minutes. Thus, quick changes and changes back to the initial value do not send more than one email. Recipients with a link to a system user also get an in-app notification.

### Schedule Day Templates

Settings → Form Fields → **Day Templates** (admin or content_admin).
These are prepared schedules for one day (Load In Day, Concert Day…). A day of
a Production Schedule applies a template from **Tools ▾ → Apply template** in
the header of the day. If the day has rows, you can replace them or merge the
template with them.

- **+ New Template** opens the editor: a name and rows of **Start**, **End**,
  **Description** and **Notes**. Use **+ Add Row** to add a row and **×** to
  remove a row. Then click **Save Template**.
- Each template in the list has **Edit** and **Delete**.
- You can also save a template directly from a show: the Production Schedule
  menu **Tools ▾ → Save day as template…** (admins and content admins).

### PDF Form Templates

Settings → Form Fields → **PDF Form Templates →** (admin or content_admin).

- **Upload New Template**: a name, the PDF (all flat / non-fillable PDFs are correct) and an optional description. **Upload PDF** opens the builder.
- The **Existing Templates** list shows the pages, placed fields and last update of each template. It has **Open builder**, **PDF** (the initial file) and **×** (delete). Before you delete a template, change all `pdf_form` fields that use it to a different template.
- In the builder, click the title to change the name of the template. **Default new-field type** sets the type of the next field that you draw.
- Drag rectangles onto the page to put fields on it. Click a field to change its name, its type or its size (drag a corner), or click **Delete field**.
- Field types: `text`, `multiline`, `date` (you select it), `today` (the app fills in the date of today), `checkbox`, `signature` (cursive).
- **Pull from advance**: you can link each PDF field to an Advance Sheet field by its key. On each show, the PDF field starts with the value of that Advance Sheet field at that time. Users can type a different value. The app keeps their value in the submission.
- Click the **View advance field keys** button in the builder sidebar to see all `field_key` + label pairs. The page stays open.
- The app **saves automatically** about 1.5 s after the last edit, and shows a save toast.
- Save: the app keeps the positions as PDF-point coordinates. Thus, the values print in the correct position on export.
- Refer to the template from a `pdf_form` field on the Advance Sheet.

**Signature fields** show in the form as a text input + a font selection (Caveat, Dancing Script, Great Vibes). The fonts are all in `static/fonts/` on the server, with the OFL license. On export, the app prints the signature in the selected cursive font, through PyMuPDF.

The app keeps each submission for one (show, field) pair. The first save keeps a copy of the field configuration. Thus, edits to the template after that do not make the submissions incorrect. The app sends filled PDFs back as `application/pdf`.

### Notification Bell

The in-app notifications are in the **inbox** (3.47.0, refer to [Inbox: Messages, Reminders & Mentions](#inbox-messages-reminders--mentions)). The list is the **Notifications** tab of the inbox panel. The bell in the sidebar footer opens the inbox on that tab.

- The tab shows your latest 100 notifications (newest first). Click an entry to mark it as read and open its item. **Mark all read** clears them.
- ONE status poll (`/api/chat/status`) updates all badges each 30 seconds: the bell, the inbox button (or the mobile **Inbox** tab) and the count on the tab. It polls only when you can see the tab. There is no different bell poll.
- Document-viewer accounts have no bell and no inbox.

Notification types (each item shows its label):
- `field_alert`: a person changed a field with Change Alerts on a show. The user has a relation to that show through a contact link.
- `no_labor_alert`: a show in the near future has no labor request.
- `asset_approval` (3.14.0): the app sends this to Asset Managers (or to the admins if no user has that permission). It occurs when a person adds or changes gear on a show that is not approved, or when the approval of a show stops. There is one item for each show. More edits update it. It opens the Assets tab of the show. When the show gets approval, the item clears for all users.
- `piano_tuning` (3.14.0): the app sends this to Piano Tuning managers for a new request, a change or withdrawal by a PM, or a cancellation request. It opens that tuning (`/piano-tuning?open=<id>`). It clears when the manager does an action. The requester gets one in these conditions:
  - the manager marks it *Seen / In progress* (3.21.0)
  - the tuning is scheduled, moved, completed or canceled
  - the manager declines a cancellation.
- `mention` (3.47.0): a person @mentioned you in a show comment (or in a message that posts to the show comments). It opens the show on that comment. If a person deletes or edits the comment before you see it, the app removes or corrects the notification.
- `report_shared` (3.48.0): a person sent you a saved report (Reports → Saved). It opens your copy.
- `project`: notices about Projects tasks, budgets and comments. Only persons with access to that module get them (refer to [Projects](#projects)).
- `system`: general notices.

Coalescing: if there is an unread notification with the same type, show and key (`field_key`), the app updates it. It does not add a new one (`notify_users(..., coalesce_key=)`).

### Performance Stats

**Settings → Performance** (`/admin/performance`, admin):
- **History:** the response time and DB time of each page, for a period from 7 days to 3 years, Today, or a custom range (**Apply range**). It shows:
  - four tiles: requests, average response, average DB time for each request, and the part of the time in the DB
  - a chart of DB time and app time for each day
  - the **By Page** table: requests, average / minimum / maximum, average DB, DB %, queries for each request, and the slowest query of each page. Click the query to see the SQL.
  - **Slowest Individual Queries**: all queries that use `perf_slow_query_ms` (default 100 ms) or more time. The app keeps them 90 days and shows the top 25 in the period.
- **Day / hours:** one day, hour by hour, for an hour window that you select (**Show**), from `perf_hourly_stats` (the app keeps it 90 days).
- **Live:** each completed request from each worker on each server, some seconds after it occurs. It shows the time, method, page, path, status, total time, DB time and queries.
  - It has a filter box, **Hide polling**, **≥ 250 ms only**, **Pause** and **Clear**, and a continuous average and p95.
  - The capture writes to `perf_request_log` (the app keeps it 2 days). The capture operates only when a Live page is open. The page updates `perf_live_until` each minute. The capture stops 10 minutes after the last update.
  - **Stop capture** stops it immediately. A dot on the **Live** tab shows that the capture is on at this time.
- **Reset stats…** deletes the stats (daily, hourly, slow queries, live log) for a date range (**Reset these days**), or click **Reset everything**. The audit log records it (`PERF_STATS_RESET`).
- Each worker writes its numbers about one time each minute. Thus, History and Day / hours can be a maximum of one minute late.

### Contacts ↔ Users

Each system user has a related `contacts` row. The app uses it for emails and for the lists where you select field-alert recipients. Behavior:

- When you add a user, the app adds a linked contact (with the name and email).
- When you edit a user, the app syncs the name and email of the linked contact.
- At startup, a one-time backfill makes sure that each user has a contact row.
- The contacts list shows a `USER` badge on linked rows. You cannot delete a linked row from the UI (delete the user).

### Test Mode & Bulk Archive / Delete

- **`is_test` flag on shows**: mark a show as a test / demo show. Then reports can filter it out.
  - Endpoint: `POST /shows/<id>/test-mode` with `{ "is_test": true|false }`
- **Bulk archive**: `POST /settings/shows/bulk-archive` with `{ "show_ids": [...] }`
- **Bulk delete**: `POST /settings/shows/bulk-delete` with `{ "show_ids": [...], "confirm": "DELETE" }` (admin only. The confirm string must be the literal text `DELETE`).

### Venues

The app syncs the venue list automatically from show data. You do not keep a
list by hand. You can see the list (read-only) in Settings → Job Positions. Set
the dropdown options of the Advance Sheet for each field in Settings → Form Fields.

### WiFi Defaults

Settings → Shows & Paperwork → Branding & Paperwork → **WiFi Defaults**

Set the default WiFi SSID and password (**Save WiFi Settings**). If a show does not set a WiFi, these values show on the Schedule PDFs as text and as a QR code.

### Paperwork Time Format

Settings → Shows & Paperwork → Branding & Paperwork → **Paperwork Time Format**

Select **Show 12-hour hint on PDFs** (and click **Save**) to print a smaller
12-hour time after each 24-hour time. This applies to the advance, schedule,
post-show notes and labor / invoice PDFs, for example `17:15 (5:15 PM)`. The
app always uses 24-hour time. This setting changes only the PDF output.

### Organization Logo

Settings → Shows & Paperwork → Branding & Paperwork → **Organization Logo**

Upload a PNG/JPG/GIF/WebP logo (a maximum of 2 MB). The logo shows in the PDF
headers for each venue that has no override below.

### Venue Branding (Logos & Paperwork Colors)

Settings → Shows & Paperwork → Branding & Paperwork → **Venue Branding**

This panel holds the full paperwork identity of each venue. The app makes the
venue list automatically from the shows in the database. The list has one line
for each venue. Each line shows:

- the logo of the venue (the organization logo, faded, if the venue has no
  logo)
- if the logo and the colors are custom
- a small sample of its colored bars.

**Edit** opens the editor of that venue. The editor holds the two parts of the
brand:

- **Logo override**: select a logo for the venue, or click **Remove logo**.
  The PDFs that the app makes for shows at that venue use this logo, not the
  organization logo (a maximum of 2 MB, PNG/JPG/GIF/WebP).
- **Paperwork colors**: a selector for the primary color (the structural navy)
  and one for the secondary color (the accent gold).
  - The app calculates the lighter shades (row backgrounds, banners, borders)
    automatically.
  - Each PDF that the app makes for the shows of that venue uses them at its
    next export. This includes the advance, schedule, sign-in sheet,
    labor/estimate and invoice paperwork.
  - A small schedule page shows the result, with the same colors as the PDF.
  - **Save** keeps the logo and the colors together. The app saves the colors
    only if you changed them. Thus, if you save a venue that you did not
    change, the app does not make an override.
  - **Reset colors** sets the venue back to the default theme.
- **Banner text**: the color of the text on the bars with the primary color
  (section headings, day banners, table headers, total bars).
  - **Auto** (the default) selects white or near-black for contrast. Clear it
    to select a color.
  - The preview shows the banner. If the contrast ratio is less than 4.5:1, a
    warning shows. The app uses your color as you selected it.
  - The softer text on the bars (column legends, 12-hour time hints) uses a
    muted shade of this color. The accents with the secondary color on the bars
    keep their color.

If you do not set an item, it keeps the app defaults. Thus, a venue with no
configured row prints the same as before.

### Upload Size Limit

Settings → Server → Files → **Upload Size Limit**

The maximum size of an attached file (default 20 MB, maximum 500 MB).

### Email Settings

Settings → Email (admin). Configure the outgoing email for all messages that the app sends (PDFs to contacts, alerts, account emails).

| Setting | Description |
|---------|-------------|
| Sending method (Email Mode) | **SMTP Relay** or **Direct Send (MX Lookup)**. Click **Save Email Mode** |
| SMTP Host / Port | The address and port of the mail server (default 587) |
| Security | **STARTTLS** (port 587) or **SSL/TLS** (port 465) |
| Username / Password | The credentials for authentication |
| From Address | The address of the sender |
| Test send to | The address for **Send Test Email** |
| Display Name / EHLO Hostname | For Direct Send only: the From name that people see, and a custom EHLO hostname |

**Save SMTP** saves the relay settings. **Send Test Email** sends a sample in
the branded layout.

**Message Content**: the subject line and body text of all PDF emails. This
includes the automatic sends and the manual *Email PDF* sends from a show. If
you keep a box blank, the app uses its built-in default. The app fills in the
variables for each show: `{show_name}`, `{show_date}`, `{venue}`, `{pm_name}`,
`{type_label}` (Advance Sheet / Production Schedule / Post-Show Report),
`{pdf_filename}`, `{sender}`, `{sent_datetime}`, `{sent_date}`, `{sent_time}`,
`{app_name}`. Click **Save Message Content**.

**Next Scheduled Send**: a preview of the next automatic PDF emails (which
shows, which PDF, when). The app calculates it from the saved settings, the
active shows and the emails that it sent before. After you save changes, click
**Refresh**. The preview uses the same planner as the send. But it does
not show that SMTP operates correctly. Use Send Test Email for that.

The Email tab also has the schedules for automatic sends:

- the **Advance Sheet** and **Production Schedule** auto-emails
- the shared **send hour**
- **Labor — No-Request Alerts**.

The labor alert tells schedulers (users with the Scheduler permission) about active shows that come near their date with **no labor request at this time**. Then the schedulers can do the necessary work.

- Configure an enable toggle and a maximum of two windows before the show (default 14 and 7 days before). The second window is optional. 0 disables it.
- Each show sends an alert one time for each window:
  - One digest email goes to each scheduler with an address. It lists all the applicable shows (the breakdown).
  - **Also**, each show gets an in-app notification, with a link to its Labor Requests.
- The app does not send an alert for a show that has a labor request.
- The alerts go at the shared send hour.
- The same safeguards as for the PDF auto-emails apply: only the leader sends, and the app does not send when PostgreSQL is not available.
- Each send writes a `NO_LABOR_ALERT_SENT` syslog line.

**Links in emails (public base URL / `ALLOWED_HOSTS`, 3.29.0).** If the `public_base_url` app setting has a value, the app makes all links in emails from it, for example `https://dpc.321.theater`. This applies to password reset, e-mail confirmation, registration review, alerts, inbox e-mails and maintenance notices. **No Settings page sets this value.** It is a row in the shared `app_settings` table (one value for all servers on the database). Set it with SQL, for example in `psql` as the database user of the app:

```sql
INSERT INTO shared.app_settings (key, value) VALUES ('public_base_url', 'https://dpc.321.theater')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
```

(`shared` is `PG_SHARED_SCHEMA`.) The change applies immediately. A restart is not necessary.

If the value is blank, a link uses the address that the browser used for that request. But the app does this **only** if the address is one of these:

- an IP address
- `localhost`
- a request through the VPS gateway
- a host name in `ALLOWED_HOSTS` in the `.env` of that server (comma-separated, not case-sensitive, without a port).

Thus, a forged `Host` header cannot put its name into a reset link. If not, the app does not put the link in the e-mail, and it does **not send** a password reset (syslog ERROR `PASSWORD_RESET_NO_URL user=… host=…`). Thus, if users open a server through a host name (for example a test server), you must set `public_base_url` or put the name in `ALLOWED_HOSTS`. If you do not, password resets do not operate correctly. Background jobs (no-labor and field-change alerts, inbox / mention / reminder e-mails) have no browser request to use. Maintenance notice e-mails do not use the address of the browser. Thus, their links show only when `public_base_url` has a value.

### Email Activity, Send Errors & Resend

Settings → Email (admin), two panels:

**Email Activity**: one row for each recipient of each email that the app sends. The app **keeps this send history for all time**. There is no clear button (3.23.1).
- **Filters:**
  - search for a recipient or a subject
  - result (delivered / failed)
  - type (Advance PDF, Production schedule PDF, Post-show PDF, Asset approval, Piano tuning, No-labor alert, Advance change alert, Account, Password reset, Email confirmation, Sign-in code, Maintenance, Email test)
  - a date range.

  The results load 100 at a time (**Load more**).
- **Click a row** to see the details: the recipient, the time, the type, the show and the user who started the send. The details also show the history of that address (*N logged · N failed · last delivered …*). **All emails to this address** filters the log to that recipient.
- **Why it failed:** each failure gets a cause in plain English and the action to do. The raw error and the SMTP code of the server are below it. The causes are:
  - the server rejected the address
  - the mailbox is full
  - the server rejected the email as spam or because of a policy
  - the SMTP login was not successful
  - the connection timed out
  - the app cannot connect
  - a TLS mismatch
  - direct delivery could not get to the domain
  - a temporary failure
  - email is not set up
  - the app stopped the email on a test server.

  If a server refuses some recipients of a send, the app records only those recipients as failed, each with its error.
- **Preview + Resend:** the dialog shows the message as the app sent it and lists its attached files. **Resend** sends the same subject, body and attached files again. You can send it to the initial address, or to a corrected or an added address. A resend is a new log row with a link to the initial row (audit `EMAIL_RESEND`, syslog).
- **Retention:** the app keeps the message *content* for preview and resend. Select the period in the panel: 30, 60 (default), 90 or 180 days, or 1 year. After that period, the app removes the content and keeps the log row.
  - **The app does not keep sign-in codes, password-reset emails and email-confirmation emails, and you cannot resend them.** Their content is a credential. Tell the person to make a new request.
  - Emails that the app sent before 3.23.0 have no kept content.

**Email Send Errors**: a to-do list of failed recipients, with the same short cause. It has **✓ Reviewed**, **↻ Resend** (correct the address first) and **Clear reviewed**. A clear only removes items from this list. The sends stay in Email Activity.

The **Send Test Email** button sends a sample in the branded layout. Use it to see how the emails look in your mail apps.

The **type** filter lists only the types that are in the log. Thus, a type shows after its first send. The filter can also show these types:

- **Weekly post-show summary**: the optional weekly AI summary e-mail. The app sends it on its schedule with the summary PDF attached. Select this type to make sure that the e-mail of the week went out. Refer to [Weekly Post-Show Summary (AI)](#weekly-post-show-summary-ai).
- **Inbox (messages / mentions / reminders)**: the e-mail about unread messages, mentions and reminders that are due.

The log shows maintenance e-mails as **Maintenance notice** and **Maintenance complete**. Inbox e-mails quote private messages. Thus, the same as sign-in codes, the app **does not keep** their content, and you cannot see a preview or resend them. The log row continues to show the recipient and if the app delivered the e-mail.

### AI Extraction (Ollama)

Settings → **Features → AI** (admins only). 321Theater uses a local [Ollama](https://ollama.com) model for two functions:

- **AI Extract** on the show page. It reads an uploaded rider or tech spec and shows possible values for the Advance Sheet.
- the [weekly post-show summary](#weekly-post-show-summary-ai).

To set it up:

1. Select **Enable AI**.
2. Set the **Local model**.
3. Click **Test this server**.
4. If you have an AI node, fill in the **AI node** panel (refer to the text below).

The AI gives values only for Advance Sheet fields that have an **AI Hint** (Settings → Form Fields). **System Prompt** holds your instructions. The app sends them before each extraction (blank = the default, **Reset to Default**). The app always adds the field list and the text of the file after the prompt.

**Where the AI operates.** Ollama has no password. Thus, a server does not connect to an Ollama on a different machine. Since 3.61.1, each app server can use two locations, and it selects one for each call:

- **The AI node** (3.61.0), if there is one: a different GPU computer that operates `ai_node/`. It has no database access, and all servers share it. A server tries the node **first** if its last check found that the node answers with the node model.
- **The Ollama of the server**. Without a node, this is the default. With a node, this is the **fallback**.
  - The **Local Ollama URL** must be on the same machine (`http://127.0.0.1:11434`, `localhost` or `[::1]`).
  - The `.env` of a server can set `OLLAMA_URL` (also localhost only) to override the URL for that server.
  - It is not necessary to install Ollama on each server. Install it on one server (`sudo bash install.sh --with-ollama` on that server, then **Pull model**). Servers without Ollama (and with no node that they can connect to) let that server do their AI work.

Each AI request is a job in a queue. Only a server whose Ollama or AI node answers with the model gets the job. A call **fails over** from the node to the Ollama of the server only when no model got the call. This occurs in these conditions:

- the server cannot connect to the node
- a certificate mismatch
- the node refuses the secret / the clock (`node_unauthorized`)
- the node is busy
- the Ollama of the node is down
- the model is not permitted or not installed on the node.

If a timeout or an error occurs after the model started its answer, the call stops, as before (no call operates two times). The app records each failover as `AI_FAILOVER`. If the node goes down, servers that have an Ollama with the local model continue to do the jobs. Servers without Ollama wait for the node.

**Two models.**

- The **Local model** is the model that the Ollama of each server operates. The setting is kept as `ollama_model`. `OLLAMA_MODEL=` in the `.env` of a server overrides it for that server.
  - The default is `llama3.2` (small, fast).
  - `llama3.1:8b` or `qwen2.5:14b` write better summaries, but they must have more memory.
- The **Node model** is the model that servers use on the node (AI node panel, `ai_node_model`). `AI_NODE_MODEL=` in `.env` overrides it for each server. Blank = the local model. The model must be in the `NODE_MODELS` list of the node (if not, `node_model_not_allowed`).

After you edit `.env`, do a restart (`sudo systemctl restart 321theater`). If a name in `.env` is not correct, the app ignores it and records `CONFIG_INVALID key=OLLAMA_MODEL reason=bad_name` (or `key=AI_NODE_MODEL`).

When a server gets a job, it writes on the job the model that it thinks will do the job (the node model if the node is the first selection, if not the local model). The job (and a weekly PDF) records which model wrote it. If a job failed over and operated (fully or in part) on a different model, the job records the model(s) that answered. The app does not use that job again for a different run.

**AI node panel** (Settings → AI → *AI node (shared GPU box)*). Set up the node **one time**, here, for all servers on the database.

- The fields are **Use the AI node**, **Node URL**, **Node model**, **Certificate SHA-256** and **Secret**. Copy them from the output of `ai_node/install.sh` on the node.
- The secret is write-only. The app does not show it again. If you keep the field blank, the app keeps the saved secret.
- **Test node** does a test of the values as you typed them, from the server that answered the click. It does not save them. A blank secret is permitted only for the saved URL and fingerprint. Thus, the saved secret does not go to a different address.
- **Save AI node settings** saves them in the shared `app_settings` (`ai_node_enabled` / `ai_node_url` / `ai_node_cert_sha256` / `ai_node_model` / `ai_node_secret`). To set the node on, you must give the URL, the secret and the fingerprint.
- All servers get the change in about one minute. Each worker keeps the settings for 15 s, then the next one-minute check reads them.
- On each server, `.env` has priority. If the `.env` of a server sets `AI_NODE_URL` / `AI_NODE_SECRET` / `AI_NODE_CERT_SHA256`, the server uses those values. It must set all three. If not, that server uses **no** node and records `CONFIG_INVALID key=AI_NODE`.
- `AI_NODE_URL=off` keeps a server off the node, with all shared settings.
- The panel tells which rule applies to the server that you use.

Below it, **Node status from this server** is a checklist of the node condition, as the server that answered sees the node:

- **Reachable from this server** (with the Ollama version and URL of the node), or *Not reachable from this server (code)*. In the second condition, jobs use the Ollama of this server until the node answers again.
- **Model … is installed on the node**, or *is NOT on the node yet*. In the second condition, click **Pull on AI node** (the model must be in `NODE_MODELS`).
- **Loaded in memory and ready** (the number of MB on the GPU, and "unloads in N min unless used"), or *Not loaded in memory — the first job will wait while it loads*. In the second condition, click **Load now** to load it. *Loaded in memory: unknown* shows that the node operates an earlier `ai_node` (update it).

**Pull on AI node**, **Load now** and the **Pull model** button of each row put a model job in the queue. The progress shows below the panel, and you can see it from all servers.

- Pull downloads the model.
- Load sends an empty request for the model to the node. Thus, its Ollama loads the model into GPU memory. Load uses a node slot while it loads.
- A server does one model job at a time. If you click the same button again, the app shows the job that operates. The app refuses a different job ("Another model download or load is already running for that server") until the first job stops.
- If Ollama refuses a pull, the job stops with the cause from Ollama ("Ollama refused the download: …").

**Servers** lists all servers that operate:

- **Installed**, **Running**, **Version** and **Local model** are about the Ollama on **that** server.
- The **AI node** column shows the node as that server sees it. The values are *Down (code)*, *model missing*, *model ✓ Ready*, or *✓ Loaded* (the model is in GPU memory). — shows when that server uses no node.
- Each server checks its Ollama and the node one time each minute. It publishes the result with the cluster heartbeat. Settings → Server → **Cluster** shows the same result in its **AI** column.
- AI jobs operate only on a server whose local model **or** AI node is Ready.
- **Re-check now** checks again immediately, but only on the server (worker) that answered your click. The other servers update at their next one-minute check.
- If the Ollama of a server operates without the model, its row gets a **Pull model** button with progress. The pull operates on that server, also if you are on a different server.

If Ollama is not installed, the panel shows the command to do on that server:

```bash
cd /path/to/321Theater && sudo bash install.sh --with-ollama
```

This command:

- installs Ollama with its official installer
- adds a systemd drop-in (`/etc/systemd/system/ollama.service.d/50-321theater-localhost.conf`) that sets `OLLAMA_HOST=127.0.0.1:11434`
- enables and starts the service
- shows a warning if a different setting opens Ollama to the network.

You can safely do the command again. It does not edit a drop-in that you wrote. The app does not install software.

**Test this server** does a test of only the server that answered the request. If there is a load balancer or VIP, that can be a different server from the server that you configured. Thus, read the hostname at the start of the result.

- It shows the result for **the two** sides: *Local Ollama* (connected, version, if the local model is installed) and, if this server uses a node, *AI node* (connected, if the node model is there).
- It shows a warning if the node operates but this server has no local model for a fallback.
- It uses the `OLLAMA_URL` / `OLLAMA_MODEL` / `AI_NODE_*` values in the `.env` of that server, if they are set.
- It only reads the version, the model list and which models are loaded. It does not load the model or send a chat request.
- It passes if one of the two sides is ready.

To check all servers, use the Servers list. Only a completed job (AI Extract or a weekly summary, which you can see in **AI History**) shows that the model answers.

**AI Extract (show page).**

1. Upload a file or select a file attached to the show.
2. Wait for the job.
3. Examine the values that the AI found.
4. Apply the values that you want.

- The app can read PDF, DOCX, XLSX, RTF and TXT. It refuses legacy `.doc` files: save them as `.docx`.
- The limit is 25 MB.
- The app reads files in a limited child process (CPU, memory and time limits, no app secrets). Thus, if a file is damaged or hostile, the app shows "The system could not read that file". The server is not blocked.
- Only the first 8,000 characters of the text go to the model.
- Read-only accounts cannot use AI Extract, because they cannot save the values.
- The app does not keep the uploaded file.

#### AI Session Concurrency

**MAX CONCURRENT AI SESSIONS** (Settings → AI → *AI Session Concurrency*, kept as `ai_max_sessions`): the number of AI jobs that can operate at the same time. The range is 1–10, and the default is 2. We recommend 1–2. The limit applies to all servers and workers together. Each job that operates holds a slot row in the database. The job gets the slot in the same step as the job, and keeps it while it operates.

- **Weekly summaries** can hold a maximum of the limit minus one slot (1 if the limit is 1). The app does AI Extract jobs first. Thus, long weekly runs do not block AI Extract. At a limit of 1, a weekly run can hold the only slot, and the app refuses AI Extract until the run stops. A user that is not an admin can have only one weekly run at a time.
- **AI Extract**: if all slots are in use when you click it, the app refuses it immediately ("All N AI processing slots are busy").
- **Jobs in the queue wait** for a free slot. If a server can do them but the slots stay busy, they stop with the error `ai_busy` after 15 minutes (extract) or 120 minutes (weekly).
- **With an AI node:**
  - The node has a different limit, `NODE_MAX_CONCURRENT` (default 2).
  - If a call cannot get a node slot in time, it stops with the error `node_busy`. No model got the call, thus the server tries its Ollama if it has the model.
  - If a number of app servers share one node, keep `ai_max_sessions` at or below the `NODE_MAX_CONCURRENT` of the node. If not, calls wait in a queue on the node and time out.
  - **Load now** uses a node slot while it loads.
  - If the `.env` of a test server points to the same node, the test server also uses those node slots.

#### When AI can't run

What persons see, and where to look:

- **No server can do AI work** (no server is Ready in Servers): the app refuses AI Extract and **Generate** immediately.
  - Generate shows "At this time, no server can connect to the AI service."
  - AI Extract shows admins "At this time, no server can connect to the AI model (this server: <host>). Refer to Settings → AI." It shows all other users "The AI service is not available at this time. Tell an administrator to examine Settings → AI."
  - If a job is in the queue and no server can do it, it stops after 3 minutes (extract) or 30 minutes (weekly). The error is "No server with the AI model took this job. Check Settings → AI."
- **AI busy:** "The AI did other work for too long. Try again after some minutes." (15 / 120 minutes, refer to the text above).
- **A server stopped during a job:** after 6 minutes with no signal, the job goes back to the queue ("Restarting (a server stopped)"). Then it operates on the model of a different server. After two tries, it shows **Interrupted** ("The server working on this stopped. Try again.").
- **AI node down:** calls go to the Ollama of the server (refer to *Where the AI operates*). Only servers with no Ollama and no node do not do jobs.
- **Model errors** show a cause in plain words, for example:
  - "The AI model is not installed on that server" (use **Pull model**)
  - "The AI model is not installed on the AI node" (**Pull on AI node**)
  - "took too long to start its answer (busy, or it continues to load)"
  - "The AI answer stopped before it was complete"
  - through a node: certificate mismatch, refused (incorrect secret, or the clocks are more than one minute apart), model not permitted, the Ollama of the node is down, node busy.
- **Weekly runs** do not stop with an error only because some shows had a problem. A show gets a plain fallback line if its AI call was not successful. It also gets one if the run used all of its 30-minute budget before that show. The app marks the summary **partial**.

#### AI History

The **AI History** panel on Settings → AI lists the last 100 AI jobs (filter **All** / **AI Extract** / **Weekly summary**, **↻ Refresh**). Each row shows the start time, the show or period, and the user who started the job. It also shows the result, the duration and the server that did the job.

**View** opens the full conversation step by step, with the model that the app used. It shows:

- what 321Theater sent to the model (this includes the text of the file and the scrubbed notes and comments)
- what the model answered
- the time and each timeout or error for each call
- the PDF of a weekly summary, or the fields that AI Extract filled in.

Use this panel to find the cause of an incorrect extraction or summary.

- The app keeps conversations 30 days. Only admins can see them.
- Conversations do not go to the syslog or the Audit Log. When a person deletes their show, the app removes them.
- Production servers list production jobs. A test server lists only its jobs (it does not list the jobs of production).
- Jobs from before 3.58.0 have no conversation.

#### Privacy

Prompts, file text, notes, comments and model answers do not go to the syslog, the Audit Log, a URL or an e-mail subject (only ids, counts and error codes go there). The app clears the input of a job when the job stops, and the results of AI Extract in one hour. The app keeps weekly summaries (the last 100 runs), thus you can open their PDF again. Conversations stay 30 days in AI History. Before a weekly summary sends text to the model, it removes e-mail addresses, phone numbers, @mentions, known names and money amounts.

#### AI on a test server

A `TEST_MODE=1` server that shares the production database keeps its AI work isolated:

- It does only its jobs and counts only its slots. Production does not do its jobs, and it does not do the jobs of production.
- Its Servers list shows only itself. Thus, it must have an Ollama **on the same machine** or an AI node. If it has neither, it refuses AI Extract and Generate ("No server can reach…").
- It **ignores the shared AI node settings** (since 3.61.1). Thus, it does not send its work to the node of production by accident. It uses a node only when the `.env` **of the test server** sets one of these:
  - **`AI_NODE_URL=shared`** (3.61.2): use the node from Settings → AI, with no secret copied into `.env`. The IP of the test server must be in the `NODE_ALLOW_IPS` of the node.
  - three different `AI_NODE_*` values in its `.env`.
- Until then, **Test node** can pass (it does a test of the typed values), but jobs operate on the local Ollama. On a test server, the node panel and the test message tell you this.
- It does not send the weekly e-mail. Only the cluster leader does that job, and a test server is not the leader at any time.
- The settings on Settings → AI (**Enable AI**, URL, Local model, the AI node panel, max sessions, System Prompt, weekly e-mail) are shared `app_settings`. **If you save them on the test server, you also change production.**
- Only `.env` keys stay different on each server: `OLLAMA_MODEL` (for example, a small model on the test computer), `OLLAMA_URL` and the `AI_NODE_*` lines.

### Weekly Post-Show Summary (AI)

Reports → **Weekly Summary**: each user who can open Reports can use it, while AI is on. While AI is off, the tab is hidden and its addresses send 404.

1. Select the **Week ending** date (default: yesterday, a maximum of today). The summary is for the 7 days that end on that date.
2. Click **Generate**.

A server with AI makes a summary of the post-show notes and comments of each show, then of the week. It shows the progress. **Cancel** stops a run that operates.

**Open PDF** gives a Letter page with counts, a headline, highlights, problems by severity, patterns & trends, recommendations, follow-ups, the labor settlement and a table of all shows.

- The app makes the page smaller to fit one sheet. But a long show table continues on page 2. The app does not remove data.
- The header gives the model that wrote it. If the run is partial, the footer shows "Some sections generated without AI".
- The Reports filters do not apply to this tab, and you cannot save it as a report. The Reports **PDF** button tells you to use **Open PDF**.

**Which shows.** A show is in the summary if a performance, the show date or the load-in → load-out range is in the range. Its status has no effect. The summary does not include test shows and canceled shows. It includes only shows that you can open. There is no limit on the number of shows (3.79.3).

**What the model sees.** For each show: the name, venue, dates and number of performances that week, and its post-show notes and comments. The app removes e-mail addresses, phone numbers, @mentions, the names of persons and money amounts from the notes and comments. The model does not get dollar figures, headcounts or the names of persons. The app adds the facts on the PDF after that, from the database:

- **Labor dollars and hours** (from the settlement engine) show only for persons who can see labor reports. If such a person starts a run, the run includes labor automatically. Users without that permission cannot see that run. Runs that other persons start do not include labor.
- The totals for **in-house gear** and **external rentals** print only for a viewer who can see asset reports (admins, content admins, Asset Managers). The app checks this permission and the labor permission differently.
  - The **Billed** column and **billed total** print when there is money to show: gear for those viewers, and labor on a labor run.
  - The figures are the same as in Reports (gear lines that are not hidden, at their locked price × quantity, and external rentals without piano tuning lines).
  - They are the full total of each show, not only the total of that week.
  - Summaries made before 3.58.0 have no rental figures until you click **Regenerate**.

**Use again.** The app keeps the summaries. Thus, **Open PDF** does not start the model again. If you click Generate again for the same range, the app gives the completed summary (if the inputs and the model of the server did not change) or the run that operates at this time. **Regenerate** always writes a new summary.

**Limits.**

- A maximum of 3 weekly runs can operate at the same time ("Summaries are in progress at this time. Try again in a short time.").
- A user that is not an admin can have only one run that they started in progress.
- A run has a maximum of 3 minutes for each show with notes, plus 5 minutes for the weekly call. There is no total limit (a minimum of 30 minutes).
- A show gets a plain fallback line if the run cannot get to it in time, or if its AI call was not successful. The run continues to completion and the app marks it partial. The run does not stop with an error.

Refer to [When AI can't run](#when-ai-cant-run) for the busy / no-server messages.

**Run list.** Below the form: the 20 most recent runs that you have permission to see. If a run includes a show that you cannot open, you cannot see the run. You also cannot see a labor run without the labor permission. The app keeps only the newest 100 completed weekly runs. If a person deletes a show or merges it into a different show, each summary that included the show becomes an error ("run it again").

**Weekly e-mail** (Settings → AI → *Weekly Post-Show Summary Email*, off by default). The settings are **Send the weekly summary**, **Day** (default Monday), **Hour (server time)** (default 07:00) and **Recipients**.

- Recipients can be full member groups (Admins / Staff / Users / Doc Viewers) and/or individual persons.
- The app reads the groups at the time of the send. Thus, it includes new members.
- A recipient can be any active account (not locked, approved, e-mail confirmed). The app checks this at each send.
- Each address gets one copy. Only accounts with an e-mail address get it (3.98.0).

More rules:

- The e-mail is for the 7 days that end the day before the send day. It includes **all** shows of that week, and the show access of each recipient has no effect. It does not include labor or rental dollars.
- The body has the AI text (headline, summary, problems with severity, patterns, recommendations, follow-ups), the note "AI-assisted draft. Verify against each show's Post-Show tab.", an **Open Reports** button, and the attached PDF.
- Only the cluster leader sends it (thus a test server does not send it), and only while AI is enabled. It checks each 15 minutes. It sends only in the 24 hours after the slot. If the app misses a slot for longer, it does not send that week.
- The app does each week one time and does not try again.
  - If there are no shows, the app does not send.
  - If the app cannot make the summary, or the send is not successful, the app records the week as failed. Send failures also show in Email Send Errors.
  - The results of the last 5 weeks are below the form.

### Site-Wide Messages

Settings → Communication → Site Messages. Make banners for users that are logged in.

| Field | Description |
|-------|-------------|
| Type | `MOTD` (message of the day), `Maintenance` (a notice about a scheduled downtime), `Alert` (urgent) |
| Dismissible by | `user` (all users can dismiss it) or `admin` (only admins can dismiss it, it stays for regular users) |
| Title / Body | The banner text. The body can contain HTML |
| Show from / Expires at | Local wall-clock times. The banner shows and hides automatically |
| Active | Clear it to stop the banner without a delete |
| Show to | Audience groups: **Admins**, **Staff**, **Users**, **Doc Viewers** (or All users). A user sees a banner only if you selected their group. Doc Viewers are a different group, but their role is usually `user`. |
| Also show on the sign-in page | The message also shows on the login screen, before a person signs in. After sign-in, it is a usual banner. This is only for messages to **All users**, because there is no group to find before sign-in. |

Each page load gets the messages through `/api/messages`. They show as flash banners that you can dismiss, at the top of the content area. The list shows for each message:

- the type and title (and the audience if it is not all users)
- the status (Active / Scheduled / Expired / Inactive)
- the expiry and the date that the message was made.

**👁 n · ✓ n** opens the read receipts: which users saw the message and which users dismissed it. **✎** edits it. **✕ All** stops the message for **all** users at the same time. **×** deletes it.

#### Maintenance Notices

The same page, top panel. **+ New Maintenance Notice** → title, maintenance window, details, audience groups (+ optional addresses of persons who are not in the organization). Then select the delivery:

- **Post as a banner** for the selected groups. The banner stays until a person marks the work as complete. If you select All users, the banner can **also show on the sign-in page**. Thus, persons see it when they try to log in during the window.
- **Email this notice**: the app sends it as BCC to each person in the groups who has an email address. It does not send to locked / pending / unconfirmed accounts. It removes duplicate addresses and sends in batches of 50.
- **Send as high priority**: marks the email as Important (`X-Priority: 1`, `Importance: High`).

When you edit a notice, you can send it again as an update. After the work, click **✓ Work Complete**. This removes the banner and emails a work-completed notice (your message plus the initial notice). It can also post a "maintenance complete" banner for 24 hours. **↻ Resend** sends it again. The list shows the number of sends, ⚠ for failures (details in Settings → Email → Email Send Errors) and **!** for high priority.

### In-App Updates

Settings → Server → **Updates** (admin). Pull the latest release from git and restart the service automatically.

1. Click **Auto-Detect** to find the name of the systemd service (or type it).
2. Click **Check for Updates** to see the commits that wait and the changed files.
3. Click **Apply Update**. The update operates in the background on the server that you are connected to:
   - It does `git fetch origin`, then lists the files that are different from `origin/HEAD`. If there are none, it shows "The app is up to date".
   - It makes sure that the app has permission to restart the service. If not, it stops before it changes a file.
   - It copies each of those files to `backups/pre_update_<timestamp>/` (the rollback point).
   - It does `git pull --ff-only`. If a branch cannot fast-forward, the update stops with an error.
   - It does `python init_db.py --migrate` and shows its output. If the migration is not successful, the update stops and goes back.
   - It restarts the systemd service. If the app did not find a service, it tells you to restart the app.
   - If a step before the restart is not successful, the app moves the files and git back to the commit from before the update (syslog `APP_UPDATE`). It does not change a file that a person edited on the server.

The browser shows the update progress log live. If the service restarts, the page finds automatically when Flask operates again. The updater updates only **this** server. Do it again (or `git pull` + restart) on each other app server. The gateway and the AI node have different update commands (refer to [Deployment Targets](#deployment-targets)).

**After an update, do these two tasks. The updater cannot do them:**

- **New `.env` settings.** If a release adds settings for each server, do `python3 app_config.py --add-missing` in the app directory (as the service user or with sudo). `--dry-run` first shows what it will add.
  - The command makes a backup of `.env` to `.env.bak-<timestamp>`.
  - It adds each setting that `.env.example` documents and that your `.env` does not have, **all as comments**. It does not change the lines that are in the file.
  - Remove the comment mark from the settings that you want and fill them in. Then restart the service.
- **New system packages.** Some releases must have a new or newer system program or Python package. For such a release, after the restart, admins see a **red dependencies banner** on each page. The log shows `STARTUP_DEPS_MISSING`, and Settings → Server → **About** gives the details. Do `sudo bash install.sh` on that server, then restart. The app does not install software.

### Audit Log & Undo

Settings → **Audit Log** (`/admin/audit`, admin) lists each recorded change, newest first. It includes changes by persons and by scheduled jobs (shown as **System**). Each entry shows:

- the time, user and action
- the record that the action changed (for example *Labor request #123*). Click it to see all entries about that record.
- the show / detail and the client IP.

Since 3.94.0, an edit records **only the fields that it changed, old → new**. If a save changed nothing, the app also records it, with a gray **No changes** tag. Thus, you can always examine the claim "I saved it". The app keeps entries for all time. A deleted show keeps its history (each entry keeps the name of the show).

Filters:

- **Search** (detail, user or show name, the last 90 days if you do not set a From date)
- **user** (includes *System*)
- **show** (deleted shows at the bottom)
- **action** (for example `FORM_SAVE`)
- **record type + #**
- **Saves** (all / changes only / no-change saves only)
- a **from / to date**.

The **▾** button on an entry opens a Field / Before / After table. Schedule rows show as *Row #45: Start 08:00 → 09:00*. **Raw JSON** shows the kept data. Admins also have an **Audit log** button on each show page. The labor grids (Labor Requests tab, Post-Show grid, Labor Scheduler) show the **#number** of each line. For admins, the number is a link to the history of that line. **Who's Online** (top right) shows who is signed in at this time.

An **Undo** button (curved arrow) shows only on entries that the app can safely reverse. This is an explicit list that persons examined (`_UNDO_ACTIONS` in app.py). The app does not guess from the name of the action. **Undo first opens a preview** that tells in plain words what it will do:

- the fields that it will put back. It shows each field that a person changed again after the entry. Undo replaces that change.
- or the row that it will delete / make again.

Nothing occurs until you confirm. If the data changed while the window was open, the app tells you to look again.

- **Added** entries (contacts, form fields/sections, schedule templates, labor presets, arts groups and their contacts, position categories, job positions, labor requests, pay levels, crew members, warehouse locations, asset categories and types, external rentals, site messages, overhead projects/groups/requests/templates): Undo deletes the row. **But the app refuses Undo while a different record refers to the row** (for example, a job position on labor requests).
- **Edited** entries (contacts, form fields/sections, arts groups and contacts, position categories, job positions, pay levels, crew members, warehouse locations, asset categories, and since 3.94.0 labor requests, scheduling changes, settlement lines and Overhead lines): Undo puts back the fields that the edit changed.
- **Deleted** entries (the same types as Edited): Undo makes the row again with its initial id.
  - The app does not put back rows that the database removed with it (for example, the fields of a deleted section).
  - If a person pulled a settlement line again, the app does not make it a second time.
  - The app links a labor request that it makes again back to its settlement lines.
- Read-only admins cannot use Undo on show data (labor, settlement, gear, Overhead). This is the same rule as on those screens.

You can undo each entry one time. The app records the undo (`ACTION_UNDONE`). Kept files (photos, PDFs) are not part of an audit snapshot or an undo. The app records passwords / keys only as "(changed)". Syslog: `AUDIT_UNDO`, `AUDIT_UNDO_REFUSED`, `AUDIT_UNDO_FAILED`.

### Syslog Settings

Settings → Server → Server & Logs. Send the event lines of the app to a remote syslog server through UDP:

1. Select **Enable Syslog**.
2. Set the **host**, **UDP port**, **facility** (LOG_LOCAL0–7, LOG_USER, LOG_DAEMON) and **Message Format**.
3. Click **Save Syslog Settings**.

**Send the audit log too** (on by default, 3.94.0) adds one `AUDIT` line for each Audit Log entry after the app saves it: `AUDIT id=… action=… entity=labor_request:123 show=… user=… uid=… ip=… change=create|edit|delete|event|none fields=in_time,out_time`. The line has only the *names* of the changed fields. It does not have their values or record text (those stay in the Audit Log). If the app rolls back a save, it sends nothing. The panel also lists the events that the app records.

The **Server Settings** panel on the same page holds the **App Port** that the database keeps (**Save Port**). Restart the service to apply it (`sudo systemctl restart 321theater`). `start.sh` reads `app_port` from the database at each start. If the setting is not there or the app cannot connect to the database, it uses 5400. Thus, it is not necessary to do `install.sh` again or edit the systemd unit. All servers on the same database share the value. Each server uses it after its next restart.

Each line has a standard syslog header with the app name **321Theater** and the hostname of the server that sends it. Thus, the syslog server files it with that app. **Message Format** selects the header: **BSD (RFC 3164)** by default, or **IETF (RFC 5424)** if your syslog server operates better with it. Change to IETF if the app name is blank. Saved changes get to all workers on all servers in one minute. A restart is not necessary.

Events (plus `AUDIT` lines when that switch is on): LOGIN/LOGOUT · SHOW_CREATE/ARCHIVE/DELETE/RESTORE · FORM_SAVE · PDF_EXPORT · USER_CREATE/DELETE/PASSWORD_CHANGE · GROUP_ASSIGN/REMOVE · BACKUP_CREATED · SETTINGS_CHANGE · REGISTER_PENDING · EMAIL_CONFIRMED · USER_APPROVED · USER_DENIED · PASSWORD_RESET_REQUEST · PASSWORD_RESET_COMPLETE · APP_UPDATE_START · MESSAGE_CREATE · MESSAGE_EDIT · MESSAGE_DELETE · ASSET_TYPE_RETIRE · ASSET_ITEM_RETIRE · ASSET_LOG_ADD · ASSET_LOG_DELETE · ADMIN_VIEW_AS · ADMIN_VIEW_AS_RESET · AUDIT_UNDO · AUDIT_UNDO_REFUSED · AUDIT_UNDO_FAILED · BACKUP_FAILED · DB_POOL_RECONNECT (warning) · FILE_READ_FALLBACK · FILE_MIGRATE_* · SESSION_EXPIRED · SESSION_HARVEST · SESSION_EXTEND · MODULE_TOGGLE

### Database Backups

Settings → Server → Backups (admin). The app makes automatic `pg_dump` backups (compressed `.sql.gz`) in `backups/` on each app server: one each hour (it keeps 24) and one each day at midnight (it keeps 30). The panel lists the 10 newest hourly and daily backups on the server that you are connected to. Click **Run Backup Now** for an immediate backup, or **↓ Download** to save one. Settings → DB Snapshots can examine and compare all of them, and restore rows or full shows from them.

**Full restore** (this replaces all data, thus stop the app first):
```bash
sudo systemctl stop 321theater
gunzip -c backups/daily/advance_YYYYMMDD_0000.sql.gz | psql -h <host> -U <user> -d 321theater
sudo systemctl start 321theater
```
(Restore into an empty database, or first drop the `theater321` and `shared` schemas. `python3 init_db.py --reset` does that after a confirmation prompt.)

### File Manager

Settings → Server → Files (admin only). This page lists all files attached to
all shows. For each file, it shows the show, type, name, size, the storage
location (S3 / database), the user who uploaded it and when. The total size is
at the top. When you delete a file, the app does not remove it for all time
immediately:

- **×** archives a live file. The file goes out of view on the show page but
  stays here, with the tag **ARCHIVED**. The app compresses database copies
  and keeps the S3 copy. Each editor can also archive a file from the show.
- **↩** restores an archived file to its show.
- **✕** deletes an archived file for all time (its bytes in the database and
  in S3). You can purge only archived files. Thus, you cannot remove a live
  file for all time by accident. Archived files are first in the sequence,
  because they are the first files to remove when you must get more space.

### Who's Online (God Mode)

Settings → Activity → **Who's Online** (admin only. The **Who's Online** button at the top of the Audit Log also opens it). Until 3.57.0, its name was *God Mode*. The pane is `/settings#godmode`, and if you type "god mode" in **Find a setting…**, you find it.

- **Active Sessions**: users on a show page in the last 5 minutes (user, show, tab, last seen). **Refresh** loads the list again.
- **User Last Login**: for each user, the role, the last login, and the last connection (internal network or the gateway, with the IP and time).

### Feature Modules

Settings → Features → **Modules** (admin only. It was a top-level Settings tab from 3.30.0. Since 3.57.0, it is an item in the grouped Settings menu. The pane is `/settings#modules`).

This panel sets the optional, self-contained feature modules of the app on
and off. When you select or clear the checkbox of a module, the app saves it
immediately. **A restart is not necessary.** The change gets to all server
instances, because the flag is in `app_settings` in the shared database.

What a toggle does:

- **Off**: the UI of the module goes out of view in all locations (for example,
  the export card on the show page). Its pages and endpoints send "not found".
  **The app keeps the saved data.** It deletes nothing.
- **On**: all of it comes back, with the data that you saved before.

The app records each toggle in the audit log and sends a `MODULE_TOGGLE` syslog event.

Modules at this time:

| Module | Default | What it controls |
|--------|---------|---------------|
| Security Sign-In Sheets | On | The personnel list of each show + the sign-in sheet PDF ([user guide](#security-sign-in-sheet)) |
| Piano Tuning | On | Tuning requests, the list of the manager, schedule rows and tuning charges ([user guide](#piano-tuning)) |
| Messages | On | Private conversations from the inbox button. You can tag a show and post the conversation to the comments of that show (optional). It also has notes to self and reminders ([user guide](#inbox-messages-reminders--mentions)). Off = the inbox shows only notifications. The app keeps the conversations |
| Spot Sound Levels | Off | Gets the dB levels of each performance and the PDF report of Spot into the show ([Spot Sound Levels](#spot-sound-levels)), and the Reports → Sound Levels tab |
| Projects | Off | Private project workspaces ([Projects](#projects)). Set it on here. Select **who** can use it, person by person, below **Open settings →**. When it is on, other users see nothing of it |

Modules that have a page have an **Open settings →** button on their row:

- Piano Tuning (the Piano Tuning list)
- Security Sign-In Sheets (the daily rundown, `/settings/security`)
- Spot Sound Levels (`/settings/spot`)
- Projects (the access page, `/settings/projects`). The Settings menu has no
  Projects item. Thus, this button is the only path to the page.

Messages has no settings page. **Prism Sync** is
below them as an *integration*. It has no checkbox here (you set it on and off
on its page), but it has the same **Open settings →** link to `/prism`.
The Piano Tuning list and the Projects access page have the link
**← Modules** back to this panel. The Spot and Prism pages open in the
Settings menu, with **Modules** highlighted.

This panel is the first step of a gradual change. The app moves its functions
into sandboxed modules. Each module is in a different Python file, has one
`register()` call in `app.py`, and owns only its tables. New modules will
show here as this work continues.

### Show Readiness (beta)

Settings → Features → **Readiness (beta)** (`/settings/readiness`, admin only). This is a first version of a "how ready is this show?" score. At this time, only admins see it, and only on this page. There is nothing on the show page, the Shows board or the sidebar at this time. The page **only reads** data. It does not change a show, does not check gear approval again and does not archive shows.

**Upcoming Shows** lists active shows. For each show, it shows:

- a score from 0 to 100% and a band: *Getting started* (less than 34), *In progress*, *Almost there* (from 67), *Ready for showtime* (from 90)
- the number of days until the show
- a small score for each part, and the number of problems.

Filters: **Starting within** (14 / 30 / 60 / 120 days or *Any time*), **Search** (show or venue) and **Include test shows**. The list does not show canceled shows.

Click a show to see its card. The card shows:

- the score of each part and why
- the problems, with the points that each problem removes
- a pace chip: *On track* / *Behind* / *At risk*, compared with the usual condition of a show at that number of days before it. When the show starts, the chip shows *In progress*.

The pace chip is for display only. It does not change the %.

The score comes from five weighted parts, minus penalties:

| Part | Default weight | What counts |
|---|---|---|
| Advance | 35 | The part of the Advance Sheet fields with answers (full credit at the target %), minus a cut for each blank must-answer field (default: `production_manager`) |
| Schedule | 25 | Engagement days with schedule rows. Engagement days are load-in → load-out plus performance days, minus days flagged dark. A performance, load-in or load-out day always counts |
| Labor requests | 15 | Days with a labor request |
| Crew / scheduler | 15 | Requested shifts marked scheduled (half credit for a shift with a selected technician that is not marked scheduled) |
| Gear | 10 | Gear lines that are approved and did not change after approval |

- **Labor is N/A** only in these conditions:
  - the Advance Sheet answers *No* to all labor questions (load-in, show call, load-out)
  - the show is further in the future than the labor window (default: the days of the first no-labor alert, 14, until you set it).
- **Gear is N/A** only when the show has no gear lines. You cannot set a part to N/A for one show.
- **Penalties** (points off for each problem, a maximum total of 20 by default) apply for these problems:
  - no labor in the labor window
  - the Advance Sheet says labor *Yes* but there is no labor request
  - a day that is partly scheduled or not scheduled while all other days have a full schedule
  - a performance or load-in / load-out day flagged dark
  - a performance with no date
  - schedule rows out of the show dates
  - labor on a dark day or with no date
  - a shift on an archived technician
  - gear that changed after approval, or gear with no approval in 6 weeks.
- When the scheduler starts work, the show score cannot become lower than the score of the same show with no scheduler work.
- If a part has weight 0, its penalties are also 0. The problem continues to show, with a value of 0.

**Scoring settings** (open the section at the bottom):

- **Weights**
- **Advance**: the % filled that counts as full, the keys of the must-answer fields, the cut for each blank must-answer field
- **Schedule & labor**:
  - the rows for a full day
  - the keys of the labor question fields, in sequence
  - the labor credit when some days have labor
  - the number of days before the show when labor must be there
  - the default list window
- **Penalties**.

**Preview** calculates the list again with the values that you did not save. It saves nothing. A banner tells you that you see a preview. **Back to saved settings** stops the preview. **Save** keeps the values. Use **Discard changes** or **Reset to defaults** as necessary. The app keeps only values that are different from the default (`readiness_*` app settings). If a save or reset changed a value, the app records it in the audit log (`SETTINGS_CHANGE`) and in syslog (`READINESS_CONFIG`).

### About 321Theater & Server Dependencies

Settings → Server → **About** (admin only. Admins can also click the version number in the sidebar footer). It shows what **this** server operates and if it has all that 321Theater must have:

- **Status**: the items where you must do an action, at the top.
- **Release & Service**: the version, git commit and branch, the systemd unit, the memory of the workers and the Python of the venv.
- **Server**: host, OS, kernel, CPU, memory and disk. **Database**: PostgreSQL version, size and connections.
- **Automatic Updates**: if `unattended-upgrades` is installed and on, the apt timers, its last run and the age of the package lists.
- **System Programs**: the programs that the app uses (LibreOffice, `pg_dump`, Python 3, Pango, `prlimit`, git, Node.js, Ollama). There is a warning if `pg_dump` is older than the database server. For each program, the page shows its Debian package version, what does not operate without it, and each update that waits, security updates too.
- **Python Packages (venv)**: each `requirements.txt` package: OK, **Too old** or **Missing**.

The page is read-only and does not use root. It gets data from dpkg, `apt list --upgradable`, apt-config, systemd and `/proc`. Each worker keeps the results for 10 minutes. **Check again** does the checks again. The package details operate on Debian / Ubuntu servers only. On other servers, those sections are empty.

**The app does not install or update software.** Debian's `unattended-upgrades` updates the OS packages. For all other items that a release must have, do the installer again on that server:

```bash
cd <app dir> && sudo bash install.sh
```

If `unattended-upgrades` is not installed, `install.sh` installs it. It sets it on with the file `/etc/apt/apt.conf.d/20auto-upgrades`, but only if the server did not have such a file before. If there is a file, the script keeps it as it is.

**Red banner:** when the service starts, it checks the necessary Python packages and programs. If a package or program is not installed, or a package is too old, all pages show **admins** a red banner: *This server is missing something 321Theater needs*. The banner gives the items that are not installed and a link to this page. Thus, if a release must have `install.sh`, you see it after a plain `git pull` and restart. The server also records `STARTUP_DEPS` (and `STARTUP_DEPS_MISSING` if an item is not there) in syslog one time at each start. It calculates the banner at that time. Thus, restart the service after you do `install.sh` to remove the banner.

### Prism FM Integration

Settings → Modules → Prism Sync → **Open settings →** (`/prism`, admin only). This page gets the building schedule from **Prism**
(the primary scheduling system of the venue) into a staging area. From the
staging area, you can import selected events as usual 321T shows. The module is
**sandboxed**: a sync writes only to its staging tables. Nothing in
321Theater changes until an admin does an explicit import.

**One-time server setup** (Node.js + the official Prism SDK tarball + an API
token): refer to [`prism_bridge/README.md`](prism_bridge/README.md). That file
also gives the troubleshooting workaround for the `genres` query error of SDK
1.1.2. The Environment panel on the page checks each prerequisite live.

**Settings panel** (on the page): *Enable Prism module*, *Auto-sync daily* +
**Sync hour**, *Auto-import new events*, the **API token**, **Lookahead
(days)**, **Bridge timeout (s)**, the event statuses to pull, and an advanced
override of the bridge directory (blank = the `prism_bridge/` of the app).
Click **Save Settings**. The events list has a state filter (All / New /
Imported / Ignored), **Hide past** and **Show hidden venues**.

**Syncing.** Click *Sync Now*, or use the daily auto-sync. The cluster leader
does the auto-sync at an hour that you set. A sync gets all events from today
to the end of the lookahead (default 365 days), filtered by event status
(Hold / Confirmed / In Settlement / Settled). The app removes duplicate events
by their Prism event ID. A new sync updates the staged rows. It does not make
duplicates. Each sync also updates the venue/stage catalog. It writes a debug
log (request, timing, SDK output, the decision for each event) that you can
see in Sync History.

**Event lifecycle.** Each staged event has one of these states:

- NEW: it waits for an examination.
- IMPORTED: the app made a 321T show from it. The event has a link to the show.
  If Prism edits the event after that, the app flags it CHANGED IN PRISM.
- IGNORED: dismissed. The app keeps it, thus it does not come back as NEW.

*Import selected → 321T* makes one show for each event. The app finds the venue
in the Settings venue list, and makes one performance for each Prism date. It
does not import events that it imported before, or events whose name and date
are the same as a show in the app. *Ignore* dismisses an event. *Restore to New*
sets it back to NEW. These actions change only the staging condition. They do not
change shows.

**Prism status tag.** Imported shows show their Prism event status
(`HOLD` / `CONFIRMED` / `IN SETTLEMENT` / `SETTLED`) as a colored tag. The tag
is on their show cards on the Shows board and in their lane header on the Home
day timeline (`shows.prism_status`). The sync keeps it up to date. When a
person confirms a hold in Prism, the next sync updates the tag automatically.
This is the only field that the sync writes to a 321T show.

**Auto-import (optional).** You can enable *Auto-import new events* in the
Settings panel of the page (`prism_auto_import_enabled`, off by default). Then
each sync also imports each NEW event with a future date as a 321T show. This
is the same as if you select all and click Import. The app records `auto-import`
as the user.

- Events at hidden venues do not import (they come in as IGNORED).
- If the duplicate check (name + date) stops an event, the app sets it to
  IGNORED automatically. Thus, the app does not try that event again and again. *Restore to
  New* lets the app try that event again.
- A sync imports a maximum of 200 shows. The next run imports the other
  events.

**Venues & Stages panel.** This panel shows all that Prism sends: stages with
capacities, pseudo-venues with no stages (Prism lists items such as "Holidays"
as venues), inactive venues, and names that are only on events. It shows the
number of staged events for each entry. If you clear *Visible* on an entry:

- the app hides its events from the list
- it moves its NEW events to IGNORED
- it stages its future events as IGNORED.

Thus, you can remove unwanted venues with one click. You can fully reverse
this: select *Show hidden venues*, select the entry, then click *Restore to
New*. The settings keep the list of hidden venues, and the audit log records
changes to it.

**Troubleshooting.**

- *Test Connection* does a test of the full pipeline with a live venues fetch.
- *Raw API Fetch* shows the accurate request and raw response for the next 7 days.
- The `{ }` button on a staged row shows its raw Prism payload.
- The *How this page works* panel on the page (you can expand it) gives all
  of this information for operators.

### Spot Sound Levels

Settings → Modules → Spot Sound Levels → **Open settings →**
(`/settings/spot`, admin only). This is an optional module (off by default).
It links the dB meters of Spot (sound-level monitors that the app reads through
the HTTP API of Spot) to venues. After each performance, it gets the sound
levels of that performance and the PDF report of Spot into the show. The
settings page operates while the module is off. Thus, you can set it up first.
The header shows **MODULE OFF** until you set the module on in Settings →
Modules.

- **Test Connection** checks the saved URL and API key. **⟳ Pull Due Now**
  immediately gets all performances that are due (only while the module is on).
- **How this works** (you can expand it) gives the rules below.
- **Connection & Automation**:
  - **Spot URL** (with or without `/api/v1`). Use `https://` out of the
    trusted network.
  - **API key**: write-only. If you keep it blank, the app keeps the saved key.
    There is a *Clear stored key* setting.
  - **Venue timezone**.
  - Switches for *Pull automatically after each show*, *File Spot's PDF under
    the show's Files*, *End time from the production schedule* and *Detect
    actual curtain up/down*.
  - **Grace after end**, **Default show length**, **Detection window (±)**,
    **Detection min step (dB)**, **Catch up (days back)** and **Max
    attempts**.
  - Click **Save Settings**.
- **Venue Sensors**: click **⟳ Load sensors from Spot**. Then select the
  sensors of each venue and click **Save** for that venue. The app compares
  venue names with the venue of the show. Letter case and spaces have no effect.
  **★** selects the sensor whose levels set the curtain times (blank = the
  first dB sensor of Spot).
- **Performances**: recent and upcoming performances, with their time window,
  linked sensors and status (for example *Not set up* when the venue has no
  sensors). Each row has **Pull now** / **Re-pull**. **⟳ Refresh** loads the
  list again. **Recent Pulls** lists the last pulls with their status, tries,
  the user who started them, and details.

**Window.** A performance starts at its date + time from the Advance Sheet. It
ends at the end time of the production schedule row that starts at the
performance time (for example 19:30–22:15 Show). If there is no such row, it
ends after the default show length. If curtain detection is on, Spot finds the
true curtain up/down in the detection window and reports on those times.

**When.** Each 5 minutes, the primary server of the cluster gets the data. Only
one server does this, and a test server does not do it at any time. It gets
each performance that ended more than the grace period ago (plus the detection
window, if detection is on). The app does not get a performance again unless
its times or sensors change. After a failure, the app tries again with more
time between tries, up to the limit of tries. The app does not get data for
test/demo shows.

**Where the data goes.** The numbers (Leq, Max, L10/L50/L90, Avg for each sensor)
show on the Post Show tab of the show and print on the Post-Show Notes PDF.
The app puts the PDF of Spot in the Files of the show. A re-pull archives the
earlier report.

### Projects

This is an optional module (3.49.0), **off by default**.

1. Set it on in Settings → **Modules** (Features group) → **Projects**, or with
   **Turn module on** at the top of its settings page.
2. Click **Open settings →** (`/settings/projects`).
3. Select the persons who can use it. Select yourself first.

Only the persons that you select there see the module (sidebar *Projects*,
*My Work*, the bell items, the Help pages). For all other persons, it is not
there. When you set the module off, the app hides it from all persons and
deletes nothing.

**The access page** (`/settings/projects`, admins only. It operates when the
module is off, and for an admin who has no access):

- **Who can use Projects**: select a person to give access. Clear the person
  to remove access.
  - The list shows only approved, unlocked accounts that are not document
    viewers.
  - Access does not show a project to the person. They can make
    projects. To add them to a different project, the owner of that project
    must add them.
  - When you clear a person, the app keeps their project memberships (select
    them again to restore the memberships). It removes all their project
    notifications.
  - When you lock an account (this is how persons leave the organization),
    its access also stops, but the app keeps its rows. Each project that it
    owned has no owner (refer to *Become the owner* below).
- **Server support**: shows if this server can do the two tasks that must have
  more software:
  - **Reading Outlook .msg emails** (the `extract-msg` Python package)
  - **Previewing Office documents** (LibreOffice).

  The app checks this on each server. `sudo bash install.sh` installs the two.
  If you only did `git pull` on a server after 3.49.0, that server does not
  have `extract-msg` (Settings → **About** and the admin dependency banner
  also show this). Without them, you can upload and download `.msg` and Office
  files, but they have no preview.
- **Projects with no members** (shows only if there are some): projects where
  a person deleted the account of each member. The list shows only their
  numbers. The only action that an admin can do with one is **Delete**, after
  you type `DELETE`. This removes the project and its files for all time (S3
  copies too).

The Audit Log records only the module switch (`SETTINGS_CHANGE`, the same as
for all modules). Grants, revokes and orphan deletes go only to syslog
(`PM_ACCESS_GRANT` / `PM_ACCESS_REVOKE` / `PM_ORPHAN_DELETE`, numeric ids).
Thus, other admins cannot see who uses Projects.

**On a test server.** The module switch (`module_projects_enabled` in
`app_settings`) and the access grants (`pm_access` rows) are in the database.
Thus, a `TEST_MODE=1` server that shares the production database also shares
them. If you set Projects on or off, or select or clear a person, on the test
server, you also change production. The projects are also the same data. Only
*Server support* is different on each server. A test server does not send the
due / overdue alerts or task e-mails of the module (only the cluster leader does
those jobs). Refer to [Test Server (TEST_MODE)](#test-server-test_mode).

**How to use it:**

- **Who sees a project:** only its members.
  - The person who makes the project is the **owner**. The owner controls the
    persons, roles, budget visibility, status / archive, delete, and file
    purges.
  - **Editors** change items.
  - **Viewers** read and comment (if the owner does not clear *Viewers can
    comment*). They can change the status of the tasks that they have.
  - Administrators get no special view.
  - A read-only account (read-only admins too) cannot edit, with all project
    roles. It cannot make a project. The Projects page shows **VIEW ONLY** and
    has no **New project** button.
  - If a person deletes or locks the account of an owner, or the access of the
    owner stops, the first member in line gets *Become the owner*. Editors are
    first, then the members who joined first. If the previous owner is a
    member, they become an editor.
- **Project settings** (the **Settings** tab, owner only): name, description,
  **Status** (Planning / Active / On hold / Done / Archived), dates, color,
  **People** (add a person *as Editor* or *as Viewer*, change a role,
  **Remove**), **Sharing** (who sees the budget, *Viewers can comment*) and
  **Delete project**.
  - **Archive:** set Status to **Archived**. The project becomes read-only for
    all persons, and its member list too (you cannot add, change roles, hand
    over or remove. A member can leave). Only the owner can open it again,
    with **Reopen** or with a different status. The Projects list hides
    archived projects. To see them, click **Show archived**.
  - **Hand over:** **Make owner** on the row of a member makes that member the
    owner. You become an editor. You cannot do this for a person who lost
    access or who has a read-only account.
  - **Leave:** each member except the owner (and not from a read-only account)
    can click **Leave project…** in the ⋯ menu in the project header. The
    tasks that they have stay with them. The owner must hand over the project
    first.
  - **Delete:** **Delete this project…** tells you to type `DELETE`. Then it
    removes the project and all its contents, files too (S3 copies too), for
    all persons. You cannot undo this. It does not change linked shows.
- **Tasks:** list or board. Each task has an assignee, start / due dates, a
  group, a priority, milestones (◆, one date) and *depends on*. The status is
  **To do / In progress / Blocked / Done**. **Delete…** puts a task in the
  trash. Editors restore it from Tasks → **Tools** → **Deleted tasks…**.
- **Dependencies do not move a date automatically.** A task depends
  finish-to-start: it can start the day after the end of the task that it waits
  for. A milestone can be on that same day.
  - If a task starts too early, the app flags it ⚠ and tells you through the
    bell.
  - To correct it, open the task and click **Move this task and the ones after
    it…** (or **Shift dependent tasks…** on the task that it waits for).
  - The **Review the shift** list shows each move and its new dates. Nothing
    changes until you click **Move N tasks**.
  - If the dates changed after you opened the list, the app refuses and tells
    you to examine the list again.
  - Linked shows do not move.
- **Timeline:** the tasks and linked shows on a Day / Week / Month chart.
  Arrows are dependencies (red = conflict). Editors with a mouse can drag a bar
  to move it, or drag an end to change its length. On phones, tap to open.
  - **Markers** are dates or date spans with a label that are not tasks
    ("Labor Day", "Building closed"). To add one, an editor clicks an empty
    date in the **Markers** row at the top, or double-clicks a date on the
    axis. **Add marker** on the Overview also adds one.
  - Each marker has a label, a date, an optional end date, a color and notes.
    It shows as a dashed line (one day) or a tinted band (a span).
  - Markers also show in the *Timeline markers* card of the Overview, the
    project search and the Summary PDF.
  - Markers are not part of dependencies, conflicts, shifts, alerts, task
    counts or My Work.
  - A project can have a maximum of 500 markers. When you delete a marker, you
    cannot get it back.
- **Shows:** **Link shows** (Overview or Timeline) attaches shows from the app.
  - You can select a number of shows at the same time, a maximum of 50 each
    time. The app does not link shows that are linked.
  - **New show** makes a usual show that all users can see. **Create and add
    another** keeps the dialog open.
  - **Make a show from this…** on a task does the same from the task.
  - The usual rule applies when you make a show (read-only accounts cannot).
    Nothing on the show refers to the project.
- **Budget**: only the persons that the owner selects see it. The owner can
  select all persons on the project, the owner and editors, or only the owner.
  Other persons do not see the Budget tab, budget files or budget history.
  - The budget has lines by category with estimate, committed and actual.
    Each line has **sources** (a file or an e-mail from Files, a note, a link)
    and a **History** of each change.
  - A file attached to a budget line is *budget only*. A person who cannot see
    the budget cannot see the file.
  - **Variance** = estimate − forecast. The forecast is the larger value of
    committed and actual (paid).
    - It shows *Over by $X*, *$X under* or *On estimate*.
    - It shows **—** unless the line has an estimate AND a committed or actual
      figure.
    - Category and total rows add only the lines that have a variance.
    - The screen and the Summary PDF use the same figure.
  - **From linked shows** shows the asset, labor and piano costs of the linked
    shows. It does not copy them into the budget. It shows only the figures
    that you can see in Reports, and only shows that you can open. If a figure
    is not there, you do not have that Reports permission. The figure is not
    zero.
  - **Invoice / quote…** has these settings:
    - **Document**: Quote or Invoice.
    - **Figures**: Estimate, Forecast (the larger of committed / paid) or
      Actual (paid at this time). A quote starts on Estimate, an invoice on
      Actual.
    - **Covers**: Whole project, Selected tasks, or Date range. A date range
      has two rules: *Finishes in the range* (use it for back-to-back invoices,
      it does not bill an item two times) or *Has any day in the range*.
    - With Selected tasks or Date range, you can also include budget lines
      that have no task. On a range invoice, the app then bills them each time.
    - **Group lines by** category or task.
    - **Include costs of linked shows**: the billing figures of the app,
      limited to your Reports permissions. The app does not bill canceled and
      test shows. With Actual, a show bills labor only after settlement.
    - A range does not include tasks and shows that have no date. The PDF
      tells you this.
    - You see a live preview. Then click **Download PDF**.
    - *Number*, *Prepared for / bill to* and *Notes* print only on the PDF.
      The app does not save them. Type them again each time.
- **Files:** upload or drop files. **Upload new version** keeps the previous
  versions.
  - The page shows a preview of PDF files, Office files, images, text and saved
    e-mails (`.eml`, and Outlook `.msg` with the `extract-msg` package, refer to
    *Server support* above). LibreOffice changes Office files to PDF, and
    blocks references to data that is not in the file.
  - While the server changes an Office file, the preview shows *Preparing
    preview…* and checks again automatically. If a conversion is not successful, the app
    does not try again for 10 minutes.
  - The app reads the text of each file for search. If that is not successful, **Try
    again** reads it again.
  - A saved e-mail lists its attached files. Editors click **Save to project**
    to add one to Files as a different file (budget only if the e-mail is
    budget only). **Add sender as contact** adds the sender to Contacts.
  - **Archive** keeps the bytes (editors can **Restore**). Only the owner can
    remove the bytes, with **Delete forever** on an archived file.
  - The app keeps these files the same as all other files (refer to
    [Where stored data lives](#where-stored-data-lives). Their row in File
    Redundancy is *Module files*).
- **Notes:** shared rich-text pages. They save while you type and keep earlier
  versions (**Restore this version**). You can export them to PDF or Word.
- **Contacts, Discussion and comments:** Contacts are the persons who are not in
  the organization on the project. **Discussion** is the comment thread of the
  team. Each task also has its comments. Type @ to mention a person.
- **Search:** the box in the project header finds text in tasks, comments,
  notes, contacts, markers, file names and the text in files. If you can see
  the budget, it also finds budget lines and their sources. The sidebar search
  box also finds your projects and tasks by name.
- **Summary PDF** (project header): status, progress, items that must
  have attention (conflicts too), milestones, markers, overdue tasks and the next 30
  days, the *Summary* / *Risks* text from the Overview, linked shows, the
  budget if you can see it, the team and the key contacts. If a different
  person saved the *Summary* / *Risks* text while you typed, you select
  **Load theirs** or **Keep mine**.
- **Notifications** (the bell, with the label *Project*):
  - *Added to a project*, *You are now the owner*, *Assigned to you*,
    *Mentioned you*
  - *Schedule conflict* (to the assignee and the owner)
  - *Dates moved* (to the assignees of shifted tasks)
  - *Due soon* (due today or tomorrow), *Overdue*
  - *Budget line over its estimate* (to the owner, when the actual value of a
    line becomes more than its estimate).

  The app checks due and overdue tasks each hour, one time for each due date.
  It checks only open tasks in projects that are not archived. The notice goes
  to the assignee, or to the owner if the task has no assignee at this time.
  The person who made the change does not get a notice. All assignments to one
  person become one notice for each project. The app removes notices when they
  stop being true: a task that a person gave to a different person, completed
  or deleted, a budget line that is again below its estimate, a person who
  cannot see the budget at this time, a removed member, removed access, a deleted
  project or account.
- **E-mail:** *Settings → My Account → Email notifications → Tasks and
  projects*. If you did not open a project notification after about
  three minutes, the app e-mails it to you one time (the inbox e-mail job
  starts each 5 minutes). Subjects only say "N update(s)". The text is in the
  message.
- **My Work:** if you have access, *My Shows* in the sidebar becomes **My
  Work**. Below the show board, the page adds:
  - **My projects**: your projects that are not archived, with status, open /
    overdue counts, the next due date and your role.
  - **My tasks**: the open tasks that you have. Overdue tasks are first, then
    by due date, then tasks with no date.

  Refer to [Shows Board](#shows-board).
- The in-app Help (the **?** button) on a project page gives more information
  about each tab.

### Database & File Storage

Settings → Server → **Database** (admin only), three panels:

- **Database Status**: the backend (PostgreSQL), host / database, the names of
  the app schema and the shared schema, a *TEST INSTANCE* note on a test server,
  the `.env` file to edit to change credentials, the CLI helpers
  (`python3 app_config.py`, `python3 init_db.py`), and **Test Connection**.
  The connection settings are only in `.env` (refer to
  [Server Config (.env)](#server-config-env)).
- **File Storage (SeaweedFS / S3)**: the storage location of show uploads, PDF
  exports and asset photos.
  - **Config source**: the `.env` of the server (`S3_*` keys, the default) or
    *These settings*. *These settings* are saved in the database. They can
    have a number of S3 gateway **endpoints** that the app tries in sequence
    (**+ Add endpoint**), with automatic failover.
  - **Access key**, **Secret key** (write-only: if you keep it blank, the app
    keeps the saved key) and **Bucket**.
  - *Active right now* shows the settings that apply at this time.
  - Click **Save**.
  - **Test Connection** does a test of each endpoint, one at a time. Thus, you can
    see a gateway that is down while a different gateway does its work.
- **File Redundancy (S3 ⇄ Database)**:
  - *Save new files to both S3 and the database* (dual-write).
  - **Read files from** S3 first or the database first. The other copy is the
    automatic fallback. Click **Save**.
  - A table of each file type (show attachments, exported PDF versions, asset
    type photos, external rental PDFs, PDF form templates). For each type, it
    shows the number of files only in S3, only in the database, or in the two,
    and the database size.
  - Select the types to include. Then click **Copy S3 → Database**, **Copy
    Database → S3** or **Verify Both Copies**. These tasks:
    - operate in the background on the server (you can go from the page)
    - only copy (they do not move or delete)
    - do not copy files again
    - check each copy by SHA-256
    - show below with their progress and errors.

    Only one run at a time can operate on all servers.

Refer to [Where stored data lives](#where-stored-data-lives) to see where the
app keeps each item, and for the steps to move all files into PostgreSQL.

The File Redundancy table has a row **Module files**: the files of the optional [Projects](#projects) module (each kept version, plus the cached PDF previews of office files). The app lists and copies them the same as the other types. 3.93.0 adds **External labor paperwork**: the files that persons upload with external / IATSE labor lines.

### Public Dashboards (admin list)

Settings → **Dashboards** (admin only). **Load** lists all dashboards, with
public dashboards first. Each row shows the name, the owner, the public link
with **Copy** (public dashboards only), the layout, **View** (opens it), and
**Make Private** for a public dashboard. **Make Private** stops its public link
immediately. To make a dashboard, use **Dashboards** in the sidebar.

### DB Snapshots

Settings → **DB Snapshots** (`/admin/snapshots`, admin only). Use this page to:

- examine the hourly and daily backups (refer to [Database Backups](#database-backups))
  that are kept on *the server that you are connected to*
- compare them with live data
- put back individual rows or a full show without a full restore.

The app reads a snapshot itself. It does not load the snapshot into PostgreSQL.

- **Snapshots on this server**: each backup (hourly = last 24, daily = last 30)
  with the time that the app made it, its age, type and size. **Inspect** opens
  one.
- **Tables & Diff**: each table with its row count in the snapshot and in live
  data. **Diff** lists the changed, removed and added rows (found by primary
  key). Select rows and click **Preview restore of selected…**. **← All tables**
  goes back.
- **Per-Show Restore**: select a show and click **Preview restore…** to put the
  show back to its condition in the snapshot. This includes the show record,
  Advance Sheet fields, production schedule, notes, performances, comments,
  attached files, labor and assets. You can also restore shows that a person
  deleted after the snapshot.
- **Preview → Apply restore.** The preview lists each row change by table.
  **Apply restore** does it in one transaction. It records each row with its
  before-image in the audit log. If the data changed after the preview, it
  refuses and tells you to do the preview again.
- You can compare tables marked **inspect-only** (users, sessions, tokens,
  audit log, sent-email history, performance stats, cluster state), but you
  cannot restore them. A restore of the sent-email history will send advance
  emails again, and other apps share the user table.

### Merge Duplicate Shows

Settings → **Merge Duplicates** (`/admin/merge-shows`, admin only). Use this
page to put a duplicate show that a person made by accident into the correct show.

1. Select **Keep this show (survives)** and **Duplicate (absorbed & deleted)**.
   The lists also include archived shows.
2. The preview shows **what moves to the keeper**: labor requests, post-show
   labor, assets, external rentals, performances, comments and files, counted
   for each show. It also shows the **advance fields**. The app fills blank
   fields on the keeper from the duplicate. If the two shows have a value, the
   app keeps the value of the keeper.
3. Type **MERGE** and click **Merge & Delete Duplicate**. All data moves, the
   app deletes the duplicate, and you go to the keeper.

Labor keeps its date. Thus, a second day becomes a different day block. The
merge does not change the Labor Scheduler.

### Sidebar Editor (Navigation)

Settings → **Sidebar Editor** (`/admin/navigation`, admin only) sets the
sidebar layout for **all** users. **Home**, **Shows**, **My Shows** and
**Search** stay at the top. On a show page, the tabs of the show are below
them. You set the layout of all the items after them here.

- Drag a row, or use **↑ ↓**, to change the sequence.
- Each item row has a name box (blank = the default name), **Indent** (shows
  the item as a sub-item of the row above) and **Hide**.
- **+ Add Section** adds a section label (a group heading). **✕** removes it.
  If a person cannot see an item below a label, the app does not show the
  label to that person.
- The **Visible to** text of each row tells who can see that item. The code
  sets this. **Hide** only changes what the sidebar shows. It does not change
  who can open a page, and nothing here can give more access. You can move
  **Settings**, but you cannot hide it.
- **Spacing**: Compact or Comfortable link spacing.
- **Save** applies the layout for all users. **Reset to Default** restores the
  built-in layout immediately (after a confirmation).

### PDF Designer

Settings → **PDF Designer** (`/admin/pdf-designer`, admins and content
admins). This page changes the layout of the exported PDFs **for each PDF
type**, for all shows: **Advance**, **Schedule**, **Postnotes**, **Asset
Invoice** and **Post Show Invoice**.

- Each **section** row:
  - Drag **⠿** to change the sequence.
  - The checkbox shows or hides the section. You cannot hide sections with
    the tag *required*.
  - A **label** box (blank = the default heading).
  - A **font size** (default or 6–12 pt).
  - **page-break before**.
- **▸** opens the **fields** of a section. Drag a field to change the sequence,
  clear it to hide it, or type a new name.
- **Save** keeps the layout for all users. **Reset to defaults** sets the
  type that you see back to the default (after a confirmation. The audit log
  records it).
- **Preview show** selects one of the 10 most recent shows. The PDF on the
  right is the *saved* layout for that show. It updates after each Save. This
  device keeps the last type and show that you used.

---

## Database Configuration

321Theater uses **PostgreSQL only** (since 3.0.0). The `.env` file of the app holds the connection settings (`PG_*` keys, 3.4.0 and after). Refer to [Server Config (.env)](#server-config-env). If a key is not in `.env`, the app reads it from an earlier `db_config.ini` file. There is no SQLite backend and no fallback. If the app cannot connect to PostgreSQL, pages give a **503** error. Background jobs stop and write the cause to the log. The app does not read earlier data at any time.

### PostgreSQL (Dual-Schema)

The app uses **two schemas** in one database:

| Schema | Default Name | Contents | Purpose |
|--------|-------------|----------|---------|
| **Shared** | `shared` | `users`, `app_settings`, `password_reset_tokens`, `user_pending_registration`, `site_messages`, `site_message_dismissals`, `site_message_views`, `app_sessions` | User, sign-in and session data. Other apps can share this data |
| **App** | `theater321` | Shows, schedules, contacts, forms, assets, labor, exports, comments, active_sessions, audit_log and all other app tables | Data of this app only |

Thus, a different app can connect to the same PostgreSQL database and share the user and sign-in system. That app does not touch the theater data. Because the `app_sessions` table is shared, a user who logs in to one app is also signed in to the other app. Refer to **[SHARED_SESSIONS.md](SHARED_SESSIONS.md)** for the porting guide for the companion app.

**[DB_SCHEMA.md](DB_SCHEMA.md)** gives each table and column and its function. Developers update this file together with `init_db.py`. `python3 tools/check_schema_doc.py` lists all items that are not in the file.

#### Setup

1. **Make a PostgreSQL database and user** on your server:
   ```sql
   CREATE DATABASE "321theater";
   CREATE USER showadvance WITH PASSWORD 'your_secure_password';
   GRANT ALL PRIVILEGES ON DATABASE "321theater" TO showadvance;
   -- Grant schema creation permission:
   ALTER DATABASE "321theater" OWNER TO showadvance;
   ```

2. **Fill in `.env`** in the app directory (copy it from the example):
   ```bash
   cp .env.example .env && chmod 600 .env
   nano .env
   ```

   ```ini
   PG_HOST=localhost
   PG_PORT=5432
   PG_DBNAME=321theater
   PG_USER=showadvance
   PG_PASSWORD=your_secure_password
   PG_APP_SCHEMA=theater321
   PG_SHARED_SCHEMA=shared
   ```

   Git ignores this file (**gitignored**). Thus, the credentials do not go into the repository.

   Optional: `PG_POOL_MAX_IDLE=4` (the default) sets the number of idle connections that each app worker process keeps open to use again (3.3.0 connection pool). A server with 4 workers keeps a maximum of 16. Set `0` to open a new connection for each query batch, as before. Make sure that the PostgreSQL `max_connections` value (default 100) is more than `servers × 4 workers × pool_max_idle`. Also add the connections that the other apps on the same database use. Restart the app after you change this value.

3. **Initialize the schemas, tables and default data:**
   ```bash
   python3 init_db.py
   ```
   This command makes the two schemas and all tables, and applies the column migrations. On a new install, it also adds the initial data: the default form, settings, job positions, contacts, and an `admin` / `admin123` account. This account must change its password at the first login. You can do this command again at any time with no risk. The command adds initial data only to empty tables. It adds the admin account only when there are no users.

4. **Restart the app:**
   ```bash
   sudo systemctl restart 321theater
   ```

#### Configuration Reference

| `.env` key | Legacy `db_config.ini` key | Default | Description |
|-----|-----|---------|-------------|
| `PG_HOST` | `host` | `localhost` | Host name or IP address of the PostgreSQL server, or a Unix-socket directory |
| `PG_PORT` | `port` | `5432` | Port of the PostgreSQL server |
| `PG_DBNAME` | `dbname` | `321theater` | Database name |
| `PG_USER` | `user` | — | Database user |
| `PG_PASSWORD` | `password` | — | Database password |
| `PG_APP_SCHEMA` | `app_schema` (or the earlier `schema`) | `theater321` | Schema for the tables of this app |
| `PG_SHARED_SCHEMA` | `shared_schema` | `shared` | Schema for the user and sign-in tables (shared with other apps) |
| `PG_POOL_MAX_IDLE` | `pool_max_idle` | `4` | Number of idle connections in the pool for each worker (`0` = no pool) |

#### How it Works at Runtime

When a connection opens, it sets `search_path` to `"app_schema", "shared_schema"`. All SQL uses table names without a schema name. Foreign keys go across the schemas (for example, `shows.created_by → users.id`). Schema migrations (`CREATE TABLE IF NOT EXISTS` / `ADD COLUMN IF NOT EXISTS`) start automatically each time the app starts.

#### CLI Reference

| Command | Description |
|---------|-------------|
| `python3 init_db.py` | Make or upgrade the schemas and tables, apply the column migrations, and add initial data to a new install. You can do it again with no change (idempotent) |
| `python3 init_db.py --migrate` | Only the schema and column migrations, with no initial data (the app also does this when it starts) |
| `python3 init_db.py --reset` | **Delete (DROP) the two schemas and all data** (you must type `YES`), then initialize again |

(The app also accepts `--init-postgres` / `--reset-postgres` as aliases.)

### Server Config (.env)

Since 3.4.0, each install has **one config file, `.env`**, in the app directory. To use a different path, set `THEATER_ENV_FILE` in the process environment. The file holds all settings that are for the *machine*, not for the shared database. `.env.example` gives most of the keys. systemd loads the file (`EnvironmentFile=`). `init_db.py`, `install.sh` and `python3 app.py` read the file directly. Thus, all of them use the same values. A value in the process environment has priority before the value in the file. **Restart the service after you edit the file.** systemd gives the values to the service only when the service starts.

Format: `KEY=value`, one key on each line. Lines that start with `#` are comments. You cannot put a comment at the end of a line, and `$VAR` does not expand. Thus, you can use a password with `#` or `$` in it with no change. If a value has a backslash or quotes in it, put the value in single quotes. (The export command below does this for you.)

Settings that are the same on all servers are in the database. These are all items on the Settings page, for example the AI model, the module switches and the e-mail setup. Put a setting for one server only in `.env`.

#### Key reference

**Per server** = can (or must) be different on the servers that share one database. **Same on all** = keep the same value on all app servers. Refer to [Load-Balancer / VRRP Setup Notes](#load-balancer--vrrp-setup-notes).

| Key | Default | Scope | What it does |
|---|---|---|---|
| `SECRET_KEY` | — (`install.sh` makes one) | Same on all | Flask signing key. If it is not set, each worker makes a new random key each time it starts (and writes a warning in the log) |
| `PG_HOST`, `PG_PORT`, `PG_DBNAME`, `PG_USER`, `PG_PASSWORD`, `PG_APP_SCHEMA`, `PG_SHARED_SCHEMA` | refer to [Configuration Reference](#configuration-reference) | Same on all | The PostgreSQL connection (necessary) |
| `PG_POOL_MAX_IDLE` | `4` | Usually same | Number of idle connections in the pool for each worker (`0` = no pool) |
| `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_BUCKET` | unset | Same on all (a test server: its own bucket) | S3 / SeaweedFS storage. The app uses these keys when Settings → **Database** → File Storage is set to **Server config (.env)** (the default). `S3_ENDPOINT` can give a list of gateways, with commas between them. The app tries them in sequence |
| `TEST_MODE` | off | Test server only | `1` = this server is a test instance. Refer to [Test Server (TEST_MODE)](#test-server-test_mode) |
| `TEST_MODE_EMAIL_ALLOWLIST` | unset | Test server only | More e-mail addresses (accurate addresses, with commas between them) that a test server can send e-mail to |
| `SESSION_COOKIE_SECURE` | off | Per server | `1` = set the Secure flag on the session cookie. Set it when users open the app over HTTPS |
| `GATEWAY_SHARED_SECRET` | unset (endpoints give 404) | Same on all | Secret for the `/internal/gateway/otp/*` calls from the gateway. It must be the same as `GATE_SHARED_SECRET` on the VPS |
| `GATEWAY_PEER_IPS` | unset | Same on all | Only these socket peer IP addresses (with commas between them) can call those endpoints |
| `TRUSTED_PROXY_IPS` | unset | Same on all | The app reads `X-Forwarded-For` / `-Proto` only from these proxy IP addresses |
| `GATEWAY_COOKIE_NAME` | `__Host-321gate` | Same on all | Name of the sign-in cookie of the gateway. The app makes this cookie expire when the user logs out. It must be the same as `GATE_COOKIE_NAME` on the gateway. Change it only if you changed that value |
| `SESSION_COOKIE_DOMAIN` | unset (host-only cookie) | Same on all | Share one session cookie with all servers under one parent domain. Before you select the domain, read the "Moving between servers" section of `.env.example` |
| `CLUSTER_SELF_URL` | unset | **Different on each server** | The LAN address of this server (`http(s)://host[:port]`, no path) for **Switch server** in the sidebar footer. Refer to `.env.example` |
| `ALLOWED_HOSTS` | unset | Per server | Host names (with commas between them) that links in e-mails can use when there is no public base URL. Refer to [Email Settings](#email-settings) |
| `OLLAMA_URL` | unset (the URL in Settings → **AI**, default `http://127.0.0.1:11434`) | Per server | The Ollama on this server. Only localhost / `127.0.0.1` / `[::1]` |
| `OLLAMA_MODEL` | unset (Settings → **AI** → *Local model*) | Per server | The model that the Ollama on this server uses for AI jobs (3.60.0). The AI node has a different model setting (below). The app ignores a name that is not correct (`CONFIG_INVALID key=OLLAMA_MODEL`) |
| `AI_NODE_URL`, `AI_NODE_SECRET`, `AI_NODE_CERT_SHA256` | unset (Settings → **AI** → AI node, shared) | Per server, optional | Since 3.61.1, you set up the AI node one time in Settings → AI. These keys only **override** that setup for this server. (3.61.0 servers that have these keys continue to operate.) **Set all three keys or none.** If only some keys are set, or a value is not correct, this server uses **no** AI node, also not the shared node. It then uses only its own Ollama, if it has one. The log shows `CONFIG_INVALID key=AI_NODE source=env`, and `app_config.py` shows a warning. `AI_NODE_URL` must start with `https://`. The secret must be the same as `NODE_SECRET` on the node. A `TEST_MODE` server uses a node only through these keys. Refer to `ai_node/README.md` |
| `AI_NODE_URL=off` | — | Per server | This server does not use the AI node at any time, whatever Settings → AI tells. For example, use it on a server that must use only its own Ollama. `app_config.py` shows a NOTE |
| `AI_NODE_URL=shared` | — | Per server | (3.61.2) This server uses the node from Settings → AI. A `TEST_MODE` server must have this key, because it ignores the shared node if not. No secret in `.env`. `app_config.py` shows a NOTE |
| `AI_NODE_MODEL` | unset (Settings → **AI** → AI node → *Node model*, if not set the local model) | Per server | The model that this server uses on the AI node (3.61.1). It must be in `NODE_MODELS` on the node. The app ignores a name that is not correct (`CONFIG_INVALID key=AI_NODE_MODEL`) |
| `DISABLE_DB_SESSIONS` | off | Same on all | `1` = use signed-cookie sessions, not the PostgreSQL `app_sessions` table, as before. Then `SECRET_KEY` must be the same on all servers, and the app hides **Switch server**. Keep it off |
| `THEATER_DB_CONFIG` | `db_config.ini` in the app directory | Per server | Path of the legacy `db_config.ini` fallback file (deprecated, refer to below) |
| `THEATER_ENV_FILE` | `.env` in the app directory | Per server | Path of the `.env` file. Set it only in the process environment. (You cannot set it in the file that it points to.) |

`FLASK_DEBUG=1` is not a `.env` setting. Only the development server (`python3 app.py`) reads it, and only from the environment of the shell. The service does not read it.

S3 legacy keys: `db_config.ini [seaweedfs]` `endpoint`, `access_key`, `secret_key`, `bucket`.

#### `app_config.py` commands

Do these commands from the app directory as the service user or with sudo. If a command cannot read `.env`, it stops with exit code 1. To use a different file, set `THEATER_ENV_FILE`.

| Command | What it does |
|---|---|
| `venv/bin/python app_config.py` | Report. It shows the source of each `PG_*` / `S3_*` value (environment, `.env`, `db_config.ini` or default) and if `TEST_MODE` is on. It also shows the other keys that are set, with the secrets hidden: `SECRET_KEY` (always), `TEST_MODE_EMAIL_ALLOWLIST`, the gateway / proxy keys, `SESSION_COOKIE_*`, `CLUSTER_SELF_URL`, `OLLAMA_*` and `AI_NODE_*`. It shows a warning if only some of the three `AI_NODE_*` keys are set (it gives a note for `AI_NODE_URL=off`). It also shows a warning if a `PG_*` / `S3_*` value comes from the shell and not from `.env`. It also shows a warning if `.env` and `db_config.ini` have different values. The last line tells if the app continues to use `db_config.ini`. It does not write to a file |
| `venv/bin/python app_config.py --export` | Shows the `PG_*` / `S3_*` lines that are only in `db_config.ini`, prepared for you to add to the end of `.env`. It does not write to a file |
| `venv/bin/python app_config.py --add-missing --dry-run` | Shows the settings that `--add-missing` will add. It does not write to a file |
| `venv/bin/python app_config.py --add-missing` | Adds to the end of `.env` each key that is in `.env.example` but not in `.env` (set or commented out). Each key has its explanation and is **commented out**. The keys go below a line `# ── Added by app_config.py --add-missing on <date> …`. First, the command makes a backup copy, `.env.bak-<YYYYmmdd-HHMMSS>` (chmod 600). Then it only adds lines. The owner, the permissions and the lines in the file do not change. The command does not add again a key that you commented out. If you do the command a second time, it adds nothing. If there is no `.env` file, the command stops (copy `.env.example` first). `sudo bash install.sh` does this command for you |

#### Porting from db_config.ini

You do not have to change anything when you upgrade. If a key is not in `.env`, the app continues to read it from `db_config.ini` (or `THEATER_DB_CONFIG`), one key at a time. Each worker writes the keys that come from this file to the log one time (`CONFIG_LEGACY`). Settings → **Database** also lists them. When you have time, do these steps:

```bash
cd /opt/321theater                      # the app directory
cp -p .env .env.bak                     # optional belt-and-braces backup
venv/bin/python app_config.py           # where each value comes from (secrets masked)
venv/bin/python app_config.py --export >> .env   # appends only the PG_*/S3_* lines still missing
chmod 600 .env
sudo systemctl restart 321theater
venv/bin/python app_config.py           # last line must say "db_config.ini can be deleted"
rm db_config.ini                        # only after that verdict
```

### Writing SQL (PostgreSQL-native)

`db_adapter` gives the SQL to psycopg2 **with no change** (verbatim). Thus, write native PostgreSQL:

- Placeholders are `%s`. If a statement has params, a literal `%` in it must be `%%`. It is better to bind the pattern, for example `LIKE %s` with `'prefix_%'`.
- Upserts: `INSERT … ON CONFLICT (key cols) DO UPDATE SET col = EXCLUDED.col` / `ON CONFLICT DO NOTHING`.
- New ids: `INSERT … RETURNING id`, then `cur.fetchone()['id']`. There is no `lastrowid`. Do not use `ORDER BY id DESC LIMIT 1` to find a new row again. With many workers, it can find the row of a different request.
- Types: do not use `REAL` (it is 32-bit in PostgreSQL). Use `DOUBLE PRECISION` for money, rates and hours, and `INTEGER` 0/1 for flags.
- Clocks: `CURRENT_TIMESTAMP`/`NOW()` give the local time of the PG server. Compare a column on the same clock that wrote it. If you use a timestamp as a cursor that goes to the browser and back, send it as `isoformat()`. (JSON removes the microseconds.)
- Startup migrations must not lock a table when there is nothing to do (refer to CLAUDE.md → Schema). Use only the known idempotent DDL forms. Do a one-time backfill only when the table is new (the migration made the table at that time).
- Time math: `NOW() - INTERVAL '5 minutes'`. Put string literals in single quotes (`"x"` is an identifier). Use `ILIKE` to compare text and ignore upper and lower case.
- `DATE`/`TIMESTAMP` columns give `date`/`datetime` objects. Change them with `_as_date()` / `_as_dt()` before date math. Use `json.dumps(…, default=str)` for row snapshots.
- The adapter raises a `psycopg2` UniqueViolation again as `db_adapter.DBIntegrityError`. For each error, the adapter rolls the transaction back before it raises the error again.

---

## Multi-Server Deployment

321Theater can operate on more than one server behind a load balancer or a VRRP/keepalived virtual IP. All instances connect to the same shared PostgreSQL database, which keeps all persistent data. PostgreSQL keeps the sessions (`app_sessions`), thus sticky sessions are not necessary. Each stored file is a database row, with the bytes in PostgreSQL, S3/SeaweedFS, or the two. Refer to [Where stored data lives](#where-stored-data-lives). Thus, most of the app operates in a cluster with no change.

Only the **scheduled tasks** must have coordination. Without coordination, the two servers start the hourly job at the same time. Then recipients get each e-mail two times. 321Theater prevents this with a **cluster heartbeat and leader election** in PostgreSQL.

### Cluster Heartbeat & Leader Election

**How it works:**

1. Each app instance makes a UUID when it starts. (Each Gunicorn worker process is one instance.) About each 10 seconds, the instance writes a row to the `cluster_instances` table with `last_seen=NOW()`.
2. Code that must know "am I the leader?" does this query: `SELECT … FROM cluster_instances WHERE last_seen > NOW() - INTERVAL '30 seconds' ORDER BY ip, instance_id`. The first row of the result is the leader.
3. The lowest IPv4 address is the leader. If two rows have the same address (for example, many Gunicorn workers on one server), the lowest `instance_id` UUID is the leader.
4. If the leader stops suddenly, its `last_seen` value does not change. In 30 seconds, the `WHERE` clause removes the row, and the next-lowest IP becomes the leader on the next read. There is **no failover script and no coordination message**. All instances read the same table, and this gives the result.
5. On a correct shutdown (SIGTERM), the instance deletes (`DELETE`) its row through `atexit`. Thus, the failover occurs immediately. It does not wait 30 seconds.

**See or set the cluster status:** `Settings → Server → Cluster` (admin only). This page shows each instance that the app found, its uptime, and the instance that is the leader at this time. On this page, you can:
- Turn the heartbeat on or off (off = single-server mode, this instance is the only leader).
- Change the heartbeat interval and the peer timeout.
- Make this instance the leader `always` or `never`. Use this only for an emergency. For usual operation, keep `auto`.

**Jobs that operate only on the leader.** If `am_i_leader()` is not true, each job (or the module function that it calls) stops immediately. `start_scheduler()` schedules all of these jobs:
- `run_scheduled_pdf_emails` (`pdf_email_check`, at the start of each hour). Sends the Advance Sheet / production schedule PDFs by e-mail.
- `run_field_change_alerts` (`field_change_alerts`, each 10 min). Sends the Advance Sheet field-change alerts after the debounce time.
- `run_no_labor_alerts` (`no_labor_alert_check`, each hour at :30). Sends the "no labor" alerts (no labor request for a show at this time).
- `run_inbox_emails` (`inbox_emails`, each 5 min). Inbox e-mails: unread messages, due reminders, unread @mentions and Projects task digests.
- `prism_module.run_prism_auto_sync` (`prism_auto_sync`, each hour at :20). Prism auto-sync (and auto-import when that setting is on).
- `_run_spot_capture_job` → `spot_module.run_spot_capture` (`spot_capture`, each 5 min). Gets the Spot sound levels.
- `_run_pm_hourly` (`pm_hourly`, each hour). The due / overdue task alerts of the Projects module, and a new try for file text extraction that did not complete.
- `ai_module.weekly_email_tick` (`ai_weekly_email`, each 15 min). The weekly AI post-show summary e-mail.
- `run_hourly_maintenance` (`hourly_maintenance`, each hour). Database housekeeping. It removes expired sessions, expired hand-off tokens and earlier device records. It also applies the retention time of the performance statistics, purges e-mail bodies and trims AI transcripts. (One exception: a `TEST_MODE` server is not the leader at any time. On a test server, one worker on each host does this job for the database of that server.)

If the app cannot connect to PostgreSQL, these jobs stop and write an ERROR to the log. When the heartbeat is off or an admin sets the leader by hand, `am_i_leader()` is true in all workers. Thus, some jobs claim their work atomically, and a second job cannot send an e-mail two times. These jobs are the inbox e-mails, the Projects alerts, the weekly AI e-mail and the Spot capture. The scheduled PDF e-mails, the no-labor alerts and the field-change alerts use only the leader election (they write their dedup row after they send). Thus, keep the heartbeat on when more than one server uses one database.

**Jobs that operate on all instances:**
- `run_hourly_backup` and `run_daily_backup`. Each server keeps a `/backups/` directory on its disk. Thus, if the primary server breaks, the other servers keep their backup history. (A host lock makes sure that only one worker on a server makes a copy.) The two copies are intentional.
- `reload_syslog_handler` (`syslog_settings_refresh`, each minute). Each worker reads the syslog settings again, because each process has a different handler.
- `ai_module.probe_refresh` (each 60 s) and `ai_module.worker_tick` (each 10 s). Each worker does a check of the Ollama / AI node for its machine. It claims AI jobs only when this check is successful. (The claims use `FOR UPDATE SKIP LOCKED` and a shared slot limit, thus a leader is not necessary.)

**Installs with one server do not change.** If only one instance operates, that instance is the leader, and scheduled tasks start as before. If the heartbeat is fully disabled (`cluster_heartbeat_enabled = 0`), `am_i_leader()` always gives `True`. This is the same behavior as before this function.

**Defense in depth:** The leader election can possibly not operate correctly, for example when a network partition causes split-brain. In this condition, `run_scheduled_pdf_emails` continues to use the `email_send_log` deduplication for each show and day. This is a second protection against duplicate e-mails.

### Cross-Server Sign-In (Switch server)

All servers on the same database share the same sessions (`app_sessions`). But the browser keeps a different cookie for each host name. Thus, a person who opens a second server by its address usually must sign in again. Two `.env` settings (3.56.0) move the session to the other server. You can use one of them or the two. Restart the server after you set them.

**`SESSION_COOKIE_DOMAIN` — one cookie for all servers under one parent domain.** For example, users open the servers as `a.theater.example` and `b.theater.example`. Set `SESSION_COOKIE_DOMAIN=theater.example` on each server. Then the browser sends one session cookie to all of them.

- The app uses this setting only when the host of the request is that domain or a name under it. A request by IP address, by a short name or by a different domain keeps a host-only cookie. (The log shows a `CONFIG` line one time for each host.) A request through the VPS gateway always gets a host-only cookie.
- If the value is not a domain name (an IP address, a name with no dot, a port or a scheme), the app ignores it and writes it to the log (`CONFIG SESSION_COOKIE_DOMAIN ignored`).
- Select the domain carefully: **all** hosts under it get the live session cookie. It must not be a parent of the public name of the gateway, or of a host of a different app or vendor.
- Use **one** scheme for all hosts under the domain. A cookie from HTTPS is Secure. Thus, plain-HTTP hosts under the same domain cannot keep a session.
- When a user signs out, the app clears the domain cookie and all earlier host-only cookies for that host.

**`CLUSTER_SELF_URL` — the "Switch server" menu.** On each server, set it to the address **of that server** that users on the LAN use: `http(s)://host[:port]`, with no path (for example, `http://10.201.2.102:5400`). If the value is not correct, the app ignores it and writes it to the log (`CONFIG CLUSTER_SELF_URL ignored`). The cluster heartbeat publishes the address. Each live server that has this setting shows on the other servers under **Switch server ▸** in the sidebar footer (desktop and the phone drawer). A server without this setting is not on the list and cannot get a switch.

When you select a server, the same page opens on that server, and you stay signed in:

1. The server that you are on makes a one-time link. You can use the link one time, in **2 minutes**. It operates only on the selected server and only from the same client IP address. The token is in the URL fragment. Thus, the token does not go into a server log.
2. The other server shows **"Continue as <name>?"**. It also gives the name of each different account that it will sign out on that server. If this browser is signed in on that server as the same user, the server does not show this question. After **Cancel**, you cannot use the link.
3. When you click to continue, the same session signs in on that server.

Limits: LAN only. **Switch server** is off (404 and hidden) for a person who came in through the VPS gateway and on a `TEST_MODE` server. It is hidden when `DISABLE_DB_SESSIONS=1` (signed-cookie sessions have no session to move). It is not available while the user must change the password. The Audit Log records each hand-off (`SESSION_HANDOFF`). The syslog also records it (`SESSION_HANDOFF_START`, `SESSION_HANDOFF`, `SESSION_HANDOFF_FAIL reason=…`, `SESSION_HANDOFF_CANCEL`). The links are in `session_handoffs` (only a hash, not the token). The hourly housekeeping removes them one day after they expire.

Do not copy the `CLUSTER_SELF_URL` of one server to the other servers. If all servers publish the same address, each server thinks that the address is its address. Then the menu goes out of view on all servers.

### Adding a New Scheduled Task

If you add a new APScheduler job, select if it must operate **one time for the full cluster** (most jobs) or **on each instance** (not frequent; usually only for local writes such as local file backups).

**Step 1 — Register the job** in `start_scheduler()` near the bottom of `app.py`:

```python
scheduler.add_job(my_periodic_task, 'interval', hours=1, id='my_periodic_task')
```

**Step 2 — Decide on leader-gating:**

| What the task does | Leader-gate? |
|---|---|
| Sends e-mail / SMS / a webhook / an external API call | **Yes** |
| Changes shared DB rows that must change only one time for each tick | **Yes** |
| Writes only to the local data of the instance (logs, backups on disk) | No |

**Step 3 — If leader-gated, make the first line of the task body:**

```python
def my_periodic_task():
    if not am_i_leader():
        app.logger.info('my_periodic_task skipped — not cluster leader')
        return
    # … real work here …
```

That is the only necessary change. With the default 4 Gunicorn workers on each server and 2 servers, APScheduler starts the job 8 times for each tick. But only the one global leader does the work. The other 7 stop immediately. No locks, no Redis, no Celery.

Each process keeps the result of the leader check for 3 seconds. Thus, the check at the start of a job that starts each minute uses almost no time.

**Examples to copy:**
- `run_scheduled_pdf_emails` (`app.py`). Leader-gated. It sends e-mail to persons out of the app.
- `run_hourly_backup` (`app.py`). NOT gated. It writes to the local disk on each server.

### Test Server (TEST_MODE)

Set `TEST_MODE=1` in the `.env` of a test or staging server, and restart it. Then the test server can operate next to production and does not act for production. This is also true when it uses a copy of the database or the same database:

| | Production | `TEST_MODE=1` |
|---|---|---|
| Cluster membership | Writes heartbeats to `cluster_instances` and is part of the leader election | No heartbeat row. It is not the leader at any time (it ignores `cluster_force_leader`). `/internal/cluster/primary` gives 503 |
| Leader-only jobs: scheduled PDF e-mails, the daily security rundown, field-change alerts, no-labor alerts, Prism auto-sync, inbox e-mails (unread messages, due reminders, @mentions, project task digests), the weekly AI summary e-mail, Projects hourly due / overdue alerts (and a new try for file text extraction that did not complete), Spot sound-level capture | Operate on the leader | Do not operate at any time (and do not write their `email_send_log` / dedup rows). On a test server, Spot also ignores **Pull Due Now** from an admin (Settings → Modules → Spot Sound Levels → Open settings →). **Pull now** for one performance continues to operate |
| Email | All users | Only 321Theater accounts with the **admin** role (that can get e-mail), plus `TEST_MODE_EMAIL_ALLOWLIST`. The subject starts with `[TEST INSTANCE]`. The log records the other e-mails as "not sent" in Settings → **Email** → Email Activity |
| Syslog | As set | The server continues to send the syslog. Each line starts with `[TEST INSTANCE]` |
| AI jobs (AI Extract, weekly summaries) | A production server gets them if the Ollama of that server (or the AI node) answers | Isolated: the app puts a `test_mode` stamp on the jobs and AI session slots. A test server gets, counts and trims only its test jobs, and production does not do them. A test server sees no peers in Settings → **AI** → Servers. Thus, it must have **its own** Ollama (`sudo bash install.sh --with-ollama`) or its own `AI_NODE_*` settings. If it does not have one of them, its AI jobs stop with "No server with the AI model took this job" |
| AI node (Settings → **AI** → AI node) | All servers use it, if their `.env` does not override it | **Ignored**, if the test server does not opt in (3.61.1). To opt in, set `AI_NODE_URL=shared` in its `.env` (3.61.2) to use the node from Settings → AI, or set its own three `AI_NODE_*` keys. Add its IP address to `NODE_ALLOW_IPS` on the node |
| **Switch server** (cross-server hand-off) | Available when `CLUSTER_SELF_URL` is set | Off (404, hidden) |
| Local backups, hourly DB housekeeping | Operate | Operate (the hourly AI housekeeping changes only test jobs and slots) |
| UI | — | Red **TEST INSTANCE** badge (sidebar, mobile header, sign-in page). Tab titles start with `[TEST]` |

The flag is in `.env`, not in `app_settings`, because a flag in the database moves with a copy of the database. Give the test server its own S3 bucket (`S3_BUCKET`). The app makes S3 object keys from row ids. Thus, a copy of the database that writes into the production bucket can overwrite the production files.

**On a shared database, the settings are shared.** The shared database keeps all that you save on the Settings page (`app_settings` and other tables). Thus, if a test server uses the production database and you save a setting on it, the setting changes on production. This includes:
- Settings → **AI**: Enable AI, the Ollama URL, the local model and the AI node panel. Also the maximum number of sessions, the system prompt, and the day / hour / recipients of the weekly e-mail. (The test server ignores the AI node panel. But if you save it on the test server, the node of production changes.)
- The switches in Settings → **Modules** (also Projects).
- The Projects access grants (`pm_access` rows).

Only the `.env` keys are for one server. To try a different model on the test server, set `OLLAMA_MODEL` (and, if necessary, `OLLAMA_URL`) in **its** `.env`. Do not change Settings → AI.

### Load-Balancer / VRRP Setup Notes

PostgreSQL keeps the sessions (`app_sessions`). Thus, each server can answer each request, and all usual load balancers operate (HAProxy, nginx, a VIP on a router through keepalived/VRRP, and others). Sticky sessions are not necessary. The session cookie is for one host name only, if `SESSION_COOKIE_DOMAIN` is not set (refer to `.env.example`). Some practical points:

- **Do not copy one `.env` to all servers with no change.** Most keys must be the same, but some must be different. (`.env.example` gives each key. Refer to [Server Config (.env)](#server-config-env).)
  - **Same on all servers:** `SECRET_KEY`, `PG_*` (and usually `PG_POOL_MAX_IDLE`), `S3_*` when S3 uses the server-config source, the gateway settings and `SESSION_COOKIE_DOMAIN`. The sessions are in the DB, thus `SECRET_KEY` is important only with `DISABLE_DB_SESSIONS=1`. But keep it the same on all servers. The gateway settings are `GATEWAY_SHARED_SECRET` (it must be the same as `GATE_SHARED_SECRET` on the VPS), `GATEWAY_PEER_IPS` and `TRUSTED_PROXY_IPS`.
  - **Different on each server:** `CLUSTER_SELF_URL`, the address of that server. If you copy it with no change, all servers publish the same URL, and each server thinks that it is its own URL. Then **Switch server** goes out of view on all servers.
  - **Selections for one server:** `OLLAMA_URL` (localhost only), `OLLAMA_MODEL`, the optional `AI_NODE_*` overrides (the three keys together or none, `AI_NODE_URL=off`, `AI_NODE_MODEL`), `SESSION_COOKIE_SECURE`, `ALLOWED_HOSTS`. You usually set the node one time in Settings → AI.
  - **Test server only:** `TEST_MODE`, `TEST_MODE_EMAIL_ALLOWLIST`, and its own `S3_BUCKET`.
- **Use the same `PG_*` in `.env`** (or the same `db_config.ini`, until you port it). Then all instances use the shared PostgreSQL. If S3 is in use with the server-config source, its `S3_*` keys (or the `[seaweedfs]` section) must also be the same. All servers must get to the endpoint. `http://localhost:8333` on server A is *not* server A when you use it from server B. If you set the S3 configuration to the GUI source (Settings → **Database** → File Storage), PostgreSQL keeps it.
- **Each instance keeps its backups.** You can keep this redundancy (each server keeps a copy). Or you can mount `/backups/` on a shared NFS, or send the backups to S3. The DB Snapshots page on an instance lists only the backups of that instance.
- **Install the Prism SDK on all servers.** You install `prism_bridge/node_modules/` from the vendor tarball. It is not in git (refer to `prism_bridge/README.md`). Prism auto-sync operates on the instance that is the leader. Thus, if a server does not have the SDK, the sync is not successful when that server becomes the leader.
- **Do `sudo bash install.sh` on all servers** after a release that must have it (refer to [Updating](#updating)). Each server has a different venv and different system packages.

### AI Node (Dedicated GPU Box)

Since 3.61.0, one GPU box can operate the AI model for all app servers. It operates `ai_node/`: one Python program (standard library only) in front of the Ollama on that box. The Ollama stays on 127.0.0.1. **The box has no database access**: no PostgreSQL login, no S3 keys and no app code. The app servers continue to do all the database work. They claim jobs from the queue, make the prompt (with personal data removed first), and keep the results. The node gets only the model call and keeps nothing. It answers only six routes (version, model list, loaded models, chat, pull, load). Its log does not hold the text of a prompt or of an answer at any time.

Security on the LAN:
- HTTPS with a self-signed certificate. The app servers **pin** it by its SHA-256 fingerprint and do a check of it before they send data.
- Each request has a signature from a shared secret. It is correct only in a ±60 s clock window, and you can use it one time only.
- An IP allow-list.
- Since 3.61.1, a connection must give a correct signature in 15 s. One address can hold a maximum of 8 of the 32 connections of the node.

**Setup (summary; for all the data, refer to [`ai_node/README.md`](ai_node/README.md)):**

1. On the AI box (Debian / Ubuntu), check out the repository to `/opt/321ai-node-src`. (The README gives the sparse-checkout commands.) Then do this command:
   ```bash
   cd /opt/321ai-node-src && sudo bash ai_node/install.sh --with-ollama
   ```
   This command installs Ollama (pinned to 127.0.0.1) and writes `/etc/321ai-node/node.env` with a new `NODE_SECRET`. It makes the certificate and shows the URL, the fingerprint and the secret (as `AI_NODE_*` lines). The command shows the secret only when it makes the secret. To show it again, do the command again with `--show-secret`.
2. Edit `/etc/321ai-node/node.env`:
   - `NODE_ALLOW_IPS` is **necessary**. Give the IP address or CIDR of **each** app server, with commas between them. Each server talks to the node directly. A server that is not on this list sees the node as `unreachable`. The node does not start while this list is empty. Also, set the firewall to let only these addresses use the port (default 11500).
   - `NODE_MODELS`: the model or models that the app uses, for example `llama3.1:8b`. If it is empty, the node can chat with each installed model, but it refuses **Pull on AI node**.
   Then do `sudo systemctl restart 321ai-node`.
3. Keep the clocks of the node and all app servers in sync (NTP). The node refuses a request with a time more than one minute different from its clock (`node_unauthorized`).
4. Go to Settings → AI → **AI node (shared GPU box)**. Since 3.61.1, you do this one time for all servers on the database.
   1. Select **Use the AI node**.
   2. Paste the **Node URL** (the LAN address of the box, for example `https://10.201.2.150:11500`).
   3. Paste the **Certificate SHA-256** and the **Secret** that `install.sh` showed.
   4. Set the **Node model**. If it is blank, the node uses the local model. The model must be in `NODE_MODELS`.
   5. Click **Test node**. This does a test of the typed values from the server that you use.
   6. Click **Save AI node settings**.

   All servers use the node in about one minute. A restart is not necessary.
5. In the checklist of the panel, click **Pull on AI node** if the model is not on the node. Then click **Load now** to load the model into the GPU memory. Thus, the first job does not wait. **Test this server** then gives the status of the local Ollama and of the AI node. The **AI node** column of the Servers table shows how each server sees the node.

**Per-server overrides in `.env`** (optional, restart after you edit the file):
- If the `.env` of a server sets `AI_NODE_URL` / `AI_NODE_SECRET` / `AI_NODE_CERT_SHA256`, that server uses these values, not the shared settings. Set all three. If not, that server uses no node (the log shows `CONFIG_INVALID key=AI_NODE`, and `python3 app_config.py` shows a warning for a set that is not full).
- `AI_NODE_MODEL` overrides the node model for that server.
- `AI_NODE_URL=off` makes sure that a server does not use the node at any time.
- `AI_NODE_URL=shared` (3.61.2) tells the server to use the node in Settings → AI. A `TEST_MODE` server must have this setting to use the shared node. If not, a test server ignores the shared settings and uses a node only through its own `.env`.
- The app does not give `AI_NODE_SECRET` to the environment of child processes.

**Failover.** Each minute, each server does a check of the node and of its own Ollama. The server sends calls to the node first, while the node answers with the model. Sometimes no model gets the call. These are the possible causes:
- The node is unreachable.
- The certificate is not the same.
- The node refuses the secret or the clock.
- The node is busy.
- The Ollama of the node is down.
- The model is not permitted or not installed on the node.

In these conditions, the call goes to the Ollama of the server, if that Ollama has the local model (`AI_FAILOVER` in the log). A server without an Ollama on its machine has no fallback. Its jobs wait for a different server or the node. To keep AI available during a node outage, install Ollama with the model on a minimum of one app server.

**Sizing.** The node operates `NODE_MAX_CONCURRENT` model calls at the same time (default 2, range 1–16). A call waits for an available slot for a maximum of `NODE_QUEUE_S` (default 600 s) or the first-byte wait of the app server (the shorter time). Then the call stops with `node_busy`. Keep *max concurrent AI sessions* in Settings → AI at or below `NODE_MAX_CONCURRENT` (refer to [AI Extraction (Ollama)](#ai-extraction-ollama)). Larger models use more GPU memory for each call in progress. Increase `NODE_MAX_CONCURRENT` only if the box can hold that number of calls at the same time. `NODE_MAX_CTX` (default 32768) sets the maximum context size.

**Errors** that Settings → AI can show:
- `cert_mismatch`: the fingerprint is not the same. The server sent nothing.
- `node_unauthorized`: the secret is different, or the clocks are too far apart.
- `node_model_not_allowed`: the model is not in `NODE_MODELS`.
- `node_ollama_http_404`: the node did not pull the model.
- `ollama_unreachable`: the node operates, but its Ollama is down (`systemctl status ollama`).
- `node_busy`.
- `unreachable`: the node is down, the address / port is incorrect or the firewall blocks it. Or the IP address of the app server is not in `NODE_ALLOW_IPS`.

With all of these errors, no model got the call. Thus, the server tried the call again on the Ollama of that server, if it has one. This is also true for `node_unauthorized`, but correct the secret or the clocks.

**Update** the node:

```bash
cd /opt/321ai-node-src && sudo git pull && sudo bash ai_node/install.sh
```

The update does not overwrite `node.env` or the certificate. It makes a backup with the date first. Then it adds the settings of newer releases to the end of `node.env`, commented out. If you change the request signature or the node routes, update the node **and** all app servers together. 3.61.1 is such a release. (The node got `/api/ps` and `/api/load`, and app servers publish new heartbeat fields.) Thus, upgrade the node and **all** app servers together. To change the certificate or the secret, refer to `ai_node/README.md`.

### Where stored data lives

Examined in 3.2.2: the app does not keep a file that a user uploads on the local disk of an app server.

| Data | Stored in |
|---|---|
| Show attachments, exported PDF versions, asset type photos and external rental PDFs. External / IATSE labor paperwork (3.93.0), estimate riders (3.95.0), PDF form templates, Projects files (all versions) | A row in `show_attachments` / `export_log` / `asset_types` / `show_external_rentals` / `show_external_labor` / `estimate_documents` / `pdf_templates` / `pm_file_versions`. The bytes are in PostgreSQL, S3, or the two. (Settings → Server → Database → File Redundancy shows the S3-only / DB-only / both counts for each type.) |
| Global logo, logos for each venue | PostgreSQL only: `app_settings.logo_data` and `venue_logos.logo_data`, kept inline as data URLs. They are not on disk or S3 at any time. Thus, the S3 → DB copy does nothing for them |
| Venue colors for the paperwork, PDF designer and nav layouts, all settings (also the Prism token and the GUI S3 configuration) | PostgreSQL (`venue_colors`, `app_settings`) |
| Security sign-in CSV imports, files for AI Extract | The app reads them in memory and saves only the result (names / field suggestions). It does not keep the file |
| Guest survey CSV exports (3.62.0) | The app reads them in memory and saves only the comments, in `guest_comments` (PostgreSQL). It does not keep the file. It does not read the columns with the name, e-mail address, IP address and location of the respondent |
| Sessions | PostgreSQL (`app_sessions`) |
| Sent e-mails (3.23.0) | PostgreSQL: the send log `email_outbox_log` (kept for all time) and the message content in `email_messages` + gzip'd `email_message_attachments`. The app removes the content after the Email Activity retention time. It does not keep e-mails with credentials |
| **Local disk of each server, intentionally:** `backups/` (hourly/daily `pg_dump`, updater `pre_update_*` archives), `.env` (and a `db_config.ini` that you did not port), `prism_bridge/node_modules/`, temp files (LibreOffice conversions, `/tmp` lock files, removed after use) | Local to each server. No item in this list is user data that a different instance must have |

**To complete the S3 → PostgreSQL move (then no file is only on S3):**
1. Go to Settings → Server → Database → File Redundancy. Click **Copy S3 → Database** for all seven file types (also *External labor paperwork* and *Module files*). The step is complete when the *S3 only* count of each type is 0.
2. Turn **dual-write on**. If it is off and S3 is set up, new attachments, asset photos, rental PDFs and the PDFs that the app makes go to S3 only. (The app clears the database copy after the S3 upload is successful.) Thus, the count of step 1 increases again. PDF form templates always stay in the database.
3. Set **read order: database first**. Thus, reads do not wait for S3.
4. Optional: click **Verify Both Copies** to make sure that each copy agrees with its SHA-256.

---

## Security

Werkzeug's `generate_password_hash` makes a hash of each password (scrypt with Werkzeug 3.x and newer versions, pbkdf2:sha256 with earlier versions). The app does **not** keep passwords as plaintext at any time.

The installer makes a cryptographically random `SECRET_KEY` and keeps it in `.env` (chmod 600). This key signs the Flask session cookies.

`flask-limiter` sets a login rate limit: 15 tries each minute for each IP address. The count is in the database (`rate_limits`), thus all workers and all servers use the same count. If the database is not available, each worker counts for itself.

An audit log records all important actions (logins, show changes, exports, user management) with the time and the IP address. To see it, go to Settings → Audit Log (admin only).

For a full security assessment, refer to [SECURITY_AUDIT.md](SECURITY_AUDIT.md).

---

## Troubleshooting

**Settings page tabs do not operate** — Clear the browser cache and load the page again.

**Backup is not successful, with PermissionError:**
```bash
sudo chown -R <service_user>:<service_user> /path/to/ShowAdvance/backups
# Or re-run: sudo ./install.sh
```

**The app cannot make PDFs:** Install the WeasyPrint system dependencies:
```bash
sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libcairo2 libffi-dev
```

**A port change has no effect:** Restart the service:
```bash
sudo systemctl restart 321theater
```

**Service logs:**
```bash
journalctl -u 321theater -f
journalctl -u 321theater -n 100
```

**Schema migration errors:**
```bash
venv/bin/python init_db.py --migrate
```

**PostgreSQL "no schema has been selected to create in":** Make sure that `.env` has correct `PG_APP_SCHEMA` and `PG_SHARED_SCHEMA` values. (`python3 app_config.py` shows the values that the app uses.) The database user must have permission to make schemas. Then do this command again:
```bash
python3 init_db.py
```

**PostgreSQL connection refused:** Make sure that PostgreSQL operates and that the host, port and credentials in `.env` (`PG_*`) are correct. Make sure that `pg_hba.conf` lets the app server connect.

**"The database is temporarily not available" (HTTP 503):** The app writes `PostgreSQL connection FAILED: …` to the log, with the cause from the driver. Examine the `PG_*` credentials in `.env` (`python3 app_config.py`) and the status of the PostgreSQL server. There is no fallback database. Thus, while PG is down, nothing operates with earlier data. The scheduled jobs write to the log that they stopped.

**Login rate limiting:** After 15 login tries that are not successful in one minute from one IP address, the app gives HTTP 429. Wait 60 seconds. A restart does not clear the count.

---

### AI / AI node

You can see AI problems in these locations:
- Settings → AI (the **AI node** checklist, the **Servers** table, **Test this server** and **Test node**).
- Settings → AI → **History**.
- The log of the app.

Start with these commands:

```bash
cd <app dir> && venv/bin/python app_config.py     # OLLAMA_URL / OLLAMA_MODEL / AI_NODE_* overrides in effect (secret masked)
journalctl -u 321theater | grep -E 'CONFIG_INVALID|AI_'
```

The node keeps its log on the node. On the node, use `journalctl -u 321ai-node`.

**How to read the AI node checklist** (Settings → AI, *Node status from this server*). The checklist shows how the server that answered your click sees the node:

| Line | Meaning / what to do |
|---|---|
| *No AI node configured* | One of these conditions: **Use the AI node** is off or the settings are empty. Or this is a TEST_MODE server without `AI_NODE_*` in its `.env`. Or the `AI_NODE_*` set in the `.env` of this server is not full or not correct (log: `CONFIG_INVALID key=AI_NODE source=env`). "(settings incomplete or invalid …)" = `CONFIG_INVALID key=AI_NODE source=settings` in the log |
| *Not used on this server* | The `.env` of this server has `AI_NODE_URL=off` |
| *AI is turned off — the node is not checked* | Select **Enable AI** |
| ✗ *Not reachable from this server (code)* | Refer to the codes below. Until the node is available, jobs use the Ollama of this server |
| ✗ *Model … is NOT on the node yet* | Click **Pull on AI node** (the model must be in `NODE_MODELS` on the node) |
| ✗ *Not loaded in memory* | This is correct, but the first job waits while the node loads the model. Click **Load now** |
| *Loaded in memory: unknown* | The node has an earlier `ai_node` without `/api/ps`. Update the node |
| ✓ *Loaded in memory and ready* (MB, unloads in N min) | The model is prepared. Ollama unloads an idle model after its keep-alive time |

**Failover.** A call goes to the node first while the node answers with its model. It goes to the Ollama of the server only when no model got the call (unreachable, `cert_mismatch`, `node_unauthorized`, `node_busy`, the Ollama of the node is down, the model is not permitted / not on the node). Sometimes the node is only the last alternative (because its last check was not successful). Then a call can also go from the Ollama of this server to the node (`from=local`). The AI History of the job shows each try ("(AI node)" / "(this server)"), and the log has `AI_FAILOVER`. If a timeout or an incorrect answer occurs after the model started, the app does not try the call again on a different side. A server with no local model and a node that is down gets no jobs. A different server can possibly get them.

**AI lines in the log of the app** (only ids, codes, times and model names, not the text of prompts, files or answers):

| Line | Meaning |
|---|---|
| `AI_JOB_START job= kind= via=node\|local model=` | A server started a job. It also shows where the first call goes |
| `AI_JOB_DONE … secs= model= [failovers=N]` | The job is complete. `model` is the model that answered |
| `AI_JOB_FAILED … err= secs= model= [failovers=N]` | The job stopped with that code. If a pull is not successful, the line adds the cause that Ollama gives (`ollama='…'`) |
| `AI_JOB_CANCELLED` | A person canceled the job |
| `AI_CALL_FAILED job= code=` | One call of a weekly job was not successful (that show gets the fallback line) |
| `AI_FAILOVER job= from=node\|local code=` | No model on that side got the call. The call went to the next side. Usually this is from the node to the Ollama of this server. `from=local` shows that the node was only the last alternative. (The log shows the first failover for each job, then a maximum of one each minute.) |
| `AI_NODE_UP` / `AI_NODE_DOWN err=` / `AI_NODE_MODEL has_model=` / `AI_NODE_REMOVED` | The status of the node, as this server sees it, changed. Each worker does a check, thus the log can show a change one time for each worker. When a server starts while the node is down, it writes `AI_NODE_DOWN` one time |
| `AI_LOCAL_UP` / `AI_LOCAL_DOWN` / `AI_LOCAL_MODEL` | The same for the Ollama of this server (only where Ollama is installed) |
| `AI_MODEL_PULL_QUEUED` / `AI_MODEL_LOAD_QUEUED … target=node\|local by=` | A person clicked Pull / Load |
| `AI_MODEL_PULLED` / `AI_MODEL_LOADED` | That model job is complete |
| `AI_NODE_TEST ok= err= by=` | A person clicked **Test node** |
| `CONFIG_INVALID key=AI_NODE source=env\|settings reason=…` | The app cannot use the node settings (that server then uses no node) |

**Pull refused: "Ollama refused the download: …"** — The text after the colon is the cause that Ollama gives (unknown model name, no internet on that box, the disk is full, or a different cause). For **Pull on AI node**, also make sure that the model is in `NODE_MODELS` (if not, `node_model_not_allowed`). The message "Another model download or load is already running for that server" tells that only one model job can operate on a server at a time. Wait for it in the progress list.

**AI jobs stay in the queue, then stop with "No server with the AI model took this job" (`no_ai_server`):** No server that operates has an Ollama (or AI node) with the model that operates correctly. Look at the **Servers** table:
- On a server without the node, install Ollama on that server (`sudo bash install.sh --with-ollama`) and click **Pull model**.
- With a node, refer to the node entries below.

`ai_busy` ("The AI did other work for too long") tells that a server can do the job, but all AI slots stayed in use. Try again after some time, or increase the concurrent sessions in Settings → AI. If the server of a job does not answer for 6 minutes, a different server gets the job one time. After that, the app marks the job as interrupted.

**The AI node column of a server shows —, but a node is set up:** If AI is on, — tells that the server uses no node. One of these conditions is true:
- Its `.env` has `AI_NODE_URL=off`.
- It is a test server without `AI_NODE_URL=shared` (or without `AI_NODE_*` in its `.env`). Its node panel tells this.
- The app cannot use its node settings.

If the `.env` of a server sets only some of the three `AI_NODE_*` keys, the server uses **no** node (also not the shared node). It uses only the Ollama on its machine. `app_config.py` shows `WARNING: only … of the three AI_NODE_* keys are set — this server uses NO AI node (not even the one in Settings → AI) until all three are set, or all three are removed.` Values that are not correct (in `.env` or in Settings) show as a log line, one time for each value:

```
CONFIG_INVALID key=AI_NODE source=env reason=AI_NODE_SECRET_must_be_at_least_32_characters_
```

The rules:
- The URL is `https://address:port` with no path.
- The secret has a minimum of 32 characters.
- The fingerprint has 64 hex digits (colons are permitted).

Settings → AI refuses incorrect values when you save. For `.env`, correct the value and do `sudo systemctl restart 321theater`. (The app reads `.env` only when it starts.) Other `CONFIG_INVALID` lines:
- `key=OLLAMA_URL reason=not_localhost`: `OLLAMA_URL` must be on this machine. The app ignores it.
- `key=OLLAMA_MODEL reason=bad_name`: the app uses the shared local model.
- `key=AI_NODE_MODEL reason=bad_name`: the app uses the Node model from Settings.

**Test node / Test this server shows `cert_mismatch`:** The certificate of the node is not the certificate in Settings → AI (or in `AI_NODE_CERT_SHA256` of the server). Possibly it was rotated, or the address points to a different box. The server sent nothing. Do these steps:
1. On the node, get the fingerprint at this time with `openssl x509 -in /etc/321ai-node/node.crt -noout -fingerprint -sha256`.
2. Paste it into the AI node panel.
3. Click **Test node**.
4. Click **Save**.

If a server overrides the node in `.env`, update `.env` on that server and restart that server.

**`node_unauthorized`:** The saved secret (or `AI_NODE_SECRET`) is different from `NODE_SECRET` on the node, or the clocks are more than 60 s apart. Do `timedatectl` on the two machines (`System clock synchronized: yes`). On the node, `sudo bash ai_node/install.sh --show-secret` shows the secret.

**`unreachable`:** The node is down, the address / port / firewall is incorrect, or the IP address of this server is not in `NODE_ALLOW_IPS` on the node. Each app server talks to the node directly, thus the list must have each server. If one server is not on the list, that server shows Down in its AI node column, but the other servers are correct. On the node:

```bash
sudo systemctl status 321ai-node
journalctl -u 321ai-node -n 100     # CONFIG_INVALID = it won't start; REFUSED ip=… reason=not_allowed = add that IP
```

The node does not start while `NODE_ALLOW_IPS` is empty (since 3.61.1) or while `NODE_SECRET` has fewer than 32 characters.

**`ollama_unreachable` / "model is not installed" / `node_ollama_http_404`:** The node operates, but its Ollama does not operate, or the node did not pull the model. On the node, do `systemctl status ollama` and `journalctl -u ollama`. Then click **Pull on AI node**. (The model must be in `NODE_MODELS` on the node. If not, the node refuses it with `node_model_not_allowed`.) Until you correct the problem, calls go to the Ollama on the app servers (failover).

`ai_node/README.md` gives the full list of node error codes, and the procedure to rotate the certificate or the secret.

## Transition Notes (ShowAdvance → 321Theater)

The earlier name of the git repository and the codebase was **ShowAdvance**. The change of the name to **321Theater** is in progress. For the transition time:

- The **service name** on new installs is `321theater`. Earlier installs continue to use `showadvance`. The app finds the two names automatically.
- The app does not use the legacy **SQLite file** `advance.db` (3.0.0 and newer versions). You can delete it.
- The name of the **PostgreSQL database** is `321theater`, with the schemas `theater321` (app data) and `shared` (user and sign-in data).
- The **syslog app name** is `321Theater` since 3.6.3. (Before, it was a `showadvance:` prefix on the message text.) Set your syslog filters to the app name.
- On new servers, clone the **folder** as `321theater/` (`git clone <url> 321theater`).
- The internal table names are general (`shows`, `asset_types`, and other names). It is not necessary to change them.
- The `shared` schema is for use by more than one app in the future. Other apps can share the same user and sign-in system. To do this, they connect to the same database and add the `shared` schema to their `search_path`.

---

## License

Released under the [MIT License](LICENSE) — free to use, modify, and
distribute, including for a hosted offering. Copyright (c) 2026 Dr. Phillips
Center for the Performing Arts; portions copyright (c) 2026 Thauma Systems, LLC.
