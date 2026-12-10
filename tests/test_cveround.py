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
    ("acme", "Rocket Pro", 2, 2),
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
    answer("acme", "Rocket Pro", "Rocket", existing="acme/rocket"),   # an edition of a product TAX has
    answer("acme", "Rocket", "Rocket"),                               # its key is in TAX: not named
    answer("acme", "Thing", "Thing"),                                 # the name of a product in TAX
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
                w.writerow([cna, cna.title(), "acme" if cna == "acme" else "", name, cna, records, without, "", "", "",
                            f"CVE-2025-{len(name):04d}"])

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
        self.assertEqual(by["Rocket Pro"], ("existing", "acme/rocket"))
        self.assertEqual(by["Box"], ("new", "newco/box"))
        for name in ("Thing", "Rocket", "Multiple Products", "Gizmo", "Ghost", "Silent", "Elsewhere"):
            self.assertEqual(by[name][0], "apart", name)
        reasons = {r["name"]: r["reason"] for r in got["rows"]}
        self.assertTrue(reasons["Silent"].startswith("no answer"))
        self.assertEqual(reasons["Thing"], "the name is in TAX already: other/thing")
        self.assertTrue(reasons["Rocket"].startswith("the key is in TAX already"))
        self.assertTrue(reasons["Multiple Products"].startswith("no product"))
        self.assertTrue(reasons["Gizmo"].startswith("no kind"))
        self.assertTrue(reasons["Ghost"].startswith("the existing key is not in TAX"))
        self.assertTrue(reasons["Elsewhere"].startswith("the existing key is of another publisher"))

    def test_the_numbers(self):
        n = cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)["numbers"]
        self.assertEqual(n["outcome"], {"new": 2, "alias": 1, "existing": 1, "apart": 7})
        self.assertEqual((n["publishers_found"], n["publishers_new"]), (1, 1))
        self.assertEqual(n["new_named_in_tax"], [])    # a name that is in TAX is set apart
        self.assertEqual(n["kinds"]["device"], {"records": 8, "without_version": 5})

    def test_the_outcome_file(self):
        cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)
        with (self.tmp / "out/outcomes.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(tuple(rows[0]), cveround.OUTCOME_HEAD)
        self.assertEqual(len(rows), len(QUESTION))
        self.assertIn("Publishers: 1 found", (self.tmp / "out/report.md").read_text())


class AliasTest(Base):
    def test_the_key_of_a_name_becomes_an_alias_of_its_product(self):
        rows = {r["name"]: r for r in cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out",
                                                      self.tmp)["rows"]}
        self.assertEqual(rows["Launcher 2.0"]["alias"], "acme/launcher-2-0")   # on the new product
        self.assertEqual(rows["Rocket Pro"]["alias"], "acme/rocket-pro")       # on the product TAX has
        self.assertEqual(rows["Launcher"]["alias"], "")                        # its own key is no alias
        self.assertEqual(rows["Gizmo"]["alias"], "")                           # apart: nothing

    def test_a_name_that_only_adds_a_version_is_no_alias(self):
        for key, alias in (("acme/studio", "acme/studio-2022-version-17-11"), ("acme/server", "acme/server-2019-cu-29"),
                           ("acme/kit", "acme/kit-v1-21"), ("acme/switch-x", "acme/switch-v5-x"),
                           ("acme/sso-mendix-10-compatible", "acme/sso-mendix-10-12-compatible")):
            self.assertTrue(cveround.only_version(key, alias, "software"), alias)
        self.assertTrue(cveround.only_version("acme/switch", "acme/switch-v5", "device"))
        for key, alias, kind in (("acme/xps-9315", "acme/xps-13-9315", "device"),        # a model name
                                 ("acme/switch", "acme/switch-32m-v5-x", "device"),       # a variant
                                 ("acme/server", "acme/server-core-2019", "software"),     # another word
                                 ("acme/studio", "other/studio-2022", "software"),         # another publisher
                                 ("acme/studio", "acme/studio", "software")):
            self.assertFalse(cveround.only_version(key, alias, kind), alias)

    def test_a_program_name_with_a_number_its_key_lacks_names_a_release(self):
        for key, alias in (("acme/directory-server", "acme/directory-server-12-4-for-rhel-9"),
                           ("acme/virtualization", "acme/rhel-9-cnv-4-14"),
                           ("acme/linux", "acme/linux-8-6-extended-update-support")):
            self.assertTrue(cveround.names_a_release(key, alias, "software"), alias)
            self.assertTrue(cveround.names_a_release(key, alias, "operating-system"), alias)
        for key, alias, kind in (("acme/router-v2", "acme/router-v2-0", "device"),        # a model name
                                 ("acme/mysql", "acme/mysql-server", "software"),          # no number
                                 ("acme/certification-9", "acme/certification-program-9", "software"),
                                 ("acme/linux", "acme/linux-core", "software")):
            self.assertFalse(cveround.names_a_release(key, alias, kind), alias)


    def test_a_version_of_the_key_or_an_alias_is_no_alias(self):
        write(self.tmp, "products/acme/os-11.yaml", "key: acme/os-11\npublisher: acme\nname: OS 11\nkind: software\n")
        write(self.tmp, "products/acme/drive.yaml",
              "key: acme/drive\npublisher: acme\nname: Drive\nkind: device\naliases:\n- acme/drive-s200-pn\n")
        question = [{"cna": "acme", "name": n, "records": "1", "without_version": "0"}
                    for n in ("OS 11 version 24H2", "Drive V6.4", "Drive S200 PN V9.8", "Drive S200 PN 2", "OS 11 Pro")]
        answers = {("acme", n): answer("acme", n, "", kind=k, existing=e) for n, k, e in (
            ("OS 11 version 24H2", "software", "acme/os-11"), ("Drive V6.4", "device", "acme/drive"),
            ("Drive S200 PN V9.8", "device", "acme/drive"), ("Drive S200 PN 2", "device", "acme/drive"),
            ("OS 11 Pro", "software", "acme/os-11"))}
        rows = {r["name"]: r for r in cveround.outcomes(question, answers, cveround.Data(self.tmp))}
        for name in ("OS 11 version 24H2", "Drive V6.4", "Drive S200 PN V9.8"):  # TAX-98
            self.assertEqual((rows[name]["outcome"], rows[name]["alias"]), ("existing", ""), name)
        self.assertEqual(rows["Drive S200 PN 2"]["alias"], "acme/drive-s200-pn-2", "a number on a device is a model")
        self.assertEqual(rows["OS 11 Pro"]["alias"], "acme/os-11-pro", "an edition is another name")

    def test_a_long_name_gives_no_alias_and_no_key(self):
        name = "Launcher " + "with a very long description of what the name covers " * 2
        q, a = self.tmp / "q.csv", [*ANSWERS, answer("acme", name, "Launcher", kind="device"),
                                   answer("acme", name + "!", name, kind="device")]
        with q.open("a", encoding="utf-8", newline="") as f:
            for n in (name, name + "!"):
                csv.writer(f, delimiter=";").writerow(["acme", "Acme", "acme", n, "acme", 1, 0, "", "", "", "CVE-2025-0001"])
        rows = {r["name"]: r for r in cveround.check(q, self.answers(a), self.tmp / "out", self.tmp)["rows"]}
        self.assertEqual((rows[name]["outcome"], rows[name]["alias"]), ("alias", ""))
        self.assertEqual(rows[name + "!"]["outcome"], "apart")
        self.assertTrue(rows[name + "!"]["reason"].startswith("no key: "))


