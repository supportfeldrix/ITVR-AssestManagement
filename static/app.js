'use strict';
// All dynamic content is inserted via textContent (never innerHTML) to avoid XSS.

let me = null, meta = null;
let branding = { company_name: 'Your Company', tagline: 'IT Asset Management', accent: '#0b5cad', custom_logo: false, logo_version: 'default' };
const $ = (id) => document.getElementById(id);
const canWrite = () => !!me && ['admin', 'manager'].includes(me.role);
const isAdmin = () => !!me && me.role === 'admin';

function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return e;
}

function toast(msg) {
  const t = $('toast');
  t.textContent = msg; t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 3000);
}

async function api(path, method = 'GET', body) {
  const res = await fetch('/api' + path, {
    method, credentials: 'include',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== '/auth/login') {
    showLogin(me ? 'Your session has expired due to inactivity. Please sign in again.' : '');
    throw new Error('Session expired');
  }
  if (!res.ok) throw new Error(data.error || 'Request failed');
  return data;
}


const fmt = (ts) => {
  if (!ts) return '-';
  try {
    return new Date(ts).toLocaleString(undefined, { timeZone: meta && meta.timezone ? meta.timezone : undefined, dateStyle: 'medium', timeStyle: 'short' });
  } catch { return new Date(ts).toLocaleString(); }
};
const money = (n) => {
  const cur = meta && meta.currency;
  try { return Number(n).toLocaleString(undefined, { style: 'currency', currency: cur }); }
  catch { return (cur ? cur + ' ' : '') + Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
};
const badge = (text, cls) => el('span', { class: 'badge ' + (cls || '') }, (text || '').replace('_', ' '));
const statusBadge = (s) => badge(s, 'st-' + String(s).toLowerCase().replace(/[^a-z]+/g, '-'));
const kb = (bytes) => Math.max(1, Math.round(Number(bytes) / 1024)) + ' KB';

function option(select, values, current) {
  for (const v of values) {
    const isObj = typeof v === 'object';
    const val = isObj ? v.id : v;
    const label = isObj ? ((v.name !== undefined ? v.name : v.full_name) + (v.email ? ' (' + v.email + ')' : '')) : v;
    const o = el('option', { value: val }, label);
    if (String(val) === String(current)) o.selected = true;
    select.append(o);
  }
  return select;
}

function formField(label, id, input, hint) {
  return el('div', {}, el('label', { for: id }, label), input, hint ? el('small', { class: 'muted' }, hint) : null);
}

// ---------------------------------------------------------------- shell
function showLogin(message) {
  me = null;
  const n = $('lg-notice');
  n.textContent = message || ''; n.hidden = !message;
  $('app-view').hidden = true; $('login-view').hidden = false;
}

// Darken a #rrggbb colour by a factor (0..1) for gradients and the top bar.
function shade(hex, f) {
  const n = parseInt(hex.slice(1), 16);
  const c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * (1 - f)));
  return '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('');
}

async function loadBranding() {
  try { applyBranding(await api('/branding')); } catch { /* keep built-in defaults */ }
}


const logoUrl = () => '/api/branding/logo?v=' + encodeURIComponent(branding ? branding.logo_version : '');

function applyBranding(b) {
  branding = b;
  const root = document.documentElement.style;
  root.setProperty('--brand', b.accent);
  root.setProperty('--brand-dark', shade(b.accent, 0.45));
  document.title = b.company_name + ' - Assets';
  $('hero-name').textContent = b.company_name;
  $('hero-tagline').textContent = b.tagline;
  $('top-name').textContent = b.company_name;
  $('lg-footer').textContent = b.company_name + ' Asset Management \u00a9 ' + new Date().getFullYear();
  $('hero-logo').src = logoUrl();
  $('top-logo').src = logoUrl();
}

async function boot() {
  await loadBranding();
  try {
    me = (await api('/auth/me')).user;
    if (me.must_change_password) {
      const changed = await passwordDialog(true);
      if (!changed) { await api('/auth/logout', 'POST').catch(() => {}); return showLogin(); }
      me.must_change_password = 0;
    }
    meta = await api('/meta');
  } catch { return showLogin(); }
  $('login-view').hidden = true; $('app-view').hidden = false;
  $('who').textContent = me.full_name + ' (' + me.role + ')';
  const pages = [['dashboard', 'Dashboard'], ['assets', 'Assets'], ['people', 'People']];
  if (canWrite()) pages.push(['finance', 'Finance']);
  if (isAdmin()) pages.push(['admin', 'Admin']);
  const nav = $('nav'); nav.replaceChildren();
  for (const [id, label] of pages) nav.append(el('button', { 'data-page': id, onclick: () => go(id) }, label));
  go('dashboard');
}

function go(page, arg) {
  const navPage = { asset: 'assets', assetform: 'assets' }[page] || page;
  document.querySelectorAll('#nav button').forEach((b) => b.classList.toggle('active', b.dataset.page === navPage));
  const main = $('main'); main.replaceChildren();
  const views = { dashboard: viewDashboard, assets: viewAssets, asset: viewAsset, assetform: viewAssetForm, people: viewPeople, finance: viewFinance, admin: viewAdmin };
  views[page](main, arg).catch((e) => toast(e.message));
}

$('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  $('lg-error').textContent = '';
  try {
    await api('/auth/login', 'POST', { username: $('lg-user').value.trim(), password: $('lg-pass').value });
    $('lg-pass').value = '';
    boot();
  } catch (err) { $('lg-error').textContent = err.message; }
});
$('btn-logout').addEventListener('click', async () => { await api('/auth/logout', 'POST'); showLogin(); });
$('btn-pw').addEventListener('click', () => passwordDialog(false));

// Masked password dialog. `forced` = admin-issued temporary password: cannot be dismissed.
function passwordDialog(forced) {
  return new Promise((resolve) => {
    const dlg = $('pw-dialog'), err = $('pw-err');
    for (const id of ['pw-cur', 'pw-new', 'pw-conf']) $(id).value = '';
    err.textContent = '';
    $('pw-cancel').hidden = !!forced;
    $('pw-title').textContent = forced ? 'Choose a new password' : 'Change password';
    $('pw-intro').hidden = !forced;
    let result = false;
    dlg.onclose = () => resolve(result);
    dlg.oncancel = (e) => { if (forced) e.preventDefault(); };
    $('pw-cancel').onclick = () => dlg.close();
    $('pw-form').onsubmit = async (e) => {
      e.preventDefault(); err.textContent = '';
      if ($('pw-new').value !== $('pw-conf').value) { err.textContent = 'The new passwords do not match'; return; }
      try {
        await api('/auth/password', 'POST', { old_password: $('pw-cur').value, new_password: $('pw-new').value });
        result = true; toast('Password changed'); dlg.close();
      } catch (x) { err.textContent = x.message; }
    };
    dlg.showModal(); $('pw-cur').focus();
  });
}

function showSecret(title, intro, value) {
  $('info-title').textContent = title; $('info-body').textContent = intro;
  const v = $('info-value'); v.value = value;
  $('info-dialog').showModal(); v.select();
}

const SVG_NS = 'http://www.w3.org/2000/svg';

function svg(tag, attrs, ...kids) {
  const e = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  for (const kid of kids) if (kid) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
}


// ------------------------------------------------------------ dashboard
const STATUS_COLORS = { 'On order': '#7b61c9', 'In stock': '#2f7fd8', 'In use': '#1b7f3b', 'In repair': '#e07b00', 'Retired': '#8a95a2', 'Lost or stolen': '#b3261e' };

function donut(counts, colors, unit) {
  const entries = Object.entries(counts), total = entries.reduce((a, [, v]) => a + v, 0);
  const R = 62, C = 2 * Math.PI * R;
  const g = svg('g', { transform: 'rotate(-90 90 90)' }, svg('circle', { cx: 90, cy: 90, r: R, fill: 'none', stroke: '#e6ecf3', 'stroke-width': 26 }));
  let offset = 0;
  if (total) for (const [name, v] of entries) {
    if (!v) continue;
    const len = (v / total) * C;
    g.append(svg('circle', { cx: 90, cy: 90, r: R, fill: 'none', stroke: colors[name] || '#8a95a2', 'stroke-width': 26,
      'stroke-dasharray': len + ' ' + (C - len), 'stroke-dashoffset': -offset }, svg('title', {}, name + ': ' + v)));
    offset += len;
  }
  const chart = svg('svg', { viewBox: '0 0 180 180', width: 180, height: 180, role: 'img',
    'aria-label': unit + ' by status: ' + entries.map(([k, v]) => k + ' ' + v).join(', ') }, g,
    svg('text', { x: 90, y: 90, 'text-anchor': 'middle', 'font-size': 28, 'font-weight': 700, fill: '#1d2733' }, total),
    svg('text', { x: 90, y: 110, 'text-anchor': 'middle', 'font-size': 11, fill: '#5d6b7a' }, unit));
  const legend = el('ul', { class: 'legend' }, ...entries.map(([name, v]) =>
    el('li', {}, el('span', { class: 'dot', style: 'background:' + (colors[name] || '#8a95a2') }), name, el('b', {}, v),
      el('span', { class: 'muted' }, total ? Math.round((v / total) * 100) + '%' : '0%'))));
  return el('div', { class: 'donut-wrap' }, chart, legend);
}

