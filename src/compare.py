"""
비교 엔진: HWPX 의도 폰트 모델 ↔ PDF 실제 폰트.

검출 이슈
  FONT_MISSING        의도한 글꼴이 PDF 어디에도 (동등 글꼴조차) 없음
  FONT_NOT_EMBEDDED   PDF 폰트가 비임베딩(뷰어/인쇄 환경에서 치환 위험)
  FONT_SUBSTITUTED    같은 텍스트인데 글꼴이 의도와 다름(치환)
  FONT_FALLBACK       PDF 폰트가 일반 폴백 글꼴로 의심(Helvetica/Arial 등)
  SIZE_MISMATCH       같은 텍스트인데 글자 크기가 다름
  STYLE_MISMATCH      굵게/기울임 상태가 다름
  GLYPH_MISSING       의도한 텍스트가 PDF에서 누락/깨짐 의심

표(table) 범위 이슈는 심각도를 한 단계 상향(요청 사항).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict, field

from .fonts import fonts_equivalent, canonical_key, looks_like_fallback
from .hwpx_model import HwpxModel
from .pdf_analyzer import PdfModel

SIZE_TOLERANCE_PT = 0.6

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}


def _escalate(sev: str) -> str:
    return {"low": "medium", "medium": "high", "high": "high"}[sev]


def _norm_text(s: str) -> str:
    return re.sub(r"[^0-9a-zA-Z가-힣]", "", s or "")


@dataclass
class Issue:
    type: str
    severity: str
    scope: str            # "body" | "table"
    message: str
    intended: str | None = None
    actual: str | None = None
    text: str | None = None
    page: int | None = None
    bbox: tuple | None = None

    def finalize(self) -> "Issue":
        if self.scope == "table":
            self.severity = _escalate(self.severity)
        return self


@dataclass
class CompareResult:
    issues: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "summary": self.summary,
            "issues": [asdict(i) for i in self.issues],
        }


def _build_pdf_text_index(pdf: PdfModel) -> dict:
    index: dict[str, list] = {}
    for span in pdf.all_spans():
        key = _norm_text(span.text)
        if key:
            index.setdefault(key, []).append(span)
    return index


def _candidate_spans(run_norm: str, index: dict) -> list:
    """런 텍스트에 대응하는 PDF 스팬 후보들(정확 일치 우선, 없으면 포함 관계)."""
    if run_norm in index:
        return index[run_norm]
    out: list = []
    for key, spans in index.items():
        if run_norm and (run_norm in key or key in run_norm):
            out.extend(spans)
    return out


def _pick_span(candidates: list, intended_face: str | None,
               intended_size: float | None):
    """후보 중 의도한 글꼴·크기에 가장 잘 맞는 스팬을 선택.

    같은 텍스트가 PDF 여러 곳(다른 글꼴/크기)에 있을 때, 의도한 서식과
    일치하는 스팬이 하나라도 있으면 그것을 매칭으로 보아 오탐을 막는다.
    반환: (span, font_matched, size_matched)
    """
    if not candidates:
        return None, False, False
    best = None
    best_score = -1
    best_f = best_s = False
    for sp in candidates:
        f_ok = bool(intended_face and fonts_equivalent(intended_face, sp.font_base))
        s_ok = bool(intended_size and sp.size
                    and abs(intended_size - sp.size) <= SIZE_TOLERANCE_PT)
        score = (2 if f_ok else 0) + (1 if s_ok else 0)
        if score > best_score:
            best_score, best, best_f, best_s = score, sp, f_ok, s_ok
    return best, best_f, best_s


def compare(hwpx: HwpxModel, pdf: PdfModel, include_style: bool = False) -> CompareResult:
    result = CompareResult()
    issues: list[Issue] = []

    inventory = pdf.font_inventory()
    pdf_canon = {canonical_key(name) for name in inventory}

    # 1) 비임베딩 폰트
    for base, rec in inventory.items():
        if not rec["embedded"]:
            sev = "high" if looks_like_fallback(base) else "medium"
            issues.append(Issue(
                type="FONT_NOT_EMBEDDED", severity=sev, scope="body",
                message=f"PDF 폰트 '{base}'가 임베딩되지 않음(치환 위험)",
                actual=base, page=min(rec["pages"]) if rec["pages"] else None,
            ).finalize())

    # 2) 의도 글꼴 인벤토리 누락 검사 (본문/표 분리)
    intended_faces = {"body": {}, "table": {}}
    for run in hwpx.runs:
        scope = "table" if run.in_table else "body"
        face = run.hangul_font or run.latin_font
        if face:
            intended_faces[scope].setdefault(face, 0)
            intended_faces[scope][face] += 1

    reported_missing: set = set()
    for scope, faces in intended_faces.items():
        for face in faces:
            if canonical_key(face) not in pdf_canon and face not in reported_missing:
                issues.append(Issue(
                    type="FONT_MISSING", severity="high", scope=scope,
                    message=f"의도한 글꼴 '{face}'에 대응하는 글꼴이 PDF에 없음",
                    intended=face,
                ).finalize())
                reported_missing.add(face)

    # 3) 텍스트 매칭 기반 정밀 비교
    index = _build_pdf_text_index(pdf)
    for run in hwpx.runs:
        scope = "table" if run.in_table else "body"
        run_norm = _norm_text(run.text)
        if not run_norm:
            continue
        intended_face = run.hangul_font or run.latin_font
        candidates = _candidate_spans(run_norm, index)
        span, matched_face, matched_size = _pick_span(
            candidates, intended_face, run.size_pt)

        if span is None:
            issues.append(Issue(
                type="GLYPH_MISSING", severity="medium", scope=scope,
                message="의도한 텍스트가 PDF에서 발견되지 않음(누락/깨짐 의심)",
                intended=intended_face, text=run.text[:60],
            ).finalize())
            continue

        # 폰트 치환: 의도 글꼴과 동등한 스팬이 하나도 없을 때만 치환으로 판정
        if intended_face and not matched_face and \
                not fonts_equivalent(intended_face, span.font_base):
            issues.append(Issue(
                type="FONT_SUBSTITUTED", severity="high", scope=scope,
                message=f"'{run.text[:20]}' 글꼴이 의도와 다름",
                intended=intended_face, actual=span.font_base,
                text=run.text[:60], page=span.page, bbox=span.bbox,
            ).finalize())
        elif looks_like_fallback(span.font_base):
            issues.append(Issue(
                type="FONT_FALLBACK", severity="medium", scope=scope,
                message=f"'{run.text[:20]}'가 일반 폴백 글꼴로 보임",
                intended=intended_face, actual=span.font_base,
                text=run.text[:60], page=span.page, bbox=span.bbox,
            ).finalize())

        # 크기 불일치: 의도 크기와 맞는 후보가 하나도 없을 때만 보고
        if run.size_pt and span.size and not matched_size and \
                abs(run.size_pt - span.size) > SIZE_TOLERANCE_PT:
            issues.append(Issue(
                type="SIZE_MISMATCH", severity="medium", scope=scope,
                message=f"'{run.text[:20]}' 크기 {run.size_pt}pt → {span.size}pt",
                intended=f"{run.size_pt}pt", actual=f"{span.size}pt",
                text=run.text[:60], page=span.page, bbox=span.bbox,
            ).finalize())

        # 스타일 불일치(기본 비활성): PyMuPDF의 bold/italic 플래그는 임베드된
        # CJK 서브셋 글꼴에서 거의 신뢰할 수 없어 오탐이 많다. 옵션일 때만 검사.
        if include_style and (run.bold != span.bold or run.italic != span.italic):
            issues.append(Issue(
                type="STYLE_MISMATCH", severity="low", scope=scope,
                message=(f"'{run.text[:20]}' 스타일 차이 "
                         f"(의도 bold={run.bold},italic={run.italic} / "
                         f"실제 bold={span.bold},italic={span.italic})"),
                text=run.text[:60], page=span.page, bbox=span.bbox,
            ).finalize())

    # 정렬: 심각도 desc, 표 우선
    issues.sort(key=lambda i: (SEVERITY_ORDER[i.severity], i.scope == "table"),
                reverse=True)
    result.issues = issues

    by_type: dict = {}
    by_sev = {"high": 0, "medium": 0, "low": 0}
    table_issues = 0
    for i in issues:
        by_type[i.type] = by_type.get(i.type, 0) + 1
        by_sev[i.severity] += 1
        if i.scope == "table":
            table_issues += 1
    result.summary = {
        "hwpx": hwpx.file,
        "pdf": pdf.file,
        "total_issues": len(issues),
        "by_severity": by_sev,
        "by_type": by_type,
        "table_scope_issues": table_issues,
        "hwpx_runs": len(hwpx.runs),
        "pdf_pages": len(pdf.pages),
        "pdf_fonts": sorted(inventory.keys()),
    }
    return result
