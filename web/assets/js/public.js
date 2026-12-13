// Public pages: mobile menu + swap "Sign in" for "Open dashboard" when already signed in.
import { currentUser } from "./api.js";

const toggle = document.getElementById("menuToggle");
const nav = document.getElementById("siteNav");
if (toggle && nav) {
  toggle.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });
}

currentUser().then((me) => {
  if (!me) return;
  document.querySelectorAll('[data-auth="out"]').forEach((n) => n.classList.add("hidden"));
  document.querySelectorAll('[data-auth="in"]').forEach((n) => n.classList.remove("hidden"));
}).catch(() => {});
