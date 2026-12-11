name: 🎬 استخراج جمل وصوت من يوتيوب

on:
  workflow_dispatch:
    inputs:
      youtube_url:
        description: 'رابط فيديو اليوتيوب (YouTube URL)'
        required: true
        type: string
      max_sentences:
        description: 'عدد الجمل المهمة المطلوبة (مثلاً 30 أو 50)'
        required: false
        default: '40'
        type: string
      level:
        description: 'المستوى المستهدف'
        required: false
        default: 'B1-B2'
        type: choice
        options:
          - A2-B1
          - B1-B2
          - B2-C1
      category_name:
        description: 'اسم التصنيف/الفيديو (اختياري — يُؤخذ من عنوان الفيديو تلقائياً)'
        required: false
        default: ''
        type: string

permissions:
  contents: write

jobs:
  extract:
    runs-on: ubuntu-latest
    steps:
      - name: 📥 سحب ملفات المستودع
        uses: actions/checkout@v4

      - name: 🐍 تجهيز Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: 🛠️ تثبيت yt-dlp و ffmpeg والمكتبات
        run: |
          sudo apt-get update -qq
          sudo apt-get install -y -qq ffmpeg
          pip install -q yt-dlp google-genai

      - name: ✂️ تنزيل الصوت الحقيقي + اختيار أهم الجمل + قص المقاطع
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
          YOUTUBE_COOKIES: ${{ secrets.YOUTUBE_COOKIES }}
          YOUTUBE_URL: ${{ github.event.inputs.youtube_url }}
          MAX_SENTENCES: ${{ github.event.inputs.max_sentences }}
          TARGET_LEVEL: ${{ github.event.inputs.level }}
          CATEGORY_NAME: ${{ github.event.inputs.category_name }}
        run: |
          python scripts/extract_youtube.py

      - name: 🚀 حفظ المقاطع والجمل الجديدة في GitHub Pages
        run: |
          git config user.name "ShadowMaster Bot"
          git config user.email "bot@shadowmaster.local"
          git add data/sentences.json audio/
          git diff --staged --quiet || git commit -m "🎧 إضافة جمل ومقاطع صوتية جديدة من يوتيوب"
          git push
