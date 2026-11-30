"""SQLite storage for products, pincodes, runs and results."""
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "parxen.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    pid TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pincodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pincode TEXT NOT NULL UNIQUE,
    label TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,          -- running / done / stopped / failed
    trigger TEXT NOT NULL,         -- manual / schedule / cli
    total INTEGER NOT NULL DEFAULT 0,
    done INTEGER NOT NULL DEFAULT 0,
    message TEXT
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL,
    product_name TEXT NOT NULL,
    pincode TEXT NOT NULL,
    status TEXT NOT NULL,          -- DELIVERABLE / NOT_DELIVERABLE / OUT_OF_STOCK / UNKNOWN / ERROR / BLOCKED
    delivery_text TEXT,
    cod INTEGER,
    seller TEXT,
    price TEXT,
    location_text TEXT,
    error TEXT,
    checked_at TEXT NOT NULL
);
-- One row per product each time its Flipkart rating is read (every rating
-- refresh, so several a day). Kept in full here; the hosted site gets one
-- point per product per day, the last reading of that day.
CREATE TABLE IF NOT EXISTS rating_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    stars REAL,                    -- NULL while the listing has no ratings
    ratings INTEGER NOT NULL DEFAULT 0,
    reviews INTEGER NOT NULL DEFAULT 0,
    read_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rating_history ON rating_history(product_id, read_at);
-- Customer reviews from each listing's reviews page (newest first), added as they
-- appear. fp is a fingerprint of the review; the reviewer's name is not stored.
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    fp TEXT NOT NULL,
    stars INTEGER,
    title TEXT,
    body TEXT,
    variant TEXT,                  -- "Capacity 20000 mAh • Color Black"
    place TEXT,                    -- reviewer's city as Flipkart shows it
    helpful INTEGER NOT NULL DEFAULT 0,
    posted TEXT,                   -- YYYY-MM-DD worked out from Flipkart's "3 days ago"
    posted_approx INTEGER NOT NULL DEFAULT 0,  -- 1 when Flipkart only said weeks/months/years
    age_text TEXT,
    first_seen TEXT NOT NULL,
    UNIQUE(product_id, fp)
);
CREATE INDEX IF NOT EXISTS ix_results_run ON results(run_id);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

DEFAULT_SETTINGS = {
    "schedule": "off",        # off / daily / weekly
    "schedule_time": "06:00",  # HH:MM, local time
    "schedule_weekday": "0",   # 0=Monday … 6=Sunday (weekly only)
    "last_scheduled_run": "",
    "min_delay": "0.8",        # seconds between product page loads
    "max_delay": "2",
    "schedule_scope": "full",  # full = whole grid each time; batch = the N stalest pincodes
    "batch_size": "100",       # pincodes per batch (about 1.5 min each with 8 products)
    "publish_mode": "off",     # off / git / vercel — how the read-only site gets updated
    "auto_publish": "1",       # publish after every check finishes
    "last_publish_at": "",
    "last_publish_msg": "",
    "checks_since_rating": "0",  # checks done since product ratings were last read
    "last_rating_at": "",
    "last_rating_msg": "",
    "last_reviews_at": "",          # last "Fetch new reviews"
    "last_reviews_msg": "",
    "checks_since_push": "0",  # checks done since the hosted site was last pushed
}

# Parxen listings found on Flipkart on 2026-11-20 (edit freely in the app).
SEED_PRODUCTS = [
    ("Parxen 10000 mAh 22.5W", "https://www.flipkart.com/parxen-10000-mah-22-5-w-power-bank/p/itm3bf04885ffa60?pid=PWBHS3WM9BSRSGGC&lid=LSTPWBHS3WM9BSRSGGCHYAGKW&marketplace=FLIPKART"),
    ("Parxen 10000 mAh 22.5W Slim", "https://www.flipkart.com/parxen-10000-mah-22-5-w-slim-power-bank/p/itm403001f622b4f?pid=PWBHP3UUHHZSRSGF&lid=LSTPWBHP3UUHHZSRSGFN0C5OD&marketplace=FLIPKART"),
    ("Parxen 20000 mAh 22.5W (A)", "https://www.flipkart.com/parxen-20000-mah-22-5-w-power-bank/p/itm94352e6bb4eff?pid=PWBHS3WM4VDMCWPJ&lid=LSTPWBHS3WM4VDMCWPJEELPTY&marketplace=FLIPKART"),
    ("Parxen 20000 mAh 22.5W (B)", "https://www.flipkart.com/parxen-20000-mah-22-5-w-power-bank/p/itmcaaca8b6662d6?pid=PWBHS3WM9MYFTABU&lid=LSTPWBHS3WM9MYFTABU7DTFO3&marketplace=FLIPKART"),
    ("Parxen 20000 mAh 22.5W (C)", "https://www.flipkart.com/parxen-20000-mah-22-5-w-power-bank/p/itmdd186a17682a6?pid=PWBHP3UURR2HZHWE&lid=LSTPWBHP3UURR2HZHWECKXYZP&marketplace=FLIPKART"),
    ("Parxen 20000 mAh 65W", "https://www.flipkart.com/parxen-20000-mah-65-w-power-bank/p/itmcad628d631d5c?pid=PWBHS3WMHNHN8Y3N&lid=LSTPWBHS3WMHNHN8Y3NT9VUNU&marketplace=FLIPKART"),
    ("Parxen 10000 mAh 20W Wireless MagSafe", "https://www.flipkart.com/parxen-10000-mah-20-w-wired-wireless-magsafe-compact-pocket-size-power-bank/p/itm904ffd233a57a?pid=PWBHP3UUUYEFXJHZ&marketplace=FLIPKART"),
    ("Parxen 27000 mAh 22.5W","https://www.flipkart.com/parxen-27000-mah-22-5-w-power-bank/p/itm24433951d498f?pid=PWBHS3WMBKSPZKYY&lid=LSTPWBHS3WMBKSPZKYYTPJQWA&marketplace=FLIPKART"),
]

