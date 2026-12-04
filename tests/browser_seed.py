"""Creates throwaway sample data in /tmp/e2e for the browser walkthrough (never touches your real data)."""
import os, sys
os.environ["DATA_DIR"] = "/tmp/e2e"; sys.path.insert(0, os.getcwd())
from datetime import date, timedelta
import app as A
A.init_db()
with A.get_db() as c:   # the admin must change this password at first login, like a real first run
    c.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE username='admin'", (A.generate_password_hash("Temp-first-pass-1", method="pbkdf2:sha256"),))
cl = A.app.test_client(); cl.post("/api/auth/login", json={"username": "admin", "password": "Temp-first-pass-1"})
# the forced-change rule blocks the API until the password is changed; do it here only to seed, then flag it again
cl.post("/api/auth/password", json={"old_password": "Temp-first-pass-1", "new_password": "Seed-only-pass-1"})
J = lambda r: r.get_json()
cats = {c["name"]: c["id"] for c in J(cl.get("/api/meta"))["categories"]}
for n in ("Head office", "Cape Town branch", "Server room"): cl.post("/api/locations", json={"name": n})
locs = {l["name"]: l["id"] for l in J(cl.get("/api/meta"))["locations"]}
for n, e, d in (("Jane Smith", "jane@company.com", "Finance"), ("Bob Jones", "bob@company.com", "IT"), ("Thandi Nkosi", "thandi@company.com", "Operations"), ("Pieter Botha", "pieter@company.com", "Sales")):
    cl.post("/api/people", json={"name": n, "email": e, "department": d})
ppl = {p["name"]: p["id"] for p in J(cl.get("/api/people"))["people"]}
t = date.today(); d = lambda n: (t + timedelta(days=n)).isoformat()
rows = [("Dell Latitude 5440", "Laptop", "Dell", "5440", "L-001", "Head office", d(-300), 18500, d(20), d(900), "Jane Smith"),
        ("Dell Latitude 5440", "Laptop", "Dell", "5440", "L-002", "Head office", d(-300), 18500, d(20), d(900), "Bob Jones"),
        ("HP EliteBook 840", "Laptop", "HP", "840 G9", "L-003", "Cape Town branch", d(-500), 21900, d(-20), d(600), "Thandi Nkosi"),
        ("HP EliteBook 840", "Laptop", "HP", "840 G9", "L-004", "Head office", d(-200), 21900, d(500), d(1000), None),
        ("Rack server 01", "Server", "HPE", "DL380 Gen10", "S-001", "Server room", d(-900), 92000, d(-60), d(100), None),
        ("Rack server 02", "Server", "HPE", "DL380 Gen10", "S-002", "Server room", d(-400), 92000, d(75), d(800), None),
        ("Core switch", "Network equipment", "Cisco", "C9300", "N-001", "Server room", d(-700), 54000, d(200), d(-30), None),
        ("Dell 27in monitor", "Monitor", "Dell", "U2723QE", "M-001", "Head office", d(-100), 8200, d(600), None, "Pieter Botha"),
        ("Dell 27in monitor", "Monitor", "Dell", "U2723QE", "M-002", "Head office", d(-100), 8200, d(600), None, None),
        ("iPhone 14", "Mobile phone", "Apple", "A2882", "P-001", None, d(-250), 15000, d(115), None, "Jane Smith"),
        ("Old printer", "Printer", "HP", "M404", "PR-001", "Head office", d(-1500), 6000, d(-700), d(-100), None)]
for name, cat, man, model, ser, loc, pd, cost, war, eol, who in rows:
    r = J(cl.post("/api/assets", json=dict(name=name, category_id=cats[cat], manufacturer=man, model=model, serial=ser, location_id=locs.get(loc), purchase_date=pd, purchase_cost=cost, warranty_expiry=war, end_of_life=eol, person_id=ppl.get(who) if who else None)))
    assert "id" in r, r
cl.patch("/api/assets/11", json={"status": "Retired", "disposal_date": d(-30), "disposal_value": 500, "cost_centre": "ADM-400"})
for i, cc in ((1, "FIN-100"), (2, "IT-200"), (3, "OPS-300"), (5, "IT-200"), (6, "IT-200"), (7, "IT-200"), (8, "FIN-100")):
    cl.patch("/api/assets/%d" % i, json={"cost_centre": cc, "po_number": "PO-%04d" % (1000 + i), "invoice_number": "INV-%04d" % (2000 + i), "supplier": "Dell Direct" if i < 4 else "Ingram Micro"})
cl.post("/api/assets", json=dict(name="Microsoft 365", category_id=cats["Software licence"], cost_type="Recurring", annual_cost=450000, status="In use", warranty_expiry=d(60), supplier="Microsoft partner", cost_centre="IT-200"))
with A.get_db() as c:      # a manager and a viewer to check what each role can see
    for u, role in (("mgr1", "manager"), ("view1", "viewer")):
        c.execute("INSERT INTO users(username,full_name,email,password_hash,role) VALUES(?,?,?,?,?)", (u, u.title(), "", A.generate_password_hash("Role-pass-2026", method="pbkdf2:sha256"), role))
with A.get_db() as c:
    c.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE username='admin'", (A.generate_password_hash("Temp-first-pass-1", method="pbkdf2:sha256"),))
import sqlite3
n = sqlite3.connect("/tmp/e2e/assets.db").execute("select count(*) from assets").fetchone()[0]
print("seeded %d sample assets; admin must change the password at first login" % n)
