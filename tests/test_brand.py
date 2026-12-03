"""TAX-81: a product carries its brand and its publisher apart. The key starts with the brand
(TK2); the brand is the publisher, unless the product carries another brand (`brand`). A change
that replaces the brand is rejected; one that replaces only the publisher stands on the evidence
of the new publisher (TV5)."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import alias  # noqa: E402
import guard  # noqa: E402
import lint  # noqa: E402
import pr_referee  # noqa: E402
import referee  # noqa: E402
from test_referee import FIXTURES  # noqa: E402

LUMO = "key: lumo\nname: Lumo\nsource: https://www.lumo.example/\naliases: []\n"
LIGHTCO = "key: lightco\nname: Lightco\nsource: https://www.lightco.example/\naliases: []\n"


def product(key="lumo/a60", publisher="lumo", brand=None, aliases=()):
    text = f"key: {key}\npublisher: {publisher}\n"
    if brand is not None:
        text += f"brand: {brand}\n"
    text += ("name: A60\nkind: device\nsource: https://www.lumo.example/a60\nversions:\n"
             "  source: https://www.lumo.example/a60/firmware\nidentifiers: []\n")
    return text + ("aliases: []\n" if not aliases else "aliases:\n" + "".join(f"- {a}\n" for a in aliases))


class Data(unittest.TestCase):
    """A data root of the fixtures, with the brand Lumo and the publisher Lightco."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copytree(FIXTURES / "data", self.root, dirs_exist_ok=True)
        self.write("publishers/lumo.yaml", LUMO)
        self.write("publishers/lightco.yaml", LIGHTCO)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def errors(self, rel):
        return [f for f in lint.lint(self.root, REPO / "schema") if f.level == "error" and f.file == rel]


class SchemaAndLintTest(Data):
    def test_the_schema_takes_an_optional_brand(self):
        """Criterion 1: `brand` is optional; a file without it stays valid."""
        schema = lint.validators_for(REPO / "schema")["product"]
        for text in (product(), product(publisher="lightco", brand="lumo")):
            with self.subTest(text=text):
                self.assertEqual(list(schema.iter_errors(yaml.safe_load(text))), [])

    def test_a_product_under_its_brand_passes(self):
        """Criteria 2 and 3: the key starts with the brand; publisher and brand each have a file."""
        self.write("products/lumo/a60.yaml", product(publisher="lightco", brand="lumo"))
        self.assertEqual(self.errors("products/lumo/a60.yaml"), [])

    def test_a_product_without_brand_starts_with_its_publisher(self):
        self.write("products/lumo/a60.yaml", product())
        self.assertEqual(self.errors("products/lumo/a60.yaml"), [])

    def test_a_product_with_brand_under_the_folder_of_its_publisher_is_refused(self):
        """Criterion 5: a product with `brand` under the folder of its publisher."""
        rel = "products/lightco/a60.yaml"
        self.write(rel, product(key="lightco/a60", publisher="lightco", brand="lumo"))
        found = self.errors(rel)
        self.assertEqual([f.rule for f in found], ["TK2"], found)
        self.assertIn("does not start with the brand 'lumo'", found[0].message)

    def test_a_brand_without_a_file_is_refused(self):
        """Criteria 2 and 5: a `brand` without a record in publishers/."""
        rel = "products/nobrand/a60.yaml"
        self.write(rel, product(key="nobrand/a60", publisher="lightco", brand="nobrand"))
        found = self.errors(rel)
        self.assertEqual([f.rule for f in found], ["TE1"], found)
        self.assertIn("brand 'nobrand' has no file publishers/nobrand.yaml", found[0].message)

    def test_a_brand_equal_to_the_publisher_is_refused(self):
        """Criterion 3: `brand` is recorded only where it is another name than the publisher's."""
        rel = "products/lumo/a60.yaml"
        self.write(rel, product(publisher="lumo", brand="lumo"))
        found = self.errors(rel)
        self.assertEqual([f.rule for f in found], ["TK2"], found)
        self.assertIn("is the publisher", found[0].message)


