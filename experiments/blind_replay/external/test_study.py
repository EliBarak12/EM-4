import json
import unittest
from results import DATA, evaluate, by_server, Counter
from low import low_score
from check_replay import load
from field_report import make


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.clusters,self.cases = evaluate(DATA)

    def test_counts(self):
        self.assertEqual(len(self.clusters),22)
        self.assertEqual(len(self.cases),24)
        self.assertEqual(Counter(len(s) for c in self.cases.values() for s in c["scopes"]),{0:1,1:22,2:5,3:1,4:1})
        for arm,want in enumerate([(53,51,4,26),(57,55,5,27)]):
            rows=sum((group[arm] for group in self.clusters),Counter())
            self.assertEqual(tuple(rows[k] for k in ("calls","turns","details","supported","complete")),(39,30,111,56,3))
            self.assertEqual(tuple(rows[k] for k in ("recovered","grounded","extra","aligned")),want)
            self.assertFalse(any(len(c["criteria"][0])==len(c["arms"][arm]["grade"]["hits"][0]) for c in self.cases.values()))

    def test_identical_inputs(self):
        for x,y in [("q7","q8"),("q13","q14")]:
            a,b=self.cases[x],self.cases[y]
            self.assertEqual(a["view"],b["view"])
            self.assertNotEqual(a["original"],b["original"])
            self.assertNotEqual(a["answers"],b["answers"])
            for arm in range(2):
                self.assertEqual(a["arms"][arm]["guess"],b["arms"][arm]["guess"])

    def test_views(self):
        cat,views=load(DATA)
        self.assertEqual(sum(map(len,cat.values())),22)
        self.assertEqual(set(cat),set(by_server(self.cases)))
        for v in views.values():
            self.assertEqual(set(v),{"server","calls"})
            for c in v["calls"]:
                self.assertFalse(c["error"])
                self.assertIn(c["tool"],[t["name"] for t in cat[v["server"]]])
        for packet in ["packet.json","low_packet.json"]:
            raw=(DATA/packet).read_text()
            for c in self.cases.values():
                for s in c["original"]:
                    self.assertNotIn(s,raw)

    def test_level_one(self):
        totals,rows=low_score(self.cases)
        self.assertEqual((totals["details"],totals["recovered"],totals["extra"],totals["complete"]),(111,48,3,2))
        self.assertNotIn("nia@example.test",json.dumps(rows["q21"]["view"]))
        self.assertTrue(all("result" not in call for row in rows.values() for call in row["view"]["calls"]))

    def test_local_updates(self):
        c=self.cases["q24"]["view"]["calls"]
        self.assertEqual([x["tool"] for x in c],["list_tickets","update_ticket"])
        self.assertEqual(c[-1]["arguments"]["state_category"],"resolved")
        self.assertIn('"open": false',c[-1]["result"]["content"][0]["text"])

    def test_report(self):
        html=make()
        self.assertEqual(html.count("<article "),24)
        self.assertEqual(html.count("<section>"),30)
        self.assertEqual(html.count("<details>"),html.count("</details>"))
        self.assertNotIn("<script",html)
        self.assertIn("48 / 111",html)
