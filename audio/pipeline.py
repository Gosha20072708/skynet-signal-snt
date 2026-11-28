# -*- coding: utf-8 -*-
"""Из записи смены — в поток визитов с репликами и говорящими.

Вход: один файл за смену (mp3 или wav), 12 часов, из которых разговоры —
примерно два процента. Остальное: гул генератора, дождь по крыше, собака,
радио в вагончике, тишина.

Выход: тот же JSON, что лежит в data/shifts, — агент не узнаёт, пришёл текст
из аудио или был написан заранее.

Четыре шага, в этом порядке:

1. Отрезать тишину и шум. Порог не фиксированный, а от уровня фона в этом
   конкретном файле: генератор в каждом вагончике гудит по-своему.
2. Собрать подряд идущие куски речи в разговоры. По одной тишине это не
   делается: пауза внутри визита доходит до минуты (менеджер ищет в базе),
   а следующий человек из очереди заходит через двадцать секунд. Границу даёт
   смена голоса, тишина — только подсказка.
3. Разделить голоса. Фокус, который делает задачу решаемой: менеджер — это
   единственный голос, который звучит весь день. Его не надо размечать заранее,
   он находится сам как кластер, присутствующий в большинстве разговоров.
   Посетитель в каждом разговоре свой, и ему достаточно быть «не менеджером».
4. Распознать слова в каждом куске и собрать реплики.

Запуск:
    python audio/pipeline.py --audio audio/fake/kukuevo-2026-06-08.wav \\
        --shift-id kukuevo-2026-06-08 --out out/asr/kukuevo-2026-06-08.json

Без faster-whisper шаги 1-3 всё равно работают: получится разбивка на визиты
и говорящих с пустым текстом. Это удобно для отладки нарезки.
"""

import argparse
import json
from pathlib import Path

import numpy as np

SR = 16000

# --- нарезка речи ---------------------------------------------------------- #
FRAME = 0.025           # окно анализа
HOP = 0.010
MIN_SPEECH = 0.35       # куски короче считаем щелчком, а не речью
MAX_GAP_IN_SPEECH = 0.35
NOISE_PERCENTILE = 30   # уровень фона берём как 30-й процентиль громкости
SNR_DB = 10.0           # насколько речь должна быть громче фона

# --- сборка разговоров ----------------------------------------------------- #
HARD_GAP = 120.0        # больше двух минут тишины — точно другой разговор
SOFT_GAP = 15.0         # после такой паузы новый голос означает нового человека
MIN_VISIT_SPEECH = 10.0  # разговор короче считаем не консультацией
MIN_VISIT_TURNS = 3


# --------------------------------------------------------------------------- #
# 1. Загрузка и отрезание тишины
# --------------------------------------------------------------------------- #

def load_audio(path):
    """Читает mp3 или wav, приводит к моно 16 кГц."""
    import soundfile as sf
    data, sr = sf.read(str(path), always_2d=True)
    mono = data.mean(axis=1).astype(np.float32)
    if sr != SR:
        import librosa
        mono = librosa.resample(mono, orig_sr=sr, target_sr=SR)
    return mono


def frame_energy(x):
    n = int(FRAME * SR)
    hop = int(HOP * SR)
    if len(x) < n:
        return np.zeros(1)
    count = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(count)[:, None]
    frames = x[idx]
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    return 20 * np.log10(rms)


def speech_regions(x):
    """Куски, где громкость стабильно выше уровня фона."""
    db = frame_energy(x)
    floor = np.percentile(db, NOISE_PERCENTILE)
    on = floor + SNR_DB
    off = floor + SNR_DB * 0.6        # гистерезис: выключаем позже, чем включаем

    regions, active, start = [], False, 0
    for i, v in enumerate(db):
        if not active and v > on:
            active, start = True, i
        elif active and v < off:
            active = False
            regions.append((start * HOP, i * HOP))
    if active:
        regions.append((start * HOP, len(db) * HOP))

    # склеиваем дыхательные паузы
    merged = []
    for t0, t1 in regions:
        if merged and t0 - merged[-1][1] < MAX_GAP_IN_SPEECH:
            merged[-1] = (merged[-1][0], t1)
        else:
            merged.append((t0, t1))
    return [(round(a, 2), round(b, 2)) for a, b in merged if b - a >= MIN_SPEECH]


