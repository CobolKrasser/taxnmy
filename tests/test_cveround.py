"""The answers to the question of the second CVE round: tools/cveround.py."""

import csv
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
FIXED = REPO / "referee/testset/data"  # the fixed data of the test set (TAX-56)
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import cveround  # noqa: E402
import importer  # noqa: E402
from test_census import dataset, write  # noqa: E402

QUESTION = [
    # cna, name, records, without a version
    ("acme", "Launcher", 3, 1),
    ("acme", "Launcher 2.0", 1, 0),
    ("acme", "Rocket 3", 2, 2),
    ("acme", "Rocket", 1, 0),
    ("acme", "Multiple Products", 1, 1),
    ("acme", "Gizmo", 1, 0),
    ("acme", "Ghost", 1, 0),
    ("acme", "Silent", 1, 0),
    ("acme", "Elsewhere", 1, 0),
    ("acme", "Thing", 1, 0),
    ("newco", "Box", 4, 4),
]


def answer(cna, name, product, kind="software", existing="", publisher="acme"):
    return {"cna": cna, "name": name, "publisher": publisher, "product": product, "existing": existing,
            "kind": kind, "reason": "the description says so"}


ANSWERS = [
    answer("acme", "Launcher", "Launcher", kind="device"),
    answer("acme", "Launcher 2.0", "Launcher", kind="device"),        # a version of a new product
    answer("acme", "Rocket 3", "Rocket", existing="acme/rocket"),     # a version of a product TAX has
    answer("acme", "Rocket", "Rocket"),                               # its key is in TAX: not named
    answer("acme", "Thing", "Thing"),                                 # new, with the name of a product in TAX
    answer("acme", "Multiple Products", ""),                          # no product
    answer("acme", "Gizmo", "Gizmo", kind="gadget"),                  # no kind of the three
    answer("acme", "Ghost", "Ghost", existing="acme/ghost"),          # a key TAX does not have
    answer("acme", "Elsewhere", "Elsewhere", existing="other/thing"), # a key of another publisher
    answer("newco", "Box", "Box", kind="device", publisher="Newco GmbH"),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        dataset(self.tmp)
        write(self.tmp, "publishers/other.yaml", "key: other\nname: Other\nsource: https://other.example/\naliases: []\n")
        write(self.tmp, "products/other/thing.yaml", "key: other/thing\npublisher: other\nname: Thing\nkind: software\n")
        with (self.tmp / "q.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(importer.QUESTION_HEAD)
            for cna, name, records, without in QUESTION:
                w.writerow([cna, cna.title(), "acme" if cna == "acme" else "", name, cna, records, without, "", "", ""])

    def answers(self, rows, name="a.jsonl"):
        path = self.tmp / name
        path.write_text("".join(json.dumps(a) + "\n" for a in rows) + "not json\n", encoding="utf-8")
        return path


class CheckTest(Base):
    def test_one_outcome_per_name(self):
        got = cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)
        by = {r["name"]: (r["outcome"], r["key"]) for r in got["rows"]}
        self.assertEqual(by["Launcher"], ("new", "acme/launcher"))
        self.assertEqual(by["Launcher 2.0"], ("alias", "acme/launcher"))
        self.assertEqual(by["Rocket 3"], ("existing", "acme/rocket"))
        self.assertEqual(by["Box"], ("new", "newco/box"))
        self.assertEqual(by["Thing"], ("new", "acme/thing"))
        for name in ("Rocket", "Multiple Products", "Gizmo", "Ghost", "Silent", "Elsewhere"):
            self.assertEqual(by[name][0], "apart", name)
        reasons = {r["name"]: r["reason"] for r in got["rows"]}
        self.assertTrue(reasons["Silent"].startswith("no answer"))
        self.assertTrue(reasons["Rocket"].startswith("the key is in TAX already"))
        self.assertTrue(reasons["Gizmo"].startswith("no kind"))
        self.assertTrue(reasons["Ghost"].startswith("the existing key is not in TAX"))
        self.assertTrue(reasons["Elsewhere"].startswith("the existing key is of another publisher"))

    def test_the_numbers(self):
        n = cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)["numbers"]
        self.assertEqual(n["outcome"], {"new": 3, "alias": 1, "existing": 1, "apart": 6})
        self.assertEqual((n["publishers_found"], n["publishers_new"]), (1, 1))
        self.assertEqual(n["new_named_in_tax"], ["acme/thing"])    # a product of another publisher has the name
        self.assertEqual(n["kinds"]["device"], {"records": 8, "without_version": 5})

    def test_the_outcome_file(self):
        cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)
        with (self.tmp / "out/outcomes.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(tuple(rows[0]), cveround.OUTCOME_HEAD)
        self.assertEqual(len(rows), len(QUESTION))
        self.assertIn("Publishers: 1 found", (self.tmp / "out/report.md").read_text())


class CompareTest(Base):
    def test_names_with_the_same_answer_in_every_run(self):
        other = [dict(a) for a in ANSWERS]
        other[0]["kind"] = "software"            # Launcher differs
        runs = [self.answers(ANSWERS, "1.jsonl"), self.answers(ANSWERS, "2.jsonl"), self.answers(other, "3.jsonl")]
        got = cveround.compare(self.tmp / "q.csv", runs, self.tmp)
        self.assertEqual((got["names"], got["same"]), (11, 10))


class NoBrandTest(unittest.TestCase):
    """TG4: the code names no publisher of the dataset."""

    def test_no_publisher_name_in_the_code(self):
        code = (REPO / "tools/cveround.py").read_text().lower()
        for f in (FIXED / "publishers").glob("*.yaml"):  # a fixed list, not the data (TAX-56)
            p = yaml.safe_load(f.read_text())
            for n in {p["key"].replace("-", " "), p["name"]}:
                if len(n) >= 4:
                    self.assertIsNone(re.search(rf"(?<![\w-]){re.escape(n.lower())}(?![\w-])", code), n)


if __name__ == "__main__":
    unittest.main()
