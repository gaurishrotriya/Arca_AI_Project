import json
import time
import os
import re
from playwright.sync_api import sync_playwright
from supabase import create_client, Client
from lead_analyzer import analyze_lead

# Config
URLS = [
    "https://lifeasamedico.quora.com/Are-all-surgical-departments-in-medical-colleges-of-India-toxic-with-poor-work-culture-Which-medical-college-in-India-h",
    "https://rajubabu1.quora.com/Why-are-doctors-leaving-India",
    "https://www.quora.com/When-doctors-say-a-good-part-of-their-day-goes-in-documentation-and-paperwork-what-kind-of-documentation-are-they-referring-to"
]
SESSION_FILE = "quora_auth.json"
RAW_OUTPUT_FILE = "quora_raw_data.json"
LEADS_JSON_FILE = "quora_leads_upload.json"
SUPABASE_URL = "https://ndhovarcyqckyivpulgh.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im5kaG92YXJjeXFja3lpdnB1bGdoIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc3NzUyMzEyNCwiZXhwIjoyMDkzMDk5MTI0fQ.8cG2bjZaQ0_V3Bh4_KauvHNPD1Wio6HElWuQ7_31axM"
TABLE_NAME = "leads2"


def scroll_to_bottom(page):
    """Robust dynamic scrolling until no more content loads."""
    print("⏬ Loading all answers...")
    last_height = page.evaluate("document.body.scrollHeight")
    scroll_count = 0
    max_scrolls = 20

    while scroll_count < max_scrolls:
        page.mouse.wheel(0, 2000)
        time.sleep(2)

        new_height = page.evaluate("document.body.scrollHeight")
        if new_height == last_height:
            time.sleep(3)
            page.mouse.wheel(0, 500)
            if page.evaluate("document.body.scrollHeight") == last_height:
                break
        last_height = new_height
        scroll_count += 1
        print(f"   Scroll {scroll_count} completed...")


def expand_answers(page):
    """Clicks all 'More' buttons to expand answer text."""
    print("🔍 Expanding collapsed answers...")
    try:
        more_buttons = page.locator(".puppeteer_test_read_more_button, .qu-color--blue.qu-cursor--pointer:has-text('(more)')")
        count = more_buttons.count()
        print(f"   Found {count} 'More' buttons.")
        for i in range(count):
            try:
                more_buttons.nth(i).click(timeout=2000)
                time.sleep(0.5)
            except:
                pass
    except Exception as e:
        print(f"   Note: Expansion error: {e}")


