import csv
import io
import json
import os
import tempfile
import unittest

from youtube_transcript_scraper.cli import (
    EXIT_OK,
    EXIT_RUN_NOT_SUCCEEDED,
    EXIT_USAGE,
    main,
)
from youtube_transcript_scraper.client import MissingTokenError, RunResult

from tests.helpers import NO_CAPTIONS_ROW, OK_ROW


class FakeClient:
    """Stands in for TranscriptClient: records the input, returns a scripted result."""

    last = None

    def __init__(self, actor_id=None, status="SUCCEEDED", rows=None):
        self.actor_id = actor_id
        self.status = status
        self.rows = [OK_ROW, NO_CAPTIONS_ROW] if rows is None else rows
        self.run_input = None
        self.kwargs = None
        FakeClient.last = self

    def run(self, run_input, **kwargs):
        self.run_input = run_input
        self.kwargs = kwargs
        return RunResult(run_id="RUN123", status=self.status, status_message="Done",
                         dataset_id="DS123", items=list(self.rows))


def failing_factory(actor_id=None):
    return FakeClient(actor_id=actor_id, status="FAILED")


def no_token_factory(actor_id=None):
    raise MissingTokenError("No Apify API token")


def must_not_be_called(actor_id=None):
    raise AssertionError("the dry run must not create a client")


class CliTest(unittest.TestCase):
    def call(self, argv, factory=FakeClient):
        out, err = io.StringIO(), io.StringIO()
        code = main(argv, client_factory=factory, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_prints_the_input_without_a_client(self):
        code, out, _ = self.call(["@NASA", "-n", "20", "--chunk-size", "2000", "--dry-run"],
                                 factory=must_not_be_called)
        self.assertEqual(code, EXIT_OK)
        run_input = json.loads(out)
        self.assertEqual(run_input["urls"], ["@NASA"])
        self.assertEqual(run_input["maxVideosPerSource"], 20)
        self.assertEqual(run_input["chunkSize"], 2000)

    def test_no_target_is_a_usage_error(self):
        code, _, err = self.call([])
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("give at least one", err)

    def test_missing_token(self):
        code, _, err = self.call(["@NASA"], factory=no_token_factory)
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("token", err)

    def test_options_reach_the_input_and_the_run(self):
        code, _, _ = self.call(["@NASA", "-k", "moon landing", "--any-language", "--no-fallback",
                                "--formats", "text,vtt", "--tabs", "streams", "--timeout", "0",
                                "--max-charge-usd", "0.5", "--actor", "me/my-copy", "-q"])
        self.assertEqual(code, EXIT_OK)
        client = FakeClient.last
        self.assertEqual(client.actor_id, "me/my-copy")
        self.assertEqual(client.run_input["searchKeywords"], ["moon landing"])
        self.assertEqual(client.run_input["languages"], [])
        self.assertFalse(client.run_input["languageFallback"])
        self.assertEqual(client.run_input["outputFormats"], ["text", "vtt"])
        self.assertEqual(client.run_input["channelTabs"], ["streams"])
        self.assertIsNone(client.kwargs["timeout_secs"])
        self.assertEqual(client.kwargs["max_total_charge_usd"], 0.5)

    def test_txt_output_has_only_delivered_transcripts(self):
        code, out, err = self.call(["jNQXAC9IVRw", "_4ELeWAgMwo", "--format", "txt"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("# Me at the zoo", out)
        self.assertIn("in front of the elephants", out)
        self.assertNotIn("ASMR", out)
        self.assertIn("1 transcript delivered; not delivered and not charged: no_captions 1", err)

    def test_csv_flattens_lists(self):
        code, out, _ = self.call(["jNQXAC9IVRw", "--format", "csv", "-q"])
        self.assertEqual(code, EXIT_OK)
        rows = list(csv.DictReader(io.StringIO(out)))
        self.assertEqual(rows[0]["video_id"], "jNQXAC9IVRw")
        self.assertEqual(json.loads(rows[0]["segments"])[0]["start"], 1.2)
        self.assertEqual(rows[1]["transcript"], "")

    def test_save_dir_and_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "rows.jsonl")
            subs = os.path.join(tmp, "subs")
            code, out, _ = self.call(["jNQXAC9IVRw", "--formats", "text,srt", "--format", "jsonl",
                                      "-o", target, "--save-dir", subs, "-q"])
            self.assertEqual(code, EXIT_OK)
            self.assertEqual(out, "")
            with open(target, encoding="utf-8") as handle:
                self.assertEqual(len(handle.readlines()), 2)
            self.assertEqual(sorted(os.listdir(subs)), ["jNQXAC9IVRw.srt", "jNQXAC9IVRw.txt"])

    def test_save_dir_conflicts_with_view(self):
        code, _, err = self.call(["@NASA", "--save-dir", "x", "--view", "overview"])
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn("--save-dir", err)

    def test_failed_run_still_writes_rows(self):
        code, out, _ = self.call(["jNQXAC9IVRw", "-q"], factory=failing_factory)
        self.assertEqual(code, EXIT_RUN_NOT_SUCCEEDED)
        self.assertEqual(len(json.loads(out)), 2)

    def test_sources_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as handle:
            handle.write("# my list\nhttps://www.youtube.com/watch?v=jNQXAC9IVRw\n\n  @NASA  \n")
            path = handle.name
        try:
            code, out, _ = self.call(["--sources-file", path, "--dry-run"], factory=must_not_be_called)
        finally:
            os.unlink(path)
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(json.loads(out)["urls"], ["https://www.youtube.com/watch?v=jNQXAC9IVRw", "@NASA"])


if __name__ == "__main__":
    unittest.main()
