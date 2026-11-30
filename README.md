# CVT shift-curve tool (localhost)

A small local web app with the 26 and 27 cars loaded. Upload ramp DXFs to
either car, see the shift curve, save every ramp, and overlay as many as you
like. It uses the `cinder-cvt` pip package (the model behind
cvt.kaiarseneau.dev) on your own machine.

## Start (one command)

Needs Python 3.10+ installed. Copy this whole `shift-curve-app` folder to your
computer, then:

- **Windows:** double-click `start.bat` (or run `start.bat` in a terminal)
- **macOS / Linux:** `bash start.sh`

The first run creates a `.venv` and installs `cinder-cvt`, `ezdxf`, `numpy`
and `scipy` (about a minute). Then your browser opens at
http://127.0.0.1:8765. Stop it with Ctrl+C. To use a different port, run
`bash start.sh 8800` (or `start.bat 8800`). Add `--no-browser` to skip
opening the browser.

## Using it

1. **Add a ramp:** give it a name, pick the car, choose the DXF, and check the
   roller diameter, tip mass and point A. Point A is filled in with the car's
   value when you pick the car. Press *Compute and save*. It takes about
   10–20 s.
2. **Saved ramps:** tick ramps to overlay them. Each ramp keeps its colour.
   *DXF* downloads the original file, and ✕ deletes the ramp (click twice).
3. **Charts:**
   - The shift curve shows primary rpm against vehicle speed, secondary rpm,
     overall ratio or CVT ratio.
   - Flyweight force at 3000 rpm vs shift.
   - Ramp profiles relative to the pivot.
   - A summary table for the ticked ramps.

If CINDER rejects a geometry, the page shows its audit message and a hint.
Two common ones: the roller runs off the end of the ramp, or the roller is
too big for a concave curve.

## Cars

| Car | Final drive | Primary spring | Travel | Point A (axial / radial, in) |
|---|---|---|---|---|
| 26 | 7.333 | 73 lb/in, 270 lbf preload | 0.74" | 1.5 / 0.2776 |
| 27 (73 lb/in) | 9.6 | 73 lb/in, 270 lbf | 0.965" | 1.504 / 0.035 |
| 27 (40 lb/in) | 9.6 | 40 lb/in, 148 lbf (same installed length) | 0.965" | 1.504 / 0.035 |

Everything else (belts, sheaves, masses, secondary) is in `cars/*.json`, which
are CINDER tune files. The 73 lb/in spring and the secondary are the CINDER
example values, not measured. If you get the real values, edit
`stiffness_N_per_m` / `initial_compression_m` in those files.

## DXF format

The DXF uses the same frame as the SolidWorks ramp drawings: **inches, x =
radial, y = axial**, with the ramp starting at point A (its low-radius end) and
running toward the pivot as y increases. Two kinds of ramp are accepted:

- **LINE + ARC ramps** are converted exactly. Axis-aligned lines are treated
  as the block outline and ignored, and a 0.5 mm smoothing blend is added at
  each joint.
- **SPLINE or LWPOLYLINE ramps** (like the matched ramps Claude generated)
  need at least 20 points.

Point A's position relative to the pivot is not in the DXF, so enter it in
the form.

## What the curve means

For each shift position, the curve shows the engine rpm at which flyweight
force = primary spring force + belt axial load. The flyweight force comes from
CINDER's fixed-pivot map. The belt load per ratio comes from a full-throttle
CINDER run of that car (`cars/belt_*.json`), so a ramp doesn't have to make
the launch sim shift for its curve to show. A falling stretch on the curve
means the sheave snaps through that region. Engagement is the rpm where the
flyweights first beat the spring preload.

## Files

- `app.py`: the local server (Python standard library).
- `engine.py`: DXF → CINDER tune → shift curve.
- `static/index.html`: the page. Chart.js is bundled, so the app works
  offline.
- `cars/`: car tunes and belt-load tables.
- `seed/`: the bundled ramps, loaded on first start by `seed.py`.
- `data/ramps/<id>/`: each saved ramp. It holds the original DXF, the
  computed curve (`ramp.json`) and the full CINDER tune (`tune.json`), which
  you can run with `../run_tune.py`.
