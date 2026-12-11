from html import escape
from uuid import uuid4

import streamlit as st

from app.auth_client import ApiError, SessionExpired
from app.navigation import DASHBOARD, FEEDBACK_DETAIL
from app.review_data import CSV_FIELDS, GENERAL, UNLABELED, csv_bytes, imported_csv_export, module_label
from app.session_ui import api_request


def _count(value):
    return f"{value:,}".replace(",", ".")


def _reset():
    s = st.session_state
    for key in ("import_bytes", "import_name", "import_preview", "import_key", "import_result", "import_error"):
        s.pop(key, None)


def _navigate(page):
    _reset()
    st.session_state.update(page=page, selected=None)


def _show_error(error):
    if error.status != 422:
        st.error(str(error))
        return
    st.error("CSV chưa hợp lệ. Vui lòng sửa lỗi và tải lại toàn bộ file.")
    for detail in error.details:
        field = detail.get("field")
        message = detail.get("message", "")
        st.text(f"{field} · {message}" if field else message)


def _preview(name, contents):
    try:
        preview = api_request(
            "POST", "/admin/imports/preview", content=contents, headers={"Content-Type": "text/csv"},
        )
    except SessionExpired:
        st.rerun()
    except ApiError as exc:
        _show_error(exc)
        return
    st.session_state.update(
        import_name=name,
        import_bytes=contents,
        import_preview=preview,
        import_key=str(uuid4()),
    )
    st.rerun()


def _confirm():
    s = st.session_state
    headers = {"Content-Type": "text/csv", "Idempotency-Key": s.import_key}
    if default_timestamp := s.import_preview.get("default_timestamp"):
        headers["Import-Default-Timestamp"] = default_timestamp
    try:
        result = api_request(
            "POST",
            "/admin/imports/confirm",
            content=s.import_bytes,
            headers=headers,
            timeout=60,
        )
    except SessionExpired:
        st.rerun()
    except ApiError as exc:
        if exc.status == 422:
            _reset()
        s.import_error = exc
        st.rerun()
    s.pop("fb_last_analysis", None)
    s.import_result = result
    st.rerun()


