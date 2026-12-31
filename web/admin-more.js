/* The admin page's newer screens: meals, pantry, notes, lists, photos, smart home, and everything that connects to the outside. */
function gap(n) { return el("div", { style: { height: (n || 12) + "px" } }); }
function wide(label, go, more) { return el("button", Object.assign({ className: "wide", onclick: go }, more), label); }
function note(text) { return el("p", { className: "sub", style: { margin: "4px 0 10px" } }, text); }
function howto(n, text) { return el("div", { className: "row", style: { "align-items": "flex-start", "margin-top": "10px" } }, el("b", { className: "num" }, String(n)), el("span", { className: "grow" }, text)); }
function stamp(at) { return shortDay(at) + ", " + clock(at.slice(11, 16)); }
function jump(name) { return function () { openTab(name); }; }
function loadScript(src) { return new Promise(function (ok, no) { var s = el("script", { src: src, onload: ok, onerror: function () { no(new Error("load")); } }); document.head.append(s); }); }

/* ---- Type or say anything ---- */
var heard = null;
function sayBox() {
  var box = el("input", { id: "say", "aria-label": "Add anything by typing or talking", placeholder: "Try “dentist Tue at 3pm”", autocomplete: "off", maxLength: 200 });
  function go(words) { if (words.trim()) { box.blur(); heard = understand(words, S.now); draw(); } }
  return [el("form", { className: "row say", onsubmit: function (e) { e.preventDefault(); go(box.value); } }, box,
      ear() && el("button", { type: "button", "aria-label": "Talk", onclick: function () { listen(go); } }, "🎤"), el("button", { type: "submit", className: "main" }, "Add")),
    heard && el("div", { className: "card" }, el("b", {}, heard.kind === "unsure" ? "I'm not sure what to do with that." : explain(heard)), heard.kind === "unsure" && el("p", { className: "sub" }, heard.why),
      el("div", { className: "acts", style: { "margin-top": "10px" } }, el("button", { onclick: function () { heard = null; draw(); } }, heard.kind === "unsure" ? "OK" : "No"),
        heard.kind === "event" && el("button", { onclick: function () { var h = heard; heard = null; leave(); tab = "calendar"; editEvent({ title: h.title, day: h.day, start: h.start, people: h.family ? everyone() : [] }); } }, "Change"),
        heard.kind !== "unsure" && el("button", { className: "main", onclick: function () { var h = heard; heard = null; obey(h).then(function () { seen = ""; return refresh(); }).then(function () { toast(h.kind === "timer" ? "Timer started." : "Added."); }).catch(oops); } }, "Yes")))];
}

/* ---- Cards on Home about things that need someone ---- */
function homeCards() {
  function card(pic, title, sub, buttons) { return el("div", { className: "card" }, el("div", { className: "row" }, el("span", { className: "emo2" }, pic), el("div", { className: "grow" }, el("b", {}, title), sub && el("div", { className: "sub" }, sub))), buttons && el("div", { className: "acts", style: { "margin-top": "10px" } }, buttons)); }
  var today = S.now.slice(0, 10), bad = S.home && S.home.ok ? S.home.items.filter(function (i) { return i.wrong; }) : [];
  return [S.banners.map(function (e) { return el("div", { className: "ban" }, el("b", {}, named(e)), (e.on === today ? "Today" : "Tomorrow") + (e.start ? " at " + clock(e.start) : "")); }),
    S.checks.length > 0 && el("button", { className: "item row", style: { "--c": "#1d6b43" }, onclick: jump("checks") }, el("span", { className: "emo2" }, "✅"), el("span", { className: "grow" }, S.checks.length + (S.checks.length === 1 ? " chore needs" : " chores need") + " your OK"), "›"),
    S.found.length > 0 && el("button", { className: "item row", style: { "--c": "#1f5596" }, onclick: jump("mail") }, el("span", { className: "emo2" }, "✉️"), el("span", { className: "grow" }, S.found.length + (S.found.length === 1 ? " event" : " events") + " found in your email"), "›"),
    S.reminders.filter(function (r) { return r.due; }).map(function (r) { return card(r.icon || "⏰", r.title, "Due " + stamp(r.next), [el("button", { onclick: function () { act("reminder_later", { id: r.id, minutes: 60 }, "I'll remind you in an hour."); } }, "In an hour"), el("button", { className: "main", onclick: function () { act("reminder_done", { id: r.id }, "Done."); } }, "Done")]); }),
    S.water !== null && card("🧊", "Check the livestock water", "Getting down to " + S.water + "° soon"),
    bad.map(function (i) { return card("🌡️", i.name + " is at " + stateWord(i), "Outside the range you set"); }),
    S.away.map(function (a) { return card("🚗", (person(a.person) || {}).name + (a.minutes ? " is about " + a.minutes + " min from home" : " is " + a.miles + " miles from home"), a.miles + " miles away, updated " + (a.age < 2 ? "just now" : a.age + " min ago")); })];
}
function drawChecks() {
  show(el("h1", {}, "Needs your OK"), note("Stars are added when you approve."), S.checks.map(function (c) {
    var p = person(c.person);
    return el("div", { className: "card" }, el("div", { className: "row" }, face(p), el("div", { className: "grow" }, el("b", {}, (iconOf(c) ? iconOf(c) + " " : "") + c.title), el("div", { className: "sub" }, p.name + " · " + shortDay(c.day) + " · " + starWord(c.quarters)))),
      el("div", { className: "acts" }, el("button", { onclick: function () { act("check", { chore: c.chore, day: c.day, ok: false }, "Back on " + p.name + "'s list."); } }, "Not done yet"), el("button", { className: "main", onclick: function () { act("check", { chore: c.chore, day: c.day, ok: true }, p.name + " got " + starWord(c.quarters) + "."); } }, "Looks good")));
  }), !S.checks.length && el("p", {}, "Nothing is waiting."));
}

