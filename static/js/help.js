/* 3·2·1→Theater — the text of the Help panel (3.101.0: a file of its own,
   loaded the first time somebody opens Help; it was ~110 KB in every page). */
/* Per-page help content. Keys are internal; resolution happens in openHelp()
   via _HELP_ROUTES (longest-prefix match) plus the show-page ?tab= special
   case. When you add or meaningfully change a page, UPDATE ITS ENTRY —
   inaccurate help is worse than none. Keep each entry to a short intro plus
   4–9 bullets of the controls people actually look for. */
const _HELP_UL = 'padding-left:18px;margin:8px 0';
const _HELP_PAGES = {
  home: {
    title: 'Timeline — Day Timeline',
    html: `
      <p><strong>All the work of one day</strong>: one lane for each show or event, on one time axis.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Lane header</strong>: the show (click to open it), the venue, Day n, badges, the PM of the day (put the pointer on the name to see the phone and e-mail) and ▶ performance times. Orange is a show. Teal is an event.</li>
        <li><strong>Schedule</strong> blocks are the production schedule. A filled block is the row at a performance time. <strong>Crew</strong> bars are labor requests. A hatched area is lunch. A dashed bar has no SCHED ✓ mark. Click a block to open it.</li>
        <li>Items from the day before that continue into this day are at the top. The lane header counts the rows that have no usable time.</li>
        <li><strong>Overhead &amp; Project Crew</strong> has a different lane. The page hides this lane when you select a venue.</li>
        <li>Use <strong>‹ Today ›</strong> or the date picker to change the day. You can share a link that has <code>?date=</code>. Venue chips filter the lanes. <strong>All / Schedule / Crew</strong> selects the items that the page shows. <strong>− / +</strong> zooms. This device keeps these settings.</li>
        <li>When you scroll down, a lane with no more work folds into a narrow rail at the right. Click a rail to go back to that lane.</li>
        <li>The red <strong>NOW</strong> line shows the time at this moment. The page updates automatically and goes to the next day at 06:00.</li>
      </ul>
    `
  },
  shows: {
    title: 'Shows — Show Board',
    html: `
      <p><strong>The show board.</strong> Each active show is a card, in one column for each venue. Shows with no venue are in <em>Unassigned</em>. Click a card to open the show. The day timeline is on <strong>Timeline</strong>. Only the shows that you are the PM of are on <strong>My Shows</strong>.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Active / Archived</strong> tabs below the title show the counts. <strong>Archived</strong> opens the archive page. That page has a search, dates, a venue filter and Restore.</li>
        <li><strong>Happening Today</strong> shows the shows that have work today. Click a card to open its schedule.</li>
        <li><strong>New Show</strong> makes a show from only a name. You add the dates, the venue and all other data on its Advance Sheet. Read-only accounts cannot make shows.</li>
        <li><strong>Search</strong> box: filters the cards by show name or venue while you type. If no card agrees with the words, <strong>Search the archive →</strong> finds the same words in archived shows. <strong>Search everything →</strong> opens the full Search page (PMs, editors, #tags and text in shows).</li>
        <li><strong>Date pickers</strong>: show only the cards with a show date in the range.</li>
        <li><strong>Venue pills</strong>: initially, the board shows all venues (<strong>All venues</strong> is lit). Click a venue to show <em>only</em> that venue. Click more venues to add them. Click a lit venue to remove it. Click <strong>All venues</strong> to reset.</li>
        <li><strong>Layout</strong>: <em>Columns (scroll)</em> side by side or <em>Stacked (top→bottom)</em>, with <em>Normal</em> or <em>Slim</em> cards. Your account keeps this setting. The mobile site always stacks the cards.</li>
        <li>Card edges: orange is a show, teal is an event, slate is a show with dates before today. A dashed edge is a test show. A show with many performances lists each date and time.</li>
      </ul>
      <p>A show stays on the board after its last date with a <strong>PAST</strong> badge. The last date is the last performance or the load-out, the one that is after the other. Put the pointer on the badge to see the day that the show goes to the archive. The show archives automatically after a set number of days. The usual value is 3. Admins change it in Settings → Shows. Other card badges: <strong>EVENT</strong> (event mode), <strong>TEST</strong> (not in reports), and the Prism status tag of the show.</p>
    `
  },
  new_show: {
    title: 'New Show',
    html: `
      <p>Only the <strong>show name</strong> is necessary here. <strong>Create Show →</strong> opens the Advance Sheet of the new show. Enter all other data there: engagement dates, show dates &amp; times, venue and contacts. <strong>Cancel</strong> goes back to the Shows board.</p>
      <p>Read-only accounts cannot make shows. Schedulers can also make a show in a short time from the Labor Scheduler (<strong>+ Add show</strong>).</p>
    `
  },
  show_advance: {
    title: 'Show — Advance Sheet',
    html: `
      <p>All the data before the show in one place. <strong>The page saves your changes automatically</strong> a short time after you stop typing. <strong>Save</strong>, Ctrl+S / Cmd+S and 💾 <em>Save Advance</em> (at the bottom of the Sections rail) save immediately. The changes of other users merge into the page live, and the field flashes. A name chip with typing dots shows the field that a different user is in. The header shows the other users who have the show open, and <em>Last saved by</em>.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Header buttons</strong> (on all tabs):
          <ul style="${_HELP_UL}">
            <li><strong>History</strong>: the saved versions of the Advance Sheet, Production Schedule or Post-Show Notes. It opens on the tab that you are on. You can change the tab at the top. Each version shows who saved it, when, and a summary. <strong>Changes ▾</strong> shows each change accurately. <strong>View</strong> shows that version. <strong>Restore…</strong> shows a preview of the restore before you give approval. The page puts small additions from one person into one version. The page keeps the last 100 versions.</li>
            <li><strong>Audit log</strong> (admins): each recorded change to this show, who made it, when, and the previous and new values.</li>
            <li><strong>Show Mode / Event Mode</strong>: changes the show to an event. An event has a teal accent and an EVENT badge on the Timeline and the Shows board. Contacts that get only show e-mails (or only event e-mails) follow this setting.</li>
            <li><strong>Mark as test</strong> (admins and staff): marks a test or demo show. The show gets a TEST badge, is not in reports, and does not send emails. The Timeline and Search hide it, if you do not include test shows. <strong>Unmark test</strong> removes the mark.</li>
            <li><strong>Mark as cancelled</strong> (archived shows, admins and staff): the show did not occur. The show gets a CANCELLED badge and is not in reports, asset availability or the Timeline. If you archive a show before its show date, the app marks it as canceled automatically. If the show did occur, click <strong>Unmark cancelled</strong>. A restore of the show removes the mark. You can also do this in Settings → Shows.</li>
            <li><strong>AI Extract</strong> (when an admin turned on AI): upload a rider or tech spec, or select an attached file. Examine the values that the AI finds, and apply the values that you want.</li>
          </ul></li>
        <li><strong>Engagement</strong>: the <strong>First Call</strong> to <strong>Final Out</strong> dates. This is all the time in the venue, from the first billed call to the end of load-out. Set it first. It sets the day lists of the schedule and labor, and the asset rental price (weekly rate at 7 or more days). If you do not set it, the app uses the first and last show dates.</li>
        <li><strong>Show Dates &amp; Times</strong>: <strong>+ Add Show Time</strong> adds one row for each performance (24-hour time). A second show on the same day has a different row. Each row has <strong>Edit</strong> and <strong>×</strong>. Each performance must be in the engagement.</li>
        <li><strong>Sections</strong>: you set them up in Settings → Form Fields. Click the heading of a section to fold or open it. This browser keeps that setting. A section that has data opens automatically. On a desktop, the <strong>Sections</strong> rail at the right edge goes to a section. Notes boxes open from their <strong>▸ label</strong>.</li>
        <li><strong>Field types</strong>:
          <ul style="${_HELP_UL}">
            <li>Yes / No: a dropdown or a NO–YES slider.</li>
            <li>Checklists: you can tick more than one item.</li>
            <li>Contact pickers: from Settings → Contacts.</li>
            <li><strong>Performance Company</strong>: select one, or <strong>+ Add new…</strong>.</li>
            <li>Gray instruction blocks: read-only, on the screen only.</li>
            <li><strong>File fields</strong>: <strong>⤴ Upload file</strong>. The app adds PDFs, images and Word files to the end of the Advance PDF.</li>
            <li><strong>PDF forms</strong>: <strong>Fill out form →</strong> opens the form in a dialog. The status is <em>Not started / Draft saved / Filled</em>. <strong>Download filled PDF</strong> gives the completed form.</li>
          </ul></li>
        <li>Some fields and dropdown items show only when a different field has a specified value. Each field has a "When to show this field" setting in Settings → Form Fields. An admin selects the field, the comparison and the answer from lists. A condition can have more than one rule: all of them or any of them must be true.</li>
        <li><strong>Piano Tuning</strong> panel: the form sets its position. The usual position is below Backline.
          <ul style="${_HELP_UL}">
            <li><strong>+ Request Tuning</strong> sends a request to the piano tuning manager. Give the piano (from the Piano category of the Asset Manager, and if you want, the unit / S/N), the date and time, and notes.</li>
            <li>If the piano is not on the Assets tab, the request adds it there.</li>
            <li><em>⚠ not on Assets tab</em>: click <strong>Add to Assets</strong>. <em>⚠ unit not pinned</em>: click <strong>Pin unit</strong>.</li>
            <li>You can edit or cancel the request until the manager starts work on it. After that, <strong>Request cancellation</strong> tells the manager to cancel it with the vendor. <strong>Withdraw</strong> removes your cancellation request.</li>
            <li>When the manager sets the tuning time, a read-only 🎹 row shows on the Production Schedule.</li>
            <li>The cost shows on the Assets tab as a show expense. The invoices include it only if the piano tuning manager ticks <strong>Bill on the show's invoices</strong>.</li>
            <li>Managers get an <strong>External Services →</strong> link.</li>
          </ul></li>
        <li><strong>Fire Watch</strong> panel: the form sets its position. The usual position is in Special Elements. Each show has one fire watch: one form, one permit and a list of times.
          <ul style="${_HELP_UL}">
            <li><strong>+ Request Fire Watch</strong>: give the types of effect, the room, the times and notes. The app fills the times of the performances, and of the schedule rows that name an effect. Examine them, and add or remove times as necessary. The dialog shows the cost.</li>
            <li><strong>Copy a day to more dates</strong> makes the same times on a range of dates. It can skip the dark days.</li>
            <li>The cost is one special effects permit plus the times. The dialog shows how the app calculates the cost of the times. The permit costs more if the first date is near. If you change the first date to a new date, the notice starts again on that day.</li>
            <li>Each time goes on the Production Schedule immediately, as a read-only row with a red border. The Notes of the row give the effect.</li>
            <li><strong>Schedule PDF</strong> is the page for the fire inspectors, with each date and time.</li>
            <li>The panel shows a warning when a performance has no fire watch time, or when a time is not in the show dates.</li>
            <li>You can edit or cancel the request until the manager prepares it. After that, <strong>Request cancellation</strong> tells the manager to cancel it. <strong>Withdraw</strong> removes your cancellation request.</li>
          </ul></li>
        <li><strong>#tags</strong>: in a text or notes box, type <code>#</code> and a word. The word can have letters, digits, <code>_</code> and <code>-</code>, for example <code>#pyro</code> or <code>#load-in</code>. Tags work in these boxes: Advance fields, schedule rows, Venue &amp; Tech info, labor notes, Post Show notes and labor request notes. They also work in comments, Assets line notes, external rental descriptions, piano tuning notes and file descriptions. Chips that you can click show below the box. The <strong>Tags</strong> line below the show name lists all tags in the show. A chip opens the page of the tag, with all shows that use it.</li>
      </ul>
      <p>Read-only accounts get a <strong>VIEW ONLY</strong> badge. They can read all tabs but cannot change the fields. They can scroll, select and copy text, and a multi-select list opens. The page hides the edit buttons (Save, Show Mode, + Add…, ×, Restore…, Post, comment Edit, Email, + Attach File). History, the Export buttons and PDF downloads continue to operate.</p>
    `
  },
  show_schedule: {
    title: 'Show — Production Schedule',
    html: `
      <p>The day-of-show schedule, the venue and tech data, and the contacts. The page saves your changes automatically. The changes of other users merge in live, cell by cell. A cell that you type in keeps your change.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Venue &amp; Tech Info</strong>: WiFi, parking, security and equivalent fields. Fields with the "From Advance Sheet" mark are read-only copies. Edit them on the Advance tab.</li>
        <li><strong>Day tabs</strong> (<strong>DAY 1 · 10/31</strong> …): one schedule for each calendar date of the engagement and performances. A <strong>⚠ OFF-DATE</strong> tab holds rows with a date that is not one of the show days at this time. The app keeps these rows but does not print them. Copy them to a correct day (Tools → Copy from day) or delete them.</li>
        <li><strong>Day PM</strong>: the bar below the heading of each dated day selects the production manager for that day. Blank means the PM of the show from the Advance Sheet. The bar shows the title, phone and e-mail of the PM. If that PM is not the show PM, the bar shows <em>covering</em>.
          <ul style="${_HELP_UL}">
            <li>It is the same setting as Day PM on the Labor Requests tab. A change to one changes the other.</li>
            <li>It saves immediately when you select a PM, and updates live for all users.</li>
            <li>It prints on the Production Schedule PDF and the Security Sign-In Sheet.</li>
            <li>Read-only users can see it but cannot change it.</li>
          </ul></li>
        <li>Schedule rows: Start / End / Description / Notes.
          <ul style="${_HELP_UL}">
            <li>When you go out of the cell, times change to 24-hour times (<code>4pm</code> → <code>16:00</code>). A change to a Start sorts the day again.</li>
            <li>For a time after midnight on the same show day, type <code>1+00:30</code>. You can also type <code>+0030</code> or <code>24:30</code>. The PDF prints it with the next date, for example <code>11/2 00:30</code>.</li>
            <li>Drag the ⠿ handle to change the sequence. Click × to delete a row. Click <strong>+ Add Row</strong> (in the day header and below the table) to add a row at the end.</li>
            <li>The ○ at the end of a row highlights the row. Select yellow, pink, green or blue, or ⃠ to remove the highlight. The highlight also prints on the schedule PDF.</li>
            <li>🎹 rows come from Piano Tuning and are read-only here.</li>
            <li>Rows with a red border and a <strong>FIRE WATCH</strong> label come from the Fire Watch panel on the Advance tab. They are read-only here. The schedule PDF also shows the red border.</li>
            <li>If you remove all rows from a schedule that had rows, the page tells you to make sure first.</li>
          </ul></li>
        <li><strong>Tools ▾ above the day tabs</strong>: <strong>Import from another show…</strong> copies the schedule of a different show onto the days that you select. You can add to the rows or replace them. <strong>Save day as template…</strong> is for admins and content admins. <strong>History</strong> shows all saved versions and the changes.</li>
        <li><strong>Tools ▾ in the header of each day</strong>:
          <ul style="${_HELP_UL}">
            <li><strong>Templates ▸</strong>: put the pointer on it or click it to see the list. Select a template to add a prepared schedule. If the day has rows, you can replace them or merge. You make templates in Settings → Form Fields → Day Templates, or save a day here as a template.</li>
            <li><strong>Copy from day</strong>: replaces the rows of this day with a copy of the rows of a different day. Piano tuning and fire watch rows do not change.</li>
            <li><strong>Pull show time(s)</strong>: adds a SHOW START row for each performance on that date. This shows only on days that have performance times.</li>
            <li><strong>Sort by time</strong>: puts the rows in the sequence of their start times. A change to a START also sorts the rows.</li>
          </ul></li>
        <li>You can also use the menus with the keyboard. Enter or ↓ opens a menu. ↑/↓ move. Esc closes. Read-only accounts do not get the Tools menus. History stays in the header.</li>
        <li><strong>Dark day — omit from print</strong> (shows with more than one day): the printed schedule does not include that day. The other days keep their Day numbers.</li>
        <li><strong>Show Contacts</strong>: the artist and tour contact fields, the dpc contacts and the <strong>Security Email</strong> field that you can edit. The artist fields are the Schedule Fields in Settings → Form Fields with "Render in the Show Contacts section". The dpc contacts are read-only, from the Advance Sheet.</li>
      </ul>
    `
  },
  show_staffing: {
    title: 'Show — Labor Requests',
    html: `
      <p>Request crew for each day. The page saves each row when you edit it.</p>
      <ul style="${_HELP_UL}">
        <li><strong>+ Add Day</strong>: each day block has these items:
          <ul style="${_HELP_UL}">
            <li>A date. A change to the date moves all rows of the day.</li>
            <li>A <strong>Day PM</strong>: the covering PM for that date only, from the Production contacts. It is the same setting as the Day PM bar on the Production Schedule. It prints on the schedule PDF and the security sign-in sheet, and shows on the Labor Scheduler and Labor Overview.</li>
            <li>Day notes. They show on the scheduler and on the Labor Overview.</li>
            <li><strong>+ Add Line</strong> and a <strong>Tools ▾</strong> menu in the header.</li>
          </ul></li>
        <li>The <strong>Tools ▾</strong> menu of a day:
          <ul style="${_HELP_UL}">
            <li><strong>Apply preset</strong>: adds the positions of a preset to the day. You set up presets in Settings → Job Positions. The day keeps its rows.</li>
            <li><strong>Clone to…</strong>: copies the rows of the day (position, times, requested technician) to a different date.</li>
            <li><strong>Sort by call time</strong>: puts the requests of the day in the sequence of their In times, with blank times last. The sequence is saved for all users.</li>
            <li><strong>Delete Day</strong>: deletes the day and all its requests. The page tells you to make sure first.</li>
          </ul></li>
        <li>Rows go from left to right in the sequence of a shift: Position, In, Lunch 1 (start above end), Lunch 2 (start above end), Out, Requested Tech. For Requested Tech, select <em>— Any technician —</em> or a name. Technicians who are qualified for the position are at the top of the list. × deletes a row. <strong>SCHED and Scheduled Tech are read-only here.</strong> The Labor Scheduler sets them.</li>
        <li>The small <strong>#number</strong> below the Position of a line is the number of that line. The Audit Log uses this number (<em>Labor request #123</em>). Admins can click it to see all changes to that line.</li>
        <li><strong>Quick Fill</strong>: enter the times one time. Tick the checkboxes of the rows. The header box ticks all rows of a day. Then click <strong>Apply to Selected</strong>, or click <strong>Apply to All</strong> for all rows.</li>
        <li><strong>Show Labor Notes</strong>: schedulers can see these notes, and they show on the Labor Overview. The box saves when you go out of it.</li>
        <li><strong>Per-Crew Billable Extras</strong> (only if extras are set up): select extras, for example parking. If you want, put them into the hourly rate. These are the same settings as on the Post Show tab.</li>
        <li><strong>Estimated Labor Cost</strong>:
          <ul style="${_HELP_UL}">
            <li>It gives a price for each requested line. The price shows <em>est.</em> until a technician is scheduled. Then it uses the rate of that technician.</li>
            <li>It shows day subtotals, the total, <strong>Estimate PDF</strong> and <strong>↻</strong> (update).</li>
            <li>Overtime is more than 40 h for each technician in a Monday–Sunday week. Overtime bills at 1.5×.</li>
            <li>The lunch and break times on a row are not paid. The estimate removes them from the hours and shows them in the Breaks column of the estimate PDFs.</li>
          </ul></li>
      </ul>
    `
  },
  show_assets: {
    title: 'Show — Assets',
    html: `
      <p>Asset rentals and external rentals for this show.</p>
      <ul style="${_HELP_UL}">
        <li><strong>+ Add Asset</strong>: opens the catalog with the <strong>search box at the top</strong>. Type a name, model, manufacturer or category to get a list of the best results. Use <strong>↑</strong> <strong>↓</strong> to move and <strong>Enter</strong> to add. <strong>Esc</strong> clears the box. Push <strong>Esc</strong> again to close.</li>
        <li><strong>Browse</strong>: if the search box is empty, click through <strong>Categories → Groups → Items</strong>, the same as in the Asset Manager. On a phone, you see one list at a time with a back button. Items that are not in a group are in <em>Individual items</em>. Systems and packages are in <em>Systems &amp; Packages</em>. The dialog keeps the last category and group that you used.</li>
        <li><strong>Details</strong>: when you select an item, the dialog shows:
          <ul style="${_HELP_UL}">
            <li>the photo, manufacturer · model and storage location</li>
            <li>the rate for this show (the Performance Company rate, if there is one)</li>
            <li>the live availability for the rental period of the show (load-in → load-out)</li>
            <li>the units (S/N) and the kits that include the item.</li>
          </ul>
          A system or package lists its parts and how many of the kit are available. <strong>Add to show…</strong> opens the add step. You can also double-click, push <strong>Enter</strong>, or click <strong>+</strong> on the row. In the add step, you can pin a unit, and you set the quantity and rental dates. The app does not let you overbook.</li>
        <li>The asset manager hides some assets from this picker. If you cannot find an item, tell the asset manager.</li>
        <li><strong>Unit price is read-only here.</strong> It comes from the rate card. Only the Approvals portal can change it for one show.</li>
        <li><strong>Company rates</strong>: if the <em>Performance Company</em> of the show (Advance Sheet) has special rates in the Asset Manager, the app uses them. The line shows a <strong>COMPANY RATE</strong> tag. If you change the company after this, a banner shows <strong>Re-price</strong> for the lines with the previous company price. Prices that an approver set by hand do not change.</li>
        <li><strong>On the list</strong> (users who can edit the show):
          <ul style="${_HELP_UL}">
            <li>Change <strong>Qty</strong> or the <strong>rental dates</strong> on the line. A line pinned to one unit stays at 1. The dates must be in First Call → Final Out. The app calculates the price again for the new length and does a new availability check.</li>
            <li><strong>Hide</strong>: the line does not show on the PDFs, invoices and the Approvals page. Only admins can see it here, with a HIDDEN tag. <strong>Show</strong> puts it back.</li>
            <li><strong>✕</strong> removes the line.</li>
            <li>Tags on a line: <strong>UNIT …</strong> (pinned to that S/N), <strong>COMPANY RATE</strong>, <strong>⚠ OVERBOOKED</strong>.</li>
          </ul></li>
        <li><strong>+ External Rental</strong>: a description, a cost and, if you want, a rental PDF. <strong>✎</strong> edits a rental. <strong>✕</strong> removes it. <strong>View PDF</strong> opens its file. A <em>🎹 Piano Tuning</em> line is the tuning charge. The piano tuning manager sets it, and asset approval does not include it. A <em>Fire Watch</em> line is the same: the fire watch manager sets it.</li>
        <li>The <strong>approval badge</strong> shows <em>⚠ AWAITING APPROVAL</em> or <em>✓ APPROVED</em> (with who and when). A change to the assets resets the approval.</li>
        <li>The header has the <strong>Asset Estimate PDF</strong> button and a total (assets + external rentals). Read-only accounts can see the list but cannot change it.</li>
      </ul>
    `
  },
  show_security: {
    title: 'Show — Sign-In Sheet',
    html: `
      <p>The printed sheet for the security desk on the day of the show.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Bulk Add Names</strong>: paste the personnel list from an e-mail and click <strong>Add Pasted Names</strong>. Put one name on each line, or use commas or semicolons between names. You can also use <strong>Import CSV file…</strong> with a <em>Name</em> column, or <em>First</em> + <em>Last</em> columns. The names go into the list below. The page does not save them at this time.</li>
        <li><strong>Personnel</strong>: edit a name on the line. × removes a name. <strong>+ Add Row</strong> adds a name. <strong>Clear All</strong> removes all names. <strong>Save</strong> keeps the list (500 names maximum). <em>Save *</em> and an "Unsaved changes" note show that the screen is different from the saved list. If a different user saved the list after you opened it, the app applies only your additions and removals.</li>
        <li><strong>Export PDF</strong>: prints the <em>saved</em> names, with blank Signature / Time In columns and rows for persons without a name on the list. It uses the paperwork colors and logo of this venue. If you have changes that are not saved, it tells you. The Export &amp; Files tab has the same button.</li>
        <li>For a show or event with <strong>more than one day</strong>, the sheet prints one initials column for each day. The days come from load-in → load-out and the performance dates. If there are too many days, the columns continue in a second table.</li>
        <li><strong>Production contact for security</strong> (read-only): the production manager for the day, with phone and e-mail. It prints at the top of the sheet. Thus the desk knows who to telephone. It is the PM of the show, or the covering PM of a day. Set the covering PM with <strong>Day PM</strong> on the Production Schedule or Labor Requests tab. A sheet for more than one day lists each group of days with its PM. The column of a covered day shows the name of the covering PM.</li>
      </ul>
    `
  },
  show_postnotes: {
    title: 'Show — Post Show',
    html: `
      <p>The notes and the settlement after the show. The page saves the notes automatically, and the changes of other users merge in live. <strong>History</strong> in the header keeps their versions.</p>
      <ul style="${_HELP_UL}">
        <li>Production Manager (read-only, from the Advance Sheet), Crew Called, Cast / Crew counts and four notes areas: Show Notes — Tour/Client, House, Equipment / Maintenance Issues, Miscellaneous.</li>
        <li><strong>Sound Levels (Spot)</strong> (when an admin turned on the Spot module): the dB levels for each performance. The app gets them from the sound sensors of the venue automatically after each show. You see Leq, Max and L10/L50/L90 for each sensor, and a <strong>Spot PDF</strong> in Export &amp; Files. <strong>Pull now</strong> / <strong>Re-pull</strong> gets them again.</li>
        <li><strong>Per-Crew Billable Extras</strong> (only if extras are set up): tick the crew charges for this show, for example parking. <strong>Fold extras into the hourly rate</strong> hides those lines and divides each charge across the worked hours. This applies here and on the Final Invoice. The Labor Requests tab estimate uses the same settings.</li>
        <li><strong>Settle Now</strong>: the app copies nothing from the labor schedule until a person clicks it. Usually you do this after the show. Thus the settlement always starts from the <em>last</em> schedule. Each scheduled line comes with its position, technician and times. Until then, the Final Invoice bills no labor and tells this.</li>
        <li><strong>Actual Labor (Billing)</strong>: edit the work that occurred: In, Lunch 1, Lunch 2, Out (left to right, the same as a shift). The app calculates the hours, rate and cost again, and shows overtime separately.
          <ul style="${_HELP_UL}">
            <li><strong>Worked by</strong> records the technician who did the work on each line. It is a record only. It does not print on paperwork and does not change the rate. But overtime (40 h for each technician in a week) follows it.</li>
            <li><strong>Changes here go on the invoice to the client. They do not change the labor schedule.</strong></li>
          </ul></li>
        <li>The small <strong>#number</strong> below the Position of a line is the number of that line. The Audit Log uses this number (<em>Settlement line #123</em>). Admins can click it to see all changes to that line.</li>
        <li><strong>Re-sync from Schedule</strong> (after the settlement): adds the lines that were scheduled after the settlement. It keeps your changes. It does not add a line that you removed here, unless the scheduler changes that shift.</li>
        <li><strong>+ Add Line</strong> adds more crew.</li>
        <li><strong>+ Add Hours</strong>: bill hours of work that are not on the schedule, for example preparation work some weeks before. Select the technician and position. The app finds the rate automatically. Enter the hours and a <strong>justification</strong> (necessary). Added hours always bill at straight time and do not count in the 40 h overtime week.</li>
        <li>The header has the <strong>Final Invoice PDF</strong>, <strong>Export PDF</strong> (post-show report) and <strong>Email</strong> buttons. Email sends the post-show report to its recipients.</li>
        <li><strong>Production Schedule (Reference)</strong>: a read-only copy of the schedule, folded at the bottom. Click it to open it.</li>
      </ul>
    `
  },
  show_comments: {
    title: 'Show — Comments',
    html: `
      <p>Team discussion for this show, with the first comment at the top. The tab shows the number of comments.</p>
      <ul style="${_HELP_UL}">
        <li>Type in the box and click <strong>Post</strong> (2,000 characters maximum). Read-only accounts can read comments but cannot post.</li>
        <li>A comment with the tag <strong>✉ message to …</strong> came from a message in the inbox. That conversation is set to also post to the comments of this show. Replies in that conversation also show here. A comment that you type here does not go back into the conversation.</li>
        <li>Type <strong>@</strong> and a name to get a list of users. The comment shows the @name in color, and that person gets a notification in the inbox. If they do not read it, they also get an e-mail, unless they turned that off in My Account.</li>
        <li>A <strong>#tag</strong> in a comment is a link to the page of that tag (all shows that use it). Web addresses stay plain text.</li>
        <li>You can edit (✏) and delete (×) your comments. An edited comment shows <em>(edited)</em>. A delete does not remove the comment for all time.</li>
        <li>Admins can edit or delete the comment of any user. They can see deleted comments (with a line through them) with <strong>Restore</strong>. They can open the edit <strong>History</strong> of a comment to put back an earlier version.</li>
      </ul>
    `
  },
  show_export: {
    title: 'Show — Export & Files',
    html: `
      <p>PDF exports, their history and attached files.</p>
      <ul style="${_HELP_UL}">
        <li>Export cards:
          <ul style="${_HELP_UL}">
            <li><strong>Advance Sheet</strong>, <strong>Production Schedule</strong> and <strong>Post-Show Report</strong>: each has <strong>Export → vN</strong> and an <strong>Email</strong> button. Email sends the PDF to the recipients set for that PDF in Settings → Contacts.</li>
            <li><strong>Final Invoice</strong>: shows a warning if the labor of the show is not settled at this time.</li>
            <li><strong>Security Sign-In Sheet</strong> (when that module is on): <strong>Export PDF</strong>, and <strong>Edit Names</strong> opens the Sign-In Sheet tab.</li>
            <li><strong>Pre-Show Estimate</strong>: a labor + assets quote.</li>
          </ul></li>
        <li><strong>Versions</strong>: if nothing changed, a new export gives the same version. A change makes the next version number. The <em>vN</em> badge on the tab shows the highest Advance / Schedule version.</li>
        <li><strong>Production schedule</strong>: <strong>View draft</strong> opens the schedule as it is at this time, with a DRAFT mark and no version number. <strong>Issue</strong> makes the next version. If nothing changed, it keeps the latest version. <strong>Download</strong> opens the latest issued version. Read-only accounts and document viewers see this version. The app also issues the schedule automatically before the show (Settings → Shows).</li>
        <li>The Production Schedule PDF knows its pages. If a day puts 4 rows or fewer onto the next page, the PDF makes the day smaller, one step at a time. Thus the day stays on one page. If the day continues across two pages after that, the PDF moves all of the day to the next page, if the day fits there. The PDF does not cut a row into two parts at a page break.</li>
        <li>The Production Schedule PDF prints a <strong>Covering PM</strong> line (name, phone and e-mail) only on days with a covering PM who is not the show PM. The show PM is in the header of the PDF. Content admins can hide that line or change its label in Settings → PDF Designer (Production Schedule → "Covering PM (per day)").</li>
        <li><strong>Export History</strong>: the last 10 exports (type, version, who, when). <strong>Download</strong> gets that stored PDF again.</li>
        <li><strong>Attachments</strong>: click <strong>+ Attach File</strong> or drag a file onto the drop zone. A progress bar shows the upload. The list shows the size, the person who uploaded it and the date of each file. Files from an Advance file field show <em>↳ field</em>. All users who can edit the show can remove a file (<strong>×</strong>). The app archives the file and does not delete it. An admin can restore it (Settings → Settings → Files). Admins can also move a file to a different show (<strong>⇄</strong>).</li>
        <li><strong>Advance Read By</strong>: read receipts. They show who opened the advance, and which version.</li>
      </ul>
    `
  },
  manage_shows: {
    title: 'Manage Shows',
    html: `
      <p>All shows, active and archived, in one table (Settings → <strong>Shows</strong>, for staff and admins). The header counts the active and archived shows.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Search</strong> (name / venue / year) and a <strong>status filter</strong> (All / Active / Archived).</li>
        <li>Each row shows the show name, the venue, the date(s), the number of performances, the status and the person who made the show. Click the name to open the show. <strong>TEST</strong> marks a test or demo show.</li>
        <li><strong>Archive</strong> removes a show from the <strong>Shows</strong> board. It deletes nothing. <strong>Restore</strong> puts the show back. Archived shows are also in Shows → <strong>Archived</strong>.</li>
        <li><strong>Auto-archive shows … days after their last date</strong>: shows archive automatically that number of days after their last performance or load-out. The usual value is 3. 0 is the day after. Until then, the board shows <strong>PAST</strong> with the archive day. Only admins can change the number. A restored show gets the same number of days again, from the day of the restore.</li>
      </ul>
    `
  },
  merge_shows: {
    title: 'Merge Duplicate Shows',
    html: `
      <p>Merge a duplicate show that a person made by mistake into the correct show (admin only).</p>
      <ul style="${_HELP_UL}">
        <li>Select the show to <strong>KEEP</strong> (it stays) and the <strong>DUPLICATE</strong> (the app moves its data, then deletes it). The lists include archived shows.</li>
        <li>The preview shows <strong>the data that moves to the show that you keep</strong>, with a count for each show. This data is labor, post-show labor, assets, external rentals, performances, comments and files. It also shows the <strong>advance fields</strong>. The duplicate fills the blank fields of the show that you keep. If the two shows have a value, the value of the show that you keep stays.</li>
        <li>Labor keeps its date. Thus a second day becomes a different day block. The merge does not change the Labor Scheduler.</li>
        <li>Type <strong>MERGE</strong> and click <strong>Merge &amp; Delete Duplicate</strong>. The app deletes the duplicate for all time and opens the show that you keep.</li>
      </ul>
    `
  },
  labor_overview: {
    title: 'Labor Overview',
    html: `
      <p>A <strong>read-only</strong> list of seven days of scheduled labor. It shows show crews and overhead and project crews together, with one card for each day.</p>
      <ul style="${_HELP_UL}">
        <li><strong>The page opens on today</strong> and shows the next 7 days. If a shift from yesterday continues after midnight, the page starts on yesterday. The day with the <strong>TODAY</strong> mark has an orange outline.</li>
        <li><strong>← Prev Week / Next Week →</strong> go 7 days back or forward. <strong>Today</strong> goes back to the start. <strong>Jump to</strong> shows the Monday–Sunday week of the date that you select, immediately. <strong>Edit in Scheduler →</strong> (schedulers) opens the same 7 days in the Labor Scheduler.</li>
        <li>Each day lists these items: Show or Project, Venue / Client, Role, Call, Meal 1 and Meal 2 (start and end), Wrap, Tech Name and PM / Contact. If no technician is scheduled, Tech Name shows <em>unassigned</em>. A day with no labor shows <em>No labor scheduled</em>.</li>
        <li>Click a show name to open its Labor Requests tab. Click a project name to open Overhead &amp; Project Crew.</li>
        <li>Overhead rows have an <strong>OH</strong> badge. Training shifts have a blue <strong>Training</strong> badge. A <strong>day</strong> badge adjacent to a PM shows a covering PM (Day PM) for that date only.</li>
        <li>The labor notes of the show and the notes of the day show as highlighted rows above its crew lines.</li>
        <li>Document viewers can see this page only if their account lets them. For them, the names are not links.</li>
      </ul>
    `
  },
  labor_scheduler: {
    title: 'Labor Scheduler',
    html: `
      <p>Put technicians on each requested shift (schedulers, staff and admins). The page shows all labor requests in the date range, grouped by show and then by day.</p>
      <ul style="${_HELP_UL}">
        <li>Select a <strong>From / To</strong> range. The page loads when you set the two dates. The range stays in the page address, thus a bookmark or a reload keeps it. You can also use <strong>← Prev Week / This Week / Next Week →</strong> (Monday–Sunday).</li>
        <li>Each line has:
          <ul style="${_HELP_UL}">
            <li><strong>SCHED ✓</strong>: the line counts as staffed.</li>
            <li><strong>TRAINING</strong>: one more person who learns from the technician. This person does not replace the staffed technician.</li>
            <li>Position, In, Lunch 1 and Lunch 2 (start <strong>S</strong> above end <strong>E</strong>) and Out.</li>
            <li><strong>TECH</strong>: the name that the PM requested (<strong>REQ</strong>, read-only) above the <strong>SCHED</strong> picker. The picker lists the <em>Qualified</em> technicians for the position first, then <em>Others</em>.</li>
            <li><strong>×</strong> removes the line.</li>
          </ul></li>
        <li>The small <strong>#number</strong> below the Position of a line is the number of that line. The Audit Log uses this number (<em>Labor request #123</em>, or <em>Overhead labor line #123</em> on OH and project rows). Admins can click it to see all changes to that line.</li>
        <li>The page saves each change immediately. If the save of a line is not successful, <strong>Retry unsaved</strong> shows in the header. It sends again each row that is different from the last saved data. It goes out of view when all saves are successful.</li>
        <li>Show header: PM tag, <strong>Open show →</strong>, <strong>+ Add Day</strong> and the <strong>Show labor notes</strong> box. The show page and the Labor Overview use the same notes.</li>
        <li>Day header: the date (change it to move all lines of the day), <strong>Day PM</strong> (a covering PM for that date, blank is the PM of the show), <strong>day notes</strong> and <strong>+ Add Line</strong>.</li>
        <li><strong>+ Add show</strong>: makes a show in a short time (name, PM, date, time, venue). Thus you can make the schedule before the PM makes the advance.</li>
        <li><strong>+ Add labor to existing show…</strong> adds a show in the range that has no lines at this time.</li>
        <li><strong>Shows without labor</strong> (header) lists all active shows that have no labor requests at this time.</li>
        <li>You also schedule overhead and project groups (<strong>OH / PROJECT</strong>) here. They have a date column, project notes and + Add Line.</li>
        <li>A read-only account sees the page as <strong>VIEW ONLY</strong>. It shows the same lines, technicians, PMs and notes, without the add, save or remove controls.</li>
        <li>On a phone, the grid scrolls to the side.</li>
      </ul>
    `
  },
  labor_no_labor: {
    title: 'Shows Without Labor',
    html: `
      <p>All active shows that have no labor requests and no external labor at this time. Test shows are not in the list. The scheduled no-labor alert e-mail uses the same list. The count at the top shows how many shows must get labor, or <em>All caught up</em>.</p>
      <ul style="${_HELP_UL}">
        <li>Each row shows the show, the date, the time until the show (Today, Tomorrow, in N days, N days ago, No date), the venue, the PM and <strong>Add labor ↗</strong>. Add labor opens the Labor Requests tab of that show in a new browser tab.</li>
        <li>Initially, the list shows shows with dates from today and shows with no date. <strong>Include past shows</strong> / <strong>Hide past shows</strong> changes this.</li>
        <li>The venue picker shows one venue. With <em>All venues</em>, tick venues in <strong>Hide</strong> to remove them from the list.</li>
        <li>A read-only account (<strong>VIEW ONLY</strong>) gets <strong>Open show ↗</strong> in place of Add labor.</li>
        <li><strong>← Labor Scheduler</strong> goes back.</li>
      </ul>
    `
  },
  crew_tracker: {
    title: 'Skill Tracker',
    html: `
      <p>Shows the positions that each technician is qualified for. There is one row for each active technician and one column for each job position, grouped by position category.</p>
      <ul style="${_HELP_UL}">
        <li>Dots: empty is not qualified, half blue is <strong>in training</strong>, filled is <strong>qualified</strong>. In the technician picker of the Labor Scheduler, qualified technicians for that position are at the top.</li>
        <li><strong>✎</strong> adjacent to a name (admins, schedulers and content admins) opens <em>Edit Qualifications</em>. Click a position to go from none → in training → qualified. Each click saves immediately. The <strong>Training notes</strong> box at the bottom saves while you type. A read-only account (<strong>VIEW ONLY</strong>) gets <strong>View</strong>. It shows the same qualifications and training notes, and you cannot change them.</li>
        <li><strong>Find technician…</strong> filters the rows by name. <strong>Sort</strong> (Name A–Z / Name Z–A / By category) changes the sequence. The positions filter shows <em>All positions</em>, <em>Show positions only</em> or <em>Training / classes only</em>. The skill filter (<em>Show all skills</em>) keeps only the technicians who are qualified for one position.</li>
        <li>Training and class columns have a blue tint. They do not show in labor requests or in the scheduler.</li>
        <li><strong>Manage Technicians</strong> / <strong>Manage Positions</strong> open those Settings tabs. This page does not list archived technicians. Refer to Settings → Technicians → <em>Archived technicians</em>.</li>
      </ul>
    `
  },
  archived_technicians: {
    title: 'Archived Technicians',
    html: `
      <p>Technicians who do not work here at this time. The technician list, the Skill Tracker and the scheduling pickers do not show them. But the app keeps their skills, notes and all their shifts, and they continue to show in Reports. To archive a technician, use Settings → Technicians.</p>
      <ul style="${_HELP_UL}">
        <li>Each card shows the pay level, the archive date and the skills (<em>· training</em> is in training). It also shows the number of shows and overhead shifts, the dates of that work and the training notes.</li>
        <li><strong>Search</strong> finds a name or a skill.</li>
        <li><strong>Work history</strong> opens Reports → Labor Lines, filtered to that technician, for all dates. It shows only if the technician worked shifts and you can see labor reports.</li>
        <li><strong>Restore</strong> puts the technician back on the technician list, the Skill Tracker and the pickers.</li>
        <li><strong>Delete</strong> shows only for a technician who did not work a shift. It removes the technician for all time.</li>
        <li>A read-only account (<strong>VIEW ONLY</strong>) sees all cards but no Restore or Delete.</li>
      </ul>
    `
  },
  overhead_crew: {
    title: 'Overhead & Project Crew',
    html: `
      <p>Labor that is not for a show: internal work and projects, billed to a project catalog. The page lists the days with the nearest date first. Set <strong>From / To</strong> to change the range. The page loads when you set the two dates.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Projects</strong>: the shared catalog. Each project has a name, client / department, billing code, color, active mark, description, usual contact and notes. <strong>Archive</strong> removes a project from the pickers. Its earlier days keep their data.</li>
        <li><strong>Recurring Templates</strong>: for example "2× Overhead Tech, Mon–Fri 8–17". A template has a project, position, quantity, times, weekdays and optional start and end dates. <strong>Run Now</strong> applies one template to the From / To range. <strong>Generate from Templates</strong> applies all active templates to that range. A day that has the lines of a template does not get them again. This is also true if you changed those lines or the template.</li>
        <li><strong>+ Add Day</strong> tells you to enter a date. Then select a project (or a new one) for the first <strong>sub-group</strong> of the day. A day header has <strong>+ Sub-group</strong> and <strong>Delete Day</strong>.</li>
        <li>Each sub-group has <strong>↺ Project</strong> (link to a different project), <strong>▾ Quick Fill</strong> (set the same times on all lines), <strong>+ Add Labor Line</strong>, <strong>Change Date</strong> and <strong>×</strong> (delete). It also has a contact and notes. If they are blank, the sub-group uses the values of the project.</li>
        <li>Each line has a position, In, Lunch 1 / Lunch 2 (start <strong>S</strong> above end <strong>E</strong>), Out, hours and the requested technician (<strong>REQ</strong>). The Labor Scheduler sets <strong>✓</strong> and the scheduled technician (<strong>SCHED</strong>). They are read-only here.</li>
        <li><strong>Project Hour Totals</strong>: a summary that you can fold. Range totals follow the From / To filter. Lifetime totals include all days in the records.</li>
        <li>Line, group and day totals (lines / hours / cost) update live while you edit.</li>
        <li>Read-only accounts see the page as <strong>VIEW ONLY</strong>. They can look at the data but cannot change it. In Projects and Recurring Templates, <strong>View</strong> opens each item.</li>
      </ul>
    `
  },
  combined_invoice: {
    title: 'Combined Invoice',
    html: `
      <p>Bill some shows or events on <strong>one</strong> invoice: labor, assets, and attached rental PDFs from other companies.</p>
      <ul style="${_HELP_UL}">
        <li>Tick shows in the <strong>All Shows</strong> table. Search finds the name, company, venue or year. The venue and status filters make the list smaller. The status filter starts on <em>Active</em>. For earlier shows, select <em>Archived</em> or <em>All statuses</em>. The ticked shows show as chips in <strong>Selected Shows</strong>, and you can remove them there. <strong>Clear selection</strong> removes all of them.</li>
        <li><strong>NOT SETTLED</strong> marks a show with labor that is not settled (Post-Show → Settle Now). The invoice bills no labor for that show and shows "Labor not settled yet". <strong>TEST</strong> marks a test or demo show.</li>
        <li><strong>Generate Combined Invoice</strong> opens the PDF in a new browser tab. It shows the shows in date sequence. Each show has its settled labor, internal assets and external costs, and a subtotal. For an internal show, the invoice lists our gear with its value but does not charge it. A piano tuning or a fire watch is included only if its manager ticked Bill on the show's invoices. The PDF has one grand total and adds the rental PDFs from other companies at the end.</li>
      </ul>
    `
  },
  assets_admin: {
    title: 'Asset Manager',
    html: `
      <p>The asset catalog (admins, content admins and Asset Managers). The <strong>Assets</strong> tab has four columns: <strong>Categories → Groups → Types → Details</strong>. The <strong>+ Add</strong> button of each column adds an item in that column. A second tab holds <strong>Systems &amp; Packages</strong>.</p>
      <ul style="${_HELP_UL}">
        <li>Search types, manufacturers and models. The sequence menu sorts by name, unit count or cost.</li>
        <li><strong>Type details</strong>: photo, rate, storage location, units and reserve (spare) count, <strong>Edit Type</strong>, <strong>📅 Calendar</strong> (availability for each day, ‹ Prev / Next › by month) and <em>Part of</em> (the systems and packages that include the type). Below this is the unit list. You can add units (count + optional barcode), search by barcode and sort.</li>
        <li><strong>Edit Type</strong>: name, category, parent group, manufacturer, model, storage location, reserve count and supplier. The settings are:
          <ul style="${_HELP_UL}">
            <li><em>Consumable</em>: billed for each item.</li>
            <li><em>Track by quantity</em>.</li>
            <li><em>Allow unit selection</em>: a PM can pin a specified S/N.</li>
            <li><em>System</em>, <em>Package</em>, <em>Hide from advance picker</em>.</li>
          </ul>
          It also has a photo, a daily and weekly rate, and <strong>Retire This Type…</strong>.</li>
        <li><strong>Company rates</strong> (Edit Type): special day and week rates for a <em>Performance Company</em> (from Settings → Performance Companies). Each rate can have From / Through months. A show with that company gets these rates. The type shows "+ N company rates". The <strong>Company Rates</strong> button in the header lists all of them. You can filter by company and period, search, and <strong>Download CSV</strong>.</li>
        <li><strong>Unit details</strong> (click a unit):
          <ul style="${_HELP_UL}">
            <li><strong>Info</strong>: barcode/serial, condition, year of purchase, purchase value, depreciation years and start date (the value that stays shows), warranty and replacement cost. It also has <strong>Retire Unit</strong>, <strong>Maintenance…</strong> (reason + notes) and <strong>Back in Service</strong>.</li>
            <li><strong>Log</strong>: dated Note / Damage / Service / Usage entries. A completed piano tuning adds a Service entry.</li>
          </ul></li>
        <li><strong>✎ Bulk: Hide from Advance Picker</strong>: tick types, or a full category or group, to hide them from the Add Asset dialog of the show page. Then click <strong>Save</strong>. You can continue to add hidden types from Approvals. The details in that dialog continue to show the parts of a system or package by name. These parts rent as part of the kit.</li>
        <li><strong>⚠ Overbooked</strong> shows when the demand for an item on its busiest day, across all shows, is more than its usable units. It lists those items.</li>
        <li><strong>Systems &amp; Packages</strong>: kits of part types, with a quantity for each part. <strong>+ New</strong> opens the type editor with System ticked. Then click <strong>+ Add</strong> to add parts.</li>
        <li>Header: <strong>Show Retired</strong> (shows retired types and units in the list), <strong>Retired Archive</strong>, <strong>DB Tools</strong>, <strong>Warehouse Locations</strong> (the list of storage locations) and <strong>+ New Category</strong>. You cannot delete types and units. You can only retire them.</li>
        <li>Read-only accounts see a <strong>VIEW ONLY</strong> badge. They can browse all items and export the Company Rates CSV. <strong>View Details</strong> opens a type as read-only. The page hides the add, edit, retire and bulk controls.</li>
      </ul>
    `
  },
  asset_approvals: {
    title: 'Asset Approvals',
    html: `
      <p>The approval list for the asset lists of shows in the near future, by load-in date. The usual period is today + 6 weeks, the same as the sidebar badge.</p>
      <ul style="${_HELP_UL}">
        <li>Change the FROM/TO period and click <strong>Apply</strong>. You can also use the presets (<em>Past 3 weeks</em>, <em>Today + 3 weeks</em>, <em>Today + 6 weeks</em>), or use « Prev / Next » to move by the length of the period. <strong>Hide shows with no requests</strong> removes shows that have no assets at this time.</li>
        <li>Each show card has a status badge (Approved, ⚠ Pending, No requests, Past), the total of the show, <strong>Open show ↗</strong>, <strong>+ Add Asset</strong>, <strong>+ External Rental</strong> (description, cost, optional quote PDF) and <strong>✓ Approve</strong> / <strong>Unapprove</strong>. If the assets change after the approval, the show goes back to Pending.</li>
        <li>You can edit the rental dates and the <strong>unit price for one show</strong> on the line. The dates must be in the engagement of the show (First Call → Final Out). This is the <em>only</em> place where you can change prices.</li>
        <li>↻ puts back the price from the rate card. <strong>×</strong> removes a line.</li>
        <li><strong>+ Add Asset</strong> searches all items, including items hidden from the picker. Then enter the unit, quantity, unit price, dates and notes. If the addition overbooks the item, an <strong>Availability Override</strong> warning shows. Then <strong>Add to Show</strong> tells you to make sure. This page is the only place where you can overbook assets on purpose.</li>
        <li>You can continue to edit shows with dates before today (violet) to correct costs at the last minute.</li>
        <li>Read-only accounts get a <strong>VIEW ONLY</strong> badge. They can read the period, filters, cards, prices, dates, Open show ↗ and quote PDFs. They do not get Approve / Unapprove, + Add Asset, + External Rental, ×, ↻ or the date and price edits.</li>
      </ul>
    `
  },
  reports: {
    title: 'Reports',
    html: `
      <p><strong>One filter bar for all tabs.</strong> The report includes a show if a day of the show is between From and To. Shows that continue after the range are listed above the tab. The figures are for the full show. Venue and Performance Company make the list smaller. Reports do not include test shows. The preset buttons fill the dates. The report starts again when you change a filter, and <strong>Refresh</strong> starts the tab again. <strong>More filters</strong> limits the report to one show, a booked item or category, a job position or a technician (<strong>Clear</strong> resets). You see only the tabs that your permissions let you see.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Overview</strong>: shows by venue, month and status, the money by area (assets, external costs, settled labor, piano tunings, fire watches), and the list of shows in the filter.</li>
        <li><strong>Advance Fields</strong>: select one advance form field and see the answer of each show in the filter. Limit by <strong>Answer</strong> (each answer, with its show count) or <strong>Answer contains</strong>. Select <em>With an answer</em>, <em>All</em> or <em>Not answered</em>, then click <strong>Apply</strong>. For example, Runner = Yes at one venue for a season.</li>
        <li><strong>By Venue</strong>: each show in the filter, in groups by venue, with the earliest show first. It shows the load-in, show dates, load-out, PM, crew, gear lines, issued schedule, advance notes and the latest comments. It opens on the next 60 days. A table shows the days booked for each venue. <em>Detail</em> can hide the notes and comments. The dashboard widget <em>Shows by Venue</em> shows the same data.</li>
        <li><strong>Post-Show Notes</strong>: read the full post-show notes of each show in the filter. The notes are in groups by venue, with the most recent show first. Use <strong>Note type</strong> to see only one type, for example equipment problems. Use <strong>Note contains</strong> to find a word. To find completed shows that have no notes, set <strong>Shows</strong> to <em>Past shows with no notes</em>. Click a show to open its Post-Show tab.</li>
        <li><strong>Performance Companies</strong>: for each company, its shows, how frequently it rented assets, its top items and its costs. Click a row to see all items that it rented and its shows.</li>
        <li><strong>Assets</strong>: for each item type, the number of rentals, unit-days, revenue, last use and utilization. Assets that are not in use are also in the list. Click a row to see the units.</li>
        <li><strong>Assets</strong> also has an <strong>Items</strong> picker: <em>Show only…</em> the items that you tick, or <em>Leave out…</em> the items that you tick.</li>
        <li><strong>Item History</strong>: tick one or more items. A group includes all items in it. If you want, then select some of their units, for example three of your four projectors.
          <ul style="${_HELP_UL}">
            <li><strong>Usage by unit</strong> shows the number of rentals, shows, rental days, utilization (select a From and To date), income and last show of each unit. Units that did not go out show in a lighter color. Bookings without a unit are on a <em>(no unit picked)</em> row.</li>
            <li><strong>Usage by item</strong> compares the items, if you selected more than one.</li>
            <li>Below that is each show that rented them. Click a unit row to see only that unit.</li>
            <li>The detail of an item on the Assets tab also has a link to this tab.</li>
          </ul></li>
        <li><strong>Rental Lines</strong>: all asset lines. Select a category, an item type or the two, and click <strong>Apply</strong>.</li>
        <li><strong>Sound Levels</strong> (when the Spot module is on): each performance that the sound sensors of the venue measured. It shows Leq (the overall level), the peak and its time, L10 / L50 / L90 and the minutes measured.
          <ul style="${_HELP_UL}">
            <li><strong>Flag at</strong> marks performances at or above a level that you type.</li>
            <li><strong>Compare by</strong> groups them by sensor, venue, Performance Company, show, month, day of the week, start hour, or the answers to an advance sheet field.</li>
            <li>To find what louder shows have in common, also use <em>More filters</em>: Had item booked, Job position, Technician.</li>
            <li>The averages use the energy scale. The report does not mix dBA and dBC.</li>
          </ul></li>
        <li><strong>Weekly Summary</strong> (when AI is on): select the week and click <strong>Generate</strong>. A server with the AI model writes a summary of the post-show notes and comments of that week. The AI text is at the top: a headline, a summary, high praise, issues, recommendations and patterns. Below it, each show has its post-show notes and guest comments word for word.
          <ul style="${_HELP_UL}">
            <li>The summary operates in the background. <strong>Open PDF</strong> opens a completed summary and does not start the AI again. <strong>Regenerate</strong> writes it again.</li>
            <li>A <strong>Billed</strong> column and totals show the bill of each show. In-house assets and external rentals show if you can see asset reports. Settled labor shows if you can see labor reports. These are show totals, not only the totals of that week.</li>
            <li>It is a draft from the AI. Compare it with the Post-Show tab of each show.</li>
          </ul></li>
        <li><strong>Labor &amp; Techs</strong>: for each technician, the scheduled, settled, training and overhead shifts and hours. For each position, the requested lines and the filled lines.</li>
        <li><strong>Labor Lines</strong>: each shift, with its scheduled technician. After the settlement, it also shows the settled times and Worked by. Example: Had item = a projector and Position = Video Tech shows who was the video technician.</li>
        <li><strong>Break Exceptions</strong>: settled shifts with a lunch that did not occur, that was shorter or longer than scheduled, that was added, or that moved. The tab shows them by technician, position and show.</li>
        <li><strong>Estimate vs Settlement</strong>: for each settled show, the labor estimate and the labor of the Final Invoice, with the largest increases first.</li>
        <li><strong>Piano Tuning</strong>: tunings and cost by vendor, month, Performance Company, requester and piano.</li>
        <li><strong>PDF</strong> prints the tab with its filters. The detail dialogs also have a PDF button. Click a column heading to sort. Each table has <strong>CSV</strong>. Tables with more than 8 rows have a <strong>Find in table</strong> box. Then the CSV exports only the rows that show. Labor money is always the settlement figure. Thus only settled shows count.</li>
        <li><strong>Saved reports</strong> keep the tab and all its filters with a name.
          <ul style="${_HELP_UL}">
            <li>To save a report, set it up and open <strong>Saved ▾</strong> → <em>Save current view…</em>. Type a name and click <strong>Save</strong>.</li>
            <li>To open it again, select its name in <strong>Saved ▾</strong>. <em>Manage…</em> renames, sends, deletes or adds it to a dashboard.</li>
            <li>The bar below the filters shows the open report. If you change a filter, it shows <em>filters changed</em>. <strong>Update</strong> saves the change.</li>
            <li>A range from a preset button stays relative. <em>This year</em> stays this year next January. Typed dates do not change.</li>
            <li>If a saved filter is not there at this time, the page tells you which filter.</li>
            <li><strong>Send to…</strong> gives each person that you tick a copy and a notification that opens it. The app sends only the tab and filters. Each person sees only the data that their access lets them see. Your changes after the send do not go to their copy.</li>
            <li><strong>Weekly e-mail…</strong> sends the report by e-mail each week. Select the day, the time and the people, then click <strong>Save</strong>. Each person gets their own e-mail with the summary, the first rows and a PDF. It shows only the data that the person has access to. Use a range that moves, for example <em>Next 7 days</em>. <em>Send me a test now</em> sends one e-mail to you only. The e-mail stops when you clear the box or delete the report.</li>
            <li><strong>Add to dashboard…</strong> shows the report as a widget on one of your dashboards (or on a new one). The widget shows summary figures and the first rows. It starts again each time the dashboard opens.</li>
            <li><strong>Rename</strong> and <strong>Delete</strong> change only your copy. You can keep 100. Reports that other users send to you do not count.</li>
          </ul></li>
      </ul>
    `
  },
  assets_retired: {
    title: 'Retired Archive',
    html: `
      <p>A <strong>read-only</strong> archive of retired assets.</p>
      <ul style="${_HELP_UL}">
        <li>Retired item types with all their units. Click View Units to load the unit table.</li>
        <li>Retired units of active types, with their log entries in colors.</li>
        <li>Read-only accounts see the same page with a <strong>VIEW ONLY</strong> badge. Nothing on this page changes data.</li>
      </ul>
    `
  },
  asset_db_tools: {
    title: 'Asset DB Tools',
    html: `
      <p>Direct access to the rows of the asset tables, with an audit record. Use it to repair asset records that the usual finder cannot get to.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Integrity Scan</strong>: prepared checks for problems (ERROR / WARN / INFO: types without a parent, duplicate names, broken references and other problems). <strong>details</strong> on a result goes to its rows. <strong>↻ Re-run</strong> does the scan again.</li>
        <li><strong>Browse &amp; Edit</strong>: select a table (categories, types, units, show lines, system members, locations, logs, maintenance). Search by name, barcode or id. ‹ Prev / Next › go through the pages. Type rows have a role badge (GROUP / LEAF / STANDALONE / SYSTEM) and their reference counts.</li>
        <li>Row actions: ✎ Edit, ⇄ Merge duplicate types, ⤵ Move children, ✕ Delete (with a second step to make sure).</li>
        <li>The Audit Log records each change with the data before and after. You can undo each change from the Audit Log.</li>
        <li>Read-only accounts get a <strong>VIEW ONLY</strong> badge. The integrity scan and table browser operate, but the page hides the row tools, because they all change data.</li>
      </ul>
    `
  },
  audit_log: {
    title: 'Audit Log',
    html: `
      <p>Each recorded change, by persons and by scheduled jobs, with the newest first (admin only). Each row shows who, when and the type of record. <strong>▾</strong> shows the previous and new values.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Search</strong> finds text in the detail, the person and the show name. Use these filters, then click <strong>Filter</strong>. <strong>Clear</strong> resets them. The page shows 50 entries.
          <ul style="${_HELP_UL}">
            <li><strong>User</strong>: <em>System</em> is scheduled jobs and background work, with nobody signed in.</li>
            <li><strong>Show</strong>: deleted shows are at the bottom of the list. Thus you can find their history.</li>
            <li><strong>Action</strong>: for example FORM_SAVE.</li>
            <li><strong>Entity</strong>: the type of record, for example Labor request, and its <strong>#</strong>.</li>
            <li><strong>Saves</strong>: changes only, or saves with no change only.</li>
            <li>The dates.</li>
          </ul></li>
        <li><strong>No changes</strong> (gray tag): a person clicked Save, but the data was the same as the stored data. The app keeps this entry. Thus you can examine a claim of "I saved it".</li>
        <li><strong>▾</strong> shows the changes field by field: the previous value → the new value. <strong>Raw JSON</strong> shows the data as the app stored it.</li>
        <li>Click a record (for example <em>Labor request #123</em>) or a show name to list all entries about it. The name of the record below it opens the record, if the record is there at this time. Entries about a show stay here after a person deletes the show.</li>
        <li><strong>↺ Undo</strong>: shows only on changes that the app can reverse.
          <ul style="${_HELP_UL}">
            <li>It first opens a preview of the data that it puts back. It shows a warning if a field changed again after the entry.</li>
            <li>Nothing changes until you click Undo in that dialog. If the data changes while the dialog is open, the dialog tells you to examine it again.</li>
            <li>The app does not do an undo while other records use the row, because the undo will delete or unlink them.</li>
            <li>You can undo each entry one time. The undo is a new entry, and the first entry gets the tag <em>undone</em>.</li>
          </ul></li>
        <li>If syslog is on in <strong>Settings → Server &amp; Logs</strong>, the app also sends each entry as one <code>AUDIT</code> line. The line has the field names only, not the values.</li>
        <li><strong>Who's Online</strong> (top right): who is signed in and which page each person looks at, at this time.</li>
      </ul>
    `
  },
  performance: {
    title: 'Performance',
    html: `
      <p>The response time of each page and the time of the database queries. Use it to find pages that become slower as the data increases (admin only).</p>
      <ul style="${_HELP_UL}">
        <li><strong>History</strong>: select a period (Today, 7 days to 3 years) or a custom range with <strong>Apply range</strong>.
          <ul style="${_HELP_UL}">
            <li>Tiles show requests, average response, average DB time and DB share.</li>
            <li>A daily chart compares DB time and app time.</li>
            <li>A <strong>By Page</strong> table shows requests, avg / min / max, DB % and queries for each request. Click the slowest query of a page to see its SQL.</li>
            <li>The <strong>Slowest Individual Queries</strong> list shows queries of 100 ms or more. The app keeps them 90 days.</li>
          </ul></li>
        <li><strong>Day / hours</strong>: one day, hour by hour, for a window of hours (<strong>Show</strong>). The app keeps the hourly data 90 days.</li>
        <li><strong>Live</strong>: each request when it occurs, from all servers. It has a filter box, <strong>Hide polling</strong>, <strong>≥ 250 ms only</strong>, <strong>Pause</strong>, <strong>Clear</strong> and a live average / p95. The app records the requests only while a Live page is open. It stops 10 minutes after you go from the page. <strong>Stop capture</strong> stops it immediately. A dot on the Live tab shows that the capture is on.</li>
        <li><strong>Reset stats…</strong>: clears the stats for a date range (<strong>Reset these days</strong>) or <strong>everything</strong>, to start a clean measurement. The Audit Log records it.</li>
        <li>Each server writes its stats from memory about one time each minute. Thus the newest requests can show one minute after they occur. Live is not slow.</li>
      </ul>
    `
  },
  settings: {
    title: 'Settings',
    html: `
      <p>Select a page from the <strong>menu on the left</strong>. <strong>Find a setting…</strong> filters the menu. Try "smtp", "logo" or "restore". <strong>«</strong> hides the menu to give more space. <strong>»</strong> shows it again. On a narrow window or a phone, the menu becomes the <strong>Settings</strong> dropdown above the page. The menu also stays on the pages that open as different pages (Audit Log, Performance, DB Snapshots, About and other pages).</p>
      <p>The items that you see change with your role. <strong>All users</strong> get My Account and Users. <strong>Staff and admins</strong> also get Contacts, Shows, Form Fields, Performance Companies and PDF Designer. <strong>Schedulers</strong> (and staff and admins) get Job Positions and Technicians. The other items are for <strong>admins only</strong>. A <strong>read-only</strong> account sees its pages as <strong>VIEW ONLY</strong>. For more data, refer to README → <em>Admin &amp; Settings Guide</em>.</p>
      <p style="margin:10px 0 0"><strong>You &amp; People</strong></p>
      <ul style="${_HELP_UL}">
        <li><strong>My Account</strong>: change your password (8 or more characters, with an uppercase letter and a punctuation mark). <strong>Email notifications</strong> has three switches. If you did not see an item in the app, these switches set if the app also sends it to you by e-mail:
          <ul style="${_HELP_UL}">
            <li>new messages that are not read after 10 minutes</li>
            <li>@mentions in show comments</li>
            <li>reminders at their set time.</li>
          </ul>
          All items always show in your inbox, with all settings of the switches. To change the theme, use the sun button in the sidebar footer.</li>
        <li><strong>Users</strong>: admins add accounts (username, name, e-mail, temporary password, role: User / Staff / Admin / Read-only). A new user must set a new password at the first login, unless you clear <em>Require a new password at next login</em>. Each row has:
          <ul style="${_HELP_UL}">
            <li><strong>Edit</strong>: the role and more permissions. These are Scheduler, Asset Manager, Piano Tuning Manager, Fire Watch Manager and Document Viewer. A Document Viewer has permitted venues, document types and, if you want, Labor Overview and Show Calendar access. The <em>Other applications</em> flags and the app access below them are for the other apps. They have no effect in this app.</li>
            <li><strong>Reset PW</strong>, <strong>Devices</strong> (the browsers and screen sizes that the user used), <strong>Require PW Change</strong>, <strong>Lock</strong> and <strong>Delete</strong>.</li>
            <li><strong>Last Active</strong>: put the pointer on it to see the accurate time and the last login. It also shows if the user came in from the internal network or through the gateway.</li>
          </ul>
          Users who are not admins see only the list.</li>
        <li><strong>Registrations</strong>: accounts that users made for themselves, which wait for approval. The tab shows how many. Select a role, then click <strong>Approve</strong> or <strong>Deny</strong>. <strong>↻ Refresh</strong> loads the list again.</li>
        <li><strong>Connected Apps</strong> (admins): the other apps that use these accounts. An app adds itself when it starts, with no users. Select the users of each app, then click <strong>Save</strong>. A user must also have App User or App Admin (Users → Edit). <strong>Remove app</strong> deletes the app and the access of all its users.</li>
        <li><strong>Contacts</strong>: the list of contacts for contact dropdowns and e-mails. It has search, a department filter, <strong>+ Add Contact</strong>, ✎ edit and × delete. A <strong>USER</strong> row is a copy of a user account. Change it in Users. Admins also see the <strong>ALL / ADVANCE / PROD / POST</strong> columns. They show which PDF e-mails each contact gets. Admins set them in ✎, with a venue filter and a shows-only / events-only filter. The <strong>?</strong> adjacent to the title tells who gets which e-mail.</li>
        <li><strong>Technicians</strong>:
          <ul style="${_HELP_UL}">
            <li><strong>Pay rate levels</strong>. <em>In Estimate</em> sets which rates the pre-show estimate can use. Only admins change rate levels.</li>
            <li>The technician list. ✎ changes the name or rate level. <strong>Archive</strong> a technician who does not work here at this time. Use × only for an incorrect entry with no shifts. <strong>Archived technicians</strong> opens their page.</li>
            <li><strong>Per-crew billable items</strong>, for example parking.</li>
          </ul></li>
      </ul>
      <p style="margin:10px 0 0"><strong>Shows &amp; Paperwork</strong></p>
      <ul style="${_HELP_UL}">
        <li><strong>Shows</strong>: all shows. Archive, restore and clone shows, and set the auto-archive days.</li>
        <li><strong>Merge Duplicates</strong>: move all data from a duplicate show onto the show that you keep.</li>
        <li><strong>Form Fields</strong>:
          <ul style="${_HELP_UL}">
            <li><strong>Advance Fields</strong>: <strong>+ Add Section</strong>, Edit / Delete sections and fields, and drag <strong>⠿</strong> to change the sequence. Each field has a type (text, date, dropdown, yes/no, contact, performance company, file upload, notes, PDF form, piano tuning, fire watch and other types), a list of options, a width, change alerts and an AI hint. <strong>When to show this field</strong> sets the condition of a field: select <strong>Only when…</strong>, then add rules. An option can have a condition also. To give one condition to more than one option, select the options, then click <strong>Show the selected options only when…</strong>. You can remove a field from the PDF. Changes apply to all shows immediately.</li>
            <li><strong>Schedule Fields</strong>: the Venue &amp; Tech Info fields on the Production Schedule. Link one to an advance field to show a read-only copy of it, or list it with the contacts.</li>
            <li><strong>Day Templates</strong>: <strong>+ New Template</strong>, Edit and Delete. A template is a schedule with a name (start, end, description, notes). A schedule day applies it from its Tools menu.</li>
            <li><strong>PDF Form Templates →</strong>: fillable PDFs for pdf_form fields (a different page).</li>
          </ul></li>
        <li><strong>Performance Companies</strong>: touring companies and resident companies for performance company fields. <strong>+ Add Company</strong>, <strong>Edit</strong> (primary contact, more contacts, notes) and ×. When a person types a name into a performance company field on an advance, the app adds the name here automatically.</li>
        <li><strong>Job Positions</strong>: venues (read-only, from show data), skill <strong>categories</strong>, <strong>positions</strong> (venue, category, optional special rate, training only) and <strong>Labor Day Presets</strong>. <strong>+ New Preset</strong> makes a set of positions × quantity with times and notes. You apply it to a labor day from its Tools menu.</li>
        <li><strong>PDF Designer</strong>: the sequence of sections, the labels, font sizes and page breaks of the exported PDFs (a different page).</li>
        <li><strong>Branding &amp; Paperwork</strong>: WiFi values (printed with a QR code on schedule PDFs), the 12-hour hint on PDF times, the organization logo and <strong>Venue Branding</strong>. In Venue Branding, Edit a venue to set its logo, paperwork colors and banner text color, with a preview.</li>
      </ul>
      <p style="margin:10px 0 0"><strong>Communication</strong> (admin)</p>
      <ul style="${_HELP_UL}">
        <li><strong>Email</strong>:
          <ul style="${_HELP_UL}">
            <li>The send method (SMTP relay or direct send), the server data and <strong>Send Test Email</strong>.</li>
            <li>The <strong>auto-emails</strong> of the Advance Sheet and Production Schedule, and the <strong>send hour</strong>.</li>
            <li><strong>Labor — No-Request Alerts</strong>.</li>
            <li>The message text with {variables}.</li>
            <li>The <strong>Next Scheduled Send</strong> preview.</li>
            <li><strong>Email Send Errors</strong> and <strong>Email Activity</strong> (all sends). Click a row to see it or to <strong>Resend</strong> it.</li>
          </ul></li>
        <li><strong>Site Messages</strong>: <strong>Maintenance Notices</strong> send a notice by e-mail and post a banner. Then click <strong>✓ Work Complete</strong>. <strong>Site-Wide Messages</strong> are banners for selected groups. They can also show on the sign-in page. <strong>✕ All</strong> removes a banner for all users.</li>
      </ul>
      <p style="margin:10px 0 0"><strong>Features</strong> (admin)</p>
      <ul style="${_HELP_UL}">
        <li><strong>Modules</strong>: tick a box to turn an optional module on or off for all users immediately. The modules are Security Sign-In Sheets, Piano Tuning, Fire Watch, Messages and Spot Sound Levels. The app keeps the data while a module is off. When Messages is off, the inbox shows only notifications. <strong>Open settings →</strong> is for Piano Tuning, Fire Watch, Spot Sound Levels and Prism Sync.</li>
        <li><strong>AI</strong>:
          <ul style="${_HELP_UL}">
            <li>Turn AI on. Set the model and the Ollama URL of this server (localhost only). Test this server.</li>
            <li>The Servers list shows if Ollama is installed and operating, and the model, on each server. It has Pull model and the install command.</li>
            <li>The system prompt, the number of AI jobs that can operate at the same time, and the weekly summary e-mail.</li>
            <li><strong>AI History</strong>: the last 100 AI jobs. <strong>View</strong> shows the data that the app sent to the model and the answer of the model. The app keeps it 30 days, and only admins can see it.</li>
          </ul></li>
        <li><strong>Dashboards</strong>: <strong>Load</strong> lists all dashboards, with the public dashboards first. Each has an owner, a public link (<strong>Copy</strong>), <strong>View</strong>, and <strong>Make Private</strong> to turn off a public link.</li>
        <li><strong>Sidebar Editor</strong> and <strong>Readiness (beta)</strong> open different pages.</li>
      </ul>
      <p style="margin:10px 0 0"><strong>Activity</strong> (admin)</p>
      <ul style="${_HELP_UL}">
        <li><strong>Audit Log</strong>: each change and who made it, with undo (a different page).</li>
        <li><strong>Who's Online</strong>: who is online at this time and the page that each person has open (<strong>Refresh</strong>). It also shows the last login and last connection of each user.</li>
        <li><strong>Performance</strong>: page and database times (a different page).</li>
      </ul>
      <p style="margin:10px 0 0"><strong>Server</strong> (admin)</p>
      <ul style="${_HELP_UL}">
        <li><strong>Server &amp; Logs</strong>: the app port and the remote syslog (host, port, facility, BSD or IETF format).</li>
        <li><strong>Updates</strong>: Auto-Detect the service, <strong>Check for Updates</strong>, then apply the update and restart.</li>
        <li><strong>Backups</strong>: hourly and daily database backups. <strong>Run Backup Now</strong> and ↓ Download.</li>
        <li><strong>DB Snapshots</strong>: look in a backup, compare it with the data of today, and restore rows or a full show (a different page).</li>
        <li><strong>Files</strong>: the upload size limit, and a file manager for the files of all shows. × archives a file. ↩ restores it. ✕ deletes an archived file for all time.</li>
        <li><strong>Database</strong>: the connection status and Test Connection. File storage (S3 endpoints, keys, bucket). File redundancy: keep copies in S3, in the database or in the two, and set which copy to read first. It also has <strong>Copy S3 → Database</strong>, <strong>Copy Database → S3</strong> and <strong>Verify Both Copies</strong>.</li>
        <li><strong>Cluster</strong>: this server, the other servers that the app found, and the leader. The heartbeat settings and the force-leader override.</li>
        <li><strong>About</strong>: this server, the service and the programs that it uses (a different page).</li>
      </ul>
    `
  },
  pdf_templates: {
    title: 'PDF Form Templates',
    html: `
      <p>Fillable forms that you make from your PDFs (admins and content admins). Use a template in a <strong>pdf_form</strong> advance field. Users fill the form in a dialog on the show and export the completed PDF. The Fire Watch list can also use a template (External Services → Fire Watch → Settings).</p>
      <ul style="${_HELP_UL}">
        <li><strong>Upload New Template</strong>: a name, a PDF file and an optional description. <strong>Upload PDF</strong> opens the builder immediately.</li>
        <li>The list shows the pages, placed fields and last update of each template, with <strong>Open builder</strong>, <strong>PDF</strong> (the initial file), <strong>Export</strong> and <strong>×</strong> delete. Before you delete a template, change the advance fields that use it to a different template.</li>
        <li><strong>Export</strong> downloads a template (the PDF and its boxes) as one file. <strong>Import template</strong> adds it to this server or to a different one, always as a new template. After the import, select the new template in the advance field or in the Fire Watch settings.</li>
        <li><strong>Builder</strong>: click and drag on the page to put a field there. Click a placed field to rename it or change its type (text, multiline, date, today, checkbox, signature, plain text). You can also link it with <strong>Pull from advance</strong>, which fills in the value of each show, or <strong>Delete field</strong>. The <strong>Fire watch</strong> group in that list has the date, times, room, effect, rate and cost. These sources have a value only on a fire watch form. Drag a corner to change the size.</li>
        <li><strong>Preview</strong> (top right) shows the PDF as it prints, also with changes that are not saved. Select sample values or a blank form. <strong>Open as PDF</strong> opens it in a new tab.</li>
        <li><strong>Plain text</strong>: set the type to <strong>plain text (label)</strong>, draw a box and type the words. They print on each form, and users cannot change them.</li>
        <li><strong>Box size</strong>: click a box and type its width, height and position in points (72 pt = 1 inch). <strong>Use this size for new boxes</strong> copies the size to <strong>New box size</strong>. Then one click on the page adds a box. <strong>Set all of this type to this size</strong> changes all boxes of the same type.</li>
        <li><strong>Snap to grid</strong> shows a grid and aligns boxes with it when you draw, move or resize them. To ignore the grid, hold Alt. The app keeps this setting in your browser.</li>
        <li><strong>Link boxes automatically</strong>: the app reads the label near each box and selects its source. It also does this when you draw a box. It does not change a link that you made. Examine each link after this. If the PDF is a scan, type the label of each box first. For a fire watch form, set <strong>This form is for</strong> to Fire Watch.</li>
        <li><strong>Default new-field type</strong> sets the type of the next field that you draw. <strong>View advance field keys</strong> lists all keys that you can pull from. Click the title to rename the template.</li>
        <li>The page saves changes automatically after a short pause. <strong>Save</strong> saves immediately.</li>
      </ul>
    `
  },
  pdf_designer: {
    title: 'PDF Designer',
    html: `
      <p>Changes the layout of the exported PDFs, <strong>for each PDF type</strong>, for all shows (admins and content admins).</p>
      <ul style="${_HELP_UL}">
        <li><strong>Type tabs</strong>: Advance, Schedule, Postnotes, Asset Invoice, Post Show Invoice. This device keeps your last tab and your preview show.</li>
        <li>Each section row:
          <ul style="${_HELP_UL}">
            <li>Drag <strong>⠿</strong> to change the sequence.</li>
            <li>The checkbox shows or hides the section. You cannot hide sections with the <em>required</em> tag.</li>
            <li>Type a new <strong>label</strong>. Blank is the usual label.</li>
            <li>Select a <strong>font size</strong> (the usual size or 6–12 pt).</li>
            <li>Tick <strong>page-break before</strong> to start the section on a new page.</li>
          </ul></li>
        <li><strong>▸</strong> opens the fields of a section. Drag a field to change the sequence, untick it to hide it, and type to rename it.</li>
        <li><strong>Save</strong> applies the layout for all users and updates the preview. <strong>Reset to defaults</strong> restores the type on the tab. It tells you to make sure first, and the Audit Log records it.</li>
        <li><strong>Preview show</strong>: the PDF on the right shows the <em>saved</em> layout for one of the 10 newest shows. It updates when you save or select a different show. The app does not save a preview as an export. Thus it does not add a version to the Export &amp; Files tab of the show.</li>
      </ul>
    `
  },
  nav_editor: {
    title: 'Sidebar Editor',
    html: `
      <p>Sets the layout of the sidebar <strong>for all users</strong> (admin only). The search box, <strong>Timeline</strong>, <strong>Shows</strong> and <strong>My Shows</strong> always stay at the top. On a show page, the tabs of the show follow them. You set the layout of all items below them here.</p>
      <ul style="${_HELP_UL}">
        <li>Drag a row, or use <strong>↑ ↓</strong>, to change the sequence.</li>
        <li>Type in the box of a row to <strong>rename</strong> it. Blank is the usual name. <strong>Indent</strong> shows the row as a sub-item of the row above. <strong>Hide</strong> removes it from the sidebar.</li>
        <li><strong>+ Add Section</strong> adds a section label (a group heading). ✕ removes it. A label shows only when an item that you can see follows it. Thus users who cannot see an item below a label do not see the label.</li>
        <li><strong>Visible to</strong> on each row tells who can see that item. When you hide an item, you only remove it from the sidebar. It does not change who can open the page. You can move Settings but you cannot hide it.</li>
        <li><strong>Spacing</strong>: Compact or Comfortable link spacing.</li>
        <li><strong>Save</strong> applies the layout for all users. <strong>Reset to Default</strong> restores the initial layout immediately. It tells you to make sure first.</li>
      </ul>
    `
  },
  snapshots: {
    title: 'DB Snapshots',
    html: `
      <p>Look in the hourly and daily database backups on <strong>this server</strong>. Compare them with the live data, and put back rows or a full show without a full restore (admin only).</p>
      <ul style="${_HELP_UL}">
        <li><strong>Snapshots on this server</strong>: hourly backups (last 24) and daily backups (last 30), with their age and size. <strong>Inspect</strong> opens one. Each app server keeps its copies.</li>
        <li><strong>Tables &amp; Diff</strong>: the row count of each table in the snapshot and in the live data. <strong>Diff</strong> lists the changed, removed and added rows. Tick rows and click <strong>Preview restore of selected…</strong> to put them back.</li>
        <li><strong>Per-Show Restore</strong>: select a show and click <strong>Preview restore…</strong> to put the show back to the snapshot. This includes the show record, advance, schedule, notes, performances, comments, attached files, labor and assets. You can also put back shows that a person deleted after the snapshot.</li>
        <li>Each restore has a preview, then <strong>Apply restore</strong>. The app does it in one transaction and the Audit Log records each row. If the data changed after the preview, the app stops and tells you to do the preview again.</li>
        <li>You can compare tables with the <em>inspect-only</em> mark (users, sessions, sent-e-mail history, audit log, performance stats and other tables), but you cannot restore them.</li>
      </ul>
    `
  },
  prism: {
    title: 'Prism Sync',
    html: `
      <p>Gets the venue schedule from Prism FM into a <strong>staging area</strong>. Nothing in 321Theater changes until you import (admin only. Open it from Settings → Modules).</p>
      <ul style="${_HELP_UL}">
        <li><strong>⟳ Sync Now</strong>, <strong>Test Connection</strong> and <strong>Raw API Fetch</strong> (a read-only dump of the next 7 days, to find problems).</li>
        <li><strong>Environment</strong>: live checks of the bridge scripts, Node.js, the Prism SDK, the API token and the database. It also shows the last successful sync and the auto-sync status.</li>
        <li><strong>Settings</strong>: enable the module, <strong>Auto-sync daily</strong> and its hour, <strong>Auto-import new events</strong>, the API token, the number of days to look ahead, the bridge timeout and the Prism statuses to get (Hold / Confirmed / In Settlement / Settled). Then click <strong>Save Settings</strong>.</li>
        <li><strong>Events found in Prism</strong>: a filter (All / New / Imported / Ignored), <strong>Hide past</strong> and <strong>Show hidden venues</strong>. Tick events, then click <strong>Import selected → 321T</strong>, <strong>Ignore</strong> or <strong>Restore to New</strong>. The import makes 321Theater shows and performances, and does not import duplicates. <strong>{ }</strong> on a row shows its raw Prism data.</li>
        <li><strong>Venues &amp; Stages</strong>: untick the <strong>Visible</strong> box of an item to hide its events from staging. You can undo this.</li>
        <li>Imported shows have a live Hold / Confirmed tag on their show card. A sync changes only this tag on an imported show.</li>
        <li>The <strong>How this page works</strong> panel of the page gives all the steps. <strong>Sync History</strong> keeps the debug logs of each sync.</li>
      </ul>
    `
  },
  spot: {
    title: 'Spot Sound Levels',
    html: `
      <p>Links the dB meters of Spot to venues. The app then gets the sound levels of each performance, and the PDF report of Spot, after the show (admin only). This page operates while the module is off. Turn the module on in Settings → Modules.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Test Connection</strong> checks the saved URL and key. <strong>⟳ Pull Due Now</strong> immediately gets all performances that are ready for a pull. The module must be on.</li>
        <li><strong>How this works</strong> (click to open it): how the app calculates the time window of each performance, when it gets the data, and where the results go.</li>
        <li><strong>Connection &amp; Automation</strong>:
          <ul style="${_HELP_UL}">
            <li>The Spot URL and API key. The page does not show the key. Keep the box blank to keep the saved key, or clear it.</li>
            <li>The time zone of the venue.</li>
            <li>Switches for these functions:
              <ul style="${_HELP_UL}">
                <li>automatic pulls after each show</li>
                <li>the Spot PDF in the Files of the show</li>
                <li>the end time from the production schedule</li>
                <li>the detection of the curtain up and down times from the sound levels.</li>
              </ul></li>
            <li>The grace time after the end, the usual show length, the detection window and step, the catch-up days and the maximum number of tries.</li>
            <li><strong>Save Settings</strong>.</li>
          </ul></li>
        <li><strong>Venue Sensors</strong>: click <strong>⟳ Load sensors from Spot</strong>. Tick the sensors in each venue, then click <strong>Save</strong> for that venue. <strong>★</strong> marks the sensor that the app uses to find curtain times.</li>
        <li><strong>Performances</strong>: recent performances and performances in the near future, with their window, sensors and status. Each row has <strong>Pull now</strong> / <strong>Re-pull</strong>. <strong>⟳ Refresh</strong> loads the list again. <strong>Recent Pulls</strong> lists the last pulls with their result.</li>
        <li>The levels show on the Post Show tab of the show and print on the Post-Show Notes PDF. Only the primary server of the cluster does the automatic pulls.</li>
      </ul>
    `
  },
  dashboards: {
    title: 'Dashboards',
    html: `
      <p>Dashboards for asset availability and skill coverage. Your dashboards are first, then the public dashboards of all users. Each card shows its widgets and, if it is public, its link. Click a card to open it.</p>
      <ul style="${_HELP_UL}">
        <li><strong>+ New Dashboard</strong>: a name and a first widget (Reservation Timeline, Asset Type Calendar, Combined, By Category, By Show, Shows Calendar, Skills Overview). Add more widgets in the dashboard.</li>
        <li>Tick <strong>"Make this dashboard publicly accessible"</strong> to get a <code>/d/&lt;link&gt;</code> URL that you can share. Persons can open it without a login. Read-only accounts cannot do this. All persons with the link can see the widgets, but cannot change them. They do not sign in and do not see the menu of the app. <em>Assets by Show</em> and the links to shows are only for signed-in users. <strong>PUBLIC</strong> marks those cards. Admins can list them and make one private again from Settings → Dashboards.</li>
        <li>The public dashboard of a different user shows the name of that user. Only the owner can change it. You can delete your dashboards (×).</li>
      </ul>
    `
  },
  dashboard_view: {
    title: 'Dashboard',
    html: `
      <p>A board of availability widgets, from top to bottom. Most widgets have a different <strong>Date range</strong>. It starts as today + 90 days. The Shows Calendar starts on this month.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Reservation Timeline</strong>: one bar for each reservation (show + quantity) across its rental period, grouped by category. <strong>−</strong> / <strong>+</strong> zoom. <strong>Fit</strong> shows all of the range. <strong>Today</strong> scrolls to today. Click a bar to open the show.</li>
        <li><strong>Asset Type Calendar</strong>: select an item. Each day shows how many are free (<em>N avail</em>, <em>N left</em> when the number is low, <em>FULL</em>). Click a day with reservations to see the shows. ‹ › change the month.</li>
        <li><strong>All Assets</strong> and <strong>Assets by Category</strong>: the total units, units in maintenance, reserved units and available units of each item for the range. <strong>Assets by Show</strong>: the lines of each show with quantity and price.</li>
        <li><strong>Shows Calendar</strong>: a count for each day of the week, and a month grid with Load-In (↓), Show day (★) and Load-Out (↑) chips.</li>
        <li><strong>Skill Coverage</strong>: for each position, the number of qualified technicians, and a list of positions that no technician is qualified for.</li>
        <li><strong>Saved Report</strong>: a report that you saved on the Reports page (Saved ▾ → Manage… → <strong>Add to dashboard…</strong>). It shows its summary figures and first rows, and starts again each time the dashboard opens. It has <strong>Open in Reports →</strong>. On a public dashboard, other signed-in users see it with their access. Persons who are not signed in do not see report data.</li>
        <li><strong>+ Add Widget</strong> and the <strong>×</strong> on each widget are only for the owner. A dashboard keeps one widget minimum. <strong>Refresh</strong> loads all widgets again. If the dashboard is public, a banner shows the URL that you can share. That <code>/d/…</code> link shows the same widgets as read-only, also for the owner.</li>
      </ul>
    `
  },
  archived_shows: {
    title: 'Archived Shows',
    html: `
      <p>All archived shows, with the newest first. This is the <strong>Archived</strong> tab of the Shows board. A show archives automatically some days after its last date. Settings → Shows sets the number of days.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Search</strong> finds the show name, venue and Performance Company. The "Search the archive →" link on the board fills it in. The date pickers and venue pills make the list smaller. The count below the title shows how many shows agree with the filters.</li>
        <li><strong>View</strong> (or click the card) opens the show with an ARCHIVED mark.</li>
        <li><strong>Restore</strong> (staff and admins) puts a show back on the Shows board. The archive count of days starts again from the restore. Admins can also <strong>Delete</strong> a show. It goes off all lists, but its data and files stay. To get it back, go to Settings → Shows → <strong>Deleted shows</strong>. The page tells you to make sure first.</li>
        <li><strong>Active</strong> goes back to the board. Search (sidebar) also finds archived shows.</li>
      </ul>
    `
  },
  external_services: {
    title: 'External Services',
    html: `
      <p>This page has two lists: <strong>Piano Tuning</strong> (left) and <strong>Fire Watch</strong> (right). On a small screen, Fire Watch is below Piano Tuning. You see only the lists that you manage. The badge in the sidebar counts the new requests and the cancellation requests.</p><h4 style="margin:0">Fire Watch</h4><p>PMs request fire watches from show pages (Advance tab → Fire Watch). The list is for admins and for users with the <em>Fire Watch Manager</em> permission.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Open</strong> is Submitted, Seen and Sent. The status buttons (with counts) filter the list. Search finds the show, room, effect and notes.</li>
        <li><strong>Mark seen</strong> tells the requester that you started work on it.</li>
        <li><strong>Form / send</strong> opens the PDF form. The app fills its boxes from the fire watch and the Advance Sheet. The last page is the fire watch schedule for the inspectors. If the fire watch is on one day and the form shows all its times, there is no schedule page. You can change a box. The preview shows the result. A note gives the names of the blank boxes, and tells you why they are blank.
          <ul style="${_HELP_UL}">
            <li><strong>Send by e-mail</strong> sends the form to the addresses in Settings and marks the fire watch <strong>Sent</strong>.</li>
            <li><strong>Download</strong> gives you the PDF. After you send it yourself, click <strong>Mark as Sent</strong>.</li>
            <li>If the e-mail is not successful, the fire watch does not change to Sent.</li>
            <li>When the fire watch changes to <strong>Sent</strong>, the app puts the form in the files of the show. If you send it again, the new form replaces the old one. The advance PDF includes the files of the show.</li>
          </ul></li>
        <li><strong>Mark sent</strong>: if automatic e-mail is on, the app shows the addresses first. Then it sends the form.</li>
        <li><strong>Completed</strong> closes the fire watch. Settings can also do this automatically.</li>
        <li><strong>⚠ Cancellation requested</strong>: the PM wants to cancel. Click <strong>Cancel watch</strong> or <strong>Decline cancel</strong>.</li>
        <li><strong>Manage</strong>: status, effects, room, times, cost and notes. The PM cannot see the manager notes.</li>
        <li><strong>Cost</strong> = one special effects permit for the show + the times. The times cost full 4-hour blocks, or the first 4 hours and then each hour. Select this in Settings. A fire watch keeps its calculation until you click <strong>Use the prices of today</strong>. The app selects the short-notice permit or the standard permit from the days between the request and the first date. You can enter a different cost.</li>
        <li>The cost is on the <strong>Assets tab</strong> and in <strong>Reports</strong>. The invoices include it only if you tick <strong>Bill on the show's invoices</strong>.</li>
        <li><strong>+ Add House Fire Watch</strong>: a fire watch that is not for a show. The security rundown includes it.</li>
        <li><strong>Settings</strong>: the days for short notice, the two permit fees, how the times cost (4-hour blocks only, or the first 4 hours and then each hour), the prices, the minutes for the suggested times, the effect types, the PDF form, the addresses, automatic e-mail and automatic completion. To make the PDF form, go to Settings → PDF Form Templates. In the builder, click <strong>Link boxes automatically</strong>, then examine each link.</li>
      </ul><h4 style="margin:0">Piano Tuning</h4><p><strong>The list of all piano tunings</strong> that users requested from show pages (Advance tab → Piano Tuning). It is for admins and for users with the <em>Piano Tuning Manager</em> permission.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Open</strong> is Requested, Seen / In progress and Scheduled. The status buttons (with counts) filter the list. Search finds the show, piano, vendor and PM.</li>
        <li><strong>Mark seen</strong> tells the requester that you started work on the tuning (with a bell notification). It also removes the tuning from the sidebar badge.</li>
        <li><strong>Mark scheduled</strong> shows that the vendor has the tuning. After this, the PM cannot edit or cancel it. A tuning date has the same effect.</li>
        <li><strong>Completed</strong> (on a scheduled tuning) closes the tuning. It adds a Service entry to the log of that piano unit (Asset Manager → unit → Log).</li>
        <li><strong>⚠ Cancellation requested</strong>: the PM wants to cancel (the cause shows). When the vendor knows, click <strong>Cancel tuning</strong>. If you cannot cancel it, click <strong>Decline cancel</strong>. The app sends an e-mail to the PM.</li>
        <li><strong>+ Add House Tuning</strong>: record a tuning that is not for a show (maintenance, a rehearsal, a recording). It does not go on the schedule or invoices of a show. Its cost counts in Reports.</li>
        <li><strong>Unit (S/N)</strong>: select the instrument, not only the model. The S/N shows each time the piano is named (schedule row, charge, e-mails, reports). Thus the tuning history of each piano is by S/N.
          <ul style="${_HELP_UL}">
            <li>⚠ <em>unit not pinned on Assets tab</em>: the show booked the model but not that unit. <strong>Pin unit</strong> puts the unit on the Assets line of the show, if the app can do this safely. If not, it tells you why.</li>
            <li>⚠ <em>not on show's Assets tab</em>: the show did not book the piano.</li>
          </ul></li>
        <li><strong>Vendors</strong>: the vendor list with the usual price, contact and notes of each vendor. When you select a vendor in Manage and the cost is empty, the app fills in the usual price. Archive a vendor to remove it from the list. Earlier tunings keep it.</li>
        <li><strong>Manage</strong>: status, vendor, piano and unit, needed-on date and tuned-by time, tuning date + start time, cost, paperwork PDF, the notes of the PM and your manager notes. When you set the tuning date, the app marks the tuning <strong>Scheduled</strong>. It also puts a read-only 🎹 row on that day of the production schedule of the show and sends an e-mail to the requester.</li>
        <li><strong>Cost</strong> and paperwork stay on the show as a show expense. They show on the <strong>Assets tab</strong> (with the tag <em>not on invoice</em>) and in <strong>Reports</strong>. Tunings have a different settlement. Thus the Asset Estimate, Final Invoice and Combined Invoice do not include them, unless you tick <strong>Bill on the show's invoices</strong> on that tuning. The invoices do not include canceled tunings at any time, and the app removes their schedule row.</li>
        <li>The <strong>bell</strong> tells you about new requests, changes from the PM and cancellation requests. Click a notification to open that tuning. Requesters get a notification when their tuning is scheduled, moved, completed or canceled.</li>
        <li><strong>VIEW ONLY</strong> (read-only account): the list, filters, search, paperwork PDFs and the Vendors list continue to operate. <strong>View</strong> opens the details of a tuning. The page hides the status buttons, Pin unit, Save, paperwork upload and remove, vendor edits and + Add House Tuning.</li>
      </ul>
    `
  },
  my_shows: {
    title: 'My Shows',
    html: `
      <p><strong>Only your shows.</strong> This is the same board as <strong>Shows</strong>, but only with your <em>active</em> shows. These are the shows where you are the <strong>Production Manager</strong> on the Advance Sheet or the <strong>covering PM</strong> on a labor day.</p>
      <ul style="${_HELP_UL}">
        <li>The page uses the contact that is linked to your user account. The app keeps this contact the same as your display name. The PM of the show must be that contact. If a show that you are the PM of is not on the list, examine the PM name on its Advance Sheet and labor days.</li>
        <li><strong>Happening Today</strong> lists only your shows that have work today.</li>
        <li>Archived shows do not show here. For them, use the Archived tab on Shows, or Search with PM = Me and All. You make new shows from the Shows board.</li>
        <li>Search, date pickers, venue pills and layout operate the same as on Shows.</li>
      </ul>
    `
  },
  search: {
    title: 'Search',
    html: `
      <p><strong>Find a show, active or archived.</strong> For a quick search, type in the <strong>search box at the top of the sidebar</strong> (or push <kbd>/</kbd>). The best results show in a list while you type. <code>#tag</code> finds a tag. Enter opens the highlighted show or this page. <strong>Advanced search</strong> below the box opens this page. Each filter that you set makes the results smaller. The address bar keeps the filters. Thus you can bookmark or share a search, and Back goes through your changes.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Search box</strong>: finds the show name, venue, Performance Company and PM names. All words must agree. Tick <strong>Also search inside show content</strong> to also find text in Advance text fields, schedule rows, notes, comments, labor and asset notes and file descriptions. Each result shows a part of the text. Click it to open the show at that position.</li>
        <li><strong>PM</strong>: the Production Manager of the show <em>or</em> a covering Day PM on a labor day. <strong>Me</strong> is the contact that is linked to your account.</li>
        <li><strong>Edited by</strong>: the shows that the person changed (forms, comments, labor, assets, files and other data), with the number of edits and the date of the last edit. If a person opens a show and changes nothing, it does not count. Advance, Schedule and Post Show changes count from their version history. The history keeps the last 100 versions of each show.</li>
        <li><strong>Tags</strong>: a maximum of 5 <code>#tags</code>. The box shows tags while you type. Enter, space or comma adds a tag. × or Backspace removes it. A show must have all the tags.</li>
        <li><strong>Venue</strong>, <strong>From / To</strong>: the dates agree if the load-in → load-out period or a performance of the show is in the range.</li>
        <li><strong>Active / Archived / All</strong> (initially All), <strong>Include test shows</strong> (initially off), <strong>Sort</strong> (newest or oldest first, name, or last edited) and <strong>Clear all</strong>. Last edited is the initial sort with Edited by.</li>
        <li>Each card tells <em>why</em> the show is in the results (PM, edits, tags, parts of text, "+N more matches inside"). Click the card to open the show, or click a part of text to open the show at that position. The page lists 200 shows maximum. If you see "Showing the first…", use more filters.</li>
        <li><strong>All tags</strong> (top right) lists all tags. On a phone, the filters fold into <strong>Filters</strong> (with the number of filters that are set). The 🔍 in the top bar opens this page.</li>
      </ul>
    `
  },
  tags: {
    title: 'Tags',
    html: `
      <p>All <code>#tags</code> in all shows, with the number of times each tag is used. To make a tag, type <code>#</code> and a word in a show text box. The word can have letters, digits, <code>_</code> and <code>-</code>. Uppercase and lowercase letters are the same (<code>#Pyro</code> = <code>#pyro</code>).</p>
      <ul style="${_HELP_UL}">
        <li><strong>Filter</strong>: makes the list smaller while you type.</li>
        <li><strong>Most used / A–Z</strong>: the sort sequence. This browser keeps it.</li>
        <li>Click a tag to see all shows and positions that use it. Put the pointer on a tag to see the number of shows that use it. The counts can take 30 seconds to include a new tag.</li>
        <li>These are not tags: a <code>#</code> after a letter or number (<code>Truck #2</code>, <code>x#1</code>), a <code>#</code> in a web address, and a <code>#</code> before a number.</li>
      </ul>
    `
  },
  tag_page: {
    title: 'Tag',
    html: `
      <p>All text with this <code>#tag</code>, grouped by show. The newest show is first. Archived and test shows have a badge.</p>
      <ul style="${_HELP_UL}">
        <li>Each line tells where the tag is, with the text around it. For example: <em>Advance › Special Notes</em>, <em>Schedule › Mon 11/2 09:00</em>, <em>Comment by …</em>, <em>Labor › Day notes</em>.</li>
        <li>Click a line to open the show at that position. The tab opens, and the page scrolls to the field or row, which flashes.</li>
        <li>The show name opens the show. <strong>Search with this tag</strong> opens Search with this tag as a filter. Then you can add a PM, dates or more tags. <strong>← All tags</strong> goes back to the list.</li>
      </ul>
    `
  },
  viewer_home: {
    title: 'Documents',
    html: `
      <p>Read-only show documents for the venues and document types that your account lets you see. The title area shows them.</p>
      <ul style="${_HELP_UL}">
        <li>The page groups the shows by venue, with date and time. <strong>Open →</strong> lists the available documents of that show (Advance, Production Schedule, Post-show Notes). Click one to open that PDF in a new browser tab.</li>
        <li>The search box filters all venues at the same time.</li>
        <li>The sidebar also has <strong>Show Calendar</strong> and <strong>Labor Overview</strong> if your account lets you use them. It also has <strong>My Account</strong> (change your password) and <strong>Log out</strong>.</li>
      </ul>
    `
  },
  viewer_calendar: {
    title: 'Show Calendar',
    html: `
      <p>A read-only calendar of the shows that your account can see. It shows only if the Show Calendar is turned on for your account.</p>
      <ul style="${_HELP_UL}">
        <li><strong>Week at a glance</strong> counts the shows on each of seven days. It starts today if today is in the range. If not, it shows the first week of the range. Below it is a month grid.</li>
        <li>Chips for each day: <strong>↓ Load-In</strong> (blue), <strong>★ Show day</strong> (green), <strong>↑ Load-Out</strong> (amber). Click a chip to open the documents of that show. A busy day shows three chips and <em>+N more</em>.</li>
        <li>Use ‹ Prev / Next › (one month at a time) or Today, or set a From / To range.</li>
      </ul>
    `
  },
  viewer_account: {
    title: 'My Account',
    html: `
      <p>Change your password here. To change the theme, use the sun/moon button in the sidebar.</p>
      <ul style="${_HELP_UL}">
        <li>Enter your password, then enter the new password two times. <strong>Change Password</strong> becomes available when the new password obeys all rules in the checklist.</li>
        <li>If you do not know your password, tell an administrator to reset it.</li>
      </ul>
    `
  },
};

