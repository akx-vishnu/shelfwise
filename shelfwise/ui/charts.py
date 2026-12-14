"""Small charts drawn directly on a Tk canvas, with hover tooltips."""

from tkinter import Canvas

import customtkinter as ctk

from . import theme

PALETTE = ["#6366f1", "#14b8a6", "#f59e0b", "#ec4899", "#0ea5e9", "#84cc16", "#a855f7"]
HEAT = {
    "Light": ["#ebedf5", "#cfccfb", "#a5a0f5", "#7269ea", "#4338ca"],
    "Dark": ["#242938", "#2f2d66", "#4a44a3", "#6f67e0", "#a29cff"],
}


class Chart(Canvas):
    """Redraws itself on resize. Subclasses implement `draw(width, height, scale)`."""

    def __init__(self, master, height: int):
        self.scale_factor = theme.scaling(master)
        super().__init__(
            master,
            height=round(height * self.scale_factor),
            width=10,
            highlightthickness=0,
            bg=theme.pick(theme.SURFACE),
        )
        self.tips: dict[int, str] = {}
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", lambda _e: self.delete("tip"))

    def redraw(self) -> None:
        self.delete("all")
        self.tips.clear()
        width, height = self.winfo_width(), self.winfo_height()
        if width > 20:
            self.draw(width, height, self.scale_factor)

    def draw(self, width: int, height: int, s: float) -> None:
        raise NotImplementedError

    def write(self, x, y, text, size=11, color=theme.MUTED, anchor="w", bold=False):
        face = ("Segoe UI", -round(size * self.scale_factor), "bold" if bold else "normal")
        return self.create_text(x, y, text=text, fill=theme.pick(color), anchor=anchor, font=face)

    def _hover(self, event) -> None:
        self.delete("tip")
        for item in reversed(self.find_overlapping(event.x, event.y, event.x, event.y)):
            if item in self.tips:
                s = self.scale_factor
                text = self.write(
                    event.x + 12 * s, event.y - 14 * s, self.tips[item], 11, theme.TEXT
                )
                box = self.bbox(text)
                if box[2] > self.winfo_width() - 8 * s:
                    self.move(text, -(box[2] - box[0]) - 24 * s, 0)
                    box = self.bbox(text)
                if box[1] < 4:
                    self.move(text, 0, 28 * s)
                    box = self.bbox(text)
                back = self.create_rectangle(
                    box[0] - 7 * s,
                    box[1] - 4 * s,
                    box[2] + 7 * s,
                    box[3] + 4 * s,
                    fill=theme.pick(theme.SURFACE_2),
                    outline=theme.pick(theme.BORDER),
                    tags="tip",
                )
                self.addtag_withtag("tip", text)
                self.tag_raise(text, back)
                return


class Heatmap(Chart):
    """One square per day: columns are weeks, rows Monday to Sunday."""

    def __init__(self, master, days: list[tuple], height=170):
        super().__init__(master, height)
        self.days = days

    def draw(self, width, height, s):
        if not self.days:
            return
        weeks = (len(self.days) + 6) // 7
        left, top = 38 * s, 20 * s
        cell = min((width - left - 8 * s) / weeks, (height - top - 6 * s) / 7)
        peak = max(n for _, n in self.days) or 1
        ramp = HEAT[ctk.get_appearance_mode()]
        for row, name in ((0, "Mon"), (2, "Wed"), (4, "Fri"), (6, "Sun")):
            self.write(0, top + row * cell + cell / 2, name, 10)
        month, label_end = None, 0
        for index, (day, count) in enumerate(self.days):
            column, row = divmod(index, 7)
            x, y = left + column * cell, top + row * cell
            if day.month != month and row == 0 and x > label_end:
                month = day.month
                label_end = x + 30 * s
                self.write(x, 8 * s, day.strftime("%b"), 10)
            level = 0 if not count else min(4, 1 + int(3 * count / peak))
            square = self.create_rectangle(
                x + 1.5 * s,
                y + 1.5 * s,
                x + cell - 1.5 * s,
                y + cell - 1.5 * s,
                fill=ramp[level],
                width=0,
            )
            self.tips[square] = f"{count} loan{'s' * (count != 1)} · {day:%d %b %Y}"


