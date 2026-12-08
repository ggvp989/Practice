import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta

from database import Database
from repositories import ProjectRepository, TaskRepository, TimeRepository
from services import TimerService, ReportService, GanttService
from schedule_parser import ScheduleLoader
from validation import TaskValidator


class FakeClock:
    """Подменяет часы, чтобы проверять таймер без реального ожидания."""

    def __init__(self, start):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


class BaseTest(unittest.TestCase):
    """Перед каждым тестом создаём пустую временную базу."""

    def setUp(self):
        self.clock = FakeClock(datetime(2026, 11, 20, 10, 0, 0))
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.db = Database(self.path)
        self.projects = ProjectRepository(self.db)
        self.tasks = TaskRepository(self.db)
        self.times = TimeRepository(self.db)
        self.timer = TimerService(self.tasks, self.times, now_func=self.clock)
        self.project_id = self.projects.add("Тестовый проект")
        today = date.today()
        self.task_id = self.tasks.add(self.project_id, "Тестовая задача", 2,
                                      today.isoformat(),
                                      (today + timedelta(days=5)).isoformat(), "")

    def tearDown(self):
        os.remove(self.path)


class TestTimer(BaseTest):
    def test_start_sets_running_and_status(self):
        self.timer.start(self.task_id)
        task = self.tasks.get(self.task_id)
        self.assertEqual(task.timer_state, "running")
        self.assertEqual(task.status, "in_progress")
        self.assertIsNotNone(self.times.get_open_entry(self.task_id))

    def test_pause_closes_entry(self):
        self.timer.start(self.task_id)
        self.timer.pause(self.task_id)
        task = self.tasks.get(self.task_id)
        self.assertEqual(task.timer_state, "paused")
        self.assertIsNone(self.times.get_open_entry(self.task_id))

    def test_stop_after_pause(self):
        self.timer.start(self.task_id)
        self.timer.pause(self.task_id)
        self.timer.stop(self.task_id)
        self.assertEqual(self.tasks.get(self.task_id).timer_state, "stopped")

    def test_double_start_makes_one_entry(self):
        self.timer.start(self.task_id)
        self.timer.start(self.task_id)
        self.assertEqual(len(self.times.get_by_task(self.task_id)), 1)

    def test_manual_time(self):
        self.assertTrue(self.timer.add_manual(self.task_id, "2026-11-10", 45))
        self.assertEqual(self.times.total_minutes(self.task_id), 45)

    def test_manual_time_negative(self):
        self.assertFalse(self.timer.add_manual(self.task_id, "2026-11-10", -5))
        self.assertEqual(self.times.total_minutes(self.task_id), 0)


