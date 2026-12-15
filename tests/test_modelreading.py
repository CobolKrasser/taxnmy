"""The full model reading of TAX-102 (tools/modelreading.py) and the workflow model-read.
No test reaches the API."""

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
import modelreading as mr  # noqa: E402
import referee  # noqa: E402

QUIET = lambda *a, **k: None  # noqa: E731
PRICES = referee.load_prices(mr.PRICES)


def write_block(folder: Path, name: str, keys: list) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"blok-{name}.csv").open("w", newline="", encoding="utf-8") as h:
        w = csv.writer(h, delimiter=";")
        w.writerow(modelread.BLOCK_HEADER)
        for k in keys:
            w.writerow([k, k.split("/")[1], "device", "example.org", "", ""])


def keys_of(name: str) -> list:
    return [f"p{name}/k{i}" for i in range(3)]


def good(keys: list) -> str:
    return json.dumps({"rows": [{"key": k, "group": 1, "product": "", "mark": "", "note": ""} for k in keys]})


class FakeBatches:
    """Stands in for the Message Batches API: records what was sent, answers from the request."""

    def __init__(self, tokens=18_000, status="ended", replies=None, fail_submit=None, recent=None):
        self.tokens, self.state, self.replies = tokens, status, replies or {}
        self.fail_submit, self.recent_ids = fail_submit, recent or []
        self.submitted, self.counted, self.fetched, self.batches = [], 0, [], {}

    def count(self, request):
        self.counted += 1
        return self.tokens

    def submit(self, requests):
        if self.fail_submit:
            raise self.fail_submit
        batch_id = f"msgbatch_{len(self.submitted) + 1}"
        self.submitted.append([cid for cid, _ in requests])
        self.batches[batch_id] = requests
        return batch_id

    def recent(self, since, size):
        return self.recent_ids

    def status(self, batch_id):
        return self.state

    def results(self, batch_id):
        self.fetched.append(batch_id)
        for cid, request in self.batches.get(batch_id, []):
            name = cid.removeprefix("blok-")
            reply = self.replies.get(name)
            if isinstance(reply, str):
                yield cid, reply
                continue
            text, stop = reply or (good(keys_of(name)), "end_turn")
            yield cid, modelread.Reply(text=text, stop_reason=stop,
                                       usage={"input_tokens": self.tokens, "output_tokens": 25_000})


class NoClient:
    def __getattr__(self, name):
        raise AssertionError(f"the API was used: {name}")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.blocks = self.tmp / "blocks"
        self.total = 24  # part 1: 001-020, part 2: 021-024 in this small set
        for i in range(1, self.total + 1):
            write_block(self.blocks, f"{i:03d}", keys_of(f"{i:03d}"))
        (self.blocks / "blocks.json").write_text(json.dumps({"blocks": self.total}))
        self.ledger, self.new, self.out = self.tmp / "ledger", self.tmp / "new", self.tmp / "out"
        self.ledger.mkdir()

    def args(self, **kw):
        a = argparse.Namespace(blocks=str(self.blocks), ledger=str(self.ledger), new=str(self.new), out=str(self.out),
                               part=1, prices=str(mr.PRICES), run="1", wait=0, artifact="model-read-part-1-1")
        a.__dict__.update(kw)
        return a

    def next_run(self, run):
        """What the next run sees: this run's ledger file gathered next to the others."""
        target = self.ledger / run
        shutil.copytree(self.new, target)
        shutil.rmtree(self.new)

    def ledger_now(self):
        return mr.Ledger.load(self.ledger, self.new)


class BlocksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for pub, stems in {"a": ["x", "x-1"], "a-b": ["y"], "b": [f"p{i:04d}" for i in range(805)]}.items():
            folder = self.tmp / "products" / pub
            folder.mkdir(parents=True)
            for s in stems:
                (folder / f"{s}.yaml").write_text(yaml.safe_dump(
                    {"key": f"{pub}/{s}", "name": s, "kind": "software", "source": "https://e.org/x"}))

    def test_sorted_by_publisher_then_product_in_blocks_of_400(self):
        files = mr.reading_files(self.tmp)
        self.assertEqual([f"{f.parent.name}/{f.stem}" for f in files[:3]], ["a/x", "a/x-1", "a-b/y"])
        counts = mr.write_blocks(self.tmp, self.tmp / "out")
        self.assertEqual(counts, {"001": 400, "002": 400, "003": 8})
        _, keys = modelread.read_block(self.tmp / "out/blok-001.csv")
        self.assertEqual(keys[:3], ["a/x", "a/x-1", "a-b/y"])
        self.assertEqual(json.loads((self.tmp / "out/blocks.json").read_text())["blocks"], 3)

    def test_one_part_only(self):
        counts = mr.write_blocks(self.tmp, self.tmp / "out", part=1)
        self.assertEqual(set(counts), {"001", "002", "003"})

    def test_ten_parts_of_20_and_the_rest(self):
        self.assertEqual(mr.part_names(1, 184), [f"{i:03d}" for i in range(1, 21)])
        self.assertEqual(mr.part_names(9, 184)[-1], "180")
        self.assertEqual(mr.part_names(10, 184), ["181", "182", "183", "184"])
        self.assertEqual(sum(len(mr.part_names(p, 184)) for p in range(1, 11)), 184)
        for bad in (0, 11):
            with self.assertRaises(SystemExit):
                mr.part_names(bad, 184)

    def test_the_settings_of_the_proof(self):
        self.assertEqual((mr.MODEL, mr.EFFORT, mr.MAX_TOKENS), ("claude-sonnet-5-5", "high", 40_000))
        self.assertEqual(mr.CEILING, 32.00)
        self.assertRegex(mr.READING_COMMIT, r"^7f04d480f[0-9a-f]{31}$")


class PlanTest(Base):
    def test_the_plan_sends_nothing_and_shows_what_is_left(self):
        report = mr.plan(self.args(part=None), log=QUIET)
        self.assertEqual([p["part"] for p in report["parts"]][:2], [1, 2])
        p1 = report["parts"][0]
        self.assertEqual((p1["blocks"], p1["to_send"], p1["products"]), (20, 20, 60))
        self.assertGreater(p1["input_tokens"], 0)
        self.assertAlmostEqual(p1["worst_case"], 20 * mr.worst_case(p1["input_tokens"] / 20, PRICES), places=3)
        self.assertEqual(report["left"], 32.0)
        self.assertIn("left of the ceiling", (self.out / "plan.md").read_text())


