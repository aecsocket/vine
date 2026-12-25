# AGENTS.md

## Final Outcome

The end goal of this workspace is **Vine City**: getting **Grand Theft Auto: Vice City running on inet hardware**.

Concretely, that means:

- The game (reVC) and its RenderWare replacement (librw) are ported to / rewritten in Vine for execution on the Vine interaction-net stack (Vine -> Ivy -> IVM -> HIVM hardware).
- Any required runtime, machine, capability, memory, I/O, asset-loading, audio, input, or hardware support is built so the full game can run on the custom inet machine.
- Changes should move the project toward that outcome, not merely toward a host-side demo.

The reference sources are cloned under `vine-city/references/` (git-ignored):

- `vine-city/references/reVC` — reversed GTA Vice City game source
- `vine-city/references/librw` — RenderWare reimplementation

General workspace context:

- Vine is the high-level language.
- Ivy is the low-level interaction-combinator language.
- IVM is the interaction-combinator runtime (host-side; `ivm/`).
- HIVM is the hardware/FPGA machine implementation (`hivm/`).
- Existing docs and design history live in `docs/` and `NOTES.md`.

## Working Rules for Agents

1. **Keep notes in `slop/*.md`.** Every agent working on a topic must create or update a note in `slop/`, named after the topic/subsystem (for example `slop/DISPLAY.md`, `slop/MEMORY.md`). Record decisions, findings, constraints, open questions, and next experiments there. Prefer updating the existing topic note over creating a new near-duplicate.
2. **Record every solution considered.** In your `slop/` notes, include *all* possible solutions you thought of, including rejected or partially explored ones — not just the final/current favorite. For each option capture, when relevant:
   - the idea and how it would work,
   - why it might be attractive / what it would unlock,
   - costs, risks, and failure modes,
   - why it was rejected, deferred, or left open,
   - what experiments or evidence would distinguish it from alternatives.
3. **Keep notes honest and current.** Mark ideas as proposed / exploring / selected / rejected, and update notes when evidence changes your mind. Do not silently delete alternatives; move them to a rejected/deferred section with the reason.
4. **Cross-link related notes** when a decision touches multiple areas (e.g. capability model, memory objects, process isolation, testbench).
5. **Don't edit reference clones as project source.** `vine-city/references/` is for reading/reference only unless a task explicitly says to patch a reference copy for an experiment; keep project code outside ignored reference directories.
6. **Leave the tree buildable/testable** when making code changes, and record how you verified them in the relevant `slop/` note.
