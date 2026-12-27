"use strict";
(()=>{
const $=id=>document.getElementById(id);
let me=null;
function status(s,error=false){$("settings-status").textContent=s;$("settings-status").classList.toggle("error",error);}
async function api(path,method="GET",body){const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});if(r.status===401){location.replace("/login");throw Error("Please sign in.");}const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed.");return data;}
function showOrg(){const org=me.organizations.find(o=>o.id===$("org").value);$("workspace-name").value=org?.name||"";$("workspace-name").disabled=org?.role!=="admin";$("save-workspace").disabled=org?.role!=="admin";$("workspace-role").textContent=org?"Your role: "+org.role:"Create a workspace to begin.";$("settings-notifications").href="/notifications"+(org?"?org="+encodeURIComponent(org.id):"");}
function draw(u,selected){me=u;$("profile-name").value=u.name;$("profile-email").value=u.email;$("auth-type").textContent=u.has_password?"Email and password account.":"This account uses Google sign in. Manage its password in your Google account.";$("password-form").hidden=!u.has_password;$("org").replaceChildren();u.organizations.forEach(o=>$("org").add(new Option(o.name,o.id)));if(u.organizations.some(o=>o.id===selected))$("org").value=selected;showOrg();$("settings-content").hidden=false;window.dispatchEvent(new CustomEvent("pw-identity-updated",{detail:u}));}
$("org").onchange=showOrg;
async function run(e,fn){e.preventDefault();const b=e.currentTarget.querySelector("button[type=submit]");b.disabled=true;status("");try{await fn();}catch(err){status(err.message,true);}finally{b.disabled=false;showOrg();}}
$("profile-form").onsubmit=e=>run(e,async()=>{const u=await api("/account/profile","PATCH",{name:$("profile-name").value});draw({...u,has_password:me.has_password},$("org").value);status("Profile saved.");});
$("workspace-form").onsubmit=e=>run(e,async()=>{const id=$("org").value;const org=await api("/organizations/"+id,"PATCH",{name:$("workspace-name").value});me.organizations=me.organizations.map(o=>o.id===id?org:o);draw(me,id);status("Workspace saved.");});
$("create-form").onsubmit=e=>run(e,async()=>{const org=await api("/organizations","POST",{name:$("new-workspace").value});me.organizations.push(org);$("new-workspace").value="";draw(me,org.id);status("Workspace created.");});
$("password-form").onsubmit=e=>run(e,async()=>{if($("new-password").value!==$("confirm-password").value)throw Error("Passwords do not match.");await api("/account/password","POST",{current_password:$("current-password").value,password:$("new-password").value});$("password-form").reset();status("Password updated. Other sessions were signed out.");});
$("signout").onclick=async()=>{try{await api("/auth/logout","POST");location.replace("/");}catch(e){status(e.message,true);}};
api("/account/settings").then(u=>{draw(u,new URLSearchParams(location.search).get("org"));status("");}).catch(e=>status(e.message,true));
})();
