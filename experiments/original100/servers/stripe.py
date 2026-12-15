"""Session-local Stripe test mode API fixture. Amounts are integer USD cents."""

ARGS = ["--tools=all"]


def config(url):
    return {"STRIPE_SECRET_KEY": "rk_test_local_fixture_only"}


def build_account():
    customers = {}
    for key, name, email, description in [
        ("cus_Harbor", "Harbor Studio", "billing@harbor.example", "Quarterly studio account"),
        ("cus_River", "River Works", "accounts@river.example", "Monthly wholesale account"),
    ]:
        customers[key] = {"id": key, "object": "customer", "livemode": False,
                          "name": name, "email": email, "description": description,
                          "currency": "usd", "metadata": {}}
    invoices = {}
    for number, customer, status, total, paid in [
        (104, "cus_River", "open", 28750, 7500),
        (103, "cus_Harbor", "open", 14250, 0),
        (102, "cus_River", "paid", 23100, 23100),
        (101, "cus_Harbor", "paid", 18500, 18500),
    ]:
        key = f"in_{number}"
        invoices[key] = {
            "id": key, "object": "invoice", "livemode": False, "number": f"INV-{number}",
            "customer": customer, "customer_name": customers[customer]["name"],
            "customer_email": customers[customer]["email"], "currency": "usd",
            "status": status, "total": total, "amount_due": total,
            "amount_paid": paid, "amount_remaining": total-paid,
            "created": 1769904000 + (number-101)*86400, "metadata": {},
        }
    return {"customers": customers, "invoices": invoices}


def error(code, message):
    return code, {"error": {"type": "invalid_request_error", "message": message}}


def handle(method, path, q, body, state):
    if "customers" not in state:
        state.update(build_account())
    parts = path.strip("/").split("/")
    if len(parts) not in (2, 3) or parts[0] != "v1" or parts[1] not in ("customers", "invoices"):
        return error(404, "Unrecognized request URL")
    resource = parts[1]
    records = state[resource]
    if len(parts) == 3:
        row = records.get(parts[2])
        if not row:
            return error(404, f"No such {resource[:-1]}: '{parts[2]}'")
        if method == "GET":
            return row
        if method == "POST" and resource == "customers" and set(body) == {"description"}:
            if not isinstance(body["description"], str):
                return error(400, "Expected a string description")
            row["description"] = body["description"]
            return row
    elif method == "GET":
        fields = ["email"] if resource == "customers" else ["customer", "status"]
        rows = [row for row in records.values()
                if all(row[k] == q[k] for k in fields if k in q)]
        if not q.get("limit", "10").isdigit() or not 1 <= int(q.get("limit", 10)) <= 100:
            return error(400, "Limit must be an integer between 1 and 100")
        limit = int(q.get("limit", 10))
        return {"object": "list", "url": path, "has_more": len(rows) > limit, "data": rows[:limit]}
    return error(403, "This operation is not enabled for this test account")
