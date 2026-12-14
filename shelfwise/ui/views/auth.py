"""Sign-in, first-run setup and forced password change."""

import sys

import customtkinter as ctk
import pymysql

from ...config import DbConfig
from ...db import Database
from ...db.local_server import STAGES, LocalServer, LocalServerError
from ...db.provision import provision
from ...services import ShelfwiseError
from ...services.security import MIN_PASSWORD, USERNAME_RE
from .. import theme, widgets
from ..credit import credit

SETUP_STEPS = ("Database", "Your account", "Ready")


def stepper(master, current: int) -> ctk.CTkFrame:
    """Numbered dots showing where first-time setup is; `current` counts from 1."""
    bar = widgets.row(master)
    for number, name in enumerate(SETUP_STEPS, start=1):
        if number > 1:
            ctk.CTkFrame(
                bar,
                width=34,
                height=2,
                fg_color=theme.ACCENT if number <= current else theme.BORDER,
            ).pack(side="left", padx=8)
        reached = number <= current
        dot = ctk.CTkFrame(
            bar,
            width=26,
            height=26,
            corner_radius=13,
            fg_color=theme.ACCENT if reached else theme.SURFACE_2,
        )
        dot.pack(side="left")
        ctk.CTkLabel(
            dot,
            text="✓" if number < current else str(number),
            width=16,
            height=16,
            fg_color="transparent",
            text_color=theme.ON_ACCENT if reached else theme.MUTED,
            font=theme.font(12, "bold"),
        ).place(relx=0.5, rely=0.5, anchor="center")
        widgets.label(
            bar,
            name,
            12,
            "bold" if number == current else "normal",
            theme.TEXT if number == current else theme.MUTED,
        ).pack(side="left", padx=(6, 0))
    return bar


class Split(ctk.CTkFrame):
    """Brand panel on the left, a form on the right."""

    heading = ""
    hint = ""
    step = 0  # position in first-time setup; 0 hides the indicator

    def __init__(self, app):
        super().__init__(app, fg_color="transparent")
        self.app = app
        brand = ctk.CTkFrame(self, width=460, corner_radius=0, fg_color=theme.SIDEBAR)
        brand.pack(side="left", fill="y")
        brand.pack_propagate(False)
        inner = widgets.row(brand)
        inner.place(relx=0.5, rely=0.46, anchor="center")
        widgets.label(inner, "Shelfwise", 44, "bold", "#ffffff").pack(anchor="w")
        widgets.label(
            inner,
            "Every book, loan and reader\nin one calm place.",
            18,
            color=theme.SIDEBAR_TEXT,
        ).pack(anchor="w", pady=(4, 28))
        for line in (
            "Scan to issue and return",
            "Reservations that queue themselves",
            "Insights at a glance",
        ):
            widgets.label(inner, f"✓   {line}", 14, color=theme.SIDEBAR_TEXT).pack(
                anchor="w", pady=4
            )
        credit(brand).place(relx=0.0, rely=1.0, x=100, y=-24, anchor="sw")
        right = widgets.row(self)
        right.pack(side="left", fill="both", expand=True)
        self.form = widgets.row(right)
        self.form.place(relx=0.5, rely=0.48, anchor="center")
        if self.step:
            stepper(self.form, self.step).pack(anchor="w", pady=(0, 16))
        widgets.label(self.form, self.heading, 26, "bold").pack(anchor="w")
        widgets.label(self.form, self.hint, 13, color=theme.MUTED, wraplength=360).pack(
            anchor="w", pady=(2, 12)
        )
        self.fields: dict[str, ctk.CTkEntry] = {}
        self.secret_fields: list[ctk.CTkEntry] = []
        self.error = None

    def field(self, key: str, text: str, default: str = "", secret: bool = False):
        widgets.label(self.form, text, 12, "bold", theme.MUTED).pack(anchor="w", pady=(8, 2))
        box = widgets.entry(self.form, width=360, show="●" if secret else "")
        if default:
            box.insert(0, default)
        box.pack()
        box.bind("<Return>", lambda _e: self.submit())
        self.fields[key] = box
        if secret:
            self.secret_fields.append(box)
        return box

    def finish(self, text: str) -> None:
        if self.secret_fields:
            shown = ctk.BooleanVar(self, False)

            def toggle() -> None:
                for box in self.secret_fields:
                    box.configure(show="" if shown.get() else "●")

            self.reveal = ctk.CTkCheckBox(
                self.form,
                text="Show password",
                variable=shown,
                command=toggle,
                checkbox_width=18,
                checkbox_height=18,
                font=theme.font(12),
                text_color=theme.MUTED,
            )
            self.reveal.pack(anchor="w", pady=(8, 0))
        self.error = widgets.label(self.form, "", 12, color=theme.BAD, wraplength=360)
        self.error.pack(anchor="w", pady=(8, 0))
        self.action = widgets.button(self.form, text, self.submit, "primary", width=360, height=42)
        self.action.pack(pady=6)
        first = next(iter(self.fields.values()), None)
        if first:
            self.after(120, lambda: first.winfo_exists() and first.focus_set())

    def values(self) -> dict[str, str]:
        return {k: v.get() for k, v in self.fields.items()}

    def fail(self, message: str) -> None:
        self.error.configure(text=message)

    def submit(self) -> None:
        try:
            self.send(self.values())
        except (ShelfwiseError, ValueError) as exc:
            self.fail(str(exc))
        except pymysql.MySQLError as exc:
            self.fail(f"MySQL said: {exc.args[-1]}")

    def send(self, values: dict) -> None:
        raise NotImplementedError


