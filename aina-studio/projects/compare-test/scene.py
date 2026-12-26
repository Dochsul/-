"""Сравнительный тест: реальные модели Z-Anatomy (CC BY-SA 4.0, на основе BodyParts3D) + микроуровень.
Запуск из папки проекта:
  python scene.py --engine cycles|eevee --out build/frames_x [--list 0,30] [--width 540] [--samples 10]"""
import bpy, bmesh, json, math, random, os, argparse, time
from mathutils import Vector, noise

ap = argparse.ArgumentParser()
ap.add_argument('--engine', choices=['cycles', 'eevee'], default='cycles')
ap.add_argument('--out', default='build/frames'); ap.add_argument('--list'); ap.add_argument('--width', type=int, default=540)
ap.add_argument('--samples', type=int, default=10)
ap.add_argument('--blend', default=os.environ.get('ZANATOMY_BLEND', '/opt/aina-assets/z-anatomy/Z-Anatomy/Startup.blend'))
A = ap.parse_args()
FPS = 30
T = json.load(open('build/timing.json'))
S = {s['id']: s for s in T['segments']}
D = T['duration']
CUT_B = S['emulsify']['start'] - .08
CUT_C = S['lipase']['start'] - .08
random.seed(5)

def smooth(x): x = max(0., min(1., x)); return x * x * (3 - 2 * x)
V = lambda *a: Vector(a)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene; col = scene.collection

def mat(name, color, rough=.4, sss=0., alpha=1., bump=0., bscale=8., color2=None, cscale=3., emit=0., coat=0.):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes['Principled BSDF']
    def inp(k, v): b.inputs[k].default_value = v
    inp('Base Color', (*color, 1)); inp('Roughness', rough); inp('Alpha', alpha)
    if sss: inp('Subsurface Weight', sss); inp('Subsurface Scale', .08)
    if coat: inp('Coat Weight', coat); inp('Coat Roughness', .08)
    if emit: inp('Emission Color', (*color, 1)); inp('Emission Strength', emit)
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    if color2:
        n = nt.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = cscale; n.inputs['Detail'].default_value = 6
        r = nt.nodes.new('ShaderNodeValToRGB'); e = r.color_ramp.elements
        e[0].position, e[1].position = .38, .66; e[0].color = (*color, 1); e[1].color = (*color2, 1)
        nt.links.new(geo.outputs['Position'], n.inputs['Vector']); nt.links.new(n.outputs['Fac'], r.inputs['Fac'])
        nt.links.new(r.outputs['Color'], b.inputs['Base Color'])
    if bump:
        n = nt.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = bscale; n.inputs['Detail'].default_value = 5
        bp = nt.nodes.new('ShaderNodeBump'); bp.inputs['Strength'].default_value = bump; bp.inputs['Distance'].default_value = .08
        nt.links.new(geo.outputs['Position'], n.inputs['Vector']); nt.links.new(n.outputs['Fac'], bp.inputs['Height'])
        nt.links.new(bp.outputs['Normal'], b.inputs['Normal'])
    return m

M_gb = mat('gb', (.07, .18, .03), .3, 1, bump=.3, bscale=9, color2=(.17, .25, .045), coat=.5)
M_liver = mat('liver', (.2, .035, .022), .34, 1, alpha=.30, bump=.25, bscale=13, color2=(.1, .014, .012), coat=.3)
M_duo = mat('duo', (.6, .22, .15), .34, 1, alpha=.62, bump=.45, bscale=11, color2=(.45, .1, .08), coat=.4)
M_panc = mat('panc', (.7, .43, .17), .45, 1, bump=.8, bscale=8, color2=(.52, .27, .09), cscale=6, coat=.2)
M_duct = mat('duct', (.25, .42, .07), .22, alpha=.45, coat=.5)
M_pduct = mat('pduct', (.8, .6, .25), .35, 1)
M_bile = mat('bile', (.45, .58, .015), .15, emit=1.1)
M_fat = mat('fat', (1., .45, .015), .14, 1, bump=.12, bscale=5, coat=1.)
M_salt = mat('salt', (.1, .75, .22), .25, emit=1.2)
M_gly = mat('glycerol', (.85, .85, .9), .25, emit=.25)
M_tail = mat('tail', (1., .82, .3), .25, emit=.55)
M_lip = mat('lipase', (.26, .09, .55), .35, 1, bump=.5, bscale=14, color2=(.45, .16, .7), coat=.4)
M_colip = mat('colipase', (.75, .2, .35), .35, 1, bump=.4, bscale=16)
M_dust = mat('dust', (.5, .6, .8), .5, emit=.6)

