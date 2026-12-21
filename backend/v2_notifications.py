"""Private in-app emergency notifications for confirmed synthetic incidents."""
from uuid import UUID
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StrictBool
from . import v2_email


class Preferences(BaseModel):
    in_app: StrictBool
    email: StrictBool | None = None


def deliver_in_app(conn, org, incident):
    """Insert one durable inbox record per eligible member, in the incident transaction."""
    conn.execute("""
        INSERT INTO pipewatch.notifications
          (org_id,incident_id,recipient_user_id,channel,state,sent_at,attempts)
        SELECT m.org_id,%s,m.user_id,'in_app','sent',now(),1
        FROM pipewatch.memberships m
        LEFT JOIN pipewatch.notification_preferences p
          ON p.org_id=m.org_id AND p.user_id=m.user_id
        WHERE m.org_id=%s AND COALESCE(p.in_app,true)
        ON CONFLICT (org_id,incident_id,recipient_user_id,channel) DO NOTHING
    """, (incident, org))


def unread_count(conn, org, user):
    return conn.execute("""
      SELECT count(*) AS n FROM pipewatch.notifications
      WHERE org_id=%s AND recipient_user_id=%s AND channel='in_app' AND state='sent'
    """,(org,user)).fetchone()["n"]


def build_router(connection,signed_in,membership):
    router=APIRouter(prefix="/api/v2/organizations/{org_id}/notifications",tags=["Incident notifications"])

    def user_id(conn,org,request):
        user=signed_in(conn,request)
        membership(conn,org,user["id"])
        return user["id"]

    @router.get("")
    def inbox(org_id:UUID,request:Request):
        with connection() as conn:
            uid=user_id(conn,org_id,request)
            prefs=conn.execute("""
              SELECT in_app,email FROM pipewatch.notification_preferences WHERE org_id=%s AND user_id=%s
            """,(org_id,uid)).fetchone()
            rows=conn.execute("""
              SELECT n.id,n.state,n.created_at,n.sent_at,n.read_at,i.id AS incident_id,
                     i.pipeline_id,p.name AS pipeline_name,i.state AS incident_state,i.detected_at,
                     s.section_no,a.name AS upstream,b.name AS downstream,
                     i.flow_loss_pct,i.pressure_deficit_bar,i.source
              FROM pipewatch.notifications n
              JOIN pipewatch.incidents i ON i.org_id=n.org_id AND i.id=n.incident_id
              JOIN pipewatch.pipelines p ON p.org_id=i.org_id AND p.id=i.pipeline_id
              JOIN pipewatch.pipeline_sections s ON s.org_id=i.org_id AND s.pipeline_id=i.pipeline_id AND s.id=i.section_id
              JOIN pipewatch.stations a ON a.org_id=s.org_id AND a.pipeline_id=s.pipeline_id AND a.id=s.upstream_station_id
              JOIN pipewatch.stations b ON b.org_id=s.org_id AND b.pipeline_id=s.pipeline_id AND b.id=s.downstream_station_id
              WHERE n.org_id=%s AND n.recipient_user_id=%s AND n.channel='in_app'
                AND n.state IN ('sent','read')
              ORDER BY (n.state='sent') DESC,n.created_at DESC,n.id LIMIT 100
            """,(org_id,uid)).fetchall()
            verified=conn.execute("SELECT email_verified_at IS NOT NULL AS verified FROM pipewatch.users WHERE id=%s",(uid,)).fetchone()["verified"]
            emails=conn.execute("""
              SELECT n.id,n.state,n.attempts,n.created_at,n.sent_at,i.pipeline_id,p.name AS pipeline_name,s.section_no,
                    n.created_at<now()-interval '15 minutes' AS expired
              FROM pipewatch.notifications n
              JOIN pipewatch.incidents i ON i.org_id=n.org_id AND i.id=n.incident_id
              JOIN pipewatch.pipelines p ON p.org_id=i.org_id AND p.id=i.pipeline_id
              JOIN pipewatch.pipeline_sections s ON s.org_id=i.org_id AND s.pipeline_id=i.pipeline_id AND s.id=i.section_id
              WHERE n.org_id=%s AND n.recipient_user_id=%s AND n.channel='email'
              ORDER BY n.created_at DESC LIMIT 100
            """,(org_id,uid)).fetchall()
            return {"unread":unread_count(conn,org_id,uid),"in_app":prefs["in_app"] if prefs else True,
                    "email":prefs["email"] if prefs else False,"email_configured":v2_email.config() is not None,
                    "email_verified":verified,"email_history":emails,"notifications":rows}

    @router.get("/unread")
    def unread(org_id:UUID,request:Request):
        with connection() as conn:
            return {"unread":unread_count(conn,org_id,user_id(conn,org_id,request))}

    @router.post("/preferences")
    def preferences(org_id:UUID,data:Preferences,request:Request):
        with connection() as conn:
            uid=user_id(conn,org_id,request)
            if data.email is True:
                if v2_email.config() is None:
                    raise HTTPException(409,"Email delivery is not configured yet.")
                verified=conn.execute("SELECT email_verified_at IS NOT NULL AS verified FROM pipewatch.users WHERE id=%s",(uid,)).fetchone()
                if not verified or not verified["verified"]:
                    raise HTTPException(403,"A verified email address is required.")
            if data.email is None:
                conn.execute("""
                  INSERT INTO pipewatch.notification_preferences(org_id,user_id,in_app) VALUES (%s,%s,%s)
                  ON CONFLICT(org_id,user_id) DO UPDATE SET in_app=excluded.in_app
                """,(org_id,uid,data.in_app))
                return {"in_app":data.in_app}
            conn.execute("""
              INSERT INTO pipewatch.notification_preferences(org_id,user_id,in_app,email) VALUES (%s,%s,%s,%s)
              ON CONFLICT(org_id,user_id) DO UPDATE SET in_app=excluded.in_app,email=excluded.email
            """,(org_id,uid,data.in_app,data.email))
            if not data.email:
                conn.execute("""
                  UPDATE pipewatch.notifications SET state='failed'
                  WHERE org_id=%s AND recipient_user_id=%s AND channel='email' AND state='pending' AND attempts=0
                """,(org_id,uid))
            return {"in_app":data.in_app,"email":data.email}

    @router.post("/read-all")
    def mark_all(org_id:UUID,request:Request):
        with connection() as conn:
            uid=user_id(conn,org_id,request)
            result=conn.execute("""
              UPDATE pipewatch.notifications SET state='read',read_at=now()
              WHERE org_id=%s AND recipient_user_id=%s AND channel='in_app' AND state='sent'
            """,(org_id,uid))
            return {"marked":result.rowcount}

    @router.post("/{notification_id}/read")
    def mark_read(org_id:UUID,notification_id:UUID,request:Request):
        with connection() as conn:
            uid=user_id(conn,org_id,request)
            row=conn.execute("""
              UPDATE pipewatch.notifications SET state='read',read_at=COALESCE(read_at,now())
              WHERE org_id=%s AND recipient_user_id=%s AND id=%s AND channel='in_app' AND state IN ('sent','read')
              RETURNING id,state,read_at
            """,(org_id,uid,notification_id)).fetchone()
            if not row:
                raise HTTPException(404,"Notification not found.")
            return row

    return router
