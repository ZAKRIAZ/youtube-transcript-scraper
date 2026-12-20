"""Quick start with the official Apify client (pip install apify-client).

Needs your Apify API token in the APIFY_TOKEN environment variable. The run is billed to
your Apify account per delivered transcript; videos without a transcript are not charged.
"""

import os

from apify_client import ApifyClient

client = ApifyClient(os.environ["APIFY_TOKEN"])
run = client.actor("flash_scraper/youtube-transcript-scraper").call(run_input={
    "urls": ["https://www.youtube.com/watch?v=jNQXAC9IVRw"],
    "outputFormats": ["text", "segments"],
})
if run is None:
    raise RuntimeError("the actor run was not found")

for row in client.dataset(run.default_dataset_id).iterate_items():
    if row["status"] == "ok":
        print(row["title"], "|", row["language"], "|", row["word_count"], "words")
        print(row["transcript"])
    else:
        print(row["video_id"], "not delivered:", row["error"])
