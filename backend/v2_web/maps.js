"use strict";
const $=id=>document.getElementById(id);
const state={org:null,items:[],selected:null,draft:null,map:null,ready:false,busy:false,serial:0,sim:null,simTimer:null,simBusy:false,simEpoch:0};
const requested=new URLSearchParams(location.search);
let requestedPipeline=requested.get("pipeline");
let alertBusy=false,alertPending=false;
async function refreshAlerts(){
  if(!state.org||document.hidden)return;
  if(alertBusy){alertPending=true;return;}
  const org=state.org.id;alertBusy=true;
  try{
    const data=await api("/organizations/"+org+"/notifications/unread");
    if(state.org?.id!==org)return;
    const badge=$("notification-badge");badge.hidden=!data.unread;badge.textContent=data.unread>99?"99+":String(data.unread);
    $("notification-link").setAttribute("aria-label","Alerts, "+data.unread+" unread");
  }catch{}finally{alertBusy=false;if(alertPending){alertPending=false;refreshAlerts();}}
}
function updateSimulation(data){
  const previous=new Set(state.sim?.incidents.map(x=>x.id)||[]);
  state.sim=data;
  if(data.incidents.some(x=>!previous.has(x.id)))refreshAlerts();
}
setInterval(refreshAlerts,20000);
const empty=()=>({type:"FeatureCollection",features:[]});
function notice(text,error=false){$("notice").textContent=text;$("notice").classList.toggle("error",error);}
function mapMessage(text){$("map-status").hidden=!text;$("map-status").textContent=text||"";}
async function api(path,method="GET",body){
  const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});
  if(r.status===401){location.assign("/");throw new Error("Sign in first.");}
  const data=await r.json();if(!r.ok)throw new Error(typeof data.detail==="string"?data.detail:"Check the entered data and route points.");return data;
}
const endpoint=(id="")=>"/organizations/"+state.org.id+"/pipelines"+(id?"/"+id:"");
function controllable(){return state.org&&["admin","engineer","operator"].includes(state.org.role);}
function editable(){return state.org&&["admin","engineer"].includes(state.org.role);}
function roundCoord(x){return Math.round(x*1e6)/1e6;}
function stationAt(i,points){return points.length>1&&(i===0||i===points.length-1)||points[i].station;}
function routePoints(){return state.draft?state.draft.points:state.selected?state.selected.route.coordinates.map((p,i)=>({lon:p[0],lat:p[1],station:state.selected.stations.some(s=>s.vertex_index===i),name:state.selected.stations.find(s=>s.vertex_index===i)?.name||""})):[];}
function km(points){let n=0;for(let i=1;i<points.length;i++){const a=points[i-1],b=points[i],rad=Math.PI/180,dlat=(b.lat-a.lat)*rad,dlon=(b.lon-a.lon)*rad,x=Math.sin(dlat/2)**2+Math.cos(a.lat*rad)*Math.cos(b.lat*rad)*Math.sin(dlon/2)**2;n+=6371*2*Math.asin(Math.sqrt(Math.min(1,x)));}return n;}
function metrics(){
  const p=routePoints();const count=p.filter((_,i)=>stationAt(i,p)).length;
  $("length").textContent=p.length>1?((state.draft?"≈ ":"")+(state.draft?km(p):state.selected.length_km).toFixed(2)+" km"):"—";
  $("station-count").textContent=count;$("sections").textContent=Math.max(0,count-1);$("fit").disabled=!p.length||!state.ready;
}
function tooltipText(text){const el=document.createElement("span");el.textContent=text;return el;}
function renderMap(){
  metrics();if(!state.ready)return;
  const points=routePoints(),coords=points.map(p=>[p.lat,p.lon]);
  state.overlay.clearLayers();
  if(coords.length>1){
    L.polyline(coords,{color:"#fff",weight:9,opacity:1,interactive:false}).addTo(state.overlay);
    L.polyline(coords,{color:"#096c58",weight:5,opacity:1,interactive:false}).addTo(state.overlay);
    if(!state.draft&&state.sim){
      const stations=state.selected.stations;
      for(const item of state.sim.sections){
        if(!["suspected","confirmed"].includes(item.status))continue;
        const a=stations[item.section_no-1]?.vertex_index,b=stations[item.section_no]?.vertex_index;
        if(a==null||b==null)continue;
        const color=item.status==="confirmed"?"#c12b3c":"#db8a12";
        const section=L.polyline(coords.slice(a,b+1),{color,weight:8,opacity:1,interactive:true}).addTo(state.overlay);
        section.bindTooltip(tooltipText("Section "+item.section_no+" · "+item.status+" · "+item.flow_loss_pct.toFixed(1)+"% flow loss"));
      }
    }
  }
  let seq=0;points.forEach((p,i)=>{
    const station=stationAt(i,points);if(station)seq++;
    const marker=L.circleMarker([p.lat,p.lon],{radius:station?7:4,color:station?"#fff":"#487f70",weight:2.5,fillColor:station?"#163e36":"#fff",fillOpacity:1,interactive:!state.draft});
    marker.addTo(state.overlay);
    if(!state.draft&&station){const r=state.sim?.readings.find(x=>x.sequence_no===seq);marker.bindTooltip(tooltipText((p.name||"Station "+seq)+(r?" · "+r.flow_m3_h.toFixed(1)+" m³/h · "+r.pressure_bar.toFixed(2)+" bar":"")));}
  });
}
async function basemap(map){
  try{
    const response=await fetch("https://tiles.openfreemap.org/planet",{credentials:"omit",referrerPolicy:"no-referrer"});
    if(!response.ok)throw new Error("Tile metadata unavailable");
    const json=await response.json(),url=json.tiles?.[0];
    if(typeof url!=="string"||!/^https:\/\/tiles\.openfreemap\.org\/planet\/[A-Za-z0-9_-]+\/\{z\}\/\{x\}\/\{y\}\.pbf$/.test(url))throw new Error("Unexpected tile URL");
    const P=protomapsL,poly=(dataLayer,fill)=>({dataLayer,filter:(_,f)=>f.geomType===3,symbolizer:new P.PolygonSymbolizer({fill})});
    const line=(dataLayer,color,width,minimum=0)=>({dataLayer,minzoom:minimum,filter:(_,f)=>f.geomType===2,symbolizer:new P.LineSymbolizer({color,width})});
    const labels=(dataLayer,minzoom,filter,options={})=>({dataLayer,minzoom,filter,symbolizer:new P.CenteredTextSymbolizer({labelProps:["name:en","name"],fontFamily:"sans-serif",fontSize:12,fill:"#39554d",stroke:"#fff",width:2,...options})});
    const layer=P.leafletLayer({
      url,maxDataZoom:14,noWrap:true,maxZoom:19,backgroundColor:"#edf0e7",
      devicePixelRatio:Math.min(window.devicePixelRatio||1,1.5),
      attribution:'<a href="https://openfreemap.org/">OpenFreeMap</a> · © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · © OpenMapTiles',
      paintRules:[
        poly("landcover","#dce8ce"),poly("landuse","#e4e9d7"),poly("park","#c9e5c9"),
        poly("water","#a7d2df"),line("waterway","#a7d2df",1.4,7),
        line("boundary","#a1aaa4",1,2),line("transportation","#d9c6a0",2.8,5),
        line("transportation","#ffffff",1.8,8),poly("building","#d1d8ce")
      ],
      labelRules:[
        labels("place",2,(_,f)=>f.geomType===1&&["country","state","city","town","village","suburb"].includes(f.props.class),{fontWeight:600,fontSize:z=>z<7?12:13}),
        labels("water_name",6,(_,f)=>f.geomType===1,{fill:"#4b879e",fontSize:11})
      ]
    });
    layer.on("tileerror",()=>{mapMessage("Some map tiles are unavailable. Drawing and coordinate entry still work.");});
    layer.on("load",()=>{mapMessage("");});
    layer.addTo(map);
    mapMessage("");
  }catch{mapMessage("Basemap unavailable. You can still draw routes or enter coordinates.");}
}
function initMap(){
  if(!window.L||!window.protomapsL){mapMessage("Map renderer unavailable. You can still enter coordinates manually.");return;}
  try{
    const map=L.map("map",{preferCanvas:true,minZoom:2,maxZoom:19,worldCopyJump:false,maxBounds:[[-85,-180],[85,180]],maxBoundsViscosity:.9}).setView([9,8],5);
    state.map=map;state.overlay=L.layerGroup().addTo(map);state.ready=true;
    map.on("click",e=>{if(state.draft)addPoint(e.latlng.lat,e.latlng.lng);});
    renderMap();if(state.selected)fitRoute();
    basemap(map);
  }catch{mapMessage("Map renderer unavailable. Coordinate entry still works.");}
}
function fitRoute(){
  if(!state.ready)return;const p=routePoints();if(!p.length)return;
  if(p.length===1){state.map.setView([p[0].lat,p[0].lon],12);return;}
  state.map.fitBounds(L.latLngBounds(p.map(x=>[x.lat,x.lon])),{padding:[78,78],maxZoom:17,animate:true});
}
function renderList(){
  const list=$("pipeline-list");list.replaceChildren();
  $("list-status").textContent=state.items.length?state.items.length+" saved pipeline"+(state.items.length===1?"":"s"):"No pipelines yet. Draw a new route or load a sample.";
  for(const p of state.items){const btn=document.createElement("button"),name=document.createElement("strong"),meta=document.createElement("span");btn.className="pipeline-card";btn.setAttribute("aria-pressed",String(state.selected?.id===p.id));name.textContent=p.name;meta.textContent=p.station_count+" stations · "+Number(p.length_km).toFixed(2)+" km";btn.append(name,meta);btn.onclick=()=>openPipeline(p.id);list.append(btn);}
}
async function loadOrg(org){
  stopSimulationView();state.serial++;state.org=org;$("notification-link").href="/notifications?org="+encodeURIComponent(org.id);$("notification-badge").hidden=true;refreshAlerts();state.items=[];state.selected=null;state.draft=null;renderList();renderView();
  $("new").disabled=$("example").disabled=true;const serial=state.serial;
  try{const items=await api(endpoint());if(serial!==state.serial)return;state.items=items;renderList();if(items.length)await openPipeline(items.find(p=>p.id===requestedPipeline)?.id||items[0].id);requestedPipeline=null;}
  catch(e){if(serial===state.serial)notice(e.message,true);}finally{if(state.org?.id===org.id){$("new").disabled=$("example").disabled=!editable();}}
}
async function openPipeline(id){
  if(state.busy)return;if(state.draft&&!confirm("Discard unsaved route changes?"))return;
  stopSimulationView();const serial=++state.serial;try{const p=await api(endpoint(id));if(serial!==state.serial)return;state.selected=p;state.draft=null;renderList();renderView();fitRoute();notice("");loadSimulation();}catch(e){notice(e.message,true);}
}
function renderView(){
  $("editor").hidden=!state.draft;$("details").hidden=!!state.draft||!state.selected;
  $("map-title").textContent=state.draft?state.draft.name||"New pipeline":state.selected?.name||"Your network";
  $("map-subtitle").textContent=state.draft?"Draw and review the route before saving.":state.selected?.description||"Choose a pipeline or create a new route.";
  $("edit").hidden=!editable()||!!state.sim?.initialized;
  const rows=$("station-rows");rows.replaceChildren();
  if(state.selected&&!state.draft){for(const s of state.selected.stations){const tr=document.createElement("tr");for(const v of [s.name,s.station_code,s.latitude.toFixed(6),s.longitude.toFixed(6),...readingCells(s)]){const td=document.createElement("td");td.textContent=v;tr.append(td);}rows.append(tr);}}
  if(state.ready){state.map.getContainer().style.cursor=state.draft?"crosshair":"";if(state.draft)mapMessage("Click anywhere on the map to add route points.");}
  renderMap();renderSimulation();
}
function startDraft(sample=false,existing=false){
  if(!editable()||state.busy)return;if(state.draft&&!confirm("Discard unsaved route changes?"))return;
  const p=existing?state.selected:null;stopSimulationView();
  // Fictional route for learning, not a real pipeline location.
  const samplePoints=[[3.82,7.32],[3.86,7.35],[3.9,7.38],[3.94,7.41],[3.98,7.45]];
  state.draft={id:p?.id||null,revision:p?.updated_at,requiredCount:p?.stations.length||null,name:p?.name||(sample?"Sample training pipeline":""),description:p?.description||(sample?"Illustrative fictional route. No real petroleum assets.":""),points:p?routePoints().map(x=>({...x})):sample?samplePoints.map(([lon,lat],i)=>({lon,lat,station:true,name:"Station "+(i+1)})):[]};
  $("name").value=state.draft.name;$("description").value=state.draft.description;$("editor-title").textContent=p?"Edit route":"New pipeline";$("edit-note").textContent=p?"For an existing pipeline, keep the same number of stations. Routes with monitoring data are locked.":"Up to 100 route points and 20 stations.";
  renderVertices();renderView();if(sample||p)fitRoute();$("name").focus();notice("");
}
function addPoint(lat,lon){
  if(!state.draft||state.busy)return;
  lat=roundCoord(lat);lon=roundCoord(lon);
  if(!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>85||Math.abs(lon)>180){notice("Enter valid latitude and longitude.",true);return;}
  const p=state.draft.points;if(p.length>=100||p.some(v=>v.lat===lat&&v.lon===lon)){notice("Use distinct points, with at most 100 points per route.",true);return;}
  p.push({lat,lon,station:p.length===0,name:""});renderVertices();renderMap();notice("");
}
function renderVertices(){
  const p=state.draft.points,host=$("vertices");host.replaceChildren();$("point-count").textContent=p.length;$("undo").disabled=!p.length;
  p.forEach((point,i)=>{
    const card=document.createElement("div");card.className="vertex";const title=document.createElement("div");title.className="vertex-title";title.textContent="Point "+(i+1);card.append(title);
    const coords=document.createElement("div");coords.className="coordinate-edit";
    for(const [key,label,min,max] of [["lat","Latitude",-85,85],["lon","Longitude",-180,180]]){
      const l=document.createElement("label"),input=document.createElement("input");l.textContent=label;input.type="number";input.step="any";input.min=min;input.max=max;input.required=true;input.value=point[key];input.setAttribute("aria-label",label+" of point "+(i+1));input.addEventListener("change",()=>{const v=Number(input.value);if(input.value!==""&&Number.isFinite(v)&&v>=min&&v<=max){point[key]=roundCoord(v);renderMap();}else{input.value=point[key];notice("Coordinate is outside valid bounds.",true);}});l.append(input);coords.append(l);
    }card.append(coords);
    const l=document.createElement("label");l.className="check";const checkbox=document.createElement("input");checkbox.type="checkbox";checkbox.checked=stationAt(i,p);checkbox.disabled=i===0||i===p.length-1;checkbox.onchange=()=>{point.station=checkbox.checked;renderVertices();renderMap();};l.append(checkbox,document.createTextNode(checkbox.disabled?"Endpoint station":"Monitoring station"));card.append(l);
    if(stationAt(i,p)){const nameLabel=document.createElement("label"),input=document.createElement("input");nameLabel.textContent="Station name";input.maxLength=100;input.placeholder="Automatic station name";input.value=point.name;input.oninput=()=>{point.name=input.value;};nameLabel.append(input);card.append(nameLabel);}
    host.append(card);
  });
}
async function save(e){
  e.preventDefault();if(state.busy||!state.draft)return;
  const d=state.draft,p=d.points;
  if(p.length<2){notice("Add at least two route points.",true);return;}
  const stations=p.flatMap((v,i)=>stationAt(i,p)?[{vertex_index:i,name:v.name.trim()}]:[]).map((s,i)=>({...s,name:s.name||"Station "+(i+1)}));
  if(stations.length>20||d.requiredCount&&stations.length!==d.requiredCount){notice(d.requiredCount?"Keep the existing "+d.requiredCount+" stations.":"A route supports up to 20 stations.",true);return;}
  if(new Set(p.map(v=>v.lon+","+v.lat)).size!==p.length){notice("Each route point must be distinct.",true);return;}
  const payload={name:$("name").value,description:$("description").value,coordinates:p.map(v=>[v.lon,v.lat]),stations};
  if(d.id)payload.revision=d.revision;
  state.busy=true;$("save").disabled=true;$("org").disabled=true;
  try{const data=await api(endpoint(d.id||""),d.id?"PUT":"POST",payload);stopSimulationView();state.selected=data;state.draft=null;const summary={...data,station_count:data.stations.length};state.items=state.items.some(x=>x.id===data.id)?state.items.map(x=>x.id===data.id?summary:x):[...state.items,summary];renderList();renderView();fitRoute();notice("Pipeline saved to your private workspace.");loadSimulation();}
  catch(e){notice(e.message,true);}
  finally{state.busy=false;$("save").disabled=false;$("org").disabled=false;}
}
function readingCells(s){
  const r=state.sim?.readings.find(x=>x.station_id===s.id);
  return r?[r.flow_m3_h.toFixed(2),r.pressure_bar.toFixed(2),r.temperature_c.toFixed(1)]:["—","—","—"];
}
function stopSimulationView(){
  clearTimeout(state.simTimer);state.simTimer=null;state.sim=null;state.simEpoch++;state.simBusy=false;
}
function simPath(){return endpoint(state.selected.id)+"/simulation";}
function textCell(tr,val){const td=document.createElement("td");td.textContent=val;tr.append(td);return td;}
function renderSimulation(){
  const visible=!!state.selected&&!state.draft;
  $("sim-panel").hidden=!visible;$("sim-detail").hidden=!visible;$("incident-panel").hidden=!visible;
  $("monitor-status").textContent=state.draft||!state.selected?"Not started":state.sim?.running?"Simulating":state.sim?.initialized?"Paused":"Not started";
  if(!visible)return;
  const s=state.sim,can=controllable()&&!state.simBusy&&!!s;
  $("sim-start").disabled=!can||s.running;
  $("sim-pause").disabled=!can||!s.running;
  $("sim-section").disabled=!can||!s.running||s.fault!==null;
  $("sim-inject").disabled=!can||!s.running||s.fault!==null;
  $("sim-clear").disabled=!can||s.fault===null;
  $("sim-start").textContent=s?.initialized?"Resume simulation":"Start simulation";
  $("sim-badge").textContent=s?.running?"Running":s?.initialized?"Paused":"Ready";
  $("sim-badge").classList.toggle("running",!!s?.running);
  $("sim-info").textContent=s?.running?"Server samples approximately every 2 seconds while this map is open. Simulation only.":s?.pause_reason==="run_limit"?"Run limit reached. Resume to continue the free-tier simulation.":s?.pause_reason==="idle"?"Paused after inactivity. Resume when ready.":"Synthetic sensor readings only. No real equipment is connected.";
  if(!s){$("sim-alert").textContent="Loading simulation…";return;}
  const previous=$("sim-section").value;
  $("sim-section").replaceChildren();
  for(const item of s.sections){const option=document.createElement("option");option.value=item.section_no;option.textContent="Section "+item.section_no+" · "+item.upstream+" → "+item.downstream;$("sim-section").append(option);}
  if(s.sections.some(x=>String(x.section_no)===previous))$("sim-section").value=previous;
  const confirmed=s.sections.find(x=>x.status==="confirmed"),suspected=s.sections.find(x=>x.status==="suspected");
  const alert=$("sim-alert");alert.className="sim-alert"+(confirmed?" alert-confirmed":suspected?" alert-suspected":"");
  alert.textContent=confirmed?"Confirmed simulated leak: section "+confirmed.section_no+" · "+confirmed.flow_loss_pct.toFixed(1)+"% flow loss":suspected?"Suspected simulated leak: section "+suspected.section_no+" · "+suspected.streak+"/3 consecutive readings":s.fault!==null?"Simulated fault injected. Waiting for the next reading.":s.initialized?"Latest readings: no leak detected.":"Start the simulation to view sensor readings.";
  if(!s.running&&s.initialized)alert.textContent+=" (Last recorded state; paused.)";
  $("sample-time").textContent=s.last_sample_at?"Last sample "+new Date(s.last_sample_at).toLocaleTimeString():"No samples yet";
  const sectionRows=$("section-rows");sectionRows.replaceChildren();
  for(const x of s.sections){const tr=document.createElement("tr");textCell(tr,"Section "+x.section_no+" · "+x.upstream+" → "+x.downstream);const td=textCell(tr,x.status);td.className="section-status "+x.status;textCell(tr,x.flow_loss_pct==null?"—":x.flow_loss_pct.toFixed(2)+"%");textCell(tr,x.pressure_deficit_bar==null?"—":x.pressure_deficit_bar.toFixed(2)+" bar");textCell(tr,x.streak+" / 3");sectionRows.append(tr);}
  const list=$("incident-list");list.replaceChildren();const open=s.incidents.filter(x=>x.state!=="resolved").length;$("incident-count").textContent=open+" open · "+s.incidents.length+" recent";
  if(!s.incidents.length){const p=document.createElement("p");p.className="subtle";p.textContent="No confirmed simulated incidents yet.";list.append(p);}
  for(const x of s.incidents){
    const row=document.createElement("div");row.className="incident-card";
    const col=document.createElement("div"),title=document.createElement("strong"),meta=document.createElement("p"),time=document.createElement("p");
    title.textContent="Section "+x.section_no+" · "+(x.state==="resolved"?"Resolved":"Confirmed leak");
    meta.textContent=x.flow_loss_pct.toFixed(2)+"% flow loss · "+x.pressure_deficit_bar.toFixed(2)+" bar deficit · "+x.estimated_loss_m3.toFixed(3)+" m³ estimated loss";
    time.textContent=new Date(x.detected_at).toLocaleString()+" · Simulation";meta.className=time.className="subtle";col.append(title,meta,time);row.append(col);
    if(x.state!=="resolved"){const btn=document.createElement("button");btn.className="secondary";btn.textContent="Resolve";btn.disabled=!can||s.fault===x.section_no;btn.onclick=()=>simAction("/incidents/"+x.id+"/resolve",null,true);row.append(btn);}
    list.append(row);
  }
}
function scheduleSimulation(){
  clearTimeout(state.simTimer);state.simTimer=null;
  if(!state.selected||state.draft||document.hidden||!state.sim?.running||state.simBusy)return;
  const delay=controllable()?2200:5000;
  state.simTimer=setTimeout(()=>loadSimulation(controllable()),delay);
}
async function loadSimulation(tick=false){
  if(!state.selected||state.draft||state.simBusy)return;
  const epoch=state.simEpoch;state.simBusy=true;
  try{
    const data=await api(simPath()+(tick?"/tick":""),tick?"POST":"GET");
    if(epoch!==state.simEpoch)return;updateSimulation(data);
  }catch(e){if(epoch===state.simEpoch)notice("Simulation: "+e.message,true);}
  finally{if(epoch===state.simEpoch){state.simBusy=false;renderView();scheduleSimulation();}}
}
async function simAction(action,body,incident=false){
  if(state.simBusy||!state.selected||state.draft)return;
  clearTimeout(state.simTimer);const epoch=state.simEpoch;state.simBusy=true;renderSimulation();
  try{const path=incident?endpoint(state.selected.id)+action:simPath()+action;const data=await api(path,"POST",body);if(epoch!==state.simEpoch)return;updateSimulation(data);notice("");}
  catch(e){if(epoch===state.simEpoch)notice(e.message,true);}
  finally{if(epoch===state.simEpoch){state.simBusy=false;renderView();scheduleSimulation();}}
}
$("sim-start").onclick=()=>simAction("/start");
$("sim-pause").onclick=()=>simAction("/pause");
$("sim-inject").onclick=()=>simAction("/leak",{section:Number($("sim-section").value)});
$("sim-clear").onclick=()=>simAction("/clear");
document.addEventListener("visibilitychange",()=>{if(document.hidden){clearTimeout(state.simTimer);}else {refreshAlerts();if(state.selected&&!state.draft)loadSimulation();}});
$("new").onclick=()=>startDraft();$("example").onclick=()=>startDraft(true);$("edit").onclick=()=>startDraft(false,true);
$("cancel").onclick=()=>{if(state.busy)return;state.draft=null;renderView();fitRoute();notice("");loadSimulation();};
$("add-coordinate").onclick=()=>{if(!$("lat").value||!$("lon").value){notice("Enter both coordinates.",true);return;}addPoint(Number($("lat").value),Number($("lon").value));$("lat").value=$("lon").value="";};
$("undo").onclick=()=>{if(state.draft&&!state.busy){state.draft.points.pop();renderVertices();renderMap();}};
$("fit").onclick=fitRoute;$("pipeline-form").onsubmit=save;
$("name").oninput=()=>{if(state.draft){state.draft.name=$("name").value;$("map-title").textContent=state.draft.name||"New pipeline";}};
$("signout").onclick=async()=>{try{await api("/auth/logout","POST");location.assign("/");}catch(e){notice(e.message,true);}};
(async()=>{try{const user=await api("/me");initMap();const orgs=user.organizations;$("org").replaceChildren();for(const org of orgs){const opt=document.createElement("option");opt.value=org.id;opt.textContent=org.name;$("org").append(opt);}$("org").disabled=!orgs.length;$("org").onchange=()=>{if(state.draft&&!confirm("Discard unsaved route changes?")){$("org").value=state.org.id;return;}loadOrg(orgs.find(o=>o.id===$("org").value));};if(orgs.length){const org=orgs.find(o=>o.id===requested.get("org"))||orgs[0];$("org").value=org.id;await loadOrg(org);}else notice("No workspace available.",true);}
catch(e){notice(e.message,true);}})();
