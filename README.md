# HWP ↔ PDF 페이지 비교 / 폰트 오류 검출 앱

한컴오피스(한/글) 편집기의 "정답 화면"과, 그 문서로 생성된 PDF를 **한 페이지씩 대조**하여
**폰트 누락·치환·변형, 글자 깨짐, 레이아웃 어긋남**을 자동 검출하고,
차이를 **인쇄 시에는 출력되지 않는 표시(non-printing 주석)**로 PDF 위에 남기는 도구입니다.
특히 **표(table) 안·바로 위 텍스트의 폰트 변화**를 집중 점검합니다.

## 확정된 전제
- 플랫폼: **Windows + 한컴오피스 설치**
- 원본 형식: **HWPX (.hwpx)**
- PDF: **이미 생성된 PDF를 입력**으로 받아 비교
- UI: **PySide6 데스크톱 앱** (Phase 4)
- 언어/스택: Python 3.10+, PyMuPDF / pywin32 / OpenCV / scikit-image / fontTools

## Phase 0 스파이크 결과 (검증 완료)
실제 환경(한/글 v12, Python 3.12)에서 검증한 결과:

| 항목 | 결과 | 비고 |
|---|---|---|
| COM 연결 / 버전 | ✅ | `hwp_version = 12, 0, 0, 4426` |
| 보안 모듈 등록 | ✅ | 파일 열기 대화상자 억제 OK |
| 문서 열기 / 페이지 수 | ✅ | `file_opened`, `page_count` 정상 |
| **HWPX 폰트 모델 추출** | ✅ **핵심** | 글꼴/임베딩/크기 + **표 안 사용(in_table) 추적**까지 정확 |
| 화면 렌더 — PrintWindow(경로 B) | ⚠️ | 리본은 잡히나 **본문이 검게** 나옴(GPU 가속 캔버스) |
| 화면 렌더 — **ImageGrab 화면 grab(M3)** | ✅ **채택** | 실제 본문/표가 정상 캡처됨 → "정답 화면" 소스로 사용 |
| 한컴 PDF 내보내기(경로 A/M1/M2) | ❌ | `FileSaveAsPdf` COM 예외. 단, **PDF는 사용자가 제공**하므로 필수 아님 |

**결론**: 폰트 오류 검출의 핵심(HWPX 의도 폰트 ↔ PDF 실제 폰트 비교)은 완전히 검증됨.
"정답 화면" 이미지는 **창 최대화 + 전경화 후 ImageGrab으로 문서 캔버스 영역을 crop**하고,
페이지 이동(스크롤)하며 페이지별로 캡처하는 방식으로 구현한다.

## 진행 단계 (로드맵)
- **Phase 0 (현재): 스파이크** — 한컴 COM으로 페이지 이미지를 뽑을 수 있는지 검증 ← 지금 여기
- Phase 1: PDF 폰트 분석 + HWPX 폰트 모델 비교 (JSON 리포트)
- Phase 2: 시각 SSIM diff + 표 인식 비교 + 글자 깨짐(두부) 탐지
- Phase 3: 비인쇄 PDF 주석기 + 색상 범례
- Phase 4: PySide6 좌우 동기 뷰어 + 오버레이/필터
- Phase 5: HTML/Excel 리포트, 배치 처리

## 설치
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 윈도우 배치 파일 (더블클릭 실행)
| 배치 파일 | 용도 |
|---|---|
| `setup.bat` | 가상환경(.venv) 생성 + 의존성 설치 (**최초 1회**) |
| `run_gui.bat` | GUI 실행 |
| `compare.bat` | 단일 비교. `compare.bat 문서.hwpx 문서.pdf` 또는 두 파일을 배치에 **드래그앤드롭**(확장자로 자동 구분), 완료 후 리포트 자동 열림 |
| `batch.bat` | 폴더 일괄 처리. `batch.bat 입력폴더` 또는 폴더 드래그앤드롭 |

처음이라면 `setup.bat`을 먼저 더블클릭한 뒤 `run_gui.bat`을 실행하면 됩니다.

## Phase 0 스파이크 실행

### 1) 한컴 COM 연결/버전만 확인 (파일 불필요)
```bash
python spikes/hwp_capture_spike.py
```

### 2) 실제 문서로 페이지 캡처 시도
```bash
python spikes/hwp_capture_spike.py --file "샘플.hwpx" --out spike_output
```
- 경로 A: 한컴 `FileSaveAsPdf` → PyMuPDF 렌더 (`spike_output/pageA_*.png`)
- 경로 B: 편집기 창 PrintWindow 캡처 (`spike_output/pageB_screen_001.png`, 실험적)
- 결과 요약: `spike_output/capability_report.json`