class ReplaceTest(Data):
    """Criterion 4: TV5 on the brand and on the publisher."""

    OLD = product()

    def stage(self, new):
        rel = "products/lumo/a60.yaml"
        self.write(rel, self.OLD)
        return referee.Stager(self.root).stage_files({rel: new})

    def test_guard_tells_the_brand_from_the_publisher(self):
        old = {"publisher": "lumo"}
        self.assertEqual(guard.moves(old, {"publisher": "lightco", "brand": "lumo"})[0], "")
        self.assertEqual(guard.new_publisher(old, {"publisher": "lightco", "brand": "lumo"}), "lightco")
        self.assertIn("the brand 'lumo' becomes 'lightco'", guard.moves(old, {"publisher": "lightco"})[0])
        self.assertIsNone(guard.new_publisher(old, {"publisher": "lightco"}))
        self.assertIn("the brand 'lumo' becomes 'other'",
                      guard.moves({"publisher": "lightco", "brand": "lumo"}, {"publisher": "lightco", "brand": "other"})[0])

    def test_a_change_that_replaces_the_brand_is_rejected(self):
        """Criterion 5: a change that replaces the brand gives an error."""
        st = self.stage(product(publisher="lightco"))  # no brand: the brand would become lightco
        self.assertIn("TV5", [f.rule for f in st.findings if f.level == "error"])
        self.assertIn("may not replace the brand", next(f.message for f in st.findings if f.rule == "TV5"))

    def test_a_change_of_the_publisher_alone_stands_on_a_page_of_the_new_publisher(self):
        st = self.stage(product(publisher="lightco", brand="lumo"))
        self.assertNotIn("TV5", [f.rule for f in st.findings])
        self.assertEqual(st.brand.get("name"), "Lumo")

        class Reader:
            def __init__(self, text):
                self.text, self.urls = text, []

            def fetch(self, url, product=""):
                self.urls.append(url)
                return referee.Source(url, "200", self.text if "lightco" in url else "Other page.")

        names = Reader("Lightco brings the Lumo lamps to market.")
        self.assertEqual(referee.replacement_fault(st, names), "")
        self.assertEqual(names.urls, ["https://www.lightco.example/"], "only pages on the new publisher's domain")
        silent = Reader("Lightco makes lamps.")
        self.assertIn("names the brand 'Lumo'", referee.replacement_fault(st, silent))
        self.assertIn("nothing was read", referee.replacement_fault(st, None))

    def test_a_brand_page_is_no_evidence_of_the_publisher(self):
        """The evidence is a page of the new publisher; the brand's own site does not count (yet)."""
        st = self.stage(product(publisher="lightco", brand="lumo"))

        class BrandOnly:
            def fetch(self, url, product=""):
                return referee.Source(url, "200", "Lumo" if "lumo" in url else "Nothing here.")

        self.assertIn("no page on its domain lightco.example", referee.replacement_fault(st, BrandOnly()))


class ToolsReadTheFieldTest(Data):
    """Criterion 7: what derives the publisher from the folder or the key reads the field."""

    def test_an_alias_under_the_publisher_or_the_brand_is_its_own(self):
        p = {"key": "lumo/a60", "publisher": "lightco", "brand": "lumo"}
        self.assertEqual(alias.foreign(p, ["lightco/lumo-a60", "lumo/a-60", "other/a60"]), ["other/a60"])

    def test_the_referee_finds_the_products_of_a_publisher_under_another_brand(self):
        self.write("products/lumo/a60.yaml", product(publisher="lightco", brand="lumo"))
        stager = referee.Stager(self.root)
        stager.stage_files({})
        self.assertEqual(stager._products_of("lightco"), ["products/lumo/a60.yaml"])
        self.assertEqual(stager._products_of("lumo"), [])
        self.assertEqual(stager._products_of("lumo", folder=True), ["products/lumo/a60.yaml"])

    def test_a_pull_request_brings_the_brand_file_with_the_product(self):
        files = {"products/lumo/a60.yaml": product(publisher="lightco", brand="lumo"),
                 "publishers/lumo.yaml": LUMO, "publishers/lightco.yaml": LIGHTCO}
        groups = pr_referee.group(files)
        self.assertEqual(len(groups), 1, groups)
        self.assertEqual(set(groups[0]["files"]), set(files))


class BrandTestsetTest(unittest.TestCase):
    """Criterion 8: the test set of brand.yaml stages as it says, and code settles TP5 only where the
    versions are on the publisher's domain."""

    def test_the_cases_stage_as_they_say(self):
        cases = referee.load_cases(REPO / "referee/testset/brand.yaml")
        self.assertEqual([c.id for c in cases], ["G81", "G82", "G83", "G84", "B81", "B82", "G85"])
        stager = referee.Stager(referee.TESTSET_DATA)
        for case in cases:
            with self.subTest(case=case.id):
                st = stager.stage(case)
                self.assertTrue(st.lint_ok, st.lint_seen)
                self.assertTrue(st.product.get("brand"))
                self.assertEqual(referee.hold(st, []), {})


if __name__ == "__main__":
    unittest.main()
