"""DXF ramp -> CINDER tune -> static shift curve.

Static shift curve: at each primary shift position x (ratio r), the engine rpm
at which the flyweight force equals primary spring + belt axial load:

    omega(x) = sqrt( (F_spring(x) + F_belt(r)) / G(x) ),   G = F_fly / omega^2

G comes from CINDER's own fixed-pivot flyweight map (exact geometry audit
included), the spring from the car's tune, and F_belt(r) from a full-throttle
CINDER run of that car (cars/belt_*.json).

DXF conventions (same as the SolidWorks ramp drawings): inches, x = radial,
y = axial; the ramp starts at point A (its lowest-radius end) and runs toward
the pivot as y increases. LINE/ARC ramps are converted exactly (a short C3
blend at each joint); SPLINE/LWPOLYLINE ramps are fitted with a quintic spline.
"""

from __future__ import annotations

import copy
import io
import json
import math
from pathlib import Path

import ezdxf
import numpy as np
from scipy.interpolate import make_interp_spline

from cinder.contracts import decode_simulation_case_document
from cinder.model.cvt.profiles import (
    C3TransitionSegment,
    CircularSegment,
    LinearSegment,
)

IN = 0.0254
HERE = Path(__file__).resolve().parent
CARS = {
    "26": {"label": "26 car (FD 7.333, spring 73 lb/in, 270 lbf)",
           "tune": "cars/26.json", "belt": "cars/belt_26.json",
           "point_a_axial_in": 1.5, "point_a_radial_in": 0.2776},
    "27_73": {"label": "27 car (FD 9.6, spring 73 lb/in, 270 lbf)",
              "tune": "cars/27_73.json", "belt": "cars/belt_27_73.json",
              "point_a_axial_in": 1.504, "point_a_radial_in": 0.035},
    "27_40": {"label": "27 car (FD 9.6, spring 40 lb/in, 148 lbf)",
              "tune": "cars/27_40.json", "belt": "cars/belt_27_40.json",
              "point_a_axial_in": 1.504, "point_a_radial_in": 0.035},
}
ARM_MASS_KG = 0.013646  # arm only, per flyweight
TOL = 1e-6


# ------------------------------------------------------------------ DXF input
class _Prim:
    def __init__(self, kind, p0, p1, center=None, radius=None):
        if p1[1] < p0[1]:
            p0, p1 = p1, p0
        self.kind, self.p0, self.p1, self.center, self.radius = kind, p0, p1, center, radius

    def radial(self, y):
        if self.kind == "line":
            (x0, y0), (x1, y1) = self.p0, self.p1
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
        cx, cy = self.center
        d = math.sqrt(max(self.radius ** 2 - (y - cy) ** 2, 0.0))
        sign = 1.0 if (self.p0[0] + self.p1[0]) / 2 - cx > 0 else -1.0
        return cx + sign * d

    def slope(self, y):
        if self.kind == "line":
            (x0, y0), (x1, y1) = self.p0, self.p1
            return (x1 - x0) / (y1 - y0)
        cx, cy = self.center
        return -(y - cy) / (self.radial(y) - cx)


def _segment(prim, y0, y1):
    length = (y1 - y0) * IN
    a0 = math.degrees(math.atan(prim.slope(y0)))
    a1 = math.degrees(math.atan(prim.slope(y1)))
    if prim.kind == "line":
        return LinearSegment(length=length, angle_degrees=a0)
    return CircularSegment(length=length, angle_start_degrees=a0, angle_end_degrees=a1,
                           quadrant=2 if a0 >= a1 else 4)


def _chain_from_spline(xi, h, n_knots=61):
    spl = make_interp_spline(xi, h, k=5)
    knots = np.linspace(0, xi[-1], n_knots)
    d1, d2, d3 = (spl.derivative(k)(knots) for k in (1, 2, 3))
    return [C3TransitionSegment(length=b - a, slope_start=d1[i], curvature_start=d2[i],
                                third_derivative_start=d3[i], slope_end=d1[i + 1],
                                curvature_end=d2[i + 1], third_derivative_end=d3[i + 1])
            for i, (a, b) in enumerate(zip(knots, knots[1:]))]


