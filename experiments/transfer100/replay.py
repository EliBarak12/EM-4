"""Re-execute only the fixed mock operations. No model, network, or live accounts."""
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copy2

from freeze import ROOT, SERVICES, collect, read


def replay(service):
    src = ROOT / service
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp) / service
        work.mkdir()
        for name in ("adapter.py", "tools.json"):
            copy2(src / name, work)
        for batch in sorted(src.glob("actions*.json"), key=lambda p: int(p.stem[7:])):
            copy2(batch, work)
            subprocess.run([sys.executable, str(ROOT / "run.py")], cwd=work,
                           input=batch.read_bytes(), stdout=subprocess.DEVNULL,
                           check=True, timeout=180)
        for name, actual in zip(("tools", "traces", "map"), collect(work)):
            assert actual == read(src / (name + ".json")), (service, name)
    return service + " OK"


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(replay, SERVICES):
            print(result, flush=True)