class TestRealTimeTimer(BaseTest):
    """Таймер считает по реальному времени и записывает его в базу при стопе."""

    def test_stop_saves_real_elapsed_time(self):
        self.timer.start(self.task_id)
        self.clock.advance(hours=1, minutes=5, seconds=10)
        saved = self.timer.stop(self.task_id)
        self.assertEqual(saved, 3910)
        entry = self.times.get_by_task(self.task_id)[0]
        self.assertEqual(entry.seconds, 3910)
        self.assertEqual(entry.minutes, 65)
        self.assertEqual(entry.ended_at, "2026-11-20 11:05:10")

    def test_nothing_saved_before_stop(self):
        self.timer.start(self.task_id)
        self.clock.advance(minutes=30)
        self.assertEqual(self.times.total_minutes(self.task_id), 0)
        self.assertEqual(self.timer.elapsed(self.task_id), 1800)

    def test_pause_and_resume_are_summed(self):
        self.timer.start(self.task_id)
        self.clock.advance(minutes=10)
        self.timer.pause(self.task_id)
        self.clock.advance(minutes=45)          # время паузы не считается
        self.timer.start(self.task_id)
        self.clock.advance(minutes=5)
        self.timer.stop(self.task_id)
        self.assertEqual(self.times.total_minutes(self.task_id), 15)
        self.assertEqual(len(self.times.get_by_task(self.task_id)), 2)

    def test_short_session_counts_as_one_minute(self):
        self.timer.start(self.task_id)
        self.clock.advance(seconds=20)
        self.timer.stop(self.task_id)
        entry = self.times.get_by_task(self.task_id)[0]
        self.assertEqual(entry.seconds, 20)
        self.assertEqual(entry.minutes, 1)

    def test_stop_without_start_does_nothing(self):
        self.assertEqual(self.timer.stop(self.task_id), 0)
        self.assertEqual(self.times.get_by_task(self.task_id), [])

    def test_start_second_task_pauses_first(self):
        other = self.tasks.add(self.project_id, "Вторая задача", 2, None, None, "")
        self.timer.start(self.task_id)
        self.clock.advance(minutes=7)
        self.timer.start(other)
        self.assertEqual(self.tasks.get(self.task_id).timer_state, "paused")
        self.assertEqual(self.tasks.get(other).timer_state, "running")
        self.assertEqual(self.times.total_minutes(self.task_id), 7)
        self.assertEqual(len(self.tasks.get_running()), 1)

    def test_get_active(self):
        self.assertIsNone(self.timer.get_active())
        self.timer.start(self.task_id)
        self.clock.advance(seconds=90)
        active = self.timer.get_active()
        self.assertEqual(active["task"].id, self.task_id)
        self.assertEqual(active["elapsed"], 90)
        self.timer.stop(self.task_id)
        self.assertIsNone(self.timer.get_active())

    def test_time_survives_new_service_object(self):
        """Состояние лежит в базе, поэтому после перезапуска программы отсчёт не теряется."""
        self.timer.start(self.task_id)
        self.clock.advance(minutes=3)
        restarted = TimerService(self.tasks, self.times, now_func=self.clock)
        self.assertEqual(restarted.get_active()["elapsed"], 180)

    def test_format_seconds(self):
        self.assertEqual(ReportService.format_seconds(3930), "01:05:30")

    def test_start_on_done_task_does_nothing(self):
        """Для выполненной задачи таймер не запускается (дефект Д-4)."""
        self.tasks.set_status(self.task_id, "done")
        self.assertFalse(self.timer.start(self.task_id))
        self.assertEqual(self.tasks.get(self.task_id).timer_state, "stopped")
        self.assertEqual(self.times.get_by_task(self.task_id), [])


