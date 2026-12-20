"""Turn the actor's chunks into one JSONL record per chunk, ready for an embedding pipeline.

Run the actor with chunkSize set (for example --chunk-size 2000), save the rows as JSON or
JSONL, then:

    python examples/rag_chunks_to_jsonl.py rows.json > chunks.jsonl

Each output line: {"id", "text", "metadata": {video_id, title, channel, published_at,
start, end, url}}. The url opens the video at the second the chunk starts, so an answer
built from a chunk can cite the exact moment. Standard library only.
"""

import json
import sys


def read_rows(path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read().strip()
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def chunk_records(rows):
    for row in rows:
        if row.get("status") != "ok":
            continue
        for chunk in row.get("chunks") or []:
            yield {
                "id": f"{row['video_id']}-{chunk['index']}",
                "text": chunk["text"],
                "metadata": {
                    "video_id": row["video_id"],
                    "title": row.get("title"),
                    "channel": row.get("channel_name"),
                    "published_at": row.get("published_at"),
                    "start": chunk["start"],
                    "end": chunk["end"],
                    "url": chunk["url"],
                },
            }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python examples/rag_chunks_to_jsonl.py rows.json > chunks.jsonl")
    count = 0
    for record in chunk_records(read_rows(sys.argv[1])):
        print(json.dumps(record, ensure_ascii=False))
        count += 1
    print(f"{count} chunks", file=sys.stderr)
