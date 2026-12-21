-- PipeWatch 2.0 initial schema. Apply only to the isolated v2 development database.
-- No old website data is imported. Application authorization and runtime roles are separate implementation tasks.
-- Geographic coordinates use WGS84 (longitude, latitude). Hardware mode is for validated test rigs only.
BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA IF NOT EXISTS pipewatch;

CREATE TABLE pipewatch.users (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email text NOT NULL CHECK (length(email) BETWEEN 3 AND 320),
 display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 100),
 password_hash text, google_subject text UNIQUE, email_verified_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK (password_hash IS NOT NULL OR google_subject IS NOT NULL)
);

CREATE UNIQUE INDEX users_email_ci ON pipewatch.users (lower(email));

CREATE TABLE pipewatch.organizations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL CHECK (length(name) BETWEEN 2 AND 100),
 created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE pipewatch.memberships (
 org_id uuid NOT NULL REFERENCES pipewatch.organizations(id), user_id uuid NOT NULL REFERENCES pipewatch.users(id),
 role text NOT NULL CHECK (role IN ('admin','engineer','operator','viewer')),
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id,user_id)
);

CREATE TABLE pipewatch.sessions (
 token_hash text PRIMARY KEY, user_id uuid NOT NULL REFERENCES pipewatch.users(id),
 expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX sessions_expiry_idx ON pipewatch.sessions (expires_at);

CREATE TABLE pipewatch.pipelines (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL REFERENCES pipewatch.organizations(id),
 name text NOT NULL CHECK (length(name) BETWEEN 2 AND 120), description text NOT NULL DEFAULT '',
 mode text NOT NULL DEFAULT 'simulation' CHECK (mode IN ('simulation','hardware_test')),
 route geometry(LineString,4326) NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE (org_id,id), UNIQUE (org_id,name),
 CHECK (ST_IsValid(route) AND NOT ST_IsEmpty(route) AND ST_NPoints(route) >= 2
   AND ST_XMin(route) >= -180 AND ST_XMax(route) <= 180 AND ST_YMin(route) >= -90 AND ST_YMax(route) <= 90)
);

CREATE INDEX pipelines_route_gix ON pipewatch.pipelines USING gist (route);

CREATE TABLE pipewatch.stations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, pipeline_id uuid NOT NULL,
 name text NOT NULL CHECK (length(name) BETWEEN 1 AND 100), station_code text NOT NULL,
 sequence_no integer NOT NULL CHECK (sequence_no > 0), location geometry(Point,4326) NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY (org_id,pipeline_id) REFERENCES pipewatch.pipelines(org_id,id),
 UNIQUE (org_id,pipeline_id,id), UNIQUE (org_id,pipeline_id,station_code), UNIQUE (org_id,pipeline_id,sequence_no),
 CHECK (NOT ST_IsEmpty(location) AND ST_X(location) BETWEEN -180 AND 180 AND ST_Y(location) BETWEEN -90 AND 90)
);

CREATE INDEX stations_location_gix ON pipewatch.stations USING gist (location);

CREATE TABLE pipewatch.pipeline_sections (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, pipeline_id uuid NOT NULL,
 upstream_station_id uuid NOT NULL, downstream_station_id uuid NOT NULL, section_no integer NOT NULL CHECK (section_no > 0),
 FOREIGN KEY (org_id,pipeline_id,upstream_station_id) REFERENCES pipewatch.stations(org_id,pipeline_id,id),
 FOREIGN KEY (org_id,pipeline_id,downstream_station_id) REFERENCES pipewatch.stations(org_id,pipeline_id,id),
 CHECK (upstream_station_id <> downstream_station_id),
 UNIQUE (org_id,pipeline_id,id), UNIQUE (org_id,pipeline_id,section_no)
);

CREATE TABLE pipewatch.sensors (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, pipeline_id uuid NOT NULL, station_id uuid NOT NULL,
 sensor_code text NOT NULL, measurement text NOT NULL CHECK (measurement IN ('flow','pressure','temperature')),
 enabled boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY (org_id,pipeline_id,station_id) REFERENCES pipewatch.stations(org_id,pipeline_id,id),
 UNIQUE (org_id,sensor_code), UNIQUE (org_id,pipeline_id,station_id,id)
);

CREATE TABLE pipewatch.station_readings (
 org_id uuid NOT NULL, pipeline_id uuid NOT NULL, station_id uuid NOT NULL,
 observed_at timestamptz NOT NULL,
 source text NOT NULL CHECK (source IN ('simulation','hardware_test')),
 flow_m3_h double precision NOT NULL CHECK (flow_m3_h >= 0 AND flow_m3_h < 'Infinity'::float8),
 pressure_bar double precision NOT NULL CHECK (pressure_bar >= 0 AND pressure_bar < 'Infinity'::float8),
 temperature_c double precision CHECK (temperature_c > '-Infinity'::float8 AND temperature_c < 'Infinity'::float8),
 PRIMARY KEY (org_id,pipeline_id,station_id,observed_at),
 FOREIGN KEY (org_id,pipeline_id,station_id) REFERENCES pipewatch.stations(org_id,pipeline_id,id)
);