function bars(rows) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  return el('div', { class: 'hbars' }, ...(rows.length ? rows.map((r) =>
    el('div', { class: 'hbar' }, el('span', { class: 'hlabel wide' }, r.name),
      el('div', { class: 'htrack' }, el('div', { class: 'hfill', style: 'width:' + (r.count / max) * 100 + '%;background:var(--brand)' })),
      el('b', {}, r.count))) : [el('p', { class: 'muted' }, 'No assets yet')]));
}

async function viewDashboard(main) {
  const d = await api('/dashboard');
  const stat = (label, val, cls, target) => {
    const run = () => (typeof target === 'function' ? target() : go('assets', target));
    return el('div', Object.assign({ class: 'stat ' + (cls || '') + (target ? ' clickable' : '') },
      target ? { tabindex: 0, role: 'link', onclick: run, onkeydown: (e) => { if (e.key === 'Enter') run(); } } : {}), el('b', {}, val), label);
  };
  const w = d.warranty, a = d.attention;
  main.append(el('h2', {}, 'Dashboard'),
    el('div', { class: 'stats' },
      stat('Total assets', d.total, '', {}),
      stat('In use', d.by_status['In use'], '', { status: 'In use' }),
      stat('In stock', d.by_status['In stock'], '', { status: 'In stock' }),
      stat('In repair', d.by_status['In repair'], d.by_status['In repair'] ? 'warn' : '', { status: 'In repair' })),
    ...(d.finance ? [el('div', { class: 'stats money' },
      stat('Equipment cost in service', money(d.finance.equipment_cost), '', () => go('finance')),
      stat('Book value (estimate)', money(d.finance.book_value), '', () => go('finance')))] : []),
    el('h3', { class: 'section' }, 'Warranty and support (the 30, 60 and 90 day counts include each other)'),
    el('div', { class: 'stats' },
      stat('Expired', w.expired, w.expired ? 'bad' : 'ok', { warranty: 'expired' }),
      stat('Expire within 30 days', w.d30, w.d30 ? 'warn' : '', { warranty: '30' }),
      stat('Expire within 60 days', w.d60, '', { warranty: '60' }),
      stat('Expire within 90 days', w.d90, '', { warranty: '90' })),
    el('div', { class: 'grid2' },
      el('div', { class: 'card' }, el('h3', {}, 'Assets by status'), donut(d.by_status, STATUS_COLORS, 'assets')),
      el('div', { class: 'card' }, el('h3', {}, 'Assets by category'), bars(d.by_category))),
    el('div', { class: 'grid2' },
      el('div', { class: 'card' }, el('h3', {}, 'Warranty expiring soon'),
        el('table', {}, el('thead', {}, el('tr', {}, ...['Asset', 'Expires', ''].map((h) => el('th', {}, h)))),
          el('tbody', {}, ...(d.expiring.length ? d.expiring.map((x) => el('tr', { class: 'click', tabindex: 0, onclick: () => go('asset', x.id),
            onkeydown: (e) => { if (e.key === 'Enter') go('asset', x.id); } },
            el('td', {}, x.tag + ' ' + x.name), el('td', {}, x.warranty_expiry),
            el('td', {}, x.days_left < 0 ? badge(-x.days_left + ' days ago', 'w-expired') : badge('in ' + x.days_left + ' days', 'w-soon'))))
            : [el('tr', {}, el('td', { colspan: 3, class: 'muted' }, 'Nothing expires in the next 90 days'))])))),
      el('div', { class: 'card' }, el('h3', {}, 'Needs attention'),
        el('ul', { class: 'attention' },
          el('li', {}, el('b', {}, a.in_use_unassigned), ' in use but not assigned to anyone ',
            a.in_use_unassigned ? el('button', { class: 'btn small', onclick: () => go('assets', { unassigned_in_use: '1' }) }, 'Show') : null),
          el('li', {}, el('b', {}, a.eol_passed), ' past their end-of-life date and still in service'),
          el('li', {}, el('b', {}, a.no_warranty_date), ' with no warranty or support date recorded')))
    ),
    el('div', { class: 'card' }, el('h3', {}, 'Recent activity'),
      el('ul', { class: 'recent' }, ...(d.recent.length ? d.recent.map((r) => el('li', {},
        el('a', { href: '#', onclick: (e) => { e.preventDefault(); go('asset', r.asset_id); } }, r.tag + ' ' + r.name), ' - ' + r.change,
        el('span', { class: 'muted' }, '  ' + r.actor + ', ' + fmt(r.created_at)))) : [el('li', { class: 'muted' }, 'No activity yet')]))));
}

// --------------------------------------------------------------- assets list
function importCard(o) {
  const file = el('input', { type: 'file', accept: '.csv,text/csv', 'aria-label': 'CSV file' });
  const out = el('div');
  async function send(dry) {
    const f = file.files[0];
    if (!f) { toast('Choose a CSV file first'); return null; }
    if (f.size > 5 * 1024 * 1024) { toast('The file is larger than 5 MB'); return null; }
    const res = await fetch('/api' + o.url + (dry ? '?dry_run=1' : ''), { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'text/csv' }, body: f });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) { showLogin('Your session has expired due to inactivity. Please sign in again.'); throw new Error('Session expired'); }
    if (!res.ok) throw new Error(data.error || 'Import failed');
    return data;
  }
  function show(r, dry) {
    const lines = [];
    lines.push(el('p', {}, r.ok ? badge(dry ? 'File looks good' : 'Imported', 'met') : badge(r.error_count + ' problem(s) - nothing was saved', 'w-expired'), ' ',
      r.created + ' to create, ' + r.updated + ' to update' + (r.unchanged ? ', ' + r.unchanged + ' unchanged' : '')));
    if (r.new_categories && r.new_categories.length) lines.push(el('p', { class: 'muted' }, 'New categories: ' + r.new_categories.join(', ')));
    if (r.new_locations && r.new_locations.length) lines.push(el('p', { class: 'muted' }, 'New locations: ' + r.new_locations.join(', ')));
    if (r.ignored_columns && r.ignored_columns.length) lines.push(el('p', { class: 'muted' }, 'Columns not recognised and ignored: ' + r.ignored_columns.join(', ')));
    if (r.errors && r.errors.length) lines.push(el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Row'), el('th', {}, 'Problem'))),
      el('tbody', {}, ...r.errors.map((x) => el('tr', {}, el('td', {}, x.row), el('td', {}, x.message))))),
      r.error_count > r.errors.length ? el('p', { class: 'muted' }, 'Showing the first ' + r.errors.length + ' problems.') : null);
    if (r.ok && dry) lines.push(el('p', {}, el('button', { class: 'btn primary', onclick: async () => {
      try { const done = await send(false); if (done) { out.replaceChildren(...[el('p', {}, badge('Imported', 'met'), ' ' + done.created + ' created, ' + done.updated + ' updated')]); toast('Import complete'); o.onDone(); } }
      catch (e) { toast(e.message); }
    } }, 'Import now')));
    out.replaceChildren(...lines.filter(Boolean));
  }
  return el('div', { class: 'card' }, el('h3', {}, 'Import ' + o.noun + ' from a CSV file'),
    el('p', { class: 'muted' }, o.hint),
    o.template ? el('p', {}, el('a', { class: 'btn', href: o.template }, 'Download template')) : null,
    el('div', { class: 'filters' }, file, el('button', { class: 'btn primary', onclick: async () => {
      try { const r = await send(true); if (r) show(r, true); } catch (e) { toast(e.message); }
    } }, 'Check file')),
    out);
}

const WARRANTY_FILTERS = [['', 'Any warranty'], ['expired', 'Expired'], ['30', 'Expires within 30 days'], ['60', 'Within 60 days'], ['90', 'Within 90 days']];

