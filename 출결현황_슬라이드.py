#!/usr/bin/env python3
"""CSV 출결 현황 → HTML 슬라이드 변환기"""

import csv
import sys
from datetime import datetime
from pathlib import Path

# ── CSV 파싱 ──

def parse_csv(path):
    """CSV를 읽어 각 행을 dict로 반환. 빈 번호/성명/출결구분은 이전 행에서 채움."""
    rows = []
    prev = {}
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for r in reader:
            if not r["번호"].strip():
                r["번호"] = prev.get("번호", "")
            if not r["성명"].strip():
                r["성명"] = prev.get("성명", "")
            if not r["출결구분"].strip():
                r["출결구분"] = prev.get("출결구분", "")
            if not r["사유"].strip():
                r["사유"] = prev.get("사유", "")
            prev = dict(r)
            rows.append(r)
    return rows


def parse_date(s):
    """'2026.04.02.(목)' → datetime 객체"""
    s = s.strip()
    date_part = s.split("(")[0].rstrip(".")
    return datetime.strptime(date_part, "%Y.%m.%d")


def get_weekday(dt):
    days = ["월", "화", "수", "목", "금", "토", "일"]
    return days[dt.weekday()]


def parse_periods(s):
    """'조회,1교시,2교시,' → ['조회','1교시','2교시']"""
    parts = [p.strip().rstrip("(Ø)") for p in s.split(",") if p.strip()]
    cleaned = []
    for p in parts:
        p = p.replace("(Ø)", "").strip()
        if p:
            cleaned.append(p)
    return cleaned


# ── 그룹핑 ──

def group_records(rows):
    """같은 학생+같은 출결구분+같은 사유+연속 행 → 한 그룹"""
    groups = []
    current = None

    for r in rows:
        date = parse_date(r["일자"])
        periods = parse_periods(r["결시교시"])
        reason = r["사유"].strip()

        key = (r["번호"].strip(), r["성명"].strip(), r["출결구분"].strip())

        if current and current["key"] == key:
            cur_reason = current["reason"]
            if reason == "" or reason == cur_reason or cur_reason == "":
                current["dates"].append(date)
                current["all_periods"].extend(periods)
                if reason and not current["reason"]:
                    current["reason"] = reason
                continue

        if current:
            groups.append(current)
        current = {
            "key": key,
            "번호": r["번호"].strip(),
            "성명": r["성명"].strip(),
            "출결구분": r["출결구분"].strip(),
            "dates": [date],
            "all_periods": list(periods),
            "reason": reason,
        }

    if current:
        groups.append(current)

    return groups


# ── 출결구분 파싱 ──

def parse_category_type(s):
    """'질병결석' → ('질병', '결석'), '출석인정조퇴' → ('인정', '조퇴')"""
    types = ["결석", "지각", "조퇴", "결과"]
    for t in types:
        if s.endswith(t):
            cat_part = s[: -len(t)]
            break
    else:
        return s, ""

    if cat_part == "질병":
        cat = "질병"
    elif cat_part in ("출석인정", "인정"):
        cat = "인정"
    elif cat_part == "기타":
        cat = "기타"
    else:
        cat = cat_part

    return cat, t


# ── 조퇴 시간 계산 ──

def get_guardian_time(typ, periods):
    """출결유형과 교시 목록으로 보호자 확인 시/분 계산"""
    if typ in ("조퇴", "결과") and periods:
        first = periods[0]
        period_to_hour = {
            "1교시": (9, 0),
            "2교시": (10, 0),
            "3교시": (11, 0),
            "4교시": (12, 0),
            "5교시": (14, 0),
            "6교시": (15, 0),
            "7교시": (16, 0),
            "종례": (16, 0),
        }
        if first in period_to_hour:
            h, m = period_to_hour[first]
            if typ == "결과":
                h += 1  # 결과는 조퇴보다 1시간 뒤
            return (h, m)
    # 결석/지각/결과 → 8시 30분
    return (8, 30)


# ── HTML 생성 ──

def v(text):
    """데이터 값 span: 검정+볼드"""
    return f'<span class="val">{text}</span>'


def circle(text):
    """동그라미 표시: 검정 볼드 동그라미"""
    return f'<span class="circle">{text}</span>'


def make_header_html(cat, typ):
    """헤더 행: 해당 카테고리/유형만 검정 볼드, 나머지 파랑"""
    cats = ["인정", "질병", "기타"]
    types = ["결석", "지각", "조퇴", "결과"]

    cat_parts = []
    for c in cats:
        if c == cat:
            cat_parts.append(f'<span class="circle hdr-active">{c}</span>')
        else:
            cat_parts.append(f'{c}')

    typ_parts = []
    for t in types:
        if t == typ:
            typ_parts.append(f'<span class="circle hdr-active">{t}</span>')
        else:
            typ_parts.append(f'{t}')

    cat_str = "&nbsp;&nbsp;".join(cat_parts)
    typ_str = "&nbsp;&nbsp;".join(typ_parts)
    return f"결석계 ({cat_str})&nbsp;&nbsp;({typ_str})"


