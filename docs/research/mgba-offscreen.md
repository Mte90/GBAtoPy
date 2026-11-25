# mGBA headless screenshot generation: offscreen driver, golden pipeline, validation

Research doc for GBAtoPy T3.1. Answers: (1) the correct mGBA headless setup and
why `SDL_VIDEODRIVER=offscreen` works while `dummy` and `xvfb-run` produce
broken goldens, (2) the exact golden-generation command used by the project,
(3) how a golden PNG is validated, and (4) what goes wrong with `xvfb-run`.
Every claim cites `file:line` in this repo.

---

## 1. Correct mGBA headless setup

### 1.1 The three required environment variables

The canonical setup (project rule 15, `AGENTS.md:120`; `RUNBOOK.md:136-139`):

```bash
export SDL_VIDEODRIVER=offscreen
export SDL_AUDIODRIVER=dummy
export LD_LIBRARY_PATH="$PROJECT_ROOT/mgba/build:$PROJECT_ROOT/mgba/build/sdl:$LD_LIBRARY_PATH"
```

- `SDL_VIDEODRIVER=offscreen` — selects SDL's offscreen video driver, which
  allocates a real window/texture surface in system memory with no display
  attached. mGBA's PPU renders the framebuffer into that surface; the
  screenshot callback reads it back (§1.2, §2.3).
- `SDL_AUDIODRIVER=dummy` — disables audio (no sound card on a headless
  server). `RUNBOOK.md:141` notes ALSA errors are harmless if this is
  missing; the setting keeps stderr clean.
- `LD_LIBRARY_PATH` — the mGBA binary links against SDL libraries under
  `mgba/build/` and `mgba/build/sdl/`; without this the loader cannot find
  `libSDL2` and mGBA fails to start.

Both golden generators set exactly these:
- `scripts/generate_goldens.py:37-41` (inside `capture_golden`):
  `env["GBATOPY_SCREENSHOT_PATH"]`, `env["GBATOPY_TARGET_FRAME"]`,
  `env["SDL_VIDEODRIVER"] = "offscreen"`, `env["SDL_AUDIODRIVER"] = "dummy"`,
  and the `LD_LIBRARY_PATH` prepend.
- `scripts/verify/verify_rom.sh:118-120` (before the mGBA invocation at :121).

### 1.2 The mGBA binary

`mgba/build/sdl/mgba` — the SDL2 build of the mGBA tree at `mgba/`
(version 0.11.0, `mgba/version.cmake:4-8`, included at
`mgba/CMakeLists.txt:173`; build artifact `mgba/build/libmgba.so.0.11.0`).
Resolved at
`scripts/generate_goldens.py:27` (`MGBA_BIN`) and
`scripts/verify/verify_rom.sh:10` (`MGBA_PATH`); `generate_goldens.py:81-84`
exits with an error if the binary is missing.

### 1.3 Why `offscreen` works but `dummy` produces 33-byte artifacts

**What the repo documents (empirical):** `AGENTS.md:120` and `RUNBOOK.md:51`
record that `SDL_VIDEODRIVER=dummy` produces a **33-byte PNG** (a segfault
artifact, not a screenshot), and `RUNBOOK.md:141`/`AGENTS.md:120` record that
`xvfb-run` alone produces >200B **all-black** goldens. `validate_golden.py:3-6`
independently documents the class of failure: "mGBA in offscreen mode can
produce tiny PNG files (33B, 507B) that are segfault artifacts". The repo
does not contain an mGBA-source-level write-up of the dummy/x11 failure
modes; these are recorded observations from the project's headless-server
experience.

**Mechanism (inferred from SDL driver semantics, not verified in mGBA
source):** SDL video drivers have different fidelity:

- `offscreen`: full-fidelity driver that allocates a real system-memory
  surface; window/texture APIs operate normally, so mGBA's render loop
  writes real pixels and the screenshot callback reads real pixels back.
