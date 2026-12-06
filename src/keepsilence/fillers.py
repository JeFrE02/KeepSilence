"""Звуки-паразиты: «эээ» и «эм». Всё остальное, в том числе «ну» и «как бы», остаётся."""

import re

FILLER = re.compile(r"э{2,}|эм+", re.IGNORECASE)
SENTENCE_END = ".!?…"
PUNCTUATION = ",.!?…:;"


def split_words(text: str) -> list[dict]:
    """Слова Черновика: как распознаны, Звуки-паразиты помечены."""
    return [{"text": word, "filler": is_filler(word)} for word in text.split()]


def clean_words(text: str) -> list[dict]:
    """Слова Расшифровки: Звуки-паразиты помечены, у остальных поправлены знаки и заглавная буква.

    «Эээ, давай» даёт «Давай», «Да, эээ.» даёт «Да.».
    """
    words = split_words(text)
    kept: list[dict] = []  # те же словари, что в words
    capitalize = False
    for word in words:
        if word["filler"]:
            tail = word["text"][len(word["text"].rstrip(PUNCTUATION)) :]
            if not kept or kept[-1]["text"][-1:] in SENTENCE_END:
                capitalize = True
            end = "".join(c for c in tail if c in SENTENCE_END)
            if end and kept:
                kept[-1]["text"] = kept[-1]["text"].rstrip(PUNCTUATION) + end
                capitalize = True
            continue
        if capitalize:
            word["text"] = word["text"][:1].upper() + word["text"][1:]
            capitalize = False
        kept.append(word)
    return words


def text_of(words: list[dict]) -> str:
    return " ".join(w["text"] for w in words if not w["filler"])


def is_filler(word: str) -> bool:
    return bool(FILLER.fullmatch(word.strip(PUNCTUATION + "—-«»\"'()")))
