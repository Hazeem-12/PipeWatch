"""Tenant-scoped pipeline mapping. No real telemetry or control commands."""
from __future__ import annotations

import json
import math
from datetime import datetime
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator

EDIT_ROLES = ("admin", "engineer")
MAX_PIPELINES = 25


class StationInput(BaseModel):
    vertex_index: int = Field(ge=0, le=99)
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def name_clean(cls, val):
        val = val.strip()
        if not val:
            raise ValueError("Station name is required")
        return val


class PipelineInput(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    coordinates: list[tuple[float, float]] = Field(min_length=2, max_length=100)
    stations: list[StationInput] = Field(min_length=2, max_length=20)

    @field_validator("name")
    @classmethod
    def name_clean(cls, val):
        val = val.strip()
        if len(val) < 2:
            raise ValueError("Enter a pipeline name")
        return val

    @field_validator("coordinates")
    @classmethod
    def coords_valid(cls, coordinates):
        out = []
        for lon, lat in coordinates:
            if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -85 <= lat <= 85):
                raise ValueError("Invalid longitude or latitude")
            point = (round(lon, 6), round(lat, 6))
            if point in out:
                raise ValueError("Each route point must be distinct")
            if out and abs(point[0] - out[-1][0]) > 180:
                raise ValueError("Routes crossing the antimeridian are not supported yet")
            out.append(point)
        return out

    @model_validator(mode="after")
    def stations_on_route(self):
        indexes = [s.vertex_index for s in self.stations]
        if indexes != sorted(set(indexes)) or indexes[0] != 0 or indexes[-1] != len(self.coordinates) - 1:
            raise ValueError("Stations must be ordered, distinct route vertices and include both endpoints")
        return self


class PipelineUpdate(PipelineInput):
    revision: datetime


def geojson(data):
    return json.dumps({"type": "LineString", "coordinates": data.coordinates})


def pipe_row(conn, org_id, pipeline_id, *, lock=False):
    row = conn.execute("""
        SELECT id,name,description,mode,updated_at,
          ST_AsGeoJSON(route)::jsonb AS route,
          ST_Length(route::geography)/1000 AS length_km
        FROM pipewatch.pipelines WHERE org_id=%s AND id=%s
    """ + (" FOR UPDATE" if lock else ""), (org_id,pipeline_id)).fetchone()
    if not row:
        raise HTTPException(404,"Pipeline not found.")
    return row


def details(conn, org_id, pipeline_id):
    row = pipe_row(conn,org_id,pipeline_id)
    coordinates = row["route"]["coordinates"]
    stations = conn.execute("""
        SELECT id,name,station_code,sequence_no,ST_X(location) AS longitude,ST_Y(location) AS latitude
        FROM pipewatch.stations WHERE org_id=%s AND pipeline_id=%s ORDER BY sequence_no
    """, (org_id,pipeline_id)).fetchall()
    index = {tuple(p): i for i,p in enumerate(coordinates)}
    for station in stations:
        station["vertex_index"] = index.get((round(station["longitude"],6),round(station["latitude"],6)))
    return {**row,"stations":stations,"section_count":max(0,len(stations)-1)}


def insert_stations(conn, org_id, pipeline_id, data):
    # Stable station IDs link sections to future readings and incidents.
    ids = []
    for seq, station in enumerate(data.stations,1):
        lon,lat = data.coordinates[station.vertex_index]
        result = conn.execute("""
            INSERT INTO pipewatch.stations(org_id,pipeline_id,name,station_code,sequence_no,location)
            VALUES (%s,%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326)) RETURNING id
        """,(org_id,pipeline_id,station.name,f"S{seq:02d}",seq,lon,lat)).fetchone()
        ids.append(result["id"])
    for seq, (up, down) in enumerate(zip(ids,ids[1:]),1):
        conn.execute("""
            INSERT INTO pipewatch.pipeline_sections(org_id,pipeline_id,upstream_station_id,downstream_station_id,section_no)
            VALUES (%s,%s,%s,%s,%s)
        """,(org_id,pipeline_id,up,down,seq))


def has_monitoring_data(conn, org_id, pipeline_id):
    return conn.execute("""
      SELECT EXISTS(SELECT 1 FROM pipewatch.sensors WHERE org_id=%s AND pipeline_id=%s)
      OR EXISTS(SELECT 1 FROM pipewatch.station_readings WHERE org_id=%s AND pipeline_id=%s)
      OR EXISTS(SELECT 1 FROM pipewatch.incidents WHERE org_id=%s AND pipeline_id=%s)
      OR EXISTS(SELECT 1 FROM pipewatch.pipeline_simulations WHERE org_id=%s AND pipeline_id=%s) AS active
    """, (org_id,pipeline_id)*4).fetchone()["active"]


