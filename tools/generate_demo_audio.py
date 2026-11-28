from __future__ import annotations

import io
import json
import sys
import time
import wave
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from llm.client import AIStudioError, DEFAULT_BASE_URL, get_api_key


DIALOGUE = [
    ("manager", "Добрый день! Компания СкайНет, меня зовут Алина. Как я могу к вам обращаться?"),
    ("visitor", "Сергей. Хотим провести интернет на дачу, но живём там в основном по выходным."),
    ("manager", "Подскажите адрес: название садоводства, улицу и номер участка."),
    ("visitor", "Садоводство Кукуево, Полевая улица, участок восемьдесят."),
    ("manager", "Сколько человек будет пользоваться интернетом и для каких задач?"),
    ("visitor", "Трое. Я работаю по видеосвязи, дети смотрят фильмы. Зимой почти не приезжаем."),
    ("manager", "Тогда подойдёт домашний тариф и сезонный абонемент на девяносто дней."),
    ("visitor", "А сколько всё будет стоить вместе с подключением и роутером?"),
    ("manager", "Около восьми тысяч сразу, а дальше будете платить по тарифу."),
    ("visitor", "Восемь тысяч дорого. Что именно входит в эту сумму?"),
    ("manager", "Точную разбивку сейчас не скажу. Вам виднее, оформлять или нет."),
    ("visitor", "Тогда я подумаю. Телефон пока оставлять не буду. До свидания."),
]

VOICES = {"manager": "Nec_24000", "visitor": "Bys_24000"}


def synthesize(text: str, voice: str) -> bytes:
    response = requests.post(
        f"{DEFAULT_BASE_URL}/audio/speech",
        headers={
            "Authorization": f"Bearer {get_api_key()}",
            "Content-Type": "application/json",
        },
        json={
            "model": "SaluteSpeech-Synthesis",
            "input": text,
            "voice": voice,
            "response_format": "wav",
        },
        timeout=180,
    )
    if not response.ok:
        raise AIStudioError(
            f"Синтез речи вернул HTTP {response.status_code}: {response.text[:500]}"
        )
    return response.content


def main() -> None:
    output_dir = ROOT / "demo"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "demo_consultation.wav"
    source_path = output_dir / "demo_consultation_source.json"

    chunks: list[bytes] = []
    params: tuple[int, int, int] | None = None
    for index, (speaker, text) in enumerate(DIALOGUE, start=1):
        print(f"[{index}/{len(DIALOGUE)}] {speaker}", flush=True)
        audio = synthesize(text, VOICES[speaker])
        with wave.open(io.BytesIO(audio), "rb") as reader:
            current = (reader.getnchannels(), reader.getsampwidth(), reader.getframerate())
            if params is None:
                params = current
            elif current != params:
                raise AIStudioError("Голоса вернули WAV с разными параметрами.")
            chunks.append(reader.readframes(reader.getnframes()))
        time.sleep(0.15)

    assert params is not None
    channels, sample_width, sample_rate = params
    silence = b"\x00" * int(0.28 * sample_rate) * sample_width * channels
    with wave.open(str(output_path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(sample_width)
        writer.setframerate(sample_rate)
        for chunk in chunks:
            writer.writeframes(chunk)
            writer.writeframes(silence)

    source = {
        "title": "Демонстрационная консультация",
        "note": "Синтетические голоса и вымышленный разговор для проверки MVP.",
        "turns": [
            {"idx": idx, "speaker": speaker, "text": text}
            for idx, (speaker, text) in enumerate(DIALOGUE)
        ],
    }
    source_path.write_text(
        json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved: {output_path}")


if __name__ == "__main__":
    main()
