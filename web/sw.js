/* Makes the phone and tablet apps installable and able to open when the server
   is briefly unreachable. Live data (the API and photos) always goes to the
   network; the app's shell is cached as a fallback. Network-first everywhere
   else, so a new version lands as soon as the device is online. */
var CACHE = "familywall-1";
var SHELL = ["/", "/admin", "/kids", "/common.js", "/admin-more.js", "/wall-more.js",
  "/icon.svg", "/icon-180.png", "/icon-512.png", "/font.woff2", "/manifest.json", "/kids.json"];

self.addEventListener("install", function (e) {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(SHELL).catch(function () {}); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.map(function (k) { return k === CACHE ? null : caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (e) {
  var req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.lastIndexOf("/api/", 0) === 0 || url.pathname.lastIndexOf("/photo/", 0) === 0) return;  // always live
  e.respondWith(fetch(req).then(function (res) {
    if (res && res.ok && res.type === "basic") { var copy = res.clone(); caches.open(CACHE).then(function (c) { c.put(req, copy); }); }
    return res;
  }).catch(function () {
    return caches.match(req).then(function (hit) {
      return hit || (req.mode === "navigate" ? caches.match(url.pathname.lastIndexOf("/kids", 0) === 0 ? "/kids" : url.pathname === "/" ? "/" : "/admin") : undefined);
    });
  }));
});
