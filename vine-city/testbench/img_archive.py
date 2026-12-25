#!/usr/bin/env python3
"""Minimal GTA VC IMG archive directory lister/extractor (for oracle corpus).

GTA3/VC IMG v1 directory entries are 32 bytes: u32 offset_sectors, u32
size_sectors, char name[24].  Data lives in the sibling .img at
offset*2048, size bytes (sector-rounded read).
"""
from __future__ import annotations
import argparse, struct, sys
from pathlib import Path


def read_dir(dir_path: Path):
    raw = dir_path.read_bytes()
    entries = []
    for i in range(0, len(raw) - 31, 32):
        off, size, name = struct.unpack_from("<II24s", raw, i)
        name = name.split(b"\0", 1)[0].decode("ascii", "replace")
        if name:
            entries.append((name, off, size))
    return entries


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir_path", type=Path, nargs="?",
                    default=Path("/var/home/boris/Projects/vine/vine-city/references/gtavc/models/gta3.dir"))
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--match", action="append", default=[], help="case-insensitive name substring")
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--extract", action="append", default=[], help="exact entry name to extract")
    args = ap.parse_args()
    entries = read_dir(args.dir_path)
    if args.list or (not args.extract):
        for name, off, size in entries:
            low = name.lower()
            if args.match and not any(m.lower() in low for m in args.match):
                continue
            print(f"{name}\t{off}\t{size}")
    if args.extract:
        if not args.out_dir:
            ap.error("--extract requires --out-dir")
        args.out_dir.mkdir(parents=True, exist_ok=True)
        img = args.dir_path.with_suffix(".img").read_bytes()
        wanted = {n.lower(): n for n in args.extract}
        found = {}
        for name, off, size in entries:
            low = name.lower()
            if low in wanted and low not in found:
                data = img[off * 2048:(off + size) * 2048]
                out = args.out_dir / name
                out.write_bytes(data)
                found[low] = (name, len(data))
        missing = sorted(set(wanted) - set(found))
        print(f"extracted {len(found)}/{len(wanted)} entries to {args.out_dir}")
        if missing:
            print("missing:", ", ".join(missing), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