class ServiceTest(Base):
    """TP6: a service whose provider decides the version is no product; a new software product of which
    no record gives a version needs the answer that it is not such a service."""

    def outcome(self, **extra):
        q = self.tmp / "q.csv"
        with q.open("a", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter=";").writerow(["acme", "Acme", "acme", "Portal", "acme", 3, 3, "", "", "", "CVE-2025-0006"])
        a = [*ANSWERS, {**answer("acme", "Portal", "Portal"), **extra}]
        rows = {r["name"]: r for r in cveround.check(q, self.answers(a), self.tmp / "out", self.tmp)["rows"]}
        return rows["Portal"]

    def test_no_version_and_no_answer_is_set_apart(self):
        row = self.outcome()
        self.assertEqual(row["outcome"], "apart")
        self.assertTrue(row["reason"].startswith("TP6 not answered"))

    def test_a_program_the_consumer_installs_is_a_product(self):
        self.assertEqual(self.outcome(service="no")["outcome"], "new")
        self.assertEqual(self.outcome(service="consumer")["service"], "consumer")

    def test_a_service_of_the_provider_is_no_product(self):
        row = self.outcome(service="provider")
        self.assertEqual(row["outcome"], "apart")
        self.assertTrue(row["reason"].startswith("no product: TP6"))

    def test_a_device_needs_no_answer(self):
        self.assertEqual(self.outcome(kind="device")["outcome"], "new")


