/* The Asset Approvals page (templates/asset_approvals.html). */
function applyRange() {
  const s = document.getElementById('range-start').value;
  const e = document.getElementById('range-end').value;
  const p = new URLSearchParams();
  if (s) p.set('start', s);
  if (e) p.set('end',   e);
  window.location.search = '?' + p.toString();
}
function presetRange(days) {
  // Always anchored to today — pressing twice does NOT advance further.
  // Use the Prev/Next pager to skip past today by a window-width step.
  // Negative days = look-back window (today − N days through today); the
  // server includes archived shows whenever the window starts in the past.
  const today = new Date();
  const other = new Date(today); other.setDate(today.getDate() + days);
  const fmt = d => localIsoDate(d);
  document.getElementById('range-start').value = fmt(days < 0 ? other : today);
  document.getElementById('range-end').value   = fmt(days < 0 ? today : other);
  applyRange();
}
function shiftRange(direction) {
  // Slide the current window forward (+1) or back (-1) by its own span,
  // so repeated clicks step through page after page of shows.
  const startEl = document.getElementById('range-start');
  const endEl   = document.getElementById('range-end');
  const s = startEl.value;
  const e = endEl.value;
  if (!s || !e) return;
  const start = new Date(s);
  const end   = new Date(e);
  if (isNaN(start.getTime()) || isNaN(end.getTime())) return;
  // Span in whole days, inclusive — the same arithmetic the server uses.
  const spanDays = Math.max(1, Math.round((end - start) / 86400000));
  const stepMs = direction * (spanDays + 1) * 86400000;  // +1 so windows don't share an edge
  const newStart = new Date(start.getTime() + stepMs);
  const newEnd   = new Date(end.getTime()   + stepMs);
  const fmt = d => d.toISOString().slice(0,10);
  startEl.value = fmt(newStart);
  endEl.value   = fmt(newEnd);
  applyRange();
}
function toggleShow(head) {
  const card = head.parentElement;
  card.classList.toggle('collapsed');
  _persistExpandedState(card);
}

// ── "Hide shows with no requests" filter ─────────────────────────
// Purely client-side declutter of the "No requests" empties. Persisted
// in sessionStorage so it survives the full-page reloads that approve /
// add / remove actions trigger.
const _APPR_HIDE_EMPTY_KEY = 'apprHideEmpty';
function _applyHideEmpty(on) {
  const list = document.getElementById('appr-list');
  if (list) list.classList.toggle('hide-empty', on);
  // If the filter hid every card, show a gentle note instead of a blank page.
  const note = document.getElementById('appr-hide-empty-note');
  if (note && list) {
    const anyVisible = !!list.querySelector('.appr-show[data-has-any="1"]');
    note.style.display = (on && !anyVisible) ? '' : 'none';
  }
}
function toggleHideEmpty() {
  const on = document.getElementById('hide-empty').checked;
  try { sessionStorage.setItem(_APPR_HIDE_EMPTY_KEY, on ? '1' : '0'); } catch (_) {}
  _applyHideEmpty(on);
}

