"""Сцены 3–4: слуховая труба младенца и взрослого, устье, среднее ухо. Единицы: см.
Длины и углы по КТ: до 4 лет 32 мм и 17° (Magro 2021), взрослые 42,7 мм и 27° (Takasaki 2007).
Профиль просвета снят с модели Auditory tube из Z-Anatomy (расширение у глотки, сужение к перешейку).
Разрез, барабанная перепонка и косточки построены процедурно (схема).
Запуск из папки test: python ../scene_ear.py --out build/frames [--list 0,60]"""
import bpy, json, math, random, os, argparse, time
import numpy as np
from mathutils import Vector
ap = argparse.ArgumentParser()
ap.add_argument('--out', default='build/frames'); ap.add_argument('--list'); ap.add_argument('--width', type=int, default=540)
ap.add_argument('--samples', type=int, default=8); ap.add_argument('--part', type=int, default=0, help='1: сравнение, 2: устье и среднее ухо')
A = ap.parse_args()
FPS = 30
T = json.load(open('build/timing.json')); D = T['duration']
WORDS = json.load(open('build/words.json'))
def cue(stem): return next(w['start'] for w in WORDS if w['w'].lower().startswith(stem))
t_short, t_horiz, t_adult = cue('короче'), cue('горизонт'), cue('взросл')
t_fluid, t_ost, t_risk, t_ot = cue('жидк'), cue('усть'), cue('риск'), cue('отит')
CUT = T['segments'][1]['start'] - .08
random.seed(3); rng = np.random.default_rng(3)
V = lambda *a: Vector(a)
def sm(x): x = max(0., min(1., x)); return x * x * (3 - 2 * x)
def nsm(x): x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene; col = scene.collection

# ---------- гладкий шум ----------
def vnoise(x, z, f, seed):
    r = np.random.default_rng(seed); G = r.random((256, 256))
    u, v = x * f + 40, z * f + 40; i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    a, b = u - i, v - j; a, b = a*a*a*(a*(a*6-15)+10), b*b*b*(b*(b*6-15)+10); i &= 255; j &= 255; i1, j1 = (i+1) & 255, (j+1) & 255
    return (G[i, j]*(1-a)*(1-b) + G[i1, j]*a*(1-b) + G[i, j1]*(1-a)*b + G[i1, j1]*a*b) * 2 - 1
def fbm(x, z, f, seed, o=4): return sum(vnoise(x, z, f * 2**k, seed + k) * .5**k for k in range(o))

# ---------- анатомия ----------
class Tube:
    def __init__(s, L, deg, ox, oz, cav):
        a = math.radians(deg); n = 60; u = np.linspace(0, 1, n)
        s.L, s.deg, s.cav = L, deg, cav
        bend = .035 * L * np.sin(u * math.pi)
        s.x = ox + u * L * math.cos(a) + bend * math.sin(a); s.z = oz + u * L * math.sin(a) - bend * math.cos(a)
        prof = np.interp(u, [0, .12, .35, .66, .85, 1], [.30, .20, .165, .085, .12, .19]); s.r = prof
        s.o = (s.x[0] - .42, s.z[0] - .1); s.c = (s.x[-1] + .33 * cav, s.z[-1] + .02)
    def at(s, u):
        u = max(0, min(1, u)) * 59; i = min(int(u), 58); k = u - i
        return s.x[i]*(1-k)+s.x[i+1]*k, s.z[i]*(1-k)+s.z[i+1]*k, s.r[i]*(1-k)+s.r[i+1]*k
INF = Tube(3.2, 17, -1.75, 1.55, 1.0); ADU = Tube(4.27, 27, -2.1, -3.0, 1.12)
if not A.part:
    import subprocess, sys
    for p in '12': subprocess.run([sys.executable, __file__, *sys.argv[1:], '--part', p], check=True)
    sys.exit()

