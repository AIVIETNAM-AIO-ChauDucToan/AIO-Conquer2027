import pandas as pd
import streamlit as st

from app.sample_data import COLUMNS, TOPIC_LABELS


def feedback(rows):
    table, detail = st.columns([2, 1])
    with table.container(border=True):
        if st.checkbox("Chỉ hiện cần xử lý gấp"):
            rows = [r for r in rows if r[4] == "Negative"]
        order = st.selectbox("Sắp xếp", ["Mới nhất", "Điểm thấp nhất"])
        if order == "Điểm thấp nhất":
            rows = sorted(rows, key=lambda r: r[5] if isinstance(r[5], (int, float)) else 100)
        st.caption(f"{len(rows)} kết quả")
        def select():
            selected = st.session_state.feedback_table.selection.rows
            st.session_state.selected = rows[selected[0]][0] if selected else None
        st.dataframe(pd.DataFrame(rows, columns=COLUMNS), hide_index=True, selection_mode="single-row",
                     on_select=select, key="feedback_table", alt="Danh sách feedback")
    row = next((r for r in rows if r[0] == st.session_state.selected), None)
    if not row:
        return
    with detail.container(border=True):
        st.markdown(f"**{row[0]}**　:blue-badge[{row[2]}]　Student")
        st.caption(row[1])
        st.button("Đóng chi tiết", on_click=lambda: st.session_state.update(selected=None))
        st.caption("TEXT GỐC")
        if row[0] == "#A7F3":
            st.markdown(":blue-background[mentor support] :green-background[nhiệt tình] nhưng :blue-background[deadline] :red-background[gấp quá]")
            st.caption("🟢 Tích cực　🔴 Tiêu cực　🔵 Tiếng Anh")
        else:
            st.text(row[3])
        st.markdown(f"**SENTIMENT**　{row[4]} · {row[5]}\n\n**CHỦ ĐỀ**　{row[6]}")
        if row[0] == "#A7F3":
            st.caption("TỪ TIẾNG ANH")
            st.write("mentor → trợ giảng · support → hỗ trợ · deadline → hạn nộp")
            with st.expander("Giải thích điểm số", expanded=True):
                st.table(pd.DataFrame([["nhiệt tình", "+2.0", "+2.0"], ["gấp", "−2.0", "−3.0"], ["quá", "×1.5", "—"], ["Tổng điểm", "", "−2.5"]],
                                      columns=["Từ", "Điểm gốc", "Điểm cuối"]))
        with st.popover("Sửa nhãn"):
            labels = ["Negative", "Neutral", "Positive"]
            topics = list(TOPIC_LABELS.values())
            label = st.selectbox("Sentiment", labels, index=labels.index(row[4]) if row[4] in labels else 1, key="label"+row[0])
            topic = st.selectbox("Chủ đề", topics, index=topics.index(row[6]) if row[6] in topics else len(topics) - 1, key="topic_"+row[0])
            if st.button("Lưu"):
                row[4] = label
                row[6] = topic
                st.rerun()
