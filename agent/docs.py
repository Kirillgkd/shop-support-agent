"""Поиск по rules.md и courses.md (RAG без эмбеддингов).

Документы режутся на разделы по заголовкам «## ». Запрос и разделы приводятся
к основам слов, раздел получает балл за каждое совпавшее слово: редкие слова
весят больше (IDF), совпадение в заголовке - втрое больше.

Две версии. Первая (improved=False) осталась для сравнения: основа - первые 5 букв,
поэтому «курс» и «курсы» считались разными словами, а в ответ шло 3 раздела.
Вторая появилась после анализа ошибок: окончания отбрасываются, в ответ идёт 5 разделов.
"""
import math
import re

from .config import SHOP_DIR

_ENDINGS = re.compile(r"(ами|ями|ого|его|ому|ему|ыми|ими|ов|ев|ей|ой|ий|ый|ая|яя|ое|ее|ые|ие|ам|ям|ах|ях|ом|ем|ет|ут|ют|ит|ат|ят|у|ю|а|я|ы|и|е|о|ь)$")


def _stems(text: str, improved: bool) -> list[str]:
    """Основы слов: нижний регистр, ё→е, без коротких слов."""
    words = [w for w in re.findall(r"[a-zа-я0-9]+", text.lower().replace("ё", "е")) if len(w) >= 3]
    if not improved:
        return [w[:5] for w in words]
    # Отбрасываем окончание (если остаётся хотя бы 3 буквы) и берём первые 6 букв.
    return [(_ENDINGS.sub("", w) if len(_ENDINGS.sub("", w)) >= 3 else w)[:6] for w in words]


class Index:
    def __init__(self, improved: bool):
        self.improved = improved
        self.chunks = []
        for name in ("rules.md", "courses.md"):
            text = (SHOP_DIR / name).read_text(encoding="utf-8")
            for part in re.split(r"\n(?=## )", text):
                title = part.strip().splitlines()[0].lstrip("# ").strip()
                self.chunks.append({"source": name, "title": title, "text": part.strip(),
                                    "title_stems": set(_stems(title, improved)), "stems": set(_stems(part, improved))})
        self.df = {}    # в скольких разделах встречается основа
        for chunk in self.chunks:
            for stem in chunk["stems"]:
                self.df[stem] = self.df.get(stem, 0) + 1

    def search(self, query: str) -> list[dict]:
        scored = []
        for chunk in self.chunks:
            score = 0.0
            for stem in set(_stems(query, self.improved)):
                if stem in chunk["stems"]:
                    idf = math.log(1 + len(self.chunks) / self.df[stem])
                    score += idf * (3 if stem in chunk["title_stems"] else 1)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda pair: -pair[0])
        top_k = 5 if self.improved else 3
        return [{"source": c["source"], "title": c["title"], "text": c["text"]} for _, c in scored[:top_k]]


_INDEXES = {False: Index(False), True: Index(True)}


def search(query: str, improved: bool = True) -> list[dict]:
    """Самые подходящие разделы документов."""
    return _INDEXES[improved].search(query)
