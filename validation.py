from datetime import date

from models import Task


class TaskValidator:
    """Проверка данных формы задачи: приоритет, даты и порядок дат."""

    @staticmethod
    def priority(value, default):
        """Приоритет 1, 2 или 3; при некорректном значении возвращается default."""
        try:
            number = int(value)
        except (TypeError, ValueError):
            return default
        return number if number in Task.PRIORITIES else default

    @staticmethod
    def status(value, default):
        return value if value in Task.STATUSES else default

    @staticmethod
    def dates(start, due):
        """Проверить даты. Возвращает (начало, срок, текст ошибки).

        Пустая дата допустима (будет None). Дата должна быть в формате ГГГГ-ММ-ДД,
        срок не может быть раньше начала.
        """
        parsed = []
        for value in (start, due):
            value = (value or "").strip()
            if not value:
                parsed.append(None)
                continue
            try:
                date.fromisoformat(value)
            except ValueError:
                return None, None, "Некорректная дата: " + value
            parsed.append(value)
        if parsed[0] and parsed[1] and parsed[1] < parsed[0]:
            return None, None, "Срок задачи не может быть раньше даты начала"
        return parsed[0], parsed[1], None
