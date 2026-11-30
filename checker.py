"""Flipkart pincode delivery checker.

For each pincode it opens a fresh browser context, sets the delivery location
once through the product page's "Select delivery location" drawer (the same
steps a person would take), then visits every product and reads the
"Delivery details" block. One browser, one page at a time, a random pause
between page loads. Images, video and fonts are not downloaded (only the text
is read), and it reads each answer as soon as it appears instead of sleeping.
"""
import json
import os
import random
import re
import socket
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

import db

SCREENS = Path(__file__).parent / "data" / "screens"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
HEADLESS = os.environ.get("PARXEN_HEADED") != "1"
SKIP_TYPES = {"image", "media", "font"}  # not needed to read the delivery text


class PincodeNotFound(Exception):
    pass


class Blocked(Exception):
    pass


class ConnectionLost(Exception):
    pass


NET_RE = re.compile(r"net::ERR_(NAME_NOT_RESOLVED|INTERNET_DISCONNECTED|NETWORK_CHANGED|ADDRESS_UNREACHABLE|"
                    r"CONNECTION_\w+|TIMED_OUT|NETWORK_ACCESS_DENIED|PROXY_CONNECTION_FAILED)")
OFFLINE_WAIT = 10 * 60  # how long a run waits for the internet to come back before it stops


def online(host="www.flipkart.com"):
    """Can this PC reach Flipkart at all (DNS + TCP)? Says nothing about blocks."""
    try:
        socket.create_connection((host, 443), timeout=6).close()
        return True
    except OSError:
        return False


def _net_problem(exc):
    """True when an error came from this PC's connection rather than from Flipkart."""
    return bool(NET_RE.search(str(exc))) or not online()


# ---------------------------------------------------------------- parsing

OOS_RE = re.compile(r"sold out|out of stock|currently unavailable|coming soon", re.I)
NOT_DELIV_RE = re.compile(r"not deliverable[^\n]*", re.I)
BLOCK_RE = re.compile(r"access denied|are you a human|unusual traffic|captcha", re.I)


def parse_product_page(body):
    """Turn the visible page text into a result dict."""
    if BLOCK_RE.search(body[:3000]):
        raise Blocked("Flipkart showed a block / captcha page")

    cut = body.find("Product highlights")
    top = body[:cut] if cut > 0 else body[:6000]
    flat = " ".join(top.split())

    i = top.find("Delivery details")
    dd = ""
    if i >= 0:
        j = top.find("Shop with peace of mind", i)
        dd = top[i:j if j > 0 else i + 600]
    lines = [l.strip() for l in dd.splitlines() if l.strip()]

    res = {"status": "UNKNOWN", "delivery_text": None, "cod": None,
           "seller": None, "price": None, "location_text": None}

    if len(lines) > 1:
        res["location_text"] = lines[1][:200]
    if "Location not set" in dd:
        res["status"] = "ERROR"
        res["delivery_text"] = "Location was not applied"
        return res

    m = NOT_DELIV_RE.search(top)
    if m:
        res["status"] = "NOT_DELIVERABLE"
        res["delivery_text"] = m.group(0).strip()
    elif "Delivery by" in lines:
        k = lines.index("Delivery by")
        res["status"] = "DELIVERABLE"
        res["delivery_text"] = lines[k + 1] if k + 1 < len(lines) else "Delivery by ?"
    elif OOS_RE.search(top):
        res["status"] = "OUT_OF_STOCK"
        res["delivery_text"] = OOS_RE.search(top).group(0)
    else:
        res["delivery_text"] = " | ".join(lines[:6])[:300] or None

    low = flat.lower()
    if "no cash on delivery" in low:
        res["cod"] = 0
    elif "cash on delivery" in low:
        res["cod"] = 1
    sm = re.search(r"Seller:\s*([^\n|]+)", top)
    if sm:
        res["seller"] = sm.group(1).strip()[:80]
    pm = re.search(r"₹\s?([\d,]+)", top)
    if pm:
        res["price"] = pm.group(1)
    return res


AGG_RE = re.compile(r'"aggregateRating"\s*:\s*(\{[^{}]*\})')
RATING_EVERY = 800  # read the product ratings again after this many checks (and after every full run)


