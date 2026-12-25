"""Invented comics for ``test_container.sh``, made inside the image from ``tests/factories.py``.

Run as ``python make_library.py <tests folder> <output folder>``.
"""

import shutil
import subprocess
import sys
from pathlib import Path

tests, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(tests))

from PIL import Image  # noqa: E402

from factories import make_cbz, make_rar4  # noqa: E402

for name in ("comics/Series A", "manga", "slow", "more"):
    (out / name).mkdir(parents=True)

make_cbz(out / "comics/Series A/A 001.cbz", pages=3)
make_rar4(out / "comics/B 001.cbr", pages=4)
# Compressed, which only unar can unpack, and JPEG XL, which only djxl can decode.
shutil.copy(tests / "data/rar5.cbr", out / "comics/C 001.cbr")
make_cbz(out / "comics/D 001.cbz", files=[("p1.jxl", (tests / "data/page.jxl").read_bytes())])
make_cbz(out / "manga/M v01.cbz", pages=5)

# Large pages, so that a scan lasts long enough to be interrupted. Noise, so that decoding one
# takes its time, and a few bytes after the end, so that each comic is a different one.
large = Image.effect_noise((5000, 7500), 12).convert("RGB")
large.save(out / "large.jpg", quality=75)
page = (out / "large.jpg").read_bytes()
for number in range(40):
    folder = "slow" if number < 25 else "more"
    make_cbz(out / folder / f"S {number:03}.cbz", files=[("p1.jpg", page + b"%d" % number)])
# The most a page can ask of djxl: a lossless image near the pixel limit.
large.save(out / "large.png", compress_level=1)
subprocess.run(
    ["cjxl", "--quiet", "-d", "0", "-e", "1", str(out / "large.png"), str(out / "large.jxl")],
    check=True,
)
make_cbz(out / "slow/J 001.cbz", files=[("p1.jxl", (out / "large.jxl").read_bytes())])
for name in ("large.jpg", "large.png", "large.jxl"):
    (out / name).unlink()
