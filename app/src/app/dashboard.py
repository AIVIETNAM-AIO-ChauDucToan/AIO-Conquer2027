from collections import Counter
from datetime import datetime, timedelta
from html import escape
import re
import unicodedata

import streamlit as st

from app.sample_data import KEYWORDS, PAGES
SCORES = {
    "nhiệt tình": 2, "gấp": -2, "hay": 2, "dễ hiểu": 2, "rõ ràng": 2, "khó hiểu": -2,
    "nhanh": 1, "ok": 1, "lag": -2, "yếu": -2, "useful": 2, "helpful": 2, "tốt": 2,
    "tệ": -2, "kém": -2, "chậm": -1, "hữu ích": 2, "good": 2, "bad": -2,
    "thoải mái": 1, "ổn": 1, "chán": -2,
}
TOPIC_TERMS = {
    "Lecturer": ("mentor", "thầy", "cô", "giảng viên", "trợ giảng", "TA", "office hour"),
    "Curriculum": ("deadline", "bài tập", "project", "slide", "giáo trình", "nội dung"),
    "Facilities": ("zoom", "wifi", "phòng lab", "phòng học", "cơ sở", "nền tảng"),
}
def fold(word):
    decomposed = unicodedata.normalize("NFD", word.casefold().replace("đ", "d"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))

COLORS = ["#139b4a", "#98a2b3", "#d94b4b"]
SENTIMENTS = ["Positive", "Neutral", "Negative"]


def chart(label, options):
    st.echarts_chart({"animation": False, "color": COLORS, "tooltip": {}, **options}, height=180, alt=label)


def negative_keywords(rows):
    terms = dict.fromkeys([*KEYWORDS, *(word for group in TOPIC_TERMS.values() for word in group),
                           *(word for word, score in SCORES.items() if score < 0)])
    counts = Counter()
    for row in rows:
        if row[4] == "Negative":
            text = fold(row[3])
            for term in terms:
                hits = len(re.findall(r"\b" + re.escape(fold(term)) + r"\b", text))
                if hits:
                    counts[term] += hits
    return counts.most_common(5)


def negative_trend(rows, unit):
    totals, negatives = Counter(), Counter()
    for row in rows:
        stamp = str(row[1])
        for value, pattern in ((stamp, "%d/%m/%Y %H:%M"), (stamp, "%Y-%m-%d"),
                               (f"{datetime.now().year} {stamp}", "%Y %d/%m · %H:%M")):
            try:
                date = datetime.strptime(value, pattern).date()
                break
            except ValueError:
                continue
        else:
            continue
        period = date - timedelta(days=date.weekday()) if unit == "Tuần" else date.replace(day=1)
        totals[period] += 1
        negatives[period] += row[4] == "Negative"
    periods = sorted(totals)
    return ([date.strftime("%d/%m" if unit == "Tuần" else "%m/%Y") for date in periods],
            [round(100 * negatives[date] / totals[date], 1) for date in periods])


