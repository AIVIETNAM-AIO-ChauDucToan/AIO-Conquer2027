from ai.preprocessing.cleaning import clean_sentence
from ai.preprocessing.dataset import preprocess_dataset
from ai.preprocessing.stopwords import remove_stopwords
from ai.preprocessing.tokenizing import tokenize


def preprocess_text(sentence, drop_stopwords=False):
    # for one new sentence, same steps as the training data
    tokens = tokenize(clean_sentence(sentence))
    if drop_stopwords:
        tokens = remove_stopwords(tokens)
    return " ".join(tokens)


__all__ = [
    "clean_sentence",
    "preprocess_dataset",
    "preprocess_text",
    "remove_stopwords",
    "tokenize",
]
