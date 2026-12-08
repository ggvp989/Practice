import sqlite3

DB_NAME = "planner.db"


class Database:
    """Класс для работы с базой данных SQLite."""

    def __init__(self, path=DB_NAME):
        self.path = path
        self.create_tables()

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def execute(self, sql, params=()):
        """Выполнить запрос на изменение, вернуть id последней записи."""
        conn = self.connect()
        cur = conn.execute(sql, params)
        conn.commit()
        last_id = cur.lastrowid
        conn.close()
        return last_id

    def fetch_all(self, sql, params=()):
        conn = self.connect()
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return rows

    def fetch_one(self, sql, params=()):
        conn = self.connect()
        row = conn.execute(sql, params).fetchone()
        conn.close()
        return row

    def create_tables(self):
        conn = self.connect()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                priority INTEGER DEFAULT 2,
                status TEXT DEFAULT 'new',
                start_date TEXT,
                due_date TEXT,
                notes TEXT DEFAULT '',
                timer_state TEXT DEFAULT 'stopped',
                FOREIGN KEY (project_id) REFERENCES projects(id)
            );
            CREATE TABLE IF NOT EXISTS time_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                minutes INTEGER DEFAULT 0,
                seconds INTEGER DEFAULT 0,
                is_manual INTEGER DEFAULT 0,
                FOREIGN KEY (task_id) REFERENCES tasks(id)
            );
        """)
        self._add_seconds_column(conn)
        conn.commit()
        conn.close()

    def _add_seconds_column(self, conn):
        """Для баз, созданных старой версией: добавить столбец seconds."""
        columns = [r["name"] for r in conn.execute("PRAGMA table_info(time_entries)")]
        if "seconds" not in columns:
            conn.execute("ALTER TABLE time_entries ADD COLUMN seconds INTEGER DEFAULT 0")
            conn.execute("UPDATE time_entries SET seconds = minutes * 60")
