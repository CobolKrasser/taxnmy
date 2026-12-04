"""Homebrew casks as a filler: tools/homebrew.py on a small made-up cask list and dataset, without network."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import homebrew  # noqa: E402


def write(root: Path, rel: str, text: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def cask(token, name, homepage, **extra):
    return {"token": token, "name": [name], "desc": "", "homepage": homepage, "deprecated": False, "disabled": False, **extra}


CASKS = [
    cask("rocket", "Rocket", "https://other.example/rocket"),        # its token is in TAX
    cask("hammer", "Hammer", "https://example.com/hammer"),           # the one product of the publisher of its domain
    cask("hammer@beta", "Hammer Beta", "https://example.com/hammer"),  # a variant of a cask in TAX
    cask("sled", "Sled", "https://www.example.com/sled"),             # a new product of a known publisher
    cask("sled@nightly", "Sled", "https://example.com/sled"),         # a variant: part of that product
    cask("glider", "Glider (Beta)", "https://example.com/"),          # a channel in brackets goes from the name
    cask("drill", "Drill", "https://example.com/drill"),              # two products of the publisher with this name
    cask("anvil", "Anvil", "https://www.acme.example/anvil"),        # the domain names a publisher with this product
    cask("anvil@beta", "Anvil", "https://www.acme.example/anvil"),   # its variant
    cask("saw", "Saw", "https://acme.example/saw"),                   # the domain names a publisher, the product is not there
    cask("pad", "Pad", "https://zed.example/"),                        # a domain TAX does not know
    cask("pad@beta", "Pad", "https://zed.example/"),                   # a variant of a cask that waits
    cask("pen", "Pen", "https://github.com/someone/pen"),              # a site with many owners
    cask("zi", "汉字", "https://example.com/zi"),                       # a name outside the Latin script
    cask("font-serif", "Serif", "https://example.com/serif"),         # a font: not read
    cask("old", "Old", "https://example.com/old", deprecated=True),   # deprecated: not read
    cask("gone", "Gone", "https://example.com/gone", disabled=True),  # disabled: not read
]


class HomebrewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "data"
        shutil.copytree(REPO / "schema", self.root / "schema")
        write(self.root, "publishers/acme.yaml", "key: acme\nname: Acme\nsource: https://example.com/about\naliases: []\n")
        products = {"rocket": "identifiers:\n- homebrew: rocket\n  source: https://brew.example/rocket\n",
                    "hammer": "", "drill": "", "power-drill": "", "anvil": ""}
        for prod, extra in products.items():
            name = "Drill" if prod == "power-drill" else prod.title()
            alias = "- acme/drill-2\n" if prod == "power-drill" else ""
            write(self.root, f"products/acme/{prod}.yaml",
                  f"key: acme/{prod}\npublisher: acme\nname: {name}\nkind: software\nsource: https://example.com/{prod}\n"
                  f"versions:\n  source: https://example.com/{prod}/notes\n{extra}aliases:{' []' if not alias else ''}\n{alias}")
        self.casks = self.tmp / "cask.json"
        self.casks.write_text(json.dumps(CASKS))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_round(self, **kw):
        got = homebrew.run(self.casks, self.tmp / "out", self.root, **kw)
        return got, {c.token: c for c in got["casks"]}

    def test_fonts_and_casks_without_updates_are_not_read(self):
        _, by = self.run_round()
        self.assertEqual(len(by), len(CASKS) - 3)
        self.assertNotIn("font-serif", by)
        self.assertNotIn("old", by)
        self.assertNotIn("gone", by)

    def test_the_outcomes(self):
        _, by = self.run_round()
        outcome = {t: (c.outcome, c.product) for t, c in by.items()}
        self.assertEqual(outcome["rocket"], ("in-tax", "acme/rocket"))
        self.assertEqual(outcome["hammer"], ("in-tax", "acme/hammer"))
        self.assertEqual(outcome["hammer@beta"], ("in-tax", "acme/hammer"))
        self.assertEqual(outcome["sled"], ("taken-in", "acme/sled"))
        self.assertEqual(outcome["sled@nightly"], ("taken-in", "acme/sled"))
        self.assertEqual(outcome["glider"], ("taken-in", "acme/glider"))
        self.assertEqual(outcome["drill"][0], "apart")
        self.assertEqual(outcome["anvil"], ("in-tax", "acme/anvil"))
        self.assertEqual(outcome["anvil@beta"], ("in-tax", "acme/anvil"))
        self.assertEqual(outcome["saw"][0], "later", "a name of a domain alone makes no product")
        self.assertEqual(outcome["pad"][0], "later")
        self.assertEqual(outcome["pad@beta"][0], "later")
        self.assertEqual(outcome["pen"][0], "apart")
        self.assertEqual(outcome["zi"][0], "apart")
        self.assertIn("Latin", by["zi"].reason)
        for c in by.values():
            self.assertTrue(c.outcome == "taken-in" or c.reason, c.token)

    def test_a_product_in_tax_only_gets_the_token(self):
        got, _ = self.run_round(write=True)
        before = (self.root / "products/acme/hammer.yaml")
        hammer = yaml.safe_load(before.read_text())
        self.assertEqual([i["homebrew"] for i in hammer["identifiers"]], ["hammer", "hammer@beta"])
        self.assertEqual(hammer["identifiers"][0]["source"], homebrew.PAGE.format(token="hammer"))
        self.assertEqual((hammer["name"], hammer["source"]), ("Hammer", "https://example.com/hammer"))
        rocket = yaml.safe_load((self.root / "products/acme/rocket.yaml").read_text())
        self.assertEqual(len(rocket["identifiers"]), 1, "a token already there is not added again")

    def test_a_new_product_names_the_page_of_the_cask(self):
        got, _ = self.run_round()
        sled = yaml.safe_load(got["products"]["acme/sled"].text())
        page = homebrew.PAGE.format(token="sled")
        self.assertEqual((sled["publisher"], sled["name"], sled["source"], sled["versions"]["source"]),
                         ("acme", "Sled", page, page))
        self.assertEqual([i["homebrew"] for i in sled["identifiers"]], ["sled", "sled@nightly"])
        self.assertNotIn("publishers/", " ".join(got["files"]), "the round makes no publisher")

    def test_a_second_round_changes_nothing(self):
        self.run_round(write=True)
        got, by = self.run_round(write=True)
        self.assertEqual(got["products"], {})
        self.assertEqual(got["extend"], {})
        self.assertEqual({c.outcome for c in by.values()} - {"in-tax", "apart", "later"}, set())

    def test_the_apart_list_holds_what_is_not_placed(self):
        self.run_round()
        rows = (self.tmp / "out/apart.csv").read_text().splitlines()
        self.assertEqual(rows[0].split(",")[:3], ["token", "outcome", "reason"])
        self.assertEqual(sorted(r.split(",")[0] for r in rows[1:]), ["drill", "pad", "pad@beta", "pen", "saw", "zi"])

    def test_the_code_names_no_site(self):
        code = (REPO / "tools/homebrew.py").read_text()
        self.assertNotIn("brew.sh", code)


if __name__ == "__main__":
    unittest.main()
