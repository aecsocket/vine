// Reference tristrip/expansion oracle using the unmodified librw sources.
// Reads the same binary case/real manifests as the Vine core2 experiment and
// prints a canonical transcript for exact index/winding comparison.
#include <rw.h>
#include <array>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

using namespace rw;

struct Case {
    std::string name;
    uint32_t mats;
    std::vector<std::array<uint32_t, 4>> tris;
};

static uint32_t rd32(const std::vector<uint8_t> &b, size_t o) {
    return (uint32_t)b[o] | ((uint32_t)b[o+1]<<8) |
           ((uint32_t)b[o+2]<<16) | ((uint32_t)b[o+3]<<24);
}
static uint32_t rd32f(std::ifstream &f) {
    uint8_t q[4]; f.read((char*)q, 4);
    return (uint32_t)q[0] | ((uint32_t)q[1]<<8) |
           ((uint32_t)q[2]<<16) | ((uint32_t)q[3]<<24);
}
static bool readFile(const char *path, std::vector<uint8_t> &data) {
    std::ifstream f(path, std::ios::binary);
    if(!f) return false;
    f.seekg(0, std::ios::end);
    size_t n = (size_t)f.tellg();
    f.seekg(0, std::ios::beg);
    data.resize(n);
    if(n) f.read((char*)data.data(), n);
    return true;
}

static void printMeshHeader(MeshHeader *mh, Geometry *geo, const char *tag) {
    printf("%s FLAGS %u NM %u TOTAL %u\n", tag, mh->flags, mh->numMeshes, mh->totalIndices);
    Mesh *ms = mh->getMeshes();
    for(uint32_t i = 0; i < mh->numMeshes; i++) {
        int mat = geo->matList.findIndex(ms[i].material);
        printf("%sMESH %u MAT %d N %u\n", tag, i, mat, ms[i].numIndices);
        printf("%sIDX", tag);
        for(uint32_t j = 0; j < ms[i].numIndices; j++)
            printf(" %u", ms[i].indices[j]);
        printf("\n");
    }
}

static void processGeometry(Geometry *geo, const std::string &name, bool cleanup) {
    printf("CASE %s\n", name.c_str());
    if(geo->meshHeader){ rwFree(geo->meshHeader); geo->meshHeader = nil; }
    geo->buildTristrips();
    printMeshHeader(geo->meshHeader, geo, "");
    // Verify generated strip mesh with librw's own verifyMesh (called by buildTristrips).
    // Test correctTristripWinding and generateTriangles expansion.
    geo->correctTristripWinding();
    printMeshHeader(geo->meshHeader, geo, "CORRECT_");
    geo->generateTriangles(nil);
    for(int32_t i = 0; i < geo->numTriangles; i++) {
        Triangle &t = geo->triangles[i];
        printf("TRI %u %u %u %u\n", (uint32_t)t.v[0], (uint32_t)t.v[1],
               (uint32_t)t.v[2], (uint32_t)t.matId);
    }
    printf("ENDCASE %s\n", name.c_str());
    if(cleanup) geo->destroy();
}

static void processCase(const Case &c) {
    uint32_t maxv = 0;
    for(auto &t : c.tris) for(int k = 0; k < 3; k++) maxv = std::max(maxv, t[k] + 1);
    Geometry *geo = Geometry::create((int32_t)std::max(maxv, 1u), (int32_t)c.tris.size(), 0);
    for(uint32_t i = 0; i < c.mats; i++)
        geo->matList.appendMaterial(Material::create());
    for(size_t i = 0; i < c.tris.size(); i++) {
        geo->triangles[i].v[0] = (uint16_t)c.tris[i][0];
        geo->triangles[i].v[1] = (uint16_t)c.tris[i][1];
        geo->triangles[i].v[2] = (uint16_t)c.tris[i][2];
        geo->triangles[i].matId = (uint16_t)c.tris[i][3];
    }
    processGeometry(geo, c.name, true);
}

static bool loadCases(const char *path, std::vector<Case> &cases) {
    std::ifstream f(path, std::ios::binary);
    if(!f) return false;
    uint32_t n = rd32f(f);
    for(uint32_t ci = 0; ci < n; ci++) {
        Case c;
        char nb[16]; f.read(nb, 16);
        c.name = std::string(nb, strnlen(nb, 16));
        c.mats = rd32f(f);
        uint32_t nt = rd32f(f);
        c.tris.resize(nt);
        for(uint32_t i = 0; i < nt; i++) {
            for(int k = 0; k < 4; k++) c.tris[i][k] = rd32f(f);
        }
        cases.push_back(c);
    }
    return true;
}

