"""The latest result for every active product × active pincode.

Used by the local admin app (Overview, Excel export) and by publish.py, which
writes the same data out for the read-only hosted site.
"""
import io
import json

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

import db

STATUS_LABEL = {
    "DELIVERABLE": "Deliverable",
    "NOT_DELIVERABLE": "Not deliverable",
    "OUT_OF_STOCK": "Out of stock",
    "UNKNOWN": "Unclear",
    "ERROR": "Error",
}
PIN_ORDER = "ORDER BY is_metro DESC, is_capital DESC, state COLLATE NOCASE, label COLLATE NOCASE, pincode"


def pct(n, d):
    return round(100 * n / d) if d else 0


def build():
    """Everything the coverage views need, computed from the latest results."""
    with db.connect() as con:
        prod_rows = [dict(r) for r in con.execute("SELECT * FROM products WHERE active=1 ORDER BY id")]
        products = [(r["id"], r["name"], r["url"]) for r in prod_rows]
        # star rating per product: None until it has been read once
        ratings = {r["id"]: ({"stars": r["rating"], "ratings": r["ratings_count"] or 0,
                              "reviews": r["reviews_count"] or 0, "at": r["rating_at"],
                              "dist": json.loads(r["star_dist"]) if r.get("star_dist") else None,
                              "reviews_read": r.get("reviews_read_count")}
                             if r.get("rating_at") else None) for r in prod_rows}
        # saved reviews, newest first; variants of one listing share theirs, so each
        # review appears once with every product it belongs to
        reviews = {}
        for r in con.execute("SELECT * FROM reviews WHERE product_id IN (SELECT id FROM products WHERE active=1) "
                             "ORDER BY posted DESC, first_seen DESC, id"):
            x = reviews.get(r["fp"])
            if x:
                x["products"].append(r["product_id"])
                continue
            reviews[r["fp"]] = {"fp": r["fp"], "products": [r["product_id"]], "stars": r["stars"],
                                "title": r["title"], "body": r["body"], "variant": r["variant"], "place": r["place"],
                                "helpful": r["helpful"], "posted": r["posted"], "approx": bool(r["posted_approx"]),
                                "age": r["age_text"], "seen": r["first_seen"]}
        # rating history, one point per product per day: the last reading of that day
        rating_days = {}
        for r in con.execute(
                "SELECT product_id, day, stars, ratings, reviews, read_at FROM ("
                " SELECT *, substr(read_at, 1, 10) AS day, ROW_NUMBER() OVER ("
                "  PARTITION BY product_id, substr(read_at, 1, 10) ORDER BY read_at DESC, id DESC) AS k"
                " FROM rating_history) WHERE k = 1 ORDER BY product_id, day"):
            rating_days.setdefault(r["product_id"], []).append(
                (r["day"], r["stars"], r["ratings"], r["reviews"], r["read_at"]))
        pin_rows = [dict(r) for r in con.execute(f"SELECT * FROM pincodes WHERE active=1 {PIN_ORDER}")]
        rows = [dict(r) for r in con.execute("SELECT * FROM results")]
    pids = {p for p, _, _ in products}
    pins = [r["pincode"] for r in pin_rows]
    pinset = set(pins)
    rows = [r for r in rows if r["product_id"] in pids and r["pincode"] in pinset]
    cells = {(r["pincode"], r["product_id"]): r for r in rows}
    pin_info = {r["pincode"]: {"city": r["label"] or "", "state": r["state"] or "",
                               "metro": bool(r["is_metro"]), "capital": bool(r["is_capital"]),
                               "district": bool(r["is_district"])} for r in pin_rows}

    counts = {k: 0 for k in STATUS_LABEL}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    checked, ok = len(rows), counts["DELIVERABLE"]
    is_ok = lambda p, q: cells.get((p, q), {}).get("status") == "DELIVERABLE"
    row_ok = {p: sum(1 for q, _, _ in products if is_ok(p, q)) for p in pins}
    col_ok = {q: sum(1 for p in pins if is_ok(p, q)) for q, _, _ in products}
    col_checked = {q: sum(1 for p in pins if (p, q) in cells) for q, _, _ in products}
    by_product = sorted(
        [{"id": q, "name": n, "ok": col_ok[q], "n": col_checked[q], "pct": pct(col_ok[q], col_checked[q])}
         for q, n, _ in products], key=lambda x: (-x["pct"], x["name"]))
    stamps = sorted(r["checked_at"] for r in rows)
    kpi = {
        "coverage": pct(ok, checked), "ok": ok, "checked": checked,
        "full_pins": sum(1 for p in pins if products and row_ok[p] == len(products)),
        "zero_pins": sum(1 for p in pins if row_ok[p] == 0 and any((p, q) in cells for q, _, _ in products)),
        "n_pins": len(pins), "n_products": len(products),
        "full_products": sum(1 for x in by_product if x["n"] and x["ok"] == x["n"]),
        "issues": counts["ERROR"] + counts["UNKNOWN"], "oos": counts["OUT_OF_STOCK"],
        "missing": len(pins) * len(products) - checked,
        "newest": stamps[-1] if stamps else None, "oldest": stamps[0] if stamps else None,
        "fresh_pins": sum(1 for p in pins if products and all(
            (p, q) in cells and cells[(p, q)]["checked_at"] >= _days_ago(7) for q, _, _ in products)),
    }
    return {"products": [(q, n) for q, n, _ in products], "urls": {q: u for q, _, u in products},
            "ratings": ratings, "reviews": list(reviews.values()), "rating_days": {q: rating_days.get(q, []) for q in pids}, "pins": pins, "pin_info": pin_info, "cells": cells, "counts": counts,
            "row_ok": row_ok, "col_ok": col_ok, "rows": rows, "by_product": by_product, "kpi": kpi}


