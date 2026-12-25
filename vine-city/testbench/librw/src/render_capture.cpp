/*
 * librw GL3 offscreen reference renderer / screenshot capture.
 *
 * Build against librw with -DRW_GL3 -DLIBRW_SDL2 (see build.sh --render).
 * Uses SDL2's "offscreen" video driver (EGL + Mesa llvmpipe when no display is
 * available) so no X11/Wayland server is required.
 *
 * Usage:
 *   render_capture --dff FILE [--txd FILE] --out OUT.ppm
 *                  [--width 320 --height 240] [--view front34|rear34|top]
 *                  [--focal 2.1] [--near 0.5] [--far 200]
 *                  [--meta OUT.json] [--clear 1b222c]
 */
#include <rw.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <set>
#include <string>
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

static TexDictionary*
loadTXD(const std::string &path)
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

struct Args
{
	std::string dff, txd, out, meta, view = "front34";
	int width = 320, height = 240;
	float focal = 2.1f;
	float nearPlane = 0.5f;
	float farPlane = 200.0f;
	uint32_t clear = 0x1b222c;
	bool clumpviewFrame = false;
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
		else if(s == "--out") a.out = need();
		else if(s == "--meta") a.meta = need();
		else if(s == "--view") a.view = need();
		else if(s == "--width") a.width = atoi(need().c_str());
		else if(s == "--height") a.height = atoi(need().c_str());
		else if(s == "--focal") a.focal = (float)atof(need().c_str());
		else if(s == "--near") a.nearPlane = (float)atof(need().c_str());
		else if(s == "--far") a.farPlane = (float)atof(need().c_str());
		else if(s == "--clear") a.clear = (uint32_t)strtoul(need().c_str(), nil, 16);
		else if(s == "--clumpview-frame") a.clumpviewFrame = true;
		else if(s == "--help" || s == "-h"){
			fprintf(stderr,
				"usage: render_capture --dff FILE [--txd FILE] --out OUT.ppm\n"
				"       [--width W --height H] [--view front34|rear34|top]\n"
				"       [--focal F] [--near N] [--far F] [--meta FILE]\n"
				"       [--clear RRGGBB] [--clumpview-frame]\n");
			exit(0);
		}else{
			fprintf(stderr, "render_capture: unknown argument %s\n", s.c_str());
			return false;
		}
	}
	if(a.dff.empty() || a.out.empty()){
		fprintf(stderr, "render_capture: --dff and --out are required\n");
		return false;
	}
	if(a.width <= 0 || a.height <= 0){
		fprintf(stderr, "render_capture: bad size %dx%d\n", a.width, a.height);
		return false;
	}
	return true;
}

