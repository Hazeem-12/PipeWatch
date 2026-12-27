"use strict";
const $=id=>document.getElementById(id);
const params=new URLSearchParams(location.search);
let mode=params.has("reset")?"reset":params.get("forgot")==="1"?"recovery":params.get("register")==="1"?"register":"signin";
const resetToken=params.get("reset")||"";
const messages={existing:"This email already has a password account. Please sign in using your existing password.",failed:"Google login could not be verified. Try again.",cancelled:"Google sign in was cancelled.",unavailable:"Google sign in is temporarily unavailable."};
const callback=params.get("auth");
if(callback||resetToken)history.replaceState(null,"","/login");
function message(text,error=false){$("message").textContent=text;$("message").hidden=!text;$("message").classList.toggle("error",error);}
async function api(path,method="GET",body){
 const r=await fetch("/api/v2"+path,{method,headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined,credentials:"same-origin"});
 const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Something went wrong.");return data;
}
function showUser(user){
 if(user.organizations.length){location.replace("/dashboard");return;}
 mode="setup";render();
}
function render(){
 const creating=mode==="register";
 $("auth-layout").className="desktop "+(creating?"register":"signin");
 for(const id of ["signed-out","recovery","reset","workspace-setup"])$(id).hidden=true;
 $("heading").textContent={signin:"Welcome back",register:"Create your account",recovery:"Reset your password",reset:"Choose a new password",setup:"Create your workspace"}[mode];
 $("description").textContent={signin:"Sign in to your PipeWatch workspace.",register:"Set up your private PipeWatch workspace.",recovery:"Request a secure password reset link.",reset:"Choose a new password for your PipeWatch account.",setup:"Set up your private PipeWatch workspace."}[mode];
 if(mode==="setup"){$("workspace-setup").hidden=false;return;}
 if(mode==="recovery"||mode==="reset"){$(mode).hidden=false;return;}
 $("signed-out").hidden=false;
 for(const id of ["name-label","org-label","confirm-label","password-hint"])$(id).hidden=!creating;
 for(const id of ["name","organization","confirm"])$(id).required=creating;
 $("password").minLength=creating?10:1;$("password").autocomplete=creating?"new-password":"current-password";
 $("password").placeholder=creating?"Create a password":"Enter your password";
 $("forgot-link").hidden=creating;
 $("submit").textContent=creating?"Create account":"Sign in";
 $("google-text").textContent=creating?"Sign up with Google":"Continue with Google";
 $("switch-prompt").replaceChildren(document.createTextNode(creating?"Already have an account? ":"New to PipeWatch? "));
 const link=document.createElement("a");link.id="switch";link.href=creating?"/login":"/login?register=1";link.textContent=creating?"Sign in":"Create an account";$("switch-prompt").append(link);
}
document.querySelectorAll("[data-password]").forEach(b=>b.addEventListener("click",()=>{const field=$(b.dataset.password);const visible=field.type==="password";field.type=visible?"text":"password";b.setAttribute("aria-pressed",String(visible));b.setAttribute("aria-label",visible?"Hide password":"Show password");}));
$("login-form").onsubmit=async e=>{
 e.preventDefault();message("");
 const creating=mode==="register",password=$("password").value;
 if(creating&&password!==$("confirm").value){message("Passwords do not match.",true);$("confirm").focus();return;}
 $("submit").disabled=true;
 const data={email:$("email").value,password};if(creating){data.name=$("name").value;data.organization=$("organization").value;}
 try{showUser(await api(creating?"/auth/register":"/auth/login","POST",data));$("password").value="";$("confirm").value="";}
 catch(err){message(err.message,true);}finally{$("submit").disabled=false;}
};
$("recovery-form").onsubmit=async e=>{e.preventDefault();$("recovery-submit").disabled=true;message("");try{await api("/auth/password-reset/request","POST",{email:$("recovery-email").value});message("If this address is eligible, a reset link will be sent. Check your inbox.");}catch(err){message(err.message,true);}finally{$("recovery-submit").disabled=false;}};
$("reset-form").onsubmit=async e=>{e.preventDefault();message("");if($("reset-password").value.length<10){message("Use at least 10 characters.",true);return;}if($("reset-password").value!==$("reset-confirm").value){message("Passwords do not match.",true);return;}$("reset-submit").disabled=true;try{await api("/auth/password-reset/confirm","POST",{token:resetToken,password:$("reset-password").value});$("reset-form").reset();mode="signin";render();message("Password updated. Sign in using your new password.");}catch(err){message(err.message,true);}finally{$("reset-submit").disabled=false;}};
$("setup-form").onsubmit=async e=>{e.preventDefault();try{await api("/organizations","POST",{name:$("setup-name").value});location.replace("/dashboard");}catch(err){message(err.message,true);}};
$("logout").onclick=async()=>{try{await api("/auth/logout","POST");location.replace("/login");}catch(err){message(err.message,true);}};
render();
if(callback&&messages[callback])message(messages[callback],true);
api("/auth/config").then(v=>{
 $("google").hidden=!v.google_enabled;$("divider").hidden=!v.google_enabled;$("google-note").hidden=v.google_enabled;
 $("recovery-submit").disabled=!v.password_reset_enabled;$("recovery-form").hidden=!v.password_reset_enabled;
 $("recovery-note").textContent=v.password_reset_enabled?"A reset link is sent only for eligible accounts.":"Email password recovery is not available yet. If you created an account with Google, return to sign in and continue with Google.";
}).catch(()=>{$("google-note").hidden=false;$("recovery-form").hidden=true;$("recovery-note").textContent="Password recovery is temporarily unavailable.";});
if(mode!=="recovery"&&mode!=="reset")api("/me").then(showUser).catch(()=>{});
