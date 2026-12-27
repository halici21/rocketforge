"""The engine as an interactive 3D scene. Everything drawn is read from the files the solvers wrote.

    .venv-qt612-prod/Scripts/python.exe experiments/engine_hardware_3d/scene.py
    ... scene.py --tour FOLDER      (tries the pointer and saves a picture of each view)

Scene axes in millimetres: y is up along the engine, the section plane is z = 0.
"""
from __future__ import annotations

import json
import math
import os
import pathlib
import sys
import time

import numpy as np
import shiboken6
from PySide6.QtCore import QByteArray, QObject, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QVector3D
from PySide6.QtQuick import QQuickView
from PySide6.QtQuick3D import QQuick3DGeometry

HERE = pathlib.Path(__file__).resolve().parent
read = lambda n: json.loads((HERE / n).read_text(encoding="utf-8"))  # noqa: E731
E, G = read("engine.json"), read("layout.json")
D, F = dict(np.load(HERE / "parts.npz")), dict(np.load(HERE / "field.npz"))
S, M, BAR, TAU = E["stated"], 1.0e3, 1.0e5, 2 * math.pi
ST = np.array(sorted(E["stations"]))                                 # x, Twg, Twc, Tc, p, V, q, width
SZ = -ST[:, 0] * M                                                   # height of each station, falling
at = lambda col, h: np.interp(-np.asarray(h, float), -SZ, ST[:, col])   # noqa: E731
SPEED = [(24, 32, 92), (40, 98, 200), (38, 170, 205), (110, 214, 130), (240, 220, 70), (246, 140, 40), (205, 40, 30)]
HEAT = [(30, 12, 60), (110, 24, 108), (188, 55, 84), (240, 110, 32), (252, 180, 30), (252, 250, 170)]
COLD = [(34, 70, 200), (40, 150, 225), (60, 200, 170), (200, 215, 80), (248, 150, 50)]
GAS = dict(speed=("Flow speed", "m/s", 1.0, 0.0, 3000.0, SPEED), temperature=("Gas temperature", "K", 1.0, 1200.0, 3400.0, HEAT),
           mach=("Mach number", "", 1.0, 0.0, 4.0, SPEED), pressure=("Pressure", "bar", 1 / BAR, 0.0, 40.0, COLD))
COOL_RANGE, WALL_RANGE = (S["coolant_inlet"], math.ceil(E["coolant_outlet"] / 20) * 20.0), (300.0, 800.0)


def paint(value, lo, hi, stops, alpha=1.0):
    """Linear-light RGBA of a scale."""
    s = np.array(stops) / 255.0
    f = np.clip((np.asarray(value, float) - lo) / (hi - lo), 0, 1) * (len(s) - 1)
    i = np.minimum(f.astype(int), len(s) - 2)
    c = s[i] + (s[i + 1] - s[i]) * (f - i)[..., None]
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.concatenate([c, np.full(c.shape[:-1] + (1,), alpha)], -1)


def scene(p):
    """Engine axes (z up) to scene axes (y up)."""
    p = np.asarray(p, float).reshape(-1, 3)
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], 1)


def geometry(p, n=None, c=None, uv=None, tri=None, lines=False):
    p = scene(p)
    n = np.zeros_like(p) if n is None else scene(n)
    c = np.ones((len(p), 4)) if c is None else np.asarray(c).reshape(-1, 4)
    uv = np.zeros((len(p), 2)) if uv is None else np.asarray(uv).reshape(-1, 2)
    q, A = QQuick3DGeometry(), QQuick3DGeometry.Attribute
    q.setVertexData(QByteArray(np.hstack([p, n, c, uv]).astype(np.float32).tobytes()))
    q.setStride(48)
    q.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Lines if lines else QQuick3DGeometry.PrimitiveType.Triangles)
    for semantic, offset in ((A.PositionSemantic, 0), (A.NormalSemantic, 12), (A.ColorSemantic, 24), (A.TexCoord0Semantic, 40)):
        q.addAttribute(semantic, offset, A.F32Type)
    if tri is not None:
        q.setIndexData(QByteArray(np.asarray(tri, np.uint32).tobytes()))
        q.addAttribute(A.IndexSemantic, 0, A.U32Type)
    q.setBounds(QVector3D(*map(float, p.min(0))), QVector3D(*map(float, p.max(0))))
    return q


