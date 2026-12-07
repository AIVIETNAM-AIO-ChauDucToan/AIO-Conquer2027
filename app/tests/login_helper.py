from unittest.mock import patch

import httpx


def sign_in(app, role):
    username = f"{role}@example.com"
    app.text_input(key="username").set_value(username)
    app.text_input(key="login_password").set_value("test-password")
    response = httpx.Response(
        200,
        request=httpx.Request("GET", "http://localhost/auth/me"),
        json={"data": {"username": username, "role": role}},
    )
    with patch("httpx.get", return_value=response) as authenticate:
        next(button for button in app.button if button.label == "Đăng nhập").click().run()
    assert authenticate.call_args.kwargs["auth"] == (username, "test-password")
    assert not any(button.key == "switch_account" for button in app.button)
    role_label = "Student" if role == "user" else "Admin"
    assert any(
        'class="rail-user"' in item.body and username in item.body and f"<small>{role_label}</small>" in item.body
        for item in app.sidebar.get("html")
    )


def sign_out(app):
    next(button for button in app.button if button.label == "Đăng xuất").click().run()
    assert app.title[0].value == "Đăng nhập"
