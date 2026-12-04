import os, sys, tempfile, sqlite3, io, csv
os.environ["DATA_DIR"] = tempfile.mkdtemp(); sys.path.insert(0, os.getcwd())
from datetime import datetime, timedelta, timezone
import app as A
A.init_db()
clock = {"now": datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)}; A.now_utc = lambda: clock["now"]
def mkuser(u, role, pw="Start-pass-33"):
    with A.get_db() as c: c.execute("INSERT INTO users(username,full_name,email,password_hash,role) VALUES(?,?,?,?,?)", (u, u.title(), u + "@x.com", A.generate_password_hash(pw, method="pbkdf2:sha256"), role))
with A.get_db() as c:
    assert c.execute("SELECT must_change_password FROM users WHERE username='admin'").fetchone()[0] == 1
    c.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE username='admin'", (A.generate_password_hash("Admin-pass-11", method="pbkdf2:sha256"),))
mkuser("mia", "manager"); mkuser("vic", "viewer")
adm, mia, vic, anon = (A.app.test_client() for _ in range(4))
def ok(r, code=200): assert r.status_code == code, (r.status_code, r.get_data(as_text=True)[:300]); return r.get_json() if r.is_json else r
def login(cl, u, p): d = ok(cl.post("/api/auth/login", json={"username": u, "password": p})); return d
login(adm, "admin", "Admin-pass-11")
for cl, u in ((mia, "mia"), (vic, "vic")):
    assert login(cl, u, "Start-pass-33")["user"]["must_change_password"] == 0
assert anon.get("/api/assets").status_code == 401 and anon.get("/api/dashboard").status_code == 401
print("auth OK")

# ---------- reference data + permissions
meta = ok(adm.get("/api/meta")); cats = {c["name"]: c["id"] for c in meta["categories"]}; assert "Laptop" in cats and meta["timezone"] == "Africa/Johannesburg"
ok(mia.post("/api/locations", json={"name": "Head office"}), 201); ok(mia.post("/api/locations", json={"name": "Server room"}), 201)
assert mia.post("/api/locations", json={"name": "head OFFICE"}).status_code == 409 and vic.post("/api/locations", json={"name": "X"}).status_code == 403
locs = {l["name"]: l["id"] for l in ok(adm.get("/api/meta"))["locations"]}
ok(mia.post("/api/people", json={"name": "Jane Smith", "email": "Jane@Company.com", "department": "Finance"}), 201)
ok(mia.post("/api/people", json={"name": "Bob Jones", "email": "bob@company.com"}), 201)
assert mia.post("/api/people", json={"name": "Dup", "email": "JANE@company.com"}).status_code == 409
assert mia.post("/api/people", json={"name": "Bad", "email": "nope"}).status_code == 400 and vic.post("/api/people", json={"name": "x"}).status_code == 403
people = {p["name"]: p["id"] for p in ok(adm.get("/api/people"))["people"]}; assert ok(adm.get("/api/people"))["people"][0]["email"] == "bob@company.com"
print("reference data OK")

# ---------- creating assets
A1 = dict(name="Dell Latitude 5440", category_id=cats["Laptop"], manufacturer="Dell", model="5440", serial="ABC1234", location_id=locs["Head office"],
          purchase_date="2026-03-01", purchase_cost="18,500.00", warranty_expiry="2027-01-15", end_of_life="2030-03-01", supplier="Dell Direct", notes="new")
