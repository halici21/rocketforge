# /// script
# requires-python = ">=3.11"
# dependencies = ["build123d>=0.14,<0.15", "numpy"]
# ///
"""Solid model of the engine in ``engine.json``: exact solids, meshed whole and cut in half.

    uv run --offline experiments/engine_hardware_3d/cad.py

Millimetres; z is up along the axis, the throat plane is z = 0, the injector is on top. The liner
with its milled channels is meshed in ``scene.py``: its rib width is constant, so its slots are not
a CAD primitive. Writes ``parts.npz`` and ``engine.step``.
"""
import json
import math
import pathlib

import numpy as np
from build123d import (
    Axis, Circle, Compound, Keep, Location, Plane, Polyline, Pos, RegularPolygon, Rot, export_step, extrude,
    make_face, revolve)

HERE = pathlib.Path(__file__).resolve().parent
E = json.loads((HERE / "engine.json").read_text(encoding="utf-8"))
S, M = E["stated"], 1.0e3


def rev(points, arc=360.0):
    """The solid swept by a closed (r, z) polygon."""
    kept = [p for p, before in zip(points, points[-1:] + points[:-1]) if math.dist(p, before) > 1e-4]
    return revolve(make_face(Plane.XZ * Polyline(*kept, close=True)), Axis.Z, arc)


def tube(outer, inner, z0, z1):
    return rev([(inner, z0), (outer, z0), (outer, z1), (inner, z1)])


def hexagon(across, height):
    return extrude(RegularPolygon(across / 2, 6, major_radius=False), height)


wall = [(-x * M, r * M) for x, r in E["wall"]]                      # (z, r), injector to exit
z_top, z_exit = wall[0][0], wall[-1][0]
rc, skin = E["chamber_radius"] * M, S["wall"] * M
z = np.array([p[0] for p in wall])[::-1]
r = np.array([p[1] for p in wall])[::-1]
slope = np.gradient(r, z)
nz, nr = -slope / np.hypot(1, slope), 1 / np.hypot(1, slope)
root = (r / (E["throat_radius"] * M) - 1) / (math.sqrt(S["contraction_ratio"]) - 1)
root_n = (r / (E["throat_radius"] * M) - 1) / (math.sqrt(S["area_ratio"]) - 1)
td, cd, ed = (S[k] * M for k in ("throat_depth", "chamber_depth", "end_depth"))
ed = cd if ed > 2 * cd else ed
depth = np.where(z > 0, td + (cd - td) * np.clip(root, 0, 1), td + (ed - td) * np.clip(root_n, 0, 1))
lz, lr = z + nz * (skin + depth), r + nr * (skin + depth)           # over the ribs
made = lambda key, step=0.5: math.ceil(max(E[key], S["least_wall"]) * M / step - 1e-9) * step   # noqa: E731 - rounded up
t_jacket = made("jacket", 0.1)
jz, jr = z + nz * (skin + depth + t_jacket), r + nr * (skin + depth + t_jacket)
outer = float(lr[-1])                                               # liner over the ribs, chamber
D = S["bolt_diameter"] * M
seal, t_flange = E["seal_radius"] * M, made("flange")
t_fuel, t_lox, t_ring = made("fuel_line_wall"), made("lox_line_wall"), made("ring_wall")
bolt_circle = E["bolt_circle"] * M
rim = bolt_circle + 1.4 * D

# ---- coolant inlet ring, on the first centimetres of the nozzle ------------------------------
bore = E["inlet_ring"] * M / 2
end = float(np.interp(z_exit, z, lr))
ring_z = z_exit + bore + 5.0
rib_at = lambda h: float(np.interp(h, lz, lr))                      # noqa: E731
ring_r = rib_at(ring_z) + bore + 4.0
low = ring_z + bore + t_ring                                           # the jacket starts here
circle = lambda c, h, q, n=72: [(c + q * math.cos(a), h + q * math.sin(a))   # noqa: E731
                                for a in np.linspace(0, 2 * math.pi, n, endpoint=False)]
