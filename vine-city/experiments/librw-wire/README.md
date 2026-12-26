# librw core ↔ plugins wiring + DFF/TXD writers test

Run from the repo/worktree root:

```sh
export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
python3 vine-city/experiments/librw-wire/run.py
```

`main.vi` exercises:
- typed plugin resolution (`plugins::wire::parse_clump_with_plugins`) on
  Infernus+wheels and `/tmp/opencode/librw_corpus/{admiral,banshee,player}`
  when present (NodeName, BinMesh, MatFX material/atomic + embedded texture
  routing, HAnim, Skin, UVAnim, UserData, ExtraVertColour, raw
  2dfx/Breakable/Collision, Rights, NativeData/VertexFormat, Visibility,
  registry metadata);
- core DFF/clump/geometry/material and TXD/texture/raster writers with
  roundtrip and standalone writer checks;
- synthetic plugin DFF and light/camera DFF parse/write roundtrips;
- synthetic D3D9 and GL3 TXD header/roundtrip tests;
- writes artifacts under `/tmp/opencode/librw-wire/` (never committed).

`run.py` also invokes the NULL-platform librw oracle
(`/tmp/opencode/librw-oracle-build/bin/librw_dump`) when available and
compares semantic clump/TXD dumps of written assets against originals, plus
loads the written light/camera DFF.  Results go to `verification.json` and
`run.log`.
