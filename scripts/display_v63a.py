import sys
import re
import json
import hashlib
from pathlib import Path

p = Path(sys.argv[1])
expected = sys.argv[2]

raw = p.read_bytes()

if hashlib.sha256(raw).hexdigest() != expected:
    raise SystemExit("ORIGINAL_PANEL_HASH_MISMATCH")

s = raw.decode("utf-8")

def change_field(block, field, old, new):
    pattern = (
        r"(\." + re.escape(field) +
        r"\s*=\s*)" + str(old) + r"(?=\s*,)"
    )

    result, count = re.subn(
        pattern,
        lambda m: m.group(1) + str(new),
        block
    )

    if count != 1:
        raise SystemExit("ANCHOR_MISMATCH: " + field)

    return result

mode = re.search(
    r"static struct drm_display_mode default_mode\s*="
    r"\s*\{.*?\n\};",
    s,
    re.S
)

if not mode:
    raise SystemExit("DEFAULT_MODE_NOT_FOUND")

m = mode.group()

required = {
    "hsync_start": "HAC + 26",
    "hsync_end": "HAC + 26 + 8",
    "htotal": "HAC + 26 + 8 + 17",
    "vsync_start": "VAC + 243",
    "vsync_end": "VAC + 243 + 2",
    "vtotal": "VAC + 243 + 2 + 16"
}

for field, expression in required.items():
    pattern = (
        r"\." + field + r"\s*=\s*" +
        re.escape(expression) + r"\s*,"
    )

    if not re.search(pattern, m):
        raise SystemExit("STOCK_TIMING_MISMATCH: " + field)

new_mode = change_field(m, "clock", 85997, 87525)
new_mode = change_field(new_mode, "vrefresh", 60, 61)

s = s[:mode.start()] + new_mode + s[mode.end():]

ext = re.search(
    r"static struct mtk_panel_params ext_params\s*="
    r"\s*\{.*?\n\};",
    s,
    re.S
)

if not ext:
    raise SystemExit("EXT_PARAMS_NOT_FOUND")

e = ext.group()

e = change_field(e, "data_rate", 733, 746)
e = change_field(e, "data_rate", 724, 736)
e = change_field(e, "pll_clk", 362, 368)

s = s[:ext.start()] + e + s[ext.end():]

p.write_text(s)

report = {
    "version": "V6.3A",
    "target_hz": 61,
    "pixel_clock_khz": 87525,
    "htotal": 771,
    "vtotal": 1861,
    "vfp": 243,
    "data_rate_mbps": 746,
    "dynamic_data_rate_mbps": 736,
    "dynamic_pll_mhz": 368,
    "calculated_hz": 87525000 / (771 * 1861),
    "vfp_ms": 243 * 771 / 87525000 * 1000,
    "touch_diagnostics": True,
    "hardware_verified": False,
    "flash_ready": False
}

print(json.dumps(report, indent=2))
