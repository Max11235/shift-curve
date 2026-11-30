"""Local CVT shift-curve tool. Run:  python app.py   then open http://127.0.0.1:8765

Saved ramps live in data/ramps/<id>/ (original DXF, meta + curve JSON, CINDER tune).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import engine

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "ramps"
DATA.mkdir(parents=True, exist_ok=True)
HOST = "127.0.0.1"
PORT = next((int(a) for a in sys.argv[1:] if a.isdigit()), 8765)
LOCK = threading.Lock()


def list_ramps():
    out = []
    for d in sorted(DATA.iterdir()):
        f = d / "ramp.json"
        if f.exists():
            out.append(json.loads(f.read_text()))
    return sorted(out, key=lambda r: r["created"])


def save_ramp(payload: dict) -> dict:
    name = (payload.get("name") or "").strip() or "ramp"
    car = payload["car"]
    if car not in engine.CARS:
        raise ValueError(f"Unknown car {car!r}.")
    roller = float(payload.get("roller_mm") or 13.0)
    tip = float(payload.get("tip_g") or 125.0)
    a_ax = float(payload.get("point_a_axial_in") or engine.CARS[car]["point_a_axial_in"])
    a_rad = float(payload.get("point_a_radial_in") if payload.get("point_a_radial_in") not in (None, "")
                  else engine.CARS[car]["point_a_radial_in"])
    res = engine.process(payload["dxf"], car, roller, tip, a_ax, a_rad)
    with LOCK:
        existing = list_ramps()
        rid = time.strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"[^A-Za-z0-9]+", "-", name)[:40]
        color = len(existing)
    d = DATA / rid
    d.mkdir()
    (d / "ramp.dxf").write_text(payload["dxf"])
    (d / "tune.json").write_text(json.dumps(res["tune"]))
    meta = {"id": rid, "name": name, "car": car, "car_label": engine.CARS[car]["label"],
            "roller_mm": roller, "tip_g": tip, "point_a_axial_in": a_ax, "point_a_radial_in": a_rad,
            "dxf_name": payload.get("dxf_name", ""), "created": time.time(), "color_index": color,
            "curve": res["curve"]}
    (d / "ramp.json").write_text(json.dumps(meta))
    return meta


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, (HERE / "static" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/static/chart.umd.js":
            return self._send(200, (HERE / "static" / "chart.umd.js").read_bytes(), "text/javascript")
        if self.path == "/api/cars":
            return self._send(200, engine.CARS)
        if self.path == "/api/ramps":
            return self._send(200, list_ramps())
        m = re.fullmatch(r"/api/ramps/([\w.-]+)/(dxf|tune)", self.path)
        if m and (DATA / m[1]).is_dir():
            f = DATA / m[1] / ("ramp.dxf" if m[2] == "dxf" else "tune.json")
            return self._send(200, f.read_bytes(), "application/octet-stream")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/ramps":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(n))
            self._send(200, save_ramp(payload))
        except Exception as exc:
            traceback.print_exc()
            self._send(400, {"error": str(exc)})

    def do_DELETE(self):
        m = re.fullmatch(r"/api/ramps/([\w.-]+)", self.path)
        if m and (DATA / m[1]).is_dir():
            shutil.rmtree(DATA / m[1])
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not found"})


if __name__ == "__main__":
    url = f"http://{HOST}:{PORT}"
    print(f"CVT shift-curve tool running at {url}  (Ctrl+C to stop)")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