def parse_rating(ld_texts):
    """Star rating from the product page's schema.org data (the JSON-LD block in
    the page HTML). Returns (stars, ratings, reviews); (None, 0, 0) when the
    listing has no ratings yet; None when the page carried no product data."""
    product = False
    for s in ld_texts:
        m = AGG_RE.search(s)
        if m:
            a = json.loads(m.group(1))
            return float(a["ratingValue"]), int(a.get("ratingCount") or 0), int(a.get("reviewCount") or 0)
        product |= '"Product"' in s
    return (None, 0, 0) if product else None


# ---------------------------------------------------------------- browser steps

def open_product(page, url):
    resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
    if resp is not None and resp.status in (403, 429):
        raise Blocked(f"HTTP {resp.status} from Flipkart")
    try:
        page.get_by_text("Delivery details").first.wait_for(timeout=20000)
    except PWTimeout:
        pass  # unavailable products may not show the block; parse anyway


def read_answer(page, timeout=10):
    """Poll the page until the delivery block shows a real answer (or give up
    after `timeout` seconds and return whatever it shows then)."""
    deadline, res = time.time() + timeout, None
    while True:
        try:
            res = parse_product_page(page.inner_text("body"))
        except Blocked:
            raise
        except Exception:
            res = None
        if (res and res["status"] not in ("UNKNOWN", "ERROR")) or time.time() >= deadline:
            return res or {"status": "UNKNOWN", "delivery_text": None}
        page.wait_for_timeout(250)


def _open_location_drawer(page):
    """Open the "Select delivery location" drawer and return its search box.

    The link ignores clicks until the page has hydrated, so wait for the page to
    go quiet first (quick, since images are not loaded). Never click the link
    while the drawer is already open: the drawer covers it, and the click would
    time out although the drawer is there."""
    box = page.get_by_placeholder("Search by area, street name, pin code")
    link = page.get_by_text("Select delivery location").first
    try:
        page.wait_for_load_state("networkidle", timeout=6000)
    except PWTimeout:
        pass
    for _ in range(4):
        if box.is_visible():
            return box
        try:
            link.click(timeout=5000)
        except PWTimeout:
            continue
        try:
            box.wait_for(timeout=4000)
            return box
        except PWTimeout:
            pass
    if box.is_visible():
        return box
    raise RuntimeError("Location drawer did not open")


def _search_suggestion(page, box, query, pin, tries=2):
    """Type `query` into the drawer and return the suggestion to click, or None.

    Flipkart lists either "<state> <pin> India" or "<pin>" with a landmark
    underneath ("184101 · near PNB Bank, Kathua"). Both carry the pincode;
    the "… India" entry is preferred when it is there."""
    exact = page.get_by_text(re.compile(rf"\b{pin}\s+India\b"))
    any_pin = page.get_by_text(re.compile(rf"\b{pin}\b"))
    for _ in range(tries):
        try:
            if not box.is_visible():
                box = _open_location_drawer(page)
            box.fill("", timeout=4000)
            box.press_sequentially(query, delay=60, timeout=6000)
        except PWTimeout:
            page.wait_for_timeout(800)
            continue
        try:
            any_pin.first.wait_for(timeout=5000)
        except PWTimeout:
            continue  # the list is sometimes empty on the first try: clear and retype
        page.wait_for_timeout(300)  # let the rest of the list arrive
        return exact.first if exact.count() else any_pin.first
    return None


def set_location(page, pin, city=None):
    """Open the location drawer on the current product page and pick `pin`.

    1. Search the bare pincode and take a suggestion carrying it.
    2. If there is none (Flipkart's map search is patchy for some towns), search
       "<city> <pin>" the same way.
    Then make sure the address Flipkart settled on really has that pincode.
    """
    box = _open_location_drawer(page)
    sug = _search_suggestion(page, box, pin, pin)
    if sug is None and city:
        sug = _search_suggestion(page, box, f"{city} {pin}", pin)
    if sug is None:
        raise PincodeNotFound(f"Flipkart did not suggest pincode {pin}")
    sug.click()
    deliver_to = None
    try:
        panel = page.get_by_text("Deliver To", exact=True).first
        panel.wait_for(timeout=12000)
        deliver_to = " ".join(panel.locator("xpath=..").inner_text().split())[:200]
    except PWTimeout:
        pass
    if deliver_to:
        found = re.findall(r"\b[1-9]\d{5}\b", deliver_to)
        if found and pin not in found:
            raise PincodeNotFound(f"Flipkart placed {pin} at pincode {found[-1]} instead")
    page.get_by_text("Confirm", exact=True).first.click(timeout=15000)
    # back on the product page: read_answer() waits for the block to show the new location
    return deliver_to


