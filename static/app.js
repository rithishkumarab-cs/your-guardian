"use strict";
const $=id=>document.getElementById(id);
const els={home:$("home"),analysis:$("analysis"),preview:$("preview"),canvas:$("canvas"),start:$("startBtn"),file:$("fileInput"),stage:$("stage"),message:$("stageMessage")};
let input=null, blobURL=null, info=null, meta=null, session=null, running=false, busy=false, ended=false,
    generation=0, timer=null, displayed=null, latest=null, review=null, events=[], audio=null, activeIDs=new Set(), toastTimer, sourceEndedEarly=false, outcomes=new Map(), contactMode=false, activeRisk=null, voiceBuffer={}, voiceLoad={}, voicePlaying=null, voiceState="";
const ctx=els.canvas.getContext("2d");
const fmt=(seconds,ms=false)=>{if(!Number.isFinite(seconds))return "--:--";const mins=Math.floor(seconds/60),s=(seconds%60);return String(mins).padStart(2,"0")+":"+(ms?s.toFixed(3).padStart(6,"0"):String(Math.floor(s)).padStart(2,"0"));};
const cap=s=>String(s||"").replace(/^./,c=>c.toUpperCase());
const introTimers=[];
const motionPreference=window.matchMedia("(prefers-reduced-motion: reduce)");
function hideIntro(){
    for(const t of introTimers)clearTimeout(t);
    $("intro").classList.add("dismissed");
    $("intro").setAttribute("aria-hidden","true");
    $("intro").inert=true;
    document.body.classList.remove("intro-active");
}
function introAt(ms,fn){introTimers.push(setTimeout(fn,ms));}
function beginIntro(){
    if(motionPreference.matches){hideIntro();return;}
    document.body.classList.add("intro-active");
    $("intro").classList.add("playing");
    introAt(1450,()=>{$("intro").classList.add("hazard-phase");$("introPhase").textContent="Potential conflict";$("introWarning").hidden=false;});
    introAt(3050,()=>{$("intro").classList.remove("hazard-phase");$("intro").classList.add("brake-phase");$("introWarning").hidden=true;$("introPhase").textContent="Braking response";$("introBrake").hidden=false;});
    introAt(4650,()=>{$("introBrake").hidden=true;$("intro").classList.add("reveal-brand");});
    introAt(6650,hideIntro);
}
$("skipIntro").addEventListener("click",hideIntro);
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("intro").classList.contains("dismissed"))hideIntro();});
let sceneryPaused=motionPreference.matches;
function setScenery(paused){
    sceneryPaused=paused;document.body.classList.toggle("scenery-paused",paused);
    const t=$("motionToggle");t.setAttribute("aria-pressed",String(paused));
    const label=paused?"Resume background motion":"Pause background motion";
    t.title=label;t.setAttribute("aria-label",label);
    t.querySelector(".motion-label").textContent=paused?"Motion off":"Scenery";
}
$("motionToggle").addEventListener("click",()=>setScenery(!sceneryPaused));
setScenery(sceneryPaused);
const introImage=document.querySelector(".intro-photo");
let introStarted=false;
function startIntroOnce(){if(!introStarted){introStarted=true;beginIntro();}}
if(introImage.complete)startIntroOnce();else{introImage.addEventListener("load",startIntroOnce,{once:true});introImage.addEventListener("error",startIntroOnce,{once:true});setTimeout(startIntroOnce,1500);}
function showToast(msg){ $("toast").textContent=msg;$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,4000); }
async function api(path,options={}){ const r=await fetch(path,options);let data;try{data=await r.json()}catch{throw Error("Server returned an unreadable response.")}if(!r.ok)throw Error(data.error||"Request failed.");return data; }
async function loadInfo(){try{info=await api("/api/info");$("modelHome").textContent=info.ready?"Model available · "+info.model.replace(".onnx",""):"Model missing · run setup_assets.py --model";$("modelLabel").textContent=info.model.replace(".onnx","");let missing=false;for(const s of info.samples){$(s.id+"Status").textContent=s.available?(s.id==="pedestrian"?"Staged fixed-camera footage":"Ready to analyze"):"Download required";if(!s.available)missing=true;}$("sampleHelp").hidden=!missing;els.start.disabled=!info.ready;}catch(e){$("modelHome").textContent="Local server unavailable";}}
function setPage(name){const home=name==="home";els.home.hidden=!home;els.analysis.hidden=home;$("navHome").classList.toggle("active",home);$("navAnalysis").classList.toggle("active",!home);window.scrollTo({top:0,behavior:"instant"});}
function pause(){running=false;clearTimeout(timer);if(session&&!ended){setBadge("Paused");$("togglePause").dataset.icon="play";$("togglePause").title="Resume analysis";$("togglePause").setAttribute("aria-label","Resume analysis");}}
function goHome(){pause();setPage("home");}
$("brandHome").addEventListener("click",e=>{e.preventDefault();goHome()});$("navHome").onclick=goHome;$("backHome").onclick=goHome;$("navAnalysis").onclick=()=>{if(input)setPage("analysis")};
$("changeVideo").onclick=()=>{goHome();els.file.click()};$("browse").onclick=()=>els.file.click();
els.file.onchange=()=>{if(els.file.files[0])selectFile(els.file.files[0]);els.file.value=""};
function showError(message,home=false){const el=$(home?"homeError":"analysisError");el.textContent=message;el.hidden=false;}
function clearErrors(){ $("homeError").hidden=true;$("analysisError").hidden=true; }
function setBadge(label,kind=""){const b=$("runBadge");b.className="run-badge "+kind;b.replaceChildren();b.append(document.createElement("i"),document.createTextNode(" "+label));}
function setLoading(on,caption="Loading video…"){els.message.hidden=!on;els.message.querySelector("strong").textContent=caption;}
function resetMetrics(){for(const id of ["tracksMetric","fpsMetric","latencyMetric"])$(id).textContent="—";$("alertsMetric").textContent="0";$("logCount").textContent="0";$("timingNote").textContent="Measured during analysis.";$("frameLabel").textContent="Awaiting analysis";$("sourceMeta").textContent="Source time · Fixed-camera prototype";$("progressFill").style.width="0%";$("timeLabel").textContent="00:00";$("duration").textContent="--:--";$("eventList").replaceChildren();$("logEmpty").hidden=false;$("exportBtn").disabled=true;$("detailNote").textContent="";$("capacityNote").textContent="";$("outcomePanel").hidden=true;renderRisk(null,false);}
function closeOld(){running=false;clearTimeout(timer);generation++;if(session){fetch("/api/session/"+session,{method:"DELETE"}).catch(()=>{});}session=null;meta=null;busy=false;ended=false;sourceEndedEarly=false;latest=null;displayed=null;review=null;activeIDs=new Set();events=[];outcomes=new Map();contactMode=false;activeRisk=null;voiceState="";stopVoice();resetMetrics();}
function prepareInput(source){closeOld();clearErrors();input=source;els.preview.pause();if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}if(source.file){blobURL=URL.createObjectURL(source.file);els.preview.src=blobURL;}else els.preview.src="/samples/"+source.sample;
    els.preview.hidden=false;els.canvas.hidden=true;els.preview.load();$("videoTime").hidden=true;$("reviewBadge").hidden=true;$("playerControls").hidden=true;$("navAnalysis").disabled=false;$("videoTitle").textContent=source.name;
    $("videoSubtitle").textContent="Preview the footage, then start AI analysis.";$("startBtn").disabled=info&&!info.ready;$("startBtn").textContent="Start AI analysis →";setBadge("Ready");setLoading(false);setPage("analysis");
}
function selectFile(file){if(file.size>500*1024*1024){showError("Choose a video under 500 MB.",true);return;}if(!file.size){showError("This video is empty.",true);return;}prepareInput({file,name:file.name});}
for(const b of document.querySelectorAll("[data-sample]"))b.onclick=()=>{let id=b.dataset.sample,s=info?.samples.find(x=>x.id===id);if(!s?.available){showToast("Sample not installed. Run python setup_assets.py --samples or upload video.");return;}prepareInput({sample:id,name:s.name});};
const drop=$("dropZone");for(const ev of ["dragenter","dragover"]){drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.add("dragover")});}for(const ev of ["dragleave","drop"])drop.addEventListener(ev,e=>{e.preventDefault();drop.classList.remove("dragover")});drop.addEventListener("drop",e=>{if(e.dataTransfer.files[0])selectFile(e.dataTransfer.files[0]);});
els.preview.addEventListener("loadedmetadata",()=>{if(input&&!session)$("videoSubtitle").textContent=fmt(els.preview.duration)+" · "+els.preview.videoWidth+" × "+els.preview.videoHeight+" · Ready for analysis";});
els.preview.addEventListener("error",()=>{if(input&&!session)showError("Browser preview is unavailable. The local decoder may still analyze this file; MP4 (H.264) is recommended.");});
const voiceKeys=["advisory-pedestrian","advisory-vehicle","critical-pedestrian","critical-vehicle"];
for(const key of voiceKeys)voiceLoad[key]=fetch("/static/voice-"+key+".wav").then(r=>{if(!r.ok)throw Error("Voice file missing");return r.arrayBuffer()}).catch(()=>null);
async function initAudio(){try{audio=audio||new(window.AudioContext||window.webkitAudioContext)();await audio.resume();for(const key of voiceKeys){if(!voiceBuffer[key]){const bytes=await voiceLoad[key];if(bytes)voiceBuffer[key]=await audio.decodeAudioData(bytes.slice(0));}}}catch{}}
function chime(){if(!audio||audio.state!=="running")return;try{const n=audio.createOscillator(),gain=audio.createGain();n.type="sine";n.frequency.setValueAtTime(660,audio.currentTime);n.frequency.setValueAtTime(510,audio.currentTime+.13);gain.gain.setValueAtTime(.001,audio.currentTime);gain.gain.exponentialRampToValueAtTime(.14,audio.currentTime+.025);gain.gain.exponentialRampToValueAtTime(.001,audio.currentTime+.35);n.connect(gain);gain.connect(audio.destination);n.start();n.stop(audio.currentTime+.37)}catch{}}
function stopVoice(){if(voicePlaying){try{voicePlaying.stop()}catch{}voicePlaying=null;}}
function speakWarning(record){
    const e=record.event;
    if(!$("soundToggle").checked){e.voice_status="muted";return;}
    if(voicePlaying){e.voice_status="voice_already_playing";voiceState="Local voice already playing; visual escalation recorded.";return;}
    const key=(e.level==="critical"?"critical":"advisory")+"-"+(e.labels.includes("person")?"pedestrian":"vehicle");
    e.voice_message=(e.level==="critical"?"Danger. ":"Caution. ")+(e.labels.includes("person")?"Pedestrian ahead.":"Vehicle conflict ahead.");
    if(audio?.state==="running"&&voiceBuffer[key]){
        try{const node=audio.createBufferSource();node.buffer=voiceBuffer[key];node.connect(audio.destination);voicePlaying=node;node.onended=()=>{if(voicePlaying===node)voicePlaying=null;};node.start();e.voice_status="local_audio_started";voiceState="Local voice played: "+e.voice_message;return;}catch{}
    }
    chime();e.voice_status="voice_unavailable_fallback";voiceState="Local voice unavailable; check audio output.";
}
$("soundToggle").addEventListener("change",()=>{if(!$("soundToggle").checked)stopVoice();});
els.start.onclick=async()=>{if(!input||busy)return;closeOld();let token=generation;busy=true;clearErrors();setLoading(true,"Initializing detector…");setBadge("Initializing");els.start.disabled=true;els.preview.pause();await initAudio();if(token!==generation)return;
    try{const newMeta=await api(input.file?"/api/upload":"/api/sample/"+input.sample,input.file?{method:"POST",headers:{"Content-Type":"application/octet-stream","X-Video-Name":encodeURIComponent(input.file.name)},body:input.file}:{method:"POST"});
      if(token!==generation){fetch("/api/session/"+newMeta.session,{method:"DELETE"}).catch(()=>{});return;}
      meta=newMeta;session=meta.session;els.preview.hidden=true;els.canvas.hidden=false;$("playerControls").hidden=false;$("videoTime").hidden=false;$("duration").textContent=fmt(meta.duration);$("videoSubtitle").textContent=meta.source_fps+" source FPS · "+meta.analysis_fps+" sampled frames/s · "+meta.model.replace(".onnx","");
      $("modelLabel").textContent=meta.model.replace(".onnx","")+" · "+meta.backend;$("sourceMeta").textContent="Sampled sequentially · "+meta.analysis_fps+" Hz";$("togglePause").dataset.icon="pause";$("togglePause").title="Pause analysis";$("togglePause").setAttribute("aria-label","Pause analysis");
      running=true;busy=false;ended=false;els.start.textContent="Analyzing…";setBadge("Analyzing","running");setLoading(false);pump(token);
    }catch(e){if(token===generation){running=false;busy=false;setLoading(false);setBadge("Error");els.start.disabled=false;els.start.textContent="Try again →";showError(e.message);}}
};
async function pump(token){if(token!==generation||!running||busy||!session)return;busy=true;const begin=performance.now();try{const result=await api("/api/session/"+session+"/frame",{method:"POST"});if(token!==generation)return;busy=false;
      if(result.done){ended=true;sourceEndedEarly=!!result.source_ended_early;running=false;setBadge(sourceEndedEarly?"Complete · short source":"Complete");$("togglePause").dataset.icon="replay";$("togglePause").title="Replay analysis";els.start.textContent="Run again →";els.start.disabled=false;if(!sourceEndedEarly)$("progressFill").style.width="100%";$("frameLabel").textContent=result.processed+" frames analyzed";$("videoSubtitle").textContent=(sourceEndedEarly?"Decoder ended before reported frame count":"Analysis complete")+" · "+result.processed+" frames processed · "+result.events_total+" alerts";if(!review){$("riskCard").classList.remove("watch","alert");$("riskDetails").hidden=true;$("statusEmblem").textContent="✓";$("riskTitle").textContent=sourceEndedEarly?"Available frames analyzed":"Analysis complete";$("riskDetail").textContent=result.events_total+" recorded alert"+(result.events_total===1?"":"s")+". Review the timeline.";}$("exportBtn").disabled=false;if(review)renderRisk(review.frame,false,review.event);return;}
      latest=result;
      for(const event of result.events){const record={event,frame:result};event.local_frame_request_ms=Math.round(performance.now()-begin);events.push(record);speakWarning(record);addEvent(record);}
      if(!review){displayed=result;await draw(result,token);if(token!==generation)return;renderRisk(result,running);setBadge(running?(result.alerts.some(a=>a.level==="critical")?"Critical":result.alerts.length?"Advisory":"Analyzing"):"Paused",running?(result.alerts.some(a=>a.level==="critical")?"alert":"running"):"");}
      if(!review)renderTelemetry(result,false);$("alertsMetric").textContent=String(result.events_total);$("logCount").textContent=String(result.events_total);
      if(running&&token===generation){const period=1000/meta.analysis_fps;timer=setTimeout(()=>pump(token),Math.max(0,period-(performance.now()-begin)));}
    }catch(e){if(token===generation){busy=false;running=false;setBadge("Error");showError(e.message);els.start.textContent="Run again →";els.start.disabled=false;}}
}
function renderTelemetry(result,recorded){$("tracksMetric").textContent=String(result.tracks.filter(t=>t.visible).length);$("fpsMetric").textContent=result.processing_fps.toFixed(1);$("latencyMetric").textContent=Math.round(result.latency_ms)+" ms";$("timingNote").textContent=(recorded?"Recorded frame · ":"")+"CNN: "+Math.round(result.infer_ms)+" ms · total includes decoding, tracking and encoding.";$("frameLabel").textContent=recorded?"Recorded frame F"+result.frame:result.processed+" frames analyzed";$("sourceMeta").textContent=result.timestamp_method+" · no metric calibration";const d=result.inference_detail||{};if(d.backend)$("modelLabel").textContent=meta.model.replace(".onnx","")+" · "+d.backend;$("detailNote").textContent=(d.backend||"")+(d.tiles_processed?" · "+d.tiles_processed+"/"+d.tiles_total+" detail tiles · "+d.detail_only_detections+" extra detections":" · Full-frame inference");if(d.backend_note)$("detailNote").title=d.backend_note;const capNote=$("capacityNote");capNote.classList.toggle("behind",!result.realtime_capacity);capNote.textContent=result.realtime_capacity?"Replay compute rate meets sampled video rate.":"Replay slower than source rate · compute lag "+result.compute_backlog_s.toFixed(2)+" s. Not live delivery.";}
function addEvent(record){const e=record.event;$("logEmpty").hidden=true;$("exportBtn").disabled=false;let b=document.createElement("button");b.type="button";b.className="event "+e.level;const dot=document.createElement("span");dot.className="event-mark";const desc=document.createElement("span");desc.className="event-info";let name=document.createElement("strong");name.textContent=(e.level==="critical"?"Critical":"Early advisory")+" "+String(e.episode_id).padStart(2,"0");let pair=document.createElement("small");pair.textContent=e.labels.map((l,i)=>cap(l)+" #"+e.ids[i]).join(" / ");desc.append(name,pair);const time=document.createElement("span");time.className="event-time";time.textContent=fmt(e.time,true);b.append(dot,desc,time);b.onclick=()=>reviewEvent(record,b);$("eventList").prepend(b);}
function reviewEvent(record,button){pause();if(contactMode)closeContactMode();review=record;displayed=record.frame;for(const b of document.querySelectorAll(".event"))b.classList.toggle("selected",b===button);$("reviewBadge").hidden=false;setBadge("Review");$("togglePause").dataset.icon="play";$("togglePause").title="Return to analysis";draw(displayed,generation);renderRisk(displayed,false,record.event);renderTelemetry(displayed,true);}
$("togglePause").onclick=()=>{if(ended&&!review){els.start.click();return;}if(review){if(contactMode)closeContactMode();review=null;$("reviewBadge").hidden=true;for(const b of document.querySelectorAll(".event"))b.classList.remove("selected");if(latest){displayed=latest;draw(latest,generation);renderRisk(latest,false);renderTelemetry(latest,false);}if(ended){setBadge("Complete");$("togglePause").dataset.icon="replay";return;}}
    if(running){pause();return;}if(session&&!ended){initAudio();running=true;setBadge("Analyzing","running");$("togglePause").dataset.icon="pause";$("togglePause").title="Pause analysis";$("togglePause").setAttribute("aria-label","Pause analysis");if(!busy)pump(generation);}
};
function renderRisk(result,isRunning,event=null){
    const card=$("riskCard"),c=event||(result?.alerts[0]||result?.candidates[0]||null);card.classList.remove("watch","alert");$("riskDetails").hidden=!c;activeRisk=c?{c,result}:null;
    $("outcomePanel").hidden=!(event&&ended);
    if(!result){$("riskTitle").textContent="Awaiting video";$("riskDetail").textContent="Start analysis to evaluate movement.";$("statusEmblem").textContent="◎";return;}
    if(!c){$("riskTitle").textContent=result.tracks.filter(t=>t.hits>=3).length<2?"Gathering movement history":"No conflict detected";$("riskDetail").textContent="Current observations only — not a safety guarantee.";$("statusEmblem").textContent="✓";return;}
    const critical=c.level==="critical",advisory=c.level==="advisory";
    card.classList.add(critical?"alert":"watch");$("statusEmblem").textContent=critical?"!":"◎";
    $("riskTitle").textContent=critical?(event?"Recorded critical warning":"Critical conflict ahead"):advisory?(event?"Recorded early advisory":"Early voice advisory"):"Evaluating potential conflict";
    $("riskDetail").textContent=c.memory?"Only short-term object memory; not a new warning.":critical?"Repeated forecasts agree.":advisory?"Credible projected overlap; precautionary warning.":"Waiting for sufficient observed evidence.";
    $("riskPair").textContent=c.labels.map((l,i)=>cap(l)+" #"+c.ids[i]).join("  ×  ");$("ttc").textContent=c.ttc.toFixed(2)+" s";$("riskFrame").textContent="F"+(event?event.frame:result.frame);$("riskTime").textContent=fmt(event?event.time:result.time,true);$("riskReason").textContent=c.reason;
    $("firstWarning").textContent=Number.isFinite(c.first_warning_time)?fmt(c.first_warning_time,true):"Not issued";
    $("predictedTime").textContent=fmt(c.predicted_conflict_time,true);
    const b=c.timing_budget||{estimated_after_processing_s:c.ttc-result.latency_ms/1000,assumed_reaction_s:2.5,after_reaction_s:c.ttc-result.latency_ms/1000-2.5};
    $("remainingTime").textContent=b.estimated_after_processing_s.toFixed(2)+" s";
    const people=c.labels.filter(l=>l==="person").length,vehicles=c.ids.length-people;
    $("riskUsers").textContent=people+" person"+(people===1?"":"s")+" · "+vehicles+" vehicle"+(vehicles===1?"":"s");
    $("budgetNote").classList.toggle("late",b.after_reaction_s<0);
    $("budgetNote").textContent=b.estimated_after_processing_s<=0?"Forecast is already shorter than this frame's processing delay.":b.after_reaction_s<0?"Less than assumed 2.5 s reaction time. Not an actionable stopping claim.":"Reaction window only. Braking feasibility needs calibrated speed/distance.";
    $("voiceStatus").textContent=event?(event.voice_status==="local_audio_started"?"Local dashboard voice started. No road-user delivery.":event.voice_status==="voice_already_playing"?"Voice already active; visual escalation recorded.":event.voice_status==="muted"?"Voice muted.":event.voice_status==="voice_unavailable_fallback"?"Voice unavailable; fallback cue.":"Visual evidence only."):(voiceState||"Voice warnings play locally.");
    updateScenario();
    if(event&&ended)renderOutcome(event);
}
function updateScenario(){
    if(!activeRisk)return;
    const speed=Number($("scenarioSpeed").value),dist=Number($("scenarioDist").value),delivery=Number($("scenarioDelivery").value);
    const out=$("scenarioResult");
    if(!$("scenarioSpeed").value||!$("scenarioDist").value||!$("scenarioDelivery").value||!Number.isFinite(speed)||speed<=0||speed>200||!Number.isFinite(dist)||dist<0||dist>2000||!Number.isFinite(delivery)||delivery<0||delivery>10000){out.textContent="Enter estimated speed, distance and delay. Actual metric motion is not calibrated.";return;}
    const v=speed/3.6,lat=activeRisk.result.latency_ms/1000,delay=delivery/1000,reaction=2.5,decel=3.4;
    const stopping=v*(lat+delay+reaction)+v*v/(2*decel);
    out.textContent=stopping.toFixed(1)+" m estimated stop distance · "+(dist>=stopping?"within assumed distance":"exceeds assumed distance")+" ("+dist.toFixed(1)+" m). Assumptions: 2.5 s reaction, 3.4 m/s² braking; not proof of prevention.";
}
for(const id of ["scenarioSpeed","scenarioDist","scenarioDelivery"])$(id).addEventListener("input",updateScenario);
function firstEpisodeEvent(e){return events.filter(r=>r.event.episode_id===e.episode_id).sort((a,b)=>a.event.time-b.event.time)[0]?.event||e;}
function renderOutcome(e){
    const first=firstEpisodeEvent(e);const evidence=outcomes.get(e.episode_id);const out=$("outcomeSummary");
    if(evidence?.kind==="contact"){const lead=evidence.time-first.time;const net=lead-first.latency_ms/1000;out.textContent="Manually marked contact "+fmt(evidence.time,true)+" · First warning "+fmt(first.time,true)+" · Source lead "+lead.toFixed(3)+" s · After first-frame compute "+net.toFixed(3)+" s. "+(lead<=0?"Warning was not before contact.":net<=0?"No remaining compute-adjusted lead.":"Delivery and reaction not included.");}
    else if(evidence?.kind==="no_contact")out.textContent="No collision observed by reviewer in available footage. Predicted conflict only; prevention not established.";
    else out.textContent="Inspect original footage and mark first observed contact (if any). The prediction engine has already finished.";
    $("outcomeActions").hidden=contactMode;$("contactControls").hidden=!contactMode;
}
function closeContactMode(){contactMode=false;els.preview.pause();els.preview.hidden=true;els.canvas.hidden=false;$("videoTime").hidden=false;$("reviewBadge").hidden=false;$("playerControls").hidden=false;$("contactControls").hidden=true;$("outcomeActions").hidden=false;setBadge("Review");}
$("markContact").onclick=()=>{
    if(!ended||!review)return;contactMode=true;els.preview.hidden=false;els.canvas.hidden=true;$("videoTime").hidden=true;$("playerControls").hidden=true;$("reviewBadge").hidden=true;els.preview.pause();
    try{els.preview.currentTime=Math.min(review.event.predicted_conflict_time||review.event.time,Number.isFinite(els.preview.duration)?els.preview.duration:review.event.time+review.event.ttc);}catch{}
    $("contactTime").textContent=fmt(els.preview.currentTime,true);setBadge("Source review");renderOutcome(review.event);
};
for(const event of ["timeupdate","seeked"])els.preview.addEventListener(event,()=>{if(contactMode)$("contactTime").textContent=fmt(els.preview.currentTime,true);});
function sourceStep(sign){if(!contactMode)return;els.preview.pause();els.preview.currentTime=Math.max(0,Math.min(els.preview.duration||Infinity,els.preview.currentTime+sign/(meta?.source_fps||25)));}
$("prevSourceFrame").onclick=()=>sourceStep(-1);$("nextSourceFrame").onclick=()=>sourceStep(1);
$("cancelContact").onclick=()=>{if(contactMode){closeContactMode();if(review){draw(review.frame,generation);renderRisk(review.frame,false,review.event);}}};
$("saveContact").onclick=()=>{if(!contactMode||!review||!ended)return;const t=els.preview.currentTime;if(!Number.isFinite(t))return;outcomes.set(review.event.episode_id,{kind:"contact",time:Math.round(t*1000)/1000,method:"manual original-footage review after analysis"});closeContactMode();draw(review.frame,generation);renderRisk(review.frame,false,review.event);};
$("markNoContact").onclick=()=>{if(!ended||!review)return;outcomes.set(review.event.episode_id,{kind:"no_contact",method:"manual reviewer observation; no claim of prevention"});renderOutcome(review.event);};
async function draw(result,token){if(!result)return;const img=new Image();img.src="data:image/jpeg;base64,"+result.image;try{await img.decode()}catch{return;}if(token!==generation||displayed!==result)return;
    els.canvas.width=img.naturalWidth;els.canvas.height=img.naturalHeight;ctx.drawImage(img,0,0);const sx=img.naturalWidth/result.width,sy=img.naturalHeight/result.height;
    ctx.save();ctx.scale(sx,sy);let thickness=Math.max(1.6,result.width/550),font=Math.max(12,result.width/84),active=new Set(result.alerts.filter(a=>a.level==="critical").flatMap(a=>a.ids)),watch=new Set(result.candidates.flatMap(a=>a.ids));ctx.lineWidth=thickness;ctx.lineCap="round";ctx.lineJoin="round";
    if($("trailsToggle").checked){for(const tr of result.tracks){if(tr.trail.length<2)continue;ctx.strokeStyle=active.has(tr.id)?"#ff6975":watch.has(tr.id)?"#f4bc63":"#66e7cb";ctx.globalAlpha=.52;ctx.beginPath();tr.trail.forEach((p,i)=>i?ctx.lineTo(...p):ctx.moveTo(...p));ctx.stroke();}ctx.globalAlpha=1;
      for(const c of result.candidates){const color=c.level==="critical"?"#ff6975":"#f4bc63";ctx.strokeStyle=color;ctx.fillStyle=color;ctx.lineWidth=thickness*1.5;ctx.setLineDash([thickness*4,thickness*3]);for(const path of c.paths){ctx.beginPath();ctx.moveTo(...path[0]);ctx.lineTo(...path[1]);ctx.stroke();}ctx.setLineDash([]);ctx.beginPath();ctx.ellipse(c.point[0],c.point[1],Math.max(8,c.radius[0]),Math.max(6,c.radius[1]),0,0,Math.PI*2);ctx.globalAlpha=.23;ctx.fill();ctx.globalAlpha=1;ctx.stroke();ctx.beginPath();ctx.arc(c.point[0],c.point[1],thickness*2,0,Math.PI*2);ctx.fill();}
      const primary=result.alerts[0]||result.candidates[0];if(primary){
        const text=(primary.level==="critical"?"CRITICAL":primary.level==="advisory"?"EARLY ADVISORY":"FORECAST")+" · "+primary.ttc.toFixed(2)+"s";
        ctx.font="600 "+font+"px Segoe UI,Arial,sans-serif";const tw=ctx.measureText(text).width+font*.7;
        const tx=Math.max(0,Math.min(result.width-tw,primary.point[0]-tw/2)),ty=Math.max(0,primary.point[1]-primary.radius[1]-font*1.65);
        ctx.fillStyle=primary.level==="critical"?"#ff6975":"#f4bc63";ctx.fillRect(tx,ty,tw,font*1.3);ctx.fillStyle="#081616";ctx.fillText(text,tx+font*.35,ty+font*.96);
      }
    }
    if($("boxesToggle").checked){
      ctx.font="600 "+font+"px Segoe UI,Arial,sans-serif";
      const priority=tr=>active.has(tr.id)?0:watch.has(tr.id)?1:tr.visible?2:3;
      const ordered=[...result.tracks].sort((a,b)=>priority(a)-priority(b));
      // Draw boxes first; reserve labels in risk-priority order so distant,
      // overlapping road users cannot obscure the selected warning pair.
      for(const tr of [...ordered].reverse()){
        const [x,y,x2,y2]=tr.box;ctx.strokeStyle=active.has(tr.id)?"#ff6975":watch.has(tr.id)?"#f4bc63":"#66e7cb";
        ctx.lineWidth=thickness*(active.has(tr.id)?1.65:1);
        ctx.setLineDash(tr.visible?[]:[thickness*4,thickness*3]);ctx.strokeRect(x,y,x2-x,y2-y);ctx.setLineDash([]);
      }
      const placed=[];const lh=font*1.28;
      for(const tr of ordered){
        const [x,y,x2,y2]=tr.box,p=priority(tr);if(!tr.visible&&p>=2)continue;
        const full=tr.label.toUpperCase()+" #"+tr.id+(tr.visible?"":" · MEMORY");
        const label=p>=2&&(x2-x)<font*2.1?"#"+tr.id:full;
        const tw=ctx.measureText(label).width+font*.55;
        const options=[[x,y-lh],[x,y2],[x2+thickness,y],[x-tw-thickness,y]];
        if(p<2)options.push([x,y]);
        let loc=null;for(const [u,v] of options){const a=Math.max(0,Math.min(result.width-tw,u)),b=Math.max(0,Math.min(result.height-lh,v));if(!placed.some(r=>a<r[0]+r[2]+2&&a+tw+2>r[0]&&b<r[1]+r[3]+2&&b+lh+2>r[1])){loc=[a,b];break;}}
        if(!loc)continue;placed.push([...loc,tw,lh]);
        ctx.fillStyle=p===0?"#ff6975":p===1?"#f4bc63":"#66e7cb";ctx.fillRect(loc[0],loc[1],tw,lh);
        ctx.fillStyle="#081616";ctx.fillText(label,loc[0]+font*.25,loc[1]+font*.94);
      }
    }
    ctx.restore();$("videoTime").textContent=fmt(result.time,true)+" · F"+result.frame;$("timeLabel").textContent=fmt(result.time);$("progressFill").style.width=(meta?.duration?Math.min(100,result.time/meta.duration*100):0)+"%";
}
for(const id of ["boxesToggle","trailsToggle"])$(id).addEventListener("change",()=>{if(displayed)draw(displayed,generation)});
$("fullScreen").onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else els.stage.requestFullscreen?.().catch(()=>showToast("Full screen unavailable."))};
$("exportBtn").onclick=()=>{const data={product:"Your Guardian",model:meta?.model,source:meta?.name,source_fps:meta?.source_fps,analysis_fps:meta?.analysis_fps,completed:ended,source_ended_early:sourceEndedEarly,frames_processed:latest?.processed||0,warning_count:events.length,episodes:new Set(events.map(r=>r.event.episode_id)).size,method:"Causal YOLOX detection, multi-object association, image-plane constant velocity conflict estimates",limitations:"Not calibrated physical TTC; collision or prevention not established. Alert timestamps are source-video timestamps; decoder or FPS fallback.",alerts:events.map(({event,frame})=>{const observed=outcomes.get(event.episode_id)||null,first=firstEpisodeEvent(event);return {...event,timestamp_method:frame.timestamp_method,tracks:frame.tracks.filter(t=>event.ids.includes(t.id)),observed_outcome:observed,source_lead_s:observed?.kind==="contact"?Number((observed.time-first.time).toFixed(3)):null,compute_adjusted_lead_s:observed?.kind==="contact"?Number((observed.time-first.time-first.latency_ms/1000).toFixed(3)):null};})};const a=document.createElement("a");const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));a.href=url;a.download="your-guardian-evidence.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);};
window.addEventListener("beforeunload",()=>{if(session)fetch("/api/session/"+session,{method:"DELETE",keepalive:true}).catch(()=>{})});
loadInfo();
