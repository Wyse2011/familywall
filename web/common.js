/* Shared by the wall, the admin page and the kids' page. Kept simple for older Android browsers. */
var DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
var STAR = "M12 1.8l3.1 6.5 7.1.9-5.2 4.9 1.3 7L12 17.7l-6.3 3.4 1.3-7L1.8 9.2l7.1-.9z";
var starCount = 0;

/* Build a DOM element. Text is always set as text, never as HTML. */
function el(tag, props) {
  var node = document.createElement(tag), i, key;
  for (key in props || {}) {
    if (key === "style") { for (i in props.style) node.style.setProperty(i, props.style[i]); }
    else if (key.slice(0, 2) === "on") node.addEventListener(key.slice(2), props[key]);
    else if (key in node && key !== "list") node[key] = props[key];
    else node.setAttribute(key, props[key]);
  }
  function add(kid) {
    if (Array.isArray(kid)) kid.forEach(add);
    else if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
  }
  for (i = 2; i < arguments.length; i++) add(arguments[i]);
  return node;
}

/* 7 quarter-stars -> "1¾" */
function stars(q) {
  var n = Math.abs(q), whole = Math.floor(n / 4), part = ["", "¼", "½", "¾"][n % 4];
  return (q < 0 ? "−" : "") + (whole || !part ? whole : "") + part;
}

/* A star filled from the left by however many quarters it is worth. */
function starIcon(quarters) {
  var ns = "http://www.w3.org/2000/svg", id = "star" + (++starCount);
  var svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "star");
  svg.setAttribute("aria-hidden", "true");
  function add(parent, tag, attrs) {
    var n = document.createElementNS(ns, tag);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    parent.appendChild(n);
    return n;
  }
  var clip = add(svg, "clipPath", { id: id });
  add(clip, "rect", { x: 1.8, y: 0, width: 20.4 * [0, 0.36, 0.5, 0.64, 1][Math.min(quarters, 4)], height: 24 });
  add(svg, "path", { d: STAR, "class": "star-empty" });
  add(svg, "path", { d: STAR, "class": "star-full", "clip-path": "url(#" + id + ")" });
  return svg;
}

/* Icons for a chore: 6 quarters -> one full star and one half star. */
function starRow(quarters) {
  var row = el("span", { className: "stars" }), left = quarters;
  if (quarters > 12) { row.append(starIcon(4), el("b", {}, "×" + stars(quarters))); return row; }
  while (left > 0) { row.append(starIcon(left)); left -= 4; }
  return row;
}

/* Dates are handled as plain days in UTC, so the screen's own time zone never matters. */
function parseDay(iso) { return new Date(iso.slice(0, 10) + "T00:00:00Z"); }
function isoDay(d) { return d.toISOString().slice(0, 10); }
function addDays(d, n) { return new Date(d.getTime() + n * 864e5); }
function clock(hhmm) {
  var h = +hhmm.slice(0, 2), m = hhmm.slice(3, 5);
  return (h % 12 || 12) + (m === "00" ? "" : ":" + m) + (h < 12 ? "am" : "pm");
}

function times(e) { return e.start ? clock(e.start) + (e.finish ? " to " + clock(e.finish) : "") : "All day"; }

var parentToken = "";
try { parentToken = localStorage.getItem("parent") || ""; } catch (e) { /* storage is optional */ }
function keepToken(t) {
  parentToken = t;
  try { localStorage.setItem("parent", t); } catch (e) { /* stays signed in until reload */ }
}

function api(path, body) {
  var opts = { headers: { "X-Parent": parentToken } };
  if (body) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  return fetch("/api/" + path, opts).then(function (r) {
    return r.json().then(function (data) {
      if (!r.ok) { var err = new Error(data.error || "Something went wrong."); err.status = r.status; throw err; }
      return data;
    });
  });
}

var toastTimer;
function toast(message) {
  var box = document.getElementById("toast");
  box.textContent = message;
  box.className = "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(function () { box.className = ""; }, 3500);
}
/* Colors follow the wall's setting. Auto uses sunset and sunrise when the weather is set up. */
function isDark(s) {
  if (s.theme !== "auto") return s.theme === "dark";
  var day = s.weather && s.weather.days.find(function (d) { return d.on === s.now.slice(0, 10); });
  var now = s.now.slice(0, 16);
  return day ? now < day.sunrise || now >= day.sunset : now.slice(11) < "07:00" || now.slice(11) >= "19:00";
}
function applyTheme(s) { document.documentElement.className = isDark(s) ? "dark" : ""; }

