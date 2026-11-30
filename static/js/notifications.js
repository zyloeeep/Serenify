/*
 * Notification bell: dropdown, mark-as-read and 30-second polling.
 *
 * Polling rules (Phase 4.5):
 *  - every 30 seconds, using setTimeout so requests can never overlap;
 *  - paused while the tab is hidden, resumed with an immediate poll;
 *  - only new items are requested (after_id cursor), duplicates are ignored;
 *  - network errors back off and never break the page;
 *  - a 401 (logged out) stops polling for good.
    * All text from the server is inserted with textContent, never as HTML.
 */
(() => {
  "use strict";

  const root = document.getElementById("notification-bell");
  if (!root) return;

  const el = {
    toggle: root.querySelector("#notification-toggle"),
    panel: root.querySelector("#notification-panel"),
    badge: root.querySelector("#notification-badge"),
    live: root.querySelector("#notification-live"),
    list: root.querySelector("#notification-list"),
    empty: root.querySelector("#notification-empty"),
    loading: root.querySelector("#notification-loading"),
    status: root.querySelector("#notification-status"),
    markAll: root.querySelector("#notification-mark-all"),
  };
  if (Object.values(el).some((node) => !node)) return;

  const csrfInput = root.querySelector("[name=csrfmiddlewaretoken]");
  const csrfToken = csrfInput ? csrfInput.value : "";
  const urls = {
    poll: root.dataset.pollUrl,
    readAll: root.dataset.readAllUrl,
    readTemplate: root.dataset.readUrlTemplate,
  };

  const POLL_INTERVAL_MS = 30000;
  const MAX_BACKOFF_MS = 5 * 60 * 1000;
  const SHOWN_ITEMS = 10;
  const KEPT_ITEMS = 50;

  const items = new Map(); // id -> notification (the Map prevents duplicates)
  let latestId = 0;
  let unread = 0;
  let hasLoaded = false;
  let failures = 0;
  let inFlight = false;
  let stopped = false;
  let timer = null;
  let controller = null;
  const cleanups = [];

  function listen(target, type, handler) {
    target.addEventListener(type, handler);
    cleanups.push(() => target.removeEventListener(type, handler));
  }

  // ---------------------------------------------------------------- helpers
  function readUrl(id) {
    return urls.readTemplate.replace("/0/", `/${id}/`);
  }

  function post(url, extra) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrfToken, Accept: "application/json" },
      ...extra,
    });
  }

  function formatTime(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  }

  function announce(text) {
    el.live.textContent = text;
  }

  // -------------------------------------------------------------- rendering
  function renderBadge() {
    el.toggle.setAttribute(
      "aria-label",
      unread > 0 ? `Notifications, ${unread} unread` : "Notifications"
    );
    if (unread > 0) {
      el.badge.textContent = unread > 99 ? "99+" : String(unread);
      el.badge.classList.remove("hidden");
    } else {
      el.badge.textContent = "";
      el.badge.classList.add("hidden");
    }
    el.markAll.disabled = unread === 0;
  }

  function showStatus(text, isError) {
    el.status.textContent = text;
    el.status.classList.toggle("hidden", !text);
    el.status.classList.toggle("bg-red-50", Boolean(isError));
    el.status.classList.toggle("text-red-700", Boolean(isError));
  }

  function buildRow(n) {
    const li = document.createElement("li");
    li.className = "flex items-start gap-2 px-4 py-3" + (n.is_read ? "" : " bg-[#f3f4fb]");

    const link = document.createElement("a");
    if (typeof n.open_url === "string" && n.open_url.startsWith("/")) {
      link.href = n.open_url;
    }
    link.dataset.id = String(n.id);
    link.className =
      "min-w-0 flex-1 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-[#1f1f5c]";

    const title = document.createElement("p");
    title.className = "text-sm text-[#1f1f5c] " + (n.is_read ? "font-medium" : "font-semibold");
    if (!n.is_read) {
      const hidden = document.createElement("span");
      hidden.className = "sr-only";
      hidden.textContent = "Unread: ";
      const dot = document.createElement("span");
      dot.className = "mr-2 inline-block h-2 w-2 rounded-full bg-[#1f1f5c]";
      dot.setAttribute("aria-hidden", "true");
      title.append(hidden, dot);
    }
    title.append(document.createTextNode(n.title));

    const message = document.createElement("p");
    message.className = "mt-0.5 break-words text-sm text-gray-700";
    message.textContent = n.message;

    const time = document.createElement("time");
    time.className = "mt-1 block text-xs text-gray-500";
    time.dateTime = n.created_at;
    time.textContent = formatTime(n.created_at);

    link.append(title, message, time);
    li.append(link);

    if (!n.is_read) {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.markRead = "true";
      button.dataset.id = String(n.id);
      button.className =
        "shrink-0 rounded px-2 py-1 text-xs font-semibold text-[#1f1f5c] hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-[#1f1f5c]";
      button.textContent = "Mark read";
      li.append(button);
    }
    return li;
  }

  function renderList() {
    const shown = Array.from(items.values())
      .sort((a, b) => b.id - a.id)
      .slice(0, SHOWN_ITEMS);
    el.loading.classList.toggle("hidden", hasLoaded || failures > 0);
    el.empty.classList.toggle("hidden", !hasLoaded || shown.length > 0);
    el.list.replaceChildren(...shown.map(buildRow));
  }

  function render() {
    renderBadge();
    renderList();
  }

  // ---------------------------------------------------------------- polling
  function apply(data) {
    for (const n of data.notifications || []) {
      if (!items.has(n.id)) items.set(n.id, n);
    }
    while (items.size > KEPT_ITEMS) {
      items.delete(Math.min(...items.keys()));
    }
    if (typeof data.latest_id === "number" && data.latest_id > latestId) {
      latestId = data.latest_id;
    }

    const previous = unread;
    unread = Number(data.unread_count) || 0;
    const firstLoad = !hasLoaded;
    hasLoaded = true;
    failures = 0;

    showStatus("", false);
    render();
    if (!firstLoad && el.panel.hidden && unread > previous) {
      announce(`You have ${unread} unread notification${unread === 1 ? "" : "s"}.`);
    }
  }

  function schedule() {
    clearTimeout(timer);
    timer = null;
    if (stopped || document.hidden) return;
    const delay = failures
      ? Math.min(POLL_INTERVAL_MS * 2 ** failures, MAX_BACKOFF_MS)
      : POLL_INTERVAL_MS;
    timer = setTimeout(poll, delay);
  }

  async function poll() {
    if (inFlight || stopped) return;
    inFlight = true;
    controller = new AbortController();
    try {
      const response = await fetch(`${urls.poll}?after_id=${latestId}`, {
        credentials: "same-origin",
        cache: "no-store",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      if (response.status === 401) {
        stop("Your session has ended. Please log in again.");
        return;
      }
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      apply(await response.json());
    } catch (error) {
      if (error && error.name === "AbortError") return;
      failures += 1;
      showStatus("Could not load notifications. Retrying…", true);
      renderList();
    } finally {
      inFlight = false;
      controller = null;
      schedule();
    }
  }

  function pause() {
    clearTimeout(timer);
    timer = null;
    if (controller) controller.abort();
  }

  function resume() {
    if (stopped || document.hidden) return;
    clearTimeout(timer);
    timer = null;
    poll();
  }

  function stop(message) {
    stopped = true;
    pause();
    cleanups.splice(0).forEach((undo) => undo());
    if (message) showStatus(message, true);
    el.markAll.disabled = true;
  }

  // ------------------------------------------------------------ interaction
  function setOpen(open) {
    el.panel.hidden = !open;
    el.toggle.setAttribute("aria-expanded", String(open));
  }

  async function markRead(id, button) {
    button.disabled = true;
    try {
      const response = await post(readUrl(id));
      if (response.status === 401) return stop("Your session has ended. Please log in again.");
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      const item = items.get(id);
      if (item) item.is_read = true;
      unread = Number(data.unread_count) || 0;
      showStatus("", false);
      render();
    } catch (error) {
      button.disabled = false;
      showStatus("Could not mark it as read. Please try again.", true);
    }
  }

  function markOpenedAsRead(id) {
    const item = items.get(id);
    if (!item || item.is_read) return;
    item.is_read = true;
    unread = Math.max(0, unread - 1);
    renderBadge();
    // keepalive lets the request finish while the browser navigates away.
    post(readUrl(id), { keepalive: true }).catch(() => {});
  }

  async function markAllRead() {
    el.markAll.disabled = true;
    try {
      const response = await post(urls.readAll);
      if (response.status === 401) return stop("Your session has ended. Please log in again.");
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      items.forEach((item) => {
        item.is_read = true;
      });
      unread = Number(data.unread_count) || 0;
      showStatus("", false);
      render();
    } catch (error) {
      renderBadge();
      showStatus("Could not mark all as read. Please try again.", true);
    }
  }

  listen(el.toggle, "click", () => setOpen(el.panel.hidden));
  listen(el.list, "click", (event) => {
    const link = event.target.closest("a[data-id]");
    if (link) {
      markOpenedAsRead(Number(link.dataset.id));
      return;
    }
    const button = event.target.closest("button[data-mark-read]");
    if (button) markRead(Number(button.dataset.id), button);
  });
  listen(el.markAll, "click", markAllRead);
  listen(document, "click", (event) => {
    if (!el.panel.hidden && !root.contains(event.target)) setOpen(false);
  });
  listen(document, "keydown", (event) => {
    if (event.key === "Escape" && !el.panel.hidden) {
      setOpen(false);
      el.toggle.focus();
    }
  });
  listen(document, "visibilitychange", () => {
    if (document.hidden) {
      clearTimeout(timer);
      timer = null;
    } else if (!inFlight) {
      resume();
    }
  });
  listen(window, "online", resume);
  listen(window, "pagehide", pause);
  listen(window, "pageshow", (event) => {
    if (event.persisted) resume();
  });

  render();
  poll();
})();