def scrape_url(context, url):
    page = context.new_page()
    print(f"\n🌐 Navigating to: {url}")

    page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined
        });
    """)

    try:
        page.goto(url, wait_until="networkidle", timeout=60000)
    except Exception as e:
        print(f"⚠️ Navigation warning (networkidle): {e}")
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass

    time.sleep(5)

    print("📌 Extracting title...")
    title = "Unknown Question"
    title_selectors = [
        "h1",
        ".puppeteer_test_question_title",
        "div.q-text.qu-fontSize--h1",
        "a.puppeteer_test_link span",
        ".qu-dynamicFontSize--large.qu-fontWeight--bold"
    ]

    for selector in title_selectors:
        try:
            locator = page.locator(selector).first
            if locator.is_visible(timeout=2000):
                text = locator.inner_text().strip()
                if text and len(text) > 5:
                    title = text
                    break
        except:
            continue

    print(f"   Found Title: {title[:50]}...")

    scroll_to_bottom(page)
    expand_answers(page)

    print("📊 Extracting structured data using puppeteer_test selectors...")
    results = page.evaluate("""
    () => {
        const answers = [];
        let containers = Array.from(document.querySelectorAll('.q-card, .qu-borderAll, .q-box.qu-pt--medium'));

        if (containers.length < 3) {
            containers = Array.from(document.querySelectorAll('div[class*="qu-display--block"][class*="qu-tapHighlight--none"]'));
        }

        containers.forEach(container => {
            const textNodes = Array.from(container.querySelectorAll('.q-text.qu-display--block, .q-box.qu-userSelect--text'));
            if (textNodes.length === 0) return;

            const textEl = textNodes.reduce((a, b) => a.innerText.length > b.innerText.length ? a : b);
            const text = textEl.innerText.trim();
            if (text.length < 100) return;

            const profileLinks = Array.from(container.querySelectorAll('a[href*="/profile/"]'));
            const authorProfileEl = profileLinks.find(link => link.matches('a.puppeteer_test_link[href*="/profile/"]')) || profileLinks[0] || null;
            function normalizeCandidate(text) {
                return (text || "").replace(/\s+/g, ' ').trim();
            }
            function isLikelyName(text) {
                if (!text) return false;
                const cleaned = normalizeCandidate(text);
                if (!cleaned || cleaned.length > 60 || cleaned.length < 2) return false;
                const badTokens = /\b(Related|Upvote|Comment|Answer|More|View|See|Explore|Recommended|Sponsored|Question|Discussion|Profile|Follow|Share|Report)\b/i;
                if (badTokens.test(cleaned)) return false;
                if (/[?!.]/.test(cleaned)) return false;
                if (/\b(why|what|how|are|does|do|when|where|who|which|medical|surgical|department|college|question|answer|discussion|patient|paperwork|documentation|topic|story|post)\b/i.test(cleaned)) {
                    const words = cleaned.split(' ');
                    if (words.length > 3) return false;
                }
                const words = cleaned.split(' ');
                if (words.length > 5) return false;
                if (words.some(w => w.length > 25)) return false;
                return true;
            }
            function scoreCandidate(text) {
                const candidate = normalizeCandidate(text);
                if (!candidate) return -Infinity;
                let score = 0;
                if (!isLikelyName(candidate)) score -= 1000;
                const words = candidate.split(' ');
                score += 50 - (words.length * 5) - candidate.length / 10;
                if (/^[A-Z][a-z]/.test(words[0])) score += 5;
                if (/^[A-Za-z0-9 ]+$/.test(candidate)) score += 2;
                if (/\d/.test(candidate)) score -= 1;
                return score;
            }
            let authorName = "";
            let bestScore = -Infinity;
            for (const link of profileLinks) {
                const candidate = normalizeCandidate(link.innerText);
                const sc = scoreCandidate(candidate);
                if (sc > bestScore) {
                    bestScore = sc;
                    authorName = candidate;
                }
            }
            if (!authorName && authorProfileEl) {
                authorName = normalizeCandidate(authorProfileEl.innerText);
            }
            if (!authorName) {
                const altEls = Array.from(container.querySelectorAll('.qu-fontWeight--bold, .q-text.qu-display--inline, .q-text.qu-display--inline-block'));
                for (const el of altEls) {
                    const candidate = normalizeCandidate(el.innerText);
                    const sc = scoreCandidate(candidate);
                    if (sc > bestScore) {
                        bestScore = sc;
                        authorName = candidate;
                    }
                }
            }
            if (!authorName) {
                authorName = "Unknown Author";
            }
            const upvoteEl = container.querySelector('.puppeteer_test_votable_upvote_button .qu-ml--tiny, button[aria-label*="Upvote"]');
            const commentEl = container.querySelector('button[aria-label*="Comment"]');
            const timeEl = container.querySelector('.answer_timestamp, .post_timestamp, a[href*="/answer/"]');

            answers.push({
                author_name: authorName,
                author_profile_url: authorProfileEl ? authorProfileEl.href : "",
                author_credentials: "",
                answer_text: text,
                upvotes: upvoteEl ? upvoteEl.innerText.replace(/[^0-9.]/g, '') : "0",
                timestamp: timeEl ? timeEl.innerText.trim() : "",
                comments_count: commentEl ? commentEl.innerText.replace(/[^0-9.]/g, '') : "0"
            });
        });

        return answers;
    }
    """)

    unique_answers = []
    seen_texts = set()
    for ans in results:
        clean_text = ans['answer_text'].replace("(more)", "").strip()
        text_id = clean_text[:200]
        if text_id not in seen_texts:
            seen_texts.add(text_id)
            ans['answer_text'] = clean_text
            unique_answers.append(ans)

    print(f"   Found {len(unique_answers)} unique answers.")
    page.close()
    return {
        "url": url,
        "question": title,
        "answers": unique_answers,
        "scraped_at": time.ctime()
    }


def save_leads_json(leads, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(leads, f, indent=2, ensure_ascii=False)
    print(f"✅ Lead JSON saved to {path}")


def push_leads_to_supabase_from_file(path):
    if SUPABASE_KEY.startswith("<"):
        raise ValueError("Please set SUPABASE_KEY in final_edit.py before pushing to Supabase.")

    try:
        supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    except Exception as e:
        raise RuntimeError(f"Supabase client initialization failed: {e}")

    with open(path, "r", encoding="utf-8") as f:
        leads = json.load(f)

    if not leads:
        print("⚠️ No leads found in JSON file.")
        return None

    print(f"📤 Uploading {len(leads)} leads from {path} to Supabase table '{TABLE_NAME}'...")
    result = supabase.table(TABLE_NAME).insert(leads).execute()
    inserted = getattr(result, 'data', None)
    print(f"✅ Upload complete. Inserted {len(leads)} leads.")
    return inserted


def main():
    if not os.path.exists(SESSION_FILE):
        print(f"❌ Session file {SESSION_FILE} not found. Please run quora_login_helper.py first.")
        return

    all_data = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(
            storage_state=SESSION_FILE,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )

        for url in URLS:
            try:
                data = scrape_url(context, url)
                all_data.append(data)
            except Exception as e:
                print(f"❌ Error scraping {url}: {e}")

        browser.close()

    with open(RAW_OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_data, f, indent=2, ensure_ascii=False)

    all_leads = []
    for entry in all_data:
        for answer in entry['answers']:
            lead = analyze_lead(entry['url'], entry['question'], answer)
            if lead:
                lead.pop('_metadata', None)
                lead.pop('created_at', None)
                lead['user_id'] = answer.get('author_name', '').strip()[:100]
                lead['pain_point'] = answer['answer_text']
                lead['email'] = None
                lead['phone'] = None
                lead['source'] = "Quora"
                lead['processed'] = False
                all_leads.append(lead)

    print(f"✅ Extracted {len(all_leads)} leads from scraped Quora answers.")
    save_leads_json(all_leads, LEADS_JSON_FILE)
    push_leads_to_supabase_from_file(LEADS_JSON_FILE)


if __name__ == "__main__":
    main()
