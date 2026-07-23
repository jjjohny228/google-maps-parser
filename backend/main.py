"""Standalone CLI for the Google Maps scraper (unchanged behaviour).

The platform (Django + Celery) imports `scraper.scrape_places` directly; this CLI is kept
for quick local runs and backward compatibility with the original `python main.py -s ...`.
"""

import argparse

from scraper import save_places_to_csv, scrape_places


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-s", "--search", type=str, help="Search query for Google Maps")
    parser.add_argument("-t", "--total", type=int, help="Total number of results to scrape")
    parser.add_argument(
        "-o", "--output", type=str, default="result.csv", help="Output CSV file path"
    )
    parser.add_argument(
        "--append", action="store_true", help="Append results instead of overwriting"
    )
    args = parser.parse_args()
    search_for = args.search or "turkish stores in toronto Canada"
    total = args.total or 1
    places = scrape_places(search_for, total)
    save_places_to_csv(places, args.output, append=args.append)


if __name__ == "__main__":
    main()
