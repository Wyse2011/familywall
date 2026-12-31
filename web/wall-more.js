/* The wall's newer pages: meals and the dinner wheel, notes and lists, smart home, badges, and the photo frame. */
function chip(label, go, on) { return el("button", { className: "chip", "aria-pressed": !!on, onclick: go }, label); }
function dayName(iso) { return iso === S.now.slice(0, 10) ? "Today" : DAYS[parseDay(iso).getUTCDay()]; }
function openRecipe(id) { api("recipe", { id: id }).then(function (d) { cook(d.recipe); }).catch(oops); }

/* ---- The row of chips under the clock ---- */
function moreStrip() {
  if (!S) return [];
  var now = S.now.slice(0, 10), fresh = S.notes.length && parseDay(now) - parseDay(S.notes[0].at) <= 864e5 ? S.notes[0] : null;
  function c(cls, go, a, b) { return el("button", { className: cls, onclick: go }, a, b && el("b", {}, b)); }
  return [].concat(
    S.banners.map(function (e) { return c("warn banner", function () { openEvent(e); }, named(e) + (e.on === now ? " today" : " tomorrow") + (e.start ? " at " + clock(e.start) : "")); }),
    S.water !== null ? [c("warn", function () { openSky(now); }, "🧊 Check the livestock water. Down to " + deg(S.water))] : [],
    S.home && S.home.ok ? S.home.items.filter(function (i) { return i.wrong; }).map(function (i) { return c("warn", function () { open(houseSheet); }, "🌡️ " + i.name + " is at " + stateWord(i)); }) : [],
    S.reminders.filter(function (r) { return r.due; }).map(function (r) { return c("warn", function () { open(function () { return remindSheet(r.id); }); }, (r.icon || "⏰") + " " + r.title); }),
    S.away.map(function (a) { return c("count", null, "🚗 " + who(a.person).name, a.minutes < 90 ? a.minutes + " min" : Math.round(a.miles) + " mi"); }),
    fresh ? [c("count note", function () { open(notesSheet); }, "💬 " + (fresh.person ? who(fresh.person).name + ": " : "") + (fresh.body.length > 60 ? fresh.body.slice(0, 58) + "…" : fresh.body))] : []);
}
function remindSheet(id) {
  var r = S.reminders.find(function (x) { return x.id === id; });
  if (!r) return [el("h2", {}, "All done")];
  function done(path, body, words) { send(path, body).then(function () { shut(); toast(words); }).catch(oops); }
  return [el("h2", {}, (r.icon || "⏰") + " " + r.title), el("p", {}, "Due " + shortDay(r.next) + " at " + clock(r.next.slice(11, 16))),
    el("button", { className: "big", style: { "--c": "#2b8a57" }, onclick: function () { done("reminder_done", { id: id }, "Nice!"); } }, "Done"),
    el("button", { className: "big plain", onclick: function () { done("reminder_later", { id: id, minutes: 60 }, "I'll ask again in an hour."); } }, "Ask again in an hour")];
}

