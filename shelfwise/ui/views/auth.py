"""Sign-in, first-run setup and forced password change."""

import sys

import customtkinter as ctk
import pymysql

from ...config import DbConfig
from ...db import Database
from ...db.local_server import LocalServer, LocalServerError
from ...db.provision import provision
from ...services import ShelfwiseError
from .. import theme, widgets
from ..credit import credit


class Split(ctk.CTkFrame):
    """Brand panel on the left, a form on the right."""

    heading = ""
    hint = ""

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
        widgets.label(self.form, self.heading, 26, "bold").pack(anchor="w")
        widgets.label(self.form, self.hint, 13, color=theme.MUTED, wraplength=360).pack(
            anchor="w", pady=(2, 12)
        )
        self.fields: dict[str, ctk.CTkEntry] = {}
        self.error = None

    def field(self, key: str, text: str, default: str = "", secret: bool = False):
        widgets.label(self.form, text, 12, "bold", theme.MUTED).pack(anchor="w", pady=(8, 2))
        box = widgets.entry(self.form, width=360, show="●" if secret else "")
        if default:
            box.insert(0, default)
        box.pack()
        box.bind("<Return>", lambda _e: self.submit())
        self.fields[key] = box
        return box

    def finish(self, text: str) -> None:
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

    def __init__(self, app, config: DbConfig):
        super().__init__(app)
        self.config = config
        for number, text in enumerate(
            (
                "Set up the database (automatic)",
                "Create your own account",
                "Start adding books and members",
            ),
            start=1,
        ):
            widgets.label(self.form, f"{number}.   {text}", 14).pack(anchor="w", pady=3)
        widgets.label(
            self.form,
            "No passwords or technical steps. The first time downloads about 280 MB.",
            12,
            color=theme.MUTED,
            wraplength=360,
        ).pack(anchor="w", pady=(10, 0))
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
        self.status = ("", 0.0)
        widgets.label(
            self.form,
            f"It will be stored in {self.server.root}\nand needs about 2 GB of free space.",
            12,
            color=theme.MUTED,
            wraplength=360,
        ).pack(anchor="w")
        self.message = widgets.label(self.form, "", 12, wraplength=360)
        self.message.pack(anchor="w", pady=(14, 2))
        self.bar = ctk.CTkProgressBar(self.form, width=360, progress_color=theme.ACCENT)
        self.bar.set(0)
        self.finish("Try again")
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
        self.action.configure(state="disabled")
        self.error.configure(text="")
        self.back.pack_forget()
        self.bar.pack(anchor="w", after=self.message)

        def progress(text: str, fraction: float | None) -> None:
            self.status = (text, fraction)  # read by the UI thread in `_show`

        self.app.background(lambda: self.server.setup(progress), self._finished)
        self._show()

    def _show(self) -> None:
        if not self.busy:
            return
        text, fraction = self.status
        self.message.configure(text=text)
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
        self.message.configure(text="")
        self.bar.pack_forget()
        self.action.configure(state="normal")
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
        self.sample = ctk.CTkCheckBox(
            self.form,
            text="Fill the library with sample data (to try things out)",
            font=theme.font(12),
            text_color=theme.TEXT,
        )
        self.sample.pack(anchor="w", pady=(10, 0))
        self.finish("Create account")

    def send(self, values):
        if values["password"] != values["again"]:
            raise ValueError("The two passwords don't match.")
        services = self.app.services
        admin = services.accounts.create_first_admin(
            values["username"], values["full_name"], values["password"]
        )
        if self.sample.get():
            from ...demo import load_sample_data

            self.error.configure(text="Adding sample data…", text_color=theme.pick(theme.MUTED))
            self.update_idletasks()
            load_sample_data(services.db, admin)
        self.app.signed_in(admin)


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
