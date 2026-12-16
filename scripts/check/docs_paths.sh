#!/usr/bin/env bash
# P0.7 — Phantom-path check: repo-rooted paths named in docs must resolve.
# Restricts to `crates/ scripts/ docs/ mgba/` paths, strips :line / #anchor suffixes,
# and accepts partial paths via suffix match (so `codegen/mod.rs` is fine).
# Catches stale references such as `crates/gbatopy-mgba`.
# Default: report only (exit 0).  --strict: exit 1 if any finding (for T0 gating).
set -euo pipefail

strict=0
if [ "${1:-}" = "--strict" ]; then strict=1; shift || true; fi
# Optional positional arguments override the scanned file set, so the gate can be
# negative-tested against a fixture that names a path that does not resolve.
TARGETS=("$@")

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

out="$(mktemp)"
trap 'rm -f "$out"' EXIT

ALL="$(git ls-files | sort -u)"

# WORKPLAN.md is intentionally excluded: it names future files from the plan.
if [ "${#TARGETS[@]}" -eq 0 ]; then
  mapfile -t TARGETS < <(find docs -type f -name '*.md' | sort)
  TARGETS+=(AGENTS.md RUNBOOK.md scripts/README.md)
fi

for file in "${TARGETS[@]}"; do
  [ -f "$file" ] || continue
  dir=$(dirname "$file")
  tokens="$(grep -oP '`[^`]+`' "$file" 2>/dev/null || true)"
  [ -n "$tokens" ] || continue
  while IFS= read -r tok; do
    p="${tok%%#*}"
    p="${p%%:*}"
    p="${p%...}"
    case "$p" in crates/*|scripts/*|docs/*|mgba/*) ;; *) continue ;; esac
    case "$p" in */|*' '*|*'*'*|*'<'*|*'>'*|*'{'*|*'}'*|*'$'*|*'?'*|*'|'*) continue ;; esac
    allow="$ROOT/scripts/check/docs_paths.allow"
    if [ -f "$allow" ] && grep -qxF "$p" "$allow"; then continue; fi
    [ -e "$ROOT/$p" ] && continue
    [ -e "$dir/$p" ] && continue
    grep -qF "/$p" <<< "$ALL" && continue
    printf '%s: %s\n' "$file" "$p" >> "$out"
  done < <(printf '%s\n' "$tokens" | tr -d '`' | sort -u)
done

n=$(wc -l < "$out" | tr -d ' ')
if [ "$n" -eq 0 ]; then
  echo "docs_paths: OK — all doc path references resolve"
  exit 0
fi
echo "docs_paths: $n unresolved path reference(s):"
sort -u "$out"
if [ "$strict" -eq 1 ]; then exit 1; fi
exit 0
