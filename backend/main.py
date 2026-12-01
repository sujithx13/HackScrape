from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

app = FastAPI()

SAMPLE_EVENTS = [
    {
        "id": 1,
        "title": "Campus Build Day",
        "category": "Hackathon",
        "city": "Coimbatore",
        "mode": "In person",
    },
    {
        "id": 2,
        "title": "Web Development Basics",
        "category": "Workshop",
        "city": "Chennai",
        "mode": "In person",
    },
    {
        "id": 3,
        "title": "Weekend Coding Challenge",
        "category": "Coding contest",
        "city": "",
        "mode": "Online",
    },
]


@app.get("/api/events")
def events():
    return SAMPLE_EVENTS


dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=dist, html=True, check_dir=False))