def make_slide_html(group, idx, total):
    cat, typ = parse_category_type(group["출결구분"])
    header = make_header_html(cat, typ)

    dates = sorted(group["dates"])
    start = dates[0]
    end = dates[-1] if len(dates) > 1 else None
    num_days = len(dates)

    s_y, s_m, s_d = start.strftime("%Y"), str(start.month), str(start.day)

    # 결석이면 단일 날짜도 시작~종료 동일하게 표시 + 1일
    if end:
        e_y, e_m, e_d = end.strftime("%Y"), str(end.month), str(end.day)
    else:
        e_y, e_m, e_d = s_y, s_m, s_d
        num_days = 1
    date_line = (
        f'20{v(s_y[2:])}. {v(s_m)}. {v(s_d)}.'
        f'~20{v(e_y[2:])}. {v(e_m)}. {v(e_d)}.'
        f'&nbsp;&nbsp;({v(num_days)}일)'
    )

    # 교시 범위: 유형별 처리
    raw_periods = group["all_periods"]
    if typ == "지각":
        # 지각: 처음=조회, 끝은 종례 제외
        first_p = "조회"
        non_special = [p for p in raw_periods if p not in ("조회", "종례")]
        last_p = non_special[-1] if non_special else ""
    elif typ == "조퇴":
        # 조퇴: 처음은 조회 제외, 끝=종례
        non_special = [p for p in raw_periods if p not in ("조회", "종례")]
        first_p = non_special[0] if non_special else ""
        last_p = "종례"
    else:
        # 결석/결과: 조회·종례 제외
        non_special = [p for p in raw_periods if p not in ("조회", "종례")]
        first_p = non_special[0] if non_special else ""
        last_p = non_special[-1] if non_special else ""

    # "3교시" → "3", "조회"/"종례"는 그대로
    def period_val(p):
        if p in ("조회", "종례"):
            return p
        return p.replace("교시", "")

    if typ == "결석":
        # 결석: 교시 비움
        period_line = '(&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;교시 ~ &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;교시)'
    elif first_p and last_p:
        period_line = f'({v(period_val(first_p))} 교시 ~ {v(period_val(last_p))} 교시)'
    else:
        period_line = '(&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;교시 ~ &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;교시)'

    reason = group["reason"] if group["reason"] else ""

    # 보호자확인: 일시
    guardian_date = start
    g_y = guardian_date.strftime("%Y")
    g_m = str(guardian_date.month)
    g_d = str(guardian_date.day)
    g_hour, g_min = get_guardian_time(typ, [p for p in group["all_periods"] if p not in ("조회", "종례")])

    return f'''<div class="slide" id="slide-{idx}">
  <div class="form-page">
    <table class="form">
      <colgroup>
        <col class="c1"><col class="c2"><col class="c3">
      </colgroup>
      <tr>
        <td class="hdr" colspan="3">{header}</td>
      </tr>
      <tr>
        <td class="info-cell" colspan="2" rowspan="2">
          <div class="line1">{v("2")}학년&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{v("3")}반&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{v(group["번호"])}번&nbsp;&nbsp;&nbsp;성명: {v(group["성명"])}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;({v(group["성명"])})</div>
          <div class="line2">{date_line}&nbsp;&nbsp;{period_line}</div>
        </td>
        <td class="right-label">담임</td>
      </tr>
      <tr>
        <td class="right-label" style="height:50px;">{v("김대은")}</td>
      </tr>
      <tr>
        <td class="guardian-left" rowspan="3">보호자확인</td>
        <td class="guardian-content" rowspan="3">
          <div>일시: 20{v(g_y[2:])}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;년&nbsp;&nbsp;{v(g_m)}&nbsp;&nbsp;월&nbsp;&nbsp;{v(g_d)}&nbsp;&nbsp;일&nbsp;&nbsp;&nbsp;({v(g_hour)}&nbsp;&nbsp;&nbsp;시&nbsp;&nbsp;{v(str(g_min).zfill(2))}&nbsp;&nbsp;&nbsp;분)</div>
          <div>관계: 부&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{circle("모")}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;기타 (&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;)</div>
          <div>방법: {circle("전화")}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{circle("문자")}&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;기타 (&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;)</div>
          <div>내용: {v(reason)}</div>
        </td>
        <td class="right-label">계</td>
      </tr>
      <tr>
        <td class="right-label" style="height:60px;"></td>
      </tr>
      <tr>
        <td class="right-label">부장</td>
      </tr>
      <tr>
        <td class="school-cell" colspan="2" style="height:70px;">중원고등학교장 귀하</td>
        <td class="right-label"></td>
      </tr>
    </table>
  </div>
</div>'''