async function viewAssets(main, preset) {
  preset = preset || {};
  const f = {
    q: el('input', { placeholder: 'Search tag, name, serial, person...', 'aria-label': 'Search' }),
    status: option(el('select', { 'aria-label': 'Status' }, el('option', { value: '' }, 'All statuses')), meta.statuses, preset.status),
    category: option(el('select', { 'aria-label': 'Category' }, el('option', { value: '' }, 'All categories')), meta.categories),
    location: option(el('select', { 'aria-label': 'Location' }, el('option', { value: '' }, 'All locations')), meta.locations),
    warranty: el('select', { 'aria-label': 'Warranty' }, ...WARRANTY_FILTERS.map(([v, l]) => { const o = el('option', { value: v }, l); if (v === (preset.warranty || '')) o.selected = true; return o; })),
  };
  const state = { page: 1, sort: 'tag', dir: 'asc', person: preset.person || '', person_name: preset.person_name || '', unassigned_in_use: preset.unassigned_in_use || '', missing: preset.missing || '' };
  const tbody = el('tbody'), pager = el('div', { class: 'pager' }), chips = el('p');
  const exportLink = el('a', { class: 'btn', href: '/api/assets/export.csv' }, 'Export CSV');
  const importBox = el('div');
  function query(withPaging) {
    const p = new URLSearchParams();
    for (const [k, c] of Object.entries(f)) if (c.value) p.set(k, c.value);
    if (state.person) p.set('person', state.person);
    if (state.unassigned_in_use) p.set('unassigned_in_use', '1');
    if (state.missing) p.set('missing', state.missing);
    if (withPaging) { p.set('page', state.page); p.set('sort', state.sort); p.set('dir', state.dir); }
    return p.toString();
  }
  const COLS = [['tag', 'Tag'], ['name', 'Name'], ['category', 'Category'], ['status', 'Status'], ['person', 'Assigned to'], ['location', 'Location'], ['warranty', 'Warranty expires']];
  async function load() {
    const r = await api('/assets?' + query(true));
    exportLink.href = '/api/assets/export.csv?' + query(false);
    chips.replaceChildren(...[
      state.person ? [badge('Assigned to ' + (state.person_name || 'selected person'), 'met'), ' ', el('button', { class: 'btn small', onclick: () => { state.person = ''; state.person_name = ''; state.page = 1; load().catch((e) => toast(e.message)); } }, 'Clear')] : [],
      state.unassigned_in_use ? [badge('In use but not assigned', 'w-soon'), ' ', el('button', { class: 'btn small', onclick: () => { state.unassigned_in_use = ''; state.page = 1; load().catch((e) => toast(e.message)); } }, 'Clear')] : [],
      state.missing ? [badge('Missing ' + ({ cost: 'purchase cost', purchase_date: 'purchase date', annual_cost: 'annual cost' }[state.missing] || state.missing), 'w-soon'), ' ', el('button', { class: 'btn small', onclick: () => { state.missing = ''; state.page = 1; load().catch((e) => toast(e.message)); } }, 'Clear')] : [],
    ].flat());
    tbody.replaceChildren(...(r.assets.length ? r.assets.map((a) => el('tr', { class: 'click', tabindex: 0, onclick: () => go('asset', a.id), onkeydown: (e) => { if (e.key === 'Enter') go('asset', a.id); } },
      el('td', {}, a.tag), el('td', {}, a.name), el('td', {}, a.category), el('td', {}, statusBadge(a.status)), el('td', {}, a.person_name || '-'), el('td', {}, a.location || '-'),
      el('td', {}, a.warranty_expiry || '-', a.warranty_state === 'expired' ? [' ', badge('expired', 'w-expired')] : a.warranty_state === 'soon' ? [' ', badge('soon', 'w-soon')] : null)))
      : [el('tr', {}, el('td', { colspan: COLS.length, class: 'muted' }, 'No assets found'))]));
    const pages = Math.max(1, Math.ceil(r.total / r.page_size)), from = r.total ? (r.page - 1) * r.page_size + 1 : 0;
    pager.replaceChildren(el('span', { class: 'muted' }, 'Showing ' + from + '-' + Math.min(r.total, r.page * r.page_size) + ' of ' + r.total + '  '),
      el('button', { class: 'btn small', disabled: r.page <= 1, onclick: () => { state.page--; load().catch((e) => toast(e.message)); } }, 'Previous'), ' ',
      el('span', {}, 'Page ' + r.page + ' of ' + pages), ' ',
      el('button', { class: 'btn small', disabled: r.page >= pages, onclick: () => { state.page++; load().catch((e) => toast(e.message)); } }, 'Next'));
  }
  const reload = () => { state.page = 1; load().catch((e) => toast(e.message)); };
  Object.values(f).forEach((c) => c.addEventListener(c.tagName === 'INPUT' ? 'input' : 'change', reload));
  const head = el('tr', {}, ...COLS.map(([key, label]) => el('th', { 'aria-sort': 'none' },
    el('button', { class: 'sortbtn', onclick: () => { state.dir = state.sort === key && state.dir === 'asc' ? 'desc' : 'asc'; state.sort = key; load().catch((e) => toast(e.message)); } }, label))));
  main.append(el('div', { class: 'dash-head' }, el('h2', {}, 'Assets'), el('span', { class: 'spacer' }),
    canWrite() ? el('button', { class: 'btn primary', onclick: () => go('assetform') }, 'New asset') : null, ' ',
    canWrite() ? el('button', { class: 'btn', onclick: () => importBox.replaceChildren(...(importBox.children.length ? [] : [importCard({
      url: '/assets/import', template: '/api/assets/template.csv', noun: 'assets', onDone: reload,
      hint: 'One row per asset. Columns: tag (optional), name, category, manufacturer, model, serial, status, assigned_email or assigned_to, location, supplier, purchase_date, warranty_expiry, end_of_life, notes, plus the finance columns purchase_cost, cost_type (One-off or Recurring), annual_cost, po_number, invoice_number, cost_centre, disposal_date and disposal_value. ' +
        'If a row has a tag that already exists, that asset is updated (blank cells are left alone). Dates: 2026-12-31 or 31/12/2026. Categories and locations are created if new. People must already exist. If any row has a problem, nothing is saved.' })])) }, 'Import CSV') : null, ' ',
    exportLink),
    importBox,
    el('div', { class: 'filters' }, ...Object.values(f)), chips,
    el('table', {}, el('thead', {}, head), tbody), pager);
  await load();
}

// --------------------------------------------------------------- one asset
function dl(pairs) {
  return el('dl', {}, ...pairs.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)]));
}

async function viewAsset(main, id) {
  meta = await api('/meta');
  const { asset: a, history } = await api('/assets/' + id);
  const left = (days) => days === null ? '' : days < 0 ? ' (' + (-days) + ' days ago)' : ' (in ' + days + ' days)';
  const detail = dl([
    ['Category', a.category], ['Manufacturer', a.manufacturer || '-'], ['Model', a.model || '-'], ['Serial number', a.serial || '-'],
    ['Assigned to', a.person_name ? [a.person_name, a.person_email ? ' (' + a.person_email + ')' : '', a.person_department ? ', ' + a.person_department : ''] : 'Nobody'],
    ['Location', a.location || '-'], ['Supplier', a.supplier || '-'], ['Purchase date', a.purchase_date || '-'],
    ['Warranty or support expires', [a.warranty_expiry || '-', left(a.warranty_days_left), a.warranty_state === 'expired' ? [' ', badge('expired', 'w-expired')] : a.warranty_state === 'soon' ? [' ', badge('soon', 'w-soon')] : null]],
    ['End of life', (a.end_of_life || '-') + left(a.eol_days_left)],
    ['Notes', a.notes ? el('div', { class: 'pre' }, a.notes) : '-'],
    ['Created', fmt(a.created_at)], ['Last changed', fmt(a.updated_at)],
  ]);
  let assign = null;
  if (canWrite()) {
    const note = el('input', { id: 'as-note', placeholder: 'Note (optional)', maxlength: 200 });
    if (a.person_id) {
      const st = option(el('select', { id: 'ci-status' }), ['In stock', 'In repair', 'Retired', 'Lost or stolen'], 'In stock');
      const loc = option(el('select', { id: 'ci-loc' }, el('option', { value: '' }, 'Keep current location')), meta.locations);
      const to = option(el('select', { id: 'tr-person' }), meta.people.filter((p) => p.id !== a.person_id));
      assign = el('div', { class: 'card' }, el('h3', {}, 'Assignment'),
        el('p', {}, 'Currently with ', el('b', {}, a.person_name), '.'),
        el('div', { class: 'row' }, formField('After check-in the asset is', 'ci-status', st), formField('Returned to location', 'ci-loc', loc)),
        formField('Note', 'as-note', note),
        el('p', {}, el('button', { class: 'btn primary', onclick: async () => {
          try { await api('/assets/' + id + '/checkin', 'POST', { status: st.value, location_id: loc.value, note: note.value }); toast('Checked in'); go('asset', id); } catch (e) { toast(e.message); }
        } }, 'Check in')),
        el('hr'), el('h4', {}, 'Or transfer to someone else'), formField('New person', 'tr-person', to),
        el('p', {}, el('button', { class: 'btn', onclick: async () => {
          try { await api('/assets/' + id + '/checkout', 'POST', { person_id: Number(to.value), note: note.value }); toast('Transferred'); go('asset', id); } catch (e) { toast(e.message); }
        } }, 'Transfer')));
    } else if (['In stock', 'In use'].includes(a.status)) {
      const who = option(el('select', { id: 'co-person' }, el('option', { value: '' }, 'Choose a person...')), meta.people);
      assign = el('div', { class: 'card' }, el('h3', {}, 'Check out'),
        el('p', { class: 'muted' }, 'Give this asset to someone. It is recorded in the history.'),
        formField('Person', 'co-person', who), formField('Note', 'as-note', note),
        el('p', {}, el('button', { class: 'btn primary', onclick: async () => {
          if (!who.value) { toast('Choose a person'); return; }
          try { await api('/assets/' + id + '/checkout', 'POST', { person_id: Number(who.value), note: note.value }); toast('Checked out'); go('asset', id); } catch (e) { toast(e.message); }
        } }, 'Check out')));
    }
  }
  main.append(
    el('p', {}, el('a', { href: '#', onclick: (e) => { e.preventDefault(); go('assets'); } }, '< Back to assets')),
    el('div', { class: 'dash-head' }, el('h2', {}, a.tag + ' - ' + a.name), statusBadge(a.status), el('span', { class: 'spacer' }),
      canWrite() ? el('button', { class: 'btn', onclick: () => go('assetform', id) }, 'Edit') : null,
      isAdmin() ? el('button', { class: 'btn', onclick: async () => {
        if (!confirm('Delete ' + a.tag + '? This removes the asset and its history for good. Use Retired instead if it is just no longer in service.')) return;
        try { await api('/assets/' + id, 'DELETE'); toast('Deleted'); go('assets'); } catch (e) { toast(e.message); }
      } }, 'Delete') : null),
    el('div', { class: 'grid2' },
      el('div', {}, el('div', { class: 'card' }, el('h3', {}, 'Details'), detail), a.cost_type !== undefined ? financeCard(a) : null),
      el('div', {}, assign, el('div', { class: 'card' }, el('h3', {}, 'History'),
        ...history.map((h) => el('p', {}, el('span', { class: 'muted' }, fmt(h.created_at) + ' - ' + h.actor + ': '), h.change))))));
}

