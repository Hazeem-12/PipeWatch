"use strict";
const $=id=>document.getElementById(id);
let org=null,busy=false,orgs=[],emailAvailable=false;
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
  $("unread").textContent=data.unread;$("enabled").checked=data.in_app;
  emailAvailable=data.email_configured&&data.email_verified;
  $("email-enabled").checked=!!data.email;
  $("email-note").textContent=!data.email_configured?"Email provider setup is pending.":!data.email_verified?"Requires a verified email address (Google sign in).":"Opt in to receive simulated incident emails at your verified account address. Brevo processes delivery.";
  $("channel").textContent=data.email&&emailAvailable?(data.in_app?"In app + email":"Email"):data.in_app?"In app":"None enabled";
  $("channel-note").textContent=data.email_configured?"Email delivery is best effort.":"Email setup pending";
  const history=$("email-history");history.replaceChildren();
  $("email-status").textContent=data.email_history.length?"Accepted means the provider accepted the email, not proof of inbox delivery.":"No email submissions yet.";
  for(const n of data.email_history){
    const status=n.state==="sent"?"Accepted by email provider":n.state==="failed"||n.expired?"Not confirmed / not sent":n.attempts?"Submitting or unconfirmed":"Queued";
    const card=element("article","","alert-card");
    const body=element("div","","alert-content");
    body.append(element("h4",n.pipeline_name+" · Section "+n.section_no),element("p",status,"subtle"),
      element("p",new Date(n.created_at).toLocaleString(),"subtle"));
    card.append(body);history.append(card);
  }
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
  if(!org||busy)return;busy=true;$("refresh").disabled=true;$("enabled").disabled=$("email-enabled").disabled=true;
  try{render(await api(path()));}
  catch(e){show(e.message,true);}
  finally{busy=false;$("refresh").disabled=$("enabled").disabled=false;$("email-enabled").disabled=!emailAvailable&&!$("email-enabled").checked;}
}
async function action(suffix,body){
  if(!org||busy)return;
  busy=true;$("read-all").disabled=$("enabled").disabled=$("refresh").disabled=$("email-enabled").disabled=true;
  try{await api(path()+suffix,"POST",body);render(await api(path()));}
  catch(e){show(e.message,true);}
  finally{busy=false;$("enabled").disabled=$("refresh").disabled=false;$("email-enabled").disabled=!emailAvailable&&!$("email-enabled").checked;}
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
$("email-enabled").onchange=()=>action("/preferences",{in_app:$("enabled").checked,email:$("email-enabled").checked});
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
