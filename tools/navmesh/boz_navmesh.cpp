// boz-navmesh: build stock Detour v7 tiles for BOZ levels with Recast.
//
// bozkit writes a request file and reads the tiles back; it then re-packs them into BOZ's
// widened dtPoly / dtOffMeshConnection layout and restores the game's polygon tags. This program
// only knows standard Recast/Detour and follows the RecastDemo tiled build (Sample_TileMesh).
//
// Request (little-endian):
//   char[4] "BOZN", u32 version (1, or 2/3 followed by u32 options: bit 0 skips the low-hanging
//   obstacle filter, bit 1 the ledge filter, bit 2 the low-height filter; bits 3-4 select region
//   partitioning: 0 watershed, 1 monotone, 2 layers)
//   f32 cellSize, cellHeight, agentHeight, agentRadius, agentMaxClimb, agentMaxSlope
//   i32 regionMinSize, regionMergeSize; f32 edgeMaxLen, edgeMaxError; i32 vertsPerPoly
//   f32 detailSampleDist, detailSampleMaxError; f32 tileWidth; f32 origin[3]; f32 bmin[3], bmax[3]
//   u32 vertexCount, f32 vertices[3 * vertexCount]      (metres, Y up)
//   u32 triangleCount, i32 triangles[3 * triangleCount]
//   (version 3) u8 blocking[triangleCount]: 1 = an obstacle that is never walkable on top
//   (version 4) u32 volumeCount, per volume: u8 id (1-62), u32 n, f32 xz[2 * n] (convex), f32 ymin,
//   ymax: floor inside is marked with the id (rcMarkConvexPolyArea), so polygons split along the
//   volume, and its polygons get flags 1 | id << 8 (bozkit turns them into door tags)
//   (version 5) the volumes' ids are u16 (1-32767, each tile numbers the ones it holds itself, at
//   most 62) and their polygons get flags 0x8000 | id; then what the modder painted: f32 cell
//   size, f32 bump, u32 cellCount, per cell: i32 x, i32 z (column: world position / cell size,
//   rounded down), f32 height, u8 kind (0 none, 1 walkable, 2 blocked, 3 smooth floor), u16 id (0,
//   or marked like a volume). See Paint below.
//   u32 tileCount, i32 tiles[2 * tileCount]              (tile x, tile y)
//   u32 linkCount, per link: f32 start[3], f32 end[3], f32 radius, u8 bidirectional, u32 userId
// Reply:
//   char[4] "BOZT", u32 tileCount, per tile: i32 x, i32 y, u32 size, u8 data[size]
//   (tiles without walkable polygons are left out)

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <cstring>
#include <unordered_map>
#include <vector>

#include "DetourNavMeshBuilder.h"
#include "Recast.h"

