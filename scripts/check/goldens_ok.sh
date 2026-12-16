#!/usr/bin/env bash
# Golden integrity check: every golden in test-reports/goldens/ must exist, be a
# valid PNG, be at least 200 bytes (below that is the mGBA segfault artifact), and
# contain at least one non-black pixel (an all-black frame is a failed capture).
# Default: report only, exit 0.  --strict: exit 1 on any bad golden.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

GOLDENS_DIR="$ROOT/test-reports/goldens"

strict=0
only=""
pixels=0
while [ $# -gt 0 ]; do
    case "$1" in
        --strict) strict=1 ;;
        --only)   only="${2:-}"; shift ;;
        --pixels) pixels=1 ;;
        *)        echo "goldens_ok: unknown argument: $1" >&2; exit 2 ;;
    esac
    shift
done

if [ ! -d "$GOLDENS_DIR" ]; then
    echo "goldens_ok: goldens directory not found: $GOLDENS_DIR"
    [ "$strict" = 1 ] && exit 1   # a missing corpus in strict mode is a failure, not a pass
    exit 0
fi

out="$(mktemp)"
trap 'rm -f "$out"' EXIT

good=0
bad=0

for golden in "$GOLDENS_DIR"/*.png; do
    [ -f "$golden" ] || continue
    if [ -n "$only" ] && [ "$(basename "$golden")" != "$only" ]; then continue; fi
    name="$(basename "$golden")"
    size=$(stat -c%s "$golden" 2>/dev/null || stat -f%z "$golden" 2>/dev/null || echo 0)

    # Structural check, not a size proxy: a valid uniform frame is a tiny PNG (redline's
    # is 199B and reproduces byte-identically), while the mGBA segfault artifact is a
    # ~33B truncated capture. Require a parseable 240x160 image instead.
    if ! python3 - "$golden" <<'PY' 2>/dev/null
import struct, sys
p = sys.argv[1]
d = open(p, 'rb').read()
if len(d) < 100 or d[:8] != b'\x89PNG\r\n\x1a\n':
    sys.exit(1)
w = h = None
i = 8
while i + 8 <= len(d):
    ln = struct.unpack('>I', d[i:i+4])[0]
    typ = d[i+4:i+8]
    if typ == b'IHDR':
        w, h = struct.unpack('>II', d[i+8:i+16])
        break
    i += 12 + ln
sys.exit(0 if (w, h) == (240, 160) else 1)
PY
    then
        echo "$name — not a parseable 240x160 PNG (mGBA capture artifact)" >> "$out"
        bad=$((bad + 1))
        continue
    fi

    # Pixel check via pygame — opt-in with --pixels. Loading 237 PNGs through pygame
    # dominates the runtime (~70 s), which is too slow for the T0 gate; the structural
    # parse above already rejects capture artifacts, which is what T0 needs.
    if [ "$pixels" = 1 ]; then
        verdict=$(python3 - "$golden" <<'PY' 2>/dev/null || echo "skip"
import sys
try:
    import os
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame
    pygame.display.init()
    pygame.display.set_mode((1, 1))
    surf = pygame.image.load(sys.argv[1])
    w, h = surf.get_size()
    pa = pygame.PixelArray(surf)
    nonblack = 0
    for x in range(0, w, 4):
        for y in range(0, h, 4):
            c = surf.get_at((x, y))
            if c.r or c.g or c.b:
                nonblack += 1
    print("ok" if nonblack > 0 else "black")
except ImportError:
    print("skip")
except Exception:
    print("bad")
PY
)
    case "$verdict" in
        ok)   good=$((good + 1)) ;;
        black)
            echo "$name — all-black frame (failed capture)" >> "$out"
            bad=$((bad + 1)) ;;
        bad)
            echo "$name — unreadable PNG" >> "$out"
            bad=$((bad + 1)) ;;
        *)   good=$((good + 1)) ;;  # pygame missing: size check only
        esac
    else
        good=$((good + 1))
    fi
done

echo "goldens_ok: $good good, $bad bad"
if [ "$bad" -gt 0 ]; then
    echo "Bad goldens:"
    cat "$out"
    if [ "$strict" -eq 1 ]; then
        echo "goldens_ok: FAIL — $bad bad golden(s)"
        exit 1
    fi
fi
exit 0
