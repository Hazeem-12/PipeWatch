import {useEffect,useState,useCallback} from 'react';
import {createRoot} from 'react-dom/client';
import PipelineScene from './PipelineScene';
import type {Simulation} from './types';
type Snapshot={tick:number;fault:number|null;readings:{sequence_no:number;flow_m3_h:number;pressure_bar:number;expected_pressure_bar:number;temperature_c:number}[];sections:{section_no:number;status:string;flow_loss_pct:number|null;pressure_deficit_bar:number|null;streak:number}[];last_sample_at:string|null};
type SceneUpdate={pipelineId:string;simulation:Snapshot|null}|null;
function adapt(data:Snapshot|null):Simulation|null{
 if(!data||data.readings.length!==5)return null;
 const confirmed=data.sections.find(s=>s.status==='confirmed'&&s.section_no===data.fault);
 return {tick:data.tick,fault:confirmed?.section_no??null,streak:0,event_id:null,history:[],lost_m3:0,last_update:data.last_sample_at??'',readings:data.readings.map(r=>({station:r.sequence_no,flow:r.flow_m3_h,pressure:r.pressure_bar,expected_pressure:r.expected_pressure_bar,temperature:r.temperature_c})),sections:data.sections.map(s=>({section:s.section_no,status:s.status==='confirmed'?'confirmed':s.status==='suspected'?'suspected':'normal',flow_loss_pct:s.flow_loss_pct??0,pressure_deficit:s.pressure_deficit_bar??0,streak:s.streak}))};
}
function App(){
 const [state,setState]=useState<SceneUpdate>(null),[selected,setSelected]=useState(1);
 const onSelect=useCallback((n:number)=>{setSelected(n);window.dispatchEvent(new CustomEvent('pw-station-select',{detail:n}));},[]);
 useEffect(()=>{const listener=(event:Event)=>setState((event as CustomEvent<SceneUpdate>).detail);window.addEventListener('pw-scene',listener);window.dispatchEvent(new Event('pw-scene-ready'));return()=>window.removeEventListener('pw-scene',listener)},[]);
 useEffect(()=>{setSelected(1)},[state?.pipelineId]);
 return state?<PipelineScene key={state.pipelineId} simulation={adapt(state.simulation)} selected={selected} onSelect={onSelect} initialQuality={window.innerWidth<=760?"low":"standard"}/>:null;
}
const mount=document.getElementById('scene-mount');if(mount)createRoot(mount).render(<App/>);
