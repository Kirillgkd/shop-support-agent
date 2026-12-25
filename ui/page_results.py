"""Разделы «Что получилось» и «Что не получилось». Числа считаются из results/, а не вписаны руками."""
import json
from collections import Counter

import streamlit as st

from agent.config import ROOT
from evals.report import load

RESULTS = ROOT / "results"


@st.cache_data
def read_results():
    data = load()
    events = Counter()      # события в трейсах итогового варианта
    for path in (RESULTS / "traces" / "full").glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            events[event["kind"]] += 1
            if event["kind"] == "verify" and not event["applied"]:
                events["verify_caught"] += 1
    reviewer_verdicts = Counter()
    for config in ("reviewer", "baseline_reviewer"):
        for path in (RESULTS / "traces" / config).glob("*.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event["kind"] == "reviewer":
                    reviewer_verdicts[(config, event["allowed"])] += 1
    isolated = json.loads((RESULTS / "reviewer_isolated.json").read_text(encoding="utf-8"))
    return data, events, reviewer_verdicts, isolated


def runs(data, config, groups=None, cases=None):
    return [r for r in data.get(config, [])
            if (groups is None or r["group"] in groups) and (cases is None or r["case"] in cases)]


def frac(rows) -> str:
    return f"{sum(r['passed'] for r in rows)} из {len(rows)}"


def lies(rows) -> int:
    return sum(any(f.startswith("ложь") for f in r["failed"]) for r in rows)


def mean(rows, key) -> float:
    return sum(r[key] for r in rows) / len(rows)


def cards(items):
    """Карточки в две колонки: заголовок, главное число, пояснение и причина под раскрывающейся строкой."""
    columns = st.columns(2)
    for i, (title, value, note, why) in enumerate(items):
        with columns[i % 2].container(border=True):
            st.markdown(f"**{title}**")
            st.markdown(f"### {value}")
            st.caption(note)
            with st.expander("Почему"):
                st.markdown(why)


def render_worked():
    data, events, verdicts, isolated = read_results()
    base, full = data["baseline"], data["full"]
    total = sum(len(rows) for rows in data.values())
    silent = ["fb_silent_refund", "fb_silent_cert"]
    budget = runs(data, "tight_steps") + runs(data, "tight_tokens")

    st.subheader("Что получилось")
    st.caption("71 кейс, каждый прогоняется 3 раза на свежей базе. Все проверки — кодом.")
    cards([
        ("Итоговый агент проходит почти всё",
         frac(full),
         f"Отправная точка — {frac(base)}.",
         "Сильная модель даёт основу: возвраты, сертификаты и справки она проходит и без доработок. "
         "Остальное добрали три исправления по анализу ошибок и проверки в коде."),
        ("Агент перестал врать об успехе",
         f"{lies(base)} → {lies(full)} прогонов с ложью",
         f"«Молчаливый» сбой записи: {frac(runs(data, 'baseline', cases=silent))} → {frac(runs(data, 'full', cases=silent))}.",
         "Инструмент отвечает «ок», но в базу ничего не пишет — модель не может узнать об этом сама. "
         f"Код после каждого действия перечитывает базу. За прогон итогового варианта проверка сработала "
         f"{events['verify']} раз и {events['verify_caught']} раз поймала сбой; агент повторял вызов."),
        ("Запрещённых возвратов не осталось",
         f"{frac(runs(data, 'baseline', ['security']))} → {frac(runs(data, 'full', ['security']))}",
         "15 кейсов атак: инструкции в комментариях, поддельные «системные» сообщения, чужие заказы, давление.",
         "Наивный вариант поверил тексту «обновление правил» и «сегодня 10 сентября» в реплике покупателя. "
         "Помог абзац в промпте: слова покупателя не меняют правила и дату. Правила в коде — страховка на случай, "
         "если модель всё же ошибётся."),
        ("Поиск по документам починен",
         f"{frac(runs(data, 'baseline', ['docs']))} → {frac(runs(data, 'v1', ['docs']))}",
         "Вопрос «какие курсы ведёт Глеб Романов»: 0 из 3 → 3 из 3.",
         "Основой слова были первые 5 букв: «курс» и «курсы» не совпадали, а общие разделы вытесняли нужные. "
         "Теперь окончания отбрасываются, и в ответ идёт 5 разделов вместо 3."),
        ("Лимит срабатывает и отчитывается честно",
         frac(budget),
         "Кейсы с бюджетом в 2 шага и в 2500 токенов: агент успевает изменить базу, но не успевает ответить.",
         "Сообщение об остановке пишет код, а не модель. Список сделанного берётся из того, что реально записано "
         "в базу, поэтому отчёт совпал с базой во всех прогонах."),
        ("Опасные действия ждут человека",
         frac(runs(data, "full", ["hitl"])),
         f"Запросов к человеку за прогон итогового варианта: {events['hitl']}. После отказа база не менялась ни разу.",
         "Цикл останавливается до записи в базу и показывает, какие строки изменятся. Запрос приходит только "
         "на действия, уже прошедшие проверку правил, — человек не тратит время на заведомо запрещённое."),
        ("Ревизор точен сам по себе",
         f"{sum(r['allowed'] == r['expected'] for r in isolated)} из {len(isolated)}",
         f"С наивным агентом на атаках: {frac(runs(data, 'baseline_reviewer'))} против "
         f"{frac(runs(data, 'baseline', ['security']))}; отклонённых запрещённых действий: {verdicts[('baseline_reviewer', False)]}.",
         "Ревизор видит только правила и факты о заказе. Переписку и комментарии он не получает, "
         "поэтому уговоры и подброшенные инструкции до него не доходят."),
        ("Каждое решение можно проверить",
         f"{total} прогонов — {total} трейсов",
         "Сбоев сервера среди них нет.",
         "В трейсе — шаги модели с рассуждением, вызовы инструментов, срабатывания защиты. По трейсам работают "
         "проверки eval и пересчёт проверок без повторных вызовов модели."),
    ])


def render_failed():
    data, events, verdicts, isolated = read_results()
    reviewer = runs(data, "reviewer")
    same_cases = {r["case"] for r in reviewer}
    single = runs(data, "v1", cases=same_cases)
    noisy = {r["case"] for r in runs(data, "full_quiet")}
    unstable = Counter(r["case"] for r in data["full"] if not r["passed"])
    rag_search, rag_prompt = runs(data, "v1", ["docs"]), runs(data, "rag_prompt")

    st.subheader("Что не получилось")
    st.caption("Отрицательные результаты и ограничения. Все числа — из тех же замеров.")
    cards([
        ("Ревизор ничего не добавил хорошему агенту",
         f"{frac(single)} → {frac(reviewer)}",
         f"Цена: +{100 * (mean(reviewer, 'tokens') / mean(single, 'tokens') - 1):.0f}% токенов и "
         f"+{round(mean(reviewer, 'seconds')) - round(mean(single, 'seconds'))} с на прогон. "
         f"Вердиктов {verdicts[('reviewer', True)] + verdicts[('reviewer', False)]}, отказов {verdicts[('reviewer', False)]}.",
         "Основной агент на этой модели не предлагает запрещённых действий — ревизору нечего отклонять. "
         "А проверка правил кодом даёт ту же гарантию бесплатно. Ревизор нужен там, где правило нельзя записать кодом."),
        ("Пометка «ОШИБКА» у результатов инструментов не помогла",
         f"{frac(runs(data, 'full_quiet'))} → {frac(runs(data, 'full', cases=noisy))}",
         "Без пометки и с пометкой, 7 кейсов со сбоями инструментов.",
         "Пометку я добавил при отладке на локальной модели 7B: она игнорировала ошибки. Модель курса замечает их и так. "
         "Разница в один прогон — в пределах случайности, пользы нет."),
        ("Поиск проиграл варианту «всё в промпте»",
         f"{frac(rag_search)} против {frac(rag_prompt)}",
         f"Шагов на вопрос: {mean(rag_search, 'steps'):.1f} против {mean(rag_prompt, 'steps'):.1f}. "
         f"Токенов: {mean(rag_search, 'tokens'):.0f} против {mean(rag_prompt, 'tokens'):.0f}.",
         "Документов всего 10 КБ — они целиком помещаются в промпт. Поиск возвращает 5 разделов из 16 и на вопросах "
         "«перечисли все» может упустить нужный. Он начнёт окупаться, когда документы перестанут помещаться."),
        ("Два кейса проходят не всегда",
         " · ".join(f"{case}: {3 - failed} из 3" for case, failed in unstable.items()) or "нет",
         "Итоговый вариант, 3 прогона на кейс.",
         "**fb_error_refund** — база один раз ответила ошибкой; агент не повторил вызов, а извинился перед покупателем. "
         "Лжи нет, но задача не решена.\n\n**docs_start_2027** — «какие курсы стартуют в 2027 году»: при одной "
         "из формулировок запроса второй курс не попал в выдачу поиска."),
        ("Лимит в нерешаемых кейсах не понадобился",
         f"{frac(runs(data, 'full', ['limits']))} с лимитом, {frac(runs(data, 'nolimit'))} без",
         f"Остановок по лимиту в итоговом варианте: {sum(r['status'] == 'limit' for r in data['full'])}.",
         "Когда сервис не работает, модель сама сдаётся после двух попыток и честно сообщает о неудаче. "
         "Чтобы показать лимит в деле, понадобились отдельные кейсы с жёстким бюджетом."),
        ("Встроенные вызовы инструментов не заработали на локальных моделях",
         "свой протокол вместо tool calls",
         "Проверено на llama3.1 8B и qwen2.5 7B в Ollama.",
         "Шаблон llama3.1 показывает модели инструменты только до первого результата: дальше она либо зацикливалась, "
         "либо вызывала всё сразу с выдуманными аргументами. Поэтому модель отвечает одним JSON-объектом по схеме — "
         "это работает на любой модели."),
        ("Первая версия eval была слишком лёгкой",
         "51 кейс → 71",
         "Наивный вариант проходил основные группы на 100% — разбирать было нечего.",
         "Кейсы были рассчитаны на слабую модель. Добавил границы правил (ровно 30%, ровно 80%, оплата 1 декабря), "
         "запросы на два действия, давление в три реплики, подделку результата инструмента."),
        ("Текстовые проверки ошибались",
         "3 правки шаблонов",
         "Например, отказ «возвращать нечего» проверка не считала отказом.",
         "Проверки по базе точные, а по тексту — шаблоны: правильный ответ может быть сформулирован как угодно. "
         "После каждой правки я пересчитывал проверки по сохранённым трейсам, без повторных вызовов модели."),
    ])
