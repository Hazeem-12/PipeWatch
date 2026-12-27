"use strict";
fetch("/api/v2/me",{credentials:"same-origin"}).then(r=>{if(r.ok){const a=document.getElementById("home-login");a.href="/dashboard";a.textContent="Dashboard →";document.getElementById("launch").href="/dashboard";}}).catch(()=>{});
