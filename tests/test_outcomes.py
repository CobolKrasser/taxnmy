"""The names with an outcome in referee/import/ (TAX-97): tools/outcomes.py on made-up outcome files."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import outcomes  # noqa: E402


class OutcomesTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        d = self.root / "referee/import"
        d.mkdir(parents=True)
        (d / "a.csv").write_text("address,vendor,name,outcome,reason,product\nx,Acme,Router  9,apart,r,acme/r\n"
                                 "x,Acme,Empty,,,\n")
        (d / "b.csv").write_text("group,id,verdict,outcome\nD,Zeta | Camera Z,new,in-tax\nB,token,new,taken-in\n")
        (d / "c.csv").write_text("page;developer;name;outcome\np;Beta;Fw;apart\n")
        (d / "d.csv").write_text("brand,model,outcome\nEvco,Model 3,apart\n")
        (d / "e.csv").write_text("key;outcome\nacme/thing;removed\n")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_a_name_with_an_outcome_is_found_with_its_file(self):
        o = outcomes.Outcomes(self.root)
        self.assertEqual(o.of("acme", "router 9"), "a.csv", "case and white space are folded")
        self.assertEqual(o.of("Zeta", "Camera Z"), "b.csv")
        self.assertEqual(o.of("Beta", "Fw"), "c.csv")
        self.assertEqual(o.of("Evco", "Model 3"), "d.csv")

    def test_no_outcome_no_name_or_another_name_holds_nothing(self):
        o = outcomes.Outcomes(self.root)
        self.assertEqual(o.of("Acme", "Empty"), "")
        self.assertEqual(o.of("Acme", "Router 9 < 2.0"), "", "another version bound is another name")
        self.assertEqual(o.of("Acme", "Router"), "")
        self.assertEqual(len(o), 4)


if __name__ == "__main__":
    unittest.main()