/* ---- Meals ---- */
var SLOTNAME = { breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner" };
function drawMeals() {
  var from = parseDay(cursor), today = S.now.slice(0, 10), days = [0, 1, 2, 3, 4, 5, 6].map(function (n) { return isoDay(addDays(from, n)); });
  function move(n) { cursor = isoDay(addDays(from, n)); draw(); refresh().catch(oops); }
  show(el("h1", {}, "Meals"), el("div", { className: "row", style: { "margin-bottom": "10px" } }, el("button", { "aria-label": "Week before", onclick: function () { move(-7); } }, "‹"), el("b", { className: "grow", style: { "text-align": "center" } }, shortDay(days[0]) + " to " + shortDay(days[6])), el("button", { "aria-label": "Week after", onclick: function () { move(7); } }, "›")),
    days.map(function (iso) {
      return el("div", { className: "card" }, el("b", {}, iso === today ? "Today" : DAYS[parseDay(iso).getUTCDay()], el("span", { className: "sub" }, "  " + shortDay(iso).split(", ")[1])),
        ["dinner", "breakfast", "lunch"].map(function (slot) {
          var m = S.meals.find(function (x) { return x.day === iso && x.slot === slot; }), r = m && m.recipe && S.recipes.find(function (x) { return x.id === m.recipe; });
          if (!m && slot !== "dinner") return null;
          return el("div", { className: "row meal" }, el("button", { className: "grow", onclick: function () { editMeal(iso, slot, m); } }, m ? [el("span", { className: "emo2" }, (r && r.icon) || "🍽️"), el("span", {}, m.title, el("span", { className: "sub" }, SLOTNAME[slot] + (m.start ? ", start at " + clock(m.start) : "")))] : el("span", { className: "sub" }, "+ Add dinner")), r && el("button", { onclick: function () { openRecipe(r.id); } }, "Recipe"));
        }),
        el("div", { className: "row" }, ["breakfast", "lunch"].map(function (slot) { return S.meals.some(function (x) { return x.day === iso && x.slot === slot; }) ? null : el("button", { className: "small", onclick: function () { editMeal(iso, slot); } }, "+ " + SLOTNAME[slot]); })));
    }),
    wide("Put this week's ingredients on the shopping list", function () { api("meals_shop", { from: days[0] }).then(function (d) { toast(d.added ? "Added " + d.added + " to shopping." : "Nothing new to add."); return refresh(); }).catch(oops); }),
    note("Uses the recipes you picked above. Leaves out anything in your pantry."));
}
function editMeal(day, slot, m) {
  m = m || {};
  form(SLOTNAME[slot] + ", " + shortDay(day), [{ key: "recipe", label: "From your recipes", options: [[0, "Something else"]].concat(S.recipes.map(function (r) { return [r.id, (r.icon ? r.icon + " " : "") + r.title + (r.rating ? " (" + r.rating + "/10)" : "")]; })), value: m.recipe || 0 },
    { key: "title", label: "Or type it", value: m.recipe ? "" : m.title || "" }, { key: "start", label: "Remind us when to start it, like for the crockpot (optional)", type: "time", value: m.start || "" }], function (v) {
      if (!v.recipe && !v.title.trim()) return toast("Pick a recipe or type a meal.");
      act("meal_set", { day: day, slot: slot, recipe: v.title.trim() ? null : v.recipe, title: v.title.trim() || null, start: v.start || null }, "Saved.");
    }, m.title && function () { act("meal_set", { day: day, slot: slot }, "Removed."); });
  if (dinners(S.recipes).length > 1) app.append(wide("🎲 Pick one for us", function () { var pick = document.getElementById("f-recipe"); pick.value = String(pickDinner(S.recipes, S.now, +pick.value).id); document.getElementById("f-title").value = ""; }), note("Favorites with higher ratings come up more. Recent meals sit out for a week."));
}
function recipeLink() {
  form("Recipe from a web page", [{ key: "url", label: "Paste the recipe's address", type: "url", value: "" }], function (v) {
    toast("Reading the page…");
    api("recipe_link", { url: v.url.trim() }).then(function (d) { editRecipe(d.recipe); toast("Check it over, then save."); }).catch(oops);
  });
}
/* Sorts a pasted recipe into name, ingredients and steps. The headings do most of the work. */
function sortRecipe(text) {
  var part = "", got = { title: "", ingredients: [], steps: [], link: "", serves: null, minutes: null }, headed = /^\W*(ingredients?|directions?|instructions?|method|steps|preparation)\W*$/im.test(text);
  lines(text).forEach(function (x, i) {
    var plain = x.replace(/[*_#]/g, "").trim(), m;
    if (!plain) return;
    if (/^\W*ingredients?\W*$/i.test(plain)) { part = "ingredients"; return; }
    if (/^\W*(directions?|instructions?|method|steps|preparation)\W*$/i.test(plain)) { part = "steps"; return; }
    if (/^notes?\W*$/i.test(plain)) { got.steps.push("Notes:"); part = "steps"; return; }
    if (/^https?:\/\/\S+$/.test(plain)) { got.link = plain; return; }
    if ((m = /^(?:serves|servings|yields?|makes)\W*(\d+)/i.exec(plain)) && plain.length < 40) { got.serves = +m[1]; return; }
    if ((m = /^total(?: time)?\W*(?:(\d+)\s*h\w*)?\s*(?:(\d+)\s*m\w*)?$/i.exec(plain)) && (m[1] || m[2])) { got.minutes = 60 * (+m[1] || 0) + (+m[2] || 0); return; }
    if (/^(prep|cook|total)(ping|ing)?(?: time)?\W/i.test(plain) && plain.length < 40 && !part) return;
    if (!got.title) { got.title = plain.slice(0, 80); return; }
    var bare = x.replace(/^[\s•▢□☐✓*·–—-]+(?=\S)/, "");
    if (!headed) { if (part !== "steps" && (/^[\d¼½¾⅓⅔⅛]/.test(bare) && !/^\d+[.)]\s/.test(bare) || bare.length < 32 && !/[.!]$/.test(bare))) part = "ingredients"; else part = "steps"; }
    if (part === "ingredients") got.ingredients.push(bare);
    else if (part === "steps") { var step = bare.replace(/^(step\s*)?\d+\s*[.):]\s*/i, ""); if (step && !/^step\s*\d+$/i.test(step)) got.steps.push(step); }
  });
  got.ingredients = got.ingredients.join("\n"); got.steps = got.steps.join("\n");
  return got;
}
function pasteRecipe() {
  form("Paste a recipe", [{ key: "paste", label: "Copy the whole recipe from anywhere, with its name on the first line", type: "area", value: "" }], function (v) {
    var r = sortRecipe(v.paste);
    if (!r.title) return toast("Paste the recipe first.");
    r.category = group; editRecipe(r); dirty = true; toast("Check it over, then save.");
  });
  app.querySelector("[type=submit]").textContent = "Sort it out";
}
/* In a kid's profile: how to put their own page on a tablet. */
function kidTablet(p) {
  var pic = el("img", { alt: "Code that opens the kids' page", style: { width: "150px", "border-radius": "12px", background: "#fff", display: "block" } }), url = location.origin + "/kids", pin = el("input", { id: "kidpin", inputMode: "numeric", maxLength: 8, autocomplete: "off", placeholder: p.hasPin ? "Type a new one to change it" : "4 to 8 digits" });
  function save(body, words) { api("kid_pin", Object.assign({ person: p.id }, body)).then(load).then(function () { editPerson(person(p.id)); toast(words); }).catch(oops); }
  app.append(el("h2", {}, p.name + "'s tablet"), el("div", { className: "card" }, el("div", { className: "row", style: { "align-items": "flex-start", "flex-wrap": "wrap" } }, pic, el("div", { className: "grow", style: { "min-width": "200px" } }, howto(1, "On the tablet, point the camera at this code, or open " + url), howto(2, "On an iPad, tap Share, then Add to Home Screen. It opens full screen like an app."), howto(3, "Open it from the new icon and tap " + p.name + "."))),
    el("form", { onsubmit: function (e) { e.preventDefault(); if (pin.value) save({ pin: pin.value }, "PIN saved. " + p.name + "'s tablets will ask for it."); } }, el("label", { htmlFor: "kidpin" }, p.hasPin ? p.name + " has a PIN" : "PIN (optional), so a brother or sister can't sign in as " + p.name), el("div", { className: "row" }, pin, el("button", { type: "submit", className: "lit" }, "Save"))),
    el("div", { className: "acts" }, p.hasPin > 0 && el("button", { onclick: function () { save({}, "PIN removed."); } }, "Remove PIN"), el("button", { onclick: function () { save({ keep: true }, p.name + " is signed out everywhere."); } }, "Sign out " + p.name + "'s tablets"))));
  (window.qrcode ? Promise.resolve() : loadScript("/qr.js")).then(function () { var q = window.qrcode(0, "M"); q.addData(url); q.make(); pic.src = q.createDataURL(5, 10); }).catch(function () { pic.hidden = true; });
}
/* Shown on each recipe: everyone gives it 1 to 10. */
function rateBox(r) {
  return el("div", { className: "card" }, el("b", {}, "How was it?"), note("Everyone gives it a score from 1 to 10."), S.people.map(function (p) {
    var had = (r.ratings || []).find(function (x) { return x.person === p.id; });
    var pick = el("select", { "aria-label": p.name + "'s score", style: { width: "90px" }, onchange: function () { if (pick.value) api("rate", { recipe: r.id, person: p.id, score: +pick.value }).then(function () { toast("Saved."); return load(); }).catch(oops); } }, [""].concat([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]).map(function (n) { return el("option", { value: String(n) }, n === "" ? "–" : String(n)); }));
    pick.value = had ? String(had.score) : "";
    return el("div", { className: "row", style: { "margin-top": "8px" } }, face(p), el("span", { className: "grow" }, p.name), pick);
  }));
}

/* ---- Pantry, fridge and freezers ---- */
var SPOTS = ["Pantry", "Fridge", "Kitchen freezer", "Chest freezer", "Garage freezer"], GROUPS = ["Food", "Meat", "Leftovers", "Produce", "Household"], shelf = "";
function drawPantry() {
  var spots = S.pantry.map(function (p) { return p.spot; }).filter(function (x, i, all) { return all.indexOf(x) === i; });
  var tests = { "": function () { return true; }, soon: function (p) { return p.soon && p.qty > 0; }, short: function (p) { return p.short; }, meat: function (p) { return p.group === "Meat"; } };
  var some = S.pantry.filter(tests[shelf] || function (p) { return p.spot === shelf; });
  function pill(id, name, n) { return el("button", { className: "pill", style: { "--c": "var(--ink)" }, "aria-pressed": shelf === id, onclick: function () { shelf = id; draw(); } }, name + (n ? " " + n : "")); }
  function count(k) { return S.pantry.filter(tests[k]).length; }
  show(el("h1", {}, "Pantry and freezers"), el("div", { className: "acts", style: { "margin-top": 0 } }, el("button", { className: "main", onclick: function () { editPantry(); } }, "Add"), el("button", { className: "lit", onclick: function () { scan(function (title) { editPantry({ title: title }); }); } }, "Scan"), el("button", { className: "lit", onclick: function () { editPantry({ spot: "Fridge", group: "Leftovers", expires: isoDay(addDays(parseDay(S.now), 4)) }); } }, "Leftovers")),
    el("div", { className: "people wraps" }, pill("", "All"), pill("soon", "Use soon", count("soon")), pill("short", "Running low", count("short")), count("meat") > 0 && pill("meat", "Meat", count("meat")), spots.length > 1 && spots.map(function (s) { return pill(s, s); })), gap(8),
    spots.map(function (s) {
      var here = some.filter(function (p) { return p.spot === s; });
      return here.length ? [el("h2", {}, s)].concat(here.map(function (p) {
        function set(n) { api("pantry_use", { id: p.id, qty: Math.max(0, Math.round(n * 100) / 100) }).then(function (d) { if (d.low) toast(p.title + " is running low. It's on the shopping list."); seen = ""; return refresh(); }).catch(oops); }
        return el("div", { className: "card row stock" }, el("button", { className: "grow", onclick: function () { editPantry(p); } }, el("b", {}, p.title), el("span", { className: "sub" + (p.soon ? " late" : "") }, [p.group !== "Food" && p.group, useBy(p), p.short && "Running low"].filter(Boolean).join(" · "))),
          el("button", { className: "round", "aria-label": "Use one " + p.title, onclick: function () { set(p.qty - 1); } }, "−"), el("b", { className: "qty" }, howMuch(p)), el("button", { className: "round", "aria-label": "Add one " + p.title, onclick: function () { set(p.qty + 1); } }, "+"));
      })) : null;
    }).reduce(function (a, b) { return a.concat(b || []); }, []), !some.length && el("p", {}, S.pantry.length ? "Nothing here." : "Keep track of what's in the pantry, fridge and each freezer. Things that run low go on the shopping list by themselves."));
}
function editPantry(p) {
  p = p || {};
  var spots = SPOTS.concat(S.pantry.map(function (x) { return x.spot; })).filter(function (x, i, all) { return all.indexOf(x) === i; });
  form(p.id ? "Edit" : "Add to the pantry", [{ key: "title", label: "What", value: p.title || "" }, { key: "spot", label: "Where", text: true, options: spots.map(function (s) { return [s, s]; }).concat([["", "Somewhere new"]]), value: p.spot || (spots.indexOf(shelf) >= 0 ? shelf : "Pantry") }, { key: "other", label: "Name of the new place (only if it's somewhere new)", value: "" },
    { key: "group", label: "Kind", text: true, options: GROUPS.map(function (g) { return [g, g]; }), value: p.group || (shelf === "meat" ? "Meat" : "Food") }, { key: "qty", label: "How many", type: "amount", value: p.qty != null ? p.qty : 1 }, { key: "unit", label: "Unit, like lb or cans (optional)", value: p.unit || "" },
    { key: "low", label: "Add to the shopping list when it's down to (optional)", type: "amount", value: p.low != null ? p.low : "" }, { key: "expires", label: "Use by (optional)", type: "date", value: p.expires || "" }], function (v) {
      v.spot = v.spot || v.other.trim(); delete v.other;
      if (!v.spot) return toast("Name the new place.");
      if (v.qty === null) return toast("How many are there?");
      saver("pantry", p.id)(v);
    }, remover("pantry", p.id));
}

/* ---- Barcodes. Uses the ZXing library, so it works in any phone browser from a photo. ---- */
function readCode(img) {
  var Z = window.ZXing, hints = new Map([[Z.DecodeHintType.TRY_HARDER, true], [Z.DecodeHintType.POSSIBLE_FORMATS, [Z.BarcodeFormat.UPC_A, Z.BarcodeFormat.UPC_E, Z.BarcodeFormat.EAN_13, Z.BarcodeFormat.EAN_8]]]);
  var w = img.naturalWidth, h = img.naturalHeight, tries = [];
  [1100, 1700, 700].forEach(function (size) { [1, .6].forEach(function (part) { [0, 1].forEach(function (turn) { tries.push([size, part, turn]); }); }); });
  for (var i = 0; i < tries.length; i++) {
    var part = tries[i][1], cw = w * part, ch = h * part, k = Math.min(1.5, tries[i][0] / Math.max(cw, ch)), a = Math.round(cw * k), b = Math.round(ch * k), turn = tries[i][2];
    var c = el("canvas", { width: turn ? b : a, height: turn ? a : b }), g = c.getContext("2d");
    if (turn) { g.translate(b, 0); g.rotate(Math.PI / 2); }
    g.drawImage(img, (w - cw) / 2, (h - ch) / 2, cw, ch, 0, 0, a, b);
    try { return new Z.MultiFormatReader().decode(new Z.BinaryBitmap(new Z.HybridBinarizer(new Z.HTMLCanvasElementLuminanceSource(c))), hints).getText(); } catch (e) { /* try the next size */ }
  }
  return "";
}
function scan(use) {
  var file = el("input", { type: "file", id: "scan", accept: "image/*", hidden: true, onchange: function () {
    var pic = file.files[0], img = new Image(); file.remove();
    if (!pic) return;
    toast("Reading the barcode…");
    var url = URL.createObjectURL(pic);
    img.onerror = function () { toast("That picture couldn't be opened."); };
    img.onload = function () {
      (window.ZXing ? Promise.resolve() : loadScript("/zxing.js")).then(function () {
        var code = readCode(img); URL.revokeObjectURL(url);
        if (!code) return toast("Couldn't read that. Hold the phone steady with the barcode filling most of the picture.");
        return api("barcode", { code: code }).then(function (d) {
          if (d.title) return use(d.title);
          form("New barcode", [{ key: "title", label: "What is it? It'll be remembered for next time.", value: "" }], function (v) { api("barcode_name", { code: code, title: v.title }).then(function () { editing = false; use(v.title); }).catch(oops); });
        });
      }).catch(oops);
    };
    img.src = url;
  } });
  file.setAttribute("capture", "environment"); document.body.append(file); file.click();
}

/* ---- Notes and lists ---- */
function drawNotes() {
  var words = el("textarea", { id: "words", maxLength: 300, placeholder: "Leave a note for the wall", "aria-label": "Note" });
  show(el("h1", {}, "Family notes"), el("form", { className: "card", onsubmit: function (e) { e.preventDefault(); if (words.value.trim()) act("note_add", { text: words.value, person: S.me }, "Posted."); } }, words, el("div", { className: "acts", style: { "margin-top": "8px" } }, el("button", { className: "main", type: "submit" }, "Post"))),
    S.notes.map(function (n) { var p = person(n.person); return el("div", { className: "card row", style: { "align-items": "flex-start" } }, p && face(p), el("div", { className: "grow" }, el("div", { style: { "white-space": "pre-wrap" } }, n.body), el("div", { className: "sub" }, (p ? p.name + " · " : "") + stamp(n.at))), el("button", { className: "round", "aria-label": "Remove note", onclick: function () { act("note_delete", { id: n.id }, "Removed."); } }, "✕")); }),
    !S.notes.length && el("p", {}, "No notes yet. They show up on the wall right away."));
}
var openList = 0, STARTERS = { Camping: ["Tent", "Sleeping bags", "Stove and fuel", "Cooler", "Headlamps", "Matches", "First aid kit", "Bug spray", "Bear spray", "Water jugs", "Rain jackets", "Trash bags"], Swim: ["Swimsuits", "Towels", "Goggles", "Sunscreen", "Dry clothes", "Snacks", "Water bottles"], "School bag": ["Homework folder", "Lunch", "Water bottle", "Coat", "Library books"], Overnight: ["Pajamas", "Toothbrush", "Clothes", "Underwear and socks", "Phone chargers", "Medicine", "Favorite blanket"] };
function drawLists() {
  var list = S.lists.find(function (l) { return l.id === openList; });
  if (list) {
    var box = el("input", { id: "thing", placeholder: "Add something", maxLength: 80, "aria-label": "Item" });
    return show(el("div", { className: "row", style: { "margin-bottom": "12px" } }, el("button", { "aria-label": "All lists", onclick: function () { openList = 0; draw(); } }, "‹"), el("h1", { className: "grow", style: { margin: 0 } }, (list.icon ? list.icon + " " : "") + list.name), el("button", { onclick: function () { editList(list); } }, "Edit")),
      el("form", { className: "row", style: { "margin-bottom": "14px" }, onsubmit: function (e) { e.preventDefault(); if (box.value.trim()) act("item_add", { list: list.id, titles: [box.value] }).then(function () { document.getElementById("thing").focus(); }); } }, box, el("button", { className: "main", type: "submit" }, "Add")),
      list.items.map(function (i) {
        var tick = el("input", { type: "checkbox", id: "li" + i.id, checked: !!i.done, onchange: function () { act("item_check", { id: i.id, done: tick.checked }); } });
        return el("div", { className: "card row" }, tick, el("label", { htmlFor: "li" + i.id, className: "grow" + (i.done ? " off" : ""), style: { margin: 0, "font-size": "16px" } }, i.title), el("button", { className: "round", "aria-label": "Remove " + i.title, onclick: function () { act("item_delete", { id: i.id }); } }, "✕"));
      }), list.items.some(function (i) { return i.done; }) && wide("Uncheck everything for next time", function () { act("items_reset", { list: list.id }, "Ready for next time."); }));
  }
  show(el("h1", {}, "Lists"), el("button", { className: "main", onclick: function () { editList(); } }, "New list"), gap(14), S.lists.map(function (l) {
    var left = l.items.filter(function (i) { return !i.done; }).length;
    return el("button", { className: "item row", onclick: function () { openList = l.id; draw(); } }, el("span", { className: "emo2" }, l.icon || "📋"), el("span", { className: "grow" }, l.name, el("div", { className: "sub" }, l.items.length ? left ? left + " of " + l.items.length + " left" : "All done" : "Empty")), "›");
  }), el("h2", {}, "Start from a ready-made one"), el("div", { className: "people wraps" }, Object.keys(STARTERS).map(function (k) { return el("button", { className: "pill", style: { "--c": "var(--ink)" }, onclick: function () {
    api("save", { kind: "list", name: k, icon: { Camping: "🏕️", Swim: "🏊", "School bag": "🎒", Overnight: "🧳" }[k] }).then(load).then(function () { var made = S.lists[S.lists.length - 1]; openList = made.id; return act("item_add", { list: made.id, titles: STARTERS[k] }, "Change it however you like."); }).catch(oops);
  } }, k); })));
}
function editList(l) { l = l || {}; form(l.id ? "Edit list" : "New list", [{ key: "name", label: "Name", value: l.name || "" }, { key: "icon", label: "Emoji (optional)", value: l.icon || "" }], saver("list", l.id), remover("list", l.id)); }

/* ---- Reminders ---- */
var OFTEN = [["", "Just once"], ["12", "Every 12 hours"], ["24", "Every day"], ["48", "Every 2 days"], ["72", "Every 3 days"], ["168", "Every week"], ["336", "Every 2 weeks"], ["720", "Every 30 days"], ["2160", "Every 90 days"], ["8760", "Every year"]];
function often(h) { var o = OFTEN.find(function (x) { return x[0] === String(h || ""); }); return o ? o[1] : "Every " + h + " hours"; }
function drawReminders() {
  show(el("h1", {}, "Reminders"), note("These show on the wall when they're due, and go to parents' phones that have alerts turned on. A repeating one starts counting again when you tap Done."), el("button", { className: "main", onclick: function () { editReminder(); } }, "Add a reminder"), gap(14),
    S.reminders.map(function (r) { return el("button", { className: "item row", style: { "--c": r.due ? "var(--red)" : "#5a6781" }, onclick: function () { editReminder(r); } }, el("span", { className: "emo2" }, r.icon || "⏰"), el("span", { className: "grow" }, r.title, el("div", { className: "sub" }, (r.due ? "Due since " : "") + stamp(r.next) + (r.hours ? " · " + often(r.hours) : "")))); }),
    el("h2", {}, "Ideas"), el("div", { className: "people wraps" }, [["🍞", "Feed the sourdough starter", 24], ["🐴", "Fill the livestock water", 12], ["🦎", "Feed the reptiles", 72], ["🥘", "Turn on the crockpot", null], ["🌪️", "Change the furnace filter", 2160], ["🗑️", "Take the trash out", 168]].map(function (x) { return el("button", { className: "pill", style: { "--c": "var(--ink)" }, onclick: function () { editReminder({ icon: x[0], title: x[1], hours: x[2] }); } }, x[0] + " " + x[1]); })));
}
function editReminder(r) {
  r = r || {};
  var at = r.next || new Date(Math.ceil((Date.parse(S.now.slice(0, 19) + "Z") + 6e4) / 36e5) * 36e5).toISOString(), options = OFTEN.slice();
  if (r.hours && !OFTEN.some(function (o) { return o[0] === String(r.hours); })) options.push([String(r.hours), often(r.hours)]);
  form(r.id ? "Edit reminder" : "New reminder", [{ key: "title", label: "What", value: r.title || "" }, { key: "icon", label: "Emoji (optional)", value: r.icon || "" }, { key: "day", label: "Next time", type: "date", value: at.slice(0, 10) }, { key: "time", label: "At", type: "time", value: at.slice(11, 16) }, { key: "hours", label: "Repeats", text: true, options: options, value: r.hours || "" }], function (v) {
    if (!v.day || !v.time) return toast("Pick a day and time.");
    saver("reminder", r.id)({ title: v.title, icon: v.icon, next: v.day + "T" + v.time, hours: v.hours ? +v.hours : null });
  }, remover("reminder", r.id));
}

/* ---- Photos ---- */
function drawPhotos() {
  var file = el("input", { type: "file", id: "pics", accept: "image/*", multiple: true, hidden: true, onchange: function () { addAlbum([].slice.call(file.files)); } }), sure = 0;
  show(el("h1", {}, "Family photos"), note("The wall turns into a photo frame when nobody has touched it for a while. Photos stay on your own server."), file, el("button", { className: "main", onclick: function () { file.click(); } }, "Add photos"),
    el("label", { htmlFor: "slide" }, "Start the slideshow after"), (function () { var pick = el("select", { id: "slide", onchange: function () { act("options", { slideMinutes: +pick.value }, "Saved."); } }, [[0, "Never"], [2, "2 minutes"], [5, "5 minutes"], [10, "10 minutes"], [30, "30 minutes"], [60, "An hour"]].map(function (o) { return el("option", { value: String(o[0]) }, o[1]); })); pick.value = String(S.slideMinutes); return pick; })(), gap(14),
    S.album.length ? [note("Tap a photo twice to remove it."), el("div", { className: "album" }, S.album.map(function (id) { return el("button", { "aria-label": "Photo, tap twice to remove", style: { "background-image": "url(/album/" + id + ".jpg)" }, onclick: function (e) { if (sure === id) return act("album_delete", { id: id }, "Removed."); sure = id; [].forEach.call(document.querySelectorAll(".album .sure"), function (b) { b.classList.remove("sure"); }); e.currentTarget.classList.add("sure"); } }); }))] : el("p", {}, "No photos yet."));
}
function addAlbum(files) {
  var good = 0, all = files.length;
  function next() {
    if (!files.length) { seen = ""; return load().then(draw).then(function () { toast(good === all ? good + (good === 1 ? " photo" : " photos") + " added." : good + " of " + all + " added. The rest couldn't be opened."); }).catch(oops); }
    toast("Adding photo " + (all - files.length + 1) + " of " + all + "…");
    var f = files.shift(), img = new Image(), url = URL.createObjectURL(f);
    img.onerror = function () { URL.revokeObjectURL(url); next(); };
    img.onload = function () {
      var k = Math.min(1, 1600 / Math.max(img.naturalWidth, img.naturalHeight)), c = el("canvas", { width: Math.round(img.naturalWidth * k), height: Math.round(img.naturalHeight * k) });
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
      api("album_add", { data: c.toDataURL("image/jpeg", .82).split(",")[1] }).then(function () { good++; next(); }, function (e) { oops(e); files = []; load().then(draw); });
    };
    img.src = url;
  }
  if (files.length) next();
}

/* ---- Smart home, through Home Assistant ---- */
function drawHouse() {
  var h = S.home;
  show(el("h1", {}, "Smart home"), h && !h.ok && el("p", { className: "bad" }, "Home Assistant isn't answering right now."),
    h && h.items.map(function (i) {
      var on = i.state === "on" || i.state === "open" || i.state === "playing";
      return el("div", { className: "card row" }, el("span", { className: "emo2" }, homePic(i)), el("div", { className: "grow" }, el("b", {}, i.name), el("div", { className: "sub" + (i.wrong ? " late" : "") }, stateWord(i) + (i.wrong ? " · outside your range" : ""))), i.press && el("button", { "aria-pressed": on, className: on ? "main" : "lit", onclick: function () { press(i); } }, homeVerb(i)));
    }),
    !h && note("Lights, plugs, the garage door, and temperature sensors for the freezer, barn or reptile tanks work through Home Assistant, a free program you can run on the same server. Once it's running, connect it here."),
    wide(h ? "Choose what shows here" : "Connect Home Assistant", h ? pickDevices : connectHome), h && wide("Change the connection", connectHome),
    el("h2", {}, "Livestock water"), note("When it's going to get this cold, the wall and parents' phones say to check the water."), (function () { var pick = el("select", { id: "water", "aria-label": "Livestock water temperature", onchange: function () { act("options", { waterLow: pick.value === "" ? null : +pick.value }, "Saved."); } }, [["", "Off"]].concat([32, 28, 25, 20, 15, 10, 5, 0, -10].map(function (n) { return [String(n), n + "° or colder"]; })).map(function (o) { return el("option", { value: o[0] }, o[1]); })); pick.value = S.waterLow === null ? "" : String(S.waterLow); return pick; })());
}
function press(i) { api("home_press", { id: i.id }).then(function () { toast("Sent."); setTimeout(function () { seen = ""; refresh().catch(oops); }, 1500); }).catch(oops); }
function connectHome() {
  form("Connect Home Assistant", [{ key: "url", label: "Its address, like http://10.0.0.80:8123", type: "url", value: S.homeUrl }, { key: "token", label: "Long-lived access token (made in Home Assistant under your profile, Security)", value: "" }], function (v) {
    api("home_set", v).then(load).then(function () { if (!v.url.trim()) { editing = false; draw(); return toast("Disconnected."); } pickDevices(); }).catch(oops);
  });
}
function pickDevices() {
  toast("Getting your devices…");
  api("home_list", {}).then(function (d) {
    editing = true;
    var now = {}, find = el("input", { type: "search", placeholder: "Search", "aria-label": "Search devices", oninput: function () { rows.forEach(function (r) { r[1].hidden = r[2].indexOf(find.value.toLowerCase()) < 0; }); } });
    (S.home ? S.home.items : []).forEach(function (i) { now[i.id] = i; });
    var rows = d.items.map(function (i) {
      var was = now[i.id], tick = el("input", { type: "checkbox", checked: !!was, onchange: function () { more.hidden = !tick.checked; } }), sensor = i.id.slice(0, 7) === "sensor.";
      function num(k, label) { var n = el("input", { type: "number", step: "any", "aria-label": label, placeholder: label, value: was && was[k] != null ? was[k] : "" }); return n; }
      var name = el("input", { value: was ? was.name : i.name, maxLength: 40, "aria-label": "Name" }), low = sensor && num("low", "Alert below"), high = sensor && num("high", "Alert above");
      var more = el("div", { hidden: !was, style: { width: "100%" } }, name, sensor && el("div", { className: "two", style: { "margin-top": "8px" } }, low, high));
      return [function () { if (!tick.checked) return null; var out = { id: i.id, name: name.value.trim() || i.name }; if (low && low.value !== "") out.low = +low.value; if (high && high.value !== "") out.high = +high.value; return out; },
        el("div", { className: "card" }, el("label", { className: "check", style: { margin: 0 } }, tick, el("span", { className: "grow" }, i.name, el("span", { className: "sub" }, "  " + stateWord(i)))), more), (i.name + " " + i.id).toLowerCase()];
    });
    show(el("h1", {}, "What should show?"), find, gap(), rows.map(function (r) { return r[1]; }), el("div", { className: "acts" }, el("button", { className: "lit", onclick: back }, "Cancel"), el("button", { className: "main", onclick: function () { act("home_items", { items: rows.map(function (r) { return r[0](); }).filter(Boolean) }, "Saved. It can take half a minute to show up."); } }, "Save")));
  }).catch(function (e) { editing = false; draw(); oops(e); });
}

/* ---- Google, Apple and other calendars ---- */
function drawSync() {
  var own = location.origin + "/calendar/" + S.calendarKey + ".ics";
  show(el("h1", {}, "Other calendars"), note("Bring in a Google, Apple, school or team calendar. It updates about every 15 minutes. Changes to those events are made in the original calendar."), el("button", { className: "main", onclick: function () { editFeed(); } }, "Add a calendar"), gap(14),
    S.feeds.map(function (f) { return el("button", { className: "item", style: { "--c": (person(f.person) || {}).color || "#5a6781" }, onclick: function () { editFeed(f); } }, f.name, el("div", { className: "sub" + (f.error ? " late" : "") }, f.error || (f.checked ? f.n + (f.n === 1 ? " day" : " days") + " with events · updated " + stamp(f.checked) : "Getting it now…"))); }),
    el("h2", {}, "Where to find the address"), el("div", { className: "card" }, el("b", {}, "Google Calendar"), el("p", { className: "sub" }, "On a computer, open calendar.google.com. Point at your calendar on the left, tap the three dots, then Settings and sharing. Near the bottom, copy “Secret address in iCal format”."), gap(), el("b", {}, "Apple Calendar"), el("p", { className: "sub" }, "On iPhone, open Calendar, tap Calendars, then the ⓘ next to one. Turn on Public Calendar, tap Share Link, and copy it. Anyone with that link can see that calendar.")),
    el("h2", {}, "See this calendar in another app"), note("On an iPhone or Mac, add this as a subscribed calendar. It updates when the phone is on your home Wi-Fi. Google Calendar can't use it, because Google's computers can't reach your house. Private events are left out."), el("div", { className: "card code" }, own));
}
function editFeed(f) {
  f = f || {};
  form(f.id ? "Edit calendar" : "Add a calendar", [{ key: "name", label: "Name, like Dad's work", value: f.name || "" }, { key: "url", label: "Address", type: "text", value: f.url || "" }, { key: "person", label: "Whose is it?", options: [[0, "Everyone"]].concat(S.people.map(function (p) { return [p.id, p.name]; })), value: f.person || 0 }], saver("feed", f.id), remover("feed", f.id));
}
function viewFeed(e) {
  editing = true;
  show(el("h1", {}, e.title), el("div", { className: "card" }, el("p", {}, el("b", {}, shortDay(e.on)), ", " + times(e)), e.place && el("p", {}, e.place), e.notes && el("p", { style: { "white-space": "pre-wrap", "margin-top": "8px" } }, e.notes), el("p", { className: "sub", style: { "margin-top": "8px" } }, "From " + e.feed + ". Change it in that calendar.")), el("button", { className: "main", onclick: back }, "Done"));
}

/* ---- Events from email ---- */
var MAILS = [["imap.gmail.com", "Gmail"], ["imap.mail.me.com", "iCloud"], ["imap.mail.yahoo.com", "Yahoo"], ["", "Other"]];
function drawMail() {
  var m = S.mail;
  show(el("h1", {}, "Events from email"), S.found.map(function (f) {
    return el("div", { className: "card" }, el("b", {}, f.title), el("div", { className: "sub" }, shortDay(f.day) + ", " + times(f) + (f.place ? " · " + f.place : "") + (f.source ? " · from " + f.source : "")), el("div", { className: "acts", style: { "margin-top": "10px" } }, el("button", { onclick: function () { act("found_done", { id: f.id }, "Skipped."); } }, "Skip"), el("button", { className: "main", onclick: function () { editEvent({ title: f.title, day: f.day, start: f.start, finish: f.finish, place: f.place, foundId: f.id }); } }, "Add")));
  }), m.on && !S.found.length && el("p", {}, "Nothing new. Dates found in your email show up here for you to approve."),
    m.on ? [el("h2", {}, "Reading"), el("p", {}, m.user), el("p", { className: "sub" + (m.error ? " late" : "") }, m.error || (m.checked ? "Last checked " + stamp(m.checked) + ". It looks every 5 minutes." : "Checking for the first time…"))] :
      [note("Make a separate email address just for this, like a new Gmail account, and forward school and activity emails to it. The wall reads that inbox and suggests events. Nothing goes on the calendar until you say so."), el("div", { className: "card" }, howto(1, "Create the new email account."), howto(2, "Turn on 2-step verification for it, then make an app password. For Gmail that's at myaccount.google.com/apppasswords."), howto(3, "Connect it below with that app password, not the regular one."))],
    wide(m.on ? "Change the email account" : "Connect an email account", setMail), m.on && el("button", { className: "bad", onclick: function () { act("mail_set", { user: "" }, "Email is off and the password is erased."); } }, "Stop reading email"));
}
function setMail() {
  var m = S.mail;
  form("Connect email", [{ key: "user", label: "Email address", type: "email", value: m.user }, { key: "host", label: "Kind", text: true, options: MAILS, value: MAILS.some(function (x) { return x[0] === m.host; }) || !m.host ? m.host || "imap.gmail.com" : "" }, { key: "other", label: "Mail server (only for Other)", value: MAILS.some(function (x) { return x[0] === m.host; }) ? "" : m.host }, { key: "password", label: m.on ? "App password (leave empty to keep the one you have)" : "App password", type: "password", value: "" }], function (v) {
    if (!v.user.trim()) return toast("Enter the email address.");
    act("mail_set", { user: v.user.trim(), host: v.host || v.other.trim(), password: v.password.replace(/\s/g, "") }, "Connected. Checking now.");
  });
}

/* ---- Who's on the way home ---- */
function drawArrive() {
  var here = location.hostname, local = /^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.|^localhost$|^127\./.test(here), mine = S.tracking[S.me];
  show(el("h1", {}, "On the way home"), note("Shows “Dad, about 18 min from home” on the wall. It uses the free OwnTracks app on each parent's phone. Only the latest spot is kept, and only on your server."),
    local && el("div", { className: "card" }, el("b", {}, "This needs remote access first"), el("p", { className: "sub" }, "A phone away from home can't reach " + here + ". Once remote access is set up on your server, finish this using the new address.")),
    S.people.filter(function (p) { return !p.kid; }).map(function (p) {
      var t = S.tracking[p.id];
      return el("div", { className: "card" }, el("div", { className: "row" }, face(p), el("div", { className: "grow" }, el("b", {}, p.name), el("div", { className: "sub" }, !t ? "Off" : t.seen ? "Last heard from " + stamp(t.seen) : "On, waiting for the phone")), el("button", { className: t ? "lit" : "main", onclick: function () { act("track", { person: p.id, on: !t }, t ? "Off. The saved spot is erased." : "On."); } }, t ? "Turn off" : "Turn on")),
        t && [howto(1, "Install OwnTracks on " + p.name + "'s phone."), howto(2, "In its settings, set Mode to HTTP and paste this as the URL:"), el("p", { className: "code card", style: { background: "var(--page)", "margin-top": "8px" } }, location.origin + "/api/owntracks?k=" + t.key), howto(3, "Allow location all the time.")]);
    }),
    mine && [el("h2", {}, "Where's home?"), note(S.homeSet ? "Home is set." : "When your phone has reported in and you're standing at home, tap this."), wide(S.homeSet ? "Set home again from my phone's spot" : "I'm home right now", function () { act("home_here", { person: S.me }, "Home is set."); })]);
}

/* ---- Printed codes that check off a chore ---- */
function drawCodes() {
  var spot = el("div", { className: "codes" });
  show(el("h1", { className: "noprint" }, "Chore codes"), el("div", { className: "noprint" }, note("Print these and stick one where the chore happens, like on the feed bin. Pointing a phone camera at it opens that chore, ready to check off. No PIN needed on your home Wi-Fi."), el("button", { className: "main", onclick: function () { window.print(); } }, "Print")), gap(), spot);
  (window.qrcode ? Promise.resolve() : loadScript("/qr.js")).then(function () {
    spot.replaceChildren.apply(spot, S.chores.filter(function (c) { return person(c.person); }).map(function (c) {
      var q = window.qrcode(0, "M"); q.addData(location.origin + "/admin#chore=" + c.id); q.make();
      return el("div", {}, el("img", { src: q.createDataURL(6, 12), alt: "Code for " + c.title }), el("b", {}, (iconOf(c) ? iconOf(c) + " " : "") + c.title), person(c.person).name);
    }));
    if (!spot.children.length) spot.append(el("p", {}, "Add some chores first."));
  }).catch(oops);
}
function drawScan(id) {
  var c = S.chores.find(function (x) { return x.id === id; }), p = c && person(c.person);
  function out() { history.replaceState(null, "", location.pathname); editing = false; seen = ""; draw(); }
  app.replaceChildren(el("div", { className: "scan" }, !p ? el("h1", {}, "That chore isn't on the list anymore.") : [el("div", { className: "huge" }, iconOf(c) || "✅"), el("h1", {}, c.title), el("div", { className: "row" }, face(p), el("b", {}, p.name)),
    c.pending ? el("p", {}, "Waiting for a parent to check it.") : c.done ? el("p", {}, "Done! 🎉") : c.today ? el("button", { className: "main", onclick: function () { act("toggle", { id: id, done: true }, "Nice work!"); } }, "It's done") : el("p", {}, "This isn't due today.")], el("button", { onclick: out }, "Open Family Wall")));
  tabs.hidden = fab.hidden = true;
}

/* ---- Goals and badges ---- */
function goalBar(p) {
  var r = S.rewards.find(function (x) { return x.id === p.goal; });
  return r ? el("div", { className: "goal" }, el("span", { className: "sub" }, "Saving for " + r.title + ", " + stars(Math.min(p.balance, r.quarters)) + " of " + stars(r.quarters)), el("div", { className: "bar" }, el("i", { style: { width: Math.min(100, Math.max(0, p.balance / r.quarters * 100)) + "%", background: p.color } }))) : null;
}
function drawBadges() {
  show(el("h1", {}, "Goals and badges"), kids().map(function (p) {
    var pick = el("select", { "aria-label": p.name + "'s goal", onchange: function () { act("goal", { person: p.id, reward: +pick.value || null }, "Saved."); } }, [el("option", { value: "0" }, "Not saving for anything")].concat(S.rewards.map(function (r) { return el("option", { value: String(r.id) }, r.title + " (" + stars(r.quarters) + ")"); })));
    pick.value = String(p.goal || 0);
    return el("div", { className: "card" }, el("div", { className: "row", style: { "margin-bottom": "10px" } }, face(p), el("b", { className: "grow big" }, p.name), el("b", {}, stars(p.balance)), starIcon(4)), pick, goalBar(p),
      el("div", { className: "badges" }, p.badges.map(function (b) { return el("div", { className: b.got ? "got" : "" }, el("span", {}, b.icon), b.name, !b.got && el("div", { className: "bar" }, el("i", { style: { width: b.part * 100 + "%" } }))); })));
  }), !kids().length && el("p", {}, "Add your kids under Family first."));
}

/* ---- School ---- */
function drawSchool() {
  var school = S.labels.find(function (l) { return l.name === "School"; }), flags = S.labels.filter(function (l) { return l.banner; });
  show(el("h1", {}, "School"), el("button", { className: "item", onclick: function () {
      form("School days", [{ key: "people", label: "Who goes", type: "people", value: kids().map(function (p) { return p.id; }) }, { key: "days", label: "Which days", type: "days", value: "0111110" }, { key: "start", label: "Starts", type: "time", value: "08:15" }, { key: "finish", label: "Lets out", type: "time", value: "15:15" }, { key: "until", label: "Last day of school (optional)", type: "date", value: "" }], function (v) {
        if (v.days === "0000000") return toast("Pick at least one day.");
        var first = parseDay(S.now); while (v.days[first.getUTCDay()] !== "1") first = addDays(first, 1);
        act("save", { kind: "event", title: "School", people: v.people, day: isoDay(first), start: v.start, finish: v.finish, repeat: "weekly", every: 1, days: v.days, until: v.until || null, labels: school ? [school.id] : [] }, "School is on the calendar.");
      });
    } }, "🎒 Regular school days", el("div", { className: "sub" }, "Puts school on the calendar every week")),
    flags.map(function (l) { var off = /no|off|closed/i.test(l.name); return el("button", { className: "item", style: { "--c": l.color }, onclick: function () {
      form(l.name, [{ key: "title", label: "What to call it", value: l.name }, { key: "people", label: "Who", type: "people", value: [] }, { key: "day", label: "Date", type: "date", value: S.now.slice(0, 10) }].concat(off ? [{ key: "skip", label: "Take regular school off the calendar that day", type: "check", value: true }] : [{ key: "start", label: "Time", type: "time", value: "12:00" }]), function (v) {
        if (!v.day) return toast("Pick a date.");
        api("save", { kind: "event", title: v.title, people: v.people, day: v.day, start: v.start || null, labels: [l.id] }).then(function () { cursor = v.day; return load(); }).then(function () {
          var skips = v.skip ? S.events.filter(function (e) { return e.on === v.day && e.repeat && !e.feed && school && e.labels.indexOf(school.id) >= 0 && (!v.people.length || !e.people.length || e.people.every(function (p) { return v.people.indexOf(p) >= 0; })); }) : [];
          return skips.reduce(function (then, e) { return then.then(function () { return api("skip_day", { id: e.id, on: v.day }); }); }, Promise.resolve());
        }).then(function () { cursor = S.now.slice(0, 10); editing = false; seen = ""; return load(); }).then(function () { draw(); toast("Added. The wall will show it big the evening before."); }).catch(oops);
      });
    } }, (l.icon ? l.icon + " " : "") + l.name, el("div", { className: "sub" }, "Shows big on the wall that day, and from 4pm the day before")); }));
}

/* ---- Bringing in a family's own data from a file ---- */
function drawBring() {
  var file = el("input", { type: "file", id: "bring", accept: ".json,application/json", hidden: true, onchange: function () {
    var r = new FileReader();
    r.onload = function () {
      var d; try { d = JSON.parse(r.result); } catch (e) { d = null; }
      if (!d || d.familywall !== 1) return toast("That isn't a Family Wall data file.");
      if (Array.isArray(d.recipes) && d.recipes.length && !d.people) return previewRecipes(d.recipes);
      if (!Array.isArray(d.people) || !d.events || !d.chores || !d.quests) return toast("That file is missing something.");
      previewBring(d);
    };
    if (file.files[0]) r.readAsText(file.files[0]);
  } });
  show(el("h1", {}, "Bring in your data"), note("Pick a Family Wall data file, or a recipes file. You'll see what's in it before anything changes. The file stays on your own server."), file, wide("Pick the file", function () { file.click(); }, { className: "wide main" }));
}
function previewRecipes(all) {
  editing = true;
  var have = S.recipes.map(function (r) { return r.title.trim().toLowerCase(); }), fresh = all.filter(function (r) { return have.indexOf(String(r.title).trim().toLowerCase()) < 0; }), some = fresh.length < all.length ? all.length - fresh.length : 0;
  show(el("h1", {}, fresh.length ? "Ready to add " + fresh.length + (fresh.length === 1 ? " recipe" : " recipes") : "You already have all of these"),
    el("div", { className: "card" }, groupsOf(fresh).map(function (g) { return el("p", {}, el("b", {}, String(fresh.filter(function (r) { return r.category === g; }).length)), " " + g); }), some > 0 && el("p", { className: "sub" }, some + " you already have will be skipped.")),
    note("This only adds recipes. Nothing else on your wall changes."),
    el("div", { className: "acts" }, el("button", { className: "lit", onclick: back }, "Cancel"), fresh.length > 0 && el("button", { className: "main", onclick: function (e) {
      e.target.disabled = true;
      api("recipes_in", { recipes: all }).then(function (d) { editing = false; seen = ""; return load().then(function () { openTab("recipes"); toast("Added " + d.added + (d.added === 1 ? " recipe." : " recipes.")); }); }).catch(function (x) { e.target.disabled = false; oops(x); });
    } }, "Add them")));
}
function previewBring(d) {
  var sure = false;
  editing = true;
  function line(n, word) { return el("p", {}, el("b", {}, String(n)), " " + word); }
  show(el("h1", {}, "Ready to bring in"), el("div", { className: "card" }, el("b", {}, d.people.map(function (p) { return p.name; }).join(", ")), line(d.events.length, "events"), line(d.chores.length, "routines and chores"), line(d.quests.length, "up for grabs")),
    el("div", { className: "card" }, el("b", {}, "This replaces what's there now"), el("p", { className: "sub" }, "All current events, chores, up for grabs, rewards, shopping items, stars and star history are erased, including any you added yourself. PINs, pictures, recipes, meals, pantry, notes, lists, reminders and settings stay. A backup is saved first.")),
    el("div", { className: "acts" }, el("button", { className: "lit", onclick: back }, "Cancel"), el("button", { className: "main", onclick: function (e) {
      if (!sure) { sure = true; e.target.textContent = "Tap again to replace"; return; }
      api("bring_in", { data: d }).then(function () { editing = false; seen = ""; return load(); }).then(function () { goHome(); toast("Your family's data is in."); }).catch(oops);
    } }, "Replace everything")));
}

/* Extra rows at the top of Settings. */
function connections() {
  function row(pic, name, sub, to) { return el("button", { className: "item row", onclick: jump(to) }, el("span", { className: "emo2" }, pic), el("span", { className: "grow" }, name, el("div", { className: "sub" }, sub)), "›"); }
  return [row("📅", "Google, Apple and other calendars", S.feeds.length ? S.feeds.length + " connected" : "Not set up", "sync"), row("✉️", "Events from email", S.mail.on ? S.mail.user : "Not set up", "mail"), row("🚗", "On the way home", Object.keys(S.tracking).length ? "On" : "Not set up", "arrive"),
    row("💡", "Smart home and livestock water", S.home ? S.home.items.length + " showing" : "Not set up", "house"), row("🎒", "School days and early dismissal", "Add them to the calendar", "school"), row("🖼️", "Photo slideshow", S.album.length + (S.album.length === 1 ? " photo" : " photos"), "photos"), row("🔳", "Chore codes to print", "Scan one to check off a chore", "codes"), row("📥", "Bring in your data", "Your calendar and chores, or your recipes, from a file", "bring"),
    el("label", { className: "check" }, el("input", { type: "checkbox", id: "tell", checked: S.tellDone, onchange: function (e) { act("options", { tellDone: e.target.checked ? 1 : 0 }, "Saved."); } }), "Tell parents' phones each time a kid finishes a chore")];
}
var MORE = { remote: drawRemote, celebrate: drawCelebrations, checks: drawChecks, meals: drawMeals, pantry: drawPantry, notes: drawNotes, lists: drawLists, remind: drawReminders, photos: drawPhotos, house: drawHouse, sync: drawSync, mail: drawMail, arrive: drawArrive, codes: drawCodes, badges: drawBadges, school: drawSchool, bring: drawBring };

/* Each kid's own pool of "all done" celebrations. When a kid finishes every chore for the day, one
   of theirs pops up on their tablet: random each day, never the same as the day before. The pictures
   live on your own server, never in the code. */
var celebWho = 0;
function drawCelebrations() {
  var ks = kids();
  if (!ks.length) return show(el("h1", {}, "Celebrations"), el("p", {}, "Add a child first, then you can give them celebration animations."));
  if (!ks.some(function (k) { return k.id === celebWho; })) celebWho = ks[0].id;
  var kid = ks.filter(function (k) { return k.id === celebWho; })[0], sure = 0;
  var mine = (S.celebrations || []).filter(function (c) { return c.person === celebWho; });
  var file = el("input", { type: "file", id: "celebs", accept: "image/webp,image/png", multiple: true, hidden: true, onchange: function () { addCelebrations(celebWho, [].slice.call(file.files)); } });
  show(el("h1", {}, "Celebrations"),
    note("When a child finishes all their chores for the day, one of their celebrations pops up on their tablet for a few seconds. It's picked at random each day and never repeats the day before. The pictures stay on your own server."),
    ks.length > 1 && el("div", { className: "people", style: { "margin-bottom": "12px" } }, ks.map(function (k) {
      return el("button", { className: "pill", "aria-pressed": k.id === celebWho, style: { "--c": k.color }, onclick: function () { celebWho = k.id; draw(); } }, k.name);
    })),
    file, el("button", { className: "main", onclick: function () { file.click(); } }, "Add " + kid.name + "'s celebrations"),
    note("Pick one or many at once. Animated WebP or PNG."),
    gap(8),
    mine.length ? [note(mine.length + (mine.length === 1 ? " celebration" : " celebrations") + " for " + kid.name + ". Tap one twice to remove it."),
      el("div", { className: "album celebs" }, mine.map(function (c) {
        return el("button", { "aria-label": "Celebration, tap twice to remove", style: { "background-image": "url(/celebration/" + c.id + ")" }, onclick: function (e) {
          if (sure === c.id) return act("celebration_remove", { id: c.id }, "Removed.");
          sure = c.id; [].forEach.call(document.querySelectorAll(".celebs .sure"), function (b) { b.classList.remove("sure"); }); e.currentTarget.classList.add("sure");
        } });
      }))] : el("p", {}, "No celebrations for " + kid.name + " yet."));
}
function addCelebrations(person, files) {
  var good = 0, all = files.length;
  function next() {
    if (!files.length) { seen = ""; return load().then(draw).then(function () { toast(good === all ? good + (good === 1 ? " celebration" : " celebrations") + " added." : good + " of " + all + " added. The rest couldn't be read."); }).catch(oops); }
    toast("Adding " + (all - files.length + 1) + " of " + all + "…");
    var f = files.shift(), name = (f.name || "").toLowerCase();
    var ext = /\.png$/.test(name) || f.type === "image/png" ? "png" : "webp", r = new FileReader();
    r.onerror = function () { next(); };
    r.onload = function () {
      var data = String(r.result || ""), comma = data.indexOf(",");
      api("celebration_add", { person: person, ext: ext, data: comma >= 0 ? data.slice(comma + 1) : data }).then(function () { good++; next(); }, function (e) { oops(e); files = []; load().then(draw); });
    };
    r.readAsDataURL(f);
  }
  next();
}
/* A parent's phone as a remote for the wall screen. */
function drawRemote() {
  function cmd(body, msg) { return function () { api("wall_control", body).then(function () { if (msg) toast(msg); }).catch(oops); }; }
  function btn(label, body, msg) { return el("button", { className: "wide", style: { margin: "0 0 10px" }, onclick: cmd(body, msg) }, label); }
  show(el("h1", {}, "Wall remote"),
    el("p", { className: "sub", style: { "margin-bottom": "14px" } }, "Drive the wall screen from here."),
    el("div", { className: "two" }, btn("\ud83c\udf72 Recipes", { cmd: "open", name: "recipes" }), btn("\ud83c\udf7d\ufe0f Meals", { cmd: "open", name: "meals" }),
      btn("\ud83d\uded2 Shopping", { cmd: "open", name: "shopping" }), btn("\ud83d\udcdd Notes", { cmd: "open", name: "notes" }),
      btn("\ud83c\udf24\ufe0f Weather", { cmd: "open", name: "weather" }), btn("\u2715 Close what's open", { cmd: "close" })),
    el("h2", {}, "Calendar"),
    el("div", { className: "two" }, btn("\u25c0 Previous", { cmd: "move", n: -1 }), btn("Next \u25b6", { cmd: "move", n: 1 })),
    el("div", { className: "two" }, btn("Week view", { cmd: "view", name: "week" }), btn("Month view", { cmd: "view", name: "month" })),
    btn("Jump to today", { cmd: "move", n: 0 }),
    el("h2", {}, "Scroll what's open"),
    el("div", { className: "two" }, btn("\u2b06 Up", { cmd: "scroll", dir: "up" }), btn("\u2b07 Down", { cmd: "scroll", dir: "down" })),
    note("To show a recipe big on the wall, open it under Recipes and tap \u201cShow on wall.\u201d"));
}
/* What the + button does on these screens. Elsewhere it opens quick add. */
var PLUS = { pantry: editPantry, remind: editReminder, sync: editFeed, lists: function () { if (openList) document.getElementById("thing").focus(); else editList(); }, notes: function () { document.getElementById("words").focus(); }, photos: function () { document.getElementById("pics").click(); }, celebrate: function () { document.getElementById("celebs").click(); } };
