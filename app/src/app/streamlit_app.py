from collections import Counter
from datetime import UTC, datetime
from html import escape
from pathlib import Path

import streamlit as st

from app.admin_filters import PERIODS, filter_records
from app.auth_client import ApiError, SessionExpired
from app.feedback_time import age_label
from app.navigation import (
    AI_MODELS, DASHBOARD, FEEDBACK_DETAIL, IMPORT_DATA, LOGIN, MY_FEEDBACK, ROLE_MENUS, SUBMIT_FEEDBACK,
)
from app.review_data import (
    COLUMNS, MODULE_ORDER, TOPIC_HINTS, TOPIC_LABELS, admin_rows, module_label, module_option, ordered_reviews,
    spreadsheet_csv_bytes,
)
from app.session_ui import api_request, restore_account, sign_in, sign_out

SHOW_ADMIN_SIDEBAR_ACTIONS = False

st.set_page_config(page_title="AIO · Student Feedback Analyser", page_icon=":material/forum:", layout="wide", initial_sidebar_state=252)
st.html(Path(__file__).with_name("theme.css"))
s = st.session_state
s.setdefault("page", LOGIN)
s.setdefault("selected", None)
s.setdefault("scope", "Tất cả")


def go(page):
    if page != FEEDBACK_DETAIL:
        s.selected = None
    s.page = page


def nav(label, target, icon):
    st.button(label, key="nav_" + label, icon=f":material/{icon}:", type="primary" if s.page == target else "tertiary",
              width="stretch", on_click=go, args=(target,))


def send_feedback():
    try:
        api_request("POST", "/reviews", json={"module_type": s.course, "review_text": s.message.strip()})
    except SessionExpired:
        return
    except ApiError as exc:
        s.submit_error = str(exc)
        return
    s.message = ""
    s.sent = True


def brand():
    st.html('<div class="aio-brand"><i>A</i><div><b>AIO VIET NAM</b><small>Student Feedback Analyser</small></div></div>')


def user_initials(name):
    parts = [part for part in name.split("@", 1)[0].replace(".", " ").replace("_", " ").replace("-", " ").split() if part]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (parts[0][:2] if parts else "?").upper()


try:
    account = restore_account()
except SessionExpired:
    st.rerun()
except ApiError as exc:
    st.error(str(exc))
    st.button("Thử lại")
    st.button("Đăng xuất", on_click=sign_out)
    st.stop()
student = account.get("role") == "user"
menu = ROLE_MENUS.get(account.get("role"), {})
if s.page not in menu:
    s.page = next(iter(menu), LOGIN)
page = s.page
if page != LOGIN:
    with st.sidebar, st.container(key="side_rail", gap=None):
        brand()
        display_name = account["username"]
        role_label = "Student" if student else "Admin"
        st.html(
            f'<div class="rail-user"><b>{escape(user_initials(display_name))}</b>'
            f'<div><strong>{escape(display_name)}</strong><small>{role_label}</small></div>'
            f'<span>···</span></div>'
        )
        st.html('<div class="rail-label">MENU</div>')
        with st.container(key="rail_menu", gap=None):
            for target, (label, icon) in menu.items():
                nav(label, target, icon)
            if not student and SHOW_ADMIN_SIDEBAR_ACTIONS:
                sidebar_export = st.empty()
                with st.popover("Quản lý", icon=":material/settings:", type="tertiary", width="stretch"):
                    st.checkbox("Hiện cảnh báo feedback cần xử lý gấp", value=True, key="alerts", persist_state="session")
        if not student:
            with st.container(key="rail_scope", gap=None):
                st.html('<div class="rail-label">PHẠM VI</div>')
                st.selectbox("Tất cả dữ liệu", ["Tất cả", *MODULE_ORDER], format_func=module_label, key="scope", persist_state="session")
                rail_counts = st.empty()
        with st.container(key="rail_footer"):
            st.button("Đăng xuất", icon=":material/logout:", on_click=sign_out, width="stretch", type="tertiary")

if page == LOGIN:
    from app.login import render_login

    render_login(brand, sign_in)
    st.stop()

