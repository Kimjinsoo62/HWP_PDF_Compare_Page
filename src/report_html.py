"""HTML 리포트 생성기 — 요약 + 색상 이슈 표 + (선택) 페이지 미리보기 임베드."""

from __future__ import annotations

import base64
import html
from pathlib import Path

from .annotate import COLOR_MAP

_SEV_BG = {"high": "#fdecea", "medium": "#fff4e5", "low": "#f0f0f0"}
_SEV_FG = {"high": "#c0392b", "medium": "#b9770e", "low": "#666"}


def _color_dot(itype: str) -> str:
    r, g, b = COLOR_MAP.get(itype, (0.4, 0.4, 0.4))
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"


def _img_tag(path: str) -> str:
    p = Path(path)
    if not p.exists():
        return ""
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" style="max-width:100%;border:1px solid #ddd;margin:4px 0;">'


def write_html(summary: dict, issues: list, out_path: str,
               page_images: list | None = None,
               title: str = "HWP–PDF 폰트 비교 리포트") -> str:
    bs = summary.get("by_severity", {})
    rows = []
    for it in issues:
        sev = it.get("severity", "")
        scope = it.get("scope", "")
        scope_kr = "표" if scope == "table" else "본문"
        rows.append(f"""
        <tr style="background:{_SEV_BG.get(sev,'#fff')}">
          <td><span style="display:inline-block;width:10px;height:10px;border-radius:2px;
              background:{_color_dot(it.get('type',''))};margin-right:6px;"></span>
              {html.escape(it.get('type',''))}</td>
          <td style="color:{_SEV_FG.get(sev,'#000')};font-weight:600">{html.escape(sev)}</td>
          <td>{scope_kr}</td>
          <td style="text-align:center">{html.escape(str(it.get('page') or '-'))}</td>
          <td>{html.escape(str(it.get('intended') or ''))}</td>
          <td>{html.escape(str(it.get('actual') or ''))}</td>
          <td>{html.escape(it.get('message',''))}</td>
        </tr>""")

    type_chips = "".join(
        f'<span style="display:inline-block;margin:2px 6px;"><span style="display:inline-block;'
        f'width:10px;height:10px;background:{_color_dot(t)};border-radius:2px;margin-right:4px;">'
        f'</span>{html.escape(t)}: {c}</span>'
        for t, c in summary.get("by_type", {}).items())

    previews = ""
    if page_images:
        previews = "<h2>페이지 미리보기 (주석 PDF)</h2>" + "".join(
            f"<div><h4>페이지 {i+1}</h4>{_img_tag(p)}</div>"
            for i, p in enumerate(page_images))

    doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
 body{{font-family:'Malgun Gothic',sans-serif;margin:24px;color:#222;}}
 h1{{font-size:20px;}} h2{{font-size:16px;margin-top:28px;border-bottom:2px solid #eee;padding-bottom:4px;}}
 .cards{{display:flex;gap:12px;flex-wrap:wrap;margin:12px 0;}}
 .card{{border:1px solid #e0e0e0;border-radius:8px;padding:12px 18px;min-width:120px;}}
 .card .n{{font-size:24px;font-weight:700;}}
 table{{border-collapse:collapse;width:100%;font-size:13px;}}
 th,td{{border:1px solid #e0e0e0;padding:6px 8px;text-align:left;vertical-align:top;}}
 th{{background:#fafafa;}}
 .meta{{color:#666;font-size:13px;}}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p class="meta">HWPX: {html.escape(str(summary.get('hwpx','')))}<br>
PDF: {html.escape(str(summary.get('pdf','')))}</p>
<div class="cards">
  <div class="card"><div class="n">{summary.get('total_issues',0)}</div>총 이슈</div>
  <div class="card" style="color:#c0392b"><div class="n">{bs.get('high',0)}</div>높음</div>
  <div class="card" style="color:#b9770e"><div class="n">{bs.get('medium',0)}</div>중간</div>
  <div class="card" style="color:#666"><div class="n">{bs.get('low',0)}</div>낮음</div>
  <div class="card"><div class="n">{summary.get('table_scope_issues', summary.get('phase2_table',0))}</div>표 범위</div>
</div>
<div>{type_chips}</div>
<h2>이슈 상세</h2>
<table>
<thead><tr><th>유형</th><th>심각도</th><th>범위</th><th>페이지</th><th>의도</th><th>실제</th><th>메시지</th></tr></thead>
<tbody>{''.join(rows) if rows else '<tr><td colspan=7>이슈 없음</td></tr>'}</tbody>
</table>
{previews}
</body></html>"""

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return str(out)