static void
clumpWorldBounds(Clump *clump, V3d &center, float &radius)
{
	// Match Vine mesh_lib::compute_bounds: bbox of world-transformed base
	// morph vertices, center = bbox midpoint, radius = half-diagonal.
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
		center.set(0,0,0);
		radius = 1.0f;
		return;
	}
	center = scale(add(mn, mx), 0.5f);
	V3d d = scale(sub(mx, mn), 0.5f);
	radius = length(d);
	if(radius < 0.001f) radius = 1.0f;
}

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

	TexDictionary *txd = nil;
	if(!args.txd.empty()){
		txd = loadTXD(args.txd);
		if(txd){
			// Bring PC D3D8/D3D9 rasters onto the GL3 platform.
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
			TexDictionary::setCurrent(txd);
		}
	}

	Clump *clump = loadDFF(args.dff);
	TexDictionary::setCurrent(nil);
	if(!clump){
		if(txd) txd->destroy();
		Engine::stop(); Engine::close(); Engine::term();
		return 1;
	}

	World *world = World::create();

	Light *amb = Light::create(Light::AMBIENT);
	amb->setColor(0.4f, 0.4f, 0.4f);
	world->addLight(amb);
	Light *dir = Light::create(Light::DIRECTIONAL);
	dir->setColor(0.7f, 0.7f, 0.7f);
	dir->setFrame(Frame::create());
	V3d xaxis = {1.0f, 0.0f, 0.0f};
	dir->getFrame()->rotate(&xaxis, 150.0f, rw::COMBINEREPLACE);
	world->addLight(dir);

	world->addClump(clump);

	V3d center;
	float radius;
	clumpWorldBounds(clump, center, radius);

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

	Camera *cam = Camera::create();
	cam->setFrame(Frame::create());
	cam->frameBuffer = Raster::create(args.width, args.height, 0, Raster::CAMERA);
	cam->zBuffer = Raster::create(args.width, args.height, 0, Raster::ZBUFFER);
	world->addCamera(cam);

	V2d vw;
	float aspect = (float)args.width / (float)args.height;
	vw.x = aspect / args.focal;
	vw.y = 1.0f / args.focal;
	cam->setViewWindow(&vw);
	cam->setNearPlane(args.nearPlane);
	cam->setFarPlane(args.farPlane);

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

	RGBA bg;
	bg.red = (args.clear >> 16) & 0xFF;
	bg.green = (args.clear >> 8) & 0xFF;
	bg.blue = args.clear & 0xFF;
	bg.alpha = 0xFF;

	cam->clear(&bg, Camera::CLEARIMAGE | Camera::CLEARZ);
	cam->beginUpdate();
	world->render();
	cam->endUpdate();

	Image *img = cam->frameBuffer->toImage();
	if(!img){
		fprintf(stderr, "render_capture: framebuffer readback failed\n");
		return 1;
	}
	if(img->depth != 24 && img->depth != 32){
		fprintf(stderr, "render_capture: unexpected image depth %d\n", img->depth);
		return 1;
	}

	std::vector<uint8_t> rgb((size_t)args.width * args.height * 3);
	uint64_t hash = 1469598103934665603ULL;
	std::set<uint32_t> colors;
	uint32_t nonBg = 0;
	uint8_t bgR = (args.clear >> 16) & 0xFF;
	uint8_t bgG = (args.clear >> 8) & 0xFF;
	uint8_t bgB = args.clear & 0xFF;
	for(int y = 0; y < args.height; y++){
		uint8_t *row = img->pixels + (size_t)y * img->stride;
		for(int x = 0; x < args.width; x++){
			uint8_t r = row[0], g = row[1], b = row[2];
			row += img->bpp;
			size_t o = ((size_t)y * args.width + x) * 3;
			rgb[o] = r; rgb[o+1] = g; rgb[o+2] = b;
			hash = fnv1a(&rgb[o], 1, hash);
			hash = fnv1a(&rgb[o+1], 1, hash);
			hash = fnv1a(&rgb[o+2], 1, hash);
			colors.insert(((uint32_t)r<<16)|((uint32_t)g<<8)|b);
			if(r != bgR || g != bgG || b != bgB) nonBg++;
		}
	}
	img->destroy();

	std::ofstream out(args.out, std::ios::binary);
	if(!out){
		fprintf(stderr, "render_capture: cannot write %s\n", args.out.c_str());
		return 1;
	}
	char hdr[64];
	snprintf(hdr, sizeof(hdr), "P6\n%d %d\n255\n", args.width, args.height);
	out.write(hdr, strlen(hdr));
	out.write((const char*)rgb.data(), rgb.size());
	out.close();

	char hashhex[32];
	snprintf(hashhex, sizeof(hashhex), "%016llx", (unsigned long long)hash);
	printf("{\"output\":\"%s\",\"width\":%d,\"height\":%d,\"view\":\"%s\","
	       "\"fnv1a64\":\"%s\",\"non_background_pixels\":%u,"
	       "\"unique_colors\":%zu,\"eye\":[%.9g,%.9g,%.9g],"
	       "\"target\":[%.9g,%.9g,%.9g],\"up\":[%.9g,%.9g,%.9g],"
	       "\"focal\":%.9g,\"near\":%.9g,\"far\":%.9g}\n",
	       args.out.c_str(), args.width, args.height, args.view.c_str(), hashhex,
	       nonBg, colors.size(),
	       eye.x, eye.y, eye.z, target.x, target.y, target.z, up.x, up.y, up.z,
	       args.focal, args.nearPlane, args.farPlane);
	if(!args.meta.empty()){
		std::ofstream mf(args.meta);
		char buf[1024];
		if(mf){
			snprintf(buf, sizeof(buf),
			         "{\"width\":%d,\"height\":%d,\"view\":\"%s\","
			         "\"fnv1a64\":\"%s\",\"non_background_pixels\":%u,"
			         "\"unique_colors\":%zu,\"eye\":[%.9g,%.9g,%.9g],"
			         "\"target\":[%.9g,%.9g,%.9g],\"up\":[%.9g,%.9g,%.9g],"
			         "\"focal\":%.9g,\"near\":%.9g,\"far\":%.9g,"
			         "\"clear\":\"%06x\"}\n",
			         args.width, args.height, args.view.c_str(), hashhex,
			         nonBg, colors.size(),
			         eye.x, eye.y, eye.z, target.x, target.y, target.z,
			         up.x, up.y, up.z, args.focal, args.nearPlane, args.farPlane,
			         args.clear);
			mf << buf;
		}
	}

	// Cleanup in reverse order.
	world->removeCamera(cam);
	if(cam->frameBuffer){ cam->frameBuffer->destroy(); cam->frameBuffer = nil; }
	if(cam->zBuffer){ cam->zBuffer->destroy(); cam->zBuffer = nil; }
	cam->setFrame(nil);
	if(cf) cf->destroy();
	cam->destroy();

	world->removeClump(clump);
	clump->destroy();
	world->destroy();
	if(txd) txd->destroy();

	Engine::stop();
	Engine::close();
	Engine::term();
	return 0;
}