# ---------- реальные модели ----------
SCALE, ORIGIN = 40., V(-.035, -.04, 1.125)
def W(p): return (Vector(p) - ORIGIN) * SCALE
NAMES = ['Gallbladder', 'Duodenum', 'Liver', 'Pancreas', 'Bile duct', 'Pancreatic duct']
with bpy.data.libraries.load(A.blend) as (src, dst):
    dst.objects = [n for n in NAMES if n in src.objects]
src_objs = {}
for o in dst.objects:
    col.objects.link(o); src_objs[o.name] = o
assert len(src_objs) == len(NAMES), 'в файле нет нужных органов'
bpy.context.view_layer.update()

def curve_points(o):
    s = o.data.splines[0]
    pts = s.bezier_points if s.type == 'BEZIER' else s.points
    return [W(o.matrix_world @ p.co.to_3d()) for p in pts]
BILE = curve_points(src_objs['Bile duct'])
PANC_LINES = []
for s in src_objs['Pancreatic duct'].data.splines:
    pts = s.bezier_points if s.type == 'BEZIER' else s.points
    PANC_LINES.append([W(src_objs['Pancreatic duct'].matrix_world @ p.co.to_3d()) for p in pts])

def take(name, m, subdiv=0):
    o = src_objs[name]
    if subdiv:
        md = o.modifiers.new('s', 'SUBSURF'); md.levels = md.render_levels = subdiv
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    mw = o.matrix_world.copy()
    for v in me.vertices: v.co = W(mw @ v.co)
    me.materials.clear(); me.materials.append(m)
    for p in me.polygons: p.use_smooth = True; p.material_index = 0
    n = bpy.data.objects.new('a_' + name, me); col.objects.link(n); return n
gb = take('Gallbladder', M_gb, 2)
duo = take('Duodenum', M_duo, 1)
liver = take('Liver', M_liver)
panc = take('Pancreas', M_panc)
for o in list(src_objs.values()): bpy.data.objects.remove(o, do_unlink=True)

def catmull(pts, n):
    P = [2 * pts[0] - pts[1]] + pts + [2 * pts[-1] - pts[-2]]; seg = len(P) - 3; out = []
    for i in range(n):
        u = i / (n - 1) * seg; k = min(int(u), seg - 1); t = u - k; a, b, c, d = P[k:k + 4]
        out.append(.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t ** 3))
    return out

def curve_obj(name, lines, radius, m):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = radius; cu.bevel_resolution = 6; cu.use_fill_caps = True
    for pts in lines:
        if len(pts) < 2: continue
        s = cu.splines.new('POLY'); s.points.add(len(pts) - 1)
        for p, q in zip(s.points, pts): p.co = (*q, 1)
    cu.materials.append(m)
    o = bpy.data.objects.new(name, cu); col.objects.link(o); return o
bile_path = catmull(BILE, 140)
curve_obj('bile_duct', [bile_path], .068, M_duct)
curve_obj('panc_duct', [PANC_LINES[0]], .04, M_pduct)
NECK, PAP = BILE[0].copy(), BILE[-1].copy()
gb_base = [v.co.copy() for v in gb.data.vertices]
FUNDUS = max(gb_base, key=lambda p: (p - NECK).length)
AXIS = FUNDUS - NECK

# ---------- частицы ----------
def ico(name, r, m, sub=2, disp=0., dscale=2., loc=(0, 0, 0), scale=(1, 1, 1)):
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    if disp:
        for v in bm.verts: v.co *= 1 + noise.noise(v.co * dscale + Vector(loc)) * disp
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    me.materials.append(m)
    o = bpy.data.objects.new(name, me); o.location = loc; o.scale = scale; col.objects.link(o); return o
HIDE = (0, -80, 0)
def pool(n, proto):
    proto.location = HIDE; out = [proto]
    for i in range(n - 1):
        o = bpy.data.objects.new(f'{proto.name}{i}', proto.data); o.location = HIDE; col.objects.link(o); out.append(o)
    return out
def along(path, u):
    u = max(0., min(1., u)) * (len(path) - 1); i = min(int(u), len(path) - 2); return path[i].lerp(path[i + 1], u - i)
def rdir():
    z = random.uniform(-1, 1); a = random.uniform(0, 6.283); r = math.sqrt(1 - z * z); return V(r * math.cos(a), r * math.sin(a), z)

