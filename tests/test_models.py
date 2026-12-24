"""The models of a product (TAX-102, TP3): the schema, the lint, the way a model is designated, a conversion
that loses nothing, the fill tools that find an earlier key of a model, and the known cases in the data."""

import copy
import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import cveround  # noqa: E402
import csaf  # noqa: E402
import endoflife  # noqa: E402
import ev  # noqa: E402
import group  # noqa: E402
import homebrew  # noqa: E402
import importer  # noqa: E402
import lint  # noqa: E402
import models  # noqa: E402
import winget  # noqa: E402

PUBLISHER = {"key": "mozilla", "name": "Mozilla", "source": "https://www.mozilla.org/", "aliases": []}

PRODUCT = {
    "key": "mozilla/firefox", "publisher": "mozilla", "name": "Firefox", "kind": "software",
    "source": "https://www.mozilla.org/en-US/firefox/",
    "versions": {"source": "https://www.mozilla.org/en-US/firefox/releases/"},
    "identifiers": [{"cpe": "cpe:2.3:a:mozilla:firefox", "source": "https://nvd.nist.gov/products/cpe"}],
    "aliases": [],
}

ANDROID = {
    "key": "mozilla/firefox-for-android", "publisher": "mozilla", "name": "Firefox for Android", "kind": "software",
    "source": "https://www.mozilla.org/en-US/firefox/android/",
    "versions": {"source": "https://www.mozilla.org/en-US/firefox/android/releases/"},
    "identifiers": [{"purl": "pkg:generic/firefox-android", "source": "https://www.mozilla.org/en-US/firefox/android/"}],
    "aliases": ["mozilla/mozilla-firefox-for-android"],
}

IOS = {
    "key": "mozilla/firefox-for-ios", "publisher": "mozilla", "name": "Firefox for iOS", "kind": "software",
    "source": "https://www.mozilla.org/en-US/firefox/ios/",
    "versions": {"source": "https://www.mozilla.org/en-US/firefox/ios/releases/"},
    "aliases": [],
}


def converted() -> dict:
    return models.merge(copy.deepcopy(PRODUCT), [copy.deepcopy(ANDROID), copy.deepcopy(IOS)])


class Root:
    """A data root in a temporary folder."""

    def __init__(self, case: unittest.TestCase):
        self.path = Path(tempfile.mkdtemp())
        case.addCleanup(shutil.rmtree, self.path)
        self.put("publishers/mozilla.yaml", PUBLISHER)

    def put(self, rel: str, data: dict) -> None:
        path = self.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(models.dump(data), encoding="utf-8")


