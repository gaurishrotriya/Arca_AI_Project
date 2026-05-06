"""
Video Discovery Module
======================
Fetches video metadata from:
  1. Target YouTube channels (via scrapetube)
  2. YouTube search queries (via scrapetube)

Filters videos by relevance keywords in title/description.
No YouTube API key required.
"""

import time
from typing import Generator

import scrapetube

from config import (
    MAX_VIDEOS_PER_CHANNEL,
    MAX_VIDEOS_PER_SEARCH,
    MIN_COMMENT_COUNT_PREFERRED,
    REQUEST_DELAY,
    SEARCH_QUERIES,
    TARGET_CHANNELS,
    VIDEO_RELEVANCE_KEYWORDS,
)


# ────────────────────────────────────────────────────────────────────
# Internal helpers
# ────────────────────────────────────────────────────────────────────
def _video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _extract_title(video: dict) -> str:
    """Safely pull the title string from a scrapetube video dict."""
    title = video.get("title", {})
    if isinstance(title, dict):
        runs = title.get("runs", [])
        if runs:
            return runs[0].get("text", "")
        return title.get("simpleText", "")
    return str(title)


def _extract_description(video: dict) -> str:
    """Best-effort extraction of description snippet from search/channel metadata."""
    desc = video.get("descriptionSnippet", {})
    if isinstance(desc, dict):
        runs = desc.get("runs", [])
        return " ".join(r.get("text", "") for r in runs)
    return str(desc) if desc else ""


def _extract_view_count(video: dict) -> int:
    """Parse view count from scrapetube metadata."""
    vc = video.get("viewCountText", {})
    if isinstance(vc, dict):
        text = vc.get("simpleText", "0")
    else:
        text = str(vc) if vc else "0"
    # Strip non-digit characters ("1,234 views" -> 1234)
    digits = "".join(c for c in text if c.isdigit())
    return int(digits) if digits else 0


def _is_relevant(title: str, description: str) -> bool:
    """Check if a video title or description contains any relevance keyword."""
    combined = (title + " " + description).lower()
    return any(kw.lower() in combined for kw in VIDEO_RELEVANCE_KEYWORDS)


# ────────────────────────────────────────────────────────────────────
# Public API
# ────────────────────────────────────────────────────────────────────
def get_videos_from_channel(channel_info: dict, limit: int = MAX_VIDEOS_PER_CHANNEL) -> list[dict]:
    """
    Fetch videos from a single YouTube channel.
    Returns list of dicts with: video_id, title, url, source_channel, view_count
    """
    results: list[dict] = []
    channel_url = channel_info["url"]
    channel_name = channel_info["name"]

    print(f"  📺 Fetching videos from {channel_name} ({channel_url}) ...")

    try:
        videos = scrapetube.get_channel(
            channel_url=channel_url,
            limit=limit,
            sort_by="newest",
            sleep=REQUEST_DELAY,
        )

        for video in videos:
            video_id = video.get("videoId", "")
            if not video_id:
                continue

            title = _extract_title(video)
            description = _extract_description(video)

            results.append({
                "video_id": video_id,
                "title": title,
                "url": _video_url(video_id),
                "source_channel": channel_name,
                "view_count": _extract_view_count(video),
                "is_relevant": _is_relevant(title, description),
            })

    except Exception as exc:
        print(f"    [ERR] Failed to fetch channel {channel_name}: {exc}")

    print(f"    Found {len(results)} videos")
    return results


def get_videos_from_search(query: str, limit: int = MAX_VIDEOS_PER_SEARCH) -> list[dict]:
    """
    Search YouTube for a query and return matching video metadata.
    """
    results: list[dict] = []

    print(f'  🔍 Searching: "{query}" ...')

    try:
        videos = scrapetube.get_search(
            query=query,
            limit=limit,
            sleep=REQUEST_DELAY,
        )

        for video in videos:
            video_id = video.get("videoId", "")
            if not video_id:
                continue

            title = _extract_title(video)
            description = _extract_description(video)

            results.append({
                "video_id": video_id,
                "title": title,
                "url": _video_url(video_id),
                "source_channel": "search",
                "view_count": _extract_view_count(video),
                "is_relevant": _is_relevant(title, description),
            })

    except Exception as exc:
        print(f"    [ERR] Search failed for '{query}': {exc}")

    print(f"    Found {len(results)} videos")
    return results


def get_videos() -> list[dict]:
    """
    Master function: discover videos from all configured channels + search queries.
    Prioritises relevant videos but keeps all for completeness.
    Deduplicates by video_id.
    """
    all_videos: list[dict] = []
    seen_ids: set[str] = set()

    # 1) Channel-based discovery
    print("\n" + "─" * 60)
    print("  PHASE 1 — Channel Video Discovery")
    print("─" * 60)
    for channel in TARGET_CHANNELS:
        videos = get_videos_from_channel(channel)
        for v in videos:
            if v["video_id"] not in seen_ids:
                seen_ids.add(v["video_id"])
                all_videos.append(v)
        time.sleep(REQUEST_DELAY)

    # 2) Search-based discovery
    print("\n" + "─" * 60)
    print("  PHASE 2 — Search Query Video Discovery")
    print("─" * 60)
    for query in SEARCH_QUERIES:
        videos = get_videos_from_search(query)
        for v in videos:
            if v["video_id"] not in seen_ids:
                seen_ids.add(v["video_id"])
                all_videos.append(v)
        time.sleep(REQUEST_DELAY)

    # Sort: relevant first, then by view count descending
    all_videos.sort(key=lambda v: (not v["is_relevant"], -v["view_count"]))

    total = len(all_videos)
    relevant = sum(1 for v in all_videos if v["is_relevant"])
    print(f"\n  Total unique videos discovered: {total}  (relevant: {relevant})")

    return all_videos
