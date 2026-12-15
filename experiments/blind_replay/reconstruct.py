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


METHODS = {"original": HERE / "instruction.txt", "evidence": HERE / "paired" / "method.txt"}


async def predict(packet, provider, method="original"):
    instruction = METHODS[method].read_text(encoding="utf-8")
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
    parser.add_argument("--method", choices=sorted(METHODS), default="original")
    parser.add_argument("--review", action="store_true",
                        help="Separate observed parameters from uncertain user claims")
    input_mode = parser.add_mutually_exclusive_group(required=True)
    input_mode.add_argument("--saved", type=Path, help="Read saved predictions for this packet locally")
    input_mode.add_argument("--send-to-model", action="store_true",
                        help="Send only an authorized packet to the configured Claude provider")
    args = parser.parse_args()
    packet = json.loads(args.packet.read_text(encoding="utf-8"))
    if args.saved:
        predictions = json.loads(args.saved.read_text(encoding="utf-8"))
        if set(predictions) != set(packet["traces"]):
            raise ValueError("Predictions do not match packet")
        for key, view in packet["traces"].items():
            validate(view, predictions[key])
    else:
        sys.path.insert(0, str(HERE.parents[1] / "capture"))
        from mcp_capture.insight import llm
        predictions = asyncio.run(predict(packet, llm, args.method))
    if args.review:
        from audit import review
        predictions = {key: review(packet["traces"][key], guess) for key, guess in predictions.items()}
    print(json.dumps(predictions, ensure_ascii=False, indent=2))
