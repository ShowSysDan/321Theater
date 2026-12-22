/* Projects help: added to the tables of static/js/help.js. */
/* Help for the Projects module — added to the tables above ONLY for someone
   who has it (see _proj_on), so the text is never in anyone else's page. */
_HELP_PAGES.projects = {
  title: 'Projects',
  html: `
    <p><strong>Private workspaces</strong> for work that is larger than one show, for example a festival, an install or a season. <em>Only</em> the persons on a project can see it. Other users and administrators cannot see it.</p>
    <ul style="${_HELP_UL}">
      <li><strong>New project</strong>: give it a name. Dates and a color are optional. You become its <strong>owner</strong>. Add the other persons from the <strong>Settings</strong> tab of the project.</li>
      <li>Each card shows the status, your role (owner / editor / viewer), the counts of open and overdue tasks, and the next milestone. Click a card to open the project.</li>
      <li><strong>Show archived</strong> lists archived projects. An archived project is read-only until its owner opens it again.</li>
      <li><strong>My Work</strong> in the sidebar lists your projects and all tasks that are given to you, with overdue tasks first.</li>
      <li>The <strong>search box</strong> in the sidebar also finds your projects and tasks by name.</li>
      <li>The <strong>bell</strong> tells you when a person adds you, gives you a task or mentions you, and when tasks become due. To also get these by e-mail, use <strong>Settings → My Account → Email notifications → Tasks and projects</strong>.</li>
    </ul>
  `
};
_HELP_PAGES.project = {
  title: 'Project',
  html: `
    <p><strong>One project.</strong> Owners and editors change the data. Viewers read it, and can comment if the owner lets them. A <strong>VIEW ONLY</strong> badge shows that you cannot edit here. The <strong>search box</strong> in the header finds text in tasks, comments, notes, contacts and files. <strong>Summary PDF</strong> prints a short status report.</p>
    <ul style="${_HELP_UL}">
      <li><strong>Overview</strong>: progress, overdue items, items due this week, milestones and recent activity. The <strong>Summary</strong> / <strong>Risks</strong> boxes go into the PDF. They save while you type. If a different person changed a box after you opened it, select <strong>Load theirs</strong> or <strong>Keep mine</strong>. <strong>Link a show</strong> links a show that is in the app. <strong>New show</strong> makes a show that all users of 3·2·1→Theater can see.</li>
      <li><strong>Tasks</strong>: a list or a board. A task can have an assignee, start and due dates, a group, a priority, and the tasks that it <em>depends on</em>. The person who has a task can always change its status. A milestone is one date (◆). <strong>Make a show from this</strong> changes a task into a show.</li>
      <li><strong>⚠ Schedule conflicts</strong>: the app marks a task that starts before the end of a task that it must follow. The app does not move tasks for you.
        <ul style="${_HELP_UL}">
          <li>Open the task and click <strong>Move this task and the ones after it…</strong>. You can also click <strong>Shift dependent tasks…</strong> on the task that it waits for.</li>
          <li>A <strong>Review the shift</strong> list shows each move and its new dates. Nothing changes until you click <strong>Move N tasks</strong>.</li>
          <li>Linked shows do not move.</li>
        </ul></li>
      <li><strong>Timeline</strong>: the tasks and linked shows on a calendar. Zoom Day / Week / Month. With a mouse, editors drag a bar to move it, or drag an end to change its length. Arrows show dependencies. Red is a conflict.</li>
      <li><strong>Budget</strong> (if the owner lets you see it): lines by category, with estimate, committed and actual values. Each line can have <strong>sources</strong> (a quote or e-mail from Files, a note, a link). Each line keeps a history of all changes. <strong>From linked shows</strong> shows the asset, labor and piano costs of the linked shows that you can see in Reports. It does not add them, and it copies nothing into the budget.</li>
      <li><strong>Files</strong>: upload files or drag them onto the tab. <strong>Upload new version</strong> on a file keeps the earlier <strong>versions</strong>. You can see a preview of PDFs, Office documents, images and saved e-mails (.eml / .msg) on the page. When you remove a file, the app archives it. Only the owner can delete it for all time.</li>
      <li><strong>Notes</strong>: shared pages that save while you type, keep earlier versions and export to PDF or Word. <strong>Contacts</strong>: the persons on this project who are not on the team. Select them from the contacts of the app or add new ones. <strong>Discussion</strong>: comments for all the team. Type @ to mention a person.</li>
      <li><strong>Settings</strong> (owner):
        <ul style="${_HELP_UL}">
          <li>Change the name, dates, status, persons and their roles, and who can see the budget.</li>
          <li>Give the project to a new owner, or delete it.</li>
          <li>Set <strong>Status</strong> to Archived to make the project read-only. Set it back to open the project again.</li>
        </ul>
        Other persons can remove themselves from the project with the ⋯ menu.</li>
    </ul>
  `
};
_HELP_PAGES.projects_admin = {
  title: 'Projects — access',
  html: `
    <p><strong>Who has Projects</strong> (admin only). Persons who are not ticked here cannot see the module. They get no sidebar link, no page and no notification.</p>
    <ul style="${_HELP_UL}">
      <li>The <strong>switch</strong> (also in Settings → Modules) turns the module on or off for all users. The app keeps the projects while the module is off.</li>
      <li><strong>Tick a person</strong> to give them Projects. Untick the person to remove it. The app removes their project notifications. Their projects and tasks stay.</li>
      <li>Access does not show a project to a person. The owner of a project must add the person to it. Administrators cannot open a project that they are not on.</li>
      <li><strong>Projects with no members</strong> lists projects that have no persons at this time. You can only delete them.</li>
    </ul>
  `
};
/* With access the My Shows page is "My Work" (see dashboard.html). */
_HELP_PAGES.my_shows = {
  title: 'My Work',
  html: `<p><strong>Your shows, projects and tasks.</strong> The show board is first. Below it are <strong>My projects</strong> (all projects that you are on) and <strong>My tasks</strong> (open tasks that are given to you, with overdue tasks first). Click a task to open it in its project.</p>`
        + _HELP_PAGES.my_shows.html
};
Object.keys(_HELP_PAGES).forEach(k => {
  if (k !== 'my_shows') _HELP_PAGES[k].html = _HELP_PAGES[k].html.split('<strong>My Shows</strong>').join('<strong>My Work</strong>');
});
_HELP_ROUTES.push(['/projects', 'projects'], ['/projects/', 'project'], ['/settings/projects', 'projects_admin']);