r = ok(mia.post("/api/assets", json=A1), 201); assert r["tag"] == "AST-00001"; a1 = r["id"]
d = ok(adm.get("/api/assets/%d" % a1))["asset"]
assert d["status"] == "In stock" and d["person_id"] is None and d["purchase_cost"] == 18500.0 and d["category"] == "Laptop" and d["warranty_days_left"] == 43 and d["warranty_state"] == "soon", d
assert vic.post("/api/assets", json=A1).status_code == 403
assert mia.post("/api/assets", json=dict(A1, name="Other")).status_code == 409, "duplicate serial"
assert "AST-00001" in ok(mia.post("/api/assets", json=dict(A1, name="Other")) if False else mia.post("/api/assets", json=dict(A1, name="Other")), 409)["error"]
for bad in (dict(A1, name=""), dict(A1, serial="s2", category_id=9999), dict(A1, serial="s2", warranty_expiry="31/31/2026"), dict(A1, serial="s2", purchase_cost="abc"),
            dict(A1, serial="s2", status="Broken"), dict(A1, serial="s2", person_id=9999), dict(A1, serial="s2", tag="bad tag!"), dict(A1, serial="s2", name="x" * 200),
            dict(A1, serial="s2", purchase_cost="-5"), dict(A1, serial="s2", purchase_date="1850-01-01")):
    assert mia.post("/api/assets", json=bad).status_code == 400, bad
r = ok(mia.post("/api/assets", json=dict(name="Rack server", category_id=cats["Server"], serial="SRV-1", tag="SRV-001", location_id=locs["Server room"], warranty_expiry="2026-11-01")), 201); assert r["tag"] == "SRV-001"; a2 = r["id"]
assert mia.post("/api/assets", json=dict(name="x", category_id=cats["Server"], tag="srv-001")).status_code == 409, "tags are case-insensitive"
r = ok(mia.post("/api/assets", json=dict(name="Spare", category_id=cats["Laptop"])), 201); assert r["tag"] == "AST-00002"; a3 = r["id"]
assert ok(mia.post("/api/assets", json=dict(name="Blank serials ok", category_id=cats["Laptop"])), 201)["tag"] == "AST-00003"
print("create + validation OK")

# ---------- check out / transfer / check in
assert mia.post("/api/assets/%d/checkout" % a1, json={}).status_code == 400
ok(mia.post("/api/assets/%d/checkout" % a1, json={"person_id": people["Jane Smith"], "note": "onboarding"}))
d = ok(adm.get("/api/assets/%d" % a1)); assert d["asset"]["status"] == "In use" and d["asset"]["person_name"] == "Jane Smith" and d["history"][0]["change"] == "Checked out to Jane Smith - onboarding"
assert mia.post("/api/assets/%d/checkout" % a1, json={"person_id": people["Jane Smith"]}).status_code == 400
ok(mia.post("/api/assets/%d/checkout" % a1, json={"person_id": people["Bob Jones"]})); assert ok(adm.get("/api/assets/%d" % a1))["history"][0]["change"] == "Transferred from Jane Smith to Bob Jones"
assert mia.patch("/api/people/%d" % people["Bob Jones"], json={"active": False}).status_code == 409, "cannot deactivate someone holding assets"
assert adm.delete("/api/people/%d" % people["Bob Jones"]).status_code == 409
ok(mia.post("/api/assets/%d/checkin" % a1, json={"status": "In repair", "location_id": locs["Server room"], "note": "screen"}))
d = ok(adm.get("/api/assets/%d" % a1)); assert d["asset"]["person_id"] is None and d["asset"]["status"] == "In repair" and d["asset"]["location"] == "Server room" and "Checked in from Bob Jones (now: In repair) - screen" == d["history"][0]["change"]
assert mia.post("/api/assets/%d/checkin" % a1, json={}).status_code == 400, "not checked out"
assert mia.post("/api/assets/%d/checkout" % a1, json={"person_id": people["Jane Smith"]}).status_code == 400, "In repair assets cannot be checked out"
ok(mia.patch("/api/assets/%d" % a1, json={"status": "In stock"}))
ok(mia.patch("/api/assets/%d" % a3, json={"person_id": people["Jane Smith"]})); assert ok(adm.get("/api/assets/%d" % a3))["asset"]["status"] == "In use", "assigning via edit moves status"
ok(mia.patch("/api/assets/%d" % a3, json={"person_id": None})); assert ok(adm.get("/api/assets/%d" % a3))["asset"]["status"] == "In stock"
assert mia.patch("/api/assets/%d" % a3, json={"status": "Retired", "person_id": people["Jane Smith"]}).status_code == 400
assert mia.patch("/api/assets/%d" % a1, json={"serial": "SRV-1"}).status_code == 409
assert ok(mia.patch("/api/assets/%d" % a1, json={"model": "5440"}))["changed"] is False
ok(mia.patch("/api/assets/%d" % a1, json={"model": "5450", "notes": "changed"})); h = [x["change"] for x in ok(adm.get("/api/assets/%d" % a1))["history"]]; assert "Model: 5440 -> 5450" in h and "Notes: (changed) -> (changed)" in h
ok(mia.post("/api/people", json={"name": "Left Company"}), 201); lp = [p for p in ok(adm.get("/api/people"))["people"] if p["name"] == "Left Company"][0]["id"]
ok(mia.patch("/api/people/%d" % lp, json={"active": False})); assert mia.post("/api/assets/%d/checkout" % a3, json={"person_id": lp}).status_code == 400
assert lp not in [p["id"] for p in ok(adm.get("/api/meta"))["people"]] and lp in [p["id"] for p in ok(adm.get("/api/people?include_inactive=1"))["people"]]
print("check-out / check-in rules OK")

