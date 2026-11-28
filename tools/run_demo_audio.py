from __future__ import annotations

import json
import sys
import wave
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audio.transcribe import transcribe_audio, visit_from_transcription
from audio.structure import structure_transcription
from core.analyze_visit import analyze_visit
from llm.client import AIStudioClient


def main() -> None:
    audio_path = ROOT / "demo" / "demo_consultation.wav"
    with wave.open(str(audio_path), "rb") as reader:
        duration = reader.getnframes() / reader.getframerate()
    print(f"Audio: {duration:.1f}s, {audio_path.stat().st_size / 1024:.0f} KiB")

    transcription_path = ROOT / "demo" / "demo_consultation_transcription.json"
    if transcription_path.exists():
        transcription = json.loads(transcription_path.read_text(encoding="utf-8"))
        print("ASR: using saved transcription")
    else:
        transcription = transcribe_audio(audio_path)
        transcription_path.write_text(
            json.dumps(transcription, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    client = AIStudioClient()
    structured_turns = structure_transcription(transcription, client=client)
    visit = visit_from_transcription(
        transcription,
        filename=audio_path.name,
        shift_id="demo-audio",
        manager="Алина",
        visit_id="demo-audio-v01",
        structured_turns=structured_turns,
    )
    analysis = analyze_visit(visit, client=client)
    result = {"visit": visit.model_dump(), "analysis": analysis.model_dump()}
    analysis_path = ROOT / "demo" / "demo_consultation_analysis.json"
    analysis_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Transcript: {transcription.get('text', '')}")
    print(f"Outcome: {analysis.outcome.label}")
    print(f"Saved: {analysis_path}")


if __name__ == "__main__":
    main()