async function viewAssetForm(main, id) {
  meta = await api('/meta');
  const cur = id ? (await api('/assets/' + id)).asset : null;
  const v = (k) => (cur && cur[k] !== null && cur[k] !== undefined ? cur[k] : '');
  const f = {
    name: el('input', { id: 'f-name', maxlength: 150, required: true, value: v('name') }),
    category_id: option(el('select', { id: 'f-cat' }, id ? null : el('option', { value: '' }, 'Choose a category...')), meta.categories, v('category_id')),
    manufacturer: el('input', { id: 'f-man', maxlength: 80, value: v('manufacturer') }),
    model: el('input', { id: 'f-model', maxlength: 120, value: v('model') }),
    serial: el('input', { id: 'f-serial', maxlength: 120, value: v('serial') }),
    status: option(el('select', { id: 'f-status' }), meta.statuses, v('status') || 'In stock'),
    person_id: option(el('select', { id: 'f-person' }, el('option', { value: '' }, 'Nobody')), meta.people, v('person_id')),
    location_id: option(el('select', { id: 'f-loc' }, el('option', { value: '' }, 'No location')), meta.locations, v('location_id')),
    supplier: el('input', { id: 'f-sup', maxlength: 120, value: v('supplier') }),
    purchase_date: el('input', { id: 'f-pd', type: 'date', value: v('purchase_date') }),
    purchase_cost: el('input', { id: 'f-cost', inputmode: 'decimal', value: cur && cur.purchase_cost != null ? cur.purchase_cost : '' }),
    cost_type: option(el('select', { id: 'f-ctype' }), ['One-off', 'Recurring'], v('cost_type') || 'One-off'),
    annual_cost: el('input', { id: 'f-annual', inputmode: 'decimal', value: cur && cur.annual_cost != null ? cur.annual_cost : '' }),
    po_number: el('input', { id: 'f-po', maxlength: 60, value: v('po_number') }),
    invoice_number: el('input', { id: 'f-inv', maxlength: 60, value: v('invoice_number') }),
    cost_centre: el('input', { id: 'f-cc', maxlength: 60, value: v('cost_centre') }),
    disposal_date: el('input', { id: 'f-dd', type: 'date', value: v('disposal_date') }),
    disposal_value: el('input', { id: 'f-dv', inputmode: 'decimal', value: cur && cur.disposal_value != null ? cur.disposal_value : '' }),
    warranty_expiry: el('input', { id: 'f-war', type: 'date', value: v('warranty_expiry') }),
    end_of_life: el('input', { id: 'f-eol', type: 'date', value: v('end_of_life') }),
    notes: el('textarea', { id: 'f-notes', maxlength: 5000 }),
  };
  f.notes.value = v('notes');
  const tag = el('input', { id: 'f-tag', maxlength: 40, placeholder: 'Leave blank to number it automatically (' + meta.tag_prefix + '-00001, ...)' });
  // assigning someone moves the status with it, and the other way round
  f.person_id.addEventListener('change', () => {
    if (f.person_id.value && ['In stock', 'On order'].includes(f.status.value)) f.status.value = 'In use';
    if (!f.person_id.value && f.status.value === 'In use') f.status.value = 'In stock';
  });
  const wPurchase = formField('Purchase cost', 'f-cost', f.purchase_cost);
  const wAnnual = formField('Annual cost (per year)', 'f-annual', f.annual_cost, 'What it costs each year');
  const wWar = formField('Warranty or support expires', 'f-war', f.warranty_expiry);
  const wDisposal = el('div', { class: 'row' }, formField('Disposal date', 'f-dd', f.disposal_date), formField('Disposal value', 'f-dv', f.disposal_value, 'What you got for it, if anything'));
  const syncFinance = () => {
    const recurring = f.cost_type.value === 'Recurring';
    wPurchase.hidden = recurring; wAnnual.hidden = !recurring;
    wWar.children[0].textContent = recurring ? 'Renewal date' : 'Warranty or support expires';
    wDisposal.hidden = !['Retired', 'Lost or stolen'].includes(f.status.value);
  };
  f.cost_type.addEventListener('change', syncFinance);
  f.status.addEventListener('change', syncFinance);
  syncFinance();
  const err = el('div', { class: 'error', role: 'alert' });
  const form = el('form', { class: 'card' }, el('h2', {}, id ? 'Edit ' + cur.tag : 'New asset'),
    id ? null : formField('Asset tag', 'f-tag', tag),
    formField('Name', 'f-name', f.name, 'For example "Dell Latitude 5440" or the server hostname'),
    el('div', { class: 'row' }, formField('Category', 'f-cat', f.category_id), formField('Status', 'f-status', f.status)),
    el('div', { class: 'row' }, formField('Manufacturer', 'f-man', f.manufacturer), formField('Model', 'f-model', f.model)),
    el('div', { class: 'row' }, formField('Serial number', 'f-serial', f.serial, 'Each serial number can only be used once'), formField('Supplier', 'f-sup', f.supplier)),
    el('div', { class: 'row' }, formField('Assigned to', 'f-person', f.person_id), formField('Location', 'f-loc', f.location_id)),
    el('div', { class: 'row' }, wWar, formField('End of life', 'f-eol', f.end_of_life)),
    el('h3', { class: 'section' }, 'Finance (only admins and managers can see these)'),
    el('div', { class: 'row' }, formField('Purchase date', 'f-pd', f.purchase_date),
      formField('Cost type', 'f-ctype', f.cost_type, 'One-off for equipment you bought. Recurring for a subscription or licence that renews.')),
    el('div', { class: 'row' }, el('div', {}, wPurchase, wAnnual), formField('Cost centre', 'f-cc', f.cost_centre)),
    el('div', { class: 'row' }, formField('PO number', 'f-po', f.po_number), formField('Invoice number', 'f-inv', f.invoice_number)),
    wDisposal,
    formField('Notes', 'f-notes', f.notes), err,
    el('button', { class: 'btn primary', type: 'submit' }, id ? 'Save changes' : 'Create asset'), ' ',
    el('button', { class: 'btn', type: 'button', onclick: () => go(id ? 'asset' : 'assets', id) }, 'Cancel'));
  form.addEventListener('submit', async (e) => {
    e.preventDefault(); err.textContent = '';
    const body = {};
    for (const [k, c] of Object.entries(f)) body[k] = c.value;
    for (const k of ['person_id', 'location_id']) body[k] = body[k] ? Number(body[k]) : null;
    body.category_id = Number(body.category_id);
    if (body.cost_type === 'Recurring') body.purchase_cost = ''; else body.annual_cost = '';     // only the cost that applies is sent
    if (!['Retired', 'Lost or stolen'].includes(body.status)) { body.disposal_date = ''; body.disposal_value = ''; }
    try {
      if (id) { await api('/assets/' + id, 'PATCH', body); toast('Saved'); go('asset', id); }
      else { body.tag = tag.value.trim(); const r = await api('/assets', 'POST', body); toast(r.tag + ' created'); go('asset', r.id); }
    } catch (x) { err.textContent = x.message; }
  });
  main.append(form);
}

