-- mGBA Lua script: per-instruction register trace
-- Output format matches transpiler headless mode exactly
-- Usage: SDL_VIDEODRIVER=offscreen SDL_AUDIODRIVER=dummy LD_LIBRARY_PATH=... mgba -S instr_trace.lua rom.gba

local trace_file = os.getenv("GBATOPY_TRACE_OUT") or "/tmp/mgba_trace.txt"
local trace_n_env = os.getenv("GBATOPY_TRACE_N")
local trace_n = tonumber(trace_n_env) or 100000

local file = io.open(trace_file, "w")
if not file then
    print("ERROR: Cannot open " .. trace_file)
    return
end

print("Starting mGBA instruction trace...")
print("Output: " .. trace_file)
print("Instructions: " .. trace_n)

local traced = 0
local in_rom = false
local bios_stepped = 0

local function format_trace_line(pc, r0, r1, r2, r3, r8, r9, r10, r12, lr, sp, cpsr)
    local mode = cpsr & 0x1F
    local t = (cpsr & 0x20) ~= 0 and 1 or 0
    local i = (cpsr & 0x80) ~= 0 and 1 or 0
    return string.format("PC=0x%08X R0=%08X R1=%08X R2=%08X R3=%08X R8=%08X R9=%08X R10=%08X R12=%08X LR=%08X SP=%08X mode=0x%x i=%d t=%d\n",
        pc, r0, r1, r2, r3, r8, r9, r10, r12, lr, sp, mode, i, t)
end

local function on_frame()
    if traced >= trace_n then
        file:flush()
        file:close()
        print("Trace complete: " .. trace_n .. " instructions")
        return
    end

    if not in_rom then
        -- Step through BIOS until we reach ROM area (PC >= 0x08000000)
        local pc = emu:readRegister("pc")
        if pc >= 0x08000000 then
            in_rom = true
            print("Entered ROM area at PC=0x" .. string.format("%08X", pc) .. " after " .. bios_stepped .. " BIOS steps")
        else
            emu:step()
            bios_stepped = bios_stepped + 1
            return  -- Don't trace this BIOS instruction
        end
    end

    -- Trace instructions in this frame (step up to 1000 per frame for speed)
    local steps_this_frame = math.min(1000, trace_n - traced)
    for i = 1, steps_this_frame do
        local pc = emu:readRegister("pc")
        local r0 = emu:readRegister("r0")
        local r1 = emu:readRegister("r1")
        local r2 = emu:readRegister("r2")
        local r3 = emu:readRegister("r3")
        local r8 = emu:readRegister("r8")
        local r9 = emu:readRegister("r9")
        local r10 = emu:readRegister("r10")
        local r12 = emu:readRegister("r12")
        local lr = emu:readRegister("r14")
        local sp = emu:readRegister("r13")
        local cpsr = emu:readRegister("cpsr")

        local line = format_trace_line(pc, r0, r1, r2, r3, r8, r9, r10, r12, lr, sp, cpsr)
        file:write(line)

        emu:step()
        traced = traced + 1

        if traced % 10000 == 0 then
            file:flush()
        end

        if traced >= trace_n then
            break
        end
    end

    if traced >= trace_n then
        file:flush()
        file:close()
        print("Trace complete: " .. trace_n .. " instructions written to " .. trace_file)
    end
end

callbacks:add("frame", on_frame)
print("Trace started")
