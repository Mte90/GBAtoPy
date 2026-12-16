#!/usr/bin/env bash
# Preflight resource check before sweeps and parallel runs (AGENTS.md rules 39-42).
#
# /tmp is tmpfs (RAM). Unrotated debug traces there have crashed the host and
# killed running sweeps. This refuses to start when headroom is gone.
#
# Usage:  bash scripts/check/preflight_resources.sh [--strict]
#         --strict : exit non-zero on a WARN too (default: non-zero only on FAIL)
#
# Thresholds are deliberately conservative; a sweep spawns 4 workers plus
# forkserver children on top of whatever agent instances are already running.
set -euo pipefail

STRICT=0
[[ "${1:-}" == "--strict" ]] && STRICT=1

have() { command -v "$1" >/dev/null 2>&1; }

mib() { # bytes -> MiB
    awk -v b="$1" 'BEGIN { printf "%d", b/1048576 }'
}

kv() { awk -v k="$1:" '$1 == k { print $2 }' /proc/meminfo; }

SWAP_TOTAL=$(kv SwapTotal)
SWAP_FREE=$(kv SwapFree)
MEM_AVAIL_KB=$(kv MemAvailable)

swap_used_mib=$(( (SWAP_TOTAL - SWAP_FREE) / 1024 ))
swap_total_mib=$(( SWAP_TOTAL / 1024 ))
avail_mib=$(( MEM_AVAIL_KB / 1024 ))
swap_free_mib=$(( SWAP_FREE / 1024 ))

status=0
fail() { echo "FAIL: $*"; status=1; }
warn() { echo "WARN: $*"; [[ $STRICT -eq 1 ]] && status=1; return 0; }
ok()   { echo "OK:   $*"; }

echo "Resource preflight (AGENTS.md 39-42)"
echo "  MemAvailable: ${avail_mib} MiB"
echo "  Swap:         ${swap_free_mib} MiB free of ${swap_total_mib} MiB (used ${swap_used_mib} MiB)"

# 1. swap exhaustion is the failure mode that has actually crashed the host
if [[ $swap_total_mib -gt 0 && $swap_free_mib -lt 512 ]]; then
    fail "swap nearly exhausted (${swap_free_mib} MiB free) — free swap before scoring a sweep"
elif [[ $swap_total_mib -gt 0 && $swap_free_mib -lt 1024 ]]; then
    warn "swap low (${swap_free_mib} MiB free)"
else
    ok "swap headroom"
fi

# 2. available RAM must cover 4 workers + agent instances
if [[ $avail_mib -lt 1500 ]]; then
    fail "MemAvailable ${avail_mib} MiB < 1500 MiB"
elif [[ $avail_mib -lt 3000 ]]; then
    warn "MemAvailable ${avail_mib} MiB is tight for --parallel 4"
else
    ok "RAM headroom"
fi

# 3. /tmp is tmpfs — check it is not filling with traces
if have df; then
    tmp_line=$(df -Pk /tmp | tail -1)
    tmp_used_mib=$(echo "$tmp_line" | awk '{print int($3/1024)}')
    tmp_avail_mib=$(echo "$tmp_line" | awk '{print int($4/1024)}')
    fstype=$(findmnt -no FSTYPE /tmp 2>/dev/null || echo unknown)
    echo "  /tmp:         ${tmp_used_mib} MiB used, ${tmp_avail_mib} MiB avail (${fstype})"
    if [[ "$fstype" == "tmpfs" ]]; then
        if [[ $tmp_avail_mib -lt 1024 ]]; then
            fail "/tmp (tmpfs, = RAM) has ${tmp_avail_mib} MiB free — clean /tmp/gbatopy/ traces"
        elif [[ $tmp_avail_mib -lt 3072 ]]; then
            warn "/tmp (tmpfs) only ${tmp_avail_mib} MiB free — bound or clean traces"
        else
            ok "/tmp headroom (tmpfs)"
        fi
    else
        ok "/tmp is not tmpfs (${fstype}) — traces do not consume RAM"
    fi
fi

# 4. do not launch a second sweep over a running one (rule 42)
# Match the real sweep invocation, not this script's own command line (the pattern
# itself contains "run_tests.py", which made an earlier version always warn).
if have pgrep && pgrep -f "run_tests\.py --level" >/dev/null 2>&1; then
    echo "WARN: a run_tests.py process is already running — do not start a second sweep"
    [[ $STRICT -eq 1 ]] && status=1
fi

# 5. the scratch convention itself
if [[ -d /tmp/gbatopy ]]; then
    scratch_mib=$(du -sm /tmp/gbatopy 2>/dev/null | awk '{print $1}')
    echo "  scratch:      /tmp/gbatopy = ${scratch_mib:-0} MiB"
    if [[ "${scratch_mib:-0}" -gt 2048 ]]; then
        warn "/tmp/gbatopy holds ${scratch_mib} MiB of scratch — clean it (rule 39)"
    fi
else
    warn "/tmp/gbatopy does not exist — create it and keep scratch there (rule 39)"
fi

# 6. concurrent opencode instances are the OOM victim: the kernel takes the largest
#    resident process when a sweep's forkserver children push swap past its limit.
if have pgrep; then
    oc_pids=$(pgrep -f 'opencode(--continue)?( |$)' || true)
    oc_count=$(printf '%s\n' "$oc_pids" | grep -c . || true)
    oc_rss_mib=0
    if [[ "${oc_count:-0}" -gt 0 ]]; then
        oc_rss_mib=$(ps -o rss= -p $(printf '%s\n' "$oc_pids" | tr '\n' ',' | sed 's/,$//') 2>/dev/null \
            | awk '{s+=$1} END {print int(s/1024)}')
    fi
    echo "  opencode:     ${oc_count:-0} instance(s), ${oc_rss_mib:-0} MiB resident"
    if [[ "${oc_count:-0}" -ge 3 || "${oc_rss_mib:-0}" -gt 4096 ]]; then
        warn "${oc_count} opencode instance(s) holding ${oc_rss_mib} MiB — a --parallel 4 sweep on top of this is what kills the host (rule 41)"
    else
        ok "opencode instance load"
    fi
fi

# 6b. a concurrent cargo/rustc build replaces target/release/gbatopy-cli mid-run.
#     A sweep that starts while a build is running loses ~2/3 of its workers to
#     "No such file or directory: target/release/gbatopy-cli" (measured: 60 of 91).
if have pgrep; then
    build_pids=$(pgrep -f '(^|/)(cargo|rustc)( |$)' || true)
    build_count=$(printf '%s\n' "$build_pids" | grep -c . || true)
    if [[ "${build_count:-0}" -gt 0 ]]; then
        warn "${build_count} cargo/rustc process(es) running — a sweep now will race the build replacing the binary (wait for it to finish)"
    else
        ok "no concurrent cargo/rustc build"
    fi
fi

# 7. opencode.log grows unbounded (~70 MiB/day) and has been truncated twice now.
if [[ -f "$HOME/.local/share/opencode/log/opencode.log" ]]; then
    log_mib=$(( $(stat -c%s "$HOME/.local/share/opencode/log/opencode.log") / 1048576 ))
    echo "  opencode.log: ${log_mib} MiB"
    if [[ $log_mib -gt 100 ]]; then
        warn "opencode.log is ${log_mib} MiB — truncate it (truncate -s 0)"
    else
        ok "opencode.log size"
    fi
fi

echo
if [[ $status -eq 0 ]]; then
    echo "PREFLIGHT: PASS"
else
    echo "PREFLIGHT: FAIL — free memory/scratch before running the sweep"
fi
exit "$status"
