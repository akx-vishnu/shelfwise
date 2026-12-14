"""Colours, fonts and ttk styling. Colours are (light, dark) pairs, as CustomTkinter expects."""

from tkinter import ttk

import customtkinter as ctk

BG = ("#f4f5fa", "#0f1117")
SURFACE = ("#ffffff", "#181b24")
SURFACE_2 = ("#eef0f7", "#222634")
BORDER = ("#e0e3ee", "#2a2f3f")
TEXT = ("#171a2b", "#eceef6")
MUTED = ("#646a82", "#969cb4")
ACCENT = ("#4f46e5", "#7c74ff")
ACCENT_HOVER = ("#4338ca", "#958eff")
ACCENT_SOFT = ("#e8e7fd", "#2a2852")
ON_ACCENT = ("#ffffff", "#0f1117")
GOOD = ("#0f8a5f", "#3ecf96")
WARN = ("#a86400", "#f0b64a")
BAD = ("#c02c38", "#ff7b84")
SIDEBAR = ("#161a33", "#0a0c12")
SIDEBAR_TEXT = ("#c3c8e6", "#aab0ca")
SIDEBAR_ACTIVE = ("#2b3160", "#1d2130")


def pick(color) -> str:
    """Resolve a (light, dark) pair for widgets that take only one colour."""
    if isinstance(color, str):
        return color
    return color[1] if ctk.get_appearance_mode() == "Dark" else color[0]


def font(size: int = 13, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


def scaling(widget) -> float:
    return ctk.ScalingTracker.get_widget_scaling(widget)


def style_tables(root) -> None:
    """ttk widgets do not follow CustomTkinter's theme or DPI scaling, so set both here."""
    scale = scaling(root)
    px = lambda n: -round(n * scale)  # noqa: E731 - negative means pixels in Tk
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "Sw.Treeview",
        background=pick(SURFACE),
        fieldbackground=pick(SURFACE),
        foreground=pick(TEXT),
        borderwidth=0,
        rowheight=round(36 * scale),
        font=("Segoe UI", px(13)),
    )
    style.map(
        "Sw.Treeview",
        background=[("selected", pick(ACCENT_SOFT))],
        foreground=[("selected", pick(TEXT))],
    )
    style.configure(
        "Sw.Treeview.Heading",
        background=pick(SURFACE_2),
        foreground=pick(MUTED),
        borderwidth=0,
        relief="flat",
        padding=(round(8 * scale), round(8 * scale)),
        font=("Segoe UI", px(12), "bold"),
    )
    style.map("Sw.Treeview.Heading", background=[("active", pick(BORDER))])
    style.layout("Sw.Treeview", [("Sw.Treeview.treearea", {"sticky": "nswe"})])
