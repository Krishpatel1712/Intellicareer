/* IntelliCareer Student Dashboard Interactive JS */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Mobile sidebar drawer toggle
  const sidebar = document.getElementById("stuSidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  const menuBtn = document.getElementById("stuMenuBtn");

  const closeSidebar = () => {
    if (sidebar) sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("open");
  };

  if (menuBtn && sidebar && backdrop) {
    menuBtn.addEventListener("click", () => {
      sidebar.classList.toggle("open");
      backdrop.classList.toggle("open");
    });
    backdrop.addEventListener("click", closeSidebar);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeSidebar();
    });
  }

  // 2. Dismissible alerts
  document.querySelectorAll(".alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const el = btn.closest(".alert");
      if (el) el.remove();
    });
  });

  // 3. Live Resume Builder preview bindings
  const bindings = [
    ["srName", "spvName", "Your Full Name"],
    ["srHeadline", "spvHeadline", "Your Professional Headline"],
    ["srContact", "spvContact", "email | phone | city"],
    ["srSummary", "spvSummary", "Add your career objective..."],
    ["srEducation", "spvEducation", "Add your education details..."],
    ["srSkills", "spvSkills", "Python, Django, SQL..."],
    ["srSoftSkills", "spvSoftSkills", "Communication, Teamwork..."],
    ["srProjects", "spvProjects", "Add your key projects..."],
    ["srExperience", "spvExperience", ""],
    ["srCertifications", "spvCertifications", ""],
    ["srAchievements", "spvAchievements", ""],
  ];

  bindings.forEach(([inputId, previewId, fallback]) => {
    const inp = document.getElementById(inputId);
    const out = document.getElementById(previewId);
    if (!inp || !out) return;
    const sync = () => {
      out.textContent = inp.value.trim() || fallback;
    };
    inp.addEventListener("input", sync);
    sync();
  });

  // 4. Print resume button
  const printBtn = document.getElementById("srPrintBtn");
  if (printBtn) {
    printBtn.addEventListener("click", () => window.print());
  }
});
