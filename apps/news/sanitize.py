"""
Очистка HTML из WYSIWYG-редактора от исполняемого содержимого.

Контент новостей редактор создаёт сам в QEditor (Quasar), и набор
разрешённых тегов повторяет его минимальный тулбар: абзацы, жирный,
курсив, списки, ссылки. Всё остальное (script, style, iframe, картинки,
обработчики событий, javascript:-ссылки, inline-стили) вырезается при
сохранении на сервере — так страница новости не может стать источником
XSS даже при обходе проверок на клиенте.

Реализация на стандартном html.parser: вход ограничен нашим же
редактором, поэтому строгого Whitelist-подхода достаточно, а тяжёлые
зависимости вроде bleach/html5lib не нужны.
"""

from __future__ import annotations

from html import escape
from html.parser import HTMLParser

# Тег -> разрешённые атрибуты. Теги вне списка снимаются (содержимое
# остаётся), атрибуты вне списка отбрасываются.
ALLOWED_TAGS: dict[str, set[str]] = {
    'p': set(),
    'br': set(),
    'b': set(),
    'strong': set(),
    'i': set(),
    'em': set(),
    'a': {'href'},
    'ul': set(),
    'ol': set(),
    'li': set(),
}

# Пустые теги не имеют закрывающей пары.
_VOID_TAGS = {'br'}

SAFE_URL_SCHEMES = {'http', 'https', 'mailto', 'tel'}


def _safe_href(value: str) -> bool:
    """Ссылка безопасна, если схема явная разрешённая или это относительный путь."""
    value = value.strip()
    if not value:
        return False
    if value.startswith(('/', '#', '?')):
        return True
    scheme, sep, _ = value.partition(':')
    if not sep:
        return True  # «example.org» без схемы — трактуются как относительные
    return scheme.lower() in SAFE_URL_SCHEMES


class _Sanitizer(HTMLParser):
    """Собирает выход только из разрешённых тегов и атрибутов."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_stack = 0  # глубина внутри удалённых контейнеров (script/style)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip_stack:
            # Внутри вырезанного контейнера весь вложенный контент тоже лишён.
            if tag in ('script', 'style'):
                self._skip_stack += 1
            return
        if tag in ('script', 'style'):
            self._skip_stack += 1
            return
        allowed = ALLOWED_TAGS.get(tag)
        if allowed is None:
            return
        rendered: list[str] = []
        for name, value in attrs:
            name = name.lower()
            if name not in allowed or value is None:
                continue
            if name == 'href' and not _safe_href(value):
                continue
            rendered.append(f' {name}="{escape(value, quote=True)}"')
        # Ссылки всегда открываемся в новом окне и без доступа окна к нам.
        if tag == 'a':
            rendered.append(' target="_blank"')
            rendered.append(' rel="noopener noreferrer"')
        closing = ' /' if tag in _VOID_TAGS else ''
        self.parts.append(f'<{tag}{"".join(rendered)}{closing}>')

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_TAGS:
            self.handle_starttag(tag, attrs)
        else:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._skip_stack:
            if tag in ('script', 'style'):
                self._skip_stack -= 1
            return
        if tag in ALLOWED_TAGS and tag not in _VOID_TAGS:
            self.parts.append(f'</{tag}>')

    def handle_data(self, data: str) -> None:
        if self._skip_stack:
            return
        self.parts.append(escape(data, quote=False))


def sanitize_html(markup: str) -> str:
    """Возвращает HTML, безопасный для вставки в страницу через v-html."""
    if not markup:
        return ''
    sanitizer = _Sanitizer()
    sanitizer.feed(markup)
    sanitizer.close()
    return ''.join(sanitizer.parts).strip()