class WriteTest(Base):
    def files(self):
        cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)
        return cveround.write(self.tmp / "out/outcomes.csv", self.tmp / "out", self.tmp)["files"]

    def test_a_new_product_names_the_record(self):
        files = self.files()
        launcher = yaml.safe_load(files["products/acme/launcher.yaml"])
        page = "https://www.cve.org/CVERecord?id=CVE-2025-0008"
        self.assertEqual(launcher, {"key": "acme/launcher", "publisher": "acme", "name": "Launcher", "kind": "device",
                                    "source": page, "versions": {"source": page}, "aliases": ["acme/launcher-2-0"]})

    def test_a_new_product_has_its_name_without_the_brand(self):
        """Rule 8 of the fill (TAX-101): the name of a new product stands without the brand of its publisher at its start."""
        row = {"outcome": "new", "record": "CVE-2025-0099", "publisher_in_tax": "yes", "publisher": "acme",
               "publisher_name": "Acme", "without_version": 0, "records": 1, "kind": "software", "key": "acme/sled",
               "product": "Acme Sled", "alias": ""}
        sled = yaml.safe_load(cveround.files_of([row], self.tmp)["products/acme/sled.yaml"])
        self.assertEqual(sled["name"], "Sled")

    def test_a_device_without_a_version_has_its_updates_assumed(self):
        box = yaml.safe_load(self.files()["products/newco/box.yaml"])
        self.assertEqual(box["versions"], {"assumed": True, "listed": box["source"]})

    def test_a_new_publisher(self):
        pub = yaml.safe_load(self.files()["publishers/newco.yaml"])
        self.assertEqual((pub["key"], pub["name"]), ("newco", "Newco GmbH"))
        self.assertTrue(pub["source"].startswith("https://www.cve.org/CVERecord?id="))

    def test_an_alias_is_added_to_a_product_of_tax(self):
        rocket = yaml.safe_load(self.files()["products/acme/rocket.yaml"])
        self.assertEqual(rocket["aliases"], ["acme/rocket-pro"])
        self.assertEqual(rocket["identifiers"][0]["cpe"], "cpe:2.3:a:acme:rocket")   # the rest stays

    def test_with_aliases_keeps_the_file(self):
        text = "key: a/b\naliases:\n- a/c\nidentifiers: []\n"
        self.assertEqual(cveround.with_aliases(text, ["a/d"]), "key: a/b\naliases:\n- a/c\n- a/d\nidentifiers: []\n")
        self.assertEqual(cveround.with_aliases("key: a/b\naliases: []\n", ["a/d"]), "key: a/b\naliases:\n- a/d\n")
        self.assertEqual(cveround.with_aliases("key: a/b", ["a/d"]), "key: a/b\naliases:\n- a/d\n")

    def test_the_count_is_made_before_writing(self):
        cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)
        r = cveround.write(self.tmp / "out/outcomes.csv", self.tmp / "out", self.tmp, into=True)
        self.assertEqual((r["new"], r["extended"]), (2, 1))

    def test_the_ceiling_of_a_pull_request(self):
        cveround.check(self.tmp / "q.csv", self.answers(ANSWERS), self.tmp / "out", self.tmp)
        with self.assertRaises(SystemExit):
            cveround.write(self.tmp / "out/outcomes.csv", self.tmp / "out", self.tmp, limit=2)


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