namespace {

struct Link {
	float start[3], end[3], radius;
	unsigned char bidirectional;
	unsigned int userId;
};

struct Request {
	float cs, ch, agentHeight, agentRadius, agentClimb, agentSlope;
	int regionMinSize, regionMergeSize;
	float edgeMaxLen, edgeMaxError;
	int vertsPerPoly;
	float detailSampleDist, detailSampleMaxError, tileWidth;
	float origin[3], bmin[3], bmax[3];
	uint32_t options = 0;
	std::vector<float> verts;
	std::vector<int> tris;
	std::vector<unsigned char> blocking;  // per triangle (version 3); empty: none
	struct Volume { unsigned short id; std::vector<float> verts; float ymin, ymax; };
	std::vector<Volume> volumes;          // version 4
	bool wideIds = false;                 // version 5: flags 0x8000 | id
	struct Cell { float y; unsigned char kind; unsigned short id; };
	float paintCell = 0.1f, bump = 0.6f;  // version 5
	std::unordered_map<uint64_t, std::vector<Cell>> paint;
	std::vector<int> tiles;
	std::vector<Link> links;
};

uint64_t columnKey(int x, int z) { return (uint64_t)(uint32_t)x << 32 | (uint32_t)z; }

struct Reader {
	FILE* file;
	bool ok = true;
	template <typename T> T get() {
		T value{};
		if (std::fread(&value, sizeof(T), 1, file) != 1) ok = false;
		return value;
	}
	template <typename T> void get(T* values, size_t count) {
		if (count && std::fread(values, sizeof(T), count, file) != count) ok = false;
	}
};

bool readRequest(const char* path, Request& r) {
	FILE* file = std::fopen(path, "rb");
	if (!file) return false;
	Reader in{file};
	char magic[4];
	in.get(magic, 4);
	uint32_t version = in.get<uint32_t>();
	if (std::memcmp(magic, "BOZN", 4) != 0 || version < 1 || version > 5) {
		std::fclose(file);
		return false;
	}
	if (version >= 2) r.options = in.get<uint32_t>();
	r.cs = in.get<float>(); r.ch = in.get<float>();
	r.agentHeight = in.get<float>(); r.agentRadius = in.get<float>();
	r.agentClimb = in.get<float>(); r.agentSlope = in.get<float>();
	r.regionMinSize = in.get<int32_t>(); r.regionMergeSize = in.get<int32_t>();
	r.edgeMaxLen = in.get<float>(); r.edgeMaxError = in.get<float>();
	r.vertsPerPoly = in.get<int32_t>();
	r.detailSampleDist = in.get<float>(); r.detailSampleMaxError = in.get<float>();
	r.tileWidth = in.get<float>();
	in.get(r.origin, 3); in.get(r.bmin, 3); in.get(r.bmax, 3);
	r.verts.resize(in.get<uint32_t>() * 3); in.get(r.verts.data(), r.verts.size());
	r.tris.resize(in.get<uint32_t>() * 3); in.get(r.tris.data(), r.tris.size());
	if (version >= 3) {
		r.blocking.resize(r.tris.size() / 3);
		in.get(r.blocking.data(), r.blocking.size());
	}
	if (version >= 4) {
		r.volumes.resize(in.get<uint32_t>());
		for (Request::Volume& volume : r.volumes) {
			volume.id = version >= 5 ? in.get<uint16_t>() : in.get<uint8_t>();
			uint32_t n = in.get<uint32_t>();
			std::vector<float> xz(n * 2);
			in.get(xz.data(), xz.size());
			volume.ymin = in.get<float>();
			volume.ymax = in.get<float>();
			for (uint32_t i = 0; i < n; ++i) {
				volume.verts.push_back(xz[i * 2]);
				volume.verts.push_back(volume.ymin);
				volume.verts.push_back(xz[i * 2 + 1]);
			}
		}
	}
	if (version >= 5) {
		r.wideIds = true;
		r.paintCell = in.get<float>();
		r.bump = in.get<float>();
		uint32_t count = in.get<uint32_t>();
		for (uint32_t i = 0; i < count && in.ok; ++i) {
			int32_t x = in.get<int32_t>(), z = in.get<int32_t>();
			Request::Cell cell;
			cell.y = in.get<float>();
			cell.kind = in.get<uint8_t>();
			cell.id = in.get<uint16_t>();
			r.paint[columnKey(x, z)].push_back(cell);
		}
	}
	r.tiles.resize(in.get<uint32_t>() * 2); in.get(r.tiles.data(), r.tiles.size());
	r.links.resize(in.get<uint32_t>());
	for (Link& link : r.links) {
		in.get(link.start, 3); in.get(link.end, 3);
		link.radius = in.get<float>();
		link.bidirectional = in.get<uint8_t>();
		link.userId = in.get<uint32_t>();
	}
	std::fclose(file);
	return in.ok;
}

// Paint: what the modder painted over the generated floor, per column of the grid.
// Smooth floor replaces the bumps up to r.bump above it with a flat surface (anything taller still
// blocks); walkable turns a surface on however steep, high or close to a wall; blocked turns it
// off. Painted floor is kept whole: the erosion by the agent's radius does not shrink it.
enum { PAINT_NONE, PAINT_WALKABLE, PAINT_BLOCKED, PAINT_FLOOR };
const float PAINT_REACH = 0.4f;  // metres from the painted height to the surface it means

class TilePaint {
public:
	TilePaint(const Request& r, const rcConfig& cfg, int tx, int ty) : r(r), cfg(cfg) {
		if (r.paint.empty()) return;
		// Columns of both grids are counted from whole cells, so none is skipped by rounding.
		const double cs = std::round(cfg.cs * 1e6) / 1e6, size = std::round(r.paintCell * 1e6) / 1e6;
		for (int z = 0; z < cfg.height; ++z)
			for (int x = 0; x < cfg.width; ++x) {
				double wx = r.origin[0] + ((double)tx * cfg.tileSize + x - cfg.borderSize + 0.5) * cs;
				double wz = r.origin[2] + ((double)ty * cfg.tileSize + z - cfg.borderSize + 0.5) * cs;
				auto found = r.paint.find(columnKey((int)std::floor(wx / size + 1e-5),
				                                    (int)std::floor(wz / size + 1e-5)));
				if (found != r.paint.end()) columns.push_back({x, z, &found->second});
			}
	}

