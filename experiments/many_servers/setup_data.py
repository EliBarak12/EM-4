"""Mock data for real MCP servers (all invented, seeded, no real people).

  python setup_data.py <out_dir>
Creates: shop.sqlite, repo/ (git), memory.jsonl, site/ (static web), finance.xlsx, analytics.duckdb, redis.json
"""
import json
import os
import random
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

R = random.Random(42)
FIRST = "Maya Noam Lior Dana Omer Tal Yael Avi Ella Ron Shira Gil Noa Eitan Lea Ben Mia Adam Sara Tom Ivy Leo Ada Max Zoe Sam Kai Nina Eli Rose".split()
LAST = "Cohen Levi Mizrahi Peretz Biton Katz Shapiro Klein Weiss Adler Stern Hayes Ortiz Novak Silva Moreau Becker Rossi Tanaka Park".split()
CITIES = ["Tel Aviv", "Haifa", "Jerusalem", "Berlin", "Lisbon", "Austin", "Toronto", "London", "Paris", "Madrid"]
PRODUCTS = [("Trail Runner 2", "shoes", 129), ("Summit Jacket", "jackets", 249), ("Ridge Pack 30L", "bags", 119), ("Alpine Tent 2P", "camping", 389),
            ("Down Sleeping Bag", "camping", 279), ("Merino Base Layer", "apparel", 79), ("Rain Shell Lite", "jackets", 159), ("Trek Poles", "gear", 69),
            ("Camp Stove Mini", "camping", 59), ("Hydration Bladder 2L", "gear", 29), ("Wool Socks 3-pack", "apparel", 24), ("Headlamp 400", "gear", 39),
            ("Approach Shoe", "shoes", 149), ("Fleece Midlayer", "apparel", 99), ("Daypack 18L", "bags", 79), ("Insulated Bottle", "gear", 34),
            ("Trail Gaiters", "gear", 35), ("Puffy Vest", "jackets", 139), ("Camp Chair", "camping", 89), ("Map Compass", "gear", 25)]


def people(n):
    seen, out = set(), []
    while len(out) < n:
        f, l = R.choice(FIRST), R.choice(LAST)
        if (f, l) in seen:
            continue
        seen.add((f, l))
        out.append((f, l))
    return out


def sqlite_db(p):
    con = sqlite3.connect(p)
    c = con.cursor()
    c.executescript("""
    create table customers(id integer primary key, first_name text, last_name text, email text, city text, joined date, tier text);
    create table products(id integer primary key, name text, category text, price real, stock integer);
    create table orders(id integer primary key, customer_id integer references customers(id), ordered_at date, status text, shipping_city text);
    create table order_items(order_id integer references orders(id), product_id integer references products(id), qty integer, unit_price real);
    create table reviews(id integer primary key, product_id integer, customer_id integer, rating integer, body text, created date);
    """)
    ppl = people(60)
    for i, (f, l) in enumerate(ppl, 1):
        c.execute("insert into customers values(?,?,?,?,?,?,?)", (i, f, l, f"{f}.{l}{i}@example.com".lower(), R.choice(CITIES),
                  str(date(2024, 1, 1) + timedelta(days=R.randint(0, 680))), R.choice(["basic", "basic", "silver", "gold"])))
    for i, (n, cat, pr) in enumerate(PRODUCTS, 1):
        c.execute("insert into products values(?,?,?,?,?)", (i, n, cat, pr, R.randint(0, 120)))
    for o in range(1, 301):
        cust = R.randint(1, 60)
        d = date(2025, 1, 1) + timedelta(days=R.randint(0, 330))
        st = R.choices(["delivered", "shipped", "processing", "cancelled", "returned"], [60, 12, 8, 10, 10])[0]
        c.execute("insert into orders values(?,?,?,?,?)", (o, cust, str(d), st, R.choice(CITIES)))
        for pid in R.sample(range(1, 21), R.randint(1, 4)):
            c.execute("insert into order_items values(?,?,?,?)", (o, pid, R.randint(1, 3), PRODUCTS[pid - 1][2]))
    bodies = ["Great fit, true to size.", "Runs small, size up.", "Zipper broke after a month.", "Warm and light.", "Arrived late but works well.",
              "Not waterproof as advertised.", "Best purchase this year.", "Too heavy for long hikes.", "Comfortable out of the box.", "Color faded quickly."]
    for r in range(1, 161):
        c.execute("insert into reviews values(?,?,?,?,?,?)", (r, R.randint(1, 20), R.randint(1, 60), R.choices([1, 2, 3, 4, 5], [6, 8, 15, 35, 36])[0],
                  R.choice(bodies), str(date(2025, 2, 1) + timedelta(days=R.randint(0, 300)))))
    con.commit()
    con.close()


