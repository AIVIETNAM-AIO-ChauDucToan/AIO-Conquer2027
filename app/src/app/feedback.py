from html import escape

import streamlit as st

from app.review_data import ENGLISH_GLOSSARY, english_matches, module_label

PAGE_SIZE = 5

SENTIMENT_META = {
    "Positive": ("↑", "Positive"),
    "Negative": ("↓", "Negative"),
    "Neutral": ("•", "Neutral"),
}


def _format_score(score):
    if score is None:
        return "—"
    value = float(score)
    if value > 0:
        return f"+{value:.1f}"
    if value < 0:
        return f"−{abs(value):.1f}"
    return "0.0"


def _sentiment_pill_html(sentiment, score, with_dot=False):
    arrow, label = SENTIMENT_META.get(sentiment, ("•", sentiment))
    score_text = _format_score(score)
    sep = " · " if with_dot else " "
    return (
        f'<span class="fb-sent" data-sent="{escape(sentiment)}">'
        f"{arrow} {escape(label)}{sep}<b>{escape(score_text)}</b></span>"
    )


def _topic_pills_html(topic_value):
    return "".join(
        f'<span class="fb-topic" data-topic="{escape(topic)}">{escape(topic)}</span>'
        for topic in str(topic_value).split(", ")
        if topic
    )


def _highlight_english(text):
    parts, terms = [], {}
    cursor = 0
    for match, term in english_matches(text):
        surface = match.group()
        parts.append(escape(text[cursor:match.start()]))
        parts.append(f'<mark class="hl-en">{escape(surface)}</mark>')
        terms.setdefault(term, surface)
        cursor = match.end()
    parts.append(escape(text[cursor:]))
    return "".join(parts), [(surface, ENGLISH_GLOSSARY[term]) for term, surface in terms.items()]


def _open_detail(row_id):
    st.session_state.selected = row_id


def _close_detail():
    st.session_state.selected = None


@st.dialog("Chi tiết feedback", width=460, position="right", on_dismiss=_close_detail)
def _detail_drawer(row):
    row_id = row[0]
    highlighted_html, english_terms = _highlight_english(row[3])

    st.html(
        f'<div class="drawer-head">'
        f'  <div class="drawer-meta">'
        f'    <strong class="drawer-id">{escape(row_id)}</strong>'
        f'    <span class="fb-module">{escape(module_label(row[2]))}</span>'
        f'    <span class="drawer-sep">|</span>'
        f'    <span class="drawer-role">Student</span>'
        f"  </div>"
        f'  <div class="drawer-time">{escape(row[1])}</div>'
        f"</div>"
        f'<div class="drawer-section">'
        f'  <div class="drawer-label">TEXT GỐC</div>'
        f'  <div class="drawer-quote">{highlighted_html}</div>'
        f'  <div class="drawer-legend">'
        f'    <span><i class="leg-en"></i>Tiếng Anh</span>'
        f"  </div>"
        f"</div>"
        f'<div class="drawer-grid">'
        f'  <div><div class="drawer-label">SENTIMENT</div>{_sentiment_pill_html(row[4], row[5], with_dot=True)}</div>'
        f'  <div><div class="drawer-label">CHỦ ĐỀ</div>{_topic_pills_html(row[6])}</div>'
        f"</div>"
    )

    if english_terms:
        chips = "".join(
            f'<span class="drawer-en-chip"><b>{escape(src)}</b> → {escape(vi)}</span>'
            for src, vi in english_terms
        )
        st.html(
            f'<div class="drawer-section">'
            f'  <div class="drawer-label">TỪ TIẾNG ANH</div>'
            f'  <div class="drawer-en-list">{chips}</div>'
            f"</div>"
        )

    with st.expander("GIẢI THÍCH ĐIỂM SỐ", expanded=True):
        st.caption("Dữ liệu hiện có chưa bao gồm điểm cảm xúc.")


