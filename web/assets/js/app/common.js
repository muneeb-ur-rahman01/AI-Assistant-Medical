// Views shared by every role: account & security.
import { api, signOut } from "../api.js";
import { el, formField, toast, LANG_LABEL } from "../ui.js";
import { setTitle } from "./shell.js";

export function accountView(ctx) {
  const me = ctx.me;
  setTitle("Account & security", "Your profile and password");
  const notice = el("div", { class: "alert hidden" });
  const cur = el("input", { class: "input", type: "password", autocomplete: "current-password", required: true });
  const pw1 = el("input", { class: "input", type: "password", autocomplete: "new-password", required: true });
  const pw2 = el("input", { class: "input", type: "password", autocomplete: "new-password", required: true });
  const btn = el("button", { class: "btn btn-primary", type: "submit" }, "Update password");
  const form = el("form", {}, notice, formField("Current password", cur),
    el("div", { class: "grid-2" }, formField("New password", pw1, "At least 10 characters, with letters and numbers."),
      formField("Confirm new password", pw2)), btn);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const show = (k, t) => { notice.className = `alert alert-${k}`; notice.textContent = t; };
    if (pw1.value !== pw2.value) return show("error", "The new passwords do not match.");
    btn.disabled = true;
    try {
      await api("/auth/change-password", { method: "POST", json: { current_password: cur.value, new_password: pw1.value } });
      form.reset();
      if (me.must_change_password) { toast("Password updated.", "ok"); location.href = "/app"; return; }
      show("ok", "Password updated. Other devices have been signed out.");
    } catch (ex) { show("error", ex.message); } finally { btn.disabled = false; }
  });

  return el("div", {},
    me.must_change_password ? el("div", { class: "alert alert-warn" },
      "For your security, you must set a new password before using MediVoice. Your account was created with a temporary password.") : null,
    el("div", { class: "cols-even" },
      el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "Profile")),
        el("div", { class: "card-body" }, el("dl", { class: "dl" },
          el("dt", {}, "Name"), el("dd", {}, me.full_name),
          el("dt", {}, "Email"), el("dd", {}, me.email),
          el("dt", {}, "Role"), el("dd", {}, me.role_label),
          me.clinic ? [el("dt", {}, "Clinic"), el("dd", {}, `${me.clinic.name} (${me.clinic.status})`)] : null,
          el("dt", {}, "Preferred language"), el("dd", {}, LANG_LABEL[me.preferred_language] || me.preferred_language),
          el("dt", {}, "Permissions"), el("dd", {}, ...me.permissions.map((p) => el("span", { class: "badge", style: "margin:0 4px 4px 0" }, p)))))),
      el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "Change password")),
        el("div", { class: "card-body" }, form))),
    el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "Session")),
      el("div", { class: "card-body" },
        el("p", { class: "muted" }, "Sessions end after 60 minutes of inactivity and 12 hours at most. Changing your password signs out your other devices."),
        el("button", { class: "btn", onclick: signOut }, "Sign out of this device"))));
}

export function kpi(label, value, sub, tone = "accent") {
  return el("div", { class: `kpi ${tone}` }, el("div", { class: "label" }, label), el("div", { class: "value" }, String(value ?? "—")),
    sub ? el("div", { class: "sub" }, sub) : null);
}

export function card(title, body, actions) {
  return el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, title), actions || null),
    body instanceof Node && body.classList && (body.classList.contains("table-wrap") || body.classList.contains("toolbar")) ? body
      : el("div", { class: "card-body" }, body));
}

export function table(columns, rows, onRow) {
  const thead = el("thead", {}, el("tr", {}, columns.map((c) => el("th", {}, c.label))));
  const tbody = el("tbody", {});
  for (const r of rows) {
    const tr = el("tr", { class: onRow ? "clickable" : "", tabindex: onRow ? "0" : null });
    if (onRow) {
      tr.addEventListener("click", () => onRow(r));
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") onRow(r); });
    }
    for (const c of columns) tr.append(el("td", {}, c.render ? c.render(r) : (r[c.key] ?? "—")));
    tbody.append(tr);
  }
  return el("div", { class: "table-wrap" }, el("table", { class: "table" }, thead, tbody));
}
