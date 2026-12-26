"use strict";
const $=id=>document.getElementById(id);
const els={home:$("home"),analysis:$("analysis"),preview:$("preview"),canvas:$("canvas"),start:$("startBtn"),file:$("fileInput"),stage:$("stage"),message:$("stageMessage")};
let input=null, blobURL=null, info=null, meta=null, session=null, running=false, busy=false, ended=false,
    generation=0, timer=null, displayed=null, latest=null, review=null, events=[], audio=null, toastTimer, sourceEndedEarly=false, outcomes=new Map(), contactMode=false, voiceBuffer={}, voiceLoad={}, voicePlaying=null, voiceState="";
const ctx=els.canvas.getContext("2d");
let routeWatchdog=null,routingLog=[],routingUnrouted=[],lastRouting=null,finalSummary=null;
// The analysis/request loop never queues more than one request. The
// optimized preview has at most one decoding batch and one latest pending
// frame; the warning timeline retains every event even if painting lags.
let previewRevision=0,previewBusy=false,previewPending=null;
function invalidatePreview(){previewRevision++;previewPending=null;}
function queuePreview(result,token){
    previewPending={result,token,revision:previewRevision};
    if(!previewBusy)void flushPreview();
}
async function decodePreview(encoded){
    const image=new Image();image.src="data:image/jpeg;base64,"+encoded;
    await image.decode();return image;
}
async function flushPreview(){
    if(previewBusy)return;previewBusy=true;
    try{
        while(previewPending){
            const {result,token,revision}=previewPending;previewPending=null;
            const current=()=>token===generation&&revision===previewRevision&&!review&&!contactMode;
            if(!current())continue;
            try{
                const decoded=await Promise.allSettled([decodePreview(result.image),...(result.cooperative?["A","B"].map(k=>decodePreview(result.cooperative.views[k].image)):[])]);
                if(!current()||decoded.some(d=>d.status!=="fulfilled"))continue;
                const images=decoded.map(d=>d.value);
                // All three canvases are from the same sampled frame.
                // A newer analysed frame may have arrived during decoding.
                await draw(result,token,images[0],current);
                if(result.cooperative&&current()){
                    await drawVirtualView(result,"A",token,images[1],current);
                    await drawVirtualView(result,"B",token,images[2],current);
                }
            }catch{/* A failed image decode must not block warning processing. */}
        }
    }finally{previewBusy=false;}
}
const fmt=(seconds,ms=false)=>{if(!Number.isFinite(seconds))return "--:--";const mins=Math.floor(seconds/60),s=(seconds%60);return String(mins).padStart(2,"0")+":"+(ms?s.toFixed(3).padStart(6,"0"):String(Math.floor(s)).padStart(2,"0"));};
const cap=s=>String(s||"").replace(/^./,c=>c.toUpperCase());
// A short, explicitly illustrative sequence, independent of the detector.
const introTimers=[];
let previousFocus=null;
function hideIntro(){
    for(const t of introTimers)clearTimeout(t);
    $("intro").hidden=true;$("intro").classList.remove("playing");
    document.body.classList.remove("intro-active");
    document.querySelector("header").inert=false;document.querySelector("main").inert=false;
    if(previousFocus&&previousFocus!==document.body)previousFocus.focus();else $("browse").focus({preventScroll:true});
}
function beginIntro(){
    if(input||els.home.hidden||window.matchMedia("(prefers-reduced-motion: reduce)").matches)return;
    try{if(sessionStorage.getItem("guardian-bend-seen"))return;sessionStorage.setItem("guardian-bend-seen","1");}catch{}
    previousFocus=document.activeElement;
    document.querySelector("header").inert=true;document.querySelector("main").inert=true;
    $("intro").hidden=false;document.body.classList.add("intro-active");$("intro").classList.add("playing");$("skipIntro").focus({preventScroll:true});
    introTimers.push(setTimeout(hideIntro,5400));
}
$("skipIntro").onclick=hideIntro;
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("intro").hidden)hideIntro();if(e.key==="Tab"&&!$("intro").hidden){e.preventDefault();$("skipIntro").focus();}});
const introPhoto=new Image();introPhoto.src="/static/guardian-drive.webp";
introPhoto.decode().then(beginIntro).catch(()=>{});
function showToast(msg){ $("toast").textContent=msg;$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,4000); }
async function api(path,options={}){ const r=await fetch(path,options);let data;try{data=await r.json()}catch{throw Error("Server returned an unreadable response.")}if(!r.ok)throw Error(data.error||"Request failed.");return data; }
async function loadInfo(){try{info=await api("/api/info");$("modelHome").textContent=info.ready?"Ready for analysis":"Detector setup required · run setup_assets.py --model";let missing=false;for(const s of info.samples){$(s.id+"Status").textContent=s.available?(s.id==="pedestrian"?"Staged fixed-camera footage":"Ready to analyze"):"Download required";if(!s.available)missing=true;}$("sampleHelp").hidden=!missing;els.start.disabled=!info.ready;}catch(e){$("modelHome").textContent="Local server unavailable";}}
function setPage(name){const home=name==="home";els.home.hidden=!home;els.analysis.hidden=home;$("navHome").classList.toggle("active",home);$("navAnalysis").classList.toggle("active",!home);window.scrollTo({top:0,behavior:"instant"});}
function pause(){if(ended)renderTerminalRoadside();else clearCoopOutputs("Paused — no live output");running=false;stopVoice();clearTimeout(timer);if(session&&!ended){setBadge("Paused");$("togglePause").dataset.icon="play";$("togglePause").title="Resume analysis";$("togglePause").setAttribute("aria-label","Resume analysis");}}
function goHome(){pause();setPage("home");}
$("brandHome").addEventListener("click",e=>{e.preventDefault();goHome()});$("navHome").onclick=goHome;$("backHome").onclick=goHome;$("navAnalysis").onclick=()=>{if(input)setPage("analysis")};
$("changeVideo").onclick=()=>{goHome();els.file.click()};$("browse").onclick=()=>els.file.click();
els.file.onchange=()=>{if(els.file.files[0])selectFile(els.file.files[0]);els.file.value=""};
function showError(message,home=false){const el=$(home?"homeError":"analysisError");el.textContent=message;el.hidden=false;}
function clearErrors(){ $("homeError").hidden=true;$("analysisError").hidden=true; }
function setBadge(label,kind=""){const b=$("runBadge");b.className="run-badge "+kind;b.replaceChildren();b.append(document.createElement("i"),document.createTextNode(" "+label));}
function setLoading(on,caption="Loading video…"){els.message.hidden=!on;els.message.querySelector("strong").textContent=caption;}
function resetCoop(){
    $("coopPanel").hidden=true;$("roadsidePanel").hidden=true;
    for(const key of ["A","B"]){
        const c=$("view"+key);c.width=480;c.height=270;
        $("view"+key+"Stats").textContent="Awaiting frames";
    }
    for(const key of ["A","B","Fused"]){$("first"+key).textContent="—";$("count"+key).textContent="0 warnings";}
    $("crossEvidence").textContent="First warnings by view · video time.";
    clearCoopOutputs("No routed warning");
}
function clearCoopOutputs(message){
    clearTimeout(routeWatchdog);routeWatchdog=null;
    for(const key of ["A","B"]){const el=$("output"+key);el.classList.remove("advisory","critical");el.querySelector("strong").textContent=message;$("output"+key+"Reason").textContent="";}
    $("roadsideSummary").textContent="No live virtual output.";
    $("unroutedSummary").hidden=true;
}
const routeControlIds=["routeAxis","routeSplit","headingA","headingB","audienceA","audienceB","enabledA","enabledB"];
function routeQuery(){
    return {route_axis:$("routeAxis").value,route_split:String(Number($("routeSplit").value)/100),
            heading_a:$("headingA").value,heading_b:$("headingB").value,
            audience_a:$("audienceA").value,audience_b:$("audienceB").value,
            enabled_a:String($("enabledA").checked),enabled_b:String($("enabledB").checked)};
}
function previewPartition(){
    const overlay=$("previewPartition"),v=els.preview,stage=els.stage;
    const mapping=$("deviceMapping").open;
    const show=(mapping||$("analysisMode").value==="cooperative")&&!session&&!v.hidden&&v.videoWidth>0&&stage.clientWidth>0;
    overlay.hidden=!show;if(!show)return;
    const r=Math.min(v.clientWidth/v.videoWidth,v.clientHeight/v.videoHeight),w=v.videoWidth*r,h=v.videoHeight*r;
    Object.assign(overlay.style,{width:w+"px",height:h+"px",left:(stage.clientWidth-w)/2+"px",top:(stage.clientHeight-h)/2+"px"});
    const horizontal=$(mapping?"routeAxis":"splitAxis").value==="horizontal",pos=$(mapping?"routeSplit":"splitPosition").value+"%";
    overlay.querySelector(".split-a").textContent=mapping?"Display A approach":"A";overlay.querySelector(".split-b").textContent=mapping?"Display B approach":"B";
    overlay.classList.toggle("horizontal",horizontal);
    const line=$("previewSplitLine");line.style.left=horizontal?"0":pos;line.style.top=horizontal?pos:"0";
}
function configureMode(){
    const enabled=$("analysisMode").value==="cooperative";
    $("splitControls").hidden=!enabled;
    $("splitValue").textContent=$("splitPosition").value+"%";$("routeSplitValue").textContent=$("routeSplit").value+"%";previewPartition();
}
function lockConfig(locked){for(const id of ["analysisMode","splitAxis","splitPosition",...routeControlIds])$(id).disabled=locked;}
$("analysisMode").onchange=configureMode;
$("splitPosition").oninput=configureMode;$("splitAxis").onchange=configureMode;
$("routeSplit").oninput=configureMode;$("routeAxis").onchange=configureMode;$("deviceMapping").addEventListener("toggle",previewPartition);
els.preview.addEventListener("loadedmetadata",previewPartition);window.addEventListener("resize",previewPartition);
configureMode();
function resetMetrics(){resetCoop();resetMetricLabels();$("runSummaryPanel").hidden=true;lockConfig(false);$("sourceHeading").textContent="Source footage";$("previewPartition").hidden=true;for(const id of ["tracksMetric","fpsMetric","latencyMetric"])$(id).textContent="—";$("alertsMetric").textContent="0";$("logCount").textContent="0";$("frameLabel").textContent="Awaiting analysis";$("sourceMeta").textContent="Fixed-camera replay";$("progressFill").style.width="0%";$("timeLabel").textContent="00:00";$("duration").textContent="--:--";$("eventList").replaceChildren();$("logEmpty").hidden=false;$("logEmpty").querySelector("p").textContent="Warnings appear when projected paths conflict.";$("exportBtn").disabled=true;$("capacityNote").textContent="";$("outcomePanel").hidden=true;renderRisk(null,false);}
function closeOld(){closeFindings();invalidatePreview();running=false;clearTimeout(timer);generation++;if(session){fetch("/api/session/"+session,{method:"DELETE"}).catch(()=>{});}session=null;meta=null;busy=false;ended=false;sourceEndedEarly=false;latest=null;displayed=null;review=null;events=[];routingLog=[];routingUnrouted=[];lastRouting=null;finalSummary=null;outcomes=new Map();contactMode=false;voiceState="";stopVoice();resetMetrics();}
function prepareInput(source){closeOld();clearErrors();input=source;els.preview.pause();if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}if(source.file){blobURL=URL.createObjectURL(source.file);els.preview.src=blobURL;}else els.preview.src="/samples/"+source.sample;
    els.preview.hidden=false;els.canvas.hidden=true;els.preview.load();$("videoTime").hidden=true;$("reviewBadge").hidden=true;$("playerControls").hidden=true;$("navAnalysis").disabled=false;$("videoTitle").textContent=source.name;
    $("videoSubtitle").textContent="Choose a mode and start analysis.";$("startBtn").disabled=info&&!info.ready;$("startBtn").textContent="Start analysis →";setBadge("Ready");setLoading(false);setPage("analysis");previewPartition();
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
els.start.onclick=async()=>{if(!input||busy)return;closeOld();let token=generation;busy=true;lockConfig(true);clearErrors();setLoading(true,"Initializing detector…");setBadge("Initializing");els.start.disabled=true;els.preview.pause();await initAudio();if(token!==generation)return;
    try{const query=new URLSearchParams({mode:$("analysisMode").value,axis:$("splitAxis").value,split:String(Number($("splitPosition").value)/100),...routeQuery()});
      const newMeta=await api((input.file?"/api/upload":"/api/sample/"+input.sample)+"?"+query,input.file?{method:"POST",headers:{"Content-Type":"application/octet-stream","X-Video-Name":encodeURIComponent(input.file.name)},body:input.file}:{method:"POST"});
      if(token!==generation){fetch("/api/session/"+newMeta.session,{method:"DELETE"}).catch(()=>{});return;}
      meta=newMeta;session=meta.session;$("coopPanel").hidden=meta.mode!=="cooperative";$("roadsidePanel").hidden=false;$("previewPartition").hidden=true;$("sourceHeading").textContent=meta.mode==="cooperative"?"Fused scene · visualization":"Source footage";els.preview.hidden=true;els.canvas.hidden=false;$("playerControls").hidden=false;$("videoTime").hidden=false;$("duration").textContent=fmt(meta.duration);$("videoSubtitle").textContent=meta.source_fps+" source FPS · "+meta.analysis_fps+" sampled frames/s";
      $("sourceMeta").textContent="Sampled sequentially · "+meta.analysis_fps+" Hz";$("togglePause").dataset.icon="pause";$("togglePause").title="Pause analysis";$("togglePause").setAttribute("aria-label","Pause analysis");
      running=true;busy=false;ended=false;els.start.textContent="Analyzing…";setBadge("Analyzing","running");setLoading(false);pump(token);
    }catch(e){if(token===generation){running=false;busy=false;setLoading(false);setBadge("Error");lockConfig(false);clearCoopOutputs("Unavailable");els.start.disabled=false;els.start.textContent="Try again →";showError(e.message);}}
};
async function pump(token){if(token!==generation||!running||busy||!session)return;busy=true;const begin=performance.now();try{const result=await api("/api/session/"+session+"/frame",{method:"POST"});if(token!==generation)return;busy=false;
      if(result.done){
        recordRouting(result);finalSummary=result.run_summary;ended=true;sourceEndedEarly=!!result.source_ended_early;running=false;
        finishRun(finalSummary);
        if(review)renderRisk(review.frame,false,review.event);else renderCompletion(finalSummary);
        return;
      }
      result.local_received_perf_ms=performance.now();recordRouting(result);latest=result;
      for(const event of result.events){const record={event,frame:result};event.local_frame_request_ms=Math.round(performance.now()-begin);events.push(record);if(running)speakWarning(record);else event.voice_status="paused";addEvent(record);}
      if(!review){displayed=result;
        if(meta.pipeline==="legacy"){await draw(result,token);if(token!==generation)return;}
        if(!review){renderRisk(result,running);setBadge(running?(result.alerts.some(a=>a.level==="critical")?"Critical":result.alerts.length?"Advisory":"Analyzing"):"Paused",running?(result.alerts.some(a=>a.level==="critical")?"alert":"running"):"");}}
      $("exportBtn").disabled=false;
      if(!review){renderTelemetry(result,false);if(meta.pipeline!=="legacy")queuePreview(result,token);$("alertsMetric").textContent=String(result.events_total);}$("logCount").textContent=String(result.events_total);
      if(running&&token===generation){const period=1000/meta.analysis_fps;timer=setTimeout(()=>pump(token),Math.max(0,period-(performance.now()-begin)));}
    }catch(e){if(token===generation){busy=false;running=false;lockConfig(false);clearCoopOutputs("Unavailable");setBadge("Error");showError(e.message);els.start.textContent="Run again →";els.start.disabled=false;
        if(latest?.run_summary){finalSummary={...latest.run_summary,status:"error"};ended=true;finishRun(finalSummary);if(!review)renderCompletion(finalSummary);else renderRisk(review.frame,false,review.event);}
      }}
}
async function drawVirtualView(result,key,token,decoded=null,current=null){
    const view=result.cooperative.views[key],canvas=$("view"+key);
    let image=decoded;
    if(!image){try{image=await decodePreview(view.image)}catch{return;}}
    if(current?!current():token!==generation||displayed!==result)return;
    $("view"+key+"Stats").textContent=view.detections+" detections · "+view.visible_tracks+" visible tracks · "+view.active_alerts+" active warnings";
    canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
    const c=canvas.getContext("2d"),sx=canvas.width/result.width,sy=canvas.height/result.height;
    c.drawImage(image,0,0);c.lineWidth=1.5;c.font="bold 11px Segoe UI,Arial";
    c.strokeStyle=key==="A"?"#66e7cb":"#85b9ff";c.fillStyle=c.strokeStyle;
    for(const tr of view.tracks){const [x,y,x2,y2]=tr.box;c.strokeRect(x*sx,y*sy,(x2-x)*sx,(y2-y)*sy);c.fillText(tr.label+" #"+tr.id,Math.max(1,x*sx),Math.max(12,y*sy-3));}
}
function renderCoop(result,recorded){
    const coop=result.cooperative;
    $("coopPanel").hidden=!coop;
    if(!coop)return;
    for(const key of ["A","B"]){
        if(recorded||meta?.pipeline==="legacy")drawVirtualView(result,key,generation);
    }
    for(const [key,suffix] of [["A","A"],["B","B"],["fused","Fused"]]){
        const v=coop.views[key];$("first"+suffix).textContent=Number.isFinite(v.first_warning)?fmt(v.first_warning,true):"None yet";
        $("count"+suffix).textContent=v.events_total+" warning event"+(v.events_total===1?"":"s");
    }
    $("crossEvidence").textContent=coop.cross_view_events+" cross-view warning"+(coop.cross_view_events===1?"":"s")+" · "+coop.cross_view_episodes+" episode"+(coop.cross_view_episodes===1?"":"s")+" · First: "+(Number.isFinite(coop.first_cross_view_warning)?fmt(coop.first_cross_view_warning,true):"—")+". First alerts by view, not matched-pair lead.";
}
function recordRouting(result){
    const side=result.roadside;if(!side)return;
    lastRouting=side;
    routingLog.push(...side.changes);
    if(side.unrouted.length)routingUnrouted.push({source_time:result.time,entries:side.unrouted});
}
const routeReasonText={device_disabled:"Configured unavailable",insufficient_current_observations:"Insufficient current observations",no_routed_warning:"No routed conflict",routed_conflict:"Observed conflict",replay_ended:"Replay ended",source_ended_early:"Source ended early",session_closed:"Session closed",audience_mismatch:"Audience mismatch",heading_mismatch:"Heading mismatch",anchor_outside_view:"Outside view",motion_unavailable:"Motion unavailable",not_approaching_conflict:"Not approaching predicted conflict",vehicle_direction_unreliable:"Unreliable vehicle direction",missing_current_peer:"Missing current peer"};
function routeStatsText(side){return ["A","B"].map(k=>"Display "+k+": "+side.stats[k].activations+" activation"+(side.stats[k].activations===1?"":"s")).join(" · ");}
function renderRoadside(result,recorded){
    const side=result?.roadside;
    $("roadsidePanel").hidden=!side;
    if(!side)return;
    clearTimeout(routeWatchdog);routeWatchdog=null;
    if(!recorded&&!running){if(ended)renderTerminalRoadside();else clearCoopOutputs("Paused — no live output");return;}
    const cfg=side.configuration,ttl=cfg.ttl_ms,age=performance.now()-(result.local_received_perf_ms??performance.now());
    if(!recorded&&age>=ttl){clearCoopOutputs("Unavailable — update expired");return;}
    for(const key of ["A","B"]){
        const el=$("output"+key),out=side.outputs[key],cmd=out.command,dev=cfg.devices[key];
        const region=cfg.axis==="vertical"?(key==="A"?"Left":"Right"):(key==="A"?"Top":"Bottom");
        $("output"+key+"Label").textContent="Display "+key+" · "+region+" approach";
        el.classList.remove("advisory","critical");
        const valid=out.state==="active"&&cmd.expires_source_s>result.time;
        if(valid){el.classList.add(cmd.level);el.querySelector("strong").textContent=(recorded?"Recorded: ":"")+cmd.message;}
        else el.querySelector("strong").textContent=(recorded?"Recorded: ":"")+(out.state==="unavailable"?"Unavailable":"No routed warning");
        $("output"+key+"Reason").textContent=valid?out.targets.map(a=>cap(a.label)+" #"+a.track_id+" → "+a.heading).join(" · ")+" · "+cap(cmd.level):routeReasonText[out.reason]||out.reason;
        el.title="Configured audience: "+dev.audience+"; heading: "+dev.heading;
    }
    $("roadsideSummary").textContent=(recorded?"Historical snapshot — not active. ":"Simulated command refresh · ")+fmt(result.time,true)+" · "+routeStatsText(side)+" · "+(ttl/1000).toFixed(1)+" s expiry.";
    $("unroutedSummary").hidden=!side.unrouted.length;
    $("unroutedSummary").textContent=side.unrouted.length?"Unrouted observations: "+side.unrouted.map(a=>(a.track_id?"#"+a.track_id+" · ":"")+" "+(routeReasonText[a.reason]||a.reason)).join("; "):"";
    if(!recorded){const token=generation;routeWatchdog=setTimeout(()=>{if(token===generation&&running&&!review)clearCoopOutputs("Unavailable — update expired");},Math.max(0,ttl-age));}
}
function resetMetricLabels(){$("tracksMetricLabel").textContent="Active tracks";$("latencyMetricLabel").textContent="Frame latency";$("alertsMetricLabel").textContent="Warnings";}
function renderTelemetry(result,recorded){
    resetMetricLabels();renderCoop(result,recorded);renderRoadside(result,recorded);
    $("tracksMetric").textContent=String(result.tracks.filter(t=>t.visible).length);
    $("fpsMetric").textContent=result.processing_fps.toFixed(1);
    $("latencyMetric").textContent=Math.round(result.latency_ms)+" ms";
    $("alertsMetric").textContent=String(result.events_total);
    $("frameLabel").textContent=recorded?"Recorded frame F"+result.frame:result.processed+" frames analyzed";
    $("sourceMeta").textContent="Fixed-camera replay · image-plane estimates";
    const note=$("capacityNote");note.classList.toggle("behind",!result.realtime_capacity);
    note.textContent=result.realtime_capacity?"Keeping pace with sampled footage.":"Replay delay: "+result.compute_backlog_s.toFixed(2)+" s behind source.";
}
function addEvent(record){const e=record.event;$("logEmpty").hidden=true;$("exportBtn").disabled=false;let b=document.createElement("button");b.type="button";b.className="event "+e.level;const dot=document.createElement("span");dot.className="event-mark";const desc=document.createElement("span");desc.className="event-info";let name=document.createElement("strong");name.textContent=(e.level==="critical"?"Critical":"Early advisory")+" "+String(e.episode_id).padStart(2,"0");let pair=document.createElement("small");pair.textContent=e.labels.map((l,i)=>cap(l)+" #"+e.ids[i]).join(" / ")+(e.cross_view?" · A + B":"");desc.append(name,pair);const time=document.createElement("span");time.className="event-time";time.textContent=fmt(e.time,true);b.append(dot,desc,time);b.onclick=()=>reviewEvent(record,b);record.button=b;$("eventList").append(b);}
function reviewEvent(record,button){invalidatePreview();pause();if(contactMode)closeContactMode();review=record;displayed=record.frame;for(const b of document.querySelectorAll(".event"))b.classList.toggle("selected",b===button);$("reviewBadge").hidden=false;setBadge("Review");$("togglePause").dataset.icon="play";$("togglePause").title=ended?"Return to results":"Return to analysis";draw(displayed,generation);renderRisk(displayed,false,record.event);renderTelemetry(displayed,true);}
function returnFromReview(){
    if(!review)return;
    invalidatePreview();if(contactMode)closeContactMode();review=null;$("reviewBadge").hidden=true;
    for(const b of document.querySelectorAll(".event"))b.classList.remove("selected");
    if(latest){displayed=latest;if(meta.pipeline==="legacy")draw(latest,generation);else queuePreview(latest,generation);renderTelemetry(latest,false);}
    if(ended&&finalSummary){renderCompletion(finalSummary);setBadge(summaryBadge(finalSummary));$("togglePause").dataset.icon="replay";$("togglePause").title="Replay analysis";}
    else{renderRisk(latest,false);setBadge("Paused");$("togglePause").dataset.icon="play";$("togglePause").title="Resume analysis";}
}
$("returnSummary").onclick=returnFromReview;
$("reviewFirst").onclick=()=>{const first=events[0];if(first?.button)reviewEvent(first,first.button);};
$("togglePause").onclick=()=>{
    if(review){returnFromReview();return;}
    if(ended){els.start.click();return;}
    if(running){pause();return;}
    if(session){initAudio();running=true;setBadge("Analyzing","running");$("togglePause").dataset.icon="pause";$("togglePause").title="Pause analysis";$("togglePause").setAttribute("aria-label","Pause analysis");if(!busy)pump(generation);}
};
function summaryBadge(s){return s.status==="completed"?"Complete":s.status==="source_ended_early"?"Short source":s.status==="no_frames"?"No frames":"Stopped";}
function renderTerminalRoadside(){
    const stopped=finalSummary?.status==="error";
    clearCoopOutputs(stopped?"Unavailable — analysis stopped":"Unavailable — replay ended");
    if(lastRouting)$("roadsideSummary").textContent=(stopped?"Analysis stopped":"Replay ended")+" · "+routeStatsText(lastRouting)+" · historical only.";
}
function finishRun(s){
    lockConfig(false);renderTerminalRoadside();setBadge(summaryBadge(s));
    $("togglePause").dataset.icon="replay";$("togglePause").title="Replay analysis";
    els.start.textContent="Run again →";els.start.disabled=false;
    if(s.status==="completed")$("progressFill").style.width="100%";
    $("frameLabel").textContent=s.frames_analyzed+" frames analyzed";
    $("videoSubtitle").textContent=summaryBadge(s)+" · "+s.frames_analyzed+" frames · "+s.warning_events+" warnings";
    $("exportBtn").disabled=false;
}
function renderCompletion(s){
    if(!s)return;
    $("riskHeading").textContent="Analysis results";
    $("riskCard").classList.remove("watch","alert");$("riskDetails").hidden=true;
    $("runSummaryPanel").hidden=false;$("statusEmblem").textContent=s.status==="completed"?"✓":"◎";
    $("riskTitle").textContent=s.status==="completed"?"Analysis complete":s.status==="source_ended_early"?"Available frames analyzed":s.status==="no_frames"?"No decodable frames":"Partial analysis";
    $("riskDetail").textContent=s.status==="source_ended_early"?"Decoder ended before the reported frame count.":s.status==="no_frames"?"No usable observations; no conclusion.":s.status==="error"?"Processing stopped before completion.":s.warning_events?"Review the warning evidence.":"No warnings in this run — not a safety guarantee.";
    $("summaryFrames").textContent=String(s.frames_analyzed);$("summaryEpisodes").textContent=String(s.conflict_episodes);
    $("summaryWarnings").textContent=String(s.warning_events);$("summaryDisplays").textContent=s.displays_activated.length+" / 2";
    const first=s.first_warning,b=first?.timing_budget;
    $("summaryWarningDetails").hidden=!first;
    $("summaryFirst").textContent=first?fmt(first.time,true):"—";
    $("summaryMargin").textContent=first?first.ttc.toFixed(2)+" s":"—";
    $("summaryResponse").textContent=Number.isFinite(b?.estimated_available_s)?b.estimated_available_s.toFixed(2)+" s":"—";
    const n=s.cross_view_events,ep=s.cross_view_episodes;
    $("summaryCooperation").textContent=s.mode==="cooperative"?n+" cross-view warning"+(n===1?"":"s")+" · "+ep+" episode"+(ep===1?"":"s"):"Single-camera baseline";
    const reviewed=outcomes.size,observed=first?outcomes.get(first.episode_id):null;
    const timing=first?(b?.estimated_available_s<=0?"Projection shorter than replay delay. ":b?.after_reaction_s<0?"Below assumed reaction time. ":"Stopping feasibility unknown. "):"";
    const reviewText=observed?.kind==="contact"?"Observed lead (manual): "+(observed.time-first.time).toFixed(3)+" s.":observed?.kind==="no_contact"?"Reviewer marked no contact.":reviewed?reviewed+" of "+s.conflict_episodes+" episodes reviewed.":"Observed contact not yet verified.";
    $("summaryOutcome").textContent=timing+(s.warning_events?reviewText:"");
    $("summaryOutcome").classList.toggle("late",!!first&&b?.after_reaction_s<0);
    $("summaryLimit").textContent=(first?"Response assumes "+(b?.assumed_delivery_ms??150)+" ms delivery; stopping not verified. ":"")+"No physical warning delivery or prevention measured.";
    $("summaryActions").hidden=!events.length;
    if(!events.length)$("logEmpty").querySelector("p").textContent=s.frames_analyzed?"No warnings recorded in this run.":"No usable frames analyzed.";
    $("tracksMetricLabel").textContent="Detection observations";$("tracksMetric").textContent=String(s.detections_total);
    $("fpsMetric").textContent=Number.isFinite(s.performance.processing_fps)?s.performance.processing_fps.toFixed(1):"—";
    $("latencyMetricLabel").textContent="Mean frame latency";$("latencyMetric").textContent=Number.isFinite(s.performance.mean_frame_latency_ms)?Math.round(s.performance.mean_frame_latency_ms)+" ms":"—";
    $("alertsMetricLabel").textContent="Warnings";$("alertsMetric").textContent=String(s.warning_events);
    $("frameLabel").textContent=s.frames_analyzed+" frames analyzed";
    
    if(!s.frames_analyzed)$("capacityNote").textContent="";
    renderTerminalRoadside();
}
function renderRisk(result,isRunning,event=null){
    const card=$("riskCard"),c=event||(result?.alerts[0]||result?.candidates[0]||null);card.classList.remove("watch","alert");
    $("riskHeading").textContent=event?"Warning evidence":"Conflict forecast";$("runSummaryPanel").hidden=true;$("riskDetails").hidden=!c;
    $("returnSummaryActions").hidden=!event;$("returnSummary").textContent=ended?"← Results":"← Analysis";
    $("outcomePanel").hidden=!(event&&ended);
    if(!result){$("riskTitle").textContent="Awaiting video";$("riskDetail").textContent="Start analysis to evaluate movement.";$("statusEmblem").textContent="◎";return;}
    if(!c){$("riskTitle").textContent=result.tracks.filter(t=>t.hits>=3).length<2?"Gathering movement history":"No current conflict forecast";$("riskDetail").textContent="Current observations only — not a safety clearance.";$("statusEmblem").textContent="◎";return;}
    const critical=c.level==="critical",advisory=c.level==="advisory";
    card.classList.add(critical?"alert":"watch");$("statusEmblem").textContent=critical?"!":"◎";
    $("riskTitle").textContent=critical?(event?"Recorded critical warning":"Critical conflict ahead"):advisory?(event?"Recorded early advisory":"Early advisory"):"Evaluating potential conflict";
    $("riskDetail").textContent=c.memory?"Remembered track · no new warning.":critical?"Repeated forecasts agree.":advisory?"Projected paths overlap.":"Gathering evidence.";
    $("riskPair").textContent=c.labels.map((l,i)=>cap(l)+" #"+c.ids[i]).join("  ×  ");$("ttc").textContent=c.ttc.toFixed(2)+" s";
    $("firstWarning").textContent=Number.isFinite(c.first_warning_time)?fmt(c.first_warning_time,true):"Not issued";
    
    const b=c.timing_budget||{estimated_after_processing_s:c.ttc-result.latency_ms/1000,estimated_available_s:c.ttc-result.latency_ms/1000,assumed_reaction_s:2.5,assumed_delivery_ms:0,after_reaction_s:c.ttc-result.latency_ms/1000-2.5};
    const available=b.estimated_available_s??b.estimated_after_processing_s;
    $("responseTime").textContent=available.toFixed(2)+" s";
    $("budgetNote").classList.toggle("late",b.after_reaction_s<0);
    $("budgetNote").textContent=available<=0?"Too late at replay speed.":b.after_reaction_s<0?"Below assumed reaction time.":"Reaction budget only; stopping unverified.";
    $("budgetNote").title="Includes processing/backlog and "+b.assumed_delivery_ms+" ms assumed delivery. Not an actual stopping-distance measurement.";
    if(event&&ended)renderOutcome(event);
}
function firstEpisodeEvent(e){return events.filter(r=>r.event.episode_id===e.episode_id).sort((a,b)=>a.event.time-b.event.time)[0]?.event||e;}
function observedReviews(){return Array.from(outcomes,([episode_id,outcome])=>{
    const first=events.find(r=>r.event.episode_id===episode_id)?.event;
    return {episode_id,outcome,first_warning_source_s:first?.time??null,
        source_lead_s:outcome.kind==="contact"&&first?Number((outcome.time-first.time).toFixed(3)):null};
});}
function renderOutcome(e){
    const first=firstEpisodeEvent(e);const evidence=outcomes.get(e.episode_id);const out=$("outcomeSummary");
    if(evidence?.kind==="contact"){const lead=evidence.time-first.time;const net=lead-first.latency_ms/1000;out.textContent="Manually marked contact "+fmt(evidence.time,true)+" · First warning "+fmt(first.time,true)+" · Source lead "+lead.toFixed(3)+" s · After first-frame compute "+net.toFixed(3)+" s. "+(lead<=0?"Warning was not before contact.":net<=0?"No remaining compute-adjusted lead.":"Delivery and reaction not included.");}
    else if(evidence?.kind==="no_contact")out.textContent="No contact observed by reviewer. Prevention not established.";
    else out.textContent="Mark first visible contact, if any, in the original footage.";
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
async function draw(result,token,decoded=null,current=null){if(!result)return;let img=decoded;if(!img){try{img=await decodePreview(result.image)}catch{return;}}if(current?!current():token!==generation||displayed!==result)return;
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
        const full=tr.label.toUpperCase()+" #"+tr.id+(tr.source?" · "+tr.source:"")+(tr.visible?"":" · MEMORY");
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
    if(result.cooperative){
      const q=result.cooperative;ctx.setLineDash([thickness*4,thickness*3]);ctx.lineWidth=thickness;ctx.strokeStyle="#d0e0e8";ctx.beginPath();
      if(q.axis==="vertical"){ctx.moveTo(q.cut_px,0);ctx.lineTo(q.cut_px,result.height);}else{ctx.moveTo(0,q.cut_px);ctx.lineTo(result.width,q.cut_px);}ctx.stroke();ctx.setLineDash([]);
      ctx.font="600 "+font+"px Segoe UI,Arial";ctx.fillStyle="#0b1820";const label="FUSED OUTPUT · NOT CNN INPUT";const tw=ctx.measureText(label).width+font;ctx.fillRect(0,0,tw,font*1.5);ctx.fillStyle="#dff9f3";ctx.fillText(label,font*.5,font*1.05);
    }
    ctx.restore();$("videoTime").textContent=fmt(result.time,true)+" · F"+result.frame;$("timeLabel").textContent=fmt(result.time);$("progressFill").style.width=((ended&&finalSummary?.status==="completed"&&!review)?100:meta?.duration?Math.min(100,result.time/meta.duration*100):0)+"%";
}
for(const id of ["boxesToggle","trailsToggle"])$(id).addEventListener("change",()=>{if(displayed){if(meta?.pipeline==="legacy"||review)draw(displayed,generation);else queuePreview(displayed,generation)}});
$("fullScreen").onclick=()=>{if(document.fullscreenElement)document.exitFullscreen();else els.stage.requestFullscreen?.().catch(()=>showToast("Full screen unavailable."))};
function buildEvidence(){const snap=finalSummary||(latest?.run_summary?{...latest.run_summary,status:running?"in_progress":"paused"}:null);if(!snap)return null;const data={product:"Your Guardian",schema_version:2,run_summary:snap,observed_reviews:observedReviews(),analysis_mode:meta?.mode||"single",cooperative_comparison:latest?.cooperative?{axis:latest.cooperative.axis,split:latest.cooperative.split,cross_view_events:latest.cooperative.cross_view_events,cross_view_episodes:latest.cooperative.cross_view_episodes,first_cross_view_warning:latest.cooperative.first_cross_view_warning,views:Object.fromEntries(Object.entries(latest.cooperative.views).map(([k,v])=>[k,{detections:v.detections,visible_tracks:v.visible_tracks,events_total:v.events_total,first_warning:v.first_warning}]))}:null,model:meta?.model,performance_pipeline:meta?.pipeline,performance_summary:{...snap.performance,last_frame_stage_ms:latest?.stage_ms??null,detector_init_ms:meta?.detector_init_ms,detector_reused:meta?.detector_reused},source:meta?.name,source_fps:meta?.source_fps,analysis_fps:meta?.analysis_fps,completed:snap.status==="completed",source_ended_early:sourceEndedEarly,frames_processed:snap.frames_analyzed,warning_count:events.length,episodes:new Set(events.map(r=>r.event.episode_id)).size,prediction_comparison:latest?.prediction_comparison||null,roadside_configuration:meta?.roadside_configuration||null,roadside_transitions:routingLog,roadside_unrouted:routingUnrouted,roadside_summary:lastRouting?{stats:lastRouting.stats,transitions_total:lastRouting.transitions_total,terminal:lastRouting.terminal}:null,method:"Causal YOLOX detection; original image-plane engine in shadow, enhanced multi-window motion agreement with original fallback",limitations:"Cooperative replay, when selected, uses two masks from one recording, not independent camera calibration or physical alert delivery. Not calibrated physical TTC; collision or prevention not established. Alert timestamps are source-video timestamps; decoder or FPS fallback.",alerts:events.map(({event,frame})=>{const observed=outcomes.get(event.episode_id)||null,first=firstEpisodeEvent(event);return {...event,timestamp_method:frame.timestamp_method,roadside:frame.roadside?{outputs:frame.roadside.outputs,unrouted:frame.roadside.unrouted}:null,tracks:frame.tracks.filter(t=>event.ids.includes(t.id)),observed_outcome:observed,source_lead_s:observed?.kind==="contact"?Number((observed.time-first.time).toFixed(3)):null,compute_adjusted_lead_s:observed?.kind==="contact"?Number((observed.time-first.time-first.latency_ms/1000).toFixed(3)):null};})};return data;}
// The report is a frozen snapshot of real results, never a second inference pass.
let findingsState=null;
function metricTile(label,value){
    const box=document.createElement("div"),span=document.createElement("span"),strong=document.createElement("strong");
    span.textContent=label;strong.textContent=String(value);box.append(span,strong);return box;
}
function tiles(id,entries){$(id).replaceChildren(...entries.map(([label,value])=>metricTile(label,value)));}
const seconds=v=>Number.isFinite(v)?v.toFixed(2)+" s":"—";
const milli=v=>Number.isFinite(v)?Math.round(v)+" ms":"—";
function pairName(e){return e.labels.map((label,i)=>cap(label)+" #"+e.ids[i]).join(" × ");}
function closeFindings(){
    const d=$("findingsDialog");
    if(d.open)d.close();
    findingsState=null;
}
$("findingsDialog").addEventListener("close",()=>{if(!$("findingsDialog").open)findingsState=null;});
$("closeFindings").onclick=closeFindings;$("doneFindings").onclick=closeFindings;
$("findingsDialog").addEventListener("click",e=>{if(e.target===$("findingsDialog")){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeFindings();}});
function openFindings(){
    if(running)pause();
    const raw=buildEvidence();if(!raw)return;
    // Preserve the exact report while paused, including any in-flight-frame boundary.
    const data=JSON.parse(JSON.stringify(raw)), records=events.slice();
    findingsState={data,records,selected:-1};
    const s=data.run_summary,first=s.first_warning,p=s.performance,status=s.status;
    $("findingsSource").textContent=(data.source||input?.name||"Road footage")+" · "+(data.analysis_mode==="cooperative"?"Cooperative replay":"Single camera");
    $("findingsStatus").textContent=status==="completed"?"Analysis complete":status==="source_ended_early"?"Available frames analyzed · decoder ended early":status==="no_frames"?"No usable frames":status==="error"?"Partial results · processing stopped":"Paused snapshot · resume analysis to collect more evidence";
    $("findingsStatus").classList.toggle("partial",status!=="completed");
    tiles("findingsMetrics",[["Frames analyzed",s.frames_analyzed],["Conflict episodes",s.conflict_episodes],["Warnings",s.warning_events],["Virtual displays",s.displays_activated.length+" / 2"]]);
    const firstBox=$("findingsFirst");firstBox.replaceChildren();
    if(first){
        const row=document.createElement("div");row.className="findings-metrics three";
        row.append(metricTile("First warning · video time",fmt(first.time,true)),metricTile("Projected time to conflict",seconds(first.ttc)),metricTile("After replay + delivery delay",seconds(first.timing_budget?.estimated_available_s)));
        const note=document.createElement("p"),b=first.timing_budget;
        note.className="findings-note";
        note.textContent=(b?.estimated_available_s<=0?"The estimated response window is already exhausted. ":b?.after_reaction_s<0?"Below assumed reaction time. ":"Stopping feasibility not established. ")+"Delay includes replay computation and "+(b?.assumed_delivery_ms??150)+" ms assumed delivery; not measured roadside delivery.";
        firstBox.append(row,note);
    }else{const note=document.createElement("p");note.className="findings-note";note.textContent=s.frames_analyzed?"No warnings recorded in these frames. This does not establish road safety.":"No usable observations; no conclusion.";firstBox.append(note);}
    const co=data.cooperative_comparison;$("findingsCoopSection").hidden=!co;
    if(co){
        tiles("findingsCoop",[["View A alone",co.views.A.events_total+" warnings"],["View B alone",co.views.B.events_total+" warnings"],["Views A + B fused",co.views.fused.events_total+" warnings"]]);
        $("findingsCross").textContent=co.cross_view_events+" cross-view warning events · "+co.cross_view_episodes+" episodes. First warnings: A "+fmt(co.views.A.first_warning,true)+", B "+fmt(co.views.B.first_warning,true)+", fused "+fmt(co.views.fused.first_warning,true)+". Two restricted views of one recording; these are not physical camera results or matched-pair lead.";
    }
    $("findingsRouting").textContent="Display A: "+(s.roadside_activation_counts?.A??0)+" activations · Display B: "+(s.roadside_activation_counts?.B??0)+" activations · "+s.unrouted_entries+" unrouted entries. Virtual commands only.";
    $("findingsEventLayout").hidden=!records.length;$("findingsNoWarnings").hidden=!!records.length;
    $("findingsNoWarnings").textContent="No recorded warning frames to inspect.";
    $("findingsEvents").replaceChildren();
    records.forEach((record,i)=>{
        const e=record.event,button=document.createElement("button"),title=document.createElement("strong"),detail=document.createElement("small"),time=document.createElement("span");
        button.className="finding-event "+e.level;button.type="button";title.textContent=e.level==="critical"?"Critical warning":"Early advisory";detail.textContent=pairName(e);time.textContent=fmt(e.time,true);
        button.append(title,detail,time);button.onclick=()=>selectFinding(i);$("findingsEvents").append(button);
    });
    tiles("findingsPerformance",[["Processing FPS",Number.isFinite(p?.processing_fps)?p.processing_fps.toFixed(1):"—"],["Mean frame latency",milli(p?.mean_frame_latency_ms)],["Detection observations",s.detections_total],["Inference calls",s.inference_calls]]);
    const compare=data.prediction_comparison;
    $("findingsComparison").textContent=compare?"Original / enhanced warnings: "+compare.warning_events.original+" / "+compare.warning_events.enhanced+". Matched pairs: "+compare.pair_counts.earlier+" earlier, "+compare.pair_counts.same+" tied, "+compare.pair_counts.later+" later; unmatched: "+compare.pair_counts.enhanced_only+" enhanced, "+compare.pair_counts.original_only+" original. Source-time comparison, not observed crash lead.":"No prediction comparison available.";
    $("findingsDialog").showModal();
    $("findingsDialog").querySelector(".findings-body").scrollTop=0;
    if(records.length)selectFinding(0);
}
function selectFinding(i){
    const st=findingsState;if(!st||!st.records[i])return;st.selected=i;
    const {event:e,frame}=st.records[i],record=st.data.alerts[i];
    Array.from($("findingsEvents").children).forEach((b,j)=>{b.classList.toggle("selected",i===j);b.setAttribute("aria-pressed",String(i===j));});
    $("findingPair").textContent=pairName(e)+(e.cross_view?" · A + B":"");
    $("findingTime").textContent=fmt(e.time,true)+" · F"+e.frame;
    tiles("findingMetrics",[["Projected conflict in",seconds(e.ttc)],["Estimated conflict time",fmt(e.predicted_conflict_time,true)],["Remaining after delay",seconds(e.timing_budget?.estimated_available_s)]]);
    const outcome=record.observed_outcome;
    $("findingOutcome").textContent=(outcome?.kind==="contact"?"Manually marked contact "+fmt(outcome.time,true)+" · source lead "+seconds(record.source_lead_s)+" · after first-frame compute "+seconds(record.compute_adjusted_lead_s)+". Delivery and reaction not included.":outcome?.kind==="no_contact"?"Reviewer marked no contact; prevention not established.":"Contact not reviewed. Projected timing is not observed crash lead.")+" "+(e.forecast_window_s?"Motion-window sensitivity: "+e.forecast_window_s.map(v=>v.toFixed(2)).join("–")+" s.":"Forecast range not corroborated.");
    const devices=$("findingDevices");devices.replaceChildren();
    for(const k of ["A","B"]){
        const box=document.createElement("div"),caption=document.createElement("span"),message=document.createElement("strong"),detail=document.createElement("small"),out=record.roadside?.outputs?.[k];
        const active=out?.state==="active"&&out.command?.expires_source_s>e.time;
        box.className="finding-device "+(active?out.command.level:"");
        caption.textContent="Display "+k;
        message.textContent=active?out.command.message:out?.state==="unavailable"?"Unavailable":"No routed warning";
        detail.textContent=active?out.targets.map(t=>cap(t.label)+" #"+t.track_id+" · "+t.heading).join(" / "):routeReasonText[out?.reason]||"No active command";
        box.append(caption,message,detail);devices.append(box);
    }
    const canvas=$("findingCanvas");canvas.hidden=true;$("findingImageError").hidden=true;
    void (async()=>{
        try{
            const im=await decodePreview(frame.image);if(st!==findingsState||i!==st.selected||!$("findingsDialog").open)return;
            canvas.width=im.naturalWidth;canvas.height=im.naturalHeight;
            const c=canvas.getContext("2d"),sx=canvas.width/frame.width,sy=canvas.height/frame.height;
            c.drawImage(im,0,0);c.save();c.scale(sx,sy);
            const color=e.level==="critical"?"#ff6975":"#f4bc63",line=Math.max(3,frame.width/450),font=Math.max(18,frame.width/67);
            c.lineWidth=line;c.strokeStyle=color;c.fillStyle=color;c.font="700 "+font+"px Segoe UI,Arial";c.lineJoin="round";
            for(const t of frame.tracks.filter(t=>e.ids.includes(t.id))){
                const [x,y,x2,y2]=t.box,label=cap(t.label)+" #"+t.id,tw=c.measureText(label).width+font*.7;
                c.setLineDash(t.visible?[]:[line*3,line*2]);c.strokeRect(x,y,x2-x,y2-y);c.setLineDash([]);
                const lx=Math.max(0,Math.min(frame.width-tw,x)),ly=Math.max(0,y-font*1.4);
                c.fillStyle=color;c.fillRect(lx,ly,tw,font*1.35);c.fillStyle="#10202b";c.fillText(label,lx+font*.3,ly+font);c.fillStyle=color;
            }
            c.setLineDash([line*4,line*3]);for(const path of e.paths||[]){c.beginPath();c.moveTo(...path[0]);c.lineTo(...path[1]);c.stroke();}c.setLineDash([]);
            if(e.point&&e.radius){c.beginPath();c.ellipse(e.point[0],e.point[1],Math.max(8,e.radius[0]),Math.max(6,e.radius[1]),0,0,Math.PI*2);c.globalAlpha=.23;c.fill();c.globalAlpha=1;c.stroke();}
            c.restore();canvas.hidden=false;
        }catch{if(st===findingsState&&st.selected===i)$("findingImageError").hidden=false;}
    })();
}
$("exportBtn").onclick=openFindings;
$("downloadFindings").onclick=()=>{
    if(!findingsState)return;
    const a=document.createElement("a"),url=URL.createObjectURL(new Blob([JSON.stringify(findingsState.data,null,2)],{type:"application/json"}));
    a.href=url;a.download="your-guardian-evidence.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
};

window.addEventListener("beforeunload",()=>{if(session)fetch("/api/session/"+session,{method:"DELETE",keepalive:true}).catch(()=>{})});
loadInfo();

