"""Sample the app + database health endpoint on a fixed, monotonic schedule."""

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

p = argparse.ArgumentParser()
p.add_argument("base")
p.add_argument("--samples", type=int, default=30)
p.add_argument("--interval", type=float, default=2)
p.add_argument("--output", type=Path, required=True)
args = p.parse_args()
start = time.monotonic()
rows = []
for index in range(args.samples):
    time.sleep(max(0, start + index * args.interval - time.monotonic()))
    stamp = datetime.now(timezone.utc).isoformat()
    try:
        with urlopen(args.base + "/health", timeout=1.5) as response:
            ok = response.status == 200 and response.read() == b"ok"
    except OSError:
        ok = False
    rows.append({"utc": stamp, "ok": ok})
result = {
    "interval_seconds": args.interval,
    "successful": sum(r["ok"] for r in rows),
    "scheduled": args.samples,
    "probes": rows,
}
args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(
    f"Health checks {result['successful']}/{args.samples} over {time.monotonic() - start:.1f} seconds."
)