### 3) HWPX 폰트 모델 추출 (한컴 없이 동작)
```bash
python spikes/hwpx_font_probe.py --file "샘플.hwpx" --out spike_output
```
- 글꼴 정의·대체글꼴·표 안 사용 통계: `spike_output/hwpx_font_model.json`

## Phase 0 검증 체크리스트 (이 결과로 다음 설계를 확정)
- [ ] `com_connected: true`, `hwp_version` 값이 찍히는가
- [ ] `security_module_registered`가 true인가 (false면 Open 시 대화상자 가능성)
- [ ] `page_count`가 실제 페이지 수와 일치하는가
- [ ] **경로 A**: `path_a_pdf_export.success: true` + `pageA_*.png` 페이지별 생성?
- [ ] **경로 B**: `path_b_window_capture.success: true` + 화면 캡처 이미지가 실제 본문인가?
- [ ] HWPX 폰트 프로브에서 표 안(`in_table`) 글꼴/크기가 의도대로 잡히는가

### 판단 가이드
- **경로 B가 동작** → 한컴 화면을 "정답"으로 쓰는 이상적 시나리오. 페이지 단위 정밀 분할 후속 작업.
- **경로 B 실패, 경로 A만 동작** → 한컴 PDF를 기준 렌더로 사용(단, 검증 대상 PDF와 동일 엔진일 수 있어 폰트 모델(HWPX 파싱) 기반 비교의 비중을 높임).
- **둘 다 실패** → COM 권한/버전/보안모듈 문제. 리포트의 `errors` 배열을 공유해 주세요.

## Phase 1: 폰트 비교 엔진 (구현·검증 완료)
HWPX의 '의도 폰트'와 PDF의 '실제 폰트'를 비교해 이슈를 검출하고 JSON/요약 리포트를 만든다.

```bash
python compare_cli.py --hwpx 문서.hwpx --pdf 문서.pdf --out report_output
```

검출 이슈 유형:
- `FONT_MISSING` 의도 글꼴이 PDF에 (동등 글꼴조차) 없음
- `FONT_SUBSTITUTED` 같은 텍스트인데 글꼴이 의도와 다름(치환)
- `FONT_NOT_EMBEDDED` PDF 폰트 비임베딩(치환 위험)
- `FONT_FALLBACK` 일반 폴백 글꼴(Helvetica/Arial 등) 의심
- `SIZE_MISMATCH` 글자 크기 불일치
- `STYLE_MISMATCH` 굵게/기울임 불일치
- `GLYPH_MISSING` 의도 텍스트가 PDF에서 누락/깨짐 의심

**표(table) 범위 이슈는 심각도를 한 단계 상향**(요청 사항). 각 이슈에 `bbox`가 있어 Phase 3 비인쇄 주석에 바로 활용된다.

검증 결과(합성 PDF: 함초롬바탕 → 맑은 고딕 치환):
- `FONT_SUBSTITUTED` 4건(표 셀 1건은 높음으로 상향), `FONT_MISSING` 1건, `SIZE_MISMATCH` 1건 정확 검출.

모듈 구성: `src/fonts.py`(정규화·별칭), `src/hwpx_model.py`(의도 폰트), `src/pdf_analyzer.py`(PDF 분석),
`src/compare.py`(비교 엔진), `src/report.py`(리포트), `src/hwp_render.py`(ImageGrab 페이지 캡처).

## Phase 2: 시각 diff · 두부 탐지 · 표 셀 매칭 (구현·검증 완료)
```bash
# PDF 페이지 렌더 + 두부 탐지 (+HWPX 주면 표 셀 매칭)
python visual_cli.py --pdf 문서.pdf --hwpx 문서.hwpx --out phase2_output

# HWP 화면 이미지 폴더(src/hwp_render.py 산출)와 SSIM diff까지
python visual_cli.py --pdf 문서.pdf --hwp-images render_output --out phase2_output
```

- `src/visual_diff.py`: 그레이스케일→내용 autocrop→공통 크기 resize→ECC 정렬→**SSIM** + 차이 박스 + JET 히트맵 오버레이
- `src/tofu_detect.py`: 빈 사각 박스(.notdef '두부') 휴리스틱 탐지
- `src/table_match.py` + `hwpx_model.extract_tables`: HWPX 표 셀 ↔ PDF 표 셀(find_tables)을 (행,열)로 정렬해 텍스트/글꼴/크기 비교. 표라서 심각도 상향. 이슈: `TABLE_CELL_MISSING/TEXT_DIFF/FONT_DIFF/SIZE_DIFF`

검증 결과:
- 두부: 그린 6개 → 6개 검출 ✅
- SSIM: 동일 1.0(박스 0) / 변형 0.68(박스 9) ✅
- 표 셀: 셀(0,0) `함초롬바탕 → MalgunGothic` 치환을 `TABLE_CELL_FONT_DIFF`(높음·표)로 검출 ✅

