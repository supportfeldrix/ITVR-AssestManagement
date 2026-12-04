function Node(tag) { this.tag = tag; this.nodeType = 1; this.children = []; this.attrs = {}; this.style = {}; this.textContent = ''; this.hidden = false; if (tag !== 'select') this.value = ''; this.checked = false; this.handlers = {};
  this.classList = { toggle() {}, add() {}, remove() {} }; this.files = [];
  if (tag === 'select') { const self = this; Object.defineProperty(this, 'value', {
    get() { const o = self.children.find((c) => c.selected) || self.children[0]; return o ? String(o.value) : ''; },
    set(v) { self.children.forEach((c) => { c.selected = String(c.value) === String(v); }); } }); } }
Node.prototype.append = function (...k) { for (const x of k) this.children.push(x); };
Node.prototype.replaceChildren = function (...k) { this.children = k; };
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = v; if (k === 'value') this.value = v; };
Node.prototype.addEventListener = function (ev, fn) { this.handlers[ev] = fn; };
['focus', 'select', 'showModal', 'close'].forEach((m) => { Node.prototype[m] = function () {}; });
const byId = {};
var document = { createElement: (t) => new Node(t), createElementNS: (n, t) => new Node(t), createTextNode: (t) => ({ nodeType: 3, text: String(t) }),
  getElementById: (id) => byId[id] || (byId[id] = new Node('#' + id)), documentElement: { style: { setProperty() {} } }, title: '', querySelectorAll: () => [] };
var window = {}; var location = { protocol: 'http:', hostname: 'localhost' };
var store = {}; var sessionStorage = { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; } };
var setTimeout = function () {}; var clearTimeout = function () {}; var prompt = () => null; var confirm = () => true;
function URLSearchParams() { this.items = []; } URLSearchParams.prototype.set = function (k, v) { this.items.push(k + '=' + v); }; URLSearchParams.prototype.toString = function () { return this.items.join('&'); };
var fetched = []; var fetchReply = { status: 200, ok: true, body: {} };
var fetch = (url, opts) => { fetched.push({ url, opts }); return Promise.resolve({ status: fetchReply.status, ok: fetchReply.ok, json: () => Promise.resolve(fetchReply.body) }); };
load("static/app.js");

const rec = JSON.parse(readFile('/tmp/asset-ui-recorded.json'));
function text(n) { return n.nodeType === 3 ? n.text : [n.textContent].concat((n.children || []).map(text)).join(' '); }
function find(n, pred, out) { out = out || []; if (n.nodeType === 1) { if (pred(n)) out.push(n); n.children.forEach((c) => find(c, pred, out)); } return out; }
const byText = (n, tag, t) => find(n, (x) => x.tag === tag && text(x).trim() === t)[0];
let failures = 0; let chain = Promise.resolve();
function t(name, fn) { chain = chain.then(() => { me = { id: 1, role: 'admin', full_name: 'Admin', email: '' }; fetchReply = { status: 200, ok: true, body: {} }; return fn(); }).then(() => print('ok   ' + name)).catch((e) => { failures++; print('FAIL ' + name + ': ' + e + (e.stack ? '\n   ' + String(e.stack).split('\n').slice(0, 3).join('\n   ') : '')); }); }
function need(s, parts) { const x = text(s); parts.forEach((p) => { if (x.indexOf(p) < 0) throw new Error('missing "' + p + '"'); }); }