# ---------- list, search, filter, paging, sort
for i in range(12): ok(mia.post("/api/assets", json=dict(name="Monitor %02d" % i, category_id=cats["Monitor"], serial="MON%02d" % i, status="In stock")), 201)
r = ok(adm.get("/api/assets?page_size=5&page=2&sort=tag")); assert r["total"] == 16 and len(r["assets"]) == 5 and r["page"] == 2
assert [a["name"] for a in ok(adm.get("/api/assets?category=%d&sort=name&dir=desc&page_size=3" % cats["Monitor"]))["assets"]] == ["Monitor 11", "Monitor 10", "Monitor 09"]
assert ok(adm.get("/api/assets?q=SRV-1"))["total"] == 1 and ok(adm.get("/api/assets?q=dell"))["total"] == 1 and ok(adm.get("/api/assets?q=bob%40company"))["total"] == 0
ok(mia.post("/api/assets/%d/checkout" % a2, json={"person_id": people["Jane Smith"]}))
assert ok(adm.get("/api/assets?q=jane"))["total"] == 1 and ok(adm.get("/api/assets?person=%d" % people["Jane Smith"]))["total"] == 1
assert ok(adm.get("/api/assets?q=%25"))["total"] == 0 and ok(adm.get("/api/assets?q=_"))["total"] == 0, "wildcards are literal"
assert ok(adm.get("/api/assets?q=%27%20OR%201%3D1%20--"))["total"] == 0 and adm.get("/api/assets?page=abc").status_code == 400
assert ok(adm.get("/api/assets?status=In use"))["total"] == 1 and ok(adm.get("/api/assets?sort=evil;DROP&dir=x"))["total"] == 16
print("list / search OK")

