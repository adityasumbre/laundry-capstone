"""Page registry — maps page keys to builder functions."""
import customtkinter as ctk


def build_page(app, page):
    parent = app.content
    if page == "dashboard":
        from pages import dashboard
        return dashboard.build(app, parent)
    if page == "customers":
        from pages import customers
        return customers.build(app, parent)
    if page == "customer-detail":
        from pages import customers
        return customers.build_detail(app, parent, app.ctx.get("customer_id"))
    if page == "hotels":
        from pages import hotels
        return hotels.build(app, parent)
    if page == "hotel-routes":
        from pages import hotels
        return hotels.build_routes(app, parent)
    if page in ("regular-billing", "hotel-billing"):
        from pages import billing
        return billing.build(app, parent, "Regular" if page == "regular-billing" else "Hotel")
    if page == "all-bills":
        from pages import bills
        return bills.build(app, parent)
    # "cloth-tracking" / "pending-clothes" are the names used by the page title
    # and the smoke test; without them navigate() silently fell back to the
    # Dashboard instead of opening Cloth Tracking.
    if page in ("clothes", "cloth-tracking", "pending-clothes"):
        from pages import clothes
        return clothes.build(app, parent)
    if page == "bill-details":
        from pages import bills
        return bills.build_detail(app, parent, app.ctx.get("bill_id"))
    if page == "payments":
        from pages import payments
        return payments.build(app, parent)
    if page == "pending-bills":
        from pages import payments
        return payments.build_pending(app, parent)
    if page == "expenses":
        from pages import expenses
        return expenses.build(app, parent)
    if page == "workers":
        from pages import staff
        return staff.build_workers(app, parent)
    if page == "attendance":
        from pages import staff
        return staff.build_attendance(app, parent)
    if page == "salary":
        from pages import staff
        return staff.build_salary(app, parent)
    if page == "salary-details":
        from pages import staff
        return staff.build_salary_detail(app, parent, app.ctx.get("worker_id"),
                                         app.ctx.get("month"))
    if page == "reports":
        from pages import reports
        return reports.build(app, parent)
    if page == "items":
        from pages import catalog
        return catalog.build(app, parent)
    if page == "settings":
        from pages import settings
        return settings.build(app, parent)
    from pages import dashboard
    return dashboard.build(app, parent)
