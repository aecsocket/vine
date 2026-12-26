// librw C++ oracle for core3 format/native tests (RW_NULL build).
#include <rw.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
using namespace rw;

static uint32_t
fnv_u32_stream(const std::vector<uint32_t> &words)
{
    uint32_t h = 0x811C9DC5u;
    for(uint32_t w : words){
        for(int k = 0; k < 4; k++){
            h ^= (w >> (k*8)) & 0xFF;
            h *= 0x01000193u;
        }
    }
    return h;
}

static uint32_t
hash_rgba(uint8_t r, uint8_t g, uint8_t b, uint8_t a)
{
    uint32_t w = ((uint32_t)a << 24) | ((uint32_t)r << 16) | ((uint32_t)g << 8) | b;
    return w;
}

enum ImgKind { K_RGBA, K_RGB24, K_ARGB1555, K_RGB555, K_PAL };

static bool
hash_image(Image *img, ImgKind kind, int pal_count, uint32_t &pxhash, uint32_t &palhash)
{
    if(!img) return false;
    std::vector<uint32_t> px;
    px.reserve(img->width * img->height);
    palhash = 0;
    if(kind == K_PAL){
        std::vector<uint32_t> pal;
        if(img->palette){
            for(int i = 0; i < pal_count; i++){
                uint8_t *p = img->palette + i*4;
                pal.push_back(hash_rgba(p[0], p[1], p[2], p[3]));
            }
        }
        palhash = fnv_u32_stream(pal);
        for(int y = 0; y < img->height; y++){
            for(int x = 0; x < img->width; x++){
                // Reference palette Image stores one byte per pixel (bpp=1);
                // depth may be compressed to 4 but bpp/stride stay byte-based.
                int bpp = img->bpp < 1 ? 1 : img->bpp;
                uint8_t idx = img->pixels[y*img->stride + x*bpp];
                if(img->palette && idx < pal_count){
                    uint8_t *p = img->palette + idx*4;
                    px.push_back(hash_rgba(p[0], p[1], p[2], p[3]));
                }else
                    px.push_back(0xFF000000u);
            }
        }
    }else if(kind == K_RGBA){
        for(int y = 0; y < img->height; y++){
            uint8_t *row = img->pixels + y*img->stride;
            for(int x = 0; x < img->width; x++){
                uint8_t *p = row + x*img->bpp;
                uint8_t r = p[0], g = p[1], b = p[2], a = img->bpp > 3 ? p[3] : 0xFF;
                // PS2 C8888 stores RGB in 4-byte slots; reference yields
                // depth24 image for C888 (handled by K_RGB24).
                px.push_back(hash_rgba(r, g, b, a));
            }
        }
    }else if(kind == K_RGB24){
        for(int y = 0; y < img->height; y++){
            uint8_t *row = img->pixels + y*img->stride;
            for(int x = 0; x < img->width; x++){
                uint8_t *p = row + x*img->bpp;
                px.push_back(hash_rgba(p[0], p[1], p[2], 0xFF));
            }
        }
    }else if(kind == K_ARGB1555 || kind == K_RGB555){
        for(int y = 0; y < img->height; y++){
            uint8_t *row = img->pixels + y*img->stride;
            for(int x = 0; x < img->width; x++){
                uint8_t *p = row + x*img->bpp;
                uint32_t c = p[0] | ((uint32_t)p[1] << 8);
                uint32_t r = (c >> 10) & 31, g = (c >> 5) & 31, b = c & 31;
                uint32_t a = kind == K_ARGB1555 ? ((c & 0x8000) ? 255 : 0) : 255;
                px.push_back(hash_rgba((r*255/31)&255, (g*255/31)&255, (b*255/31)&255, a));
            }
        }
    }
    pxhash = fnv_u32_stream(px);
    return true;
}

struct RawRoot { uint32_t version = 0x34003, build = 0xFFFF; };

