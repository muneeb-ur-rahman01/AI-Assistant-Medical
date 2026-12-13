// Dashboard shell: loads the signed-in user, builds role-specific navigation and routes (#/path).
// The server enforces every permission; the UI only hides what a role cannot use.
import { currentUser, signOut } from "../api.js";
import { el, icon, initials, toast } from "../ui.js";
import { accountView } from "./common.js";
import { shell, setTitle } from "./shell.js";
import * as patient from "./patient.js";
import * as clinic from "./clinic.js";
import * as platform from "./platform.js";

const view = document.getElementById("view");
const ctx = { me: null, nav: [], routes: [] };

function roleModule(role) {
  if (role === "patient") return patient;
  if (role === "clinician" || role === "clinic_admin") return clinic;
  return platform;
}

function renderNav() {
  const nav = document.getElementById("sideNav");
  nav.replaceChildren();
  const path = (location.hash.slice(1) || "/").split("?")[0];
  for (const item of ctx.nav) {
    if (item.group) { nav.append(el("div", { class: "group" }, item.group)); continue; }
    const active = item.href === "#/" ? path === "/" : path.startsWith(item.href.slice(1));
    const a = el("a", { href: item.href, class: active ? "active" : "", "aria-current": active ? "page" : null },
      icon(item.icon), el("span", {}, item.label), item.count ? el("span", { class: "count" }, String(item.count)) : null);
    nav.append(a);
  }
}

function match(path) {
  const parts = path.split("/").filter(Boolean);
  for (const r of ctx.routes) {
    const rp = r.path.split("/").filter(Boolean);
    if (rp.length !== parts.length) continue;
    const params = {};
    if (rp.every((seg, i) => (seg.startsWith(":") ? ((params[seg.slice(1)] = decodeURIComponent(parts[i])), true) : seg === parts[i]))) {
      return { route: r, params };
    }
  }
  return null;
}

async function route() {
  if (shell.cleanup) { const fn = shell.cleanup; shell.cleanup = null; try { await fn(); } catch { /* ignore */ } }
  document.getElementById("sidebar").classList.remove("open");
  let path = (location.hash.slice(1) || "/").split("?")[0];
  if (ctx.me.must_change_password && path !== "/account") { location.hash = "#/account"; return; }
  const m = match(path);
  renderNav();
  view.replaceChildren(el("div", { class: "loading" }, "Loading…"));
  if (!m) { setTitle("Not found"); view.replaceChildren(el("div", { class: "card card-body" }, "This page does not exist or you do not have access to it.")); return; }
  try {
    const node = await m.route.render(m.params, ctx);
    if (node) view.replaceChildren(node);
    view.focus({ preventScroll: true });
  } catch (e) {
    setTitle(e.status === 404 ? "Not found" : "Something went wrong");
    view.replaceChildren(el("div", { class: "alert alert-error" }, e.message),
      el("a", { class: "btn", href: "#/" }, "Back to overview"));
  }
}

async function boot() {
  const me = await currentUser().catch(() => null);
  if (!me) { location.replace(`/login?next=${encodeURIComponent("/app" + location.hash)}`); return; }
  ctx.me = me;
  document.getElementById("userName").textContent = me.full_name;
  document.getElementById("userRole").textContent = me.clinic ? `${me.role_label} · ${me.clinic.name}` : me.role_label;
  document.getElementById("avatar").textContent = initials(me.full_name);
  document.getElementById("roleLabel").textContent = `${me.role_label} workspace`;
  if (me.clinic) {
    const side = document.getElementById("sideClinic");
    side.replaceChildren(el("strong", {}, me.clinic.name),
      me.clinic.status === "approved" ? el("span", { class: "badge badge-ok" }, "Verified clinic")
        : el("span", { class: "badge badge-warn" }, me.clinic.status === "pending" ? "Pending approval" : `Clinic ${me.clinic.status}`));
    side.classList.remove("hidden");
  }

  shell.navRefresh = renderNav;
  const mod = roleModule(me.role);
  const conf = await mod.setup(ctx);
  ctx.nav = me.must_change_password ? [] : conf.nav;
  ctx.routes = [...conf.routes, { path: "/account", render: () => accountView(ctx) }];

  // user menu
  const chip = document.getElementById("userChip");
  const menu = document.getElementById("userMenu");
  chip.onclick = () => { const open = menu.classList.toggle("hidden") === false; chip.setAttribute("aria-expanded", String(open)); };
  document.addEventListener("click", (e) => { if (!chip.contains(e.target) && !menu.contains(e.target)) menu.classList.add("hidden"); });
  menu.addEventListener("click", () => menu.classList.add("hidden"));
  document.getElementById("signOutBtn").onclick = signOut;
  const sideToggle = document.getElementById("sideToggle");
  sideToggle.onclick = () => sideToggle.setAttribute("aria-expanded",
    String(document.getElementById("sidebar").classList.toggle("open")));

  window.addEventListener("hashchange", route);
  if (me.must_change_password) toast("Please set a new password to continue.");
  route();
}

boot();
