"""The second CVE round: tools/importer.py cna, the records of vendor CNAs chosen on the CNA list."""

import csv
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tests"))
import importer  # noqa: E402
from test_census import dataset, write  # noqa: E402

QUIET = lambda *a: None  # noqa: E731


def cve(n, cna, product, vendor, published="2025-03-01", refs=(), state="PUBLISHED"):
    cid = f"CVE-2025-{n:04d}"
    return {"cveMetadata": {"cveId": cid, "assignerShortName": cna, "state": state,
                            "datePublished": published + "T00:00:00"},
            "containers": {"cna": {"affected": [{"vendor": vendor, "product": product}],
                                   "references": [{"url": u} for u in refs]}}}


def cna(short, org, types, domain=""):
    return {"shortName": short, "organizationName": org, "CNA": {"type": types},
            "securityAdvisories": {"advisories": [{"url": f"https://{domain}/psirt"}] if domain else []},
            "contact": []}


CNAS = [
    cna("acme", "Acme Widgets Inc.", ["Vendor"], "security.acme.example"),
    cna("bigco", "Big Co", ["Vendor"]),
    cna("midco", "Mid Co", ["Vendor"]),
    cna("mixedco", "Mixed Co", ["Vendor", "Open Source"]),
    cna("strangers", "Strangers", ["Vendor", "Hosting Provider"]),
    cna("finder", "Finder", ["Researcher"]),
]


class CnaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        dataset(self.tmp)
        write(self.tmp, "publishers/mixedco.yaml", "key: mixedco\nname: Mixed Co\nsource: https://mixed.example/\naliases: []\n")
        (self.tmp / "cnas.json").write_text(json.dumps(CNAS))
        records = [
            cve(1, "acme", "Rocket", "Acme"),                                    # TAX has it
            cve(2, "acme", "Launcher", "Acme", refs=["https://acme.example/launcher", "https://other.example/x"]),
            cve(3, "acme", "Router 2.1.4", "Acme"),                              # a version
            cve(4, "acme", "n/a", "Acme"),
            cve(5, "acme", "Old", "Acme", published="2020-01-01"),               # before the three years
            cve(6, "acme", "Gone", "Acme", state="REJECTED"),
            cve(7, "mixedco", "Thing", "Mixed Co"),                              # its own product
            cve(8, "mixedco", "Library", "Someone Else"),                        # a mixed CNA writes about others
            cve(9, "strangers", "Thing", "Strangers"),                           # mixed, and TAX does not know it
            cve(10, "finder", "Other", "Someone"),                               # not a vendor CNA
        ]
        n = 20
        for name in ("B1", "B2", "B3", "B4", "B5"):                                    # the largest list
            records.append(cve(n, "bigco", name, "Big Co"))
            n += 1
        for name, times in (("M1", 3), ("M2", 1), ("M3", 1), ("M4", 1)):                    # a medium list
            for _ in range(times):
                records.append(cve(n, "midco", name, "Mid Co"))
                n += 1
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w") as z:
            for r in records:
                z.writestr(f"cves/2025/0xxx/{r['cveMetadata']['cveId']}.json", json.dumps(r))
        with zipfile.ZipFile(self.tmp / "dump.zip", "w") as z:   # the release: a zip in a zip
            z.writestr("cves.zip", inner.getvalue())

    def run_cna(self):
        out = self.tmp / "out"
        args = type("A", (), {"dump": self.tmp / "dump.zip", "cnas": self.tmp / "cnas.json", "day": "2026-12-04",
                              "years": 3, "out": out})
        with mock.patch.multiple(importer, SMALL=3, LARGEST=1):
            return importer.run_cna(args, self.tmp, log=QUIET), out

    def test_groups_and_outcomes(self):
        got, out = self.run_cna()
        by = {c["cna"]: c for c in got["data"]["cnas"]}
        self.assertNotIn("finder", by)
        self.assertEqual({c: by[c]["group"] for c in by},
                         {"acme": "small", "bigco": "large", "midco": "medium", "mixedco": "mixed",
                          "strangers": "mixed-unknown"})
        acme = {n["name"]: n["outcome"] for n in by["acme"]["names"]}
        self.assertEqual(acme, {"Rocket": "in-tax", "Launcher": "ask", "Router 2.1.4": "version"})
        self.assertEqual(by["acme"]["na"], 1)
        self.assertEqual({n["outcome"] for n in by["bigco"]["names"]}, {"below-floor"})
        self.assertEqual({n["name"]: n["outcome"] for n in by["midco"]["names"]},
                         {"M1": "ask", "M2": "below-floor", "M3": "below-floor", "M4": "below-floor"})
        self.assertEqual([n["name"] for n in by["mixedco"]["names"]], ["Thing"])
        self.assertEqual(by["mixedco"]["others"], 1)
        self.assertEqual(by["strangers"]["names"][0]["outcome"], "mixed-unknown")

    def test_references_only_on_the_domain_of_the_cna(self):
        got, _ = self.run_cna()
        acme = next(c for c in got["data"]["cnas"] if c["cna"] == "acme")
        launcher = next(n for n in acme["names"] if n["name"] == "Launcher")
        self.assertEqual(launcher["refs"], ["https://acme.example/launcher"])

    def test_a_csv_per_group_for_the_find_round(self):
        got, out = self.run_cna()
        self.assertEqual(got["written"], {"small": 1, "medium": 1, "large": 0, "mixed": 1})
        rows = importer.read_found([out / "small.csv"])
        self.assertEqual([(r.vendor, r.listed, r.publisher, r.source) for r in rows], [("Acme", "Launcher", "", "")])
        with (out / "mixed.csv").open(encoding="utf-8") as f:
            self.assertEqual(list(csv.reader(f, delimiter=";"))[1][:2], ["Mixed Co", "Thing"])
        self.assertIn("| small | 1 | 1 | 1 | 1 |", (out / "report.md").read_text())

    def test_the_command_line(self):
        args = importer.parser().parse_args(["cna", "--dump", "d.zip", "--cnas", "c.json", "--day", "2026-12-04",
                                             "--out", "o"])
        self.assertEqual((args.command, args.years), ("cna", 3))


if __name__ == "__main__":
    unittest.main()