/* ---- Meals ---- */
function week() { if (view !== "week" || anchor) { view = "week"; anchor = null; load().catch(oops); } }
function dinnerChip(iso) {
  var m = S.meals.find(function (x) { return x.day === iso && x.slot === "dinner"; }), r = m && m.recipe && S.recipes.find(function (x) { return x.id === m.recipe; });
  return m ? el("button", { className: "dine", "aria-label": "Dinner: " + m.title, onclick: function () { open(function () { return mealSheet(iso); }); } }, el("span", {}, (r && r.icon) || "🍽️"), m.title) : null;
}
function mealsSheet() {
  var days = [0, 1, 2, 3, 4, 5, 6].map(function (n) { return isoDay(addDays(today(), n)); }), use = S.pantry.filter(function (p) { return p.soon && p.qty > 0; });
  return [el("h2", {}, "This week's meals"), el("div", { className: "meals" }, days.map(function (iso) {
    var list = mealsOn(iso), d = list.find(function (m) { return m.slot === "dinner"; }), r = d && d.recipe && S.recipes.find(function (x) { return x.id === d.recipe; });
    return el("button", { onclick: function () { open(function () { return mealSheet(iso); }); } }, el("b", {}, dayName(iso)), el("span", { className: "emo" }, d ? (r && r.icon) || "🍽️" : "➕"), el("span", { className: "t" }, d ? d.title : "Pick dinner",
      el("small", {}, list.filter(function (m) { return m !== d; }).map(function (m) { return tidy(m.slot) + ": " + m.title; }).concat(d && d.start ? ["Start at " + clock(d.start)] : []).join(" · "))));
  })), use.length > 0 && el("p", { style: { margin: 0 } }, "Use these up: " + use.map(function (p) { return p.title + " (" + useBy(p).toLowerCase() + ")"; }).slice(0, 5).join(", ")),
    dinners(S.recipes).length > 1 && el("button", { className: "big", style: { "--c": "#7a5bc7", margin: 0 }, onclick: function () { open(wheelSheet); } }, "🎡 Spin the dinner wheel")];
}
mealsSheet.full = true;
function setDinner(iso, r) { send("meal_set", { day: iso, slot: "dinner", recipe: r && r.id }).then(function () { open(mealsSheet); toast(r ? r.title + " for " + dayName(iso).toLowerCase().replace(/^./, function (x) { return iso === S.now.slice(0, 10) ? x : x.toUpperCase(); }) + "." : "Cleared."); }).catch(oops); }
function mealSheet(iso) {
  var list = mealsOn(iso), d = list.find(function (m) { return m.slot === "dinner"; });
  return [el("h2", {}, dayName(iso) + "'s dinner"), el("p", {}, d ? d.title + (d.start ? ", start at " + clock(d.start) : "") : "Nothing picked yet. Choose a recipe, or type anything on the admin page."),
    d && el("div", { className: "chips" }, d.recipe && S.recipes.some(function (r) { return r.id === d.recipe; }) && chip("Open recipe", function () { openRecipe(d.recipe); }), chip("Clear", function () { setDinner(iso, null); })),
    groupChips(), S.recipes.length ? el("div", { className: "rgrid", style: { "margin-top": "1.4rem", "max-height": "50vh" } }, (group ? inGroup() : dinners(S.recipes)).map(function (r) { return el("button", { className: "rcard", onclick: function () { setDinner(iso, r); } }, el("span", { className: "emo" }, r.icon || "🍲"), r.title, r.rating ? el("small", {}, "★ " + r.rating + " of 10") : ""); })) : el("p", {}, "Add recipes on the admin page to pick from them here."),
    el("button", { className: "big plain", onclick: function () { open(mealsSheet); } }, "See the week")];
}
/* A wheel of up to ten dinners. Where it lands was chosen first, with favorites more likely. */
var wheel = null;
function wheelSheet() {
  if (!wheel || !wheel.busy && !wheel.won) {
    var pool = dinners(S.recipes).slice(), size = pool.length, some = [], win = pickDinner(pool, S.now);
    some.push(win);
    while (some.length < Math.min(10, size)) { pool = pool.filter(function (r) { return some.indexOf(r) < 0; }); some.push(pool[Math.floor(Math.random() * pool.length)]); }
    some.sort(function () { return Math.random() - .5; });
    wheel = { some: some, win: win, at: 0, busy: false, won: false };
  }
  var w = wheel, n = w.some.length, colors = ["#e8623f", "#f2b01e", "#3f9a4f", "#2a8fa8", "#3b78d8", "#7a5bc7", "#c94f86"], ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"), g = document.createElementNS(ns, "g");
  s.setAttribute("viewBox", "-105 -105 210 210"); s.setAttribute("class", "wheel"); s.setAttribute("role", "img"); s.setAttribute("aria-label", "Dinner wheel");
  function pt(a, r) { return (Math.sin(a) * r).toFixed(2) + " " + (-Math.cos(a) * r).toFixed(2); }
  w.some.forEach(function (r, i) {
    var a = i / n * 2 * Math.PI, b = (i + 1) / n * 2 * Math.PI, p = document.createElementNS(ns, "path"), t = document.createElementNS(ns, "text"), e = document.createElementNS(ns, "text"), mid = (a + b) / 2;
    p.setAttribute("d", "M0 0L" + pt(a, 100) + "A100 100 0 " + (n < 2 || b - a > Math.PI ? 1 : 0) + " 1 " + pt(b, 100) + "Z"); p.setAttribute("fill", colors[(i === n - 1 && i % 7 === 0 ? i + 1 : i) % 7]); p.setAttribute("stroke", "#fff"); p.setAttribute("stroke-width", "1.5"); g.appendChild(p);
    e.textContent = r.icon ? glyphs(r.icon)[0] : "🍲"; e.setAttribute("x", 0); e.setAttribute("y", -74); e.setAttribute("font-size", n > 6 ? 17 : 24); e.setAttribute("text-anchor", "middle"); e.setAttribute("transform", "rotate(" + mid * 180 / Math.PI + ")"); g.appendChild(e);
    t.textContent = r.title.length > 13 ? r.title.slice(0, 12) + "…" : r.title; t.setAttribute("x", 18); t.setAttribute("y", 2.6); t.setAttribute("font-size", n > 7 ? 6 : 7.5); t.setAttribute("font-weight", 700); t.setAttribute("fill", "#fff"); t.setAttribute("transform", "rotate(" + (mid * 180 / Math.PI - 90) + ")"); g.appendChild(t);
  });
  g.setAttribute("style", "transform:rotate(" + w.at + "deg)"); s.appendChild(g);
  function spin() {
    if (w.busy) return;
    var still = matchMedia("(prefers-reduced-motion: reduce)").matches, mid = (w.some.indexOf(w.win) + .5) / n * 360, end = 360 * 6 - mid + (Math.random() - .5) * 240 / n;
    w.busy = true; w.at = end;
    function done() { w.busy = false; w.won = true; if (sheet === wheelSheet) redrawSheet(); confetti(w.win.icon); }
    if (still || !g.animate) return done();
    g.animate([{ transform: "rotate(0deg)" }, { transform: "rotate(" + end + "deg)" }], { duration: 5200, easing: "cubic-bezier(.12,.7,.12,1)", fill: "forwards" }).onfinish = done;
  }
  function again() { wheel = null; redrawSheet(); }
  return [el("h2", {}, w.won ? (w.win.icon ? glyphs(w.win.icon)[0] + " " : "") + w.win.title + "!" : "What's for dinner?"), el("div", { className: "spin" }, el("i", {}, "▼"), s),
    w.won ? el("div", { className: "pair" }, el("button", { className: "big plain", onclick: again }, "Try again"), el("button", { className: "big", style: { "--c": "#2b8a57" }, onclick: function () { var r = w.win; wheel = null; setDinner(S.now.slice(0, 10), r); } }, "Have it tonight")) : el("button", { className: "big", style: { "--c": "#7a5bc7" }, onclick: spin }, "Spin")];
}

