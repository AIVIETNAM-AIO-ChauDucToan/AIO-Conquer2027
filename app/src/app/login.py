from pathlib import Path

import streamlit as st


def render_login(brand, sign_in):
    st.html(Path(__file__).with_name("login.css"))
    with st.container(key="login_screen", gap=None):
        with st.container(key="login_art", gap=None):
            with st.container(width=490, key="login_story", gap=None):
                brand()
                st.html("""
                    <span class="art-badge"><i aria-hidden="true">auto_awesome</i> AI-powered insights</span>
                    <h2>Lắng nghe học viên.<br>Cải thiện mỗi ngày.</h2>
                    <p class="art-description">Biến mọi góp ý thành những tín hiệu rõ ràng để xây dựng trải nghiệm học tập tốt hơn.</p>
                    <blockquote class="quote-card">
                        <span class="quote-icon" aria-hidden="true">“</span>
                        <p>mentor support nhiệt tình nhưng <mark>deadline gấp quá</mark></p>
                        <div class="quote-analysis"><span>↓ Negative · −2.5</span><span>Curriculum</span></div>
                    </blockquote>
                    <p class="privacy-row"><i aria-hidden="true">verified_user</i>Ẩn danh và bảo mật cho mọi học viên</p>
                """)
        with st.container(key="login_panel", gap=None):
            with st.container(key="login_card", width=400, gap=None):
                with st.container(key="mobile_logo"):
                    brand()
                st.html('<span class="login-eyebrow">CHÀO MỪNG TRỞ LẠI</span>')
                st.title("Đăng nhập", anchor=False)
                st.html('<p class="login-subtitle">Sử dụng tài khoản AIO của bạn để tiếp tục.</p>')
                with st.form("login", border=False):
                    st.text_input(
                        "Tên đăng nhập", value=st.session_state.get("remembered_email", ""), key="username",
                        placeholder="Nhập email AIO của bạn", autocomplete="username", icon=":material/person:",
                    )
                    st.text_input(
                        "Mật khẩu", key="login_password", type="password", autocomplete="current-password",
                        placeholder="Nhập mật khẩu", icon=":material/lock:",
                    )
                    with st.container(key="login_options", horizontal=True, vertical_alignment="center"):
                        st.checkbox("Ghi nhớ đăng nhập", value=True, key="remember_login")
                        st.html("""
                            <details class="login-help"><summary>Quên mật khẩu?</summary>
                                Liên hệ ban điều phối AIO để được hỗ trợ đặt lại mật khẩu.
                            </details>
                        """)
                    st.form_submit_button(
                        "Đăng nhập", type="primary", width="stretch", on_click=sign_in,
                        icon=":material/arrow_forward:", icon_position="right",
                    )
                    if st.session_state.get("login_error"):
                        st.error(st.session_state.login_error)
                st.html("""
                    <p class="login-contact"><i aria-hidden="true">help_outline</i>Chưa có tài khoản? Liên hệ ban điều phối AIO.</p>
                """)
            st.html("""
                <p class="login-privacy"><i aria-hidden="true">lock</i>Feedback của bạn được gửi ẩn danh tới ban điều phối.</p>
            """)
