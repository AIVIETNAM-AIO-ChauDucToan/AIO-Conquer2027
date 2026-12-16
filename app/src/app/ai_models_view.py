from html import escape

import streamlit as st

from app.auth_client import ApiError, SessionExpired
from app.session_ui import api_request


STATUS_LABELS = {"loaded": "Đã nạp", "unloaded": "Chưa nạp"}


def ai_error_message(error: ApiError) -> str:
    if error.code == "AI_503_SERVICE_UNAVAILABLE" or error.status == 503:
        return "Dịch vụ AI hiện chưa sẵn sàng. Kiểm tra AI_SERVICE_URL và service AI."
    if error.code == "AI_409_MODEL_NOT_LOADED" or error.status == 409:
        return "Model chưa được nạp hoặc chưa có model nào được chọn. Hãy nạp model trước khi phân tích."
    if error.code == "AI_404_MODEL_NOT_FOUND" or error.status == 404:
        return "Không tìm thấy model đã chọn (chưa được train hoặc tên không hợp lệ)."
    return str(error)


def model_option_label(model: dict) -> str:
    name = model["model_name"]
    if model.get("is_active"):
        return f"{name} · đã nạp · đang dùng"
    if model.get("status") == "loaded":
        return f"{name} · đã nạp"
    return f"{name} · chưa nạp"


def _render_models_table(models: list[dict]) -> None:
    rows = []
    for model in models:
        status_text = STATUS_LABELS.get(model.get("status"), "Chưa nạp")
        if model.get("is_active"):
            status_text += " · đang dùng"
        rows.append(
            "<tr>"
            f"<td><code>{escape(model['model_name'])}</code></td>"
            f"<td>{escape(status_text)}</td>"
            f"<td>{escape(model.get('artifact_format') or 'joblib')}</td>"
            f"<td>{escape(model.get('device') or '—')}</td>"
            f"<td>{escape(model.get('model_version') or '—')}</td>"
            f"<td>{escape(model.get('description') or '—')}</td>"
            "</tr>"
        )
    headers = "".join(
        f'<th scope="col">{label}</th>'
        for label in ("Model", "Trạng thái", "Định dạng", "Thiết bị", "Phiên bản", "Mô tả")
    )
    st.html(
        '<div class="review-scroll" tabindex="0">'
        '<table aria-label="Danh sách model AI">'
        f"<thead><tr>{headers}</tr></thead>"
        f'<tbody>{"".join(rows)}</tbody>'
        "</table></div>"
    )


def render_ai_models():
    s = st.session_state
    title, action = st.columns([3, 1], vertical_alignment="center")
    title.title("Quản lý AI")
    title.caption("Chọn model, nạp lên bộ nhớ và quản lý trạng thái các model AI.")
    with action.container(horizontal=True, horizontal_alignment="right"):
        st.button("Làm mới", key="ai_refresh_btn", icon=":material/refresh:")

    if notice := s.pop("ai_notice", None):
        st.success(notice)
    if error := s.pop("ai_error", None):
        st.error(error)

    try:
        models = api_request("GET", "/admin/ai/models", timeout=15)
    except SessionExpired:
        st.rerun()
    except ApiError as exc:
        st.error(ai_error_message(exc))
        return

    active = next((model for model in models if model.get("is_active")), None)

    with st.container(border=True, key="ai_model_control"):
        st.subheader("Chọn & nạp model")
        if not models:
            st.info("Chưa có model nào được train. Hãy chạy CLI training trong service AI trước.")
            return

        by_name = {model["model_name"]: model for model in models}
        names = list(by_name)
        if s.get("ai_selected_model") not in by_name:
            s.ai_selected_model = active["model_name"] if active else names[0]

        selected_name = st.selectbox(
            "Chọn model",
            names,
            format_func=lambda name: model_option_label(by_name[name]),
            label_visibility="collapsed",
            key="ai_selected_model",
        )
        selected = by_name[selected_name]

        with st.container(horizontal=True):
            prewarm_clicked = st.button(
                "Nạp model",
                key="ai_prewarm_btn",
                type="primary",
                icon=":material/bolt:",
            )
            unload_clicked = st.button(
                "Gỡ khỏi bộ nhớ",
                key="ai_unload_btn",
                icon=":material/eject:",
                disabled=selected.get("status") != "loaded",
            )

        if prewarm_clicked:
            try:
                info = api_request(
                    "POST",
                    "/admin/ai/prewarm",
                    json={"model_name": selected_name},
                    timeout=30,
                )
            except SessionExpired:
                st.rerun()
            except ApiError as exc:
                s.ai_error = ai_error_message(exc)
                st.rerun()
            s.pop("fb_ai_models_loaded", None)
            s.ai_notice = (
                f"Đã nạp và chọn model `{info['model_name']}` "
                f"({info.get('device') or 'cpu'})."
            )
            st.rerun()

        if unload_clicked:
            try:
                info = api_request("DELETE", f"/admin/ai/models/{selected_name}", timeout=15)
            except SessionExpired:
                st.rerun()
            except ApiError as exc:
                s.ai_error = ai_error_message(exc)
                st.rerun()
            s.pop("fb_ai_models_loaded", None)
            s.ai_notice = (
                f"Đã gỡ model `{info['model_name']}` khỏi bộ nhớ (trạng thái chưa nạp)."
            )
            st.rerun()

    with st.container(border=True, key="ai_model_list"):
        st.subheader("Danh sách model hiện có")
        _render_models_table(models)