/* ---- Notes and lists ---- */
var openList = 0;
function notesSheet() {
  var list = S.lists.find(function (l) { return l.id === openList; }), box = el("input", { placeholder: list ? "Add something" : "Leave a note", maxLength: list ? 80 : 300, "aria-label": list ? "Item" : "Note", autocomplete: "off" });
  var tabs = el("div", { className: "chips" }, chip("Notes", function () { openList = 0; redrawSheet(); }, !list), S.lists.map(function (l) { return chip((l.icon ? l.icon + " " : "") + l.name, function () { openList = l.id; redrawSheet(); }, list === l); }));
  var add = el("form", { className: "add", style: { margin: 0 }, onsubmit: function (e) { e.preventDefault(); if (box.value.trim()) send(list ? "item_add" : "note_add", list ? { list: list.id, titles: [box.value] } : { text: box.value }).then(redrawSheet).catch(oops); } }, box, el("button", { className: "chip", type: "submit" }, list ? "Add" : "Post"));
  return [el("h2", {}, list ? list.name : "Family notes"), tabs, add, el("div", { className: "scrolls" }, list ? list.items.length ? list.items.map(function (i) {
    return el("button", { className: "chore" + (i.done ? " done" : ""), "aria-pressed": !!i.done, onclick: function () { send("item_check", { id: i.id, done: !i.done }).then(redrawSheet).catch(oops); } }, el("span", { className: "tick" }, i.done ? "✓" : ""), el("span", { className: "t" }, i.title));
  }) : el("div", { className: "none" }, "Nothing on this list yet.") : S.notes.length ? S.notes.map(function (n) {
    var p = n.person && who(n.person);
    return el("div", { className: "memo", style: { "--c": p ? p.color : "#c98a10" } }, el("div", { className: "t" }, n.body, el("small", {}, (p ? p.name + ", " : "") + dayName(n.at.slice(0, 10)).toLowerCase().replace(/^(?!today)./, function (x) { return x.toUpperCase(); }) + " " + clock(n.at.slice(11, 16)))), el("button", { "aria-label": "Remove note", onclick: function () { send("note_delete", { id: n.id }).then(redrawSheet).catch(oops); } }, "✕"));
  }) : el("div", { className: "none" }, "No notes. Leave one here or from the admin page.")),
    list && list.items.some(function (i) { return i.done; }) && el("button", { className: "big plain", style: { margin: 0 }, onclick: function () { send("items_reset", { list: list.id }).then(redrawSheet).catch(oops); } }, "Uncheck everything for next time")];
}
notesSheet.full = true;

