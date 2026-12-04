"""The parent of a publisher (schema field `parent`) and the second source of a product (`second_source`).

Each test builds its own made-up dataset; no test reads products/ or publishers/ of the repository."""

import json
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import guard  # noqa: E402
import lint  # noqa: E402
import parents  # noqa: E402
import test_csaf  # noqa: E402
import test_endoflife  # noqa: E402
import test_ev  # noqa: E402
import test_lvfs  # noqa: E402
import test_winget  # noqa: E402
from test_rerun import add_publisher, snapshot  # noqa: E402

PRODUCT = """\
key: acme/box
publisher: acme
name: Box
kind: device
source: https://www.acme-shop.example/box
versions:
  source: https://www.acme-shop.example/box/firmware
"""


def publisher(key: str, parent: str | None = None, source: str | None = None) -> str:
    text = f"key: {key}\nname: {key.capitalize()}\nsource: https://www.{key}.example/\n"
    if parent is not None:
        text += f"parent:\n  key: {parent}\n  source: {source or f'https://www.{parent}.example/news/{key}'}\n"
    return text


class Data(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        for key in ("acme", "bolt", "cog"):
            self.write(f"publishers/{key}.yaml", publisher(key))
        self.write("products/acme/box.yaml", PRODUCT)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")

    def errors(self, changed=None):
        return [f for f in lint.lint(self.root, REPO / "schema", changed) if f.level == "error"]


class ParentLintTest(Data):
    """A publisher can carry one parent, with a source; the lint refuses an unknown parent and a cycle."""

    def test_a_publisher_without_a_parent_is_valid(self):
        self.assertEqual(self.errors(), [])

    def test_a_parent_in_tax_with_a_source_is_valid(self):
        self.write("publishers/bolt.yaml", publisher("bolt", "acme"))
        self.write("publishers/cog.yaml", publisher("cog", "bolt"))
        self.assertEqual(self.errors(), [])

    def test_the_schema_has_an_optional_parent_with_a_key_and_a_source(self):
        schema = json.loads((REPO / "schema/publisher.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("parent", schema["required"])
        self.assertEqual(schema["properties"]["parent"]["required"], ["key", "source"])

    def test_a_parent_without_a_source_or_with_more_fails(self):
        for text in ("parent:\n  key: acme\n", "parent: acme\n",
                     "parent:\n  key: acme\n  source: http://www.acme.example/\n",
                     "parent:\n  key: acme\n  source: https://www.acme.example/\n  since: 2020\n"):
            with self.subTest(text=text):
                self.write("publishers/bolt.yaml", publisher("bolt") + text)
                found = self.errors()
                self.assertEqual([(f.file, f.rule) for f in found], [("publishers/bolt.yaml", "TE1")], found)

    def test_a_parent_on_an_internal_address_fails(self):
        self.write("publishers/bolt.yaml", publisher("bolt", "acme", "https://10.0.0.1/acme"))
        found = self.errors()
        self.assertEqual([(f.file, f.line, f.rule) for f in found], [("publishers/bolt.yaml", 6, "TE1")], found)

    def test_a_parent_that_is_not_in_tax_fails(self):
        self.write("publishers/bolt.yaml", publisher("bolt", "nobody"))
        found = self.errors()
        self.assertEqual([(f.file, f.line, f.rule) for f in found], [("publishers/bolt.yaml", 5, "TE1")], found)
        self.assertIn("has no file publishers/nobody.yaml", found[0].message)

    def test_a_cycle_fails_on_every_publisher_in_it(self):
        cases = {
            "itself": {"acme": "acme"},
            "two": {"acme": "bolt", "bolt": "acme"},
            "three": {"acme": "bolt", "bolt": "cog", "cog": "acme"},
        }
        for name, bonds in cases.items():
            with self.subTest(name):
                for key in ("acme", "bolt", "cog"):
                    self.write(f"publishers/{key}.yaml", publisher(key, bonds.get(key)))
                found = self.errors()
                self.assertEqual(sorted(f.file for f in found), sorted(f"publishers/{k}.yaml" for k in bonds), found)
                self.assertTrue(all(f.rule == "TE1" and "cycle" in f.message for f in found), found)

    def test_a_publisher_that_leads_to_a_cycle_is_not_in_it(self):
        """The cycle is reported where it is; a publisher whose parent is in a cycle is not part of it."""
        for key, par in (("acme", "bolt"), ("bolt", "cog"), ("cog", "bolt")):
            self.write(f"publishers/{key}.yaml", publisher(key, par))
        self.assertEqual(sorted(f.file for f in self.errors()), ["publishers/bolt.yaml", "publishers/cog.yaml"])

    def test_a_changed_file_that_closes_a_cycle_fails_in_a_pull_request(self):
        self.write("publishers/acme.yaml", publisher("acme", "bolt"))
        self.write("publishers/bolt.yaml", publisher("bolt", "acme"))
        found = self.errors({"publishers/bolt.yaml"})
        self.assertEqual([(f.file, f.rule) for f in found], [("publishers/bolt.yaml", "TE1")], found)

    def test_a_parent_records_no_list_of_its_parts(self):
        """There is no list of the publishers that are part of a parent: the schema refuses one."""
        for field in ("parts", "children", "subsidiaries"):
            with self.subTest(field=field):
                self.write("publishers/bolt.yaml", publisher("bolt") + f"{field}:\n- cog\n")
                found = self.errors()
                self.assertEqual([(f.file, f.rule) for f in found], [("publishers/bolt.yaml", "TE1")], found)
                self.assertIn(f"'{field}' was unexpected", found[0].message)
        schema = json.loads((REPO / "schema/publisher.schema.json").read_text(encoding="utf-8"))
        self.assertFalse(schema["additionalProperties"])


class ParentsTest(unittest.TestCase):
    def test_related_holds_the_parents_and_the_parts_and_not_the_siblings(self):
        fam = parents.Parents({"vm": "bc", "ca": "bc", "bc": "top", "esx": "vm"})
        self.assertEqual(fam.related("vm"), {"vm", "bc", "top", "esx"})
        self.assertEqual(fam.related("bc"), {"bc", "top", "vm", "ca", "esx"})
        self.assertEqual(fam.related("alone"), {"alone"})

    def test_same_keys_at_the_parent_and_at_the_part(self):
        fam = parents.Parents({"vmware": "broadcom"})
        self.assertIn("vmware/esxi", fam.same_keys("broadcom/vmware-esxi"))
        self.assertIn("vmware/esxi", fam.same_keys("broadcom/esxi"))
        self.assertIn("broadcom/vmware-esxi", fam.same_keys("vmware/esxi"))
        self.assertEqual(fam.same_keys("other/esxi"), [])
        self.assertEqual(fam.find({"vmware/esxi": "vmware/esxi"}, "broadcom/vmware-esxi"), "vmware/esxi")
        self.assertEqual(fam.find({"vmware/esxi": "vmware/esxi"}, "cisco/esxi", None), "")

    def test_a_cycle_does_not_hang(self):
        fam = parents.Parents({"a": "b", "b": "a"})
        self.assertEqual(fam.ancestors("a"), ["b"])
        self.assertEqual(fam.related("a"), {"a", "b"})
        self.assertEqual(fam.cycle("a"), ["a", "b"])
        self.assertEqual(parents.Parents({"a": "b", "b": "c", "c": "b"}).cycle("a"), [])


# --------------------------------------------------------------------------- a fill round

def move(root: Path, to: str, keys, rename: str = "") -> list[str]:
    """Move the products with these keys to the publisher `to`, as if TAX held them there, without their
    identifiers and aliases: what the round finds of one is then only its key. The keys at `to`, in order."""
    moved = []
    for f in sorted((root / "products").glob("*/*.yaml")):
        d = yaml.safe_load(f.read_text(encoding="utf-8"))
        if d.get("key") not in keys or d.get("brand"):
            continue
        part = rename + d["key"].split("/", 1)[1]
        d.update(key=f"{to}/{part}", publisher=to)
        d.pop("identifiers", None)
        d.pop("aliases", None)
        f.unlink()
        target = root / "products" / to / f"{part}.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")
        moved.append(d["key"])
    return moved


def set_parent(root: Path, key: str, parent: str) -> None:
    path = root / "publishers" / f"{key}.yaml"
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    d["parent"] = {"key": parent, "source": f"https://news.example/{key}-{parent}"}
    path.write_text(yaml.safe_dump(d, sort_keys=False, allow_unicode=True), encoding="utf-8")


class Family:
    """A round treats a product at a parent and at a part of it as one product, and leaves it where it is (TP5).

    The first run takes products in under the publisher the round finds. Then the products move to another
    publisher, bound to it by `parent`: a part of it (`PART`), or its parent (`PARENT`). The second run, which
    proposes the same keys at the first publisher, must bring nothing and change nothing. Without the bond it
    brings the products again: that shows the bond does the work."""

    CASE: type = None
    NEWS = ("products",)
    EXTENDS = False  # the round adds a code it finds to the product in TAX (winget): the file changes, not its place

    def setUp(self):
        self.case = self.CASE("run_round")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root

    def run_round(self):
        return self.case.run_round(write=True)[0]

    def new_of(self, got):
        return {k: got[k] for k in self.NEWS if got.get(k)}

    def assertKept(self, before: dict, keys: list):
        """No file comes or goes, and each product stays with its publisher (TP5)."""
        after = snapshot(self.root)
        if self.EXTENDS:
            self.assertEqual(sorted(after), sorted(before))
        else:
            self.assertEqual(after, before)
        for key in keys:
            data = yaml.safe_load((self.root / "products" / f"{key}.yaml").read_text(encoding="utf-8"))
            self.assertEqual((data["key"], data["publisher"]), (key, key.split("/")[0]))

    def first(self):
        got = self.run_round()
        self.assertTrue(got["products"], "the first run must take something in, or the test proves nothing")
        pubs = sorted({k.split("/")[0] for k in got["products"]})
        return got, pubs

    def moved_to(self, other: str, bond: bool, other_is_part: bool, rename: str = "") -> tuple[dict, dict, list]:
        """Each publisher of the first run gets a publisher of its own (`other` + its key), bound to it as its
        part or as its parent, and its products move there."""
        got, pubs = self.first()
        keys = []
        for pub in pubs:
            to = f"{other}-{pub}"
            add_publisher(self.root, to, to.capitalize())
            if not (self.root / "publishers" / f"{pub}.yaml").is_file():
                add_publisher(self.root, pub, pub.capitalize())
            if bond:
                set_parent(self.root, *((to, pub) if other_is_part else (pub, to)))
            keys += move(self.root, to, {k for k in got["products"] if k.split("/")[0] == pub}, rename)
        self.assertTrue(keys)
        before = snapshot(self.root)
        return self.run_round(), before, keys

    def test_a_product_at_a_part_is_the_product_the_round_proposes_at_the_parent(self):
        second, before, keys = self.moved_to("zpart", bond=True, other_is_part=True)
        self.assertEqual(self.new_of(second), {})
        self.assertKept(before, keys)

    def test_a_product_at_the_parent_is_the_product_the_round_proposes_at_a_part(self):
        second, before, keys = self.moved_to("zparent", bond=True, other_is_part=False)
        self.assertEqual(self.new_of(second), {})
        self.assertKept(before, keys)

    def test_without_the_bond_the_round_takes_the_product_in_again(self):
        second, _, _ = self.moved_to("zpart", bond=False, other_is_part=True)
        self.assertTrue(second["products"])


class CsafFamily(Family, unittest.TestCase):
    CASE = test_csaf.CsafTest

    def test_a_product_at_a_part_under_another_key_is_found_by_its_page_and_name(self):
        """What a round took in earlier from a page of the fill source counts for every publisher the vendor
        can be, its parent and its parts included."""
        second, before, keys = self.moved_to("zpart", bond=True, other_is_part=True, rename="kept-")
        self.assertEqual(self.new_of(second), {})
        self.assertKept(before, keys)
        found = {i.product for i in second["items"] if i.outcome == "in-tax"}
        self.assertTrue(set(keys) <= found, set(keys) - found)


class LvfsFamily(Family, unittest.TestCase):
    CASE = test_lvfs.LvfsTest


class WingetFamily(Family, unittest.TestCase):
    CASE = test_winget.WingetTest
    NEWS = ("products", "publishers")
    EXTENDS = True


class EndOfLifeFamily(Family, unittest.TestCase):
    CASE = test_endoflife.EndOfLifeTest


class EvFamily(Family, unittest.TestCase):
    CASE = test_ev.EvTest


# --------------------------------------------------------------------------- a second source of a product

class SecondSourceTest(Data):
    """A product can carry a second source next to the first; both are equal, and one alone stays valid."""

    def test_a_product_with_only_the_source_of_the_fill_source_is_valid(self):
        self.assertEqual(self.errors(), [])

    def test_the_schema_has_an_optional_second_source(self):
        schema = json.loads((REPO / "schema/product.schema.json").read_text(encoding="utf-8"))
        self.assertIn("second_source", schema["properties"])
        self.assertNotIn("second_source", schema["required"])

    def test_a_product_with_two_sources_is_valid(self):
        self.write("products/acme/box.yaml", PRODUCT + "second_source: https://www.acme.example/products/box\n")
        self.assertEqual(self.errors(), [])

    def test_the_lint_judges_the_second_source_as_the_first(self):
        for url, line in (("http://www.acme.example/box", 8), ("https://localhost/box", 8),
                          ("https://10.1.2.3/box", 8), ("https://www.acme-shop.example/box/", 8)):
            with self.subTest(url=url):
                self.write("products/acme/box.yaml", PRODUCT + f"second_source: {url}\n")
                found = self.errors()
                self.assertEqual([(f.line, f.rule) for f in found], [(line, "TE1")], found)
        self.write("products/acme/box.yaml", PRODUCT.replace("https://www.acme-shop.example/box\n", "https://10.1.2.3/box\n")
                   + "second_source: https://www.acme.example/products/box\n")
        self.assertEqual([(f.line, f.rule) for f in self.errors()], [(5, "TE1")])


class SourceKeptTest(unittest.TestCase):
    """When a source of the publisher comes in the normal way, the source of the fill source stays."""

    OLD = yaml.safe_load(PRODUCT)

    def test_a_change_that_adds_a_second_source_and_keeps_the_source_passes(self):
        new = {**self.OLD, "second_source": "https://www.acme.example/products/box"}
        self.assertEqual(guard.source_kept(self.OLD, new), "")

    def test_a_change_that_puts_the_found_source_in_the_place_of_the_other_fails(self):
        for new in ({**self.OLD, "source": "https://www.acme.example/products/box",
                     "second_source": self.OLD["source"]},
                    {**self.OLD, "source": "https://www.acme.example/products/box",
                     "second_source": "https://www.acme.example/support/box"}):
            with self.subTest(new=new):
                self.assertIn("the source that stands stays", guard.source_kept(self.OLD, new))

    def test_a_change_without_a_new_second_source_is_left_to_the_other_rules(self):
        self.assertEqual(guard.source_kept(self.OLD, {**self.OLD, "source": "https://www.acme-shop.example/b"}), "")
        self.assertEqual(guard.source_kept({"key": "acme"}, {"key": "acme", "second_source": "https://x.example/"}), "")

    def test_the_referee_rejects_the_replacement_before_anything_is_read(self):
        import referee
        old = {"products/acme/box.yaml": PRODUCT}
        kept = PRODUCT + "second_source: https://www.acme.example/products/box\n"
        swapped = kept.replace("source: https://www.acme-shop.example/box\n", "source: https://www.acme.example/b\n", 1)
        self.assertEqual(referee.sources_kept(old, {"products/acme/box.yaml": kept}), [])
        found = referee.sources_kept(old, {"products/acme/box.yaml": swapped})
        self.assertEqual([(f.file, f.rule) for f in found], [("products/acme/box.yaml", "TV5")])

    def test_staging_a_change_rejects_the_replacement_and_holds_the_addition_for_nothing(self):
        import referee
        data = Data("setUp")
        data.setUp()
        self.addCleanup(data.doCleanups)
        stager = referee.Stager(data.root)
        rel = "products/acme/box.yaml"
        kept = PRODUCT + "second_source: https://www.acme.example/products/box\n"
        swapped = kept.replace("source: https://www.acme-shop.example/box\n", "source: https://www.acme.example/b\n", 1)
        st = stager.stage_files({rel: kept})
        self.assertEqual([f for f in st.findings if f.level == "error"], [])
        self.assertNotIn("TV5", st.held)
        st = stager.stage_files({rel: swapped})
        self.assertIn("the source that stands stays",
                      " ".join(f.message for f in st.findings if f.rule == "TV5" and f.level == "error"))

    def test_the_referee_reads_the_second_source_of_a_product(self):
        import referee
        kept = PRODUCT + "second_source: https://www.acme.example/products/box\n"
        staged = referee.Staged(files={"products/acme/box.yaml": kept}, findings=[], lint_ok=True, lint_seen="pass",
                                existing="")
        self.assertIn("https://www.acme.example/products/box", referee.case_urls(staged))


if __name__ == "__main__":
    unittest.main()
