"""Stands in for ``padbridge camera``: notes what it gets, says what the test orders."""

import json
import sys
import threading
import time
from pathlib import Path

out, orders = Path(sys.argv[1]), Path(sys.argv[2])


def note(kind, value):
    with out.open("a") as f:
        f.write(json.dumps([kind, value]) + "\n")


def say():
    done = 0
    while True:
        lines = orders.read_text().splitlines() if orders.exists() else []
        for line in lines[done:]:
            print(line, flush=True)
        done = len(lines)
        time.sleep(0.02)


threading.Thread(target=say, daemon=True).start()
print("ready", flush=True)
while len(head := sys.stdin.buffer.read(4)) == 4:
    size = int.from_bytes(head, "big")
    data = sys.stdin.buffer.read(size & 0x7FFFFFFF)
    if size >> 31:
        for item in json.loads(data).items():
            note(*item)
    else:
        note("unit", data.hex())
