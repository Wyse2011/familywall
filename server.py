#!/usr/bin/env python3
"""Family Wall: calendar, chores and stars. Python standard library only.

Stars are stored as whole quarter-stars (1 star = 4) so balances never drift.
Every change to a balance is a row in `ledger`; the balance is the sum.
"""
import base64
import calendar
import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import random
import re
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = {
    "/": ("wall.html", "text/html; charset=utf-8"),
    "/phone": ("phone.html", "text/html; charset=utf-8"),
    "/common.js": ("common.js", "text/javascript; charset=utf-8"),
    "/manifest.json": ("manifest.json", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/font.woff2": ("font.woff2", "font/woff2"),
}
# Wall backgrounds: photos by Glacier National Park (National Park Service), which publishes them in the public domain.
# id on flickr.com/photos/glaciernps: (the weather it suits, how far up to shift it in percent so the best part shows)
SCENES = {
    "25588708640": ("snow", 9), "25891015865": ("snow", 0), "23811413919": ("snow", 0),
    "25258335074": ("wcloud", 0), "25260583383": ("wcloud snow", 6),
    "28994376027": ("wsun", 6), "25889333215": ("wsun", 0), "26247804801": ("wsun", 0),
    "49517740042": ("wnight", 0), "20555427831": ("night", 0), "20914271155": ("night", 0),
    "23476843910": ("sunset", 0), "23144373214": ("sunset", 0),
    "51246628227": ("rain fog", 0), "27989012505": ("rain fog", 0), "27954281836": ("fog", 0),
    "28302738394": ("storm cloud", 0), "27143117834": ("cloud", 0), "30572562382": ("fall", 0),
    "20360478540": ("sun", 0), "48490085781": ("sun", 0), "7698122846": ("sun", 0), "20725470908": ("sun", 0),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, created REAL);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  color TEXT NOT NULL, kid INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS chores(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
  title TEXT NOT NULL, quarters INTEGER NOT NULL, days TEXT NOT NULL DEFAULT '1111111',
  active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS done(chore INTEGER NOT NULL REFERENCES chores(id), day TEXT NOT NULL,
  quarters INTEGER NOT NULL, PRIMARY KEY(chore, day));
CREATE TABLE IF NOT EXISTS ledger(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
  quarters INTEGER NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rewards(id INTEGER PRIMARY KEY, title TEXT NOT NULL,
  quarters INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
  title TEXT NOT NULL, quarters INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending', at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, title TEXT NOT NULL, day TEXT NOT NULL,
  start TEXT, person INTEGER REFERENCES people(id), weekly INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS quests(id INTEGER PRIMARY KEY, title TEXT NOT NULL, quarters INTEGER NOT NULL,
  kind TEXT NOT NULL DEFAULT 'always', team INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS quest_days(day TEXT NOT NULL, quest INTEGER NOT NULL REFERENCES quests(id),
  PRIMARY KEY(day, quest));
CREATE TABLE IF NOT EXISTS quest_log(day TEXT NOT NULL, quest INTEGER NOT NULL REFERENCES quests(id),
  person INTEGER NOT NULL REFERENCES people(id), done INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day, quest, person));
CREATE TABLE IF NOT EXISTS recipes(id INTEGER PRIMARY KEY, title TEXT NOT NULL, icon TEXT, serves INTEGER, minutes INTEGER,
  ingredients TEXT, steps TEXT, link TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS labels(id INTEGER PRIMARY KEY, name TEXT NOT NULL, icon TEXT, color TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS timers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, ends REAL NOT NULL);
CREATE TABLE IF NOT EXISTS shopping(id INTEGER PRIMARY KEY, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
"""
# Columns added after the first release. Only ever add here, so older data keeps working.
COLUMNS = [("people", "topic", "TEXT"), ("events", "finish", "TEXT"), ("events", "who", "TEXT"),
           ("events", "place", "TEXT"), ("events", "notes", "TEXT"), ("people", "pin", "TEXT"),
           ("people", "seen", "TEXT"), ("sessions", "person", "INTEGER"), ("ledger", "by", "INTEGER"),
           ("people", "photo", "TEXT"), ("chores", "kind", "TEXT"), ("chores", "repeat", "TEXT"),
           ("chores", "every", "INTEGER"), ("chores", "start", "TEXT"), ("chores", "slot", "TEXT"),
           ("chores", "icon", "TEXT"), ("chores", "notes", "TEXT"), ("done", "at", "TEXT"), ("people", "pics", "INTEGER"), ("quests", "icon", "TEXT"),
           ("ledger", "kind", "TEXT"), ("done", "shares", "TEXT"), ("events", "labels", "TEXT"), ("events", "countdown", "INTEGER"),
           ("events", "repeat", "TEXT"), ("events", "every", "INTEGER"), ("events", "days", "TEXT"), ("events", "until", "TEXT"),
           ("events", "skips", "TEXT"), ("chores", "alert", "TEXT"), ("chores", "snooze", "TEXT"), ("chores", "alerted", "TEXT")]


def fetch_json(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": "FamilyWall/1.0 (home calendar)", "Content-Type": "application/json"}
    with urlopen(Request(url, data, headers), timeout=15) as res:
        return json.loads(res.read(2000000))


def fetch_raw(url, limit):
    with urlopen(Request(url, headers={"User-Agent": "FamilyWall/1.0 (home calendar)"}), timeout=30) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too large")
    return data


def fetch_scene(photo):
    """Downloads one background, after checking that it's still marked public domain."""
    page = "https://www.flickr.com/photos/glaciernps/%s/" % photo
    info = fetch_json("https://www.flickr.com/services/oembed/?" + urlencode({"format": "json", "maxheight": 2048, "url": page}))
    if str(info.get("license_id")) not in ("8", "9", "10"):
        raise ValueError("photo %s isn't public domain any more" % photo)
    best = info["url"]
    try:  # the page lists bigger sizes than the summary does
        text_ = fetch_raw(page, 4000000).decode("utf-8", "replace").replace("\\/", "/")
        sizes = dict((m[1], "https://" + m[0]) for m in re.findall(
            r"(live\.staticflickr\.com/(?:[0-9]+/){1,2}%s_[0-9a-f]+_([kh])\.jpg)" % photo, text_))
        best = sizes.get("k") or sizes.get("h") or best
    except (OSError, ValueError):
        pass
    if not best.startswith("https://live.staticflickr.com/"):
        raise ValueError("unexpected address for photo " + photo)
    data = fetch_raw(best, 9000000)
    if not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("photo %s didn't arrive as a picture" % photo)
    return data


def app_version():
    digest = hashlib.sha256()
    for name in ["server.py"] + sorted("web/" + p[0] for p in PAGES.values()):
        with open(os.path.join(HERE, name), "rb") as f:
            digest.update(f.read())
    try:
        with open(os.path.join(HERE, "COMMIT")) as f:
            label = f.read().strip()[:7]
    except OSError:
        label = "installed by hand"
    return digest.hexdigest()[:12], label


def find_places(query):
    found = fetch_json("https://geocoding-api.open-meteo.com/v1/search?" +
                       urlencode({"name": query, "count": 6, "language": "en"}))
    return [{"name": ", ".join(x for x in (p.get("name"), p.get("admin1") or p.get("country")) if x),
             "lat": p["latitude"], "lon": p["longitude"]} for p in found.get("results", [])]


def fetch_weather(place):
    spot = {"latitude": place["lat"], "longitude": place["lon"], "timezone": "auto"}
    raw = fetch_json("https://api.open-meteo.com/v1/forecast?" + urlencode(dict(
        spot, temperature_unit="fahrenheit", wind_speed_unit="mph", precipitation_unit="inch", forecast_days=7,
        current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m,is_day",
        hourly="temperature_2m,precipitation_probability,weather_code,is_day,apparent_temperature,wind_speed_10m,"
               "precipitation,snowfall",
        daily="weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,snowfall_sum,"
              "precipitation_probability_max,wind_gusts_10m_max")))
    c, h, d = raw["current"], raw["hourly"], raw["daily"]
    start = next((i for i, t in enumerate(h["time"]) if t >= c["time"][:13]), 0)
    out = {"place": place["name"], "at": c["time"], "alerts": [], "aqi": None,
           "now": {"temp": c["temperature_2m"], "feels": c["apparent_temperature"], "code": c["weather_code"],
                   "wind": c["wind_speed_10m"], "from": c["wind_direction_10m"], "gust": c["wind_gusts_10m"],
                   "day": c["is_day"]},
           "hours": [{"t": h["time"][i], "temp": h["temperature_2m"][i], "rain": h["precipitation_probability"][i],
                      "code": h["weather_code"][i], "day": h["is_day"][i], "feels": h["apparent_temperature"][i],
                      "wind": h["wind_speed_10m"][i], "wet": h["precipitation"][i], "snow": h["snowfall"][i]}
                     for i in range(start, len(h["time"]))],
           "days": [{"on": d["time"][i], "code": d["weather_code"][i], "high": d["temperature_2m_max"][i],
                     "low": d["temperature_2m_min"][i], "sunrise": d["sunrise"][i], "sunset": d["sunset"][i],
                     "snow": d["snowfall_sum"][i], "rain": d["precipitation_probability_max"][i],
                     "gust": d["wind_gusts_10m_max"][i]} for i in range(len(d["time"]))]}
    # Extras: the forecast still shows if either of these is down.
    try:
        air = fetch_json("https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode(dict(spot, current="us_aqi")))
        out["aqi"] = air["current"]["us_aqi"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        alerts = fetch_json("https://api.weather.gov/alerts/active?point=%.4f,%.4f" % (place["lat"], place["lon"]))
        out["alerts"] = [{"event": str(a["properties"]["event"])[:80],
                          "headline": str(a["properties"].get("headline") or "")[:300]}
                         for a in alerts.get("features", [])[:5]]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out


class Bad(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def text(body, key, limit=80):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise Bad("Please fill in the %s." % key)
    return value.strip()[:limit]


def whole(body, key, low, high):
    value = body.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Bad("That %s isn't valid." % key)
    return value


def extra(body, key, limit):
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise Bad("That %s isn't valid." % key)
    return (value or "").strip()[:limit] or None


def clock_of(body, key):
    value = body.get(key) or None
    if value is not None and not (isinstance(value, str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value)):
        raise Bad("That time isn't valid.")
    return value


def people_of(event):
    """Everyone on an event. Events saved by the first release only have `person`."""
    if event["who"] is not None:
        return [int(n) for n in event["who"].split(",") if n]
    return [event["person"]] if event["person"] else []


def share_of(quarters, people):
    """Stars split evenly. What won't divide into quarter stars rounds up, so nobody is shorted."""
    return -(-quarters // people)


def add_months(day, months):
    """The same date some months later. The 31st becomes the last day of a shorter month."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return dt.date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def event_days(ev, first):
    """Every day an event falls on from `first` onward, in order."""
    start, every, repeat = dt.date.fromisoformat(ev["day"]), ev["every"] or 1, ev["repeat"]
    if not repeat:
        if start >= first:
            yield start
        return
    until = dt.date.fromisoformat(ev["until"]) if ev["until"] else dt.date(2200, 1, 1)
    skips, first = set((ev["skips"] or "").split(",")), max(first, start)
    if repeat in ("daily", "weekly"):
        step = every * (7 if repeat == "weekly" else 1)
        base, spots = start, [0]
        if repeat == "weekly" and ev["days"]:
            base = start - dt.timedelta((start.weekday() + 1) % 7)
            spots = [i for i in range(7) if ev["days"][i] == "1"]
        turn = (first - base).days // step
        while base + dt.timedelta(turn * step) <= until:
            for spot in spots:
                day = base + dt.timedelta(turn * step + spot)
                if first <= day <= until and day.isoformat() not in skips:
                    yield day
            turn += 1
        return
    step = every * (12 if repeat == "yearly" else 1)
    turn = max(0, ((first.year - start.year) * 12 + first.month - start.month) // step)
    while True:
        day = add_months(start, turn * step)
        if day > until:
            return
        if day >= first and day.isoformat() not in skips:
            yield day
        turn += 1


def due_on(c, day):
    """Is this routine or chore scheduled for this day?"""
    start = dt.date.fromisoformat(c["start"]) if c["start"] else None
    if start and day < start:
        return False
    if c["repeat"] == "once":
        return day == start
    if c["repeat"] == "monthly":
        months = (day.year - start.year) * 12 + day.month - start.month
        return months % c["every"] == 0 and day.day == min(start.day, calendar.monthrange(day.year, day.month)[1])
    if c["days"][(day.weekday() + 1) % 7] != "1":
        return False
    if not start or c["every"] == 1:
        return True
    sunday = [d - dt.timedelta((d.weekday() + 1) % 7) for d in (start, day)]
    return (sunday[1] - sunday[0]).days // 7 % c["every"] == 0


def latest_due(c, today):
    """The day this counts for right now. A missed chore stays up until its next turn; a missed routine doesn't."""
    if due_on(c, today):
        return today
    if c["kind"] == "routine" or not c["start"]:
        return None
    back = min((today - dt.date.fromisoformat(c["start"])).days, 370)
    return next((d for d in (today - dt.timedelta(n) for n in range(1, back + 1)) if due_on(c, d)), None)


def next_due(c, today):
    if c["repeat"] == "once":
        return c["start"] if c["start"] > today.isoformat() else None
    far = max(0, (dt.date.fromisoformat(c["start"]) - today).days) if c["start"] else 0
    return next((d.isoformat() for d in (today + dt.timedelta(n) for n in range(1, far + 370)) if due_on(c, d)), None)


def day_of(value):
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError
        return dt.date.fromisoformat(value)
    except ValueError:
        raise Bad("That date isn't valid.")


class Store:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.folder = folder
        self.lock = threading.RLock()
        self.db = sqlite3.connect(os.path.join(folder, "familywall.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        for table, column, kind in COLUMNS:
            if column not in {c["name"] for c in self.rows("PRAGMA table_info(%s)" % table)}:
                self.db.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, kind))
        self.db.commit()
        self.version, self.release = app_version()
        self.weather = json.loads(self.get("weather") or "null")
        self.weather_failed = False
        self.scenes = os.path.join(folder, "scenes")
        os.makedirs(self.scenes, exist_ok=True)
        self.wake = threading.Event()
        self.fails = {}
        self.me = None  # the signed-in parent for the request being handled
        self.token = ""
        if self.get("seeded") is None:
            with self.db:
                self.seed()
                self.put("seeded", "1")
        if self.get("labels") is None:
            with self.db:
                for name, icon, color in [("Birthday", "🎂", "#e8623f"), ("Anniversary", "❤️", "#b06fd0"), ("School", "🎒", "#c98a10"),
                                          ("Appointment", "🩺", "#2a8fa8"), ("Sports", "⚽", "#3f9a4f"), ("Trip", "✈️", "#3b78d8")]:
                    self.db.execute("INSERT INTO labels(name,icon,color) VALUES(?,?,?)", (name, icon, color))
                self.put("labels", "1")
        with self.db:  # events used to have only a weekly switch
            self.db.execute("UPDATE events SET repeat='weekly', every=1 WHERE weekly=1 AND repeat IS NULL")
        with self.db:  # label the history from before entries had a kind
            self.db.execute("UPDATE ledger SET kind=CASE WHEN reason LIKE 'Reward: %' THEN 'reward' WHEN by IS NOT NULL THEN 'gift' "
                            "WHEN reason LIKE 'Unchecked: %' THEN 'undo' WHEN reason LIKE 'Quest: %' OR reason LIKE 'Team quest: %' "
                            "THEN 'bonus' WHEN reason IN (SELECT title FROM chores) THEN 'task' ELSE 'gift' END WHERE kind IS NULL")
            self.db.execute("CREATE INDEX IF NOT EXISTS ledger_person ON ledger(person,id)")
        with self.db:  # chores from before routines existed: several days a week makes it a routine
            self.db.execute("UPDATE chores SET kind=CASE WHEN length(replace(days,'0',''))>2 THEN 'routine' ELSE 'chore' END,"
                            "repeat='weekly', every=1, start=? WHERE kind IS NULL", (dt.date.today().isoformat(),))

    # -- small helpers
    def rows(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql, *args):
        row = self.db.execute(sql, args).fetchone()
        return dict(row) if row else None

    def get(self, key):
        row = self.one("SELECT value FROM settings WHERE key=?", key)
        return row["value"] if row else None

    def put(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, value))

    def balance(self, person):
        return self.one("SELECT COALESCE(SUM(quarters),0) n FROM ledger WHERE person=?", person)["n"]

    def log(self, person, quarters, reason, kind):
        """The history only ever grows: undoing something adds a second entry, it never erases the first."""
        self.db.execute("INSERT INTO ledger(person,quarters,reason,at,by,kind) VALUES(?,?,?,?,?,?)",
                        (person, quarters, reason, dt.datetime.now().isoformat(" ", "seconds"),
                         self.me and self.me["id"], kind))

    def kids_in(self, body, least=1):
        who = body.get("people")
        if not isinstance(who, list) or not least <= len(who) <= 30:
            raise Bad("Pick at least two kids." if least > 1 else "Pick who it's for.")
        who = list(dict.fromkeys(self.person(p, kid=True)["id"] for p in who))
        if len(who) < least:
            raise Bad("Pick at least two kids.")
        return who

    def parent(self, pid):
        row = self.person(pid)
        if row["kid"]:
            raise Bad("Only parents sign in.")
        return row

    def person(self, pid, kid=False):
        row = self.one("SELECT * FROM people WHERE id=? AND active=1", pid)
        if not row or (kid and not row["kid"]):
            raise Bad("That person isn't on the list.")
        return row

    def seed(self):
        people = [("Mia", "#0f8f8c", 1), ("Leo", "#d9573f", 1), ("Mom", "#7a5bc7", 0), ("Dad", "#2f6fc4", 0)]
        ids = [self.db.execute("INSERT INTO people(name,color,kid) VALUES(?,?,?)", p).lastrowid for p in people]
        mia, leo, mom, dad = ids
        for person, title, quarters, days in [
            (mia, "Make bed", 1, "1111111"), (mia, "Feed the dog", 2, "1111111"),
            (mia, "Homework", 4, "0111110"), (mia, "Clean bathroom", 8, "0000001"),
            (mia, "Set the table", 2, "1111111"),
            (leo, "Make bed", 1, "1111111"), (leo, "Brush teeth", 1, "1111111"),
            (leo, "Pick up toys", 2, "1111111"), (leo, "Take out trash", 6, "0010100"),
            (leo, "Read 20 minutes", 4, "1111111")]:
            self.db.execute("INSERT INTO chores(person,title,quarters,days) VALUES(?,?,?,?)",
                            (person, title, quarters, days))
        for title, quarters in [("30 minutes of screen time", 12), ("Pick dinner", 20),
                                ("Movie night", 40), ("Trip to the arcade", 100)]:
            self.db.execute("INSERT INTO rewards(title,quarters) VALUES(?,?)", (title, quarters))
        for title, quarters, kind, team in [
            ("Unload the dishwasher", 4, "always", 0), ("Wipe the counters", 2, "always", 0),
            ("Match the socks", 3, "random", 0), ("Vacuum the stairs", 4, "random", 0),
            ("Water the plants", 2, "random", 0), ("Clean the car windows", 6, "random", 0),
            ("Tidy the living room together", 4, "random", 1)]:
            self.db.execute("INSERT INTO quests(title,quarters,kind,team) VALUES(?,?,?,?)", (title, quarters, kind, team))
        for title in ("Milk", "Eggs"):
            self.db.execute("INSERT INTO shopping(title) VALUES(?)", (title,))
        self.log(mia, 47, "Starting balance (sample)", "gift")
        self.log(leo, 26, "Starting balance (sample)", "gift")
        today = dt.date.today()
        for offset, start, title, person, weekly in [
            (0, "17:30", "Piano lesson", mia, 1), (0, None, "Library books due", None, 0),
            (1, "15:15", "Dentist", leo, 0), (2, "18:00", "Dinner with Grandma", None, 0),
            (3, "09:00", "Soccer practice", leo, 1), (4, "13:00", "Birthday party", mia, 0),
            (5, "08:00", "Early meeting", dad, 0), (6, "19:00", "Book club", mom, 0)]:
            self.db.execute("INSERT INTO events(title,day,start,person,weekly) VALUES(?,?,?,?,?)",
                            (title, (today + dt.timedelta(offset)).isoformat(), start, person, weekly))

    # -- reading
    def events_between(self, first, last):
        out = []
        for ev in self.rows("SELECT * FROM events WHERE day<=? AND (repeat IS NOT NULL OR day>=?)",
                            last.isoformat(), first.isoformat()):
            self.ready(ev)
            for day in event_days(ev, first):
                if day > last:
                    break
                out.append(dict(ev, on=day.isoformat()))
        return sorted(out, key=lambda e: (e["on"], e["start"] or "", e["title"]))

    @staticmethod
    def ready(ev):
        ev["people"] = people_of(ev)
        ev["labels"] = [int(n) for n in (ev["labels"] or "").split(",") if n]
        return ev

    def upcoming(self, ev, today):
        """The next day an event falls on. If there isn't one, the last day it did."""
        ahead = next(event_days(ev, today), None)
        if ahead or not ev["repeat"]:
            return ahead or dt.date.fromisoformat(ev["day"])
        day = dt.date.fromisoformat(ev["day"])
        for day in event_days(ev, day):
            pass  # only a series that has ended gets here
        return day

    def countdowns(self, today):
        out = []
        for ev in self.rows("SELECT * FROM events WHERE countdown=1 AND (repeat IS NOT NULL OR day>=?)", today.isoformat()):
            day = next(event_days(ev, today), None)
            if day:
                out.append(dict(self.ready(ev), on=day.isoformat(), left=(day - today).days))
        return sorted(out, key=lambda e: (e["left"], e["start"] or ""))[:8]

    def random_count(self):
        return int(self.get("randomCount") or 2)

    def pick_quests(self, today):
        """Once a day, draw the random quests, avoiding yesterday's when there are enough others."""
        if self.get("questDay") == today:
            return
        with self.db:
            pool = [q["id"] for q in self.rows("SELECT id FROM quests WHERE active=1 AND kind='random'")]
            recent = {q["quest"] for q in self.rows("SELECT quest FROM quest_days WHERE day=?", self.get("questDay") or "")}
            count = min(self.random_count(), len(pool))
            fresh = [q for q in pool if q not in recent]
            random.shuffle(fresh)
            rest = [q for q in pool if q in recent]
            random.shuffle(rest)
            for quest in (fresh + rest)[:count]:
                self.db.execute("INSERT OR IGNORE INTO quest_days VALUES(?,?)", (today, quest))
            self.put("questDay", today)

    def quests_today(self, today):
        self.pick_quests(today)
        quests = self.rows("SELECT id,title,icon,quarters,kind,team FROM quests WHERE active=1 AND (kind='always' OR id IN "
                           "(SELECT quest FROM quest_days WHERE day=?) OR (kind='once' AND id NOT IN "
                           "(SELECT quest FROM quest_log WHERE done=1 AND day<?))) ORDER BY kind='once' DESC,kind,id", today, today)
        for q in quests:
            q["who"] = self.rows("SELECT person,done FROM quest_log WHERE day=? AND quest=?", today, q["id"])
        return quests

    def task(self, c, today):
        """Adds whether a routine or chore should show today, and whether it's done."""
        due = latest_due(c, today)
        done = self.one("SELECT at FROM done WHERE chore=? AND day=?", c["id"], due.isoformat()) if due else None
        now = today.isoformat()
        c["due"] = due and due.isoformat()
        c["done"] = done is not None
        c["today"] = due == today or bool(due and (not done or done["at"] == now))
        c["over"] = c["repeat"] == "once" and c["done"] and not c["today"]
        c["next"] = next_due(c, today)
        return c

    def state(self, first, last, parent):
        now = dt.datetime.now()
        today = now.date().isoformat()
        people = self.rows("SELECT id,name,color,kid,COALESCE(pics,0) AS pics,substr(photo,1,8) AS photo,pin IS NOT NULL AS hasPin%s FROM people WHERE active=1 ORDER BY kid DESC,id"
                           % (",topic,seen" if parent else ""))
        for p in people:
            p["balance"] = self.balance(p["id"])
        chores = [self.task(c, now.date()) for c in self.rows("SELECT * FROM chores WHERE active=1 ORDER BY id")]
        chores = [dict(c, ringing=self.ringing(c, now)) for c in chores if not c["over"]]
        return {"now": now.isoformat(timespec="seconds"), "people": people, "chores": chores,
                "rewards": self.rows("SELECT id,title,quarters FROM rewards WHERE active=1 ORDER BY quarters"),
                "requests": self.rows("SELECT * FROM requests WHERE status='pending' ORDER BY id"),
                "events": self.events_between(first, last),
                "countdowns": self.countdowns(now.date()),
                "labels": self.rows("SELECT id,name,icon,color FROM labels WHERE active=1 ORDER BY id"),
                "quests": self.quests_today(today),
                "allQuests": self.rows("SELECT id,title,icon,quarters,kind,team FROM quests WHERE active=1 "
                                       "AND NOT (kind='once' AND id IN (SELECT quest FROM quest_log WHERE done=1 AND day<?)) "
                                       "ORDER BY kind,id", today) if parent else [],
                "recipes": self.rows("SELECT id,title,icon,serves,minutes FROM recipes WHERE active=1 ORDER BY title COLLATE NOCASE"),
                "effects": self.get("effects") != "0", "backdrop": self.get("backdrop") != "0",
                "scenes": self.scenes_here(), "sceneTotal": len(SCENES),
                "timers": [{"id": t["id"], "name": t["name"], "left": round(t["ends"] - time.time(), 1)}
                           for t in self.rows("SELECT * FROM timers WHERE ends>? ORDER BY ends", time.time() - 600)],
                "shopping": self.rows("SELECT id,title,done FROM shopping ORDER BY done,id"),
                "weather": self.weather, "town": json.loads(self.get("place") or "{}").get("name"),
                "weatherFailed": self.weather_failed, "family": self.get("familyName") or "Our family", "theme": self.get("theme") or "auto", "randomCount": self.random_count(),
                "version": self.version, "release": self.release,
                "pinSet": self.get("pin") is not None or any(p["hasPin"] for p in people),
                "parent": bool(parent), "me": parent["id"] if isinstance(parent, dict) else None}

    # -- parent PIN
    @staticmethod
    def hash_pin(pin, salt):
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200000).hex()

    def pin_matches(self, saved, pin, who):
        """Five wrong tries on one profile locks that profile for five minutes."""
        now = time.time()
        tries = self.fails[who] = [t for t in self.fails.get(who, []) if now - t < 300]
        if len(tries) >= 5:
            raise Bad("Too many tries. Wait five minutes.", 429)
        if saved and isinstance(pin, str):
            salt, digest = saved.split(":")
            if hmac.compare_digest(self.hash_pin(pin, salt), digest):
                self.fails.pop(who)
                return
        tries.append(now)
        raise Bad("That PIN isn't right.", 403)

    def parents(self):
        return self.rows("SELECT * FROM people WHERE active=1 AND kid=0 ORDER BY id")

    def store_pin(self, person, pin):
        if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{4,8}", pin):
            raise Bad("Use 4 to 8 digits for the PIN.")
        salt = secrets.token_hex(16)
        self.db.execute("UPDATE people SET pin=? WHERE id=?", (salt + ":" + self.hash_pin(pin, salt), person))
        # The shared PIN from earlier versions goes away once every parent has their own.
        if all(p["pin"] for p in self.parents()):
            self.db.execute("DELETE FROM settings WHERE key='pin'")

    def new_parent(self, body):
        return self.db.execute("INSERT INTO people(name,color,kid) VALUES(?,?,0)",
                               (text(body, "name", 24), "#7a5bc7")).lastrowid

    def session(self, person):
        token = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO sessions(token,created,person) VALUES(?,?,?)",
                        (hashlib.sha256(token.encode()).hexdigest(), time.time(), person))
        self.db.execute("UPDATE people SET seen=? WHERE id=?",
                        (dt.datetime.now().isoformat(" ", "minutes"), person))
        return {"token": token}

    def signed_in(self, token):
        """The parent a phone is signed in as, or None. Sign-ins from before profiles don't count."""
        self.token = hashlib.sha256(token.encode()).hexdigest() if token else ""
        self.me = self.one("SELECT p.* FROM sessions s JOIN people p ON p.id=s.person "
                           "WHERE s.token=? AND p.active=1 AND p.kid=0", self.token)
        return self.me

    # -- actions anyone in the house can take
    def do_setup(self, body):
        parents = self.parents()
        if self.get("pin") is not None or any(p["pin"] for p in parents):
            raise Bad("A PIN is already set.", 403)
        person = self.parent(body.get("person"))["id"] if parents else self.new_parent(body)
        self.store_pin(person, body.get("pin"))
        return self.session(person)

    def do_login(self, body):
        if not self.parents():  # only the shared PIN exists so far
            name = text(body, "name", 24)
            self.pin_matches(self.get("pin"), body.get("pin"), 0)
            return self.session(self.new_parent({"name": name}))
        person = self.parent(body.get("person"))
        saved = person["pin"] or self.get("pin")
        if not saved:
            raise Bad("No PIN yet. Another parent can set one for you under Family.", 403)
        self.pin_matches(saved, body.get("pin"), person["id"])
        return self.session(person["id"])

    def do_toggle(self, body):
        chore = self.one("SELECT * FROM chores WHERE id=? AND active=1", body.get("id"))
        if not chore:
            raise Bad("That chore is no longer on the list.")
        want = body.get("done")
        if not isinstance(want, bool):
            raise Bad("Missing done.")
        now = dt.date.today()
        if not self.task(chore, now)["today"]:
            raise Bad("That isn't due today.")
        today = chore["due"]
        # Only kids earn stars.
        worth = chore["quarters"] if self.person(chore["person"])["kid"] else 0
        was = self.one("SELECT quarters,shares FROM done WHERE chore=? AND day=?", chore["id"], today)
        split = self.kids_in(body, 2) if want and "people" in body else None
        if was and (split or not want):
            shares = json.loads(was["shares"]) if was["shares"] else [[chore["person"], was["quarters"]]]
            if any(self.balance(p) < n for p, n in shares):
                raise Bad("Those stars have already been spent.")
            self.db.execute("DELETE FROM done WHERE chore=? AND day=?", (chore["id"], today))
            for person, share in shares:
                if share:
                    self.log(person, -share, "Unchecked: " + chore["title"], "undo")
            was = None
        if want and not was:
            shares = [[p, share_of(worth, len(split))] for p in split] if split else [[chore["person"], worth]]
            self.db.execute("INSERT INTO done(chore,day,quarters,at,shares) VALUES(?,?,?,?,?)",
                            (chore["id"], today, worth, now.isoformat(), json.dumps(shares) if split else None))
            for person, share in shares:
                if share:
                    self.log(person, share, chore["title"] + (" (together)" if split else ""), "task")
        return {}

    def do_request(self, body):
        person = self.person(body.get("person"), kid=True)
        reward = self.one("SELECT * FROM rewards WHERE id=? AND active=1", body.get("reward"))
        if not reward:
            raise Bad("That reward is no longer on the list.")
        waiting = self.one("SELECT COALESCE(SUM(quarters),0) n FROM requests WHERE person=? AND status='pending'",
                           person["id"])["n"]
        if self.balance(person["id"]) - waiting < reward["quarters"]:
            raise Bad("Not enough stars yet.")
        self.db.execute("INSERT INTO requests(person,title,quarters,at) VALUES(?,?,?,?)",
                        (person["id"], reward["title"], reward["quarters"],
                         dt.datetime.now().isoformat(" ", "seconds")))
        for adult in self.rows("SELECT topic FROM people WHERE active=1 AND kid=0 AND topic IS NOT NULL"):
            self.alert(adult["topic"], "Reward request", "%s wants: %s (%g stars)"
                       % (person["name"], reward["title"], reward["quarters"] / 4))
        return {}

    def do_quest(self, body):
        today = dt.date.today().isoformat()
        quest = next((q for q in self.quests_today(today) if q["id"] == body.get("id")), None)
        if not quest:
            raise Bad("That quest isn't up for grabs today.")
        step, who = body.get("step"), quest["who"]
        if quest["team"]:
            if step != "finish" or who:
                raise Bad("That one is already done today.")
            for kid in self.rows("SELECT id FROM people WHERE active=1 AND kid=1"):
                self.db.execute("INSERT INTO quest_log VALUES(?,?,?,1)", (today, quest["id"], kid["id"]))
                self.log(kid["id"], quest["quarters"], "Team quest: " + quest["title"], "bonus")
        elif step == "did":  # one or more kids did it; together, they split the stars
            if who and who[0]["done"]:
                raise Bad("That one is already done today.")
            kids = self.kids_in(body)
            self.db.execute("DELETE FROM quest_log WHERE day=? AND quest=?", (today, quest["id"]))
            for kid in kids:
                self.db.execute("INSERT INTO quest_log VALUES(?,?,?,1)", (today, quest["id"], kid))
                self.log(kid, share_of(quest["quarters"], len(kids)),
                         "Quest: " + quest["title"] + (" (together)" if len(kids) > 1 else ""), "bonus")
        elif step == "claim":
            if who:
                raise Bad("Someone already claimed that one.")
            self.db.execute("INSERT INTO quest_log VALUES(?,?,?,0)",
                            (today, quest["id"], self.person(body.get("person"), kid=True)["id"]))
        elif step in ("drop", "finish"):
            if not who or who[0]["done"]:
                raise Bad("That quest has already changed.")
            if step == "drop":
                self.db.execute("DELETE FROM quest_log WHERE day=? AND quest=?", (today, quest["id"]))
            else:
                self.db.execute("UPDATE quest_log SET done=1 WHERE day=? AND quest=?", (today, quest["id"]))
                self.log(who[0]["person"], quest["quarters"], "Quest: " + quest["title"], "bonus")
        else:
            raise Bad("Unknown step.")
        return {}

    def do_timer_add(self, body):
        if self.one("SELECT COUNT(*) n FROM timers WHERE ends>?", time.time() - 600)["n"] >= 12:
            raise Bad("That's a lot of timers. Stop one first.")
        self.db.execute("DELETE FROM timers WHERE ends<=?", (time.time() - 600,))
        self.db.execute("INSERT INTO timers(name,ends) VALUES(?,?)",
                        (text(body, "name", 30), time.time() + whole(body, "seconds", 1, 86400)))
        return {}

    def do_timer_stop(self, body):
        self.db.execute("DELETE FROM timers WHERE id=?", (whole(body, "id", 1, 2 ** 53),))
        return {}

    def do_shop_add(self, body):
        if self.one("SELECT COUNT(*) n FROM shopping")["n"] >= 300:
            raise Bad("The list is full. Clear the checked items first.")
        self.db.execute("INSERT INTO shopping(title) VALUES(?)", (text(body, "title"),))
        return {}

    def do_skip_day(self, body):
        """Takes one day out of a repeating event and leaves the rest."""
        ev = self.one("SELECT * FROM events WHERE id=? AND repeat IS NOT NULL", whole(body, "id", 1, 2 ** 53))
        if not ev:
            raise Bad("That event was removed.")
        skips = set((ev["skips"] or "").split(",")) - {""} | {day_of(body.get("on")).isoformat()}
        self.db.execute("UPDATE events SET skips=? WHERE id=?", (",".join(sorted(skips)), ev["id"]))
        return {}

    # -- chores that sound the alarm when they're late
    def ringing(self, c, now):
        return bool(c["alert"] and c["today"] and not c["done"] and now.strftime("%H:%M") >= c["alert"]
                    and (c["snooze"] or "") <= now.isoformat(timespec="seconds"))

    def do_snooze(self, body):
        ids, minutes = body.get("ids"), whole(body, "minutes", 1, 240)
        if not isinstance(ids, list) or not all(type(i) is int for i in ids) or len(ids) > 50:
            raise Bad("Nothing to snooze.")
        until = (dt.datetime.now() + dt.timedelta(minutes=minutes)).isoformat(timespec="seconds")
        for item in ids:
            self.db.execute("UPDATE chores SET snooze=? WHERE id=? AND alert IS NOT NULL", (until, item))
        return {}

    def send_alerts(self, now):
        """One phone message a day for each chore that passes its time undone: the person it's for, and every parent."""
        today = now.date().isoformat()
        for c in self.rows("SELECT * FROM chores WHERE active=1 AND alert IS NOT NULL AND (alerted IS NULL OR alerted<>?)", today):
            if not self.ringing(self.task(c, now.date()), now):
                continue
            self.db.execute("UPDATE chores SET alerted=? WHERE id=?", (today, c["id"]))
            who = self.one("SELECT name FROM people WHERE id=? AND active=1", c["person"])
            hour, minute = int(c["alert"][:2]), c["alert"][3:]
            by = "noon" if c["alert"] == "12:00" else "%d:%s%s" % (hour % 12 or 12, minute, "am" if hour < 12 else "pm")
            for p in self.rows("SELECT topic FROM people WHERE active=1 AND topic IS NOT NULL AND (kid=0 OR id=?)", c["person"]):
                self.alert(p["topic"], "Not done yet: " + c["title"], "%s was due to do this by %s." % (who["name"] if who else "Someone", by))

    def alert_loop(self):
        while True:
            try:
                with self.lock, self.db:
                    self.send_alerts(dt.datetime.now())
            except sqlite3.Error as err:
                print("Chore alerts failed:", err, flush=True)
            time.sleep(20)

    def do_search(self, body):
        """Finds events, past and future, by name, place, notes, person or label. Every word has to match."""
        words = (extra(body, "q", 80) or "").lower().split()
        label = whole(body, "label", 1, 2 ** 53) if body.get("label") else None
        if not words and not label:
            return {"events": [], "more": False}
        today = dt.date.today()
        people = {r["id"]: r["name"] for r in self.rows("SELECT id,name FROM people WHERE active=1")}
        labels = {r["id"]: r["name"] for r in self.rows("SELECT id,name FROM labels WHERE active=1")}
        found = []
        for ev in self.rows("SELECT * FROM events"):
            self.ready(ev)
            if label and label not in ev["labels"]:
                continue
            about = " ".join([ev["title"], ev["place"] or "", ev["notes"] or ""] + [people.get(p, "") for p in ev["people"]]
                             + [labels.get(n, "") for n in ev["labels"]]).lower()
            if all(w in about for w in words):
                day = self.upcoming(ev, today)
                found.append(dict(ev, on=day.isoformat(), past=day < today))
        ahead = sorted((e for e in found if not e["past"]), key=lambda e: (e["on"], e["start"] or ""))
        past = sorted((e for e in found if e["past"]), key=lambda e: (e["on"], e["start"] or ""), reverse=True)
        return {"events": (ahead + past)[:100], "more": len(found) > 100}

    def scenes_here(self):
        have = set(os.listdir(self.scenes))
        return [{"id": n, "kinds": kinds.split(), "lift": lift} for n, (kinds, lift) in SCENES.items() if n + ".jpg" in have]

    def scene_loop(self):
        """Fetches the backgrounds once and keeps them, so they work without internet afterward."""
        while True:
            missing = 0
            for photo in SCENES:
                path = os.path.join(self.scenes, photo + ".jpg")
                if self.get_safe("backdrop") == "0" or os.path.exists(path):
                    continue
                try:
                    data = fetch_scene(photo)
                    with open(path + ".part", "wb") as f:
                        f.write(data)
                    os.replace(path + ".part", path)
                except (OSError, ValueError, KeyError, TypeError) as err:
                    missing += 1
                    print("Background %s not downloaded:" % photo, err, flush=True)
                time.sleep(2)
            time.sleep(1800 if missing else 600)

    def get_safe(self, key):
        with self.lock:
            return self.get(key)

    def do_recipe(self, body):
        row = self.one("SELECT * FROM recipes WHERE id=? AND active=1", whole(body, "id", 1, 2 ** 53))
        if not row:
            raise Bad("That recipe was removed.")
        return {"recipe": row}

    def do_shop_many(self, body):
        """Adds a recipe's ingredients, skipping what's already on the list."""
        items = body.get("items")
        if not isinstance(items, list) or not 0 < len(items) <= 100 or not all(isinstance(i, str) for i in items):
            raise Bad("Nothing to add.")
        have = {r["title"].lower() for r in self.rows("SELECT title FROM shopping WHERE done=0")}
        added = 0
        for item in items:
            item = item.strip()[:80]
            if item and item.lower() not in have:
                self.do_shop_add({"title": item})
                have.add(item.lower())
                added += 1
        return {"added": added}

    def do_shop_check(self, body):
        self.db.execute("UPDATE shopping SET done=? WHERE id=?",
                        (int(body.get("done") is True), whole(body, "id", 1, 2 ** 53)))
        return {}

    def do_shop_clear(self, body):
        self.db.execute("DELETE FROM shopping WHERE done=1")
        return {}

    def do_theme(self, body):
        if body.get("mode") not in ("auto", "light", "dark"):
            raise Bad("Pick auto, light or dark.")
        self.put("theme", body["mode"])
        return {}

    # -- phone alerts through ntfy.sh. The long random topic name is what keeps them private.
    def alert(self, topic, title, message):
        def send():
            try:
                fetch_json("https://ntfy.sh/", {"topic": topic, "title": title, "message": message})
            except (OSError, ValueError) as err:
                print("Alert not sent:", err, flush=True)
        threading.Thread(target=send, daemon=True).start()

    def alert_event(self, values, before):
        same = before and all(before[k] == values[k] for k in ("day", "start", "finish", "title", "place", "repeat", "every", "days", "until"))
        old = people_of(before) if before else []
        day = dt.date.fromisoformat(values["day"])
        when = day.strftime("%a, %b ") + str(day.day)
        if values["start"]:
            hour, minute = int(values["start"][:2]), values["start"][3:]
            when += " at %d:%s%s" % (hour % 12 or 12, minute, "am" if hour < 12 else "pm")
        for pid in people_of(values):
            row = self.one("SELECT topic FROM people WHERE id=? AND active=1", pid)
            if row and row["topic"] and not (same and pid in old):
                self.alert(row["topic"], "Calendar change" if pid in old else "New on your calendar",
                           "\n".join(x for x in (values["title"], when, values["place"]) if x))

    def do_event_details(self, body):
        """The wall can fill in an event without the PIN, but not rename, move or remove it."""
        ev = self.one("SELECT * FROM events WHERE id=?", whole(body, "id", 1, 2 ** 53))
        if not ev:
            raise Bad("That event was removed.")
        full = {"kind": "event", "id": ev["id"], "title": ev["title"], "day": ev["day"], "start": ev["start"],
                "finish": ev["finish"], "people": people_of(ev), "place": ev["place"], "notes": ev["notes"],
                "repeat": ev["repeat"], "every": ev["every"] or 1, "days": ev["days"], "until": ev["until"], "countdown": bool(ev["countdown"]), "labels": self.ready(dict(ev))["labels"]}
        full.update({k: body[k] for k in ("start", "finish", "people", "place", "notes") if k in body})
        return self.do_save(full)

    # -- parent actions
    def do_alerts(self, body):
        person = self.person(body.get("person"))
        topic = "familywall-" + secrets.token_hex(12) if body.get("on") is True else None
        self.db.execute("UPDATE people SET topic=? WHERE id=?", (topic, person["id"]))
        if topic:
            return {"topic": topic}
        return {}

    def do_alert_test(self, body):
        row = self.one("SELECT topic FROM people WHERE id=? AND active=1", body.get("person"))
        if not row or not row["topic"]:
            raise Bad("Turn on alerts for this person first.")
        self.alert(row["topic"], "Family Wall", "Alerts are working.")
        return {}

    def do_options(self, body):
        if "familyName" in body:
            self.put("familyName", text(body, "familyName", 30))
        if "backdrop" in body:
            self.put("backdrop", "1" if body["backdrop"] is True else "0")
        if "effects" in body:
            self.put("effects", "1" if body["effects"] is True else "0")
        if "randomCount" in body:
            self.put("randomCount", str(whole(body, "randomCount", 0, 6)))
        return {}

    def do_place_set(self, body):
        lat, lon = body.get("lat"), body.get("lon")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon)) \
                or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise Bad("That place isn't valid.")
        self.put("place", json.dumps({"name": text(body, "name"), "lat": lat, "lon": lon}))
        self.weather = None
        self.weather_failed = False
        self.put("weather", "null")
        self.wake.set()
        return {}

    def weather_loop(self):
        while True:
            self.wake.clear()
            with self.lock:
                saved = self.get("place")
            wait = 900
            if saved:
                try:
                    fresh = fetch_weather(json.loads(saved))
                    with self.lock, self.db:
                        if self.get("place") == saved:
                            self.weather = fresh
                            self.weather_failed = False
                            self.put("weather", json.dumps(fresh))
                except (OSError, ValueError, KeyError, IndexError, TypeError, sqlite3.Error) as err:
                    print("Weather not updated:", err, flush=True)
                    self.weather_failed = True
                    wait = 120
            self.wake.wait(wait)

    def do_decide(self, body):
        req = self.one("SELECT * FROM requests WHERE id=? AND status='pending'", body.get("id"))
        if not req:
            raise Bad("That request was already handled.")
        if body.get("approve") is True:
            if self.balance(req["person"]) < req["quarters"]:
                raise Bad("There aren't enough stars any more.")
            self.log(req["person"], -req["quarters"], "Reward: " + req["title"], "reward")
            status = "approved"
        else:
            status = "declined"
        self.db.execute("UPDATE requests SET status=? WHERE id=?", (status, req["id"]))
        return {}

    def do_adjust(self, body):
        """Give or take away stars for anything, with a note that stays in the history."""
        if "people" not in body:
            body = dict(body, people=[body.get("person")])
        kids = self.kids_in(body)
        quarters = whole(body, "amount", -4000, 4000)
        if quarters == 0:
            raise Bad("Enter how many stars to add or take away.")
        if body.get("split") is True and len(kids) > 1:
            if quarters < 0:
                raise Bad("Only stars you give can be split.")
            quarters = share_of(quarters, len(kids))
        note = text(body, "reason", 300)
        for kid in kids:
            if self.balance(kid) + quarters < 0:
                raise Bad("That would take the balance below zero.")
            self.log(kid, quarters, note, "gift")
        return {}

    def do_ledger(self, body):
        """The star history, 50 entries at a time, back to the very first one."""
        groups = {"earned": "('task','bonus','undo')", "given": "('gift')", "cashed": "('reward')"}
        where, args = "1=1", []
        if body.get("person"):
            where, args = "l.person=?", [whole(body, "person", 1, 2 ** 53)]
        totals = self.one("SELECT COUNT(*) n,MIN(at) since," + ",".join(
            "COALESCE(SUM(CASE WHEN kind IN %s THEN quarters END),0) %s" % (kinds, name) for name, kinds in groups.items())
            + " FROM ledger l WHERE " + where, *args)
        if body.get("show") in groups:
            where += " AND l.kind IN " + groups[body["show"]]
        oldest = body.get("oldest") is True
        if body.get("after"):
            where += " AND l.id" + (">?" if oldest else "<?")
            args.append(whole(body, "after", 1, 2 ** 53))
        rows = self.rows("SELECT l.id,l.person,l.quarters,l.reason,l.at,l.kind,p.name,b.name AS by,"
                         "(SELECT SUM(quarters) FROM ledger x WHERE x.person=l.person AND x.id<=l.id) AS balance "
                         "FROM ledger l JOIN people p ON p.id=l.person LEFT JOIN people b ON b.id=l.by WHERE "
                         + where + " ORDER BY l.id " + ("" if oldest else "DESC ") + "LIMIT 51", *args)
        return {"rows": rows[:50], "more": len(rows) > 50, "totals": totals}

    def do_save(self, body):
        kind = body.get("kind")
        if kind == "person":
            color = body.get("color")
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise Bad("Pick a color.")
            values = {"name": text(body, "name", 24), "color": color, "kid": int(body.get("kid") is True)}
            if "pics" in body:
                values["pics"] = int(body["pics"] is True)
            table = "people"
            if values["kid"] and body.get("id"):
                self.stop_parent(whole(body, "id", 1, 2 ** 53))
        elif kind == "chore":
            return self.save_task(body)
        elif kind == "reward":
            values = {"title": text(body, "title"), "quarters": whole(body, "stars", 1, 4000)}
            table = "rewards"
        elif kind == "event":
            start, finish = clock_of(body, "start"), clock_of(body, "finish")
            if finish and not start:
                raise Bad("Add a start time first.")
            if finish and finish <= start:
                raise Bad("The end time has to be after the start.")
            who = body.get("people")
            if who is None:
                who = [body["person"]] if body.get("person") else []
            if not isinstance(who, list) or len(who) > 30:
                raise Bad("Pick who it's for.")
            who = list(dict.fromkeys(self.person(p)["id"] for p in who))
            values = {"title": text(body, "title"), "day": day_of(body.get("day")).isoformat(), "start": start,
                      "finish": finish, "person": who[0] if who else None, "who": ",".join(map(str, who)),
                      "place": extra(body, "place", 120), "notes": extra(body, "notes", 500),
                      "countdown": int(body.get("countdown") is True)}
            repeat = body.get("repeat") or ("weekly" if body.get("weekly") is True else None)
            if repeat not in (None, "daily", "weekly", "monthly", "yearly"):
                raise Bad("Pick how often it repeats.")
            days = body.get("days") if repeat == "weekly" else None
            if days is not None and (not isinstance(days, str) or not re.fullmatch(r"[01]{7}", days) or "1" not in days):
                raise Bad("Pick at least one day.")
            until = day_of(body["until"]).isoformat() if repeat and body.get("until") else None
            if until and until < values["day"]:
                raise Bad("The last day has to be after the first one.")
            values.update(repeat=repeat, weekly=int(repeat == "weekly"), days=days, until=until,
                          every=whole(body, "every", 1, 30) if repeat and "every" in body else 1)
            labels = body.get("labels") or []
            known = {r["id"] for r in self.rows("SELECT id FROM labels WHERE active=1")}
            if not isinstance(labels, list) or len(labels) > 50:
                raise Bad("Pick the labels again.")
            values["labels"] = ",".join(str(n) for n in dict.fromkeys(n for n in labels if type(n) is int) if n in known)
            table = "events"
            before = self.one("SELECT * FROM events WHERE id=?", body["id"]) if body.get("id") else None
            self.alert_event(values, before)
        elif kind == "quest":
            if body.get("when") not in ("always", "random", "once"):
                raise Bad("Pick when it shows up.")
            values = {"title": text(body, "title"), "icon": extra(body, "icon", 40),
                      "quarters": whole(body, "stars", 1, 400), "kind": body["when"], "team": int(body.get("team") is True)}
            table = "quests"
        elif kind == "label":
            color = body.get("color")
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise Bad("Pick a color.")
            values = {"name": text(body, "name", 30), "icon": extra(body, "icon", 20), "color": color}
            table = "labels"
        elif kind == "recipe":
            link = extra(body, "link", 500)
            if link and not re.match(r"https?://", link):
                raise Bad("The link should start with https://")
            values = {"title": text(body, "title"), "icon": extra(body, "icon", 40), "link": link,
                      "ingredients": extra(body, "ingredients", 4000), "steps": extra(body, "steps", 8000)}
            for key, most in (("serves", 100), ("minutes", 2880)):
                values[key] = whole(body, key, 1, most) if body.get(key) is not None else None
            table = "recipes"
        else:
            raise Bad("Unknown item.")
        keys = list(values)
        if body.get("id"):
            self.db.execute("UPDATE %s SET %s WHERE id=?" % (table, ",".join(k + "=?" for k in keys)),
                            [values[k] for k in keys] + [whole(body, "id", 1, 2 ** 53)])
        else:
            self.db.execute("INSERT INTO %s(%s) VALUES(%s)" % (table, ",".join(keys), ",".join("?" * len(keys))),
                            [values[k] for k in keys])
        return {}

    def save_task(self, body):
        """Saves a routine or chore. Everyone picked gets their own copy to check off."""
        kind, repeat = body.get("type", "routine"), body.get("repeat", "weekly")
        slot, days = body.get("slot") or None, body.get("days") or "0000000"
        if kind not in ("routine", "chore") or repeat not in ("once", "weekly", "monthly") \
                or slot not in (None, "morning", "afternoon", "evening"):
            raise Bad("Pick how often it repeats.")
        if kind == "routine":
            repeat = "weekly"
        if not isinstance(days, str) or not re.fullmatch(r"[01]{7}", days) or (repeat == "weekly" and "1" not in days):
            raise Bad("Pick at least one day.")
        who = body.get("people")
        if who is None:
            who = [body.get("person")]
        if not isinstance(who, list) or not 0 < len(who) <= 30:
            raise Bad("Pick who it's for.")
        who = list(dict.fromkeys(self.person(p)["id"] for p in who))
        values = {"title": text(body, "title"), "icon": extra(body, "icon", 40), "notes": extra(body, "notes", 300),
                  "quarters": whole(body, "stars", 0, 400), "kind": kind, "repeat": repeat, "days": days,
                  "every": whole(body, "every", 1, 12) if kind == "chore" and "every" in body else 1,
                  "alert": clock_of(body, "alert"), "alerted": None, "snooze": None,
                  "slot": slot, "start": None if kind == "routine" else
                  day_of(body.get("start") or dt.date.today().isoformat()).isoformat()}
        if body.get("id"):
            old = self.one("SELECT * FROM chores WHERE id=? AND active=1", whole(body, "id", 1, 2 ** 53))
            if not old:
                raise Bad("That chore is no longer on the list.")
            mine = old["person"] if old["person"] in who else who[0]
            who.remove(mine)
            self.db.execute("UPDATE chores SET person=?,%s WHERE id=?" % ",".join(k + "=?" for k in values),
                            [mine] + list(values.values()) + [old["id"]])
        for person in who:
            self.db.execute("INSERT INTO chores(person,%s) VALUES(?%s)" % (",".join(values), ",?" * len(values)),
                            [person] + list(values.values()))
        return {}

    def do_photo(self, body):
        person, data = self.person(body.get("person")), body.get("data")
        if data is not None:
            try:
                raw = base64.b64decode(data, validate=True)
            except (TypeError, ValueError):
                raw = b""
            if not raw.startswith(b"\xff\xd8\xff"):
                raise Bad("That picture couldn't be read.")
            data = hashlib.sha256(raw).hexdigest()[:8] + data
        self.db.execute("UPDATE people SET photo=? WHERE id=?", (data, person["id"]))
        return {}

    def do_delete(self, body):
        kind, item = body.get("kind"), whole(body, "id", 1, 2 ** 53)
        if kind == "event":
            self.db.execute("DELETE FROM events WHERE id=?", (item,))
        elif kind in ("chore", "reward", "person", "quest", "recipe", "label"):
            table = {"chore": "chores", "reward": "rewards", "person": "people", "quest": "quests", "recipe": "recipes", "label": "labels"}[kind]
            if kind == "person":
                self.stop_parent(item)
            self.db.execute("UPDATE %s SET active=0 WHERE id=?" % table, (item,))
            if kind == "person":
                self.db.execute("UPDATE chores SET active=0 WHERE person=?", (item,))
                self.db.execute("DELETE FROM quest_log WHERE person=? AND done=0", (item,))
                for ev in self.rows("SELECT id,person,who FROM events"):
                    left = [p for p in people_of(ev) if p != item]
                    self.db.execute("UPDATE events SET person=?, who=? WHERE id=?",
                                    (left[0] if left else None, ",".join(map(str, left)), ev["id"]))
                self.db.execute("UPDATE requests SET status='declined' WHERE person=? AND status='pending'", (item,))
        else:
            raise Bad("Unknown item.")
        return {}

    def stop_parent(self, item):
        """Someone is being removed or turned into a kid, so they can't sign in any more."""
        if self.me and self.me["id"] == item:
            raise Bad("You can't do that to the profile you're signed in with.")
        self.db.execute("DELETE FROM sessions WHERE person=?", (item,))
        self.db.execute("UPDATE people SET pin=NULL WHERE id=?", (item,))

    def do_set_pin(self, body):
        """Change your own PIN, or give another parent a new one if they forgot theirs."""
        person = self.parent(body.get("person"))
        if self.me and person["id"] == self.me["id"] and person["pin"]:
            self.pin_matches(person["pin"], body.get("current"), person["id"])
        self.store_pin(person["id"], body.get("pin"))
        self.fails.pop(person["id"], None)
        self.db.execute("DELETE FROM sessions WHERE person=? AND token<>?", (person["id"], self.token))
        return {}

    def do_logout(self, body):
        self.db.execute("DELETE FROM sessions WHERE token=?", (self.token,))
        return {}

    def do_reset(self, body):
        if body.get("confirm") != "START FRESH":
            raise Bad("Type START FRESH to confirm.")
        self.db.commit()
        self.backup("before-reset-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
        for table in ("requests", "done", "quest_log", "quest_days", "quests", "timers", "shopping", "ledger",
                      "events", "chores", "rewards"):
            self.db.execute("DELETE FROM " + table)
        self.db.execute("DELETE FROM people WHERE kid=1 OR active=0")  # parents keep their sign-ins
        return {}

    # -- backups
    def backup(self, label):
        folder = os.path.join(self.folder, "backups")
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, label + ".db")
        with self.lock:
            copy = sqlite3.connect(target + ".part")
            try:
                self.db.backup(copy)
            finally:
                copy.close()
        os.replace(target + ".part", target)
        daily = sorted(f for f in os.listdir(folder) if re.fullmatch(r"\d{4}-\d\d-\d\d\.db", f))
        for old in daily[:-30]:
            os.remove(os.path.join(folder, old))

    def backup_loop(self):
        while True:
            label = dt.date.today().isoformat()
            if not os.path.exists(os.path.join(self.folder, "backups", label + ".db")):
                try:
                    self.backup(label)
                except (OSError, sqlite3.Error) as err:
                    print("Backup failed:", err, flush=True)
            time.sleep(1800)


OPEN = {"setup", "login", "toggle", "request", "quest", "timer_add", "timer_stop", "shop_add", "shop_check",
        "shop_clear", "theme", "event_details", "recipe",
        "shop_many", "search", "snooze"}
PARENT = {"decide", "adjust", "ledger", "save", "delete", "reset", "alerts", "alert_test", "options", "place",
          "place_set", "set_pin", "logout", "photo", "skip_day"}


class Handler(BaseHTTPRequestHandler):
    store = None
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def token(self):
        return self.headers.get("X-Parent", "")

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in PAGES:
            name, kind = PAGES[url.path]
            with open(os.path.join(HERE, "web", name), "rb") as f:
                return self.reply(200, f.read(), kind)
        if re.fullmatch(r"/photo/[0-9]{1,9}", url.path):
            with self.store.lock:
                row = self.store.one("SELECT photo FROM people WHERE id=? AND active=1", int(url.path[7:]))
            if row and row["photo"]:
                return self.reply(200, base64.b64decode(row["photo"][8:]), "image/jpeg")
        found = re.fullmatch(r"/scene/([0-9]{5,15})\.jpg", url.path)
        if found and found[1] in SCENES:
            try:
                with open(os.path.join(self.store.scenes, found[1] + ".jpg"), "rb") as f:
                    return self.reply(200, f.read(), "image/jpeg")
            except OSError:
                pass
        if url.path != "/api/state":
            return self.reply(404, {"error": "Not found"})
        try:
            query = parse_qs(url.query)
            today = dt.date.today()
            first = day_of(query["from"][0]) if "from" in query else today
            last = day_of(query["to"][0]) if "to" in query else first + dt.timedelta(6)
            if not 0 <= (last - first).days <= 62:
                raise Bad("That date range is too long.")
            with self.store.lock:
                body = self.store.state(first, last, self.store.signed_in(self.token()))
            self.reply(200, body)
        except Bad as err:
            self.reply(err.code, {"error": str(err)})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= (90000 if self.path == "/api/photo" else 40000):
            self.close_connection = True
            return self.reply(413, {"error": "Too large"})
        raw = self.rfile.read(size)
        action = self.path[len("/api/"):] if self.path.startswith("/api/") else ""
        try:
            if action not in OPEN | PARENT:
                raise Bad("Not found", 404)
            # Requiring JSON stops other websites from posting here through a browser.
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                raise Bad("Send JSON.", 415)
            try:
                body = json.loads(raw)
            except ValueError:
                raise Bad("Send JSON.")
            if not isinstance(body, dict):
                raise Bad("Send JSON.")
            store = self.store
            with store.lock:
                # The first town can be picked on the wall. Changing it later needs the PIN.
                first_town = action in ("place", "place_set") and store.get("place") is None
                me = store.signed_in(self.token())
                if action in PARENT and not first_town:
                    if not me:
                        raise Bad("Sign in first.", 401)
                    if not me["pin"] and action not in ("set_pin", "logout"):
                        raise Bad("Create your own PIN first.", 403)
                if action != "place":
                    with store.db:
                        out = getattr(store, "do_" + action)(body)
            if action == "place":  # an internet lookup, so it runs without holding the lock
                try:
                    out = {"places": find_places(text(body, "query"))}
                except (OSError, ValueError, KeyError, TypeError):
                    raise Bad("Couldn't look that up. Is the internet working?", 502)
            self.reply(200, dict(out, ok=True))
        except Bad as err:
            self.reply(err.code, {"error": str(err)})
        except sqlite3.Error as err:
            print("Database error:", err, flush=True)
            self.reply(400, {"error": "That couldn't be saved."})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    args = ap.parse_args()
    Handler.store = Store(args.data)
    threading.Thread(target=Handler.store.backup_loop, daemon=True).start()
    threading.Thread(target=Handler.store.weather_loop, daemon=True).start()
    threading.Thread(target=Handler.store.alert_loop, daemon=True).start()
    threading.Thread(target=Handler.store.scene_loop, daemon=True).start()
    print("Family Wall is running on port %d" % args.port, flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
