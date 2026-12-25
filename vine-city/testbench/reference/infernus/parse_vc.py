import struct, math, os, sys
from PIL import Image

class Stream:
    def __init__(self, data, pos=0, end=None):
        self.d=data; self.pos=pos; self.end=len(data) if end is None else end
    def eof(self): return self.pos>=self.end
    def read(self,n):
        if self.pos+n>self.end: raise EOFError(f'read {n} at {self.pos} end {self.end}')
        b=self.d[self.pos:self.pos+n]; self.pos+=n; return b
    def u8(self): return self.read(1)[0]
    def u16(self): return struct.unpack('<H',self.read(2))[0]
    def i16(self): return struct.unpack('<h',self.read(2))[0]
    def u32(self): return struct.unpack('<I',self.read(4))[0]
    def i32(self): return struct.unpack('<i',self.read(4))[0]
    def f32(self): return struct.unpack('<f',self.read(4))[0]
    def seek(self,n): self.pos+=n
    def sub(self,n): s=Stream(self.d,self.pos,self.pos+n); self.pos+=n; return s

def libver(libid):
    if libid & 0xFFFF0000:
        return (((libid>>14)&0x3FF00)+0x30000) | ((libid>>16)&0x3F)
    return libid<<8

def read_chunk_header_stream(s):
    if s.end-s.pos<12: return None
    typ=s.u32(); ln=s.u32(); lib=s.u32()
    return typ,ln,lib,libver(lib)

def find_chunk(s, typ):
    while s.end-s.pos>=12:
        h=read_chunk_header_stream(s)
        if h is None: return None
        t,ln,lib,ver=h
        if t==0: return None
        sub=s.sub(ln)
        if t==typ: return sub,ln,ver
    return None

class Frame:
    def __init__(self):
        self.right=[1,0,0]; self.up=[0,1,0]; self.at=[0,0,1]; self.pos=[0,0,0]; self.parent=-1; self.children=[]

def mat_from_frame(f):
    # columns? RW matrix rows right/up/at/pos; represent 4x4 row-major
    r,u,a,p=f.right,f.up,f.at,f.pos
    return [[r[0],u[0],a[0],p[0]],
            [r[1],u[1],a[1],p[1]],
            [r[2],u[2],a[2],p[2]],
            [0,0,0,1]]

