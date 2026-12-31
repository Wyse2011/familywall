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
  for (i = 2; i < arguments.length; i++) {
    [].concat(arguments[i]).forEach(function (kid) {
      if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
    });
  }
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