# --------------------------------------------------------------------------- #
# 2-3. Голоса
# --------------------------------------------------------------------------- #

def embed(x, regions):
    """Признаки голоса: усреднённый спектральный портрет куска."""
    import librosa
    out = []
    for t0, t1 in regions:
        seg = x[int(t0 * SR):int(t1 * SR)]
        mfcc = librosa.feature.mfcc(y=seg, sr=SR, n_mfcc=20)
        vec = np.concatenate([mfcc.mean(axis=1), mfcc.std(axis=1)])
        out.append(vec)
    arr = np.array(out)
    if len(arr) == 0:
        return arr
    arr = (arr - arr.mean(axis=0)) / (arr.std(axis=0) + 1e-9)
    return arr


def cluster_voices(vectors, threshold=0.45):
    """Склеивает куски, похожие по спектральному портрету, в один голос.

    Порог подобран по синтетической записи: ниже него голос одного человека
    рассыпается на несколько кластеров, выше — склеиваются разные люди.
    На настоящих mp3 его придётся проверить заново, и для этого есть
    eval/run_eval_audio.py.
    """
    from sklearn.cluster import AgglomerativeClustering
    if len(vectors) < 2:
        return np.zeros(len(vectors), dtype=int)
    model = AgglomerativeClustering(n_clusters=None, distance_threshold=threshold,
                                    linkage="average", metric="cosine")
    return model.fit_predict(vectors)


