/** Bounded browser-side reader for common unencrypted PSARC archives. */
export const MAX_PSARC_BYTES = 300 * 1024 * 1024;
export const MAX_PSARC_ENTRY_BYTES = 64 * 1024 * 1024;
const MAX_ENTRIES = 10_000;
const MAX_TOTAL_BYTES = 256 * 1024 * 1024;
const MAX_MANIFEST_BYTES = 4 * 1024 * 1024;

export type PsarcFile = { path: string; size: number; blocks: number };
type Entry = { path: string; digest: Uint8Array; firstBlock: number; size: number; offset: number; blocks: number };
type Archive = { bytes: Uint8Array; compression: string; blockSize: number; flags: number; blockSizes: number[]; entries: Entry[] };

const fail = (message: string): never => { throw new Error(message); };
const u40 = (b: Uint8Array, p: number) => b[p] * 0x10000000000 + b[p+1] * 0x100000000 + b[p+2] * 0x1000000 + b[p+3] * 0x10000 + b[p+4] * 0x100 + b[p+5-1];
const readU40 = (b: Uint8Array, p: number) => b[p] * 0x100000000 + b[p+1] * 0x1000000 + b[p+2] * 0x10000 + b[p+3] * 0x100 + b[p+4];
const safePath = (path: string, flags: number) => {
  if (!path || path.length > 1024 || path.includes("\\") || /[\x00-\x1f]/.test(path)) fail("مسار PSARC غير صالح.");
  const check = (flags & 2) && path.startsWith("/") ? path.slice(1) : path;
  const parts = check.split("/");
  if (check.startsWith("/") || parts.some(p => !p || p === "." || p === ".." || p.length > 255)) fail("مسار PSARC مطلق أو يحتوي على اجتياز للمجلدات.");
  return path;
};

