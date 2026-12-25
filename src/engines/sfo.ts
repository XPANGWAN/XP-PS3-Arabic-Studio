/** Bounds-checked, read-only PARAM.SFO parser for browser-side processing. */
export type SfoValue = string | number;
export type SfoEntry = {
  key: string;
  type: string;
  length: number;
  max_length: number;
  value: SfoValue;
};
export type SfoResult = {
  version: string;
  entry_count: number;
  values: Record<string, SfoValue>;
  entries: SfoEntry[];
};

const MAX_ENTRIES = 4096;
const MAX_FILE_SIZE = 4 * 1024 * 1024;
const decoder = new TextDecoder("utf-8", { fatal: true });

export function parseSfo(input: ArrayBuffer): SfoResult {
  const data = new Uint8Array(input);
  if (data.byteLength < 20) throw new Error("ملف PARAM.SFO أصغر من ترويسة الملف.");
  if (data.byteLength > MAX_FILE_SIZE) throw new Error("حجم PARAM.SFO يتجاوز 4 MiB.");
  if (data[0] !== 0 || data[1] !== 0x50 || data[2] !== 0x53 || data[3] !== 0x46) {
    throw new Error("توقيع PARAM.SFO غير صالح.");
  }

  const view = new DataView(input);
  const version = view.getUint32(4, true);
  const keyOffset = view.getUint32(8, true);
  const dataOffset = view.getUint32(12, true);
  const count = view.getUint32(16, true);
  if (count > MAX_ENTRIES) throw new Error("عدد حقول PARAM.SFO يتجاوز الحد الآمن.");

  const entriesStart = 20;
  const entriesEnd = entriesStart + count * 16;
  if (entriesEnd > data.byteLength) throw new Error("جدول الحقول يتجاوز نهاية الملف.");
  if (!(entriesEnd <= keyOffset && keyOffset <= dataOffset && dataOffset <= data.byteLength)) {
    throw new Error("إزاحات جداول PARAM.SFO غير صالحة.");
  }

  const values: Record<string, SfoValue> = {};
  const entries: SfoEntry[] = [];
  for (let index = 0; index < count; index++) {
    const pos = entriesStart + index * 16;
    const keyRel = view.getUint16(pos, true);
    const format = view.getUint16(pos + 2, true);
    const valueLength = view.getUint32(pos + 4, true);
    const valueMax = view.getUint32(pos + 8, true);
    const valueRel = view.getUint32(pos + 12, true);

    const keyPos = keyOffset + keyRel;
    if (keyPos < keyOffset || keyPos >= dataOffset) throw new Error(`الحقل ${index}: موضع المفتاح خارج الجدول.`);
    let keyEnd = keyPos;
    while (keyEnd < dataOffset && data[keyEnd] !== 0) keyEnd++;
    if (keyEnd >= dataOffset) throw new Error(`الحقل ${index}: المفتاح غير منتهٍ بصفر.`);
    let key: string;
    try { key = decoder.decode(data.subarray(keyPos, keyEnd)); }
    catch { throw new Error(`الحقل ${index}: المفتاح ليس UTF-8 صالحاً.`); }
    if (!key) throw new Error(`الحقل ${index}: المفتاح فارغ.`);
    if (Object.prototype.hasOwnProperty.call(values, key)) throw new Error(`مفتاح PARAM.SFO مكرر: ${key}`);

    const valuePos = dataOffset + valueRel;
    const valueEnd = valuePos + valueLength;
    if (valuePos < dataOffset || valueEnd > data.byteLength || valueLength > valueMax) {
      throw new Error(`الحقل ${index} (${key}): قيمة الحقل تتجاوز حدود الملف.`);
    }
    const raw = data.subarray(valuePos, valueEnd);
    let value: SfoValue;
    let type: string;
    if (format === 0x0204) {
      let end = raw.length;
      while (end > 0 && raw[end - 1] === 0) end--;
      try { value = decoder.decode(raw.subarray(0, end)); }
      catch { throw new Error(`الحقل ${index} (${key}): قيمة النص ليست UTF-8 صالحة؛ أُوقف التحليل بدلاً من استبدال الأحرف بصمت.`); }
      type = "string";
    } else if (format === 0x0402) {
      if (raw.length !== 4) throw new Error(`الحقل ${index} (${key}): يجب أن يكون العدد 4 بايت.`);
      value = new DataView(raw.buffer, raw.byteOffset, raw.byteLength).getUint32(0, true);
      type = "integer";
    } else {
      let binary = "";
      for (let offset = 0; offset < raw.length; offset += 0x8000) {
        binary += String.fromCharCode(...raw.subarray(offset, Math.min(offset + 0x8000, raw.length)));
      }
      value = btoa(binary);
      type = format === 0x0404 ? "binary-base64" : `unknown-0x${format.toString(16).padStart(4, "0")}-base64`;
    }
    values[key] = value;
    entries.push({ key, type, length: valueLength, max_length: valueMax, value });
  }
  return {
    version: "0x" + version.toString(16).padStart(8, "0"),
    entry_count: count,
    values,
    entries
  };
}
