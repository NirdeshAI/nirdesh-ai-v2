"""Deterministic, word-boundary-safe matching of notice text against a student profile.

The original implementation used plain substring checks (for example ``"be "`` for
B.E. or ``"i year"`` for first year). Those produced false matches such as
"will **be** submitted" -> B.E. and "II year" -> first year. Every alias here is a
compiled regular expression with explicit boundaries, so a token only matches
when it stands on its own.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Iterable

# Boundary that treats letters/digits as word characters but allows dots inside
# abbreviations such as "B.Tech" or "M.Sc." to be matched explicitly.
_L = r"(?<![a-z0-9])"
_R = r"(?![a-z0-9])"


def _rx(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"{_L}(?:{p}){_R}" for p in patterns), re.IGNORECASE)


# ---------------------------------------------------------------------------
# Academic year
# ---------------------------------------------------------------------------
_YEAR_PATTERNS: dict[int, re.Pattern[str]] = {
    1: _rx(r"1st\s*-?\s*y(?:ea)?r", r"first\s*-?\s*y(?:ea)?r", r"fresh(?:er|ers|man|men)",
           r"(?:year|yr)\s*-?\s*(?:1|i|one)", r"i\s*-?\s*(?:year|yr)",
           r"sem(?:ester)?\s*-?\s*(?:1|2|i|ii)", r"(?:1st|2nd|first|second)\s+sem(?:ester)?",
           r"f\.\s?y\."),
    2: _rx(r"2nd\s*-?\s*y(?:ea)?r", r"second\s*-?\s*y(?:ea)?r", r"sophomores?",
           r"(?:year|yr)\s*-?\s*(?:2|ii|two)", r"ii\s*-?\s*(?:year|yr)",
           r"sem(?:ester)?\s*-?\s*(?:3|4|iii|iv)", r"(?:3rd|4th|third|fourth)\s+sem(?:ester)?",
           r"s\.\s?y\."),
    3: _rx(r"3rd\s*-?\s*y(?:ea)?r", r"third\s*-?\s*y(?:ea)?r", r"pre\s*-?\s*final\s+y(?:ea)?r",
           r"(?:year|yr)\s*-?\s*(?:3|iii|three)", r"iii\s*-?\s*(?:year|yr)",
           r"sem(?:ester)?\s*-?\s*(?:5|6|v|vi)", r"(?:5th|6th|fifth|sixth)\s+sem(?:ester)?",
           r"t\.\s?y\."),
    4: _rx(r"4th\s*-?\s*y(?:ea)?r", r"fourth\s*-?\s*y(?:ea)?r", r"final\s*-?\s*y(?:ea)?r",
           r"(?:year|yr)\s*-?\s*(?:4|iv|four)", r"iv\s*-?\s*(?:year|yr)",
           r"sem(?:ester)?\s*-?\s*(?:7|8|vii|viii)", r"(?:7th|8th|seventh|eighth)\s+sem(?:ester)?",
           r"b\.?\s?e\.?\s+final"),
}

_BARE_YEAR = {
    "1": 1, "i": 1, "first": 1, "1st": 1,
    "2": 2, "ii": 2, "second": 2, "2nd": 2,
    "3": 3, "iii": 3, "third": 3, "3rd": 3,
    "4": 4, "iv": 4, "fourth": 4, "4th": 4, "final": 4,
}

# ---------------------------------------------------------------------------
# Course / programme
# ---------------------------------------------------------------------------
_COURSE_PATTERNS: dict[str, re.Pattern[str]] = {
    "btech": _rx(r"b\.?\s?tech\.?", r"bachelor\s+of\s+technology", r"b\.\s?e\.?",
                 r"bachelor\s+of\s+engineering"),
    "mtech": _rx(r"m\.?\s?tech\.?", r"master\s+of\s+technology", r"m\.\s?e\.?",
                 r"master\s+of\s+engineering"),
    "bca": _rx(r"b\.?\s?c\.?\s?a\.?", r"bachelor\s+of\s+computer\s+applications?"),
    "mca": _rx(r"m\.?\s?c\.?\s?a\.?", r"master\s+of\s+computer\s+applications?"),
    "bba": _rx(r"b\.?\s?b\.?\s?a\.?", r"bachelor\s+of\s+business\s+administration"),
    "mba": _rx(r"m\.?\s?b\.?\s?a\.?", r"master\s+of\s+business\s+administration", r"pgdm"),
    "bsc": _rx(r"b\.?\s?sc\.?", r"bachelor\s+of\s+science"),
    "msc": _rx(r"m\.?\s?sc\.?", r"master\s+of\s+science"),
    "bcom": _rx(r"b\.?\s?com\.?", r"bachelor\s+of\s+commerce"),
    "mcom": _rx(r"m\.?\s?com\.?", r"master\s+of\s+commerce"),
    # "BA"/"MA" only with dots or the long form: bare "ba"/"ma" are too ambiguous.
    "ba": _rx(r"b\.\s?a\.?", r"bachelor\s+of\s+arts"),
    "ma": _rx(r"m\.\s?a\.?", r"master\s+of\s+arts"),
    "bpharm": _rx(r"b\.?\s?pharm(?:a|acy)?\.?", r"bachelor\s+of\s+pharmacy"),
    "mbbs": _rx(r"m\.?\s?b\.?\s?b\.?\s?s\.?"),
    "llb": _rx(r"ll\.?\s?b\.?", r"bachelor\s+of\s+laws?"),
    "barch": _rx(r"b\.?\s?arch\.?", r"bachelor\s+of\s+architecture"),
    "phd": _rx(r"ph\.?\s?d\.?", r"doctor\s+of\s+philosophy", r"doctoral"),
    "diploma": _rx(r"diploma", r"polytechnic"),
}

# ---------------------------------------------------------------------------
# Branch / specialisation
# ---------------------------------------------------------------------------
_BRANCH_PATTERNS: dict[str, re.Pattern[str]] = {
    # Upper-case "IT" only (case-sensitive below) to avoid the pronoun "it".
    "it": _rx(r"information\s+technology"),
    "cse": _rx(r"computer\s+science(?:\s*(?:and|&)\s*engineering)?", r"c\.?\s?s\.?\s?e\.?",
               r"cs\s*&\s*e", r"comp\.?\s+sci\.?", r"computer\s+engineering"),
    "ece": _rx(r"electronics\s*(?:and|&)\s*communications?(?:\s+engineering)?", r"e\.?\s?c\.?\s?e\.?",
               r"e\s*&\s*tc", r"entc", r"extc"),
    "eee": _rx(r"electrical\s*(?:and|&)\s*electronics?(?:\s+engineering)?", r"e\.?\s?e\.?\s?e\.?"),
    "ee": _rx(r"electrical\s+engineering", r"e\.e\."),
    "me": _rx(r"mechanical(?:\s+engineering)?", r"mech"),
    "ce": _rx(r"civil(?:\s+engineering)?"),
    "che": _rx(r"chemical\s+engineering"),
    "aids": _rx(r"artificial\s+intelligence\s*(?:and|&)\s*data\s+science", r"ai\s*&\s*ds", r"ai\s*-?\s*ds", r"aids"),
    "aiml": _rx(r"artificial\s+intelligence\s*(?:and|&)\s*machine\s+learning", r"ai\s*&\s*ml", r"ai\s*-?\s*ml", r"aiml"),
    "ds": _rx(r"data\s+science"),
    "biotech": _rx(r"bio\s*-?\s*technology", r"biotech"),
}
# Short upper-case codes that must be matched case-sensitively (they collide with
# ordinary English words in lower case: "it", "me", "ce", "ee").
_CASE_SENSITIVE_BRANCH = {
    "it": re.compile(r"(?<![A-Za-z0-9])\(?IT\)?(?![A-Za-z0-9])"),
    "me": re.compile(r"(?<![A-Za-z0-9])ME(?![A-Za-z0-9])"),
    "ce": re.compile(r"(?<![A-Za-z0-9])CE(?![A-Za-z0-9])"),
    "ee": re.compile(r"(?<![A-Za-z0-9])EE(?![A-Za-z0-9])"),
}

# Phrases meaning "everyone", which should never produce a mismatch.
_ALL_STUDENTS = re.compile(
    r"\ball\s+(?:the\s+)?(?:students|branches|departments|years|courses|programmes|programs)\b"
    r"|\b(?:open|applicable)\s+to\s+all\b",
    re.IGNORECASE,
)

# Attributes that the 4-field profile cannot answer.
UNPROVIDED_ATTR_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:cgpa|sgpa|gpa|cpi|spi|percentage|percent|marks|score|grade)\b|\d+(?:\.\d+)?\s*%", re.I),
    re.compile(r"\b(?:income|salary|family\s+income|annual\s+income|bpl)\b", re.I),
    re.compile(
        r"\b(?:category|caste|sc|st|obc|ews|pwd|pwbd|divyang|minority|domicile|resident|nri)\b", re.I
    ),
    re.compile(r"\b(?:attendance|backlogs?|arrears?|kt|atkt|detained|debarred)\b", re.I),
    re.compile(r"\b(?:hostel(?:ler)?s?|day\s+scholars?)\b", re.I),
    re.compile(r"\b(?:age\s+limit|below\s+\d+\s+years|gender|female|girls?|women|male|boys?)\b", re.I),
)


def _first_match(patterns: dict, text: str) -> set:
    return {key for key, rx in patterns.items() if rx.search(text)}


@lru_cache(maxsize=2048)
def detect_years(text: str) -> frozenset[int]:
    found = set(_first_match(_YEAR_PATTERNS, text or ""))
    bare = (text or "").strip().lower().rstrip(".")
    bare = re.sub(r"\s*(?:year|yr)$", "", bare).strip()
    if bare in _BARE_YEAR:
        found.add(_BARE_YEAR[bare])
    return frozenset(found)


@lru_cache(maxsize=2048)
def detect_courses(text: str) -> frozenset[str]:
    found = set(_first_match(_COURSE_PATTERNS, text or ""))
    bare = re.sub(r"[^a-z]", "", (text or "").lower())
    if bare in _COURSE_PATTERNS:
        found.add(bare)
    if bare == "be":
        found.add("btech")
    if bare == "me" and "mtech" not in found and len((text or "").strip()) <= 4:
        found.add("mtech")
    return frozenset(found)


@lru_cache(maxsize=2048)
def detect_branches(text: str, *, is_profile: bool = False) -> frozenset[str]:
    text = text or ""
    found = set(_first_match(_BRANCH_PATTERNS, text))
    for key, rx in _CASE_SENSITIVE_BRANCH.items():
        if rx.search(text):
            found.add(key)
    if is_profile:
        bare = re.sub(r"[^a-z]", "", text.lower())
        if bare in _BRANCH_PATTERNS or bare in _CASE_SENSITIVE_BRANCH:
            found.add(bare)
        if bare in {"cs", "comp", "computer"}:
            found.add("cse")
    # ECE/EEE text often also mentions "electronics"; EE is a subset of EEE text.
    if "eee" in found:
        found.discard("ee")
    return frozenset(found)


def mentions_everyone(text: str) -> bool:
    return bool(_ALL_STUDENTS.search(text or ""))


def needs_unprovided_attribute(text: str) -> bool:
    return any(p.search(text or "") for p in UNPROVIDED_ATTR_PATTERNS)


def evaluate(
    requirement_text: str,
    profile: dict[str, str],
    ai_choice: str = "unknown",
    item_status: str = "needs_check",
) -> tuple[str, str]:
    """Return (applies_to_student, human_readable_reason)."""
    ai_choice = (ai_choice or "unknown").lower()
    if ai_choice not in ("yes", "no", "unknown"):
        ai_choice = "unknown"

    if not any((profile or {}).values()):
        return "unknown", "Your profile is empty, so this could not be checked."

    text = requirement_text or ""
    everyone = mentions_everyone(text)

    dims: list[tuple[str, Iterable, Iterable]] = [
        ("course", detect_courses(text), detect_courses(profile.get("course", ""))),
        ("year", detect_years(text), detect_years(profile.get("academic_year", ""))),
        ("branch", detect_branches(text), detect_branches(profile.get("branch", ""), is_profile=True)),
    ]

    mentioned = matched = 0
    missing: list[str] = []
    for name, req, prof in dims:
        req, prof = set(req), set(prof)
        if not req or everyone:
            continue
        mentioned += 1
        if not prof:
            missing.append(name)
            continue
        if req & prof:
            matched += 1
        else:
            return "no", f"The notice targets a different {name} than yours."

    if needs_unprovided_attribute(text):
        if ai_choice == "no":
            return "no", "The AI found a clear conflict with your details."
        return "unknown", "Needs details not in your profile (e.g. marks, category, attendance)."

    if missing:
        return "unknown", f"Add your {', '.join(missing)} to your profile to check this."

    if mentioned and mentioned == matched:
        if item_status == "needs_check" and ai_choice == "unknown":
            return "unknown", "Matches your profile, but the evidence needs a check."
        return "yes", "Matches your course/year/branch."

    if everyone and ai_choice != "no":
        return "yes", "Open to all students."

    if ai_choice == "yes" and item_status == "needs_check":
        return "unknown", "The AI thinks it applies, but the evidence could not be verified."

    reasons = {"yes": "The AI judged this applies to you.",
               "no": "The AI judged this does not apply to you.",
               "unknown": "Not enough information to decide."}
    return ai_choice, reasons[ai_choice]
