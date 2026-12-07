from html import escape

import streamlit as st

from app.feedback_time import age_label, elapsed_since, remaining_hours, utc_now
from app.navigation import SUBMIT_FEEDBACK
from app.sample_data import MODULES

MODULE_ORDER = ["M01", "Chung", "M02", "M03"]


def _clear_filters():
    st.session_state.my_fb_module = "Tất cả"
    st.session_state.my_fb_sort = "Mới nhất"
    st.session_state.my_fb_query = ""


def _start_edit(item):
    s = st.session_state
    s.editing_fb = item["id"]
    s.deleting_fb = None
    s[f"edit_mod_{item['id']}"] = item["module"]
    s[f"edit_msg_{item['id']}"] = item["message"]


def _editable_item(item_id):
    s = st.session_state
    item = next((item for item in s.recent if item["id"] == item_id), None)
    if item is not None and remaining_hours(elapsed_since(item, utc_now())):
        return item
    s.editing_fb = None
    s.deleting_fb = None
    s.my_fb_warning = "Góp ý này không còn có thể chỉnh sửa hoặc xoá."
    return None


def _save_edit(item_id):
    s = st.session_state
    item = _editable_item(item_id)
    if item is None:
        return
    item["module"] = s[f"edit_mod_{item_id}"]
    item["message"] = s[f"edit_msg_{item_id}"].strip()
    item["edited"] = True
    s.editing_fb = None
    s.my_fb_notice = ("Đã cập nhật góp ý.", "Nội dung góp ý mới của bạn đã được lưu ẩn danh.")


def _confirm_delete(item_id):
    s = st.session_state
    item = _editable_item(item_id)
    if item is None:
        return
    s.recent.remove(item)
    s.deleting_fb = None
    if s.get("editing_fb") == item_id:
        s.editing_fb = None
    s.my_fb_notice = ("Đã xoá góp ý.", "Góp ý đã được gỡ khỏi lịch sử của bạn.")


