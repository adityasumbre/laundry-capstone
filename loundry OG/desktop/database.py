"""SQLite persistence layer for Laundry Pro desktop app."""
import os
import sqlite3
import threading
from datetime import date, datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "laundry.db")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_date(iso):
    if not iso:
        return ""
    try:
        d = datetime.strptime(iso, "%Y-%m-%d").date()
    except ValueError:
        return iso
    return f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}"


def today_iso():
    return date.today().isoformat()


def month_iso():
    return date.today().strftime("%Y-%m")


def is_iso_date(value):
    """True for a real ``YYYY-MM-DD`` calendar date.

    Bills/expenses are grouped by the first 7 characters of this string, so a
    locally formatted date (18/10/2026) would be invisible to every report.
    """
    try:
        datetime.strptime(str(value or ""), "%Y-%m-%d")
    except (TypeError, ValueError):
        return False
    return True


def is_month(value):
    """True for a ``YYYY-MM`` string."""
    try:
        datetime.strptime(str(value or ""), "%Y-%m")
    except (TypeError, ValueError):
        return False
    return True


class Database:
    def __init__(self, path=DB_PATH):
        # Background workers (PDF generation, WhatsApp sending) touch the same
        # connection, so it must be usable off the Tk main thread. Every access
        # is serialised through _lock to keep statements atomic.
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.RLock()
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_schema()
        self._migrate()
        if self.conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0] == 0:
            self._seed()
        self._seed_routes()
        self._seed_services()
        self._seed_cloth_types()

    # ---------------------------------------------------------------- schema
    def _create_schema(self):
        c = self.conn
        c.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, mobile TEXT NOT NULL, address TEXT DEFAULT '',
            notes TEXT DEFAULT '', status TEXT DEFAULT 'Active');
        CREATE TABLE IF NOT EXISTS hotels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, contact TEXT DEFAULT '', mobile TEXT NOT NULL,
            address TEXT DEFAULT '', route TEXT DEFAULT 'Route 1',
            pickup_days TEXT DEFAULT '', delivery_days TEXT DEFAULT '',
            notes TEXT DEFAULT '', status TEXT DEFAULT 'Active');
        CREATE TABLE IF NOT EXISTS bills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_no TEXT UNIQUE NOT NULL, name TEXT NOT NULL, mobile TEXT DEFAULT '',
            type TEXT NOT NULL, date TEXT NOT NULL, billing_month TEXT DEFAULT '',
            discount REAL DEFAULT 0, paid REAL DEFAULT 0, payment_method TEXT DEFAULT 'Cash');
        CREATE TABLE IF NOT EXISTS bill_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id INTEGER NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
            cloth_type TEXT, service TEXT, quantity INTEGER, rate REAL);
        CREATE TABLE IF NOT EXISTS clothes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            bill_id INTEGER REFERENCES bills(id) ON DELETE SET NULL,
            bill_no TEXT DEFAULT '', customer TEXT DEFAULT '', cloth_type TEXT DEFAULT '',
            total_qty INTEGER DEFAULT 1, status TEXT DEFAULT 'Received');
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id INTEGER REFERENCES bills(id) ON DELETE SET NULL,
            bill_no TEXT DEFAULT '', name TEXT DEFAULT '', amount REAL NOT NULL,
            method TEXT DEFAULT 'Cash', date TEXT NOT NULL, note TEXT DEFAULT '',
            recorded_by TEXT DEFAULT 'Owner');
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL, category TEXT, description TEXT DEFAULT '',
            amount REAL NOT NULL, added_by TEXT DEFAULT 'Owner');
        CREATE TABLE IF NOT EXISTS workers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, role TEXT DEFAULT '', salary_type TEXT DEFAULT 'Monthly',
            salary_rate REAL DEFAULT 0, joining_date TEXT DEFAULT '',
            status TEXT DEFAULT 'Active', mobile TEXT DEFAULT '', address TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS attendance (
            worker_id INTEGER NOT NULL REFERENCES workers(id) ON DELETE CASCADE,
            date TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '',
            PRIMARY KEY (worker_id, date));
        CREATE TABLE IF NOT EXISTS salary_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_id INTEGER NOT NULL REFERENCES workers(id) ON DELETE CASCADE,
            month TEXT NOT NULL, amount REAL NOT NULL, date TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL, description TEXT DEFAULT '',
            status TEXT DEFAULT 'Active');
        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL, rate REAL DEFAULT 0,
            status TEXT DEFAULT 'Active');
        CREATE TABLE IF NOT EXISTS cloth_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL, status TEXT DEFAULT 'Active');
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
        """)
        c.commit()

    def _migrate(self):
        """Add columns introduced after the first release (safe, idempotent).

        Every existing row is left exactly as it was; the new columns only
        record when a bill was delivered on WhatsApp, which is what stops an
        invoice from being sent twice by accident.
        """
        cols = {r["name"] for r in self.q("PRAGMA table_info(bills)")}
        for name in ("whatsapp_sent_at", "whatsapp_sent_to"):
            if name not in cols:
                self.execute(
                    f"ALTER TABLE bills ADD COLUMN {name} TEXT DEFAULT ''")

    # ------------------------------------------------------------------ seed
    def _seed(self):
        c = self.conn
        today = date.today()
        d = lambda n: (today - timedelta(days=n)).isoformat()

        customers = [
            ("Rahul Patil", "9812345678", "123 MG Road, Pune", "Regular customer", "Active"),
            ("Priya Sharma", "9823456789", "45 Baner Rd, Pune", "", "Active"),
            ("Amit Kumar", "9834567890", "78 FC Road, Pune", "Calls before pickup", "Active"),
            ("Sunita Verma", "9845678901", "12 Kothrud, Pune", "", "Active"),
            ("Rajesh Joshi", "9856789012", "56 Wanowrie, Pune", "Prefers evening delivery", "Active"),
            ("Meena Desai", "9867890123", "34 Hadapsar, Pune", "", "Inactive"),
        ]
        c.executemany("INSERT INTO customers (name,mobile,address,notes,status) VALUES (?,?,?,?,?)", customers)

        hotels = [
            ("Hotel Grand Palace", "Ramesh Nair", "9811122233", "Station Rd, Pune", "Route 1", "Mon, Wed, Fri", "Tue, Thu, Sat"),
            ("Blue Lagoon Inn", "Sonal Mehta", "9822233344", "Airport Rd, Pune", "Route 1", "Tue, Thu, Sat", "Wed, Fri, Sun"),
            ("Sunrise Hotel", "Vijay Kulkarni", "9833344455", "Kalyani Nagar, Pune", "Route 2", "Mon, Wed", "Tue, Thu"),
            ("City View Resort", "Anita Shah", "9844455566", "Koregaon Park, Pune", "Route 2", "Mon, Fri", "Wed, Sat"),
        ]
        c.executemany("INSERT INTO hotels (name,contact,mobile,address,route,pickup_days,delivery_days) VALUES (?,?,?,?,?,?,?)", hotels)

        y = today.year
        bills = [
            ("285", "Rahul Patil", "9812345678", "Regular", d(0), 0, 200, "Cash",
             [("Shirt", "Wash & Press", 10, 20), ("Pant", "Wash & Press", 5, 30), ("Towel", "Only Wash", 2, 15)]),
            ("286", "Hotel Grand Palace", "9811122233", "Hotel", d(0), 0, 1350, "Bank Transfer",
             [("Bed Sheet", "Wash & Press", 20, 25), ("Pillow Cover", "Wash & Press", 15, 15), ("Towel", "Only Wash", 10, 62.5)]),
            ("287", "Priya Sharma", "9823456789", "Regular", d(1), 0, 280, "UPI",
             [("Saree", "Dry Clean & Press", 4, 40), ("Blouse", "Wash & Press", 8, 15)]),
            ("288", "Blue Lagoon Inn", "9822233344", "Hotel", d(2), 0, 0, "Cash",
             [("Bed Sheet", "Wash & Press", 30, 25), ("Towel", "Only Wash", 30, 35)]),
            ("289", "Amit Kumar", "9834567890", "Regular", d(2), 0, 0, "Cash",
             [("Shirt", "Wash & Press", 5, 20), ("Trouser", "Dry Clean & Press", 3, 33.33)]),
            ("290", "Rajesh Joshi", "9856789012", "Regular", d(3), 0, 300, "Cash",
             [("Kurta", "Dry Clean & Press", 8, 25), ("Shirt", "Wash & Press", 6, 25), ("Pant", "Wash & Press", 6, 33.33)]),
        ]
        for bill_no, name, mobile, btype, bdate, disc, paid, method, items in bills:
            cur = c.execute(
                "INSERT INTO bills (bill_no,name,mobile,type,date,discount,paid,payment_method) VALUES (?,?,?,?,?,?,?,?)",
                (bill_no, name, mobile, btype, bdate, disc, paid, method))
            bid = cur.lastrowid
            c.executemany("INSERT INTO bill_items (bill_id,cloth_type,service,quantity,rate) VALUES (?,?,?,?,?)",
                          [(bid, ct, sv, q, r) for ct, sv, q, r in items])

        clothes = [
            ("Rahul 285 3/1", "285", "Rahul Patil", "Shirt", 3),
            ("Rahul 285 3/2", "285", "Rahul Patil", "Pant", 3),
            ("Rahul 285 3/3", "285", "Rahul Patil", "Towel", 3),
            ("Priya 287 2/1", "287", "Priya Sharma", "Saree", 2),
            ("Priya 287 2/2", "287", "Priya Sharma", "Blouse", 2),
            ("Amit 289 2/1", "289", "Amit Kumar", "Shirt", 2),
            ("Amit 289 2/2", "289", "Amit Kumar", "Trouser", 2),
            ("Rajesh 290 3/1", "290", "Rajesh Joshi", "Kurta", 3),
            ("Rajesh 290 3/2", "290", "Rajesh Joshi", "Shirt", 3),
            ("Rajesh 290 3/3", "290", "Rajesh Joshi", "Pant", 3),
            ("Hotel 286 3/1", "286", "Hotel Grand Palace", "Bed Sheet", 3),
            ("Blue 288 1/1", "288", "Blue Lagoon Inn", "Towel", 1),
        ]
        c.executemany(
            "INSERT INTO clothes (code,bill_no,customer,cloth_type,total_qty) VALUES (?,?,?,?,?)",
            clothes)

        payments = [
            (1, "285", "Rahul Patil", 200, "Cash", d(0), "Owner"),
            (2, "286", "Hotel Grand Palace", 1350, "Bank Transfer", d(0), "Owner"),
            (3, "287", "Priya Sharma", 280, "UPI", d(1), "Worker"),
            (6, "290", "Rajesh Joshi", 300, "Cash", d(3), "Owner"),
        ]
        c.executemany(
            "INSERT INTO payments (bill_id,bill_no,name,amount,method,date,recorded_by) VALUES (?,?,?,?,?,?,?)",
            payments)

        expenses = [
            (d(0), "Electricity", "Monthly electricity bill", 3200, "Owner"),
            (d(0), "Detergent", "Washing detergent supply", 1800, "Owner"),
            (d(1), "Petrol / Diesel", "Delivery vehicle fuel", 500, "Owner"),
            (d(2), "Machine Repair", "Washer machine servicing", 2500, "Owner"),
            (d(4), "Packaging", "Plastic bags and covers", 350, "Worker"),
            (d(9), "Water", "Water tanker", 800, "Owner"),
        ]
        c.executemany("INSERT INTO expenses (date,category,description,amount,added_by) VALUES (?,?,?,?,?)", expenses)

        workers = [
            ("Rahul Patil", "Attendant", "Monthly", 12000, "2025-01-01", "9877665544", "12 Workers Colony, Pune"),
            ("Amit Shinde", "Driver", "Per Day", 500, "2025-03-15", "9866554433", "45 Kothrud, Pune"),
            ("Sanjay More", "Washer", "Monthly", 10000, "2025-06-01", "9855443322", "78 Hadapsar, Pune"),
        ]
        c.executemany(
            "INSERT INTO workers (name,role,salary_type,salary_rate,joining_date,mobile,address) VALUES (?,?,?,?,?,?,?)",
            workers)

        att = {
            1: ["P", "P", "A", "PL", "P", "P", "P", "A", "P", "P", "P", "P", "P", "P"],
            2: ["P", "A", "P", "P", "P", "P", "P", "A", "P", "P", "P", "P", "A", "P"],
            3: ["P", "P", "P", "A", "P", "UL", "P", "P", "P", "P", "P", "A", "P", "P"],
        }
        att_rows = []
        m = today.replace(day=1)
        for wid, codes in att.items():
            for i, code in enumerate(codes):
                day = m + timedelta(days=i)
                if day > today:
                    break
                status = {"P": "Present", "A": "Absent", "PL": "Paid Leave",
                          "UL": "Unpaid Leave"}[code]
                att_rows.append((wid, day.isoformat(), status, ""))
        c.executemany("INSERT INTO attendance (worker_id,date,status,note) VALUES (?,?,?,?)", att_rows)

        c.execute("INSERT INTO salary_payments (worker_id,month,amount,date) VALUES (?,?,?,?)",
                  (2, today.strftime("%Y-%m"), 10000, d(0)))

        settings = [
            ("laundry_name", "Sai Bhakti Laundry Services"),
            ("address", "123 MG Road, Pune"),
            ("mobile", "9800000000"),
            ("email", "laundrypro@example.com"),
            ("bill_prefix_regular", "REG"),
            ("bill_prefix_hotel", "HTL"),
            ("invoice_footer", "Thank you for your business!"),
            ("currency", "INR (₹)"),
            ("salary_method", "Fixed 26 Days"),
            ("working_days", "26"),
            ("paid_leave_days", "1"),
            ("dark_mode", "0"),
            ("auto_backup", "1"),
        ]
        c.executemany("INSERT INTO settings (key,value) VALUES (?,?)", settings)
        c.commit()

    def _seed_routes(self):
        """Create the routes table contents on first run (idempotent)."""
        if self.conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0]:
            return
        names = [r["route"] for r in self.q(
            "SELECT DISTINCT route FROM hotels WHERE TRIM(COALESCE(route,'')) <> ''")]
        for default in ("Route 1", "Route 2", "Route 3"):
            if default not in names:
                names.append(default)
        self.conn.executemany(
            "INSERT OR IGNORE INTO routes (name,description,status) VALUES (?,?,?)",
            [(n, "", "Active") for n in names])
        self.conn.commit()

    def _seed_services(self):
        """Build the service list from the bills already in the database.

        Every service that has ever been billed becomes a service with its
        most-used rate, so the owner starts with their own real prices instead
        of invented ones. Runs once; later edits are never overwritten.
        """
        if self.conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]:
            return
        names = [r["service"] for r in self.q(
            "SELECT DISTINCT service FROM bill_items WHERE TRIM(COALESCE(service,'')) <> ''")]
        for default in ("Wash & Press", "Dry Clean & Press", "Only Wash"):
            if default not in names:
                names.append(default)
        fallback = {"Wash & Press": 20.0, "Dry Clean & Press": 40.0, "Only Wash": 15.0}
        rows = []
        for name in names:
            best = self.q(
                "SELECT rate FROM bill_items WHERE service=? AND rate > 0 "
                "GROUP BY rate ORDER BY COUNT(*) DESC, rate ASC LIMIT 1", (name,))
            rate = float(best[0]["rate"]) if best else fallback.get(name, 0.0)
            rows.append((name, rate, "Active"))
        self.conn.executemany(
            "INSERT OR IGNORE INTO services (name,rate,status) VALUES (?,?,?)", rows)
        self.conn.commit()

    # --------------------------------------------------------- service rates
    def services(self, active_only=False):
        sql = "SELECT * FROM services"
        if active_only:
            sql += " WHERE status='Active'"
        sql += " ORDER BY name COLLATE NOCASE"
        return [dict(r) for r in self.q(sql)]

    def service_names(self, active_only=True):
        return [s["name"] for s in self.services(active_only)]

    def service_rates(self, active_only=True):
        """``{service name: fixed rate}`` for the billing dropdown."""
        return {s["name"]: float(s["rate"] or 0) for s in self.services(active_only)}

    def service(self, service_id):
        rows = self.q("SELECT * FROM services WHERE id=?", (service_id,))
        return dict(rows[0]) if rows else None

    def add_service(self, name, rate, status="Active"):
        """Insert a service. Returns the new id, or None if the name is taken."""
        name = (name or "").strip()
        if not name:
            return None
        if self.q1("SELECT id FROM services WHERE name=? COLLATE NOCASE", (name,)):
            return None
        return self.execute(
            "INSERT INTO services (name,rate,status) VALUES (?,?,?)",
            (name, float(rate or 0), status))

    def update_service(self, service_id, name, rate, status):
        """Rename/reprice a service. Returns False when the name clashes."""
        name = (name or "").strip()
        if not name:
            return False
        clash = self.q1(
            "SELECT id FROM services WHERE name=? COLLATE NOCASE AND id<>?",
            (name, service_id))
        if clash:
            return False
        self.execute("UPDATE services SET name=?, rate=?, status=? WHERE id=?",
                     (name, float(rate or 0), status, service_id))
        return True

    def delete_service(self, service_id):
        """Remove a service from the list. Past bills keep their own copy."""
        self.execute("DELETE FROM services WHERE id=?", (service_id,))
        return True

    # ----------------------------------------------------------- cloth types
    DEFAULT_CLOTH_TYPES = ["Shirt", "Pant", "Trouser", "Kurta", "Saree", "Blouse",
                           "Towel", "Bed Sheet", "Pillow Cover", "Dupatta", "Jacket",
                           "Coat", "Other"]

    def _seed_cloth_types(self):
        """Build the cloth-type list from the bills already in the database.

        Every cloth type that has ever been billed or tracked is kept, so the
        owner finds their own items in the list instead of a guessed catalogue.
        Runs once; later edits are never overwritten.
        """
        if self.conn.execute("SELECT COUNT(*) FROM cloth_types").fetchone()[0]:
            return
        names = [r["name"] for r in self.q(
            "SELECT DISTINCT cloth_type AS name FROM bill_items "
            "WHERE TRIM(COALESCE(cloth_type,'')) <> '' "
            "UNION SELECT DISTINCT cloth_type FROM clothes "
            "WHERE TRIM(COALESCE(cloth_type,'')) <> ''")]
        for default in self.DEFAULT_CLOTH_TYPES:
            if default not in names:
                names.append(default)
        self.conn.executemany(
            "INSERT OR IGNORE INTO cloth_types (name,status) VALUES (?,?)",
            [(n, "Active") for n in names])
        self.conn.commit()

    def cloth_types(self, active_only=False):
        sql = "SELECT * FROM cloth_types"
        if active_only:
            sql += " WHERE status='Active'"
        sql += " ORDER BY name COLLATE NOCASE"
        return [dict(r) for r in self.q(sql)]

    def cloth_type_names(self, active_only=True):
        """Names for the billing dropdown (alphabetical, active only)."""
        return [t["name"] for t in self.cloth_types(active_only)]

    def cloth_type(self, cloth_type_id):
        rows = self.q("SELECT * FROM cloth_types WHERE id=?", (cloth_type_id,))
        return dict(rows[0]) if rows else None

    def add_cloth_type(self, name, status="Active"):
        """Insert a cloth type. Returns the new id, or None if the name is taken."""
        name = (name or "").strip()
        if not name:
            return None
        if self.q1("SELECT id FROM cloth_types WHERE name=? COLLATE NOCASE", (name,)):
            return None
        return self.execute(
            "INSERT INTO cloth_types (name,status) VALUES (?,?)", (name, status))

    def update_cloth_type(self, cloth_type_id, name, status):
        """Rename/activate a cloth type. Returns False when the name clashes."""
        name = (name or "").strip()
        if not name:
            return False
        clash = self.q1(
            "SELECT id FROM cloth_types WHERE name=? COLLATE NOCASE AND id<>?",
            (name, cloth_type_id))
        if clash:
            return False
        self.execute("UPDATE cloth_types SET name=?, status=? WHERE id=?",
                     (name, status, cloth_type_id))
        return True

    def delete_cloth_type(self, cloth_type_id):
        """Remove a cloth type from the list. Past bills keep their own text."""
        self.execute("DELETE FROM cloth_types WHERE id=?", (cloth_type_id,))
        return True

    def cloth_type_usage(self, name):
        """``(bill lines, tracking records)`` that already use this cloth name."""
        lines = self.q1("SELECT COUNT(*) FROM bill_items WHERE cloth_type=? COLLATE NOCASE",
                        (name,)) or 0
        tracked = self.q1("SELECT COUNT(*) FROM clothes WHERE cloth_type=? COLLATE NOCASE",
                          (name,)) or 0
        return int(lines), int(tracked)

    # ------------------------------------------------------------- utilities
    def q(self, sql, params=()):
        with self._lock:
            return self.conn.execute(sql, params).fetchall()

    def q1(self, sql, params=()):
        with self._lock:
            row = self.conn.execute(sql, params).fetchone()
        return row[0] if row else None

    def execute(self, sql, params=()):
        with self._lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur.lastrowid

    # -------------------------------------------------------------- settings
    def get_setting(self, key, default=""):
        v = self.q1("SELECT value FROM settings WHERE key=?", (key,))
        return default if v is None else v

    def set_setting(self, key, value):
        self.execute("INSERT INTO settings (key,value) VALUES (?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def currency_symbol(self):
        return "$" if self.get_setting("currency", "INR").startswith("USD") else "₹"

    def money(self, value):
        v = float(value or 0)
        v = int(v) if v == int(v) else round(v, 2)
        return f"{self.currency_symbol()}{v:,}"

    # --------------------------------------------------------------- routes
    def routes(self, active_only=False):
        sql = "SELECT * FROM routes"
        if active_only:
            sql += " WHERE status='Active'"
        sql += " ORDER BY name COLLATE NOCASE"
        return [dict(r) for r in self.q(sql)]

    def route_names(self, active_only=False):
        return [r["name"] for r in self.routes(active_only)]

    def route_hotel_count(self, name):
        return self.q1("SELECT COUNT(*) FROM hotels WHERE route=?", (name,)) or 0

    def add_route(self, name, description="", status="Active"):
        """Insert a new route. Returns the new id, or None if it already exists."""
        exists = self.q1("SELECT id FROM routes WHERE name=? COLLATE NOCASE", (name,))
        if exists:
            return None
        return self.execute(
            "INSERT INTO routes (name,description,status) VALUES (?,?,?)",
            (name, description, status))

    def update_route(self, route_id, name, description, status):
        """Update a route and keep hotels pointing at the (possibly renamed) route."""
        row = self.q("SELECT * FROM routes WHERE id=?", (route_id,))
        if not row:
            return False
        old_name = row[0]["name"]
        clash = self.q1("SELECT id FROM routes WHERE name=? COLLATE NOCASE AND id<>?",
                       (name, route_id))
        if clash:
            return False
        self.execute("UPDATE routes SET name=?, description=?, status=? WHERE id=?",
                     (name, description, status, route_id))
        if old_name != name:
            self.execute("UPDATE hotels SET route=? WHERE route=?", (name, old_name))
        return True

    # ------------------------------------------------------------- renames
    def rename_customer(self, old_name, old_mobile, new_name):
        """Keep historical bills/bookkeeping rows in step with a rename.

        Bills store the customer's name as text, so without this a renamed
        customer's old bills (and their pending amount) disappear from the
        customer's history. Only rows that belong to this customer — same old
        name and mobile — are touched.
        """
        if not old_name or not new_name or old_name == new_name:
            return 0
        with self._lock:
            mobile = (old_mobile or "").strip()
            if mobile:
                where = "WHERE name=? AND mobile=?"
                params = (old_name, mobile)
            else:
                where = "WHERE name=? AND TRIM(COALESCE(mobile,''))=''"
                params = (old_name,)
            found = self.conn.execute(
                f"SELECT id, bill_no FROM bills {where}", params).fetchall()
            ids = [r[0] for r in found]
            bill_nos = [r[1] for r in found]
            self.conn.execute(f"UPDATE bills SET name=? {where}",
                              (new_name,) + params)
            if ids:
                marks = ",".join("?" * len(ids))
                self.conn.execute(
                    f"UPDATE payments SET name=? WHERE bill_id IN ({marks})",
                    (new_name, *ids))
            if bill_nos:
                # Cloth rows written before bill_id was stored have only the
                # bill number, so both keys are matched here.
                marks = ",".join("?" * len(bill_nos))
                self.conn.execute(
                    f"UPDATE clothes SET customer=? WHERE customer=? "
                    f"AND bill_no IN ({marks})",
                    (new_name, old_name, *bill_nos))
            self.conn.commit()
            return len(ids)

    def rename_hotel(self, old_name, old_mobile, new_name):
        """Same as :meth:`rename_customer`, for hotel bills."""
        return self.rename_customer(old_name, old_mobile, new_name)

    # ----------------------------------------------------------------- bills
    def next_bill_no(self, btype):
        rows = self.q("SELECT bill_no FROM bills")
        max_num = 0
        for r in rows:
            bno = r["bill_no"]
            if bno.isdigit():
                max_num = max(max_num, int(bno))
        
        if max_num == 0:
            return str(len(rows) + 1)
        
        return str(max_num + 1)

    def bills(self, btype=None, status=None, search=""):
        sql = """SELECT b.*,
            (SELECT COALESCE(SUM(quantity*rate),0) FROM bill_items i WHERE i.bill_id=b.id) - b.discount AS total,
            (SELECT COALESCE(SUM(quantity),0) FROM bill_items i WHERE i.bill_id=b.id) AS clothes
            FROM bills b"""
        rows = []
        for r in self.q(sql):
            total = r["total"]
            pending = max(total - r["paid"], 0)
            status_v = "Paid" if pending <= 0.009 else ("Partial" if r["paid"] > 0 else "Pending")
            if btype and r["type"] != btype:
                continue
            if status and status_v != status:
                continue
            if search and search.lower() not in (r["bill_no"] + " " + r["name"]).lower():
                continue
            d = dict(r)
            d["status"] = status_v
            d["pending"] = pending
            rows.append(d)
        rows.sort(key=lambda x: x["date"], reverse=True)
        return rows

    def bill(self, bill_id):
        for b in self.bills():
            if b["id"] == bill_id:
                return b
        return None

    def bill_items(self, bill_id):
        return [dict(r) for r in self.q(
            "SELECT * FROM bill_items WHERE bill_id=? ORDER BY id", (bill_id,))]

    def cloth_codes_for_bill(self, bill_id):
        """Return list of cloth codes for a bill, ordered by serial number."""
        rows = self.q(
            "SELECT code, cloth_type FROM clothes WHERE bill_id=? ORDER BY id", (bill_id,))
        return [dict(r) for r in rows]

    def create_bill(self, bill_no, name, mobile, btype, bdate, billing_month,
                    items, discount, paid, method, role):
        bid = self.execute(
            "INSERT INTO bills (bill_no,name,mobile,type,date,billing_month,discount,paid,payment_method) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (bill_no, name, mobile, btype, bdate, billing_month, discount, paid, method))
        for cloth_type, service, qty, rate in items:
            self.execute("INSERT INTO bill_items (bill_id,cloth_type,service,quantity,rate) VALUES (?,?,?,?,?)",
                         (bid, cloth_type, service, qty, rate))
        # Calculate total cloth quantity for this bill
        total_qty = sum(qty for _, _, qty, _ in items)
        cloth_idx = 0
        for cloth_type, service, qty, rate in items:
            for _ in range(qty):
                cloth_idx += 1
                # Generate cloth code in format: "FirstName BillNo TotalQty/SerialNo"
                first_name = name.split()[0] if name else ""
                cloth_code = f"{first_name} {bill_no} {total_qty}/{cloth_idx}"
                self.execute(
                    "INSERT INTO clothes (code,bill_id,bill_no,customer,cloth_type,total_qty) "
                    "VALUES (?,?,?,?,?,?)",
                    (cloth_code, bid, bill_no, name, cloth_type, total_qty))
        if paid > 0:
            self.execute(
                "INSERT INTO payments (bill_id,bill_no,name,amount,method,date,recorded_by) "
                "VALUES (?,?,?,?,?,?,?)",
                (bid, bill_no, name, paid, method, bdate, "Owner" if role == "owner" else "Worker"))
        return bid

    def mark_bill_shared(self, bill_id, to, when=None):
        """Record a confirmed WhatsApp delivery for this bill."""
        self.execute(
            "UPDATE bills SET whatsapp_sent_at=?, whatsapp_sent_to=? WHERE id=?",
            (when or datetime.now().strftime("%Y-%m-%d %H:%M"), to, bill_id))

    def add_payment(self, bill_id, amount, method, note, role):
        b = self.bill(bill_id)
        if not b:
            return False
        self.execute(
            "INSERT INTO payments (bill_id,bill_no,name,amount,method,date,note,recorded_by) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (bill_id, b["bill_no"], b["name"], amount, method, today_iso(), note,
             "Owner" if role == "owner" else "Worker"))
        self.execute("UPDATE bills SET paid = paid + ? WHERE id = ?", (amount, bill_id))
        return True

    # --------------------------------------------------------------- clothes
    def clothes(self, status=None, search=""):
        """Tracking rows, optionally filtered by status and/or free text.

        ``status`` is filtered in SQL. The old version called ``.get()`` on a
        ``sqlite3.Row``, which raised AttributeError for every value except
        "All" — the reason the Cloth Tracking filter appeared to do nothing.
        """
        sql = "SELECT * FROM clothes"
        params = []
        if status and status != "All":
            sql += " WHERE status = ?"
            params.append(status)
        sql += " ORDER BY code"
        rows = [dict(r) for r in self.q(sql, params)]
        if search:
            needle = search.lower()
            rows = [r for r in rows
                    if needle in (f"{r['code']} {r['customer'] or ''} "
                                  f"{r['bill_no'] or ''}").lower()]
        return rows

    def update_cloth_status(self, cloth_id, new_status):
        self.execute("UPDATE clothes SET status=? WHERE id=?", (new_status, cloth_id))


    # ------------------------------------------------------------ dashboard
    def dashboard_stats(self):
        today = today_iso()
        m = month_iso()
        bills = self.bills()
        todays = [b for b in bills if b["date"] == today]
        stats = {
            "today_bills_amount": sum(b["total"] for b in todays),
            "today_bills_count": len(todays),
            "regular_today": sum(b["total"] for b in todays if b["type"] == "Regular"),
            "regular_count": len([b for b in todays if b["type"] == "Regular"]),
            "hotel_today": sum(b["total"] for b in todays if b["type"] == "Hotel"),
            "hotel_count": len([b for b in todays if b["type"] == "Hotel"]),
            "pending_amount": sum(b["pending"] for b in bills),
            "pending_count": len([b for b in bills if b["status"] != "Paid"]),
            "total_clothes": self.q1("SELECT COALESCE(SUM(quantity),0) FROM bill_items") or 0,
            # Revenue is the value of the bills dated this month — the same
            # definition the Reports page uses. Counting only ``paid`` here
            # made the dashboard's profit disagree with the reports.
            "month_revenue": sum(b["total"] for b in bills if b["date"][:7] == m),
            "month_collected": sum(b["paid"] for b in bills if b["date"][:7] == m),
            "month_expenses": self.q1("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date LIKE ?",
                                      (m + "%",)) or 0,
            "customers": self.q1("SELECT COUNT(*) FROM customers") or 0,
            "hotels": self.q1("SELECT COUNT(*) FROM hotels") or 0,
            "bills_count": len(bills),
        }
        stats["month_profit"] = stats["month_revenue"] - stats["month_expenses"]
        return stats

    def daily_revenue(self, days=7):
        out = []
        for i in range(days - 1, -1, -1):
            day = (date.today() - timedelta(days=i)).isoformat()
            reg = 0.0
            htl = 0.0
            for b in self.bills():
                if b["date"] == day:
                    if b["type"] == "Regular":
                        reg += b["total"]
                    else:
                        htl += b["total"]
            exp = self.q1("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE date=?", (day,)) or 0
            out.append({"date": day, "regular": reg, "hotel": htl,
                        "total": reg + htl, "expenses": exp,
                        "profit": reg + htl - exp})
        return out

    def expenses_by_category(self, month=None):
        sql = "SELECT category, SUM(amount) AS amt FROM expenses"
        params = ()
        if month:
            sql += " WHERE date LIKE ?"
            params = (month + "%",)
        sql += " GROUP BY category ORDER BY amt DESC"
        return [dict(r) for r in self.q(sql, params)]

    def reports_month_data(self, month_str):
        """Return bills and cloth summary for a given month (YYYY-MM)."""
        bills = [b for b in self.bills() if b["date"][:7] == month_str]
        result = []
        for b in bills:
            items = self.bill_items(b["id"])
            cloth_counts = {}
            for it in items:
                cloth_counts[it["cloth_type"]] = cloth_counts.get(it["cloth_type"], 0) + it["quantity"]
            result.append({
                "bill_no": b["bill_no"],
                "name": b["name"],
                "date": b["date"],
                "type": b["type"],
                "cloth_counts": cloth_counts,
                "total_qty": b["clothes"],
                "total": b["total"],
            })
        return result

    def available_months(self):
        """Return list of distinct year-month strings from bills, newest first."""
        rows = self.q("SELECT DISTINCT substr(date,1,7) AS ym FROM bills ORDER BY ym DESC")
        return [r["ym"] for r in rows if r["ym"]]

    # -------------------------------------------------------- financial chart
    def financial_years(self):
        """Years that have financial activity, newest first (always includes this year)."""
        years = set()
        for r in self.q("SELECT DISTINCT substr(date,1,4) AS y FROM bills"):
            if r["y"] and str(r["y"]).isdigit():
                years.add(int(r["y"]))
        for r in self.q("SELECT DISTINCT substr(date,1,4) AS y FROM expenses"):
            if r["y"] and str(r["y"]).isdigit():
                years.add(int(r["y"]))
        years.add(date.today().year)
        return sorted(years, reverse=True)

    def monthly_financials(self, year):
        """Revenue, expenses and profit for all 12 months of ``year``.

        Revenue is the value of every bill dated in the month (each bill counted
        exactly once); expenses are recorded expenses for the same month;
        profit is revenue minus expenses. Months with no activity return 0.
        """
        revenue = {}
        for r in self.q(
                "SELECT substr(b.date,1,7) AS ym, COALESCE(SUM("
                "(SELECT COALESCE(SUM(quantity*rate),0) FROM bill_items i "
                "WHERE i.bill_id=b.id) - b.discount),0) AS amt "
                "FROM bills b WHERE b.date LIKE ? GROUP BY ym", (f"{year}-%",)):
            revenue[r["ym"]] = float(r["amt"] or 0)
        expenses = {}
        for r in self.q(
                "SELECT substr(date,1,7) AS ym, COALESCE(SUM(amount),0) AS amt "
                "FROM expenses WHERE date LIKE ? GROUP BY ym", (f"{year}-%",)):
            expenses[r["ym"]] = float(r["amt"] or 0)
        out = []
        for m in range(1, 13):
            ym = f"{year}-{m:02d}"
            rev = round(revenue.get(ym, 0.0), 2)
            exp = round(expenses.get(ym, 0.0), 2)
            out.append({"month": m, "ym": ym, "label": MONTHS[m - 1],
                        "revenue": rev, "expenses": exp,
                        "profit": round(rev - exp, 2)})
        return out

    # -------------------------------------------------------------- payroll
    def attendance_month(self, month, worker_id=None):
        sql = "SELECT * FROM attendance WHERE date LIKE ?"
        params = [month + "%"]
        if worker_id:
            sql += " AND worker_id=?"
            params.append(worker_id)
        return [dict(r) for r in self.q(sql, params)]

    def mark_attendance(self, worker_id, day_iso, status, note=""):
        self.execute("INSERT INTO attendance (worker_id,date,status,note) VALUES (?,?,?,?) "
                     "ON CONFLICT(worker_id,date) DO UPDATE SET status=excluded.status, note=excluded.note",
                     (worker_id, day_iso, status, note))

    def salary_rows(self, month):
        rows = []
        method = self.get_setting("salary_method", "Fixed 26 Days")
        # A blank or non-numeric setting must not crash payroll; 26 is the
        # documented default and is what the salary page displays.
        try:
            working_days = float(self.get_setting("working_days", "26") or 26)
        except (TypeError, ValueError):
            working_days = 26.0
        if working_days <= 0:
            working_days = 26.0
        for w in self.q("SELECT * FROM workers WHERE status='Active' ORDER BY name"):
            rec = {r["date"][-2:]: r["status"] for r in self.q(
                "SELECT * FROM attendance WHERE worker_id=? AND date LIKE ?",
                (w["id"], month + "%"))}
            present = sum(1 for s in rec.values() if s == "Present")
            absent = sum(1 for s in rec.values() if s == "Absent")
            pl = sum(1 for s in rec.values() if s == "Paid Leave")
            payable = present + pl
            rate = w["salary_rate"]
            if w["salary_type"] == "Monthly":
                if method == "Calendar Days":
                    y, mo = month.split("-")
                    import calendar
                    dim = calendar.monthrange(int(y), int(mo))[1]
                    calculated = rate / dim * payable
                elif method == "Working Days Only":
                    calculated = rate / working_days * payable
                else:
                    calculated = rate / 26 * payable
            else:
                calculated = rate * payable
            calculated = round(calculated, 2)
            paid = self.q1("SELECT COALESCE(SUM(amount),0) FROM salary_payments WHERE worker_id=? AND month=?",
                           (w["id"], month)) or 0
            pending = max(calculated - paid, 0)
            status = "Paid" if pending <= 0.5 else ("Partial" if paid > 0 else "Pending")
            rows.append({"worker": dict(w), "present": present, "absent": absent, "pl": pl,
                         "payable": payable, "calculated": calculated, "paid": paid,
                         "pending": pending, "status": status, "month": month})
        return rows

    def salary_payments_for(self, worker_id, month):
        """Every salary payment recorded for a worker in a given month."""
        return [dict(r) for r in self.q(
            "SELECT * FROM salary_payments WHERE worker_id=? AND month=? "
            "ORDER BY date, id", (worker_id, month))]

    def record_salary_payment(self, worker_id, month, amount, pay_date=None):
        self.execute("INSERT INTO salary_payments (worker_id,month,amount,date) VALUES (?,?,?,?)",
                     (worker_id, month, amount, pay_date or today_iso()))