def build_router(connection, signed_in, membership, audit):
    router = APIRouter(prefix="/api/v2/organizations/{org_id}/pipelines", tags=["Private pipeline mapping"])

    @router.get("")
    def list_pipelines(org_id: UUID, request: Request):
        with connection() as conn:
            user=signed_in(conn,request)
            membership(conn,org_id,user["id"])
            return conn.execute("""
              SELECT p.id,p.name,p.description,p.mode,p.updated_at,ST_Length(p.route::geography)/1000 AS length_km,
                (SELECT count(*) FROM pipewatch.stations s WHERE s.org_id=p.org_id AND s.pipeline_id=p.id) AS station_count
              FROM pipewatch.pipelines p WHERE org_id=%s ORDER BY p.created_at,p.id
            """,(org_id,)).fetchall()

    @router.get("/{pipeline_id}")
    def get_pipeline(org_id: UUID, pipeline_id: UUID, request: Request):
        with connection() as conn:
            user=signed_in(conn,request)
            membership(conn,org_id,user["id"])
            return details(conn,org_id,pipeline_id)

    @router.post("",status_code=201)
    def create_pipeline(org_id: UUID, data: PipelineInput, request: Request):
        try:
            with connection() as conn:
                user=signed_in(conn,request)
                membership(conn,org_id,user["id"],EDIT_ROLES)
                # Serialize quota checks per workspace.
                conn.execute("SELECT id FROM pipewatch.organizations WHERE id=%s FOR UPDATE",(org_id,))
                if conn.execute("SELECT count(*) AS n FROM pipewatch.pipelines WHERE org_id=%s",(org_id,)).fetchone()["n"] >= MAX_PIPELINES:
                    raise HTTPException(409,"Development pipeline limit reached.")
                row=conn.execute("""
                  INSERT INTO pipewatch.pipelines(org_id,name,description,route,mode)
                  VALUES (%s,%s,%s,ST_SetSRID(ST_GeomFromGeoJSON(%s),4326),'simulation') RETURNING id
                """,(org_id,data.name,data.description,geojson(data))).fetchone()
                pipeline_id=row["id"]
                insert_stations(conn,org_id,pipeline_id,data)
                audit(conn,org_id,user["id"],"pipeline.created","pipeline",pipeline_id)
                return details(conn,org_id,pipeline_id)
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409,"A pipeline with this name already exists in the workspace.") from None

    @router.put("/{pipeline_id}")
    def update_pipeline(org_id: UUID, pipeline_id: UUID, data: PipelineUpdate, request: Request):
        try:
            with connection() as conn:
                user=signed_in(conn,request)
                membership(conn,org_id,user["id"],EDIT_ROLES)
                row=pipe_row(conn,org_id,pipeline_id,lock=True)
                if row["updated_at"] != data.revision:
                    raise HTTPException(409,"This pipeline has changed. Reopen it before editing.")
                if has_monitoring_data(conn,org_id,pipeline_id):
                    raise HTTPException(409,"A monitored pipeline cannot have its route or stations changed.")
                old=conn.execute("""
                    SELECT id FROM pipewatch.stations WHERE org_id=%s AND pipeline_id=%s ORDER BY sequence_no
                """,(org_id,pipeline_id)).fetchall()
                if len(old)!=len(data.stations):
                    raise HTTPException(409,"Keep the same station count when editing an existing route.")
                conn.execute("""
                    UPDATE pipewatch.pipelines SET name=%s,description=%s,route=ST_SetSRID(ST_GeomFromGeoJSON(%s),4326),updated_at=now()
                    WHERE org_id=%s AND id=%s
                """,(data.name,data.description,geojson(data),org_id,pipeline_id))
                for current, station in zip(old,data.stations):
                    lon,lat=data.coordinates[station.vertex_index]
                    conn.execute("""
                        UPDATE pipewatch.stations SET name=%s,location=ST_SetSRID(ST_MakePoint(%s,%s),4326)
                        WHERE org_id=%s AND pipeline_id=%s AND id=%s
                    """,(station.name,lon,lat,org_id,pipeline_id,current["id"]))
                audit(conn,org_id,user["id"],"pipeline.updated","pipeline",pipeline_id)
                return details(conn,org_id,pipeline_id)
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409,"A pipeline with this name already exists in the workspace.") from None

    return router