/* Longest-prefix routing table for openHelp(). Order doesn't matter — the
   longest matching prefix wins — but keep specific paths (e.g. /settings/…)
   listed so they don't fall through to their parent page's entry. */
const _HELP_ROUTES = [
  ['/shows', 'shows'], ['/dashboard', 'shows'], ['/my-shows', 'my_shows'], ['/shows/archived', 'archived_shows'], ['/external-services', 'external_services'], ['/shows/new', 'new_show'],
  ['/settings/shows', 'manage_shows'], ['/settings/pdf-templates', 'pdf_templates'],
  ['/settings/spot', 'spot'], ['/settings/technicians/archived', 'archived_technicians'],
  ['/settings', 'settings'],
  ['/admin/merge-shows', 'merge_shows'], ['/admin/audit', 'audit_log'],
  ['/admin/performance', 'performance'], ['/admin/navigation', 'nav_editor'],
  ['/admin/pdf-designer', 'pdf_designer'], ['/admin/snapshots', 'snapshots'],
  ['/labor-overview', 'labor_overview'], ['/labor-scheduler', 'labor_scheduler'],
  ['/labor-scheduler/no-labor', 'labor_no_labor'],
  ['/crew', 'crew_tracker'], ['/overhead-crew', 'overhead_crew'],
  ['/combined-invoice', 'combined_invoice'],
  ['/assets/approvals', 'asset_approvals'], ['/assets/retired', 'assets_retired'],
  ['/assets/db-tools', 'asset_db_tools'], ['/assets', 'assets_admin'],
  ['/reports', 'reports'],
  ['/prism', 'prism'],
  ['/dashboards', 'dashboards'],
  ['/viewer/calendar', 'viewer_calendar'], ['/viewer/account', 'viewer_account'],
  ['/viewer', 'viewer_home'],
  ['/search', 'search'], ['/tags', 'tags'], ['/tags/', 'tag_page'],
];