meta = rec['/meta']; me = { id: 1, role: 'admin', full_name: 'Admin', email: '' };
const calls = [];
api = async (path, method, body) => {
  calls.push({ path, method: method || 'GET', body });
  if (me && me.role === 'viewer') { const vk = (path.indexOf('/assets?') === 0 ? '/assets?' : path.split('?')[0]) + ':viewer'; if (rec[vk]) return rec[vk]; }
  if (path.indexOf('/assets?') === 0) return rec['/assets?'];
  const key = Object.keys(rec).find((k) => path === k || path.split('?')[0] === k);
  if (key) return rec[key];
  if (path.indexOf('/people') === 0 && (!method || method === 'GET')) return rec['/people'];
  return { ok: true, id: 9, tag: 'AST-00009' };
};
async function render(view, arg) { const m = new Node('main'); await view(m, arg); const x = text(m); const junk = x.match(/\bnull\b|undefined|\[object|NaN/); if (junk) throw new Error('page shows junk text: ' + junk[0] + ' in ...' + x.slice(Math.max(0, x.indexOf(junk[0]) - 40), x.indexOf(junk[0]) + 40).replace(/\s+/g, ' ')); return m; }

t('dashboard shows the figures', async () => { const m = await render(viewDashboard); need(m, ['Total assets', 'Warranty and support', 'Assets by status', 'Assets by category', 'Needs attention', 'in use but not assigned', 'Rack server', 'Recent activity', 'Checked out to Bob Jones']); });
t('dashboard cards are clickable links to filtered lists', async () => { const m = await render(viewDashboard); const cards = find(m, (x) => x.attrs.role === 'link'); if (cards.length < 7) throw new Error(cards.length + ' links');
  const expired = cards.find((c) => text(c).indexOf('Expired') >= 0); calls.length = 0; expired.handlers.click(); });
t('asset list shows rows, status badges and warranty flags', async () => { const m = await render(viewAssets, {}); need(m, ['Assets', 'New asset', 'Import CSV', 'Export CSV', 'AST-00001', 'Dell Latitude 5440', 'Rack server', 'Bob Jones', 'Showing 1-3 of 3', 'Page 1 of 1', 'expired']); });
t('asset list filters call the API with the right query', async () => { calls.length = 0; const m = await render(viewAssets, { status: 'In use', person: 5, person_name: 'Jane Smith' }); const c = calls.find((x) => x.path.indexOf('/assets?') === 0);
  if (c.path.indexOf('status=In use') < 0 || c.path.indexOf('person=5') < 0) throw new Error(c.path); need(m, ['Assigned to Jane Smith']); });
t('asset list export link follows the filters', async () => { const m = await render(viewAssets, { warranty: 'expired' }); const a = byText(m, 'a', 'Export CSV'); if (a.href.indexOf('/api/assets/export.csv?warranty=expired') !== 0) throw new Error(a.href); });
t('viewer cannot see write buttons', async () => { me = { id: 2, role: 'viewer', full_name: 'V' }; const m = await render(viewAssets, {}); const x = text(m); me = { id: 1, role: 'admin', full_name: 'Admin' };
  if (x.indexOf('New asset') >= 0 || x.indexOf('Import CSV') >= 0 || x.indexOf('Export CSV') < 0) throw new Error('wrong buttons'); });
t('asset detail (checked out) shows history and check-in', async () => { const m = await render(viewAsset, 2); need(m, ['AST-00002', 'In use', 'Bob Jones', 'Currently with', 'Check in', 'Transfer', 'History', 'Delete', 'Edit']); });
t('asset detail (in stock) offers check-out', async () => { const m = await render(viewAsset, 1); need(m, ['AST-00001', 'Check out', 'Choose a person', 'Checked in from Jane Smith', 'Issued at onboarding']); });
t('check-out button sends the person and note', async () => { const m = await render(viewAsset, 1); const sel = find(m, (x) => x.attrs.id === 'co-person')[0]; sel.value = String(rec['/meta'].people[0].id);
  find(m, (x) => x.attrs.id === 'as-note')[0].value = 'for Jane'; calls.length = 0; await byText(m, 'button', 'Check out').handlers.click();
  const c = calls.find((x) => x.path === '/assets/1/checkout'); if (!c || c.method !== 'POST' || c.body.person_id !== rec['/meta'].people[0].id || c.body.note !== 'for Jane') throw new Error(JSON.stringify(calls)); });
t('check-out without choosing a person is refused locally', async () => { const m = await render(viewAsset, 1); calls.length = 0; await byText(m, 'button', 'Check out').handlers.click(); if (calls.length) throw new Error('should not call the API'); });
t('check-in button sends status and note', async () => { const m = await render(viewAsset, 2); find(m, (x) => x.attrs.id === 'ci-status')[0].value = 'In repair'; calls.length = 0; await byText(m, 'button', 'Check in').handlers.click();
  const c = calls.find((x) => x.path === '/assets/2/checkin'); if (!c || c.body.status !== 'In repair') throw new Error(JSON.stringify(calls)); });
t('new-asset form posts all fields', async () => { const m = await render(viewAssetForm, undefined); need(m, ['New asset', 'Asset tag', 'Serial number', 'Warranty or support expires']);
  find(m, (x) => x.attrs.id === 'f-name')[0].value = 'New laptop'; find(m, (x) => x.attrs.id === 'f-serial')[0].value = 'ZZ9'; find(m, (x) => x.attrs.id === 'f-cost')[0].value = '1,200.50';
  calls.length = 0; const form = find(m, (x) => x.tag === 'form')[0]; await form.handlers.submit({ preventDefault() {} });
  const c = calls.find((x) => x.path === '/assets' && x.method === 'POST'); if (!c || c.body.name !== 'New laptop' || c.body.serial !== 'ZZ9' || c.body.purchase_cost !== '1,200.50' || c.body.person_id !== null || typeof c.body.category_id !== 'number') throw new Error(JSON.stringify(c)); });
t('edit form is filled in and patches', async () => { const m = await render(viewAssetForm, 1); need(m, ['Edit AST-00001']); const n = find(m, (x) => x.attrs.id === 'f-name')[0]; if (n.value !== 'Dell Latitude 5440') throw new Error('not prefilled: ' + n.value);
  calls.length = 0; await find(m, (x) => x.tag === 'form')[0].handlers.submit({ preventDefault() {} }); if (!calls.find((x) => x.path === '/assets/1' && x.method === 'PATCH')) throw new Error(JSON.stringify(calls)); });
t('assigning a person in the form moves the status to In use', async () => { const m = await render(viewAssetForm, 1); const p = find(m, (x) => x.attrs.id === 'f-person')[0], s = find(m, (x) => x.attrs.id === 'f-status')[0];
  s.value = 'In stock'; p.value = String(rec['/meta'].people[0].id); p.handlers.change(); if (s.value !== 'In use') throw new Error(s.value); p.value = ''; p.handlers.change(); if (s.value !== 'In stock') throw new Error(s.value); });
t('people page lists people with asset links', async () => { const m = await render(viewPeople); need(m, ['People', 'Add a person', 'Import CSV', '1 asset', 'Show inactive']); ['Jane Smith', 'Bob Jones'].forEach((n) => { if (!find(m, (x) => x.tag === 'input' && x.value === n).length) throw new Error(n + ' missing'); }); });
t('csv import: check file then import', async () => { const m = await render(viewAssets, {}); await byText(m, 'button', 'Import CSV').handlers.click(); const card = find(m, (x) => text(x).indexOf('Import assets from a CSV file') >= 0 && x.tag === 'div')[0];
  need(card, ['Download template', 'Check file']); const file = find(card, (x) => x.tag === 'input' && x.attrs.type === 'file')[0]; file.files = [{ size: 100, name: 'a.csv' }];
  fetchReply.body = { ok: true, dry_run: true, created: 2, updated: 1, unchanged: 0, new_categories: ['Drone'], new_locations: [], ignored_columns: ['Colour'], error_count: 0, errors: [] }; fetched.length = 0;
  await byText(card, 'button', 'Check file').handlers.click(); await Promise.resolve(); await Promise.resolve();
  if (!fetched.length || fetched[0].url !== '/api/assets/import?dry_run=1' || fetched[0].opts.headers['Content-Type'] !== 'text/csv') throw new Error(JSON.stringify(fetched));
  need(card, ['File looks good', '2 to create, 1 to update', 'New categories: Drone', 'Colour', 'Import now']);
  fetchReply.body = { ok: true, dry_run: false, created: 2, updated: 1 }; fetched.length = 0; await byText(card, 'button', 'Import now').handlers.click(); await Promise.resolve();
  if (fetched[0].url !== '/api/assets/import') throw new Error('real import must not be a dry run: ' + fetched[0].url); need(card, ['Imported', '2 created, 1 updated']); });
t('csv import shows row problems and offers no import button', async () => { const m = await render(viewAssets, {}); await byText(m, 'button', 'Import CSV').handlers.click(); const card = find(m, (x) => text(x).indexOf('Import assets from a CSV file') >= 0 && x.tag === 'div')[0];
  find(card, (x) => x.attrs.type === 'file')[0].files = [{ size: 100 }]; fetchReply.body = { ok: false, dry_run: true, created: 0, updated: 0, unchanged: 0, error_count: 2, errors: [{ row: 3, message: 'No person with email x' }, { row: 5, message: 'Choose a category' }] };
  await byText(card, 'button', 'Check file').handlers.click(); await Promise.resolve(); await Promise.resolve(); need(card, ['2 problem(s) - nothing was saved', 'No person with email x', 'Choose a category']); if (byText(card, 'button', 'Import now')) throw new Error('must not offer import'); fetchReply.body = {}; });
t('csv import with no file chosen is refused locally', async () => { const m = await render(viewAssets, {}); await byText(m, 'button', 'Import CSV').handlers.click(); const card = find(m, (x) => x.tag === 'div' && text(x).indexOf('Import assets from') >= 0)[0]; fetched.length = 0; await byText(card, 'button', 'Check file').handlers.click(); if (fetched.length) throw new Error('no request expected'); });
t('admin has all tabs and renders each panel', async () => { const m = await render(viewAdmin); need(m, ['Branding', 'Categories', 'Locations', 'Settings', 'Users', 'Audit log', 'Backup & security']);
  for (const tab of ['Categories', 'Locations', 'Settings', 'Users', 'Audit log', 'Backup & security', 'Branding']) { byText(m, 'button', tab).handlers.click(); }
  byText(m, 'button', 'Categories').handlers.click(); need(m, ['Add a category', 'Delete']); if (!find(m, (x) => x.tag === 'input' && x.value === 'Laptop').length) throw new Error('Laptop row missing'); byText(m, 'button', 'Locations').handlers.click(); if (!find(m, (x) => x.tag === 'input' && x.value === 'Head office').length) throw new Error('Head office row missing');
  byText(m, 'button', 'Settings').handlers.click(); need(m, ['Asset tag prefix', 'AST-00004', 'Time zone']); byText(m, 'button', 'Users').handlers.click(); need(m, ['Add user', 'admin', 'Reset password']);
  byText(m, 'button', 'Backup & security').handlers.click(); need(m, ['Backups', 'Restore from a backup', 'assets-', 'Security']); const x = text(m); if (x.indexOf('tickets-') >= 0 || x.indexOf('email password') >= 0) throw new Error('ticket wording leaked');
  byText(m, 'button', 'Branding').handlers.click(); need(m, ['Branding', 'Company name', 'Upload logo']); });
t('audit panel handles an empty log', async () => { const x = text(auditPanel([])); if (x.indexOf('Nothing recorded yet') < 0) throw new Error(x); });
t('add category sends the name', async () => { const m = await render(viewAdmin); byText(m, 'button', 'Categories').handlers.click(); find(m, (x) => x.attrs.id === 'nl-categories')[0].value = 'Drone'; calls.length = 0;
  await byText(m, 'button', 'Add').handlers.click(); const c = calls.find((x) => x.path === '/categories' && x.method === 'POST'); if (!c || c.body.name !== 'Drone') throw new Error(JSON.stringify(calls)); });
t('people page as a viewer: no write controls, no junk', async () => { me = { id: 2, role: 'viewer', full_name: 'V' }; const m = await render(viewPeople); const x = text(m);
  if (x.indexOf('Add a person') >= 0 || x.indexOf('Import CSV') >= 0) throw new Error('write controls visible'); });
t('asset detail as a viewer: no actions', async () => { me = { id: 2, role: 'viewer', full_name: 'V' }; const m = await render(viewAsset, 2); const x = text(m); if (/Check in|Transfer|Delete|Edit/.test(x)) throw new Error('action visible'); need(m, ['AST-00002', 'History']); });
t('asset detail shows warranty flags without junk', async () => { const m = await render(viewAsset, 2); need(m, ['expired']); const m1 = await render(viewAsset, 1); need(m1, ['soon']); });
t('asset detail says how long until the warranty ends', async () => { const m = await render(viewAsset, 1); if (!/\(in \d+ days\)/.test(text(m))) throw new Error('no countdown'); });
t('money and status helpers', async () => { if (money(18500) !== '18,500.00' && money(18500) !== '18 500,00' && money(18500).indexOf('18') < 0) throw new Error(money(18500));
  const b = statusBadge('Lost or stolen'); if (b.className !== 'badge st-lost-or-stolen') throw new Error(b.className); });

// ================= finance: only admins and managers
const FIN = rec['/finance/summary'];
const wrapperOf = (m, id) => find(m, (n) => n.tag === 'div' && n.children[0] && n.children[0].tag === 'label' && n.children[0].attrs['for'] === id)[0];
function withGo(fn) { const real = go; const seen = []; go = (p, a) => { seen.push([p, a]); }; return Promise.resolve().then(fn).then(() => { go = real; return seen; }, (e) => { go = real; throw e; }); }

t('finance page renders every section', async () => {
  const m = await render(viewFinance);
  need(m, ['Finance', 'Export finance CSV', 'Only admins and managers can see this page', 'Equipment cost in service', 'Book value (estimate)', 'Depreciation to date', 'Subscriptions and licences per year',
    'On order', 'Spent, by year bought', 'Data to fix', 'Equipment in service, grouped by', 'Replacement forecast', 'Retired, lost and stolen equipment', 'Useful life per category']);
  const link = byText(m, 'a', 'Export finance CSV'); if (link.attrs.href !== '/api/finance/export.csv') throw new Error(link.attrs.href);
});
t('finance figures match what the server sent', async () => {
  const m = await render(viewFinance); const x = text(m);
  [FIN.equipment.cost, FIN.equipment.book_value, FIN.recurring.total_annual, FIN.on_order.cost].forEach((n) => { if (x.indexOf(money(n)) < 0) throw new Error('missing ' + money(n)); });
});
t('finance: grouping selector switches the table', async () => {
  const m = await render(viewFinance); const sel = find(m, (n) => n.attrs.id === 'fb-dim')[0];
  for (const dim of ['category', 'cost_centre', 'supplier', 'location']) {
    sel.value = dim; sel.handlers.change(); const x = text(m);
    FIN.breakdown[dim].forEach((r) => { if (x.indexOf(r.name) < 0) throw new Error(dim + ': missing ' + r.name); });
  }
});
t('finance: forecast, subscriptions and disposals list their rows', async () => {
  const m = await render(viewFinance); const x = text(m);
  FIN.forecast.assets.forEach((a) => { if (x.indexOf(a.tag + ' ' + a.name) < 0) throw new Error('forecast ' + a.tag); });
  FIN.recurring.items.forEach((r) => { if (x.indexOf(r.tag + ' ' + r.name) < 0) throw new Error('subscription ' + r.tag); });
  FIN.disposals.items.forEach((r) => { if (x.indexOf(r.tag + ' ' + r.name) < 0) throw new Error('disposal ' + r.tag); });
  if (!FIN.forecast.assets.length || !FIN.recurring.items.length || !FIN.disposals.items.length) throw new Error('the sample data should fill every section');
});
t('finance: a data-to-fix "Show" button opens the filtered asset list', async () => {
  const m = await render(viewFinance); const show = find(m, (n) => n.tag === 'button' && text(n).trim() === 'Show');
  if (!show.length) throw new Error('expected Show buttons for the sample data');
  const seen = await withGo(() => show[0].handlers.click());
  if (seen[0][0] !== 'assets' || !seen[0][1].missing) throw new Error(JSON.stringify(seen));
});
t('finance: changing a useful life saves it and reloads the page', async () => {
  const m = await render(viewFinance); const inp = find(m, (n) => n.tag === 'input' && n.attrs['aria-label'] === 'Useful life in years for Laptop')[0];
  inp.value = '4'; calls.length = 0;
  const seen = await withGo(() => inp.handlers.change());
  const c = calls.find((x) => x.method === 'PUT' && /\/categories\/\d+\/useful-life$/.test(x.path));
  if (!c || c.body.useful_life_years !== 4 || seen[0][0] !== 'finance') throw new Error(JSON.stringify([c, seen]));
});
t('finance: a bad useful life shows the server message and still reloads', async () => {
  const m = await render(viewFinance); const inp = find(m, (n) => n.tag === 'input' && n.attrs['aria-label'] === 'Useful life in years for Server')[0];
  const real = api; api = async () => { throw new Error('Useful life must be between 0 and 50 years'); };
  try { const seen = await withGo(() => inp.handlers.change()); if (seen[0][0] !== 'finance') throw new Error('did not reload'); } finally { api = real; }
});
t('navigation: Finance is offered to admins and managers only', async () => {
  const real = api, labels = {};
  for (const role of ['viewer', 'manager', 'admin']) {
    api = async (path, method, body) => (path === '/auth/me' ? { user: { id: 1, role, full_name: role, email: '', must_change_password: 0 } } : path === '/branding' ? rec['/branding'] : real(path, method, body));
    await boot(); labels[role] = byId['nav'].children.map((b) => text(b).trim().replace(/\s+/g, ' '));
  }
  api = real;
  if (labels.viewer.join() !== 'Dashboard,Assets,People') throw new Error('viewer: ' + labels.viewer);
  if (labels.manager.join() !== 'Dashboard,Assets,People,Finance') throw new Error('manager: ' + labels.manager);
  if (labels.admin.join() !== 'Dashboard,Assets,People,Finance,Admin') throw new Error('admin: ' + labels.admin);
});
t('dashboard: admins see the money cards and they open Finance', async () => {
  const m = await render(viewDashboard); need(m, ['Equipment cost in service', 'Book value (estimate)']);
  const card = find(m, (n) => n.attrs.role === 'link' && text(n).indexOf('Equipment cost in service') >= 0)[0];
  const seen = await withGo(() => card.handlers.click()); if (seen[0][0] !== 'finance') throw new Error(JSON.stringify(seen));
});
t('dashboard: a viewer sees no money at all', async () => {
  me = { id: 2, role: 'viewer', full_name: 'V' }; const m = await render(viewDashboard); const x = text(m);
  if (/cost|book value|ZAR|\d,\d{3}\.\d\d/i.test(x)) throw new Error('money shown to a viewer: ' + x.match(/.{0,30}(cost|book value|ZAR|\d,\d{3}\.\d\d).{0,20}/i)[0]);
});
t('asset page: admins get a Finance card', async () => {
  const m = await render(viewAsset, 1);
  need(m, ['Finance', 'Only admins and managers can see this.', 'Cost type', 'One-off', 'Purchase cost', 'Book value (estimate)', 'Straight-line over 3 years', 'Replace by', 'Cost centre', 'FIN-100', 'PO-1001', 'INV-2001']);
  if (/NaN|undefined/.test(text(m))) throw new Error('junk text');
});
t('asset page: a viewer gets no Finance card and no cost anywhere', async () => {
  me = { id: 2, role: 'viewer', full_name: 'V' }; const m = await render(viewAsset, 1); const x = text(m);
  if (/Finance|Purchase cost|PO number|Cost centre|Book value|FIN-100|PO-1001|INV-2001|18,500|18 500/.test(x)) throw new Error('finance data shown to a viewer');
  need(m, ['AST-00001', 'History']);
});
t('asset page: the Finance card for a retired asset shows disposal details', async () => {
  const a = Object.assign({}, rec['/assets/1'].asset, { status: 'Retired', disposal_date: '2026-10-01', disposal_value: 1500 }); const x = text(financeCard(a));
  if (x.indexOf('Disposal date') < 0 || x.indexOf('2026-10-01') < 0 || x.indexOf('Disposal value') < 0) throw new Error(x);
});
t('asset page: a recurring item shows its annual cost and no book value', async () => {
  const a = Object.assign({}, rec['/assets/1'].asset, { cost_type: 'Recurring', annual_cost: 450000, purchase_cost: null, book_value: null, book_basis: 'recurring cost' }); const x = text(financeCard(a));
  if (x.indexOf('Annual cost') < 0 || x.indexOf('Book value') >= 0 || x.indexOf('Purchase cost') >= 0) throw new Error(x);
});
t('asset form: finance fields are prefilled when editing', async () => {
  const m = await render(viewAssetForm, 1); need(m, ['Finance (only admins and managers can see these)', 'Cost type', 'Cost centre', 'PO number', 'Invoice number']);
  const val = (id) => find(m, (n) => n.attrs.id === id)[0].value;
  if (val('f-po') !== 'PO-1001' || val('f-cc') !== 'FIN-100' || val('f-inv') !== 'INV-2001' || Number(val('f-cost')) !== 18500) throw new Error([val('f-po'), val('f-cc'), val('f-inv'), val('f-cost')].join());
});
t('asset form: the cost fields follow the cost type and status', async () => {
  const m = await render(viewAssetForm, undefined); const get = (id) => find(m, (n) => n.attrs.id === id)[0];
  const wP = wrapperOf(m, 'f-cost'), wA = wrapperOf(m, 'f-annual'), wW = wrapperOf(m, 'f-war'), wD = find(m, (n) => n.tag === 'div' && n.className === 'row' && n.children.some((c) => c.children && c.children[0] && c.children[0].attrs && c.children[0].attrs['for'] === 'f-dd'))[0];
  if (wP.hidden || !wA.hidden || !wD.hidden) throw new Error('start state: ' + [wP.hidden, wA.hidden, wD.hidden]);
  get('f-ctype').value = 'Recurring'; get('f-ctype').handlers.change();
  if (!wP.hidden || wA.hidden || wW.children[0].textContent !== 'Renewal date') throw new Error('recurring state: ' + [wP.hidden, wA.hidden, wW.children[0].textContent]);
  get('f-status').value = 'Retired'; get('f-status').handlers.change(); if (wD.hidden) throw new Error('disposal fields should show for Retired');
  get('f-status').value = 'Lost or stolen'; get('f-status').handlers.change(); if (wD.hidden) throw new Error('disposal fields should show for Lost or stolen');
  get('f-status').value = 'In use'; get('f-status').handlers.change(); if (!wD.hidden) throw new Error('disposal fields should hide again');
  get('f-ctype').value = 'One-off'; get('f-ctype').handlers.change(); if (wP.hidden || !wA.hidden || wW.children[0].textContent !== 'Warranty or support expires') throw new Error('back to one-off');
});
t('asset form: only the cost that applies is sent', async () => {
  const m = await render(viewAssetForm, undefined); const get = (id) => find(m, (n) => n.attrs.id === id)[0]; const form = find(m, (n) => n.tag === 'form')[0];
  const submit = async () => { calls.length = 0; await form.handlers.submit({ preventDefault() {} }); return calls.find((x) => x.path === '/assets' && x.method === 'POST').body; };
  get('f-name').value = 'Thing'; get('f-cat').value = String(rec['/meta'].categories[0].id);
  get('f-cost').value = '999'; get('f-annual').value = '1200'; get('f-dd').value = '2026-11-30'; get('f-dv').value = '250'; get('f-po').value = 'PO-5'; get('f-cc').value = 'IT-1';
  let b = await submit();
  if (b.cost_type !== 'One-off' || b.purchase_cost !== '999' || b.annual_cost !== '' || b.disposal_date !== '' || b.disposal_value !== '' || b.po_number !== 'PO-5' || b.cost_centre !== 'IT-1') throw new Error(JSON.stringify(b));
  get('f-ctype').value = 'Recurring'; get('f-ctype').handlers.change(); get('f-status').value = 'Retired'; get('f-status').handlers.change();
  b = await submit();
  if (b.cost_type !== 'Recurring' || b.purchase_cost !== '' || b.annual_cost !== '1200' || b.disposal_date !== '2026-11-30' || b.disposal_value !== '250') throw new Error(JSON.stringify(b));
});
t('asset list: the "missing data" filter is sent and can be cleared', async () => {
  calls.length = 0; const m = await render(viewAssets, { missing: 'cost' }); const c = calls.find((x) => x.path.indexOf('/assets?') === 0);
  if (c.path.indexOf('missing=cost') < 0) throw new Error(c.path); need(m, ['Missing purchase cost']);
});
t('admin settings: currency is shown and saved', async () => {
  const p = settingsPanel(rec['/settings']); need(p, ['Currency']); const inp = find(p, (n) => n.attrs.id === 'st-cur')[0]; if (inp.value !== rec['/settings'].currency) throw new Error('not prefilled');
  inp.value = 'usd'; calls.length = 0; await byText(p, 'button', 'Save').handlers.click();
  const c = calls.find((x) => x.path === '/settings' && x.method === 'PUT'); if (!c || c.body.currency !== 'usd') throw new Error(JSON.stringify(c));
});
t('money: uses the currency, and never throws on a missing or odd one', async () => {
  meta.currency = 'ZAR'; if (money(18500).indexOf('18') < 0) throw new Error(money(18500));
  meta.currency = undefined; if (money(1234.5).indexOf('1') < 0) throw new Error('no currency');
  meta.currency = 'XX'; if (money(5).indexOf('XX') < 0 && money(5).indexOf('5') < 0) throw new Error('odd currency');
  meta.currency = 'ZAR';
});
t('dashboard: the money cards sit in their own roomy row, not among the counts', async () => {
  const m = await render(viewDashboard); const money_ = find(m, (n) => n.className === 'stats money'); const plain = find(m, (n) => n.className === 'stats');
  if (money_.length !== 1) throw new Error('expected one money row, found ' + money_.length);
  const x = text(money_[0]); if (x.indexOf('Equipment cost in service') < 0 || x.indexOf('Book value (estimate)') < 0) throw new Error(x);
  if (plain.some((r) => /Equipment cost|Book value/.test(text(r)))) throw new Error('a money card is still in the counts row');
});
t('dashboard: a viewer gets no money row at all', async () => {
  me = { id: 2, role: 'viewer', full_name: 'V' }; const m = await render(viewDashboard);
  if (find(m, (n) => n.className === 'stats money').length) throw new Error('money row shown to a viewer');
});
t('finance page: every row of amounts uses the roomy grid', async () => {
  const m = await render(viewFinance); const rows = find(m, (n) => n.className === 'stats money');
  if (rows.length < 3) throw new Error('expected the headline, forecast and disposal rows, found ' + rows.length);
});
t('plural helper', async () => { if (plural(1, 'asset') !== '1 asset' || plural(0, 'asset') !== '0 assets' || plural(2, 'asset') !== '2 assets') throw new Error('plural'); });
t('short money labels', async () => { if (shortMoney(950) !== '950' || shortMoney(12500) !== '13k' || shortMoney(2500000) !== '2.5M' || shortMoney(2000000) !== '2M' || shortMoney(0) !== '0') throw new Error([shortMoney(950), shortMoney(12500), shortMoney(2500000)].join()); });

chain.then(() => print(failures ? failures + ' FAILURE(S)' : 'UI TESTS PASSED'));

