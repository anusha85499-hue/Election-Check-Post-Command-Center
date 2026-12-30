"""Small SQLite helper layer used by app.py and seed.py.

Everything talks to SQLite through this module so the rest of the code stays
short and readable: query(), query_one() and execute().

create_empty_database() builds the tables from schema.sql and adds the four
demonstration login accounts. It never adds check posts, officers, reports,
alerts, vehicle checks or activity rows, so a fresh install starts at zero.
"""
import os
import sqlite3
from datetime import datetime

from flask import current_app, g
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

# The four demonstration accounts. The password is the same for all of them and
# is stored only as a Werkzeug hash.
DEMO_PASSWORD = "prtvi@1234590"
ACCOUNTS = [
    {"username": "anusha.sp", "full_name": "SP Vinay Hegde", "role": "sp"},
    {"username": "anusha.dysp", "full_name": "Dy.SP Deepa R", "role": "dysp"},
    {"username": "anusha.psi", "full_name": "PSI Mahesh Gowda", "role": "psi"},
    {"username": "anusha.officer", "full_name": "Ravi Kumar S", "role": "officer"},
]


def get_db():
    """Open one connection per request and reuse it."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create every table from schema.sql (drops existing tables)."""
    db = get_db()
    with current_app.open_resource("schema.sql") as f:
        db.executescript(f.read().decode("utf-8"))
    db.commit()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    if one:
        return rows[0] if rows else None
    return rows


def query_one(sql, args=()):
    return query(sql, args, one=True)


def execute(sql, args=()):
    """Run an INSERT/UPDATE/DELETE and return the new row id."""
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    new_id = cur.lastrowid
    cur.close()
    return new_id


def create_empty_database(path):
    """Build the database from schema.sql and add the four login accounts.

    Called when the app starts without a database file, and by seed.py. No
    operational records are written, so every count reads zero afterwards.
    """
    folder = os.path.dirname(os.path.abspath(path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            conn.executescript(f.read())
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for account in ACCOUNTS:
            conn.execute(
                """INSERT INTO users (username, password_hash, full_name, role, officer_id, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (account["username"], generate_password_hash(DEMO_PASSWORD),
                 account["full_name"], account["role"], None, stamp),
            )
        conn.commit()
    finally:
        conn.close()
