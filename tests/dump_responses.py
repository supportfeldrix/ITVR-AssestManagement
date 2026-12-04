import os, sys, tempfile, json
os.environ["DATA_DIR"] = tempfile.mkdtemp(); sys.path.insert(0, os.getcwd())
import app as A
A.init_db()
with A.get_db() as c: c.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE username='admin'", (A.generate_password_hash("Admin-pass-11", method="pbkdf2:sha256"),))
cl = A.app.test_client(); cl.post("/api/auth/login", json={"username": "admin", "password": "Admin-pass-11"})
J = lambda r: r.get_json()
cats = {c["name"]: c["id"] for c in J(cl.get("/api/meta"))["categories"]}
for n in ("Head office", "Server room"): cl.post("/api/locations", json={"name": n})
locs = {l["name"]: l["id"] for l in J(cl.get("/api/meta"))["locations"]}
for n, e, d in (("Jane Smith", "jane@company.com", "Finance"), ("Bob Jones", "bob@company.com", "IT")): cl.post("/api/people", json={"name": n, "email": e, "department": d})
people = {p["name"]: p["id"] for p in J(cl.get("/api/people"))["people"]}
cl.post("/api/assets", json=dict(name="Dell Latitude 5440", category_id=cats["Laptop"], serial="ABC1", manufacturer="Dell", model="5440", location_id=locs["Head office"], purchase_date="2026-03-01", purchase_cost="18500", warranty_expiry="2027-01-15", end_of_life="2030-03-01", notes="Issued at onboarding"))
cl.post("/api/assets", json=dict(name="Rack server", category_id=cats["Server"], serial="S1", warranty_expiry="2026-11-01", location_id=locs["Server room"]))
cl.post("/api/assets", json=dict(name="Shared PC", category_id=cats["Desktop"], status="In use"))
cl.post("/api/assets/1/checkout", json={"person_id": people["Jane Smith"], "note": "onboarding"})
cl.post("/api/assets/1/checkin", json={"status": "In stock"})
cl.post("/api/assets/2/checkout", json={"person_id": people["Bob Jones"]})
cl.patch("/api/assets/1", json={"cost_centre": "FIN-100", "po_number": "PO-1001", "invoice_number": "INV-2001", "supplier": "Dell Direct"})
cl.patch("/api/assets/2", json={"purchase_cost": 92000, "purchase_date": "2024-06-15", "cost_centre": "IT-200", "supplier": "Ingram Micro"})
with A.get_db() as c:
    c.execute("INSERT INTO users(username,full_name,email,password_hash,role) VALUES('vic','Vic','',?,'viewer')", (A.generate_password_hash("Start-pass-33", method="pbkdf2:sha256"),))
vic = A.app.test_client(); vic.post("/api/auth/login", json={"username": "vic", "password": "Start-pass-33"})
rec = {
 "/meta": J(cl.get("/api/meta")), "/dashboard": J(cl.get("/api/dashboard")), "/assets?": J(cl.get("/api/assets")),
 "/assets/1": J(cl.get("/api/assets/1")), "/assets/2": J(cl.get("/api/assets/2")), "/assets/3": J(cl.get("/api/assets/3")),
 "/people": J(cl.get("/api/people?include_inactive=0")), "/users": J(cl.get("/api/users")), "/settings": J(cl.get("/api/settings")),
 "/audit": J(cl.get("/api/audit")), "/backup": J(cl.get("/api/backup")), "/branding": J(cl.get("/api/branding")),
}
for key, path in (("/assets?", "/api/assets"), ("/assets/1", "/api/assets/1"), ("/assets/2", "/api/assets/2"), ("/assets/3", "/api/assets/3"), ("/dashboard", "/api/dashboard")):
    rec[key + ":viewer"] = J(vic.get(path))      # what a viewer is sent: no money anywhere
cl.post("/api/backup/run")
rec["/backup"] = J(cl.get("/api/backup"))
# more assets for the finance page only (added after the lists above were recorded, so those stay small)
from datetime import date, timedelta
day = lambda n: (date.today() + timedelta(days=n)).isoformat()
cl.post("/api/assets", json=dict(name="Microsoft 365", category_id=cats["Software licence"], cost_type="Recurring", annual_cost=450000, status="In use", warranty_expiry=day(60), supplier="Microsoft partner", cost_centre="IT-200"))
cl.post("/api/assets", json=dict(name="Old printer", category_id=cats["Printer"], status="Retired", purchase_cost=6000, purchase_date=day(-1500), disposal_date=day(-30), disposal_value=500))
cl.post("/api/assets", json=dict(name="New laptop", category_id=cats["Laptop"], status="On order", purchase_cost=21900))
cl.post("/api/assets", json=dict(name="Spare monitor", category_id=cats["Monitor"], status="In stock"))
cl.post("/api/assets", json=dict(name="Aging laptop", category_id=cats["Laptop"], status="In use", purchase_cost=10000, purchase_date=day(-1200), cost_centre="FIN-100"))
rec["/finance/summary"] = J(cl.get("/api/finance/summary"))
json.dump(rec, open("/tmp/asset-ui-recorded.json", "w"))
print("recorded", len(rec), "responses; total assets", rec["/dashboard"]["total"])
