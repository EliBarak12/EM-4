"""Check fresh execution against archived calls. Same-day check for moving demo clocks."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent / "data"


def load(root):
    data=json.loads((root/"packet.json").read_text())
    mapping=json.loads((root/"private_map.json").read_text())
    return data["catalogs"],{q:data["traces"][k] for q,k in mapping.items()}


def normalized(result):
    # Some tool text contains unquoted placeholders inserted over UNIX timestamps.
    text=json.loads(json.dumps(result))
    for c in text["content"]:
        if c["type"]=="text":
            c["text"]=re.sub(r'("(?:created_at|updated_at)"\s*:\s*)(?:\[PHONE:[a-f0-9]+\]|"[0-9T:.Z-]+")',
                             r'\1"clock"',c["text"])
    return text


def check(folder):
    catalog,original=load(ROOT)
    new,replay=load(folder)
    assert catalog==new and original.keys()==replay.keys()
    n=diff=0
    for q,view in original.items():
        fresh=replay[q]
        assert view["server"]==fresh["server"]
        for a,b in zip(view["calls"],fresh["calls"],strict=True):
            assert all(a[k]==b[k] for k in ("arguments","tool","error"))
            n+=1
            if a["result"]!=b["result"]:
                assert view["server"] in ("intercom","metabase")
                assert normalized(a["result"])==normalized(b["result"])
                diff+=1
    return n,diff


if __name__=="__main__":
    print("Calls verified and clock-only differences",check(Path(".")))
