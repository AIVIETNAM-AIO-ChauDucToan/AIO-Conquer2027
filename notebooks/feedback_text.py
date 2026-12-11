"""Code dùng chung giữa pipeline.ipynb và app: tiền xử lý văn bản và nạp mô hình đã xuất.

File này là bản gốc của logic tiền xử lý. ai/src/ai/preprocessing copy lại logic này để app chạy riêng.
Sửa logic ở đây thì phải sửa cả bên ai, rồi cập nhật mẫu ai/tests/data/preprocessing_parity.csv
(xem notebooks/README.md); ai/tests/test_parity.py báo lỗi nếu hai bên cho kết quả khác nhau.

Dùng trong app (thư mục notebooks/ phải nằm trong sys.path):

    from feedback_text import load_predictor
    predict = load_predictor("outputs/models")
    predict("Thầy dạy hay nhưng deadline gấp quá")
"""
import json
import re
import unicodedata
from pathlib import Path

import joblib
import pandas as pd
import underthesea


STRETCHED_LETTERS = re.compile(r"([^\W\d_])\1{2,}")  # chữ cái lặp >= 3 lần


def make_lowercase(sentence):
    """
    Mô tả: Chuẩn hóa Unicode về dạng NFC, chuyển chữ thường và bỏ khoảng trắng hai đầu.
    Input: sentence: câu cần chuẩn hóa (được đổi sang str).
    Output: str.
    """
    return unicodedata.normalize("NFC", str(sentence)).lower().strip()


def shorten_stretched_letters(sentence):
    """
    Mô tả: Rút chữ cái lặp từ 3 lần trở lên về một chữ ("hayyy" -> "hay");
        giữ chữ cái đôi hợp lệ như 'good', 'too', 'class'.
    Input: sentence (str).
    Output: str.
    """
    return STRETCHED_LETTERS.sub(r"\1", sentence)


def separate_punctuation(sentence):
    """
    Mô tả: Tách dấu câu khỏi chữ bằng khoảng trắng và gộp khoảng trắng thừa; dấu chấm, phẩy nằm
        giữa hai chữ số (như 1.5) được giữ nguyên.
    Input: sentence (str).
    Output: str.
    """
    text = re.sub(r'([!?;:()"…]+)', r" \1 ", sentence)
    text = re.sub(r"(?<!\d)([.,]+)|([.,]+)(?!\d)", lambda m: f" {m.group(0)} ", text)
    return re.sub(r"\s+", " ", text).strip()


TEENCODE = {
    "ko": "không", "hok": "không", "đc": "được", "dc": "được",
    "vs": "với", "j": "gì", "sv": "sinh viên", "gv": "giảng viên",
}


def expand_teencode(sentence):
    """
    Mô tả: Thay các từ viết tắt phổ biến trong TEENCODE, ví dụ "ko" -> "không".
    Input: sentence (str): câu có token cách nhau bằng khoảng trắng.
    Output: str.
    """
    return " ".join(TEENCODE.get(word, word) for word in sentence.split())


def clean_sentence(sentence):
    """
    Mô tả: Làm sạch đầy đủ một câu (Bước 2 của pipeline): pre_teencode_clean rồi expand_teencode.
    Input: sentence: câu gốc.
    Output: str, câu đã làm sạch.
    """
    return expand_teencode(pre_teencode_clean(sentence))


def pre_teencode_clean(sentence):
    """
    Mô tả: Làm sạch trước bước teencode: chuẩn hóa NFC và chữ thường, rút chữ kéo dài, tách dấu câu.
    Input: sentence: câu gốc.
    Output: str.
    """
    return separate_punctuation(shorten_stretched_letters(make_lowercase(sentence)))


TOKEN_EXTRACT_RE = re.compile(r"[^\W_]+(?:[_'-][^\W_]+)*|[!?]+", re.UNICODE)


