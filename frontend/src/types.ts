export type User={id:number;name:string;email:string;organization:string;org_id:number}
export type Reading={station:number;flow:number;pressure:number;expected_pressure:number;temperature:number}
export type Section={section:number;flow_loss_pct:number;pressure_deficit:number;status:'normal'|'suspected'|'confirmed';streak:number}
export type History={time:string;inlet:number;outlet:number;inlet_pressure:number;outlet_pressure:number}
export type Simulation={tick:number;fault:number|null;streak:number;event_id:number|null;history:History[];readings:Reading[];sections:Section[];lost_m3:number;last_update:string}
export type Incident={id:number;section:number;created_at:string;resolved_at:string|null;loss_pct:number;pressure_drop:number;lost_m3:number}
export async function api<T>(path:string, data?:unknown):Promise<T>{
 const response=await fetch('/api'+path,{credentials:'same-origin',...(data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})});
 if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'Please check your input and try again.')}
 return response.json()
}

export type IncidentAnalysis={model:string;generated_at:string;report:{summary:string;engineering_insight:string;potential_impact:string;review_points:string[]}}
export type AnalysisStatus={configured:boolean;analysis:IncidentAnalysis|null}
