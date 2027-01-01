import {vocalControl} from "./vocal-filter.js";
import {t as tr, initLanguages} from "./studio-i18n.js";

const $=id=>document.getElementById(id), text=(id,str)=>$(id).textContent=str;
const audioTypes={mp3:"audio/mpeg",wav:"audio/wav",ogg:"audio/ogg",flac:"audio/flac",m4a:"audio/mp4",aac:"audio/aac",opus:"audio/ogg"};
const MiB=1024*1024, LIMIT=120*MiB, MAXTIME=7200000, MAXJSON=4*MiB;
const assets={
  cover:{label:"Обложка",limit:8*MiB,types:{"jpg":"image/jpeg","jpeg":"image/jpeg","png":"image/png","webp":"image/webp"}},
  clip:{label:"Видеофон",limit:180*MiB,types:{"mp4":"video/mp4","webm":"video/webm"}},
};
const enc=new TextEncoder(),dec=new TextDecoder("utf-8",{fatal:true});
const sampleText=()=>tr("Проверка микрофона\nГолос на сцене\nСлова меняют цвет\nВаша очередь петь");
function silence(){
  const len=8000*14, arr=new Uint8Array(44+len),dv=new DataView(arr.buffer);
  for(const [off,tag] of [[0,"RIFF"],[8,"WAVEfmt "],[36,"data"]])arr.set(enc.encode(tag),off);
  for(const [off,num] of [[4,len+36],[16,16],[24,8000],[28,8000],[40,len]])dv.setUint32(off,num,true);
  for(const [off,num] of [[20,1],[22,1],[32,1],[34,8]])dv.setUint16(off,num,true);
  arr.fill(128,44);
  return new File([arr],tr("Пример без звука.wav"),{type:"audio/wav"});
}
function parseText(src,mode){
  const lines=[],units=[];
  for(const raw of src.split(/\r?\n/)){
    const clean=raw.trim().replace(/\s+/g," ");
    if(!clean)continue;
    const parts=[];
    for(const word of clean.split(" ")){
      const chunks=word.split("|").filter(Boolean);
      if(!chunks.length)continue;
      if(parts.length)parts[parts.length-1]+=" ";
      parts.push(...chunks);
    }
    if(!parts.length)continue;
    const label=parts.join(""),offset=units.length;
    for(const value of mode==="part"?parts:[label])units.push({text:value,line:lines.length});
    lines.push({text:label,parts,offset,last:units.length-1});
  }
  return {lines,units};
}
function validMarks(parsed,marks,ms){
  return Array.isArray(marks)&&marks.length<=parsed.units.length&&marks.every((t,i)=>
    Number.isInteger(t)&&t>=0&&t<ms&&(!i||t>marks[i-1]));
}
function validEnds(ends,starts,ms){
  return Array.isArray(ends)&&ends.length===starts.length&&ends.every((t,i)=>
    Number.isInteger(t)&&t>starts[i]&&t<=(starts[i+1]??ms));
}
function compile(parsed,mode,marks,ms){
  const lines=[],syllables=[];
  const timing=mode==="part"?ends:null;
  for(const line of parsed.lines){
    if(line.last>=marks.length)break;
    const from=syllables.length,start=marks[line.offset];
    const end=timing?.[line.last]??marks[line.last+1]??Math.min(ms,marks[line.last]+(mode==="part"?950:4000));
    const parts=mode==="line"&&end-start<line.parts.length?[line.text]:line.parts;
    const at=j=>mode==="part"?marks[line.offset+j]:start+Math.round((end-start)*j/parts.length);
    for(let j=0;j<parts.length;j++)syllables.push({
      text:parts[j],start_ms:at(j),end_ms:timing?.[line.offset+j]??(j+1===parts.length?end:at(j+1)),newline:j===0
    });
    const voice=voices[lines.length];
    lines.push({text:line.text,start_ms:start,end_ms:end,from,to:syllables.length,...(duet&&voice?{voice}:{})});
  }
  return {lines,syllables};
}
// NUBO v1: 12-byte little-endian header, UTF-8 JSON, audio, optional cover and muted clip.
// Blob slices let a project carry video without materializing it in JS memory.
function pack(info,file,cover,clip){
  const json=enc.encode(JSON.stringify(info));
  if(json.length>MAXJSON)throw Error("Слишком большой текст для этого формата.");
  const h=new Uint8Array(12);h.set(enc.encode("NUBO"));
  const dv=new DataView(h.buffer);
  dv.setUint32(4,1,true);dv.setUint32(8,json.length,true);
  return new Blob([h,json,file,cover,clip].filter(Boolean),{type:"application/octet-stream"});
}
async function unpack(file){
  if(file.size<14||file.size>LIMIT+MAXJSON+assets.cover.limit+assets.clip.limit+12)throw Error("Размер проекта вне допустимых границ.");
  const dv=new DataView(await file.slice(0,12).arrayBuffer());
  if(dv.getUint32(0)!==0x4e55424f||dv.getUint32(4,true)!==1)throw Error("Поддерживается файл NUBO версии 1.");
  const n=dv.getUint32(8,true);
  if(!n||n>MAXJSON||12+n>=file.size)throw Error("Повреждён заголовок проекта.");
  const m=JSON.parse(dec.decode(await file.slice(12,12+n).arrayBuffer()));
  const {editor:e}=m||{};
  if(!m||m.format!=="nubo-karaoke"||m.version!==1||!e||!["part","line"].includes(e.mode)
      ||typeof e.text!=="string"||e.text.length>30000
      ||![m.artist,m.title].every(t=>typeof t==="string"&&t.length<=150)
      ||(m.vocal_reduce!=null&&(!Number.isFinite(m.vocal_reduce)||m.vocal_reduce<0||m.vocal_reduce>1))
      ||!Number.isInteger(m.duration_ms)||m.duration_ms<1||m.duration_ms>MAXTIME
      ||!validMarks(parseText(e.text,e.mode),e.marks,m.duration_ms))throw Error("Не удалось проверить разметку и данные проекта.");
  let pos=12+n;
  function span(part,limit,types){
    if(!part||typeof part.name!=="string"||part.name.length>300||
        !Object.values(types).includes(part.type)||!Number.isInteger(part.bytes)||
        part.bytes<=0||part.bytes>limit||pos+part.bytes>file.size)
      throw Error("Повреждено описание медиафайла.");
    const raw=file.slice(pos,pos+part.bytes);
    pos+=part.bytes;
    return new File([raw],part.name,{type:part.type});
  }
  const audio=span(m.audio,LIMIT,audioTypes);
  const attached={};
  for(const [key,rules] of Object.entries(assets)){
    if(m[key]!=null){
      attached[key]=span(m[key],rules.limit,rules.types);
      await checkSignature(attached[key]);
    }
  }
  if(pos!==file.size)throw Error("Размер файла не совпадает с данными проекта.");
  return {file:audio,meta:m,attached};
}


