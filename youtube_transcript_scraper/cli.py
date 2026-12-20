"""Command line: python -m youtube_transcript_scraper <video, channel or playlist URL>"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import textwrap
from collections import Counter
from typing import Any, Dict, IO, List, Optional, Sequence

from . import __version__
from .client import (
    ACTOR_ID,
    ACTOR_URL,
    CAPTION_TYPES,
    CHANNEL_TABS,
    DATASET_VIEWS,
    DEFAULT_MAX_VIDEOS,
    DEFAULT_PER_SOURCE,
    DEFAULT_RUN_TIMEOUT_SECS,
    DELIVERED,
    OUTPUT_FORMATS,
    TERMINAL_STATUSES,
    TOKEN_ENV_VAR,
    ApifyError,
    MissingTokenError,
    RunResult,
    TranscriptClient,
    build_input,
)

EXIT_OK = 0
EXIT_API_ERROR = 1
EXIT_USAGE = 2
EXIT_RUN_NOT_SUCCEEDED = 3
EXIT_INTERRUPTED = 130

ROW_FORMATS = ("json", "jsonl", "csv", "txt")
# Subtitle columns written by --save-dir, next to <video_id>.txt
_SAVE_EXTRA = (("srt", "srt"), ("vtt", "vtt"))
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")

DESCRIPTION = (
    "YouTube transcript scraper. Get the transcript of YouTube videos, or of the latest videos "
    "of a channel, a playlist or a search, as plain text, timestamped segments, SRT or VTT, with "
    "optional chunks for RAG. This tool starts the YouTube Transcript Scraper actor "
    f"({ACTOR_ID}) on Apify with YOUR Apify API token from the {TOKEN_ENV_VAR} environment "
    "variable; Apify bills the run to your account per delivered transcript. Videos without "
    "captions, private or deleted videos and invalid links get a row that says why and are "
    "not charged."
)

EPILOG = f"""\
examples:
  python -m youtube_transcript_scraper "https://www.youtube.com/watch?v=jNQXAC9IVRw"
  python -m youtube_transcript_scraper @NASA -n 20 --format txt -o nasa.txt
  python -m youtube_transcript_scraper "https://www.youtube.com/playlist?list=..." --formats srt --save-dir subs/
  python -m youtube_transcript_scraper -k "python tutorial" -n 5 --chunk-size 2000 --format jsonl -o chunks.jsonl
  python -m youtube_transcript_scraper @mkbhd --dry-run   (prints the input, no Apify call)

quote URLs that contain ? or & (zsh and bash treat them as special characters).

exit codes: 0 run succeeded (also when some videos had no transcript: read their status),
  1 Apify API error, 2 bad arguments or no token,
  3 run ended FAILED/ABORTED/TIMED-OUT (rows it delivered are still written), 130 interrupted.

