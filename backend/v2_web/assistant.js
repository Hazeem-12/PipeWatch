"use strict";
const $=id=>document.getElementById(id);
let org=null,orgs=[],current=null,configured=false,busy=false,seq=0;
const base=()=>"/organizations/"+org.id+"/ai";
function status(text){$("chat-status").textContent=text;}
async function api(path,method="GET",body){
  const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});
  if(r.status===401){location.assign("/");throw Error("Sign in first.");}
  const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed.");return data;
}
function controls(){
  $("send").disabled=busy||!configured||!org||!$("consent").checked||!$("prompt").value.trim();
  $("new-chat").disabled=busy||!org;$("org").disabled=busy||!orgs.length;
  $("pipeline").disabled=busy||!org;
  $("delete-chat").hidden=!current;$("delete-chat").disabled=busy;
  $("prompt").disabled=busy;$("consent").disabled=busy;
}
function message(role,content){
  const el=document.createElement("div");el.className="message "+role;
  if(role==="assistant"){const icon=document.createElement("span");icon.className="message-icon";icon.textContent="✦";icon.setAttribute("aria-label","Gemini");el.append(icon);}
  const text=document.createElement("div");text.className="message-content";text.textContent=content;el.append(text);
  $("messages").append(el);$("welcome").hidden=true;$("chat-scroll").scrollTop=$("chat-scroll").scrollHeight;
}
function blank(){
  current=null;$("chat-title").textContent="PipeWatch Assistant";$("messages").replaceChildren();$("welcome").hidden=false;status("");controls();
}
async function history(){
  const id=org.id;const rows=await api(base()+"/conversations");
  if(org?.id!==id)return;
  const list=$("history");list.replaceChildren();
  for(const item of rows){const b=document.createElement("button");b.textContent=item.title;b.title=item.title;b.setAttribute("aria-pressed",String(current===item.id));b.onclick=()=>open(item.id);list.append(b);}
}
async function open(id){
  if(busy)return;busy=true;controls();status("Loading conversation…");
  try{const d=await api(base()+"/conversations/"+id);current=id;$("chat-title").textContent=d.title;$("messages").replaceChildren();$("welcome").hidden=!!d.messages.length;for(const m of d.messages)message(m.role,m.content);status("");await history();}
  catch(e){status(e.message);}finally{busy=false;controls();}
}
async function loadOrg(){
  if(busy)return;const epoch=++seq;org=orgs.find(o=>o.id===$("org").value);blank();configured=false;busy=true;controls();
  try{
    const [cfg,pipes]=await Promise.all([api(base()+"/config"),api("/organizations/"+org.id+"/pipelines")]);if(epoch!==seq)return;
    configured=cfg.configured;$("model-status").textContent=configured?"Powered by Google Gemini · "+cfg.daily_user_limit+" messages per day":"Gemini API setup pending";
    $("pipeline").replaceChildren(new Option("General questions",""));
    for(const p of pipes)$("pipeline").append(new Option(p.name,p.id));
    await history();
  }catch(e){status(e.message);}
  finally{busy=false;controls();}
}
$("new-chat").onclick=()=>{if(!busy){blank();history().catch(e=>status(e.message));$("prompt").focus();}};
$("delete-chat").onclick=async()=>{if(!current||busy||!confirm("Permanently delete this conversation and its messages?"))return;busy=true;controls();try{await api(base()+"/conversations/"+current,"DELETE");blank();await history();}catch(e){status(e.message);}finally{busy=false;controls();}};
$("chat-form").onsubmit=async e=>{
  e.preventDefault();const question=$("prompt").value.trim();if(!question||busy||!configured||!$("consent").checked)return;
  busy=true;controls();status("Gemini is preparing a response…");
  try{
    if(!current){const c=await api(base()+"/conversations","POST");current=c.id;}
    $("prompt").value="";message("user",question);
    const result=await api(base()+"/conversations/"+current+"/messages","POST",{message:question,pipeline_id:$("pipeline").value||null,consent:true});
    message("assistant",result.message.content);status(result.generated?"":"Gemini did not generate a response.");
    const chat=await api(base()+"/conversations/"+current);$("chat-title").textContent=chat.title;await history();
  }catch(err){status(err.message);$("prompt").value=question;
    if(current){try{const chat=await api(base()+"/conversations/"+current);$("messages").replaceChildren();$("welcome").hidden=!!chat.messages.length;for(const m of chat.messages)message(m.role,m.content);}catch{}}
  }finally{busy=false;controls();$("prompt").focus();}
};
$("prompt").oninput=controls;$("consent").onchange=controls;$("org").onchange=loadOrg;
$("prompt").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!$("send").disabled){e.preventDefault();$("chat-form").requestSubmit();}};
for(const b of document.querySelectorAll(".suggestion"))b.onclick=()=>{$("prompt").value=b.dataset.prompt;controls();$("prompt").focus();};
$("signout").onclick=async()=>{try{await api("/auth/logout","POST");location.assign("/");}catch(e){status(e.message);}};
(async()=>{try{const u=await api("/me");orgs=u.organizations;$("org").replaceChildren();for(const o of orgs)$("org").append(new Option(o.name,o.id));if(orgs.length){const requested=new URLSearchParams(location.search).get("org");$("org").value=(orgs.find(o=>o.id===requested)||orgs[0]).id;await loadOrg();const chat=new URLSearchParams(location.search).get("chat");if(chat&&/^[0-9a-f-]{36}$/i.test(chat))await open(chat);}else status("No workspace available.");}catch(e){status(e.message);}})();
