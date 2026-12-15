"""Re-use the paired study metrics and masks with a new directory of observations."""
import json
from collections import Counter
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from paired.evaluate import evaluate, summarize

DATA = HERE / "data"
NAMES = {"crm":"CRM", "erp":"ERP", "water":"AVEVA Connect", "sentry":"Sentry",
         "metabase":"Metabase", "intercom":"Intercom"}


def by_server(cases):
    rows={}
    for name in NAMES:
        group=[c for c in cases.values() if c["view"]["server"]==name]
        rows[name]=[sum((Counter(c["arms"][a]["totals"]) for c in group),Counter()) for a in (0,1)]
    return rows


if __name__=="__main__":
    clusters,cases=evaluate(DATA)
    print(json.dumps(summarize(clusters),indent=2))
    for name,(a,b) in by_server(cases).items():
        print(name, "calls", b["calls"],"supported", b["supported"],"total", b["details"],
              "matched", (a["recovered"],b["recovered"]), "extra",(a["extra"],b["extra"]))
