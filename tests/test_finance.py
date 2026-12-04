"""Finance tests: who can see money, and whether the numbers are right.

Run:  venv/bin/python tests/test_finance.py      (uses a throwaway database, never your real one)
The date is fixed at 2026-12-03 so every depreciation figure can be checked by hand.
"""
import csv
import io
import json
import os
import sqlite3
import sys
import tempfile
from datetime import date, datetime, timezone

os.environ["DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.getcwd())
import app as A  # noqa: E402

clock = {"now": datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)}
A.now_utc = lambda: clock["now"]
TODAY = date(2026, 12, 3)


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.get_data(as_text=True)[:300])
    return r.get_json() if r.is_json else r


def hashed(pw):
    return A.generate_password_hash(pw, method="pbkdf2:sha256")


def setup():
    A.init_db()
    with A.get_db() as c:
        c.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE username='admin'", (hashed("Admin-pass-11"),))
        for u, role in (("mia", "manager"), ("vic", "viewer")):
            c.execute("INSERT INTO users(username,full_name,email,password_hash,role) VALUES(?,?,?,?,?)", (u, u.title(), u + "@x.com", hashed("Start-pass-33"), role))
    clients = {k: A.app.test_client() for k in ("adm", "mia", "vic", "anon")}
    for k, (u, p) in (("adm", ("admin", "Admin-pass-11")), ("mia", ("mia", "Start-pass-33")), ("vic", ("vic", "Start-pass-33"))):
        ok(clients[k].post("/api/auth/login", json={"username": u, "password": p}))
    return clients


adm, mia, vic, anon = (lambda c: (c["adm"], c["mia"], c["vic"], c["anon"]))(setup())
cats = {c["name"]: c["id"] for c in ok(adm.get("/api/meta"))["categories"]}
ok(mia.post("/api/locations", json={"name": "Server room"}), 201)
SROOM = [l["id"] for l in ok(adm.get("/api/meta"))["locations"] if l["name"] == "Server room"][0]
assert ok(adm.get("/api/meta"))["currency"] == "ZAR"


def mk(cat, name, **kw):
    body = dict(name=name, category_id=cats[cat])
    body.update(kw)
    return ok(mia.post("/api/assets", json=body), 201)["id"]


ids = {}
ids["LA"] = mk("Laptop", "Laptop A", cost_centre="FIN", supplier="Dell", status="In use", purchase_cost="12,000.00", purchase_date="2025-06-03", po_number="PO-SECRET-1", invoice_number="INV-SECRET-9")
ids["LB"] = mk("Laptop", "Laptop B", cost_centre="FIN", supplier="Dell", status="In stock", purchase_cost=20000, purchase_date="2023-12-03")
ids["SV"] = mk("Server", "Server", cost_centre="IT", supplier="HPE", status="In use", purchase_cost=100000, purchase_date="2024-12-03", end_of_life="2027-03-01", location_id=SROOM)
ids["LD"] = mk("Laptop", "Laptop D", status="In use", purchase_cost=10000, purchase_date="2022-12-03")
ids["LC"] = mk("Laptop", "Laptop C (retired)", status="Retired", purchase_cost=15000, purchase_date="2022-01-10", disposal_date="2026-10-01", disposal_value=1500)
ids["M365"] = mk("Software licence", "Microsoft 365", cost_type="Recurring", annual_cost="450000", status="In use", warranty_expiry="2027-02-01", supplier="MS partner", cost_centre="IT")
ids["SUB"] = mk("Software licence", "Support contract", cost_type="Recurring", status="In use")
ids["ON"] = mk("Laptop", "Laptop on order", status="On order", purchase_cost=20000)
ids["MN"] = mk("Monitor", "Monitor no cost", status="In stock")
ids["ME"] = mk("Monitor", "Monitor E", status="In use", purchase_cost=5000)
ids["PH"] = mk("Mobile phone", "Lost phone", status="Lost or stolen", purchase_cost=8000, purchase_date="2025-01-01")

SV_BOOK = round(100000 * (1 - 730 / 1826), 2)          # 2024-12-03 -> 2029-12-03 is 1826 days; 730 days have passed
assert (date(2029, 12, 3) - date(2024, 12, 3)).days == 1826 and (TODAY - date(2024, 12, 3)).days == 730
assert (date(2028, 6, 3) - date(2025, 6, 3)).days == 1096 and (TODAY - date(2025, 6, 3)).days == 548      # laptop A: exactly half way

