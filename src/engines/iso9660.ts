/** Bounded read-only ISO-9660 directory reader and single-file extractor. */
export type IsoFileItem={path:string;size:number;extent:number;isDirectory:boolean;multiExtent:boolean};
const SECTOR=2048,MAX_DIR=4*1024*1024,MAX_ENTRIES=10000,MAX_DEPTH=8,MAX_FILE=32*1024*1024;
const bad=(s:string):never=>{throw new Error(s);};
async function readRange(file:File,offset:number,length:number):Promise<Uint8Array>{
 if(!Number.isSafeInteger(offset)||!Number.isSafeInteger(length)||offset<0||length<0||offset+length>file.size)bad("موقع بيانات ISO خارج حدود الصورة.");
 return new Uint8Array(await file.slice(offset,offset+length).arrayBuffer());
}
const le16=(b:Uint8Array,p:number)=>b[p]|b[p+1]<<8;
const le32=(b:Uint8Array,p:number)=>(b[p]|b[p+1]<<8|b[p+2]<<16|b[p+3]<<24)>>>0;
const be16=(b:Uint8Array,p:number)=>(b[p]<<8)|b[p+1];
const be32=(b:Uint8Array,p:number)=>(b[p]*0x1000000+b[p+1]*0x10000+b[p+2]*0x100+b[p+3])>>>0;
function parseRecord(b:Uint8Array,p:number,end:number,joliet=false,rootRecord=false):IsoFileItem|null{
 const n=b[p];if(!n)return null;if(n<34||p+n>end)bad("سجل دليل ISO-9660 مقطوع.");
 const extent=le32(b,p+2)+b[p+1],size=le32(b,p+10);
 if(extent!==be32(b,p+6)||size!==be32(b,p+14))bad("نسختا Little/Big Endian في سجل ISO غير متطابقتين.");
 const flags=b[p+25],idLen=b[p+32];if(b[p+26]!==0||b[p+27]!==0)bad("ملفات ISO المتداخلة/interleaved غير مدعومة.");if(33+idLen>n)bad("اسم ملف ISO يتجاوز حدود السجل.");
 if(idLen===1&&(b[p+33]===1||(b[p+33]===0&&!rootRecord)))return null;
 let name="";
 const rootIdentifier=rootRecord&&idLen===1&&b[p+33]===0;
 if(!rootIdentifier){if(joliet){if(idLen%2)bad("اسم Joliet يحتوي طولاً فردياً غير صالح.");try{name=new TextDecoder("utf-16be",{fatal:true}).decode(b.subarray(p+33,p+33+idLen));}catch{bad("اسم Joliet ليس UCS-2 صالحاً.");}}
 else for(let i=0;i<idLen;i++)name+=String.fromCharCode(b[p+33+i]);}
 name=name.replace(/;\d+$/,"").replace(/\.$/,"");
 if((!name&&!rootRecord)||name==="."||name===".."||name.includes("/")||name.includes("\\")||/[\x00-\x1f]/.test(name))bad("اسم ملف ISO غير آمن.");
 return {path:name,size,extent,isDirectory:(flags&2)!==0,multiExtent:(flags&0x80)!==0};
}
async function walk(file:File,dir:IsoFileItem,prefix:string,depth:number,volumeSectors:number,joliet:boolean,seen:Set<string>,paths:Set<string>,count:{n:number;bytes:number},out:IsoFileItem[]):Promise<void>{
 if(depth>MAX_DEPTH)bad("تجاوز عمق مجلدات ISO الحد الآمن.");
 if(dir.multiExtent||dir.size>MAX_DIR)bad("المجلد متعدد الامتدادات أو يتجاوز 4 MiB.");
 if(dir.extent+Math.ceil(dir.size/SECTOR)>volumeSectors)bad("امتداد مجلد ISO يتجاوز حجم الصورة المعلن.");
 count.bytes+=dir.size;if(count.bytes>64*1024*1024)bad("إجمالي بيانات المجلدات يتجاوز حد 64 MiB.");
 const key=dir.extent+":"+dir.size;if(seen.has(key))bad("تم اكتشاف حلقة في شجرة مجلدات ISO.");seen.add(key);
 const bytes=await readRange(file,dir.extent*SECTOR,dir.size);let p=0;
 while(p<bytes.length){const n=bytes[p];if(!n){p+=SECTOR-p%SECTOR;continue;}
  const item=parseRecord(bytes,p,bytes.length,joliet);if(item){if(item.extent+Math.ceil(item.size/SECTOR)>volumeSectors)bad("امتداد عنصر ISO يتجاوز حجم الصورة المعلن.");const path=prefix?prefix+"/"+item.path:item.path;if(path.length>1024)bad("مسار ملف ISO طويل جداً.");
   count.n++;if(count.n>MAX_ENTRIES)bad("عدد ملفات ISO يتجاوز 10000 عنصر.");
   if(paths.has(path))bad("توجد أسماء ملفات متكررة بعد إزالة رقم إصدار ISO؛ أُوقف الفحص لتجنب استخراج ملف خاطئ.");paths.add(path);const entry={...item,path};out.push(entry);if(entry.isDirectory)await walk(file,entry,path,depth+1,volumeSectors,joliet,seen,paths,count,out);
  }p+=n;
 }seen.delete(key);
}
async function rootOf(file:File){
 if(file.size<17*SECTOR)bad("صورة ISO أصغر من موضع واصف الحجم القياسي.");
 const total=Math.floor(file.size/SECTOR);
 let primary:{root:IsoFileItem;volumeId:string;sectors:number;joliet:boolean}|null=null;
 let supplementary:{root:IsoFileItem;volumeId:string;sectors:number;joliet:boolean;level:number}|null=null;
 for(let s=16;s<Math.min(total,64);s++){
  const b=await readRange(file,s*SECTOR,SECTOR);
  if(String.fromCharCode(...b.subarray(1,6))!=="CD001"||b[6]!==1)continue;
  if(b[0]===255)break;
  if(b[0]!==1&&b[0]!==2)continue;
  const block=le16(b,128),sectors=le32(b,80);
  if(block!==be16(b,130)||sectors!==be32(b,84))bad("نسختا Little/Big Endian في واصف حجم ISO غير متطابقتين.");
  if(block!==SECTOR)bad("يدعم محرك ISO-9660 كتل 2048 بايت فقط.");
  if(!sectors||sectors>total)bad("حجم ISO المعلن يتجاوز حجم الملف.");
  const isJoliet=b[0]===2;
  const escape=String.fromCharCode(...b.subarray(88,91));
  const level=escape==="%/@"?1:escape==="%/C"?2:escape==="%/E"?3:0;
  if(isJoliet&&!level)continue;
  const root=parseRecord(b,156,190,isJoliet,true);
  if(!root||!root.isDirectory)return bad("سجل مجلد ISO الرئيسي غير صالح.");
  if(root.extent+Math.ceil(root.size/SECTOR)>sectors)bad("مجلد ISO الرئيسي يتجاوز حدود الصورة.");
  let volumeId="";
  try{volumeId=isJoliet?new TextDecoder("utf-16be",{fatal:true}).decode(b.subarray(40,72)).replace(/[\\x00 ]+$/g,""):new TextDecoder("ascii").decode(b.subarray(40,72)).replace(/[\\x00 ]+$/g,"");}
  catch{bad("اسم وحدة تخزين Joliet غير صالح.");}
  const candidate={root,volumeId,sectors,joliet:isJoliet};
  if(isJoliet){if(!supplementary||level>supplementary.level)supplementary={...candidate,level};}
  else if(!primary)primary=candidate;
 }
 const selected=supplementary||primary;
 if(!selected)return bad("لم يتم العثور على واصف حجم ISO-9660 أو Joliet صالح.");
 return selected;
}
export async function inspectIso9660(file:File):Promise<{volume_identifier:string;volume_sectors:number;files:IsoFileItem[]}>{
 const {root,volumeId,sectors,joliet}=await rootOf(file),files:IsoFileItem[]=[];
 await walk(file,root,"",0,sectors,joliet,new Set(),new Set(),{n:0,bytes:0},files);
 return {volume_identifier:volumeId,volume_sectors:sectors,files};
}
export async function extractIso9660File(file:File,path:string):Promise<Uint8Array>{
 if(!path||path.length>1024||path.startsWith("/")||path.includes("\\")||path.split("/").some(x=>!x||x==="."||x===".."||x.length>255))bad("مسار استخراج ISO غير صالح.");
 const listing=await inspectIso9660(file),item=listing.files.find(x=>x.path===path);
 if(!item)return bad("الملف المطلوب غير موجود في ISO-9660.");
 if(item.isDirectory||item.multiExtent)bad("المسار مجلد أو ملف متعدد الامتدادات غير مدعوم.");
 if(item.size>MAX_FILE)bad("الملف يتجاوز حد الاستخراج 32 MiB.");
 if(item.extent+Math.ceil(item.size/SECTOR)>listing.volume_sectors)bad("امتداد الملف يتجاوز حدود ISO المعلنة.");
 return readRange(file,item.extent*SECTOR,item.size);
}
export async function extractIso9660Files(file:File,paths:string[],maxFiles=100,maxTotalBytes=3*1024*1024):Promise<{files:Array<{path:string;bytes:Uint8Array}>;skipped:number}>{
 if(paths.length>maxFiles)bad("عدد الملفات المطلوب يتجاوز الحد الآمن للاستخراج الجماعي.");
 const listing=await inspectIso9660(file),files:Array<{path:string;bytes:Uint8Array}>=[];let total=0,skipped=0;
 for(const path of paths){
  if(!path||path.length>1024||path.startsWith("/")||path.includes("\\")||path.split("/").some(x=>!x||x==="."||x===".."||x.length>255)){skipped++;continue;}
  const item=listing.files.find(x=>x.path===path);
  if(!item||item.isDirectory||item.multiExtent||item.size>1024*1024||total+item.size>maxTotalBytes){skipped++;continue;}
  if(item.extent+Math.ceil(item.size/SECTOR)>listing.volume_sectors){skipped++;continue;}
  try{const bytes=await readRange(file,item.extent*SECTOR,item.size);files.push({path,bytes});total+=bytes.byteLength;}catch{skipped++;}
 }
 return{files,skipped};
}