/* ---- Smart home ---- */
function houseSheet() {
  return [el("h2", {}, "Smart home"), !S.home.ok && el("p", {}, "Home Assistant isn't answering right now."), el("div", { className: "house" }, S.home.items.map(function (i) {
    var on = i.state === "on" || i.state === "open" || i.state === "playing", can = i.press && i.domain !== "cover";
    return el(can ? "button" : "div", { className: (on ? "on" : "") + (i.wrong ? " wrong" : ""), onclick: can ? function () { api("home_press", { id: i.id }).then(function () { toast("Sent."); setTimeout(function () { load().catch(oops); }, 1500); }).catch(oops); } : null },
      el("span", { className: "emo" }, homePic(i)), el("b", {}, i.name), el("span", {}, stateWord(i)), el("small", {}, i.wrong ? "Outside your range" : can ? homeVerb(i) : i.domain === "cover" ? "Use the admin page" : ""));
  }))];
}

/* ---- Goals and badges ---- */
function goalBar(p) {
  var r = p.goal && S.rewards.find(function (x) { return x.id === p.goal; });
  return r ? el("div", { className: "goal" }, el("span", {}, "Saving for " + (guessIcon(r.title) + " " + r.title).trim()), el("span", {}, stars(Math.min(p.balance, r.quarters)) + " of " + stars(r.quarters)), el("div", { className: "bar" }, el("i", { style: { width: Math.max(0, Math.min(100, 100 * p.balance / r.quarters)) + "%", background: p.color } }))) : null;
}
function badgeSheet(pid) {
  var p = who(pid);
  return [el("h2", {}, p.name + "'s badges"), el("div", { className: "badges" }, p.badges.map(function (b) { return el("div", { className: b.got ? "got" : "" }, el("span", { className: "emo" }, b.icon), b.name, el("div", { className: "bar", style: { visibility: b.got ? "hidden" : "" } }, el("i", { style: { width: b.part * 100 + "%" } }))); }))];
}
/* Cheers once when someone earns a new badge. What's been celebrated is remembered on this screen. */
function newBadges() {
  var had = null, now = {}, fresh = null;
  try { had = JSON.parse(localStorage.getItem("badges") || "null"); } catch (e) { return; }
  kids().forEach(function (p) {
    now[p.id] = p.badges.filter(function (b) { return b.got; }).map(function (b) { return b.id; });
    if (had && had[p.id]) p.badges.forEach(function (b) { if (b.got && had[p.id].indexOf(b.id) < 0) fresh = [p, b]; });
  });
  if (fresh && (sheet || !$("alarm").hidden)) return;  // wait until the screen is free
  try { localStorage.setItem("badges", JSON.stringify(now)); } catch (e) { return; }
  if (fresh) { open(function () { return [el("div", { className: "won" }, el("span", { className: "emo" }, fresh[1].icon), el("h2", {}, fresh[0].name + " earned a badge!"), el("p", {}, fresh[1].name))]; }); confetti(fresh[0].cheer); }
}

