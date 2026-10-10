import datetime as dt
import json
import sys


def log(event: str, **fields):
    record = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(), "event": event, **fields}
    sys.stdout.write(json.dumps(record, default=str) + "\n")
    sys.stdout.flush()
