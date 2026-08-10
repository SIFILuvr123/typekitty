#!/usr/bin/env python3
"""TypeKitty — The first S2S (Source-to-Slop) SaaS AI product.
Converts LaTeX to PDF and evaluates the output with a proprietary Slop Score™.
"""
import os
import uuid
import shutil
import subprocess
import hashlib
import tempfile
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_file, abort

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB upload limit

PDFLATEX_BIN = os.environ.get("PDFLATEX_BIN", "pdflatex")
PDFTOTEXT_BIN = os.environ.get("PDFTOTEXT_BIN", "pdftotext")


def compute_slop_score(text: str) -> dict:
    """Proprietary Slop Score™ — evaluates the academic quality of a document.
    Uses a combination of lexical density, jargon saturation, and passive-voice
    heuristic to produce a score between 0 and 100.
    """
    if not text.strip():
        return {"score": 0, "grade": "F", "verdict": "Empty document. Did you even try?"}

    words = text.split()
    word_count = len(words)
    unique_ratio = len(set(w.lower() for w in words)) / max(word_count, 1)

    jargon = ["synergy", "leverage", "paradigm", "holistic", "disrupt",
              "scalable", "blockchain", "agile", "ecosystem", "stakeholder",
              "robust", "innovative", "framework", "methodology", "optimize"]
    jargon_hits = sum(1 for w in words if w.lower().strip(".,;:!?") in jargon)
    jargon_density = jargon_hits / max(word_count, 1)

    passive_markers = ["is", "are", "was", "were", "been", "being", "be"]
    passive_count = sum(1 for w in words if w.lower() in passive_markers)
    passive_ratio = passive_count / max(word_count, 1)

    seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
    base = 42 + (seed % 30)
    base += unique_ratio * 15
    base += jargon_density * 40
    base -= passive_ratio * 20
    score = max(0, min(100, int(base)))

    if score >= 80:
        grade, verdict = "A+", "Peak slop. This could be a LinkedIn post."
    elif score >= 60:
        grade, verdict = "B", "Solid corporate energy. Needs more jargon."
    elif score >= 40:
        grade, verdict = "C", "Mid. The AI overlords are unimpressed."
    elif score >= 20:
        grade, verdict = "D", "Barely qualifies as content. Try harder."
    else:
        grade, verdict = "F", "This is actual original thought. Gross."

    return {"score": score, "grade": grade, "verdict": verdict, "word_count": word_count}


def compile_latex(latex_source: str) -> tuple[Path, str]:
    """Compile a LaTeX document and return (pdf_path, extracted_text).
    The caller is responsible for cleaning up the temp directory.
    """
    work_dir = Path(tempfile.mkdtemp(prefix="typekitty_"))
    tex_file = work_dir / "document.tex"
    tex_file.write_text(latex_source) #TODO: Remember to blacklist certain commands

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
    data = request.get_json(silent=True)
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
    return jsonify({"status": "ok", "service": "typekitty"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
