from models import Project, Task, TimeEntry


class ProjectRepository:
    def __init__(self, db):
        self.db = db

    def get_all(self):
        rows = self.db.fetch_all("SELECT * FROM projects ORDER BY id")
        return [Project.from_row(r) for r in rows]

    def get(self, project_id):
        row = self.db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
        return Project.from_row(row) if row else None

    def add(self, name, description=""):
        return self.db.execute(
            "INSERT INTO projects (name, description) VALUES (?, ?)",
            (name, description))

    def delete(self, project_id):
        # сначала удаляем записи времени и задачи этого проекта
        self.db.execute("DELETE FROM time_entries WHERE task_id IN "
                        "(SELECT id FROM tasks WHERE project_id = ?)", (project_id,))
        self.db.execute("DELETE FROM tasks WHERE project_id = ?", (project_id,))
        self.db.execute("DELETE FROM projects WHERE id = ?", (project_id,))


class TaskRepository:
    def __init__(self, db):
        self.db = db

    def get_all(self):
        rows = self.db.fetch_all("SELECT * FROM tasks ORDER BY due_date")
        return [Task.from_row(r) for r in rows]

    def get_running(self):
        """Задачи, у которых сейчас идёт таймер."""
        rows = self.db.fetch_all("SELECT * FROM tasks WHERE timer_state = 'running'")
        return [Task.from_row(r) for r in rows]

    def get_open(self):
        """Невыполненные задачи (для списка быстрого запуска таймера)."""
        rows = self.db.fetch_all(
            "SELECT * FROM tasks WHERE status != 'done' ORDER BY project_id, priority, title")
        return [Task.from_row(r) for r in rows]

    def get_by_project(self, project_id):
        rows = self.db.fetch_all(
            "SELECT * FROM tasks WHERE project_id = ? ORDER BY priority, due_date",
            (project_id,))
        return [Task.from_row(r) for r in rows]

    def get(self, task_id):
        row = self.db.fetch_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return Task.from_row(row) if row else None

    def add(self, project_id, title, priority, start_date, due_date, notes):
        return self.db.execute(
            "INSERT INTO tasks (project_id, title, priority, start_date, due_date, notes) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, title, priority, start_date, due_date, notes))

    def update(self, task_id, title, priority, status, start_date, due_date, notes):
        self.db.execute(
            "UPDATE tasks SET title=?, priority=?, status=?, start_date=?, "
            "due_date=?, notes=? WHERE id=?",
            (title, priority, status, start_date, due_date, notes, task_id))

    def set_timer_state(self, task_id, state):
        self.db.execute("UPDATE tasks SET timer_state=? WHERE id=?", (state, task_id))

    def set_status(self, task_id, status):
        self.db.execute("UPDATE tasks SET status=? WHERE id=?", (status, task_id))

    def delete(self, task_id):
        self.db.execute("DELETE FROM time_entries WHERE task_id = ?", (task_id,))
        self.db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


class TimeRepository:
    def __init__(self, db):
        self.db = db

    def get_by_task(self, task_id):
        rows = self.db.fetch_all(
            "SELECT * FROM time_entries WHERE task_id = ? ORDER BY started_at DESC",
            (task_id,))
        return [TimeEntry.from_row(r) for r in rows]

    def get_open_entry(self, task_id):
        row = self.db.fetch_one(
            "SELECT * FROM time_entries WHERE task_id = ? AND ended_at IS NULL",
            (task_id,))
        return TimeEntry.from_row(row) if row else None

    def start_entry(self, task_id, started_at):
        return self.db.execute(
            "INSERT INTO time_entries (task_id, started_at) VALUES (?, ?)",
            (task_id, started_at))

    def close_entry(self, entry_id, ended_at, seconds):
        """Закрыть запись: в базу идут и секунды, и минуты (не меньше одной)."""
        minutes = max(1, round(seconds / 60))
        self.db.execute(
            "UPDATE time_entries SET ended_at=?, seconds=?, minutes=? WHERE id=?",
            (ended_at, seconds, minutes, entry_id))

    def add_manual(self, task_id, started_at, minutes):
        return self.db.execute(
            "INSERT INTO time_entries (task_id, started_at, ended_at, minutes, seconds, is_manual) "
            "VALUES (?, ?, ?, ?, ?, 1)",
            (task_id, started_at, started_at, minutes, minutes * 60))

    def total_minutes(self, task_id):
        row = self.db.fetch_one(
            "SELECT COALESCE(SUM(minutes), 0) AS s FROM time_entries WHERE task_id = ?",
            (task_id,))
        return row["s"]
