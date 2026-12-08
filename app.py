from flask import Flask, render_template, request, redirect, url_for, abort, flash

from database import Database, DB_NAME
from repositories import ProjectRepository, TaskRepository, TimeRepository
from services import TimerService, ReportService, GanttService
from schedule_parser import ScheduleLoader
from validation import TaskValidator


class PlannerApp:
    """Главный класс: создаёт объекты и регистрирует маршруты Flask."""

    def __init__(self, db_path=DB_NAME):
        self.flask = Flask(__name__)
        self.flask.secret_key = "planner-учебный-проект"  # нужен для сообщений flash
        self.db = Database(db_path)
        self.projects = ProjectRepository(self.db)
        self.tasks = TaskRepository(self.db)
        self.times = TimeRepository(self.db)
        self.timer = TimerService(self.tasks, self.times)
        self.reports = ReportService(self.db)
        self.gantt = GanttService(self.tasks, self.projects)
        self.schedule = ScheduleLoader()
        self.flask.jinja_env.filters["hm"] = ReportService.format_minutes
        self.flask.jinja_env.filters["hms"] = ReportService.format_seconds
        self.flask.context_processor(self.inject_active_timer)
        self.register_routes()

    def inject_active_timer(self):
        """Панель запущенного таймера доступна на каждой странице."""
        return {"active_timer": self.timer.get_active()}

    def register_routes(self):
        add = self.flask.add_url_rule
        add("/", "index", self.index)
        add("/project/add", "add_project", self.add_project, methods=["POST"])
        add("/project/<int:pid>", "project_page", self.project_page)
        add("/project/<int:pid>/delete", "delete_project", self.delete_project, methods=["POST"])
        add("/task/add", "add_task", self.add_task, methods=["POST"])
        add("/task/<int:tid>", "task_page", self.task_page)
        add("/task/<int:tid>/edit", "edit_task", self.edit_task, methods=["POST"])
        add("/task/<int:tid>/delete", "delete_task", self.delete_task, methods=["POST"])
        add("/timer/quick-start", "quick_start", self.quick_start, methods=["POST"])
        add("/task/<int:tid>/timer/<action>", "timer_action", self.timer_action, methods=["POST"])
        add("/task/<int:tid>/manual", "manual_time", self.manual_time, methods=["POST"])
        add("/reports", "reports", self.reports_page)
        add("/gantt", "gantt", self.gantt_page)
        add("/schedule", "schedule", self.schedule_page, methods=["GET", "POST"])

    # ---------- проекты ----------
    def index(self):
        data = []
        for p in self.projects.get_all():
            tasks = self.tasks.get_by_project(p.id)
            done = len([t for t in tasks if t.status == "done"])
            minutes = sum(self.times.total_minutes(t.id) for t in tasks)
            data.append({"project": p, "tasks": len(tasks), "done": done, "minutes": minutes})
        names = {p.id: p.name for p in self.projects.get_all()}
        open_tasks = [(names.get(t.project_id, ""), t) for t in self.tasks.get_open()]
        return render_template("index.html", data=data, open_tasks=open_tasks)

    def add_project(self):
        name = request.form.get("name", "").strip()
        if name:
            self.projects.add(name, request.form.get("description", "").strip())
        return redirect(url_for("index"))

    def delete_project(self, pid):
        self.projects.delete(pid)
        return redirect(url_for("index"))

    def project_page(self, pid):
        project = self.projects.get(pid)
        if project is None:
            abort(404)
        tasks = self.tasks.get_by_project(pid)
        minutes = {t.id: self.times.total_minutes(t.id) for t in tasks}
        return render_template("project.html", project=project, tasks=tasks, minutes=minutes)

    # ---------- задачи ----------
    def add_task(self):
        try:
            pid = int(request.form["project_id"])
        except ValueError:
            abort(400)
        if self.projects.get(pid) is None:
            abort(404)
        title = request.form.get("title", "").strip()
        if title:
            start, due, error = TaskValidator.dates(request.form.get("start_date"),
                                                    request.form.get("due_date"))
            if error:
                flash(error)
                return redirect(url_for("project_page", pid=pid))
            self.tasks.add(pid, title, TaskValidator.priority(request.form.get("priority"), 2),
                           start, due, request.form.get("notes", "").strip())
        return redirect(url_for("project_page", pid=pid))

    def task_page(self, tid):
        task = self.tasks.get(tid)
        if task is None:
            abort(404)
        project = self.projects.get(task.project_id)
        return render_template("task.html", task=task, project=project,
                               entries=self.times.get_by_task(tid),
                               total=self.times.total_minutes(tid),
                               elapsed=self.timer.elapsed(tid))

    def edit_task(self, tid):
        task = self.tasks.get(tid)
        if task is None:
            abort(404)
        start, due, error = TaskValidator.dates(request.form.get("start_date"),
                                                request.form.get("due_date"))
        if error:
            flash(error)
            return redirect(url_for("task_page", tid=tid))
        title = request.form.get("title", "").strip() or task.title
        self.tasks.update(tid, title,
                          TaskValidator.priority(request.form.get("priority"), task.priority),
                          TaskValidator.status(request.form.get("status"), task.status),
                          start, due, request.form.get("notes", "").strip())
        return redirect(url_for("task_page", tid=tid))

    def delete_task(self, tid):
        task = self.tasks.get(tid)
        if task is None:
            abort(404)
        self.tasks.delete(tid)
        return redirect(url_for("project_page", pid=task.project_id))

    # ---------- учёт времени ----------
    def _back(self, default):
        """Вернуться на страницу, с которой нажали кнопку (только свой сайт)."""
        target = request.form.get("next", "")
        if target.startswith("/") and not target.startswith("//"):
            return redirect(target)
        return redirect(default)

    def _start_timer(self, tid):
        """Запустить таймер; для выполненной задачи вместо этого показать сообщение."""
        if self.tasks.get(tid).status == "done":
            flash("Задача выполнена: таймер для неё не запускается")
            return
        self.timer.start(tid)

    def timer_action(self, tid, action):
        if self.tasks.get(tid) is None:
            abort(404)
        if action == "start":
            self._start_timer(tid)
        elif action == "pause":
            self.timer.pause(tid)
        elif action == "stop":
            self.timer.stop(tid)
        else:
            abort(404)
        return self._back(url_for("task_page", tid=tid))

    def quick_start(self):
        """Запуск таймера с главной страницы: задача выбирается из списка."""
        try:
            tid = int(request.form.get("task_id", ""))
        except ValueError:
            return redirect(url_for("index"))
        if self.tasks.get(tid) is not None:
            self._start_timer(tid)
        return self._back(url_for("index"))

    def manual_time(self, tid):
        try:
            minutes = int(request.form.get("minutes", 0))
        except ValueError:
            minutes = 0
        day = request.form.get("day", "")
        if day:
            self.timer.add_manual(tid, day, minutes)
        return redirect(url_for("task_page", tid=tid))

    # ---------- отчёты, Гант, расписание ----------
    def reports_page(self):
        return render_template("reports.html", by_day=self.reports.by_day(),
                               by_week=self.reports.by_week(),
                               by_project=self.reports.by_project())

    def gantt_page(self):
        return render_template("gantt.html", gantt=self.gantt.build())

    def schedule_page(self):
        source = request.form.get("source", "").strip() or "sample_schedule.html"
        lessons, error = [], None
        try:
            lessons = self.schedule.get_lessons(source)
        except Exception as e:
            error = "Не удалось загрузить страницу: %s" % e
        return render_template("schedule.html", lessons=lessons, source=source, error=error)


if __name__ == "__main__":
    PlannerApp().flask.run(debug=True)
