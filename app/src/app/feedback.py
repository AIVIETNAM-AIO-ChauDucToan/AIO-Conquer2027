from html import escape

import streamlit as st

from app.ai_models_view import ai_error_message, model_option_label
from app.auth_client import ApiError, SessionExpired
from app.review_data import (
    ENGLISH_GLOSSARY,
    SENTIMENT_LABELS,
    TOPIC_LABELS,
    UNLABELED,
    english_matches,
    module_label,
)
from app.session_ui import api_request

PAGE_SIZE = 5
DEFAULT_AI_VARIANT = "augmented"
SENTIMENT_OPTIONS = list(SENTIMENT_LABELS.values())
SENTIMENT_API_VALUES = {label: key for key, label in SENTIMENT_LABELS.items()}
TOPIC_OPTIONS = list(TOPIC_LABELS.values())
TOPIC_API_VALUES = {label: key for key, label in TOPIC_LABELS.items()}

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


def _load_ai_models():
    s = st.session_state
    if not s.get("fb_ai_models_loaded"):
        try:
            s.fb_ai_models_cache = api_request("GET", "/admin/ai/models", timeout=15)
            s.fb_ai_models_error = None
        except SessionExpired:
            st.rerun()
        except ApiError as exc:
            s.fb_ai_models_cache = []
            s.fb_ai_models_error = ai_error_message(exc)
        s.fb_ai_models_loaded = True
    return s.fb_ai_models_cache, s.fb_ai_models_error


def _load_review_analysis(review_id):
    cache = st.session_state.setdefault("fb_last_analysis", {})
    if review_id not in cache:
        try:
            cache[review_id] = api_request(
                "GET", f"/admin/reviews/{review_id}/analysis", timeout=15
            )
        except SessionExpired:
            st.rerun()
        except ApiError:
            return None
    return cache.get(review_id)


def _select_ai_model(models, key):
    by_name = {model["model_name"]: model for model in models}
    names = list(by_name)
    active = next((model for model in models if model.get("is_active")), None)
    if st.session_state.get(key) not in by_name:
        st.session_state[key] = active["model_name"] if active else names[0]
    selected_name = st.selectbox(
        "Model AI",
        names,
        format_func=lambda name: model_option_label(by_name[name]),
        key=key,
    )
    return selected_name, by_name[selected_name]


def _render_score_explanation(analysis):
    analysis = analysis or {}
    model_name = analysis.get("model_name")
    model_version = analysis.get("model_version")
    sentiment_score = analysis.get("sentiment_score")
    topic_score = analysis.get("topic_score")
    keywords = analysis.get("keywords")
    no_scores = sentiment_score is None and topic_score is None
    manual_version = not model_name and model_version == "manual" and no_scores
    model = model_name or (None if manual_version else model_version)
    has_details = model or not no_scores or keywords

    if analysis.get("source") == "legacy":
        st.caption("Dữ liệu phân tích từ phiên bản trước.")
    elif manual_version or (not has_details and (analysis.get("sentiment") or analysis.get("topic"))):
        st.caption("Nhãn được admin chỉnh sửa thủ công.")
    elif not has_details:
        st.caption("Dữ liệu hiện có chưa bao gồm điểm cảm xúc.")
        return

    meta_parts = []
    if model:
        meta_parts.append(f"Model: `{model}`")
    if sentiment_score is not None:
        meta_parts.append(f"Điểm cảm xúc: `{sentiment_score:+.4f}`")
    if topic_score is not None:
        meta_parts.append(f"Điểm chủ đề: `{topic_score:.4f}`")
    if meta_parts:
        st.caption(" · ".join(meta_parts))

    if sent_probs := analysis.get("sentiment_probabilities"):
        st.caption(
            "Sentiment: "
            + " · ".join(
                f"{SENTIMENT_LABELS.get(k, k)} {prob:.0%}" for k, prob in sent_probs.items()
            )
        )
    if topic_probs := analysis.get("topic_probabilities"):
        st.caption(
            "Chủ đề: "
            + " · ".join(
                f"{TOPIC_LABELS.get(k, k)} {prob:.0%}" for k, prob in topic_probs.items()
            )
        )
    if keywords:
        st.caption(
            "Từ khoá nổi bật: "
            + ", ".join(f"`{item['term']}` ({item['weight']:+.2f})" for item in keywords)
        )


