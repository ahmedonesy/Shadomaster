#!/usr/bin/env python3
"""
ShadowMaster Pro — YouTube Smart Extractor (Anti-Bot Edition)
"""

import os
import re
import json
import glob
import hashlib
import subprocess
from datetime import datetime

YOUTUBE_URL = os.environ.get("YOUTUBE_URL", "").strip()
MAX_SENTENCES = int(os.environ.get("MAX_SENTENCES", "40"))
TARGET_LEVEL = os.environ.get("TARGET_LEVEL", "B1-B2")
CATEGORY_NAME = os.environ.get("CATEGORY_NAME", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
YOUTUBE_COOKIES = os.environ.get("YOUTUBE_COOKIES", "").strip()

DATA_FILE = "data/sentences.json"
AUDIO_DIR = "audio"
TMP_DIR = "tmp_yt"
COOKIES_FILE = "tmp_yt/cookies.txt"


def get_ytdlp_base():
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--js-runtimes", "node",
        "--extractor-args", "youtube:player_client=android_vr,tv,ios",
    ]
    if YOUTUBE_COOKIES:
        os.makedirs(TMP_DIR, exist_ok=True)
        with open(COOKIES_FILE, "w", encoding="utf-8") as f:
            f.write(YOUTUBE_COOKIES)
        cmd.extend(["--cookies", COOKIES_FILE])
    return cmd


def run(cmd):
    print("▶", " ".join(cmd))
    subprocess.run(cmd, check=True)


def parse_timestamp(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(ts)


def parse_vtt_or_srt(path: str):
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        content = f.read()

    content = re.sub(r"<[^>]+>", "", content)
    blocks = re.split(r"\n\s*\n", content)
    cues = []
    time_re = re.compile(r"(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{2}:\d{2}[.,]\d{3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{3}|\d{2}:\d{2}[.,]\d{3})")

    for block in blocks:
        lines = [l.strip() for l in block.strip().splitlines() if l.strip()]
        if not lines:
            continue
        m = None
        text_lines = []
        for l in lines:
            if not m:
                tm = time_re.search(l)
                if tm:
                    m = tm
                    continue
            else:
                if not l.isdigit():
                    text_lines.append(l)
        if m and text_lines:
            start = parse_timestamp(m.group(1))
            end = parse_timestamp(m.group(2))
            text = re.sub(r"\s+", " ", " ".join(text_lines)).strip()
            text = re.sub(r"\[.*?\]", "", text).strip()
            if text and end > start:
                if cues and (text == cues[-1]["text"] or text in cues[-1]["text"]):
                    cues[-1]["end"] = max(cues[-1]["end"], end)
                else:
                    cues.append({"start": round(start, 2), "end": round(end, 2), "text": text})
    return cues


def merge_into_sentences(cues):
    sentences = []
    buf_text = []
    buf_start = None
    buf_end = None

    for c in cues:
        if buf_start is None:
            buf_start = c["start"]
        buf_text.append(c["text"])
        buf_end = c["end"]
        joined = re.sub(r"\s+", " ", " ".join(buf_text)).strip()
        duration = buf_end - buf_start
        words = joined.split()

        if (
            re.search(r"[.!?]$", joined)
            and len(words) >= 5
        ) or duration >= 6.5 or len(words) >= 18:
            sentences.append({
                "start": round(buf_start, 2),
                "end": round(buf_end, 2),
                "de": joined
            })
            buf_text = []
            buf_start = None
            buf_end = None

    if buf_text and buf_start is not None:
        sentences.append({
            "start": round(buf_start, 2),
            "end": round(buf_end, 2),
            "de": re.sub(r"\s+", " ", " ".join(buf_text)).strip()
        })
    return sentences


def select_with_gemini(sentences, video_title):
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=GEMINI_API_KEY)

    transcript_lines = "\n".join(
        f"[{s['start']}-{s['end']}] {s['de']}" for s in sentences[:450]
    )

    prompt = f"""أنت خبير تعليم لغة ألمانية (مستوى {TARGET_LEVEL}).
أمامك نص فيديو يوتيوب ألماني مع التوقيت بالثانية بعنوان: "{video_title}".

المطلوب بدقة:
1. اختر أهم {MAX_SENTENCES} جملة ألمانية مفيدة فعلاً للتدريب على التحدث والـ Shadowing (استبعد الحشو مثل ähm، التكرار، الأسماء العشوائية، أو الجمل غير المفيدة).
2. ركّز على الجمل التي تحتوي على: تعابير يومية طبيعية، روابط مهمة (weil, obwohl, deswegen, stattdessen, trotzdem)، أفعال مع حروف جر، أو تراكيب مطلوبة في المحادثة وامتحان Goethe B2.
3. أرجع لكل جملة التوقيت الدقيق (start و end بالثانية كما في النص، ويمكنك دمج سطرين متتاليين إذا اكتملت الجملة فيهما).
4. أضف ترجمة عربية طبيعية ودقيقة، وملاحظة قصيرة ومفيدة عن القواعد أو النطق أو التعبير (بالعربي مع المصطلح الألماني).
5. صغ حقل category باسم قصير وواضح.

أرجع النتيجة بصيغة JSON Array فقط بدون أي نص إضافي:
[
  {{
    "start": 12.4,
    "end": 16.8,
    "de": "الجملة الألمانية",
    "ar": "الترجمة العربية",
    "note": "ملاحظة قواعدية أو نطق مختصرة",
    "category": "{CATEGORY_NAME or video_title[:28]}"
  }}
]

النص:
{transcript_lines}
"""

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.3
        )
    )
    items = json.loads(response.text)
    return items[:MAX_SENTENCES]


