# -*- coding: utf-8 -*-
"""Собирает презентацию на официальном шаблоне SkyNet.

Числа не вписаны руками: они считаются из датасета и из разборов в out/,
поэтому после любого прогона достаточно пересобрать файл, и в нём не останется
цифр от прошлой версии. Текст писался как для человека, который слушает три
минуты и решает, стоит ли это пилота.

Запуск: python tools/make_presentation.py
Результат: presentation/SkyNet_Signal_pitch_v3.pptx
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.score import GAP, bucket_from_analysis, load_pairs   # noqa: E402

TEMPLATE = ROOT / "skynet-signal-presentation-template.pptx"
OUT = ROOT / "presentation" / "SkyNet_Signal_pitch_v3.pptx"
SHOTS = ROOT / "presentation" / "shots"

INK = RGBColor(0x16, 0x18, 0x1C)
MUTED = RGBColor(0x6B, 0x72, 0x80)
ALARM = RGBColor(0xD4, 0x45, 0x2F)


# --------------------------------------------------------------------------- #
# Числа
# --------------------------------------------------------------------------- #

def gather() -> dict:
    index = json.loads((ROOT / "data" / "index.json").read_text(encoding="utf-8"))
    stats = index["stats"]

    pairs = list(load_pairs(sorted((ROOT / "out").glob("*.json"))))
    n = len(pairs)
    outcome = sum(1 for _, a, c in pairs if a["outcome"]["label"] == c["expected_outcome"])
    typed = [(a, c) for _, a, c in pairs if a.get("visit_type")]
    type_hit = sum(1 for a, c in typed if a["visit_type"] == c["visit_type"])
    bucket = sum(1 for _, a, c in pairs if bucket_from_analysis(a) == c["bucket"])

    tp = fp = fn = 0
    ungrounded = conclusions = 0
    for _, a, c in pairs:
        predicted = {i["step_id"]: i["status"] for i in a["checklist"]}
        for step in set(predicted) | set(c["expected_steps"]):
            p = predicted.get(step, "—") in GAP
            t = c["expected_steps"].get(step, {}).get("status", "not_applicable") in GAP
            tp += p and t
            fp += p and not t
            fn += t and not p
        for item in a["checklist"]:
            if item["status"] in ("done", "partial"):
                conclusions += 1
                ungrounded += not item.get("evidence")

    moods = Counter(a["mood"]["trend"] for _, a, c in pairs if a.get("mood"))
    villages = stats["by_village"]
    return {
        "visits": stats["visits"], "shifts": stats["days"], "turns": stats["turns"],
        "analyzed": n,
        "outcome": round(100 * outcome / n) if n else 0,
        "type": round(100 * type_hit / len(typed)) if typed else 0,
        "bucket": round(100 * bucket / n) if n else 0,
        "precision": tp / (tp + fp) if tp + fp else 0,
        "recall": tp / (tp + fn) if tp + fn else 0,
        "ungrounded": round(100 * ungrounded / conclusions) if conclusions else 0,
        "worsened": moods.get("worsened", 0),
        "villages": villages,
        "buckets": stats["buckets"],
        "weekday": stats["by_weekday"],
        "smalltalk": stats["by_type"].get("small_talk", 0),
        "speech_share": stats["speech_share_percent"],
        "recorded": stats["recorded_hours"],
    }


# --------------------------------------------------------------------------- #
# Вёрстка
# --------------------------------------------------------------------------- #

def set_text(frame, blocks, size=16, color=INK, space=10):
    frame.clear()
    frame.word_wrap = True
    first = True
    for block in blocks:
        text, lvl, bold, sz, col = (block + (None,) * 5)[:5]
        para = frame.paragraphs[0] if first else frame.add_paragraph()
        first = False
        para.level = lvl or 0
        para.space_after = Pt(space)
        run = para.add_run()
        run.text = text
        run.font.size = Pt(sz or size)
        run.font.bold = bool(bold)
        run.font.color.rgb = col or color


def title_body(prs, title, blocks, **kw):
    slide = prs.slides.add_slide(prs.slide_layouts[2])
    slide.shapes.title.text = title
    set_text(slide.placeholders[1].text_frame, blocks, **kw)
    return slide


def two_col(prs, title, left, right, **kw):
    slide = prs.slides.add_slide(prs.slide_layouts[3])
    slide.shapes.title.text = title
    set_text(slide.placeholders[1].text_frame, left, **kw)
    set_text(slide.placeholders[2].text_frame, right, **kw)
    return slide


def picture_slide(prs, title, image, caption):
    """Слайд со скриншотом: заголовок сверху, подпись снизу, картинка по центру."""
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.8), Inches(0.7))
    set_text(box.text_frame, [(title, 0, True, 26, INK)], space=0)

    pic = slide.shapes.add_picture(str(image), Inches(0.8), Inches(1.4))
    max_w, max_h = Inches(11.8), Inches(4.9)
    scale = min(max_w / pic.width, max_h / pic.height)
    pic.width = Emu(int(pic.width * scale))
    pic.height = Emu(int(pic.height * scale))
    pic.left = Emu(int((prs.slide_width - pic.width) / 2))

    cap = slide.shapes.add_textbox(Inches(0.8), Inches(6.5), Inches(11.8), Inches(0.7))
    set_text(cap.text_frame, [(caption, 0, False, 14, MUTED)], space=0)
    return slide


def build(d: dict) -> None:
    prs = Presentation(str(TEMPLATE))
    # Чистим слайды шаблона вместе со связями: если убрать только записи из
    # списка, части слайдов остаются в пакете и файл собирается с дублями.
    sld_id_lst = prs.slides._sldIdLst
    for sld in list(sld_id_lst):
        prs.part.drop_rel(sld.rId)
        sld_id_lst.remove(sld)

    vil = d["villages"]
    rich = max(vil.items(), key=lambda kv: kv[1]["revenue_monthly"])
    poor = min(vil.items(), key=lambda kv: kv[1]["revenue_monthly"])
    rich_name, rich_v = rich
    poor_name, poor_v = poor
    b = d["buckets"]

    # 1 — титул
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "SkyNet Signal"
    s.placeholders[1].text = (
        "Аудиоаналитика живых консультаций в мобильном офисе.\n"
        "Показывает руководителю, где в разговоре теряются заявки и клиенты."
    )

    # 2 — проблема
    title_body(prs, "Что происходит в вагончике", [
        ("За смену в мобильный офис заходит два десятка человек. Заявку "
         "оформляют единицы. Что произошло с остальными — не знает никто: "
         "записи нет, отчёта нет, память менеджера избирательна.", 0, False, 18),
        ("Руководитель видит только итог: «конверсия упала». Причина остаётся "
         "внутри разговора, и до неё не дотянуться.", 0, False, 18),
        ("При этом половина визитов — вообще не про продажу. Человек приходит "
         "сказать, что порвали кабель, что мастер не приехал, или просто "
         "поговорить про дорогу. Эти разговоры не считает никто.", 0, False, 18),
    ])

    # 3 — что делает агент
    two_col(prs, "Что делает агент", [
        ("Разбирает каждый разговор", 0, True, 18),
        ("Определяет, зачем человек пришёл, сверяет разговор с эталонным "
         "скриптом из 15 шагов, проверяет названные цены по каталогу, "
         "находит реплику, на которой разговор сломался.", 0, False, 15),
        ("Собирает смену и месяц", 0, True, 18),
        ("Складывает визиты в корзины: продано, обращение отработано, "
         "обращение потеряно, не дожали, навязали лишнее, зашли не по делу.", 0, False, 15),
    ], [
        ("Каждый вывод проверяем", 0, True, 18),
        ("Агент не цитирует текст — он называет номер реплики. Руководитель "
         "кликает и видит именно то место, на котором построен вывод. "
         "Выдумать цитату физически нельзя: номера проверяет валидатор.", 0, False, 15),
        ("Доля выводов без ссылки на реплику: %d%%" % d["ungrounded"], 0, True, 16, ALARM
         if d["ungrounded"] else INK),
    ])

    # 4 — звук
    title_body(prs, "Откуда берётся текст: микрофон и разделение голосов", [
        ("Запись идёт всё время, пока открыт вагончик — двенадцать часов. "
         "Разговоров в ней около %s%%. Остальное: гул генератора, дождь по "
         "железной крыше, собака, дети, радио и очень много тишины."
         % d["speech_share"], 0, False, 16),
        ("1. Отрезаем тишину. Порог не фиксированный, а от уровня фона этого "
         "файла: генератор в каждом вагончике гудит по-своему.", 0, False, 15),
        ("2. Разделяем голоса по спектральному портрету. Фокус, который делает "
         "задачу решаемой: менеджер — единственный голос, который звучит весь "
         "день. Его не надо записывать заранее, он находится сам.", 0, False, 15),
        ("3. Режем на визиты. По тишине это невозможно: пауза внутри разговора "
         "доходит до минуты, пока менеджер ищет в базе, а следующий человек из "
         "очереди заходит через двадцать секунд. Границу задаёт смена голоса "
         "посетителя.", 0, False, 15),
        ("4. Отбрасываем то, что консультацией не было: радио, звонок менеджера "
         "в офис, разговор двух сотрудников. Голос менеджера там есть, визита нет.",
         0, False, 15),
    ], space=8)

    # 5 — синтетика
    title_body(prs, "Данных не было. Мы их построили", [
        ("Записей живых консультаций у нас не было ни одной. Поэтому мы не "
         "выдумывали диалоги, а собрали генератор: сначала составляется план "
         "визита — кто пришёл, с чем, какие шаги менеджер выполнит, а какие "
         "провалит, — и только потом по этому плану собирается текст.", 0, False, 16),
        ("Разметка пишется в момент сборки, из факта, какие реплики "
         "произнесены. Поэтому она не может разойтись с текстом: это один "
         "объект, записанный дважды.", 0, True, 16),
        ("%d разговоров, %d реплик, %d смен по 12 часов, три посёлка по три "
         "недели. Цены и условия услуг настоящие, с сайта skynet.ru."
         % (d["visits"], d["turns"], d["shifts"]), 0, False, 16),
        ("Отдельно сделан вариант расшифровки с ошибками распознавания: "
         "потерянные слова, «абонемент» → «абонент», перепутанные говорящие и "
         "ложные визиты. Агент обязан выжить и на нём.", 0, False, 16),
    ])

    # 6 — посёлки
    two_col(prs, "Посёлки с характером: зачем это нужно", [
        ("%s" % rich_name, 0, True, 18),
        ("Покупают охотно и дорого. Менеджеры расслаблены: деньги идут сами, "
         "и на хвостах они халтурят.", 0, False, 15),
        ("%s ₽/мес выручки" % "{:,}".format(rich_v["revenue_monthly"]).replace(",", " "),
         0, True, 17),
        ("%d обращений потеряно" % rich_v["buckets"].get("failed", 0), 0, True, 17, ALARM),
    ], [
        ("%s" % poor_name, 0, True, 18),
        ("Заходят поговорить и пожаловаться, покупает редко кто. Зато чинят "
         "безупречно: заявки регистрируют, сроки называют.", 0, False, 15),
        ("%s ₽/мес выручки" % "{:,}".format(poor_v["revenue_monthly"]).replace(",", " "),
         0, True, 17),
        ("%d обращений потеряно" % poor_v["buckets"].get("failed", 0), 0, True, 17),
        ("Выручка выше там, где работают хуже. В посуточной сводке обе смены "
         "выглядят прилично — разницу видно только за месяц.", 0, False, 15, MUTED),
    ])

    # 7 — скрин панели
    if (SHOTS / "panel-overview.jpg").exists():
        picture_slide(prs, "Что видит руководитель",
                      SHOTS / "panel-overview.jpg",
                      "Срезы день / неделя / месяц, доля потерянных обращений, "
                      "ритм недели и сравнение посёлков. Понедельник пустой, "
                      "наплыв — утро выходных.")

    # 8 — скрин разбора
    if (SHOTS / "visit-detail.jpg").exists():
        picture_slide(prs, "Любое замечание раскрывается в реплику",
                      SHOTS / "visit-detail.jpg",
                      "Пять точек роста с комментариями агента. Клик по номеру "
                      "подсвечивает реплику в расшифровке — вывод проверяется глазами.")

    # 9 — как настраивали
    title_body(prs, "Как мы доводили агента", [
        ("Первый прогон выглядел отлично и врал. Оценщик считал пропуском "
         "только статус «пропущен» и выдавал точность 1.00, а интерфейс "
         "показывает «пропущен» и «частично» вместе — и по его меркам половина "
         "замечаний на экране была выдуманной.", 0, False, 16),
        ("Разбирали не метрику, а причины:", 0, True, 16),
        ("• 257 ложных замечаний из 400 — модель требовала проговорить вслух "
         "то, чего не требует регламент. Добавили правило «оценивай сделанное, "
         "а не произнесённое».", 0, False, 15),
        ("• У восьми шагов скрипта стояло «применимо ко всем», включая "
         "зашедших поговорить. Агент требовал адрес подключения у женщины, "
         "которая рассказывала про клубнику. Развели «все» и «все по делу».",
         0, False, 15),
        ("• Чек-лист отвечает, чего менеджер не сделал. Навязывание услуги, "
         "вина на клиенте и нереальный срок туда не помещались — добавили "
         "отдельное поле.", 0, False, 15),
    ], space=8)

    # 10 — метрики
    two_col(prs, "Что получилось, по честному счёту", [
        ("Тип визита      %d%%" % d["type"], 0, True, 20),
        ("Итог визита     %d%%" % d["outcome"], 0, True, 20),
        ("Корзина визита  %d%%" % d["bucket"], 0, True, 20),
        ("Замечания: точность %.2f, полнота %.2f" % (d["precision"], d["recall"]),
         0, True, 17),
        ("Выводов без ссылки на реплику: %d%%" % d["ungrounded"], 0, True, 17),
        ("Посчитано на всех %d разобранных визитах, не на витрине."
         % d["analyzed"], 0, False, 14, MUTED),
    ], [
        ("Чего агент пока не умеет", 0, True, 18),
        ("Он не признаёт неуверенность: поле для этого есть, но на границе "
         "«вопрос по оборудованию / заявка на техобслуживание» он всё равно "
         "выбирает уверенно.", 0, False, 15),
        ("Он строже нашей разметки на деловых визитах: там, где генератор "
         "считает шаг выполненным по факту произнесённой реплики, модель "
         "требует закрыть требование целиком. Это спор по существу, и мы не "
         "уверены, что правы мы.", 0, False, 15),
    ])

    # 11 — эффект
    two_col(prs, "Что это даёт SkyNet", [
        ("Потерянные обращения становятся списком", 0, True, 17),
        ("Не «конверсия упала», а %d конкретных визитов с номерами заявок, по "
         "которым никто не приехал. В них можно вернуться." % b.get("failed", 0),
         0, False, 15),
        ("Провал менеджера виден как привычка", 0, True, 17),
        ("Один не берёт телефон, второй не предлагает абонемент, третий не "
         "уточняет адрес. За одну смену это случайность, за месяц — привычка.",
         0, False, 15),
        ("Настроение как ранний сигнал", 0, True, 17),
        ("%d визитов, после которых человек ушёл раздражённее, чем пришёл. "
         "Это будущие отключения." % d["worsened"], 0, False, 15),
    ], [
        ("Пилот", 0, True, 18),
        ("Два мобильных офиса, четыре недели. Петличный микрофон на менеджере "
         "и микрофон на столе — два канала решают половину задачи разделения "
         "голосов.", 0, False, 15),
        ("Сравниваем до и после по трём числам: доля потерянных обращений, "
         "конверсия в заявку, доля визитов без контакта и следующего шага.",
         0, False, 15),
        ("Запись — персональные данные. В пилоте нужны информирование "
         "посетителей, срок хранения и обезличивание: это решается до "
         "первого включения микрофона, а не после.", 0, False, 15, MUTED),
    ])

    # 12 — команда
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Команда"
    if len(s.placeholders) > 1:
        set_text(s.placeholders[1].text_frame, [
            ("Иван Чумаков · Георгий Линчевский · Георгий Рахмалев", 0, False, 18),
            ("github.com/eeioan/skynet-signal-snt", 0, False, 15, MUTED),
        ])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print("слайдов: %d -> %s" % (len(prs.slides), OUT))


if __name__ == "__main__":
    build(gather())
