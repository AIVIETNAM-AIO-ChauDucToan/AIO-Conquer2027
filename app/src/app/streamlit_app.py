from datetime import datetime
from html import escape
from pathlib import Path

import streamlit as st

from app.admin_filters import PERIODS, filter_records, sample_records
from app.auth_client import SignInError, authenticate
from app.feedback_time import age_label, elapsed_since, initialize_recent, utc_now
from app.navigation import DASHBOARD, FEEDBACK_DETAIL, IMPORT_DATA, LOGIN, MY_FEEDBACK, ROLE_MENUS, SUBMIT_FEEDBACK
from app.sample_data import COLUMNS, MODULES, RECENT, ROWS, TOPIC_HINTS, TOPIC_LABELS, csv_bytes

SHOW_ADMIN_SIDEBAR_ACTIONS = False

st.set_page_config(page_title="AIO · Student Feedback Analyser", page_icon=":material/forum:", layout="wide", initial_sidebar_state=252)
st.html(Path(__file__).with_name("theme.css"))
s = st.session_state
s.setdefault("page", LOGIN)
initialize_recent(s)
s.setdefault("next_fb_id", len(RECENT) + 1)
if "records" not in s:
    s.records = sample_records(ROWS)
s.setdefault("updated", "09:20")
s.setdefault("selected", None)
s.setdefault("scope", "Tất cả")


def go(page):
    if page != FEEDBACK_DETAIL:
        s.selected = None
        s.fb_editing = False
    s.page = page


def sign_in():
    email = s.login_email.strip()
    password = s.pop("login_password", "")
    if not email or not password:
        s.login_error = "Vui lòng nhập email và mật khẩu."
        return
    try:
        account = authenticate(email, password)
    except SignInError as exc:
        s.login_error = str(exc)
        return
    remembered_email = email if s.remember_login else ""
    s.clear()
    s.remembered_email = remembered_email
    s.account = account


def sign_out():
    remembered_email = s.get("remembered_email", "")
    s.clear()
    s.remembered_email = remembered_email


def nav(label, target, icon):
    st.button(label, key="nav_" + label, icon=f":material/{icon}:", type="primary" if s.page == target else "tertiary",
              width="stretch", on_click=go, args=(target,))


def send_feedback():
    s.recent.insert(
        0,
        {
            "id": f"fb-{s.next_fb_id}",
            "module": s.course,
            "message": s.message.strip(),
            "created_at": utc_now(),
            "edited": False,
        },
    )
    s.next_fb_id += 1
    s.message = ""
    s.sent = True


def brand():
    st.html('<div class="aio-brand"><i>A</i><div><b>AIO VIET NAM</b><small>Student Feedback Analyser</small></div></div>')


def user_initials(name):
    parts = [part for part in name.split("@", 1)[0].replace(".", " ").replace("_", " ").replace("-", " ").split() if part]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (parts[0][:2] if parts else "?").upper()


account = s.get("account") or {}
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
                st.selectbox("Tất cả dữ liệu", ["Tất cả", *MODULES], key="scope", persist_state="session")
                rail_counts = st.empty()
        with st.container(key="rail_footer"):
            st.button("Đăng xuất", icon=":material/logout:", on_click=sign_out, width="stretch", type="tertiary")

if page == LOGIN:
    from app.login import render_login

    render_login(brand, sign_in)
    st.stop()

