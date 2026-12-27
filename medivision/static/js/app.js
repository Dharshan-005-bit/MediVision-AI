/* ==========================================================================
   MediVision AI — front-end behaviour
   Progressive enhancement only: every page works without JavaScript, except
   the asynchronous analysis flow and chatbot which require it.
   ========================================================================== */
(function () {
  "use strict";

  var MV = (window.MV = window.MV || {});
  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var CSRF = csrfMeta ? csrfMeta.getAttribute("content") : "";

  var PALETTE = ["#1E7F8C", "#63C9D6", "#2F7D64", "#4A9CC4", "#B8862F", "#B4453F", "#7FB7A8"];

  MV.csrf = CSRF;

  MV.request = function (url, options) {
    options = options || {};
    options.headers = Object.assign(
      { "X-CSRF-Token": CSRF, "X-Requested-With": "XMLHttpRequest" },
      options.headers || {}
    );
    return fetch(url, Object.assign({ credentials: "same-origin" }, options));
  };

  MV.escape = function (value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  };

  MV.format = function (value) {
    var text = MV.escape(value);
    text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return text.replace(/\n/g, "<br>");
  };

  /* --------------------------------- toasts ------------------------------- */
  var TOAST_ICONS = {
    success: '<path d="m4 12.5 5 5L20 6.5"/>',
    danger: '<path d="M12 3 2.5 20h19L12 3Z"/><path d="M12 9v5M12 17.5h.01"/>',
    warning: '<path d="M12 3 2.5 20h19L12 3Z"/><path d="M12 9v5M12 17.5h.01"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'
  };
  var TOAST_TITLES = {
    success: "Success",
    danger: "Something went wrong",
    warning: "Please note",
    info: "Information"
  };

  MV.toast = function (message, type, timeout) {
    var stack = document.getElementById("toast-stack");
    if (!stack) return;
    type = type || "info";
    if (type === "error") type = "danger";
    var el = document.createElement("div");
    el.className = "toast toast-" + type;
    el.setAttribute("role", "status");
    el.innerHTML =
      '<span class="toast-icon" aria-hidden="true">' +
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">' +
      (TOAST_ICONS[type] || TOAST_ICONS.info) +
      "</svg></span>" +
      '<div class="toast-body"><p class="toast-title">' + (TOAST_TITLES[type] || "Notice") + "</p>" +
      "<p>" + MV.escape(message) + "</p></div>" +
      '<button class="toast-close" type="button" aria-label="Dismiss notification">' +
      '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="2" stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg></button>' +
      '<span class="toast-progress" aria-hidden="true"></span>';
    stack.appendChild(el);

    var dismiss = function () {
      if (el.classList.contains("is-leaving")) return;
      el.classList.add("is-leaving");
      window.setTimeout(function () { el.remove(); }, 260);
    };
    el.querySelector(".toast-close").addEventListener("click", dismiss);
    window.requestAnimationFrame(function () { el.classList.add("is-visible"); });
    var timer = window.setTimeout(dismiss, timeout || 5400);
    el.addEventListener("mouseenter", function () { window.clearTimeout(timer); });
    el.addEventListener("mouseleave", function () { timer = window.setTimeout(dismiss, 2600); });
  };

  function initServerFlashes() {
    var host = document.getElementById("server-flashes");
    if (!host) return;
    Array.prototype.forEach.call(host.querySelectorAll("[data-flash]"), function (node, index) {
      var type = node.getAttribute("data-flash") || "info";
      window.setTimeout(function () {
        MV.toast(node.getAttribute("data-message"), type);
      }, index * 160);
    });
  }

  /* -------------------------------- sidebar ------------------------------- */
  function initSidebar() {
    var toggles = document.querySelectorAll("[data-sidebar-toggle]");
    var closers = document.querySelectorAll("[data-sidebar-close]");
    function close() { document.body.classList.remove("sidebar-open"); }
    Array.prototype.forEach.call(toggles, function (btn) {
      btn.addEventListener("click", function () { document.body.classList.toggle("sidebar-open"); });
    });
    Array.prototype.forEach.call(closers, function (el) { el.addEventListener("click", close); });
    window.addEventListener("keydown", function (event) {
      if (event.key === "Escape") close();
    });
  }

  /* ------------------------------- dropdowns ------------------------------ */
  function initDropdowns() {
    var dropdowns = document.querySelectorAll("[data-dropdown]");
    Array.prototype.forEach.call(dropdowns, function (dd) {
      var trigger = dd.querySelector("[data-dropdown-trigger]");
      if (!trigger) return;
      trigger.addEventListener("click", function (event) {
        event.stopPropagation();
        Array.prototype.forEach.call(dropdowns, function (other) {
          if (other !== dd) other.classList.remove("open");
        });
        dd.classList.toggle("open");
        trigger.setAttribute("aria-expanded", dd.classList.contains("open"));
      });
    });
    document.addEventListener("click", function () {
      Array.prototype.forEach.call(dropdowns, function (dd) { dd.classList.remove("open"); });
    });
  }

  /* --------------------------------- modals ------------------------------- */
  var activeModal = null;
  function openModal(modal) {
    if (!modal) return;
    modal.classList.add("is-open");
    activeModal = modal;
    document.body.style.overflow = "hidden";
    var focusable = modal.querySelector("input, select, textarea, button:not([data-modal-close])");
    if (focusable) window.setTimeout(function () { focusable.focus(); }, 60);
  }
  function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove("is-open");
    if (activeModal === modal) activeModal = null;
    document.body.style.overflow = "";
  }
  MV.openModal = openModal;
  MV.closeModal = closeModal;

  function initModals() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-modal-open]"), function (btn) {
      btn.addEventListener("click", function () {
        openModal(document.getElementById(btn.getAttribute("data-modal-open")));
      });
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-modal-close]"), function (btn) {
      btn.addEventListener("click", function () { closeModal(btn.closest(".modal")); });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && activeModal) closeModal(activeModal);
    });
  }

  function initConfirm() {
    var modal = document.getElementById("confirm-modal");
    if (!modal) return;
    var title = document.getElementById("confirm-title");
    var message = document.getElementById("confirm-message");
    var accept = document.getElementById("confirm-accept");
    var pendingForm = null;

    Array.prototype.forEach.call(document.querySelectorAll("form[data-confirm]"), function (form) {
      form.addEventListener("submit", function (event) {
        if (form.dataset.confirmed === "true") return;
        event.preventDefault();
        pendingForm = form;
        title.textContent = form.getAttribute("data-confirm-title") || "Please confirm";
        message.textContent = form.getAttribute("data-confirm") || "Are you sure?";
        accept.textContent = form.getAttribute("data-confirm-action") || "Continue";
        openModal(modal);
      });
    });

    accept.addEventListener("click", function () {
      if (!pendingForm) return;
      pendingForm.dataset.confirmed = "true";
      closeModal(modal);
      pendingForm.submit();
    });
  }

  /* ---------------------------------- tabs -------------------------------- */
  function initTabs() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-tab-group]"), function (group) {
      var buttons = group.querySelectorAll("[data-tab]");
      Array.prototype.forEach.call(buttons, function (btn) {
        btn.addEventListener("click", function () {
          Array.prototype.forEach.call(buttons, function (other) {
            other.classList.remove("is-active");
            other.setAttribute("aria-selected", "false");
          });
          btn.classList.add("is-active");
          btn.setAttribute("aria-selected", "true");
          Array.prototype.forEach.call(group.querySelectorAll("[data-tab-panel]"), function (panel) {
            panel.classList.toggle("is-active", panel.getAttribute("data-tab-panel") === btn.getAttribute("data-tab"));
          });
        });
      });
      var initial = group.querySelector("[data-tab].is-active") || buttons[0];
      if (initial) initial.click();
    });
  }

  /* -------------------------------- counters ------------------------------ */
  function initCounters() {
    var nodes = document.querySelectorAll("[data-count]");
    if (!nodes.length) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    Array.prototype.forEach.call(nodes, function (node) {
      var target = parseFloat(node.getAttribute("data-count")) || 0;
      var decimals = (node.getAttribute("data-decimals") || "0") | 0;
      var suffix = node.getAttribute("data-suffix") || "";
      var duration = 800;
      var started = null;
      function tick(ts) {
        if (!started) started = ts;
        var progress = Math.min((ts - started) / duration, 1);
        var eased = 1 - Math.pow(1 - progress, 3);
        node.textContent = (target * eased).toFixed(decimals) + suffix;
        if (progress < 1) window.requestAnimationFrame(tick);
        else node.textContent = target.toFixed(decimals) + suffix;
      }
      window.requestAnimationFrame(tick);
    });
  }

  /* --------------------------------- charts ------------------------------- */
  function parseChart(el) {
    try {
      return JSON.parse(el.getAttribute("data-chart"));
    } catch (error) {
      return null;
    }
  }

  function buildChartConfig(spec) {
    var type = spec.type === "area" ? "line" : spec.type || "bar";
    var isCircular = type === "doughnut" || type === "pie";
    var datasets = [
      {
        label: spec.label || "Value",
        data: spec.values || [],
        borderColor: isCircular ? "#fff" : PALETTE[0],
        backgroundColor: isCircular
          ? (spec.values || []).map(function (_, i) { return PALETTE[i % PALETTE.length] + "E6"; })
          : spec.values2
            ? "rgba(30,127,140,.16)"
            : "rgba(30,127,140,.72)",
        borderWidth: isCircular ? 2 : 2,
        fill: type === "line",
        tension: 0.35,
        pointRadius: type === "line" ? 3 : 0,
        pointBackgroundColor: PALETTE[0],
        pointBorderColor: "#fff",
        pointBorderWidth: 1.5,
        borderRadius: type === "bar" ? 6 : 0,
        maxBarThickness: 42
      }
    ];
    if (spec.values2) {
      datasets.push({
        label: spec.label2 || "Series 2",
        data: spec.values2,
        borderColor: PALETTE[1],
        backgroundColor: "rgba(99,201,214,.25)",
        borderWidth: 2,
        borderDash: [5, 4],
        fill: false,
        tension: 0.35,
        pointRadius: 2.5,
        pointBackgroundColor: PALETTE[1],
        pointBorderColor: "#fff",
        pointBorderWidth: 1.5
      });
    }
    var options = {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 700, easing: "easeOutQuart" },
      plugins: {
        legend: {
          display: !!spec.values2 || isCircular,
          position: isCircular ? "bottom" : "top",
          labels: {
            boxWidth: 9, boxHeight: 9, usePointStyle: true, pointStyle: "circle",
            color: "#5C757D", font: { size: 11, family: "Inter, Segoe UI, sans-serif" }
          }
        },
        tooltip: {
          backgroundColor: "rgba(20,60,68,.94)",
          padding: 10, cornerRadius: 8, titleFont: { size: 11 }, bodyFont: { size: 11 },
          displayColors: true, boxWidth: 8, boxHeight: 8
        }
      }
    };
    if (isCircular) {
      options.cutout = type === "doughnut" ? "62%" : 0;
    } else {
      options.scales = {
        x: {
          grid: { display: false },
          border: { display: false },
          ticks: { color: "#7A9098", font: { size: 10.5 }, maxRotation: 0, autoSkip: true }
        },
        y: {
          beginAtZero: true,
          grid: { color: "rgba(30,127,140,.08)" },
          border: { display: false },
          ticks: { color: "#7A9098", font: { size: 10.5 }, precision: 0 }
        }
      };
    }
    return { type: type, data: { labels: spec.labels || [], datasets: datasets }, options: options };
  }

  function renderCharts() {
    var canvases = document.querySelectorAll("canvas[data-chart]");
    if (!canvases.length) return;
    if (typeof window.Chart === "undefined") {
      Array.prototype.forEach.call(canvases, function (canvas) {
        var wrap = canvas.parentNode;
        wrap.innerHTML = '<div class="chart-fallback">Charts could not load (Chart.js is unavailable). ' +
          "All values are listed in the surrounding tables.</div>";
      });
      return;
    }
    window.Chart.defaults.font.family = "Inter, Segoe UI, sans-serif";
    window.Chart.defaults.color = "#5C757D";
    Array.prototype.forEach.call(canvases, function (canvas) {
      var spec = parseChart(canvas);
      if (!spec) return;
      var config = buildChartConfig(spec);
      try {
        var chart = new window.Chart(canvas.getContext("2d"), config);
        canvas._mvChart = chart;
      } catch (error) {
        // Canvas rendering unsupported — leave the fallback message.
        canvas.parentNode.innerHTML = '<div class="chart-fallback">This chart could not be rendered.</div>';
      }
    });
  }
  MV.renderCharts = renderCharts;

  /* -------------------------------- dropzone ------------------------------ */
  function initDropzones() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-dropzone]"), function (zone) {
      var input = zone.querySelector('input[type="file"]');
      var preview = zone.querySelector("[data-preview]");
      var empty = zone.querySelector("[data-dropzone-empty]");
      var img = zone.querySelector("[data-preview-img]");
      var nameEl = zone.querySelector("[data-preview-name]");
      var metaEl = zone.querySelector("[data-preview-meta]");
      if (!input) return;
      var maxMb = parseFloat(zone.getAttribute("data-max-mb")) || 12;
      var allowed = (zone.getAttribute("data-accept") || "png,jpg,jpeg,bmp,tif,tiff").split(",");

      function reset() {
        input.value = "";
        if (preview) preview.classList.remove("is-visible");
        if (empty) empty.style.display = "";
        if (img) img.removeAttribute("src");
      }

      function handle(file) {
        if (!file) return;
        var ext = (file.name.split(".").pop() || "").toLowerCase();
        if (allowed.indexOf(ext) === -1) {
          MV.toast("Unsupported file type. Use " + allowed.join(", ").toUpperCase() + ".", "danger");
          reset();
          return;
        }
        if (file.size > maxMb * 1024 * 1024) {
          MV.toast("That file is " + (file.size / 1024 / 1024).toFixed(1) + " MB. The maximum is " + maxMb + " MB.", "danger");
          reset();
          return;
        }
        if (img) {
          // Use a data URL so the preview is allowed by the app's CSP and
          // remains available after the local file selection event.
          var reader = new FileReader();
          reader.onload = function (loadEvent) {
            img.src = loadEvent.target.result;
          };
          reader.onerror = function () {
            img.removeAttribute("src");
            MV.toast("The selected image could not be previewed by this browser.", "warning");
          };
          reader.readAsDataURL(file);
        }
        if (nameEl) nameEl.textContent = file.name;
        if (metaEl) {
          metaEl.textContent = (file.size / 1024).toFixed(0) + " KB · " + (file.type || "image");
        }
        if (preview) preview.classList.add("is-visible");
        if (empty) empty.style.display = "none";
      }

      input.addEventListener("change", function () { handle(input.files[0]); });
      ["dragenter", "dragover"].forEach(function (eventName) {
        zone.addEventListener(eventName, function (event) {
          event.preventDefault();
          zone.classList.add("is-dragover");
        });
      });
      ["dragleave", "drop"].forEach(function (eventName) {
        zone.addEventListener(eventName, function (event) {
          event.preventDefault();
          zone.classList.remove("is-dragover");
        });
      });
      zone.addEventListener("drop", function (event) {
        var files = event.dataTransfer && event.dataTransfer.files;
        if (files && files.length) {
          input.files = files;
          handle(files[0]);
        }
      });
      var clearBtn = zone.querySelector("[data-preview-clear]");
      if (clearBtn) {
        clearBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          reset();
        });
      }
    });
  }

  /* -------------------------------- analysis ------------------------------ */
  function initAnalyzeForm() {
    var form = document.getElementById("analyze-form");
    if (!form) return;
    var overlay = document.getElementById("analysis-overlay");
    var stageText = document.getElementById("overlay-stage");
    var stages = overlay ? overlay.querySelectorAll(".stage-list li") : [];
    var errorBox = document.getElementById("analyze-error");
    var submitBtn = form.querySelector('button[type="submit"]');
    var timers = [];

    var messages = [
      "Validating image and metadata…",
      "Applying modality-specific preprocessing…",
      "Running the active model…",
      "Computing Grad-CAM attention map…",
      "Saving results and preparing your report…"
    ];

    function setStage(index) {
      if (stageText) stageText.textContent = messages[Math.min(index, messages.length - 1)];
      Array.prototype.forEach.call(stages, function (li, i) {
        li.classList.toggle("is-active", i === index);
        li.classList.toggle("is-done", i < index);
      });
    }

    function startStages() {
      var index = 0;
      setStage(0);
      timers.push(window.setInterval(function () {
        index += 1;
        if (index < messages.length) setStage(index);
      }, 1500));
    }

    function stopStages() {
      timers.forEach(window.clearInterval);
      timers = [];
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (errorBox) { errorBox.hidden = true; errorBox.classList.remove("is-visible"); }

      var input = form.querySelector('input[type="file"]');
      var modality = form.querySelector('input[name="modality"]:checked');
      if (!input || !input.files.length) {
        MV.toast("Select a medical image to analyse.", "warning");
        return;
      }
      if (!modality) {
        MV.toast("Choose the imaging modality that matches the image.", "warning");
        return;
      }

      var data = new FormData(form);
      if (submitBtn) { submitBtn.classList.add("is-loading"); submitBtn.disabled = true; }
      if (overlay) overlay.hidden = false;
      startStages();

      MV.request(form.getAttribute("action"), { method: "POST", body: data })
        .then(function (response) {
          return response.text().then(function (body) {
            var payload;
            try {
              payload = JSON.parse(body);
            } catch (parseError) {
              payload = {
                ok: false,
                error: "The server returned a non-JSON response (HTTP " + response.status +
                  "). Check the Flask terminal for the traceback."
              };
            }
            return { status: response.status, payload: payload };
          });
        })
        .then(function (result) {
          if (result.payload && result.payload.ok) {
            setStage(messages.length - 1);
            MV.toast("Analysis complete. Opening your result…", "success");
            window.setTimeout(function () { window.location.href = result.payload.redirect; }, 700);
            return;
          }
          stopStages();
          if (overlay) overlay.hidden = true;
          if (submitBtn) { submitBtn.classList.remove("is-loading"); submitBtn.disabled = false; }
          var message = (result.payload && result.payload.error) || "The analysis could not be completed.";
          MV.toast(message, "danger", 9000);
          if (errorBox) {
            errorBox.innerHTML = '<strong>Analysis failed.</strong> ' + MV.escape(message) +
              (result.payload && result.payload.history_url
                ? ' <a href="' + result.payload.history_url + '">View history</a>'
                : "");
            errorBox.hidden = false;
          }
        })
        .catch(function () {
          stopStages();
          if (overlay) overlay.hidden = true;
          if (submitBtn) { submitBtn.classList.remove("is-loading"); submitBtn.disabled = false; }
          MV.toast("Network error. Check your connection and try again.", "danger");
        });
    });
  }

  /* ---------------------------------- chat -------------------------------- */
  function initChat() {
    var form = document.getElementById("chat-form");
    if (!form) return;
    var log = document.getElementById("chat-log");
    var input = document.getElementById("chat-input");
    var suggestions = document.getElementById("chat-suggestions");

    function append(role, html) {
      var wrap = document.createElement("div");
      wrap.className = "msg " + role;
      wrap.innerHTML =
        '<span class="msg-avatar" aria-hidden="true">' + (role === "user" ? "YOU" : "AI") + "</span>" +
        '<div class="bubble">' + html + "</div>";
      log.appendChild(wrap);
      log.scrollTop = log.scrollHeight;
      return wrap;
    }

    function send(text) {
      if (!text) return;
      append("user", MV.escape(text));
      var typing = append("bot", '<span class="typing"><span></span><span></span><span></span></span>');
      input.value = "";
      MV.request("/api/chatbot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text })
      })
        .then(function (response) { return response.json(); })
        .then(function (payload) {
          typing.remove();
          append("bot", MV.format(payload.answer || "I could not answer that."));
          if (suggestions && payload.suggestions && payload.suggestions.length) {
            suggestions.innerHTML = "";
            payload.suggestions.forEach(function (item) {
              var btn = document.createElement("button");
              btn.type = "button";
              btn.className = "chip";
              btn.textContent = item;
              btn.addEventListener("click", function () { send(item); });
              suggestions.appendChild(btn);
            });
          }
        })
        .catch(function () {
          typing.remove();
          append("bot", "I could not reach the assistant. Check your connection and try again.");
        });
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      send((input.value || "").trim());
    });

    if (suggestions) {
      Array.prototype.forEach.call(suggestions.querySelectorAll("button"), function (btn) {
        btn.addEventListener("click", function () { send(btn.textContent.trim()); });
      });
    }
  }

  /* ------------------------------- lightbox ------------------------------- */
  function initLightbox() {
    var nodes = document.querySelectorAll("[data-lightbox]");
    if (!nodes.length) return;
    var lightbox = document.createElement("div");
    lightbox.className = "lightbox";
    lightbox.innerHTML =
      '<button class="icon-btn lightbox-close" type="button" aria-label="Close preview">' +
      '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
      'stroke-linecap="round"><path d="m6 6 12 12M18 6 6 18"/></svg></button><img alt="Enlarged view">';
    document.body.appendChild(lightbox);
    var image = lightbox.querySelector("img");
    function close() { lightbox.classList.remove("is-open"); }
    lightbox.addEventListener("click", close);
    Array.prototype.forEach.call(nodes, function (node) {
      node.addEventListener("click", function () {
        image.src = node.getAttribute("data-lightbox") || node.src;
        image.alt = node.alt || "Medical image preview";
        lightbox.classList.add("is-open");
      });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") close();
    });
  }

  /* -------------------------------- training ------------------------------ */
  function initTrainingPoll() {
    var page = document.querySelector("[data-training-page]");
    if (!page) return;
    var url = page.getAttribute("data-status-url");
    var statusUrl = page.getAttribute("data-run-url");
    var finished = page.getAttribute("data-status") === "completed" || page.getAttribute("data-status") === "failed";
    if (!url || finished) return;

    function field(name) { return page.querySelector('[data-field="' + name + '"]'); }

    function setField(name, value) {
      var el = field(name);
      if (el && value != null) el.textContent = value;
    }

    var poll = window.setInterval(function () {
      MV.request(url, { method: "GET" })
        .then(function (response) { return response.json(); })
        .then(function (data) {
          if (!data.ok) return;
          var bar = field("progress-bar");
          if (bar) bar.style.width = Math.max(2, data.progress) + "%";
          setField("progress-text", data.progress + "%");
          setField("status", data.status);
          setField("message", data.message || "");
          setField("epoch", data.current_epoch + " / " + data.epochs);
          if (data.accuracy != null) setField("accuracy", (data.accuracy * 100).toFixed(2) + "%");
          if (data.val_accuracy != null) setField("val_accuracy", (data.val_accuracy * 100).toFixed(2) + "%");
          if (data.f1 != null) setField("f1", (data.f1 * 100).toFixed(2) + "%");
          var log = field("log");
          if (log && data.log) { log.textContent = data.log; log.scrollTop = log.scrollHeight; }

          var dot = page.querySelector(".live-dot");
          if (dot && data.status !== "running") dot.classList.add("is-idle");

          if (data.status === "completed") {
            window.clearInterval(poll);
            MV.toast("Training completed. Reloading results…", "success");
            window.setTimeout(function () { window.location.href = statusUrl || window.location.href; }, 1400);
          } else if (data.status === "failed") {
            window.clearInterval(poll);
            MV.toast("Training failed. Review the log for details.", "danger", 8000);
            window.setTimeout(function () { window.location.href = statusUrl || window.location.href; }, 2000);
          }
        })
        .catch(function () { /* transient network error: keep polling */ });
    }, 2600);
  }

  /* ----------------------------- notifications ---------------------------- */
  function initNotificationPoll() {
    var badges = document.querySelectorAll("[data-notification-count]");
    if (!badges.length) return;
    function update() {
      fetch("/api/notifications/count", { credentials: "same-origin" })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (data) {
          if (!data || !data.ok) return;
          var count = data.admin != null && data.admin > 0 && document.body.classList.contains("is-admin")
            ? data.admin
            : data.user;
          Array.prototype.forEach.call(badges, function (badge) {
            badge.textContent = count > 99 ? "99+" : count;
            badge.classList.toggle("is-empty", !count);
          });
        })
        .catch(function () {});
    }
    window.setInterval(update, 60000);
  }

  /* ---------------------------------- misc -------------------------------- */
  function initFilters() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-autosubmit]"), function (select) {
      select.addEventListener("change", function () {
        var form = select.closest("form");
        if (form) form.submit();
      });
    });
  }

  function initPasswordStrength() {
    Array.prototype.forEach.call(document.querySelectorAll("[data-strength]"), function (input) {
      var meter = document.querySelector(input.getAttribute("data-strength"));
      if (!meter) return;
      var fill = meter.querySelector("span");
      input.addEventListener("input", function () {
        var value = input.value;
        var score = 0;
        if (value.length >= 8) score += 1;
        if (value.length >= 12) score += 1;
        if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score += 1;
        if (/\d/.test(value)) score += 1;
        if (/[^A-Za-z0-9]/.test(value)) score += 1;
        var widths = ["0%", "22%", "44%", "66%", "84%", "100%"];
        var colors = ["#CFDFE3", "#B4453F", "#B8862F", "#A9721F", "#2F7D64", "#2F7D64"];
        fill.style.width = widths[score];
        fill.style.background = colors[score];
      });
    });
  }

  function initPageTransitions() {
    var content = document.querySelector(".content");
    if (content) content.classList.add("page-enter");
  }

  document.addEventListener("DOMContentLoaded", function () {
    initServerFlashes();
    initSidebar();
    initDropdowns();
    initModals();
    initConfirm();
    initTabs();
    initCounters();
    initDropzones();
    initAnalyzeForm();
    initChat();
    initLightbox();
    initTrainingPoll();
    initNotificationPoll();
    initFilters();
    initPasswordStrength();
    initPageTransitions();
    renderCharts();
  });
})();
