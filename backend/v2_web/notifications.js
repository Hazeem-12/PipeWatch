"use strict";
const $=id=>document.getElementById(id);
let org=null,busy=false,orgs=[];
const params=new URLSearchParams(location.search);
const show=(message,error=false)=>{$("status").textContent=message;$("status").classList.toggle("error",error);};
const path=()=>"/organizations/"+org.id+"/notifications";
async function api(path,method="GET",body){
  const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});
  if(r.status===401){location.assign("/");throw Error("Sign in first.");}
  const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed.");return data;
}
function element(tag,text,className){
  const el=document.createElement(tag);el.textContent=text;if(className)el.className=className;return el;
}
function render(data){
  $("unread").textContent=data.unread;$("enabled").checked=data.in_app;window.dispatchEvent(new CustomEvent("pw-unread-updated",{detail:{org:org.id,count:data.unread}}));
  $("read-all").disabled=!data.unread;
  const host=$("notifications");host.replaceChildren();
  show(data.notifications.length?"Showing up to 100 recent alerts. Unread alerts appear first.":"You're all caught up. New confirmed simulated leaks will appear here.");
  for(const n of data.notifications){
    const card=element("article","","alert-card"+(n.state==="sent"?" unread":""));
    const body=element("div","","alert-content"),label=element("div","","alert-meta");
    label.append(element("span","SIMULATED LEAK","alert-critical"),element("span",n.state==="sent"?"Unread":"Read","alert-read"));
    body.append(label,element("h4",n.pipeline_name+" · Section "+n.section_no),element("p",n.upstream+" → "+n.downstream,"alert-location"),
      element("p",Number(n.flow_loss_pct).toFixed(2)+"% flow loss · "+Number(n.pressure_deficit_bar).toFixed(2)+" bar pressure deficit","subtle"),
      element("p",new Date(n.detected_at).toLocaleString()+" · Incident "+n.incident_state,"subtle"));
    const controls=element("div","","alert-actions");
    const link=element("a","View pipeline","back-map");link.href="/maps?org="+encodeURIComponent(org.id)+"&pipeline="+encodeURIComponent(n.pipeline_id);
    controls.append(link);
    if(n.state==="sent"){const b=element("button","Mark as read","secondary");b.onclick=()=>action("/"+n.id+"/read");controls.append(b);}
    card.append(body,controls);host.append(card);
  }
}
async function refresh(){
  if(!org||busy)return;busy=true;$("refresh").disabled=true;$("enabled").disabled=true;
  try{render(await api(path()));}
  catch(e){show(e.message,true);}
  finally{busy=false;$("refresh").disabled=$("enabled").disabled=false;}
}
async function action(suffix,body){
  if(!org||busy)return;
  busy=true;$("read-all").disabled=$("enabled").disabled=$("refresh").disabled=true;
  try{await api(path()+suffix,"POST",body);render(await api(path()));}
  catch(e){show(e.message,true);}
  finally{busy=false;$("enabled").disabled=$("refresh").disabled=false;}
}
function selectOrg(){
  if(busy){$("org").value=org.id;return;}
  org=orgs.find(o=>o.id===$("org").value);
  if(!org)return;
  $("map-link").href=$("back-map").href="/maps?org="+encodeURIComponent(org.id);
  $("notifications").replaceChildren();$("unread").textContent="—";$("read-all").disabled=true;
  refresh();
}
$("refresh").onclick=refresh;$("read-all").onclick=()=>action("/read-all");
$("enabled").onchange=()=>action("/preferences",{in_app:$("enabled").checked});
$("org").onchange=selectOrg;
$("signout").onclick=async()=>{try{await api("/auth/logout","POST");location.assign("/");}catch(e){show(e.message,true);}};
setInterval(()=>{if(!document.hidden)refresh();},15000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
(async()=>{try{
  const user=await api("/me");orgs=user.organizations;$("org").replaceChildren();
  for(const o of orgs){const el=element("option",o.name);el.value=o.id;$("org").append(el);}
  $("org").disabled=!orgs.length;
  if(orgs.length){$("org").value=(orgs.find(o=>o.id===params.get("org"))||orgs[0]).id;selectOrg();}
  else show("No workspace available.");
}catch(e){show(e.message,true);}})();