class SchemaAndLintTest(unittest.TestCase):
    """Criterion 1 and 2: what the lint refuses. Each test breaks one guard."""

    def errors(self, product: dict, *others: dict) -> list:
        root = Root(self)
        root.put(f"products/{product['key']}.yaml", product)
        for other in others:
            root.put(f"products/{other['key']}.yaml", other)
        return [f for f in lint.lint(root.path, REPO / "schema") if f.level == "error"]

    def test_a_product_with_models_passes(self):
        self.assertEqual(self.errors(converted()), [])

    def test_a_product_without_models_passes_unchanged(self):
        self.assertEqual(self.errors(copy.deepcopy(PRODUCT)), [])

    def test_one_model_is_refused(self):
        data = converted()
        data["models"] = data["models"][:1]
        self.assertTrue(any("models" in f.message for f in self.errors(data)))

    def test_a_model_without_a_versions_source(self):
        data = converted()
        del data["models"][0]["versions"]
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TE1"], found)
        self.assertIn("versions", found[0].message)

    def test_a_model_with_a_wrong_versions_form(self):
        data = converted()
        data["models"][0]["versions"] = {"page": "https://www.mozilla.org/"}
        found = self.errors(data)
        self.assertIn("its own versions source", " ".join(f.message for f in found))

    def test_a_model_with_regions(self):
        data = converted()
        data["models"][0]["versions"]["regions"] = [{"name": "EU", "source": "https://www.mozilla.org/"}]
        found = self.errors(data)
        self.assertEqual(len(found), 1, found)
        self.assertIn("a model has no regions", found[0].message)

    def test_a_code_at_the_product_and_at_a_model(self):
        data = converted()
        data["models"][0]["identifiers"].append(dict(PRODUCT["identifiers"][0]))
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TK4"], found)
        self.assertIn("within one product a code stands once", found[0].message)

    def test_a_code_at_two_models(self):
        data = converted()
        data["models"][1]["identifiers"] = [dict(ANDROID["identifiers"][0], source="https://www.mozilla.org/ios")]
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TK4"], found)

    def test_a_code_twice_at_one_model(self):
        data = converted()
        data["models"][0]["identifiers"].append(dict(ANDROID["identifiers"][0], source="https://www.mozilla.org/ios"))
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TK4"], found)
        self.assertIn("twice", found[0].message)

    def test_a_code_twice_at_the_product_with_models(self):
        data = converted()
        data["identifiers"].append(dict(PRODUCT["identifiers"][0], source="https://www.mozilla.org/"))
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TK4"], found)

    def test_a_code_written_otherwise_at_two_models(self):
        data = converted()
        data["models"][1]["identifiers"] = [{"purl": "pkg:generic/Firefox-Android", "source": "https://www.mozilla.org/"}]
        self.assertEqual([f.rule for f in self.errors(data)], ["TK4"])

    def test_two_models_with_one_address(self):
        """The names are compared by the address they give: case, the brand and the product name in front do not count."""
        for name in ("Firefox for Android", "FIREFOX for android", "Mozilla Firefox for Android", "for Android"):
            with self.subTest(name=name):
                data = converted()
                data["models"][1]["name"] = name
                found = self.errors(data)
                self.assertEqual([f.rule for f in found], ["TP3"], found)
                self.assertIn("(mozilla/firefox/for-android); two models of one product", found[0].message)

    def test_a_model_without_a_name(self):
        data = converted()
        del data["models"][0]["name"]
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TE1"], found)
        self.assertIn("name", found[0].message)

    def test_the_removed_field_mark_is_refused(self):
        data = converted()
        data["models"][0]["mark"] = "Android"
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TE1"], found)
        self.assertIn("mark", found[0].message)

    def test_an_alias_of_a_model_that_the_product_does_not_carry(self):
        data = converted()
        data["aliases"].remove("mozilla/firefox-for-android")
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TK3"], found)
        self.assertIn("no alias of the product", found[0].message)

    def test_an_alias_that_points_to_two_models(self):
        data = converted()
        data["models"][1]["aliases"].append("mozilla/firefox-for-android")
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TK3"], found)
        self.assertIn("points to one model", found[0].message)

    def test_a_key_that_is_a_product_and_an_alias_of_a_model(self):
        found = self.errors(converted(), copy.deepcopy(ANDROID))
        self.assertTrue(found)
        self.assertEqual({f.rule for f in found}, {"TK3"}, found)

    def test_a_model_of_software_without_a_source(self):
        data = converted()
        del data["models"][0]["source"]
        found = self.errors(data)
        self.assertEqual([f.rule for f in found], ["TE1"], found)
        self.assertIn("has no `source`", found[0].message)

    def test_a_model_of_a_device_may_go_without_a_source(self):
        data = converted()
        data["kind"] = "device"
        for m in data["models"]:
            m.pop("source")
        data["identifiers"] = []
        data["models"][0]["identifiers"] = []
        self.assertEqual(self.errors(data), [])

    def test_a_name_without_letters_or_digits(self):
        data = converted()
        data["models"][0]["name"] = "--"
        self.assertEqual([f.rule for f in self.errors(data)], ["TK2"])

    def test_the_same_identifier_on_a_model_and_another_product_is_a_signal(self):
        root = Root(self)
        root.put("products/mozilla/firefox.yaml", converted())
        other = copy.deepcopy(IOS)
        other.update(key="mozilla/focus", name="Focus", identifiers=ANDROID["identifiers"])
        root.put("products/mozilla/focus.yaml", other)
        found = [f for f in lint.lint(root.path, REPO / "schema") if f.rule == "TK4"]
        self.assertTrue(any(f.file == "products/mozilla/firefox.yaml" for f in found), found)

    def test_the_key_of_the_product_as_an_alias_is_refused(self):
        product = converted()
        product["aliases"].append(product["key"])
        self.assertEqual(len([f for f in self.errors(product) if "is the key of this product" in f.message]), 1)
        product = converted()
        product["models"][1]["aliases"] = [product["key"]]
        self.assertEqual(len([f for f in self.errors(product) if "is the key of the product" in f.message]), 1)


