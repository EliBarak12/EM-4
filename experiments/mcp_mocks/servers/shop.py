"""Mock of the Agents-shop MCP server: same tool names and parameters, small fake fashion catalog in ILS."""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import Context, MCPServer

ALPHA = ["XS", "S", "M", "L", "XL"]
# id: name, section, category, price, was (None = not on sale), colors, sizes {size: in_stock}
P = {
    101: ("Linen blend shirt", "MAN", "shirts", 179.9, None, ["black", "white", "beige"], dict.fromkeys(ALPHA, True) | {"M": True}),
    102: ("100% linen shirt", "MAN", "shirts", 239.9, None, ["black", "blue"], {"S": True, "M": False, "L": True, "XL": True}),
    103: ("Oxford cotton shirt", "MAN", "shirts", 149.9, 199.9, ["white", "blue"], dict.fromkeys(ALPHA, True)),
    110: ("Slim fit jeans", "MAN", "jeans", 199.9, None, ["blue", "black"], {"30": True, "32": True, "34": False, "36": True}),
    111: ("Straight fit jeans", "MAN", "jeans", 219.9, None, ["blue"], {"30": False, "32": True, "34": True, "36": True}),
    120: ("Wool blend blazer", "MAN", "blazers", 549.9, None, ["navy", "grey"], {"48": True, "50": True, "52": False}),
    130: ("Leather sneakers", "MAN", "shoes", 299.9, 349.9, ["white", "black"], {"41": True, "42": True, "43": False, "44": True}),
    131: ("Retro running sneakers", "MAN", "shoes", 259.9, None, ["white", "grey"], {"42": True, "43": True, "44": True}),
    132: ("Canvas sneakers", "MAN", "shoes", 129.9, None, ["white", "navy"], {"42": True, "43": True}),
    201: ("Satin midi dress", "WOMAN", "dresses", 229.9, None, ["green", "black"], {"XS": True, "S": True, "M": True, "L": False}),
    202: ("Linen wrap dress", "WOMAN", "dresses", 199.9, 259.9, ["beige", "white"], dict.fromkeys(ALPHA, True)),
    203: ("Knit maxi dress", "WOMAN", "dresses", 179.9, None, ["brown"], {"S": True, "M": False}),
    210: ("Cashmere blend scarf", "WOMAN", "accessories", 159.9, None, ["camel", "grey"], {"ONE SIZE": True}),
    211: ("Leather tote bag", "WOMAN", "bags", 389.9, None, ["black", "tan"], {"ONE SIZE": True}),
}
HISTORY = {101: [189.9, 179.9], 120: [599.9, 549.9, 549.9], 130: [349.9, 349.9, 299.9], 201: [229.9, 199.9, 229.9], 202: [259.9, 199.9]}
_STATES: dict[str, dict] = {}


def _st(ctx: Context) -> dict:
    """Per-shopper state (bag, sizes, loves), keyed by the caller's token."""
    key = dict(ctx.headers or {}).get("authorization", "anon")
    return _STATES.setdefault(key, {"cart": [], "sizes": {}, "loved": set(), "n": 0})


def _row(pid: int) -> dict:
    n, sec, cat, price, was, colors, _ = P[pid]
    return {"id": pid, "name": n, "section": sec, "category": cat, "price": price, "onSale": was is not None,
            "wasPrice": was, "colors": colors}


def _need(pid: int):
    if pid not in P:
        raise ValueError(f"Unknown product_id {pid}")
    return P[pid]