function oops(err) { toast(err.status ? err.message : "Can't reach the server. Trying again soon."); }

/* A person's picture, or their initial when there isn't one. */
function face(p) {
  var n = el("i", { className: "face" + (p.photo ? " photo" : ""), style: { "--c": p.color } }, p.photo ? null : p.id === 0 ? "👪" : p.name.slice(0, 1).toUpperCase());
  if (p.photo) n.style.backgroundImage = "url(/photo/" + p.id + "?v=" + p.photo + ")";
  return n;
}

/* Routines and chores */
var SLOTS = [["", "Any time"], ["morning", "Morning"], ["afternoon", "Afternoon"], ["evening", "Evening"]];
function slotName(c) { return c.slot ? SLOTS.find(function (s) { return s[0] === c.slot; })[1] : ""; }
function dayNames(mask) {
  return mask === "1111111" ? "Every day" : mask === "0111110" ? "School days" : mask === "1000001" ? "Weekends"
    : DAYS.filter(function (d, i) { return mask[i] === "1"; }).map(function (d) { return d.slice(0, 3); }).join(", ");
}
function repeats(c) {
  var day = c.start ? +c.start.slice(8) : 0, end = day % 10 === 1 && day !== 11 ? "st" : day % 10 === 2 && day !== 12 ? "nd" : day % 10 === 3 && day !== 13 ? "rd" : "th";
  if (c.repeat === "once") return "One time";
  if (c.repeat === "daily") return c.every === 1 ? "Every day" : c.every === 2 ? "Every other day" : "Every " + c.every + " days";
  if (c.repeat === "monthly") return (c.every === 12 ? "Every year in " + MONTHS[+c.start.slice(5, 7) - 1] : c.every > 1 ? "Every " + c.every + " months" : "Monthly") + " on the " + day + end;
  return c.every > 1 ? "Every " + c.every + " weeks on " + dayNames(c.days) : dayNames(c.days);
}
function shortDay(iso) { var d = parseDay(iso); return DAYS[d.getUTCDay()].slice(0, 3) + ", " + MONTHS[d.getUTCMonth()].slice(0, 3) + " " + d.getUTCDate(); }
/* Routines first, in the order of the day. */
function inOrder(list) {
  function rank(c) { return (c.kind === "routine" ? 0 : 10) + ["morning", "", "afternoon", "evening"].indexOf(c.slot || ""); }
  return list.slice().sort(function (a, b) { return rank(a) - rank(b) || a.id - b.id; });
}

/* A picture for a chore that doesn't have an emoji yet, guessed from its name. */
var GUESS = [[/teeth|tooth/, "🪥"], [/feed.*(dog|pup)/, "🐶🥣"], [/feed.*cat/, "🐱🥣"], [/feed.*chick/, "🐔🌽"], [/feed.*horse/, "🐴🥕"], [/feed.*(animal|cow)/, "🐄🌾"], [/walk.*dog/, "🐶🦮"], [/dog|pup/, "🐶"], [/cat\b|litter/, "🐱"], [/fish/, "🐟"], [/horse/, "🐴"], [/chicken|egg/, "🐔🥚"], [/reptile|lizard|gecko/, "🦎"], [/snake/, "🐍"],
  [/dishwasher|dishes/, "🍽️🧼"], [/set.*table|table/, "🍽️"], [/make.*bed|\bbed\b/, "🛏️"], [/toy|living room/, "🧸🧺"], [/shower/, "🚿"], [/bath(room)?|toilet/, "🛁🧽"], [/wash.*hand/, "🧼🙌"], [/hair/, "💇"], [/trash|garbage|recycl/, "🗑️"], [/laundry|clothes away/, "🧺👕"], [/sock/, "🧦"], [/dress|clothes|pajama/, "👕"], [/ready.*school|backpack|school/, "🎒"], [/homework/, "✏️📚"], [/read|book/, "📚"], [/piano/, "🎹"], [/vacuum|sweep|floor/, "🧹"], [/wipe|counter|clean|scrub|dust/, "🧽"], [/plant|garden|flower/, "🪴💧"], [/snow|shovel/, "❄️⛏️"], [/leaves|rake/, "🍂"], [/car\b/, "🚗🧽"], [/med(s|icine)|pill|vitamin/, "💊"], [/workout|exercise/, "💪"], [/breakfast/, "🥣"], [/lunch/, "🥪"], [/dinner/, "🍲"], [/mail/, "📬"], [/wood/, "🪵"], [/water/, "💧"], [/screen|tv/, "📺"], [/movie/, "🎬🍿"], [/arcade|game/, "🕹️"], [/ice cream/, "🍦"], [/sleep/, "😴"]];
