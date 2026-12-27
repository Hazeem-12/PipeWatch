"use strict";
(()=>{
const $=id=>document.getElementById(id);
const svg=d=>'<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+d+'</svg>';
const icons=[
'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
'<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15"/>',
'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
'<path d="M21 12a8.5 8.5 0 0 1-8.5 8.5H4l2-4A8.5 8.5 0 1 1 21 12Z"/><path d="M8 12h8M8 9h5"/>'
];
const nav=[...document.querySelectorAll(".pw-side nav a")];
nav.forEach((a,i)=>a.insertAdjacentHTML("afterbegin",svg(icons[i])));
const menu=$("pw-menu"),side=document.querySelector(".pw-side");
const closeMenu=document.createElement("button");closeMenu.type="button";closeMenu.className="pw-close-menu";closeMenu.id="pw-close-menu";closeMenu.setAttribute("aria-label","Close navigation");closeMenu.textContent="✕";side.prepend(closeMenu);
const smallScreen=window.matchMedia("(max-width:900px)");
function toggle(open,focus=false){side.classList.toggle("open",open);side.inert=smallScreen.matches&&!open;menu.setAttribute("aria-expanded",String(open));menu.setAttribute("aria-label",open?"Close navigation":"Open navigation");if(focus&&smallScreen.matches)(open?closeMenu:menu).focus();}
toggle(false);smallScreen.addEventListener("change",()=>toggle(false));
menu.onclick=()=>toggle(!side.classList.contains("open"),true);
closeMenu.onclick=()=>toggle(false,true);
document.addEventListener("click",e=>{if(side.classList.contains("open")&&!side.contains(e.target)&&!menu.contains(e.target))toggle(false);});
document.addEventListener("keydown",e=>{if(e.key==="Escape"){if(side.classList.contains("open"))toggle(false,true);if(!$("pw-chat")?.hidden)closeChat();}});
function currentOrg(){const selected=$("org")?.value,requested=new URLSearchParams(location.search).get("org");return user?.organizations?.find(o=>o.id===selected)?.id||user?.organizations?.find(o=>o.id===requested)?.id||user?.organizations?.[0]?.id||"";}
function workspaceLink(path){const u=new URL(path,location.origin);const org=currentOrg();if(org)u.searchParams.set("org",org);return u.pathname+u.search;}
nav.forEach(a=>a.addEventListener("click",()=>{a.href=workspaceLink(new URL(a.href).pathname);}));
let user=null;
async function api(path,method="GET",body){
 const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});
 if(r.status===401){location.replace("/login");throw Error("Please sign in again.");}
 const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed.");return data;
}
api("/me").then(u=>{user=u;$("pw-account").textContent=u.name; if(location.pathname!=="/assistant"&&u.organizations.length)installChat();}).catch(()=>{});
let activeOrg="",current=null,busy=false,configured=false,epoch=0;
function installChat(){
 const launch=document.createElement("button");launch.className="pw-chat-launch";launch.id="pw-chat-launch";launch.type="button";launch.title="Open PipeWatch Assistant";launch.setAttribute("aria-label",launch.title);launch.setAttribute("aria-expanded","false");launch.innerHTML=svg(icons[3]);
 const panel=document.createElement("section");panel.className="pw-chat";panel.id="pw-chat";panel.hidden=true;panel.setAttribute("role","dialog");panel.setAttribute("aria-label","PipeWatch Assistant");panel.innerHTML='<div class="pw-chat-head"><strong>PipeWatch Assistant</strong><a id="pw-full" href="/assistant">Full chat ↗</a><button type="button" id="pw-chat-close" aria-label="Close assistant">✕</button></div><div class="pw-chat-controls"><label>Conversation<select id="pw-conversations" aria-label="Conversation"><option value="">New chat</option></select></label><label>Pipeline context<select id="pw-pipeline" aria-label="Pipeline context"><option value="">General questions</option></select></label></div><div class="pw-chat-log" id="pw-log" role="log" aria-live="polite"></div><p id="pw-chat-status" class="pw-chat-status" role="status"></p><form id="pw-chat-form"><label class="pw-chat-consent"><input id="pw-consent" type="checkbox"> I agree to send my prompt, recent chat and selected synthetic readings to Google Gemini.</label><div class="pw-chat-entry"><textarea id="pw-prompt" rows="2" maxlength="1500" placeholder="Ask about your pipeline…" aria-label="Message" required></textarea><button id="pw-send" type="submit" disabled>Send</button></div><p class="pw-chat-disclaimer">AI can make mistakes. Do not include real operational or private data.</p></form>';
 document.body.append(launch,panel);launch.onclick=()=>panel.hidden?openChat():closeChat();$("pw-chat-close").onclick=closeChat;
 $("pw-consent").onchange=controls;$("pw-prompt").oninput=controls;$("pw-chat-form").onsubmit=send;
 $("pw-conversations").onchange=()=>loadConversation($("pw-conversations").value);
 $("pw-full").onclick=()=>{$("pw-full").href=workspaceLink("/assistant")+(current?"&chat="+encodeURIComponent(current):"");};
 $("org")?.addEventListener("change",()=>{if(!$("pw-chat").hidden)openChat(true);else activeOrg="";});
}
function status(s){$("pw-chat-status").textContent=s;}
function controls(){if(!$("pw-send"))return;$("pw-send").disabled=busy||!configured||!$("pw-consent").checked||!$("pw-prompt").value.trim();for(const id of ["pw-conversations","pw-pipeline","pw-prompt","pw-consent"])$(id).disabled=busy;}
function post(role,content){const el=document.createElement("p");el.className=role;el.textContent=content;$("pw-log").append(el);$("pw-log").scrollTop=$("pw-log").scrollHeight;}
const base=()=>"/organizations/"+activeOrg+"/ai";
function closeChat(){const panel=$("pw-chat");if(!panel||panel.hidden)return;panel.hidden=true;$("pw-chat-launch").setAttribute("aria-expanded","false");$("pw-chat-launch").focus();}
async function listChats(token){const items=await api(base()+"/conversations");if(token!==epoch)return;const select=$("pw-conversations");select.replaceChildren(new Option("New chat",""));items.forEach(c=>select.add(new Option(c.title,c.id)));select.value=current||"";}
async function openChat(force=false){
 const org=currentOrg();if(!user.organizations.some(o=>o.id===org))return;
 $("pw-chat").hidden=false;$("pw-chat-launch").setAttribute("aria-expanded","true");
 if(activeOrg===org&&!force){$("pw-prompt").focus();return;}
 const token=++epoch;activeOrg=org;current=null;configured=false;busy=true;$("pw-consent").checked=false;$("pw-prompt").value="";$("pw-log").replaceChildren();$("pw-conversations").replaceChildren(new Option("New chat",""));$("pw-pipeline").replaceChildren(new Option("General questions",""));controls();status("Loading assistant…");
 try{
 const [config,pipes]=await Promise.all([api(base()+"/config"),api("/organizations/"+org+"/pipelines")]);if(token!==epoch)return;configured=config.configured;
 pipes.forEach(p=>$("pw-pipeline").add(new Option(p.name,p.id)));
 await listChats(token);if(token!==epoch)return;
 post("assistant","How can I help with your pipeline?");status(configured?"":"Gemini is unavailable.");
 }catch(e){if(token===epoch)status(e.message);}finally{if(token===epoch){busy=false;controls();$("pw-prompt").focus();}}
}
async function loadConversation(id){
 if(busy)return;const token=++epoch;busy=true;controls();status("Loading…");try{const chat=id?await api(base()+"/conversations/"+id):null;if(token!==epoch)return;current=id||null;$("pw-log").replaceChildren();if(chat?.messages.length)chat.messages.forEach(m=>post(m.role,m.content));else post("assistant","How can I help with your pipeline?");$("pw-consent").checked=false;status("");}catch(e){if(token===epoch){status(e.message);$("pw-conversations").value=current||"";}}finally{if(token===epoch){busy=false;controls();}}
}
async function send(e){
 e.preventDefault();if(busy||!configured||!$("pw-consent").checked)return;const question=$("pw-prompt").value.trim();if(!question)return;
 const token=epoch;busy=true;controls();status("Gemini is responding…");
 try{if(!current){const c=await api(base()+"/conversations","POST");if(token!==epoch)return;current=c.id;}
 const path=base()+"/conversations/"+current;
 $("pw-prompt").value="";post("user",question);
 const result=await api(path+"/messages","POST",{message:question,pipeline_id:$("pw-pipeline").value||null,consent:true});if(token!==epoch)return;
 post("assistant",result.message.content);status(result.generated?"":"Gemini did not generate a response.");await listChats(token);
 }catch(e){if(token===epoch){status(e.message);$("pw-prompt").value=question;try{if(current){const chat=await api(base()+"/conversations/"+current);if(token===epoch){$("pw-log").replaceChildren();chat.messages.forEach(m=>post(m.role,m.content));}}}catch{}}}
 finally{if(token===epoch){busy=false;controls();$("pw-prompt").focus();}}
}
})();