bile = pool(110, ico('pb', .042, M_bile))
bile_seed = [(random.random(), rdir(), random.uniform(.6, 1.2)) for _ in bile]

# микросцена 1: эмульгирование и мицеллы
C1 = V(40, 0, 0)
big = ico('globule', 1., M_fat, 6, .05, 1.6, C1); big_v = [v.co.copy() for v in big.data.vertices]
drops = pool(30, ico('pd', 1., M_fat, 4, .04, 2.))
dpos = []
while len(dpos) < 30:
    p = V(random.uniform(-1.3, 1.3), random.uniform(-.8, 1.6), random.uniform(-2.2, 2.2)); r = random.uniform(.13, .27)
    if all((p - q).length > r + s + .14 for q, s in dpos): dpos.append((p, r))
def salt_proto(name):
    o = ico(name, 1., M_salt, 2)
    for v in o.data.vertices: v.co.z *= 1.9
    return o
salts = pool(420, salt_proto('ps'))
salt_seed = [(i % 30, rdir(), random.random(), rdir()) for i in range(420)]
MIC = 9
mic_salt = pool(MIC * 18, salt_proto('pm'))
mic_fat = pool(MIC * 5, ico('pmf', .035, M_tail, 2))
mic_seed = [(random.randrange(30), rdir(), random.random() * .7) for _ in range(MIC)]
mic_dirs = [rdir() for _ in range(18)]

# микросцена 2: поверхность капли, триглицериды, липаза с колипазой
C2 = V(80, 0, 0)
R = 2.5
CS = C2 + V(0, R - .1, -1.0)          # центр крупной капли
ico('surface', R, mat('surf', (.33, .1, .002), .28, 1, bump=.35, bscale=6, coat=.6), 6, .012, 2.5, CS)
def surf(x, z):
    """точка на передней поверхности капли и нормаль"""
    p = V(x, 0, z) + C2
    y = CS.y - math.sqrt(max(.01, R * R - (p.x - CS.x) ** 2 - (p.z - CS.z) ** 2))
    q = V(p.x, y, p.z); return q, (q - CS).normalized()
def molecule():
    """триглицерид: три глицериновых шарика и три хвоста (по 7 звеньев)"""
    heads = pool(3, ico(f'g{random.random()}', .062, M_gly))
    tails = [pool(7, ico(f't{random.random()}', .046, M_tail)) for _ in range(3)]
    return heads, tails
TG_POS = [(-.55, .55), (.45, .25), (-.25, -.45), (.75, -.75), (-.85, -.1), (.15, .95)]
tgs = [molecule() for _ in TG_POS]
CUT_N = 4                              # сколько молекул фермент успевает расщепить
lipase = ico('lipase', .30, M_lip, 4, .28, 4.5); colip = ico('colipase', .14, M_colip, 3, .25, 8.)
mics_salts = pool(70, salt_proto('pz'))
salt2 = [(random.uniform(-1.6, 1.6), random.uniform(-2.3, 1.8), random.random()) for _ in mics_salts]

dust_p = ico('dust', .012, M_dust, 1); dust = []
for i, o in enumerate(pool(180, dust_p)):
    base = [V(0, 0, 0), C1, C2][i % 3]
    l = base + V(random.uniform(-3.5, 3.5), random.uniform(1.5, 6), random.uniform(-4, 4))
    o.scale = [random.uniform(.4, 1.5)] * 3; dust.append((o, l, random.random() * 6.28))

# ---------- свет и камера ----------
def area(loc, target, energy, color, size):
    l = bpy.data.lights.new('l', 'AREA'); l.energy = energy; l.color = color; l.size = size
    o = bpy.data.objects.new('l', l); o.location = loc; col.objects.link(o)
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
for base in (V(0, 0, 0), C1, C2):
    area(base + V(-4, -5, 4), base, 430, (1, .87, .76), 3)
    area(base + V(4.5, 2.5, 1.5), base, 520, (.45, .65, 1), 2)
    area(base + V(3, -5, -3), base, 110, (1, .62, .55), 4)
