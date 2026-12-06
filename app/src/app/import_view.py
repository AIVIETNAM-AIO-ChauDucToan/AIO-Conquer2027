import csv
import io

import pandas as pd
import streamlit as st

from app.sample_data import COLUMNS, MODULES, ROWS, csv_bytes


def render_import():
    s = st.session_state
    sample = csv_bytes(["feedback_text", "module"], [(r[3], r[2]) for r in ROWS])
    title, action = st.columns([3, 1], vertical_alignment="center")
    title.title("Import / Phân tích nhanh")
    title.caption("Đưa dữ liệu feedback bên ngoài vào hệ thống để phân tích.")
    with action.container(horizontal=True, horizontal_alignment="right"):
        st.download_button("Tải file mẫu", sample, "feedback_mau.csv", "text/csv")
    step = s.get("import_step", 1)
    steps = [("Nhập dữ liệu", "Chọn nguồn dữ liệu"), ("Kiểm tra", "Xác nhận nội dung"), ("Lưu kết quả", "Hoàn tất import")]
    with st.container(key="import_steps", horizontal=True):
        for i, (name, hint) in enumerate(steps, 1):
            state = "active" if i <= step else "pending"
            st.html(f'<div class="import-step {state}"><b>{i}</b><div><strong>{name}</strong><small>{hint}</small></div></div>')
    if step == 3:
        st.success(s.import_result)
        st.button("Nhập dữ liệu khác", on_click=lambda: s.update(import_step=1))
        return
    if step == 2:
        with st.container(border=True):
            st.subheader("Kiểm tra dữ liệu")
            st.caption(s.import_name)
            for col, (label, count) in zip(st.columns(5), s.stats.items()):
                col.metric(label, count)
            st.subheader("Xem trước dữ liệu hợp lệ")
            st.dataframe(pd.DataFrame(s.preview[:5], columns=COLUMNS), hide_index=True, alt="Dữ liệu hợp lệ")
            st.button("Chọn file khác", on_click=lambda: s.update(import_step=1))
            if st.button("Tiếp tục", type="primary", disabled=not s.preview):
                if s.save_import:
                    s.records.extend(s.preview)
                s.import_result = f"{len(s.preview)} dòng hợp lệ" + (" đã lưu trong phiên này." if s.save_import else " đã kiểm tra.")
                s.import_step = 3
                st.rerun()
        return
    main, side = st.columns([2, 1])
    with side.container(border=True):
        st.subheader("Tuỳ chọn import")
        assign = st.radio("Gán module", ["Dùng cột module trong file", "Gán tất cả vào một module"])
        module = st.selectbox("Module", MODULES) if assign.startswith("Gán tất") else None
        save = st.radio("Chế độ", ["Chỉ phân tích nhanh", "Phân tích và lưu"], index=1)
        st.info("Dữ liệu trùng lặp và dòng không hợp lệ sẽ được phát hiện ở bước tiếp theo.")
    with main.container(border=True):
        source = st.segmented_control("Nguồn dữ liệu", ["Tải file", "Dán dữ liệu", "Dữ liệu mẫu"], default="Tải file", required=True)
        contents, name = "", source
        if source == "Tải file":
            file = st.file_uploader("Kéo thả file vào đây", type=["csv"])
            if file:
                try:
                    contents, name = file.getvalue().decode("utf-8-sig"), file.name
                except UnicodeError:
                    st.error("Vui lòng chọn CSV mã hoá UTF-8.")
        elif source == "Dán dữ liệu":
            contents = st.text_area("Dán dữ liệu CSV", placeholder="feedback_text,module")
        else:
            st.subheader("Bộ dữ liệu demo AIO")
            contents = sample.decode("utf-8-sig")
        st.caption("Cột bắt buộc: feedback_text · Tuỳ chọn: date, module, rating")
        if st.button("Dùng dữ liệu mẫu" if source == "Dữ liệu mẫu" else "Kiểm tra dữ liệu", disabled=not contents.strip(), type="primary"):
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
