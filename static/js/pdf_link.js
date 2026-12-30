/* 3·2·1→Theater — PDF form builder: find the source of a box by its label.
   Pure functions (no DOM, no fetch): templates/pdf_template_edit.html calls
   them, and `node static/js/pdf_link.js` runs the self-test at the end.

   A link is only a SUGGESTION that the builder writes into the box's own
   source_key, where a person sees it. Nothing guesses when a form is printed.
   When in doubt, give no link: a blank box is seen, a wrong value is not. */
(function (root) {
  'use strict';
  const norm = s => String(s || '').toLowerCase().replace(/&/g, ' and ').replace(/e-mail/g, 'email')
    .replace(/[^a-z0-9]+/g, ' ').trim();

  // Boxes a person completes by hand, whatever other words the label has.
  const BY_HAND = /\b(signature|signed|sign here|badge|license|licence|inspector|marshal|account|zip|postal|address|city|state|fax|office use|permit (no|number)|job title|initials?|weather|insurance)\b/;
  const PM = '(pm|production manager|event manager|show manager|contact|contact person|responsible (person|party)|applicant|on site contact|onsite contact)';
  // First match wins, so the exact ones come first.
  const FIRE = [
    [/\b(fire watch|fire guard|fire safety) (manager|supervisor|coordinator)\b/, 'fw:manager_name', /phone|email|mobile|cell/],
    [new RegExp(`\\b${PM}\\b.*\\b(phone|telephone|tel|mobile|cell)\\b|^(phone|telephone|tel|mobile|cell)( (no|number|phone))?$`), 'fw:pm_phone'],
    [new RegExp(`\\b${PM}\\b.*\\bemail\\b|^email( address)?$`), 'fw:pm_email'],
    [/^(request|submitted|application) date$|\bdate (of )?(the )?(request|requested|submitted|application|submission)\b/, 'fw:requested_date'],
    [/\b(requested|submitted|ordered) by\b|^requester( name)?$/, 'fw:requested_by'],
    [new RegExp(`^(name of )?(the )?${PM}( name)?( print(ed)?)?$`), 'fw:pm_name'],
    [/^(all |event |show |performance |fire watch |watch )?dates( of (the )?(event|show|fire watch|watch|performances?|use))?$|\bdate range\b/, 'fw:dates'],
    [/\b(number|no) of days\b|^days$/, 'fw:days'],
    [/\bend(ing)? date\b|\bdate end(s|ed)?\b/, 'fw:end_date'],
    [/\b(start(ing)?|begin(ning)?) time\b|\btime (start|begin|in)(s|ning)?\b|^(start|begin|starts|begins|from)$/, 'fw:start'],
    [/\b(end(ing)?|finish|stop) time\b|\btime (end|finish|stop|out)s?\b|^(end|ends|finish|until|to)$/, 'fw:end'],
    [/\b(number|no) of ((4|four) hour )?blocks\b/, 'fw:cost_blocks'],
    [/\b(rate|price|cost|fee) (per|an|each|for each) ((4|four) hours?( block)?|block)\b|\b(4|four) hour (block )?(rate|price|cost|fee)\b/, 'fw:rate'],
    [/\b(hourly rate|rate (per|an|each) hour|(each|per) (additional )?hour|additional hour rate)\b/, 'fw:hour_rate'],
    [/\b(first|minimum) (4|four) hours?\b/, 'fw:rate'],
    [/\b(additional|extra|overtime) hours?\b|\bhours after\b/, 'fw:extra_hours'],
    [/\b(total|number of|no of) hours\b|^(hours|duration|length)$/, 'fw:hours'],
    [/\bpermit type\b|\btype of permit\b/, 'fw:rate_type'],
    [/\bpermit (fee|cost|price|charge|amount)\b/, 'fw:permit'],
    [/\bfire (watch|guard) (fee|cost|price|charge|amount)\b/, 'fw:watch_cost'],
    [/\b(total|grand total) (cost|fee|price|charge|amount|due)\b|^(total|grand total|cost|amount|amount due)$/, 'fw:cost'],
    [/^(name of )?(the )?(event|show|production|performance|project)( name| title)?$|\bname of (the )?(event|show|production)\b/, 'fw:show_or_purpose'],
    [/^date$|\b(event|show|performance|watch|service|start) date\b|\bdate (of )?(the )?(event|show|performance|fire watch|watch|service|use)\b/, 'fw:watch_date'],
    [/^(name of )?(the )?(venue|room|location|theat(er|re)|hall|space|building|facility)( name)?( room| venue| location)?$|\b(event|show|fire watch|venue|room) (location|name|room)\b|\blocation of\b/, 'fw:room'],
    [/\b(types?|kinds?|description|list) (of )?(the )?(special )?effects?\b|^(special )?effects?( (type|types|used|description))?$/, 'fw:effect'],
    [/^(notes|comments|remarks|details|description)$|\b(additional|other|special|pm|general) (notes|comments|remarks|information|instructions|details)\b/, 'fw:notes'],
  ];
  const ADVANCE = [
    [/^(name of )?(the )?(event|show|production)( name| title)?$/, 'show_name'],
    [/^(date|(event|show|performance) date|date of (the )?(event|show|performance))$/, 'show_date'],
    [/^(show|curtain|performance|event|start) times?$/, 'show_time'],
    [/^(venue|room|location|theat(er|re)|hall|event location)( name)?$/, 'venue'],
    [/^(pm|production manager)( name)?$/, 'production_manager'],
  ];

  const plainKey = s => norm(s).replace(/\b(is|are|needed|required|yes|no)\b/g, ' ').replace(/ +/g, ' ').trim();

  /* The source key for one label, or null. ctx: {fire: bool (the Fire Watch
     form), sources: [[key, label]] (fw:), advance: [{field_key, label, field_type}]} */
  function guess(label, type, ctx) {
    const n = norm(label);
    if (!n || n.length > 70 || type === 'signature' || type === 'today' || /^field \d+$/.test(n)) return null;
    const has = k => (ctx.sources || []).some(s => s[0] === k);
    // The label of an Advance Sheet field, or its key; two alike = no link.
    const byLabel = () => {
      const p = plainKey(label);
      if (!p || p === 'details') return null;
      const hit = (ctx.advance || []).filter(f => (type !== 'checkbox' || ['yes_no', 'checkbox'].includes(f.field_type))
        && (plainKey(f.label) === p || norm(f.field_key) === n));
      return hit.length === 1 ? hit[0].field_key : null;
    };
    if (type === 'checkbox') {
      if (ctx.fire) {
        const words = s => norm(s).split(' ').filter(w => w.length > 2).map(w => w.replace(/s$/, '').slice(0, 6));
        const mine = words(label);
        const hit = (ctx.sources || []).filter(([k]) => k.startsWith('fw:effect_is:')).filter(([k]) => {
          const name = k.slice(13);
          return norm(name) === n || name.split(/[\/,]/).some(p => {
            const w = words(p);
            return w.length && mine.length <= w.length + 3 && w.every(x => mine.some(m => m === x || (m.length > 3 && x.startsWith(m))));
          });
        });
        const exact = hit.find(([k]) => norm(k.slice(13)) === n);
        if (exact) return exact[0];
        if (hit.length === 1) return hit[0][0];
        if (hit.length) return null;
      }
      return byLabel();
    }
    if (BY_HAND.test(n) && !/\bemail\b/.test(n)) return byLabel();
    if (ctx.fire) for (const [re, key, not] of FIRE) if (re.test(n) && !(not && not.test(n)) && has(key)) return key;
    const own = byLabel();
    if (own) return own;
    if (!ctx.fire) for (const [re, key] of ADVANCE)
      if (re.test(n) && (ctx.advance || []).some(f => f.field_key === key)) return key;
    return null;
  }

  /* Split one text run at rules and wide gaps ("Name: ______  Date: ____"),
     with each part's position (even letter width: near enough). */
  function parts(it) {
    const out = [], re = /[_.…]{3,}|\s{3,}/g, unit = it.w / Math.max(1, it.str.length);
    let from = 0, m;
    const add = (a, b) => {
      const raw = it.str.slice(a, b), s = raw.trim();
      if (!/[A-Za-z]/.test(s)) return;
      const a2 = a + raw.indexOf(s);
      out.push({str: s, x: it.x + a2 * unit, y: it.y, w: s.length * unit, h: it.h});
    };
    while ((m = re.exec(it.str))) { add(from, m.index); from = m.index + m[0].length; }
    add(from, it.str.length);
    return out;
  }

  /* The printed label of a box. items: [{str, x, y, w, h}] of the page, in PDF
     points from the top left; others: the other boxes of the page. */
  function near(items, box, others) {
    let seg = [];
    items.forEach(it => { if (it.w > 0) seg.push(...parts(it)); });
    // Words of one line that touch are one label; a colon ends a label.
    seg.sort((a, b) => Math.abs(a.y - b.y) > 2 ? a.y - b.y : a.x - b.x);
    const text = [];
    seg.forEach(s => {
      const p = text[text.length - 1];
      if (p && Math.abs(p.y - s.y) <= 2 && s.x - (p.x + p.w) < s.h * 0.6 && s.x >= p.x && !/:$/.test(p.str)) {
        p.str += (s.x - (p.x + p.w) > s.h * 0.12 ? ' ' : '') + s.str; p.w = s.x + s.w - p.x;
      } else text.push(Object.assign({}, s));
    });
    const R = box.x + box.w, B = box.y + box.h, my = box.y + box.h / 2;
    const overlap = (a0, a1, b0, b1) => Math.min(a1, b1) - Math.max(a0, b0);
    const free = (x0, x1, y0, y1) => !(others || []).some(o => o !== box
      && overlap(o.x, o.x + o.w, x0, x1) > 2 && overlap(o.y, o.y + o.h, y0, y1) > 2);
    const cand = [];
    text.forEach(t => {
      const tr = t.x + t.w, tb = t.y + t.h, cx = t.x + t.w / 2, cy = t.y + t.h / 2;
      const row = overlap(t.y, tb, box.y, B) > Math.min(t.h, box.h) * 0.4;
      if (row && t.x < box.x && tr <= box.x + Math.min(12, box.w / 2) && box.x - tr < 60 && free(tr, box.x, box.y, B))
        cand.push([(box.type === 'checkbox' ? 60 : 0) + Math.max(0, box.x - tr), t]);
      else if (box.type === 'checkbox' && row && t.x >= R - 4 && t.x - R < 25 && free(R, t.x, box.y, B)) cand.push([t.x - R, t]);
      else if (box.type !== 'checkbox' && cx > box.x && cx < R && cy > box.y && cy < my + 1 && t.w < box.w * 0.8) cand.push([10, t]);
      else if (box.type !== 'checkbox' && overlap(t.x, tr, box.x, R) > 0 && Math.abs(t.x - box.x) < Math.max(40, box.w / 2)) {
        if (tb <= box.y + 4 && box.y - tb < 14 && free(t.x, tr, tb, box.y)) cand.push([62 + box.y - tb, t]);
        else if (t.y >= B - 4 && t.y - B < 12 && free(t.x, tr, B, t.y)) cand.push([80 + t.y - B, t]);
      }
    });
    cand.sort((a, b) => a[0] - b[0]);
    const s = cand.length ? cand[0][1].str.replace(/[\s:*_.]+$/, '').trim() : '';
    return s.length <= 70 ? s : '';
  }

  /* A name that no box has: two boxes with one name print one value. */
  function freeName(fields) {
    const used = new Set(fields.map(f => f.name));
    let i = fields.length + 1;
    while (used.has('field_' + i)) i++;
    return 'field_' + i;
  }

  const api = {guess, near, freeName, norm};
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
    if (require.main === module) selfTest();
  } else root.PdfLink = api;

  function selfTest() {
    const eq = (a, b, m) => { if (a !== b) { console.error(`FAIL ${m}: ${a} (want ${b})`); process.exitCode = 1; } };
    const keys = ['show_or_purpose', 'watch_date', 'dates', 'days', 'end_date', 'start', 'end', 'hours', 'extra_hours', 'room', 'effect', 'notes',
      'requested_by', 'requested_date', 'rate_type', 'permit', 'rate', 'hour_rate', 'cost_blocks', 'watch_cost', 'cost', 'pm_name', 'pm_phone',
      'pm_email', 'manager_name'].map(k => ['fw:' + k, k]);
    ['Haze / Fog', 'Pyrotechnics', 'Open Flame', 'Candles', 'Dry Ice / Low Fog', 'Cryo / CO2', 'Other'].forEach(e => keys.push(['fw:effect_is:' + e, e]));
    const advance = [['show_name', 'SHOW NAME', 'text'], ['venue', 'VENUE', 'text'], ['promoter', 'PROMOTER', 'text'],
      ['a_details', 'DETAILS', 'textarea'], ['haze_fog_needed', 'HAZE / FOG NEEDED?', 'yes_no'], ['stage_plot', 'STAGE PLOT?', 'yes_no'],
      ['production_manager', 'PRODUCTION MANAGER', 'contact_dropdown'], ['foh_a', 'FOH', 'text'], ['foh_b', 'FOH', 'text']]
      .map(([field_key, label, field_type]) => ({field_key, label, field_type}));
    const F = {fire: true, sources: keys, advance}, A = {fire: false, sources: keys, advance};
    [['Event Name:', 'show_or_purpose'], ['Name of Event', 'show_or_purpose'], ['Show Title', 'show_or_purpose'], ['Date of Event', 'watch_date'], ['DATE', 'watch_date'], ['Event Dates:', 'dates'], ['Dates of Performance', 'dates'], ['Number of Days', 'days'],
      ['Date Requested', 'requested_date'], ['Requested By', 'requested_by'], ['Location', 'room'], ['Venue / Room', 'room'],
      ['Contact Name', 'pm_name'], ['Contact Phone #', 'pm_phone'], ['Phone', 'pm_phone'], ['E-mail Address', 'pm_email'],
      ['Production Manager', 'pm_name'], ['Production Manager Cell', 'pm_phone'], ['Fire Watch Manager', 'manager_name'],
      ['Start Time', 'start'], ['Time End', 'end'], ['End Date', 'end_date'], ['Total Hours', 'hours'], ['Additional Hours', 'extra_hours'],
      ['Hourly Rate', 'hour_rate'], ['Number of 4-Hour Blocks', 'cost_blocks'], ['Rate per 4-hour block', 'rate'], ['Rate per hour', 'hour_rate'], ['First 4 Hours', 'rate'], ['Permit Fee', 'permit'], ['Total Cost', 'cost'], ['Fire Watch Cost', 'watch_cost'],
      ['Type of Effects', 'effect'], ['Description of Special Effects', 'effect'], ['Additional Notes', 'notes']]
      .forEach(([l, k]) => eq(guess(l, 'text', F), 'fw:' + k, l));
    ['Authorized Signature', 'Badge Number', 'Permit Number', 'Street Address', 'Fire Marshal', 'Name', 'field_3', '', 'DETAILS OF FIRE ALARM',
      'Fire Watch Manager Phone', 'FOH'].forEach(l => eq(guess(l, 'text', F), null, 'no link: ' + l));
    eq(guess('Promoter', 'text', F), 'promoter', 'advance label on a fire form');
    eq(guess('Date', 'today', F), null, 'today');
    [['Haze', 'Haze / Fog'], ['Pyro', 'Pyrotechnics'], ['Pyrotechnics', 'Pyrotechnics'], ['Open Flames', 'Open Flame'], ['CO2', 'Cryo / CO2'], ['Other', 'Other'],
      ['Low Fog', null], ['Haze / Fog', 'Haze / Fog'], ['Dry Ice', 'Dry Ice / Low Fog']]
      .forEach(([l, k]) => eq(guess(l, 'checkbox', F), k && 'fw:effect_is:' + k, 'check ' + l));
    eq(guess('Stage plot', 'checkbox', F), 'stage_plot', 'yes/no field');
    eq(guess('Event Name', 'text', A), 'show_name', 'advance form'); eq(guess('Location', 'text', A), 'venue', 'advance form');
    eq(guess('Start Time', 'text', A), null, 'no such advance field');
    const it = (str, x, y, w) => ({str, x, y, w, h: 10}), bx = (x, y, w, h, type) => ({x, y, w, h, type: type || 'text'});
    eq(near([it('Event Name:', 50, 90, 60), it('Date:', 345, 90, 30)], bx(130, 88, 200, 13)), 'Event Name', 'left');
    eq(near([it('Permit Fee: ____________ Total Cost: ____________', 50, 90, 490)], bx(400, 88, 100, 13)), 'Total Cost', 'one run');
    eq(near([it('Manager', 50, 70, 50)], bx(50, 82, 200, 14)), 'Manager', 'above');
    eq(near([it('Lasers', 65, 100, 30), it('Haze', 5, 100, 25)], bx(50, 100, 10, 10, 'checkbox')), 'Lasers', 'right of a check box');
    const a = bx(100, 88, 80, 13), b = bx(200, 88, 80, 13);
    eq(near([it('Name:', 60, 90, 30)], b, [a, b]), '', 'not across a different box');
    eq(freeName([{name: 'field_1'}, {name: 'field_3'}]), 'field_4', 'free name');
    if (!process.exitCode) console.log('pdf_link self-test: OK');
  }
})(typeof window !== 'undefined' ? window : globalThis);
