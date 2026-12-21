"""Spoken reference numbers shared by the search bar and speech service."""

import re


def _number_aliases() -> dict[int, tuple[str, ...]]:
    aliases: dict[int, tuple[str, ...]] = {
        1: ("unu", "una", "intai", "intaia", "onu"),
        2: ("doi", "doua"),
        3: ("trei",),
        4: ("patru",),
        5: ("cinci",),
        6: ("sase",),
        7: ("sapte",),
        8: ("opt",),
        9: ("noua", "nou"),
        10: ("zece",),
        11: ("unsprezece", "unspe"),
        12: ("doisprezece", "doispe"),
        13: ("treisprezece", "treispe"),
        14: ("paisprezece", "paispe", "paisluceu"),
        15: ("cincisprezece", "cinsprezece", "cinspe"),
        16: ("saisprezece", "saispe"),
        17: ("saptesprezece", "saptespe"),
        18: ("optsprezece", "optusprezece", "optusprzece", "optspe"),
        19: ("nouasprezece", "nouaspruzece", "nouaspe"),
    }
    ones = {1: "unu", 2: "doi", 3: "trei", 4: "patru", 5: "cinci", 6: "sase", 7: "sapte", 8: "opt", 9: "noua"}
    tens = {20: "douazeci", 30: "treizeci", 40: "patruzeci", 50: "cincizeci", 60: "saizeci", 70: "saptezeci", 80: "optzeci", 90: "nouazeci"}
    for base, word in tens.items():
        aliases[base] = (word,)
        for digit, one in ones.items():
            aliases[base + digit] = (f"{word} si {one}", f"{word} {one}")
    return aliases


NUMBER_ALIASES = _number_aliases()
CHAPTER_MARKER_RE = r"capi(?:tol|otol|tolo)(?:ul|o)?"
VERSE_MARKER_RE = r"v(?:erset|eset|efet)(?:ul|ele|e)?"


def _spoken_numbers():
    """Exact cardinal phrases for standalone Romanian and English references."""
    numbers = {alias: n for n, aliases in NUMBER_ALIASES.items() for alias in aliases}
    numbers['douasprezece'] = 12
    small = ('one two three four five six seven eight nine ten eleven twelve '
             'thirteen fourteen fifteen sixteen seventeen eighteen nineteen').split()
    numbers.update({word: n for n, word in enumerate(small, 1)})
    for tens, word in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(), 2):
        numbers[word] = tens * 10
        for digit, one in enumerate(small[:9], 1):
            numbers[f'{word} {one}'] = tens * 10 + digit
    return numbers


_NUMBERS = _spoken_numbers()
_CARDINAL = re.compile(r'\b(?:' + '|'.join(sorted(_NUMBERS, key=len, reverse=True)) + r')\b')
_HUNDRED = re.compile(r'\b(?:o suta|1 hundred)(?: (?:and |si )?(\d{1,2}))?\b')
_ORDINALS = {
    'i': '1', 'first': '1', 'prima': '1', 'primul': '1',
    'ii': '2', 'second': '2', 'a doua': '2', 'al doilea': '2',
    'iii': '3', 'third': '3', 'a treia': '3', 'al treilea': '3',
}
_ORDINAL = re.compile('^(' + '|'.join(_ORDINALS) + ') ')


def spoken_digits(text):
    """Convert normalized number words, leaving all other words in place."""
    text = _ORDINAL.sub(lambda m: _ORDINALS[m[1]] + ' ', text)
    text = _CARDINAL.sub(lambda m: str(_NUMBERS[m[0]]), text)
    return _HUNDRED.sub(lambda m: str(100 + int(m[1] or 0)), text)
