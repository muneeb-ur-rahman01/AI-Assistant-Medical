import { api } from "./api.js";

const $ = (id) => document.getElementById(id);
const notice = $("notice");
function show(kind, text) { notice.className = `alert alert-${kind}`; notice.textContent = text; notice.scrollIntoView({ block: "nearest" }); }
function clear() { notice.className = "alert hidden"; }

// ---- tabs (also reachable via /register#clinic)
function select(tab) {
  const clinic = tab === "clinic";
  $("tabPatient").setAttribute("aria-selected", String(!clinic));
  $("tabClinic").setAttribute("aria-selected", String(clinic));
  $("patientForm").classList.toggle("hidden", clinic);
  $("clinicForm").classList.toggle("hidden", !clinic);
  clear();
}
$("tabPatient").onclick = () => { history.replaceState(null, "", "#patient"); select("patient"); };
$("tabClinic").onclick = () => { history.replaceState(null, "", "#clinic"); select("clinic"); };
select(location.hash === "#clinic" ? "clinic" : "patient");

// ---- password feedback (the server enforces the real policy)
function strength(pw) {
  let s = 0;
  if (pw.length >= 10) s++;
  if (pw.length >= 14) s++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  return s;
}
document.querySelectorAll('input[type="password"][id$="_pw"]').forEach((input) => {
  const bar = input.parentElement.querySelector(".pw-meter span");
  input.addEventListener("input", () => {
    const s = strength(input.value);
    bar.style.width = `${(s / 5) * 100}%`;
    bar.style.background = s <= 2 ? "var(--danger)" : s === 3 ? "#f59e0b" : "var(--ok)";
  });
});

function checkPasswords(a, b) {
  if (a.length < 10 || !/[A-Za-z]/.test(a) || !/\d/.test(a)) return "Password must be at least 10 characters and include letters and numbers.";
  if (a !== b) return "The two passwords do not match.";
  return null;
}
const opt = (v) => (v.trim() ? v.trim() : null);

async function submit(form, fn) {
  const btn = form.querySelector('button[type="submit"]');
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = "Creating account…";
  try { await fn(); } catch (ex) { show("error", ex.message); } finally { btn.disabled = false; btn.textContent = label; }
}

$("patientForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const pwErr = checkPasswords($("p_pw").value, $("p_pw2").value);
  if (!$("p_name").value.trim() || !$("p_email").value.trim()) return show("error", "Please enter your name and email.");
  if (pwErr) return show("error", pwErr);
  if (!$("p_terms").checked) return show("error", "Please confirm that you understand and accept the terms.");
  submit(e.target, async () => {
    await api("/auth/register/patient", { method: "POST", json: {
      full_name: $("p_name").value.trim(), email: $("p_email").value.trim(), password: $("p_pw").value,
      phone: opt($("p_phone").value), preferred_language: $("p_lang").value, accept_terms: true } });
    location.href = "/login?registered=1";
  });
});

$("clinicForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const langs = [...document.querySelectorAll('input[name="c_lang"]:checked')].map((x) => x.value);
  if (!$("c_name").value.trim() || !$("c_city").value.trim()) return show("error", "Please enter the clinic name and city.");
  if (!langs.length) return show("error", "Select at least one language.");
  if (!$("a_name").value.trim() || !$("a_email").value.trim()) return show("error", "Please enter the administrator's name and email.");
  const pwErr = checkPasswords($("a_pw").value, $("a_pw2").value);
  if (pwErr) return show("error", pwErr);
  if (!$("c_terms").checked) return show("error", "Please confirm the terms and data-processing agreement.");
  submit(e.target, async () => {
    await api("/auth/register/clinic", { method: "POST", json: {
      clinic: { name: $("c_name").value.trim(), city: $("c_city").value.trim(), address: opt($("c_address").value),
        phone: opt($("c_phone").value), email: opt($("c_email").value), description: opt($("c_desc").value), languages: langs },
      admin: { full_name: $("a_name").value.trim(), email: $("a_email").value.trim(), password: $("a_pw").value },
      accept_terms: true } });
    location.href = "/login?clinic=1";
  });
});
