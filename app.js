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
      workspace:"Workspace",overview:"Overview",isoAnalyzer:"ISO Analyzer",translationLab:"Translation Lab",gameProjects:"Game Projects",packageBuilder:"Package Builder",browserSpace:"Local workspace",browserSpaceDesc:"Your files stay on this device",localProcessing:"LOCAL PROCESSING",creatorWorkspace:"Creator workspace",heroOverline:"PLAYSTATION 3 LOCALIZATION STUDIO",heroTitle:"Bring your games<br><em>closer to Arabic.</em>",heroDesc:"One focused workspace to inspect game images, organize localization projects, and prepare a reliable PS3 package workflow.",startAnalysis:"Start game inspection",browseProjects:"Explore projects",heroFoot:"Workspace ready for your first game image",workspaceSnapshot:"WORKSPACE SNAPSHOT",overviewTitle:"Everything in one place",liveWorkspace:"LOCAL METRICS",projectsCount:"Projects",inspectedImages:"Images inspected",translatedStrings:"Strings translated",projectFoot:"Initial project in preparation",imageFoot:"Inspection sessions on this device",translationFoot:"Translation engine in development",engineStatus:"Engine status",foundation:"Foundation",inDevelopment:"IN DEVELOPMENT",engineFoot:"Interface runs locally",workflow:"WORKFLOW",startHere:"Where do we start?",inspectGame:"Inspect a game image",inspectDesc:"Check ISO file metadata and basic disc-layout indicators without changing the original file.",openAnalyzer:"Open ISO analyzer",prepareTranslation:"Prepare translation files",prepareDesc:"A dedicated space for importing text and reviewing Arabic while preserving file structure.",openTranslator:"Open translation lab",buildPackage:"Prepare a PS3 package",buildDesc:"A build pipeline awaiting validated formats and game processing tools.",viewBuilder:"View build status",workspaceProjects:"WORKSPACE PROJECTS",multiGame:"MULTI-GAME",projectWorkspaceDesc:"Create a separate workspace for every game, region, and version.",multiGameDesc:"Each game has its own independent project and settings",createProject:"Create project",gameTitleLabel:"Game title",titleIdLabel:"Game ID (optional)",regionLabel:"Region",regionUnknown:"Unknown",saveProject:"Save project",cancel:"Cancel",noProjects:"No projects yet. Create a project for any PS3 game.",editorAvailable:"EDITOR AVAILABLE",safeWorkflow:"SAFE WORKFLOW",integrityTitle:"Your original stays untouched.",integrityDesc:"The current inspection reads file data locally. It does not upload your files or modify their contents.",localOnly:"LOCAL READ ONLY",moduleOne:"MODULE 01 / GAME INSPECTION",analyzerTitle:"ISO <em>Analyzer</em>",analyzerDesc:"Select a game image to inspect its basic details and create a preliminary report.",localFileInput:"LOCAL FILE INPUT",dropTitle:"Drop your PS3 ISO here",dropDesc:"or choose a file from your device storage",chooseFile:"Choose ISO file",uploadPrivacy:"The file is never uploaded. A small sample is read in your browser.",whatWeCheck:"What do we inspect?",checkName:"File name and size",checkHeader:"Preliminary header signature",checkFormat:"ISO 9660 indicator when present",checkOriginal:"Original file integrity",limitedAnalysis:"Preliminary analysis",limitedDesc:"This check does not extract PS3 game contents or parse the complete UDF structure.",removeFile:"Remove file",readyInspection:"File selected. Ready for inspection.",formatSupport:"Format support status",formatSupportDesc:"This browser build checks file metadata and the ISO 9660 descriptor when present. Full UDF 2.50 traversal and game archive extraction require the dedicated processing engine.",moduleTwo:"MODULE 02 / LOCALIZATION",translatorTitle:"Translation <em>Lab</em>",translatorDesc:"A structured workspace for source strings, Arabic translation, and file review before integration.",plannedEngine:"ENGINE IN DEVELOPMENT",translatorComing:"Local translation editor is available",translatorComingDesc:"Import CSV, JSON or TXT, edit Arabic strings, validate placeholders and export CSV. Editing original game resources remains a separate future stage.",importTables:"Import text tables",importDesc:"Read formats with verified support.",bilingualEditing:"Bilingual editing",bilingualDesc:"View original and Arabic strings side by side.",safeExport:"Safe export",safeExportDesc:"Preserve identifiers and placeholders.",moduleThree:"MODULE 03 / PROJECT SPACE",projectsTitle:"Game <em>Projects</em>",projectsDesc:"Organize every title, region, source image, and translation revision in its own workspace.",yourProjects:"Game projects",multiGameDesc:"Each game has its own independent project and settings",waitingForAnalysis:"Waiting for game image analysis",analyzeGame:"Inspect game",projectNote:"Game files will not be modified before region, format, and translation compatibility are verified.",moduleFour:"MODULE 04 / OUTPUT PIPELINE",builderTitle:"Package <em>Builder</em>",builderDesc:"Prepare game files after analysis, modification, and validation are complete.",enginePending:"BUILD ENGINE PENDING",builderUnavailable:"PKG build engine is not enabled yet",builderUnavailableDesc:"A valid PS3 package requires verified input files, a compatible output layout, correct content metadata, and suitable build and licensing tools. This studio will not create a fake or incomplete PKG.",interfaceReady:"Interface",ready:"Ready",formatValidation:"Format validation",pkgGeneration:"PKG generation",pending:"Pending",footerTagline:"A dedicated workspace for PS3 game localization",editorTitle:"Translation editor",editorDesc:"Import CSV or JSON, edit strings, and export your translation.",importFile:"Import file",exportFile:"Export CSV",searchStrings:"Search strings or IDs",keyColumn:"KEY",sourceColumn:"SOURCE TEXT",arabicColumn:"ARABIC TRANSLATION",checkColumn:"PLACEHOLDER CHECK",emptyTranslations:"No strings yet. Import a CSV or JSON file to begin.",translationPrivacy:"Processing stays in your browser. Files are never uploaded. CSV, JSON and simple TXT are supported.",psarcTitle:"PSARC Archive Lab",psarcDesc:"Inspect an archive index or extract its files with the XP processor.",backendRequired:"BACKEND REQUIRED",processorUrlLabel:"Processor URL (Backend URL)",saveAddress:"Save address",processorUrlHint:"Enter your deployed FastAPI server base URL without an API path. No hosted processor is bundled yet.",choosePsarc:"Choose PSARC file",inspectPsarc:"Inspect index",extractPsarc:"Extract ZIP",noPsarcSelected:"No archive selected.",psarcWaiting:"Configure a processor URL and choose an archive.",psarcReport:"PSARC inspection report",psarcReportLimit:"Up to 5,000 rows are displayed; inspection does not mean every game resource can be localized.",psarcLimitations:"Current limits: PSARC v1.4, Zlib or Raw blocks only. Encrypted archives, LZMA and PSARC repacking are unsupported.",processorSaved:"Processor address saved.",processorMissing:"Enter a valid processor URL first.",psarcPickFirst:"Choose a .psarc archive first.",psarcWorking:"Processing archive…",psarcInspectDone:"Archive index received.",psarcExtractDone:"ZIP extraction completed and download started.",psarcError:"Processor request failed: ",psarcNetworkError:"Could not reach the processor. Check the URL, CORS settings and server status.",resourceScannerTitle:"Extracted Resource Scanner",resourceScannerDesc:"Choose the ZIP created by extraction to classify resources and parse only supported text formats.",chooseScanZip:"Choose ZIP to scan",scanZip:"Scan resources",exportScannedStrings:"Export strings CSV",noScanZip:"No ZIP selected for scanning.",scanZipWaiting:"You can scan a ZIP after extraction.",resourceReport:"Resource inventory",extractedTextPreview:"Extracted text preview",scannerLimits:"Only UTF-8 XML, JSON, TXT and CSV are parsed. Binary and proprietary formats are classified but not decoded.",scanZipWorking:"Scanning extracted ZIP…",scanZipDone:"Resource scan completed.",scanZipError:"Resource scan failed: ",noExtractedStrings:"No supported text strings were found.",scanFileCount:"files",scanTextCount:"strings",scanExportDone:"Text strings CSV exported.",psarcNoRows:"No file rows were returned.",psarcInspectLabel:"Index entries",psarcBytesLabel:"Expanded size",psarcCompressionLabel:"Compression",psarcTruncatedLabel:"Report truncated"
    }
  };
  let language = "ar";
  let selectedFile = null;
  const PROJECTS_KEY = "xp-ps3-arabic-studio.projects.v1";
  let projects = loadProjects();
  function loadProjects(){try{const value=JSON.parse(localStorage.getItem(PROJECTS_KEY)||"[]");return Array.isArray(value)?value.filter(p=>p&&typeof p.id==="string"&&typeof p.title==="string"):[]}catch{return[];}}
  function saveProjects(){try{localStorage.setItem(PROJECTS_KEY,JSON.stringify(projects));}catch{toast(tmsg("تعذر حفظ المشاريع محلياً. مساحة التخزين قد تكون ممتلئة.","Could not save projects locally. Browser storage may be full."));}}
  function renderProjects(){
    const list=$("projectList");if(!list)return;list.replaceChildren();
    $("projectCountLabel").textContent=projects.length+" / "+projects.length;
    $("projectCount").textContent=String(projects.length).padStart(2,"0");
    const title=$("featuredProjectTitle");if(title)title.textContent=projects.length?projects[projects.length-1].title:"XP PS3 PROJECTS";
    if(!projects.length){const empty=document.createElement("div");empty.className="project-empty";empty.textContent=tmsg("لا توجد مشاريع بعد. أنشئ مشروعك الأول لأي لعبة PS3.","No projects yet. Create a project for any PS3 game.");list.append(empty);return;}
    projects.forEach(project=>{
      const card=document.createElement("article");card.className="project-row";
      const cover=document.createElement("div");cover.className="project-cover";const mark=document.createElement("b");mark.textContent="PS3";cover.append(mark);
      const main=document.createElement("div");main.className="project-row-main";
      const meta=document.createElement("div");meta.className="project-row-meta";const status=document.createElement("span");status.className="project-label";status.textContent=tmsg("مشروع محلي","LOCAL PROJECT");const platform=document.createElement("span");platform.textContent="PLAYSTATION 3";meta.append(status,platform);
      const heading=document.createElement("h2");heading.textContent=project.title;
      const detail=document.createElement("p");detail.textContent=[project.titleId,project.region].filter(Boolean).join(" · ")||tmsg("لم تتم إضافة تفاصيل إضافية","No additional details");
      const progress=document.createElement("div");progress.className="project-progress";const bar=document.createElement("span");bar.style.width="0%";progress.append(bar);
      const note=document.createElement("small");note.textContent=tmsg("تم إنشاء مساحة المشروع. اربط ملف اللعبة عند بدء التحليل.","Project workspace created. Add a game image when inspection begins.");
      main.append(meta,heading,detail,progress,note);
      const actions=document.createElement("div");actions.className="project-row-actions";
      const inspect=document.createElement("button");inspect.className="project-open";inspect.type="button";inspect.textContent=tmsg("تحليل اللعبة","Inspect game");inspect.addEventListener("click",()=>{go("analyzer");});
      const remove=document.createElement("button");remove.className="project-remove";remove.type="button";remove.textContent=tmsg("حذف","Delete");remove.addEventListener("click",()=>{if(!confirm(tmsg("هل تريد حذف هذا المشروع؟","Delete this project?")))return;projects=projects.filter(p=>p.id!==project.id);saveProjects();renderProjects();});
      actions.append(inspect,remove);card.append(cover,main,actions);list.append(card);
    });
  }
  $("createProject").addEventListener("click",()=>{$("projectCreateForm").classList.remove("hidden");$("newProjectTitle").focus();});
  $("cancelProject").addEventListener("click",()=>{$("projectCreateForm").reset();$("projectCreateForm").classList.add("hidden");});
  $("projectCreateForm").addEventListener("submit",e=>{e.preventDefault();const title=$("newProjectTitle").value.trim();if(!title)return;const titleId=$("newProjectId").value.trim().toUpperCase();projects.push({id:Date.now().toString(36)+Math.random().toString(36).slice(2,7),title,titleId,region:$("newProjectRegion").value,createdAt:new Date().toISOString()});saveProjects();renderProjects();$("projectCreateForm").reset();$("projectCreateForm").classList.add("hidden");toast(tmsg("تم إنشاء مشروع اللعبة.","Game project created."));});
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
    document.title="XP PS3 Arabic Studio";
    renderProjects();
  }
  $("langToggle").addEventListener("click",()=>setLanguage(language==="ar"?"en":"ar"));
  $("mobileMenu").addEventListener("click",()=>document.body.classList.toggle("menu-open"));
  $("mobileScrim").addEventListener("click",()=>document.body.classList.remove("menu-open"));
  const PSARC_URL_KEY = "xp-ps3-arabic-studio.processor-url.v1";
  let psarcFile = null;
  let scanZipFile = null;
  let latestScanReport = null;
  let processorBaseUrl = localStorage.getItem(PSARC_URL_KEY) || "";
  $("processorUrl").value = processorBaseUrl;
  $("saveProcessorUrl").addEventListener("click",()=>{
    const raw=$("processorUrl").value.trim().replace(/\/+$/,"");
    if(!raw){processorBaseUrl="";localStorage.removeItem(PSARC_URL_KEY);$("psarcStatus").textContent=tmsg("تم مسح عنوان المعالج المحفوظ.","Saved processor address cleared.");updatePsarcButtons();return;}
    try{const parsed=new URL(raw);if(!["http:","https:"].includes(parsed.protocol))throw new Error("scheme");processorBaseUrl=parsed.origin+parsed.pathname.replace(/\/+$/,"");localStorage.setItem(PSARC_URL_KEY,processorBaseUrl);$("processorUrl").value=processorBaseUrl;$("psarcStatus").textContent=tmsg("تم حفظ عنوان المعالج على هذا الجهاز.","Processor URL saved on this device.");}
    catch{toast(tmsg("أدخل عنوان HTTP أو HTTPS صالحاً.","Enter a valid HTTP or HTTPS URL."));}
    updatePsarcButtons();
  });
  $("processorUrl").addEventListener("input",updatePsarcButtons);
  $("choosePsarc").addEventListener("click",()=>$("psarcInput").click());
  $("psarcInput").addEventListener("change",e=>{
    const file=e.target.files&&e.target.files[0];if(!file)return;
    if(!file.name.toLowerCase().endsWith(".psarc")){toast(tmsg("اختر ملفاً بامتداد PSARC.","Choose a .psarc file."));e.target.value="";return;}
    psarcFile=file;$("psarcSelected").textContent=file.name+" · "+fmtBytes(file.size);$("psarcStatus").textContent=tmsg("تم اختيار الأرشيف. احفظ عنوان المعالج للمتابعة.","Archive selected. Save the processor URL to continue.");updatePsarcButtons();
  });
  function updatePsarcButtons(){
    const configured=!!processorBaseUrl && $("processorUrl").value.trim().replace(/\\/+$/,"")===processorBaseUrl;
    $("inspectPsarc").disabled=!(configured&&psarcFile);
    $("extractPsarc").disabled=!(configured&&psarcFile);
    $("scanZip").disabled=!(configured&&scanZipFile);
    $("exportScannedStrings").disabled=!(latestScanReport&&latestScanReport.text_strings&&latestScanReport.text_strings.length);
  }
  function psarcEndpoint(path){return processorBaseUrl.replace(/\/+$/,"")+"/api/v1/"+path;}
  async function psarcRequest(path){
    if(!processorBaseUrl){toast(tmsg("أدخل عنوان المعالج واحفظه أولاً.","Enter and save the processor URL first."));return;}
    if(!psarcFile){toast(tmsg("اختر ملف PSARC أولاً.","Choose a PSARC archive first."));return;}
    const status=$("psarcStatus");status.textContent=tmsg("جارٍ رفع الأرشيف ومعالجته…","Uploading and processing archive…");
    $("inspectPsarc").disabled=true;$("extractPsarc").disabled=true;$("choosePsarc").disabled=true;
    try{
      const form=new FormData();form.append("file",psarcFile,psarcFile.name);
      const response=await fetch(psarcEndpoint(path),{method:"POST",body:form});
      if(!response.ok){let detail="HTTP "+response.status;try{const body=await response.json();detail=body.detail||detail;}catch{}throw new Error(detail);}
      if(path==="inspect-psarc"){
        const report=await response.json();renderPsarcReport(report);
        status.textContent=tmsg("وصل تقرير فهرس الأرشيف.","Archive index report received.");
      }else{
        const blob=await response.blob();const disposition=response.headers.get("Content-Disposition")||"";
        const match=disposition.match(/filename="?([^";]+)"?/i);
        const filename=match?match[1]:psarcFile.name.replace(/\.psarc$/i,"")+".extracted.zip";
        const url=URL.createObjectURL(blob);const link=document.createElement("a");link.href=url;link.download=filename;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
        status.textContent=tmsg("اكتمل الاستخراج وبدأ تنزيل ZIP.","Extraction completed and ZIP download started.");
      }
    }catch(error){
      status.textContent=tmsg("تعذر تنفيذ الطلب: ","Request failed: ")+(error.message||"Unknown error");
      if(error instanceof TypeError)status.textContent=tmsg("تعذر الوصول إلى المعالج. تحقق من العنوان وإعدادات CORS وحالة الخادم.","Could not reach the processor. Check URL, CORS settings and server status.");
    }finally{$("choosePsarc").disabled=false;updatePsarcButtons();}
  }
  function renderPsarcReport(report){
    const rows=Array.isArray(report.files)?report.files:[];
    $("psarcSummary").textContent=[report.entry_count+" "+tmsg("ملف","files"),report.compression||"—",report.uncompressed_bytes!=null?fmtBytes(report.uncompressed_bytes):""].filter(Boolean).join(" · ");
    const body=$("psarcRows");body.replaceChildren();
    rows.forEach(row=>{
      const tr=document.createElement("tr");
      [row.file_id??"—",row.path??"—",fmtBytes(Number(row.size||0)),row.compressed_blocks??"—"].forEach(value=>{const td=document.createElement("td");td.textContent=String(value);tr.append(td);});
      body.append(tr);
    });
    if(!rows.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=4;td.textContent=tmsg("لم يتم إرجاع صفوف ملفات.","No file rows were returned.");tr.append(td);body.append(tr);}
    $("psarcResults").classList.remove("hidden");
    if(report.files_truncated)$("psarcSummary").textContent+=" · "+tmsg("التقرير مختصر","report truncated");
  }
  $("chooseScanZip").addEventListener("click",()=>$("scanZipInput").click());
  $("scanZipInput").addEventListener("change",e=>{
    const file=e.target.files&&e.target.files[0];if(!file)return;
    if(!file.name.toLowerCase().endsWith(".zip")){toast(tmsg("اختر ملف ZIP صالحاً.","Choose a valid ZIP file."));e.target.value="";return;}
    scanZipFile=file;$("scanZipSelected").textContent=file.name+" · "+fmtBytes(file.size);$("scanZipStatus").textContent=tmsg("تم اختيار ملف ZIP.","ZIP file selected.");updatePsarcButtons();
  });
  async function scanZipRequest(){
    if(!processorBaseUrl||!scanZipFile){toast(tmsg("احفظ عنوان المعالج واختر ZIP أولاً.","Save the processor URL and choose a ZIP first."));return;}
    $("scanZipStatus").textContent=tmsg("جارٍ فحص الموارد…","Scanning resources…");$("scanZip").disabled=true;$("chooseScanZip").disabled=true;
    try{
      const form=new FormData();form.append("file",scanZipFile,scanZipFile.name);
      const response=await fetch(psarcEndpoint("scan-psarc-zip"),{method:"POST",body:form});
      if(!response.ok){let detail="HTTP "+response.status;try{const body=await response.json();detail=body.detail||detail;}catch{}throw new Error(detail);}
      latestScanReport=await response.json();renderResourceScan(latestScanReport);
      $("scanZipStatus").textContent=tmsg("اكتمل فحص الموارد.","Resource scan completed.");
    }catch(error){$("scanZipStatus").textContent=tmsg("فشل فحص الموارد: ","Resource scan failed: ")+(error.message||"Unknown error");if(error instanceof TypeError)$("scanZipStatus").textContent=tmsg("تعذر الوصول إلى المعالج. تحقق من CORS وحالة الخادم.","Could not reach processor. Check CORS and server status.");}
    finally{$("chooseScanZip").disabled=false;updatePsarcButtons();}
  }
  function renderResourceScan(report){
    const counts=report.category_counts||{};
    $("scanSummary").textContent=Object.entries(counts).map(([key,value])=>key+": "+value).join(" · ")+" · "+report.file_count+" "+tmsg("ملف","files");
    const body=$("scanResourceRows");body.replaceChildren();
    (report.resource_rows||[]).forEach(row=>{
      const tr=document.createElement("tr");
      [row.category,row.path,fmtBytes(Number(row.size||0)),row.text_status].forEach(value=>{const td=document.createElement("td");td.textContent=String(value??"—");tr.append(td);});
      body.append(tr);
    });
    const strings=report.text_strings||[];$("scanStringSummary").textContent=report.text_strings_total+" "+tmsg("نص","strings");
    const textBody=$("scanTextRows");textBody.replaceChildren();
    strings.forEach(row=>{const tr=document.createElement("tr");[row.path,row.key,row.text].forEach(value=>{const td=document.createElement("td");td.textContent=String(value??"");tr.append(td);});textBody.append(tr);});
    if(!strings.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=3;td.textContent=tmsg("لم يتم العثور على نصوص مدعومة.","No supported text strings found.");tr.append(td);textBody.append(tr);}
    $("scanResults").classList.remove("hidden");updatePsarcButtons();
  }
  $("scanZip").addEventListener("click",scanZipRequest);
  $("exportScannedStrings").addEventListener("click",()=>{
    const rows=latestScanReport?.text_strings||[];if(!rows.length)return;
    const quote=value=>'"'+String(value??"").replace(/"/g,'""')+'"';
    const csv=["resource,key,text",...rows.map(row=>[row.path,row.key,row.text].map(quote).join(","))].join("\\r\\n");
    const url=URL.createObjectURL(new Blob(["\\uFEFF"+csv],{type:"text/csv;charset=utf-8"}));
    const link=document.createElement("a");link.href=url;link.download="xp-ps3-extracted-strings.csv";link.click();URL.revokeObjectURL(url);
    toast(tmsg("تم تصدير النصوص إلى CSV.","Text strings exported to CSV."));
  });
  $("inspectPsarc").addEventListener("click",()=>psarcRequest("inspect-psarc"));
  $("extractPsarc").addEventListener("click",()=>psarcRequest("extract-psarc"));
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

  let translationRows=[];
  const tmsg=(ar,en)=>language==="ar"?ar:en;
  function parseTranslationCSV(input){
    const out=[];let row=[],cell="",quoted=false;
    for(let i=0;i<input.length;i++){const c=input[i],n=input[i+1];
      if(c==='"'&&quoted&&n==='"'){cell+='"';i++;}
      else if(c==='"')quoted=!quoted;
      else if(c===","&&!quoted){row.push(cell);cell="";}
      else if((c==="\n"||c==="\r")&&!quoted){if(c==="\r"&&n==="\n")i++;row.push(cell);if(row.some(v=>v.trim()))out.push(row);row=[];cell="";}
      else cell+=c;
    }
    row.push(cell);if(row.some(v=>v.trim()))out.push(row);return out;
  }
  function normalizeTranslationFile(input,filename){
    input=input.replace(/^\uFEFF/,"");
    const ext=filename.toLowerCase().split(".").pop();let rows=[];
    if(ext==="json"){
      const obj=JSON.parse(input),list=Array.isArray(obj)?obj:(obj.strings||obj.entries||obj.items||[]);
      if(!Array.isArray(list))throw Error("JSON array expected");
      rows=list.map((x,i)=>({key:String(x.key??x.id??i+1),source:String(x.source??x.original??x.text??""),translation:String(x.translation??x.translated??x.ar??"")}));
    }else if(ext==="txt"){
      rows=input.split(/\r?\n/).filter(x=>x.trim()).map((source,i)=>({key:String(i+1),source,translation:""}));
    }else{
      const matrix=parseTranslationCSV(input);if(!matrix.length)return [];
      const h=matrix.shift().map(x=>x.trim().toLowerCase());
      const idx=names=>h.findIndex(x=>names.includes(x));
      const ki=idx(["key","id","identifier"]),si=idx(["source","original","text","english","en"]),ai=idx(["translation","translated","arabic","ar"]);
      rows=matrix.map((r,i)=>({key:r[ki>=0?ki:0]||String(i+1),source:r[si>=0?si:(ki===0?1:0)]||"",translation:r[ai>=0?ai:""]||""}));
    }
    return rows.filter(x=>x.source||x.key);
  }
  function markerList(s){return (s.match(/\\{[^{}]+\\}|%[0-9$]*[sdif]|<[^>]+>|\\[[A-Z0-9_]+\\]/g)||[]).sort();}
  function updateTranslationStatus(cell,row){
    const good=JSON.stringify(markerList(row.source))===JSON.stringify(markerList(row.translation));
    cell.className="integrity "+(good?"good":"warn");
    cell.textContent=good?tmsg("سليم","OK"):tmsg("تحقق من المتغيرات","Check markers");
    cell.title=good?"":tmsg("حافظ على عناصر النص الأصلي: ","Preserve source markers: ")+markerList(row.source).join(" ");
  }
  function updateTranslationCount(){
    const done=translationRows.filter(x=>x.translation.trim()).length;
    $("translationStats").textContent=language==="ar"?translationRows.length+" نص · "+done+" مترجم":translationRows.length+" strings · "+done+" translated";
    $("exportTranslations").disabled=!translationRows.length;
    const metric=document.querySelector('[data-i18n="translatedStrings"]')?.parentElement?.parentElement?.querySelector(".metric-value");
    if(metric)metric.textContent=String(done).padStart(2,"0");
  }
  function renderTranslationRows(){
    const body=$("translationRows"),q=$("translationSearch").value.toLowerCase();body.replaceChildren();
    const visible=translationRows.map((r,i)=>({...r,index:i})).filter(r=>(r.key+" "+r.source+" "+r.translation).toLowerCase().includes(q));
    if(!visible.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=4;td.className="empty-translations";td.textContent=translationRows.length?tmsg("لا توجد نتائج مطابقة.","No matching strings."):tmsg("لا توجد نصوص بعد. ابدأ باستيراد ملف CSV أو JSON.","No strings yet. Import CSV or JSON to begin.");tr.append(td);body.append(tr);}
    visible.forEach(row=>{
      const tr=document.createElement("tr"),key=document.createElement("td"),src=document.createElement("td"),target=document.createElement("td"),check=document.createElement("td");
      key.textContent=row.key;src.className="source-cell";src.textContent=row.source;
      const area=document.createElement("textarea");area.dir="auto";area.value=row.translation;area.setAttribute("aria-label","Arabic translation "+row.key);
      area.addEventListener("input",()=>{translationRows[row.index].translation=area.value;updateTranslationStatus(check,translationRows[row.index]);updateTranslationCount();});
      target.append(area);updateTranslationStatus(check,row);tr.append(key,src,target,check);body.append(tr);
    });updateTranslationCount();
  }
  $("importTranslations").addEventListener("click",()=>$("translationInput").click());
  $("translationInput").addEventListener("change",async e=>{
    const file=e.target.files&&e.target.files[0];if(!file)return;
    try{translationRows=normalizeTranslationFile(await file.text(),file.name);renderTranslationRows();toast(tmsg("تم استيراد "+translationRows.length+" نص.","Imported "+translationRows.length+" strings."));}
    catch(err){toast(tmsg("تعذر قراءة الملف: ","Could not read file: ")+(err.message||"Invalid format"));}
    e.target.value="";
  });
  $("translationSearch").addEventListener("input",renderTranslationRows);
  $("exportTranslations").addEventListener("click",()=>{
    const q=v=>'"'+String(v??"").replace(/"/g,'""')+'"';
    const csv=["key,source,translation",...translationRows.map(r=>[r.key,r.source,r.translation].map(q).join(","))].join("\r\n");
    const url=URL.createObjectURL(new Blob(["\uFEFF"+csv],{type:"text/csv;charset=utf-8"}));
    const link=document.createElement("a");link.href=url;link.download="xp-ps3-arabic-translations.csv";link.click();URL.revokeObjectURL(url);
    toast(tmsg("تم تجهيز ملف CSV.","CSV export prepared."));
  });

  renderProjects();
  window.addEventListener("beforeunload",()=>{selectedFile=null;});
})();