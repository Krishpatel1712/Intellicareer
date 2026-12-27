/* ==========================================================================
   IntelliCareer Interactive JavaScript (Vanilla ES6, Zero External Dependencies)
   Features:
     1. Sticky Navbar Elevation + Top Scroll Progress Bar + Back-to-Top Button
     2. Mobile Hamburger Menu (Animated + Escape Key Close)
     3. Auto-Dismissing Flash Alerts + Toast Notifications
     4. Saved Jobs & Internships Manager (localStorage + Badge + Slide-Over Drawer)
     5. Instant Quick-Filter Chips on Home Page (Jobs & Internships)
     6. Hero Search Autocomplete Suggestions (Skills/Titles & Locations)
     7. Scroll-Reveal Animations (IntersectionObserver with Safe Fallback)
     8. Animated Metric Counters
     9. Password Show/Hide Toggle & Sign-Up Match Validation
    10. Interactive FAQ Accordion
    11. Live Resume Builder (Auto-Save, Sample Fill, Clear & Print PDF)
   ========================================================================== */

document.documentElement.classList.add("js-ready");

document.addEventListener("DOMContentLoaded", () => {
  /* ------------------------------------------------------------------------
   * Utility: Toast Notifications
   * ------------------------------------------------------------------------ */
  const toastEl = document.getElementById("icToast");
  let toastTimer = null;
  const showToast = (message) => {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 2600);
  };

  /* ------------------------------------------------------------------------
   * 1. Sticky Navbar, Scroll Progress Bar & Back-to-Top Button
   * ------------------------------------------------------------------------ */
  const navbar = document.getElementById("mainNavbar");
  const progressBar = document.getElementById("scrollProgress");
  const backToTopBtn = document.getElementById("backToTop");

  const onScroll = () => {
    const y = window.scrollY || document.documentElement.scrollTop;
    if (navbar) navbar.classList.toggle("scrolled", y > 12);

    if (progressBar) {
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      const pct = docHeight > 0 ? Math.min(100, Math.max(0, (y / docHeight) * 100)) : 0;
      progressBar.style.width = `${pct.toFixed(1)}%`;
    }

    if (backToTopBtn) {
      backToTopBtn.classList.toggle("show", y > 360);
    }
  };
  onScroll();
  window.addEventListener("scroll", onScroll, { passive: true });

  if (backToTopBtn) {
    backToTopBtn.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  /* ------------------------------------------------------------------------
   * 2. Mobile Hamburger Menu
   * ------------------------------------------------------------------------ */
  const navToggle = document.getElementById("navToggle");
  const mobileMenu = document.getElementById("mobileMenu");

  const closeMobileMenu = () => {
    if (!mobileMenu || !navToggle) return;
    mobileMenu.classList.remove("open");
    navToggle.setAttribute("aria-expanded", "false");
  };

  if (navToggle && mobileMenu) {
    navToggle.addEventListener("click", () => {
      const isOpen = mobileMenu.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(isOpen));
    });
    mobileMenu.querySelectorAll("a, button").forEach((el) => {
      el.addEventListener("click", () => closeMobileMenu());
    });
  }

  /* ------------------------------------------------------------------------
   * 3. Flash Alerts (Manual Close + Auto-Dismiss)
   * ------------------------------------------------------------------------ */
  document.querySelectorAll(".alert").forEach((alertEl) => {
    const closeBtn = alertEl.querySelector(".alert-close");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => alertEl.remove());
    }
    let timer = setTimeout(() => alertEl.remove(), 5500);
    alertEl.addEventListener("mouseenter", () => clearTimeout(timer));
    alertEl.addEventListener("mouseleave", () => {
      timer = setTimeout(() => alertEl.remove(), 2500);
    });
  });

  /* ------------------------------------------------------------------------
   * 4. Saved Jobs & Internships Manager + Slide-Over Drawer
   * ------------------------------------------------------------------------ */
  const STORAGE_KEY = "intellicareer_saved_items_v2";
  const savedDrawer = document.getElementById("savedDrawer");
  const drawerBackdrop = document.getElementById("drawerBackdrop");
  const savedListEl = document.getElementById("savedDrawerBody");
  const savedCountBadges = document.querySelectorAll("[data-saved-count]");
  const clearSavedBtn = document.getElementById("clearSavedBtn");

  const loadSaved = () => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  };

  const writeSaved = (items) => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
    } catch {
      // Ignore storage quota errors
    }
  };

  const escapeHtml = (str) => {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : String(str);
    return div.innerHTML;
  };

  const renderSavedDrawer = (items) => {
    if (!savedListEl) return;
    if (!items.length) {
      savedListEl.innerHTML =
        '<div class="saved-empty-state">' +
        "<p><strong>No saved opportunities yet</strong></p>" +
        "<p>Click the bookmark icon on any job or internship card to save it here for quick access.</p>" +
        "</div>";
      return;
    }

    savedListEl.innerHTML = items
      .map(
        (item) => `
          <div class="saved-item-card">
            <div>
              <h4>${escapeHtml(item.title)}</h4>
              <p>${escapeHtml(item.company || "Sample Listing")} &middot; ${escapeHtml(item.kind === "internship" ? "Internship" : "Job")}</p>
              <div class="saved-item-actions">
                <a href="${escapeHtml(item.url || "#")}" class="btn btn-soft btn-sm">View Details</a>
                <button type="button" class="btn btn-ghost btn-sm" data-remove-saved="${escapeHtml(item.id)}">Remove</button>
              </div>
            </div>
          </div>`
      )
      .join("");

    savedListEl.querySelectorAll("[data-remove-saved]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-remove-saved");
        const next = loadSaved().filter((i) => i.id !== targetId);
        writeSaved(next);
        syncSavedUI(false);
        showToast("Removed from saved opportunities.");
      });
    });
  };

  const syncSavedUI = (pulse = false) => {
    const items = loadSaved();
    const ids = new Set(items.map((i) => i.id));

    document.querySelectorAll("[data-save-id]").forEach((btn) => {
      const id = btn.getAttribute("data-save-id");
      const isSaved = ids.has(id);
      btn.classList.toggle("saved", isSaved);
      btn.setAttribute("aria-pressed", String(isSaved));
      btn.setAttribute("title", isSaved ? "Saved — click to remove" : "Save opportunity");
      if (btn.dataset.saveLabel === "text") {
        btn.textContent = isSaved ? "Saved ✓ (Click to Remove)" : "Save This Opportunity";
      }
    });

    savedCountBadges.forEach((badge) => {
      badge.textContent = String(items.length);
      if (pulse) {
        badge.classList.remove("pulse");
        void badge.offsetWidth;
        badge.classList.add("pulse");
      }
    });

    renderSavedDrawer(items);
  };

  const openDrawer = () => {
    if (!savedDrawer || !drawerBackdrop) return;
    closeMobileMenu();
    syncSavedUI(false);
    savedDrawer.classList.add("open");
    drawerBackdrop.classList.add("open");
    savedDrawer.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
  };

  const closeDrawer = () => {
    if (!savedDrawer || !drawerBackdrop) return;
    savedDrawer.classList.remove("open");
    drawerBackdrop.classList.remove("open");
    savedDrawer.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
  };

  document.querySelectorAll("[data-open-saved]").forEach((btn) => {
    btn.addEventListener("click", openDrawer);
  });
  document.querySelectorAll("[data-close-saved]").forEach((btn) => {
    btn.addEventListener("click", closeDrawer);
  });
  if (drawerBackdrop) {
    drawerBackdrop.addEventListener("click", closeDrawer);
  }
  if (clearSavedBtn) {
    clearSavedBtn.addEventListener("click", () => {
      writeSaved([]);
      syncSavedUI(true);
      showToast("Cleared all saved opportunities.");
    });
  }

  document.querySelectorAll("[data-save-id]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const id = btn.getAttribute("data-save-id");
      const title = btn.getAttribute("data-save-title") || "Listing";
      const company = btn.getAttribute("data-save-company") || "Sample Listing";
      const kind = btn.getAttribute("data-save-kind") || (id && id.startsWith("intern-") ? "internship" : "job");
      const url = btn.getAttribute("data-save-url") || window.location.pathname;

      const items = loadSaved();
      const exists = items.some((i) => i.id === id);
      const next = exists
        ? items.filter((i) => i.id !== id)
        : [{ id, title, company, kind, url }, ...items];

      writeSaved(next);
      syncSavedUI(true);
      showToast(exists ? `Removed "${title}" from saved.` : `Saved "${title}"!`);
    });
  });
  syncSavedUI(false);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeDrawer();
      closeMobileMenu();
    }
  });

  /* ------------------------------------------------------------------------
   * 5. Instant Quick-Filter Chips (Featured Jobs & Latest Internships)
   * ------------------------------------------------------------------------ */
  document.querySelectorAll("[data-filter-group]").forEach((chipBar) => {
    const groupName = chipBar.getAttribute("data-filter-group");
    const grid = document.querySelector(`[data-filter-grid="${groupName}"]`);
    const statusEl = chipBar.querySelector("[data-filter-status]");
    const emptyEl = document.querySelector(`[data-filter-empty="${groupName}"]`);
    if (!grid) return;

    const cards = Array.from(grid.querySelectorAll(".opp-card"));
    const chips = Array.from(chipBar.querySelectorAll(".filter-chip"));

    const applyFilter = (term) => {
      const normalized = term.toLowerCase();
      let visibleCount = 0;

      cards.forEach((card) => {
        const keywords = (card.getAttribute("data-keywords") || "").toLowerCase();
        const match = normalized === "all" || keywords.includes(normalized);
        card.classList.toggle("filtered-out", !match);
        if (match) {
          visibleCount += 1;
          card.classList.remove("filter-enter");
          void card.offsetWidth;
          card.classList.add("filter-enter");
        }
      });

      if (statusEl) {
        statusEl.textContent = `Showing ${visibleCount} of ${cards.length}`;
      }
      if (emptyEl) {
        emptyEl.classList.toggle("show", visibleCount === 0);
      }
    };

    chips.forEach((chip) => {
      chip.addEventListener("click", () => {
        chips.forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        applyFilter(chip.getAttribute("data-filter") || "all");
      });
    });

    if (statusEl) {
      statusEl.textContent = `Showing ${cards.length} of ${cards.length}`;
    }
  });

  /* ------------------------------------------------------------------------
   * 6. Hero Search Autocomplete Suggestions
   * ------------------------------------------------------------------------ */
  const setupAutocomplete = (inputId, dropdownId, items) => {
    const input = document.getElementById(inputId);
    const dropdown = document.getElementById(dropdownId);
    if (!input || !dropdown) return;

    const renderList = (query) => {
      const q = query.trim().toLowerCase();
      const filtered = items
        .filter((it) => !q || it.label.toLowerCase().includes(q) || it.tag.toLowerCase().includes(q))
        .slice(0, 6);

      if (!filtered.length) {
        dropdown.classList.remove("open");
        dropdown.innerHTML = "";
        return;
      }

      dropdown.innerHTML = filtered
        .map(
          (it) =>
            `<button type="button" class="search-suggestion-item" data-val="${escapeHtml(it.label)}">` +
            `<span>${escapeHtml(it.label)}</span><small>${escapeHtml(it.tag)}</small>` +
            `</button>`
        )
        .join("");
      dropdown.classList.add("open");

      dropdown.querySelectorAll(".search-suggestion-item").forEach((btn) => {
        btn.addEventListener("mousedown", (e) => {
          e.preventDefault();
          input.value = btn.getAttribute("data-val") || "";
          dropdown.classList.remove("open");
        });
      });
    };

    input.addEventListener("focus", () => renderList(input.value));
    input.addEventListener("input", () => renderList(input.value));
    input.addEventListener("blur", () => {
      setTimeout(() => dropdown.classList.remove("open"), 140);
    });
  };

  setupAutocomplete("heroQuery", "querySuggestions", [
    { label: "Python Developer", tag: "Role" },
    { label: "Frontend Developer", tag: "Role" },
    { label: "Backend Developer", tag: "Role" },
    { label: "Java Developer", tag: "Role" },
    { label: "React", tag: "Skill" },
    { label: "Django", tag: "Skill" },
    { label: "SQL", tag: "Skill" },
    { label: "Power BI", tag: "Skill" },
    { label: "Figma", tag: "Skill" },
    { label: "AWS", tag: "Skill" },
  ]);

  setupAutocomplete("heroLocation", "locationSuggestions", [
    { label: "Ahmedabad", tag: "Gujarat" },
    { label: "Surat", tag: "Gujarat" },
    { label: "Bengaluru", tag: "Karnataka" },
    { label: "Pune", tag: "Maharashtra" },
    { label: "Mumbai", tag: "Maharashtra" },
    { label: "Hyderabad", tag: "Telangana" },
    { label: "Remote", tag: "Work Mode" },
    { label: "Hybrid", tag: "Work Mode" },
  ]);

  /* ------------------------------------------------------------------------
   * 7. Scroll-Reveal Animations (IntersectionObserver)
   * ------------------------------------------------------------------------ */
  const revealEls = document.querySelectorAll(".reveal");
  if (revealEls.length) {
    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("visible");
              observer.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.12, rootMargin: "0px 0px -30px 0px" }
      );
      revealEls.forEach((el) => observer.observe(el));
    } else {
      revealEls.forEach((el) => el.classList.add("visible"));
    }
  }

  /* ------------------------------------------------------------------------
   * 8. Animated Metric Counters
   * ------------------------------------------------------------------------ */
  const counters = document.querySelectorAll("[data-count-to]");
  const animateCounter = (el) => {
    const target = Number(el.getAttribute("data-count-to") || "0");
    const suffix = el.getAttribute("data-count-suffix") || "";
    const duration = 900;
    const start = performance.now();

    const step = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      el.textContent = `${Math.round(target * eased)}${suffix}`;
      if (progress < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  if (counters.length) {
    if ("IntersectionObserver" in window) {
      const cObs = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              animateCounter(entry.target);
              cObs.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.4 }
      );
      counters.forEach((el) => cObs.observe(el));
    } else {
      counters.forEach(animateCounter);
    }
  }

  /* ------------------------------------------------------------------------
   * 9. Password Show/Hide Toggle & Sign-Up Match Validation
   * ------------------------------------------------------------------------ */
  document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-toggle-password");
      const input = targetId ? document.getElementById(targetId) : null;
      if (!input) return;
      const reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      btn.textContent = reveal ? "Hide" : "Show";
      btn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
    });
  });

  const suPass = document.getElementById("suPassword");
  const suConfirm = document.getElementById("suConfirm");
  const matchHint = document.getElementById("passwordMatchHint");
  if (suPass && suConfirm && matchHint) {
    const checkMatch = () => {
      if (!suConfirm.value) {
        matchHint.textContent = "";
        matchHint.className = "form-hint";
        return;
      }
      if (suPass.value === suConfirm.value) {
        matchHint.textContent = "Passwords match.";
        matchHint.className = "form-hint ok";
      } else {
        matchHint.textContent = "Passwords do not match yet.";
        matchHint.className = "form-hint err";
      }
    };
    suPass.addEventListener("input", checkMatch);
    suConfirm.addEventListener("input", checkMatch);
  }

  /* ------------------------------------------------------------------------
   * 10. Interactive FAQ Accordion
   * ------------------------------------------------------------------------ */
  document.querySelectorAll(".faq-question").forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = btn.closest(".faq-item");
      if (!item) return;
      const isOpen = item.classList.toggle("open");
      btn.setAttribute("aria-expanded", String(isOpen));
    });
  });

  /* ------------------------------------------------------------------------
   * 11. Live Resume Builder (Auto-Save, Sample Fill, Clear & Print PDF)
   * ------------------------------------------------------------------------ */
  const RB_STORAGE_KEY = "intellicareer_resume_draft_v1";
  const rbBindings = [
    ["rbName", "pvName", "Your Full Name"],
    ["rbHeadline", "pvHeadline", "Computer Science Student | Aspiring Software Developer"],
    ["rbContact", "pvContact", "you@example.com | +91 98765 43210 | Ahmedabad, India"],
    ["rbSummary", "pvSummary", "Motivated student passionate about building scalable web applications and solving real-world problems."],
    ["rbEducation", "pvEducation", "B.Tech in Computer Engineering — ABC University (2023–2027)"],
    ["rbSkills", "pvSkills", "Python, Django, HTML, CSS, JavaScript, SQL, Git"],
    ["rbProjects", "pvProjects", "IntelliCareer Portal — Designed a responsive job & internship discovery platform."],
  ];

  const hasResumeBuilder = document.getElementById("rbName") !== null;
  if (hasResumeBuilder) {
    let savedDraft = {};
    try {
      savedDraft = JSON.parse(localStorage.getItem(RB_STORAGE_KEY) || "{}") || {};
    } catch {
      savedDraft = {};
    }

    const syncResume = () => {
      const draft = {};
      rbBindings.forEach(([inputId, previewId, fallback]) => {
        const input = document.getElementById(inputId);
        const preview = document.getElementById(previewId);
        if (!input || !preview) return;
        draft[inputId] = input.value;
        preview.textContent = input.value.trim() || fallback;
      });
      try {
        localStorage.setItem(RB_STORAGE_KEY, JSON.stringify(draft));
      } catch {
        // Ignore storage errors
      }
    };

    rbBindings.forEach(([inputId]) => {
      const input = document.getElementById(inputId);
      if (!input) return;
      // Only hydrate from localStorage if server did not already supply a saved DB value
      if (!input.value.trim() && savedDraft[inputId]) input.value = savedDraft[inputId];
      input.addEventListener("input", syncResume);
    });
    syncResume();

    const fillSampleBtn = document.getElementById("rbFillSample");
    if (fillSampleBtn) {
      fillSampleBtn.addEventListener("click", () => {
        const sample = {
          rbName: "Aarav Patel",
          rbHeadline: "B.Tech CE Student | Python, Django & Frontend Developer",
          rbContact: "aarav.patel@example.com | +91 98765 43210 | Ahmedabad, Gujarat",
          rbSummary:
            "Detail-oriented final-year engineering student focused on building responsive web applications, clean REST APIs, and student-friendly platforms.",
          rbEducation: "B.Tech in Computer Engineering — Gujarat Technological University (2023–2027) | CGPA: 8.6/10",
          rbSkills: "Python, Django, HTML5, CSS3, JavaScript, React, SQL, MySQL, Git, REST API",
          rbProjects:
            "1. IntelliCareer Portal — Built a responsive Django job, internship & career guidance platform with live filters and Resume Builder.\n2. Smart Attendance Tracker — Developed a Python & SQL web dashboard reducing manual entry effort by 60%.",
        };
        Object.entries(sample).forEach(([id, val]) => {
          const el = document.getElementById(id);
          if (el) el.value = val;
        });
        syncResume();
        showToast("Sample resume loaded! Edit any field to customize.");
      });
    }

    const clearBtn = document.getElementById("rbClearBtn");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        rbBindings.forEach(([id]) => {
          const el = document.getElementById(id);
          if (el) el.value = "";
        });
        syncResume();
        showToast("Resume form cleared.");
      });
    }

    const printBtn = document.getElementById("rbPrintBtn");
    if (printBtn) {
      printBtn.addEventListener("click", () => window.print());
    }
  }
});

