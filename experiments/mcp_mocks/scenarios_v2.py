"""Hidden goals for the 11 LLM-backed mock servers (generated once into specs/<server>.json)."""
import json
from pathlib import Path

from specs.catalog import SERVERS

PORTS = {name: 8790 + i for i, name in enumerate(SERVERS)}
SYSTEM = {name: s["system"] for name, s in SERVERS.items()}
SCENARIOS = []
for name in SERVERS:
    d = json.loads((Path(__file__).parent / "specs" / f"{name}.json").read_text())
    for i, u in enumerate(d["users"]):
        SCENARIOS.append({"user": f"{name}-{i + 1}", "server": name, "persona": u["persona"], "goals": u["goals"]})
