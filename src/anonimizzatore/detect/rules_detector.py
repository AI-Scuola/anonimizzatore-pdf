"""Rule-based detection: titles, name lists, initials, toponyms."""
from __future__ import annotations

import re

from ..extract import PageText
from ..model import Candidate
from .lexicon import APOS, CAP, INITIAL, LOW, NAME_SEQ, PARTICLES, ROLE_WORDS, SEP, WORD, Lexicon, get_lexicon

_TITLES = (
    r"Sig\.ra|Sig\.na|Sigg\.|Sig\.|Dott\.ssa|Dott\.|Dr\.ssa|Dr\.|Avv\.|Ing\.|Prof\.ssa|Prof\.|Arch\.|"
    r"Geom\.|Rag\.|Egr\.|Egregio|Egregia|Gent\.mo|Gent\.ma|Gent\.|Ill\.mo|Ill\.ma|On\.|Mons\.|Sen\.|"
    r"signorina|signora|signor|dottoressa|dottor|avvocata|avvocato|professoressa|professore|professor|"
    r"ingegnere|ingegner|geometra|ragioniere|architetto|notaio|il\s+sottoscritto|la\s+sottoscritta|"
    r"suor|don"
)
TITLE_RE = re.compile(rf"(?<![{CAP}{LOW}])(?i:(?:{_TITLES}){SEP})+(?P<name>{NAME_SEQ})")

_PLACES = (
    r"Via|Viale|V\.le|Piazza|P\.zza|Piazzale|Corso|C\.so|Largo|Vicolo|Strada|Lungomare|Ospedale|"
    r"Policlinico|Clinica|Liceo|Istituto|Scuola|Università|Stadio|Teatro|Fondazione|Aeroporto|"
    r"Stazione|Parco|Ponte|Galleria|Piazzetta|Contrada|Località|Loc\."
)
PLACE_RE = re.compile(
    rf"(?<![{CAP}{LOW}])(?:{_PLACES}){SEP}(?:(?:San|Santa|Santo|S\.|Sant[{APOS}])[ \t]*)?(?P<name>{NAME_SEQ})"
)
SEQ_RE = re.compile(rf"(?<![{CAP}{LOW}{APOS}])(?P<name>{NAME_SEQ})")
INITIAL_FIRST_RE = re.compile(rf"(?<![{CAP}{LOW}])(?P<name>{INITIAL}{SEP}{WORD})")
INITIAL_LAST_RE = re.compile(rf"(?<![{CAP}{LOW}{APOS}])(?P<name>{WORD}{SEP}{INITIAL})")
WORD_RE = re.compile(rf"(?<![{CAP}{LOW}{APOS}]){WORD}(?![{LOW}])")
_TOKEN_RE = re.compile(rf"{INITIAL}|{WORD}")


def _tokens(text: str, base: int) -> list[tuple[str, int, int]]:
    return [(m.group(), base + m.start(), base + m.end()) for m in _TOKEN_RE.finditer(text)]


def _is_surname_like(tok: str, lex: Lexicon) -> bool:
    return lex.is_surname(tok) or bool(re.match(rf"^(?:[Dd]|[Dd]ell|[Dd]all)[{APOS}]", tok))


class RulesDetector:
    name = "regole"

    def __init__(self, lexicon: Lexicon | None = None):
        self.lex = lexicon or get_lexicon()

    def detect(self, page: PageText) -> list[Candidate]:
        text = page.text
        out: list[Candidate] = []

        def add(start, end, source, score, strong, reason):
            out.append(Candidate(page.index, start, end, text[start:end], source, score, strong, reason))

        # 1. names after titles
        for m in TITLE_RE.finditer(text):
            toks = _tokens(m.group("name"), m.start("name"))
            while toks and toks[0][0].lower() in ROLE_WORDS:
                toks = toks[1:]
            toks = toks[:3]
            if toks:
                add(toks[0][1], toks[-1][2], "titolo", 0.95, True, "preceduto da un titolo (Sig., Dott., Avv., ...)")

        # 2. person names inside street / institution names -> always ambiguous
        for m in PLACE_RE.finditer(text):
            add(m.start("name"), m.end("name"), "toponimo", 0.5, False, "nome dentro una via, piazza o ente")

        # 3. first name + surname from the lists
        for m in SEQ_RE.finditer(text):
            toks = [t for t in _tokens(m.group("name"), m.start("name"))]
            self._from_sequence(toks, add)

        # 4. initials: "M. Rossi", "Rossi M."
        for rx in (INITIAL_FIRST_RE, INITIAL_LAST_RE):
            for m in rx.finditer(text):
                words = [w for w in re.split(r"\s+", m.group("name")) if not re.fullmatch(INITIAL, w)]
                if words and _is_surname_like(words[0], self.lex):
                    add(m.start("name"), m.end("name"), "iniziale", 0.9, True, "iniziale + cognome noto")

        # 5. single known words (weak: become yellow unless something else confirms)
        for m in WORD_RE.finditer(text):
            w = m.group()
            if self.lex.is_known(w) and len(w) > 2:
                reason = (
                    "parola che può essere un nome o una parola comune"
                    if self.lex.is_ambiguous(w)
                    else "nome o cognome noto, senza altro contesto"
                )
                add(m.start(), m.end(), "elenchi", 0.45, False, reason)
        return out

    def _from_sequence(self, toks, add) -> None:
        lex = self.lex
        words = [t for t in toks if t[0].lower() not in PARTICLES]
        if len(words) < 2:
            return
        # trim leading words that are not known names (e.g. "Lettera Mario Rossi")
        i = 0
        while i < len(toks) and not lex.is_known(toks[i][0]) and not _is_surname_like(toks[i][0], lex):
            i += 1
        toks = toks[i:]
        # trim trailing words that are not names ("Giulia Ferretti\nUfficio Legale"),
        # but keep one unknown word right after a first name (probable unknown surname)
        known = [k for k, t in enumerate(toks) if lex.is_known(t[0]) or _is_surname_like(t[0], lex)]
        if known:
            last = known[-1]
            if lex.is_first(toks[last][0]) and not lex.is_surname(toks[last][0]) and last + 1 < len(toks):
                last += 1
            toks = toks[: last + 1]
        if len(toks) < 2:
            return
        has_first = any(lex.is_first(t[0]) for t in toks)
        # a particle followed by a word after a first name is a surname: "Francesca De Luca"
        particle_surname = any(
            toks[k][0].lower() in PARTICLES and k + 1 < len(toks) and k > 0 and lex.is_first(toks[k - 1][0])
            for k in range(len(toks))
        )
        surnames = [t for t in toks if _is_surname_like(t[0], lex)]
        firsts = [t for t in toks if lex.is_first(t[0])]
        strong = has_first and (particle_surname or any(s not in firsts for s in surnames) or len(firsts) >= 2 and surnames)
        if strong:
            add(toks[0][1], toks[-1][2], "elenchi", 0.9, True, "nome e cognome presenti negli elenchi")
        elif has_first and lex.is_first(toks[0][0]) and len(toks) >= 2:
            # known first name followed by an unknown capitalised word: probable unknown surname
            add(toks[0][1], toks[1][2], "elenchi", 0.6, False, "nome noto seguito da un possibile cognome")
