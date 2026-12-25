import sys, math, os
sys.path.insert(0,'/tmp/opencode')
from parse_vc import read_clump, read_txd, decode_texture, mat_from_frame, mat_mul, mat_id, xform
from PIL import Image

base='/var/home/boris/Projects/vine/vine-city/references/gtavc/extracted/'
cl=read_clump(base+'infernus.dff')
txd=read_txd(base+'infernus.txd')
textures={}
for name,t in txd['textures'].items():
    rgba=decode_texture(t)
    img=Image.frombytes('RGBA',(t['width'],t['height']),rgba)
    img.save(f'/tmp/opencode/tex_{name}.png')
    textures[name]=(t['width'],t['height'],rgba)
print('textures decoded', list(textures))

def frame_world(i):
    chain=[]; j=i
    while j>=0:
        chain.append(j); j=cl['frames'][j].parent
    m=mat_id()
    for j in reversed(chain):
        m=mat_mul(m,mat_from_frame(cl['frames'][j]))
    return m

# collect triangles with world verts/uv/color/tex/alpha
tris=[]
for a in cl['atomics']:
    g=cl['geometries'][a['geo']]
    m=frame_world(a['frame'])
    verts=g['morphs'][0]['vertices']; uvs=g['uvs'][0] if g['uvs'] else [(0,0)]*g['numVerts']
    for (v0,v1,v2,matid) in g['tris']:
        mat=g['materials'][matid] if matid < len(g['materials']) else {'color':(255,255,255,255),'texture':None}
        p=[xform(m,verts[i]) for i in (v0,v1,v2)]
        uv=[uvs[i] for i in (v0,v1,v2)]
        tris.append((p,uv,mat['color'],mat['texture']))
print('tris',len(tris))

W,H=480,360

def look_at(eye,target,up):
    def sub(a,b): return [a[i]-b[i] for i in range(3)]
    def cross(a,b): return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    def norm(a):
        l=math.sqrt(sum(x*x for x in a)); return [x/l for x in a]
    def dot(a,b): return sum(a[i]*b[i] for i in range(3))
    f=norm(sub(target,eye)); s=norm(cross(f,up)); u=cross(s,f)
    return [[s[0],s[1],s[2],-dot(s,eye)],
            [u[0],u[1],u[2],-dot(u,eye)],
            [-f[0],-f[1],-f[2],dot(f,eye)],
            [0,0,0,1]]

def persp(fovy,aspect,near,far):
    f=1/math.tan(math.radians(fovy)/2)
    return [[f/aspect,0,0,0],[0,f,0,0],[0,0,(far+near)/(near-far),2*far*near/(near-far)],[0,0,-1,0]]