/* --------------------------------------------------------------------------
 * 12. Password Strength Indicator (Sign Up Page)
 * -------------------------------------------------------------------------- */
document.addEventListener("DOMContentLoaded", () => {
  const pwInput = document.getElementById("suPassword");
  const fill = document.getElementById("pwStrengthFill");
  const label = document.getElementById("pwStrengthText");
  if (!pwInput || !fill || !label) return;

  pwInput.addEventListener("input", () => {
    const val = pwInput.value;
    if (!val) {
      fill.style.width = "0%";
      label.textContent = "Use at least 8 characters with letters and numbers.";
      label.className = "form-hint";
      return;
    }

    let score = 0;
    if (val.length >= 8) score += 1;
    if (/[A-Z]/.test(val) && /[a-z]/.test(val)) score += 1;
    if (/\d/.test(val)) score += 1;
    if (/[^A-Za-z0-9]/.test(val)) score += 1;

    const levels = [
      { pct: "25%", color: "#dc2626", text: "Weak — add more characters and numbers.", cls: "form-hint err" },
      { pct: "50%", color: "#d97706", text: "Fair — mix uppercase, lowercase & numbers.", cls: "form-hint" },
      { pct: "75%", color: "#2563eb", text: "Good password strength.", cls: "form-hint ok" },
      { pct: "100%", color: "#059669", text: "Strong password!", cls: "form-hint ok" },
    ];
    const picked = levels[Math.max(0, Math.min(3, score - 1))];
    fill.style.width = picked.pct;
    fill.style.background = picked.color;
    label.textContent = picked.text;
    label.className = picked.cls;
  });
});
