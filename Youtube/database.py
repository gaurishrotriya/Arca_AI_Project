"""
Supabase Database Module
========================
Handles all interaction with the Supabase PostgreSQL database via the
PostgREST REST API.  No heavy SDK needed — just httpx.

Table schema (public.leads):
    id          – auto
    user_id     – string  (YouTube author name / channel ID)
    pain_point  – text    (extracted insight from comment)
    email       – nullable
    phone       – nullable
    source      – string  (YouTube video URL)
    created_at  – auto
    processed   – default false
"""

import os
import sys
import hashlib

import httpx
from dotenv import load_dotenv

from config import SUPABASE_BATCH_SIZE
from utils import retry

# ────────────────────────────────────────────────────────────────────
# Initialisation
# ────────────────────────────────────────────────────────────────────
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://ndhovarcyqckyivpulgh.supabase.co").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im5kaG92YXJjeXFja3lpdnB1bGdoIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc3NzUyMzEyNCwiZXhwIjoyMDkzMDk5MTI0fQ.8cG2bjZaQ0_V3Bh4_KauvHNPD1Wio6HElWuQ7_31axM")
SUPABASE_TABLE = os.getenv("SUPABASE_TABLE", "leads2")

TABLE_NAME = SUPABASE_TABLE


def _validate_credentials():
    """Exit early if credentials are missing."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("ERROR: SUPABASE_URL and SUPABASE_KEY must be set in your .env file.")
        print("       Copy .env.example → .env and fill in the values.")
        sys.exit(1)


def _headers() -> dict:
    """Return the headers required by the Supabase PostgREST API."""
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


# ────────────────────────────────────────────────────────────────────
# Deduplication
# ────────────────────────────────────────────────────────────────────
def _dedup_key(lead: dict) -> str:
    """
    Generate a deterministic dedup key from (user_id + pain_point + source).
    Returns a hex digest.
    """
    raw = f"{lead.get('user_id', '')}|{lead.get('pain_point', '')}|{lead.get('source', '')}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def deduplicate_leads(leads: list[dict]) -> list[dict]:
    """Remove duplicate leads based on (user_id, pain_point, source) hash."""
    seen: set[str] = set()
    unique: list[dict] = []
    for lead in leads:
        key = _dedup_key(lead)
        if key not in seen:
            seen.add(key)
            unique.append(lead)
    return unique


# ────────────────────────────────────────────────────────────────────
# Fetch existing leads (for cross-run deduplication)
# ────────────────────────────────────────────────────────────────────
def fetch_existing_keys(client: httpx.Client) -> set[str]:
    """
    Pull user_id + source pairs from Supabase so we can skip already-stored
    leads.  This is a lightweight check — not perfect (pain_point text could
    differ) but avoids most duplicates across runs.
    """
    keys: set[str] = set()
    try:
        endpoint = f"{SUPABASE_URL}/rest/v1/{TABLE_NAME}?select=user_id,pain_point,source"
        resp = client.get(endpoint, headers=_headers(), timeout=30.0)
        if resp.status_code == 200:
            for row in resp.json():
                raw = f"{row.get('user_id', '')}|{row.get('pain_point', '')}|{row.get('source', '')}"
                keys.add(hashlib.sha256(raw.encode("utf-8")).hexdigest())
            print(f"  Fetched {len(keys)} existing lead signatures for dedup")
        else:
            print(f"  [WARN] Could not fetch existing leads (HTTP {resp.status_code})")
    except Exception as exc:
        print(f"  [WARN] Dedup pre-check failed: {exc}")
    return keys


# ────────────────────────────────────────────────────────────────────
# Insert
# ────────────────────────────────────────────────────────────────────
@retry(max_attempts=3, base_delay=2.0)
def _insert_batch(client: httpx.Client, batch: list[dict]) -> int:
    """Insert a single batch into Supabase. Returns number of rows inserted."""
    endpoint = f"{SUPABASE_URL}/rest/v1/{TABLE_NAME}"

    # Use upsert-style header to avoid duplicate key errors
    headers = _headers()
    headers["Prefer"] = "return=representation,resolution=ignore-duplicates"

    resp = client.post(endpoint, headers=headers, json=batch, timeout=30.0)
    resp.raise_for_status()

    inserted = resp.json()
    return len(inserted) if isinstance(inserted, list) else len(batch)


def insert_to_supabase(leads: list[dict]) -> int:
    """
    Insert leads into the Supabase `leads` table.

    Each lead dict must have:
        user_id, pain_point, source
    Optional: email, phone, processed

    Returns total number of rows successfully inserted.
    """
    _validate_credentials()

    if not leads:
        print("  No leads to insert.")
        return 0

    # Format leads for the DB schema
    records = []
    for lead in leads:
        records.append({
            "user_id": lead.get("user_id", "Unknown"),
            "pain_point": lead.get("pain_point", ""),
            "email": lead.get("email", None),
            "phone": lead.get("phone", None),
            "source": lead.get("source", ""),
            "processed": lead.get("processed", False),
        })

    total_inserted = 0

    with httpx.Client(follow_redirects=True) as client:
        # Cross-run dedup: fetch existing signatures
        existing_keys = fetch_existing_keys(client)

        # Filter out leads that already exist in DB
        new_records = []
        for rec in records:
            key = _dedup_key(rec)
            if key not in existing_keys:
                new_records.append(rec)

        if not new_records:
            print("  All leads already exist in Supabase. Nothing new to insert.")
            return 0

        skipped = len(records) - len(new_records)
        if skipped:
            print(f"  Skipped {skipped} duplicate leads (already in DB)")

        print(f"  Inserting {len(new_records)} new leads into Supabase ...")

        for i in range(0, len(new_records), SUPABASE_BATCH_SIZE):
            batch = new_records[i : i + SUPABASE_BATCH_SIZE]
            batch_num = i // SUPABASE_BATCH_SIZE + 1

            try:
                count = _insert_batch(client, batch)
                total_inserted += count
                print(f"    ✓ Batch {batch_num}: inserted {count} rows")
            except Exception as exc:
                print(f"    ✗ Batch {batch_num} failed: {exc}")

    return total_inserted
