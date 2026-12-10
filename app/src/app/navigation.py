LOGIN = "Đăng nhập"
SUBMIT_FEEDBACK = "Gửi feedback"
DASHBOARD = "Dashboard"
FEEDBACK_DETAIL = "Feedback chi tiết"
IMPORT_DATA = "Import dữ liệu"
MY_FEEDBACK = "Feedback của tôi"

# The first destination in each menu is the role's home page.
ROLE_MENUS = {
    "user": {
        SUBMIT_FEEDBACK: (SUBMIT_FEEDBACK, "send"),
        MY_FEEDBACK: (MY_FEEDBACK, "forum"),
    },
    "admin": {
        DASHBOARD: (DASHBOARD, "dashboard"),
        FEEDBACK_DETAIL: (FEEDBACK_DETAIL, "forum"),
        IMPORT_DATA: ("Import / Phân tích nhanh", "upload_file"),
    },
}
