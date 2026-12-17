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
  var SEASONS = ["winter", "spring", "summer", "monsoon", "autumn"];

  /* Festival table, mirrored by hand from living/festivals.json (the
     canonical source of truth — if either changes, update the other).
     Dates are the 2026 and 2027 anchors (range start for multi-day
     festivals); the preview SVGs were generated from the 2026 anchors.
     Lunar dates can be a day out with moon sighting. */
  var FESTIVALS = [
    { id: "new-year", name: "New Year", region: "Worldwide", dates: ["2026-01-01", "2027-01-01"] },
    { id: "pongal", name: "Pongal", region: "Tamil Nadu, India", dates: ["2026-01-14", "2027-01-14"] },
    { id: "lunar-new-year", name: "Lunar New Year", region: "China / East and Southeast Asia", dates: ["2026-02-17", "2027-02-06"] },
    { id: "carnival", name: "Carnival", region: "Brazil (Rio de Janeiro)", dates: ["2026-02-13", "2027-02-05"] },
    { id: "holi", name: "Holi", region: "India", dates: ["2026-03-03", "2027-03-22"] },
    { id: "eid-al-fitr", name: "Eid al-Fitr", region: "India / worldwide", dates: ["2026-03-20", "2027-03-10"] },
    { id: "sakura", name: "Sakura (cherry blossom)", region: "Japan", dates: ["2026-03-25", "2027-03-25"] },
    { id: "baisakhi", name: "Baisakhi", region: "Punjab, India", dates: ["2026-04-14", "2027-04-14"] },
    { id: "bihu", name: "Rongali Bihu", region: "Assam, India", dates: ["2026-04-14", "2027-04-14"] },
    { id: "songkran", name: "Songkran", region: "Thailand", dates: ["2026-04-13", "2027-04-13"] },
    { id: "bastille", name: "Bastille Day", region: "France", dates: ["2026-07-14", "2027-07-14"] },
    { id: "ganesh-chaturthi", name: "Ganesh Chaturthi", region: "Maharashtra, India", dates: ["2026-09-14", "2027-09-04"] },
    { id: "onam", name: "Onam", region: "Kerala, India", dates: ["2026-08-26", "2027-09-12"] },
    { id: "durga-puja", name: "Durga Puja", region: "West Bengal, India", dates: ["2026-10-17", "2027-10-06"] },
    { id: "oktoberfest", name: "Oktoberfest", region: "Germany (Munich)", dates: ["2026-09-19", "2027-09-18"] },
    { id: "diwali", name: "Diwali", region: "India", dates: ["2026-11-08", "2027-10-29"] },
    { id: "halloween", name: "Halloween", region: "United States / worldwide", dates: ["2026-10-31", "2027-10-31"] },
    { id: "thanksgiving", name: "Thanksgiving", region: "United States", dates: ["2026-11-26", "2027-11-25"] },
    { id: "hornbill", name: "Hornbill Festival", region: "Nagaland, India", dates: ["2026-12-01", "2027-12-01"] },
    { id: "christmas", name: "Christmas", region: "Worldwide", dates: ["2026-12-25", "2027-12-25"] },
  ];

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

  /* The real panel is regenerated every 15 minutes; bypass stale caches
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

  function formatFestival(value) {
    /* Defensive: state.json may carry no festival, a plain string, or
       the {id, name, region, date} object the CLI writes. */
    if (typeof value === "string") return titleCase(value);
    if (value && typeof value === "object") {
      var text = value.name ? String(value.name) : String(value.id || "");
      if (value.region) text += " (" + value.region + ")";
      if (value.date) text += ", " + value.date;
      return text || "—";
    }
    return String(value);
  }

  var STATE_FIELDS = [
    ["label", "State", titleCase],
    ["energy", "Ocean energy", formatPercent],
    ["whale_speed", "Whale speed", formatSeconds],
    ["koi_count", "Koi", String],
    ["koi_gather", "Koi gathering", formatPercent],
    ["bubble_density", "Bubble density", formatPercent],
    ["palette", "Palette (IST clock)", titleCase],
    ["time_ist", "Clock (IST)", String],
    ["time_of_day", "Time of day", titleCase],
    ["season", "Season", titleCase],
    ["festival", "Festival", formatFestival],
    ["storm", "Storm (failing CI)", formatYesNo],
    ["simulated", "Simulated?", formatYesNo],
    ["generated_at_ist", "Generated (IST)", String]
  ];

  var METRIC_FIELDS = [
    ["username", "GitHub user", String],
    ["commits_7d", "Commits", String],
    ["contributions_7d", "Contributions", String],
    ["merged_prs_7d", "Merged pull requests", String],
    ["open_prs", "Open pull requests", String],
    ["public_repos", "Public repos", String],
    ["failing_ci_repos", "Repos with failing CI", String],
    ["hour_ist", "Hour (IST)", String],
    ["minute_ist", "Minute (IST)", String],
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

  /* Live clock (IST): ticks every second for the display, re-draws
     the sky strip and re-fetches state.json every minute, and reloads
     the real panel when the generated hour has changed. The panel
     itself is a static SVG refreshed every 15 minutes — only this card is live.
     The sky strip mirrors the generator's time-of-day keyframes
     (living/render.py _TIME_KEYFRAMES) in miniature: same minute
     boundaries, same sun arc 06:00-18:00 and moon at night. */
  var lastStateHour = null;
  var lastStateMinute = null;
  var lastStateSeason = null;
  var lastGeneratedAt = null; /* Date of state.json's generated_at_utc */
  var simTotal = null; /* null = live; otherwise simulated minutes */

  /* Phase boundaries, same as the generator: dawn 05:00, day 09:00,
     dusk 17:00, night 20:00. */
  var PHASES = [
    { at: 0, name: "night" },
    { at: 300, name: "dawn" },
    { at: 540, name: "day" },
    { at: 1020, name: "dusk" },
    { at: 1200, name: "night" },
    { at: 1440, name: "night" }
  ];

  /* Sky keyframes for the strip: [minute, sky top/mid/bottom, orb, stars]. */
  var SKY_KEYS = [
    [0, ["#050914", "#0d1b38", "#14264d"], "#f4f1de", 72],
    [300, ["#050914", "#0d1b38", "#14264d"], "#f4f1de", 72],
    [360, ["#2e3a67", "#8a5a7d", "#f2a65a"], "#ffb26b", 24],
    [540, ["#5fb6dd", "#a8dcf0", "#dff6ff"], "#ffd93d", 0],
    [720, ["#6fc3e8", "#b8e4f5", "#eaf9ff"], "#ffe14d", 0],
    [960, ["#5fb6dd", "#a8dcf0", "#dff6ff"], "#ffd93d", 0],
    [1020, ["#3b2f63", "#9c4a6e", "#e76f51"], "#ff8c5a", 30],
    [1110, ["#3b2f63", "#9c4a6e", "#e76f51"], "#ff8c5a", 30],
    [1200, ["#050914", "#0d1b38", "#14264d"], "#f4f1de", 72],
    [1440, ["#050914", "#0d1b38", "#14264d"], "#f4f1de", 72]
  ];

  function hexRgb(hex) {
    return [
      parseInt(hex.slice(1, 3), 16),
      parseInt(hex.slice(3, 5), 16),
      parseInt(hex.slice(5, 7), 16)
    ];
  }

  function lerpHex(a, b, t) {
    var ra = hexRgb(a), rb = hexRgb(b);
    var out = "#";
    for (var i = 0; i < 3; i++) {
      var v = Math.round(ra[i] + (rb[i] - ra[i]) * t);
      out += ("0" + v.toString(16)).slice(-2);
    }
    return out;
  }

  function phaseFor(total) {
    var name = "night";
    for (var i = 0; i < PHASES.length; i++) {
      if (total >= PHASES[i].at) name = PHASES[i].name;
    }
    return name;
  }

  function nextChange(total) {
    var bounds = [300, 540, 1020, 1200, 1440];
    for (var i = 0; i < bounds.length; i++) {
      if (total < bounds[i]) {
        return { at: bounds[i] % 1440, inMinutes: bounds[i] - total,
                 name: phaseFor(bounds[i] % 1440) };
      }
    }
    return { at: 300, inMinutes: 1440 - total + 300, name: "dawn" };
  }

  function skyFor(total) {
    var before = SKY_KEYS[0], after = SKY_KEYS[SKY_KEYS.length - 1], t = 0;
    for (var i = 0; i < SKY_KEYS.length - 1; i++) {
      if (total >= SKY_KEYS[i][0] && total < SKY_KEYS[i + 1][0]) {
        before = SKY_KEYS[i];
        after = SKY_KEYS[i + 1];
        t = (total - before[0]) / (after[0] - before[0]);
        break;
      }
    }
    var sky = [];
    for (var j = 0; j < 3; j++) sky.push(lerpHex(before[1][j], after[1][j], t));
    return {
      sky: sky,
      orb: lerpHex(before[2], after[2], t),
      stars: Math.round(before[3] + (after[3] - before[3]) * t)
    };
  }

  function orbFor(total) {
    var progress, isMoon;
    if (total >= 360 && total <= 1080) {
      progress = (total - 360) / 720; isMoon = false;
    } else if (total >= 1080) {
      progress = (total - 1080) / 720; isMoon = true;
    } else {
      progress = (total + 360) / 720; isMoon = true;
    }
    return {
      x: 24 + 252 * progress,
      y: 52 - 34 * Math.sin(Math.PI * progress),
      isMoon: isMoon
    };
  }

  function istNow() {
    var parts = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata", hour12: false,
      hour: "2-digit", minute: "2-digit", second: "2-digit"
    }).formatToParts(new Date());
    var get = function (type) {
      for (var i = 0; i < parts.length; i++) {
        if (parts[i].type === type) return parseInt(parts[i].value, 10);
      }
      return 0;
    };
    /* en-GB hour "24" at midnight: normalise to 0. */
    var hour = get("hour") % 24;
    return { hour: hour, minute: get("minute"), second: get("second"),
             total: hour * 60 + get("minute") };
  }

  function pad2(n) {
    return (n < 10 ? "0" : "") + n;
  }

  function renderSkyStrip(total) {
    var sky = skyFor(total);
    var orb = orbFor(total);
    var stars = "";
    /* Deterministic star dots from the minute, so the strip does not
       reshuffle every second. */
    for (var i = 0; i < Math.min(sky.stars, 14); i++) {
      var sx = (Math.sin(total * 12.9898 + i * 78.233) * 43758.5453 % 1 + 1) % 1;
      var sy = (Math.sin(total * 3.7 + i * 11.13) * 24634.6345 % 1 + 1) % 1;
      stars += '<circle cx="' + (8 + sx * 284).toFixed(1) + '" cy="' +
        (4 + sy * 40).toFixed(1) + '" r="1.6" fill="#ffffff" opacity="0.85"/>';
    }
    var moonShadow = orb.isMoon
      ? '<circle cx="' + (orb.x + 5).toFixed(1) + '" cy="' + (orb.y - 3).toFixed(1) +
        '" r="9" fill="' + sky.sky[1] + '"/>'
      : "";
    $("#clock-sky").innerHTML =
      '<svg viewBox="0 0 300 90" preserveAspectRatio="none" style="width:100%;height:90px;display:block" role="presentation">' +
      '<defs><linearGradient id="clockSky" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0" stop-color="' + sky.sky[0] + '"/>' +
      '<stop offset="0.55" stop-color="' + sky.sky[1] + '"/>' +
      '<stop offset="1" stop-color="' + sky.sky[2] + '"/></linearGradient></defs>' +
      '<rect x="0" y="0" width="300" height="58" fill="url(#clockSky)"/>' +
      stars +
      '<circle cx="' + orb.x.toFixed(1) + '" cy="' + orb.y.toFixed(1) +
      '" r="17" fill="' + sky.orb + '" opacity="0.18"/>' +
      '<circle cx="' + orb.x.toFixed(1) + '" cy="' + orb.y.toFixed(1) +
      '" r="10" fill="' + sky.orb + '"/>' + moonShadow +
      '<rect x="0" y="58" width="300" height="32" fill="#0a3556"/>' +
      '<rect x="0" y="58" width="300" height="2" fill="' + sky.sky[2] + '"/>' +
      "</svg>";
  }

  function tickClock() {
    var now = istNow();
    var total = simTotal === null ? now.total : simTotal;
    var phase = phaseFor(total);
    var next = nextChange(total);
    var clockText = simTotal === null
      ? pad2(now.hour) + ":" + pad2(now.minute) + ":" + pad2(now.second) + " IST"
      : pad2(Math.floor(total / 60)) + ":" + pad2(total % 60) + " IST (simulated)";
    $("#clock-time").textContent = clockText;
    $("#clock-phase").textContent =
      titleCase(phase) +
      (lastStateSeason ? " · " + titleCase(lastStateSeason) : "") +
      (simTotal === null ? " — live IST" : " — simulated preview");
    $("#clock-next").textContent =
      titleCase(next.name) + " in " + next.inMinutes + " min" +
      " (at " + pad2(Math.floor(next.at / 60)) + ":" +
      pad2(next.at % 60) + " IST)";
    $("#clock-badge").textContent = simTotal === null ? "Live" : "Simulated";
    $("#clock-badge").className =
      "badge " + (simTotal === null ? "badge-real" : "badge-simulated");
    $("#clock-sim-note").hidden = simTotal === null;
    renderSkyStrip(total);
  }

  function minuteTick() {
    /* Re-fetch state.json every minute; reload the panel only when
       the generated hour/minute actually changed. */
    tickClock();
    updateGeneratedAgo();
    fetch(fresh(REAL_STATE), { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) throw new Error("state.json: HTTP " + response.status);
        return response.json();
      })
      .then(function (state) {
        if (state.generated_at_utc) {
          lastGeneratedAt = new Date(state.generated_at_utc);
          updateGeneratedAgo();
        }
        if (state.metrics) {
          var hour = state.metrics.hour_ist;
          var minute = state.metrics.minute_ist;
          if (hour !== lastStateHour || minute !== lastStateMinute) {
            lastStateHour = hour;
            lastStateMinute = minute;
            var img = $("#real-img");
            img.src = fresh(REAL_SVG);
          }
          if (state.season) lastStateSeason = state.season;
        }
      })
      .catch(function () { /* keep the old panel; next minute retries */ });
  }

  /* "Generated X min ago", from state.json's generated_at_utc stamp.
     The panel is a snapshot refreshed every 15 minutes — this line is
     the honest freshness readout, updated every minute. A state with
     no stamp says so instead of pretending to be fresh. */
  function updateGeneratedAgo() {
    var el = $("#generated-ago");
    if (!el) return;
    if (!lastGeneratedAt || isNaN(lastGeneratedAt.getTime())) {
      el.textContent =
        "Generated at: unknown — this state.json carries no generation timestamp.";
      el.hidden = false;
      return;
    }
    var ageMin = Math.max(0, Math.round((Date.now() - lastGeneratedAt.getTime()) / 60000));
    var ageText = ageMin < 1
      ? "less than a minute ago"
      : ageMin === 1 ? "1 minute ago" : ageMin + " minutes ago";
    el.textContent =
      "Panel generated " + ageText +
      " (refreshed every 15 minutes; a watchdog re-triggers the refresh if it gets older than 45 minutes).";
    el.hidden = false;
  }

  /* Legend: what each creature stands for, straight from state.json's
     legend dict, plus the live language mix with GitHub colour swatches. */
  var LEGEND_ORDER = ["whale", "koi", "turtles", "eels", "plants", "clock"];
  var LEGEND_TITLES = {
    whale: "Whale", koi: "Koi", turtles: "Turtles",
    eels: "Eels", plants: "Seaweed", clock: "Clock"
  };

  function showLegend(state) {
    var card = $("#legend-card");
    var list = $("#legend-list");
    if (!card || !list || !state || typeof state.legend !== "object") return;
    list.textContent = "";
    LEGEND_ORDER.forEach(function (key) {
      var text = state.legend[key];
      if (typeof text !== "string" || !text) return;
      var li = document.createElement("li");
      var strong = document.createElement("strong");
      strong.textContent = (LEGEND_TITLES[key] || key) + ": ";
      li.appendChild(strong);
      li.appendChild(document.createTextNode(text));
      list.appendChild(li);
    });
    if (list.children.length === 0) return;
    var mix = $("#language-mix");
    if (mix && Array.isArray(state.language_mix)) {
      mix.textContent = "";
      state.language_mix.forEach(function (entry) {
        if (!entry || typeof entry.language !== "string") return;
        var chip = document.createElement("span");
        chip.className = "lang-chip";
        var swatch = document.createElement("span");
        swatch.className = "lang-swatch";
        swatch.style.backgroundColor = entry.color || "#888888";
        chip.appendChild(swatch);
        chip.appendChild(document.createTextNode(
          entry.language + " " +
          Math.round(Number(entry.share || 0) * 1000) / 10 + "%"
        ));
        mix.appendChild(chip);
      });
    }
    card.hidden = false;
  }

  function wireLiveClock() {
    document.querySelectorAll("[data-sim-time]").forEach(function (button) {
      button.addEventListener("click", function () {
        var value = button.dataset.simTime;
        simTotal = value === "" ? null : parseInt(value, 10);
        document.querySelectorAll("[data-sim-time]").forEach(function (b) {
          b.setAttribute(
            "aria-pressed", b === button ? "true" : "false"
          );
        });
        tickClock();
      });
    });
    tickClock();
    setInterval(function () { tickClock(); }, 1000);
    setInterval(minuteTick, 60000);
  }

  function showRealState(state) {
    if (state.metrics) {
      lastStateHour = state.metrics.hour_ist;
      lastStateMinute = state.metrics.minute_ist;
    }
    if (state.season) lastStateSeason = state.season;
    if (state.generated_at_utc) {
      lastGeneratedAt = new Date(state.generated_at_utc);
    }
    updateGeneratedAgo();
    showLegend(state);
    $("#readout-loading").hidden = true;
    var readout = $("#readout");
    if (fillReadout(readout, state, STATE_FIELDS) > 0) {
      readout.hidden = false;
    }
    /* The seasons preview defaults to the real panel's season until
       the visitor picks something else. */
    maybeDefaultSeason(state);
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

  /* Seasons & festivals preview. The visitor picks a season (five
     buttons) and optionally a festival (one <select>); the preview
     image is the generated SVG for that choice, or an honest "preview
     not generated yet" error when the file is missing. A festival
     always wins over the season choice while it is selected. */
  var seasonsUserPicked = false;
  var lastSeason = "winter";
  var seasonsCurrent = { kind: "season", key: "winter", src: "", alt: "" };

  function festivalById(id) {
    for (var i = 0; i < FESTIVALS.length; i++) {
      if (FESTIVALS[i].id === id) return FESTIVALS[i];
    }
    return null;
  }

  function showSeasonPreview() {
    var img = $("#seasons-img");
    var loading = $("#seasons-loading");
    var error = $("#seasons-error");
    var enlarge = $("#seasons-enlarge");
    var caption = $("#seasons-caption");
    var current = seasonsCurrent;

    img.hidden = true;
    error.hidden = true;
    loading.hidden = false;
    enlarge.disabled = true;

    loadImage(current.src).then(
      function () {
        img.src = current.src;
        img.alt = current.alt;
        img.hidden = false;
        loading.hidden = true;
        enlarge.disabled = false;
        enlarge.textContent = "View larger";
      },
      function () {
        loading.hidden = true;
        error.hidden = false;
        $("#seasons-error-text").textContent =
          "Preview not generated yet: " + current.src + " is missing. " +
          "Generate it with python -m living generate --preset busy " +
          "--date … (see README) and reload.";
        caption.textContent =
          "Simulated preview — this one has not been generated yet.";
        enlarge.disabled = true;
        enlarge.textContent = "Preview unavailable";
      }
    );
  }

  function pickSeason(season) {
    lastSeason = season;
    var select = $("#festival-select");
    select.value = "";
    seasonsCurrent = {
      kind: "season",
      key: season,
      src: "../assets/seasons/" + season + ".svg",
      alt: "Simulated preview of a busy week in " + season + "."
    };
    document.querySelectorAll("[data-season]").forEach(function (button) {
      button.setAttribute(
        "aria-pressed", button.dataset.season === season ? "true" : "false"
      );
    });
    $("#seasons-caption").textContent =
      "Simulated preview — one busy week, " + season + " tint.";
    showSeasonPreview();
  }

  function pickFestival(id) {
    var festival = festivalById(id);
    if (!festival) {
      pickSeason(lastSeason);
      return;
    }
    seasonsCurrent = {
      kind: "festival",
      key: festival.name,
      src: "../assets/festivals/" + festival.id + ".svg",
      alt: "Simulated preview of a busy week at " + festival.name + "."
    };
    document.querySelectorAll("[data-season]").forEach(function (button) {
      button.setAttribute("aria-pressed", "false");
    });
    $("#seasons-caption").textContent =
      "Simulated preview — one busy week at " + festival.name +
      " (" + festival.region + ", " + festival.dates[0] + ").";
    showSeasonPreview();
  }

  function maybeDefaultSeason(state) {
    /* Called when state.json arrives: adopt its season as the default
       preview, but only if the visitor has not picked anything yet. */
    if (seasonsUserPicked) return;
    if (state && SEASONS.indexOf(state.season) !== -1) {
      pickSeason(state.season);
    }
  }

  function loadSeasonsFestivals() {
    var select = $("#festival-select");
    FESTIVALS.forEach(function (festival) {
      var option = document.createElement("option");
      option.value = festival.id;
      option.textContent =
        festival.name + " — " + festival.region + " (" + festival.dates[0] + ")";
      select.appendChild(option);
    });
    document.querySelectorAll("[data-season]").forEach(function (button) {
      button.addEventListener("click", function () {
        seasonsUserPicked = true;
        pickSeason(button.dataset.season);
      });
    });
    select.addEventListener("change", function () {
      seasonsUserPicked = true;
      if (select.value) {
        pickFestival(select.value);
      } else {
        pickSeason(lastSeason);
      }
    });
    /* One enlarge listener for the section: it reads the current
       preview, so switching season/festival never stacks handlers. */
    $("#seasons-enlarge").addEventListener("click", function () {
      openLightbox(seasonsCurrent.key, seasonsCurrent.src, seasonsCurrent.alt);
    });
    /* Winter first: the real panel's season replaces it once
       state.json loads (maybeDefaultSeason), if it is a known season. */
    pickSeason("winter");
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
  loadSeasonsFestivals();
  wireLightbox();
  wireLiveClock();
})();
