"""Процедурная анимация: холецистокинин -> сокращение желчного пузыря -> эмульгирование.
Запуск: python scenes/scene.py --frames 0:N --out build/frames [--samples 16 --scale 1]
Кадр X = вправо на экране (анатомически левая сторона пациента), вид спереди."""
import bpy, json, math, random, sys, os, argparse, time
from mathutils import Vector, noise

ap=argparse.ArgumentParser()
ap.add_argument('--frames',default=None); ap.add_argument('--list',default=None)
ap.add_argument('--out',default='build/frames'); ap.add_argument('--samples',type=int,default=16)
ap.add_argument('--width',type=int,default=540)
A=ap.parse_args()
FPS=30
T=json.load(open('build/timing.json'))
S={s['id']:s for s in T['segments']}
CUT_B=S['contract']['start']-0.1; CUT_C=S['emulsify']['start']-0.1
random.seed(7)

def clamp(x,a=0.,b=1.): return max(a,min(b,x))
def smooth(x): x=clamp(x); return x*x*(3-2*x)
def V(*a): return Vector(a)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
col=scene.collection

# ---------- материалы ----------
def mat(name,color,rough=.4,sss=.0,sss_scale=.12,alpha=1.,bump=0.,bscale=8.,color2=None,cscale=3.,emit=0.,coat=0.):
    m=bpy.data.materials.new(name); m.use_nodes=True
    nt=m.node_tree; b=nt.nodes['Principled BSDF']
    def inp(k,v):
        if k in b.inputs: b.inputs[k].default_value=v
    inp('Base Color',(*color,1)); inp('Roughness',rough); inp('Alpha',alpha)
    if sss: inp('Subsurface Weight',sss); inp('Subsurface Scale',sss_scale)
    if coat: inp('Coat Weight',coat); inp('Coat Roughness',.08)
    if emit: inp('Emission Color',(*color,1)); inp('Emission Strength',emit)
    tc=nt.nodes.new('ShaderNodeNewGeometry')
    if color2:
        n=nt.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value=cscale; n.inputs['Detail'].default_value=6
        r=nt.nodes.new('ShaderNodeValToRGB'); r.color_ramp.elements[0].position=.38; r.color_ramp.elements[1].position=.66
        r.color_ramp.elements[0].color=(*color,1); r.color_ramp.elements[1].color=(*color2,1)
        nt.links.new(tc.outputs['Position'],n.inputs['Vector']); nt.links.new(n.outputs['Fac'],r.inputs['Fac'])
        nt.links.new(r.outputs['Color'],b.inputs['Base Color'])
    if bump:
        v=nt.nodes.new('ShaderNodeTexNoise'); v.inputs['Scale'].default_value=bscale; v.inputs['Detail'].default_value=5
        bp=nt.nodes.new('ShaderNodeBump'); bp.inputs['Strength'].default_value=bump; bp.inputs['Distance'].default_value=.08
        nt.links.new(tc.outputs['Position'],v.inputs['Vector']); nt.links.new(v.outputs['Fac'],bp.inputs['Height'])
        nt.links.new(bp.outputs['Normal'],b.inputs['Normal'])
    return m

M_liver=mat('liver',(.17,.028,.018),.32,1,.08,bump=.25,bscale=14,color2=(.09,.012,.01),cscale=4,coat=.3)
M_gb=mat('gb',(.075,.17,.035),.28,1,.12,bump=.3,bscale=9,color2=(.17,.24,.05),cscale=2.5,coat=.5)
M_duo=mat('duo',(.55,.19,.13),.34,1,.12,bump=.35,bscale=11,color2=(.42,.09,.07),cscale=3,coat=.4)
M_muc=mat('mucosa',(.56,.13,.10),.3,1,.08,bump=.8,bscale=28,color2=(.70,.24,.16),cscale=5,coat=.5)
M_panc=mat('panc',(.68,.42,.17),.45,1,.1,bump=.7,bscale=9,color2=(.52,.27,.09),cscale=7,coat=.2)
M_duct=mat('duct',(.28,.42,.08),.22,alpha=.42,coat=.5,bump=.15,bscale=18)
M_pduct=mat('pduct',(.75,.55,.22),.35,1,.05)
M_art=mat('artery',(.45,.008,.008),.25,alpha=.55,coat=.5)
M_bile=mat('bile',(.42,.55,.015),.15,emit=.9)
M_cck=mat('cck',(1.,.55,.05),.3,emit=5.)
M_fat=mat('fat',(1.,.43,.015),.12,1,.25,bump=.12,bscale=5,coat=1.)
M_salt=mat('salt',(.12,.75,.22),.25,emit=1.4)
M_dust=mat('dust',(.5,.6,.8),.5,emit=.6)