- `dummy`: a minimal driver with no real surface; texture operations are
  stubbed or fail. When mGBA's screenshot path runs against a surface the
  dummy driver never populated, the resulting capture is a degenerate/corrupt
  file — in this project's experience 33 bytes (effectively just a PNG
  header; the capture path errors out and the truncated write is what lands
  on disk).
- `x11` under `xvfb-run`: a real X driver against Xvfb's virtual server. The
  window exists, so the PNG is well-formed and >200B — but on this server the
  virtual display does not deliver painted frames to the surface the capture
  reads (no compositor; render/present timing mismatch), so the callback
  reads an unpainted (black) surface.

The practical distinction: `dummy` fails *format* (tiny/corrupt file),
`x11`+`xvfb` fails *content* (valid file, wrong pixels), `offscreen` is the
only backend verified to produce correct-content goldens on this server
(`RUNBOOK.md:51`: "Only `SDL_VIDEODRIVER=offscreen` works").

**Why mGBA needs any video driver at all:** mGBA is an SDL application — its
SDL frontend initializes the video subsystem at startup and the GBA render
output is presented through that subsystem. `screenshot.lua` (§2.3) calls
mGBA's built-in `emu:screenshot()` API, which serializes the currently
presented framebuffer; that path requires the video subsystem to be
initialized with a working driver, which is what the env vars select.

---

## 2. Golden generation

### 2.1 The mGBA command

Both generators run the same command shape: **mGBA + a Lua screenshot
script + the ROM**, driven by env vars:

- `scripts/generate_goldens.py:47-53` (`capture_golden`):

  ```python
  subprocess.run(
      [str(mgba_bin), "-S", str(LUA_SCRIPT), str(rom_path)],
      capture_output=True, text=True, timeout=timeout, env=env,
  )
  ```

- `scripts/verify/verify_rom.sh:121`:

  ```bash
  GBATOPY_SCREENSHOT_PATH="${TEMP_GOLDEN%.*}" "${MGBA_PATH}" -S "${SCREENSHOT_LUA}" "${ROM_PATH}"
  ```

  (note the trailing `.png` is stripped from the path — the Lua script
  appends it, §2.3).

There is no `--headless`/`--screenshot` mGBA flag in these paths; the
`-S <lua>` script mechanism is what drives capture.

### 2.2 Env vars that parameterize the capture

- `GBATOPY_SCREENSHOT_PATH` — output PNG path **without** the `.png`
  extension (default `/tmp/golden`): `scripts/generate_goldens.py:37,40` and
  `scripts/screenshot/screenshot.lua:7,10`.
- `GBATOPY_TARGET_FRAME` — frame number to capture (default 60):
  `scripts/generate_goldens.py:41`, `scripts/screenshot/screenshot.lua:8,11`.
- The three headless env vars of §1.1: `scripts/generate_goldens.py:42-44`.

### 2.3 The Lua script: `scripts/screenshot/screenshot.lua`

- Line 10-11: reads the two env vars.
- Line 13: registers mGBA's `"frame"` callback (fires once per emulated
  frame).
- Line 15-18: when `current >= target_frame`, calls `emu:screenshot(name ..
  ".png")`, prints the capture, and `os.exit(0)` — so a single mGBA run
  captures exactly one golden and exits.

### 2.4 `scripts/generate_goldens.py` (batch generator)

- Golden output path: `test-reports/goldens/golden_{rom_base}_frame_{N}.png`
  (`scripts/generate_goldens.py:33-34`, `GOLDEN_DIR` at :25).
- Default frame: 60 (`:73-74`, `--frames` default `"60"`); multiple frames
  per ROM supported (`:90`, `:111-114`).
- Parallelism: `ProcessPoolExecutor`, 2 workers default (`:76`, `:126-129`).
- Post-run check: success requires mGBA exit 0 **and** the file to exist
  (`:56-61`); no size/validity check here — validation happens downstream
  (`validate_golden.py`, §3).
- Exit code: 1 if any capture failed (`:144`).

### 2.5 `scripts/verify/verify_rom.sh` (one-shot)

