from collections import Counter
from datetime import datetime, timedelta
from html import escape
import re
import unicodedata

import streamlit as st

from app.admin_filters import PERIODS, record_date
from app.auth_client import ApiError, SessionExpired
from app.navigation import FEEDBACK_DETAIL
from app.review_data import TOPIC_LABELS, UNLABELED, module_label
from app.session_ui import api_request

TOPIC_API_VALUES = {label: key for key, label in TOPIC_LABELS.items()}

KEYWORDS = ("deadline", "bài tập", "khó hiểu", "project", "thời gian")
SCORES = {
    "nhiệt tình": 2, "gấp": -2, "hay": 2, "dễ hiểu": 2, "rõ ràng": 2, "khó hiểu": -2,
    "nhanh": 1, "ok": 1, "lag": -2, "yếu": -2, "useful": 2, "helpful": 2, "tốt": 2,
    "tệ": -2, "kém": -2, "chậm": -1, "hữu ích": 2, "good": 2, "bad": -2,
    "thoải mái": 1, "ổn": 1, "chán": -2,
}
TOPIC_TERMS = {
    "Lecturer": ("mentor", "thầy", "cô", "giảng viên", "trợ giảng", "TA", "office hour"),
    "Curriculum": ("deadline", "bài tập", "project", "slide", "giáo trình", "nội dung"),
    "Facility": ("zoom", "wifi", "phòng lab", "phòng học", "cơ sở", "nền tảng"),
}