def find_manager(labels, regions, duration):
    """Менеджер — голос, который слышно весь день, а не в одном разговоре.

    Считаем, в скольких десятиминутных отрезках смены встречается каждый
    кластер. Посетитель попадает в один-два, менеджер — в большинство.
    """
    bins = {}
    talk = {}
    for lab, (t0, t1) in zip(labels, regions):
        bins.setdefault(lab, set()).add(int(t0 // 600))
        talk[lab] = talk.get(lab, 0.0) + (t1 - t0)
    best = max(bins, key=lambda k: (len(bins[k]), talk[k]))
    spread = {k: len(v) for k, v in bins.items()}
    return best, spread, talk


# --------------------------------------------------------------------------- #
# 2. Сборка разговоров
# --------------------------------------------------------------------------- #

def split_sessions(regions, labels, manager):
    """Группирует куски речи в разговоры.

    По одной тишине это не делается: пауза внутри визита доходит до минуты,
    пока менеджер ищет в базе, а следующий человек из очереди заходит через
    двадцать секунд. Поэтому визит опознаётся по голосу посетителя: пока
    звучит тот же не-менеджерский голос, это один и тот же разговор.

    Два прохода. Сначала режем по любой паузе длиннее SOFT_GAP. Потом
    склеиваем соседние куски, если в них один и тот же посетитель, или если
    в куске слышно только менеджера — он говорит сам с собой, пока заполняет
    бланк, и это середина визита, а не новый визит.
    """
    if not regions:
        return []

    blocks = [[0]]
    for i in range(1, len(regions)):
        if regions[i][0] - regions[i - 1][1] > SOFT_GAP:
            blocks.append([i])
        else:
            blocks[-1].append(i)

    def guests(block):
        return {labels[i] for i in block if labels[i] != manager}

    sessions = [blocks[0]]
    for block in blocks[1:]:
        gap = regions[block[0]][0] - regions[sessions[-1][-1]][1]
        here, there = guests(sessions[-1]), guests(block)
        if gap > HARD_GAP:
            sessions.append(block)
        elif there and here and (here & there):
            sessions[-1] = sessions[-1] + block       # тот же посетитель
        elif not there:
            sessions[-1] = sessions[-1] + block       # менеджер один: середина визита
        elif not here:
            sessions[-1] = sessions[-1] + block       # до этого был только менеджер
        else:
            sessions.append(block)                    # другой голос — другой человек
    return sessions


def role_map(session_labels, manager, talk_in_session):
    """Кто есть кто внутри разговора."""
    others = sorted((l for l in set(session_labels) if l != manager),
                    key=lambda l: -talk_in_session[l])
    roles = {manager: "manager"}
    for n, lab in enumerate(others):
        if n == 0:
            roles[lab] = "visitor"
        elif talk_in_session[lab] < 4.0:
            roles[lab] = "bystander"
        else:
            roles[lab] = "companion"
    return roles


# --------------------------------------------------------------------------- #
# 4. Распознавание
# --------------------------------------------------------------------------- #

class Recognizer:
    """faster-whisper, если установлен. Иначе отдаёт пустой текст."""

    def __init__(self, model_size="small", device="auto"):
        self.model = None
        try:
            from faster_whisper import WhisperModel
            self.model = WhisperModel(model_size, device=device, compute_type="int8")
        except Exception as exc:       # noqa: BLE001
            print("faster-whisper недоступен ({}): текст будет пустым".format(exc))

    def __call__(self, audio):
        if self.model is None:
            return ""
        segments, _ = self.model.transcribe(
            audio, language="ru", beam_size=5, vad_filter=False,
            condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments).strip()


# --------------------------------------------------------------------------- #
# Конвейер
# --------------------------------------------------------------------------- #

def run(audio_path, shift_id, out_path, model_size="small", no_asr=False):
    x = load_audio(audio_path)
    duration = len(x) / SR
    regions = speech_regions(x)
    speech_s = sum(b - a for a, b in regions)
    print("запись {d:.0f} с, речи найдено {s:.0f} с ({p:.1f}%), кусков {n}".format(
        d=duration, s=speech_s, p=speech_s / duration * 100, n=len(regions)))

    vectors = embed(x, regions)
    labels = cluster_voices(vectors)
    manager, spread, talk = find_manager(labels, regions, duration)
    print("голосов: {v}, менеджер — кластер {m} (слышен в {b} отрезках по 10 мин)".format(
        v=len(set(labels)), m=manager, b=spread[manager]))

    rec = None if no_asr else Recognizer(model_size)

    sessions = split_sessions(regions, labels, manager)
    visits, dropped = [], []
    for n, idxs in enumerate(sessions):
        s_regions = [regions[i] for i in idxs]
        s_labels = [labels[i] for i in idxs]
        total = sum(b - a for a, b in s_regions)
        in_session = {}
        for lab, (a, b) in zip(s_labels, s_regions):
            in_session[lab] = in_session.get(lab, 0.0) + (b - a)

        reason = None
        if manager not in s_labels:
            reason = "нет голоса менеджера"
        elif len(set(s_labels)) < 2:
            reason = "один голос: менеджер сам с собой или по телефону"
        elif total < MIN_VISIT_SPEECH or len(idxs) < MIN_VISIT_TURNS:
            reason = "слишком коротко для консультации"
        if reason:
            dropped.append({"t_start": s_regions[0][0], "t_end": s_regions[-1][1],
                            "speech_s": round(total, 1), "why": reason})
            continue

        roles = role_map(s_labels, manager, in_session)
        turns = []
        for i, ((t0, t1), lab) in enumerate(zip(s_regions, s_labels)):
            text = rec(x[int(t0 * SR):int(t1 * SR)]) if rec else ""
            turns.append({"idx": i, "speaker": roles[lab], "text": text,
                          "t_start": t0, "t_end": t1})
        visits.append({
            "visit_id": "{s}-a{n:02d}".format(s=shift_id, n=len(visits) + 1),
            "shift_id": shift_id,
            "manager": "",
            "started_at": "{h:02d}:{m:02d}".format(
                h=int(s_regions[0][0] // 3600), m=int((s_regions[0][0] % 3600) // 60)),
            "t_start": s_regions[0][0], "t_end": s_regions[-1][1],
            "speakers": sorted(set(roles[l] for l in s_labels)),
            "turns": turns,
        })

    result = {
        "shift_id": shift_id,
        "source": "audio",
        "recording": {"file": Path(audio_path).name, "duration_s": round(duration, 1)},
        "visits": visits,
        "rejected": dropped,
        "stats": {"regions": len(regions), "speech_s": round(speech_s, 1),
                  "voices": len(set(labels)), "visits": len(visits),
                  "rejected": len(dropped)},
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("разговоров собрано {v}, отброшено как не-консультации {d}".format(
        v=len(visits), d=len(dropped)))
    print("результат:", out_path)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--shift-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="small", help="размер модели faster-whisper")
    ap.add_argument("--no-asr", action="store_true", help="только нарезка и голоса")
    args = ap.parse_args()
    run(args.audio, args.shift_id, args.out, args.model, args.no_asr)


if __name__ == "__main__":
    main()