pricing: {ACTOR_URL}/pricing
"""


def _comma_list(value: str) -> List[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m youtube_transcript_scraper",
        description=textwrap.fill(DESCRIPTION, width=88, break_on_hyphens=False),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    what = parser.add_argument_group("what to fetch")
    what.add_argument("sources", nargs="*", metavar="URL",
                      help="video URLs or ids, channel URLs or @handles, playlist URLs")
    what.add_argument("-k", "--keyword", action="append", default=[], metavar="TEXT",
                      help="YouTube search (videos only); repeat for several")
    what.add_argument("--sources-file", metavar="FILE",
                      help="read more URLs from a file, one per line (# starts a comment)")
    what.add_argument("-n", "--per-source", type=int, default=DEFAULT_PER_SOURCE, metavar="N",
                      help=f"videos per channel tab, playlist and keyword (default {DEFAULT_PER_SOURCE})")
    what.add_argument("--max-videos", type=int, default=DEFAULT_MAX_VIDEOS, metavar="N",
                      help=f"cap on videos in the run: your cost ceiling (default {DEFAULT_MAX_VIDEOS})")
    what.add_argument("--tabs", type=_comma_list, metavar="LIST",
                      help=f"channel tabs to read, comma list of {','.join(CHANNEL_TABS)} (default videos)")

    captions = parser.add_argument_group("captions")
    captions.add_argument("-l", "--languages", type=_comma_list, default=["en"], metavar="LIST",
                          help="preferred caption languages in order, e.g. en,es,pt-BR (default en)")
    captions.add_argument("--any-language", action="store_true",
                          help="take each video's own language instead of --languages")
    captions.add_argument("--no-fallback", action="store_true",
                          help="skip videos that have none of your languages (not charged)")
    captions.add_argument("--caption-type", choices=CAPTION_TYPES, default="any",
                          help="any (human-made first), manual or auto (default any)")
    captions.add_argument("--formats", type=_comma_list, default=["text", "segments"], metavar="LIST",
                          help=f"columns to fill, comma list of {','.join(OUTPUT_FORMATS)} "
                               "(default text,segments)")
    captions.add_argument("--chunk-size", type=int, default=0, metavar="CHARS",
                          help="also split each transcript into chunks of at most CHARS characters "
                               "for RAG (0 = off, minimum 200)")
    captions.add_argument("--chunk-overlap", type=int, default=0, metavar="CHARS",
                          help="characters repeated from the end of one chunk at the start of the next")
    captions.add_argument("--no-metadata", action="store_true",
                          help="keep only the title (no channel, date, views, description...)")

    out = parser.add_argument_group("output")
    out.add_argument("--format", choices=ROW_FORMATS, default="json",
                     help="how rows are written: json, jsonl, csv, or txt = plain transcripts (default json)")
    out.add_argument("-o", "--output", metavar="FILE", help="write rows to FILE instead of stdout")
    out.add_argument("--save-dir", metavar="DIR",
                     help="also save one <video_id>.txt per delivered video (and .srt/.vtt when "
                          "those formats are selected)")
    out.add_argument("--view", choices=DATASET_VIEWS,
                     help="download only the columns of one dataset view (not with --save-dir)")
    out.add_argument("-q", "--quiet", action="store_true", help="no progress lines on stderr")

    run = parser.add_argument_group("run")
    run.add_argument("--timeout", type=int, default=DEFAULT_RUN_TIMEOUT_SECS, metavar="SECS",
                     help=f"run timeout in seconds (default {DEFAULT_RUN_TIMEOUT_SECS}; 0 = the actor's "
                          "default, 3600)")
    run.add_argument("--max-charge-usd", type=float, metavar="USD",
                     help="ask Apify to cap what this run may charge")
    run.add_argument("--actor", default=ACTOR_ID, metavar="ID",
                     help=f"actor to run (default {ACTOR_ID})")
    run.add_argument("--dry-run", action="store_true",
                     help="print the actor input and exit: no token needed, no Apify call, no cost")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _read_sources_file(path: str) -> List[str]:
    with open(path, encoding="utf-8") as handle:
        return [line.strip() for line in handle
                if line.strip() and not line.lstrip().startswith("#")]


def _cell(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else value


def write_rows(rows: Sequence[Dict[str, Any]], fmt: str, handle: IO[str]) -> None:
    if fmt == "json":
        json.dump(list(rows), handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    elif fmt == "jsonl":
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    elif fmt == "csv":
        columns: List[str] = []
        for row in rows:
            for key in row:
                if key not in columns:
                    columns.append(key)
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _cell(row.get(key)) for key in columns})
    elif fmt == "txt":
        for row in rows:
            if row.get("status") != DELIVERED or not row.get("transcript"):
                continue
            title = row.get("title") or row.get("video_id") or ""
            handle.write(f"# {title}\n{row.get('url') or ''}\n\n{row['transcript']}\n\n")
    else:  # pragma: no cover - argparse restricts the choices
        raise ValueError(fmt)


def save_files(rows: Sequence[Dict[str, Any]], directory: str) -> int:
    """Write <video_id>.txt (+ .srt/.vtt) for each delivered row. Returns files written."""
    os.makedirs(directory, exist_ok=True)
    written = 0
    for row in rows:
        video_id = row.get("video_id") or ""
        if row.get("status") != DELIVERED or not _VIDEO_ID.match(video_id):
            continue
        if row.get("transcript"):
            with open(os.path.join(directory, f"{video_id}.txt"), "w", encoding="utf-8") as handle:
                handle.write(row["transcript"] + "\n")
            written += 1
        for column, extension in _SAVE_EXTRA:
            if row.get(column):
                with open(os.path.join(directory, f"{video_id}.{extension}"), "w",
                          encoding="utf-8") as handle:
                    handle.write(row[column])
                written += 1
    return written


def summarize(result: RunResult) -> str:
    counts = Counter(row.get("status") or "unknown" for row in result.items)
    delivered = counts.pop(DELIVERED, 0)
    text = f"{delivered} transcript{'s' if delivered != 1 else ''} delivered"
    if counts:
        details = ", ".join(f"{status} {count}" for status, count in counts.most_common())
        text += f"; not delivered and not charged: {details}"
    return text


def main(argv: Optional[Sequence[str]] = None, *, client_factory=TranscriptClient,
         stdout: Optional[IO[str]] = None, stderr: Optional[IO[str]] = None) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)

    def say(message: str) -> None:
        if not args.quiet:
            print(message, file=stderr)

    sources = list(args.sources)
    if args.sources_file:
        try:
            sources += _read_sources_file(args.sources_file)
        except OSError as exc:
            print(f"error: cannot read {args.sources_file}: {exc.strerror or exc}", file=stderr)
            return EXIT_USAGE
    if args.save_dir and args.view:
        print("error: --save-dir needs the full rows; drop --view", file=stderr)
        return EXIT_USAGE
    try:
        run_input = build_input(
            sources, args.keyword,
            per_source=args.per_source,
            max_videos=args.max_videos,
            languages=[] if args.any_language else args.languages,
            language_fallback=not args.no_fallback,
            caption_type=args.caption_type,
            formats=args.formats,
            channel_tabs=args.tabs,
            include_metadata=not args.no_metadata,
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=stderr)
        return EXIT_USAGE

    if args.dry_run:
        json.dump(run_input, stdout, ensure_ascii=False, indent=2)
        stdout.write("\n")
        return EXIT_OK

    try:
        client = client_factory(actor_id=args.actor)
    except MissingTokenError as exc:
        print(f"error: {exc}", file=stderr)
        return EXIT_USAGE

    def on_status(run: Dict[str, Any]) -> None:
        status = run.get("status")
        line = f"run {run.get('id')}: {status}"
        if status in TERMINAL_STATUSES and run.get("statusMessage"):
            line += f" - {run['statusMessage']}"
        say(line)

    try:
        result = client.run(run_input,
                            timeout_secs=args.timeout or None,
                            max_total_charge_usd=args.max_charge_usd,
                            view=args.view,
                            on_status=on_status)
    except KeyboardInterrupt:
        print("interrupted: the run keeps going on Apify; see https://console.apify.com/actors/runs",
              file=stderr)
        return EXIT_INTERRUPTED
    except ApifyError as exc:
        print(f"error: {exc}", file=stderr)
        return EXIT_API_ERROR

    say(f"{summarize(result)}. Run: {result.console_url}")
    if args.output:
        newline = "" if args.format == "csv" else None
        with open(args.output, "w", encoding="utf-8", newline=newline) as handle:
            write_rows(result.items, args.format, handle)
        say(f"wrote {len(result.items)} rows to {args.output}")
    else:
        write_rows(result.items, args.format, stdout)
    if args.save_dir:
        count = save_files(result.items, args.save_dir)
        say(f"saved {count} file{'s' if count != 1 else ''} in {args.save_dir}")
    return EXIT_OK if result.succeeded else EXIT_RUN_NOT_SUCCEEDED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
