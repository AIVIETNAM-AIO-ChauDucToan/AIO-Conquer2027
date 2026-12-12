"""Baseline từ khóa học từ dữ liệu: không có danh sách từ viết tay.

Câu đầu vào là cột text_processed (đã tách từ, từ ghép nối bằng "_", chữ thường).
fit() chọn các từ khóa của từng nhãn bằng chi-square trên tập huấn luyện; predict() đếm từ khóa
xuất hiện trong câu và chọn nhãn có nhiều từ khóa nhất.
"""
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.feature_selection import chi2


class KeywordBaseline(BaseEstimator, ClassifierMixin):
    """Giao diện fit / predict giống mô hình sklearn."""

    def __init__(self, k=30, min_df=3):
        """
        Mô tả: Lưu số từ khóa mỗi nhãn và ngưỡng xuất hiện tối thiểu của một từ.
        Input:
            k (int): số từ khóa giữ lại cho mỗi nhãn.
            min_df (int): bỏ từ xuất hiện dưới ngần này câu huấn luyện.
        Output: None.
        """
        self.k = k
        self.min_df = min_df

    def fit(self, X, y):
        """
        Mô tả: Với mỗi nhãn, chấm điểm chi-square cho từng từ (nhãn đó so với các nhãn còn lại),
            bỏ từ không phổ biến hơn ở nhãn đó so với toàn bộ dữ liệu, rồi giữ k từ điểm cao nhất.
        Input:
            X (iterable[str]): câu huấn luyện, dạng text_processed.
            y: nhãn huấn luyện.
        Output: Chính mô hình (self); keywords_ là dict {nhãn: tập từ khóa}.
        """
        y = np.asarray(y)
        vectorizer = CountVectorizer(tokenizer=str.split, token_pattern=None, lowercase=False,
                                     binary=True, min_df=self.min_df)
        matrix = vectorizer.fit_transform(X)
        words = vectorizer.get_feature_names_out()
        overall_rate = matrix.mean(axis=0).A1
        self.classes_ = np.unique(y)
        self.class_share_ = {c: float(np.mean(y == c)) for c in self.classes_}
        self.keywords_ = {}
        for label in self.classes_:
            in_class = y == label
            score, _ = chi2(matrix, in_class)
            score = np.nan_to_num(score)
            score[matrix[in_class].mean(axis=0).A1 <= overall_rate] = 0
            top = np.argsort(-score)[:self.k]
            self.keywords_[label] = {words[i] for i in top if score[i] > 0}
        self.default_ = max(self.class_share_, key=self.class_share_.get)
        return self

    def predict(self, X):
        """
        Mô tả: Mỗi câu nhận nhãn có nhiều từ khóa xuất hiện nhất; hòa thì chọn nhãn ít gặp hơn
            trong dữ liệu huấn luyện; không khớp từ nào thì chọn nhãn phổ biến nhất.
        Input: X (iterable[str]): các câu dạng text_processed.
        Output: np.ndarray, nhãn dự đoán.
        """
        predictions = []
        for text in X:
            tokens = set(str(text).split())
            hits = {c: len(tokens & words) for c, words in self.keywords_.items()}
            best = max(hits.values())
            if best == 0:
                predictions.append(self.default_)
            else:
                tied = [c for c, n in hits.items() if n == best]
                predictions.append(min(tied, key=self.class_share_.get))
        return np.array(predictions)
