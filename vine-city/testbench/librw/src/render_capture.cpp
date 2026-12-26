/*
 * librw GL3 offscreen reference renderer / scenario capture.
 *
 * Build against librw with -DRW_GL3 -DLIBRW_SDL2 (see build.sh render).
 * Uses SDL2's "offscreen" video driver (EGL + Mesa llvmpipe when no display is
 * available) so no X11/Wayland server is required.
 *
 * Model mode (default):
 *   render_capture --dff FILE [--txd FILE] --out OUT.ppm
 *                  [--width 320 --height 240] [--view front34|rear34|top]
 *                  [--focal 2.1] [--fov DEG] [--near 0.5] [--far 200]
 *                  [--eye x,y,z] [--target x,y,z] [--up x,y,z]
 *                  [--ambient r,g,b] [--directional r,g,b] [--dir-angle DEG]
 *                  [--fog-start F] [--fog-color RRGGBB]
 *                  [--cull none|back|front] [--ztest 0|1] [--zwrite 0|1]
 *                  [--filter NAME] [--wheels-dff FILE --wheels-txd FILE]
 *                  [--filter-hidden] [--label NAME]
 *                  [--meta OUT.json] [--clear RRGGBB] [--clumpview-frame]
 *
 * Synthetic scenario mode:
 *   render_capture --scenario synthetic_alpha|synthetic_lighting|
 *                  synthetic_fog|synthetic_mip|synthetic_matfx_env|
 *                  synthetic_im2d_charset
 *                  --out OUT.ppm [--meta OUT.json]
 *                  [--width W --height H] [--clear RRGGBB]
 */
#include <rw.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

using namespace rw;

static uint64_t
fnv1a(const void *data, size_t len, uint64_t h = 1469598103934665603ULL)
{
	const uint8_t *p = (const uint8_t*)data;
	for(size_t i = 0; i < len; i++){
		h ^= p[i];
		h *= 1099511628211ULL;
	}
	return h;
}

static std::string
cstrFixed(const char *s, size_t maxlen)
{
	size_t n = 0;
	while(n < maxlen && s[n] != '\0')
		n++;
	return std::string(s, n);
}

static uint8_t*
readFile(const std::string &path, uint32_t &len)
{
	std::ifstream f(path, std::ios::binary);
	if(!f) return nil;
	f.seekg(0, std::ios::end);
	std::streamoff n = f.tellg();
	if(n < 0) return nil;
	f.seekg(0, std::ios::beg);
	uint8_t *p = (uint8_t*)rwMalloc((size_t)n + 1, MEMDUR_EVENT);
	if(!p) return nil;
	if(n > 0) f.read((char*)p, n);
	len = (uint32_t)n;
	return p;
}

static std::vector<uint8_t>
readVec(const std::string &path)
{
	std::ifstream f(path, std::ios::binary);
	if(!f) return {};
	f.seekg(0, std::ios::end);
	std::streamoff n = f.tellg();
	if(n <= 0) return {};
	f.seekg(0, std::ios::beg);
	std::vector<uint8_t> b((size_t)n);
	f.read((char*)b.data(), n);
	return b;
}

static bool
parseVec3(const std::string &s, V3d &v)
{
	if(sscanf(s.c_str(), "%f,%f,%f", &v.x, &v.y, &v.z) != 3)
		return false;
	return true;
}

static uint32_t
packRWColor(const RGBA &c)
{
	return (uint32_t)c.red | ((uint32_t)c.green << 8) |
	       ((uint32_t)c.blue << 16) | ((uint32_t)c.alpha << 24);
}

static int
parseFilterName(const std::string &s)
{
	if(s == "nearest") return Texture::NEAREST;
	if(s == "linear") return Texture::LINEAR;
	if(s == "mipnearest") return Texture::MIPNEAREST;
	if(s == "miplinear") return Texture::MIPLINEAR;
	if(s == "linearmipnearest") return Texture::LINEARMIPNEAREST;
	if(s == "linearmiplinear") return Texture::LINEARMIPLINEAR;
	return 0;
}

static bool
endsWith(const std::string &s, const char *suf)
{
	size_t n = strlen(suf);
	return s.size() >= n && s.compare(s.size()-n, n, suf) == 0;
}

// ---------------------------------------------------------------------------
// Model loading
// ---------------------------------------------------------------------------

static TexDictionary*
loadTXD(const std::string &path, bool convertTextures)
{
	uint32_t len = 0;
	uint8_t *data = readFile(path, len);
	if(!data){
		fprintf(stderr, "render_capture: cannot read %s\n", path.c_str());
		return nil;
	}
	StreamMemory in;
	in.open(data, len);
	TexDictionary *txd = nil;
	if(findChunk(&in, ID_TEXDICTIONARY, nil, nil))
		txd = TexDictionary::streamRead(&in);
	in.close();
	rwFree(data);
	if(!txd)
		fprintf(stderr, "render_capture: failed to load TXD %s\n", path.c_str());
	else if(convertTextures){
		FORLIST(lnk, txd->textures){
			Texture *t = Texture::fromDict(lnk);
			if(t->raster && t->raster->platform != rw::platform){
				Raster *nr = Raster::convertTexToCurrentPlatform(t->raster);
				if(nr)
					t->raster = nr;
				else
					fprintf(stderr, "render_capture: could not convert texture %s\n",
					        cstrFixed(t->name, 32).c_str());
			}
		}
	}
	return txd;
}

static Clump*
loadDFF(const std::string &path)
{
	uint32_t len = 0;
	uint8_t *data = readFile(path, len);
	if(!data){
		fprintf(stderr, "render_capture: cannot read %s\n", path.c_str());
		return nil;
	}
	StreamMemory in;
	in.open(data, len);
	Clump *clump = nil;
	if(findChunk(&in, ID_CLUMP, nil, nil))
		clump = Clump::streamRead(&in);
	in.close();
	rwFree(data);
	if(!clump)
		fprintf(stderr, "render_capture: failed to load DFF %s\n", path.c_str());
	return clump;
}

// ---------------------------------------------------------------------------
// Raw frame-name mapping (NodeName extension) and preprocessing
// ---------------------------------------------------------------------------

struct RawFrameInfo
{
	int32_t parent = -1;
	std::string name;
};

struct FrameMap
{
	std::vector<RawFrameInfo> raw;
	std::vector<Frame*> byRaw;
	std::unordered_map<Frame*, std::string> name;
	std::unordered_map<Frame*, int32_t> index;
};

static uint32_t
rdU32(const std::vector<uint8_t> &b, size_t o)
{
	return (uint32_t)b[o] | ((uint32_t)b[o+1]<<8) |
	       ((uint32_t)b[o+2]<<16) | ((uint32_t)b[o+3]<<24);
}

static bool
parseRawFrames(const std::string &path, std::vector<RawFrameInfo> &frames)
{
	std::vector<uint8_t> b = readVec(path);
	if(b.size() < 12) return false;
	uint32_t topType = rdU32(b, 0);
	uint32_t topLen = rdU32(b, 4);
	if(topType != ID_CLUMP) return false;
	size_t topPayload = 12, topEnd = 12 + (size_t)topLen;
	if(topEnd > b.size()) topEnd = b.size();
	size_t p = topPayload;
	const uint8_t *fl = nil;
	size_t flEnd = 0;
	while(p + 12 <= topEnd){
		uint32_t typ = rdU32(b, p), ln = rdU32(b, p + 4);
		size_t end = p + 12 + (size_t)ln;
		if(end > topEnd) break;
		if(typ == ID_FRAMELIST){
			fl = b.data() + p;
			flEnd = end;
			break;
		}
		if(typ == 0) break;
		p = end;
	}
	if(!fl) return false;
	size_t fp = 12;
	size_t fend = flEnd - (size_t)(fl - b.data());
	if(fend < 12) return false;
	// first child should be STRUCT
	if(rdU32(b, (size_t)(fl - b.data()) + fp) != ID_STRUCT) return false;
	uint32_t stLen = rdU32(b, (size_t)(fl - b.data()) + fp + 4);
	size_t stStart = (size_t)(fl - b.data()) + fp + 12;
	if(stLen < 4) return false;
	uint32_t n = rdU32(b, stStart);
	frames.resize(n);
	for(uint32_t i = 0; i < n; i++){
		size_t o = stStart + 4 + (size_t)i * 56;
		if(o + 56 > (size_t)(fl - b.data()) + fend) break;
		frames[i].parent = (int32_t)rdU32(b, o + 48);
	}
	// Frame extension chunks follow the frame struct.
	size_t cursor = stStart + stLen;
	size_t base = (size_t)(fl - b.data());
	size_t extIdx = 0;
	while(cursor + 12 <= base + fend){
		uint32_t typ = rdU32(b, cursor), ln = rdU32(b, cursor + 4);
		size_t end = cursor + 12 + (size_t)ln;
		if(end > base + fend) break;
		if(typ == ID_EXTENSION){
			if(extIdx < frames.size()){
				size_t q = cursor + 12;
				while(q + 12 <= end){
					uint32_t ct = rdU32(b, q), cl = rdU32(b, q + 4);
					size_t ce = q + 12 + (size_t)cl;
					if(ce > end) break;
					if(ct == 0x0253F2FE){
						size_t k = 0;
						while(k < cl && b[q+12+k] != 0) k++;
						frames[extIdx].name.assign((const char*)b.data() + q + 12, k);
					}
					q = ce;
				}
				extIdx++;
			}
		}
		cursor = end;
	}
	return true;
}