# ---------- dashboard (today = 2026-12-03)
d = ok(adm.get("/api/dashboard")); assert d["today"] == "2026-12-03" and d["total"] == 16
assert d["by_status"]["In use"] == 1 and d["by_status"]["In stock"] == 15 and d["by_status"]["In repair"] == 0
assert d["warranty"] == {"expired": 1, "d30": 0, "d60": 1, "d90": 1}, d["warranty"]            # SRV-001 expired 2026-11-01; laptop 2027-01-15 is 43 days away
assert [e["tag"] for e in d["expiring"]] == ["SRV-001", "AST-00001"] and d["expiring"][0]["days_left"] == -32 and d["expiring"][1]["days_left"] == 43
assert d["attention"]["in_use_unassigned"] == 0 and d["attention"]["eol_passed"] == 0 and d["attention"]["no_warranty_date"] == 14
assert d["finance"]["equipment_cost"] == 18500.0 and "total_value" not in d and ok(vic.get("/api/dashboard"))["finance"] is None and d["by_category"][0] == {"name": "Monitor", "count": 12} and len(d["recent"]) == 10
ok(mia.post("/api/assets", json=dict(name="Shared PC", category_id=cats["Desktop"], status="In use")), 201)
assert ok(adm.get("/api/dashboard"))["attention"]["in_use_unassigned"] == 1 and ok(adm.get("/api/assets?unassigned_in_use=1"))["total"] == 1
ok(mia.patch("/api/assets/%d" % a2, json={"status": "Retired", "person_id": None})); assert ok(adm.get("/api/dashboard"))["warranty"]["expired"] == 0, "retired assets are not warned about"
assert ok(adm.get("/api/assets?warranty=expired"))["total"] == 0 and ok(adm.get("/api/assets?warranty=60"))["total"] == 1 and ok(adm.get("/api/assets?warranty=30"))["total"] == 0
print("dashboard OK")

# ---------- export, import
x = adm.get("/api/assets/export.csv?category=%d" % cats["Laptop"]); assert x.status_code == 200 and x.mimetype == "text/csv" and "attachment" in x.headers["Content-Disposition"]
rows = list(csv.reader(io.StringIO(x.get_data(as_text=True).lstrip("\ufeff")))); assert rows[0][:3] == ["tag", "name", "category"] and len(rows) == 4
ok(mia.patch("/api/assets/%d" % a3, json={"name": "=HYPERLINK(\"http://evil\",\"x\")", "notes": "+cmd|' /C calc'!A0"}))
rows = list(csv.reader(io.StringIO(adm.get("/api/assets/export.csv?q=HYPERLINK").get_data(as_text=True).lstrip("\ufeff")))); assert rows[1][1].startswith("'=") and rows[1][rows[0].index("notes")].startswith("'+"), rows[1]
assert anon.get("/api/assets/export.csv").status_code == 401
t = ok(adm.get("/api/assets/template.csv")); assert "serial" in t.get_data(as_text=True).splitlines()[0]
def imp(client, text, qs="", raw=None): return client.post("/api/assets/import" + qs, data=raw if raw is not None else text.encode("utf-8"), content_type="text/csv")
good = "Asset Tag;Name;Type;Make;Serial Number;Status;Assigned To Email;Location;Cost;Warranty;Notes\n" \
       ";HP ProBook;Laptop;HP;HP-001;In use;bob@company.com;Branch A;\"12 500,50\";2027-05-01;imported\n" \
       ";HP ProBook 2;Laptop;HP;HP-002;;;Head office;R9.999,00;01/06/2027;\n" \
       "AST-00004;Monitor 00 renamed;;;;;;;;;\n"
