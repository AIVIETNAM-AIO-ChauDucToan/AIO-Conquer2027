import csv
import io
from datetime import datetime

import streamlit as st


st.set_page_config(page_title="AIO VIET NAM · Student Feedback Analyser", page_icon="🟢", layout="wide")

SCOPE_TOTALS = {
    "Tất cả": 3245,
    "Chung": 426,
    "M01 · Python cơ bản": 245,
    "M02 · Toán cho AI": 189,
    "M03 · Machine Learning": 312,
}
FEEDBACK = [
    {"Mã": "#A7F3", "Khóa học": "M01", "Nội dung": "Slide không rõ ràng, nhiều chỗ khó hiểu, deadline lại quá gấp", "Chủ đề": "Curriculum", "Sentiment": "Negative", "Điểm": "−4.2"},
    {"Mã": "#B2C8", "Khóa học": "M03", "Nội dung": "Bài tập project có hướng dẫn chưa rõ, thời gian nộp khá gấp", "Chủ đề": "Bài tập", "Sentiment": "Negative", "Điểm": "−3.9"},
    {"Mã": "#C490", "Khóa học": "M02", "Nội dung": "Giảng viên giải thích dễ hiểu, có ví dụ thực tế", "Chủ đề": "Giảng viên", "Sentiment": "Positive", "Điểm": "+4.6"},
]
TOPICS = ["Giảng viên", "Nội dung", "Cơ sở", "Khác"]
SENTIMENTS = ["Positive", "Neutral", "Negative"]
WORDS = [("deadline", 312), ("bài tập", 268), ("khó hiểu", 227), ("project", 182), ("thời gian", 151)]

st.markdown("""
<style>
.block-container{padding-top:1.3rem;padding-bottom:2rem;max-width:1500px}
[data-testid="stSidebar"]{min-width:250px}
.brand{font-size:1.1rem;font-weight:800;color:#118346;margin:.2rem 0 .15rem}
.muted{opacity:.72;font-size:.86rem}
.section-title{font-size:1.2rem;font-weight:650;margin:.2rem 0}
.metric-card{border:1px solid rgba(128,128,128,.28);border-radius:12px;padding:15px 16px;height:116px;position:relative}
.metric-card:before{content:"";position:absolute;left:0;top:14px;bottom:14px;width:3px;background:var(--accent,#12a05a);border-radius:0 4px 4px 0}
.metric-label{font-size:.78rem;opacity:.75}.metric-value{font-size:1.55rem;font-weight:750;margin:.48rem 0 .15rem}.metric-note{font-size:.72rem;opacity:.7}
.donut{width:150px;height:150px;border-radius:50%;background:conic-gradient(#109d50 0 58%,#aab1bd 58% 78%,#e2484b 78%);display:grid;place-items:center;margin:1rem auto}
.donut-inner{width:98px;height:98px;border-radius:50%;background:var(--background-color,white);display:grid;place-content:center;text-align:center}
.topicbar{display:flex;height:22px;border-radius:5px;overflow:hidden;background:rgba(128,128,128,.12);margin:.35rem 0 1rem}
.topicbar span{display:grid;place-items:center;color:white;font-size:.68rem;font-weight:700}
.feedback-card{border:1px solid rgba(128,128,128,.25);border-radius:12px;padding:18px;margin:12px 0}
@media(max-width:700px){.block-container{padding-left:1rem;padding-right:1rem}.metric-card{height:105px;padding:12px}.metric-value{font-size:1.3rem}}
</style>
""", unsafe_allow_html=True)

if "page" not in st.session_state:
    st.session_state.page = "Dashboard"
if "scope" not in st.session_state:
    st.session_state.scope = "Tất cả"
if "topic" not in st.session_state:
    st.session_state.topic = "Tất cả"
if "sentiment" not in st.session_state:
    st.session_state.sentiment = "Tất cả"
if "period" not in st.session_state:
    st.session_state.period = "30 ngày gần nhất"
if "query" not in st.session_state:
    st.session_state.query = ""
if "submitted_feedback" not in st.session_state:
    st.session_state.submitted_feedback = []

