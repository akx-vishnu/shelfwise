"""Reusable pieces: buttons, cards, the data table, toasts and in-window dialogs."""

from tkinter import ttk

import customtkinter as ctk

from ..services import ShelfwiseError
from . import theme

BUTTON_STYLES = {
    "primary": (theme.ACCENT, theme.ACCENT_HOVER, theme.ON_ACCENT),
    "secondary": (theme.SURFACE_2, theme.BORDER, theme.TEXT),
    "ghost": ("transparent", theme.SURFACE_2, theme.TEXT),
    "danger": (theme.SURFACE_2, theme.BORDER, theme.BAD),
}


def button(master, text, command, kind="secondary", width=0, height=34, **kwargs):
    fg, hover, color = BUTTON_STYLES[kind]
    return ctk.CTkButton(
        master,
        text=text,
        command=command,
        width=width or max(72, 9 * len(text) + 22),
        height=height,
        corner_radius=9,
        fg_color=fg,
        hover_color=hover,
        text_color=color,
        font=theme.font(13, "bold"),
        **kwargs,
    )


def label(master, text="", size=13, weight="normal", color=theme.TEXT, **kwargs):
    kwargs.setdefault("anchor", "w")
    kwargs.setdefault("justify", "left")
    return ctk.CTkLabel(
        master, text=text, font=theme.font(size, weight), text_color=color, **kwargs
    )


def card(master, **kwargs):
    kwargs.setdefault("fg_color", theme.SURFACE)
    kwargs.setdefault("corner_radius", 14)
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("border_color", theme.BORDER)
    return ctk.CTkFrame(master, **kwargs)


def row(master, **kwargs):
    kwargs.setdefault("fg_color", "transparent")
    # CTkFrame is 200x200 by default; an empty row must not take that space.
    kwargs.setdefault("width", 1)
    kwargs.setdefault("height", 1)
    return ctk.CTkFrame(master, **kwargs)


def pill(master, text, color):
    return ctk.CTkLabel(
        master,
        text=text,
        font=theme.font(11, "bold"),
        text_color=color,
        fg_color=theme.SURFACE_2,
        corner_radius=8,
        height=22,
        padx=8,
    )


def entry(master, placeholder="", width=200, **kwargs):
    return ctk.CTkEntry(
        master,
        placeholder_text=placeholder,
        width=width,
        height=36,
        corner_radius=9,
        border_width=1,
        border_color=theme.BORDER,
        fg_color=theme.SURFACE,
        text_color=theme.TEXT,
        font=theme.font(13),
        **kwargs,
    )


def option(master, values, command=None, width=160):
    return ctk.CTkOptionMenu(
        master,
        values=values,
        command=command,
        width=width,
        height=36,
        corner_radius=9,
        fg_color=theme.SURFACE_2,
        button_color=theme.SURFACE_2,
        button_hover_color=theme.BORDER,
        text_color=theme.TEXT,
        font=theme.font(13),
        dynamic_resizing=False,
    )


def segmented(master, values, command):
    control = ctk.CTkSegmentedButton(
        master,
        values=values,
        command=command,
        height=36,
        corner_radius=9,
        fg_color=theme.SURFACE_2,
        unselected_color=theme.SURFACE_2,
        unselected_hover_color=theme.BORDER,
        selected_color=theme.ACCENT_SOFT,
        selected_hover_color=theme.ACCENT_SOFT,
        text_color=theme.TEXT,
        font=theme.font(12, "bold"),
    )
    control.set(values[0])
    return control


def destroy(widget) -> None:
    """Destroy a widget after cancelling the timers it (or a child) still has pending.

    Tk deletes a destroyed widget's callbacks but leaves their timers queued, and a callback
    created later can be given the same internal name, so the old timer would run it.
    """
    owned: set[str] = set()
    stack = [widget]
    while stack:
        current = stack.pop()
        owned.update(current._tclCommands or ())
        stack.extend(current.children.values())
    for job in widget.tk.splitlist(widget.tk.call("after", "info")):
        script = widget.tk.splitlist(widget.tk.call("after", "info", job))[0]
        if str(script) in owned:
            widget.tk.call("after", "cancel", job)
    widget.destroy()


def clear(frame) -> None:
    for child in frame.winfo_children():
        destroy(child)


