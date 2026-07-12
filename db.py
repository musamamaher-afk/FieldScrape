# db.py
import sqlite3
import os
import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scraper.sqlite3")


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_url TEXT NOT NULL,
            domain TEXT NOT NULL,
            max_pages INTEGER NOT NULL DEFAULT 25,
            status TEXT NOT NULL DEFAULT 'queued',   -- queued, running, done, failed
            pages_crawled INTEGER NOT NULL DEFAULT 0,
            log TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            completed_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            type TEXT NOT NULL,         -- email, phone
            value TEXT NOT NULL,
            source_url TEXT NOT NULL,
            FOREIGN KEY (job_id) REFERENCES jobs (id)
        )
    """)
    conn.commit()
    conn.close()


def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def create_job(start_url, domain, max_pages):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO jobs (start_url, domain, max_pages, status, created_at) VALUES (?, ?, ?, 'queued', ?)",
        (start_url, domain, max_pages, now_iso()),
    )
    conn.commit()
    job_id = cur.lastrowid
    conn.close()
    return job_id


def update_job(job_id, **fields):
    if not fields:
        return
    conn = get_conn()
    cols = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [job_id]
    conn.execute(f"UPDATE jobs SET {cols} WHERE id = ?", values)
    conn.commit()
    conn.close()


def append_log(job_id, line):
    conn = get_conn()
    row = conn.execute("SELECT log FROM jobs WHERE id = ?", (job_id,)).fetchone()
    new_log = (row["log"] or "") + line + "\n"
    conn.execute("UPDATE jobs SET log = ? WHERE id = ?", (new_log, job_id))
    conn.commit()
    conn.close()


def get_job(job_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_jobs():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM jobs ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_contact(job_id, type_, value, source_url):
    conn = get_conn()
    existing = conn.execute(
        "SELECT id FROM contacts WHERE job_id = ? AND type = ? AND value = ?",
        (job_id, type_, value),
    ).fetchone()
    if existing:
        conn.close()
        return False
    conn.execute(
        "INSERT INTO contacts (job_id, type, value, source_url) VALUES (?, ?, ?, ?)",
        (job_id, type_, value, source_url),
    )
    conn.commit()
    conn.close()
    return True


def get_contacts(job_id):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM contacts WHERE job_id = ? ORDER BY type, value", (job_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_job(job_id):
    conn = get_conn()
    conn.execute("DELETE FROM contacts WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    conn.commit()
    conn.close()
