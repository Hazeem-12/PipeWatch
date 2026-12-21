"""Request-driven, isolated pipeline simulation; never reads or controls real equipment."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from .v2_maps import pipe_row
from .v2_notifications import deliver_in_app
from . import v2_email

INTERVAL = 2
IDLE_SECONDS = 30
MAX_RUN_TICKS = 180
CONTROL_ROLES = ("admin", "engineer", "operator")


class FaultInput(BaseModel):
    section: int = Field(ge=1, le=19, strict=True)


def base_state():
    return {"running": False, "tick": 0, "run_ticks": 0, "fault": None,
            "last_sample_at": None, "readings": [], "sections": [], "history": [],
            "streaks": {}, "losses": {}, "pause_reason": None}


def age_seconds(state, now):
    stamp=state.get("last_sample_at")
    if not stamp:
        return None
    return max(0,(now-datetime.fromisoformat(stamp)).total_seconds())


def is_running(state, now):
    age=age_seconds(state,now)
    return bool(state["running"] and age is not None and age <= IDLE_SECONDS
                and state["run_ticks"] < MAX_RUN_TICKS)


def topology(conn, org, pid):
    stations=conn.execute("""
      SELECT id,name,station_code,sequence_no FROM pipewatch.stations
      WHERE org_id=%s AND pipeline_id=%s ORDER BY sequence_no
    """,(org,pid)).fetchall()
    sections=conn.execute("""
      SELECT id,section_no,upstream_station_id,downstream_station_id
      FROM pipewatch.pipeline_sections WHERE org_id=%s AND pipeline_id=%s ORDER BY section_no
    """,(org,pid)).fetchall()
    if (len(stations)<2 or len(sections)!=len(stations)-1 or
        any(s["sequence_no"]!=i+1 for i,s in enumerate(stations)) or
        any(s["section_no"]!=i+1 or s["upstream_station_id"]!=stations[i]["id"]
            or s["downstream_station_id"]!=stations[i+1]["id"] for i,s in enumerate(sections))):
        raise HTTPException(409,"Pipeline station topology is incomplete.")
    return stations,sections


def load(conn,org,pid):
    row=conn.execute("SELECT state FROM pipewatch.pipeline_simulations WHERE org_id=%s AND pipeline_id=%s",(org,pid)).fetchone()
    return {**base_state(),**row["state"]} if row else base_state()


def save(conn,org,pid,state):
    conn.execute("""
      INSERT INTO pipewatch.pipeline_simulations(org_id,pipeline_id,state)
      VALUES (%s,%s,%s) ON CONFLICT(org_id,pipeline_id) DO UPDATE SET state=excluded.state,updated_at=now()
    """,(org,pid,Jsonb(state)))


def incident_list(conn,org,pid):
    return conn.execute("""
      SELECT i.id,i.state,i.detected_at,i.flow_loss_pct,i.pressure_deficit_bar,i.estimated_loss_m3,
             i.resolved_at,i.source,s.section_no
      FROM pipewatch.incidents i JOIN pipewatch.pipeline_sections s
      ON s.org_id=i.org_id AND s.pipeline_id=i.pipeline_id AND s.id=i.section_id
      WHERE i.org_id=%s AND i.pipeline_id=%s AND i.source='simulation'
      ORDER BY (i.state='resolved'),i.detected_at DESC LIMIT 50
    """,(org,pid)).fetchall()


def sample(state,stations,sections,now,*,count_interval=True):
    """Generate readings and detect anomalies from measurements, not the injected section."""
    state["tick"]+=1
    if count_interval:state["run_ticks"]+=1
    t=state["tick"];fault=state["fault"];inlet=120+1.2*math.sin(t/7)
    reading=[]
    for i,station in enumerate(stations):
        downstream=fault is not None and i>=fault
        expected=10.5-.3*i
        pressure=round(expected+.055*math.sin(t/5+i)-(1.25 if downstream else 0),3)
        flow=round(inlet*(.88 if downstream else 1),2)
        reading.append({"station_id":str(station["id"]),"station_code":station["station_code"],
                        "name":station["name"],"sequence_no":i+1,"flow_m3_h":flow,
                        "pressure_bar":pressure,"expected_pressure_bar":round(expected,3),
                        "temperature_c":round(38.1+.26*math.sin(t/11+i*.3),1)})
    output=[]
    for i,section in enumerate(sections):
        a,b=reading[i],reading[i+1]
        pct=max(0,(a["flow_m3_h"]-b["flow_m3_h"])/a["flow_m3_h"]*100)
        deficit=max(0,b["expected_pressure_bar"]-b["pressure_bar"])
        abnormal=pct>5 and deficit>.5
        key=str(section["section_no"])
        streak=min(3,state["streaks"].get(key,0)+1) if abnormal else 0
        loss=(state["losses"].get(key,0)+max(0,a["flow_m3_h"]-b["flow_m3_h"])*INTERVAL/3600
              if abnormal and count_interval else state["losses"].get(key,0) if abnormal else 0)
        state["streaks"][key]=streak;state["losses"][key]=loss
        output.append({"id":str(section["id"]),"section_no":section["section_no"],
                       "upstream":a["name"],"downstream":b["name"],
                       "status":"confirmed" if streak>=3 else "suspected" if abnormal else "normal",
                       "streak":streak,"flow_loss_pct":round(pct,3),
                       "pressure_deficit_bar":round(deficit,3),"estimated_loss_m3":loss})
    stamp=now.isoformat()
    state["readings"]=reading;state["sections"]=output;state["last_sample_at"]=stamp
    state["history"]=(state["history"]+[{"time":stamp,"inlet":reading[0]["flow_m3_h"],"outlet":reading[-1]["flow_m3_h"]}])[-60:]
    return state


def persist_incidents(conn,org,pid,state):
    # The unique active-section index plus pipeline row lock prevent duplicate events.
    for item in state["sections"]:
        if item["status"]!="confirmed":continue
        new_incident=conn.execute("""
          INSERT INTO pipewatch.incidents
          (org_id,pipeline_id,section_id,source,flow_loss_pct,pressure_deficit_bar,estimated_loss_m3)
          VALUES (%s,%s,%s,'simulation',%s,%s,%s)
          ON CONFLICT (org_id,pipeline_id,section_id) WHERE state IN ('open','acknowledged')
          DO NOTHING RETURNING id
        """,(org,pid,UUID(item["id"]),item["flow_loss_pct"],item["pressure_deficit_bar"],item["estimated_loss_m3"])).fetchone()
        if new_incident:
            deliver_in_app(conn,org,new_incident["id"])
            v2_email.queue_email(conn,org,new_incident["id"])
        else:
            conn.execute("""
              UPDATE pipewatch.incidents SET estimated_loss_m3=GREATEST(estimated_loss_m3,%s)
              WHERE org_id=%s AND pipeline_id=%s AND section_id=%s
              AND state IN ('open','acknowledged') AND source='simulation'
            """,(item["estimated_loss_m3"],org,pid,UUID(item["id"])))


def snapshot(conn,org,pid,state,stations,sections,now):
    fallback=[{"id":str(s["id"]),"section_no":s["section_no"],"upstream":stations[i]["name"],
               "downstream":stations[i+1]["name"],"status":"unmonitored","streak":0,
               "flow_loss_pct":None,"pressure_deficit_bar":None,"estimated_loss_m3":0}
               for i,s in enumerate(sections)]
    running=is_running(state,now)
    reason=state["pause_reason"]
    if state["running"] and not running:reason="idle" if state["run_ticks"]<MAX_RUN_TICKS else "run_limit"
    return {"source":"simulation","running":running,"initialized":bool(state["readings"]),
            "tick":state["tick"],"run_ticks":state["run_ticks"],"max_run_ticks":MAX_RUN_TICKS,
            "fault":state["fault"],"last_sample_at":state["last_sample_at"],
            "interval_seconds":INTERVAL,"pause_reason":reason,"readings":state["readings"],
            "sections":state["sections"] or fallback,"history":state["history"],
            "incidents":incident_list(conn,org,pid)}


def build_router(connection,signed_in,membership,audit):
    router=APIRouter(prefix="/api/v2/organizations/{org_id}/pipelines/{pid}",tags=["Mapped leak simulation"])

    def context(conn,org,pid,request,write=False):
        user=signed_in(conn,request)
        if write:membership(conn,org,user["id"],CONTROL_ROLES)
        else:membership(conn,org,user["id"])
        row=pipe_row(conn,org,pid,lock=write)
        if row["mode"]!="simulation":
            raise HTTPException(409,"Only simulated pipelines are supported.")
        stations,sections=topology(conn,org,pid)
        state=load(conn,org,pid)
        return user,stations,sections,state

    @router.get("/simulation")
    def status(org_id:UUID,pid:UUID,request:Request):
        with connection() as conn:
            _,stations,sections,state=context(conn,org_id,pid,request)
            return snapshot(conn,org_id,pid,state,stations,sections,datetime.now(timezone.utc))

    @router.post("/simulation/start")
    def start(org_id:UUID,pid:UUID,request:Request):
        with connection() as conn:
            user,stations,sections,state=context(conn,org_id,pid,request,True)
            now=datetime.now(timezone.utc)
            if not is_running(state,now):
                state.update(running=True,run_ticks=0,pause_reason=None,streaks={})
                # Resume using unchanged injected fault; accumulated loss remains.
                sample(state,stations,sections,now,count_interval=False)
                # A resume reading is a baseline, not one of the three timed samples.
                state["streaks"]={}
                for section in state["sections"]:section["streak"]=0
                save(conn,org_id,pid,state)
                audit(conn,org_id,user["id"],"simulation.started","pipeline",pid)
            return snapshot(conn,org_id,pid,state,stations,sections,now)

    @router.post("/simulation/tick")
    def tick(org_id:UUID,pid:UUID,request:Request,background_tasks:BackgroundTasks):
        with connection() as conn:
            _,stations,sections,state=context(conn,org_id,pid,request,True)
            now=datetime.now(timezone.utc)
            if is_running(state,now) and age_seconds(state,now)>=INTERVAL:
                sample(state,stations,sections,now)
                persist_incidents(conn,org_id,pid,state)
                if v2_email.config() and any(x["status"]=="confirmed" for x in state["sections"]):
                    background_tasks.add_task(v2_email.dispatch,connection,org_id)
                if state["run_ticks"]>=MAX_RUN_TICKS:state.update(running=False,pause_reason="run_limit")
                save(conn,org_id,pid,state)
            elif state["running"] and not is_running(state,now):
                state.update(running=False,pause_reason="idle")
                save(conn,org_id,pid,state)
            return snapshot(conn,org_id,pid,state,stations,sections,now)

    @router.post("/simulation/pause")
    def pause(org_id:UUID,pid:UUID,request:Request):
        with connection() as conn:
            user,stations,sections,state=context(conn,org_id,pid,request,True)
            now=datetime.now(timezone.utc)
            if state["running"]:
                state.update(running=False,pause_reason="manual")
                save(conn,org_id,pid,state)
                audit(conn,org_id,user["id"],"simulation.paused","pipeline",pid)
            return snapshot(conn,org_id,pid,state,stations,sections,now)

    @router.post("/simulation/leak")
    def inject(org_id:UUID,pid:UUID,data:FaultInput,request:Request):
        with connection() as conn:
            user,stations,sections,state=context(conn,org_id,pid,request,True)
            now=datetime.now(timezone.utc)
            if not is_running(state,now):raise HTTPException(409,"Start the simulation first.")
            if data.section>len(sections):raise HTTPException(422,"Invalid section number.")
            if state["fault"]==data.section:return snapshot(conn,org_id,pid,state,stations,sections,now)
            if state["fault"] is not None:raise HTTPException(409,"Clear the existing simulated leak first.")
            if conn.execute("""
                SELECT 1 FROM pipewatch.incidents WHERE org_id=%s AND pipeline_id=%s AND section_id=%s
                AND state IN ('open','acknowledged')
            """,(org_id,pid,sections[data.section-1]["id"])).fetchone():
                raise HTTPException(409,"Resolve the existing incident on this section before injecting another.")
            state.update(fault=data.section,streaks={},losses={})
            # Detection only occurs at the next timed measurement; never at injection.
            save(conn,org_id,pid,state)
            audit(conn,org_id,user["id"],"simulation.leak_injected","pipeline",pid)
            return snapshot(conn,org_id,pid,state,stations,sections,now)

    @router.post("/simulation/clear")
    def clear(org_id:UUID,pid:UUID,request:Request):
        with connection() as conn:
            user,stations,sections,state=context(conn,org_id,pid,request,True)
            now=datetime.now(timezone.utc)
            if state["fault"] is not None:
                if state["running"] and not is_running(state,now):state.update(running=False,pause_reason="idle")
                state.update(fault=None,streaks={},losses={})
                sample(state,stations,sections,now,count_interval=False)
                save(conn,org_id,pid,state)
                audit(conn,org_id,user["id"],"simulation.leak_cleared","pipeline",pid)
            return snapshot(conn,org_id,pid,state,stations,sections,now)

    @router.post("/incidents/{incident_id}/resolve")
    def resolve(org_id:UUID,pid:UUID,incident_id:UUID,request:Request):
        with connection() as conn:
            user,stations,sections,state=context(conn,org_id,pid,request,True)
            now=datetime.now(timezone.utc)
            incident=conn.execute("""
              SELECT i.state,s.section_no FROM pipewatch.incidents i JOIN pipewatch.pipeline_sections s
              ON s.org_id=i.org_id AND s.pipeline_id=i.pipeline_id AND s.id=i.section_id
              WHERE i.org_id=%s AND i.pipeline_id=%s AND i.id=%s AND i.source='simulation'
            """,(org_id,pid,incident_id)).fetchone()
            if not incident:raise HTTPException(404,"Incident not found.")
            if incident["state"]!="resolved":
                if state["fault"]==incident["section_no"]:raise HTTPException(409,"Clear the simulated leak before resolving its incident.")
                conn.execute("""
                   UPDATE pipewatch.incidents SET state='resolved',resolved_at=now(),resolved_by=%s,resolution_note='Simulation cleared'
                   WHERE org_id=%s AND pipeline_id=%s AND id=%s
                """,(user["id"],org_id,pid,incident_id))
                audit(conn,org_id,user["id"],"incident.resolved","incident",incident_id)
            return snapshot(conn,org_id,pid,state,stations,sections,now)

    return router
