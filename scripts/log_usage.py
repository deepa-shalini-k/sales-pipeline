"""Stop hook: record tokens, cache hits, model and latency for the stage that just ran."""
import datetime as dt
import json
import sys
import time
from pathlib import Path

import core


def usage_since(transcript, started):
    """Sum each model reply once; a streamed reply is written to the transcript several times."""
    replies = {}
    with open(transcript, encoding="utf-8") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
                message = entry["message"]
                stamp = dt.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
                if stamp >= started and message.get("usage"):
                    replies[message.get("id") or entry["uuid"]] = (message.get("model"), message["usage"])
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    totals = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    for _, usage in replies.values():
        for key in totals:
            totals[key] += usage.get(key) or 0
    totals["models"] = sorted({m for m, _ in replies.values() if m})
    totals["model_calls"] = len(replies)
    return totals


def main():
    marker = core.home() / "data" / ".run.json"
    if not marker.exists():
        return
    hook = json.load(sys.stdin)
    run = core.read_json(marker)
    record = {"date": dt.datetime.now().isoformat(timespec="seconds"), "stage": run["stage"],
              "latency_seconds": round(time.time() - run["started"], 1),
              **usage_since(hook["transcript_path"], run["started"])}
    folder = core.home() / "data" / Path(run["config"]).name
    folder.mkdir(parents=True, exist_ok=True)
    core.append_jsonl(folder / "runs.jsonl", record)
    marker.unlink()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # logging must never block the session
        print(f"usage logging skipped: {exc}", file=sys.stderr)