def ramp_from_dxf(text: str, blend_mm: float = 0.5):
    """Return (segments, info, profile points in inches) from DXF text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    doc = ezdxf.read(io.StringIO(text))
    msp = doc.modelspace()
    curves = []
    for e in msp:
        t = e.dxftype()
        if t == "LWPOLYLINE":
            curves.append([tuple(p[:2]) for p in e.get_points()])
        elif t == "POLYLINE":
            curves.append([tuple(v.dxf.location)[:2] for v in e.vertices])
        elif t == "SPLINE":
            pts = list(e.fit_points) or [tuple(p)[:2] for p in e.flattening(0.0002)]
            curves.append([tuple(p)[:2] for p in pts])
    if curves:  # spline / polyline ramp
        pts = max(curves, key=len)
        # drop axis-aligned outline legs at either end
        while len(pts) > 2 and (abs(pts[0][0] - pts[1][0]) < TOL or abs(pts[0][1] - pts[1][1]) < TOL):
            pts = pts[1:]
        while len(pts) > 2 and (abs(pts[-1][0] - pts[-2][0]) < TOL or abs(pts[-1][1] - pts[-2][1]) < TOL):
            pts = pts[:-1]
        pts = sorted(pts, key=lambda p: p[1])
        if len(pts) < 20:
            raise ValueError("Polyline/spline ramp has too few points (<20). Export it as "
                             "lines and arcs, or as a spline with more fit points.")
        y = np.array([p[1] for p in pts]); x = np.array([p[0] for p in pts])
        if np.any(np.diff(y) <= 0):
            raise ValueError("Ramp curve doubles back in y (axial); check orientation.")
        if x[-1] < x[0]:
            raise ValueError("Ramp falls radially along +y; expected x radial, y axial, A at low radius.")
        xi = (y - y[0]) * IN; h = (x - x[0]) * IN
        segs = _chain_from_spline(xi, h)
        prof = list(zip((y - y[0]).tolist(), (x - x[0]).tolist()))
        desc = f"spline/polyline, {len(pts)} points"
        return segs, desc, prof

    prims = []
    for e in msp:
        t = e.dxftype()
        if t == "LINE":
            p0, p1 = tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]
            if abs(p0[0] - p1[0]) < TOL or abs(p0[1] - p1[1]) < TOL:
                continue
            prims.append(_Prim("line", p0, p1))
        elif t == "ARC":
            c, r = tuple(e.dxf.center)[:2], e.dxf.radius
            a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
            prims.append(_Prim("arc", (c[0] + r * math.cos(a0), c[1] + r * math.sin(a0)),
                               (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1)), c, r))
    if not prims:
        raise ValueError("No ramp found: need LINE/ARC entities (non axis-aligned), a SPLINE or an LWPOLYLINE.")
    # drop slivers (e.g. tiny export artefacts) shorter than 0.001" axially
    SLIVER = 0.001
    prims = [p for p in prims if p.p1[1] - p.p0[1] >= SLIVER]
    if not prims:
        raise ValueError("Every ramp entity is shorter than 0.001\" axially.")
    prims.sort(key=lambda p: p.p0[1])
    for a, b in zip(prims, prims[1:]):
        if math.dist(a.p1, b.p0) > max(1e-4, 1.5 * SLIVER):
            raise ValueError(
                f"Ramp entities are not connected near axial y={a.p1[1]:.4f} in "
                f"(gap {math.dist(a.p1, b.p0):.4f} in). The ramp must be one chain of "
                "lines/arcs running in +y.")
    if prims[0].radial(prims[0].p0[1]) > prims[-1].radial(prims[-1].p1[1]):
        raise ValueError("Ramp falls radially along +y; expected x radial, y axial, A at low radius.")
    # Each joint gets a C3 blend; it eats half its axial length from each
    # neighbour. Short drawn pieces get a shorter blend (at most 45% of the
    # piece per end) instead of failing.
    spans = [p.p1[1] - p.p0[1] for p in prims]
    half_max = blend_mm / 1000 / IN / 2
    halves = [min(half_max, 0.45 * spans[j], 0.45 * spans[j + 1]) for j in range(len(prims) - 1)]
    pieces = []
    for i, p in enumerate(prims):
        y0 = p.p0[1] + (halves[i - 1] if i > 0 else 0.0)
        y1 = p.p1[1] - (halves[i] if i < len(prims) - 1 else 0.0)
        pieces.append(_segment(p, y0, y1))
    segs = [pieces[0]]
    for j, (left, right) in enumerate(zip(pieces, pieces[1:])):
        segs.append(C3TransitionSegment.between_segments(left=left, right=right, length=2 * halves[j] * IN))
        segs.append(right)
    shortest = min(spans)
    y0, x0 = prims[0].p0[1], prims[0].radial(prims[0].p0[1])
    prof = []
    for p in prims:
        for k in range(21):
            y = p.p0[1] + (p.p1[1] - p.p0[1]) * k / 20
            prof.append((y - y0, p.radial(y) - x0))
    desc = f"{len(prims)} lines/arcs"
    if min(halves, default=half_max) < half_max - 1e-12:
        desc += (f"; joint blends shortened to {2 * min(halves) * 25.4:.2f} mm because the shortest "
                 f"piece is {shortest:.4f} in axially")
    return segs, desc, prof


def _encode(seg):
    if isinstance(seg, LinearSegment):
        return {"kind": "linear_segment", "length_m": seg.length, "angle_rad": math.radians(seg.angle_degrees)}
    if isinstance(seg, CircularSegment):
        return {"kind": "circular_segment", "length_m": seg.length,
                "angle_start_rad": math.radians(seg.angle_start_degrees),
                "angle_end_rad": math.radians(seg.angle_end_degrees), "quadrant": seg.quadrant}
    return {"kind": "c3_transition_segment", "length_m": seg.length,
            "slope_start": seg.slope_start, "curvature_start_per_m": seg.curvature_start,
            "third_derivative_start_per_m2": seg.third_derivative_start,
            "slope_end": seg.slope_end, "curvature_end_per_m": seg.curvature_end,
            "third_derivative_end_per_m2": seg.third_derivative_end}


# ------------------------------------------------------------- tune + curve
def build_tune(car: str, segs, roller_mm: float, tip_g: float, a_axial_in: float, a_radial_in: float):
    doc = json.loads((HERE / CARS[car]["tune"]).read_text())
    comp = doc["assembly"]["pulleys"]["primary"]["components"][0]
    g = comp["geometry"]
    g["roller_radius_m"] = roller_mm / 2000
    g["ramp_reference_axial_position_m"] = g["pivot_axial_position_m"] + a_axial_in * IN
    g["ramp_reference_radius_m"] = g["pivot_radius_m"] + a_radial_in * IN
    g["ramp_profile"] = {"kind": "piecewise_ramp", "segments": [_encode(s) for s in segs]}
    L = g["arm_length_m"]; mt = tip_g / 1000
    comp["mass_geometry"].update(
        mass_per_flyweight_kg=ARM_MASS_KG + mt,
        first_moment_u_kg_m=ARM_MASS_KG * L / 2 + mt * L,
        second_moment_u_kg_m2=ARM_MASS_KG * L * L / 3 + mt * L * L)
    return doc


def shift_curve(car: str, doc: dict, n: int = 300) -> dict:
    try:
        dec = decode_simulation_case_document(doc)
    except Exception as exc:  # CINDER's audit text is the most useful message
        msg = str(exc)
        if "cannot be continued" in msg:
            msg += ("\n\nHint: the roller runs off the end of the ramp before full shift. "
                    "Lengthen the ramp, or check point A and that the DXF is in inches.")
        elif "penetrates" in msg:
            msg += ("\n\nHint: the roller is too big for a concave curve on this ramp "
                    "(roller radius larger than the curve radius).")
        raise ValueError(msg) from None
    fmap = dec.plant.primary_actuator.force_laws[0].inertia_map.flyweight_map
    geo = dec.plant.geometry
    a = doc["assembly"]
    dz, smax = a["geometry"]["deadzone_shift_m"], fmap.axial_position_max
    sp = next(c for c in a["pulleys"]["primary"]["components"] if c["kind"] == "axial_spring")
    spring = lambda x: sp["stiffness_N_per_m"] * (sp["initial_compression_m"] + sp["compression_per_axial_position"] * x)
    belt = json.loads((HERE / CARS[car]["belt"]).read_text())
    br, bf = np.array(belt["ratio"]), np.array(belt["belt_axial_force_N"])
    fd = doc["shaft_boundaries"]["secondary"]["final_drive"]["reduction_ratio"]
    wheel = doc["shaft_boundaries"]["secondary"]["final_drive"]["wheel_radius_m"]
    G = lambda x: 0.5 * fmap.evaluate(min(max(x, 0.0), smax)).shaft_inertia_gradient
    K = 60 / (2 * math.pi)
    mph = lambda rpm, ratio: rpm / (ratio * fd) * 2 * math.pi * wheel / 60 * 2.23694

    xs = np.linspace(dz + 1e-5, smax, n)
    ratio = np.array([(lambda p: p.secondary.effective / p.primary.effective)(geo.evaluate(x)) for x in xs])
    Gx = np.array([G(x) for x in xs])
    w = np.sqrt([(spring(x) + np.interp(r, br, bf)) / g for x, r, g in zip(xs, ratio, Gx)]) * K
    eng = math.sqrt(spring(0.0) / G(0.0)) * K
    r_low = ratio[0]
    # full curve incl. engagement + low-gear line
    prim = [eng, eng, w[0]] + w.tolist()
    rr = [r_low, r_low, r_low] + ratio.tolist()
    sec = [0.0, eng / r_low, w[0] / r_low] + (w / ratio).tolist()
    speed = [0.0, mph(eng, r_low), mph(w[0], r_low)] + [mph(p, r) for p, r in zip(w, ratio)]
    xf = np.linspace(0, smax, 120)
    force = [G(x) * (3000 / K) ** 2 for x in xf]
    return {
        "primary_rpm": prim, "secondary_rpm": sec, "speed_mph": speed, "ratio": rr,
        "overall_ratio": [r * fd for r in rr],
        "force_shift_in": (xf / IN).tolist(), "force_3000rpm_N": force,
        "summary": {
            "engage_rpm": eng, "shiftout_rpm": float(w[0]), "shiftout_mph": mph(w[0], r_low),
            "end_rpm": float(w[-1]), "low_ratio": float(r_low), "top_ratio": float(ratio[-1]),
            "final_drive": fd, "travel_in": smax / IN,
        },
    }


def process(dxf_text: str, car: str, roller_mm: float, tip_g: float,
            a_axial_in: float, a_radial_in: float) -> dict:
    segs, desc, prof = ramp_from_dxf(dxf_text)
    doc = build_tune(car, segs, roller_mm, tip_g, a_axial_in, a_radial_in)
    curve = shift_curve(car, doc)
    slopes = [math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) for a, b in zip(prof, prof[1:]) if b[0] - a[0] > 1e-6]
    curve["ramp"] = {"description": desc, "length_in": prof[-1][0], "rise_in": prof[-1][1],
                     "angle_min_deg": min(slopes), "angle_max_deg": max(slopes),
                     "profile_axial_in": [p[0] for p in prof], "profile_radial_in": [p[1] for p in prof]}
    return {"curve": curve, "tune": doc}