w = bpy.data.worlds.new('w'); scene.world = w; w.use_nodes = True
nt = w.node_tree; bg = nt.nodes['Background']
tc = nt.nodes.new('ShaderNodeTexCoord'); nz = nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 2.2
rp = nt.nodes.new('ShaderNodeValToRGB'); e = rp.color_ramp.elements
e[0].position, e[1].position = .35, .75; e[0].color = (.004, .006, .014, 1); e[1].color = (.06, .018, .024, 1)
nt.links.new(tc.outputs['Generated'], nz.inputs['Vector']); nt.links.new(nz.outputs['Fac'], rp.inputs['Fac'])
nt.links.new(rp.outputs['Color'], bg.inputs['Color'])
cam = bpy.data.cameras.new('c'); cam.lens = 55; cam.dof.use_dof = True; cam.dof.aperture_fstop = .3
co = bpy.data.objects.new('c', cam); col.objects.link(co); scene.camera = co

GBC = sum(gb_base, V(0, 0, 0)) / len(gb_base)
def shot(t):
    if t < CUT_B:
        k = smooth(t / CUT_B)
        tg = V(-.3, 0, .35).lerp(V(.1, 0, -.75), k)
        pos = tg + V(-1.6, -9.2, 1.0).lerp(V(-.6, -11.2, .5), k)
    elif t < CUT_C:
        k = smooth((t - CUT_B) / (CUT_C - CUT_B))
        tg = C1.copy(); pos = C1 + V(.2, -5.6, .1).lerp(V(-.5, -6.6, .3), k)
    else:
        k = smooth((t - CUT_C) / (D - CUT_C))
        tg = C2 + V(0, 0, .05); pos = C2 + V(-1.1, -6.9, 1.0).lerp(V(.4, -6.0, .4), k)
    return pos, tg

