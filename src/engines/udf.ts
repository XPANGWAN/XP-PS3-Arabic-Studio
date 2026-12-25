/** Bounded read-only UDF 1.02/1.50/2.00/2.01 Type-1 reader. */
export type UdfItem={name:string;is_directory:boolean;is_deleted:boolean;is_parent:boolean;icb:{length:number;type:number;location:number;partition:number};file_entry_status:string;file_type?:number;size?:number;children?:UdfItem[]};
export type UdfInspection={detected:boolean;revision:string|null;volume_identifier:string;logical_volume_identifier:string;files:UdfItem[];warnings:string[];sectors:number};
const SECTOR=2048,MAX_VDS=4*1024*1024,MAX_DIR=4*1024*1024,MAX_ENTRIES=10000,MAX_DEPTH=8,MAX_FILE=32*1024*1024;
function anchorCandidates(total:number){return [...new Set([256,total-256,total-1].filter(s=>Number.isInteger(s)&&s>=0&&s<total))];}
const bad=(m:string):never=>{throw new Error(m);};
const u16=(b:Uint8Array,p:number)=>b[p]|b[p+1]<<8;
const u32=(b:Uint8Array,p:number)=>(b[p]|b[p+1]<<8|b[p+2]<<16|b[p+3]<<24)>>>0;
const u64=(b:Uint8Array,p:number)=>Number(new DataView(b.buffer,b.byteOffset+p,8).getBigUint64(0,true));
const tagCrc=(b:Uint8Array)=>{let crc=0;for(const x of b){crc^=x<<8;for(let i=0;i<8;i++)crc=(crc&0x8000)?((crc<<1)^0x1021)&65535:(crc<<1)&65535;}return crc;};
function tag(b:Uint8Array,sector:number){if(b.length!==SECTOR)return null;const id=u16(b,0),len=u16(b,10),sum=(b[0]+b[1]+b[2]+b[3]+b[5]+b[6]+b[7]+b[8]+b[9]+b[10]+b[11]+b[12]+b[13]+b[14]+b[15])&255;if(sum!==b[4]||len>SECTOR-16||tagCrc(b.subarray(16,16+len))!==u16(b,8)||u32(b,12)!==sector)return null;return id;}
function dstr(b:Uint8Array){if(!b.length)return"";const enc=b[b.length-1],p=b.subarray(0,b.length-1);try{return enc===8?new TextDecoder("latin1").decode(p):enc===16?new TextDecoder("utf-16be").decode(p):"";}catch{return"";}}
function cs0(b:Uint8Array){if(!b.length)return"";try{return b[0]===8?new TextDecoder("latin1").decode(b.subarray(1)):b[0]===16?new TextDecoder("utf-16be").decode(b.subarray(1)):"";}catch{return"";}}
async function read(file:File,sector:number,count=1){const off=sector*SECTOR,len=count*SECTOR;if(!Number.isSafeInteger(off)||sector<0||count<0||off+len>file.size)bad("امتداد UDF خارج حدود الصورة.");return new Uint8Array(await file.slice(off,off+len).arrayBuffer());}
type Part={number:number;start:number;length:number};type Map1={kind:"type1"|"unsupported";partition:number};
type LV={blockSize:number;fsd:{length:number;type:number;location:number;partition:number};maps:Map1[]};
type Icb={length:number;type:number;location:number;partition:number};
type FE={status:string;fileType:number;size:number;adType:number;ads:Array<{length:number;type:number;location:number;partition:number;recorded:number;information:number}>;embedded?:Uint8Array};
function parseFE(b:Uint8Array,icb:Icb):FE{
 const id=tag(b,icb.location);if(id!==261&&id!==266)return{status:"invalid-tag",fileType:0,size:0,adType:0,ads:[]};
 const ext=id===266,ea= u32(b,ext?208:168),al=u32(b,ext?212:172),start=ext?216:176,adType=u16(b,30)&7,size=u64(b,56);
 if(start+ea+al>SECTOR)return{status:"bounds",fileType:b[25],size,adType,ads:[]};
 if(adType===3){if(size>al)return{status:"embedded-size",fileType:b[25],size,adType,ads:[]};return{status:"parsed",fileType:b[25],size,adType,ads:[],embedded:b.slice(start+ea,start+ea+size)};}
 const sz=adType===0?8:adType===1?16:adType===2?20:0;if(!sz||al%sz||al/sz>1024)return{status:"unsupported-ad",fileType:b[25],size,adType,ads:[]};
 const ads=[];let p=start+ea;
 for(let i=0;i<al/sz;i++,p+=sz){const word=u32(b,p),length=word&0x3fffffff,type=word>>>30;let location,partition,recorded=length,information=length;
 if(adType===0){location=u32(b,p+4);partition=icb.partition;}else{location=u32(b,p+4);partition=u16(b,p+8);if(adType===2){recorded=u32(b,p+4);information=u32(b,p+8);location=u32(b,p+12);partition=u16(b,p+16);}}
 ads.push({length,type,location,partition,recorded,information});}
 return{status:"parsed",fileType:b[25],size,adType,ads};
}
function resolvePart(mapIndex:number,lv:LV,parts:Part[]){const m=lv.maps[mapIndex];return m?.kind==="type1"?parts.find(p=>p.number===m.partition):undefined;}
function validatePartitions(parts:Part[],total:number){for(const p of parts){if(!p.length||p.start>=total||p.length>total-p.start)bad("حدود قسم UDF غير صالحة أو خارج الصورة.");}}
async function readFE(file:File,total:number,lv:LV,parts:Part[],icb:Icb):Promise<FE>{
 if(icb.type!==0||icb.length<SECTOR||icb.length>MAX_VDS)return{status:"bad-icb",fileType:0,size:0,adType:0,ads:[]};
 const part=resolvePart(icb.partition,lv,parts);if(!part||icb.location>=part.length)return{status:"bad-partition",fileType:0,size:0,adType:0,ads:[]};
 const sector=part.start+icb.location;if(sector>=total)return{status:"outside-image",fileType:0,size:0,adType:0,ads:[]};
 return parseFE(await read(file,sector),icb);
}
async function directoryData(file:File,total:number,lv:LV,parts:Part[],fe:FE):Promise<Uint8Array>{
 if(fe.size>MAX_DIR)bad("مجلد UDF يتجاوز حد 4 MiB.");
 if(fe.adType===3)return fe.embedded||new Uint8Array();
 const chunks:Uint8Array[]=[];let remain=fe.size;
 for(const ad of fe.ads){if(remain<=0)break;if(ad.type!==0)bad("امتداد مجلد UDF غير مسجل أو متقطع غير مدعوم.");const resolved=resolvePart(ad.partition,lv,parts);if(!resolved)bad("خريطة قسم UDF غير مدعومة.");const part=resolved as Part;const avail=ad.recorded, n=Math.min(avail,remain);const blocks=Math.ceil(n/SECTOR);if(ad.location+blocks>part.length)bad("امتداد مجلد UDF يتجاوز القسم.");const sector=part.start+ad.location;if(sector+blocks>total)bad("امتداد مجلد UDF خارج الصورة.");chunks.push((await read(file,sector,blocks)).subarray(0,n));remain-=n;}
 if(remain)bad("امتدادات مجلد UDF لا تغطي الحجم المعلن.");const out=new Uint8Array(fe.size);let p=0;for(const c of chunks){out.set(c,p);p+=c.length;}return out;
}
function parseFids(data:Uint8Array,base:number){const out:Array<{name:string;directory:boolean;deleted:boolean;parent:boolean;icb:Icb}>=[];
 for(let p=0;p+38<=data.length;){const blockRemain=SECTOR-p%SECTOR;if(blockRemain<38){p+=blockRemain;continue;}if(!data.subarray(p,p+blockRemain).some(Boolean)){p+=blockRemain;continue;}
 const b=new Uint8Array(SECTOR);b.set(data.subarray(p,Math.min(data.length,p+SECTOR)));if(tag(b,base+Math.floor(p/SECTOR))!==257)break;
 const len=16+u16(b,10);if(len<38||len>blockRemain||p+len>data.length)break;const flags=b[18],n=b[19],icbLen=u32(b,20),loc=u32(b,24),part=u16(b,28),impl=u16(b,36),start=38+impl;if(start+n>len){p+=((len+3)&~3);continue;}
 out.push({name:cs0(b.subarray(start,start+n)),directory:!!(flags&2),deleted:!!(flags&4),parent:!!(flags&8),icb:{length:icbLen&0x3fffffff,type:icbLen>>>30,location:loc,partition:part}});
 if(out.length>=MAX_ENTRIES)break;p+=(len+3)&~3;
 }return out;}
