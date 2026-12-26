# Vine City / RenderWare capability + IO boundary experiment

This experiment exercises the kernel/HIVM capability boundary for Vine City:

- `hivm/src/caps.rs`, `hivm/hivm/caps/caps.vi` — host + Vine capability layer:
  `Asset`, `Input` split into `Keyboard`/`Mouse` rings, generic `Ring`,
  frame `Clock`, and split linear `Promise` (`Resolver`/`PromiseAwaiter`).
- `vine-city/kernel/kernel.vi` — kernel wrapper that is the only code taking
  raw `&IO` and minting capabilities (`Asset`, existing `Display`/`Surface`,
  `Input`, `Clock`, `Promise`).
- `vine-city/experiments/librw-caps/main.vi` — kernel entry point; mints caps
  and passes them to `consumer::run` (consumer has no `&IO`).
- `consumer.vi` — small library consumer proving Asset, Display/Surface,
  Input rings, generic Ring, async frame timing, and linear Promise behavior.
- `unresolved.vi` — negative test: a consumer awaiting an unresolved frame wire
  must not run when no tick resolves it (IVM exits with `no_io`).
- `fork_cap.vi` — negative compile test: `Asset` is linear and does not
  implement `Fork` (`cannot find impl of trait Fork[Asset]`).

## Run

From the worktree root (with release `hivm` built):

```sh
cargo build -q --release --bin hivm

# Positive end-to-end capability + IO boundary test (workers 16).
./target/release/hivm vine-city/experiments/librw-caps/main.vi \
  --lib hivm/hivm \
  --lib vine-city/kernel \
  --lib consumer=vine-city/experiments/librw-caps/consumer.vi \
  --headless --width 64 --height 48 --workers 16

# Expected:
# librw-caps: rooted=true ok=true asset_len=122880 dff=true display=64x48 ...
#   key_overruns=2 key_popped=6 mouse_overruns=0 mouse_popped=3 ring=true
#   frame=1,2 tick=2 promise=1234

# Negative: unresolved frame promise must not let consumer continue (exit 1).
./target/release/hivm vine-city/experiments/librw-caps/unresolved.vi \
  --lib hivm/hivm --lib vine-city/kernel --headless --width 64 --height 48

# Negative compile: linear capability cannot be forked.
./target/release/hivm vine-city/experiments/librw-caps/fork_cap.vi \
  --lib hivm/hivm --lib vine-city/kernel --headless --width 64 --height 48

# Host unit tests: ring wrap/overrun, capability generation/stale, clock
# pending frame resolution, promise split/resolve/await ordering, and IVM
# `ext_copy` rejection of non-copyable capability ExtVals.
cargo test -q -p hivm -p ivm
```

The asset fixture is read through the read-only asset root
(`VINE_ASSET_ROOT` or default `vine-city/references/gtavc`); assets/references
are never committed.
