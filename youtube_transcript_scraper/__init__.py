"""YouTube transcript scraper: a small client and command line for the YouTube Transcript
Scraper actor on Apify (https://apify.com/flash_scraper/youtube-transcript-scraper).

Runs happen on your own Apify account with your own API token (APIFY_TOKEN) and are billed
there per delivered transcript. Standard library only.
"""

from .client import (  # noqa: F401
    ACTOR_ID,
    ACTOR_URL,
    CAPTION_TYPES,
    CHANNEL_TABS,
    DATASET_VIEWS,
    OUTPUT_FORMATS,
    ApifyError,
    MissingTokenError,
    RunFailedError,
    RunResult,
    TranscriptClient,
    build_input,
    get_transcripts,
)

__version__ = "0.1.0"