# ================================================================= who may see what
FIN_KEYS = ("purchase_cost", "cost_type", "annual_cost", "po_number", "invoice_number", "cost_centre", "disposal_value",
            "book_value", "book_basis", "replace_by", "replace_by_basis", "replace_in_days", "useful_life_years")
LEAKS = ("SECRET", "12000.0", "100000.0", "450000.0", "12000.00", "100000.00", "450000.00")

assert anon.get("/api/finance/summary").status_code == 401 and anon.get("/api/finance/export.csv").status_code == 401
for client in (vic,):
    for path in ("/api/finance/summary", "/api/finance/export.csv", "/api/assets/template.csv"):
        assert client.get(path).status_code == 403, path
    assert client.put("/api/categories/%d/useful-life" % cats["Laptop"], json={"useful_life_years": 5}).status_code == 403
    for q in ("missing=cost", "missing=purchase_date", "sort=cost"):
        assert client.get("/api/assets?" + q).status_code == 403, q
    assert client.post("/api/assets/import", data=b"name,category\nx,Laptop\n", content_type="text/csv").status_code == 403
for client, who in ((adm, "admin"), (mia, "manager")):
    ok(client.get("/api/finance/summary")); ok(client.get("/api/finance/export.csv")); ok(client.get("/api/assets/template.csv"))
    assert ok(client.get("/api/assets?sort=cost&dir=desc&page_size=1"))["assets"][0]["purchase_cost"] == 100000.0, who

# a viewer must never receive money or procurement details, from any route
v_list = ok(vic.get("/api/assets?page_size=200"))
assert v_list["total"] == 11
for a in v_list["assets"]:
    assert not [k for k in FIN_KEYS if k in a], [k for k in FIN_KEYS if k in a]
v_detail = ok(vic.get("/api/assets/%d" % ids["LA"]))
assert not [k for k in FIN_KEYS if k in v_detail["asset"]]
v_dash = ok(vic.get("/api/dashboard")); assert v_dash["finance"] is None
v_export = vic.get("/api/assets/export.csv").get_data(as_text=True)
v_header = list(csv.reader(io.StringIO(v_export.lstrip("\ufeff"))))[0]
assert not set(A.FINANCE_COLS) & set(v_header), v_header
for name, text in (("list", json.dumps(v_list)), ("detail", json.dumps(v_detail)), ("dashboard", json.dumps(v_dash)), ("export", v_export),
                   ("meta", json.dumps(ok(vic.get("/api/meta"))))):
    for leak in LEAKS:
        assert leak not in text, (name, leak)
print("viewers cannot reach finance data OK")

# the history log: cost changes are recorded, but hidden from viewers (detail page and the dashboard activity list)
ok(mia.patch("/api/assets/%d" % ids["LA"], json={"purchase_cost": 13000, "po_number": "PO-SECRET-2", "model": "5440"}))
admin_hist = [h["change"] for h in ok(adm.get("/api/assets/%d" % ids["LA"]))["history"]]
viewer_hist = [h["change"] for h in ok(vic.get("/api/assets/%d" % ids["LA"]))["history"]]
assert "Purchase cost: 12000.0 -> 13000.0" in admin_hist and "PO number: PO-SECRET-1 -> PO-SECRET-2" in admin_hist and "Model: (none) -> 5440" in admin_hist
assert "Model: (none) -> 5440" in viewer_hist and not [h for h in viewer_hist if "cost" in h.lower() or "PO " in h or "SECRET" in h], viewer_hist
recent_v = " ".join(r["change"] for r in ok(vic.get("/api/dashboard"))["recent"]); recent_a = " ".join(r["change"] for r in ok(mia.get("/api/dashboard"))["recent"])
assert "Purchase cost" not in recent_v and "SECRET" not in recent_v and "Purchase cost" in recent_a
ok(mia.patch("/api/assets/%d" % ids["LA"], json={"purchase_cost": 12000, "po_number": "PO-SECRET-1"}))      # put it back for the maths below
print("history is filtered for viewers OK")

