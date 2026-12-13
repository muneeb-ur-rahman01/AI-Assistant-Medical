import { api, currentUser, safeNext } from "./api.js";

const params = new URLSearchParams(location.search);
const next = safeNext(params.get("next"));
const notice = document.getElementById("notice");

function show(kind, text) {
  notice.className = `alert alert-${kind}`;
  notice.textContent = text;
}

if (params.get("registered")) show("ok", "Your account has been created. Please sign in.");
if (params.get("clinic")) show("ok", "Your clinic has been registered and is awaiting verification. Sign in to set up your staff.");
if (params.get("signed_out")) show("info", "You have been signed out.");
if (params.get("expired")) show("info", "Your session has ended. Please sign in again.");

currentUser().then((me) => { if (me && !params.get("signed_out")) location.replace(next); }).catch(() => {});

const form = document.getElementById("loginForm");
const btn = document.getElementById("submitBtn");
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = form.email.value.trim();
  const password = form.password.value;
  if (!email || !password) { show("error", "Please enter your email and password."); return; }
  btn.disabled = true; btn.textContent = "Signing in…";
  try {
    await api("/auth/login", { method: "POST", json: { email, password, mode: "cookie" } });
    location.replace(next);
  } catch (ex) {
    show("error", ex.message);
    form.password.value = "";
    form.password.focus();
  } finally {
    btn.disabled = false; btn.textContent = "Sign in";
  }
});
