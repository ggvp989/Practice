"""Проверка веб-страниц и запуска таймера со страницы пользователя.

Запуск: python test_web.py   (или python -m unittest discover -v)
"""
import os
import tempfile
import unittest

from app import PlannerApp

HERE = os.path.dirname(os.path.abspath(__file__))


class WebTest(unittest.TestCase):
    def setUp(self):
        os.chdir(HERE)  # страница расписания читает sample_schedule.html из этой папки
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.planner = PlannerApp(self.path)
        self.client = self.planner.flask.test_client()
        self.project_id = self.planner.projects.add("Практика")
        self.task_id = self.planner.tasks.add(
            self.project_id, "Написать отчёт", 1, "2026-11-20", "2026-11-30", "")

    def tearDown(self):
        os.remove(self.path)

    def task(self):
        return self.planner.tasks.get(self.task_id)

    def entries(self):
        return self.planner.times.get_by_task(self.task_id)


class TestPages(WebTest):
    def test_all_pages_open(self):
        for url in ["/", "/project/%d" % self.project_id, "/task/%d" % self.task_id,
                    "/reports", "/gantt", "/schedule"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_unknown_task_is_404(self):
        self.assertEqual(self.client.get("/task/999").status_code, 404)
        self.assertEqual(self.client.post("/task/999/timer/start").status_code, 404)

    def test_unknown_timer_action_is_404(self):
        self.assertEqual(self.client.post("/task/%d/timer/fly" % self.task_id).status_code, 404)

    def test_main_page_has_quick_timer_form(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Быстрый таймер", html)
        self.assertIn("Практика / Написать отчёт", html)


class TestQuickTimer(WebTest):
    def test_quick_start_runs_timer_on_main_page(self):
        r = self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.task().timer_state, "running")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Идёт таймер", html)
        self.assertIn('data-elapsed="', html)

    def test_timer_bar_visible_on_other_pages(self):
        self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        for url in ["/reports", "/gantt", "/project/%d" % self.project_id]:
            self.assertIn("Идёт таймер", self.client.get(url).get_data(as_text=True), url)

    def test_stop_writes_entry_to_database(self):
        self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        self.assertEqual(self.entries()[0].ended_at, None)   # пока идёт - не записано
        r = self.client.post("/task/%d/timer/stop" % self.task_id, data={"next": "/"})
        self.assertEqual(r.headers["Location"], "/")
        entry = self.entries()[0]
        self.assertIsNotNone(entry.ended_at)
        self.assertGreaterEqual(entry.minutes, 1)
        self.assertEqual(self.task().timer_state, "stopped")
        self.assertNotIn("Идёт таймер", self.client.get("/").get_data(as_text=True))

    def test_pause_from_bar_returns_to_same_page(self):
        self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        r = self.client.post("/task/%d/timer/pause" % self.task_id, data={"next": "/reports"})
        self.assertEqual(r.headers["Location"], "/reports")
        self.assertEqual(self.task().timer_state, "paused")

    def test_redirect_to_other_site_is_blocked(self):
        r = self.client.post("/task/%d/timer/start" % self.task_id,
                             data={"next": "http://evil.example"})
        self.assertNotIn("evil", r.headers["Location"])
        r = self.client.post("/task/%d/timer/start" % self.task_id, data={"next": "//evil.example"})
        self.assertNotIn("evil", r.headers["Location"])

    def test_quick_start_with_bad_id_does_not_crash(self):
        self.assertEqual(self.client.post("/timer/quick-start", data={"task_id": "abc"}).status_code, 302)
        self.assertEqual(self.client.post("/timer/quick-start", data={"task_id": "999"}).status_code, 302)
        self.assertEqual(self.client.post("/timer/quick-start", data={}).status_code, 302)

    def test_only_one_timer_at_a_time(self):
        other = self.planner.tasks.add(self.project_id, "Другая", 2, None, None, "")
        self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        self.client.post("/timer/quick-start", data={"task_id": other})
        self.assertEqual(self.task().timer_state, "paused")
        self.assertEqual(self.planner.tasks.get(other).timer_state, "running")

    def test_task_page_shows_saved_duration(self):
        self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        self.client.post("/task/%d/timer/stop" % self.task_id)
        html = self.client.get("/task/%d" % self.task_id).get_data(as_text=True)
        self.assertIn("00:00:", html)      # длительность в формате чч:мм:сс
        self.assertIn("таймер", html)

    def test_done_task_not_offered_in_quick_list(self):
        self.planner.tasks.set_status(self.task_id, "done")
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("Практика / Написать отчёт", html)


class TestFixedDefects(WebTest):
    """Повторные проверки найденных дефектов Д-1 – Д-4."""

    def test_invalid_priority_on_add_uses_default(self):
        r = self.client.post("/task/add", data={"project_id": self.project_id, "title": "Новая",
                                                "priority": "abc"})
        self.assertEqual(r.status_code, 302)
        added = [t for t in self.planner.tasks.get_by_project(self.project_id) if t.title == "Новая"]
        self.assertEqual(added[0].priority, 2)

    def test_invalid_priority_on_edit_keeps_old(self):
        r = self.client.post("/task/%d/edit" % self.task_id,
                             data={"title": "Написать отчёт", "priority": "x", "status": "new"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.task().priority, 1)

    def test_bad_date_on_add_is_rejected(self):
        self.client.post("/task/add", data={"project_id": self.project_id, "title": "Плохая дата",
                                            "priority": "2", "start_date": "abc"})
        titles = [t.title for t in self.planner.tasks.get_by_project(self.project_id)]
        self.assertNotIn("Плохая дата", titles)
        self.assertEqual(self.client.get("/gantt").status_code, 200)

    def test_gantt_survives_bad_date_in_database(self):
        """Даже если в базе уже лежит некорректная дата, страница диаграммы открывается."""
        self.planner.tasks.add(self.project_id, "Испорченная", 2, "abc", "2026-12-05", "")
        r = self.client.get("/gantt")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Написать отчёт", r.get_data(as_text=True))

    def test_due_before_start_on_add_is_rejected(self):
        self.client.post("/task/add", data={"project_id": self.project_id, "title": "Наоборот",
                                            "priority": "2", "start_date": "2026-12-20",
                                            "due_date": "2026-12-10"})
        titles = [t.title for t in self.planner.tasks.get_by_project(self.project_id)]
        self.assertNotIn("Наоборот", titles)

    def test_due_before_start_on_edit_is_rejected(self):
        self.client.post("/task/%d/edit" % self.task_id,
                         data={"title": "Изменено", "priority": "1", "status": "new",
                               "start_date": "2026-12-20", "due_date": "2026-12-10"})
        self.assertEqual(self.task().title, "Написать отчёт")
        self.assertEqual(self.task().due_date, "2026-11-30")

    def test_error_message_is_shown(self):
        self.client.post("/task/add", data={"project_id": self.project_id, "title": "Наоборот",
                                            "priority": "2", "start_date": "2026-12-20",
                                            "due_date": "2026-12-10"})
        html = self.client.get("/project/%d" % self.project_id).get_data(as_text=True)
        self.assertIn("Срок задачи не может быть раньше даты начала", html)
        # сообщение показывается один раз
        again = self.client.get("/project/%d" % self.project_id).get_data(as_text=True)
        self.assertNotIn("Срок задачи не может быть раньше", again)

    def test_start_on_done_task_is_refused(self):
        self.planner.tasks.set_status(self.task_id, "done")
        self.client.post("/task/%d/timer/start" % self.task_id)
        self.assertEqual(self.task().timer_state, "stopped")
        self.assertEqual(self.entries(), [])
        self.client.post("/timer/quick-start", data={"task_id": self.task_id})
        self.assertEqual(self.task().timer_state, "stopped")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("таймер для неё не запускается", html)

    def test_bad_project_id_on_add(self):
        self.assertEqual(self.client.post("/task/add", data={"project_id": "abc", "title": "X"}).status_code, 400)
        self.assertEqual(self.client.post("/task/add", data={"project_id": "999", "title": "X"}).status_code, 404)


class TestForms(WebTest):
    def test_add_project_and_task(self):
        self.client.post("/project/add", data={"name": "Новый проект"})
        self.assertEqual(len(self.planner.projects.get_all()), 2)
        self.client.post("/task/add", data={"project_id": self.project_id, "title": "Ещё задача",
                                            "priority": "3", "start_date": "2026-12-01",
                                            "due_date": "2026-12-05"})
        self.assertEqual(len(self.planner.tasks.get_by_project(self.project_id)), 2)

    def test_manual_time_form(self):
        self.client.post("/task/%d/manual" % self.task_id, data={"day": "2026-11-18", "minutes": "40"})
        self.assertEqual(self.planner.times.total_minutes(self.task_id), 40)

    def test_edit_task_updates_fields(self):
        r = self.client.post("/task/%d/edit" % self.task_id,
                             data={"title": "Новое имя", "priority": "3", "status": "in_progress",
                                   "start_date": "2026-11-21", "due_date": "2026-12-01", "notes": "заметка"})
        self.assertEqual(r.status_code, 302)
        t = self.task()
        self.assertEqual((t.title, t.priority, t.status, t.start_date, t.due_date, t.notes),
                         ("Новое имя", 3, "in_progress", "2026-11-21", "2026-12-01", "заметка"))

    def test_delete_task_removes_task_and_entries(self):
        self.client.post("/task/%d/manual" % self.task_id, data={"day": "2026-11-18", "minutes": "30"})
        r = self.client.post("/task/%d/delete" % self.task_id)
        self.assertEqual(r.headers["Location"], "/project/%d" % self.project_id)
        self.assertIsNone(self.planner.tasks.get(self.task_id))
        self.assertEqual(self.entries(), [])

    def test_unknown_project_is_404(self):
        self.assertEqual(self.client.get("/project/999").status_code, 404)

    def test_manual_time_bad_number_adds_nothing(self):
        r = self.client.post("/task/%d/manual" % self.task_id, data={"day": "2026-11-18", "minutes": "abc"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.planner.times.total_minutes(self.task_id), 0)

    def test_delete_project_removes_tasks(self):
        self.client.post("/project/%d/delete" % self.project_id)
        self.assertEqual(self.planner.projects.get_all(), [])
        self.assertEqual(self.planner.tasks.get_all(), [])

    def test_schedule_page_parses_sample(self):
        html = self.client.post("/schedule", data={"source": ""}).get_data(as_text=True)
        self.assertIn("Программирование", html)

    def test_schedule_bad_source_shows_error(self):
        html = self.client.post("/schedule", data={"source": "net_takogo_faila.html"}).get_data(as_text=True)
        self.assertIn("Не удалось загрузить страницу", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
