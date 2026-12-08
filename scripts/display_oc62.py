from pathlib import Path
import re
import subprocess

root = Path("source/kernel-4.14")

rel = ("drivers/gpu/drm/panel/"
       "panel-oplus21037_ili9882n_innolux_dsi_vdo.c")

p = root / rel
s = p.read_text()

pattern = (
    r"static\s+struct\s+drm_display_mode"
    r"\s+default_mode\s*=\s*\{.*?\};"
)

matches = list(re.finditer(pattern, s, re.S))
assert len(matches) == 1

m = matches[0]
b = m.group()

assert re.search(r"\.clock\s*=\s*85997,", b)

for field in ("vsync_start", "vsync_end", "vtotal"):
    b, n = re.subn(
        rf"(\.{field}\s*=\s*VAC\s*\+\s*)243\b",
        r"\g<1>181", b
    )
    assert n == 1, field

b, n = re.subn(
    r"(\.vrefresh\s*=\s*)60\b",
    r"\g<1>62", b
)
assert n == 1

p.write_text(s[:m.start()] + b + s[m.end():])

subprocess.run(
    ["git", "-C", str(root), "diff", "--check"],
    check=True
)

diff = subprocess.check_output(
    ["git", "-C", str(root), "diff", "--", rel],
    text=True
)

assert diff.strip()
Path("report/display-oc62.patch").write_text(diff)

print(diff)
print("DISPLAY_OC62_PATCH_PASS")