def mm(a,b): return [[sum(a[i][k]*b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
def mv(m,v):
    x,y,z=v; return [m[0][0]*x+m[0][1]*y+m[0][2]*z+m[0][3],
                     m[1][0]*x+m[1][1]*y+m[1][2]*z+m[1][3],
                     m[2][0]*x+m[2][1]*y+m[2][2]*z+m[2][3],
                     m[3][0]*x+m[3][1]*y+m[3][2]*z+m[3][3]]

def render(eye,target,up,W,H,out):
    view=look_at(eye,target,up); proj=persp(45,W/H,0.05,100); vp=mm(proj,view)
    color=[[(24,26,36) for _ in range(W)] for _ in range(H)]
    depth=[[1.0 for _ in range(W)] for _ in range(H)]
    # preproject tris; separate opaque/alpha
    draws=[]
    for p,uv,col,texname in tris:
        pts=[]; ok=True
        for v in p:
            c=mv(vp,v)
            if c[3] <= 1e-4: ok=False; break
            ndc=[c[0]/c[3],c[1]/c[3],c[2]/c[3]]
            sx=(ndc[0]*0.5+0.5)*W; sy=(0.5-ndc[1]*0.5)*H; sz=ndc[2]*0.5+0.5
            pts.append((sx,sy,sz,c[3]))
        if not ok: continue
        alpha = 1.0
        if texname and texname in textures:
            tw,th,trgba=textures[texname]
            hasalpha = any(trgba[i*4+3] < 250 for i in range(0,tw*th, max(1,tw*th//500)))
            alpha = 1.0 if not hasalpha else 0.999
            # material alpha also
            alpha = min(alpha, col[3]/255.0) if hasalpha else col[3]/255.0
        else:
            alpha = col[3]/255.0
        draws.append((pts,uv,col,texname,alpha, sum(v[2] for v in p)/3.0))
    # opaque first, then transparent far->near
    draws.sort(key=lambda d: (d[4] < 0.999, d[5] if d[4] < 0.999 else 0))
    for pts,uv,col,texname,alpha,avgz in draws:
        if alpha < 0.01: continue
        (x0,y0,z0,w0),(x1,y1,z1,w1),(x2,y2,z2,w2)=pts
        area=(x1-x0)*(y2-y0)-(y1-y0)*(x2-x0)
        if abs(area)<1e-9: continue
        minx=max(0,int(math.floor(min(x0,x1,x2)))); maxx=min(W-1,int(math.ceil(max(x0,x1,x2))))
        miny=max(0,int(math.floor(min(y0,y1,y2)))); maxy=min(H-1,int(math.ceil(max(y0,y1,y2))))
        if minx>maxx or miny>maxy: continue
        # ensure area positive for barycentric
        if area<0:
            (x0,y0,z0,w0),(x2,y2,z2,w2)=(x2,y2,z2,w2),(x0,y0,z0,w0); uv=(uv[2],uv[1],uv[0]); area=-area
        # perspective-correct: interpolate attr/w and 1/w
        invw=[1/w0,1/w1,1/w2]
        tex=textures.get(texname) if texname else None
        for py in range(miny,maxy+1):
            fy=py+0.5
            for px in range(minx,maxx+1):
                fx=px+0.5
                e0=(x2-x1)*(fy-y1)-(y2-y1)*(fx-x1)
                e1=(x0-x2)*(fy-y2)-(y0-y2)*(fx-x2)
                e2=(x1-x0)*(fy-y0)-(y1-y0)*(fx-x0)
                if e0<0 or e1<0 or e2<0: continue
                b0=e0/area; b1=e1/area; b2=e2/area
                z=b0*z0+b1*z1+b2*z2
                if z >= depth[py][px]: continue
                # depth write only for opaque or small alpha? use write for all to simplify, but translucent should maybe not write; do write for opaque, blend for trans
                if alpha >= 0.999:
                    depth[py][px]=z
                # perspective-correct uv
                pw=b0*invw[0]+b1*invw[1]+b2*invw[2]
                u=(b0*uv[0][0]*invw[0]+b1*uv[1][0]*invw[1]+b2*uv[2][0]*invw[2])/pw
                v=(b0*uv[0][1]*invw[0]+b1*uv[1][1]*invw[1]+b2*uv[2][1]*invw[2])/pw
                if tex:
                    tw,th,rd=tex
                    uu=u%1.0; vv=v%1.0
                    tx=min(tw-1,max(0,int(uu*tw))); ty=min(th-1,max(0,int(vv*th)))
                    o=(ty*tw+tx)*4; tr,tg,tb,ta=rd[o],rd[o+1],rd[o+2],rd[o+3]
                    sa=ta/255.0
                    # modulate by material color; color alpha also
                    r=tr*col[0]//255; g=tg*col[1]//255; b=tb*col[2]//255
                    a=sa*(col[3]/255.0)
                else:
                    r,g,b=col[0],col[1],col[2]; a=col[3]/255.0
                if a < 0.01: continue
                if alpha>=0.999 and (tex is None or a>=0.999):
                    color[py][px]=(r,g,b); depth[py][px]=z
                else:
                    # blend
                    cr,cg,cb=color[py][px]
                    color[py][px]=(int(r*a+cr*(1-a)), int(g*a+cg*(1-a)), int(b*a+cb*(1-a)))
                    if a>0.9: depth[py][px]=z
    ppm=bytearray()
    for row in color:
        for r,g,b in row: ppm += bytes((r,g,b))
    Image.frombytes('RGB',(W,H),bytes(ppm)).save(out)
    print('wrote',out)

render([4.8,-5.2,2.6],[0,0,0],[0,0,1],W,H,'/tmp/opencode/infernus_ref.png')
render([0,-6.5,1.0],[0,0,0],[0,0,1],W,H,'/tmp/opencode/infernus_ref_side.png')
render([5.5,0.5,2.2],[0,0,0],[0,0,1],W,H,'/tmp/opencode/infernus_ref_rear.png')