- Defaults: `THRESHOLD_PCT=30`, `FRAME_COUNT=60` (`:13-14`); `--frame=N`
  and `--no-golden` flags (`:56-63`).
- Golden path here is `test-reports/goldens/{ROM_BASENAME}.png`
  (`:107`) — a *different* naming than `generate_goldens.py`;
  `run_tests.py` handles both (§2.6).
- Flow: generate golden (`:112-130`) → build transpiler (`:132-139`) →
  transpile (`:141-151`) → run transpiled Python
  `python3 gba_<rom>.py --headless --frame=${FRAME_COUNT} --screenshot=...`
  under a systemd user scope with `MemoryMax` cap (default 2G, `:153-175`;
  the `--setenv=SDL_VIDEODRIVER=offscreen`/`SDL_AUDIODRIVER` at `:163-165`
  are for the **transpiled Python process**, which is also a pygame/SDL app)
  → validate golden (`:183-198`) → compare (`:201-207`).
- Invalid golden → prints "SKIP: ... invalid golden screenshot" and exits 0
  clearly marked (`:188-196`), with the regeneration command
  (`:195`).
- Compare: `python3 scripts/verify/compare_screenshots.py -s <golden>
  <transpiled> --threshold 30` (`:204-207`).

### 2.6 `scripts/run_tests.py` (regression runner)

- L3 runs only after L2 (`:7` docstring).
- Transpiled execution: `python3 <py> --headless --frame={frame}
  --screenshot <path> --max-instrs {max_instrs}`
  (`:189-200`); `DEFAULT_TIMEOUT = 300` (`:49`) and
  `DEFAULT_MAX_INSTRS = 25_000_000` (`:50`), overridable per-ROM via
  `test-roms-config.toml` (`:76-94` — fallbacks there are 180s/20M).
  **Drift note:** `AGENTS.md` rule 8d describes this as "10M instructions,
  90s timeout"; the script's current defaults are 25M/300s.
- Golden lookup (`compare_screenshot`, `:229-247`): candidate list in order
  (`:233-237`): `{rom_base}.png`, `{rom_base}_f{frame}.png`,
  `{rom_base}_f10.png`, `golden_{rom_base}_frame_{frame}.png`,
  `golden_{rom_base}_frame_10.png`; first existing wins (`:239`).
- Missing golden → status `no_golden` (`:240-241`); for non-visual test
  types with no golden the result is FAIL, not SKIP — zero-SKIP policy
  (`:349-351`).
- Comparison delegates to `compare_screenshots.py -s` (`:244`,
  `COMPARE_SCRIPT` at `:42`, `GOLDEN_DIR` at `:40`).
- Summary counts `no_golden` ROMs separately in the report
  (`:509-519`).

---

## 3. Golden PNG validation

Two layers exist in the repo, with **different thresholds**:

### 3.1 `scripts/verify/validate_golden.py` — the golden integrity validator

Used by `verify_rom.sh` (`:185`). Checks, in order:

1. **File size ≥ 200 bytes** — `GOLDEN_SIZE_THRESHOLD = 200`
   (`scripts/verify/validate_golden.py:24`, applied at `:52`).
2. **Well-formed PNG header** — 26-byte header readable (`:58-65`), PNG
   signature `\x89PNG\r\n\x1a\n` present (`:67-72`), IHDR chunk of length 13
   (`:75-81`).
3. **Dimensions exactly 240x160** (GBA screen) (`:83-90`).

Valid → `VALID: <path> is <N>B, 240x160 PNG` (`:92`); any failure →
`INVALID: ...` with the specific reason. Note: **this validator does not
decode pixel content** — a >200B all-black 240x160 PNG passes it. Pixel-level
content checks live in the comparator (§3.2).

The docstring documents the failure class: artifacts observed at **33B and
507B** (`:3-6`, `:38`); the 200B threshold catches the 33B class but **not**
a hypothetical 507B artifact that also had a valid 240x160 header — hence the
all-black content check in the comparator is load-bearing.