튜닝 포인트: SSIM `diff_thr`/`min_box_area`, 두부 크기·내부채움 임계, PDF 표 인식은 표 선이 그려져 있어야 동작.

## Phase 3: 비인쇄 주석 + 통합 실행 (구현·검증 완료)
검출된 모든 이슈를 **인쇄 시 출력되지 않는 주석**으로 PDF 사본에 표시한다.

```bash
python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output
# 픽셀 기반 두부 탐지까지(실험적, CJK 오탐 많음):
python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output --tofu
```

- `src/annotate.py`: 이슈 `bbox`에 사각 주석 + 팝업 설명(의도→실제)을 달고, **Print 플래그를 꺼서(flags=0)** 화면에는 보이되 인쇄물에는 안 나오게 함. 유형별 색상 + 우상단 색상 범례.
- `run_all.py`: Phase 1(폰트) + Phase 2(표 셀) [+두부] 이슈를 모아 주석 PDF(`annotated.pdf`)와 통합 리포트(`combined_report.json`) 생성.

검증 결과:
- 주석 9개 전부 `flags=0`, Print=off → **비인쇄 확인**.
- 화면 렌더 시 제목(빨강+파랑 겹침), 본문/표 텍스트(빨강) 하이라이트 + 범례 정상 표시.

색상: 빨강=글꼴치환, 진빨강=글꼴없음, 주황=비임베딩/폴백, 파랑=크기, 보라=스타일, 자홍=글자깨짐, 표 셀 계열은 별도 색.

> 두부(글자깨짐) 픽셀 탐지는 한글 글자의 사각 획을 오탐하는 경향이 있어 기본 비활성화(`--tofu`로 opt-in). 실데이터로 임계 튜닝 필요.

## Phase 4: PySide6 GUI 뷰어 (구현·검증 완료)
좌(**한글 문서 라이브 임베드**) / 우(PDF + 이슈 오버레이) 비교 뷰어.

```bash
python gui_app.py --hwpx 문서.hwpx --pdf 문서.pdf
```

기능:
- **좌: 한컴 한글 라이브 임베드** — 화면 캡처가 아니라 한컴 한글 창(`SetParent`)을 좌측 패널에 끼워 넣어 실제 문서를 표시. 상단 메뉴/리본·룰러·상태바·스크롤바 등 편집 UI는 음수 오프셋 배치 + `SetWindowRgn`으로 잘라내 **문서 페이지만** 표시(편집 미발생). 고DPI(예: 150%)에서도 물리 픽셀 기준으로 배치해 페이지가 패널에 꽉 차며, 기본 '쪽 맞춤'으로 **페이지 전체**가 보이고 창 크기를 바꿔도 자동으로 다시 맞춰진다. 페이지 이동/줌은 COM 액션으로 제어, 파일 접근 보안창은 자동 허용, 종료 시 한컴 자동 정리.
- **우: PDF 렌더 + 이슈 색상 오버레이**(유형별), 토글 가능
- **폭 맞춤 / 쪽 맞춤** 토글 + Ctrl+휠 줌 — PDF가 패널에 꽉 차게 표시(기본 폭 맞춤). 양쪽 동일 페이지로 동기 이동.
- **이슈 목록** 클릭 → 해당 페이지 이동 + 박스 포커스, **유형 필터** 토글
- 파일 **드래그앤드롭**(.hwpx/.hwp/.pdf 자동 구분), 두 파일 준비 시 자동 분석
- 한컴 팝업(복구/덮어쓰기 등) `SetMessageBoxMode(0x111111)`로 자동 처리(보안창 제외)

모듈: `gui/hwp_embed.py`(한글 창 임베드), `gui/viewer.py`(PageView, 폭/쪽 맞춤, 박스 오버레이),
`gui/main.py`(MainWindow), `gui_app.py`(런처), `src/pipeline.py`(이슈 수집 공용).

> 참고: 화면 캡처 방식(`src/hwp_render.py`)도 CLI용으로 남아 있으나, GUI 기본은 라이브 임베드로 전환됨.

## Phase 5: 리포트 · 일괄 처리 · exe 패키징 (구현·검증 완료)

### 단일 문서: JSON + HTML + Excel + 주석 PDF
```bash
python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output
```
산출: `annotated.pdf`(비인쇄 주석), `report.html`(요약+이슈표+페이지 미리보기 임베드),
`report.xlsx`(요약/이슈 시트, 심각도 색상·필터), `combined_report.json`

