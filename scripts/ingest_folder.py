"""Upload every .txt / .md file of a folder through the running API.

Usage:
    uv run python scripts/ingest_folder.py                      # uses ./inbox
    uv run python scripts/ingest_folder.py example_documents    # any other folder
    uv run python scripts/ingest_folder.py inbox --api http://localhost:8000

It talks to the API (POST /documents/upload) instead of touching SQLite/Qdrant
directly, so the normal pipeline runs and the embedded Qdrant is never opened twice.
Files whose name is already indexed are skipped, so you can run it again safely.
"""

import argparse
import sys
from pathlib import Path

import httpx

SUPPORTED_EXTENSIONS = {".txt", ".md"}
UPLOAD_TIMEOUT_SECONDS = 180  # embedding a big file can take a while


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", default="inbox", type=Path)
    parser.add_argument("--api", default="http://localhost:8000")
    args = parser.parse_args()

    if not args.folder.is_dir():
        print(f"Folder not found: {args.folder}")
        return 1

    files = sorted(p for p in args.folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)
    if not files:
        print(f"No .txt or .md files in {args.folder}")
        return 0

    failures = 0
    with httpx.Client(base_url=args.api, timeout=UPLOAD_TIMEOUT_SECONDS) as client:
        try:
            existing = {doc["filename"] for doc in client.get("/documents").json() if doc["status"] == "indexed"}
        except httpx.HTTPError as exc:
            print(f"Cannot reach the API at {args.api}: {exc}")
            return 1

        for path in files:
            if path.name in existing:
                print(f"skip    {path.name} (already indexed)")
                continue
            try:
                response = client.post("/documents/upload", files={"file": (path.name, path.read_bytes())})
            except httpx.HTTPError as exc:
                print(f"FAILED  {path.name}: {exc}")
                failures += 1
                continue
            if response.status_code == 201:
                print(f"indexed {path.name} ({response.json()['chunks_indexed']} chunks)")
            else:
                print(f"FAILED  {path.name}: {response.status_code} {response.text}")
                failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
