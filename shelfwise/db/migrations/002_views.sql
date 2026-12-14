-- Reporting views. A copy's state is derived, never stored, so it cannot drift.
CREATE VIEW v_copies AS
SELECT c.id, c.book_id, c.barcode, c.shelf, c.added_at,
       CASE
           WHEN c.status <> 'in_service' THEN c.status
           WHEN l.id IS NOT NULL THEN 'loaned'
           WHEN r.id IS NOT NULL THEN 'held'
           ELSE 'available'
       END AS state,
       l.due_on,
       COALESCE(l.member_id, r.member_id) AS member_id
FROM copies c
LEFT JOIN loans l ON l.open_copy_id = c.id
LEFT JOIN reservations r ON r.held_copy_id = c.id;

CREATE VIEW v_books AS
SELECT b.id, b.isbn, b.title, b.genre_id, g.name AS genre, b.publisher, b.year,
       b.created_at, b.deleted_at, b.cover IS NOT NULL AS has_cover,
       COALESCE((SELECT GROUP_CONCAT(a.name ORDER BY ba.position SEPARATOR ', ')
                 FROM book_authors ba JOIN authors a ON a.id = ba.author_id
                 WHERE ba.book_id = b.id), '') AS authors,
       (SELECT COUNT(*) FROM v_copies c
        WHERE c.book_id = b.id AND c.state NOT IN ('lost', 'withdrawn')) AS total_copies,
       (SELECT COUNT(*) FROM v_copies c
        WHERE c.book_id = b.id AND c.state = 'available') AS available_copies,
       (SELECT COUNT(*) FROM reservations r
        WHERE r.book_id = b.id AND r.status = 'waiting') AS waiting
FROM books b
JOIN genres g ON g.id = b.genre_id;

CREATE VIEW v_loans AS
SELECT l.id, l.copy_id, l.member_id, l.issued_at, l.due_on, l.returned_at, l.renewals,
       l.fine, l.fine_settled_at, l.fine_waived,
       c.barcode, b.id AS book_id, b.title, u.full_name AS member, u.member_code
FROM loans l
JOIN copies c ON c.id = l.copy_id
JOIN books b ON b.id = c.book_id
JOIN users u ON u.id = l.member_id;

CREATE VIEW v_reservations AS
SELECT r.id, r.book_id, r.member_id, r.created_at, r.status, r.ready_until,
       b.title, u.full_name AS member, u.member_code, c.barcode,
       (SELECT COUNT(*) FROM reservations q
        WHERE q.book_id = r.book_id AND q.status = 'waiting' AND q.id <= r.id) AS queue_position
FROM reservations r
JOIN books b ON b.id = r.book_id
JOIN users u ON u.id = r.member_id
LEFT JOIN copies c ON c.id = r.copy_id;

CREATE VIEW v_monthly_circulation AS
SELECT DATE_FORMAT(issued_at, '%Y-%m') AS month,
       COUNT(*) AS loans,
       SUM(returned_at IS NOT NULL AND DATE(returned_at) > due_on) AS late
FROM loans
GROUP BY month;

CREATE VIEW v_genre_popularity AS
SELECT g.name AS genre, COUNT(l.id) AS loans
FROM genres g
JOIN books b ON b.genre_id = g.id
JOIN copies c ON c.book_id = b.id
JOIN loans l ON l.copy_id = c.id
GROUP BY g.name;
