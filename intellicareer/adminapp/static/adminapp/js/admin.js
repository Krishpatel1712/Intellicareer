/* IntelliCareer AdminApp — Client Helpers */
document.addEventListener("DOMContentLoaded", () => {
  // Password visibility toggle on Admin Login
  document.querySelectorAll("[data-toggle-pw]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-pw");
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      const icon = btn.querySelector("i");
      if (icon) {
        icon.className = isHidden ? "bi bi-eye-slash" : "bi bi-eye";
      }
      btn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
    });
  });

  // Auto-dismiss flash alerts safely after 5s
  document.querySelectorAll(".alert.alert-dismissible").forEach((el) => {
    setTimeout(() => {
      if (el.parentNode && window.bootstrap && bootstrap.Alert) {
        try {
          bootstrap.Alert.getOrCreateInstance(el).close();
        } catch {
          // Ignore if already dismissed
        }
      }
    }, 5500);
  });

  // Confirm dialogs for destructive POST forms using data-confirm
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      const msg = form.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });
});
