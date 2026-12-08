from pathlib import Path
import sys
import re
import math
import subprocess
import json

hz = int(sys.argv[1])
assert hz in (65, 68, 70)

root = Path("source/kernel-4.14")

expected = "25270ebd4bdeb5f5ec338bbeb75821392fd0f032"

commit = subprocess.check_output(
    ["git", "-C", str(root), "rev-parse", "HEAD"],
    text=True
).strip()

assert commit == expected

rel = (
    "drivers/gpu/drm/panel/"
    "panel-oplus21037_ili9882n_innolux_dsi_vdo.c"
)

p = root / rel
s = p.read_text()

assert re.search(r"dsi->lanes\s*=\s*3;", s)
assert "MIPI_DSI_FMT_RGB888" in s

vfp = {65: 98, 68: 22, 70: 22}[hz]
htotal = 771
vtotal = 1600 + vfp + 2 + 16

clock = 85997 if hz in (65, 68) else round(htotal * vtotal * hz / 1000)
ratio = clock / 85997

rate = math.ceil(733 * ratio)
dyn_pll = math.ceil(362 * ratio)
dyn_rate = dyn_pll * 2

expected_timing = {
    65: (85997, 98, 733, 362, 724),
    68: (85997, 22, 733, 362, 724),
    70: (88511, 22, 755, 373, 746),
}

assert (
    clock, vfp, rate, dyn_pll, dyn_rate
) == expected_timing[hz]

print("NOMINAL_HZ=", clock * 1000 / (htotal * vtotal))
print("V61_TIMING_CHECK_PASS")

def replace_one(pattern, value, text):
    result, count = re.subn(
        pattern,
        lambda m: m.group(1) + str(value),
        text
    )
    assert count == 1, (pattern, count)
    return result

mode_pattern = (
    r"static\s+struct\s+drm_display_mode"
    r"\s+default_mode\s*=\s*\{.*?\};"
)

matches = list(re.finditer(mode_pattern, s, re.S))
assert len(matches) == 1

m = matches[0]
mode = m.group()

mode = replace_one(
    r"(\.clock\s*=\s*)85997\b",
    clock, mode
)

for field in ("vsync_start", "vsync_end", "vtotal"):
    mode = replace_one(
        rf"(\.{field}\s*=\s*VAC\s*\+\s*)243\b",
        vfp, mode
    )

mode = replace_one(
    r"(\.vrefresh\s*=\s*)60\b",
    hz, mode
)

s = s[:m.start()] + mode + s[m.end():]

s = replace_one(
    r"(\.data_rate\s*=\s*)733\b",
    rate, s
)

s = replace_one(
    r"(\.pll_clk\s*=\s*)362\b",
    dyn_pll, s
)

s = replace_one(
    r"(\.data_rate\s*=\s*)724\b",
    dyn_rate, s
)

p.write_text(s)

subprocess.run(
    ["git", "-C", str(root), "diff", "--check"],
    check=True
)

diff = subprocess.check_output(
    ["git", "-C", str(root), "diff", "--", rel],
    text=True
)

assert diff.strip()

Path("report/display-v61.patch").write_text(diff)

info = {
    "target_hz": hz,
    "pixel_clock_khz": clock,
    "htotal": htotal,
    "vtotal": vtotal,
    "vfp": vfp,
    "dsi_lanes": 3,
    "data_rate": rate,
    "dynamic_pll": dyn_pll,
    "dynamic_data_rate": dyn_rate,
    "hardware_verified": False,
    "flash_ready": False
}

Path("report/display-v61.json").write_text(
    json.dumps(info, indent=2)
)

print(diff)
print(json.dumps(info, indent=2))
print(f"DISPLAY_OC{hz}_PATCH_PASS")