def git_repo(p):
    p.mkdir(parents=True, exist_ok=True)
    g = lambda *a, env=None: subprocess.run(["git", *a], cwd=p, check=True, capture_output=True, env={**os.environ, **(env or {})})
    g("init", "-q", "-b", "main")
    authors = [("Dana Katz", "dana@example.com"), ("Omer Levi", "omer@example.com"), ("Yael Stern", "yael@example.com"), ("Ben Novak", "ben@example.com")]
    files = {"app/api.py": "def get_orders(customer_id):\n    return []\n", "app/billing.py": "TAX = 0.17\n\ndef total(items):\n    return sum(items) * (1 + TAX)\n",
             "app/auth.py": "def login(user, password):\n    return False\n", "README.md": "# Orders service\n", "tests/test_billing.py": "def test_total():\n    pass\n"}
    msgs = ["Initial commit", "Add orders endpoint", "Fix tax rounding in billing", "Add login stub", "Add billing tests", "Refactor api pagination",
            "Bump tax rate to 18%", "Fix: handle empty cart in total()", "Add rate limiting to login", "Docs: setup instructions", "Fix off-by-one in pagination",
            "Add refund support", "Revert tax rate change", "Add audit log for refunds", "Fix flaky billing test", "Add currency field", "Security: hash passwords",
            "Add CSV export of orders", "Fix timezone bug in order dates", "Release 1.2.0 notes"]
    t = datetime(2025, 9, 1, 10, 0)
    for i, m in enumerate(msgs):
        name, email = authors[i % 4] if i % 5 else authors[0]
        f = list(files)[i % len(files)]
        files[f] += f"# change {i}: {m}\n"
        (p / f).parent.mkdir(parents=True, exist_ok=True)
        for k, v in files.items():
            (p / k).parent.mkdir(parents=True, exist_ok=True)
            (p / k).write_text(v)
        g("add", "-A")
        ts = (t + timedelta(days=i * 2, hours=i)).isoformat()
        env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email, "GIT_AUTHOR_DATE": ts, "GIT_COMMITTER_DATE": ts}
        g("commit", "-q", "-m", m, env=env)
        if m == "Add refund support":
            g("tag", "v1.1.0")
    g("tag", "v1.2.0")
    g("checkout", "-q", "-b", "feature/discount-codes")
    (p / "app/discounts.py").write_text("CODES = {'WELCOME10': 0.10}\n\ndef apply(code, amount):\n    return amount * (1 - CODES.get(code, 0))\n")
    g("add", "-A")
    g("commit", "-q", "-m", "WIP discount codes", env={"GIT_AUTHOR_NAME": "Omer Levi", "GIT_AUTHOR_EMAIL": "omer@example.com",
                                                       "GIT_COMMITTER_NAME": "Omer Levi", "GIT_COMMITTER_EMAIL": "omer@example.com"})
    g("checkout", "-q", "main")
    (p / "app/api.py").write_text((p / "app/api.py").read_text() + "# TODO: uncommitted experiment\n")


