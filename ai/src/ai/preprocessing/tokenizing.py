import re

import underthesea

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

# only plurals we checked, add new ones here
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


def to_singular(word):
    # unknown words stay as they are, cutting every final "s" broke "this" and "campus"
    return ENGLISH_PLURALS.get(word, word)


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
