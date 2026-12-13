from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# picked from https://github.com/stopwords/vietnamese-stopwords
VIETNAMESE_STOPWORDS = {
    "và", "là", "của", "thì", "mà", "ở", "này", "đó", "nọ", "ấy",
    "các", "những", "một", "cái", "chiếc", "con", "cuộc", "sự", "việc",
    "với", "trong", "ngoài", "trên", "dưới", "về", "đến", "tới", "từ",
    "tại", "vào", "ra", "qua", "theo", "bằng", "bởi", "vì", "do", "để", "cho",
    "khi", "lúc", "nếu", "hoặc", "vậy", "thế", "rồi", "đã", "đang", "sẽ",
    "vẫn", "cũng", "lại", "còn", "đều", "cùng", "nhau",
    "mình", "em", "tôi", "chúng", "bạn", "họ", "ai", "gì", "nào", "đâu",
    "sao", "nữa", "nhé", "nhỉ", "ạ", "ơi", "à", "ừ", "vâng", "dạ",
    "cho_nên", "bởi_vì", "do_đó", "vì_vậy", "vì_thế", "ngoài_ra",
    "trước_đó", "sau_đó", "từ_đó", "như_vậy", "như_thế", "cũng_như",
    "trong_khi", "một_số", "một_vài", "một_cách", "tất_cả", "những_ai",
    "hay_là", "lúc_nào", "như_là",
}

# scikit-learn's English list, minus negations, degree words and contrast words: they carry sentiment
ENGLISH_KEPT = {
    "not", "no", "nor", "never", "cannot", "none", "nothing", "nobody", "very", "too", "so", "much", "more", "most", "less", "least", "enough", "well", "quite", "rather", "but", "though", "however",
}
ENGLISH_STOPWORDS = set(ENGLISH_STOP_WORDS) - ENGLISH_KEPT

STOPWORDS = VIETNAMESE_STOPWORDS | ENGLISH_STOPWORDS


def remove_stopwords(tokens):
    kept = [word for word in tokens if word not in STOPWORDS]
    # never return an empty sentence
    return kept or tokens