CREATE INDEX readings_pipeline_time_idx ON pipewatch.station_readings (org_id,pipeline_id,observed_at DESC);

CREATE TABLE pipewatch.pipeline_simulations (
 org_id uuid NOT NULL, pipeline_id uuid NOT NULL, state jsonb NOT NULL DEFAULT '{}'::jsonb,
 updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id,pipeline_id),
 FOREIGN KEY (org_id,pipeline_id) REFERENCES pipewatch.pipelines(org_id,id)
);

CREATE TABLE pipewatch.incidents (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, pipeline_id uuid NOT NULL, section_id uuid NOT NULL,
 detected_at timestamptz NOT NULL DEFAULT now(), state text NOT NULL DEFAULT 'open' CHECK (state IN ('open','acknowledged','resolved')),
 source text NOT NULL CHECK (source IN ('simulation','hardware_test')),
 flow_loss_pct double precision NOT NULL CHECK (flow_loss_pct >= 0 AND flow_loss_pct <= 100),
 pressure_deficit_bar double precision NOT NULL CHECK (pressure_deficit_bar >= 0 AND pressure_deficit_bar < 'Infinity'::float8),
 estimated_loss_m3 double precision NOT NULL DEFAULT 0 CHECK (estimated_loss_m3 >= 0 AND estimated_loss_m3 < 'Infinity'::float8),
 acknowledged_by uuid, acknowledged_at timestamptz, resolved_by uuid, resolved_at timestamptz, resolution_note text,
 UNIQUE (org_id,id),
 FOREIGN KEY (org_id,pipeline_id,section_id) REFERENCES pipewatch.pipeline_sections(org_id,pipeline_id,id),
 FOREIGN KEY (org_id,acknowledged_by) REFERENCES pipewatch.memberships(org_id,user_id),
 FOREIGN KEY (org_id,resolved_by) REFERENCES pipewatch.memberships(org_id,user_id),
 CHECK (state <> 'resolved' OR (resolved_at IS NOT NULL AND resolved_by IS NOT NULL))
);

CREATE UNIQUE INDEX incidents_one_active_section ON pipewatch.incidents (org_id,pipeline_id,section_id) WHERE state IN ('open','acknowledged');

CREATE INDEX incidents_org_time_idx ON pipewatch.incidents (org_id,detected_at DESC);

CREATE TABLE pipewatch.incident_reports (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, incident_id uuid NOT NULL,
 model text NOT NULL, report jsonb NOT NULL, generated_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY (org_id,incident_id) REFERENCES pipewatch.incidents(org_id,id), UNIQUE (org_id,incident_id)
);

CREATE TABLE pipewatch.notification_preferences (
 org_id uuid NOT NULL, user_id uuid NOT NULL, in_app boolean NOT NULL DEFAULT true, email boolean NOT NULL DEFAULT false,
 PRIMARY KEY (org_id,user_id), FOREIGN KEY (org_id,user_id) REFERENCES pipewatch.memberships(org_id,user_id)
);

CREATE TABLE pipewatch.notifications (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, incident_id uuid NOT NULL, recipient_user_id uuid NOT NULL,
 channel text NOT NULL CHECK (channel IN ('in_app','email','sms','whatsapp')),
 state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','sent','failed','read')),
 created_at timestamptz NOT NULL DEFAULT now(), sent_at timestamptz, read_at timestamptz, attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
 FOREIGN KEY (org_id,incident_id) REFERENCES pipewatch.incidents(org_id,id),
 FOREIGN KEY (org_id,recipient_user_id) REFERENCES pipewatch.memberships(org_id,user_id),
 UNIQUE (org_id,incident_id,recipient_user_id,channel)
);

CREATE INDEX notifications_recipient_idx ON pipewatch.notifications (org_id,recipient_user_id,created_at DESC);

CREATE TABLE pipewatch.conversations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, user_id uuid NOT NULL,
 title text NOT NULL DEFAULT 'New conversation', created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE (org_id,id), FOREIGN KEY (org_id,user_id) REFERENCES pipewatch.memberships(org_id,user_id)
);

CREATE TABLE pipewatch.messages (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), org_id uuid NOT NULL, conversation_id uuid NOT NULL,
 role text NOT NULL CHECK (role IN ('user','assistant')), content text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY (org_id,conversation_id) REFERENCES pipewatch.conversations(org_id,id)
);

CREATE INDEX messages_conversation_idx ON pipewatch.messages (org_id,conversation_id,created_at);

CREATE TABLE pipewatch.audit_logs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, org_id uuid NOT NULL REFERENCES pipewatch.organizations(id),
 actor_user_id uuid, action text NOT NULL, resource_type text NOT NULL, resource_id uuid, details jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY (org_id,actor_user_id) REFERENCES pipewatch.memberships(org_id,user_id)
);

CREATE INDEX audit_org_time_idx ON pipewatch.audit_logs (org_id,created_at DESC);

COMMIT;
