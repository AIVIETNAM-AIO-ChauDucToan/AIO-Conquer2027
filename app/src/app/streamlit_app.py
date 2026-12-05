from datetime import datetime
from pathlib import Path

import streamlit as st

from app.sample_data import COLUMNS, KEYWORDS, MODULES, PAGES, RECENT, ROWS, csv_bytes

st.set_page_config(page_title="AIO · Student Feedback Analyser", page_icon=":material/forum:", layout="wide", initial_sidebar_state=252)
st.html(Path(__file__).with_name("theme.css"))
s = st.session_state
s.setdefault("page", PAGES[2])
s.setdefault("recent", list(RECENT))
s.setdefault("records", [r.copy() for r in ROWS])
s.setdefault("updated", "09:20")
s.setdefault("selected", ROWS[0][0])
s.setdefault("scope", "Tất cả")


def go(page):
    s.page = page


def nav(label, target, icon):
    st.button(label, key="nav_" + label, icon=f":material/{icon}:", type="primary" if s.page == target else "tertiary",
              width="stretch", on_click=go, args=(target,))


def send_feedback():
    s.recent.insert(0, (s.course, s.message.strip(), "Vừa xong"))
    s.message = ""
    s.sent = True


def brand():
    st.html('<div class="aio-brand"><i>A</i><div><b>AIO VIET NAM</b><small>Student Feedback Analyser</small></div></div>')


page = s.page
if page != PAGES[0]:
    with st.sidebar, st.container(key="side_rail", gap=None):
        brand()
        student = page == PAGES[1]
        initials, name, role = ("AT", "An Trần", "Student") if student else ("HL", "Huyền Lê Diễm", "Admin")
        st.html(f'<div class="rail-user"><b>{initials}</b><div><strong>{name}</strong><small>{role}</small></div><span>···</span></div>')
        st.html('<div class="rail-label">MENU</div>')
        with st.container(key="rail_menu", gap=None):
            if student:
                nav("Gửi feedback", PAGES[1], "send")
                st.markdown("[:material/forum:　Feedback của tôi](#recent)")
            else:
                for label, target, icon in [("Dashboard", PAGES[2], "dashboard"), ("Feedback chi tiết", PAGES[3], "forum"),
                                            ("Import / Phân tích nhanh", PAGES[4], "upload_file")]:
                    nav(label, target, icon)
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
            nav("Đăng xuất", PAGES[0], "logout")

with st.container(horizontal=True, vertical_alignment="center", key="screen_picker"):
    st.html('<span class="picker-label">5 màn hình chính</span>', width="content")
    for number, name in enumerate(PAGES, 1):
        st.button(f"{number:02}　{name}", key=f"screen{number}", type="primary" if page == name else "secondary", on_click=go, args=(name,))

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
        st.text_input("Tên đăng nhập", value="huyen.le")
        st.text_input("Mật khẩu", value="password", type="password")
        st.checkbox("Ghi nhớ đăng nhập", True)
        st.form_submit_button("Đăng nhập", type="primary", width="stretch", on_click=go, args=(PAGES[2],))
        st.caption("Quên mật khẩu? Chưa có tài khoản? Liên hệ ban điều phối AIO.")
    st.stop()

if page == PAGES[1]:
    with st.container(key="submit_page"):
        st.title(page)
        st.write("Góp ý của bạn giúp AIO tốt hơn. **Admin không thấy tên bạn.**　:green-badge[Luôn ẩn danh]")
        if s.pop("sent", False):
            st.success("Đã gửi feedback. Cảm ơn bạn!")
        with st.container(border=True):
            st.subheader("Chia sẻ góp ý của bạn")
            st.caption("Mọi ý kiến đều giúp trải nghiệm học tập tốt hơn.")
            st.selectbox("Phạm vi *", ["M01", "Chung", "M02", "M03"], format_func=lambda m: f"{m} – {MODULES[m]}", key="course")
            st.pills("Bạn có thể góp ý về", ["Giảng viên / Mentor", "Nội dung / Bài tập", "Cơ sở / Nền tảng"])
            message = st.text_area("Feedback *", key="message", height=150, placeholder="Ví dụ: Mentor support nhiệt tình nhưng deadline bài tập hơi gấp…")
            words = len(message.split())
            st.caption(f"Tiếng Việt có/không dấu và tiếng Anh đều được.　{words} từ · tối thiểu 5 từ")
            st.button("Gửi feedback", icon=":material/send:", disabled=words < 5, type="primary", on_click=send_feedback)
        st.subheader("Gần đây", anchor="recent")
        for index, (module, message, age) in enumerate(s.recent):
            if index % 3 == 0:
                recent_cols = st.columns(3)
            with recent_cols[index % 3].container(border=True):
                st.badge(module)
                st.text(message)
                st.caption(age)
    st.stop()

if page == PAGES[4]:
    from app.import_view import render_import
    render_import()
    st.stop()

header, actions = st.columns([3, 2], vertical_alignment="center")
header.title(page)
header.caption(f"Đang xem: {s.scope} · 3.245 feedback · cập nhật lúc {s.updated}")
with actions.container(horizontal=True):
    if page == PAGES[2]:
        st.button("Làm mới", icon=":material/refresh:", on_click=lambda: s.update(updated=datetime.now().strftime("%H:%M")))
    export_slot = st.empty()

def reset_filters():
    for key in ["topic", "sentiment", "query", "period", "scope"]:
        s.pop(key, None)

with st.container(border=True, horizontal=True, vertical_alignment="bottom"):
    topic = st.selectbox("Chủ đề", ["Tất cả", "Lecturer", "Curriculum", "Facilities", "Other"], key="topic")
    sentiment = st.selectbox("Sentiment", ["Tất cả", "Positive", "Neutral", "Negative"], key="sentiment")
    period = st.selectbox("Kỳ", ["30 ngày gần nhất", "7 ngày gần nhất", "90 ngày gần nhất"], key="period")
    query = st.text_input("Tìm từ khoá", placeholder="Tìm từ khoá...", key="query").strip().casefold()
    st.button("Xoá lọc", on_click=reset_filters)

rows = [r for r in s.records if s.scope in ("Tất cả", r[2]) and sentiment in ("Tất cả", r[4])
        and topic in ("Tất cả", r[6]) and (not query or query in " ".join(map(str, r)).casefold())]
export_slot.download_button("Xuất báo cáo" if page == PAGES[2] else "Xuất CSV", csv_bytes(COLUMNS, rows),
                            "aio-feedback.csv", "text/csv", type="primary", icon=":material/download:")
if page == PAGES[2]:
    from app.dashboard import dashboard
    dashboard(rows, len(rows) == len(ROWS) and s.records == ROWS and period == "30 ngày gần nhất"
              and not query and topic == sentiment == s.scope == "Tất cả", go)
else:
    from app.feedback import feedback
    feedback(rows)