def memory(p):
    L = []
    ent = lambda n, t, obs: L.append({"type": "entity", "name": n, "entityType": t, "observations": obs})
    rel = lambda a, b, r: L.append({"type": "relation", "from": a, "to": b, "relationType": r})
    ent("Dana Katz", "person", ["Engineering manager", "Based in Tel Aviv", "Prefers async updates", "On vacation Dec 22-Jan 2"])
    ent("Omer Levi", "person", ["Backend engineer", "Owns billing service", "Allergic to peanuts"])
    ent("Yael Stern", "person", ["Product manager", "Runs Monday planning", "Mentor of Ben Novak"])
    ent("Ben Novak", "person", ["Junior engineer", "Joined 2025-06", "Learning Rust"])
    ent("Acme Retail", "client", ["Contract renews 2026-03-31", "Annual value 120k USD", "Unhappy with invoice delays"])
    ent("Globex", "client", ["Pilot started 2025-10", "Main contact: Lior Weiss", "Wants SSO"])
    ent("Lior Weiss", "person", ["CTO at Globex", "Prefers phone calls"])
    ent("Project Atlas", "project", ["Billing rewrite", "Deadline 2026-02-15", "Status: at risk"])
    ent("Project Beacon", "project", ["SSO integration", "Status: on track"])
    for a, b, r in [("Dana Katz", "Omer Levi", "manages"), ("Dana Katz", "Ben Novak", "manages"), ("Omer Levi", "Project Atlas", "leads"),
                    ("Ben Novak", "Project Beacon", "works_on"), ("Yael Stern", "Project Beacon", "owns"), ("Project Atlas", "Acme Retail", "for_client"),
                    ("Project Beacon", "Globex", "for_client"), ("Lior Weiss", "Globex", "works_at")]:
        rel(a, b, r)
    p.write_text("\n".join(json.dumps(x) for x in L) + "\n")


SITE_CSS = "body{font-family:sans-serif;max-width:860px;margin:auto;padding:20px}nav a{margin-right:12px}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px 8px}"


