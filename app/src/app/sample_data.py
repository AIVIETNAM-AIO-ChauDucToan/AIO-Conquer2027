import csv
import io

PAGES = ["Đăng nhập", "Gửi feedback", "Dashboard", "Feedback chi tiết", "Import dữ liệu"]
MODULES = {"Chung": "Về AIO nói chung", "M01": "Python cơ bản", "M02": "Toán cho AI", "M03": "Machine Learning"}
COLUMNS = ["ID", "Thời gian", "Module", "Feedback", "Sentiment", "Điểm", "Topic", "EN"]
ROWS = [
    ["#A7F3", "28/11 · 09:15", "M01", "mentor support nhiệt tình nhưng deadline gấp quá", "Negative", -2.5, "Curriculum", 3],
    ["#B2D9", "28/11 · 08:42", "M03", "Thầy dạy rất hay, dễ hiểu 😍", "Positive", 3.4, "Lecturer", 0],
    ["#C21B", "27/11 · 21:08", "M02", "slide khong ro rang, nhieu cho kho hieu", "Negative", -3.2, "Curriculum", 0],
    ["#E8A1", "27/11 · 19:30", "M01", "TA trả lời câu hỏi nhanh, office hour ok", "Positive", 2.8, "Lecturer", 3],
    ["#F6C4", "27/11 · 18:55", "Chung", "Lớp học vào tối thứ 3", "Neutral", 0, "Other", 0],
]
RECENT = [
    ("M01", "TA trả lời câu hỏi nhanh, office hour rất hữu ích...", "2 giờ trước"),
    ("Chung", "Không gian học rất thoải mái, mọi người hỗ trợ nhau tốt.", "Hôm qua"),
    ("M03", "Phần model deployment hơi nhanh, mong có thêm ví dụ.", "3 ngày trước"),
]
KEYWORDS = {"deadline": 312, "bài tập": 268, "khó hiểu": 227, "project": 182, "thời gian": 151}


def csv_bytes(header, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")