def _review_table(preview):
    rows = []
    default_timestamp = preview.get("default_timestamp", "—")
    for index, row in enumerate(preview["rows"][:5], 1):
        module = escape(module_label(row["module_type"]))
        timestamp = row["timestamp"] or default_timestamp
        rows.append(
            f'<tr><td>{index}</td><td>{escape(row["review_text"])}</td>'
            f'<td>{escape(str(row["user_id"]))}</td><td><span class="urgent-module">{module}</span></td>'
            f'<td>{escape(timestamp)}</td></tr>'
        )
    if not rows:
        rows.append('<tr><td colspan="5">Không có dòng hợp lệ.</td></tr>')
    headers = "".join(f'<th scope="col">{label}</th>' for label in ("#", "Feedback", "ID tài khoản", "Module", "Thời gian"))
    st.html(f'<div class="review-scroll" tabindex="0"><table aria-label="Xem trước dữ liệu hợp lệ">'
            f'<thead><tr>{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def _render_review(s):
    preview = s.import_preview
    count = _count(preview["count"])
    with st.container(key="import_review"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.html(f'<h3>Kiểm tra dữ liệu</h3><small>▤ &nbsp;{escape(s.import_name)} · {count} dòng</small>')
            st.button("Chọn file khác", type="tertiary", on_click=_reset)
        st.html(f'<div class="review-stats"><div class="review-stat-success"><i aria-hidden="true">✓</i>'
                f'<span><strong>{count}</strong><small>Hợp lệ</small></span></div></div>')
        st.html(f'<h4>Xem trước dữ liệu hợp lệ</h4><small>Hiển thị {min(5, len(preview["rows"]))} trên {count} dòng</small>')
        _review_table(preview)
        with st.container(key="import_footer", horizontal=True, vertical_alignment="center"):
            st.button("Quay lại", icon=":material/arrow_back:", on_click=_reset)
            st.html(f'<small>{count} dòng sẽ được lưu</small>')
            if st.button("Xác nhận lưu", icon=":material/save:", type="primary", disabled=not preview["count"]):
                _confirm()


def _render_complete(s):
    result = s.import_result
    count = _count(result["count"])
    unanalyzed = result["unanalyzed_count"]
    analyzed = result["count"] - unanalyzed
    source = escape(s.import_name)
    with st.container(key="import_done"):
        st.html('<header class="done-hero"><b aria-hidden="true">✓</b><h2>Import hoàn tất!</h2>'
                f'<p>{count} feedback từ {source} đã được lưu và cập nhật lên Dashboard.</p>'
                '<span class="saved">Đã lưu vào hệ thống</span></header>')
        st.html('<div class="review-stats"><div class="review-stat-success"><i aria-hidden="true">✓</i>'
                f'<span><strong>{count}</strong><small>Đã lưu</small></span></div></div>')
        statuses = (("Đã phân tích", analyzed, "#139b4a"), (UNLABELED, unanalyzed, "#cbd5e1"))
        segments = "".join(f'<i style="flex:{total};background:{color}"></i>'
                           for _, total, color in statuses if total)
        legend = "".join(f'<span><i style="background:{color}"></i>{label} · {_count(total)}</span>'
                         for label, total, color in statuses)
        modules = "".join(
            f'<span class="urgent-module">{escape(module_label(module))} · {_count(total)}</span>'
            for module, total in sorted(result["module_counts"].items())
        )
        st.html('<div class="done-summary"><section><h3>Phân bố sentiment</h3>'
                f'<div class="done-bar" aria-hidden="true">{segments}</div>'
                f'<div class="done-legend">{legend}</div></section>'
                f'<section><h3>Module</h3><div class="done-group">{modules}</div></section></div>')
        with st.container(key="done_actions", horizontal=True, vertical_alignment="center"):
            with st.container(horizontal=True, width="content"):
                st.button("Nhập dữ liệu khác", icon=":material/upload_file:", on_click=_reset)
                st.download_button("Tải CSV đã nhập", imported_csv_export(s.import_bytes), s.import_name, "text/csv",
                                   icon=":material/download:", on_click="ignore")
            with st.container(horizontal=True, width="content"):
                st.button("Xem Feedback chi tiết", icon=":material/forum:",
                          on_click=_navigate, args=(FEEDBACK_DETAIL,))
                st.button("Xem Dashboard", icon=":material/dashboard:", type="primary",
                          on_click=_navigate, args=(DASHBOARD,))


def render_import(user_id):
    s = st.session_state
    sample = csv_bytes(CSV_FIELDS, [(user_id, "Ví dụ góp ý về chương trình học AIO.", GENERAL, "")])
    title, action = st.columns([3, 1], vertical_alignment="center")
    title.title("Import / Phân tích nhanh")
    title.caption("Kiểm tra và nhập dữ liệu feedback từ CSV.")
    with action.container(horizontal=True, horizontal_alignment="right"):
        st.download_button("Tải file mẫu", sample, "feedback_mau.csv", "text/csv", icon=":material/description:")
    step = 1
    if "import_result" in s:
        step = 3
    elif "import_preview" in s:
        step = 2
    steps = [("Nhập dữ liệu", "Chọn nguồn dữ liệu"), ("Kiểm tra", "Xác nhận nội dung"), ("Kết quả", "Hoàn tất kiểm tra")]
    with st.container(key="import_steps"):
        items = []
        for i, (name, hint) in enumerate(steps, 1):
            state = "active" if i <= step else "pending"
            marker = "✓" if i < step or step == 3 else i
            items.append(f'<li class="import-step {state}"><b>{marker}</b><div><strong>{name}</strong><small>{hint}</small></div></li>')
        st.html('<ol class="import-progress">' + "".join(items) + "</ol>")
    if error := s.pop("import_error", None):
        _show_error(error)
    if step == 3:
        _render_complete(s)
        return
    if step == 2:
        _render_review(s)
        return
    with st.container(border=True, key="import_source"):
        upload, paste, demo = st.tabs([
            ":material/cloud_upload: Upload file", ":material/description: Dán text",
            ":material/auto_awesome: Dữ liệu mẫu",
        ], key="import_tabs", on_change="rerun")
        if upload.open:
            with upload:
                with st.container(key="import_drop"):
                    st.markdown(":material/cloud_upload:")
                    st.markdown("**Kéo thả file vào đây**")
                    st.markdown("hoặc **chọn file từ máy tính**")
                    st.caption("Hỗ trợ CSV · Tối đa 20 MB")
                    file = st.file_uploader("Chọn file từ máy tính", type=["csv"],
                                            max_upload_size=20, label_visibility="collapsed")
                name = file.name if file else ""
                contents = file.getvalue() if file else b""
                check = st.button("Kiểm tra dữ liệu", disabled=not contents, type="primary")
        elif paste.open:
            with paste:
                name = "feedback_da_dan.csv"
                value = st.text_area("Dán dữ liệu CSV", placeholder=",".join(CSV_FIELDS), key="import_paste")
                contents = value.encode("utf-8")
                check = st.button("Kiểm tra dữ liệu", disabled=not value.strip(), type="primary")
        else:
            with demo:
                name = "feedback_mau.csv"
                st.subheader("Dữ liệu mẫu AIO")
                st.caption("Một dòng ví dụ dùng ID tài khoản hiện tại.")
                contents = sample
                check = st.button("Dùng dữ liệu mẫu", type="primary")
        with st.container(key="import_format"):
            st.markdown(":material/find_in_page: **Định dạng file cần có**")
            st.markdown("Cột bắt buộc · " + " · ".join(f"`{field}`" for field in CSV_FIELDS))
            st.caption("Module để trống sẽ là Chung (General). Nếu để trống thời gian, hệ thống dùng thời điểm xem trước.")
        if check:
            _preview(name, contents)
