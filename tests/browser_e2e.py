"""Drives a real (headless) Chrome through the app: sign-in, forced password change, assets, people, admin, phone width.
Run it with  sh tests/run_browser_test.sh  - screenshots are written to /tmp/shots."""
import base64, json, re, subprocess, sys, time, urllib.request, os, shutil
import websocket
CH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5053"
PROFILE = "/tmp/cdp-profile"; shutil.rmtree(PROFILE, ignore_errors=True); os.makedirs("/tmp/shots", exist_ok=True)
proc = subprocess.Popen([CH, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--remote-debugging-port=9333", "--user-data-dir=" + PROFILE,
                         "--window-size=1280,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        try: tabs = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json")); break
        except Exception: time.sleep(0.2)
    ws = websocket.create_connection([t for t in tabs if t["type"] == "page"][0]["webSocketDebuggerUrl"], suppress_origin=True, timeout=15)
    seq, problems = [0], []
    def pump(until_id=None, wait=0.0):
        end = time.time() + wait
        while True:
            ws.settimeout(max(0.05, end - time.time()) if until_id is None else 15)
            try: m = json.loads(ws.recv())
            except Exception: return None
            if m.get("method") == "Runtime.exceptionThrown": problems.append("EXCEPTION: " + m["params"]["exceptionDetails"].get("exception", {}).get("description", str(m["params"]["exceptionDetails"]))[:300])
            elif m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] in ("error", "warning"): problems.append("console." + m["params"]["type"] + ": " + " ".join(str(a.get("value", a.get("description", ""))) for a in m["params"]["args"])[:300])
            elif m.get("method") == "Log.entryAdded" and m["params"]["entry"]["level"] in ("error",): problems.append("browser: " + m["params"]["entry"]["text"][:200] + " " + m["params"]["entry"].get("url", ""))
            if until_id is not None and m.get("id") == until_id: return m
            if until_id is None and time.time() >= end: return None
    def cdp(method, **params):
        seq[0] += 1; ws.send(json.dumps({"id": seq[0], "method": method, "params": params})); r = pump(seq[0]); return r.get("result", r)
    def js(expr): 
        r = cdp("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError("JS failed: " + json.dumps(r["exceptionDetails"])[:300])
        return r["result"].get("value")
    def wait_for(expr, what, secs=8):
        end = time.time() + secs
        while time.time() < end:
            if js(expr): return True
            pump(wait=0.15)
        raise RuntimeError("timed out waiting for: " + what + " | page text: " + str(js("document.body.innerText.slice(0,300)")))
    def shot(name): open("/tmp/shots/%s.png" % name, "wb").write(base64.b64decode(cdp("Page.captureScreenshot", format="png")["data"])); print("   screenshot:", name)
    def step(title): print("\n- " + title); problems_before.append(len(problems))
    problems_before = []
    for d in ("Page", "Runtime", "Log"): cdp(d + ".enable")
    cdp("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)
    click_nav = lambda label: js("[...document.querySelectorAll('#nav button')].find(b=>b.textContent.trim()==%s).click()" % json.dumps(label))
    def login_as(user, pw):
        js("document.getElementById('btn-logout').click()"); wait_for("(()=>{const e=document.querySelector('#login-form');return !!e && !e.closest('[hidden]') && e.offsetParent!==null})()", "login page")
        js("document.getElementById('lg-user').value=%s;document.getElementById('lg-pass').value=%s;document.getElementById('login-form').requestSubmit()" % (json.dumps(user), json.dumps(pw)))
        wait_for("(()=>{const e=document.querySelector('#app-view');return !!e && !e.hidden && e.offsetParent!==null})()", "app after signing in as " + user)
        pump(wait=0.5)
    menu = lambda: js("[...document.querySelectorAll('#nav button')].map(b=>b.textContent.trim()).join(',')")
    page_text = lambda: js("document.getElementById('main').innerText")
    finance_loaded = "document.querySelector('#main h2') && document.querySelector('#main h2').innerText==='Finance' && document.body.innerText.includes('Useful life per category')"
    visible = lambda sel: "(()=>{const e=document.querySelector('%s');return !!e && !e.hidden && e.offsetParent!==null})()" % sel

    step("open the login page"); cdp("Page.navigate", url=BASE + "/"); wait_for(visible("#login-form"), "login form"); shot("01-login")
    step("wrong password is rejected with a message")
    js("document.getElementById('lg-user').value='admin';document.getElementById('lg-pass').value='wrong-pass-123';document.getElementById('login-form').requestSubmit()")
    wait_for("document.getElementById('lg-error').textContent.length>0", "error message"); print("   message:", js("document.getElementById('lg-error').textContent"))
    step("sign in with the first-run password: the forced password dialog must appear")
    js("document.getElementById('lg-user').value='admin';document.getElementById('lg-pass').value='Temp-first-pass-1';document.getElementById('login-form').requestSubmit()")
    wait_for("document.getElementById('pw-dialog').open", "password dialog"); shot("02-forced-password-dialog")
    print("   cancel button hidden (cannot dismiss):", js("document.getElementById('pw-cancel').hidden"))
    step("weak password is refused, then a good one is accepted")
    js("document.getElementById('pw-cur').value='Temp-first-pass-1';document.getElementById('pw-new').value='short';document.getElementById('pw-conf').value='short';document.getElementById('pw-form').requestSubmit()")
    wait_for("document.getElementById('pw-err').textContent.length>0", "policy message"); print("   message:", js("document.getElementById('pw-err').textContent"))
    js("document.getElementById('pw-new').value='My-own-pass-2026';document.getElementById('pw-conf').value='My-own-pass-2026';document.getElementById('pw-form').requestSubmit()")
    wait_for(visible("#app-view") + "&&document.querySelectorAll('.stat').length>3", "dashboard"); pump(wait=0.6); shot("03-dashboard")
    print("   signed in as:", js("document.getElementById('who').textContent"), "| nav:", js("[...document.querySelectorAll('#nav button')].map(b=>b.textContent).join(', ')"))
    step("assets list"); click_nav("Assets"); wait_for("document.querySelectorAll('tbody tr.click').length>=10", "asset rows"); shot("04-assets")
    print("   rows:", js("document.querySelectorAll('tbody tr.click').length"), "|", js("document.querySelector('.pager').innerText.replace(/\\s+/g,' ')"))
    step("search narrows the list"); js("const q=document.querySelector('.filters input');q.value='server';q.dispatchEvent(new Event('input',{bubbles:true}))")
    wait_for("document.querySelectorAll('tbody tr.click').length===2", "2 server rows"); print("   rows for 'server':", js("document.querySelectorAll('tbody tr.click').length"))
    step("asset detail, then check-in"); js("document.querySelector('.filters input').value='';document.querySelector('.filters input').dispatchEvent(new Event('input',{bubbles:true}))"); pump(wait=0.8)
    js("[...document.querySelectorAll('tbody tr.click')].find(r=>r.innerText.includes('L-001')||r.innerText.includes('AST-00001')).click()"); wait_for("document.querySelector('#main h2') && document.querySelector('#main h2').innerText.includes('AST-00001')", "asset page"); pump(wait=0.3); shot("05-asset-detail")
    js("[...document.querySelectorAll('button')].find(b=>b.textContent==='Check in').click()"); wait_for("document.body.innerText.includes('Checked in from')", "check-in recorded"); pump(wait=0.3); shot("06-after-checkin")
    print("   now:", js("[...document.querySelectorAll('.badge')].map(b=>b.textContent).slice(0,2).join(' / ')"), "| button now:", js("[...document.querySelectorAll('button')].some(b=>b.textContent==='Check out') ? 'Check out' : '?'"))
    step("new asset form"); click_nav("Assets"); wait_for("[...document.querySelectorAll('button')].some(b=>b.textContent==='New asset')", "button"); js("[...document.querySelectorAll('button')].find(b=>b.textContent==='New asset').click()")
    wait_for("!!document.getElementById('f-name')", "form"); js("document.getElementById('f-name').value='Browser test laptop';document.querySelector('#main form').requestSubmit()")
    wait_for("document.querySelector('#main form .error').textContent.length>0", "category message"); print("   no category chosen ->", js("document.querySelector('#main form .error').textContent"))
    js("const s=document.getElementById('f-cat');s.value=[...s.options].find(o=>o.text==='Laptop').value;document.getElementById('f-serial').value='BT-1';document.getElementById('f-war').value='2027-03-01';document.querySelector('#main form').requestSubmit()")
    wait_for("document.querySelector('#main h2') && document.querySelector('#main h2').innerText.includes('Browser test laptop')", "new asset page"); print("   created:", js("document.querySelector('#main h2').innerText"))
    step("people"); click_nav("People"); wait_for("document.querySelectorAll('tbody tr').length>=4", "people rows"); shot("07-people")
    step("admin: each tab opens")
    click_nav("Admin"); wait_for("document.querySelectorAll('[role=tab]').length===7", "tabs")
    for tab in ("Branding", "Categories", "Locations", "Settings", "Users", "Audit log", "Backup & security"):
        js("[...document.querySelectorAll('[role=tab]')].find(t=>t.textContent==%s).click()" % json.dumps(tab)); pump(wait=0.25)
        print("   %-18s %s" % (tab, js("document.querySelector('[role=tabpanel]').innerText.replace(/\\s+/g,' ').slice(0,70)")))
        if tab in ("Branding", "Backup & security"): shot("08-admin-" + tab.split()[0].lower())
    step("finance page as admin")
    click_nav("Finance"); wait_for(finance_loaded, "finance page"); pump(wait=0.5); shot("10-finance-top")
    cdp("Emulation.setDeviceMetricsOverride", width=1280, height=2300, deviceScaleFactor=1, mobile=False); pump(wait=0.5); shot("10-finance-full")
    cdp("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)
    print("   cards:", js("[...document.querySelectorAll('#main .stat')].slice(0,5).map(s=>s.innerText.replace(/\\s+/g,' ')).join(' | ')"))
    js("(()=>{const sel=document.getElementById('fb-dim');sel.value='cost_centre';sel.dispatchEvent(new Event('change'))})()"); pump(wait=0.3)
    print("   by cost centre:", js("document.querySelectorAll('#main table')[0].innerText.replace(/\\s+/g,' ').slice(0,170)"))
    print("   export:", js("fetch('/api/finance/export.csv').then(r=>r.status+' '+r.headers.get('content-type'))"))
    click_nav("Admin"); wait_for("document.querySelectorAll('[role=tab]').length===7", "tabs"); js("[...document.querySelectorAll('[role=tab]')].find(t=>t.textContent==='Settings').click()"); pump(wait=0.3)
    print("   admin Settings has a currency field:", js("!!document.getElementById('st-cur')"), "=", js("document.getElementById('st-cur').value"))
    step("money cards fit their cards at a laptop width (1024px) and with a huge amount")
    OVERFLOW_JS = r"""[...document.querySelectorAll('#main .stat')].filter(c=>{const b=c.querySelector('b');if(!b)return false;const rg=document.createRange();rg.selectNodeContents(b);const t=rg.getBoundingClientRect(),k=c.getBoundingClientRect();return t.right>k.right-1||t.left<k.left||t.bottom>k.bottom;}).map(c=>c.innerText.replace(/\s+/g,' ')).join(' | ')"""
    cdp("Emulation.setDeviceMetricsOverride", width=1024, height=768, deviceScaleFactor=1, mobile=False)
    click_nav("Dashboard"); wait_for("document.querySelectorAll('#main .stat').length>5 && document.body.innerText.includes('Equipment cost in service')", "dashboard cards"); pump(wait=0.5); shot("16-dashboard-1024")
    bad = js(OVERFLOW_JS); print("   dashboard amounts spilling out of their card:", bad or "none")
    if bad: raise RuntimeError("dashboard amounts overflow their card at 1024px: " + bad)
    js("(()=>{const b=[...document.querySelectorAll('#main .stat b')].find(x=>x.innerText.includes('ZAR'));b.textContent='ZAR 12,345,678,901.23'})()"); pump(wait=0.2); shot("16-dashboard-1024-huge")
    bad = js(OVERFLOW_JS); print("   same with a 12-digit amount:", bad or "none")
    if bad: raise RuntimeError("a huge amount overflows its card: " + bad)
    click_nav("Finance"); wait_for(finance_loaded, "finance page at 1024px"); pump(wait=0.5); shot("17-finance-1024")
    bad = js(OVERFLOW_JS); print("   finance amounts spilling out of their card:", bad or "none")
    if bad: raise RuntimeError("finance amounts overflow their card at 1024px: " + bad)
    cdp("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)
    step("sign out and back in with the new password"); js("document.getElementById('btn-logout').click()"); wait_for(visible("#login-form"), "login page")
    js("document.getElementById('lg-user').value='admin';document.getElementById('lg-pass').value='My-own-pass-2026';document.getElementById('login-form').requestSubmit()")
    wait_for(visible("#app-view"), "app after login (no forced dialog this time)"); print("   forced dialog shown again:", js("document.getElementById('pw-dialog').open"))
    step("a VIEWER signs in: no finance anywhere")
    login_as("view1", "Role-pass-2026"); labels = menu(); print("   menu:", labels)
    if "Finance" in labels or "Admin" in labels: raise RuntimeError("a viewer is offered a restricted menu item: " + labels)
    dash = page_text(); shot("11-viewer-dashboard")
    if re.search(r"cost|book value|\d,\d{3}\.\d\d", dash, re.I): raise RuntimeError("money on the viewer's dashboard")
    click_nav("Assets"); wait_for("document.querySelectorAll('tbody tr.click').length>=10", "asset rows")
    js("[...document.querySelectorAll('tbody tr.click')].find(r=>r.innerText.includes('AST-00001')).click()"); wait_for("document.querySelector('#main h2') && document.querySelector('#main h2').innerText.includes('AST-00001')", "asset page"); pump(wait=0.3); shot("12-viewer-asset")
    page = page_text()
    for bad in ("Finance", "Purchase cost", "PO number", "Cost centre", "Book value", "PO-1001", "FIN-100", "INV-2001", "18,500", "18500"):
        if bad in page: raise RuntimeError("a viewer can see: " + bad)
    blocked = js("Promise.all(['/api/finance/summary','/api/finance/export.csv','/api/assets/template.csv','/api/assets?sort=cost','/api/assets?missing=cost'].map(u=>fetch(u).then(r=>r.status))).then(a=>a.join(','))")
    print("   direct requests for money data answer:", blocked)
    if blocked != "403,403,403,403,403": raise RuntimeError("a restricted request was not refused: " + blocked)
    raw = js("fetch('/api/assets?page_size=200').then(r=>r.text())") + js("fetch('/api/assets/1').then(r=>r.text())") + js("fetch('/api/dashboard').then(r=>r.text())")
    for key in ("purchase_cost", "po_number", "invoice_number", "cost_centre", "annual_cost", "book_value", "disposal_value"):
        if key in raw: raise RuntimeError("the server sent a viewer: " + key)
    header = js("fetch('/api/assets/export.csv').then(r=>r.text())").splitlines()[0]
    if "purchase_cost" in header or "cost_centre" in header: raise RuntimeError("viewer export has finance columns: " + header)
    print("   viewer: menu, dashboard, asset page, list and dashboard data, CSV export and 5 direct requests all clear of finance data")
    step("a MANAGER signs in: Finance yes, Admin no")
    login_as("mgr1", "Role-pass-2026"); labels = menu(); print("   menu:", labels)
    if "Finance" not in labels or "Admin" in labels: raise RuntimeError("manager menu is wrong: " + labels)
    click_nav("Finance"); wait_for(finance_loaded, "finance page for a manager"); pump(wait=0.5); shot("13-finance-manager")
    print("   settings (admin only) for a manager:", js("fetch('/api/settings').then(r=>r.status)"))
    click_nav("Assets"); wait_for("document.querySelectorAll('tbody tr.click').length>=10", "asset rows")
    js("[...document.querySelectorAll('tbody tr.click')].find(r=>r.innerText.includes('AST-00001')).click()"); wait_for("document.querySelector('#main h2') && document.querySelector('#main h2').innerText.includes('AST-00001')", "asset page"); pump(wait=0.3); shot("14-manager-asset")
    page = page_text()
    for need_ in ("Finance", "Purchase cost", "Book value (estimate)", "PO-1001", "FIN-100"):
        if need_ not in page: raise RuntimeError("a manager cannot see: " + need_)
    print("   manager sees the Finance card on an asset")
    step("narrow screen (phone width)"); cdp("Emulation.setDeviceMetricsOverride", width=400, height=800, deviceScaleFactor=1, mobile=True); click_nav("Assets"); pump(wait=1.0); shot("09-phone-assets"); click_nav("Finance"); wait_for(finance_loaded, "finance page on a phone"); pump(wait=0.6); shot("15-phone-finance")
    print("   finance page wider than the phone screen:", js("document.documentElement.scrollWidth > window.innerWidth"))
    clipped = js("[...document.querySelectorAll('#main .stat b')].filter(b=>b.scrollWidth>b.clientWidth+1).map(b=>b.innerText).join(' | ')")
    print("   amounts cut off on the phone:", clipped or "none")
    if clipped: raise RuntimeError("amounts are clipped on a phone: " + clipped)
    print("   page wider than screen (horizontal scroll):", js("document.documentElement.scrollWidth > window.innerWidth"))
    print("\n=== browser problems reported: %d ===" % len(problems))
    for p in problems: print("  ", p)
finally:
    proc.terminate()