# Chỉ đổi các từ số nhiều đã kiểm tra; thêm từ mới vào đây.
# Quy tắc "bỏ -s cuối" trước đây làm hỏng từ số ít như syllabus, virus, famous.
ENGLISH_PLURALS = {
    "activities": "activity",
    "answers": "answer",
    "assignments": "assignment",
    "books": "book",
    "classes": "class",
    "courses": "course",
    "deadlines": "deadline",
    "documents": "document",
    "exams": "exam",
    "examples": "example",
    "exercises": "exercise",
    "grades": "grade",
    "groups": "group",
    "labs": "lab",
    "lectures": "lecture",
    "lecturers": "lecturer",
    "lessons": "lesson",
    "mentors": "mentor",
    "outcomes": "outcome",
    "papers": "paper",
    "presentations": "presentation",
    "projects": "project",
    "questions": "question",
    "quizzes": "quiz",
    "reports": "report",
    "scores": "score",
    "seminars": "seminar",
    "skills": "skill",
    "slides": "slide",
    "students": "student",
    "studies": "study",
    "tasks": "task",
    "teachers": "teacher",
    "tests": "test",
    "topics": "topic",
    "videos": "video",
}


def turn_english_plural_to_singular(word):
    """
    Mô tả: Đưa từ tiếng Anh số nhiều về số ít theo danh sách ENGLISH_PLURALS; từ không có trong
        danh sách giữ nguyên.
    Input: word (str).
    Output: str.
    """
    return ENGLISH_PLURALS.get(word, word)


DOMAIN_EXCEPTIONS = {
    ("cơ_sở", "vật_chất"): "cơ_sở_vật_chất",
    ("cơ", "sở", "vật", "chất"): "cơ_sở_vật_chất",
    ("phòng", "học"): "phòng_học",
    ("dễ", "hiểu"): "dễ_hiểu",
    ("khó", "hiểu"): "khó_hiểu",
    ("case", "study"): "case_study",
    ("machine", "learning"): "machine_learning",
    ("office", "hour"): "office_hour",
    ("self", "study"): "self_study",
}


ALLOWED_EN_COMPOUNDS = {"case_study", "machine_learning", "office_hour", "self_study"}


def tokenize_underthesea(sentence):
    """
    Mô tả: Tách từ bằng Underthesea, giữ !/?, tách cặp từ tiếng Anh bị ghép nhầm,
        đưa từ tiếng Anh về số ít (ENGLISH_PLURALS) và áp dụng ngoại lệ chuyên ngành (DOMAIN_EXCEPTIONS).
    Input: sentence (str): câu đã làm sạch.
    Output: list[str], các token.
    """
    segmented = underthesea.word_tokenize(sentence, format="text")
    raw_tokens = TOKEN_EXTRACT_RE.findall(segmented)

    # Tách các cặp thuần ASCII bị Underthesea nối nhầm (ví dụ: deadline_assignment -> deadline assignment)
    unmerged = []
    for tok in raw_tokens:
        if "_" in tok and tok.isascii() and tok not in ALLOWED_EN_COMPOUNDS:
            unmerged.extend(tok.split("_"))
        else:
            unmerged.append(tok)

    # Chuẩn hóa số nhiều tiếng Anh trên token đơn
    norm_en = [turn_english_plural_to_singular(w) for w in unmerged]

    # Áp dụng danh sách ngoại lệ nhỏ cho cụm chuyên ngành
    joined, i = [], 0
    while i < len(norm_en):
        matched = False
        for n in (4, 3, 2):
            if tuple(norm_en[i:i + n]) in DOMAIN_EXCEPTIONS:
                joined.append(DOMAIN_EXCEPTIONS[tuple(norm_en[i:i + n])])
                i += n
                matched = True
                break
        if not matched:
            joined.append(norm_en[i])
            i += 1
    return joined


def remove_stopwords_safe(tokens, active_stopwords):
    """
    Mô tả: Bỏ stop words khỏi danh sách token; giữ token gốc nếu phép lọc sẽ làm câu rỗng.
    Input:
        tokens (list[str]): các token của câu.
        active_stopwords (set): stop words đang dùng.
    Output: list[str].
    """
    kept = [word for word in tokens if word not in active_stopwords]
    return kept or tokens