### 3.2 `scripts/verify/compare_screenshots.py` — pixel content + diff

Used by `run_tests.py` (`:244`) and `verify_rom.sh` (`:204`).

- **Content pixels**: count of pixels that are not pure black, any channel
  > 0 (`:46-48`).
- **Diff**: per-pixel `max(|ΔR|,|ΔG|,|ΔB|) > threshold` (default 30) marks a
  differing pixel (`:74-77`); PASS requires `diff_percentage < 30`
  (`:93`).
- **False-positive guards** (`:92-114`), `MIN_CONTENT_PCT = 0.5`:
  - transpiled blank (0% content) but golden has content →
    `inconclusive` "blank-screen regression" (`:96-100`);
  - both nearly empty (<0.5%): pass only if diff < 30, otherwise
    `inconclusive` "cannot trust match" (`:101-109`);
  - golden nearly empty → `inconclusive` "golden screenshot may be bad"
    (`:110-114`).
  So a **valid-format but all-black golden** (the `xvfb-run` failure, §1.3)
  is caught here: the golden's content% < 0.5 → INCONCLUSIVE, and a
  black-on-black "match" never silently PASSes.
- Exit code: 0 only on pass (`:352`).

### 3.3 `scripts/verify/verify_subagent_claim.py` — stricter 1024B threshold

A separate validator used to check subagent-reported goldens:
`GOLDEN_SIZE_THRESHOLD = 1024` (`:39`). `check_golden` (`:142-155`) performs
only an existence check and the ≥1024B size check — it has **no pixel-content
or all-black check**. Pixel-level content guards therefore live exclusively in
`compare_screenshots.py` (§3.2); an all-black 240x160 golden larger than 1024B
passes this validator and is caught only when a comparison actually runs.

### 3.4 The task brief's "≥500B per project config #11449"

No 500B threshold and no "#11449" reference exist in the current repo. The
most likely origin of "500B" is the **507B artifact** documented at
`validate_golden.py:3-6` (observed segfault artifact size) — i.e. "reject
anything that looks like the 507B artifact" rather than a configured
threshold. The actual in-effect thresholds are:

| Check | Threshold | Location |
| --- | --- | --- |
| Golden size (integrity) | ≥ 200 B | `validate_golden.py:24` |
| Golden size (subagent claims) | ≥ 1024 B | `verify_subagent_claim.py:39` |
| Golden dimensions | 240x160 | `validate_golden.py:86-90` |
| Golden content | ≥ 0.5% non-black (else INCONCLUSIVE) | `compare_screenshots.py:92,110-114` |
| PASS diff | < 30% differing pixels (per-pixel Δ>30) | `compare_screenshots.py:74-77,93` |

`RUNBOOK.md:143` still cites the ">200B" rule — consistent with
`validate_golden.py:24`.

### 3.5 Validation summary

A valid golden must satisfy **all** of:
1. Exists, ≥ 200B (or ≥ 1024B for subagent-claim checks).
2. Well-formed PNG, 240x160.
3. ≥ 0.5% non-black pixels (else the comparison is INCONCLUSIVE, never a
   silent PASS).
4. Present at a path `run_tests.py` searches
   (`run_tests.py:233-237`); absence → `no_golden` → FAIL, never SKIP
   (`run_tests.py:349-351`).

---

## 4. What goes wrong with `xvfb-run`

Empirically (`AGENTS.md:120`, `RUNBOOK.md:141`): `xvfb-run` alone produces
goldens that are **>200B but all-black**. Why each check does or doesn't
catch it:

1. mGBA under Xvfb initializes a real X window → the capture writes a
   well-formed PNG, so the **size check passes** (>200B) and the **PNG
   signature/IHDR checks pass** (`validate_golden.py:58-81`).
2. The virtual display never delivers painted frames to the surface the
   `emu:screenshot()` callback serializes (§1.3) → the image is all black.
