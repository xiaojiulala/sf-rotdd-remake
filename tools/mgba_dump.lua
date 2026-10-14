-- mGBA (0.10+) script: auto-press buttons, take screenshots and dump VRAM/palette/OAM/IO periodically.
local outdir = os.getenv("MGBA_OUT") or "out/mgba"
local total = tonumber(os.getenv("MGBA_FRAMES") or "9000")
local every = tonumber(os.getenv("MGBA_EVERY") or "300")
local frame = 0

local function dump(name, domain, size)
  local f = io.open(string.format("%s/%s", outdir, name), "wb")
  if f then
    f:write(domain:readRange(0, size))
    f:close()
  end
end

local function press(key, on)
  if on then emu:addKey(key) else emu:clearKey(key) end
end

callbacks:add("frame", function()
  frame = frame + 1
  local f = frame % 90
  if frame > 240 then
    press(C.GBA_KEY.START, f >= 0 and f < 4 and (frame // 90) % 4 == 0)
    press(C.GBA_KEY.A, f >= 30 and f < 34)
    -- Back out of menus now and then so the script keeps advancing dialogue instead of idling in status screens.
    press(C.GBA_KEY.B, f >= 60 and f < 64 and (frame // 90) % 3 == 0)
    press(C.GBA_KEY.RIGHT, f >= 70 and f < 76 and (frame // 90) % 5 == 1)
    press(C.GBA_KEY.DOWN, f >= 70 and f < 76 and (frame // 90) % 5 == 3)
  end
  if frame % every == 0 then
    local tag = string.format("%06d", frame)
    emu:screenshot(string.format("%s/shot_%s.png", outdir, tag))
    dump("vram_" .. tag .. ".bin", emu.memory.vram, 0x18000)
    dump("pal_" .. tag .. ".bin", emu.memory.palette, 0x400)
    dump("oam_" .. tag .. ".bin", emu.memory.oam, 0x400)
    dump("io_" .. tag .. ".bin", emu.memory.io, 0x60)
    console:log("dumped frame " .. tag)
  end
  if frame >= total then
    local f2 = io.open(outdir .. "/DONE", "w")
    if f2 then f2:write("done\n") f2:close() end
    os.exit(0)
  end
end)
