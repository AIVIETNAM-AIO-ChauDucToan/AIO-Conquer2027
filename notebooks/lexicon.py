"""Baseline viết tay: phân loại bằng danh sách từ khóa, không học từ dữ liệu.

Câu đầu vào là cột text_processed (đã tách từ, từ ghép nối bằng "_", chữ thường).
Muốn sửa baseline thì chỉ cần thêm / bớt từ trong các tập dưới đây.
Chỉ được chỉnh dựa trên tập dev, không nhìn câu của tập test.
"""
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin

# ---------- Sentiment ----------
POSITIVE = {
    "hay", "tốt", "nhiệt_tình", "dễ_hiểu", "vui", "vui_vẻ", "thích", "yêu_thích", "bổ_ích", "hữu_ích",
    "tận_tâm", "tận_tình", "chu_đáo", "thân_thiện", "gần_gũi", "thoải_mái", "sinh_động", "hấp_dẫn",
    "thú_vị", "hiệu_quả", "đầy_đủ", "rõ_ràng", "chi_tiết", "hợp_lý", "phù_hợp", "tuyệt_vời", "tuyệt",
    "xuất_sắc", "giỏi", "ok", "ổn", "hài_lòng", "cảm_ơn", "hỗ_trợ", "quan_tâm", "đúng_giờ", "sôi_nổi",
    "good", "great", "excellent", "nice", "helpful", "interesting", "useful", "clear", "friendly",
    "enthusiastic", "amazing", "love", "like", "best", "easy",
}
NEGATIVE = {
    "tệ", "kém", "dở", "chán", "buồn_ngủ", "khó_hiểu", "khó_khăn", "nhàm_chán", "đơn_điệu", "mệt",
    "mệt_mỏi", "áp_lực", "quá_tải", "thiếu", "yếu", "chậm", "trễ", "muộn", "hư", "hỏng", "cũ", "lỗi",
    "nóng", "ồn", "chật", "bất_tiện", "lan_man", "khô_khan", "sơ_sài", "qua_loa", "khó_chịu", "thất_vọng",
    "phàn_nàn", "gấp", "nặng", "không_hiểu", "bad", "poor", "boring", "terrible", "worst", "difficult",
    "hard", "slow", "late", "broken", "confusing", "useless", "noisy", "hot", "lack",
}
# Từ cho thấy ý kiến trung lập (chỉ xét khi điểm tích cực / tiêu cực bằng 0)
NEUTRAL_CUES = {"bình_thường", "tạm", "tạm_được", "trung_bình", "normal", "average"}
NEGATORS = {"không", "chưa", "chẳng", "chả", "đừng", "not", "no", "never"}

# ---------- Topic ----------
TOPIC_KEYWORDS = {
    "lecturer": {
        "thầy", "cô", "giảng_viên", "giáo_viên", "thầy_cô", "giảng", "dạy", "giảng_dạy", "truyền_đạt",
        "nhiệt_tình", "tận_tâm", "tận_tình", "vui_tính", "teacher", "lecturer", "instructor", "teaching",
    },
    "curriculum": {
        "môn", "môn_học", "chương_trình", "bài_tập", "đề_thi", "thi", "kiểm_tra", "giáo_trình", "tài_liệu",
        "slide", "kiến_thức", "nội_dung", "đồ_án", "tín_chỉ", "học_phần", "lý_thuyết", "thực_hành",
        "course", "subject", "assignment", "deadline", "exam", "project", "lecture", "syllabus",
    },
    "facility": {
        "phòng", "phòng_học", "phòng_máy", "máy", "máy_tính", "máy_chiếu", "máy_lạnh", "quạt", "wifi",
        "mạng", "bàn", "ghế", "cơ_sở_vật_chất", "thiết_bị", "thư_viện", "nhà_xe", "bãi_xe", "căn_tin",
        "nhà_vệ_sinh", "thang_máy", "âm_thanh", "micro", "điện", "lab", "room", "library", "computer",
        "projector",
    },
}


def lexicon_sentiment(tokens, default="negative"):
    """
    Mô tả: Đoán cảm xúc bằng từ khóa: +1 cho mỗi từ tích cực, -1 cho từ tiêu cực; nếu trong 2 từ
        ngay trước có từ phủ định thì đảo dấu. Tổng bằng 0 thì trả về "neutral" khi có từ trung lập
        (NEUTRAL_CUES), nếu không trả về default.
    Input:
        tokens (list[str]): câu đã tách từ (dạng text_processed).
        default (str): nhãn khi không khớp từ nào, mặc định "negative".
    Output: str: "positive", "negative" hoặc "neutral".
    """
    score = 0
    for i, word in enumerate(tokens):
        polarity = 1 if word in POSITIVE else -1 if word in NEGATIVE else 0
        if polarity and NEGATORS & set(tokens[max(0, i - 2):i]):
            polarity = -polarity
        score += polarity
    if score:
        return "positive" if score > 0 else "negative"
    # Không khớp từ nào: góp ý không có lời khen thường là phàn nàn, nên mặc định là negative (chọn trên dev)
    return "neutral" if NEUTRAL_CUES & set(tokens) else default


def lexicon_topic(tokens, default="others"):
    """
    Mô tả: Đoán chủ đề có nhiều từ khóa xuất hiện nhất; hòa thì ưu tiên facility, rồi curriculum,
        rồi lecturer; không khớp từ nào thì trả về default.
    Input:
        tokens (list[str]): câu đã tách từ (dạng text_processed).
        default (str): nhãn khi không khớp từ nào, mặc định "others".
    Output: str: "lecturer", "curriculum", "facility" hoặc default.
    """
    counts = {topic: sum(w in TOPIC_KEYWORDS[topic] for w in tokens)
              for topic in ("facility", "curriculum", "lecturer")}
    best = max(counts, key=counts.get)
    return best if counts[best] else default


class LexiconClassifier(BaseEstimator, ClassifierMixin):
    """Giao diện fit / predict giống mô hình sklearn. fit() chỉ để biết đang làm tác vụ nào."""

    def __init__(self, sentiment_default="negative", topic_default="others"):
        """
        Mô tả: Lưu nhãn mặc định dùng khi câu không khớp từ khóa nào.
        Input:
            sentiment_default (str): nhãn mặc định cho sentiment, mặc định "negative".
            topic_default (str): nhãn mặc định cho topic, mặc định "others".
        Output: None.
        """
        self.sentiment_default = sentiment_default
        self.topic_default = topic_default

    def fit(self, X, y):
        """
        Mô tả: Không học gì từ dữ liệu; chỉ ghi lại các lớp và xác định tác vụ
            (sentiment nếu có nhãn "positive", nếu không là topic).
        Input:
            X: câu huấn luyện (không dùng).
            y: nhãn huấn luyện.
        Output: Chính mô hình (self).
        """
        self.classes_ = np.unique(y)
        self.task_ = "sentiment" if "positive" in self.classes_ else "topic"
        return self

    def predict(self, X):
        """
        Mô tả: Gán nhãn cho từng câu bằng lexicon_sentiment hoặc lexicon_topic, tùy tác vụ đã xác định khi fit.
        Input: X (iterable[str]): các câu dạng text_processed.
        Output: np.ndarray, nhãn dự đoán.
        """
        if self.task_ == "sentiment":
            rule, default = lexicon_sentiment, self.sentiment_default
        else:
            rule, default = lexicon_topic, self.topic_default
        return np.array([rule(str(text).split(), default) for text in X])
