"""실제 문서의 폰트 인벤토리/치환 판정 원인 진단."""
from __future__ import annotations
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import hwpx_model, pdf_analyzer, compare       # noqa: E402
from src.fonts import canonical_key, normalize_font_name  # noqa: E402


def main(hwpx_path, pdf_path):
    hwpx = hwpx_model.extract(hwpx_path)
    pdf = pdf_analyzer.analyze(pdf_path)

    print("=== HWPX 의도 글꼴(런 기준, 상위) ===")
    faces = Counter()
    for r in hwpx.runs:
        f = r.hangul_font or r.latin_font
        faces[f] += 1
    for f, c in faces.most_common(20):
        print(f"  {c:5d}  face={f!r}  norm={normalize_font_name(f)!r} "
              f"canon={canonical_key(f)!r}")
    print(f"  (런 총수={len(hwpx.runs)})")

    print("\n=== PDF 폰트 인벤토리 ===")
    inv = pdf.font_inventory()
    for base, rec in inv.items():
        print(f"  base={base!r} embedded={rec['embedded']} "
              f"norm={normalize_font_name(base)!r} canon={canonical_key(base)!r} "
              f"pages={sorted(rec['pages'])[:5]}")

    res = compare.compare(hwpx, pdf)
    print("\n=== 이슈 by_type ===")
    for t, c in sorted(res.summary["by_type"].items(), key=lambda x: -x[1]):
        print(f"  {c:5d}  {t}")

    print("\n=== FONT_SUBSTITUTED 예시(상위 10, intended→actual) ===")
    seen = Counter()
    for i in res.issues:
        if i.type == "FONT_SUBSTITUTED":
            seen[(i.intended, i.actual)] += 1
    for (intd, act), c in seen.most_common(10):
        print(f"  {c:5d}  intended={intd!r} (canon={canonical_key(intd)!r}) "
              f"→ actual={act!r} (canon={canonical_key(act)!r})")

    print("\n=== GLYPH_MISSING 수 ===",
          sum(1 for i in res.issues if i.type == "GLYPH_MISSING"))

    # 스팬 bold/italic 분포
    sb = Counter()
    for s in pdf.all_spans():
        sb[(s.bold, s.italic)] += 1
    print("\n=== PDF 스팬 (bold,italic) 분포 ===")
    for k, c in sb.most_common():
        print(f"  {c:5d}  bold={k[0]} italic={k[1]}")

    # HWPX 런 bold/italic 분포
    rb = Counter()
    for r in hwpx.runs:
        rb[(r.bold, r.italic)] += 1
    print("=== HWPX 런 (bold,italic) 분포 ===")
    for k, c in rb.most_common():
        print(f"  {c:5d}  bold={k[0]} italic={k[1]}")

    print("\n=== STYLE_MISMATCH 예시(상위 8) ===")
    for i in [x for x in res.issues if x.type == "STYLE_MISMATCH"][:8]:
        print("  ", i.message[:90])

    print("\n=== SIZE_MISMATCH 예시(상위 8) ===")
    for i in [x for x in res.issues if x.type == "SIZE_MISMATCH"][:8]:
        print("  ", i.message[:90])
    return 0


if __name__ == "__main__":
    h = sys.argv[1] if len(sys.argv) > 1 else "samples/test.hwpx"
    p = sys.argv[2] if len(sys.argv) > 2 else "samples/test_elements.pdf"
    raise SystemExit(main(h, p))
