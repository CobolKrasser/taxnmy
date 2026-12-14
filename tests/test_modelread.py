"""The model reading of TAX-102 (tools/modelread.py) and its workflow. No test reaches the API."""

import argparse
import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import modelread  # noqa: E402
import referee  # noqa: E402

QUIET = lambda *a, **k: None  # noqa: E731


def make_products(root: Path, sizes: dict) -> None:
    """A products/ folder with publishers of the given sizes, plus the publishers set apart."""
    sizes = {"apple": 3, "mozilla": 12, "microsoft": 4, "tp-link": 2, "mitsubishi-electric": 3, **sizes}
    stems = {"microsoft": ["windows-server-2016", "windows-server-2019", "word", "xbox"],
             "mitsubishi-electric": ["fx5u-a", "fx5u-b", "q-series"]}
    for pub, n in sizes.items():
        folder = root / "products" / pub
        folder.mkdir(parents=True)
        for i, stem in enumerate(stems.get(pub) or [f"p{j:03d}" for j in range(n)]):
            data = {"key": f"{pub}/{stem}", "publisher": pub, "name": f"{pub} {stem}", "kind": "software",
                    "source": f"https://{pub}.example/{stem}", "aliases": [f"{pub}/old-{stem}"] if i == 0 else [],
                    "identifiers": [{"type": "cpe", "value": "x"}] if i == 1 else []}
            (folder / f"{stem}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")


def write_block(folder: Path, name: str, keys: list) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"blok-{name}.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.writer(h, delimiter=";")
        w.writerow(modelread.BLOCK_HEADER)
        for k in keys:
            w.writerow([k, k.split("/")[1], "device", "example.org", "", ""])


def good_reply(keys: list) -> str:
    return json.dumps({"rows": [{"key": k, "group": 2 if i % 2 else 1, "product": "", "mark": "", "note": ""}
                                for i, k in enumerate(keys)]})


class FakeClient:
    """Stands in for the API: counts and replies from the request, records what was sent."""

    def __init__(self, tokens=12_000, replies=None):
        self.tokens, self.replies, self.counted, self.sent = tokens, replies or {}, [], []

    def count(self, request):
        self.counted.append(request)
        return self.tokens

    def send(self, request):
        self.sent.append(request)
        name = request["messages"][0]["content"].split(":")[0].removeprefix("Block ")
        text = request["messages"][0]["content"].split("<products>\n")[1]
        keys = [line.split(";")[0] for line in text.splitlines()[1:] if line and not line.startswith("</")]
        reply = self.replies.get(name)
        if isinstance(reply, Exception):
            raise reply
        text, stop = reply if reply else (good_reply(keys), "end_turn")
        return modelread.Reply(text=text, stop_reason=stop, usage={"input_tokens": self.tokens, "output_tokens": 9_000})


class NoClient:
    def count(self, request):
        raise AssertionError("counted")

    def send(self, request):
        raise AssertionError("sent")


class BlocksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        make_products(self.tmp, {f"one{i}": 1 for i in range(5)} | {f"few{i}": 3 for i in range(4)}
                      | {"mid": 15, "big": 120})

    def test_the_blocks_are_the_same_every_time(self):
        a = modelread.plan_blocks(modelread.product_files(self.tmp))
        b = modelread.plan_blocks(modelread.product_files(self.tmp))
        self.assertEqual(list(a), [f"{i:02d}" for i in range(1, 11)])
        self.assertEqual(a, b)

    def test_block_05_holds_mozilla_and_07_starts_with_apple(self):
        blocks = modelread.plan_blocks(modelread.product_files(self.tmp))
        self.assertIn("mozilla", {f.parent.name for f in blocks["05"]})
        self.assertEqual([f.parent.name for f in blocks["07"][:3]], ["apple"] * 3)
        self.assertEqual([f.stem for f in blocks["09"]][:2], ["windows-server-2016", "windows-server-2019"])

    def test_a_block_file_has_the_header_and_one_row_per_product(self):
        counts = modelread.write_blocks(self.tmp, self.tmp / "out", ["05", "07"])
        self.assertEqual(set(counts), {"05", "07"})
        self.assertFalse((self.tmp / "out/blok-01.csv").exists())
        text, keys = modelread.read_block(self.tmp / "out/blok-07.csv")
        self.assertEqual(len(keys), counts["07"])
        self.assertEqual(keys[0], "apple/p000")
        rows = list(csv.reader(text.splitlines(), delimiter=";"))
        self.assertEqual(rows[1], ["apple/p000", "apple p000", "software", "apple.example", "apple/old-p000", ""])
        self.assertEqual(rows[2][5], "cpe")

    def test_an_unknown_block_is_refused(self):
        with self.assertRaises(SystemExit):
            modelread.write_blocks(self.tmp, self.tmp / "out", ["11"])


