"""The parts of a product, its parent, the pages per alias and the publisher of a model: what the lint refuses,
how a part is designated, what a conversion does with them, and the fill tools that find an earlier key of a
part at its product, so that no round writes the part again as a product of its own."""

import contextlib
import copy
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import csaf  # noqa: E402
import cveround  # noqa: E402
import endoflife  # noqa: E402
import ev  # noqa: E402
import group  # noqa: E402
import guard  # noqa: E402
import homebrew  # noqa: E402
import importer  # noqa: E402
import lint  # noqa: E402
import models  # noqa: E402
import referee  # noqa: E402
import winget  # noqa: E402

PAGE = "https://www.acme.example/"


def product(key: str, name: str, **fields) -> dict:
    return {"key": key, "publisher": "acme", "name": name, "kind": "software", "source": PAGE + key,
            "versions": {"source": PAGE + "releases"}, "aliases": [], **fields}


def part(name: str, *aliases: str) -> dict:
    return {"name": name, "source": PAGE + "part", **({"aliases": list(aliases)} if aliases else {})}


def model(name: str, *aliases: str, **fields) -> dict:
    return {"name": name, "source": PAGE + "model", "versions": {"source": PAGE + "releases"}, "aliases": list(aliases), **fields}


def parent(key: str) -> dict:
    return {"key": key, "source": PAGE + "bond"}


def page(alias: str, url: str = PAGE + "edition") -> dict:
    return {"alias": alias, "source": url}


SERVER = product("acme/server", "Server", parts=[part("Message Hub", "acme/server-message-hub")])
OTHER = product("acme/gateway", "Gateway")


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        for key in ("acme", "bolt"):
            self.put("publishers", {"key": key, "name": key.title(), "source": f"https://www.{key}.example/", "aliases": []})

    def put(self, folder: str, data: dict) -> None:
        path = self.root / folder / f"{data['key']}.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(models.dump(data), encoding="utf-8")

    def products(self, *products: dict) -> None:
        for data in products:
            self.put("products", copy.deepcopy(data))

    def read(self, key: str) -> dict:
        return yaml.safe_load((self.root / "products" / f"{key}.yaml").read_text(encoding="utf-8"))

    def errors(self, *products: dict, changed: set | None = None) -> list:
        self.products(*products)
        return [f for f in lint.lint(self.root, REPO / "schema", changed) if f.level == "error"]

    def one(self, words: str, rule: str, *products: dict, changed: set | None = None) -> lint.Finding:
        """The one error these products give: of this rule, with these words."""
        found = self.errors(*products, changed=changed)
        self.assertEqual([f.rule for f in found], [rule], list(map(str, found)))
        self.assertIn(words, found[0].message)
        return found[0]


class SchemaTest(Case):
    def test_the_four_fields_pass(self):
        full = product("acme/phone", "Phone", kind="device", parent=parent("acme/server"), parts=[part("Radio")],
                       aliases=["acme/handset", "acme/phone-2-red"], alias_sources=[page("acme/handset")],
                       models=[model("1"), model("2", "acme/phone-2-red", publisher="bolt", alias_sources=[
                           page("acme/phone-2-red"), page("acme/phone-2-red", PAGE + "another")])])
        self.assertEqual(self.errors(SERVER, full), [])

    def test_a_field_without_what_it_needs_is_refused(self):
        for field, value in (("parts", [{"name": "Radio"}]), ("parts", [{"source": PAGE}]), ("parts", []),
                             ("parent", {"key": "acme/gateway"}), ("parent", {"source": PAGE}),
                             ("alias_sources", [{"alias": "acme/x"}]), ("alias_sources", [{"source": PAGE}])):
            with self.subTest(field=field, value=value):
                found = self.errors(OTHER, product("acme/server", "Server", **{field: value}))
                self.assertEqual([f.rule for f in found], ["TE1"], found)
                self.assertIn(field, found[0].message)

    def test_a_source_of_the_new_fields_is_on_a_public_address(self):
        bad = "https://localhost/x"
        found = self.errors(OTHER, product("acme/server", "Server", aliases=["acme/x"], alias_sources=[page("acme/x", bad)],
                                           parts=[{"name": "Hub", "source": bad}], parent={"key": "acme/gateway", "source": bad}))
        self.assertEqual([f.rule for f in found], ["TE1"] * 3, found)