class TestMigration(unittest.TestCase):
    def test_old_database_gets_seconds_column(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        conn = sqlite3.connect(path)
        conn.executescript("""
            CREATE TABLE time_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
                started_at TEXT NOT NULL, ended_at TEXT, minutes INTEGER DEFAULT 0, is_manual INTEGER DEFAULT 0);
            INSERT INTO time_entries (task_id, started_at, ended_at, minutes) VALUES (1, 'x', 'x', 10);
        """)
        conn.commit()
        conn.close()
        db = Database(path)
        row = db.fetch_one("SELECT seconds FROM time_entries")
        self.assertEqual(row["seconds"], 600)
        os.remove(path)


class TestReports(BaseTest):
    def test_by_day_and_project(self):
        self.timer.add_manual(self.task_id, "2026-11-10", 30)
        self.timer.add_manual(self.task_id, "2026-11-10", 60)
        self.timer.add_manual(self.task_id, "2026-11-11", 20)
        reports = ReportService(self.db)
        by_day = dict(reports.by_day())
        self.assertEqual(by_day["2026-11-10"], 90)
        self.assertEqual(by_day["2026-11-11"], 20)
        self.assertEqual(dict(reports.by_project())["Тестовый проект"], 110)

    def test_by_week(self):
        self.timer.add_manual(self.task_id, "2026-11-10", 30)
        self.timer.add_manual(self.task_id, "2026-11-11", 30)
        weeks = ReportService(self.db).by_week()
        self.assertEqual(len(weeks), 1)
        self.assertEqual(weeks[0][1], 60)

    def test_format_minutes(self):
        self.assertEqual(ReportService.format_minutes(95), "1 ч 35 мин")


class TestGantt(BaseTest):
    def test_rows_and_percents(self):
        gantt = GanttService(self.tasks, self.projects).build()
        self.assertEqual(len(gantt["rows"]), 1)
        row = gantt["rows"][0]
        self.assertEqual(row["left"], 0)
        self.assertAlmostEqual(row["width"], 100)

    def test_task_without_dates_skipped(self):
        self.tasks.add(self.project_id, "Без дат", 3, None, None, "")
        gantt = GanttService(self.tasks, self.projects).build()
        self.assertEqual(len(gantt["rows"]), 1)

    def test_invalid_date_skipped(self):
        """Строка вместо даты не ломает диаграмму (дефект Д-2)."""
        self.tasks.add(self.project_id, "Плохая дата", 2, "abc", "2026-12-05", "")
        gantt = GanttService(self.tasks, self.projects).build()
        self.assertEqual(len(gantt["rows"]), 1)

    def test_reversed_dates_skipped(self):
        """Срок раньше начала не попадает на диаграмму (дефект Д-3)."""
        self.tasks.add(self.project_id, "Наоборот", 2, "2026-12-20", "2026-12-10", "")
        gantt = GanttService(self.tasks, self.projects).build()
        self.assertEqual(len(gantt["rows"]), 1)
        self.assertTrue(all(0 <= r["left"] <= 100 for r in gantt["rows"]))

    def test_empty(self):
        self.tasks.delete(self.task_id)
        gantt = GanttService(self.tasks, self.projects).build()
        self.assertEqual(gantt["rows"], [])


class TestValidator(unittest.TestCase):
    """Проверка данных формы задачи (дефекты Д-1, Д-2, Д-3)."""

    def test_priority_valid(self):
        self.assertEqual(TaskValidator.priority("1", 2), 1)
        self.assertEqual(TaskValidator.priority("3", 2), 3)

    def test_priority_invalid_uses_default(self):
        for bad in ["abc", "", None, "0", "4", "-1", "2.5"]:
            self.assertEqual(TaskValidator.priority(bad, 2), 2, bad)

    def test_status_invalid_uses_default(self):
        self.assertEqual(TaskValidator.status("done", "new"), "done")
        self.assertEqual(TaskValidator.status("zzz", "new"), "new")

    def test_dates_valid(self):
        self.assertEqual(TaskValidator.dates("2026-12-01", "2026-12-10"),
                         ("2026-12-01", "2026-12-10", None))
        self.assertEqual(TaskValidator.dates("2026-12-05", "2026-12-05")[2], None)

    def test_dates_empty_allowed(self):
        self.assertEqual(TaskValidator.dates("", None), (None, None, None))
        self.assertEqual(TaskValidator.dates("2026-12-01", ""), ("2026-12-01", None, None))

    def test_dates_bad_format(self):
        start, due, error = TaskValidator.dates("abc", "2026-12-10")
        self.assertIsNone(start)
        self.assertIn("Некорректная дата", error)
        self.assertIn("Некорректная дата", TaskValidator.dates("2026-13-40", "")[2])

    def test_dates_due_before_start(self):
        start, due, error = TaskValidator.dates("2026-12-20", "2026-12-10")
        self.assertIsNone(start)
        self.assertIn("раньше", error)


class TestSchedule(unittest.TestCase):
    def test_sample_page(self):
        lessons = ScheduleLoader().get_lessons("sample_schedule.html")
        self.assertEqual(len(lessons), 6)
        self.assertEqual(lessons[0]["subject"], "Программирование")
        self.assertEqual(lessons[0]["room"], "402")

    def test_header_skipped(self):
        lessons = ScheduleLoader().get_lessons("sample_schedule.html")
        self.assertNotEqual(lessons[0]["day"].lower(), "день")


if __name__ == "__main__":
    unittest.main(verbosity=2)
