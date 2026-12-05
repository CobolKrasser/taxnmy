"""References the fillers already know: tools/knownrefs.py on a made-up endoflife dump, CPE dictionary and
dataset, without network. No test reads products/ or publishers/ of the repository."""

import io
import json
import shutil
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import knownrefs  # noqa: E402

EOL = {"version": 1, "lines": ["device"], "also": ["https://github.example/products/{slug}.md"]}
API = "https://nvd.example/cpes?cpeMatchString={value}"
PAGE = "https://endoflife.date/{slug}"

DUMP = {"result": [
    # linked through the page the product came from
    {"name": "rocket", "category": "app", "identifiers": [
        {"type": "purl", "id": "pkg:npm/rocket@1.2"},
        {"type": "cpe", "id": "cpe:/a:acme:rocket"},
        {"type": "cpe", "id": "cpe:2.3:a:acme:rocket:*:*:*:*:*:*:*:*"},  # the same CPE once more
        {"type": "purl", "id": "pkg:deb/debian/rocket"},              # a build of a distribution
        {"type": "purl", "id": "pkg:docker/acme/rocket"},             # an image under the publisher's name
        {"type": "purl", "id": "pkg:docker/library/rocket"},          # an image of a third party
        {"type": "repology", "id": "rocket"}]},                       # no kind of TAX
    # linked through a reference the product carries
    {"name": "comet", "category": "framework", "identifiers": [
        {"type": "purl", "id": "pkg:pypi/comet"},
        {"type": "purl", "id": "pkg:github/acme/comet"}]},
    # linked to two products: nothing is added
    {"name": "twin", "category": "app", "identifiers": [
        {"type": "purl", "id": "pkg:npm/twin"},
        {"type": "purl", "id": "pkg:npm/twin-cli"}]},
    # a line of devices names no product
    {"name": "acme-phone", "category": "device", "identifiers": [{"type": "purl", "id": "pkg:npm/phone"}]},
    # a page whose reference another product carries: linked to two products
    {"name": "taken", "category": "app", "identifiers": [{"type": "purl", "id": "pkg:npm/zed-tool"}]},
]}


def product(key, source, identifiers="identifiers: []\n", publisher=None):
    pub = publisher or key.split("/")[0]
    return (f"key: {key}\npublisher: {pub}\nname: {key.split('/')[1].title()}\nkind: software\nsource: {source}\n"
            f"versions:\n  source: {source}\n{identifiers}aliases: []\n")


def ids(*pairs):
    return "identifiers:\n" + "".join(f"- {k}: {v}\n  source: https://src.example/\n" for k, v in pairs)