@st.dialog("Chi tiết feedback", width=460, position="right", on_dismiss=_close_detail)
def _detail_drawer(row, models=(), ai_error=None):
    row_id = row[0]
    review_id = int(row_id.lstrip("#"))
    cached = _load_review_analysis(review_id)
    score_value = (
        cached["sentiment_score"]
        if row[5] is None and cached and cached.get("sentiment_score") is not None
        else row[5]
    )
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
        f'  <div><div class="drawer-label">SENTIMENT</div>{_sentiment_pill_html(row[4], score_value, with_dot=True)}</div>'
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
        _render_score_explanation(cached)

    with st.expander("DỰ ĐOÁN LẠI BẰNG AI", expanded=True):
        if notice := st.session_state.pop("fb_drawer_notice", None):
            st.success(notice)
        if error := st.session_state.pop("fb_drawer_error", None):
            st.error(error)

        if ai_error:
            st.caption(ai_error)
        elif not models:
            st.caption("Chưa có model AI nào. Hãy pre-warm model ở mục Quản lý AI.")
        else:
            selected_name, selected_model = _select_ai_model(models, f"fb_drawer_model_{review_id}")
            if selected_model.get("status") != "pre-warm":
                st.caption("Model đang sleep — hãy pre-warm ở mục Quản lý AI trước.")
            if st.button(
                "Dự đoán lại",
                key=f"fb_drawer_predict_{review_id}",
                type="primary",
                icon=":material/auto_awesome:",
                disabled=selected_model.get("status") != "pre-warm",
            ):
                try:
                    result = api_request(
                        "POST",
                        f"/admin/reviews/{review_id}/analyze",
                        json={"model_name": selected_name, "variant": DEFAULT_AI_VARIANT},
                        timeout=30,
                    )
                except SessionExpired:
                    st.rerun()
                except ApiError as exc:
                    st.session_state.fb_drawer_error = ai_error_message(exc)
                    st.rerun()
                st.session_state.setdefault("fb_last_analysis", {})[review_id] = result
                st.session_state.pop(f"fb_edit_sentiment_{review_id}", None)
                st.session_state.pop(f"fb_edit_topic_{review_id}", None)
                pred_sent = SENTIMENT_LABELS.get(result["sentiment"], result["sentiment"])
                pred_topic = TOPIC_LABELS.get(result["topic"], result["topic"])
                st.session_state.fb_drawer_notice = (
                    f"Đã dự đoán bằng `{result['model_name']}`: "
                    f"Sentiment **{pred_sent}**, Chủ đề **{pred_topic}**."
                )
                st.rerun()

    with st.expander("CHỈNH SỬA NHÃN THỦ CÔNG", expanded=True):
        sent_key = f"fb_edit_sentiment_{review_id}"
        topic_key = f"fb_edit_topic_{review_id}"
        if sent_key not in st.session_state or st.session_state[sent_key] not in SENTIMENT_OPTIONS:
            st.session_state[sent_key] = row[4] if row[4] in SENTIMENT_OPTIONS else "Neutral"
        if topic_key not in st.session_state or st.session_state[topic_key] not in TOPIC_OPTIONS:
            st.session_state[topic_key] = row[6] if row[6] in TOPIC_OPTIONS else "Others"

        col_sent, col_topic = st.columns(2)
        new_sentiment = col_sent.selectbox("Sentiment", SENTIMENT_OPTIONS, key=sent_key)
        new_topic = col_topic.selectbox("Chủ đề", TOPIC_OPTIONS, key=topic_key)
        if st.button(
            "Lưu nhãn",
            key=f"fb_edit_save_{review_id}",
            icon=":material/save:",
        ):
            try:
                api_request(
                    "PATCH",
                    f"/admin/reviews/{review_id}",
                    json={
                        "sentiment": SENTIMENT_API_VALUES[new_sentiment],
                        "topic": TOPIC_API_VALUES[new_topic],
                    },
                    timeout=15,
                )
            except SessionExpired:
                st.rerun()
            except ApiError as exc:
                st.session_state.fb_drawer_error = str(exc)
                st.rerun()
            (st.session_state.get("fb_last_analysis") or {}).pop(review_id, None)
            st.session_state.fb_drawer_notice = (
                f"Đã cập nhật thủ công: Sentiment **{new_sentiment}**, Chủ đề **{new_topic}**."
            )
            st.rerun()


