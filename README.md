# YouTube Transcript Scraper

**Get the transcript of any YouTube video, or of the latest videos of a channel, a playlist or a search, as plain text, timestamped segments, SRT or WebVTT subtitles.** Each video comes back as one row with its title, channel, publish date, views and duration, plus optional chunks for RAG and AI agents, each with a link that opens the video at the second the chunk starts. A video without captions gets a row that says why, and it is not charged.

**How it works, plainly:** this repository is a small Python client and command line for the [YouTube Transcript Scraper - Subtitles, Captions & AI Chunks](https://apify.com/flash_scraper/youtube-transcript-scraper) actor on Apify. It is published by Flash Scrape, the developer of that actor. Nothing is scraped on your machine: the client starts the actor on **your own Apify account** with **your own Apify API token** (the `APIFY_TOKEN` environment variable), waits for the run and downloads the rows. **Apify bills the run to your Apify account** per delivered transcript: **$3.00 per 1,000 transcripts on the Apify Free plan** ([pricing](https://apify.com/flash_scraper/youtube-transcript-scraper/pricing)).

![Searching every word NASA said in its latest 147 YouTube videos](assets/nasa_transcript_search.gif)

*What you can build with it: every word NASA said in its latest 147 videos, searchable, each hit opening the video at that second ([live page](https://zakriaz.github.io/flash-scrape-blog/nasa/)). The data came from one run of this actor.*

## Quick start (Python)

1. Create an Apify account, then create an API token in [Console > Settings > API & Integrations](https://console.apify.com/settings/integrations) ("Create a new token"; Apify shows its value only once).
2. `export APIFY_TOKEN=<your token>`
3. `pip install apify-client` (version 3 or later)

```python
import os
from apify_client import ApifyClient  # pip install apify-client

client = ApifyClient(os.environ["APIFY_TOKEN"])
run = client.actor("flash_scraper/youtube-transcript-scraper").call(run_input={
    "urls": ["https://www.youtube.com/watch?v=jNQXAC9IVRw"],
    "outputFormats": ["text", "segments"],
})
for row in client.dataset(run.default_dataset_id).iterate_items():
    if row["status"] == "ok":
        print(row["title"], "|", row["language"], "|", row["word_count"], "words")
        print(row["transcript"])
    else:
        print(row["video_id"], "not delivered:", row["error"])
```

For the 19-second video above, our test run on 2026-12-20 printed:

```text
Me at the zoo | en | 39 words
All right, so here we are, in front of the elephants the cool thing about these guys is that they have really... really really long trunks and that's cool (baaaaaaaaaaahhh!!) and that's pretty much all there is to say
```

The same script is in [examples/quickstart_apify_client.py](examples/quickstart_apify_client.py).

## Command line (this repo, no dependencies)

The client in this repo uses only the Python standard library (Python 3.9 or newer). Clone or download the repository, then run from its folder:

```bash
export APIFY_TOKEN=<your token>

# one video (quote URLs that contain ? or &)
python -m youtube_transcript_scraper "https://www.youtube.com/watch?v=jNQXAC9IVRw"

# the latest 20 videos of a channel, as one plain-text file
python -m youtube_transcript_scraper @NASA -n 20 --format txt -o nasa.txt

# a playlist ("We Asked a NASA Expert") as SRT subtitle files, one per video
python -m youtube_transcript_scraper "https://www.youtube.com/playlist?list=PL2aBZuCeDwlQiDSAaW1y0mOU8FC2f8v3g" -n 3 --formats text,srt --save-dir subs/

# search results, split into 2,000-character chunks for RAG
python -m youtube_transcript_scraper -k "python tutorial" -n 5 --chunk-size 2000 --format jsonl -o rows.jsonl

# a list of videos, channels and playlists from a file
python -m youtube_transcript_scraper --sources-file examples/videos.txt

# see the exact actor input without calling Apify (no token needed, no cost)
python -m youtube_transcript_scraper @mkbhd --dry-run

python -m youtube_transcript_scraper --help
```

Rows go to stdout (or `-o FILE`) as `json`, `jsonl`, `csv` (lists as JSON text) or `txt` (the delivered transcripts only, each under its title and link). `--save-dir DIR` also writes one `<video_id>.txt` per delivered video, plus `.srt` and `.vtt` files when you select those formats. The run link and a count per status go to stderr. Exit codes: `0` the run succeeded (also when some videos had no transcript: read their `status`), `1` Apify API error, `2` bad arguments or no token, `3` the run ended `FAILED`, `ABORTED` or `TIMED-OUT` (the rows it delivered before that are still written).

The default run timeout is 600 seconds (`--timeout`; `--timeout 0` uses the actor's own default, 3600 seconds). Videos the run has no time left for come back as `skipped_time_limit` rows and are not charged, so raise the timeout for big channels.

As a library:

```python
from youtube_transcript_scraper import TranscriptClient, build_input

client = TranscriptClient()  # reads APIFY_TOKEN
result = client.run(build_input(["@NASA"], per_source=5, chunk_size=2000), timeout_secs=600)
print(result.status, result.status_message, result.console_url)
for row in result.transcripts:          # status "ok": delivered and charged
    print(row["title"], len(row["chunks"]), "chunks")
for row in result.not_delivered:        # any other status: not charged, error says why
    print(row["video_id"], row["status"], row["error"])
```

`get_transcripts(["https://www.youtube.com/watch?v=jNQXAC9IVRw"])` does the same in one call and raises `RunFailedError` (with the delivered rows in `.result.items`) when the run does not succeed.

## curl (one HTTP call)

```bash
curl -X POST "https://api.apify.com/v2/acts/flash_scraper~youtube-transcript-scraper/run-sync-get-dataset-items?timeout=300" \
  -H "Authorization: Bearer $APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"urls": ["https://www.youtube.com/watch?v=jNQXAC9IVRw"], "outputFormats": ["text"]}'
```

The reply is the JSON array of rows. This endpoint waits up to 300 seconds; for bigger runs start the run (`POST .../runs`) and read the dataset when it ends, which is what this repo's client does.

## Inputs

| Actor field | CLI flag | What it does | Default |
|---|---|---|---|
| `urls` | `URL ...`, `--sources-file` | Videos (watch, youtu.be, Shorts, live, embed, bare ids), channels (`@handle`, channel URL), playlists. Mix them freely | none (required, or keywords) |
| `searchKeywords` | `-k` | YouTube searches (videos only), the top results of each | none |
| `maxVideosPerSource` | `-n` | Videos per channel tab, playlist and keyword, 1-5,000 | 10 |
| `maxVideos` | `--max-videos` | Cap on videos in the run, 1-10,000: your cost ceiling | 100 |
| `channelTabs` | `--tabs` | `videos`, `shorts`, `streams` for channel inputs | `videos` |
| `languages` | `-l`, `--any-language` | Caption languages in order of preference; empty = each video's own language | `en` |
| `languageFallback` | `--no-fallback` | Return the video's own track when none of your languages exists | on |
| `captionType` | `--caption-type` | `any` (human-made first), `manual` or `auto` | `any` |
| `outputFormats` | `--formats` | Any of `text`, `segments`, `timestamped_text`, `srt`, `vtt` | `text,segments` |
| `chunkSize`, `chunkOverlap` | `--chunk-size`, `--chunk-overlap` | Characters per chunk (0 = off, minimum 200) and overlap | off |
| `includeMetadata` | `--no-metadata` | Title, channel, date, views, duration, category, description, tags, thumbnail | on |

Example inputs for the Apify Console or the API are in [examples/](examples/). The actor's [input page](https://apify.com/flash_scraper/youtube-transcript-scraper/input-schema) lists every field, including proxy, concurrency and retry settings.

## Example output

The real rows from our test run on 2026-12-20 are in [examples/sample_output.json](examples/sample_output.json). A delivered row, shortened (`description`, `keywords`, `thumbnail_url` and the subtitle columns left out):

```json
{
  "video_id": "jNQXAC9IVRw",
  "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
  "title": "Me at the zoo",
  "channel_name": "jawed",
  "published_at": "2005-04-23T20:31:52-07:00",
  "duration_seconds": 19,
  "view_count": 451935988,
  "language": "en",
  "is_auto_generated": false,
  "available_languages": ["de", "en"],
  "transcript": "All right, so here we are, in front of the elephants the cool thing about these guys is that they have really... really really long trunks and that's cool (baaaaaaaaaaahhh!!) and that's pretty much all there is to say",
  "segments": [
    {"start": 1.2, "duration": 2.16, "text": "All right, so here we are, in front of the elephants"},
    {"start": 5.318, "duration": 2.656, "text": "the cool thing about these guys is that they have really..."}
  ],
  "chunks": [
    {"index": 0, "start": 1.2, "end": 18.881, "start_hms": "0:01", "chars": 217,
     "text": "All right, so here we are, in front of the elephants the cool thing about ...",
     "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw&t=1s"}
  ],
  "word_count": 39,
  "status": "ok",
  "status_text": "transcript delivered",
  "error": null
}
```

A video without captions in the same run (not charged):

```json
{
  "video_id": "_4ELeWAgMwo",
  "title": "ASMR iPhone Duo Unboxing",
  "channel_name": "Marques Brownlee",
  "transcript": null,
  "status": "no_captions",
  "status_text": "no captions on this video",
  "error": "the video has no captions"
}
```

To load the chunks into a vector database, [examples/rag_chunks_to_jsonl.py](examples/rag_chunks_to_jsonl.py) turns a saved run into one record per chunk, with the video, title, start and end second and the deep link as metadata.

## Statuses

| `status` | Meaning | Charged |
|---|---|---|
| `ok` | Transcript delivered | Yes |
| `no_captions` | The video has no caption track at all | No |
| `language_unavailable` | Captions exist, but none fit your language or caption-type settings; `error` lists what exists | No |
| `unavailable` | Private, deleted, region-blocked, sign-in only, or a live stream still in progress | No |
| `blocked` | YouTube refused every attempt from fresh IPs | No |
| `error` | The caption file could not be read | No |
| `invalid_input` | Not a YouTube video, channel, playlist or handle | No |
| `skipped_time_limit` | The run's timeout came before this video; raise the timeout | No |
| `skipped_budget` | Your maximum charge for the run was reached (`--max-charge-usd`) | No |

## Pricing

You pay per delivered transcript. These are the prices in the actor's pricing record, read 2026-12-20 from the Apify API; the [pricing tab](https://apify.com/flash_scraper/youtube-transcript-scraper/pricing) is authoritative, and the columns are Apify plans.

| What is charged | Free | Starter | Scale | Business |
|---|---|---|---|---|
| One transcript delivered (`status` = `ok`) | $3.00 / 1,000 | $2.80 / 1,000 | $2.60 / 1,000 | $2.40 / 1,000 |
| Platform usage and the residential proxy | Included | Included | Included | Included |

- Apify bills these charges to the Apify account whose token you use.
- The Apify Free plan includes $5 of monthly credit, which covers about 1,666 transcripts at $3.00 per 1,000.
- Not charged: every row whose `status` is not `ok` (see [Statuses](#statuses)).
- `--max-videos` caps how many videos one run can deliver, and `--max-charge-usd` (or `max_total_charge_usd` in Python) asks Apify to cap what the run may charge.

## Why a hosted actor and not a local library?

If you only need a few transcripts on your own computer, an open-source library that calls YouTube directly can be enough. From cloud servers, YouTube refuses most caption requests with a "Sign in to confirm you're not a bot" page. We measured it from an Apify server on 2026-12-19 with 100 videos, 85 of which have captions:

| Route | Captioned videos delivered |
|---|---|
| No proxy (the Apify server's own IP) | 1 of 85 |
| Datacenter proxy, 3 attempts | 3 of 85 |
| Residential proxy, a fresh IP per attempt | 85 of 85 |

The actor sends caption requests through Apify's residential proxy and retries on a fresh IP when refused; that proxy is included in the price per transcript. These are measurements from one day, not a guarantee: YouTube can change its blocking at any time, and a video it refuses on every attempt comes back as `blocked`, not charged.

## Limits

- It reads the captions YouTube already has, human-made or auto-generated. It does not transcribe audio, so a video without captions gets a `no_captions` row.
- It never signs in: private, members-only and age-restricted videos come back as `unavailable`.
- A stream that is live right now has no captions until it ends.
- Up to 10,000 videos per run and 5,000 per channel tab, playlist or keyword.

## AI agents and automation tools

- **MCP (Claude, ChatGPT, Cursor):** connect the Apify MCP server at `https://mcp.apify.com?tools=flash_scraper/youtube-transcript-scraper`. Set `maxVideos` to cap what one tool call can spend.
- **n8n, Make and Zapier:** use the Apify node or app: run `flash_scraper/youtube-transcript-scraper` with your JSON input, then get the dataset items.
- **No code:** open the [actor page](https://apify.com/flash_scraper/youtube-transcript-scraper) and run it in Apify Console.

## FAQ

### How do I get the transcript of a YouTube video?

Pass its URL: `python -m youtube_transcript_scraper "https://www.youtube.com/watch?v=VIDEO_ID" --format txt`. Watch, youtu.be, Shorts, live and embed links and bare 11-character ids all work.

### How do I download YouTube subtitles as SRT or VTT?

Add `--formats srt` (or `vtt`, or both) and `--save-dir subs/`: each delivered video gets a `<video_id>.srt` file you can drop into a video editor.

### Can I get the transcripts of a whole channel or playlist?

Yes. Pass a channel `@handle` or URL, or a playlist URL, and set `-n` to how many videos you want from each. `--tabs shorts` or `--tabs streams` reads Shorts or past live streams instead of long-form videos.

### Do I need a YouTube API key or my own proxy?

No. The actor uses YouTube's public, keyless endpoints and Apify's residential proxy, which is included in the price. You only need an Apify API token.

### Which languages work?

Every language YouTube has captions for. Pass your preferences in order (`-l en,es,pt-BR`); `en` also matches `en-US` and `en-GB`. With the fallback on, a video that has none of your languages returns its own track and `language_note` says so.

### Is it legal to scrape YouTube transcripts?

The actor reads publicly available captions, the same ones the YouTube player shows any visitor, without logging in. How you use the text is up to you: respect copyright and YouTube's terms, and check with a lawyer before reusing other people's content commercially.

## Development

```text
youtube_transcript_scraper/   client.py (Apify REST client) and cli.py (python -m youtube_transcript_scraper)
tests/                        unit tests; HTTP is mocked, so they need no network and no token
examples/                     real output rows, example inputs, the apify-client quick start, a RAG chunk exporter
```

Run the tests from the repository root with `python -m unittest discover` (Python 3.9 or newer).

## Guides

- [YouTube Transcripts for RAG and AI Agents: Text, SRT and Chunks](https://zakriaz.github.io/flash-scrape-blog/youtube-transcripts-for-rag-ai-agents/): how to get transcripts for videos, channels, playlists and searches, and how the chunks work.
- [Search every word NASA said](https://zakriaz.github.io/flash-scrape-blog/nasa/): a demo built from one run of this actor.

## License

[MIT](LICENSE)