def obj(name,verts,faces,m,smoothf=True):
    me=bpy.data.meshes.new(name); me.from_pydata(verts,[],faces); me.update()
    if smoothf:
        for p in me.polygons: p.use_smooth=True
    me.materials.append(m)
    o=bpy.data.objects.new(name,me); col.objects.link(o); return o

def spline(pts,n):
    P=[Vector(p) for p in pts]; P=[2*P[0]-P[1]]+P+[2*P[-1]-P[-2]]
    seg=len(P)-3; out=[]
    for i in range(n):
        u=i/(n-1)*seg; k=min(int(u),seg-1); t=u-k
        p0,p1,p2,p3=P[k:k+4]
        out.append(.5*((2*p1)+(-p0+p2)*t+(2*p0-5*p1+4*p2-p3)*t*t+(-p0+3*p1-3*p2+p3)*t*t*t))
    return out

def frames_of(path):
    res=[]; nrm=None
    for i,p in enumerate(path):
        tg=(path[min(i+1,len(path)-1)]-path[max(i-1,0)]).normalized()
        if nrm is None:
            nrm=tg.orthogonal().normalized()
        nrm=(nrm-tg*nrm.dot(tg)).normalized()
        res.append((p,tg,nrm,tg.cross(nrm)))
    return res

def tube(name,pts,radius,m,n=60,k=28,disp=0.,dscale=3.,cap=True,hole=None):
    path=spline(pts,n); F=frames_of(path); verts=[]; axis=[]; idx=[]
    for i,(p,tg,a,b) in enumerate(F):
        u=i/(n-1)
        for j in range(k):
            th=2*math.pi*j/k
            d=a*math.cos(th)+b*math.sin(th)
            r=radius(u,th) if callable(radius) else radius
            q=p+d*r
            if disp: q+=d*noise.noise(q*dscale)*disp
            verts.append(q); axis.append(p); idx.append(u)
    faces=[]
    for i in range(n-1):
        for j in range(k):
            f=(i*k+j,i*k+(j+1)%k,(i+1)*k+(j+1)%k,(i+1)*k+j)
            if hole and hole(sum((verts[x] for x in f),Vector())/4, sum((axis[x] for x in f),Vector())/4): continue
            faces.append(f)
    if cap:
        for end,i in ((0,0),(1,n-1)):
            c=len(verts); verts.append(path[i]); axis.append(path[i]); idx.append(float(end))
            for j in range(k):
                f=(i*k+j,i*k+(j+1)%k,c); faces.append(f if end else f[::-1])
    o=obj(name,verts,faces,m)
    o['path']=[list(p) for p in path]
    return o,[v.copy() for v in verts],axis,idx,path

def along(path,u):
    u=clamp(u)*(len(path)-1); i=min(int(u),len(path)-2); return path[i].lerp(path[i+1],u-i)

def ico(name,r,m,sub=2,disp=0.,dscale=2.,loc=(0,0,0),scale=(1,1,1)):
    import bmesh
    bm=bmesh.new(); bmesh.ops.create_icosphere(bm,subdivisions=sub,radius=r)
    for v in bm.verts:
        if disp: v.co*=1+noise.noise(v.co*dscale+Vector(loc))*disp
    me=bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth=True
    me.materials.append(m)
    o=bpy.data.objects.new(name,me); o.location=loc; o.scale=scale; col.objects.link(o); return o

def inst(name,proto,loc=(0,0,0)):
    o=bpy.data.objects.new(name,proto.data); o.location=loc; col.objects.link(o); return o

