import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup

# -- Settings --
START_URL = "https://books.toscrape.com/"
MAX_PAGES = 5
DELAY_SECONDS = 1 # Be polite to the server
HISTORY_FILE = Path(__file__).parent / "price_history.csv"
HEADERS = {"User-Agent": "PriceTrackerLearningProject/1.0 (personal use)"}

RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}


def allowed_by_robots(url):
    """Check the site's robots.txt to see whether we're allowed to scrape"""
    robots = RobotFileParser(urljoin(url, "/robots.txt"))
    try:
        robots.read()
    except Exception:
        return True # no readable robots.txt -> no stated rules
    return robots.can_fetch(HEADERS["User-Agent"], url)


def fetch(session, url):
    """Download a page and return it parsed as BeautifulSoup"""
    resp = session.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    # .content (raw bytes) lets BeautifulSoup detect the encoding, so "£" comes through correctly
    return BeautifulSoup(resp.content, "html.parser")


def parse_books(soup, page_url):
    """Pull the details of every book on one listing page."""
    books = []
    for card in soup.select("article.product_pod"):
        link = card.select_one("h3 a")
        price_text = card.select_one("p.price_color").get_text(strip=True)
        rating_classes = card.select_one("p.star-rating")["class"]
        stock_text = card.select_one("p.availability").get_text(strip=True)

        books.append({
            "title": link["title"],
            "price": float(price_text.replace("£", "").replace("Â", "")),
            "rating": next((RATING_WORDS[c] for c in rating_classes if c in RATING_WORDS), None),
            "in_stock": "In stock" in stock_text,
            "url": urljoin(page_url, link["href"]),
        })
    return books


def next_page_url(soup, page_url):
    """Return the URL of the next page, or None if this is the last one."""
    next_link = soup.select_one("li.next a")
    return urljoin(page_url, next_link["href"]) if next_link else None


def scrape():
    all_books = []
    url = START_URL
    pages = 0
    with requests.Session() as session: # resuses on connection for every page
        while url and pages < MAX_PAGES:
            soup = fetch(session, url)
            books = parse_books(soup, url)
            all_books.extend(books)
            pages += 1
            print(f"Page {pages}: {len(books)} books")

            url = next_page_url(soup, url)
            if url:
                time.sleep(DELAY_SECONDS)
    return all_books


def save_snapshot(books):
    """Append this run's results to the history file, stamped with the time."""
    df = pd.DataFrame(books)
    df.insert(0, "scraped_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    df.to_csv(HISTORY_FILE, mode="a", header=not HISTORY_FILE.exists(), index=False)
    print(f"Saved {len(df)} rows to {HISTORY_FILE.name}")


def report_price_changes():
    """Compare the latest run with the previous one and list any price changes."""
    history = pd.read_csv(HISTORY_FILE)
    runs = sorted(history["scraped_at"].unique())
    if len(runs) < 2:
        print("Only one run so far. Run it again later to compare prices.")
        return


    previous = history[history["scraped_at"] == runs[-2]][["url", "title", "price"]]
    latest = history[history["scraped_at"] == runs[-1]][["url", "price"]]

    merged = previous.merge(latest, on="url", suffixes=("_before", "_now"))
    merged["change"] = merged["price_now"] - merged["price_before"]
    changed = merged[merged["change"] != 0].sort_values("change")

    if changed.empty:
        print("No price changes since the last run.")
        return

    print(f"\n{len(changed)} price change(s) since {runs[-2]}:")
    for _, row in changed.iterrows():
        arrow = "DROP" if row["change"] < 0 else "rise"
        print(f"  [{arrow}] {row['title'][:50]:<50} "
              f"£{row['price_before']:.2f} -> £{row['price_now']:.2f}")


def main():
    if not allowed_by_robots(START_URL):
        print("robots.txt asks scrapers not to visit this page. Stopping.")
        return
    try:
        books = scrape()
    except requests.RequestException as e:
        print(f"Network problem: {e}")
        return
    if not books:
        print("No books found. Has the site's layout changed?")
        return

    cheapest = min(books, key=lambda b: b["price"])
    print(f"\nScraped {len(books)} books. Cheapest: {cheapest['title']} (£{cheapest['price']:.2f})")
    save_snapshot(books)
    report_price_changes()


if __name__ == "__main__":
    main()