// ------------------------------------------------------------ finance (admins and managers only)
const BOOK_NOTES = {
  'straight-line': (a) => 'Straight-line over ' + a.useful_life_years + ' years (an estimate)',
  'not depreciated': () => 'This category has no useful life set, so it is shown at cost',
  'no purchase date': () => 'No purchase date recorded, so it is shown at cost',
  'no cost recorded': () => 'No purchase cost recorded',
};

const statCard = (label, val, cls, onclick) => el('div', Object.assign({ class: 'stat ' + (cls || '') + (onclick ? ' clickable' : '') },
  onclick ? { tabindex: 0, role: 'link', onclick, onkeydown: (e) => { if (e.key === 'Enter') onclick(); } } : {}), el('b', {}, val), label);

const shortMoney = (n) => {
  const a = Math.abs(n);
  return (n < 0 ? '-' : '') + (a >= 1e6 ? (a / 1e6).toFixed(1).replace(/\.0$/, '') + 'M' : a >= 1e3 ? Math.round(a / 1e3) + 'k' : String(Math.round(a)));
};

const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
const inDays = (d) => (d === null || d === undefined ? '' : d < 0 ? ' (' + (-d) + ' days ago)' : ' (in ' + d + ' days)');

// Shown on an asset page, only when the server sent finance details (admins and managers).
function financeCard(a) {
  const recurring = a.cost_type === 'Recurring';
  const rows = [['Cost type', a.cost_type]];
  rows.push(recurring ? ['Annual cost', a.annual_cost === null ? '-' : money(a.annual_cost)] : ['Purchase cost', a.purchase_cost === null ? '-' : money(a.purchase_cost)]);
  if (!recurring) {
    rows.push(['Book value (estimate)', a.book_value === null ? (a.book_basis === 'not in service' ? 'Not in service' : '-')
      : [money(a.book_value), el('small', { class: 'muted' }, (BOOK_NOTES[a.book_basis] || (() => ''))(a))]]);
  }
  if (a.replace_by) rows.push(['Replace by', [a.replace_by, inDays(a.replace_in_days), el('small', { class: 'muted' }, 'Based on the ' + a.replace_by_basis)]]);
  rows.push(['PO number', a.po_number || '-'], ['Invoice number', a.invoice_number || '-'], ['Cost centre', a.cost_centre || '-']);
  if (['Retired', 'Lost or stolen'].includes(a.status)) {
    rows.push(['Disposal date', a.disposal_date || '-'], ['Disposal value', a.disposal_value === null ? '-' : money(a.disposal_value)]);
  }
  return el('div', { class: 'card' }, el('h3', {}, 'Finance'), el('p', { class: 'muted' }, 'Only admins and managers can see this.'), dl(rows));
}

function yearBars(rows) {
  const W = 640, H = 240, L = 10, R = 10, T = 26, B = 28, ih = H - T - B;
  const max = Math.max(1, ...rows.map((r) => r.cost));
  const slot = (W - L - R) / Math.max(1, rows.length), bw = Math.min(56, slot * 0.6);
  const root = svg('svg', { viewBox: '0 0 ' + W + ' ' + H, class: 'yearbars', role: 'img',
    'aria-label': 'Spent by year bought: ' + rows.map((r) => r.year + ' ' + money(r.cost)).join(', ') });
  rows.forEach((r, i) => {
    const h = (r.cost / max) * ih, x = L + slot * i + (slot - bw) / 2;
    root.append(
      svg('rect', { x, y: T + ih - h, width: bw, height: r.cost ? Math.max(h, 2) : 0, rx: 3, style: 'fill:var(--brand)' }, svg('title', {}, r.year + ': ' + money(r.cost) + ' (' + r.count + ' assets)')),
      svg('text', { x: x + bw / 2, y: T + ih - h - 6, 'text-anchor': 'middle', 'font-size': 11, fill: '#1d2733' }, r.cost ? shortMoney(r.cost) : ''),
      svg('text', { x: x + bw / 2, y: H - 8, 'text-anchor': 'middle', 'font-size': 11, fill: '#5d6b7a' }, r.year));
  });
  return root;
}

function spendCard(f) {
  return el('div', { class: 'card' }, el('h3', {}, 'Spent, by year bought'),
    el('p', { class: 'muted' }, 'Equipment purchases by purchase date, for the last six years. Subscriptions are not included.'), yearBars(f.spend_by_year));
}

function qualityCard(f) {
  const dq = f.data_quality, items = [];
  if (dq.no_cost) items.push([plural(dq.no_cost, 'asset') + ' in service ' + (dq.no_cost === 1 ? 'has' : 'have') + ' no purchase cost', { missing: 'cost' }]);
  if (dq.no_purchase_date) items.push([plural(dq.no_purchase_date, 'asset') + ' in service ' + (dq.no_purchase_date === 1 ? 'has' : 'have') + ' no purchase date, so ' + (dq.no_purchase_date === 1 ? 'it cannot' : 'they cannot') + ' be depreciated', { missing: 'purchase_date' }]);
  if (dq.recurring_no_annual) items.push([plural(dq.recurring_no_annual, 'subscription') + ' ' + (dq.recurring_no_annual === 1 ? 'has' : 'have') + ' no annual cost', { missing: 'annual_cost' }]);
  if (dq.categories_without_life.length) {
    items.push(['No useful life is set for: ' + dq.categories_without_life.map((c) => c.name + ' (' + c.assets + ')').join(', ') + '. Their assets are shown at cost. Set it in the table at the bottom of this page.', null]);
  }
  if (f.forecast.unknown) items.push([plural(f.forecast.unknown, 'asset') + ' ' + (f.forecast.unknown === 1 ? 'has' : 'have') + ' no replace-by date (no end-of-life date, and no purchase date and useful life to work it out)', null]);
  return el('div', { class: 'card' }, el('h3', {}, 'Data to fix'),
    el('p', { class: 'muted' }, 'These figures are only as good as the data behind them.'),
    items.length ? el('ul', { class: 'attention' }, ...items.map(([text, target]) => el('li', {}, text, target
      ? el('button', { class: 'btn small', onclick: () => go('assets', target) }, 'Show') : null)))
      : el('p', {}, badge('Nothing to fix', 'met')));
}

function breakdownCard(f) {
  const dims = [['category', 'Category'], ['cost_centre', 'Cost centre'], ['supplier', 'Supplier'], ['location', 'Location']];
  const sel = el('select', { id: 'fb-dim', 'aria-label': 'Group by', style: 'width:auto' }, ...dims.map(([v, l]) => el('option', { value: v }, l)));
  const body = el('tbody');
  const draw = () => {
    const rows = f.breakdown[sel.value] || [];
    const max = Math.max(1, ...rows.map((r) => r.cost));
    body.replaceChildren(...(rows.length ? rows.map((r) => el('tr', {}, el('td', {}, r.name), el('td', { class: 'num' }, r.count), el('td', { class: 'num' }, money(r.cost)),
      el('td', { class: 'num' }, money(r.book_value)),
      el('td', { class: 'barcell' }, el('div', { class: 'htrack' }, el('div', { class: 'hfill', style: 'width:' + (r.cost / max) * 100 + '%;background:var(--brand)' })))))
      : [el('tr', {}, el('td', { colspan: 5, class: 'muted' }, 'No equipment in service'))]));
  };
  sel.addEventListener('change', draw);
  draw();
  return el('div', { class: 'card' }, el('div', { class: 'dash-head' }, el('h3', { style: 'margin:0' }, 'Equipment in service, grouped by'), sel),
    el('table', {}, el('thead', {}, el('tr', {}, el('th', {}, 'Name'), el('th', { class: 'num' }, 'Assets'), el('th', { class: 'num' }, 'Cost'),
      el('th', { class: 'num' }, 'Book value (estimate)'), el('th', {}, ''))), body));
}

