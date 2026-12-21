"use strict";
const $=id=>document.getElementById(id);
const state={org:null,items:[],selected:null,draft:null,map:null,ready:false,busy:false,serial:0};
const empty=()=>({type:"FeatureCollection",features:[]});
function notice(text,error=false){$("notice").textContent=text;$("notice").classList.toggle("error",error);}
function mapMessage(text){$("map-status").hidden=!text;$("map-status").textContent=text||"";}
async function api(path,method="GET",body){
  const r=await fetch("/api/v2"+path,{method,credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});
  if(r.status===401){location.assign("/");throw new Error("Sign in first.");}
  const data=await r.json();if(!r.ok)throw new Error(typeof data.detail==="string"?data.detail:"Check the entered data and route points.");return data;
}
const endpoint=(id="")=>"/organizations/"+state.org.id+"/pipelines"+(id?"/"+id:"");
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
function renderMap(){
  metrics();if(!state.ready)return;
  const points=routePoints(),features=[],coords=points.map(p=>[p.lon,p.lat]);
  if(coords.length>1)features.push({type:"Feature",properties:{kind:"route"},geometry:{type:"LineString",coordinates:coords}});
  let seq=0;points.forEach((p,i)=>{const station=stationAt(i,points);if(station)seq++;features.push({type:"Feature",properties:{kind:station?"station":"vertex",label:station?(p.name||"Station "+seq):"Point "+(i+1)},geometry:{type:"Point",coordinates:[p.lon,p.lat]}});});
  state.map.getSource("pipewatch").setData({type:"FeatureCollection",features});
}
function initMap(){
  if(!window.maplibregl){mapMessage("Map renderer unavailable. You can still enter coordinates manually.");return;}
  try{
    const map=new maplibregl.Map({container:"map",style:"https://tiles.openfreemap.org/styles/liberty",center:[8,9],zoom:5,renderWorldCopies:false,attributionControl:true,maxZoom:20});
    state.map=map;map.addControl(new maplibregl.NavigationControl(),"top-right");
    map.on("load",()=>{
      map.addSource("pipewatch",{type:"geojson",data:empty()});
      map.addLayer({id:"route-shadow",type:"line",source:"pipewatch",filter:["==",["get","kind"],"route"],paint:{"line-color":"#ffffff","line-width":9,"line-opacity":.95}});
      map.addLayer({id:"route",type:"line",source:"pipewatch",filter:["==",["get","kind"],"route"],paint:{"line-color":"#096c58","line-width":5}});
      map.addLayer({id:"vertices",type:"circle",source:"pipewatch",filter:["==",["get","kind"],"vertex"],paint:{"circle-color":"#fff","circle-radius":4,"circle-stroke-color":"#487f70","circle-stroke-width":2}});
      map.addLayer({id:"stations",type:"circle",source:"pipewatch",filter:["==",["get","kind"],"station"],paint:{"circle-color":"#163e36","circle-radius":7,"circle-stroke-color":"#fff","circle-stroke-width":2.5}});
      state.ready=true;mapMessage(state.draft?"Click the map to add route points.":"");renderMap();if(state.selected)fitRoute();
    });
    map.on("error",()=>{if(!state.ready)mapMessage("Basemap unavailable. You can still enter coordinates manually.");});
    map.on("click",e=>{
      if(state.draft){addPoint(e.lngLat.lat,e.lngLat.lng);return;}
      if(!state.ready)return;
      const f=map.queryRenderedFeatures(e.point,{layers:["stations"]})[0];if(f){const t=document.createElement("div");t.textContent=f.properties.label;new maplibregl.Popup().setLngLat(f.geometry.coordinates).setDOMContent(t).addTo(map);}
    });
  }catch{mapMessage("Interactive map requires WebGL. Coordinate entry still works.");}
}
function fitRoute(){
  if(!state.ready)return;const p=routePoints();if(!p.length)return;
  if(p.length===1){state.map.flyTo({center:[p[0].lon,p[0].lat],zoom:12});return;}
  const b=new maplibregl.LngLatBounds();p.forEach(x=>b.extend([x.lon,x.lat]));state.map.fitBounds(b,{padding:65,maxZoom:17,duration:600});
}
function renderList(){
  const list=$("pipeline-list");list.replaceChildren();
  $("list-status").textContent=state.items.length?state.items.length+" saved pipeline"+(state.items.length===1?"":"s"):"No pipelines yet. Draw a new route or load a sample.";
  for(const p of state.items){const btn=document.createElement("button"),name=document.createElement("strong"),meta=document.createElement("span");btn.className="pipeline-card";btn.setAttribute("aria-pressed",String(state.selected?.id===p.id));name.textContent=p.name;meta.textContent=p.station_count+" stations · "+Number(p.length_km).toFixed(2)+" km";btn.append(name,meta);btn.onclick=()=>openPipeline(p.id);list.append(btn);}
}
async function loadOrg(org){
  state.serial++;state.org=org;state.items=[];state.selected=null;state.draft=null;renderList();renderView();
  $("new").disabled=$("example").disabled=true;const serial=state.serial;
  try{const items=await api(endpoint());if(serial!==state.serial)return;state.items=items;renderList();if(items.length)await openPipeline(items[0].id);}
  catch(e){if(serial===state.serial)notice(e.message,true);}finally{if(state.org?.id===org.id){$("new").disabled=$("example").disabled=!editable();}}
}
async function openPipeline(id){
  if(state.busy)return;if(state.draft&&!confirm("Discard unsaved route changes?"))return;
  const serial=++state.serial;try{const p=await api(endpoint(id));if(serial!==state.serial)return;state.selected=p;state.draft=null;renderList();renderView();fitRoute();notice("");}catch(e){notice(e.message,true);}
}
function renderView(){
  $("editor").hidden=!state.draft;$("details").hidden=!!state.draft||!state.selected;
  $("map-title").textContent=state.draft?state.draft.name||"New pipeline":state.selected?.name||"Your network";
  $("map-subtitle").textContent=state.draft?"Draw and review the route before saving.":state.selected?.description||"Choose a pipeline or create a new route.";
  $("edit").hidden=!editable();
  const rows=$("station-rows");rows.replaceChildren();
  if(state.selected&&!state.draft){for(const s of state.selected.stations){const tr=document.createElement("tr");for(const v of [s.name,s.station_code,s.latitude.toFixed(6),s.longitude.toFixed(6)]){const td=document.createElement("td");td.textContent=v;tr.append(td);}rows.append(tr);}}
  if(state.ready){state.map.getCanvas().style.cursor=state.draft?"crosshair":"";mapMessage(state.draft?"Click anywhere on the map to add route points.":"");}
  renderMap();
}
function startDraft(sample=false,existing=false){
  if(!editable()||state.busy)return;if(state.draft&&!confirm("Discard unsaved route changes?"))return;
  const p=existing?state.selected:null;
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
  try{const data=await api(endpoint(d.id||""),d.id?"PUT":"POST",payload);state.selected=data;state.draft=null;const summary={...data,station_count:data.stations.length};state.items=state.items.some(x=>x.id===data.id)?state.items.map(x=>x.id===data.id?summary:x):[...state.items,summary];renderList();renderView();fitRoute();notice("Pipeline saved to your private workspace.");}
  catch(e){notice(e.message,true);}
  finally{state.busy=false;$("save").disabled=false;$("org").disabled=false;}
}
$("new").onclick=()=>startDraft();$("example").onclick=()=>startDraft(true);$("edit").onclick=()=>startDraft(false,true);
$("cancel").onclick=()=>{if(state.busy)return;state.draft=null;renderView();fitRoute();notice("");};
$("add-coordinate").onclick=()=>{if(!$("lat").value||!$("lon").value){notice("Enter both coordinates.",true);return;}addPoint(Number($("lat").value),Number($("lon").value));$("lat").value=$("lon").value="";};
$("undo").onclick=()=>{if(state.draft&&!state.busy){state.draft.points.pop();renderVertices();renderMap();}};
$("fit").onclick=fitRoute;$("pipeline-form").onsubmit=save;
$("name").oninput=()=>{if(state.draft){state.draft.name=$("name").value;$("map-title").textContent=state.draft.name||"New pipeline";}};
$("signout").onclick=async()=>{try{await api("/auth/logout","POST");location.assign("/");}catch(e){notice(e.message,true);}};
(async()=>{try{const user=await api("/me");initMap();const orgs=user.organizations;$("org").replaceChildren();for(const org of orgs){const opt=document.createElement("option");opt.value=org.id;opt.textContent=org.name;$("org").append(opt);}$("org").disabled=!orgs.length;$("org").onchange=()=>{if(state.draft&&!confirm("Discard unsaved route changes?")){$("org").value=state.org.id;return;}loadOrg(orgs.find(o=>o.id===$("org").value));};if(orgs.length)await loadOrg(orgs[0]);else notice("No workspace available.",true);}
catch(e){notice(e.message,true);}})();
