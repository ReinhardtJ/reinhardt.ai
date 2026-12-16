from unicodedata import normalize


def folded(text):
    return normalize("NFC", text).casefold()