function forecastCard(f) {
  const fc = f.forecast, b = fc.buckets;
  const tile = (label, x, cls) => statCard(label + ' (' + plural(x.count, 'asset') + ')', money(x.cost), x.count ? cls : '');
  const when = (r) => (r.days < 0 ? badge((-r.days) + ' days overdue', 'w-expired') : badge('in ' + r.days + ' days', r.days <= 365 ? 'w-soon' : 'st-in-stock'));
  return el('div', { class: 'card' }, el('h3', {}, 'Replacement forecast'),
    el('p', { class: 'muted' }, 'Assets in service that are due for replacement. "Replace by" is the end-of-life date, or the purchase date plus the category\'s useful life. Costs are original purchase prices, not quotes.'),
    el('div', { class: 'stats money' }, tile('Overdue', b.overdue, 'bad'), tile('Next 12 months', b.next12, 'warn'), tile('12 to 24 months', b.next24, '')),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Asset', 'Replace by', 'Based on', 'When', 'Original cost'].map((h, i) => el('th', { class: i === 4 ? 'num' : '' }, h)))),
      el('tbody', {}, ...(fc.assets.length ? fc.assets.map((r) => el('tr', { class: 'click', tabindex: 0, onclick: () => go('asset', r.id), onkeydown: (e) => { if (e.key === 'Enter') go('asset', r.id); } },
        el('td', {}, r.tag + ' ' + r.name), el('td', {}, r.replace_by), el('td', {}, r.basis), el('td', {}, when(r)), el('td', { class: 'num' }, r.cost === null ? '-' : money(r.cost))))
        : [el('tr', {}, el('td', { colspan: 5, class: 'muted' }, 'Nothing is due for replacement in the next 24 months'))]))),
    fc.listed_of > fc.assets.length ? el('p', { class: 'muted' }, 'Showing the first ' + fc.assets.length + ' of ' + fc.listed_of + '.') : null);
}

function recurringCard(f) {
  const rec = f.recurring;
  return el('div', { class: 'card' }, el('h3', {}, 'Subscriptions and licences: ' + money(rec.total_annual) + ' a year'),
    el('p', { class: 'muted' }, 'Items with the cost type Recurring. They are not depreciated and not counted in equipment cost. The renewal date is the warranty/support date on the asset.'),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Item', 'Supplier', 'Cost centre', 'Renewal date', 'Annual cost'].map((h, i) => el('th', { class: i === 4 ? 'num' : '' }, h)))),
      el('tbody', {}, ...(rec.items.length ? rec.items.map((r) => el('tr', { class: 'click', tabindex: 0, onclick: () => go('asset', r.id), onkeydown: (e) => { if (e.key === 'Enter') go('asset', r.id); } },
        el('td', {}, r.tag + ' ' + r.name), el('td', {}, r.supplier || '-'), el('td', {}, r.cost_centre || '-'),
        el('td', {}, r.renewal_date || '-', r.days_left === null ? null : [' ', badge(r.days_left < 0 ? (-r.days_left) + ' days ago' : 'in ' + r.days_left + ' days', r.days_left < 0 ? 'w-expired' : r.days_left <= 90 ? 'w-soon' : 'st-in-stock')]),
        el('td', { class: 'num' }, r.annual_cost === null ? badge('missing', 'w-soon') : money(r.annual_cost))))
        : [el('tr', {}, el('td', { colspan: 5, class: 'muted' }, 'None yet. Set an asset\'s cost type to Recurring to list it here.'))]))));
}

function disposalsCard(f) {
  const d = f.disposals;
  return el('div', { class: 'card' }, el('h3', {}, 'Retired, lost and stolen equipment'),
    el('div', { class: 'stats money' }, statCard('Assets', d.count), statCard('Original cost written off', money(d.cost)), statCard('Disposal proceeds', money(d.proceeds))),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Asset', 'Status', 'Disposal date', 'Original cost', 'Disposal value'].map((h, i) => el('th', { class: i > 2 ? 'num' : '' }, h)))),
      el('tbody', {}, ...(d.items.length ? d.items.map((r) => el('tr', { class: 'click', tabindex: 0, onclick: () => go('asset', r.id), onkeydown: (e) => { if (e.key === 'Enter') go('asset', r.id); } },
        el('td', {}, r.tag + ' ' + r.name), el('td', {}, statusBadge(r.status)), el('td', {}, r.disposal_date || '-'),
        el('td', { class: 'num' }, r.purchase_cost === null ? '-' : money(r.purchase_cost)), el('td', { class: 'num' }, r.disposal_value === null ? '-' : money(r.disposal_value))))
        : [el('tr', {}, el('td', { colspan: 5, class: 'muted' }, 'Nothing retired or lost yet'))]))));
}

function lifeCard(f) {
  return el('div', { class: 'card' }, el('h3', {}, 'Useful life per category'),
    el('p', { class: 'muted' }, 'The number of years over which equipment loses its value in a straight line. 0 means the category is not depreciated and is shown at cost. ' +
      'These start as common suggestions. Please confirm them with your finance team. Changing one updates every figure on this page.'),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Category', 'Assets', 'Useful life (years)'].map((h) => el('th', {}, h)))),
      el('tbody', {}, ...f.categories.map((c) => {
        const inp = el('input', { type: 'number', min: 0, max: 50, step: 1, value: c.useful_life_years, 'aria-label': 'Useful life in years for ' + c.name, style: 'max-width:110px' });
        inp.addEventListener('change', async () => {
          try { await api('/categories/' + c.id + '/useful-life', 'PUT', { useful_life_years: Number(inp.value) }); toast('Saved'); } catch (e) { toast(e.message); }
          go('finance');
        });
        return el('tr', {}, el('td', {}, c.name), el('td', {}, c.assets), el('td', {}, inp));
      }))));
}

async function viewFinance(main) {
  const f = await api('/finance/summary');
  meta.currency = f.currency;
  const eq = f.equipment, rec = f.recurring;
  main.append(
    el('div', { class: 'dash-head' }, el('h2', {}, 'Finance'), el('span', { class: 'spacer' }), el('a', { class: 'btn', href: '/api/finance/export.csv' }, 'Export finance CSV')),
    el('p', { class: 'muted' }, 'Only admins and managers can see this page. Amounts are in ' + f.currency + '. Book values and replacement dates are estimates for planning, ' +
      'worked out in a straight line over each category\'s useful life. They are not your accounting records.'),
    el('div', { class: 'stats money' },
      statCard('Equipment cost in service (' + plural(eq.count, 'asset') + ')', money(eq.cost)),
      statCard('Book value (estimate)', money(eq.book_value)),
      statCard('Depreciation to date (estimate)', money(eq.depreciation)),
      statCard('Subscriptions and licences per year (' + rec.count + ')', money(rec.total_annual)),
      statCard('On order (' + plural(f.on_order.count, 'asset') + ')', money(f.on_order.cost))),
    el('div', { class: 'grid2' }, spendCard(f), qualityCard(f)),
    breakdownCard(f), forecastCard(f), recurringCard(f), disposalsCard(f), lifeCard(f));
}