hs = np.linspace(z_exit, low + 6.0, 24)
land = [(rib_at(h) + 0.02, h) for h in hs]
body = rev(land + [(rib_at(low + 6) + t_jacket, low + 6.0), (ring_r, ring_z + bore + t_ring)]
           + [(ring_r + (bore + t_ring) * math.cos(a), ring_z + (bore + t_ring) * math.sin(a))
              for a in np.linspace(math.pi / 2, -math.pi / 2, 40)]
           + [(rib_at(z_exit) + 3.0, z_exit)])
slot = rev([(rib_at(ring_z - 5) - 3, ring_z - 5), (ring_r, ring_z - 5), (ring_r, ring_z + 5),
            (rib_at(ring_z + 5) - 3, ring_z + 5)])
hollow = rev(circle(ring_r, ring_z, bore))
pipe = E["inlet_pipe"] * M / 2
reach = ring_r + bore + 30
stub = Location((ring_r, 0, ring_z)) * Rot(0, 90, 0) * extrude(Circle(pipe + t_fuel), reach - ring_r)
flow = Location((ring_r, 0, ring_z)) * Rot(0, 90, 0) * extrude(Circle(pipe), reach - ring_r + 60)
ring = body + stub - hollow - slot - flow
nut = Location((reach - 16, 0, ring_z)) * Rot(0, 90, 0) * hexagon(2 * (pipe + t_fuel) + 11, 22) \
    - Location((reach - 20, 0, ring_z)) * Rot(0, 90, 0) * extrude(Circle(pipe + t_fuel), 40)
line = Location((reach + 0.2, 0, ring_z)) * Rot(0, 90, 0) * (
    extrude(Circle(pipe + t_fuel), 45) - extrude(Circle(pipe), 45))

# ---- jacket and its flange -------------------------------------------------------------------
keep = (jz > low + 6.0) & (z < z_top - 0.5)
inner = [(float(np.interp(h, lz, lr)) + 0.02, h) for h in np.linspace(low + 6.0, z_top - t_flange, 120)]
jacket_profile = ([(float(a), float(b)) for a, b in inner]
             + [(outer + t_jacket + 6, z_top - t_flange), (outer + t_jacket, z_top - t_flange - 6)]
             + [(float(a), float(b)) for a, b in zip(jr[keep][::-1], jz[keep][::-1])
                if b < z_top - t_flange - 7])
jacket = rev(jacket_profile)
flange = tube(rim, outer + 0.02, z_top - t_flange, z_top)

# ---- injector body: face plate, fuel cavity, interpropellant plate ---------------------------
face_t, cavity, plate = made("face_plate"), made("cavity"), made("middle_plate")
z1, z2, z3 = z_top + face_t, z_top + face_t + cavity, z_top + face_t + cavity + plate
room = rc - 2.0                                                      # radius of the fuel cavity
block = tube(rim, 0.0, z_top + 0.05, z3)
collect = tube(outer + 1.5, rc + skin * 0.6, z_top, z_top + 5.0)     # over the open channel ends
tools = [tube(room, 0.0, z1, z2), collect]
holes, hole = S["feed_holes"], E["feed_hole"] * M
for k in range(holes):                                               # collector to cavity, slanted
    a = 2 * math.pi * (k + 0.5) / holes
    p0 = np.array([(outer - 0.5) * math.cos(a), (outer - 0.5) * math.sin(a), z_top + 2.0])
    p1 = np.array([(room - 4) * math.cos(a), (room - 4) * math.sin(a), z1 + cavity / 2])
    d = p1 - p0
    tools.append(Plane(origin=tuple(p0), z_dir=tuple(d)) * extrude(Circle(hole / 2), float(np.linalg.norm(d))))
rings = 3
pitch = E["element_pitch"] * M
spots = [(0.0, 0.0)] + [(k * pitch * math.cos(2 * math.pi * (j + 0.5 * (k % 2)) / (6 * k)),
                         k * pitch * math.sin(2 * math.pi * (j + 0.5 * (k % 2)) / (6 * k)))
                        for k in range(1, rings + 1) for j in range(6 * k)]