def select_with_linguistic_scorer(sentences, video_title):
    connectors = [
        "weil", "obwohl", "deswegen", "trotzdem", "allerdings", "stattdessen",
        "während", "sobald", "falls", "damit", "sodass", "hingegen", "außerdem",
        "eigentlich", "mittlerweile", "tatsächlich", "wahrscheinlich", "auf jeden fall",
        "im gegensatz", "zum beispiel", "nicht nur", "sondern", "entweder", "weder"
    ]
    filler_only = {"ja", "nee", "nein", "okay", "genau", "mhm", "ähm", "so", "und", "also"}

    scored = []
    for s in sentences:
        text = s["de"]
        words = re.findall(r"[A-Za-zÄÖÜäöüß]+", text)
        n = len(words)
        if n < 6 or n > 22:
            continue
        low = text.lower()
        meaningful = [w for w in words if w.lower() not in filler_only]
        if len(meaningful) < 5:
            continue

        score = 0
        if 8 <= n <= 16:
            score += 3
        for c in connectors:
            if c in low:
                score += 4
        if re.search(r"\b(würde|hätte|wäre|könnte|sollte|müsste|wird|wurde|worden)\b", low):
            score += 3
        if re.search(r"[.!?]$", text):
            score += 2
        score -= low.count("äh") * 2

        scored.append((score, s))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = [s for _, s in scored[:MAX_SENTENCES]]
    top.sort(key=lambda x: x["start"])

    cat = CATEGORY_NAME or video_title[:28]
    return [
        {
            "start": s["start"],
            "end": s["end"],
            "de": s["de"],
            "ar": "ترجمة تلقائية غير مفعّلة (أضف GEMINI_API_KEY في GitHub Secrets للترجمة الذكية)",
            "note": "مختارة تلقائياً حسب جودة التركيب اللغوي",
            "category": cat
        }
        for s in top
    ]


def slice_audio(full_audio_path, item, out_path):
    start = max(0.0, float(item["start"]) - 0.15)
    end = float(item["end"]) + 0.25
    duration = max(1.0, min(15.0, end - start))
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{start:.2f}",
        "-i", full_audio_path,
        "-t", f"{duration:.2f}",
        "-ac", "1",
        "-ar", "24000",
        "-b:a", "64k",
        out_path
    ]
    subprocess.run(cmd, check=True)


def main():
    if not YOUTUBE_URL:
        raise SystemExit("❌ YOUTUBE_URL is required.")

    os.makedirs(TMP_DIR, exist_ok=True)
    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)

    base = get_ytdlp_base()

    meta_raw = subprocess.check_output(
        base + ["--dump-json", YOUTUBE_URL],
        text=True
    )
    meta = json.loads(meta_raw)
    vid_id = meta.get("id", hashlib.md5(YOUTUBE_URL.encode()).hexdigest()[:8])
    vid_title = meta.get("title", f"YouTube {vid_id}")
    print(f"🎬 Video: {vid_title} ({vid_id})")

    run(base + [
        "-x", "--audio-format", "mp3", "--audio-quality", "5",
        "--write-sub", "--write-auto-sub",
        "--sub-lang", "de,de-DE",
        "--sub-format", "vtt/srt/best",
        "-o", f"{TMP_DIR}/{vid_id}.%(ext)s",
        YOUTUBE_URL
    ])

    audio_files = glob.glob(f"{TMP_DIR}/{vid_id}.mp3")
    sub_files = glob.glob(f"{TMP_DIR}/{vid_id}*.vtt") + glob.glob(f"{TMP_DIR}/{vid_id}*.srt")
    if not audio_files or not sub_files:
        raise SystemExit("❌ تعذر العثور على الصوت أو الترجمة الألمانية لهذا الفيديو.")

    full_audio = audio_files[0]
    sub_file = sub_files[0]

    cues = parse_vtt_or_srt(sub_file)
    merged = merge_into_sentences(cues)
    print(f"📝 Extracted {len(merged)} candidate sentences.")

    if GEMINI_API_KEY:
        print("🧠 Selecting important sentences with Gemini AI...")
        selected = select_with_gemini(merged, vid_title)
    else:
        print("⚙️ Selecting important sentences with Linguistic Scorer (no GEMINI_API_KEY)...")
        selected = select_with_linguistic_scorer(merged, vid_title)

    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            existing = json.load(f)
    else:
        existing = []

    existing_ids = {item["id"] for item in existing}
    added = 0

    for idx, item in enumerate(selected, 1):
        clip_id = f"{vid_id}_{idx:03d}"
        if clip_id in existing_ids:
            continue
        clip_rel = f"audio/{clip_id}.mp3"
        slice_audio(full_audio, item, clip_rel)

        existing.append({
            "id": clip_id,
            "de": item["de"].strip(),
            "ar": item.get("ar", "").strip(),
            "note": item.get("note", "").strip(),
            "category": item.get("category", CATEGORY_NAME or vid_title[:28]),
            "sourceTitle": vid_title,
            "sourceUrl": YOUTUBE_URL,
            "start": float(item["start"]),
            "end": float(item["end"]),
            "audioUrl": clip_rel,
            "addedAt": datetime.utcnow().strftime("%Y-%m-%d")
        })
        added += 1

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)

    print(f"✅ Done! Added {added} real-audio sentences to {DATA_FILE}.")


if __name__ == "__main__":
    main()
