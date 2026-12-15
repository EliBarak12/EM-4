import unittest
import json
from paired.evaluate import evaluate, summarize, read
from audit import cautions, review, without_count
from reconstruct import predict


class PairedTests(unittest.IsolatedAsyncioTestCase):
    def test_frozen_scores(self):
        clusters,cases=evaluate()
        scores=summarize(clusters,100)["totals"]
        self.assertEqual(len(cases),16)
        for k,hit,covered,aligned in [("original",71,7,19),("evidence",77,10,18)]:
            row=scores[k]
            self.assertEqual((row["calls"],row["details"],row["supported"]),(50,98,78))
            self.assertEqual((row["grounded"],row["complete"],row["aligned"],row["extra"]),(hit,covered,aligned,1))

    async def test_predict(self):
        answers=read("evidence")
        async def fake(prompt):
            self.assertIn("Examine dependencies",prompt)
            view=json.loads(prompt.splitlines()[-1])
            k,=view["traces"]
            return {k:answers[k]}
        self.assertEqual(await predict(read("packet"),fake,"evidence"),answers)

    def test_only_tool_data(self):
        packet=read("packet")
        raw=json.dumps(packet,ensure_ascii=False)
        for s in [q[1] for q in read("questions").values()]+list(read("follow").values()):
            self.assertNotIn(s,raw)
        for view in packet["traces"].values():
            self.assertEqual(set(view),{"server","calls"})

    def test_scoped_limit(self):
        self.assertEqual(without_count("Show the five most recent one-star reviews.",["5"]),
                         "Show the [quantity unknown] most recent one-star reviews.")
        for text in ("List five days of reviews","Find five items for five customers","Find 51 products","List all items."):
            self.assertIsNone(without_count(text,["5"]))
        self.assertIsNone(without_count("Which five shoes?",["5","5"]))

    def test_sql_literals_and_comments(self):
        c={"tool":"read_query","arguments":{"query":"SELECT 'limit 1' AS x /* LIMIT 2 */ -- Limit 3"}}
        self.assertFalse(cautions({"calls":[c]}))
        c["arguments"]["query"]+="\n Limit 10;"
        self.assertEqual(cautions({"calls":[c]})[0]["observed_cap"],"10")

    def test_review_does_not_mutate_predictions(self):
        _,rows=evaluate()
        for k in ("q5","q16"):
            c=rows[k]
            g=c["arms"][1]["guess"]
            before=json.dumps(g)
            out=review(c["view"],g)
            self.assertEqual(before,json.dumps(g))
            self.assertTrue(all("[quantity unknown]" in r["possible_request"] for r in out["requests"]))
            self.assertIsNone(out["true_turn_count"])
        self.assertIn("ambiguous_turns",{w["kind"] for w in cautions(rows["q15"]["view"])})