try:
    if student:
        reviews = ordered_reviews(api_request("GET", "/reviews/me"))
    else:
        params = {} if s.scope == "Tất cả" else {"module_type": s.scope}
        records = admin_rows(api_request("GET", "/admin/reviews", params=params))
        s.updated = datetime.now().strftime("%H:%M")
except SessionExpired:
    st.rerun()
except ApiError as exc:
    st.title(page)
    st.error(str(exc))
    st.button("Thử lại")
    st.stop()

if page == SUBMIT_FEEDBACK:
    with st.container(key="submit_page"):
        st.title(page, width="stretch")
        st.write("Góp ý của bạn giúp AIO tốt hơn.")
        submit_error = s.pop("submit_error", None)
        if submit_error:
            st.error(submit_error)
        if s.pop("sent", False):
            st.success("Góp ý của bạn đã được lưu vào lịch sử.", title="Đã gửi feedback. Cảm ơn bạn!", icon=":material/check_circle:")
        with st.container(border=True, key="student_form"):
            with st.container(horizontal=True, vertical_alignment="center", key="feedback_heading"):
                st.markdown(":material/chat:", width="content")
                st.html('<div class="feedback-heading-text"><strong>Chia sẻ góp ý của bạn</strong>'
                        '<small>Mọi ý kiến đều giúp trải nghiệm học tập tốt hơn.</small></div>')
            st.selectbox("Phạm vi *", MODULE_ORDER, format_func=module_option, key="course")
            hints = "".join(f"<span>{escape(label)}</span>" for label in TOPIC_HINTS)
            st.html(f'<div class="topic-hints">Bạn có thể góp ý về: {hints}</div>')
            message = st.text_area("Feedback *", key="message", height=165, placeholder="Ví dụ: Mentor support nhiệt tình nhưng deadline bài tập hơi gấp…")
            words = len(message.split())
            st.html(f'<div class="feedback-help"><span>Tiếng Việt có/không dấu và tiếng Anh đều được.</span>'
                    f'<span class="{"ready" if words >= 5 else ""}">{words} từ · tối thiểu 5 từ</span></div>')
            st.button("Gửi feedback", icon=":material/send:", disabled=words < 5, type="primary", on_click=send_feedback, key="submit_feedback")
        with st.container(horizontal=True, vertical_alignment="bottom"):
            with st.container(width="stretch", gap=None):
                st.subheader("Gần đây", anchor="recent")
                st.caption("Những feedback bạn vừa gửi")
            st.button(
                "Xem tất cả →",
                type="tertiary",
                key="history_toggle",
                on_click=go,
                args=(MY_FEEDBACK,),
            )
        now = datetime.now(UTC)
        recent = [item for item in reviews if datetime.fromisoformat(item["timestamp"]) <= now][:3]
        if recent:
            recent_cols = st.columns(3)
            for index, item in enumerate(recent):
                with recent_cols[index].container(border=True, key=f"recent_card_{index}"):
                    st.badge(module_label(item["module_type"]), color="green")
                    st.html(f'<p class="recent-message">{escape(item["review_text"])}</p>')
                    st.caption(f':material/schedule: {age_label(item["timestamp"], now)}')
        else:
            st.caption("Chưa có feedback gần đây.")
    st.stop()

if page == MY_FEEDBACK:
    from app.my_feedback import render_my_feedback
    render_my_feedback(reviews, go)
    st.stop()


def render_scope_counts(rows):
    if SHOW_ADMIN_SIDEBAR_ACTIONS:
        sidebar_export.download_button("Xuất báo cáo", spreadsheet_csv_bytes(COLUMNS, rows), "feedback.csv", "text/csv",
                                       icon=":material/download:", type="tertiary", width="stretch")
    counts = Counter(row[2] for row in rows)
    with rail_counts.container():
        st.html(f'<small class="rail-total">{len(rows)} feedback</small>')
        colors = ("#139b4a", "#2878d0", "#7a5bd0", "#ca8520")
        lines = "".join(
            f'<li><i style="background:{colors[index % len(colors)]}"></i>{escape(module_option(module))}'
            f'<b>{counts[module]}</b></li>'
            for index, module in enumerate(MODULE_ORDER)
        )
        st.html(f'<ul class="rail-scopes">{lines}</ul>')

