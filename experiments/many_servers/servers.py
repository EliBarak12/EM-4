"""Real MCP servers (unmodified, from npm / PyPI) and how to launch each on a fresh copy of the mock data."""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import time
from pathlib import Path

UVX = ["uvx", "--python", "3.12"]
CHROME = "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
SITE_PORT = 8899
SITE = f"http://127.0.0.1:{SITE_PORT}"

# name -> (description of the data for task writers, launcher)
DATA_NOTE = {
    "sqlite": "SQLite database of an outdoor-gear web shop: customers (60, city, tier, joined), products (20, category, price, stock), orders (300, status delivered/shipped/processing/cancelled/returned, 2025), order_items, reviews (160, rating 1-5, short body).",
    "git": "Local git repository of an 'orders service' (Python): 20 commits on main by Dana Katz, Omer Levi, Yael Stern, Ben Novak (Sep-Oct 2025) with messages like 'Fix tax rounding in billing', 'Bump tax rate to 18%', 'Revert tax rate change', 'Security: hash passwords'; tags v1.1.0, v1.2.0; branch feature/discount-codes with a WIP commit; an uncommitted change in app/api.py.",
    "memory": "Knowledge graph (team / CRM memory): people Dana Katz (eng manager, vacation Dec 22-Jan 2), Omer Levi (owns billing), Yael Stern (PM), Ben Novak (junior), Lior Weiss (Globex CTO); clients Acme Retail (renews 2026-03-31, unhappy with invoice delays), Globex (pilot, wants SSO); projects Atlas (billing rewrite, deadline 2026-02-15, at risk) and Beacon (SSO, on track); relations manages / leads / works_on / owns / for_client / works_at.",
    "playwright": f"A browser. Local website of 'Northwind Outdoor' gear store at {SITE}: home (winter sale code), products table (20 items, price, availability), product pages with weight/warranty/reviews and an add-to-cart form, shipping & returns table by region, FAQ, blog (4 posts), contact form (name, email, topic, message), careers page.",
    "fetch": f"Fetches web pages. Same local 'Northwind Outdoor' website at {SITE}: /index.html, /products.html, /p/<1-20>.html, /shipping.html, /faq.html, /blog/index.html and 4 posts, /contact.html, /careers.html.",
    "time": "Current time and timezone conversion (IANA zones). The user is in Israel (Asia/Jerusalem).",
    "excel": "Excel workbook finance.xlsx (path given in the task): sheets 'Budget 2026' (Department, Month Jan-Jun, Planned, Actual for Engineering/Marketing/Sales/Support/Operations), 'Headcount' (Department, Employees, Open roles, Manager), 'Vendors' (Vendor, Category, Annual cost, Renewal date, Owner).",
    "duckdb": "DuckDB analytics database of a SaaS product: users (400: signup_date, country IL/US/DE/GB/FR/BR/IN, plan free/pro/team, acquisition organic/ads/referral/partner), events (page_view/signup/search/add_to_cart/checkout/export with page and device), subscriptions (plan, mrr 19 or 99, started, cancelled).",
    "redis": "Redis of a web shop: hashes session:1001..1040 (user_id, cart_items, last_seen, device), sorted set leaderboard:december (user:1..30 scores), keys stock:1..10, list queue:emails (12 JSON jobs), flags feature:new_checkout=off and feature:dark_mode=on, key ratelimit:api:user:7 with TTL.",
}


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def prepare(server: str, tpl: Path, work: Path) -> tuple[list[str], dict, str, callable]:
    """Fresh state for one task. Returns (server command, env, note appended to the user's message, cleanup)."""
    work.mkdir(parents=True, exist_ok=True)
    cleanup = lambda: None
    note = ""
    if server == "sqlite":
        shutil.copy(tpl / "shop.sqlite", work / "shop.sqlite")
        cmd, env = UVX + ["--with", "mcp<2", "mcp-server-sqlite", "--db-path", str(work / "shop.sqlite")], {}
    elif server == "git":
        shutil.copytree(tpl / "repo", work / "repo", dirs_exist_ok=True)
        cmd, env = UVX + ["mcp-server-git", "--repository", str(work / "repo")], {}
        note = f"\n\n(The repository is at {work / 'repo'})"
    elif server == "memory":
        shutil.copy(tpl / "memory.jsonl", work / "memory.jsonl")
        cmd, env = ["npx", "-y", "@modelcontextprotocol/server-memory@2.2.3"], {"MEMORY_FILE_PATH": str(work / "memory.jsonl")}
    elif server == "playwright":
        cmd, env = ["npx", "-y", "@playwright/mcp@0.0.86", "--headless", "--isolated", "--executable-path", CHROME, "--no-sandbox"], {}
        note = f"\n\n(The store website is {SITE})"
    elif server == "fetch":
        cmd, env = UVX + ["mcp-server-fetch", "--ignore-robots-txt", "--allow-private-ips"], {}
        note = f"\n\n(The store website is {SITE})"
    elif server == "time":
        cmd, env = UVX + ["mcp-server-time", "--local-timezone", "Asia/Jerusalem"], {}
    elif server == "excel":
        shutil.copy(tpl / "finance.xlsx", work / "finance.xlsx")
        cmd, env = UVX + ["excel-mcp-server", "stdio"], {}
        note = f"\n\n(The workbook is {work / 'finance.xlsx'})"
    elif server == "duckdb":
        shutil.copy(tpl / "analytics.duckdb", work / "analytics.duckdb")
        cmd, env = UVX + ["mcp-server-motherduck", "--db-path", str(work / "analytics.duckdb"), "--read-write"], {"HOME": str(work)}
    elif server == "redis":
        port = free_port()
        proc = subprocess.Popen(["redis-server", "--port", str(port), "--save", "", "--appendonly", "no"], stdout=subprocess.DEVNULL)
        time.sleep(0.4)
        for c in json.loads((tpl / "redis.json").read_text()):
            subprocess.run(["redis-cli", "-p", str(port), *c], capture_output=True, check=True)
        cmd, env = UVX + ["--from", "redis-mcp-server@0.5.1", "redis-mcp-server", "--url", f"redis://127.0.0.1:{port}/0"], {}
        cleanup = lambda: (proc.terminate(), proc.wait())
    else:
        raise ValueError(server)
    return cmd, env, note, cleanup


def start_site(tpl: Path):
    """Shared static web server for the playwright and fetch tasks."""
    try:
        socket.create_connection(("127.0.0.1", SITE_PORT), timeout=0.5).close()
        return None
    except OSError:
        return subprocess.Popen(["python3", "-m", "http.server", str(SITE_PORT), "--bind", "127.0.0.1", "-d", str(tpl / "site")],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
