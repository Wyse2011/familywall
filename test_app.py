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
        s, (a, b) = self.s, self.kids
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
