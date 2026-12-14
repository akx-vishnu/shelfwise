"""Sample library: books, members and a year of borrowing.

The history is produced by calling the real services with a simulated clock, so it
obeys the same rules as live data. `python -m shelfwise.demo` loads it from the CLI.
"""

import random
from datetime import datetime, timedelta

from .db import Database
from .services import Services, ShelfwiseError, User

DEMO_PASSWORD = "demo-pass-2026"

# title | author | genre | year
BOOKS = """
Pride and Prejudice|Jane Austen|Classic|1813
Emma|Jane Austen|Classic|1815
Jane Eyre|Charlotte Brontë|Classic|1847
Wuthering Heights|Emily Brontë|Classic|1847
Great Expectations|Charles Dickens|Classic|1861
Crime and Punishment|Fyodor Dostoevsky|Classic|1866
The Picture of Dorian Gray|Oscar Wilde|Classic|1890
Moby-Dick|Herman Melville|Classic|1851
To Kill a Mockingbird|Harper Lee|Fiction|1960
The Great Gatsby|F. Scott Fitzgerald|Fiction|1925
The God of Small Things|Arundhati Roy|Fiction|1997
Midnight's Children|Salman Rushdie|Fiction|1981
The Kite Runner|Khaled Hosseini|Fiction|2003
The Alchemist|Paulo Coelho|Fiction|1988
Malgudi Days|R. K. Narayan|Fiction|1943
Never Let Me Go|Kazuo Ishiguro|Fiction|2005
Dune|Frank Herbert|Science Fiction|1965
Foundation|Isaac Asimov|Science Fiction|1951
Neuromancer|William Gibson|Science Fiction|1984
The Left Hand of Darkness|Ursula K. Le Guin|Science Fiction|1969
Ender's Game|Orson Scott Card|Science Fiction|1985
The Martian|Andy Weir|Science Fiction|2011
Fahrenheit 451|Ray Bradbury|Science Fiction|1953
Nineteen Eighty-Four|George Orwell|Science Fiction|1949
The Hobbit|J. R. R. Tolkien|Fantasy|1937
A Wizard of Earthsea|Ursula K. Le Guin|Fantasy|1968
The Name of the Wind|Patrick Rothfuss|Fantasy|2007
American Gods|Neil Gaiman|Fantasy|2001
Mistborn|Brandon Sanderson|Fantasy|2006
Circe|Madeline Miller|Fantasy|2018
The Hound of the Baskervilles|Arthur Conan Doyle|Mystery|1902
And Then There Were None|Agatha Christie|Mystery|1939
Murder on the Orient Express|Agatha Christie|Mystery|1934
The Big Sleep|Raymond Chandler|Mystery|1939
Gone Girl|Gillian Flynn|Mystery|2012
The Name of the Rose|Umberto Eco|Mystery|1980
A Brief History of Time|Stephen Hawking|Science|1988
Cosmos|Carl Sagan|Science|1980
The Selfish Gene|Richard Dawkins|Science|1976
Silent Spring|Rachel Carson|Science|1962
The Gene|Siddhartha Mukherjee|Science|2016
Surely You're Joking, Mr. Feynman!|Richard Feynman|Science|1985
Sapiens|Yuval Noah Harari|History|2011
The Discovery of India|Jawaharlal Nehru|History|1946
Guns, Germs, and Steel|Jared Diamond|History|1997
The Silk Roads|Peter Frankopan|History|2015
The Diary of a Young Girl|Anne Frank|Biography|1947
Wings of Fire|A. P. J. Abdul Kalam|Biography|1999
Long Walk to Freedom|Nelson Mandela|Biography|1994
The Story of My Experiments with Truth|M. K. Gandhi|Biography|1927
Clean Code|Robert C. Martin|Computing|2008
The Pragmatic Programmer|Andrew Hunt, David Thomas|Computing|1999
Introduction to Algorithms|Thomas H. Cormen|Computing|1990
Design Patterns|Erich Gamma, Richard Helm|Computing|1994
The Mythical Man-Month|Frederick P. Brooks|Computing|1975
Code|Charles Petzold|Computing|1999
""".strip().splitlines()

MEMBERS = (
    "Meera Nair,Arjun Menon,Diya Thomas,Kabir Sharma,Ananya Iyer,Rohan Das,Sara Joseph,"
    "Vikram Rao,Isha Patel,Aditya Kumar,Neha Pillai,Farhan Ali,Lakshmi Warrier,Dev Kapoor,"
    "Priya Varma,Nikhil George,Tara Sen,Rahul Bose,Zoya Khan,Kiran Shetty,Maya Krishnan,"
    "Sanjay Gupta,Aisha Rahman,Varun Reddy,Nandini Roy,Joel Mathew,Ritu Singh,Manu Prasad,"
    "Elena Fernandes,Omar Siddiqui,Gauri Desai,Sidharth Mohan,Anjali Babu,Harsh Jain,"
    "Fathima Noor,Ravi Chandran,Sneha Kurup,Akhil Suresh,Parvathy Raj,John Abraham"
).split(",")


