#!/usr/bin/env python3
"""
Capture audio from a transpiled GBA ROM Python file and write to WAV.

This script imports a transpiled ROM module and calls its run_transpiled()
function with audio_capture parameter to capture audio during actual game execution.

Usage:
    python3 capture_transpiled.py <transpiled.py> <output.wav> [--frames N] [--max-instrs N]

The transpiled ROM must have a global `run_transpiled` function from the game_loop template.
The script will:
1. Import the transpiled module
2. Call run_transpiled(headless=True, frame_limit=N, audio_capture=<output>)
3. The module's own audio capture mechanism writes the WAV file

Example:
    python3 capture_transpiled.py /tmp/cascade7_audio.py /tmp/cascade7_audio.wav --frames 300
"""

import argparse
import sys
import importlib.util
from pathlib import Path


# Audio capture parameters
DEFAULT_FRAMES = 300  # ~5 seconds of audio
DEFAULT_MAX_INSTRS = 50000000  # 50M for audio captures (higher than default 10M)


def load_transpiled_module(path: Path):
    """
    Load a transpiled ROM module from a Python file.
    
    Args:
        path: Path to the transpiled Python file
        
    Returns:
        Imported module object
        
    Raises:
        SystemExit on any error
    """
    path = Path(path)
    if not path.exists():
        print(f"Error: Transpiled file not found: {path}", file=sys.stderr)
        sys.exit(1)
    
    if not path.suffix == '.py':
        print(f"Error: Expected .py file, got: {path.suffix}", file=sys.stderr)
        sys.exit(1)
    
    try:
        # Load module from file
        spec = importlib.util.spec_from_file_location("transpiled_rom", path)
        if spec is None or spec.loader is None:
            print(f"Error: Cannot load module spec from {path}", file=sys.stderr)
            sys.exit(1)
        
        module = importlib.util.module_from_spec(spec)
        sys.modules["transpiled_rom"] = module
        spec.loader.exec_module(module)
        
        return module
    
    except Exception as e:
        print(f"Error: Failed to load transpiled module: {e}", file=sys.stderr)
        sys.exit(1)


def validate_module(module) -> bool:
    """
    Validate that the transpiled module has the required run_transpiled function.
    
    Args:
        module: Imported transpiled ROM module
        
    Returns:
        True if validation passes
        
    Raises:
        SystemExit if validation fails
    """
    # Check for run_transpiled function (the standard entry point from game_loop template)
    if not hasattr(module, 'run_transpiled'):
        print("Error: Transpiled module has no 'run_transpiled' function", file=sys.stderr)
        print("Hint: The transpiled ROM must expose run_transpiled() from the game_loop template", file=sys.stderr)
        sys.exit(1)
    
    return True


def capture_audio_via_builtin(
    module,
    output_path: Path,
    num_frames: int,
    max_instrs: int
) -> bool:
    """
    Capture audio using the transpiled module's built-in audio capture.
    
    This calls run_transpiled() with audio_capture parameter, which triggers
    the module's own audio capture mechanism (game_loop.py:760-767).
    
    Args:
        module: Imported transpiled ROM module
        output_path: Path to write WAV file
        num_frames: Number of frames to capture
        max_instrs: Maximum instructions to execute
        
    Returns:
        True if capture succeeded
    """
    print(f"Capturing {num_frames} frames (max_instrs={max_instrs})...")
    print(f"Output: {output_path}")
    
    try:
        # Call the module's run_transpiled with audio_capture parameter
        # This executes the actual game code and captures audio during execution
        frame_count = module.run_transpiled(
            headless=True,
            frame_limit=num_frames,
            audio_capture=str(output_path),
            max_instrs=max_instrs
        )
        
        print(f"Capture complete: {frame_count} frames executed")
        return True
    
    except Exception as e:
        print(f"Error: Audio capture failed: {e}", file=sys.stderr)
        return False


def main():
    parser = argparse.ArgumentParser(
        description='Capture audio from a transpiled GBA ROM and write to WAV',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python3 capture_transpiled.py /tmp/stripes.py /tmp/stripes_audio.wav
    python3 capture_transpiled.py /tmp/hello.py /tmp/hello.wav --frames 60
    python3 capture_transpiled.py /tmp/mode3.py /tmp/mode3.wav --frames 600

The transpiled ROM must have a global 'apu' instance from gba_runtime.apu.
The script will call apu._generate_samples() in a loop and write the output
to a 16-bit stereo WAV file at 44100Hz.
"""
    )
    
    parser.add_argument(
        'transpiled',
        type=Path,
        help='Path to transpiled ROM Python file (e.g., /tmp/stripes.py)'
    )
    parser.add_argument(
        'output',
        type=Path,
        help='Output WAV file path (e.g., /tmp/stripes_audio.wav)'
    )
    parser.add_argument(
        '--frames',
        type=int,
        default=DEFAULT_FRAMES,
        help=f'Number of frames to capture (default: {DEFAULT_FRAMES} = ~5 seconds)'
    )
    parser.add_argument(
        '--max-instrs',
        type=int,
        default=DEFAULT_MAX_INSTRS,
        help=f'Maximum instructions to execute (default: {DEFAULT_MAX_INSTRS:,} for audio captures)'
    )
    
    args = parser.parse_args()
    
    # Validate inputs
    if not args.transpiled.exists():
        print(f"Error: Transpiled file not found: {args.transpiled}", file=sys.stderr)
        sys.exit(1)
    
    # Load transpiled module
    print(f"Loading transpiled ROM: {args.transpiled}")
    module = load_transpiled_module(args.transpiled)
    
    # Validate module structure
    print("Validating module structure...")
    validate_module(module)
    
    # Capture audio using the module's built-in audio capture (F638-F2)
    # This runs the actual game code and captures audio during execution
    success = capture_audio_via_builtin(
        module,
        args.output,
        args.frames,
        args.max_instrs
    )
    
    if not success:
        sys.exit(1)
    
    # Verify output
    if not args.output.exists():
        print("Error: Capture succeeded but output file not created", file=sys.stderr)
        sys.exit(1)
    
    file_size = args.output.stat().st_size
    if file_size < 44:
        print(f"Error: Generated WAV file too small ({file_size} bytes)", file=sys.stderr)
        sys.exit(1)
    
    # Report success
    duration_secs = args.frames / 59.73  # GBA frame rate
    
    print('=' * 50)
    print("CAPTURE COMPLETE")
    print('=' * 50)
    print(f"Output:       {args.output}")
    print(f"File size:    {file_size} bytes")
    print(f"Duration:     {duration_secs:.2f} seconds")
    print(f"Frames:       {args.frames}")
    print(f"Format:       16-bit stereo WAV (via module's built-in capture)")
    print('=' * 50)
    
    sys.exit(0)


if __name__ == '__main__':
    main()