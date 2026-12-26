/*
 * librw oracle harness (NULL platform)
 *
 * Loads DFF clumps and TXD dictionaries through the reference librw code
 * (read-only clone, compiled with -DRW_NULL) and emits deterministic JSON with
 * exact values and/or hashes for downstream parity work.
 *
 * Usage:
 *   librw_dump [--txd FILE] [--dff FILE] [--pair DFF,TXD]
 *              [--out FILE] [--values] [--raw-chunks] [--pretty|--compact]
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
#include <unordered_set>
#include <utility>
#include <vector>

using namespace rw;

// ---------------------------------------------------------------------------
// FNV-1a 64-bit hash + JSON writer
// ---------------------------------------------------------------------------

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
hex64(uint64_t v)
{
	char buf[32];
	snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)v);
	return buf;
}

static std::string
hex32(uint32_t v)
{
	char buf[32];
	snprintf(buf, sizeof(buf), "0x%08x", v);
	return buf;
}

struct Hasher
{
	uint64_t h;
	Hasher() : h(1469598103934665603ULL) {}
	void bytes(const void *p, size_t n){ h = fnv1a(p, n, h); }
	void u8v(uint8_t v){ bytes(&v, 1); }
	void u16v(uint16_t v){ uint8_t b[2] = {(uint8_t)v, (uint8_t)(v>>8)}; bytes(b,2); }
	void u32v(uint32_t v){ uint8_t b[4] = {(uint8_t)v, (uint8_t)(v>>8), (uint8_t)(v>>16), (uint8_t)(v>>24)}; bytes(b,4); }
	void i32v(int32_t v){ u32v((uint32_t)v); }
	void f32v(float f){ uint32_t v; memcpy(&v, &f, 4); u32v(v); }
	void v3(const V3d &v){ f32v(v.x); f32v(v.y); f32v(v.z); }
	std::string str() const { return hex64(h); }
};

static std::string
f32fmt(float f)
{
	if(std::isnan(f) || std::isinf(f))
		return "null";
	char buf[64];
	snprintf(buf, sizeof(buf), "%.9g", (double)f);
	// Avoid -0
	if(strcmp(buf, "-0") == 0)
		return "0";
	return buf;
}

static std::string
jsonEscape(const std::string &s)
{
	std::string out;
	out.reserve(s.size()+2);
	out += '"';
	for(unsigned char c : s){
		switch(c){
		case '"': out += "\\\""; break;
		case '\\': out += "\\\\"; break;
		case '\n': out += "\\n"; break;
		case '\r': out += "\\r"; break;
		case '\t': out += "\\t"; break;
		case '\b': out += "\\b"; break;
		case '\f': out += "\\f"; break;
		default:
			if(c < 0x20){
				char b[8]; snprintf(b, sizeof(b), "\\u%04x", c); out += b;
			}else
				out += (char)c;
		}
	}
	out += '"';
	return out;
}

static std::string
cstrFixed(const char *s, size_t maxlen)
{
	size_t n = 0;
	while(n < maxlen && s[n] != '\0')
		n++;
	return std::string(s, n);
}

struct JsonWriter
{
	std::string out;
	bool pretty;
	bool firstStack[64];
	bool expecting;
	int depth;
	JsonWriter(bool p = true) : pretty(p), expecting(false), depth(0) { firstStack[0] = true; }

	void indent(int d){
		if(!pretty) return;
		out.append(d*2, ' ');
	}
	void preValue(){
		if(expecting){
			expecting = false;
			return;
		}
		if(depth > 0){
			if(!firstStack[depth])
				out += pretty ? ",\n" : ",";
			else{
				if(pretty) out += '\n';
				firstStack[depth] = false;
			}
			indent(depth);
		}
	}
	void rawValue(const std::string &s){ preValue(); out += s; }
	void beginObj(){ rawValue("{"); depth++; firstStack[depth] = true; }
	void endObj(){
		bool empty = firstStack[depth];
		if(pretty && !empty){ out += '\n'; indent(depth-1); }
		depth--;
		out += '}';
	}
	void beginArr(){ rawValue("["); depth++; firstStack[depth] = true; }
	void endArr(){
		bool empty = firstStack[depth];
		if(pretty && !empty){ out += '\n'; indent(depth-1); }
		depth--;
		out += ']';
	}
	void key(const char *k){
		if(depth > 0){
			if(!firstStack[depth])
				out += pretty ? ",\n" : ",";
			else{
				if(pretty) out += '\n';
				firstStack[depth] = false;
			}
			indent(depth);
		}
		out += jsonEscape(k);
		out += pretty ? ": " : ":";
		expecting = true;
	}
	void str(const std::string &s){ rawValue(jsonEscape(s)); }
	void cstr(const char *s){ str(std::string(s)); }
	void boolean(bool b){ rawValue(b ? "true" : "false"); }
	void nullv(){ rawValue("null"); }
	void i64(int64_t v){ char b[32]; snprintf(b,sizeof(b),"%lld",(long long)v); rawValue(b); }
	void u64(uint64_t v){ char b[32]; snprintf(b,sizeof(b),"%llu",(unsigned long long)v); rawValue(b); }
	void f32(float f){ rawValue(f32fmt(f)); }
	void numStr(const std::string &s){ rawValue(s); }
	void keyStr(const char *k, const std::string &s){ key(k); str(s); }
	void keyCStr(const char *k, const char *s){ key(k); str(std::string(s)); }
	void keyBool(const char *k, bool b){ key(k); boolean(b); }
	void keyNull(const char *k){ key(k); nullv(); }
	void keyI(const char *k, int64_t v){ key(k); i64(v); }
	void keyU(const char *k, uint64_t v){ key(k); u64(v); }
	void keyF(const char *k, float v){ key(k); f32(v); }
};

// ---------------------------------------------------------------------------
// Raw RenderWare chunk scanner (independent of librw's object model)
// ---------------------------------------------------------------------------

struct RawChunk
{
	uint32_t type = 0;
	uint32_t length = 0;
	uint32_t libid = 0;
	uint32_t version = 0;
	uint32_t build = 0;
	size_t absOff = 0;
	size_t payloadOff = 0;
	size_t payloadLen = 0;
	uint64_t payloadHash = 0;
	std::vector<RawChunk> children;
	bool container = false;
	bool bad = false;
};

static uint32_t
rdU32(const std::vector<uint8_t> &b, size_t off)
{
	return (uint32_t)b[off] | ((uint32_t)b[off+1]<<8) |
	       ((uint32_t)b[off+2]<<16) | ((uint32_t)b[off+3]<<24);
}

static void
unpackLibid(uint32_t libid, uint32_t &ver, uint32_t &build)
{
	if(libid & 0xFFFF0000){
		ver = (((libid >> 14) & 0x3FF00) + 0x30000) | ((libid >> 16) & 0x3F);
		build = libid & 0xFFFF;
	}else{
		ver = libid << 8;
		build = 0;
	}
}

static bool
isContainerType(uint32_t t)
{
	switch(t){
	case ID_EXTENSION:
	case ID_CLUMP:
	case ID_FRAMELIST:
	case ID_GEOMETRYLIST:
	case ID_GEOMETRY:
	case ID_ATOMIC:
	case ID_MATLIST:
	case ID_MATERIAL:
	case ID_TEXTURE:
	case ID_TEXDICTIONARY:
	case ID_TEXTURENATIVE:
	case 0x0B: // World
	case 0x05: // Camera
	case 0x12: // Light
		return true;
	default:
		return false;
	}
}

static bool
parseRawChunk(const std::vector<uint8_t> &b, size_t off, size_t end, RawChunk &c)
{
	if(off + 12 > end)
		return false;
	c.absOff = off;
	c.type = rdU32(b, off);
	c.length = rdU32(b, off + 4);
	c.libid = rdU32(b, off + 8);
	unpackLibid(c.libid, c.version, c.build);
	c.payloadOff = off + 12;
	if(c.payloadOff + (size_t)c.length > end){
		c.payloadLen = end > c.payloadOff ? end - c.payloadOff : 0;
		c.bad = true;
	}else
		c.payloadLen = c.length;
	c.payloadHash = fnv1a(b.data() + c.payloadOff, c.payloadLen);
	c.container = isContainerType(c.type);
	if(c.container && !c.bad){
		size_t p = c.payloadOff;
		size_t cend = c.payloadOff + c.payloadLen;
		while(p + 12 <= cend){
			RawChunk child;
			if(!parseRawChunk(b, p, cend, child))
				break;
			if(child.payloadOff + child.payloadLen <= p)
				break;
			if(child.type == 0)
				break;
			c.children.push_back(child);
			p = child.payloadOff + child.payloadLen;
		}
	}
	return true;
}

static const char *
rawChunkName(uint32_t t)
{
	switch(t){
	case 0x00: return "NAOBJECT";
	case 0x01: return "STRUCT";
	case 0x02: return "STRING";
	case 0x03: return "EXTENSION";
	case 0x05: return "CAMERA";
	case 0x06: return "TEXTURE";
	case 0x07: return "MATERIAL";
	case 0x08: return "MATLIST";
	case 0x0B: return "WORLD";
	case 0x0D: return "MATRIX";
	case 0x0E: return "FRAMELIST";
	case 0x0F: return "GEOMETRY";
	case 0x10: return "CLUMP";
	case 0x12: return "LIGHT";
	case 0x14: return "ATOMIC";
	case 0x15: return "TEXTURENATIVE";
	case 0x16: return "TEXDICTIONARY";
	case 0x18: return "IMAGE";
	case 0x1A: return "GEOMETRYLIST";
	case 0x1B: return "ANIMANIMATION";
	case 0x1F: return "RIGHTTORENDER";
	case 0x2B: return "UVANIMDICT";
	case 0x105: return "MORPH_PLG";
	case 0x110: return "SKYMIPMAP_PLG";
	case 0x116: return "SKIN_PLG";
	case 0x11E: return "HANIM_PLG";
	case 0x11F: return "USERDATA_PLG";
	case 0x120: return "MATFX_PLG";
	case 0x127: return "ANISOTROPY_PLG";
	case 0x135: return "UVANIMATION_PLG";
	case 0x50E: return "BINMESH_PLG";
	case 0x510: return "NATIVEDATA_PLG";
	case 0x511: return "VERTEXFMT_PLG";
	case 0x0253F2F8: return "2DFX_PLG";
	case 0x0253F2F9: return "EXTRACOLORS_PLG";
	case 0x0253F2FA: return "COLLISION_PLG";
	case 0x0253F2FE: return "NODENAME_PLG";
	default: return "UNKNOWN";
	}
}

static std::string
chunkPathName(uint32_t t)
{
	char buf[64];
	snprintf(buf, sizeof(buf), "%s(0x%x)", rawChunkName(t), t);
	return buf;
}

static bool
isExtensionType(uint32_t t)
{
	if(t == 0x50E || t == 0x510 || t == 0x511)
		return true;
	if(t == 0x0253F2F8 || t == 0x0253F2F9 || t == 0x0253F2FA || t == 0x0253F2FE)
		return true;
	if(t == ID_SKIN || t == ID_HANIM || t == ID_USERDATA || t == ID_MATFX ||
	   t == ID_UVANIMATION || t == ID_RIGHTTORENDER || t == ID_ANISOT)
		return true;
	// Core toolkit / world plugin chunk range
	if(t >= 0x0101 && t <= 0x02FF)
		return true;
	return false;
}

// ---------------------------------------------------------------------------
// Raw DFF frame names/parents (NodeName extension chunk) and raw frame layout
// ---------------------------------------------------------------------------

struct RawFrameInfo
{
	int32_t parent = -1;
	std::string name;
};

static bool
findRawChild(const RawChunk &parent, uint32_t type, const RawChunk *&out)
{
	for(const RawChunk &c : parent.children)
		if(c.type == type){
			out = &c;
			return true;
		}
	return false;
}

static void
extractRawFrameInfo(const std::vector<uint8_t> &bytes, const RawChunk &clump,
                    std::vector<RawFrameInfo> &frames,
                    uint32_t &rawNumAtomics, uint32_t &rawNumLights, uint32_t &rawNumCameras)
{
	frames.clear();
	rawNumAtomics = rawNumLights = rawNumCameras = 0;
	const RawChunk *st = nullptr;
	if(!findRawChild(clump, ID_STRUCT, st))
		return;
	if(st->payloadLen >= 4)
		rawNumAtomics = rdU32(bytes, st->payloadOff);
	if(st->version > 0x33000 && st->payloadLen >= 12){
		rawNumLights = rdU32(bytes, st->payloadOff + 4);
		rawNumCameras = rdU32(bytes, st->payloadOff + 8);
	}
	const RawChunk *fl = nullptr;
	if(!findRawChild(clump, ID_FRAMELIST, fl))
		return;
	const RawChunk *fs = nullptr;
	if(!findRawChild(*fl, ID_STRUCT, fs) || fs->payloadLen < 4)
		return;
	uint32_t n = rdU32(bytes, fs->payloadOff);
	frames.resize(n);
	for(uint32_t i = 0; i < n; i++){
		size_t o = fs->payloadOff + 4 + (size_t)i*56;
		if(o + 56 > fs->payloadOff + fs->payloadLen)
			break;
		frames[i].parent = (int32_t)rdU32(bytes, o + 48);
	}
	// Frame extensions follow the frame struct in FrameList payload order.
	size_t extIdx = 0;
	for(const RawChunk &c : fl->children){
		if(c.type != ID_EXTENSION)
			continue;
		if(extIdx >= frames.size())
			break;
		const RawChunk *nn = nullptr;
		if(findRawChild(c, 0x0253F2FE, nn) && nn->payloadLen > 0){
			const char *p = (const char*)bytes.data() + nn->payloadOff;
			size_t len = 0;
			while(len < nn->payloadLen && p[len] != '\0')
				len++;
			frames[extIdx].name.assign(p, len);
		}
		extIdx++;
	}
}

// ---------------------------------------------------------------------------
// Object helpers
// ---------------------------------------------------------------------------

static void
writeV3(JsonWriter &j, const V3d &v)
{
	j.beginArr();
	j.f32(v.x);
	j.f32(v.y);
	j.f32(v.z);
	j.endArr();
}

static void
writeSphere(JsonWriter &j, const Sphere &s)
{
	j.beginObj();
	j.key("center"); writeV3(j, s.center);
	j.keyF("radius", s.radius);
	j.endObj();
}

static void
writeMatrixValues(JsonWriter &j, const Matrix &m)
{
	j.beginArr();
	j.f32(m.right.x); j.f32(m.right.y); j.f32(m.right.z);
	j.f32(m.up.x); j.f32(m.up.y); j.f32(m.up.z);
	j.f32(m.at.x); j.f32(m.at.y); j.f32(m.at.z);
	j.f32(m.pos.x); j.f32(m.pos.y); j.f32(m.pos.z);
	j.endArr();
}

static Hasher
hashMatrix(const Matrix &m)
{
	Hasher h;
	h.f32v(m.right.x); h.f32v(m.right.y); h.f32v(m.right.z);
	h.f32v(m.up.x); h.f32v(m.up.y); h.f32v(m.up.z);
	h.f32v(m.at.x); h.f32v(m.at.y); h.f32v(m.at.z);
	h.f32v(m.pos.x); h.f32v(m.pos.y); h.f32v(m.pos.z);
	return h;
}

static std::string
rasterFormatName(int32_t fmt)
{
	switch(fmt & 0xF00){
	case Raster::C1555: return "C1555";
	case Raster::C565: return "C565";
	case Raster::C4444: return "C4444";
	case Raster::LUM8: return "LUM8";
	case Raster::C8888: return "C8888";
	case Raster::C888: return "C888";
	case Raster::D16: return "D16";
	case Raster::D24: return "D24";
	case Raster::D32: return "D32";
	case Raster::C555: return "C555";
	default: return "UNKNOWN";
	}
}

static std::string
rasterTypeName(int32_t t)
{
	switch(t & 0xF){
	case Raster::NORMAL: return "NORMAL";
	case Raster::ZBUFFER: return "ZBUFFER";
	case Raster::CAMERA: return "CAMERA";
	case Raster::TEXTURE: return "TEXTURE";
	case Raster::CAMERATEXTURE: return "CAMERATEXTURE";
	default: return "UNKNOWN";
	}
}

static std::string
platformName(int32_t p)
{
	switch(p){
	case PLATFORM_NULL: return "NULL";
	case PLATFORM_D3D8: return "D3D8";
	case PLATFORM_D3D9: return "D3D9";
	case PLATFORM_PS2: return "PS2";
	case PLATFORM_XBOX: return "XBOX";
	case PLATFORM_GL3: return "GL3";
	case PLATFORM_WDGL: return "WDGL";
	default: return "OTHER";
	}
}

static std::string
d3dFormatName(uint32_t fmt)
{
	switch(fmt){
	case 0x31545844: return "DXT1";
	case 0x32545844: return "DXT2";
	case 0x33545844: return "DXT3";
	case 0x34545844: return "DXT4";
	case 0x35545844: return "DXT5";
	case 2: return "A8R8G8B8";
	case 3: return "X8R8G8B8";
	case 21: return "A8R8G8B8_21";
	case 22: return "X8R8G8B8_22";
	case 23: return "R5G6B5";
	case 25: return "A1R5G5B5";
	case 26: return "X1R5G5B5";
	case 27: return "A4R4G4B4";
	case 28: return "X4R4G4B4";
	case 50: return "L8";
	case 51: return "A8L8";
	case 52: return "A4L4";
	case 60: return "A8";
	case 61: return "A8P8";
	case 80: return "D16";
	case 81: return "D24X8";
	case 82: return "D32";
	default: {
		char b[32]; snprintf(b, sizeof(b), "0x%08x", fmt); return b;
	}
	}
}

static std::string
texFilterName(int32_t f)
{
	switch(f){
	case Texture::NEAREST: return "NEAREST";
	case Texture::LINEAR: return "LINEAR";
	case Texture::MIPNEAREST: return "MIPNEAREST";
	case Texture::MIPLINEAR: return "MIPLINEAR";
	case Texture::LINEARMIPNEAREST: return "LINEARMIPNEAREST";
	case Texture::LINEARMIPLINEAR: return "LINEARMIPLINEAR";
	default: return "UNKNOWN";
	}
}

static std::string
texAddrName(int32_t a)
{
	switch(a){
	case Texture::WRAP: return "WRAP";
	case Texture::MIRROR: return "MIRROR";
	case Texture::CLAMP: return "CLAMP";
	case Texture::BORDER: return "BORDER";
	default: return "UNKNOWN";
	}
}

static void
writeTextureRef(JsonWriter &j, Texture *tex)
{
	if(tex == nil){
		j.nullv();
		return;
	}
	j.beginObj();
	j.key("name"); j.str(cstrFixed(tex->name, 32));
	j.key("mask"); j.str(cstrFixed(tex->mask, 32));
	j.keyU("filter_addressing", tex->filterAddressing);
	j.key("filter_addressing_hex"); j.str(hex32(tex->filterAddressing));
	j.key("filter"); j.str(texFilterName(tex->getFilter()));
	j.key("filter_raw"); j.i64(tex->getFilter());
	j.key("address_u"); j.str(texAddrName(tex->getAddressU()));
	j.key("address_v"); j.str(texAddrName(tex->getAddressV()));
	j.keyBool("has_raster", tex->raster != nil);
	if(tex->raster){
		Raster *r = tex->raster;
		j.key("raster_format"); j.i64(r->format);
		j.key("raster_format_hex"); j.str(hex32(r->format));
		j.key("raster_format_name"); j.str(rasterFormatName(r->format));
		j.keyI("width", r->width);
		j.keyI("height", r->height);
		j.keyI("depth", r->depth);
		j.key("platform"); j.str(platformName(r->platform));
		j.key("raster_type"); j.str(rasterTypeName(r->type));
		j.keyBool("format_has_alpha", Raster::formatHasAlpha(r->format) != 0);
	}
	j.endObj();
}

static void
writeUserDataArray(JsonWriter &j, const UserDataArray &a, bool values)
{
	j.beginObj();
	j.key("name"); j.str(a.name ? a.name : "");
	j.keyU("datatype", a.datatype);
	j.key("datatype_name");
	switch(a.datatype){
	case USERDATANA: j.str("NA"); break;
	case USERDATAINT: j.str("INT"); break;
	case USERDATAFLOAT: j.str("FLOAT"); break;
	case USERDATASTRING: j.str("STRING"); break;
	default: j.str("UNKNOWN"); break;
	}
	j.keyI("num_elements", a.numElements);
	if(a.datatype == USERDATAINT && a.data){
		Hasher h;
		int32_t *p = (int32_t*)a.data;
		for(int32_t i = 0; i < a.numElements; i++)
			h.i32v(p[i]);
		j.key("hash"); j.str(h.str());
		if(values){
			j.key("values");
			j.beginArr();
			for(int32_t i = 0; i < a.numElements; i++)
				j.i64(p[i]);
			j.endArr();
		}
	}else if(a.datatype == USERDATAFLOAT && a.data){
		Hasher h;
		float32 *p = (float32*)a.data;
		for(int32_t i = 0; i < a.numElements; i++)
			h.f32v(p[i]);
		j.key("hash"); j.str(h.str());
		if(values){
			j.key("values");
			j.beginArr();
			for(int32_t i = 0; i < a.numElements; i++)
				j.f32(p[i]);
			j.endArr();
		}
	}else if(a.datatype == USERDATASTRING && a.data){
		Hasher h;
		j.key("values");
		j.beginArr();
		char **p = (char**)a.data;
		for(int32_t i = 0; i < a.numElements; i++){
			std::string s = p[i] ? std::string(p[i]) : std::string();
			h.u32v((uint32_t)s.size());
			h.bytes(s.data(), s.size());
			j.str(s);
		}
		j.endArr();
		j.key("hash"); j.str(h.str());
	}
	j.endObj();
}

static void
writeUserDataExt(JsonWriter &j, UserDataExtension *ext, bool values)
{
	if(ext == nil || ext->numArrays == 0){
		j.nullv();
		return;
	}
	j.beginArr();
	for(int32_t i = 0; i < ext->numArrays; i++)
		writeUserDataArray(j, ext->arrays[i], values);
	j.endArr();
}

static void
writeUVAnim(JsonWriter &j, Material *mat, bool values)
{
	if(uvAnimOffset <= 0 || mat == nil){
		j.nullv();
		return;
	}
	UVAnim *u = PLUGINOFFSET(UVAnim, mat, uvAnimOffset);
	if(u == nil){
		j.nullv();
		return;
	}
	bool any = false;
	for(int i = 0; i < 8; i++)
		if(u->interp[i]) any = true;
	if(!any){
		j.nullv();
		return;
	}
	j.beginObj();
	j.key("exists"); j.boolean(true);
	j.key("uv_matrices");
	j.beginArr();
	for(int i = 0; i < 2; i++){
		if(u->uv[i]){
			j.beginObj();
			j.key("matrix"); writeMatrixValues(j, *u->uv[i]);
			j.key("hash"); j.str(hashMatrix(*u->uv[i]).str());
			j.endObj();
		}else
			j.nullv();
	}
	j.endArr();
	j.key("interpolators");
	j.beginArr();
	for(int i = 0; i < 8; i++){
		AnimInterpolator *ip = u->interp[i];
		if(!ip) continue;
		j.beginObj();
		j.keyI("slot", i);
		j.keyI("num_nodes", ip->numNodes);
		j.keyI("max_interp_keyframe_size", ip->maxInterpKeyFrameSize);
		j.keyI("current_interp_keyframe_size", ip->currentInterpKeyFrameSize);
		j.keyI("current_anim_keyframe_size", ip->currentAnimKeyFrameSize);
		j.keyF("current_time", ip->currentTime);
		Animation *anim = ip->currentAnim;
		if(anim){
			j.key("animation");
			j.beginObj();
			j.keyI("num_frames", anim->numFrames);
			j.keyI("flags", anim->flags);
			j.keyF("duration", anim->duration);
			if(anim->interpInfo)
				j.keyI("interp_id", anim->interpInfo->id);
			UVAnimCustomData *custom = (UVAnimCustomData*)anim->customData;
			if(custom){
				j.key("name"); j.str(cstrFixed(custom->name, 32));
				j.key("node_to_uv_channel");
				j.beginArr();
				for(int k = 0; k < 8; k++)
					j.i64(custom->nodeToUVChannel[k]);
				j.endArr();
				j.keyI("ref_count", custom->refCount);
			}
			Hasher h;
			UVAnimKeyFrame *frames = (UVAnimKeyFrame*)anim->keyframes;
			if(frames && anim->interpInfo){
				for(int f = 0; f < anim->numFrames; f++){
					h.f32v(frames[f].time);
					for(int k = 0; k < 6; k++)
						h.f32v(frames[f].uv[k]);
				}
			}
			j.key("keyframes_hash"); j.str(h.str());
			if(values && frames){
				j.key("keyframes");
				j.beginArr();
				for(int f = 0; f < anim->numFrames; f++){
					j.beginObj();
					j.keyF("time", frames[f].time);
					j.key("uv");
					j.beginArr();
					for(int k = 0; k < 6; k++) j.f32(frames[f].uv[k]);
					j.endArr();
					j.endObj();
				}
				j.endArr();
			}
			j.endObj();
		}
		j.endObj();
	}
	j.endArr();
	j.endObj();
}

static void
writeMatFX(JsonWriter &j, Material *mat)
{
	MatFX *fx = MatFX::get(mat);
	if(fx == nil){
		j.nullv();
		return;
	}
	j.beginObj();
	j.keyU("type", fx->type);
	j.key("type_name");
	switch(fx->type){
	case MatFX::NOTHING: j.str("NOTHING"); break;
	case MatFX::BUMPMAP: j.str("BUMPMAP"); break;
	case MatFX::ENVMAP: j.str("ENVMAP"); break;
	case MatFX::BUMPENVMAP: j.str("BUMPENVMAP"); break;
	case MatFX::DUAL: j.str("DUAL"); break;
	case MatFX::UVTRANSFORM: j.str("UVTRANSFORM"); break;
	case MatFX::DUALUVTRANSFORM: j.str("DUALUVTRANSFORM"); break;
	default: j.str("UNKNOWN"); break;
	}
	j.key("fx");
	j.beginArr();
	for(int i = 0; i < 2; i++){
		const auto &f = fx->fx[i];
		j.beginObj();
		j.keyU("type", f.type);
		j.key("type_name");
		switch(f.type){
		case MatFX::NOTHING: j.str("NOTHING"); break;
		case MatFX::BUMPMAP: j.str("BUMPMAP"); break;
		case MatFX::ENVMAP: j.str("ENVMAP"); break;
		case MatFX::DUAL: j.str("DUAL"); break;
		case MatFX::UVTRANSFORM: j.str("UVTRANSFORM"); break;
		default: j.str("UNKNOWN"); break;
		}
		if(f.type == MatFX::BUMPMAP){
			j.keyF("coefficient", f.bump.coefficient);
			j.key("bumped_texture"); writeTextureRef(j, f.bump.bumpedTex);
			j.key("texture"); writeTextureRef(j, f.bump.tex);
		}else if(f.type == MatFX::ENVMAP){
			j.keyF("coefficient", f.env.coefficient);
			j.keyI("fb_alpha", f.env.fbAlpha);
			j.key("texture"); writeTextureRef(j, f.env.tex);
		}else if(f.type == MatFX::DUAL){
			j.keyI("src_blend", f.dual.srcBlend);
			j.keyI("dst_blend", f.dual.dstBlend);
			j.key("texture"); writeTextureRef(j, f.dual.tex);
		}
		j.endObj();
	}
	j.endArr();
	j.endObj();
}

static void
writeMaterial(JsonWriter &j, Material *mat, bool values)
{
	j.beginObj();
	const uint8_t r = mat->color.red, g = mat->color.green,
	              b = mat->color.blue, a = mat->color.alpha;
	uint32_t word = (uint32_t)r | ((uint32_t)g<<8) | ((uint32_t)b<<16) | ((uint32_t)a<<24);
	j.key("color_word_le"); j.u64(word);
	j.key("color_hex"); j.str(hex32(word));
	j.key("color_rgba");
	j.beginArr(); j.i64(r); j.i64(g); j.i64(b); j.i64(a); j.endArr();
	j.key("surface_props");
	j.beginObj();
	j.keyF("ambient", mat->surfaceProps.ambient);
	j.keyF("specular", mat->surfaceProps.specular);
	j.keyF("diffuse", mat->surfaceProps.diffuse);
	j.endObj();
	j.keyBool("textured", mat->texture != nil);
	j.key("texture"); writeTextureRef(j, mat->texture);
	if(mat->pipeline){
		j.key("pipeline");
		j.beginObj();
		j.keyU("plugin_id", mat->pipeline->pluginID);
		j.keyU("plugin_data", mat->pipeline->pluginData);
		j.endObj();
	}else
		j.keyNull("pipeline");
	j.key("matfx"); writeMatFX(j, mat);
	j.key("uvanim"); writeUVAnim(j, mat, values);
	j.key("user_data"); writeUserDataExt(j, UserDataExtension::get(mat), values);
	j.keyI("ref_count", mat->refCount);
	j.endObj();
}

static void
writeSkin(JsonWriter &j, Geometry *geo, bool values)
{
	Skin *skin = Skin::get(geo);
	if(skin == nil){
		j.nullv();
		return;
	}
	j.beginObj();
	j.keyI("num_bones", skin->numBones);
	j.keyI("num_used_bones", skin->numUsedBones);
	j.keyI("num_weights", skin->numWeights);
	j.keyBool("legacy_type", skin->legacyType != 0);
	j.keyI("bone_limit", skin->boneLimit);
	j.keyI("num_meshes", skin->numMeshes);
	j.keyI("rle_size", skin->rleSize);
	j.keyBool("has_data", skin->data != nil);
	Hasher h;
	if(skin->inverseMatrices)
		for(int32_t i = 0; i < skin->numBones*16; i++)
			h.f32v(skin->inverseMatrices[i]);
	else
		h.u32v(skin->numBones);
	j.key("inverse_matrices_hash"); j.str(h.str());
	if(skin->indices){
		Hasher hi;
		hi.bytes(skin->indices, (size_t)geo->numVertices*4);
		j.key("indices_hash"); j.str(hi.str());
	}else
		j.keyNull("indices_hash");
	if(skin->weights){
		Hasher hw;
		for(int32_t i = 0; i < geo->numVertices*4; i++)
			hw.f32v(skin->weights[i]);
		j.key("weights_hash"); j.str(hw.str());
	}else
		j.keyNull("weights_hash");
	if(skin->usedBones){
		Hasher hu;
		hu.bytes(skin->usedBones, (size_t)skin->numUsedBones);
		j.key("used_bones_hash"); j.str(hu.str());
	}else
		j.keyNull("used_bones_hash");
	if(values){
		if(skin->usedBones){
			j.key("used_bones");
			j.beginArr();
			for(int32_t i = 0; i < skin->numUsedBones; i++) j.i64(skin->usedBones[i]);
			j.endArr();
		}
		if(skin->inverseMatrices){
			j.key("inverse_matrices");
			j.beginArr();
			for(int32_t i = 0; i < skin->numBones*16; i++) j.f32(skin->inverseMatrices[i]);
			j.endArr();
		}
		if(skin->indices){
			j.key("indices");
			j.beginArr();
			for(int32_t i = 0; i < geo->numVertices*4; i++) j.i64(skin->indices[i]);
			j.endArr();
		}
		if(skin->weights){
			j.key("weights");
			j.beginArr();
			for(int32_t i = 0; i < geo->numVertices*4; i++) j.f32(skin->weights[i]);
			j.endArr();
		}
	}
	j.endObj();
}

static void
writeHAnimNodeInfo(JsonWriter &j, const HAnimNodeInfo &ni,
                   const std::unordered_map<Frame*, int32_t> &frameIndex)
{
	j.beginObj();
	j.keyI("id", ni.id);
	j.keyI("index", ni.index);
	j.keyI("flags", ni.flags);
	if(ni.frame){
		auto it = frameIndex.find(ni.frame);
		if(it != frameIndex.end()){
			j.keyI("frame", it->second);
		}else{
			j.keyNull("frame");
		}
	}else
		j.keyNull("frame");
	j.endObj();
}

static void
writeHAnimHierarchy(JsonWriter &j, HAnimHierarchy *hier, bool values,
                    const std::unordered_map<Frame*, int32_t> &frameIndex,
                    const std::unordered_map<HAnimHierarchy*, int32_t> &hierIndex)
{
	if(!hier){
		j.nullv();
		return;
	}
	auto hit = hierIndex.find(hier);
	j.beginObj();
	if(hit != hierIndex.end())
		j.keyI("index", hit->second);
	j.keyI("flags", hier->flags);
	j.keyI("num_nodes", hier->numNodes);
	j.keyBool("has_matrices", hier->matrices != nil);
	if(hier->parentFrame){
		auto it = frameIndex.find(hier->parentFrame);
		j.key("parent_frame");
		if(it != frameIndex.end()) j.i64(it->second); else j.nullv();
	}else
		j.keyNull("parent_frame");
	if(hier->parentHierarchy){
		auto it = hierIndex.find(hier->parentHierarchy);
		j.key("parent_hierarchy");
		if(it != hierIndex.end()) j.i64(it->second); else j.nullv();
	}else
		j.keyNull("parent_hierarchy");
	if(hier->interpolator){
		j.key("interpolator");
		j.beginObj();
		j.keyI("max_interp_keyframe_size", hier->interpolator->maxInterpKeyFrameSize);
		j.keyI("current_interp_keyframe_size", hier->interpolator->currentInterpKeyFrameSize);
		j.keyI("current_anim_keyframe_size", hier->interpolator->currentAnimKeyFrameSize);
		j.keyI("num_nodes", hier->interpolator->numNodes);
		j.keyF("current_time", hier->interpolator->currentTime);
		if(hier->interpolator->currentAnim){
			j.keyI("num_frames", hier->interpolator->currentAnim->numFrames);
			j.keyF("duration", hier->interpolator->currentAnim->duration);
		}else
			j.keyNull("current_anim");
		j.endObj();
	}else
		j.keyNull("interpolator");
	j.key("node_info");
	j.beginArr();
	for(int32_t i = 0; i < hier->numNodes; i++){
		if(hier->nodeInfo)
			writeHAnimNodeInfo(j, hier->nodeInfo[i], frameIndex);
		else j.nullv();
	}
	j.endArr();
	if(values && hier->nodeInfo){
		j.key("node_ids");
		j.beginArr();
		for(int32_t i = 0; i < hier->numNodes; i++) j.i64(hier->nodeInfo[i].id);
		j.endArr();
	}
	j.endObj();
}

static void
writeMeshHeader(JsonWriter &j, Geometry *geo, bool values)
{
	MeshHeader *mh = geo->meshHeader;
	if(mh == nil){
		j.nullv();
		return;
	}
	j.beginObj();
	j.keyU("flags", mh->flags);
	j.keyBool("tristrip", mh->flags == MeshHeader::TRISTRIP);
	j.keyI("num_meshes", mh->numMeshes);
	j.keyI("serial_num", mh->serialNum);
	j.keyU("total_indices", mh->totalIndices);
	j.key("meshes");
	j.beginArr();
	Mesh *meshes = mh->getMeshes();
	for(uint32_t i = 0; i < mh->numMeshes; i++){
		Mesh &m = meshes[i];
		j.beginObj();
		j.keyI("index", i);
		j.keyU("num_indices", m.numIndices);
		int32_t matIdx = -1;
		if(m.material && geo->matList.materials){
			for(int32_t k = 0; k < geo->matList.numMaterials; k++)
				if(geo->matList.materials[k] == m.material){ matIdx = k; break; }
		}
		j.keyI("material_index", matIdx);
		Hasher h;
		if(m.indices){
			h.bytes(m.indices, (size_t)m.numIndices*2);
			j.key("indices_hash"); j.str(h.str());
			if(values){
				j.key("indices");
				j.beginArr();
				for(uint32_t k = 0; k < m.numIndices; k++)
					j.i64(m.indices[k]);
				j.endArr();
			}
		}else{
			j.keyNull("indices_hash");
			if(values) j.keyNull("indices");
		}
		j.endObj();
	}
	j.endArr();
	j.endObj();
}

static void
writeGeometry(JsonWriter &j, Geometry *geo, int32_t index, bool values)
{
	j.beginObj();
	j.keyI("index", index);
	j.keyU("flags", geo->flags);
	j.key("flags_hex"); j.str(hex32(geo->flags));
	j.keyI("num_vertices", geo->numVertices);
	j.keyI("num_triangles", geo->numTriangles);
	j.keyI("num_morph_targets", geo->numMorphTargets);
	j.keyI("num_texcoord_sets", geo->numTexCoordSets);
	j.keyI("ref_count", geo->refCount);
	j.keyBool("has_colors", geo->colors != nil);
	j.keyBool("has_mesh_header", geo->meshHeader != nil);
	j.keyBool("native", (geo->flags & Geometry::NATIVE) != 0);
	if(geo->instData){
		j.key("inst_data_platform");
		j.str(platformName(geo->instData->platform));
	}else
		j.keyNull("inst_data_platform");

	j.key("bounding_sphere");
	if(geo->numMorphTargets > 0 && geo->morphTargets)
		writeSphere(j, geo->morphTargets[0].boundingSphere);
	else
		j.nullv();

	j.key("morph_targets");
	j.beginArr();
	for(int32_t i = 0; i < geo->numMorphTargets; i++){
		MorphTarget &mt = geo->morphTargets[i];
		j.beginObj();
		j.keyI("index", i);
		j.key("bounding_sphere"); writeSphere(j, mt.boundingSphere);
		j.keyBool("has_vertices", mt.vertices != nil);
		j.keyBool("has_normals", mt.normals != nil);
		if(mt.vertices && geo->numVertices > 0){
			Hasher h;
			h.bytes(mt.vertices, (size_t)geo->numVertices*sizeof(V3d));
			j.key("vertices_hash"); j.str(h.str());
			if(values){
				j.key("vertices");
				j.beginArr();
				for(int32_t k = 0; k < geo->numVertices; k++)
					writeV3(j, mt.vertices[k]);
				j.endArr();
			}
		}else
			j.keyNull("vertices_hash");
		if(mt.normals && geo->numVertices > 0){
			Hasher h;
			h.bytes(mt.normals, (size_t)geo->numVertices*sizeof(V3d));
			j.key("normals_hash"); j.str(h.str());
			if(values){
				j.key("normals");
				j.beginArr();
				for(int32_t k = 0; k < geo->numVertices; k++)
					writeV3(j, mt.normals[k]);
				j.endArr();
			}
		}else
			j.keyNull("normals_hash");
		j.endObj();
	}
	j.endArr();

	// Base mesh / bounds
	MorphTarget *mt0 = geo->numMorphTargets > 0 ? &geo->morphTargets[0] : nil;
	if(mt0 && mt0->vertices && geo->numVertices > 0){
		V3d mn = mt0->vertices[0], mx = mt0->vertices[0];
		for(int32_t i = 1; i < geo->numVertices; i++){
			V3d &v = mt0->vertices[i];
			if(v.x < mn.x) mn.x = v.x; if(v.x > mx.x) mx.x = v.x;
			if(v.y < mn.y) mn.y = v.y; if(v.y > mx.y) mx.y = v.y;
			if(v.z < mn.z) mn.z = v.z; if(v.z > mx.z) mx.z = v.z;
		}
		j.key("local_bounds");
		j.beginObj();
		j.key("min"); writeV3(j, mn);
		j.key("max"); writeV3(j, mx);
		j.endObj();
	}else
		j.keyNull("local_bounds");

	j.key("positions");
	if(mt0 && mt0->vertices){
		Hasher h;
		h.bytes(mt0->vertices, (size_t)geo->numVertices*sizeof(V3d));
		j.beginObj();
		j.keyI("count", geo->numVertices);
		j.key("hash"); j.str(h.str());
		j.endObj();
	}else j.nullv();

	j.key("normals");
	if(mt0 && mt0->normals){
		Hasher h;
		h.bytes(mt0->normals, (size_t)geo->numVertices*sizeof(V3d));
		j.beginObj();
		j.keyI("count", geo->numVertices);
		j.key("hash"); j.str(h.str());
		j.endObj();
	}else j.nullv();

	j.key("uv_sets");
	j.beginArr();
	for(int32_t s = 0; s < geo->numTexCoordSets; s++){
		j.beginObj();
		j.keyI("set", s);
		if(geo->texCoords[s]){
			Hasher h;
			h.bytes(geo->texCoords[s], (size_t)geo->numVertices*sizeof(TexCoords));
			j.keyI("count", geo->numVertices);
			j.key("hash"); j.str(h.str());
			if(values){
				j.key("values");
				j.beginArr();
				for(int32_t k = 0; k < geo->numVertices; k++){
					j.beginObj();
					j.keyF("u", geo->texCoords[s][k].u);
					j.keyF("v", geo->texCoords[s][k].v);
					j.endObj();
				}
				j.endArr();
			}
		}else{
			j.keyI("count", 0);
			j.keyNull("hash");
		}
		j.endObj();
	}
	j.endArr();

	j.key("colors");
	if(geo->colors){
		Hasher h;
		h.bytes(geo->colors, (size_t)geo->numVertices*sizeof(RGBA));
		j.beginObj();
		j.keyI("count", geo->numVertices);
		j.key("hash"); j.str(h.str());
		if(values){
			j.key("values");
			j.beginArr();
			for(int32_t k = 0; k < geo->numVertices; k++)
				j.u64((uint64_t)geo->colors[k].red |
				      ((uint64_t)geo->colors[k].green<<8) |
				      ((uint64_t)geo->colors[k].blue<<16) |
				      ((uint64_t)geo->colors[k].alpha<<24));
			j.endArr();
		}
		j.endObj();
	}else
		j.nullv();

	j.key("triangles");
	if((geo->flags & Geometry::NATIVE) == 0){
		Hasher h, hm;
		std::map<int32_t,int32_t> matCounts;
		if(geo->triangles)
			h.bytes(geo->triangles, (size_t)geo->numTriangles*sizeof(Triangle));
		for(int32_t i = 0; i < geo->numTriangles && geo->triangles; i++)
			matCounts[(int32_t)geo->triangles[i].matId]++;
		j.beginObj();
		j.keyI("count", geo->numTriangles);
		j.keyBool("present", geo->triangles != nil);
		j.key("hash"); j.str(h.str());
		j.key("material_counts");
		j.beginArr();
		for(auto &kv : matCounts){
			j.beginObj();
			j.keyI("material_id", kv.first);
			j.keyI("count", kv.second);
			j.endObj();
		}
		j.endArr();
		if(values && geo->triangles){
			j.key("values");
			j.beginArr();
			for(int32_t i = 0; i < geo->numTriangles; i++){
				const Triangle &t = geo->triangles[i];
				j.beginObj();
				j.key("v"); j.beginArr(); j.i64(t.v[0]); j.i64(t.v[1]); j.i64(t.v[2]); j.endArr();
				j.keyI("mat", t.matId);
				j.endObj();
			}
			j.endArr();
		}
		j.endObj();
	}else
		j.nullv();

	j.key("mesh"); writeMeshHeader(j, geo, values);
	j.key("skin"); writeSkin(j, geo, values);
	j.key("user_data"); writeUserDataExt(j, UserDataExtension::get(geo), values);

	j.key("materials");
	j.beginArr();
	for(int32_t i = 0; i < geo->matList.numMaterials; i++)
		writeMaterial(j, geo->matList.materials[i], values);
	j.endArr();

	// Any remaining raw extension chunk info is captured in clump.raw_extensions.
	j.endObj();
}

// ---------------------------------------------------------------------------
// TXD dump
// ---------------------------------------------------------------------------

struct TexStats
{
	uint32_t minAlpha = 255, maxAlpha = 0, zeroAlpha = 0, smoothAlpha = 0;
	uint32_t uniqueRgba = 0;
};

static bool
analyzeImage(Image *img, Hasher &h, TexStats &st)
{
	if(!img || !img->pixels)
		return false;
	int32_t w = img->width, hgt = img->height;
	if(img->depth != 32)
		img->convertTo32();
	if(img->depth != 32 || img->bpp != 4 || !img->pixels)
		return false;
	std::unordered_set<uint32_t> colors;
	int32_t count = w*hgt;
	colors.reserve((size_t)(count > 4096 ? count/2 : count));
	st.minAlpha = 255; st.maxAlpha = 0; st.zeroAlpha = 0; st.smoothAlpha = 0;
	uint8_t *row = img->pixels;
	for(int32_t y = 0; y < hgt; y++){
		uint8_t *p = row;
		for(int32_t x = 0; x < w; x++){
			uint8_t r = p[0], g = p[1], b = p[2], a = p[3];
			h.bytes(p, 4);
			if(a < st.minAlpha) st.minAlpha = a;
			if(a > st.maxAlpha) st.maxAlpha = a;
			if(a == 0) st.zeroAlpha++;
			if(a > 0 && a < 255) st.smoothAlpha++;
			colors.insert(((uint32_t)r<<24)|((uint32_t)g<<16)|((uint32_t)b<<8)|a);
			p += 4;
		}
		row += img->stride;
	}
	st.uniqueRgba = (uint32_t)colors.size();
	return true;
}

static void
writeTextureEntry(JsonWriter &j, Texture *tex, const std::string &source, bool values)
{
	Raster *r = tex->raster;
	j.beginObj();
	j.key("name"); j.str(cstrFixed(tex->name, 32));
	j.key("mask"); j.str(cstrFixed(tex->mask, 32));
	j.keyU("filter_addressing", tex->filterAddressing);
	j.key("filter_addressing_hex"); j.str(hex32(tex->filterAddressing));
	j.key("filter"); j.str(texFilterName(tex->getFilter()));
	j.keyI("filter_raw", tex->getFilter());
	j.key("address_u"); j.str(texAddrName(tex->getAddressU()));
	j.key("address_v"); j.str(texAddrName(tex->getAddressV()));
	j.keyI("ref_count", tex->refCount);
	j.key("user_data"); writeUserDataExt(j, UserDataExtension::get(tex), values);
	if(!r){
		j.keyNull("raster");
		j.endObj();
		return;
	}
	j.key("raster");
	j.beginObj();
	j.key("platform"); j.str(platformName(r->platform));
	j.keyI("type", r->type);
	j.key("type_name"); j.str(rasterTypeName(r->type));
	j.keyI("flags", r->flags);
	j.keyI("format", r->format);
	j.key("format_hex"); j.str(hex32(r->format));
	j.key("format_name"); j.str(rasterFormatName(r->format));
	j.keyI("width", r->width);
	j.keyI("height", r->height);
	j.keyI("depth", r->depth);
	j.keyI("stride", r->stride);
	j.keyBool("format_has_alpha", Raster::formatHasAlpha(r->format) != 0);

	const bool d3d = r->platform == PLATFORM_D3D8 || r->platform == PLATFORM_D3D9;
	rw::d3d::D3dRaster *ext = nil;
	if(d3d)
		ext = GETD3DRASTEREXT(r);
	if(ext){
		j.keyU("d3d_format", ext->format);
		j.key("d3d_format_name"); j.str(d3dFormatName(ext->format));
		j.keyBool("d3d_has_alpha", ext->hasAlpha != 0);
		j.keyBool("custom_format", ext->customFormat != 0);
		j.keyBool("autogen_mipmap", ext->autogenMipmap != 0);
		j.keyI("bpp", ext->bpp);
		j.keyBool("has_palette", ext->palette != nil);
	}else{
		j.keyNull("d3d_format");
		j.keyNull("d3d_has_alpha");
		j.keyNull("custom_format");
		j.keyNull("autogen_mipmap");
		j.keyNull("bpp");
		j.keyNull("has_palette");
	}

	int32_t numLevels = r->getNumLevels();
	j.keyI("num_levels", numLevels);
	j.key("source"); j.str(source);

	j.key("levels");
	j.beginArr();
	std::string level0RgbaHash;
	for(int32_t l = 0; l < numLevels; l++){
		j.beginObj();
		j.keyI("level", l);
		uint8_t *raw = r->lock(l, Raster::LOCKREAD);
		int32_t lw = r->width, lh = r->height, lstride = r->stride;
		int32_t rawSize = d3d ? rw::d3d::getLevelSize(r, l) : (lw*lh*4);
		Hasher rawHash;
		if(raw && rawSize > 0)
			rawHash.bytes(raw, rawSize);
		j.keyI("width", lw);
		j.keyI("height", lh);
		j.keyI("raw_stride", lstride);
		j.keyI("raw_bytes", rawSize);
		if(raw) j.key("raw_hash"); else j.keyNull("raw_hash");
		if(raw) j.str(rawHash.str());
		if(values && raw && rawSize > 0 && rawSize <= 1<<20){
			j.key("raw_hex");
			std::string hex;
			hex.reserve(rawSize*2);
			for(int32_t k = 0; k < rawSize; k++){
				char b[3]; snprintf(b, sizeof(b), "%02x", raw[k]); hex += b;
			}
			j.str(hex);
		}

		if(raw){
			Image *img = r->toImage();
			j.key("decoded");
			if(img){
				Hasher rgbaHash;
				TexStats st;
				bool ok = analyzeImage(img, rgbaHash, st);
				if(ok){
					j.beginObj();
					j.key("conversion"); j.str("librw_rasterToImage");
					j.keyI("width", img->width);
					j.keyI("height", img->height);
					j.key("depth"); j.i64(img->depth);
					j.keyI("bpp", img->bpp);
					j.key("rgba_hash"); j.str(rgbaHash.str());
					j.keyI("alpha_min", st.minAlpha);
					j.keyI("alpha_max", st.maxAlpha);
					j.keyI("alpha_zero_pixels", st.zeroAlpha);
					j.keyI("alpha_smooth_pixels", st.smoothAlpha);
					j.keyI("unique_rgba", st.uniqueRgba);
					j.key("alpha_kind");
					if(st.smoothAlpha > 0) j.i64(2);
					else if(st.zeroAlpha > 0) j.i64(1);
					else j.i64(0);
					if(values){
						// value dump can be huge, only include for small levels
						if((int64_t)img->width*img->height <= 65536){
							j.key("pixels_rgba_hex");
							std::string hex;
							hex.reserve((size_t)img->width*img->height*8);
							for(int32_t y = 0; y < img->height; y++){
								uint8_t *p = img->pixels + (size_t)y*img->stride;
								for(int32_t x = 0; x < img->width; x++){
									char b[9]; snprintf(b, sizeof(b), "%02x%02x%02x%02x", p[0],p[1],p[2],p[3]);
									hex += b; p += 4;
								}
							}
							j.str(hex);
						}
					}
					if(l == 0)
						level0RgbaHash = rgbaHash.str();
					j.endObj();
				}else{
					j.beginObj();
					j.key("conversion"); j.str("failed");
					j.endObj();
				}
				img->destroy();
			}else{
				j.beginObj();
				j.key("conversion"); j.str("unavailable");
				j.endObj();
			}
		}else{
			j.keyNull("decoded");
		}
		r->unlock(l);
		j.endObj();
	}
	j.endArr();
	if(!level0RgbaHash.empty())
		j.keyStr("level0_rgba_hash", level0RgbaHash);
	else
		j.keyNull("level0_rgba_hash");
	j.endObj();
	j.endObj();
}

static void writeRawChunkTree(JsonWriter &j, const RawChunk &c, const std::vector<uint8_t> &bytes, bool values);

static void
writeTXD(JsonWriter &j, TexDictionary *txd, const std::string &source,
         const std::vector<uint8_t> &bytes, const RawChunk *root,
         bool values, bool rawChunks)
{
	j.beginObj();
	j.key("source"); j.str(source);
	j.keyI("file_size", (int64_t)bytes.size());
	j.key("file_hash"); j.str(hex64(fnv1a(bytes.data(), bytes.size())));
	if(root){
		j.keyU("version", root->version);
		j.key("version_hex"); j.str(hex32(root->version));
		j.keyU("build", root->build);
		j.key("build_hex"); j.str(hex32(root->build));
	}else{
		j.keyNull("version");
		j.keyNull("build");
	}
	// Struct fields: numTex/device are read by streamRead; we can recover from raw tree.
	uint32_t numHeaderTex = 0, device = 0;
	if(root){
		const RawChunk *st = nullptr;
		if(findRawChild(*root, ID_STRUCT, st) && st->payloadLen >= 4){
			numHeaderTex = (uint32_t)(bytes[st->payloadOff] | (bytes[st->payloadOff+1]<<8));
			device = (uint32_t)(bytes[st->payloadOff+2] | (bytes[st->payloadOff+3]<<8));
		}
	}
	j.keyU("header_num_textures", numHeaderTex);
	j.keyU("device", device);
	j.keyI("texture_count", txd ? txd->count() : 0);
	j.key("textures");
	j.beginArr();
	if(txd){
		FORLIST(lnk, txd->textures){
			Texture *tex = Texture::fromDict(lnk);
			writeTextureEntry(j, tex, source, values);
		}
	}
	j.endArr();
	if(rawChunks && root){
		j.key("raw_chunk_tree");
		writeRawChunkTree(j, *root, bytes, values);
	}
	j.endObj();
}

// ---------------------------------------------------------------------------
// Clump dump
// ---------------------------------------------------------------------------

static void
writeRawChunkFlat(JsonWriter &j, const RawChunk &c, const std::vector<uint8_t> &bytes,
                  const std::string &path, bool values)
{
	if(isExtensionType(c.type) || c.type == ID_EXTENSION){
		if(c.type != ID_EXTENSION){
			j.beginObj();
			j.key("path"); j.str(path);
			j.keyU("type", c.type);
			j.key("type_hex"); j.str(hex32(c.type));
			j.key("type_name"); j.str(rawChunkName(c.type));
			j.keyU("length", c.payloadLen);
			j.key("payload_hash"); j.str(hex64(c.payloadHash));
			j.keyU("version", c.version);
			j.keyU("build", c.build);
			if(c.type == 0x0253F2FE){
				const char *p = (const char*)bytes.data() + c.payloadOff;
				size_t n = 0;
				while(n < c.payloadLen && p[n]) n++;
				j.key("name"); j.str(std::string(p, n));
			}
			if(values && c.payloadLen <= 256){
				std::string hex;
				for(size_t k = 0; k < c.payloadLen; k++){
					char b[3]; snprintf(b, sizeof(b), "%02x", bytes[c.payloadOff+k]); hex += b;
				}
				j.key("payload_hex"); j.str(hex);
			}
			j.endObj();
		}
	}
	for(const RawChunk &ch : c.children){
		std::string np = path.empty() ? chunkPathName(ch.type) : path + "/" + chunkPathName(ch.type);
		writeRawChunkFlat(j, ch, bytes, np, values);
	}
}

static void
writeRawChunkTree(JsonWriter &j, const RawChunk &c, const std::vector<uint8_t> &bytes, bool values)
{
	(void)bytes; (void)values;
	j.beginObj();
	j.keyU("type", c.type);
	j.key("type_hex"); j.str(hex32(c.type));
	j.key("type_name"); j.str(rawChunkName(c.type));
	j.keyI("offset", (int64_t)c.absOff);
	j.keyU("length", c.payloadLen);
	j.keyU("version", c.version);
	j.keyU("build", c.build);
	j.key("payload_hash"); j.str(hex64(c.payloadHash));
	if(c.bad) j.keyBool("truncated", true);
	if(!c.children.empty()){
		j.key("children");
		j.beginArr();
		for(const RawChunk &ch : c.children)
			writeRawChunkTree(j, ch, bytes, values);
		j.endArr();
	}
	j.endObj();
}

static void
writeClump(JsonWriter &j, Clump *clump, const std::string &source,
           const std::vector<uint8_t> &bytes, const RawChunk *root,
           const std::vector<RawFrameInfo> &rawFrames,
           uint32_t rawNumAtomics, uint32_t rawNumLights, uint32_t rawNumCameras,
           int32_t pairedTxdIndex, bool values, bool rawChunks)
{
	j.beginObj();
	j.key("source"); j.str(source);
	j.keyI("file_size", (int64_t)bytes.size());
	j.key("file_hash"); j.str(hex64(fnv1a(bytes.data(), bytes.size())));
	j.key("paired_txd_index");
	if(pairedTxdIndex >= 0) j.i64(pairedTxdIndex); else j.nullv();
	if(root){
		j.keyU("version", root->version);
		j.key("version_hex"); j.str(hex32(root->version));
		j.keyU("build", root->build);
		j.key("build_hex"); j.str(hex32(root->build));
	}else{
		j.keyNull("version");
		j.keyNull("build");
	}
	j.keyI("loaded", clump ? 1 : 0);
	if(!clump){
		j.endObj();
		return;
	}
	j.keyU("raw_struct_num_atomics", rawNumAtomics);
	j.keyU("raw_struct_num_lights", rawNumLights);
	j.keyU("raw_struct_num_cameras", rawNumCameras);
	j.keyI("num_atomics", clump->countAtomics());
	j.keyI("num_lights", clump->countLights());
	j.keyI("num_cameras", clump->countCameras());

	// ---- Frames ----
	Frame *rootFrame = clump->getFrame();
	// Build mapping raw file frame index -> librw Frame*.
	std::vector<Frame*> rwFramesByRaw(rawFrames.size(), nil);
	std::unordered_map<Frame*, int32_t> frameIndex;
	if(rootFrame){
		// Build raw child lists in raw order.
		std::vector<std::vector<int32_t>> rawChildren(rawFrames.size());
		for(size_t i = 1; i < rawFrames.size(); i++){
			int32_t p = rawFrames[i].parent;
			if(p >= 0 && (size_t)p < rawFrames.size())
				rawChildren[p].push_back((int32_t)i);
		}
		std::function<void(Frame*, int32_t)> mapRec = [&](Frame *f, int32_t rawIdx){
			if(!f || rawIdx < 0 || (size_t)rawIdx >= rwFramesByRaw.size())
				return;
			rwFramesByRaw[rawIdx] = f;
			frameIndex[f] = rawIdx;
			std::vector<Frame*> kids;
			for(Frame *c = f->child; c; c = c->next)
				kids.push_back(c);
			// Librw prepends each child during read, so librw child order is
			// reverse of raw file order for the same parent (streamAppendFrames=false).
			std::vector<int32_t> rawKids = rawChildren[rawIdx];
			std::reverse(rawKids.begin(), rawKids.end());
			size_t n = std::min(kids.size(), rawKids.size());
			for(size_t k = 0; k < n; k++)
				mapRec(kids[k], rawKids[k]);
			// If counts mismatch, map remaining by tree walk (names may be misassigned;
			// still gives a deterministic frame list).
			if(kids.size() != rawKids.size()){
				for(size_t k = n; k < kids.size(); k++)
					mapRec(kids[k], -1);
			}
		};
		// Assign root raw 0.
		mapRec(rootFrame, 0);
		// Fallback: collect any unmapped frames via traversal.
		std::vector<Frame*> allFrames;
		std::function<void(Frame*)> collect = [&](Frame *f){
			if(!f) return;
			allFrames.push_back(f);
			for(Frame *c = f->child; c; c = c->next)
				collect(c);
		};
		collect(rootFrame);
		for(Frame *f : allFrames){
			if(frameIndex.find(f) == frameIndex.end()){
				int32_t idx = (int32_t)frameIndex.size();
				frameIndex[f] = idx;
			}
		}
	}
	// Dump frames in raw file order when available, then any extra librw frames.
	std::vector<std::pair<int32_t, Frame*>> dumpFrames;
	std::set<Frame*> seenFrames;
	for(size_t i = 0; i < rwFramesByRaw.size(); i++){
		if(rwFramesByRaw[i]){
			dumpFrames.push_back({(int32_t)i, rwFramesByRaw[i]});
			seenFrames.insert(rwFramesByRaw[i]);
		}
	}
	if(rootFrame){
		std::function<void(Frame*)> collect = [&](Frame *f){
			if(!f) return;
			if(seenFrames.find(f) == seenFrames.end()){
				dumpFrames.push_back({(int32_t)frameIndex[f], f});
				seenFrames.insert(f);
			}
			for(Frame *c = f->child; c; c = c->next)
				collect(c);
		};
		collect(rootFrame);
	}
	// Make frame index map consistent: map each frame to its dump index.
	frameIndex.clear();
	for(size_t i = 0; i < dumpFrames.size(); i++)
		frameIndex[dumpFrames[i].second] = (int32_t)i;

	j.keyI("num_frames", (int64_t)dumpFrames.size());
	j.key("frames");
	j.beginArr();
	for(size_t i = 0; i < dumpFrames.size(); i++){
		int32_t rawIdx = dumpFrames[i].first;
		Frame *f = dumpFrames[i].second;
		j.beginObj();
		j.keyI("index", i);
		if(rawIdx >= 0 && (size_t)rawIdx < rawFrames.size()){
			j.keyI("raw_index", rawIdx);
			j.key("name"); j.str(rawFrames[rawIdx].name);
			j.keyI("raw_parent", rawFrames[rawIdx].parent);
		}else{
			j.keyNull("raw_index");
			j.key("name"); j.str("");
			j.keyNull("raw_parent");
		}
		int32_t parentIdx = -1;
		if(Frame *p = f->getParent()){
			auto it = frameIndex.find(p);
			if(it != frameIndex.end()) parentIdx = it->second;
		}
		j.keyI("parent", parentIdx);
		j.key("children");
		j.beginArr();
		for(Frame *c = f->child; c; c = c->next){
			auto it = frameIndex.find(c);
			if(it != frameIndex.end()) j.i64(it->second);
		}
		j.endArr();
		Matrix *fltm = f->getLTM();
		j.key("local_matrix");
		writeMatrixValues(j, f->matrix);
		j.key("local_matrix_hash"); j.str(hashMatrix(f->matrix).str());
		j.keyU("local_matrix_flags", f->matrix.flags);
		j.key("ltm");
		writeMatrixValues(j, fltm ? *fltm : f->ltm);
		j.key("ltm_hash"); j.str(hashMatrix(fltm ? *fltm : f->ltm).str());
		j.keyU("ltm_flags", (fltm ? *fltm : f->ltm).flags);
		j.keyI("object_list_count", f->objectList.count());
		HAnimData *hd = HAnimData::get(f);
		j.key("hanim");
		if(hd){
			j.beginObj();
			j.keyI("id", hd->id);
			j.keyBool("has_hierarchy", hd->hierarchy != nil);
			j.endObj();
		}else j.nullv();
		j.key("user_data"); writeUserDataExt(j, UserDataExtension::get(f), values);
		j.endObj();
	}
	j.endArr();

	// ---- Collect unique geometries in first atomic appearance order ----
	std::vector<Geometry*> geos;
	std::unordered_map<Geometry*, int32_t> geoIndex;
	for(LLLink *lnk = clump->atomics.link.next; lnk != clump->atomics.end(); lnk = lnk->next){
		Atomic *a = Atomic::fromClump(lnk);
		if(a->geometry && geoIndex.find(a->geometry) == geoIndex.end()){
			int32_t idx = (int32_t)geos.size();
			geos.push_back(a->geometry);
			geoIndex[a->geometry] = idx;
		}
	}

	// ---- Collect unique HAnimHierarchies ----
	std::vector<HAnimHierarchy*> hiers;
	std::unordered_map<HAnimHierarchy*, int32_t> hierIndex;
	auto addHier = [&](HAnimHierarchy *h){
		if(h && hierIndex.find(h) == hierIndex.end()){
			int32_t idx = (int32_t)hiers.size();
			hiers.push_back(h);
			hierIndex[h] = idx;
		}
	};
	for(auto &p : dumpFrames){
		Frame *f = p.second;
		HAnimData *hd = HAnimData::get(f);
		if(hd) addHier(hd->hierarchy);
	}
	for(LLLink *lnk = clump->atomics.link.next; lnk != clump->atomics.end(); lnk = lnk->next){
		Atomic *a = Atomic::fromClump(lnk);
		if(skinGlobals.atomicOffset > 0){
			HAnimHierarchy *h = *PLUGINOFFSET(HAnimHierarchy*, a, skinGlobals.atomicOffset);
			addHier(h);
		}
	}

	j.key("hanim_hierarchies");
	j.beginArr();
	for(size_t i = 0; i < hiers.size(); i++)
		writeHAnimHierarchy(j, hiers[i], values, frameIndex, hierIndex);
	j.endArr();

	// ---- Atomics ----
	j.key("atomics");
	j.beginArr();
	int32_t ai = 0;
	for(LLLink *lnk = clump->atomics.link.next; lnk != clump->atomics.end(); lnk = lnk->next, ai++){
		Atomic *a = Atomic::fromClump(lnk);
		j.beginObj();
		j.keyI("index", ai);
		int32_t fIdx = -1;
		if(a->getFrame()){
			auto it = frameIndex.find(a->getFrame());
			if(it != frameIndex.end()) fIdx = it->second;
		}
		j.keyI("frame", fIdx);
		j.key("frame_name");
		if(fIdx >= 0 && (size_t)fIdx < dumpFrames.size()){
			int32_t rawIdx = dumpFrames[fIdx].first;
			if(rawIdx >= 0 && (size_t)rawIdx < rawFrames.size())
				j.str(rawFrames[rawIdx].name);
			else j.str("");
		}else j.str("");
		int32_t gIdx = -1;
		if(a->geometry){
			auto it = geoIndex.find(a->geometry);
			if(it != geoIndex.end()) gIdx = it->second;
		}
		j.keyI("geometry", gIdx);
		j.keyU("flags", a->getFlags());
		j.key("flags_hex"); j.str(hex32(a->getFlags()));
		j.key("bounding_sphere"); writeSphere(j, a->boundingSphere);
		j.key("world_bounding_sphere"); writeSphere(j, *a->getWorldBoundingSphere());
		j.keyBool("matfx_effects", MatFX::getEffects(a) != 0);
		int32_t legacyHier = -1;
		if(skinGlobals.atomicOffset > 0){
			HAnimHierarchy *h = *PLUGINOFFSET(HAnimHierarchy*, a, skinGlobals.atomicOffset);
			if(h){
				auto it = hierIndex.find(h);
				if(it != hierIndex.end()) legacyHier = it->second;
			}
		}
		j.keyI("legacy_skin_hierarchy", legacyHier);
		if(a->pipeline){
			j.key("pipeline");
			j.beginObj();
			j.keyU("plugin_id", a->pipeline->pluginID);
			j.keyU("plugin_data", a->pipeline->pluginData);
			j.endObj();
		}else j.keyNull("pipeline");
		j.endObj();
	}
	j.endArr();

	// ---- Geometries ----
	j.key("geometries");
	j.beginArr();
	for(size_t i = 0; i < geos.size(); i++)
		writeGeometry(j, geos[i], (int32_t)i, values);
	j.endArr();

	// ---- Lights ----
	j.key("lights");
	j.beginArr();
	{
		int32_t li = 0;
		for(LLLink *lnk = clump->lights.link.next; lnk != clump->lights.end(); lnk = lnk->next, li++){
			Light *l = Light::fromClump(lnk);
			j.beginObj();
			j.keyI("index", li);
			j.keyI("type", l->getType());
			j.keyU("flags", l->getFlags());
			j.key("color");
			j.beginArr(); j.f32(l->color.red); j.f32(l->color.green); j.f32(l->color.blue); j.f32(l->color.alpha); j.endArr();
			j.keyF("radius", l->radius);
			j.keyF("minus_cos_angle", l->minusCosAngle);
			int32_t fIdx = -1;
			if(l->getFrame()){
				auto it = frameIndex.find(l->getFrame());
				if(it != frameIndex.end()) fIdx = it->second;
			}
			j.keyI("frame", fIdx);
			j.endObj();
		}
	}
	j.endArr();

	// ---- Cameras ----
	j.key("cameras");
	j.beginArr();
	{
		int32_t ci = 0;
		for(LLLink *lnk = clump->cameras.link.next; lnk != clump->cameras.end(); lnk = lnk->next, ci++){
			Camera *c = Camera::fromClump(lnk);
			j.beginObj();
			j.keyI("index", ci);
			j.key("view_window");
			j.beginObj(); j.keyF("x", c->viewWindow.x); j.keyF("y", c->viewWindow.y); j.endObj();
			j.key("view_offset");
			j.beginObj(); j.keyF("x", c->viewOffset.x); j.keyF("y", c->viewOffset.y); j.endObj();
			j.keyF("near_plane", c->nearPlane);
			j.keyF("far_plane", c->farPlane);
			j.keyF("fog_plane", c->fogPlane);
			j.keyI("projection", c->projection);
			int32_t fIdx = -1;
			if(c->getFrame()){
				auto it = frameIndex.find(c->getFrame());
				if(it != frameIndex.end()) fIdx = it->second;
			}
			j.keyI("frame", fIdx);
			j.endObj();
		}
	}
	j.endArr();

	// ---- Clump world bounds from atomic local bounds * LTM ----
	{
		bool any = false;
		V3d mn = {0,0,0}, mx = {0,0,0};
		for(LLLink *lnk = clump->atomics.link.next; lnk != clump->atomics.end(); lnk = lnk->next){
			Atomic *a = Atomic::fromClump(lnk);
			Geometry *g = a->geometry;
			if(!g || g->numMorphTargets <= 0 || !g->morphTargets[0].vertices) continue;
			Matrix *ltm = a->getFrame()->getLTM();
			for(int32_t k = 0; k < g->numVertices; k++){
				V3d p = g->morphTargets[0].vertices[k];
				V3d w;
				V3d::transformPoints(&w, &p, 1, ltm);
				if(!any){ mn = mx = w; any = true; }
				if(w.x < mn.x) mn.x = w.x; if(w.x > mx.x) mx.x = w.x;
				if(w.y < mn.y) mn.y = w.y; if(w.y > mx.y) mx.y = w.y;
				if(w.z < mn.z) mn.z = w.z; if(w.z > mx.z) mx.z = w.z;
			}
		}
		j.key("world_bounds");
		if(any){
			V3d c = {(mn.x+mx.x)*0.5f, (mn.y+mx.y)*0.5f, (mn.z+mx.z)*0.5f};
			V3d d = {(mx.x-mn.x)*0.5f, (mx.y-mn.y)*0.5f, (mx.z-mn.z)*0.5f};
			float radius = sqrtf(d.x*d.x + d.y*d.y + d.z*d.z);
			j.beginObj();
			j.key("min"); writeV3(j, mn);
			j.key("max"); writeV3(j, mx);
			j.key("center"); writeV3(j, c);
			j.keyF("radius", radius);
			j.endObj();
		}else
			j.nullv();
	}

	// ---- Summary counts ----
	{
		int64_t totalVerts = 0, totalTris = 0, totalMats = 0, totalTexturedMats = 0, totalIndices = 0;
		for(Geometry *g : geos){
			totalVerts += g->numVertices;
			totalTris += g->numTriangles;
			totalMats += g->matList.numMaterials;
			for(int32_t m = 0; m < g->matList.numMaterials; m++)
				if(g->matList.materials[m]->texture) totalTexturedMats++;
			if(g->meshHeader) totalIndices += g->meshHeader->totalIndices;
		}
		j.key("totals");
		j.beginObj();
		j.keyI("frames", (int64_t)dumpFrames.size());
		j.keyI("geometries", (int64_t)geos.size());
		j.keyI("atomics", clump->countAtomics());
		j.keyI("lights", clump->countLights());
		j.keyI("cameras", clump->countCameras());
		j.keyI("vertices", totalVerts);
		j.keyI("triangles", totalTris);
		j.keyI("materials", totalMats);
		j.keyI("textured_materials", totalTexturedMats);
		j.keyI("indices", totalIndices);
		j.endObj();
	}

	// ---- Raw extension chunks ----
	j.key("raw_extensions");
	j.beginArr();
	if(root)
		writeRawChunkFlat(j, *root, bytes, "", values);
	j.endArr();
	if(rawChunks && root){
		j.key("raw_chunk_tree");
		writeRawChunkTree(j, *root, bytes, values);
	}
	j.endObj();
}

// ---------------------------------------------------------------------------
// Driver
// ---------------------------------------------------------------------------

struct InputJob
{
	std::string kind; // "txd", "dff", "pair"
	std::string dffPath;
	std::string txdPath;
	std::string source;
};

static bool
readFile(const std::string &path, std::vector<uint8_t> &out)
{
	std::ifstream f(path, std::ios::binary);
	if(!f) return false;
	f.seekg(0, std::ios::end);
	std::streamoff n = f.tellg();
	if(n < 0) return false;
	f.seekg(0, std::ios::beg);
	out.resize((size_t)n);
	if(n > 0)
		f.read((char*)out.data(), n);
	return (bool)f || n == 0;
}

static std::string
basenameOf(const std::string &p)
{
	size_t slash = p.find_last_of("/\\");
	return slash == std::string::npos ? p : p.substr(slash+1);
}

static TexDictionary *
loadTXD(const std::string &path, std::vector<uint8_t> &raw, RawChunk &root, bool &haveRoot)
{
	raw.clear();
	haveRoot = false;
	if(!readFile(path, raw)){
		fprintf(stderr, "librw_dump: cannot read %s\n", path.c_str());
		return nil;
	}
	haveRoot = parseRawChunk(raw, 0, raw.size(), root);
	if(haveRoot)
		rw::version = root.version;
	StreamMemory in;
	in.open(raw.data(), (uint32)raw.size());
	TexDictionary *txd = nil;
	if(findChunk(&in, ID_TEXDICTIONARY, nil, nil))
		txd = TexDictionary::streamRead(&in);
	else
		fprintf(stderr, "librw_dump: no TXD chunk in %s\n", path.c_str());
	in.close();
	return txd;
}

static Clump *
loadDFF(const std::string &path, std::vector<uint8_t> &raw, RawChunk &root, bool &haveRoot,
        std::vector<RawFrameInfo> &rawFrames,
        uint32_t &rawNumAtomics, uint32_t &rawNumLights, uint32_t &rawNumCameras)
{
	raw.clear();
	haveRoot = false;
	rawFrames.clear();
	if(!readFile(path, raw)){
		fprintf(stderr, "librw_dump: cannot read %s\n", path.c_str());
		return nil;
	}
	haveRoot = parseRawChunk(raw, 0, raw.size(), root);
	if(haveRoot){
		rw::version = root.version;
		extractRawFrameInfo(raw, root, rawFrames, rawNumAtomics, rawNumLights, rawNumCameras);
	}
	StreamMemory in;
	in.open(raw.data(), (uint32)raw.size());
	Clump *clump = nil;
	if(findChunk(&in, ID_CLUMP, nil, nil))
		clump = Clump::streamRead(&in);
	else
		fprintf(stderr, "librw_dump: no CLUMP chunk in %s\n", path.c_str());
	in.close();
	if(clump == nil)
		fprintf(stderr, "librw_dump: failed to parse DFF %s\n", path.c_str());
	return clump;
}

int
main(int argc, char **argv)
{
	std::vector<InputJob> jobs;
	std::string outPath;
	bool values = false, rawChunks = false, pretty = true;

	for(int i = 1; i < argc; i++){
		std::string a = argv[i];
		auto need = [&](const char *name) -> std::string {
			if(i+1 >= argc){
				fprintf(stderr, "librw_dump: %s needs an argument\n", name);
				exit(2);
			}
			return argv[++i];
		};
		if(a == "--txd"){
			std::string p = need("--txd");
			InputJob j; j.kind = "txd"; j.txdPath = p; j.source = basenameOf(p);
			jobs.push_back(j);
		}else if(a == "--dff"){
			std::string p = need("--dff");
			InputJob j; j.kind = "dff"; j.dffPath = p; j.source = basenameOf(p);
			jobs.push_back(j);
		}else if(a == "--pair"){
			std::string p = need("--pair");
			size_t comma = p.find(',');
			if(comma == std::string::npos){
				fprintf(stderr, "librw_dump: --pair expects DFF,TXD\n");
				return 2;
			}
			InputJob j; j.kind = "pair";
			j.dffPath = p.substr(0, comma);
			j.txdPath = p.substr(comma+1);
			j.source = basenameOf(j.dffPath) + "+" + basenameOf(j.txdPath);
			jobs.push_back(j);
		}else if(a == "--out"){
			outPath = need("--out");
		}else if(a == "--values"){
			values = true;
		}else if(a == "--raw-chunks"){
			rawChunks = true;
		}else if(a == "--compact"){
			pretty = false;
		}else if(a == "--pretty"){
			pretty = true;
		}else if(a == "--help" || a == "-h"){
			fprintf(stderr,
				"usage: %s [--txd FILE] [--dff FILE] [--pair DFF,TXD] [--out FILE]\n"
				"          [--values] [--raw-chunks] [--pretty|--compact]\n", argv[0]);
			return 0;
		}else{
			fprintf(stderr, "librw_dump: unknown argument %s\n", a.c_str());
			return 2;
		}
	}
	if(jobs.empty()){
		fprintf(stderr, "librw_dump: no inputs (use --txd/--dff/--pair)\n");
		return 2;
	}

	if(!Engine::init()){
		fprintf(stderr, "librw_dump: Engine::init failed\n");
		return 1;
	}
	// Match tools/clumpview plugin set.
	registerMeshPlugin();
	registerNativeDataPlugin();
	registerAtomicRightsPlugin();
	registerMaterialRightsPlugin();
	registerSkinPlugin();
	registerUserDataPlugin();
	registerHAnimPlugin();
	registerMatFXPlugin();
	registerUVAnimPlugin();

	if(!Engine::open(nil)){
		fprintf(stderr, "librw_dump: Engine::open failed\n");
		return 1;
	}
	if(!Engine::start()){
		fprintf(stderr, "librw_dump: Engine::start failed\n");
		return 1;
	}
	// Keep material texture names even without a TXD; paired TXD lookup still wins.
	Texture::setLoadTextures(0);
	Texture::setCreateDummies(1);

	struct LoadedTXD {
		TexDictionary *txd;
		std::string source;
		std::vector<uint8_t> raw;
		RawChunk root;
		bool haveRoot;
	};
	struct LoadedClump {
		Clump *clump;
		std::string source;
		std::vector<uint8_t> raw;
		RawChunk root;
		bool haveRoot;
		std::vector<RawFrameInfo> rawFrames;
		uint32_t rawNumAtomics, rawNumLights, rawNumCameras;
		int32_t pairedTxd;
	};
	std::vector<LoadedTXD> txds;
	std::vector<LoadedClump> clumps;
	std::vector<std::string> inputKinds, inputSources;
	std::vector<int64_t> inputSizes;
	std::vector<std::string> inputHashes;

	for(const InputJob &job : jobs){
		if(job.kind == "txd"){
			LoadedTXD lt;
			lt.source = job.source;
			lt.haveRoot = false;
			lt.txd = loadTXD(job.txdPath, lt.raw, lt.root, lt.haveRoot);
			inputKinds.push_back("txd");
			inputSources.push_back(job.source);
			inputSizes.push_back((int64_t)lt.raw.size());
			inputHashes.push_back(hex64(fnv1a(lt.raw.data(), lt.raw.size())));
			txds.push_back(std::move(lt));
		}else if(job.kind == "dff"){
			LoadedClump lc;
			lc.source = job.source;
			lc.haveRoot = false;
			lc.rawNumAtomics = lc.rawNumLights = lc.rawNumCameras = 0;
			lc.pairedTxd = -1;
			TexDictionary::setCurrent(nil);
			lc.clump = loadDFF(job.dffPath, lc.raw, lc.root, lc.haveRoot,
			                   lc.rawFrames, lc.rawNumAtomics, lc.rawNumLights, lc.rawNumCameras);
			inputKinds.push_back("dff");
			inputSources.push_back(job.source);
			inputSizes.push_back((int64_t)lc.raw.size());
			inputHashes.push_back(hex64(fnv1a(lc.raw.data(), lc.raw.size())));
			clumps.push_back(std::move(lc));
		}else if(job.kind == "pair"){
			LoadedTXD lt;
			lt.source = basenameOf(job.txdPath);
			lt.haveRoot = false;
			lt.txd = loadTXD(job.txdPath, lt.raw, lt.root, lt.haveRoot);
			int32_t txdIdx = (int32_t)txds.size();
			inputKinds.push_back("txd");
			inputSources.push_back(lt.source);
			inputSizes.push_back((int64_t)lt.raw.size());
			inputHashes.push_back(hex64(fnv1a(lt.raw.data(), lt.raw.size())));
			txds.push_back(std::move(lt));
			LoadedTXD &storedTXD = txds.back();
			if(storedTXD.txd)
				TexDictionary::setCurrent(storedTXD.txd);
			else
				TexDictionary::setCurrent(nil);

			LoadedClump lc;
			lc.source = job.source;
			lc.haveRoot = false;
			lc.rawNumAtomics = lc.rawNumLights = lc.rawNumCameras = 0;
			lc.pairedTxd = txdIdx;
			lc.clump = loadDFF(job.dffPath, lc.raw, lc.root, lc.haveRoot,
			                   lc.rawFrames, lc.rawNumAtomics, lc.rawNumLights, lc.rawNumCameras);
			TexDictionary::setCurrent(nil);
			inputKinds.push_back("dff");
			inputSources.push_back(job.source);
			inputSizes.push_back((int64_t)lc.raw.size());
			inputHashes.push_back(hex64(fnv1a(lc.raw.data(), lc.raw.size())));
			clumps.push_back(std::move(lc));
		}
	}

	JsonWriter j(pretty);
	j.beginObj();
	j.key("schema"); j.str("librw-oracle-dump/1");
	j.key("generator");
	j.beginObj();
	j.key("name"); j.str("librw_dump");
	j.key("platform"); j.str("NULL");
	j.key("rw_platform"); j.i64(PLATFORM_NULL);
	j.key("compile_platform"); j.str("RW_NULL");
	j.key("version"); j.i64(0x36003);
	j.key("build"); j.i64(0xFFFF);
	j.keyBool("values_included", values);
	j.keyBool("raw_chunks_included", rawChunks);
	j.endObj();
	j.key("inputs");
	j.beginArr();
	for(size_t i = 0; i < inputSources.size(); i++){
		j.beginObj();
		j.key("kind"); j.str(inputKinds[i]);
		j.key("source"); j.str(inputSources[i]);
		j.keyI("file_size", inputSizes[i]);
		j.key("file_hash"); j.str(inputHashes[i]);
		j.endObj();
	}
	j.endArr();
	j.key("txds");
	j.beginArr();
	for(LoadedTXD &lt : txds)
		writeTXD(j, lt.txd, lt.source, lt.raw, lt.haveRoot ? &lt.root : nil, values, rawChunks);
	j.endArr();
	j.key("clumps");
	j.beginArr();
	for(LoadedClump &lc : clumps)
		writeClump(j, lc.clump, lc.source, lc.raw, lc.haveRoot ? &lc.root : nil,
		           lc.rawFrames, lc.rawNumAtomics, lc.rawNumLights, lc.rawNumCameras,
		           lc.pairedTxd, values, rawChunks);
	j.endArr();
	j.endObj();
	j.out += '\n';

	if(!outPath.empty()){
		std::ofstream f(outPath, std::ios::binary);
		if(!f){
			fprintf(stderr, "librw_dump: cannot write %s\n", outPath.c_str());
			return 1;
		}
		f.write(j.out.data(), j.out.size());
	}else
		fwrite(j.out.data(), 1, j.out.size(), stdout);

	// Cleanup (clumps first so shared texture refs drop before TXDs).
	for(LoadedClump &lc : clumps)
		if(lc.clump)
			lc.clump->destroy();
	for(LoadedTXD &lt : txds)
		if(lt.txd)
			lt.txd->destroy();
	Engine::stop();
	Engine::close();
	Engine::term();
	return 0;
}
