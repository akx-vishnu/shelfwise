"""The first screen staff see: today's numbers and what needs attention."""

from .. import theme, widgets


class DashboardPage(widgets.Page):
    title = "Dashboard"

    def refresh(self):
        services, user = self.services, self.user
        services.circulation.expire_holds()
        kpis = services.insights.kpis(user)
        currency = services.accounts.settings()["currency"]
        self.subtitle_label.configure(text=f"{services.insights.today():%A, %d %B %Y}")
        widgets.clear(self.actions)
        widgets.clear(self.body)
        widgets.button(
            self.actions, "Open circulation desk  (F2)", lambda: self.app.go("desk"), "primary"
        ).pack(side="right")

        tiles = widgets.row(self.body)
        tiles.pack(fill="x")
        data = [
            ("Titles", kpis["titles"], f"{kpis['copies']} copies", theme.TEXT, "books", {}),
            ("On loan", kpis["on_loan"], f"{kpis['due_today']} due today", theme.TEXT, "loans", {}),
            (
                "Overdue",
                kpis["overdue"],
                "need a reminder",
                theme.BAD if kpis["overdue"] else theme.GOOD,
                "loans",
                {"view": "Overdue"},
            ),
            (
                "Holds ready",
                kpis["holds_ready"],
                "waiting for pickup",
                theme.WARN,
                "loans",
                {"view": "Reservations"},
            ),
            (
                "Unpaid fines",
                f"{currency} {kpis['fines']:,.0f}",
                f"{kpis['members']} active members",
                theme.TEXT,
                "loans",
                {"view": "Fines"},
            ),
        ]
        for column, (name, value, note, color, page, options) in enumerate(data):
            tiles.grid_columnconfigure(column, weight=1, uniform="tile")
            tile = widgets.card(tiles)
            tile.grid(row=0, column=column, sticky="nsew", padx=(0 if not column else 12, 0))
            parts = [
                widgets.label(tile, name, 12, "bold", theme.MUTED),
                widgets.label(tile, str(value), 28, "bold", color),
                widgets.label(tile, note, 11, color=theme.MUTED),
            ]
            for part in parts:
                part.pack(anchor="w", padx=16, pady=(12 if part is parts[0] else 0, 0))
            parts[-1].pack_configure(pady=(0, 12))
            for widget in (tile, *parts):
                widget.bind("<Button-1>", lambda _e, p=page, o=options: self.app.go(p, **o))
                widget.configure(cursor="hand2")

        lower = widgets.row(self.body)
        lower.pack(fill="both", expand=True, pady=(16, 0))
        lower.grid_columnconfigure(0, weight=3, uniform="half")
        lower.grid_columnconfigure(1, weight=2, uniform="half")
        lower.grid_rowconfigure(0, weight=1)

        left = widgets.row(lower)
        left.grid(row=0, column=0, sticky="nsew")
        widgets.label(left, "Overdue now", 15, "bold").pack(fill="x", pady=(0, 6))
        table = widgets.Table(
            left,
            [("member", "Member", 140), ("title", "Book", 220), ("late", "Days late", 80, "e")],
            on_open=lambda loan: self.app.go("members").show_member(loan["member_id"]),
            empty="Nothing overdue. Nice.",
            height=6,
        )
        table.pack(fill="both", expand=True)
        overdue = services.circulation.loans(user, state="overdue", limit=50)
        table.set_rows(
            overdue, lambda x: (x["member"], x["title"], x["days_overdue"]), lambda x: "bad"
        )

        right = widgets.row(lower)
        right.grid(row=0, column=1, sticky="nsew", padx=(16, 0))
        widgets.label(right, "Recent activity", 15, "bold").pack(fill="x", pady=(0, 6))
        feed = widgets.card(right)
        feed.pack(fill="both", expand=True)
        for event in services.insights.activity(user, 8):
            line = widgets.row(feed)
            line.pack(fill="x", padx=14, pady=(10, 0))
            text = event["detail"]
            widgets.label(line, text if len(text) <= 52 else text[:51] + "…", 12).pack(anchor="w")
            widgets.label(
                line,
                f"{event['who'] or 'System'} · {event['at']:%d %b, %H:%M}",
                11,
                color=theme.MUTED,
                height=16,
            ).pack(anchor="w")