class LoginScreen(Split):
    heading = "Welcome back"
    hint = "Sign in with your library account."

    def __init__(self, app):
        super().__init__(app)
        self.field("username", "Username or member code")
        self.field("password", "Password", secret=True)
        self.finish("Sign in")
        widgets.label(
            self.form,
            "No account yet? Ask your librarian to add you. "
            "Accounts are created from inside the app.",
            12,
            color=theme.MUTED,
            wraplength=360,
        ).pack(anchor="w", pady=(12, 0))

    def send(self, values):
        try:
            user = self.app.services.accounts.login(values["username"], values["password"])
        except ShelfwiseError:
            self.fields["password"].delete(0, "end")
            raise
        self.app.signed_in(user)


class WelcomeScreen(Split):
    """The first thing a new user sees: one button, and a way out for people with a server."""

    heading = "Welcome to Shelfwise"
    hint = "Let's get your library ready. You only do this once."
    step = 1

    def __init__(self, app, config: DbConfig):
        super().__init__(app)
        self.config = config
        for icon, title, detail in (
            ("⤓", "Everything is set up for you", "No passwords or technical steps"),
            ("☺", "Then you create your account", "Just a name, username and password"),
            ("▤", "And start using your library", "Add books, or try it with sample data"),
        ):
            card = widgets.card(self.form)
            card.pack(fill="x", pady=4)
            widgets.label(card, icon, 20, color=theme.ACCENT, width=44, anchor="center").pack(
                side="left", padx=(10, 6), pady=10
            )
            words = widgets.row(card)
            words.pack(side="left", pady=8)
            widgets.label(words, title, 13, "bold", height=20).pack(anchor="w")
            widgets.label(words, detail, 11, color=theme.MUTED, height=18).pack(anchor="w")
        widgets.label(
            self.form,
            "The first time downloads about 280 MB, so stay connected to the internet.",
            11,
            color=theme.MUTED,
            wraplength=360,
        ).pack(anchor="w", pady=(8, 0))
        self.finish("Get started")
        widgets.button(
            self.form,
            "I already have a MySQL server",
            lambda: app._screen(SetupScreen(app, config)),
            "ghost",
            width=360,
        ).pack()

    def submit(self) -> None:
        screen = LocalSetupScreen(self.app, self.config)
        self.app._screen(screen)
        screen.submit()  # the welcome page already said what will happen


class SetupScreen(Split):
    step = 1
    heading = "Connect to MySQL"
    hint = (
        "Used once, to create the database and a limited account for the app. "
        "The administrator password is not saved."
    )

    def __init__(self, app, config: DbConfig, reason: str = ""):
        super().__init__(app)
        if reason:
            widgets.label(self.form, reason, 13, "bold", theme.WARN).pack(anchor="w")
        self.field("host", "Server", config.host)
        self.field("port", "Port", str(config.port))
        self.field("name", "Database name", config.name)
        self.field("user", "MySQL administrator", "root")
        self.field("password", "Administrator password", secret=True)
        self.finish("Set up database")
        if sys.platform == "win32" and not reason:
            widgets.button(
                self.form,
                "Back",
                lambda: app._screen(WelcomeScreen(app, config)),
                "ghost",
                width=360,
            ).pack()

    def send(self, values):
        if not values["port"].strip().isdigit():
            raise ValueError("The port must be a number.")
        admin = DbConfig(
            values["host"].strip() or "127.0.0.1",
            int(values["port"]),
            values["name"].strip(),
            values["user"].strip(),
            values["password"],
        )
        account = provision(admin)
        self.app.connected(Database(account))