// ── Expanded-section persistence ─────────────────────────────────
// Actions in this view (approve, remove, add, save price…) trigger a
// page reload to refresh totals and approval badges. Without this,
// every action would re-collapse the show the user was working in.
// Stash the set of expanded show IDs in sessionStorage and rehydrate
// after reload so the user's place is preserved across the session.
const _APPR_EXPANDED_KEY = 'apprExpandedShowIds';
function _getExpandedSet() {
  try { return new Set(JSON.parse(sessionStorage.getItem(_APPR_EXPANDED_KEY) || '[]')); }
  catch (_) { return new Set(); }
}
function _persistExpandedState(card) {
  const id = card.dataset.showId;
  if (!id) return;
  const set = _getExpandedSet();
  if (card.classList.contains('collapsed')) set.delete(id);
  else set.add(id);
  try { sessionStorage.setItem(_APPR_EXPANDED_KEY, JSON.stringify([...set])); } catch (_) {}
}
document.addEventListener('DOMContentLoaded', () => {
  // Rehydrate the "hide empty" filter.
  let hideEmpty = false;
  try { hideEmpty = sessionStorage.getItem(_APPR_HIDE_EMPTY_KEY) === '1'; } catch (_) {}
  const cb = document.getElementById('hide-empty');
  if (cb) cb.checked = hideEmpty;
  _applyHideEmpty(hideEmpty);

  // No saved state this session: open the pending shows when there are few.
  let saved = null;
  try { saved = sessionStorage.getItem(_APPR_EXPANDED_KEY); } catch (_) {}
  if (saved === null) {
    const pending = document.querySelectorAll('.appr-show.is-pending');
    if (pending.length && pending.length <= 5) pending.forEach(card => card.classList.remove('collapsed'));
  } else {
    const set = _getExpandedSet();
    document.querySelectorAll('.appr-show').forEach(card => {
      if (set.has(card.dataset.showId)) card.classList.remove('collapsed');
    });
  }
  _flagOverbooked();
});
function expandAllShows(open) {
  const cards = [...document.querySelectorAll('.appr-show')]
    .filter(card => card.offsetParent !== null);   // skip ones the filter hid
  cards.forEach(card => card.classList.toggle('collapsed', !open));
  const set = _getExpandedSet();
  cards.forEach(card => open ? set.add(card.dataset.showId) : set.delete(card.dataset.showId));
  try { sessionStorage.setItem(_APPR_EXPANDED_KEY, JSON.stringify([...set])); } catch (_) {}
}
// Overbooked lines (today onward): a chip on each line booked at a type's
// peak, and a dot on its show's header. Display only — approving and the
// override rules are unchanged.
function _apprShortDate(iso) {
  const m = /^\d{4}-(\d{2})-(\d{2})$/.exec(iso || '');
  return m ? `${Number(m[1])}/${Number(m[2])}` : String(iso || '');
}
async function _flagOverbooked() {
  let list;
  try {
    const r = await fetch('/api/asset-types/overbooked', {headers: {'X-Requested-With': 'XMLHttpRequest'}});
    if (!r.ok) return;
    list = (await r.json()).overbooked || [];
  } catch (_) { return; }
  // show_assets line id → [{type, shows on it at the peak}]
  const byLine = new Map();
  list.forEach(t => (t.shows || []).forEach(b => {
    if (!byLine.has(String(b.id))) byLine.set(String(b.id), []);
    byLine.get(String(b.id)).push({t, b});
  }));
  document.querySelectorAll('.appr-show').forEach(card => {
    let flagged = false;
    card.querySelectorAll('tr[data-sa-id]').forEach(tr => {
      const hits = (byLine.get(tr.dataset.saId) || [])
        .filter(h => String(h.b.show_id) === card.dataset.showId);
      const cell = tr.querySelector('.appr-item-cell');
      if (!hits.length || !cell) return;
      flagged = true;
      hits.forEach(({t}) => {
        const chip = document.createElement('span');
        chip.className = 'appr-ob-chip';
        const own = String(t.type_id) === tr.dataset.typeId;
        chip.textContent = `⚠ ${own ? '' : t.type_name + ' '}${t.peak_over} too many on ${_apprShortDate(t.peak_date)}`;
        const others = [...new Set((t.shows || [])
          .filter(b => String(b.show_id) !== card.dataset.showId)
          .map(b => b.show_name || ('Show #' + b.show_id)))];
        chip.title = `${t.type_name}: ${t.peak_qty} booked / ${t.usable} usable on ${t.peak_date}`
          + (others.length ? ` — also on ${others.join(', ')}` : '');
        cell.appendChild(chip);
      });
    });
    if (flagged) {
      const badge = card.querySelector('.appr-show-head .appr-show-badge:not(.past)');
      const dot = document.createElement('span');
      dot.className = 'appr-ob-dot';
      dot.title = 'This show has overbooked lines';
      if (badge) badge.after(dot);
    }
  });
}
async function approveShow(showId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  const r = await fetch(`/shows/${showId}/assets/approve`, {method: 'POST'});
  const d = await r.json();
  if (!r.ok) { alert(d.error || 'The approval was not successful'); return; }
  location.reload();
}
async function unapproveShow(showId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  if (!confirm('Remove the approval of this show?')) return;
  const r = await fetch(`/shows/${showId}/assets/unapprove`, {method: 'POST'});
  if (!r.ok) { alert('Unapprove was not successful'); return; }
  location.reload();
}
async function savePrice(input, showId, saId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  const newPrice = parseFloat(input.value);
  if (isNaN(newPrice) || newPrice < 0) { input.value = input.dataset.original; return; }
  const r = await fetch(`/shows/${showId}/assets/${saId}/price`, {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({locked_price: newPrice}),
  });
  if (!r.ok) { alert('The price was not saved'); input.value = input.dataset.original; return; }
  input.dataset.original = newPrice.toFixed(2);
  // Update line total + override styling + restore-button visibility
  const tr = input.closest('tr');
  const qty = parseInt(tr.dataset.qty || '1', 10);
  tr.querySelector('.appr-line-total').textContent = '$' + (newPrice * qty).toFixed(2);
  const addTime = parseFloat(input.dataset.addTimePrice);
  const restoreBtn = tr.querySelector('.appr-restore-btn');
  const isOverride = !isNaN(addTime) && Math.abs(newPrice - addTime) >= 0.005;
  input.classList.toggle('overridden', isOverride);
  if (restoreBtn) restoreBtn.style.display = isOverride ? '' : 'none';
}