pages = ["Đăng nhập", "Gửi feedback", "Dashboard", "Feedback chi tiết", "Import / Phân tích nhanh", "Quản lý", "Xuất báo cáo"]
with st.sidebar:
    st.markdown('<div class="brand">A• AIO VIET NAM</div><div class="muted">Student Feedback Analyser</div>', unsafe_allow_html=True)
    st.markdown("---")
    st.markdown("**Huyền Lê Diễm**  ·  Admin")
    st.caption("MENU")
    st.session_state.page = st.radio("Điều hướng", pages, index=pages.index(st.session_state.page), label_visibility="collapsed")
    st.markdown("---")
    st.caption("PHẠM VI")
    st.session_state.scope = st.selectbox("Phạm vi dữ liệu", list(SCOPE_TOTALS), index=list(SCOPE_TOTALS).index(st.session_state.scope), label_visibility="collapsed")
    for name, count, color in [("Chung", 426, "🟢"), ("M01 · Python cơ bản", 245, "🔵"), ("M02 · Toán cho AI", 189, "🟣"), ("M03 · Machine Learning", 312, "🟠")]:
        st.caption(f"{color} {name}　{count}")
    st.markdown("---")
    st.caption("⇥　Đăng xuất")

st.markdown("#### 5 MÀN HÌNH CHÍNH")
nav_cols = st.columns(5)
nav_items = [("01", "Đăng nhập"), ("02", "Gửi feedback"), ("03", "Dashboard"), ("04", "Feedback chi tiết"), ("05", "Import / Phân tích nhanh")]
for col, (number, label) in zip(nav_cols, nav_items):
    if col.button(f"{number}  {label}", key=f"nav_{number}", use_container_width=True):
        st.session_state.page = label
        st.rerun()

scope = st.session_state.scope
base_total = SCOPE_TOTALS[scope]
st.title(st.session_state.page)
st.caption(f"Đang xem: **{scope}** · {base_total:,} feedback · cập nhật lúc 09:20".replace(",", "."))
action_cols = st.columns([1, 1, 5])
if action_cols[0].button("⟳  Làm mới", use_container_width=True):
    st.toast("Dữ liệu đã được làm mới")
if action_cols[1].button("⇩  Xuất báo cáo", use_container_width=True):
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=FEEDBACK[0].keys())
    writer.writeheader()
    writer.writerows(FEEDBACK)
    st.download_button("Tải CSV", csv_buffer.getvalue().encode("utf-8-sig"), "aio-feedback-report.csv", "text/csv", key="download_report")

st.markdown("---")
filter_cols = st.columns([1.15, 1.15, 1.2, 2.8, .75])
st.session_state.topic = filter_cols[0].selectbox("Chủ đề", ["Tất cả", *TOPICS], index=["Tất cả", *TOPICS].index(st.session_state.topic))
st.session_state.sentiment = filter_cols[1].selectbox("Sentiment", ["Tất cả", *SENTIMENTS], index=["Tất cả", *SENTIMENTS].index(st.session_state.sentiment))
st.session_state.period = filter_cols[2].selectbox("Kỳ", ["30 ngày gần nhất", "7 ngày gần nhất", "90 ngày gần nhất"], index=["30 ngày gần nhất", "7 ngày gần nhất", "90 ngày gần nhất"].index(st.session_state.period))
st.session_state.query = filter_cols[3].text_input("Tìm từ khóa", value=st.session_state.query, placeholder="Tìm từ khóa...")
if filter_cols[4].button("Xóa lọc", use_container_width=True):
    for key, value in [("scope", "Tất cả"), ("topic", "Tất cả"), ("sentiment", "Tất cả"), ("period", "30 ngày gần nhất"), ("query", "")]:
        st.session_state[key] = value
    st.rerun()
notes = []
if st.session_state.period != "30 ngày gần nhất":
    notes.append("Dữ liệu mẫu chưa có ngày để lọc theo khoảng thời gian.")
if st.session_state.topic != "Tất cả" or st.session_state.sentiment != "Tất cả":
    notes.append("Dữ liệu mẫu chưa có đủ số liệu tổng hợp để tính chính xác theo các bộ lọc này.")
