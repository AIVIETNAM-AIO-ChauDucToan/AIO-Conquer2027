from ai.preprocessing.cleaning import clean_sentence
from ai.preprocessing.dataset import preprocess_dataset
from ai.preprocessing.stopwords import remove_stopwords
from ai.preprocessing.tokenizing import learn_vietnamese_words, tokenize


def preprocess_text(sentence, vi_words=None, drop_stopwords=False):
    # for one new sentence, same steps as the training data
    tokens = tokenize(clean_sentence(sentence), vi_words)
    if drop_stopwords:
        tokens = remove_stopwords(tokens)
    return " ".join(tokens)


__all__ = [
    "clean_sentence",
    "learn_vietnamese_words",
    "preprocess_dataset",
    "preprocess_text",
    "remove_stopwords",
    "tokenize",
]