def build() -> MCPServer:
    s = MCPServer("agents-shop")

    @s.tool()
    def search_products(ctx: Context, query: str, section: Literal["MAN", "WOMAN", "KID"] | None = None, colors: list[str] | None = None,
                        include_words: list[str] | None = None, exclude_words: list[str] | None = None,
                        min_price: float | None = None, max_price: float | None = None, on_sale_only: bool = False,
                        min_discount_pct: float | None = None, size: str | None = None, in_my_size_only: bool = False,
                        sort: Literal["relevance", "price_asc", "price_desc", "discount"] = "relevance",
                        limit: int = 24, offset: int = 0) -> dict:
        """Search the live catalog (e.g. "men's pants", "women linen blazer") with filters: price range, sale state,
        colors, include/exclude words, availability in a size or the saved size, sorting. Prices in ILS. Always the
        first step - its product ids feed every other tool."""
        st = _st(ctx)
        q = query.lower()
        words = [w.strip("'s") for w in q.replace("men's", "").replace("women's", "").split() if len(w) > 2]
        out = []
        for pid, (n, sec, cat, price, was, cols, sizes) in P.items():
            hay = f"{n} {cat}".lower()
            want_sec = section or ("WOMAN" if "women" in q or "dress" in q else "MAN" if "men" in q else None)
            if want_sec and sec != want_sec:
                continue
            if words and not any(w.rstrip("s") in hay for w in words):
                continue
            if colors and not set(c.lower() for c in colors) & set(cols):
                continue
            if include_words and not all(w.lower() in n.lower() for w in include_words):
                continue
            if exclude_words and any(w.lower() in n.lower() for w in exclude_words):
                continue
            if (min_price and price < min_price) or (max_price and price > max_price):
                continue
            if on_sale_only and was is None:
                continue
            if min_discount_pct and (was is None or (1 - price / was) * 100 < min_discount_pct):
                continue
            sz = size or (st["sizes"].get("shoes" if cat == "shoes" else "bottoms" if cat == "jeans" else "tops") if in_my_size_only else None)
            if sz and not sizes.get(sz.replace("EU ", "").upper(), False):
                continue
            out.append(pid)
        key = {"price_asc": lambda p: P[p][3], "price_desc": lambda p: -P[p][3],
               "discount": lambda p: -(1 - P[p][3] / P[p][4]) if P[p][4] else 0}.get(sort)
        if key:
            out.sort(key=key)
        page = out[offset:offset + limit]
        return {"total": len(out), "products": [_row(p) for p in page],
                "nextOffset": offset + limit if offset + limit < len(out) else None}

    @s.tool()
    def get_product(product_id: int) -> dict:
        """Everything about one product: description, colors, full size list with live availability, price, sale state."""
        n, sec, cat, price, was, cols, sizes = _need(product_id)
        return _row(product_id) | {"description": f"{n}. Regular fit.", "sizes": [{"size": k, "inStock": v} for k, v in sizes.items()]}

    @s.tool()
    def check_size_availability(ctx: Context, product_id: int, size: str | None = None) -> dict:
        """Check whether a product is available in a given size (or the saved size) across its colors."""
        st = _st(ctx)
        n, sec, cat, price, was, cols, sizes = _need(product_id)
        sz = size or st["sizes"].get("shoes" if cat == "shoes" else "bottoms" if cat == "jeans" else "tops")
        if not sz:
            raise ValueError("No size given and no saved size profile")
        sz = sz.replace("EU ", "").upper()
        return {"product_id": product_id, "size": sz, "available": sizes.get(sz, False),
                "inStockSizes": [k for k, v in sizes.items() if v]}

    @s.tool()
    def check_price(product_id: int) -> dict:
        """Current price, whether it is reduced now, and the price history this shop tracked."""
        n, sec, cat, price, was, cols, sizes = _need(product_id)
        return {"product_id": product_id, "price": price, "onSale": was is not None, "wasPrice": was,
                "history": HISTORY.get(product_id, [price]), "lowestTracked": min(HISTORY.get(product_id, [price]))}

    @s.tool()
    def find_reviews(product_id: int | None = None, query: str | None = None) -> dict:
        """Reviews and opinions about a product, aggregated from the web."""
        if product_id is not None:
            _need(product_id)
        return {"summary": "Mentions say it runs slightly large; fabric quality is good for the price.",
                "mentions": 7, "suggestedQueries": [f"{P[product_id][0] if product_id else query} review fit"]}

    @s.tool()
    def find_similar(product_id: int, limit: int = 8, max_price: float | None = None, in_my_size_only: bool = False) -> dict:
        """Live catalog items similar to a given product (same garment type, same section)."""
        n, sec, cat, *_ = _need(product_id)
        sim = [p for p, v in P.items() if p != product_id and v[1] == sec and v[2] == cat and (not max_price or v[3] <= max_price)]
        return {"products": [_row(p) for p in sim[:limit]]}

    @s.tool()
    def add_to_cart(ctx: Context, product_id: int, size: str | None = None, color: str | None = None, quantity: int = 1) -> dict:
        """Add a product to the bag in a size (default: saved size). Validates live stock. Checkout stays with the
        human on the retailer's site - never claim to have purchased anything."""
        st = _st(ctx)
        n, sec, cat, price, was, cols, sizes = _need(product_id)
        sz = (size or st["sizes"].get("shoes" if cat == "shoes" else "bottoms" if cat == "jeans" else "tops") or "").replace("EU ", "").upper()
        if not sizes.get(sz, False):
            return {"ok": False, "reason": f"size {sz or '?'} not in stock", "inStockSizes": [k for k, v in sizes.items() if v]}
        st["n"] += 1
        line = {"cartId": f"c{st['n']}", "product_id": product_id, "name": n, "size": sz, "color": color or cols[0],
                "quantity": quantity, "price": price}
        st["cart"].append(line)
        return {"ok": True, "line": line}

    @s.tool()
    def view_cart(ctx: Context) -> dict:
        """Show the bag: items re-checked against stock and price, subtotal, and retailer checkout links."""
        st = _st(ctx)
        return {"items": st["cart"], "subtotal": round(sum(l["price"] * l["quantity"] for l in st["cart"]), 2),
                "checkoutUrl": "https://retailer.example/checkout"}

    @s.tool()
    def remove_from_cart(ctx: Context, cart_id: str | None = None, product_id: int | None = None) -> dict:
        """Remove a bag line by cart_id or product_id."""
        st = _st(ctx)
        before = len(st["cart"])
        st["cart"] = [l for l in st["cart"] if not (l["cartId"] == cart_id or l["product_id"] == product_id)]
        return {"removed": before - len(st["cart"])}

    @s.tool()
    def love_item(ctx: Context, product_id: int, love: bool = True) -> dict:
        """Mark a product as loved (or remove the mark)."""
        st = _st(ctx)
        _need(product_id)
        (st["loved"].add if love else st["loved"].discard)(product_id)
        return {"product_id": product_id, "loved": love}

    @s.tool()
    def list_categories(section: Literal["MAN", "WOMAN", "KID"] | None = None) -> dict:
        """The category tree for a section."""
        return {"categories": sorted({v[2] for v in P.values() if not section or v[1] == section})}

    @s.tool()
    def set_my_sizes(ctx: Context, tops: str | None = None, bottoms: str | None = None, shoes: str | None = None) -> dict:
        """Save the human's size profile (tops like M, bottoms like 32, shoes EU like 43)."""
        st = _st(ctx)
        st["sizes"] |= {k: v for k, v in {"tops": tops, "bottoms": bottoms, "shoes": shoes}.items() if v}
        return {"saved": st["sizes"]}

    return s
