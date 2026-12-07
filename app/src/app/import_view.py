import csv
import io
from collections import Counter
from html import escape

import streamlit as st

from app.navigation import DASHBOARD, FEEDBACK_DETAIL
from app.sample_data import COLUMNS, MODULES, ROWS, csv_bytes


def _count(value):
    return f"{value:,}".replace(",", ".")


def _review_table(preview):
    rows = []
    for index, (_, _, module, feedback, sentiment, _, topic, en) in enumerate(preview[:5], 1):
        sentiment, topic = escape(sentiment), escape(topic)
        rows.append(
            f'<tr><td>{index}</td><td>{escape(feedback)}</td>'
            f'<td><span class="urgent-module">{escape(module)}</span></td>'
            f'<td><span class="review-pill" data-label="{sentiment}">{sentiment}</span></td>'
            f'<td><span class="review-pill" data-label="{topic}">{topic}</span></td>'
            f'<td>{escape(str(en)) + " E" if en and en > 0 else ""}</td></tr>'
        )
    if not rows:
        rows.append('<tr><td colspan="6">Không có dòng hợp lệ.</td></tr>')
    headers = "".join(f'<th scope="col">{label}</th>' for label in ("#", "Feedback", "Module", "Sentiment", "Topic", "EN"))
    st.html(f'<div class="review-scroll" tabindex="0"><table aria-label="Xem trước dữ liệu hợp lệ">'
            f'<thead><tr>{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def _render_review(s):
    count = _count(len(s.preview))
    with st.container(key="import_review"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.html(f'<h3>Kiểm tra dữ liệu</h3><small>▤ &nbsp;{escape(s.import_name)} · {_count(sum(s.stats.values()))} dòng</small>')
            st.button("Chọn file khác", type="tertiary", on_click=lambda: s.update(import_step=1))
        cards = []
        icons = {"Hợp lệ": "✓", "Module sai": "×"}
        for label, value in s.stats.items():
            cards.append(f'<div><i aria-hidden="true">{icons.get(label, "ⓘ")}</i>'
                         f'<span><strong>{_count(value)}</strong><small>{escape(label)}</small></span></div>')
        st.html('<div class="review-stats">' + "".join(cards) + '</div>')
        with st.container(horizontal=True, vertical_alignment="center"):
            st.html(f'<h4>Xem trước dữ liệu hợp lệ</h4><small>Hiển thị {min(5, len(s.preview))} trên {count} dòng</small>')
            if s.preview and all(row[4] != "Chưa phân tích" for row in s.preview):
                st.badge("Đã phân tích tự động", icon=":material/auto_awesome:", color="green", width="content")
        _review_table(s.preview)
        with st.container(key="import_footer", horizontal=True, vertical_alignment="center"):
            st.button("Quay lại", icon=":material/arrow_back:", on_click=lambda: s.update(import_step=1))
            action = "lưu" if s.save_import else "phân tích"
            st.html(f'<small>{count} dòng sẽ được {action}</small>')
            if st.button("Tiếp tục", icon=":material/arrow_forward:", icon_position="right", type="primary", disabled=not s.preview):
                if s.save_import:
                    s.records.extend(s.preview)
                s.import_step = 3
                st.rerun()


def _render_complete(s):
    valid = len(s.preview)
    skipped = sum(value for label, value in s.stats.items() if label != "Hợp lệ")
    sentiments = Counter(row[4] for row in s.preview)
    source = escape(s.import_name)
    if s.save_import:
        title = "Import hoàn tất!"
        subtitle = f"{_count(valid)} feedback hợp lệ từ {source} đã được lưu vào phiên làm việc và cập nhật lên Dashboard."
        status = "Phân tích và lưu · Đã cập nhật Dashboard"
    else:
        title = "Phân tích nhanh hoàn tất!"
        subtitle = f"Đã kiểm tra {_count(valid)} feedback hợp lệ từ {source}. Dữ liệu chưa được lưu vào hệ thống."
        status = "Chỉ phân tích nhanh · Chưa lưu vào hệ thống"

    with st.container(key="import_done"):
        st.html(f'<header class="done-hero"><b aria-hidden="true">✓</b><h2>{title}</h2>'
                f'<p>{subtitle}</p><span class="{"saved" if s.save_import else "quick"}">{status}</span></header>')
        cards = []
        for label, count, icon in [
            ("Đã lưu" if s.save_import else "Hợp lệ", valid, "✓"),
            ("Đã bỏ qua", skipped, "ⓘ"),
            ("Positive", sentiments["Positive"], "+"),
            ("Negative", sentiments["Negative"], "−"),
        ]:
            percent = ""
            if label in ("Positive", "Negative"):
                percent = f"<em>{round(100 * count / valid) if valid else 0}%</em>"
            cards.append(f'<div><i aria-hidden="true">{icon}</i><span><strong>{_count(count)} {percent}</strong>'
                         f'<small>{label}</small></span></div>')
        negative_class = "has-negative" if sentiments["Negative"] else ""
        st.html(f'<div class="review-stats done-stats {negative_class}">{"".join(cards)}</div>')

        segments, legend = [], []
        for label, color in [("Positive", "#139b4a"), ("Neutral", "#98a2b3"),
                             ("Negative", "#d94b4b"), ("Chưa phân tích", "#cbd5e1")]:
            count = sentiments[label]
            if count:
                segments.append(f'<i style="flex:{count};background:{color}"></i>')
            if count or label != "Chưa phân tích":
                legend.append(f'<span><i style="background:{color}"></i>{label} · {_count(count)}</span>')
        groups = []
        for index, caption, style in [(2, "Module", "urgent-module"), (6, "Chủ đề", "review-pill")]:
            counts = Counter(row[index] for row in s.preview if row[index] and row[index] != "—")
            pills = []
            for name, count in counts.most_common():
                name = escape(name)
                pills.append(f'<span class="{style}" data-label="{name}">{name} · {_count(count)}</span>')
            if pills:
                groups.append(f'<div class="done-group"><small>{caption}</small>{"".join(pills)}</div>')
        st.html('<div class="done-summary"><section><h3>Phân bố sentiment</h3>'
                f'<div class="done-bar" aria-hidden="true">{"".join(segments)}</div>'
                f'<div class="done-legend">{"".join(legend)}</div></section>'
                f'<section><h3>Module &amp; Chủ đề</h3>{"".join(groups)}</section></div>')

        with st.container(key="done_actions", horizontal=True, vertical_alignment="center"):
            with st.container(horizontal=True, width="content"):
                st.button("Nhập dữ liệu khác", icon=":material/upload_file:", on_click=lambda: s.update(import_step=1))
                st.download_button("Tải kết quả CSV", csv_bytes(COLUMNS, s.preview), "ket_qua_import.csv",
                                   "text/csv", icon=":material/download:", on_click="ignore")
            with st.container(horizontal=True, width="content"):
                if s.save_import:
                    st.button("Xem Feedback chi tiết", icon=":material/forum:",
                              on_click=lambda: s.update(page=FEEDBACK_DETAIL, import_step=1))
                    st.button("Xem Dashboard", icon=":material/dashboard:", type="primary",
                              on_click=lambda: s.update(page=DASHBOARD, import_step=1))
                elif st.button("Lưu vào hệ thống", icon=":material/save:", type="primary"):
                    s.records.extend(s.preview)
                    s.save_import = True
                    st.rerun()


def render_import():
    s = st.session_state
    sample = csv_bytes(["feedback_text", "module"], [(r[3], r[2]) for r in ROWS])
    title, action = st.columns([3, 1], vertical_alignment="center")
    title.title("Import / Phân tích nhanh")
    title.caption("Đưa dữ liệu feedback bên ngoài vào hệ thống để phân tích.")
    with action.container(horizontal=True, horizontal_alignment="right"):
        st.download_button("Tải file mẫu", sample, "feedback_mau.csv", "text/csv", icon=":material/description:")
    step = s.get("import_step", 1)
    steps = [("Nhập dữ liệu", "Chọn nguồn dữ liệu"), ("Kiểm tra", "Xác nhận nội dung"), ("Lưu kết quả", "Hoàn tất import")]
    with st.container(key="import_steps"):
        items = []
        for i, (name, hint) in enumerate(steps, 1):
            state = "active" if i <= step else "pending"
            marker = "✓" if i < step or step == 3 else i
            items.append(f'<li class="import-step {state}"><b>{marker}</b><div><strong>{name}</strong><small>{hint}</small></div></li>')
        st.html('<ol class="import-progress">' + "".join(items) + "</ol>")
    if step == 3:
        _render_complete(s)
        return
    if step == 2:
        _render_review(s)
        return
    main, side = st.columns([2.15, 1])
    with side.container(border=True, key="import_options"):
        st.subheader("Tuỳ chọn import")
        assign = st.radio("Gán module", ["Dùng cột module trong file", "Gán tất cả vào một module"],
                          captions=["Hệ thống tự nhận diện mã module", ""], width="stretch")
        module = st.selectbox("Module", MODULES) if assign.startswith("Gán tất") else None
        save = st.radio("Chế độ", ["Chỉ phân tích nhanh", "Phân tích và lưu"], index=1,
                        captions=["Không lưu vào hệ thống", "Thêm vào dashboard và báo cáo"], width="stretch")
        st.warning("Dữ liệu trùng lặp và dòng không hợp lệ sẽ được phát hiện ở bước tiếp theo.", icon=":material/error_outline:")
    with main.container(border=True, key="import_source"):
        upload, paste, demo = st.tabs([
            ":material/cloud_upload: Upload file", ":material/description: Dán text",
            ":material/auto_awesome: Dữ liệu mẫu",
        ], key="import_tabs", on_change="rerun")
        contents = ""
        check = False
        if upload.open:
            with upload:
                name = "Upload file"
                with st.container(key="import_drop"):
                    st.markdown(":material/cloud_upload:")
                    st.markdown("**Kéo thả file vào đây**")
                    st.markdown("hoặc **chọn file từ máy tính**")
                    st.caption("Hỗ trợ CSV · Tối đa 20 MB")
                    file = st.file_uploader("Chọn file từ máy tính", type=["csv"],
                                            max_upload_size=20, label_visibility="collapsed")
                if file:
                    try:
                        contents, name = file.getvalue().decode("utf-8-sig"), file.name
                    except UnicodeError:
                        st.error("Vui lòng chọn CSV mã hoá UTF-8.")
                    check = st.button("Kiểm tra dữ liệu", disabled=not contents.strip(), type="primary")
        elif paste.open:
            with paste:
                name = "Dán text"
                contents = st.text_area("Dán dữ liệu CSV", placeholder="feedback_text,module")
                check = st.button("Kiểm tra dữ liệu", disabled=not contents.strip(), type="primary")
        else:
            with demo:
                name = "Bộ dữ liệu demo AIO"
                st.subheader(name)
                st.caption(f"{len(ROWS)} feedback mẫu với đầy đủ sentiment, chủ đề và code-switching.")
                contents = sample.decode("utf-8-sig")
                check = st.button("Dùng dữ liệu mẫu", type="primary")
        with st.container(key="import_format"):
            st.markdown(":material/find_in_page: **Định dạng file cần có**")
            st.markdown("Cột bắt buộc: `feedback_text` · Tuỳ chọn: `date`, `module`, `rating`")
        if check:
            reader = csv.DictReader(io.StringIO(contents), strict=True)
            stats = dict.fromkeys(["Hợp lệ", "Dòng rỗng", "Trùng lặp", "Quá ngắn", "Module sai"], 0)
            valid, seen = [], set()
            known = {r[3]: r for r in ROWS}
            try:
                if "feedback_text" not in (reader.fieldnames or []):
                    st.error("Thiếu cột feedback_text.")
                    return
                for record in reader:
                    text = (record.get("feedback_text") or "").strip()
                    scope = module or (record.get("module") or "Chung").strip()
                    if not text:
                        stats["Dòng rỗng"] += 1
                    elif (scope, text) in seen:
                        stats["Trùng lặp"] += 1
                    elif len(text.split()) < 5:
                        stats["Quá ngắn"] += 1
                    elif scope not in MODULES:
                        stats["Module sai"] += 1
                    else:
                        seen.add((scope, text))
                        result = known[text][4:] if text in known else ["Chưa phân tích", None, "—", None]
                        valid.append([f"#I{len(s.records)+len(valid)+1}", record.get("date") or "—", scope, text, *result])
            except csv.Error:
                st.error("CSV không hợp lệ.")
                return
            stats["Hợp lệ"] = len(valid)
            s.update(import_step=2, preview=valid, import_name=name, stats=stats, save_import=save.startswith("Phân tích và"))
            st.rerun()
