"""The order number of the manufacturer (TAX-69): tools/ordernumbers.py on made-up CSAF advisories and dataset,
without network. No test reads products/ or publishers/ of the repository (TAX-56)."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import lint  # noqa: E402
import ordernumbers  # noqa: E402

OWN = "https://acme.example/.well-known/csaf/provider-metadata.json"
CISA = "https://cisa.example/.well-known/csaf/provider-metadata.json"
OTHER = "https://cert.example/.well-known/csaf/provider-metadata.json"
DATA = {"version": 1, "addresses": [{"url": OWN, "role": "vendor"}, {"url": CISA, "role": "coordinator"},
                                    {"url": OTHER, "role": "coordinator"}],
        "reissues": [CISA]}


def branch(name, *, model=(), skus=(), serial=(), below=()):
    helper = {}
    if model:
        helper["model_numbers"] = list(model)
    if skus:
        helper["skus"] = list(skus)
    if serial:
        helper["serial_numbers"] = list(serial)
    node = {"category": "product_name", "name": name}
    if helper:
        node["product"] = {"name": name, "product_id": name, "product_identification_helper": helper}
    if below:
        node["branches"] = list(below)
    return node


def advisory(*products, vendor="Acme"):
    return {"document": {"csaf_version": "2.0", "publisher": {"name": vendor}},
            "product_tree": {"branches": [{"category": "vendor", "name": vendor, "branches": list(products)}]}}


DOCS = [
    (OWN, "https://acme.example/csaf/a-1.json", advisory(
        branch("Switch X1 (AB1-0001)", model=["AB1-0001"]),          # the number also in the name, as Siemens does
        branch("Switch X1 (AB1-0002)", model=["AB1-0002"]),          # a second model of the same product
        branch("Card 9", model=["NC-9"]),                            # a part, at two products
        branch("Gateway", model=["GW-1*", "GW 2 series", "GWxx3", "GW5xi", "GateSoft"], skus=["GW-4"]),
        branch("Panel 5", serial=["SN-555"], below=[
            {"category": "product_version", "name": "1.0",
             "product": {"name": "Panel 5 1.0", "product_id": "p5",
                         "product_identification_helper": {"skus": ["1077860"]}}}]),
        branch("Ghost 7", model=["GH-7"]),                           # not in TAX
        branch("Box Old", model=["BX-1"]),                           # the long form of an alias of acme/box
    )),
    (CISA, "https://cisa.example/csaf/icsa-1.json", advisory(
        branch("UPS 1", model=["NC-9"]),
        branch("Switch X1", model=["AB1-0001"]),                     # also named by CISA: the own advisory is the source
        branch("Router R2", model=["RT-2"]),
    )),
    (OTHER, "https://cert.example/csaf/wid-1.json", advisory(
        branch("Router R3", skus=["RT-3"]),                          # only another coordinator names it
    )),
]


def product(key, identifiers="identifiers: []\n", aliases="aliases: []\n"):
    pub, part = key.split("/")
    return (f"key: {key}\npublisher: {pub}\nname: {part.replace('-', ' ').title()}\nkind: device\n"
            f"source: {OWN}\nversions:\n  source: {OWN}\n{identifiers}{aliases}")


class OrderNumbersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "data"
        shutil.copytree(REPO / "schema", self.root / "schema")
        self.write("publishers/acme.yaml", "key: acme\nname: Acme\nsource: https://acme.example/\naliases: []\n")
        self.write("products/acme/switch-x1.yaml", product(
            "acme/switch-x1", identifiers="identifiers:\n- cpe: cpe:2.3:h:acme:switch_x1\n  source: https://nvd.example/\n"))
        self.write("products/acme/card-9.yaml", product("acme/card-9"))
        self.write("products/acme/ups-1.yaml", product("acme/ups-1"))
        self.write("products/acme/gateway.yaml", product("acme/gateway"))
        self.write("products/acme/panel-5.yaml", product("acme/panel-5", identifiers=""))
        self.write("products/acme/box.yaml", product("acme/box", aliases="aliases:\n- acme/box-old\n"))
        self.write("products/acme/router-r2.yaml", product("acme/router-r2"))
        self.write("products/acme/router-r3.yaml", product("acme/router-r3"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def read(self, rel):
        return yaml.safe_load((self.root / rel).read_text(encoding="utf-8"))

    def numbers(self, key):
        return [(i["ordernumber"], i["source"]) for i in self.read(f"products/{key}.yaml").get("identifiers") or []
                if "ordernumber" in i]

    def run_round(self, write=True):
        return ordernumbers.run(self.root, self.tmp / "out", iter(DOCS), write=write, data=DATA)

    def test_a_product_carries_every_number_that_points_only_to_it(self):
        """Every number of every model, with the advisory as source; the manufacturer's own before CISA."""
        self.run_round()
        own = "https://acme.example/csaf/a-1.json"
        self.assertEqual(self.numbers("acme/switch-x1"), [("AB1-0001", own), ("AB1-0002", own)])
        self.assertEqual(self.numbers("acme/router-r2"), [("RT-2", "https://cisa.example/csaf/icsa-1.json")])
        self.assertEqual(self.numbers("acme/panel-5"), [("1077860", own)], "a SKU of a branch below the product")

    def test_limit_1_a_number_at_two_products_goes_onto_none_and_is_listed(self):
        got = self.run_round()
        self.assertEqual(self.numbers("acme/card-9"), [])
        self.assertEqual(self.numbers("acme/ups-1"), [])
        self.assertEqual(got["several"], {"NC-9": ["acme/card-9", "acme/ups-1"]})
        self.assertIn("| NC-9 | acme/card-9, acme/ups-1 |", got["report"])

    def test_limit_1_a_number_another_product_already_carries_goes_onto_none(self):
        self.write("products/acme/router-r3.yaml", product(
            "acme/router-r3", identifiers=f"identifiers:\n- ordernumber: rt-2\n  source: {OWN}\n"))
        got = self.run_round()
        self.assertEqual(self.numbers("acme/router-r2"), [])
        self.assertEqual(got["several"]["RT-2"], ["acme/router-r2", "acme/router-r3"])

    def test_limit_2_a_pattern_or_a_value_that_is_not_one_number_is_left_out_and_listed(self):
        got = self.run_round()
        self.assertEqual(self.numbers("acme/gateway"), [("GW-4", "https://acme.example/csaf/a-1.json")])
        self.assertEqual({v: x["reason"] for v, x in got["left_out"].items() if v.startswith(("GW", "Gate"))}, {
            "GW-1*": "a pattern", "GWxx3": "a pattern", "GW5xi": "a pattern", "GW 2 series": "not one number (spaces, brackets or other signs)",
            "GateSoft": "no digit: a name, not a number"})

    def test_limit_3_no_serial_number_and_no_number_only_another_coordinator_names(self):
        got = self.run_round()
        self.assertNotIn("SN-555", [n for n, _ in self.numbers("acme/panel-5")])
        self.assertEqual(self.numbers("acme/router-r3"), [])
        self.assertEqual(got["left_out"]["RT-3"]["at"], ["acme/router-r3"])

    def test_a_number_goes_onto_the_product_never_onto_an_alias(self):
        """TAX-69, comment 12545: the name in CSAF is an alias of acme/box; the number goes onto acme/box."""
        self.run_round()
        self.assertEqual(self.numbers("acme/box"), [("BX-1", "https://acme.example/csaf/a-1.json")])
        self.assertFalse((self.root / "products/acme/box-old.yaml").exists())

    def test_a_number_of_a_product_not_in_tax_goes_nowhere(self):
        got = self.run_round()
        self.assertEqual(got["not_in_tax"], ["GH-7"])

    def test_nothing_is_changed_or_taken_out(self):
        before = {p: p.read_text(encoding="utf-8") for p in (self.root / "products").rglob("*.yaml")}
        self.run_round()
        for p, old in before.items():
            new = p.read_text(encoding="utf-8")
            rest = iter(new.splitlines())
            self.assertTrue(all(line in rest for line in old.splitlines() if line != "identifiers: []"), p)
            old_d, new_d = yaml.safe_load(old), yaml.safe_load(new)
            self.assertEqual({k: v for k, v in new_d.items() if k != "identifiers"},
                             {k: v for k, v in old_d.items() if k != "identifiers"}, p)
            self.assertEqual(new_d.get("identifiers", [])[:len(old_d.get("identifiers") or [])],
                             old_d.get("identifiers") or [], p)
        self.assertEqual([f for f in lint.lint(self.root, REPO / "schema") if f.level == "error"], [])

    def test_a_second_round_adds_nothing(self):
        self.run_round()
        self.assertEqual(self.run_round()["add"], {})

    def test_without_write_the_dataset_stays(self):
        before = {p: p.read_text(encoding="utf-8") for p in self.root.rglob("*.yaml")}
        self.run_round(write=False)
        self.assertEqual({p: p.read_text(encoding="utf-8") for p in self.root.rglob("*.yaml")}, before)
        self.assertTrue((self.tmp / "out/data/products/acme/switch-x1.yaml").exists())


if __name__ == "__main__":
    unittest.main()