	bool empty() const { return columns.empty(); }

	// Ids of the named areas painted in this tile.
	void collect(std::vector<unsigned short>& ids) const {
		for (const Column& c : columns)
			for (const Request::Cell& cell : *c.cells)
				if (cell.id && std::find(ids.begin(), ids.end(), cell.id) == ids.end())
					ids.push_back(cell.id);
	}

	// Before the compact heightfield is made (it leaves unwalkable surfaces out).
	void apply(rcContext& ctx, rcHeightfield& solid) const {
		for (const Column& c : columns) {
			for (const Request::Cell& cell : *c.cells)
				if (cell.kind == PAINT_FLOOR) lay(ctx, solid, c, cell);
			for (const Request::Cell& cell : *c.cells) {
				if (cell.kind != PAINT_WALKABLE) continue;
				rcSpan* best = nullptr;
				float bestGap = PAINT_REACH;
				for (rcSpan* s = solid.spans[c.x + c.z * solid.width]; s; s = s->next) {
					float gap = std::fabs(cfg.bmin[1] + s->smax * cfg.ch - cell.y);
					int top = s->next ? (int)s->next->smin : 0xffff;
					if (gap <= bestGap && top - (int)s->smax >= cfg.walkableHeight) {
						best = s;
						bestGap = gap;
					}
				}
				if (best) best->area = RC_WALKABLE_AREA;
			}
		}
	}

	// After erosion: painted floor comes back whole.
	void restore(rcCompactHeightfield& chf) const {
		for (const Column& c : columns)
			for (const Request::Cell& cell : *c.cells)
				if (cell.kind == PAINT_WALKABLE || cell.kind == PAINT_FLOOR) {
					int i = find(chf, c, cell.y);
					if (i >= 0 && chf.areas[i] == RC_NULL_AREA) chf.areas[i] = RC_WALKABLE_AREA;
				}
	}

	void mark(rcCompactHeightfield& chf, const std::vector<unsigned short>& ids) const {
		for (const Column& c : columns)
			for (const Request::Cell& cell : *c.cells)
				if (cell.id) {
					int i = find(chf, c, cell.y);
					if (i >= 0 && chf.areas[i] != RC_NULL_AREA)
						chf.areas[i] = (unsigned char)(std::find(ids.begin(), ids.end(), cell.id) -
						                               ids.begin() + 1);
				}
	}

	void block(rcCompactHeightfield& chf) const {
		for (const Column& c : columns)
			for (const Request::Cell& cell : *c.cells)
				if (cell.kind == PAINT_BLOCKED) {
					int i = find(chf, c, cell.y);
					if (i >= 0) chf.areas[i] = RC_NULL_AREA;
				}
	}

private:
	struct Column { int x, z; const std::vector<Request::Cell>* cells; };