def mat_mul(a,b):
    return [[sum(a[i][k]*b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
def mat_id(): return [[1 if i==j else 0 for j in range(4)] for i in range(4)]
def xform(m,p):
    x,y,z=p
    return [m[0][0]*x+m[0][1]*y+m[0][2]*z+m[0][3],
            m[1][0]*x+m[1][1]*y+m[1][2]*z+m[1][3],
            m[2][0]*x+m[2][1]*y+m[2][2]*z+m[2][3]]

def read_geometry(s, version_outer=None):
    h=find_chunk(s,0x01)  # struct
    if not h: raise Exception('geom struct missing')
    ss,ln,ver=h
    flags=ss.u32(); numTri=ss.i32(); numVert=ss.i32(); numMorph=ss.i32()
    numTexSets=(flags>>16)&0xFF
    if numTexSets==0:
        numTexSets=1 if flags&4 else (2 if flags&0x80 else 0)
    # version from ACTUAL version of geometry struct header
    geo_ver=ver
    if geo_ver < 0x34000:
        ss.read(12) # surfaceProps
    prelit=bool(flags&8)
    colors=[]
    if not (flags & 0x01000000):
        if prelit:
            for i in range(numVert):
                r,g,b,a=struct.unpack('<BBBB',ss.read(4)); colors.append((r,g,b,a))
        uvs=[]
        for k in range(numTexSets):
            arr=[]
            for i in range(numVert):
                arr.append((ss.f32(),ss.f32()))
            uvs.append(arr)
        tris=[]
        for i in range(numTri):
            w0=ss.u32(); w1=ss.u32()
            v0=(w0>>16)&0xFFFF; v1=w0&0xFFFF; v2=(w1>>16)&0xFFFF; matid=w1&0xFFFF
            tris.append((v0,v1,v2,matid))
    else:
        uvs=[]; tris=[]; raise Exception('native geom not supported')
    morphs=[]
    for mi in range(numMorph):
        center=[ss.f32() for _ in range(3)]; radius=ss.f32()
        hv=ss.i32(); hn=ss.i32()
        verts=None; norms=None
        if hv:
            verts=[]
            for i in range(numVert): verts.append((ss.f32(),ss.f32(),ss.f32()))
        if hn:
            norms=[]
            for i in range(numVert): norms.append((ss.f32(),ss.f32(),ss.f32()))
        morphs.append({'center':center,'radius':radius,'vertices':verts,'normals':norms})
    # matlist
    mh=find_chunk(s,0x08)
    if not mh: raise Exception('matlist missing')
    ms,ml,mlver=mh
    mstruct=find_chunk(ms,0x01)
    if not mstruct: raise Exception('matlist struct missing')
    mss,_,_=mstruct
    numMat=mss.i32()
    indices=[mss.i32() for _ in range(numMat)]
    mats=[]
    for i,idx in enumerate(indices):
        if idx>=0:
            mats.append(mats[idx])
        else:
            ma=find_chunk(ms,0x07)
            if not ma: raise Exception('material chunk missing')
            mas,_,maver=ma
            mst=find_chunk(mas,0x01)
            if not mst: raise Exception('mat struct missing')
            mat_s,_,mat_ver=mst
            buf=mat_s.read(16)
            mflags,=struct.unpack_from('<i',buf,0)
            r,g,b,a=buf[4:8]
            unused,textured=struct.unpack_from('<ii',buf,8)
            if mat_ver>=0x30400:
                mat_s.f32(); mat_s.f32(); mat_s.f32()
            texname=None; texfilter=None
            if textured:
                texc=find_chunk(mas,0x06)
                if not texc: raise Exception('texture chunk missing')
                ts,_,_=texc
                tst=find_chunk(ts,0x01)
                if not tst: raise Exception('texture struct missing')
                tss,_,_=tst
                filt=tss.u32()
                ns=find_chunk(ts,0x02); name=ns[0].read(ns[1]).split(b'\0')[0].decode('latin1') if ns else ''
                # mask string
                ms2=find_chunk(ts,0x02); mask=ms2[0].read(ms2[1]).split(b'\0')[0].decode('latin1') if ms2 else ''
                texname=name; texfilter=(filt,mask)
            mats.append({'color':(r,g,b,a),'texture':texname,'filter':texfilter,'flags':mflags})
    return {'flags':flags,'numTexSets':numTexSets,'numVerts':numVert,'numTris':numTri,'numMorph':numMorph,'uvs':uvs,'colors':colors,'tris':tris,'morphs':morphs,'materials':mats,'version':geo_ver}

def read_clump(path):
    data=open(path,'rb').read(); st=Stream(data)
    top=st.u32(); ln=st.u32(); lib=st.u32(); ver=libver(lib)
    clump=Stream(data,12,12+ln)
    cstruct=find_chunk(clump,0x01); veri=cstruct[2]
    cs,cl,ver=cstruct
    numAtomics=cs.i32(); numLights=cs.i32() if ver>0x33000 else 0; numCameras=cs.i32() if ver>0x33000 else 0
    # frame list
    fl=find_chunk(clump,0x0e)
    if not fl: raise Exception('no framelist')
    fs,_,_=fl
    fst=find_chunk(fs,0x01)
    fss,_,_=fst
    nf=fss.i32()
    frames=[]
    for i in range(nf):
        vals=[fss.f32() for _ in range(12)]
        parent=fss.i32(); matflag=fss.i32()
        f=Frame(); f.right=vals[0:3]; f.up=vals[3:6]; f.at=vals[6:9]; f.pos=vals[9:12]; f.parent=parent
        frames.append(f)
    for i,f in enumerate(frames):
        if f.parent>=0: frames[f.parent].children.append(i)
    # geometry list
    gl=find_chunk(clump,0x1a)
    geos=[]
    if gl:
        gs,_,_=gl
        gst=find_chunk(gs,0x01); gss,_,_=gst
        ng=gss.i32()
        for i in range(ng):
            ge=find_chunk(gs,0x0f)
            geos.append(read_geometry(ge[0], ge[2]))
    else:
        # old clump: geoms inline in atomics?
        pass
    # atomics
    atomics=[]
    for i in range(numAtomics):
        ac=find_chunk(clump,0x14)
        if not ac: break
        a_s,a_l,a_ver=ac
        ast=find_chunk(a_s,0x01)
        if not ast: raise Exception('atomic struct missing')
        ass,_,a_ver2=ast
        if a_ver2<0x30400:
            buf=[ass.i32() for _ in range(3)]
            # old geometry inline; skip
            frame_idx,flags=buf[0],buf[2]; geo_idx=0
            raise Exception('old atomic version')
        else:
            buf=[ass.i32() for _ in range(4)]
            frame_idx,geo_idx,flags=buf[0],buf[1],buf[2]
        atomics.append({'frame':frame_idx,'geo':geo_idx,'flags':flags})
    return {'version':ver,'frames':frames,'geometries':geos,'atomics':atomics,'numLights':numLights,'numCameras':numCameras}

def read_txd(path):
    data=open(path,'rb').read(); st=Stream(data)
    top=st.u32(); ln=st.u32(); lib=st.u32(); ver=libver(lib)
    txd=Stream(data,12,12+ln)
    stc=find_chunk(txd,0x01); ss,_,_=stc
    ntex=ss.i16(); dev=ss.i16()
    texs={}
    for i in range(ntex):
        tc=find_chunk(txd,0x15)
        if not tc: break
        tcs,tcl,tcver=tc
        inner=find_chunk(tcs,0x01)
        if not inner: raise Exception('no native struct')
        s,_,_=inner
        platform=s.u32()
        filt=s.u32()
        name=s.read(32).split(b'\0')[0].decode('latin1')
        mask=s.read(32).split(b'\0')[0].decode('latin1')
        fmt=s.u32(); hasalpha=s.i32(); width=s.u16(); height=s.u16(); depth=s.u8(); nlevels=s.u8(); typ=s.u8(); comp=s.u8()
        pal=0
        if fmt & 0x4000: pal=4*32
        elif fmt & 0x2000: pal=4*256
        paldata=s.read(pal) if pal else b''
        levels=[]
        for li in range(nlevels):
            sz=s.u32(); levels.append(s.read(sz))
        texs[name]={'name':name,'mask':mask,'fmt':fmt,'hasAlpha':hasalpha,'width':width,'height':height,'depth':depth,'levels':nlevels,'type':typ,'comp':comp,'platform':platform,'filter':filt,'data':levels[0] if levels else b'','levels_data':levels}
    return {'version':ver,'device':dev,'textures':texs}

def rgb565(c):
    r=((c>>11)&31)*255//31; g=((c>>5)&63)*255//63; b=(c&31)*255//31
    return r,g,b

def decode_dxt1_block(b, allow_alpha=True):
    c0,c1=struct.unpack_from('<HH',b,0)
    r0,g0,b0=rgb565(c0); r1,g1,b1=rgb565(c1)
    cols=[(r0,g0,b0,255),(r1,g1,b1,255)]
    if c0>c1 or not allow_alpha:
        cols.append(((2*r0+r1)//3,(2*g0+g1)//3,(2*b0+b1)//3,255))
        cols.append(((r0+2*r1)//3,(g0+2*g1)//3,(b0+2*b1)//3,255))
    else:
        cols.append(((r0+r1)//2,(g0+g1)//2,(b0+b1)//2,255))
        cols.append((0,0,0,0))
    bits=struct.unpack_from('<I',b,4)[0]
    out=[]
    for i in range(16):
        code=(bits>>(2*i))&3
        out.append(cols[code])
    return out

def decode_dxt3_block(b):
    alpha=struct.unpack_from('<Q',b,0)[0]
    cols=decode_dxt1_block(b[8:16], allow_alpha=False)
    out=[]
    for i in range(16):
        a=((alpha>>(4*i))&15)*17
        r,g,bb,_=cols[i]
        out.append((r,g,bb,a))
    return out

def decode_texture(t):
    comp=t['comp']; w=t['width']; h=t['height']; data=t['data']
    out=bytearray(w*h*4)
    bs=8 if comp==1 else 16
    idx=0; y=0
    bx=0; by=0
    bw=(w+3)//4; bh=(h+3)//4
    for by in range(bh):
        for bx in range(bw):
            block=data[idx:idx+bs]; idx+=bs
            if len(block)<bs: block=block+b'\0'*(bs-len(block))
            if comp==1: px=decode_dxt1_block(block)
            elif comp==3: px=decode_dxt3_block(block)
            else: raise Exception(f'unsupported comp {comp}')
            for py in range(4):
                for pxx in range(4):
                    x=bx*4+pxx; y=by*4+py
                    if x<w and y<h:
                        o=(y*w+x)*4; r,g,b,a=px[py*4+pxx]
                        out[o:o+4]=bytes((r,g,b,a))
    return bytes(out)

if __name__=='__main__':
    base='/var/home/boris/Projects/vine/vine-city/references/gtavc/extracted/'
    cl=read_clump(base+'infernus.dff')
    print('version',hex(cl['version']), 'frames',len(cl['frames']),'geos',len(cl['geometries']),'atomics',len(cl['atomics']),'lights',cl['numLights'],'cameras',cl['numCameras'])
    for i,g in enumerate(cl['geometries']):
        print('geo',i,'verts',g['numVerts'],'tris',g['numTris'],'morphs',g['numMorph'],'texsets',g['numTexSets'],'flags',hex(g['flags']),'mats',[(m['color'],m['texture']) for m in g['materials']])
    print('atomics',cl['atomics'])
    print('frames first',[(i,f.pos,f.parent) for i,f in enumerate(cl['frames'])][:10])
    # bounds
    # compute world positions
    def frame_world(i):
        chain=[]; j=i
        while j>=0:
            chain.append(j); j=cl['frames'][j].parent
        m=mat_id()
        for j in reversed(chain):
            m=mat_mul(m,mat_from_frame(cl['frames'][j]))
        return m
    mn=[1e9]*3; mx=[-1e9]*3
    for a in cl['atomics']:
        m=frame_world(a['frame']); g=cl['geometries'][a['geo']]
        vs=g['morphs'][0]['vertices']
        if vs:
            for v in vs:
                p=xform(m,v)
                for k in range(3): mn[k]=min(mn[k],p[k]); mx[k]=max(mx[k],p[k])
    print('bounds',mn,mx)
    tx=read_txd(base+'infernus.txd')
    print('txd version',hex(tx['version']),'device',tx['device'],'textures',list(tx['textures']))
    for name,t in tx['textures'].items():
        print(name,t['width'],t['height'],'comp',t['comp'],'fmt',hex(t['fmt']),'levels',t['levels'],'alpha',t['hasAlpha'])
