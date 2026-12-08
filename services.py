from datetime import datetime, date, timedelta

DT_FORMAT = "%Y-%m-%d %H:%M:%S"


class TimerService:
    """Таймер: старт / пауза / стоп и ручной ввод времени.

    Время берётся из системных часов (datetime.now), поэтому таймер
    привязан к реальному времени: пока страница закрыта, отсчёт не
    останавливается, а при стопе в базу записывается фактическая длительность.
    """

    def __init__(self, task_repo, time_repo, now_func=datetime.now):
        self.tasks = task_repo
        self.times = time_repo
        self.now = now_func  # можно подменить в тестах

    def _seconds_since(self, started_at):
        started = datetime.strptime(started_at, DT_FORMAT)
        return max(0, int((self.now() - started).total_seconds()))

    def _close_open_entry(self, task_id):
        """Закрыть открытую запись и вернуть, сколько секунд записано."""
        entry = self.times.get_open_entry(task_id)
        if entry is None:
            return 0
        seconds = self._seconds_since(entry.started_at)
        self.times.close_entry(entry.id, self.now().strftime(DT_FORMAT), seconds)
        return seconds

    def start(self, task_id):
        task = self.tasks.get(task_id)
        if task is None or task.timer_state == "running":
            return False
        if task.status == "done":
            return False  # для выполненной задачи таймер не запускается
        # одновременно может идти только один таймер: остальные ставим на паузу
        for other in self.tasks.get_running():
            self.pause(other.id)
        self.times.start_entry(task_id, self.now().strftime(DT_FORMAT))
        self.tasks.set_timer_state(task_id, "running")
        if task.status == "new":
            self.tasks.set_status(task_id, "in_progress")
        return True

    def pause(self, task_id):
        task = self.tasks.get(task_id)
        if task is None or task.timer_state != "running":
            return 0
        seconds = self._close_open_entry(task_id)
        self.tasks.set_timer_state(task_id, "paused")
        return seconds

    def stop(self, task_id):
        """Остановить таймер: время записывается в базу, возвращается число секунд."""
        seconds = self._close_open_entry(task_id)
        self.tasks.set_timer_state(task_id, "stopped")
        return seconds

    def get_active(self):
        """Данные о запущенном таймере для панели на всех страницах."""
        running = self.tasks.get_running()
        if not running:
            return None
        task = running[0]
        entry = self.times.get_open_entry(task.id)
        if entry is None:
            return None
        return {"task": task, "started_at": entry.started_at,
                "elapsed": self._seconds_since(entry.started_at)}

    def elapsed(self, task_id):
        """Сколько секунд идёт текущая запись задачи (0, если таймер не идёт)."""
        entry = self.times.get_open_entry(task_id)
        return self._seconds_since(entry.started_at) if entry else 0

    def add_manual(self, task_id, day, minutes):
        if minutes <= 0:
            return False
        self.times.add_manual(task_id, day + " 12:00:00", minutes)
        return True


class ReportService:
    """Статистика затраченного времени по дням, неделям и проектам."""

    def __init__(self, db):
        self.db = db

    def by_day(self):
        rows = self.db.fetch_all(
            "SELECT substr(started_at, 1, 10) AS day, SUM(minutes) AS total "
            "FROM time_entries GROUP BY day ORDER BY day DESC LIMIT 14")
        return [(r["day"], r["total"]) for r in rows]

    def by_week(self):
        rows = self.db.fetch_all(
            "SELECT strftime('%Y-W%W', started_at) AS week, SUM(minutes) AS total "
            "FROM time_entries GROUP BY week ORDER BY week DESC LIMIT 10")
        return [(r["week"], r["total"]) for r in rows]

    def by_project(self):
        rows = self.db.fetch_all(
            "SELECT p.name AS name, COALESCE(SUM(e.minutes), 0) AS total "
            "FROM projects p "
            "LEFT JOIN tasks t ON t.project_id = p.id "
            "LEFT JOIN time_entries e ON e.task_id = t.id "
            "GROUP BY p.id ORDER BY total DESC")
        return [(r["name"], r["total"]) for r in rows]

    @staticmethod
    def format_seconds(seconds):
        return "%02d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)

    @staticmethod
    def format_minutes(minutes):
        return "%d ч %02d мин" % (minutes // 60, minutes % 60)


class GanttService:
    """Готовит данные для диаграммы Ганта (полосы рисуются в шаблоне через CSS)."""

    def __init__(self, task_repo, project_repo):
        self.tasks = task_repo
        self.projects = project_repo

    @staticmethod
    def _period(task):
        """Начало и срок задачи как даты; None, если даты некорректны или срок раньше начала."""
        try:
            start = date.fromisoformat(task.start_date)
            end = date.fromisoformat(task.due_date)
        except (TypeError, ValueError):
            return None
        return (start, end) if start <= end else None

    def build(self):
        names = {p.id: p.name for p in self.projects.get_all()}
        items = []
        for t in self.tasks.get_all():
            period = self._period(t) if (t.start_date and t.due_date) else None
            if period:
                items.append((t, period[0], period[1]))
        if not items:
            return {"rows": [], "days": []}

        start = min(i[1] for i in items)
        end = max(i[2] for i in items)
        total_days = (end - start).days + 1

        rows = []
        for t, t_start, t_end in items:
            rows.append({
                "title": t.title,
                "project": names.get(t.project_id, ""),
                "status": t.status,
                "left": (t_start - start).days / total_days * 100,
                "width": max(((t_end - t_start).days + 1) / total_days * 100, 1.5),
                "period": "%s - %s" % (t.start_date, t.due_date),
            })

        # подписи для шкалы: примерно раз в неделю
        days = []
        d = start
        while d <= end:
            days.append({"label": d.strftime("%d.%m"),
                         "left": (d - start).days / total_days * 100})
            d += timedelta(days=7)
        return {"rows": rows, "days": days}
