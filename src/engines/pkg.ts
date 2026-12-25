/** Restricted browser-side PS3 debug GameData patch PKG writer. Not retail NPDRM. */
export const MAX_PKG_FILES=500,MAX_PKG_FILE_BYTES=128*1024*1024,MAX_PKG_TOTAL_BYTES=128*1024*1024;
const fail=(m:string):never=>{throw new Error(m);};
const align16=(n:number)=>Math.ceil(n/16)*16;
const be=(v:DataView,p:number,n:number,bits:16|32|64)=>{if(bits===16)v.setUint16(p,n,false);else if(bits===32)v.setUint32(p,n,false);else v.setBigUint64(p,BigInt(n),false);};
async function sha1(data:Uint8Array):Promise<Uint8Array>{return new Uint8Array(await crypto.subtle.digest("SHA-1",data.slice().buffer as ArrayBuffer));}
function keyContext(seed:Uint8Array):Uint8Array{
 if(seed.length!==16)fail("بذرة تشفير PKG غير صالحة.");
 const c=new Uint8Array(64);c.set(seed.subarray(0,8),0);c.set(seed.subarray(0,8),8);c.set(seed.subarray(8),16);c.set(seed.subarray(8),24);return c;
}
async function cryptAdvance(context:Uint8Array,payload:Uint8Array):Promise<Uint8Array>{
 const output=new Uint8Array(payload.length);
 for(let off=0;off<payload.length;off+=16){
  const mask=await sha1(context.subarray(0,64)),len=Math.min(16,payload.length-off);
  for(let i=0;i<len;i++)output[off+i]=payload[off+i]^mask[i];
  const view=new DataView(context.buffer,context.byteOffset+56,8);
  view.setBigUint64(0,(view.getBigUint64(0,false)+1n)&0xffffffffffffffffn,false);
 }return output;
}
function normalize(path:string):string{
 if(typeof path!=="string"||!path||path.length>1024)fail("مسار الحزمة يجب أن يكون نسبياً وغير فارغ.");
 if(path.includes("\\")||path.startsWith("/")||/[\x00-\x1f]/.test(path))fail("المسارات المطلقة أو الشرطة العكسية أو محارف التحكم غير مسموحة.");
 if(path.slice(0,9).toLowerCase()==="ps3_game/")path=path.slice(9);
 const parts=path.split("/");
 if(parts.some(p=>!p||p==="."||p===".."||p.length>255))fail("مسار الحزمة يحتوي مكوناً غير صالح.");
 if(parts.length<2||parts[0].toLowerCase()!=="usrdir")fail("ملفات الترجمة يجب أن تكون داخل PS3_GAME/USRDIR.");
 parts[0]="USRDIR";
 const name=parts[parts.length-1].toLowerCase();
 if(name==="eboot.bin"||/\.(self|sprx|edat|rap|rif|pkg|iso|elf|dll|so)$/.test(name))fail("لا تقبل ملفات التنفيذ أو الترخيص أو الحزم داخل حزمة الترجمة.");
 return parts.join("/");
}
type Entry={path:string;name:Uint8Array;data:Uint8Array;flags:number};
function prepare(files:Array<{path:string;data:Uint8Array}>):Entry[]{
 if(!files.length||files.length>MAX_PKG_FILES)fail("اختر من 1 إلى 500 ملف.");
 const entries:Entry[]=[],seen=new Set<string>();let total=0;
 for(const file of files){
  const path=normalize(file.path);
  if(seen.has(path))fail("مسار حزمة مكرر: "+path);seen.add(path);
  if(!(file.data instanceof Uint8Array)||!file.data.length)fail("ملف مورد فارغ أو غير صالح: "+path);
  if(file.data.length>MAX_PKG_FILE_BYTES)fail("ملف المورد يتجاوز 128 MiB: "+path);
  total+=file.data.length;if(total>MAX_PKG_TOTAL_BYTES)fail("إجمالي ملفات الحزمة يتجاوز 128 MiB.");
  entries.push({path,name:new TextEncoder().encode(path),data:file.data,flags:0x80000003});
 }
 const dirs=new Set<string>();
 for(const e of entries){let parent=e.path.slice(0,e.path.lastIndexOf("/"));while(parent){dirs.add(parent);parent=parent.slice(0,parent.lastIndexOf("/"));}}
 if(dirs.size+entries.length>4096)fail("عدد إدخالات مجلدات الحزمة يتجاوز الحد.");
 const comparePath=(a:string,b:string)=>{const x=Array.from(a,ch=>ch.codePointAt(0)!);const y=Array.from(b,ch=>ch.codePointAt(0)!);for(let i=0;i<Math.min(x.length,y.length);i++){if(x[i]!==y[i])return x[i]-y[i];}return x.length-y.length;};
 const directoryEntries=[...dirs].sort(comparePath).map(path=>({path,name:new TextEncoder().encode(path),data:new Uint8Array(),flags:0x80000004}));
 return [...directoryEntries,...entries.sort((a,b)=>comparePath(a.path,b.path))];
}
export async function buildDebugGameDataPatchPkg(titleId:string,files:Array<{path:string;data:Uint8Array}>):Promise<Uint8Array>{
 if(!/^[A-Z0-9]{9}$/i.test(titleId))fail("Title ID يجب أن يتكون من 9 أحرف أو أرقام.");
 titleId=titleId.toUpperCase();const entries=prepare(files),count=entries.length;
 let nameCursor=0x20*count;const nameOffsets:number[]=[],dataOffsets:number[]=[];
 for(const e of entries){nameOffsets.push(nameCursor);nameCursor+=align16(e.name.length);}
 let dataCursor=nameCursor;for(const e of entries){dataOffsets.push(dataCursor);dataCursor+=align16(e.data.length);}
 const tableLength=nameCursor;
 const table=new Uint8Array(tableLength),tv=new DataView(table.buffer);
 for(let i=0;i<count;i++){
  const p=i*0x20,e=entries[i];
  be(tv,p,nameOffsets[i],32);be(tv,p+4,e.name.length,32);be(tv,p+8,dataOffsets[i],64);be(tv,p+16,e.data.length,64);be(tv,p+24,e.flags,32);be(tv,p+28,0,32);
 }
 let cursor=0x20*count;
 for(const e of entries){table.set(e.name,cursor);cursor+=align16(e.name.length);}
 const dataSize=table.length+entries.reduce((n,e)=>n+align16(e.data.length),0),totalSize=dataSize+0x1a0;
 const contentId=new TextEncoder().encode("CUSTOM-"+titleId+"_00-0000000000000000");
 if(contentId.length>0x30)fail("معرّف محتوى PKG يتجاوز مساحة الرأس.");
 const packHeader=(qa:Uint8Array,license:Uint8Array,cid:Uint8Array)=>{
  const h=new Uint8Array(0x80),v=new DataView(h.buffer);
  be(v,0,0x7f504b47,32);be(v,4,0,16);be(v,6,1,16);be(v,8,0xc0,32);be(v,12,5,32);be(v,16,0x80,32);be(v,20,count,32);be(v,24,totalSize,64);be(v,32,0x140,64);be(v,40,dataSize,64);
  h.set(cid,0x30);h.set(qa,0x60);h.set(license,0x70);return h;
 };
 const zeros16=new Uint8Array(16),emptyHeader=packHeader(zeros16,zeros16,new Uint8Array(0x30));
 const qa=(await sha1(concat(table,emptyHeader,table))).subarray(0,16);
 const licenseContext=keyContext(qa);licenseContext.fill(255,56,64);
 const klicensee=await cryptAdvance(licenseContext,new Uint8Array(16));
 const header=packHeader(qa,klicensee,contentId),headerSha=(await sha1(header)).slice(3,19);
 const metadata=new Uint8Array(0x40),mv=new DataView(metadata.buffer);
 const values=[1,4,3,2,4,4,3,4,8,4,8];values.forEach((x,i)=>be(mv,i*4,x,32));
 be(mv,44,0,16);be(mv,46,0,16);mv.setFloat32(48,dataSize,false);be(mv,52,5,32);be(mv,56,4,32);be(mv,60,0x1061,16);be(mv,62,0,16);
 const metadataSha=(await sha1(metadata)).slice(3,19),metadataPad=new Uint8Array(0x30);
 const metadataEnc1=await cryptAdvance(keyContext(metadataSha),metadataPad);
 const metadataEnc2=await cryptAdvance(keyContext(headerSha),metadataEnc1);
 const context=keyContext(qa),encryptedTable=await cryptAdvance(context,table);
 const output=new Uint8Array(totalSize);let pos=0;
 const write=(v:Uint8Array)=>{output.set(v,pos);pos+=v.length;};
 write(header);write(headerSha);write(metadataEnc2);write(metadata);write(metadataSha);write(metadataEnc1);write(encryptedTable);
 for(const e of entries){if(e.data.length){write(await cryptAdvance(context,e.data));const pad=align16(e.data.length)-e.data.length;if(pad){pos+=pad;}}}
 if(pos+0x60!==totalSize)fail("حجم PKG الناتج لا يطابق الرأس.");
 return output;
}
function concat(...parts:Uint8Array[]):Uint8Array{const size=parts.reduce((n,p)=>n+p.length,0),out=new Uint8Array(size);let at=0;for(const p of parts){out.set(p,at);at+=p.length;}return out;}
