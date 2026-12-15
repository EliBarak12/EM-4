"""Session-local Shopify Admin GraphQL fixture for shopify-mcp."""
import re


def config(url):
    return {"MYSHOPIFY_DOMAIN": "ceramics.myshopify.com",
            "SHOPIFY_ACCESS_TOKEN": "shpat_local_test_only"}


def connection(nodes):
    return {"edges": [{"node": node} for node in nodes]}


def money(cents):
    return {"amount": f"{cents // 100}.{cents % 100:02}", "currencyCode": "USD"}


def price_set(cents):
    return {"shopMoney": money(cents)}


def build_store():
    products = {}
    variants = {}
    for number, title, tags, options in [
        (301, "Harbor Cup", ["ceramic", "cup", "coastal"],
         [("Blue", "HC-BLU", 1850, 12), ("White", "HC-WHT", 1900, 0)]),
        (302, "River Cup", ["ceramic", "cup", "matte"],
         [("Green", "RC-GRN", 1650, 3), ("White", "RC-WHT", 1750, 8)]),
        (303, "Lake Bowl", ["ceramic", "bowl", "coastal"],
         [("Blue", "LB-BLU", 2600, 5), ("Green", "LB-GRN", 2850, 2)]),
    ]:
        nodes = []
        for i, (color, sku, cents, stock) in enumerate(options, 1):
            variant = {"id": f"gid://shopify/ProductVariant/{number}{i}",
                       "title": color, "sku": sku}
            variants[sku] = (title, variant, cents)
            nodes.append({**variant, "price": money(cents)["amount"],
                          "inventoryQuantity": stock,
                          "selectedOptions": [{"name": "Color", "value": color}]})
        prices = [row[2] for row in options]
        gid = f"gid://shopify/Product/{number}"
        products[gid] = {
            "id": gid, "title": title, "handle": title.lower().replace(" ", "-"),
            "description": f"Glazed stoneware {title.split()[-1].lower()}.",
            "vendor": "Shore Ceramics", "status": "ACTIVE", "tags": tags,
            "createdAt": "2025-12-04T10:00:00Z", "updatedAt": "2026-01-14T10:00:00Z",
            "images": connection([]), "collections": connection([]),
            "variants": connection(nodes), "totalInventory": sum(row[3] for row in options),
            "priceRangeV2": {"minVariantPrice": money(min(prices)),
                             "maxVariantPrice": money(max(prices))},
        }

    orders = {}
    for number, payment, fulfillment, tags, note, items, shipping in [
        (101, "PAID", "FULFILLED", ["gift", "retail"], "Gift wrap in kraft paper.",
         [("HC-BLU", 2), ("LB-GRN", 1)], 500),
        (102, "PENDING", "UNFULFILLED", ["pickup"], "Collect at the front desk.",
         [("RC-GRN", 3)], 0),
        (103, "PAID", "UNFULFILLED", ["gift", "priority"], "Pack cups separately.",
         [("RC-WHT", 2), ("LB-BLU", 1), ("HC-BLU", 1)], 750),
    ]:
        lines = []
        subtotal = 0
        for i, (sku, qty) in enumerate(items, 1):
            title, variant, cents = variants[sku]
            subtotal += qty * cents
            lines.append({"id": f"gid://shopify/LineItem/{number}{i}",
                          "title": title, "variant": variant, "quantity": qty,
                          "originalTotalSet": price_set(qty * cents)})
        gid = f"gid://shopify/Order/{number}"
        orders[gid] = {
            "id": gid, "name": f"#{number}", "createdAt": f"2026-02-{number-90}T11:00:00Z",
            "displayFinancialStatus": payment, "displayFulfillmentStatus": fulfillment,
            "totalPriceSet": price_set(subtotal + shipping), "subtotalPriceSet": price_set(subtotal),
            "totalShippingPriceSet": price_set(shipping), "totalTaxSet": price_set(0),
            "lineItems": connection(lines), "tags": tags, "note": note,
            "customer": None, "shippingAddress": None, "email": None,
            "customAttributes": [], "metafields": connection([]),
        }
    return {"products": products, "orders": orders}


def order_update(orders, fields):
    order = orders.get(fields.get("id"))
    errors = []
    if not order:
        errors.append({"field": ["input", "id"], "message": "Order not found"})
    elif set(fields) != {"id", "note"} or not isinstance(fields["note"], str):
        errors.append({"field": ["input"], "message": "Only order note updates are permitted"})
    else:
        order["note"] = fields["note"]
    return {"orderUpdate": {"order": None if errors else order, "userErrors": errors}}


def handle(method, path, q, body, state):
    if method != "POST" or not path.endswith("/graphql.json"):
        return 404, {"errors": [{"message": "Unknown endpoint"}]}
    if "orders" not in state:
        state.update(build_store())
    variables = body.get("variables") or {}
    match = re.search(r"\b(?:query|mutation)\s+(\w+)", body["query"])
    op = match.group(1) if match else ""
    limit = variables.get("first", 10)
    if not isinstance(limit, int) or not 0 <= limit <= 250:
        return {"errors": [{"message": "first must be an integer between 0 and 250"}]}
    search = variables.get("query") or ""
    if op == "GetProducts":
        term = search.removeprefix("title:").strip("*").casefold()
        records = [r for r in state["products"].values() if term in r["title"].casefold()]
        data = {"products": connection(records[:limit])}
    elif op == "GetOrders":
        records = []
        for order in state["orders"].values():
            status = "closed" if order["displayFulfillmentStatus"] == "FULFILLED" else "open"
            if not search or search == "status:" + status:
                records.append(order)
        data = {"orders": connection(records[:limit])}
    elif op == "GetProductById":
        data = {"product": state["products"].get(variables["id"])}
    elif op == "GetOrderById":
        data = {"order": state["orders"].get(variables["id"])}
    elif op == "orderUpdate":
        data = order_update(state["orders"], variables["input"])
    else:
        return {"errors": [{"message": "Access denied for this operation"}]}
    return {"data": data}
