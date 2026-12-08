from html.parser import HTMLParser
from urllib.request import urlopen


class ScheduleParser(HTMLParser):
    """Разбирает одну HTML-страницу и вытаскивает строки таблицы расписания.

    Ожидается, что расписание лежит в обычной таблице <table>,
    а в каждой строке <tr> ячейки идут так: день, время, предмет, аудитория.
    """

    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = ""

    def handle_data(self, data):
        if self._cell is not None:
            self._cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(self._cell.strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None


class ScheduleLoader:
    """Загружает страницу (по ссылке или из файла) и возвращает занятия."""

    def load_html(self, source):
        if source.startswith("http://") or source.startswith("https://"):
            with urlopen(source, timeout=10) as resp:
                return resp.read().decode("utf-8", errors="replace")
        with open(source, encoding="utf-8") as f:
            return f.read()

    def get_lessons(self, source):
        parser = ScheduleParser()
        parser.feed(self.load_html(source))
        lessons = []
        for row in parser.rows:
            # заголовок таблицы пропускаем, строки с недостатком ячеек тоже
            if len(row) < 4 or row[0].lower() == "день":
                continue
            lessons.append({"day": row[0], "time": row[1],
                            "subject": row[2], "room": row[3]})
        return lessons
