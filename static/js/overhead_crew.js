/* Overhead & Project Crew (templates/overhead_crew.html). Server values: window.OH_DATA. */
(function() {
  const CAN_EDIT = OH_DATA.canEdit;
  if (!CAN_EDIT) {
    document.body.classList.add('oh-readonly');
    // View-only: the project / template forms only ever open through View —
    // lock them (text readonly so it can still be selected, pickers disabled).
    document.querySelectorAll('#oh-proj-form-wrap, #oh-tpl-form-wrap').forEach(wrap => {
      wrap.querySelectorAll('input, select, textarea').forEach(el => {
        if (el.tagName === 'SELECT' || el.type === 'checkbox') el.disabled = true;
        else { el.readOnly = true; el.removeAttribute('placeholder'); }
      });
    });
  }

  let _positions   = null;
  let _crewMembers = null;   // for the Requested Tech dropdown
  let _projects    = null;   // active project list cached
  let _editingTemplateId = null;
  let _editingProjectId  = null;
  let _addingGroupForDate = null;

  /* ── helpers ──────────────────────────────────────────────────── */

  const escapeHtml = _esc;
  /* Project crew tag (3.66.0): `pm_project` = {id, name, member} on a bucket
     that belongs to a Project, else null. Only a member gets the link — the
     project answers 404 to anyone else. Built with textContent only. */
  function pmProjectTag(pm) {
    if (!pm || !pm.name) return null;
    const pid = Number(pm.id);
    const link = pm.member === true && Number.isInteger(pid) && pid > 0;
    const tag = document.createElement(link ? 'a' : 'span');
    tag.className = 'pm-proj-tag';
    if (link) {
      tag.href = '/projects/' + pid + '?tab=crew';
      tag.title = 'Open the Crew tab of this project';
    } else {
      tag.title = 'Requested from the project “' + pm.name + '”';
    }
    const k = document.createElement('span');
    k.className = 'pm-proj-tag-k';
    k.textContent = 'Project';
    const n = document.createElement('span');
    n.className = 'pm-proj-tag-n';
    n.textContent = pm.name;
    tag.append(k, n);
    return tag;
  }
  /* Fill the `.pm-proj-slot` placeholders a string template left behind. */
  function fillPmProjectSlots(root, list) {
    root.querySelectorAll('.pm-proj-slot').forEach(slot => {
      const row = list[Number(slot.dataset.i)];
      const tag = row && pmProjectTag(row.pm_project);
      if (tag) slot.replaceWith(tag); else slot.remove();
    });
  }
  function fmtDate(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }
  function dayLabel(iso) {
    if (!iso) return '';
    try {
      const [y,m,d] = iso.split('-').map(Number);
      const dt = new Date(y, m-1, d);
      return dt.toLocaleDateString(undefined, {weekday:'long', month:'short', day:'numeric', year:'numeric'});
    } catch(e) { return iso; }
  }
  function setDefaultRange() {
    // ?from=&to= in the URL (kept there by load()) wins over the default.
    const qs = new URLSearchParams(location.search);
    const qf = qs.get('from'), qt = qs.get('to');
    if (_isoOk(qf) && _isoOk(qt) && qf <= qt) {
      document.getElementById('oh-from').value = qf;
      document.getElementById('oh-to').value = qt;
      return;
    }
    const today = new Date();
    const future = new Date(today.getTime() + 60 * 24 * 60 * 60 * 1000);
    document.getElementById('oh-from').value = fmtDate(today);
    document.getElementById('oh-to').value = fmtDate(future);
  }
  function _isoOk(v) {
    if (!v || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false;
    const [y, m, d] = v.split('-').map(Number);
    const dt = new Date(y, m - 1, d);
    return y >= 1900 && dt.getFullYear() === y && dt.getMonth() === m - 1 && dt.getDate() === d;
  }
  // Load as soon as both dates are valid (From <= To); debounced so typing
  // a date doesn't fire a load per keystroke.
  let _rangeTimer = null;
  function onRangeChange() {
    clearTimeout(_rangeTimer);
    _rangeTimer = setTimeout(() => {
      const f = document.getElementById('oh-from').value;
      const t = document.getElementById('oh-to').value;
      if (_isoOk(f) && _isoOk(t) && f <= t) load();
    }, 300);
  }
  function fmtHours(n) {
    if (!n) return '0.00h';
    return (Math.round(parseFloat(n) * 100) / 100).toFixed(2) + 'h';
  }
  function fmtCost(n) {
    if (n == null) return '—';      // not shown to this account
    if (!n) return '$0.00';
    return '$' + (Math.round(parseFloat(n) * 100) / 100).toFixed(2);
  }

  async function loadCrew() {
    if (_crewMembers) return _crewMembers;
    const r = await fetch('/api/crew-members');
    _crewMembers = await r.json();
    return _crewMembers;
  }
  async function loadPositions() {
    if (_positions) return _positions;
    const r = await fetch('/api/job-positions');
    const d = await r.json();
    _positions = Array.isArray(d) ? d : (d.positions || []);
    return _positions;
  }
  async function loadProjects(force) {
    if (_projects && !force) return _projects;
    const r = await fetch('/api/overhead-crew/projects');
    _projects = await r.json();
    return _projects;
  }

  function buildPositionSelect(selectEl, selectedId, placeholder) {
    selectEl.innerHTML = `<option value="">${placeholder || '— Position —'}</option>`;
    if (!_positions) return;
    // Training/class positions live in the Skill Tracker only — skip here.
    const eligible = _positions.filter(p => !p.is_training);
    const byCat = {};
    eligible.forEach(p => {
      const c = p.category_name || 'Other';
      if (!byCat[c]) byCat[c] = [];
      byCat[c].push(p);
    });
    for (const [cat, positions] of Object.entries(byCat)) {
      const og = document.createElement('optgroup');
      og.label = cat;
      positions.forEach(p => {
        const opt = document.createElement('option');
        opt.value = p.id; opt.textContent = p.name;
        if (String(p.id) === String(selectedId)) opt.selected = true;
        og.appendChild(opt);
      });
      selectEl.appendChild(og);
    }
    // Preserve a legacy/training selection so existing rows keep their label.
    if (selectedId && !selectEl.querySelector(`option[value="${selectedId}"]`)) {
      const ghost = _positions.find(p => String(p.id) === String(selectedId));
      if (ghost) {
        const opt = document.createElement('option');
        opt.value = ghost.id;
        opt.textContent = ghost.name + (ghost.is_training ? ' (training)' : '');
        opt.selected = true;
        selectEl.appendChild(opt);
      }
    }
  }
  /* Build the Requested Tech dropdown. If a position is given, qualified
     crew members are grouped first under "Qualified" with everyone else
     under "Others". Without a position, show all techs un-grouped. Stores
     the crew member's *name* as the value (matches show.html). */
  function buildRequestedTechSelect(selectEl, positionId, selectedName) {
    selectEl.innerHTML = '<option value="">— Select Tech —</option>';
    const crew = crewForPicker(_crewMembers, m => m.name === selectedName);
    const addList = (label, list) => {
      if (!list.length) return;
      const og = document.createElement('optgroup');
      og.label = label;
      list.forEach(m => {
        const opt = document.createElement('option');
        opt.value = m.name; opt.textContent = crewLabel(m);
        if (m.name === selectedName) opt.selected = true;
        og.appendChild(opt);
      });
      selectEl.appendChild(og);
    };
    if (positionId) {
      const pid = parseInt(positionId) || null;
      const qualified = crew.filter(m => (m.qualifications || []).includes(pid));
      const others    = crew.filter(m => !(m.qualifications || []).includes(pid));
      addList('Qualified', qualified);
      addList('Others',    others);
    } else {
      crew.forEach(m => {
        const opt = document.createElement('option');
        opt.value = m.name; opt.textContent = crewLabel(m);
        if (m.name === selectedName) opt.selected = true;
        selectEl.appendChild(opt);
      });
    }
    // Preserve a free-form value typed elsewhere that isn't on the roster
    if (selectedName && selectEl.value !== selectedName) {
      const opt = document.createElement('option');
      opt.value = selectedName; opt.textContent = selectedName;
      opt.selected = true;
      selectEl.insertBefore(opt, selectEl.children[1] || null);
    }
  }

  function buildProjectSelect(selectEl, selectedId, opts) {
    opts = opts || {};
    selectEl.innerHTML = '';
    const optAny = document.createElement('option');
    optAny.value = ''; optAny.textContent = opts.allowNone ? '— No project —' : '— Select Project —';
    selectEl.appendChild(optAny);
    if (_projects) {
      _projects.filter(p => !p.archived).forEach(p => {
        const opt = document.createElement('option');
        opt.value = p.id; opt.textContent = p.name + (p.client_name ? ` · ${p.client_name}` : '');
        if (String(p.id) === String(selectedId)) opt.selected = true;
        selectEl.appendChild(opt);
      });
    }
    if (CAN_EDIT) {
      const optNew = document.createElement('option');
      optNew.value = '__new__'; optNew.textContent = '+ Add new project…';
      selectEl.appendChild(optNew);
    }
  }

  /* ── Render: a request row ────────────────────────────────────── */

  function renderRequestRow(req) {
    const tr = document.createElement('tr');
    tr.dataset.rid = req.id;
    if (req.is_scheduled) tr.classList.add('oh-scheduled-row');
    // SCHED checkbox + Scheduled Tech are *display only* on this page —
    // those fields are owned by the labor scheduler workflow.
    tr.innerHTML = `
      <td style="text-align:center" title="The labor scheduler sets this">
        <input type="checkbox" class="oh-check" ${req.is_scheduled ? 'checked' : ''} disabled>
      </td>
      <td>
        <select class="field-input field-input-sm oh-pos" style="min-width:150px"
                ${CAN_EDIT ? '' : 'disabled'}></select>
      </td>
      <td><input type="text" class="oh-time-input oh-in"     value="${escapeHtml(req.in_time||'')}"     placeholder="HH:MM" maxlength="5" ${CAN_EDIT ? '' : 'readonly'}></td>
      <td class="oh-stack-cell">
        <div class="oh-stack-row" title="Lunch 1 start">
          <span class="oh-stack-tag">S</span>
          <input type="text" class="oh-time-input oh-bstart"  value="${escapeHtml(req.break_start||'')}"  placeholder="HH:MM" maxlength="5" ${CAN_EDIT ? '' : 'readonly'}>
        </div>
        <div class="oh-stack-row" title="Lunch 1 end">
          <span class="oh-stack-tag">E</span>
          <input type="text" class="oh-time-input oh-bend"    value="${escapeHtml(req.break_end||'')}"    placeholder="HH:MM" maxlength="5" ${CAN_EDIT ? '' : 'readonly'}>
        </div>
      </td>
      <td class="oh-stack-cell">
        <div class="oh-stack-row" title="Lunch 2 start">
          <span class="oh-stack-tag">S</span>
          <input type="text" class="oh-time-input oh-b2start" value="${escapeHtml(req.break2_start||'')}" placeholder="HH:MM" maxlength="5" ${CAN_EDIT ? '' : 'readonly'}>
        </div>
        <div class="oh-stack-row" title="Lunch 2 end">
          <span class="oh-stack-tag">E</span>
          <input type="text" class="oh-time-input oh-b2end"   value="${escapeHtml(req.break2_end||'')}"   placeholder="HH:MM" maxlength="5" ${CAN_EDIT ? '' : 'readonly'}>
        </div>
      </td>
      <td><input type="text" class="oh-time-input oh-out"    value="${escapeHtml(req.out_time||'')}"    placeholder="HH:MM" maxlength="5" ${CAN_EDIT ? '' : 'readonly'}></td>
      <td class="oh-hours-cell" style="text-align:right;font-family:var(--font-mono,monospace);font-size:11px;color:var(--text-dim)">
        ${fmtHours(req.hours_planned || 0)}
      </td>
      <td class="oh-stack-cell oh-tech-cell">
        <div class="oh-stack-row">
          <span class="oh-stack-tag">REQ</span>
          <select class="field-input field-input-sm oh-req-name"
                  ${CAN_EDIT ? '' : 'disabled'}></select>
        </div>
        <div class="oh-stack-row oh-scheduled-tech" title="The labor scheduler sets this">
          <span class="oh-stack-tag">SCHED</span>
          <span class="oh-tech-readout">${escapeHtml(req.scheduled_crew_name || '—')}</span>
        </div>
      </td>
      ${CAN_EDIT ? `
      <td style="text-align:center">
        <button class="btn btn-xs btn-danger-ghost" title="Remove line"
                onclick="window.__overhead.removeRequest(this)">×</button>
      </td>` : ''}
    `;
    const posSel    = tr.querySelector('.oh-pos');
    const reqNameSel = tr.querySelector('.oh-req-name');
    buildPositionSelect(posSel, req.position_id);
    buildRequestedTechSelect(reqNameSel, req.position_id, req.requested_name);
    tr._req = req;

    if (CAN_EDIT) {
      const recompute = () => {
        const inV  = tr.querySelector('.oh-in').value.trim();
        const outV = tr.querySelector('.oh-out').value.trim();
        const bsV  = tr.querySelector('.oh-bstart').value.trim();
        const beV  = tr.querySelector('.oh-bend').value.trim();
        const b2sV = tr.querySelector('.oh-b2start').value.trim();
        const b2eV = tr.querySelector('.oh-b2end').value.trim();
        const h = computeHours(inV, outV, bsV, beV, b2sV, b2eV);
        tr._req.hours_planned = h;
        tr.querySelector('.oh-hours-cell').textContent = fmtHours(h);
        recomputeGroupTotals(tr.closest('.oh-group'));
        recomputeDayTotals(tr.closest('.oh-day'));
      };
      posSel.addEventListener('change', () => {
        const pid = parseInt(posSel.value) || null;
        // Re-rank the Requested Tech list by qualification for the new
        // position, preserving the current selection if still valid.
        buildRequestedTechSelect(reqNameSel, pid, reqNameSel.value);
        saveRequest(tr, { position_id: pid });
      });
      ['in', 'out', 'bstart', 'bend', 'b2start', 'b2end'].forEach(suffix => {
        const el = tr.querySelector('.oh-' + suffix);
        el.addEventListener('change', () => {
          recompute();
          saveRequest(tr, {
            in_time:      tr.querySelector('.oh-in').value.trim(),
            out_time:     tr.querySelector('.oh-out').value.trim(),
            break_start:  tr.querySelector('.oh-bstart').value.trim(),
            break_end:    tr.querySelector('.oh-bend').value.trim(),
            break2_start: tr.querySelector('.oh-b2start').value.trim(),
            break2_end:   tr.querySelector('.oh-b2end').value.trim(),
          });
        });
      });
      reqNameSel.addEventListener('change', () => {
        saveRequest(tr, { requested_name: reqNameSel.value });
      });
    }
    return tr;
  }

  /* Mirror the server's _calc_hours() for live totals — accepts HH:MM or HHMM,
     and subtracts up to two unpaid breaks. */
  function computeHours(inT, outT, bs, be, b2s, b2e) {
    const parse = t => {
      const norm = laborTimeNormalize(t);
      const m = norm.match(/^(\d{2}):(\d{2})$/);
      if (!m) return null;
      return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
    };
    let i = parse(inT), o = parse(outT);
    if (i == null || o == null) return 0;
    if (o <= i) o += 24 * 60;
    let mins = o - i;
    for (const [a, b] of [[bs, be], [b2s, b2e]]) {
      const aM = parse(a);
      let bM = parse(b);
      // Across midnight on an overnight shift (same rule as _calc_hours).
      if (aM != null && bM != null && bM < aM && aM >= i && bM + 24 * 60 <= o) bM += 24 * 60;
      if (aM != null && bM != null && bM > aM) mins -= (bM - aM);
    }
    return Math.max(0, mins / 60);
  }

  /* Auto-format any .oh-time-input on blur: "1300" -> "13:00" */
  document.addEventListener('blur', e => {
    if (e.target && e.target.classList && e.target.classList.contains('oh-time-input')
        && !e.target.readOnly) {
      const formatted = laborTimeNormalize(e.target.value);
      if (formatted !== e.target.value) e.target.value = formatted;
    }
  }, true);

  /* ── Render: a sub-group ─────────────────────────────────────── */

  function renderGroup(group) {
    const wrap = document.createElement('div');
    wrap.className = 'oh-group';
    wrap.dataset.groupId = group.id;
    wrap.dataset.projectId = group.project_id || '';

    const projectName = group.project_name || group.name || 'General';
    const hasProject = !!group.project_id;
    const colorSwatch = group.color
      ? `<span class="oh-group-color-swatch" style="background:${escapeHtml(group.color)}"></span>`
      : '';

    wrap.innerHTML = `
      <div class="oh-group-title-row">
        <div class="oh-group-name-display">
          ${colorSwatch}
          <span class="oh-group-name-text">${escapeHtml(projectName)}</span>
          ${group.client_name ? `<span class="client-tag">· ${escapeHtml(group.client_name)}</span>` : ''}
          ${hasProject ? '' : '<span class="oh-pill" title="This sub-group has no link to a project">no project</span>'}
          ${group.pm_project && group.name && group.name !== projectName ? `<span class="client-tag">· ${escapeHtml(group.name)}</span>` : ''}
          <span class="pm-proj-slot" data-i="0"></span>
        </div>
        ${CAN_EDIT ? `
        <button class="btn btn-xs btn-ghost"
                onclick="window.__overhead.changeGroupProject(this)" title="Link to a different project">↺ Project</button>
        ` : ''}
        <div class="oh-group-totals">
          <strong class="oh-group-lines">0</strong> lines
          <span class="sep">·</span>
          <strong class="oh-group-hours">0.00</strong>h
          <span class="oh-cost-wrap">
            <span class="sep">·</span>
            <strong class="oh-group-cost">$0.00</strong>
          </span>
        </div>
        ${CAN_EDIT ? `
        <button class="btn btn-xs btn-ghost"
                onclick="window.__overhead.toggleQuickFill(this)" title="Set the times for all lines in this sub-group">▾ Quick Fill</button>
        <button class="btn btn-xs btn-ghost" onclick="window.__overhead.addRequest(this)">+ Add Labor Line</button>
        <button class="btn btn-xs btn-ghost"
                onclick="window.__overhead.changeGroupDate(this)"
                title="Move this sub-group and its labor lines to a different day">Change Date</button>
        <button class="btn btn-xs btn-danger-ghost"
                onclick="window.__overhead.deleteGroup(this)" title="Delete this sub-group">×</button>
        ` : ''}
      </div>

      <div class="oh-group-meta-compact">
        <div class="field-group">
          <label>Contact</label>
          <input type="text" class="field-input field-input-sm oh-cn"
                 value="${escapeHtml(group.contact_name || '')}"
                 placeholder="${escapeHtml(group.project_contact_name || (CAN_EDIT ? 'Contact name' : ''))}"
                 ${CAN_EDIT ? '' : 'readonly'}>
        </div>
        <div class="field-group oh-group-notes">
          <label>Notes</label>
          <textarea class="oh-pn"
                    placeholder="${escapeHtml(group.project_default_notes || (CAN_EDIT ? 'Notes' : ''))}"
                    ${CAN_EDIT ? '' : 'readonly'}>${escapeHtml(group.project_notes || '')}</textarea>
        </div>
      </div>

      ${CAN_EDIT ? `
      <div class="oh-quickfill" data-group-id="${group.id}" hidden>
        <span class="oh-qf-label">Quick Fill</span>
        <label class="oh-qf-field"><span>In</span>
          <input type="text" class="oh-time-input oh-qf-in"      placeholder="HH:MM" maxlength="5"></label>
        <label class="oh-qf-field"><span>Lunch 1 Start</span>
          <input type="text" class="oh-time-input oh-qf-bstart"  placeholder="HH:MM" maxlength="5"></label>
        <label class="oh-qf-field"><span>Lunch 1 End</span>
          <input type="text" class="oh-time-input oh-qf-bend"    placeholder="HH:MM" maxlength="5"></label>
        <label class="oh-qf-field"><span>Lunch 2 Start</span>
          <input type="text" class="oh-time-input oh-qf-b2start" placeholder="HH:MM" maxlength="5"></label>
        <label class="oh-qf-field"><span>Lunch 2 End</span>
          <input type="text" class="oh-time-input oh-qf-b2end"   placeholder="HH:MM" maxlength="5"></label>
        <label class="oh-qf-field"><span>Out</span>
          <input type="text" class="oh-time-input oh-qf-out"     placeholder="HH:MM" maxlength="5"></label>
        <button type="button" class="btn btn-xs btn-primary"
                onclick="window.__overhead.applyQuickFill(this)">Apply to All Lines</button>
      </div>
      ` : ''}

      <div class="form-section-body no-pad" style="padding:0;margin-top:8px">
        <table class="data-table">
          <thead>
            <tr>
              <th style="width:36px;text-align:center" title="The labor scheduler sets this">✓</th>
              <th style="min-width:160px">POSITION</th>
              <th style="width:72px">IN</th>
              <th style="width:72px;white-space:nowrap" title="Lunch 1 — start (S) above end (E)">LUNCH 1</th>
              <th style="width:72px;white-space:nowrap" title="Lunch 2 — start (S) above end (E)">LUNCH 2</th>
              <th style="width:72px">OUT</th>
              <th style="width:60px;text-align:right">HOURS</th>
              <th style="min-width:170px">TECH</th>
              ${CAN_EDIT ? '<th style="width:40px"></th>' : ''}
            </tr>
          </thead>
          <tbody class="oh-req-tbody"></tbody>
        </table>
      </div>
    `;
    fillPmProjectSlots(wrap, [group]);

    const tbody = wrap.querySelector('.oh-req-tbody');
    (group.requests || []).forEach(req => tbody.appendChild(renderRequestRow(req)));

    if (CAN_EDIT) {
      const persist = () => {
        saveGroup(wrap, {
          contact_name:  wrap.querySelector('.oh-cn').value.trim(),
          project_notes: wrap.querySelector('.oh-pn').value,
        });
      };
      ['oh-cn', 'oh-pn'].forEach(cls => {
        const el = wrap.querySelector('.' + cls);
        if (el) el.addEventListener('change', persist);
      });
    }

    return wrap;
  }

  /* ── Render: a day card ──────────────────────────────────────── */

  function renderDay(day) {
    const wrap = document.createElement('div');
    wrap.className = 'oh-day';
    wrap.dataset.workDate = day.work_date;

    const header = document.createElement('div');
    header.className = 'oh-day-header';
    header.innerHTML = `
      <span class="oh-day-label">${escapeHtml(dayLabel(day.work_date))}</span>
      <span class="oh-day-date-pill">${escapeHtml(day.work_date)}</span>
      <div class="oh-day-totals">
        <strong class="oh-day-lines">0</strong> lines
        <span class="sep">·</span>
        <strong class="oh-day-hours">0.00</strong>h
        <span class="oh-cost-wrap">
          <span class="sep">·</span>
          <strong class="oh-day-cost">$0.00</strong>
        </span>
        <span class="oh-day-groups" hidden></span>
      </div>
      ${CAN_EDIT ? `
      <div class="oh-day-actions">
        <button class="btn btn-sm btn-ghost"
                onclick="window.__overhead.openAddGroup('${day.work_date}')">+ Sub-group</button>
        <button class="btn btn-sm btn-danger-ghost"
                onclick="window.__overhead.deleteDay(this, '${day.work_date}')"
                title="Delete all sub-groups on this date">Delete Day</button>
      </div>
      ` : ''}
    `;
    wrap.appendChild(header);

    (day.groups || []).forEach(g => wrap.appendChild(renderGroup(g)));
    return wrap;
  }

  /* ── Recompute totals after edits ────────────────────────────── */

  function recomputeGroupTotals(groupEl) {
    if (!groupEl) return;
    const rows = groupEl.querySelectorAll('tbody tr[data-rid]');
    let hours = 0, cost = 0;
    rows.forEach(tr => {
      const req = tr._req || {};
      const h = (typeof req.hours_planned === 'number') ? req.hours_planned : 0;
      const r = (typeof req.effective_rate === 'number') ? req.effective_rate : 0;
      hours += h;
      cost  += h * r;
    });
    groupEl.querySelector('.oh-group-hours').textContent = (Math.round(hours*100)/100).toFixed(2);
    groupEl.querySelector('.oh-group-cost').textContent  = fmtCost(cost);
    groupEl.querySelector('.oh-group-lines').textContent = String(rows.length);
    // Show the cost segment only when non-zero so the title line stays clean.
    groupEl.querySelector('.oh-group-totals').classList.toggle('has-cost', cost > 0);
  }
  function recomputeDayTotals(dayEl) {
    if (!dayEl) return;
    const groups = dayEl.querySelectorAll('.oh-group');
    let totalHours = 0, totalCost = 0, totalLines = 0;
    groups.forEach(g => {
      totalHours += parseFloat(g.querySelector('.oh-group-hours').textContent) || 0;
      const c = g.querySelector('.oh-group-cost').textContent.replace(/[$,]/g,'');
      totalCost  += parseFloat(c) || 0;
      totalLines += parseInt(g.querySelector('.oh-group-lines').textContent) || 0;
    });
    dayEl.querySelector('.oh-day-groups').textContent = String(groups.length);
    dayEl.querySelector('.oh-day-lines').textContent  = String(totalLines);
    dayEl.querySelector('.oh-day-hours').textContent  = (Math.round(totalHours*100)/100).toFixed(2);
    dayEl.querySelector('.oh-day-cost').textContent   = fmtCost(totalCost);
    dayEl.querySelector('.oh-day-totals').classList.toggle('has-cost', totalCost > 0);
  }
  function recomputeAllTotals() {
    document.querySelectorAll('.oh-group').forEach(recomputeGroupTotals);
    document.querySelectorAll('.oh-day').forEach(recomputeDayTotals);
  }

  /* ── Load / refresh ─────────────────────────────────────────── */

  async function load() {
    const from = document.getElementById('oh-from').value;
    const to   = document.getElementById('oh-to').value;
    const status = document.getElementById('oh-status');
    if (!from || !to) { status.textContent = 'Select the two dates.'; return; }
    status.textContent = 'Loading…';
    try {
      const u = new URL(location.href);
      u.searchParams.set('from', from);
      u.searchParams.set('to', to);
      history.replaceState(history.state, '', u.pathname + u.search + u.hash);
    } catch (e) { /* URL state is a convenience */ }
    try {
      await Promise.all([loadPositions(), loadCrew(), loadProjects(true)]);
      const r = await fetch(`/api/overhead-crew/list?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`);
      if (!r.ok) { status.textContent = 'The data did not load.'; return; }
      const data = await r.json();
      render(data.days || []);
      recomputeAllTotals();
      const totalReq = (data.days || []).reduce((n, d) =>
        n + (d.groups || []).reduce((m, g) => m + (g.requests || []).length, 0), 0);
      const totalGrp = (data.days || []).reduce((n, d) => n + (d.groups || []).length, 0);
      status.textContent =
        `${(data.days||[]).length} day${(data.days||[]).length===1?'':'s'} · ` +
        `${totalGrp} sub-group${totalGrp===1?'':'s'} · ` +
        `${totalReq} labor line${totalReq===1?'':'s'}`;
      // Refresh project summary numbers (range + lifetime)
      loadProjectSummary();
    } catch (e) {
      status.textContent = 'Error: the data did not load.';
      console.error(e);
    }
  }

  function render(days) {
    const container = document.getElementById('oh-results');
    container.innerHTML = '';
    if (!days.length) {
      container.innerHTML = `
        <div class="form-section">
          <div class="form-section-body">
            <div class="oh-empty">
              No labor requests in this date range.
              ${CAN_EDIT ? 'Click <strong>+ Add Day</strong> to start.' : ''}
            </div>
          </div>
        </div>`;
      return;
    }
    days.forEach(d => container.appendChild(renderDay(d)));
  }

  /* ── Project summary panel ───────────────────────────────────── */

  function toggleSummary() {
    const body = document.getElementById('oh-summary-body');
    const arrow = document.getElementById('oh-summary-arrow');
    const open = body.style.display !== 'none';
    body.style.display = open ? 'none' : '';
    arrow.textContent = open ? '▼' : '▲';
    if (!open) loadProjectSummary();
  }
  async function loadProjectSummary() {
    const wrap = document.getElementById('oh-summary-table-wrap');
    const from = document.getElementById('oh-from').value;
    const to   = document.getElementById('oh-to').value;
    wrap.innerHTML = '<div class="text-dim" style="font-size:12px;padding:6px">Loading…</div>';
    const r = await fetch(`/api/overhead-crew/project-stats?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`);
    if (!r.ok) { wrap.innerHTML = '<div class="text-dim">The data did not load.</div>'; return; }
    const data = await r.json();
    const rows = data.projects || [];
    if (!rows.length) {
      wrap.innerHTML = '<div class="oh-empty">No projects at this time.</div>';
      return;
    }
    let totals = { rh:0, rc:0, lh:0, lc:0, rl:0, ll:0 };
    const noCost = rows.some(p => p.range_cost_planned == null);
    const tbody = rows.map((p, pi) => {
      totals.rh += parseFloat(p.range_hours_planned || 0);
      totals.rc += parseFloat(p.range_cost_planned  || 0);
      totals.lh += parseFloat(p.lifetime_hours_planned || 0);
      totals.lc += parseFloat(p.lifetime_cost_planned  || 0);
      totals.rl += parseInt(p.range_lines || 0);
      totals.ll += parseInt(p.lifetime_lines || 0);
      return `
        <tr class="${p.archived ? 'archived' : ''}">
          <td>
            ${escapeHtml(p.name)}
            ${p.client_name ? `<span class="client-tag" style="font-size:10px;color:var(--text-dim)">· ${escapeHtml(p.client_name)}</span>` : ''}
            ${p.archived ? ' <span class="oh-pill">archived</span>' : ''}
            ${p.pm_project ? `<span class="pm-proj-slot" data-i="${pi}"></span>` : ''}
          </td>
          <td class="num">${escapeHtml(p.lifetime_first_date || '—')}</td>
          <td class="num">${escapeHtml(p.lifetime_last_date  || '—')}</td>
          <td class="num">${(p.range_lines||0)} / ${(p.lifetime_lines||0)}</td>
          <td class="num">${fmtHours(p.range_hours_planned)} / ${fmtHours(p.lifetime_hours_planned)}</td>
          <td class="num">${fmtHours(p.range_hours_actual)} / ${fmtHours(p.lifetime_hours_actual)}</td>
          <td class="num">${fmtCost(p.range_cost_planned)} / ${fmtCost(p.lifetime_cost_planned)}</td>
        </tr>
      `;
    }).join('');
    wrap.innerHTML = `
      <table class="oh-summary-table">
        <thead>
          <tr>
            <th>Project</th>
            <th class="num">First Date</th>
            <th class="num">Last Date</th>
            <th class="num">Lines (range / lifetime)</th>
            <th class="num">Planned Hours (range / lifetime)</th>
            <th class="num">Actual Hours (range / lifetime)</th>
            <th class="num">Planned Cost (range / lifetime)</th>
          </tr>
        </thead>
        <tbody>${tbody}</tbody>
        <tfoot>
          <tr>
            <td>All projects</td>
            <td class="num">—</td>
            <td class="num">—</td>
            <td class="num">${totals.rl} / ${totals.ll}</td>
            <td class="num">${fmtHours(totals.rh)} / ${fmtHours(totals.lh)}</td>
            <td class="num">—</td>
            <td class="num">${fmtCost(noCost ? null : totals.rc)} / ${fmtCost(noCost ? null : totals.lc)}</td>
          </tr>
        </tfoot>
      </table>
    `;
    fillPmProjectSlots(wrap, rows);
  }

  /* ── API helpers ─────────────────────────────────────────────── */
  /* Every write on this page goes through these three; read-only, they send
     nothing (no control that calls them is drawn then — this is the backstop). */
  const _RO_REFUSED = { success: false, error: 'Read-only access.' };

  // The server's answer, or {success: false, error} — never a throw.
  async function _send(method, url, payload) {
    if (!CAN_EDIT) return _RO_REFUSED;
    try {
      const r = await fetch(url, {
        method, headers: {'Content-Type':'application/json'},
        body: method === 'DELETE' ? undefined : JSON.stringify(payload || {}),
      });
      return await r.json();
    } catch (e) { return { success: false, error: 'The app could not connect to the server. Try again.' }; }
  }
  const postJSON = (url, payload) => _send('POST', url, payload);
  const putJSON  = (url, payload) => _send('PUT', url, payload);
  const delJSON  = (url) => _send('DELETE', url);

  async function saveGroup(groupEl, payload) {
    const gid = groupEl.dataset.groupId;
    const res = await putJSON(`/api/overhead-crew/groups/${gid}`, payload);
    if (res && res.success) showSaveToast('✓ Saved');
    else showSaveToast('✗ ' + ((res && res.error) || 'The save was not successful'), 'error');
  }
  async function saveRequest(tr, payload) {
    const rid = tr.dataset.rid;
    const res = await putJSON(`/api/overhead-crew/requests/${rid}`, payload);
    if (res && res.success) {
      Object.assign(tr._req || {}, res.request || {});
      // The server may have updated rate snapshot when scheduled flips; re-cost.
      if (res.request) {
        tr._req.effective_rate = (res.request.pay_rate_snapshot != null)
          ? res.request.pay_rate_snapshot
          : (res.request.scheduled_level_rate || 0);
      }
      recomputeGroupTotals(tr.closest('.oh-group'));
      recomputeDayTotals(tr.closest('.oh-day'));
      showSaveToast('✓ Saved');
    } else {
      showSaveToast('✗ ' + ((res && res.error) || 'The save was not successful'), 'error');
    }
  }

  /* ── Day / Sub-group / Request mutations ─────────────────────── */

  function addDayPrompt() {
    const today = localTodayIso();
    const date = prompt('Enter the work date for the new day (YYYY-MM-DD):', today);
    if (!date) return;
    openAddGroup(date.trim());
  }

  function openAddGroup(workDate) {
    _addingGroupForDate = workDate;
    document.getElementById('oh-addgrp-date').value = workDate;
    const sel = document.getElementById('oh-addgrp-project');
    buildProjectSelect(sel, '', { allowNone: true });
    document.getElementById('oh-addgrp-newproj-wrap').style.display = 'none';
    document.getElementById('oh-addgrp-newname').value = '';
    document.getElementById('oh-addgrp-modal').style.display = 'flex';
  }
  function closeAddGroup() {
    document.getElementById('oh-addgrp-modal').style.display = 'none';
    _addingGroupForDate = null;
  }
  function onAddGroupProjectChange() {
    const sel = document.getElementById('oh-addgrp-project');
    const wrap = document.getElementById('oh-addgrp-newproj-wrap');
    wrap.style.display = (sel.value === '__new__') ? '' : 'none';
  }
  async function confirmAddGroup() {
    const sel = document.getElementById('oh-addgrp-project');
    const date = _addingGroupForDate;
    if (!date) { closeAddGroup(); return; }
    const payload = { work_date: date };
    if (sel.value === '__new__') {
      const nm = document.getElementById('oh-addgrp-newname').value.trim();
      if (!nm) { alert('Enter a project name.'); return; }
      payload.project_name = nm;
    } else if (sel.value) {
      payload.project_id = parseInt(sel.value);
    }
    const res = await postJSON('/api/overhead-crew/groups', payload);
    if (!res || !res.success) {
      alert('The sub-group was not added: ' + ((res && res.error) || 'unknown'));
      return;
    }
    // Make sure the visible range covers the new date
    const fromEl = document.getElementById('oh-from');
    const toEl   = document.getElementById('oh-to');
    if (fromEl.value && date < fromEl.value) fromEl.value = date;
    if (toEl.value   && date > toEl.value)   toEl.value   = date;
    closeAddGroup();
    await loadProjects(true);
    await load();
  }

  async function changeGroupProject(btn) {
    const groupEl = btn.closest('.oh-group');
    const gid = groupEl.dataset.groupId;
    await loadProjects(true);
    const opts = ['(none)'].concat(_projects.filter(p => !p.archived).map(p => p.name)).concat(['(make a new project…)']);
    const choice = prompt(
      'Change the project of this sub-group. Type one of these numbers:\n\n' +
      opts.map((o,i) => `${i}: ${o}`).join('\n') + '\n\nEnter the number:',
      ''
    );
    if (choice === null) return;
    const idx = parseInt(choice);
    if (isNaN(idx) || idx < 0 || idx >= opts.length) return;
    let link;
    if (idx === 0) {
      link = { project_id: null };
    } else if (idx === opts.length - 1) {
      const newName = prompt('Enter the new project name:', '');
      if (!newName || !newName.trim()) return;
      link = { project_name: newName.trim() };
    } else {
      link = { project_id: _projects.filter(p => !p.archived)[idx - 1].id };
    }
    const res = await putJSON(`/api/overhead-crew/groups/${gid}`, link);
    if (!res || !res.success) alert('The project did not change: ' + ((res && res.error) || 'unknown'));
    await loadProjects(true);
    await load();
  }

  async function deleteGroup(btn) {
    const groupEl = btn.closest('.oh-group');
    const gid = groupEl.dataset.groupId;
    const reqCount = groupEl.querySelectorAll('tr[data-rid]').length;
    if (!confirm(`Delete this sub-group and its ${reqCount} labor line${reqCount===1?'':'s'}?`)) return;
    const res = await delJSON(`/api/overhead-crew/groups/${gid}`);
    if (!res || !res.success) {
      alert('The delete was not successful: ' + ((res && res.error) || 'unknown'));
      return;
    }
    await load();
  }

  /* Move a single sub-group (project) to a new date — fixes a mistyped date
     without touching the other sub-groups on the same day. The server cascades
     the new work_date to every labor line under the group. */
  async function changeGroupDate(btn) {
    const groupEl  = btn.closest('.oh-group');
    const dayEl    = btn.closest('.oh-day');
    if (!groupEl || !dayEl) return;
    const gid      = groupEl.dataset.groupId;
    const workDate = dayEl.dataset.workDate;
    const projName = groupEl.querySelector('.oh-group-name-text')?.textContent || 'this sub-group';
    const newDate = prompt(
      `Move "${projName}" from ${dayLabel(workDate)} (${workDate}). Enter the new date (YYYY-MM-DD):`,
      workDate
    );
    if (newDate === null) return;
    const trimmed = newDate.trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
      alert('Enter a date as YYYY-MM-DD.');
      return;
    }
    if (trimmed === workDate) return;
    const res = await putJSON(`/api/overhead-crew/groups/${gid}`, { work_date: trimmed });
    if (!res || !res.success) {
      showSaveToast('✗ ' + ((res && res.error) || 'The sub-group did not move'), 'error');
      return;
    }
    // Make sure the visible range covers the new date so the moved group shows up.
    const fromEl = document.getElementById('oh-from');
    const toEl   = document.getElementById('oh-to');
    if (fromEl.value && trimmed < fromEl.value) fromEl.value = trimmed;
    if (toEl.value   && trimmed > toEl.value)   toEl.value   = trimmed;
    showSaveToast(`✓ Moved to ${trimmed}`);
    await load();
  }

  async function deleteDay(btn, workDate) {
    const dayEl  = btn.closest('.oh-day');
    const groups = Array.from(dayEl.querySelectorAll('.oh-group'));
    if (!groups.length) { dayEl.remove(); return; }
    const reqCount = dayEl.querySelectorAll('tr[data-rid]').length;
    if (!confirm(
      `Delete ${dayLabel(workDate)} — ${groups.length} sub-group${groups.length===1?'':'s'} and ${reqCount} labor line${reqCount===1?'':'s'}?`
    )) return;
    for (const g of groups) {
      const res = await delJSON(`/api/overhead-crew/groups/${g.dataset.groupId}`);
      if (!res || !res.success) {
        alert('The delete was not successful: ' + ((res && res.error) || 'unknown'));
        break;
      }
    }
    await load();
  }

  async function addRequest(btn) {
    const groupEl = btn.closest('.oh-group');
    const gid = groupEl.dataset.groupId;
    const res = await postJSON('/api/overhead-crew/requests', { group_id: parseInt(gid) });
    if (!res || !res.success) {
      alert('The labor line was not added: ' + ((res && res.error) || 'unknown'));
      return;
    }
    // The server returns the new row with hours_planned / effective_rate already
    // attached by _annotate_request_metrics — no need to backfill here.
    const tbody = groupEl.querySelector('.oh-req-tbody');
    tbody.appendChild(renderRequestRow(res.request));
    recomputeGroupTotals(groupEl);
    recomputeDayTotals(groupEl.closest('.oh-day'));
    showSaveToast('✓ Line added');
  }
  async function removeRequest(btn) {
    const tr  = btn.closest('tr');
    const rid = tr.dataset.rid;
    if (!confirm('Remove this labor line?')) return;
    const res = await delJSON(`/api/overhead-crew/requests/${rid}`);
    if (!res || !res.success) {
      alert('The delete was not successful: ' + ((res && res.error) || 'unknown'));
      return;
    }
    const groupEl = tr.closest('.oh-group');
    const dayEl = tr.closest('.oh-day');
    tr.remove();
    recomputeGroupTotals(groupEl);
    recomputeDayTotals(dayEl);
    showSaveToast('✓ Removed');
  }

  /* Show / hide the per-sub-group Quick Fill bar. */
  function toggleQuickFill(btn) {
    const groupEl = btn.closest('.oh-group');
    if (!groupEl) return;
    const bar = groupEl.querySelector('.oh-quickfill');
    if (!bar) return;
    const willShow = bar.hidden;
    bar.hidden = !willShow;
    btn.textContent = willShow ? '▴ Quick Fill' : '▾ Quick Fill';
    if (willShow) bar.querySelector('.oh-qf-in')?.focus();
  }

  /* Apply the Quick Fill in/lunch/out times to every line in the sub-group. */
  async function applyQuickFill(btn) {
    const groupEl = btn.closest('.oh-group');
    if (!groupEl) return;
    const qfBox = groupEl.querySelector('.oh-quickfill');
    const inV   = qfBox.querySelector('.oh-qf-in').value.trim();
    const outV  = qfBox.querySelector('.oh-qf-out').value.trim();
    const bsV   = qfBox.querySelector('.oh-qf-bstart').value.trim();
    const beV   = qfBox.querySelector('.oh-qf-bend').value.trim();
    const b2sV  = qfBox.querySelector('.oh-qf-b2start')?.value.trim() || '';
    const b2eV  = qfBox.querySelector('.oh-qf-b2end')?.value.trim()   || '';
    if (!inV && !outV && !bsV && !beV && !b2sV && !b2eV) {
      alert('Enter one or more times in Quick Fill before you apply it.');
      return;
    }
    const targets = Array.from(groupEl.querySelectorAll('tbody tr[data-rid]'));
    if (!targets.length) { alert('No labor lines in this sub-group.'); return; }

    let ok = 0, fail = 0;
    for (const tr of targets) {
      // Update visible inputs first so the user sees the change immediately
      if (inV)  tr.querySelector('.oh-in').value      = inV;
      if (outV) tr.querySelector('.oh-out').value     = outV;
      if (bsV)  tr.querySelector('.oh-bstart').value  = bsV;
      if (beV)  tr.querySelector('.oh-bend').value    = beV;
      if (b2sV) tr.querySelector('.oh-b2start').value = b2sV;
      if (b2eV) tr.querySelector('.oh-b2end').value   = b2eV;
      const payload = {};
      if (inV)  payload.in_time      = inV;
      if (outV) payload.out_time     = outV;
      if (bsV)  payload.break_start  = bsV;
      if (beV)  payload.break_end    = beV;
      if (b2sV) payload.break2_start = b2sV;
      if (b2eV) payload.break2_end   = b2eV;
      const res = await putJSON(`/api/overhead-crew/requests/${tr.dataset.rid}`, payload);
      if (res && res.success) {
        ok++;
        if (res.request) {
          Object.assign(tr._req || {}, res.request);
          tr.querySelector('.oh-hours-cell').textContent = fmtHours(res.request.hours_planned || 0);
        }
      } else {
        fail++;
      }
    }
    recomputeGroupTotals(groupEl);
    recomputeDayTotals(groupEl.closest('.oh-day'));
    if (fail) showSaveToast(`✗ ${fail} not successful, ${ok} updated`, 'error');
    else      showSaveToast(`✓ Applied to ${ok} line${ok===1?'':'s'}`);
  }

  /* ── Project Manager ─────────────────────────────────────────── */

  function openProjectMgr() {
    document.getElementById('oh-proj-modal').style.display = 'flex';
    document.getElementById('oh-proj-form-wrap').style.display = 'none';
    _editingProjectId = null;
    loadProjectsToList();
  }
  function closeProjectMgr() {
    document.getElementById('oh-proj-modal').style.display = 'none';
  }
  async function loadProjectsToList() {
    const list = document.getElementById('oh-proj-list');
    list.innerHTML = '<div class="text-dim" style="font-size:12px">Loading…</div>';
    const r = await fetch('/api/overhead-crew/projects?include_archived=1');
    const projs = await r.json();
    if (!projs.length) {
      list.innerHTML = '<div class="oh-empty">No projects at this time.' + (CAN_EDIT ? ' Click <strong>+ New Project</strong>.' : '') + '</div>';
      return;
    }
    list.innerHTML = '';
    projs.forEach(p => {
      const row = document.createElement('div');
      row.className = 'oh-tpl-row' + (p.archived ? ' disabled' : '');
      const dateRange = (p.first_date || p.last_date)
        ? `${p.first_date || ''} → ${p.last_date || ''}` : '—';
      row.innerHTML = `
        <div>
          <div class="tpl-name">${escapeHtml(p.name)}${p.client_name ? ` · ${escapeHtml(p.client_name)}` : ''}${p.archived ? ' <span class="oh-pill">archived</span>' : ''}${p.pm_project ? ' <span class="pm-proj-slot" data-i="0"></span>' : ''}</div>
          <div class="tpl-sub">${p.group_count || 0} sub-group${p.group_count===1?'':'s'} · ${dateRange}</div>
        </div>
        ${CAN_EDIT ? '' : `<button class="btn btn-xs btn-ghost" onclick="window.__overhead.editProject(${p.id})" title="Contact, billing code and notes">View</button>`}
        <div class="oh-write-only" style="display:flex;gap:6px">
          <button class="btn btn-xs btn-ghost"        onclick="window.__overhead.editProject(${p.id})">Edit</button>
          <button class="btn btn-xs btn-danger-ghost" onclick="window.__overhead.archiveProject(${p.id})">${p.archived ? 'Restore' : 'Archive'}</button>
        </div>
      `;
      fillPmProjectSlots(row, [p]);
      row._project = p;
      list.appendChild(row);
    });
  }
  function startNewProject() {
    _editingProjectId = null;
    populateProjectForm({});
    document.getElementById('oh-proj-form-wrap').style.display = '';
  }
  function editProject(pid) {
    const list = document.getElementById('oh-proj-list');
    const row  = Array.from(list.children).find(r => r._project && r._project.id === pid);
    if (!row) return;
    _editingProjectId = pid;
    populateProjectForm(row._project);
    document.getElementById('oh-proj-form-wrap').style.display = '';
    document.getElementById('oh-proj-form-wrap').scrollIntoView({behavior:'smooth', block:'start'});
  }
  function populateProjectForm(p) {
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v == null ? '' : v; };
    set('oh-proj-name',    p.name);
    set('oh-proj-client',  p.client_name);
    set('oh-proj-billing', p.billing_code);
    set('oh-proj-color',   p.color);
    set('oh-proj-desc',    p.description);
    set('oh-proj-cname',   p.contact_name);
    set('oh-proj-cemail',  p.contact_email);
    set('oh-proj-cphone',  p.contact_phone);
    set('oh-proj-notes',   p.project_notes);
    document.getElementById('oh-proj-active').checked = !p.archived;
  }
  function cancelProjectForm() {
    document.getElementById('oh-proj-form-wrap').style.display = 'none';
    _editingProjectId = null;
  }
  async function saveProject() {
    const payload = {
      name:          document.getElementById('oh-proj-name').value.trim(),
      client_name:   document.getElementById('oh-proj-client').value.trim(),
      billing_code:  document.getElementById('oh-proj-billing').value.trim(),
      color:         document.getElementById('oh-proj-color').value.trim(),
      description:   document.getElementById('oh-proj-desc').value,
      contact_name:  document.getElementById('oh-proj-cname').value.trim(),
      contact_email: document.getElementById('oh-proj-cemail').value.trim(),
      contact_phone: document.getElementById('oh-proj-cphone').value.trim(),
      project_notes: document.getElementById('oh-proj-notes').value,
      archived:      !document.getElementById('oh-proj-active').checked,
    };
    if (!payload.name) { alert('The project name is necessary.'); return; }
    const url = _editingProjectId
      ? `/api/overhead-crew/projects/${_editingProjectId}`
      : '/api/overhead-crew/projects';
    const fn = _editingProjectId ? putJSON : postJSON;
    const res = await fn(url, payload);
    if (!res || !res.success) {
      alert('The save was not successful: ' + ((res && res.error) || 'unknown'));
      return;
    }
    cancelProjectForm();
    showSaveToast('✓ Project saved');
    await loadProjects(true);
    await loadProjectsToList();
  }
  async function archiveProject(pid) {
    if (!confirm('Archive this project? Its sub-groups keep their data.')) return;
    const res = await delJSON(`/api/overhead-crew/projects/${pid}`);
    if (!res || !res.success) { alert('The archive was not successful.'); return; }
    await loadProjects(true);
    await loadProjectsToList();
  }

  /* ── Recurring Templates ─────────────────────────────────────── */

  function openTemplateMgr() {
    document.getElementById('oh-tpl-modal').style.display = 'flex';
    document.getElementById('oh-tpl-form-wrap').style.display = 'none';
    _editingTemplateId = null;
    loadTemplates();
  }
  function closeTemplateMgr() { document.getElementById('oh-tpl-modal').style.display = 'none'; }

  async function loadTemplates() {
    const list = document.getElementById('oh-tpl-list');
    list.innerHTML = '<div class="text-dim" style="font-size:12px">Loading…</div>';
    const r = await fetch('/api/overhead-crew/templates');
    const tpls = await r.json();
    if (!tpls.length) {
      list.innerHTML = '<div class="oh-empty">No templates at this time.' + (CAN_EDIT ? ' Click <strong>+ New Template</strong>.' : '') + '</div>';
      return;
    }
    list.innerHTML = '';
    const dowName = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
    tpls.forEach(t => {
      const row = document.createElement('div');
      row.className = 'oh-tpl-row' + (t.is_active ? '' : ' disabled');
      const days = (t.days_of_week || []).map(n => dowName[n]).join(', ') || 'No days';
      const time = (t.in_time || t.out_time) ? `${t.in_time || '--'}–${t.out_time || '--'}` : '';
      const pos  = t.position_name ? escapeHtml(t.position_name) : '<em>any position</em>';
      row.innerHTML = `
        <div>
          <div class="tpl-name">${escapeHtml(t.name)} · ${t.quantity}× ${pos}</div>
          <div class="tpl-sub">${days}${time ? ' · ' + escapeHtml(time) : ''}${t.is_active ? '' : ' · INACTIVE'}</div>
        </div>
        ${CAN_EDIT ? '' : `<button class="btn btn-xs btn-ghost" onclick="window.__overhead.editTemplate(${t.id})" title="Times, days and date range">View</button>`}
        <div class="oh-write-only" style="display:flex;gap:6px">
          <button class="btn btn-xs btn-ghost"        onclick="window.__overhead.runTemplate(${t.id})">Run Now</button>
          <button class="btn btn-xs btn-ghost"        onclick="window.__overhead.editTemplate(${t.id})">Edit</button>
          <button class="btn btn-xs btn-danger-ghost" onclick="window.__overhead.deleteTemplate(${t.id})">×</button>
        </div>
      `;
      row._template = t;
      list.appendChild(row);
    });
  }
  function buildTemplatePositionSelect(selectedId) {
    buildPositionSelect(document.getElementById('oh-tpl-position'),
                        selectedId, '— Any position —');
  }
  function buildTemplateProjectSelect(selectedId) {
    const sel = document.getElementById('oh-tpl-project');
    sel.innerHTML = '<option value="">— Default sub-group name (Overhead) —</option>';
    if (!_projects) return;
    _projects.filter(p => !p.archived).forEach(p => {
      const opt = document.createElement('option');
      opt.value = p.name;
      opt.textContent = p.name;
      if (p.name === selectedId) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  function startNewTemplate() {
    _editingTemplateId = null;
    populateTemplateForm({});
    document.getElementById('oh-tpl-form-wrap').style.display = '';
  }
  function editTemplate(tid) {
    const list = document.getElementById('oh-tpl-list');
    const row  = Array.from(list.children).find(r => r._template && r._template.id === tid);
    if (!row) return;
    _editingTemplateId = tid;
    populateTemplateForm(row._template);
    document.getElementById('oh-tpl-form-wrap').style.display = '';
    document.getElementById('oh-tpl-form-wrap').scrollIntoView({behavior:'smooth', block:'start'});
  }
  function populateTemplateForm(t) {
    buildTemplatePositionSelect(t.position_id);
    buildTemplateProjectSelect(t.default_group_name || '');
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v == null ? '' : v; };
    set('oh-tpl-name',     t.name);
    // (oh-tpl-position is set by buildTemplatePositionSelect above)
    set('oh-tpl-qty',      t.quantity || 1);
    set('oh-tpl-in',       t.in_time);
    set('oh-tpl-out',      t.out_time);
    set('oh-tpl-bs',       t.break_start);
    set('oh-tpl-be',       t.break_end);
    set('oh-tpl-b2s',      t.break2_start);
    set('oh-tpl-b2e',      t.break2_end);
    set('oh-tpl-start',    t.start_date);
    set('oh-tpl-end',      t.end_date);
    document.getElementById('oh-tpl-active').checked = (t.is_active === undefined ? true : !!t.is_active);
    const daysSet = new Set((t.days_of_week || []).map(n => parseInt(n)));
    document.querySelectorAll('#oh-tpl-dow label').forEach(lbl => {
      const cb = lbl.querySelector('input');
      cb.checked = daysSet.has(parseInt(cb.value));
      lbl.classList.toggle('checked', cb.checked);
    });
  }
  function cancelTemplateForm() {
    document.getElementById('oh-tpl-form-wrap').style.display = 'none';
    _editingTemplateId = null;
  }
  async function saveTemplate() {
    const days = Array.from(document.querySelectorAll('#oh-tpl-dow input:checked')).map(cb => parseInt(cb.value));
    const payload = {
      name:                   document.getElementById('oh-tpl-name').value.trim(),
      position_id:            document.getElementById('oh-tpl-position').value || null,
      quantity:               parseInt(document.getElementById('oh-tpl-qty').value) || 1,
      days_of_week:           days,
      start_date:             document.getElementById('oh-tpl-start').value || null,
      end_date:               document.getElementById('oh-tpl-end').value || null,
      in_time:                document.getElementById('oh-tpl-in').value.trim(),
      out_time:               document.getElementById('oh-tpl-out').value.trim(),
      break_start:            document.getElementById('oh-tpl-bs').value.trim(),
      break_end:              document.getElementById('oh-tpl-be').value.trim(),
      break2_start:           document.getElementById('oh-tpl-b2s').value.trim(),
      break2_end:             document.getElementById('oh-tpl-b2e').value.trim(),
      default_group_name:     document.getElementById('oh-tpl-project').value.trim() || 'Overhead',
      is_active:              document.getElementById('oh-tpl-active').checked,
    };
    if (!payload.name) { alert('The template name is necessary.'); return; }
    const url = _editingTemplateId
      ? `/api/overhead-crew/templates/${_editingTemplateId}`
      : '/api/overhead-crew/templates';
    const fn = _editingTemplateId ? putJSON : postJSON;
    const res = await fn(url, payload);
    if (!res || !res.success) { alert('The save was not successful: ' + ((res && res.error) || 'unknown')); return; }
    cancelTemplateForm();
    if (res.pruned) {
      showSaveToast(`✓ Saved · removed ${res.pruned} future line${res.pruned === 1 ? '' : 's'} that are not in the new range`);
    } else {
      showSaveToast('✓ Template saved');
    }
    await loadTemplates();
    // The visible schedule may now be missing rows the template covered —
    // refresh it so the UI matches the new state.
    if (res.pruned) await load();
  }
  async function deleteTemplate(tid) {
    if (!confirm('Delete this recurring template? The requests that it made stay.')) return;
    const res = await delJSON(`/api/overhead-crew/templates/${tid}`);
    if (!res || !res.success) { alert('The delete was not successful.'); return; }
    await loadTemplates();
  }
  async function runTemplate(tid) {
    const fromVal = document.getElementById('oh-from').value;
    const toVal   = document.getElementById('oh-to').value;
    if (!fromVal || !toVal) { alert('First, set the From / To filter.'); return; }
    if (!confirm(`Make the labor lines of this template for its weekdays from ${fromVal} to ${toVal}?`)) return;
    const res = await postJSON('/api/overhead-crew/templates/generate', {
      template_id: tid, from: fromVal, to: toVal,
    });
    if (!res || !res.success) { alert('The lines were not made.'); return; }
    alert(`Made ${res.requests_created} labor line(s)` +
          (res.groups_created ? ` and ${res.groups_created} new sub-group(s)` : '') +
          (res.skipped ? ` (did not make ${res.skipped} duplicate(s))` : ''));
    closeTemplateMgr();
    await load();
  }
  async function promptGenerate() {
    const fromVal = document.getElementById('oh-from').value;
    const toVal   = document.getElementById('oh-to').value;
    if (!fromVal || !toVal) { alert('First, set the From / To filter.'); return; }
    if (!confirm(
      `Make labor lines from all active recurring templates ` +
      `for their weekdays from ${fromVal} to ${toVal}?\n\n` +
      `The app does not make a line if there is a line with the same date, position and times.`
    )) return;
    const res = await postJSON('/api/overhead-crew/templates/generate', { from: fromVal, to: toVal });
    if (!res || !res.success) { alert('The lines were not made.'); return; }
    alert(`Made ${res.requests_created} labor line(s)` +
          (res.groups_created ? ` and ${res.groups_created} new sub-group(s)` : '') +
          (res.skipped ? ` (did not make ${res.skipped} duplicate(s))` : ''));
    await load();
  }

  /* Day-of-week pill toggles */
  document.addEventListener('change', e => {
    if (e.target && e.target.matches('#oh-tpl-dow input')) {
      e.target.closest('label').classList.toggle('checked', e.target.checked);
    }
  });

  /* ── Wire up ─────────────────────────────────────────────────── */

  window.__overhead = {
    load,
    addDayPrompt,
    openAddGroup,
    closeAddGroup,
    onAddGroupProjectChange,
    confirmAddGroup,
    changeGroupProject,
    deleteGroup,
    changeGroupDate,
    deleteDay,
    addRequest,
    removeRequest,
    toggleQuickFill,
    applyQuickFill,
    toggleSummary,
    openProjectMgr,
    closeProjectMgr,
    startNewProject,
    editProject,
    cancelProjectForm,
    saveProject,
    archiveProject,
    openTemplateMgr,
    closeTemplateMgr,
    startNewTemplate,
    editTemplate,
    cancelTemplateForm,
    saveTemplate,
    deleteTemplate,
    runTemplate,
    promptGenerate,
  };

  document.addEventListener('DOMContentLoaded', () => {
    setDefaultRange();
    document.getElementById('oh-from').addEventListener('change', onRangeChange);
    document.getElementById('oh-to').addEventListener('change', onRangeChange);
    load();
  });
})();
