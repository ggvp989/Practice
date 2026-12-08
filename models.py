class Project:
    def __init__(self, id, name, description=""):
        self.id = id
        self.name = name
        self.description = description

    @classmethod
    def from_row(cls, row):
        return cls(row["id"], row["name"], row["description"])


class Task:
    PRIORITIES = {1: "высокий", 2: "средний", 3: "низкий"}
    STATUSES = {"new": "новая", "in_progress": "в работе", "done": "выполнена"}

    def __init__(self, id, project_id, title, priority, status,
                 start_date, due_date, notes, timer_state):
        self.id = id
        self.project_id = project_id
        self.title = title
        self.priority = priority
        self.status = status
        self.start_date = start_date
        self.due_date = due_date
        self.notes = notes
        self.timer_state = timer_state

    @classmethod
    def from_row(cls, row):
        return cls(row["id"], row["project_id"], row["title"], row["priority"],
                   row["status"], row["start_date"], row["due_date"],
                   row["notes"], row["timer_state"])

    @property
    def priority_text(self):
        return self.PRIORITIES.get(self.priority, "-")

    @property
    def status_text(self):
        return self.STATUSES.get(self.status, self.status)


class TimeEntry:
    def __init__(self, id, task_id, started_at, ended_at, minutes, seconds, is_manual):
        self.id = id
        self.task_id = task_id
        self.started_at = started_at
        self.ended_at = ended_at
        self.minutes = minutes
        self.seconds = seconds
        self.is_manual = bool(is_manual)

    @classmethod
    def from_row(cls, row):
        return cls(row["id"], row["task_id"], row["started_at"],
                   row["ended_at"], row["minutes"], row["seconds"], row["is_manual"])
