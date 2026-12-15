from copy import deepcopy

TOOLS = ['list_available_accounts_or_orgs', 'stripe_api_search', 'stripe_api_details',
         'stripe_api_read', 'stripe_api_write']
ACCOUNT = dict(name='Beacon', stripe_context='acct_BeaconDemo', livemode=False)
OPS = {
    'GetInvoices': ('list', 'invoice', '/v1/invoices',
                    {'customer':'string', 'status':'string', 'limit':'integer'}, []),
    'GetInvoicesInvoice': ('retrieve', 'invoice', '/v1/invoices/{invoice}',
                           {'invoice':'string'}, ['invoice']),
    'GetCustomers': ('list', 'customer', '/v1/customers', {'limit':'integer'}, []),
    'GetCustomersCustomer': ('retrieve', 'customer', '/v1/customers/{customer}',
                             {'customer':'string'}, ['customer']),
    'PostCustomersCustomer': ('update', 'customer', '/v1/customers/{customer}',
                              {'customer':'string', 'metadata':'object', 'description':'string'}, ['customer'])
}


def seed():
    customers = {}
    for label, title, channel in [('Indigo','Indigo Studio','retail'),
                                  ('Spruce','Spruce Works','direct'),
                                  ('Grove','Grove Books','retail')]:
        key = 'cus_' + label
        customers[key] = dict(id=key, object='customer', name=title, description=None,
                              metadata=dict(channel=channel))
    invoices = {}
    for number, label, status, total, paid in [
        (208, 'Grove', 'draft', 8750, 0),
        (207, 'Indigo', 'open', 21000, 14000),
        (206, 'Indigo', 'paid', 18500, 18500),
        (205, 'Spruce', 'paid', 26750, 26750),
        (204, 'Indigo', 'draft', 3200, 0),
        (203, 'Indigo', 'open', 12900, 0),
        (202, 'Spruce', 'open', 9800, 0),
        (201, 'Indigo', 'paid', 12000, 12000),
    ]:
        key = 'in_' + str(number)
        invoices[key] = dict(id=key, object='invoice', customer='cus_'+label, status=status,
                             total=total, amount_paid=paid, amount_remaining=total-paid, currency='usd')
    return dict(customer=customers, invoice=invoices)


def describe(oid, detail=False):
    intent, resource, path, params, required = OPS[oid]
    info = dict(stripe_api_operation_id=oid, method='POST' if intent == 'update' else 'GET',
                path=path, summary=f'{intent} {resource}', parameters=params.copy())
    if detail:
        info['required'] = required
        if 'metadata' in params:
            info['parameters']['metadata'] = dict(type='object', additionalProperties={'type':'string'},
                                                  description='New keys merge into existing metadata')
        if 'status' in params:
            info['parameters']['status'] = dict(type='string', enum=['open','draft','paid','void','uncollectible'])
        if 'limit' in params:
            info['parameters']['limit'] = dict(type='integer', minimum=1, maximum=100, default=10)
    return info


def handle(name, args, state):
    if name not in TOOLS:
        raise ValueError('Unsupported operation')
    if name == TOOLS[0]:
        return {'accounts':[ACCOUNT.copy()]}
    if args['stripe_context'] != ACCOUNT['stripe_context'] or args['livemode'] is not False:
        raise ValueError('Only the Beacon sandbox is available')
    if name == 'stripe_api_search':
        terms = args['resource'].lower().rstrip('s').split()
        intent = args['intent'].lower()
        matches = [describe(k) for k, op in OPS.items() if op[0] == intent and op[1] in terms]
        return {'operations':matches[:args.get('limit', 5)]}
    oid = args['stripe_api_operation_id']
    if oid not in OPS:
        raise ValueError('Unknown operation')
    if name == 'stripe_api_details':
        return describe(oid, True)
    intent, resource, _, params, required = OPS[oid]
    if (intent == 'update') != (name == 'stripe_api_write'):
        raise ValueError('Operation method mismatch')
    p = args['parameters']
    if set(required)-p.keys() or p.keys()-params.keys():
        raise ValueError('Invalid parameter names')
    for key, value in p.items():
        if type(value) != {'string':str,'integer':int,'object':dict}[params[key]]:
            raise ValueError('Invalid parameter type')
    if not state:
        state.update(seed())
    table = state[resource]
    if intent == 'list':
        size = p.get('limit', 10)
        if not 1 <= size <= 100:
            raise ValueError('Invalid limit')
        if 'status' in p and p['status'] not in describe(oid,True)['parameters']['status']['enum']:
            raise ValueError('Invalid status')
        rows = [r for r in table.values() if all(k=='limit' or r[k]==v for k,v in p.items())]
        return dict(object='list', data=deepcopy(rows[:size]), has_more=len(rows)>size)
    row = table.get(p[resource])
    if row is None:
        raise ValueError('Unknown record')
    if intent == 'update':
        metadata = p.get('metadata', {})
        if any(type(v) != str for v in metadata.values()) or len(p)==1:
            raise ValueError('Invalid update')
        row['metadata'].update(metadata)
        if 'description' in p:
            row['description'] = p['description']
    return deepcopy(row)
