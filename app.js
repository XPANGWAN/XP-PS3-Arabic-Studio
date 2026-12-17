(() => {
  const $ = (id) => document.getElementById(id);
  const pages = [...document.querySelectorAll(".page")];
  const navItems = [...document.querySelectorAll(".nav-item")];
  const labels = { dashboard: "Overview", analyzer: "ISO Analyzer", translator: "Translation Lab", projects: "Game Projects", builder: "Package Builder" };
  let selectedFile = null;
  let toastTimer;

  function toast(message) {
    const el = $("toast");
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
  }
  function go(view) {
    pages.forEach(p => p.classList.toggle("active", p.id === view));
    navItems.forEach(n => n.classList.toggle("active", n.dataset.view === view));
    $("crumb").textContent = labels[view] || "Overview";
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  navItems.forEach(n => n.addEventListener("click", () => go(n.dataset.view)));
  document.querySelectorAll("[data-goto]").forEach(b => b.addEventListener("click", () => go(b.dataset.goto)));

  $("chooseIso").addEventListener("click", () => $("isoInput").click());
  $("isoInput").addEventListener("change", e => { if (e.target.files[0]) inspectFile(e.target.files[0]); });
  $("removeFile").addEventListener("click", () => {
    selectedFile = null;
    $("isoInput").value = "";
    $("filePanel").classList.add("hidden");
    $("dropZone").classList.remove("hidden");
  });
  const drop = $("dropZone");
  ["dragenter", "dragover"].forEach(type => drop.addEventListener(type, e => { e.preventDefault(); drop.classList.add("dragover"); }));
  ["dragleave", "drop"].forEach(type => drop.addEventListener(type, e => { e.preventDefault(); drop.classList.remove("dragover"); }));
  drop.addEventListener("drop", e => {
    const file = e.dataTransfer.files[0];
    if (file) inspectFile(file);
  });

  function fmtBytes(bytes) {
    if (!Number.isFinite(bytes)) return "Unknown";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let n = bytes, i = 0;
    while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i === 0 ? n : n.toFixed(2)) + " " + units[i];
  }
  function meta(label, value) {
    const el = document.createElement("div");
    el.className = "meta-item";
    const a = document.createElement("small"); a.textContent = label;
    const b = document.createElement("strong"); b.textContent = value;
    el.append(a, b); return el;
  }
  async function inspectFile(file) {
    if (!file.name.toLowerCase().endsWith(".iso")) {
      toast("Please choose a file with the .iso extension.");
      return;
    }
    selectedFile = file;
    $("dropZone").classList.add("hidden");
    $("filePanel").classList.remove("hidden");
    $("fileName").textContent = file.name;
    $("fileMeta").textContent = fmtBytes(file.size) + " · " + (file.type || "application/octet-stream");
    $("analysisText").textContent = "Checking image header locally…";
    $("progressBar").style.width = "25%";
    const grid = $("metadataGrid");
    grid.replaceChildren(
      meta("FILE NAME", file.name),
      meta("FILE SIZE", fmtBytes(file.size)),
      meta("LAST MODIFIED", new Date(file.lastModified).toLocaleString()),
      meta("EXTENSION", "ISO image"),
      meta("BROWSER ACCESS", "Local only"),
      meta("ORIGINAL IMAGE", "Not modified")
    );
    try {
      // Read only a small header sample. No ISO data is uploaded or changed.
      const sample = await file.slice(0, Math.min(file.size, 64 * 1024)).arrayBuffer();
      const bytes = new Uint8Array(sample);
      const ascii = new TextDecoder("ascii");
      const signature = ascii.decode(bytes.slice(0, 16));
      const looksLikeIso9660 = bytes.length >= 6 && ascii.decode(bytes.slice(1, 6)) === "CD001";
      $("progressBar").style.width = "100%";
      if (looksLikeIso9660) {
        $("analysisText").textContent = "ISO 9660 volume descriptor detected. This is a preliminary signature check, not full PS3 extraction.";
        grid.append(meta("HEADER SIGNATURE", "CD001 detected"), meta("FORMAT CHECK", "ISO 9660 descriptor"));
      } else {
        $("analysisText").textContent = "File selected. No ISO 9660 descriptor found in the initial sample; PS3 UDF analysis requires the dedicated parser.";
        grid.append(meta("HEADER SIGNATURE", signature.trim() || "No readable signature"), meta("FORMAT CHECK", "UDF / other layout not yet parsed"));
      }
      toast("Image metadata inspected locally. Full extraction engine is not active yet.");
    } catch (err) {
      $("analysisText").textContent = "The browser could not read this file. Try selecting it again.";
      $("progressBar").style.width = "0%";
      toast("Could not inspect the selected file.");
    }
  }

  const translations = {
    en: { dashboard: "Overview", analyzer: "ISO Analyzer", translator: "Translation Lab", projects: "Game Projects", builder: "Package Builder" },
    ar: { dashboard: "نظرة عامة", analyzer: "محلل ISO", translator: "مختبر الترجمة", projects: "مشاريع الألعاب", builder: "منشئ الحزم" }
  };
  let language = "en";
  $("langToggle").addEventListener("click", () => {
    language = language === "en" ? "ar" : "en";
    document.documentElement.lang = language;
    document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
    document.body.classList.toggle("rtl", language === "ar");
    $("langToggle").textContent = language === "en" ? "العربية" : "English";
    navItems.forEach(n => {
      const key = n.dataset.view;
      const icon = n.querySelector(".nav-icon").outerHTML;
      n.innerHTML = icon + " " + translations[language][key];
    });
    $("crumb").textContent = translations[language][document.querySelector(".page.active").id];
    toast(language === "ar" ? "تم تغيير اتجاه الواجهة. بعض نصوص الإصدار الأول ما زالت بالإنجليزية." : "Interface direction changed. Some first-release content is still in English.");
  });

  // Explicitly keep uploaded game data in-memory only; no network requests are made.
  window.addEventListener("beforeunload", () => { selectedFile = null; });
})();