/* Edit a line's rental period. Sends BOTH dates; the changed field wins when
   the range inverts (moving start past end pulls end along, and vice versa).
   The server validates against the show's load-in → load-out window, re-checks
   availability / unit conflicts, and re-locks the rate-card price for the new
   duration — the price cell and line total update in place. */
async function saveRentalDates(input, showId, saId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  const tr = input.closest('tr');
  const startInp = tr.querySelector('.appr-date-input[data-field="rental_start"]');
  const endInp   = tr.querySelector('.appr-date-input[data-field="rental_end"]');
  const revert = () => {
    startInp.value = startInp.dataset.orig;
    endInp.value   = endInp.dataset.orig;
  };
  if (!startInp.value || !endInp.value) { revert(); return; }
  // Keep the range valid by pulling the other bound along with the edit.
  if (startInp.value > endInp.value) {
    if (input === startInp) endInp.value = startInp.value;
    else startInp.value = endInp.value;
  }
  const r = await fetch(`/shows/${showId}/assets/${saId}`, {
    method: 'PUT',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({rental_start: startInp.value, rental_end: endInp.value}),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    alert(d.error || 'The rental period was not saved');
    revert();
    return;
  }
  startInp.dataset.orig = startInp.value;
  endInp.dataset.orig   = endInp.value;
  // The new window re-locks the rate-card price — refresh the price cell,
  // restore-button state, and line total (mirrors savePrice/restorePrice).
  const priceInput = tr.querySelector('.appr-price-input');
  if (priceInput && d.locked_price !== undefined && d.locked_price !== null) {
    const newPrice = Number(d.locked_price);
    priceInput.value = newPrice.toFixed(2);
    priceInput.dataset.original = newPrice.toFixed(2);
    priceInput.dataset.addTimePrice = newPrice.toFixed(2);
    priceInput.classList.remove('overridden');
    const restoreBtn = tr.querySelector('.appr-restore-btn');
    if (restoreBtn) restoreBtn.style.display = 'none';
    const qty = parseInt(tr.dataset.qty || '1', 10);
    tr.querySelector('.appr-line-total').textContent = '$' + (newPrice * qty).toFixed(2);
  }
}

async function restorePrice(btn, showId, saId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  const tr = btn.closest('tr');
  const input = tr.querySelector('.appr-price-input');
  const addTime = parseFloat(input.dataset.addTimePrice);
  if (isNaN(addTime)) { alert('There is no initial price for this line.'); return; }
  btn.disabled = true;
  const orig = btn.textContent;
  btn.textContent = '…';
  try {
    const r = await fetch(`/shows/${showId}/assets/${saId}/reset-price`, {
      method: 'POST',
      headers: {'X-Requested-With': 'XMLHttpRequest'},
    });
    const d = await r.json();
    if (!r.ok || !d.success) {
      alert(d.error || 'The restore was not successful');
      btn.textContent = orig;
      btn.disabled = false;
      return;
    }
    const newPrice = Number(d.new_price);
    input.value = newPrice.toFixed(2);
    input.dataset.original = newPrice.toFixed(2);
    input.classList.remove('overridden');
    const qty = parseInt(tr.dataset.qty || '1', 10);
    tr.querySelector('.appr-line-total').textContent = '$' + (newPrice * qty).toFixed(2);
    btn.style.display = 'none';
  } catch (e) {
    alert('Network error');
    btn.textContent = orig;
    btn.disabled = false;
  }
}
async function removeAsset(showId, saId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  if (!confirm('Remove this asset from the show? This resets the approval.')) return;
  const r = await fetch(`/shows/${showId}/assets/${saId}`, {method: 'DELETE'});
  if (!r.ok) { alert('The remove was not successful'); return; }
  location.reload();
}
async function removeExternal(showId, erId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  if (!confirm('Remove this external rental? This resets the approval.')) return;
  const r = await fetch(`/shows/${showId}/external-rentals/${erId}`, {method: 'DELETE'});
  if (!r.ok) { alert('The remove was not successful'); return; }
  location.reload();
}
// ── Add Asset to Show (Approvals) ────────────────────────────────
let _apprAllTypes = null;
let _apprCurrentShowId = null;
let _apprCurrentTypeId = null;
let _apprAvailData = null;
let _apprCurrentIsSystem = false;
let _apprAvailSeq = 0;
let _apprDefaultStart = '';
let _apprDefaultEnd   = '';

async function _loadApprAssetTypes() {
  if (_apprAllTypes) return _apprAllTypes;
  // include_hidden: the approval portal IS the authority for restricted
  // assets, so the manager needs to see types flagged "hide from advance
  // picker" here even though the show-page picker doesn't show them.
  const r = await fetch('/api/asset-types?include_hidden=1');
  _apprAllTypes = await r.json();
  // Populate category filter
  const sel = document.getElementById('appr-asset-cat-filter');
  const cats = [...new Set(_apprAllTypes.map(t => t.category_name).filter(Boolean))];
  cats.forEach(c => { const o = document.createElement('option'); o.value = c; o.textContent = c; sel.appendChild(o); });
  return _apprAllTypes;
}

async function openAddAsset(showId, defaultStart, defaultEnd) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  _apprCurrentShowId = showId;
  _apprDefaultStart  = defaultStart || '';
  _apprDefaultEnd    = defaultEnd   || '';
  document.getElementById('appr-asset-search-input').value = '';
  document.getElementById('appr-asset-cat-filter').value   = '';
  document.getElementById('appr-asset-search-results').innerHTML = '';
  // Show name for modal header
  const showCard = document.querySelector(`.appr-show[data-show-id="${showId}"] .appr-show-name`);
  document.getElementById('appr-search-show-name').textContent = showCard?.textContent || '';
  document.getElementById('appr-asset-search-modal').style.display = 'flex';
  await _loadApprAssetTypes();
  renderApprAssetResults('', '');
  setTimeout(() => document.getElementById('appr-asset-search-input').focus(), 80);
}

