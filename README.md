# Google Maps Scrapper

Python script for scraping data from Google Maps search results with Playwright and exporting it to CSV.

This project can:
- search locations in Google Maps by query
- collect business name, address, website, phone number, rating, review count, and other fields
- save results to CSV
- additionally search for email addresses on the business website
- search for emails not only on the homepage, but also on internal pages such as `contact`, `kontakt`, `impressum`, and `about`
- extract emails both from page text and from `mailto:` links

## Collected Fields

For each location, the script attempts to collect:
- `name`
- `address`
- `website`
- `email`
- `phone_number`
- `reviews_count`
- `reviews_average`
- `store_shopping`
- `in_store_pickup`
- `store_delivery`
- `place_type`
- `opens_at`
- `introduction`

## Requirements

- Python 3.14+

## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install
```

On Windows:

```bash
.venv\Scripts\activate
pip install -r requirements.txt
playwright install
```

## Usage

Example:

```bash
python main.py -s "restaurants in Berlin" -t 100 -o berlin_restaurants.csv
```

Append to an existing CSV:

```bash
python main.py -s "cafes in Hamburg" -t 50 -o germany_leads.csv --append
```

Arguments:
- `-s`, `--search` — search query for Google Maps
- `-t`, `--total` — number of results to try to collect
- `-o`, `--output` — output CSV path
- `--append` — append rows to an existing file
