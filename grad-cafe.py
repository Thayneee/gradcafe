import time
import json
import requests
from bs4 import BeautifulSoup
from pathlib import Path
from collections import defaultdict

# Broad search; we'll filter by program in code
SEARCH_URL = "https://www.thegradcafe.com/survey/?degree=PhD&sort=recent"

# Programs we care about (substring match, case-insensitive)
WATCH_PROGRAM_KEYWORDS = [
    "physics",
    "math",        # catches "Mathematics", "Math", "Applied Math", etc.
]

# Only alert on these key decisions (set to None to see everything)
WATCH_DECISIONS = {"Accepted", "Rejected", "Waitlisted", "Interview"}

# How often to check (in seconds)
POLL_INTERVAL = 15 * 60  # 15 minutes

# Where we remember what we've seen
STATE_FILE = Path("gradcafe_seen.json")

# Discord webhook URL (paste yours here)
DISCORD_WEBHOOK = ""



def load_seen_counts():
    if not STATE_FILE.exists():
        return {}
    try:
        data = json.loads(STATE_FILE.read_text())
        if isinstance(data, dict):
            return {raw: 1 for raw in data}
        elif isinstance(data, dict):
            return {str(k): int(v) for k, v in data.items()}
        else:
            return {}
    except Exception:
        return {}

def save_seen_counts(counts: dict):
    STATE_FILE.write_text(json.dumps(counts, indent=2))


def matches_program(program_text: str) -> bool:
    """Return True if the program looks like one we care about (Physics/Math PhD)."""
    text = program_text.lower()
    # Must be PhD
    if "phd" not in text:
        return False

    # Must contain at least one of our keywords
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

    # Skip header row if present
    for row in rows[1:]:
        cols = row.find_all("td")
        if len(cols) < 4:
            continue

        school = cols[0].get_text(strip=True)
        program = cols[1].get_text(strip=True)
        added_on = cols[2].get_text(strip=True)
        decision_text = cols[3].get_text(" ", strip=True)

        # Ignore programs we don't care about
        if not matches_program(program):
            continue

        # Rough decision detection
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

        raw = " | ".join(
            [
                school,
                program,
                added_on,
                decision_text,
            ]
        )

        entry_id = raw  # crude but unique enough for our purposes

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


def filter_new_interesting_results(results, seen_counts):
    """Return new interesting results and update seen_counts."""
    new_hits = []
    current_seen = defaultdict(int)

    for r in results:
        raw = r["raw"]
        current_seen[raw] += 1

        prev_total = seen_counts.get(raw, 0)
        this_occurence_index = current_seen[raw]

        if this_occurence_index <= prev_total:
            continue

        if WATCH_DECISIONS and r["decision"] not in WATCH_DECISIONS:
            continue

        new_hits.append(r)

    for raw, count_in_this_run in current_seen.items():
        prev_total = seen_counts.get(raw, 0)
        seen_counts[raw] = max(prev_total, count_in_this_run)

    return new_hits


def notify(results):
    """Send a single Discord message with all new hits."""
    if not DISCORD_WEBHOOK or DISCORD_WEBHOOK.startswith("PASTE_YOUR_"):
        print("DISCORD_WEBHOOK not set; printing to console instead.\n")
        print("\n====== NEW GRADCAFE HITS ======")
        for r in results:
            print(f"School:   {r['school']}")
            print(f"Program:  {r['program']}")
            print(f"Date:     {r['added_on']}")
            print(f"Decision: {r['decision']}")
            print(f"Raw:      {r['raw']}")
            print("-----------------------------")
        print("================================\n")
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

    payload = {"content": content[:1900]}  # Discord limit is 2000 chars; stay safe
    resp = requests.post(DISCORD_WEBHOOK, json=payload, timeout=10)
    if resp.status_code != 204 and resp.status_code != 200:
        print(f"Discord webhook error: {resp.status_code} {resp.text}")
    else:
        print("\nSent Discord notification!\n")


def main_loop():
    seen_counts = load_seen_counts()
    print(f"Loaded {len(seen_counts)} unique raw entries from previous runs.")

    while True:
        try:
            print("Checking GradCafe...")
            results = fetch_results()
            new_hits = filter_new_interesting_results(results, seen_counts)

            if new_hits:
                notify(new_hits)
                save_seen_counts(seen_counts)
            else:
                print("No new relevant results.")

        except Exception as e:
            print(f"Error during check: {e}")

        print(f"Sleeping for {POLL_INTERVAL} seconds...\n")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main_loop()
