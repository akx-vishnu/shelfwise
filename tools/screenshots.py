"""Drive the real app over sample data and capture README screenshots (Windows only).

    set SHELFWISE_TEST_PASSWORD=<MySQL root password>
    python tools/screenshots.py [output-folder]

It recreates the `shelfwise_demo` database, and captures only the app's own window.
"""

import ctypes
import os
import sys
import tempfile
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["SHELFWISE_HOME"] = tempfile.mkdtemp(prefix="shelfwise-shots-")

from PIL import Image  # noqa: E402

from shelfwise.config import DbConfig  # noqa: E402
from shelfwise.db import Database  # noqa: E402
from shelfwise.db.provision import provision  # noqa: E402
from shelfwise.demo import DEMO_PASSWORD, load_sample_data  # noqa: E402
from shelfwise.services import Services  # noqa: E402
from shelfwise.ui.app import App  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs"
DB_NAME = "shelfwise_demo"


def grab(window) -> Image.Image:
    """Ask Windows to paint just this window, even if something covers it."""
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    for name in ("GetParent", "GetWindowDC", "CreateCompatibleDC"):
        getattr(
            ctypes.windll.gdi32 if "Compatible" in name else user32, name
        ).restype = wintypes.HANDLE
    gdi32.CreateCompatibleBitmap.restype = wintypes.HANDLE
    hwnd = user32.GetParent(wintypes.HANDLE(window.winfo_id()))
    rect = wintypes.RECT()
    user32.GetClientRect(wintypes.HANDLE(hwnd), ctypes.byref(rect))
    if not rect.right:  # minimised: there is nothing to paint until it is restored
        window.deiconify()
        settle(window, 1.5)
        user32.GetClientRect(wintypes.HANDLE(hwnd), ctypes.byref(rect))
    width, height = rect.right, rect.bottom
    screen = user32.GetWindowDC(wintypes.HANDLE(hwnd))
    memory = gdi32.CreateCompatibleDC(wintypes.HANDLE(screen))
    bitmap = gdi32.CreateCompatibleBitmap(wintypes.HANDLE(screen), width, height)
    gdi32.SelectObject(wintypes.HANDLE(memory), wintypes.HANDLE(bitmap))
    # 1 = client area only, 2 = include hardware-rendered content.
    user32.PrintWindow(wintypes.HANDLE(hwnd), wintypes.HANDLE(memory), 3)
    buffer = ctypes.create_string_buffer(width * height * 4)
    header = (ctypes.c_uint32 * 10)(40, width, ctypes.c_uint32(-height).value, 0x200001)
    gdi32.GetDIBits(
        wintypes.HANDLE(memory),
        wintypes.HANDLE(bitmap),
        0,
        height,
        buffer,
        ctypes.byref(header),
        0,
    )
    gdi32.DeleteObject(wintypes.HANDLE(bitmap))
    gdi32.DeleteDC(wintypes.HANDLE(memory))
    user32.ReleaseDC(wintypes.HANDLE(hwnd), wintypes.HANDLE(screen))
    return Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)


def settle(app, seconds: float = 0.9) -> None:
    end = datetime.now().timestamp() + seconds
    while datetime.now().timestamp() < end:
        app.update()


def main() -> None:
    admin_cfg = DbConfig(name=DB_NAME, user="root", password=os.environ["SHELFWISE_TEST_PASSWORD"])
    server = Database(admin_cfg, use_database=False)
    server.execute(f"DROP DATABASE IF EXISTS {DB_NAME}")
    server.close()
    database = Database(provision(admin_cfg, save=False))
    services = Services(database)
    admin = services.accounts.create_first_admin("admin", "Asha Varghese", DEMO_PASSWORD)
    load_sample_data(database, admin)

    OUT.mkdir(parents=True, exist_ok=True)
    errors: list = []
    app = App(database)
    original = app.report_callback_exception

    def record(exc_type, exc, traceback):
        errors.append(f"{exc_type.__name__}: {exc}")
        original(exc_type, exc, traceback)

    app.report_callback_exception = record
    if app.zoom_job:
        app.after_cancel(app.zoom_job)
    app.geometry("1280x690+20+0")
    frames: list[Image.Image] = []

    def shot(name: str, *, gif: bool = True):
        settle(app)
        image = grab(app)
        image.save(OUT / f"{name}.png", optimize=True)
        if gif:
            frames.append(image)
        bad = [t for t in app.toasts.live if t.cget("border_color")[0] == "#c02c38"]
        if bad:
            errors.append(f"{name}: an error message is showing")
        print("captured", name, image.size)

    shot("01-login", gif=False)
    app.signed_in(services.accounts.login("admin", DEMO_PASSWORD))
    shot("02-dashboard")
    app.go("books")
    shot("03-catalogue")
    books, _ = services.catalog.search("Dune")
    app.page.show_book(books[0]["id"])
    shot("04-book-details")
    app.page.close_panel()
    app.page.set_view("Table")
    shot("05-catalogue-table", gif=False)
    app.page.set_view("Covers")
    app.go("desk")
    settle(app, 0.4)
    app.page.handle("meera")
    free = next(
        c["barcode"]
        for b in services.catalog.search(available_only=True, limit=40)[0]
        for c in services.catalog.copies(b["id"])
        if c["state"] == "available"
    )
    app.page.handle(free)
    shot("06-circulation-desk")
    app.go("loans", view="Overdue")
    shot("07-overdue", gif=False)
    app.go("members")
    settle(app, 0.3)
    app.page.show_member(services.circulation.find_member("meera")["id"])
    shot("08-members")
    app.go("insights")
    shot("09-insights")
    app.go("home")
    app.open_palette()
    settle(app, 0.3)
    app.palette.search.insert(0, "du")
    app.palette._fill("du")
    shot("10-command-palette")
    app.palette.close()
    app.toggle_theme()
    shot("11-dashboard-dark", gif=False)
    app.go("insights")
    shot("12-insights-dark")
    app.toggle_theme()
    app.go("settings")
    shot("13-settings", gif=False)
    app.go("books").edit_book()
    shot("14-add-book", gif=False)
    app.sign_out()
    app.signed_in(services.accounts.login("meera", DEMO_PASSWORD))
    shot("15-kiosk-discover")
    app.go("mine")
    shot("16-kiosk-my-books")
    app.destroy()

    small = [
        f.resize((960, round(960 * f.height / f.width)), Image.Resampling.LANCZOS) for f in frames
    ]
    small[0].save(
        OUT / "demo.gif",
        save_all=True,
        append_images=small[1:],
        duration=1800,
        loop=0,
        optimize=True,
    )
    print("errors:", errors or "none")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