def site(p):
    p.mkdir(parents=True, exist_ok=True)
    nav = '<nav><a href="/index.html">Home</a><a href="/products.html">Products</a><a href="/shipping.html">Shipping</a><a href="/faq.html">FAQ</a><a href="/blog/index.html">Blog</a><a href="/contact.html">Contact</a><a href="/careers.html">Careers</a></nav>'
    page = lambda title, body: f"<!doctype html><html><head><title>{title} - Northwind Outdoor</title><style>{SITE_CSS}</style></head><body>{nav}<h1>{title}</h1>{body}</body></html>"
    (p / "index.html").write_text(page("Northwind Outdoor", "<p>Gear for trails, peaks and campsites. Free shipping over $100 in the US and EU.</p><p>Winter sale: 20% off jackets until Jan 15 with code SNOW20.</p>"))
    rows = "".join(f'<tr><td><a href="/p/{i}.html">{n}</a></td><td>{cat}</td><td>${pr}</td><td>{"In stock" if R.random() > .2 else "Out of stock"}</td></tr>' for i, (n, cat, pr) in enumerate(PRODUCTS, 1))
    (p / "products.html").write_text(page("Products", f"<table><tr><th>Product</th><th>Category</th><th>Price</th><th>Availability</th></tr>{rows}</table>"))
    (p / "p").mkdir(exist_ok=True)
    for i, (n, cat, pr) in enumerate(PRODUCTS, 1):
        w = R.randint(200, 2400)
        (p / "p" / f"{i}.html").write_text(page(n, f"<p>Category: {cat}</p><p>Price: ${pr}</p><p>Weight: {w} g</p><p>Warranty: {R.choice([1, 2, 5])} years</p>"
                                               f"<h2>Reviews</h2><ul><li>{R.randint(3, 5)}/5 - Solid build.</li><li>{R.randint(1, 5)}/5 - Sizing is off.</li></ul>"
                                               f'<form onsubmit="event.preventDefault();document.getElementById(\'m\').textContent=\'Added to cart\'"><label>Qty <input name="qty" type="number" value="1"></label><button>Add to cart</button></form><p id="m"></p>'))
    (p / "shipping.html").write_text(page("Shipping & returns", "<table><tr><th>Region</th><th>Standard</th><th>Express</th><th>Free over</th></tr><tr><td>US</td><td>5-7 days, $7</td><td>2 days, $19</td><td>$100</td></tr><tr><td>EU</td><td>6-9 days, €8</td><td>3 days, €22</td><td>€100</td></tr><tr><td>Israel</td><td>10-14 days, $15</td><td>5 days, $35</td><td>$200</td></tr><tr><td>Canada</td><td>7-10 days, $12</td><td>3 days, $29</td><td>$150</td></tr></table><p>Returns: 30 days, unused items. Sale items: store credit only.</p>"))
    (p / "faq.html").write_text(page("FAQ", "<h3>Do you price match?</h3><p>Yes, within 14 days of purchase, authorised retailers only.</p><h3>How do I clean the Summit Jacket?</h3><p>Machine wash cold, tumble dry low to restore DWR.</p><h3>Is there a student discount?</h3><p>10% with a verified student email.</p><h3>Where are you based?</h3><p>Warehouse in Rotterdam; office in Portland.</p>"))
    (p / "contact.html").write_text(page("Contact", '<form onsubmit="event.preventDefault();document.getElementById(\'ok\').textContent=\'Thanks \'+this.name.value+\', ticket #\'+(1000+this.msg.value.length)+\' created\'"><label>Name <input name="name"></label><br><label>Email <input name="email"></label><br><label>Topic <select name="topic"><option>Order</option><option>Returns</option><option>Wholesale</option></select></label><br><label>Message <textarea name="msg"></textarea></label><br><button>Send</button></form><p id="ok"></p>'))
    (p / "careers.html").write_text(page("Careers", "<ul><li>Senior Backend Engineer (Python) - Remote EU - closes Jan 31</li><li>Warehouse Lead - Rotterdam</li><li>Customer Support (Hebrew/English) - Remote</li></ul>"))
    (p / "blog").mkdir(exist_ok=True)
    posts = [("layering-101", "Layering 101 for winter hikes", "Use a merino base, fleece mid and a shell. Avoid cotton."), ("tent-care", "How to care for your tent", "Dry it fully before storage; never machine wash."),
             ("trail-shoes-vs-boots", "Trail runners vs boots", "Runners are lighter; boots support heavy packs."), ("dwr-explained", "DWR explained", "Durable water repellent wears off; reapply yearly.")]
    (p / "blog/index.html").write_text(page("Blog", "<ul>" + "".join(f'<li><a href="/blog/{s}.html">{t}</a> - 2025-{R.randint(3, 11):02d}-{R.randint(1, 28):02d}</li>' for s, t, _ in posts) + "</ul>"))
    for s, t, b in posts:
        (p / "blog" / f"{s}.html").write_text(page(t, f"<p>{b}</p><p>Author: {R.choice(['Dana', 'Omer', 'Yael'])}</p>"))


def excel(p):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget 2026"
    ws.append(["Department", "Month", "Planned", "Actual"])
    for d in ["Engineering", "Marketing", "Sales", "Support", "Operations"]:
        for m in ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]:
            pl = R.randint(20, 120) * 1000
            ws.append([d, m, pl, int(pl * R.uniform(.8, 1.3))])
    h = wb.create_sheet("Headcount")
    h.append(["Department", "Employees", "Open roles", "Manager"])
    for d, mgr in [("Engineering", "Dana Katz"), ("Marketing", "Tal Adler"), ("Sales", "Avi Klein"), ("Support", "Noa Biton"), ("Operations", "Gil Peretz")]:
        h.append([d, R.randint(4, 40), R.randint(0, 5), mgr])
    v = wb.create_sheet("Vendors")
    v.append(["Vendor", "Category", "Annual cost", "Renewal", "Owner"])
    for n, c in [("CloudCo", "Hosting"), ("MailFast", "Email"), ("AdReach", "Ads"), ("SeatDesk", "HR"), ("LogBox", "Monitoring"), ("PayGate", "Payments")]:
        v.append([n, c, R.randint(5, 90) * 1000, f"2026-{R.randint(1, 12):02d}-01", R.choice(["Dana Katz", "Tal Adler", "Gil Peretz"])])
    wb.save(p)