// --------------------------------------------------------------------- people
async function viewPeople(main) {
  const q = el('input', { placeholder: 'Search name, email, department', 'aria-label': 'Search' });
  const inactive = el('input', { type: 'checkbox', id: 'p-inactive', style: 'width:auto' });
  const tbody = el('tbody'), importBox = el('div');
  async function load() {
    const { people } = await api('/people?include_inactive=' + (inactive.checked ? 1 : 0) + '&q=' + encodeURIComponent(q.value));
    tbody.replaceChildren(...(people.length ? people.map((p) => {
      const inp = (k, ph) => { const i = el('input', { value: p[k], 'aria-label': ph + ' for ' + p.name, placeholder: ph, disabled: !canWrite() });
        i.addEventListener('change', async () => { try { await api('/people/' + p.id, 'PATCH', { [k]: i.value }); toast('Saved'); } catch (e) { toast(e.message); load(); } }); return i; };
      const act = el('input', { type: 'checkbox', style: 'width:auto', 'aria-label': 'Active ' + p.name, disabled: !canWrite() }); act.checked = !!p.active;
      act.addEventListener('change', async () => { try { await api('/people/' + p.id, 'PATCH', { active: act.checked }); toast('Saved'); load(); } catch (e) { toast(e.message); load(); } });
      return el('tr', {}, el('td', {}, inp('name', 'Name')), el('td', {}, inp('email', 'Email')), el('td', {}, inp('department', 'Department')),
        el('td', {}, p.asset_count ? el('button', { class: 'btn small', onclick: () => go('assets', { person: p.id, person_name: p.name }) }, p.asset_count + ' asset' + (p.asset_count === 1 ? '' : 's')) : '0'),
        el('td', {}, act),
        el('td', {}, isAdmin() ? el('button', { class: 'btn', onclick: async () => {
          if (!confirm('Delete ' + p.name + '?')) return;
          try { await api('/people/' + p.id, 'DELETE'); toast('Deleted'); load(); } catch (e) { toast(e.message); }
        } }, 'Delete') : ''));
    }) : [el('tr', {}, el('td', { colspan: 6, class: 'muted' }, 'No people found'))]));
  }
  let timer = null;
  q.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => load().catch((e) => toast(e.message)), 250); });
  inactive.addEventListener('change', () => load().catch((e) => toast(e.message)));
  const nm = el('input', { id: 'np-name', placeholder: 'Full name', 'aria-label': 'Full name' });
  const em = el('input', { id: 'np-email', type: 'email', placeholder: 'Email', 'aria-label': 'Email' });
  const dp = el('input', { id: 'np-dept', placeholder: 'Department', 'aria-label': 'Department' });
  main.append(...[el('div', { class: 'dash-head' }, el('h2', {}, 'People'), el('span', { class: 'spacer' }),
      canWrite() ? el('button', { class: 'btn', onclick: () => importBox.replaceChildren(...(importBox.children.length ? [] : [importCard({
        url: '/people/import', template: null, noun: 'people', onDone: () => load().catch((e) => toast(e.message)),
        hint: 'Columns: name, email, department. A person with an email that already exists is updated, otherwise a new person is added. If any row has a problem, nothing is saved.' })])) }, 'Import CSV') : null),
    el('p', { class: 'muted' }, 'People are the staff who can be given assets. They do not need a login to this system.'),
    importBox,
    canWrite() ? el('div', { class: 'card' }, el('h3', {}, 'Add a person'), el('div', { class: 'filters' }, nm, em, dp,
      el('button', { class: 'btn primary', onclick: async () => {
        try { await api('/people', 'POST', { name: nm.value, email: em.value, department: dp.value }); toast('Added'); nm.value = em.value = dp.value = ''; load(); } catch (e) { toast(e.message); }
      } }, 'Add'))) : null,
    el('div', { class: 'filters' }, q, el('label', { for: 'p-inactive', style: 'display:flex;align-items:center;gap:6px;margin:0;font-weight:400' }, inactive, 'Show inactive')),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Name', 'Email', 'Department', 'Assets', 'Active', ''].map((h) => el('th', {}, h)))), tbody)].filter(Boolean));
  await load();
}


// ---------------------------------------------------------------- admin
const ADMIN_TABS = [['branding', 'Branding'], ['categories', 'Categories'], ['locations', 'Locations'], ['settings', 'Settings'],
  ['users', 'Users'], ['audit', 'Audit log'], ['system', 'Backup & security']];

async function viewAdmin(main) {
  const [{ users }, settings, { audit }, backup] = await Promise.all([api('/users'), api('/settings'), api('/audit'), api('/backup')]);
  meta = await api('/meta');
  const panels = {
    branding: brandingCard(), categories: namedListPanel('categories', 'Category', 'Categories', settings.categories),
    locations: namedListPanel('locations', 'Location', 'Locations', settings.locations), settings: settingsPanel(settings),
    users: usersPanel(users), audit: auditPanel(audit), system: systemPanel(backup),
  };
  const body = el('div', { role: 'tabpanel' });
  const buttons = {};
  const select = (id, focus) => {
    sessionStorage.setItem('adminTab', id);
    for (const [k, b] of Object.entries(buttons)) {
      const on = k === id;
      b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1;
    }
    body.setAttribute('aria-labelledby', 'tab-' + id);
    body.replaceChildren(panels[id]);
    if (focus) buttons[id].focus();
  };
  const ids = ADMIN_TABS.map((t) => t[0]);
  for (const [id, label] of ADMIN_TABS) {
    buttons[id] = el('button', { role: 'tab', type: 'button', id: 'tab-' + id, onclick: () => select(id),
      onkeydown: (e) => {
        const i = ids.indexOf(id);
        if (e.key === 'ArrowRight') select(ids[(i + 1) % ids.length], true);
        if (e.key === 'ArrowLeft') select(ids[(i + ids.length - 1) % ids.length], true);
      } }, label);
  }
  main.append(el('h2', {}, 'Admin'), el('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Admin sections' }, ...Object.values(buttons)), body);
  const saved = sessionStorage.getItem('adminTab');
  select(ids.includes(saved) ? saved : 'branding');
}

function namedListPanel(plural, label, title, items) {
  const add = el('input', { id: 'nl-' + plural, placeholder: 'New ' + label.toLowerCase() + ' name', 'aria-label': 'New ' + label.toLowerCase(), maxlength: 80 });
  return el('div', {},
    el('div', { class: 'card' }, el('h3', {}, 'Add a ' + label.toLowerCase()),
      el('div', { class: 'filters' }, add, el('button', { class: 'btn primary', onclick: async () => {
        try { await api('/' + plural, 'POST', { name: add.value }); toast('Added'); go('admin'); } catch (e) { toast(e.message); }
      } }, 'Add'))),
    el('table', {}, el('thead', {}, el('tr', {}, ...[label, 'Assets', ''].map((h) => el('th', {}, h)))),
      el('tbody', {}, ...(items.length ? items.map((x) => {
        const inp = el('input', { value: x.name, maxlength: 80, 'aria-label': 'Rename ' + x.name });
        inp.addEventListener('change', async () => { try { await api('/' + plural + '/' + x.id, 'PATCH', { name: inp.value }); toast('Renamed'); } catch (e) { toast(e.message); go('admin'); } });
        return el('tr', {}, el('td', {}, inp), el('td', {}, x.assets),
          el('td', {}, el('button', { class: 'btn', onclick: async () => {
            if (!confirm('Delete ' + x.name + '?')) return;
            try { await api('/' + plural + '/' + x.id, 'DELETE'); toast('Deleted'); go('admin'); } catch (e) { toast(e.message); }
          } }, 'Delete')));
      }) : [el('tr', {}, el('td', { colspan: 3, class: 'muted' }, 'None yet'))]))),
    el('p', { class: 'muted' }, 'A ' + label.toLowerCase() + ' can only be deleted when no asset uses it. Renaming changes it everywhere.'));
}

function settingsPanel(s) {
  const prefix = el('input', { id: 'st-prefix', value: s.tag_prefix, maxlength: 8, style: 'max-width:140px;text-transform:uppercase' });
  const tz = el('input', { id: 'st-tz', value: s.timezone, autocomplete: 'off' });
  const cur = el('input', { id: 'st-cur', value: s.currency, maxlength: 3, style: 'max-width:140px;text-transform:uppercase' });
  return el('div', { class: 'card' }, el('h3', {}, 'Settings'),
    formField('Asset tag prefix', 'st-prefix', prefix, 'New assets are numbered automatically, for example ' + s.next_tag + '. Changing the prefix does not rename existing tags.'),
    formField('Time zone', 'st-tz', tz, 'Used to decide what "today" is for warranty dates and the dashboard. Example: Africa/Johannesburg, Europe/London, UTC.'),
    formField('Currency', 'st-cur', cur, 'A three-letter code such as ZAR, USD or EUR. It is shown on every amount. Changing it does not convert any amounts.'),
    el('p', {}, el('button', { class: 'btn primary', onclick: async () => {
      try { await api('/settings', 'PUT', { tag_prefix: prefix.value, timezone: tz.value.trim(), currency: cur.value.trim() }); meta = await api('/meta'); toast('Saved'); go('admin'); } catch (e) { toast(e.message); }
    } }, 'Save')));
}

function auditPanel(rows) {
  return el('div', { class: 'card' }, el('h3', {}, 'Audit log'),
    el('p', { class: 'muted' }, 'Deletions and imports. Changes to individual assets are in each asset\'s History.'),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Time', 'Who', 'What', 'Details'].map((h) => el('th', {}, h)))),
      el('tbody', {}, ...(rows.length ? rows.map((r) => el('tr', {}, el('td', {}, fmt(r.created_at)), el('td', {}, r.actor), el('td', {}, r.action), el('td', {}, r.detail)))
        : [el('tr', {}, el('td', { colspan: 4, class: 'muted' }, 'Nothing recorded yet'))]))));
}