assert len(spots) == S["elements"]
sleeve, od, bore_e = (E[k] * M / 2 for k in ("sleeve_id", "post_od", "post_id"))
tools += [Pos(x, y, z_top - 1) * extrude(Circle(sleeve), face_t + 2) for x, y in spots]
tools += [Pos(x, y, z2 - 1) * extrude(Circle(od), plate + 2) for x, y in spots]
post = extrude(Circle(od), z3 - z_top - 1.5) - extrude(Circle(bore_e), 60)
post = Pos(0, 0, z_top + 1.5) * post

# ---- oxidiser dome, its inlet, the seal ------------------------------------------------------
t_dome = made("dome")
lox = E["lox_pipe"] * M / 2
rise = 0.5 * rc                                                      # 2:1 ellipse
arc = lambda a, b, n: [(a * math.cos(q), z3 + 3 + b * math.sin(q)) for q in n]   # noqa: E731
q1 = math.acos(lox / rc)
q2 = math.acos((lox + t_lox) / (rc + t_dome))
neck = z3 + 3 + rise + 26
dome = rev([(rc, z3 + 0.05)] + arc(rc, rise, np.linspace(0, q1, 40)) + [(lox, neck), (lox + t_lox, neck)]
           + arc(rc + t_dome, rise + t_dome, np.linspace(q2, 0.32, 40))
           + [(rc + t_dome + 2.5, z3 + t_flange), (rim, z3 + t_flange), (rim, z3 + 0.05)])
lox_nut = Pos(0, 0, neck - 18) * hexagon(2 * (lox + t_lox) + 12, 24) \
    - Pos(0, 0, neck - 30) * extrude(Circle(lox + t_lox), 60)
lox_line = tube(lox + t_lox, lox, neck + 0.2, neck + 50)
seals = Compound(children=[rev(circle(seal, z_top, 1.3, 24)), rev(circle(seal, z3, 1.3, 24))])

# ---- bolts through the three flanges ---------------------------------------------------------
stack = (z_top - t_flange, z3 + t_flange)
bolt = Pos(0, 0, stack[0] - 8 - 7) * extrude(Circle(D / 2), stack[1] - stack[0] + 15 + 1) \
    + Pos(0, 0, stack[1]) * hexagon(13, 5.3) + Pos(0, 0, stack[0] - 6.8) * hexagon(13, 6.8)
washer = lambda h: tube(8.0, D / 2, h, h + 1.6)                      # noqa: E731
places = [2 * math.pi * (k + 0.5) / E["bolts"] for k in range(E["bolts"])]
drill = [Pos(bolt_circle * math.cos(a), bolt_circle * math.sin(a), z_top - 60)
         * extrude(Circle(D / 2 + 0.5), 160) for a in places]
flange, block, dome = flange.cut(*drill), block.cut(*tools, *drill), dome.cut(*drill)

PARTS = dict(ring=ring, nut=nut, line=line, jacket=jacket, flange=flange, block=block,
             dome=dome, lox_nut=lox_nut, lox_line=lox_line, seals=seals)
#: one solid and where its copies stand
COPIES = dict(posts=(post, spots), bolts=(bolt, [(bolt_circle * math.cos(a), bolt_circle * math.sin(a)) for a in places]))