class AddressTest(unittest.TestCase):
    """Criterion 3: one way to designate a model, and an earlier key of a model leads to product and model."""

    def setUp(self):
        self.index = models.Index([converted()])

    def test_the_address_of_a_model(self):
        """The brand at the start of the name falls away, and then the product part of the key where a dash follows it."""
        for key, name, address in (
                ("apple/iphone", "iPhone 16 Pro", "apple/iphone/16-pro"),
                ("samsung/galaxy-s", "Galaxy S20 FE", "samsung/galaxy-s/galaxy-s20-fe"),  # galaxy-s, but no dash after it
                ("mozilla/firefox", "Firefox for Android", "mozilla/firefox/for-android"),
                ("mozilla/firefox", "Mozilla Firefox ESR", "mozilla/firefox/esr"),
                ("mozilla/firefox", "Firefox", "mozilla/firefox/firefox"),  # nothing else is left
                ("motorola/edge", "Edge+ (2023)", "motorola/edge/plus-2023"),
                ("ulefone/s", "Ulefone_S1", "ulefone/s/s1")):
            with self.subTest(name=name):
                self.assertEqual(models.address(key, name), address)
        self.assertEqual(models.address("apple/ipad", "iPad (10th generation)", "18.1"), "apple/ipad/10th-generation@18.1")

    def test_an_earlier_key_of_a_model_leads_to_the_product_and_the_model(self):
        for name in ("mozilla/firefox-for-android", "mozilla/mozilla-firefox-for-android"):
            self.assertEqual(self.index.resolve(name), models.Hit("mozilla/firefox", "Firefox for Android"))

    def test_the_address_leads_to_the_model(self):
        self.assertEqual(self.index.resolve("mozilla/firefox/for-ios@130.0"), models.Hit("mozilla/firefox", "Firefox for iOS", "130.0"))

    def test_the_key_leads_to_the_product(self):
        self.assertEqual(self.index.resolve("mozilla/firefox"), models.Hit("mozilla/firefox"))

    def test_a_model_that_is_not_there(self):
        self.assertIsNone(self.index.resolve("mozilla/firefox/linux"))
        self.assertIsNone(self.index.resolve("mozilla/thunderbird/esr"))