	void lay(rcContext& ctx, rcHeightfield& solid, const Column& c, const Request::Cell& cell) const {
		const int floor = (int)std::lround((cell.y - cfg.bmin[1]) / cfg.ch);
		if (floor < 1 || floor > RC_SPAN_MAX_HEIGHT) return;
		const int head = floor + cfg.walkableHeight, limit = floor + (int)std::ceil(r.bump / cfg.ch);
		rcSpan** column = &solid.spans[c.x + c.z * solid.width];
		for (rcSpan* s = *column; s; s = s->next)
			if ((int)s->smin < head && (int)s->smax > limit) return;  // a wall or a low beam
		struct Piece { int lo, hi; unsigned area; };
		std::vector<Piece> pieces;
		for (rcSpan* s = *column; s; s = s->next) {
			Piece p{(int)s->smin, (int)s->smax, s->area};
			if (p.lo < head) {
				p.hi = std::min(p.hi, floor - 1);
				if (p.hi <= p.lo) continue;                 // a bump: gone
				if (floor - 1 - p.hi < cfg.walkableHeight) p.area = RC_NULL_AREA;  // no headroom now
			}
			pieces.push_back(p);
		}
		pieces.push_back({floor - 1, floor, RC_WALKABLE_AREA});
		*column = nullptr;   // the spans stay in the heightfield's pool
		for (const Piece& p : pieces)
			rcAddSpan(&ctx, solid, c.x, c.z, (unsigned short)p.lo, (unsigned short)p.hi,
			          (unsigned char)p.area, -1);   // -1: a merged span keeps the upper one's area
	}

	int find(const rcCompactHeightfield& chf, const Column& c, float y) const {
		const rcCompactCell& cell = chf.cells[c.x + c.z * chf.width];
		int best = -1;
		float bestGap = PAINT_REACH;
		for (int i = (int)cell.index, n = (int)(cell.index + cell.count); i < n; ++i) {
			float gap = std::fabs(chf.bmin[1] + chf.spans[i].y * chf.ch - y);
			if (gap <= bestGap) {
				best = i;
				bestGap = gap;
			}
		}
		return best;
	}

