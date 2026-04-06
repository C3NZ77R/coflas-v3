from __future__ import annotations

import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"


def copy_index():
    src = ROOT / "templates" / "index.html"
    dst = PUBLIC / "index.html"
    PUBLIC.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def copy_static_assets():
    src = ROOT / "static"
    dst = PUBLIC / "static"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def main():
    copy_index()
    copy_static_assets()


if __name__ == "__main__":
    main()
