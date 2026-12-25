#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."

export PATH="$HOME/.cargo/bin:$PATH"
cargo build -q --release --bin hivm
cargo test -q -p hivm -p ivm

bin=./target/release/hivm
libs=(--lib hivm/hivm --lib vine-city/kernel)
consumer=(--lib consumer=vine-city/experiments/librw-caps/consumer.vi)
size=(--headless --width 64 --height 48)

out="$("$bin" vine-city/experiments/librw-caps/main.vi "${libs[@]}" "${consumer[@]}" "${size[@]}" --workers 16)"
echo "$out"
echo "$out" | grep -q 'librw-caps: rooted=true ok=true'

set +e
neg="$("$bin" vine-city/experiments/librw-caps/unresolved.vi "${libs[@]}" "${size[@]}" 2>&1)"
neg_status=$?
fork="$("$bin" vine-city/experiments/librw-caps/fork_cap.vi "${libs[@]}" "${size[@]}" 2>&1)"
fork_status=$?
set -e
if [ "$neg_status" -eq 0 ] || echo "$neg" | grep -q 'unresolved: consumer ran'; then
  echo "unresolved negative test failed:" >&2
  echo "$neg" >&2
  exit 1
fi
if [ "$fork_status" -eq 0 ] || ! echo "$fork" | grep -q 'cannot find impl of trait `Fork\[Asset\]`'; then
  echo "fork negative test failed:" >&2
  echo "$fork" >&2
  exit 1
fi
echo "negative tests: unresolved exit=$neg_status, fork exit=$fork_status"
echo "librw-caps: all checks passed"
