# -*- coding: utf-8 -*-
"""Синтезирует запись смены по таймлайну, чтобы аудиоконвейер было на чём писать.

Настоящих mp3 из вагончика у нас пока нет, а конвейер нарезки и разделения
голосов писать надо сейчас. Этот скрипт берёт таймлайн смены из
data/ground_truth_audio и собирает wav: гул генератора фоном, шумовые события,
тишина и реплики — каждый говорящий своим «голосом».

Голоса не речь: это гармонический тон со своим основным тоном и своей
спектральной огибающей, модулированный слоговым ритмом. Слов там нет, но для
проверки нарезки по тишине и кластеризации по голосам этого достаточно: у
каждого говорящего свой устойчивый спектр, ровно то, за что цепляется
диаризация. Распознавание на таком файле вернёт мусор — и это нормально,
распознавание проверяем на настоящих mp3.

Полная смена — 12 часов, это 1.4 ГБ wav, поэтому по умолчанию собирается
сжатый вариант: все разговоры целиком, а тишина между ними укорочена.

Примеры:
    python tools/make_fake_recording.py --shift kukuevo-2026-06-08
    python tools/make_fake_recording.py --shift kukuevo-2026-06-08 --mode full
"""

import argparse
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SR = 16000
GAP_COMPACT = 45.0        # сколько тишины оставляем между разговорами в сжатом варианте
PAD = 8.0                 # запас тишины вокруг разговора


# --------------------------------------------------------------------------- #
# Голоса
# --------------------------------------------------------------------------- #

def voice_profile(seed):
    """Устойчивый «голос»: основной тон и спектральная окраска."""
    rng = np.random.default_rng(seed)
    return {
        "f0": float(rng.uniform(95, 230)),
        "envelope": rng.uniform(0.2, 1.0, size=24),
        "breath": float(rng.uniform(0.05, 0.25)),
        "rate": float(rng.uniform(3.2, 5.2)),
    }


def shape_spectrum(sig, envelope):
    """Накладывает спектральную огибающую: 24 полосы по логарифму частоты."""
    spec = np.fft.rfft(sig)
    freqs = np.fft.rfftfreq(len(sig), 1.0 / SR)
    edges = np.logspace(np.log10(80), np.log10(SR / 2), len(envelope) + 1)
    gain = np.ones_like(freqs)
    for i in range(len(envelope)):
        band = (freqs >= edges[i]) & (freqs < edges[i + 1])
        gain[band] = envelope[i]
    return np.fft.irfft(spec * gain, n=len(sig))


def synth_voice(profile, dur, rng):
    """Кусок «речи»: гармоники плюс дыхание, с слоговой модуляцией."""
    n = max(int(dur * SR), 1)
    t = np.arange(n) / SR
    f0 = profile["f0"] * (1.0 + 0.03 * np.sin(2 * np.pi * 0.7 * t + rng.random() * 6))
    phase = 2 * np.pi * np.cumsum(f0) / SR
    sig = np.zeros(n)
    for k in range(1, 16):
        sig += np.sin(k * phase + rng.random() * 6) / k
    sig += profile["breath"] * rng.standard_normal(n)
    sig = shape_spectrum(sig, profile["envelope"])
    # слоги: речь не ровная, она пульсирует
    syl = 0.55 + 0.45 * np.sin(2 * np.pi * profile["rate"] * t + rng.random() * 6)
    fade = np.minimum(1.0, np.minimum(t, dur - t) / 0.05)
    sig *= syl * np.clip(fade, 0, 1)
    peak = np.max(np.abs(sig)) or 1.0
    return (sig / peak * 0.5).astype(np.float32)


# --------------------------------------------------------------------------- #
# Шум
# --------------------------------------------------------------------------- #

NOISE_SPEC = {
    "generator": {"kind": "hum", "f": 50.0, "level": 0.035},
    "rain_on_roof": {"kind": "hiss", "level": 0.06, "hp": 2000},
    "road": {"kind": "rumble", "level": 0.10},
    "dog": {"kind": "bark", "level": 0.16},
    "kids": {"kind": "hiss", "level": 0.05, "hp": 800},
    "radio": {"kind": "voiceish", "level": 0.09},
    "wind": {"kind": "rumble", "level": 0.07},
    "chainsaw": {"kind": "hum", "f": 180.0, "level": 0.09},
    "cow": {"kind": "bark", "level": 0.10},
}


