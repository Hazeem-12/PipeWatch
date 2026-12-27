import {useEffect,useRef,useState} from 'react';
import * as THREE from 'three';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';
import {RoomEnvironment} from 'three/examples/jsm/environments/RoomEnvironment.js';
import {Box,Focus,Layers3,Maximize,Minimize,RotateCcw} from 'lucide-react';
import type {Simulation} from './types';

type Props={simulation:Simulation|null;selected:number;onSelect:(i:number)=>void;initialQuality?:"standard"|"low"};
const X=[-12,-6,0,6,12];
const clamp=(x:number,a:number,b:number)=>Math.min(b,Math.max(a,x));

export default function PipelineScene({simulation,selected,onSelect,initialQuality="standard"}:Props){
 const mount=useRef<HTMLDivElement>(null),labelRoot=useRef<HTMLDivElement>(null);
 const state=useRef({simulation,selected,cutaway:false,quality:'standard'});
 const reset=useRef<()=>void>(()=>{});
 const [cutaway,setCutaway]=useState(false),[quality,setQuality]=useState<string>(initialQuality),[expanded,setExpanded]=useState(false),[failed,setFailed]=useState(false);
 state.current={simulation,selected,cutaway,quality};
 useEffect(()=>{
  if(!mount.current||!labelRoot.current)return;
  const container=mount.current, labels=labelRoot.current;
  let renderer:THREE.WebGLRenderer;
  try{renderer=new THREE.WebGLRenderer({antialias:true,powerPreference:'low-power',alpha:false});}catch{setFailed(true);return;}
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.35));renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
  renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=.92;renderer.outputColorSpace=THREE.SRGBColorSpace;
  container.appendChild(renderer.domElement);
  const scene=new THREE.Scene();scene.background=new THREE.Color('#b8c2c0');scene.fog=new THREE.Fog('#b8c2c0',48,110);
  const camera=new THREE.PerspectiveCamera(39,1,.2,170);camera.position.set(6,11.5,32);
  const controls=new OrbitControls(camera,renderer.domElement);controls.target.set(0,1.1,0);controls.enableDamping=true;controls.dampingFactor=.08;controls.minDistance=6;controls.maxDistance=70;controls.maxPolarAngle=Math.PI*.485;
  reset.current=()=>{camera.position.set(6,11.5,32);controls.target.set(0,1.1,0);controls.update()};
  const hemi=new THREE.HemisphereLight('#e4eeed','#4b513a',1.25);scene.add(hemi);
  const sun=new THREE.DirectionalLight('#fff1dc',2.4);sun.position.set(-14,25,13);sun.castShadow=true;sun.shadow.mapSize.set(1536,1536);
  Object.assign(sun.shadow.camera,{left:-25,right:25,top:15,bottom:-15,near:1,far:70});sun.shadow.bias=-.0005;sun.shadow.normalBias=.018;scene.add(sun);
  const pmrem=new THREE.PMREMGenerator(renderer);const env=new RoomEnvironment();const target=pmrem.fromScene(env,.12);scene.environment=target.texture;scene.environmentIntensity=.65;env.dispose();pmrem.dispose();
  const mat=(color:string,metalness=0,roughness=.75)=>new THREE.MeshStandardMaterial({color,metalness,roughness});
  const steel=mat('#839498',.82,.29),darkSteel=mat('#344246',.68,.43),bolt=mat('#bac3c0',.85,.24),green=mat('#536557',.53,.49),paint=mat('#a6a69a',.37,.59),concrete=mat('#93958a',.02,.92),oil=mat('#1e1910',.15,.14),safety=mat('#d4ad59',.15,.53),black=mat('#212a26',.1,.85),glass=mat('#f0f0df',.1,.35);
  function texture(base:string,grain:number,repeatX:number,repeatY:number){
   const c=document.createElement('canvas');c.width=256;c.height=256;const ctx=c.getContext('2d')!;ctx.fillStyle=base;ctx.fillRect(0,0,256,256);
   let seed=23;const rnd=()=>{seed=(seed*1664525+1013904223)>>>0;return seed/4294967296;};
   for(let i=0;i<12000;i++){const x=rnd()*256,y=rnd()*256;ctx.fillStyle=rnd()>.5?'rgba(245,236,198,.13)':'rgba(27,37,22,.14)';const s=1+rnd()*grain;ctx.fillRect(x,y,s,s/2);}
   const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.repeat.set(repeatX,repeatY);t.anisotropy=4;return t;
  }
  const groundMat=new THREE.MeshStandardMaterial({map:texture('#4e5a41',4,16,16),roughness:1});
  const gravelMat=new THREE.MeshStandardMaterial({map:texture('#79796e',3,16,5),roughness:.99});
  const asphaltMat=new THREE.MeshStandardMaterial({map:texture('#3c4441',2,10,2),roughness:.95});
  const mesh=(g:THREE.BufferGeometry,m:THREE.Material,x=0,y=0,z=0,parent:THREE.Object3D=scene,cast=true)=>{const o=new THREE.Mesh(g,m);o.position.set(x,y,z);o.castShadow=cast;o.receiveShadow=true;parent.add(o);return o;};
  const cube=(w:number,h:number,d:number,m:THREE.Material,x=0,y=0,z=0,parent:THREE.Object3D=scene)=>mesh(new THREE.BoxGeometry(w,h,d),m,x,y,z,parent);
  const cyl=(r:number,h:number,m:THREE.Material,x=0,y=0,z=0,parent:THREE.Object3D=scene,axis:'x'|'y'|'z'='y',seg=28)=>{const o=mesh(new THREE.CylinderGeometry(r,r,h,seg),m,x,y,z,parent);if(axis==='x')o.rotation.z=Math.PI/2;if(axis==='z')o.rotation.x=Math.PI/2;return o;};
  const sphere=(r:number,m:THREE.Material,x:number,y:number,z:number,parent:THREE.Object3D=scene)=>mesh(new THREE.SphereGeometry(r,12,8),m,x,y,z,parent);
  mesh(new THREE.PlaneGeometry(115,105),groundMat,0,-.08,0).rotation.x=-Math.PI/2;
  cube(39,.12,11,gravelMat,0,0,0);
  cube(46,.04,4,asphaltMat,0,.014,9.0);
  for(let i=-20;i<22;i+=4)cube(1.5,.015,.065,paint,i,.043,9);
  // Drainage kerbs and main platform.
  cube(39,.13,.18,concrete,0,.05,5.6);cube(39,.13,.18,concrete,0,.05,-5.6);
  // Steel pipeline assembly with visible welded couplings and bolted flanges.
  const pipeGroup=new THREE.Group(),cutGroup=new THREE.Group();scene.add(pipeGroup,cutGroup);
  const pipeY=1.65,rad=.34;
  for(let i=0;i<4;i++){
   const a=X[i],b=X[i+1],cx=(a+b)/2;
   cyl(rad,b-a-.4,steel,cx,pipeY,0,pipeGroup,'x',36);
   const half=mesh(new THREE.CylinderGeometry(rad,rad,b-a-.4,36,1,true,Math.PI/2,Math.PI),steel,cx,pipeY,0,cutGroup);half.rotation.z=-Math.PI/2;half.material=steel;
   const liquid=cyl(rad*.83,b-a-.4,oil,cx,pipeY-.035,0,cutGroup,'x',24);liquid.scale.x=.70;
   for(const fx of [a+.25,b-.25]){
    cyl(.47,.105,darkSteel,fx,pipeY,0,scene,'x');
    cyl(.45,.06,steel,fx+.07,pipeY,0,scene,'x');
    for(let bidx=0;bidx<8;bidx++){const ang=bidx*Math.PI/4;for(const ax of [fx-.07,fx+.13])cyl(.038,.065,bolt,ax,pipeY+.385*Math.cos(ang),.385*Math.sin(ang),scene,'x',6);}
   }
   for(const support of [cx-1.45,cx+1.45]){
    cube(.68,.24,.8,concrete,support,.13,0);
    cube(.18,1.1,.23,darkSteel,support,.75,0);cube(.68,.17,.67,darkSteel,support,1.32,0);
    cyl(.375,.13,darkSteel,support,pipeY,0,scene,'x');
   }
  }
  const flowParticles:THREE.Mesh[]=[];
  const oilSheen=mat('#9c8354',.6,.18);
  for(let i=0;i<44;i++){const p=mesh(new THREE.SphereGeometry(.024,8,6),oilSheen,0,pipeY+.08,0,cutGroup,false);p.scale.set(3.5,.75,.75);flowParticles.push(p);}
  // Source and terminal tanks with seams, access ladder, pipe connections, roof vent.
  for(const tx of [-17,17]) {
   const group=new THREE.Group();group.position.set(tx,0,-.65);scene.add(group);
   cyl(2.08,.22,concrete,0,.11,0,group);cyl(1.94,3.7,paint,0,2.06,0,group, 'y',48);
   cyl(1.99,.12,steel,0,3.98,0,group,'y',48);
   const roof=mesh(new THREE.ConeGeometry(1.99,.55,48),paint,0,4.29,0,group);
   roof.rotation.y=.2;
   for(const y of [.36,1.32,2.28,3.24,3.86])cyl(1.962,.06,darkSteel,0,y,0,group,'y',48);
   cyl(.15,.43,darkSteel,.46,4.5,0,group);
   for(const lx of [-.25,.25])cube(.07,4.05,.07,safety,lx,2.2,1.98,group);
   for(let y=.4;y<4.2;y+=.28)cube(.55,.045,.05,safety,0,y,2,group);
   for(let i=0;i<12;i++){const a=i*Math.PI/6;cyl(.027,.66,safety,1.85*Math.sin(a),4.38,1.85*Math.cos(a),group);}
   for(const yy of [4.42,4.66])mesh(new THREE.TorusGeometry(1.85,.023,6,48),safety,0,yy,0,group).rotation.x=Math.PI/2;
   cyl(.29,tx<0?3.1:3.1,darkSteel,tx<0?tx+2.8:tx-2.8,pipeY,0,scene,'x');
  }
  const gauges:{needle:THREE.Group;light:THREE.Mesh;motor:THREE.Mesh;ring:THREE.Mesh}[]=[];
  const markers:HTMLButtonElement[]=[];
  const faultMarker=document.createElement('div');faultMarker.className='fault-marker';faultMarker.style.visibility='hidden';labels.appendChild(faultMarker);
  for(let i=0;i<5;i++){
   const x=X[i],grp=new THREE.Group();grp.position.x=x;scene.add(grp);
   cube(2.4,.19,3.85,concrete,0,.15,.75,grp);
   cyl(.53,.53,darkSteel,0,pipeY,0,grp,'x');cyl(.48,.14,steel,-.32,pipeY,0,grp,'x');cyl(.48,.14,steel,.32,pipeY,0,grp,'x');
   cyl(.1,.7,steel,0,2.19,0,grp);
   mesh(new THREE.TorusGeometry(.28,.04,10,22),safety,0,2.58,0,grp).rotation.x=Math.PI/2;
   for(let n=0;n<4;n++){const a=n*Math.PI/2;const spoke=cube(.26,.035,.035,safety,.13*Math.cos(a),2.58,.13*Math.sin(a),grp);spoke.rotation.y=-a;}
   // Sensor pressure gauge facing camera, with a rotating needle.
   cyl(.07,.64,darkSteel,.65,2.04,0,grp);
   cyl(.26,.13,steel,.65,2.45,.06,grp,'z');cyl(.223,.025,glass,.65,2.45,.14,grp,'z');
   for(let a=0;a<9;a++){const ang=(-135+a*33.75)*Math.PI/180;const tick=cube(.015,.045,.018,black,.65+.17*Math.sin(ang),2.45+.17*Math.cos(ang),.16,grp);tick.rotation.z=-ang;}
   const needle=new THREE.Group();needle.position.set(.65,2.45,.187);grp.add(needle);cube(.025,.17,.025,safety,0,.073,0,needle);sphere(.032,darkSteel,0,0,.015,needle);
   // Pump motor and finned casing on station foundation.
   cube(1.5,.16,.72,darkSteel,0,.38,1.44,grp);
   cyl(.36,.96,green,-.22,.85,1.44,grp,'x');
   for(let f=0;f<9;f++)cyl(.39,.055,green,-.66+f*.105,.85,1.44,grp,'x');
   cyl(.31,.17,darkSteel,.39,.85,1.44,grp,'x');
   const motor=mesh(new THREE.TorusGeometry(.22,.033,6,20),bolt,.49,.85,1.44,grp);motor.rotation.y=Math.PI/2;
   cube(.035,.37,.027,safety,0,0,.035,motor);
   cyl(.45,.46,steel,.7,.98,1.44,grp,'x');
   cyl(.14,1.14,steel,.7,1.35,1.44,grp);
   cube(.57,.84,.43,green,-.8,.85,-1.23,grp);
   cube(.49,.53,.045,darkSteel,-.8,.87,-.995,grp);
   for(let j=0;j<3;j++)cube(.27,.025,.025,bolt,-.8,.9-j*.09,-.96,grp);
   cyl(.055,.28,darkSteel,-.8,1.42,-1.23,grp);
   const light=mesh(new THREE.SphereGeometry(.096,12,8),new THREE.MeshStandardMaterial({color:'#3bc37a',emissive:'#20ae5c',emissiveIntensity:.65}),-.8,1.62,-1.23,grp);
   const ring=mesh(new THREE.TorusGeometry(.96,.026,6,36),new THREE.MeshBasicMaterial({color:'#f2cb70',transparent:true,opacity:.85}),0,.27,0,grp);ring.rotation.x=Math.PI/2;ring.visible=false;
   gauges.push({needle,light,motor,ring});
   const marker=document.createElement('button');marker.type='button';marker.className='station-marker';marker.onclick=()=>onSelect(i+1);labels.appendChild(marker);markers.push(marker);
  }
  // Industrial equipment shelters, metal roofing and perimeter fencing.
  for(const sx of [-8,8]){
   cube(3.8,.16,2.9,concrete,sx,.12,-3.7);
   cube(3.25,1.65,2.35,paint,sx,.96,-3.8);cube(3.5,.17,2.6,darkSteel,sx,1.88,-3.8);
   for(let k=0;k<3;k++){cube(.62,.77,.035,darkSteel,sx-1+k,1,-2.61);for(let g=0;g<5;g++)cube(.52,.035,.05,steel,sx-1+k,.75+g*.12,-2.58);}
  }
  for(let x=-20;x<=20;x+=2){cyl(.045,1.36,darkSteel,x,.69,-6.25,scene,'y',8);}
  for(const y of [.45,.88,1.3])cube(40,.035,.035,darkSteel,0,y,-6.25);
  for(let x=-19.8;x<20;x+=.55){const wire=cube(.022,1.24,.022,darkSteel,x,.69,-6.25);wire.rotation.z=.18;}
  // Industrial tank farm and service infrastructure behind the monitored line.
  const backgroundTank=mat('#8c9691',.52,.44), roofMat=mat('#5b6968',.57,.49);
  cube(55,.14,13,gravelMat,0,.01,-15);
  cube(55,.035,3.2,asphaltMat,0,.095,-8.6);
  for(const bx of [-16,-4,10,22]){
   const g=new THREE.Group();g.position.set(bx,0,-15.8);scene.add(g);
   cyl(3.12,.24,concrete,0,.12,0,g,'y',40);
   cyl(3,5.35,backgroundTank,0,2.9,0,g,'y',48);
   mesh(new THREE.ConeGeometry(3.04,.65,48),roofMat,0,5.9,0,g);
   for(let y=.35;y<5.65;y+=1.05)cyl(3.018,.045,darkSteel,0,y,0,g,'y',48);
   for(let i=0;i<8;i++){const a=i*Math.PI/4;cube(.055,5.25,.05,darkSteel,3.015*Math.sin(a),2.9,3.015*Math.cos(a),g);}
   for(const lx of [-.22,.22])cube(.055,5.6,.06,safety,lx,2.94,3.045,g);
   for(let y=.4;y<5.7;y+=.32)cube(.5,.036,.045,safety,0,y,3.065,g);
   for(let i=0;i<12;i++){const a=i*Math.PI/6;cyl(.025,.7,safety,2.87*Math.sin(a),5.96,2.87*Math.cos(a),g,'y',8);}
   mesh(new THREE.TorusGeometry(2.87,.027,6,40),safety,0,6.27,0,g).rotation.x=Math.PI/2;
   cyl(.15,.5,darkSteel,.75,6.23,0,g,'y',16);
   cyl(.23,2.75,darkSteel,0,1.16,4.0,g,'z');
  }
  // Overhead service pipe rack, visually grounded by columns and cross beams.
  for(const xx of [-22,-16,-10,-4,2,8,14,20,26]){
   for(const zz of [-22,-24.5])cube(.21,4.7,.21,darkSteel,xx,2.35,zz);
   cube(.23,.21,3.1,darkSteel,xx,4.65,-23.25);
  }
  for(const zz of [-22,-23.2,-24.5])cyl(.19,52,steel,1,4.9,zz,scene,'x',24);
  // A neutral industrial horizon; no cartoon foliage.
  for(const xx of [-26,28]){
    cube(7,4.2,5.6,paint,xx,2.1,-9);
    cube(7.4,.25,6,darkSteel,xx,4.3,-9);
    for(let j=0;j<4;j++)cube(.9,1.1,.04,darkSteel,xx-2.4+j*1.6,2.6,-6.18);
  }
  // Leak visualization uses falling oil droplets and spreading stain.
  const leakGrp=new THREE.Group();scene.add(leakGrp);
  const stain=mesh(new THREE.CircleGeometry(1.35,36),new THREE.MeshStandardMaterial({color:'#32281a',roughness:.14,metalness:.12,transparent:true,opacity:.88}),0,.085,.1,leakGrp,false);stain.rotation.x=-Math.PI/2;
  const stain2=mesh(new THREE.CircleGeometry(.9,32),oil,.48,.089,.55,leakGrp,false);stain2.rotation.x=-Math.PI/2;stain2.scale.set(.9,.6,1);
  const particles:THREE.Mesh[]=[];
  for(let i=0;i<40;i++){const d=mesh(new THREE.SphereGeometry(.065,8,6),oil,0,pipeY,0,leakGrp,false);d.scale.set(.8,1.5,.85);particles.push(d);}
  const oilPath=new THREE.CatmullRomCurve3([new THREE.Vector3(0,pipeY-.26,.13),new THREE.Vector3(.012,1.14,.33),new THREE.Vector3(.075,.62,.52),new THREE.Vector3(.13,.10,.79)]);
  const stream=mesh(new THREE.TubeGeometry(oilPath,14,.046,7,false),oil,0,0,0,leakGrp,false);
  const breach=mesh(new THREE.SphereGeometry(.085,12,8),black,0,pipeY-.28,.12,leakGrp);
  breach.scale.set(1.6,.6,1);
  leakGrp.visible=false;
  const resize=()=>{const w=container.clientWidth,h=container.clientHeight;if(w&&h){camera.aspect=w/h;camera.updateProjectionMatrix();renderer.setSize(w,h,false);}};
  const observer=new ResizeObserver(resize);observer.observe(container);resize();
  let raf=0,last=0,started=performance.now(),faultStarted=0,previousFault:number|null=null,previousQuality='';
  const vec=new THREE.Vector3();let previousProjection=0;
  function render(now:number){
   raf=requestAnimationFrame(render);if(now-last<1000/30)return;const time=(now-started)/1000;last=now;
   const s=state.current,sim=s.simulation;
   if(previousQuality!==s.quality){previousQuality=s.quality;renderer.setPixelRatio(s.quality==='low'?0.8:Math.min(window.devicePixelRatio,1.35));renderer.shadowMap.enabled=s.quality!=='low';resize();}
   pipeGroup.visible=!s.cutaway;cutGroup.visible=s.cutaway;
   if(s.cutaway)flowParticles.forEach((p,i)=>{p.position.x=-11.7+((i*.57+time*2.25)%23.4);p.position.z=.12*Math.sin(i*1.4);});
   const fault=sim?.fault??null;if(fault!==previousFault){previousFault=fault;faultStarted=time;}
   leakGrp.visible=fault!==null;
   if(fault!==null){
    leakGrp.position.x=(X[fault-1]+X[fault])/2;const elapsed=time-faultStarted;stream.scale.x=1+.09*Math.sin(time*8);const spread=clamp(.30+elapsed*.09,.3,1.5);stain.scale.set(spread*1.4,spread*.75,1);stain2.scale.set(spread*.9,spread*.55,1);
    particles.forEach((p,i)=>{const age=(elapsed*1.15+i/40)%1.0;const speed=.65+.3*Math.sin(i*3.3);p.position.set((Math.sin(i*3.8)*.13+age*Math.sin(i)*.3),Math.max(.11,pipeY-.28-1.4*age*age),.12+speed*age);p.visible=age<.98;p.scale.set(.7,1.7-age,.7);});
   }
   gauges.forEach((g,i)=>{const r=sim?.readings[i],pressure=r?.pressure??10.5-i*.3;g.needle.rotation.z=-(pressure/15*270-135)*Math.PI/180;g.motor.rotation.z=time*4.2;
    const status=i>0?sim?.sections[i-1]?.status:undefined;const color=status==='confirmed'?'#dc4938':status==='suspected'?'#e6b044':'#44c882';const mm=g.light.material as THREE.MeshStandardMaterial;mm.color.set(color);mm.emissive.set(color);mm.emissiveIntensity=status==='confirmed'?.5+.6*(Math.sin(time*7)+1):.85;g.ring.visible=s.selected===i+1;
   });
   controls.update();renderer.render(scene,camera);
   if(now-previousProjection>55){previousProjection=now; if(fault!==null){vec.set((X[fault-1]+X[fault])/2,.15,2.3).project(camera);const px=(vec.x+1)*container.clientWidth/2,py=(-vec.y+1)*container.clientHeight/2;faultMarker.style.transform='translate('+px+'px,'+py+'px) translate(-50%,0)';faultMarker.style.visibility=px>10&&px<container.clientWidth-10&&py>10&&py<container.clientHeight-30?'visible':'hidden';faultMarker.textContent='SECTION 0'+fault+' · SIMULATED LEAK';}else{faultMarker.style.visibility='hidden';}markers.forEach((m,i)=>{vec.set(X[i],3.33,0).project(camera);const px=(vec.x+1)*container.clientWidth/2,py=(-vec.y+1)*container.clientHeight/2;const r=sim?.readings[i];const status=i>0?sim?.sections[i-1]?.status:undefined;
    m.style.transform='translate('+px+'px,'+py+'px) translate(-50%,-100%)';m.style.visibility=vec.z>1||px<25||px>container.clientWidth-25||py<35||py>container.clientHeight?'hidden':'visible';m.className='station-marker '+(s.selected===i+1?'selected ':'')+(status??'normal');m.innerHTML='<span>ST 0'+(i+1)+'</span><b>'+(r?.pressure.toFixed(1)??'—')+' <small>bar</small></b>';});}
  }
  raf=requestAnimationFrame(render);
  return()=>{cancelAnimationFrame(raf);observer.disconnect();controls.dispose();labels.replaceChildren();scene.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();if(Array.isArray(o.material))o.material.forEach(m=>m.dispose());else o.material.dispose();}});[groundMat,gravelMat,asphaltMat].forEach(m=>m.map?.dispose());target.dispose();renderer.dispose();renderer.domElement.remove();};
 },[onSelect]);
 return <div className={'scene-shell '+(expanded?'expanded':'')}>
  <div className="scene-toolbar"><div className="scene-title"><Box size={17}/><span>Pipeline digital twin</span><small>INTERACTIVE 3D</small></div><div className="scene-actions"><button title="Reset camera" className="icon-btn" onClick={()=>reset.current()}><RotateCcw size={17}/></button><button title="Expose oil flow" className={'tool-btn '+(cutaway?'active':'')} onClick={()=>setCutaway(!cutaway)}><Layers3 size={17}/><span>Cutaway</span></button><select aria-label="Graphics quality" value={quality} onChange={e=>setQuality(e.target.value)}><option value="standard">Standard</option><option value="low">Lite graphics</option></select><button title={expanded?'Exit fullscreen':'Expand scene'} className="icon-btn" onClick={()=>setExpanded(!expanded)}>{expanded?<Minimize size={18}/>:<Maximize size={18}/>}</button></div></div>
  <div className="scene-window"><div className="webgl-mount" ref={mount}/><div className="scene-markers" ref={labelRoot}/>{failed&&<div className="webgl-error"><Focus size={32}/><strong>3D rendering unavailable</strong><p>Enable WebGL hardware acceleration in your browser. Monitoring and simulation controls still work.</p></div>}<div className="scene-tip"><span className="pulse-dot"/> SIMULATED INFRASTRUCTURE</div><div className="scene-compass"><Focus size={26}/><span>N</span></div><div className="scene-help">Drag to orbit · Scroll to zoom · Click station to inspect</div></div>
  <div className="scene-footer"><span><i className="status-dot green"/> Normal</span><span><i className="status-dot orange"/> Suspected</span><span><i className="status-dot red"/> Confirmed</span><span className="scene-caption">{cutaway?'Cutaway mode · moving oil stream':'Surface pipeline · five sensor stations'}</span></div>
 </div>
}