function closeApprAssetSearch() { document.getElementById('appr-asset-search-modal').style.display = 'none'; }
function closeApprAssetAdd() {
  document.getElementById('appr-asset-add-modal').style.display = 'none';
  ++_apprAvailSeq;   // a late availability response must not touch the closed dialog
  _apprAvailData = null;
}

function filterApprAssets() {
  const q   = document.getElementById('appr-asset-search-input').value;
  const cat = document.getElementById('appr-asset-cat-filter').value;
  renderApprAssetResults(q, cat);
}

function renderApprAssetResults(q, cat) {
  const container = document.getElementById('appr-asset-search-results');
  const lq = (q || '').toLowerCase().trim();
  const filtered = (_apprAllTypes || []).filter(t => {
    if (cat && t.category_name !== cat) return false;
    if (!lq) return true;
    const hay = [t.name, t.category_name, t.manufacturer, t.model].join(' ').toLowerCase();
    return hay.includes(lq);
  });
  if (!filtered.length) { container.innerHTML = '<p style="padding:20px;text-align:center;color:var(--text-dim)">No items found.</p>'; return; }

  // Lower score wins — name beats model beats manufacturer beats other.
  function score(t) {
    if (!lq) return 0;
    const n = (t.name||'').toLowerCase();
    const m = (t.model||'').toLowerCase();
    const mfr = (t.manufacturer||'').toLowerCase();
    if (n.startsWith(lq))  return 0;
    if (n.includes(lq))    return 1;
    if (m.startsWith(lq))  return 2;
    if (m.includes(lq))    return 3;
    if (mfr.includes(lq))  return 4;
    return 5;
  }

  const renderCard = (t) => {
    const rate = t.is_consumable
      ? `$${Number(t.rental_cost||0).toFixed(2)}/item`
      : `$${Number(t.rental_cost||0).toFixed(2)}/day`;
    return `<button class="btn btn-ghost btn-sm" style="text-align:left;white-space:normal"
             onclick="selectApprAssetType(${t.id},'${escJsAttr(t.name)}',${t.rental_cost||0},${t.weekly_rate||0},${t.is_system?1:0},${t.is_consumable?1:0})">
      <div style="font-weight:500">${_esc(t.name)}</div>
      ${t.manufacturer ? `<div style="font-size:10px;color:var(--text-dim)">${_esc(t.manufacturer)} ${_esc(t.model||'')}</div>` : ''}
      <div style="font-size:10px;color:var(--text-dim)">${rate}${t.is_consumable?' · consumable':''}</div>
    </button>`;
  };

  let html = '<div style="display:flex;flex-direction:column;gap:10px">';
  if (lq) {
    // Search mode: flat list, relevance-ranked.
    const ranked = filtered.slice().sort((a, b) => {
      const sa = score(a), sb = score(b);
      if (sa !== sb) return sa - sb;
      return (a.name || '').localeCompare(b.name || '');
    });
    html += '<div style="display:flex;flex-wrap:wrap;gap:5px">';
    ranked.forEach(t => { html += renderCard(t); });
    html += '</div>';
  } else {
    // Browse mode: group by category.
    const byCat = {};
    filtered.forEach(t => { if (!byCat[t.category_name]) byCat[t.category_name] = []; byCat[t.category_name].push(t); });
    for (const [c, items] of Object.entries(byCat)) {
      html += `<div><div style="font-size:10px;font-weight:700;letter-spacing:.08em;color:var(--text-dim);margin-bottom:4px;text-transform:uppercase">${_esc(c)}</div><div style="display:flex;flex-wrap:wrap;gap:5px">`;
      items.forEach(t => { html += renderCard(t); });
      html += '</div></div>';
    }
  }
  html += '</div>';
  container.innerHTML = html;
}