r = ok(imp(mia, good, "?dry_run=1")); assert r["ok"] and r["created"] == 2 and r["updated"] == 1 and r["new_locations"] == ["Branch A"] and r["saved"] is False and r["dry_run"]
assert ok(adm.get("/api/assets?q=HP-00"))["total"] == 0 and "Branch A" not in [l["name"] for l in ok(adm.get("/api/meta"))["locations"]], "dry run saves nothing"
assert imp(vic, good).status_code == 403
r = ok(imp(mia, good)); assert r["ok"] and r["saved"] and r["created"] == 2 and r["updated"] == 1, r
hp = [a for a in ok(adm.get("/api/assets?q=HP-001"))["assets"]][0]; assert hp["purchase_cost"] == 12500.5 and hp["person_name"] == "Bob Jones" and hp["status"] == "In use" and hp["location"] == "Branch A"
hp2 = ok(adm.get("/api/assets?q=HP-002"))["assets"][0]; assert hp2["purchase_cost"] == 9999.0 and hp2["warranty_expiry"] == "2027-06-01" and hp2["status"] == "In stock"
assert ok(adm.get("/api/assets/%d" % hp["id"]))["history"][-1]["change"] == "Asset created (CSV import)"
renamed = ok(adm.get("/api/assets?q=renamed"))["assets"][0]; assert renamed["tag"] == "AST-00004" and renamed["category"] == "Monitor" and renamed["serial"] == "MON00", "blank cells leave existing values alone"
before = ok(adm.get("/api/assets?page_size=1"))["total"]
bad = "name,category,serial,assigned_email,warranty_expiry,status\nOK one,Laptop,ZZ1,,,\nNo cat,,ZZ2,,,\nBad person,Laptop,ZZ3,ghost@x.com,,\nBad date,Laptop,ZZ4,,2026-02-30,\nDup in db,Laptop,ABC1234,,,\nBad status,Laptop,ZZ6,,,Broken\nDup in file,Laptop,ZZ1,,,\n"
r = ok(imp(mia, bad)); assert not r["ok"] and not r["saved"] and r["error_count"] == 6 and r["errors"][0]["row"] == 3, r
assert ok(adm.get("/api/assets?page_size=1"))["total"] == before and ok(adm.get("/api/assets?q=ZZ"))["total"] == 0, "a file with any error saves nothing"
assert imp(mia, "", raw=b"").status_code == 400 and imp(mia, "name\n").status_code == 400 and imp(mia, "foo,bar\n1,2\n").status_code == 400
assert imp(mia, "", raw=b"name,category\n" + b"x,Laptop\n" * 5001).status_code == 400 and imp(mia, "", raw=b"a" * (6 * 1024 * 1024 + 10)).status_code == 413
cp = "name,category,serial\nCaf\xe9 caf\xe9 laptop,Laptop,CP1\n".encode("cp1252"); assert ok(imp(mia, "", "", raw=cp))["created"] == 1 and ok(adm.get("/api/assets?q=CP1"))["assets"][0]["name"] == "Caf\xe9 caf\xe9 laptop"
# people import
pi = "Full Name,Email,Dept\nAnn Lee,ann@company.com,IT\nJane Smith,jane@company.com,Finance & Legal\nNo Email Person,,Ops\n"
r = ok(mia.post("/api/people/import", data=pi.encode(), content_type="text/csv")); assert r["created"] == 2 and r["updated"] == 1, r
assert [p["department"] for p in ok(adm.get("/api/people?q=jane"))["people"]] == ["Finance & Legal"]
assert not ok(mia.post("/api/people/import", data=b"name,email\nX,bad-email\n", content_type="text/csv"))["ok"]
print("export / import OK")

# ---------- admin settings, delete, audit
assert vic.get("/api/settings").status_code == 403 and mia.get("/api/settings").status_code == 403
for bad in ({"tag_prefix": "toolongprefix", "timezone": "UTC"}, {"tag_prefix": "A B", "timezone": "UTC"}, {"tag_prefix": "AST", "timezone": "Mars/Base"}, {"tag_prefix": "AST", "timezone": "../x"}):
    assert adm.put("/api/settings", json=bad).status_code == 400, bad
ok(adm.put("/api/settings", json={"tag_prefix": "itvr", "timezone": "UTC"})); assert ok(adm.get("/api/settings"))["tag_prefix"] == "ITVR"
assert ok(mia.post("/api/assets", json=dict(name="After prefix", category_id=cats["Laptop"])), 201)["tag"].startswith("ITVR-")
clock["now"] = datetime(2026, 12, 3, 23, 30, tzinfo=timezone.utc); assert ok(adm.get("/api/dashboard"))["today"] == "2026-12-03"
ok(adm.put("/api/settings", json={"tag_prefix": "AST", "timezone": "Africa/Johannesburg"})); assert ok(adm.get("/api/dashboard"))["today"] == "2026-12-04", "dates follow the app time zone"
assert mia.delete("/api/assets/%d" % a3).status_code == 403; ok(adm.delete("/api/assets/%d" % a3)); assert adm.get("/api/assets/%d" % a3).status_code == 404 and adm.delete("/api/assets/%d" % a3).status_code == 404
assert any(x["action"] == "asset deleted" for x in ok(adm.get("/api/audit"))["audit"]) and any(x["action"] == "assets imported" for x in ok(adm.get("/api/audit"))["audit"])
assert adm.delete("/api/categories/%d" % cats["Monitor"]).status_code == 409 and adm.delete("/api/locations/%d" % locs["Head office"]).status_code == 409
ok(adm.post("/api/categories", json={"name": "Drone"}), 201); did = [c["id"] for c in ok(adm.get("/api/meta"))["categories"] if c["name"] == "Drone"][0]
ok(mia.patch("/api/categories/%d" % did, json={"name": "Drones"})); assert mia.delete("/api/categories/%d" % did).status_code == 403; ok(adm.delete("/api/categories/%d" % did))
ok(adm.delete("/api/people/%d" % lp))
print("settings + delete + audit OK")

