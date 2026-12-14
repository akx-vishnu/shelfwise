"""Build `dist/Shelfwise/Shelfwise.exe` and zip it: python tools/build.py"""

import shutil
import sys
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shelfwise import __version__  # noqa: E402
from shelfwise.services.artwork import generate_cover  # noqa: E402


def main() -> None:
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    icon = build / "shelfwise.ico"
    generate_cover("S", "", (256, 384)).crop((0, 64, 256, 320)).save(icon)
    entry = build / "launch.py"
    entry.write_text("from shelfwise.__main__ import main\n\nmain()\n", encoding="utf-8")
    PyInstaller.__main__.run(
        [
            str(entry),
            "--name=Shelfwise",
            "--windowed",
            "--noconfirm",
            "--clean",
            f"--icon={icon}",
            f"--paths={ROOT}",
            f"--specpath={build}",
            f"--workpath={build / 'work'}",
            f"--distpath={ROOT / 'dist'}",
            "--collect-data=customtkinter",
            "--collect-data=barcode",
            "--collect-data=fpdf",
            "--collect-data=shelfwise",
            "--collect-submodules=shelfwise",
        ]
    )
    archive = shutil.make_archive(
        str(ROOT / "dist" / f"Shelfwise-{__version__}-windows"), "zip", ROOT / "dist", "Shelfwise"
    )
    print("Built", archive)


if __name__ == "__main__":
    main()
