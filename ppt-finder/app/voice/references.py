"""Resolve a complete spoken reference without loading the speech runtime."""
from app.core.verse_search import normalize_verse
from app.services.bible_service import bible_service

RESURSE_BIBLE_URL = "https://biblia.resursecrestine.ro"


def local_reference_matches(text: str) -> list[dict[str, str]] | None:
    """Return one passage, [] for an invalid reference, or None for free speech."""
    query = text.strip()
    if not query:
        return []
    if len(query) > 160:
        return None
    version = bible_service.get_version("ron-rccv")
    if version is None:
        return None
    # Allow a full chapter for an explicit range, up to Psalm 119.
    verses = version.reference_verses(query, limit=176, spoken=True)
    if not verses:
        return verses

    # A name such as Ioan can also match 1 Ioan. Only announce the best
    # book, keeping the complete range label and the usual three-verse preview.
    first = verses[0]
    passage = [verse for verse in verses if verse["book"] == first["book"]]
    label = first["ref"]
    if len(passage) > 1:
        label += f"-{passage[-1]['verse']}"
    slug = normalize_verse(first["book"]).replace(" ", "-")
    if first["book_id"] == "DEU":
        slug = "deuteronom"
    return [{
        "reference": label,
        "text": " ".join(verse["text"] for verse in passage[:3]),
        "url": f"{RESURSE_BIBLE_URL}/{slug}/{first['chapter']}/{first['verse']}",
        "query": "referință biblică rostită",
    }]
