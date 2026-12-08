"""Which products a reader reads next to a Homebrew product: tools/homebrew_pairs.py, on made-up
products and on the known pairs of tests/fixtures/homebrew-known-pairs.json, without network."""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import homebrew_pairs as hp  # noqa: E402

KNOWN = REPO / "tests/fixtures/homebrew-known-pairs.json"


def product(key, name, publisher_name="", **extra):
    return {"key": key, "publisher": key.split("/")[0], "name": name, "kind": "software",
            "publisher_name": publisher_name or key.split("/")[0], **extra}


def cask(token, *artifacts):
    return {"token": token, "name": [token], "artifacts": list(artifacts)}


class Forms(unittest.TestCase):
    def test_an_app_is_its_file_name(self):
        self.assertIn("fork", hp.install_forms(cask("fork", {"app": ["Fork.app"]})))

    def test_a_package_loses_its_version_and_machine(self):
        self.assertIn("r", hp.install_forms(cask("r-app", {"pkg": ["R-4.6.2-arm64.pkg"]})))

    def test_a_package_id_loses_its_domain_and_numbers(self):
        self.assertIn("temurinjdk", hp.bundle_forms("net.temurin.27.jdk"))
        self.assertIn("logos", hp.bundle_forms("com.logos.Logos"))

    def test_the_package_in_an_installer_counts(self):
        c = cask("boinc", {"installer": [{"manual": "boinc_8.2/BOINC Installer.app/Contents/Resources/BOINC.pkg"}]})
        self.assertIn("boinc", hp.install_forms(c))

    def test_the_package_part_of_a_winget_id(self):
        self.assertEqual(hp.winget_forms("Fork.Fork"), {"fork"})
        self.assertIn("temurinjdk", hp.winget_forms("EclipseAdoptium.Temurin.27.JDK"))

    def test_a_name_without_common_words(self):
        self.assertIn("grammarly", hp.name_forms("Grammarly Desktop", "superhuman/grammarly-desktop", "Superhuman"))


class Candidates(unittest.TestCase):
    def setUp(self):
        self.casks = {"memory": cask("memory", {"app": ["Memory.app"]}),
                      "kitty": cask("kitty", {"app": ["Kitty.app"]})}
        self.field = hp.Field([
            product("timelyapp/memory", "Memory", "Timely", identifiers=[{"winget": "Timely.Memory"}]),
            product("acme/kitty-terminal", "Kitty Terminal", "Acme"),
            product("acme/other", "Other", "Acme"),
            product("timely/memory-tracker-by-timely", "Memory Tracker by Timely", "Timely",
                    identifiers=[{"homebrew": "memory"}]),
        ], self.casks)

    def test_what_the_cask_installs_finds_a_product_whose_name_does_not_overlap(self):
        p = product("timely/memory-tracker-by-timely", "Memory Tracker by Timely", "Timely",
                    identifiers=[{"homebrew": "memory"}])
        self.assertIn("timelyapp/memory", self.field.candidates(p, self.casks))
        self.assertNotIn("timelyapp/memory", self.field.candidates(p, self.casks, ("publisher", "name")))

    def test_the_party_in_a_bundle_id_finds_the_publisher_of_a_winget_id(self):
        casks = {"duet": {"token": "duet", "homepage": "https://www.duetdisplay.com/",
                          "artifacts": [{"app": ["duet.app"]}, {"uninstall": [{"quit": "com.kairos.duetMac"}]}]}}
        field = hp.Field([product("kairos/duet-display", "Duet Display", "Kairos",
                                  identifiers=[{"winget": "Kairos.DuetDisplay"}])], casks)
        p = product("duet/duet", "Duet", "Duet", identifiers=[{"homebrew": "duet"}])
        self.assertIn("kairos/duet-display", field.candidates(p, casks))
        self.assertNotIn("kairos/duet-display", field.candidates(p, casks, ("publisher", "name", "installs")))

    def test_a_company_word_falls_from_the_party(self):
        self.assertIn("nice", hp.party_forms("nice-software", "NICE Software"))

    def test_every_product_of_the_publisher_is_a_candidate(self):
        p = product("acme/kitty", "Kitty", "Acme", identifiers=[{"homebrew": "kitty"}])
        found = self.field.candidates(p, self.casks)
        self.assertIn("acme/other", found)
        self.assertIn("acme/kitty-terminal", found)

    def test_a_product_is_no_candidate_of_itself_or_of_a_product_with_its_token(self):
        p = product("timely/memory", "Memory", "Timely", identifiers=[{"homebrew": "memory"}])
        self.assertNotIn("timely/memory-tracker-by-timely", self.field.candidates(p, self.casks))


class KnownPairs(unittest.TestCase):
    """The measure: every pair this round found to be one product twice must be offered. Turning
    off the comparison of the publisher, of what the cask installs or of the party loses pairs."""

    @classmethod
    def setUpClass(cls):
        cls.known = json.loads(KNOWN.read_text(encoding="utf-8"))
        existing = {k["existing"]["key"]: k["existing"] for k in cls.known}
        cls.counts = hp.measure(cls.known, list(existing.values()), {})

    def test_all_known_pairs_are_offered(self):
        self.assertEqual(len(self.known), 89)
        self.assertEqual(self.counts["+".join(hp.COMPARISONS)], len(self.known))

    def test_each_comparison_finds_pairs(self):
        self.assertLess(self.counts["without publisher"], len(self.known))
        self.assertLess(self.counts["without installs"], len(self.known))
        self.assertLess(self.counts["without party"], len(self.known))
        self.assertGreater(self.counts["only name"], 0)


if __name__ == "__main__":
    unittest.main()