if page == IMPORT_DATA:
    from app.import_view import render_import
    render_scope_counts(records)
    render_import(account["id"])
    st.stop()

if page == AI_MODELS:
    from app.ai_models_view import render_ai_models
    render_scope_counts(records)
    render_ai_models()
    st.stop()

header, actions = st.columns([3, 2], vertical_alignment="center")
header.title(page)
header_count = header.empty()
with actions.container(horizontal=True, horizontal_alignment="right"):
    if page == DASHBOARD:
        st.button("Làm mới", icon=":material/refresh:")
    export_slot = st.empty()

def reset_filters():
    for key in ["topic", "sentiment", "query", "period", "fb_topic", "fb_sentiment", "fb_query", "fb_period", "scope", "urgent_only", "fb_page"]:
        s.pop(key, None)

if page == DASHBOARD:
    with st.container(border=True, horizontal=True, vertical_alignment="bottom"):
        topic = st.selectbox("Chủ đề", ["Tất cả", *TOPIC_LABELS.values()], key="topic", persist_state="session")
        sentiment = st.selectbox("Sentiment", ["Tất cả", "Positive", "Neutral", "Negative"], key="sentiment", persist_state="session")
        period = st.selectbox("Kỳ", list(PERIODS), key="period", persist_state="session")
        query = st.text_input("Tìm từ khoá", placeholder="Tìm từ khoá...", key="query", persist_state="session").strip().casefold()
        st.button("Xoá lọc", on_click=reset_filters)
else:
    with st.container(border=True, horizontal=True, vertical_alignment="center", key="fb_filter_bar"):
        st.markdown(":material/filter_alt: **Bộ lọc**", width="content")
        topic = st.selectbox(
            "Chủ đề",
            ["Tất cả", *TOPIC_LABELS.values()],
            format_func=lambda v: f"Chủ đề: {v}",
            label_visibility="collapsed",
            key="topic", persist_state="session",
            width=165,
        )
        sentiment = st.selectbox(
            "Sentiment",
            ["Tất cả", "Positive", "Neutral", "Negative"],
            format_func=lambda v: f"Sentiment: {v}",
            label_visibility="collapsed",
            key="sentiment", persist_state="session",
            width=185,
        )
        period = st.selectbox(
            "Kỳ",
            list(PERIODS),
            label_visibility="collapsed",
            key="period", persist_state="session",
            width=165,
        )
        query = st.text_input(
            "Tìm trong feedback",
            placeholder="Tìm trong feedback...",
            icon=":material/search:",
            label_visibility="collapsed",
            key="query", persist_state="session",
        ).strip().casefold()
        result_count = st.empty()
        if period != next(iter(PERIODS)) or topic != "Tất cả" or sentiment != "Tất cả" or query or s.scope != "Tất cả" or s.get("urgent_only"):
            st.button("Xoá lọc", key="fb_reset_filters", type="tertiary", on_click=reset_filters)

rows = filter_records(records, period, s.scope, topic, sentiment, query,
                      urgent=page == FEEDBACK_DETAIL and s.get("urgent_only", False))
render_scope_counts(rows)
caption = f"Đang xem: {module_label(s.scope)} · {len(rows)} feedback"
if page == DASHBOARD:
    caption += f" · cập nhật lúc {s.updated}"
else:
    result_count.caption(f"{len(rows)} kết quả", width="content")
header_count.caption(caption)
export_slot.download_button(
    "Xuất báo cáo" if page == DASHBOARD else "Xuất CSV",
    spreadsheet_csv_bytes(COLUMNS, rows),
    "aio-feedback.csv",
    "text/csv",
    type="primary" if page == DASHBOARD else "secondary",
    icon=":material/download:",
)
if page == DASHBOARD:
    from app.dashboard import dashboard
    dashboard(
        rows,
        go,
        filters={
            "scope": s.scope,
            "topic": topic,
            "sentiment": sentiment,
            "period": period,
            "query": query,
        },
    )
else:
    from app.feedback import feedback
    feedback(rows, reset_filters=reset_filters)
