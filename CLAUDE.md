# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 개요

한컴오피스(한/글)의 **HWPX 원본**과 그 문서로 만든 **PDF**를 페이지 단위로 대조해
폰트 누락·치환·변형, 글자 깨짐, 레이아웃/요소 어긋남을 검출하고, 차이를
**인쇄 시 출력되지 않는(non-printing) PDF 주석**으로 남기는 Windows 데스크톱 도구.
표(table) 범위의 이슈는 심각도를 한 단계 상향한다.

전제: **Windows + 한컴오피스 설치**, 원본은 **HWPX**, PDF는 사용자가 제공.
스택: Python 3.10+, PyMuPDF / pywin32 / OpenCV / scikit-image / fontTools / PySide6 / openpyxl.

## 자주 쓰는 명령

```bash
# 환경 구성 (최초 1회) — .venv 생성 + 의존성 설치
setup.bat                       # 또는: python -m venv .venv && pip install -r requirements.txt

# 통합 실행: 비교 → 비인쇄 주석 PDF + JSON/HTML/Excel 리포트 (가장 많이 씀)
python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output
#   --no-elements   요소(이미지/양식/도형) 비교 끄기
#   --tofu          픽셀 기반 두부(글자깨짐) 탐지 켜기 (CJK 오탐 많음, opt-in)
#   --style         STYLE_MISMATCH 포함 (PDF 플래그 부정확, 오탐 많음)
#   --table-cells   find_tables 격자 표 셀/구조 비교 (병합셀 양식 오탐 많음)
#   --no-preview    HTML 페이지 미리보기 생략

# 단계별 CLI
python compare_cli.py --hwpx 문서.hwpx --pdf 문서.pdf --out report_output   # Phase 1: 폰트만
python visual_cli.py  --pdf 문서.pdf --hwpx 문서.hwpx --out phase2_output    # Phase 2: 시각/표/두부

# GUI (좌: 한글 라이브 임베드 / 우: PDF + 이슈 오버레이)
python gui_app.py --hwpx 문서.hwpx --pdf 문서.pdf       # 또는 run_gui.bat

# 폴더 일괄 처리 (name.hwpx ↔ name.pdf 자동 매칭 + index.html)
python batch_cli.py --dir 입력폴더 --out batch_output    # 또는 batch.bat 입력폴더

# exe 패키징 (단일 GUI 실행 파일 → dist/HWP_PDF_Compare.exe)
pyinstaller packaging/hwp_pdf_compare.spec --noconfirm
```

테스트 프레임워크는 없다. 검증은 `spikes/`의 합성 데이터 스크립트로 한다
(예: `python spikes/make_sample.py`로 샘플 생성, `python spikes/test_phase2.py`로 Phase 2 자가 검증).

## 아키텍처 (큰 그림)

데이터 흐름은 **추출 → 비교 → 수집 → 주석/리포트**의 단방향 파이프라인이다.

1. **추출 (두 소스를 동등한 모델로 정규화)**
   - HWPX = '의도(intended)' 소스: `src/hwpx_model.py`(폰트/표), `src/hwpx_elements.py`(이미지/도형/표구조/페이지양식).
     HWPX는 zip+XML이므로 한컴 COM 없이 파싱된다. 단위는 HWPUNIT(1/7200 inch) → pt = 값/100.
   - PDF = '실제(actual)' 소스: `src/pdf_analyzer.py`(스팬/폰트/표/렌더), `src/pdf_elements.py`(이미지/드로잉/표/페이지). PyMuPDF 기반.
   - `src/fonts.py`가 양쪽 폰트명을 정규화/별칭 매핑해 비교 가능하게 만든다 (모든 폰트 판정의 기준).

2. **비교 엔진 (이슈 생성)**
   - `src/compare.py`: 의도 폰트 ↔ 실제 폰트 → `Issue` 생성. 핵심 산출물은 `Issue` dataclass
     (`type, severity, scope, message, intended, actual, text, page, bbox`).
     `scope == "table"`이면 `finalize()`에서 심각도를 한 단계 올린다.
   - `src/compare_elements.py`: 페이지 크기/방향, 이미지 개수·크기, 표 개수·구조, 도형 비교.
   - `src/table_match.py`: 표 셀을 (행,열)로 정렬해 텍스트/글꼴/크기 비교 (opt-in).
   - `src/visual_diff.py`(SSIM diff), `src/tofu_detect.py`(빈 사각형 두부 휴리스틱).

3. **수집 (단일 진입점)**
   - `src/pipeline.py`의 `collect_issues()`가 위 엔진들을 호출해 `Issue`를 dict 리스트로 모으고
     `summary`(by_severity/by_type/단계별 카운트)를 만든다. **CLI와 GUI가 공유하는 유일한 수집 경로** — 새 이슈 유형은 여기서 합류시킨다.

4. **출력**
   - `src/annotate.py`: `Issue.bbox`에 사각 주석 + 팝업 설명을 달되 **Print 플래그를 끈다(flags=0)** → 화면엔 보이고 인쇄물엔 안 나옴. 유형별 색상 + 범례.
   - `src/report.py` / `report_html.py` / `report_excel.py`: 텍스트/HTML/Excel 리포트.

5. **GUI** (`gui/`)
   - `gui/hwp_embed.py`: 화면 캡처가 아니라 한컴 한글 창을 `SetParent`로 좌측 패널에 임베드하고, 편집 UI(리본/룰러/스크롤바)는 음수 오프셋 + `SetWindowRgn`으로 잘라 **문서 페이지만** 표시. 고DPI는 물리 픽셀 기준 배치.
   - `gui/viewer.py`(PageView, 폭/쪽 맞춤, 박스 오버레이), `gui/main.py`(MainWindow), `gui/hwp_cache.py`(런타임 캐시 정리).

### 핵심 불변식 (변경 시 주의)
- **`Issue` 스키마가 전체 계약**이다. 필드를 바꾸면 `pipeline` → `annotate`/`report_*`/`gui` 전부 영향. bbox 좌표계는 PDF 포인트(pt) 기준.
- **표 이슈는 항상 심각도 상향** — 신규 표 관련 이슈도 이 규칙을 따라야 한다.
- **주석은 반드시 비인쇄(flags=0)** — 인쇄물에 차이 표시가 나오면 안 된다.
- 기본적으로 노이즈가 큰 검출(`--tofu/--style/--table-cells`)은 **opt-in**으로 둔다.
- HWPX=의도, PDF=실제 라는 방향성을 모든 메시지(`intended → actual`)에서 유지한다.

## 컨벤션
- 모든 모듈은 `from __future__ import annotations` 사용, 모델은 `dataclass`로.
- 사용자 대면 문자열·주석·로그는 한국어.
- 모듈 도크스트링 상단에 검출 이슈 유형을 카탈로그로 정리하는 패턴을 유지한다 (`compare.py` 참고).
- 실행 산출물 폴더(`*_output/`, `build/`, `dist/`, `samples/*.hwpx|hwp|pdf`)는 gitignore 대상 — 커밋하지 않는다.
