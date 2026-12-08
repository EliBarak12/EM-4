"""Paired bootstrap on requirement recall: is the difference between two formulas real? -> runs/stats.md"""
import json, random
from pathlib import Path
R = Path(__file__).parent / "runs"
j = json.loads((R / "judged.json").read_text())
T = sorted(j)
rec = lambda f: [j[t]["by_formula"][f]["recall"] for t in T]
pairs = [("I4_effects", x) for x in ("I1_names", "I2_args", "I3_full", "I5_steps", "I6_goalrec", "I7_goalrec_effects")] + [("I3_full", "I2_args"), ("I6_goalrec", "I3_full")]
rng = random.Random(0)
out = ["| A vs B | mean recall diff | 95% CI (paired bootstrap, 10k) | P(A<=B) |", "|---|---|---|---|"]
for a, b in pairs:
    d = [x - y for x, y in zip(rec(a), rec(b))]
    bs = sorted(sum(d[rng.randrange(len(d))] for _ in d) / len(d) for _ in range(10000))
    out.append(f"| {a} vs {b} | {sum(d)/len(d):+.1%} | [{bs[250]:+.1%}, {bs[9750]:+.1%}] | {sum(x <= 0 for x in bs)/1e4:.3f} |")
(R / "stats.md").write_text("\n".join(out) + "\n"); print("\n".join(out))