def dictionary(rows):
    """A feed of the CPE dictionary as the NVD gives it: a tar.gz of JSON chunks."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = json.dumps({"format": "NVD_CPE", "products": [{"cpe": r} for r in rows]}).encode()
        info = tarfile.TarInfo("chunks/chunk-1.json")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def cpe(name, title="", deprecated_by=(), refs=()):
    row = {"cpeName": name + ":-:*:*:*:*:*:*:*", "deprecated": bool(deprecated_by),
           "titles": [{"title": title, "lang": "en"}] if title else []}
    if deprecated_by:
        row["deprecatedBy"] = [{"cpeName": d + ":1.0:*:*:*:*:*:*:*"} for d in deprecated_by]
    if refs:
        row["refs"] = [{"ref": r} for r in refs]
    return row


ROWS = [
    # old vendor of a product, every name deprecated in favour of the new vendor
    cpe("cpe:2.3:a:oldco:nova", "Oldco Nova", ["cpe:2.3:a:acme:nova"]),
    cpe("cpe:2.3:a:acme:nova", "Acme Nova"),
    # a product written otherwise by the same vendor
    cpe("cpe:2.3:a:acme:star_gazer", "Acme Star Gazer", ["cpe:2.3:a:acme:stargazer"]),
    # renamed into another product name: not one product by the rule
    cpe("cpe:2.3:a:acme:orbit", "Acme Orbit", ["cpe:2.3:a:acme:orbit_server"]),
    # renamed into another part: a device into its operating system
    cpe("cpe:2.3:h:acme:box", "Acme Box", ["cpe:2.3:o:acme:box_os"]),
    # partly deprecated: some names stay, so the old name is not gone
    cpe("cpe:2.3:a:acme:moon:1", "Acme Moon", ["cpe:2.3:a:acmeinc:moon"]),
    cpe("cpe:2.3:a:acme:moon:2", "Acme Moon"),
    # the page a product came from, named by one CPE
    cpe("cpe:2.3:a:acme:pulsar", "Acme Pulsar", refs=["https://acme.example/pulsar/"]),
    # a page named by two CPEs
    cpe("cpe:2.3:a:acme:quasar", "Acme Quasar", refs=["https://acme.example/q"]),
    cpe("cpe:2.3:a:acme:quasar_pro", "Acme Quasar Pro", refs=["https://acme.example/q"]),
    # a rename whose other name another product carries
    cpe("cpe:2.3:a:oldco:comet2", "Oldco Comet2", ["cpe:2.3:a:acme:comet2"]),
    cpe("cpe:2.3:a:acme:comet2", "Acme Comet2"),
    # a page that two products came from, named by one CPE: it would go onto both
    cpe("cpe:2.3:a:acme:vega", "Acme Vega", refs=["https://acme.example/vega"]),
    # a page of a product that carries another CPE already
    cpe("cpe:2.3:a:acme:sirius", "Acme Sirius", refs=["https://acme.example/sirius"]),
    # the page of software, named by the CPE of the firmware of a device: the part does not fit
    cpe("cpe:2.3:o:acme:wan_firmware", "Acme WAN Firmware", refs=["https://acme.example/wan"]),
    # two products of one page, each with a CPE of its own on the page: the page names more than one
    cpe("cpe:2.3:h:acme:watch_1", "Acme Watch 1", refs=["https://acme.example/watch"]),
    cpe("cpe:2.3:h:acme:watch_2", "Acme Watch 2", refs=["https://acme.example/watch"]),
    # proposals on the name alone, judged
    cpe("cpe:2.3:a:acme:hydra", "Acme Hydra"),
    cpe("cpe:2.3:h:acme:lyra", "Acme Lyra"),
    cpe("cpe:2.3:a:acme:draco", "Acme Draco"),
    # a title equal to a product's name: a proposal only
    cpe("cpe:2.3:a:acme:nebula", "Acme Nebula"),
]


class KnownRefsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "data"
        for pub in ("acme", "zed"):
            self.write(f"publishers/{pub}.yaml", f"key: {pub}\nname: {pub.title()}\nsource: https://{pub}.example/\naliases: []\n")
        self.write("products/acme/rocket.yaml", product("acme/rocket", PAGE.format(slug="rocket")))
        self.write("products/acme/comet.yaml", product("acme/comet", "https://github.com/acme/comet",
                                                       ids(("purl", "pkg:pypi/comet"))))
        self.write("products/acme/twin.yaml", product("acme/twin", PAGE.format(slug="twin")))
        self.write("products/acme/twin-cli.yaml", product("acme/twin-cli", "https://github.com/acme/twin",
                                                          ids(("purl", "pkg:npm/twin-cli"))))
        self.write("products/acme/taken.yaml", product("acme/taken", "https://github.example/products/taken.md"))
        self.write("products/zed/tool.yaml", product("zed/tool", "https://zed.example/", ids(("purl", "pkg:npm/zed-tool"))))
        self.write("products/acme/nova.yaml", product("acme/nova", "https://acme.example/nova", ids(("cpe", "cpe:2.3:a:oldco:nova"))))
        self.write("products/acme/stargazer.yaml", product("acme/stargazer", "https://acme.example/sg", ids(("cpe", "cpe:2.3:a:acme:stargazer"))))
        self.write("products/acme/orbit.yaml", product("acme/orbit", "https://acme.example/orbit", ids(("cpe", "cpe:2.3:a:acme:orbit"))))
        self.write("products/acme/box.yaml", product("acme/box", "https://acme.example/box", ids(("cpe", "cpe:2.3:h:acme:box"))))
        self.write("products/acme/moon.yaml", product("acme/moon", "https://acme.example/moon", ids(("cpe", "cpe:2.3:a:acme:moon"))))
        self.write("products/acme/pulsar.yaml", product("acme/pulsar", "https://acme.example/pulsar"))
        self.write("products/acme/quasar.yaml", product("acme/quasar", "https://acme.example/q"))
        self.write("products/acme/comet2.yaml", product("acme/comet2", "https://acme.example/c2", ids(("cpe", "cpe:2.3:a:acme:comet2"))))
        self.write("products/zed/comet2.yaml", product("zed/comet2", "https://zed.example/c2", ids(("cpe", "cpe:2.3:a:oldco:comet2"))))
        self.write("products/acme/vega.yaml", product("acme/vega", "https://acme.example/vega"))
        self.write("products/acme/vega-pro.yaml", product("acme/vega-pro", "https://acme.example/vega"))
        self.write("products/acme/sirius.yaml", product("acme/sirius", "https://acme.example/sirius",
                                                        ids(("cpe", "cpe:2.3:a:acme:sirius_old"))))
        self.write("products/acme/wan-controller.yaml", product("acme/wan-controller", "https://acme.example/wan"))
        for name in ("hydra", "lyra", "draco"):
            self.write(f"products/acme/{name}.yaml", product(f"acme/{name}", f"https://acme.example/{name}"))
        for n in ("1", "2"):
            self.write(f"products/acme/watch-{n}.yaml", product(f"acme/watch-{n}", "https://acme.example/watch").replace(
                "kind: software", "kind: device"))
        self.write("products/acme/nebula.yaml", product("acme/nebula", "https://acme.example/nebula"))
        path = self.tmp / "dict.tar.gz"
        path.write_bytes(dictionary(ROWS))
        self.dictionary = knownrefs.read_dictionary(path)
        self.result = knownrefs.run(self.root, self.tmp / "out", DUMP, self.dictionary, eol=EOL, api=API)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, rel, text):
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")

    def added(self, rel):
        return [{k: v for k, v in i.items()} for i in self.result["add"].get(rel, ([], ""))[0]]

    def reasons(self, rel):
        return {f.value: f.reason for f in self.result["found"] if f.file == rel and f.reason}

    def test_page_link_adds_cpe_and_purl_without_version(self):
        got = self.added("products/acme/rocket.yaml")
        self.assertIn({"purl": "pkg:npm/rocket", "source": PAGE.format(slug="rocket")}, got)
        self.assertIn({"cpe": "cpe:2.3:a:acme:rocket", "source": PAGE.format(slug="rocket")}, got)
        self.assertEqual(sum("cpe" in i for i in got), 1)  # CPE 2.2 and 2.3 of one name: once

    def test_build_of_a_third_party_is_not_added(self):
        got = [i.get("purl") for i in self.added("products/acme/rocket.yaml")]
        self.assertIn("pkg:docker/acme/rocket", got)
        self.assertNotIn("pkg:deb/debian/rocket", got)
        self.assertNotIn("pkg:docker/library/rocket", got)
        self.assertEqual(self.reasons("products/acme/rocket.yaml")["pkg:deb/debian/rocket"], "a build a third party makes")

    def test_reference_link(self):
        self.assertEqual(self.added("products/acme/comet.yaml"),
                         [{"purl": "pkg:github/acme/comet", "source": PAGE.format(slug="comet")}])

    def test_page_at_two_products_adds_nothing(self):
        self.assertNotIn("products/acme/twin.yaml", self.result["add"])
        self.assertNotIn("products/acme/twin-cli.yaml", self.result["add"])
        self.assertIn("linked to 2 products", self.reasons("products/acme/twin.yaml")["pkg:npm/twin"])

    def test_reference_of_another_product_is_not_added(self):
        self.assertNotIn("products/acme/taken.yaml", self.result["add"])
        self.assertIn("linked to 2 products", self.reasons("products/acme/taken.yaml")["pkg:npm/zed-tool"])
        self.assertNotIn("products/acme/comet2.yaml", self.result["add"])
        self.assertNotIn("products/zed/comet2.yaml", self.result["add"])
        self.assertEqual(self.reasons("products/acme/comet2.yaml")["cpe:2.3:a:oldco:comet2"],
                         "another product carries it: products/zed/comet2.yaml")

    def test_line_of_devices_names_no_product(self):
        self.assertFalse([f for f in self.result["found"] if f.value == "pkg:npm/phone"])

    def test_renamed_vendor_both_ways(self):
        self.assertEqual(self.added("products/acme/nova.yaml"),
                         [{"cpe": "cpe:2.3:a:acme:nova", "source": API.format(value="cpe:2.3:a:acme:nova")}])
        self.assertEqual([i["cpe"] for i in self.added("products/acme/stargazer.yaml")], ["cpe:2.3:a:acme:star_gazer"])

    def test_rename_into_another_product_or_part_is_listed(self):
        self.assertNotIn("products/acme/orbit.yaml", self.result["add"])
        self.assertNotIn("products/acme/box.yaml", self.result["add"])
        self.assertEqual(self.reasons("products/acme/box.yaml")["cpe:2.3:o:acme:box_os"],
                         "renamed into another product name or part")

    def test_partly_deprecated_is_no_rename(self):
        self.assertNotIn("products/acme/moon.yaml", self.result["add"])

    def test_dictionary_page_link(self):
        self.assertEqual([i["cpe"] for i in self.added("products/acme/pulsar.yaml")], ["cpe:2.3:a:acme:pulsar"])
        self.assertNotIn("products/acme/quasar.yaml", self.result["add"])

    def test_reference_never_goes_onto_two_products(self):
        self.assertNotIn("products/acme/vega.yaml", self.result["add"])
        self.assertNotIn("products/acme/vega-pro.yaml", self.result["add"])
        self.assertEqual(self.reasons("products/acme/vega.yaml")["cpe:2.3:a:acme:vega"],
                         "it would go onto more than one product: products/acme/vega-pro.yaml, products/acme/vega.yaml")
        added = [knownrefs.same(k, v) for new, _ in self.result["add"].values() for i in new
                 for k, v in i.items() if k != "source"]
        self.assertEqual(len(added), len(set(added)))

    def test_page_adds_no_cpe_to_a_product_with_another(self):
        self.assertNotIn("products/acme/sirius.yaml", self.result["add"])
        self.assertEqual(self.reasons("products/acme/sirius.yaml")["cpe:2.3:a:acme:sirius"],
                         "the product carries another CPE")

    def test_name_alone_is_a_proposal(self):
        self.assertNotIn("products/acme/nebula.yaml", self.result["add"])
        self.assertIn(("products/acme/nebula.yaml", "Nebula", "Acme", "software", "cpe:2.3:a:acme:nebula", "Acme Nebula", ""),
                      self.result["proposals"])

    def test_page_cpe_whose_part_does_not_fit_the_kind(self):
        self.assertNotIn("products/acme/wan-controller.yaml", self.result["add"])
        self.assertEqual(self.reasons("products/acme/wan-controller.yaml")["cpe:2.3:o:acme:wan_firmware"],
                         "the part of the CPE does not fit the kind of the product")

    def test_judged_proposals(self):
        judged = {("products/acme/hydra.yaml", "cpe:2.3:a:acme:hydra"): ("add", "same program and vendor"),
                  ("products/acme/lyra.yaml", "cpe:2.3:h:acme:lyra"): ("add", "same name"),
                  ("products/acme/draco.yaml", "cpe:2.3:a:acme:draco"): ("no", "CPE is the series")}
        result = knownrefs.plan(self.root, None, self.dictionary, EOL, API, judged)
        self.assertEqual(result["add"]["products/acme/hydra.yaml"][0],
                         [{"cpe": "cpe:2.3:a:acme:hydra", "source": API.format(value="cpe:2.3:a:acme:hydra")}])
        self.assertNotIn("products/acme/lyra.yaml", result["add"])  # judged add, but h on software
        self.assertNotIn("products/acme/draco.yaml", result["add"])
        why = {f.value: f.reason for f in result["found"] if f.reason}
        self.assertEqual(why["cpe:2.3:h:acme:lyra"], "the part of the CPE does not fit the kind of the product")
        self.assertEqual(why["cpe:2.3:a:acme:draco"], "judged: CPE is the series")
        left = {p[0] for p in result["proposals"]}
        self.assertNotIn("products/acme/hydra.yaml", left)
        self.assertIn("products/acme/nebula.yaml", left)  # not judged: stays a proposal

    def test_judged_add_wins_over_a_page_that_withholds(self):
        judged = {("products/acme/watch-1.yaml", "cpe:2.3:h:acme:watch_1"): ("add", "same model and vendor")}
        self.assertEqual(self.reasons("products/acme/watch-1.yaml")["cpe:2.3:h:acme:watch_1"],
                         "the page names more than one CPE")
        result = knownrefs.plan(self.root, None, self.dictionary, EOL, API, judged)
        self.assertEqual([i["cpe"] for i in result["add"]["products/acme/watch-1.yaml"][0]], ["cpe:2.3:h:acme:watch_1"])
        self.assertNotIn("products/acme/watch-2.yaml", result["add"])

    def test_judged_file(self):
        path = self.tmp / "judged.csv"
        path.write_text("file,cpe,verdict,reason\nproducts/acme/hydra.yaml,cpe:2.3:a:acme:hydra,add,same program\n",
                        encoding="utf-8")
        self.assertEqual(knownrefs.read_judged(path),
                         {("products/acme/hydra.yaml", "cpe:2.3:a:acme:hydra"): ("add", "same program")})

    def test_only_adds(self):
        for rel, (new, after) in self.result["add"].items():
            before = (self.root / rel).read_text(encoding="utf-8")
            data = yaml.safe_load(after)
            old = yaml.safe_load(before)
            self.assertEqual(data["identifiers"][:len(old.get("identifiers") or [])], old.get("identifiers") or [])
            self.assertEqual({k: v for k, v in data.items() if k != "identifiers"},
                             {k: v for k, v in old.items() if k != "identifiers"})
        self.assertFalse((self.root / "products/acme/rocket.yaml").read_text().count("pkg:npm/rocket"))  # dry run

    def test_outputs(self):
        out = self.tmp / "out"
        for name in ("report.md", "added.csv", "withheld.csv", "proposals.csv"):
            self.assertTrue((out / name).exists(), name)
        self.assertTrue((out / "data/products/acme/rocket.yaml").exists())


class NamesTest(unittest.TestCase):
    def test_cpe_name(self):
        self.assertEqual(knownrefs.cpe_name("cpe:/o:acme:os"), "cpe:2.3:o:acme:os")
        self.assertEqual(knownrefs.cpe_name("cpe:2.3:a:acme:tool:1.0:*:*:*:*:*:*:*"), "cpe:2.3:a:acme:tool")
        self.assertIsNone(knownrefs.cpe_name("cpe:2.3:a:acme:*"))
        self.assertIsNone(knownrefs.cpe_name("not a cpe"))

    def test_purl_name(self):
        self.assertEqual(knownrefs.purl_name("pkg:npm/%40acme/core@1.0?x=y#sub"), "pkg:npm/%40acme/core")

    def test_fits(self):
        self.assertTrue(knownrefs.fits("cpe:2.3:a:acme:tool", "software"))
        self.assertTrue(knownrefs.fits("cpe:2.3:h:acme:box", "device"))
        self.assertTrue(knownrefs.fits("cpe:2.3:o:acme:box_firmware", "device"))
        self.assertTrue(knownrefs.fits("cpe:2.3:o:acme:os", "operating-system"))
        self.assertFalse(knownrefs.fits("cpe:2.3:o:acme:box_firmware", "software"))
        self.assertFalse(knownrefs.fits("cpe:2.3:h:acme:box", "software"))
        self.assertFalse(knownrefs.fits("cpe:2.3:o:acme:os", "device"))

    def test_same_product(self):
        self.assertTrue(knownrefs.same_product("cpe:2.3:a:old:tool", "cpe:2.3:a:new:tool"))
        self.assertTrue(knownrefs.same_product("cpe:2.3:a:acme:my_tool", "cpe:2.3:a:acme:mytool"))
        self.assertFalse(knownrefs.same_product("cpe:2.3:a:acme:tool", "cpe:2.3:a:acme:tool_server"))
        self.assertFalse(knownrefs.same_product("cpe:2.3:h:acme:tool", "cpe:2.3:o:acme:tool"))


if __name__ == "__main__":
    unittest.main()