def feedback(rows, reset_filters=None):
    s = st.session_state
    s.setdefault("urgent_only", False)
    s.setdefault("fb_sort", "Mới nhất")
    sentiment_rank = {"Negative": 0, "Neutral": 1, "Positive": 2}
    models, ai_error = _load_ai_models()

    with st.container(border=True, key="fb_table_card", gap=None):
        if notice := s.pop("fb_ai_notice", None):
            st.success(notice)
        if error := s.pop("fb_ai_error", None):
            st.error(error)

        filtered = list(rows)
        with st.container(
            horizontal=True,
            vertical_alignment="center",
            horizontal_alignment="distribute",
            key="fb_table_toolbar",
        ):
            st.checkbox("Chỉ hiện cần xử lý gấp", key="urgent_only")
            with st.container(horizontal=True, vertical_alignment="center", width="content"):
                order = st.selectbox(
                    "Sắp xếp",
                    ["Mới nhất", "Tiêu cực trước", "Tích cực trước"],
                    format_func=lambda v: f"Sắp xếp: {v}",
                    label_visibility="collapsed",
                    key="fb_sort",
                    width=210,
                )
                with st.popover("Dự đoán AI", icon=":material/auto_awesome:"):
                    if ai_error:
                        st.error(ai_error)
                    elif not models:
                        st.caption("Chưa có model AI nào. Hãy train và pre-warm ở mục Quản lý AI.")
                    else:
                        selected_name, selected_model = _select_ai_model(models, "fb_batch_model")
                        mode = st.radio(
                            "Phạm vi dự đoán",
                            ["Chỉ feedback chưa có nhãn", "Dự đoán lại tất cả feedback đang lọc"],
                            key="fb_batch_mode",
                        )
                        repredict_all = mode == "Dự đoán lại tất cả feedback đang lọc"
                        target_ids = [
                            int(row[0].lstrip("#"))
                            for row in filtered
                            if repredict_all or row[4] == UNLABELED
                        ][:500]
                        st.caption(f"Áp dụng cho {len(target_ids)} feedback đang lọc (tối đa 500/lượt).")
                        if selected_model.get("status") != "pre-warm":
                            st.caption("Model đang ở trạng thái sleep — hãy pre-warm ở mục Quản lý AI.")
                        if st.button(
                            "Chạy dự đoán",
                            key="fb_batch_predict_btn",
                            type="primary",
                            disabled=selected_model.get("status") != "pre-warm" or not target_ids,
                        ):
                            try:
                                result = api_request(
                                    "POST",
                                    "/admin/reviews/analyze",
                                    json={
                                        "model_name": selected_name,
                                        "variant": DEFAULT_AI_VARIANT,
                                        "review_ids": target_ids,
                                    },
                                    timeout=60,
                                )
                            except SessionExpired:
                                st.rerun()
                            except ApiError as exc:
                                s.fb_ai_error = ai_error_message(exc)
                                st.rerun()
                            s.pop("fb_last_analysis", None)
                            s.fb_ai_notice = (
                                f"Đã dự đoán {result['analyzed_count']} feedback bằng "
                                f"`{result['model_name']}`."
                            )
                            st.rerun()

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
            _detail_drawer(selected_row, models, ai_error)
