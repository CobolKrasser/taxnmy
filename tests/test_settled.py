"""Names of the apart lists that readers placed alike: tools/settled.py on a small made-up dataset."""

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
import settled  # noqa: E402

BREW = "https://brew.example/"
WINGET = "https://github.com/microsoft/winget-pkgs/tree/master/manifests/a/Acme/"
CSAF = "https://csaf.example/provider-metadata.json"


def write(root: Path, rel: str, text: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def table(root: Path, rel: str, rows: list[list]):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)


def product(key, name, extra="", aliases=""):
    pub = key.split("/")[0]
    return (f"key: {key}\npublisher: {pub}\nname: {name}\nkind: software\nsource: https://example.com/{key}\n"
            f"versions:\n  source: https://example.com/{key}/notes\n{extra}aliases:{' []' if not aliases else ''}\n{aliases}")


READ = [
    ["group", "id", "verdict", "key", "publisher_key", "name"],
    ["B", "hammer", "existing-product", "acme/old-hammer", "", ""],   # a key that became an alias
    ["B", "sled", "existing-publisher", "", "acme", ""],               # a new product of a publisher in TAX
    ["B", "drill", "existing-publisher", "", "acme", ""],              # the one product of it with its name
    ["B", "pen", "new-publisher", "", "", "someone"],                  # a new publisher and its product
    ["B", "brush", "new-publisher", "", "", "acme-labs"],              # a key close to a key in TAX
    ["B", "nib", "new-publisher", "", "", "other"],                    # no https homepage
    ["B", "gone", "existing-product", "acme/nothing", "", ""],         # a key TAX does not have
    ["B", "itraffic", "new-publisher", "", "", "foamzou"],             # the party of a publisher in TAX
    ["B", "tinkerer", "new-publisher", "", "", "guiapps"],             # no id of its own, but the next cask
    ["B", "vbuddy", "new-publisher", "", "", "guiapps"],               # of its publisher shows the party
    ["C", "Acme.Rocket", "same", "acme/rocket", "acme", ""],           # TAX has the id there already
    ["C", "Acme.Glider", "same", "acme/glider", "acme", ""],           # the product gets the id
    ["C", "Acme.Zi", "same", "", "acme", ""],                          # a name outside the Latin script
    ["C", "Acme.Kite", "other", "", "", ""],                           # TAX has it at another publisher
    ["D", "Acme | Acme Hammer Controller (with a long explanation)", "existing", "acme/hammer", "", ""],
    ["D", "Acme | Acme Drill Series (with a long explanation)", "existing", "acme/drill", "", ""],
    ["D", "Acme | Panels A, B and C of every kind", "no-product", "", "", ""],
    ["D", "Acme | Panels D and E of every kind", "no-product", "", "", ""],
    ["D", "Acme | Acme Glider unit with a long explanation", "new", "", "", "Glider unit"],
    ["D", "Acme | Acme Saw module with a long explanation", "new", "", "", "Saw module"],
]


class SettledTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "data"
        shutil.copytree(REPO / "schema", self.root / "schema")
        write(self.root, "publishers/acme.yaml", "key: acme\nname: Acme\nsource: https://example.com/about\naliases: []\n")
        write(self.root, "publishers/kite-team.yaml", "key: kite-team\nname: Kite Team\nsource: https://kite.example/\naliases: []\n")
        write(self.root, "products/acme/hammer.yaml", product("acme/hammer", "Hammer", aliases="- acme/old-hammer\n"))
        write(self.root, "products/acme/drill.yaml", product("acme/drill", "Drill"))
        write(self.root, "products/acme/drill-press.yaml", product("acme/drill-press", "Drill Press"))
        write(self.root, "products/acme/glider.yaml", product("acme/glider", "Glider"))
        write(self.root, "products/acme/rocket.yaml", product(
            "acme/rocket", "Rocket", f"identifiers:\n- winget: Acme.Rocket\n  source: {WINGET}Rocket\n"))
        write(self.root, "products/kite-team/kite.yaml", product(
            "kite-team/kite", "Kite", f"identifiers:\n- winget: Acme.Kite\n  source: {WINGET}Kite\n"))
        table(self.root, settled.LISTS["B"][0], [
            ["token", "outcome", "reason", "product", "name", "homepage", "page"],
            *[[t, "apart", "its homepage lies on a site with many owners: the domain names no publisher", "", n, h, BREW + t]
              for t, n, h in [("hammer", "Hammer", "https://github.com/acme/hammer"),
                              ("sled", "Sled", "https://github.com/acme/sled"),
                              ("drill", "Drill", "https://github.com/acme/drill"),
                              ("pen", "Pen", "https://github.com/someone/pen"),
                              ("brush", "Brush", "https://github.com/acme-labs/brush"),
                              ("nib", "Nib", "http://github.com/other/nib"),
                              ("gone", "Gone", "https://github.com/acme/gone"),
                              ("itraffic", "ITraffic", "https://github.com/foamzou/itraffic"),
                              ("tinkerer", "Tinkerer", "https://github.com/guiapps/tinkerer"),
                              ("vbuddy", "VBuddy", "https://github.com/guiapps/vbuddy"),
                              ("stays", "Stays", "https://github.com/acme/stays")]]])
        table(self.root, settled.LISTS["C"][0], [
            ["winget_id", "outcome", "reason", "product", "publisher", "name", "page"],
            *[[i, "apart", "only the winget id names a publisher in TAX (TV2): a person decides", "", "Acme", n, WINGET + i[5:]]
              for i, n in [("Acme.Rocket", "Rocket"), ("Acme.Glider", "Glider"), ("Acme.Zi", "汉字"), ("Acme.Kite", "Kite")]]])
        table(self.root, settled.LISTS["D"][0], [
            ["address", "vendor", "name", "outcome", "reason", "product"],
            *[[CSAF, r[1].split(" | ")[0], r[1].split(" | ")[1], "apart", "TK2: too long", "acme/x"]
              for r in READ[1:] if r[0] == "D"],
            [CSAF, "Acme", "Acme Hammer Controller (with a long explanation)", "apart", "TK2: too long", "acme/x"]])
        table(self.tmp, "earlier.csv", [
            ["nr", "list", "source", "vendor", "name", "winget_id", "outcome", "reason", "product"],
            ["1", "csaf", CSAF, "Acme", "Acme Drill Series (with a long explanation)", "", "taken-in", "", "acme/drill-press"],
            ["2", "csaf", CSAF, "Acme", "Panels D and E of every kind", "", "taken-in", "", "acme/hammer"],
            ["3", "csaf", CSAF, "Acme", "Acme Glider unit with a long explanation", "", "in-tax", "", "acme/glider"]])
        write(self.root, "publishers/foam.yaml", "key: foam\nname: foam\nsource: https://foam.example/\naliases: []\n")
        write(self.root, "products/foam/media-get.yaml", product(
            "foam/media-get", "media-get", f"identifiers:\n- winget: foamzou.media-get\n  source: {WINGET}media-get\n"))
        write(self.root, "publishers/gui-rambo.yaml", "key: gui-rambo\nname: Gui Rambo\nsource: https://cleanup.example/\naliases: []\n")
        write(self.root, "products/gui-rambo/cleanup.yaml", product(
            "gui-rambo/cleanup", "Cleanup", f"identifiers:\n- homebrew: cleanup\n  source: {BREW}cleanup\n"))
        zap = lambda ident: [{"zap": [{"trash": [f"~/Library/Preferences/{ident}.plist"]}]}]
        write(self.tmp, "cask.json", json.dumps([
            {"token": "cleanup", "name": ["Cleanup"], "homepage": "https://cleanup.example/",
             "url": "https://cleanup.example/c.dmg", "artifacts": zap("codes.rambo.Cleanup")},
            {"token": "tinkerer", "name": ["Tinkerer"], "homepage": "https://github.com/guiapps/tinkerer",
             "url": "https://github.com/guiapps/tinkerer/releases/download/1/t.zip"},
            {"token": "vbuddy", "name": ["VBuddy"], "homepage": "https://github.com/guiapps/vbuddy",
             "url": "https://github.com/guiapps/vbuddy/releases/download/1/v.dmg", "artifacts": zap("codes.rambo.VBuddy")},
            {"token": "itraffic", "name": ["ITraffic"], "homepage": "https://github.com/foamzou/itraffic",
             "url": "https://github.com/foamzou/itraffic/releases/download/v1/i.dmg"}]))
        table(self.tmp, "read.csv", READ)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_round(self, write=True):
        got = settled.run(self.tmp / "read.csv", self.tmp / "out", self.root, write, [self.tmp / "earlier.csv"],
                          self.tmp / "cask.json")
        return got, {n.id: (n.outcome, n.product) for n in got["names"]}

    def test_the_outcomes(self):
        got, by = self.run_round(write=False)
        self.assertEqual(by["hammer"], ("in-tax", "acme/hammer"), "a key that became an alias lands on its product")
        self.assertEqual(by["sled"], ("taken-in", "acme/sled"))
        self.assertEqual(by["drill"], ("in-tax", "acme/drill"))
        self.assertEqual(by["pen"], ("taken-in", "someone/pen"))
        self.assertEqual(by["brush"][0], "apart")
        self.assertEqual(by["nib"][0], "apart")
        self.assertEqual(by["gone"][0], "apart")
        self.assertEqual(by["itraffic"][0], "apart",
                         "the GitHub owner of its download is the publisher part of a winget id in TAX")
        self.assertIn("foam", got["names"][[n.id for n in got["names"]].index("itraffic")].reason)
        self.assertEqual((by["tinkerer"][0], by["vbuddy"][0]), ("apart", "apart"),
                         "the bundle id of one cask of a new publisher holds all its casks apart")
        self.assertEqual(by["Acme.Rocket"], ("in-tax", "acme/rocket"))
        self.assertEqual(by["Acme.Glider"], ("in-tax", "acme/glider"))
        self.assertEqual(by["Acme.Zi"][0], "apart")
        self.assertEqual(by["Acme.Kite"], ("in-tax", "kite-team/kite"))
        self.assertEqual(by["Acme | Acme Hammer Controller (with a long explanation)"], ("in-tax", "acme/hammer"))
        self.assertEqual(by["Acme | Acme Drill Series (with a long explanation)"][0], "apart",
                         "an earlier round placed it on another product: a check by hand")
        self.assertEqual(by["Acme | Panels A, B and C of every kind"][0], "no-product")
        self.assertEqual(by["Acme | Panels D and E of every kind"][0], "apart",
                         "an earlier round placed it on a product, the readers found none: a check by hand")
        self.assertEqual(by["Acme | Acme Glider unit with a long explanation"], ("in-tax", "acme/glider"))
        self.assertEqual(by["Acme | Acme Saw module with a long explanation"][0], "apart", "no kind for a new product")
        for n in got["names"]:
            self.assertTrue(n.reason, n.id)

    def test_the_files(self):
        self.run_round()
        hammer = yaml.safe_load((self.root / "products/acme/hammer.yaml").read_text())
        self.assertEqual(hammer["identifiers"], [{"homebrew": "hammer", "source": homebrew.PAGE.format(token="hammer")}])
        sled = yaml.safe_load((self.root / "products/acme/sled.yaml").read_text())
        self.assertEqual((sled["publisher"], sled["name"], sled["kind"]), ("acme", "Sled", "software"))
        someone = yaml.safe_load((self.root / "publishers/someone.yaml").read_text())
        self.assertEqual((someone["name"], someone["source"]), ("someone", "https://github.com/someone/pen"))
        glider = yaml.safe_load((self.root / "products/acme/glider.yaml").read_text())
        self.assertEqual(glider["identifiers"], [{"winget": "Acme.Glider", "source": WINGET + "Glider"}])
        self.assertFalse((self.root / "publishers/acme-labs.yaml").exists())
        self.assertFalse((self.root / "publishers/other.yaml").exists())
        self.assertFalse((self.root / "publishers/foamzou.yaml").exists(), "no second key for a party in TAX")
        self.assertFalse((self.root / "publishers/guiapps.yaml").exists())

    def test_a_new_product_has_its_name_without_the_brand(self):
        """Rule 8 of the fill (TAX-101): a new product of a winget id has its name without the brand of its publisher."""
        with (self.tmp / "read.csv").open("a", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerow(["C", "Acme.Sander", "same", "", "acme", ""])
        with (self.root / settled.LISTS["C"][0]).open("a", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerow(["Acme.Sander", "apart", "a person decides", "", "Acme",
                                                          "Acme Sander", WINGET + "Sander"])
        self.run_round()
        sander = yaml.safe_load((self.root / "products/acme/sander.yaml").read_text())
        self.assertEqual(sander["name"], "Sander")

    def test_a_name_that_went_in_leaves_its_apart_list(self):
        self.run_round()
        def ids(group):
            with (self.root / settled.LISTS[group][0]).open(encoding="utf-8", newline="") as f:
                return [settled.list_id(group, r) for r in csv.DictReader(f)]
        self.assertEqual(ids("B"), ["brush", "nib", "gone", "itraffic", "tinkerer", "vbuddy", "stays"])
        self.assertEqual(ids("C"), ["Acme.Zi"])
        self.assertEqual(ids("D"), ["Acme | Acme Drill Series (with a long explanation)",
                                    "Acme | Panels D and E of every kind",
                                    "Acme | Acme Saw module with a long explanation"],
                         "every row of a name leaves, also a second row of one name")

    def test_one_party_under_two_publishers(self):
        """New publishers of one round whose casks show one party (app.cyanide.*) are not made, and a name the
        readers put at a publisher in TAX stays apart when its party is that of another publisher in TAX (TP5)."""
        zap = lambda ident: [{"zap": [{"trash": [f"~/Library/Preferences/{ident}.plist"]}]}]
        gh = lambda owner, repo: f"https://github.com/{owner}/{repo}/releases/download/1/{repo}.dmg"
        for key in ("steipe", "peter-s"):
            write(self.root, f"publishers/{key}.yaml", f"key: {key}\nname: {key}\nsource: https://{key}.example/\naliases: []\n")
        write(self.root, "products/steipe/repobar.yaml", product(
            "steipe/repobar", "Repobar", f"identifiers:\n- homebrew: repobar\n  source: {BREW}repobar\n"))
        write(self.root, "products/peter-s/codebar.yaml", product(
            "peter-s/codebar", "Codebar", f"identifiers:\n- homebrew: codebar\n  source: {BREW}codebar\n"))
        new = [("marker", "Marker", "marker-app", zap("app.cyanide.marker")),
               ("lunar", "Lunar", "lunar-app", zap("app.cyanide.lunar")),
               ("grabber", "Grabber", "grabber-app", zap("app.cyanide.grabber")),
               ("solo", "Solo", "solo-app", zap("app.soloworks.solo"))]
        write(self.tmp, "cask.json", json.dumps(
            [{"token": t, "name": [n], "homepage": f"https://github.com/{p}/{n}", "url": gh(p, n), "artifacts": a}
             for t, n, p, a in new] +
            [{"token": t, "name": [t.title()], "homepage": f"https://github.com/steipete/{t}", "url": gh("steipete", t)}
             for t in ("repobar", "codebar", "trimmer")]))
        table(self.root, settled.LISTS["B"][0], [
            ["token", "outcome", "reason", "product", "name", "homepage", "page"],
            *[[t, "apart", "its homepage lies on a site with many owners: the domain names no publisher", "", n,
               f"https://github.com/{p}/{n}", BREW + t] for t, n, p, _ in new],
            ["trimmer", "apart", "its homepage lies on a site with many owners: the domain names no publisher", "",
             "Trimmer", "https://github.com/steipete/trimmer", BREW + "trimmer"]])
        table(self.tmp, "read.csv", [READ[0], *[["B", t, "new-publisher", "", "", p] for t, _, p, _ in new],
                                     ["B", "trimmer", "existing-publisher", "", "steipe", ""]])
        got, by = self.run_round()
        for t in ("marker", "lunar", "grabber"):
            self.assertEqual(by[t][0], "apart", t)
            self.assertFalse((self.root / f"publishers/{t}-app.yaml").exists(), t)
        self.assertIn("another new publisher", next(n for n in got["names"] if n.id == "marker").reason)
        self.assertEqual(by["solo"], ("taken-in", "solo-app/solo"))
        self.assertEqual(by["trimmer"][0], "apart")
        self.assertIn("peter-s", next(n for n in got["names"] if n.id == "trimmer").reason)
        self.assertFalse((self.root / "products/steipe/trimmer.yaml").exists())

    def pair_case(self, casks, read, existing=()):
        """Publishers alpha and beta in TAX, `existing` products with a token, the casks and the verdicts of a round."""
        for key in ("alpha", "beta"):
            write(self.root, f"publishers/{key}.yaml", f"key: {key}\nname: {key}\nsource: https://{key}.example/\naliases: []\n")
            write(self.root, f"products/{key}/base.yaml", product(f"{key}/base", "Base"))
        for key, name, token in existing:
            write(self.root, f"products/{key}.yaml", product(
                key, name, f"identifiers:\n- homebrew: {token}\n  source: {BREW}{token}\n"))
        gh = lambda owner, repo: f"https://github.com/{owner}/{repo}/releases/download/1/{repo}.dmg"
        write(self.tmp, "cask.json", json.dumps([{"token": t, "name": [t.title()], "homepage": f"https://github.com/{o}/{t}",
                                                 "url": gh(o, t)} for t, o in casks]))
        table(self.root, settled.LISTS["B"][0], [
            ["token", "outcome", "reason", "product", "name", "homepage", "page"],
            *[[t, "apart", "x", "", t.title(), f"https://github.com/{o}/{t}", BREW + t] for t, o in casks]])
        table(self.tmp, "read.csv", [READ[0], *read])
        return self.run_round()

    def test_a_new_publisher_and_a_product_at_a_publisher_in_tax_in_one_round(self):
        """Case A: one cask goes to alpha, one of the same GitHub owner makes a new publisher in the same round."""
        got, by = self.pair_case([("lantern", "xowner"), ("compass", "xowner")],
                                 [["B", "lantern", "existing-publisher", "", "alpha", ""],
                                  ["B", "compass", "new-publisher", "", "", "xowner"]])
        self.assertLess(sum(by[t][0] != "apart" for t in ("lantern", "compass")), 2)
        self.assertIn("Pairs of publishers that would share a party form after this round and did not before: 1.",
                      got["report"])

    def test_two_products_at_two_publishers_in_tax_in_one_round(self):
        """Case B: two casks of one GitHub owner go to alpha and to beta in the same round."""
        got, by = self.pair_case([("lantern", "yowner"), ("compass", "yowner")],
                                 [["B", "lantern", "existing-publisher", "", "alpha", ""],
                                  ["B", "compass", "existing-publisher", "", "beta", ""]])
        self.assertEqual([by[t][0] for t in ("lantern", "compass")], ["apart", "apart"])
        self.assertIn("alpha / beta: yowner", got["report"])
        self.assertFalse((self.root / "products/alpha/lantern.yaml").exists())

    def test_a_token_on_a_product_in_tax(self):
        """A token on a product in TAX whose GitHub owner is that of another publisher's product."""
        got, by = self.pair_case([("canario", "zowner"), ("river", "zowner")],
                                 [["B", "river", "existing-product", "alpha/river", "", ""]],
                                 existing=[("beta/canario", "Canario", "canario"), ("alpha/river", "River", "river-old")])
        self.assertEqual(by["river"][0], "apart")
        self.assertIn("alpha / beta: zowner", got["report"])
        self.assertNotIn("homebrew: river\n", (self.root / "products/alpha/river.yaml").read_text())

    def test_a_round_that_makes_no_pair_reports_none(self):
        got, _ = self.run_round()
        self.assertIn("did not before: 0.", got["report"])

    def test_a_second_round_changes_nothing(self):
        self.run_round()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        _, by = self.run_round()
        after = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(by["sled"][1], "acme/sled")
        self.assertEqual(by["pen"][1], "someone/pen")


if __name__ == "__main__":
    unittest.main()