# ================================================================= the numbers
f = ok(mia.get("/api/finance/summary"))
assert f["currency"] == "ZAR" and f["today"] == "2026-12-03"
eq = f["equipment"]
assert eq["count"] == 6 and eq["cost"] == 147000.0, eq
assert eq["book_value"] == round(6000 + 0 + SV_BOOK + 0 + 5000, 2) and eq["depreciation"] == round(147000 - eq["book_value"], 2), eq
assert f["on_order"] == {"count": 1, "cost": 20000.0}
assert f["recurring"]["total_annual"] == 450000.0 and f["recurring"]["count"] == 2
assert f["recurring"]["items"][0]["name"] == "Microsoft 365" and f["recurring"]["items"][0]["days_left"] == 60 and f["recurring"]["items"][1]["annual_cost"] is None
spend = {r["year"]: r for r in f["spend_by_year"]}
assert sorted(spend) == [2021, 2022, 2023, 2024, 2025, 2026]
assert (spend[2022]["count"], spend[2022]["cost"]) == (2, 25000.0) and spend[2023]["cost"] == 20000.0 and spend[2024]["cost"] == 100000.0
assert (spend[2025]["count"], spend[2025]["cost"]) == (2, 20000.0) and spend[2026]["cost"] == 0.0 and spend[2021]["cost"] == 0.0
by = lambda dim: {r["name"]: r for r in f["breakdown"][dim]}
cc = by("cost_centre")
assert (cc["FIN"]["count"], cc["FIN"]["cost"], cc["FIN"]["book_value"]) == (2, 32000.0, 6000.0), cc["FIN"]
assert (cc["IT"]["count"], cc["IT"]["cost"], cc["IT"]["book_value"]) == (1, 100000.0, SV_BOOK)
assert (cc["(none)"]["count"], cc["(none)"]["cost"], cc["(none)"]["book_value"]) == (3, 15000.0, 5000.0)
assert [r["name"] for r in f["breakdown"]["cost_centre"]] == ["IT", "FIN", "(none)"], "sorted by cost, biggest first"
cat = by("category"); assert (cat["Laptop"]["count"], cat["Laptop"]["cost"]) == (3, 42000.0) and cat["Server"]["count"] == 1 and (cat["Monitor"]["count"], cat["Monitor"]["cost"]) == (2, 5000.0)
assert "Software licence" not in cat and "Mobile phone" not in cat, "recurring and lost items are not equipment in service"
assert by("supplier")["Dell"]["cost"] == 32000.0 and by("supplier")["HPE"]["count"] == 1 and by("supplier")["(none)"]["count"] == 3
assert by("location")["Server room"]["count"] == 1 and by("location")["(none)"]["count"] == 5
fc = f["forecast"]
assert fc["buckets"]["overdue"] == {"count": 1, "cost": 10000.0} and fc["buckets"]["next12"] == {"count": 2, "cost": 120000.0} and fc["buckets"]["next24"] == {"count": 1, "cost": 12000.0}, fc["buckets"]
assert fc["unknown"] == 2 and fc["listed_of"] == 4
assert [a["name"] for a in fc["assets"]] == ["Laptop D", "Laptop B", "Server", "Laptop A"]
assert (fc["assets"][2]["basis"], fc["assets"][2]["replace_by"], fc["assets"][2]["days"]) == ("end of life date", "2027-03-01", 88)
assert (fc["assets"][3]["basis"], fc["assets"][3]["replace_by"], fc["assets"][3]["days"]) == ("useful life", "2028-06-03", 548)
dsp = f["disposals"]
assert (dsp["count"], dsp["cost"], dsp["proceeds"]) == (2, 23000.0, 1500.0) and [i["name"] for i in dsp["items"]] == ["Laptop C (retired)", "Lost phone"]
dq = f["data_quality"]; assert (dq["no_cost"], dq["no_purchase_date"], dq["recurring_no_annual"]) == (1, 2, 1) and dq["categories_without_life"] == []
assert [c["name"] for c in f["categories"]][:2] == ["Desktop", "Laptop"] and {c["name"]: c["useful_life_years"] for c in f["categories"]}["Laptop"] == 3
print("finance summary maths OK")