X0, X1, Z0, Z1, STEP = (-4.4, 4.4, -6.8, 6.4, .021) if A.part == 1 else (-3.5, 3.1, -.2, 4.4, .0135)
nx, nz = int((X1 - X0) / STEP), int((Z1 - Z0) / STEP)
gx, gz = np.meshgrid(np.linspace(X0, X1, nx), np.linspace(Z0, Z1, nz))
wx, wz = gx + .035 * fbm(gx, gz, 2.2, 11, 3), gz + .035 * fbm(gx, gz, 2.2, 21, 3)
Y = .13 * fbm(gx, gz, .8, 1, 3) + .010 * fbm(gx, gz, 5, 5, 3)      # тело ткани (−y к камере)
NEAR = np.full_like(Y, 9.)
lum = np.zeros_like(Y); cart = np.zeros_like(Y); phase = np.zeros_like(Y); DEP = np.zeros_like(Y)
def carve(d, r, depth):
    """полость: глубина внутри, валик слизистой по краю"""
    global Y, lum, DEP, NEAR
    NEAR = np.minimum(NEAR, (d / r - 1) * (.45 if np.ndim(r) == 0 else r))
    q = np.clip(1 - (d / r) ** 2, 0, None); dep = depth * np.sqrt(q)
    DEP = np.maximum(DEP, dep); lum = np.maximum(lum, nsm((1.06 - d / r) / .1))
    Y -= .055 * np.exp(-((d / r - 1.12) / .13) ** 2)
for tb in (INF, ADU):
    best = np.full_like(Y, 9.); br = np.ones_like(Y); bu = np.zeros_like(Y)
    for i in range(0, 59):
        ax, az, bx, bz = tb.x[i], tb.z[i], tb.x[i+1], tb.z[i+1]; dx, dz = bx-ax, bz-az
        k = np.clip(((wx-ax)*dx + (wz-az)*dz) / (dx*dx+dz*dz), 0, 1)
        d = np.hypot(wx-ax-k*dx, wz-az-k*dz); r = tb.r[i]*(1-k) + tb.r[i+1]*k; m = d / r < best / br
        best = np.where(m, d, best); br = np.where(m, r, br); bu = np.where(m, (i+k)/59, bu)
    carve(best, br, br * 1.25); phase = np.where(best < .8, bu * 7, phase)
    cart = np.maximum(cart, nsm((.30 - (best - br)) / .12) * nsm((best - br) / .05) * nsm((.72 - bu) / .1))
    ox, oz = tb.o; carve(np.hypot((wx-ox)/.62, (wz-oz)/1.0), 1., .75)               # носоглотка
    cx, cz = tb.c; s = tb.cav; carve(np.hypot((wx-cx)/(.36*s), (wz-cz)/(.52*s)), 1., .55)  # барабанная полость
    ex = cx + .36*s; q = np.where(wx > ex, np.abs(wz - cz + .05 - .05*(wx-ex)), 9); carve(q, .30*s, .42)  # слуховой проход
folds = .03 * np.sin((wx * 9 + 4 * fbm(gx, gz, 1.5, 31, 3))) * lum
Y = np.where(DEP > 0, Y + DEP, Y) + folds + .012 * fbm(gx, gz, 14, 41, 2) * lum
# сосуды: искривлённые ветвящиеся линии (изолинии шума)
def vess(f, seed, w): n = np.abs(fbm(gx, gz, f, seed, 3)); return np.exp(-(n / w) ** 2)
va = .9 * vess(.75, 61, .022) * nsm(vnoise(gx, gz, .6, 71) * 2 + .7); vb = vess(.7, 81, .024) * nsm(vnoise(gx, gz, .6, 91) * 2 + .6)
cap = vess(2.6, 101, .035)
out = 1 - lum
far = nsm((NEAR - .30) / .95); Y += .75 * far ** 1.5
Y -= .06 * np.clip(va + vb, 0, 1) * out * (1 - cart)
for _ in range(2 if A.part == 1 else 4):   # сгладить ступеньки на краях разреза
    p_ = np.pad(Y, 1, 'edge'); Y = (p_[1:-1, 1:-1]*2 + p_[:-2, 1:-1] + p_[2:, 1:-1] + p_[1:-1, :-2] + p_[1:-1, 2:]) / 6