function usersPanel(users) {
  const u = { username: el('input', { 'aria-label': 'Username', placeholder: 'username' }), full_name: el('input', { 'aria-label': 'Full name', placeholder: 'Full name' }),
    email: el('input', { type: 'email', 'aria-label': 'Email', placeholder: 'Email' }),
    password: el('input', { type: 'password', 'aria-label': 'Password', placeholder: 'Temporary password' }), role: option(el('select', { 'aria-label': 'Role' }), meta.roles, 'viewer') };
  return el('div', {},
    el('div', { class: 'card' }, el('h3', {}, 'Add user'),
      el('p', { class: 'muted' }, 'Passwords need 10+ characters with a letter and a number. New users must change their password at first login.'),
      el('div', { class: 'filters' }, ...Object.values(u), el('button', { class: 'btn primary', onclick: async () => {
        try { await api('/users', 'POST', Object.fromEntries(Object.entries(u).map(([k, c]) => [k, c.value]))); toast('User created'); go('admin'); }
        catch (e) { toast(e.message); }
      } }, 'Create'))),
    el('table', {}, el('thead', {}, el('tr', {}, ...['Username', 'Name', 'Email', 'Role', 'Active', 'Actions'].map((h) => el('th', {}, h)))),
      el('tbody', {}, ...users.map((x) => {
        const mail = el('input', { type: 'email', value: x.email || '', 'aria-label': 'Email for ' + x.username, placeholder: 'email' });
        mail.addEventListener('change', () => api('/users/' + x.id, 'PATCH', { email: mail.value }).then(() => toast('Email saved')).catch((e) => toast(e.message)));
        const role = option(el('select', { 'aria-label': 'Role for ' + x.username }), meta.roles, x.role);
        role.addEventListener('change', () => api('/users/' + x.id, 'PATCH', { role: role.value }).then(() => toast('Role updated')).catch((e) => { toast(e.message); go('admin'); }));
        const act = el('input', { type: 'checkbox', style: 'width:auto', 'aria-label': 'Active ' + x.username });
        act.checked = !!x.active;
        act.addEventListener('change', () => api('/users/' + x.id, 'PATCH', { active: act.checked }).then(() => toast('Updated')).catch((e) => { toast(e.message); go('admin'); }));
        const locked = x.locked_seconds > 0;
        const actions = el('td', {},
          el('button', { class: 'btn', onclick: async () => {
            if (!confirm('Reset the password for ' + x.username + '? They will have to choose a new one at next login.')) return;
            try {
              const r = await api('/users/' + x.id + '/reset-password', 'POST');
              showSecret('Temporary password for ' + x.username, 'Copy it now and give it to the user. It is shown only once.', r.password);
              go('admin');
            } catch (e) { toast(e.message); }
          } }, 'Reset password'),
          locked ? [' ', el('button', { class: 'btn', onclick: async () => {
            try { await api('/users/' + x.id + '/unlock', 'POST'); toast('Unlocked'); go('admin'); } catch (e) { toast(e.message); }
          } }, 'Unlock')] : null);
        return el('tr', {}, el('td', {}, x.username, locked ? [' ', badge('locked', 'breached')] : null), el('td', {}, x.full_name), el('td', {}, mail), el('td', {}, role), el('td', {}, act), actions);
      }))));
}

async function restoreBackup(file) {
  const typed = prompt('This replaces ALL current data with ' + file + '.\nA safety copy of the current data is saved first and everyone is signed out.\n\nType RESTORE to continue:');
  if (typed !== 'RESTORE') return;
  try {
    const r = await api('/backup/restore', 'POST', { file, confirm: 'RESTORE' });
    showLogin('Backup restored. Please sign in again. ' + r.warnings.join(' '));
  } catch (e) { toast(e.message); }
}

function systemPanel(b) {
  const l = b.last, kb = l.size ? Math.max(1, Math.round(Number(l.size) / 1024)) + ' KB' : '';
  const secure = location.protocol === 'https:';
  const local = ['localhost', '127.0.0.1'].includes(location.hostname);
  return el('div', {},
    el('div', { class: 'card' }, el('h3', {}, 'Backups'),
      el('p', {}, b.enabled ? badge('Automatic backups on', 'met') : badge('Automatic backups off', 'at_risk')),
      el('dl', {},
        el('dt', {}, 'Last backup'), el('dd', {}, l.at ? fmt(l.at) + ' (' + l.file + ', ' + kb + ')' : 'None yet'),
        el('dt', {}, 'Schedule'), el('dd', {}, 'Every ' + b.interval_hours + ' hours, keeping the newest ' + b.keep),
        el('dt', {}, 'Location'), el('dd', {}, b.directory)),
      l.error ? el('p', { class: 'error' }, 'Last failure: ' + l.error) : null,
      el('p', {}, el('button', { class: 'btn primary', onclick: async () => {
        try { const r = await api('/backup/run', 'POST'); toast('Backup created: ' + r.file); go('admin'); } catch (e) { toast(e.message); }
      } }, 'Back up now')),
      el('p', { class: 'muted' }, 'Copy the backup folder off this server regularly, because a backup on the same disk will not survive disk loss.')),
    el('div', { class: 'card' }, el('h3', {}, 'Restore from a backup'),
      el('p', { class: 'muted' }, 'Restoring replaces ALL current data (assets, people, users and settings) with the chosen backup. A safety copy of the current data is saved first, and everyone is signed out.'),
      el('table', {}, el('thead', {}, el('tr', {}, ...['File', 'Created', 'Size', ''].map((h) => el('th', {}, h)))),
        el('tbody', {}, ...(b.files.length ? b.files.map((f) => el('tr', {},
          el('td', {}, f.file, f.kind !== 'backup' ? [' ', badge(f.kind, 'at_risk')] : null),
          el('td', {}, fmt(f.at)), el('td', {}, Math.max(1, Math.round(f.size / 1024)) + ' KB'),
          el('td', {}, el('button', { class: 'btn', onclick: () => restoreBackup(f.file) }, 'Restore'))))
          : [el('tr', {}, el('td', { colspan: 4, class: 'muted' }, 'No backups yet'))]))),
      el('p', { class: 'muted' }, 'Moving to another server? Copy the assets-....db file into ' + b.directory + ' and it will appear above.')),
    el('div', { class: 'card' }, el('h3', {}, 'Security'),
      el('p', {}, secure ? badge('Connection is HTTPS', 'met') : badge(local ? 'HTTP (local test)' : 'HTTP - passwords are not encrypted', local ? 'on_track' : 'breached')),
      el('ul', {}, el('li', {}, 'Accounts lock for 15 minutes after 5 failed sign-ins (admins can unlock or reset a password under Users).'),
        el('li', {}, 'Passwords: 10+ characters, with a letter and a number. Admin-issued passwords must be changed at first login.'),
        el('li', {}, 'Sessions end after 30 minutes without activity.'))));
}

function brandingCard() {
  const name = el('input', { id: 'b-name', maxlength: 80, value: branding.company_name });
  const tagline = el('input', { id: 'b-tag', maxlength: 120, value: branding.tagline });
  const color = el('input', { id: 'b-color', type: 'color', value: branding.accent });
  const file = el('input', { id: 'b-file', type: 'file', accept: 'image/png,image/jpeg,image/webp' });
  const upload = async () => {
    const f = file.files[0];
    if (!f) return toast('Choose an image first');
    if (f.size > 512 * 1024) return toast('Logo must be under 512 KB');
    try {
      const res = await fetch('/api/branding/logo', { method: 'POST', credentials: 'include', headers: { 'Content-Type': f.type }, body: f });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Upload failed');
      await loadBranding(); toast('Logo updated'); go('admin');
    } catch (e) { toast(e.message); }
  };
  return el('div', { class: 'card' }, el('h3', {}, 'Branding'),
    el('p', { class: 'muted' }, 'Shown on the login page, top bar and browser tab.'),
    el('div', { class: 'row' },
      el('div', {}, el('label', { for: 'b-name' }, 'Company name'), name),
      el('div', {}, el('label', { for: 'b-tag' }, 'Tagline'), tagline)),
    el('label', { for: 'b-color' }, 'Accent colour'), color,
    el('p', {}, el('button', { class: 'btn primary', onclick: async () => {
      try {
        await api('/branding', 'PUT', { company_name: name.value, tagline: tagline.value, accent: color.value });
        await loadBranding(); toast('Branding saved'); go('admin');
      } catch (e) { toast(e.message); }
    } }, 'Save branding')),
    el('label', { for: 'b-file' }, 'Logo (PNG, JPG or WebP, max 512 KB)'),
    el('div', { class: 'brand-preview' },
      el('div', { class: 'logo-tile' }, el('img', { alt: 'Current logo', src: logoUrl() })),
      el('div', {}, file,
        el('p', {}, el('button', { class: 'btn', onclick: upload }, 'Upload logo'), ' ',
          el('button', { class: 'btn', disabled: !branding.custom_logo, onclick: async () => {
            try { await api('/branding/logo', 'DELETE'); await loadBranding(); toast('Default logo restored'); go('admin'); }
            catch (e) { toast(e.message); }
          } }, 'Use default logo')))));
}


boot();