# ---------- анатомия ----------
# печень: доли из деформированных эллипсоидов над и позади пузыря
def blob(name,loc,sc,m,disp=.12,dscale=1.3,sub=5):
    return ico(name,1.,m,sub,disp,dscale,loc,sc)
liver=blob('liver',(-1.05,1.45,2.35),(1.55,.8,.95),M_liver,.1)
liver.rotation_euler=(0,math.radians(-14),0)
liver2=blob('liver_left',(.55,1.6,2.55),(1.15,.55,.6),M_liver,.1)

# желчный пузырь: грушевидный, дно направлено вниз, вперёд и вправо от пациента
def gb_r(u,th):
    # u: 0 = дно, 1 = шейка
    keys=[(0,.02),(.05,.22),(.14,.35),(.30,.43),(.48,.38),(.66,.27),(.82,.16),(.93,.12),(1,.08)]
    for (a,ra),(b,rb) in zip(keys,keys[1:]):
        if u<=b: return ra+(rb-ra)*smooth((u-a)/(b-a))
    return .08
GB_PTS=[(-1.42,-.48,.92),(-1.17,-.27,1.17),(-.87,-.04,1.45),(-.64,.12,1.62),(-.48,.22,1.60)]
gb,gb_v,gb_ax,gb_u,gb_path=tube('gallbladder',GB_PTS,gb_r,M_gb,n=70,k=48,disp=.025,dscale=5)

J=(0.02,.48,1.45)
tube('cystic',[(-.50,.21,1.61),(-.36,.34,1.72),(-.22,.42,1.56),J],lambda u,th:.075+.008*math.sin(u*38),M_duct,n=50,k=20)
tube('hepatic',[(-.38,1.0,2.25),(-.12,.72,1.92),J],.095,M_duct,n=30,k=20,cap=False)
P=(-.74,.27,-.50)
CBD_PTS=[J,(-.05,.56,.95),(-.22,.56,.25),(-.50,.45,-.28),P]
_,_,_,_,cbd_path=tube('cbd',CBD_PTS,lambda u,th:.10*(1-.35*smooth((u-.86)/.14)),M_duct,n=70,k=22,cap=False)
BILE_PATH=spline([(-.95,-.10,1.36),(-.64,.12,1.62),(-.40,.31,1.70),(-.22,.42,1.56)]+CBD_PTS,160)

# двенадцатиперстная кишка (подкова), окно в нисходящей части
DUO_PTS=[(1.75,-.05,.78),(.85,0,.86),(-.15,0,.90),(-.80,0,.62),(-1.02,0,-.05),(-1.04,0,-.62),(-.92,0,-1.18),(-.42,0,-1.52),(.45,.02,-1.58),(1.45,.12,-1.36),(2.1,.2,-1.0)]
def in_window(c,a):
    if not(-1.12<c.z<.12 and c.x<-.45): return False
    d=c-a; ang=math.degrees(math.atan2(d.x,-d.y))
    edge=66-30*((c.z+.5)/.62)**4
    return abs(ang)<edge
duo,duo_v,duo_ax,duo_u,duo_path=tube('duodenum',DUO_PTS,.40,M_duo,n=220,k=72,disp=.012,dscale=4,cap=False,hole=in_window)
def folds(u,th):
    f=max(0,math.sin(u*190+1.3*math.sin(th*3)+noise.noise(V(u*9,th,0))*2))**2
    near=smooth((abs(u-PAP_U)-.012)/.02)
    return .355-.065*f*near
PAP_U=min(range(220),key=lambda i:(duo_path[i]-V(*P)).length)/219
inner,in_v,in_ax,in_u,_=tube('mucosa',DUO_PTS,folds,M_muc,n=420,k=96,cap=False,hole=in_window)
# гладкий кант по краю анатомического выреза
def rim_point(z,side):
    c=min((p for p in duo_path if p.x<-.5),key=lambda p:abs(p.z-z)).copy()
    i=min(range(1,len(duo_path)-1),key=lambda i:(duo_path[i]-c).length)
    tg=duo_path[i+1]-duo_path[i-1]; c+=tg*((z-c.z)/tg.z)
    edge=math.radians(66-30*((z+.5)/.62)**4)
    nx=V(0,-1,0).cross(tg).normalized()
    if nx.x<0: nx=-nx
    return c+(V(0,-1,0)*math.cos(edge)+nx*math.sin(edge)*side)*.385
