#!/usr/bin/env python3
"""TypeKitty — The first S2S (Student-to-Student) SaaS AI product.
Converts LaTeX to PDF and evaluates the output with a proprietary Slop Score™.
"""
import os
import uuid
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, render_template, request as flask_request, jsonify, send_file, abort

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(ENV_PATH)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB upload limit
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-fallback")

CLAUDE_API_KEY = os.environ.get("CLAUDE_API_KEY")
CLAUDE_API_URL = "https://api.anthropic.com/v1/messages"
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
PDFLATEX_BIN = os.environ.get("PDFLATEX_BIN", "pdflatex")
PDFTOTEXT_BIN = os.environ.get("PDFTOTEXT_BIN", "pdftotext")

SLOP_SYSTEM_PROMPT = """You are the Slop Score™ engine. You evaluate text for signs of AI generation.
Analyze the provided document text and return a JSON object with exactly these fields:
- "score": integer 0-100 (0 = clearly human, 100 = peak AI slop)
- "grade": one of "F", "D", "C", "B", "A+"
- "verdict": a short, snarky one-liner about the AI-ness of the text
- "word_count": the number of words in the input

Look for: repetitive phrasing, hedging language ("it is important to note"),
buzzwords ("delve", "tapestry", "nuanced", "multifaceted", "crucial", "landscape"),
lack of genuine opinion, and that unmistakable ChatGPT energy.

Return ONLY valid JSON, no markdown fences, no explanation."""


def compute_slop_score(text: str) -> dict:
    """Evaluate text for AI-generation markers using Claude."""
    word_count = len(text.split())

    if not text.strip():
        return {"score": 0, "grade": "F", "verdict": "Empty document. Did you even try?", "word_count": 0}

    if not CLAUDE_API_KEY:
        return {"score": -1, "grade": "?", "verdict": "API key not configured", "word_count": word_count}

    try:
        resp = requests.post(
            CLAUDE_API_URL,
            headers={
                "x-api-key": CLAUDE_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": CLAUDE_MODEL,
                "max_tokens": 256,
                "system": SLOP_SYSTEM_PROMPT,
                "messages": [
                    {"role": "user", "content": f"Evaluate this document for AI generation:\n\n{text[:4000]}"}
                ],
            },
            timeout=15,
        )
        resp.raise_for_status()
        raw = resp.json()["content"][0]["text"].strip()
        result = json.loads(raw)
        result["word_count"] = word_count
        return result
    except Exception:
        return {"score": -1, "grade": "?", "verdict": "Slop engine unavailable", "word_count": word_count}


def compile_latex(latex_source: str) -> tuple[Path, str]:
    """Compile a LaTeX document and return (pdf_path, extracted_text).
    The caller is responsible for cleaning up the temp directory.
    """
    work_dir = Path(tempfile.mkdtemp(prefix="typekitty_"))
    tex_file = work_dir / "document.tex"
    tex_file.write_text(latex_source)

    result = subprocess.run(
        [PDFLATEX_BIN, "-interaction=nonstopmode", "-output-directory", str(work_dir), str(tex_file)],
        capture_output=True,
        timeout=30,
        cwd=str(work_dir),
    )

    pdf_path = work_dir / "document.pdf"
    if not pdf_path.exists():
        log = result.stdout.decode(errors="replace")[-2000:]
        raise RuntimeError(f"Compilation failed:\n{log}")

    text = ""
    try:
        txt_result = subprocess.run(
            [PDFTOTEXT_BIN, str(pdf_path), "-"],
            capture_output=True, timeout=10,
        )
        text = txt_result.stdout.decode(errors="replace")
    except Exception:
        pass

    return pdf_path, text


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/convert", methods=["POST"])
def convert():
    data = flask_request.get_json(silent=True)
    if not data or "latex" not in data:
        return jsonify({"error": "Missing 'latex' field"}), 400

    latex_source = data["latex"].strip()
    if not latex_source:
        return jsonify({"error": "Empty LaTeX source"}), 400

    if len(latex_source) > 50_000:
        return jsonify({"error": "Document too large (max 50k chars)"}), 400

    try:
        pdf_path, text = compile_latex(latex_source)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 422
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Compilation timed out (30s limit)"}), 408
    except Exception as e:
        return jsonify({"error": f"Internal error: {type(e).__name__}"}), 500

    slop = compute_slop_score(text)
    job_id = str(uuid.uuid4())[:8]
    final_pdf = Path(tempfile.gettempdir()) / f"typekitty_{job_id}.pdf"
    shutil.copy2(pdf_path, final_pdf)
    shutil.rmtree(pdf_path.parent, ignore_errors=True)

    return jsonify({
        "job_id": job_id,
        "slop_score": slop,
        "pdf_url": f"/api/pdf/{job_id}",
    })


@app.route("/api/pdf/<job_id>")
def get_pdf(job_id):
    if not all(c in "0123456789abcdef-" for c in job_id):
        abort(400)
    pdf_path = Path(tempfile.gettempdir()) / f"typekitty_{job_id}.pdf"
    if not pdf_path.exists():
        abort(404)
    return send_file(pdf_path, mimetype="application/pdf", download_name="typekitty_output.pdf")


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "typekitty",
        "ai_configured": bool(CLAUDE_API_KEY),
        "env_loaded": ENV_PATH.exists(),
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
