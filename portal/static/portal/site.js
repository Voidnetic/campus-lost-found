/* Site-wide motion: logo intro, 3D logo, hero depth/parallax, scroll reveal,
   number count-up, 3D card tilt and sticky navigation.
   Everything is skipped for visitors who ask their system for reduced motion. */
(function () {
  "use strict";
  const root = document.documentElement;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia("(pointer: fine)").matches;
  const STATIC = (document.body && document.body.dataset.static) || "/static/";

  /* ---------- 3D (extruded) logo ---------- */
  // <span class="logo3d" data-depth="8"><img src="..."></span> -> stacks copies of the image
  function makeLogo3D(wrap) {
    const img = wrap.querySelector("img");
    if (!img || wrap.dataset.built) return;
    wrap.dataset.built = "1";
    const depth = parseInt(wrap.dataset.depth || "8", 10);
    const inner = document.createElement("span");
    inner.className = "logo3d-inner";
    img.classList.add("logo3d-face");
    img.replaceWith(inner);
    for (let i = depth; i >= 1; i--) {
      const layer = img.cloneNode();
      layer.className = "logo3d-layer";
      layer.alt = "";
      layer.setAttribute("aria-hidden", "true");
      layer.style.transform = `translateZ(${-i * 0.55}px)`;
      layer.style.filter = `brightness(${0.45 + 0.25 * (1 - i / depth)})`;
      inner.appendChild(layer);
    }
    inner.appendChild(img);
    const shine = document.createElement("span");
    shine.className = "logo3d-shine";
    shine.style.setProperty("--logo-mask", `url("${img.currentSrc || img.src}")`);
    inner.appendChild(shine);

    if (finePointer && !reduceMotion) {
      const area = wrap.closest("[data-tilt-area]") || wrap;
      area.addEventListener("pointermove", (e) => {
        const r = area.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        const k = parseFloat(wrap.dataset.tilt || "28");
        inner.style.transform = `rotateY(${x * k}deg) rotateX(${-y * k * 0.7}deg)`;
        wrap.classList.add("is-tilting");
      });
      area.addEventListener("pointerleave", () => {
        inner.style.transform = "";
        wrap.classList.remove("is-tilting");
      });
    }
  }

  /* ---------- hero title: wrap each word so it can slide up from a mask ---------- */
  function splitTitle() {
    if (reduceMotion) return;
    document.querySelectorAll("[data-split]").forEach((h) => {
      let n = 0;
      const wrap = (node) => {
        Array.from(node.childNodes).forEach((c) => {
          if (c.nodeType === 3) {
            const frag = document.createDocumentFragment();
            c.textContent.split(/(\s+)/).forEach((part) => {
              if (!part) return;
              if (/^\s+$/.test(part)) { frag.appendChild(document.createTextNode(part)); return; }
              const w = document.createElement("span"); w.className = "w";
              const inner = document.createElement("span"); inner.textContent = part;
              inner.style.animationDelay = (0.3 + n++ * 0.08) + "s";
              w.appendChild(inner); frag.appendChild(w);
            });
            c.replaceWith(frag);
          } else if (c.nodeType === 1) wrap(c);
        });
      };
      wrap(h);
      h.classList.add("is-split");
    });
  }

  /* ---------- intro splash (once per browser session) ---------- */
  function splash() {
    root.classList.remove("intro-pending");  // same task as appending the splash, so no flash
    if (reduceMotion || sessionStorage.getItem("au-intro-seen")) return;
    sessionStorage.setItem("au-intro-seen", "1");
    const s = document.createElement("div");
    s.className = "intro-splash";
    s.innerHTML =
      `<div class="intro-logo"><span class="logo3d logo3d-xl" data-depth="14"><img src="${STATIC}portal/img/au-emblem-white.png" alt=""></span></div>` +
      '<div class="intro-word">' + "AIR UNIVERSITY".split("").map((c, i) =>
        `<span style="animation-delay:${0.55 + i * 0.04}s">${c === " " ? "&nbsp;" : c}</span>`).join("") + "</div>" +
      '<div class="intro-sub">AirFind &middot; Lost &amp; Found, H-11 Campus</div>';
    document.body.appendChild(s);
    makeLogo3D(s.querySelector(".logo3d"));
    const close = () => { s.classList.add("is-leaving"); setTimeout(() => s.remove(), 700); };
    s.addEventListener("click", close);
    setTimeout(close, 2100);
  }

  /* ---------- hero depth + parallax ---------- */
  function hero() {
    const h = document.querySelector(".hero-au");
    if (!h || reduceMotion) return;
    let mx = 0, my = 0, tx = 0, ty = 0;
    if (finePointer) {
      h.addEventListener("pointermove", (e) => {
        const r = h.getBoundingClientRect();
        tx = (e.clientX - r.left) / r.width * 2 - 1;
        ty = (e.clientY - r.top) / r.height * 2 - 1;
      });
      h.addEventListener("pointerleave", () => { tx = 0; ty = 0; });
    }
    (function loop() {
      mx += (tx - mx) * 0.06; my += (ty - my) * 0.06;
      const sy = Math.min(window.scrollY, 800);
      h.style.setProperty("--mx", mx.toFixed(3));
      h.style.setProperty("--my", my.toFixed(3));
      h.style.setProperty("--sy", sy.toFixed(1));
      requestAnimationFrame(loop);
    })();
  }

  /* ---------- scroll reveal ---------- */
  const REVEAL = [
    ".feed-card", ".promo", ".item-card", ".stat-card", ".rightnow .col-6", ".rightnow-tag",
    ".tab-panel-title", ".link-list a", ".steps", ".tab-photo", "main .card", "main h3", "main table tbody tr",
    ".list-group-item", ".site-footer .col-lg-3", ".site-footer .col-sm-4",
  ];
  function reveal() {
    if (reduceMotion || !("IntersectionObserver" in window)) return;
    const els = document.querySelectorAll(REVEAL.join(","));
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        en.target.classList.add("is-visible");
        io.unobserve(en.target);
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -40px 0px" });
    // stagger siblings so rows of cards ripple in
    const counts = new Map();
    els.forEach((el) => {
      if (el.closest(".intro-splash")) return;
      const parent = el.parentElement && el.parentElement.parentElement;
      const n = counts.get(parent) || 0;
      counts.set(parent, n + 1);
      el.style.setProperty("--reveal-delay", Math.min(n, 8) * 70 + "ms");
      el.classList.add("reveal");
      io.observe(el);
    });
    // tab panes: replay the reveal when a tab is shown
    document.querySelectorAll('[data-bs-toggle="tab"]').forEach((t) => t.addEventListener("shown.bs.tab", () => {
      const pane = document.querySelector(t.dataset.bsTarget);
      if (!pane) return;
      pane.querySelectorAll(".reveal").forEach((el) => {
        el.classList.remove("is-visible"); void el.offsetWidth; el.classList.add("is-visible");
      });
    }));
  }

  /* ---------- number count-up ---------- */
  function countUp() {
    if (reduceMotion || !("IntersectionObserver" in window)) return;
    const els = document.querySelectorAll(".rightnow .num, .stat-card .value");
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => {
        if (!en.isIntersecting) return;
        io.unobserve(en.target);
        const el = en.target, text = el.textContent.trim();
        const m = text.match(/^(-?\d+(?:\.\d+)?)(.*)$/);
        if (!m) return;
        const target = parseFloat(m[1]), suffix = m[2], decimals = (m[1].split(".")[1] || "").length;
        const start = performance.now(), dur = 1100;
        (function tick(now) {
          const p = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - p, 3);
          el.textContent = (target * e).toFixed(decimals) + suffix;
          if (p < 1) requestAnimationFrame(tick);
        })(start);
      });
    }, { threshold: 0.6 });
    els.forEach((el) => io.observe(el));
  }

  /* ---------- 3D tilt on cards ---------- */
  function tilt() {
    if (reduceMotion || !finePointer) return;
    document.querySelectorAll(".item-card, .promo").forEach((card) => {
      card.classList.add("tilt");
      card.addEventListener("pointermove", (e) => {
        const r = card.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
        card.style.setProperty("--rx", ((0.5 - y) * 10).toFixed(2) + "deg");
        card.style.setProperty("--ry", ((x - 0.5) * 12).toFixed(2) + "deg");
        card.style.setProperty("--gx", (x * 100).toFixed(1) + "%");
        card.style.setProperty("--gy", (y * 100).toFixed(1) + "%");
        card.classList.add("is-tilting");
      });
      card.addEventListener("pointerleave", () => {
        card.style.setProperty("--rx", "0deg");
        card.style.setProperty("--ry", "0deg");
        card.classList.remove("is-tilting");
      });
    });
  }

  /* ---------- sticky nav shadow ---------- */
  function stickyNav() {
    const nav = document.querySelector(".mainnav");
    if (!nav) return;
    const onScroll = () => nav.classList.toggle("is-stuck", nav.getBoundingClientRect().top <= 0 && window.scrollY > 10);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  root.classList.add("js");
  splitTitle();
  if (reduceMotion) root.classList.add("reduce-motion");
  document.querySelectorAll(".logo3d").forEach(makeLogo3D);
  splash();
  hero();
  reveal();
  countUp();
  tilt();
  stickyNav();
  requestAnimationFrame(() => root.classList.add("is-loaded"));
})();