# one asset, worked out by hand, and the page, the asset view and the dashboard all agree
la = ok(mia.get("/api/assets/%d" % ids["LA"]))["asset"]
assert (la["book_value"], la["book_basis"], la["replace_by"], la["replace_by_basis"], la["useful_life_years"]) == (6000.0, "straight-line", "2028-06-03", "useful life", 3)
lb = ok(mia.get("/api/assets/%d" % ids["LB"]))["asset"]; assert lb["book_value"] == 0.0 and lb["replace_by"] == "2026-12-03" and lb["replace_in_days"] == 0
sv = ok(mia.get("/api/assets/%d" % ids["SV"]))["asset"]; assert sv["book_value"] == SV_BOOK and sv["replace_by"] == "2027-03-01" and sv["replace_by_basis"] == "end of life date"
m = ok(mia.get("/api/assets/%d" % ids["M365"]))["asset"]; assert m["book_value"] is None and m["book_basis"] == "recurring cost" and m["purchase_cost"] is None and m["annual_cost"] == 450000.0
on = ok(mia.get("/api/assets/%d" % ids["ON"]))["asset"]; assert on["book_value"] is None and on["book_basis"] == "not in service"
me_ = ok(mia.get("/api/assets/%d" % ids["ME"]))["asset"]; assert me_["book_value"] == 5000.0 and me_["book_basis"] == "no purchase date"
mn = ok(mia.get("/api/assets/%d" % ids["MN"]))["asset"]; assert mn["book_value"] is None and mn["book_basis"] == "no cost recorded"
listed = ok(adm.get("/api/assets?page_size=200"))["assets"]
per_asset = round(sum(a["book_value"] or 0 for a in listed if a["status"] in A.IN_SERVICE and a["cost_type"] == "One-off"), 2)
assert per_asset == eq["book_value"], (per_asset, eq["book_value"])
dash = ok(adm.get("/api/dashboard"))["finance"]
assert dash == {"equipment_cost": 147000.0, "book_value": eq["book_value"], "recurring_annual": 450000.0}
print("asset page, dashboard and finance page agree OK")

# ================================================================= validation
good = dict(name="V", category_id=cats["Laptop"])
bad_cases = [
    (dict(good, cost_type="Weekly"), "cost type"),
    (dict(good, cost_type="Recurring", purchase_cost=100), "recurring item has an annual cost"),
    (dict(good, annual_cost=100), "only for recurring"),
    (dict(good, status="In use", disposal_date="2026-01-01"), "Disposal details"),
    (dict(good, status="In stock", disposal_value=5), "Disposal details"),
    (dict(good, purchase_cost=-5), "between 0"),
    (dict(good, purchase_cost="abc"), "number"),
    (dict(good, cost_type="Recurring", annual_cost="x"), "number"),
    (dict(good, po_number="x" * 61), "too long"),
    (dict(good, cost_centre="y" * 61), "too long"),
    (dict(good, status="Retired", disposal_date="31/31/2026"), "valid date"),
]
for body, expect in bad_cases:
    r = mia.post("/api/assets", json=body)
    assert r.status_code == 400 and expect.lower() in r.get_json()["error"].lower(), (body, r.get_json())
t1 = ok(mia.post("/api/assets", json=dict(good, name="Switch type", purchase_cost=500)), 201)["id"]
ok(mia.patch("/api/assets/%d" % t1, json={"cost_type": "Recurring", "annual_cost": "1,200.50", "purchase_cost": ""}))
a = ok(mia.get("/api/assets/%d" % t1))["asset"]; assert (a["cost_type"], a["purchase_cost"], a["annual_cost"]) == ("Recurring", None, 1200.5)
ok(mia.patch("/api/assets/%d" % t1, json={"cost_type": "One-off", "annual_cost": "", "purchase_cost": "700"}))
a = ok(mia.get("/api/assets/%d" % t1))["asset"]; assert (a["cost_type"], a["purchase_cost"], a["annual_cost"]) == ("One-off", 700.0, None)
ok(mia.patch("/api/assets/%d" % t1, json={"cost_type": "subscription"}))      # friendly words are accepted
assert ok(mia.get("/api/assets/%d" % t1))["asset"]["cost_type"] == "Recurring"
ok(mia.patch("/api/assets/%d" % t1, json={"status": "Retired", "disposal_date": "2026-11-30", "disposal_value": "250"}))
a = ok(mia.get("/api/assets/%d" % t1))["asset"]; assert a["disposal_date"] == "2026-11-30" and a["disposal_value"] == 250.0
ok(mia.patch("/api/assets/%d" % t1, json={"status": "In stock"}))                # bringing it back clears the disposal details
a = ok(mia.get("/api/assets/%d" % t1))["asset"]; assert a["disposal_date"] is None and a["disposal_value"] is None
hist = [h["change"] for h in ok(adm.get("/api/assets/%d" % t1))["history"]]
assert "Disposal value: 250.0 -> (none)" in hist and "Disposal date: 2026-11-30 -> (none)" in hist
assert not [h for h in ok(vic.get("/api/assets/%d" % t1))["history"] if "Disposal value" in h["change"] or "Annual cost" in h["change"]]
assert vic.post("/api/assets", json=good).status_code == 403 and vic.patch("/api/assets/%d" % t1, json={"purchase_cost": 1}).status_code == 403
ok(adm.delete("/api/assets/%d" % t1))
print("validation + type switching + disposal clearing OK")

