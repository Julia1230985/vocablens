"""Seed the dict_entries table from ecdict.csv (full 770k+ words).

Downloads from GitHub Release if not present locally.
Run during deploy: `python seed_dict.py`
"""
import csv
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))

from app import create_app, db
from app.models import DictEntry


ECDICT_PATH = os.environ.get("ECDICT_CSV", "ecdict.csv")
# Set this env var to your GitHub Release download URL
ECDICT_URL = os.environ.get(
    "ECDICT_URL",
    "https://github.com/Julia1230985/vocablens/releases/download/v1.0/ecdict.csv"
)


def download_csv():
    """Download ecdict.csv from GitHub Release if not present."""
    if os.path.exists(ECDICT_PATH):
        return True
    if not ECDICT_URL:
        print("[seed_dict] No ECDICT_URL set and ecdict.csv not found. Skipping.")
        return False
    print(f"[seed_dict] Downloading ecdict.csv from release...")
    try:
        urllib.request.urlretrieve(ECDICT_URL, ECDICT_PATH)
        size_mb = os.path.getsize(ECDICT_PATH) / 1024 / 1024
        print(f"[seed_dict] Downloaded {size_mb:.1f} MB")
        return True
    except Exception as e:
        print(f"[seed_dict] Download failed: {e}")
        return False


def seed():
    if not download_csv():
        return

    # Skip if already seeded
    existing = db.session.query(db.func.count(DictEntry.id)).scalar()
    if existing > 10000:
        print(f"[seed_dict] Already have {existing} entries, skipping.")
        return

    print(f"[seed_dict] Reading {ECDICT_PATH}...")
    batch = []
    count = 0

    with open(ECDICT_PATH, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for row in reader:
            word = (row.get("word") or "").strip()
            if not word:
                continue
            # Skip multi-word phrases and non-letter starts
            if " " in word or not word[0].isalpha():
                continue

            batch.append(DictEntry(
                word=word.lower(),
                phonetic=(row.get("phonetic") or "").strip(),
                definition_en=(row.get("definition") or "").strip(),
                definition_zh=(row.get("translation") or "").strip(),
                tag=(row.get("tag") or "").strip(),
            ))
            count += 1

            if len(batch) >= 5000:
                db.session.bulk_save_objects(batch)
                db.session.commit()
                batch = []
                if count % 50000 == 0:
                    print(f"  ... {count} words imported")

    if batch:
        db.session.bulk_save_objects(batch)
        db.session.commit()

    # Clean up downloaded file to save disk
    if ECDICT_URL and os.path.exists(ECDICT_PATH):
        os.remove(ECDICT_PATH)
        print("[seed_dict] Removed local CSV to save disk.")

    print(f"[seed_dict] Done. Imported {count} words.")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        db.create_all()
        seed()
