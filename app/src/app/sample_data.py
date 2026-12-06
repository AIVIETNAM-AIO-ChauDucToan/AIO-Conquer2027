import csv
import io

PAGES = ["Đăng nhập", "Gửi feedback", "Dashboard", "Feedback chi tiết", "Import dữ liệu", "Feedback của tôi"]
MODULES = {"Chung": "Về AIO nói chung", "M01": "Python cơ bản", "M02": "Toán cho AI", "M03": "Machine Learning"}
TOPICS = ("lecturer", "curriculum", "facility", "others")
TOPIC_LABELS = {
    "lecturer": "Lecturer",
    "curriculum": "Curriculum",
    "facility": "Facility",
    "others": "Others",
}
TOPIC_HINTS = (
    "Giảng viên / Mentor",
    "Nội dung / Bài tập",
    "Cơ sở / Nền tảng",
    "Khác",
)
COLUMNS = ["ID", "Thời gian", "Module", "Feedback", "Sentiment", "Điểm", "Topic", "EN"]
ROWS = [
    ["#A7F3", "28/11 · 09:15", "M01", "mentor support nhiệt tình nhưng deadline gấp quá", "Negative", -2.5, "Curriculum", 3],
    ["#B2D9", "28/11 · 08:42", "M03", "Thầy dạy rất hay, dễ hiểu 😍", "Positive", 3.4, "Lecturer", 0],
    ["#C21B", "27/11 · 21:08", "M02", "slide khong ro rang, nhieu cho kho hieu", "Negative", -3.2, "Curriculum", 0],
    ["#D4E2", "27/11 · 20:15", "M02", "zoom hay bị lag, wifi phòng lab yếu", "Negative", -2.8, "Facility", 2],
    ["#E8A1", "27/11 · 19:30", "M01", "TA trả lời câu hỏi nhanh, office hour ok", "Positive", 2.8, "Lecturer", 3],
    ["#F6C4", "27/11 · 18:55", "Chung", "Lớp học vào tối thứ 3", "Neutral", 0, "Others", 0],
]
RECENT = [
    {
        "id": "fb-1",
        "module": "M01",
        "message": "TA trả lời câu hỏi nhanh, office hour rất hữu ích...",
        "age": "2 giờ trước",
        "hours_ago": 2,
        "edited": False,
    },
    {
        "id": "fb-2",
        "module": "Chung",
        "message": "Không gian học rất thoải mái, mọi người hỗ trợ nhau tốt.",
        "age": "Hôm qua",
        "hours_ago": 26,
        "edited": False,
    },
    {
        "id": "fb-3",
        "module": "M03",
        "message": "Phần model deployment hơi nhanh, mong có thêm ví dụ.",
        "age": "3 ngày trước",
        "hours_ago": 72,
        "edited": False,
    },
]
KEYWORDS = {"deadline": 312, "bài tập": 268, "khó hiểu": 227, "project": 182, "thời gian": 151}


def csv_bytes(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")
