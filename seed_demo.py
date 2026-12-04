"""Add (or remove) sample data so the app has something to show.

  venv/bin/python seed_demo.py            add sample assets, people and locations
  venv/bin/python seed_demo.py --remove   remove exactly what this script added

Sample assets have tags starting DEMO-. Sample people use @example.com addresses. The script records the people
and locations it creates, and --remove deletes only those (and only if nothing real still uses them).
Dates are relative to today, so the dashboard shows expired and expiring warranties.
"""
import json
import sys
from datetime import timedelta

import app as A

PEOPLE = (
    ("Jane Smith", "jane.smith@example.com", "Finance"),
    ("Bob Jones", "bob.jones@example.com", "IT"),
    ("Thandi Nkosi", "thandi.nkosi@example.com", "Operations"),
    ("Pieter Botha", "pieter.botha@example.com", "Sales"),
    ("Aisha Patel", "aisha.patel@example.com", "HR"),
    # shared equipment is assigned to a team "person" so it does not show up as "in use but not assigned"
    ("IT Department (shared)", "it.shared@example.com", "IT"),
)
LOCATIONS = ("Head office", "Cape Town branch", "Server room", "Durban warehouse")

# tag, name, category, manufacturer, model, status, person, location, supplier, bought (days ago), cost, warranty (days from today), end of life (days from today), notes
ASSETS = (
    ("DEMO-001", "Dell Latitude 5440", "Laptop", "Dell", "Latitude 5440", "In use", "Jane Smith", "Head office", "Dell Direct", 300, 18500, 420, 1100, "Issued at onboarding"),
    ("DEMO-002", "Dell Latitude 5440", "Laptop", "Dell", "Latitude 5440", "In use", "Bob Jones", "Head office", "Dell Direct", 700, 17900, 25, 600, ""),
    ("DEMO-003", "HP EliteBook 840 G9", "Laptop", "HP", "EliteBook 840 G9", "In use", "Thandi Nkosi", "Cape Town branch", "Pinnacle", 1000, 21900, -40, 200, "Warranty has expired"),
    ("DEMO-004", "HP EliteBook 840 G9", "Laptop", "HP", "EliteBook 840 G9", "In stock", None, "Head office", "Pinnacle", 90, 19800, 640, 1300, "Spare for new starters"),
    ("DEMO-005", "Lenovo ThinkPad T14", "Laptop", "Lenovo", "ThinkPad T14", "In repair", None, "Head office", "Pinnacle", 500, 20400, 200, 900, "Screen replacement, waiting for the part"),
    ("DEMO-006", "Dell OptiPlex 7010", "Desktop", "Dell", "OptiPlex 7010", "In use", "Pieter Botha", "Durban warehouse", "Dell Direct", 800, 12500, 55, 400, ""),
    ("DEMO-007", "Reception PC", "Desktop", "HP", "ProDesk 400", "In use", None, "Head office", "Pinnacle", 1200, 9800, -300, -20, "Shared PC. Nobody is assigned, and it is past end of life"),
    ("DEMO-008", "HPE ProLiant DL380 Gen10 (host 1)", "Server", "HPE", "DL380 Gen10", "In use", "IT Department (shared)", "Server room", "Ingram Micro", 900, 92000, -60, 90, ""),
    ("DEMO-009", "HPE ProLiant DL380 Gen10 (host 2)", "Server", "HPE", "DL380 Gen10", "In use", "IT Department (shared)", "Server room", "Ingram Micro", 400, 92000, 75, 1000, ""),
    ("DEMO-010", "Core switch", "Network equipment", "Cisco", "Catalyst 9300", "In use", "IT Department (shared)", "Server room", "Ingram Micro", 700, 54000, 300, 700, ""),
    ("DEMO-011", "Dell UltraSharp 27in", "Monitor", "Dell", "U2723QE", "In use", "Jane Smith", "Head office", "Dell Direct", 100, 8200, 900, None, ""),
    ("DEMO-012", "Dell UltraSharp 27in", "Monitor", "Dell", "U2723QE", "In stock", None, "Head office", "Dell Direct", 100, 8200, 900, None, ""),
    ("DEMO-013", "iPhone 14", "Mobile phone", "Apple", "iPhone 14", "In use", "Aisha Patel", None, "Vodacom", 250, 15000, 115, None, ""),
    ("DEMO-014", "iPad 10th generation", "Tablet", "Apple", "iPad 10", "In stock", None, "Durban warehouse", "iStore", 60, 9500, 670, None, "Used for stock takes"),
    ("DEMO-015", "HP LaserJet M404", "Printer", "HP", "LaserJet Pro M404", "Retired", None, "Head office", "Pinnacle", 1500, 6000, -700, -100, "Replaced by the new multifunction printer"),
    ("DEMO-016", "Microsoft 365 E3 (100 seats)", "Software licence", "Microsoft", "Microsoft 365 E3", "In use", "IT Department (shared)", None, "Microsoft partner", 200, 450000, 165, None,
     "Renews every year. The warranty/support date is the renewal date."),
    ("DEMO-017", "Dell Latitude 5450", "Laptop", "Dell", "Latitude 5450", "On order", None, None, "Dell Direct", 0, 19900, None, None, "Ordered, delivery expected next week"),
    ("DEMO-018", "Samsung Galaxy S22", "Mobile phone", "Samsung", "Galaxy S22", "Lost or stolen", None, None, "Vodacom", 600, 12000, None, None, "Reported lost on a site visit"),
)