	const Request& r;
	const rcConfig& cfg;
	std::vector<Column> columns;
};

// Recast build of one tile; returns Detour tile data (dtAlloc'd) or nullptr when empty.
unsigned char* buildTile(const Request& r, int tx, int ty, const std::vector<int>& tileTris,
                         const std::vector<unsigned char>& tileBlocking, int& dataSize) {
	rcContext ctx(false);
	rcConfig cfg{};
	cfg.cs = r.cs;
	cfg.ch = r.ch;
	cfg.walkableSlopeAngle = r.agentSlope;
	cfg.walkableHeight = (int)std::ceil(r.agentHeight / cfg.ch);
	cfg.walkableClimb = (int)std::floor(r.agentClimb / cfg.ch);
	cfg.walkableRadius = (int)std::ceil(r.agentRadius / cfg.cs);
	cfg.maxEdgeLen = (int)(r.edgeMaxLen / r.cs);
	cfg.maxSimplificationError = r.edgeMaxError;
	cfg.minRegionArea = r.regionMinSize * r.regionMinSize;
	cfg.mergeRegionArea = r.regionMergeSize * r.regionMergeSize;
	cfg.maxVertsPerPoly = r.vertsPerPoly;
	cfg.tileSize = (int)std::lround(r.tileWidth / r.cs);
	cfg.borderSize = cfg.walkableRadius + 3;
	cfg.width = cfg.tileSize + cfg.borderSize * 2;
	cfg.height = cfg.tileSize + cfg.borderSize * 2;
	cfg.detailSampleDist = r.detailSampleDist < 0.9f ? 0 : r.cs * r.detailSampleDist;
	cfg.detailSampleMaxError = r.ch * r.detailSampleMaxError;

	float tileBmin[3] = {r.origin[0] + tx * r.tileWidth, r.bmin[1], r.origin[2] + ty * r.tileWidth};
	float tileBmax[3] = {tileBmin[0] + r.tileWidth, r.bmax[1], tileBmin[2] + r.tileWidth};
	rcVcopy(cfg.bmin, tileBmin);
	rcVcopy(cfg.bmax, tileBmax);
	cfg.bmin[0] -= cfg.borderSize * cfg.cs;
	cfg.bmin[2] -= cfg.borderSize * cfg.cs;
	cfg.bmax[0] += cfg.borderSize * cfg.cs;
	cfg.bmax[2] += cfg.borderSize * cfg.cs;

	const TilePaint paint(r, cfg, tx, ty);
	if (tileTris.empty() && paint.empty()) return nullptr;
	// The volumes and named areas this tile holds, numbered from 1 (Recast has 62 area ids).
	std::vector<unsigned short> ids;
	std::vector<const Request::Volume*> volumes;
	for (const Request::Volume& volume : r.volumes) {
		float lo[2] = {1e30f, 1e30f}, hi[2] = {-1e30f, -1e30f};
		for (size_t i = 0; i < volume.verts.size(); i += 3) {
			lo[0] = std::fmin(lo[0], volume.verts[i]); hi[0] = std::fmax(hi[0], volume.verts[i]);
			lo[1] = std::fmin(lo[1], volume.verts[i + 2]); hi[1] = std::fmax(hi[1], volume.verts[i + 2]);
		}
		if (hi[0] < cfg.bmin[0] || lo[0] > cfg.bmax[0] || hi[1] < cfg.bmin[2] || lo[1] > cfg.bmax[2])
			continue;
		volumes.push_back(&volume);
		if (std::find(ids.begin(), ids.end(), volume.id) == ids.end()) ids.push_back(volume.id);
	}
	paint.collect(ids);
	if (ids.size() > 62) {
		std::fprintf(stderr, "boz-navmesh: tile %d %d holds %d doors, blockers and areas (62 at most)\n",
		             tx, ty, (int)ids.size());
		std::exit(3);
	}
	rcHeightfield* solid = rcAllocHeightfield();
	if (!solid || !rcCreateHeightfield(&ctx, *solid, cfg.width, cfg.height, cfg.bmin, cfg.bmax,
	                                   cfg.cs, cfg.ch)) {
		rcFreeHeightField(solid);
		return nullptr;
	}
	std::vector<unsigned char> areas(tileTris.size() / 3, 0);
	rcMarkWalkableTriangles(&ctx, cfg.walkableSlopeAngle, r.verts.data(), (int)r.verts.size() / 3,
	                        tileTris.data(), (int)tileTris.size() / 3, areas.data());
	for (size_t i = 0; i < tileBlocking.size(); ++i)
		if (tileBlocking[i]) areas[i] = RC_NULL_AREA;  // obstacles block but are never floor
	rcRasterizeTriangles(&ctx, r.verts.data(), (int)r.verts.size() / 3, tileTris.data(),
	                     areas.data(), (int)tileTris.size() / 3, *solid, cfg.walkableClimb);
	if (!(r.options & 1)) rcFilterLowHangingWalkableObstacles(&ctx, cfg.walkableClimb, *solid);
	if (!(r.options & 2)) rcFilterLedgeSpans(&ctx, cfg.walkableHeight, cfg.walkableClimb, *solid);
	if (!(r.options & 4)) rcFilterWalkableLowHeightSpans(&ctx, cfg.walkableHeight, *solid);

	paint.apply(ctx, *solid);

	rcCompactHeightfield* chf = rcAllocCompactHeightfield();
	bool built = chf && rcBuildCompactHeightfield(&ctx, cfg.walkableHeight, cfg.walkableClimb,
	                                              *solid, *chf);
	rcFreeHeightField(solid);
	built = built && rcErodeWalkableArea(&ctx, cfg.walkableRadius, *chf);
	if (built) {
		paint.restore(*chf);
		paint.mark(*chf, ids);   // before the volumes: a door's floor stays the door's
		for (const Request::Volume* volume : volumes)
			rcMarkConvexPolyArea(&ctx, volume->verts.data(), (int)volume->verts.size() / 3,
			                     volume->ymin, volume->ymax,
			                     (unsigned char)(std::find(ids.begin(), ids.end(), volume->id) -
			                                     ids.begin() + 1), *chf);
		paint.block(*chf);
	}
	const unsigned partition = (r.options >> 3) & 3;
	if (partition == 1) {
		built = built && rcBuildRegionsMonotone(&ctx, *chf, cfg.borderSize, cfg.minRegionArea,
		                                        cfg.mergeRegionArea);
	} else if (partition == 2) {
		built = built && rcBuildLayerRegions(&ctx, *chf, cfg.borderSize, cfg.minRegionArea);
	} else {
		built = built && rcBuildDistanceField(&ctx, *chf);
		built = built && rcBuildRegions(&ctx, *chf, cfg.borderSize, cfg.minRegionArea,
		                                cfg.mergeRegionArea);
	}
	rcContourSet* cset = built ? rcAllocContourSet() : nullptr;
	built = cset && rcBuildContours(&ctx, *chf, cfg.maxSimplificationError, cfg.maxEdgeLen, *cset);
	built = built && cset->nconts > 0;
	rcPolyMesh* pmesh = built ? rcAllocPolyMesh() : nullptr;
	built = pmesh && rcBuildPolyMesh(&ctx, *cset, cfg.maxVertsPerPoly, *pmesh);
	rcPolyMeshDetail* dmesh = built ? rcAllocPolyMeshDetail() : nullptr;
	built = dmesh && rcBuildPolyMeshDetail(&ctx, *pmesh, *chf, cfg.detailSampleDist,
	                                       cfg.detailSampleMaxError, *dmesh);
	rcFreeCompactHeightfield(chf);
	rcFreeContourSet(cset);
	unsigned char* data = nullptr;
	if (built && pmesh->npolys > 0) {
		std::vector<unsigned short> flags(pmesh->npolys, 0);
		for (int i = 0; i < pmesh->npolys; ++i) {
			unsigned char area = pmesh->areas[i];
			flags[i] = area == RC_WALKABLE_AREA ? 1
			         : (area > 0 && area <= ids.size())
			               ? (unsigned short)(r.wideIds ? 0x8000 | ids[area - 1] : 1 | (ids[area - 1] << 8))
			               : 0;
			pmesh->areas[i] = 0;  // BOZ keeps area 0; bozkit restores the game's flags
		}
		// Off-mesh links start in the tile that contains their start point.
		std::vector<float> linkVerts, linkRad;
		std::vector<unsigned short> linkFlags;
		std::vector<unsigned char> linkAreas, linkDir;
		std::vector<unsigned int> linkIds;
		for (const Link& link : r.links) {
			if (link.start[0] < tileBmin[0] || link.start[0] >= tileBmax[0] ||
			    link.start[2] < tileBmin[2] || link.start[2] >= tileBmax[2])
				continue;
			linkVerts.insert(linkVerts.end(), link.start, link.start + 3);
			linkVerts.insert(linkVerts.end(), link.end, link.end + 3);
			linkRad.push_back(link.radius);
			linkFlags.push_back(1);
			linkAreas.push_back(0);
			linkDir.push_back(link.bidirectional ? 1 : 0);
			linkIds.push_back(link.userId);
		}
		dtNavMeshCreateParams params{};
		params.verts = pmesh->verts;
		params.vertCount = pmesh->nverts;
		params.polys = pmesh->polys;
		params.polyAreas = pmesh->areas;
		params.polyFlags = flags.data();
		params.polyCount = pmesh->npolys;
		params.nvp = pmesh->nvp;
		params.detailMeshes = dmesh->meshes;
		params.detailVerts = dmesh->verts;
		params.detailVertsCount = dmesh->nverts;
		params.detailTris = dmesh->tris;
		params.detailTriCount = dmesh->ntris;
		params.offMeshConVerts = linkVerts.data();
		params.offMeshConRad = linkRad.data();
		params.offMeshConFlags = linkFlags.data();
		params.offMeshConAreas = linkAreas.data();
		params.offMeshConDir = linkDir.data();
		params.offMeshConUserID = linkIds.data();
		params.offMeshConCount = (int)linkIds.size();
		params.walkableHeight = r.agentHeight;
		params.walkableRadius = r.agentRadius;
		params.walkableClimb = r.agentClimb;
		params.tileX = tx;
		params.tileY = ty;
		params.tileLayer = 0;
		rcVcopy(params.bmin, pmesh->bmin);
		rcVcopy(params.bmax, pmesh->bmax);
		params.cs = cfg.cs;
		params.ch = cfg.ch;
		params.buildBvTree = true;
		if (!dtCreateNavMeshData(&params, &data, &dataSize)) data = nullptr;
	}
	rcFreePolyMesh(pmesh);
	rcFreePolyMeshDetail(dmesh);
	return data;
}

}  // namespace