class Sheets:
    """Grids of points gathered into one geometry."""

    def __init__(self):
        self.p, self.n, self.c, self.uv, self.t, self.k = [], [], [], [], [], 0

    def add(self, P, C=None, UV=None, N=None, outward=None):
        """``P`` is (rows, columns, 3). ``outward`` picks the side of the computed normal."""
        a, b = P.shape[:2]
        if N is None:
            N = np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1))
            N /= np.linalg.norm(N, axis=-1, keepdims=True) + 1e-12
            if outward is not None and (N * outward).sum() < 0:
                N = -N
        i = (np.arange(a - 1)[:, None] * b + np.arange(b - 1)).ravel()
        t = np.stack([i, i + b, i + 1, i + 1, i + b, i + b + 1], 1)
        q = P.reshape(-1, 3)
        face = np.cross(q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]])
        if (face * N.reshape(-1, 3)[t[:, 0]]).sum() < 0:
            t = t[:, [0, 2, 1, 3, 5, 4]]
        self.p.append(q), self.n.append(np.broadcast_to(N, P.shape).reshape(-1, 3))
        self.c.append(np.ones((len(q), 4)) if C is None else np.broadcast_to(C, (a, b, 4)).reshape(-1, 4))
        self.uv.append(np.zeros((len(q), 2)) if UV is None else np.asarray(UV).reshape(-1, 2))
        self.t.append(t.ravel() + self.k)
        self.k += len(q)

    def geometry(self):
        return geometry(*(np.vstack(v) for v in (self.p, self.n, self.c, self.uv)), np.concatenate(self.t))


def ring(r, z, angles):
    """(stations, angles, 3); ``r`` and ``z`` may vary along the stations."""
    r, z = np.broadcast_arrays(np.asarray(r, float), np.asarray(z, float))
    a = np.asarray(angles, float)
    a = np.broadcast_to(a, (len(r), a.shape[-1]))
    return np.stack([r[:, None] * np.cos(a), r[:, None] * np.sin(a), np.repeat(z[:, None], a.shape[1], 1)], -1)


radial = lambda P: np.concatenate([P[..., :2], 0 * P[..., 2:]], -1)  # noqa: E731

# ---- the liner: gas wall, milled channels, ribs ----------------------------------------------
z, r, nz, nr, depth = D["liner"].T
grid = np.unique(np.concatenate([np.linspace(z[0], z[-1], 150), np.linspace(-20, 60, 70)]))
r, nz, nr, depth = (np.interp(grid, z, q) for q in (r, nz, nr, depth))
z, skin, rib, N = grid, S["wall"] * M, S["rib"] * M, S["channels"]
floor_r, floor_z = r + nr * skin, z + nz * skin
top_r, top_z = r + nr * (skin + depth), z + nz * (skin + depth)
half_slot = math.pi / N - rib / (2 * floor_r)                        # half a channel, as an angle