# tasch tokens
def split_tokens(text):
    """
    Mô tả: Tách văn bản đã tách từ thành token theo khoảng trắng; dùng làm tokenizer cho vectorizer.
    Input: text (str).
    Output: list[str].
    """
    return text.split()


def preprocess_text(sentence, active_stopwords, remove_stopwords=False):
    """
    Mô tả: Làm sạch, tách từ và (tùy chọn) bỏ stop words cho một câu mới, giống hệt các bước
        trong pipeline.ipynb.
    Input:
        sentence (str): câu gốc.
        active_stopwords (set): stop words đang dùng.
        remove_stopwords (bool): True để bỏ stop words, giống cột text_processed_nostop.
    Output: str, các token nối bằng khoảng trắng.
    """
    tokens = tokenize_underthesea(clean_sentence(sentence))
    if remove_stopwords:
        tokens = remove_stopwords_safe(tokens, active_stopwords)
    return " ".join(tokens)


# Tên file trong thư mục mô hình; save_predictor ghi và load_predictor đọc đúng các tên này.
META_FILE = "meta.json"
RESOURCES_FILE = "preprocess_resources.joblib"
MODEL_FILE = "{task}_model.joblib"


def save_predictor(model_dir, models, meta, resources):
    """
    Mô tả: Xuất mô hình cuối và tài nguyên tiền xử lý để load_predictor nạp lại.
    Input:
        model_dir (str | Path): thư mục ghi, thường là outputs/models.
        models (dict): {tác vụ: mô hình đã fit}.
        meta (dict): có "models" ({tác vụ: tên mô hình}) và "text_col" ({tác vụ: cột văn bản}).
        resources (dict): có "active_stopwords" cho preprocess_text.
    Output: None (ghi file).
    """
    model_dir = Path(model_dir)
    for task, model in models.items():
        joblib.dump(model, model_dir / MODEL_FILE.format(task=task), compress=3)
    joblib.dump(resources, model_dir / RESOURCES_FILE)
    (model_dir / META_FILE).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def load_predictor(model_dir):
    """
    Mô tả: Nạp mô hình do save_predictor xuất ra và trả về hàm dự đoán cho một câu.
        Chỉ nạp file .joblib do chính nhóm tạo ra: mở file lạ có thể chạy mã độc.
    Input: model_dir (str | Path): thư mục chứa meta.json, preprocess_resources.joblib và <tác vụ>_model.joblib
        (thường là outputs/models).
    Output: hàm predict(sentence), xem docstring của predict.
    """
    model_dir = Path(model_dir)
    meta = json.loads((model_dir / META_FILE).read_text(encoding="utf-8"))
    resources = joblib.load(model_dir / RESOURCES_FILE)
    models = {task: joblib.load(model_dir / MODEL_FILE.format(task=task)) for task in meta["models"]}

    def predict(sentence):
        """
        Mô tả: Dự đoán nhãn và điểm của từng lớp cho mọi tác vụ. Linear SVC không có xác suất, khi đó
            "scores" là điểm decision_function (không phải %).
        Input: sentence (str): câu gốc.
        Output: dict {tác vụ: {"label": nhãn, "scores": {nhãn: số}, "is_probability": bool}}.
        """
        result = {}
        for task, model in models.items():
            processed = preprocess_text(sentence, resources["active_stopwords"],
                                        remove_stopwords=meta["text_col"][task] == "text_processed_nostop")
            X = pd.Series([processed])
            is_probability = hasattr(model, "predict_proba")
            values = model.predict_proba(X)[0] if is_probability else model.decision_function(X)[0]
            result[task] = {"label": str(model.predict(X)[0]),
                            "scores": {str(c): float(v) for c, v in zip(model.classes_, values)},
                            "is_probability": is_probability}
        return result

    return predict
