"""Generate a packed, 4-bit-per-pixel flash-only sprite atlas before compilation."""

from pathlib import Path
import runpy


def generate(root, out):
    src = runpy.run_path(str(root.parent / "buddy" / "art.py"))
    lines = ["#pragma once", "#include <stdint.h>", "namespace art {"]
    for key in ("SIZE", "FRAMES", "FRAME_MS"):
        lines.append(f"constexpr int {key} = {src[key]};")
    lines.append(f"constexpr int COUNT = {len(src['STATES'])};")
    lines.append(
        "constexpr const char* labels[COUNT] = {"
        + ",".join('"' + v.upper() + '"' for v in src["LABELS"].values())
        + "};"
    )
    for idx, key in enumerate(src["STATES"]):
        lines.append(f"constexpr int ID_{key.upper()} = {idx};")

    def rgb565(h):
        c = int(h, 16)
        return (c >> 8 & 0xF800) | (c >> 5 & 0x7E0) | (c >> 3 & 31)

    lines.append(
        "constexpr uint16_t rgb[16] = {" + ",".join(map(str, map(rgb565, src["COLORS"]))) + "};"
    )
    lines.append("constexpr uint8_t frames[COUNT][FRAMES][SIZE*SIZE/2] = {")
    for state in src["STATES"]:
        lines.append("{")
        for t in range(src["FRAMES"]):
            raw = src["frame"](state, t)
            packed = [str(a * 16 + b) for a, b in zip(raw[::2], raw[1::2])]
            lines.append("{" + ",".join(packed) + "},")
        lines.append("},")
    lines.append("};\n}")
    contents = "\n".join(lines)
    out.mkdir(exist_ok=True, parents=True)
    file = out / "atlas.h"
    if not file.exists() or file.read_text() != contents:
        file.write_text(contents)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    generate(root, root / ".pio" / "art")
else:
    Import("env")
    root = Path(env.subst("$PROJECT_DIR"))
    out = root / ".pio" / "art"
    generate(root, out)
    env.Append(CPPPATH=[str(out)])
