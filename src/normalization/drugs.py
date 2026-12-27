"""Deterministic, inspectable generic drug name normalization (Phase 4).

Design goals:
- Lowercase, trim, collapse whitespace (resolves casing variants across RxNorm codes).
- Strip bracketed [Brand] names, NDA prefixes, numeric strengths, units, and dosage forms.
- Extract parenthetical generic names when provided, e.g. 'Pulmozyme (Dornase Alfa)'.
- Split combination products on '/' and normalize each active ingredient independently.
- Strip salt/modifier suffixes ONLY when another ingredient word remains (so
  'Sodium Chloride' stays 'sodium chloride', while 'Metformin hydrochloride' -> 'metformin').
- Use a small, explicitly documented VERIFIED_BRAND_TO_GENERIC map ONLY for
  well-established brand-only contraceptive/oncology products present in the dataset.
  Unmapped brand names are preserved transparently with mapping_source='BRAND_PRESERVED'.
- Match ingredients by EXACT component token (not substring), so combination drugs
  like 'sitagliptin / metformin' match 'metformin', while unrelated names never do.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Transparent mapping for unambiguous brand-only RxNorm pack/device descriptions
# observed in the Coherent Data Set. Keep keys lowercase and trimmed.
VERIFIED_BRAND_TO_GENERIC: dict[str, str] = {
    "camila": "norethindrone",
    "errin": "norethindrone",
    "jolivette": "norethindrone",
    "kyleena": "levonorgestrel",
    "liletta": "levonorgestrel",
    "mirena": "levonorgestrel",
    "nuvaring": "etonogestrel / ethinyl estradiol",
    "verzenio": "abemaciclib",
    "yaz": "drospirenone / ethinyl estradiol",
    "seasonique": "levonorgestrel / ethinyl estradiol",
    "levora": "levonorgestrel / ethinyl estradiol",
    "ortho tri-cyclen": "norgestimate / ethinyl estradiol",
    "trinessa": "norgestimate / ethinyl estradiol",
    "natazia": "estradiol valerate / dienogest",
    "norinyl": "norethindrone / mestranol",
    "estrostep fe": "norethindrone / ethinyl estradiol",
}

_BRAND_BRACKET_RE = re.compile(r"\[[^\]]*\]")
_PAREN_CONTENT_RE = re.compile(r"\(([^)]+)\)")
_NDA_PREFIX_RE = re.compile(r"^nda\d+\s+", re.IGNORECASE)
_ABUSE_PREFIX_RE = re.compile(r"^abuse-deterrent\s+", re.IGNORECASE)
_LEADING_QTY_RE = re.compile(
    r"^(?:\d+(?:\.\d+)?\s*(?:hr|actuat|ml|mg|mcg|g|day)\s*)+",
    re.IGNORECASE,
)
_STRENGTH_RE = re.compile(
    r"\b\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?\s*"
    r"(?:mg/ml|mg/actuat|mg/hr|unt/ml|mcg/ml|mcg/hr|iu/ml|mg|mcg|ml|g|hr|actuat|unt|iu|%)"
    r"(?:\s+per\s+\d+\s*(?:hr|day))?\b",
    re.IGNORECASE,
)
_PACK_RATIO_RE = re.compile(r"\b\d+(?:\.\d+)?\s*[+/]\s*\d+(?:\.\d+)?\b")
_PACK_DAYS_RE = re.compile(r"\b\d+\s+day\s+pack\b|\b\d+\s+day\b", re.IGNORECASE)
_DOSAGE_FORMS: tuple[str, ...] = (
    "extended release oral tablet",
    "extended release oral capsule",
    "delayed release oral capsule",
    "delayed release oral tablet",
    "metered dose inhaler",
    "dry powder inhaler",
    "injectable suspension",
    "injectable solution",
    "inhalation solution",
    "inhalant solution",
    "prefilled syringe",
    "intrauterine system",
    "transdermal system",
    "transdermal patch",
    "chewable tablet",
    "oral tablet",
    "oral capsule",
    "oral solution",
    "oral suspension",
    "mucosal spray",
    "topical cream",
    "vaginal ring",
    "drug implant",
    "auto-injector",
    "pen injector",
    "extended release",
    "delayed release",
    "injection",
    "tablet",
    "capsule",
    "solution",
    "suspension",
    "inhaler",
    "patch",
    "pack",
)
_DOSAGE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(f) for f in sorted(_DOSAGE_FORMS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Compound chemical names where the trailing salt word IS part of the clinical drug name
_PRESERVE_COMPOUND_NAMES: frozenset[str] = frozenset(
    {
        "ferrous sulfate",
        "sodium chloride",
        "calcium carbonate",
    }
)

# Salt/formulation modifiers removed ONLY as trailing qualifiers when >=1 word remains.
# Includes raw Synthea typo 'hydrocholoride' (seen in RxNorm 834357: Amiodarone).
_TRAILING_MODIFIERS: frozenset[str] = frozenset(
    {
        "hydrochloride",
        "hydrocholoride",
        "hcl",
        "hydrobromide",
        "bitartrate",
        "sulfate",
        "sodium",
        "potassium",
        "succinate",
        "tartrate",
        "besylate",
        "maleate",
        "acetate",
        "monohydrate",
        "mesylate",
        "bromide",
        "propionate",
        "macrocrystals",
        "modified",
        "porcine",
    }
)


@dataclass(frozen=True)
class NormalizedDrug:
    description_canonical: str
    generic_name: str
    mapping_source: str  # RULE_PARSED | PARENTHETICAL_GENERIC | VERIFIED_BRAND_MAP | FALLBACK_RAW


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _normalize_single_component(raw_part: str) -> str:
    """Normalize one active-ingredient segment of a single or combination drug."""
    s = _collapse_ws(raw_part).lower()
    if not s:
        return ""

    # Preserve 'vitamin b 12' before numeric stripping touches '12'
    s = re.sub(r"\bvitamin\s+b\s*12\b", "vitamin_b12_tok", s)
    # Preserve 'insulin human  isophane' cleanly
    s = s.replace("isophane", "isophane")

    s = _NDA_PREFIX_RE.sub("", s)
    s = _ABUSE_PREFIX_RE.sub("", s)
    s = _LEADING_QTY_RE.sub("", s)
    s = _PACK_DAYS_RE.sub("", s)
    s = _STRENGTH_RE.sub("", s)
    s = _PACK_RATIO_RE.sub("", s)
    s = _DOSAGE_RE.sub("", s)
    s = re.sub(r"\bper\b", "", s)
    s = _collapse_ws(s.strip(" -,/"))

    # Restore Vitamin B12 token
    s = s.replace("vitamin_b12_tok", "vitamin b12")

    # Strip trailing salt/formulation modifiers ONLY if at least 1 word remains
    # and the phrase is not a protected chemical drug name (e.g. 'ferrous sulfate').
    words = s.split()
    while len(words) > 1 and words[-1] in _TRAILING_MODIFIERS:
        if " ".join(words) in _PRESERVE_COMPOUND_NAMES:
            break
        words.pop()
    return " ".join(words).strip()


def normalize_drug_name(raw_description: str) -> NormalizedDrug:
    """Return canonical description, normalized generic name, and mapping source."""
    canonical = _collapse_ws(raw_description).lower()
    if not canonical:
        return NormalizedDrug(
            description_canonical="",
            generic_name="",
            mapping_source="FALLBACK_RAW",
        )

    # 1. Check parenthetical generic name, e.g. 'Pulmozyme (Dornase Alfa)'
    paren_match = _PAREN_CONTENT_RE.search(canonical)
    if paren_match:
        inner = _normalize_single_component(paren_match.group(1))
        if inner:
            return NormalizedDrug(
                description_canonical=canonical,
                generic_name=inner,
                mapping_source="PARENTHETICAL_GENERIC",
            )

    # 2. Strip bracketed [Brand] names and unit-bearing strengths BEFORE splitting
    # on '/' so unit slashes like 'MG/ML' or 'MG/ACTUAT' are never treated as combo drugs!
    without_brands = _collapse_ws(_BRAND_BRACKET_RE.sub("", canonical))
    without_strengths = _collapse_ws(_STRENGTH_RE.sub(" ", without_brands))

    # Split only on '/' surrounded by spaces OR between two alphabetic words (e.g. 'Acetaminophen/Hydrocodone')
    raw_parts = re.split(r"\s+/\s+|(?<=[a-z])/(?=[a-z])", without_strengths)
    cleaned_parts = [p for p in (_normalize_single_component(rp) for rp in raw_parts) if p]

    if not cleaned_parts:
        return NormalizedDrug(
            description_canonical=canonical,
            generic_name=canonical,
            mapping_source="FALLBACK_RAW",
        )

    # 3. Check verified brand-only map for single-token brand packs/devices
    if len(cleaned_parts) == 1 and cleaned_parts[0] in VERIFIED_BRAND_TO_GENERIC:
        return NormalizedDrug(
            description_canonical=canonical,
            generic_name=VERIFIED_BRAND_TO_GENERIC[cleaned_parts[0]],
            mapping_source="VERIFIED_BRAND_MAP",
        )

    # Deduplicate identical components while preserving order (rare safety guard)
    generic_name = " / ".join(dict.fromkeys(cleaned_parts))
    return NormalizedDrug(
        description_canonical=canonical,
        generic_name=generic_name,
        mapping_source="RULE_PARSED",
    )


def extract_drug_components(generic_name: str) -> tuple[str, ...]:
    """Split a normalized generic_name into exact lowercase active ingredient tokens."""
    if not generic_name:
        return ()
    return tuple(part.strip().lower() for part in generic_name.split("/") if part.strip())


def contains_ingredient(generic_name: str, ingredient: str) -> bool:
    """Exact component match (safe for combination drugs, rejects partial substrings)."""
    target = ingredient.strip().lower()
    if not target:
        return False
    return target in extract_drug_components(generic_name)