C = np.zeros((nz, nx, 4), np.float32); C[..., 3] = 1
def mix(a, b, k): return a * (1 - k[..., None]) + np.array(b) * k[..., None]
base = np.ones((nz, nx, 3)) * np.array((.33, .06, .055))
base[:] = (.50, .17, .14); base = mix(base, (.62, .30, .23), nsm(fbm(gx, gz, 1.2, 111, 3) + .4)); base = mix(base, (.36, .085, .085), nsm(fbm(gx, gz, 2, 121, 3) - .1) * .7)
base = mix(base, (.66, .47, .40), cart * .8); base = mix(base, (.62, .17, .15), lum); base = mix(base, (.5, .03, .03), cap * lum * .55)
base = mix(base, (.55, .008, .012), np.clip(va, 0, 1) * out); base = mix(base, (.035, .07, .30), np.clip(vb, 0, 1) * out)
base = mix(base, (.006, .030, .034), far); C[..., :3] = base; C[..., 3] = .85 * (1 - .8 * far)
me = bpy.data.meshes.new('tissue')
co = np.stack([gx, Y, gz], -1).reshape(-1, 3).astype(np.float32)
idx = np.arange(nx * nz).reshape(nz, nx)
F = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4)
me.vertices.add(len(co)); me.vertices.foreach_set('co', co.ravel()); me.loops.add(F.size); me.loops.foreach_set('vertex_index', F.ravel().astype(np.int32))
me.polygons.add(len(F)); me.polygons.foreach_set('loop_start', np.arange(0, F.size, 4, dtype=np.int32)); me.update(calc_edges=True)
me.polygons.foreach_set('use_smooth', np.ones(len(F), bool))
at = me.color_attributes.new('col', 'FLOAT_COLOR', 'POINT'); at.data.foreach_set('color', C.ravel())
tissue = bpy.data.objects.new('tissue', me); col.objects.link(tissue)

# ---------- материалы ----------
def mat(name, color, rough=.3, sss=0., rad=(1, .3, .2), sc=.06, coat=0., emit=0., alpha=1., trans=0., ior=1.4, vcol=False, bump=0., bs=30):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'); I = b.inputs
    I['Base Color'].default_value = (*color, 1); I['Roughness'].default_value = rough; I['Alpha'].default_value = alpha; I['IOR'].default_value = ior
    I['Subsurface Weight'].default_value = sss; I['Subsurface Radius'].default_value = rad; I['Subsurface Scale'].default_value = sc
    I['Coat Weight'].default_value = coat; I['Coat Roughness'].default_value = .06; I['Transmission Weight'].default_value = trans
    b.subsurface_method = 'BURLEY'   # в 2 раза быстрее случайного блуждания
    if emit: I['Emission Color'].default_value = (*color, 1); I['Emission Strength'].default_value = emit
    if vcol:
        a = nt.nodes.new('ShaderNodeVertexColor'); a.layer_name = 'col'; nt.links.new(a.outputs['Color'], I['Base Color']); nt.links.new(a.outputs['Alpha'], I['Coat Weight'])
    if bump:
        n = nt.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = bs; n.inputs['Detail'].default_value = 2
        g = nt.nodes.new('ShaderNodeNewGeometry'); p = nt.nodes.new('ShaderNodeBump'); p.inputs['Strength'].default_value = bump; p.inputs['Distance'].default_value = .02
        nt.links.new(g.outputs['Position'], n.inputs['Vector']); nt.links.new(n.outputs['Fac'], p.inputs['Height'])
        nt.links.new(p.outputs['Normal'], I['Normal']); nt.links.new(p.outputs['Normal'], I['Coat Normal'])
    return m