async function selectApprAssetType(typeId, label, price, weeklyRate, isSystem, isConsumable) {
  _apprCurrentTypeId = typeId;
  _apprAvailData = null;
  document.getElementById('appr-add-type-id').value = typeId;
  document.getElementById('appr-add-show-id').value = _apprCurrentShowId;
  document.getElementById('appr-add-title').textContent = label;
  document.getElementById('appr-add-qty').value = 1;
  document.getElementById('appr-add-notes').value = '';
  // Default to the show window AND bound the pickers to it — rentals may not
  // extend past the show's load-in → load-out dates.
  const apprStartInp = document.getElementById('appr-add-start');
  const apprEndInp   = document.getElementById('appr-add-end');
  apprStartInp.value = _apprDefaultStart;
  apprEndInp.value   = _apprDefaultEnd;
  [apprStartInp, apprEndInp].forEach(inp => {
    if (_apprDefaultStart) inp.min = _apprDefaultStart; else inp.removeAttribute('min');
    if (_apprDefaultEnd)   inp.max = _apprDefaultEnd;   else inp.removeAttribute('max');
  });

  // Smart price — mirrors _compute_locked_price() in app.py (smart-cap
  // weeks; consumables flat per item), on the show's Performance Company
  // rate when this type has one (3.8.0). The server treats a price that
  // differs from its own as an approver override, so this must match it.
  document.getElementById('appr-add-price').value = '';
  let cr = null;
  try {
    const rr = await fetch(`/shows/${_apprCurrentShowId}/assets`, {headers: {'X-Requested-With': 'XMLHttpRequest'}});
    if (rr.ok) {
      const ad = await rr.json();
      // The card in effect on the line's start date (3.19.0 periods).
      const cards = (ad.company_rate_periods || {})[String(typeId)];
      const d = _apprDefaultStart || localTodayIso();
      cr = cards ? (cards.find(c => (!c.start || c.start <= d) && (!c.end || d <= c.end)) || null)
                 : ((ad.company_rates || {})[String(typeId)] || null);
    }
  } catch (e) {}
  const dailyRate = Number(cr ? cr.daily : price) || 0;
  const wkRate    = Number(cr ? cr.weekly : weeklyRate) || 0;
  let calcPrice = dailyRate;
  if (!isConsumable) {
    let days = 1;
    if (_apprDefaultStart && _apprDefaultEnd) {
      const d1 = new Date(_apprDefaultStart), d2 = new Date(_apprDefaultEnd);
      if (!isNaN(d1) && !isNaN(d2)) days = Math.max(1, Math.round((d2 - d1) / 86400000) + 1);
    }
    if (wkRate > 0 && dailyRate > 0) {
      calcPrice = Math.floor(days / 7) * wkRate + Math.min((days % 7) * dailyRate, wkRate);
    } else if (wkRate > 0) {
      calcPrice = Math.ceil(days / 7) * wkRate;
    } else {
      calcPrice = dailyRate * days;
    }
  }
  document.getElementById('appr-add-price').value = calcPrice.toFixed(2);
  const apprRateNote = document.getElementById('appr-add-rate-note');
  if (apprRateNote) {
    apprRateNote.textContent = cr ? `${cr.company} company rate` : '';
    apprRateNote.style.display = cr ? '' : 'none';
  }

  // Reset unit picker before fetching availability.
  const apprUnitRow = document.getElementById('appr-add-unit-row');
  const apprUnitSel = document.getElementById('appr-add-unit');
  if (apprUnitRow) apprUnitRow.style.display = 'none';
  if (apprUnitSel) apprUnitSel.innerHTML = '<option value="">Any available unit (from pool)</option>';
  const apprQty = document.getElementById('appr-add-qty');
  if (apprQty) { apprQty.readOnly = false; apprQty.style.opacity = ''; }

  closeApprAssetSearch();
  document.getElementById('appr-asset-add-modal').style.display = 'flex';

  _apprCurrentIsSystem = !!isSystem;
  await _refreshApprAvailability();
}