class LocalSetupScreen(Split):
    step = 1
    heading = "Setting up your library"
    hint = (
        "Downloads MySQL Community Server from Oracle (about 280 MB, GPL licence) and runs it "
        "privately for Shelfwise on this computer. You don't need to choose any passwords."
    )

    def __init__(self, app, config: DbConfig):
        super().__init__(app)
        self.server = LocalServer()
        self.config = config
        self.busy = False
        self.status: tuple[int, float | None, str] = (0, 0.0, "")
        card = widgets.card(self.form)
        card.pack(fill="x", pady=(4, 0))
        self.rows: list[tuple] = []
        for name in STAGES:
            line = widgets.row(card)
            line.pack(fill="x", padx=14, pady=(8 if not self.rows else 2, 2))
            mark = widgets.label(line, "○", 15, color=theme.MUTED, width=24, anchor="center")
            mark.pack(side="left")
            title = widgets.label(line, name, 13, color=theme.MUTED)
            title.pack(side="left", padx=(8, 0))
            detail = widgets.label(line, "", 11, color=theme.MUTED, anchor="e")
            detail.pack(side="right")
            self.rows.append((mark, title, detail))
        self.bar = ctk.CTkProgressBar(card, width=330, progress_color=theme.ACCENT)
        self.bar.set(0)
        self.bar.pack(padx=14, pady=(8, 12))
        widgets.label(
            self.form,
            f"Stored in {self.server.root} (about 2 GB of free space needed).",
            11,
            color=theme.MUTED,
            wraplength=360,
        ).pack(anchor="w", pady=(8, 0))
        self.finish("Try again")
        self.action.pack_forget()
        self.back = widgets.button(
            self.form,
            "Back",
            lambda: app._screen(WelcomeScreen(app, config)),
            "ghost",
            width=360,
        )
        self.back.pack()

    def submit(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.status = (0, 0.0, "")
        self.error.configure(text="")
        self.action.pack_forget()
        self.back.pack_forget()

        def progress(stage: int, fraction: float | None, detail: str) -> None:
            self.status = (stage, fraction, detail)  # read by the UI thread in `_show`

        self.app.background(lambda: self.server.setup(progress), self._finished)
        self._show()

    def mark(self, stage: int, detail: str, failed: bool = False) -> None:
        """Tick the stages before `stage` and highlight that one."""
        for number, (mark, title, note) in enumerate(self.rows):
            if number < stage:
                symbol, color, extra = "✓", theme.GOOD, ""
            elif number == stage:
                symbol, color, extra = ("✕" if failed else "●"), theme.ACCENT, detail
                color = theme.BAD if failed else color
            else:
                symbol, color, extra = "○", theme.MUTED, ""
            mark.configure(text=symbol, text_color=color)
            title.configure(
                text_color=theme.TEXT if number <= stage else theme.MUTED,
                font=theme.font(13, "bold" if number == stage else "normal"),
            )
            note.configure(text=extra)

    def _show(self) -> None:
        if not self.busy:
            return
        stage, fraction, detail = self.status
        self.mark(stage, detail)
        if fraction is not None:
            self.bar.set(fraction)
        else:
            self.bar.set((self.bar.get() + 0.04) % 1)  # working, length unknown
        self.after(200, self._show)

    def _finished(self, account, error) -> None:
        if not self.winfo_exists():
            return
        self.busy = False
        if error is None:
            self.app.connected(Database(account))
            return
        self.mark(self.status[0], "", failed=True)
        self.action.pack(pady=6)
        self.back.pack()
        if isinstance(error, LocalServerError):
            self.fail(str(error))
        else:
            self.app.report_callback_exception(type(error), error, error.__traceback__)
            self.fail("Setup failed. Details are in shelfwise.log.")


class StartingScreen(Split):
    heading = "Starting the database…"
    hint = "This takes a few seconds."


class OfflineScreen(Split):
    heading = "Can't reach the database"
    hint = "Start your MySQL server, then try again."

    def __init__(self, app, config: DbConfig):
        super().__init__(app)
        self.config = config
        widgets.label(
            self.form, f"Looking for {config.name} on {config.host}:{config.port}", 13
        ).pack(anchor="w")
        self.finish("Try again")
        widgets.button(
            self.form,
            "Change connection settings",
            lambda: app._screen(SetupScreen(app, config)),
            "ghost",
            width=360,
        ).pack()

    def send(self, values):
        self.app.start()


class FirstAdminScreen(Split):
    step = 2
    heading = "Create your account"
    hint = (
        "You are the first user, so this is the administrator account. "
        "Choose a username and password you will sign in with."
    )

    def __init__(self, app):
        super().__init__(app)
        self.field("full_name", "Your name")
        self.field("username", "Username")
        self.field("password", "Password (8 characters or more)", secret=True)
        self.field("again", "Repeat password", secret=True)
        self.checks = widgets.label(self.form, "", 11, color=theme.MUTED, justify="left")
        self.checks.pack(anchor="w", pady=(8, 0))
        for box in self.fields.values():
            box.bind("<KeyRelease>", lambda _e: self.check(), add="+")
        self.sample = ctk.CTkCheckBox(
            self.form,
            text="Fill the library with sample data (to try things out)",
            font=theme.font(12),
            text_color=theme.TEXT,
            checkbox_width=18,
            checkbox_height=18,
        )
        self.sample.pack(anchor="w", pady=(10, 0))
        self.finish("Create account")
        self.reveal.pack_configure(before=self.checks)  # right under the passwords
        self.check()

    def check(self) -> None:
        """Show which requirements are met while the person types."""
        values = self.values()
        password = values["password"]
        rules = (
            (USERNAME_RE.match(values["username"].strip()), "Username: 3 or more, no spaces"),
            (len(password) >= MIN_PASSWORD, f"Password: {MIN_PASSWORD} or more characters"),
            (password and password == values["again"], "Both passwords match"),
        )
        self.checks.configure(
            text="\n".join(f"{'✓' if ok else '○'}  {text}" for ok, text in rules),
            text_color=theme.GOOD if all(ok for ok, _ in rules) else theme.MUTED,
        )

    def send(self, values):
        if values["password"] != values["again"]:
            raise ValueError("The two passwords don't match.")
        services = self.app.services
        admin = services.accounts.create_first_admin(
            values["username"], values["full_name"], values["password"]
        )
        if self.sample.get():
            from ...demo import load_sample_data

            self.error.configure(
                text="Adding sample data. This can take a minute…",
                text_color=theme.pick(theme.MUTED),
            )
            self.action.configure(state="disabled")
            self.update_idletasks()
            load_sample_data(services.db, admin)
        self.app._screen(ReadyScreen(self.app, admin, sample=bool(self.sample.get())))


class ReadyScreen(Split):
    step = 3
    heading = "You're ready"

    def __init__(self, app, user, sample: bool):
        self.hint = (
            "Your library is filled with sample books and members, so you can look around."
            if sample
            else "Your library is empty. Where would you like to start?"
        )
        super().__init__(app)
        self.user = user
        choices = [
            ("Add your first book", "Type it in, or fill it from the ISBN", self.add_book),
            ("Import books from a spreadsheet", "A CSV file, checked before saving", self.import_),
            ("Add a member", "Someone who borrows from you", self.add_member),
        ]
        for title, detail, command in choices:
            choice = ctk.CTkButton(
                self.form,
                text=f"{title}\n{detail}",
                anchor="w",
                width=360,
                height=56,
                corner_radius=12,
                border_width=1,
                border_color=theme.BORDER,
                fg_color=theme.SURFACE,
                hover_color=theme.ACCENT_SOFT,
                text_color=theme.TEXT,
                font=theme.font(12, "bold"),
                command=command,
            )
            choice.pack(pady=4)
            choice._text_label.configure(justify="left")  # CTkButton has no option for this
        self.finish("Explore the library" if sample else "Go to the dashboard")

    def submit(self) -> None:
        self.app.signed_in(self.user)

    def add_book(self) -> None:
        app = self.app
        app.signed_in(self.user)
        app.go("books").edit_book()

    def import_(self) -> None:
        app = self.app
        app.signed_in(self.user)
        app.go("books").import_csv()

    def add_member(self) -> None:
        app = self.app
        app.signed_in(self.user)
        app.go("members").add_member()


class NewPasswordScreen(Split):
    heading = "Choose your own password"
    hint = "You signed in with a temporary one."

    def __init__(self, app):
        super().__init__(app)
        self.field("current", "Temporary password", secret=True)
        self.field("new", "New password (8 characters or more)", secret=True)
        self.field("again", "Repeat new password", secret=True)
        self.finish("Save and continue")
        widgets.button(self.form, "Sign out", app.sign_out, "ghost", width=360).pack()

    def send(self, values):
        if values["new"] != values["again"]:
            raise ValueError("The two new passwords don't match.")
        user = self.app.services.accounts.change_password(
            self.app.user, values["current"], values["new"]
        )
        self.app.signed_in(user)