class _Clock:
    def __init__(self, value: datetime):
        self.value = value

    def __call__(self) -> datetime:
        return self.value


def load_sample_data(
    db: Database, admin: User, *, days: int = 370, now: datetime | None = None, seed: int = 7
) -> None:
    """Fill an empty library, all or nothing. All sample accounts use `DEMO_PASSWORD`."""
    with db.transaction():  # one commit instead of thousands
        _load(db, admin, days, now, seed)


def _load(db: Database, admin: User, days: int, now: datetime | None, seed: int) -> None:
    if db.scalar("SELECT COUNT(*) FROM books"):
        raise ShelfwiseError("Sample data can only be added to an empty library.")
    now = now or datetime.now()
    rng = random.Random(seed)
    clock = _Clock(now - timedelta(days=days))
    app = Services(db, clock)

    app.accounts.create_user(
        admin,
        username="librarian",
        full_name="Latha Menon",
        role="librarian",
        password=DEMO_PASSWORD,
    )
    members = []
    for name in MEMBERS:
        user, _ = app.accounts.create_user(
            admin,
            username=name.split()[0].lower(),
            full_name=name,
            email=f"{name.split()[0].lower()}@example.org",
            password=DEMO_PASSWORD,
        )
        members.append(user)
    # Demo accounts skip the forced password change so they are quick to try.
    db.execute("UPDATE users SET must_change_password = FALSE WHERE role <> 'admin'")

    barcodes: list[str] = []
    weights: list[float] = []
    for index, line in enumerate(BOOKS):
        title, authors, genre, year = line.split("|")
        book_id = app.catalog.save_book(
            admin,
            {"title": title, "authors": authors, "genre": genre, "year": year},
            copies=rng.choice((1, 2, 2, 3)),
            shelf=f"{genre[:2].upper()}-{index % 9 + 1}",
        )
        popularity = rng.paretovariate(1.3)
        for copy in app.catalog.copies(book_id):
            barcodes.append(copy["barcode"])
            weights.append(popularity)

    returns: dict[int, list[str]] = {}
    for day in range(days + 1):
        clock.value = now - timedelta(days=days - day)
        for barcode in returns.pop(day, []):
            result = app.circulation.return_copy(admin, barcode)
            if result["fine"] and rng.random() < 0.9:
                app.circulation.settle_fine(admin, result["id"], waive=rng.random() < 0.1)
        weekend = clock.value.weekday() >= 5
        busy = 1 + 0.5 * (clock.value.month in (4, 5, 11))
        for _ in range(int(rng.triangular(0, 6 if weekend else 10, 2) * busy)):
            barcode = rng.choices(barcodes, weights)[0]
            member = rng.choice(members)
            try:
                app.circulation.issue(admin, barcode, member.member_code)
            except ShelfwiseError:
                continue  # already out, at the limit, or blocked: the rules working
            late = member is not members[0] and rng.random() < 0.09
            keep = rng.randint(15, 26) if late else rng.randint(2, 14)
            # A few books from the last two months have simply not come back yet.
            if late and days - 60 < day < days - 15:
                keep = days
            returns.setdefault(day + keep, []).append(barcode)

    clock.value = now
    out = [
        b
        for b in app.catalog.search(limit=200)[0]
        if not b["available_copies"] and b["total_copies"]
    ]
    for book in out[:6]:
        for member in rng.sample(members, 5):
            try:
                app.circulation.reserve(member, book["id"])
                break
            except ShelfwiseError:
                continue
    # A couple of ready holds, and one for the demo member.
    meera = members[0]
    for book in app.catalog.search(available_only=True, sort="newest", limit=3)[0]:
        try:
            app.circulation.reserve(meera, book["id"])
            break
        except ShelfwiseError:
            continue


def main() -> None:
    from .config import load_db_config

    config = load_db_config()
    if not config.configured:
        raise SystemExit("Run the app once to set up the database, then load sample data.")
    db = Database(config)
    services = Services(db)
    if services.accounts.has_admin():
        row = db.one("SELECT id FROM users WHERE role = 'admin' AND active ORDER BY id LIMIT 1")
        admin = services.accounts.get_user(row["id"])
    else:
        admin = services.accounts.create_first_admin("admin", "Demo Admin", DEMO_PASSWORD)
    load_sample_data(db, admin)
    print("Sample data loaded.")


if __name__ == "__main__":
    main()
