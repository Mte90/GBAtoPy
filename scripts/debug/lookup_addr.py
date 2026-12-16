#!/usr/bin/env python3
"""
lookup_addr.py - Find ROM address location in transpiled GBAtoPy output.

Given a ROM address (e.g., 0x0800C790), report:
- The enclosing function name
- The line number range where the function is defined

Usage:
    python3 scripts/debug/lookup_addr.py /tmp/game.py 0x0800C790

The transpiled output encodes ROM addresses in function names:
    func_08000000_a  (ARM mode at 0x08000000)
    func_08000000_t  (Thumb mode at 0x08000000)

This script parses those function definitions to find line ranges.

Exit codes:
    0 - Found
    1 - Address not found in transpiled output
    2 - Usage error
"""

import re
import sys


def find_function_by_address(transpiled_path: str, target_addr: int):
    """
    Find function definition for a given ROM address.

    Returns:
        tuple: (function_name, start_line, end_line) or None if not found
    """
    # Pattern to match function definitions: def func_XXXXXXXX_a/t:
    func_pattern = re.compile(r'^def func_([0-9A-Fa-f]{8})_([at])\(registers, cpsr\):')

    # Read the transpiled file
    try:
        with open(transpiled_path, 'r') as f:
            lines = f.readlines()
    except FileNotFoundError:
        print(f"Error: File not found: {transpiled_path}", file=sys.stderr)
        return None
    except IOError as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        return None

    target_hex = f"{target_addr:08X}"
    found_functions = []

    # Find all functions with their line numbers
    for i, line in enumerate(lines, 1):
        match = func_pattern.match(line.strip())
        if match:
            addr_hex = match.group(1).upper()
            mode = match.group(2)
            found_functions.append({
                'name': f"func_{addr_hex}_{mode}",
                'address': int(addr_hex, 16),
                'mode': mode,
                'start_line': i,
                'end_line': None  # Will be computed
            })

    if not found_functions:
        print("Error: No function definitions found in transpiled output", file=sys.stderr)
        return None

    # Sort by address
    found_functions.sort(key=lambda x: x['address'])

    # Find the function at the target address
    target_func = None
    for func in found_functions:
        if func['address'] == target_addr:
            target_func = func
            break

    if not target_func:
        # Check if address exists in any function (not just as entry point)
        # This would require scanning function bodies for PC assignments
        print(f"Error: No function at address 0x{target_addr:08X}", file=sys.stderr)
        print(f"Hint: Function names encode entry addresses: func_XXXXXXXX_[at]", file=sys.stderr)
        print(f"Available addresses (first 20):", file=sys.stderr)
        for func in found_functions[:20]:
            print(f"  0x{func['address']:08X} ({func['mode']} mode) - {func['name']}", file=sys.stderr)
        if len(found_functions) > 20:
            print(f"  ... and {len(found_functions) - 20} more", file=sys.stderr)
        return None

    # Compute end line by finding next function or end of file
    func_idx = found_functions.index(target_func)
    if func_idx + 1 < len(found_functions):
        target_func['end_line'] = found_functions[func_idx + 1]['start_line'] - 1
    else:
        target_func['end_line'] = len(lines)

    return target_func


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        print(f"\nUsage: {sys.argv[0]} <transpiled.py> <hex_addr>", file=sys.stderr)
        print(f"\nExample: {sys.argv[0]} /tmp/stripes.py 0x08000000", file=sys.stderr)
        sys.exit(2)

    transpiled_path = sys.argv[1]
    addr_str = sys.argv[2]

    # Parse hex address
    try:
        if addr_str.startswith("0x") or addr_str.startswith("0X"):
            target_addr = int(addr_str, 16)
        else:
            target_addr = int(addr_str, 16)
    except ValueError:
        print(f"Error: Invalid hex address: {addr_str}", file=sys.stderr)
        sys.exit(2)

    result = find_function_by_address(transpiled_path, target_addr)

    if result is None:
        sys.exit(1)

    # Report results
    print(f"Address: 0x{target_addr:08X}")
    print(f"Function: {result['name']}")
    print(f"Mode: {'ARM' if result['mode'] == 'a' else 'Thumb'}")
    print(f"Line range: {result['start_line']} - {result['end_line']}")
    print(f"\nFunction definition:")
    print("-" * 60)

    with open(transpiled_path, 'r') as f:
        lines = f.readlines()
        for i in range(result['start_line'] - 1, min(result['end_line'], result['start_line'] + 10)):
            print(f"{i+1}: {lines[i]}", end='')
        if result['end_line'] > result['start_line'] + 10:
            print(f"... ({result['end_line'] - result['start_line'] - 9} more lines)")

    sys.exit(0)


if __name__ == "__main__":
    main()