// Fetch availability for the current type using the dates in the modal, then
// refresh the stock line, unit picker, and overbook warning. Called on modal
// open AND on every rental-date change — availability is date-range dependent,
// so narrowing the range can free up units.
async function _refreshApprAvailability() {
  const typeId = _apprCurrentTypeId;
  const availDiv = document.getElementById('appr-avail-info');
  if (!typeId || !availDiv) return;
  if (_apprCurrentIsSystem) {
    ++_apprAvailSeq;   // drop a still-pending response for the item picked before
    _apprAvailData = null;
    availDiv.innerHTML = '<span style="color:var(--accent)">System — no unit limit.</span>';
    updateApprAddState();
    return;
  }
  const seq = ++_apprAvailSeq;
  _apprAvailData = null;
  availDiv.textContent = 'Checking availability…';
  const unitSel = document.getElementById('appr-add-unit');
  const prevUnit = unitSel ? unitSel.value : '';
  try {
    const start = document.getElementById('appr-add-start').value;
    const end   = document.getElementById('appr-add-end').value;
    const r = await fetch(`/api/asset-types/${typeId}/availability?start=${start}&end=${end}`);
    const av = await r.json();
    if (seq !== _apprAvailSeq) return; // superseded by a newer date change
    _apprAvailData = av;
    if (av.unlimited) {
      availDiv.textContent = 'Consumable — no stock limit.';
    } else {
      const avClass = av.available > 2 ? 'color:var(--ok-text)' : (av.available > 0 ? 'color:var(--warn-text)' : 'color:var(--bad-text)');
      availDiv.innerHTML =
        `Stock: ${av.total_items} total · ${av.in_maintenance} maintenance · ${av.reserve_count} reserved · ${av.total_reserved} allocated — ` +
        `<strong style="${avClass}">${av.available} available</strong>`;
    }
    fillUnitPicker('appr-add-unit-row', 'appr-add-unit', av);
    // Keep a previously pinned unit if it's still selectable for the new dates.
    if (prevUnit && unitSel) {
      const opt = unitSel.querySelector(`option[value="${prevUnit}"]`);
      if (opt && !opt.disabled) unitSel.value = prevUnit;
    }
    onApprUnitChange(); // syncs qty lock + overbook warning to the picker
  } catch(e) {
    if (seq === _apprAvailSeq) availDiv.textContent = '';
    updateApprAddState();
  }
}
document.getElementById('appr-add-start')?.addEventListener('change', _refreshApprAvailability);
document.getElementById('appr-add-end')?.addEventListener('change', _refreshApprAvailability);