class PartLintTest(Case):
    def test_the_name_of_a_part_is_a_product(self):
        self.one("is the key of products/acme/message-hub.yaml", "TK3", SERVER, product("acme/message-hub", "Message Hub"),
                 changed={"products/acme/server.yaml"})

    def test_the_name_of_a_part_is_an_alias(self):
        self.one("is the alias of products/acme/gateway.yaml", "TK3", SERVER, dict(OTHER, aliases=["acme/message-hub"]),
                 changed={"products/acme/server.yaml"})

    def test_an_earlier_key_of_a_part_is_a_product(self):
        self.one("an earlier key of a part ('acme/server-message-hub') is the key", "TK3", SERVER,
                 product("acme/server-message-hub", "Server Message Hub"), changed={"products/acme/server.yaml"})

    def test_an_earlier_key_of_a_part_is_an_alias_of_its_own_product(self):
        self.one("is the alias of products/acme/server.yaml", "TK3", dict(SERVER, aliases=["acme/server-message-hub"]))

    def test_a_new_product_with_the_key_of_a_part_is_refused_too(self):
        """The part stands in a file the change does not touch: the finding is on the changed file."""
        found = self.one("in products/acme/server.yaml; a part is no product", "TK3", SERVER,
                         product("acme/message-hub", "Message Hub"), changed={"products/acme/message-hub.yaml"})
        self.assertEqual(found.file, "products/acme/message-hub.yaml")

    def test_two_parts_with_one_name(self):
        self.one("two parts of one product do not carry one name", "TK3",
                 product("acme/server", "Server", parts=[part("Message Hub"), part("message-hub")]))

    def test_two_parts_that_differ_only_in_the_brand_in_front(self):
        self.one("two parts of one product do not carry one name", "TK3",
                 product("acme/server", "Server", parts=[part("Acme Kernel"), part("Kernel")]))

    def test_an_earlier_key_that_is_the_name_of_another_part(self):
        found = self.errors(product("acme/server", "Server", parts=[part("Hub", "acme/radio"), part("Radio")]))
        self.assertEqual([f.rule for f in found], ["TK3"] * 2, found)
        self.assertTrue(all("is not the name of another" in f.message for f in found), found)

    def test_an_earlier_key_that_is_the_name_of_a_part_of_another_product(self):
        """Found from either file, also when only one of the two is changed."""
        for changed in ("gateway", "server"):
            with self.subTest(changed=changed):
                found = self.one("is not the name of another", "TK3", dict(OTHER, parts=[part("Hub", "acme/radio")]),
                                 product("acme/server", "Server", parts=[part("Radio")]), changed={f"products/acme/{changed}.yaml"})
                self.assertEqual(found.file, f"products/acme/{changed}.yaml")

    def test_an_earlier_key_that_is_the_name_of_the_part_itself_passes(self):
        self.assertEqual(self.errors(product("acme/server", "Server", parts=[part("Radio", "acme/radio")])), [])

    def test_an_earlier_key_at_two_parts_of_one_product(self):
        found = self.errors(product("acme/server", "Server", parts=[part("Hub", "acme/x"), part("Radio", "acme/x")]))
        self.assertEqual([f.rule for f in found], ["TK3"] * 2, found)
        self.assertTrue(all("an earlier key stands at one part" in f.message for f in found), found)

    def test_an_earlier_key_at_two_parts_of_two_products(self):
        found = self.errors(dict(OTHER, parts=[part("Hub", "acme/x")]), product("acme/server", "Server", parts=[part("Radio", "acme/x")]))
        self.assertEqual([f.file for f in found], ["products/acme/gateway.yaml", "products/acme/server.yaml"], found)

    def test_the_same_part_at_two_products_passes(self):
        self.assertEqual(self.errors(SERVER, dict(OTHER, parts=SERVER["parts"])), [])

    def test_a_long_name(self):
        self.assertEqual(self.errors(product("acme/server", "Server", parts=[part("org.acme." + "a" * 121)])), [])  # 130
        self.one("the maximum is 130", "TK2", product("acme/server", "Server", parts=[part("a" * 124 + "+b")]))  # + is plus

    def test_a_name_that_gives_no_key(self):
        self.one("parts/0", "TK2", product("acme/server", "Server", parts=[part("--")]))


