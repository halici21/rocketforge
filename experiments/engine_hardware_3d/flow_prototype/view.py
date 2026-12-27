import sys, math, pathlib, pickle, time
sys.dont_write_bytecode = True; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
import numpy as np
from PySide6.QtCore import QByteArray, QUrl, QTimer, Qt, QObject
from PySide6.QtGui import QGuiApplication, QVector3D
from PySide6.QtQuick import QQuickView
from PySide6.QtQuick3D import QQuick3DGeometry
from rocketforge.engineering.nozzle_contour import bell_wall, converging_wall
from rocketforge.physics.compressible import PerfectGas, FlowBranch
from rocketforge.physics.compressible.isentropic import mach_from_area_ratio
H = pathlib.Path(__file__).parent; d = np.load(H/"data.npz"); res = pickle.load(open(H/"channel.pkl", "rb"))
g, T0, pc, D = 1.19557, 3598.29, 100e5, math.pi/180
rt = float(d["rt"]); a0 = float(d["a0"]); ahead = converging_wall(rt, math.pi*rt*rt, 4.0, 30*D, 1.0); behind = bell_wall(rt, 8.0, .8, .4, 27*D, 11*D)
MM = 1000.0
def rad(x):
    if x >= 0: return behind.radius(min(x, behind.length))
    X = -x/rt; s, c = math.sin(30*D), math.cos(30*D)          # LIQ-14 section 3.2: arc, cone, cylinder
    if X <= s: return rt*(2-math.sqrt(1-X*X))
    return rt*min(2.0, 1+(1-c) + (X-s)*s/c)
INF = [(0,0,4),(40,11,84),(101,21,110),(159,42,99),(212,72,66),(245,125,21),(250,193,39),(252,255,164)]
TUR = [(48,18,59),(70,107,227),(40,187,236),(49,242,153),(162,252,60),(237,208,58),(251,128,34),(210,49,5),(122,4,3)]
COOL = [(25,60,190),(40,130,220),(45,185,170),(120,205,90),(240,215,60)]
def cmap(v, lo, hi, stops):
    t = np.clip((np.asarray(v, float)-lo)/(hi-lo), 0, 1)*(len(stops)-1); s = np.array(stops)/255.; i = np.minimum(t.astype(int), len(stops)-2)
    c = s[i]+(s[i+1]-s[i])*(t-i)[..., None]; c = np.where(c <= .04045, c/12.92, ((c+.055)/1.055)**2.4)
    return np.concatenate([c, np.ones(c.shape[:-1]+(1,))], -1)
def geo(P, N, C, I, lines=False):
    q = QQuick3DGeometry(); a = QQuick3DGeometry.Attribute
    v = np.hstack([P.reshape(-1,3)*MM, N.reshape(-1,3), C.reshape(-1,4)]).astype(np.float32)
    q.setVertexData(QByteArray(v.tobytes())); q.setStride(40); q.setIndexData(QByteArray(np.asarray(I, np.uint32).tobytes()))
    q.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Lines if lines else QQuick3DGeometry.PrimitiveType.Triangles)
    q.addAttribute(a.PositionSemantic,0,a.F32Type); q.addAttribute(a.NormalSemantic,12,a.F32Type); q.addAttribute(a.ColorSemantic,24,a.F32Type); q.addAttribute(a.IndexSemantic,0,a.U32Type)
    lo, hi = v[:,:3].min(0), v[:,:3].max(0); q.setBounds(QVector3D(*map(float,lo)), QVector3D(*map(float,hi))); return q
def grid(P, C, flip=False):
    n, m = P.shape[:2]; du = np.gradient(P, axis=0); dv = np.gradient(P, axis=1); N = np.cross(dv, du); N /= np.linalg.norm(N, axis=-1, keepdims=True)+1e-30
    if flip: N = -N
    a = (np.arange(n-1)[:,None]*m+np.arange(m-1)).ravel(); return P, N, C, np.stack([a, a+m, a+1, a+1, a+m, a+m+1], 1).ravel()
def join(parts):
    P=[];N=[];C=[];I=[];k=0
    for p,n,c,i in parts: P.append(p.reshape(-1,3));N.append(n.reshape(-1,3));C.append(c.reshape(-1,4));I.append(np.asarray(i)+k);k+=p.size//3
    return geo(np.vstack(P),np.vstack(N),np.vstack(C),np.concatenate(I))
