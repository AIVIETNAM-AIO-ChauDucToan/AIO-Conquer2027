import re

import underthesea
from lemminflect import getLemma

# words and !? only, other punctuation is dropped
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:[_'-][^\W_]+)*|[!?]+")

# phrases we always want as one token
DOMAIN_PHRASES = {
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
ENGLISH_COMPOUNDS = {"case_study", "machine_learning", "office_hour", "self_study"}

def to_singular(word):
    # lemminflect looks words up in a dictionary and never guesses. Only ASCII words longer than 3
    # letters that end in "s" are tried, and the result must drop the plural ending, so singular
    # words (syllabus, virus), names (ielts, dbms) and Vietnamese words without accents (ra, em, ai) stay.
    if len(word) <= 3 or not word.isascii() or not word.isalpha() or not word.endswith("s"):
        return word
    if getLemma(word, upos="AUX", lemmatize_oov=False):
        return word  # does, has, was, is
    lemmas = getLemma(word, upos="NOUN", lemmatize_oov=False)
    if not lemmas:
        # not in the dictionary (labs): accept "word minus s" only if that is a known noun, so names stay (ielts, dbms)
        base = word[:-1]
        lemmas = getLemma(base, upos="NOUN", lemmatize_oov=False)[:1] and (base,)
    if not lemmas:
        return word
    lemma = lemmas[0]
    drops_plural_ending = word.startswith(lemma) and len(word) - len(lemma) <= 3
    if lemma != word and (drops_plural_ending or word == lemma[:-1] + "ies"):
        return lemma
    return word


def split_wrong_english_joins(tokens):
    # underthesea sometimes glues English words, like deadline_assignment
    result = []
    for token in tokens:
        if "_" in token and token.isascii() and token not in ENGLISH_COMPOUNDS:
            result.extend(token.split("_"))
        else:
            result.append(token)
    return result


def join_domain_phrases(tokens):
    result = []
    i = 0
    while i < len(tokens):
        # try the longest phrase first
        for size in (4, 3, 2):
            phrase = DOMAIN_PHRASES.get(tuple(tokens[i : i + size]))
            if phrase:
                result.append(phrase)
                i += size
                break
        else:
            result.append(tokens[i])
            i += 1
    return result


def tokenize(sentence):
    segmented = underthesea.word_tokenize(sentence, format="text")
    tokens = split_wrong_english_joins(TOKEN_PATTERN.findall(segmented))
    tokens = [to_singular(w) for w in tokens]
    return join_domain_phrases(tokens)
