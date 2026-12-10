from datetime import UTC, datetime
from html import escape

import streamlit as st

from app.auth_client import ApiError, SessionExpired
from app.feedback_time import age_label
from app.navigation import SUBMIT_FEEDBACK
from app.review_data import MODULE_ORDER, module_label, module_option
from app.session_ui import api_request


def _clear_filters():
    st.session_state.update(my_fb_module="Tất cả", my_fb_sort="Mới nhất", my_fb_query="")


def _confirm_delete(item_id):
    s = st.session_state
    try:
        api_request("DELETE", f"/reviews/{item_id}")
    except SessionExpired:
        return
    except ApiError as exc:
        if exc.status != 404:
            s.my_fb_warning = str(exc)
            return
        s.my_fb_warning = "Góp ý này không còn trong lịch sử của bạn."
    else:
        s.my_fb_deleted = True
    s.deleting_fb = None


def render_my_feedback(reviews, go):
    s = st.session_state
    with st.container(key="my_feedback_page"):
        with st.container(horizontal=True, vertical_alignment="center", key="my_fb_header"):
            with st.container(width="stretch", gap=None):
                st.title("Feedback của tôi")
                st.write("Lịch sử các góp ý bạn đã gửi. Bạn có thể xoá góp ý bất cứ lúc nào.")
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
        if s.pop("my_fb_deleted", False):
            st.success("Góp ý đã được gỡ khỏi lịch sử của bạn.", title="Đã xoá góp ý.", icon=":material/check_circle:")

        with st.container(border=True, horizontal=True, vertical_alignment="bottom", key="my_feedback_filters"):
            selected_module = st.selectbox(
                "Phạm vi",
                ["Tất cả", *MODULE_ORDER],
                format_func=lambda m: "Tất cả phạm vi" if m == "Tất cả" else module_option(m),
                key="my_fb_module",
            )
            sort_order = st.selectbox("Sắp xếp", ["Mới nhất", "Cũ nhất"], key="my_fb_sort")
            query = st.text_input("Tìm kiếm", placeholder="Tìm trong góp ý của bạn...", key="my_fb_query").strip().casefold()

        items = [
            item for item in reviews
            if (selected_module == "Tất cả" or item["module_type"] == selected_module)
            and query in f'{item["review_text"]} {item["module_type"]} {module_label(item["module_type"])}'.casefold()
        ]
        if sort_order == "Cũ nhất":
            items.reverse()

        with st.container(horizontal=True, vertical_alignment="center", key="my_fb_meta"):
            st.caption(f"Hiển thị **{len(items)}** trên **{len(reviews)}** feedback đã gửi", width="stretch")

        if not items:
            with st.container(border=True, key="my_fb_empty"):
                st.markdown(":material/forum:")
                if reviews:
                    st.markdown("**Không tìm thấy góp ý phù hợp**")
                    st.caption("Thử đổi phạm vi hoặc xoá từ khoá tìm kiếm để xem toàn bộ góp ý của bạn.")
                    st.button("Xoá bộ lọc", key="my_fb_reset", on_click=_clear_filters)
                else:
                    st.markdown("**Bạn chưa gửi feedback nào**")
                    st.button(
                        "Gửi feedback ngay",
                        key="my_fb_empty_cta",
                        icon=":material/send:",
                        type="primary",
                        on_click=go,
                        args=(SUBMIT_FEEDBACK,),
                    )
            return

        page_size = 10
        page_count = (len(items) + page_size - 1) // page_size
        if s.get("my_fb_page", 1) > page_count:
            s.my_fb_page = 1
        page = st.pagination(page_count, key="my_fb_page") if page_count > 1 else 1

        now = datetime.now(UTC)
        for item in items[(page - 1) * page_size:page * page_size]:
            item_id = item["id"]
            with st.container(border=True, key=f"my_fb_card_{item_id}"):
                with st.container(horizontal=True, vertical_alignment="center", key=f"my_fb_top_{item_id}"):
                    st.badge(module_label(item["module_type"]), color="green")
                    st.caption(f':material/schedule: {age_label(item["timestamp"], now)}')
                st.html(f'<p class="my-fb-body">{escape(item["review_text"])}</p>')
                if s.get("deleting_fb") == item_id:
                    with st.container(horizontal=True, vertical_alignment="center", key=f"my_fb_confirm_{item_id}"):
                        st.caption(":material/warning: Bạn chắc chắn muốn xoá góp ý này?", width="stretch")
                        st.button("Huỷ", key=f"cancel_del_{item_id}", on_click=s.update, kwargs={"deleting_fb": None})
                        st.button(
                            "Xác nhận xoá",
                            key=f"confirm_del_{item_id}",
                            type="primary",
                            icon=":material/delete:",
                            on_click=_confirm_delete,
                            args=(item_id,),
                        )
                else:
                    st.button(
                        "Xoá",
                        key=f"del_btn_{item_id}",
                        icon=":material/delete_outline:",
                        type="tertiary",
                        on_click=s.update,
                        kwargs={"deleting_fb": item_id},
                    )