function guessIcon(title) { var t = title.toLowerCase(), g = GUESS.find(function (x) { return x[0].test(t); }); return g ? g[1] : ""; }
function iconOf(c) { return c.icon || guessIcon(c.title); }
/* Splits text into emoji the way a person counts them. */
function glyphs(s) {
  if (window.Intl && Intl.Segmenter) return Array.from(new Intl.Segmenter().segment(s), function (x) { return x.segment; });
  return s.match(/(?:[\ud800-\udbff][\udc00-\udfff]|[^\s])[\ufe0f\u200d]*/g) || [];
}

/* Recipes */
function lines(s) { return (s || "").split(/\n+/).map(function (x) { return x.trim(); }).filter(Boolean); }
function about(r) { return [r.minutes && (r.minutes < 60 ? r.minutes + " min" : Math.floor(r.minutes / 60) + " hr" + (r.minutes % 60 ? " " + r.minutes % 60 + " min" : "")), r.serves && "serves " + r.serves].filter(Boolean).join(" · "); }
/* "Bake for 25 to 30 minutes" -> 25 minutes, for the timer button beside a step. */
function stepTime(s) {
  var one = "\\d+[- ]\\d+/\\d+|\\d+/\\d+|\\d+(?:\\.\\d+)?", m = new RegExp("(?:^|[^\\d./])(" + one + ")(?:\\s*(?:-|–|to)\\s*(?:" + one + "))?\\s*(minutes?|mins?|hours?|hrs?)\\b", "i").exec(s);
  if (!m) return 0;
  var n = m[1].split(/[- ]/).reduce(function (sum, x) { var f = x.split("/"); return sum + (f[1] ? f[0] / f[1] : +x); }, 0) * (/^h/i.test(m[2]) ? 60 : 1);
  n = Math.round(n);
  return n && n <= 1440 ? n : 0;
}
/* "Sauce:" on a line by itself is a heading, not something to buy or do. */
function isHead(x) { return /:$/.test(x); }
/* Lines with their headings left alone: gives each real line its own number. */
function numbered(s) { var n = 0; return lines(s).map(function (x) { return { text: x, head: isHead(x), n: isHead(x) ? 0 : ++n }; }); }
/* Recipe groups, like Desserts, in ABC order. */
function groupsOf(recipes) { return recipes.map(function (r) { return r.category; }).filter(function (c, i, all) { return c && all.indexOf(c) === i; }).sort(); }
function dinners(recipes) { var some = recipes.filter(function (r) { return r.dinner !== 0; }); return some.length ? some : recipes; }

/* Stars each when several kids share. Matches the server: rounds up to a quarter star. */
function shareOf(q, n) { return Math.ceil(q / n); }
function starWord(q) { return stars(q) + (Math.abs(q) <= 4 ? " star" : " stars"); }
function listNames(names) { return names.length < 3 ? names.join(" and ") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; }