# ---------------------------------------------------------------- run

def _save_result(con, run_id, product, pin, res, error=None):
    """Only the latest result per (pincode, product) is kept, whichever run made it,
    except that a failed check (Error / Unclear) never replaces a real answer:
    the earlier answer stays, with its own date, so it is retried in a later batch.
    Returns False when the earlier answer was kept."""
    con.execute("UPDATE runs SET done = done + 1 WHERE id=?", (run_id,))
    if res.get("status", "ERROR") in ("ERROR", "UNKNOWN"):
        old = con.execute("SELECT status FROM results WHERE pincode=? AND product_id=?",
                          (pin, product["id"])).fetchone()
        if old and old["status"] not in ("ERROR", "UNKNOWN"):
            return False
    con.execute("DELETE FROM results WHERE pincode=? AND product_id=?", (pin, product["id"]))
    con.execute(
        "INSERT INTO results(run_id, product_id, product_name, pincode, status, delivery_text, cod, "
        "seller, price, location_text, error, checked_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, product["id"], product["name"], pin, res.get("status", "ERROR"),
         res.get("delivery_text"), res.get("cod"), res.get("seller"), res.get("price"),
         res.get("location_text"), error, db.now()))
    return True


def _stop_requested(run_id):
    with db.connect() as con:
        return con.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()["status"] == "stopping"


from snapshot import PIN_ORDER  # noqa: E402  (same pincode order everywhere)


def full_plan():
    """Every active pincode × every active product."""
    with db.connect() as con:
        products = [dict(r) for r in con.execute("SELECT * FROM products WHERE active=1 ORDER BY id")]
        pins = [r["pincode"] for r in con.execute(f"SELECT pincode FROM pincodes WHERE active=1 {PIN_ORDER}")]
    return [(pin, products) for pin in pins]


def covers_everything(plan):
    """True when `plan` checks every active pincode x product (a full run)."""
    everything = sum(len(q) for _, q in full_plan())
    return everything > 0 and sum(len(q) for _, q in plan) >= everything


def plan_for(pairs, keep_order=False):
    """Group [(pincode, product_id), …] by pincode, in the usual pincode order,
    or in the order given when `keep_order` (a batch is already sorted by need:
    never-checked first, then oldest). Products deleted in the meantime are skipped."""
    with db.connect() as con:
        prods = {r["id"]: dict(r) for r in con.execute("SELECT * FROM products")}
        order = {r["pincode"]: i for i, r in enumerate(con.execute(f"SELECT pincode FROM pincodes {PIN_ORDER}"))}
    grouped = {}
    for pin, pid in dict.fromkeys(pairs):
        if pid in prods:
            grouped.setdefault(pin, []).append(prods[pid])
    if keep_order:
        return list(grouped.items())
    return sorted(grouped.items(), key=lambda kv: order.get(kv[0], 10 ** 6))


def create_run(trigger, plan=None, message=None):
    """Log a new job. `plan` defaults to the full grid."""
    plan = plan if plan is not None else full_plan()
    total = sum(len(products) for _, products in plan)
    with db.connect() as con:
        cur = con.execute("INSERT INTO runs(started_at, status, trigger, total, message) VALUES (?,?,?,?,?)",
                          (db.now(), "running", trigger, total, message))
        return cur.lastrowid, plan


