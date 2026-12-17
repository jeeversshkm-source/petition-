import hashlib
from pathlib import Path
import re

from deep_translator import GoogleTranslator
import edge_tts

VOICE_MAP = {
    "English": "en-IN-NeerjaNeural",
    "Tamil": "ta-IN-PallaviNeural",
    "Hindi": "hi-IN-SwaraNeural",
    "Telugu": "te-IN-ShrutiNeural",
}

LANG_CODE_MAP = {
    "English": "en",
    "Tamil": "ta",
    "Hindi": "hi",
    "Telugu": "te",
}


def clean_for_speech(text: str) -> str:
    """Normalize whitespace and punctuation so TTS reads naturally."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    return cleaned


def transcribe_to_english(raw_text: str, language: str) -> str:
    """Produce a verbatim English transcript of what the applicant wrote."""
    cleaned = clean_for_speech(raw_text)
    if not cleaned:
        return ""
    if language == "English":
        return cleaned

    src = LANG_CODE_MAP.get(language, "auto")
    try:
        translated = GoogleTranslator(source=src, target="en").translate(cleaned)
        if translated and translated.strip():
            return translated.strip()
    except Exception:
        pass
    return cleaned


async def synthesize_mp3(
    text: str,
    language: str,
    cache_dir: Path,
    rate: float = 1.0,
) -> Path:
    """Generate (or reuse cached) MP3 audio reading the exact text in the target language."""
    spoken = clean_for_speech(text)
    voice = VOICE_MAP.get(language, "en-IN-NeerjaNeural")
    pct = int(round((rate - 1.0) * 100))
    rate_str = f"{pct:+d}%"

    digest = hashlib.sha256(f"{voice}|{rate_str}|{spoken}".encode("utf-8")).hexdigest()[:16]
    out_path = cache_dir / f"{digest}.mp3"
    if out_path.exists() and out_path.stat().st_size > 0:
        return out_path

    communicate = edge_tts.Communicate(text=spoken, voice=voice, rate=rate_str)
    await communicate.save(str(out_path))
    return out_path
