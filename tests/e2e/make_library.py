"""Invented comics for ``test_container.sh``, made inside the image from ``tests/factories.py``.

Run as ``python make_library.py <tests folder> <output folder>``.
"""

import shutil
import sys
from pathlib import Path

tests, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(tests))

from factories import make_cbz, make_rar4  # noqa: E402

for name in ("comics/Series A", "manga"):
    (out / name).mkdir(parents=True)

make_cbz(out / "comics/Series A/A 001.cbz", pages=3)
make_rar4(out / "comics/B 001.cbr", pages=4)
# Compressed, which only unar can unpack, and JPEG XL, which only djxl can decode.
shutil.copy(tests / "data/rar5.cbr", out / "comics/C 001.cbr")
make_cbz(out / "comics/D 001.cbz", files=[("p1.jxl", (tests / "data/page.jxl").read_bytes())])
make_cbz(out / "manga/M v01.cbz", pages=5)