zs=[.12-1.24*i/24 for i in range(25)]
loop=[rim_point(z,-1) for z in zs]+[rim_point(z,1) for z in zs[::-1]]
def arc(z,a,b,flip):
    m=(a+b)/2+V(0,-.16,0); return [a.lerp(m,.55)+V(0,-.03,0),m,b.lerp(m,.55)+V(0,-.03,0)]
loop=loop[:25]+arc(-1.12,loop[24],loop[25],0)+loop[25:]+arc(.12,loop[-1],loop[0],1)+loop[:2]
rim,rim_v,rim_ax,rim_u,_=tube('rim',loop,.036,M_muc,n=260,k=12,cap=False)

# большой сосочек и сфинктер Одди
papilla=ico('papilla',.085,M_muc,3,loc=P,scale=(1,1,.8))
def torus(name,major,minor,loc,direction,m):
    bpy.ops.mesh.primitive_torus_add(major_radius=major,minor_radius=minor,major_segments=36,minor_segments=12,location=loc)
    o=bpy.context.object; o.name=name; o.data.materials.append(m)
    for p in o.data.polygons: p.use_smooth=True
    o.rotation_euler=Vector(direction).to_track_quat('Z','Y').to_euler(); return o
pc=along(duo_path,PAP_U); inward=(pc-V(*P)).normalized()
oddi=torus('oddi',.052,.028,V(*P)+inward*.075,inward,mat('oddi',(.75,.22,.18),.3,1,.05,coat=.5))

# поджелудочная железа и её проток
pl=[((-.28,.62,-.55),.36),((.02,.66,-.42),.38),((.38,.70,-.30),.33),((.74,.74,-.20),.30),((1.10,.78,-.08),.27),((1.45,.82,.04),.23),((-.12,.66,-.85),.30)]
for i,(c,r) in enumerate(pl):
    ico(f'panc{i}',r,M_panc,5,.16,7.,c,(1.15,.7,.9))
tube('pancreatic_duct',[(1.4,.52,.0),(.75,.45,-.22),(.1,.40,-.45),(-.45,.33,-.52),P],.032,M_pduct,n=50,k=12,cap=False)

# сосуды: артерия у пузыря (приносит ХЦК с кровью) и венула в стенке кишки (уносит)
ART=[(.9,.75,1.75),(.2,.45,1.95),(-.35,.10,1.92),(-.78,-.22,1.62),(-1.12,-.40,1.32)]
_,_,_,_,art_path=tube('cystic_artery',ART,.045,M_art,n=60,k=14)
VEN=[(-.53,-.14,-1.06),(-.595,-.2,-.62),(-.60,-.2,-.24),(-.56,-.16,.12),(-.34,0,.42)]
_,_,_,_,ven_path=tube('venule',VEN,.048,M_art,n=60,k=14)

# ---------- частицы ----------
def proto(name,r,m,sub=2,**kw):
    o=ico(name,r,m,sub,**kw); o.location=(0,-60,0); return o
p_bile=proto('pb',.029,M_bile)
bile=[inst(f'b{i}',p_bile) for i in range(150)]
bile_seed=[(random.random(),random.uniform(-1,1),random.uniform(-1,1),random.uniform(-1,1),random.uniform(.55,1.25)) for _ in bile]
p_cck=proto('pc',.020,M_cck,1)
cck=[inst(f'c{i}',p_cck) for i in range(46)]
cck_seed=[(random.random(),random.uniform(-1,1),random.uniform(-1,1),random.uniform(-1,1)) for _ in cck]
cck2=[inst(f'd{i}',p_cck) for i in range(22)]
art_seed=[(random.random(),random.uniform(-1,1),random.uniform(-1,1),random.uniform(.5,1.1)) for _ in cck2]
p_fat=proto('pf',.05,M_fat,3,disp=.08,dscale=20)
fats=[inst(f'f{i}',p_fat) for i in range(26)]
fat_seed=[(random.random(),random.uniform(-.17,.17),random.uniform(-.2,.14),random.uniform(.45,1.3)) for _ in fats]