def _check_pin(browser, run_id, pin, products, city, dmin, dmax, log, saved):
    """Set `pin` once, then read every product. Appends each saved product id to
    `saved`. Raises ConnectionLost (before saving anything for the failing step)
    when the internet drops, so the caller can wait and resume."""
    ctx = browser.new_context(viewport={"width": 1400, "height": 900}, locale="en-IN", user_agent=UA)
    ctx.route("**/*", lambda r: r.abort() if r.request.resource_type in SKIP_TYPES else r.continue_())
    page = ctx.new_page()
    try:
        # 1) set the pincode once, on the first product page (3 attempts)
        pin_error, on_page = None, None
        for attempt in range(3):
            try:
                open_product(page, products[0]["url"])
                set_location(page, pin, city)
                on_page, pin_error = products[0]["id"], None
                break
            except PincodeNotFound as e:
                pin_error = str(e)
                # "placed at another pincode" is Flipkart's map answer and will not
                # change on a retry; "did not suggest" gets one more full try
                if attempt >= 1 or "instead" in pin_error:
                    break
            except Blocked:
                raise
            except Exception as e:
                if _net_problem(e):
                    raise ConnectionLost(str(e).splitlines()[0][:150])
                pin_error = f"Could not set location: {type(e).__name__}: {str(e).splitlines()[0][:150]}"
                log(f"[run {run_id}] {pin}: location attempt {attempt + 1} failed")
        if pin_error:
            try:
                page.screenshot(path=str(SCREENS / f"run{run_id}_{pin}_location.png"))
            except Exception:
                pass
        # 2) read every product with that location
        for prod in products:
            res, err = {"status": "ERROR"}, None
            if pin_error:
                res, err = {"status": "ERROR", "delivery_text": pin_error}, pin_error
            else:
                try:
                    if on_page != prod["id"]:
                        open_product(page, prod["url"])
                    on_page = None
                    res = read_answer(page)
                except Blocked:
                    raise
                except Exception as e:  # keep going with the next product
                    if _net_problem(e):
                        raise ConnectionLost(str(e).splitlines()[0][:150])
                    err = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
                    res = {"status": "ERROR", "delivery_text": "Check failed"}
                if res["status"] in ("ERROR", "UNKNOWN"):
                    try:
                        page.screenshot(path=str(SCREENS / f"run{run_id}_{pin}_{prod['id']}.png"))
                    except Exception:
                        pass
            with db.connect() as con:
                kept = not _save_result(con, run_id, prod, pin, res, err)
            saved.append(prod["id"])
            log(f"[run {run_id}] {pin} · {prod['name']}: {res['status']} {res.get('delivery_text') or ''}"
                + (" (earlier answer kept)" if kept else ""))
            if not pin_error:
                time.sleep(random.uniform(dmin, dmax))
    finally:
        ctx.close()


def refresh_ratings(browser=None, log=print):
    """Open each active product once and save its star rating and counts.
    Ratings don't depend on the pincode, so no location is set. Returns
    (products updated, products total)."""
    with db.connect() as con:
        prods = [dict(r) for r in con.execute("SELECT id, name, url FROM products WHERE active=1 ORDER BY id")]

    def work(b):
        ctx = b.new_context(viewport={"width": 1400, "height": 900}, locale="en-IN", user_agent=UA)
        ctx.route("**/*", lambda r: r.abort() if r.request.resource_type in SKIP_TYPES else r.continue_())
        page, n = ctx.new_page(), 0
        try:
            for prod in prods:
                try:
                    open_product(page, prod["url"])
                    r = parse_rating(page.locator('script[type="application/ld+json"]').all_text_contents())
                except Blocked:
                    raise
                except Exception as e:
                    if _net_problem(e):
                        raise ConnectionLost(str(e).splitlines()[0][:150])
                    log(f"[ratings] {prod['name']}: could not read ({type(e).__name__})")
                    continue
                if r is None:
                    log(f"[ratings] {prod['name']}: no product data on the page, earlier rating kept")
                    continue
                at = db.now()
                with db.connect() as con:
                    con.execute("UPDATE products SET rating=?, ratings_count=?, reviews_count=?, rating_at=? "
                                "WHERE id=?", (*r, at, prod["id"]))
                    con.execute("INSERT INTO rating_history(product_id, stars, ratings, reviews, read_at) "
                                "VALUES (?,?,?,?,?)", (prod["id"], *r, at))
                n += 1
                log(f"[ratings] {prod['name']}: " + (f"{r[0]}★ {r[1]} ratings, {r[2]} reviews" if r[0] else "no ratings yet"))
                time.sleep(random.uniform(0.8, 2))
        finally:
            ctx.close()
        return n

    if browser is not None:
        n = work(browser)
    else:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=HEADLESS)
            try:
                n = work(b)
            finally:
                b.close()
    msg = f"Ratings read for {n} of {len(prods)} products."
    db.set_settings({"last_rating_at": db.now(), "last_rating_msg": msg,
                     **({"checks_since_rating": 0} if n else {})})
    return n, len(prods)