function onApprUnitChange() {
  const sel = document.getElementById('appr-add-unit');
  const qtyInput = document.getElementById('appr-add-qty');
  if (!sel || !qtyInput) return;
  if (sel.value) {
    qtyInput.value = 1;
    qtyInput.readOnly = true;
    qtyInput.style.opacity = '.6';
  } else {
    qtyInput.readOnly = false;
    qtyInput.style.opacity = '';
  }
  updateApprAddState();
}

function updateApprAddState() {
  const av  = _apprAvailData;
  const qty = parseInt(document.getElementById('appr-add-qty').value) || 1;
  const warn = document.getElementById('appr-overbook-warning');
  if (!warn) return;
  if (av && !av.unlimited && av.available !== undefined && av.available !== null) {
    const wouldRemain = av.available - qty;
    warn.style.display = wouldRemain < 0 ? '' : 'none';
  } else {
    warn.style.display = 'none';
  }
}

async function submitApprAsset() {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  const showId = document.getElementById('appr-add-show-id').value;
  const typeId = document.getElementById('appr-add-type-id').value;
  const unitSel = document.getElementById('appr-add-unit');
  const pinnedUnitId = unitSel && unitSel.value ? parseInt(unitSel.value, 10) : null;
  let qty = parseInt(document.getElementById('appr-add-qty').value) || 1;
  if (pinnedUnitId) qty = 1;
  const price  = parseFloat(document.getElementById('appr-add-price').value) || 0;
  const start  = document.getElementById('appr-add-start').value;
  const end    = document.getElementById('appr-add-end').value;
  const notes  = document.getElementById('appr-add-notes').value;

  // The overbook warning is showing → this add is a deliberate override.
  const warn = document.getElementById('appr-overbook-warning');
  const overriding = !!(warn && warn.style.display !== 'none');
  if (overriding && !confirm('This overbooks the asset for these dates. Do you want to add it?')) return;

  const btn = document.getElementById('appr-add-submit-btn');
  btn.disabled = true;
  const payload = {asset_type_id: typeId, quantity: qty, locked_price: price,
                   rental_start: start, rental_end: end, notes};
  if (pinnedUnitId) payload.asset_item_id = pinnedUnitId;
  if (overriding) payload.override_availability = true;
  const r = await fetch(`/shows/${showId}/assets`, {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(payload)
  });
  btn.disabled = false;
  if (!r.ok) {
    const e = await r.json();
    alert(e.error || 'The asset was not added');
    return;
  }
  closeApprAssetAdd();
  location.reload();
}

function openAddExternal(showId) {
  if (window.READONLY_VIEW) return;   // read-only account: never write
  document.getElementById('ext-show-id').value = showId;
  document.getElementById('ext-desc').value = '';
  document.getElementById('ext-cost').value = '';
  document.getElementById('ext-pdf').value = '';
  document.getElementById('ext-modal').style.display = 'flex';
}
function closeExt() { document.getElementById('ext-modal').style.display = 'none'; }
async function submitExt(ev) {
  ev.preventDefault();
  if (window.READONLY_VIEW) return;   // read-only account: never write
  const showId = document.getElementById('ext-show-id').value;
  const fd = new FormData();
  fd.append('description', document.getElementById('ext-desc').value);
  fd.append('cost', document.getElementById('ext-cost').value);
  const f = document.getElementById('ext-pdf').files[0];
  if (f) fd.append('pdf', f);
  const r = await fetch(`/shows/${showId}/external-rentals`, {method: 'POST', body: fd});
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    alert(e.error || 'The addition was not successful');
    return;
  }
  closeExt();
  location.reload();
}
