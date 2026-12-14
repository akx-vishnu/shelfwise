"""Charts over the loan history."""

from datetime import datetime

import customtkinter as ctk

from .. import charts, theme, widgets


class InsightsPage(widgets.Page):
    title = "Insights"
    subtitle = "What gets read, when, and by whom. Hover a chart for numbers."

    def refresh(self):
        insights, user = self.services.insights, self.user
        widgets.clear(self.body)
        scroll = ctk.CTkScrollableFrame(self.body, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        scroll.grid_columnconfigure((0, 1), weight=1, uniform="half")

        def panel(title, row, column, span=1):
            card = widgets.card(scroll)
            card.grid(row=row, column=column, columnspan=span, sticky="nsew", padx=6, pady=6)
            widgets.label(card, title, 14, "bold").pack(fill="x", padx=18, pady=(14, 6))
            return card

        card = panel("Borrowing over the last 26 weeks", 0, 0, 2)
        charts.Heatmap(card, insights.daily_loans(user, 26)).pack(fill="x", padx=18, pady=(0, 14))

        months = [
            (datetime.strptime(m["month"], "%Y-%m").strftime("%b"), m["loans"], m["late"])
            for m in insights.monthly(user)
        ]
        card = panel("Loans and late returns by month", 1, 0)
        charts.Columns(card, months).pack(fill="x", padx=18, pady=(0, 14))
        card = panel("Genres people borrow", 1, 1)
        charts.Donut(card, insights.genres(user)).pack(fill="x", padx=18, pady=(0, 14))
        card = panel("Most borrowed books", 2, 0)
        charts.Bars(card, insights.top_books(user)).pack(fill="x", padx=18, pady=(0, 14))
        card = panel("Most active readers", 2, 1)
        charts.Bars(card, insights.top_members(user), color=1).pack(fill="x", padx=18, pady=(0, 14))
        self.subtitle_label.configure(text_color=theme.MUTED)
