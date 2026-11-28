from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Candidate:
    text: str
    source: str              # hanja | ai | grammar | keep | hanja-raw | translit
    lemma: str = ""
    reading: str = ""
    gloss: str = ""
    note: str = ""
    hanja: str = ""


@dataclass
class Phrase:
    src: str
    cands: list[Candidate]
    kind: str = "word"       # word | grammar | punct
    space_before: bool = False

    @property
    def best(self) -> str:
        return self.cands[0].text if self.cands else ""

    @property
    def ambiguous(self) -> bool:
        return len({c.text for c in self.cands}) > 1


@dataclass
class Result:
    direction: str           # ko2ja | ja2ko
    source: str
    phrases: list[Phrase] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        out = []
        for p in self.phrases:
            if p.space_before and out:
                out.append(" ")
            out.append(p.best)
        return "".join(out)

    @property
    def ambiguous_count(self) -> int:
        return sum(p.ambiguous for p in self.phrases)

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "source": self.source,
            "text": self.text,
            "ambiguous": self.ambiguous_count,
            "notes": self.notes,
            "phrases": [
                {**asdict(p), "best": p.best, "ambiguous": p.ambiguous} for p in self.phrases
            ],
        }