if notes:
    st.info(" ".join(notes))

page = st.session_state.page
if page == "Dashboard":
    if scope == "Tất cả":
        metric_data = [("Tổng feedback", f"{base_total:,}".replace(",", "."), "Feedback trong phạm vi", "#aab1bd"), ("Positive", "58%", "↑ +4,2% · 1.882 feedback", "#109d50"), ("Negative", "22%", "↑ +1,8% · 714 feedback", "#e2484b"), ("Phàn nàn nhiều nhất", "Curriculum", "41% là negative", "#7955db"), ("Câu có tiếng Anh", "34%", "↑ +2,1% · 1.103 feedback", "#118e8b")]
    else:
        metric_data = [("Tổng feedback", f"{base_total}", "Feedback trong phạm vi", "#aab1bd"), ("Positive", "—", "Chưa có số liệu theo phạm vi này", "#109d50"), ("Negative", "—", "Chưa có số liệu theo phạm vi này", "#e2484b"), ("Phàn nàn nhiều nhất", "—", "Chưa có số liệu theo phạm vi này", "#7955db"), ("Câu có tiếng Anh", "—", "Chưa có số liệu theo phạm vi này", "#118e8b")]
    cols = st.columns(5)
    for col, (label, value, note, accent) in zip(cols, metric_data):
        col.markdown(f'<div class="metric-card" style="--accent:{accent}"><div class="metric-label">{label}</div><div class="metric-value">{value}</div><div class="metric-note">{note}</div></div>', unsafe_allow_html=True)
    st.write("")
    if scope == "Tất cả":
        left, right = st.columns([.9, 1.25])
        with left:
            with st.container(border=True):
                st.markdown("### Phân bố sentiment")
                st.caption("3.245 feedback đã phân tích")
                donut_col, legend_col = st.columns([1, 1.2])
                donut_col.markdown('<div class="donut"><div class="donut-inner"><b>3.245</b><small>Tổng</small></div></div>', unsafe_allow_html=True)
                legend_col.markdown("🟢 Positive　**58%**　1.882  \n⚪ Neutral　**20%**　649  \n🔴 Negative　**22%**　714")
        with right:
            with st.container(border=True):
                st.markdown("### Chủ đề × Sentiment")
                st.caption("Tỷ lệ sentiment theo từng chủ đề")
                bar_data = [("Giảng viên", (67, 24, 9)), ("Nội dung", (42, 17, 41)), ("Cơ sở", (51, 21, 28)), ("Khác", (48, 35, 17))]
                for name, values in bar_data:
                    st.caption(name)
                    segments = st.columns(values, gap="small")
                    for seg, val, color in zip(segments, values, ["#109d50", "#aab1bd", "#e2484b"]):
                        seg.markdown(f'<div style="background:{color};height:22px;border-radius:4px;color:white;text-align:center;font-size:11px;padding-top:3px">{val}%</div>', unsafe_allow_html=True)
        left, right = st.columns(2)
        with left, st.container(border=True):
            st.markdown("### Xu hướng sentiment")
            st.caption("% Negative theo thời gian · Tuần")
            st.line_chart({"Ngày": ["01/11", "08/11", "15/11", "22/11", "29/11"], "% Negative": [10, 8, 15, 10, 19]}, x="Ngày", y="% Negative", height=220)
        with right, st.container(border=True):
            st.markdown("### Top từ khóa")
            st.caption("Xuất hiện nhiều trong feedback negative")
            st.bar_chart({"Từ khóa": [w for w, _ in WORDS], "Số lượt": [v for _, v in WORDS]}, x="Từ khóa", y="Số lượt", height=220, color="#e2484b")
        with st.container(border=True):
            st.markdown("### Cần xử lý gấp")
            st.caption("Feedback có điểm sentiment thấp nhất")
            st.dataframe([r for r in FEEDBACK if r["Sentiment"] == "Negative"], hide_index=True, use_container_width=True)
    else:
        st.info("Chưa có số liệu mẫu đủ để phân tích biểu đồ theo phạm vi này.")
