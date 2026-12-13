// Shell state shared by the dashboard views (kept separate from main.js to avoid circular imports).
export const shell = { cleanup: null, navRefresh: null };

export function setTitle(title, crumbs = "") {
  document.getElementById("pageTitle").textContent = title;
  document.getElementById("crumbs").textContent = crumbs;
  document.title = `${title} — MediVoice`;
}

/** Views may register a cleanup (e.g. stop the microphone) that runs before the next route. */
export function onLeave(fn) { shell.cleanup = fn; }

export function refreshNav() { if (shell.navRefresh) shell.navRefresh(); }