3. The all-black content is caught by `compare_screenshots.py`:
   golden content < 0.5% → INCONCLUSIVE "golden screenshot may be bad"
   (`compare_screenshots.py:110-114`); and black-on-black matches are
   explicitly blocked from PASS by the both-nearly-empty guard
   (`compare_screenshots.py:101-109`).

Note the guard is on the *comparator*, not the *validator*:
`validate_golden.py` will happily report `VALID` for an all-black 240x160
PNG. This is a known gap (flagged for follow-up in `WORKPLAN.md` if
absent). `offscreen` avoids the whole class of problem because the surface
is a plain system-memory buffer written synchronously by the renderer, with
no X present path in between.

`RUNBOOK.md:51` states the standing rule: "Never use
`SDL_VIDEODRIVER=dummy` or `xvfb-run` — they produce segfault artifacts or
all-black goldens. Only `SDL_VIDEODRIVER=offscreen` works."

---

## 5. Source list

### Project scripts (this repo)

- `scripts/generate_goldens.py:27` — mGBA binary path
- `scripts/generate_goldens.py:33-34` — golden output path convention
- `scripts/generate_goldens.py:37-41` — capture env vars (screenshot path,
  target frame, SDL offscreen/dummy, LD_LIBRARY_PATH)
- `scripts/generate_goldens.py:47-53` — mGBA command (`-S screenshot.lua`)
- `scripts/generate_goldens.py:56-61` — post-run existence check
- `scripts/generate_goldens.py:73-74,76,126-129,144` — frames/workers/exit
- `scripts/verify/verify_rom.sh:10-15` — config (mGBA path, lua, threshold,
  frame)
- `scripts/verify/verify_rom.sh:118-121` — golden generation command + env
- `scripts/verify/verify_rom.sh:153-175` — transpiled run under systemd
  memory scope
- `scripts/verify/verify_rom.sh:183-198` — golden validation + SKIP path
- `scripts/verify/verify_rom.sh:204-207` — compare invocation
- `scripts/screenshot/screenshot.lua:10-18` — frame callback,
  `emu:screenshot()`, `os.exit(0)`
- `scripts/verify/validate_golden.py:3-6,24` — artifact class (33B/507B),
  200B threshold
- `scripts/verify/validate_golden.py:52-92` — size/header/dimension checks
- `scripts/verify/verify_subagent_claim.py:39` — 1024B threshold
- `scripts/verify/verify_subagent_claim.py:142-155` — `check_golden`
  (existence + size only; no pixel checks)
- `scripts/verify/compare_screenshots.py:46-48` — content-pixel count
- `scripts/verify/compare_screenshots.py:74-77,93` — diff threshold logic
- `scripts/verify/compare_screenshots.py:92-114` — blank/guard rails
  (INCONCLUSIVE states)
- `scripts/run_tests.py:40,42` — golden dir + compare script paths
- `scripts/run_tests.py:49-50` — default timeout (300s) / max-instrs (25M)
- `scripts/run_tests.py:189-200` — transpiled execution command
- `scripts/run_tests.py:229-247` — golden lookup + no_golden + compare
- `scripts/run_tests.py:349-351,509-519` — zero-SKIP FAIL + summary

### Project docs / rules

- `AGENTS.md:120` — rule 15 (golden validation + headless setup)
- `RUNBOOK.md:51` — golden-generation warning (only offscreen works)
- `RUNBOOK.md:136-141` — "mGBA on Headless Server" section
- `RUNBOOK.md:143` — >200B validation note
- `docs/reference/test-roms.md:268` — offscreen env note

### mGBA (this repo's tree, `mgba/`, v0.11.0)

- `mgba/version.cmake:4-8` (included at `mgba/CMakeLists.txt:173`) —
  version 0.11.0
- The SDL driver failure mechanisms in §1.3 are inferred from SDL driver
  semantics; the repo's mGBA tree contains no source-level explanation of
  the dummy/x11 failure modes. The empirical results are the project's
  recorded observations (`AGENTS.md:120`, `RUNBOOK.md:51,141`,
  `validate_golden.py:3-6`).
