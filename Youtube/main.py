#!/usr/bin/env python3
"""
YouTube Medical Pain-Point Scraper — Main Pipeline
===================================================
Orchestrates the full data pipeline:
    1. Discover videos (channels + search)
    2. Fetch comments per video
    3. Filter for pain-point keywords
    4. Deduplicate
    5. Insert into Supabase

Usage:
    pip install -r requirements.txt
    # Copy .env.example → .env and fill in Supabase credentials
    python main.py
    python main.py --max-comments 200          # limit comments per video
    python main.py --dry-run                   # skip Supabase insert
    python main.py --skip-channels             # only use search queries
    python main.py --skip-search               # only use channels
"""

import argparse
import json
import sys
import time
from typing import Tuple

# Fix Windows console encoding so emoji prints never crash
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from config import MAX_COMMENTS_PER_VIDEO
from video_discovery import get_videos
from comments import fetch_comments_safe
from filters import filter_comments
from database import deduplicate_leads, insert_to_supabase
from lead_validator import is_valid_lead, LeadValidationStats


def prepare_supabase_payload(leads: list[dict]) -> Tuple[list[dict], LeadValidationStats]:
    """Normalize and validate leads into the Supabase leads2 schema.
    
    Applies strict filtering to reject low-quality comments.
    Returns tuple of (records, stats).
    """
    stats = LeadValidationStats()
    filtered_records = []
    
    for lead in leads:
        pain_point = lead.get("pain_point", "")
        
        # Validate the pain_point comment
        is_valid, metadata = stats.process(pain_point)
        
        if not is_valid:
            continue
        
        # Build record with validated pain point
        record = {
            "user_id": lead.get("user_id") or "Unknown",
            "pain_point": pain_point,
            "email": lead.get("email", None),
            "phone": lead.get("phone", None),
            "source": "Youtube",
            "processed": False,
        }
        filtered_records.append(record)
    
    return filtered_records, stats


# ────────────────────────────────────────────────────────────────────
# Pipeline
# ────────────────────────────────────────────────────────────────────
def run_pipeline(
    max_comments: int = MAX_COMMENTS_PER_VIDEO,
    dry_run: bool = False,
    skip_channels: bool = False,
    skip_search: bool = False,
) -> dict:
    """
    Execute the full scraping pipeline.

    Returns a summary dict with counts.
    """
    print("=" * 60)
    print("  YouTube Medical Pain-Point Scraper")
    print("=" * 60)

    # ── Step 1: Video discovery ──
    videos = get_videos()

    if not videos:
        print("\n  [WARN] No videos found. Check your channel URLs and search queries.")
        return {"videos": 0, "comments_scanned": 0, "leads_found": 0, "leads_inserted": 0}

    # ── Step 2 & 3: Fetch comments + filter for pain points ──
    print("\n" + "─" * 60)
    print("  PHASE 3 — Comment Extraction & Filtering")
    print("─" * 60)

    all_leads: list[dict] = []
    total_comments_scanned = 0
    videos_processed = 0

    for idx, video in enumerate(videos, 1):
        title = video["title"][:50]
        url = video["url"]
        print(f"\n  [{idx}/{len(videos)}] {title}...")
        print(f"           {url}")

        # Fetch comments
        comments = fetch_comments_safe(url, max_comments)
        comment_count = len(comments)
        total_comments_scanned += comment_count

        if comment_count == 0:
            print(f"           → 0 comments (skipped)")
            continue

        # Filter for pain points
        leads = filter_comments(comments, url)
        all_leads.extend(leads)
        videos_processed += 1

        print(f"           → {comment_count} comments scanned, {len(leads)} pain-point leads found")

        # Brief pause between videos
        time.sleep(0.5)

    # ── Step 4: Deduplicate ──
    print("\n" + "─" * 60)
    print("  PHASE 4 — Deduplication")
    print("─" * 60)

    before_dedup = len(all_leads)
    all_leads = deduplicate_leads(all_leads)
    after_dedup = len(all_leads)
    dupes_removed = before_dedup - after_dedup

    print(f"  Leads before dedup: {before_dedup}")
    print(f"  Duplicates removed: {dupes_removed}")
    print(f"  Unique leads:       {after_dedup}")

    # ── Step 5: Validate leads with strict filtering ──
    print("\n" + "─" * 60)
    print("  PHASE 5 — Lead Validation & Quality Filtering")
    print("─" * 60)

    supabase_records, validation_stats = prepare_supabase_payload(all_leads)
    validation_stats.print_summary()

    # ── Step 6: Prepare JSON upload payload and insert into Supabase ──
    leads_inserted = 0

    output_file = "leads_preview.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(supabase_records, f, indent=2, ensure_ascii=False, default=str)
    print(f"\n  Saved {len(supabase_records)} Supabase-ready leads to {output_file}")

    if dry_run:
        print("\n" + "─" * 60)
        print("  DRY RUN — Skipping Supabase insert")
        print("─" * 60)
    else:
        print("\n" + "─" * 60)
        print("  PHASE 6 — Supabase Insert")
        print("─" * 60)
        if supabase_records:
            leads_inserted = insert_to_supabase(supabase_records)
        else:
            print("  No valid leads to insert after filtering.")

    # ── Summary ──
    summary = {
        "videos_discovered": len(videos),
        "videos_processed": videos_processed,
        "comments_scanned": total_comments_scanned,
        "leads_after_dedup": after_dedup,
        "leads_after_validation": len(supabase_records),
        "leads_inserted": leads_inserted,
    }

    print("\n" + "=" * 60)
    print("  PIPELINE COMPLETE — Summary")
    print("=" * 60)
    print(f"  Videos discovered        : {summary['videos_discovered']}")
    print(f"  Videos processed         : {summary['videos_processed']}")
    print(f"  Comments scanned         : {summary['comments_scanned']}")
    print(f"  Leads after dedup        : {summary['leads_after_dedup']}")
    print(f"  Leads after validation   : {summary['leads_after_validation']}")
    print(f"  Leads inserted to DB     : {summary['leads_inserted']}")
    print("=" * 60)

    # Category breakdown
    if all_leads:
        cat_counts: dict[str, int] = {}
        for lead in all_leads:
            for cat in lead.get("categories", []):
                cat_counts[cat] = cat_counts.get(cat, 0) + 1

        print("\n  Breakdown by pain-point category:")
        for cat, count in sorted(cat_counts.items(), key=lambda x: -x[1]):
            print(f"    {cat:25s}  {count:>5} leads")

    return summary


# ────────────────────────────────────────────────────────────────────
# CLI
# ────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="YouTube Medical Pain-Point Scraper → Supabase pipeline"
    )
    parser.add_argument(
        "--max-comments",
        type=int,
        default=MAX_COMMENTS_PER_VIDEO,
        help=f"Max comments to fetch per video (default: {MAX_COMMENTS_PER_VIDEO})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run the pipeline but skip Supabase insert (saves to leads_preview.json)",
    )
    parser.add_argument(
        "--skip-channels",
        action="store_true",
        help="Skip channel-based video discovery",
    )
    parser.add_argument(
        "--skip-search",
        action="store_true",
        help="Skip search-based video discovery",
    )
    args = parser.parse_args()

    run_pipeline(
        max_comments=args.max_comments,
        dry_run=args.dry_run,
        skip_channels=args.skip_channels,
        skip_search=args.skip_search,
    )


if __name__ == "__main__":
    main()