/* An event's background: one color for one person, or a slanted split with an equal piece for each. */
function splitFill(colors, clear) {
  var n = colors.length, stops = colors.map(function (c, i) { return c + clear + " " + 100 * i / n + "%," + c + clear + " " + 100 * (i + 1) / n + "%"; });
  return "linear-gradient(115deg," + stops.join(",") + "),linear-gradient(var(--card),var(--card))";
}
/* Who to show on an event: the family's own color and picture when it's everyone, otherwise each person. */
function crew(e) { return e.family ? [S.familyFace] : e.people.map(function (id) { return S.people.find(function (p) { return p.id === id; }); }).filter(Boolean); }
function everyone() { return S.people.map(function (p) { return p.id; }); }
function isEveryone(ids) { return S.people.length > 1 && S.people.every(function (p) { return ids.indexOf(p.id) >= 0; }); }
/* Picks everybody, or nobody if everybody was already picked. Changes the list it's given. */
function pickFamily(ids) { var all = isEveryone(ids); ids.length = 0; if (!all) everyone().forEach(function (id) { ids.push(id); }); }
function faces(people) { return people.length ? el("span", { className: "faces", title: listNames(people.map(function (p) { return p.name; })) }, people.map(face)) : null; }

/* Labels: their emoji go in front of the name, and their color is used when nobody is picked. */
function labelsOf(e) { return e.labels.map(function (id) { return S.labels.find(function (l) { return l.id === id; }); }).filter(Boolean); }
function named(e) { var icons = labelsOf(e).map(function (l) { return l.icon || ""; }).join(""); return (icons && icons + " ") + e.title; }
function howLong(n) { return n === 0 ? "Today!" : n === 1 ? "Tomorrow" : n + " days"; }

/* How an event repeats, in words. */
function eventRepeats(e) {
  if (!e.repeat) return "";
  var d = parseDay(e.day), n = e.every || 1, unit = { daily: "day", weekly: "week", monthly: "month", yearly: "year" }[e.repeat];
  var on = e.repeat === "weekly" ? " on " + (e.days ? dayNames(e.days) : DAYS[d.getUTCDay()]) : e.repeat === "monthly" ? " on day " + d.getUTCDate() : e.repeat === "yearly" ? " on " + MONTHS[d.getUTCMonth()] + " " + d.getUTCDate() : "";
  return "Every " + (n > 1 ? n + " " + unit + "s" : unit) + on.replace("on Every day", "on every day").replace("on School days", "on school days").replace("on Weekends", "on weekends") + (e.until ? " until " + shortDay(e.until) + ", " + e.until.slice(0, 4) : "");
}
function byTime(t) { return t === "12:00" ? "noon" : clock(t); }