// Small, dependency-free MD5 implementation for validating PSARC manifest names.
function md5(input: Uint8Array): Uint8Array {
  const length = input.length;
  const paddedLength = (((length + 8) >>> 6) + 1) * 64;
  const data = new Uint8Array(paddedLength);
  data.set(input); data[length] = 0x80;
  const bits = length * 8;
  const view = new DataView(data.buffer);
  view.setUint32(paddedLength - 8, bits >>> 0, true);
  view.setUint32(paddedLength - 4, Math.floor(bits / 0x100000000), true);
  const shifts = [7,12,17,22,5,9,14,20,4,11,16,23,6,10,15,21];
  const k = Array.from({length:64},(_,i)=>Math.floor(Math.abs(Math.sin(i+1))*0x100000000)>>>0);
  let a0=0x67452301,b0=0xefcdab89,c0=0x98badcfe,d0=0x10325476;
  const rol=(x:number,n:number)=>(x<<n)|(x>>>(32-n));
  for(let off=0;off<paddedLength;off+=64){
    const m=Array.from({length:16},(_,i)=>view.getUint32(off+i*4,true));
    let a=a0,b=b0,c=c0,d=d0;
    for(let i=0;i<64;i++){
      let f:number,g:number,s:number;
      if(i<16){f=(b&c)|(~b&d);g=i;s=shifts[i%4];}
      else if(i<32){f=(d&b)|(~d&c);g=(5*i+1)%16;s=shifts[4+i%4];}
      else if(i<48){f=b^c^d;g=(3*i+5)%16;s=shifts[8+i%4];}
      else{f=c^(b|~d);g=(7*i)%16;s=shifts[12+i%4];}
      const next=d; d=c; c=b; b=(b+rol((a+f+k[i]+m[g])|0,s))|0; a=next;
    }
    a0=(a0+a)|0;b0=(b0+b)|0;c0=(c0+c)|0;d0=(d0+d)|0;
  }
  const out=new Uint8Array(16),ov=new DataView(out.buffer);
  [a0,b0,c0,d0].forEach((v,i)=>ov.setUint32(i*4,v>>>0,true));
  return out;
}
const equal=(a:Uint8Array,b:Uint8Array)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
function range(bytes:Uint8Array,offset:number,length:number):Uint8Array{
  if(!Number.isSafeInteger(offset)||!Number.isSafeInteger(length)||offset<0||length<0||offset+length>bytes.length)fail("بنية PSARC تشير إلى بيانات خارج الملف.");
  return bytes.subarray(offset,offset+length);
}
async function inflateBlock(block:Uint8Array,expected:number):Promise<Uint8Array>{
  if(typeof DecompressionStream==="undefined")fail("هذا المتصفح لا يدعم فك ضغط Zlib محلياً.");
  try{
    const stream=new Blob([block]).stream().pipeThrough(new DecompressionStream("deflate"));
    const result=new Uint8Array(await new Response(stream).arrayBuffer());
    if(result.length!==expected)fail("حجم كتلة Zlib بعد فك الضغط غير متوقع.");
    return result;
  }catch(error){if(error instanceof Error&&error.message.includes("حجم كتلة"))throw error;fail("كتلة Zlib تالفة أو غير مدعومة.");}
}
async function extractEntry(archive:Archive,entry:Entry,maxBytes=MAX_PSARC_ENTRY_BYTES):Promise<Uint8Array>{
  if(entry.size>maxBytes)fail("حجم الملف يتجاوز حد الاستخراج 64 MiB.");
  if(entry.firstBlock+entry.blocks>archive.blockSizes.length)fail("سجلات كتل الملف ناقصة.");
  const parts:Uint8Array[]=[];let cursor=entry.offset,remaining=entry.size,total=0;
  for(let i=0;i<entry.blocks;i++){
    const stored=archive.blockSizes[entry.firstBlock+i]||archive.blockSize;
    const expected=Math.min(archive.blockSize,remaining);
    if(stored<=0||stored>archive.blockSize+1024)fail("حجم كتلة PSARC غير صالح.");
    const block=range(archive.bytes,cursor,stored);cursor+=stored;
    let plain:Uint8Array;
    if(archive.compression==="zlib"&&stored!==expected)plain=await inflateBlock(block,expected);
    else plain=block;
    if(plain.length!==expected)fail("كتلة PSARC لا تطابق الحجم المتوقع.");
    parts.push(plain);remaining-=expected;total+=plain.length;
  }
  if(remaining!==0||total!==entry.size)fail("كتل PSARC لا تغطي حجم الملف المعلن.");
  const output=new Uint8Array(total);let offset=0;
  for(const part of parts){output.set(part,offset);offset+=part.length;}
  return output;
}
async function parse(input:ArrayBuffer):Promise<Archive>{
  const bytes=new Uint8Array(input);
  if(bytes.length<32||bytes.length>MAX_PSARC_BYTES)fail("حجم أرشيف PSARC خارج النطاق المدعوم (300 MiB).");
  if(String.fromCharCode(...bytes.subarray(0,4))!=="PSAR")fail("توقيع PSARC غير موجود.");
  const view=new DataView(input),compressionBytes=bytes.subarray(8,12);
  const compression=String.fromCharCode(...compressionBytes);
  const tocLength=view.getUint32(12,false),entrySize=view.getUint32(16,false),count=view.getUint32(20,false);
  const blockSize=view.getUint32(24,false),flags=view.getUint32(28,false);
  if(entrySize!==30)fail("يدعم المحرك سجلات TOC بحجم 30 بايت فقط.");
  if(count<1||count>MAX_ENTRIES)fail("عدد ملفات PSARC خارج الحد الآمن.");
  if(blockSize<1024||blockSize>65536)fail("حجم كتلة PSARC يجب أن يكون بين 1 و64 KiB.");
  if(flags&~3)fail("الأرشيف مشفر أو يحتوي أعلاماً غير مدعومة.");
  if(compression!=="zlib"&&compressionBytes.some(v=>v!==0))fail("يدعم المحرك ضغط Zlib أو البيانات الخام فقط.");
  const entriesEnd=32+count*30;
  if(tocLength<entriesEnd||tocLength>bytes.length||(tocLength-entriesEnd)%2)fail("حدود جدول PSARC غير صالحة.");
  const blockCount=(tocLength-entriesEnd)/2;
  if(blockCount>1_000_000)fail("جدول كتل PSARC يتجاوز الحد الآمن.");
  const blockSizes:number[]=[];
  for(let i=0;i<blockCount;i++){const v=view.getUint16(entriesEnd+i*2,false);if(v&&v>blockSize+1024)fail("جدول الكتل يحتوي حجماً زائداً.");blockSizes.push(v);}
  const provisional:Entry[]=[];const intervals:Array<[number,number]>=[];let total=0;
  for(let i=0;i<count;i++){
    const p=32+i*30,digest=bytes.slice(p,p+16),firstBlock=view.getUint32(p+16,false);
    const size=readU40(bytes,p+20),offset=readU40(bytes,p+25),blocks=Math.ceil(size/blockSize);
    if(size>MAX_PSARC_ENTRY_BYTES)fail("يوجد ملف يتجاوز حد 64 MiB.");
    if(firstBlock+blocks>blockCount)fail("ملف PSARC يشير إلى سجلات كتل غير موجودة.");
    if(offset<tocLength||offset>bytes.length)fail("إزاحة بيانات PSARC خارج منطقة البيانات.");
    let stored=0;for(let n=0;n<blocks;n++)stored+=blockSizes[firstBlock+n]||blockSize;
    if(offset+stored>bytes.length)fail("بيانات أحد ملفات PSARC تتجاوز نهاية الأرشيف.");
    if(stored)intervals.push([offset,offset+stored]);
    total+=size;if(total>MAX_TOTAL_BYTES)fail("محتوى PSARC بعد فك الضغط يتجاوز 256 MiB.");
    provisional.push({path:"",digest,firstBlock,size,offset,blocks});
  }
  intervals.sort((a,b)=>a[0]-b[0]);
  for(let i=1;i<intervals.length;i++)if(intervals[i][0]<intervals[i-1][1])fail("نطاقات بيانات ملفات PSARC متداخلة.");
  const archive:Archive={bytes,compression,blockSize,flags,blockSizes,entries:provisional};
  const manifest=await extractEntry(archive,provisional[0],MAX_MANIFEST_BYTES);
  let names:string[];
  try{names=new TextDecoder("utf-8",{fatal:true}).decode(manifest).split(/\r?\n/);}
  catch{fail("قائمة أسماء PSARC ليست UTF-8 صالحاً.");}
  if(names.length!==count-1||names.some(n=>!n))fail("عدد مسارات قائمة PSARC لا يطابق جدول الملفات.");
  const seen=new Set<string>(),entries:Entry[]=[];
  for(let i=1;i<provisional.length;i++){
    const path=safePath(names[i-1],flags);
    if(seen.has(path))fail("قائمة PSARC تحتوي مسارات مكررة.");seen.add(path);
    if(!equal(md5(new TextEncoder().encode(path)),provisional[i].digest))fail("بصمة اسم ملف PSARC لا تطابق قائمة الأسماء.");
    entries.push({...provisional[i],path});
  }
  archive.entries=entries;return archive;
}
export async function inspectPsarc(input:ArrayBuffer):Promise<{compression:string;block_size:number;flags:number;file_count:number;files:PsarcFile[]}>{
  const archive=await parse(input);
  return {compression:archive.compression==="zlib"?"zlib":"none",block_size:archive.blockSize,flags:archive.flags,file_count:archive.entries.length,files:archive.entries.map(e=>({path:e.path,size:e.size,blocks:e.blocks}))};
}
export async function extractPsarcFile(input:ArrayBuffer,path:string):Promise<Uint8Array>{
  const archive=await parse(input);safePath(path,archive.flags);
  const entry=archive.entries.find(e=>e.path===path);
  if(!entry)fail("المسار المطلوب غير موجود داخل PSARC.");
  return extractEntry(archive,entry);
}
