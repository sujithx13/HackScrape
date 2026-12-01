import asyncio

from .db import db, init_db
from .jobs import run_pipeline


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["scrape"])
    parser.parse_args()
    init_db()
    asyncio.run(run_pipeline("initial"))
    with db() as con:
        run = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    print(f"Sync {run['status']}: {run['found']} events, {run['pages']} pages, {run['classified']} AI decisions.")
    if run["errors"] != "[]":
        print(run["errors"])


if __name__ == "__main__":
    main()