def _days_ago(n):
    from datetime import datetime, timedelta
    return (datetime.now() - timedelta(days=n)).strftime("%Y-%m-%d %H:%M:%S")


def next_batch(n):
    """The `n` active pincodes most in need of a check: never-checked cells first,
    then the oldest results. Returns [(pincode, product_id), ...] for every active product."""
    data = build()
    pids = [q for q, _ in data["products"]]
    if not pids:
        return [], 0
    order = {p: i for i, p in enumerate(data["pins"])}

    def staleness(p):
        stamps = [data["cells"][(p, q)]["checked_at"] for q in pids if (p, q) in data["cells"]]
        missing = len(stamps) < len(pids)
        return (0 if missing else 1, min(stamps) if stamps else "", order[p])
    pins = sorted(data["pins"], key=staleness)[:max(1, int(n))]
    return [(p, q) for p in pins for q in pids], len(pins)


def workbook_bytes(data):
    wb = Workbook()
    ws = wb.active
    ws.title = "Coverage"
    fills = {"DELIVERABLE": "D9F2E1", "NOT_DELIVERABLE": "FBE0E0", "OUT_OF_STOCK": "FDF0D0",
             "UNKNOWN": "ECEEF2", "ERROR": "ECEEF2"}
    ws.append(["Pincode", "City", "State", "Type"] + [n for _, n in data["products"]] + ["Deliverable"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1E293B")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[1].height = 42
    for pin in data["pins"]:
        info = data["pin_info"][pin]
        kind = " & ".join(k for k, v in (("Metro", info["metro"]), ("State capital", info["capital"]),
                                         ("District", info["district"])) if v) or "Other"
        line = [pin, info["city"], info["state"], kind]
        for pid, _ in data["products"]:
            cell = data["cells"].get((pin, pid))
            if not cell:
                line.append("Not checked")
            elif cell["status"] == "DELIVERABLE":
                line.append(cell["delivery_text"] or "Yes")
            else:
                line.append(STATUS_LABEL.get(cell["status"], cell["status"]))
        line.append(f'{data["row_ok"][pin]}/{len(data["products"])}')
        ws.append(line)
        for j, (pid, _) in enumerate(data["products"]):
            cell = data["cells"].get((pin, pid))
            if cell:
                ws.cell(ws.max_row, 5 + j).fill = PatternFill("solid", fgColor=fills.get(cell["status"], "FFFFFF"))
    for col, w in zip("ABCD", (10, 18, 20, 16)):
        ws.column_dimensions[col].width = w
    for j in range(len(data["products"]) + 1):
        ws.column_dimensions[ws.cell(1, 5 + j).column_letter].width = 18
    ws.freeze_panes = "E2"

    ws3 = wb.create_sheet("By product")
    ws3.append(["Product", "Deliverable pincodes", "Checked", "Coverage %"])
    for c in ws3[1]:
        c.font = Font(bold=True)
    for x in data["by_product"]:
        ws3.append([x["name"], x["ok"], x["n"], x["pct"]])
    ws3.column_dimensions["A"].width = 40

    ws2 = wb.create_sheet("Details")
    cols = [("pincode", "Pincode"), ("product_name", "Product"), ("status", "Status"),
            ("delivery_text", "Delivery"), ("cod", "COD"), ("seller", "Seller"), ("price", "Price (₹)"),
            ("location_text", "Flipkart location"), ("checked_at", "Checked at")]
    ws2.append([h for _, h in cols])
    for c in ws2[1]:
        c.font = Font(bold=True)
    for r in sorted(data["rows"], key=lambda r: (data["pins"].index(r["pincode"]), r["product_id"])):
        ws2.append([{1: "Yes", 0: "No"}.get(r["cod"], "") if k == "cod"
                    else STATUS_LABEL.get(r[k], r[k]) if k == "status" else r[k] for k, _ in cols])
    for col, w in zip("ABCDEFGHI", (10, 36, 16, 22, 6, 14, 10, 40, 19)):
        ws2.column_dimensions[col].width = w

    ws4 = wb.create_sheet("Ratings history")
    ws4.append(["Date", "Product", "Stars", "Ratings", "Reviews", "New ratings", "New reviews", "Read at"])
    for c in ws4[1]:
        c.font = Font(bold=True)
    names = dict(data["products"])
    for q, _ in data["products"]:
        prev = None
        for day, stars, ratings, reviews, at in data["rating_days"].get(q, []):
            ws4.append([day, names[q], stars, ratings, reviews,
                        ratings - prev[2] if prev else None, reviews - prev[3] if prev else None, at])
            prev = (day, stars, ratings, reviews)
    for col, w in zip("ABCDEFGH", (12, 40, 7, 10, 10, 12, 12, 19)):
        ws4.column_dimensions[col].width = w
    ws4.freeze_panes = "C2"

    ws5 = wb.create_sheet("Reviews")
    ws5.append(["First seen", "Posted (about)", "Product", "Stars", "Title", "Review", "Variant", "City", "Helpful"])
    for c in ws5[1]:
        c.font = Font(bold=True)
    for r in data["reviews"]:
        ws5.append([r["seen"], (("~" if r["approx"] else "") + (r["posted"] or "")) or r["age"],
                    ", ".join(names.get(q, "") for q in r["products"]), r["stars"], r["title"], r["body"],
                    r["variant"], r["place"], r["helpful"]])
    for col, w in zip("ABCDEFGHI", (19, 14, 40, 7, 26, 70, 34, 18, 9)):
        ws5.column_dimensions[col].width = w
    ws5.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