# ================================================================= useful life + currency
LAP = cats["Laptop"]
for bad in (-1, 51, "x", 2.5, True, None, [1]):
    assert mia.put("/api/categories/%d/useful-life" % LAP, json={"useful_life_years": bad}).status_code == 400, bad
assert mia.put("/api/categories/99999/useful-life", json={"useful_life_years": 3}).status_code == 404
ok(mia.put("/api/categories/%d/useful-life" % LAP, json={"useful_life_years": 0}))
f0 = ok(mia.get("/api/finance/summary"))
assert ok(mia.get("/api/assets/%d" % ids["LA"]))["asset"]["book_value"] == 12000.0 and ok(mia.get("/api/assets/%d" % ids["LA"]))["asset"]["book_basis"] == "not depreciated"
assert f0["data_quality"]["categories_without_life"] == [{"name": "Laptop", "assets": 3}]
assert f0["forecast"]["unknown"] == 5 and f0["forecast"]["buckets"]["overdue"]["count"] == 0, f0["forecast"]      # laptops now have no replace-by date
ok(mia.put("/api/categories/%d/useful-life" % LAP, json={"useful_life_years": 3}))
assert ok(mia.get("/api/finance/summary"))["equipment"]["book_value"] == eq["book_value"]
audit_text = " ".join(x["detail"] for x in ok(adm.get("/api/audit"))["audit"]); assert "Laptop: 3 -> 0 years" in audit_text and "Laptop: 0 -> 3 years" in audit_text
assert mia.put("/api/settings", json={"tag_prefix": "AST", "timezone": "UTC", "currency": "USD"}).status_code == 403
for bad in ("US", "DOLLARS", "12$", ""):
    assert adm.put("/api/settings", json={"tag_prefix": "AST", "timezone": "UTC", "currency": bad}).status_code == 400, bad
ok(adm.put("/api/settings", json={"tag_prefix": "AST", "timezone": "Africa/Johannesburg", "currency": "usd"}))
assert ok(vic.get("/api/meta"))["currency"] == "USD" and ok(mia.get("/api/finance/summary"))["currency"] == "USD" and ok(adm.get("/api/settings"))["currency"] == "USD"
ok(adm.put("/api/settings", json={"tag_prefix": "AST", "timezone": "Africa/Johannesburg"}))          # currency is optional and left alone
assert ok(adm.get("/api/settings"))["currency"] == "USD"
ok(adm.put("/api/settings", json={"tag_prefix": "AST", "timezone": "Africa/Johannesburg", "currency": "ZAR"}))
print("useful life + currency OK")

# ================================================================= csv: import, export, template
tpl = ok(mia.get("/api/assets/template.csv")).get_data(as_text=True).lstrip("\ufeff").splitlines()[0].split(",")
assert tpl[:2] == ["tag", "name"] and set(A.FINANCE_COLS) <= set(tpl)
m_export = mia.get("/api/assets/export.csv").get_data(as_text=True)
rows = list(csv.reader(io.StringIO(m_export.lstrip("\ufeff")))); head = rows[0]
assert set(A.FINANCE_COLS) <= set(head) and rows[1][head.index("po_number")] in ("PO-SECRET-1", "")
la_row = [r for r in rows[1:] if r[head.index("name")] == "Laptop A"][0]
assert la_row[head.index("purchase_cost")] == "12000.00" and la_row[head.index("cost_centre")] == "FIN"
sub = [r for r in rows[1:] if r[head.index("name")] == "Microsoft 365"][0]; assert sub[head.index("cost_type")] == "Recurring" and sub[head.index("annual_cost")] == "450000.00" and sub[head.index("purchase_cost")] == ""
ok(mia.patch("/api/assets/%d" % ids["LD"], json={"po_number": "=1+1", "invoice_number": "@cmd"}))
fx = ok(mia.get("/api/finance/export.csv")); assert "attachment" in fx.headers["Content-Disposition"] and fx.mimetype == "text/csv"
frows = list(csv.reader(io.StringIO(fx.get_data(as_text=True).lstrip("\ufeff")))); fh = frows[0]
assert fh == list(A.FINANCE_EXPORT_COLS) and len(frows) == 12
fa = {r[fh.index("name")]: r for r in frows[1:]}
assert fa["Laptop A"][fh.index("book_value_estimate")] == "6000.00" and fa["Laptop A"][fh.index("replace_by")] == "2028-06-03" and fa["Laptop A"][fh.index("currency")] == "ZAR"
assert fa["Server"][fh.index("book_value_estimate")] == "%.2f" % SV_BOOK and fa["Microsoft 365"][fh.index("book_value_estimate")] == "" and fa["Laptop on order"][fh.index("book_value_estimate")] == ""
assert fa["Laptop D"][fh.index("po_number")] == "'=1+1" and fa["Laptop D"][fh.index("invoice_number")] == "'@cmd", "formulas are neutralised"
assert fa["Laptop C (retired)"][fh.index("disposal_value")] == "1500.00" and fa["Laptop C (retired)"][fh.index("disposal_date")] == "2026-10-01"
ok(mia.patch("/api/assets/%d" % ids["LD"], json={"po_number": "", "invoice_number": ""}))