class ConvertTest(unittest.TestCase):
    """Criterion 4: a conversion loses no identifier, alias or source."""

    def test_nothing_is_lost(self):
        after = converted()
        self.assertEqual(models.lost([PRODUCT, ANDROID, IOS], after),
                         {"identifiers": 0, "aliases": 0, "sources": 0})
        self.assertEqual(after["identifiers"], PRODUCT["identifiers"])  # the product's own stay at the product
        self.assertEqual(after["models"][0]["identifiers"], ANDROID["identifiers"])  # one model's at the model

    def test_a_lost_identifier_is_counted(self):
        after = converted()
        after["models"][0]["identifiers"] = []
        self.assertEqual(models.lost([PRODUCT, ANDROID, IOS], after)["identifiers"], 1)

    def test_another_publisher_is_refused(self):
        other = dict(copy.deepcopy(IOS), publisher="other")
        with self.assertRaises(models.ConvertError):
            models.merge(copy.deepcopy(PRODUCT), [copy.deepcopy(ANDROID), other])

    def phones(self) -> tuple[dict, dict, dict]:
        """A product of the brand focus that mozilla publishes, and two loose files of that brand."""
        product = dict(copy.deepcopy(PRODUCT), key="focus/phone", brand="focus", name="Phone")
        a = dict(copy.deepcopy(ANDROID), key="focus/phone-a", brand="focus", name="Phone A")
        return product, a, dict(copy.deepcopy(IOS), key="focus/phone-b", brand="focus", name="Phone B")

    def test_another_publisher_goes_along_only_when_the_plan_names_it(self):
        product, a, b = self.phones()
        b["publisher"] = "carrier"
        with self.assertRaisesRegex(models.ConvertError, "focus/phone-b: publisher 'carrier'"):
            models.merge(product, [a, b])
        with self.assertRaisesRegex(models.ConvertError, "focus/phone-b: publisher 'carrier'"):
            models.merge(product, [a, b], {"focus/phone-a": "mozilla"})  # the plan names it for another file
        for named, field in (("maker", "maker"), ("carrier", "carrier"), ("mozilla", None), ("focus", None)):
            with self.subTest(named=named):
                after = models.merge(product, [a, b], {"focus/phone-b": named})
                self.assertEqual([m.get("publisher") for m in after["models"]], [None, field])
                self.assertEqual(after["publisher"], "mozilla")

    def test_a_publisher_in_the_plan_counts_also_when_the_files_agree(self):
        product, a, b = self.phones()
        after = models.merge(product, [a, b], {"focus/phone-b": "maker"})
        self.assertEqual([m.get("publisher") for m in after["models"]], [None, "maker"])

    def test_another_brand_or_kind_is_refused_also_with_a_publisher_in_the_plan(self):
        for field, value in (("brand", "other"), ("brand", None), ("kind", "device")):
            with self.subTest(field=field, value=value):
                product, a, b = self.phones()
                b[field] = value
                with self.assertRaisesRegex(models.ConvertError, f"focus/phone-b: {field} "):
                    models.merge(product, [a, b], {"focus/phone-b": "mozilla"})

    def test_a_brand_that_is_the_publisher_needs_no_field_brand(self):
        """A loose file that its own brand publishes is of the same brand as a product that carries `brand`."""
        product, a, b = self.phones()
        b["publisher"] = "focus"
        del b["brand"]
        after = models.merge(product, [a, b], {"focus/phone-b": "focus"})
        self.assertEqual([m.get("publisher") for m in after["models"]], [None, None])

    def test_the_column_publisher_of_a_plan(self):
        root = Root(self)
        root.put("publishers/maker.yaml", dict(PUBLISHER, key="maker", name="Maker"))
        ios = dict(copy.deepcopy(IOS), brand="mozilla", publisher="other")
        for d in (PRODUCT, ANDROID, ios):
            root.put(f"products/{d['key']}.yaml", d)
        plan = root.path / "plan.csv"
        plan.write_text("key;product;publisher\nmozilla/firefox-for-android;mozilla/firefox;\n"
                        "mozilla/firefox-for-ios;mozilla/firefox; maker \n", encoding="utf-8")
        self.assertEqual(models.read_publishers(plan), {"mozilla/firefox-for-ios": "maker"})
        self.assertEqual(models.main(["models.py", "convert", str(plan), "--write", "--root", str(root.path)]), 0)
        after = yaml.safe_load((root.path / "products/mozilla/firefox.yaml").read_text(encoding="utf-8"))
        self.assertEqual([m.get("publisher") for m in after["models"]], [None, "maker"])
        self.assertEqual([f for f in lint.lint(root.path, REPO / "schema") if f.level == "error"], [])
        plan.write_text("key;product\na/b;a/c\n", encoding="utf-8")
        self.assertEqual(models.read_publishers(plan), {})  # a plan without the column

    def test_one_model_is_refused(self):
        with self.assertRaises(models.ConvertError):
            models.merge(copy.deepcopy(PRODUCT), [copy.deepcopy(ANDROID)])

    def test_a_name_that_gives_the_address_of_another_model_is_refused(self):
        with self.assertRaises(models.ConvertError):
            models.merge(converted(), [dict(copy.deepcopy(IOS), key="mozilla/ios", name="Mozilla Firefox for iOS")])

    def test_dry_writes_nothing_and_write_removes_the_loose_files(self):
        root = Root(self)
        for d in (PRODUCT, ANDROID, IOS):
            root.put(f"products/{d['key']}.yaml", d)
        plan = {"mozilla/firefox": ["mozilla/firefox-for-android", "mozilla/firefox-for-ios"]}
        before = sorted(p.name for p in (root.path / "products/mozilla").iterdir())
        rows = models.convert(root.path, plan)
        self.assertEqual(rows[0]["models"], 2)
        self.assertEqual(sorted(p.name for p in (root.path / "products/mozilla").iterdir()), before)
        models.convert(root.path, plan, write=True)
        self.assertEqual([p.name for p in (root.path / "products/mozilla").iterdir()], ["firefox.yaml"])
        self.assertEqual([f for f in lint.lint(root.path, REPO / "schema") if f.level == "error"], [])


