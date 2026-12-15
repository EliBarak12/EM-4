"""Create a new masked comparison for a fresh pair of predictions."""
from pathlib import Path
import json
import secrets


def blind(mapping, data):
    mask={k:secrets.randbelow(2) for k in sorted(set(mapping.values()))}
    review={}
    for case,key in mapping.items():
        review[case]={}
        for i,side in enumerate("XY"):
            review[case][side]=[{"calls":r["calls"], "prompt":r["prompt"]}
                                for r in data[mask[key]^i][key]["requests"]]
    return mask,review


if __name__=="__main__":
    data=[json.loads(Path(name,"predictions.json").read_text()) for name in ("first","second")]
    mask, review=blind(json.loads(Path("private_map.json").read_text()),data)
    with open("mask.json","x") as f:
        json.dump(mask,f,indent=2)
    with open("blind.json","x") as f:
        json.dump(review,f,indent=2)