def imp(client, text, qs=""):
    return client.post("/api/assets/import" + qs, data=text.encode(), content_type="text/csv")


good_csv = ("name,category,serial,cost,cost type,annual cost,po,invoice,cost centre\n"
            "Imported laptop,Laptop,IMP-1,\"15 000,50\",One-off,,PO-9,INV-9,FIN\n"
            "Imported subscription,Software licence,IMP-2,,Subscription,\"1,200.50\",PO-10,,IT\n")
r = ok(imp(mia, good_csv, "?dry_run=1")); assert r["ok"] and r["created"] == 2 and not r["saved"]
assert ok(adm.get("/api/assets?q=Imported"))["total"] == 0, "a dry run saves nothing"
r = ok(imp(mia, good_csv)); assert r["ok"] and r["saved"]
il = ok(adm.get("/api/assets?q=Imported%20laptop"))["assets"][0]; assert (il["purchase_cost"], il["cost_type"], il["po_number"], il["cost_centre"]) == (15000.5, "One-off", "PO-9", "FIN")
isub = ok(adm.get("/api/assets?q=Imported%20subscription"))["assets"][0]; assert (isub["cost_type"], isub["annual_cost"], isub["purchase_cost"]) == ("Recurring", 1200.5, None)
before = ok(adm.get("/api/assets?page_size=1"))["total"]
bad_csv = ("name,category,cost type,annual cost,disposal date,cost\n"
           "Weekly thing,Laptop,Weekly,,,\n"
           "Mismatch,Laptop,Recurring,,,500\n"
           "Annual on one-off,Laptop,One-off,900,,\n"
           "Disposal on active,Laptop,,,2026-01-01,\n")
r = ok(imp(mia, bad_csv)); assert not r["ok"] and r["error_count"] == 4 and not r["saved"], r
assert ok(adm.get("/api/assets?page_size=1"))["total"] == before, "a file with problems saves nothing"
ok(imp(mia, "tag,status,disposal date,disposal value\n%s,Retired,2026-11-01,250\n" % ok(adm.get("/api/assets/%d" % ids["ME"]))["asset"]["tag"]))
a = ok(adm.get("/api/assets/%d" % ids["ME"]))["asset"]; assert a["status"] == "Retired" and a["disposal_value"] == 250.0
print("csv import / export / template OK")

# ================================================================= filters for fixing missing data
assert ok(mia.get("/api/assets?missing=cost"))["total"] == 1 and ok(mia.get("/api/assets?missing=cost"))["assets"][0]["name"] == "Monitor no cost"
assert sorted(a["name"] for a in ok(mia.get("/api/assets?missing=purchase_date"))["assets"]) == ["Imported laptop", "Monitor no cost"]      # Monitor E was retired above
assert ok(mia.get("/api/assets?missing=annual_cost"))["total"] == 1 and mia.get("/api/assets?missing=nonsense").status_code == 400
print("missing-data filters OK")