class Columns(Chart):
    """Grouped columns for one or two series. `rows` are (label, first, second)."""

    def __init__(self, master, rows: list[tuple], names=("Loans", "Returned late"), height=230):
        super().__init__(master, height)
        self.rows, self.names = rows, names

    def draw(self, width, height, s):
        if not self.rows:
            return
        left, bottom, top = 30 * s, 22 * s, 26 * s
        peak = max(max(r[1], r[2]) for r in self.rows) or 1
        plot = height - top - bottom
        for step in (0, 0.5, 1):
            y = top + plot * (1 - step)
            self.create_line(left, y, width, y, fill=theme.pick(theme.BORDER))
            self.write(left - 6 * s, y, f"{peak * step:.0f}", 10, anchor="e")
        for i, name in enumerate(self.names):
            x = left + i * 100 * s
            self.create_rectangle(x, 6 * s, x + 9 * s, 15 * s, fill=PALETTE[i * 2], width=0)
            self.write(x + 14 * s, 11 * s, name)
        slot = (width - left) / len(self.rows)
        bar = min(slot * 0.32, 18 * s)
        for index, (name, *values) in enumerate(self.rows):
            centre = left + slot * (index + 0.5)
            for i, value in enumerate(values):
                x = centre + (i - 1) * bar
                y = top + plot * (1 - value / peak)
                item = self.create_rectangle(
                    x + 1, y, x + bar - 1, top + plot, fill=PALETTE[i * 2], width=0
                )
                self.tips[item] = f"{name}: {value} {self.names[i].lower()}"
            self.write(centre, height - 10 * s, name, 10, anchor="center")


class Donut(Chart):
    def __init__(self, master, rows: list[tuple], height=230):
        super().__init__(master, height)
        self.rows = rows

    def draw(self, width, height, s):
        total = sum(n for _, n in self.rows)
        if not total:
            self.write(width / 2, height / 2, "No loans yet", anchor="center")
            return
        size = min(height - 20 * s, width * 0.45)
        box = (10 * s, (height - size) / 2, 10 * s + size, (height + size) / 2)
        start = 90.0
        for index, (name, count) in enumerate(self.rows):
            extent = -359.99 * count / total
            arc = self.create_arc(
                box, start=start, extent=extent, fill=PALETTE[index % len(PALETTE)], width=0
            )
            self.tips[arc] = f"{name}: {count} ({count / total:.0%})"
            start += extent
        hole = size * 0.22
        self.create_oval(
            box[0] + hole,
            box[1] + hole,
            box[2] - hole,
            box[3] - hole,
            fill=theme.pick(theme.SURFACE),
            width=0,
        )
        cx, cy = box[0] + size / 2, height / 2
        self.write(cx, cy - 7 * s, f"{total:,}", 20, theme.TEXT, "center", True)
        self.write(cx, cy + 13 * s, "loans", 11, anchor="center")
        y = height / 2 - len(self.rows) * 11 * s
        for index, (name, count) in enumerate(self.rows):
            x = box[2] + 22 * s
            self.create_oval(
                x, y + 6 * s, x + 9 * s, y + 15 * s, fill=PALETTE[index % len(PALETTE)], width=0
            )
            self.write(x + 16 * s, y + 10 * s, f"{name}  {count / total:.0%}", 12, theme.TEXT)
            y += 22 * s


class Bars(Chart):
    """Ranked horizontal bars with the label above each one."""

    def __init__(self, master, rows: list[tuple], color=0, height=None):
        super().__init__(master, height or max(60, 36 * len(rows)))
        self.rows, self.color = rows, PALETTE[color]

    def draw(self, width, height, s):
        if not self.rows:
            self.write(width / 2, height / 2, "No data yet", anchor="center")
            return
        peak = max(n for _, n in self.rows) or 1
        for index, (name, count) in enumerate(self.rows):
            y = index * 36 * s
            shown = name if len(name) <= 42 else name[:41] + "…"
            self.write(0, y + 9 * s, shown, 12, theme.TEXT)
            self.write(width - 4 * s, y + 9 * s, str(count), 12, anchor="e")
            self.create_rectangle(
                0, y + 20 * s, width - 4 * s, y + 26 * s, fill=theme.pick(theme.SURFACE_2), width=0
            )
            item = self.create_rectangle(
                0, y + 20 * s, (width - 4 * s) * count / peak, y + 26 * s, fill=self.color, width=0
            )
            self.tips[item] = f"{name}: {count}"
