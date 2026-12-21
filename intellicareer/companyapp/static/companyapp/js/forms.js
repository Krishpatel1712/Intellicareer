/* ==========================================================================
   IntelliCareer CompanyApp — Forms, Live Filtering & Upload Previews
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Live client-side table search ([data-table-search])
  document.querySelectorAll("[data-table-search]").forEach((input) => {
    const targetSelector = input.getAttribute("data-table-search");
    const table = targetSelector ? document.querySelector(targetSelector) : null;
    if (!table) return;
    const rows = Array.from(table.querySelectorAll("tbody tr"));
    const emptyEl = document.querySelector(`[data-table-empty="${targetSelector}"]`);

    input.addEventListener("input", () => {
      const q = input.value.trim().toLowerCase();
      let visible = 0;
      rows.forEach((row) => {
        const match = !q || row.textContent.toLowerCase().includes(q);
        row.style.display = match ? "" : "none";
        if (match) visible += 1;
      });
      if (emptyEl) {
        emptyEl.classList.toggle("show", visible === 0);
      }
    });
  });

  // 2. Live Company Logo preview before upload
  const logoInput = document.getElementById("id_logo");
  const logoPreviewImg = document.getElementById("coLogoPreviewImg");
  const logoPreviewText = document.getElementById("coLogoPreviewText");
  if (logoInput && logoPreviewImg) {
    logoInput.addEventListener("change", () => {
      const file = logoInput.files && logoInput.files[0];
      if (!file) return;
      if (!file.type.startsWith("image/")) {
        if (logoPreviewText) logoPreviewText.textContent = "Please choose a valid image file (PNG, JPG, WebP).";
        logoInput.value = "";
        return;
      }
      if (file.size > 3 * 1024 * 1024) {
        if (logoPreviewText) logoPreviewText.textContent = "Selected file exceeds 3 MB limit.";
        logoInput.value = "";
        return;
      }
      const reader = new FileReader();
      reader.onload = (ev) => {
        logoPreviewImg.src = String(ev.target.result || "");
        logoPreviewImg.classList.remove("d-none");
        if (logoPreviewText) logoPreviewText.textContent = `Ready to upload: ${file.name}`;
      };
      reader.readAsDataURL(file);
    });
  }

  // 3. Interview Mode dynamic field highlight (Online vs Offline)
  const modeSelect = document.getElementById("id_mode");
  const linkField = document.getElementById("id_meeting_link");
  const locField = document.getElementById("id_location");
  if (modeSelect && linkField && locField) {
    const syncMode = () => {
      const isOnline = modeSelect.value === "Online";
      const linkWrap = linkField.closest(".col-md-6, .col-12");
      const locWrap = locField.closest(".col-md-6, .col-12");
      if (linkWrap) linkWrap.classList.toggle("co-form-field-dim", !isOnline);
      if (locWrap) locWrap.classList.toggle("co-form-field-dim", isOnline);
    };
    syncMode();
    modeSelect.addEventListener("change", syncMode);
  }

  // 4. Bootstrap visual validation helper
  document.querySelectorAll("form.needs-validation").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!form.checkValidity()) {
        e.preventDefault();
        e.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });
});