/* ---- Understands short typed or spoken requests, like "add milk and eggs to the shopping list" ---- */
var NUMBERS = { a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, twelve: 12, fifteen: 15, twenty: 20, thirty: 30, forty: 40, "forty-five": 45, sixty: 60, ninety: 90 };
function tidy(s) { s = s.trim().replace(/[.!?]+$/, ""); return s.charAt(0).toUpperCase() + s.slice(1); }
function pieces(s) { return s.split(/\s*,\s*(?:and\s+)?|\s+and\s+/i).map(function (x) { return tidy(x.replace(/^(some|a|an|the)\s+/i, "")); }).filter(Boolean); }
/* Pulls a day and a time out of some words, and gives back what's left. */
function findDay(text, now) {
  var today = parseDay(now), day = null, start = null, rest = " " + text + " ", m;
  function take(re, use) { var hit = re.exec(rest); if (hit && use(hit) !== false) { rest = rest.replace(hit[0], " "); return true; } return false; }
  function time(h, min, half) { h = +h; if (h > 23 || (half && h > 12)) return false; if (half) h = h % 12 + (half.charAt(0).toLowerCase() === "p" ? 12 : 0); else if (h >= 1 && h <= 6) h += 12; start = (h < 10 ? "0" : "") + h + ":" + (min || "00"); }
  take(/\s(?:at |from |@ ?)?(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?m\.?(?=\s|,)/i, function (x) { return time(x[1], x[2], x[3]); }) ||
    take(/\s(?:at |@ ?)(\d{1,2})(?::([0-5]\d))?(?=\s|,)/i, function (x) { return time(x[1], x[2]); }) || take(/\s(?:at )?noon(?=\s|,)/i, function () { start = "12:00"; });
  take(/\s(?:on |for )?(today|tonight|tomorrow)(?=\s|,)/i, function (x) { day = addDays(today, /tom/i.test(x[1]) ? 1 : 0); }) ||
    take(/\s(?:on |for )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?(?=\s|,)/i, function (x) {
      m = MONTHS.findIndex(function (n) { return n.slice(0, 3).toLowerCase() === x[1].toLowerCase(); });
      day = new Date(Date.UTC(today.getUTCFullYear(), m, +x[2])); if (day < today) day = new Date(Date.UTC(today.getUTCFullYear() + 1, m, +x[2]));
    }) || take(/\s(?:on |for )?(\d{1,2})\/(\d{1,2})(?=\s|,)/, function (x) {
      if (+x[1] < 1 || +x[1] > 12 || +x[2] > 31) return false;
      day = new Date(Date.UTC(today.getUTCFullYear(), x[1] - 1, +x[2])); if (day < today) day = new Date(Date.UTC(today.getUTCFullYear() + 1, x[1] - 1, +x[2]));
    }) || take(/\s(?:on |for |this )?(next )?(sun|mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?)(?:day)?(?=\s|,)/i, function (x) {
      var want = DAYS.findIndex(function (n) { return n.slice(0, 3).toLowerCase() === x[2].slice(0, 3).toLowerCase(); }), gap = (want - today.getUTCDay() + 7) % 7 || 7;
      day = addDays(today, gap + (x[1] && gap < 7 - today.getUTCDay() ? 7 : 0));
    });
  return { day: day && isoDay(day), start: start, rest: rest.replace(/\s+/g, " ").trim() };
}
function understand(said, now) {
  var t = said.trim().replace(/^(hey |ok(ay)? )?(google|wall|family wall)[, ]+/i, "").replace(/^(please|can you|could you) /i, ""), m;
  if (!t) return null;
  if (/\btimer\b/i.test(t)) {
    m = /(\d+|[a-z-]+)[ -](second|sec|minute|min|hour|hr)s?\b/i.exec(t);
    var n = m && (+m[1] || NUMBERS[m[1].toLowerCase()]), half = /and a half/i.test(t) ? 1.5 : 1;
    if (!n) return { kind: "unsure", why: "How long should the timer be? Try “10 minute pasta timer”." };
    var unit = m[2].charAt(0).toLowerCase(), name = tidy(t.replace(m[0], " ").replace(/\band a half\b|\b(set|start|make|add|a|an|the|my|for|called|named|timer|of)\b/gi, " ").replace(/\s+/g, " "));
    return { kind: "timer", name: (name || "Timer").slice(0, 30), seconds: Math.round(n * half * (unit === "h" ? 3600 : unit === "m" ? 60 : 1)) };
  }
  m = /^(?:add|put) (.+?) (?:to|on|onto) (?:the |my |our )?(?:shopping|grocery|groceries|walmart|store)(?: list)?$/i.exec(t.replace(/[.!?]+$/, "")) || /^(?:buy|get|pick up|we need|we're out of|need) (.+)$/i.exec(t.replace(/[.!?]+$/, ""));
  if (m) return { kind: "shop", items: pieces(m[1]) };
  m = /^(?:leave a |post a |add a )?(?:note|message)(?: for everyone| to everyone)?[:,]? (?:that says |saying |that )?(.+)$/i.exec(t) || /^(?:tell|remind) (?:everyone|the family|everybody) (?:that |to )?(.+)$/i.exec(t);
  if (m) return { kind: "note", text: tidy(m[1]) };
  m = /^remind (?:me|us) (?:to |about )?(.+)$/i.exec(t);
  var d = findDay(m ? m[1] : t.replace(/^(?:add|schedule|put|create|new|make) (?:an? )?(?:(?:event|appointment) (?:for |called )?)?/i, ""), now);
  d.rest = tidy(d.rest.replace(/\b(?:to|on) (?:the |my |our )?calendar\b/i, "").replace(/^(?:to|for|on)\s+/i, "").replace(/\s+(?:on|at|for)$/i, "").replace(/\s+/g, " "));
  if (m) return { kind: "reminder", title: d.rest, day: d.day || now.slice(0, 10), start: d.start || "17:00" };
  if (d.day || d.start) return d.rest ? { kind: "event", family: /\b(family|everyone|everybody)\b/i.test(d.rest), title: d.rest, day: d.day || now.slice(0, 10), start: d.start || "" } : { kind: "unsure", why: "What should the event be called?" };
  return { kind: "unsure", why: "Try “add milk to the shopping list”, “dentist Tuesday at 3pm”, “20 minute laundry timer” or “note: pizza tonight”." };
}
function explain(u) {
  if (u.kind === "timer") return "Start a " + (u.seconds % 3600 === 0 ? u.seconds / 3600 + " hour" : u.seconds >= 60 ? Math.round(u.seconds / 6) / 10 + " minute" : u.seconds + " second") + " timer: " + u.name;
  if (u.kind === "shop") return "Add to shopping: " + u.items.join(", ");
  if (u.kind === "note") return "Post a note: " + u.text;
  if (u.kind === "reminder") return "Remind us: " + u.title + ", " + shortDay(u.day) + " at " + clock(u.start);
  if (u.kind === "event") return "Add to the calendar" + (u.family ? " for the whole family" : "") + ": " + u.title + ", " + shortDay(u.day) + (u.start ? " at " + clock(u.start) : ", all day");
  return u.why;
}
function obey(u) {
  if (u.kind === "timer") return api("timer_add", { name: u.name, seconds: u.seconds });
  if (u.kind === "shop") return api("shop_many", { items: u.items });
  if (u.kind === "note") return api("note_add", { text: u.text });
  if (u.kind === "reminder") return api("save", { kind: "reminder", title: u.title, next: u.day + "T" + u.start });
  return api("save", { kind: "event", title: u.title, day: u.day, start: u.start || null, people: u.family ? everyone() : [] });
}
/* Listening needs a secure address (https) and a browser that can do it. */
function ear() { return window.isSecureContext && (window.SpeechRecognition || window.webkitSpeechRecognition); }
function listen(got) {
  var Ear = ear(), r = new Ear(); r.lang = "en-US"; r.interimResults = false;
  r.onresult = function (e) { got(e.results[0][0].transcript); };
  r.onerror = function (e) { toast(e.error === "not-allowed" ? "Allow the microphone for this page first." : "I didn't catch that."); };
  r.start(); toast("Listening…");
}

/* Picks a dinner: better-rated recipes come up more often, and nothing from the last week if there's enough else. */
function pickDinner(recipes, today, skip) {
  recipes = dinners(recipes);
  var fresh = recipes.filter(function (r) { return r.id !== skip && (!r.last || (parseDay(today) - parseDay(r.last)) / 864e5 > 6); });
  var pool = fresh.length ? fresh : recipes.filter(function (r) { return r.id !== skip; });
  if (!pool.length) pool = recipes;
  var weights = pool.map(function (r) { return Math.pow(r.rating || 6, 1.5); }), at = Math.random() * weights.reduce(function (a, b) { return a + b; }, 0);
  for (var i = 0; i < pool.length; i++) { at -= weights[i]; if (at <= 0) return pool[i]; }
  return pool[pool.length - 1];
}
function mealsOn(iso) { return ["breakfast", "lunch", "dinner"].map(function (s) { return S.meals.find(function (m) { return m.day === iso && m.slot === s; }); }).filter(Boolean); }
function howMuch(p) { return (Math.round(p.qty * 100) / 100) + (p.unit ? " " + p.unit : ""); }
function useBy(p) {
  if (!p.expires) return "";
  var left = (parseDay(p.expires) - parseDay(S.now)) / 864e5;
  return left < 0 ? "Past its date (" + shortDay(p.expires) + ")" : left === 0 ? "Use today" : left === 1 ? "Use by tomorrow" : "Use by " + shortDay(p.expires);
}
function stateWord(i) { var n = parseFloat(i.state); return !isNaN(n) && isFinite(i.state) ? Math.round(n * 10) / 10 + (i.unit || "") : tidy(i.state.replace(/_/g, " ")); }
function homePic(i) { return { light: "💡", "switch": "🔌", fan: "🌀", cover: "🚪", lock: "🔒", scene: "✨", script: "✨", media_player: "🎵", climate: "🌡️", binary_sensor: "🚪", sensor: /°|^[FC]$/.test(i.unit || "") ? "🌡️" : /%/.test(i.unit || "") ? "💧" : "📟" }[i.domain] || "🏠"; }
function homeVerb(i) { return i.domain === "cover" ? (i.state === "open" ? "Close" : "Open") : i.domain === "scene" || i.domain === "script" ? "Run" : i.domain === "media_player" ? (i.state === "playing" ? "Pause" : "Play") : i.state === "on" ? "Turn off" : "Turn on"; }

/* Bits of color, or the kid's own emoji, when something is finished. */
function confetti(cheer) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || !document.body.animate) return;
  var colors = ["#f2b01e", "#0f8f8c", "#d9573f", "#7a5bc7", "#3d83d1"], w = innerWidth, h = innerHeight, faces = cheer ? glyphs(cheer) : [];
  for (var i = 0; i < 36; i++) (function (b) {
    if (faces.length && i % 2) { b.className = "bit emobit"; b.textContent = faces[(i >> 1) % faces.length]; } else b.style.background = colors[i % 5]; b.style.left = w / 2 + "px"; b.style.top = h * .62 + "px";
    document.body.append(b);
    var x = (Math.random() - .5) * w * .9, y = -Math.random() * h * .45 - h * .08;
    b.animate([{ transform: "translate(0,0)", opacity: 1 }, { transform: "translate(" + x * .8 + "px," + y + "px) rotate(300deg)", opacity: 1, offset: .45 }, { transform: "translate(" + x + "px," + h * .4 + "px) rotate(800deg)", opacity: 0 }], { duration: 1300 + Math.random() * 600, easing: "ease-out" }).onfinish = function () { b.remove(); };
  })(el("i", { className: "bit" }));
}

