"""Versioned Uyghur text metrics; no model, network, or external packages."""

from __future__ import annotations

from dataclasses import dataclass
import unicodedata

NORMALIZATION_VERSION = "ug-arabic-v1"
MAX_TEXT_CHARS = 2048

# Formatting only; retain hamza, maddah and distinct alphabetic characters.
_FORMAT = frozenset("\u061c\u0640\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff")
_VOWEL_MARKS = frozenset(chr(code) for code in range(0x064B, 0x0653)) | {"\u0670"}


def _fold_presentation(char: str) -> str:
    if not ("\ufb50" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufefc"):
        return char
    expanded = unicodedata.normalize("NFKC", char)
    # Isolated vowel-mark presentation forms use a compatibility space or
    # tatweel as a carrier. Do not turn their typography into a word break.
    if expanded and all(c.isspace() or c in _FORMAT or c in _VOWEL_MARKS for c in expanded):
        return ""
    return expanded


def normalize(text: str) -> str:
    """Fold Arabic presentation forms, drop typography, preserve lexical distinctions."""
    folded = "".join(_fold_presentation(char) for char in text)
    canonical = unicodedata.normalize("NFC", folded)
    return " ".join("".join(
        " " if unicodedata.category(char).startswith("P") else char
        for char in canonical
        if char not in _FORMAT and char not in _VOWEL_MARKS
    ).split())


def literal(text: str) -> str:
    """NFC and whitespace collapse only; retain punctuation and spelling."""
    return " ".join(unicodedata.normalize("NFC", text).split())


@dataclass(frozen=True)
class Edits:
    substitutions: int = 0
    deletions: int = 0
    insertions: int = 0
    reference_units: int = 0

    @property
    def errors(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    def __add__(self, other: Edits) -> Edits:
        return Edits(
            self.substitutions + other.substitutions,
            self.deletions + other.deletions,
            self.insertions + other.insertions,
            self.reference_units + other.reference_units,
        )

    def report(self) -> dict:
        denominator = self.reference_units
        return {
            "substitutions": self.substitutions,
            "deletions": self.deletions,
            "insertions": self.insertions,
            "errors": self.errors,
            "reference_units": denominator,
            "error_rate_percent": 100 * self.errors / denominator if denominator else None,
        }


def edit_counts(reference: str | list[str], hypothesis: str | list[str]) -> Edits:
    """Unit-cost Levenshtein; O(hypothesis length) memory.

    Prefer match, substitution, deletion, insertion in a tie. Aggregate S/D/I
    counts can depend on this tie policy; total edit distance does not.
    """
    if reference == hypothesis:
        return Edits(reference_units=len(reference))
    if not reference:
        return Edits(insertions=len(hypothesis))
    if not hypothesis:
        return Edits(deletions=len(reference), reference_units=len(reference))
    # Each cell holds (distance, substitutions, deletions, insertions).
    previous = [(i, 0, 0, i) for i in range(len(hypothesis) + 1)]
    for i, ref in enumerate(reference, 1):
        current = [(i, 0, i, 0)]
        for j, hyp in enumerate(hypothesis, 1):
            cost, sub, delete, insert = previous[j - 1]
            if ref == hyp:
                current.append((cost, sub, delete, insert))
                continue
            substitution = (cost + 1, sub + 1, delete, insert)
            cost, sub, delete, insert = previous[j]
            deletion = (cost + 1, sub, delete + 1, insert)
            cost, sub, delete, insert = current[-1]
            insertion = (cost + 1, sub, delete, insert + 1)
            current.append(min((substitution, deletion, insertion), key=lambda cell: cell[0]))
        previous = current
    _, sub, delete, insert = previous[-1]
    return Edits(sub, delete, insert, len(reference))


def validate_text(text: object, *, reference: bool = False) -> str:
    if not isinstance(text, str) or len(text) > MAX_TEXT_CHARS:
        raise ValueError("text must be a string of at most 2048 characters")
    if any(unicodedata.category(char) in {"Cc", "Cs"} and char not in "\t\n\r" for char in text):
        raise ValueError("text contains unsupported control characters")
    if len(normalize(text)) > MAX_TEXT_CHARS:
        raise ValueError("normalized text exceeds the scoring limit")
    if reference and not normalize(text):
        raise ValueError("reference must contain non-empty normalized speech text")
    return text


def _boundaries(text: str) -> set[int]:
    """Return space positions measured in non-space Unicode code points."""
    count = 0
    positions = set()
    for char in text:
        if char == " ":
            positions.add(count)
        else:
            count += 1
    return positions


class Metrics:
    """Corpus-level micro-averages; never retains reference/hypothesis text."""

    def __init__(self) -> None:
        self.cer = Edits()
        self.wer = Edits()
        self.literal_cer = Edits()
        self.literal_wer = Edits()
        self.scored = 0
        self.empty = 0
        self.normalized_empty = 0
        self.exact = 0
        self.boundary_eligible = 0
        self.boundary_ref = 0
        self.boundary_insert = 0
        self.boundary_delete = 0

    def add(self, reference: str, hypothesis: str) -> None:
        validate_text(reference, reference=True)
        validate_text(hypothesis)
        ref, hyp = normalize(reference), normalize(hypothesis)
        raw_ref, raw_hyp = literal(reference), literal(hypothesis)
        ref_chars, hyp_chars = ref.replace(" ", ""), hyp.replace(" ", "")
        self.cer += edit_counts(ref_chars, hyp_chars)
        self.wer += edit_counts(ref.split(), hyp.split())
        self.literal_cer += edit_counts(raw_ref.replace(" ", ""), raw_hyp.replace(" ", ""))
        self.literal_wer += edit_counts(raw_ref.split(), raw_hyp.split())
        self.scored += 1
        self.empty += not raw_hyp
        self.normalized_empty += not hyp
        self.exact += ref == hyp
        # Isolate pure word-boundary errors from spelling errors. No speculative
        # boundary alignment when the non-space character sequences differ.
        if ref_chars == hyp_chars:
            self.boundary_eligible += 1
            ref_spaces, hyp_spaces = _boundaries(ref), _boundaries(hyp)
            self.boundary_ref += len(ref_spaces)
            self.boundary_insert += len(hyp_spaces - ref_spaces)
            self.boundary_delete += len(ref_spaces - hyp_spaces)

    def report(self) -> dict:
        boundary_errors = self.boundary_insert + self.boundary_delete
        return {
            "scored_samples": self.scored,
            "empty_output_samples": self.empty,
            "empty_output_percent": 100 * self.empty / self.scored if self.scored else None,
            "normalized_empty_samples": self.normalized_empty,
            "exact_normalized_matches": self.exact,
            "normalized": {"cer": self.cer.report(), "wer": self.wer.report()},
            "literal": {"cer": self.literal_cer.report(), "wer": self.literal_wer.report()},
            "pure_word_boundary_errors": {
                "eligible_samples": self.boundary_eligible,
                "excluded_samples": self.scored - self.boundary_eligible,
                "reference_boundaries": self.boundary_ref,
                "insertions": self.boundary_insert,
                "deletions": self.boundary_delete,
                "error_rate_percent": (
                    100 * boundary_errors / self.boundary_ref if self.boundary_ref else None
                ),
            },
        }