static void
mapFrameRec(Frame *f, int32_t rawIdx,
            const std::vector<RawFrameInfo> &raw,
            const std::vector<std::vector<int32_t>> &rawChildren,
            FrameMap &out)
{
	if(!f || rawIdx < 0 || (size_t)rawIdx >= raw.size())
		return;
	out.byRaw[rawIdx] = f;
	out.index[f] = rawIdx;
	out.name[f] = raw[rawIdx].name;
	std::vector<Frame*> kids;
	for(Frame *c = f->child; c; c = c->next)
		kids.push_back(c);
	std::vector<int32_t> rawKids = rawChildren[rawIdx];
	std::reverse(rawKids.begin(), rawKids.end());
	size_t n = std::min(kids.size(), rawKids.size());
	for(size_t k = 0; k < n; k++)
		mapFrameRec(kids[k], rawKids[k], raw, rawChildren, out);
	for(size_t k = n; k < kids.size(); k++)
		mapFrameRec(kids[k], -1, raw, rawChildren, out);
}

static void
buildFrameMap(Clump *clump, const std::string &path, FrameMap &out)
{
	parseRawFrames(path, out.raw);
	out.byRaw.assign(out.raw.size(), nil);
	std::vector<std::vector<int32_t>> rawChildren(out.raw.size());
	for(size_t i = 1; i < out.raw.size(); i++){
		int32_t p = out.raw[i].parent;
		if(p >= 0 && (size_t)p < out.raw.size())
			rawChildren[p].push_back((int32_t)i);
	}
	if(clump && clump->getFrame()){
		mapFrameRec(clump->getFrame(), 0, out.raw, rawChildren, out);
		// Fallback for any unmapped frames (mismatched raw layout).
		for(Frame *f = clump->getFrame(); f; ){
			if(out.name.find(f) == out.name.end())
				out.name[f] = "";
			// breadth-ish walk of children
			Frame *next = nil;
			if(f->child) next = f->child;
			else {
				Frame *x = f;
				while(x && !x->next) x = x->getParent();
				if(x) next = x->next;
			}
			if(next == f) break;
			f = next;
		}
	}
}

static Frame*
findNamedFrame(const FrameMap &fm, const std::string &name)
{
	for(size_t i = 0; i < fm.byRaw.size(); i++)
		if(fm.raw[i].name == name && fm.byRaw[i])
			return fm.byRaw[i];
	return nil;
}

static std::string
frameNameOf(const FrameMap &fm, Frame *f)
{
	auto it = fm.name.find(f);
	if(it != fm.name.end()) return it->second;
	return "";
}

static Atomic*
findAtomicForFrame(Clump *clump, Frame *frame)
{
	FORLIST(lnk, clump->atomics){
		Atomic *a = Atomic::fromClump(lnk);
		if(a->getFrame() == frame)
			return a;
	}
	return nil;
}

static int
filterHiddenAtomics(Clump *clump, const FrameMap &fm)
{
	std::vector<Atomic*> hidden;
	FORLIST(lnk, clump->atomics){
		Atomic *a = Atomic::fromClump(lnk);
		std::string n = frameNameOf(fm, a->getFrame());
		if(endsWith(n, "_dam") || endsWith(n, "_vlo") || endsWith(n, "_lo"))
			hidden.push_back(a);
	}
	for(Atomic *a : hidden){
		clump->removeAtomic(a);
		a->destroy();
	}
	return (int)hidden.size();
}

static void
scaleGeometry(Geometry *geo, float s)
{
	if(!geo) return;
	for(int32 i = 0; i < geo->numMorphTargets; i++){
		MorphTarget &mt = geo->morphTargets[i];
		mt.boundingSphere.center = scale(mt.boundingSphere.center, s);
		mt.boundingSphere.radius *= s;
		if(mt.vertices){
			for(int32 v = 0; v < geo->numVertices; v++)
				mt.vertices[v] = scale(mt.vertices[v], s);
		}
	}
}

static int
attachWheelRims(Clump *infClump, const FrameMap &infMap,
                Clump *wheelClump, const FrameMap &wheelMap,
                std::string &detail)
{
	Frame *wheelFrame = findNamedFrame(wheelMap, "wheel_rim_l0");
	if(!wheelFrame){
		detail = "wheel_rim_l0 frame not found";
		return 0;
	}
	Atomic *wheelAtomic = findAtomicForFrame(wheelClump, wheelFrame);
	if(!wheelAtomic || !wheelAtomic->geometry){
		detail = "wheel_rim_l0 geometry not found";
		return 0;
	}
	Geometry *wheelGeo = wheelAtomic->geometry;
	scaleGeometry(wheelGeo, 0.74f);
	const char *dummyNames[4] = {
		"wheel_rf_dummy", "wheel_rb_dummy", "wheel_lf_dummy", "wheel_lb_dummy"
	};
	int attached = 0;
	for(int i = 0; i < 4; i++){
		Frame *dummy = findNamedFrame(infMap, dummyNames[i]);
		if(!dummy){
			detail += std::string(" missing:") + dummyNames[i];
			continue;
		}
		Atomic *a = Atomic::create();
		a->setGeometry(wheelGeo, 0);
		a->setFrame(dummy);
		a->setFlags(Atomic::COLLISIONTEST | Atomic::RENDER);
		infClump->addAtomic(a);
		attached++;
	}
	return attached;
}

static bool
isDummyTexture(Texture *t)
{
	if(!t) return true;
	Raster *r = t->raster;
	if(!r) return true;
	if(r->width <= 0 || r->height <= 0) return true;
	if((r->flags & Raster::DONTALLOCATE) != 0) return true;
	return false;
}

struct ModelTextureStats
{
	int txd_textures = 0;
	int txd_dummy_textures = 0;
	int material_texture_refs = 0;
	int material_dummy_texture_refs = 0;
};

static void
countDictTextures(TexDictionary *txd, ModelTextureStats &st)
{
	if(!txd) return;
	FORLIST(lnk, txd->textures){
		Texture *t = Texture::fromDict(lnk);
		st.txd_textures++;
		if(isDummyTexture(t)) st.txd_dummy_textures++;
	}
}

static void
countClumpTextures(Clump *clump, ModelTextureStats &st)
{
	if(!clump) return;
	std::set<Geometry*> seen;
	FORLIST(lnk, clump->atomics){
		Atomic *a = Atomic::fromClump(lnk);
		Geometry *g = a->geometry;
		if(!g || !seen.insert(g).second) continue;
		for(int32_t i = 0; i < g->matList.numMaterials; i++){
			Material *m = g->matList.materials[i];
			if(!m || !m->texture) continue;
			st.material_texture_refs++;
			if(isDummyTexture(m->texture)) st.material_dummy_texture_refs++;
		}
	}
}

struct ModelGeometryStats
{
	int geometries = 0;
	int materials = 0;
	int vertices = 0;
	int triangles = 0;
};

static void
countClumpGeometries(Clump *clump, ModelGeometryStats &st)
{
	if(!clump) return;
	std::set<Geometry*> seen;
	FORLIST(lnk, clump->atomics){
		Atomic *a = Atomic::fromClump(lnk);
		Geometry *g = a->geometry;
		if(!g || !seen.insert(g).second) continue;
		st.geometries++;
		st.materials += g->matList.numMaterials;
		st.vertices += g->numVertices;
		st.triangles += g->numTriangles;
	}
}

