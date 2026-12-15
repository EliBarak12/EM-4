TOOLS = ['get-products', 'get-product-by-id', 'get-orders', 'get-order-by-id',
         'get-customer-orders', 'update-order', 'update-product']


def seed():
    products = {}
    for pid, title, status, price, stock in [
        (8001, 'Cedar Mug', 'ACTIVE', 21, 14),
        (8002, 'Pine Mug', 'ACTIVE', 18, 8),
        (8003, 'Ash Mug', 'DRAFT', 22, 5),
        (8004, 'Drift Tray', 'ACTIVE', 36, 10),
        (8005, 'Dune Bowl', 'ACTIVE', 25, 9),
    ]:
        products[str(pid)] = dict(id=f'gid://shopify/Product/{pid}', title=title,
                                  status=status, totalInventory=stock,
                                  priceUSD=f'{price:.2f}', tags=['ceramics'])
    orders = {}
    for number, cid, status, items, tags, note in [
        (7106, 604, 'open', [(8002, 2)], [], ''),
        (7105, 601, 'closed', [(8004, 2)], ['gift'], ''),
        (7104, 601, 'open', [(8001, 2), (8005, 1)], ['pickup', 'vip'], 'Wrap separately'),
        (7103, 603, 'open', [(8004, 1), (8002, 1)], ['gift'], ''),
        (7102, 602, 'cancelled', [(8005, 3)], [], ''),
        (7101, 601, 'closed', [(8001, 1)], [], ''),
    ]:
        lines = [dict(title=products[str(pid)]['title'], quantity=n) for pid, n in items]
        total = sum(int(float(products[str(pid)]['priceUSD']))*n for pid, n in items)
        oid = str(91000 + number)
        orders[oid] = dict(id='gid://shopify/Order/'+oid, name=f'#{number}', customerId=str(cid),
                           status=status, totalUSD=f'{total:.2f}', lineItems=lines, tags=tags, note=note)
    return dict(orders=orders, products=products)


def handle(name, args, state):
    if name not in TOOLS:
        raise ValueError('Unsupported operation')
    if not state:
        state.update(seed())
    product = 'product' in name
    key = 'products' if product else 'orders'
    table = state[key]
    if name.endswith('orders') or name == 'get-products':
        size = args.get('limit', 10)
        if not isinstance(size, int) or not 1 <= size <= 250:
            raise ValueError('Invalid limit')
        records = list(table.values())
        if product:
            term = args.get('searchTitle', '').casefold()
            records = [r for r in records if term in r['title'].casefold()]
            fields = ['id', 'title', 'status']
        else:
            if args.get('status', 'any') != 'any':
                records = [r for r in records if r['status'] == args['status']]
            if 'customerId' in args:
                records = [r for r in records if r['customerId'] == args['customerId']]
            fields = ['id', 'name', 'status', 'totalUSD']
        return {key: [{k: r[k] for k in fields} for r in records[:size]], 'hasNextPage': len(records)>size}
    field = 'id' if name.startswith('update') else ('productId' if product else 'orderId')
    raw = args[field].removeprefix('gid://shopify/'+('Product' if product else 'Order')+'/')
    if raw not in table:
        raise ValueError('Record not found')
    record = table[raw]
    if name.startswith('update'):
        permitted = {'title', 'status', 'tags'} if product else {'note', 'tags'}
        changes = {k:v for k,v in args.items() if k != 'id'}
        if not changes or set(changes)-permitted:
            raise ValueError('Unsupported update')
        record.update(changes)
        return {key[:-1]: record.copy(), 'userErrors': []}
    return {key[:-1]:record.copy()}
