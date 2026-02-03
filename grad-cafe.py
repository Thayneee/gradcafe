import time
import json
import requests
from bs4 import BeautifulSoup
from pathlib import Path

SEARCH_URL = "https://www.thegradcafe.com/survey/?degree=PhD&sort=recent"

WATCH_PROGRAM_KEYWORDS = [
    "physics",
    "math",
]

WATCH_DECISIONS = {"Accepted", "Rejected", "Waitlisted", "Interview"}

POLL_INTERVAL = 15 * 60  # 15 minutes

STATE_FILE = Path("gradcafe_seen.json")

DISCORD_WEBHOOK = "INSERT_YOUR_DISCORD_WEBHOOK_URL_HERE"



# Load/save seen IDs
def load_seen_ids():
    """
    Load the set of entry IDs we've already notified on.

    Supports:
    - New format: list of ids
    - Old format: dict or list -> takes keys/values as ids
    """
    if not STATE_FILE.exists():
        return set()

    try:
        data = json.loads(STATE_FILE.read_text())

        if isinstance(data, list):
            return set(str(x) for x in data)

        if isinstance(data, dict):
            return set(str(k) for k in data.keys())

        return set()

    except Exception:
        return set()


def save_seen_ids(ids):
    """Save the set of seen ids as a JSON list."""
    STATE_FILE.write_text(json.dumps(list(ids), indent=2))


def matches_program(program_text: str) -> bool:
    text = program_text.lower()
    if "phd" not in text:
        return False
    return any(keyword in text for keyword in WATCH_PROGRAM_KEYWORDS)

def fetch_results():
    """Fetch the GradCafe survey page and parse entries into a list of dicts."""
    resp = requests.get(
        SEARCH_URL,
        headers={"User-Agent": "Mozilla/5.0 (GradCafe watcher script)"},
        timeout=20,
    )
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    results = []

    table = soup.find("table")
    if not table:
        return results

    rows = table.find_all("tr")

    for row in rows[1:]:  # skip header
        cols = row.find_all("td")
        if len(cols) < 4:
            continue

        school = cols[0].get_text(strip=True)
        program = cols[1].get_text(strip=True)
        added_on = cols[2].get_text(strip=True)
        decision_text = cols[3].get_text(" ", strip=True)

        if not matches_program(program):
            continue

        decision = None
        dt_lower = decision_text.lower()
        if "accepted" in dt_lower:
            decision = "Accepted"
        elif "rejected" in dt_lower:
            decision = "Rejected"
        elif "wait listed" in dt_lower or "waitlisted" in dt_lower:
            decision = "Waitlisted"
        elif "interview" in dt_lower:
            decision = "Interview"

        if WATCH_DECISIONS and decision not in WATCH_DECISIONS:
            continue

        # Build a visible summary for notifications
        raw = " | ".join(
            [school, program, added_on, decision_text]
        )

        # --- UNIQUE ID LOGIC ---
        # Kept running into bug where it couldn't repeat exact same entries, so now find the unique ID of the post on the website
        # Try to use ANY link (href) in the row as the ID
        entry_id = None
        link = row.find("a", href=True)
        if link:
            entry_id = link["href"].strip()

        # Fallback if no href at all
        if not entry_id:
            entry_id = raw

        results.append(
            {
                "id": entry_id,
                "school": school,
                "program": program,
                "added_on": added_on,
                "decision": decision,
                "raw": raw,
            }
        )

    return results

def filter_new_interesting_results(results, seen_ids):
    """
    Return only entries whose 'id' we haven't seen before,
    and add those ids to seen_ids.
    """
    new_hits = []

    for r in results:
        entry_id = r["id"]

        # If ID already seen, skip
        if entry_id in seen_ids:
            continue

        # Otherwise it is new
        seen_ids.add(entry_id)
        new_hits.append(r)

    return new_hits

# Discord Notification
def notify(results):
    if not results:
        return

    if not DISCORD_WEBHOOK or DISCORD_WEBHOOK.startswith("PASTE_"):
        print("Webhook not set, printing instead:\n")
        print("====== NEW GRADCAFE HITS ======")
        for r in results:
            print(r)
        print("===============================\n")
        return

    content = "**New GradCafe Results Detected!**\n\n"

    for r in results:
        content += (
            f"**School:** {r['school']}\n"
            f"**Program:** {r['program']}\n"
            f"**Date:** {r['added_on']}\n"
            f"**Decision:** {r['decision']}\n"
            f"```{r['raw']}```\n"
            f"-----------------------------\n"
        )

    payload = {"content": content[:1900]}  # stay under Discord limit

    resp = requests.post(DISCORD_WEBHOOK, json=payload, timeout=10)
    if resp.status_code not in (200, 204):
        print(f"Discord webhook error: {resp.status_code} {resp.text}")
    else:
        print("\nSent Discord notification!\n")

def main_loop():
    seen_ids = load_seen_ids()
    print(f"Loaded {len(seen_ids)} previously seen entries.")

    while True:
        try:
            print("Checking GradCafe...")
            results = fetch_results()
            new_hits = filter_new_interesting_results(results, seen_ids)

            if new_hits:
                notify(new_hits)
                save_seen_ids(seen_ids)
            else:
                print("No new relevant results.")

        except Exception as e:
            print(f"Error: {e}")

        print(f"Sleeping for {POLL_INTERVAL} seconds...\n")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main_loop()
