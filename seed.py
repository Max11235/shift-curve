"""Load the bundled ramps into data/ramps (runs automatically on first start)."""
import json, sys
from pathlib import Path
import app

HERE = Path(__file__).resolve().parent
if app.list_ramps() and "--force" not in sys.argv:
    print("Saved ramps already present; skipping seed (use --force to add them again).")
    sys.exit(0)
for item in json.loads((HERE / "seed" / "seed.json").read_text()):
    item = dict(item)
    item["dxf_name"] = item["dxf"]
    item["dxf"] = (HERE / "seed" / item["dxf"]).read_text()
    item["tip_g"] = 125
    try:
        m = app.save_ramp(item)
        s = m["curve"]["summary"]
        print(f"  {m['name']}: engage {s['engage_rpm']:.0f} rpm, shift-out {s['shiftout_rpm']:.0f} rpm")
    except Exception as exc:
        print(f"  {item['name']}: FAILED - {exc}")