### 폴더 일괄 처리
같은 이름의 `name.hwpx` ↔ `name.pdf` 쌍을 자동 매칭해 일괄 처리하고 `index.html` 생성.
```bash
python batch_cli.py --dir 입력폴더 --out batch_output
```

### exe 패키징 (PyInstaller)
```bash
pyinstaller packaging/hwp_pdf_compare.spec --noconfirm
# 산출: dist/HWP_PDF_Compare.exe (단일 실행 파일, GUI)
```

모듈: `src/report_html.py`, `src/report_excel.py`, `batch_cli.py`, `packaging/hwp_pdf_compare.spec`

검증 결과:
- 단일: HTML(미리보기 임베드)/Excel/JSON/주석PDF 생성 확인
- 일괄: HWPX+PDF 쌍 자동 매칭 → 문서별 폴더 + `index.html` 생성 확인
- 패키징: `dist/HWP_PDF_Compare.exe`(약 146MB) 빌드·실행 확인

## Phase 6: 폰트 외 요소 비교 (구현·검증 완료)
폰트뿐 아니라 **이미지 · 표 형태 · 페이지 양식(레이아웃) · 도형**까지 비교한다.
HWPX(`src/hwpx_elements.py`)와 PDF(`src/pdf_elements.py`)에서 각각 요소 모델을 추출하고
`src/compare_elements.py`가 대조해 이슈를 만든다. `run_all.py`/`batch_cli.py`/GUI에 자동 포함.

검출 항목:
- `PAGE_SIZE_MISMATCH` 페이지 크기 다름(HWPX 의도 ↔ PDF, ±3pt 허용) — **높음**
- `ORIENTATION_MISMATCH` 가로/세로 방향 다름 — **높음**
- `IMAGE_COUNT_MISMATCH` 이미지 개수 다름(누락/추가) — **높음**
- `IMAGE_SIZE_MISMATCH` 이미지 크기 다름(개수 동일 시 크기순 매칭, ±6pt·8%) — **중간**
- `TABLE_COUNT_MISMATCH` 표 개수 다름 — **높음**
- `TABLE_STRUCTURE_DIFF` 표 행/열·병합 구조 다름 — **높음**
- `SHAPE_MISSING` 도형이 의도됐으나 PDF에 벡터 그래픽 없음 — **중간**

```bash
python run_all.py --hwpx 문서.hwpx --pdf 문서.pdf --out result_output   # 요소 비교 기본 포함
python run_all.py ... --no-elements                                     # 요소 비교 끄기
```

단위 변환: HWPX HWPUNIT(1/7200 inch) → pt = 값/100. 페이지 방향은 양쪽 모두 치수(가로>세로)로 판정.

검증 결과(합성 케이스: A4 HWPX ↔ Letter+이미지 PDF):
`PAGE_SIZE_MISMATCH`(595x842→612x792), `IMAGE_COUNT_MISMATCH`(0→1),
`TABLE_COUNT_MISMATCH`(1→0) 정상 검출.

## 폴더 구조
```
Compare_Page/
├─ requirements.txt
├─ README.md
├─ compare_cli.py            # Phase 1: 폰트 비교
├─ visual_cli.py             # Phase 2: 시각/표 비교
├─ run_all.py                # Phase 1~5: 통합 비교+주석+리포트
├─ batch_cli.py              # Phase 5: 폴더 일괄 처리
├─ gui_app.py                # Phase 4: GUI 런처
├─ src/
│  ├─ fonts.py               # 폰트명 정규화/별칭
│  ├─ hwpx_model.py          # HWPX 의도 폰트/표 추출
│  ├─ pdf_analyzer.py        # PDF 스팬/폰트/표/렌더
│  ├─ compare.py             # 폰트 비교 엔진
│  ├─ table_match.py         # 표 셀 정밀 매칭
│  ├─ hwpx_elements.py       # HWPX 요소(이미지/도형/표구조/양식) 추출
│  ├─ pdf_elements.py        # PDF 요소(이미지/드로잉/표/페이지) 추출
│  ├─ compare_elements.py    # 폰트 외 요소 비교 엔진
│  ├─ visual_diff.py         # SSIM 시각 diff
│  ├─ tofu_detect.py         # 글자 깨짐(두부) 탐지
│  ├─ annotate.py            # 비인쇄 주석
│  ├─ pipeline.py            # 이슈 수집 공용
│  ├─ report.py / report_html.py / report_excel.py
│  └─ hwp_render.py          # 한컴 화면 ImageGrab 캡처
├─ gui/
│  ├─ viewer.py              # PageView(오버레이)
│  └─ main.py                # MainWindow
├─ packaging/
│  └─ hwp_pdf_compare.spec   # PyInstaller 스펙
└─ samples/ · *_output/ · dist/ · build/   # 입력/산출물 (gitignore)
```
