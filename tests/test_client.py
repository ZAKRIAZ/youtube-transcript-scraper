import os
import unittest
import urllib.error
from unittest import mock

from youtube_transcript_scraper.client import (
    ApifyError,
    MissingTokenError,
    RunFailedError,
    TranscriptClient,
    build_input,
    get_transcripts,
)

from tests.helpers import NO_CAPTIONS_ROW, OK_ROW, TOKEN, FakeApi, http_error, no_sleep, run_object

ACTOR_PATH = "/v2/acts/flash_scraper~youtube-transcript-scraper/runs"


class BuildInputTest(unittest.TestCase):
    def test_defaults(self):
        run_input = build_input(["https://www.youtube.com/watch?v=jNQXAC9IVRw"])
        self.assertEqual(run_input, {
            "urls": ["https://www.youtube.com/watch?v=jNQXAC9IVRw"],
            "maxVideosPerSource": 10,
            "maxVideos": 100,
            "languages": ["en"],
            "languageFallback": True,
            "captionType": "any",
            "outputFormats": ["text", "segments"],
            "includeMetadata": True,
        })

    def test_keywords_only_sends_an_empty_url_list(self):
        run_input = build_input(None, ["python tutorial"])
        self.assertEqual(run_input["urls"], [])
        self.assertEqual(run_input["searchKeywords"], ["python tutorial"])

    def test_needs_a_target(self):
        with self.assertRaises(ValueError):
            build_input([], [])
        with self.assertRaises(ValueError):
            build_input(["   "])

    def test_strips_and_dedupes(self):
        run_input = build_input([" @NASA ", "@NASA", "jNQXAC9IVRw"])
        self.assertEqual(run_input["urls"], ["@NASA", "jNQXAC9IVRw"])

    def test_chunks_tabs_and_languages(self):
        run_input = build_input(["@NASA"], chunk_size=2000, chunk_overlap=200,
                                channel_tabs=["videos", "shorts"], languages=[],
                                formats=["text", "srt"], include_metadata=False)
        self.assertEqual(run_input["chunkSize"], 2000)
        self.assertEqual(run_input["chunkOverlap"], 200)
        self.assertEqual(run_input["channelTabs"], ["videos", "shorts"])
        self.assertEqual(run_input["languages"], [])
        self.assertEqual(run_input["outputFormats"], ["text", "srt"])
        self.assertFalse(run_input["includeMetadata"])

    def test_rejects_bad_values(self):
        bad = [
            dict(per_source=0), dict(per_source=5001), dict(max_videos=0), dict(max_videos=10001),
            dict(formats=["pdf"]), dict(formats=[]), dict(caption_type="human"),
            dict(chunk_size=100), dict(chunk_overlap=50), dict(channel_tabs=["community"]),
            dict(per_source=True),
        ]
        for options in bad:
            with self.subTest(options=options), self.assertRaises(ValueError):
                build_input(["@NASA"], **options)

    def test_extra_fields_win(self):
        run_input = build_input(["@NASA"], extra={"maxConcurrency": 20, "maxVideos": 5})
        self.assertEqual(run_input["maxConcurrency"], 20)
        self.assertEqual(run_input["maxVideos"], 5)


