"""Measure webtoon OCR accuracy (character error rate) against hand labels.

Put screenshots in ml/ocr_labels/ with a matching .txt file holding the
Korean you see in the bubbles, one bubble per line:

    ml/ocr_labels/ep12_p3.jpg
    ml/ocr_labels/ep12_p3.txt

Then run from backend/ with GROQ_API_KEY (and/or GEMINI_API_KEY) set:

    python ../ml/ocr_eval.py ../ml/ocr_labels

Screenshots stay on your machine; they are only sent to the vision model.
Do not commit copyrighted webtoon images to a public repo: commit the .txt
labels and the result table only.
"""
import mimetypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import webtoon  # noqa: E402


def main(folder: str) -> None:
    rows = []
    for img in sorted(Path(folder).iterdir()):
        label = img.with_suffix(".txt")
        if img.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or not label.exists():
            continue
        truth = label.read_text(encoding="utf-8")
        mime = mimetypes.guess_type(img.name)[0] or "image/jpeg"
        try:
            got = "\n".join(webtoon.read_bubbles(img.read_bytes(), mime))
            rows.append((img.name, webtoon.cer(truth, got), len(got.splitlines())))
        except webtoon.OCRError as e:
            rows.append((img.name, 1.0, 0))
            print(f"{img.name}: failed ({e})")
    if not rows:
        print("No labelled screenshots found.")
        return
    print(f"{'panel':30} {'CER':>6} {'bubbles':>8}")
    for name, c, n in rows:
        print(f"{name:30} {c:6.3f} {n:8d}")
    print(f"{'mean':30} {sum(r[1] for r in rows) / len(rows):6.3f}  (n={len(rows)})")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "ocr_labels"))