class VariantTest(unittest.TestCase):
    """A model that is a variant of another model becomes an alias of that model and loses no key or code."""

    def three(self) -> dict:
        beta = dict(copy.deepcopy(IOS), key="mozilla/firefox-beta", name="Firefox Beta", aliases=[],
                    identifiers=[{"purl": "pkg:generic/firefox-beta", "source": "https://www.mozilla.org/"}])
        after = models.merge(copy.deepcopy(PRODUCT), [copy.deepcopy(ANDROID), copy.deepcopy(IOS), beta])
        return {after["key"]: after}

    def test_the_keys_and_codes_go_to_the_basis(self):
        products = self.three()
        models.make_variant(products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")
        data = products["mozilla/firefox"]
        self.assertEqual([m["name"] for m in data["models"]], ["Firefox for Android", "Firefox for iOS"])
        ios = data["models"][1]
        self.assertIn("mozilla/firefox-beta", ios["aliases"])
        self.assertIn("mozilla/firefox-beta", data["aliases"])
        self.assertEqual(ios["identifiers"][0]["purl"], "pkg:generic/firefox-beta")
        self.assertEqual(models.Index([data]).resolve("mozilla/firefox-beta"), models.Hit("mozilla/firefox", "Firefox for iOS"))

    def test_a_page_without_a_free_field_is_reported(self):
        products = self.three()
        products["mozilla/firefox"]["models"][1]["second_source"] = "https://example.org/"
        left = models.make_variant(products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")
        self.assertEqual(left["pages"], [])  # the page of Beta is that of iOS
        products = self.three()
        products["mozilla/firefox"]["models"][2]["source"] = "https://example.org/beta/"
        products["mozilla/firefox"]["models"][1]["second_source"] = "https://example.org/"
        left = models.make_variant(products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")
        self.assertEqual(left["pages"], ["https://example.org/beta/"])
        self.assertEqual(products["mozilla/firefox"]["models"][1]["alias_sources"],
                         [{"alias": "mozilla/firefox-beta", "source": "https://example.org/beta/"}])
        products = self.three()
        products["mozilla/firefox"]["models"][2]["source"] = "https://example.org/beta/"
        left = models.make_variant(products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")
        self.assertEqual((left["pages"], products["mozilla/firefox"]["models"][1]["second_source"]),
                         ([], "https://example.org/beta/"))

    def test_another_lifecycle_is_reported(self):
        products = self.three()
        products["mozilla/firefox"]["models"][2]["archived"] = {"source": "https://example.org/"}
        left = models.make_variant(products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")
        self.assertEqual(left["lifecycle"], {"archived": {"source": "https://example.org/"}})
        self.assertIsNone(models.make_variant(self.three(), "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")["lifecycle"])

    def test_another_publisher_than_the_basis_is_refused(self):
        for at_variant, at_basis, right in (("maker", None, False), (None, "maker", False), ("maker", "other", False),
                                            ("maker", "maker", True), (None, None, True)):
            with self.subTest(variant=at_variant, basis=at_basis):
                products = self.three()
                _, ios, beta = products["mozilla/firefox"]["models"]
                beta.update({"publisher": at_variant} if at_variant else {})
                ios.update({"publisher": at_basis} if at_basis else {})
                before = copy.deepcopy(products)
                args = (products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS")
                if right:
                    models.make_variant(*args)
                    self.assertEqual(len(products["mozilla/firefox"]["models"]), 2)
                else:
                    with self.assertRaisesRegex(models.ConvertError, "mozilla/firefox-beta: publisher "):
                        models.make_variant(*args)
                    self.assertEqual(products, before)

    def test_one_model_left_is_refused(self):
        products = {"mozilla/firefox": converted()}
        with self.assertRaises(models.ConvertError):
            models.make_variant(products, "mozilla/firefox-for-ios", "mozilla/firefox", "Firefox for Android")

    def test_an_unknown_key_or_basis_is_refused(self):
        with self.assertRaises(models.ConvertError):
            models.make_variant(self.three(), "mozilla/none", "mozilla/firefox", "Firefox for iOS")
        with self.assertRaises(models.ConvertError):
            models.make_variant(self.three(), "mozilla/firefox-beta", "mozilla/firefox", "None")

    def test_to_another_product_the_alias_moves(self):
        products = self.three()
        other = dict(copy.deepcopy(converted()), key="mozilla/thunderbird", aliases=[])
        for m in other["models"]:
            m["aliases"] = []
        products[other["key"]] = other
        models.make_variant(products, "mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS", "mozilla/thunderbird")
        self.assertNotIn("mozilla/firefox-beta", products["mozilla/firefox"]["aliases"])
        self.assertIn("mozilla/firefox-beta", products["mozilla/thunderbird"]["aliases"])
        self.assertIn("mozilla/firefox-beta", products["mozilla/thunderbird"]["models"][1]["aliases"])

    def test_the_plan_writes_a_valid_product(self):
        root = Root(self)
        root.put("products/mozilla/firefox.yaml", self.three()["mozilla/firefox"])
        plan = [("mozilla/firefox-beta", "mozilla/firefox", "Firefox for iOS", "mozilla/firefox")]
        rows = models.variants(root.path, plan, write=True)
        self.assertEqual(rows[0]["pages_at_alias"], 0)
        self.assertEqual([f for f in lint.lint(root.path, REPO / "schema") if f.level == "error"], [])


class NewProductTest(unittest.TestCase):
    """A conversion that makes the product, and a code that two models share."""

    def setUp(self):
        self.a = dict(copy.deepcopy(ANDROID), kind="device", identifiers=[{"cpe": "cpe:2.3:h:mozilla:phone", "source": "https://a.example.org/"}])
        self.b = dict(copy.deepcopy(IOS), kind="device", identifiers=[{"cpe": "cpe:2.3:h:mozilla:phone", "source": "https://b.example.org/"}])

    def test_a_new_product_takes_the_sources_of_its_models(self):
        product = models.new_product("mozilla/phone", "Phone", [self.a, self.b, dict(self.b, key="mozilla/x")])
        self.assertEqual(product["source"], IOS["source"])  # the most used first
        self.assertEqual(product["second_source"], ANDROID["source"])
        self.assertEqual(product["versions"], IOS["versions"])
        self.assertEqual((product["kind"], product["publisher"], product["name"]), ("device", "mozilla", "Phone"))

    def test_a_code_at_two_models_goes_to_the_product_once(self):
        after = models.merge(models.new_product("mozilla/phone", "Phone", [self.a, self.b]),
                             [self.a, self.b])
        self.assertEqual(after["identifiers"], [self.a["identifiers"][0]])
        self.assertTrue(all("identifiers" not in m for m in after["models"]))
        self.assertEqual(models.lost([self.a, self.b], after)["identifiers"], 0)

    def test_a_code_the_product_carries_leaves_the_model(self):
        product = copy.deepcopy(PRODUCT)
        android = dict(copy.deepcopy(ANDROID), identifiers=[dict(PRODUCT["identifiers"][0], source="https://x.example.org/")])
        after = models.merge(product, [android, copy.deepcopy(IOS)])
        self.assertEqual(after["identifiers"], PRODUCT["identifiers"])
        self.assertNotIn("identifiers", after["models"][0])

    def test_convert_makes_the_product_from_the_plan(self):
        root = Root(self)
        for d in (self.a, self.b):
            root.put(f"products/{d['key']}.yaml", d)
        plan = root.path / "plan.csv"
        plan.write_text("key;product_key;product_name\nmozilla/firefox-for-android;mozilla/phone;Phone\n"
                        "mozilla/firefox-for-ios;mozilla/phone;Phone\n", encoding="utf-8")
        rows = models.convert(root.path, models.read_plan(plan), True, models.read_names(plan))
        self.assertEqual((rows[0]["new"], rows[0]["models"]), (1, 2))
        self.assertEqual([p.name for p in (root.path / "products/mozilla").iterdir()], ["phone.yaml"])
        self.assertEqual([f for f in lint.lint(root.path, REPO / "schema") if f.level == "error"], [])
        self.assertEqual({k: v for k, v in models.fills(root.path).items() if v}, {})


class FillToolsTest(unittest.TestCase):
    """Criterion 5: a fill round finds an earlier key of a model at its product, so it does not write that key
    again as a product of its own. The guard is that the key stands in the product's `aliases` (the lint
    refuses a model alias that does not); `broken` takes it out, and every fill tool then misses it."""

    OLD = "mozilla/firefox-for-android"
    broken = False

    def setUp(self):
        self.root = Root(self)
        data = converted()
        if self.broken:
            data["aliases"].remove(self.OLD)
        self.root.put("products/mozilla/firefox.yaml", data)

    def test_csaf_and_lvfs(self):
        self.assertEqual(csaf.Tax(self.root.path).has(self.OLD, "Firefox for Android", []), "mozilla/firefox")

    def test_endoflife(self):
        tax = endoflife.Tax(self.root.path, [endoflife.PAGE])
        self.assertEqual(tax.has(self.OLD, "Firefox for Android", "mozilla"), "mozilla/firefox")

    def test_ev(self):
        self.assertEqual(ev.Tax(self.root.path).keys.get(self.OLD), "mozilla/firefox")

    def test_homebrew(self):
        self.assertEqual(homebrew.Known(self.root.path).owner_of.get(self.OLD), "mozilla/firefox")

    def test_cveround(self):
        self.assertEqual(cveround.Data(self.root.path).keys.get(self.OLD), "mozilla/firefox")

    def test_importer(self):
        self.assertEqual(importer.existing_index(self.root.path)["mozilla"].get("firefox-for-android"),
                         "mozilla/firefox")

    def test_group(self):
        found = group.existing_products(self.root.path, "mozilla")
        self.assertIn(self.OLD, found[0]["aliases"])

    def test_winget(self):
        p = winget.Package(id="Mozilla.FirefoxForAndroid", folder="manifests/m/Mozilla/FirefoxForAndroid",
                           version="1.0", publisher="Mozilla", name="Firefox for Android")
        winget.plan([p], self.root.path)
        self.assertEqual((p.outcome, p.product), ("in-tax", "mozilla/firefox"), p.reason)

    def test_group_in_the_folder_of_a_brand(self):
        """A product of the publisher in the folder of one of its brands is among its products, with its aliases."""
        data = converted()
        data.update(key="focus/firefox", brand="focus", aliases=[*data["aliases"], "focus/fenix"])
        self.root.put("publishers/focus.yaml", dict(PUBLISHER, key="focus", name="Focus"))
        self.root.put("products/focus/firefox.yaml", data)
        found = {e["key"]: e["aliases"] for e in group.existing_products(self.root.path, "mozilla")}
        self.assertIn("focus/fenix", found.get("focus/firefox", []))

    def test_winget_looks_up_the_whole_name_first(self):
        """An earlier key with a year in it is found as it is, before the year is taken off the name."""
        data = converted()
        data["models"][0]["aliases"].append("mozilla/fenix-2019")
        data["aliases"].append("mozilla/fenix-2019")
        self.root.put("products/mozilla/firefox.yaml", data)
        p = winget.Package(id="mozilla.fenix-2019", folder="manifests/m/mozilla/fenix-2019", version="1",
                           publisher="mozilla", name="fenix-2019")
        winget.plan([p], self.root.path)
        self.assertEqual((p.outcome, p.product), ("in-tax", "mozilla/firefox"), p.reason)

    def test_the_check_of_all_fill_tools(self):
        """`models.py fills` looks up every earlier key, also of a model whose name gives another key; with the
        alias gone, winget too misses it."""
        data = converted()
        data["models"][0]["name"] = "Fenix"
        self.root.put("products/mozilla/firefox.yaml", data)
        found = models.fills(self.root.path)
        self.assertEqual({k: v for k, v in found.items() if v}, {})
        data["aliases"].remove(self.OLD)
        self.root.put("products/mozilla/firefox.yaml", data)
        self.assertIn(self.OLD, models.fills(self.root.path)["winget"])


class KnownCasesTest(unittest.TestCase):
    """Criterion 6: the known cases stand in the data as products with models."""

    CASES = {
        "mozilla/firefox": ["Firefox for Android", "Firefox for iOS", "Firefox ESR"],
        "apple/ipad": ["iPad (1st generation)", "iPad 2", "iPad (3rd generation)", "iPad (4th generation)", "iPad (5th generation)",
                       "iPad (6th generation)", "iPad (7th generation)", "iPad (8th generation)", "iPad (9th generation)",
                       "iPad (10th generation)", "iPad (A16)"],
        "microsoft/windows-server": [f"Windows Server {v}" for v in ("2003", "2008", "2008 R2", "2012", "2012 R2", "2016", "2019",
                                                                     "2022", "2025")],
        "mitsubishi-electric/melsec-iq-f-fx5u": ["FX5U(C)-**M*/** Serial number 179**** and prior",
                                                 "FX5U(C)-**M*/** Serial number 17X**** or later"],
        "mitsubishi-electric/melsec-iq-f-fx5uc": [
            "FX5UC-xMy/z x=32,64,96, y=T, z=D,DSS (Serial number 179**** and prior)",
            "FX5UC-xMy/z x=32,64,96, y=T, z=D,DSS (Serial number 17X**** and later)"],
    }

    @classmethod
    def setUpClass(cls):
        cls.data = {k: yaml.safe_load((REPO / "products" / f"{k}.yaml").read_text(encoding="utf-8")) for k in cls.CASES}
        cls.index = models.Index(list(cls.data.values()))

    def test_the_models(self):
        for key, names in self.CASES.items():
            with self.subTest(key=key):
                self.assertEqual([m["name"] for m in self.data[key]["models"]], names)

    def test_the_earlier_keys_lead_to_product_and_model(self):
        with (REPO / "tests" / "fixtures" / "models" / "known-cases.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(len(rows), 27)
        for row in rows:
            with self.subTest(old=row["key"]):
                self.assertFalse((REPO / "products" / f"{row['key']}.yaml").exists())
                self.assertEqual(self.index.resolve(row["key"]), models.Hit(row["product"], row["name"]))

    def test_the_known_cases_pass_the_lint(self):
        root = Root(self)
        for pub in ("apple", "microsoft", "mitsubishi-electric", "spacelabs"):
            shutil.copy(REPO / "publishers" / f"{pub}.yaml", root.path / "publishers" / f"{pub}.yaml")
        for key, data in self.data.items():
            root.put(f"products/{key}.yaml", data)
        self.assertEqual([f for f in lint.lint(root.path, REPO / "schema") if f.level == "error"], [])


if __name__ == "__main__":
    unittest.main()
