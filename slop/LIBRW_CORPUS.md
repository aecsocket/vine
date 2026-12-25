# LIBRW_CORPUS — VC asset corpus for oracle/parity tests

VC assets live under git-ignored `vine-city/references/gtavc`.  Loose files:
- `extracted/infernus.dff`, `extracted/infernus.txd`
- `models/generic/wheels.DFF`, `models/generic/wheels.TXD`
- `models/generic/{air_vlo,arrow,zonecylb}.DFF`
- `models/*.txd`, `txd/*.txd`, `anim/ped.ifp`, `anim/cuts.img`

Most world/vehicle/ped assets are in `models/gta3.img` + `models/gta3.dir`
(6043 entries: 4617 DFF, 1368 TXD, 28 IFP, 30 COL in VC).  Helper:
`vine-city/testbench/img_archive.py` (in the librw-port integration branch)
lists and extracts entries (IMG v1: 32-byte dir entries, 2048-byte sectors).

Representative oracle corpus candidates (extracted to `/tmp/opencode/librw_corpus`
during initial setup; never commit game assets):
- vehicles: `infernus.dff/txd`, `admiral.dff/txd`, `banshee.dff/txd`, `taxi.DFF/txd`
- skinned ped: `player.dff/txd` (Skin plugin, bones) plus other `player*.dff`
- wheels/shared: `models/generic/wheels.DFF/TXD`
- world/buildings: pick from `gta3.dir` names (`lh_*`, `LOD*`, `gf_*`) with
  TXDs; later use IDE/IPL for placement/WorldSector tests.
- animations: `anim/ped.ifp`, `anim/cuts.img` (GTA IFP/cuts; librw Anim chunks
  for RW-native `.anm` where available).

Use extracted files for cross-checking librw NULL-platform oracle dumps and
Vine parser; ensure any large/temp extracted assets live under `/tmp` or
git-ignored paths, not in commits.