def fold(word):
    decomposed = unicodedata.normalize("NFD", word.casefold().replace("đ", "d"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


COLORS = ["#139b4a", "#98a2b3", "#d94b4b", "#cbd5e1"]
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
        date = record_date(row[1])
        if date is None:
            continue
        period = date - timedelta(days=date.weekday()) if unit == "Tuần" else date.replace(day=1)
        totals[period] += 1
        negatives[period] += row[4] == "Negative"
    periods = sorted(totals)
    return ([date.strftime("%d/%m" if unit == "Tuần" else "%m/%Y") for date in periods],
            [round(100 * negatives[date] / totals[date], 1) for date in periods])


def _dashboard_filter_params(filters, *, include_query=False):
    if not filters:
        return {}
    params = {}
    scope = filters.get("scope")
    if scope and scope != "Tất cả":
        params["module_type"] = scope
    topic = filters.get("topic")
    if topic in TOPIC_API_VALUES:
        params["topic"] = TOPIC_API_VALUES[topic]
    days = PERIODS.get(filters.get("period"))
    if days is not None:
        params["days"] = days
    if include_query and (query := (filters.get("query") or "").strip()):
        params["query"] = query
    return params


def _fetch_top_keywords(rows, filters, limit=5):
    params = {"limit": limit, "sentiment": "negative", **_dashboard_filter_params(filters)}
    try:
        items = api_request("GET", "/admin/keywords/top", params=params, timeout=15)
    except SessionExpired:
        st.rerun()
    except ApiError:
        return negative_keywords(rows)
    return [(item["term"], int(item["review_count"])) for item in items]


def _fetch_urgent_rows(rows, filters, limit=5):
    if filters and filters.get("sentiment") in ("Positive", "Neutral"):
        return []
    params = {"limit": limit, **_dashboard_filter_params(filters, include_query=True)}
    try:
        items = api_request("GET", "/admin/reviews/urgent", params=params, timeout=15)
    except SessionExpired:
        st.rerun()
    except ApiError:
        local = [r for r in rows if r[4] == "Negative"]
        local.sort(key=lambda r: (r[5] is None, float(r[5]) if r[5] is not None else 0.0))
        return local[:limit]
    return [
        [
            f"#{item['id']}",
            datetime.fromisoformat(item["timestamp"]).strftime("%d/%m/%Y %H:%M"),
            item["module_type"],
            item["review_text"],
            "Negative",
            item.get("sentiment_score"),
            TOPIC_LABELS.get(item["topic"], ""),
            0,
        ]
        for item in items
    ]


def dashboard(rows, go, filters=None):
    counts = [sum(r[4] == name for r in rows) for name in SENTIMENTS]
    total = len(rows)
    pct = lambda n: f"{100 * n / total:.0f}%" if total else "0%"
    complaints = Counter(r[6] for r in rows if r[4] == "Negative" and r[6])
    cards = [
        ("Tổng feedback", str(total), ""),
        ("Positive", pct(counts[0]), str(counts[0])),
        ("Negative", pct(counts[2]), str(counts[2])),
        ("Phàn nàn nhiều nhất", next(iter(dict(complaints.most_common(1))), "—"), ""),
        ("Câu có tiếng Anh", pct(sum(bool(r[7]) for r in rows)), ""),
    ]
    for i, (col, (label, value, note)) in enumerate(zip(st.columns(5), cards)):
        with col.container(border=True, key=f"kpi_{i}"):
            delta, _, detail = note.partition(" · ")
            st.html(f'<div class="aio-kpi"><small>{escape(label)}</small><strong>{escape(value)}</strong><span><b>{escape(delta)}</b> {escape(detail)}</span></div>')
    grid = st.container(key="dashboard_grid")
    with grid.container(border=True, key="sentiment_card"):
        st.subheader("Phân bố sentiment")
        formatted = f"{total:,}".replace(",", ".")
        st.caption(f"{sum(counts):,} feedback đã phân tích".replace(",", "."))
        pie_labels = [*SENTIMENTS, UNLABELED]
        pie_counts = [*counts, total - sum(counts)]
        with st.container(key="sentiment_body"):
            chart("Phân bố sentiment", {
                "title": {"text": formatted, "subtext": "Tổng", "left": "center", "top": "center"},
                "series": [{"type": "pie", "radius": ["59%", "92%"], "label": {"show": False},
                            "stillShowZeroSum": False,
                            "data": [{"name": label, "value": n} for label, n in zip(pie_labels, pie_counts)]}],
            })
            with st.container(key="sentiment_legend"):
                for label, n, color in zip(pie_labels, pie_counts, COLORS):
                    count = f"{n:,}".replace(",", ".")
                    st.html(f'<div class="legend-row"><i style="background:{color}"></i>{label}<b>{pct(n)}</b><small>{count}</small></div>')
    with grid.container(border=True, key="topic_card"):
        with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="topic_header"):
            with st.container(width="content", gap=None):
                st.subheader("Chủ đề × Sentiment")
                st.caption("Tỷ lệ sentiment theo từng chủ đề")
            mode = st.segmented_control("Tỷ lệ sentiment theo từng chủ đề", label_visibility="collapsed", options=["%", "Số lượng"], default="%", required=True)
        groups = list(TOPIC_LABELS.values())
        matrix = [[sum(g in r[6].split(", ") and r[4] == k for r in rows) for k in SENTIMENTS] for g in groups]
        if mode == "%":
            matrix = [
                [round(100*v/sum(row)) if sum(row) else 0 for v in row] for row in matrix]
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
                args=(FEEDBACK_DETAIL,),
            )
        keywords = _fetch_top_keywords(rows, filters, limit=5)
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
                    st.caption("Feedback Negative có điểm cảm xúc thấp nhất")
                st.button("Xem tất cả", type="tertiary", icon=":material/arrow_forward:",
                          icon_position="right", on_click=open_urgent, args=(go,))
            urgent = _fetch_urgent_rows(rows, filters, limit=5)
            if not urgent:
                st.caption("Không có feedback negative trong kỳ này.")
            for r in urgent:
                topics = "".join(
                    f'<span class="urgent-topic" data-topic="{escape(topic)}">{escape(topic)}</span>'
                    for topic in r[6].split(", ") if topic
                )
                score = "—" if r[5] is None else f"{float(r[5]):+.2f}".replace("-", "−")
                with st.container(horizontal=True, vertical_alignment="center", key="urgent_row_" + r[0]):
                    st.html(f'<div class="urgent-fields"><b>{escape(r[0])}</b><span class="urgent-module">{escape(module_label(r[2]))}</span>'
                            f'<span class="urgent-preview">{escape(r[3])}</span><span>{topics}</span>'
                            f'<strong>{escape(score)}</strong></div>')
                    st.button(f"Xem feedback {r[0]}", key="inspect_" + r[0], type="tertiary",
                              icon=":material/chevron_right:", on_click=open_feedback, args=(r[0], go))


def open_feedback(identifier, go):
    st.session_state.selected = identifier
    go(FEEDBACK_DETAIL)


def open_urgent(go):
    st.session_state.urgent_only = True
    go(FEEDBACK_DETAIL)