# (pincode, city, state, is_metro, is_capital) — central post-office pincodes,
# checked against India Post on 2026-11-20.
SEED_PINCODES = [
    # Major metros
    ("110001", "New Delhi", "Delhi", 1, 0),
    ("400001", "Mumbai", "Maharashtra", 1, 1),
    ("700001", "Kolkata", "West Bengal", 1, 1),
    ("600001", "Chennai", "Tamil Nadu", 1, 1),
    ("560001", "Bengaluru", "Karnataka", 1, 1),
    ("500001", "Hyderabad", "Telangana", 1, 1),
    ("380001", "Ahmedabad", "Gujarat", 1, 0),
    ("411001", "Pune", "Maharashtra", 1, 0),
    # State capitals
    ("522237", "Amaravati", "Andhra Pradesh", 0, 1),
    ("791111", "Itanagar", "Arunachal Pradesh", 0, 1),
    ("781006", "Dispur", "Assam", 0, 1),
    ("800001", "Patna", "Bihar", 0, 1),
    ("492001", "Raipur", "Chhattisgarh", 0, 1),
    ("403001", "Panaji", "Goa", 0, 1),
    ("382010", "Gandhinagar", "Gujarat", 0, 1),
    ("160017", "Chandigarh", "Punjab & Haryana", 0, 1),
    ("171001", "Shimla", "Himachal Pradesh", 0, 1),
    ("834001", "Ranchi", "Jharkhand", 0, 1),
    ("695001", "Thiruvananthapuram", "Kerala", 0, 1),
    ("462001", "Bhopal", "Madhya Pradesh", 0, 1),
    ("795001", "Imphal", "Manipur", 0, 1),
    ("793001", "Shillong", "Meghalaya", 0, 1),
    ("796001", "Aizawl", "Mizoram", 0, 1),
    ("797001", "Kohima", "Nagaland", 0, 1),
    ("751001", "Bhubaneswar", "Odisha", 0, 1),
    ("302001", "Jaipur", "Rajasthan", 0, 1),
    ("737101", "Gangtok", "Sikkim", 0, 1),
    ("799001", "Agartala", "Tripura", 0, 1),
    ("226001", "Lucknow", "Uttar Pradesh", 0, 1),
    ("248001", "Dehradun", "Uttarakhand", 0, 1),
]
SEED_VERSION = 2


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_db(seed=True):
    with connect() as con:
        con.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
        if seed and con.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            for name, url in SEED_PRODUCTS:
                con.execute("INSERT INTO products(name, url, pid, created_at) VALUES (?,?,?,?)",
                            (name, url, extract_pid(url), now()))
        # v2 columns on pincodes (older databases don't have them yet)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(pincodes)")}
        for col, ddl in (("state", "TEXT"), ("is_metro", "INTEGER NOT NULL DEFAULT 0"),
                         ("is_capital", "INTEGER NOT NULL DEFAULT 0"), ("district", "TEXT"),
                         ("is_district", "INTEGER NOT NULL DEFAULT 0")):
            if col not in cols:
                con.execute(f"ALTER TABLE pincodes ADD COLUMN {col} {ddl}")
        # Flipkart rating per product (read from the product page; see checker.refresh_ratings)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(products)")}
        for col, ddl in (("rating", "REAL"), ("ratings_count", "INTEGER"),
                         ("reviews_count", "INTEGER"), ("rating_at", "TEXT"),
                         ("star_dist", "TEXT"),            # JSON [1★, 2★, 3★, 4★, 5★] counts
                         ("reviews_read_count", "INTEGER"),  # Flipkart's review count when reviews were last read
                         ("reviews_read_at", "TEXT")):
            if col not in cols:
                con.execute(f"ALTER TABLE products ADD COLUMN {col} {ddl}")
        # Rating history starts from the rating already on each product, so the
        # first chart has a starting point instead of waiting for the next read.
        if not con.execute("SELECT 1 FROM rating_history LIMIT 1").fetchone():
            con.execute("INSERT INTO rating_history(product_id, stars, ratings, reviews, read_at) "
                        "SELECT id, rating, COALESCE(ratings_count, 0), COALESCE(reviews_count, 0), rating_at "
                        "FROM products WHERE rating_at IS NOT NULL AND rating_at != ''")
        # Add / refresh the built-in city list once per seed version, so pincodes a
        # user removes later don't come back on every start.
        have = int(con.execute("SELECT value FROM settings WHERE key='seed_version'").fetchone()[0] or 0) \
            if con.execute("SELECT 1 FROM settings WHERE key='seed_version'").fetchone() else 0
        if seed and have < SEED_VERSION:
            for pin, city, state, metro, capital in SEED_PINCODES:
                con.execute(
                    "INSERT INTO pincodes(pincode, label, state, is_metro, is_capital, created_at) "
                    "VALUES (?,?,?,?,?,?) ON CONFLICT(pincode) DO UPDATE SET "
                    "label=excluded.label, state=excluded.state, is_metro=excluded.is_metro, "
                    "is_capital=excluded.is_capital",
                    (pin, city, state, metro, capital, now()))
            con.execute("INSERT INTO settings(key, value) VALUES ('seed_version', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SEED_VERSION),))
        # Latest-only: keep just the newest result per (pincode, product).
        con.execute("DELETE FROM results WHERE id NOT IN "
                    "(SELECT MAX(id) FROM results GROUP BY pincode, product_id)")
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_results_cell ON results(pincode, product_id)")
        # A run left "running" means the app was closed mid-run.
        con.execute("UPDATE runs SET status='stopped', message='App was closed during the run' "
                    "WHERE status='running'")
        # A brand-new database on a freshly cloned PC: carry on from the published
        # snapshot instead of starting empty (and then pushing an empty grid).
        if seed and not con.execute("SELECT 1 FROM runs LIMIT 1").fetchone() and PUBLISHED.exists():
            n = _import_published(con)
            print(f"New database: loaded {n} results from the published snapshot ({PUBLISHED.name})")


PUBLISHED = Path(__file__).parent / "site" / "data" / "latest.json"


def _import_published(con):
    """Load the pincode list, latest result per cell and product ratings from
    site/data/latest.json (the file the hosted site shows). Returns the result count."""
    import json
    d = json.loads(PUBLISHED.read_text(encoding="utf-8"))
    prods = d.get("products", [])
    if prods:  # same products under the same ids, so the columns keep their order
        con.execute("DELETE FROM products")
    for p in prods:
        r = p.get("rating") or {}
        con.execute("INSERT INTO products(id, name, url, pid, created_at, rating, ratings_count, reviews_count, "
                    "rating_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (p["id"], p["name"], p["url"], extract_pid(p["url"]), now(), r.get("stars"),
                     r.get("ratings"), r.get("reviews"), r.get("at")))
    # Daily rating history (one reading per product per day) carries over too.
    known = {str(p["id"]) for p in prods}
    hist = [(int(q), s, r, v, at) for q, pts in (d.get("rating_history") or {}).items() if q in known
            for _, s, r, v, at in pts]
    if hist:
        con.execute("DELETE FROM rating_history")
        con.executemany("INSERT INTO rating_history(product_id, stars, ratings, reviews, read_at) "
                        "VALUES (?,?,?,?,?)", hist)
    # Saved reviews and the star breakdown, so the next read only adds new ones.
    revs = d.get("reviews") or []
    for rv in revs:
        for q in rv.get("products", []):
            if str(q) in known:
                con.execute("INSERT OR IGNORE INTO reviews(product_id, fp, stars, title, body, variant, place, "
                            "helpful, posted, posted_approx, age_text, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (q, rv["fp"], rv.get("stars"), rv.get("title"), rv.get("body"), rv.get("variant"),
                             rv.get("place"), rv.get("helpful") or 0, rv.get("posted"), int(bool(rv.get("approx"))),
                             rv.get("age"), rv.get("seen") or now()))
    for p in prods:
        r = p.get("rating") or {}
        if r.get("dist") or r.get("reviews_read") is not None:
            con.execute("UPDATE products SET star_dist=?, reviews_read_count=? WHERE id=?",
                        (json.dumps(r["dist"]) if r.get("dist") else None, r.get("reviews_read"), p["id"]))
    for name, url in SEED_PRODUCTS:  # built-in listings that were switched off stay off
        con.execute("INSERT OR IGNORE INTO products(name, url, pid, active, created_at) VALUES (?,?,?,0,?)",
                    (name, url, extract_pid(url), now()))
    ids = {str(p["id"]): (p["id"], p["name"]) for p in prods}
    pins = d.get("pins", [])
    if pins:  # the published list is the active list
        con.execute("UPDATE pincodes SET active=0")
    for p in pins:
        con.execute(
            "INSERT INTO pincodes(pincode, label, state, is_metro, is_capital, is_district, active, created_at) "
            "VALUES (?,?,?,?,?,?,1,?) ON CONFLICT(pincode) DO UPDATE SET label=excluded.label, "
            "state=excluded.state, is_metro=excluded.is_metro, is_capital=excluded.is_capital, "
            "is_district=excluded.is_district, active=1",
            (p["pin"], p.get("city") or None, p.get("state") or None, int(bool(p.get("metro"))),
             int(bool(p.get("capital"))), int(bool(p.get("district"))), now()))
    cells = [(pin, ids[q], c) for pin, row in d.get("cells", {}).items() for q, c in row.items() if q in ids]
    if not cells:
        return 0
    run = con.execute("INSERT INTO runs(started_at, finished_at, status, trigger, total, done, message) "
                      "VALUES (?,?,?,?,?,?,?)", (now(), now(), "done", "import", len(cells), len(cells),
                                                  f"Imported from the published snapshot of {d.get('generated_at', '')[:16]}")).lastrowid
    for pin, (pid, name), (status, text, cod, loc, at) in cells:
        con.execute("INSERT OR REPLACE INTO results(run_id, product_id, product_name, pincode, status, "
                    "delivery_text, cod, location_text, checked_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (run, pid, name, pin, status, text, cod, loc, at))
    return len(cells)


DISTRICT_CSV = Path(__file__).parent / "seed" / "district_hq_pincodes.csv"


def district_rows():
    """One representative pincode per district (India Post directory; see README)."""
    import csv
    with open(DISTRICT_CSV, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def import_districts():
    """Add every district pincode (or tag it if it is already in the list)."""
    added = 0
    with connect() as con:
        for r in district_rows():
            cur = con.execute(
                "INSERT INTO pincodes(pincode, label, state, district, is_district, created_at) VALUES (?,?,?,?,1,?) "
                "ON CONFLICT(pincode) DO UPDATE SET is_district=1, district=excluded.district, "
                "label=COALESCE(pincodes.label, excluded.label), state=COALESCE(pincodes.state, excluded.state)",
                (r["pincode"], r["district"], r["state"], r["district"], now()))
            added += cur.rowcount
    return len(district_rows())


def remove_districts():
    """Remove district pincodes again (metros, capitals and hand-added ones stay)."""
    with connect() as con:
        con.execute("DELETE FROM results WHERE pincode IN (SELECT pincode FROM pincodes "
                    "WHERE is_district=1 AND is_metro=0 AND is_capital=0)")
        n = con.execute("DELETE FROM pincodes WHERE is_district=1 AND is_metro=0 AND is_capital=0").rowcount
        con.execute("UPDATE pincodes SET is_district=0")
    return n


KEEP_RUNS = 25          # job log length
KEEP_SCREENS_DAYS = 7


def prune():
    """Drop old job-log entries that no longer own any result, and old screenshots."""
    with connect() as con:
        con.execute(
            "DELETE FROM runs WHERE status NOT IN ('running','stopping') "
            "AND id NOT IN (SELECT DISTINCT run_id FROM results) "
            "AND id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT ?)", (KEEP_RUNS,))
    screens = DB_PATH.parent / "screens"
    if screens.exists():
        cutoff = datetime.now().timestamp() - KEEP_SCREENS_DAYS * 86400
        for f in screens.glob("*.png"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
            except OSError:
                pass


# ---------- helpers ----------

PID_RE = re.compile(r"[?&]pid=([A-Z0-9]+)")
PIN_RE = re.compile(r"^[1-9][0-9]{5}$")


def extract_pid(url):
    m = PID_RE.search(url or "")
    return m.group(1) if m else None


def is_valid_pincode(pin):
    return bool(PIN_RE.match(pin or ""))


def get_settings():
    with connect() as con:
        return {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM settings")}


def set_settings(values):
    with connect() as con:
        for k, v in values.items():
            con.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
