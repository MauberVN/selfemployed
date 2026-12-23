/*
  Calendar of deadlines: a month grid with equal cells and, beside it, the list of the orders of
  the chosen day (a cell shows only as many as fit). Without FullCalendar the page keeps its link
  to the list of orders by deadline. Texts come from the server (json_script "calendar-config"),
  colours from CSS classes.
*/
(function () {
  "use strict";

  var host = document.getElementById("calendar");
  var configNode = document.getElementById("calendar-config");
  if (!host || !configNode || typeof FullCalendar === "undefined") return;

  var config = JSON.parse(configNode.textContent);
  var labels = config.labels;
  var SVG_NS = "http://www.w3.org/2000/svg";
  var ICONS = { overdue: "exclamation-triangle-fill", soon: "clock-fill" };

  var fallback = document.getElementById("calendar-fallback");
  var errorBox = document.getElementById("calendar-error");
  var retry = document.getElementById("calendar-retry");
  var dayTitle = document.getElementById("day-title");
  var dayList = document.getElementById("day-list");
  var selected = null;  // "yyyy-mm-dd"
  var loadFailed = false;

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

  function key(date) { return date.toISOString().slice(0, 10); }

  function icon(name) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "bi");
    svg.setAttribute("aria-hidden", "true");
    var use = document.createElementNS(SVG_NS, "use");
    use.setAttribute("href", config.spriteUrl + "#" + name);
    svg.appendChild(use);
    return svg;
  }

  function node(tag, className, value) {
    var element = document.createElement(tag);
    element.className = className;
    element.textContent = value || "";
    return element;
  }

  // Names come from the database: only textContent is used.
  function eventContent(arg) {
    var props = arg.event.extendedProps;
    var wrap = node("span", "cal-ev");
    if (arg.timeText) wrap.appendChild(node("span", "cal-ev-time", arg.timeText));
    wrap.appendChild(node("span", "cal-ev-name", arg.event.title));
    wrap.appendChild(node("span", "visually-hidden", ", " + props.stateLabel));
    return { domNodes: [wrap] };
  }

  function renderDay() {
    var date = new Date(selected + "T00:00:00Z");
    var title = new Intl.DateTimeFormat(config.locale, {
      day: "numeric", month: "long", year: "numeric", timeZone: "UTC"
    }).format(date);
    dayTitle.textContent = title;
    dayList.textContent = "";
    calendar.getEvents()
      .filter(function (event) { return key(event.start) === selected; })
      .sort(function (a, b) { return a.start - b.start; })
      .forEach(function (event) {
        var props = event.extendedProps;
        var item = node("li", "day-item");
        var link = node("a", "row-title", props.order + " " + event.title);
        link.href = event.url;
        var state = node("span", "status status-" + (props.state === "ontime" ? "accepted" : props.state));
        if (ICONS[props.state]) state.appendChild(icon(ICONS[props.state]));
        state.appendChild(document.createTextNode(props.stateLabel));
        if (!event.allDay) item.appendChild(node("span", "day-time", event.start.toISOString().slice(11, 16)));
        item.appendChild(link);
        item.appendChild(state);
        dayList.appendChild(item);
      });
    // never claim "no orders" when nothing loaded
    if (!dayList.children.length && !loadFailed) dayList.appendChild(node("li", "text-muted-se", labels.noEvents));
  }

  function mark() {
    host.querySelectorAll(".fc-daygrid-day").forEach(function (cell) {
      var on = cell.dataset.date === selected;
      cell.classList.toggle("is-selected", on);
      cell.setAttribute("aria-selected", on ? "true" : "false");
    });
  }

  function select(day) {
    selected = day;
    mark();
    renderDay();
  }

  var calendar = new FullCalendar.Calendar(host, {
    locale: config.locale || "ru",
    firstDay: 1,
    timeZone: "UTC",
    now: appNow,
    initialView: "dayGridMonth",
    headerToolbar: { left: "title", center: "", right: "prev,today,next" },
    buttonText: { today: "" },
    buttonHints: { prev: labels.prev, next: labels.next, today: labels.today },
    height: "auto",       // cells of one fixed height (app.css)
    fixedWeekCount: false, // as many weeks as the month needs
    dayMaxEvents: 3,      // the rest is counted; the list beside shows all
    moreLinkText: function (count) { return labels.more.replace("%d", String(count)); },
    moreLinkClick: function (info) { select(key(info.date)); return "none"; },
    eventDisplay: "block",
    eventTimeFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
    events: {
      url: config.eventsUrl,
      success: function () { loadFailed = false; errorBox.hidden = true; },
      failure: function () { loadFailed = true; errorBox.hidden = false; if (selected) renderDay(); }
    },
    eventContent: eventContent,
    eventDidMount: function (info) {
      info.el.setAttribute("title", info.event.extendedProps.tooltip);
      info.el.setAttribute("aria-label", info.event.extendedProps.tooltip);
    },
    dateClick: function (info) { select(info.dateStr.slice(0, 10)); },
    dayCellDidMount: function (info) {
      info.el.tabIndex = 0;
      info.el.addEventListener("keydown", function (event) {
        if (event.target === info.el && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault();
          select(info.el.dataset.date);
        }
      });
    },
    eventsSet: function () { if (selected) renderDay(); },
    datesSet: function (info) {
      // another month: today if it is in it, else its first day
      var today = key(appNow());
      var first = key(info.view.currentStart);
      var day = today.slice(0, 7) === first.slice(0, 7) ? today : first;
      setTimeout(function () {
        var heading = host.querySelector(".fc-toolbar-title");
        if (heading) {
          var month = new Intl.DateTimeFormat(config.locale, { month: "long", timeZone: "UTC" })
            .format(info.view.currentStart);
          heading.textContent = month.charAt(0).toUpperCase() + month.slice(1) + " " +
            info.view.currentStart.getUTCFullYear();
        }
        select(day);
        var button = host.querySelector(".fc-today-button");
        if (button) button.setAttribute("aria-label", labels.today);
      }, 0);
    }
  });

  calendar.render();
  if (fallback) fallback.hidden = true;
  retry.addEventListener("click", function () { calendar.refetchEvents(); });
})();
