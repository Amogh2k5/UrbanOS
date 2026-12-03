"""Load the slow pages once before a demo, so the first visitor does not wait.

Run it with the backend already started:  python scripts/warm_demo.py
It only calls the backend's own endpoints, the same ones the pages call.
Cached results expire, so run it shortly before showing the app.
"""
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
PATHS = [
    "/api/overview/city",
    "/api/planning/housing/report",
    "/api/planning/land/overview",
    "/api/water/overview",
    "/api/waste/overview",
    "/api/city/report",
    # Needs the traffic history loaded; rerun if this one fails just after a start.
    "/api/mobility/traffic/predict",
    # Read again last: the first pass fills the caches this one uses.
    "/api/overview/city",
]


def main() -> int:
    failed = 0
    for path in PATHS:
        started = time.monotonic()
        try:
            with urllib.request.urlopen(BASE + path, timeout=180) as response:
                response.read()
            result = "ok"
        except Exception as exc:  # report every failure, keep going
            result = f"FAILED ({exc})"
            failed += 1
        print(f"{path:35s} {time.monotonic() - started:6.1f}s  {result}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
