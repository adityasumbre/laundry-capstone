"""Automated smoke test: drives the GUI headlessly via update() calls."""
import os
import sys
import traceback

os.environ.setdefault("DISPLAY", "")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import customtkinter as ctk

import ui
from app import App
from database import month_iso

created_modals = []
OrigModal = ui.Modal


class CapturingModal(OrigModal):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        created_modals.append(self)


import pages.customers, pages.hotels, pages.payments, pages.expenses, pages.staff, pages.clothes, pages.billing
import pages.catalog
for mod in (pages.customers, pages.hotels, pages.payments, pages.expenses,
            pages.staff, pages.clothes, pages.billing, pages.catalog):
    mod.Modal = CapturingModal

failures = []


def check(name, fn):
    try:
        fn()
        a.root.update()
        print(f"OK   {name}")
    except Exception:
        failures.append(name)
        print(f"FAIL {name}")
        traceback.print_exc()


def widgets(widget, cls, out=None):
    """Every descendant widget of a given class (modals included)."""
    out = [] if out is None else out
    for ch in widget.winfo_children():
        if isinstance(ch, cls):
            out.append(ch)
        widgets(ch, cls, out)
    return out


def option_menus(widget, needed):
    """CTkOptionMenus whose values contain every name in ``needed``."""
    found = []
    for opt in widgets(widget, ctk.CTkOptionMenu):
        try:
            values = [str(v) for v in opt.cget("values")]
        except Exception:
            continue
        if all(n in values for n in needed):
            found.append(opt)
    return found


def close_modals():
    while created_modals:
        m = created_modals.pop()
        try:
            m.grab_release()
        except Exception:
            pass
        try:
            m.destroy()
        except Exception:
            pass
    a.root.update()


a = App()
a.root.update()

# bad login
check("login-invalid", lambda: (a._user_entry.set("x"), a._pw_entry.set("bad"), a._do_login()))
assert a.role is None

# owner login
check("login-owner", lambda: (a._user_entry.set("owner"), a._pw_entry.set("owner123"), a._do_login()))
assert a.role == "owner"

owner_pages = ["dashboard", "customers", "hotels", "regular-billing", "hotel-billing",
               "all-bills", "cloth-tracking", "pending-clothes", "payments",
               "pending-bills", "expenses", "workers", "attendance", "salary",
               "reports", "items", "settings", "hotel-routes"]
for p in owner_pages:
    check(f"page:{p}", lambda p=p: a.navigate(p))

cid = a.db.q1("SELECT id FROM customers LIMIT 1")
bid = a.db.q1("SELECT id FROM bills LIMIT 1")
wid = a.db.q1("SELECT id FROM workers LIMIT 1")
check("page:customer-detail", lambda: a.navigate("customer-detail", customer_id=cid))
check("page:bill-details", lambda: a.navigate("bill-details", bill_id=bid))
check("page:salary-details", lambda: a.navigate("salary-details", worker_id=wid, month=month_iso()))

# modals
check("modal:customer-form", lambda: (a.navigate("customers"), pages.customers.open_form(a)))
close_modals()
check("modal:hotel-form", lambda: (a.navigate("hotels"), pages.hotels.open_form(a)))
close_modals()
check("modal:record-payment", lambda: (a.navigate("payments"),
                                       pages.payments.record_payment_modal(a)))
close_modals()
check("modal:expense-form", lambda: (a.navigate("expenses"), pages.expenses.open_form(a)))
close_modals()
check("modal:worker-form", lambda: (a.navigate("workers"), pages.staff.open_worker_form(a)))
close_modals()
check("modal:mark-attendance", lambda: (a.navigate("attendance"),
                                        pages.staff.open_mark(a, lambda: None)))
close_modals()
check("modal:cloth-update", lambda: (a.navigate("cloth-tracking"),
                                     pages.clothes.open_update(a, a.db.q1("SELECT id FROM clothes LIMIT 1"))))
close_modals()
check("modal:cloth-type-form", lambda: (a.navigate("items"),
                                        pages.catalog.open_cloth_type_form(a)))
close_modals()
check("modal:service-form", lambda: (a.navigate("items"),
                                       pages.catalog.open_service_form(a)))
close_modals()

# --- Cloth Tracking status filter ("All" was the only value that worked) ---
def check_cloth_filter():
    a.navigate("clothes")
    a.root.update()
    opts = option_menus(a.content, ["Ready", "Received", "Delivered"])
    assert opts, "the status filter was not found on Cloth Tracking"
    opt = opts[0]
    for status in ("Ready", "Received", "Delivered"):
        expected = {c["code"] for c in a.db.clothes(status=status)}
        assert expected, f"no {status} rows to verify with"
        opt.set(status)
        opt._command(status)                 # what a click does
        a.root.update()
        shown = {w.cget("text") for w in widgets(a.content, ctk.CTkLabel)}
        missing = sorted(expected - shown)
        assert not missing, f"{status} filter hid rows: {missing[:3]}"
        # A row from another status must not be left in the table.
        others = [c["code"] for c in a.db.clothes()
                  if c["status"] != status and c["code"] in shown]
        assert not others, f"{status} filter leaked rows: {others[:3]}"
    opt.set("All")
    opt._command("All")
    a.root.update()
    shown = {w.cget("text") for w in widgets(a.content, ctk.CTkLabel)}
    assert not (set(c["code"] for c in a.db.clothes()) - shown)


# --- Billing: the service dropdown fills each line's fixed rate ------------
def check_service_rates():
    a.navigate("regular-billing")
    a.root.update()
    rates = a.db.service_rates()
    assert rates, "no services are configured"
    opts = option_menus(a.content, list(rates))
    assert opts, f"the service dropdown does not offer {list(rates)}"
    row = opts[0].master
    entries = [e for e in row.winfo_children() if isinstance(e, ctk.CTkEntry)]
    assert len(entries) >= 2, "the item row has no qty/rate entries"
    for name in rates:
        opts[0].set(name)
        opts[0]._command(name)
        a.root.update()
        assert entries[1].get() == f"{float(rates[name]):g}", (
            name, entries[1].get(), rates[name])


check("filter:cloth-tracking", check_cloth_filter)
check("billing:service-rates", check_service_rates)

# logout + worker role
check("logout", lambda: a._logout())
check("login-worker", lambda: (a._user_entry.set("w"), a._pw_entry.set("worker123"), a._do_login()))
assert a.role == "worker"
for p in ["dashboard", "customers", "hotels", "regular-billing", "hotel-billing",
          "all-bills", "cloth-tracking", "pending-clothes", "payments", "pending-bills"]:
    check(f"worker-page:{p}", lambda p=p: a.navigate(p))
check("worker-denied:expenses", lambda: a.navigate("expenses"))
check("worker-denied:items", lambda: a.navigate("items"))

a.root.destroy()
print()
if failures:
    print(f"{len(failures)} FAILURES: {failures}")
    sys.exit(1)
print("ALL SMOKE TESTS PASSED")
