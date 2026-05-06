"""
Lead Validation & Filtering Module
===================================
Implements strict rule-based filtering to reduce noise and ensure only
meaningful, problem-driven comments are stored in Supabase.

No LLM APIs — fully deterministic and fast.
"""

import re
from typing import Tuple

# ────────────────────────────────────────────────────────────────────
# Keyword Lists
# ────────────────────────────────────────────────────────────────────

PAIN_KEYWORDS = [
    # Emotional distress
    "burnout", "stress", "depressed", "tired", "exhausted",
    "frustrated", "overwhelmed", "anxious", "worried",
    
    # Knowledge gaps / guidance
    "no guidance", "confused", "don't know", "didn't know",
    "don't understand", "wasted", "lost",
    
    # Negative experiences
    "regret", "toxic", "ragging", "harassment", "abuse",
    "humiliation", "bullying", "trauma",
    
    # Financial / career
    "low salary", "no job", "unpaid", "bond", "stipend",
    "financial", "can't afford", "broke",
    
    # Workload / time
    "long hours", "no sleep", "24 hour", "36 hour",
    "night shift", "overworked", "endless",
    
    # Medical exams
    "neet pg", "neet ug", "mbbs", "exam pressure",
    "entrance exam", "competitive exam",
    
    # Failure / struggle
    "drop year", "drop", "failed", "not able to",
    "can't pass", "struggling", "difficult",
    
    # Systemic issues
    "ragging", "harassment", "discrimination",
]

INTENT_KEYWORDS = [
    "how", "what", "please", "guide", "help",
    "advice", "suggest", "recommend", "request",
]

MEDICAL_KEYWORDS = [
    "doctor", "mbbs", "medico", "intern", "residency",
    "hospital", "patient", "duty", "neet",
    "medicine", "medical", "pg", "ug", "course",
    "ward", "clinical", "nursing", "healthcare",
]

PRAISE_KEYWORDS = [
    "great", "nice", "amazing", "motivated", "thanks",
    "wow", "awesome", "wonderful", "perfect", "best",
    "love", "beautiful", "inspiring", "excellent",
    "incredible", "fantastic", "brilliant",
]

GENERIC_REQUEST_PATTERNS = [
    r"\b(make|do|please (?:make|do|help|guide|suggest|tell|share))\b",
    r"\b(any|some) (tips|advice|help)\b",
    r"\b(what|which|when|where|how|can|could|should|would|is|are|do|does)\b.*\?",
    r"\b(what|which) (is|are|should|would)\b",
    r"\bsuggest (?:a|some)\b",
]

STRUGGLE_KEYWORDS = [
    "burnout", "stress", "stressed", "depressed", "tired", "exhausted",
    "frustrated", "overwhelmed", "anxious", "worried", "worried",
    "confused", "don't know", "dont know", "didn't know", "can't", "cannot",
    "can't afford", "cannot afford", "unable", "not able", "no guidance",
    "wasted", "lost", "regret", "toxic", "ragging", "harassment", "abuse",
    "humiliation", "bullying", "trauma", "no support", "not supported",
    "low salary", "unpaid", "bond", "poor stipend", "no stipend", "no break",
    "24 hour", "36 hour", "night shift", "long hours", "overworked",
    "difficult", "difficulty", "difficulties", "pressure", "hopeless",
    "sick", "suffering", "struggling", "stressed", "panic",
]

SPAM_PATTERNS = [
    r"http\S+",  # URLs
    r"www\.\S+",
    r"use code",
    r"discount",
    r"offer",
    r"promo",
    r"click here",
    r"subscribe",
    r"follow me",
    r"check out",
    r"buy now",
]

FIRST_PERSON_INDICATORS = [
    r"\bi\b",  # I
    r"\bmy\b",  # my
    r"\bme\b",  # me
    r"\bmine\b",  # mine
    r"\bwe\b",  # we
    r"\bour\b",  # our
    r"\bus\b",  # us
]

# ────────────────────────────────────────────────────────────────────
# Pre-compiled Patterns
# ────────────────────────────────────────────────────────────────────

SPAM_PATTERN = re.compile("|".join(SPAM_PATTERNS), re.IGNORECASE)
FIRST_PERSON_PATTERN = re.compile("|".join(FIRST_PERSON_INDICATORS), re.IGNORECASE)
PAIN_KEYWORD_PATTERN = re.compile(r"\b(" + "|".join(re.escape(kw) for kw in PAIN_KEYWORDS) + r")\b", re.IGNORECASE)
INTENT_PATTERN = re.compile(r"\b(" + "|".join(re.escape(kw) for kw in INTENT_KEYWORDS) + r")\b", re.IGNORECASE)
MEDICAL_PATTERN = re.compile(r"\b(" + "|".join(re.escape(kw) for kw in MEDICAL_KEYWORDS) + r")\b", re.IGNORECASE)
PRAISE_PATTERN = re.compile(r"\b(" + "|".join(re.escape(kw) for kw in PRAISE_KEYWORDS) + r")\b", re.IGNORECASE)
GENERIC_REQUEST_PATTERN = re.compile("|".join(GENERIC_REQUEST_PATTERNS), re.IGNORECASE)
STRUGGLE_PATTERN = re.compile(r"\b(" + "|".join(re.escape(kw) for kw in STRUGGLE_KEYWORDS) + r")\b", re.IGNORECASE)
PERSONAL_PATTERN = re.compile("|".join(FIRST_PERSON_INDICATORS), re.IGNORECASE)