def duck(p):
    """Run with the DuckDB version the MCP server ships (uvx --from mcp-server-motherduck python ...), or it cannot open the file."""
    import duckdb
    con = duckdb.connect(str(p))
    con.execute("create table users(user_id int, signup_date date, country varchar, plan varchar, acquisition varchar)")
    con.execute("create table events(user_id int, ts timestamp, event varchar, page varchar, device varchar)")
    con.execute("create table subscriptions(user_id int, plan varchar, mrr double, started date, cancelled date)")
    for u in range(1, 401):
        sd = date(2025, 1, 1) + timedelta(days=R.randint(0, 300))
        plan = R.choices(["free", "pro", "team"], [60, 30, 10])[0]
        con.execute("insert into users values(?,?,?,?,?)", [u, sd, R.choice(["IL", "US", "DE", "GB", "FR", "BR", "IN"]), plan, R.choice(["organic", "ads", "referral", "partner"])])
        if plan != "free":
            canc = sd + timedelta(days=R.randint(20, 200)) if R.random() < .25 else None
            con.execute("insert into subscriptions values(?,?,?,?,?)", [u, plan, 19.0 if plan == "pro" else 99.0, sd, canc])
        for _ in range(R.randint(3, 40)):
            ts = datetime.combine(sd, datetime.min.time()) + timedelta(days=R.randint(0, 60), minutes=R.randint(0, 1440))
            con.execute("insert into events values(?,?,?,?,?)", [u, ts, R.choices(["page_view", "signup", "search", "add_to_cart", "checkout", "export"], [50, 3, 20, 12, 8, 7])[0],
                                                                  R.choice(["/", "/pricing", "/docs", "/dashboard", "/settings", "/blog"]), R.choice(["desktop", "mobile", "tablet"])])
    con.close()


def redis_seed(p):
    cmds = []
    for i in range(1, 41):
        cmds.append(["HSET", f"session:{1000 + i}", "user_id", str(R.randint(1, 60)), "cart_items", str(R.randint(0, 6)), "last_seen", f"2025-12-0{R.randint(1, 7)}T1{R.randint(0, 9)}:00:00", "device", R.choice(["ios", "android", "web"])])
    for u in range(1, 31):
        cmds.append(["ZADD", "leaderboard:december", str(R.randint(10, 5000)), f"user:{u}"])
    for n, (pname, _, _) in enumerate(PRODUCTS[:10], 1):
        cmds.append(["SET", f"stock:{n}", str(R.randint(0, 80))])
    cmds.append(["RPUSH", "queue:emails", *[json.dumps({"to": f"user{k}@example.com", "template": R.choice(["welcome", "receipt", "reset"])}) for k in range(12)]])
    cmds.append(["SET", "feature:new_checkout", "off"])
    cmds.append(["SET", "feature:dark_mode", "on"])
    cmds.append(["SET", "ratelimit:api:user:7", "97", "EX", "3600"])
    p.write_text(json.dumps(cmds))


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    sqlite_db(out / "shop.sqlite")
    git_repo(out / "repo")
    memory(out / "memory.jsonl")
    site(out / "site")
    excel(out / "finance.xlsx")
    duck(out / "analytics.duckdb")
    redis_seed(out / "redis.json")
    print("ok", sorted(x.name for x in out.iterdir()))
