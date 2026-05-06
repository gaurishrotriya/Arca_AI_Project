"""
Configuration for the YouTube Medical Pain-Point Scraper.
All channels, search queries, keywords, and settings are defined here.
"""

# ── Target YouTube Channels ──
# Channel handles or names used for video discovery via scrapetube.
# scrapetube supports: channel_url, channel_id, or channel_username.
TARGET_CHANNELS = [
    {"url": "https://www.youtube.com/@DrAnujPachhel", "name": "Dr Anuj Pachhel"},
    {"url": "https://www.youtube.com/@mitali.this.side", "name": "Mitali"},
    {"url": "https://www.youtube.com/@DoctorAni",       "name": "Doctor Ani"},
    {"url": "https://www.youtube.com/@PoorviSachan",    "name": "Poorvi Sachan"},
    {"url": "https://www.youtube.com/@AdvikaSingh",     "name": "Advika Singh"},
    {"url": "https://www.youtube.com/@DocRocks",        "name": "DocRocks"},
]

# ── Search Queries for Broad Video Discovery ──
SEARCH_QUERIES = [
    "First 24-hour internship duty vlog",
    "NEET PG hell week",
    "MBBS Intern Vlog in COVID-19 Ward",
]

# ── Video Title/Description Relevance Keywords ──
# Videos whose title or description contains any of these keywords are prioritized.
VIDEO_RELEVANCE_KEYWORDS = [
    "duty", "internship", "burnout", "night shift", "NEET PG",
]

# Minimum comment count to consider a video "high signal" (preferred, not hard filter)
MIN_COMMENT_COUNT_PREFERRED = 50

# ── Pain-Point Categories & Keywords ──
# Each category maps to a list of keyword phrases.
# Matching is case-insensitive and checks for substring presence.
KEYWORD_CATEGORIES = {
    "Documentation": [
        "discharge summary",
        "LAMA",
        "DAMA",
        "case summary",
        "logbook",
        "paperwork",
    ],
    "Workload": [
        "24 hour duty",
        "36 hour",
        "night shift",
        "no sleep",
        "patient load",
        "IV line",
        "foley",
    ],
    "Toxic Culture": [
        "ragging",
        "toxic senior",
        "verbal abuse",
        "humiliation",
        "burnout",
        "quit medicine",
    ],
    "Research/Thesis": [
        "SPSS",
        "thesis",
        "dissertation",
        "p-value",
        "guide",
    ],
    "Exam Stress": [
        "NEET PG",
        "INI CET",
        "FMGE",
        "prof exam",
        "rank anxiety",
    ],
    "Financial": [
        "stipend",
        "bond",
        "unpaid",
    ],
    "Tech Friction": [
        "app crash",
        "EHR",
        "EMR",
        "slow UI",
        "no support",
        "voice to text",
    ],
}

# ── Exclusion Keywords ──
# Comments containing any of these phrases will be ignored, even if they match a pain-point category.
# This filters out purely supportive, praising, or congratulatory comments.
EXCLUSION_KEYWORDS = [
    "all the best",
    "good luck",
    "proud of you",
    "god bless",
    "you will do great",
    "love you",
    "wow",
    "amazing",
    "congrats",
    "congratulations",
    "best wishes",
    "you got this",
    "blessings",
    "very proud",
    "more power to you",
]

# ── Scraper Settings ──
# Maximum comments to fetch per video (youtube-comment-downloader generator limit)
MAX_COMMENTS_PER_VIDEO = 500

# Maximum videos to fetch per channel
MAX_VIDEOS_PER_CHANNEL = 50

# Maximum videos to fetch per search query
MAX_VIDEOS_PER_SEARCH = 20

# Delay between video processing (seconds) — be polite to YouTube
REQUEST_DELAY = 1.5

# Supabase batch insert size
SUPABASE_BATCH_SIZE = 500