def generate_html(groups):
    total = len(groups)
    slides_html = "\n".join(make_slide_html(g, i, total) for i, g in enumerate(groups))

    return f'''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<title>2학년 3반 출결현황</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    background: #e8e8e8;
    font-family: 'Pretendard', sans-serif;
    display: flex;
    justify-content: center;
    align-items: center;
    min-height: 100vh;
    flex-direction: column;
    user-select: none;
  }}
  .slide {{
    display: none;
    flex-direction: column;
    align-items: center;
  }}
  .slide.active {{
    display: flex;
  }}
  .form-page {{
    background: #fff;
    padding: 60px 50px;
    box-shadow: 0 2px 10px rgba(0,0,0,0.12);
    width: 800px;
  }}
  table.form {{
    border-collapse: collapse;
    width: 100%;
    font-size: 15px;
    color: #1a6bb5;
  }}
  table.form td {{
    border: 1.5px solid #1a6bb5;
    padding: 6px 8px;
    vertical-align: middle;
    line-height: 1.7;
  }}
  col.c1 {{ width: 7%; }}
  col.c2 {{ width: 83%; }}
  col.c3 {{ width: 10%; }}

  /* 헤더 */
  .hdr {{
    text-align: center;
    font-size: 19px;
    padding: 14px 12px !important;
    color: #1a6bb5;
  }}
  .hdr-active {{
    color: #000;
    font-weight: 700;
  }}

  /* 데이터 값: 검정 볼드 */
  .val {{
    color: #000;
    font-weight: 700;
  }}

  /* 동그라미: 검정 볼드 + 원 표시 */
  .circle {{
    color: #000;
    font-weight: 700;
    border: 2px solid #000;
    border-radius: 50%;
    padding: 0 3px;
    display: inline-block;
    line-height: 1.3;
  }}

  .info-cell {{
    padding: 14px 20px !important;
    line-height: 2.2;
    font-size: 19px;
  }}
  .info-cell .line1 {{
    text-align: center;
    letter-spacing: 2px;
  }}
  .info-cell .line2 {{
    text-align: center;
    letter-spacing: 1px;
  }}
  .right-label {{
    text-align: center;
    font-size: 15px;
    vertical-align: middle;
    color: #1a6bb5;
  }}
  .guardian-left {{
    text-align: center;
    font-size: 15px;
    writing-mode: vertical-rl;
    text-orientation: upright;
    padding: 8px 4px !important;
    vertical-align: middle;
    color: #1a6bb5;
  }}
  .guardian-content {{
    padding: 14px 20px !important;
    line-height: 2.2;
    font-size: 19px;
    vertical-align: top;
    color: #1a6bb5;
  }}
  .school-cell {{
    text-align: center;
    font-size: 15px;
    padding: 16px 8px !important;
    vertical-align: middle;
    color: #1a6bb5;
  }}

  .page-info {{
    margin-top: 16px;
    color: #666;
    font-size: 15px;
    font-family: 'Malgun Gothic', sans-serif;
    text-align: center;
  }}
  .nav-hint {{
    margin-top: 6px;
    color: #aaa;
    font-size: 12px;
    font-family: 'Malgun Gothic', sans-serif;
  }}
</style>
</head>
<body>

{slides_html}

<div class="page-info" id="pageInfo"></div>
<div class="nav-hint">Space / → 다음 &nbsp;&nbsp; ← / Backspace 이전</div>

<script>
const slides = document.querySelectorAll('.slide');
const pageInfo = document.getElementById('pageInfo');
let current = 0;

function show(idx) {{
  slides.forEach(s => s.classList.remove('active'));
  slides[idx].classList.add('active');
  pageInfo.textContent = (idx + 1) + ' / ' + slides.length;
}}

document.addEventListener('keydown', e => {{
  if (e.key === ' ' || e.key === 'ArrowRight' || e.key === 'Enter') {{
    e.preventDefault();
    if (current < slides.length - 1) {{ current++; show(current); }}
  }} else if (e.key === 'ArrowLeft' || e.key === 'Backspace') {{
    e.preventDefault();
    if (current > 0) {{ current--; show(current); }}
  }}
}});

show(0);
</script>
</body>
</html>'''


# ── 메인 ──

def main():
    if len(sys.argv) < 2:
        csv_path = Path("2학년 3반 월별 출결 현황 (1).csv")
    else:
        csv_path = Path(sys.argv[1])

    if not csv_path.exists():
        print(f"파일을 찾을 수 없습니다: {csv_path}")
        sys.exit(1)

    rows = parse_csv(csv_path)
    groups = group_records(rows)

    # CSV 원본 순서 유지 (번호순 → 날짜순)

    html = generate_html(groups)

    out_path = csv_path.with_suffix(".html")
    out_path.write_text(html, encoding="utf-8")
    print(f"생성 완료: {out_path} ({len(groups)}건)")


if __name__ == "__main__":
    main()
