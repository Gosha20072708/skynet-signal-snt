# -*- coding: utf-8 -*-
"""Делает из чистых расшифровок то, что реально выходит из распознавания речи.

Зачем. На демо агент получит текст не от человека, а от faster-whisper, который
работает по записи из вагончика с генератором, дождём по крыше и бабушкой,
говорящей в сторону. Если агент обучен на чистом тексте, на реальной записи
он развалится, и это увидят первыми на защите.

Что портим:
  - числа словами и наоборот: «1000 рублей» ↔ «тысячу рублей»
  - путаница похожих слов, главная из них «абонемент» → «абонент»
  - потерянные короткие слова, слипшиеся повторы, вставки «э-э», «ну»
  - ё → е, частично сбитая пунктуация, нижний регистр у имён
  - «[неразборчиво]» вместо хвоста реплики
  - перепутанные говорящие: диаризация иногда склеивает два голоса
  - ложные визиты: конвейер принял за консультацию радио, разговор сотрудников
    или звонок менеджера в офис

Индексы реплик внутри настоящих визитов НЕ меняются: разметка из
data/ground_truth остаётся валидной и для этого варианта.

Запуск: python tools/make_asr_variant.py
"""

import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pools_smalltalk as st   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "shifts"
DST = ROOT / "data" / "shifts_asr"
AUDIO_GT = ROOT / "data" / "ground_truth_audio"
SEED = 7772026

# Что распознаватель слышит вместо нужного слова. Проверено по смыслу:
# каждая подмена меняет вывод агента, если он читает текст буквально.
CONFUSIONS = [
    ("абонемент", "абонент"),
    ("абонементу", "абоненту"),
    ("SkyNet", "скайнет"),
    ("SkyNet", "скай нет"),
    ("Кантри", "кантри"),
    ("Кантри", "кантору"),
    ("терминал", "терминал"),
    ("оптика", "оптику"),
    ("участок", "участке"),
    ("лицевой", "лицевой"),
    ("Выборгский", "выборгский"),
    ("роутер", "рутер"),
    ("роутер", "ротор"),
    ("мегабит", "мегабайт"),
    ("заявка", "завка"),
    ("обращение", "обращенье"),
    ("монтаж", "монтаж"),
    ("подключение", "подключенье"),
]

NUM_TO_WORD = {
    "1000": "тысячу", "3000": "три тысячи", "5000": "пять тысяч",
    "1600": "тысяча шестьсот", "1500": "тысяча пятьсот", "1400": "тысяча четыреста",
    "2800": "две тысячи восемьсот", "3800": "три тысячи восемьсот",
    "2100": "две тысячи сто", "2000": "две тысячи", "1900": "тысяча девятьсот",
    "4800": "четыре тысячи восемьсот", "9000": "девять тысяч",
    "250": "двести пятьдесят", "600": "шестьсот", "100": "сто",
    "3500": "три с половиной тысячи", "4500": "четыре с половиной",
    "90": "девяносто", "180": "сто восемьдесят", "365": "триста шестьдесят пять",
}

FILLERS = ["э-э", "ну", "это", "как бы", "в общем", "значит"]

# Чем бывает заполнен ложный визит
RADIO_TEXT = [
    "и далее прогноз погоды на завтра по области местами дожди температура плюс",
    "а теперь реклама магазин строитель на тридцать седьмом километре всё для дачи",
    "в студии у нас гость который расскажет о том как правильно хранить урожай",
    "передаём сигналы точного времени",
    "слушайте нас на частоте сто два и две",
]