def synth_noise(label, dur, rng):
    spec = NOISE_SPEC.get(label, {"kind": "hiss", "level": 0.04})
    n = max(int(dur * SR), 1)
    t = np.arange(n) / SR
    if spec["kind"] == "hum":
        sig = np.zeros(n)
        for k in (1, 2, 3, 5):
            sig += np.sin(2 * np.pi * spec["f"] * k * t) / k
        sig += 0.2 * rng.standard_normal(n)
    elif spec["kind"] == "hiss":
        sig = rng.standard_normal(n)
        sig = np.cumsum(sig) / 50.0
        sig = sig - np.convolve(sig, np.ones(64) / 64, mode="same")
    elif spec["kind"] == "rumble":
        sig = np.cumsum(rng.standard_normal(n)) / 200.0
    elif spec["kind"] == "bark":
        sig = np.zeros(n)
        for _ in range(max(int(dur / 1.5), 1)):
            at = rng.integers(0, max(n - SR // 2, 1))
            burst = rng.standard_normal(SR // 4) * np.exp(-np.arange(SR // 4) / (SR / 20))
            sig[at:at + len(burst)] += burst
    else:   # радио: похоже на речь, и это ловушка для нарезки
        sig = synth_voice(voice_profile(999), dur, rng).astype(np.float64)
    peak = np.max(np.abs(sig)) or 1.0
    return (sig / peak * spec["level"]).astype(np.float32)


# --------------------------------------------------------------------------- #
# Сборка
# --------------------------------------------------------------------------- #

def speaker_seed(shift_id, speaker, visit_id):
    """Менеджер один на всю смену, посетители у каждого визита свои."""
    if speaker == "manager":
        return abs(hash(("manager", shift_id))) % 10_000_019
    return abs(hash((speaker, visit_id))) % 10_000_019


def build(shift_id, mode, out_path):
    timeline = json.loads((ROOT / "data" / "ground_truth_audio" /
                           (shift_id + ".json")).read_text(encoding="utf-8"))
    shift = json.loads((ROOT / "data" / "shifts" /
                        (shift_id + ".json")).read_text(encoding="utf-8"))
    turns_by_visit = {v["visit_id"]: v for v in shift["visits"]}
    rng = np.random.default_rng(abs(hash(shift_id)) % 2**31)

    # В сжатом режиме сдвигаем время: тишина между разговорами укорачивается
    keep = [s for s in timeline["segments"] if s["kind"] != "silence"]
    keep.sort(key=lambda s: s["t_start"])

    plan, offset, prev_end, mapping = [], 0.0, None, []
    for seg in keep:
        if mode == "compact" and seg["kind"] in ("noise", "silence") and \
                seg["kind"] == "noise" and rng.random() < 0.6:
            continue                     # часть шума выкидываем, иначе файл огромный
        t0 = seg["t_start"]
        if mode == "compact":
            if prev_end is None:
                offset = t0 - PAD
            elif t0 - prev_end > GAP_COMPACT:
                offset += (t0 - prev_end) - GAP_COMPACT
        new_t0 = t0 - offset
        new_t1 = seg["t_end"] - offset
        plan.append((seg, new_t0))
        mapping.append({"kind": seg["kind"], "label": seg["label"],
                        "visit_id": seg.get("visit_id"),
                        "orig_t_start": seg["t_start"], "orig_t_end": seg["t_end"],
                        "t_start": round(new_t0, 2), "t_end": round(new_t1, 2)})
        prev_end = seg["t_end"]

    total = (max(m["t_end"] for m in mapping) + PAD) if mapping else 60.0
    audio = np.zeros(int(total * SR) + SR, dtype=np.float32)

    def mix(signal, at):
        i = int(at * SR)
        j = min(i + len(signal), len(audio))
        if i < len(audio):
            audio[i:j] += signal[:j - i]

    # фон на всю длину
    for bg in timeline["background"]:
        mix(synth_noise(bg["label"], total, rng), 0.0)

    profiles = {}
    for seg, at in plan:
        if seg["kind"] == "visit":
            visit = turns_by_visit[seg["visit_id"]]
            base = visit["t_start"]
            for turn in visit["turns"]:
                seed = speaker_seed(shift_id, turn["speaker"], seg["visit_id"])
                prof = profiles.setdefault(seed, voice_profile(seed))
                dur = turn["t_end"] - turn["t_start"]
                mix(synth_voice(prof, dur, rng), at + (turn["t_start"] - base))
        elif seg["kind"] in ("manager_phone", "staff_talk"):
            seed = speaker_seed(shift_id, "manager", "x")
            prof = profiles.setdefault(seed, voice_profile(seed))
            mix(synth_voice(prof, min(seg["t_end"] - seg["t_start"], 40.0), rng), at)
            if seg["kind"] == "staff_talk":
                seed2 = speaker_seed(shift_id, "colleague", "x")
                prof2 = profiles.setdefault(seed2, voice_profile(seed2))
                mix(synth_voice(prof2, 6.0, rng), at + 8.0)
        else:
            mix(synth_noise(seg["label"], seg["t_end"] - seg["t_start"], rng), at)

    peak = float(np.max(np.abs(audio))) or 1.0
    audio = (audio / peak * 0.85)

    import soundfile as sf
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio, SR)
    meta_path = out_path.with_suffix(".map.json")
    meta_path.write_text(json.dumps({
        "shift_id": shift_id, "mode": mode, "sample_rate": SR,
        "duration_s": round(len(audio) / SR, 2),
        "segments": mapping,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    speech = sum(m["t_end"] - m["t_start"] for m in mapping if m["kind"] == "visit")
    print("{p}: {d:.0f} с, разговоров {s:.0f} с, сегментов {n}".format(
        p=out_path, d=len(audio) / SR, s=speech, n=len(mapping)))
    print("карта сегментов:", meta_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shift", required=True)
    ap.add_argument("--mode", choices=["compact", "full"], default="compact")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = Path(args.out) if args.out else ROOT / "audio" / "fake" / (args.shift + ".wav")
    build(args.shift, args.mode, out)


if __name__ == "__main__":
    main()