function frostDay(md) { return shortDay(S.now.slice(0, 5) + md).split(", ")[1]; }

/* ---- Photo frame. Any touch brings the calendar back. ---- */
var frame = { on: false, order: [], next: 0 };
function frameTick() {
  if (!S) return;
  var box = $("frame"), idle = performance.now() - touched, busy = sheet || !$("alarm").hidden || timerEnds.length;
  /* A screen nobody ever touches takes turns: photos for a while, then the calendar again. */
  var want = S.album.length > 0 && S.slideMinutes > 0 && !busy && idle > S.slideMinutes * 6e4 && (touched > 0 || Math.floor(idle / (S.slideMinutes * 6e4)) % 2 === 1);
  if (want !== frame.on) { frame.on = want; box.hidden = !want; frame.next = 0; if (!want) [].forEach.call(box.querySelectorAll(".pic1"), function (n) { n.remove(); }); }
  if (!want) return;
  var iso = nowParts(), h = +iso.slice(11, 13), d = parseDay(iso), t = iso.slice(11, 16), ahead = S.events.find(function (e) { return e.on === iso.slice(0, 10) && e.start && e.start > t; });
  $("frametext").replaceChildren(el("b", {}, (h % 12 || 12) + iso.slice(13, 16)), el("span", {}, DAYS[d.getUTCDay()] + ", " + MONTHS[d.getUTCMonth()] + " " + d.getUTCDate() + (S.weather ? "  ·  " + deg(S.weather.now.temp) : "")), ahead ? el("span", {}, clock(ahead.start) + "  " + named(ahead)) : "", S.reminders.filter(function (r) { return r.due; }).slice(0, 2).map(function (r) { return el("span", {}, (r.icon || "⏰") + "  " + r.title); }).reduce(function (a, x) { a.append(x); return a; }, el("div", {})));
  if (performance.now() < frame.next) return;
  frame.next = performance.now() + 15000;
  if (!frame.order.length) frame.order = S.album.slice().sort(function () { return Math.random() - .5; });
  var url = "/album/" + frame.order.pop() + ".jpg", img = new Image();
  img.onload = function () {
    if (!frame.on) return;
    var n = el("div", { className: "pic1" }, el("i", { style: { "background-image": "url(" + url + ")" } }), el("img", { src: url, alt: "" }));
    box.insertBefore(n, $("frametext")); n.offsetWidth; n.classList.add("on");
    setTimeout(function () { [].slice.call(box.querySelectorAll(".pic1"), 0, -1).forEach(function (o) { o.remove(); }); }, 2200);
  };
  img.src = url;
}
setInterval(frameTick, 1000);
document.addEventListener("click", function () { if (frame.on) frameTick(); });