def flat(shape, col): return np.broadcast_to(cmap(np.zeros(shape),0,1,[col,col]), shape+(4,)).copy()
def shell(X, Rv, a0_, a1_, col, n=96, colors=None, flip=False):
    A = np.linspace(a0_, a1_, n); P = np.stack([np.repeat(X[:,None],n,1), Rv[:,None]*np.cos(A), Rv[:,None]*np.sin(A)], -1)
    return grid(P, flat((len(X),n), col) if colors is None else np.repeat(colors[:,None,:], n, 1), flip)
# --- walls. offsets are taken normal to the inner wall
X = np.concatenate([np.linspace(-ahead.length, -2.2*rt, 40), np.linspace(-2.2*rt, 0, 70)[1:], np.linspace(0, behind.length, 90)[1:]])
Rg = np.array([rad(x) for x in X]); sl = np.gradient(Rg, X); nx, nr = -sl/np.hypot(1,sl), 1/np.hypot(1,sl)
def depth(x):
    a = (rad(x)/rt)**2; return 1.5e-3+(2.5e-3-1.5e-3)*min((math.sqrt(a)-1)/(2-1), 1)
dep = np.array([depth(x) for x in X]); W, OUT = .8e-3, 2.5e-3
off = lambda t: (X+nx*t, Rg+nr*t)
COP, NIC = (196,118,72), (150,154,162); HALF = (math.pi, 2*math.pi)
xi, ri = off(0*dep); xw, rw = off(W+0*dep); xc, rc = off(W+dep); xo, ro = off(W+dep+OUT)
inner = [shell(xi, ri, *HALF, COP, flip=True)]; outer = [shell(xo, ro, *HALF, NIC)]
def strip(x1, r1, x2, r2, col, colors=None, z=0.0, sgn=(1,-1)):
    out = []
    for s in sgn:
        P = np.stack([np.stack([x1, s*r1, 0*x1+z], -1), np.stack([x2, s*r2, 0*x1+z], -1)], 1); p, n, c, i = grid(P, flat((len(x1),2), col) if colors is None else np.repeat(colors[:,None,:],2,1)); n = np.zeros_like(p); n[...,2] = 1; out.append((p,n,c,i))
    return out
st = sorted(res.stations, key=lambda s: s.x) if hasattr(res.stations[0], "x") else None
if st is None: print("station fields", [n for n in dir(res.stations[0]) if n[0] != "_"], res.stations[0]); sys.exit()
f = lambda name: np.interp(X, [s.x for s in st], [getattr(s, name) for s in st])
names = [n for n in dir(st[0]) if n[0] != "_"]; print(names)
Tc = f([n for n in names if "coolant" in n and "temp" in n][0]); 
Twg = f([n for n in names if n in ("gas_wall","gas_wall_temperature","wall_gas","gas_side_wall")][0])
cc = cmap(Tc, 150, float(Tc.max()), COOL)
face = strip(xi,ri,xw,rw,COP)+strip(xc,rc,xo,ro,NIC); coolface = strip(xw,rw,xc,rc,None,cc)
def ribbons(half=True, n=50):                                        # 50 channels between 1 mm ribs, coloured by coolant temperature
    out = []; rib = 1e-3
    for k in range(n):
        a = 2*math.pi*(k+.5)/n
        if half and not math.pi < a < 2*math.pi: continue
        w = 2*math.pi/n-rib/rw
        A = a+w[:,None]*np.linspace(-.5,.5,5)
        for x_, r_, fl in ((xc, rc, False), (xw, rw, True)):
            out.append(grid(np.stack([np.repeat(x_[:,None],5,1), r_[:,None]*np.cos(A), r_[:,None]*np.sin(A)], -1), np.repeat(cc[:,None,:],5,1), fl))
    return out
