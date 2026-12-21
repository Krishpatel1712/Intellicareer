"""Audio Transcription Service (OpenAI Whisper API or local whisper package)."""

from __future__ import annotations

from pathlib import Path
import tempfile

from django.conf import settings
import httpx

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".mp4"}
MAX_AUDIO_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB


def validate_audio_upload(filename: str, size_bytes: int) -> tuple[bool, str]:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        return False, f"Unsupported audio format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_AUDIO_EXTENSIONS))}."
    if size_bytes <= 0:
        return False, "Uploaded audio file is empty."
    if size_bytes > MAX_AUDIO_SIZE_BYTES:
        return False, "Audio file exceeds the 15 MB upload limit."
    return True, "OK"


def transcribe_audio_with_whisper(audio_bytes: bytes, filename: str) -> tuple[str, str]:
    """Transcribe validated audio using OpenAI Whisper API or local whisper when installed."""
    ok, err = validate_audio_upload(filename, len(audio_bytes or b""))
    if not ok:
        return "", err

    openai_key = getattr(settings, "OPENAI_API_KEY", "")
    if openai_key:
        try:
            r = httpx.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {openai_key}"},
                data={"model": "whisper-1"},
                files={"file": (filename, audio_bytes)},
                timeout=35.0,
            )
            if r.status_code == 200:
                return r.json().get("text", "").strip(), "OpenAI Whisper API"
            return "", f"OpenAI Whisper API error ({r.status_code})"
        except Exception as exc:
            return "", f"OpenAI Whisper API request failed ({exc})"

    try:
        import whisper

        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix or ".webm", delete=True) as tmp:
            tmp.write(audio_bytes)
            tmp.flush()
            model = whisper.load_model("base")
            result = model.transcribe(tmp.name)
            return result.get("text", "").strip(), "Local Whisper (base)"
    except Exception:
        return "", "Whisper unavailable (install openai-whisper or set OPENAI_API_KEY to transcribe audio)"
