# Shelfwise

A library management desktop app built with **Python, Tkinter and MySQL**: barcode
circulation, self-queuing reservations, a member kiosk and live insights.

**Built by [Akshaj V Nair](https://akshajvnair.vercel.app)**

Free to use. Not for resale or redistribution.

[![GitHub: akx-vishnu](https://img.shields.io/badge/akx--vishnu-181717?logo=github&logoColor=white)](https://github.com/akx-vishnu)

[![CI](https://github.com/akx-vishnu/shelfwise/actions/workflows/ci.yml/badge.svg)](https://github.com/akx-vishnu/shelfwise/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/akx-vishnu/shelfwise)](https://github.com/akx-vishnu/shelfwise/releases/latest)

![A tour of Shelfwise](docs/demo.gif)

## Features

**At the desk**
- One scan box: scan a book to return it, or a member card and then books to lend them
- Due dates, renewals, fines (collect or waive) and borrowing blocks
- Reservations that queue themselves and hold the next returned copy
- PDF receipts, barcode labels and member cards

**Catalogue**
- Cover grid and sortable table, search as you type, side panel with copies and history
- ISBN lookup that fills in title, author and cover from [Open Library](https://openlibrary.org)
- CSV import with a preview that marks bad rows before anything is saved, and CSV export
- Removing books can be undone

**Members (kiosk mode)**
- Browse, reserve, renew and see your own history
- "Readers also borrowed" suggestions
- Signs out after three minutes idle

**Everywhere**
- `Ctrl+K` command palette, `F2` for the desk, light and dark themes
- Admin, librarian and member roles
- Insights: borrowing heatmap, monthly trend, genres, top books and readers

| Catalogue | Circulation desk |
|---|---|
| ![Book details](docs/04-book-details.png) | ![Circulation desk](docs/06-circulation-desk.png) |
| **Insights (dark)** | **Member kiosk** |
| ![Insights](docs/12-insights-dark.png) | ![Kiosk](docs/15-kiosk-discover.png) |

## Setup

Windows 10 or 11, about 2 GB of free disk space, and an internet connection the first time.
**You don't need to install MySQL or choose any database passwords.**

### 1. Download and open

1. Download the `.zip` from the [latest release](https://github.com/akx-vishnu/shelfwise/releases/latest).
2. Right-click it and choose **Extract All**.
3. Open the `Shelfwise` folder and double-click **Shelfwise.exe**. Keep it next to the
   `_internal` folder.

If Windows says *"Windows protected your PC"*, click **More info**, then **Run anyway**. The app
is not code-signed.

### 2. Press Get started

![Welcome screen with a Get started button](docs/setup-1-welcome.png)

### 3. Wait for the ticks

Shelfwise downloads MySQL Community Server from Oracle (about 280 MB, GPL licence), runs it
privately on your computer and creates your library. It stops MySQL when you close the app.

![Setup checklist showing each stage](docs/setup-2-installing.png)

### 4. Create your account

This is the administrator account you will sign in with. To try the app with 56 books, 40
members and a year of loans, tick **Fill the library with sample data** (takes about a minute).

![Create your account form](docs/setup-3-account.png)

### 5. Start using it

![Ready screen with shortcuts to add books and members](docs/setup-4-ready.png)

### Adding other people

Add members under **Members** and staff under **Settings**. Shelfwise shows a temporary password
to hand over; they choose their own when they first sign in.

### If you already have a MySQL server

Choose **I already have a MySQL server** on the welcome screen. Enter its address and an
administrator login (usually `root` and the password chosen when MySQL was installed). Shelfwise
uses it once to create the database and a limited account for itself.

### Problems

| What you see | What to do |
|---|---|
| *Access denied for user 'root'* | That is not the server's password. Press **Back**, then **Get started** to use a private MySQL instead. |
| *Couldn't download MySQL* | Check your internet connection and press **Try again**. |
| *Needs the Microsoft Visual C++ Redistributable* | Install it from [Microsoft](https://aka.ms/vs/17/release/vc_redist.x64.exe), then try again. |
| *Can't reach the database* | Press **Try again**. With your own server, make sure MySQL is running. |
| Anything else | Look in `%LOCALAPPDATA%\Shelfwise\shelfwise.log`. |

### From source (any platform)

Python 3.11 or later:

```bash
git clone https://github.com/akx-vishnu/shelfwise.git
cd shelfwise
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m shelfwise
```

The automatic MySQL setup is Windows-only. Elsewhere, use your own server, for example with
Docker:

```bash
docker run -d --name shelfwise-mysql -e MYSQL_ROOT_PASSWORD=change-me -p 127.0.0.1:3306:3306 mysql:8.4
```

The sample data also creates the accounts `librarian` and `meera` (a member), with the password
`demo-pass-2026`. Use sample data only for trying things out.

## How it is built

```mermaid
flowchart LR
    UI["ui/<br>Tkinter + CustomTkinter<br>no SQL"] --> S["services/<br>rules, permissions,<br>hand-written SQL"]
    S --> DB["db/<br>connection, transactions,<br>migrations"]
    DB --> M[("MySQL 8")]
```

```mermaid
erDiagram
    users ||--o{ loans : borrows
    users ||--o{ reservations : places
    books ||--o{ copies : has
    books ||--o{ reservations : "queued for"
    books }o--o{ authors : book_authors
    genres ||--o{ books : classifies
    copies ||--o{ loans : "lent as"
```

Decisions worth a look:

- **The database enforces the important rules.** Unique indexes on generated columns allow
  only one open loan per copy and one active reservation per member and book
  ([001_schema.sql](shelfwise/db/migrations/001_schema.sql)).
- **A copy's state is never stored.** `available`, `loaned` and `held` are derived in a view,
  so they cannot drift out of step ([002_views.sql](shelfwise/db/migrations/002_views.sql)).
- **Circulation is safe with several desks.** Each change is one transaction that locks the
  book first; [test_concurrency.py](tests/test_concurrency.py) races real connections.
- **Charts are drawn on a plain Tk canvas** ([charts.py](shelfwise/ui/charts.py)), without a
  plotting library.

## Security

- Every value reaches MySQL as a query parameter; the few identifiers that cannot be are
  whitelisted.
- Passwords are stored as salted `scrypt` hashes; five wrong attempts lock an account for
  five minutes; temporary passwords must be changed at first sign-in.
- The app runs as a MySQL user that can read and write rows in its own database only.
- CSV exports are protected against spreadsheet formula injection.

**Limitation:** this is a two-tier desktop app. Roles are enforced by the app, and each
installation keeps its database password in a local `.env` file
(`%LOCALAPPDATA%\Shelfwise` for the packaged app). Anyone who can read that file can change
the data directly. Use it on trusted machines; a multi-site deployment would need a server
API between the app and the database.

## Development

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check .
set SHELFWISE_TEST_PASSWORD=<MySQL root password>   # export on macOS/Linux
pytest
python tools/build.py        # Windows executable in dist/
python tools/screenshots.py  # regenerates docs/ (Windows)
```

Tests use a real MySQL server and recreate the databases `shelfwise_test` and
`shelfwise_setup_test`. Database and interface tests are skipped when
`SHELFWISE_TEST_PASSWORD` is not set.

## Sample data

Sample book titles and authors are real; the covers are generated by the app.
