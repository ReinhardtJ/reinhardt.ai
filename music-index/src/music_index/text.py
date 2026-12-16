import re
from unicodedata import normalize


def folded(text):
    return normalize("NFC", text).casefold()


# Upload decorations, not part of the recording's name. Version words like remix stay.
DECORATION = re.compile(
    r"[(\[][^)\]]*\b(official|video|audio|lyrics?|visuali[sz]er|release|out now|premiere"
    r"|free download|hd|hq|4k)\b[^)\]]*[)\]]"
)
FEATURING = re.compile(r"[(\[]?\b(feat|ft|featuring|with)\b\.?[^)\]\-]*[)\]]?")


def core_title(title, artist=""):
    """Comparable title for duplicate candidates: no uploader prefix, decoration or guests."""
    title = DECORATION.sub(" ", normalize("NFKC", title or "").casefold())
    artist = normalize("NFKC", artist or "").casefold()
    prefix, dash, rest = title.partition(" - ")
    first = re.split(r",|&| x | and ", artist)[0].strip()
    if dash and artist and (prefix.strip() in artist or (first and first in prefix)):
        title = rest
    title = FEATURING.sub(" ", title)
    return " ".join(re.findall(r"\w+", title))
