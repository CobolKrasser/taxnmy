"""Homebrew casks as a filler: tools/homebrew.py on a small made-up cask list and dataset, without network."""

import csv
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
    cask("drill2", "Drill", "https://acme.example/drill"),           # the domain names a publisher with two such products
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
        self.assertEqual(outcome["drill2"][0], "later", "two products fit: no product is chosen")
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

    def test_a_new_product_has_its_name_without_the_brand(self):
        """Rule 8 of the fill (TAX-101): the name of a new product stands without the brand of its publisher at its start;
        the long form of the key stays an alias."""
        sled = yaml.safe_load(homebrew.Product("acme/sled", "acme", "Acme Sled", [homebrew.Cask("sled", "Acme Sled")]).text())
        self.assertEqual((sled["name"], sled["aliases"]), ("Sled", ["acme/acme-sled"]))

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
        self.assertEqual(sorted(r.split(",")[0] for r in rows[1:]), ["drill", "drill2", "pad", "pad@beta", "pen", "saw", "zi"])

    def test_only_one_fitting_product_gets_the_token(self):
        """With two products of the publisher that fit, the round links neither: the cask stays apart."""
        _, by = self.run_round()
        self.assertEqual(by["drill"].outcome, "apart")
        self.assertIn("2 products", by["drill"].reason)
        for key in ("acme/drill", "acme/power-drill"):
            text = (self.root / f"products/{key}.yaml").read_text()
            self.assertNotIn("homebrew", text, key)

    def found(self, rows):
        path = self.tmp / "found.csv"
        homebrew.write_found(path, rows)
        return path

    def test_a_publisher_found_on_the_homepage(self):
        path = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "The Zed Labs Developers",
             "quote": "© 2026 The Zed Labs Developers"},
            {"homepage": "https://acme.example/saw", "status": "found", "publisher": "Acme Team", "quote": "by Acme Team"},
            {"homepage": "https://acme.example/drill", "status": "not found", "reason": "no copyright line"},
        ])
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["pad"].outcome, by["pad"].product), ("taken-in", "zed-labs/pad"))
        self.assertEqual((by["pad@beta"].outcome, by["pad@beta"].product), ("taken-in", "zed-labs/pad"))
        self.assertEqual(got["publishers"], {"zed-labs": {"name": "Zed Labs", "page": "https://zed.example/"}},
                         "the name without the words of the file; the homepage is the source")
        self.assertEqual((by["saw"].outcome, by["saw"].product), ("taken-in", "acme/saw"),
                         "a name TAX knows on key or alias is that publisher, not a new one")
        self.assertEqual(by["drill2"].outcome, "apart")
        self.assertEqual(by["drill2"].reason, "its homepage names no publisher",
                         "what a reader wrote stays in the found file, not in the reason")

    def test_a_new_publisher_needs_a_name_without_sign_and_an_https_page(self):
        path = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "Zed®", "quote": "© Zed®"},
            {"homepage": "http://bolt.example/", "status": "found", "publisher": "Bolt", "quote": "by Bolt"},
        ])
        casks = [cask("pad", "Pad", "https://zed.example/"), cask("bolt", "Bolt", "http://bolt.example/")]
        self.casks.write_text(json.dumps(casks))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual(got["publishers"]["zed"]["name"], "Zed", "a trademark sign is no part of a name")
        self.assertEqual(by["bolt"].outcome, "apart")
        self.assertEqual(by["bolt"].reason,
                         "its homepage is no https address, so it is no source of a new publisher (TE1)",
                         "the round itself holds it back, not only the lint after it")

    def test_a_name_on_a_product_of_another_publisher(self):
        """One key per product: a new product whose name stands on a product of another publisher stays
        apart, and a new publisher without a new product is not made."""
        write(self.root, "publishers/bolt.yaml", "key: bolt\nname: Bolt\nsource: https://bolt.example/\naliases: []\n")
        write(self.root, "products/bolt/pad.yaml", "key: bolt/pad\npublisher: bolt\nname: Pad\nkind: software\n"
              "source: https://bolt.example/pad\nversions:\n  source: https://bolt.example/pad/notes\naliases: []\n")
        path = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "Zed Labs", "quote": "© Zed Labs"},
            {"homepage": "https://two.example/", "status": "found", "publisher": "Ann and Bob", "quote": "© Ann and Bob"},
        ])
        casks = [cask("pad", "Pad", "https://zed.example/"), cask("quill", "Quill", "https://two.example/")]
        self.casks.write_text(json.dumps(casks))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual(by["pad"].outcome, "apart")
        self.assertEqual(by["pad"].reason, "its name stands on a product in TAX already: bolt/pad")
        self.assertEqual(by["quill"].outcome, "apart")
        self.assertIn("two parties", by["quill"].reason)
        self.assertEqual(got["publishers"], {}, "no new publisher without a product")

    def test_a_new_publisher_also_takes_the_casks_on_its_domain(self):
        """What a second round would place by the domain of a new publisher, the first round places too."""
        path = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "Zed Labs", "quote": "© Zed Labs"},
            {"homepage": "https://zed.example/a-ink", "status": "not found", "reason": "no line"},
        ])
        casks = [cask("a-ink", "Ink", "https://zed.example/a-ink"), cask("pad", "Pad", "https://zed.example/")]
        self.casks.write_text(json.dumps(casks))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path, write=True)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["a-ink"].outcome, by["a-ink"].product), ("taken-in", "zed-labs/ink"))
        again = homebrew.run(self.casks, self.tmp / "out", self.root, found=path, write=True)
        self.assertEqual((again["products"], again["extend"], again["publishers"]), ({}, {}, {}))

    def test_a_found_name_close_to_a_key_in_tax(self):
        """A key in TAX without the words of the file is the same publisher; a key that only begins
        like one in TAX makes no new publisher: one or two is a check by hand."""
        write(self.root, "publishers/zed-team.yaml", "key: zed-team\nname: Zed Team\nsource: https://team.example/zed\naliases: []\n")
        path = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "Zed", "quote": "© Zed"},
            {"homepage": "https://acme.example/saw", "status": "found", "publisher": "Acme Europe", "quote": "© Acme Europe"},
        ])
        casks = [cask("pad", "Pad", "https://zed.example/"), cask("saw", "Saw", "https://acme.example/saw")]
        self.casks.write_text(json.dumps(casks))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["pad"].outcome, by["pad"].product), ("taken-in", "zed-team/pad"))
        self.assertEqual(by["saw"].outcome, "apart")
        self.assertIn("check by hand", by["saw"].reason)
        self.assertEqual(got["publishers"], {})

    def decided(self, rows):
        path = self.tmp / "decided.csv"
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, ["token", "group", "verdict", "key", "publisher", "reason"])
            w.writeheader()
            w.writerows(rows)
        return path

    def test_what_a_reader_decided_for_a_check_by_hand(self):
        """A product in TAX it is gets the token; another way of writing a publisher in TAX becomes its alias;
        of two parties the one the quote shows becomes the publisher; unsure stays apart."""
        write(self.root, "publishers/bolt.yaml", "key: bolt\nname: Bolt\nsource: https://bolt.example/\naliases: []\n")
        write(self.root, "products/bolt/pad.yaml", "key: bolt/pad\npublisher: bolt\nname: Pad\nkind: software\n"
              "source: https://bolt.example/pad\nversions:\n  source: https://bolt.example/pad/notes\naliases: []\n")
        found = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "Zed Labs", "quote": "© Zed Labs"},
            {"homepage": "https://acme.example/saw", "status": "found", "publisher": "Acme Europe", "quote": "© Acme Europe"},
            {"homepage": "https://two.example/", "status": "found", "publisher": "Quill Ltd & Ann Smith",
             "quote": "© Quill Ltd & Ann Smith"},
            {"homepage": "https://ink.example/", "status": "found", "publisher": "Ink Co", "quote": "© Ink Co"},
        ])
        decided = self.decided([
            {"token": "pad", "group": "same-name", "verdict": "same", "key": "bolt/pad", "reason": "same maker"},
            {"token": "saw", "group": "close-key", "verdict": "same", "key": "acme", "reason": "legal name"},
            {"token": "quill", "group": "two-parties", "verdict": "party", "publisher": "Quill Ltd", "reason": "the firm"},
            {"token": "pad-ink", "group": "same-name", "verdict": "unsure", "reason": "cannot tell"},
        ])
        casks = [cask("pad", "Pad", "https://zed.example/"), cask("saw", "Saw", "https://acme.example/saw"),
                 cask("quill", "Quill", "https://two.example/"), cask("pad-ink", "Pad", "https://ink.example/")]
        self.casks.write_text(json.dumps(casks))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=found, decided=decided, write=True)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["pad"].outcome, by["pad"].product), ("in-tax", "bolt/pad"))
        self.assertEqual((by["saw"].outcome, by["saw"].product), ("taken-in", "acme/saw"))
        self.assertEqual(yaml.safe_load((self.root / "publishers/acme.yaml").read_text())["aliases"], ["acme-europe"])
        self.assertEqual((by["quill"].outcome, by["quill"].product), ("taken-in", "quill/quill"))
        self.assertEqual(by["pad-ink"].outcome, "apart")
        self.assertIn("could not tell", by["pad-ink"].reason)
        again = homebrew.run(self.casks, self.tmp / "out", self.root, found=found, decided=decided, write=True)
        self.assertEqual((again["products"], again["extend"], again["publishers"], again["aliases"]), ({}, {}, {}, {}))

    def test_a_cask_that_waits_for_two_checks(self):
        """First another way of writing its publisher, then its name on a product of another publisher:
        a line per check."""
        write(self.root, "publishers/bolt.yaml", "key: bolt\nname: Bolt\nsource: https://bolt.example/\naliases: []\n")
        write(self.root, "products/bolt/saw.yaml", "key: bolt/saw\npublisher: bolt\nname: Saw\nkind: software\n"
              "source: https://bolt.example/saw\nversions:\n  source: https://bolt.example/saw/notes\naliases: []\n")
        found = self.found([{"homepage": "https://acme.example/saw", "status": "found", "publisher": "Acme Europe",
                             "quote": "© Acme Europe"}])
        decided = self.decided([
            {"token": "saw", "group": "close-key", "verdict": "same", "key": "acme", "reason": "legal name"},
            {"token": "saw", "group": "same-name", "verdict": "other", "reason": "another maker"},
        ])
        self.casks.write_text(json.dumps([cask("saw", "Saw", "https://acme.example/saw")]))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=found, decided=decided)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["saw"].outcome, by["saw"].product), ("taken-in", "acme/saw"))
        self.assertEqual(got["aliases"], {"acme": ["acme-europe"]})

    def test_a_decision_must_stay_within_what_the_round_shows(self):
        """A key that is not among the candidates, or a party that does not stand in the quote, decides
        nothing: the cask stays apart."""
        write(self.root, "publishers/bolt.yaml", "key: bolt\nname: Bolt\nsource: https://bolt.example/\naliases: []\n")
        write(self.root, "products/bolt/pad.yaml", "key: bolt/pad\npublisher: bolt\nname: Pad\nkind: software\n"
              "source: https://bolt.example/pad\nversions:\n  source: https://bolt.example/pad/notes\naliases: []\n")
        found = self.found([
            {"homepage": "https://zed.example/", "status": "found", "publisher": "Zed Labs", "quote": "© Zed Labs"},
            {"homepage": "https://two.example/", "status": "found", "publisher": "Quill Ltd & Ann Smith",
             "quote": "© Quill Ltd & Ann Smith"},
        ])
        decided = self.decided([
            {"token": "pad", "group": "same-name", "verdict": "same", "key": "acme/hammer", "reason": "not shown"},
            {"token": "quill", "group": "two-parties", "verdict": "party", "publisher": "Bob Jones", "reason": "not there"},
        ])
        self.casks.write_text(json.dumps([cask("pad", "Pad", "https://zed.example/"),
                                          cask("quill", "Quill", "https://two.example/")]))
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=found, decided=decided)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["pad"].outcome, by["pad"].product), ("apart", ""))
        self.assertEqual(by["quill"].outcome, "apart")
        self.assertIn("does not stand in the quote", by["quill"].reason)

    def test_lines_from_a_check_of_the_outcome(self):
        """A product its publisher has under another name gets the token; a publisher in TAX that is another
        party keeps the cask apart; a key too common for an alias places the cask without one."""
        found = self.found([
            {"homepage": "https://acme.example/saw", "status": "found", "publisher": "Acme Europe", "quote": "© Acme Europe"},
            {"homepage": "https://acme.example/drill", "status": "found", "publisher": "Acme", "quote": "© Acme"},
        ])
        decided = self.decided([
            {"token": "sled", "group": "own-product", "verdict": "same", "key": "acme/hammer", "reason": "same app"},
            {"token": "drill2", "group": "publisher", "verdict": "other", "key": "acme", "reason": "another firm"},
            {"token": "saw", "group": "close-key", "verdict": "same-without-alias", "key": "acme", "reason": "common"},
        ])
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=found, decided=decided)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["sled"].outcome, by["sled"].product), ("in-tax", "acme/hammer"))
        self.assertEqual((by["sled@nightly"].outcome, by["sled@nightly"].product), ("in-tax", "acme/hammer"))
        self.assertEqual(by["drill2"].outcome, "apart")
        self.assertIn("another party", by["drill2"].reason)
        self.assertEqual((by["saw"].outcome, by["saw"].product), ("taken-in", "acme/saw"))
        self.assertEqual(got["aliases"], {})

    def test_two_casks_that_install_one_app_are_one_product(self):
        """A cask whose app the cask of a product of its publisher installs is that product, under any name."""
        app = lambda name: [{"app": [name]}]
        casks = [cask("rocket", "Rocket", "https://other.example/rocket", artifacts=app("Rocket.app")),
                 cask("rocket-pro", "Rocket Launcher", "https://example.com/launch", artifacts=app("Rocket.app")),
                 cask("sled", "Sled", "https://example.com/sled", artifacts=app("Sled.app")),
                 cask("sledge", "Sledge", "https://example.com/sledge", artifacts=app("Sled.app")),
                 cask("tool", "Tool", "https://example.com/tool", artifacts=app("Other.app"))]
        self.casks.write_text(json.dumps(casks))
        got, by = self.run_round()
        self.assertEqual((by["rocket-pro"].outcome, by["rocket-pro"].product), ("in-tax", "acme/rocket"))
        self.assertEqual({by["sled"].product, by["sledge"].product}, {"acme/sled"}, "made in this round")
        self.assertEqual(by["tool"].product, "acme/tool")
        self.assertEqual(sorted(got["products"]), ["acme/sled", "acme/tool"])

    def test_a_line_from_a_reading_of_the_outcome(self):
        """`check` with `same`: the product a reader of the outcome found the cask is gets its token, at any
        publisher; another verdict changes nothing."""
        decided = self.decided([
            {"token": "sled", "group": "check", "verdict": "same", "key": "acme/hammer", "reason": "same app"},
            {"token": "glider", "group": "check", "verdict": "unsure", "key": "", "reason": "the text does not tell"},
        ])
        got = homebrew.run(self.casks, self.tmp / "out", self.root, decided=decided)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["sled"].outcome, by["sled"].product), ("in-tax", "acme/hammer"))
        self.assertEqual((by["glider"].outcome, by["glider"].product), ("taken-in", "acme/glider"))

    def test_the_report_counts_new_products_per_kind_of_publisher(self):
        got, _ = self.run_round()
        self.assertIn("2 new products (2 at a publisher in TAX, 0 at a new publisher)", got["report"])

    def test_the_quote_must_stand_on_the_page(self):
        page = "Home  Pricing\n© 2026   Zed Labs Ltd. All rights reserved."
        ok = homebrew.check({"homepage": "h", "publisher": "Zed Labs Ltd.", "quote": "© 2026 Zed Labs Ltd."}, page)
        self.assertEqual(ok["status"], "found", "spaces are compared as one")
        made_up = homebrew.check({"homepage": "h", "publisher": "Zed Inc.", "quote": "© Zed Inc."}, page)
        self.assertEqual(made_up["status"], "not found")
        other = homebrew.check({"homepage": "h", "publisher": "Acme", "quote": "© 2026 Zed Labs Ltd."}, page)
        self.assertEqual(other["status"], "not found", "the name must stand in the quote")
        none = homebrew.check({"homepage": "h", "publisher": None, "quote": None, "reason": "no line"}, page)
        self.assertEqual((none["status"], none["reason"]), ("not found", "no line"))

    def test_the_words_of_a_name_come_from_the_file(self):
        words = homebrew.load_words()
        self.assertEqual(homebrew.publisher_name("The Rocket Developers", words), "Rocket")
        self.assertEqual(homebrew.publisher_name("Rocket.org", words), "Rocket")
        self.assertEqual(homebrew.publisher_name("Rocket Inc. and/or its affiliates", words), "Rocket Inc.")
        self.assertEqual(homebrew.publisher_name("Team", words), "Team", "a name that is only such a word stays")
        self.assertEqual(homebrew.publisher_name("Rocket Team", {}), "Rocket Team", "no words, no change")

    def test_no_new_publisher_for_a_party_in_tax(self):
        """The party behind a cask (the GitHub owner of its download, the vendor of its bundle id) finds the
        publisher in TAX that the casks of its products show, before a second key for it is made (TP5)."""
        write(self.root, "publishers/aone.yaml", "key: aone\nname: aONe\nsource: https://www.keka.example/\naliases: []\n")
        write(self.root, "products/aone/keka.yaml", "key: aone/keka\npublisher: aone\nname: Keka\nkind: software\n"
              "source: https://www.keka.example/\nversions:\n  source: https://www.keka.example/notes\n"
              "identifiers:\n- homebrew: keka\n  source: https://brew.example/keka\naliases: []\n")
        quit = lambda ident: {"artifacts": [{"uninstall": [{"quit": ident}]}]}
        self.casks.write_text(json.dumps([
            cask("keka", "Keka", "https://www.keka.example/", url="https://github.com/aonez/Keka/releases/download/1/Keka.dmg",
                 **quit("com.aone.keka")),
            cask("kekahelper", "Keka Helper", "https://helper.example/", url="https://github.com/aonez/helper/releases/download/1/h.zip"),
            cask("unzipper", "Unzipper", "https://unzip.example/", url="https://unzip.example/u.dmg", **quit("com.aone.unzipper")),
            cask("zapper", "Zapper", "https://zap.example/", url="https://zap.example/z.dmg",
                 artifacts=[{"zap": [{"trash": ["~/Library/Preferences/com.aone.Zapper.plist"]}]}]),
            cask("loner", "Loner", "https://loner.example/", url="https://github.com/loner/loner/releases/download/1/l.dmg",
                 artifacts=[{"zap": [{"trash": ["~/Library/Preferences/com.aone.Keka.plist"]}]}])]))
        path = self.found([{"homepage": h, "status": "found", "publisher": p, "quote": f"by {p}"}
                           for h, p in [("https://helper.example/", "aonez"), ("https://unzip.example/", "Unzip Works"),
                                        ("https://zap.example/", "Zap Works"),
                                        ("https://loner.example/", "Loner")]])
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual(by["kekahelper"].outcome, "apart", "the GitHub owner of its download is the owner of a cask of aONe")
        self.assertIn("aone", by["kekahelper"].reason)
        self.assertEqual(by["unzipper"].outcome, "apart", "the vendor of its bundle id is the vendor of a cask of aONe")
        self.assertEqual(by["zapper"].outcome, "apart", "the vendor of its own bundle id in the files it removes")
        self.assertEqual(by["loner"].outcome, "taken-in", "another vendor's file it removes does not count")
        self.assertEqual(sorted(got["publishers"]), ["loner"], "a party TAX does not have becomes a new publisher")

    def test_a_framework_a_host_or_a_template_word_is_no_party(self):
        """A bundle id of a framework (wails), a host (net.sourceforge.…) or a template (com.yourcompany.…)
        names no party: two casks that share it are not one publisher."""
        known = homebrew.Known(self.root)
        known.index_parties([homebrew.Cask(token="rocket", name="Rocket",
                                           party=("rocketworks", "wails", "sourceforge", "yourcompany", "local"))])
        self.assertEqual(known.same_party(("rocketworks",)), {"acme"})
        for form in ("wails", "sourceforge", "yourcompany", "local", "juce", "bugsnag", "pythonmac", "googlecode", "chromium", "macfuse"):
            self.assertEqual(known.same_party((form,)), set(), form)

    def test_new_publishers_of_one_round_that_are_one_party(self):
        """Two new publishers of one round whose casks show one party (a bundle id of one vendor) are not made:
        their casks stay apart. A third with another party is made (TP5)."""
        zap = lambda ident: [{"zap": [{"trash": [f"~/Library/Preferences/{ident}.plist"]}]}]
        self.casks.write_text(json.dumps([
            cask("marker", "Marker", "https://marker.example/", artifacts=zap("app.cyanide.marker")),
            cask("lunar", "Lunar", "https://lunar.example/", artifacts=zap("app.cyanide.lunar")),
            cask("solo", "Solo", "https://solo.example/", artifacts=zap("app.soloworks.solo")),
            cask("juced", "Juced", "https://juced.example/", artifacts=zap("com.juce.juced")),
            cask("juiced", "Juiced", "https://juiced.example/", artifacts=zap("com.juce.juiced"))]))
        path = self.found([{"homepage": h, "status": "found", "publisher": p, "quote": f"by {p}"}
                           for h, p in [("https://marker.example/", "Marker Works"), ("https://lunar.example/", "Lunar Works"),
                                        ("https://solo.example/", "Solo Works"), ("https://juced.example/", "Juced Works"),
                                        ("https://juiced.example/", "Juiced Works")]])
        got = homebrew.run(self.casks, self.tmp / "out", self.root, found=path)
        by = {c.token: c for c in got["casks"]}
        self.assertEqual((by["marker"].outcome, by["lunar"].outcome), ("apart", "apart"))
        self.assertIn("lunar-works", by["marker"].reason)
        self.assertEqual(by["solo"].outcome, "taken-in")
        self.assertEqual((by["juced"].outcome, by["juiced"].outcome), ("taken-in", "taken-in"),
                         "a part an app is built from names no party")
        self.assertEqual(sorted(got["publishers"]), ["juced-works", "juiced-works", "solo-works"])

    def test_no_product_at_a_publisher_in_tax_whose_party_is_another(self):
        """A cask whose domain is that of a publisher in TAX, but whose GitHub owner is that of another publisher
        in TAX, gets no product there: its publisher is a check by hand (TP5)."""
        write(self.root, "publishers/rambo.yaml", "key: rambo\nname: Rambo\nsource: https://rambo.example/\naliases: []\n")
        write(self.root, "products/rambo/cleanup.yaml", "key: rambo/cleanup\npublisher: rambo\nname: Cleanup\nkind: software\n"
              "source: https://rambo.example/\nversions:\n  source: https://rambo.example/notes\n"
              "identifiers:\n- homebrew: cleanup\n  source: https://brew.example/cleanup\naliases: []\n")
        self.casks.write_text(json.dumps([
            cask("cleanup", "Cleanup", "https://rambo.example/", url="https://github.com/rambo/cleanup/releases/download/1/c.dmg"),
            cask("trim", "Trim", "https://example.com/trim", url="https://github.com/rambo/trim/releases/download/1/t.dmg"),
            cask("saw", "Saw", "https://example.com/saw", url="https://github.com/acme/saw/releases/download/1/s.dmg")]))
        _, by = self.run_round()
        self.assertEqual(by["trim"].outcome, "apart")
        self.assertIn("rambo", by["trim"].reason)
        self.assertEqual(by["saw"].outcome, "taken-in", "its party is the publisher of its domain")

    def test_a_round_makes_no_new_pair_of_publishers_that_share_a_party(self):
        """Two casks of one GitHub owner that would each join another publisher in TAX make a new pair of
        publishers with one party between them: both stay apart, and the report names the pair."""
        write(self.root, "publishers/beta.yaml", "key: beta\nname: Beta\nsource: https://beta.example/about\naliases: []\n")
        write(self.root, "products/beta/base.yaml", "key: beta/base\npublisher: beta\nname: Base\nkind: software\n"
              "source: https://beta.example/base\nversions:\n  source: https://beta.example/base/notes\naliases: []\n")
        self.casks.write_text(json.dumps([
            cask("lantern", "Lantern", "https://example.com/lantern", url="https://github.com/xowner/lantern/releases/download/1/l.dmg"),
            cask("compass", "Compass", "https://beta.example/compass", url="https://github.com/xowner/compass/releases/download/1/c.dmg")]))
        _, by = self.run_round()
        for token in ("lantern", "compass"):
            self.assertEqual(by[token].outcome, "apart", token)
            self.assertTrue(by[token].reason.startswith(homebrew.NEW_PAIR), by[token].reason)
        self.assertIn("acme", (self.tmp / "out/report.md").read_text())

    def test_the_code_names_no_site(self):
        code = (REPO / "tools/homebrew.py").read_text()
        self.assertNotIn("brew.sh", code)


if __name__ == "__main__":
    unittest.main()
