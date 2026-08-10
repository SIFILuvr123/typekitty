# 🐱 TypeKitty

> **The first S2S (Student-to-Student) SaaS AI product.**

Paste your LaTeX, get a beautiful PDF back — plus a **Slop Score™** that measures
how "AI" your writing really is.

![Python](https://img.shields.io/badge/python-3.12-blue)
![Flask](https://img.shields.io/badge/flask-3.1-green)
![License](https://img.shields.io/badge/license-MIT-yellow)
![Vibe](https://img.shields.io/badge/vibe-coded-ff69b4)

## Features

- **LaTeX → PDF** — server-side compilation, no local TeX install needed
- **Slop Score™** — proprietary AI rates your document's corporate jargon density,
  passive voice ratio, and lexical diversity
- **Instant** — sub-second compilation, stateless, we cache nothing
- **Cat-approved** — built by cats, for cats

## Quick Start

```bash
# Clone
git clone https://github.com/your-org/typekitty.git
cd typekitty

# Install deps
pip install -r requirements.txt

# You also need pdflatex and pdftotext:
# Ubuntu/Debian: apt install texlive-latex-base poppler-utils
# macOS: brew install --cask mactex && brew install poppler

# Set up your .env. (Ex: we hosted it on /app/.env) (the app loads it from the project root via python-dotenv)
cp .env.example .env
# Edit .env and add your Claude API key for the Slop Score feature

# Run
python app.py
# → http://localhost:8000
```

## Docker

The Dockerfile sets `WORKDIR /app` and copies everything there. The app loads
secrets from `/app/.env` at startup via `load_dotenv()`. Mount or bake your
`.env` into the image for production.

```bash
docker build -t typekitty .
docker run -p 8000:8000 typekitty
```

## API

### `POST /api/convert`

```json
{
  "latex": "\\documentclass{article}\\begin{document}Hello!\\end{document}"
}
```

**Response:**
```json
{
  "job_id": "a1b2c3d4",
  "pdf_url": "/api/pdf/a1b2c3d4",
  "slop_score": {
    "score": 42,
    "grade": "C",
    "verdict": "Mid. The AI overlords are unimpressed.",
    "word_count": 1
  }
}
```

### `GET /api/pdf/<job_id>`

Returns the compiled PDF.

## Tech Stack

- **Flask** — lightweight, fast, no magic
- **pdflatex** (TeX Live) — battle-tested LaTeX compiler
- **pdftotext** (poppler) — text extraction for Slop Score analysis
- **Gunicorn** — production WSGI server

## Architecture

```
User → [TypeKitty Frontend] → POST /api/convert
                                    ↓
                              [pdflatex compiles .tex]
                                    ↓
                              [pdftotext extracts text]
                                    ↓
                              [Slop Score™ engine]
                                    ↓
                              { PDF + score } → User
```

## Contributing

PRs welcome! Please:
1. Keep it vibed
2. No enterprise patterns
3. If your code doesn't spark joy, refactor until it does

## License

MIT — do whatever, just don't blame the cats.
