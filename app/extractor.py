import base64
import json
from pathlib import Path
import subprocess
import urllib.error
import urllib.request

from pypdf import PdfReader

from app.triage import _load_env_key

OCR_SCRIPT_PATH = Path(__file__).resolve().parent / "win_ocr.ps1"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".log"}


def _try_openai_vision(image_path: Path) -> str:
    api_key = _load_env_key("OPENAI_API_KEY")
    if not api_key:
        return ""

    suffix = image_path.suffix.lower().lstrip(".")
    mime = f"image/{'jpeg' if suffix in {'jpg', 'jpeg'} else suffix}"
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")

    body = json.dumps(
        {
            "model": "gpt-4o-mini",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Transcribe all text from this government petition/letter image "
                                "accurately in its original language (English, Tamil, Hindi, or Telugu). "
                                "Return only the transcribed text."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime};base64,{b64}"},
                        },
                    ],
                }
            ],
            "temperature": 0.0,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return payload["choices"][0]["message"]["content"].strip()
    except (urllib.error.URLError, KeyError, ValueError, TimeoutError):
        return ""


def _run_windows_ocr(image_path: Path) -> str:
    if not OCR_SCRIPT_PATH.exists():
        return ""
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(OCR_SCRIPT_PATH),
                str(image_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
        )
        if proc.returncode == 0:
            return (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def extract_text_from_file(file_path: Path) -> tuple[str, str]:
    """Extract text from .txt, .pdf, or image uploads. Returns (text, method)."""
    ext = file_path.suffix.lower()

    if ext in TEXT_EXTENSIONS:
        raw = file_path.read_text(encoding="utf-8", errors="replace").strip()
        return raw, "Text File"

    if ext == ".pdf":
        try:
            reader = PdfReader(str(file_path))
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
            combined = "\n\n".join(p for p in pages if p).strip()
            return combined, "PDF Text Extraction"
        except Exception:
            return "", "PDF Text Extraction (Empty)"

    if ext in IMAGE_EXTENSIONS:
        vision_text = _try_openai_vision(file_path)
        if vision_text:
            return vision_text, "OpenAI Vision OCR"
        win_text = _run_windows_ocr(file_path)
        if win_text:
            return win_text, "Windows Built-in OCR"
        return "", "Image OCR (No text detected)"

    return "", "Unsupported File Format"
