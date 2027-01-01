// One worker per local song. The two PCM streams have the same sample clock.
// Keep them as signed 16-bit stereo, not decoded 32-bit channel arrays.
"use strict";
const RATE=44100, MAX_FRAMES=RATE*600;
let original=null,instrumental=null;

function wavHeader(bytes){
  const h=new DataView(new ArrayBuffer(44));
  function tag(offset,str){for(let i=0;i<str.length;i++)h.setUint8(offset+i,str.charCodeAt(i))}
  tag(0,"RIFF");h.setUint32(4,bytes+36,true);tag(8,"WAVEfmt ");
  h.setUint32(16,16,true);h.setUint16(20,1,true);h.setUint16(22,2,true);
  h.setUint32(24,RATE,true);h.setUint32(28,RATE*4,true);
  h.setUint16(32,4,true);h.setUint16(34,16,true);
  tag(36,"data");h.setUint32(40,bytes,true);
  return h;
}

function wav(samples){
  return new Blob([wavHeader(samples.byteLength),samples],{type:"audio/wav"});
}

function pcm16(v){
  return Math.min(32767,Math.max(-32768,Math.round(v*32768)));
}

function init(left,right,frames){
  if(!Number.isInteger(frames)||frames<1||frames>MAX_FRAMES)throw Error("Для разделения нужна запись до 10 минут.");
  original=new Int16Array(frames*2);
  const n=Math.min(frames,left.length);
  for(let i=0;i<n;i++){
    original[2*i]=pcm16(left[i]);
    original[2*i+1]=pcm16(right[i]);
  }
  self.postMessage({type:"source",audio:wav(original)});
}

async function receive(blob,source){
  // Locate fmt/data instead of assuming that optional WAV tags are absent.
  // The editor reuses the prepared PCM source for transcription and mixing.
  if(!original&&source)original=new Int16Array(await source.slice(44).arrayBuffer());
  const bytes=await blob.arrayBuffer(),view=new DataView(bytes);
  const invalid=()=>{throw Error("Локальная обработка вернула некорректную WAV-дорожку.")};
  if(!original||bytes.byteLength<44||view.getUint32(0)!==0x52494646||
      view.getUint32(8)!==0x57415645)invalid();
  let pcm=false,start=-1,size=0;
  for(let p=12;p+8<=bytes.byteLength;){
    const tag=view.getUint32(p),n=view.getUint32(p+4,true),q=p+8;
    if(q+n>bytes.byteLength)invalid();
    if(tag===0x666d7420){
      if(n<16||view.getUint16(q,true)!==1||view.getUint16(q+2,true)!==2||
          view.getUint32(q+4,true)!==RATE||view.getUint16(q+12,true)!==4||
          view.getUint16(q+14,true)!==16)invalid();
      pcm=true;
    }
    if(tag===0x64617461){start=q;size=n;break}
    p=q+n+(n&1);
  }
  if(!pcm||start<0||!size||size%4)invalid();
  if(Math.abs(size-original.byteLength)>RATE*4*.1)throw Error("Длительности дорожек не совпадают. Попробуйте снова.");
  const samples=new Int16Array(bytes,start,size/2);
  if(size===original.byteLength)instrumental=samples;
  else{
    // Some encoders pad the tail of the last frame. Never stretch the audio.
    instrumental=new Int16Array(original.length);
    instrumental.set(samples.subarray(0,original.length));
  }
  self.postMessage({type:"ready",audio:size===original.byteLength?blob:wav(instrumental)});
}

function mix(value,id){
  if(!instrumental||!Number.isFinite(value)||value<0||value>1)throw Error("Не удалось свести дорожки.");
  const out=new Int16Array(original.length);
  for(let i=0;i<out.length;i++)out[i]=Math.round(original[i]+value*(instrumental[i]-original[i]));
  self.postMessage({type:"mix",id,audio:wav(out)});
}

self.onmessage=async ({data})=>{
  try{
    if(data.type==="init")init(data.left,data.right||data.left,data.frames);
    if(data.type==="receive")await receive(data.audio,data.source);
    if(data.type==="mix")mix(data.value,data.id);
  }catch(error){
    self.postMessage({type:"error",message:error.message||"Не удалось подготовить запись."});
  }
};
