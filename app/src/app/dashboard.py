from collections import Counter
from html import escape

import streamlit as st

from app.sample_data import KEYWORDS, PAGES

COLORS = ["#139b4a", "#98a2b3", "#d94b4b"]
SENTIMENTS = ["Positive", "Neutral", "Negative"]


def chart(label, options):
    st.echarts_chart({"animation": False, "color": COLORS, "tooltip": {}, **options}, height=180, alt=label)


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
            st.html(f'<div class="aio-kpi"><small>{escape(label)}</small><strong>{escape(value)}</strong><span>{escape(note)}</span></div>')
    left, right = st.columns([0.85, 1.15])
    with left.container(border=True, key="sentiment_card"):
        st.subheader("Phân bố sentiment")
        st.caption("Tỷ lệ feedback theo sentiment")
        chart("Phân bố sentiment", {"legend": {"bottom": 0}, "title": {"text": str(total), "left": "center", "top": "39%"},
              "series": [{"type": "pie", "center": ["50%", "45%"], "radius": ["47%", "67%"],
                          "label": {"formatter": "{d}%"}, "data": [{"name": k, "value": v} for k, v in zip(SENTIMENTS, counts)]}]})
    with right.container(border=True, key="topic_card"):
        st.subheader("Chủ đề × Sentiment")
        mode = st.segmented_control("Tỷ lệ sentiment theo từng chủ đề", ["%", "Số lượng"], default="%", required=True)
        groups = ["Lecturer", "Curriculum", "Facilities", "Other"]
        matrix = [[sum(r[6] == g and r[4] == k for r in rows) for k in SENTIMENTS] for g in groups]
        if mode == "%":
            matrix = [[67, 19, 14], [42, 17, 41], [51, 21, 28], [48, 34, 18]] if overview else [
                [round(100*v/sum(row)) if sum(row) else 0 for v in row] for row in matrix]
        elif overview:
            st.caption("Số lượng trong các dòng mẫu")
        chart("Chủ đề × Sentiment", {"grid": {"left": 82, "right": 16, "top": 10, "bottom": 38}, "legend": {"bottom": 0},
              "xAxis": {"type": "value", "show": False}, "yAxis": {"type": "category", "inverse": True, "data": ["Giảng viên", "Nội dung", "Cơ sở", "Khác"]},
              "series": [{"name": k, "type": "bar", "stack": "all", "barMaxWidth": 22, "data": [r[i] for r in matrix]} for i,k in enumerate(SENTIMENTS)]})
    left, right = st.columns([0.85, 1.15])
    with left.container(border=True, key="trend_card"):
        st.subheader("Xu hướng sentiment")
        unit = st.segmented_control("% Negative theo thời gian", ["Tuần", "Tháng"], default="Tuần", required=True)
        labels, values = ["01/11", "08/11", "15/11", "22/11", "29/11"], [16, 15, 20, 17, 23]
        if not overview or unit == "Tháng":
            dated = [r for r in rows if "/" in r[1]]
            bucket = lambda r: r[1][:5] if unit == "Tuần" else r[1][3:5]
            labels = sorted({bucket(r) for r in dated})
            values = [round(100 * sum(r[4] == "Negative" for r in dated if bucket(r) == k) / sum(bucket(r) == k for r in dated)) for k in labels]
        chart("Xu hướng negative", {"color": ["#d94b4b"], "xAxis": {"type": "category", "data": labels}, "yAxis": {"type": "value", "axisLabel": {"formatter": "{value}%"}},
              "series": [{"type": "line", "smooth": True, "areaStyle": {"opacity": 0.12}, "data": values}]})
    with right.container(border=True, key="keyword_card"):
        st.subheader("Top từ khoá")
        st.caption("Xuất hiện nhiều trong feedback negative")
        for word, count in KEYWORDS.items():
            value = count if overview else sum(word in r[3].casefold() for r in rows if r[4] == "Negative")
            st.progress(value / (312 if overview else max(len(rows), 1)), text=f"{word}　{value}")
    if st.session_state.get("alerts", True):
        with st.container(border=True):
            st.subheader("Cần xử lý gấp")
            st.caption("Feedback có điểm sentiment thấp nhất")
            for r in sorted((r for r in rows if r[4] == "Negative"), key=lambda r: r[5])[:2]:
                st.text(f"{r[0]}　{r[2]}　{r[3]}　{r[6]}　{r[5]}")
            st.button("Xem tất cả", on_click=go, args=(PAGES[3],))
