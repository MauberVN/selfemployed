/*
  Calendar of deadlines (step 4). Progressive enhancement: the page always has a link to the
  list of orders by deadline; this script draws the calendar when FullCalendar is available.
  Texts come from the server (json_script "calendar-config"), colours from CSS classes
  (static/css/app.css); the script has no colours of its own and no motion.
*/
(function () {
  "use strict";

  var host = document.getElementById("calendar");
  var configNode = document.getElementById("calendar-config");
  if (!host || !configNode || typeof FullCalendar === "undefined") {
    return;
  }

  var config = JSON.parse(configNode.textContent);
  var labels = config.labels;
  var SVG_NS = "http://www.w3.org/2000/svg";

  var fallback = document.getElementById("calendar-fallback");
  var errorBox = document.getElementById("calendar-error");
  var retry = document.getElementById("calendar-retry");
  var summary = document.getElementById("calendar-summary");

  var narrowQuery = window.matchMedia("(max-width: 767.98px)");
  var ICONS = { overdue: "exclamation-triangle-fill", soon: "clock-fill" };

  // The calendar works in "UTC" so that it converts nothing: the server sends wall-clock times
  // of the application time zone. "Now" must be the wall-clock time of that zone as well.
  function appNow() {
    var parts = {};
    try {
      new Intl.DateTimeFormat("en-CA", {
        timeZone: config.timeZone, hourCycle: "h23",
        year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).formatToParts(new Date()).forEach(function (part) { parts[part.type] = Number(part.value); });
      return new Date(Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second));
    } catch (error) {
      return new Date(Date.now() - new Date().getTimezoneOffset() * 60000);
    }
  }

  // The week opens near the current hour, not at midnight.
  function scrollTime() {
    return String(Math.max(appNow().getUTCHours() - 1, 0)).padStart(2, "0") + ":00:00";
  }

  var loadFailed = false;

  function fill(template, count) {
    return template.replace("%(count)s", String(count));
  }

  function icon(name) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "bi");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var use = document.createElementNS(SVG_NS, "use");
    use.setAttribute("href", config.spriteUrl + "#" + name);
    svg.appendChild(use);
    return svg;
  }

  function text(tag, className, value) {
    var node = document.createElement(tag);
    node.className = className;
    node.textContent = value;
    return node;
  }

  // Content of one event. Names come from the database: only textContent is used here.
  function eventContent(arg) {
    var props = arg.event.extendedProps;
    var wrap = document.createElement("span");
    var inList = arg.view.type.indexOf("list") === 0;

    if (inList) {
      wrap.appendChild(text("span", "fw-semibold", props.order));
      wrap.appendChild(document.createTextNode(" " + arg.event.title));
      wrap.appendChild(document.createTextNode(" "));
      var pill = text("span", "status status-" + (props.state === "ontime" ? "accepted" : props.state), "");
      if (ICONS[props.state]) {
        pill.appendChild(icon(ICONS[props.state]));
      }
      pill.appendChild(document.createTextNode(props.stateLabel));
      wrap.appendChild(pill);
      return { domNodes: [wrap] };
    }

    wrap.className = "cal-ev";
    if (ICONS[props.state]) {
      wrap.appendChild(icon(ICONS[props.state]));
    }
    if (arg.timeText) {
      wrap.appendChild(text("span", "cal-ev-time", arg.timeText));
    }
    wrap.appendChild(text("span", "cal-ev-name", arg.event.title));
    // the state in words for screen readers (a tooltip does not reach them)
    wrap.appendChild(text("span", "visually-hidden", ", " + props.stateLabel));
    return { domNodes: [wrap] };
  }

  // Counts for the period on screen (not for the grey days of neighbouring months).
  function updateSummary() {
    var view = calendar.view;
    var total = 0;
    var overdue = 0;
    var soon = 0;
    calendar.getEvents().forEach(function (event) {
      if (event.start >= view.currentStart && event.start < view.currentEnd) {
        total += 1;
        if (event.extendedProps.state === "overdue") { overdue += 1; }
        if (event.extendedProps.state === "soon") { soon += 1; }
      }
    });

    var message;
    summary.textContent = "";
    if (loadFailed) {
      return;  // the alert says what went wrong; never claim "no orders" when nothing loaded
    }
    if (total === 0) {
      summary.appendChild(document.createTextNode(labels.noEvents + " "));
      var link = document.createElement("a");
      link.href = config.newOrderUrl;
      link.textContent = labels.newOrder;
      summary.appendChild(link);
      return;
    }
    message = fill(labels.total, total);
    if (overdue) { message += ", " + fill(labels.overdue, overdue); }
    if (soon) { message += ", " + fill(labels.soon, soon); }
    summary.textContent = message + ".";
  }

  var calendar = new FullCalendar.Calendar(host, {
    locale: config.locale || "ru",
    firstDay: 1,
    timeZone: "UTC",
    now: appNow,
    initialView: narrowQuery.matches ? "listMonth" : "dayGridMonth",
    headerToolbar: {
      left: "prev,next today",
      center: "title",
      right: "dayGridMonth,timeGridWeek,listMonth"
    },
    buttonText: {
      today: labels.today,
      month: labels.month,
      week: labels.week,
      list: labels.list
    },
    buttonHints: { prev: labels.prev, next: labels.next, today: labels.currentPeriod },
    moreLinkHint: labels.moreHint,
    moreLinkText: function (count) { return labels.more.replace("%d", String(count)); },
    allDayText: labels.allDay,
    noEventsText: labels.noEvents,
    height: "auto",
    dayMaxEvents: true,
    eventDisplay: "block",
    nowIndicator: true,
    slotMinTime: "00:00:00",
    slotMaxTime: "24:00:00",
    slotDuration: "00:30:00",
    scrollTime: scrollTime(),
    defaultTimedEventDuration: "00:30:00",
    displayEventEnd: false,
    eventTimeFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
    slotLabelFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
    events: {
      url: config.eventsUrl,
      success: function () { loadFailed = false; errorBox.hidden = true; },
      failure: function () { loadFailed = true; errorBox.hidden = false; updateSummary(); }
    },
    eventContent: eventContent,
    eventDidMount: function (info) {
      var tooltip = info.event.extendedProps.tooltip;
      info.el.setAttribute("title", tooltip);
      if (info.view.type.indexOf("list") !== 0) {
        info.el.setAttribute("aria-label", tooltip);
      }
    },
    viewDidMount: function (info) {
      // height is a calendar option, not a view option: 24 hours scroll inside a fixed height
      var week = info.view.type === "timeGridWeek";
      calendar.setOption("height", week ? "70vh" : "auto");
      if (week) {
        window.requestAnimationFrame(function () { calendar.scrollToTime(scrollTime()); });
      }
    },
    eventsSet: updateSummary,
    datesSet: updateSummary
  });

  calendar.render();
  if (fallback) { fallback.hidden = true; }

  retry.addEventListener("click", function () {
    calendar.refetchEvents();
  });

  // A narrow screen has no room for a grid: switch to the list once.
  narrowQuery.addEventListener("change", function (event) {
    if (event.matches && calendar.view.type === "dayGridMonth") {
      calendar.changeView("listMonth");
    }
  });
})();
