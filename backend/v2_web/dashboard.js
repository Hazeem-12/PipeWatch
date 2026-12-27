"use strict";
(()=>{
const $=id=>document.getElementById(id);
const query=new URLSearchParams(location.search);
const view=location.pathname==="/monitoring"?"monitoring":location.pathname==="/incidents"?"incidents":"overview";
document.body.dataset.view=view;
if(view!=="overview"){$("dash-title").textContent=view==="monitoring"?"Pipeline monitoring":"Incident history";$("pw-page-title").textContent=view==="monitoring"?"Monitoring":"Incidents";if(view==="incidents"){$("incident-heading").textContent="Incident history";$("dash-notifications").textContent="Notifications →";}}
let user=null,org=null,pipe=null,pipes=[],sim=null,busy=false,epoch=0,timer=null,lastOpen=-1;
const can=()=>org&&["admin","engineer","operator"].includes(org.role);
const base=()=>"/organizations/"+org.id+"/pipelines";
const end=()=>base()+"/"+pipe.id;
function status(s){$("dash-status").textContent=s;}
async function api(path,method="GET",body){
 const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});if(r.status===401){location.replace("/login");throw Error("Please sign in.");}const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Request failed.");return d;
}
const fmt=(v,d=1)=>Number.isFinite(v)?v.toFixed(d):"—";
const href=(path,pid=false)=>path+"?org="+encodeURIComponent(org.id)+(pid&&pipe?"&pipeline="+encodeURIComponent(pipe.id):"");
function controls(){
 $("org").disabled=busy||!user?.organizations.length;$("pipe").disabled=busy||!pipes.length;
 $("start").disabled=busy||!can()||!sim||sim.running;
 $("start").textContent=sim?.initialized?"Resume simulation":"Start simulation";
 $("pause").disabled=busy||!can()||!sim?.running;
 $("section").disabled=busy||!can()||!sim?.running||sim?.fault!=null;
 $("inject").disabled=busy||!can()||!sim?.running||sim.fault!=null;
 $("clear").disabled=busy||!can()||sim?.fault==null;
}
function cell(tr,value,cls){const td=document.createElement("td");td.textContent=value;if(cls)td.className=cls;tr.append(td);}
function row(parent,values){const tr=document.createElement("tr");values.forEach(v=>Array.isArray(v)?cell(tr,...v):cell(tr,v));parent.append(tr);return tr;}
function draw(){
 if(!pipe)return;
 const stations=pipe.stations||[],readings=sim?.readings||[],sections=sim?.sections||[],incidents=sim?.incidents||[];
 const confirmed=sections.some(s=>s.status==="confirmed"),suspected=sections.some(s=>s.status==="suspected");
 $("dash-banner").className="dash-banner "+(confirmed?"confirmed":suspected?"suspected":"");
 $("dash-state").textContent=confirmed?"Confirmed simulated leak":suspected?"Possible leak":sim?.running?"Monitoring":"Simulation paused";
 if(!sim?.initialized)$("dash-state").textContent="Ready to monitor";
 const hit=sections.find(s=>s.status==="confirmed");
 $("dash-alert-link").hidden=!hit||view==="incidents";
 const movement=sim?.running?"Simulation running":sim?.initialized?"Simulation paused":"Simulation only";
 $("pw-simulation").textContent=movement;$("dash-mobile-state").textContent=movement;$("dash-mobile-state").classList.toggle("running",!!sim?.running);
 $("dash-state-description").textContent=confirmed?(hit?"Section "+hit.section_no+" · "+hit.upstream+" to "+hit.downstream+" · "+fmt(hit.flow_loss_pct,1)+"% flow loss · "+fmt(hit.pressure_deficit_bar,2)+" bar pressure deficit":"Review the affected section."):suspected?"Waiting for consecutive readings.":sim?.initialized?(sim.running?"Readings update approximately every two seconds.":"Last recorded readings are shown."):"Start the simulation to collect readings.";
 $("dash-updated").textContent=sim?.last_sample_at?"Updated "+new Date(sim.last_sample_at).toLocaleTimeString():"";
 $("inlet").textContent=fmt(readings[0]?.flow_m3_h);$("outlet").textContent=fmt(readings.at(-1)?.flow_m3_h);$("pressure").textContent=fmt(readings[0]?.pressure_bar,2);const open=incidents.filter(i=>i.state!=="resolved").length;$("open-incidents").textContent=open;$("open-incidents").closest("div").classList.toggle("has-incidents",open>0);if(open!==lastOpen){lastOpen=open;window.dispatchEvent(new CustomEvent("pw-incident-count",{detail:open}));}
 $("station-count").textContent=stations.length+" stations";
 const r=$("dash-readings"),sr=$("dash-sections");r.replaceChildren();sr.replaceChildren();
 stations.forEach((s,i)=>{const d=readings.find(x=>x.sequence_no===s.sequence_no),st=sections[i-1]?.status|| (d?"normal":"unmonitored");const tr=row(r,[s.name,fmt(d?.flow_m3_h),fmt(d?.pressure_bar,2),fmt(d?.temperature_c),[st,"section-status "+st]]);tr.dataset.station=String(s.sequence_no);});
 sections.forEach(s=>row(sr,["Section "+s.section_no+" · "+s.upstream+" → "+s.downstream,Number.isFinite(s.flow_loss_pct)?fmt(s.flow_loss_pct,2)+"%":"—",Number.isFinite(s.pressure_deficit_bar)?fmt(s.pressure_deficit_bar,2)+" bar":"—",s.streak+" / 3",[s.status,"section-status "+s.status]]));
 const list=$("dash-incident-list");list.replaceChildren();
 if(!incidents.length){const p=document.createElement("p");p.textContent="No confirmed incidents.";list.append(p);}
 incidents.forEach(i=>{const div=document.createElement("div");div.className="dash-incident";const info=document.createElement("div"),title=document.createElement("strong"),meta=document.createElement("p");title.textContent="Section "+i.section_no+" · "+(i.state==="resolved"?"Resolved":"Confirmed leak");meta.textContent=new Date(i.detected_at).toLocaleString()+" · "+fmt(i.flow_loss_pct,2)+"% flow loss · "+fmt(i.estimated_loss_m3,3)+" m³ estimated loss";info.append(title,meta);div.append(info);
 if(i.state!=="resolved"){const b=document.createElement("button");b.className="secondary";b.textContent="Resolve";b.disabled=busy||!can()||sim.fault===i.section_no;b.onclick=()=>action("/incidents/"+i.id+"/resolve",null,true);div.append(b);}list.append(div);});
 const five=stations.length===5;
 $("scene-mount").hidden=!five;$("schematic").hidden=five;$("scene-description").hidden=!five;
 if(view==="incidents"){window.dispatchEvent(new CustomEvent("pw-scene",{detail:null}));}else if(five){window.dispatchEvent(new CustomEvent("pw-scene",{detail:{simulation:sim,pipelineId:pipe.id}}));}
 else{window.dispatchEvent(new CustomEvent("pw-scene",{detail:null}));const grid=$("schematic-stations");grid.replaceChildren();stations.forEach((s,i)=>{const d=readings[i],el=document.createElement("div");el.className="schematic-station "+(sections[i-1]?.status||"");const label=document.createElement("b");label.textContent=s.name;const val=document.createElement("span");val.textContent=d?fmt(d.pressure_bar,2)+" bar":"—";el.append(label,val);grid.append(el);});}
 controls();
}
function schedule(){clearTimeout(timer);if(!document.hidden&&!busy&&pipe&&sim?.running)timer=setTimeout(()=>refresh(can()),can()?2400:5000);}
async function refresh(tick=false){if(!pipe||busy)return;const token=epoch;busy=true;controls();try{const data=await api(end()+"/simulation"+(tick?"/tick":""),tick?"POST":"GET");if(token===epoch){sim=data;status("");}}catch(e){if(token===epoch){status(e.message);sim=null;}}finally{if(token===epoch){busy=false;draw();schedule();}}}
async function action(path,body,incident=false){
 if(!pipe||busy||!can())return;clearTimeout(timer);const token=epoch;busy=true;draw();
 try{const data=await api(end()+(incident?"":"/simulation")+path,"POST",body);if(token===epoch){sim=data;status("");}}
 catch(e){if(token===epoch)status(e.message);}finally{if(token===epoch){busy=false;draw();schedule();}}
}
async function loadPipe(id){
 clearTimeout(timer);const token=++epoch;pipe=null;sim=null;window.dispatchEvent(new CustomEvent("pw-scene",{detail:null}));busy=true;controls();$("dash-content").hidden=true;status("Loading pipeline…");
 try{const selected=await api(base()+"/"+id);if(token!==epoch)return;
 pipe=selected;const data=await api(end()+"/simulation");if(token!==epoch)return;sim=data;
 $("section").replaceChildren();for(let n=1;n<pipe.stations.length;n++)$("section").add(new Option("Section "+n+" · "+pipe.stations[n-1].name+" → "+pipe.stations[n].name,n));if(sim?.fault!=null)$("section").value=String(sim.fault);
 $("dash-description").textContent=pipe.name+" · "+fmt(pipe.length_km,2)+" km · "+pipe.stations.length+" stations";$("map-pipe").href=href("/maps",true);$("dash-notifications").href=href(view==="incidents"?"/notifications":"/incidents",view!=="incidents");$("dash-alert-link").href=href("/incidents",true);$("dash-content").hidden=false;status("");
 }catch(e){if(token===epoch)status(e.message);}
 finally{if(token===epoch){busy=false;controls();if(pipe&&sim)draw();schedule();}}
}
async function loadOrg(id){clearTimeout(timer);const token=++epoch;org=user.organizations.find(o=>o.id===id);if(!org)return;pipe=null;sim=null;window.dispatchEvent(new CustomEvent("pw-scene",{detail:null}));pipes=[];lastOpen=-1;window.dispatchEvent(new CustomEvent("pw-incident-count",{detail:0}));busy=true;controls();$("dash-content").hidden=true;$("dash-empty").hidden=true;status("Loading pipelines…");
 try{const data=await api(base());if(token!==epoch)return;pipes=data;$("pipe").replaceChildren();data.forEach(p=>$("pipe").add(new Option(p.name,p.id)));$("create-pipe").href=href("/maps");if(!data.length){$("dash-empty").hidden=false;status("");return;}const chosen=data.find(p=>p.id===query.get("pipeline"))||data[0];$("pipe").value=chosen.id;await loadPipe(chosen.id);}
 catch(e){if(token===epoch)status(e.message);}finally{if(token===epoch){busy=false;controls();}}
}
$("start").onclick=()=>action("/start");$("pause").onclick=()=>action("/pause");$("inject").onclick=()=>action("/leak",{section:Number($("section").value)});$("clear").onclick=()=>action("/clear");
$("org").onchange=()=>loadOrg($("org").value);$("pipe").onchange=()=>loadPipe($("pipe").value);
$("signout").onclick=async()=>{try{await api("/auth/logout","POST");location.replace("/");}catch(e){status(e.message);}};
document.addEventListener("visibilitychange",()=>{if(document.hidden)clearTimeout(timer);else refresh();});
window.addEventListener("pw-scene-ready",()=>{if(pipe&&sim)draw();});
window.addEventListener("pw-station-select",e=>{const tr=[...$("dash-readings").children].find(r=>Number(r.dataset.station)===e.detail);if(tr){for(const r of $("dash-readings").children)r.classList.toggle("selected",r===tr);}});
(async()=>{try{user=await api("/me");user.organizations.forEach(o=>$("org").add(new Option(o.name,o.id)));if(user.organizations.length){const selected=user.organizations.find(o=>o.id===query.get("org"))||user.organizations[0];$("org").value=selected.id;await loadOrg(selected.id);}else status("No workspace available.");}catch(e){status(e.message);}})();
})();