def mesh(shape, cap, crease=math.cos(math.radians(28))):
    """Corners, normals smoothed below the crease angle, a section flag, and the feature edges."""
    corners = []
    for body_ in shape.solids():
        body_.mesh(0.07, 0.2)
        for f in body_.faces():
            vs, ts = f.tessellate(0.07, 0.2)
            if ts:
                corners.append(np.array([tuple(q) for q in vs])[np.array(ts)])
    q = np.vstack(corners)                                           # (triangles, 3, xyz)
    g = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
    size = np.linalg.norm(g, axis=1)
    q, g = q[size > 1e-9], g[size > 1e-9]
    unit_n = g / np.linalg.norm(g, axis=1, keepdims=True)
    _, vid = np.unique(np.round(q.reshape(-1, 3), 3), axis=0, return_inverse=True)
    vid = vid.ravel()
    order = np.argsort(vid, kind="stable")
    start = np.flatnonzero(np.r_[True, np.diff(vid[order]) > 0, True])
    normal = np.zeros((len(vid), 3))
    for a, b in zip(start[:-1], start[1:]):
        c = order[a:b]
        w = unit_n[c // 3]
        normal[c] = (w @ w.T > crease) @ g[c // 3]
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-12
    tri = vid.reshape(-1, 3)
    pairs = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    owner = np.tile(np.arange(len(tri)), 3)
    ends = np.concatenate([q[:, [0, 1]], q[:, [1, 2]], q[:, [2, 0]]])
    order = np.lexsort((pairs[:, 1], pairs[:, 0]))
    same = np.flatnonzero((pairs[order][1:] == pairs[order][:-1]).all(1))
    i, j = order[same], order[same + 1]
    sharp = (unit_n[owner[i]] * unit_n[owner[j]]).sum(1) < crease
    flat = np.repeat(cap & (np.abs(q[:, :, 1]).max(1) < 1e-4), 3)
    return q.reshape(-1, 3), normal, flat.astype(float), ends[i[sharp]].reshape(-1, 3)


data = {}
import time; clock = time.time()  # noqa: E702
def halves(shape):
    """The y > 0 side of every solid."""
    out = []
    for b in shape.solids():
        side = b.split(Plane.XZ, keep=Keep.BOTH)
        out += [s for s in (side.solids() if hasattr(side, "solids") else side) if s and s.center().Y > 0]
    return Compound(children=out)


#: OpenCascade returns nothing when it cuts the jacket through its seam, so its half is swept by half a turn.
swept = rev(jacket_profile, 180.0)
HALVES = dict(jacket=swept if swept.center().Y > 0 else Rot(0, 0, 180) * swept)


def store(name, tag, arrays):
    data.update({f"{name}.{tag}.{key}": value for key, value in zip(("P", "N", "C", "L"), arrays)})


for name, shape in PARTS.items():
    half, volume = HALVES.get(name) or halves(shape), sum(b.volume for b in shape.solids())
    share = sum(b.volume for b in half.solids()) / volume
    assert 0.45 < share < 0.55, (name, share)
    store(name, "full", mesh(shape, False)), store(name, "half", mesh(half, True))
    print(f"{name:9s} {len(shape.solids()):3d} solids  {volume / 1e3:8.1f} cm3  valid={all(b.is_valid for b in shape.solids())}  "
          f"half/full={share:.3f}  {time.time() - clock:.0f} s", flush=True)
for name, (one, places_) in COPIES.items():                          # fasteners are not cut, posts on the plane are
    whole, cut = mesh(one, False), mesh(halves(one), True)
    move = lambda m, x, y: (m[0] + (x, y, 0), m[1], m[2], m[3] + (x, y, 0))   # noqa: E731
    stack_ = lambda ms: [np.concatenate(k) for k in zip(*ms)]         # noqa: E731
    store(name, "full", stack_([move(whole, x, y) for x, y in places_]))
    store(name, "half", stack_([move(whole, x, y) if y > 1e-6 else move(cut, x, y)
                                for x, y in places_ if y > -1e-6]))
    print(f"{name:9s} {len(places_):3d} copies  {one.volume / 1e3:8.2f} cm3 each  {time.time() - clock:.0f} s", flush=True)
layout = dict(z_top=z_top, z_exit=z_exit, rc=rc, z1=z1, z2=z2, z3=z3, ring_r=ring_r, ring_z=ring_z, reach=reach,
              neck=neck, rim=rim, outer=outer, room=room, t_jacket=t_jacket, bolt_circle=bolt_circle, sleeve=sleeve,
              post=bore_e, bore=bore, pipe=pipe, lox=lox, rise=rise, hole=hole, seal=seal, t_flange=t_flange, t_dome=t_dome, t_fuel=t_fuel,
              t_lox=t_lox, face_t=face_t, plate=plate, cavity=cavity)
np.savez_compressed(HERE / "parts.npz", spots=np.array(spots), liner=np.stack([z, r, nz, nr, depth], 1), **data)
(HERE / "layout.json").write_text(json.dumps(layout, indent=1), encoding="utf-8")
export_step(Compound(children=[Compound(label=k, children=list(v.solids())) for k, v in PARTS.items()]
            + [Compound(label=k, children=[Pos(x, y, 0) * one for x, y in at]) for k, (one, at) in COPIES.items()]),
            str(HERE / "engine.step"))
print(json.dumps(layout))