def render_my_feedback(go):
    s = st.session_state
    s.setdefault("my_fb_module", "Tất cả")
    s.setdefault("my_fb_sort", "Mới nhất")
    s.setdefault("my_fb_query", "")

    with st.container(key="my_feedback_page"):
        with st.container(horizontal=True, vertical_alignment="center", key="my_fb_header"):
            with st.container(width="stretch", gap=None):
                st.title("Feedback của tôi")
                st.write(
                    "Lịch sử các góp ý bạn đã gửi. Bạn có thể chỉnh sửa hoặc xoá trong vòng **24 giờ** sau khi gửi."
                )
            st.button(
                "Gửi feedback mới",
                key="my_fb_new_btn",
                icon=":material/add:",
                type="primary",
                on_click=go,
                args=(SUBMIT_FEEDBACK,),
            )

        warning = s.pop("my_fb_warning", None)
        if warning:
            st.warning(warning)
        notice = s.pop("my_fb_notice", None)
        if notice:
            st.success(notice[1], title=notice[0], icon=":material/check_circle:")

        with st.container(border=True, horizontal=True, vertical_alignment="bottom", key="my_feedback_filters"):
            selected_module = st.selectbox(
                "Phạm vi",
                ["Tất cả", *MODULE_ORDER],
                format_func=lambda m: "Tất cả phạm vi" if m == "Tất cả" else f"{m} – {MODULES[m]}",
                key="my_fb_module",
            )
            sort_order = st.selectbox("Sắp xếp", ["Mới nhất", "Cũ nhất"], key="my_fb_sort")
            query = st.text_input(
                "Tìm kiếm",
                placeholder="Tìm trong góp ý của bạn...",
                key="my_fb_query",
            ).strip().casefold()

        items = [
            item
            for item in s.recent
            if (selected_module == "Tất cả" or item["module"] == selected_module)
            and (not query or query in item["message"].casefold() or query in item["module"].casefold())
        ]
        if sort_order == "Cũ nhất":
            items = list(reversed(items))

        with st.container(horizontal=True, vertical_alignment="center", key="my_fb_meta"):
            st.caption(f"Hiển thị **{len(items)}** trên **{len(s.recent)}** feedback đã gửi", width="stretch")
            st.badge("Luôn ẩn danh", color="green", icon=":material/verified_user:")

        if not items:
            with st.container(border=True, key="my_fb_empty"):
                st.markdown(":material/forum:")
                if s.recent:
                    st.markdown("**Không tìm thấy góp ý phù hợp**")
                    st.caption("Thử đổi phạm vi hoặc xoá từ khoá tìm kiếm để xem toàn bộ góp ý của bạn.")
                    st.button("Xoá bộ lọc", key="my_fb_reset", on_click=_clear_filters)
                else:
                    st.markdown("**Bạn chưa gửi feedback nào**")
                    st.caption("Mọi chia sẻ của bạn đều ẩn danh và giúp AIO cải thiện trải nghiệm học tập.")
                    st.button(
                        "Gửi feedback ngay",
                        key="my_fb_empty_cta",
                        icon=":material/send:",
                        type="primary",
                        on_click=go,
                        args=(SUBMIT_FEEDBACK,),
                    )
            return

        now = utc_now()
        for item in items:
            item_id = item["id"]
            elapsed = elapsed_since(item, now)
            remaining = remaining_hours(elapsed)
            with st.container(border=True, key=f"my_fb_card_{item_id}"):
                with st.container(horizontal=True, vertical_alignment="center", key=f"my_fb_top_{item_id}"):
                    with st.container(horizontal=True, vertical_alignment="center", width="stretch"):
                        st.badge(item["module"], color="green")
                        if item.get("edited"):
                            st.badge("Đã sửa", color="gray")
                        st.caption(f":material/schedule: {age_label(elapsed)}")
                    if remaining:
                        st.badge(f"Còn {remaining} giờ để sửa", color="green", icon=":material/edit_note:")
                    else:
                        st.badge("Đã khoá", color="gray", icon=":material/lock:")

                if remaining and s.get("editing_fb") == item_id:
                    st.selectbox(
                        "Phạm vi *",
                        MODULE_ORDER,
                        format_func=lambda m: f"{m} – {MODULES[m]}",
                        key=f"edit_mod_{item_id}",
                    )
                    edited_text = st.text_area("Feedback *", key=f"edit_msg_{item_id}", height=120)
                    words = len(edited_text.split())
                    st.html(
                        f'<div class="feedback-help"><span>Chỉnh sửa góp ý của bạn.</span>'
                        f'<span class="{"ready" if words >= 5 else ""}">{words} từ · tối thiểu 5 từ</span></div>'
                    )
                    with st.container(horizontal=True, vertical_alignment="center", key=f"my_fb_edit_actions_{item_id}"):
                        st.button(
                            "Lưu thay đổi",
                            key=f"save_fb_{item_id}",
                            icon=":material/check:",
                            type="primary",
                            disabled=words < 5,
                            on_click=_save_edit,
                            args=(item_id,),
                        )
                        st.button(
                            "Huỷ",
                            key=f"cancel_edit_{item_id}",
                            on_click=s.update,
                            kwargs={"editing_fb": None},
                        )
                else:
                    st.html(f'<p class="my-fb-body">{escape(item["message"])}</p>')
                    if remaining:
                        if s.get("deleting_fb") == item_id:
                            with st.container(horizontal=True, vertical_alignment="center", key=f"my_fb_confirm_{item_id}"):
                                st.caption(":material/warning: Bạn chắc chắn muốn xoá góp ý này?", width="stretch")
                                st.button(
                                    "Huỷ",
                                    key=f"cancel_del_{item_id}",
                                    on_click=s.update,
                                    kwargs={"deleting_fb": None},
                                )
                                st.button(
                                    "Xác nhận xoá",
                                    key=f"confirm_del_{item_id}",
                                    type="primary",
                                    icon=":material/delete:",
                                    on_click=_confirm_delete,
                                    args=(item_id,),
                                )
                        else:
                            with st.container(horizontal=True, vertical_alignment="center", key=f"my_fb_actions_{item_id}"):
                                st.button(
                                    "Sửa",
                                    key=f"edit_btn_{item_id}",
                                    icon=":material/edit:",
                                    type="tertiary",
                                    on_click=_start_edit,
                                    args=(item,),
                                )
                                st.button(
                                    "Xoá",
                                    key=f"del_btn_{item_id}",
                                    icon=":material/delete_outline:",
                                    type="tertiary",
                                    on_click=s.update,
                                    kwargs={"deleting_fb": item_id, "editing_fb": None},
                                )
