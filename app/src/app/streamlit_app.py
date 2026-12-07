from datetime import datetime
from html import escape
from pathlib import Path

import os

import httpx
import streamlit as st

from app.sample_data import COLUMNS, KEYWORDS, MODULES, PAGES, RECENT, ROWS, TOPIC_HINTS, TOPIC_LABELS, csv_bytes

SHOW_ADMIN_SIDEBAR_ACTIONS = False

st.set_page_config(page_title="AIO · Student Feedback Analyser", page_icon=":material/forum:", layout="wide", initial_sidebar_state=252)
st.html(Path(__file__).with_name("theme.css"))
s = st.session_state
s.setdefault("page", PAGES[0])
s.setdefault("recent", [item.copy() for item in RECENT])
s.setdefault("next_fb_id", len(RECENT) + 1)
s.setdefault("records", [r.copy() for r in ROWS])
s.setdefault("updated", "09:20")
s.setdefault("selected", None)
s.setdefault("scope", "Tất cả")


def go(page):
    if page != PAGES[3]:
        s.selected = None
        s.fb_editing = False
    s.page = page


def sign_in():
    username = s.username.strip()
    password = s.pop("login_password", "")
    if not username or not password:
        s.login_error = "Vui lòng nhập tên đăng nhập và mật khẩu."
        return
    try:
        response = httpx.get(
            os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/") + "/auth/me",
            auth=(username, password), timeout=5,
        )
        if response.status_code in (401, 403):
            s.login_error = "Tên đăng nhập hoặc mật khẩu không đúng."
            return
        response.raise_for_status()
        account = response.json()["data"]
        if account["role"] not in ("user", "admin") or not isinstance(account["username"], str):
            raise ValueError("Invalid account")
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        s.login_error = "Không thể xác thực tài khoản. Vui lòng thử lại."
        return
    s.clear()
    s.account = {"username": account["username"], "role": account["role"]}


def sign_out():
    s.clear()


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
            "age": "Vừa xong",
            "hours_ago": 0,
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
allowed = (PAGES[1], PAGES[5]) if student else (PAGES[2], PAGES[3], PAGES[4])
if account.get("role") not in ("user", "admin"):
    s.page = PAGES[0]
elif s.page not in allowed:
    s.page = allowed[0]
page = s.page
if page != PAGES[0]:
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
            if student:
                nav("Gửi feedback", PAGES[1], "send")
                nav("Feedback của tôi", PAGES[5], "forum")
            else:
                for label, target, icon in [("Dashboard", PAGES[2], "dashboard"), ("Feedback chi tiết", PAGES[3], "forum"),
                                            ("Import / Phân tích nhanh", PAGES[4], "upload_file")]:
                    nav(label, target, icon)
                if SHOW_ADMIN_SIDEBAR_ACTIONS:
                    st.download_button("Xuất báo cáo", csv_bytes(COLUMNS, s.records), "feedback.csv", "text/csv",
                                       icon=":material/download:", type="tertiary", width="stretch")
                    with st.popover("Quản lý", icon=":material/settings:", type="tertiary", width="stretch"):
                        st.checkbox("Hiện cảnh báo feedback cần xử lý gấp", value=True, key="alerts", persist_state="session")
        if not student:
            with st.container(key="rail_scope", gap=None):
                st.html('<div class="rail-label">PHẠM VI</div>')
                st.selectbox("Tất cả dữ liệu", ["Tất cả", *MODULES], key="scope", persist_state="session")
                counts = {"Chung": 426, "M01": 245, "M02": 189, "M03": 312}
                total = "3.245" if s.scope == "Tất cả" else str(counts[s.scope])
                st.html(f'<small class="rail-total">{total} feedback</small>')
                lines = "".join(
                    f'<li><i style="background:{color}"></i>{module if module == "Chung" else module + " · " + MODULES[module]}<b>{count}</b></li>'
                    for (module, count), color in zip(counts.items(), ["#139b4a", "#2878d0", "#7a5bd0", "#ca8520"])
                )
                st.html(f'<ul class="rail-scopes">{lines}</ul>')
        with st.container(key="rail_footer"):
            st.button("Đăng xuất", icon=":material/logout:", on_click=sign_out, width="stretch", type="tertiary")

if page == PAGES[0]:
    art, form = st.columns(2, vertical_alignment="center")
    with art.container(border=True, key="login_art"):
        brand()
        st.badge("AI-powered insights", color="green")
        st.html("<h2>Lắng nghe học viên.<br>Cải thiện mỗi ngày.</h2>")
        st.write("Biến mọi góp ý thành những tín hiệu rõ ràng để xây dựng trải nghiệm học tập tốt hơn.")
        st.markdown("> mentor support nhiệt tình nhưng :red-background[deadline gấp quá]")
        st.markdown(":red-badge[↓ Negative · −2.5]　:violet-badge[Curriculum]")
        st.caption("Ẩn danh và bảo mật cho mọi học viên")
    with form.form("login"):
        st.caption("CHÀO MỪNG TRỞ LẠI")
        st.title("Đăng nhập")
        st.write("Sử dụng tài khoản AIO của bạn để tiếp tục.")
        st.text_input("Tên đăng nhập", key="username", autocomplete="username")
        st.text_input("Mật khẩu", key="login_password", type="password", autocomplete="current-password")
        st.form_submit_button("Đăng nhập", type="primary", width="stretch", on_click=sign_in)
        if s.get("login_error"):
            st.error(s.login_error)
        st.caption("Quên mật khẩu? Chưa có tài khoản? Liên hệ ban điều phối AIO.")
    st.stop()