# ================================================================= an old database is upgraded without losing anything
db = os.path.join(os.environ["DATA_DIR"], "assets.db")
old = sqlite3.connect(db)
old.execute("INSERT INTO asset_history(asset_id, actor_id, change, created_at) VALUES (?,?,?,?)", (ids["LA"], 1, "Purchase cost: (none) -> 18500.0", "2026-01-01T00:00:00Z"))
old.execute("INSERT INTO asset_history(asset_id, actor_id, change, created_at) VALUES (?,?,?,?)", (ids["LA"], 1, "Model: x -> y", "2026-01-01T00:00:00Z"))
for col in ("cost_type", "annual_cost", "po_number", "invoice_number", "cost_centre", "disposal_date", "disposal_value"):
    old.execute("ALTER TABLE assets DROP COLUMN " + col)
old.execute("ALTER TABLE categories DROP COLUMN useful_life_years"); old.execute("ALTER TABLE asset_history DROP COLUMN finance"); old.commit(); old.close()
n_assets = sqlite3.connect(db).execute("SELECT COUNT(*) FROM assets").fetchone()[0]
A.init_db(); A.init_db()      # twice: must be safe to repeat
c = sqlite3.connect(db); c.row_factory = sqlite3.Row
assert {"cost_type", "annual_cost", "po_number", "invoice_number", "cost_centre", "disposal_date", "disposal_value"} <= {r["name"] for r in c.execute("PRAGMA table_info(assets)")}
assert c.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == n_assets
assert c.execute("SELECT cost_type FROM assets LIMIT 1").fetchone()[0] == "One-off"
lives = {r["name"]: r["useful_life_years"] for r in c.execute("SELECT name, useful_life_years FROM categories")}
assert lives["Laptop"] == 3 and lives["Server"] == 5 and lives["Software licence"] == 0
flagged = {r["change"]: r["finance"] for r in c.execute("SELECT change, finance FROM asset_history WHERE created_at='2026-01-01T00:00:00Z'")}
assert flagged == {"Purchase cost: (none) -> 18500.0": 1, "Model: x -> y": 0}, flagged
c.close()
print("upgrade of an older database OK")

# ================================================================= replacement boundaries (fresh database)
A.DB_PATH = os.path.join(tempfile.mkdtemp(), "b.db")
adm, mia, vic, anon = (lambda c: (c["adm"], c["mia"], c["vic"], c["anon"]))(setup())
cats = {c["name"]: c["id"] for c in ok(adm.get("/api/meta"))["categories"]}
for eol in ("2026-12-02", "2026-12-03", "2027-12-03", "2027-12-04", "2028-12-02", "2028-12-03"):
    ok(mia.post("/api/assets", json=dict(name="EOL " + eol, category_id=cats["Server"], status="In use", purchase_cost=100, end_of_life=eol)), 201)
b = ok(mia.get("/api/finance/summary"))["forecast"]
days = {a["name"][4:]: (a["days"], a["bucket"]) for a in b["assets"]}
assert days == {"2026-12-02": (-1, "overdue"), "2026-12-03": (0, "next12"), "2027-12-03": (365, "next12"), "2027-12-04": (366, "next24"), "2028-12-02": (730, "next24")}, days
assert b["buckets"]["overdue"]["count"] == 1 and b["buckets"]["next12"]["count"] == 2 and b["buckets"]["next24"]["count"] == 2 and b["listed_of"] == 5, b["buckets"]
# leap-day purchases move to 28 February instead of failing
ok(mia.post("/api/assets", json=dict(name="Leap", category_id=cats["Laptop"], status="In use", purchase_cost=900, purchase_date="2024-02-29")), 201)
leap = [a for a in ok(adm.get("/api/assets?q=Leap"))["assets"]][0]; assert leap["replace_by"] == "2027-02-28", leap["replace_by"]
# an empty register gives zeros, not errors
A.DB_PATH = os.path.join(tempfile.mkdtemp(), "e.db")
adm, mia, vic, anon = (lambda c: (c["adm"], c["mia"], c["vic"], c["anon"]))(setup())
e = ok(adm.get("/api/finance/summary"))
assert e["equipment"] == {"count": 0, "cost": 0.0, "book_value": 0.0, "depreciation": 0.0} and e["recurring"]["total_annual"] == 0.0 and e["forecast"]["assets"] == [] and len(e["spend_by_year"]) == 6
assert ok(adm.get("/api/dashboard"))["finance"]["equipment_cost"] == 0.0
print("boundaries + empty register OK")
print("ALL FINANCE TESTS PASSED")