class SubmitCollectTest(Base):
    def submit(self, client, **kw):
        return mr.submit(self.args(**kw), client=client, log=QUIET, clock=lambda: 1000.0)

    def collect(self, client, **kw):
        return mr.collect(self.args(**kw), client=client, log=QUIET, sleep=lambda s: None, clock=iter(range(0, 10**6, 60)).__next__)

    def test_a_part_is_one_batch_and_its_id_is_kept_before_any_wait(self):
        client = FakeBatches()
        report = self.submit(client)
        self.assertEqual(len(client.submitted), 1)
        self.assertEqual(client.submitted[0], [f"blok-{i:03d}" for i in range(1, 21)])
        event = json.loads((self.new / "ledger.jsonl").read_text().splitlines()[0])
        self.assertEqual((event["event"], event["batch"], event["part"]), ("submitted", "msgbatch_1", 1))
        self.assertEqual(report["batch"], "msgbatch_1")
        self.assertAlmostEqual(self.ledger_now().spent(), event["worst_case"], places=4)

    def test_collect_writes_an_outcome_per_block_and_the_cost(self):
        client = FakeBatches()
        self.submit(client)
        report = self.collect(client)
        self.assertEqual(len(list(self.out.glob("blok-*.csv"))), 20)
        per_block = referee.cost({"input_tokens": 18_000, "output_tokens": 25_000}, mr.MODEL, PRICES, batch=True)
        self.assertAlmostEqual(report["batches"][0]["cost"], 20 * per_block, places=4)
        self.assertAlmostEqual(self.ledger_now().spent(), 20 * per_block, places=4)
        self.assertEqual(len(self.ledger_now().done_blocks()), 20)
        self.assertIn("left of $32.00", (self.out / "collect.md").read_text())

    def test_a_block_that_is_done_is_not_sent_again(self):
        client = FakeBatches(replies={"003": (good(keys_of("003"))[:-30], "max_tokens"), "007": "errored: api_error",
                                      "009": (good(keys_of("009")), "refusal")})
        self.submit(client)
        report = self.collect(client)
        failed = {n: b["why"] for n, b in report["batches"][0]["blocks"].items() if b["outcome"] == "failed"}
        self.assertEqual(set(failed), {"003", "007", "009"})
        self.assertIn("max_tokens", failed["003"])
        self.assertFalse((self.out / "blok-003.csv").exists())
        self.assertIn("| 007 | failed: errored: api_error |", (self.out / "collect.md").read_text())
        self.next_run("1")
        client2 = FakeBatches()
        self.submit(client2, run="2")
        self.assertEqual(client2.submitted, [["blok-003", "blok-007", "blok-009"]])
        self.assertEqual(client2.counted, 3)

    def test_a_reply_that_does_not_match_its_block_gives_no_outcome(self):
        client = FakeBatches(replies={"002": (good(keys_of("002")[:2]), "end_turn"),
                                      "004": (good(list(reversed(keys_of("004")))), "end_turn")})
        self.submit(client)
        report = self.collect(client)
        blocks = report["batches"][0]["blocks"]
        self.assertEqual([n for n, b in blocks.items() if b["outcome"] == "failed"], ["002", "004"])
        self.assertFalse((self.out / "blok-002.csv").exists())
        self.assertFalse((self.out / "blok-004.csv").exists())
        self.assertNotIn("002", self.ledger_now().done_blocks())
        self.assertGreater(blocks["002"]["cost"], 0, "a failed block is still paid for and counted")

    def test_an_open_batch_is_collected_not_sent_again(self):
        client = FakeBatches(status="in_progress")
        self.submit(client)
        report = self.collect(client, wait=120)
        self.assertEqual(report["batches"][0]["status"], "in_progress")
        self.assertEqual(client.fetched, [])
        self.next_run("1")
        later = FakeBatches(status="ended")
        later.batches = client.batches
        report = self.submit(later, run="2")
        self.assertIn("still open", report["stopped"])
        self.assertEqual(later.submitted, [])
        self.collect(later, run="2")
        self.assertEqual(later.fetched, ["msgbatch_1"])
        self.assertEqual(len(list(self.out.glob("blok-*.csv"))), 20)

    def test_the_ceiling_counts_every_part_together(self):
        prior = {"event": "collected", "batch": "msgbatch_old", "part": 2, "run": "0", "cost": 29.0, "blocks": {}}
        (self.ledger / "0").mkdir()
        (self.ledger / "0/ledger.jsonl").write_text(json.dumps(prior) + "\n")
        client = FakeBatches()
        report = self.submit(client)
        self.assertIn("nothing sent", report["stopped"])
        self.assertEqual(client.submitted, [])

    def test_an_open_batch_counts_at_its_worst_case(self):
        prior = {"event": "submitted", "batch": "msgbatch_old", "part": 2, "run": "0", "worst_case": 28.5,
                 "blocks": ["021"]}
        (self.ledger / "0").mkdir()
        (self.ledger / "0/ledger.jsonl").write_text(json.dumps(prior) + "\n")
        client = FakeBatches()
        self.assertIn("nothing sent", self.submit(client)["stopped"])
        self.assertEqual(client.submitted, [])

    def test_the_worst_case_is_all_of_max_tokens_at_the_batch_price(self):
        w = mr.worst_case(18_000, PRICES)
        self.assertGreaterEqual(w, 40_000 * 10 / 1e6 / 2 + 18_000 * 2 / 1e6 / 2)
        self.assertLess(w, 0.25)

    def test_a_lost_answer_to_submit_records_the_batch_it_made(self):
        client = FakeBatches(fail_submit=TimeoutError("read timed out"), recent=["msgbatch_9"])
        report = self.submit(client)
        self.assertIn("the submit failed", report["stopped"])
        self.assertEqual([e["batch"] for e in self.ledger_now().open_batches(1)], ["msgbatch_9"])
        self.assertGreater(self.ledger_now().spent(), 0, "reserved at its worst case")

    def test_the_ceiling_cannot_be_passed_from_the_command_line(self):
        with self.assertRaises(SystemExit):
            mr.main(["submit", "--blocks", "b", "--ledger", "l", "--out", "o", "--new", "n", "--part", "1",
                     "--ceiling", "100"])

    def test_the_client_does_not_retry_a_submit(self):
        source = (REPO / "tools/modelreading.py").read_text()
        self.assertIn("with_options(max_retries=0).messages.batches", source)

    def test_without_a_part_or_with_a_wrong_one_nothing_is_sent(self):
        with self.assertRaises(SystemExit):
            mr.main(["submit", "--blocks", "b", "--ledger", "l", "--out", "o", "--new", "n", "--part", "11"])


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = (REPO / ".github/workflows/model-read.yml").read_text()
        self.wf = yaml.safe_load(self.text)

    def test_started_by_hand_from_main_only(self):
        on = self.wf.get("on", self.wf.get(True))
        self.assertEqual(set(on), {"workflow_dispatch"})
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs), {"part", "live"})
        self.assertFalse(inputs["live"]["default"])
        self.assertEqual(inputs["part"]["default"], "all")
        self.assertEqual(inputs["part"]["options"], ["all"] + [str(i) for i in range(1, 11)])
        for name, job in self.wf["jobs"].items():
            self.assertTrue(job["if"].startswith("github.ref == 'refs/heads/main'"), name)
        self.assertIn("inputs.live && inputs.part != 'all'", self.wf["jobs"]["read"]["if"])

    def test_each_run_is_named_after_the_story_the_part_and_the_mode(self):
        name = self.wf["run-name"]
        self.assertTrue(name.startswith("TAX-102 model-read "), name)
        self.assertIn("inputs.part", name)
        self.assertIn("inputs.live && inputs.part != 'all' && 'live' || 'droog'", name)
        self.assertNotIn("$", name.replace("${{", ""), "no amounts in the name")

    def test_the_brakes(self):
        self.assertNotIn("concurrency", self.wf, "no cancel over the whole workflow: it could cut a batch loose")
        for name, job in self.wf["jobs"].items():
            self.assertLessEqual(job["timeout-minutes"], 15, name)
        self.assertEqual(self.wf["jobs"]["estimate"]["concurrency"]["cancel-in-progress"], True)
        self.assertEqual(self.wf["jobs"]["read"]["concurrency"], {"group": "referee-judge", "cancel-in-progress": False})
        self.assertEqual(self.wf["permissions"], {"contents": "read"})

    def test_the_key_is_only_in_the_job_with_the_environment(self):
        estimate, read = self.wf["jobs"]["estimate"], self.wf["jobs"]["read"]
        self.assertNotIn("environment", estimate)
        self.assertNotIn("secrets.", json.dumps(estimate))
        self.assertEqual(read["environment"], "referee")
        with_key = [s["name"] for s in read["steps"] if "secrets." in json.dumps(s)]
        self.assertEqual(with_key, ["Submit", "Collect (waits at most 8 minutes)"])

    def test_the_ledger_is_kept_right_after_the_submit(self):
        names = [s.get("name", s.get("uses", "")) for s in self.wf["jobs"]["read"]["steps"]]
        submit = names.index("Submit")
        self.assertEqual(names[submit + 1], "Keep the ledger (the batch id, before any wait)")
        keep = self.wf["jobs"]["read"]["steps"][submit + 1]
        self.assertEqual(keep["if"], "always()")
        self.assertEqual(keep["with"]["name"], "model-read-ledger-${{ github.run_id }}")
        self.assertTrue(keep["with"]["overwrite"])
        self.assertEqual(keep["with"]["retention-days"], 90)
        self.assertIn("--wait 480", self.text)

    def test_the_data_commit_is_fixed_and_nothing_is_written_back(self):
        data = [s for s in self.wf["jobs"]["estimate"]["steps"] if s.get("with", {}).get("path") == "data"]
        self.assertEqual(data[0]["with"]["ref"], mr.READING_COMMIT)
        self.assertNotIn("git push", self.text)
        for job in self.wf["jobs"].values():
            for step in job["steps"]:
                if "actions/checkout" in step.get("uses", ""):
                    self.assertIs(step["with"]["persist-credentials"], False)
                if "setup-python" in step.get("uses", ""):
                    self.assertNotIn("cache", step.get("with", {}))
                self.assertNotRegex(step.get("run", ""), r"\$\{\{")

    def test_the_gather_script_stops_on_an_expired_ledger(self):
        script = (REPO / ".github/scripts/gather-model-read-ledger.sh").read_text()
        self.assertIn('select(.name | startswith("model-read-ledger-"))', script)
        self.assertIn("exit 1", script)


if __name__ == "__main__":
    unittest.main()
