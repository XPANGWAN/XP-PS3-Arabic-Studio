import { useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { parseSfo } from "./engines/sfo";
import { inspectPsarc, extractPsarcFile, rebuildPsarc } from "./engines/psarc";
import { inspectIso9660, extractIso9660File, extractIso9660Files } from "./engines/iso9660";
import { inspectUdf, extractUdfFile, type UdfItem } from "./engines/udf";
import { buildDebugGameDataPatchPkg } from "./engines/pkg";
import {
  Activity, Archive, ArrowDownToLine, ArrowUpFromLine, BookOpen, Check,
  ChevronLeft, CircleHelp, FileJson, FileText, FolderKanban,
  Files, Gamepad2, HardDrive, Languages, LayoutDashboard, Menu, Package, Plus, Search,
  ShieldCheck, Sparkles, Trash2, Upload, X
} from "lucide-react";

type Entry = { id: string; source: string; translated: string; note: string; srt?: { index: string; timecode: string } };
type TextEncoding = "utf-8" | "utf-16le" | "utf-16be";
type ResourceEncoding = TextEncoding | "binary-base64";
type GameResource = { id: string; path: string; content: string; encoding?: ResourceEncoding; bom?: boolean };
const decodeTextBytes = (buffer: ArrayBuffer): { content: string; encoding: TextEncoding; bom: boolean } | null => {
  const bytes = new Uint8Array(buffer);
  let encoding: TextEncoding = "utf-8", bom = false, offset = 0;
  if (bytes.length >= 3 && bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) { bom = true; offset = 3; }
  else if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) { encoding = "utf-16le"; bom = true; offset = 2; }
  else if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) { encoding = "utf-16be"; bom = true; offset = 2; }
  try { return { content: new TextDecoder(encoding, { fatal: true }).decode(bytes.subarray(offset)), encoding, bom }; }
  catch { return null; }
};
const readTextFile = async (file: File): Promise<string> => {
  const decoded = decodeTextBytes(await file.arrayBuffer());
  if (!decoded) throw new Error("encoding");
  return decoded.content;
};
const encodeTextBytes = (resource: GameResource): Uint8Array => {
  const encoding = resource.encoding === "utf-16le" || resource.encoding === "utf-16be" ? resource.encoding : "utf-8";
  let body: Uint8Array;
  if (encoding === "utf-8") body = new TextEncoder().encode(resource.content);
  else {
    body = new Uint8Array(resource.content.length * 2);
    for (let i = 0; i < resource.content.length; i++) {
      const code = resource.content.charCodeAt(i);
      if (encoding === "utf-16le") { body[i * 2] = code & 255; body[i * 2 + 1] = code >>> 8; }
      else { body[i * 2] = code >>> 8; body[i * 2 + 1] = code & 255; }
    }
  }
  if (!resource.bom) return body;
  const prefix = encoding === "utf-8" ? [0xef,0xbb,0xbf] : encoding === "utf-16le" ? [0xff,0xfe] : [0xfe,0xff];
  const output = new Uint8Array(prefix.length + body.length);
  output.set(prefix); output.set(body, prefix.length);
  return output;
};
const bytesToBase64 = (bytes: Uint8Array): string => {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(offset, Math.min(offset + 0x8000, bytes.length)));
  }
  return btoa(binary);
};
const base64ToBytes = (value: string): Uint8Array => {
  const binary = atob(value);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
};
const encodeResourceBytes = (resource: GameResource): Uint8Array => {
  if (resource.encoding !== "binary-base64") return encodeTextBytes(resource);
  try { return base64ToBytes(resource.content); }
  catch { return new Uint8Array(0); }
};
type DiscFileItem = { path: string; size: number };
type PsarcFileItem = { path: string; size: number; blocks: number };
type DiscDirectoryEntry = { name: string; is_directory?: boolean; is_deleted?: boolean; is_parent?: boolean; child_file_entry_status?: string; file_entry?: { file_type?: number; information_length?: number }; children?: DiscDirectoryEntry[] };
const flattenDiscFiles = (entries: DiscDirectoryEntry[], prefix = ""): DiscFileItem[] => entries.flatMap(item => { const path = prefix ? prefix + "/" + item.name : item.name; const own = !item.is_directory && !item.is_deleted && !item.is_parent && item.child_file_entry_status === "parsed" && item.file_entry?.file_type === 5 ? [{ path, size: item.file_entry.information_length || 0 }] : []; return own.concat(flattenDiscFiles(item.children || [], path)); });
const isPkgResourcePath = (value: string): boolean => {
  const hasDiscPrefix = value.slice(0, 9).toLowerCase() === "ps3_game/";
  const path = hasDiscPrefix ? value.slice(9) : value;
  const parts = path.split("/");
  const filename = (parts[parts.length - 1] || "").toLowerCase();
  return parts.length >= 2 && parts[0].toLowerCase() === "usrdir" &&
    parts.every(part => !!part && part !== "." && part !== ".." && !part.includes(String.fromCharCode(92))) &&
    filename !== "eboot.bin" && !/\.(self|sprx|edat|rap|rif|pkg|iso|elf|dll|so)$/i.test(filename);
};
type Project = {
  id: string; name: string; titleId: string; region: string; version: string;
  createdAt: string; entries: Entry[]; resources?: GameResource[];
};
type Page = "dashboard" | "projects" | "translation" | "resources" | "psarc" | "package" | "inspector" | "about";
const STORAGE_KEY = "xp-ps3-studio.projects.v1";
const uid = () => crypto.randomUUID();
const parseCsv = (input: string): string[][] => {
  const rows: string[][] = [];
  let row: string[] = [], field = "", quoted = false;
  for (let i = 0; i < input.length; i++) {
    const ch = input[i];
    if (quoted) {
      if (ch === '"' && input[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"' && field.length === 0) quoted = true;
    else if (ch === ",") { row.push(field); field = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && input[i + 1] === "\n") i++;
      row.push(field); field = "";
      if (row.some(cell => cell.length)) rows.push(row);
      row = [];
    } else field += ch;
  }
  if (quoted) throw new Error("CSV يحتوي على علامة اقتباس غير مغلقة.");
  row.push(field);
  if (row.some(cell => cell.length)) rows.push(row);
  return rows;
};
const parsePoString = (value: string): string => {
  try { return JSON.parse(value); } catch { throw new Error("po-string"); }
};
const parsePo = (input: string): Entry[] => {
  const entries: Entry[] = [];
  let source = "", translated = "", field: "msgid" | "msgstr" | null = null;
  const flush = () => {
    if (source.trim()) entries.push({ id: uid(), source, translated, note: "" });
    source = ""; translated = ""; field = null;
  };
  for (const rawLine of input.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").split("\n")) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    if (line.startsWith("msgid_plural ")) { source = ""; translated = ""; field = null; continue; }
    const directive = /^(msgid|msgstr)(?:\[\d+\])?\s+("(?:\\\\.|[^"\\\\])*")$/.exec(line);
    if (directive) {
      if (directive[1] === "msgid") {
        if (field !== null || source || translated) flush();
        field = "msgid"; source = parsePoString(directive[2]);
      } else if (field !== null) {
        field = "msgstr"; translated = parsePoString(directive[2]);
      }
      continue;
    }
    if (line.startsWith('"') && field) {
      const value = parsePoString(line);
      if (field === "msgid") source += value;
      else translated += value;
    }
  }
  flush();
  return entries;
};
const escapePo = (value: string): string => JSON.stringify(value).replace(/\\u([0-9a-f]{4})/gi, "\\u$1");
const csvQuote = (value: string) => '"' + value.replace(/"/g, '""') + '"';
const hasMatchingTokens = (source: string, translated: string) => {
  const pattern = /%(?:\d+\$)?[sdif]|\{[A-Za-z0-9_.-]+\}/g;
  const tokens = (value: string) => [...(value.match(pattern) || [])].sort().join("|");
  return tokens(source) === tokens(translated);
};

const safeGetItem = (key: string): string | null => {
  try { return localStorage.getItem(key); } catch { return null; }
};
const safeSetItem = (key: string, value: string): boolean => {
  try { localStorage.setItem(key, value); return true; } catch { return false; }
};
const loadProjects = (): Project[] => {
  try {
    const value: unknown = JSON.parse(safeGetItem(STORAGE_KEY) || "[]");
    if (!Array.isArray(value)) return [];
    return value.filter((item): item is Project =>
      !!item && typeof item === "object" &&
      typeof item.id === "string" && typeof item.name === "string" &&
      Array.isArray(item.entries)
    ).map(item => ({
      id: item.id || uid(),
      name: item.name,
      titleId: typeof item.titleId === "string" ? item.titleId : "",
      region: typeof item.region === "string" ? item.region : "غير محدد",
      version: typeof item.version === "string" ? item.version : "1.00",
      createdAt: typeof item.createdAt === "string" ? item.createdAt : new Date().toISOString(),
      resources: Array.isArray(item.resources) ? item.resources.filter((resource: unknown) => !!resource && typeof resource === "object" && typeof (resource as GameResource).path === "string" && typeof (resource as GameResource).content === "string").map((resource: GameResource) => ({ id: typeof resource.id === "string" ? resource.id : uid(), path: resource.path, content: resource.content, encoding: ["utf-8","utf-16le","utf-16be","binary-base64"].includes(resource.encoding || "") ? resource.encoding : "utf-8", bom: resource.bom === true })) : [],
      entries: item.entries.filter((entry: unknown) =>
        !!entry && typeof entry === "object" &&
        typeof (entry as Entry).source === "string"
      ).map((entry: Entry) => ({
        id: typeof entry.id === "string" ? entry.id : uid(),
        source: entry.source,
        translated: typeof entry.translated === "string" ? entry.translated : "",
        note: typeof entry.note === "string" ? entry.note : "",
        srt: entry.srt && typeof entry.srt.index === "string" && typeof entry.srt.timecode === "string" ? { index: entry.srt.index, timecode: entry.srt.timecode } : undefined
      }))
    }));
  } catch { return []; }
};
const blankProject = (): Project => ({
  id: uid(), name: "مشروع لعبة جديد", titleId: "", region: "غير محدد", version: "1.00",
  createdAt: new Date().toISOString(), entries: []
});
const nav: { id: Page; label: string; icon: typeof LayoutDashboard }[] = [
  { id: "dashboard", label: "لوحة التحكم", icon: LayoutDashboard },
  { id: "projects", label: "مشاريع الألعاب", icon: FolderKanban },
  { id: "translation", label: "استوديو الترجمة", icon: Languages },
  { id: "resources", label: "ملفات اللعبة", icon: Files },
  { id: "psarc", label: "أرشيف PSARC", icon: Archive },
  { id: "package", label: "إنشاء PKG", icon: Package },
  { id: "inspector", label: "فاحص الملفات", icon: FileJson },
  { id: "about", label: "حول الاستوديو", icon: CircleHelp }
];

export default function App() {
  const [page, setPage] = useState<Page>("dashboard");
  const [projects, setProjects] = useState<Project[]>(loadProjects);
  const [activeId, setActiveId] = useState<string>(() => projects[0]?.id || "");
  const [query, setQuery] = useState("");
  const [entryQuery, setEntryQuery] = useState("");
  const [entryFilter, setEntryFilter] = useState<"all" | "missing" | "complete" | "tokens">("all");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [draftName, setDraftName] = useState("");
  const [draftTitle, setDraftTitle] = useState("");
  const [notice, setNotice] = useState("");
  const [inspect, setInspect] = useState<{name:string; size:number; type:string; result:string} | null>(null);
  const [discFile, setDiscFile] = useState<File | null>(null);
  const [discEntries, setDiscEntries] = useState<DiscFileItem[]>([]);
  const [extractingPath, setExtractingPath] = useState("");
  const [bulkExtracting, setBulkExtracting] = useState(false);
  const [packageBuilding, setPackageBuilding] = useState(false);
  const [psarcFile, setPsarcFile] = useState<File | null>(null);
  const [psarcPath, setPsarcPath] = useState("");
  const [psarcEntries, setPsarcEntries] = useState<PsarcFileItem[]>([]);
  const [psarcExtractingPath, setPsarcExtractingPath] = useState("");
  const [psarcRebuilding, setPsarcRebuilding] = useState(false);
  const [rebuiltPsarcFile, setRebuiltPsarcFile] = useState<File | null>(null);
  const [rebuiltPsarcPath, setRebuiltPsarcPath] = useState("");
  const [rebuiltPsarcProjectId, setRebuiltPsarcProjectId] = useState("");
  const [apiBase, setApiBase] = useState(() => safeGetItem("xp-ps3-studio.api-base") || "");
  const [apiKey, setApiKey] = useState(() => safeGetItem("xp-ps3-studio.api-key") || "");
  const fileRef = useRef<HTMLInputElement>(null);
  const translationImportRef = useRef<HTMLInputElement>(null);
  const resourcesInputRef = useRef<HTMLInputElement>(null);
  const psarcInputRef = useRef<HTMLInputElement>(null);
  const [pendingImport, setPendingImport] = useState<{ name: string; projectId: string; entries: Entry[] } | null>(null);
  const [sourceText, setSourceText] = useState("");
  const [translatedText, setTranslatedText] = useState("");
  const active = projects.find(p => p.id === activeId) || projects[0] || null;
  const apiFetch = (url: string, init: RequestInit = {}) => {
    const headers = new Headers(init.headers);
    if (apiKey.trim()) headers.set("Authorization", "Bearer " + apiKey.trim());
    return fetch(url, { ...init, headers });
  };

  const save = (next: Project[]) => {
    setProjects(next);
    if (!safeSetItem(STORAGE_KEY, JSON.stringify(next))) {
      setNotice("تعذر الحفظ في مساحة المتصفح. صدّر نسخة JSON من مشاريعك قبل إغلاق الصفحة.");
    }
  };
  const updateActive = (patch: Partial<Project>) => {
    if (!active) return;
    save(projects.map(p => p.id === active.id ? { ...p, ...patch } : p));
  };
  const filtered = useMemo(() => projects.filter(p => (p.name + " " + p.titleId).toLowerCase().includes(query.toLowerCase())), [projects, query]);
  const translationStats = useMemo(() => {
    const entries = active?.entries || [];
    return {
      total: entries.length,
      complete: entries.filter(e => e.translated.trim().length > 0).length,
      missing: entries.filter(e => !e.translated.trim()).length,
      tokenIssues: entries.filter(e => !hasMatchingTokens(e.source, e.translated)).length
    };
  }, [active]);
  const visibleEntries = useMemo(() => {
    const needle = entryQuery.trim().toLocaleLowerCase();
    return (active?.entries || []).filter(entry => {
      const matchesQuery = !needle || (entry.source + " " + entry.translated + " " + entry.note).toLocaleLowerCase().includes(needle);
      const matchesFilter = entryFilter === "all" ||
        (entryFilter === "missing" && !entry.translated.trim()) ||
        (entryFilter === "complete" && !!entry.translated.trim()) ||
        (entryFilter === "tokens" && !hasMatchingTokens(entry.source, entry.translated));
      return matchesQuery && matchesFilter;
    });
  }, [active, entryQuery, entryFilter]);
  const createProject = () => {
    const p = { ...blankProject(), name: draftName.trim() || "مشروع لعبة جديد", titleId: draftTitle.trim().toUpperCase() };
    save([p, ...projects]); setActiveId(p.id); setDraftName(""); setDraftTitle(""); setShowCreate(false); setPage("projects");
  };
  const addEntry = () => {
    if (!active || !sourceText.trim()) return;
    updateActive({ entries: [...active.entries, { id: uid(), source: sourceText, translated: translatedText, note: "" }] });
    setSourceText(""); setTranslatedText("");
  };
  const updateEntry = (id: string, patch: Partial<Entry>) => {
    if (!active) return;
    updateActive({ entries: active.entries.map(e => e.id === id ? { ...e, ...patch } : e) });
  };
  const exportProject = () => {
    if (!active) return;
    const blob = new Blob([JSON.stringify(active, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob); const a = document.createElement("a");
    a.href = url; a.download = (active.titleId || "xp-project") + "-translation.json"; a.click(); URL.revokeObjectURL(url);
  };
  const exportCsv = () => {
    if (!active) return;
    const rows = [["source", "translated", "note"], ...active.entries.map(e => [e.source, e.translated, e.note || ""])];
    const csv = "\uFEFF" + rows.map(row => row.map(csvQuote).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a"); a.href = url; a.download = (active.titleId || "xp-project") + "-translation.csv"; a.click(); URL.revokeObjectURL(url);
  };
  const downloadText = (content: string, filename: string, type = "text/plain;charset=utf-8") => {
    const blob = new Blob(["\uFEFF", content], { type });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const exportTranslatedTxt = () => {
    if (!active) return;
    downloadText(active.entries.map(entry => entry.translated || entry.source).join("\r\n"), (active.titleId || "xp-project") + "-arabic.txt");
  };
  const exportPo = () => {
    if (!active) return;
    const header = 'msgid ""\\nmsgstr ""\\n"Content-Type: text/plain; charset=UTF-8\\n"\\n"Content-Transfer-Encoding: 8bit\\n"\\n"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\\n';
    const body = active.entries.map(entry => "msgid " + escapePo(entry.source) + "\\nmsgstr " + escapePo(entry.translated) + "\\n").join("\\n");
    downloadText(header + body, (active.titleId || "xp-project") + "-ar.po", "text/x-gettext-translation;charset=utf-8");
  };
  const exportSrt = () => {
    if (!active) return;
    const entries = active.entries.filter(entry => entry.srt);
    if (!entries.length) { setNotice("لا توجد مقاطع SRT في هذا المشروع."); return; }
    const content = entries.map(entry => entry.srt!.index + "\r\n" + entry.srt!.timecode + "\r\n" + (entry.translated || entry.source)).join("\r\n\r\n") + "\r\n";
    downloadText(content, (active.titleId || "xp-project") + "-arabic.srt", "application/x-subrip;charset=utf-8");
  };
  const stageImport = (fileName: string, imported: Entry[]) => {
    if (!active) return;
    if (!imported.length) throw new Error("empty");
    if (active.entries.length + imported.length > 10000) throw new Error("limit");
    setPendingImport({ name: fileName, projectId: active.id, entries: imported });
    setNotice("تمت قراءة الملف. راجع المعاينة قبل إضافة النصوص إلى المشروع.");
  };
  const confirmPendingImport = () => {
    if (!pendingImport) return;
    const target = projects.find(project => project.id === pendingImport.projectId);
    if (!target) {
      setPendingImport(null);
      setNotice("المشروع الذي اخترته سابقاً لم يعد موجوداً. أعد اختيار الملف.");
      return;
    }
    if (target.entries.length + pendingImport.entries.length > 10000) {
      setNotice("تجاوز عدد المقاطع الحد المسموح به لهذا المشروع.");
      return;
    }
    save(projects.map(project => project.id === target.id
      ? { ...project, entries: [...project.entries, ...pendingImport.entries] }
      : project));
    setActiveId(target.id);
    setPage("translation");
    setNotice("تمت إضافة " + pendingImport.entries.length + " مقطعاً من " + pendingImport.name + ".");
    setPendingImport(null);
  };
  const importTextLines = async (file: File) => {
    if (!active) return;
    try {
      if (file.size > 5 * 1024 * 1024) throw new Error("large");
      const raw = await readTextFile(file);
      let imported: Entry[] = [];
      if (file.name.toLowerCase().endsWith(".po")) {
        imported = parsePo(raw);
        stageImport(file.name, imported);
        return;
      }
      if (file.name.toLowerCase().endsWith(".srt")) {
        const normalized = raw.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
        const blocks = normalized.split(/\n[ \t]*\n+/).map(block => block.trim()).filter(Boolean);
        imported = blocks.map((block, blockIndex): Entry | null => {
          const lines = block.split("\n");
          const timeIndex = lines.findIndex(line => /^\s*\d{2}:\d{2}:\d{2}[,.]\d{3}\s+-->\s+\d{2}:\d{2}:\d{2}[,.]\d{3}(?:\s+.*)?$/.test(line));
          if (timeIndex < 0 || timeIndex === lines.length - 1) return null;
          const index = timeIndex > 0 && /^\s*\d+\s*$/.test(lines[timeIndex - 1]) ? lines[timeIndex - 1].trim() : String(blockIndex + 1);
          const source = lines.slice(timeIndex + 1).join("\n").trim();
          return source ? { id: uid(), source, translated: "", note: "", srt: { index, timecode: lines[timeIndex].trim() } } : null;
        }).filter((entry): entry is Entry => entry !== null);
        stageImport(file.name, imported);
        return;
      }
      if (file.name.toLowerCase().endsWith(".json")) {
        const parsed: unknown = JSON.parse(raw.replace(/^\\uFEFF/, ""));
        const rows = Array.isArray(parsed) ? parsed : parsed && typeof parsed === "object" && Array.isArray((parsed as { entries?: unknown }).entries) ? (parsed as { entries: unknown[] }).entries : [];
        imported = rows.map((row): Entry | null => {
          if (typeof row === "string" && row.trim()) return { id: uid(), source: row, translated: "", note: "" };
          if (row && typeof row === "object") {
            const item = row as { source?: unknown; text?: unknown; translated?: unknown; note?: unknown };
            const source = typeof item.source === "string" ? item.source : typeof item.text === "string" ? item.text : "";
            if (source.trim()) return { id: uid(), source, translated: typeof item.translated === "string" ? item.translated : "", note: typeof item.note === "string" ? item.note : "" };
          }
          return null;
        }).filter((entry): entry is Entry => entry !== null);
      } else {
        imported = raw.replace(/^\\uFEFF/, "").split(/\\r?\\n/).filter(line => line.trim().length > 0).map(source => ({ id: uid(), source, translated: "", note: "" }));
      }
      stageImport(file.name, imported);
    } catch (error) {
      setNotice(error instanceof Error && error.message === "limit" ? "وصل المشروع إلى حد 10,000 مقطع ترجمة." : error instanceof Error && error.message === "large" ? "حجم الملف يتجاوز الحد المسموح (5 MiB)." : error instanceof Error && error.message === "encoding" ? "ترميز الملف غير مدعوم. استخدم UTF-8 أو UTF-16 مع BOM." : "تعذر قراءة الملف. TXT: سطر واحد لكل نص. JSON: مصفوفة نصوص أو كائنات source/text.");
    }
  };
  const importCsv = async (file: File) => {
    if (!active) return;
    try {
      if (file.size > 5 * 1024 * 1024) throw new Error("large");
      const rows = parseCsv((await readTextFile(file)).replace(/^\\uFEFF/, ""));
      if (rows[0]?.[0]?.trim().toLowerCase() === "source") rows.shift();
      const imported = rows.filter(row => row[0]?.trim()).map(row => ({
        id: uid(), source: row[0] || "", translated: row[1] || "", note: row[2] || ""
      }));
      stageImport(file.name, imported);
    } catch (error) {
      setNotice(error instanceof Error && error.message === "limit" ? "وصل المشروع إلى حد 10,000 مقطع ترجمة." : error instanceof Error && error.message === "large" ? "حجم الملف يتجاوز الحد المسموح (5 MiB)." : error instanceof Error && error.message === "encoding" ? "ترميز CSV غير مدعوم. استخدم UTF-8 أو UTF-16 مع BOM." : "تعذر قراءة CSV. تأكد من صحة علامات الاقتباس ووجود عمود source.");
    }
  };
  const importResources = async (files: FileList | null) => {
    if (!active || !files?.length) return;
    const existing = active.resources || [];
    let totalBytes = existing.reduce((sum, item) => sum + encodeResourceBytes(item).byteLength, 0);
    const added: GameResource[] = [];
    const rejected: string[] = [];
    const seenPaths = new Set(existing.map(item => item.path));
    let duplicateCount = 0;
    for (const file of Array.from(files)) {
      const lower = file.name.toLowerCase();
      const blocked = /\.(exe|dll|elf|self|sprx|edat|rap|rif|pkg|iso)$/i.test(lower);
      if (blocked || file.size > 1024 * 1024 || totalBytes + file.size > 3 * 1024 * 1024) {
        rejected.push(file.name);
        continue;
      }
      const path = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
      if (seenPaths.has(path)) { duplicateCount++; continue; }
      seenPaths.add(path);
      const buffer = await file.arrayBuffer();
      const isText = /\.(txt|csv|srt|xml|json|ini|cfg|po|yaml|yml|strings|lang)$/i.test(lower);
      const decoded = isText ? decodeTextBytes(buffer) : null;
      added.push(decoded
        ? { id: uid(), path, content: decoded.content, encoding: decoded.encoding, bom: decoded.bom }
        : { id: uid(), path, content: bytesToBase64(new Uint8Array(buffer)), encoding: "binary-base64" });
      totalBytes += file.size;
    }
    if (added.length) {
      updateActive({ resources: [...existing, ...added] });
      setNotice("تمت إضافة " + added.length + " ملف إلى مساحة اللعبة." + (duplicateCount ? " تم تجاهل " + duplicateCount + " مسار مكرر." : ""));
    } else {
      setNotice("لم تتم إضافة ملفات. تحقق من الصيغة والحجم؛ الحد 1 MiB لكل ملف و3 MiB للمشروع." + (duplicateCount ? " تم تجاهل " + duplicateCount + " مسار مكرر." : ""));
    }
    if (rejected.length) setNotice((added.length ? "أضيفت " + added.length + " ملفات. " : "") + "تم تخطي " + rejected.length + " ملفات بسبب الصيغة أو الحجم أو نوع الملف غير المدعوم." + (duplicateCount ? " وتجاهل " + duplicateCount + " مسار مكرر." : ""));
  };
  const invalidateRebuiltPsarcIfNeeded = (resource: GameResource | undefined) => {
    if (resource && rebuiltPsarcFile && rebuiltPsarcProjectId === active?.id &&
        resource.path.startsWith("PSARC::" + rebuiltPsarcPath + "::")) {
      setRebuiltPsarcFile(null);
      setRebuiltPsarcProjectId("");
    }
  };
  const updateResource = (id: string, content: string) => {
    if (!active) return;
    invalidateRebuiltPsarcIfNeeded((active.resources || []).find(resource => resource.id === id));
    updateActive({ resources: (active.resources || []).map(resource => resource.id === id ? { ...resource, content } : resource) });
  };
  const exportResource = (resource: GameResource) => {
    const encoded = encodeResourceBytes(resource);
    const blob = new Blob([encoded.buffer as ArrayBuffer], { type: "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = resource.path.split("/").pop() || "translated-resource.txt";
    a.click();
    URL.revokeObjectURL(url);
  };
  const updateResourceEncoding = (id: string, encoding: TextEncoding) => {
    if (!active) return;
    invalidateRebuiltPsarcIfNeeded((active.resources || []).find(resource => resource.id === id));
    updateActive({ resources: (active.resources || []).map(resource => resource.id === id ? { ...resource, encoding } : resource) });
  };
  const removeResource = (id: string) => {
    if (!active) return;
    invalidateRebuiltPsarcIfNeeded((active.resources || []).find(resource => resource.id === id));
    updateActive({ resources: (active.resources || []).filter(resource => resource.id !== id) });
  };
  const importProject = async (file: File) => {
    try {
      if (file.size > 10 * 1024 * 1024) throw new Error("large");
      const data = JSON.parse(await file.text()) as Project;
      if (!data || typeof data.name !== "string" || !Array.isArray(data.entries) ||
          data.entries.some(e => !e || typeof e.source !== "string" || typeof e.translated !== "string")) {
        throw new Error("صيغة المشروع غير صحيحة");
      }
      const imported = {
        ...data, id: uid(),
        titleId: typeof data.titleId === "string" ? data.titleId : "",
        region: typeof data.region === "string" ? data.region : "غير محدد",
        version: typeof data.version === "string" ? data.version : "1.00",
        createdAt: typeof data.createdAt === "string" ? data.createdAt : new Date().toISOString(),
        resources: Array.isArray(data.resources) ? data.resources.filter(resource => !!resource && typeof resource.path === "string" && typeof resource.content === "string").slice(0, 500).map(resource => ({ id: uid(), path: resource.path, content: resource.content, encoding: ["utf-8","utf-16le","utf-16be","binary-base64"].includes(resource.encoding || "") ? resource.encoding : "utf-8", bom: resource.bom === true })) : [],
        entries: data.entries.map(e => ({ id: uid(), source: e.source, translated: e.translated, note: typeof e.note === "string" ? e.note : "" }))
      };
      save([imported, ...projects]); setActiveId(imported.id); setNotice("تم استيراد المشروع بنجاح");
    } catch { setNotice("تعذر استيراد الملف: تأكد أنه ملف مشروع JSON صالح"); }
  };
  const extractDiscTextResources = async () => {
    if (!discFile || !active || bulkExtracting) return;
    setBulkExtracting(true);
    try {
      const textPattern = /\.(txt|csv|srt|xml|json|ini|cfg|po|yaml|yml|strings|lang)$/i;
      const existing = active.resources || [];
      const existingPaths = new Set(existing.map(resource => resource.path));
      const candidates = discEntries.filter(item => textPattern.test(item.path) && item.size <= 1024 * 1024 && !existingPaths.has(item.path)).slice(0, 100);
      if (!candidates.length) {
        setNotice("لا توجد ملفات نصية جديدة ضمن الحدود. الملفات المستخرجة سابقاً مستثناة تلقائياً.");
        return;
      }
      let extracted: Array<{path:string;bytes:Uint8Array}> = [];
      let skipped = 0;
      try {
        const batch = await extractIso9660Files(discFile, candidates.map(item => item.path), 100, 3 * 1024 * 1024);
        extracted = batch.files;
        skipped = batch.skipped;
      } catch {
        let total = 0;
        for (const item of candidates.slice(0, 20)) {
          try {
            const bytes = await extractUdfFile(discFile, item.path);
            if (bytes.byteLength > 1024 * 1024 || total + bytes.byteLength > 3 * 1024 * 1024) { skipped++; continue; }
            extracted.push({path:item.path,bytes});
            total += bytes.byteLength;
          } catch { skipped++; }
        }
        skipped += Math.max(0, candidates.length - 20);
      }
      const added: GameResource[] = [];
      let totalAdded = 0;
      for (const item of extracted) {
        if (existingPaths.has(item.path)) { skipped++; continue; }
        const buffer = item.bytes.buffer.slice(item.bytes.byteOffset, item.bytes.byteOffset + item.bytes.byteLength) as ArrayBuffer;
        const decoded = decodeTextBytes(buffer);
        if (!decoded) { skipped++; continue; }
        if (totalAdded + item.bytes.byteLength > 3 * 1024 * 1024) { skipped++; continue; }
        added.push({id:uid(),path:item.path,content:decoded.content,encoding:decoded.encoding,bom:decoded.bom});
        totalAdded += item.bytes.byteLength;
        existingPaths.add(item.path);
      }
      if (added.length) {
        updateActive({resources:[...existing,...added]});
        setNotice("اكتمل الاستخراج الجماعي: أضيف " + added.length + " ملفاً نصياً إلى مشروع " + active.name + ". تم تخطي " + skipped + " ملفاً بسبب التكرار أو الترميز أو حدود الحجم.");
      } else {
        setNotice("لم تتم إضافة ملفات نصية. تم تخطي " + skipped + " ملفاً؛ تحقق من دعم نظام الملفات أو الترميز.");
      }
    } catch (error) {
      setNotice("تعذر الاستخراج الجماعي: " + (error instanceof Error ? error.message : "خطأ غير معروف"));
    } finally {
      setBulkExtracting(false);
    }
  };
  const extractDiscResource = async (path: string) => {
    if (!discFile) return;
    setExtractingPath(path);
    try {
      let blob: Blob;
      try {
        const localBytes=await extractIso9660File(discFile,path);
        blob=new Blob([localBytes.buffer as ArrayBuffer],{type:"application/octet-stream"});
      } catch(isoError) {
        try {
          const localBytes=await extractUdfFile(discFile,path);
          blob=new Blob([localBytes.buffer as ArrayBuffer],{type:"application/octet-stream"});
        } catch(udfError) {
          if(!apiBase.trim()) throw new Error("ISO-9660: "+(isoError instanceof Error?isoError.message:"غير مدعوم")+" · UDF: "+(udfError instanceof Error?udfError.message:"غير مدعوم"));
          const form=new FormData();form.append("file",discFile,discFile.name);form.append("path",path);
          const response=await apiFetch(apiBase.replace(/\/+$/,"")+"/api/v1/extract-disc-file",{method:"POST",body:form});
          if(!response.ok){let message="تعذر استخراج الملف";try{const error=await response.json();message=error.detail||message;}catch{/* ignore */}throw new Error(message);}
          blob=await response.blob();
        }
      }
      const textFormat=/\.(txt|csv|srt|xml|json|ini|cfg|po|yaml|yml|strings|lang)$/i.test(path);
      const buffer=await blob.arrayBuffer(),decoded=textFormat?decodeTextBytes(buffer):null;
      const current=active?.resources||[];
      if (current.some(item => item.path === path)) { setNotice("هذا المسار موجود بالفعل في المشروع. احذف النسخة الحالية أولاً إذا أردت استخراجها من جديد: " + path); return; }
      const used=current.reduce((sum,item)=>sum+encodeResourceBytes(item).byteLength,0);
      const resource=decoded?{id:uid(),path,...decoded}:{id:uid(),path,content:bytesToBase64(new Uint8Array(buffer)),encoding:"binary-base64" as const};
      const limit=decoded?1024*1024:512*1024;
      if(active&&blob.size<=limit&&used+blob.size<=3*1024*1024){updateActive({resources:[...current,resource]});setNotice((decoded?"تم استخراج النص وإضافته إلى المحرر: ":"تم استخراج المورد الثنائي وحفظه كما هو: ")+path);}
      else{const url=URL.createObjectURL(blob),anchor=document.createElement("a");anchor.href=url;anchor.download=path.split("/").pop()||"extracted-file.bin";anchor.click();URL.revokeObjectURL(url);setNotice("تم استخراج الملف وتنزيله إلى جهازك: "+path);}
    }catch(error){setNotice("تعذر استخراج الملف: "+(error instanceof Error?error.message:"خطأ غير معروف"));}
    finally{setExtractingPath("");}
  };
  const inspectPsarcFile = async (file: File) => {
    if (file.size > 300 * 1024 * 1024) { setNotice("حجم PSARC يتجاوز الحد الحالي 300 MiB."); return; }
    setPsarcFile(file);
    setPsarcPath("PS3_GAME/USRDIR/" + file.name);
    setPsarcEntries([]);
    setRebuiltPsarcFile(null);
    setRebuiltPsarcProjectId("");
    try {
      const payload = await inspectPsarc(await file.arrayBuffer());
      setPsarcEntries(payload.files);
      setNotice("تم تحليل PSARC محلياً داخل المتصفح دون خادم. الملفات: " + payload.file_count.toLocaleString() + " · الضغط: " + payload.compression + " · block size: " + payload.block_size);
    } catch (error) {
      setPsarcFile(null);
      setNotice("تعذر تحليل PSARC: " + (error instanceof Error ? error.message : "خطأ غير معروف"));
    }
  };
  const extractPsarcEntry = async (path: string) => {
    if (!psarcFile) return;
    setPsarcExtractingPath(path);
    try {
      const buffer = await psarcFile.arrayBuffer();
      const bytes = await extractPsarcFile(buffer, path);
      const blob = new Blob([bytes.buffer as ArrayBuffer], { type: "application/octet-stream" });
      const textFormat = /\.(txt|csv|srt|xml|json|ini|cfg|po|yaml|yml|strings|lang)$/i.test(path);
      const decoded = textFormat ? decodeTextBytes(await blob.arrayBuffer()) : null;
      const prefix = "PSARC::" + psarcPath + "::";
      const resourcePath = prefix + path;
      const currentResources = active?.resources || [];
      if (currentResources.some(item => item.path === resourcePath)) { setNotice("هذا الملف مستخرج مسبقاً إلى مساحة المشروع. احذف النسخة الحالية أولاً لإعادة استخراجه: " + path); return; }
      const usedBytes = currentResources.reduce((sum, item) => sum + encodeResourceBytes(item).byteLength, 0);
      const resource = decoded
        ? { id: uid(), path: resourcePath, content: decoded.content, encoding: decoded.encoding, bom: decoded.bom }
        : { id: uid(), path: resourcePath, content: bytesToBase64(bytes), encoding: "binary-base64" as const };
      const storeLimit = decoded ? 1024 * 1024 : 512 * 1024;
      if (active && blob.size <= storeLimit && usedBytes + blob.size <= 3 * 1024 * 1024) {
        updateActive({ resources: [...currentResources, resource] });
        setNotice("تم استخراج الملف محلياً وإضافته إلى مساحة العمل: " + path);
      } else {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = path.split("/").pop() || "psarc-entry.bin";
        anchor.click();
        URL.revokeObjectURL(url);
        setNotice("تم استخراج الملف محلياً وتنزيله. حجمه لا يسمح بحفظه في محرر المشروع.");
      }
    } catch (error) {
      setNotice("تعذر استخراج PSARC: " + (error instanceof Error ? error.message : "خطأ غير معروف"));
    } finally {
      setPsarcExtractingPath("");
    }
  };
  const rebuildPsarcArchive = async () => {
    if (!psarcFile || !active) return;
    if (!isPkgResourcePath(psarcPath)) { setNotice("حدد مسار الأرشيف داخل PS3_GAME/USRDIR حتى يمكن تضمينه في حزمة التحديث."); return; }
    const prefix = "PSARC::" + psarcPath + "::";
    const replacements = (active.resources || []).filter(resource => resource.path.startsWith(prefix));
    if (!replacements.length) { setNotice("استخرج وعدّل ملفاً واحداً على الأقل من هذا الأرشيف أولاً."); return; }
    setPsarcRebuilding(true);
    try {
      const replacementMap = new Map<string, Uint8Array>();
      for (const resource of replacements) {
        const path = resource.path.slice(prefix.length);
        replacementMap.set(path, encodeResourceBytes(resource));
      }
      const output = await rebuildPsarc(await psarcFile.arrayBuffer(), replacementMap);
      const blob = new Blob([output.buffer as ArrayBuffer], { type: "application/octet-stream" });
      const outputName = psarcFile.name.replace(/\.(psarc|pak)$/i, "") + "-ARABIC.psarc";
      const outputFile = new File([blob], outputName, { type: "application/octet-stream" });
      setRebuiltPsarcFile(outputFile);
      setRebuiltPsarcPath(psarcPath);
      setRebuiltPsarcProjectId(active.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = outputName;
      anchor.click();
      URL.revokeObjectURL(url);
      setNotice("أُعيد بناء PSARC محلياً والتحقق من محتوى جميع الملفات. أصبح جاهزاً لإضافته إلى حزمة التحديث.");
    } catch (error) {
      setNotice("تعذر إعادة بناء PSARC: " + (error instanceof Error ? error.message : "خطأ غير معروف"));
    } finally {
      setPsarcRebuilding(false);
    }
  };
  const buildTranslationPackage = async () => {
    if (!active) { setNotice("أنشئ أو اختر مشروع لعبة أولاً."); return; }
    if (!/^[A-Z0-9]{9}$/i.test(active.titleId)) { setNotice("أدخل Title ID صحيحاً من 9 أحرف أو أرقام في بيانات المشروع."); return; }
    const allResources=active.resources||[];
    const readyPsarc=rebuiltPsarcFile&&rebuiltPsarcProjectId===active.id&&isPkgResourcePath(rebuiltPsarcPath)?{path:rebuiltPsarcPath,file:rebuiltPsarcFile}:null;
    const resources=allResources.filter(resource=>isPkgResourcePath(resource.path)&&resource.path!==readyPsarc?.path);
    const items:{path:string;data:Uint8Array}[]=[];
    for(const resource of resources)items.push({path:resource.path,data:encodeResourceBytes(resource)});
    if(readyPsarc)items.push({path:readyPsarc.path,data:new Uint8Array(await readyPsarc.file.arrayBuffer())});
    if(!items.length){setNotice("لا توجد ملفات مؤهلة. أضف ملفات داخل PS3_GAME/USRDIR أو أعد بناء PSARC أولاً.");return;}
    const duplicate=items.some((item,index)=>items.findIndex(other=>other.path===item.path)!==index);
    if(duplicate){setNotice("توجد مسارات ملفات مكررة. احذف النسخ المكررة قبل بناء الحزمة.");return;}
    setPackageBuilding(true);
    try{
      const output=await buildDebugGameDataPatchPkg(active.titleId,items);
      if(output.length<0x1a0||output[0]!==0x7f||output[1]!==0x50||output[2]!==0x4b||output[3]!==0x47)throw new Error("فشل التحقق الأساسي من بنية ملف PKG.");
      const blob=new Blob([output.buffer as ArrayBuffer],{type:"application/octet-stream"});
      const url=URL.createObjectURL(blob),anchor=document.createElement("a");
      anchor.href=url;anchor.download=active.titleId.toUpperCase()+"-ARABIC-PATCH.pkg";anchor.click();URL.revokeObjectURL(url);
      setNotice("تم إنشاء حزمة Debug GameData محلياً في المتصفح وتنزيلها. "+(readyPsarc?"تم تضمين أرشيف PSARC المعاد بناؤه. ":"")+"اختبرها على نسخة احتياطية متوافقة قبل التثبيت.");
    }catch(error){setNotice("تعذر إنشاء PKG محلياً: "+(error instanceof Error?error.message:"خطأ غير معروف"));}
    finally{setPackageBuilding(false);}
  };
  const registerDiscProject = async (file: File, files: DiscFileItem[], extract: (path: string) => Promise<Uint8Array>) => {
    const sfo = files.find(item => /(^|\/)PS3_GAME\/PARAM\.SFO$/i.test(item.path));
    if (!sfo || sfo.size > 4 * 1024 * 1024) return "";
    try {
      const bytes = await extract(sfo.path);
      const buffer = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
      const metadata = parseSfo(buffer).values;
      const titleId = String(metadata.TITLE_ID || "").trim().toUpperCase();
      const title = String(metadata.TITLE || "").trim();
      if (!/^[A-Z]{4}\d{5}$/.test(titleId)) return "";
      const existing = projects.find(project => project.titleId.toUpperCase() === titleId);
      if (existing) {
        setActiveId(existing.id);
        return " · تم التعرف على اللعبة: " + (title || existing.name) + " (" + titleId + ")، وتم فتح مشروعك السابق.";
      }
      const project = { ...blankProject(), name: title || file.name.replace(/\.iso$/i, ""), titleId };
      save([project, ...projects]);
      setActiveId(project.id);
      return " · تم إنشاء مشروع اللعبة تلقائياً: " + project.name + " (" + titleId + ").";
    } catch {
      return "";
    }
  };
  const inspectFile = async (file: File) => {
    setDiscFile(null);
    setDiscEntries([]);
    setExtractingPath("");
    const lower = file.name.toLowerCase();
    let result = "تم استلام الملف. لا يجري تعديل الملف الأصلي.";
    if (lower.endsWith(".json")) {
      try { const data = JSON.parse(await file.text()); result = "JSON صالح — " + (Array.isArray(data) ? data.length + " عنصر" : Object.keys(data || {}).length + " مفتاح"); }
      catch { result = "JSON غير صالح: يوجد خطأ في البنية."; }
    } else if (lower.endsWith(".txt") || lower.endsWith(".csv") || lower.endsWith(".xml") || lower.endsWith(".srt")) {
      const text = await file.text(); result = "تمت قراءة النص — " + text.length.toLocaleString() + " حرف، " + text.split(/\r?\n/).length.toLocaleString() + " سطر.";
      if (lower.endsWith(".xml")) {
        try { const doc = new DOMParser().parseFromString(text, "application/xml"); if (doc.querySelector("parsererror")) result = "XML غير صالح: تحقق من إغلاق الوسوم وبنية الملف."; else result += " بنية XML سليمة."; }
        catch { result = "تعذر تحليل XML في هذا المتصفح."; }
      }
    } else if (lower.endsWith(".iso")) {
      try {
        const local=await inspectIso9660(file);
        setDiscFile(file);
        const listedFiles=local.files.filter(item=>!item.isDirectory).map(item=>({path:item.path,size:item.size}));
        setDiscEntries(listedFiles);
        const projectInfo=await registerDiscProject(file,listedFiles,path=>extractIso9660File(file,path));
        result="تم فحص ISO-9660 محلياً داخل المتصفح دون خادم.\nاسم وحدة التخزين: "+local.volume_identifier+"\nعدد الملفات: "+listedFiles.length.toLocaleString()+"\nحجم الكتل: 2048 بايت.\nلم يتم تعديل صورة ISO."+projectInfo;
      } catch(localError) {
        try {
          const udf=await inspectUdf(file);
          if(!udf.detected) throw new Error("لم يتم اكتشاف نظام UDF.");
          const flatten=(items:UdfItem[],prefix=""):DiscFileItem[]=>items.flatMap(item=>{const path=prefix?prefix+"/"+item.name:item.name;const own=!item.is_directory&&!item.is_deleted&&!item.is_parent&&item.file_entry_status==="parsed"&&item.file_type===5?[{path,size:item.size||0}]:[];return own.concat(flatten(item.children||[],path));});
          const files=flatten(udf.files);setDiscFile(file);setDiscEntries(files);
          const projectInfo=await registerDiscProject(file,files,path=>extractUdfFile(file,path));
          result="تم فحص UDF محلياً داخل المتصفح دون خادم.\nالإصدار: "+(udf.revision||"غير محدد")+"\nاسم وحدة التخزين: "+udf.volume_identifier+"\nالحجم المنطقي: "+udf.logical_volume_identifier+"\nعدد الملفات: "+files.length.toLocaleString()+"\nلم يتم تعديل صورة ISO."+projectInfo;
        } catch(udfError) {
          if(!apiBase.trim()) result="تعذر فحص ISO-9660: "+(localError instanceof Error?localError.message:"غير مدعوم")+" · UDF: "+(udfError instanceof Error?udfError.message:"غير مدعوم")+".";
          else if(file.size>64*1024*1024*1024) result="حجم صورة ISO يتجاوز حد الرفع الحالي (64 GiB).";
          else try {
            const form=new FormData();form.append("file",file,file.name);
            const response=await apiFetch(apiBase.replace(/\/+$/, "")+"/api/v1/inspect-disc-image",{method:"POST",body:form});
            const payload=await response.json();if(!response.ok)throw new Error(payload.detail||"تعذر فحص صورة القرص");
            const directory=payload.udf?.root_directory_file_entry?.directory_entries||[];
            setDiscFile(file);setDiscEntries(flattenDiscFiles(directory));
            result="تم فحص صورة ISO عبر API الاختياري كخيار احتياطي. "+Number(payload.complete_sectors||0).toLocaleString()+" قطاعاً.";
          }catch(error){result="تعذر فحص ISO/UDF: "+(error instanceof Error?error.message:"خطأ غير معروف");}
        }
      }
    } else if (lower.endsWith(".sfo")) {
      try {
        if (file.size > 4 * 1024 * 1024) throw new Error("حجم PARAM.SFO يتجاوز حد المعالجة الحالي (4 MiB).");
        const payload = parseSfo(await file.arrayBuffer());
        result = "نجح تحليل PARAM.SFO محلياً داخل المتصفح. عدد الحقول: " + payload.entry_count + "\n" + JSON.stringify(payload.values, null, 2);
      } catch (error) {
        result = "تعذر تحليل PARAM.SFO: " + (error instanceof Error ? error.message : "ملف غير صالح");
      }
    } else if (lower.endsWith(".psarc")) {
      result = "أرشيف PSARC: افتح صفحة أرشيف PSARC لتحليل المحتويات واستخراج الملفات المدعومة وإعادة البناء.";
    }
    setInspect({ name: file.name, size: file.size, type: file.type || "غير معروف", result });
  };
  const pageTitle = nav.find(n => n.id === page)?.label || "لوحة التحكم";
  return <div className="app-shell">
    {mobileOpen && <button className="mobile-scrim" aria-label="إغلاق القائمة" onClick={() => setMobileOpen(false)} />}
    <aside className={"sidebar " + (mobileOpen ? "sidebar-open" : "")}>
      <div className="brand"><div className="brand-mark"><Gamepad2 size={22}/></div><div><strong>XP <span>STUDIO</span></strong><small>PS3 ARABIC WORKSPACE</small></div><button className="icon-btn close-nav" onClick={() => setMobileOpen(false)}><X size={18}/></button></div>
      <div className="nav-caption">مساحة العمل</div>
      <nav>{nav.filter(item => ["dashboard","projects","translation","resources"].includes(item.id)).map(item => { const Icon = item.icon; return <button key={item.id} className={"nav-item " + (page === item.id ? "active" : "")} onClick={() => { setPage(item.id); setMobileOpen(false); }}><Icon size={18}/><span>{item.id === "dashboard" ? "الرئيسية" : item.id === "projects" ? "ألعابي" : item.id === "translation" ? "تعريب النصوص" : "ملفات اللعبة"}</span>{page === item.id && <ChevronLeft size={15} className="nav-arrow"/>}</button>; })}</nav><button className={"advanced-toggle " + (showAdvanced ? "expanded" : "")} onClick={() => setShowAdvanced(value => !value)}><span>أدوات متقدمة</span><ChevronLeft size={15}/></button>{showAdvanced && <nav className="advanced-nav">{nav.filter(item => ["psarc","package","inspector","about"].includes(item.id)).map(item => { const Icon = item.icon; return <button key={item.id} className={"nav-item " + (page === item.id ? "active" : "")} onClick={() => { setPage(item.id); setMobileOpen(false); }}><Icon size={18}/><span>{item.id === "psarc" ? "فتح أرشيف PSARC" : item.id === "package" ? "تجهيز حزمة PKG" : item.id === "inspector" ? "فحص ملف قرص" : "معلومات البرنامج"}</span>{page === item.id && <ChevronLeft size={15} className="nav-arrow"/>}</button>; })}</nav>}
      <div className="sidebar-bottom"><div className="engine-status"><span className="status-dot"/><div><b>محركات المتصفح جاهزة</b><small>PARAM.SFO · PSARC محلياً</small></div></div><div className="sidebar-foot">XPANGWAN <span>•</span> BUILD 1.0</div></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div className="topbar-start"><button className="icon-btn menu-btn" onClick={() => setMobileOpen(true)}><Menu size={20}/></button><div><div className="breadcrumb">XP STUDIO <span>/</span> {pageTitle}</div><h1>{pageTitle}</h1></div></div><div className="topbar-actions"><div className="local-pill"><span className="status-dot"/><span>حفظ محلي</span></div><button className="primary-btn compact" onClick={() => setShowCreate(true)}><Plus size={17}/> مشروع جديد</button></div></header>
      <div className="content">
        {notice && <div className="notice"><Check size={16}/>{notice}<button onClick={() => setNotice("")}><X size={15}/></button></div>}
        {page === "dashboard" && <Dashboard projects={projects} onCreate={() => setShowCreate(true)} onOpen={(id) => { setActiveId(id); setPage("translation"); }} onNavigate={(target) => setPage(target)}/>}
        {page === "projects" && <section className="page-stack"><div className="section-heading"><div><h2>مشاريعك</h2><p>كل لعبة لها مساحة مستقلة وملف ترجمة خاص بها.</p></div><button className="primary-btn" onClick={() => setShowCreate(true)}><Plus size={17}/> إنشاء مشروع</button></div><div className="toolbar"><div className="search-box"><Search size={17}/><input value={query} onChange={e => setQuery(e.target.value)} placeholder="ابحث باسم اللعبة أو Title ID..."/></div><label className="secondary-btn file-button"><ArrowUpFromLine size={16}/> استيراد مشروع<input type="file" accept=".json,application/json" onChange={e => e.target.files?.[0] && importProject(e.target.files[0])}/></label></div>
          {filtered.length ? <div className="project-grid">{filtered.map(p => <article className={"project-card " + (active?.id === p.id ? "selected" : "")} key={p.id}><div className="project-card-top"><div className="project-icon"><Gamepad2 size={22}/></div><span className="tag">PS3</span></div><h3>{p.name}</h3><p className="muted">{p.titleId || "لم يحدد Title ID"}</p><div className="project-meta"><span><Languages size={14}/>{p.entries.length} نص</span><span><Activity size={14}/>{p.region}</span></div><div className="card-actions"><button className="secondary-btn" onClick={() => { setActiveId(p.id); setPage("translation"); }}>فتح المشروع</button><button className="icon-btn danger" title="حذف المشروع" onClick={() => { if (confirm("حذف هذا المشروع من التخزين المحلي؟")) { const next = projects.filter(x => x.id !== p.id); save(next); if (activeId === p.id) setActiveId(next[0]?.id || ""); } }}><Trash2 size={16}/></button></div></article>)}</div> : <Empty title="لا توجد مشاريع مطابقة" text="أنشئ مشروعاً جديداً أو غيّر عبارة البحث."/>}</section>}
        {page === "translation" && <section className="page-stack"><div className="section-heading"><div><h2>تعريب النصوص</h2><p>ضع النص الأصلي في اليسار، واكتب العربية في اليمين. احفظ كل مقطع بعد مراجعته.</p></div>{active && <div className="translation-tools"><label className="secondary-btn file-button"><ArrowUpFromLine size={15}/> استيراد نصوص<input ref={translationImportRef} type="file" accept=".txt,.json,.srt,.po,text/plain,application/json,application/x-subrip,text/x-gettext-translation" onChange={e => { const file = e.target.files?.[0]; if (file) void importTextLines(file); e.target.value = ""; }}/></label><label className="secondary-btn file-button"><ArrowUpFromLine size={15}/> استيراد CSV<input type="file" accept=".csv,text/csv" onChange={e => e.target.files?.[0] && importCsv(e.target.files[0])}/></label><button className="secondary-btn" onClick={exportCsv}><ArrowDownToLine size={15}/> CSV</button><button className="secondary-btn" onClick={exportProject}><ArrowDownToLine size={15}/> JSON</button><button className="secondary-btn" onClick={exportTranslatedTxt}><ArrowDownToLine size={15}/> TXT عربي</button><button className="secondary-btn" onClick={exportPo}><ArrowDownToLine size={15}/> PO</button>{active.entries.some(entry => entry.srt) && <button className="secondary-btn" onClick={exportSrt}><ArrowDownToLine size={15}/> SRT</button>}</div>}</div>{!active ? <Empty title="ابدأ بمشروع لعبة" text="أنشئ مشروعاً أولاً حتى تحفظ الترجمات داخله." action={() => setShowCreate(true)}/> : <><div className="active-project-strip"><div className="project-icon small"><Gamepad2 size={18}/></div><div><b>{active.name}</b><small>{active.titleId || "بدون Title ID"}</small></div><span className="tag">مساحة نشطة</span></div>{pendingImport && <div className="panel import-preview"><div className="panel-title"><div><h3>معاينة الاستيراد</h3><p dir="auto">{pendingImport.name} · {pendingImport.entries.length} مقطعاً · {pendingImport.entries.filter(entry => entry.translated.trim()).length} ترجمة موجودة</p></div><FileText size={19}/></div><div className="import-preview-list">{pendingImport.entries.slice(0,5).map((entry,index) => <div className="import-preview-row" key={entry.id}><span>{index+1}</span><p dir="auto">{entry.source}</p>{entry.translated.trim() ? <small>مترجم</small> : <small>بانتظار الترجمة</small>}</div>)}</div>{pendingImport.entries.length > 5 && <small className="muted">تظهر أول 5 مقاطع فقط في المعاينة.</small>}<div className="panel-footer"><button className="secondary-btn" onClick={() => setPendingImport(null)}>إلغاء</button><button className="primary-btn" onClick={confirmPendingImport}><Check size={16}/> تأكيد إضافة {pendingImport.entries.length} مقطع</button></div></div>}<div className="translation-add panel"><div className="panel-title"><div><h3>أضف نصاً تريد تعريبه</h3><p>انسخ النص الأصلي، ثم اكتب ترجمته العربية. تُحفظ التغييرات تلقائياً.</p></div><Sparkles size={19}/></div><div className="translation-columns"><label>النص الأصلي<textarea dir="auto" value={sourceText} onChange={e => setSourceText(e.target.value)} placeholder="أدخل النص الأصلي هنا..."/></label><label>الترجمة العربية<textarea dir="rtl" value={translatedText} onChange={e => setTranslatedText(e.target.value)} placeholder="اكتب الترجمة العربية هنا..."/></label></div><div className="panel-footer"><span className="muted">اترك الرموز مثل %s أو {"{PLAYER}"} كما هي حتى لا تتعطل اللعبة.</span><button className="primary-btn" disabled={!sourceText.trim()} onClick={addEntry}><Plus size={16}/> إضافة إلى المشروع</button></div></div><div className="section-heading compact-heading"><div><h2>قائمة النصوص <span className="count">{translationStats.total}</span></h2><p>مكتمل: {translationStats.complete} · ناقص: {translationStats.missing} · تحذيرات الرموز: {translationStats.tokenIssues}</p></div></div>{translationStats.total > 0 && <div className="translation-progress"><div className="translation-progress-label"><span>تقدم التعريب</span><b>{Math.round(translationStats.complete / translationStats.total * 100)}%</b></div><div className="translation-progress-track"><span style={{width: (translationStats.complete / translationStats.total * 100) + "%"}}/></div></div>}{active.entries.length > 0 && <div className="entry-tools"><div className="search-box"><Search size={16}/><input value={entryQuery} onChange={e => setEntryQuery(e.target.value)} placeholder="ابحث في النص الأصلي أو الترجمة..."/></div><select aria-label="تصفية مقاطع الترجمة" value={entryFilter} onChange={e => setEntryFilter(e.target.value as typeof entryFilter)}><option value="all">كل المقاطع</option><option value="missing">ترجمة ناقصة</option><option value="complete">مترجمة</option><option value="tokens">اختلاف الرموز</option></select></div>}{visibleEntries.length ? <div className="entry-list">{visibleEntries.map(entry => <article className="entry-card" key={entry.id}><div className="entry-number">{String(active.entries.findIndex(e => e.id === entry.id)+1).padStart(2,"0")}</div><div className="entry-content"><div className="entry-pair"><div><small>ORIGINAL</small><p dir="auto">{entry.source}</p></div><div><small>ARABIC</small><textarea dir="rtl" value={entry.translated} onChange={e => updateEntry(entry.id,{translated:e.target.value})} placeholder="الترجمة..."/><textarea className="entry-note" dir="auto" value={entry.note} onChange={e => updateEntry(entry.id,{note:e.target.value})} placeholder="ملاحظات المراجع (اختياري)..."/>{!hasMatchingTokens(entry.source,entry.translated) && <small className="token-warning">تحذير: المتغيرات أو الرموز لا تتطابق مع النص الأصلي.</small>}</div></div></div><button className="icon-btn danger" onClick={() => updateActive({entries: active.entries.filter(e => e.id !== entry.id)})} title="حذف المقطع"><Trash2 size={16}/></button></article>)}</div> : active.entries.length ? <Empty title="لا توجد نتائج" text="غيّر البحث أو التصفية لعرض مقاطع أخرى."/> : <Empty title="لا توجد نصوص بعد" text="ابدأ بإضافة أول مقطع من النموذج أعلاه."/>}</>}</section>}
        {page === "resources" && <section className="page-stack"><div className="section-heading"><div><h2>ملفات لعبتك</h2><p>أضف الملف الذي تريد تعديله. إذا كان ملفاً نصياً فستستطيع تحريره، أما الملفات الثنائية فتبقى كما هي حتى تستبدلها بملف جاهز.</p></div>{active && <button className="primary-btn" onClick={() => resourcesInputRef.current?.click()}><Upload size={16}/> استيراد ملفات</button>}</div><input ref={resourcesInputRef} type="file" hidden multiple accept="*/*" onChange={e => { void importResources(e.target.files); e.target.value = ""; }}/>{!active ? <Empty title="ابدأ بمشروع لعبة" text="أنشئ مشروعاً أولاً لإدارة ملفات اللعبة." action={() => setShowCreate(true)}/> : <><div className="active-project-strip"><div className="project-icon small"><Files size={18}/></div><div><b>{active.name}</b><small>{(active.resources || []).length} ملف محفوظ في مساحة المشروع</small></div><span className="tag">ملفات نصية وثنائية</span></div><div className="callout"><ShieldCheck size={19}/><p><b>حماية الملفات الأصلية</b><br/>يمكنك استيراد النصوص أو الموارد الثنائية الصغيرة يدوياً أو استخراج ملف UDF مدعوم من فاحص الملفات. النصوص غير UTF-8/UTF-16 BOM تُحفظ كملفات ثنائية دون فك ترميز خاطئ. لا يتم تعديل صورة القرص الأصلية.</p></div>{(active.resources || []).length ? <div className="resource-list">{(active.resources || []).map(resource => <article className="panel resource-card" key={resource.id}><div className="result-head"><div className="project-icon small"><FileText size={18}/></div><div><b dir="auto">{resource.path}</b><small>{encodeResourceBytes(resource).byteLength.toLocaleString()} bytes · {resource.encoding === "binary-base64" ? "ملف ثنائي" : (resource.encoding || "utf-8")}{resource.bom ? " · BOM" : ""}</small>{resource.encoding !== "binary-base64" && <select className="resource-encoding" aria-label="ترميز الملف" value={resource.encoding || "utf-8"} onChange={e => updateResourceEncoding(resource.id,e.target.value as TextEncoding)}><option value="utf-8">UTF-8</option><option value="utf-16le">UTF-16 LE</option><option value="utf-16be">UTF-16 BE</option></select>}</div><button className="secondary-btn" onClick={() => exportResource(resource)}><ArrowDownToLine size={15}/> تصدير</button><button className="icon-btn danger" title="إزالة من المشروع" onClick={() => removeResource(resource.id)}><Trash2 size={15}/></button></div>{resource.encoding === "binary-base64" ? <div className="binary-resource-note"><Files size={17}/><span>هذا ملف ثنائي محفوظ كما هو. لا يمكن تحريره كنص، لكن يمكن تصديره أو تضمينه في حزمة التحديث. لاستبداله بنسخة معرّبة، استورد الملف الجديد بعد تجهيزه.</span></div> : <textarea className="resource-editor" dir="auto" spellCheck={false} value={resource.content} onChange={e => updateResource(resource.id,e.target.value)}/>}</article>)}</div> : <Empty title="لا توجد ملفات مستوردة" text="استورد ملفات النصوص أو الخطوط أو موارد البيانات الصغيرة من لعبتك."/>}</>}</section>}
        {page === "psarc" && <section className="page-stack"><div className="section-heading"><div><h2>محرر أرشيف PSARC</h2><p>استخرج ملفات الأرشيف، عدّل مواردها، ثم أعد بناءه قبل إنشاء حزمة التحديث.</p></div><span className="tag warning-tag">Zlib تجريبي</span></div><div className="panel psarc-upload-panel"><div className="panel-title"><div><h3>اختيار الأرشيف</h3><p>فحص واستخراج وإعادة بناء محلية للبنية الشائعة غير المشفرة مع ضغط Zlib أو البيانات الخام.</p></div><Archive size={19}/></div><input ref={psarcInputRef} type="file" hidden accept=".psarc,.pak" onChange={e => { const file=e.target.files?.[0]; if(file) void inspectPsarcFile(file); e.target.value=""; }}/><button className="primary-btn" onClick={() => psarcInputRef.current?.click()}><Upload size={16}/> اختيار PSARC</button>{psarcFile && <><div className="psarc-selected-file"><b dir="auto">{psarcFile.name}</b><small>{(psarcFile.size/1024/1024).toFixed(2)} MiB</small></div><label className="psarc-path-label">مسار الأرشيف داخل اللعبة<input dir="ltr" value={psarcPath} onChange={e => setPsarcPath(e.target.value)} placeholder="PS3_GAME/USRDIR/data.psarc"/></label><button className="secondary-btn" onClick={() => void inspectPsarcFile(psarcFile)}>إعادة تحليل الأرشيف</button></>}{psarcEntries.length > 0 && <button className="primary-btn" disabled={psarcRebuilding || !active?.resources?.some(resource => resource.path.startsWith("PSARC::" + psarcPath + "::"))} onClick={() => void rebuildPsarcArchive()}><Package size={16}/>{psarcRebuilding ? "جارٍ إعادة البناء..." : "إعادة بناء PSARC من الملفات المعدّلة"}</button>}</div>{psarcEntries.length > 0 && <div className="panel psarc-entry-panel"><div className="result-head"><div><b>محتويات الأرشيف</b><small>{psarcEntries.length.toLocaleString()} ملف</small></div><span className="tag">حد 64 MiB لكل ملف</span></div><div className="disc-file-list">{psarcEntries.slice(0,300).map(item => <div className="disc-file-row" key={item.path}><div><b dir="auto">{item.path}</b><small>{item.size.toLocaleString()} bytes · {item.blocks} blocks</small></div><button className="secondary-btn" disabled={!!psarcExtractingPath || psarcRebuilding} onClick={() => void extractPsarcEntry(item.path)}>{psarcExtractingPath === item.path ? "جارٍ الاستخراج..." : "استخراج للتحرير"}</button></div>)}</div>{psarcEntries.length > 300 && <small className="muted">يُعرض أول 300 ملف فقط في القائمة.</small>}</div>}{rebuiltPsarcFile && rebuiltPsarcProjectId === active?.id && <div className="callout"><Check size={18}/><p><b>أرشيف معرّب جاهز للحزمة</b><br/>{rebuiltPsarcFile.name} · {(rebuiltPsarcFile.size/1024/1024).toFixed(2)} MiB<br/>انتقل إلى صفحة إنشاء PKG لإضافة الأرشيف إلى حزمة التحديث.</p></div>}<div className="callout"><ShieldCheck size={19}/><p><b>حدود الأرشيف</b><br/>الأرشيفات المشفرة أو LZMA أو ذات جداول TOC غير الشائعة مرفوضة. فحص واستخراج وإعادة بناء الملفات تعمل داخل المتصفح، مع التحقق من محتوى كل ملف قبل تنزيل الأرشيف الجديد. حد إعادة البناء 128 MiB للمحتوى المفكوك. لا يُعدّل الأرشيف الأصلي؛ إعادة البناء تنتج ملفاً جديداً وتتحقق من استرجاع محتوى كل ملف.</p></div></section>}
        {page === "package" && <section className="page-stack"><div className="section-heading"><div><h2>إنشاء حزمة تعريب PKG</h2><p>حوّل ملفات التعريب المحفوظة إلى حزمة Debug GameData محلياً داخل المتصفح.</p></div><span className="tag warning-tag">Debug PKG</span></div>{!active ? <Empty title="اختر مشروع لعبة" text="أنشئ مشروعاً وحدد Title ID أولاً." action={() => setPage("projects")}/> : <><div className="active-project-strip"><div className="project-icon small"><Package size={18}/></div><div><b>{active.name}</b><small>Title ID: {active.titleId || "غير محدد"}</small></div><span className="tag">{(active.resources || []).length} ملف</span></div><div className="pkg-summary-grid"><div className="panel"><small>نوع الحزمة</small><b>GameData · Debug</b></div><div className="panel"><small>مجلد التثبيت المستهدف</small><b dir="ltr">/dev_hdd0/game/{active.titleId || "TITLE_ID"}/USRDIR</b></div></div><div className="callout"><ShieldCheck size={19}/><p><b>ما الذي تنشئه هذه الأداة؟</b><br/>يُنشئ الاستوديو حزمة Debug GameData محلياً في المتصفح، وتستهدف مجلد /dev_hdd0/game/TITLE_ID/USRDIR للعبة المثبتة ذات Title ID المطابق. لا تغيّر ملفات Blu-ray ولا مجلدات نسخ GAMES، وليست نسخة PKG كاملة من اللعبة. الحزمة مخصصة لأجهزة CFW المتوافقة؛ دعم HEN والتثبيت الفعلي يحتاج اختباراً على جهاز حقيقي.</p></div>{rebuiltPsarcFile && rebuiltPsarcProjectId === active.id && <div className="callout"><Check size={18}/><p><b>PSARC معاد البناء جاهز</b><br/>{rebuiltPsarcPath} · {(rebuiltPsarcFile.size/1024/1024).toFixed(2)} MiB</p></div>}<div className="panel package-files-panel"><div className="panel-title"><div><h3>ملفات التعريب الجاهزة</h3><p>يجب أن يكون مسار كل ملف داخل USRDIR.</p></div><Files size={18}/></div>{((active.resources || []).filter(resource => !resource.path.startsWith("PSARC::")).length > 0 || (rebuiltPsarcFile && rebuiltPsarcProjectId === active.id)) ? <div className="package-file-list">{(active.resources || []).filter(resource => !resource.path.startsWith("PSARC::")).map(resource => <div className="disc-file-row" key={resource.id}><div><b dir="auto">{resource.path}</b><small>{encodeResourceBytes(resource).byteLength.toLocaleString()} bytes · {resource.encoding === "binary-base64" ? "ملف ثنائي" : (resource.encoding || "utf-8")}</small></div><span className={isPkgResourcePath(resource.path) ? "tag" : "tag warning-tag"}>{isPkgResourcePath(resource.path) ? "مؤهل للحزمة" : "خارج USRDIR"}</span></div>)}</div> : <Empty title="لا توجد ملفات" text="استخرج ملفاً من فاحص ISO أو استورده من صفحة ملفات اللعبة."/>}</div><div className="callout"><BookOpen size={19}/><p>قبل البناء: تأكد أن Title ID صحيح، وأن ملفات التعريب تخص اللعبة نفسها. لا تتضمن الحزمة ملفات EBOOT أو تراخيص أو ملفات PKG أخرى. الحد الأقصى 500 ملف و128 MiB إجمالاً.</p></div><button className="primary-btn pkg-build-btn" disabled={packageBuilding || (!(active.resources || []).some(resource => isPkgResourcePath(resource.path)) && !(rebuiltPsarcFile && rebuiltPsarcProjectId === active.id))} onClick={() => void buildTranslationPackage()}>{packageBuilding ? <Activity size={17}/> : <Package size={17}/>} {packageBuilding ? "جارٍ بناء الحزمة..." : "إنشاء PKG محلياً وتنزيله"}</button></>}</section>}
        {page === "inspector" && <section className="page-stack"><div className="section-heading"><div><h2>فاحص الملفات</h2><p>فحص محلي للنصوص وPARAM.SFO وISO-9660، مع دعم UDF عبر API اختياري.</p></div><span className="tag warning-tag">استخراج UDF تجريبي</span></div><div className="dropzone" onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const f=e.dataTransfer.files[0]; if(f) void inspectFile(f); }}><input ref={fileRef} type="file" hidden onChange={e => e.target.files?.[0] && void inspectFile(e.target.files[0])}/><div className="drop-icon"><Upload size={24}/></div><h3>اختر ملفاً للفحص</h3><p>اسحب الملف إلى هنا أو اختره من جهازك.</p><button className="primary-btn" onClick={() => fileRef.current?.click()}><HardDrive size={16}/> اختيار ملف</button><small>TXT · CSV · JSON · XML · SRT · ISO · SFO · PSARC</small></div><div className="panel api-config"><label>عنوان محرك المعالجة<input dir="ltr" value={apiBase} onChange={e => { setApiBase(e.target.value); safeSetItem("xp-ps3-studio.api-base", e.target.value); }} placeholder="https://your-api.example.com"/></label><label>مفتاح API<input dir="ltr" type="password" autoComplete="off" value={apiKey} onChange={e => { setApiKey(e.target.value); safeSetItem("xp-ps3-studio.api-key", e.target.value); }} placeholder="أدخل المفتاح الذي أنشأه الخادم"/></label><small>يُحفظ المفتاح محلياً في متصفحك ولا يُضاف إلى ملفات المشروع أو المستودع. يجب ضبط CORS بعنوان الموقع في الخادم. لا يتم تعديل صورة القرص الأصلية.</small></div>{discFile && <div className="panel disc-files-panel"><div className="result-head"><div><b>ملفات القرص القابلة للاستخراج</b><small>{discEntries.length.toLocaleString()} ملف مدعوم ظهر في الفهرس</small></div><button className="primary-btn" disabled={!active || bulkExtracting || !discEntries.some(item => /\.(txt|csv|srt|xml|json|ini|cfg|po|yaml|yml|strings|lang)$/i.test(item.path))} onClick={() => void extractDiscTextResources()}>{bulkExtracting ? "جارٍ استخراج النصوص..." : "استخراج النصوص تلقائياً"}</button><span className="tag">الاستخراج الجماعي: 1 MiB للملف · 3 MiB إجمالاً</span></div>{discEntries.length ? <div className="disc-file-list">{discEntries.slice(0,200).map(item => <div className="disc-file-row" key={item.path}><div><b dir="auto">{item.path}</b><small>{item.size.toLocaleString()} bytes</small></div><button className="secondary-btn" disabled={!!extractingPath} onClick={() => void extractDiscResource(item.path)}>{extractingPath === item.path ? "جارٍ الاستخراج..." : "استخراج"}</button></div>)}</div> : <p className="muted">لم يعثر الفهرس على ملفات UDF قابلة للاستخراج. قد تكون الصورة ISO-9660 فقط أو تستخدم بنية غير مدعومة.</p>}{discEntries.length > 200 && <small className="muted">يُعرض أول 200 ملف فقط في هذه القائمة لتخفيف الواجهة.</small>}</div>}{inspect && <div className="panel inspection-result"><div className="result-head"><div className="project-icon small"><FileText size={18}/></div><div><b>{inspect.name}</b><small>{(inspect.size/1024/1024).toFixed(2)} MB · {inspect.type}</small></div><span className="tag">نتيجة الفحص</span></div><p>{inspect.result}</p></div>}<div className="callout"><ShieldCheck size={19}/><p><b>حماية الملفات الأصلية</b><br/>الملفات النصية وPARAM.SFO وISO-9660 تُفحص محلياً. صور UDF تُفحص وتُستخرج محلياً داخل المتصفح؛ يبقى API اختيارياً كخيار احتياطي للصور غير المدعومة.ه. لا يتم تعديل الصورة الأصلية.</p></div></section>}
        {page === "about" && <section className="page-stack"><div className="about-hero"><div className="brand-mark large"><Gamepad2 size={30}/></div><span className="eyebrow">LOCALIZATION WORKSPACE</span><h2>XP PS3 Arabic Studio</h2><p>مساحة عمل لبناء مشاريع تعريب ألعاب PlayStation 3، مع فصل أدوات إدارة الترجمة عن محركات تحليل الملفات.</p><span className="tag">إعادة بناء — الإصدار التأسيسي 1.0</span></div><div className="feature-grid"><Feature icon={<FolderKanban/>} title="مشاريع مستقلة" text="حفظ بيانات كل لعبة وترجماتها بشكل منفصل على جهازك."/><Feature icon={<Languages/>} title="محرر ترجمة" text="إدارة النص الأصلي والترجمة العربية وتصدير بيانات المشروع."/><Feature icon={<FileJson/>} title="فحص نصوص" text="قراءة أولية والتحقق من بنية JSON وXML والنصوص."/><Feature icon={<Package/>} title="حزم تعريب" text="إنشاء حزم Debug GameData لتحديث ملفات USRDIR للألعاب المثبتة."/><Feature icon={<Archive/>} title="أرشيف PSARC" text="استخراج واستبدال موارد Zlib وإعادة بناء الأرشيف مع التحقق."/><Feature icon={<ShieldCheck/>} title="شفافية الدعم" text="نوضح بوضوح ما هو متاح وما يحتاج إلى محرك واختبارات إضافية." /></div><div className="callout"><BookOpen size={19}/><p>هذه النسخة هي أساس الواجهة وإدارة الترجمة. أصبح فحص PARAM.SFO وأرشيفات PSARC واستخراجها وإعادة بنائها متاحاً محلياً داخل المتصفح للأرشيفات الشائعة غير المشفرة بضغط Zlib. فحص UDF واستخراج الملفات المدعومة متاحان تجريبياً عبر API اختياري. كما يمكن إنشاء Debug GameData Patch PKG لملفات USRDIR في الألعاب المثبتة على أنظمة CFW المتوافقة. هذا لا يعيد بناء PKG تجاري كامل أو صورة ISO.</p></div></section>}
      </div>
    </main>
    {showCreate && <div className="modal-backdrop" onMouseDown={e => e.target === e.currentTarget && setShowCreate(false)}><div className="modal"><div className="modal-head"><div><h2>إنشاء مشروع لعبة</h2><p>أدخل البيانات الأساسية، ويمكنك تعديلها لاحقاً.</p></div><button className="icon-btn" onClick={() => setShowCreate(false)}><X size={19}/></button></div><label>اسم اللعبة<input autoFocus value={draftName} onChange={e => setDraftName(e.target.value)} placeholder="مثال: Uncharted 2"/></label><label>Title ID <input dir="ltr" value={draftTitle} onChange={e => setDraftTitle(e.target.value)} placeholder="مثال: BCES00509"/></label><div className="modal-actions"><button className="secondary-btn" onClick={() => setShowCreate(false)}>إلغاء</button><button className="primary-btn" onClick={createProject}><Plus size={16}/> إنشاء المشروع</button></div></div></div>}
  </div>;
}
function Dashboard({projects,onOpen,onNavigate}:{projects:Project[];onCreate:()=>void;onOpen:(id:string)=>void;onNavigate:(page:Page)=>void}) {
  const total=projects.reduce((n,p)=>n+p.entries.length,0);
  const steps=[
    {number:"1",title:"اختر ملف اللعبة",text:"اختر صورة ISO من هاتفك. سيبدأ الاستوديو بفحصها وعرض الملفات التي يستطيع قراءتها.",action:"اختيار اللعبة",run:()=>onNavigate("inspector"),icon:<HardDrive size={20}/>},
    {number:"2",title:"افتح ملفات اللعبة",text:"بعد الفحص، اختر الملفات التي تريد العمل عليها. لا تحتاج إلى ضبط إعدادات تقنية.",action:"ملفات اللعبة",run:()=>onNavigate("resources"),icon:<Files size={20}/>},
    {number:"3",title:"عرّب النصوص",text:"أضف ملفات النصوص أو استخرج مورداً مدعوماً، ثم اكتب الترجمة العربية.",action:"ابدأ التعريب",run:()=>onNavigate("translation"),icon:<Languages size={20}/>},
    {number:"4",title:"جهّز ملفات التعريب",text:"نزّل الملفات التي عدّلتها. إنشاء حزمة تثبيت كاملة للعبة ليس مدعوماً بعد.",action:"الملفات الناتجة",run:()=>onNavigate("package"),icon:<Package size={20}/>}
  ];
  return <div className="page-stack"><section className="welcome-panel"><div><span className="eyebrow">XP PS3 ARABIC STUDIO</span><h2>ابدأ باختيار لعبتك،<br/><em>والباقي خطوة بخطوة.</em></h2><p>لا تحتاج إلى إنشاء مشروع يدوياً أولاً. اختر ملف اللعبة لبدء الفحص.</p><button className="primary-btn" onClick={()=>onNavigate("inspector")}><Upload size={17}/> اختيار ملف اللعبة</button></div><div className="welcome-art"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="console-art"><Gamepad2 size={76} strokeWidth={1.15}/></div><span className="art-chip">PS3 / AR</span></div></section><div className="stats-grid"><Stat icon={<FolderKanban/>} label="مشاريع الألعاب" value={projects.length}/><Stat icon={<Languages/>} label="النصوص المضافة" value={total}/><Stat icon={<HardDrive/>} label="مكان الحفظ" value="هذا الجهاز"/><Stat icon={<ShieldCheck/>} label="الملفات الأصلية" value="تبقى آمنة" muted/></div><section className="simple-guide"><div className="section-heading"><div><h2>الطريق المختصر</h2><p>ابدأ باختيار ملف ISO، ثم اتبع الخطوات بالترتيب. الأدوات التقنية موجودة في القسم المتقدم فقط.</p></div></div><div className="guide-grid">{steps.map(step=><article className="guide-step" key={step.number}><div className="guide-step-top"><span>{step.number}</span><div>{step.icon}</div></div><h3>{step.title}</h3><p>{step.text}</p><button className="secondary-btn" onClick={step.run}>{step.action}<ChevronLeft size={15}/></button></article>)}</div><div className="callout guide-note"><CircleHelp size={19}/><p><b>معلومة مهمة عن التعريب</b><br/>ليس كل ملف داخل اللعبة نصاً قابلاً للترجمة. نبدأ بالملفات النصية أو نستخرج ملفاً من أرشيف مدعوم. بعض الألعاب تخزن النصوص داخل صيغ خاصة أو ملفات مشفّرة، وقد تحتاج دعماً إضافياً. البرنامج لا يترجم اللعبة تلقائياً ولا يضمن توافق الحزمة مع كل لعبة أو جهاز.</p></div></section>{projects.length>0 && <><div className="section-heading"><div><h2>مشاريعك الأخيرة</h2><p>اضغط على مشروع لمتابعة التعريب.</p></div><button className="text-btn" onClick={()=>onOpen(projects[0].id)}>متابعة آخر مشروع <ChevronLeft size={16}/></button></div><div className="project-grid">{projects.slice(0,3).map(p=><article className="project-card" key={p.id}><div className="project-card-top"><div className="project-icon"><Gamepad2 size={22}/></div><span className="tag">PS3</span></div><h3>{p.name}</h3><p className="muted">{p.titleId || "لم يحدد رقم اللعبة بعد"}</p><div className="project-meta"><span><Languages size={14}/>{p.entries.length} نص</span><span><Activity size={14}/>{p.region}</span></div><button className="secondary-btn full" onClick={()=>onOpen(p.id)}>متابعة التعريب</button></article>)}</div></>}</div>;
}
function Stat({icon,label,value,muted=false}:{icon:ReactNode;label:string;value:string|number;muted?:boolean}) { return <div className="stat-card"><div className="stat-icon">{icon}</div><div><small>{label}</small><strong className={muted?"muted-value":""}>{value}</strong></div></div>; }
function Feature({icon,title,text}:{icon:ReactNode;title:string;text:string}) { return <div className="feature-card"><div className="feature-icon">{icon}</div><div><b>{title}</b><p>{text}</p></div></div>; }
function Empty({title,text,action}:{title:string;text:string;action?:()=>void}) { return <div className="empty-state"><div className="empty-icon"><Archive size={22}/></div><h3>{title}</h3><p>{text}</p>{action&&<button className="secondary-btn" onClick={action}><Plus size={16}/> إنشاء مشروع</button>}</div>; }