class ParentLintTest(Case):
    def test_a_parent_that_is_no_product(self):
        self.one("has no file products/acme/none.yaml", "TE1", dict(OTHER, parent=parent("acme/none")))

    def test_a_parent_that_is_an_alias_names_the_key(self):
        self.one("the key of that product is 'acme/server'", "TE1", dict(SERVER, aliases=["acme/srv"]),
                 dict(OTHER, parent=parent("acme/srv")))

    def test_a_cycle(self):
        third = product("acme/panel", "Panel", parent=parent("acme/gateway"))
        found = self.errors(dict(SERVER, parent=parent("acme/panel")), dict(OTHER, parent=parent("acme/server")), third)
        self.assertEqual([f.rule for f in found], ["TE1"] * 3, found)
        self.assertIn("acme/gateway -> acme/server -> acme/panel -> acme/gateway", found[0].message)

    def test_a_product_that_is_its_own_parent(self):
        self.one("acme/gateway -> acme/gateway", "TE1", dict(OTHER, parent=parent("acme/gateway")))

    def test_a_missing_parent_and_a_cycle_are_found_from_another_file(self):
        """The change touches one file only; the products it breaks are others."""
        changed = {"products/acme/server.yaml"}
        found = self.one("has no file products/acme/none.yaml", "TE1", SERVER, dict(OTHER, parent=parent("acme/none")), changed=changed)
        self.assertEqual(found.file, "products/acme/gateway.yaml")
        found = self.one("makes a cycle", "TE1", SERVER, dict(OTHER, parent=parent("acme/gateway")), changed=changed)
        self.assertEqual(found.file, "products/acme/gateway.yaml")


class AliasSourceLintTest(Case):
    MODELS = {"aliases": ["acme/server-2-red"], "models": [model("1"), model("2", "acme/server-2-red")]}

    def test_an_alias_that_is_not_there(self):
        self.one("is no alias of the product", "TE1", dict(OTHER, alias_sources=[page("acme/x")]))

    def test_an_alias_of_another_model(self):
        data = product("acme/server", "Server", **copy.deepcopy(self.MODELS))
        data["models"][0]["alias_sources"] = [page("acme/server-2-red")]
        self.one("is no alias of model '1'", "TE1", data)

    def test_an_alias_of_a_model_at_the_product(self):
        self.one("is an alias of model '2'", "TE1",
                 product("acme/server", "Server", **self.MODELS, alias_sources=[page("acme/server-2-red")]))

    def test_the_same_page_twice(self):
        self.one("stands twice with the page", "TE1", dict(OTHER, aliases=["acme/x"], alias_sources=[page("acme/x")] * 2))


class ModelPublisherLintTest(Case):
    def server(self, publisher: str) -> dict:
        return product("acme/server", "Server", models=[model("1"), model("2", publisher=publisher)])

    def test_another_publisher_passes(self):
        self.assertEqual(self.errors(self.server("bolt")), [])

    def test_a_publisher_without_a_file(self):
        self.one("has no file publishers/cog.yaml", "TE1", self.server("cog"))

    def test_the_publisher_of_the_product(self):
        self.one("is the publisher of the product", "TP5", self.server("acme"))


