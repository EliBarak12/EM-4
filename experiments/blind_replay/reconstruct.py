"""Blind packet reconstruction using the existing provider, with local validation."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def validate(view, guess):
    if not isinstance(guess, dict) or set(guess) != {"requests", "unknown"}:
        raise ValueError("expected requests and unknown")
    if not isinstance(guess["unknown"], list) or not all(isinstance(s, str) for s in guess["unknown"]):
        raise ValueError("invalid uncertainty list")
    if not isinstance(guess["requests"], list):
        raise ValueError("missing requests")
    for i, req in enumerate(guess["requests"]):
        if not isinstance(req, dict) or set(req) != {"prompt", "calls", "boundary"}:
            raise ValueError("unexpected fields")
        if req["prompt"] is not None and not (isinstance(req["prompt"], str) and req["prompt"].strip()):
            raise ValueError("invalid paraphrase")
        if req["boundary"] not in ({"likely","uncertain"} if i else {"first"}):
            raise ValueError("invalid boundary")
        calls = req["calls"]
        if (not isinstance(calls, list) or not calls or
                not all(type(x) is int and 1 <= x <= len(view["calls"]) for x in calls)
                or calls != sorted(set(calls))):
            raise ValueError("invalid citations")


async def predict(packet, provider):
    instruction = (HERE / "instruction.txt").read_text()
    predictions = {}
    for key, view in packet["traces"].items():
        server = view["server"]
        one = {"catalogs": {server: packet["catalogs"][server]}, "traces": {key: view}}
        result = await provider(instruction + '\nWrap the JSON object under a single "result" key.\n'
                                + json.dumps(one, ensure_ascii=False))
        if not isinstance(result, dict) or set(result) != {key}:
            raise ValueError(f"Invalid prediction for {key}")
        validate(view, result[key])
        predictions[key] = result[key]
    return predictions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    parser.add_argument("--send-to-model", action="store_true", required=True,
                        help="Send only an authorized packet to the configured Claude provider")
    args = parser.parse_args()
    sys.path.insert(0, str(HERE.parents[1] / "capture"))
    from mcp_capture.insight import llm
    packet = json.loads(args.packet.read_text())
    print(json.dumps(asyncio.run(predict(packet, llm)), ensure_ascii=False, indent=2))