# ---------- copied-over hardening still works here
for i in range(5): anon.post("/api/auth/login", json={"username": "vic", "password": "nope"})
assert anon.post("/api/auth/login", json={"username": "vic", "password": "Start-pass-33"}).status_code == 429
assert adm.post("/api/users/%d/unlock" % [u["id"] for u in ok(adm.get("/api/users"))["users"] if u["username"] == "vic"][0]).status_code == 200
assert ok(adm.post("/api/users", json={"username": "newb", "full_name": "N", "password": "Start-pass-77", "role": "manager"}), 201)
assert adm.post("/api/users", json={"username": "newc", "full_name": "N", "password": "weak", "role": "viewer"}).status_code == 400 and adm.post("/api/users", json={"username": "newd", "full_name": "N", "password": "Start-pass-77", "role": "requester"}).status_code == 400
assert adm.post("/api/assets/%d/checkout" % a1, json={"person_id": 1}, headers={"Origin": "http://evil.example"}).status_code == 403
h = adm.get("/api/assets").headers; assert "default-src 'self'" in h["Content-Security-Policy"] and h["X-Frame-Options"] == "DENY"
print("hardening OK")

# ---------- backup + restore round trip
A.BACKUP_DIR = os.path.join(os.environ["DATA_DIR"], "bk"); b = ok(adm.post("/api/backup/run"))["file"]; assert b.startswith("assets-")
ok(mia.post("/api/assets", json=dict(name="After backup", category_id=cats["Laptop"], serial="AFTER"), ), 201)
st = ok(adm.get("/api/backup")); assert st["files"][0]["file"] == b
r = ok(adm.post("/api/backup/restore", json={"file": b, "confirm": "RESTORE"})); assert r["safety"].startswith("pre-restore-") and r["warnings"] == []
assert adm.get("/api/assets").status_code == 401; login(adm, "admin", "Admin-pass-11")
assert ok(adm.get("/api/assets?q=After%20backup"))["total"] == 0 and ok(adm.get("/api/assets?q=HP-001"))["total"] == 1
for evil in ("../assets.db", "tickets-20200101-000000.db", "/etc/passwd"): assert adm.post("/api/backup/restore", json={"file": evil, "confirm": "RESTORE"}).status_code == 400
open(os.path.join(A.BACKUP_DIR, "assets-20200101-000000.db"), "wb").write(b"junk"); assert adm.post("/api/backup/restore", json={"file": "assets-20200101-000000.db", "confirm": "RESTORE"}).status_code == 400
tk = sqlite3.connect(os.path.join(A.BACKUP_DIR, "assets-20200101-000001.db")); tk.execute("CREATE TABLE users(id)"); tk.execute("CREATE TABLE tickets(id)"); tk.commit(); tk.close()
assert "not from the asset register" in adm.post("/api/backup/restore", json={"file": "assets-20200101-000001.db", "confirm": "RESTORE"}).get_json()["error"], "a ticket-app database must be refused"
print("backup / restore OK")
print("ALL BACKEND TESTS PASSED")
