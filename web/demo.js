/* Living README demo.
 *
 * Static page, no external resources. Shows the real generated panel
 * (../assets/living.svg) with its state readout (../assets/state.json),
 * plus the four simulated preset previews
 * (../assets/presets/{calm,busy,storm,night}.svg), always labelled
 * "simulated preview". Loading state is in the HTML first; every asset
 * that fails to load gets an honest error state instead of a blank box.
 */
(function () {
  "use strict";

  var REAL_SVG = "../assets/living.svg";
  var REAL_STATE = "../assets/state.json";
  var PRESET_NAMES = ["calm", "busy", "storm", "night"];

  function $(selector, root) {
    return (root || document).querySelector(selector);
  }

  function setStatus(state, text) {
    var status = $("#status");
    status.dataset.state = state;
    $("#status-text").textContent = text;
  }

  function loadImage(src) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      img.onload = function () { resolve(src); };
      img.onerror = function () { reject(new Error("could not load " + src)); };
      img.src = src;
    });
  }

  /* The real panel is regenerated every six hours; bypass stale caches
     so visitors see the current ocean, not last week's. */
  function fresh(url) {
    return url + "?v=" + Date.now();
  }

  function titleCase(value) {
    var text = String(value);
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function formatPercent(value) {
    return Math.round(Number(value) * 100) + "%";
  }

  function formatSeconds(value) {
    return Number(value).toFixed(0) + "s per crossing";
  }

  function formatYesNo(value) {
    return value ? "Yes" : "No";
  }

  var STATE_FIELDS = [
    ["label", "State", titleCase],
    ["energy", "Ocean energy", formatPercent],
    ["whale_speed", "Whale speed", formatSeconds],
    ["koi_count", "Koi", String],
    ["koi_gather", "Koi gathering", formatPercent],
    ["bubble_density", "Bubble density", formatPercent],
    ["palette", "Palette (IST clock)", titleCase],
    ["season", "Season", titleCase],
    ["storm", "Storm (failing CI)", formatYesNo],
    ["simulated", "Simulated?", formatYesNo]
  ];

  var METRIC_FIELDS = [
    ["username", "GitHub user", String],
    ["commits_7d", "Commits", String],
    ["contributions_7d", "Contributions", String],
    ["merged_prs_7d", "Merged pull requests", String],
    ["open_prs", "Open pull requests", String],
    ["failing_ci_repos", "Repos with failing CI", String],
    ["hour_ist", "Hour (IST)", String],
    ["month", "Month", String]
  ];

  function fillReadout(list, source, fields) {
    var rows = 0;
    fields.forEach(function (field) {
      var key = field[0];
      if (!source || !(key in source) || source[key] === null) return;
      var dt = document.createElement("dt");
      dt.textContent = field[1];
      var dd = document.createElement("dd");
      /* textContent only: state.json is data, never markup. */
      dd.textContent = field[2](source[key]);
      list.appendChild(dt);
      list.appendChild(dd);
      rows += 1;
    });
    return rows;
  }

  var realImageFailed = false;

  function showRealState(state) {
    $("#readout-loading").hidden = true;
    var readout = $("#readout");
    if (fillReadout(readout, state, STATE_FIELDS) > 0) {
      readout.hidden = false;
    }
    var metrics = $("#metrics");
    if (state.metrics && fillReadout(metrics, state.metrics, METRIC_FIELDS) > 0) {
      metrics.hidden = false;
      $("#metrics-heading").hidden = false;
    }

    var badge = $("#real-badge");
    if (state.simulated) {
      if (!realImageFailed) {
        badge.textContent = "Simulated state";
        badge.className = "badge badge-simulated";
      }
      $("#simulated-warning").hidden = false;
      setStatus(
        "simulated",
        "Loaded — but the current state is simulated (generated from a preset), not real activity."
      );
    } else {
      if (!realImageFailed) {
        badge.textContent = "Real activity";
        badge.className = "badge badge-real";
      }
      var label = state.label ? titleCase(state.label) : "Current";
      setStatus(
        "ok",
        "Real panel loaded — current state: " + label +
          (state.palette ? ", " + state.palette + " palette" : "") +
          (state.storm ? ", storm (failing CI)" : "") + "."
      );
    }
  }

  function showRealStateError() {
    $("#readout-loading").hidden = true;
    $("#readout-error").hidden = false;
    var badge = $("#real-badge");
    if (badge.textContent === "Loading…") {
      badge.textContent = "State unavailable";
      badge.className = "badge badge-error";
    }
  }

  function loadRealPanel() {
    var img = $("#real-img");
    var imageReady = loadImage(fresh(REAL_SVG)).then(
      function (src) {
        img.src = src;
        img.hidden = false;
        $("#real-loading").hidden = true;
        return true;
      },
      function () {
        realImageFailed = true;
        $("#real-loading").hidden = true;
        $("#real-error").hidden = false;
        var badge = $("#real-badge");
        badge.textContent = "Panel unavailable";
        badge.className = "badge badge-error";
        return false;
      }
    );

    var stateReady = fetch(fresh(REAL_STATE), { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) throw new Error("state.json: HTTP " + response.status);
        return response.json();
      })
      .then(
        function (state) {
          showRealState(state);
          return true;
        },
        function () {
          showRealStateError();
          return false;
        }
      );

    Promise.all([imageReady, stateReady]).then(function (results) {
      var imageOk = results[0];
      var stateOk = results[1];
      if (!imageOk && !stateOk) {
        setStatus(
          "error",
          "The real panel assets could not be loaded — they may not have been generated yet. Simulated previews below still show every state."
        );
      } else if (!imageOk) {
        setStatus(
          "error",
          "State loaded, but the panel image (assets/living.svg) could not be loaded."
        );
      } else if (!stateOk) {
        setStatus(
          "error",
          "Panel loaded, but its state readout (assets/state.json) could not be loaded."
        );
      }
      /* Both loaded: showRealState already set the status. */
    });
  }

  function loadPresets() {
    PRESET_NAMES.forEach(function (name) {
      var card = document.querySelector('[data-preset="' + name + '"]');
      if (!card) return;
      var src = "../assets/presets/" + name + ".svg";
      var img = $("[data-img]", card);
      var loading = $("[data-loading]", card);
      var error = $("[data-error]", card);
      var enlarge = $("[data-enlarge]", card);

      loadImage(src).then(
        function () {
          img.src = src;
          img.hidden = false;
          loading.hidden = true;
          enlarge.disabled = false;
          enlarge.addEventListener("click", function () {
            openLightbox(name, src, img.alt);
          });
        },
        function () {
          loading.hidden = true;
          error.hidden = false;
          enlarge.disabled = true;
          enlarge.textContent = "Preview unavailable";
        }
      );
    });
  }

  function openLightbox(name, src, alt) {
    var dialog = $("#lightbox");
    var img = $("#lightbox-img");
    $("#lightbox-title").textContent = titleCase(name) + " — simulated preview";
    img.src = src;
    img.alt = alt;
    $("#lightbox-note").textContent =
      "Simulated preview: fixed, made-up activity run through the same " +
      "generator. This is not real GitHub activity.";
    if (typeof dialog.showModal === "function") {
      dialog.showModal();
      $("#lightbox-close").focus();
    } else {
      /* Very old browsers without <dialog>: open the SVG itself. */
      window.open(src, "_blank", "noopener");
    }
  }

  function wireLightbox() {
    var dialog = $("#lightbox");
    $("#lightbox-close").addEventListener("click", function () {
      dialog.close();
    });
    /* Clicking the backdrop (outside the dialog box) closes it;
       Escape and focus handling are native to <dialog>. */
    dialog.addEventListener("click", function (event) {
      var rect = dialog.getBoundingClientRect();
      var inside =
        event.clientX >= rect.left && event.clientX <= rect.right &&
        event.clientY >= rect.top && event.clientY <= rect.bottom;
      if (!inside) dialog.close();
    });
  }

  loadRealPanel();
  loadPresets();
  wireLightbox();
})();