static bool
read_file(const char *path, std::vector<uint8_t> &out)
{
    std::ifstream f(path, std::ios::binary);
    if(!f) return false;
    out.assign((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    return true;
}

static uint32_t rd32(const std::vector<uint8_t> &b, size_t o)
{
    return (uint32_t)b[o] | ((uint32_t)b[o+1]<<8) | ((uint32_t)b[o+2]<<16) | ((uint32_t)b[o+3]<<24);
}

static int
run_txd(const char *path, const char *write_path)
{
    std::vector<uint8_t> raw;
    if(!read_file(path, raw)){ fprintf(stderr, "oracle: cannot read %s\n", path); return 2; }
    if(raw.size() < 12) return 2;
    uint32_t libid = rd32(raw, 8);
    rw::version = libraryIDUnpackVersion(libid);
    rw::build = libraryIDUnpackBuild(libid);
    StreamMemory in;
    in.open(raw.data(), (uint32_t)raw.size());
    TexDictionary *txd = nil;
    if(findChunk(&in, ID_TEXDICTIONARY, nil, nil))
        txd = TexDictionary::streamRead(&in);
    in.close();
    if(!txd){ printf("OPARSE_FAIL\n"); return 0; }
    if(write_path){
        StreamFile out;
        if(!out.open(write_path, "wb")){ fprintf(stderr, "oracle: cannot write %s\n", write_path); return 2; }
        txd->streamWrite(&out);
        out.close();
        printf("OWROTE %s\n", write_path);
    }
    int idx = 0;
    FORLIST(lnk, txd->textures){
        Texture *tex = Texture::fromDict(lnk);
        Raster *r = tex->raster;
        int levels = r ? r->getNumLevels() : 0;
        printf("OTEX %s platform=%d filter=%x fmt=%x type=%d w=%d h=%d depth=%d levels=%d ntex=%d\n",
            tex->name, r ? r->platform : -1, tex->filterAddressing,
            r ? r->format : 0, r ? r->type : 0,
            r ? r->width : 0, r ? r->height : 0, r ? r->depth : 0,
            levels, idx);
        if(r && r->platform == PLATFORM_PS2){
            ps2::Ps2Raster *e = GETPS2RASTEREXT(r);
            printf(" OPS2 tex0=%016llx palbase=%x tex1low=%x miptbp1=%016llx miptbp2=%016llx pxsz=%u palsz=%u totsz=%u flags=%d kl=%x\n",
                (unsigned long long)e->tex0, e->paletteBase, e->tex1low,
                (unsigned long long)e->miptbp1, (unsigned long long)e->miptbp2,
                e->pixelSize, e->paletteSize, e->totalSize, e->flags, e->kl);
        }
        if(r && r->platform == PLATFORM_XBOX){
            xbox::XboxRaster *e = GETXBOXRASTEREXT(r);
            printf(" OXBOX format=%u hasAlpha=%d custom=%d\n", e->format, e->hasAlpha, e->customFormat);
        }
        // Determine canonical hash kind and reference palette entry count.
        ImgKind kind = K_RGBA;
        int pal_count = 0;
        bool skip = false;
        int pf = r ? (r->format & 0xF00) : 0;
        if(r && r->platform == PLATFORM_PS2){
            bool pal = (r->format & (Raster::PAL4 | Raster::PAL8)) != 0;
            if(pal){
                pal_count = (r->format & Raster::PAL4) ? 16 : 256;
                kind = K_PAL;
            }else if(pf == Raster::C8888){ kind = K_RGBA; }
            else if(pf == Raster::C888){ kind = K_RGB24; }
            else if(pf == Raster::C1555){ kind = K_ARGB1555; }
            else if(pf == Raster::C555){ kind = K_RGB555; }
            else skip = true;
        }else if(r && r->platform == PLATFORM_XBOX){
            xbox::XboxRaster *e = GETXBOXRASTEREXT(r);
            if(e->customFormat){
                if(e->format == xbox::D3DFMT_DXT1 || e->format == xbox::D3DFMT_DXT3 ||
                   e->format == xbox::D3DFMT_DXT5)
                    kind = K_RGBA;
                else
                    skip = true; // toImage returns nil
            }else if(r->format & (Raster::PAL4 | Raster::PAL8)){
                pal_count = (r->format & Raster::PAL4) ? 16 : 256;
                kind = K_PAL;
            }else if(pf == Raster::C8888){ kind = K_RGBA; }
            else if(pf == Raster::C888){ kind = K_RGBA; skip = true; /* bpp mismatch corrupt */ }
            else if(pf == Raster::C1555){ kind = K_ARGB1555; }
            else if(pf == Raster::C555){ kind = K_RGB555; }
            else skip = true;
        }else if(r && (r->platform == PLATFORM_D3D8 || r->platform == PLATFORM_D3D9)){
            d3d::D3dRaster *e = GETD3DRASTEREXT(r);
            if(e && e->customFormat){
                if(e->format == d3d::D3DFMT_DXT1 || e->format == d3d::D3DFMT_DXT3 ||
                   e->format == d3d::D3DFMT_DXT5)
                    kind = K_RGBA;
                else
                    skip = true;
            }else if(r->format & (Raster::PAL4 | Raster::PAL8)){
                pal_count = (r->format & Raster::PAL4) ? 16 : 256;
                kind = K_PAL;
            }else if(pf == Raster::C8888){ kind = K_RGBA; }
            else if(pf == Raster::C888){ kind = K_RGB24; }
            else if(pf == Raster::C1555){ kind = K_ARGB1555; }
            else if(pf == Raster::C555){ kind = K_RGB555; }
            else skip = true;
        }else if(r && r->platform == PLATFORM_GL3){
            skip = true;
        }
        for(int lv = 0; lv < levels; lv++){
            printf("OLV %s %d ", tex->name, lv);
            if(skip){
                printf("ok=0\n");
                continue;
            }
            if(r->platform == PLATFORM_PS2){
                ps2::Ps2Raster *e = GETPS2RASTEREXT(r);
                if(lv > 0 && !(e->flags & ps2::Ps2Raster::NEWSTYLE)){
                    printf("ok=2\n"); // oldstyle multi-level reference rasterLock bug
                    continue;
                }
            }
            Image *img = nil;
            if(r->platform == PLATFORM_PS2){
                uint8_t *p = r->lock(lv, Raster::LOCKREAD | Raster::LOCKNOFETCH);
                if(!p){ printf("ok=0\n"); continue; }
                img = r->toImage(); // PS2 toImage locks/unlocks internally
            }else{
                uint8_t *p = r->lock(lv, Raster::LOCKREAD);
                if(!p){ printf("ok=0\n"); continue; }
                img = r->toImage();
                r->unlock(lv);
            }
            if(!img){ printf("ok=0\n"); continue; }
            uint32_t pxh = 0, palh = 0;
            bool ok = hash_image(img, kind, pal_count, pxh, palh);
            printf("ok=%d w=%d h=%d depth=%d pxhash=%u palhash=%u\n",
                ok ? 1 : 0, img->width, img->height, img->depth, pxh, palh);
            img->destroy();
        }
        idx++;
    }
    txd->destroy();
    return 0;
}

static int
run_png(const char *path)
{
    Image *img = readPNG(path);
    const char *base = strrchr(path, '/');
    base = base ? base + 1 : path;
    if(!img){
        printf("OPNG %s ok=0\n", base);
        return 0;
    }
    // Resolve canonical pixels. readPNG outputs:
    //  depth32 RGBA bytes, depth24 RGB bytes, or indexed (palette) images
    //  where pixels are one byte per index (bpp=1, even if depth compressed 4).
    std::vector<uint32_t> px;
    px.reserve(img->width * img->height);
    if(img->depth <= 8){
        int n = 1 << img->depth;
        if(img->depth == 4 && img->palette){
            // readPNG pal8 with palettesize<=16 creates depth4 image with
            // one-byte-per-pixel indices and palettesize copied; use 255 for
            // out-of-range entries.
            n = 256;
        }
        for(int y = 0; y < img->height; y++){
            for(int x = 0; x < img->width; x++){
                uint8_t idx = img->pixels[y*img->stride + x*img->bpp];
                if(idx < n && img->palette){
                    uint8_t *p = img->palette + idx*4;
                    px.push_back(hash_rgba(p[0], p[1], p[2], p[3]));
                }else px.push_back(0xFF000000u);
            }
        }
    }else{
        for(int y = 0; y < img->height; y++){
            uint8_t *row = img->pixels + y*img->stride;
            for(int x = 0; x < img->width; x++){
                uint8_t *p = row + x*img->bpp;
                uint8_t a = img->bpp > 3 ? p[3] : 0xFF;
                px.push_back(hash_rgba(p[0], p[1], p[2], a));
            }
        }
    }
    printf("OPNG %s ok=1 w=%d h=%d depth=%d bpp=%d stride=%d hash=%u\n",
        base, img->width, img->height, img->depth, img->bpp, img->stride,
        fnv_u32_stream(px));
    img->destroy();
    return 0;
}

struct GeoCase {
    std::string name;
    uint32_t platform, flags_raw, num_vertices, num_triangles, num_meshes,
             mesh_flags, vertex_fmt;
    std::vector<uint32_t> mesh_num_indices, mesh_mat_index;
    std::vector<uint8_t> payload;
};

static uint32_t
hash_geo_vec3(V3d *v, int count)
{
    std::vector<uint32_t> words;
    if(!v) return 0;
    for(int i = 0; i < count; i++){
        uint32_t b[3];
        memcpy(&b[0], &v[i], 12);
        words.push_back(b[0]); words.push_back(b[1]); words.push_back(b[2]);
    }
    return fnv_u32_stream(words);
}

static uint32_t
hash_geo_color(RGBA *c, int count)
{
    if(!c) return 0;
    std::vector<uint32_t> words;
    for(int i = 0; i < count; i++)
        words.push_back(hash_rgba(c[i].red, c[i].green, c[i].blue, c[i].alpha));
    return fnv_u32_stream(words);
}

static uint32_t
hash_geo_uv(Geometry *g, int count)
{
    std::vector<uint32_t> words;
    for(int s = 0; s < g->numTexCoordSets; s++){
        TexCoords *tc = g->texCoords[s];
        if(!tc) return 0;
        for(int i = 0; i < count; i++){
            uint32_t b[2];
            memcpy(b, &tc[i], 8);
            words.push_back(b[0]); words.push_back(b[1]);
        }
    }
    return fnv_u32_stream(words);
}

static uint32_t
hash_geo_indices(Geometry *g)
{
    std::vector<uint32_t> words;
    Mesh *m = g->meshHeader->getMeshes();
    for(uint32_t i = 0; i < g->meshHeader->numMeshes; i++){
        for(uint32_t j = 0; j < m[i].numIndices; j++)
            words.push_back(m[i].indices[j]);
    }
    return fnv_u32_stream(words);
}

static uint32_t
hash_geo_tris(Geometry *g)
{
    std::vector<uint32_t> words;
    for(int i = 0; i < g->numTriangles; i++){
        Triangle &t = g->triangles[i];
        words.push_back(t.v[0]); words.push_back(t.v[1]);
        words.push_back(t.v[2]); words.push_back(t.matId);
    }
    return fnv_u32_stream(words);
}

static int
run_native_fixed(const char *path)
{
    // Rewritten clean parser (name is fixed 16 bytes; all cases aligned only by field layout).
    std::vector<uint8_t> b;
    if(!read_file(path, b)) return 2;
    size_t p = 0;
    auto u32 = [&]() -> uint32_t {
        if(p + 4 > b.size()) return 0;
        uint32_t v = (uint32_t)b[p] | ((uint32_t)b[p+1]<<8) | ((uint32_t)b[p+2]<<16) | ((uint32_t)b[p+3]<<24);
        p += 4; return v;
    };
    uint32_t n = u32();
    for(uint32_t ci = 0; ci < n; ci++){
        GeoCase c;
        char nbuf[17] = {0};
        memcpy(nbuf, b.data() + p, 16); p += 16;
        c.name = nbuf;
        c.platform = u32(); c.flags_raw = u32(); c.num_vertices = u32();
        c.num_triangles = u32(); c.num_meshes = u32(); c.mesh_flags = u32();
        c.vertex_fmt = u32();
        uint32_t total_indices = 0;
        for(uint32_t i = 0; i < c.num_meshes; i++){
            uint32_t ni = u32(), mi = u32();
            c.mesh_num_indices.push_back(ni);
            c.mesh_mat_index.push_back(mi);
            total_indices += ni;
        }
        uint32_t plen = u32();
        c.payload.assign(b.begin() + p, b.begin() + p + plen); p += plen;

        if(c.platform == PLATFORM_PS2){
            Geometry *geo = Geometry::create(c.num_vertices, c.num_triangles, c.flags_raw);
            Material *mat = Material::create();
            geo->matList.appendMaterial(mat);
            MeshHeader *mh = geo->allocateMeshes(c.num_meshes, total_indices, true);
            mh->flags = c.mesh_flags;
            Mesh *m = mh->getMeshes();
            for(uint32_t i = 0; i < c.num_meshes; i++){
                m[i].numIndices = c.mesh_num_indices[i];
                m[i].material = mat;
            }
            StreamMemory in; in.open(c.payload.data(), (uint32_t)c.payload.size());
            Stream *st = ps2::readNativeData(&in, (int32_t)c.payload.size(), geo, 0, 0);
            in.close();
            bool ok = st != nil && geo->instData != nil;
            printf("ONATIVEGEO %s platform=4 parse=%d\n", c.name.c_str(), ok ? 1 : 0);
            geo->destroy();
            continue;
        }

        Geometry *geo = Geometry::create(c.num_vertices, c.num_triangles, c.flags_raw);
        Material *mat = Material::create();
        geo->matList.appendMaterial(mat);
        MeshHeader *mh = geo->allocateMeshes(c.num_meshes, total_indices, true);
        mh->flags = c.mesh_flags;
        Mesh *m = mh->getMeshes();
        for(uint32_t i = 0; i < c.num_meshes; i++){
            m[i].numIndices = c.mesh_num_indices[i];
            m[i].material = mat;
        }
        if(c.platform == PLATFORM_XBOX)
            *xbox::getVertexFmt(geo) = c.vertex_fmt;
        StreamMemory in; in.open(c.payload.data(), (uint32_t)c.payload.size());
        if(c.platform == PLATFORM_XBOX)
            xbox::readNativeData(&in, (int32_t)c.payload.size(), geo, 0, 0);
        else if(c.platform == PLATFORM_D3D8)
            d3d8::readNativeData(&in, (int32_t)c.payload.size(), geo, 0, 0);
        else if(c.platform == PLATFORM_D3D9)
            d3d9::readNativeData(&in, (int32_t)c.payload.size(), geo, 0, 0);
        in.close();
        if(!geo->instData){
            printf("ONATIVEGEO %s platform=%u ok=0\n", c.name.c_str(), c.platform);
            geo->destroy();
            continue;
        }
        Atomic *atom = Atomic::create();
        atom->geometry = geo;
        ObjPipeline *pipe = nil;
        if(c.platform == PLATFORM_XBOX) pipe = xbox::makeDefaultPipeline();
        else if(c.platform == PLATFORM_D3D8) pipe = d3d8::makeDefaultPipeline();
        else if(c.platform == PLATFORM_D3D9) pipe = d3d9::makeDefaultPipeline();
        pipe->uninstance(atom);
        bool has_normals = (geo->flags & Geometry::NORMALS) != 0;
        bool has_colors = (geo->flags & Geometry::PRELIT) != 0;
        int count = geo->numVertices;
        uint32_t vh = hash_geo_vec3(geo->morphTargets[0].vertices, count);
        uint32_t nh = has_normals ? hash_geo_vec3(geo->morphTargets[0].normals, count) : 0;
        uint32_t ch = has_colors ? hash_geo_color(geo->colors, count) : 0;
        uint32_t uh = hash_geo_uv(geo, count);
        uint32_t ih = geo->meshHeader ? hash_geo_indices(geo) : 0;
        uint32_t th = hash_geo_tris(geo);
        printf("ONATIVEGEO %s platform=%u ok=1 verts=%d tris=%d normals=%d colors=%d texsets=%d vhash=%u nhash=%u chash=%u uvhash=%u idxhash=%u trihash=%u\n",
            c.name.c_str(), c.platform, geo->numVertices, geo->numTriangles,
            has_normals ? 1 : 0, has_colors ? 1 : 0, geo->numTexCoordSets,
            vh, nh, ch, uh, ih, th);
        atom->destroy();
    }
    return 0;
}

int main(int argc, char **argv)
{
    if(argc < 2){ fprintf(stderr, "usage: format_oracle --txd FILE [--write OUT] | --png FILE | --native FILE\n"); return 2; }
    if(!Engine::init()){ fprintf(stderr, "engine init failed\n"); return 1; }
    registerMeshPlugin();
    registerNativeDataPlugin();
    xbox::registerVertexFormatPlugin();
    if(!Engine::open(nil)){ fprintf(stderr, "engine open failed\n"); return 1; }
    if(!Engine::start()){ fprintf(stderr, "engine start failed\n"); return 1; }
    int rc = 0;
    if(strcmp(argv[1], "--txd") == 0 && argc >= 3){
        const char *w = nil;
        for(int i = 3; i + 1 < argc; i++)
            if(strcmp(argv[i], "--write") == 0) w = argv[i+1];
        rc = run_txd(argv[2], w);
    }else if(strcmp(argv[1], "--png") == 0 && argc >= 3){
        rc = run_png(argv[2]);
    }else if(strcmp(argv[1], "--native") == 0 && argc >= 3){
        rc = run_native_fixed(argv[2]);
    }
    Engine::stop(); Engine::close(); Engine::term();
    return rc;
}
