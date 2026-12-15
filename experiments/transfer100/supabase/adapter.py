import sqlite3
from contextlib import closing
from copy import deepcopy
TOOLS = ['list_projects','get_project','list_tables','execute_sql']
PROJECTS = {
    'orcharddemoprojectuk':dict(name='Orchard', region='eu-west-2',status='ACTIVE_HEALTHY'),
    'marketdemoprojecteu':dict(name='Market', region='eu-central-1',status='ACTIVE_HEALTHY')
}
TABLES={
    "orders":[("order_no","integer"),("city","text"),("status","text"),("total_gbp","numeric")],
    "products":[("sku","text"),("name","text"),("stock","integer")],
}
SEED = {
    'orcharddemoprojectuk':{
        "orders":[[881,"Bristol","paid",57.50],[882,"Leeds","pending",34],[883,"Bristol","pending",125],
                  [884,"Leeds","paid",91],[885,"Bristol","paid",82.25],[886,"Bath","paid",70],
                  [887,"Leeds","refunded",59],[888,"Leeds","paid",25.50],[889,"Bath","pending",100]],
        "products":[["P12","Plum jam",32],["P15","Apple jelly",19],["P18","Berry syrup",7],
                    ["P20","Apricot jam",20],["P22","Cherry juice",52]]},
    'marketdemoprojecteu':{
        "orders":[[171,"London","paid",49.75]],"products":[["M15","Tea",42]]}
}

def restrict(action, arg1, arg2, db, source):
    if action == sqlite3.SQLITE_SELECT or (action == sqlite3.SQLITE_READ and arg1 in TABLES):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 in ("count","sum","min","max","avg","round"):
        return sqlite3.SQLITE_OK
    if arg1=="products" and (action==sqlite3.SQLITE_INSERT or (action==sqlite3.SQLITE_UPDATE and arg2=="stock")):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY

def execute(rows, sql):
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as conn:
        conn.row_factory=sqlite3.Row
        conn.execute("CREATE TABLE orders (order_no INTEGER PRIMARY KEY,city TEXT,status TEXT,total_gbp NUMERIC)")
        conn.execute("CREATE TABLE products (sku TEXT PRIMARY KEY NOT NULL,name TEXT NOT NULL,stock INTEGER NOT NULL CHECK(stock>=0))")
        conn.executemany("INSERT INTO orders VALUES (?,?,?,?)", rows["orders"])
        conn.executemany("INSERT INTO products VALUES (?,?,?)",rows["products"])
        conn.set_authorizer(restrict)
        conn.set_progress_handler(lambda: 1,100000)
        try:
            cursor=conn.execute(sql)
            result=[dict(row) for row in cursor.fetchall()]
            if cursor.rowcount>=0:
                if not cursor.description:
                    result=[dict(affected_rows=cursor.rowcount)]
                rows["products"]=[list(row) for row in conn.execute("SELECT * FROM products")]
            return result
        except sqlite3.Error as err:
            raise ValueError(str(err)) from err

def handle(name,args,state):
    if name not in TOOLS:
        raise ValueError("Unsupported tool")
    if name=="list_projects":
        return [dict(id=k,name=v["name"]) for k,v in PROJECTS.items()]
    pid=args.get("id",args.get("project_id"))
    if pid not in PROJECTS:
        raise ValueError("Unknown project")
    if name=="get_project":
        return dict(id=pid,**PROJECTS[pid])
    rows=state.setdefault(pid,deepcopy(SEED[pid]))
    if name=="list_tables":
        result=[]
        if "public" in args.get("schemas",["public"]):
            for table,cols in TABLES.items():
                entry=dict(name="public."+table,rows=len(rows[table]))
                if args.get("verbose"):
                    entry.update(columns=[dict(name=c,data_type=t) for c,t in cols],primary_keys=[cols[0][0]],foreign_key_constraints=[])
                result.append(entry)
        return dict(tables=result)
    return execute(rows,args["query"])
