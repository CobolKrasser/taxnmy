"""A round run again gives no duplicate products (TAX-64): every round over a fill source, run twice in a row on
the same input, brings the second time no new product, no new publisher and no change. Also when publishers
were added to TAX between the two runs.

Each round runs on the made-up input and dataset of its own tests (TAX-56: no test reads products/ or
publishers/ of the repository). The first run writes into the dataset; between the runs a publisher comes in
whose name a vendor of the first run also gives, so that the vendor now finds that publisher; the second run
must then find what the first run took in."""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import test_csaf  # noqa: E402
import test_endoflife  # noqa: E402
import test_ev  # noqa: E402
import test_lvfs  # noqa: E402
import test_winget  # noqa: E402


def snapshot(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): p.read_text(encoding="utf-8")
            for d in ("products", "publishers") for p in sorted((root / d).rglob("*.yaml"))}


def add_publisher(root: Path, key: str, name: str) -> None:
    (root / "publishers" / f"{key}.yaml").write_text(
        f"key: {key}\nname: {name}\nsource: https://{key}.example/\naliases: []\n", encoding="utf-8")


class Rerun:
    """A round run twice. A subclass names `CASE`, the test class of the round whose input and dataset it uses
    (only its setUp and run_round), `PRESENT`, a publisher in TAX before the first run, and `ADDED`, the
    publisher that comes in between the runs. `NEWS` are the parts of a result that hold what a run brings in."""

    CASE: type = None
    PRESENT: tuple[str, str] | None = None
    ADDED: tuple[str, str] = ("", "")
    NEWS = ("products", "publishers")

    def setUp(self):
        self.case = self.CASE("run_round")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.root = self.case.root
        if self.PRESENT:
            add_publisher(self.root, *self.PRESENT)

    def run_round(self, **kw):
        got, _ = self.case.run_round(**kw)
        return got

    def new_of(self, got: dict) -> dict:
        return {k: got[k] for k in self.NEWS if got.get(k)}

    def twice(self, between=None) -> tuple[dict, dict, dict]:
        first = self.run_round(write=True)
        self.assertTrue(first["products"], "the first run must take something in, or the test proves nothing")
        if between:
            between()
        before = snapshot(self.root)
        second = self.run_round(write=True)
        return first, second, before

    def test_a_second_run_brings_nothing(self):
        _, second, before = self.twice()
        self.assertEqual(self.new_of(second), {})
        self.assertEqual(snapshot(self.root), before)

    def test_a_second_run_after_a_new_publisher_brings_nothing(self):
        _, second, before = self.twice(lambda: add_publisher(self.root, *self.ADDED))
        self.assertEqual(self.new_of(second), {})
        self.assertEqual(snapshot(self.root), before)


# The vendor "Zeta Systems GmbH" first finds the publisher Zeta by its folded name, without "Systems" and the
# legal form. Once Zeta Systems is in TAX, its key comes first (TAX-72): the key of the same product changes.

class CsafRerun(Rerun, unittest.TestCase):
    CASE = test_csaf.CsafTest
    PRESENT = ("zeta", "Zeta")
    ADDED = ("zeta-systems", "Zeta Systems")

    def test_the_new_publisher_takes_the_vendor(self):
        """The case the test is about: without a guard the second run would make Camera Z anew."""
        first, second, _ = self.twice(lambda: add_publisher(self.root, *self.ADDED))
        self.assertIn("zeta/camera-z", first["products"])
        import csaf
        self.assertEqual(csaf.Tax(self.root).publisher("Zeta Systems GmbH"), "zeta-systems")
        found = [i for i in second["items"] if i.name == "Camera Z"]
        self.assertEqual([(i.outcome, i.product) for i in found], [("in-tax", "zeta/camera-z")])

    def test_another_vendor_with_the_same_name_on_the_same_page_is_new(self):
        """What a round took in earlier counts only for a vendor that can be its publisher: a coordinator names
        the products of many vendors on one page."""
        import csaf
        self.run_round(write=True)
        other = (test_csaf.COORD, test_csaf.advisory("Cert", "coordinator", [
            ("Quill Instruments", [test_csaf.product("Camera Z", "q1", {"skus": ["Q-1"]})])]))
        got = csaf.run(iter([*test_csaf.DOCS, other]), self.case.tmp / "out2", self.root, data=test_csaf.LIST,
                       dictionary=test_csaf.DICTIONARY)
        self.assertEqual(sorted(got["products"]), ["quill-instruments/camera-z"])


    def test_a_publisher_without_a_product_is_no_new_publisher(self):
        """A publisher whose products the lint set apart gets no file; the report does not count it."""
        import csaf
        publishers = {"kept": {"name": "Kept"}, "lone": {"name": "Lone"}}
        csaf.only_used(publishers, {"kept/a": csaf.Product("kept/a", "kept", "A")})
        self.assertEqual(sorted(publishers), ["kept"])


class LvfsRerun(Rerun, unittest.TestCase):
    CASE = test_lvfs.LvfsTest
    PRESENT = ("zed", "Zed")
    ADDED = ("zed-labs", "Zed Labs")


class WingetRerun(Rerun, unittest.TestCase):
    CASE = test_winget.WingetTest
    PRESENT = ("zed", "Zed")
    ADDED = ("zed-labs", "Zed Labs")
    NEWS = ("products", "publishers", "extend")


class EndOfLifeRerun(Rerun, unittest.TestCase):
    CASE = test_endoflife.EndOfLifeTest
    ADDED = ("zed-software", "Zed Software")


class EvRerun(Rerun, unittest.TestCase):
    CASE = test_ev.EvTest
    ADDED = ("zed-motors", "Zed Motors")