if page == SUBMIT_FEEDBACK:
    with st.container(key="submit_page"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.title(page, width="stretch")
            st.badge("Luôn ẩn danh", color="green", icon=":material/verified_user:")
        st.write("Góp ý của bạn giúp AIO tốt hơn. **Bạn cứ thoải mái chia sẻ nhé, mọi góp ý của bạn đều ẩn danh.**")
        if s.pop("sent", False):
            st.success("Góp ý của bạn đã được ghi nhận ẩn danh.", title="Đã gửi feedback. Cảm ơn bạn!", icon=":material/check_circle:")
        with st.container(border=True, key="student_form"):
            with st.container(horizontal=True, vertical_alignment="center", key="feedback_heading"):
                st.markdown(":material/chat:", width="content")
                st.html('<div class="feedback-heading-text"><strong>Chia sẻ góp ý của bạn</strong>'
                        '<small>Mọi ý kiến đều giúp trải nghiệm học tập tốt hơn.</small></div>')
            st.selectbox("Phạm vi *", ["M01", "Chung", "M02", "M03"], format_func=lambda m: f"{m} – {MODULES[m]}", key="course")
            hints = "".join(f"<span>{escape(label)}</span>" for label in TOPIC_HINTS)
            st.html(f'<div class="topic-hints">Bạn có thể góp ý về: {hints}</div>')
            message = st.text_area("Feedback *", key="message", height=165, placeholder="Ví dụ: Mentor support nhiệt tình nhưng deadline bài tập hơi gấp…")
            words = len(message.split())
            st.html(f'<div class="feedback-help"><span>Tiếng Việt có/không dấu và tiếng Anh đều được.</span>'
                    f'<span class="{"ready" if words >= 5 else ""}">{words} từ · tối thiểu 5 từ</span></div>')
            st.button("Gửi feedback", icon=":material/send:", disabled=words < 5, type="primary", on_click=send_feedback)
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
        now = utc_now()
        for index, item in enumerate(s.recent[:3]):
            if index % 3 == 0:
                recent_cols = st.columns(3)
            with recent_cols[index % 3].container(border=True, key=f"recent_card_{index}"):
                st.badge(item["module"], color="green")
                st.html(f'<p class="recent-message">{escape(item["message"])}</p>')
                st.caption(f":material/schedule: {age_label(elapsed_since(item, now))}")
    st.stop()

if page == MY_FEEDBACK:
    from app.my_feedback import render_my_feedback
    render_my_feedback(go)
    st.stop()

def render_scope_counts(rows):
    if SHOW_ADMIN_SIDEBAR_ACTIONS:
        sidebar_export.download_button("Xuất báo cáo", csv_bytes(COLUMNS, rows), "feedback.csv", "text/csv",
                                       icon=":material/download:", type="tertiary", width="stretch")
    counts = {module: sum(row[2] == module for row in rows) for module in MODULES}
    with rail_counts.container():
        st.html(f'<small class="rail-total">{len(rows)} feedback</small>')
        lines = "".join(
            f'<li><i style="background:{color}"></i>{module if module == "Chung" else module + " · " + MODULES[module]}<b>{count}</b></li>'
            for (module, count), color in zip(counts.items(), ["#139b4a", "#2878d0", "#7a5bd0", "#ca8520"])
        )
        st.html(f'<ul class="rail-scopes">{lines}</ul>')

if page == IMPORT_DATA:
    from app.import_view import render_import
    render_scope_counts([r for r in s.records if s.scope in ("Tất cả", r[2])])
    render_import()
    st.stop()

header, actions = st.columns([3, 2], vertical_alignment="center")
header.title(page)
header_count = header.empty()
with actions.container(horizontal=True, horizontal_alignment="right"):
    if page == DASHBOARD:
        st.button("Làm mới", icon=":material/refresh:", on_click=lambda: s.update(updated=datetime.now().strftime("%H:%M")))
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

rows = filter_records(s.records, period, s.scope, topic, sentiment, query,
                      urgent=page == FEEDBACK_DETAIL and s.get("urgent_only", False))
render_scope_counts(rows)
caption = f"Đang xem: {s.scope} · {len(rows)} feedback"
if page == DASHBOARD:
    caption += f" · cập nhật lúc {s.updated}"
else:
    result_count.caption(f"{len(rows)} kết quả", width="content")
header_count.caption(caption)
export_slot.download_button(
    "Xuất báo cáo" if page == DASHBOARD else "Xuất CSV",
    csv_bytes(COLUMNS, rows),
    "aio-feedback.csv",
    "text/csv",
    type="primary" if page == DASHBOARD else "secondary",
    icon=":material/download:",
)
if page == DASHBOARD:
    from app.dashboard import dashboard
    dashboard(rows, go)
else:
    from app.feedback import feedback
    feedback(rows, reset_filters=reset_filters)
