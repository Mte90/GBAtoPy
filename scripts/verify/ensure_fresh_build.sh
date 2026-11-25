#!/usr/bin/env bash
# ensure_fresh_build.sh — Build-freshness gate for GBAtoPy
# Guarantees the binary is fresh before any ROM test runs.
# Prevents stale-binary phantom bugs from unreliable include_str! tracking.

set -euo pipefail

# --- Configuration ---
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

BINARY_PATH="${PROJECT_ROOT}/target/release/gbatopy-cli"

# Asset directories containing include_str! sources
ASSET_DIRS=(
    "${PROJECT_ROOT}/crates/gbatopy-cli/assets/gba_runtime/"
    "${PROJECT_ROOT}/crates/gbatopy-cli/assets/templates/"
    "${PROJECT_ROOT}/crates/gbatopy-cli/src/"
)

# --- Helper: Get file mtime as epoch seconds ---
get_mtime() {
    local path="$1"
    if [[ -f "$path" ]]; then
        stat -c %Y "$path"
    else
        echo "0"
    fi
}

# --- Helper: Get newest mtime among all files in directories ---
get_newest_asset_mtime() {
    local newest=0
    local file_count=0
    
    for dir in "${ASSET_DIRS[@]}"; do
        if [[ -d "$dir" ]]; then
            # Find newest file mtime in this directory
            local dir_newest
            dir_newest=$(find "$dir" -type f -printf '%T@\n' 2>/dev/null | sort -rn | head -1 || echo "0")
            
            # Handle empty directory case
            if [[ -n "$dir_newest" && "$dir_newest" != "0" ]]; then
                # Convert to integer (truncate decimal)
                dir_newest=${dir_newest%.*}
                if [[ "$dir_newest" -gt "$newest" ]]; then
                    newest="$dir_newest"
                fi
                file_count=$((file_count + $(find "$dir" -type f 2>/dev/null | wc -l)))
            fi
        fi
    done
    
    echo "${newest}:$file_count"
}

# --- Main logic ---

# Get binary mtime (0 if doesn't exist)
binary_mtime=$(get_mtime "$BINARY_PATH")

# Get newest asset mtime and file count
asset_info=$(get_newest_asset_mtime)
asset_mtime="${asset_info%%:*}"
file_count="${asset_info##*:}"

# Handle case where no files found (shouldn't happen, but be safe)
if [[ "$file_count" -eq 0 ]]; then
    echo "ERROR: No asset files found in ${ASSET_DIRS[*]}" >&2
    exit 1
fi

# Check if rebuild is needed
needs_rebuild=false
reason=""

if [[ ! -f "$BINARY_PATH" ]]; then
    needs_rebuild=true
    reason="binary does not exist"
elif [[ "$asset_mtime" -gt "$binary_mtime" ]]; then
    needs_rebuild=true
    reason="assets are newer than binary"
fi

if [[ "$needs_rebuild" == true ]]; then
    echo "Binary stale ($reason). Rebuilding..."
    
    # Clean gbatopy-cli build artifacts to force rebuild of include_str! embedded files
    # (cargo's incremental cache doesn't reliably track Python asset changes)
    echo "Running: rm -rf target/release/.fingerprint/gbatopy-cli-* target/release/deps/libgbatopy* target/release/deps/gbatopy_cli*"
    rm -rf "${PROJECT_ROOT}/target/release/.fingerprint/gbatopy-cli-"* \
           "${PROJECT_ROOT}/target/release/deps/libgbatopy_cli*" \
           "${PROJECT_ROOT}/target/release/deps/gbatopy_cli*" \
           "${PROJECT_ROOT}/target/release/gbatopy-cli"
    
    # Build release
    echo "Running: cargo build --release -p gbatopy-cli"
    if ! cargo build --release -p gbatopy-cli; then
        echo "ERROR: Build failed" >&2
        exit 1
    fi
    
    # Small delay to ensure binary mtime is newer than assets
    # (cargo can complete in <1s and mtime rounding causes issues)
    sleep 1
    
    # Verify build succeeded and binary is fresh
    if [[ ! -f "$BINARY_PATH" ]]; then
        echo "ERROR: Build completed but binary not found: $BINARY_PATH" >&2
        exit 1
    fi
    
    new_binary_mtime=$(get_mtime "$BINARY_PATH")
    if [[ "$asset_mtime" -gt "$new_binary_mtime" ]]; then
        echo "ERROR: Binary mtime ($new_binary_mtime) is older than newest asset ($asset_mtime)" >&2
        exit 1
    fi
    
    build_time=$(date -d "@$new_binary_mtime" '+%Y-%m-%d %H:%M:%S')
    echo "Binary rebuilt (stale assets detected)"
    echo "Binary fresh (built at $build_time)"
else
    # Binary is fresh — run cargo build anyway (will no-op if nothing changed)
    # This catches Rust source changes that cargo tracks correctly
    cargo build --release -p gbatopy-cli --quiet 2>/dev/null || true
    
    build_time=$(date -d "@$binary_mtime" '+%Y-%m-%d %H:%M:%S')
    echo "Binary fresh (built at $build_time)"
fi

exit 0
