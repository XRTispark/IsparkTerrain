(function () {
  "use strict";

  var nav = document.getElementById("nav");
  var navToggle = document.querySelector(".nav-toggle");
  var navMenu = document.getElementById("nav-menu");

  if (nav && navToggle && navMenu) {
    navToggle.addEventListener("click", function () {
      var open = nav.classList.toggle("is-open");
      navToggle.setAttribute("aria-expanded", open ? "true" : "false");
      navToggle.setAttribute("aria-label", open ? "关闭导航" : "打开导航");
    });

    navMenu.addEventListener("click", function (event) {
      if (event.target.closest("a")) {
        nav.classList.remove("is-open");
        navToggle.setAttribute("aria-expanded", "false");
        navToggle.setAttribute("aria-label", "打开导航");
      }
    });
  }

  function onScroll() {
    if (nav) {
      nav.classList.toggle("is-scrolled", window.scrollY > 12);
    }
  }
  onScroll();
  window.addEventListener("scroll", onScroll, { passive: true });

  var reveals = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window && reveals.length) {
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
    reveals.forEach(function (el) { observer.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add("is-visible"); });
  }

  // Never leave content hidden if the observer is throttled or the browser
  // restores a deep scroll position before the first callback fires.
  window.setTimeout(function () {
    reveals.forEach(function (el) { el.classList.add("is-visible"); });
  }, 2200);

  var copyButton = document.querySelector("[data-copy-target]");
  if (copyButton) {
    copyButton.addEventListener("click", function () {
      var target = document.querySelector(copyButton.getAttribute("data-copy-target"));
      var status = document.querySelector(".copy-status");
      if (!target) return;
      var text = target.textContent;
      var done = function () {
        if (status) status.textContent = "已复制到剪贴板";
        var label = copyButton.querySelector("span");
        if (label) {
          var old = label.textContent;
          label.textContent = "已复制";
          window.setTimeout(function () { label.textContent = old; }, 1600);
        }
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text, done); });
      } else {
        fallbackCopy(text, done);
      }
    });
  }

  function fallbackCopy(text, done) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      if (document.execCommand("copy")) done();
    } catch (err) {
      /* ignored */
    }
    document.body.removeChild(area);
  }

  var shots = Array.prototype.slice.call(document.querySelectorAll(".shot"));
  var dialog = document.getElementById("lightbox");
  var dialogImage = document.getElementById("lightbox-img");
  var dialogCaption = document.getElementById("lightbox-caption");
  var currentShot = 0;

  function showShot(index) {
    if (!shots.length) return;
    currentShot = (index + shots.length) % shots.length;
    var shot = shots[currentShot];
    var image = shot.querySelector("img");
    if (!dialogImage || !dialogCaption || !image) return;
    dialogImage.src = shot.getAttribute("data-full") || image.src;
    dialogImage.alt = image.alt;
    dialogCaption.textContent = shot.getAttribute("data-caption") || image.alt;
  }

  if (dialog && typeof dialog.showModal === "function") {
    shots.forEach(function (shot, index) {
      shot.addEventListener("click", function () {
        showShot(index);
        dialog.showModal();
      });
    });

    var close = dialog.querySelector(".lightbox-close");
    var prev = dialog.querySelector(".lightbox-prev");
    var next = dialog.querySelector(".lightbox-next");
    if (close) close.addEventListener("click", function () { dialog.close(); });
    if (prev) prev.addEventListener("click", function () { showShot(currentShot - 1); });
    if (next) next.addEventListener("click", function () { showShot(currentShot + 1); });

    dialog.addEventListener("keydown", function (event) {
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        showShot(currentShot - 1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        showShot(currentShot + 1);
      }
    });

    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) dialog.close();
    });
  }

  var api = "https://api.github.com/repos/XRTispark/IsparkTerrain/releases/latest";

  function setText(selector, value) {
    document.querySelectorAll(selector).forEach(function (el) {
      el.textContent = value;
    });
  }

  function formatBytes(bytes) {
    if (!bytes) return "";
    if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    return Math.round(bytes / 1024) + " KB";
  }

  function formatDate(value) {
    var date = new Date(value);
    if (isNaN(date.getTime())) return "";
    return date.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
  }

  if ("fetch" in window) {
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var timer = window.setTimeout(function () {
      if (controller) controller.abort();
    }, 5000);

    fetch(api, {
      headers: { Accept: "application/vnd.github+json" },
      signal: controller ? controller.signal : undefined
    })
      .then(function (response) {
        if (!response.ok) throw new Error("release fetch failed");
        return response.json();
      })
      .then(function (release) {
        if (!release || !release.tag_name) return;
        var version = release.tag_name;
        setText("[data-release-version]", version);

        var date = formatDate(release.published_at);
        if (date) setText("[data-release-date]", date);

        var assets = Array.isArray(release.assets) ? release.assets : [];
        var jar = assets.find(function (asset) {
          return /\.jar$/i.test(asset.name) && !/sources/i.test(asset.name);
        });
        if (jar) {
          var size = formatBytes(jar.size);
          if (size) setText("[data-release-size]", size);
          document.querySelectorAll("[data-download]").forEach(function (el) {
            el.setAttribute("href", jar.browser_download_url);
          });
        } else {
          document.querySelectorAll("[data-download]").forEach(function (el) {
            el.setAttribute("href", release.html_url);
          });
        }
      })
      .catch(function () {
        /* static fallback keeps v1.0.0 and /releases/latest */
      })
      .finally(function () { window.clearTimeout(timer); });
  }
})();
