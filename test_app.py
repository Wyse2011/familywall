#!/usr/bin/env python3
"""Checks run before every automatic update. If any fail, the update is skipped."""
import datetime as dt
import os
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

DAY = dt.date.today()


def forecast(url, body=None):
    if "air-quality" in url:
        return {"current": {"us_aqi": 31}}
    if "weather.gov" in url:
        return {"features": [{"properties": {"event": "Winter Storm Warning", "headline": "Heavy snow expected"}}]}
    hours = ["%sT%02d:00" % (DAY + dt.timedelta(d), h) for d in range(7) for h in range(24)]
    days = [(DAY + dt.timedelta(d)).isoformat() for d in range(7)]
    n = len(hours)
    return {"current": {"time": "%sT13:15" % DAY, "temperature_2m": 18.4, "apparent_temperature": 6.1, "weather_code": 73,
                        "wind_speed_10m": 14, "wind_direction_10m": 290, "wind_gusts_10m": 31, "is_day": 1},
            "hourly": {"time": hours, "temperature_2m": [18 - (i % 24) / 3 for i in range(n)], "is_day": [int(7 < i % 24 < 17) for i in range(n)],
                       "apparent_temperature": [9 - (i % 24) / 3 for i in range(n)], "wind_speed_10m": [i % 24 for i in range(n)],
                       "precipitation": [.02] * n, "snowfall": [.2 if i < 30 else 0 for i in range(n)],
                       "precipitation_probability": [(i * 7) % 90 for i in range(n)], "weather_code": [[73, 3, 2, 0][i // 5 % 4] for i in range(n)]},
            "daily": {"time": days, "weather_code": [73, 71, 3, 2, 0, 61, 95], "temperature_2m_max": [21, 17, 25, 33, 38, 41, 36],
                      "temperature_2m_min": [4, -7, 2, 12, 19, 27, 20], "sunrise": [d + "T08:11" for d in days], "sunset": [d + "T16:52" for d in days],
                      "snowfall_sum": [4.2, 1.1, 0, 0, 0, 0, 0], "precipitation_probability_max": [90, 60, 10, 5, 0, 45, 70],
                      "wind_gusts_10m_max": [31, 22, 15, 12, 40, 18, 25]}}


class Checks(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.s = server.Store(self.folder.name)
        self.sent = []
        self.s.alert = lambda *a: self.sent.append(a)
        self.kids = [p["id"] for p in self.state()["people"] if p["kid"]]

    def tearDown(self):
        self.s.db.close()
        self.folder.cleanup()

    def state(self, parent=True):
        return self.s.state(DAY, DAY + dt.timedelta(6), parent)

    def test_chore_stars_never_double(self):
        c = next(c for c in self.state()["chores"] if c["today"])
        before = self.s.balance(c["person"])
        self.s.do_toggle({"id": c["id"], "done": True})
        self.s.do_toggle({"id": c["id"], "done": True})
        self.assertEqual(self.s.balance(c["person"]), before + c["quarters"])
        self.s.do_toggle({"id": c["id"], "done": False})
        self.assertEqual(self.s.balance(c["person"]), before)

    def test_quests(self):
        quests = self.state()["quests"]
        self.assertEqual(sum(q["kind"] == "random" for q in quests), 2)
        self.assertEqual([q["id"] for q in self.state()["quests"]], [q["id"] for q in quests])  # same all day
        q = next(q for q in quests if not q["team"])
        a, b = self.kids[:2]
        before = self.s.balance(a)
        self.s.do_quest({"id": q["id"], "step": "claim", "person": a})
        with self.assertRaises(server.Bad):
            self.s.do_quest({"id": q["id"], "step": "claim", "person": b})
        self.s.do_quest({"id": q["id"], "step": "finish"})
        with self.assertRaises(server.Bad):
            self.s.do_quest({"id": q["id"], "step": "finish"})
        self.assertEqual(self.s.balance(a), before + q["quarters"])

    def test_team_quest_pays_every_kid_once(self):
        self.s.do_save({"kind": "quest", "title": "Rake", "stars": 3, "when": "always", "team": True})
        q = next(q for q in self.state()["quests"] if q["title"] == "Rake")
        before = [self.s.balance(k) for k in self.kids]
        self.s.do_quest({"id": q["id"], "step": "finish"})
        with self.assertRaises(server.Bad):
            self.s.do_quest({"id": q["id"], "step": "finish"})
        self.assertEqual([self.s.balance(k) for k in self.kids], [n + 3 for n in before])

    def test_random_quests_change_each_day(self):
        first = {q["quest"] for q in self.s.rows("SELECT quest FROM quest_days")} or None
        self.state()
        first = {q["quest"] for q in self.s.rows("SELECT quest FROM quest_days")}
        self.s.pick_quests("2099-01-01")
        self.assertFalse(first & {q["quest"] for q in self.s.rows("SELECT quest FROM quest_days WHERE day='2099-01-01'")})

    def test_timers_and_shopping(self):
        self.s.do_timer_add({"name": "Dinner", "seconds": 60})
        t = self.state()["timers"][0]
        self.assertTrue(58 < t["left"] <= 60)
        self.s.do_timer_stop({"id": t["id"]})
        self.assertEqual(self.state()["timers"], [])
        self.s.do_shop_add({"title": "Bread"})
        item = next(i for i in self.state()["shopping"] if i["title"] == "Bread")
        self.s.do_shop_check({"id": item["id"], "done": True})
        self.s.do_shop_clear({})
        self.assertNotIn("Bread", [i["title"] for i in self.state()["shopping"]])

    def test_event_alerts_go_to_the_right_person(self):
        mom = next(p["id"] for p in self.state()["people"] if p["name"] == "Mom")
        topic = self.s.do_alerts({"person": mom, "on": True})["topic"]
        event = {"kind": "event", "title": "Vet", "day": "2027-01-04", "start": "15:15", "person": mom}
        self.s.do_save(event)
        self.assertEqual(self.sent, [(topic, "New on your calendar", "Vet\nMon, Jan 4 at 3:15pm")])
        self.s.do_save(dict(event, person=None))
        eid = self.s.one("SELECT id FROM events WHERE title='Vet' AND person=?", mom)["id"]
        self.s.do_save(dict(event, id=eid))
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn("topic", self.state(parent=False)["people"][0])

    def test_event_details(self):
        a, b = self.kids[:2]
        event = {"kind": "event", "title": "Game", "day": DAY.isoformat(), "start": "18:00", "finish": "20:00",
                 "people": [a, b, a], "place": "Gym", "notes": "Bring water"}
        self.s.do_save(event)
        got = next(e for e in self.state()["events"] if e["title"] == "Game")
        self.assertEqual((got["people"], got["finish"], got["place"], got["notes"]), ([a, b], "20:00", "Gym", "Bring water"))
        for bad in ({"finish": "17:00"}, {"start": None}, {"people": [999]}, {"people": "x"}, {"place": 5}):
            with self.assertRaises(server.Bad):
                self.s.do_save(dict(event, **bad))
        self.s.do_delete({"kind": "person", "id": a})
        self.assertEqual(next(e for e in self.state()["events"] if e["title"] == "Game")["people"], [b])

    def test_details_from_the_wall(self):
        ev = next(e for e in self.state()["events"] if e["title"] == "Dentist")
        self.s.do_event_details({"id": ev["id"], "place": "Main St", "notes": "Bring card", "title": "Hacked", "day": "2099-01-01"})
        self.s.do_event_details({"id": ev["id"], "finish": "16:00", "people": self.kids})
        now = next(e for e in self.state()["events"] if e["id"] == ev["id"])
        self.assertEqual((now["title"], now["day"], now["start"], now["finish"], now["place"], now["notes"], now["people"]),
                         ("Dentist", ev["day"], ev["start"], "16:00", "Main St", "Bring card", self.kids))
        with self.assertRaises(server.Bad):
            self.s.do_event_details({"id": ev["id"], "finish": "01:00"})
        with self.assertRaises(server.Bad):
            self.s.do_event_details({"id": 99999, "place": "x"})

    def test_family_name(self):
        self.s.do_options({"randomCount": 3})
        self.s.do_options({"familyName": "The Smiths"})
        self.assertEqual((self.state()["family"], self.state()["randomCount"]), ("The Smiths", 3))

    def test_schedules(self):
        d = dt.date
        base = {"kind": "chore", "days": "0100100", "every": 1, "start": "2027-01-01"}  # a Friday
        weekly = dict(base, repeat="weekly")
        self.assertEqual([x for x in range(1, 15) if server.due_on(weekly, d(2027, 1, x))], [4, 7, 11, 14])
        self.assertEqual([x for x in range(1, 32) if server.due_on(dict(weekly, every=2), d(2027, 1, x))], [11, 14, 25, 28])
        monthly = dict(base, repeat="monthly", start="2027-01-31")
        self.assertTrue(server.due_on(monthly, d(2027, 2, 28)) and server.due_on(monthly, d(2027, 3, 31)))
        self.assertFalse(server.due_on(monthly, d(2027, 3, 28)) or server.due_on(dict(monthly, every=3), d(2027, 2, 28)))
        self.assertEqual(server.latest_due(weekly, d(2027, 1, 6)), d(2027, 1, 4))  # missed, so it stays up
        self.assertIsNone(server.latest_due(dict(weekly, kind="routine"), d(2027, 1, 6)))
        self.assertEqual(server.next_due(dict(base, repeat="once", start="2027-02-01"), d(2027, 1, 6)), "2027-02-01")
        self.assertEqual(server.next_due(dict(monthly, every=12), d(2027, 2, 1)), "2028-01-31")

    def test_tasks_for_the_whole_family(self):
        everyone = [p["id"] for p in self.state()["people"]]
        task = {"kind": "chore", "type": "routine", "title": "Teeth", "people": everyone, "stars": 1, "days": "1111111", "icon": "x"}
        self.s.do_save(task)
        made = [c for c in self.state()["chores"] if c["title"] == "Teeth"]
        self.assertEqual([c["person"] for c in made], everyone)
        before = [self.s.balance(p) for p in everyone]
        for c in made:
            self.s.do_toggle({"id": c["id"], "done": True})
        self.assertEqual([self.s.balance(p) - b for p, b in zip(everyone, before)], [1, 1, 0, 0])  # only kids earn stars
        self.s.do_save(dict(task, id=made[0]["id"], people=[everyone[0]], title="Teeth 2"))
        self.assertEqual(sum(c["title"] == "Teeth" for c in self.state()["chores"]), 3)

    def test_late_and_one_time_chores(self):
        yesterday = (DAY - dt.timedelta(1)).isoformat()
        self.s.do_save({"kind": "chore", "type": "chore", "title": "Shovel", "person": self.kids[0], "stars": 4, "repeat": "once", "start": yesterday})
        def find():
            return next((c for c in self.state()["chores"] if c["title"] == "Shovel"), None)
        self.assertEqual((find()["today"], find()["due"]), (True, yesterday))
        self.s.do_toggle({"id": find()["id"], "done": True})
        self.assertTrue(find()["today"] and find()["done"])  # still shown, checked, today
        self.s.db.execute("UPDATE done SET at=? WHERE at IS NOT NULL", (yesterday,))
        self.assertIsNone(find())  # and gone tomorrow

    def test_one_time_quest_stays_until_done(self):
        self.s.do_save({"kind": "quest", "title": "Garage", "stars": 8, "when": "once", "team": False})
        q = next(q for q in self.state()["quests"] if q["title"] == "Garage")
        self.s.do_quest({"id": q["id"], "step": "claim", "person": self.kids[0]})
        self.s.do_quest({"id": q["id"], "step": "finish"})
        self.assertTrue(any(x["title"] == "Garage" for x in self.state()["quests"]))
        self.assertFalse(any(x["title"] == "Garage" for x in self.s.quests_today("2099-01-01")))

    def test_recipes(self):
        full = {"kind": "recipe", "title": "Chili", "ingredients": "1 lb beef\nBeans", "steps": "Brown.\nSimmer.", "serves": 6, "minutes": 45}
        self.s.do_save(full)
        r = self.state()["recipes"][0]
        self.assertNotIn("steps", r)
        self.assertEqual(self.s.do_recipe({"id": r["id"]})["recipe"]["steps"], "Brown.\nSimmer.")
        self.assertEqual(self.s.do_shop_many({"items": ["milk", "Beans", "1 lb beef", "beans"]})["added"], 2)  # Milk is on the list
        with self.assertRaises(server.Bad):
            self.s.do_save(dict(full, link="javascript:alert(1)"))
        self.s.do_delete({"kind": "recipe", "id": r["id"]})
        self.assertEqual(self.state()["recipes"], [])

    def test_picture_setting_survives_a_rename(self):
        kid = {"kind": "person", "id": self.kids[0], "color": "#112233", "kid": True}
        self.s.do_save(dict(kid, name="A", pics=True))
        self.s.do_save(dict(kid, name="B"))
        self.assertEqual((self.state()["people"][0]["name"], self.state()["people"][0]["pics"]), ("B", 1))

    def test_splitting_stars(self):
        a, b = self.kids
        def gain(act):
            before = self.s.balance(a), self.s.balance(b)
            act()
            return self.s.balance(a) - before[0], self.s.balance(b) - before[1]
        q = next(q for q in self.state()["quests"] if q["title"] == "Unload the dishwasher")
        self.s.do_quest({"id": q["id"], "step": "claim", "person": a})
        self.assertEqual(gain(lambda: self.s.do_quest({"id": q["id"], "step": "did", "people": [a, b]})), (2, 2))
        with self.assertRaises(server.Bad):
            self.s.do_quest({"id": q["id"], "step": "did", "people": [a]})
        c = next(c for c in self.state()["chores"] if c["title"] == "Make bed" and c["person"] == a)  # a quarter star
        self.s.do_toggle({"id": c["id"], "done": True})
        self.assertEqual(gain(lambda: self.s.do_toggle({"id": c["id"], "done": True, "people": [a, b]})), (0, 1))
        self.assertEqual(gain(lambda: self.s.do_toggle({"id": c["id"], "done": False})), (-1, -1))
        self.assertEqual(gain(lambda: self.s.do_adjust({"people": [a, b], "amount": 20, "split": True, "reason": "X"})), (10, 10))
        self.assertEqual(gain(lambda: self.s.do_adjust({"people": [a, b], "amount": 20, "reason": "X"})), (20, 20))

    def test_history_goes_back_to_the_start(self):
        a = self.kids[0]
        for n in range(120):
            self.s.do_adjust({"people": [a], "amount": 1, "reason": "Note %d" % n})
        self.s.do_request({"person": a, "reward": self.state()["rewards"][0]["id"]})
        self.s.do_decide({"id": self.state()["requests"][0]["id"], "approve": True})
        seen, after = [], None
        while True:
            page = self.s.do_ledger({"person": a, "after": after})
            seen += page["rows"]
            if not page["more"]:
                break
            after = page["rows"][-1]["id"]
        self.assertEqual((len(seen), seen[-1]["reason"], seen[0]["kind"]), (122, "Starting balance (sample)", "reward"))
        self.assertEqual((seen[0]["balance"], seen[-1]["balance"]), (self.s.balance(a), 47))
        self.assertEqual(len(self.s.do_ledger({"person": a, "show": "cashed"})["rows"]), 1)
        self.assertEqual(self.s.do_ledger({"person": a, "oldest": True})["rows"][0]["reason"], "Starting balance (sample)")
        t = page["totals"]
        self.assertEqual(t["earned"] + t["given"] + t["cashed"], self.s.balance(a))

    def test_older_history_gets_labeled(self):
        c = next(c for c in self.state()["chores"] if c["today"] and c["person"] == self.kids[0])
        self.s.do_toggle({"id": c["id"], "done": True})
        self.s.do_adjust({"person": self.kids[0], "amount": 4, "reason": "Helped"})
        with self.s.db:
            self.s.db.execute("UPDATE ledger SET kind=NULL")
        again = server.Store(self.folder.name)
        page = again.do_ledger({"person": self.kids[0]})
        again.db.close()
        self.assertEqual([r["kind"] for r in page["rows"]], ["gift", "task", "gift"])
        self.assertEqual(page["totals"]["earned"] + page["totals"]["given"], self.s.balance(self.kids[0]))

    def test_countdowns_labels_and_search(self):
        s, a = self.s, self.kids[0]
        label = self.state()["labels"][0]["id"]
        soon, old = (DAY + dt.timedelta(40)).isoformat(), (DAY - dt.timedelta(10)).isoformat()
        base = {"kind": "event", "people": [a], "labels": [label, 999], "countdown": True}
        s.do_save(dict(base, title="Party at Nana's", day=soon, place="Butte"))
        s.do_save(dict(base, title="Old party", day=old))
        s.do_save(dict(base, title="Club", day=old, weekly=True, labels=[]))
        downs = self.state()["countdowns"]
        self.assertEqual([(e["title"], e["left"]) for e in downs], [("Club", 4), ("Party at Nana's", 40)])  # outside the loaded week too
        self.assertEqual(downs[1]["labels"], [label])
        s.do_event_details({"id": downs[1]["id"], "notes": "Bring cake"})  # the wall keeps both
        self.assertEqual((self.state()["countdowns"][1]["labels"], self.state()["countdowns"][1]["notes"]), ([label], "Bring cake"))
        def find(**k):
            return [e["title"] for e in s.do_search(k)["events"]]
        self.assertEqual(find(q="PARTY"), ["Birthday party", "Party at Nana's", "Old party"])
        self.assertEqual((find(q="cake butte"), find(q="party", label=label), find(q=""), find(q="100%")),
                         (["Party at Nana's"], ["Party at Nana's", "Old party"], [], []))
        self.assertIn("Dentist", find(q="leo"))
        s.do_delete({"kind": "label", "id": label})
        self.assertEqual(find(q="nana"), ["Party at Nana's"])

    def test_event_repeats(self):
        d = dt.date
        def days(first, count, **ev):
            ev = dict({"day": "2027-01-31", "every": 1, "days": None, "until": None, "skips": None}, **ev)
            found = server.event_days(ev, first)
            return [x.isoformat() for x, _ in zip(found, range(count))]
        self.assertEqual(days(d(2027, 2, 1), 3, repeat="monthly"), ["2027-02-28", "2027-03-31", "2027-04-30"])
        self.assertEqual(days(d(2027, 2, 1), 2, repeat="monthly", every=3), ["2027-04-30", "2027-07-31"])
        self.assertEqual(days(d(2027, 3, 1), 2, repeat="yearly", day="2024-02-29"), ["2028-02-29", "2029-02-28"])
        self.assertEqual(days(d(2027, 1, 5), 2, repeat="yearly", day="1990-01-05"), ["2027-01-05", "2028-01-05"])
        self.assertEqual(days(d(2027, 2, 3), 2, repeat="daily", every=2), ["2027-02-04", "2027-02-06"])
        self.assertEqual(days(d(2027, 1, 1), 5, repeat="daily", until="2027-02-03", skips="2027-02-01"), ["2027-01-31", "2027-02-02", "2027-02-03"])
        tue_thu = {"repeat": "weekly", "day": "2027-01-06", "days": "0010100"}  # starts on a Wednesday
        self.assertEqual(days(d(2027, 1, 1), 3, **tue_thu), ["2027-01-07", "2027-01-12", "2027-01-14"])
        self.assertEqual(days(d(2027, 1, 8), 3, every=2, **tue_thu), ["2027-01-19", "2027-01-21", "2027-02-02"])
        self.assertEqual(days(d(2027, 1, 13), 1, repeat="weekly", day="2027-01-06"), ["2027-01-13"])
        self.assertEqual(days(d(2027, 1, 1), 5, repeat=None), ["2027-01-31"])

    def test_repeating_events_save_skip_and_search(self):
        s, day = self.s, DAY.isoformat()
        s.do_save({"kind": "event", "title": "Vitamins", "day": day, "repeat": "daily", "countdown": True})
        def on():
            return [e["on"] for e in self.state()["events"] if e["title"] == "Vitamins"]
        self.assertEqual(len(on()), 7)
        ev = next(e for e in self.state()["events"] if e["title"] == "Vitamins")
        s.do_skip_day({"id": ev["id"], "on": day})
        s.do_event_details({"id": ev["id"], "notes": "Gummy"})  # the wall keeps the repeat and the skipped day
        self.assertEqual((len(on()), day in on(), self.state()["countdowns"][0]["left"]), (6, False, 1))
        old, end = (DAY - dt.timedelta(30)).isoformat(), (DAY - dt.timedelta(20)).isoformat()
        s.do_save({"kind": "event", "title": "Camp", "day": old, "repeat": "daily", "until": end, "countdown": True})
        found = s.do_search({"q": "camp"})["events"][0]
        self.assertEqual((found["on"], found["past"], len(self.state()["countdowns"])), (end, True, 1))
        with self.assertRaises(server.Bad):
            s.do_save({"kind": "event", "title": "X", "day": day, "repeat": "weekly", "days": "0000000"})

    def test_chore_alerts(self):
        s, a = self.s, self.kids[0]
        mom = next(p["id"] for p in self.state()["people"] if p["name"] == "Mom")
        s.do_alerts({"person": mom, "on": True})
        s.do_save({"kind": "chore", "type": "routine", "title": "Feed cats", "person": a, "stars": 2, "days": "1111111", "alert": "12:00"})
        c = next(c for c in self.state()["chores"] if c["title"] == "Feed cats")
        at = lambda h, m=0: dt.datetime.combine(DAY, dt.time(h, m))
        def rings(now):
            return s.ringing(s.task(s.one("SELECT * FROM chores WHERE id=?", c["id"]), DAY), now)
        self.assertEqual((rings(at(11, 59)), rings(at(12)), rings(at(20))), (False, True, True))
        s.send_alerts(at(11))
        self.assertEqual(self.sent, [])
        s.send_alerts(at(12))
        s.send_alerts(at(13))
        self.assertEqual([m[1:] for m in self.sent], [("Not done yet: Feed cats", "Mia was due to do this by noon.")])
        s.do_snooze({"ids": [c["id"]], "minutes": 30})
        now = dt.datetime.now()
        s.db.execute("UPDATE chores SET alert='00:00' WHERE id=?", (c["id"],))
        self.assertFalse(rings(now) or not rings(now + dt.timedelta(minutes=31)) and (now + dt.timedelta(minutes=31)).date() == DAY)
        s.do_toggle({"id": c["id"], "done": True})
        s.db.execute("UPDATE chores SET snooze=NULL WHERE id=?", (c["id"],))
        self.assertFalse(rings(at(23)))

    def test_backgrounds(self):
        big, jpeg = "https://live.staticflickr.com/849/28994376027_ab12_k.jpg", b"\xff\xd8\xffphoto"
        info = {"license_id": "10", "url": "https://live.staticflickr.com/849/28994376027_cd34_b.jpg"}
        asked, old = [], (server.fetch_json, server.fetch_raw)
        def raw(url, limit):
            asked.append(url)
            return jpeg if "static" in url else b'"url":"//live.staticflickr.com\\/849\\/28994376027_ab12_k.jpg"'
        server.fetch_json, server.fetch_raw = lambda url, body=None: info, raw
        try:
            self.assertEqual((server.fetch_scene("28994376027"), asked[-1]), (jpeg, big))
            info["license_id"] = "0"
            with self.assertRaises(ValueError):
                server.fetch_scene("28994376027")
            info.update(license_id="10", url="https://example.com/x.jpg")
            server.fetch_raw = lambda url, limit: b"nothing here"
            with self.assertRaises(ValueError):
                server.fetch_scene("28994376027")
        finally:
            server.fetch_json, server.fetch_raw = old
        self.assertEqual(self.state()["scenes"], [])
        with open(os.path.join(self.s.scenes, "28994376027.jpg"), "wb") as f:
            f.write(jpeg)
        self.assertEqual(self.state()["scenes"][0]["kinds"], ["wsun"])

    ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:a
SUMMARY:Practice\\, late
DTSTART;TZID=America/New_York:20270104T190000
DTEND;TZID=America/New_York:20270104T203000
RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20270115T000000Z
EXDATE;TZID=America/New_York:20270106T190000
BEGIN:VALARM
DESCRIPTION:not this
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:a
RECURRENCE-ID;TZID=America/New_York:20270111T190000
SUMMARY:Moved
DTSTART;TZID=America/New_York:20270112T190000
DTEND;TZID=America/New_York:20270112T200000
END:VEVENT
BEGIN:VEVENT
UID:b
SUMMARY:Spring
  break
DTSTART;VALUE=DATE:20270201
DTEND;VALUE=DATE:20270204
END:VEVENT
BEGIN:VEVENT
UID:c
SUMMARY:Gone
STATUS:CANCELLED
DTSTART:20270105T170000Z
END:VEVENT
END:VCALENDAR
"""

    def test_calendar_files(self):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/Denver"
        time.tzset()
        try:
            days = server.ics_days(self.ICS, dt.date(2027, 1, 1), dt.date(2027, 12, 31))
        finally:
            os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
            time.tzset()
        self.assertEqual([(d["day"], d["title"], d["start"], d["finish"]) for d in days], [
            ("2027-01-04", "Practice, late", "17:00", "18:30"), ("2027-01-13", "Practice, late", "17:00", "18:30"),
            ("2027-01-12", "Moved", "17:00", "18:00"),
            ("2027-02-01", "Spring break", None, None), ("2027-02-02", "Spring break", None, None), ("2027-02-03", "Spring break", None, None)])

    def test_calendar_rules(self):
        def on(rule, first=dt.date(2027, 1, 31), last=dt.date(2027, 12, 31)):
            return [d.strftime("%m-%d") for d in server.rule_days(first, rule, last)]
        self.assertEqual(on("FREQ=MONTHLY;BYDAY=2TU;COUNT=3", dt.date(2027, 1, 12)), ["01-12", "02-09", "03-09"])
        self.assertEqual(on("FREQ=MONTHLY;BYDAY=-1FR;COUNT=2", dt.date(2027, 1, 29)), ["01-29", "02-26"])
        self.assertEqual(on("FREQ=DAILY;INTERVAL=10;COUNT=3"), ["01-31", "02-10", "02-20"])
        self.assertEqual(on("FREQ=YEARLY;BYMONTH=11;BYDAY=4TH", dt.date(2026, 11, 26)), ["11-26", "11-25"])
        self.assertEqual(on("FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3"), ["01-31", "02-28", "03-31"])
        self.assertEqual(on("FREQ=WEEKLY;INTERVAL=2;COUNT=3", dt.date(2027, 1, 6)), ["01-06", "01-20", "02-03"])

    def test_recipe_from_a_link(self):
        page = """<script type="application/ld+json">{"@graph":[{"@type":"WebPage"},{"@type":["Recipe","X"],"name":"Mac &amp; Cheese","totalTime":"PT1H15M",
            "recipeYield":["6","6 servings"],"recipeIngredient":["1 lb pasta","2 cups <b>cheese</b>"],"recipeInstructions":[{"@type":"HowToSection",
            "itemListElement":[{"@type":"HowToStep","text":"Boil the pasta."}]},{"@type":"HowToStep","text":"Bake 20 minutes."}]}]}</script>"""
        self.assertEqual(server.recipe_in(page), {"title": "Mac & Cheese", "ingredients": "1 lb pasta\n2 cups cheese",
                                                  "steps": "Boil the pasta.\nBake 20 minutes.", "minutes": 75, "serves": 6})
        self.assertIsNone(server.recipe_in("<script type='application/ld+json'>{bad</script>"))

    def test_events_from_email(self):
        today = dt.date(2026, 12, 30)
        when = lambda t: server.find_when(t, today)
        self.assertEqual(when("Join us Friday, January 8th from 5:30 p.m. to 7 pm"), (dt.date(2027, 1, 8), "17:30", "19:00"))
        self.assertEqual(when("Due 2/14/27."), (dt.date(2027, 2, 14), None, None))
        self.assertIsNone(when("Sent on December 1, 2026. Call 555-1212, 13/45."))
        mail = b"From: School <office@school.org>\r\nSubject: Fwd: Science fair\r\nContent-Type: text/html\r\n\r\n<style>x{}</style><p>The fair is <b>January 21</b> at 6 PM</p>"
        self.assertEqual(server.read_mail(mail, today), [{"title": "Science fair", "day": "2027-01-21", "start": "18:00", "finish": None, "place": None, "source": "School"}])
        invite = b"From: a@b.c\r\nSubject: Invite\r\nContent-Type: text/calendar\r\n\r\n" + b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Checkup\nLOCATION:Clinic\nDTSTART;VALUE=DATE:20270105\nEND:VEVENT\nEND:VCALENDAR"
        self.assertEqual([(e["title"], e["day"], e["place"]) for e in server.read_mail(invite, today)], [("Checkup", "2027-01-05", "Clinic")])

    def test_other_calendars_show_up_read_only(self):
        s, a, old = self.s, self.kids[0], server.fetch_raw
        source = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:From Google\nDTSTART;VALUE=DATE:%s\nEND:VEVENT\nEND:VCALENDAR" % DAY.strftime("%Y%m%d")
        s.do_save({"kind": "feed", "name": "Work", "url": "webcal://example.com/a.ics", "person": a})
        server.fetch_raw = lambda url, limit: source.encode()
        try:
            s.refresh_feeds()
            ev = next(e for e in self.state()["events"] if e["title"] == "From Google")
            self.assertEqual((ev["feed"], ev["people"], self.state()["feeds"][0]["error"]), ("Work", [a], None))
            self.assertEqual(s.do_search({"q": "google"})["events"][0]["title"], "From Google")
            server.fetch_raw = lambda url, limit: b"<html>"
            s.refresh_feeds()  # a bad answer keeps what was there and says what's wrong
        finally:
            server.fetch_raw = old
        self.assertIn("isn't a calendar", self.state()["feeds"][0]["error"])
        self.assertTrue(any(e["title"] == "From Google" for e in self.state()["events"]))
        self.assertNotIn("feeds", self.state(parent=False))
        ours = s.calendar_file(s.calendar_key()).decode()
        self.assertTrue("SUMMARY:Dentist" in ours and "From Google" not in ours)
        self.assertIsNone(s.calendar_file("x" * 24))
        s.do_delete({"kind": "feed", "id": 1})
        self.assertFalse(any(e["title"] == "From Google" for e in self.state()["events"]))

    def test_private_events(self):
        s = self.s
        mom, dad = [s.parent(p["id"]) for p in self.state()["people"] if not p["kid"]]
        s.me = mom
        s.do_save({"kind": "event", "title": "Surprise party", "day": DAY.isoformat(), "private": True, "countdown": True})
        sees = lambda who: any(e["title"] == "Surprise party" for e in s.state(DAY, DAY, who)["events"] + s.state(DAY, DAY, who)["countdowns"])
        self.assertEqual((sees(mom), sees(dad), sees(False)), (True, False, False))
        ev = next(e for e in s.state(DAY, DAY, mom)["events"] if e["title"] == "Surprise party")
        s.me = None
        self.assertEqual(s.do_search({"q": "surprise"})["events"], [])
        with self.assertRaises(server.Bad):
            s.do_event_details({"id": ev["id"], "notes": "x"})
        s.me = dad
        with self.assertRaises(server.Bad):
            s.do_save({"kind": "event", "id": ev["id"], "title": "Mine now", "day": DAY.isoformat()})
        self.assertNotIn("Surprise", s.calendar_file(s.calendar_key()).decode())

    def test_parent_checks_chores(self):
        s, a = self.s, self.kids[0]
        s.do_save({"kind": "chore", "type": "routine", "title": "Clean room", "person": a, "stars": 4, "days": "1111111", "check": True})
        c = next(c for c in self.state()["chores"] if c["title"] == "Clean room")
        before, tap = s.balance(a), lambda done: s.do_toggle({"id": c["id"], "done": done})
        tap(True)
        self.assertEqual((s.balance(a), len(self.state()["checks"])), (before, 1))
        tap(False)
        self.assertEqual((s.balance(a), self.state()["checks"]), (before, []))
        tap(True)
        s.do_check({"chore": c["id"], "day": DAY.isoformat(), "ok": False})
        self.assertFalse(next(x for x in self.state()["chores"] if x["id"] == c["id"])["done"])
        tap(True)
        s.do_check({"chore": c["id"], "day": DAY.isoformat(), "ok": True})
        self.assertEqual(s.balance(a), before + 4)
        with self.assertRaises(server.Bad):
            s.do_check({"chore": c["id"], "day": DAY.isoformat(), "ok": True})
        tap(False)
        self.assertEqual(s.balance(a), before)

    def test_goals_and_badges(self):
        s, a = self.s, self.kids[0]
        got = lambda: {b["id"] for b in self.state()["people"][0]["badges"] if b["got"]}
        self.assertEqual(got(), set())
        s.do_goal({"person": a, "reward": self.state()["rewards"][0]["id"]})
        self.assertEqual(self.state()["people"][0]["goal"], self.state()["rewards"][0]["id"])
        for n in range(3):
            s.db.execute("INSERT INTO ledger(person,quarters,reason,at,kind) VALUES(?,4,'x',?,'task')", (a, (DAY - dt.timedelta(n)).isoformat() + " 08:00:00"))
        self.assertEqual(got(), {"first", "streak3"})

    def test_notes_lists_meals_and_pantry(self):
        s, day = self.s, DAY.isoformat()
        s.do_note_add({"text": "Love you", "person": self.kids[0]})
        self.assertEqual(self.state()["notes"][0]["body"], "Love you")
        s.do_save({"kind": "list", "name": "Camping"})
        trip = self.state()["lists"][0]["id"]
        s.do_item_add({"list": trip, "titles": ["Tent", "Stove"]})
        s.do_item_check({"id": self.state()["lists"][0]["items"][0]["id"], "done": True})
        s.do_items_reset({"list": trip})
        self.assertEqual([i["done"] for i in self.state()["lists"][0]["items"]], [0, 0])
        s.do_save({"kind": "recipe", "title": "Tacos", "ingredients": "1 lb ground beef\nTortillas\nSalsa"})
        r = self.state()["recipes"][0]["id"]
        s.do_meal_set({"day": day, "recipe": r, "start": "15:00"})
        s.do_rate({"recipe": r, "person": self.kids[0], "score": 10})
        s.do_rate({"recipe": r, "person": self.kids[1], "score": 7})
        self.assertEqual((self.state()["meals"][0]["title"], self.state()["recipes"][0]["rating"], self.state()["recipes"][0]["last"]), ("Tacos", 8.5, day))
        s.do_save({"kind": "pantry", "title": "Ground beef", "spot": "Chest freezer", "group": "Meat", "qty": 3, "unit": "lb", "low": 1, "expires": day})
        self.assertEqual(s.do_meals_shop({"from": day})["added"], 2)  # the beef is in the freezer
        beef = self.state()["pantry"][0]
        self.assertTrue(beef["soon"] and not beef["short"])
        self.assertTrue(s.do_pantry_use({"id": beef["id"], "qty": 1})["low"])
        self.assertIn("Ground beef", [i["title"] for i in self.state()["shopping"]])
        s.do_meal_set({"day": day})
        self.assertEqual(self.state()["meals"], [])

    def test_reminders(self):
        s, noon = self.s, dt.datetime.combine(DAY, dt.time(12))
        mom = next(p["id"] for p in self.state()["people"] if p["name"] == "Mom")
        s.do_alerts({"person": mom, "on": True})
        s.do_save({"kind": "reminder", "title": "Feed the starter", "hours": 24, "next": noon.isoformat()})
        s.do_meal_set({"day": DAY.isoformat(), "title": "Chili", "start": "11:30"})
        s.do_save({"kind": "event", "title": "Leave for swim", "day": DAY.isoformat(), "start": "13:00", "remind": 60, "people": [mom]})
        s.send_reminders(noon - dt.timedelta(hours=2))
        self.assertEqual([m[1] for m in self.sent], ["New on your calendar"])
        self.sent.clear()
        for _ in range(2):  # each one is only sent once
            s.send_reminders(noon + dt.timedelta(minutes=1))
        self.assertEqual([m[1:] for m in self.sent], [("Reminder", "Feed the starter"), ("Time to start dinner", "Chili"), ("Leave for swim", "Starts in 59 minutes")])
        s.do_reminder_done({"id": 1})
        self.assertFalse(self.state()["reminders"][0]["due"])
        s.weather = {"hours": [{"t": (noon + dt.timedelta(hours=h)).isoformat(timespec="minutes"), "temp": 30 - h} for h in range(24)]}
        self.assertIsNone(s.water_check(noon))
        s.do_options({"waterLow": 15})
        self.assertEqual(s.water_check(noon), 12)

    def test_every_few_days_and_grabs_on_some_days(self):
        s, a = self.s, self.kids[0]
        s.do_save({"kind": "chore", "type": "routine", "title": "Shower", "people": [a], "stars": 1, "repeat": "daily", "every": 2, "start": "2027-01-01", "days": "1111111"})
        c = s.one("SELECT * FROM chores WHERE title='Shower'")
        self.assertEqual([d for d in range(1, 8) if server.due_on(c, dt.date(2027, 1, d))], [1, 3, 5, 7])
        s.do_save({"kind": "quest", "title": "Pet bowls", "stars": 2, "when": "always", "days": "0000010"})
        shown = lambda day: "Pet bowls" in [q["title"] for q in s.quests_today(day)]
        self.assertEqual([shown("2027-01-%02d" % d) for d in range(1, 9)], [True] + [False] * 6 + [True])  # Fridays

    def test_bringing_in_a_familys_data(self):
        s = self.s
        people = {p["name"]: p for p in self.state()["people"]}
        s.do_photo({"person": people["Mia"]["id"], "data": server.base64.b64encode(b"\xff\xd8\xffpic").decode()})
        s.do_note_add({"text": "Keep me"})
        dad = people["Dad"]["id"]
        s.do_alerts({"person": dad, "on": True})
        mine = {"familywall": 1, "people": [{"name": "Dad", "color": "#112233", "kid": False}, {"name": "Ann", "was": ["Mia"], "color": "#445566", "kid": True, "pics": True},
                {"name": "Sam", "was": ["Mom"], "color": "#445566", "kid": False}],
                "labels": [{"name": "Farm", "icon": "🐐", "color": "#445566"}],
                "events": [{"title": "Class", "day": "2027-01-04", "start": "08:00", "finish": "15:00", "people": ["Ann"], "labels": ["School", "Farm"], "repeat": "weekly",
                            "days": "0111100", "skips": ["2027-01-05"]}, {"title": "Work", "day": DAY.isoformat(), "people": ["Dad"]}],
                "chores": [{"type": "routine", "title": "Teeth", "people": ["Ann", "Sam"], "stars": 1, "days": "1111111", "slot": "morning"}],
                "quests": [{"title": "Trash", "stars": 2, "when": "always"}]}
        with s.db:
            self.assertEqual(s.do_bring_in({"data": mine})["events"], 2)
        now = self.state()
        self.assertEqual(sorted(p["name"] for p in now["people"]), ["Ann", "Dad", "Sam"])
        ann = next(p for p in now["people"] if p["name"] == "Ann")
        self.assertEqual((ann["id"], bool(ann["photo"]), ann["pics"], ann["balance"]), (people["Mia"]["id"], True, 1, 0))
        self.assertEqual((next(p["id"] for p in now["people"] if p["name"] == "Dad"), self.sent), (dad, []))  # same person, and no flood of alerts
        week = [e["on"] for e in s.events_between(dt.date(2027, 1, 4), dt.date(2027, 1, 8)) if e["title"] == "Class"]
        self.assertEqual(week, ["2027-01-04", "2027-01-06", "2027-01-07"])
        self.assertEqual(([c["title"] for c in now["chores"]], now["rewards"], len(now["notes"])), (["Teeth", "Teeth"], [], 1))
        bad = dict(mine, events=[{"title": "Oops", "day": "2027-01-04", "people": ["Nobody"]}])
        with self.assertRaises(server.Bad):
            with s.db:
                s.do_bring_in({"data": bad})
        self.assertEqual(len(self.state()["chores"]), 2)  # nothing changed

    def test_adding_many_recipes_from_a_file(self):
        s = self.s
        before = [r["title"] for r in self.state()["recipes"]]
        some = [{"title": "Fudge", "category": "Desserts", "dinner": False, "ingredients": "Base:\n2 cups chips\nTopping:\nNuts"}, {"title": "Chili", "category": "Crockpot"},
                {"title": " fudge "}, {"title": "Pie", "category": "desserts"}]
        with s.db:
            self.assertEqual(s.do_recipes_in({"recipes": some}), {"added": 3, "skipped": 1})
            self.assertEqual(s.do_recipes_in({"recipes": some})["added"], 0)
        got = {r["title"]: (r["category"], r["dinner"]) for r in self.state()["recipes"]}
        self.assertEqual((got["Fudge"], got["Chili"], got["Pie"], len(got)), (("Desserts", 0), ("Crockpot", 1), ("Desserts", 1), len(before) + 3))
        with self.assertRaises(server.Bad):
            with s.db:
                s.do_recipes_in({"recipes": [{"title": "Good"}, {"title": "Bad", "link": "ftp://x"}]})
        self.assertNotIn("Good", [r["title"] for r in self.state()["recipes"]])
        s.do_meal_set({"day": DAY.isoformat(), "slot": "dinner", "recipe": next(r["id"] for r in self.state()["recipes"] if r["title"] == "Fudge")})
        s.do_meals_shop({"from": DAY.isoformat()})
        self.assertFalse({"Base:", "Topping:"} & {i["title"] for i in self.state()["shopping"]})

    def test_kids_page_only_reaches_that_kids_things(self):
        s, (mia, leo) = self.s, self.kids[:2]
        mom = next(p["id"] for p in self.state()["people"] if p["name"] == "Mom")
        s.token = ""
        self.assertEqual((s.kid_state()["kid"], "chores" in s.kid_state()), (None, False))
        with self.assertRaises(server.Bad):
            s.do_kid_login({"person": mom})
        with self.assertRaises(server.Bad):
            s.do_kid({"do": "toggle", "id": 1, "done": True})
        token = s.do_kid_login({"person": mia})["token"]
        self.assertIsNone(s.signed_in(token))  # never counts as a parent
        mine = s.kid_state()["chores"]
        self.assertEqual({c["id"] for c in mine}, {c["id"] for c in self.state()["chores"] if c["person"] == mia and c["today"]})
        s.do_kid({"do": "toggle", "id": mine[0]["id"], "done": True})
        self.assertTrue(next(c for c in s.kid_state()["chores"] if c["id"] == mine[0]["id"])["done"])
        theirs = next(c["id"] for c in self.state()["chores"] if c["person"] == leo)
        with self.assertRaises(server.Bad):
            s.do_kid({"do": "toggle", "id": theirs, "done": True})
        s.do_save({"kind": "quest", "title": "Sweep", "stars": 4, "when": "always"})
        sweep = next(q["id"] for q in s.quests_today(dt.date.today().isoformat()) if q["title"] == "Sweep")
        s.do_quest({"id": sweep, "step": "claim", "person": leo})
        for step in ("finish", "drop", "did"):
            with self.assertRaises(server.Bad):  # it's Leo's
                s.do_kid({"do": "quest", "id": sweep, "step": step})
        s.do_quest({"id": sweep, "step": "drop"})
        had = s.balance(mia), s.balance(leo)
        s.do_kid({"do": "quest", "id": sweep, "step": "claim", "person": leo})  # whatever it says, it's Mia
        self.assertEqual(next(q for q in s.quests_today(dt.date.today().isoformat()) if q["id"] == sweep)["who"], [{"person": mia, "done": 0}])
        s.do_kid({"do": "quest", "id": sweep, "step": "did", "people": [leo]})
        self.assertEqual((s.balance(mia), s.balance(leo)), (had[0] + 2, had[1] + 2))

    def test_kid_pins_and_sign_ins_never_turn_into_a_parents(self):
        s, mia = self.s, self.kids[0]
        s.db.execute("UPDATE people SET pin=NULL")
        s.do_kid_pin({"person": mia, "pin": "2468"})
        s.fails.clear()
        self.assertFalse(self.state()["pinSet"])  # a kid's PIN isn't the parents' PIN
        with self.assertRaises(server.Bad):
            s.do_kid_login({"person": mia, "pin": "1111"})
        token = s.do_kid_login({"person": mia, "pin": "2468"})["token"]
        s.signed_in(token)
        self.assertEqual(s.kid_state()["kid"]["id"], mia)
        s.do_save({"kind": "person", "id": mia, "name": "Mia", "color": "#112233", "kid": True})
        self.assertTrue(s.kid_in())  # an ordinary change keeps the tablet signed in
        s.do_save({"kind": "person", "id": mia, "name": "Mia", "color": "#112233", "kid": False})
        self.assertIsNone(s.signed_in(token))
        leo = self.kids[1]
        token = s.do_kid_login({"person": leo})["token"]
        s.db.execute("UPDATE people SET kid=1 WHERE id=?", (mia,))
        s.do_reset({"confirm": "START FRESH"})
        s.do_save({"kind": "person", "name": "Pat", "color": "#112233", "kid": False})  # may get a removed kid's id
        self.assertIsNone(s.signed_in(token))

    def test_family_means_everyone_even_people_added_later(self):
        s = self.s
        all_of_us = [p["id"] for p in self.state()["people"]]
        look = lambda title: next(e for e in self.state()["events"] if e["title"] == title)
        s.do_save({"kind": "event", "title": "Camping", "day": DAY.isoformat(), "people": all_of_us})
        s.do_save({"kind": "event", "title": "Just us", "day": DAY.isoformat(), "people": all_of_us[:2]})
        s.do_save({"kind": "event", "title": "Holiday", "day": DAY.isoformat()})
        self.assertEqual([bool(look(t)["family"]) for t in ("Camping", "Just us", "Holiday")], [True, False, False])
        s.do_save({"kind": "person", "name": "Pat", "color": "#112233", "kid": True})
        self.assertEqual((look("Camping")["family"], len(look("Camping")["people"])), (True, len(all_of_us) + 1))
        s.do_event_details({"id": look("Camping")["id"], "place": "Lake"})
        self.assertTrue(look("Camping")["family"])
        s.do_event_details({"id": look("Camping")["id"], "people": all_of_us[1:]})
        self.assertEqual((look("Camping")["family"], len(look("Camping")["people"])), (False, len(all_of_us) - 1))
        s.do_options({"familyColor": "#abcdef"})
        s.do_photo({"person": 0, "data": server.base64.b64encode(b"\xff\xd8\xffpic").decode()})
        face = self.state()["familyFace"]
        self.assertEqual((face["id"], face["color"], len(face["photo"])), (0, "#abcdef", 8))
        s.do_photo({"person": 0, "data": None})
        self.assertIsNone(self.state()["familyFace"]["photo"])

    def test_celebrations_are_per_kid_random_and_never_repeat_a_day(self):
        s, (mia, leo) = self.s, self.kids[:2]
        webp = lambda: server.base64.b64encode(b"RIFF\x00\x00\x00\x00WEBP" + os.urandom(8)).decode()
        png = server.base64.b64encode(b"\x89PNG\r\n\x1a\n" + os.urandom(8)).decode()
        mom = next(p["id"] for p in self.state()["people"] if not p["kid"])
        with self.assertRaises(server.Bad):  # celebrations belong to a kid, not a parent
            s.do_celebration_add({"person": mom, "ext": "webp", "data": webp()})
        with self.assertRaises(server.Bad):  # it has to be a real picture
            s.do_celebration_add({"person": mia, "ext": "webp", "data": server.base64.b64encode(b"nope").decode()})
        ids = [s.do_celebration_add({"person": mia, "ext": "webp", "data": webp()})["id"] for _ in range(3)]
        s.do_celebration_add({"person": leo, "ext": "png", "data": png})
        self.assertEqual({c["id"] for c in self.state()["celebrations"] if c["person"] == mia}, set(ids))
        last = None
        for d in range(1, 15):  # a pick is from her own pool, stable within a day, never the day before's
            day = "2026-02-%02d" % d
            pick = s.celebration_for(mia, day)
            self.assertIn(pick, ids)
            self.assertEqual(pick, s.celebration_for(mia, day))
            self.assertNotEqual(pick, last)
            last = pick
        s.do_celebration_remove({"id": ids[0]})
        self.assertEqual({c["id"] for c in self.state()["celebrations"] if c["person"] == mia}, set(ids[1:]))

    def test_finishing_every_chore_offers_a_celebration(self):
        s, mia = self.s, self.kids[0]
        s.do_save({"kind": "chore", "type": "routine", "title": "Feed the goats", "person": mia, "stars": 2, "days": "1111111"})
        s.do_celebration_add({"person": mia, "ext": "webp", "data": server.base64.b64encode(b"RIFF\x00\x00\x00\x00WEBPabcd").decode()})
        token = s.do_kid_login({"person": mia})["token"]
        s.signed_in(token)
        todays = s.kid_state()["chores"]
        self.assertTrue(todays)  # the daily routine is due today whatever the weekday
        self.assertFalse(s.kid_state()["allDone"])
        self.assertIsNone(s.kid_state()["celebration"])
        for c in todays:
            if not c["done"]:
                s.do_kid({"do": "toggle", "id": c["id"], "done": True})
        done = s.kid_state()
        self.assertTrue(done["allDone"])
        self.assertIn(done["celebration"]["id"], [c["id"] for c in self.state()["celebrations"] if c["person"] == mia])

    def test_wall_remote_commands(self):
        s = self.s
        self.assertEqual((s.wall_seq, s.wall_cmd), (0, None))
        s.do_save({"kind": "recipe", "title": "Remote Soup"})
        rid = next(r["id"] for r in self.state()["recipes"] if r["title"] == "Remote Soup")
        self.assertEqual(s.do_wall_control({"cmd": "recipe", "id": rid}), {"seq": 1})
        self.assertEqual(s.wall_cmd, {"cmd": "recipe", "id": rid})
        self.assertEqual(s.do_wall_control({"cmd": "open", "name": "meals"})["seq"], 2)
        s.do_wall_control({"cmd": "view", "name": "month"})
        s.do_wall_control({"cmd": "move", "n": -1})
        s.do_wall_control({"cmd": "scroll", "dir": "down"})
        self.assertEqual(s.do_wall_control({"cmd": "close"}), {"seq": 6})
        for bad in ({"cmd": "recipe", "id": 999999}, {"cmd": "open", "name": "nope"}, {"cmd": "view", "name": "day"},
                    {"cmd": "move", "n": 5}, {"cmd": "scroll", "dir": "sideways"}, {"cmd": "mystery"}):
            with self.assertRaises(server.Bad):
                s.do_wall_control(bad)
        self.assertEqual(s.wall_seq, 6)  # the bad ones changed nothing

    def test_early_dismissal_banner(self):
        label = next(n["id"] for n in self.state()["labels"] if n["banner"])
        tomorrow = (DAY + dt.timedelta(1)).isoformat()
        self.s.do_save({"kind": "event", "title": "Out at noon", "day": tomorrow, "labels": [label]})
        at = lambda day, h: [e["title"] for e in self.s.banners(dt.datetime.combine(day, dt.time(h)))]
        self.assertEqual((at(DAY, 10), at(DAY, 17), at(DAY + dt.timedelta(1), 7)), ([], ["Out at noon"], ["Out at noon"]))

    def test_smart_home(self):
        s, asked, old = self.s, [], server.urlopen
        states = [{"entity_id": "sensor.barn", "state": "12.5", "attributes": {"friendly_name": "Barn", "unit_of_measurement": "F"}},
                  {"entity_id": "light.porch", "state": "off", "attributes": {}}, {"entity_id": "cover.garage", "state": "open", "attributes": {}}]
        class Answer:
            def __init__(self, req, timeout=0): asked.append((req.full_url, req.data, req.headers.get("Authorization")))
            def read(self, n): return server.json.dumps(states).encode()
            def __enter__(self): return self
            def __exit__(self, *a): return False
        server.urlopen = Answer
        try:
            s.do_home_set({"url": "http://10.0.0.80:8123/", "token": "secret"})
            self.assertEqual([i["id"] for i in s.net_home_list({})["items"]], ["sensor.barn", "light.porch", "cover.garage"])
            s.do_home_items({"items": [{"id": "sensor.barn", "name": "Barn", "low": 20}, {"id": "light.porch", "name": "Porch"}, {"id": "cover.garage", "name": "Garage"}]})
            s.do_alerts({"person": next(p["id"] for p in self.state()["people"] if not p["kid"]), "on": True})
            s.refresh_home(); s.refresh_home()
            self.assertEqual([m[1:] for m in self.sent], [("Check Barn", "It's at 12.5 F.")])  # told once
            home = self.state(False)["home"]
            self.assertEqual([(i["state"], i["wrong"], i["press"]) for i in home["items"]], [("12.5", True, False), ("off", False, True), ("open", False, True)])
            self.assertNotIn("secret", server.json.dumps(self.state()))
            s.may_press({"id": "light.porch"}, None)
            for bad in ("cover.garage", "light.other", "sensor.barn"):
                with self.assertRaises(server.Bad):
                    s.may_press({"id": bad}, None)
            asked.clear()
            s.net_home_press({"id": "light.porch"})
            self.assertEqual(asked[0], ("http://10.0.0.80:8123/api/services/light/toggle", b'{"entity_id": "light.porch"}', "Bearer secret"))
        finally:
            server.urlopen = old

    def test_arrival_times(self):
        s, dad = self.s, next(p["id"] for p in self.state()["people"] if not p["kid"])
        s.do_track({"person": dad, "on": True})
        key = self.state()["tracking"][str(dad)]["key"]
        send = lambda k, lat: s.take_location("/api/owntracks?k=" + k, server.json.dumps({"_type": "location", "lat": lat, "lon": -112.0, "vel": 0}).encode())
        send(key, 46.6)
        s.do_home_here({"person": dad})
        self.assertEqual(self.state()["away"], [])
        send("wrong", 46.0); send("", 46.0)
        self.assertEqual(self.state()["away"], [])
        send(key, 46.8)
        away = self.state(False)["away"][0]
        self.assertTrue(15 < away["miles"] < 19 and 20 < away["minutes"] < 26 and "lat" not in away)
        s.do_track({"person": dad, "on": False})
        self.assertEqual((self.state()["away"], self.state()["tracking"]), ([], {}))

    def test_frost_and_barcodes_and_album(self):
        days = [d.isoformat() for y in range(2017, 2022) for d in (dt.date(y, 5, 10 + y % 5), dt.date(y, 6, 1), dt.date(y, 9, 12 + y % 5), dt.date(y, 10, 1))]
        self.assertEqual(server.frost_dates(days, [30, 40, 31, 20] * 5), {"last": "05-12", "first": "09-14"})
        old = server.fetch_json
        server.fetch_json = lambda url, body=None: {"product": {"brands": "Heinz,Kraft", "product_name": "Ketchup"}}
        try:
            self.assertEqual(self.s.net_barcode({"code": "012345678905"})["title"], "Heinz Ketchup")
        finally:
            server.fetch_json = old
        self.s.do_barcode_name({"code": "012345678905", "title": "Ketchup"})
        self.assertEqual(self.s.net_barcode({"code": "012345678905"})["title"], "Ketchup")
        self.s.do_album_add({"data": server.base64.b64encode(b"\xff\xd8\xffpic").decode()})
        self.assertEqual(self.state(False)["album"], [1])
        self.s.do_album_delete({"id": 1})
        self.assertEqual((self.state()["album"], os.listdir(self.s.album)), ([], []))

    def test_photos(self):
        import base64
        self.s.do_photo({"person": self.kids[0], "data": base64.b64encode(b"\xff\xd8\xffabc").decode()})
        self.assertEqual(len(self.state()["people"][0]["photo"]), 8)
        with self.assertRaises(server.Bad):
            self.s.do_photo({"person": self.kids[0], "data": base64.b64encode(b"<svg>").decode()})

    def test_only_newly_added_people_get_alerts(self):
        adults = [p["id"] for p in self.state()["people"] if not p["kid"]]
        topics = [self.s.do_alerts({"person": p, "on": True})["topic"] for p in adults]
        event = {"kind": "event", "title": "Trip", "day": "2027-01-04", "people": adults[:1]}
        self.s.do_save(event)
        eid = self.s.one("SELECT id FROM events WHERE title='Trip'")["id"]
        self.s.do_save(dict(event, id=eid, people=adults))
        self.assertEqual([x[0] for x in self.sent], topics)

    def test_weather(self):
        real, server.fetch_json = server.fetch_json, forecast
        try:
            w = server.fetch_weather({"name": "Town", "lat": 46.6, "lon": -112.0})
        finally:
            server.fetch_json = real
        self.assertEqual((len(w["days"]), len(w["hours"]), w["hours"][0]["t"][11:], w["aqi"]), (7, 155, "13:00", 31))
        self.assertEqual(w["alerts"][0]["event"], "Winter Storm Warning")

    def test_first_release_data_still_opens(self):
        with tempfile.TemporaryDirectory() as folder:
            db = sqlite3.connect(os.path.join(folder, "familywall.db"))
            db.executescript("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);INSERT INTO settings VALUES('seeded','1');"
                             "CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,"
                             "kid INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1);"
                             "INSERT INTO people(name,color) VALUES('Zoe','#112233');"
                             "CREATE TABLE events(id INTEGER PRIMARY KEY, title TEXT NOT NULL, day TEXT NOT NULL,"
                             "start TEXT, person INTEGER, weekly INTEGER NOT NULL DEFAULT 0);"
                             "INSERT INTO events(title,day,person) VALUES('Old','%s',1);" % DAY)
            db.commit()
            db.close()
            s = server.Store(folder)
            self.assertEqual([p["name"] for p in s.state(DAY, DAY, True)["people"]], ["Zoe"])
            self.assertEqual(s.state(DAY, DAY, True)["events"][0]["people"], [1])
            s.db.close()

    def test_reset_and_pin(self):
        mom, dad = [p["id"] for p in self.state()["people"] if not p["kid"]]
        self.s.do_setup({"person": mom, "pin": "4321"})
        self.s.do_reset({"confirm": "START FRESH"})
        self.assertEqual(([p["id"] for p in self.state()["people"]], self.state()["quests"]), ([mom, dad], []))
        for _ in range(5):
            with self.assertRaises(server.Bad):
                self.s.do_login({"person": mom, "pin": "0000"})
        with self.assertRaises(server.Bad) as locked:
            self.s.do_login({"person": mom, "pin": "4321"})
        self.assertEqual(locked.exception.code, 429)

    def test_each_parent_has_their_own_pin(self):
        s = self.s
        mom, dad = [p["id"] for p in self.state()["people"] if not p["kid"]]
        old = "ab" * 16  # a shared PIN and a sign-in left over from an earlier version
        s.put("pin", old + ":" + s.hash_pin("1111", old))
        s.db.execute("INSERT INTO sessions(token,created) VALUES(?,1)", (server.hashlib.sha256(b"old").hexdigest(),))
        self.assertIsNone(s.signed_in("old"))
        with self.assertRaises(server.Bad):
            s.do_login({"person": self.kids[0], "pin": "1111"})
        token = s.do_login({"person": mom, "pin": "1111"})["token"]
        self.assertEqual(s.signed_in(token)["id"], mom)
        s.do_set_pin({"person": mom, "pin": "2222"})
        with self.assertRaises(server.Bad):
            s.do_login({"person": mom, "pin": "1111"})
        with self.assertRaises(server.Bad):
            s.do_set_pin({"person": mom, "pin": "3333", "current": "9999"})
        with self.assertRaises(server.Bad):
            s.do_delete({"kind": "person", "id": mom})
        s.do_adjust({"person": self.kids[0], "amount": 4, "reason": "Helping"})
        self.assertEqual(s.do_ledger({})["rows"][0]["by"], "Mom")
        s.do_set_pin({"person": dad, "pin": "5555"})
        self.assertIsNone(s.get("pin"))
        his = s.do_login({"person": dad, "pin": "5555"})["token"]
        shown = s.state(DAY, DAY, s.signed_in(his))
        self.assertEqual(shown["me"], dad)
        self.assertNotIn("pin", shown["people"][0])
        s.do_logout({})
        self.assertIsNone(s.signed_in(his))
        self.assertIsNotNone(s.signed_in(token))


if __name__ == "__main__":
    unittest.main()