# ---------- микросцена ----------
C0=V(30,0,0)
big=ico('globule',1.0,M_fat,6,.05,1.6,C0)
big_v=[v.co.copy() for v in big.data.vertices]
def rand_dir():
    z=random.uniform(-1,1); a=random.uniform(0,6.283); r=math.sqrt(1-z*z); return V(r*math.cos(a),r*math.sin(a),z)
p_drop=proto('pd',1.,M_fat,4,disp=.04,dscale=2)
N=34; drops=[]; pos=[]
while len(pos)<N:
    p=V(random.uniform(-1.25,1.25),random.uniform(-.9,1.6),random.uniform(-2.2,2.2))
    r=random.uniform(.13,.29)
    if all((p-q).length>r+s+.14 for q,s in pos): pos.append((p,r))
drops=[inst(f'dr{i}',p_drop) for i in range(N)]
p_salt=proto('ps',1.,M_salt,2)
p_salt.data=p_salt.data.copy()
for v in p_salt.data.vertices: v.co.z*=1.9
salts=[inst(f's{i}',p_salt) for i in range(520)]
salt_seed=[(i%N,rand_dir(),random.random(),rand_dir()) for i in range(len(salts))]

# фоновые взвешенные частицы для глубины
p_dust=proto('pdust',.012,M_dust,1)
dust=[]
for i in range(150):
    base=C0 if i%2 else V(0,0,0)
    o=inst(f'du{i}',p_dust,base+V(random.uniform(-3.5,3.5),random.uniform(-1.5 if i%2 else 2.0,5),random.uniform(-4,4)))
    o.scale=[random.uniform(.3,1.4)]*3; dust.append((o,o.location.copy(),random.random()*6.28))

# ---------- свет, камера ----------
def area(name,loc,target,energy,color,size):
    l=bpy.data.lights.new(name,'AREA'); l.energy=energy; l.color=color; l.size=size
    o=bpy.data.objects.new(name,l); o.location=loc; col.objects.link(o)
    o.rotation_euler=(Vector(target)-Vector(loc)).to_track_quat('-Z','Y').to_euler(); return o
for base in (V(0,0,0),C0):
    area('key',base+V(-3,-4,3),base,230,(1,.86,.74),2.5)
    area('rim',base+V(3.5,2.0,1.5),base,300,(.45,.65,1),1.5)
    area('fill',base+V(2.5,-4,-2),base,55,(1,.6,.55),3)
area('lumen',(-1.55,-1.9,-.15),(-.9,.1,-.55),22,(1,.82,.72),.6)
w=bpy.data.worlds.new('w'); scene.world=w; w.use_nodes=True
nt=w.node_tree; bg=nt.nodes['Background']
tc=nt.nodes.new('ShaderNodeTexCoord'); nz=nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value=2.2
rp=nt.nodes.new('ShaderNodeValToRGB'); rp.color_ramp.elements[0].position=.35; rp.color_ramp.elements[1].position=.75
rp.color_ramp.elements[0].color=(.004,.006,.014,1); rp.color_ramp.elements[1].color=(.055,.016,.022,1)
nt.links.new(tc.outputs['Generated'],nz.inputs['Vector']); nt.links.new(nz.outputs['Fac'],rp.inputs['Fac']); nt.links.new(rp.outputs['Color'],bg.inputs['Color'])
cam=bpy.data.cameras.new('cam'); cam.lens=55; cam.dof.use_dof=True; cam.dof.aperture_fstop=.35
co=bpy.data.objects.new('cam',cam); col.objects.link(co); scene.camera=co

def camkey(keys,t):
    if t<=keys[0][0]: return keys[0][1:]
    for a,b in zip(keys,keys[1:]):
        if t<=b[0]:
            k=smooth((t-a[0])/(b[0]-a[0])); return tuple(Vector(x).lerp(Vector(y),k) for x,y in zip(a[1:],b[1:]))
    return keys[-1][1:]

