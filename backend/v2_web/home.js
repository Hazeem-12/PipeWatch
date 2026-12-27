"use strict";
const menu=document.getElementById("home-menu"),nav=document.getElementById("home-nav");
function toggle(open){nav.classList.toggle("open",open);menu.setAttribute("aria-expanded",String(open));menu.setAttribute("aria-label",open?"Close navigation":"Open navigation");}
menu.addEventListener("click",()=>toggle(!nav.classList.contains("open")));
nav.querySelectorAll("a").forEach(a=>a.addEventListener("click",()=>toggle(false)));
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&nav.classList.contains("open")){toggle(false);menu.focus();}});
document.addEventListener("click",e=>{if(nav.classList.contains("open")&&!nav.contains(e.target)&&!menu.contains(e.target))toggle(false);});
matchMedia("(min-width:761px)").addEventListener("change",()=>toggle(false));
fetch("/api/v2/me",{credentials:"same-origin"}).then(r=>{if(r.ok){const a=document.getElementById("home-login");a.href="/dashboard";a.textContent="Dashboard →";for(const id of ["launch","preview-launch","get-started"])document.getElementById(id).href="/dashboard";}}).catch(()=>{});
