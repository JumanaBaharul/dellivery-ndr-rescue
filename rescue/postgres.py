"""Optional single-service PostgreSQL store. Use a direct or session connection."""
import logging
import os
import secrets
from urllib.parse import urlsplit

from psycopg_pool import ConnectionPool
from . import guard


def connect(url):
    # Prevent driver reconnect warnings from including connection details.
    logging.getLogger('psycopg.pool').disabled = True
    local = urlsplit(url).hostname in ('localhost','127.0.0.1','::1')
    def configure(conn):
        conn.execute("SET search_path TO rescue_private")
        conn.commit()
    pool = ConnectionPool(url, open=False, min_size=1, max_size=6, timeout=12,
        configure=configure, check=ConnectionPool.check_connection,
        kwargs=dict(connect_timeout=8, sslmode='disable' if local else 'verify-full',
                    **({} if local else {'sslrootcert':os.getenv('PGSSLROOTCERT','system')})))
    pool.open()
    return pool


def migrate(pool):
    """Version 1 bootstraps a separate empty installation, never imports demo files."""
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(4078193)")
        conn.execute("CREATE SCHEMA IF NOT EXISTS rescue_private")
        conn.execute("REVOKE ALL ON SCHEMA rescue_private FROM PUBLIC")
        conn.execute("""CREATE TABLE IF NOT EXISTS settings (
            id integer PRIMARY KEY, salt text NOT NULL, version integer NOT NULL)""")
        conn.execute("INSERT INTO settings VALUES(1,%s,1) ON CONFLICT DO NOTHING",
                     (secrets.token_hex(32),))
        salt, version = conn.execute("SELECT salt,version FROM settings WHERE id=1").fetchone()
        if version != 1:
            raise RuntimeError('Unsupported database version')
        conn.execute("""CREATE TABLE IF NOT EXISTS chats (
            id text PRIMARY KEY, scope text, state text, body bytea NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS queue ON chats(scope,state)")
        conn.execute("""CREATE TABLE IF NOT EXISTS overview (
            id text PRIMARY KEY REFERENCES chats ON DELETE CASCADE, scope text,
            last_event double precision, updated double precision, body bytea NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS recent ON overview(scope,last_event DESC)")
        conn.execute("CREATE TABLE IF NOT EXISTS blocked(contact text PRIMARY KEY)")
        probe = conn.execute("SELECT body FROM chats LIMIT 1").fetchone()
        if probe:
            guard.decode(probe[0])
        return salt.encode()


class Session:
    """Existing store uses fixed qmark SQL, explicit commit and rollback on close."""
    def __init__(self, pool):
        self.pool = pool
        self.conn = pool.getconn()

    def execute(self, sql, args=()):
        return self.conn.execute(sql.replace('%','%%').replace('?', '%s'), args)

    def commit(self):
        self.conn.commit()

    def close(self):
        try:
            self.conn.rollback()
        finally:
            self.pool.putconn(self.conn)