int main(int argc, char** argv) {
	if (argc != 3) {
		std::fprintf(stderr, "usage: boz-navmesh request.bin tiles.bin\n");
		return 2;
	}
	Request r;
	if (!readRequest(argv[1], r)) {
		std::fprintf(stderr, "boz-navmesh: cannot read request %s\n", argv[1]);
		return 1;
	}
	FILE* out = std::fopen(argv[2], "wb");
	if (!out) {
		std::fprintf(stderr, "boz-navmesh: cannot write %s\n", argv[2]);
		return 1;
	}
	std::fwrite("BOZT", 1, 4, out);
	uint32_t written = 0;
	long countPos = std::ftell(out);
	std::fwrite(&written, 4, 1, out);
	const float pad = r.agentRadius + r.cs * 4;
	for (size_t t = 0; t < r.tiles.size(); t += 2) {
		int tx = r.tiles[t], ty = r.tiles[t + 1];
		float minX = r.origin[0] + tx * r.tileWidth - pad, maxX = minX + r.tileWidth + 2 * pad;
		float minZ = r.origin[2] + ty * r.tileWidth - pad, maxZ = minZ + r.tileWidth + 2 * pad;
		std::vector<int> tileTris;
		std::vector<unsigned char> tileBlocking;
		for (size_t i = 0; i < r.tris.size(); i += 3) {
			float lo[2] = {1e30f, 1e30f}, hi[2] = {-1e30f, -1e30f};
			for (int k = 0; k < 3; ++k) {
				const float* v = &r.verts[r.tris[i + k] * 3];
				lo[0] = std::fmin(lo[0], v[0]); hi[0] = std::fmax(hi[0], v[0]);
				lo[1] = std::fmin(lo[1], v[2]); hi[1] = std::fmax(hi[1], v[2]);
			}
			if (hi[0] >= minX && lo[0] <= maxX && hi[1] >= minZ && lo[1] <= maxZ) {
				tileTris.insert(tileTris.end(), &r.tris[i], &r.tris[i] + 3);
				if (!r.blocking.empty()) tileBlocking.push_back(r.blocking[i / 3]);
			}
		}
		int size = 0;
		unsigned char* data = buildTile(r, tx, ty, tileTris, tileBlocking, size);
		if (!data) continue;
		int32_t header[2] = {tx, ty};
		uint32_t usize = (uint32_t)size;
		std::fwrite(header, 4, 2, out);
		std::fwrite(&usize, 4, 1, out);
		std::fwrite(data, 1, size, out);
		dtFree(data);
		++written;
	}
	std::fseek(out, countPos, SEEK_SET);
	std::fwrite(&written, 4, 1, out);
	std::fclose(out);
	return 0;
}
