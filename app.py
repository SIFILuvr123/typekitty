#!/usr/bin/env python3
"""TypeKitty — The first S2S (Student-to-Student) SaaS AI product.
Converts LaTeX to PDF and evaluates the output with a proprietary Slop Score™.
"""
import os
import uuid
import shutil
import subprocess
import tempfile
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_file, abort

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # 2 MB upload limit

PDFLATEX_BIN = os.environ.get("PDFLATEX_BIN", "pdflatex")
PDFTOTEXT_BIN = os.environ.get("PDFTOTEXT_BIN", "pdftotext")


def compute_slop_score(text: str) -> dict:
    """Proprietary Slop Score™ — detects how AI-generated a document looks.
    Uses lexical density, AI-slop marker saturation, and repetition heuristics
    to produce a score between 0 and 100. Higher = more AI-generated.
    """
    if not text.strip():
        return {"score": 0, "grade": "F", "verdict": "Empty document. Did you even try?"}

    words = text.split()
    word_count = len(words)
    unique_ratio = len(set(w.lower() for w in words)) / max(word_count, 1)

    slop_markers = ["delve", "tapestry", "crucial", "landscape", "moreover",
                    "furthermore", "notably", "underscores", "multifaceted",
                    "nuanced", "comprehensive", "facilitate", "realm", "foster",
                    "pivotal", "encompasses", "intricacies", "leveraging"]
    slop_hits = sum(1 for w in words if w.lower().strip(".,;:!?") in slop_markers)
    slop_density = slop_hits / max(word_count, 1)

    filler = ["in conclusion", "it is important to note", "it is worth noting",
              "in this regard", "as such", "in other words"]
    text_lower = text.lower()
    filler_hits = sum(1 for f in filler if f in text_lower)

    repetition = 1.0 - unique_ratio

    base = 20 + repetition * 30 + slop_density * 80 + filler_hits * 8
    score = max(0, min(100, int(base)))

    if score >= 80:
        grade, verdict = "A+", "Peak slop. ChatGPT would be proud."
    elif score >= 60:
        grade, verdict = "B", "Smells like AI. Needs more 'delve' and 'tapestry'."
    elif score >= 40:
        grade, verdict = "C", "Could go either way. Suspicious but inconclusive."
    elif score >= 20:
        grade, verdict = "D", "Mostly human. The robots are disappointed."
    else:
        grade, verdict = "F", "Original thought detected. No AI here."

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
