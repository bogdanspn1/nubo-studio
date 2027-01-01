/* A stereo centre attenuator. Keep the low end and side channels intact.
   L' = L - mid + filtered(mid), R' = R - mid + filtered(mid).
   At zero the two mid paths are bypassed completely. */
export function vocalFilter(ac, input, output) {
  const splitter=ac.createChannelSplitter(2);
  const stereo=ac.createGain();
  stereo.channelCount=2;
  stereo.channelCountMode="explicit";
  stereo.channelInterpretation="speakers";
  input.connect(stereo);
  stereo.connect(output);
  stereo.connect(splitter);
  const mid=ac.createGain();
  mid.channelCount=1;mid.channelCountMode="explicit";mid.gain.value=.5;
  splitter.connect(mid,0);splitter.connect(mid,1);
  const voice=ac.createBiquadFilter();
  voice.type="highshelf";voice.frequency.value=160;voice.gain.value=-20;
  const inverse=ac.createGain(), mix=ac.createGain();
  inverse.gain.value=-1;mix.gain.value=0;
  mid.connect(inverse);inverse.connect(mix);
  mid.connect(voice);voice.connect(mix);
  mix.connect(output);
  return {
    set(value) {
      const amount=Math.max(0,Math.min(1,Number(value)||0));
      mix.gain.setTargetAtTime(amount,ac.currentTime,.012);
    }
  };
}

export function vocalControl(element, unavailable=()=>{}) {
  let ac=null,filter=null,requested=0,failed=false,disposed=false;
  function fail(){if(!failed){failed=true;unavailable()}}
  function unlock(){
    if(disposed||failed)return;
    try{
      if(requested&&!filter){
        const Context=window.AudioContext||window.webkitAudioContext;
        ac=new Context();
        const start=ac.createGain();
        filter=vocalFilter(ac,start,ac.destination);
        ac.createMediaElementSource(element).connect(start);
        filter.set(requested);
      }
      if(ac&&ac.state!=="running")ac.resume().catch(fail);
    }catch{fail()}
  }
  element.addEventListener("playing",unlock);
  return {
    unlock,
    set(value){
      requested=Math.max(0,Math.min(1,Number(value)||0));
      if(filter)filter.set(requested);
      else if(requested&&!element.paused)unlock();
    },
    dispose(){
      disposed=true;
      element.removeEventListener("playing",unlock);
      if(ac&&ac.state!=="closed")ac.close().catch(()=>{});
    }
  };
}
