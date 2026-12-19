"""Dialect vocabulary: one place for every regional word the app knows.

Two uses:
  1. stt_keyterms()      bias list for ElevenLabs Scribe keyterm prompting.
                         Limits (batch): up to 1000 terms, <= 50 characters and
                         <= 5 words each. Keyterms are billed extra, so keep the
                         list short and relevant.
  2. symptom_terms()     {symptom_field: [phrases]} used by llm_extractor.py
                         (a) as a keyword safety net and (b) as examples in the
                         AI prompt. The keys are the SYMPTOM_FIELDS names.

How to extend (this is where the project's dialect coverage grows):
  * Collect the phrase from a native speaker or a dialect dataset
    (Mendeley "Bangla Regional Dialects Speech Dataset", Ben-10, RegSpeech12).
  * Put it in REVIEWED_SYMPTOM_TERMS once a native speaker has confirmed it.
  * Terms in UNREVIEWED_SYMPTOM_TERMS are best guesses. They are active while
    USE_UNREVIEWED_SYMPTOM_TERMS is True; a wrong term can only ADD a symptom
    chip that the user can remove on the confirm screen, it never hides one.
    Set the flag to False to switch them off.

Negations ("নাই", "না" ...) are handled in llm_extractor.py, do not add them here.
"""

DANGER_SIGN_TERMS = [
    "রক্তপাত",
    "রক্ত পড়ছে",
    "পানি ভেঙে গেছে",
    "খিঁচুনি",
    "অজ্ঞান",
    "বাচ্চা নড়ছে না",
    "তীব্র মাথা ব্যথা",
    "চোখে ঝাপসা দেখা",
    "পা ফুলে গেছে",
    "মুখ ফুলে গেছে",
    "পেটে ব্যথা",
    "জ্বর",
    "বমি",
    "মাথা ঘোরা",
    "শ্বাসকষ্ট",
    "গর্ভাবস্থা",
    "প্রসব ব্যথা",
    "ম্যাডাম",
]

# Native-speaker-reviewed Sylheti / Chittagonian forms for the ElevenLabs bias list.
DIALECT_TERMS: list[str] = []


# --- Symptom-level dialect lexicon -------------------------------------------

# Confirmed by a native speaker. Fill this in, region by region, e.g.
#   "bleeding": ["<phrase>", ...],
REVIEWED_SYMPTOM_TERMS: dict[str, list[str]] = {}

# Best guesses (NOT yet reviewed by a native speaker). Verify, then move up.
UNREVIEWED_SYMPTOM_TERMS: dict[str, list[str]] = {
    "bleeding": ["রক্ত পড়তেছে", "রক্ত যাইতেছে"],
    "blurred_vision": ["চোখে আন্ধার"],
    "swelling_face_hands": ["মুখ ফুইলা", "হাত ফুইলা"],
    "reduced_fetal_movement": ["বাচ্চা নড়ে নাই", "বাচ্চা নড়তেছে না"],
    "water_breaking": ["পানি ভাইঙ্গা"],
}

USE_UNREVIEWED_SYMPTOM_TERMS = True


def symptom_terms() -> dict[str, list[str]]:
    """Merged {symptom_field: [phrases]} (reviewed first, then unreviewed if enabled)."""
    sources = [REVIEWED_SYMPTOM_TERMS]
    if USE_UNREVIEWED_SYMPTOM_TERMS:
        sources.append(UNREVIEWED_SYMPTOM_TERMS)

    merged: dict[str, list[str]] = {}
    for source in sources:
        for field, phrases in source.items():
            bucket = merged.setdefault(field, [])
            for phrase in phrases:
                phrase = phrase.strip()
                if phrase and phrase not in bucket:
                    bucket.append(phrase)
    return merged


def stt_keyterms() -> list[str]:
    """Deduplicated keyterm list, within ElevenLabs batch limits."""
    seen: list[str] = []
    for term in DANGER_SIGN_TERMS + DIALECT_TERMS:
        term = term.strip()
        if term and len(term) <= 50 and len(term.split()) <= 5 and term not in seen:
            seen.append(term)
    return seen[:1000]
