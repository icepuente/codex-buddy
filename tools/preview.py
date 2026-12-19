"""Encode frames produced by the C++ screen test with the firmware palette."""

import sys
from pathlib import Path
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buddy.art import COLORS, FRAME_MS

data = Path("build/preview.raw").read_bytes()
frames = []
n = 160 * 160
for i in range(0, len(data), n):
    frame = Image.frombytes("P", (160, 160), data[i : i + n])
    frame.putpalette(bytes.fromhex("".join(COLORS)))
    frames.append(frame.resize((320, 320), Image.Resampling.NEAREST))
frames[0].save(
    "docs/images/preview.gif",
    save_all=True,
    append_images=frames[1:],
    loop=0,
    duration=[FRAME_MS + (-5 if t % 2 else 5) for t in range(len(frames))],
)
