from html import escape
import re
import unicodedata

import streamlit as st

from app.sample_data import TOPIC_LABELS

PAGE_SIZE = 5

SENTIMENT_META = {
    "Positive": ("↑", "Positive"),
    "Negative": ("↓", "Negative"),
    "Neutral": ("•", "Neutral"),
}

ENGLISH_GLOSSARY = {
    "office hour": "giờ hỗ trợ",
    "mentor": "trợ giảng",
    "support": "hỗ trợ",
    "deadline": "hạn nộp",
    "slide": "bài giảng",
    "project": "dự án",
    "zoom": "lớp trực tuyến",
    "wifi": "mạng wifi",
    "lag": "giật lag",
    "lab": "phòng thực hành",
    "ok": "ổn",
    "ta": "trợ giảng",
    "useful": "hữu ích",
    "helpful": "nhiệt tình",
    "good": "tốt",
    "bad": "tệ",
}

TOKEN_SCORES = {
    "nhiệt tình": 2.0,
    "nhiet tinh": 2.0,
    "dễ hiểu": 2.0,
    "de hieu": 2.0,
    "rõ ràng": 2.0,
    "khong ro rang": -2.0,
    "không rõ ràng": -2.0,
    "khó hiểu": -2.0,
    "kho hieu": -2.0,
    "gấp": -2.0,
    "gap": -2.0,
    "hay": 2.0,
    "nhanh": 1.0,
    "ok": 1.0,
    "lag": -2.0,
    "yếu": -2.0,
    "yeu": -2.0,
    "tốt": 2.0,
    "tệ": -2.0,
    "kém": -2.0,
    "chậm": -1.0,
    "hữu ích": 2.0,
    "useful": 2.0,
    "helpful": 2.0,
    "good": 2.0,
    "bad": -2.0,
    "thoải mái": 1.0,
    "ổn": 1.0,
    "chán": -2.0,
}

INTENSIFIERS = {
    "quá": 1.5,
    "qua": 1.5,
    "rất": 1.5,
    "rat": 1.5,
    "nhiều": 1.3,
    "nhieu": 1.3,
    "hơi": 0.8,
    "hoi": 0.8,
}

PRESET_DETAILS = {
    "#A7F3": {
        "tokens": [
            ("mentor", "en"),
            (" ", None),
            ("support", "en"),
            (" ", None),
            ("nhiệt tình", "pos"),
            (" nhưng ", None),
            ("deadline", "en"),
            (" ", None),
            ("gấp quá", "neg"),
        ],
        "english": [("mentor", "trợ giảng"), ("support", "hỗ trợ"), ("deadline", "hạn nộp")],
        "breakdown": [
            ("nhiệt tình", "+2.0", "+2.0", "pos"),
            ("gấp", "−2.0", "−3.0", "neg"),
            ("quá", "Nhấn mạnh ×1.5", "—", "muted"),
        ],
    }
}


def _fold(text):
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _format_score(score):
    if score is None:
        return "—"
    value = float(score)
    if value > 0:
        return f"+{value:.1f}"
    if value < 0:
        return f"−{abs(value):.1f}"
    return "0.0"


def _full_timestamp(stamp):
    text = str(stamp)
    if " · " in text:
        day, time = text.split(" · ", 1)
        if len(day) == 5 and "/" in day:
            return f"{day}/2026 lúc {time}"
        return f"{day} lúc {time}"
    return text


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


def _analyze_feedback(row):
    row_id, _, _, text, _, score, _, _ = row
    if row_id in PRESET_DETAILS:
        preset = PRESET_DETAILS[row_id]
        highlighted = "".join(
            f'<mark class="hl-{kind}">{escape(chunk)}</mark>' if kind else escape(chunk)
            for chunk, kind in preset["tokens"]
        )
        return highlighted, preset["english"], preset["breakdown"]

    candidates = []
    for phrase, val in TOKEN_SCORES.items():
        candidates.append((phrase, "pos" if val > 0 else "neg", val))
    for phrase in ENGLISH_GLOSSARY:
        if phrase not in TOKEN_SCORES:
            candidates.append((phrase, "en", None))
    candidates.sort(key=lambda item: len(item[0]), reverse=True)

    lower_text = text.casefold()
    occupied = [False] * len(text)
    spans = []
    english_found = []
    seen_en = set()
    breakdown = []
    seen_score = set()

    for phrase, kind, val in candidates:
        pattern = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", re.IGNORECASE)
        for match in pattern.finditer(lower_text):
            start, end = match.span()
            if any(occupied[start:end]):
                continue
            for idx in range(start, end):
                occupied[idx] = True
            surface = text[start:end]
            spans.append((start, end, kind, surface))
            if kind == "en" and phrase not in seen_en:
                seen_en.add(phrase)
                english_found.append((surface, ENGLISH_GLOSSARY[phrase]))
            elif kind in ("pos", "neg") and _fold(phrase) not in seen_score:
                seen_score.add(_fold(phrase))
                formatted = _format_score(val)
                breakdown.append((surface, formatted, formatted, kind))
                if phrase in ENGLISH_GLOSSARY and phrase not in seen_en:
                    seen_en.add(phrase)
                    english_found.append((surface, ENGLISH_GLOSSARY[phrase]))

    spans.sort(key=lambda item: item[0])
    pieces = []
    cursor = 0
    for start, end, kind, surface in spans:
        if start > cursor:
            pieces.append(escape(text[cursor:start]))
        pieces.append(f'<mark class="hl-{kind}">{escape(surface)}</mark>')
        cursor = end
    if cursor < len(text):
        pieces.append(escape(text[cursor:]))

    for word, factor in INTENSIFIERS.items():
        if re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", lower_text):
            breakdown.append((word, f"Nhấn mạnh ×{factor}", "—", "muted"))
            break

    return "".join(pieces) or escape(text), english_found, breakdown