class ReplyTest(unittest.TestCase):
    KEYS = ["a/x", "a/y", "b/z"]

    def rows(self, **change):
        rows = json.loads(good_reply(self.KEYS))["rows"]
        rows[1].update(change)
        return json.dumps({"rows": rows})

    def test_a_good_reply(self):
        rows, why = modelread.check_reply(self.KEYS, good_reply(self.KEYS), "end_turn")
        self.assertEqual((len(rows), why), (3, ""))

    def test_a_reply_cut_off_fails(self):
        rows, why = modelread.check_reply(self.KEYS, good_reply(self.KEYS), "max_tokens")
        self.assertIsNone(rows)
        self.assertIn("cut off", why)
        for stop in ("refusal", "pause_turn", ""):
            self.assertIsNone(modelread.check_reply(self.KEYS, good_reply(self.KEYS), stop)[0], stop)

    def test_rows_that_do_not_match_the_block_fail(self):
        for text in (good_reply(self.KEYS[:2]), good_reply(self.KEYS + ["c/w"]), good_reply(list(reversed(self.KEYS))),
                     self.rows(key="a/Y"), self.rows(group=0), self.rows(group=11), self.rows(group="2"),
                     self.rows(group=True), self.rows(group=2.0), self.rows(product=None), self.rows(extra=""),
                     "not json", "[]", '{"rows": {}}'):
            self.assertIsNone(modelread.check_reply(self.KEYS, text, "end_turn")[0], text)

    def test_every_group_from_1_to_10_passes(self):
        for g in range(1, 11):
            self.assertIsNotNone(modelread.check_reply(self.KEYS, self.rows(group=g), "end_turn")[0], g)

    def test_the_schema_is_one_structured_outputs_take(self):
        self.assertEqual(referee.format_problems(modelread.SCHEMA), [])
        self.assertEqual(modelread.SCHEMA["properties"]["rows"]["items"]["properties"]["group"]["enum"],
                         list(range(1, 11)))

    def test_the_request(self):
        req = modelread.build_request("05", "key;name\n", ["a/x"], "system")
        self.assertEqual(req["model"], "claude-sonnet-5-5")
        self.assertEqual(req["thinking"], {"type": "adaptive"})
        self.assertEqual(req["output_config"]["effort"], "high")
        self.assertEqual(req["output_config"]["format"]["schema"], modelread.SCHEMA)
        self.assertEqual(req["max_tokens"], modelread.MAX_TOKENS)

    def test_the_prompt_has_ten_groups(self):
        text = modelread.PROMPT.read_text(encoding="utf-8")
        for g in range(1, 11):
            self.assertIn(f"\n{g}. **", "\n" + text)
        self.assertNotIn("\n11. ", text)


class ReadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.keys = {"05": [f"m/p{i}" for i in range(4)], "07": [f"apple/q{i}" for i in range(3)]}
        for name, keys in self.keys.items():
            write_block(self.tmp / "blocks", name, keys)

    def args(self, **kw):
        a = argparse.Namespace(blocks=str(self.tmp / "blocks"), only=["05", "07"], out=str(self.tmp / "out"),
                               count=False, live=False, model=modelread.MODEL, effort="high",
                               max_tokens=modelread.MAX_TOKENS, ceiling=modelread.CEILING,
                               prompt=str(modelread.PROMPT), prices=str(modelread.PRICES))
        a.__dict__.update(kw)
        return a

    def test_the_ceiling_in_code_is_one_dollar(self):
        self.assertEqual(modelread.CEILING, 1.00)

    def test_without_a_switch_nothing_is_counted_or_sent(self):
        report = modelread.run_read(self.args(), client=NoClient(), log=QUIET)
        self.assertEqual(report["mode"], "estimate")
        self.assertEqual([b["outcome"] for b in report["blocks"]], ["estimated", "estimated"])
        self.assertTrue(all(b["input_tokens"] > 0 for b in report["blocks"]))
        self.assertGreater(report["worst_case"], 0)
        self.assertEqual(report["spent"], 0)
        self.assertFalse(list((self.tmp / "out").glob("blok-*.csv")))
        self.assertIn("(estimate)", (self.tmp / "out/report.md").read_text())

    def test_count_counts_and_sends_nothing(self):
        client = FakeClient()
        report = modelread.run_read(self.args(count=True), client=client, log=QUIET)
        self.assertEqual((len(client.counted), len(client.sent)), (2, 0))
        self.assertEqual([b["input_tokens"] for b in report["blocks"]], [12_000, 12_000])
        self.assertFalse(list((self.tmp / "out").glob("blok-*.csv")))

    def test_live_sends_one_direct_request_per_block_and_writes_the_outcome(self):
        client = FakeClient()
        report = modelread.run_read(self.args(live=True), client=client, log=QUIET)
        self.assertEqual(len(client.sent), 2)
        self.assertEqual([b["outcome"] for b in report["blocks"]], ["ok", "ok"])
        with (self.tmp / "out/blok-05.csv").open(encoding="utf-8") as h:
            rows = list(csv.reader(h, delimiter=";"))
        self.assertEqual(rows[0], modelread.OUT_HEADER)
        self.assertEqual([r[0] for r in rows[1:]], self.keys["05"])
        b = report["blocks"][0]
        self.assertEqual((b["input_tokens"], b["output_tokens"], b["stop_reason"]), (12_000, 9_000, "end_turn"))
        self.assertAlmostEqual(b["cost"], 12_000 * 2 / 1e6 + 9_000 * 10 / 1e6)
        self.assertAlmostEqual(report["spent"], 2 * b["cost"])
        self.assertLessEqual(report["spent"], report["worst_case"])
        saved = json.loads((self.tmp / "out/report.json").read_text())
        self.assertEqual((saved["model"], saved["effort"], saved["thinking"], saved["batch"]),
                         ("claude-sonnet-5-5", "high", "adaptive", False))

    def test_a_block_that_fails_gets_no_outcome_file(self):
        cut = (good_reply(self.keys["07"])[:-20], "max_tokens")
        client = FakeClient(replies={"07": cut})
        report = modelread.run_read(self.args(live=True), client=client, log=QUIET)
        self.assertEqual([b["outcome"] for b in report["blocks"]], ["ok", "failed"])
        self.assertTrue((self.tmp / "out/blok-05.csv").exists())
        self.assertFalse((self.tmp / "out/blok-07.csv").exists())
        self.assertGreater(report["blocks"][1]["cost"], 0, "a failed block is still paid for and counted")

    def test_a_block_with_a_row_missing_gets_no_outcome_file(self):
        client = FakeClient(replies={"05": (good_reply(self.keys["05"][:-1]), "end_turn")})
        report = modelread.run_read(self.args(live=True), client=client, log=QUIET)
        self.assertEqual(report["blocks"][0]["outcome"], "failed")
        self.assertFalse((self.tmp / "out/blok-05.csv").exists())

    def test_an_error_of_the_api_fails_that_block_only(self):
        client = FakeClient(replies={"05": RuntimeError("overloaded")})
        report = modelread.run_read(self.args(live=True), client=client, log=QUIET)
        self.assertEqual([b["outcome"] for b in report["blocks"]], ["failed", "ok"])

    def test_above_the_ceiling_nothing_is_sent(self):
        client = FakeClient(tokens=200_000)
        report = modelread.run_read(self.args(live=True), client=client, log=QUIET)
        self.assertIn("nothing sent", report["stopped"])
        self.assertEqual(client.sent, [])
        self.assertFalse(list((self.tmp / "out").glob("blok-*.csv")))

    def test_a_larger_max_tokens_cannot_pass_the_ceiling(self):
        client = FakeClient()
        report = modelread.run_read(self.args(live=True, max_tokens=60_000), client=client, log=QUIET)
        self.assertTrue(report["stopped"])
        self.assertEqual(client.sent, [])

    def test_the_ceiling_cannot_be_raised(self):
        client = FakeClient(tokens=1_000)
        report = modelread.run_read(self.args(live=True, ceiling=5.00), client=client, log=QUIET)
        self.assertIn("may not be raised", report["stopped"])
        self.assertEqual(client.sent, [])

    def test_the_worst_case_is_all_of_max_tokens(self):
        prices = referee.load_prices(modelread.PRICES)
        worst = modelread.worst_case(10_000, 40_000, modelread.MODEL, prices)
        self.assertGreaterEqual(worst, 40_000 * 10 / 1e6 + 10_000 * 2 / 1e6)
        self.assertLess(2 * modelread.worst_case(12_000, modelread.MAX_TOKENS, modelread.MODEL, prices),
                        modelread.CEILING, "two blocks of the proof fit under the ceiling")


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = (REPO / ".github/workflows/model-read.yml").read_text()
        self.wf = yaml.safe_load(self.text)

    def test_started_by_hand_from_main_only(self):
        on = self.wf.get("on", self.wf.get(True))
        self.assertEqual(set(on), {"workflow_dispatch"})
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertFalse(inputs["live"]["default"])
        self.assertFalse(inputs["count"]["default"])
        self.assertEqual(inputs["blocks"]["default"], "05 07")
        self.assertEqual(set(inputs), {"live", "count", "blocks"}, "the data commit is not an input")
        data = [s for s in self.wf["jobs"]["estimate"]["steps"] if s.get("with", {}).get("path") == "data"]
        self.assertRegex(data[0]["with"]["ref"], r"^[0-9a-f]{40}$")
        for name, job in self.wf["jobs"].items():
            self.assertTrue(job["if"].startswith("github.ref == 'refs/heads/main'"), name)

    def test_the_brakes(self):
        self.assertEqual(self.wf["concurrency"]["cancel-in-progress"], True)
        for name, job in self.wf["jobs"].items():
            self.assertLessEqual(job["timeout-minutes"], 15, name)
        read = self.wf["jobs"]["read"]
        self.assertEqual(read["concurrency"], {"group": "referee-judge", "cancel-in-progress": False})
        self.assertEqual(self.wf["permissions"], {"contents": "read"})

    def test_the_key_is_only_in_the_job_with_the_environment(self):
        estimate, read = self.wf["jobs"]["estimate"], self.wf["jobs"]["read"]
        self.assertNotIn("environment", estimate)
        self.assertNotIn("secrets.", json.dumps(estimate))
        self.assertEqual(read["environment"], "referee")
        with_key = [s for s in read["steps"] if "secrets." in json.dumps(s)]
        self.assertEqual([s["name"] for s in with_key], ["Read"])
        self.assertEqual(with_key[0]["env"]["ANTHROPIC_API_KEY"], "${{ secrets.ANTHROPIC_API_KEY }}")
        self.assertNotIn("ANTHROPIC_API_KEY", with_key[0]["run"])

    def test_no_batch_no_wait_and_nothing_written_to_the_repository(self):
        self.assertNotIn("batch", self.text.replace("no batch", ""))
        self.assertNotIn("sleep", self.text)
        self.assertNotIn("git push", self.text)
        self.assertNotIn("git commit", self.text)
        for job in self.wf["jobs"].values():
            for step in job["steps"]:
                if "actions/checkout" in step.get("uses", ""):
                    self.assertIs(step["with"]["persist-credentials"], False)
                self.assertNotRegex(step.get("run", ""), r"\$\{\{")
                if "setup-python" in step.get("uses", ""):
                    self.assertNotIn("cache", step.get("with", {}), "no cache: the jobs read another ref or artifacts")
        keep = [s for s in self.wf["jobs"]["read"]["steps"] if "upload-artifact" in s.get("uses", "")]
        self.assertEqual(len(keep), 1)


if __name__ == "__main__":
    unittest.main()