def dashboard(rows, overview, go):
    counts = [1882, 649, 714] if overview else [sum(r[4] == name for r in rows) for name in SENTIMENTS]
    total = sum(counts) if overview else len(rows)
    pct = lambda n: f"{100 * n / total:.0f}%" if total else "0%"
    complaints = Counter(r[6] for r in rows if r[4] == "Negative")
    cards = [
        ("Tổng feedback", "3.245" if overview else str(total), "+120 · so với kỳ trước" if overview else ""),
        ("Positive", pct(counts[0]), "+4,2% · 1.882 feedback" if overview else str(counts[0])),
        ("Negative", pct(counts[2]), "+1,8% · 714 feedback" if overview else str(counts[2])),
        ("Phàn nàn nhiều nhất", "Curriculum" if overview else next(iter(dict(complaints.most_common())), "—"), "41% là negative" if overview else ""),
        ("Câu có tiếng Anh", "34%" if overview else pct(sum(bool(r[7]) for r in rows)), "+2,1% · 1.103 feedback" if overview else ""),
    ]
    for i, (col, (label, value, note)) in enumerate(zip(st.columns(5), cards)):
        with col.container(border=True, key=f"kpi_{i}"):
            delta, _, detail = note.partition(" · ")
            st.html(f'<div class="aio-kpi"><small>{escape(label)}</small><strong>{escape(value)}</strong><span><b>{escape(delta)}</b> {escape(detail)}</span></div>')
    grid = st.container(key="dashboard_grid")
    with grid.container(border=True, key="sentiment_card"):
        st.subheader("Phân bố sentiment")
        formatted = f"{total:,}".replace(",", ".")
        st.caption(f"{formatted} feedback đã phân tích")
        with st.container(key="sentiment_body"):
            chart("Phân bố sentiment", {
                "title": {"text": formatted, "subtext": "Tổng", "left": "center", "top": "center"},
                "series": [{"type": "pie", "radius": ["59%", "92%"], "label": {"show": False},
                            "stillShowZeroSum": False,
                            "data": [{"name": label, "value": n} for label, n in zip(SENTIMENTS, counts)]}],
            })
            with st.container(key="sentiment_legend"):
                for label, n, color in zip(SENTIMENTS, counts, COLORS):
                    count = f"{n:,}".replace(",", ".")
                    st.html(f'<div class="legend-row"><i style="background:{color}"></i>{label}<b>{pct(n)}</b><small>{count}</small></div>')
    with grid.container(border=True, key="topic_card"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="topic_header"):
            with st.container(width="content", gap=None):
                st.subheader("Chủ đề × Sentiment")
                st.caption("Tỷ lệ sentiment theo từng chủ đề")
            mode = st.segmented_control("Tỷ lệ sentiment theo từng chủ đề", label_visibility="collapsed", options=["%", "Số lượng"], default="%", required=True)
        groups = ["Lecturer", "Curriculum", "Facilities", "Other"]
        matrix = [[sum(g in r[6].split(", ") and r[4] == k for r in rows) for k in SENTIMENTS] for g in groups]
        if mode == "%":
            matrix = [[67, 19, 14], [42, 17, 41], [51, 21, 28], [48, 34, 18]] if overview else [
                [round(100*v/sum(row)) if sum(row) else 0 for v in row] for row in matrix]
        elif overview:
            st.caption("Số lượng trong các dòng mẫu")
        chart("Chủ đề × Sentiment", {"grid": {"left": 82, "right": 16, "top": 10, "bottom": 38}, "legend": {"bottom": 0},
              "xAxis": {"type": "value", "show": False}, "yAxis": {"type": "category", "inverse": True, "data": ["Giảng viên", "Nội dung", "Cơ sở", "Khác"]},
              "series": [{"name": k, "type": "bar", "stack": "all", "barMaxWidth": 22, "label": {"show": mode == "%", "position": "inside", "formatter": "{c}%"}, "data": [{"value": row[i], "label": {"show": mode == "%" and row[i] > 0}} for row in matrix]} for i,k in enumerate(SENTIMENTS)]})
    with grid.container(border=True, key="trend_card"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="trend_header"):
            with st.container(width="content", gap=None):
                st.subheader("Xu hướng sentiment")
                st.caption("% Negative theo thời gian")
            unit = st.segmented_control("% Negative theo thời gian", label_visibility="collapsed", options=["Tuần", "Tháng"], default="Tuần", required=True)
        labels, values = negative_trend(rows, unit)
        if labels:
            chart("Tỷ lệ feedback negative theo " + unit.lower(), {
                "grid": {"left": 44, "right": 20, "top": 12, "bottom": 24},
                "xAxis": {"type": "category", "boundaryGap": False, "data": labels},
                "yAxis": {"type": "value", "min": 0, "axisLabel": {"formatter": "{value}%"}},
                "series": [{"type": "line", "smooth": True, "symbolSize": 8,
                            "color": "#d94b4b", "areaStyle": {"opacity": 0.12}, "data": values}]})
        else:
            st.caption("Không có feedback trong kỳ này.")
    with grid.container(border=True, key="keyword_card"):
        with st.container(
            horizontal=True,
            horizontal_alignment="distribute",
            vertical_alignment="center",
            key="keyword_header",
        ):
            with st.container(width="content", gap=None):
                st.subheader("Top từ khoá")
                st.caption("Xuất hiện nhiều trong feedback negative")
            st.button(
                "Xem chi tiết",
                type="tertiary",
                icon=":material/chevron_right:",
                icon_position="right",
                on_click=go,
                args=(PAGES[3],),
            )
        keywords = negative_keywords(rows)
        with st.container(key="keyword_list"):
            if not keywords:
                st.caption("Không có từ khoá trong feedback negative.")
            for word, n in keywords:
                width = 100 * n / keywords[0][1]
                st.html(f'<div class="keyword"><span>{escape(word)}</span>'
                        f'<i aria-hidden="true"><i style="width:{width}%"></i></i><b>{n}</b></div>')
    if st.session_state.get("alerts", True):
        with st.container(border=True, key="urgent_card"):
            with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="urgent_header"):
                with st.container(width="content", gap=None):
                    st.subheader(":red[:material/error:] Cần xử lý gấp")
                    st.caption("Feedback có điểm sentiment thấp nhất")
                st.button("Xem tất cả", type="tertiary", icon=":material/arrow_forward:",
                          icon_position="right", on_click=go, args=(PAGES[3],))
            urgent = sorted((r for r in rows if r[4] == "Negative"), key=lambda r: (r[5] is None, r[5]))[:5]
            if not urgent:
                st.caption("Không có feedback negative trong kỳ này.")
            for r in urgent:
                topics = "".join(
                    f'<span class="urgent-topic" data-topic="{escape(topic)}">{escape(topic)}</span>'
                    for topic in r[6].split(", ")
                )
                score = "—" if r[5] is None else str(r[5]).replace("-", "−")
                with st.container(horizontal=True, vertical_alignment="center", key="urgent_row_" + r[0]):
                    st.html(f'<div class="urgent-fields"><b>{escape(r[0])}</b><span class="urgent-module">{escape(r[2])}</span>'
                            f'<span class="urgent-preview">{escape(r[3])}</span><span>{topics}</span>'
                            f'<strong>{escape(score)}</strong></div>')
                    st.button(f"Xem feedback {r[0]}", key="inspect_" + r[0], type="tertiary",
                              icon=":material/chevron_right:", on_click=open_feedback, args=(r[0], go))


def open_feedback(identifier, go):
    st.session_state.selected = identifier
    go(PAGES[3])