# Finance details for the samples: cost centres and PO numbers, and the Microsoft 365 licence as a yearly subscription
EXTRAS = {
    "DEMO-001": {"cost_centre": "FIN-100", "po_number": "PO-2026-0142", "invoice_number": "INV-88123"},
    "DEMO-002": {"cost_centre": "IT-200", "po_number": "PO-2024-0311"},
    "DEMO-003": {"cost_centre": "OPS-300", "po_number": "PO-2023-0877"},
    "DEMO-004": {"cost_centre": "IT-200", "po_number": "PO-2026-0301"},
    "DEMO-005": {"cost_centre": "IT-200"},
    "DEMO-006": {"cost_centre": "OPS-300"},
    "DEMO-007": {"cost_centre": "ADM-400"},
    "DEMO-008": {"cost_centre": "IT-200", "po_number": "PO-2024-0420", "invoice_number": "INV-5521"},
    "DEMO-009": {"cost_centre": "IT-200", "po_number": "PO-2025-0210"},
    "DEMO-010": {"cost_centre": "IT-200"},
    "DEMO-011": {"cost_centre": "FIN-100"},
    "DEMO-012": {"cost_centre": "IT-200"},
    "DEMO-013": {"cost_centre": "HR-500"},
    "DEMO-014": {"cost_centre": "OPS-300"},
    "DEMO-015": {"cost_centre": "ADM-400"},
    "DEMO-016": {"cost_type": "Recurring", "annual_cost": 450000, "purchase_cost": None, "cost_centre": "IT-200", "po_number": "PO-2026-0010"},
    "DEMO-017": {"cost_centre": "IT-200", "po_number": "PO-2026-0455"},
    "DEMO-018": {"cost_centre": "SAL-600"},
}
DISPOSALS = {      # dates are relative to today
    "DEMO-015": lambda day: {"disposal_date": day(-30), "disposal_value": 500},
    "DEMO-018": lambda day: {"disposal_date": day(-120)},
}


def admin_id(conn):
    r = conn.execute("SELECT id FROM users WHERE role='admin' AND active=1 ORDER BY id LIMIT 1").fetchone()
    if not r:
        raise SystemExit("There is no admin user yet. Start the app once first.")
    return r["id"]


def seed():
    A.init_db()
    with A.DB_LOCK, A.get_db() as conn:
        if conn.execute("SELECT 1 FROM assets WHERE tag LIKE 'DEMO-%'").fetchone():
            print("Sample assets already exist. Run with --remove first if you want to add them again.")
            return
        actor, today = admin_id(conn), A.today(conn)
        made = {"people": [], "locations": []}
        locs = {}
        for name in LOCATIONS:
            created = set()
            locs[name] = A.get_or_create_named(conn, "locations", name, created)
            if created:
                made["locations"].append(locs[name])
        people = {}
        for name, email, dept in PEOPLE:
            row = conn.execute("SELECT id FROM people WHERE lower(email)=lower(?)", (email,)).fetchone()
            if row:
                people[name] = row["id"]
                continue
            cur = conn.execute("INSERT INTO people(name, email, department, created_at) VALUES (?,?,?,?)", (name, email, dept, A.iso(A.now_utc())))
            people[name] = cur.lastrowid
            made["people"].append(cur.lastrowid)
        day = lambda n: None if n is None else (today + timedelta(days=n)).isoformat()
        for tag, name, cat, man, model, status, who, loc, supplier, bought, cost, war, eol, notes in ASSETS:
            data = {
                "name": name, "category_id": A.get_or_create_named(conn, "categories", cat, set()), "manufacturer": man, "model": model,
                "serial": "SN-" + tag, "status": status, "person_id": people.get(who) if who else None,
                "location_id": locs.get(loc) if loc else None, "supplier": supplier, "purchase_date": day(-bought), "purchase_cost": cost,
                "warranty_expiry": day(war), "end_of_life": day(eol), "notes": notes}
            data.update(EXTRAS.get(tag, {}))
            data.update(DISPOSALS.get(tag, lambda d: {})(day))
            A.create_asset_core(conn, data, actor, tag=tag)
        A.set_setting(conn, "demo_created", json.dumps(made))
        A.audit(conn, actor, "sample data added", "%d assets, %d people, %d locations" % (len(ASSETS), len(made["people"]), len(made["locations"])))
    print("Added %d sample assets (tags DEMO-001 to DEMO-%03d), %d new people and %d new locations."
          % (len(ASSETS), len(ASSETS), len(made["people"]), len(made["locations"])))


def remove():
    with A.DB_LOCK, A.get_db() as conn:
        n = conn.execute("DELETE FROM assets WHERE tag LIKE 'DEMO-%'").rowcount
        made = json.loads(A.get_setting(conn, "demo_created", "{}") or "{}")
        kept = []
        for table, col, ids in (("people", "person_id", made.get("people", [])), ("locations", "location_id", made.get("locations", []))):
            for rid in ids:
                if conn.execute("SELECT COUNT(*) FROM assets WHERE %s=?" % col, (rid,)).fetchone()[0]:
                    kept.append("%s #%d (still used by your own assets)" % (table, rid))
                else:
                    conn.execute("DELETE FROM %s WHERE id=?" % table, (rid,))   # table/col come from the fixed tuple above
        conn.execute("DELETE FROM settings WHERE key='demo_created'")
        A.audit(conn, admin_id(conn), "sample data removed", "%d assets" % n)
    print("Removed %d sample assets and the sample people and locations this script created." % n)
    for k in kept:
        print("  kept " + k)


if __name__ == "__main__":
    remove() if "--remove" in sys.argv else seed()
