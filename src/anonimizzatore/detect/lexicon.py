"""Name lists and shared regex building blocks."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..config import DATA_DIR

CAP = "A-ZÀ-ÖØ-Ý"
LOW = "a-zà-öø-ÿ"
APOS = "'’"

# a capitalised word, an ALL-CAPS word, or an apostrophe surname (D'Angelo, Dell'Acqua)
WORD = rf"(?:(?:[Dd]|[Dd]ell|[Dd]all|[Ss]ant)[{APOS}][{CAP}][{LOW}{CAP}]+|[{CAP}][{LOW}]+|[{CAP}]{{2,}}(?:[{APOS}][{CAP}]+)?)"
PARTICLE = r"(?:De|Di|Del|Della|Dei|Degli|Da|Dal|Dalla|Lo|La|Li|DE|DI|DEL|DELLA|DA|LA|LO)"
INITIAL = rf"[{CAP}]\."
# separator between words of one name: spaces, or a single line break (never a blank line)
SEP = r"(?:[ \t]+|[ \t]*\n[ \t]*)"
NAME_SEQ = rf"{WORD}(?:{SEP}(?:{PARTICLE}{SEP})?{WORD}){{0,3}}"

PARTICLES = {p.lower() for p in PARTICLE.strip("(?:)").split("|")}

# capitalised words that follow titles but are roles, not names
ROLE_WORDS = {
    "direttore", "direttrice", "presidente", "sindaco", "responsabile", "dirigente", "segretario",
    "segretaria", "amministratore", "titolare", "legale", "rappresentante", "giudice", "consigliere",
    "assessore", "ufficio", "comune", "ditta", "società", "studio", "dott", "sig", "ing", "avv",
}


def _load(name: str) -> set[str]:
    path: Path = DATA_DIR / name
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(line.lower())
    return out


@dataclass(frozen=True)
class Lexicon:
    first_names: frozenset[str]
    surnames: frozenset[str]
    ambiguous: frozenset[str]

    def is_first(self, w: str) -> bool:
        return w.lower() in self.first_names

    def is_surname(self, w: str) -> bool:
        return w.lower() in self.surnames

    def is_known(self, w: str) -> bool:
        return self.is_first(w) or self.is_surname(w)

    def is_ambiguous(self, w: str) -> bool:
        return w.lower() in self.ambiguous

    def all_ambiguous(self, text: str) -> bool:
        """True when every name word of `text` is an ambiguous common word (e.g. 'Rosa')."""
        words = [w for w in name_words(text) if w.lower() not in PARTICLES and len(w) > 1]
        return bool(words) and all(self.is_ambiguous(w) for w in words)


def name_words(text: str) -> list[str]:
    return [w.strip(".,;:()\"") for w in text.split() if w.strip(".,;:()\"")]


@lru_cache(maxsize=1)
def get_lexicon() -> Lexicon:
    return Lexicon(
        first_names=frozenset(_load("nomi_it.txt")),
        surnames=frozenset(_load("cognomi_it.txt")),
        ambiguous=frozenset(_load("parole_comuni_ambigue.txt")),
    )
