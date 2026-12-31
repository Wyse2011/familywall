/* Shared by the wall and the phone page. Kept simple for older Android browsers. */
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
  var n = el("i", { className: "face" + (p.photo ? " photo" : ""), style: { "--c": p.color } }, p.photo ? null : p.name.slice(0, 1).toUpperCase());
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
  var m = /(\d+)(?:\s*(?:-|–|to)\s*\d+)?\s*(minutes?|mins?|hours?|hrs?)\b/i.exec(s), n = m && +m[1] * (/^h/i.test(m[2]) ? 60 : 1);
  return n && n <= 1440 ? n : 0;
}

/* Stars each when several kids share. Matches the server: rounds up to a quarter star. */
function shareOf(q, n) { return Math.ceil(q / n); }
function starWord(q) { return stars(q) + (Math.abs(q) <= 4 ? " star" : " stars"); }
function listNames(names) { return names.length < 3 ? names.join(" and ") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; }

/* An event's background: one color for one person, or a slanted split with an equal piece for each. */
function splitFill(colors, clear) {
  var n = colors.length, stops = colors.map(function (c, i) { return c + clear + " " + 100 * i / n + "%," + c + clear + " " + 100 * (i + 1) / n + "%"; });
  return "linear-gradient(115deg," + stops.join(",") + "),linear-gradient(var(--card),var(--card))";
}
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