class Page(ctk.CTkFrame):
    """A screen with a heading, an actions area on the right and a body below."""

    title = ""
    subtitle = ""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.services = app.services
        self.user = app.user
        header = row(self)
        header.pack(fill="x", padx=28, pady=(22, 12))
        titles = row(header)
        titles.pack(side="left")
        label(titles, self.title, 24, "bold").pack(anchor="w")
        self.subtitle_label = label(titles, self.subtitle, 13, color=theme.MUTED)
        self.subtitle_label.pack(anchor="w")
        self.actions = row(header)
        self.actions.pack(side="right")
        self.body = row(self)
        self.body.pack(fill="both", expand=True, padx=28, pady=(0, 22))

    def refresh(self) -> None:
        pass


class Table(ctk.CTkFrame):
    """A themed Treeview with sortable columns and an empty-state message."""

    def __init__(
        self,
        master,
        columns: list[tuple],
        *,
        on_select=None,
        on_open=None,
        multiple=False,
        empty="Nothing here yet.",
        height=10,
    ):
        super().__init__(
            master,
            fg_color=theme.SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=theme.BORDER,
        )
        self.on_select, self.on_open = on_select, on_open
        self.rows: dict[str, dict] = {}
        self._sorted: tuple[str, bool] | None = None
        keys = [c[0] for c in columns]
        self.tree = ttk.Treeview(
            self,
            columns=keys,
            show="headings",
            height=height,
            style="Sw.Treeview",
            selectmode="extended" if multiple else "browse",
        )
        scale = theme.scaling(self)
        for key, heading, width, *rest in columns:
            anchor = rest[0] if rest else "w"
            self.tree.heading(key, text=heading, anchor=anchor, command=lambda k=key: self.sort(k))
            self.tree.column(
                key, width=round(width * scale), minwidth=round(50 * scale), anchor=anchor
            )
        bar = ctk.CTkScrollbar(self, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(0, 4), pady=8)
        self.tree.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        self.tree.tag_configure("bad", foreground=theme.pick(theme.BAD))
        self.tree.tag_configure("warn", foreground=theme.pick(theme.WARN))
        self.tree.tag_configure("muted", foreground=theme.pick(theme.MUTED))
        self.empty = label(self, empty, 13, color=theme.MUTED, anchor="center")
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        self.tree.bind("<Double-1>", self._opened)
        self.tree.bind("<Return>", self._opened)

    def set_rows(self, rows: list[dict], values, tag=None, key="id") -> None:
        """`values(row)` gives the cells; `tag(row)` may return bad, warn or muted."""
        keep = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        for item in rows:
            iid = str(item[key])
            self.rows[iid] = item
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=values(item),
                tags=(tag(item),) if tag and tag(item) else (),
            )
        if rows:
            self.empty.place_forget()
            if keep := [i for i in keep if i in self.rows]:
                self.tree.selection_set(keep)
        else:
            self.empty.place(relx=0.5, rely=0.55, anchor="center")

    def sort(self, column: str) -> None:
        reverse = self._sorted == (column, False)
        self._sorted = (column, reverse)

        def natural(item):
            text = self.tree.set(item, column)
            try:
                return (0, float(text.split()[-1].replace(",", "")), "")
            except (ValueError, IndexError):
                return (1, 0.0, text.casefold())

        for index, item in enumerate(
            sorted(self.tree.get_children(), key=natural, reverse=reverse)
        ):
            self.tree.move(item, "", index)

    def selected(self) -> list[dict]:
        return [self.rows[i] for i in self.tree.selection() if i in self.rows]

    def _selected(self, _event=None) -> None:
        if self.on_select:
            self.on_select(self.selected())

    def _opened(self, _event=None) -> None:
        if self.on_open and self.selected():
            self.on_open(self.selected()[0])


class Toasts:
    """Short messages in the bottom-right corner, optionally with one action (Undo)."""

    def __init__(self, root):
        self.root = root
        self.live: list[ctk.CTkFrame] = []

    def show(self, message: str, kind: str = "info", action: tuple | None = None) -> None:
        color = {"info": theme.ACCENT, "good": theme.GOOD, "bad": theme.BAD}[kind]
        toast = card(self.root, border_color=color, border_width=2, corner_radius=12)
        label(toast, message, 13, wraplength=320).pack(side="left", padx=(16, 12), pady=12)
        if action:
            text, callback = action

            def run():
                self.dismiss(toast)
                callback()

            button(toast, text, run, "primary", height=28).pack(side="left", padx=(0, 8))
        button(toast, "✕", lambda: self.dismiss(toast), "ghost", width=28, height=28).pack(
            side="left", padx=(0, 8)
        )
        self.live.append(toast)
        while len(self.live) > 4:
            self.dismiss(self.live[0])
        self._stack()
        self.root.after(9000 if action else 4500, lambda: self.dismiss(toast))

    def dismiss(self, toast) -> None:
        if toast in self.live:
            self.live.remove(toast)
            destroy(toast)
            self._stack()

    def _stack(self) -> None:
        offset = -20
        for toast in reversed(self.live):
            toast.place(relx=1.0, rely=1.0, x=-20, y=offset, anchor="se")
            toast.lift()
            toast.update_idletasks()
            offset -= toast.winfo_reqheight() / theme.scaling(self.root) + 10

    def clear(self) -> None:
        for toast in list(self.live):
            self.dismiss(toast)


