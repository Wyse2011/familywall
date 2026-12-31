#!/usr/bin/env python3
"""Family Wall: calendar, chores and stars. Python standard library only.

Stars are stored as whole quarter-stars (1 star = 4) so balances never drift.
Every change to a balance is a row in `ledger`; the balance is the sum.
"""
import base64
import calendar
import argparse
import datetime as dt
import email
import email.policy
import hashlib
import hmac
import html
import imaplib
import json
import math
import os
import random
import re
import secrets
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = {
    "/": ("wall.html", "text/html; charset=utf-8"),
    "/admin": ("admin.html", "text/html; charset=utf-8"),
    "/phone": ("admin.html", "text/html; charset=utf-8"),  # its old address, still used by saved icons and printed codes
    "/kids": ("kids.html", "text/html; charset=utf-8"),
    "/kids.json": ("kids.json", "application/manifest+json"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/common.js": ("common.js", "text/javascript; charset=utf-8"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/manifest.json": ("manifest.json", "application/manifest+json"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/font.woff2": ("font.woff2", "font/woff2"),
    "/admin-more.js": ("admin-more.js", "text/javascript; charset=utf-8"),
    "/wall-more.js": ("wall-more.js", "text/javascript; charset=utf-8"),
    "/zxing.js": ("zxing.js", "text/javascript; charset=utf-8"),
    "/qr.js": ("qr.js", "text/javascript; charset=utf-8"),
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
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, body TEXT NOT NULL, person INTEGER, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lists(id INTEGER PRIMARY KEY, name TEXT NOT NULL, icon TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, list INTEGER NOT NULL, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS meals(day TEXT NOT NULL, slot TEXT NOT NULL, title TEXT NOT NULL, recipe INTEGER, start TEXT,
  told INTEGER, PRIMARY KEY(day, slot));
CREATE TABLE IF NOT EXISTS ratings(recipe INTEGER NOT NULL, person INTEGER NOT NULL, score INTEGER NOT NULL, PRIMARY KEY(recipe, person));
CREATE TABLE IF NOT EXISTS pantry(id INTEGER PRIMARY KEY, title TEXT NOT NULL, spot TEXT NOT NULL, kind TEXT, qty REAL NOT NULL,
  unit TEXT, low REAL, expires TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, title TEXT NOT NULL, icon TEXT, hours INTEGER, next TEXT, told INTEGER,
  active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS feeds(id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, person INTEGER, checked TEXT,
  error TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS feed_days(feed INTEGER NOT NULL, day TEXT NOT NULL, title TEXT NOT NULL, start TEXT, finish TEXT,
  place TEXT, notes TEXT);
CREATE INDEX IF NOT EXISTS feed_day ON feed_days(day);
CREATE TABLE IF NOT EXISTS found(id INTEGER PRIMARY KEY, title TEXT NOT NULL, day TEXT NOT NULL, start TEXT, finish TEXT,
  place TEXT, source TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products(code TEXT PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS album(id INTEGER PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS celebrations(id INTEGER PRIMARY KEY, person INTEGER NOT NULL REFERENCES people(id),
  ext TEXT NOT NULL, at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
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
           ("events", "skips", "TEXT"), ("chores", "alert", "TEXT"), ("chores", "snooze", "TEXT"), ("chores", "alerted", "TEXT"),
           ("events", "private", "INTEGER"), ("events", "remind", "INTEGER"), ("events", "told", "TEXT"),
           ("labels", "banner", "INTEGER"), ("chores", "check_it", "INTEGER"), ("done", "pending", "INTEGER"),
           ("people", "goal", "INTEGER"), ("people", "cheer", "TEXT"), ("people", "track", "TEXT"), ("quests", "days", "TEXT"),
           ("recipes", "category", "TEXT"), ("recipes", "dinner", "INTEGER DEFAULT 1"),
           ("events", "family", "INTEGER")]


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
    if c["repeat"] == "daily":  # every so many days
        return (day - start).days % c["every"] == 0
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


def amount(body, key):
    value = body.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 9999:
        raise Bad("That amount isn't valid.")
    return round(value, 2)


def moment(value):
    try:
        return dt.datetime.fromisoformat(value).replace(tzinfo=None, second=0, microsecond=0)
    except (TypeError, ValueError):
        raise Bad("Pick a day and time.")


def feed_event(row):
    """An event from a Google, Apple or other calendar. It can be seen here but only changed where it came from."""
    return {"id": "f%d" % row["n"], "feed": row["feed_name"], "title": row["title"], "day": row["day"], "on": row["day"],
            "start": row["start"], "finish": row["finish"], "place": row["place"], "notes": row["notes"], "person": row["person"],
            "people": [row["person"]] if row["person"] else [], "labels": [], "repeat": None, "every": 1, "days": None, "until": None, "skips": None,
            "countdown": 0, "weekly": 0, "private": None}


# -- calendar files (.ics), as shared by Google, Apple, Outlook, schools and teams
ZONES = {"Mountain Standard Time": "America/Denver", "Pacific Standard Time": "America/Los_Angeles",
         "Central Standard Time": "America/Chicago", "Eastern Standard Time": "America/New_York"}
WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def ics_when(value, params):
    """Returns the time in the zone it was written in, or a plain date for all-day events."""
    value = value.strip()
    if len(value) == 8:
        return dt.datetime.strptime(value, "%Y%m%d").date()
    stamp = dt.datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return stamp.replace(tzinfo=dt.timezone.utc)
    zone = params.get("TZID", "").strip('"')
    try:
        return stamp.replace(tzinfo=ZoneInfo(ZONES.get(zone, zone))) if zone else stamp
    except (KeyError, ValueError, OSError):
        return stamp


def ics_events(source):
    """Reads the events out of a calendar file."""
    events, now, depth = [], None, 0
    for line in re.sub(r"\r?\n[ \t]", "", source).splitlines():
        head, _, value = line.partition(":")
        while head.count('"') % 2 and ":" in value:  # a colon inside quotes
            more, _, value = value.partition(":")
            head += ":" + more
        parts = re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', head)
        name, params = parts[0].upper(), dict(p.split("=", 1) for p in parts[1:] if "=" in p)
        if name == "BEGIN":
            if value.upper() == "VEVENT":
                now, depth = {"EXDATE": []}, 0
            elif now is not None:
                depth += 1
        elif name == "END":
            if value.upper() == "VEVENT" and now is not None:
                events.append(now)
                now = None
            elif depth:
                depth -= 1
        elif now is not None and not depth:
            try:
                if name in ("DTSTART", "DTEND", "RECURRENCE-ID"):
                    now[name] = ics_when(value, params)
                elif name == "EXDATE":
                    now["EXDATE"] += [ics_when(v, params) for v in value.split(",") if v.strip()]
                elif name in ("SUMMARY", "LOCATION", "DESCRIPTION", "RRULE", "UID", "STATUS", "DURATION"):
                    now[name] = re.sub(r"\\([,;\\])", r"\1", re.sub(r"\\[nN]", "\n", value)).strip()
            except ValueError:
                pass
    return [e for e in events if "DTSTART" in e]


def rule_days(first, rule, last):
    """The days a repeating event falls on, from its first day through `last`."""
    r = dict(p.split("=", 1) for p in rule.upper().split(";") if "=" in p)
    freq, every, count = r.get("FREQ"), max(1, int(r.get("INTERVAL", 1))), int(r["COUNT"]) if "COUNT" in r else None
    if "UNTIL" in r:
        until = ics_when(r["UNTIL"], {})
        last = min(last, until if not isinstance(until, dt.datetime) else (until.astimezone() if until.tzinfo else until).date())
    by = [(int(m[1]) if m[1] else 0, WEEKDAYS.index(m[2])) for m in re.finditer(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", r.get("BYDAY", ""))]
    months = [int(m) for m in r.get("BYMONTH", "").split(",") if m]
    dates = [int(m) for m in r.get("BYMONTHDAY", "").split(",") if m]
    monday, day, found = first - dt.timedelta(first.weekday()), first, 0

    def fits(d):
        size = calendar.monthrange(d.year, d.month)[1]
        nth = any(w == d.weekday() and (n == 0 or n == (d.day - 1) // 7 + 1 or n == -((size - d.day) // 7 + 1)) for n, w in by)
        date = d.day in dates or d.day - size - 1 in dates
        if months and d.month not in months:
            return False
        if freq == "DAILY":
            return (d - first).days % every == 0 and (not by or nth) and (not dates or date)
        if freq == "WEEKLY":
            return (d - monday).days // 7 % every == 0 and (nth if by else d.weekday() == first.weekday())
        if freq == "MONTHLY":
            return ((d.year - first.year) * 12 + d.month - first.month) % every == 0 and (nth if by else date if dates else d.day == first.day)
        if freq == "YEARLY":
            return (d.year - first.year) % every == 0 and (months or d.month == first.month) and (nth if by else date if dates else d.day == first.day)
        return d == first
    while day <= last and (count is None or found < count):
        if fits(day) or day == first:
            found += 1
            yield day
        day += dt.timedelta(1)


def ics_days(source, first, last):
    """Every event in a calendar file as one row per day, in this server's own time zone."""
    events, out = ics_events(source), []
    moved = {(e.get("UID"), local_day(e["RECURRENCE-ID"])) for e in events if "RECURRENCE-ID" in e}
    for e in events:
        if e.get("STATUS", "").upper() == "CANCELLED":
            continue
        start, end = e["DTSTART"], e.get("DTEND")
        timed = isinstance(start, dt.datetime)
        length = end - start if end is not None and isinstance(end, dt.datetime) == timed else dt.timedelta(0 if timed else 1)
        skip = {local_day(x) for x in e["EXDATE"]}
        begin = start.date() if timed else start
        for day in rule_days(begin, e["RRULE"], last + dt.timedelta(1)) if "RRULE" in e and "RECURRENCE-ID" not in e else [begin]:
            if timed:
                a = dt.datetime.combine(day, start.timetz())
                b = a + length
                a, b = [(x.astimezone() if x.tzinfo else x).replace(tzinfo=None) for x in (a, b)]
            else:
                a, b = day, day + max(length, dt.timedelta(1)) - dt.timedelta(1)
            on = a.date() if timed else a
            if on in skip or ("RECURRENCE-ID" not in e and (e.get("UID"), on) in moved):
                continue
            final = min((b - dt.timedelta(minutes=1)).date() if timed and b > a else b.date() if timed else b, on + dt.timedelta(60))
            each = on
            while each <= final:
                if first <= each <= last:
                    out.append({"day": each.isoformat(), "title": (e.get("SUMMARY") or "Busy")[:120],
                                "start": a.strftime("%H:%M") if timed and each == on else None,
                                "finish": b.strftime("%H:%M") if timed and each == on == final and b > a else None,
                                "place": (e.get("LOCATION") or "")[:120] or None, "notes": (e.get("DESCRIPTION") or "")[:500] or None})
                each += dt.timedelta(1)
    return out


def local_day(value):
    if isinstance(value, dt.datetime):
        return (value.astimezone() if value.tzinfo else value).date()
    return value


# -- events in plain email
MONTH_WORDS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def find_when(words, today):
    """The first upcoming date in some text, and a start and end time near it. None if there isn't one."""
    pattern = (r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d\d))?\b"
               r"|\b(\d{1,2})/(\d{1,2})(?:/(20\d\d|\d\d))?\b")
    for m in re.finditer(pattern, words, re.I):
        month = MONTH_WORDS.index(m[1][:3].lower()) + 1 if m[1] else int(m[4])
        year = m[3] or m[6]
        try:
            day = dt.date((int(year) + (2000 if int(year) < 100 else 0)) if year else today.year, month, int(m[2] or m[5]))
        except ValueError:
            continue
        if not year and day < today:
            day = day.replace(year=today.year + 1) if (today - day).days > 200 else day
        if not today <= day <= today + dt.timedelta(400):
            continue
        near = words[max(0, m.start() - 60):m.end() + 120]
        times = [(int(h) % 12 + (12 if half.lower().startswith("p") else 0), int(n or 0)) for h, n, half in
                 re.findall(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap])\.?m\b", near, re.I)]
        start, finish = ["%02d:%02d" % t for t in times[:1]] or [None], ["%02d:%02d" % t for t in times[1:2]] or [None]
        return day, start[0], finish[0] if finish[0] and start[0] and finish[0] > start[0] else None
    return None


def read_mail(raw, today):
    """Events in one email: from an attached invitation if there is one, otherwise from the words."""
    mail = email.message_from_bytes(raw, policy=email.policy.default)
    subject, words, out = str(mail.get("Subject") or "Email").strip(), "", []
    for part in mail.walk():
        if part.is_multipart():
            continue
        kind = part.get_content_type()
        try:
            if kind == "text/calendar" or str(part.get_filename() or "").lower().endswith(".ics"):
                body = part.get_payload(decode=True).decode("utf-8", "replace")
                out += ics_days(body, today, today + dt.timedelta(400))[:10]
            elif kind == "text/plain" and not words:
                words = part.get_content()
            elif kind == "text/html" and not words:
                words = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script).*?</\1>", " ", part.get_content())))
        except (LookupError, ValueError, AttributeError):
            continue
    if not out:
        when = find_when(subject + "\n" + words[:20000], today)
        if when:
            title = re.sub(r"^((re|fwd?|fw)\s*:\s*)+", "", subject, flags=re.I)
            out = [{"title": title[:80], "day": when[0].isoformat(), "start": when[1], "finish": when[2], "place": None}]
    sender = email.utils.parseaddr(str(mail.get("From") or ""))
    return [dict(e, source=(sender[0] or sender[1])[:60]) for e in out]


def miles_between(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, a + b)
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def frost_dates(days, lows):
    """Typical last spring and first fall frost: the middle date over the years, from daily low temperatures."""
    spring, fall = {}, {}
    for day, low in zip(days, lows):
        if low is None or low > 32:
            continue
        year, rest = day[:4], day[5:]
        if rest < "07-15":
            spring[year] = max(rest, spring.get(year, ""))
        elif year not in fall:
            fall[year] = rest
    middle = lambda found: sorted(found)[len(found) // 2] if len(found) >= 3 else None
    return {"last": middle(spring.values()), "first": middle(fall.values())}


BADGES = [("first", "⭐", "First star", "stars", 4), ("ten", "🌟", "10 stars earned", "stars", 40), ("fifty", "💫", "50 stars earned", "stars", 200),
          ("hundred", "🏆", "100 stars earned", "stars", 400), ("mega", "👑", "250 stars earned", "stars", 1000),
          ("chores10", "🧹", "10 chores done", "chores", 10), ("chores50", "💪", "50 chores done", "chores", 50),
          ("chores200", "🦸", "200 chores done", "chores", 200), ("streak3", "🔥", "3 days in a row", "streak", 3),
          ("streak7", "🚀", "7 days in a row", "streak", 7), ("streak30", "🌈", "30 days in a row", "streak", 30),
          ("quests5", "🗺️", "5 up for grabs", "quests", 5), ("team", "🤝", "Team player", "team", 3)]
PRESS = {"light": "toggle", "switch": "toggle", "fan": "toggle", "input_boolean": "toggle", "cover": "toggle", "lock": None,
         "scene": "turn_on", "script": "turn_on", "media_player": "media_play_pause"}


def recipe_in(page):
    """Finds a schema.org Recipe in a web page."""
    def plain(value):
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(str(value or ""))))).strip()

    def hunt(node):
        for item in node if isinstance(node, list) else [node]:
            if isinstance(item, dict):
                kind = item.get("@type")
                if "Recipe" in (kind if isinstance(kind, list) else [kind]):
                    return item
                inner = hunt(item.get("@graph") or item.get("mainEntity") or [])
                if inner:
                    return inner

    def steps(node):
        out = []
        for item in node if isinstance(node, list) else [node]:
            if isinstance(item, dict):
                out += steps(item["itemListElement"]) if item.get("itemListElement") else [plain(item.get("text") or item.get("name"))]
            else:
                out += [plain(x) for x in re.split(r"\n+|</(?:li|p)>", str(item or ""))]
        return [x for x in out if x]

    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            r = hunt(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue
        if not r or not plain(r.get("name")):
            continue
        took = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?.*", str(r.get("totalTime") or r.get("cookTime") or ""))
        minutes = sum(int(n or 0) * k for n, k in zip(took.groups(), (1440, 60, 1))) if took else 0
        serves = re.search(r"\d+", str(r.get("recipeYield") or ""))
        stuff = r.get("recipeIngredient") or r.get("ingredients") or []
        return {"title": plain(r["name"])[:80], "ingredients": "\n".join(filter(None, map(plain, stuff if isinstance(stuff, list) else [stuff])))[:4000],
                "steps": "\n".join(steps(r.get("recipeInstructions")))[:8000], "minutes": minutes if 0 < minutes <= 2880 else None,
                "serves": int(serves[0]) if serves and 0 < int(serves[0]) <= 100 else None}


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
        self.net = threading.Event()
        self.home = {"ok": None, "states": {}}
        self.badge_memo = {}
        self.album = os.path.join(folder, "album")
        os.makedirs(self.album, exist_ok=True)
        self.scenes = os.path.join(folder, "scenes")
        os.makedirs(self.scenes, exist_ok=True)
        self.celebrations = os.path.join(folder, "celebrations")
        os.makedirs(self.celebrations, exist_ok=True)
        self.wake = threading.Event()
        self.fails = {}
        self.wall_seq = 0
        self.wall_cmd = None  # the latest thing a phone told the wall to do
        self.quiet = False  # no phone alerts while bringing in a whole calendar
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
        if self.get("schoolLabels") is None:
            with self.db:
                for name, icon, color in [("Early dismissal", "🏫", "#d9861a"), ("No school", "🎉", "#7a5bc7")]:
                    self.db.execute("INSERT INTO labels(name,icon,color,banner) VALUES(?,?,?,1)", (name, icon, color))
                self.put("schoolLabels", "1")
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
    def events_between(self, first, last, me=None):
        """Private events only go to the parent they belong to, never to the wall."""
        out = []
        for row in self.rows("SELECT d.rowid AS n,d.*,f.person,f.name AS feed_name FROM feed_days d JOIN feeds f ON f.id=d.feed "
                             "WHERE f.active=1 AND d.day BETWEEN ? AND ?", first.isoformat(), last.isoformat()):
            out.append(feed_event(row))
        for ev in self.rows("SELECT * FROM events WHERE day<=? AND (repeat IS NOT NULL OR day>=?) AND (private IS NULL OR private=?)",
                            last.isoformat(), first.isoformat(), me or 0):
            self.ready(ev)
            for day in event_days(ev, first):
                if day > last:
                    break
                out.append(dict(ev, on=day.isoformat()))
        return sorted(out, key=lambda e: (e["on"], e["start"] or "", e["title"]))

    def ready(self, ev):
        """Everyone together counts as the family. A family event keeps including everyone, even people added later."""
        ev["people"], all_of_us = people_of(ev), [p["id"] for p in self.rows("SELECT id FROM people WHERE active=1 ORDER BY id")]
        ev["family"] = len(all_of_us) > 1 and (bool(ev.get("family")) or set(ev["people"]) >= set(all_of_us))
        if ev["family"]:
            ev["people"] = all_of_us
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

    def family_face(self):
        """The color and picture for things the whole family does together. Looks like a person to the pages, with id 0."""
        return {"id": 0, "name": "Family", "color": self.get("familyColor") or "#d9861a", "photo": (self.get("familyPhoto") or "")[:8] or None}

    def countdowns(self, today, me=None):
        out = []
        for ev in self.rows("SELECT * FROM events WHERE countdown=1 AND (repeat IS NOT NULL OR day>=?) "
                            "AND (private IS NULL OR private=?)", today.isoformat(), me or 0):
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
        weekday = (dt.date.fromisoformat(today).weekday() + 2) % 7 or 7  # Sunday is 1, as SQL counts letters
        quests = self.rows("SELECT id,title,icon,quarters,kind,team FROM quests WHERE active=1 AND ((kind='always' AND substr(COALESCE(days,'1111111'),?,1)='1') OR id IN "
                           "(SELECT quest FROM quest_days WHERE day=?) OR (kind='once' AND id NOT IN "
                           "(SELECT quest FROM quest_log WHERE done=1 AND day<?))) ORDER BY kind='once' DESC,kind,id", weekday, today, today)
        for q in quests:
            q["who"] = self.rows("SELECT person,done FROM quest_log WHERE day=? AND quest=?", today, q["id"])
        return quests

    def task(self, c, today):
        """Adds whether a routine or chore should show today, and whether it's done."""
        due = latest_due(c, today)
        done = self.one("SELECT at,pending FROM done WHERE chore=? AND day=?", c["id"], due.isoformat()) if due else None
        now = today.isoformat()
        c["due"] = due and due.isoformat()
        c["done"] = done is not None
        c["pending"] = bool(done and done["pending"])
        c["today"] = due == today or bool(due and (not done or done["at"] == now))
        c["over"] = c["repeat"] == "once" and c["done"] and not c["today"]
        c["next"] = next_due(c, today)
        return c

    def state(self, first, last, parent):
        now, me = dt.datetime.now(), parent["id"] if isinstance(parent, dict) else None
        today = now.date().isoformat()
        people = self.rows("SELECT id,name,color,kid,COALESCE(pics,0) AS pics,goal,cheer,substr(photo,1,8) AS photo,pin IS NOT NULL AS hasPin%s FROM people WHERE active=1 ORDER BY kid DESC,id"
                           % (",topic,seen" if parent else ""))
        for p in people:
            p["balance"] = self.balance(p["id"])
            p["badges"] = self.badges(p["id"], now.date()) if p["kid"] else []
        chores = [self.task(c, now.date()) for c in self.rows("SELECT * FROM chores WHERE active=1 ORDER BY id")]
        chores = [dict(c, ringing=self.ringing(c, now)) for c in chores if not c["over"]]
        return {"now": now.isoformat(timespec="seconds"), "people": people, "chores": chores,
                "rewards": self.rows("SELECT id,title,quarters FROM rewards WHERE active=1 ORDER BY quarters"),
                "requests": self.rows("SELECT * FROM requests WHERE status='pending' ORDER BY id"),
                "events": self.events_between(first, last, me), "countdowns": self.countdowns(now.date(), me),
                "banners": self.banners(now), **self.extras(now, first, last, parent),
                "labels": self.rows("SELECT id,name,icon,color,COALESCE(banner,0) AS banner FROM labels WHERE active=1 ORDER BY id"),
                "quests": self.quests_today(today),
                "allQuests": self.rows("SELECT id,title,icon,quarters,kind,team,days FROM quests WHERE active=1 "
                                       "AND NOT (kind='once' AND id IN (SELECT quest FROM quest_log WHERE done=1 AND day<?)) "
                                       "ORDER BY kind,id", today) if parent else [],
                "recipes": self.rows("SELECT id,title,icon,serves,minutes,category,dinner,(SELECT ROUND(AVG(score),1) FROM ratings WHERE recipe=r.id) AS rating,"
                                     "(SELECT MAX(day) FROM meals WHERE recipe=r.id AND day<=?) AS last FROM recipes r "
                                     "WHERE active=1 ORDER BY title COLLATE NOCASE", today),
                "effects": self.get("effects") != "0", "backdrop": self.get("backdrop") != "0",
                "scenes": self.scenes_here(), "sceneTotal": len(SCENES),
                "celebrations": self.rows("SELECT id,person,ext FROM celebrations WHERE active=1 ORDER BY person,id") if parent else [],
                "timers": [{"id": t["id"], "name": t["name"], "left": round(t["ends"] - time.time(), 1)}
                           for t in self.rows("SELECT * FROM timers WHERE ends>? ORDER BY ends", time.time() - 600)],
                "shopping": self.rows("SELECT id,title,done FROM shopping ORDER BY done,id"),
                "weather": self.weather, "town": json.loads(self.get("place") or "{}").get("name"),
                "weatherFailed": self.weather_failed, "family": self.get("familyName") or "Our family", "familyFace": self.family_face(), "theme": self.get("theme") or "auto", "randomCount": self.random_count(),
                "version": self.version, "release": self.release,
                "pinSet": self.get("pin") is not None or any(p["hasPin"] for p in people if not p["kid"]),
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

    # -- the kids' own page
    def kid_in(self):
        """The kid a tablet is signed in as, or None. A kid's sign-in never opens anything meant for parents."""
        return self.one("SELECT p.* FROM sessions s JOIN people p ON p.id=s.person WHERE s.token=? AND p.active=1 AND p.kid=1", self.token)

    def kid_state(self):
        """Only what one kid needs: their own list, what's up for grabs, and their stars."""
        now, kid = dt.datetime.now(), self.kid_in()
        today = now.date().isoformat()
        kids = self.rows("SELECT id,name,color,substr(photo,1,8) AS photo,pin IS NOT NULL AS hasPin FROM people WHERE active=1 AND kid=1 ORDER BY id")
        out = {"now": now.isoformat(timespec="seconds"), "version": self.version, "theme": self.get("theme") or "auto", "weather": self.weather,
               "family": self.get("familyName") or "Our family", "familyFace": self.family_face(), "kids": kids, "kid": None}
        if not kid:
            return out
        chores = [self.task(c, now.date()) for c in self.rows("SELECT * FROM chores WHERE active=1 AND person=? ORDER BY id", kid["id"])]
        out["kid"] = {"id": kid["id"], "name": kid["name"], "color": kid["color"], "photo": (kid["photo"] or "")[:8] or None, "pics": kid["pics"] or 0,
                      "goal": kid["goal"], "cheer": kid["cheer"], "balance": self.balance(kid["id"]), "badges": self.badges(kid["id"], now.date())}
        out["chores"] = [dict({k: c[k] for k in ("id", "title", "icon", "quarters", "kind", "slot", "notes", "alert", "due", "done", "pending")},
                              ringing=self.ringing(c, now)) for c in chores if c["today"]]
        out["quests"] = self.quests_today(today)
        out["rewards"] = self.rows("SELECT id,title,quarters FROM rewards WHERE active=1 ORDER BY quarters")
        out["requests"] = self.rows("SELECT id,title,quarters FROM requests WHERE status='pending' AND person=? ORDER BY id", kid["id"])
        all_done = bool(out["chores"]) and all(c["done"] for c in out["chores"])
        out["allDone"] = all_done
        cid = None
        if all_done:
            with self.db:  # celebration_for remembers the day's pick; commit it (this is a read-only GET otherwise)
                cid = self.celebration_for(kid["id"], today)
        out["celebration"] = {"id": cid} if cid else None
        return out

    def do_kid_login(self, body):
        kid = self.person(body.get("person"), kid=True)
        if kid["pin"]:
            self.pin_matches(kid["pin"], body.get("pin"), kid["id"])
        return self.session(kid["id"])

    def do_kid(self, body):
        """Everything a kid's tablet can do. It always acts as that kid, whatever the message says."""
        kid, what = self.kid_in(), body.get("do")
        if not kid:
            raise Bad("Pick who you are first.", 401)
        if what == "logout":
            return self.do_logout({})
        if what == "toggle":
            if not self.one("SELECT 1 x FROM chores WHERE id=? AND person=? AND active=1", whole(body, "id", 1, 2 ** 53), kid["id"]):
                raise Bad("That one isn't on your list.")
            return self.do_toggle({"id": body["id"], "done": body.get("done")})
        if what == "request":
            return self.do_request({"person": kid["id"], "reward": body.get("reward")})
        if what == "goal":
            return self.do_goal({"person": kid["id"], "reward": body.get("reward")})
        if what != "quest":
            raise Bad("Unknown action.")
        quest = next((q for q in self.quests_today(dt.date.today().isoformat()) if q["id"] == body.get("id")), None)
        if quest and any(w["person"] != kid["id"] for w in quest["who"]):
            raise Bad("Someone else has that one.")
        send = {"id": body.get("id"), "step": body.get("step"), "person": kid["id"]}
        if send["step"] == "did":
            others = body.get("people") or []
            send["people"] = [kid["id"]] + (others if isinstance(others, list) else [])
        return self.do_quest(send)

    def do_kid_pin(self, body):
        """A parent sets or removes a kid's PIN, or signs their tablets out."""
        kid = self.person(body.get("person"), kid=True)
        if body.get("pin"):
            self.store_pin(kid["id"], body["pin"])
        elif not body.get("keep"):
            self.db.execute("UPDATE people SET pin=NULL WHERE id=?", (kid["id"],))
        self.fails.pop(kid["id"], None)
        self.db.execute("DELETE FROM sessions WHERE person=?", (kid["id"],))
        return {}

    def do_wall_control(self, body):
        """A parent's phone drives the wall: open a recipe or screen, move the calendar, scroll, or close.
        Held in memory, not the database. The wall reads it on its own quick poll."""
        kind = body.get("cmd")
        cmd = {"cmd": kind}
        if kind == "recipe":
            rid = whole(body, "id", 1, 2 ** 53)
            if not self.one("SELECT 1 x FROM recipes WHERE id=? AND active=1", rid):
                raise Bad("That recipe is gone.")
            cmd["id"] = rid
        elif kind == "open":
            if body.get("name") not in ("recipes", "meals", "shopping", "notes", "house", "timer", "weather"):
                raise Bad("Unknown screen.")
            cmd["name"] = body["name"]
        elif kind == "view":
            if body.get("name") not in ("week", "month"):
                raise Bad("Unknown view.")
            cmd["name"] = body["name"]
        elif kind == "move":
            if body.get("n") not in (-1, 0, 1):
                raise Bad("Unknown move.")
            cmd["n"] = body["n"]
        elif kind == "scroll":
            if body.get("dir") not in ("up", "down"):
                raise Bad("Unknown scroll.")
            cmd["dir"] = body["dir"]
        elif kind != "close":
            raise Bad("Unknown command.")
        self.wall_seq += 1
        self.wall_cmd = cmd
        return {"seq": self.wall_seq}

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
        was = self.one("SELECT quarters,shares,pending FROM done WHERE chore=? AND day=?", chore["id"], today)
        split = self.kids_in(body, 2) if want and "people" in body else None
        if was and (split or not want):
            shares = json.loads(was["shares"]) if was["shares"] else [[chore["person"], was["quarters"]]]
            if was["pending"]:
                shares = []  # nothing was paid out yet
            if any(self.balance(p) < n for p, n in shares):
                raise Bad("Those stars have already been spent.")
            self.db.execute("DELETE FROM done WHERE chore=? AND day=?", (chore["id"], today))
            for person, share in shares:
                if share:
                    self.log(person, -share, "Unchecked: " + chore["title"], "undo")
            was = None
        if want and not was:
            shares = [[p, share_of(worth, len(split))] for p in split] if split else [[chore["person"], worth]]
            wait = bool(worth and chore["check_it"] and not self.me)
            self.db.execute("INSERT INTO done(chore,day,quarters,at,shares,pending) VALUES(?,?,?,?,?,?)",
                            (chore["id"], today, worth, now.isoformat(), json.dumps(shares) if split else None, int(wait)))
            if worth and not self.me and (wait or self.get("tellDone") == "1"):
                self.tell_parents("Ready to check" if wait else "Chore done",
                                  "%s: %s" % (self.person(chore["person"])["name"], chore["title"]))
            for person, share in [] if wait else shares:
                if share:
                    self.log(person, share, chore["title"] + (" (together)" if split else ""), "task")
        return {}

    def do_check(self, body):
        """A parent says yes or not yet to a chore that needs checking."""
        chore, day = whole(body, "chore", 1, 2 ** 53), day_of(body.get("day")).isoformat()
        row = self.one("SELECT d.*,c.title,c.person FROM done d JOIN chores c ON c.id=d.chore WHERE d.chore=? AND d.day=? AND d.pending=1",
                       chore, day)
        if not row:
            raise Bad("That one was already handled.")
        if body.get("ok") is True:
            self.db.execute("UPDATE done SET pending=0 WHERE chore=? AND day=?", (chore, day))
            for person, share in json.loads(row["shares"]) if row["shares"] else [[row["person"], row["quarters"]]]:
                self.log(person, share, row["title"], "task")
        else:
            self.db.execute("DELETE FROM done WHERE chore=? AND day=?", (chore, day))
        return {}

    def tell_parents(self, title, message):
        for p in self.rows("SELECT topic FROM people WHERE active=1 AND kid=0 AND topic IS NOT NULL"):
            self.alert(p["topic"], title, message)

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
                    self.send_reminders(dt.datetime.now())
            except (sqlite3.Error, ValueError, KeyError, TypeError) as err:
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
        mine = self.me["id"] if self.me else 0
        rows = self.rows("SELECT * FROM events WHERE private IS NULL OR private=?", mine) + [feed_event(r) for r in self.rows(
            "SELECT d.rowid AS n,d.*,f.person,f.name AS feed_name FROM feed_days d JOIN feeds f ON f.id=d.feed WHERE f.active=1")]
        for ev in rows:
            if not ev.get("feed"):
                self.ready(ev)
            if label and label not in ev["labels"]:
                continue
            about = " ".join([ev["title"], ev["place"] or "", ev["notes"] or ""] + [people.get(p, "") for p in ev["people"]] + (["family"] if ev.get("family") else [])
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

    # -- everything the extra screens need
    def extras(self, now, first, last, parent):
        soon = (now.date() + dt.timedelta(3)).isoformat()
        out = {"notes": self.rows("SELECT * FROM notes ORDER BY id DESC LIMIT 40"),
               "lists": self.rows("SELECT id,name,icon FROM lists WHERE active=1 ORDER BY id"),
               "meals": self.rows("SELECT day,slot,title,recipe,start FROM meals WHERE day BETWEEN ? AND ? ORDER BY day,slot",
                                  first.isoformat(), last.isoformat()),
               "pantry": self.rows("SELECT id,title,spot,kind AS \"group\",qty,unit,low,expires,(expires IS NOT NULL AND expires<=?) AS soon,"
                                   "(low IS NOT NULL AND qty<=low) AS short FROM pantry WHERE active=1 ORDER BY spot,title COLLATE NOCASE", soon),
               "reminders": [dict(r, due=r["next"] <= now.isoformat(timespec="minutes")) for r in
                             self.rows("SELECT id,title,icon,hours,next FROM reminders WHERE active=1 ORDER BY next")],
               "album": [r["id"] for r in self.rows("SELECT id FROM album ORDER BY id")],
               "slideMinutes": int(self.get("slideMinutes") or 10), "waterLow": self.number("waterLow"), "tellDone": self.get("tellDone") == "1",
               "frost": json.loads(self.get("frost") or "{}").get("dates"), "water": self.water_check(now),
               "home": self.home_now(), "away": self.away_now()}
        items = self.rows("SELECT id,list,title,done FROM items ORDER BY id")
        for entry in out["lists"]:
            entry["items"] = [i for i in items if i["list"] == entry["id"]]
        if parent:
            out.update(checks=self.rows("SELECT d.chore,d.day,d.quarters,c.title,c.icon,c.person FROM done d JOIN chores c ON c.id=d.chore "
                                        "WHERE d.pending=1 ORDER BY d.day"),
                       feeds=self.rows("SELECT f.id,f.name,f.url,f.person,f.checked,f.error,(SELECT COUNT(*) FROM feed_days WHERE feed=f.id) AS n "
                                       "FROM feeds f WHERE active=1 ORDER BY id"),
                       found=self.rows("SELECT * FROM found ORDER BY day LIMIT 50"), mail=self.mail_now(), calendarKey=self.calendar_key(),
                       homeUrl=self.get("homeUrl") or "", tracking=self.tracking(), homeSet=self.get("homeSpot") is not None)
        return out

    def number(self, key):
        value = self.get(key)
        return int(value) if value else None

    def banners(self, now):
        """Early dismissal and the like: shown big on the day, and from 4pm the day before."""
        flags = {r["id"] for r in self.rows("SELECT id FROM labels WHERE active=1 AND banner=1")}
        last = now.date() + dt.timedelta(1 if now.hour >= 16 else 0)
        return [e for e in self.events_between(now.date(), last) if flags & set(e["labels"])] if flags else []

    def badges(self, person, today):
        """Worked out from the history, so they're always right. Remembered until something changes."""
        key = (self.one("SELECT MAX(id) n FROM ledger WHERE person=?", person)["n"], today)
        if self.badge_memo.get(person, (None,))[0] != key:
            c = lambda sql, *a: self.one(sql, person, *a)["n"] or 0
            days = [r["d"] for r in self.rows("SELECT DISTINCT substr(at,1,10) d FROM ledger WHERE person=? AND kind IN ('task','bonus') "
                                              "ORDER BY d", person)]
            best = run = 0
            for n, day in enumerate(days):
                run = run + 1 if n and (dt.date.fromisoformat(day) - dt.date.fromisoformat(days[n - 1])).days == 1 else 1
                best = max(best, run)
            have = {"stars": c("SELECT SUM(quarters) n FROM ledger WHERE person=? AND kind IN ('task','bonus','undo')"), "streak": best,
                    "chores": c("SELECT SUM(CASE kind WHEN 'task' THEN 1 WHEN 'undo' THEN -1 ELSE 0 END) n FROM ledger WHERE person=?"),
                    "quests": c("SELECT COUNT(*) n FROM ledger WHERE person=? AND kind='bonus'"),
                    "team": c("SELECT COUNT(*) n FROM ledger WHERE person=? AND (reason LIKE 'Team quest: %' OR reason LIKE '% (together)') AND kind<>'undo'")}
            self.badge_memo[person] = (key, [{"id": b[0], "icon": b[1], "name": b[2], "got": have[b[3]] >= b[4],
                                              "part": max(0, min(1, round(have[b[3]] / b[4], 2)))} for b in BADGES])
        return self.badge_memo[person][1]

    def do_goal(self, body):
        person = self.person(body.get("person"), kid=True)
        reward = body.get("reward")
        if reward is not None and not self.one("SELECT 1 x FROM rewards WHERE id=? AND active=1", reward):
            raise Bad("That reward is no longer on the list.")
        self.db.execute("UPDATE people SET goal=? WHERE id=?", (reward, person["id"]))
        return {}

    # -- message board and lists
    def do_note_add(self, body):
        if self.one("SELECT COUNT(*) n FROM notes")["n"] >= 40:
            raise Bad("The board is full. Take an old note down first.")
        author = self.me["id"] if self.me else self.person(body["person"])["id"] if body.get("person") else None
        words = text(body, "text", 300)
        self.db.execute("INSERT INTO notes(body,person,at) VALUES(?,?,?)", (words, author, dt.datetime.now().isoformat(" ", "minutes")))
        name = self.person(author)["name"] if author else "The family wall"
        for p in self.rows("SELECT id,topic FROM people WHERE active=1 AND topic IS NOT NULL"):
            if p["id"] != author:
                self.alert(p["topic"], "Note from " + name, words)
        return {}

    def do_note_delete(self, body):
        self.db.execute("DELETE FROM notes WHERE id=?", (whole(body, "id", 1, 2 ** 53),))
        return {}

    def do_item_add(self, body):
        entry = self.one("SELECT id FROM lists WHERE id=? AND active=1", body.get("list"))
        titles = body.get("titles")
        if not entry or not isinstance(titles, list) or not 0 < len(titles) <= 60:
            raise Bad("Nothing to add.")
        if self.one("SELECT COUNT(*) n FROM items WHERE list=?", entry["id"])["n"] > 240:
            raise Bad("That list is full.")
        for title in titles:
            self.db.execute("INSERT INTO items(list,title) VALUES(?,?)", (entry["id"], text({"t": title}, "t")))
        return {}

    def do_item_check(self, body):
        self.db.execute("UPDATE items SET done=? WHERE id=?", (int(body.get("done") is True), whole(body, "id", 1, 2 ** 53)))
        return {}

    def do_item_delete(self, body):
        self.db.execute("DELETE FROM items WHERE id=?", (whole(body, "id", 1, 2 ** 53),))
        return {}

    def do_items_reset(self, body):
        self.db.execute("UPDATE items SET done=0 WHERE list=?", (whole(body, "list", 1, 2 ** 53),))
        return {}

    # -- meals and pantry
    def do_meal_set(self, body):
        day, slot = day_of(body.get("day")).isoformat(), body.get("slot", "dinner")
        if slot not in ("breakfast", "lunch", "dinner"):
            raise Bad("Pick breakfast, lunch or dinner.")
        self.db.execute("DELETE FROM meals WHERE day=? AND slot=?", (day, slot))
        recipe = self.one("SELECT id,title FROM recipes WHERE id=? AND active=1", body["recipe"]) if body.get("recipe") else None
        title = extra(body, "title", 80) or (recipe and recipe["title"])
        if title:
            self.db.execute("INSERT INTO meals(day,slot,title,recipe,start,told) VALUES(?,?,?,?,?,0)",
                            (day, slot, title, recipe and recipe["id"], clock_of(body, "start")))
        return {}

    def do_meals_shop(self, body):
        """Puts the ingredients for every planned recipe on the shopping list, leaving out what the pantry has."""
        first = day_of(body.get("from"))
        have = [r["title"].lower() for r in self.rows("SELECT title FROM pantry WHERE active=1 AND qty>0")]
        items = []
        for r in self.rows("SELECT ingredients FROM recipes WHERE id IN (SELECT recipe FROM meals WHERE day BETWEEN ? AND ?)",
                           first.isoformat(), (first + dt.timedelta(6)).isoformat()):
            items += [x.strip() for x in (r["ingredients"] or "").split("\n") if x.strip() and not x.strip().endswith(":")]  # "Sauce:" is a heading
        items = [i for i in items if not any(re.search(r"\b%s\b" % re.escape(h), i.lower()) for h in have)]
        if not items:
            return {"added": 0}
        return self.do_shop_many({"items": items[:300]})

    def do_rate(self, body):
        recipe = self.one("SELECT id FROM recipes WHERE id=? AND active=1", body.get("recipe"))
        if not recipe:
            raise Bad("That recipe was removed.")
        self.db.execute("INSERT OR REPLACE INTO ratings VALUES(?,?,?)",
                        (recipe["id"], self.person(body.get("person"))["id"], whole(body, "score", 1, 10)))
        return {}

    def do_pantry_use(self, body):
        item = self.one("SELECT * FROM pantry WHERE id=? AND active=1", body.get("id"))
        if not item:
            raise Bad("That's no longer in the pantry list.")
        qty = amount(body, "qty")
        self.db.execute("UPDATE pantry SET qty=?, active=? WHERE id=?", (qty, int(qty > 0 or item["low"] is not None), item["id"]))
        if item["low"] is not None and qty <= item["low"] < item["qty"]:  # just ran low
            return dict(self.do_shop_many({"items": [item["title"]]}), low=True)
        return {}

    def net_barcode(self, body):
        """Names a barcode: from what this family has scanned before, otherwise from the free Open Food Facts database."""
        code = body.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6,14}", code):
            raise Bad("That barcode couldn't be read. Try again a little closer.")
        with self.lock:
            known = self.one("SELECT title FROM products WHERE code=?", code)
        if known:
            return {"title": known["title"]}
        try:
            item = fetch_json("https://world.openfoodfacts.org/api/v2/product/%s.json?fields=product_name,brands,quantity" % code).get("product") or {}
            name = " ".join(x for x in ((item.get("brands") or "").split(",")[0], item.get("product_name")) if x)
            return {"title": name[:80]}
        except (OSError, ValueError, AttributeError):
            return {"title": ""}

    def do_barcode_name(self, body):
        code = body.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6,14}", code):
            raise Bad("That barcode isn't valid.")
        self.db.execute("INSERT OR REPLACE INTO products VALUES(?,?)", (code, text(body, "title")))
        return {}

    def net_recipe_link(self, body):
        """Reads the recipe details most cooking sites include for search engines."""
        url = text(body, "url", 500)
        if not re.match(r"https?://", url):
            raise Bad("Paste the whole address, starting with https://")
        try:
            page = fetch_raw(url, 4000000).decode("utf-8", "replace")
        except (OSError, ValueError):
            raise Bad("That page couldn't be opened. Some sites block this. You can still type the recipe in.", 502)
        found = recipe_in(page)
        if not found:
            raise Bad("There's no recipe this app can read on that page. You can still type it in.")
        return {"recipe": dict(found, link=url)}

    # -- reminders
    def do_reminder_done(self, body):
        r = self.one("SELECT * FROM reminders WHERE id=? AND active=1", body.get("id"))
        if not r:
            raise Bad("That reminder was removed.")
        if r["hours"]:
            following = dt.datetime.now() + dt.timedelta(hours=r["hours"])
            self.db.execute("UPDATE reminders SET next=?, told=0 WHERE id=?", (following.isoformat(timespec="minutes"), r["id"]))
        else:
            self.db.execute("UPDATE reminders SET active=0 WHERE id=?", (r["id"],))
        return {}

    def do_reminder_later(self, body):
        later = dt.datetime.now() + dt.timedelta(minutes=whole(body, "minutes", 1, 1440))
        self.db.execute("UPDATE reminders SET next=?, told=0 WHERE id=?", (later.isoformat(timespec="minutes"), whole(body, "id", 1, 2 ** 53)))
        return {}

    def water_check(self, now):
        """The coldest hour in the next 18, when it's at or below the livestock water setting."""
        limit = self.number("waterLow")
        if limit is None or not self.weather:
            return None
        first, last = [t.isoformat(timespec="minutes") for t in (now - dt.timedelta(hours=1), now + dt.timedelta(hours=18))]
        temps = [h["temp"] for h in self.weather["hours"] if first <= h["t"] <= last]
        return round(min(temps)) if temps and min(temps) <= limit else None

    def once_today(self, key, today):
        if self.get("told:" + key) == today:
            return False
        self.put("told:" + key, today)
        return True

    def send_reminders(self, now):
        stamp, today = now.isoformat(timespec="minutes"), now.date().isoformat()
        for r in self.rows("SELECT * FROM reminders WHERE active=1 AND COALESCE(told,0)=0 AND next<=?", stamp):
            self.db.execute("UPDATE reminders SET told=1 WHERE id=?", (r["id"],))
            self.tell_parents("Reminder", r["title"])
        for m in self.rows("SELECT * FROM meals WHERE day=? AND start IS NOT NULL AND COALESCE(told,0)=0 AND start<=?", today, stamp[11:]):
            self.db.execute("UPDATE meals SET told=1 WHERE day=? AND slot=?", (m["day"], m["slot"]))
            self.tell_parents("Time to start " + m["slot"], m["title"])
        for ev in self.rows("SELECT * FROM events WHERE remind IS NOT NULL"):
            day = next(event_days(ev, now.date()), None)
            for on in [day] if day else []:
                at = dt.datetime.combine(on, dt.time.fromisoformat(ev["start"] or "08:00"))
                if at - dt.timedelta(minutes=ev["remind"]) <= now <= at and ev["told"] != on.isoformat():
                    self.db.execute("UPDATE events SET told=? WHERE id=?", (on.isoformat(), ev["id"]))
                    who = [ev["private"]] if ev["private"] else people_of(ev)
                    left = round((at - now).total_seconds() / 60)
                    soon = "now" if left < 1 else "in %d minutes" % left if left < 90 else "in %d hours" % round(left / 60) if left < 1440 else "tomorrow"
                    for p in self.rows("SELECT id,topic FROM people WHERE active=1 AND topic IS NOT NULL AND kid=0 OR id IN (%s) AND topic IS NOT NULL"
                                       % ",".join(map(str, who or [0]))):
                        if not who or p["id"] in who or not any(self.one("SELECT 1 x FROM people WHERE id=? AND topic IS NOT NULL", w) for w in who):
                            self.alert(p["topic"], ev["title"], "Starts " + soon + (" at " + ev["place"] if ev["place"] else ""))
        cold = self.water_check(now)
        if cold is not None and now.hour in (6, 7, 8, 16, 17, 18, 19) and self.once_today("water" + ("am" if now.hour < 12 else "pm"), today):
            self.tell_parents("Check the livestock water", "It will get down to %d degrees." % cold)
        if now.hour == 9 and self.once_today("pantry", today):
            soon = [r["title"] for r in self.rows("SELECT title FROM pantry WHERE active=1 AND qty>0 AND expires IS NOT NULL AND expires<=?",
                                                  (now.date() + dt.timedelta(1)).isoformat())]
            if soon:
                self.tell_parents("Use these up", ", ".join(soon[:12]))

    def check_frost(self, place):
        saved = json.loads(self.get_safe("frost") or "{}")
        now = dt.date.today()
        if saved.get("place") == place and saved.get("month") == now.isoformat()[:7]:
            return
        raw = fetch_json("https://archive-api.open-meteo.com/v1/archive?" + urlencode({
            "latitude": place["lat"], "longitude": place["lon"], "start_date": "%d-01-01" % (now.year - 10), "end_date": "%d-12-31" % (now.year - 1),
            "daily": "temperature_2m_min", "temperature_unit": "fahrenheit", "timezone": "auto"}))
        dates = frost_dates(raw["daily"]["time"], raw["daily"]["temperature_2m_min"])
        with self.lock, self.db:
            self.put("frost", json.dumps({"place": place, "month": now.isoformat()[:7], "dates": dates}))

    # -- family photos for the slideshow
    def do_album_add(self, body):
        try:
            raw = base64.b64decode(body.get("data"), validate=True)
        except (TypeError, ValueError):
            raw = b""
        if not raw.startswith(b"\xff\xd8\xff"):
            raise Bad("That picture couldn't be read.")
        if self.one("SELECT COUNT(*) n FROM album")["n"] >= 500:
            raise Bad("That's 500 photos. Remove some first.")
        photo = self.db.execute("INSERT INTO album(at) VALUES(?)", (dt.datetime.now().isoformat(" ", "seconds"),)).lastrowid
        with open(os.path.join(self.album, "%d.jpg" % photo), "wb") as f:
            f.write(raw)
        return {}

    def do_album_delete(self, body):
        photo = whole(body, "id", 1, 2 ** 40)
        self.db.execute("DELETE FROM album WHERE id=?", (photo,))
        try:
            os.remove(os.path.join(self.album, "%d.jpg" % photo))
        except OSError:
            pass
        return {}

    def do_celebration_add(self, body):
        """A parent adds one celebration picture to a kid's own pool. The animated WebP (or a PNG) is
        kept on the server's disk, never in the public code."""
        kid = self.person(body.get("person"), kid=True)
        ext = (body.get("ext") or "").lower()
        if ext not in ("webp", "png"):
            raise Bad("Use a WebP or PNG picture.")
        try:
            raw = base64.b64decode(body.get("data"), validate=True)
        except (TypeError, ValueError):
            raw = b""
        good = (ext == "webp" and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP") or (ext == "png" and raw[:8] == b"\x89PNG\r\n\x1a\n")
        if not good or not 0 < len(raw) <= 5_000_000:
            raise Bad("That picture couldn't be read.")
        if self.one("SELECT COUNT(*) n FROM celebrations WHERE person=? AND active=1", kid["id"])["n"] >= 60:
            raise Bad("That's plenty of celebrations. Remove some first.")
        cid = self.db.execute("INSERT INTO celebrations(person,ext,at) VALUES(?,?,?)",
                              (kid["id"], ext, dt.datetime.now().isoformat(" ", "seconds"))).lastrowid
        with open(os.path.join(self.celebrations, "%d.%s" % (cid, ext)), "wb") as f:
            f.write(raw)
        return {"id": cid}

    def do_celebration_remove(self, body):
        cid = whole(body, "id", 1, 2 ** 40)
        row = self.one("SELECT ext FROM celebrations WHERE id=?", cid)
        self.db.execute("DELETE FROM celebrations WHERE id=?", (cid,))
        if row:
            try:
                os.remove(os.path.join(self.celebrations, "%d.%s" % (cid, row["ext"])))
            except OSError:
                pass
        return {}

    def all_done_today(self, person_id, today):
        """True when this person has at least one chore due today and every one of them is done."""
        marks = [bool(t["done"]) for t in (self.task(c, today) for c in self.rows("SELECT * FROM chores WHERE active=1 AND person=?", person_id)) if t["today"]]
        return bool(marks) and all(marks)

    def celebration_for(self, person_id, day):
        """This kid's celebration for the day: random from their own pool, but never the same as the
        previous day's pick. Chosen once a day and remembered, so the same day keeps the same one.
        Writes the remembered pick but does not commit; the caller's transaction does."""
        pool = [r["id"] for r in self.rows("SELECT id FROM celebrations WHERE active=1 AND person=? ORDER BY id", person_id)]
        if not pool:
            return None
        key = "celebration:%d" % person_id
        saved = json.loads(self.get(key) or "null") or {}
        if saved.get("day") == day and saved.get("id") in pool:
            return saved["id"]
        choices = [i for i in pool if i != saved.get("id")] or pool
        pick = random.choice(choices)
        self.put(key, json.dumps({"id": pick, "day": day}))
        return pick

    # -- other calendars
    def calendar_key(self):
        key = self.get("calendarKey")
        if not key:
            key = secrets.token_urlsafe(24)
            with self.db:
                self.put("calendarKey", key)
        return key

    def calendar_file(self, key):
        """This calendar for a phone's own calendar app to subscribe to. Private events stay out."""
        if not hmac.compare_digest(key, self.get("calendarKey") or ""):
            return None
        clean = lambda s: re.sub(r"([,;\\])", r"\\\1", s).replace("\n", "\\n")
        out, today = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Family Wall//EN", "X-WR-CALNAME:" + clean(self.get("familyName") or "Family Wall")], dt.date.today()
        for e in self.events_between(today - dt.timedelta(30), today + dt.timedelta(365)):
            if e.get("feed"):
                continue
            day = e["on"].replace("-", "")
            out += ["BEGIN:VEVENT", "UID:%s-%s@familywall" % (e["id"], day), "DTSTAMP:%sT000000Z" % day, "SUMMARY:" + clean(e["title"])]
            if e["start"]:
                out += ["DTSTART:%sT%s00" % (day, e["start"].replace(":", ""))] + (["DTEND:%sT%s00" % (day, e["finish"].replace(":", ""))] if e["finish"] else [])
            else:
                out += ["DTSTART;VALUE=DATE:" + day]
            out += ["LOCATION:" + clean(e["place"])] if e["place"] else []
            out += ["END:VEVENT"]
        return "\r\n".join(out + ["END:VCALENDAR", ""]).encode()

    def refresh_feeds(self):
        today = dt.date.today()
        with self.lock:
            feeds = self.rows("SELECT * FROM feeds WHERE active=1")
        for f in feeds:
            days, error = None, None
            try:
                source = fetch_raw(f["url"], 8000000).decode("utf-8", "replace")
                if "BEGIN:VCALENDAR" not in source:
                    raise ValueError("That address isn't a calendar.")
                days = ics_days(source, today - dt.timedelta(60), today + dt.timedelta(400))
            except (OSError, ValueError, KeyError, TypeError, OverflowError) as err:
                error = str(err)[:160] or "It couldn't be read."
            with self.lock, self.db:
                if days is not None:
                    self.db.execute("DELETE FROM feed_days WHERE feed=?", (f["id"],))
                    self.db.executemany("INSERT INTO feed_days(feed,day,title,start,finish,place,notes) VALUES(?,?,?,?,?,?,?)",
                                        [(f["id"], d["day"], d["title"], d["start"], d["finish"], d["place"], d["notes"]) for d in days[:8000]])
                self.db.execute("UPDATE feeds SET checked=?, error=? WHERE id=?", (dt.datetime.now().isoformat(" ", "minutes"), error, f["id"]))

    # -- events found in email. Nothing is added until a parent says so.
    def mail_now(self):
        saved = json.loads(self.get("mail") or "{}")
        return {"user": saved.get("user", ""), "host": saved.get("host", ""), "on": bool(saved), "checked": self.get("mailChecked"), "error": self.get("mailError")}

    def do_mail_set(self, body):
        if not body.get("user"):
            for key in ("mail", "mailChecked", "mailError", "mailLast"):
                self.db.execute("DELETE FROM settings WHERE key=?", (key,))
            return {}
        host = text(body, "host", 120)
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            raise Bad("That mail server name isn't valid.")
        saved = json.loads(self.get("mail") or "{}")
        password = extra(body, "password", 200) or saved.get("password")
        if not password:
            raise Bad("Enter the app password.")
        self.put("mail", json.dumps({"user": text(body, "user", 120), "host": host, "password": password}))
        self.db.execute("DELETE FROM settings WHERE key IN ('mailError','mailLast')")
        self.net.set()
        return {}

    def do_found_done(self, body):
        self.db.execute("DELETE FROM found WHERE id=?", (whole(body, "id", 1, 2 ** 53),))
        return {}

    def refresh_mail(self):
        saved = json.loads(self.get_safe("mail") or "{}")
        if not saved:
            return
        last, error, found, newest = int(self.get_safe("mailLast") or 0), "", [], 0
        try:
            box = imaplib.IMAP4_SSL(saved["host"], timeout=30)
            try:
                box.login(saved["user"], saved["password"])
                box.select("INBOX", readonly=True)
                since = (dt.date.today() - dt.timedelta(7)).strftime("%d-%b-%Y")
                ids = [int(n) for n in (box.uid("search", None, "SINCE", since)[1][0] or b"").split()]
                newest = max(ids + [last])
                for uid in [n for n in ids if n > last][-40:]:
                    data = box.uid("fetch", str(uid), "(BODY.PEEK[]<0.3000000>)")[1]
                    if data and isinstance(data[0], tuple):
                        found += read_mail(data[0][1], dt.date.today())
            finally:
                box.logout()
        except (OSError, imaplib.IMAP4.error, ValueError, IndexError) as err:
            error = "Couldn't sign in or read the inbox. (%s)" % str(err)[:120]
        with self.lock, self.db:
            if self.get("mail") != json.dumps(saved):
                return
            for e in found:
                if not self.one("SELECT 1 x FROM found WHERE title=? AND day=?", e["title"], e["day"]) \
                        and not self.one("SELECT 1 x FROM events WHERE title=? AND day=?", e["title"], e["day"]):
                    self.db.execute("INSERT INTO found(title,day,start,finish,place,source,at) VALUES(?,?,?,?,?,?,?)",
                                    (e["title"], e["day"], e["start"], e["finish"], e.get("place"), e["source"], dt.datetime.now().isoformat(" ", "minutes")))
                    self.tell_parents("Found in email", "%s on %s. Open Family Wall to add it." % (e["title"], e["day"]))
            self.put("mailChecked", dt.datetime.now().isoformat(" ", "minutes"))
            self.put("mailError", error)
            if newest:
                self.put("mailLast", str(newest))

    # -- smart home, through Home Assistant
    def home_items(self):
        return json.loads(self.get("homeItems") or "[]")

    def home_now(self):
        if not self.get("homeUrl"):
            return None
        out = []
        for item in self.home_items():
            now = self.home["states"].get(item["id"]) or {}
            value = now.get("state", "unavailable")
            try:
                number = float(value)
                off = (item.get("low") is not None and number < item["low"]) or (item.get("high") is not None and number > item["high"])
            except ValueError:
                off = False
            domain = item["id"].split(".")[0]
            out.append(dict(item, state=value, unit=now.get("unit"), domain=domain, wrong=off, press=bool(PRESS.get(domain))))
        return {"ok": self.home["ok"], "items": out}

    def do_home_set(self, body):
        url, token = extra(body, "url", 200), extra(body, "token", 500)
        if not url:
            for key in ("homeUrl", "homeToken", "homeItems"):
                self.db.execute("DELETE FROM settings WHERE key=?", (key,))
            return {}
        if not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?/?", url):
            raise Bad("The address should look like http://10.0.0.80:8123")
        self.put("homeUrl", url.rstrip("/"))
        if token:
            self.put("homeToken", token)
        elif not self.get("homeToken"):
            raise Bad("Paste the access token too.")
        self.net.set()
        return {}

    def ask_home(self, path, body=None):
        with self.lock:
            url, token = self.get("homeUrl"), self.get("homeToken")
        if not url:
            raise ValueError("not set up")
        data = json.dumps(body).encode() if body is not None else None
        with urlopen(Request(url + path, data, {"Authorization": "Bearer " + token, "Content-Type": "application/json"}), timeout=10) as res:
            return json.loads(res.read(8000000) or b"[]")

    def net_home_list(self, body):
        try:
            states = self.ask_home("/api/states")
        except (OSError, ValueError) as err:
            raise Bad("Couldn't reach Home Assistant. Check the address and token. (%s)" % str(err)[:80], 502)
        keep = set(PRESS) | {"sensor", "binary_sensor", "climate", "person"}
        return {"items": [{"id": s["entity_id"], "name": s.get("attributes", {}).get("friendly_name") or s["entity_id"],
                           "state": str(s["state"])[:30] + (" " + s["attributes"]["unit_of_measurement"] if s.get("attributes", {}).get("unit_of_measurement") else "")}
                          for s in states if s["entity_id"].split(".")[0] in keep][:1500]}

    def do_home_items(self, body):
        items = body.get("items")
        if not isinstance(items, list) or len(items) > 40:
            raise Bad("Pick up to 40.")
        clean = []
        for i in items:
            if not isinstance(i, dict) or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", str(i.get("id"))):
                raise Bad("That device isn't valid.")
            limits = {k: i[k] for k in ("low", "high") if isinstance(i.get(k), (int, float)) and not isinstance(i.get(k), bool)}
            clean.append(dict(limits, id=i["id"], name=text(i, "name", 40)))
        self.put("homeItems", json.dumps(clean))
        self.net.set()
        return {}

    def may_press(self, body, me):
        domain = str(body.get("id")).split(".")[0]
        if not any(i["id"] == body.get("id") for i in self.home_items()) or not PRESS.get(domain):
            raise Bad("That device isn't on the list.")
        if domain == "cover" and not me:
            raise Bad("Doors can only be moved from the admin page.", 403)

    def net_home_press(self, body):
        domain = body["id"].split(".")[0]
        try:
            self.ask_home("/api/services/%s/%s" % (domain, PRESS[domain]), {"entity_id": body["id"]})
            time.sleep(.6)
            self.refresh_home()
        except (OSError, ValueError) as err:
            raise Bad("Home Assistant didn't answer. (%s)" % str(err)[:80], 502)
        return {}

    def refresh_home(self):
        with self.lock:
            url, items = self.get("homeUrl"), self.home_items()
        if not url or not items:
            return
        try:
            wanted = {i["id"] for i in items}
            states = {s["entity_id"]: {"state": str(s["state"])[:40], "unit": s.get("attributes", {}).get("unit_of_measurement")}
                      for s in self.ask_home("/api/states") if s["entity_id"] in wanted}
            self.home = {"ok": True, "states": states}
        except (OSError, ValueError, KeyError, TypeError):
            self.home = dict(self.home, ok=False)
            return
        with self.lock, self.db:
            wrong = {i["id"]: i for i in self.home_now()["items"] if i["wrong"]}
            told = set(json.loads(self.get("homeTold") or "[]"))
            for key, i in wrong.items():
                if key not in told:
                    self.tell_parents("Check " + i["name"], "It's at %s%s." % (i["state"], " " + i["unit"] if i["unit"] else ""))
            self.put("homeTold", json.dumps(sorted(wrong)))

    # -- how long until someone gets home, from the OwnTracks app. Only the latest spot is kept.
    def tracking(self):
        spots = json.loads(self.get("spots") or "{}")
        return {str(p["id"]): {"key": p["track"], "seen": (spots.get(str(p["id"])) or {}).get("at")}
                for p in self.rows("SELECT id,track FROM people WHERE active=1 AND track IS NOT NULL")}

    def do_track(self, body):
        person = self.person(body.get("person"))
        self.db.execute("UPDATE people SET track=? WHERE id=?", (secrets.token_urlsafe(18) if body.get("on") is True else None, person["id"]))
        spots = json.loads(self.get("spots") or "{}")
        spots.pop(str(person["id"]), None)
        self.put("spots", json.dumps(spots))
        return {}

    def do_home_here(self, body):
        spot = json.loads(self.get("spots") or "{}").get(str(body.get("person")))
        if not spot:
            raise Bad("That phone hasn't sent its location yet.")
        self.put("homeSpot", json.dumps([spot["lat"], spot["lon"]]))
        return {}

    def take_location(self, path, raw):
        key = parse_qs(urlparse(path).query).get("k", [""])[0]
        try:
            spot = json.loads(raw)
            lat, lon = float(spot["lat"]), float(spot["lon"])
        except (ValueError, KeyError, TypeError):
            return []
        with self.lock, self.db:
            person = self.one("SELECT id FROM people WHERE active=1 AND track=? AND track<>''", key)
            if person and spot.get("_type") == "location" and -90 <= lat <= 90 and -180 <= lon <= 180:
                spots = json.loads(self.get("spots") or "{}")
                speed = spot.get("vel") if isinstance(spot.get("vel"), (int, float)) else 0
                spots[str(person["id"])] = {"lat": lat, "lon": lon, "mph": speed * .621, "at": dt.datetime.now().isoformat(" ", "seconds")}
                self.put("spots", json.dumps(spots))
        return []

    def away_now(self):
        home, out = json.loads(self.get("homeSpot") or "null"), []
        for person, spot in json.loads(self.get("spots") or "{}").items() if home else []:
            old = (dt.datetime.now() - dt.datetime.fromisoformat(spot["at"])).total_seconds() / 60
            miles = miles_between(home, [spot["lat"], spot["lon"]]) * 1.25  # roads aren't straight
            if old <= 30 and miles > .4:
                pace = min(75, max(spot["mph"], 25 if miles < 5 else 45))
                out.append({"person": int(person), "miles": round(miles, 1), "minutes": max(1, round(miles / pace * 60)), "age": round(old)})
        return out

    def net_loop(self):
        """Everything that waits on another computer, so a slow one never holds up the wall."""
        count = 0
        while True:
            self.net.clear()
            jobs = [self.refresh_home] + ([self.refresh_feeds] if count % 30 == 0 else []) + ([self.refresh_mail] if count % 10 == 0 else [])
            for job in jobs:
                try:
                    job()
                except Exception as err:  # keep going whatever a calendar, inbox or device sends back
                    print("%s failed:" % job.__name__, repr(err)[:200], flush=True)
            count = 0 if self.net.wait(30) else count + 1

    def do_recipe(self, body):
        row = self.one("SELECT * FROM recipes WHERE id=? AND active=1", whole(body, "id", 1, 2 ** 53))
        if not row:
            raise Bad("That recipe was removed.")
        row["ratings"] = self.rows("SELECT person,score FROM ratings WHERE recipe=?", row["id"])
        return {"recipe": row}

    def do_shop_many(self, body):
        """Adds a recipe's ingredients, skipping what's already on the list."""
        items = body.get("items")
        if not isinstance(items, list) or not 0 < len(items) <= 300 or not all(isinstance(i, str) for i in items):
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
        if self.quiet:
            return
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
        if not ev or ev["private"]:
            raise Bad("That event was removed.")
        full = {"kind": "event", "id": ev["id"], "title": ev["title"], "day": ev["day"], "start": ev["start"],
                "finish": ev["finish"], "people": self.ready(dict(ev))["people"], "place": ev["place"], "notes": ev["notes"],
                "repeat": ev["repeat"], "every": ev["every"] or 1, "days": ev["days"], "until": ev["until"], "remind": ev["remind"], "countdown": bool(ev["countdown"]), "labels": self.ready(dict(ev))["labels"]}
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
        if "familyColor" in body:
            if not isinstance(body["familyColor"], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", body["familyColor"]):
                raise Bad("Pick a color.")
            self.put("familyColor", body["familyColor"])
        for key in ("tellDone", "slideMinutes", "waterLow"):
            if key in body:
                self.put(key, str(whole(body, key, -60, 240)) if body[key] is not None else "")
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
                    try:
                        self.check_frost(json.loads(saved))
                    except (OSError, ValueError, KeyError, TypeError) as err:
                        print("Frost dates not updated:", err, flush=True)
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
            if "cheer" in body:
                values["cheer"] = extra(body, "cheer", 40)
            if "pics" in body:
                values["pics"] = int(body["pics"] is True)
            table = "people"
            if values["kid"] and body.get("id"):
                was = self.one("SELECT kid FROM people WHERE id=?", whole(body, "id", 1, 2 ** 53))
                if was and not was["kid"]:
                    self.stop_parent(body["id"])
            elif body.get("id") and (self.one("SELECT kid FROM people WHERE id=?", whole(body, "id", 1, 2 ** 53)) or {}).get("kid"):
                self.stop_parent(body["id"])  # a kid's tablet and PIN must not turn into a parent's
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
                      "family": int(len(who) > 1 and set(who) >= {p["id"] for p in self.rows("SELECT id FROM people WHERE active=1")}),
                      "place": extra(body, "place", 120), "notes": extra(body, "notes", 500),
                      "countdown": int(body.get("countdown") is True), "told": None,
                      "private": self.me["id"] if body.get("private") is True and self.me else None,
                      "remind": whole(body, "remind", 0, 20160) if body.get("remind") is not None else None}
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
            if before and before["private"] and not (self.me and self.me["id"] == before["private"]):
                raise Bad("That event was removed.")
            if not values["private"]:
                self.alert_event(values, before)
        elif kind == "quest":
            if body.get("when") not in ("always", "random", "once"):
                raise Bad("Pick when it shows up.")
            days = body.get("days") if body["when"] == "always" else None
            if days is not None and (not isinstance(days, str) or not re.fullmatch(r"[01]{7}", days) or "1" not in days):
                raise Bad("Pick at least one day.")
            values = {"title": text(body, "title"), "icon": extra(body, "icon", 40), "days": days,
                      "quarters": whole(body, "stars", 1, 400), "kind": body["when"], "team": int(body.get("team") is True)}
            table = "quests"
        elif kind == "list":
            values = {"name": text(body, "name", 40), "icon": extra(body, "icon", 20)}
            table = "lists"
        elif kind == "pantry":
            values = {"title": text(body, "title"), "spot": text(body, "spot", 30), "kind": extra(body, "group", 30), "unit": extra(body, "unit", 20),
                      "qty": amount(body, "qty"), "low": amount(body, "low") if body.get("low") is not None else None,
                      "expires": day_of(body["expires"]).isoformat() if body.get("expires") else None}
            table = "pantry"
        elif kind == "reminder":
            values = {"title": text(body, "title"), "icon": extra(body, "icon", 20), "told": 0, "active": 1,
                      "hours": whole(body, "hours", 1, 8784) if body.get("hours") is not None else None,
                      "next": moment(body.get("next")).isoformat(timespec="minutes")}
            table = "reminders"
        elif kind == "feed":
            url = re.sub(r"^webcals?://", "https://", text(body, "url", 1000))
            if not re.match(r"https?://", url):
                raise Bad("Paste the calendar's whole address, starting with https://")
            values = {"name": text(body, "name", 40), "url": url, "checked": None, "error": None,
                      "person": self.person(body["person"])["id"] if body.get("person") else None}
            table = "feeds"
            self.net.set()
        elif kind == "label":
            color = body.get("color")
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                raise Bad("Pick a color.")
            values = {"name": text(body, "name", 30), "icon": extra(body, "icon", 20), "color": color, "banner": int(body.get("banner") is True)}
            table = "labels"
        elif kind == "recipe":
            link = extra(body, "link", 500)
            if link and not re.match(r"https?://", link):
                raise Bad("The link should start with https://")
            values = {"title": text(body, "title"), "icon": extra(body, "icon", 40), "link": link,
                      "ingredients": extra(body, "ingredients", 4000), "steps": extra(body, "steps", 8000),
                      "category": extra(body, "category", 30), "dinner": int(body.get("dinner") is not False)}
            same = values["category"] and self.one("SELECT category FROM recipes WHERE active=1 AND LOWER(category)=LOWER(?)", values["category"])
            if same:
                values["category"] = same["category"]  # "desserts" joins "Desserts"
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
        if kind not in ("routine", "chore") or repeat not in ("once", "daily", "weekly", "monthly") \
                or slot not in (None, "morning", "afternoon", "evening"):
            raise Bad("Pick how often it repeats.")
        if kind == "routine" and repeat != "daily":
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
                  "every": whole(body, "every", 1, 12) if (kind == "chore" or repeat == "daily") and "every" in body else 1,
                  "alert": clock_of(body, "alert"), "alerted": None, "check_it": int(body.get("check") is True), "snooze": None,
                  "slot": slot, "start": None if kind == "routine" and repeat != "daily" and not body.get("start") else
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
            row = self.one("SELECT topic FROM people WHERE id=?", person)
            if row["topic"] and not (self.me and self.me["id"] == person) and not self.quiet:
                self.alert(row["topic"], "New on your list", values["title"])
            self.db.execute("INSERT INTO chores(person,%s) VALUES(?%s)" % (",".join(values), ",?" * len(values)),
                            [person] + list(values.values()))
        return {}

    def do_photo(self, body):
        whole_family, data = body.get("person") == 0, body.get("data")
        person = None if whole_family else self.person(body.get("person"))
        if data is not None:
            try:
                raw = base64.b64decode(data, validate=True)
            except (TypeError, ValueError):
                raw = b""
            if not raw.startswith(b"\xff\xd8\xff"):
                raise Bad("That picture couldn't be read.")
            data = hashlib.sha256(raw).hexdigest()[:8] + data
        if whole_family:
            self.put("familyPhoto", data or "")
        else:
            self.db.execute("UPDATE people SET photo=? WHERE id=?", (data, person["id"]))
        return {}

    def do_delete(self, body):
        kind, item = body.get("kind"), whole(body, "id", 1, 2 ** 53)
        if kind == "event":
            self.db.execute("DELETE FROM events WHERE id=?", (item,))
        elif kind in ("chore", "reward", "person", "quest", "recipe", "label", "list", "pantry", "reminder", "feed"):
            table = {"chore": "chores", "reward": "rewards", "person": "people", "quest": "quests", "recipe": "recipes", "label": "labels", "list": "lists", "pantry": "pantry",
                     "reminder": "reminders", "feed": "feeds"}[kind]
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
                      "events", "chores", "rewards", "notes", "items", "lists", "meals", "ratings", "pantry", "reminders", "found"):
            self.db.execute("DELETE FROM " + table)
        self.db.execute("DELETE FROM sessions WHERE person IN (SELECT id FROM people WHERE kid=1 OR active=0)")  # ids can be used again
        self.db.execute("DELETE FROM people WHERE kid=1 OR active=0")  # parents keep their sign-ins
        return {}

    def do_bring_in(self, body):
        """Replaces the calendar, chores, rewards, stars and shopping with a family's own, from a file they picked.
        People keep their sign-ins and pictures. Everything happens in one step, so a bad file changes nothing."""
        data = body.get("data")
        if not isinstance(data, dict) or data.get("familywall") != 1 or not all(isinstance(data.get(k, []), list) for k in ("people", "labels", "events", "chores", "quests")):
            raise Bad("That isn't a Family Wall data file.")
        self.db.commit()
        self.backup("before-import-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
        for table in ("requests", "done", "quest_log", "quest_days", "quests", "timers", "shopping", "ledger", "events", "chores", "rewards"):
            self.db.execute("DELETE FROM " + table)
        self.db.execute("UPDATE people SET goal=NULL")
        self.badge_memo, self.quiet = {}, True
        try:
            who, left = {}, self.rows("SELECT id,name,kid,pics,cheer FROM people WHERE active=1 ORDER BY id")
            for names in (lambda p: [p["name"]], lambda p: p.get("was") or [], lambda p: None):  # same name first, then its old name, then anyone
                for p in data.get("people", []):
                    if p["name"] in who:
                        continue
                    found = next((x for x in left if bool(x["kid"]) == bool(p.get("kid")) and (names(p) is None or x["name"] in names(p))), None)
                    if found:
                        left.remove(found)
                        who[p["name"]] = found["id"]
            for p in data.get("people", []):
                self.do_save(dict({k: p[k] for k in ("name", "color", "kid", "pics") if k in p}, kind="person", id=who.get(p["name"])))
                who.setdefault(p["name"], self.one("SELECT MAX(id) n FROM people")["n"])
            for x in left:
                if x["kid"]:
                    self.db.execute("DELETE FROM sessions WHERE person=?", (x["id"],))  # its id can be used again
                    self.db.execute("DELETE FROM people WHERE id=?", (x["id"],))
            labels = {r["name"]: r["id"] for r in self.rows("SELECT id,name FROM labels WHERE active=1")}
            for item in data.get("labels", []):
                if item["name"] not in labels:
                    self.do_save(dict(item, kind="label"))
                    labels[item["name"]] = self.one("SELECT MAX(id) n FROM labels")["n"]
            for e in data.get("events", []):
                self.do_save(dict(e, kind="event", id=None, people=[who[n] for n in e.get("people", [])], labels=[labels[n] for n in e.get("labels", [])]))
                made = self.one("SELECT MAX(id) n FROM events")["n"]
                for day in e.get("skips", []):
                    self.do_skip_day({"id": made, "on": day})
            for c in data.get("chores", []):
                self.do_save(dict(c, kind="chore", id=None, people=[who[n] for n in c["people"]]))
            for q in data.get("quests", []):
                self.do_save(dict(q, kind="quest", id=None))
        except (KeyError, TypeError, AttributeError):
            raise Bad("Something in that file isn't right, so nothing was changed.")
        finally:
            self.quiet = False
        return {"events": len(data.get("events", [])), "chores": len(data.get("chores", [])), "quests": len(data.get("quests", []))}

    def do_recipes_in(self, body):
        """Adds recipes from a file. Nothing already here is changed, and names already here are skipped."""
        some = body.get("recipes")
        if not isinstance(some, list) or not 0 < len(some) <= 2000 or not all(isinstance(r, dict) for r in some):
            raise Bad("There are no recipes in that file.")
        have = {r["title"].strip().lower() for r in self.rows("SELECT title FROM recipes WHERE active=1")}
        added = 0
        for r in some:
            name = text(r, "title").lower()
            if name not in have:
                try:
                    self.do_save(dict(r, kind="recipe", id=None))
                except Bad as err:
                    raise Bad("%s: %s Nothing was added." % (r["title"], err))
                have.add(name)
                added += 1
        return {"added": added, "skipped": len(some) - added}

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
        "shop_many", "search", "snooze", "note_add", "note_delete", "item_add", "item_check", "item_delete", "items_reset",
        "meal_set", "meals_shop", "rate", "pantry_use", "reminder_done", "reminder_later", "goal", "barcode", "barcode_name",
        "home_press", "kid_login", "kid"}
PARENT = {"decide", "adjust", "ledger", "save", "delete", "reset", "alerts", "alert_test", "options", "place",
          "place_set", "set_pin", "logout", "photo", "skip_day", "check", "album_add", "album_delete", "celebration_add", "celebration_remove", "mail_set", "found_done", "home_set",
          "home_list", "home_items", "track", "home_here", "recipe_link", "bring_in", "recipes_in", "kid_pin", "wall_control"}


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
                row = {"photo": self.store.get("familyPhoto")} if url.path == "/photo/0" else self.store.one("SELECT photo FROM people WHERE id=? AND active=1", int(url.path[7:]))
            if row and row["photo"]:
                return self.reply(200, base64.b64decode(row["photo"][8:]), "image/jpeg")
        found = re.fullmatch(r"/album/([0-9]{1,12})\.jpg", url.path)
        if found:
            try:
                with open(os.path.join(self.store.album, found[1] + ".jpg"), "rb") as f:
                    return self.reply(200, f.read(), "image/jpeg")
            except OSError:
                pass
        found = re.fullmatch(r"/calendar/([A-Za-z0-9_-]{20,60})\.ics", url.path)
        if found:
            with self.store.lock:
                feed = self.store.calendar_file(found[1])
            if feed:
                return self.reply(200, feed, "text/calendar; charset=utf-8")
        found = re.fullmatch(r"/scene/([0-9]{5,15})\.jpg", url.path)
        if found and found[1] in SCENES:
            try:
                with open(os.path.join(self.store.scenes, found[1] + ".jpg"), "rb") as f:
                    return self.reply(200, f.read(), "image/jpeg")
            except OSError:
                pass
        found = re.fullmatch(r"/celebration/([0-9]{1,12})", url.path)
        if found:
            with self.store.lock:
                row = self.store.one("SELECT ext FROM celebrations WHERE id=? AND active=1", int(found[1]))
            if row:
                try:
                    with open(os.path.join(self.store.celebrations, "%s.%s" % (found[1], row["ext"])), "rb") as f:
                        return self.reply(200, f.read(), "image/webp" if row["ext"] == "webp" else "image/png")
                except OSError:
                    pass
        if url.path == "/api/kid":
            with self.store.lock:
                self.store.signed_in(self.token())
                body = self.store.kid_state()
            return self.reply(200, body)
        if url.path == "/api/wall_cmd":
            try:
                since = int(parse_qs(url.query).get("since", ["0"])[0])
            except ValueError:
                since = 0
            with self.store.lock:
                seq, cmd = self.store.wall_seq, self.store.wall_cmd
            out = {"seq": seq}
            if seq > since and cmd:
                out["cmd"] = cmd
            return self.reply(200, out)
        if url.path == "/api/ping":
            return self.reply(200, {"ok": 1})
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
        if not 0 <= size <= {"/api/photo": 90000, "/api/album_add": 4000000, "/api/celebration_add": 7000000, "/api/bring_in": 1000000, "/api/recipes_in": 1000000}.get(self.path, 40000):
            self.close_connection = True
            return self.reply(413, {"error": "Too large"})
        raw = self.rfile.read(size)
        if self.path.startswith("/api/owntracks"):
            return self.reply(200, self.store.take_location(self.path, raw))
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
                if action not in ("place", "barcode", "home_list", "home_press", "recipe_link"):
                    with store.db:
                        out = getattr(store, "do_" + action)(body)
                if action == "home_press":
                    store.may_press(body, me)
            if action == "place":  # an internet lookup, so it runs without holding the lock
                try:
                    out = {"places": find_places(text(body, "query"))}
                except (OSError, ValueError, KeyError, TypeError):
                    raise Bad("Couldn't look that up. Is the internet working?", 502)
            if action in ("barcode", "home_list", "home_press", "recipe_link"):  # these wait on something else, so not while holding the lock
                out = getattr(store, "net_" + action)(body)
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
    threading.Thread(target=Handler.store.net_loop, daemon=True).start()
    print("Family Wall is running on port %d" % args.port, flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
