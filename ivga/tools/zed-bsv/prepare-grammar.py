#!/usr/bin/env python3
"""Apply local grammar fixes before installing/rebuilding the Zed dev extension."""

from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parent
GRAMMAR = ROOT / "grammars" / "bsv"
REV = "471a69b7b640aafedcc37a0053273504c4a9a36d"
REPOSITORY = "https://github.com/sandytruant/tree-sitter-bsv"


def run(*args, cwd=GRAMMAR, **kwargs):
    return subprocess.run(args, cwd=cwd, check=True, **kwargs)


def main():
    if shutil.which("tree-sitter") is None:
        raise SystemExit(
            "Install the generator: cargo install tree-sitter-cli --version 0.25.10 --locked"
        )
    if not GRAMMAR.exists():
        GRAMMAR.parent.mkdir(parents=True, exist_ok=True)
        run("git", "clone", REPOSITORY, str(GRAMMAR), cwd=ROOT)
        run("git", "checkout", REV)

    actual_rev = run(
        "git", "rev-parse", "HEAD", capture_output=True, text=True
    ).stdout.strip()
    if actual_rev != REV:
        raise SystemExit(f"Expected grammar revision {REV}, found {actual_rev}")

    patch = ROOT / "grammar-patches" / "literals.patch"
    applied = subprocess.run(
        ["git", "apply", "--reverse", "--check", str(patch)],
        cwd=GRAMMAR,
        capture_output=True,
    ).returncode == 0
    if not applied:
        run("git", "apply", "--check", str(patch))
        run("git", "apply", str(patch))

    shutil.copyfile(
        ROOT / "grammar-patches" / "literals.txt",
        GRAMMAR / "test" / "corpus" / "literals.txt",
    )
    run("tree-sitter", "generate", "--abi", "14")
    run("tree-sitter", "test", "--rebuild", "--include", "All-bits literals")
    print("Grammar prepared. Rebuild the dev extension in Zed to compile its WASM grammar.")


if __name__ == "__main__":
    main()