async function walk(file:File,total:number,lv:LV,parts:Part[],icb:Icb,fe:FE,depth:number,visited:Set<string>,budget:{n:number}):Promise<UdfItem[]>{
 const key=icb.partition+":"+icb.location;if(visited.has(key)||depth>MAX_DEPTH)return[];visited.add(key);
 const data=await directoryData(file,total,lv,parts,fe),raw=parseFids(data,icb.location),items:UdfItem[]=[];
 for(const x of raw){if(++budget.n>MAX_ENTRIES)break;const child=await readFE(file,total,lv,parts,x.icb);const item:UdfItem={name:x.name,is_directory:x.directory,is_deleted:x.deleted,is_parent:x.parent,icb:x.icb,file_entry_status:child.status,file_type:child.fileType,size:child.size};
 if(x.directory&&!x.deleted&&!x.parent&&child.status==="parsed"&&child.fileType===4&&depth<MAX_DEPTH)item.children=await walk(file,total,lv,parts,x.icb,child,depth+1,visited,budget);
 items.push(item);}
 visited.delete(key);return items;
}
export async function inspectUdf(file:File):Promise<UdfInspection>{
 const total=Math.floor(file.size/SECTOR);if(total<17)bad("الصورة أصغر من الحد الأدنى لفحص UDF.");
 const warnings:string[]=[],recognition:string[]=[];
 for(let s=16;s<Math.min(total,48);s++){const b=await read(file,s);const id=new TextDecoder().decode(b.subarray(1,6));if(["BEA01","NSR02","NSR03","TEA01"].includes(id))recognition.push(id);}
 const revision=recognition.includes("NSR03")?"NSR03":recognition.includes("NSR02")?"NSR02":null;
 const anchors=anchorCandidates(total);let extent:{length:number;location:number}|null=null;
 for(const s of [...new Set(anchors)]){const b=await read(file,s);if(tag(b,s)===2){extent={length:u32(b,16),location:u32(b,20)};break;}}
 if(!revision||!extent)return{detected:!!revision,revision,volume_identifier:"",logical_volume_identifier:"",files:[],warnings:["لم يتم العثور على تسلسل UDF أو Anchor صالح."],sectors:total};
 if(extent.length<=0||extent.length>MAX_VDS||extent.location+Math.ceil(extent.length/SECTOR)>total)bad("نطاق VDS في UDF غير صالح أو خارج الصورة.");
 const descriptors:Uint8Array[]=[];let ended=false;
 for(let i=0;i<Math.min(Math.ceil(extent.length/SECTOR),2048);i++){const b=await read(file,extent.location+i);const id=tag(b,extent.location+i);if(id===8){ended=true;break;}if(id===1||id===5||id===6)descriptors.push(b);}
 if(!ended)warnings.push("لم يُعثر على واصف إنهاء VDS ضمن الحدود.");
 let volume="",logical="",lv:LV|null=null;const parts:Part[]=[];
 for(const b of descriptors){const id=u16(b,0);if(id===1)volume=dstr(b.subarray(24,56));if(id===5)parts.push({number:u16(b,22),start:u32(b,188),length:u32(b,192)});
 if(id===6){logical=dstr(b.subarray(84,212));const blockSize=u32(b,212),word=u32(b,248),length=word&0x3fffffff,type=word>>>30,location=u32(b,252),partition=u16(b,256),mapLen=u32(b,264),mapCount=u32(b,268);const maps:Map1[]=[];let p=440,end=440+mapLen;
 if(end<=SECTOR&&mapCount<=mapLen/2)for(let i=0;i<mapCount&&p+2<=end;i++){const mt=b[p],ml=b[p+1];if(ml<2||p+ml>end)break;if(mt===1&&ml===6)maps.push({kind:"type1",partition:u16(b,p+4)});else maps.push({kind:"unsupported",partition:-1});p+=ml;}
 lv={blockSize,fsd:{length,type,location,partition},maps};}}
 if(!lv||lv.blockSize!==SECTOR||lv.fsd.type!==0)bad("بنية Logical Volume أو File Set Descriptor غير مدعومة.");
 validatePartitions(parts,total);
 const logicalVolume=lv as LV;const resolvedPart=resolvePart(logicalVolume.fsd.partition,logicalVolume,parts);if(!resolvedPart||logicalVolume.fsd.location>=resolvedPart.length)bad("تعذر تحديد قسم UDF الذي يحتوي File Set Descriptor.");const part=resolvedPart as Part;
 const fsdSector=part.start+logicalVolume.fsd.location;if(fsdSector>=total)bad("File Set Descriptor خارج الصورة.");
 const fsd=await read(file,fsdSector);if(tag(fsd,logicalVolume.fsd.location)!==256)bad("File Set Descriptor غير صالح.");
 const word=u32(fsd,400),root:Icb={length:word&0x3fffffff,type:word>>>30,location:u32(fsd,404),partition:u16(fsd,408)};
 const rootFE=await readFE(file,total,logicalVolume,parts,root);if(rootFE.status!=="parsed"||rootFE.fileType!==4)bad("تعذر قراءة مدخل مجلد UDF الرئيسي.");
 const files=await walk(file,total,logicalVolume,parts,root,rootFE,0,new Set(),{n:0});
 return{detected:true,revision,volume_identifier:volume,logical_volume_identifier:logical,files,warnings,sectors:total};
}
export async function extractUdfFile(file:File,path:string):Promise<Uint8Array>{
 if(!path||path.length>1024||path.startsWith("/")||path.includes("\\")||path.split("/").some(p=>!p||p==="."||p===".."||p.length>255))bad("مسار استخراج UDF غير صالح.");
 const inspection=await inspectUdf(file);if(!inspection.detected)bad("لم يتم العثور على نظام UDF مدعوم.");
 // Resolve filesystem metadata again with the same validated descriptor path.
 const total=inspection.sectors;const anchors=anchorCandidates(total);let ext:{length:number;location:number}|null=null;
 for(const s of anchors){const b=await read(file,s);if(tag(b,s)===2){ext={length:u32(b,16),location:u32(b,20)};break;}}
 if(!ext)bad("Anchor UDF غير موجود.");const extentValue=ext as {length:number;location:number};let lv:LV|null=null;const parts:Part[]=[];
 for(let i=0;i<Math.min(Math.ceil(extentValue.length/SECTOR),2048);i++){const b=await read(file,extentValue.location+i),id=tag(b,extentValue.location+i);if(id===8)break;if(id===5)parts.push({number:u16(b,22),start:u32(b,188),length:u32(b,192)});if(id===6){const word=u32(b,248),mapLen=u32(b,264),mapCount=u32(b,268),maps:Map1[]=[];let p=440,end=440+mapLen;for(let j=0;j<mapCount&&p+2<=end&&end<=SECTOR;j++){const mt=b[p],ml=b[p+1];if(ml<2||p+ml>end)break;if(mt===1&&ml===6)maps.push({kind:"type1",partition:u16(b,p+4)});else maps.push({kind:"unsupported",partition:-1});p+=ml;}lv={blockSize:u32(b,212),fsd:{length:word&0x3fffffff,type:word>>>30,location:u32(b,252),partition:u16(b,256)},maps};}}
 if(!lv)bad("Logical Volume UDF غير موجود.");validatePartitions(parts,total);const logicalVolume=lv as LV;const resolvedFsdPart=resolvePart(logicalVolume.fsd.partition,logicalVolume,parts);if(!resolvedFsdPart)bad("قسم FSD غير موجود.");const fp=resolvedFsdPart as Part;const fsd=await read(file,fp.start+logicalVolume.fsd.location),rw=u32(fsd,400),root:Icb={length:rw&0x3fffffff,type:rw>>>30,location:u32(fsd,404),partition:u16(fsd,408)},rootFE=await readFE(file,total,logicalVolume,parts,root);
 let entries=await walk(file,total,logicalVolume,parts,root,rootFE,0,new Set(),{n:0}),selected:UdfItem|undefined;
 const components=path.split("/");for(let i=0;i<components.length;i++){const found=entries.find(e=>e.name===components[i]&&!e.is_deleted&&!e.is_parent);if(!found)throw new Error("الملف المطلوب غير موجود داخل UDF.");selected=found;if(i<components.length-1){const children=found.children;if(!found.is_directory||!children)throw new Error("أحد مكونات المسار ليس مجلداً.");entries=children;}}
 if(!selected)bad("الملف المطلوب غير موجود داخل UDF.");const selectedFile=selected as UdfItem;if(selectedFile.is_directory||selectedFile.file_entry_status!=="parsed"||selectedFile.file_type!==5)bad("المسار لا يشير إلى ملف UDF عادي صالح.");
 const fe=await readFE(file,total,logicalVolume,parts,selectedFile.icb);if(fe.size>MAX_FILE)bad("الملف يتجاوز حد استخراج UDF البالغ 32 MiB.");
 if(fe.adType===3)return fe.embedded||new Uint8Array();if(![0,1,2].includes(fe.adType))bad("نوع Allocation Descriptor غير مدعوم.");
 const chunks:Uint8Array[]=[];let remain=fe.size;
 for(const ad of fe.ads){if(remain<=0)break;if(ad.type!==0)bad("الامتدادات المتقطعة أو غير المسجلة غير مدعومة.");const resolved=resolvePart(ad.partition,logicalVolume,parts);if(!resolved)bad("قسم امتداد الملف غير موجود.");const part=resolved as Part;const avail=fe.adType===2?ad.information:ad.length,n=Math.min(avail,remain);if(n<=0)continue;const blocks=Math.ceil(n/SECTOR);if(ad.location+blocks>part.length)bad("امتداد الملف يتجاوز حدود القسم.");const sector=part.start+ad.location;if(sector+blocks>total)bad("امتداد الملف خارج الصورة.");chunks.push((await read(file,sector,blocks)).subarray(0,n));remain-=n;}
 if(remain)bad("امتدادات الملف لا تغطي الحجم المعلن.");const out=new Uint8Array(fe.size);let at=0;for(const c of chunks){out.set(c,at);at+=c.length;}return out;
}
