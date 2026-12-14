"""The single application window: navigation, shortcuts, background work and error handling."""

import json
import logging
import os
import queue
import subprocess
import sys
import threading
from io import BytesIO
from pathlib import Path

import customtkinter as ctk
import pymysql
from PIL import Image, ImageTk

from .. import __version__
from ..config import home_dir, load_db_config
from ..db import Database
from ..db.local_server import LocalServer
from ..db.migrate import pending
from ..services import Services, ShelfwiseError, User, artwork
from . import theme, widgets
from .credit import AUTHOR, credit
from .palette import CommandPalette
from .views import auth, catalog, dashboard, desk, insights, loans, member, people, settings

log = logging.getLogger("shelfwise")

STAFF_PAGES = [
    ("home", "⌂", "Dashboard", dashboard.DashboardPage),
    ("desk", "⇄", "Circulation desk", desk.DeskPage),
    ("books", "▤", "Catalogue", catalog.CatalogPage),
    ("loans", "◎", "Loans & holds", loans.LoansPage),
    ("members", "☺", "Members", people.MembersPage),
    ("insights", "▥", "Insights", insights.InsightsPage),
    ("settings", "⚙", "Settings", settings.SettingsPage),
]
MEMBER_PAGES = [
    ("discover", "▤", "Discover", member.DiscoverPage),
    ("mine", "◎", "My books", member.MyBooksPage),
    ("account", "⚙", "Account", member.AccountPage),
]
KIOSK_IDLE_SECONDS = 180