# ────────────────────────────────────────────────────────────────────
# Utility Functions
# ────────────────────────────────────────────────────────────────────

def _clean_text(text: str) -> str:
    """Remove emojis and excessive whitespace from text."""
    # Remove emojis
    text = re.sub(r"[^\w\s\-.,!?']", "", text)
    # Remove excessive whitespace
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _truncate_to_chars(text: str, max_chars: int = 200) -> str:
    """Truncate text to max characters, breaking at word boundaries."""
    if len(text) <= max_chars:
        return text
    truncated = text[:max_chars]
    # Try to break at last space
    last_space = truncated.rfind(" ")
    if last_space > max_chars - 50:
        return truncated[:last_space] + "..."
    return truncated + "..."


def _count_keyword_matches(text: str, pattern: re.Pattern) -> int:
    """Count unique keyword matches in text."""
    matches = pattern.findall(text)
    return len(set(matches))  # Unique matches


def _extract_keywords(text: str, pattern: re.Pattern) -> list[str]:
    """Extract unique matched keywords."""
    matches = pattern.findall(text)
    return list(set(matches))


# ────────────────────────────────────────────────────────────────────
# Main Validation Function
# ────────────────────────────────────────────────────────────────────

def is_valid_lead(comment: str) -> Tuple[bool, dict]:
    """
    Validate a comment as a potential lead.

    Returns:
        (True, metadata) if valid
        (False, None) if invalid
    """
    if not comment or not isinstance(comment, str):
        return False, None

    # ── RULE 1: Length check ──
    if len(comment.strip()) < 15:
        return False, None

    # ── RULE 2: Reject if only praise ──
    praise_count = _count_keyword_matches(comment, PRAISE_PATTERN)
    pain_count = _count_keyword_matches(comment, PAIN_KEYWORD_PATTERN)
    
    # If comment is mostly praise and no pain keywords, reject
    if praise_count > 0 and pain_count == 0:
        return False, None

    # ── RULE 3: Must contain first-person indicator OR pain/intent ──
    has_first_person = bool(FIRST_PERSON_PATTERN.search(comment))
    
    # ── RULE 4: Reject spam patterns ──
    if SPAM_PATTERN.search(comment):
        return False, None

    # ── RULE 5: Reject replies (start with @mention) ──
    if comment.strip().startswith("@"):
        return False, None

    # ── SCORING SYSTEM ──
    pain_score = min(_count_keyword_matches(comment, PAIN_KEYWORD_PATTERN), 5)
    intent_score = 1 if INTENT_PATTERN.search(comment) else 0
    medical_score = 1 if MEDICAL_PATTERN.search(comment) else 0
    
    # ── FINAL DECISION ──
    # Accept if:
    # - (pain_score >= 2 AND medical_score == 1) OR
    # - (intent_score == 1 AND medical_score == 1) OR
    # - (has_first_person AND pain_score >= 1 AND medical_score == 1)
    
    is_valid = (
        (pain_score >= 2 and medical_score == 1) or
        (intent_score == 1 and medical_score == 1) or
        (has_first_person and pain_score >= 1 and medical_score == 1)
    )

    if not is_valid:
        return False, None

    # ── CLEAN OUTPUT ──
    cleaned = _clean_text(comment)
    cleaned = _truncate_to_chars(cleaned, max_chars=200)

    matched_keywords = _extract_keywords(comment, PAIN_KEYWORD_PATTERN)

    metadata = {
        "pain_score": pain_score,
        "intent_score": intent_score,
        "medical_relevance": medical_score,
        "keywords": matched_keywords,
        "has_first_person": has_first_person,
    }

    return True, metadata


# ────────────────────────────────────────────────────────────────────
# Statistics Tracker
# ────────────────────────────────────────────────────────────────────

class LeadValidationStats:
    """Track validation statistics across a batch."""

    def __init__(self):
        self.total_comments = 0
        self.valid_leads = 0
        self.rejected_leads = 0

    def process(self, comment: str) -> Tuple[bool, dict]:
        """Process a comment and update stats."""
        self.total_comments += 1
        is_valid, meta = is_valid_lead(comment)
        
        if is_valid:
            self.valid_leads += 1
        else:
            self.rejected_leads += 1
        
        return is_valid, meta

    def rejection_rate(self) -> float:
        """Return rejection rate as percentage."""
        if self.total_comments == 0:
            return 0.0
        return (self.rejected_leads / self.total_comments) * 100

    def print_summary(self):
        """Print validation summary."""
        print("\n" + "─" * 60)
        print("  Lead Validation Summary")
        print("─" * 60)
        print(f"  Total comments scanned     : {self.total_comments}")
        print(f"  Valid leads retained       : {self.valid_leads}")
        print(f"  Rejected leads             : {self.rejected_leads}")
        print(f"  Rejection rate             : {self.rejection_rate():.1f}%")
        print("─" * 60)
