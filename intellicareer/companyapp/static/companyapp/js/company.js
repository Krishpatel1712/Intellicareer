/* ==========================================================================
   IntelliCareer CompanyApp — Core UI & Navigation JavaScript
   Features:
     1. Mobile sidebar open / close + backdrop + Escape key
     2. Bootstrap 5 Delete / Cancel Confirmation Modal (replaces window.confirm)
     3. Auto-dismissing flash alerts (pauses on hover)
     4. Back-to-Top floating scroll button
     5. Smooth active sidebar item visibility
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Mobile sidebar toggle
  const sidebar = document.getElementById("coSidebar");
  const backdrop = document.getElementById("coBackdrop");
  const toggleBtn = document.getElementById("coMenuToggle");

  const openSidebar = () => {
    if (sidebar) sidebar.classList.add("open");
    if (backdrop) backdrop.classList.add("show");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "true");
    document.body.style.overflow = "hidden";
  };

  const closeSidebar = () => {
    if (sidebar) sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("show");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "false");
    document.body.style.overflow = "";
  };

  if (toggleBtn && sidebar && backdrop) {
    toggleBtn.addEventListener("click", () => {
      if (sidebar.classList.contains("open")) {
        closeSidebar();
      } else {
        openSidebar();
      }
    });
    backdrop.addEventListener("click", closeSidebar);
    sidebar.querySelectorAll("a.co-nav-link").forEach((link) => {
      link.addEventListener("click", () => {
        if (window.innerWidth < 992) closeSidebar();
      });
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeSidebar();
  });

  // Keep active sidebar item visible
  const activeNav = sidebar ? sidebar.querySelector(".co-nav-link.active") : null;
  if (activeNav && typeof activeNav.scrollIntoView === "function") {
    activeNav.scrollIntoView({ block: "nearest" });
  }

  // 2. Bootstrap 5 Confirmation Modal for destructive POST forms ([data-confirm])
  const modalEl = document.getElementById("coConfirmModal");
  const modalBody = document.getElementById("coConfirmMessage");
  const modalSubmitBtn = document.getElementById("coConfirmActionBtn");
  let pendingForm = null;
  let bsModal = null;

  if (modalEl && typeof bootstrap !== "undefined" && bootstrap.Modal) {
    bsModal = new bootstrap.Modal(modalEl);
  }

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (form.dataset.confirmed === "true") return;
      const msg = form.getAttribute("data-confirm") || "Are you sure you want to continue?";

      if (bsModal && modalBody && modalSubmitBtn) {
        e.preventDefault();
        pendingForm = form;
        modalBody.textContent = msg;
        bsModal.show();
      } else if (!window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });

  if (modalSubmitBtn) {
    modalSubmitBtn.addEventListener("click", () => {
      if (!pendingForm) return;
      pendingForm.dataset.confirmed = "true";
      const formToSubmit = pendingForm;
      pendingForm = null;
      if (bsModal) bsModal.hide();
      formToSubmit.submit();
    });
  }

  // 3. Auto-dismiss flash alerts cleanly (pauses on hover)
  document.querySelectorAll(".co-auto-alert").forEach((alertEl) => {
    let timer = setTimeout(() => {
      if (typeof bootstrap !== "undefined" && bootstrap.Alert) {
        bootstrap.Alert.getOrCreateInstance(alertEl).close();
      } else {
        alertEl.remove();
      }
    }, 5500);

    alertEl.addEventListener("mouseenter", () => clearTimeout(timer));
    alertEl.addEventListener("mouseleave", () => {
      timer = setTimeout(() => alertEl.remove(), 2500);
    });
  });

  // 4. Back-to-Top button
  const scrollTopBtn = document.getElementById("coScrollTop");
  if (scrollTopBtn) {
    const toggleScrollBtn = () => {
      scrollTopBtn.classList.toggle("show", window.scrollY > 320);
    };
    toggleScrollBtn();
    window.addEventListener("scroll", toggleScrollBtn, { passive: true });
    scrollTopBtn.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }
});
