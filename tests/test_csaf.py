"""CSAF as a filler (TAX-23): tools/csaf.py on made-up advisories, list and dataset, without network.
No test reads products/ or publishers/ of the repository (TAX-56)."""

import gzip
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import csaf  # noqa: E402
import fetch  # noqa: E402
import lint  # noqa: E402

VENDOR = "https://psirt.acme.example/.well-known/csaf/provider-metadata.json"
COORD = "https://cert.example/.well-known/csaf/provider-metadata.json"
LIST = {"version": 1, "addresses": [{"url": VENDOR, "role": "vendor"}, {"url": COORD, "role": "coordinator"}],
        "not_publishers": ["open source", "unknown"], "team_words": ["psirt"]}


def write(root: Path, rel: str, text: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def product(name, pid, helper=None, versions=()):
    br = {"category": "product_name", "name": name,
          "branches": [{"category": "product_version", "name": v, "product": {"product_id": f"{pid}-{v}", "name": f"{name} {v}"}}
                       for v in versions]}
    if helper is not None:
        br["product"] = {"product_id": pid, "name": name, "product_identification_helper": helper}
    elif not versions:
        br["product"] = {"product_id": pid, "name": name}
    return br


def advisory(publisher, category, vendors, relationships=()):
    return {"document": {"csaf_version": "2.0", "title": "t", "publisher": {"name": publisher, "category": category,
                                                                              "namespace": "https://acme.example"},
                         "tracking": {"id": "X-1"}},
            "product_tree": {"branches": [{"category": "vendor", "name": v, "branches": b} for v, b in vendors],
                             "relationships": list(relationships)}}


DOCS = [
    (VENDOR, advisory("Acme", "vendor", [("Acme Corp", [
        product("Router 9", "p1", {"cpe": "cpe:2.3:h:acme:router_9:-:*:*:*:*:*:*:*"}),          # R1: a device
        product("Edge OS", "p2", {"cpe": "cpe:/o:acme:edge_os:3"}),                              # R1, the 2.2 binding
        product("Widget Library", "p3", {"purl": "pkg:npm/acme-widget@1.2.3"}),                 # R2
        product("Panel Firmware", "p4", versions=("V1.0", "V2.0")),                             # R3, versions are versions
        product("Sensor Q7 (6AB1234-5CD00)", "p5", {"model_numbers": ["6AB1234-5CD00"]}),       # R4, order number off
        product("Sensor Q7 (6AB1234-5CD01)", "p6", {"model_numbers": ["6AB1234-5CD01"]}),       # the same product
        product("Agent", "p7"),                                                                 # R6, installed on p1
        product("Dict Thing", "p8"),                                                            # R8
        product("Mystery", "p9"),                                                               # no kind
        product("Rocket", "p10", {"cpe": "cpe:2.3:a:acme:rocket"}),                             # in TAX
    ])], relationships=[{"category": "installed_on", "product_reference": "p7", "relates_to_product_reference": "p1",
                         "full_product_name": {"product_id": "p7-on-p1", "name": "Agent on Router 9"}}])),
    (COORD, advisory("Cert", "coordinator", [
        ("Acme", [product("Router 9", "c1", {"model_numbers": ["R9"]})]),                       # the same product as p1
        ("Zeta Systems GmbH", [product("Camera Z", "c2", {"skus": ["Z-1"]})]),                  # a new publisher
        ("Open Source", [product("tar", "c3", {"cpe": "cpe:2.3:a:gnu:tar"})]),                  # no publisher
        ("Acme PSIRT", [product("Thirdparty", "c4", {"cpe": "cpe:2.3:a:x:thirdparty"})]),       # a team, no publisher
        ("Alpha, Beta, Gamma", [product("Box", "c5", {"skus": ["B"]})]),                        # several vendors
    ])),
]
DICTIONARY = {"acme|dict_thing": {"a"}}


class CsafTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "data"
        shutil.copytree(REPO / "schema", self.root / "schema")
        write(self.root, "publishers/acme.yaml", "key: acme\nname: Acme\nsource: https://acme.example/about\naliases: []\n")
        write(self.root, "products/acme/launcher.yaml",
              "key: acme/launcher\npublisher: acme\nname: Launcher\nkind: software\nsource: https://acme.example/rocket\n"
              "versions:\n  source: https://acme.example/rocket\nidentifiers:\n- cpe: cpe:2.3:a:acme:rocket\n"
              "  source: https://acme.example/rocket\naliases: []\n")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_round(self, **kw):
        got = csaf.run(iter(DOCS), self.tmp / "out", self.root, data=LIST, dictionary=DICTIONARY, **kw)
        return got, {(i.address, i.vendor, i.name): i for i in got["items"]}

    def test_every_product_has_one_outcome_with_a_reason(self):
        got, _ = self.run_round()
        self.assertEqual(len(got["items"]), 10 + 5)
        for i in got["items"]:
            self.assertIn(i.outcome, ("taken-in", "in-tax", "apart"), i.name)
            self.assertTrue(i.reason, i.name)

    def test_the_kind_follows_the_rules_in_order(self):
        got, _ = self.run_round()
        kind = {k: (p.kind, p.rule[:2]) for k, p in got["products"].items()}
        self.assertEqual(kind["acme/router-9"], ("device", "R1"))
        self.assertEqual(kind["acme/edge-os"], ("operating-system", "R1"))
        self.assertEqual(kind["acme/widget-library"], ("software", "R2"))
        self.assertEqual(kind["acme/panel"], ("device", "R3"))
        self.assertEqual(kind["acme/sensor-q7"], ("device", "R4"))
        self.assertEqual(kind["acme/agent"], ("software", "R6"))
        self.assertEqual(kind["acme/dict-thing"], ("software", "R8"))
        self.assertEqual(kind["zeta-systems/camera-z"], ("device", "R4"))

    def test_the_outcomes(self):
        _, by = self.run_round()
        self.assertEqual(by[(VENDOR, "Acme Corp", "Mystery")].outcome, "apart")
        self.assertIn("no kind", by[(VENDOR, "Acme Corp", "Mystery")].reason)
        self.assertEqual((by[(VENDOR, "Acme Corp", "Rocket")].outcome, by[(VENDOR, "Acme Corp", "Rocket")].product),
                         ("in-tax", "acme/launcher"), "its CPE is on a product in TAX: no new file")
        self.assertEqual(by[(COORD, "Acme", "Router 9")].product, "acme/router-9", "fabricant and coordinator: one product")
        for vendor, name in (("Open Source", "tar"), ("Acme PSIRT", "Thirdparty"), ("Alpha, Beta, Gamma", "Box")):
            self.assertEqual(by[(COORD, vendor, name)].outcome, "apart", vendor)
        self.assertIn("several vendors", by[(COORD, "Alpha, Beta, Gamma", "Box")].reason)

    def test_a_service_taken_out_is_not_taken_in_again(self):
        write(self.root, "referee/import/tp6-2026-12-09.csv",
              "key;outcome;value;reason;quote;source\nacme/router-9;removed;;TP6: a service;;\n"
              "acme/agent;product;;product: an agent;;\n")
        got, by = self.run_round()
        item = by[(VENDOR, "Acme Corp", "Router 9")]
        self.assertEqual((item.outcome, item.product), ("apart", "acme/router-9"))
        self.assertIn("TP6", item.reason)
        self.assertNotIn("acme/router-9", got["products"])
        self.assertIn("acme/agent", got["products"], "only a key the round took out stays out")

    def test_a_name_with_an_outcome_in_an_outcome_file_gets_no_new_file(self):
        write(self.root, "referee/import/csaf-2026-11-22-apart.csv",
              "address,vendor,name,outcome,reason,product\n"
              f"{VENDOR},Acme Corp,Edge  OS,apart,a duplicate of another product,acme/edge-os\n"
              f"{COORD},Zeta Systems GmbH,Camera Z,,,\n")
        write(self.root, "referee/import/apart-2026-12-08.csv",
              "group,id,verdict,outcome,reason,product\n"
              "D,Acme Corp | Widget Library,new,in-tax,placed on a product of TAX,acme/launcher\n")
        got, by = self.run_round()
        for name, file in (("Edge OS", "csaf-2026-11-22-apart.csv"), ("Widget Library", "apart-2026-12-08.csv")):
            item = by[(VENDOR, "Acme Corp", name)]
            self.assertEqual(item.outcome, "apart", name)
            self.assertIn(f"referee/import/{file}", item.reason)
        self.assertNotIn("acme/edge-os", got["products"])
        self.assertNotIn("acme/widget-library", got["products"])
        self.assertIn("zeta-systems/camera-z", got["products"], "a row without an outcome holds nothing")
        self.assertIn("acme/router-9", got["products"])

    def test_only_the_names_of_a_key_without_an_outcome_make_its_product(self):
        write(self.root, "referee/import/x.csv", f"vendor;name;outcome\nAcme;Router 9;apart\n")
        got, by = self.run_round()
        self.assertEqual(by[(COORD, "Acme", "Router 9")].outcome, "apart")
        self.assertEqual(by[(VENDOR, "Acme Corp", "Router 9")].outcome, "taken-in")
        self.assertEqual(got["products"]["acme/router-9"].kind, "device")
        self.assertNotIn("R9", str(got["files"]["products/acme/router-9.yaml"]), "the held name brings nothing in")

    def test_the_kind_of_an_ai_run_only_where_no_rule_gives_one(self):
        kinds_csv = self.tmp / "kinds.csv"
        kinds_csv.write_text("nr,vendor,name,kind,why\n1,Acme Corp,Mystery,device,a box\n"
                             "2,Acme Corp,Router 9,software,wrong\n", encoding="utf-8")
        got, by = self.run_round(kinds=csaf.read_kinds(kinds_csv))
        self.assertEqual((got["products"]["acme/mystery"].kind, got["products"]["acme/mystery"].rule[:3]), ("device", "R11"))
        self.assertEqual(got["products"]["acme/router-9"].rule[:2], "R1", "a rule goes before the AI run")
        self.assertIn("kinds from an AI run", got["report"])
        _, by = self.run_round(kinds={("Acme Corp", "Mystery"): "unknown"})
        self.assertEqual(by[(VENDOR, "Acme Corp", "Mystery")].outcome, "apart")
        self.assertIn("unknown", by[(VENDOR, "Acme Corp", "Mystery")].reason)

    def test_variants_and_versions_are_one_product(self):
        got, by = self.run_round()
        self.assertEqual(by[(VENDOR, "Acme Corp", "Sensor Q7 (6AB1234-5CD01)")].product, "acme/sensor-q7")
        self.assertEqual(got["products"]["acme/sensor-q7"].name, "Sensor Q7")
        self.assertEqual(csaf.product_name("Enterprise Linux AppStream (v. 9)"), "Enterprise Linux AppStream")
        self.assertEqual(csaf.product_name("Bed (enabled with Wireless)"), "Bed (enabled with Wireless)")
        self.assertEqual(csaf.product_name("Sling < 3.1.12"), "Sling", "a version bound goes, with all after it (TAX-2)")
        self.assertEqual(csaf.product_name("Siebel CRM <="), "Siebel CRM")
        self.assertEqual(csaf.product_name("CPU family <V4.x (incl. variants)"), "CPU family")
        self.assertNotIn("acme/panel-v1-0", got["products"], "a version is no product of its own (TP3)")

    def test_a_version_of_a_product_in_tax_is_that_product_and_no_alias(self):
        write(self.root, "products/acme/console.yaml",
              "key: acme/console\npublisher: acme\nname: Console\nkind: device\nsource: https://acme.example/console\n"
              "versions:\n  source: https://acme.example/console\naliases:\n- acme/web-console\n")
        names = ("Launcher SP2", "Launcher 8u312", "Launcher 11", "Launcher Version 10", "Web Console SP1",
                 "Console 7", "Launcher Pro")
        docs = [(VENDOR, advisory("Acme", "vendor", [("Acme Corp", [
            product(n, f"v{i}", {"cpe": f"cpe:2.3:a:acme:v{i}"}) for i, n in enumerate(names)])]))]
        got = csaf.run(iter(docs), self.tmp / "out", self.root, data=LIST, dictionary=DICTIONARY)
        by = {i.name: i for i in got["items"]}
        for name, key in (("Launcher SP2", "acme/launcher"), ("Launcher 8u312", "acme/launcher"),
                          ("Launcher 11", "acme/launcher"), ("Launcher Version 10", "acme/launcher"),
                          ("Web Console SP1", "acme/console")):
            self.assertEqual((by[name].outcome, by[name].product), ("in-tax", key), name)
            self.assertIn("a version is no product and no alias", by[name].reason)
        self.assertEqual(sorted(got["products"]), ["acme/console-7", "acme/launcher-pro"],
                         "a number on a device and a word are no version of it")
        self.assertNotIn("acme/launcher-sp2", (self.root / "products/acme/launcher.yaml").read_text(),
                         "the product in TAX gets no alias")

    def test_the_source_is_the_address_of_the_vendor_before_the_coordinator(self):
        got, _ = self.run_round()
        router = yaml.safe_load(got["products"]["acme/router-9"].text())
        self.assertEqual((router["source"], router["versions"]["source"]), (VENDOR, VENDOR))
        self.assertEqual(router["identifiers"], [{"cpe": "cpe:2.3:h:acme:router_9", "source": VENDOR}])
        widget = yaml.safe_load(got["products"]["acme/widget-library"].text())
        self.assertEqual(widget["identifiers"][0]["purl"], "pkg:npm/acme-widget", "without its version")
        camera = yaml.safe_load(got["products"]["zeta-systems/camera-z"].text())
        self.assertEqual(camera["source"], COORD, "only the coordinator names it")

    def test_publishers_keep_their_key_and_get_the_csaf_address(self):
        got, _ = self.run_round()
        self.assertEqual(set(got["publishers"]), {"zeta-systems"})
        acme = yaml.safe_load(got["files"]["publishers/acme.yaml"])
        self.assertEqual((acme["key"], acme["source"]), ("acme", "https://acme.example/about"), "criterion 7")
        self.assertEqual([m["url"] for m in acme["machine_sources"]], [VENDOR], "its own address, not the coordinator's")
        zeta = yaml.safe_load(got["files"]["publishers/zeta-systems.yaml"])
        self.assertEqual((zeta["name"], zeta["source"]), ("Zeta Systems GmbH", COORD))
        self.assertNotIn("machine_sources", zeta, "the coordinator's address is where the product was found, "
                                                  "not a source of the publisher (TAX-101)")

    def test_a_vendor_writing_about_the_product_of_another_is_no_source_of_that_other(self):
        write(self.root, "publishers/beta-works.yaml",
              "key: beta-works\nname: Beta Works\nsource: https://beta.example/about\naliases: []\n")
        docs = [(VENDOR, advisory("Acme PSIRT", "vendor", [
            ("Acme Corp", [product("Router 9", "p1", {"cpe": "cpe:2.3:h:acme:router_9"})]),
            ("Beta Works", [product("Hub 3", "p2", {"cpe": "cpe:2.3:h:beta:hub_3"})]),
            ("Gamma Labs", [product("Probe", "p3", {"cpe": "cpe:2.3:h:gamma:probe"})])]))]
        got = csaf.run(iter(docs), self.tmp / "out", self.root, data=LIST, dictionary=DICTIONARY)
        self.assertEqual(sorted(got["products"]), ["acme/router-9", "beta-works/hub-3", "gamma-labs/probe"],
                         "the products keep the address as their source")
        self.assertEqual(yaml.safe_load(got["products"]["beta-works/hub-3"].text())["source"], VENDOR)
        acme = yaml.safe_load(got["files"]["publishers/acme.yaml"])
        self.assertEqual([m["url"] for m in acme["machine_sources"]], [VENDOR], "\"Acme PSIRT\" is the team of Acme")
        self.assertNotIn("publishers/beta-works.yaml", got["files"], "a publisher in TAX gets no address of another")
        gamma = yaml.safe_load(got["files"]["publishers/gamma-labs.yaml"])
        self.assertNotIn("machine_sources", gamma, "a new publisher gets no address of another")

    def test_the_brand_goes_from_a_name_that_another_wrote(self):
        """TAX-101, criterion 5 (rule 8 of the fill): a coordinator puts the brand before the name, so it goes; the
        long form stays an alias (TAX-54). The publisher's own advisory names its own product: the name stays."""
        docs = [(VENDOR, advisory("Acme", "vendor", [("Acme Corp", [product("Acme Hub 5", "p1", {"skus": ["H5"]})])])),
                (COORD, advisory("Cert", "coordinator", [
                    ("Acme", [product("Acme Switch 8", "c1", {"skus": ["SW8"]})]),
                    ("Zeta Systems GmbH", [product("Zeta Systems Camera Y", "c2", {"skus": ["Y"]}),
                                           product("Zeta Systems", "c3", {"skus": ["Z"]})])]))]
        got = csaf.run(iter(docs), self.tmp / "out", self.root, data=LIST, dictionary=DICTIONARY)
        names = {k: yaml.safe_load(p.text()) for k, p in got["products"].items()}
        self.assertEqual({k: (d["name"], d["aliases"]) for k, d in names.items()}, {
            "acme/hub-5": ("Acme Hub 5", ["acme/acme-hub-5"]),
            "acme/switch-8": ("Switch 8", ["acme/acme-switch-8"]),
            "zeta-systems/camera-y": ("Camera Y", ["zeta-systems/zeta-systems-camera-y"]),
            "zeta-systems/zeta-systems": ("Zeta Systems", [])})

    def test_what_is_written_passes_the_lint(self):
        self.run_round(write=True)
        self.assertTrue((self.root / "products/acme/router-9.yaml").is_file())
        self.assertEqual([f for f in lint.lint(self.root) if f.level == "error"], [])

    def test_the_round_copies_the_advisory(self):
        """The round copies: every name it writes is a name of the advisory, less the variant and version (TP3)."""
        got, _ = self.run_round()
        named = {csaf.product_name(b["name"]) for _, d in DOCS for v in d["product_tree"]["branches"] for b in v["branches"]}
        self.assertTrue({p.name for p in got["products"].values()} <= named)

    def test_the_report(self):
        got, _ = self.run_round()
        self.assertIn("No AI call", got["report"])
        self.assertIn("| device | 4 |", got["report"])

    def test_the_dump_is_read_back(self):
        dump = self.tmp / "dump"
        (dump / "docs").mkdir(parents=True)
        (dump / "docs/a.json.gz").write_bytes(gzip.compress(json.dumps(DOCS[0][1]).encode()))
        (dump / "index.tsv").write_text(f"{VENDOR}\thttps://psirt.acme.example/a.json\tdocs/a.json.gz\n")
        (dump / "refused.tsv").write_text("https://psirt.acme.example/b.json\t429\n")
        self.assertEqual([a for a, _ in csaf.read_dump(dump)], [VENDOR])
        self.assertEqual(csaf.refused(dump), [("https://psirt.acme.example/b.json", "429")])

    def test_fetch_follows_the_conduct_and_does_not_try_a_refusal_again(self):
        meta = {"canonical_url": VENDOR, "distributions": [
            {"directory_url": "https://psirt.acme.example/csaf/"},
            {"rolie": {"feeds": [{"url": "https://psirt.acme.example/feed.json"}]}}]}
        feed = {"feed": {"entry": [{"link": [{"rel": "self", "href": "https://psirt.acme.example/csaf/2.json"}]}]}}
        pages = {VENDOR: (200, json.dumps(meta)), "https://psirt.acme.example/csaf/index.txt": (200, "1.json\n3.json\n"),
                 "https://psirt.acme.example/feed.json": (200, json.dumps(feed)),
                 "https://psirt.acme.example/csaf/1.json": (200, json.dumps(DOCS[0][1])),
                 "https://psirt.acme.example/csaf/2.json": (200, json.dumps(DOCS[0][1])),
                 "https://psirt.acme.example/csaf/3.json": (403, ""),
                 "https://psirt.acme.example/robots.txt": (200, "User-agent: *\nDisallow: /csaf/2.json\n")}
        asked = []

        def get(url, timeout):
            asked.append(url)
            status, body = pages.get(url, (404, ""))
            return fetch.Response(status=status, ctype="application/json", body=body.encode(), final_url=url)

        f = fetch.Fetcher(use_browser=False, get=get, sleep=lambda s: None)
        dump = self.tmp / "dump"
        data = {"version": 1, "addresses": [{"url": VENDOR, "role": "vendor"}]}
        got = csaf.fetch(dump, data, f, log=lambda *a: None)
        self.assertEqual((got["documents"], got["refused"]), (1, 2))
        self.assertNotIn("https://psirt.acme.example/csaf/2.json", asked, "robots.txt forbids it")
        self.assertEqual(sorted(r for _, r in csaf.refused(dump)), ["403", "robots.txt"])
        asked.clear()
        csaf.fetch(dump, data, fetch.Fetcher(use_browser=False, get=get, sleep=lambda s: None), log=lambda *a: None)
        self.assertNotIn("https://psirt.acme.example/csaf/3.json", asked, "a refusal is not tried again")
        self.assertNotIn("https://psirt.acme.example/csaf/1.json", asked, "what is in the dump is not fetched again")

    def test_the_list_of_the_repository_holds_addresses_not_code(self):
        data = csaf.load_list()
        self.assertTrue(data["addresses"])
        for a in data["addresses"]:
            self.assertTrue(a["url"].startswith("https://"), a)
            self.assertIn(a["role"], ("vendor", "coordinator"))
        code = (REPO / "tools/csaf.py").read_text()
        for a in data["addresses"]:
            self.assertNotIn(a["url"].split("/")[2], code, "the code names no address (TG4)")


if __name__ == "__main__":
    unittest.main()