let builtInExample=false;
let player=new Audio(),track=null,duration=0,mode="line",marks=[],demo=false,dirty=false,busy=false;
let parsed=parseText("",mode),built={lines:[],syllables:[]},peaks=[],painted=[],flash,frame=0,waveTick=-1;
let duet=false,voices=[],autoDraft=false,activity=null,analyzing=false,stereo=null;
let attached={cover:null,clip:null},revision=0,ctl=null,reduce=0;
const browserDemo=document.documentElement.hasAttribute("data-demo");
const localStems=!browserDemo&&document.documentElement.hasAttribute("data-local-stems")&&!!$("stemOptions");
let stems=null,stemNote="",stemError=false,flattened=false;
const localLyrics=!browserDemo&&document.documentElement.hasAttribute("data-local-lyrics")&&!!$("lyricsTools");
let ends=null,uncertain=new Set(),reviewIndex=-1;
let prepared=null,recognition=null,lyricsNote="",lyricsError=false;
let generatedLyrics="",suggestedTitle="";
const localKfn=!browserDemo&&document.documentElement.hasAttribute("data-local-kfn");
const binaryHeaders={"X-Nubo-Studio":"1","Content-Type":"application/octet-stream"};
let inspection=null,suggestedArtist="",exportingKfn=false;
const clock=t=>String(Math.floor(t/60000)).padStart(2,"0")+":"+String(Math.floor(t/1000)%60).padStart(2,"0")+"."+String(Math.floor(t%1000/10)).padStart(2,"0");
function notify(message){
  clearTimeout(flash);text("toast",tr(message));$("toast").hidden=false;
  flash=setTimeout(()=>$("toast").hidden=true,3400);
}
function fail(err){notify(err instanceof SyntaxError?tr("Файл повреждён или не является проектом NUBO."):err.message||tr("Не удалось открыть файл."))}
function refreshTitle(){
  text("stageTitle",[$("artist").value.trim(),$("title").value.trim()].filter(Boolean).join("  ·  "));
  document.title=(dirty?"• ":"")+($("title").value.trim()||tr("Новая песня"))+" — NUBO Studio";
}
function modify(){builtInExample=false;dirty=true;refreshTitle();revision++}
function validRelease(value){
  return typeof value==="string"&&/^[12][0-9]{3}(?:-(?:0[1-9]|1[0-2]))?$/.test(value);
}
function setRelease(value){
  const [year="",month=""]=validRelease(value)?value.split("-"):[];
  $("releaseYear").value=year;
  $("releaseMonth").value=month;
}
function releaseValue(){
  const year=$("releaseYear").value.trim(),month=$("releaseMonth").value;
  return year+(month?"-"+month:"");
}
function renderKfn(){
  if(!localKfn)return;
  const year=$("releaseYear"),month=$("releaseMonth"),date=releaseValue();
  const invalid=!!date&&!validRelease(date);
  year.disabled=busy;
  year.setAttribute("aria-invalid",String(invalid));
  month.disabled=busy||!validRelease(year.value.trim());
  month.options[0].textContent=month.disabled?tr("Месяц"):tr("Только год");
  const note=$("releaseStatus");
  note.hidden=!invalid&&!inspection;
  note.textContent=invalid?tr("Укажите год от 1000 до 2999 или оставьте поле пустым."):inspection?tr("Читаю теги записи…"):"";
  const btn=$("saveKfn");
  const reason=!track?tr("Сначала откройте проект или добавьте фонограмму."):
    busy||inspection?tr("Дождитесь загрузки записи."):exportingKfn?tr("Экспортирую песню…"):
    waitingForMix()?tr("Дождитесь готовности звука."):recognition?tr("Дождитесь распознавания или отмените его."):
    invalid?note.textContent:!marks.length||marks.length!==parsed.units.length?tr("Завершите разметку текста."):"";
  btn.disabled=!!reason;
  btn.title=reason||tr("Скачать текущую песню с выбранным звуком и разметкой");
  btn.setAttribute("aria-busy",String(exportingKfn));
  btn.lastChild.textContent=exportingKfn?tr("Экспорт…"):tr("Скачать .kfn");
}
function addKfnControls(){
  const fields=document.createElement("fieldset");
  fields.id="releaseFields";
  const legend=document.createElement("legend"),optional=document.createElement("small");
  legend.textContent="Дата выхода";
  optional.textContent="необязательно";legend.append(optional);
  const year=document.createElement("input"),month=document.createElement("select");
  year.id="releaseYear";year.placeholder="Год";year.inputMode="numeric";year.maxLength=4;
  year.autocomplete="off";year.pattern="[12][0-9]{3}";
  year.setAttribute("aria-label","Год выхода песни");year.setAttribute("aria-describedby","releaseStatus");
  month.id="releaseMonth";month.setAttribute("aria-label","Месяц выхода песни");
  const labels=["Месяц","Январь","Февраль","Март","Апрель","Май","Июнь","Июль","Август","Сентябрь","Октябрь","Ноябрь","Декабрь"];
  labels.forEach((label,i)=>month.add(new Option(label,i?String(i).padStart(2,"0"):"")));
  const status=document.createElement("small");
  status.id="releaseStatus";status.setAttribute("role","status");status.hidden=true;
  fields.append(legend,year,month,status);
  $("artist").closest(".fields").after(fields);
  const btn=document.createElement("button");
  btn.id="saveKfn";btn.type="button";btn.disabled=true;
  btn.append($("save").querySelector("svg").cloneNode(true),"Скачать .kfn");
  $("save").after(btn);
  btn.onclick=saveKfn;
  year.oninput=month.onchange=()=>{
    if(!year.value.trim())month.value="";
    inspection?.edited.add("date");renderKfn();modify();
  };
  for(const field of ["artist","title"])$(field).addEventListener("input",()=>{
    inspection?.edited.add(field);
    if(field==="artist")suggestedArtist="";
    else suggestedTitle="";
  });
}
function safeStem(value){
  const clean=value.replace(/[<>:"/\\|?*\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/g,"_")
    .slice(0,150).replace(/[\uD800-\uDBFF]$/,"").replace(/^[. ]+|[. ]+$/g,"");
  if(!clean)return "NUBO Studio";
  return /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:[.]|$)/i.test(clean)?"_"+clean:clean;
}
async function inspectAudio(file){
  if(!localKfn||demo||track!==file)return;
  const job=inspection={abort:new AbortController(),edited:new Set()};
  const timer=setTimeout(()=>job.abort.abort(),10000);
  renderKfn();
  try{
    const name=file.name.split(/[\\/]/).pop().replace(/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/g,"");
    const response=await fetch("/api/studio/inspect?"+new URLSearchParams({name}),{
      method:"POST",body:file.slice(0,2*MiB),headers:binaryHeaders,redirect:"error",signal:job.abort.signal});
    if(!response.ok)return;
    const tags=await response.json();
    if(inspection!==job||track!==file||!tags||job.abort.signal.aborted)return;
    let applied=false;
    const tag=field=>typeof tags[field]==="string"?tags[field].replace(/[\x00-\x1f\x7f-\x9f]/g," ").trim().slice(0,150):"";
    if(!job.edited.has("artist")&&!$("artist").value.trim()&&tag("artist")){
      $("artist").value=suggestedArtist=tag("artist");applied=true;
    }
    if(!job.edited.has("title")&&$("title").value===suggestedTitle&&tag("title")){
      $("title").value=suggestedTitle=tag("title");applied=true;
    }
    if(!job.edited.has("date")&&!releaseValue()&&validRelease(tags.release_date)){
      setRelease(tags.release_date);applied=true;
    }
    if(applied)modify();
  }catch{/* Missing audio tags do not prevent manual entry or playback. */}
  finally{
    clearTimeout(timer);
    if(inspection===job){inspection=null;renderKfn()}
  }
}
if(localKfn)addKfnControls();
initLanguages(changeLanguage);
function changeLanguage(){
  // The bundled example is the only project whose text we translate.
  // Edits, timing and active jobs stay in memory across language changes.
  if(builtInExample&&!dirty&&mode==="line"){
    $("title").value=tr("Проверка звука");
    $("words").value=sampleText();
    parsed=parseText($("words").value,mode);
  }
  for(const [key,asset] of Object.entries(assets)){
    if(!attached[key])text(key+"Name",tr(asset.label));
  }
  clearTimeout(flash);$("toast").hidden=true;
  renderAudioInfo();setReduce(reduce);drawList();syncPlay();
}
function setReduce(level){
  reduce=Math.max(0,Math.min(1,Number(level)||0));
  const pct=Math.round(reduce*100);
  $("reduce").value=pct;
  $("reduce").style.setProperty("--amount",pct+"%");
  text("level",pct+"%");
  if(!stems?.minus)ctl?.set(reduce);
  if(localStems){renderStems();return}
  text("reduceHint",demo||!track?tr("Добавьте стереозапись, чтобы услышать разницу."):stereo===false?
    tr("В записи один канал. Фильтр может ослабить всю фонограмму."):
    tr("Ослабляет голос по центру стереозаписи. Может затронуть инструменты."));
}
function play(){
  if(!track||busy)return;
  // A Studio mix already contains its audible balance. Only legacy projects
  // that still carry a centre-attenuation setting need the old audio graph.
  if(!ctl&&(!localStems||(!stems?.minus&&reduce>0))){
    ctl=vocalControl(player,()=>notify(tr("В этом браузере подавление вокала недоступно.")));
    ctl.set(reduce);
  }
  ctl?.unlock();
  const activePlayer=player;
  activePlayer.play().catch(err=>{
    if(player===activePlayer&&err.name!=="AbortError")fail(err);
  });
}

const STEM_API="/api/studio/instrumental";
function waitingForMix(){return !!stems&&(!stems.selected||stems.pending)}
function validJob(job){return stems===job&&!job.abort.signal.aborted}
function renderStems(){
  renderKfn();
  if(!localStems)return;
  const job=stems,done=!!job?.selected,processing=!!job&&!done;
  const usable=!!track&&!demo,tooLong=duration>600100;
  const waiting=waitingForMix();
  $("stemOptions").hidden=false;
  $("separate").hidden=!!job||!usable;
  $("separate").disabled=busy||!usable||tooLong;
  $("stemProcessing").hidden=!processing;
  $("compare").hidden=!done;
  $("compare").disabled=busy||waiting||!!job?.candidate||!job?.value;
  $("compare").setAttribute("aria-pressed",String(!!job?.comparing));
  text("compare",job?.comparing?tr("Слушать микс"):tr("Сравнить с оригиналом"));
  for(const id of ["reduce","level","stemScale"])$(id).hidden=!done;
  $("reduce").disabled=!done||busy;
  text("stemEnd",tr("Минус"));
  text("vocalLabel",done?tr("Убрать вокал"):tr("Отделение вокала · ИИ"));
  const message=!usable?tr("Добавьте запись, чтобы отделить голос от музыки на этом ПК."):
    tooLong?tr("Для отделения вокала выберите запись до 10 минут."):
    processing?job.status:
    done?(job.pending?tr("Сводим дорожки…"):job.comparing?tr("Сейчас звучит оригинал. При сохранении останется выбранный микс."):
      tr("Настройте долю минуса. При 100% звучит только отделённая музыка.")):
    flattened?tr("В этой записи уже сохранён готовый микс. Для новой обработки лучше выбрать исходную песню."):
    tr("ИИ обработает песню на этом ПК. Запись останется здесь. Это может занять несколько минут.");
  text("stemState",tr(stemNote||message));
  $("stemState").dataset.error=String(stemError);
  $("reduceHint").hidden=!usable||processing;
  text("reduceHint",done?tr("В .nbo войдёт выбранный микс. Сохраните исходник отдельно."):
    reduce?tr("В старом проекте включён фильтр. ИИ получит исходную запись без него."):
    tr("Послушайте исходную запись перед обработкой."));
  $("save").disabled=!track||busy||waiting;
}
function progress(job,n){
  if(!validJob(job)||!Number.isFinite(n))return;
  const pct=Math.max(job.pct,Math.min(100,Math.round(n)));
  job.pct=pct;$("stemProgress").value=pct;text("stemPercent",pct+"%");
}
function clearCandidate(job){
  const candidate=job.candidate;
  if(!candidate)return;
  job.candidate=null;
  clearTimeout(candidate.timer);
  candidate.media.onloadedmetadata=candidate.media.onerror=null;
  URL.revokeObjectURL(candidate.url);
  candidate.media.removeAttribute("src");candidate.media.load();
}
function disposeStems(){
  const job=stems;
  stems=null;stemError=false;stemNote="";
  if(!job)return;
  clearTimeout(job.timer);clearTimeout(job.poll);
  clearCandidate(job);job.worker?.terminate();job.abort.abort();
  if(job.server){
    // Separate request, deliberately independent of the aborted upload.
    fetch(STEM_API+"/"+job.key+"/cancel",{method:"POST",keepalive:true,
      headers:{"X-Nubo-Studio":"1"},redirect:"error"}).catch(()=>{});
  }
}
function stemFailure(job,error){
  if(!validJob(job))return;
  const message=error instanceof TypeError?"Нет связи с локальной студией. Повторите попытку.":
    error?.message||"Не удалось отделить вокал. Повторите попытку.";
  if(!job.selected){
    const previous=job.previous;
    disposeStems();setReduce(previous);
  }else{
    clearCandidate(job);job.pending=false;
    job.seq++;setReduce(job.value);
  }
  stemError=true;stemNote=message;
  renderStems();notify(message);
}
async function pollProgress(job){
  if(!validJob(job)||!job.server)return;
  try{
    const response=await fetch(STEM_API+"/"+job.key,{cache:"no-store",redirect:"error",signal:job.abort.signal});
    if(response.ok)progress(job,Number((await response.json()).progress));
  }catch{/* A missed progress update must not interrupt audio processing. */}
  if(validJob(job)&&job.server)job.poll=setTimeout(()=>pollProgress(job),900);
}
async function separate(job){
  job.status="ИИ отделяет вокал на этом ПК. Можно продолжить разметку текста.";
  job.server=true;renderStems();
  job.poll=setTimeout(()=>pollProgress(job),350);
  const response=await fetch(STEM_API,{method:"POST",body:job.source,redirect:"error",
    headers:{"Content-Type":"application/octet-stream","X-Nubo-Studio":"1","X-Nubo-Job":job.key},
    signal:job.abort.signal});
  if(!validJob(job))return;
  if(!response.ok){
    job.server=false;clearTimeout(job.poll);
    const data=await response.json().catch(()=>({}));
    throw Error(typeof data.error==="string"?data.error:"Не удалось отделить вокал на этом ПК.");
  }
  if(!/^audio\/(x-)?wav\b/i.test(response.headers.get("Content-Type")||"")||
     Number(response.headers.get("Content-Length")||0)>LIMIT)throw Error("Не удалось прочитать ответ локальной студии.");
  const audio=await response.blob();
  if(!validJob(job))return;
  job.server=false;clearTimeout(job.poll);
  if(audio.size<44||audio.size>LIMIT)throw Error("Недопустимая длина полученной дорожки.");
  job.status="Готовим минус для прослушивания…";progress(job,100);renderStems();
  job.worker.postMessage({type:"receive",audio,source:job.source});
}
function bindPlayer(media){
  player=media;
  player.onplay=player.onpause=player.onended=syncPlay;
  player.onseeked=()=>{syncClip();paint(true)};
  player.onerror=()=>notify(tr("Не удалось проиграть звук. Попробуйте MP3 или WAV."));
}
// Use one clock for the waveform, text, clip and sound. Stage the new file
// first and pick up the exact current position when its metadata is ready.
function previewStem(job,audio,compare=false){
  if(!validJob(job))return;
  clearCandidate(job);
  const media=new Audio(),url=URL.createObjectURL(audio);
  const candidate=job.candidate={media,url};
  function error(){
    if(job.candidate===candidate)stemFailure(job,Error("Браузер не смог воспроизвести готовый микс."));
  }
  candidate.timer=setTimeout(error,15000);
  media.onerror=error;
  media.onloadedmetadata=()=>{
    if(!validJob(job)||job.candidate!==candidate)return;
    if(!Number.isFinite(media.duration)||Math.abs(media.duration*1000-duration)>110)return error();
    clearTimeout(candidate.timer);job.candidate=null;media.onloadedmetadata=null;
    const playing=!player.paused,now=player.currentTime;
    player.onplay=player.onpause=player.onseeked=player.onended=null;
    player.pause();ctl?.dispose();ctl=null;
    URL.revokeObjectURL(player.src);
    bindPlayer(media);
    player.currentTime=Math.min(now,player.duration);
    if(job.pending){
      job.value=job.requested;
      job.selected=audio;job.pending=false;
      setReduce(job.value);modify();
    }
    job.comparing=compare;
    if(playing)play();
    paint(true);syncPlay();renderStems();
  };
  media.preload="auto";media.src=url;
  renderStems();
}
function requestMix(amount){
  const job=stems;
  if(!job?.minus)return;
  clearTimeout(job.timer);clearCandidate(job);
  const id=++job.seq;
  stemError=false;stemNote="";
  job.requested=amount;job.pending=true;
  setReduce(amount);renderStems();
  if(amount===0||amount===1)return previewStem(job,amount===0?job.source:job.minus);
  job.timer=setTimeout(()=>{
    if(validJob(job)&&id===job.seq)job.worker.postMessage({type:"mix",id,value:amount});
  },140);
}
// The local AI jobs share a single immutable WAV. Replacing the track drops
// the cache, while cancelling one task leaves the other free to finish.
const STEM_WORKER="./studio-stems.js";
const jobKey=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
function clearPrepared(){
  const old=prepared;prepared=null;
  old?.cancel?.();
}
function getSourceWav(){
  if(prepared?.file===track)return prepared.promise;
  const cache=prepared={file:track};
  cache.promise=prepareSource(cache).catch(err=>{
    if(prepared===cache)prepared=null;
    throw err;
  });
  return cache.promise;
}
async function prepareSource(cache){
  const Offline=window.OfflineAudioContext||window.webkitOfflineAudioContext;
  if(!Offline||!window.Worker)throw Error("Откройте локальную студию в Chrome или Edge.");
  const ctx=new Offline(2,1,44100);
  const raw=await cache.file.arrayBuffer();
  if(cache!==prepared)throw Error("Запись изменена.");
  const buffer=await ctx.decodeAudioData(raw);
  if(cache!==prepared)throw Error("Запись изменена.");
  if(buffer.sampleRate!==44100||Math.abs(buffer.duration*1000-duration)>110)
    throw Error("Не удалось точно прочитать длительность. Выберите исходник MP3 или WAV.");
  if(!peaks.length){
    stereo=buffer.numberOfChannels>1;
    activity=analyzeFrames(buffer);
    paint(true);
  }
  // Pad short MP3 tails so the exported WAV still contains the final cue.
  const frames=Math.min(600*44100,Math.round(buffer.duration*1000)<duration?
    Math.max(buffer.length,Math.ceil(duration*44.1)):buffer.length);
  const left=buffer.getChannelData(0),right=buffer.numberOfChannels>1?buffer.getChannelData(1):null;
  const worker=new Worker(STEM_WORKER);
  try{
    return await new Promise((resolve,reject)=>{
      cache.cancel=()=>reject(Error("Запись изменена."));
      worker.onerror=()=>reject(Error("Не удалось загрузить модуль подготовки звука."));
      worker.onmessage=({data})=>{
        if(data.type==="source")resolve(data.audio);
        else reject(Error(data.message||"Не удалось подготовить звук."));
      };
      const payload={type:"init",left,right,frames};
      try{worker.postMessage(payload,right?[left.buffer,right.buffer]:[left.buffer])}
      catch{worker.postMessage(payload)}
    });
  }finally{worker.terminate();cache.cancel=null}
}
async function beginStems(){
  if(!localStems||stems||busy||!track||demo||duration>600100)return;
  const key=jobKey();
  const job=stems={key,abort:new AbortController(),pct:0,seq:0,previous:reduce,
    status:"Подготавливаем запись на этом ПК…"};
  stemNote="";stemError=false;
  progress(job,0);renderStems();
  try{
    job.source=await getSourceWav();
    if(!validJob(job))return;
    const worker=job.worker=new Worker(STEM_WORKER);
    worker.onerror=()=>stemFailure(job,Error("Модуль сведения не загрузился. Обновите страницу."));
    worker.onmessage=({data})=>{
      if(!validJob(job))return;
      if(data.type==="error")return stemFailure(job,Error(data.message));
      if(data.type==="ready"){job.minus=data.audio;requestMix(1)}
      if(data.type==="mix"&&data.id===job.seq)previewStem(job,data.audio);
    };
    await separate(job);
  }catch(e){stemFailure(job,e)}
}
if(localStems){
  $("separate").onclick=beginStems;
  $("stemCancel").onclick=()=>{
    if(!stems||stems.selected)return;
    const previous=stems.previous;
    disposeStems();stemNote="Обработка отменена. Исходная запись сохранена.";
    setReduce(previous);
  };
  $("compare").onclick=()=>{
    if(!stems?.selected||stems.pending||stems.candidate)return;
    const compare=!stems.comparing;
    previewStem(stems,compare?stems.source:stems.selected,compare);
  };
  window.addEventListener("pagehide",e=>{
    if(!e.persisted)disposeStems();
    else if(stems&&!stems.selected)$("stemCancel").click();
  });
}
const LYRICS_API="/api/studio/transcribe";
const AUTO_KEY="nubo-studio-auto-lyrics";
function checkedIndices(indices,count){
  return new Set(Array.isArray(indices)?indices.filter(i=>Number.isInteger(i)&&i>=0&&i<count).sort((a,b)=>a-b):[]);
}
function renderLyrics(){
  if(!localLyrics)return;
  const job=recognition;
  $("lyricsTools").hidden=false;
  $("transcribe").hidden=!!job;
  $("transcribe").disabled=!!job||!track||busy||demo||duration>600100;
  $("lyricsLanguage").disabled=!!job;
  text("transcribe",ends||lyricsError||(!demo&&$("words").value.trim())?tr("Распознать заново"):tr("Распознать текст"));
  $("lyricsMeter").hidden=$("lyricsCancel").hidden=!job;
  if(job){
    $("lyricsProgress").value=job.pct;text("lyricsPercent",job.pct+"%");
  }
  $("lyricsState").dataset.error=String(lyricsError);
  text("lyricsState",tr(job?.stage)||(typeof lyricsNote==="function"?lyricsNote():tr(lyricsNote))||(duration>600100?tr("Для распознавания нужна запись до 10 минут."):
    ends?tr("Проверьте слова и время каждого слога на слух."):
    !demo&&track&&$("words").value.trim()?tr("Вы можете заменить текст и метки новой расшифровкой."):
    tr("ИИ на этом ПК распознает слова и укажет время каждого слога.")));
}
function stopLyrics(note="Распознавание отменено."){
  const job=recognition;
  if(!job)return;
  recognition=null;clearTimeout(job.poll);job.abort.abort();
  if(job.server){
    fetch(LYRICS_API+"/"+job.key+"/cancel",{method:"POST",keepalive:true,
      headers:{"X-Nubo-Studio":"1"},redirect:"error"}).catch(()=>{});
  }
  lyricsNote=note;lyricsError=false;
  renderLyrics();
}
function editedLyrics(){
  generatedLyrics="";
  if(recognition)stopLyrics(tr("Распознавание остановлено. Ваши изменения сохранены в редакторе."));
  else {lyricsError=false;lyricsNote=""}
}
function clearTiming(){
  ends=null;uncertain.clear();reviewIndex=-1;autoDraft=false;generatedLyrics="";
}
async function pollLyrics(job){
  if(job!==recognition||!job.server)return;
  try{
    const response=await fetch(LYRICS_API+"/"+job.key,{cache:"no-store",redirect:"error",signal:job.abort.signal});
    const result=response.ok?await response.json():null;
    if(result&&job===recognition&&job.server){
      if(Number.isFinite(result.progress))job.pct=Math.max(job.pct,Math.min(100,Math.round(result.progress)));
      if(typeof result.stage==="string"&&result.stage.trim())job.stage=result.stage;
      renderLyrics();
    }
  }catch{/* The result arrives on the original request. */}
  if(job===recognition&&job.server)job.poll=setTimeout(()=>pollLyrics(job),900);
}
function lyricsSnapshot(){
  return JSON.stringify([$("words").value,mode,marks,ends,autoDraft,duet,voices]);
}
function applyTranscript(data){
  const lyrics=typeof data?.text==="string"?data.text.trim():"";
  if(!lyrics||lyrics.length>30000)throw Error("Не удалось получить текст. Проверьте язык и выберите запись с голосом.");
  const p=parseText(lyrics,"part"),count=p.units.length;
  if(!count||!validMarks(p,data.marks,duration)||data.marks.length!==count)
    throw Error("Число слогов или время меток не совпадает с записью. Попробуйте ещё раз.");
  const finish=data.ends;
  if(finish!=null){
    if(Array.isArray(finish)&&Number.isInteger(finish.at(-1))&&finish.at(-1)>duration&&finish.at(-1)<=duration+110)
      finish[finish.length-1]=duration;
    if(!validEnds(finish,data.marks,duration))throw Error("Не удалось проверить время окончания слогов. Попробуйте ещё раз.");
  }
  $("words").value=lyrics;generatedLyrics=$("words").value;
  $("mode").value=mode="part";
  parsed=p;marks=data.marks;ends=finish??null;
  uncertain=checkedIndices(data.uncertain,count);reviewIndex=-1;
  voices=p.lines.map((_,i)=>voices[i]??(duet?1+i%2:0));
  autoDraft=true;
  const words=Number.isInteger(data.word_count)&&data.word_count>0?data.word_count:lyrics.split(/\s+/).length;
  lyricsNote=()=>tr("Готово · слов ")+words+tr(", слогов ")+count+". "+(uncertain.size?
    tr("Янтарным отмечены слоги для проверки."):tr("Проверьте текст и подсветку на слух."));
  $("list").scrollTop=0;
  modify();notify(tr("Текст размечен по слогам. Проверьте подсветку."));
}
async function recognize(automatic=false){
  if(!localLyrics||recognition||busy||!track||demo||duration>600100)return;
  if(($("words").value.trim()||marks.length)&&(automatic||
    !confirm(tr("Заменить ваш текст и метки после успешного распознавания?"))))return;
  const job=recognition={key:jobKey(),abort:new AbortController(),pct:0,automatic,
    stage:"Подготавливаю запись на этом ПК…",before:lyricsSnapshot()};
  lyricsNote="";lyricsError=false;update();
  try{
    const source=await getSourceWav();
    if(job!==recognition)return;
    job.server=true;job.stage="Ищу голос и распознаю слова…";renderLyrics();
    job.poll=setTimeout(()=>pollLyrics(job),350);
    const response=await fetch(LYRICS_API,{method:"POST",body:source,redirect:"error",signal:job.abort.signal,
      headers:{"Content-Type":"application/octet-stream","X-Nubo-Studio":"1","X-Nubo-Job":job.key,
        "X-Nubo-Language":$("lyricsLanguage").value}});
    job.server=false;clearTimeout(job.poll);
    const data=await response.json().catch(()=>null);
    if(job!==recognition)return;
    if(!response.ok||!data||data.error)throw Error(typeof data?.error==="string"?data.error:"Не удалось распознать текст на этом ПК.");
    if(busy||job.before!==lyricsSnapshot())lyricsNote="Текст изменился. Автоматическая разметка не применена.";
    else applyTranscript(data);
  }catch(error){
    if(job!==recognition)return;
    lyricsError=true;
    lyricsNote=error instanceof TypeError?"Нет связи с локальной студией. Повторите попытку.":error.message;
  }finally{
    if(job===recognition){
      clearTimeout(job.poll);job.abort.abort();recognition=null;
      drawList();
    }
  }
}
if(localLyrics){
  try{$("autoLyrics").checked=localStorage.getItem(AUTO_KEY)!=="0"}catch{}
  $("autoLyrics").onchange=e=>{
    try{localStorage.setItem(AUTO_KEY,e.target.checked?"1":"0")}catch{}
    if(!e.target.checked&&recognition?.automatic){stopLyrics();update()}
  };
  $("transcribe").onclick=()=>recognize(false);
  $("lyricsCancel").onclick=()=>{stopLyrics();update()};
  window.addEventListener("pagehide",()=>{if(recognition){stopLyrics();update()}});
}
if($("lyricsReview"))$("lyricsReview").onclick=()=>{
  const all=[...uncertain];
  const i=all.find(index=>index>reviewIndex)??all[0];
  if(i==null||mode!=="part")return;
  reviewIndex=i;
  const words=$("words"),fragment=Array.from(words.value.matchAll(/[^\s|]+/g))[i];
  if(fragment){
    words.focus({preventScroll:true});
    words.setSelectionRange(fragment.index,fragment.index+fragment[0].length);
    const line=words.value.slice(0,fragment.index).split("\n").length-1;
    words.scrollTop=line*parseFloat(getComputedStyle(words).lineHeight)-words.clientHeight/2;
  }
  seek(marks[i]);
  const list=$("list"),row=list.children[i];
  if(row)list.scrollTop+=row.getBoundingClientRect().top-list.getBoundingClientRect().top-list.clientHeight/2+22;
};
function position(){return Math.min(duration,Math.round((player.currentTime||0)*1000))}
function seek(t){
  if(!track)return;
  player.currentTime=Math.max(0,Math.min(t,duration))/1000;
  syncClip();
  paint(true);
}
function active(times,t){
  let lo=0,hi=times.length;
  while(lo<hi){const m=(lo+hi)>>1;if(times[m]<=t)lo=m+1;else hi=m}
  return lo-1;
}
async function checkSignature(file){
  const head=new Uint8Array(await file.slice(0,24).arrayBuffer());
  const has=(s,i=0)=>Array.from(s).every((c,k)=>head[i+k]===c.charCodeAt(0));
  const looksValid={
    "image/jpeg":has("\xff\xd8\xff"),
    "image/png":has("\x89PNG\r\n\x1a\n"),
    "image/webp":has("RIFF")&&has("WEBP",8),
    "video/mp4":has("ftyp",4),
    "video/webm":has("\x1a\x45\xdf\xa3")
  };
  if(!looksValid[file.type])throw Error("Содержимое файла не соответствует выбранному формату.");
}
function syncClip(){
  const view=$("clipPreview");
  if(!attached.clip||!Number.isFinite(view.duration)||!view.duration)return;
  const t=player.currentTime%view.duration;
  if(Math.abs(view.currentTime-t)>.12)view.currentTime=t;
  if(player.paused)view.pause();
  else if(view.paused)view.play().catch(()=>{});
}
function setAttachment(key,file){
  const cap=key==="clip"?"Clip":"Cover";
  const preview=$(key+"Preview");
  if(key==="clip")preview.pause();
  const url=preview.getAttribute("src");
  if(url)URL.revokeObjectURL(url);
  preview.removeAttribute("src");
  preview.hidden=!file;
  attached[key]=file||null;
  text(key+"Name",file?file.name:tr(assets[key].label));
  $("remove"+cap).hidden=!file;
  if(file)preview.src=URL.createObjectURL(file);
  if(key==="clip")preview.load();
}
async function attach(key,file){
  if(!file||busy)return;
  const {types,limit}=assets[key],ext=file.name.split(".").pop().toLowerCase();
  if(!Object.hasOwn(types,ext))throw Error(key==="clip"?"Поддерживаются MP4 и WebM.":"Поддерживаются JPEG, PNG и WebP.");
  if(!file.size||file.size>limit)throw Error(tr("Выберите файл до ")+(limit/MiB)+tr(" МБ."));
  const source=new File([file],file.name,{type:types[ext]});
  const current=track;
  await checkSignature(source);
  if(busy||current!==track)return;
  setAttachment(key,source);
  modify();
  if(key==="clip")notify(tr("Видеофон воспроизводится без звука. Проект сохраняет исходный файл целиком."));
}
for(const key of Object.keys(assets)){
  const cap=key==="clip"?"Clip":"Cover";
  $("add"+cap).onclick=()=>$(key).click();
  $("remove"+cap).onclick=()=>{setAttachment(key,null);modify()};
  $(key).onchange=e=>{attach(key,e.target.files[0]).catch(fail);e.target.value=""};
  $(key+"Preview").onerror=()=>{
    if(!attached[key])return;
    notify(tr("Браузер не может показать ")+(key==="clip"?tr("этот видеофон. Попробуйте MP4 с H.264."):tr("обложку. Попробуйте JPEG.")));
    $(key+"Preview").hidden=true;
  };
}
$("clipPreview").onloadedmetadata=syncClip;
function lamps(){
  const ctx=$("lights").getContext("2d");
  let seed=379;
  function rand(){seed=(seed*16807)%2147483647;return seed/2147483647}
  function glow(x,y,r,rgb,alpha){
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,"rgba("+rgb+","+alpha+")");g.addColorStop(1,"rgba("+rgb+",0)");
    ctx.fillStyle=g;ctx.fillRect(x-r,y-r,r*2,r*2);
  }
  ctx.globalCompositeOperation="screen";
  for(const [x,dx,rgb] of [[40,310,"176,97,222"],[210,360,"255,177,93"],[850,-390,"255,158,78"],[1030,-260,"227,78,116"]]){
    glow(x,-20,280,rgb,.36);glow(x,-12,62,rgb,.89);
    for(let j=0;j<35;j++){
      const drift=rand()*130-65;
      const g=ctx.createLinearGradient(x,0,x,400);
      g.addColorStop(0,"rgba("+rgb+",.022)");g.addColorStop(.95,"rgba("+rgb+",0)");
      ctx.fillStyle=g;ctx.beginPath();ctx.moveTo(x-18,-4);ctx.lineTo(x+18,-4);
      ctx.lineTo(x+dx+drift+80,400);ctx.lineTo(x+dx+drift-80,400);ctx.fill();
    }
  }
  glow(520,435,370,"238,103,34",.25);
  for(let i=0;i<420;i++){
    const x=rand()*1100,y=400-380*Math.pow(rand(),2);
    if(Math.abs(x-550)<340&&y<320&&rand()>.05)continue;
    const color=rand()>.3?"255,184,108":"236,149,235";
    glow(x,y,rand()*6+1,color,rand()*.75+.15);
    if(y>325&&rand()<.24)glow(x,y,rand()*34+6,color,rand()*.2);
  }
}
function wave(ms){
  const canvas=$("wave"),c=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
  const x=duration?ms/duration*w:0;
  c.clearRect(0,0,w,h);
  for(let i=0;i<200;i++){
    const a=peaks.length?Math.max(.04,peaks[i]):.08;
    const len=Math.round(a*74);
    c.fillStyle=i*5<x?"#ffbf73":"#58565f";
    c.fillRect(i*5,(h-len)/2,3,len);
  }
  c.fillStyle="#ffb962";
  for(const t of marks){const px=t/duration*w;c.fillRect(px,0,1.5,marks.length>60?13:h);c.fillRect(px-3,0,7,6)}
  if(track){c.fillStyle="#fffaee";c.fillRect(Math.min(x,w-3),4,3,h-8)}
}
// Estimate vocal onsets using the centre of a stereo mix. Store only 20 ms bins.
// This is a timing aid, not speech recognition. Short pauses consume less lyric time.
function analyzeFrames(buffer){
  const left=buffer.getChannelData(0),right=buffer.numberOfChannels>1?buffer.getChannelData(1):left;
  const step=Math.round(buffer.sampleRate*.02),n=Math.ceil(left.length/step);
  const stride=Math.max(1,Math.floor(buffer.sampleRate/8000));
  const amp=new Float32Array(n),envelope=new Float32Array(200);
  let lp=0;
  for(let i=0;i<n;i++){
    let energy=0,peak=0;
    const end=Math.min(left.length,(i+1)*step);
    for(let j=i*step;j<end;j+=stride){
      const v=(left[j]+right[j])*.5;
      lp+=.13*(v-lp);
      energy+=(v-lp)*(v-lp);
      peak=Math.max(peak,Math.abs(left[j]),Math.abs(right[j]));
    }
    amp[i]=Math.sqrt(energy*stride/step);
    const col=Math.floor(i/n*200);
    envelope[col]=Math.max(envelope[col],Math.sqrt(peak));
  }
  peaks=envelope;
  const ordered=amp.slice().sort(),loud=ordered[Math.floor(n*.92)];
  if(!(loud>.00005))return null;
  const gate=Math.max(loud*.035,Math.min(loud*.45,ordered[Math.floor(n*.10)]*1.1));
  const onset=new Float32Array(n),mass=new Float64Array(n+1);
  let first=n,last=-1,prev=0;
  for(let i=0;i<n;i++){
    const strength=Math.min(1.4,amp[i]/loud);
    const heard=amp[i]>gate;
    if(heard){first=Math.min(first,i);last=i}
    onset[i]=heard?Math.max(0,strength-prev):0;
    prev=.7*prev+.3*strength;
    mass[i+1]=mass[i]+(heard ? .50+.5*Math.sqrt(strength) : .035);
  }
  if(last-first<5)return null;
  const nextSound=new Uint32Array(n);
  let nearest=last;
  for(let i=last;i>=first;i--){
    if(amp[i]>gate)nearest=i;
    nextSound[i]=nearest;
  }
  return {mass,onset,nextSound,first,last,step:step*1000/buffer.sampleRate};
}
async function analyze(file){
  const Offline=window.OfflineAudioContext||window.webkitOfflineAudioContext;
  if(demo||duration>720000||file.size>64*MiB||!Offline)return;
  analyzing=true;update();
  try{
    const ctx=new Offline(1,1,8000);
    const buffer=await ctx.decodeAudioData(await file.arrayBuffer());
    if(track!==file)return;
    stereo=buffer.numberOfChannels>1;
    activity=analyzeFrames(buffer);
    setReduce(reduce);
  }catch{
    // Manual timing and the duration-based draft are still available.
  }finally{
    if(track===file){analyzing=false;update()}
  }
}
function suggestMarks(){
  const units=parsed.units;
  if(!units.length||!track||analyzing||busy)return;
  if(units.length>duration)throw Error("Слишком много фрагментов для такой короткой записи.");
  if(marks.length&&!demo&&!confirm(tr("Заменить текущие метки приблизительной разметкой?")))return;
  const weights=units.map((item,i)=>{
    const value=item.text.trim();
    const vowels=value.match(/[аеёиоуыэюяaeiouy]/gi)?.length||0;
    const pause=units[i+1]?.line!==item.line ? .65 : 0;
    return Math.max(1,vowels*.8+value.length*.085)+pause+(/[.!?,…]$/.test(value) ? .45 : 0);
  });
  const total=weights.reduce((a,b)=>a+b,0);
  const guess=[];
  let cursor=0;
  for(let i=0;i<weights.length;i++){
    const pct=cursor/total;
    let ms=duration*pct;
    if(activity){
      const {mass,onset,nextSound,first,last,step}=activity;
      const goal=mass[first]+pct*(mass[last+1]-mass[first]);
      const index=Math.max(first,Math.min(last,active(mass,goal)));
      // If a predicted line starts in a long pause, try the next audible phrase.
      // Limit adjustment to less than half its nominal weight to avoid collisions.
      const headroom=(mass[last+1]-mass[first])*.42*weights[i]/total;
      const center=mass[nextSound[index]]-goal<headroom?nextSound[index]:index;
      const radius=Math.max(2,Math.min(mode==="line"?30:7,Math.round((last-first)/weights.length*.32)));
      let best=center,score=-Infinity;
      for(let j=Math.max(first,center-radius);j<=Math.min(last,center+radius);j++){
        const candidate=onset[j]-.38*Math.abs(j-center)/radius;
        if(candidate>score){score=candidate;best=j}
      }
      ms=best*step;
    }
    const earliest=i===0?0:guess[i-1]+1,latest=duration-weights.length+i;
    guess.push(Math.max(earliest,Math.min(latest,Math.round(ms))));
    cursor+=weights[i];
  }
  editedLyrics();clearTiming();player.pause();marks=guess;autoDraft=true;modify();drawList();seek(Math.max(0,marks[0]-650));
  $("list").scrollTop=0;
  notify(activity?tr("Метки оценены по записи и длине фраз. Проверьте их на слух."):tr("Метки распределены по длине фраз. Проверьте их на слух."));
}
function paint(force=false){
  const t=position(),ix=active(marks,t),line=parsed.units[Math.max(0,ix)]?.line??0;
  const ready=built.lines[line],row=parsed.lines[line];
  if(force||painted[0]!==line){
    $("sing").dataset.voice=duet&&voices[line]?String(voices[line]):"0";
    $("sing").replaceChildren();
    const parts=ready?built.syllables.slice(ready.from,ready.to):row?.parts.map(txt=>({text:txt}))||[];
    const spans=parts.map(part=>{
      const span=document.createElement("span");span.textContent=part.text;
      $("sing").append(span);return span;
    });
    if(!parts.length)text("sing",tr("Здесь появится текст"));
    text("next",parsed.lines[line+1]?.text||"");
    painted=[line,spans,parts,-2];$("screen").scrollTop=0;
  }
  const [,spans,parts]=painted;
  for(let i=0;i<spans.length;i++){
    const s=parts[i];
    const p=ready?Math.max(0,Math.min(1,(t-s.start_ms)/(s.end_ms-s.start_ms))):
      mode==="part"&&row.offset+i<=ix?1:0;
    spans[i].style.setProperty("--p",(p*(2-p)*100).toFixed(2)+"%");
  }
  if(painted[3]!==ix||force){
    const rows=$("list").children;
    $("list").querySelector(".current")?.classList.remove("current");
    if(ix>=0){
      const current=rows[ix];current?.classList.add("current");
      if(!force&&!player.paused&&marks.length===parsed.units.length&&current&&!$("list").contains(document.activeElement)){
        const list=$("list"),rel=current.getBoundingClientRect().top-list.getBoundingClientRect().top;
        if(rel<0||rel+current.offsetHeight>list.clientHeight)list.scrollTop+=rel-44;
      }
    }
    painted[3]=ix;
  }
  text("now",clock(t));$("seek").value=t;
  if(force||Math.floor(t/30)!==waveTick){waveTick=Math.floor(t/30);wave(t)}
}
function syncPlay(){
  syncClip();
  const label=player.paused?tr("Слушать"):tr("Пауза");
  for(const id of ["playIcon","listenIcon","stagePlayIcon"])$(id).setAttribute("href",player.paused?"#i-play":"#i-pause");
  text("listenText",label);text("stagePlayText",label);
  $("play").setAttribute("aria-label",label);
  cancelAnimationFrame(frame);
  function tick(){paint();if(!player.paused)frame=requestAnimationFrame(tick)}
  tick();
}
function update(){
  built=compile(parsed,mode,marks,duration);
  const total=parsed.units.length,n=marks.length,done=n===total&&total>0;
  text("count",n+tr(" из ")+total);
  text("lineCount",tr("Строк · ")+parsed.lines.length);
  $("bar").style.width=(total?n/total*100:0)+"%";
  text("badge",!track?tr("Без аудио"):demo?tr("Пример без звука"):autoDraft?tr("Авторазметка"):done?tr("Готово"):tr("Черновик"));
  $("review").hidden=!autoDraft||!done;
  $("auto").disabled=!total||!track||busy||analyzing;
  $("auto").setAttribute("aria-busy",analyzing?"true":"false");
  $("duet").checked=duet;
  $("duetHint").hidden=!duet;
  $("precision").hidden=duet||!!uncertain.size;
  text("precision",ends?tr("Начало и конец, с"):tr("Метки в секундах"));
  if($("lyricsReview")){
    $("lyricsReview").hidden=!uncertain.size;
    text("lyricsReview",tr("Проверить слоги · ")+uncertain.size);
  }
  $("list").classList.toggle("with-voices",duet);
  $("list").classList.toggle("with-ends",!!ends);
  $("save").disabled=!track||busy;
  $("listen").disabled=!track||busy||demo;
  for(const id of ["play","stagePlay","fullscreen","seek","start","rewind"])$(id).disabled=!track||busy;
  $("undo").disabled=$("reset").disabled=!n||busy;
  $("mark").disabled=!total||!track||busy;
  text("markLabel",done?tr("Слушать с начала"):mode==="part"?tr("Метка фразы"):tr("Метка строки"));
  $("mark").querySelector("kbd").hidden=done;
  $("mark").querySelector("use").setAttribute("href",done?"#i-play":"#i-time");
  text("status",!track?tr("Выберите фонограмму, затем добавьте текст."):
    recognition?tr("Распознаём текст. Если вы начнёте редактировать слова или метки, распознавание остановится."):
    !total?tr("Введите текст песни. Одна фраза на строку."):
    analyzing?tr("Анализируем громкость и паузы на вашем устройстве…"):
    autoDraft&&done&&ends?tr("Сверьте текст и подсветку на слух. Справа у каждого слога указаны начало и конец в секундах."):
    autoDraft&&done?tr("Это приблизительная разметка без распознавания слов. Послушайте запись и уточните время в полях справа."):
    done?(demo?tr("Пример без звука. Нажмите ▶ для просмотра или выберите свою фонограмму."):tr("Разметка готова. Проверьте подсветку и скачайте проект.")):
    tr("Включите воспроизведение и нажимайте пробел в начале ")+(mode==="line"?tr("строки"):tr("слова или слога"))+tr(". Время можно править в секундах."));
  refreshTitle();paint(true);renderStems();renderLyrics();
}
function drawList(scroll=false,changed=-1){
  const list=$("list"),prev=list.scrollTop,frag=document.createDocumentFragment();
  const incremental=changed>=0&&list.children.length===parsed.units.length;
  const start=incremental?changed:0;
  const stop=incremental?Math.min(changed+2,parsed.units.length):parsed.units.length;
  for(let i=start;i<stop;i++){
    const item=parsed.units[i],row=document.createElement("div"),idx=document.createElement("span"),word=document.createElement("button");
    row.className="cue"+(i===marks.length?" pending":"");
    idx.className="idx";idx.textContent=String(i+1).padStart(2,"0");
    word.textContent=item.text;word.title=tr("Перейти к метке");word.disabled=i>=marks.length;
    if(uncertain.has(i)){row.classList.add("uncertain");word.title=tr("Проверьте слог на слух · перейти к метке")}
    word.onclick=()=>seek(marks[i]);row.append(idx,word);
    if(duet){
      const toggle=document.createElement("button");
      toggle.className="voice";
      const voice=voices[item.line]||0;
      toggle.dataset.voice=String(voice);
      toggle.textContent=voice?tr("Голос ")+voice:tr("Вместе");
      toggle.title=tr("Сменить исполнителя всей строки");
      toggle.setAttribute("aria-label",tr("Строка ")+(item.line+1)+" · "+toggle.textContent+tr(" · сменить голос"));
      toggle.onclick=()=>{
        editedLyrics();
        voices[item.line]=(voice+1)%3;
        modify();drawList();
        $("list").children[i]?.querySelector(".voice")?.focus({preventScroll:true});
      };
      row.insertBefore(toggle,word);
    }
    if(i<marks.length){
      const input=document.createElement("input");input.type="number";input.step=".001";input.min=0;
      input.setAttribute("aria-label",tr("Метка ")+(i+1)+tr(", секунды"));input.title=tr("Секунды · шаг 0,001 с");input.value=(marks[i]/1000).toFixed(3);
      // A result must never replace a time while a user is still typing it.
      input.oninput=()=>{if(recognition){editedLyrics();update()}};
      function timeEdited(){
        editedLyrics();
        uncertain.delete(i);row.classList.remove("uncertain");word.title=tr("Перейти к метке");
        modify();update();seek(marks[i]);
      }
      input.onchange=()=>{
        const t=Math.round(input.valueAsNumber*1000);
        if(!Number.isFinite(t)||t<=(marks[i-1]??-1)||t>=(marks[i+1]??duration)){
          notify(tr("Время должно находиться между соседними метками."));input.value=(marks[i]/1000).toFixed(3);return;
        }
        marks[i]=t;
        input.value=(t/1000).toFixed(3);
        if(ends){
          if(i&&ends[i-1]>t){
            ends[i-1]=t;
            list.children[i-1].querySelector(".times input:last-child").value=(t/1000).toFixed(3);
          }
          if(ends[i]<=t)ends[i]=marks[i+1]??Math.min(t+950,duration);
          input.nextElementSibling.value=(ends[i]/1000).toFixed(3);
        }
        timeEdited();
      };
      input.onkeydown=e=>{if(e.key==="Enter")input.blur()};
      if(ends){
        const times=document.createElement("span"),end=input.cloneNode();
        times.className="times";
        input.title=tr("Начало слога, с");
        end.title=tr("Конец слога, с");end.setAttribute("aria-label",tr("Конец слога ")+(i+1)+tr(", секунды"));
        end.value=(ends[i]/1000).toFixed(3);
        end.oninput=input.oninput;
        end.onkeydown=e=>{if(e.key==="Enter")end.blur()};
        end.onchange=()=>{
          const t=Math.round(end.valueAsNumber*1000);
          if(!Number.isFinite(t)||t<=marks[i]||t>(marks[i+1]??duration)){
            notify(tr("Конец слога должен быть после его начала и не позже следующей метки."));
            end.value=(ends[i]/1000).toFixed(3);return;
          }
          ends[i]=t;end.value=(t/1000).toFixed(3);timeEdited();
        };
        times.append(input,end);row.append(times);
      }else row.append(input);
    }else{
      const wait=document.createElement("span");wait.className="waiting";wait.textContent=i===marks.length?tr("Далее"):"—";row.append(wait);
    }
    if(incremental)list.children[i].replaceWith(row);else frag.append(row);
  }
  if(!incremental)list.replaceChildren(frag);list.scrollTop=prev;
  if(scroll){
    const next=list.children[Math.min(marks.length,list.children.length-1)];
    if(next)list.scrollTop+=next.getBoundingClientRect().top-list.getBoundingClientRect().top-list.clientHeight/2+22;
  }
  update();
}
// When a spelling correction adds or removes syllables, keep the exact timings
// on either side. Estimate only the edited range, borrowing time if it is packed.
function retimeEdit(next){
  const before=parsed.units,after=next.units,n=after.length;
  if(!n||n>duration){marks=[];clearTiming();return}
  const matches=(i,j)=>before[i].text.trim()===after[j].text.trim();
  let a=0,b=before.length,c=n;
  while(a<Math.min(b,c)&&matches(a,a))a++;
  while(b>a&&c>a&&matches(b-1,c-1)){b--;c--}
  if(b===c){
    for(let i=a;i<c;i++)if(!matches(i,i))uncertain.delete(i);
    return;
  }
  const count=c-a,limit=marks[b]??duration;
  let from=marks[a]??limit,to=b>a?ends[b-1]:limit;
  if(b===a&&count){
    from=a?ends[a-1]:0;
    if(!a)from=Math.max(0,to-950*count);
    else to=Math.min(to,from+950*count);
    if(to-from<count)from=a?marks[a-1]+Math.floor((to-marks[a-1])/(count+1)):0;
    // At the very start the first existing syllable may begin at 0.
    if(!a&&to<count)to=Math.floor(ends[0]*count/(count+1));
  }
  const start=marks.slice(0,a),finish=ends.slice(0,a);
  const check=new Set([...uncertain].filter(i=>i<a));
  for(let i=0;i<count;i++){
    start.push(Math.round(from+(to-from)*i/count));
    finish.push(Math.round(from+(to-from)*(i+1)/count));
    check.add(a+i);
  }
  for(let i=b;i<marks.length;i++){
    if(uncertain.has(i))check.add(start.length);
    start.push(marks[i]);finish.push(ends[i]);
  }
  if(!a&&b===a&&count&&start[count]<to)start[count]=to;
  for(let i=0;i<n;i++)start[i]=Math.max((start[i-1]??-1)+1,Math.min(start[i],duration-n+i));
  for(let i=0;i<n;i++)finish[i]=Math.max(start[i]+1,Math.min(finish[i],start[i+1]??duration));
  marks=start;ends=finish;uncertain=check;autoDraft=true;
}
function rebuild(){
  editedLyrics();reviewIndex=-1;
  const p=parseText($("words").value,mode);
  let redraw=-1;
  if(ends&&mode==="part"&&marks.length===parsed.units.length){
    // Ordinary spelling corrections should not rebuild hundreds of time fields.
    if(p.units.length===parsed.units.length&&p.lines.length===parsed.lines.length){
      for(let i=0;i<p.units.length;i++){
        if(p.units[i].text===parsed.units[i].text&&p.units[i].line===parsed.units[i].line)continue;
        if(redraw<0)redraw=i;
        else if(i>redraw+1){redraw=-1;break}
      }
    }
    retimeEdit(p);
  }
  else if(p.units.length!==parsed.units.length){
    let same=0;
    while(same<marks.length&&parsed.units[same]?.text===p.units[same]?.text)same++;
    if(same<marks.length){marks=marks.slice(0,same);notify(tr("После изменения текста разметьте новые фразы и продолжение."))}
    if(!marks.length)clearTiming();
    else{
      if(ends)ends=ends.slice(0,same);
      uncertain=checkedIndices([...uncertain],same);
    }
  }
  if(parsed.lines.length!==p.lines.length){
    const old=parsed.lines;
    let prefix=0,suffix=0;
    while(prefix<Math.min(old.length,p.lines.length)&&old[prefix].text===p.lines[prefix].text)prefix++;
    while(suffix<Math.min(old.length,p.lines.length)-prefix&&old.at(-1-suffix).text===p.lines.at(-1-suffix).text)suffix++;
    voices=p.lines.map((_,i)=>voices[i<p.lines.length-suffix?i:i-p.lines.length+old.length]??(duet?1+i%2:0));
  }
  parsed=p;modify();drawList(false,redraw);
}
function reset(){
  if(!marks.length||!confirm(tr("Сбросить разметку и начать с начала? Текст и звук останутся.")))return;
  editedLyrics();clearTiming();marks=[];player.pause();seek(0);modify();drawList(true);

}
function mark(){
  if(busy||!track||!parsed.units.length)return;
  if(marks.length===parsed.units.length){
    seek(0);play();return;
  }
  const t=position();
  if(t>=(duration)||t<=(marks.at(-1)??-1)){
    notify(tr("Перейдите к следующей фразе или отмените последнюю метку."));return;
  }
  editedLyrics();
  if(ends){
    if(ends.length)ends[ends.length-1]=Math.min(ends.at(-1),t);
    ends.push(Math.min(duration,t+950));
  }
  marks.push(t);modify();drawList(true,ends?-1:marks.length-1);
}