elif page == "Feedback chi tiết":
    rows = [r for r in FEEDBACK if (scope == "Tất cả" or r["Khóa học"] == scope[:3]) and (st.session_state.sentiment == "Tất cả" or r["Sentiment"] == st.session_state.sentiment) and (st.session_state.topic == "Tất cả" or r["Chủ đề"] == st.session_state.topic) and st.session_state.query.casefold() in (r["Mã"] + r["Nội dung"] + r["Chủ đề"]).casefold()]
    st.markdown("### Feedback chi tiết")
    st.caption(f"Phạm vi: {scope} · dữ liệu mẫu")
    st.dataframe(rows, hide_index=True, use_container_width=True)
elif page == "Gửi feedback":
    st.caption("Góp ý của bạn giúp AIO tốt hơn. Admin không thấy tên bạn.")
    with st.container(border=True):
        st.subheader("Chia sẻ góp ý của bạn")
        st.write("Mọi ý kiến đều giúp trải nghiệm học tập tốt hơn.")
        course = st.selectbox("Phạm vi *", ["M01 · Python cơ bản", "Chung", "M02 · Toán cho AI", "M03 · Machine Learning"])
        topic = st.radio("Bạn có thể góp ý về", ["Giảng viên / Mentor", "Nội dung / Bài tập", "Cơ sở / Nền tảng"], horizontal=True)
        feedback = st.text_area("Feedback *", placeholder="Ví dụ: Mentor support nhiệt tình nhưng deadline bài tập hơi gấp...", max_chars=1000)
        word_count = len(feedback.split())
        st.caption(f"{word_count} từ · tối thiểu 5 từ")
        if st.button("Gửi feedback", type="primary", disabled=word_count < 5):
            st.session_state.submitted_feedback.insert(0, {"Phạm vi": course, "Chủ đề": topic, "Nội dung": feedback, "Thời gian": datetime.now().strftime("%H:%M")})
            st.success("Cảm ơn bạn đã gửi feedback!")
    st.markdown("### Gần đây")
    st.caption("Những feedback bạn vừa gửi")
    for item in st.session_state.submitted_feedback:
        st.write(f"**{item['Phạm vi']}** · {item['Chủ đề']} · {item['Nội dung']} · {item['Thời gian']}")
elif page == "Import / Phân tích nhanh":
    st.subheader("Import / Phân tích nhanh")
    st.write("Chọn file CSV có cột nội dung feedback để xem trước.")
    uploaded = st.file_uploader("Chọn tệp CSV", type=["csv"])
    if uploaded:
        try:
            imported_rows = list(csv.DictReader(io.StringIO(uploaded.getvalue().decode("utf-8-sig"))))
            st.dataframe(imported_rows[:5], use_container_width=True)
            if st.button("Phân tích dữ liệu"):
                st.success(f"Đã đọc {len(imported_rows)} dòng dữ liệu mẫu.")
        except Exception as exc:
            st.error(f"Không đọc được CSV: {exc}")
elif page == "Quản lý":
    st.subheader("Quản lý")
    st.write("Cấu hình hiển thị dashboard.")
    st.checkbox("Hiện cảnh báo feedback cần xử lý gấp", value=True)
    st.checkbox("Hiện xu hướng sentiment", value=True)
    if st.button("Lưu cài đặt", type="primary"):
        st.toast("Đã lưu cài đặt")
elif page == "Xuất báo cáo":
    st.subheader("Xuất báo cáo")
    st.write("Tải danh sách từ khóa feedback tiêu cực ở định dạng CSV.")
    csv_buffer = io.StringIO()
    writer = csv.writer(csv_buffer)
    writer.writerow(["Từ khóa", "Số lượt"])
    writer.writerows(WORDS)
    data = csv_buffer.getvalue().encode("utf-8-sig")
    st.download_button("Tải báo cáo CSV", data, "aio-feedback-report.csv", "text/csv")
else:
    st.subheader(page)
    st.write("Màn hình này là bản xem trước trong prototype.")
    if st.button("← Về Dashboard"):
        st.session_state.page = "Dashboard"
        st.rerun()

st.divider()
st.caption("AIO VIET NAM　·　Student Feedback Analyser　　　　　　　　 Dashboard · 2026")
