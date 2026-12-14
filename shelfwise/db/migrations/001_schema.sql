-- Core tables. Money is DECIMAL, every relationship is a foreign key, and the
-- "one open loan per copy" style rules are enforced by the database itself.
CREATE TABLE users (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(40) NOT NULL UNIQUE,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(120) NOT NULL DEFAULT '',
    phone VARCHAR(30) NOT NULL DEFAULT '',
    role ENUM('admin', 'librarian', 'member') NOT NULL,
    member_code VARCHAR(12) NULL UNIQUE,
    password_hash VARCHAR(200) NOT NULL,
    must_change_password BOOLEAN NOT NULL DEFAULT FALSE,
    failed_logins TINYINT UNSIGNED NOT NULL DEFAULT 0,
    locked_until DATETIME NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL
);

CREATE TABLE genres (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(60) NOT NULL UNIQUE
);

CREATE TABLE authors (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(120) NOT NULL UNIQUE
);

CREATE TABLE books (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    isbn VARCHAR(13) NULL UNIQUE,
    title VARCHAR(200) NOT NULL,
    genre_id INT UNSIGNED NOT NULL,
    publisher VARCHAR(120) NOT NULL DEFAULT '',
    year SMALLINT NULL,
    description TEXT NULL,
    cover MEDIUMBLOB NULL,
    created_at DATETIME NOT NULL,
    deleted_at DATETIME NULL,
    FOREIGN KEY (genre_id) REFERENCES genres (id),
    INDEX (title)
);

CREATE TABLE book_authors (
    book_id INT UNSIGNED NOT NULL,
    author_id INT UNSIGNED NOT NULL,
    position TINYINT UNSIGNED NOT NULL DEFAULT 0,
    PRIMARY KEY (book_id, author_id),
    FOREIGN KEY (book_id) REFERENCES books (id) ON DELETE CASCADE,
    FOREIGN KEY (author_id) REFERENCES authors (id)
);

CREATE TABLE copies (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    book_id INT UNSIGNED NOT NULL,
    barcode VARCHAR(20) NOT NULL UNIQUE,
    status ENUM('in_service', 'lost', 'withdrawn') NOT NULL DEFAULT 'in_service',
    shelf VARCHAR(20) NOT NULL DEFAULT '',
    added_at DATETIME NOT NULL,
    FOREIGN KEY (book_id) REFERENCES books (id)
);

CREATE TABLE loans (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    copy_id INT UNSIGNED NOT NULL,
    member_id INT UNSIGNED NOT NULL,
    issued_by INT UNSIGNED NOT NULL,
    issued_at DATETIME NOT NULL,
    due_on DATE NOT NULL,
    returned_at DATETIME NULL,
    renewals TINYINT UNSIGNED NOT NULL DEFAULT 0,
    fine DECIMAL(8, 2) NOT NULL DEFAULT 0,
    fine_settled_at DATETIME NULL,
    fine_waived BOOLEAN NOT NULL DEFAULT FALSE,
    open_copy_id INT UNSIGNED AS (IF(returned_at IS NULL, copy_id, NULL)) VIRTUAL,
    UNIQUE KEY one_open_loan_per_copy (open_copy_id),
    FOREIGN KEY (copy_id) REFERENCES copies (id),
    FOREIGN KEY (member_id) REFERENCES users (id),
    FOREIGN KEY (issued_by) REFERENCES users (id),
    INDEX (issued_at),
    INDEX (member_id, returned_at)
);

CREATE TABLE reservations (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    book_id INT UNSIGNED NOT NULL,
    member_id INT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL,
    status ENUM('waiting', 'ready', 'fulfilled', 'cancelled', 'expired') NOT NULL DEFAULT 'waiting',
    copy_id INT UNSIGNED NULL,
    ready_until DATE NULL,
    active_member_id INT UNSIGNED AS (IF(status IN ('waiting', 'ready'), member_id, NULL)) VIRTUAL,
    held_copy_id INT UNSIGNED AS (IF(status = 'ready', copy_id, NULL)) VIRTUAL,
    UNIQUE KEY one_active_reservation (book_id, active_member_id),
    UNIQUE KEY one_hold_per_copy (held_copy_id),
    FOREIGN KEY (book_id) REFERENCES books (id),
    FOREIGN KEY (member_id) REFERENCES users (id),
    FOREIGN KEY (copy_id) REFERENCES copies (id)
);

CREATE TABLE settings (
    name VARCHAR(40) PRIMARY KEY,
    value VARCHAR(100) NOT NULL
);

INSERT INTO settings (name, value) VALUES
    ('library_name', 'Shelfwise Library'),
    ('loan_days', '14'),
    ('max_loans', '5'),
    ('max_renewals', '2'),
    ('fine_per_day', '2.00'),
    ('fine_block', '50.00'),
    ('hold_days', '3'),
    ('currency', 'Rs.');

CREATE TABLE audit_log (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNSIGNED NULL,
    action VARCHAR(40) NOT NULL,
    detail VARCHAR(255) NOT NULL,
    at DATETIME NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (id),
    INDEX (at)
);
