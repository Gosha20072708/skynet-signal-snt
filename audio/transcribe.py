from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path

import requests

from core.models import Turn, Visit
from llm.client import AIStudioError, DEFAULT_BASE_URL, get_api_key


SUPPORTED_SUFFIXES = {
    ".flac",
    ".mp3",
    ".mp4",
    ".mpeg",
    ".mpga",
    ".m4a",
    ".ogg",
    ".wav",
    ".webm",
}


def transcribe_audio(
    path: str | Path,
    *,
    api_key: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
    timeout: int = 300,
) -> dict:
    audio_path = Path(path)
    if audio_path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise AIStudioError(f"Неподдерживаемый формат аудио: {audio_path.suffix}")
    if audio_path.stat().st_size > 100 * 1024 * 1024:
        raise AIStudioError("AI Studio принимает аудиофайлы размером не более 100 МБ.")

    content_type = mimetypes.guess_type(audio_path.name)[0] or "application/octet-stream"
    try:
        with audio_path.open("rb") as source:
            response = requests.post(
                f"{base_url.rstrip('/')}/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key or get_api_key()}"},
                data={
                    "model": "SaluteSpeech-Recognition",
                    "language": "ru",
                    "response_format": "verbose_json",
                    "timestamp_granularities[]": "segment",
                },
                files={"file": (audio_path.name, source, content_type)},
                timeout=timeout,
            )
    except requests.RequestException as exc:
        raise AIStudioError(
            "Не удалось подключиться к SaluteSpeech. Проверьте интернет и "
            "разрешён ли Python доступ к api.aistudio.giga.chat."
        ) from exc
    if not response.ok:
        raise AIStudioError(
            f"Распознавание вернуло HTTP {response.status_code}: {response.text[:1000]}"
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise AIStudioError("Распознавание вернуло ответ не в JSON.") from exc
    if not payload.get("text") and not payload.get("segments"):
        raise AIStudioError("В аудио не удалось распознать речь.")
    return payload


def visit_from_transcription(
    transcription: dict,
    *,
    filename: str,
    shift_id: str = "uploaded-audio",
    manager: str = "Не указан",
    visit_id: str | None = None,
    structured_turns: list[Turn] | None = None,
) -> Visit:
    if structured_turns:
        turns = structured_turns
    else:
        turns = []
    segments = transcription.get("segments") or []
    if not turns:
        for idx, segment in enumerate(segments):
            text = str(segment.get("text", "")).strip()
            if text:
                turns.append(
                    Turn(
                        idx=idx,
                        speaker="unknown",
                        text=text,
                        t_start=float(segment.get("start", 0)),
                    )
                )
    if not turns:
        turns = [
            Turn(
                idx=0,
                speaker="unknown",
                text=str(transcription.get("text", "")).strip(),
                t_start=0,
            )
        ]
    slug = Path(filename).stem.lower().replace(" ", "-")[:40]
    visit_id = visit_id or f"audio-{slug}-{uuid.uuid4().hex[:6]}"
    return Visit(
        visit_id=visit_id,
        shift_id=shift_id,
        manager=manager,
        turns=turns,
    )