/* If the server can't be reached, show a friendly screen instead of a dead page, and keep
   checking so the app comes back on its own once the connection returns. On the Tailscale
   address it points you at the Tailscale app; on the home network it just says "reconnecting". */
function reachGuard() {
  var box = null, busy = false;
  var viaTailscale = /\.ts\.net$/i.test(location.hostname);

  function btn(bg) {
    return { display: "block", width: "100%", margin: "8px 0 0", padding: "13px", "font-size": "16px",
      "font-weight": "600", color: "#fff", background: bg, border: "0", "border-radius": "10px", cursor: "pointer" };
  }
  function openTailscale() { try { location.href = "intent://#Intent;package=com.tailscale.ipn;end"; } catch (e) {} }
  function retry() { busy = false; check(); }

  function show() {
    if (box) return;
    box = el("div", { id: "reachGuard", style: { position: "fixed", inset: "0", zIndex: "99999",
        background: "rgba(16,20,28,.94)", color: "#fff", display: "flex", "align-items": "center",
        "justify-content": "center", padding: "24px", "text-align": "center", font: "16px/1.4 system-ui, sans-serif" } },
      el("div", { style: { "max-width": "320px" } },
        el("div", { style: { "font-size": "40px", "margin-bottom": "12px" } }, "📡"),
        el("div", { style: { "font-size": "20px", "font-weight": "700", "margin-bottom": "8px" } }, "Can't reach Family Wall"),
        el("div", { style: { opacity: ".85", "margin-bottom": "18px" } }, viaTailscale
            ? "Make sure Tailscale is connected. I'll reconnect on my own as soon as it is."
            : "Trying to reconnect\u2026"),
        viaTailscale ? el("button", { onclick: openTailscale, style: btn("#2563eb") }, "Open Tailscale") : null,
        el("button", { onclick: retry, style: btn("#394150") }, "Try again")));
    document.body.append(box);
  }
  function hide() { if (box) { box.remove(); box = null; } }

  function check() {
    if (busy) return;
    busy = true;
    var done = false, ctrl = ("AbortController" in window) ? new AbortController() : null;
    var t = setTimeout(function () { done = true; if (ctrl) ctrl.abort(); busy = false; show(); }, 4500);
    fetch("/api/ping?t=" + Date.now(), { cache: "no-store", signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { if (done) return; clearTimeout(t); busy = false; if (r && r.ok) hide(); else show(); })
      .catch(function () { if (done) return; clearTimeout(t); busy = false; show(); });
  }

  check();
  setInterval(check, 8000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) retry(); });
  window.addEventListener("online", retry);
}
