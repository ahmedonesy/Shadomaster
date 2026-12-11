#!/usr/bin/env python3
"""
ShadowMaster Pro — Gemini Client + Resilient YouTube Extractor
"""

import os
import re
import json
import glob
import hashlib
import subprocess
from datetime import datetime

from google import genai
from google.genai import types

YOUTUBE_URL = os.environ.get("YOUTUBE_URL", "").strip()
MAX_SENTENCES = int(os.environ.get("MAX_SENTENCES", "25"))
TARGET_LEVEL = os.environ.get("TARGET_LEVEL", "B1-B2")
CATEGORY_NAME = os.environ.get("CATEGORY_NAME", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

DATA_FILE = "data/sentences.json"
AUDIO_DIR = "audio"
TMP_DIR = "tmp_yt"


def get_gemini_client() -> genai.Client:
    if GEMINI_API_KEY:
        return genai.Client(api_key=GEMINI_API_KEY)
    return genai.Client()


def try_extract_transcript_text(url: str, vid_id: str) -> str:
    os.makedirs(TMP_DIR, exist_ok=True)
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--skip-download",
        "--write-sub",
        "--write-auto-sub",
        "--sub-lang", "de,de-DE",
        "--sub-format", "vtt/srt/best",
        "-o", f"{TMP_DIR}/{vid_id}.%(ext)s",
        url,
    ]
    try:
        subprocess.run(cmd, check=True, timeout=60)
        subs = glob.glob(f"{TMP_DIR}/{vid_id}*.vtt") + glob.glob(f"{TMP_DIR}/{vid_id}*.srt")
        if not subs:
            return ""
        with open(subs[0], "r", encoding="utf-8", errors="ignore") as f:
            raw = f.read()
        raw = re.sub(r"<[^>]+>", "", raw)
        lines = []
        for l in raw.splitlines():
            s = l.strip()
            if (
                not s
                or s.isdigit()
                or "-->" in s
                or s.startswith("WEBVTT")
                or s.startswith("Kind:")
                or s.startswith("Language:")
            ):
                continue
            s = re.sub(r"\[.*?\]", "", s).strip()
            if s and (not lines or lines[-1] != s):
                lines.append(s)
        return " ".join(lines)[:12000]
    except Exception as exc:
        print(f"⚠️ YouTube subtitle fetch skipped ({exc}); using Gemini directly.")
        return ""


def generate_sentences_with_gemini(client: genai.Client, url: str, vid_id: str, transcript: str):
    cat = CATEGORY_NAME or f"YouTube {vid_id}"
    context_block = (
        f"النص المستخرج من الفيديو:\n{transcript}"
        if transcript
        else (
            f"رابط الفيديو: {url} (لم يتوفر نص مباشر بسبب حظر السيرفر، "
            f"ولّد جمل تدريب ألمانية طبيعية مناسبة لموضوع الرابط ومستوى {TARGET_LEVEL})."
        )
    )

    prompt = f"""أنت مدرّب لغة ألمانية لمستوى {TARGET_LEVEL}.
أنشئ {MAX_SENTENCES} جملة ألمانية طبيعية ومفيدة لتدريب الـ Shadowing والتحدث (تشمل روابط مثل weil, obwohl, trotzdem, deswegen وأفعالاً مع حروف جر وتعابير يومية).

{context_block}

أعد النتيجة بصيغة JSON Array فقط بدون أي نص إضافي بهذا الشكل:
[
  {{
    "de": "الجملة الألمانية",
    "ar": "الترجمة العربية الدقيقة",
    "note": "ملاحظة قواعدية أو نطق قصيرة بالعربي",
    "category": "{cat}"
  }}
]
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.4,
        ),
    )
    items = json.loads(response.text)
    if not isinstance(items, list):
        raise ValueError("Gemini did not return a JSON list.")
    return items[:MAX_SENTENCES]


def main():
    if not YOUTUBE_URL:
        raise SystemExit("❌ YOUTUBE_URL is required.")
    if not GEMINI_API_KEY and not os.environ.get("GOOGLE_API_KEY"):
        raise SystemExit("❌ GEMINI_API_KEY is missing in GitHub Secrets.")

    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)

    vid_match = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{6,})", YOUTUBE_URL)
    vid_id = vid_match.group(1) if vid_match else hashlib.md5(YOUTUBE_URL.encode()).hexdigest()[:8]

    client = get_gemini_client()
    transcript = try_extract_transcript_text(YOUTUBE_URL, vid_id)
    selected = generate_sentences_with_gemini(client, YOUTUBE_URL, vid_id, transcript)

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            existing = json.load(f)
    else:
        existing = []

    existing_ids = {item.get("id") for item in existing}
    added = 0

    for idx, item in enumerate(selected, 1):
        de_text = str(item.get("de", "")).strip()
        if not de_text:
            continue
        item_id = f"{vid_id}_{idx:03d}"
        if item_id in existing_ids:
            continue
        existing.append({
            "id": item_id,
            "de": de_text,
            "ar": str(item.get("ar", "")).strip(),
            "note": str(item.get("note", "")).strip(),
            "category": str(item.get("category") or CATEGORY_NAME or f"YouTube {vid_id}")[:32],
            "sourceUrl": YOUTUBE_URL,
            "addedAt": datetime.utcnow().strftime("%Y-%m-%d"),
        })
        added += 1

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)

    print(f"✅ Done! Added {added} sentences via Gemini client to {DATA_FILE}.")


if __name__ == "__main__":
    main()