class Modal(ctk.CTkFrame):
    """A dialog drawn inside the main window, so nothing gets lost behind it."""

    def __init__(self, app, title: str, width: int = 440, height: int | None = None):
        super().__init__(app, fg_color=("#c9ccdb", "#07080c"), corner_radius=0)
        self.app = app
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()
        self.card = card(self, corner_radius=18)
        self.card.place(relx=0.5, rely=0.5, anchor="center")
        head = row(self.card)
        head.pack(fill="x", padx=24, pady=(18, 6))
        label(head, title, 18, "bold").pack(side="left")
        button(head, "✕", self.close, "ghost", width=30, height=30).pack(side="right")
        self.footer = row(self.card)
        self.body = row(self.card)
        self.body.pack(fill="both", expand=True, padx=24, pady=4)
        self.error = label(self.card, "", 12, color=theme.BAD, wraplength=width - 60)
        self.error.pack(fill="x", padx=24)
        self.footer.pack(fill="x", padx=24, pady=(4, 20))
        ctk.CTkFrame(self.card, width=width, height=1, fg_color="transparent").pack(padx=1)
        if height:
            ctk.CTkFrame(self.body, width=1, height=height, fg_color="transparent").pack(
                side="left"
            )
        app.modals.append(self)

    def close(self) -> None:
        if self in self.app.modals:
            self.app.modals.remove(self)
        destroy(self)

    def submit(self, action) -> None:
        """Run `action`; show its error inline and keep the dialog open, else close."""
        try:
            action()
        except ShelfwiseError as exc:
            self.error.configure(text=str(exc))
        else:
            self.close()


class Form(Modal):
    """Fields are (key, label, kind, default, extra). kind: entry, password, choice, text."""

    def __init__(self, app, title, fields, on_submit, ok="Save", width=440, intro=""):
        super().__init__(app, title, width)
        self.widgets = {}
        if intro:
            label(self.body, intro, 12, color=theme.MUTED, wraplength=width - 60).pack(
                fill="x", pady=(0, 6)
            )
        for key, text, kind, *rest in fields:
            default = rest[0] if rest else ""
            extra = rest[1] if len(rest) > 1 else None
            label(self.body, text, 12, "bold", theme.MUTED).pack(fill="x", pady=(6, 2))
            if kind == "choice":
                widget = option(self.body, extra, width=width - 50)
                widget.set(default or extra[0])
            elif kind == "text":
                widget = ctk.CTkTextbox(
                    self.body,
                    height=56,
                    corner_radius=9,
                    border_width=1,
                    border_color=theme.BORDER,
                    fg_color=theme.SURFACE,
                    text_color=theme.TEXT,
                    font=theme.font(13),
                    wrap="word",
                )
                widget.insert("1.0", default or "")
            else:
                widget = entry(self.body, width=width - 50, show="●" if kind == "password" else "")
                if default not in ("", None):
                    widget.insert(0, str(default))
                widget.bind("<Return>", lambda _e: self.submit(lambda: on_submit(self.values())))
            widget.pack(fill="x")
            self.widgets[key] = widget
        button(
            self.footer, ok, lambda: self.submit(lambda: on_submit(self.values())), "primary"
        ).pack(side="right")
        button(self.footer, "Cancel", self.close, "ghost").pack(side="right", padx=8)
        first = next(iter(self.widgets.values()), None)
        if first:
            self.after(80, lambda: first.winfo_exists() and first.focus_set())

    def values(self) -> dict[str, str]:
        out = {}
        for key, widget in self.widgets.items():
            if isinstance(widget, ctk.CTkTextbox):
                out[key] = widget.get("1.0", "end").strip()
            else:
                out[key] = widget.get()
        return out


def confirm(app, title: str, message: str, on_yes, ok="Confirm", kind="primary") -> None:
    modal = Modal(app, title, 400)
    label(modal.body, message, 13, wraplength=350).pack(fill="x", pady=6)
    button(modal.footer, ok, lambda: modal.submit(on_yes), kind).pack(side="right")
    button(modal.footer, "Cancel", modal.close, "ghost").pack(side="right", padx=8)
