"""Stand-in for `padbridge viewer` in tests: records units, reports like the real one.

argv: display decoder outfile behaviour, where behaviour is "ok", "gone" (exit 3 after the
first unit), "crash" (exit 1 after the first unit the first time it runs), or "input" (one
mouse click after the first unit).
"""

import json
import sys
from pathlib import Path

from padbridge.mirror.viewer import read_units

display, decoder, outfile, behaviour = sys.argv[1:5]
out = Path(outfile)
runs = out.with_suffix(".runs")
run = int(runs.read_text()) + 1 if runs.exists() else 1
runs.write_text(str(run))
print("ready", flush=True)
for n, unit in enumerate(read_units(sys.stdin.buffer)):
    with out.open("a") as f:
        f.write(
            json.dumps({"run": run, "decoder": decoder, "display": display, "hex": unit.hex()})
            + "\n"
        )
    if n == 0:
        print("showing 64x64", flush=True)
        if behaviour == "gone":
            print(f"error display {display} disconnected", flush=True)
            sys.exit(3)
        if behaviour == "input":
            print('input {"t":"button","b":1,"down":true,"x":0.5,"y":0.5}', flush=True)
        if behaviour == "crash" and run == 1:
            print("error decoder broke", flush=True)
            sys.exit(1)
