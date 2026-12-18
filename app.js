(() => {
  const $ = id => document.getElementById(id);
  const pages = [...document.querySelectorAll(".view")];
  const nav = [...document.querySelectorAll(".nav-link")];
  const labels = {
    ar:{dashboard:"نظرة عامة",analyzer:"محلل ملفات ISO",translator:"مختبر الترجمة",projects:"مشاريع الألعاب",builder:"منشئ الحزم"},
    en:{dashboard:"Overview",analyzer:"ISO Analyzer",translator:"Translation Lab",projects:"Game Projects",builder:"Package Builder"}
  };
  const words = {
    en:{
      workspace:"Workspace",overview:"Overview",isoAnalyzer:"ISO Analyzer",translationLab:"Translation Lab",gameProjects:"Game Projects",packageBuilder:"Package Builder",browserSpace:"Local workspace",browserSpaceDesc:"Your files stay on this device",localProcessing:"LOCAL PROCESSING",creatorWorkspace:"Creator workspace",heroOverline:"PLAYSTATION 3 LOCALIZATION STUDIO",heroTitle:"Bring your games<br><em>closer to Arabic.</em>",heroDesc:"One focused workspace to inspect game images, organize localization projects, and prepare a reliable PS3 package workflow.",startAnalysis:"Start game inspection",browseProjects:"Explore projects",heroFoot:"Workspace ready for your first game image",workspaceSnapshot:"WORKSPACE SNAPSHOT",overviewTitle:"Everything in one place",liveWorkspace:"LOCAL METRICS",projectsCount:"Projects",inspectedImages:"Images inspected",translatedStrings:"Strings translated",projectFoot:"Initial project in preparation",imageFoot:"Inspection sessions on this device",translationFoot:"Translation engine in development",engineStatus:"Engine status",foundation:"Foundation",inDevelopment:"IN DEVELOPMENT",engineFoot:"Interface runs locally",workflow:"WORKFLOW",startHere:"Where do we start?",inspectGame:"Inspect a game image",inspectDesc:"Check ISO file metadata and basic disc-layout indicators without changing the original file.",openAnalyzer:"Open ISO analyzer",prepareTranslation:"Prepare translation files",prepareDesc:"A dedicated space for importing text and reviewing Arabic while preserving file structure.",openTranslator:"Open translation lab",buildPackage:"Prepare a PS3 package",buildDesc:"A build pipeline awaiting validated formats and game processing tools.",viewBuilder:"View build status",featuredProject:"FEATURED PROJECT",planned:"PLANNED",gowStatus:"Waiting for game image analysis and a matching translation source",safeWorkflow:"SAFE WORKFLOW",integrityTitle:"Your original stays untouched.",integrityDesc:"The current inspection reads file data locally. It does not upload your files or modify their contents.",localOnly:"LOCAL READ ONLY",moduleOne:"MODULE 01 / GAME INSPECTION",analyzerTitle:"ISO <em>Analyzer</em>",analyzerDesc:"Select a game image to inspect its basic details and create a preliminary report.",localFileInput:"LOCAL FILE INPUT",dropTitle:"Drop your PS3 ISO here",dropDesc:"or choose a file from your device storage",chooseFile:"Choose ISO file",uploadPrivacy:"The file is never uploaded. A small sample is read in your browser.",whatWeCheck:"What do we inspect?",checkName:"File name and size",checkHeader:"Preliminary header signature",checkFormat:"ISO 9660 indicator when present",checkOriginal:"Original file integrity",limitedAnalysis:"Preliminary analysis",limitedDesc:"This check does not extract PS3 game contents or parse the complete UDF structure.",removeFile:"Remove file",readyInspection:"File selected. Ready for inspection.",formatSupport:"Format support status",formatSupportDesc:"This browser build checks file metadata and the ISO 9660 descriptor when present. Full UDF 2.50 traversal and game archive extraction require the dedicated processing engine.",moduleTwo:"MODULE 02 / LOCALIZATION",translatorTitle:"Translation <em>Lab</em>",translatorDesc:"A structured workspace for source strings, Arabic translation, and file review before integration.",plannedEngine:"ENGINE IN DEVELOPMENT",translatorComing:"Translation workspace is being prepared",translatorComingDesc:"The next stage will add supported text-table imports, bilingual editing, and preservation of variables and formatting markers.",importTables:"Import text tables",importDesc:"Read formats with verified support.",bilingualEditing:"Bilingual editing",bilingualDesc:"View original and Arabic strings side by side.",safeExport:"Safe export",safeExportDesc:"Preserve identifiers and placeholders.",moduleThree:"MODULE 03 / PROJECT SPACE",projectsTitle:"Game <em>Projects</em>",projectsDesc:"Organize every title, region, source image, and translation revision in its own workspace.",yourProjects:"Your projects",oneProject:"One project in this workspace",gowDescription:"First target project — prepare game files and verify the translation source.",waitingForAnalysis:"Waiting for game image analysis",analyzeGame:"Inspect game",projectNote:"Game files will not be modified before region, format, and translation compatibility are verified.",moduleFour:"MODULE 04 / OUTPUT PIPELINE",builderTitle:"Package <em>Builder</em>",builderDesc:"Prepare game files after analysis, modification, and validation are complete.",enginePending:"BUILD ENGINE PENDING",builderUnavailable:"PKG build engine is not enabled yet",builderUnavailableDesc:"A valid PS3 package requires verified input files, a compatible output layout, correct content metadata, and suitable build and licensing tools. This studio will not create a fake or incomplete PKG.",interfaceReady:"Interface",ready:"Ready",formatValidation:"Format validation",pkgGeneration:"PKG generation",pending:"Pending",footerTagline:"A dedicated workspace for PS3 game localization"
    }
  };
  let language = "ar";
  let selectedFile = null;
  let toastTimer;
  const original = {};
  document.querySelectorAll("[data-i18n]").forEach(el => { original[el.dataset.i18n] = el.innerHTML; });
  function toast(message){const el=$("toast");el.textContent=message;el.classList.add("show");clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove("show"),3000);}
  function go(view){
    pages.forEach(p=>p.classList.toggle("active",p.id===view));
    nav.forEach(n=>n.classList.toggle("active",n.dataset.view===view));
    $("crumbText").textContent=labels[language][view]||labels[language].dashboard;
    document.body.classList.remove("menu-open");
    window.scrollTo({top:0,behavior:"smooth"});
  }
  nav.forEach(n=>n.addEventListener("click",()=>go(n.dataset.view)));
  document.querySelectorAll("[data-goto]").forEach(b=>b.addEventListener("click",()=>go(b.dataset.goto)));
  function setLanguage(next){
    language=next;
    const en=language==="en";
    document.documentElement.lang=language;
    document.documentElement.dir=en?"ltr":"rtl";
    document.body.classList.toggle("ltr",en);
    document.querySelectorAll("[data-i18n]").forEach(el=>{
      const key=el.dataset.i18n;
      if(en && words.en[key]) el.innerHTML=words.en[key];
      else if(original[key]!==undefined) el.innerHTML=original[key];
    });
    $("langToggle").innerHTML=en?"<span>ع</span><b>AR</b>":"<span>EN</span><b>ع</b>";
    const active=pages.find(p=>p.classList.contains("active"));
    $("crumbText").textContent=labels[language][active?.id||"dashboard"];
    document.title=en?"XP PS3 Arabic Studio":"XP PS3 Arabic Studio";
  }
  $("langToggle").addEventListener("click",()=>setLanguage(language==="ar"?"en":"ar"));
  $("mobileMenu").addEventListener("click",()=>document.body.classList.toggle("menu-open"));
  $("mobileScrim").addEventListener("click",()=>document.body.classList.remove("menu-open"));
  $("chooseIso").addEventListener("click",()=>$("isoInput").click());
  $("isoInput").addEventListener("change",e=>{if(e.target.files[0])inspectFile(e.target.files[0]);});
  $("removeFile").addEventListener("click",()=>{
    selectedFile=null;$("isoInput").value="";$("filePanel").classList.add("hidden");$("dropZone").classList.remove("hidden");$("progressBar").style.width="0%";
  });
  const drop=$("dropZone");
  ["dragenter","dragover"].forEach(type=>drop.addEventListener(type,e=>{e.preventDefault();drop.classList.add("dragover");}));
  ["dragleave","drop"].forEach(type=>drop.addEventListener(type,e=>{e.preventDefault();drop.classList.remove("dragover");}));
  drop.addEventListener("drop",e=>{const file=e.dataTransfer.files[0];if(file)inspectFile(file);});
  function fmtBytes(bytes){if(!Number.isFinite(bytes))return"Unknown";const units=["B","KB","MB","GB","TB"];let n=bytes,i=0;while(n>=1024&&i<units.length-1){n/=1024;i++;}return(i===0?n:n.toFixed(2))+" "+units[i];}
  function meta(label,value){const el=document.createElement("div");el.className="meta-item";const a=document.createElement("small");a.textContent=label;const b=document.createElement("strong");b.textContent=value;el.append(a,b);return el;}
  async function inspectFile(file){
    if(!file.name.toLowerCase().endsWith(".iso")){toast(language==="ar"?"يرجى اختيار ملف بامتداد ISO.":"Please choose a file with the .iso extension.");return;}
    selectedFile=file;$("dropZone").classList.add("hidden");$("filePanel").classList.remove("hidden");
    $("fileName").textContent=file.name;$("fileMeta").textContent=fmtBytes(file.size)+" · "+(file.type||"application/octet-stream");
    $("analysisText").textContent=language==="ar"?"جارٍ فحص ترويسة الملف محلياً…":"Checking image header locally…";$("progressBar").style.width="25%";
    const grid=$("metadataGrid");
    grid.replaceChildren(meta(language==="ar"?"اسم الملف":"FILE NAME",file.name),meta(language==="ar"?"حجم الملف":"FILE SIZE",fmtBytes(file.size)),meta(language==="ar"?"آخر تعديل":"LAST MODIFIED",new Date(file.lastModified).toLocaleString()),meta(language==="ar"?"الامتداد":"EXTENSION","ISO image"),meta(language==="ar"?"الوصول":"BROWSER ACCESS",language==="ar"?"محلي فقط":"Local only"),meta(language==="ar"?"الملف الأصلي":"ORIGINAL IMAGE",language==="ar"?"لم يتم تعديله":"Not modified"));
    try{
      const sample=await file.slice(0,Math.min(file.size,64*1024)).arrayBuffer();
      const bytes=new Uint8Array(sample);const ascii=new TextDecoder("ascii");
      const signature=ascii.decode(bytes.slice(0,16));
      const iso=bytes.length>=6&&ascii.decode(bytes.slice(1,6))==="CD001";
      $("progressBar").style.width="100%";
      if(iso){
        $("analysisText").textContent=language==="ar"?"تم العثور على مؤشر ISO 9660. هذا فحص أولي وليس استخراجاً كاملاً لألعاب PS3.":"ISO 9660 descriptor detected. This is a preliminary check, not full PS3 extraction.";
        grid.append(meta(language==="ar"?"توقيع الترويسة":"HEADER SIGNATURE","CD001 detected"),meta(language==="ar"?"فحص الصيغة":"FORMAT CHECK","ISO 9660 descriptor"));
      }else{
        $("analysisText").textContent=language==="ar"?"لم يتم العثور على مؤشر ISO 9660 في العينة الأولى؛ تحليل UDF يحتاج إلى المحرك المخصص.":"No ISO 9660 descriptor found in the initial sample; UDF analysis requires the dedicated parser.";
        grid.append(meta(language==="ar"?"توقيع الترويسة":"HEADER SIGNATURE",signature.trim()||"No readable signature"),meta(language==="ar"?"فحص الصيغة":"FORMAT CHECK","UDF / other layout not parsed"));
      }
      const count=Number($("imageCount").textContent||0)+1;$("imageCount").textContent=String(count).padStart(2,"0");
      toast(language==="ar"?"اكتمل فحص بيانات الملف محلياً. محرك الاستخراج الكامل غير مفعّل بعد.":"Local file metadata inspected. Full extraction engine is not active yet.");
    }catch(err){$("analysisText").textContent=language==="ar"?"تعذر قراءة هذا الملف. حاول اختياره مجدداً.":"The browser could not read this file. Try selecting it again.";$("progressBar").style.width="0%";toast(language==="ar"?"تعذر فحص الملف المحدد.":"Could not inspect the selected file.");}
  }
  window.addEventListener("beforeunload",()=>{selectedFile=null;});
})();