def _add_checks(n):
    """Count checks towards the next rating refresh; True when one is due."""
    total = int(db.get_settings().get("checks_since_rating") or 0) + n
    db.set_settings({"checks_since_rating": total})
    return total >= RATING_EVERY


def _ratings_step(browser, run_id, log):
    """Refresh ratings in the middle of a run; a problem here never fails the run."""
    try:
        n, total = refresh_ratings(browser, log)
        log(f"[run {run_id}] ratings refreshed ({n}/{total})")
    except Blocked:
        raise
    except Exception as e:  # incl. ConnectionLost: the count stays, so it is tried again later
        log(f"[run {run_id}] ratings refresh skipped: {type(e).__name__}: {str(e)[:150]}")


def _wait_online(run_id, log, limit=OFFLINE_WAIT):
    """Wait up to `limit` seconds for the connection to come back (or a stop)."""
    log(f"[run {run_id}] connection lost: waiting up to {limit // 60} min for it to come back")
    deadline = time.time() + limit
    while time.time() < deadline:
        if _stop_requested(run_id):
            return False
        time.sleep(15)
        if online():
            log(f"[run {run_id}] connection is back, carrying on")
            time.sleep(5)
            return True
    return False


def execute_run(run_id, plan=None, log=print):
    """Check every (pincode, products) group in `plan` (default: everything active).

    If the internet drops, the run waits (up to OFFLINE_WAIT) and then resumes at
    the pincode it was on. If it does not come back, the run stops there; nothing
    after that point is touched or marked as an error."""
    plan = plan if plan is not None else full_plan()
    with db.connect() as con:
        cities = {r["pincode"]: r["label"] for r in con.execute("SELECT pincode, label FROM pincodes")}
    settings = db.get_settings()
    dmin, dmax = float(settings.get("min_delay", 0.8)), float(settings.get("max_delay", 2))
    SCREENS.mkdir(parents=True, exist_ok=True)

    status, message = "done", None
    queue = [(pin, list(products)) for pin, products in plan if products]
    # a full run covers every active pincode x product; it ends with a rating refresh
    full = covers_everything(queue)
    rated_at = None  # queue index of the last rating refresh in this run
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=HEADLESS)
            i = 0
            while i < len(queue):
                pin, products = queue[i]
                if _stop_requested(run_id):
                    status, message = "stopped", "Stopped by user"
                    break
                saved = []
                try:
                    _check_pin(browser, run_id, pin, products, cities.get(pin), dmin, dmax, log, saved)
                except ConnectionLost as e:
                    _add_checks(len(saved))
                    left = [q for q in products if q["id"] not in saved]
                    if _stop_requested(run_id):
                        continue  # the stop check at the top ends the run
                    if not _wait_online(run_id, log):
                        if not _stop_requested(run_id):
                            n_left = len(left) + sum(len(q) for _, q in queue[i + 1:])
                            status, message = "failed", (
                                f"Internet connection lost at pincode {pin} ({e}). "
                                f"{n_left} checks were not done; earlier results are untouched. "
                                "Start the batch again once you are back online.")
                        else:
                            status, message = "stopped", "Stopped by user"
                        break
                    if left:
                        queue[i] = (pin, left)  # resume this pincode with the products not yet saved
                        continue
                    i += 1
                    continue
                if _add_checks(len(saved)) and not _stop_requested(run_id):
                    _ratings_step(browser, run_id, log)
                    rated_at = i
                i += 1
            if status == "done" and full and rated_at != len(queue) - 1:
                _ratings_step(browser, run_id, log)
            browser.close()
    except Blocked as e:
        status, message = "failed", f"Blocked: {e}. Try again later or slow down."
    except Exception as e:
        status, message = "failed", f"{type(e).__name__}: {e}"
    with db.connect() as con:
        if status == "done":
            old = con.execute("SELECT message FROM runs WHERE id=?", (run_id,)).fetchone()["message"]
            message = old  # keep the job description ("Re-check: Jaipur …")
        con.execute("UPDATE runs SET status=?, finished_at=?, message=? WHERE id=?",
                    (status, db.now(), message, run_id))
    db.prune()
    log(f"[run {run_id}] finished: {status} {message or ''}")
    return status