static std::string
baseName(const std::string &path)
{
	size_t p = path.find_last_of("/\\");
	return p == std::string::npos ? path : path.substr(p + 1);
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------

struct Args
{
	std::string scenario;
	std::string dff, txd, wheelsDff, wheelsTxd, out, meta, view = "front34";
	std::string label;
	int width = 320, height = 240;
	float focal = 2.1f;
	float fov = 0.0f;
	bool fovSet = false;
	float nearPlane = 0.5f;
	float farPlane = 200.0f;
	uint32_t clear = 0x1b222c;
	bool clumpviewFrame = false;
	bool filterHidden = false;
	float ambient[3] = {0.4f, 0.4f, 0.4f};
	float directional[3] = {0.7f, 0.7f, 0.7f};
	float dirAngle = 150.0f;
	bool fogEnable = false;
	float fogStart = 5.0f;
	uint32_t fogColor = 0x808080;
	bool customEye = false, customTarget = false, customUp = false;
	V3d eye = {0,0,0}, target = {0,0,0}, up = {0,0,1};
	int cull = -1; // -1 default
	int ztest = -1, zwrite = -1;
	std::string filterOverride;
};

static bool
parseArgs(int argc, char **argv, Args &a)
{
	for(int i = 1; i < argc; i++){
		std::string s = argv[i];
		auto need = [&]() -> std::string {
			if(i + 1 >= argc){
				fprintf(stderr, "render_capture: %s needs a value\n", s.c_str());
				exit(2);
			}
			return argv[++i];
		};
		if(s == "--dff") a.dff = need();
		else if(s == "--txd") a.txd = need();
		else if(s == "--wheels-dff") a.wheelsDff = need();
		else if(s == "--wheels-txd") a.wheelsTxd = need();
		else if(s == "--out") a.out = need();
		else if(s == "--meta") a.meta = need();
		else if(s == "--label") a.label = need();
		else if(s == "--view") a.view = need();
		else if(s == "--scenario") a.scenario = need();
		else if(s == "--width") a.width = atoi(need().c_str());
		else if(s == "--height") a.height = atoi(need().c_str());
		else if(s == "--focal") a.focal = (float)atof(need().c_str());
		else if(s == "--fov"){ a.fov = (float)atof(need().c_str()); a.fovSet = true; }
		else if(s == "--near") a.nearPlane = (float)atof(need().c_str());
		else if(s == "--far") a.farPlane = (float)atof(need().c_str());
		else if(s == "--clear") a.clear = (uint32_t)strtoul(need().c_str(), nil, 16);
		else if(s == "--clumpview-frame") a.clumpviewFrame = true;
		else if(s == "--filter-hidden") a.filterHidden = true;
		else if(s == "--fog-start"){ a.fogStart = (float)atof(need().c_str()); a.fogEnable = true; }
		else if(s == "--fog-color"){ a.fogColor = (uint32_t)strtoul(need().c_str(), nil, 16); a.fogEnable = true; }
		else if(s == "--dir-angle") a.dirAngle = (float)atof(need().c_str());
		else if(s == "--ambient"){
			std::string v = need();
			if(sscanf(v.c_str(), "%f,%f,%f", &a.ambient[0], &a.ambient[1], &a.ambient[2]) != 3){
				fprintf(stderr, "render_capture: bad --ambient %s\n", v.c_str());
				return false;
			}
		}else if(s == "--directional"){
			std::string v = need();
			if(sscanf(v.c_str(), "%f,%f,%f", &a.directional[0], &a.directional[1], &a.directional[2]) != 3){
				fprintf(stderr, "render_capture: bad --directional %s\n", v.c_str());
				return false;
			}
		}else if(s == "--eye"){
			if(!parseVec3(need(), a.eye)) return false;
			a.customEye = true;
		}else if(s == "--target"){
			if(!parseVec3(need(), a.target)) return false;
			a.customTarget = true;
		}else if(s == "--up"){
			if(!parseVec3(need(), a.up)) return false;
			a.customUp = true;
		}else if(s == "--cull"){
			std::string v = need();
			if(v == "none") a.cull = CULLNONE;
			else if(v == "back") a.cull = CULLBACK;
			else if(v == "front") a.cull = CULLFRONT;
			else { fprintf(stderr, "render_capture: bad --cull %s\n", v.c_str()); return false; }
		}else if(s == "--ztest") a.ztest = atoi(need().c_str());
		else if(s == "--zwrite") a.zwrite = atoi(need().c_str());
		else if(s == "--filter") a.filterOverride = need();
		else if(s == "--help" || s == "-h"){
			fprintf(stderr,
				"usage: render_capture --dff FILE [--txd FILE] --out OUT.ppm\n"
				"       [--width W --height H] [--view front34|rear34|top]\n"
				"       [--focal F | --fov DEG] [--near N] [--far F] [--meta FILE]\n"
				"       [--clear RRGGBB] [--clumpview-frame] [--filter-hidden]\n"
				"       [--label NAME]\n"
				"       [--wheels-dff FILE --wheels-txd FILE]\n"
				"       [--scenario synthetic_alpha|synthetic_lighting|\n"
				"        synthetic_fog|synthetic_mip|synthetic_im2d_charset]\n");
			exit(0);
		}else{
			fprintf(stderr, "render_capture: unknown argument %s\n", s.c_str());
			return false;
		}
	}
	if(a.scenario.empty() && (a.dff.empty() || a.out.empty())){
		fprintf(stderr, "render_capture: --dff and --out are required\n");
		return false;
	}
	if(!a.scenario.empty() && a.out.empty()){
		fprintf(stderr, "render_capture: --out is required\n");
		return false;
	}
	if(a.width <= 0 || a.height <= 0){
		fprintf(stderr, "render_capture: bad size %dx%d\n", a.width, a.height);
		return false;
	}
	return true;
}

// ---------------------------------------------------------------------------
// Camera / capture helpers
// ---------------------------------------------------------------------------

static float
effectiveFocal(const Args &a)
{
	if(a.fovSet)
		return 1.0f / tanf(a.fov * 3.14159265358979323846f / 360.0f);
	return a.focal;
}

static Camera*
createCamera(const Args &a, V3d eye, V3d target, V3d up, V3d &outEye, V3d &outTarget, V3d &outUp)
{
	Camera *cam = Camera::create();
	cam->setFrame(Frame::create());
	cam->frameBuffer = Raster::create(a.width, a.height, 0, Raster::CAMERA);
	cam->zBuffer = Raster::create(a.width, a.height, 0, Raster::ZBUFFER);
	V2d vw;
	float focal = effectiveFocal(a);
	float aspect = (float)a.width / (float)a.height;
	vw.x = aspect / focal;
	vw.y = 1.0f / focal;
	cam->setViewWindow(&vw);
	cam->setNearPlane(a.nearPlane);
	cam->setFarPlane(a.farPlane);
	if(a.fogEnable)
		cam->fogPlane = a.fogStart;

	V3d forward = normalize(sub(target, eye));
	V3d left = normalize(cross(up, forward));
	V3d nup = cross(forward, left);
	Frame *cf = cam->getFrame();
	cf->matrix.right = left;
	cf->matrix.up = nup;
	cf->matrix.at = forward;
	cf->matrix.pos = eye;
	cf->matrix.optimize();
	cf->updateObjects();
	outEye = eye; outTarget = target; outUp = up;
	return cam;
}

static int
captureImage(Camera *cam, const Args &a, const std::string &extra,
             V3d target, V3d up)
{
	Image *img = cam->frameBuffer->toImage();
	if(!img){
		fprintf(stderr, "render_capture: framebuffer readback failed\n");
		return 1;
	}
	if(img->depth != 24 && img->depth != 32){
		fprintf(stderr, "render_capture: unexpected image depth %d\n", img->depth);
		return 1;
	}
	std::vector<uint8_t> rgb((size_t)a.width * a.height * 3);
	uint64_t hash = 1469598103934665603ULL;
	std::set<uint32_t> colors;
	uint32_t nonBg = 0;
	uint8_t bgR = (a.clear >> 16) & 0xFF;
	uint8_t bgG = (a.clear >> 8) & 0xFF;
	uint8_t bgB = a.clear & 0xFF;
	for(int y = 0; y < a.height; y++){
		uint8_t *row = img->pixels + (size_t)y * img->stride;
		for(int x = 0; x < a.width; x++){
			uint8_t r = row[0], g = row[1], b = row[2];
			row += img->bpp;
			size_t o = ((size_t)y * a.width + x) * 3;
			rgb[o] = r; rgb[o+1] = g; rgb[o+2] = b;
			hash = fnv1a(&rgb[o], 1, hash);
			hash = fnv1a(&rgb[o+1], 1, hash);
			hash = fnv1a(&rgb[o+2], 1, hash);
			colors.insert(((uint32_t)r<<16)|((uint32_t)g<<8)|b);
			if(r != bgR || g != bgG || b != bgB) nonBg++;
		}
	}
	img->destroy();

	std::ofstream out(a.out, std::ios::binary);
	if(!out){
		fprintf(stderr, "render_capture: cannot write %s\n", a.out.c_str());
		return 1;
	}
	char hdr[64];
	snprintf(hdr, sizeof(hdr), "P6\n%d %d\n255\n", a.width, a.height);
	out.write(hdr, strlen(hdr));
	out.write((const char*)rgb.data(), rgb.size());
	out.close();

	Frame *cf = cam->getFrame();
	V3d eye = cf->matrix.pos;
	V3d at = target;
	char hashhex[32];
	snprintf(hashhex, sizeof(hashhex), "%016llx", (unsigned long long)hash);
	std::string sc = a.scenario.empty() ? "model" : a.scenario;
	printf("{\"output\":\"%s\",\"scenario\":\"%s\",\"width\":%d,\"height\":%d,"
	       "\"view\":\"%s\",\"fnv1a64\":\"%s\",\"non_background_pixels\":%u,"
	       "\"unique_colors\":%zu,\"eye\":[%.9g,%.9g,%.9g],"
	       "\"target\":[%.9g,%.9g,%.9g],\"up\":[%.9g,%.9g,%.9g],"
	       "\"focal\":%.9g,\"near\":%.9g,\"far\":%.9g}\n",
	       a.out.c_str(), sc.c_str(), a.width, a.height, a.view.c_str(), hashhex,
	       nonBg, colors.size(),
	       eye.x, eye.y, eye.z, at.x, at.y, at.z,
	       up.x, up.y, up.z,
	       effectiveFocal(a), a.nearPlane, a.farPlane);
	if(!a.meta.empty()){
		std::ofstream mf(a.meta);
		if(mf){
			mf << "{\"scenario\":\"" << sc << "\",\"width\":" << a.width
			   << ",\"height\":" << a.height << ",\"view\":\"" << a.view << "\""
			   << ",\"fnv1a64\":\"" << hashhex << "\",\"non_background_pixels\":" << nonBg
			   << ",\"unique_colors\":" << colors.size()
			   << ",\"eye\":[" << eye.x << "," << eye.y << "," << eye.z << "]"
			   << ",\"target\":[" << at.x << "," << at.y << "," << at.z << "]"
			   << ",\"up\":[" << up.x << "," << up.y << "," << up.z << "]"
			   << ",\"focal\":" << effectiveFocal(a)
			   << ",\"near\":" << a.nearPlane << ",\"far\":" << a.farPlane
			   << ",\"clear\":\"" << std::hex << a.clear << std::dec << "\""
			   << ",\"fog_enabled\":" << (a.fogEnable ? "true" : "false")
			   << ",\"fog_start\":" << a.fogStart
			   << ",\"fog_color\":\"" << std::hex << a.fogColor << std::dec << "\""
			   << ",\"ambient\":[" << a.ambient[0] << "," << a.ambient[1] << ","
			   << a.ambient[2] << "]"
			   << ",\"directional\":[" << a.directional[0] << ","
			   << a.directional[1] << "," << a.directional[2] << "]"
			   << ",\"dir_angle\":" << a.dirAngle;
			if(!extra.empty())
				mf << "," << extra;
			mf << "}\n";
		}
	}
	return 0;
}

static void
destroyCamera(Camera *cam)
{
	if(!cam) return;
	Frame *cf = cam->getFrame();
	if(cam->frameBuffer){ cam->frameBuffer->destroy(); cam->frameBuffer = nil; }
	if(cam->zBuffer){ cam->zBuffer->destroy(); cam->zBuffer = nil; }
	cam->setFrame(nil);
	if(cf) cf->destroy();
	cam->destroy();
}

// ---------------------------------------------------------------------------
// Model scene
// ---------------------------------------------------------------------------

static void
clumpWorldBounds(Clump *clump, V3d &center, float &radius, V3d &outMin, V3d &outMax)
{
	bool any = false;
	V3d mn = {0,0,0}, mx = {0,0,0};
	FORLIST(lnk, clump->atomics){
		Atomic *a = Atomic::fromClump(lnk);
		Geometry *g = a->geometry;
		if(!g || g->numMorphTargets <= 0 || !g->morphTargets[0].vertices)
			continue;
		Matrix *ltm = a->getFrame()->getLTM();
		for(int32_t k = 0; k < g->numVertices; k++){
			V3d p = g->morphTargets[0].vertices[k];
			V3d w;
			V3d::transformPoints(&w, &p, 1, ltm);
			if(!any){ mn = mx = w; any = true; }
			if(w.x < mn.x) mn.x = w.x;
			if(w.x > mx.x) mx.x = w.x;
			if(w.y < mn.y) mn.y = w.y;
			if(w.y > mx.y) mx.y = w.y;
			if(w.z < mn.z) mn.z = w.z;
			if(w.z > mx.z) mx.z = w.z;
		}
	}
	if(!any){
		mn.set(0,0,0);
		mx.set(0,0,0);
		center.set(0,0,0);
		radius = 1.0f;
		outMin = mn; outMax = mx;
		return;
	}
	center = scale(add(mn, mx), 0.5f);
	V3d d = scale(sub(mx, mn), 0.5f);
	radius = length(d);
	if(radius < 0.001f) radius = 1.0f;
	outMin = mn; outMax = mx;
}

static int
runModel(const Args &args)
{
	TexDictionary *txd = nil;
	if(!args.txd.empty()){
		txd = loadTXD(args.txd, true);
		if(txd)
			TexDictionary::setCurrent(txd);
	}
	Clump *clump = loadDFF(args.dff);
	TexDictionary::setCurrent(nil);
	if(!clump){
		if(txd) txd->destroy();
		return 1;
	}
	int atomicsDff = 0;
	FORLIST(lnk, clump->atomics) atomicsDff++;

	FrameMap infMap;
	bool needInfMap = args.filterHidden || !args.wheelsDff.empty();
	if(needInfMap)
		buildFrameMap(clump, args.dff, infMap);
	int filtered = 0;
	if(args.filterHidden)
		filtered = filterHiddenAtomics(clump, infMap);

	Clump *wheelClump = nil;
	TexDictionary *wheelTxd = nil;
	int wheelAttached = 0;
	std::string wheelDetail;
	if(!args.wheelsDff.empty()){
		if(!args.wheelsTxd.empty()){
			wheelTxd = loadTXD(args.wheelsTxd, true);
			if(wheelTxd) TexDictionary::setCurrent(wheelTxd);
		}
		wheelClump = loadDFF(args.wheelsDff);
		TexDictionary::setCurrent(nil);
		if(wheelClump){
			FrameMap wheelMap;
			buildFrameMap(wheelClump, args.wheelsDff, wheelMap);
			wheelAttached = attachWheelRims(clump, infMap, wheelClump, wheelMap, wheelDetail);
		}else{
			wheelDetail = "failed to load wheels DFF";
		}
	}

	// Attach the GL3 skin pipeline to any geometry carrying ID_SKIN data
	// (librw's skinAlways callback normally does this on stream read; making
	// it explicit documents the skinned-ped scenario + counts it in metadata).
	int skinnedAtomics = 0;
	FORLIST(lnk, clump->atomics){
		Atomic *a = Atomic::fromClump(lnk);
		if(a->geometry && Skin::get(a->geometry)){
			Skin::setPipeline(a, 1);
			skinnedAtomics++;
		}
	}

	// Optional texture filter override (applies to loaded dictionaries).
	if(!args.filterOverride.empty()){
		int f = parseFilterName(args.filterOverride);
		if(f > 0){
			auto apply = [&](TexDictionary *d){
				if(!d) return;
				FORLIST(lnk, d->textures){
					Texture *t = Texture::fromDict(lnk);
					t->setFilter((Texture::FilterMode)f);
				}
			};
			apply(txd);
			apply(wheelTxd);
		}
	}

	World *world = World::create();

	Light *amb = Light::create(Light::AMBIENT);
	amb->setColor(args.ambient[0], args.ambient[1], args.ambient[2]);
	world->addLight(amb);
	Light *dir = Light::create(Light::DIRECTIONAL);
	dir->setColor(args.directional[0], args.directional[1], args.directional[2]);
	dir->setFrame(Frame::create());
	V3d xaxis = {1.0f, 0.0f, 0.0f};
	dir->getFrame()->rotate(&xaxis, args.dirAngle, rw::COMBINEREPLACE);
	world->addLight(dir);

	world->addClump(clump);

	V3d center, boundsMin, boundsMax;
	float radius;
	clumpWorldBounds(clump, center, radius, boundsMin, boundsMax);

	V3d eye, target = center, up = {0.0f, 0.0f, 1.0f};
	float dist = radius * 2.15f;
	if(args.clumpviewFrame){
		eye.set(center.x, center.y - radius*2.5f, center.z + radius*0.7f);
	}else if(args.view == "rear34"){
		eye = add(center, scale(normalize(V3d{-0.95f, -1.15f, 0.48f}), dist));
	}else if(args.view == "top"){
		eye = add(center, scale(normalize(V3d{0.0001f, 0.0f, 1.0f}), dist));
		up.set(0.0f, 1.0f, 0.0f);
	}else{ // front34
		eye = add(center, scale(normalize(V3d{0.75f, 1.25f, 0.55f}), dist));
	}
	if(args.customEye) eye = args.eye;
	if(args.customTarget) target = args.target;
	if(args.customUp) up = args.up;

	V3d camEye, camTarget, camUp;
	Camera *cam = createCamera(args, eye, target, up, camEye, camTarget, camUp);
	world->addCamera(cam);

	RGBA bg;
	bg.red = (args.clear >> 16) & 0xFF;
	bg.green = (args.clear >> 8) & 0xFF;
	bg.blue = args.clear & 0xFF;
	bg.alpha = 0xFF;

	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	if(args.cull >= 0) SetRenderState(CULLMODE, args.cull);
	if(args.ztest >= 0) SetRenderState(ZTESTENABLE, args.ztest);
	if(args.zwrite >= 0) SetRenderState(ZWRITEENABLE, args.zwrite);
	if(args.fogEnable){
		SetRenderState(FOGENABLE, 1);
		RGBA fc;
		fc.red = (args.fogColor >> 16) & 0xFF;
		fc.green = (args.fogColor >> 8) & 0xFF;
		fc.blue = args.fogColor & 0xFF;
		fc.alpha = 0xFF;
		SetRenderState(FOGCOLOR, packRWColor(fc));
	}
	world->render();
	cam->endUpdate();

	// Texture/dummy and geometry accounting (after filtering/wheel attach, so
	// dummy textures appended to the body/wheel dicts by DFF resolution are
	// included).  These metadata fields do not affect rendered pixels.
	ModelTextureStats texStats;
	countDictTextures(txd, texStats);
	countDictTextures(wheelTxd, texStats);
	countClumpTextures(clump, texStats);
	ModelGeometryStats geoStats;
	countClumpGeometries(clump, geoStats);
	int atomicsRendered = 0;
	FORLIST(lnk, clump->atomics) atomicsRendered++;

	std::string modelName = baseName(args.dff);
	std::string modelLabel = args.label.empty() ? modelName : args.label;
	std::string extra;
	{
		char buf[1024];
		snprintf(buf, sizeof(buf),
		         "\"model\":\"%s\",\"label\":\"%s\""
		         ",\"atomics_dff\":%d,\"atomics_rendered\":%d"
		         ",\"geometries\":%d,\"materials\":%d"
		         ",\"vertices\":%d,\"triangles\":%d"
		         ",\"txd_textures\":%d,\"txd_dummy_textures\":%d"
		         ",\"material_texture_refs\":%d"
		         ",\"material_dummy_texture_refs\":%d"
		         ",\"bounds_min\":[%.9g,%.9g,%.9g]"
		         ",\"bounds_max\":[%.9g,%.9g,%.9g]"
		         ",\"bounds_center\":[%.9g,%.9g,%.9g]"
		         ",\"bounds_radius\":%.9g"
		         ",\"wheels_attached\":%d,\"hidden_atomics_filtered\":%d,"
		         "\"preprocessing\":\"%s\",\"wheel_detail\":\"%s\""
		         ",\"cull\":%d,\"ztest\":%d,\"zwrite\":%d",
		         modelName.c_str(), modelLabel.c_str(),
		         atomicsDff, atomicsRendered,
		         geoStats.geometries, geoStats.materials,
		         geoStats.vertices, geoStats.triangles,
		         texStats.txd_textures, texStats.txd_dummy_textures,
		         texStats.material_texture_refs,
		         texStats.material_dummy_texture_refs,
		         boundsMin.x, boundsMin.y, boundsMin.z,
		         boundsMax.x, boundsMax.y, boundsMax.z,
		         center.x, center.y, center.z, radius,
		         wheelAttached, filtered,
		         (args.filterHidden || wheelAttached) ? "corrected" : "none",
		         wheelDetail.c_str(), args.cull, args.ztest, args.zwrite);
		extra = buf;
	}
	if(skinnedAtomics > 0){
		char sbuf[128];
		snprintf(sbuf, sizeof(sbuf),
		         ",\"skinned_atomics\":%d,\"skin_pipeline\":\"gl3_skin\"",
		         skinnedAtomics);
		extra += sbuf;
	}
	int rc = captureImage(cam, args, extra, target, up);

	world->removeCamera(cam);
	destroyCamera(cam);
	world->removeClump(clump);
	clump->destroy();
	if(wheelClump) wheelClump->destroy();
	world->destroy();
	if(txd) txd->destroy();
	if(wheelTxd) wheelTxd->destroy();
	return rc;
}

// ---------------------------------------------------------------------------
// Synthetic scene helpers
// ---------------------------------------------------------------------------

static Texture*
makeFlatTexture(int w, int h, bool mip,
                const std::function<void(int,int,uint8_t&,uint8_t&,uint8_t&,uint8_t&)> &pix)
{
	int format = Raster::C8888 | Raster::TEXTURE;
	if(mip) format |= Raster::MIPMAP | Raster::AUTOMIPMAP;
	Raster *ras = Raster::create(w, h, 32, format);
	if(!ras) return nil;
	uint8 *p = ras->lock(0, Raster::LOCKWRITE | Raster::LOCKNOFETCH);
	if(p){
		for(int y = 0; y < h; y++)
			for(int x = 0; x < w; x++){
				uint8_t r = 0, g = 0, b = 0, a = 255;
				pix(x, y, r, g, b, a);
				uint8 *q = p + (y * w + x) * 4;
				q[0] = r; q[1] = g; q[2] = b; q[3] = a;
			}
	}
	ras->unlock(0);
	return Texture::create(ras);
}

struct QuadParams
{
	float x0, y0, x1, y1, z;
	float nx, ny, nz;
	uint8_t r, g, b, a;
	Texture *tex;
	float u0, v0, u1, v1;
	float surfAmb, surfSpec, surfDiff;
	bool lit;
};

static void
addQuad(Clump *clump, Frame *root, const QuadParams &q)
{
	// librw's default vertex shader reads an input colour attribute even for
	// unlit geometry; provide opaque-white PRELIT colours so material colour /
	// texture alpha are shaded correctly in synthetic scenes too.
	uint32_t flags = Geometry::POSITIONS | Geometry::MODULATE | Geometry::PRELIT;
	if(q.lit) flags |= Geometry::NORMALS | Geometry::LIGHT;
	if(q.tex) flags |= Geometry::TEXTURED;
	Geometry *geo = Geometry::create(4, 2, flags);
	V3d verts[4] = {
		{q.x0, q.y1, q.z}, {q.x1, q.y1, q.z},
		{q.x1, q.y0, q.z}, {q.x0, q.y0, q.z}
	};
	TexCoords uvs[4] = {
		{q.u0, q.v0}, {q.u1, q.v0}, {q.u1, q.v1}, {q.u0, q.v1}
	};
	for(int i = 0; i < 4; i++){
		geo->morphTargets[0].vertices[i] = verts[i];
		geo->colors[i] = RGBA{255, 255, 255, 255};
		if(q.lit)
			geo->morphTargets[0].normals[i] = V3d{q.nx, q.ny, q.nz};
		if(q.tex)
			geo->texCoords[0][i] = uvs[i];
	}
	geo->triangles[0].v[0] = 0; geo->triangles[0].v[1] = 1; geo->triangles[0].v[2] = 2;
	geo->triangles[0].matId = 0;
	geo->triangles[1].v[0] = 0; geo->triangles[1].v[1] = 2; geo->triangles[1].v[2] = 3;
	geo->triangles[1].matId = 0;

	Material *mat = Material::create();
	mat->color = RGBA{q.r, q.g, q.b, q.a};
	mat->surfaceProps.ambient = q.surfAmb;
	mat->surfaceProps.specular = q.surfSpec;
	mat->surfaceProps.diffuse = q.surfDiff;
	if(q.tex)
		mat->setTexture(q.tex);
	geo->matList.appendMaterial(mat);
	mat->destroy();
	if(q.tex)
		q.tex->destroy();

	geo->calculateBoundingSphere();
	geo->buildMeshes();

	Atomic *a = Atomic::create();
	a->setGeometry(geo, 0);
	geo->destroy();
	a->setFrame(root);
	a->setFlags(Atomic::COLLISIONTEST | Atomic::RENDER);
	clump->addAtomic(a);
}

static void
addMatfxQuad(Clump *clump, Frame *root,
             float x0, float y0, float x1, float y1, float z,
             Texture *baseTex, Texture *envTex, Texture *dualTex,
             uint32 fxType, float envCoef)
{
	uint32 flags = Geometry::POSITIONS | Geometry::MODULATE | Geometry::PRELIT;
	if(baseTex) flags |= Geometry::TEXTURED;
	Geometry *geo = Geometry::create(4, 2, flags);
	V3d verts[4] = {
		{x0, y1, z}, {x1, y1, z}, {x1, y0, z}, {x0, y0, z}
	};
	TexCoords uvs[4] = {{0,0}, {1,0}, {1,1}, {0,1}};
	for(int i = 0; i < 4; i++){
		geo->morphTargets[0].vertices[i] = verts[i];
		geo->colors[i] = RGBA{255, 255, 255, 255};
		if(baseTex) geo->texCoords[0][i] = uvs[i];
	}
	geo->triangles[0].v[0] = 0; geo->triangles[0].v[1] = 1; geo->triangles[0].v[2] = 2;
	geo->triangles[0].matId = 0;
	geo->triangles[1].v[0] = 0; geo->triangles[1].v[1] = 2; geo->triangles[1].v[2] = 3;
	geo->triangles[1].matId = 0;

	Material *mat = Material::create();
	mat->color = RGBA{255, 255, 255, 255};
	mat->surfaceProps.ambient = 0.0f;
	mat->surfaceProps.specular = 0.0f;
	mat->surfaceProps.diffuse = 1.0f;
	if(baseTex) mat->setTexture(baseTex);
	if(fxType != 0){
		MatFX::setEffects(mat, fxType);
		MatFX *mfx = MatFX::get(mat);
		if(fxType == MatFX::ENVMAP){
			mfx->setEnvTexture(envTex);
			mfx->setEnvCoefficient(envCoef);
			mfx->setEnvFBAlpha(false);
		}else if(fxType == MatFX::DUAL){
			mfx->setDualTexture(dualTex);
			mfx->setDualSrcBlend(BLENDSRCALPHA);
			mfx->setDualDestBlend(BLENDINVSRCALPHA);
		}else if(fxType == MatFX::UVTRANSFORM){
			static Matrix uvBase, uvDual;
			uvBase.setIdentity(); uvDual.setIdentity();
			uvBase.pos.x = 0.5f;
			mfx->setUVTransformMatrices(&uvBase, &uvDual);
		}
	}
	geo->matList.appendMaterial(mat);
	mat->destroy();
	geo->calculateBoundingSphere();
	geo->buildMeshes();

	Atomic *a = Atomic::create();
	a->setGeometry(geo, 0);
	geo->destroy();
	a->setFrame(root);
	a->setFlags(Atomic::COLLISIONTEST | Atomic::RENDER);
	if(fxType != 0) MatFX::enableEffects(a);
	clump->addAtomic(a);
}

static Clump*
makeSyntheticClump(World *world, V3d &center, float &radius)
{
	Clump *clump = Clump::create();
	Frame *root = Frame::create();
	clump->setFrame(root);
	world->addClump(clump);
	center.set(0, 0, 0);
	radius = 1.0f;
	return clump;
}

static void
addSceneLights(World *world, const Args &args)
{
	Light *amb = Light::create(Light::AMBIENT);
	amb->setColor(args.ambient[0], args.ambient[1], args.ambient[2]);
	world->addLight(amb);
	Light *dir = Light::create(Light::DIRECTIONAL);
	dir->setColor(args.directional[0], args.directional[1], args.directional[2]);
	dir->setFrame(Frame::create());
	V3d xaxis = {1.0f, 0.0f, 0.0f};
	dir->getFrame()->rotate(&xaxis, args.dirAngle, rw::COMBINEREPLACE);
	world->addLight(dir);
}

static int
runSyntheticAlpha(const Args &args)
{
	World *world = World::create();
	V3d center; float radius;
	Clump *clump = makeSyntheticClump(world, center, radius);
	Frame *root = clump->getFrame();

	QuadParams q1 = {-3.2f, 0.2f, -1.1f, 2.2f, 0.0f, 0,0,1, 220,50,50,255, nil, 0,0,1,1, 1,0,1, false};
	addQuad(clump, root, q1);
	QuadParams q2 = {-1.8f, -0.3f, 0.4f, 1.7f, 0.0f, 0,0,1, 40,80,220,128, nil, 0,0,1,1, 1,0,1, false};
	addQuad(clump, root, q2);
	QuadParams q3 = {0.8f, 0.2f, 2.8f, 2.2f, 0.0f, 0,0,1, 40,200,80,0, nil, 0,0,1,1, 1,0,1, false};
	addQuad(clump, root, q3);
	Texture *atex = makeFlatTexture(8, 8, false, [](int x, int y, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
		bool on = ((x/2 + y/2) & 1) == 0;
		r = 240; g = 220; b = 60; a = on ? 255 : 0;
	});
	if(atex){
		atex->setFilter(Texture::NEAREST);
		atex->setAddressU(Texture::CLAMP);
		atex->setAddressV(Texture::CLAMP);
		QuadParams q4 = {-2.8f, -2.2f, 2.8f, -0.6f, 0.0f, 0,0,1, 255,255,255,255, atex, 0,0,1,1, 1,0,1, false};
		addQuad(clump, root, q4);
	}

	V3d eye = args.customEye ? args.eye : V3d{0,0,6};
	V3d target = args.customTarget ? args.target : V3d{0,0,0};
	V3d up = args.customUp ? args.up : V3d{0,1,0};
	V3d ce, ct, cu;
	Camera *cam = createCamera(args, eye, target, up, ce, ct, cu);
	world->addCamera(cam);
	RGBA bg; bg.red=(args.clear>>16)&0xFF; bg.green=(args.clear>>8)&0xFF; bg.blue=args.clear&0xFF; bg.alpha=255;
	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	SetRenderState(CULLMODE, CULLNONE);
	SetRenderState(ZTESTENABLE, 0);
	SetRenderState(ZWRITEENABLE, 0);
	SetRenderState(ALPHATESTFUNC, ALPHAGREATEREQUAL);
	SetRenderState(ALPHATESTREF, 10);
	SetRenderState(SRCBLEND, BLENDSRCALPHA);
	SetRenderState(DESTBLEND, BLENDINVSRCALPHA);
	world->render();
	cam->endUpdate();
	int rc = captureImage(cam, args, "\"panels\":\"opaque_red,semi_blue,alpha0_green,texture_alpha_cutout\"", target, up);
	world->removeCamera(cam);
	destroyCamera(cam);
	world->removeClump(clump);
	clump->destroy();
	world->destroy();
	return rc;
}

static int
runSyntheticLighting(const Args &args)
{
	World *world = World::create();
	V3d center; float radius;
	Clump *clump = makeSyntheticClump(world, center, radius);
	Frame *root = clump->getFrame();
	QuadParams q1 = {-3.3f, -1.2f, -1.3f, 1.6f, 0.0f, 0,0,1, 220,60,60,255, nil, 0,0,1,1, 0.5f,0.0f,0.9f, true};
	addQuad(clump, root, q1);
	QuadParams q2 = {-1.0f, -1.2f, 1.0f, 1.6f, 0.0f, 0,0.8f,0.6f, 60,220,100,255, nil, 0,0,1,1, 0.5f,0.0f,0.9f, true};
	addQuad(clump, root, q2);
	QuadParams q3 = {1.3f, -1.2f, 3.3f, 1.6f, 0.0f, 0.8f,0.0f,0.6f, 70,110,230,255, nil, 0,0,1,1, 0.5f,0.0f,0.9f, true};
	addQuad(clump, root, q3);
	addSceneLights(world, args);

	V3d eye = args.customEye ? args.eye : V3d{0,0,6};
	V3d target = args.customTarget ? args.target : V3d{0,0,0};
	V3d up = args.customUp ? args.up : V3d{0,1,0};
	V3d ce, ct, cu;
	Camera *cam = createCamera(args, eye, target, up, ce, ct, cu);
	world->addCamera(cam);
	RGBA bg; bg.red=(args.clear>>16)&0xFF; bg.green=(args.clear>>8)&0xFF; bg.blue=args.clear&0xFF; bg.alpha=255;
	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	SetRenderState(CULLMODE, CULLNONE);
	SetRenderState(ZTESTENABLE, 1);
	SetRenderState(ZWRITEENABLE, 1);
	world->render();
	cam->endUpdate();
	int rc = captureImage(cam, args, "\"panels\":\"lit_front,lit_tilt_y,lit_tilt_x\"", target, up);
	world->removeCamera(cam);
	destroyCamera(cam);
	world->removeClump(clump);
	clump->destroy();
	world->destroy();
	return rc;
}

static int
runSyntheticFog(const Args &args)
{
	World *world = World::create();
	V3d center; float radius;
	Clump *clump = makeSyntheticClump(world, center, radius);
	Frame *root = clump->getFrame();
	QuadParams qs[4] = {
		{-3.2f, -1.5f, -1.6f, 1.5f,  2.0f, 0,0,1, 255,255,255,255, nil, 0,0,1,1, 1,0,1, false},
		{-1.2f, -1.5f,  0.4f, 1.5f,  0.0f, 0,0,1, 255,80,80,255, nil, 0,0,1,1, 1,0,1, false},
		{ 0.8f, -1.5f,  2.4f, 1.5f, -2.0f, 0,0,1, 80,255,80,255, nil, 0,0,1,1, 1,0,1, false},
		{ 2.8f, -1.5f,  4.4f, 1.5f, -4.0f, 0,0,1, 80,80,255,255, nil, 0,0,1,1, 1,0,1, false},
	};
	for(int i = 0; i < 4; i++) addQuad(clump, root, qs[i]);

	V3d eye = args.customEye ? args.eye : V3d{0,0,6};
	V3d target = args.customTarget ? args.target : V3d{0,0,0};
	V3d up = args.customUp ? args.up : V3d{0,1,0};
	V3d ce, ct, cu;
	Camera *cam = createCamera(args, eye, target, up, ce, ct, cu);
	world->addCamera(cam);
	RGBA bg; bg.red=(args.clear>>16)&0xFF; bg.green=(args.clear>>8)&0xFF; bg.blue=args.clear&0xFF; bg.alpha=255;
	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	SetRenderState(CULLMODE, CULLNONE);
	SetRenderState(ZTESTENABLE, 1);
	SetRenderState(ZWRITEENABLE, 1);
	SetRenderState(FOGENABLE, 1);
	RGBA fc; fc.red=(args.fogColor>>16)&0xFF; fc.green=(args.fogColor>>8)&0xFF; fc.blue=args.fogColor&0xFF; fc.alpha=255;
	SetRenderState(FOGCOLOR, packRWColor(fc));
	world->render();
	cam->endUpdate();
	int rc = captureImage(cam, args, "\"panels\":\"z2,z0,z-2,z-4\"", target, up);
	world->removeCamera(cam);
	destroyCamera(cam);
	world->removeClump(clump);
	clump->destroy();
	world->destroy();
	return rc;
}

static int
runSyntheticMip(const Args &args)
{
	World *world = World::create();
	V3d center; float radius;
	Clump *clump = makeSyntheticClump(world, center, radius);
	Frame *root = clump->getFrame();
	struct Panel { const char *name; int filter; int addr; float cx, cy; };
	Panel panels[4] = {
		{"nearest_wrap", Texture::NEAREST, Texture::WRAP, -1.5f,  1.4f},
		{"linear_clamp", Texture::LINEAR, Texture::CLAMP, 1.5f,  1.4f},
		{"mipnearest_wrap", Texture::MIPNEAREST, Texture::WRAP, -1.5f, -1.4f},
		{"miplinear_clamp", Texture::MIPLINEAR, Texture::CLAMP, 1.5f, -1.4f},
	};
	for(int i = 0; i < 4; i++){
		Texture *tex = makeFlatTexture(64, 64, true, [](int x, int y, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
			int cx = x / 8, cy = y / 8;
			int c = (cx + cy) & 3;
			switch(c){
			case 0: r = 230; g = 40; b = 40; break;
			case 1: r = 40; g = 210; b = 60; break;
			case 2: r = 50; g = 80; b = 230; break;
			default: r = 235; g = 225; b = 60; break;
			}
			a = 255;
		});
		if(!tex) continue;
		tex->setFilter((Texture::FilterMode)panels[i].filter);
		tex->setAddressU((Texture::Addressing)panels[i].addr);
		tex->setAddressV((Texture::Addressing)panels[i].addr);
		float cx = panels[i].cx, cy = panels[i].cy, hs = 1.15f;
		QuadParams q = {cx-hs, cy-hs, cx+hs, cy+hs, 0.0f, 0,0,1, 255,255,255,255, tex,
		                0.0f, 0.0f, 2.0f, 2.0f, 1,0,1, false};
		addQuad(clump, root, q);
	}
	V3d eye = args.customEye ? args.eye : V3d{0,0,6};
	V3d target = args.customTarget ? args.target : V3d{0,0,0};
	V3d up = args.customUp ? args.up : V3d{0,1,0};
	V3d ce, ct, cu;
	Camera *cam = createCamera(args, eye, target, up, ce, ct, cu);
	world->addCamera(cam);
	RGBA bg; bg.red=(args.clear>>16)&0xFF; bg.green=(args.clear>>8)&0xFF; bg.blue=args.clear&0xFF; bg.alpha=255;
	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	SetRenderState(CULLMODE, CULLNONE);
	SetRenderState(ZTESTENABLE, 0);
	SetRenderState(ZWRITEENABLE, 0);
	world->render();
	cam->endUpdate();
	int rc = captureImage(cam, args,
		"\"panels\":\"nearest_wrap,linear_clamp,mipnearest_wrap,miplinear_clamp\"", target, up);
	world->removeCamera(cam);
	destroyCamera(cam);
	world->removeClump(clump);
	clump->destroy();
	world->destroy();
	return rc;
}

static int
runSyntheticMatfxEnv(const Args &args)
{
	World *world = World::create();
	V3d center; float radius;
	Clump *clump = makeSyntheticClump(world, center, radius);
	Frame *root = clump->getFrame();

	// Panel 0: ENVMAP (supported by librw gl3matfx): base 64 grey +
	// coefficient 0.5 * env (128,64,0) => expected (128,96,64).
	Texture *base0 = makeFlatTexture(8, 8, false, [](int, int, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
		r = 64; g = 64; b = 64; a = 255;
	});
	Texture *env0 = makeFlatTexture(16, 16, false, [](int, int, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
		r = 128; g = 64; b = 0; a = 255;
	});
	if(base0 && env0){
		base0->setFilter(Texture::NEAREST); base0->setAddressU(Texture::CLAMP); base0->setAddressV(Texture::CLAMP);
		env0->setFilter(Texture::NEAREST); env0->setAddressU(Texture::CLAMP); env0->setAddressV(Texture::CLAMP);
		addMatfxQuad(clump, root, -3.4f, -1.4f, -1.2f, 1.4f, 0.0f,
		             base0, env0, nil, MatFX::ENVMAP, 0.5f);
	}
	// Panel 1: DUAL — librw gl3matfx only implements ENVMAP and falls back
	// to the default shader (base texture only) for DUAL/UVTRANSFORM.
	Texture *base1 = makeFlatTexture(8, 8, false, [](int, int, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
		r = 40; g = 80; b = 40; a = 255;
	});
	Texture *dual1 = makeFlatTexture(8, 8, false, [](int, int, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
		r = 0; g = 0; b = 120; a = 255;
	});
	if(base1 && dual1){
		base1->setFilter(Texture::NEAREST); base1->setAddressU(Texture::CLAMP); base1->setAddressV(Texture::CLAMP);
		dual1->setFilter(Texture::NEAREST); dual1->setAddressU(Texture::CLAMP); dual1->setAddressV(Texture::CLAMP);
		addMatfxQuad(clump, root, -1.1f, -1.4f, 1.1f, 1.4f, 0.0f,
		             base1, nil, dual1, MatFX::DUAL, 0.0f);
	}
	// Panel 2: UVTRANSFORM — same GL3 fallback (base texture only; transform
	// is not applied by librw gl3matfx).
	Texture *base2 = makeFlatTexture(8, 8, false, [](int, int, uint8_t &r, uint8_t &g, uint8_t &b, uint8_t &a){
		r = 80; g = 40; b = 80; a = 255;
	});
	if(base2){
		base2->setFilter(Texture::NEAREST); base2->setAddressU(Texture::CLAMP); base2->setAddressV(Texture::CLAMP);
		addMatfxQuad(clump, root, 1.2f, -1.4f, 3.4f, 1.4f, 0.0f,
		             base2, nil, nil, MatFX::UVTRANSFORM, 0.0f);
	}
	if(base0) base0->destroy();
	if(env0) env0->destroy();
	if(base1) base1->destroy();
	if(dual1) dual1->destroy();
	if(base2) base2->destroy();

	V3d eye = args.customEye ? args.eye : V3d{0, 0, 6};
	V3d target = args.customTarget ? args.target : V3d{0, 0, 0};
	V3d up = args.customUp ? args.up : V3d{0, 1, 0};
	V3d ce, ct, cu;
	Camera *cam = createCamera(args, eye, target, up, ce, ct, cu);
	world->addCamera(cam);
	RGBA bg; bg.red=(args.clear>>16)&0xFF; bg.green=(args.clear>>8)&0xFF; bg.blue=args.clear&0xFF; bg.alpha=255;
	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	SetRenderState(CULLMODE, CULLNONE);
	SetRenderState(ZTESTENABLE, 0);
	SetRenderState(ZWRITEENABLE, 0);
	world->render();
	cam->endUpdate();
	int rc = captureImage(cam, args,
		"\"panels\":\"matfx_env,matfx_dual_gl3_fallback,matfx_uvtransform_gl3_fallback\","
		"\"expected_matfx_env_rgb\":[128,96,64]"
		",\"expected_dual_fallback_rgb\":[40,80,40]"
		",\"expected_uvtransform_fallback_rgb\":[80,40,80]"
		",\"gl3_matfx_supported\":\"ENVMAP only\"", target, up);
	world->removeCamera(cam);
	destroyCamera(cam);
	world->removeClump(clump);
	clump->destroy();
	world->destroy();
	return rc;
}

static void
im2dVertex(RWDEVICE::Im2DVertex &v, float x, float y, float recipZ, uint8_t r, uint8_t g, uint8_t b, uint8_t a)
{
	v.setScreenX(x);
	v.setScreenY(y);
	v.setScreenZ(im2d::GetNearZ());
	v.setRecipCameraZ(recipZ);
	v.setColor(r, g, b, a);
	v.setU(0.0f, recipZ);
	v.setV(0.0f, recipZ);
}

static int
runSyntheticIm2dCharset(const Args &args)
{
	World *world = World::create();
	V3d eye = {0,0,5}, target = {0,0,0}, up = {0,1,0};
	V3d ce, ct, cu;
	Camera *cam = createCamera(args, eye, target, up, ce, ct, cu);
	world->addCamera(cam);
	RGBA bg; bg.red=(args.clear>>16)&0xFF; bg.green=(args.clear>>8)&0xFF; bg.blue=args.clear&0xFF; bg.alpha=255;
	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	SetRenderState(CULLMODE, CULLNONE);
	SetRenderState(ZTESTENABLE, 0);
	SetRenderState(ZWRITEENABLE, 0);
	SetRenderStatePtr(TEXTURERASTER, nil);
	SetRenderState(SRCBLEND, BLENDSRCALPHA);
	SetRenderState(DESTBLEND, BLENDINVSRCALPHA);
	SetRenderState(VERTEXALPHA, 1);
	SetRenderState(ALPHATESTFUNC, ALPHAALWAYS);

	float recipZ = 1.0f / cam->nearPlane;
	// Triangle list rectangle helper (two triangles).
	auto rect = [&](float x0, float y0, float x1, float y1, uint8_t r, uint8_t g, uint8_t b, uint8_t a){
		RWDEVICE::Im2DVertex v[6];
		im2dVertex(v[0], x0, y0, recipZ, r,g,b,a);
		im2dVertex(v[1], x1, y0, recipZ, r,g,b,a);
		im2dVertex(v[2], x1, y1, recipZ, r,g,b,a);
		im2dVertex(v[3], x0, y0, recipZ, r,g,b,a);
		im2dVertex(v[4], x1, y1, recipZ, r,g,b,a);
		im2dVertex(v[5], x0, y1, recipZ, r,g,b,a);
		im2d::RenderPrimitive(PRIMTYPETRILIST, v, 6);
	};
	rect(8.0f, 8.0f, 74.0f, 52.0f, 230, 120, 30, 255);
	rect(40.0f, 20.0f, 110.0f, 66.0f, 30, 140, 230, 128);
	// Line strip rectangle outline.
	RWDEVICE::Im2DVertex line[2];
	im2dVertex(line[0], 12.0f, 100.0f, recipZ, 245, 230, 80, 255);
	im2dVertex(line[1], 148.0f, 90.0f, recipZ, 245, 230, 80, 255);
	im2d::RenderPrimitive(PRIMTYPELINELIST, line, 2);

	bool charsetOpen = Charset::open();
	Charset *charset = nil;
	if(charsetOpen){
		RGBA fg = {245, 245, 255, 255};
		RGBA cbg = {0, 0, 0, 0};
		charset = Charset::create(&fg, &cbg);
		if(charset){
			charset->print("Vine City GL3", 10, 72, 0);
			charset->print("im2d 0123!", 10, 90, 0);
		}
	}
	cam->endUpdate();
	int rc = captureImage(cam, args,
		"\"elements\":\"im2d_rects,im2d_line,charset_text\"", target, up);
	if(charset) charset->destroy();
	if(charsetOpen) Charset::close();
	world->removeCamera(cam);
	destroyCamera(cam);
	world->destroy();
	return rc;
}

// ---------------------------------------------------------------------------
// Entry point
// ---------------------------------------------------------------------------

int
main(int argc, char **argv)
{
	Args args;
	if(!parseArgs(argc, argv, args))
		return 2;

	// Prefer a real display if present; otherwise SDL2's offscreen EGL driver.
	if(!getenv("SDL_VIDEODRIVER") && !getenv("DISPLAY") && !getenv("WAYLAND_DISPLAY"))
		setenv("SDL_VIDEODRIVER", "offscreen", 1);

	if(!Engine::init()){
		fprintf(stderr, "render_capture: Engine::init failed\n");
		return 1;
	}
	registerMeshPlugin();
	registerNativeDataPlugin();
	registerAtomicRightsPlugin();
	registerMaterialRightsPlugin();
	registerSkinPlugin();
	registerUserDataPlugin();
	registerHAnimPlugin();
	registerMatFXPlugin();
	registerUVAnimPlugin();

	SDL_Window *window = nil;
	EngineOpenParams params;
	memset(&params, 0, sizeof(params));
	params.window = &window;
	params.fullscreen = 0;
	params.width = args.width;
	params.height = args.height;
	params.windowtitle = "librw render oracle";

	if(!Engine::open(&params)){
		fprintf(stderr, "render_capture: Engine::open failed\n");
		return 1;
	}
	if(!Engine::start()){
		fprintf(stderr, "render_capture: Engine::start failed (GL context/init)\n");
		return 1;
	}
	Texture::setLoadTextures(0);
	Texture::setCreateDummies(1);

	int rc = 0;
	std::string sc = args.scenario;
	if(sc == "synthetic_alpha") rc = runSyntheticAlpha(args);
	else if(sc == "synthetic_lighting") rc = runSyntheticLighting(args);
	else if(sc == "synthetic_fog") rc = runSyntheticFog(args);
	else if(sc == "synthetic_mip") rc = runSyntheticMip(args);
	else if(sc == "synthetic_matfx_env") rc = runSyntheticMatfxEnv(args);
	else if(sc == "synthetic_im2d_charset") rc = runSyntheticIm2dCharset(args);
	else if(!sc.empty()){
		fprintf(stderr, "render_capture: unknown scenario %s\n", sc.c_str());
		rc = 2;
	}else
		rc = runModel(args);

	Engine::stop();
	Engine::close();
	Engine::term();
	return rc;
}
