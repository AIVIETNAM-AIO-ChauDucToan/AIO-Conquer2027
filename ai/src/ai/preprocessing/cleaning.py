import re
import unicodedata

# a letter repeated 3 or more times, like "hayyy"
STRETCHED_LETTERS = re.compile(r"([^\W\d_])\1{2,}")

TEENCODE = {
    "ko": "không",
    "hok": "không",
    "đc": "được",
    "dc": "được",
    "vs": "với",
    "j": "gì",
    "sv": "sinh viên",
    "gv": "giảng viên",
}


def make_lowercase(sentence):
    # NFC so the same Vietnamese accent is always stored the same way
    # str() would turn missing text into the words "none" or "nan"
    if not isinstance(sentence, str):
        raise TypeError(f"text must be a string, got {sentence!r}")
    return unicodedata.normalize("NFC", sentence).lower().strip()


def shorten_stretched_letters(sentence):
    # double letters stay, so "good" and "class" are safe
    return STRETCHED_LETTERS.sub(r"\1", sentence)


def separate_punctuation(sentence):
    text = re.sub(r'([!?;:()"…]+)', r" \1 ", sentence)
    # keep dots and commas inside numbers, like 3.5
    text = re.sub(r"(?<!\d)([.,]+)|([.,]+)(?!\d)", lambda m: f" {m.group(0)} ", text)
    return re.sub(r"\s+", " ", text).strip()


def expand_teencode(sentence):
    return " ".join(TEENCODE.get(word, word) for word in sentence.split())


def clean_sentence(sentence):
    text = make_lowercase(sentence)
    text = shorten_stretched_letters(text)
    text = separate_punctuation(text)
    return expand_teencode(text)
