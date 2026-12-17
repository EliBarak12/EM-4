"""Re-execute only the fixed mock operations. No model, network, or live accounts."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copy2

from freeze import ROOT, SERVICES, collect, read


def canonical(trace):
    """Keep type and repeated-token relationships within each result.
    Independent proxy invocations may generate different salts for the same trace.
    """

    def normalize(result):
        labels = {}

        def label(match):
            token = match.group(0)
            return labels.setdefault(token, f"[{match[1]}:{len(labels)}]")

        return re.sub(
            r"\[(PHONE|CARD|EMAIL|SECRET):[a-f0-9]{10}\]",
            label,
            json.dumps(result, sort_keys=True),
        )

    return dict(
        trace,
        calls=[dict(call, result=normalize(call["result"])) for call in trace["calls"]],
    )


def verify(src, actual, normalize=False):
    tools, traces, mapping = actual
    assert tools == read(src / "tools.json"), (src.name, "tools")
    expected, keys = read(src / "traces.json"), read(src / "map.json")
    if not normalize:
        assert traces == expected and mapping == keys, (src.name, "strict")
        return 0
    assert set(keys) == set(mapping)
    differences = 0
    for i, key in keys.items():
        before, after = expected[key], traces[mapping[i]]
        assert canonical(before) == canonical(after), (src.name, i, "content")
        differences += before != after
    return differences


def replay(service, normalize=False):
    src = ROOT / service
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp) / service
        work.mkdir()
        for name in ("adapter.py", "tools.json"):
            copy2(src / name, work)
        for batch in sorted(src.glob("actions*.json"), key=lambda p: int(p.stem[7:])):
            copy2(batch, work)
            subprocess.run(
                [sys.executable, str(ROOT / "run.py")],
                cwd=work,
                input=batch.read_bytes(),
                stdout=subprocess.DEVNULL,
                check=True,
                timeout=180,
            )
        count = verify(src, collect(work), normalize)
    return f"{service} OK ({count} traces with changed redaction tokens)"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--normalize-redactions", action="store_true")
    args = ap.parse_args()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(
            lambda service: replay(service, args.normalize_redactions), SERVICES
        ):
            print(result, flush=True)