# --- the gas: quasi-1D ahead of the throat, the marched 2-D field behind it
gas = PerfectGas(g); xs = np.linspace(-ahead.length, 0, 130)
Ms = np.array([1.0 if x > -1e-9 else mach_from_area_ratio((rad(x)/rt)**2, gas, FlowBranch.SUBSONIC).value for x in xs]); Ts = 1/(1+(g-1)/2*Ms**2)
n = d["V"].shape[1]; h = (np.arange(n)+.5)/n; hh = np.concatenate([[0], h, [1]]); ex = lambda q: np.concatenate([q[:, :1], q, q[:, -1:]], 1)
one = lambda q: np.repeat(np.asarray(q)[:,None], n, 1)
cut = d["x"] < behind.length+0.235; d = {k: (d[k][cut] if d[k].ndim and len(d[k]) == len(cut) else d[k]) for k in d.files}
XX = np.concatenate([xs, d["x"]]); RB = np.concatenate([[rad(x) for x in xs], d["rb"]])
V = np.vstack([one(Ms*np.sqrt(Ts)*a0), d["V"]]); T = np.vstack([one(Ts*T0), d["T"]]); Mx = np.vstack([one(Ms), d["M"]])
mode = sys.argv[1]; Q, lo, hi, stops = (T, 1300, 3600, INF) if mode == "T" else (V, 0, 3400, TUR)
print("V", V.min(), V.max(), "T", T.min(), T.max(), "Twg", Twg.min(), Twg.max(), "Tc", Tc.min(), Tc.max())
fc = cmap(ex(Q), lo, hi, stops); field = []
for s in (1,-1):
    P = np.stack([np.repeat(XX[:,None], n+2, 1), s*RB[:,None]*hh, np.full((len(XX), n+2), 0.05e-3)], -1); p,_,c,i = grid(P, fc); N = np.zeros_like(p); N[...,2] = 1; field.append((p,N,c,i))
# streamlines: equal mass flow between neighbours
rho = np.vstack([one(1/(1+(g-1)/2*Ms**2)**-0+0*Ms), d["p"]/d["T"]]); ax_ = np.vstack([one(1+0*Ms), d["V"]*np.cos(d["ang"])])
fe = np.linspace(0,1,n+1); mm = np.concatenate([np.zeros((len(XX),1)), np.cumsum(rho*ax_*(fe[1:]**2-fe[:-1]**2), 1)], 1); mm /= mm[:, -1:]
LP=[];LI=[];k=0
for j in range(1, 9):
    r = np.array([np.interp((j/9)**2, mm[i], fe) for i in range(len(XX))])*RB
    for s in (1,-1): LP.append(np.stack([XX, s*r, 0*XX+.25e-3], -1)); LI.append(np.stack([np.arange(len(XX)-1), np.arange(1,len(XX))],1).ravel()+k); k += len(XX)
LP = np.vstack(LP); G = dict(inner=join(inner), outer=join(outer), face=join(face), coolface=join(coolface), ribs=join(ribbons(mode != "C")), field=join(field[1:]), field2=join(field[:1]),
   lines=geo(LP, np.zeros_like(LP), flat((len(LP),), (255,255,255)), np.concatenate(LI), True), ghost=join([shell(xo, ro, 0, 2*math.pi, NIC, 160)]))
axM = Mx[:,0]; jet = XX > behind.length; dM = np.where(jet[1:], np.diff(axM), 0); shock = float(XX[np.argmin(dM)])
def at(q, x, y): i = int(np.argmin(abs(XX-x))); return float(q[i, min(int(y/RB[i]*n), n-1)])
Pv = (0.72*behind.length, .4*rad(.72*behind.length)); info = dict(shock=shock*MM, rt=rt*MM, exitx=behind.length*MM, exitr=rad(behind.length)*MM, L=ahead.length*MM, px=Pv[0]*MM, py=Pv[1]*MM,
  pt=f"{at(V,*Pv):.0f} m/s   M {at(Mx,*Pv):.2f}   {at(T,*Pv):.0f} K", lo=lo, hi=hi, mode=mode, tcin=f"{Tc[-1]:.0f} K", tcout=f"{Tc[0]:.0f} K", tw=f"{Twg.max():.0f} K", stops=["#%02x%02x%02x"%s for s in (COOL if mode=="C" else stops)], tcmax=float(Tc.max()))
print(info); app = QGuiApplication([]); v = QQuickView(); c = v.rootContext()
class Hold(QObject): pass
hold = Hold(); hold.g = G
for k_, q in G.items(): c.setContextProperty("g_"+k_, q)
c.setContextProperty("info", info); v.setFlags(Qt.Tool|Qt.WindowDoesNotAcceptFocus|Qt.FramelessWindowHint|Qt.WindowStaysOnBottomHint); g0=app.primaryScreen().geometry(); v.setPosition(g0.right()-3, g0.bottom()-3); v.setResizeMode(QQuickView.SizeRootObjectToView)
v.setSource(QUrl.fromLocalFile(str(H/"view.qml"))); print(v.errors()); v.resize(1800, 1000); v.show()
def shot():
    print("PLAT", app.platformName(), v.rendererInterface().graphicsApi(), v.isExposed()); r=v.rootObject(); print(r.width(), r.height()); v.grabWindow().save(str(H/f"out_{mode}.png")); app.quit()
QTimer.singleShot(6000, shot); app.exec()