class ClientTest(unittest.TestCase):
    def make(self, api):
        return TranscriptClient(TOKEN, urlopen=api, sleep=no_sleep)

    def test_missing_token(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingTokenError):
                TranscriptClient()

    def test_run_downloads_rows_and_summary(self):
        api = (FakeApi()
               .on("POST", ACTOR_PATH, run_object("RUNNING", None))
               .on("GET", "/v2/actor-runs/RUN123", run_object("SUCCEEDED"))
               .on("GET", "/v2/datasets/DS123/items", [OK_ROW, NO_CAPTIONS_ROW])
               .on("GET", "/v2/key-value-stores/KV123/records/RUN_SUMMARY", {"ok": 1, "no_captions": 1}))
        result = self.make(api).run(build_input(["jNQXAC9IVRw", "_4ELeWAgMwo"]))
        self.assertTrue(result.succeeded)
        self.assertEqual([row["video_id"] for row in result.transcripts], ["jNQXAC9IVRw"])
        self.assertEqual([row["status"] for row in result.not_delivered], ["no_captions"])
        self.assertEqual(result.summary, {"ok": 1, "no_captions": 1})
        self.assertEqual(result.console_url, "https://console.apify.com/actors/runs/RUN123")
        post = api.calls[0]
        self.assertEqual(post.query["timeout"], "600")
        self.assertEqual(post.body["urls"], ["jNQXAC9IVRw", "_4ELeWAgMwo"])
        self.assertEqual(api.calls[1].query["waitForFinish"], "60")

    def test_token_only_in_the_authorization_header(self):
        api = (FakeApi()
               .on("POST", ACTOR_PATH, run_object())
               .on("GET", "/v2/datasets/DS123/items", [OK_ROW])
               .on("GET", "/v2/key-value-stores/KV123/records/RUN_SUMMARY", {}))
        client = self.make(api)
        client.run(build_input(["jNQXAC9IVRw"]))
        for call in api.calls:
            self.assertNotIn(TOKEN, call.url)
            self.assertEqual(call.headers["authorization"], f"Bearer {TOKEN}")
        self.assertNotIn(TOKEN, repr(client))

    def test_error_message_has_no_token(self):
        api = FakeApi().on("POST", ACTOR_PATH, http_error("https://api.apify.com", 403, "not allowed"))
        with self.assertRaises(ApifyError) as caught:
            self.make(api).start_run({"urls": ["x"]})
        self.assertEqual(caught.exception.status, 403)
        self.assertIn("not allowed", str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_retries_429_and_get_5xx_but_never_a_post_after_a_network_error(self):
        api = (FakeApi()
               .on("POST", ACTOR_PATH, http_error("u", 429), run_object())
               .on("GET", "/v2/actor-runs/RUN123", http_error("u", 502), run_object()))
        client = self.make(api)
        self.assertEqual(client.start_run({"urls": ["x"]})["id"], "RUN123")
        self.assertEqual(client.get_run("RUN123")["status"], "SUCCEEDED")

        api2 = FakeApi().on("POST", ACTOR_PATH, urllib.error.URLError("reset"))
        with self.assertRaises(ApifyError):
            self.make(api2).start_run({"urls": ["x"]})
        self.assertEqual(len(api2.calls), 1)

    def test_dataset_paging(self):
        rows = [dict(OK_ROW, video_id=f"vid{i:08d}") for i in range(3)]
        api = FakeApi().on("GET", "/v2/datasets/DS123/items",
                           lambda call: rows[int(call.query["offset"]):int(call.query["offset"]) + 2])
        items = list(self.make(api).iter_items("DS123", page_size=2))
        self.assertEqual(len(items), 3)
        self.assertEqual([call.query["offset"] for call in api.calls], ["0", "2"])

    def test_bad_view(self):
        with self.assertRaises(ValueError):
            list(self.make(FakeApi()).iter_items("DS123", view="all"))

    def test_missing_summary_is_none(self):
        api = (FakeApi()
               .on("POST", ACTOR_PATH, run_object())
               .on("GET", "/v2/datasets/DS123/items", [])
               .on("GET", "/v2/key-value-stores/KV123/records/RUN_SUMMARY", http_error("u", 404)))
        result = self.make(api).run(build_input(["jNQXAC9IVRw"]))
        self.assertIsNone(result.summary)
        self.assertEqual(result.items, [])

    def test_get_transcripts_raises_on_failed_run_with_rows(self):
        api = (FakeApi()
               .on("POST", ACTOR_PATH, run_object("FAILED", "boom"))
               .on("GET", "/v2/datasets/DS123/items", [OK_ROW])
               .on("GET", "/v2/key-value-stores/KV123/records/RUN_SUMMARY", {}))
        with mock.patch("youtube_transcript_scraper.client.urllib.request.urlopen", api), \
                mock.patch.dict(os.environ, {"APIFY_TOKEN": TOKEN}):
            with self.assertRaises(RunFailedError) as caught:
                get_transcripts(["jNQXAC9IVRw"])
        self.assertEqual(len(caught.exception.result.items), 1)
        self.assertIn("FAILED", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