function _helpKeyForLocation() {
  const path = window.location.pathname;
  if (path === '/') return 'home';     // the day timeline (3.35.0); the board is /shows
  // Show pages get per-tab help; switchTab keeps ?tab= current in the URL.
  if (/^\/shows\/\d+/.test(path)) {
    const tab = new URLSearchParams(window.location.search).get('tab') || 'advance';
    return _HELP_PAGES['show_' + tab] ? 'show_' + tab : 'show_advance';
  }
  // /dashboards/<id> (and a public /d/<slug> link) is a dashboard view,
  // /dashboards is the list.
  if (/^\/(dashboards\/\d+|d\/)/.test(path)) return 'dashboard_view';
  let best = null, bestLen = 0;
  for (const [prefix, key] of _HELP_ROUTES) {
    if (path.startsWith(prefix) && prefix.length > bestLen) { best = key; bestLen = prefix.length; }
  }
  return best;
}

// The inbox (envelope button / Inbox tab) is on every page, so its help is
// added under whichever page's help is open.
const _HELP_INBOX = `
  <hr style="border:0;border-top:1px solid var(--border);margin:16px 0 12px">
  <details class="help-more">
  <summary>Inbox (messages, reminders, notifications)</summary>
  <p><strong>Inbox</strong>: the envelope at the bottom right. On a phone, use Inbox in the bottom bar. The bell also opens it.</p>
  <ul style="${_HELP_UL}">
    <li><strong>Messages</strong> are private conversations.
      <ul style="${_HELP_UL}">
        <li>Click <strong>+ New</strong>. Type a name and select the person. For a group, add more persons.</li>
        <li>If you want, select an active show or event for the message.</li>
        <li>Write the message and click <strong>Send</strong>.</li>
      </ul>
      If you write to the same persons about the same show, the message goes into the same conversation. <strong>By show</strong> groups the list by show.</li>
    <li><strong>Also post to the show's comments</strong> (a show is necessary): after you turn this on, the app also adds each message in that conversation to the Comments tab of the show. This applies to messages from all persons in the conversation. All users who work on the show can read them there. All persons in the conversation see an orange notice, an orange message box and a <strong>Send + post to comments</strong> button. When you turn it on or off, the app tells you to make sure first and adds a line to the conversation. Earlier messages stay private.</li>
    <li><strong>Notes to self</strong>: keep <em>To</em> empty. Only you can see the note.</li>
    <li><strong>Remind me</strong> (the clock, or below one of your messages): select a time. At that time, the reminder counts in the badge and stays above the message box. It stays there until you click <strong>Done</strong> or <strong>Later…</strong>. Only you can see your reminders.</li>
    <li><strong>Notifications</strong>: approvals, piano tunings, fire watches, advance changes, @mentions and reports that users sent to you. Click a notification to open it.</li>
    <li>To set which items the app also sends to you by e-mail, use Settings → My Account → Email notifications. You cannot edit or delete a message after you send it.</li>
  </ul>
  </details>`;
function _showHelp() {
  const modal = document.getElementById('help-modal');
  let page = _HELP_PAGES[_helpKeyForLocation()];
  if (!page) {
    page = {
      title: '3·2·1→Theater Help',
      html: `<p>Use the sidebar to go to Shows, Settings and other pages.</p>
             <p>The "Switch to mobile/desktop site" link at the bottom of the sidebar changes between the phone and desktop layouts.</p>`
    };
  }
  document.getElementById('help-modal-title').textContent = page.title;
  document.getElementById('help-modal-body').innerHTML = page.html
    + (document.getElementById('inbox-panel') ? _HELP_INBOX : '');
  modal.style.display = 'flex';
}
