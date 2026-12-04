"""Rules that keep the books straight, tested without opening a window.

Covers the bill money/date guards and the database helpers behind them
(rename propagation, dashboard-vs-reports revenue agreement, payroll safety).

    cd desktop && python tests/test_billing_rules.py
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database import Database, is_iso_date, is_month  # noqa: E402
from pages.billing import bill_date_error, bill_money_error  # noqa: E402

ITEMS = [("Shirt", "Wash & Press", 4, 25.0)]          # subtotal 100.00


# ------------------------------------------------------------------- money
def test_a_clean_bill_passes():
    assert bill_money_error(ITEMS, 0, 0) is None
    assert bill_money_error(ITEMS, 10, 90) is None


def test_negative_money_is_refused():
    assert "negative" in bill_money_error(ITEMS, -50, 0)
    assert "negative" in bill_money_error(ITEMS, 0, -5)


def test_discount_above_subtotal_is_refused():
    assert "more than the subtotal" in bill_money_error(ITEMS, 120, 0)


def test_overpayment_is_refused_but_a_paisa_tolerance_is_kept():
    assert "more than the bill total" in bill_money_error(ITEMS, 0, 120)
    assert bill_money_error(ITEMS, 0, 100.009) is None


def test_empty_items_make_any_payment_invalid():
    assert bill_money_error([], 0, 1) is not None


# -------------------------------------------------------------------- dates
def test_dates_must_be_iso():
    assert bill_date_error("2026-10-18") is None
    assert "YYYY-MM-DD" in bill_date_error("18/10/2026")
    assert "YYYY-MM-DD" in bill_date_error("")


def test_hotel_month_must_be_yyyy_mm():
    assert bill_date_error("2026-10-18", True, "2026-10") is None
    assert "YYYY-MM" in bill_date_error("2026-10-18", True, "October 2026")
    # A regular bill derives its own month from the date.
    assert bill_date_error("2026-10-18", False, "") is None


def test_date_helpers_reject_impossible_values():
    assert is_iso_date("2026-02-30") is False
    assert is_iso_date("2026-02-28") is True
    assert is_month("2026-13") is False
    assert is_month("2026-01") is True


# --------------------------------------------------------------- database
def _tmp_db():
    folder = tempfile.mkdtemp(prefix="books-")
    path = os.path.join(folder, "test.db")
    return Database(path), folder


def test_rename_keeps_bills_payments_and_clothes_in_step():
    db, folder = _tmp_db()
    try:
        before = db.q1("SELECT COUNT(*) FROM bills WHERE name='Amit Kumar'")
        assert before > 0, "seed data should contain Amit Kumar"
        moved = db.rename_customer("Amit Kumar", "9834567890", "Amit Kumar Patil")
        assert moved == before, (moved, before)
        assert db.q1("SELECT COUNT(*) FROM bills WHERE name='Amit Kumar'") == 0
        assert db.q1("SELECT COUNT(*) FROM payments WHERE name='Amit Kumar'") == 0
        assert db.q1("SELECT COUNT(*) FROM clothes WHERE customer='Amit Kumar'") == 0
        db.rename_customer("Amit Kumar Patil", "9834567890", "Amit Kumar")
        assert db.q1("SELECT COUNT(*) FROM bills WHERE name='Amit Kumar'") == before
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_rename_leaves_other_customers_alone():
    db, folder = _tmp_db()
    try:
        others = db.q1("SELECT COUNT(*) FROM bills WHERE name='Rahul Patil'")
        db.rename_customer("Amit Kumar", "9834567890", "Renamed")
        assert db.q1("SELECT COUNT(*) FROM bills WHERE name='Rahul Patil'") == others
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_dashboard_revenue_agrees_with_the_reports_page():
    db, folder = _tmp_db()
    try:
        stats = db.dashboard_stats()
        month = stats["month_revenue"]
        from database import month_iso
        ym = month_iso()
        fin = [m for m in db.monthly_financials(int(ym[:4])) if m["ym"] == ym][0]
        assert abs(month - fin["revenue"]) < 0.01, (month, fin["revenue"])
        assert abs(stats["month_profit"] - fin["profit"]) < 0.01
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_payroll_survives_a_broken_working_days_setting():
    db, folder = _tmp_db()
    try:
        for bad in ("abc", "0", "", "  "):
            db.set_setting("working_days", bad)
            rows = db.salary_rows("2026-10")
            assert rows, f"salary must still compute for {bad!r}"
            assert all(r["calculated"] >= 0 for r in rows)
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_clothes_status_filter_returns_only_that_status():
    db, folder = _tmp_db()
    try:
        everything = db.clothes(status="All")
        assert everything
        # The seed is all "Received"; move two rows so every status has a match.
        db.update_cloth_status(everything[0]["id"], "Ready")
        db.update_cloth_status(everything[1]["id"], "Delivered")
        for status in ("Ready", "Received", "Delivered"):
            filtered = db.clothes(status=status)
            assert filtered, f"{status} must match the seeded rows"
            assert all(c["status"] == status for c in filtered)
            assert len(filtered) < len(everything)
        # Every row is reachable through exactly one status.
        assert len(db.clothes(status="Ready")) + len(db.clothes(status="Received")) \
            + len(db.clothes(status="Delivered")) == len(everything)
        # No filter at all behaves like "All".
        assert len(db.clothes()) == len(everything)
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_clothes_filter_combines_with_search():
    db, folder = _tmp_db()
    try:
        only = db.clothes(status="Received", search="Amit")
        assert only, "the seeded data has received cloths for Amit Kumar"
        assert all(c["status"] == "Received" for c in only)
        assert all("amit" in f"{c['code']} {c['customer']}".lower() for c in only)
        assert len(only) < len(db.clothes(status="Received"))
        assert db.clothes(status="Ready", search="nobody-here") == []
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_services_start_from_the_bills_that_were_already_written():
    db, folder = _tmp_db()
    try:
        services = db.services()
        assert services, "the service list must be seeded"
        used = {r["service"] for r in db.q(
            "SELECT DISTINCT service FROM bill_items WHERE TRIM(COALESCE(service,'')) <> ''")}
        assert used <= {s["name"] for s in services}
        assert all(s["rate"] > 0 for s in services), db.service_rates()
        # The fixed rate is the most-used rate in the existing bills.
        expected = db.q1("SELECT rate FROM bill_items WHERE service='Wash & Press' "
                         "AND rate > 0 GROUP BY rate ORDER BY COUNT(*) DESC, rate ASC "
                         "LIMIT 1")
        assert db.service_rates()["Wash & Press"] == expected, db.service_rates()
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_services_can_be_added_reprived_and_removed():
    db, folder = _tmp_db()
    try:
        assert db.add_service("Steam Press", 35) is not None
        assert db.service_rates()["Steam Press"] == 35
        # A duplicate name (any case) is refused, so the list stays unambiguous.
        assert db.add_service("  steam press ", 40) is None
        assert db.add_service("", 10) is None

        sid = db.q1("SELECT id FROM services WHERE name='Steam Press'")
        assert db.update_service(sid, "Steam Press", 45, "Inactive") is True
        assert db.service_rates().get("Steam Press") is None          # inactive
        assert db.service_rates(active_only=False)["Steam Press"] == 45
        assert db.update_service(sid, "Wash & Press", 45, "Active") is False

        db.delete_service(sid)
        assert db.q1("SELECT id FROM services WHERE id=?", (sid,)) is None
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_removing_a_service_does_not_touch_saved_bills():
    db, folder = _tmp_db()
    try:
        before = db.bill_items(1)
        assert any(i["service"] for i in before)
        sid = db.q1("SELECT id FROM services WHERE name=?", (before[0]["service"],))
        db.delete_service(sid)
        assert db.bill_items(1) == before
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_cloth_types_start_from_the_bills_and_tracking_that_exist():
    db, folder = _tmp_db()
    try:
        types = db.cloth_types()
        assert types, "the cloth type list must be seeded"
        used = {r["name"] for r in db.q(
            "SELECT DISTINCT cloth_type AS name FROM bill_items "
            "WHERE TRIM(COALESCE(cloth_type,'')) <> ''")}
        used |= {r["name"] for r in db.q(
            "SELECT DISTINCT cloth_type AS name FROM clothes "
            "WHERE TRIM(COALESCE(cloth_type,'')) <> ''")}
        assert used <= {t["name"] for t in types}, (used, types)
        # The owner's default catalogue is available on day one.
        assert {"Shirt", "Bed Sheet", "Towel"} <= {t["name"] for t in types}
        assert db.cloth_type_names() == sorted(db.cloth_type_names(), key=str.lower)
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_cloth_types_can_be_added_renamed_and_removed():
    db, folder = _tmp_db()
    try:
        new_id = db.add_cloth_type("Curtain", "Active")
        assert new_id is not None
        assert "Curtain" in db.cloth_type_names()
        # A duplicate name (any case) is refused, so the dropdown stays clean.
        assert db.add_cloth_type("  curtain ") is None
        assert db.add_cloth_type("") is None

        assert db.update_cloth_type(new_id, "Curtain", "Inactive") is True
        assert "Curtain" not in db.cloth_type_names()                    # inactive
        assert db.cloth_type_names(active_only=False)[0] is not None
        assert "Curtain" in [t["name"] for t in db.cloth_types()]
        assert db.update_cloth_type(new_id, "Shirt", "Active") is False

        db.delete_cloth_type(new_id)
        assert db.cloth_type(new_id) is None
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_editing_a_cloth_type_does_not_touch_saved_bills():
    db, folder = _tmp_db()
    try:
        before = db.bill_items(1)
        assert any(i["cloth_type"] for i in before)
        name = before[0]["cloth_type"]
        tid = db.q1("SELECT id FROM cloth_types WHERE name=?", (name,))
        db.update_cloth_type(tid, name + " (old)", "Active")
        assert db.bill_items(1) == before
        lines, tracked = db.cloth_type_usage(name)
        assert lines >= 1
        db.delete_cloth_type(tid)
        assert db.bill_items(1) == before
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def test_shared_delivery_is_recorded_on_the_bill():
    db, folder = _tmp_db()
    try:
        bill = db.bills()[0]
        assert not bill.get("whatsapp_sent_at")
        db.mark_bill_shared(bill["id"], "+919579851261", "2026-10-18 15:01")
        again = db.bill(bill["id"])
        assert again["whatsapp_sent_at"] == "2026-10-18 15:01"
        assert again["whatsapp_sent_to"] == "+919579851261"
    finally:
        db.conn.close()
        shutil.rmtree(folder, ignore_errors=True)


def _run_all():
    import inspect
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for test in tests:
        test()
        print(f"  ok  {test.__name__}")
    print(f"\n{len(tests)} passed")


if __name__ == "__main__":
    _run_all()
