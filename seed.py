"""Автоматическое наполнение базы тестовыми данными.

Запуск: python seed.py
"""
import random
from datetime import date, datetime, timedelta

from database import Database
from repositories import ProjectRepository, TaskRepository, TimeRepository

PROJECTS = {
    "Ознакомительная практика": [
        ("Выбрать стек технологий", 1, "done", -40, -20),
        ("Сделать модули проектов и задач", 1, "done", -19, 0),
        ("Создать базу данных", 2, "in_progress", 1, 28),
        ("Отчёты и диаграмма Ганта", 2, "new", 29, 56),
        ("Тестирование и документация", 3, "new", 57, 71),
    ],
    "Программирование": [
        ("Лабораторная работа по ООП", 2, "in_progress", -5, 6),
        ("Курсовая: диаграмма классов", 1, "new", 7, 25),
    ],
    "Высшая математика": [
        ("Подготовка к контрольной", 1, "in_progress", -3, 4),
        ("Индивидуальное задание", 3, "new", 5, 20),
    ],
}


def seed(db):
    projects = ProjectRepository(db)
    tasks = TaskRepository(db)
    times = TimeRepository(db)
    today = date.today()

    for name, task_list in PROJECTS.items():
        project_id = projects.add(name, "Тестовый проект")
        for title, priority, status, s, e in task_list:
            task_id = tasks.add(project_id, title, priority,
                                (today + timedelta(days=s)).isoformat(),
                                (today + timedelta(days=e)).isoformat(),
                                "")
            tasks.set_status(task_id, status)
            # для начатых и выполненных задач создаём случайные записи времени
            if status != "new":
                for _ in range(random.randint(3, 6)):
                    day = today - timedelta(days=random.randint(0, 13))
                    moment = datetime(day.year, day.month, day.day,
                                      random.randint(9, 20), 0, 0)
                    times.add_manual(task_id, moment.strftime("%Y-%m-%d %H:%M:%S")[:10],
                                     random.choice([25, 40, 60, 90, 120]))


if __name__ == "__main__":
    database = Database()
    if database.fetch_one("SELECT id FROM projects LIMIT 1"):
        print("База уже содержит данные, наполнение пропущено.")
    else:
        seed(database)
        print("Тестовые данные добавлены.")
