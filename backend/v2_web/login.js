"use strict";
const $=id=>document.getElementById(id);
let creating=new URLSearchParams(location.search).get("register")==="1";
const messages={existing:"This email already has a password account. Please sign in using your existing password.",failed:"Google login could not be verified. Try again.",cancelled:"Google sign in was cancelled.",unavailable:"Google sign in is temporarily unavailable."};
const auth=new URLSearchParams(location.search).get("auth");
if(auth){$("message").textContent=messages[auth]||"";history.replaceState(null,"","/login");}
async function api(path,method="GET",body){
  const response=await fetch("/api/v2"+path,{method,headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined,credentials:"same-origin"});
  const data=await response.json();
  if(!response.ok)throw new Error(typeof data.detail==="string"?data.detail:"Something went wrong.");
  return data;
}
function showUser(user){
  if(user.organizations.length){location.replace("/dashboard");return;}
  $("signed-out").hidden=true;$("signed-in").hidden=false;
  $("heading").textContent="Welcome, "+user.name;$("message").textContent="";
  $("profile").textContent=user.email;$("organizations").replaceChildren();
  for(const org of user.organizations){const li=document.createElement("li");li.textContent=org.name+" — "+org.role;$("organizations").append(li);}
}
function showForm(){
  $("signed-out").hidden=false;$("signed-in").hidden=true;
  $("heading").textContent=creating?"Create your account":"Welcome back";
  $("name-label").hidden=$("org-label").hidden=!creating;
  $("name").required=$("organization").required=creating;
  $("password").minLength=creating?10:1;
  $("password").autocomplete=creating?"new-password":"current-password";
  $("submit").textContent=creating?"Create account":"Sign in";
  $("switch").textContent=creating?"Already have an account? Sign in":"Create an account";
}
$("switch").onclick=()=>{creating=!creating;$("message").textContent="";showForm();};
$("login-form").onsubmit=async e=>{
  e.preventDefault();$("submit").disabled=true;$("message").textContent="";
  const data={email:$("email").value,password:$("password").value};
  if(creating){data.name=$("name").value;data.organization=$("organization").value;}
  try{showUser(await api(creating?"/auth/register":"/auth/login","POST",data));$("password").value="";}
  catch(err){$("message").textContent=err.message;}
  finally{$("submit").disabled=false;}
};
$("logout").onclick=async()=>{try{await api("/auth/logout","POST");creating=false;showForm();}catch(err){$("message").textContent=err.message;}};
api("/auth/config").then(v=>{$("google").hidden=!v.google_enabled;$("google-note").hidden=v.google_enabled;}).catch(()=>{$("google-note").hidden=false;});
showForm();
api("/me").then(showUser).catch(()=>{});