def garble(rng, text, hard=False):
    """Портит одну реплику так, как это делает распознавание речи."""
    out = text
    # длинные числа раньше коротких и только целым словом, иначе из «1600»
    # получается «1шестьсот»
    for num in sorted(NUM_TO_WORD, key=len, reverse=True):
        if rng.random() < 0.45:
            out = re.sub(r"(?<!\d)" + num + r"(?!\d)", NUM_TO_WORD[num], out, count=1)
    for src, dst in CONFUSIONS:
        if src in out and rng.random() < (0.65 if hard else 0.45):
            out = out.replace(src, dst, 1)

    words = out.split()
    kept = []
    for w in words:
        # короткие служебные слова теряются чаще всего
        # цифры не теряем: на них держится сверка с каталогом
        if len(w) <= 3 and not any(ch.isdigit() for ch in w)                 and rng.random() < (0.12 if hard else 0.06):
            continue
        kept.append(w)
        if rng.random() < 0.02:
            kept.append(w.lower())          # слипшийся повтор
        if rng.random() < 0.02:
            kept.append(rng.choice(FILLERS))
    out = " ".join(kept)

    out = out.replace("ё", "е").replace("Ё", "Е")
    if out and rng.random() < 0.25:
        out = out[0].lower() + out[1:]   # распознаватель не всегда ставит заглавную
    if rng.random() < 0.35:
        out = out.replace(",", "").replace(" —", "")
    if rng.random() < 0.2:
        out = out.replace("?", "").replace("!", ".")
    # Короткую реплику вроде «Угу.» выбрасывание слов может съесть целиком.
    # Пустых реплик в расшифровке не бывает: распознаватель отдаёт хоть что-то.
    if not out.strip():
        out = "[неразборчиво]"
    if rng.random() < (0.05 if hard else 0.03) and len(out) > 40:
        cut = rng.randrange(len(out) // 2, len(out))
        out = out[:cut].rstrip() + " [неразборчиво]"
    return out


def ghost_visit(rng, shift_id, manager, n):
    """Ложный визит: запись есть, консультации нет."""
    kind = rng.choice(["radio", "staff_talk", "manager_phone"])
    if kind == "radio":
        lines = [("visitor", garble(rng, rng.choice(RADIO_TEXT), hard=True))
                 for _ in range(rng.randint(2, 4))]
    elif kind == "staff_talk":
        a, b = st.STAFF_TALK[rng.randrange(len(st.STAFF_TALK))]
        lines = [("manager", garble(rng, a, hard=True)),
                 ("visitor", garble(rng, b, hard=True))]
    else:
        text = st.MANAGER_ALONE[rng.randrange(len(st.MANAGER_ALONE))].format(m=manager)
        lines = [("manager", garble(rng, text, hard=True))]

    return {
        "visit_id": "{s}-x{n:02d}".format(s=shift_id, n=n),
        "shift_id": shift_id,
        "manager": manager,
        "started_at": "--:--",
        "speakers": sorted({w for w, _ in lines}),
        "turns": [{"idx": i, "speaker": w, "text": t} for i, (w, t) in enumerate(lines)],
    }, kind


def main():
    rng = random.Random(SEED)
    DST.mkdir(parents=True, exist_ok=True)
    total_turns = changed = ghosts = swapped_total = 0

    for path in sorted(SRC.glob("*.json")):
        shift = json.loads(path.read_text(encoding="utf-8"))
        log = {"shift_id": shift["shift_id"], "swapped_speakers": {},
               "unclear": {}, "ghost_visits": []}

        for visit in shift["visits"]:
            swapped, unclear = [], []
            for turn in visit["turns"]:
                before = turn["text"]
                turn["text"] = garble(rng, before)
                total_turns += 1
                if turn["text"] != before:
                    changed += 1
                if "[неразборчиво]" in turn["text"]:
                    unclear.append(turn["idx"])
                # диаризация иногда отдаёт реплику не тому голосу
                if rng.random() < 0.04:
                    others = [s for s in visit["speakers"] if s != turn["speaker"]]
                    if others:
                        turn["speaker"] = rng.choice(others)
                        swapped.append(turn["idx"])
            if swapped:
                log["swapped_speakers"][visit["visit_id"]] = swapped
                swapped_total += len(swapped)
            if unclear:
                log["unclear"][visit["visit_id"]] = unclear

        # ложные визиты подмешиваем в общий поток
        for n in range(rng.randint(0, 2)):
            gv, kind = ghost_visit(rng, shift["shift_id"], shift["manager"], n + 1)
            shift["visits"].append(gv)
            log["ghost_visits"].append({"visit_id": gv["visit_id"], "what": kind,
                                        "expected_outcome": "not_a_visit"})
            ghosts += 1

        shift["source"] = "asr"
        shift["note"] = ("расшифровка с ошибками распознавания; индексы реплик "
                         "в настоящих визитах совпадают с data/shifts")
        (DST / path.name).write_text(
            json.dumps(shift, ensure_ascii=False, indent=2), encoding="utf-8")
        (AUDIO_GT / (path.stem + ".asr.json")).write_text(
            json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")

    print("реплик испорчено: {c} из {t} ({p:.0f}%)".format(
        c=changed, t=total_turns, p=changed / total_turns * 100))
    print("перепутанных говорящих:", swapped_total)
    print("ложных визитов:", ghosts)
    print("результат:", DST.relative_to(ROOT))


if __name__ == "__main__":
    main()