D=T['duration']
CAM_A=[(0,(-.20,-3.3,.05),(-.95,.05,-.45)),(CUT_B*.55,(-.75,-2.9,-.20),(-.92,.05,-.48)),(CUT_B,(-.05,-4.6,.10),(-.78,.05,-.25))]
dt=CUT_C-CUT_B
CAM_B=[(CUT_B,(-1.9,-5.2,1.75),(-.72,.05,1.38)),(CUT_B+dt*.38,(-1.2,-5.0,1.55),(-.55,.15,1.22)),(CUT_B+dt*.75,(-.3,-4.6,.05),(-.66,.15,-.20)),(CUT_C,(-.55,-2.9,-.30),(-.82,.15,-.55))]
CAM_C=[(CUT_C,tuple(C0+V(.2,-5.4,.1)),tuple(C0)),(D,tuple(C0+V(-.5,-6.6,.35)),tuple(C0+V(0,0,.05)))]

def set_mesh(o,verts):
    o.data.vertices.foreach_set('co',[x for v in verts for x in v]); o.data.update()

def update(t):
    cp,tg=camkey(CAM_A if t<CUT_B else CAM_B if t<CUT_C else CAM_C,t)
    co.location=cp; co.rotation_euler=(Vector(tg)-Vector(cp)).to_track_quat('-Z','Y').to_euler()
    cam.dof.focus_distance=(Vector(tg)-Vector(cp)).length
    # сокращение пузыря (ускорено во времени; реальное опорожнение занимает десятки минут)
    c=smooth((t-CUT_B-.35)/(CUT_C-CUT_B-.8))
    kr=1-.38*c
    fundus=GB_PTS[0]; neck=V(*GB_PTS[-1])
    out=[]
    for v,a,u in zip(gb_v,gb_ax,gb_u):
        ripple=1+.018*math.sin(u*16+t*7)*math.sin(math.pi*u)*(1 if 0<c<1 else .2)
        na=neck.lerp(a,1-.16*c)
        out.append(na+(v-a)*(1-(1-kr)*min(1,(1-u)*2.5))*ripple)
    set_mesh(gb,out)
    # перистальтика кишки
    def per(a,u): return 1+.035*math.sin(u*34-t*3.2)
    set_mesh(duo,[a+(v-a)*per(a,u) for v,a,u in zip(duo_v,duo_ax,duo_u)])
    set_mesh(inner,[a+(v-a)*per(a,u) for v,a,u in zip(in_v,in_ax,in_u)])
    # сфинктер Одди открывается
    op=smooth((t-CUT_B-.9)/.9)
    oddi.scale=(.55+.75*op,)*3
    # пища: жировые капли движутся по просвету
    pc_=along(duo_path,PAP_U)
    for o,(ph,dx,dy,s) in zip(fats,fat_seed):
        u=(ph+t*.11)%1
        z=.35-1.55*u
        base=min(duo_path,key=lambda p:abs(p.z-z)+ (0 if p.x<-.5 else 9))
        o.location=base+V(dx+.02*math.sin(t*3+ph*9),dy,0); o.scale=(s*(1 if t<CUT_B else .8),)*3
    # ХЦК: из слизистой в венулу и дальше с кровью
    for i,(o,(ph,a,b,cz)) in enumerate(zip(cck,cck_seed)):
        born=.9+i*.075
        life=(t-born)/1.9
        if life<0 or t>=CUT_B: o.location=(0,-60,0); continue
        life%=1
        u0=.1+.55*ph
        entry=along(ven_path,u0)
        start=V(entry.x-.22-.12*abs(a),.20,entry.z+.14*b)
        if life<.45:
            k=smooth(life/.45); o.location=start.lerp(entry,k)+V(0,-.09*math.sin(math.pi*k),.02*math.sin(t*9+ph*7))
        else:
            o.location=along(ven_path,u0+(1-u0)*(life-.45)/.55)+V(a*.014,b*.014-.015,cz*.014)
    for o,(ph,a_,b_,sc) in zip(cck2,art_seed):
        trav=(t-CUT_B+.1)*.6-ph*.9
        if not(t>=CUT_B and t<CUT_C) or trav<0: o.location=(0,-60,0); continue
        o.location=along(art_path,trav%1)+V(a_*.035,-.04+b_*.03,a_*b_*.035); o.scale=(sc*.85,)*3
    # поток желчи: пузырь -> пузырный проток -> общий желчный проток -> сосочек -> просвет
    flow=smooth((t-CUT_B-.5)/.5)
    split=.78
    for o,(ph,a,b,cz,s) in zip(bile,bile_seed):
        if flow<=0 or t>=CUT_C: o.location=(0,-60,0); continue
        trav=(t-CUT_B-.5)*.42-ph
        if trav<0: o.location=(0,-60,0); continue
        u=trav%1
        if u<split:
            o.location=along(BILE_PATH,u/split)+V(a,b,cz)*.038
        else:
            k=(u-split)/(1-split)
            o.location=V(*P)+inward*(.08+.17*math.sin(min(1,k*1.4)*math.pi/2))+V(a*.19*k,b*.12*k,-.62*k*k+cz*.13*k)
        o.scale=(s,s,s*1.15)
    # микросцена: крупная капля -> мелкие капли, покрытые желчными солями
    d=D-CUT_C
    br=smooth((t-CUT_C-.55)/(d*.55))
    out=[]
    for v in big_v:
        pinch=noise.noise(v*2.4+V(0,0,t*.35))
        out.append(v*(1+(.03+.30*smooth((t-CUT_C)/1.3))*pinch))
    set_mesh(big,out)
    bs=max(.001,1-smooth((br)/.45))
    big.scale=(bs,)*3
    centers=[]
    for i,(o,(p,r)) in enumerate(zip(drops,pos)):
        k=smooth((br-(i%6)*.04)/.7)
        c_=C0+p*(.25+.75*k)+V(.04*math.sin(t*1.7+i),0,.05*math.cos(t*1.3+i*2))
        rr=r*smooth(br/.35)
        o.location=c_ if rr>.005 else (0,-60,0); o.scale=(max(rr,.001),)*3; centers.append((c_,rr))
    for i,(o,(k,dr,ph,far)) in enumerate(zip(salts,salt_seed)):
        arrive=smooth((t-CUT_C-.1-ph*.5)/.8)
        home=C0+dr*1.06 if br<.02 else centers[k][0]+dr*(centers[k][1]+.022)
        if br>=.02: home=(C0+dr*1.06).lerp(home,smooth(br/.35))
        start=C0+far*3.2
        o.location=start.lerp(home,arrive)
        o.rotation_euler=dr.to_track_quat('Z','Y').to_euler()
        o.scale=(.022 if br<.3 else .017,)*3
    for o,l,ph in dust:
        o.location=l+V(.08*math.sin(t*.6+ph),0,.10*math.cos(t*.5+ph))