class AddressTest(Case):
    """A part is designated in two ways: by its address and by an earlier key. Each gives the product and the part."""

    def setUp(self):
        super().setUp()
        self.index = models.Index([OTHER, SERVER])

    def test_the_address_gives_the_product_and_the_part(self):
        self.assertEqual(models.part_address("acme/server", "Message Hub"), "acme/server#message-hub")
        self.assertEqual(self.index.find("acme/server#message-hub"), [models.Hit("acme/server", part="Message Hub")])

    def test_the_brand_in_the_name_is_no_part_of_the_address(self):
        """The product part of the key stays: a part has the same key part at every product that holds it."""
        for key, name, address in (("sap/netweaver", "SAP Kernel", "sap/netweaver#kernel"),
                                   ("apache/camel", "Apache Camel AWS2 SNS", "apache/camel#camel-aws2-sns")):
            with self.subTest(name=name):
                self.assertEqual(models.part_address(key, name), address)
        index = models.Index([product("acme/server", "Server", parts=[part("Acme Kernel")])])
        self.assertEqual(index.find("acme/server#kernel"), [models.Hit("acme/server", part="Acme Kernel")])
        self.assertEqual(index.find("acme/server#acme-kernel"), [])

    def test_an_earlier_key_gives_the_product_and_the_part(self):
        self.assertEqual(self.index.find("acme/server-message-hub"), [models.Hit("acme/server", part="Message Hub")])

    def test_a_part_at_more_products_gives_them_all(self):
        index = models.Index([dict(OTHER, parts=SERVER["parts"]), SERVER])
        for name, order in (("acme/server#message-hub", ["acme/server", "acme/gateway"]),
                            ("acme/gateway#message-hub", ["acme/gateway", "acme/server"]),
                            ("acme/server-message-hub", ["acme/gateway", "acme/server"])):
            with self.subTest(name=name):
                self.assertEqual([h.product for h in index.find(name)], order)

    def test_what_is_not_there(self):
        for name in ("acme/server#none", "acme/gateway#message-hub", "acme/none#message-hub", "acme/none"):
            with self.subTest(name=name):
                self.assertEqual(self.index.find(name), [])

    def test_a_key_still_gives_the_product(self):
        self.assertEqual(self.index.find("acme/server"), [models.Hit("acme/server")])

    def test_the_command_prints_the_product_and_the_part(self):
        self.products(SERVER, dict(OTHER, parts=SERVER["parts"]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            models.main(["models.py", "resolve", "acme/server#message-hub", "acme/none", "--root", str(self.root)])
        self.assertEqual(out.getvalue(), "acme/server#message-hub: acme/server part 'Message Hub'; acme/gateway part 'Message Hub'\n"
                                         "acme/none: not in TAXNMY\n")


class ConvertTest(Case):
    PLAN = {"acme/server": ["acme/server-lite", "acme/server-pro"]}
    LITE, PRO = product("acme/server-lite", "Server Lite"), product("acme/server-pro", "Server Pro")

    def test_the_children_of_a_product_that_becomes_a_model_get_the_new_key(self):
        self.products(SERVER, self.LITE, self.PRO, dict(OTHER, parent=parent("acme/server-lite")))
        models.convert(self.root, self.PLAN)
        self.assertEqual(self.read("acme/gateway")["parent"]["key"], "acme/server-lite")  # dry
        models.convert(self.root, self.PLAN, write=True)
        self.assertEqual(self.read("acme/gateway")["parent"], parent("acme/server"))
        self.assertEqual(self.read("acme/server")["parts"], SERVER["parts"])
        self.assertEqual(self.errors(), [])

    def test_a_child_that_is_itself_converted_into(self):
        """The product that gets models has a parent that becomes a model of another product in the same plan."""
        self.products(SERVER, self.LITE, self.PRO, dict(OTHER, parent=parent("acme/server-lite")),
                      product("acme/gateway-a", "Gateway A"), product("acme/gateway-b", "Gateway B"))
        plan = {"acme/gateway": ["acme/gateway-a", "acme/gateway-b"], **self.PLAN}
        models.convert(self.root, plan, write=True)
        after = self.read("acme/gateway")
        self.assertEqual((after["parent"]["key"], len(after["models"])), ("acme/server", 2))
        self.assertEqual(self.errors(), [])

    def test_a_parent_that_becomes_a_model_of_its_child_is_refused(self):
        self.products(dict(SERVER, parent=parent("acme/server-lite")), self.LITE, self.PRO)
        with self.assertRaises(models.ConvertError):
            models.convert(self.root, self.PLAN, write=True)
        self.assertTrue((self.root / "products/acme/server-lite.yaml").is_file())

    def test_a_loose_file_with_parts_or_a_parent_is_refused(self):
        for field, value in (("parts", [part("Radio")]), ("parent", parent("acme/gateway"))):
            with self.subTest(field=field):
                self.products(SERVER, OTHER, dict(self.LITE, **{field: value}), self.PRO)
                with self.assertRaises(models.ConvertError):
                    models.convert(self.root, self.PLAN)

    def test_the_pages_per_alias_go_with_the_file(self):
        lite = dict(self.LITE, aliases=["acme/lite"], alias_sources=[page("acme/lite")])
        self.products(SERVER, lite, self.PRO)
        models.convert(self.root, self.PLAN, write=True)
        self.assertEqual(self.read("acme/server")["models"][0]["alias_sources"], [page("acme/lite")])
        self.assertEqual(self.errors(), [])

    def test_a_variant_takes_its_pages_and_the_children_with_it(self):
        ultra = dict(product("acme/server-ultra", "Server Ultra", aliases=["acme/ultra"], alias_sources=[page("acme/ultra")]),
                     source=PAGE + "ultra")
        self.products(SERVER, dict(self.LITE, second_source=PAGE + "second"), self.PRO, ultra)
        models.convert(self.root, {"acme/server": [*self.PLAN["acme/server"], "acme/server-ultra"]}, write=True)
        self.products(dict(OTHER, parent=parent("acme/server-ultra")))  # an earlier key of the model
        rows = models.variants(self.root, [("acme/server-ultra", "acme/server", "Server Lite", "acme/server")], write=True)
        self.assertEqual(rows[0]["pages_at_alias"], 1)
        self.assertEqual(self.read("acme/server")["models"][0]["alias_sources"],
                         [page("acme/ultra"), page("acme/server-ultra", PAGE + "ultra")])
        self.assertEqual(self.read("acme/gateway")["parent"]["key"], "acme/server")
        self.assertEqual(self.read("acme/server")["parts"], SERVER["parts"])
        self.assertEqual(self.errors(), [])


class FillToolsTest(Case):
    """Every fill tool finds an earlier key of a part at its product. Each test guards the lookup of one tool."""

    OLD, NAME = "acme/server-message-hub", "Server Message Hub"
    PART = part("Message Hub", OLD)
    KEYS = ["acme/message-hub", OLD]

    def setUp(self):
        super().setUp()
        self.products(dict(SERVER, parts=[self.PART]))

    def test_csaf_and_lvfs(self):
        self.assertEqual(csaf.Tax(self.root).has(self.OLD, self.NAME, []), "acme/server")

    def test_endoflife(self):
        self.assertEqual(endoflife.Tax(self.root, [endoflife.PAGE]).has(self.OLD, self.NAME, "acme"), "acme/server")

    def test_ev(self):
        self.assertEqual(ev.Tax(self.root).keys.get(self.OLD), "acme/server")

    def test_homebrew(self):
        self.assertEqual(homebrew.Known(self.root).owner_of.get(self.OLD), "acme/server")

    def test_cveround(self):
        self.assertEqual(cveround.Data(self.root).keys.get(self.OLD), "acme/server")

    def test_importer(self):
        self.assertEqual(importer.existing_index(self.root)["acme"].get(self.OLD.split("/")[1]), "acme/server")

    def test_group(self):
        self.assertIn(self.OLD, group.existing_products(self.root, "acme")[0]["aliases"])

    def test_winget(self):
        p = winget.Package(id="Acme.Hub", folder="manifests/a/Acme/Hub", version="1.0",
                           publisher="Acme", name=self.NAME)
        winget.plan([p], self.root)
        self.assertEqual((p.outcome, p.product), ("in-tax", "acme/server"), p.reason)

    def test_the_check_of_all_fill_tools_counts_a_part(self):
        self.assertEqual([k[0] for k in models.earlier_keys(self.root)], self.KEYS)
        self.assertEqual({k: v for k, v in models.fills(self.root).items() if v}, {})

    def test_the_importer_does_not_write_a_key_of_a_part_as_an_alias(self):
        self.assertEqual(importer.files_of([], {}, {"acme/server": [self.OLD]}, self.root), {})


class FillToolsNameTest(FillToolsTest):
    """The same for a part without an earlier key: every fill tool finds it on its name as a key."""

    OLD, NAME = "acme/message-hub", "Message Hub"
    PART = part("Message Hub")
    KEYS = [OLD]


class RefereeTest(Case):
    def test_a_key_that_moves_to_a_part_of_its_product_is_not_taken_out(self):
        old = dict(SERVER, parts=[part("Message Hub")], aliases=["acme/server-message-hub", "acme/srv"])
        self.assertEqual(guard.taken_out(old, dict(SERVER, aliases=["acme/srv"])), [])
        self.assertEqual(guard.taken_out(old, SERVER), ["the alias 'acme/srv' is taken out"])

    def test_an_earlier_key_of_a_part_stays(self):
        self.assertEqual(guard.taken_out(SERVER, dict(SERVER, parts=[])), ["the alias 'acme/server-message-hub' is taken out"])

    def test_the_new_sources_are_read(self):
        data = product("acme/server", "Server", aliases=["acme/x"], parts=[dict(part("Hub"), source=PAGE + "1")],
                       parent=dict(parent("acme/gateway"), source=PAGE + "2"), alias_sources=[page("acme/x", PAGE + "3")],
                       models=[model("1", "acme/x", alias_sources=[page("acme/x", PAGE + "4")]), model("2")])
        urls = referee.urls_of({"products/acme/server.yaml": models.dump(data)})
        self.assertLessEqual({PAGE + n for n in "1234"}, set(urls))


if __name__ == "__main__":
    unittest.main()