def _open_detail(row_id):
    st.session_state.selected = row_id
    st.session_state.fb_editing = False


def _close_detail():
    st.session_state.selected = None
    st.session_state.fb_editing = False


@st.dialog("Chi tiết feedback", width=460, position="right", on_dismiss=_close_detail)
def _detail_drawer(row):
    s = st.session_state
    row_id = row[0]
    edited_labels = s.setdefault("edited_labels", set())
    highlighted_html, english_terms, breakdown = _analyze_feedback(row)
    total_score = _format_score(row[5])
    total_cls = "pos" if isinstance(row[5], (int, float)) and row[5] > 0 else ("neg" if isinstance(row[5], (int, float)) and row[5] < 0 else "muted")

    st.html(
        f'<div class="drawer-head">'
        f'  <div class="drawer-meta">'
        f'    <strong class="drawer-id">{escape(row_id)}</strong>'
        f'    <span class="fb-module">{escape(row[2])}</span>'
        f'    <span class="drawer-sep">|</span>'
        f'    <span class="drawer-role">Student</span>'
        f"  </div>"
        f'  <div class="drawer-time">{escape(_full_timestamp(row[1]))}</div>'
        f"</div>"
        f'<div class="drawer-section">'
        f'  <div class="drawer-label">TEXT GỐC</div>'
        f'  <div class="drawer-quote">{highlighted_html}</div>'
        f'  <div class="drawer-legend">'
        f'    <span><i class="leg-pos"></i>Tích cực</span>'
        f'    <span><i class="leg-neg"></i>Tiêu cực</span>'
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
        body_rows = "".join(
            f'<tr><td class="sc-term">{escape(term)}</td><td class="sc-base">{escape(base)}</td>'
            f'<td class="sc-final sc-{tone}">{escape(final)}</td></tr>'
            for term, base, final, tone in breakdown
        )
        if not body_rows:
            body_rows = '<tr><td colspan="3" class="sc-empty">Không phát hiện từ khoá cảm xúc nổi bật.</td></tr>'
        st.html(
            f'<div class="drawer-score-wrap"><table class="drawer-score-table">'
            f"<thead><tr><th>Từ</th><th>Điểm gốc</th><th class=\"sc-num\">Điểm cuối</th></tr></thead>"
            f"<tbody>{body_rows}</tbody>"
            f'<tfoot><tr><td colspan="2">Tổng điểm</td><td class="sc-final sc-{total_cls}">{escape(total_score)}</td></tr></tfoot>'
            f"</table></div>"
        )

    with st.container(border=True, key="drawer_edit_box"):
        note = "Đã chỉnh sửa thủ công bởi Admin" if row_id in edited_labels else "Nhãn do hệ thống tự động phân tích"
        with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
            with st.container(width="stretch", gap=None):
                st.markdown(":material/settings: **Sửa nhãn**")
                st.caption(note)
            if not s.get("fb_editing"):
                st.button(
                    "Chỉnh sửa",
                    key="drawer_edit_btn",
                    on_click=s.update,
                    kwargs={"fb_editing": True},
                )
        if s.get("fb_editing"):
            labels = ["Negative", "Neutral", "Positive"]
            topics = list(TOPIC_LABELS.values())
            current_topic = row[6].split(", ")[0]
            label = st.selectbox(
                "Sentiment",
                labels,
                index=labels.index(row[4]) if row[4] in labels else 1,
                key=f"label_{row_id}",
            )
            topic = st.selectbox(
                "Chủ đề",
                topics,
                index=topics.index(current_topic) if current_topic in topics else len(topics) - 1,
                key=f"topic_{row_id}",
            )
            with st.container(horizontal=True, vertical_alignment="center"):
                if st.button("Lưu thay đổi", key=f"save_label_{row_id}", type="primary", icon=":material/check:"):
                    row[4] = label
                    row[6] = topic
                    edited_labels.add(row_id)
                    s.fb_editing = False
                    st.rerun()
                st.button(
                    "Huỷ",
                    key=f"cancel_label_{row_id}",
                    on_click=s.update,
                    kwargs={"fb_editing": False},
                )


def feedback(rows, reset_filters=None):
    s = st.session_state
    s.setdefault("urgent_only", False)
    s.setdefault("fb_sort", "Mới nhất")

    with st.container(border=True, key="fb_table_card", gap=None):
        with st.container(
            horizontal=True,
            vertical_alignment="center",
            horizontal_alignment="distribute",
            key="fb_table_toolbar",
        ):
            urgent_only = st.checkbox("Chỉ hiện cần xử lý gấp", key="urgent_only")
            order = st.selectbox(
                "Sắp xếp",
                ["Mới nhất", "Điểm thấp nhất", "Điểm cao nhất"],
                format_func=lambda v: f"Sắp xếp: {v}",
                label_visibility="collapsed",
                key="fb_sort",
                width=210,
            )

        filtered = [r for r in rows if r[4] == "Negative"] if urgent_only else list(rows)
        if order == "Điểm thấp nhất":
            filtered.sort(key=lambda r: r[5] if isinstance(r[5], (int, float)) else 100)
        elif order == "Điểm cao nhất":
            filtered.sort(key=lambda r: -(r[5] if isinstance(r[5], (int, float)) else -100))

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
                            f'  <span class="fb-module">{escape(str(row[2]))}</span>'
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
        selected_row = next((r for r in s.records if r[0] == selected_id), None)
        if selected_row:
            _detail_drawer(selected_row)