def feedback(rows, reset_filters=None):
    s = st.session_state
    s.setdefault("urgent_only", False)
    s.setdefault("fb_sort", "Mới nhất")
    sentiment_rank = {"Negative": 0, "Neutral": 1, "Positive": 2}

    with st.container(border=True, key="fb_table_card", gap=None):
        with st.container(
            horizontal=True,
            vertical_alignment="center",
            horizontal_alignment="distribute",
            key="fb_table_toolbar",
        ):
            st.checkbox("Chỉ hiện cần xử lý gấp", key="urgent_only")
            order = st.selectbox(
                "Sắp xếp",
                ["Mới nhất", "Tiêu cực trước", "Tích cực trước"],
                format_func=lambda v: f"Sắp xếp: {v}",
                label_visibility="collapsed",
                key="fb_sort",
                width=210,
            )

        filtered = list(rows)
        if order == "Tiêu cực trước":
            filtered.sort(key=lambda r: sentiment_rank.get(r[4], 3))
        elif order == "Tích cực trước":
            filtered.sort(key=lambda r: 2 - sentiment_rank.get(r[4], -1))

        st.html(
            '<div class="fb-grid fb-thead">'
            "<span>ID</span><span>THỜI GIAN</span><span>MODULE</span><span>FEEDBACK</span>"
            '<span>SENTIMENT</span><span>TOPIC</span><span class="fb-col-en">EN</span>'
            "</div>"
        )

        rows_slot = st.container(key="fb_rows_slot", gap=None)

        total = len(filtered)
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        if s.get("fb_page", 1) > total_pages:
            s.fb_page = total_pages

        with st.container(
            horizontal=True,
            vertical_alignment="center",
            horizontal_alignment="distribute",
            key="fb_table_footer",
        ):
            range_slot = st.empty()
            page = st.pagination(total_pages, key="fb_page", width=180 if total_pages <= 5 else 260)

        start = (page - 1) * PAGE_SIZE
        end = min(start + PAGE_SIZE, total)
        page_rows = filtered[start:end]
        range_slot.caption(f"Hiển thị {start + 1}–{end} / {total}" if total else "Hiển thị 0 / 0")

        with rows_slot:
            if not page_rows:
                with st.container(key="fb_empty_state"):
                    st.markdown(":material/search_off:")
                    st.markdown("**Không tìm thấy feedback phù hợp**")
                    st.caption("Thử điều chỉnh bộ lọc hoặc xoá từ khoá tìm kiếm.")
                    if reset_filters:
                        st.button("Xoá bộ lọc", key="fb_empty_reset", on_click=reset_filters)
            else:
                for row in page_rows:
                    row_id = row[0]
                    selected_cls = " is-selected" if row_id == s.get("selected") else ""
                    en_html = f'<span class="fb-en">{int(row[7])} E</span>' if row[7] else ""
                    with st.container(key=f"fb_row_{row_id}", gap=None):
                        st.html(
                            f'<div class="fb-grid fb-tr{selected_cls}">'
                            f'  <b class="fb-id">{escape(row_id)}</b>'
                            f'  <span class="fb-time">{escape(str(row[1]))}</span>'
                            f'  <span class="fb-module">{escape(module_label(row[2]))}</span>'
                            f'  <span class="fb-text">{escape(str(row[3]))}</span>'
                            f'  <span>{_sentiment_pill_html(row[4], row[5])}</span>'
                            f'  <span class="fb-topics">{_topic_pills_html(row[6])}</span>'
                            f'  <span class="fb-col-en">{en_html}</span>'
                            f"</div>"
                        )
                        st.button(
                            f"Xem chi tiết {row_id}",
                            key=f"fb_select_{row_id}",
                            width="stretch",
                            on_click=_open_detail,
                            args=(row_id,),
                        )

    selected_id = s.get("selected")
    if selected_id:
        selected_row = next((r for r in rows if r[0] == selected_id), None)
        if selected_row:
            _detail_drawer(selected_row)
