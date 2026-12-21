"""Opt-in transactional email for synthetic incidents. No SMTP or external worker."""
from __future__ import annotations

import logging
import os
from urllib.parse import urlencode

import httpx

ENDPOINT = "https://api.brevo.com/v3/smtp/email"
DAILY_LIMIT = 100
MAX_BATCH = 4


def config():
    key = os.environ.get("BREVO_API_KEY", "").strip()
    sender = os.environ.get("PIPEWATCH_EMAIL_FROM", "").strip()
    origin = os.environ.get("PIPEWATCH_V2_APP_ORIGIN", "").rstrip("/")
    if not key or "@" not in sender or not origin.startswith("https://"):
        return None
    return key, sender, origin


def queue_email(conn, org, incident):
    """Queue atomically only when configured and for opted-in verified recipients."""
    if config() is None:
        return
    conn.execute("""
      INSERT INTO pipewatch.notifications
        (org_id,incident_id,recipient_user_id,channel,state)
      SELECT p.org_id,%s,p.user_id,'email','pending'
      FROM pipewatch.notification_preferences p
      JOIN pipewatch.users u ON u.id=p.user_id
      WHERE p.org_id=%s AND p.email AND u.email_verified_at IS NOT NULL
      ON CONFLICT (org_id,incident_id,recipient_user_id,channel) DO NOTHING
    """,(incident,org))


def claim(conn, org):
    """Serialize quota and claim one record before any network send. No ambiguous retry."""
    conn.execute("SELECT pg_advisory_xact_lock(882103822)")
    # Expire unsent alerts instead of sending stale emergency messages.
    conn.execute("""
      UPDATE pipewatch.notifications SET state='failed'
      WHERE org_id=%s AND channel='email' AND state='pending'
        AND created_at < now()-interval '15 minutes'
    """,(org,))
    count=conn.execute("""
      SELECT count(*) AS n FROM pipewatch.notifications
      WHERE channel='email' AND attempts>0 AND created_at>=now()-interval '25 hours'
    """).fetchone()["n"]
    if count>=DAILY_LIMIT:
        return None
    row=conn.execute("""
      SELECT n.id,n.org_id,i.pipeline_id,s.section_no,u.email,i.detected_at
      FROM pipewatch.notifications n
      JOIN pipewatch.notification_preferences p ON p.org_id=n.org_id AND p.user_id=n.recipient_user_id
      JOIN pipewatch.users u ON u.id=n.recipient_user_id
      JOIN pipewatch.incidents i ON i.org_id=n.org_id AND i.id=n.incident_id
      JOIN pipewatch.pipeline_sections s ON s.org_id=i.org_id AND s.pipeline_id=i.pipeline_id AND s.id=i.section_id
      WHERE n.org_id=%s AND n.channel='email' AND n.state='pending' AND n.attempts=0
        AND n.created_at>=now()-interval '15 minutes' AND p.email
        AND u.email_verified_at IS NOT NULL AND i.state <> 'resolved'
      ORDER BY n.created_at,n.id LIMIT 1 FOR UPDATE OF n SKIP LOCKED
    """,(org,)).fetchone()
    if row:
        conn.execute("UPDATE pipewatch.notifications SET attempts=1 WHERE id=%s AND org_id=%s",(row["id"],org))
    return row


def send(cfg, row):
    key,sender,origin=cfg
    # Keep operational details private. The recipient must sign into PipeWatch to see readings or coordinates.
    link=origin+"/maps?"+urlencode({"org":str(row["org_id"]),"pipeline":str(row["pipeline_id"])})
    text=("PipeWatch 2.0 simulation alert\n\n"
          "A simulated pipeline leak has been confirmed in section "+str(row["section_no"])+".\n"
          "Sign in to your private dashboard to see the incident, affected stations and sensor readings:\n"+link+
          "\n\nThis is synthetic training data, not a real emergency or dispatch. "
          "Manage email preferences in the Alerts page.")
    response=httpx.post(ENDPOINT,headers={"api-key":key,"accept":"application/json"},
        json={"sender":{"name":"PipeWatch 2.0","email":sender},"to":[{"email":row["email"]}],
              "subject":"PipeWatch | Confirmed simulated leak","textContent":text,
              "headers":{"idempotencyKey":str(row["id"])}},
        timeout=8,follow_redirects=False)
    # Accepted is not proof of delivery to the mailbox.
    return response.status_code==201


def dispatch(connection,org):
    cfg=config()
    if cfg is None:
        return
    for _ in range(MAX_BATCH):
        try:
            with connection() as conn:
                row=claim(conn,org)
            if row is None:
                return
            accepted=False
            try:
                accepted=send(cfg,row)
            except Exception:
                # Do not log addresses, credentials, request body, or provider response.
                logging.getLogger("uvicorn.error").warning("PipeWatch email submission not confirmed")
            with connection() as conn:
                conn.execute("""
                  UPDATE pipewatch.notifications SET state=%s,sent_at=CASE WHEN %s THEN now() ELSE NULL END
                  WHERE id=%s AND org_id=%s AND channel='email' AND attempts=1 AND state='pending'
                """,("sent" if accepted else "failed",accepted,row["id"],org))
        except Exception:
            logging.getLogger("uvicorn.error").warning("PipeWatch email dispatch unavailable")
            return