struct Chunk { uint32_t type, len, libid; size_t payload, end; };
static bool readChunkAt(const std::vector<uint8_t> &d, size_t off, Chunk &c) {
    if(off + 12 > d.size()) return false;
    c.type = rd32(d, off);
    c.len = rd32(d, off + 4);
    c.libid = rd32(d, off + 8);
    c.payload = off + 12;
    c.end = c.payload + c.len;
    return c.end <= d.size();
}
static bool findGeometryChunk(const std::vector<uint8_t> &d, uint32_t wantIdx,
                              size_t &payloadOff, uint32_t &geomVersion) {
    Chunk top;
    if(!readChunkAt(d, 0, top) || top.type != ID_CLUMP) return false;
    size_t p = top.payload;
    bool sawGL = false;
    while(p + 12 <= top.end) {
        Chunk c;
        if(!readChunkAt(d, p, c)) return false;
        if(c.type == ID_GEOMETRYLIST) {
            size_t q = c.payload;
            Chunk st;
            if(!readChunkAt(d, q, st) || st.type != ID_STRUCT) return false;
            uint32_t ngeo = rd32(d, st.payload);
            q = st.end;
            uint32_t idx = 0;
            while(idx < ngeo && q + 12 <= c.end) {
                Chunk g;
                if(!readChunkAt(d, q, g)) return false;
                if(g.type == ID_GEOMETRY) {
                    if(idx == wantIdx) {
                        payloadOff = g.payload;
                        geomVersion = libraryIDUnpackVersion(g.libid);
                        return true;
                    }
                    idx++;
                }
                q = g.end;
            }
            sawGL = true;
            return false;
        }
        p = c.end;
    }
    (void)sawGL;
    return false;
}

static void processReal(const char *name, const char *path, uint32_t gidx) {
    std::vector<uint8_t> data;
    if(!readFile(path, data)) {
        printf("CASE %s ERROR missing\nENDCASE %s\n", name, name);
        return;
    }
    size_t off = 0; uint32_t gver = 0;
    if(!findGeometryChunk(data, gidx, off, gver)) {
        printf("CASE %s ERROR nogeom\nENDCASE %s\n", name, name);
        return;
    }
    rw::version = gver;
    StreamMemory in;
    in.open(data.data(), (uint32_t)data.size());
    in.seek((int32_t)off);
    Geometry *geo = Geometry::streamRead(&in);
    in.close();
    if(geo == nil) {
        printf("CASE %s ERROR parse\nENDCASE %s\n", name, name);
        return;
    }
    processGeometry(geo, name, true);
}

int main(int argc, char **argv) {
    if(argc < 3) {
        fprintf(stderr, "usage: %s cases.bin real.bin\n", argv[0]);
        return 2;
    }
    if(!Engine::init()) { fprintf(stderr, "Engine::init failed\n"); return 1; }
    registerMeshPlugin();
    registerNativeDataPlugin();
    registerAtomicRightsPlugin();
    registerMaterialRightsPlugin();
    registerSkinPlugin();
    registerUserDataPlugin();
    registerHAnimPlugin();
    registerMatFXPlugin();
    registerUVAnimPlugin();
    if(!Engine::open(nil)) { fprintf(stderr, "Engine::open failed\n"); return 1; }
    if(!Engine::start()) { fprintf(stderr, "Engine::start failed\n"); return 1; }
    Texture::setLoadTextures(0);
    Texture::setCreateDummies(1);

    std::vector<Case> cases;
    if(!loadCases(argv[1], cases)) {
        fprintf(stderr, "cannot read cases %s\n", argv[1]);
        return 1;
    }
    for(auto &c : cases) processCase(c);

    std::ifstream rf(argv[2], std::ios::binary);
    if(rf) {
        uint32_t n = rd32f(rf);
        for(uint32_t i = 0; i < n; i++) {
            char nb[16]; rf.read(nb, 16);
            std::string name(nb, strnlen(nb, 16));
            uint32_t plen = rd32f(rf);
            std::string path(plen, '\0');
            if(plen) rf.read(&path[0], plen);
            uint32_t gidx = rd32f(rf);
            processReal(name.c_str(), path.c_str(), gidx);
        }
    }
    Texture::setLoadTextures(1);
    Texture::setCreateDummies(0);
    Engine::stop();
    Engine::close();
    Engine::term();
    return 0;
}