if page == PAGES[1]:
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
                args=(PAGES[5],),
            )
        for index, item in enumerate(s.recent[:3]):
            if index % 3 == 0:
                recent_cols = st.columns(3)
            with recent_cols[index % 3].container(border=True, key=f"recent_card_{index}"):
                st.badge(item["module"], color="green")
                st.html(f'<p class="recent-message">{escape(item["message"])}</p>')
                st.caption(f":material/schedule: {item['age']}")
    st.stop()

if page == PAGES[5]:
    from app.my_feedback import render_my_feedback
    render_my_feedback(go)
    st.stop()

if page == PAGES[4]:
    from app.import_view import render_import
    render_import()
    st.stop()

header, actions = st.columns([3, 2], vertical_alignment="center")
header.title(page)
if page == PAGES[2]:
    header.caption(f"Đang xem: {s.scope} · 3.245 feedback · cập nhật lúc {s.updated}")
else:
    header.caption(f"Đang xem: **{s.scope}** · {len(s.records)} feedback")
with actions.container(horizontal=True, horizontal_alignment="right"):
    if page == PAGES[2]:
        st.button("Làm mới", icon=":material/refresh:", on_click=lambda: s.update(updated=datetime.now().strftime("%H:%M")))
    export_slot = st.empty()

def reset_filters():
    for key in ["topic", "sentiment", "query", "period", "fb_topic", "fb_sentiment", "fb_query", "fb_period", "scope", "urgent_only", "fb_page"]:
        s.pop(key, None)

if page == PAGES[2]:
    with st.container(border=True, horizontal=True, vertical_alignment="bottom"):
        topic = st.selectbox("Chủ đề", ["Tất cả", *TOPIC_LABELS.values()], key="topic")
        sentiment = st.selectbox("Sentiment", ["Tất cả", "Positive", "Neutral", "Negative"], key="sentiment")
        period = st.selectbox("Kỳ", ["30 ngày gần nhất", "7 ngày gần nhất", "90 ngày gần nhất"], key="period")
        query = st.text_input("Tìm từ khoá", placeholder="Tìm từ khoá...", key="query").strip().casefold()
        st.button("Xoá lọc", on_click=reset_filters)
    rows = [r for r in s.records if s.scope in ("Tất cả", r[2]) and sentiment in ("Tất cả", r[4])
            and topic in ("Tất cả", r[6]) and (not query or query in " ".join(map(str, r)).casefold())]
else:
    with st.container(border=True, horizontal=True, vertical_alignment="center", key="fb_filter_bar"):
        st.markdown(":material/filter_alt: **Bộ lọc**", width="content")
        topic = st.selectbox(
            "Chủ đề",
            ["Tất cả", *TOPIC_LABELS.values()],
            format_func=lambda v: f"Chủ đề: {v}",
            label_visibility="collapsed",
            key="fb_topic",
            width=165,
        )
        sentiment = st.selectbox(
            "Sentiment",
            ["Tất cả", "Positive", "Neutral", "Negative"],
            format_func=lambda v: f"Sentiment: {v}",
            label_visibility="collapsed",
            key="fb_sentiment",
            width=185,
        )
        period = st.selectbox(
            "Kỳ",
            ["30 ngày gần nhất", "7 ngày gần nhất", "90 ngày gần nhất"],
            label_visibility="collapsed",
            key="fb_period",
            width=165,
        )
        query = st.text_input(
            "Tìm trong feedback",
            placeholder="Tìm trong feedback...",
            icon=":material/search:",
            label_visibility="collapsed",
            key="fb_query",
        ).strip().casefold()
        rows = [r for r in s.records if s.scope in ("Tất cả", r[2]) and sentiment in ("Tất cả", r[4])
                and topic in ("Tất cả", r[6]) and (not query or query in " ".join(map(str, r)).casefold())]
        display_count = sum(r[4] == "Negative" for r in rows) if s.get("urgent_only") else len(rows)
        st.caption(f"{display_count} kết quả", width="content")
        if topic != "Tất cả" or sentiment != "Tất cả" or query or s.scope != "Tất cả" or s.get("urgent_only"):
            st.button("Xoá lọc", key="fb_reset_filters", type="tertiary", on_click=reset_filters)

export_rows = [r for r in rows if r[4] == "Negative"] if (page == PAGES[3] and s.get("urgent_only")) else rows
export_slot.download_button(
    "Xuất báo cáo" if page == PAGES[2] else "Xuất CSV",
    csv_bytes(COLUMNS, export_rows),
    "aio-feedback.csv",
    "text/csv",
    type="primary" if page == PAGES[2] else "secondary",
    icon=":material/download:",
)
if page == PAGES[2]:
    from app.dashboard import dashboard
    dashboard(rows, False, go)
else:
    from app.feedback import feedback
    feedback(rows, reset_filters=reset_filters)