def update(t):
    pos, tg = shot(t)
    co.location = pos; co.rotation_euler = (tg - pos).to_track_quat('-Z', 'Y').to_euler()
    cam.dof.focus_distance = (tg - pos).length
    # пузырь сокращается к шейке (ускорено)
    c = smooth((t - .25) / (CUT_B - .5))
    out = []
    for p in gb_base:
        h = max(0., min(1., (p - NECK).dot(AXIS) / AXIS.length_squared))
        foot = NECK + AXIS * h
        rip = 1 + .015 * math.sin(h * 14 - t * 8) * (1 if 0 < c < 1 else 0)
        q = foot + (p - foot) * (1 - .30 * c * smooth(h * 2.2)) * rip
        out.append(q - AXIS * (.16 * c * h))
    gb.data.vertices.foreach_set('co', [x for v in out for x in v]); gb.data.update()
    # желчь по протоку и в просвет кишки
    for o, (ph, d, s) in zip(bile, bile_seed):
        trav = (t - .2) * .62 - ph
        if trav < 0 or t >= CUT_B: o.location = HIDE; continue
        u = trav % 1
        if u < .8:
            o.location = along(bile_path, u / .8) + d * .032
        else:
            k = (u - .8) / .2
            o.location = PAP + V(-.28 * k, 0, -.45 * k * k) + d * (.03 + .22 * k)
        o.scale = (s, s, s)
    # эмульгирование
    d1 = CUT_C - CUT_B
    br = smooth((t - CUT_B - .3) / (d1 * .55))
    big.data.vertices.foreach_set('co', [x for v in big_v for x in v * (1 + (.03 + .3 * smooth((t - CUT_B) / 1.)) * noise.noise(v * 2.4 + V(0, 0, t * .4)))]); big.data.update()
    big.scale = (max(.001, 1 - smooth(br / .45)),) * 3
    centers = []
    for i, (o, (p, r)) in enumerate(zip(drops, dpos)):
        k = smooth((br - (i % 6) * .04) / .7)
        c_ = C1 + p * (.25 + .75 * k) + V(.04 * math.sin(t * 1.7 + i), 0, .05 * math.cos(t * 1.3 + i * 2))
        rr = r * smooth(br / .35)
        o.location = c_ if rr > .005 else HIDE; o.scale = (max(rr, .001),) * 3; centers.append((c_, rr))
    for o, (k, dr, ph, far) in zip(salts, salt_seed):
        arrive = smooth((t - CUT_B - ph * .4) / .65)
        home = C1 + dr * 1.06
        if br > .02: home = home.lerp(centers[k][0] + dr * (centers[k][1] + .022), smooth(br / .35))
        o.location = (C1 + far * 3.2).lerp(home, arrive); o.rotation_euler = dr.to_track_quat('Z', 'Y').to_euler(); o.scale = (.021,) * 3
    for i, (k, dr, delay) in enumerate(mic_seed):
        a = (t - CUT_B - d1 * .5 - delay) / 1.0
        c_, rr = centers[k]
        pos_ = c_ + dr * (rr + .05 + .45 * smooth(a)) + V(0, -.35 * smooth(a), 0)
        for j, dd in enumerate(mic_dirs):
            o = mic_salt[i * 18 + j]
            o.location = pos_ + dd * .105 if a > 0 else HIDE; o.rotation_euler = dd.to_track_quat('Z', 'Y').to_euler(); o.scale = (.026,) * 3
        for j in range(5):
            mic_fat[i * 5 + j].location = pos_ + mic_dirs[j * 3] * .04 if a > 0 else HIDE
    # липаза отщепляет две крайние жирные кислоты, остаётся 2-моноацилглицерол
    d2 = D - CUT_C
    step = (d2 - .55) / CUT_N
    path = [surf(*TG_POS[i]) for i in range(CUT_N)]
    hold = [p + n * .50 for p, n in path]
    stops = [C2 + V(-1.8, -1.0, 1.3)] + hold
    times = [CUT_C] + [CUT_C + .4 + i * step for i in range(CUT_N)]
    lp = stops[-1]
    for i in range(len(times) - 1):
        if t < times[i + 1]:
            lp = stops[i].lerp(stops[i + 1], smooth((t - times[i]) / (times[i + 1] - times[i]))); break
    wob = V(.015 * math.sin(t * 13), 0, .015 * math.cos(t * 11))
    lipase.location = lp + wob; lipase.rotation_euler = (t * .5, t * .3, 0)
    colip.location = lp + wob + V(.29, .06, -.2)
    for i, ((x, z), (heads, tails)) in enumerate(zip(TG_POS, tgs)):
        p, n = surf(x, z)
        side = n.orthogonal().normalized()
        side = (V(1, 0, 0) - n * n.x).normalized()
        up = n.cross(side).normalized()
        cut = smooth((t - (CUT_C + .45 + i * step)) / .9) if i < CUT_N else 0.
        for j in range(3):
            off = up * (.135 * (j - 1))
            free = (side * (.45 if j == 0 else -.45) + n * .55 + up * (.35 * (j - 1))) * cut if j != 1 else (n * .28 - up * .1) * cut
            base = p + n * .07 + off + free
            heads[j].location = base if (j == 1 or cut == 0) else HIDE
            tip_dir = (side + n * (.12 + .5 * cut)).normalized()
            for k, seg in enumerate(tails[j]):
                seg.location = base + tip_dir * (.075 * (k + 1)) + up * (.018 * math.sin(k * 1.9 + t * 4 + i + j) * (1 + cut))
    for o, (x, z, ph) in zip(mics_salts, salt2):
        p, n = surf(x, z)
        o.location = p + n * (.06 + .5 * (ph > .65) * (1 + math.sin(t * 2 + ph * 20)) * .4)
        o.rotation_euler = n.to_track_quat('Z', 'Y').to_euler(); o.scale = (.03,) * 3
    for o, l, ph in dust:
        o.location = l + V(.08 * math.sin(t * .6 + ph), 0, .1 * math.cos(t * .5 + ph))

r = scene.render
r.resolution_x, r.resolution_y, r.fps = A.width, A.width * 16 // 9, FPS
r.use_persistent_data = True
if A.engine == 'cycles':
    r.engine = 'CYCLES'; cy = scene.cycles; cy.device = 'CPU'; cy.samples = A.samples; cy.use_denoising = True
    cy.use_adaptive_sampling = True; cy.adaptive_threshold = .03
    cy.max_bounces = 5; cy.diffuse_bounces = 2; cy.glossy_bounces = 2; cy.transparent_max_bounces = 10
else:
    r.engine = 'BLENDER_EEVEE'; scene.eevee.taa_render_samples = 16
scene.view_settings.view_transform = 'AgX'
try: scene.view_settings.look = 'AgX - Medium High Contrast'
except Exception: pass
r.image_settings.file_format = 'PNG'

total = round(D * FPS)
frames = [int(x) for x in A.list.split(',')] if A.list else range(total)
os.makedirs(A.out, exist_ok=True)
for f in frames:
    path = os.path.abspath(f'{A.out}/{f:05d}.png')
    if os.path.exists(path): continue
    t0 = time.time(); update(f / FPS)
    r.filepath = path + '.tmp.png'; bpy.ops.render.render(write_still=True); os.replace(path + '.tmp.png', path)
    print(f'FRAME {f} {time.time() - t0:.1f}s', flush=True)