# ---------- рендер ----------
r=scene.render; r.engine='CYCLES'
r.resolution_x=A.width; r.resolution_y=A.width*16//9; r.fps=FPS
r.use_persistent_data=True
cy=scene.cycles; cy.device='CPU'; cy.samples=A.samples; cy.use_adaptive_sampling=True; cy.adaptive_threshold=.03
cy.use_denoising=True; cy.max_bounces=5; cy.diffuse_bounces=2; cy.glossy_bounces=2; cy.transmission_bounces=2; cy.transparent_max_bounces=10
cy.seed=1
scene.view_settings.view_transform='AgX'
try: scene.view_settings.look='AgX - Medium High Contrast'
except Exception: pass
r.image_settings.file_format='PNG'

total=round(D*FPS)
if A.list: fr=[int(x) for x in A.list.split(',')]
elif A.frames: a,b=A.frames.split(':'); fr=range(int(a),min(int(b),total))
else: fr=range(total)
os.makedirs(A.out,exist_ok=True)
for f in fr:
    path=os.path.abspath(f'{A.out}/{f:05d}.png')
    if os.path.exists(path): continue
    t0=time.time(); update(f/FPS)
    r.filepath=path+'.tmp.png'; bpy.ops.render.render(write_still=True); os.replace(path+'.tmp.png',path)
    print(f'FRAME {f} {time.time()-t0:.1f}s',flush=True)
