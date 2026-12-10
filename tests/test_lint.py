import contextlib
import io
import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import keyrule  # noqa: E402
import lint  # noqa: E402

PUBLISHER = """\
key: synology
name: Synology
source: https://www.synology.com/en-global/company
aliases: []
"""

PRODUCT = """\
key: synology/ds224-plus
publisher: synology
name: DS224+
kind: device
source: https://www.synology.com/en-global/products/DS224+
versions:
  source: https://www.synology.com/en-global/releaseNote/DSM
identifiers: []
aliases: []
"""


class LintTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.write("publishers/synology.yaml", PUBLISHER)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")

    def run_lint(self):
        return lint.lint(self.root, REPO / "schema")

    def errors(self):
        return [f for f in self.run_lint() if f.level == "error"]

    def assertOnly(self, rule, line, file="products/synology/ds224-plus.yaml", contains=""):
        found = self.errors()
        self.assertEqual(len(found), 1, found)
        self.assertEqual((found[0].file, found[0].line, found[0].rule), (file, line, rule), found)
        self.assertIn(contains, found[0].message)

    def test_a_key_that_starts_with_its_publisher(self):
        """TAX-54: the lint rejects the long form; the short form passes, with the long one as alias."""
        long = PRODUCT.replace("ds224-plus", "synology-ds224-plus").replace("name: DS224+", "name: Synology DS224+")
        self.write("products/synology/synology-ds224-plus.yaml", long)
        self.assertOnly("TK2", 1, "products/synology/synology-ds224-plus.yaml", "starts with its publisher")
        (self.root / "products/synology/synology-ds224-plus.yaml").unlink()
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("name: DS224+", "name: Synology DS224+")
                   .replace("aliases: []", "aliases:\n- synology/synology-ds224-plus"))
        self.assertEqual(self.errors(), [])

    def test_a_trademark_sign_in_a_name_fails(self):
        """TAX-86, criterion 3: a name with ™, ® or "(TM)" fails on TK2, also when the key follows the rule."""
        for name in ("DS224+™", "DS224+®", "DS224+ (TM)", "DS224+(R)"):
            with self.subTest(name=name):
                self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("name: DS224+", f"name: {name}"))
                self.assertOnly("TK2", 3, contains="trademark sign")
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        self.write("publishers/synology.yaml", PUBLISHER.replace("name: Synology", "name: Synology®"))
        self.assertOnly("TK2", 2, "publishers/synology.yaml", "trademark sign")

    def test_tp5_a_sentence_of_law_in_a_publisher_name_is_a_signal(self):
        """TAX-72, criterion 8: a new publisher whose name is a copyright line or a legal relation gets a
        signal on its name; a signal asks for a judgement and does not fail."""
        for name, key, words in (("Garmin Ltd or its subsidiaries", "garmin-ltd-or-its-subsidiaries", "or its subsidiaries"),
                                 ("Copyright (c) 2024 Kirill Zhukov", "copyright-c-2024-kirill-zhukov", "Copyright"),
                                 ("2021 Chris Dziemborowicz, 2024-2025 Ivan Ivon", "2021-chris-dziemborowicz-2024-2025-ivan-ivon", "2021"),
                                 ("Axosoft, LLC DBA GitKraken", "axosoft-llc-dba-gitkraken", "DBA")):
            rel = f"publishers/{key}.yaml"
            self.write(rel, f"key: {key}\nname: {name}\nsource: https://example.com/\naliases: []\n")
            found = [f for f in lint.lint(self.root, REPO / "schema", {rel}) if f.rule == "TP5"]
            self.assertEqual([(f.level, f.line) for f in found], [("signal", 2)], name)
            self.assertIn(words, found[0].message)
            self.assertEqual([f for f in lint.lint(self.root, REPO / "schema") if f.rule == "TP5"], [],
                             "the whole dataset has been judged: no signal")
            (self.root / rel).unlink()
        for name in ("Synology Inc.", "Copyleft Labs", "DBAtools", "Formal Systems", "Studio 2024"):  # no sentence of law
            self.assertIsNone(lint.LEGAL_SENTENCE.search(name), name)

    def test_tp5_a_legal_form_at_the_end_of_a_publisher_name_is_a_signal(self):
        """TAX-85, criterion 3: a new publisher "Example Inc." gets a signal on its name, with the name without
        its legal form; "Example" gets none, and neither does the whole dataset."""
        rel = "publishers/example.yaml"
        for name, signals in (("Example Inc.", 1), ("Example GmbH & Co. KG", 1), ("Example", 0), ("Example Company Store", 0)):
            self.write(rel, f"key: {keyrule.publisher_part(name)}\nname: {name}\nsource: https://example.com/\naliases: []\n")
            if signals:
                self.assertEqual(keyrule.publisher_part(name), "example")
            found = [f for f in lint.lint(self.root, REPO / "schema", {rel}) if f.rule == "TP5"]
            self.assertEqual([(f.level, f.line) for f in found], [("signal", 2)] * signals, (name, found))
            if signals:
                self.assertIn("'Example'", found[0].message)
            (self.root / rel).unlink()

    def test_tp5_an_alias_of_a_publisher_that_is_a_common_word_is_a_signal(self):
        """TAX-96, criterion 5: a publisher alias that is one common word and no word of the name is a signal on
        that alias; a word of the name, a key of more words and a word not in the list are not."""
        rel = "publishers/kairos.yaml"
        for aliases, hits in ((["duet"], ["duet"]), (["kairos"], []), (["duet-display"], []), (["kairosoft"], []),
                              (["kairos-inc", "signal"], ["signal"])):
            self.write(rel, "key: kairos\nname: Kairos\nsource: https://example.com/\naliases:\n" +
                       "".join(f"- {a}\n" for a in aliases))
            found = [f for f in self.run_lint() if f.rule == "TP5" and f.file == rel]
            self.assertEqual([(f.level, f.message.split("'")[1]) for f in found], [("signal", a) for a in hits], aliases)
            self.assertEqual([f.line for f in found], [5 + aliases.index(a) for a in hits], aliases)
        (self.root / rel).unlink()

    def test_tp3_a_region_in_a_product_name_is_a_signal(self):
        """TAX-98, criterion 5: a changed product whose name carries a region gets one signal on its name; the
        whole dataset has been judged and gets none."""
        rel = "products/synology/ds224-plus.yaml"
        for name, signals in (("DS224+ (EU)", 1), ("DS224+ Japan", 1), ("DS224+ (en-US)", 1), ("DS224+-China HDD", 1),
                              ("DS224+ (RoW)", 1), ("DS224+", 0), ("DS224+ EU", 0), ("Global VPN Client", 0),
                              ("DS224+ (MEU)", 0)):
            key = "synology/" + keyrule.product_part(name, "synology")
            rel = f"products/{key}.yaml"
            self.write(rel, PRODUCT.replace("synology/ds224-plus", key).replace("name: DS224+", f"name: {name}"))
            found = [f for f in lint.lint(self.root, REPO / "schema", {rel}) if f.rule == "TP3"]
            self.assertEqual([(f.level, f.line) for f in found], [("signal", 3)] * signals, (name, found))
            self.assertEqual([f for f in self.run_lint() if f.rule == "TP3"], [], "the whole dataset has been judged")
            (self.root / rel).unlink()
        # A region word that is the name of the publisher or the brand is no region.
        self.assertEqual(lint.regions_in_name("China Mobile Router", ("china-mobile",)), [])
        self.assertEqual(lint.regions_in_name("Moto X Pro (China)", ("motorola",)), ["China"])

    def test_rule_8_a_new_name_with_the_brand_is_an_error(self):
        """TAX-101, criterion 5: a new or changed product whose name starts with the brand of its publisher, while
        something is left without it, is an error on its name; a name that is only the brand is a signal (a reader
        judges at the fill whether it is a product). The whole dataset gets none."""
        self.write("publishers/lumo.yaml", "key: lumo\nname: Lumo GmbH\nsource: https://www.lumo.example/\naliases: []\n")
        for name, brand, level in (("Synology DS224+", None, "error"), ("SYNOLOGY DS224+", None, "error"),
                                   ("Synology® DS224+", None, "error"), ("Synology-DS224+", None, "error"),
                                   ("DS224+", None, None), ("Synologyx DS224+", None, None), ("Synology", None, "signal"),
                                   ("Lumo DS224+", "lumo", "error"), ("Synology DS224+", "lumo", "error")):
            owner = brand or "synology"
            key = f"{owner}/" + keyrule.product_part(name, owner)
            rel = f"products/{key}.yaml"
            text = PRODUCT.replace("synology/ds224-plus", key).replace("name: DS224+", f"name: {name}")
            if brand:
                text = text.replace("publisher: synology\n", f"publisher: synology\nbrand: {brand}\n")
            self.write(rel, text)
            found = [f for f in lint.lint(self.root, REPO / "schema", {rel}) if f.rule == "TK2" and "rule 8" in f.message]
            self.assertEqual([f.level for f in found], [level] if level else [], (name, found))
            if level == "error":
                self.assertIn("'DS224+'", found[0].message)
                self.assertEqual(found[0].line, 4 if brand else 3)
            self.assertEqual([f for f in self.run_lint() if "rule 8" in f.message], [], "the whole dataset has been judged")
            unchanged = lint.lint(self.root, REPO / "schema", {rel}, {rel: name})
            self.assertEqual([f for f in unchanged if "rule 8" in f.message], [], "a name that did not change")
            (self.root / rel).unlink()

    def test_rule_8_a_name_that_a_round_does_not_change(self):
        """TAX-101: a round that adds an alias to a product in TAX does not make its name new."""
        rel = "products/synology/ds224-plus.yaml"
        self.write(rel, PRODUCT.replace("name: DS224+", "name: Synology DS224+"))
        dataset = lint.Dataset(self.root, REPO / "schema")
        text = (self.root / rel).read_text().replace("aliases: []", "aliases:\n- synology/ds-224-plus")
        self.assertEqual([f for f in dataset.check({rel}, {rel: text}) if "rule 8" in f.message], [])
        renamed = text.replace("name: Synology DS224+", "name: Synology DS 224+")
        self.assertEqual([f.level for f in dataset.check({rel}, {rel: renamed}) if "rule 8" in f.message], ["error"])

    def test_rule_8_the_name_without_the_brand(self):
        """TAX-101: the brand of the key at the start goes, as step 6 of the writing rule finds it, with a trademark
        sign after it; a name that is only the brand stays (a reader judges it)."""
        for name, brand, want in (("Apple iPad", "apple", "iPad"), ("Intel® oneAPI Toolkit", "intel", "oneAPI Toolkit"),
                                  ("Intel(R) Graphics", "intel", "Graphics"),
                                  ("Mitsubishi Electric MELSEC iQ-R", "mitsubishi-electric", "MELSEC iQ-R"),
                                  ("Microsoft .NET Runtime", "microsoft", ".NET Runtime"), ("balena-cli", "balena", "cli"),
                                  ("Cisco - IOS XE", "cisco", "IOS XE"), ("Applewin", "apple", "Applewin"),
                                  ("GitHub.com", "github", "GitHub.com"), ("iPad", "apple", "iPad"), ("Intel", "intel", "Intel")):
            with self.subTest(name=name):
                self.assertEqual(keyrule.without_brand(name, [brand]), want)
        self.assertTrue(keyrule.only_brand("Google", ["google"]))
        self.assertFalse(keyrule.only_brand("Google Chrome", ["google"]))
        self.assertEqual(keyrule.name_without_brand("hmd/g42", "Nokia G42", "nokia"), "G42", "the publisher too")

    def test_tp3_a_star_in_a_product_name_is_a_signal(self):
        """TAX-100, criterion 5: a product whose name holds a star (a pattern of models) gets one signal on its
        name, in the whole dataset as well; it does not fail."""
        for name, signals in (("FX5UJ-**M*/**", 1), ("4T-C**GL1", 1), ("DS224+", 0), ("DS224+ Series", 0)):
            key = "synology/" + keyrule.product_part(name, "synology")
            rel = f"products/{key}.yaml"
            self.write(rel, PRODUCT.replace("synology/ds224-plus", key).replace("name: DS224+", f"name: '{name}'"))
            found = [f for f in self.run_lint() if f.rule == "TP3"]
            self.assertEqual([(f.level, f.file, f.line) for f in found], [("signal", rel, 3)] * signals, (name, found))
            for f in found:
                self.assertIn("holds a star", f.message)
            self.assertEqual(self.errors(), [])
            (self.root / rel).unlink()

    def test_tp3_an_alias_that_is_a_version_is_a_signal(self):
        """TAX-98, criterion 5: an alias that is the key, or another alias, with a version after it is a signal on
        a changed product; an edition, a model number on a device or a year is none."""
        for kind, alias, version in (("software", "synology/ds224-plus-sp1", "sp1"),
                                     ("software", "synology/synology-ds224-plus-8u312", "8u312"),
                                     ("software", "synology/ds224-plus-3-27-1-sp1", "3-27-1-sp1"),
                                     ("software", "synology/ds224-plus-version-22h2", "version-22h2"),
                                     ("software", "synology/ds224-plus-7", "7"),
                                     ("software", "other/ds224-plus-update-3", "update-3"),
                                     ("device", "synology/ds224-plus-v4-0", "v4-0"),
                                     ("device", "synology/ds224-plus-1-20b03", "1-20b03"),
                                     ("device", "synology/ds224-plus-7", ""),
                                     ("device", "synology/ds224-plus-83330-500", ""),
                                     ("software", "synology/ds224-plus-2021", ""),
                                     ("software", "synology/ds224-plus-5g", ""),
                                     ("software", "synology/ds224-plus-pro", ""),
                                     ("software", "synology/ds224", "")):
            with self.subTest(alias=alias, kind=kind):
                self.assertEqual(lint.version_in_alias("synology/ds224-plus", alias, kind), version)
        data = {"key": "synology/simatic-pcs-7", "kind": "software", "aliases": ["synology/pcs-7", "synology/pcs-7-sp2"]}
        self.assertEqual(lint.version_alias(data, "synology/pcs-7-sp2"), "sp2", "the version of another alias")
        rel = "products/synology/ds224-plus.yaml"
        self.write(rel, PRODUCT.replace("kind: device", "kind: software")
                   .replace("aliases: []", "aliases:\n- synology/synology-ds224-plus\n- synology/ds224-plus-sp1"))
        found = [f for f in lint.lint(self.root, REPO / "schema", {rel}) if f.rule == "TP3"]
        self.assertEqual([(f.level, f.line) for f in found], [("signal", 11)], found)
        self.assertIn("'sp1'", found[0].message)
        self.assertEqual([f for f in self.run_lint() if f.rule == "TP3"], [], "the whole dataset has been judged")

    def test_tp5_the_forms_the_list_missed_and_company(self):
        """TAX-88, criterion 4: a legal form the list missed (d.o.o., Sp. z o.o., FZCO, UG (haftungsbeschränkt))
        gives the signal of TAX-85; criterion 1: a name on "Company" gives none."""
        rel = "publishers/example.yaml"
        for name, signals in (("Example d.o.o.", 1), ("Example Sp. z o.o.", 1), ("Example - FZCO", 1),
                              ("Example UG (haftungsbeschränkt)", 1), ("Example Company", 0), ("Example Co.", 0)):
            self.write(rel, f"key: example\nname: {name}\nsource: https://example.com/\naliases: []\n")
            self.assertEqual(keyrule.publisher_part(name), "example", name)
            found = [f for f in lint.lint(self.root, REPO / "schema", {rel}) if f.rule == "TP5"]
            self.assertEqual([(f.level, f.line) for f in found], [("signal", 2)] * signals, (name, found))
            if signals:
                self.assertIn("'Example'", found[0].message)
            (self.root / rel).unlink()

    def test_tp5_a_key_longer_than_its_winget_id_is_a_signal(self):
        """TAX-72, criterion 8: a new publisher whose key starts with the first part of the winget id of its
        product and is longer gets a signal; the key of that first part itself does not."""
        winget = "identifiers:\n- winget: Synology.ChatClient\n  source: https://winget.example/\n"
        page = "https://github.com/microsoft/winget-pkgs/tree/master/manifests/s/Synology/ChatClient"
        self.write("publishers/synology-systems.yaml", PUBLISHER.replace("key: synology", "key: synology-systems")
                   .replace("name: Synology\n", "name: Synology Systems\n").replace("https://www.synology.com/en-global/company", page))
        self.write("products/synology-systems/chat-client.yaml",
                   PRODUCT.replace("synology/ds224-plus", "synology-systems/chat-client").replace("publisher: synology", "publisher: synology-systems")
                   .replace("name: DS224+", "name: Chat Client").replace("identifiers: []\n", winget))
        found = [f for f in lint.lint(self.root, REPO / "schema", {"publishers/synology-systems.yaml"}) if f.rule == "TP5"]
        self.assertEqual([(f.level, f.line) for f in found], [("signal", 1)], found)
        self.assertIn("'synology'", found[0].message)
        self.write("publishers/synology-systems.yaml", PUBLISHER.replace("key: synology", "key: synology-systems")
                   .replace("name: Synology\n", "name: Synology Systems\n"))
        self.assertEqual([f for f in lint.lint(self.root, REPO / "schema", {"publishers/synology-systems.yaml"}) if f.rule == "TP5"], [],
                         "a publisher on its own site, not from winget: a name of its own (a subsidiary)")
        self.write("products/synology/chat-client.yaml",
                   PRODUCT.replace("ds224-plus", "chat-client").replace("name: DS224+", "name: Chat Client")
                   .replace("identifiers: []\n", winget.replace("ChatClient", "Chat")))
        self.assertEqual([f for f in lint.lint(self.root, REPO / "schema", {"publishers/synology.yaml"}) if f.rule == "TP5"], [],
                         "the key is the first part of the winget id")

    def test_the_lint_counts_the_lookalike_pairs(self):
        """TAX-56: how many names look alike is a count in the output, each pair once, without a limit."""
        self.write("publishers/synoloqy.yaml", PUBLISHER.replace("synology", "synoloqy").replace("Synology", "Synoloqy"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lint.main(["lint.py", str(self.root)])
        self.assertIn("pairs of names that look alike (TV3): 2, a count without a limit", out.getvalue(), "the name and its domain")
        self.assertEqual(lint.lookalike_pairs(lint.lint(self.root, REPO / "schema")), 2)

    def test_changed_files_only(self):
        """TAX-16: with a list of changed files, findings only on those, compared with all files."""
        cpe = "identifiers:\n- cpe: cpe:2.3:o:synology:diskstation_manager\n  source: https://nvd.example/\n"
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []\n", cpe))
        self.write("products/synology/ds124.yaml", PRODUCT.replace("ds224-plus", "ds124").replace("DS224+", "DS124")
                   .replace("identifiers: []\n", cpe))
        both = self.run_lint()
        self.assertEqual({(f.rule, f.level) for f in both}, {("TK4", "signal")}, both)
        self.assertEqual(sorted(f.file for f in both), ["products/synology/ds124.yaml", "products/synology/ds224-plus.yaml"])
        only = lint.lint(self.root, REPO / "schema", {"products/synology/ds124.yaml"})
        self.assertEqual(only, [f for f in both if f.file == "products/synology/ds124.yaml"])
        self.assertEqual(lint.lint(self.root, REPO / "schema", set()), [])

    def test_dataset_overrides_match_the_files_on_disk(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        data = lint.Dataset(self.root, REPO / "schema", detailed=set())
        wrong = PRODUCT.replace("name: DS224+", "name: DS 224")
        in_memory = data.check(report={"products/synology/ds224-plus.yaml"}, overrides={"products/synology/ds224-plus.yaml": wrong})
        self.write("products/synology/ds224-plus.yaml", wrong)
        self.assertEqual(in_memory, self.run_lint())
        self.assertTrue(in_memory)
        self.assertEqual(data.check(), [], "the dataset itself is unchanged")

    def test_read_changed_keeps_data_files(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        listing = self.root / "changed.txt"
        listing.write_text("README.md\nproducts/synology/ds224-plus.yaml\nproducts/gone/deleted.yaml\n")
        self.assertEqual(lint.read_changed(str(listing), self.root), {"products/synology/ds224-plus.yaml"})

    def test_good_product_passes(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        self.assertEqual(self.run_lint(), [])

    # TE1
    def test_s1_missing_field(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("kind: device\n", ""))
        self.assertOnly("TE1", 1, contains="'kind' is a required property")

    def test_s1_missing_source_of_versions(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("  source: https://www.synology.com/en-global/releaseNote/DSM\n", "  {}\n").replace("versions:\n  {}", "versions: {}"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    # TP1, TAX-67: a product of which the publisher publishes no versions, but says it gets updates
    NO_VERSIONS = "versions:\n  published: false\n  updates: https://www.synology.com/en-global/support/updates\n"
    WITH_VERSIONS = "versions:\n  source: https://www.synology.com/en-global/releaseNote/DSM\n"

    def test_tp1_product_without_published_versions_passes(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.NO_VERSIONS))
        self.assertEqual(self.run_lint(), [])

    def test_tp1_no_versions_needs_the_updates_page(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, "versions:\n  published: false\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_tp1_updates_page_needs_the_mark(self):
        """Without `published: false` a reader cannot see that no versions are published."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, "versions:\n  updates: https://www.synology.com/en-global/support/updates\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_tp1_published_true_is_not_a_form(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, "versions:\n  published: true\n  updates: https://www.synology.com/en-global/support/updates\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_tp1_versions_source_and_mark_together_fail(self):
        """A version source ends the mark: a file does not hold both (TAX-67, point 5)."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  published: false\n  updates: https://www.synology.com/en-global/support/updates\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_tp1_updates_page_is_checked_as_an_address(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, "versions:\n  published: false\n  updates: https://192.168.1.10/updates\n"))
        self.assertOnly("TE1", 8, contains="versions/updates")

    # Rule 6 of the fill, TAX-74: a device of the first fill whose fill source names no versions
    ASSUMED = "versions:\n  assumed: true\n  listed: https://www.example-fill.org/devices/ds224-plus\n"

    def test_fill6_assumed_device_passes(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.ASSUMED))
        self.assertEqual(self.run_lint(), [])

    def test_fill6_neither_source_nor_note_fails(self):
        """Criterion 3: without a source of the versions a product needs the note and its page."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, "versions:\n  assumed: true\n"))
        self.assertOnly("TE1", 6, contains="`assumed: true` with `listed`")

    def test_fill6_listed_needs_the_note(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, "versions:\n  listed: https://www.example-fill.org/devices/ds224-plus\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_fill6_assumed_false_is_not_a_form(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, "versions:\n  assumed: false\n  listed: https://www.example-fill.org/devices/ds224-plus\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_fill6_source_and_note_together_fail(self):
        """Criterion 4: a source of the versions ends the note; a file does not hold both."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  assumed: true\n  listed: https://www.example-fill.org/devices/ds224-plus\n"))
        self.assertOnly("TE1", 6, contains="carries both a source of the versions and the note")

    def test_fill6_note_and_published_false_together_fail(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.NO_VERSIONS + "  assumed: true\n  listed: https://www.example-fill.org/devices/ds224-plus\n"))
        self.assertOnly("TE1", 6, contains="needs `source`")

    def test_fill6_only_a_device(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.ASSUMED).replace("kind: device", "kind: software"))
        self.assertOnly("TP1", 7, contains="only a device")

    def test_fill6_listed_is_checked_as_an_address(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, "versions:\n  assumed: true\n  listed: https://localhost/devices\n"))
        self.assertOnly("TE1", 8, contains="versions/listed")

    # TAX-80: a region with updates of its own, recorded with the product (TP3)
    REGION_PAGE = "https://www.synology.com/en-global/releaseNote/DSM"
    REGIONS = ("  regions:\n  - name: EEA\n    source: " + REGION_PAGE +
               "\n  - name: Global\n    source: " + REGION_PAGE + "\n")

    def test_region_next_to_a_source_of_the_versions_passes(self):
        """Criteria 1 and 2: one page that names two regions is the source of both."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.WITH_VERSIONS + self.REGIONS))
        self.assertEqual(self.run_lint(), [])

    def test_region_next_to_a_page_on_the_updates_passes(self):
        """Criterion 3: a page of the publisher on its updates (TAX-67) also carries a region."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.NO_VERSIONS + self.REGIONS))
        self.assertEqual(self.run_lint(), [])

    def test_region_without_a_source_fails(self):
        """Criterion 5: the guard broken, a region without its source."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions:\n  - name: EEA\n"))
        self.assertOnly("TE1", 6, contains="region 0 has no `source`")

    def test_region_without_a_name_fails(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions:\n  - name: ' '\n    source: " + self.REGION_PAGE + "\n"))
        self.assertOnly("TE1", 6, contains="region 0 has no `name`")

    def test_regions_empty_fails(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions: []\n"))
        self.assertOnly("TE1", 6, contains="not a list with at least one region")

    def test_region_with_another_field_fails(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions:\n  - name: EEA\n    source: " + self.REGION_PAGE
            + "\n    version: 7.2\n"))
        self.assertOnly("TE1", 6, contains="region 0 has `version`")

    def test_region_next_to_updates_assumed_fails(self):
        """Criteria 3 and 5: the guard broken, a region next to "updates assumed" (TAX-74)."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.ASSUMED + self.REGIONS))
        self.assertOnly("TE1", 6, contains="carries `regions` next to the note that its updates are assumed")

    def test_region_next_to_source_and_assumed_names_the_region(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  assumed: true\n  listed: https://www.example-fill.org/x\n" + self.REGIONS))
        self.assertOnly("TE1", 6, contains="carries `regions` next to the note")

    def test_region_source_of_a_third_party_fails(self):
        """Criterion 2: the source of a region is a page of the publisher itself (TE1, TAX-80)."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions:\n  - name: EEA\n    source: https://www.getdroidtips.com/ds224/\n"))
        self.assertOnly("TE1", 10, contains="is not on a domain of the publisher (synology.com)")

    def test_region_source_on_the_domain_of_the_brand_passes(self):
        """TAX-81: a product under a brand of its own; the page of the brand is also the publisher's own word."""
        self.write("publishers/acme.yaml", "key: acme\nname: Acme\nsource: https://www.acme.com/\naliases: []\n")
        self.write("products/acme/ds224-plus.yaml", PRODUCT.replace("key: synology/ds224-plus", "key: acme/ds224-plus")
                   .replace("publisher: synology\n", "publisher: synology\nbrand: acme\n")
                   .replace(self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions:\n  - name: EEA\n    source: https://www.acme.com/eea\n"))
        self.assertEqual(self.errors(), [])

    def test_region_of_a_publisher_without_a_domain_of_its_own_fails(self):
        self.write("publishers/synology.yaml", PUBLISHER.replace(
            "https://www.synology.com/en-global/company", "https://endoflife.date/synology-dsm"))
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(self.WITH_VERSIONS, self.WITH_VERSIONS + self.REGIONS))
        found = self.errors()
        self.assertEqual({(f.rule, f.line) for f in found}, {("TE1", 10), ("TE1", 12)}, found)
        self.assertIn("holds no domain of the publisher", found[0].message)

    def test_region_twice_fails(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + self.REGIONS.replace("Global", "eea")))
        self.assertOnly("TE1", 11, contains="region 'eea' stands twice")

    def test_region_source_is_checked_as_an_address(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            self.WITH_VERSIONS, self.WITH_VERSIONS + "  regions:\n  - name: EEA\n    source: https://localhost/eea\n"))
        found = self.errors()
        self.assertTrue(any("versions/regions/0/source" in f.message for f in found), found)

    def test_s1_identifier_without_source(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []", "identifiers:\n  - gtin: \"4711174724857\""))
        self.assertOnly("TE1", 9, contains="identifiers/0")

    def test_s1_duplicate_key_fails(self):
        """TAX-68, comment 12535: `identifiers: []` and then the list. A reader keeps the last and the lint
        saw nothing; now the second key is an error, on its own line."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            "identifiers: []\n", "identifiers: []\nidentifiers:\n  - gtin: \"4711174724857\"\n    source: https://www.synology.com/\n"))
        self.assertOnly("TE1", 9, contains="identifiers: the key stands twice (first on line 8)")

    def test_s1_duplicate_key_in_a_nested_mapping_fails(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
            "versions:\n  source: https://www.synology.com/en-global/releaseNote/DSM\n",
            "versions:\n  source: https://www.synology.com/en-global/releaseNote/DSM\n  source: https://www.synology.com/\n"))
        self.assertOnly("TE1", 8, contains="versions/source: the key stands twice")

    def test_s1_duplicate_key_in_a_publisher_fails(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        self.write("publishers/synology.yaml", PUBLISHER + "aliases: []\n")
        self.assertOnly("TE1", 5, file="publishers/synology.yaml", contains="aliases: the key stands twice")

    def test_s1_unknown_kind(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("kind: device", "kind: hardware"))
        self.assertOnly("TE1", 4, contains="'hardware' is not one of")

    def test_s1_source_must_be_url(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("source: https://www.synology.com/en-global/products/DS224+", "source: the box"))
        self.assertOnly("TE1", 5, contains="source")

    def test_s1_unknown_publisher(self):
        (self.root / "publishers/synology.yaml").unlink()
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        self.assertOnly("TE1", 2, contains="has no file publishers/synology.yaml")

    def test_s1_software_needs_no_parent(self):
        self.write("publishers/the-php-group.yaml", "key: the-php-group\nname: The PHP Group\nsource: https://www.php.net/license/\n")
        self.write("products/the-php-group/php.yaml", "key: the-php-group/php\npublisher: the-php-group\nname: PHP\nkind: software\nsource: https://www.php.net/\nversions:\n  source: https://www.php.net/releases/\n")
        self.assertEqual(self.errors(), [])

    def test_s1_publisher_machine_sources(self):
        entry = ("machine_sources:\n  - url: https://downloads.example.com/catalog/Catalog.xml.gz\n"
                 "    format: update-catalog\n    source: https://www.synology.com/en-global/company\n")
        self.write("publishers/synology.yaml", PUBLISHER + entry)
        self.assertEqual(self.errors(), [])
        self.write("publishers/synology.yaml", PUBLISHER + entry.replace("update-catalog", "rss"))
        self.assertOnly("TE1", 7, file="publishers/synology.yaml", contains="machine_sources/0/format")
        self.write("publishers/synology.yaml", PUBLISHER + entry.replace("    source: https://www.synology.com/en-global/company\n", ""))
        self.assertOnly("TE1", 6, file="publishers/synology.yaml", contains="'source' is a required property")

    # TK2
    def test_s2_key_does_not_follow_name(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("key: synology/ds224-plus", "key: synology/ds224"))
        found = self.errors()
        self.assertTrue(found and all(f.rule == "TK2" and f.line == 1 for f in found), found)
        self.assertIn("expected synology/ds224-plus", found[0].message)

    def test_s2_key_with_capitals(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("key: synology/ds224-plus", "key: synology/DS224+"))
        self.assertOnly("TK2", 1, contains="has characters other than")

    def test_s2_part_longer_than_64(self):
        name = "A" * 65
        self.write(f"products/synology/{name.lower()}.yaml", PRODUCT.replace("ds224-plus", name.lower()).replace("DS224+", name))
        self.assertOnly("TK2", 1, file=f"products/synology/{name.lower()}.yaml", contains="the maximum is 64")

    def test_s2_non_latin_name(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("name: DS224+", "name: DS224+ 专业版"))
        self.assertOnly("TK2", 3, contains="only the Latin script")

    def test_s2_file_name_must_match_key(self):
        self.write("products/synology/other.yaml", PRODUCT)
        self.assertOnly("TK2", 1, file="products/synology/other.yaml", contains="does not match the file name")

    def test_s2_publisher_key_follows_name(self):
        self.write("publishers/synology.yaml", PUBLISHER.replace("name: Synology\n", "name: Synology Europe\n"))
        self.assertOnly("TK2", 1, file="publishers/synology.yaml", contains="expected 'synology-europe'")

    # TK3
    def test_s3_key_matches_alias(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT)
        self.write("products/synology/ds224-plus-ii.yaml", PRODUCT.replace("ds224-plus", "ds224-plus-ii").replace("name: DS224+", "name: DS224+ II").replace("aliases: []", "aliases:\n  - synology/ds224-plus"))
        found = self.errors()
        self.assertEqual({(f.file, f.line, f.rule) for f in found}, {
            ("products/synology/ds224-plus.yaml", 1, "TK3"),
            ("products/synology/ds224-plus-ii.yaml", 10, "TK3"),
        })

    def _two_with(self, ident_a, ident_b):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []", "identifiers:\n" + ident_a))
        self.write("products/synology/ds423.yaml", PRODUCT.replace("ds224-plus", "ds423").replace("DS224+", "DS423").replace("identifiers: []", "identifiers:\n" + ident_b))
        return self.run_lint()

    def test_s3_purl_on_another_product_is_a_signal(self):
        ident = "  - purl: pkg:deb/ubuntu/php\n    source: https://example.org/a\n"
        found = self._two_with(ident, ident.replace("ubuntu/php", "ubuntu/PHP"))
        self.assertEqual({(f.rule, f.level, f.line) for f in found}, {("TK4", "signal", 9)}, "TK4: a signal, not an error")

    def test_s3_generic_purl_is_a_signal(self):
        ident = "  - purl: pkg:generic/php\n    source: https://example.org/a\n"
        found = self._two_with(ident, ident)
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def test_s3_cpe_is_a_signal(self):
        found = self._two_with("  - cpe: cpe:2.3:h:synology:ds224\n    source: https://example.org/a\n",
                               "  - cpe: cpe:2.3:o:synology:ds224:7.2\n    source: https://example.org/b\n")
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def test_s3_winget_on_another_product_is_a_signal(self):
        found = self._two_with("  - winget: Synology.Assistant\n    source: https://example.org/a\n",
                               "  - winget: synology.assistant\n    source: https://example.org/b\n")
        self.assertEqual({(f.rule, f.level, f.line) for f in found}, {("TK4", "signal", 9)})
        self.assertIn("winget 'synology.assistant' also appears in", found[0].message)

    def test_s3_homebrew_on_another_product_is_a_signal(self):
        ident = "  - homebrew: synology-drive\n    source: https://example.org/a\n"
        found = self._two_with(ident, ident)
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def test_s1_winget_must_be_an_identifier(self):
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []", "identifiers:\n  - winget: not an id\n    source: https://example.org/a"))
        self.assertOnly("TE1", 9, contains="identifiers/0")

    def test_lvfs_and_endoflife_have_the_form_of_their_kind(self):
        """TAX-68, criterion 1: a GUID of LVFS and a page name of endoflife pass; a value without the form of
        its kind is refused."""
        good = ("  - lvfs: 84a777b5-f450-5bef-9493-3ef15a2ebe88\n    source: https://lvfs.example/a\n"
                "  - endoflife: akeneo-pim\n    source: https://endoflife.example/akeneo-pim\n")
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []\n", "identifiers:\n" + good))
        self.assertEqual(self.errors(), [])
        for bad in ("lvfs: 84A777B5-F450-5BEF-9493-3EF15A2EBE88", "lvfs: 84a777b5f4505bef94933ef15a2ebe88",
                    "lvfs: '{84a777b5-f450-5bef-9493-3ef15a2ebe88}'", "lvfs: com.example.device.firmware",
                    "endoflife: Node.js", "endoflife: nodejs/", "endoflife: -nodejs", "endoflife: node js"):
            with self.subTest(bad=bad):
                self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
                    "identifiers: []", f"identifiers:\n  - {bad}\n    source: https://example.org/a"))
                self.assertOnly("TE1", 9, contains="identifiers/0")

    def test_s3_lvfs_on_another_product_is_a_signal(self):
        ident = "  - lvfs: 84a777b5-f450-5bef-9493-3ef15a2ebe88\n    source: https://example.org/a\n"
        found = self._two_with(ident, ident)
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def test_ordernumber_is_one_number_not_a_pattern(self):
        """TAX-69: an order number of the manufacturer passes; a pattern, an empty value or a value that is not
        one number is refused."""
        good = "".join(f"  - ordernumber: '{v}'\n    source: https://example.org/{i}\n" for i, v in enumerate(
            ("6GK5308-2FM10-2AA3", "1077860", "852-1813/000-001", "i80015-5.0", "EH4e", "P442")))
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []\n", "identifiers:\n" + good))
        self.assertEqual(self.errors(), [])
        for bad in ("BMXP34*", "P?4*G*L", "140CPU65xx0", "AP44xx", "Px36", "BMEx58xxxxx", "47xi", "57xi", "", " ", "BMX NOC 0401",
                    "BMXNOE0100 (H)", "CX9200 series", "SoMove", "AB-", "-AB1", "A" * 64 + "1"):
            with self.subTest(bad=bad):
                self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
                    "identifiers: []", f"identifiers:\n  - ordernumber: '{bad}'\n    source: https://example.org/a"))
                self.assertOnly("TE1", 9, contains="identifiers/0")

    def test_s3_ordernumber_on_another_product_is_a_signal(self):
        found = self._two_with("  - ordernumber: 6GK5308-2FM10-2AA3\n    source: https://example.org/a\n",
                               "  - ordernumber: 6gk5308-2fm10-2aa3\n    source: https://example.org/b\n")
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def test_matter_is_vendor_and_product_in_hex(self):
        """TAX-74: the vendor ID and product ID of the DCL, four hex digits each, upper case."""
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []\n",
                   "identifiers:\n  - matter: 117C:8E07\n    source: https://on.dcl.csa-iot.org/dcl/model/models/4476/36871\n"))
        self.assertEqual(self.errors(), [])
        for bad in ("117c:8e07", "4476:36871", "117C8E07", "117C:8E0", "0x117C:0x8E07", "117C:8E07:01"):
            with self.subTest(bad=bad):
                self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
                    "identifiers: []", f"identifiers:\n  - matter: '{bad}'\n    source: https://example.org/a"))
                self.assertOnly("TE1", 9, contains="identifiers/0")

    def test_s3_matter_on_another_product_is_a_signal(self):
        found = self._two_with("  - matter: 117C:8E07\n    source: https://example.org/a\n",
                               "  - matter: 117C:8E07\n    source: https://example.org/b\n")
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def test_cve_is_vendor_and_product_of_the_record(self):
        """TAX-95: the name of vendor and product as a CVE record writes it, with the record as source."""
        good = ("identifiers:\n  - cve:\n      vendor: Synology\n      product: DS224+ and DS423\n"
                "    source: https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/2025/0xxx/CVE-2025-0001.json\n")
        self.write("products/synology/ds224-plus.yaml", PRODUCT.replace("identifiers: []\n", good))
        self.assertEqual(self.errors(), [])
        for bad in ("'Synology: DS224+'", "{vendor: Synology}", "{product: DS224+}", "{vendor: '', product: DS224+}",
                    "{vendor: Synology, product: '<b>DS224+</b>'}", "{vendor: Synology, product: DS224+, version: '7.2'}"):
            with self.subTest(bad=bad):
                self.write("products/synology/ds224-plus.yaml", PRODUCT.replace(
                    "identifiers: []", f"identifiers:\n  - cve: {bad}\n    source: https://example.org/a"))
                self.assertOnly("TE1", 9, contains="identifiers/0")

    def test_s3_cve_on_another_product_is_a_signal(self):
        """TAX-95: a name that names two products stands on both; lint gives a signal, never an error (TK4)."""
        found = self._two_with("  - cve:\n      vendor: Synology\n      product: DS224+ and DS423\n    source: https://example.org/a\n",
                               "  - cve:\n      vendor: synology\n      product: DS224+ AND DS423\n    source: https://example.org/b\n")
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})
        self.assertEqual(len(found), 2, "one signal on each product")
        self.assertIn("cve 'synology: ds224+ and ds423' also appears in", found[0].message)

    def test_s3_gtin_is_a_signal(self):
        found = self._two_with("  - gtin: \"4711174724857\"\n    source: https://example.org/a\n",
                               "  - gtin: \"04711174724857\"\n    source: https://example.org/b\n")
        self.assertEqual({(f.rule, f.level) for f in found}, {("TK4", "signal")})

    def _product(self, product, name, aliases=()):
        text = PRODUCT.replace("ds224-plus", product).replace("name: DS224+", f"name: {name}")
        if aliases:
            text = text.replace("aliases: []", "aliases:\n" + "".join(f"  - {a}\n" for a in aliases))
        self.write(f"products/synology/{product}.yaml", text)

    def test_s3_same_words_other_order_is_a_signal(self):
        self._product("latitude-5430-rugged", "Latitude 5430 Rugged")
        self._product("latitude-rugged-5430", "Latitude Rugged 5430")
        found = self.run_lint()
        self.assertEqual({(f.file, f.line, f.rule, f.level) for f in found}, {
            ("products/synology/latitude-5430-rugged.yaml", 1, "TK3", "signal"),
            ("products/synology/latitude-rugged-5430.yaml", 1, "TK3", "signal"),
        })
        new = [f for f in found if f.file == "products/synology/latitude-rugged-5430.yaml"][0]
        self.assertIn("'synology/latitude-5430-rugged' (products/synology/latitude-5430-rugged.yaml)", new.message)
        self.assertIn("another order", new.message)

    def test_s3_real_difference_in_order_is_also_a_signal(self):
        self._product("csv-to-json-converter", "CSV to JSON Converter")
        self._product("json-to-csv-converter", "JSON to CSV Converter")
        found = self.run_lint()
        self.assertEqual(len(found), 2, found)
        self.assertTrue(all(f.rule == "TK3" and f.level == "signal" for f in found), found)

    def test_s3_other_order_of_an_alias_is_a_signal(self):
        self._product("ds224-plus", "DS224+", aliases=["synology/diskstation-ds224-plus"])
        self._product("ds224-plus-diskstation", "DS224+ DiskStation")
        found = self.run_lint()
        self.assertEqual({(f.line, f.level) for f in found if f.file == "products/synology/ds224-plus.yaml"}, {(10, "signal")})
        self.assertIn("synology/diskstation-ds224-plus", [f for f in found if f.file.endswith("diskstation.yaml")][0].message)

    def test_s3_other_order_needs_the_same_publisher(self):
        self.write("publishers/acme.yaml", PUBLISHER.replace("synology", "acme").replace("name: Synology\n", "name: Acme\n"))
        self._product("rugged-5430", "Rugged 5430")
        self.write("products/acme/5430-rugged.yaml",
                   PRODUCT.replace("synology/ds224-plus", "acme/5430-rugged").replace("publisher: synology", "publisher: acme").replace("name: DS224+", "name: 5430 Rugged"))
        self.assertEqual(self.run_lint(), [])

    def _at(self, publisher, product, kind):
        self.write(f"publishers/{publisher}.yaml",
                   PUBLISHER.replace("synology", publisher).replace("name: Synology\n", f"name: {publisher.title()}\n"))
        self.write(f"products/{publisher}/{product}.yaml",
                   PRODUCT.replace("synology/ds224-plus", f"{publisher}/{product}").replace("publisher: synology", f"publisher: {publisher}")
                   .replace("name: DS224+", f"name: {product.title()}").replace("kind: device", f"kind: {kind}"))

    def test_s3_same_name_at_two_publishers_is_a_signal_for_software(self):
        """TAX-97: the same product part under two publishers, for software, is a signal on both (TK3)."""
        self._at("acme", "inssider", "software")
        self._at("zeta", "inssider", "software")
        found = self.run_lint()
        self.assertEqual({(f.file, f.line, f.rule, f.level) for f in found}, {
            ("products/acme/inssider.yaml", 1, "TK3", "signal"),
            ("products/zeta/inssider.yaml", 1, "TK3", "signal"),
        })
        self.assertIn("zeta/inssider", [f for f in found if f.file.startswith("products/acme")][0].message)

    def test_s3_same_name_at_two_publishers_is_no_signal_for_devices(self):
        self._at("acme", "p20", "device")
        self._at("zeta", "p20", "device")
        self.assertEqual(self.run_lint(), [])

    def test_s3_extra_word_is_not_other_order(self):
        self._product("ds224-plus", "DS224+")
        self._product("ds224-plus-ii", "DS224+ II")
        self.assertEqual(self.run_lint(), [])

    def test_rejected_fixture(self):
        found = lint.lint(REPO / "tests/fixtures/rejected", REPO / "schema")
        self.assertTrue(found)
        self.assertTrue(all(f.rule == "TK2" and f.line == 1 for f in found), found)


if __name__ == "__main__":
    unittest.main()
