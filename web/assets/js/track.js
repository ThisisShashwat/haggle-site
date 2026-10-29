// haggle's own analytics. Sends small JSON events to /t/ on this site; nothing goes to a third party.
// The server keeps a random visitor id and session id in cookies and skips bots and admins.
//
// What it collects (the same list is on the site at /privacy/):
// - Where you came from: landing page, referrer site, campaign tags (utm_*) and ?ref= links.
// - Where and when: timezone, UTC offset, languages, and country (worked out from the timezone, never the IP).
// - Your device, so we know what computers our community has and can plan weekly challenges that run on them:
//   device type, browser and operating system with their versions, phone model, screen and window size,
//   orientation, dark mode, reduced-motion setting, installed as an app, touch or mouse, CPU cores, memory,
//   network type, bandwidth and data saver.
// - How the pages are used, for analytics: page views and how they were opened (link, reload, back), clicks,
//   scrolling, time on each page and section, hovers on prize cards, copying (character count only), the steps
//   of the sign-up box (never the text before it is sent), page speed and errors.
//
// What it never collects: IP addresses (rate limits only hold them in memory), the email text before it is
// sent, keystrokes, mouse trails or recordings. No third-party trackers.
(() => {
  const pv = crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2);
  const t0 = performance.now();
  const send = (name, data = {}) =>
    navigator.sendBeacon("/t/", JSON.stringify({ name, path: location.pathname, data: { pv, ...data } }));
  const sent = new Set();
  const once = (key, name, data) => sent.has(key) || (sent.add(key), send(name, data));
  const mq = (query) => matchMedia(query).matches;
  const ms = (from = t0) => Math.round(performance.now() - from);
  const label = (el) =>
    (el.dataset?.track || el.getAttribute?.("aria-label") || el.innerText || el.name || el.alt || "")
      .trim().replace(/\s+/g, " ").slice(0, 80);
  const sectionOf = (el) => el.closest?.("[data-section]")?.dataset.section;
  const nav = performance.getEntriesByType("navigation")[0] || {};
  const conn = navigator.connection || {};
  const q = new URLSearchParams(location.search);
  const ref = document.referrer && new URL(document.referrer).host !== location.host ? document.referrer : "";

  // The page view, with everything the browser tells us about the visitor's setup.
  const pageview = (restored) => send("pageview", {
    ref, title: document.title, hash: location.hash, nav: restored ? "back_forward_cache" : nav.type,
    utm_source: q.get("utm_source"), utm_medium: q.get("utm_medium"), utm_campaign: q.get("utm_campaign"),
    utm_term: q.get("utm_term"), utm_content: q.get("utm_content"), ref_param: q.get("ref"),
    tz: Intl.DateTimeFormat().resolvedOptions().timeZone, tz_offset: -new Date().getTimezoneOffset(),
    lang: navigator.language, langs: (navigator.languages || []).join(","),
    screen: `${screen.width}x${screen.height}`, viewport: `${innerWidth}x${innerHeight}`,
    orientation: mq("(orientation: portrait)") ? "portrait" : "landscape",
    dark: mq("(prefers-color-scheme: dark)"), reduced_motion: mq("(prefers-reduced-motion: reduce)"),
    pointer: mq("(pointer: coarse)") ? "coarse" : "fine", touch_points: navigator.maxTouchPoints || 0,
    cores: navigator.hardwareConcurrency, memory_gb: navigator.deviceMemory,
    net: conn.effectiveType, save_data: conn.saveData, downlink: conn.downlink, rtt: conn.rtt,
    standalone: mq("(display-mode: standalone)"),
  });
  pageview(false);
  addEventListener("pageshow", (e) => e.persisted && pageview(true));

  // Speed: time to first byte, first and largest paint, layout shift, first input delay, load.
  const speed = { ttfb: Math.round(nav.responseStart || 0) };
  const watch = (type, fn) => {
    try { new PerformanceObserver((list) => list.getEntries().forEach(fn)).observe({ type, buffered: true }); } catch {}
  };
  watch("paint", (e) => e.name === "first-contentful-paint" && (speed.fcp = Math.round(e.startTime)));
  watch("largest-contentful-paint", (e) => (speed.lcp = Math.round(e.startTime)));
  watch("layout-shift", (e) => e.hadRecentInput || (speed.cls = +((speed.cls || 0) + e.value).toFixed(4)));
  watch("first-input", (e) => (speed.fid = Math.round(e.processingStart - e.startTime)));
  addEventListener("load", () => setTimeout(() => {
    const n = performance.getEntriesByType("navigation")[0] || {};
    Object.assign(speed, { dcl: Math.round(n.domContentLoadedEventEnd || 0), load: Math.round(n.loadEventEnd || 0) });
  }));

  // Time: visible time, active time (any input in the last 10 s), tab switches, time to first interaction,
  // and how long each section sat in the middle of the screen. Sent as deltas every time the tab hides.
  let visible = 0, active = 0, lastInput = -1e9, firstInput, maxScroll = 0;
  const inView = new Set(), sectionMs = {};
  const onInput = () => { lastInput = performance.now(); firstInput ??= ms(); };
  ["pointerdown", "pointermove", "keydown", "wheel", "touchstart", "scroll"]
    .forEach((type) => addEventListener(type, onInput, { passive: true }));
  setInterval(() => {
    if (document.visibilityState !== "visible") return;
    visible += 1000;
    if (performance.now() - lastInput < 10000) active += 1000;
    inView.forEach((s) => (sectionMs[`t_${s}`] = (sectionMs[`t_${s}`] || 0) + 1000));
  }, 1000);
  // Browsers do not always fire visibilitychange when leaving for another page, so pagehide sends too;
  // whichever comes first sends, once per hide.
  let flushed = false;
  const flush = () => {
    if (flushed) return;
    flushed = true;
    once("speed", "speed", speed);
    send("engage", { visible, active, scroll: maxScroll, first_input: firstInput, ...sectionMs });
    visible = active = 0;
    Object.keys(sectionMs).forEach((k) => delete sectionMs[k]);
  };
  document.addEventListener("visibilitychange", () => (document.visibilityState === "hidden" ? flush() : (flushed = false)));
  addEventListener("pagehide", flush);
  addEventListener("pageshow", () => (flushed = false));

  // Scroll depth and which sections were seen (crossed the middle fifth of the screen).
  const depth = () =>
    Math.min(100, Math.round((100 * (scrollY + innerHeight)) / document.documentElement.scrollHeight));
  const onScroll = () => {
    maxScroll = Math.max(maxScroll, depth());
    [25, 50, 75, 100].forEach((m) => maxScroll >= m && once(`scroll${m}`, "scroll", { depth: m }));
  };
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();
  const io = new IntersectionObserver((entries) => entries.forEach(({ target, isIntersecting }) => {
    const s = target.dataset.section;
    if (!isIntersecting) return inView.delete(s);
    inView.add(s);
    once(`section-${s}`, "section", { section: s, at: ms() });
  }), { rootMargin: "-40% 0px -40% 0px" });
  document.querySelectorAll("[data-section]").forEach((el) => io.observe(el));

  // Clicks: what, where on the page, outbound links, clicks on things that do nothing, and rage clicks.
  let streak = { target: null, at: 0, n: 0 };
  document.addEventListener("click", (e) => {
    const now = performance.now();
    streak = streak.target === e.target && now - streak.at < 700
      ? { target: e.target, at: now, n: streak.n + 1 } : { target: e.target, at: now, n: 1 };
    const where = { section: sectionOf(e.target), x: Math.round((100 * e.clientX) / innerWidth), y: Math.round(e.pageY), at: ms() };
    if (streak.n === 3) send("rage_click", { text: label(e.target), ...where });
    const el = e.target.closest("a, button, input, select, label, summary, [data-track]");
    if (!el) return send("dead_click", { tag: e.target.tagName.toLowerCase(), text: label(e.target), ...where });
    if (el.tagName === "SUMMARY") return;
    const outbound = el.host && el.host !== location.host;
    send(outbound ? "outbound" : "click",
      { el: el.dataset.track || el.tagName.toLowerCase(), text: label(el), href: el.getAttribute("href") || "", ...where });
  }, true);

  // Hovering a tracked card for more than half a second.
  document.querySelectorAll("[data-track]").forEach((el) => {
    let since;
    el.addEventListener("mouseenter", () => (since = performance.now()));
    el.addEventListener("mouseleave", () => since && ms(since) > 500 && send("hover", { target: el.dataset.track, ms: ms(since) }));
  });

  // FAQ opens and closes.
  document.querySelectorAll("details").forEach((d) =>
    d.addEventListener("toggle", () => send("faq", { q: label(d.querySelector("summary")), open: d.open, at: ms() })));

  // The RSVP email box: focus, typing, paste, invalid tries, leaving it, pressing RSVP. Never the address itself.
  const email = document.querySelector("input[type=email]");
  if (email) {
    let focusAt = performance.now();
    email.addEventListener("focus", () => { focusAt = performance.now(); once("email_focus", "email_focus", { at: ms() }); });
    email.addEventListener("input", () => once("email_typed", "email_typed", { at: ms() }));
    email.addEventListener("paste", () => once("email_paste", "email_paste"));
    email.addEventListener("invalid", () => send("email_invalid", { filled: !!email.value }));
    email.addEventListener("blur", () =>
      send("email_blur", { filled: !!email.value, valid: email.checkValidity(), ms: ms(focusAt) }));
    email.form?.addEventListener("submit", () => send("rsvp_click", { at: ms(), typing_ms: ms(focusAt) }));
  }

  // Copying text, printing, and errors (script errors and failed images or files).
  document.addEventListener("copy", () => send("copy", { chars: String(getSelection()).length, section: sectionOf(getSelection().anchorNode?.parentElement || document.body) }));
  addEventListener("beforeprint", () => send("print"));
  addEventListener("error", (e) =>
    send("js_error", { msg: String(e.message || e.target?.src || e.target?.href || "resource failed").slice(0, 200), src: e.filename || "" }), true);
  addEventListener("unhandledrejection", (e) => send("js_error", { msg: String(e.reason).slice(0, 200) }));
})();