class App(ctk.CTk):
    def __init__(self, database: Database | None = None, clock=None):
        self.prefs_path = home_dir() / "preferences.json"
        try:
            self.prefs = json.loads(self.prefs_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.prefs = {}
        ctk.set_appearance_mode(self.prefs.get("theme", "light"))
        super().__init__(fg_color=theme.BG)
        self.title("Shelfwise")
        self.zoom_job = None
        self._fit_screen()
        self._set_icon()
        theme.style_tables(self)
        self.clock = clock
        self.db = database
        self.services: Services | None = None
        self.user: User | None = None
        self.page = None
        self.page_key = ""
        self.modals: list = []
        self.palette = None
        self.toasts = widgets.Toasts(self)
        self.covers: dict = {}
        self._jobs: queue.Queue = queue.Queue()
        self._idle = 0
        self.bind_all("<Control-k>", lambda _e: self.open_palette())
        self.bind_all("<Escape>", lambda _e: self._escape())
        self.bind_all("<F2>", lambda _e: self.user and self.user.is_staff and self.go("desk"))
        for event in ("<KeyPress>", "<ButtonPress>", "<Motion>"):
            self.bind_all(event, self._activity, add="+")
        self.after(100, self._poll_jobs)
        self.after(1000, self._tick)
        self.start()

    def _set_icon(self) -> None:
        image = artwork.generate_cover("S", "", (64, 96)).crop((0, 16, 64, 80))
        self._icon = ImageTk.PhotoImage(image, master=self)
        self.after(250, lambda: self.iconphoto(False, self._icon))

    def _fit_screen(self) -> None:
        """Open at 1280x780, or maximised when the screen is smaller than that."""
        scale = ctk.ScalingTracker.get_window_scaling(self)
        width = int(self.winfo_screenwidth() / scale)
        height = int(self.winfo_screenheight() / scale)
        self.geometry(f"{min(1280, width - 40)}x{min(780, height - 90)}")
        self.minsize(min(1040, width - 40), min(620, height - 90))
        if sys.platform == "win32" and (width < 1400 or height < 880):
            self.zoom_job = self.after(300, lambda: self.state("zoomed"))

    # ---- start-up and screens

    def start(self) -> None:
        """Connect with the saved account, or show first-run setup."""
        if self.db is None:
            config = load_db_config()
            if not config.configured:
                first = auth.WelcomeScreen if sys.platform == "win32" else auth.SetupScreen
                return self._screen(first(self, config))
            server = LocalServer()
            if server.manages(config) and not server.running():
                return self._start_server(server, config)
            try:
                self.db = Database(config)
                if pending(self.db):
                    return self._screen(
                        auth.SetupScreen(self, config, "The database needs an update.")
                    )
            except pymysql.MySQLError as exc:
                log.warning("Database unavailable: %s", exc)
                self.db = None
                return self._screen(auth.OfflineScreen(self, config))
        self.connected(self.db)

    def _start_server(self, server: LocalServer, config) -> None:
        """Start the private MySQL without freezing the window."""
        self._screen(auth.StartingScreen(self))

        def done(_result, error):
            if error is None:
                return self.start()
            log.warning("Could not start MySQL: %s", error)
            self._screen(auth.OfflineScreen(self, config))
            self.toast(str(error), "bad")

        self.background(server.start, done)

    def connected(self, database: Database) -> None:
        self.db = database
        self.services = Services(database, *([self.clock] if self.clock else []))
        if not self.services.accounts.has_admin():
            return self._screen(auth.FirstAdminScreen(self))
        self.services.circulation.expire_holds()
        self.show_login()

    def _screen(self, frame) -> None:
        for modal in list(self.modals):
            modal.close()
        for child in self.winfo_children():
            if child is not frame and child not in self.toasts.live:
                widgets.destroy(child)
        self.page, self.page_key, self.palette = None, "", None
        frame.pack(fill="both", expand=True)

    def show_login(self) -> None:
        self.user = None
        self.covers.clear()
        self.toasts.clear()
        self._screen(auth.LoginScreen(self))

    def signed_in(self, user: User) -> None:
        self.user = user
        self._idle = 0
        if user.must_change_password:
            return self._screen(auth.NewPasswordScreen(self))
        self._screen(self._build_shell())
        self.go(self.pages[0][0])

    def sign_out(self) -> None:
        self.show_login()

    @property
    def pages(self):
        return STAFF_PAGES if self.user and self.user.is_staff else MEMBER_PAGES

    def _build_shell(self):
        shell = ctk.CTkFrame(self, fg_color="transparent")
        side = ctk.CTkFrame(shell, width=216, corner_radius=0, fg_color=theme.SIDEBAR)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        widgets.label(side, "Shelfwise", 21, "bold", "#ffffff").pack(
            fill="x", padx=22, pady=(22, 0)
        )
        library = self.services.accounts.settings()["library_name"]
        widgets.label(side, library, 11, color=theme.SIDEBAR_TEXT, wraplength=180).pack(
            fill="x", padx=22, pady=(0, 20)
        )
        self.nav = {}
        for key, icon, text, _ in self.pages:
            item = ctk.CTkButton(
                side,
                text=f"  {icon}    {text}",
                anchor="w",
                height=40,
                corner_radius=10,
                fg_color="transparent",
                hover_color=theme.SIDEBAR_ACTIVE,
                text_color=theme.SIDEBAR_TEXT,
                font=theme.font(13, "bold"),
                command=lambda k=key: self.go(k),
            )
            item.pack(fill="x", padx=12, pady=2)
            self.nav[key] = item
        credit(side).pack(side="bottom", fill="x", padx=12, pady=(0, 8))
        bottom = widgets.row(side)
        bottom.pack(side="bottom", fill="x", padx=12, pady=(14, 6))
        widgets.label(bottom, self.user.full_name, 13, "bold", "#ffffff").pack(fill="x", padx=8)
        widgets.label(
            bottom, self.user.member_code or self.user.role.title(), 11, color=theme.SIDEBAR_TEXT
        ).pack(fill="x", padx=8, pady=(0, 8))
        for text, command in (
            ("⌕  Search    Ctrl+K", self.open_palette),
            ("◐  Light / dark", self.toggle_theme),
            ("⇥  Sign out", self.sign_out),
        ):
            ctk.CTkButton(
                bottom,
                text=text,
                anchor="w",
                height=30,
                fg_color="transparent",
                hover_color=theme.SIDEBAR_ACTIVE,
                text_color=theme.SIDEBAR_TEXT,
                font=theme.font(12),
                command=command,
            ).pack(fill="x")
        self.content = ctk.CTkFrame(shell, fg_color="transparent")
        self.content.pack(side="left", fill="both", expand=True)
        return shell

    def go(self, key: str, **options):
        """Show a page, building it afresh so it always reflects the database."""
        if not self.user:
            return None
        for name, _, _, factory in self.pages:
            if name != key:
                continue
            for modal in list(self.modals):
                modal.close()
            if self.page is not None:
                widgets.destroy(self.page)
            self.page_key = key
            for other, item in self.nav.items():
                item.configure(
                    fg_color=theme.SIDEBAR_ACTIVE if other == key else "transparent",
                    text_color="#ffffff" if other == key else theme.SIDEBAR_TEXT,
                )
            self.page = factory(self.content, self, **options)
            self.page.pack(fill="both", expand=True)
            self.run(self.page.refresh)
            return self.page
        return None

    def reload(self) -> None:
        if self.page is not None:
            self.run(self.page.refresh)

    def toggle_theme(self) -> None:
        mode = "light" if ctk.get_appearance_mode() == "Dark" else "dark"
        ctk.set_appearance_mode(mode)
        theme.style_tables(self)
        self.prefs["theme"] = mode
        try:
            self.prefs_path.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            log.warning("Could not save preferences")
        if self.user and self.page_key:
            self.go(self.page_key)

    def open_palette(self) -> None:
        if self.user and self.page_key and not self.modals:
            if self.palette and self.palette.winfo_exists():
                return
            self.palette = CommandPalette(self)

    def _escape(self) -> None:
        if self.modals:
            self.modals[-1].close()
        elif self.palette and self.palette.winfo_exists():
            self.palette.close()

    # ---- helpers for views

    def toast(self, message: str, kind: str = "info", action=None) -> None:
        self.toasts.show(message, kind, action)

    def run(self, function, *args, success: str = ""):
        """Call a service and turn expected problems into a message instead of a crash."""
        try:
            result = function(*args)
        except ShelfwiseError as exc:
            self.toast(str(exc), "bad")
            return None
        except pymysql.MySQLError:
            log.exception("Database error")
            self.toast("The database didn't respond. Check MySQL is running, then retry.", "bad")
            return None
        if success:
            self.toast(success, "good")
        return result

    def report_callback_exception(self, exc_type, exc, traceback) -> None:
        if issubclass(exc_type, ShelfwiseError):
            self.toast(str(exc), "bad")
            return
        log.error("Unhandled error", exc_info=(exc_type, exc, traceback))
        if issubclass(exc_type, pymysql.MySQLError):
            self.toast("The database didn't respond. Check MySQL is running, then retry.", "bad")
        else:
            self.toast(f"Something went wrong ({exc_type.__name__}). It has been logged.", "bad")

    def background(self, work, done) -> None:
        """Run slow network work off the UI thread; `done(result, error)` runs back on it."""

        def task():
            try:
                self._jobs.put((done, work(), None))
            except Exception as exc:  # handed to the UI thread to report
                self._jobs.put((done, None, exc))

        threading.Thread(target=task, daemon=True).start()

    def _poll_jobs(self) -> None:
        while not self._jobs.empty():
            done, result, error = self._jobs.get()
            done(result, error)
        self.after(100, self._poll_jobs)

    def cover(self, book: dict, width: int = 130) -> ctk.CTkImage:
        key = (book["id"], width)
        if key not in self.covers:
            raw = self.services.catalog.cover(book["id"]) if book.get("has_cover") else None
            if raw:
                image = Image.open(BytesIO(raw)).convert("RGB")
            else:
                image = artwork.generate_cover(book["title"], book.get("authors", ""))
            size = (width, round(width * 1.5))
            self.covers[key] = ctk.CTkImage(light_image=image, size=size)
        return self.covers[key]

    def forget_cover(self, book_id: int) -> None:
        for key in [k for k in self.covers if k[0] == book_id]:
            del self.covers[key]

    def documents_dir(self) -> Path:
        path = home_dir() / "documents"
        path.mkdir(exist_ok=True)
        return path

    def open_file(self, path: Path) -> None:
        self.toast(f"Saved {path.name}", "good", ("Open", lambda: self._launch(path)))

    @staticmethod
    def _launch(path: Path) -> None:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - a file this app has just written
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])

    # ---- kiosk idle sign-out

    def _activity(self, _event=None) -> None:
        self._idle = 0

    def _tick(self) -> None:
        if self.user and not self.user.is_staff:
            self._idle += 1
            if self._idle >= KIOSK_IDLE_SECONDS:
                self.sign_out()
                self.toast("Signed out after being idle.")
        self.after(1000, self._tick)


def about() -> str:
    return f"Shelfwise {__version__} · Python, Tkinter and MySQL · Built by {AUTHOR}"
