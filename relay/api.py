from __future__ import annotations
import hmac
import os
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from typing import Literal
from runner import Runner, PRESETS, SOURCE, safe_source

class Setup(BaseModel):
    preset: Literal["360p15","480p24","720p30","1080p30"]="480p24"
class Action(BaseModel):
    kind: Literal["click","drag","wheel"]
    x: float=Field(ge=0,le=1)
    y: float=Field(ge=0,le=1)
    x2: float=Field(default=0,ge=0,le=1)
    y2: float=Field(default=0,ge=0,le=1)
    delta: int=Field(default=0,ge=-1200,le=1200)

def create_app(runner=None, token=None, origins=None, auto_start=None, default_preset=None):
    token=token if token is not None else os.getenv("RELAY_TOKEN","")
    if len(token)<16 or len(token)>200 or token=="CHANGE_ME_WITH_A_LONG_RANDOM_TOKEN":
        raise RuntimeError("Set RELAY_TOKEN to a random secret of at least 16 characters.")
    if origins is None: origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS","https://rogue-dev-studio.github.io").split(",") if x.strip()]
    if not origins or "*" in origins: raise RuntimeError("ALLOWED_ORIGINS must be explicit.")
    if runner is None:
        key=os.getenv("YOUTUBE_STREAM_KEY","").strip()
        if key and not re.fullmatch(r"[A-Za-z0-9_-]{8,120}",key):
            raise RuntimeError("YOUTUBE_STREAM_KEY has an invalid format.")
        source=os.getenv("SOURCE_URL",SOURCE)
        if not safe_source(source): raise RuntimeError("SOURCE_URL must point to the trusted ecosystem simulator.")
        runner=Runner(key,source,os.getenv("PROFILE_DIR","/data/browser"))
        # Avoid exposing secrets to browser/Playwright subprocess environments.
        os.environ.pop("RELAY_TOKEN",None)
        os.environ.pop("YOUTUBE_STREAM_KEY",None)
    preset=default_preset or os.getenv("DEFAULT_PRESET","480p24")
    if preset not in PRESETS: raise RuntimeError("DEFAULT_PRESET invalid.")
    boot=auto_start if auto_start is not None else os.getenv("AUTO_START","false").lower()=="true"

    @asynccontextmanager
    async def lifespan(app):
        if boot and runner.key:await runner.request("stream",preset)
        yield
        await runner.shutdown()

    app=FastAPI(title="RogueCast Cloud",version="2.0.0",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST"],allow_headers=["Authorization","Content-Type"],max_age=600)

    @app.middleware("http")
    async def no_store(request,call_next):
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        return response

    async def auth(authorization:str|None=Header(default=None)):
        if not authorization or not authorization.startswith("Bearer ") or not hmac.compare_digest(authorization[7:].encode(),token.encode()):
            raise HTTPException(401,"Token relay tidak valid.")
    @app.get("/health")
    @app.get("/")
    async def health(): return {"service":"roguecast-cloud","version":"2.0.0","ok":True}
    @app.get("/api/status",dependencies=[Depends(auth)])
    async def status():return runner.status()
    async def request_mode(mode,preset):
        try:return await runner.request(mode,preset)
        except ValueError as e:raise HTTPException(409,str(e)) from None
    @app.post("/api/prepare",dependencies=[Depends(auth)])
    async def prepare(data:Setup):return await request_mode("preview",data.preset)
    @app.post("/api/start",dependencies=[Depends(auth)])
    async def start(data:Setup):return await request_mode("stream",data.preset)
    @app.post("/api/pause",dependencies=[Depends(auth)])
    async def pause():return await request_mode("preview",None)
    @app.post("/api/stop",dependencies=[Depends(auth)])
    async def stop():return await runner.stop()
    @app.get("/api/preview",dependencies=[Depends(auth)])
    async def preview():
        try:return Response(await runner.screenshot(),media_type="image/jpeg")
        except Exception:raise HTTPException(503,"Preview belum siap atau sedang sibuk.")from None
    @app.post("/api/action",dependencies=[Depends(auth)])
    async def action(data:Action):
        try:await runner.action(data)
        except Exception:raise HTTPException(503,"Scene belum siap atau sedang sibuk.")from None
        return {"ok":True}
    return app

if __name__=="__main__":
    import uvicorn
    uvicorn.run(create_app(),host="0.0.0.0",port=int(os.getenv("PORT","10000")),workers=1,access_log=False)
