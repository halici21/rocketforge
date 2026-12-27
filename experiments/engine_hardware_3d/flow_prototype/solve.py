"""Prototype numbers: every value from the project's own solvers on master. Writes data.npz."""
import sys, math, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3])); sys.dont_write_bytecode = True
import numpy as np
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall
from rocketforge.engineering.nozzle_contour import axisymmetric as ax
from rocketforge.engineering.heat_transfer import (ChannelDepths, ChannelWall, ConstantCoolant, HotGas,
    Throat, channel_passes, march_channel)
from rocketforge.engine.cooling_channel import ChannelRoute
from rocketforge.physics.compressible import PerfectGas, FlowBranch
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio, pressure_ratio, temperature_ratio
OUT = pathlib.Path(__file__).parent; D = math.pi/180
# LOX/LCH4, O/F 3.4, 100 bar: chamber values the application shows from CEA
pc, T0, R, g, cstar, OF = 100e5, 3598.29, 381.921, 1.19557, 1810.01, 3.4
F, eps, pa = 20e3, float(sys.argv[1]) if len(sys.argv) > 1 else 8.0, 101325.0
gas = PerfectGas(g)
unit = bell_wall(1.0, eps, 0.8, 0.4, 27*D, 11*D)
flow = ax.march_nozzle(gas, unit.radius, unit.slope, unit.length)
Cf = flow.vacuum_thrust_coefficient - eps*pa/pc
At = F/(Cf*pc); rt = math.sqrt(At/math.pi); mdot = pc*At/cstar
ahead = converging_wall(rt, 1.0*At, 4.0, 30*D, 1.0)
a0 = math.sqrt(g*R*T0)
# --- the same march, keeping every station, then a free jet at ambient pressure
m = ax._March(gas, ax._uniform, unit.radius, unit.slope, ax.CELLS)
st, x, cols = m.state, 0.0, []
def keep(x, rb, state):
    u, t, p = m.primitive(m.faces*rb, state)
    q = u*u*(1+t*t); T = 1-(g-1)*q/2
    cols.append((x, rb, np.sqrt(q)*a0, T*T0, p/m.total_pressure*pc, np.sqrt(q/T), np.arctan(t), u*0+x))
while x < unit.length:
    keep(x, unit.radius(x), st)
    k1, h, _ = m.rate(x, st, unit.slope(x)); h = min(h, unit.length-x)
    xn = x+h if x+h < unit.length else unit.length
    k2, _, _ = m.rate(xn, st+h*k1, unit.slope(xn)); st, x = st+h/2*(k1+k2), xn
nozzle_cols = len(cols); mass0, imp0 = st[0].sum(), st[1].sum(); exit_r = unit.radius(x)
pb = pa/pc*m.total_pressure; rb = exit_r
def edge(state, r):
    """slope of the constant-pressure boundary: turn the outer cell's gas to the ambient pressure"""
    u, t, p = (float(v[-1]) for v in m.primitive(m.faces*r, state))
    q = u*u*(1+t*t); T = 1-(g-1)*q/2; M = math.sqrt(q/T)
    p0 = p*(1/T)**(g/(g-1)); Tb = (pb/p0)**((g-1)/g); Mb = math.sqrt(max(2/(g-1)*(1/Tb-1), 1.0001))
    return math.tan(math.atan(t) + float(ax.nu(Mb, gas)) - float(ax.nu(M, gas)))
m._wall_pressure = lambda *a: pb
stop = ""
try:
    while x < unit.length + 16.0:
        keep(x, rb, st)
        s1 = edge(st, rb); m.radius = lambda _x, r=rb: r
        k1, h, _ = m.rate(x, st, s1); h *= 0.8; rn = rb+h*s1; pred = st+h*k1
        s2 = edge(pred, rn); m.radius = lambda _x, r=rn: r
        k2, _, _ = m.rate(x+h, pred, s2)
        rb, st, x = rb+h/2*(s1+s2), st+h/2*(k1+k2), x+h
except ax.FlowError as e: stop = str(e)
jet_mass = st[0].sum()/mass0-1
want = imp0 + pb*0.5*(rb**2-exit_r**2)            # axial momentum: only the ambient pressure acts
jet_mom = st[1].sum()/want-1
# --- cooling channel (transport and coolant values are ASSUMED for the prototype)
mf = mdot/(1+OF); behind = bell_wall(rt, eps, 0.8, 0.4, 27*D, 11*D)
hot = HotGas(pc, T0, cstar, g, 1.0e-4, 2200.0, 0.6)
N, rib, wall = 50, 1.0e-3, 0.8e-3
res = march_channel(hot, Throat(2*rt, 0.7*rt), channel_passes(ahead, behind, route=ChannelRoute.FROM_NOZZLE,
      channels=N, depths=ChannelDepths(2.5e-3, 1.5e-3, 2.5e-3), cooled_area_ratio=eps*0.999, inlet_area_ratio=None),
      ChannelWall(rib, wall, 320.0, 2e-6), ConstantCoolant(300.0, 3800.0, 3.0e-5, 0.08),
      coolant_flow=mf, inlet_temperature=150.0, inlet_pressure=180e5)
print("channel type", type(res).__name__, [n for n in dir(res) if not n.startswith("_")])
import pickle; pickle.dump(res, open(OUT/"channel.pkl", "wb"))
sel = np.unique(np.concatenate([np.linspace(0, nozzle_cols-1, 90).astype(int), np.linspace(nozzle_cols, len(cols)-1, 260).astype(int)]))
A = lambda i: np.array([cols[k][i] for k in sel])
xs = np.linspace(-ahead.length, 0, 80)
np.savez(OUT/"data.npz", x=A(0)*rt, rb=A(1)*rt, V=A(2), T=A(3), p=A(4), M=A(5), ang=A(6), exit_x=unit.length*rt, rt=rt, L=ahead.length, rc=2*rt, a0=a0)
print(json.dumps(dict(eps=eps, Dt_mm=2e3*rt, mdot=mdot, Cf=Cf, Isp=F/mdot/9.80665, Pe_bar=float(np.mean(cols[nozzle_cols-1][4]))/1e5, eff=flow.efficiency,
  chamber_len_mm=1e3*ahead.length, nozzle_len_mm=1e3*behind.length, jet_len=x-unit.length, stop=stop, jet_mass=jet_mass, jet_mom=jet_mom, steps=len(cols), axis_M=[round(float(c[5][0]),2) for c in cols[nozzle_cols::60]]), indent=0))