def liner(section):
    span = np.linspace(0, math.pi if section else TAU, 97 if section else 193)
    inside, outside, caps = Sheets(), Sheets(), Sheets()
    P = ring(r, z, span)
    heat = paint(at(1, z), *WALL_RANGE, HEAT)[:, None, :]
    inside.add(P, heat, outward=-radial(P))
    for k in range(N // 2 + 1 if section else N):
        mid = TAU * k / N
        lo, hi = mid - half_slot, mid + half_slot
        after = TAU * (k + 1) / N - half_slot
        if section:
            lo, hi, after = np.clip(lo, 0, math.pi), np.clip(hi, 0, math.pi), np.clip(after, 0, math.pi)
        P = ring(floor_r, floor_z, lo[:, None] + (hi - lo)[:, None] * np.linspace(0, 1, 3))
        outside.add(P, outward=radial(P))
        for angle, sign in ((lo, 1), (hi, -1)):
            P = np.stack([ring(floor_r, floor_z, angle[:, None])[:, 0], ring(top_r, top_z, angle[:, None])[:, 0]], 1)
            outside.add(P, outward=sign * np.stack([-np.sin(angle), np.cos(angle), 0 * angle], 1)[:, None, :])
        if not section or k < N // 2:
            P = ring(top_r, top_z, hi[:, None] + (after - hi)[:, None] * np.linspace(0, 1, 3))
            outside.add(P, outward=radial(P))
    for i, down in ((0, -1), (-1, 1)):                               # the two end faces
        P = np.stack([ring(r[[i]], z[[i]], span)[0], ring(floor_r[[i]], z[[i]], span)[0]], 0)
        outside.add(P, N=np.broadcast_to(np.array([0.0, 0.0, down]), P.shape))
    if section:
        for s in (1, -1):
            P = np.stack([np.stack([s * r, 0 * r, z], 1), np.stack([s * floor_r, 0 * r, floor_z], 1)], 1)
            caps.add(P, UV=P[..., [0, 2]] / 4.0, N=np.broadcast_to(np.array([0.0, -1.0, 0.0]), P.shape))
    return inside.geometry(), outside.geometry(), caps.geometry() if section else None


# ---- the coolant and the oxidiser, as volumes ------------------------------------------------
hours = np.linspace(0, TAU, 121)


def fluids():
    cold = lambda t: paint(t, *COOL_RANGE, COLD)                     # noqa: E731
    fuel, marks, lox = Sheets(), Sheets(), Sheets()
    tc, inlet, outlet = at(3, z), cold(S["coolant_inlet"]), cold(E["coolant_outlet"])
    speed = at(5, z)
    travel = np.concatenate([[0], np.cumsum(np.hypot(np.diff(z), np.diff(r)) / M * 2 / (speed[1:] + speed[:-1]))])
    keep = z > G["ring_z"] - 5
    rng = np.random.default_rng(4)
    for k in range(N):
        a = TAU * k / N + np.linspace(-0.96, 0.96, 3) * half_slot[:, None]
        P = ring(floor_r + 0.92 * (top_r - floor_r), floor_z + 0.92 * (top_z - floor_z), a)
        fuel.add(P[keep], cold(tc)[keep][:, None, :], outward=radial(P[keep]))
        Q = ring(top_r + 0.05, top_z + 0.05, a)[keep]
        along = travel[keep] / 0.6e-3 + rng.random()
        marks.add(Q, np.array([1.0, 1.0, 1.0, 0.85]), np.stack([np.repeat(along[:, None], 3, 1), np.repeat([[0, 0.5, 1]], len(Q), 0)], -1))
    turn = np.linspace(0, TAU, 33)
    P = ring(G["ring_r"] + G["bore"] * np.cos(turn), G["ring_z"] + G["bore"] * np.sin(turn), hours)
    fuel.add(P, inlet)
    P = np.stack([np.stack([np.full(33, h), G["pipe"] * np.cos(turn), G["ring_z"] + G["pipe"] * np.sin(turn)], 1)
                  for h in (G["ring_r"], G["reach"] + 45)], 0)
    fuel.add(P, inlet)
    h1, h2, outer, room = G["z_top"], G["z1"], G["outer"], G["room"]
    fuel.add(ring(np.array([outer + 1.4] * 2), np.array([h1, h1 + 5.0]), hours), outlet)
    fuel.add(ring(np.array([outer + 1.4, G["rc"] + 0.5]), np.array([h1 + 5.0] * 2), hours), outlet)
    fuel.add(ring(np.array([room - 0.1] * 2), np.array([h2, G["z2"]]), hours), outlet)
    for h in (h2 + 0.1, G["z2"] - 0.1):
        fuel.add(ring(np.array([0.0, room]), np.array([h] * 2), hours), outlet)
    for k in range(24):
        a = TAU * (k + 0.5) / 24
        p0, p1 = (np.array([q * math.cos(a), q * math.sin(a), h]) for q, h in ((outer - 0.5, h1 + 2), (room - 4, h2 + G["cavity"] / 2)))
        d = (p1 - p0) / np.linalg.norm(p1 - p0)
        side = np.array([-math.sin(a), math.cos(a), 0.0])
        up, t = np.cross(d, side), np.linspace(0, TAU, 17)[:, None]
        rim = G["hole"] / 2 * (np.cos(t) * side + np.sin(t) * up)
        fuel.add(np.stack([p0 + rim, p1 + rim]), outlet)
    blue = paint(0.5, 0, 1, [(70, 150, 235), (70, 150, 235)])
    for cx, cy in D["spots"]:
        for q, h0, h, sheet, tint in ((G["sleeve"], h1, h2, fuel, outlet), (G["post"], h1 + 1.5, G["z3"] + 3, lox, blue)):
            P = ring(np.array([q, q]), np.array([h0, h]), np.linspace(0, TAU, 17))
            sheet.add(P + (cx, cy, 0), tint)
    q = np.linspace(0, math.acos(G["lox"] / G["rc"]), 30)
    prof = np.concatenate([[[0, G["z3"] + 0.2], [G["rc"], G["z3"] + 0.2]],
                           np.stack([G["rc"] * np.cos(q), G["z3"] + 3 + G["rise"] * np.sin(q)], 1), [[G["lox"], G["neck"] + 50]]])
    lox.add(ring(prof[:, 0], prof[:, 1], hours), blue)
    return fuel.geometry(), marks.geometry(), lox.geometry()


# ---- the gas on the section plane ------------------------------------------------------------
FX, EDGE = -F["x"] * M, F["edge"] * M                                # height, edge radius
FN = F["speed"].shape[1]
MID = (np.arange(FN) + 0.5) / FN


def gas_side(name, side):
    label, unit, scale, lo, hi, stops = GAS[name]
    v = F[name] * scale
    v = np.concatenate([v[:, :1], v, v[:, -1:]], 1)
    h = np.concatenate([[0], MID, [1]])
    P = np.stack([side * EDGE[:, None] * h, np.full((len(FX), FN + 2), 0.0), np.repeat(FX[:, None], FN + 2, 1)], -1)
    sheet = Sheets()
    sheet.add(P, paint(v, lo, hi, stops), N=np.broadcast_to(np.array([0.0, -1.0, 0.0]), P.shape))
    return sheet.geometry()


def streamlines(count=11):
    """Lines with equal mass flow between neighbours; the marks use the gas's own travel time."""
    faces = np.linspace(0, 1, FN + 1)
    flux = F["pressure"] / F["temperature"] * F["speed"] * np.cos(F["angle"]) * (faces[1:] ** 2 - faces[:-1] ** 2)
    inside = np.concatenate([np.zeros((len(FX), 1)), np.cumsum(flux, 1)], 1)
    inside /= inside[:, -1:]
    sheet, faint, rng = Sheets(), [], np.random.default_rng(2)
    for k in range(count):
        share = (k + 0.5) / count
        h = np.array([np.interp(share, inside[i], faces) for i in range(len(FX))])
        q = h * EDGE
        v = np.array([np.interp(h[i], MID, F["speed"][i]) for i in range(len(FX))])
        step = np.hypot(np.diff(FX), np.diff(q)) / M
        time = np.concatenate([[0], np.cumsum(2 * step / (v[1:] + v[:-1]))])
        for side in (1, -1):
            line = np.stack([side * q, 0 * q - 0.35, FX], 1)
            across = np.stack([np.gradient(FX), 0 * q, -np.gradient(side * q)], 1)
            across /= np.linalg.norm(across, axis=1, keepdims=True) + 1e-12
            P = np.stack([line - 0.55 * across, line, line + 0.55 * across], 1)
            along = time / 0.10e-3 + rng.random()
            sheet.add(P, np.array([1.0, 1.0, 1.0, 0.95]), np.stack([np.repeat(along[:, None], 3, 1), np.repeat([[0, 0.5, 1]], len(q), 0)], -1),
                      N=np.broadcast_to(np.array([0.0, -1.0, 0.0]), P.shape))
            faint.append(np.stack([line[:-1], line[1:]], 1).reshape(-1, 3))
    return sheet.geometry(), geometry(np.vstack(faint), lines=True)


# ---- studio light and the hatch of a cut face --------------------------------------------------
def studio(path):
    """A neutral room: a pale ceiling, a darker floor, three soft boxes. Radiance RGBE."""
    H, W = 256, 512
    v, u = np.meshgrid(np.linspace(0, 1, H), np.linspace(0, 1, W), indexing="ij")
    light = 0.62 - 0.42 * v + 0.1 * np.exp(-((v - 0.5) / 0.03) ** 2)
    for cu, cv, w, h, power in ((0.16, 0.30, 0.055, 0.20, 5.5), (0.42, 0.26, 0.10, 0.10, 3.0), (0.71, 0.34, 0.03, 0.24, 6.0), (0.93, 0.40, 0.05, 0.12, 2.0)):
        soft = lambda q, c, s: 1 / (1 + np.exp((np.abs(q - c) - s) / 0.008))  # noqa: E731
        light = light + power * soft(u, cu, w) * soft(v, cv, h)
    rgb = light[..., None] * np.array([1.0, 0.985, 0.965])
    m, e = np.frexp(rgb.max(-1))
    rgbe = np.concatenate([rgb * (m * 256 / rgb.max(-1))[..., None], (e + 128)[..., None]], -1).clip(0, 255).astype(np.uint8)
    with open(path, "wb") as f:
        f.write(f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y {H} +X {W}\n".encode())
        for row in rgbe:
            f.write(bytes([2, 2, W >> 8, W & 255]))
            for k in range(4):
                for i in range(0, W, 128):
                    f.write(bytes([128]) + row[i:i + 128, k].tobytes())


def hatch(path):
    image = QImage(64, 64, QImage.Format.Format_RGB32)
    image.fill(QColor(255, 255, 255))
    q = QPainter(image)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.setPen(QPen(QColor(120, 120, 120), 9))
    for k in (-64, 0, 64):
        q.drawLine(k - 8, 72, k + 72, -8)
    q.end()
    image.save(str(path))


class Engine(QObject):
    """What the page asks for: geometries, and numbers that are read, never computed in QML."""

    def __init__(self):
        super().__init__()
        self.kept = {}
        for name in sorted({k.split(".")[0] for k in D if "." in k}):
            for tag in ("full", "half"):
                P, Nn, C, L = (D[f"{name}.{tag}.{k}"] for k in "PNCL")
                body, cut = C < 0.5, C > 0.5
                self.kept[f"{name}.{tag}"] = geometry(P[body], Nn[body])
                self.kept[f"{name}.{tag}.edge"] = geometry(L, lines=True) if len(L) else None
                self.kept[f"{name}.{tag}.cap"] = geometry(P[cut], Nn[cut], uv=P[cut][:, [0, 2]] / 4.0) if cut.any() else None
        for tag in ("full", "half"):
            for k, q in zip(("in", "out", "cap"), liner(tag == "half")):
                self.kept[f"liner.{tag}.{k}"] = q
        self.kept["fuel"], self.kept["fuel.marks"], self.kept["lox"] = fluids()
        for name in GAS:
            self.kept[f"gas.{name}.a"], self.kept[f"gas.{name}.b"] = gas_side(name, -1), gas_side(name, 1)
        self.kept["gas.marks"], self.kept["gas.lines"] = streamlines()

        for q in self.kept.values():                                 # else QML would own and collect them
            if q is not None:
                q.setParent(self)

    @Slot(str, float, float, result=str)
    def gas(self, name, x, y):
        """The gas at a point of the section plane; empty outside the gas."""
        if not FX[-1] <= y <= FX[0]:
            return ""
        i = int(np.interp(-y, -FX, np.arange(len(FX))) + 0.5)
        if abs(x) >= EDGE[i]:
            return ""
        j = min(int(abs(x) / EDGE[i] * FN), FN - 1)
        zone = "1-D" if y > 0 else ("2-D" if y > G["z_exit"] else "2-D jet")
        return (f"{F['speed'][i, j]:.0f} m/s    M {F['mach'][i, j]:.2f}\n{F['temperature'][i, j]:.0f} K    "
                f"{F['pressure'][i, j] / BAR:.2f} bar\n{zone}")

    @Slot(float, result="QVariantMap")
    def station(self, y):
        """The cooling channel at one height."""
        y = float(np.clip(y, SZ.min(), SZ.max()))
        v = [float(at(k, y)) for k in range(1, 8)]
        return dict(y=y, wall=v[0], coolant=v[2], text=(
            f"wall {v[0]:.0f} K (gas side)\nmethane {v[2]:.0f} K, {v[3] / BAR:.0f} bar\n{v[4]:.0f} m/s, {v[5] / 1e6:.1f} MW/m²"))

    @Slot(result="QVariantMap")
    def facts(self):
        mm = lambda k, d=1: f"{E[k] * M:.{d}f} mm"                   # noqa: E731
        made = lambda key, drawn: f"{E[key] * M:.1f} → {G[drawn]:.1f} mm"   # noqa: E731 - needed, then made
        names = {k: dict(label=v[0], unit=v[1], lo=v[3], hi=v[4], stops=["#%02x%02x%02x" % s for s in v[5]]) for k, v in GAS.items()}
        fine = np.linspace(SZ.max(), SZ.min(), 120)
        return dict(
            layout=G, gas=names, shock=float(-F["shock_x"] * M), throat=E["throat_radius"] * M, exit=E["exit_radius"] * M,
            cool=dict(label="Methane temperature", unit="K", lo=COOL_RANGE[0], hi=COOL_RANGE[1], stops=["#%02x%02x%02x" % s for s in COLD]),
            wall=dict(label="Wall temperature, gas side", unit="K", lo=WALL_RANGE[0], hi=WALL_RANGE[1], stops=["#%02x%02x%02x" % s for s in HEAT]),
            curve=[[float(h), float(at(1, h)), float(at(3, h))] for h in fine], limit=S["wall_limit"],
            tags=dict(fuel_in=f"Methane in  {S['coolant_inlet']:.0f} K, {S['coolant_pressure'] / BAR:.0f} bar",
                      fuel_out=f"To the injector  {E['coolant_outlet']:.0f} K, {E['coolant_outlet_pressure'] / BAR:.0f} bar",
                      hot=f"Highest wall temperature  {E['hottest_wall']:.0f} K", lox=f"Oxygen in  {E['lox_flow']:.2f} kg/s"),
            hottest=-E["hottest_x"] * M,
            engine=[["Thrust, sea level", f"{S['thrust'] / 1e3:.0f} kN"], ["Specific impulse", f"{E['specific_impulse']:.0f} s"],
                    ["Chamber", f"{S['chamber_pressure'] / BAR:.0f} bar, {E['chamber_temperature']:.0f} K"], ["Mass flow", f"{E['mass_flow']:.2f} kg/s"],
                    ["Throat diameter", f"{2 * E['throat_radius'] * M:.1f} mm"], ["Exit diameter", f"{2 * E['exit_radius'] * M:.1f} mm"]],
            cooling=[["Channels", f"{N} milled"], ["Width at the throat", mm("channel_width_throat", 2)], ["Hot wall", f"{S['wall'] * M:.1f} mm"],
                     ["Pressure loss", f"{E['coolant_loss'] / BAR:.0f} bar"], ["Heat taken up", f"{E['heat'] / 1e6:.2f} MW"],
                     ["Peak heat flux", f"{E['throat_flux'] / 1e6:.0f} MW/m²"]],
            injector=[["Elements", f"{S['elements']} coaxial"], ["Oxygen post bore", mm("post_id", 2)], ["Fuel sleeve bore", mm("sleeve_id", 2)],
                      ["Oxygen / methane", f"{E['lox_velocity']:.0f} / {E['fuel_velocity']:.0f} m/s"]],
            structure=[["Jacket", made("jacket", "t_jacket")], ["Flange", made("flange", "t_flange")], ["Dome", made("dome", "t_dome")],
                       ["Injector face plate", made("face_plate", "face_t")], ["Plate between propellants", made("middle_plate", "plate")],
                       ["Methane line wall", made("fuel_line_wall", "t_fuel")], ["Flange bolts", f"{E['bolts']} × {S['bolt']}"],
                       ["Separating load", f"{E['separating_load'] / 1e3:.0f} kN"]])


def tour(app, view, folder):
    """Every view in one start: a list of (picture, page properties, pointer action)."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    root, folder = view.rootObject(), pathlib.Path(folder)
    root.setProperty("still", True)
    middle, press, wheel = QPoint(900, 560), Qt.MouseButton.LeftButton, []

    def drag(dx, dy, button=press):
        QTest.mousePress(view, button, Qt.KeyboardModifier.NoModifier, middle)
        QTest.mouseMove(view, middle + QPoint(dx // 2, dy // 2))
        QTest.mouseMove(view, middle + QPoint(dx, dy))
        QTest.mouseRelease(view, button, Qt.KeyboardModifier.NoModifier, middle + QPoint(dx, dy))

    click = lambda x, y: QTest.mouseClick(view, press, Qt.KeyboardModifier.NoModifier, QPoint(x, y))  # noqa: E731
    hover = lambda x, y: (QTest.mouseMove(view, QPoint(x - 9, y)), QTest.mouseMove(view, QPoint(x, y)))  # noqa: E731
    steps = [
        ("1_section", dict(mode="engine", section=True), None),
        ("2_outside", dict(section=False), None),
        ("3_exploded", dict(section=True, explode=1.0), None),
        ("4_injector", dict(explode=0.0), lambda: root.setProperty("look_at", "injector")),
        ("5_cooling", dict(mode="cooling"), lambda: hover(900, 500)),
        ("6_throat", {}, lambda: root.setProperty("look_at", "throat")),
        ("7_speed", dict(mode="gas", quantity="speed"), lambda: hover(870, 760)),
        ("8_temperature", dict(quantity="temperature", dark=True), None),
        ("9_orbit", dict(mode="engine", dark=False, section=True), lambda: (drag(260, 120), hover(900, 420))),
        ("10_click_tab", {}, lambda: click(899, 44)),
    ]
    state = dict(k=-1, frames=0)

    def frame():
        state["frames"] += 1
        if state["frames"] < 70:
            view.update()
            return
        if state["k"] >= 0:
            name = steps[state["k"]][0]
            view.grabWindow().save(str(folder / f"{name}.png"))
            print(f"{name:14s} mode {root.property('mode'):8s} yaw {root.property('yaw'):7.1f} pitch {root.property('pitch'):6.1f} "
                  f"reading {root.property('reading')!r}", flush=True)
        state["k"] += 1
        state["frames"] = 0
        if state["k"] == len(steps):
            view.frameSwapped.disconnect(frame)
            QTimer.singleShot(0, app.quit)
            return
        _, values, act = steps[state["k"]]
        for key, value in values.items():
            root.setProperty(key, value)
        if act:
            QTimer.singleShot(400, act)                              # after the new view is on the screen
        view.update()
    view.frameSwapped.connect(frame)


def main():
    # The geometries are Python objects: a separate render thread waits for the interpreter lock that
    # show() holds, and the window never draws.
    os.environ.setdefault("QSG_RENDER_LOOP", "basic")
    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("rocketforge-engine-hardware")            # the compiled materials are kept under this name
    start = time.perf_counter()
    studio(HERE / "studio.hdr"), hatch(HERE / "hatch.png")
    engine, view = Engine(), QQuickView()
    # Qt 6.12 crashes when a slot hands a geometry to a Model, so the page reads them from a table.
    view.rootContext().setContextProperty("engine", engine)
    view.rootContext().setContextProperty("shapes", {k: q for k, q in engine.kept.items() if q is not None})
    view.rootContext().setContextProperty("facts", engine.facts())
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.setTitle("RocketForge — engine hardware (prototype)")
    shot = "--tour" in sys.argv
    if shot:                                                         # a corner of the window stays on the screen, else nothing is drawn
        view.setFlags(Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnBottomHint)
        corner = app.primaryScreen().geometry()
        view.setPosition(corner.right() - 3, corner.bottom() - 3)
    view.setSource(QUrl.fromLocalFile(str(HERE / "Scene.qml")))
    if view.errors():
        print(*[e.toString() for e in view.errors()], sep="\n")
        return 1
    view.resize(1800, 1050)
    print(f"shapes ready after {time.perf_counter() - start:.1f} s; the first start also compiles the materials (about 20 s)", flush=True)
    once = lambda: (view.frameSwapped.disconnect(once), print(f"first picture after {time.perf_counter() - start:.1f} s", flush=True))  # noqa: E731
    view.frameSwapped.connect(once)
    view.show()
    if shot:
        tour(app, view, sys.argv[sys.argv.index("--tour") + 1])
    code = app.exec()
    view.setSource(QUrl())
    shiboken6.delete(view)                                           # Qt writes its material cache here
    return code


if __name__ == "__main__":
    sys.exit(main())