me.materials.append(mat('tissue', (.5, .1, .1), .36, .7, coat=.9, vcol=True, bump=.22, bs=16))
M_gold = mat('gold', (1., .42, .04), .3, emit=1.7); M_goldthin = mat('goldthin', (1., .50, .09), .3, emit=1.1)
M_milk = mat('milk', (.93, .89, .80), .12, .6, (.6, .5, .4), .05, coat=1.)
M_amber = mat('amber', (.95, .33, .03), .05, .35, (1, .4, .1), .12, coat=1., alpha=.66)
M_bub = mat('bubble', (1, 1, 1), .02, coat=1., alpha=.22)
lw = M_bub.node_tree.nodes.new('ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = .25
pw = M_bub.node_tree.nodes.new('ShaderNodeMath'); pw.operation = 'MULTIPLY_ADD'; pw.inputs[1].default_value = .75; pw.inputs[2].default_value = .04
M_bub.node_tree.links.new(lw.outputs['Facing'], pw.inputs[0]); M_bub.node_tree.links.new(pw.outputs[0], next(n for n in M_bub.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Alpha'])
M_drum = mat('drum', (.88, .60, .50), .25, .6, coat=1., alpha=.62, bump=.15)
M_bone = mat('bone', (.84, .74, .58), .35, .5, (1, .7, .4), coat=.5, bump=.25)
M_dust = mat('dust', (1., .6, .2), .5, emit=3.)

def curve(name, pts, r, m):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = r; cu.bevel_resolution = 4; cu.use_fill_caps = True
    s = cu.splines.new('POLY'); s.points.add(len(pts) - 1)
    for p, q in zip(s.points, pts): p.co = (*q, 1)
    cu.materials.append(m); o = bpy.data.objects.new(name, cu); col.objects.link(o); return o
def ysurf(x, z):
    i = int(np.clip((x - X0) / (X1 - X0) * (nx-1), 0, nx-1)); j = int(np.clip((z - Z0) / (Z1 - Z0) * (nz-1), 0, nz-1)); return float(Y[j, i])
def rim(tb, sgn):
    P = []
    for i in range(11, 50):
        dx, dz = tb.x[i+1]-tb.x[i-1], tb.z[i+1]-tb.z[i-1]; L = math.hypot(dx, dz); q = tb.r[i] * 1.16
        x, z = tb.x[i] - sgn*dz/L*q, tb.z[i] + sgn*dx/L*q; P.append((x, z))
    ys = np.convolve(np.pad([ysurf(*p) for p in P], 4, 'edge'), np.ones(9)/9, 'valid')
    return [(p[0], y - .035, p[1]) for p, y in zip(P, ys)]
rims = {tb: [curve('rim', rim(tb, s), .014, M_gold) for s in (1, -1)] for tb in (INF, ADU)}
def angle_marks(tb):
    x, z = tb.x[0] - .05, tb.z[0]; R = 2.3; y = -.42
    h = curve('h', [(x + k * (tb.L * .93), y, z) for k in np.linspace(0, 1, 20)], .009, M_goldthin)
    ax = curve('ax', [(x + k*tb.L*.93*math.cos(math.radians(tb.deg)), y, z + k*tb.L*.93*math.sin(math.radians(tb.deg))) for k in np.linspace(0, 1, 20)], .009, M_goldthin)
    arc = curve('arc', [(x + R*math.cos(b), y, z + R*math.sin(b)) for b in np.linspace(0, math.radians(tb.deg), 24)], .013, M_goldthin)
    bpy.data.objects.remove(ax); return [h, arc]
marks = {tb: angle_marks(tb) for tb in (INF, ADU)}

def meta(name, m, res=.035):
    mb = bpy.data.metaballs.new(name); mb.resolution = mb.render_resolution = res; mb.threshold = .35; mb.materials.append(m)
    o = bpy.data.objects.new(name, mb); col.objects.link(o); return mb
def drum_and_ossicles(tb):
    s = tb.cav; cx, cz = tb.c; ex = cx + .36*s; n, k = 40, 14; vs, fs = [], []
    # перепонка: вогнутый конус, вид на разрез под углом
    for i in range(n):
        for j in range(k):
            r = j/(k-1); a = 2*math.pi*i/n; vs.append((-.10*s*(1-r)**1.3, .27*s*r*math.cos(a), .31*s*r*math.sin(a)))
    for i in range(n):
        for j in range(k-1): fs.append((i*k+j, ((i+1) % n)*k+j, ((i+1) % n)*k+j+1, i*k+j+1))
    m = bpy.data.meshes.new('drum'); m.from_pydata(vs, [], fs); m.materials.append(M_drum); [setattr(p, 'use_smooth', True) for p in m.polygons]
    o = bpy.data.objects.new('drum', m); o.location = (ex + .02, .12, cz - .03); o.rotation_euler = (0, math.radians(-14), math.radians(34)); col.objects.link(o)
    sol = o.modifiers.new('t', 'SOLIDIFY'); sol.thickness = .012
    mb = meta('oss%d' % int(s*100), M_bone, .02)
    def rod(a, b, r0, r1, c=12):
        for i in range(c):
            q = i/(c-1); e = mb.elements.new(); e.co = V(*a).lerp(V(*b), q); e.radius = (r0*(1-q)+r1*q) * 1.45 * s
    P = lambda x, y, z: (cx + x*s, y, cz + z*s)
    rod(P(.25, .10, -.05), P(.20, .08, .23), .022, .034); rod(P(.20, .08, .23), P(.18, .08, .33), .030, .036, 5)      # молоточек
    rod(P(.10, .10, .31), P(.02, .12, .28), .036, .024, 6); rod(P(.09, .10, .28), P(.02, .10, .02), .034, .02)         # наковальня
    rod(P(.02, .10, .02), P(-.13, .14, .05), .016, .013); rod(P(.02, .10, .0), P(-.13, .14, -.05), .016, .013); rod(P(-.14, .14, .06), P(-.14, .14, -.06), .018, .018, 6)  # стремя
    return o
drum = drum_and_ossicles(INF); drum_a = drum_and_ossicles(ADU); drum_v = np.array([v.co for v in drum.data.vertices])

# ---------- жидкости ----------
milk = meta('milk', M_milk, .02); milk_e = []
ox, oz, _ = INF.at(0)
for i in range(120):
    e = milk.elements.new(); milk_e.append((e, random.random(), random.uniform(.05, .095), random.uniform(-1, 1), random.uniform(-1, 1), random.random()*6.28))
def sphere(name, m, n):
    import bmesh
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1); me_ = bpy.data.meshes.new(name); bm.to_mesh(me_); bm.free(); me_.materials.append(m)
    [setattr(p, 'use_smooth', True) for p in me_.polygons]; out = []
    for _ in range(n): o = bpy.data.objects.new(name, me_); o.location = (0, 90, 0); col.objects.link(o); out.append(o)
    return out
bubs = [(o, random.random(), random.uniform(.012, .04), random.uniform(-1, 1), random.random()*6.28) for o in sphere('bub', M_bub, 60)]
dust = [(o, V(random.uniform(-3, 3), random.uniform(-4.5, -.5), random.uniform(-5, 5)), random.random()*6.28, random.uniform(.004, .012)) for o in sphere('dust', M_dust, 170)]
AN, AM = 64, 40
def pool(name, m):
    d = bpy.data.meshes.new(name); d.from_pydata([(0, 0, 0)] * (AN*AM), [], [(j*AN+i, j*AN+i+1, (j+1)*AN+i+1, (j+1)*AN+i) for j in range(AM-1) for i in range(AN-1)])
    d.materials.append(m); [setattr(p, 'use_smooth', True) for p in d.polygons]; o = bpy.data.objects.new(name, d); col.objects.link(o); return o
def fill(o, c, a, b, level, t, yb, ya, amp=1.):
    # жидкость в полости: дно по стенке, сверху живая волнистая поверхность
    cx, cz = c; top = -b + 2*b*level; j = np.linspace(0, 1, AM)[:, None] ** 1.5; u = np.linspace(-1, 1, AN)[None]
    z = -b*.998 + (top + b*.998) * j; hw = a*np.sqrt(np.clip(1-(z/b)**2, .0005, 1)); x = hw*u*.99
    z = z + j**4 * amp * (.014*np.sin(x*17 + t*5) + .009*np.sin(x*31 - t*7)); bulge = np.sqrt(np.clip(1-u**2, 0, 1)) * np.sqrt(np.clip(1.01-j**10, 0, 1))
    y = yb - ya*bulge + amp*.007*np.sin(x*24+t*4+z*19)
    P = np.stack(np.broadcast_arrays(x+cx, y, z+cz), -1).reshape(-1, 3); o.data.vertices.foreach_set('co', P.ravel().astype(np.float32)); o.data.update()
    return cz + top
amo = pool('amber', M_amber); mpo = pool('milkpool', M_milk)

# ---------- свет, камера ----------
lights = []
def area(off, e, c, size):
    l = bpy.data.lights.new('l', 'AREA'); l.color = c; l.size = size; o = bpy.data.objects.new('l', l); col.objects.link(o); lights.append((o, V(*off), e))
area((-3.2, -3.2, 3.6), 210, (1., .84, .68), 1.6); area((3.6, -1.6, -1.5), 150, (.18, .75, .85), 1.4); area((2.4, -2.2, 4.), 120, (1., .62, .35), .9)
w = bpy.data.worlds.new('w'); scene.world = w; w.use_nodes = True
bgn = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND'); bgn.inputs['Color'].default_value = (.004, .022, .026, 1)
cam = bpy.data.cameras.new('c'); cam.lens = 50; cam.sensor_fit = 'VERTICAL'; cam.sensor_height = 36; cam.dof.use_dof = True
co_ = bpy.data.objects.new('c', cam); col.objects.link(co_); scene.camera = co_
def P3(p, y=0): return V(p[0], y, p[1])
def key(t, ks):
    """ключи (t, позиция, цель, фокус-y, f) с плавной интерполяцией"""
    if t <= ks[0][0]: return ks[0][1:]
    for a, b in zip(ks, ks[1:]):
        if t < b[0]: k = sm((t-a[0])/(b[0]-a[0])); return a[1].lerp(b[1], k), a[2].lerp(b[2], k), a[3]*(1-k)+b[3]*k
    return ks[-1][1:]
i0, i5, ic = P3(INF.at(.0)[:2]), P3(INF.at(.6)[:2]), P3(INF.c)
MID = V(.25, 0, -.35)
K1 = [(0, i0 + V(-.9, -2.0, .35), i0 + V(.15, 0, 0), .5), (max(1.2, t_short-.75), i5 + V(-.7, -2.2, .5), i5, .5),
      (t_short + .35, MID + V(-1.3, -12.9, .6), MID, 2.2), (CUT, MID + V(1.0, -12.2, .1), MID + V(.05, 0, .05), 2.2)]
K2 = [(CUT, i0 + V(-1.15, -3.3, .75), i0 + V(-.18, 0, -.08), .5), (t_ost + .35, i0 + V(-.15, -2.0, .25), i0 + V(.05, .1, -.05), .4),
      (t_risk + .1, i5 + V(-.35, -2.0, .35), i5 + V(.3, 0, .05), .5), (t_ot - .05, ic + V(-.55, -2.35, .4), ic + V(.03, 0, 0), .55), (D, ic + V(.35, -1.95, .1), ic + V(.05, 0, -.02), .5)]

def update(t):
    pos, tg, fs = key(t, K1 if t < CUT else K2); d = tg - pos
    pos = pos + V(.012*math.sin(t*1.7), 0, .010*math.cos(t*1.3)) * min(1, d.length/3)
    d = tg - pos; co_.location = pos; co_.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler(); cam.dof.focus_distance = d.length; cam.dof.aperture_fstop = fs
    wide = t < CUT and d.length > 6; sc = max(.55, min(2.2, d.length/4.2))
    for o, off, e in lights:
        o.location = tg + off * sc; o.rotation_euler = (-off).to_track_quat('-Z', 'Y').to_euler(); o.data.energy = e * sc * sc
    beat = math.sin(t*7.2) + .5*math.sin(t*14.4 + .6)
    y = Y + lum * (.022*np.sin(phase - t*4.5) + .010*beat) - .012*beat*np.clip(va, 0, 1)*out + .012*np.sin(t*1.8 + gx*1.2)
    co[:, 1] = y.ravel(); me.vertices.foreach_set('co', co.ravel()); me.update()
    for tb, t0 in ((INF, t_short - .45), (ADU, t_short + .05)):
        g = sm((t - t0) / .6) if t < CUT else 0
        for o in rims[tb]: o.data.bevel_factor_end = g; o.hide_render = g < .02
        g = sm((t - t_horiz - (0 if tb is INF else .3)) / .6) if t < CUT else 0
        for o in marks[tb]: o.data.bevel_factor_end = g; o.hide_render = g < .02
    M_gold.node_tree.nodes  # яркость контура слегка «дышит»
    next(n for n in M_gold.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs['Emission Strength'].default_value = 1.6 + .5*math.sin(t*4)
    lev = .10 + .66 * sm((t - t_risk + .3) / (D - t_risk)); top = fill(amo, INF.c, .355, .51, lev, t, .07, .11); amo.hide_render = mpo.hide_render = t < CUT
    mlev = .12 + .27 * sm((t - CUT) / 2.6); mtop = fill(mpo, INF.o, .62, 1.0, mlev, t, .20, .20, 1.5)
    # молоко собирается у устья, часть уходит в просвет трубы
    for e, ph, r, a, b, p in milk_e:
        if t < CUT: e.co = (0, 90 + ph*9, 0); e.radius = .01; continue
        arr = (t - (CUT - .6 + ph*2.4)) / .75; k = sm(arr)
        if ph < .45 and t > t_ost - .5:   # тонкий ручеёк по нижней стенке в просвет
            u = min(.97, max(0, (t - t_ost + .5) * .62 - ph * 1.25)); x, z, rr = INF.at(u); e.co = (x, -.01 + rr*.42, z - rr*.42); e.radius = rr*.72 if u > 0 else .001; continue
        dst = V(ox - .42 + .42*a, .12, mtop - .05)
        src = V(ox - .55 + .22*a, .05 + .1*b, oz + .95 + ph)
        q = src.lerp(dst, max(0, min(1, arr))**1.6); q.y -= .10*math.sin(math.pi*min(1, max(0, arr)))
        e.co = q; e.radius = r * 1.15 if 0 < arr < 1.05 else .001
    cx, cz = INF.c
    for i, (o, ph, r, a, p) in enumerate(bubs):
        if t < CUT: o.location = (0, 90, 0); continue
        if i % 3 == 0:
            o.location = (ox - .35 + .42*a, .0 - .01*math.sin(p), mtop - .02 - .10*abs(math.sin(p*3)) + .015*math.sin(t*3+p)); s = r*.8*sm((t - CUT - .5 - ph)/.4)
        else:
            u = (ph + t*.42) % 1; z = cz - .46 + u*max(.03, top - cz + .45); hw = .33*math.sqrt(max(.01, 1-((z-cz)/.5)**2)); o.location = (cx + a*hw*.75 + .015*math.sin(t*5+p), -.03 + .05*abs(a), z); s = r*(.4+.7*u)
        o.scale = (max(s, 1e-4),)*3
    bul = sm((t - t_risk) / 1.6) if t > CUT else 0; dv = drum_v.copy(); rr = 1 - np.hypot(dv[:, 1]/.27, dv[:, 2]/.31)
    dv[:, 0] += np.clip(rr, 0, 1)**.8 * (.17*bul + .010*beat); drum.data.vertices.foreach_set('co', dv.astype(np.float32).ravel()); drum.data.update()
    for o, l, p, s in dust:
        o.location = l + V(.12*math.sin(t*.7+p), .1*math.cos(t*.5+p), .10*t*.6 + .1*math.sin(t*.9+p)); o.scale = (s * (1.4 if wide else .55),)*3

r = scene.render; r.resolution_x, r.resolution_y, r.fps = A.width, A.width*16//9, FPS; r.use_persistent_data = True
r.engine = 'CYCLES'; cy = scene.cycles; cy.device = 'CPU'; cy.samples = A.samples; cy.use_denoising = True; cy.use_adaptive_sampling = True; cy.adaptive_threshold = .03
cy.max_bounces = 3; cy.diffuse_bounces = 1; cy.glossy_bounces = 1; cy.transparent_max_bounces = 6
scene.view_settings.view_transform = 'AgX'
try: scene.view_settings.look = 'AgX - Medium High Contrast'
except Exception: pass
r.image_settings.file_format = 'PNG'; os.makedirs(A.out, exist_ok=True)
for f in ([int(x) for x in A.list.split(',')] if A.list else range(round(D * FPS))):
    if (f / FPS < CUT) != (A.part == 1): continue
    path = os.path.abspath(f'{A.out}/{f:05d}.png')
    if os.path.exists(path): continue
    t0 = time.time(); update(f / FPS); r.filepath = path + '.tmp.png'; bpy.ops.render.render(write_still=True); os.replace(path + '.tmp.png', path)
    print(f'FRAME {f} {time.time() - t0:.1f}s', flush=True)
