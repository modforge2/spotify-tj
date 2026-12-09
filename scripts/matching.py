"""Compare titles and artist credits without merging distinct recordings."""
from functools import lru_cache
import re
import unicodedata


# Only recognized annotations are removed. Parentheses may be part of a title.
DESCRIPTION_PATTERN = (
    r"(?<![a-z])(?:o\.?s\.?t\.?|op|ed|cm)(?![a-z])"
    r"|soundtrack|theme\s+song|opening\s+theme|ending\s+theme"
    r"|(?:^|\s)from\s+|^a\s+.+\s+song$|^worlds\s+\d{4}\b"
    r"|主題歌|挿入歌|アニメ|映画|ドラマ|오프닝|엔딩|주제가|삽입곡|드라마|영화"
)
VERSION_PATTERN = (
    r"\b(?:live|remix|mix|remaster(?:ed)?|acoustic|instrumental|karaoke|"
    r"cover|version|ver|edit|demo|sped|slowed|unplugged|session|re-?recorded)\b"
    r"|first\s+take|라이브|리믹스|어쿠스틱|버전|ライブ|リミックス|バージョン"
    r"|日本語|韓国語|英語|한국어|영어|일본어"
)
BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|【[^【】]*】")


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def equivalents(value, groups):
    normalized = normalize(value)
    values = {normalized} if normalized else set()
    # Aliases may be extended in overlapping groups in config/aliases.json.
    changed = True
    while changed:
        changed = False
        for group in groups:
            forms = {normalize(item) for item in group if normalize(item)}
            if values & forms and not forms <= values:
                values.update(forms)
                changed = True
    return values


def strip_title_description(title, rules=None):
    rules = rules or {}
    description = re.compile(rules.get("description_pattern", DESCRIPTION_PATTERN), re.I)
    version = re.compile(rules.get("version_pattern", VERSION_PATTERN), re.I)
    value = unicodedata.normalize("NFKC", title)

    def strip_group(match):
        content = match.group()[1:-1].strip()
        if description.search(content) and not version.search(content):
            return " "
        return match.group()

    value = BRACKETS.sub(strip_group, value)
    # Spotify often uses 'Title - From "Film"' instead of parentheses.
    parts = re.split(r"\s+[-–—]\s+", value)
    while len(parts) > 1 and description.search(parts[-1]) and not version.search(parts[-1]):
        parts.pop()
    return " - ".join(parts).strip()


def title_forms(title, aliases):
    rules = aliases.get("matching", {})
    stripped = strip_title_description(title, rules)
    return equivalents(stripped, [
        [strip_title_description(value, rules) for value in group]
        for group in aliases.get("titles", [])
    ])


@lru_cache(maxsize=1)
def kana_converter():
    # Lazy import keeps the initial OAuth helper dependency-free.
    from pykakasi import kakasi
    return kakasi()


@lru_cache(maxsize=4096)
def kana_forms(name):
    value = unicodedata.normalize("NFKC", name).strip()
    letters = [c for c in value if c.isalnum()]
    # Kanji names have ambiguous readings. Use explicit aliases for those.
    if not letters or not all('\u3041' <= c <= '\u3096' or '\u30a1' <= c <= '\u30fa' or c == 'ー' for c in letters):
        return frozenset()
    converted = kana_converter().convert(value)
    return frozenset(normalize("".join(part[style] for part in converted)) for style in ("hepburn", "kunrei", "passport"))


def artist_forms(name, groups):
    values = equivalents(name, groups)
    # Expand configured aliases before and after romanizing kana.
    for form in tuple(values):
        for romanized in kana_forms(form):
            values.update(equivalents(romanized, groups))
    return values


def same_artist(artists, singer, aliases):
    if not artists:
        return False
    # Match Spotify's lead artist against TJ's lead credit(s), not a shared
    # featured guest. This avoids matching a cover to the original recording.
    singer = unicodedata.normalize("NFKC", singer)
    lead = re.split(r"\b(?:feat\.?|featuring|with|prod\.?)\s*", singer, maxsplit=1, flags=re.I)[0]
    credits = [lead, *re.split(r"[,;]|\s+[&/]\s+", lead)]
    credits += [credit.split('(')[0] for credit in credits]
    candidate = set().union(*(artist_forms(c.strip(' ()'), aliases) for c in credits if c.strip(' ()')))
    return bool(artist_forms(artists[0], aliases) & candidate)
