"""Who built this, with links to the author's site and GitHub profile."""

import webbrowser
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from . import theme, widgets

AUTHOR = "Akshaj V Nair"
WEBSITE = "https://akshajvnair.vercel.app"
GITHUB_USER = "akx-vishnu"
GITHUB = f"https://github.com/{GITHUB_USER}"
MARK = Path(__file__).parent / "assets" / "github.png"


def credit(master) -> ctk.CTkFrame:
    """Two links for a dark panel: "Built by ..." and the GitHub profile."""
    box = widgets.row(master)
    mark = Image.open(MARK)
    icon = ctk.CTkImage(light_image=mark, size=(16, 16))
    for text, url, image in (
        (f"Built by {AUTHOR}", WEBSITE, None),
        (GITHUB_USER, GITHUB, icon),
    ):
        ctk.CTkButton(
            box,
            text=text,
            image=image,
            anchor="w",
            width=0,
            height=26,
            fg_color="transparent",
            hover_color=theme.SIDEBAR_ACTIVE,
            text_color=theme.SIDEBAR_TEXT,
            font=theme.font(12),
            cursor="hand2",
            command=lambda u=url: webbrowser.open(u),
        ).pack(anchor="w")
    return box