function replaceAllowed(){return !dirty||confirm(tr("Заменить текущий проект? Несохранённые правки будут потеряны."))}
function leaveTrack(){
  if(localKfn){
    inspection?.abort.abort();inspection=null;suggestedArtist="";
  }
  stopLyrics();clearPrepared();clearTiming();lyricsNote="";lyricsError=false;suggestedTitle="";
  if(localStems){disposeStems();flattened=false}
  player.onplay=player.onpause=player.onseeked=player.onended=null;
  player.pause();cancelAnimationFrame(frame);
  $("clipPreview").pause();
  ctl?.dispose();ctl=null;
  if(player.src)URL.revokeObjectURL(player.src);
  player=new Audio();track=null;duration=0;peaks=[];stereo=null;activity=null;analyzing=false;
}
function renderAudioInfo(){
  text("audioName",!track||demo?tr("Добавить MP3"):track.name);
  text("audioInfo",!track||demo?tr("MP3, WAV, M4A, OGG или FLAC · до 120 МБ"):track.name.split(".").pop().toUpperCase()+" · "+clock(duration).slice(0,-3)+tr("  ·  Заменить файл"));
}
function blank(){
  if(busy||!replaceAllowed())return;
  leaveTrack();builtInExample=dirty=demo=false;
  if(localKfn)setRelease("");
  for(const key of Object.keys(assets))setAttachment(key,null);
  setReduce(0);duet=autoDraft=false;voices=[];
  $("title").value=$("artist").value=$("words").value="";
  $("mode").value=mode="line";marks=[];parsed=parseText("",mode);
  renderAudioInfo();
  text("duration","/ 00:00");$("seek").max=1;drawList();syncPlay();revision++;
}
const editControls=["langRu","langEn","source","open","clear","drop","artist","title","words","mode","reduce","addCover","addClip","removeClip","removeCover","duet","review"];
async function load(file,meta=null,isDemo=false,extras={}){
  if(!file||busy)return false;
  const ext=file.name.split(".").pop().toLowerCase();
  const type=meta?file.type:Object.hasOwn(audioTypes,ext)?audioTypes[ext]:null;
  if(!type||!Object.values(audioTypes).includes(type))throw Error("Выберите MP3, WAV, M4A, OGG, AAC, Opus или FLAC.");
  if(!file.size||file.size>LIMIT)throw Error("Нужен непустой аудиофайл до 120 МБ.");
  if(!isDemo&&meta&&!replaceAllowed())return false;
  const replacing=!meta&&track&&!demo;
  const replaceGenerated=replacing&&localLyrics&&$("autoLyrics").checked&&generatedLyrics&&generatedLyrics===$("words").value;
  const updateTitle=replacing&&(localLyrics||localKfn)&&suggestedTitle&&suggestedTitle===$("title").value;
  if(replacing&&marks.length&&!confirm(replaceGenerated?
    tr("Удалить распознанный текст и метки этой песни и распознать новую запись?"):
    tr("При смене фонограммы текст останется, а метки сбросятся. Заменить звук?")))return false;
  const media=new Audio(),url=URL.createObjectURL(file.slice(0,file.size,type));
  busy=true;
  for(const id of editControls)$(id).disabled=true;
  $("list").inert=true;
  update();
  try{
    await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>end(false),15000);
      function end(ok){
        clearTimeout(timer);media.onloadedmetadata=media.onerror=null;
        if(ok)resolve();else reject(Error("Браузер не смог открыть аудио. Проверьте файл или выберите MP3 либо WAV."));
      }
      media.onloadedmetadata=()=>end(true);media.onerror=()=>end(false);
      media.preload="metadata";media.src=url;
    });
    const ms=Math.round(media.duration*1000);
    if(!Number.isInteger(ms)||ms<1||ms>MAXTIME)throw Error("Продолжительность записи должна быть не больше двух часов.");
    const nextMode=meta?.editor.mode??mode;
    const freshLyrics=replaceGenerated&&ms<=600100&&$("autoLyrics").checked;
    const nextWords=meta?.editor.text??(freshLyrics||demo&&$("words").value===sampleText()?"":$("words").value);
    const nextParsed=parseText(nextWords,nextMode),nextMarks=meta?.editor.marks??[];
    if(!validMarks(nextParsed,nextMarks,ms))throw Error("Последняя метка выходит за пределы фонограммы.");
    const replaceExample=demo;
    if(localKfn){
      if(meta||replacing)setRelease(meta?.release_date);
      if(replacing&&suggestedArtist&&suggestedArtist===$("artist").value)$("artist").value="";
    }
    leaveTrack();track=file;bindPlayer(media);duration=ms;peaks=[];
    builtInExample=isDemo;
    demo=isDemo||!!meta?.silent_example;
    $("words").value=nextWords;mode=$("mode").value=nextMode;parsed=nextParsed;marks=nextMarks;
    autoDraft=meta?.editor.auto===true;
    if(meta){
      if(mode==="part"&&marks.length&&validEnds(meta.editor.ends,marks,ms)){
        ends=meta.editor.ends.slice();
        uncertain=checkedIndices(meta.editor.uncertain,marks.length);
      }
      for(const key of Object.keys(assets))setAttachment(key,extras[key]);
      voices=parsed.lines.map((_,i)=>{
        const v=meta.editor.voices?.[i]??meta.lines?.[i]?.voice;
        return v===1||v===2?v:0;
      });
      duet=typeof meta.editor.duet==="boolean"?meta.editor.duet:voices.some(Boolean);
      flattened=meta.editor.stem_mix===true;
      setReduce(meta.vocal_reduce??0);
      $("title").value=meta.title;$("artist").value=meta.artist;
    }else{
      setReduce(localStems?0:reduce);
      if(freshLyrics||replaceExample&&!nextWords)voices=[];
      if(localLyrics&&nextWords.trim()&&ms<=600100)
        lyricsNote="Ваш текст остался в редакторе. Для замены нажмите «Распознать заново».";
      if(replaceExample&&$("title").value===tr("Проверка звука"))$("title").value="";
      if(replaceExample&&$("artist").value==="NUBO Studio")$("artist").value="";
      if(updateTitle||!$("title").value.trim()){
        suggestedTitle=file.name.replace(/\.[^.]+$/,"").slice(0,150);
        $("title").value=suggestedTitle;
      }
    }
    renderAudioInfo();
    text("duration","/ "+clock(ms).slice(0,-3));$("seek").max=ms;
    dirty=!meta;drawList();$("list").scrollTop=0;syncPlay();
    if(isDemo)seek(1650);else if(meta)notify(tr("Проект открыт. Можно продолжить разметку."));
    if(localKfn&&!meta&&!demo)inspectAudio(file);
    if(localLyrics&&!meta&&!demo&&!nextWords.trim()&&$("autoLyrics").checked&&duration<=600100){
      queueMicrotask(()=>{if(track===file&&$("autoLyrics").checked)recognize(true)});
    }else analyze(file);
    return true;
  }catch(e){if(player!==media)URL.revokeObjectURL(url);throw e}
  finally{
    busy=false;
    for(const id of editControls)$(id).disabled=false;
    $("list").inert=false;
    update();revision++;
  }
}
function makeProject(){
  if(!track||busy||waitingForMix())return null;
  const release=localKfn?releaseValue():"";
  if(release&&!validRelease(release))throw Error("Укажите год от 1000 до 2999 или оставьте поле пустым.");
  const audio=stems?.selected||track;
  const filetype=stems?.selected?"audio/wav":Object.values(audioTypes).includes(track.type)?track.type:audioTypes[track.name.split(".").pop().toLowerCase()];
  const filename=stems?.selected?track.name.replace(/\.[^.]*$/,"").slice(0,280)+" - NUBO.wav":
    builtInExample?tr("Пример без звука.wav"):track.name;
  const meta={format:"nubo-karaoke",version:1,artist:$("artist").value,title:$("title").value,
    ...(release?{release_date:release}:{}),
    duration_ms:duration,silent_example:demo,complete:!!marks.length&&marks.length===parsed.units.length,
    vocal_reduce:stems?.selected?0:reduce,audio:{name:filename,type:filetype,bytes:audio.size},
    editor:{text:$("words").value,mode,marks:marks.slice(),duet,voices:voices.slice(),auto:autoDraft,
      ...(ends?{ends:ends.slice(),uncertain:[...uncertain]}:{}),
      ...(stems?.selected||flattened?{stem_mix:true}:{})},...built};
  for(const [key,blob] of Object.entries(attached)){
    if(blob)meta[key]={name:blob.name,type:blob.type,bytes:blob.size};
  }
  const title=[meta.artist.trim(),meta.title.trim()].filter(Boolean).join(" - ");
  const name=localKfn?safeStem(title):title.replace(/[<>:"/\\|?*\x00-\x1f]/g,"_").slice(0,150);
  const payload=pack(meta,audio,attached.cover,attached.clip);
  return {file:new File([payload],(name||"NUBO Studio")+".nbo",{type:payload.type}),meta,revision};
}
function downloadFile(file,name){
  const link=document.createElement("a");
  link.href=URL.createObjectURL(file);
  link.download=name;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(link.href),60000);
}
async function saveKfn(){
  if(!localKfn||exportingKfn)return;
  renderKfn();
  if($("saveKfn").disabled)return;
  try{
    const project=makeProject();
    if(!project)return;
    exportingKfn=true;renderKfn();
    const response=await fetch("/api/studio/kfn?name=song.nbo",{
      method:"POST",body:project.file,headers:binaryHeaders,redirect:"error"});
    if(!response.ok||/json/i.test(response.headers.get("Content-Type")||"")){
      const data=await response.json().catch(()=>null);
      throw Error(typeof data?.error==="string"?data.error:"Не удалось создать файл .kfn. Проверьте разметку и повторите попытку.");
    }
    const output=await response.blob();
    if(!output.size||/^text\//i.test(output.type))throw Error("Студия не вернула файл .kfn. Повторите попытку.");
    downloadFile(output,project.file.name.replace(/\.nbo$/i,".kfn"));
    // Exporting a snapshot never marks the editable NBO project as saved.
    notify(project.revision===revision?tr("Файл .kfn передан в загрузки. Для дальнейших правок сохраните и проект .nbo."):
      tr("В .kfn вошла версия на момент экспорта. Последующие изменения остались в редакторе."));
  }catch(e){
    notify(e instanceof TypeError?tr("Нет связи с локальной студией. Повторите попытку."):e.message);
  }finally{exportingKfn=false;renderKfn()}
}
function save(){
  if(!track||busy)return;
  if(waitingForMix())return notify(tr("Дождитесь готовности звука перед сохранением."));
  try{
    const {file,meta}=makeProject();
    downloadFile(file,file.name);
    dirty=false;refreshTitle();
    notify((meta.complete?tr("Проект"):tr("Черновик"))+tr(" передан в загрузки. Проверьте сохранение файла."));
  }catch(e){fail(e)}
}
async function openProject(file){
  if(!file||busy)return false;
  if(!/\.(nbo|nubo)$/i.test(file.name)){
    notify(tr("Выберите проект .nbo или .nubo."));
    return false;
  }
  try{
    const project=await unpack(file);
    return await load(project.file,project.meta,false,project.attached);
  }catch(e){fail(e);return false}
}
function pick(file){
  if(!file)return;
  if(/\.(nbo|nubo)$/i.test(file.name))openProject(file);
  else if(/\.(jpe?g|png|webp)$/i.test(file.name))attach("cover",file).catch(fail);
  else if(/\.(mp4|webm)$/i.test(file.name))attach("clip",file).catch(fail);
  else load(file).catch(fail);
}
$("clear").onclick=blank;$("save").onclick=save;$("open").onclick=()=>$("project").click();
$("project").onchange=e=>{openProject(e.target.files[0]);e.target.value=""};
$("source").onchange=e=>{pick(e.target.files[0]);e.target.value=""};
$("drop").onclick=()=>$("source").click();
window.addEventListener("dragover",e=>e.preventDefault());
window.addEventListener("drop",e=>{
  e.preventDefault();$("drop").classList.remove("over");
  if(!isExpanded())pick(e.dataTransfer.files[0]);
});
$("drop").ondragenter=()=>$("drop").classList.add("over");
$("drop").ondragleave=()=>$("drop").classList.remove("over");
$("artist").oninput=$("title").oninput=modify;
$("reduce").oninput=e=>{
  const value=Number(e.target.value)/100;
  if(localStems){requestMix(value);return}
  setReduce(value);modify();
};
$("auto").onclick=()=>{try{suggestMarks()}catch(e){fail(e)}};
$("review").onclick=()=>{editedLyrics();autoDraft=false;uncertain.clear();modify();drawList()};
$("duet").onchange=()=>{
  editedLyrics();
  duet=$("duet").checked;
  if(duet&&!voices.some(Boolean))voices=parsed.lines.map((_,i)=>1+i%2);
  modify();drawList();
};
$("words").oninput=rebuild;
$("mode").onchange=()=>{
  if(marks.length&&!demo&&!confirm(tr("Сменить способ разметки? Старые метки сбросятся."))){$("mode").value=mode;return}
  player.pause();seek(0);marks=[];clearTiming();mode=$("mode").value;rebuild();
};
$("play").onclick=$("listen").onclick=$("stagePlay").onclick=()=>{if(player.paused)play();else player.pause()};
const stage=$("stage");
function isExpanded(){return stage.classList.contains("expanded")}
function setExpanded(expanded){
  stage.classList.toggle("expanded",expanded);
  for(const el of document.querySelectorAll("header,aside,#sync,.deck > :not(.stage)"))el.inert=expanded;
  const label=expanded?tr("Выйти из полноэкранного режима (Esc)"):tr("На весь экран");
  $("fullscreen").title=label;
  $("fullscreen").setAttribute("aria-label",label);
  $("fullscreenIcon").setAttribute("href",expanded?"#i-collapse":"#i-expand");
  $("stagePlay").hidden=!expanded;
  $(expanded?"stagePlay":"fullscreen").focus({preventScroll:true});
}
document.addEventListener("fullscreenchange",()=>setExpanded(document.fullscreenElement===stage));
$("fullscreen").onclick=async ()=>{
  if(document.fullscreenElement===stage){
    try{await document.exitFullscreen()}catch{setExpanded(document.fullscreenElement===stage)}
    return;
  }
  if(isExpanded())return setExpanded(false);
  // In embedded browsers the stage can still fill the available window.
  if(document.fullscreenEnabled&&stage.requestFullscreen){
    try{await stage.requestFullscreen();return}catch{}
  }
  setExpanded(true);
};
$("seek").oninput=()=>seek(Number($("seek").value));
$("start").onclick=()=>seek(0);$("rewind").onclick=()=>seek(position()-3000);
$("mark").onclick=mark;$("reset").onclick=()=>reset();
$("undo").onclick=()=>{
  if(!marks.length)return;
  editedLyrics();const old=marks.pop();ends?.pop();uncertain.delete(marks.length);
  if(!marks.length)clearTiming();
  player.pause();modify();drawList(true,marks.length);seek(Math.max(0,old-1300));
};
document.addEventListener("keydown",e=>{
  if(e.defaultPrevented)return;
  if(isExpanded()){
    if(e.code==="Space"||e.key===" "){
      e.preventDefault();
      if(!e.repeat)$("stagePlay").click();
    }else if(e.key==="Escape"&&!e.repeat)$("fullscreen").click();
    return;
  }
  if((e.ctrlKey||e.metaKey)&&e.code==="KeyS"){e.preventDefault();save();return}
  if(e.target.matches("input, textarea, select, a, button:not(#play):not(#mark):not(#start):not(#rewind):not(#listen)")||e.ctrlKey||e.metaKey||e.altKey)return;
  if(e.code==="Space"){
    e.preventDefault();
    if(!e.repeat&&marks.length<parsed.units.length)mark();
    else if(!e.repeat&&track&&!busy)$("play").click();
  }
});
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=""}});
lamps();
load(silence(),{artist:"NUBO Studio",title:tr("Проверка звука"),editor:{text:sampleText(),mode:"line",marks:[400,3900,7400,10600]}},true)
  .catch(()=>blank());
