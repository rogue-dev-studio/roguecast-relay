"""Cloud rendering and RTMPS supervisor. No browser or encoder runs in the dashboard."""
from __future__ import annotations
import asyncio
import contextlib
import os
import re
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

PRESETS = {
    "360p15": (640,360,15,700),
    "480p24": (854,480,24,1200),
    "720p30": (1280,720,30,3000),
    "1080p30": (1920,1080,30,6000),
}
SOURCE = "https://rogue-dev-studio.github.io/ecosystem-simulator/"
YOUTUBE = "rtmps://a.rtmps.youtube.com:443/live2/"
DISPLAY = ":99"

def safe_source(url: str) -> bool:
    try:
        u=urlsplit(url)
        return (u.scheme=="https" and u.hostname=="rogue-dev-studio.github.io"
                and u.netloc=="rogue-dev-studio.github.io" and not u.username
                and u.path.startswith("/ecosystem-simulator/"))
    except ValueError:
        return False

def ffmpeg_command(preset: str, stream_key: str, *, output_override: str|None=None):
    width,height,fps,kbps=PRESETS[preset]
    return ["ffmpeg","-hide_banner","-loglevel","error","-nostats","-nostdin",
        "-progress","pipe:1","-stats_period","1",
        "-thread_queue_size","256","-f","x11grab","-draw_mouse","0","-video_size",f"{width}x{height}",
        "-framerate",str(fps),"-i",DISPLAY+".0+0,0",
        "-f","lavfi","-i","anullsrc=channel_layout=stereo:sample_rate=44100",
        "-map","0:v:0","-map","1:a:0",
        "-c:v","libx264","-preset","ultrafast","-tune","zerolatency","-threads","2",
        "-pix_fmt","yuv420p","-r",str(fps),"-g",str(fps*2),"-keyint_min",str(fps*2),"-sc_threshold","0",
        "-b:v",f"{kbps}k","-maxrate",f"{kbps}k","-bufsize",f"{kbps*2}k",
        "-c:a","aac","-b:a","96k","-ar","44100","-ac","2",
        "-f","flv","-flvflags","no_duration_filesize",output_override or YOUTUBE+stream_key]

def child_env():
    return {k:v for k,v in os.environ.items() if k not in {"RELAY_TOKEN","YOUTUBE_STREAM_KEY"}}

def memory_metrics():
    try:
        used=int(Path("/sys/fs/cgroup/memory.current").read_text().strip())
        raw=Path("/sys/fs/cgroup/memory.max").read_text().strip()
        return {"used_mb":round(used/1048576,1),"limit_mb":None if raw=="max" else round(int(raw)/1048576,1)}
    except (OSError,ValueError):
        return {"used_mb":None,"limit_mb":None}

def resource_info():
    mem=memory_metrics()
    parts=[]
    if mem["used_mb"] is not None:
        parts.append(f"RAM {mem['used_mb']:.0f}/{mem['limit_mb'] or '?'} MB")
    try:
        quota,period=Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota!="max":parts.append(f"CPU quota {int(quota)/int(period):.2f}")
    except (OSError,ValueError,ZeroDivisionError):pass
    try:
        counts=dict(line.split() for line in Path("/sys/fs/cgroup/memory.events").read_text().splitlines())
        parts.append(f"OOM kill {counts.get('oom_kill','?')}")
    except (OSError,ValueError):pass
    return " · ".join(parts) or "Resource metrics belum tersedia."

def safe_detail(value,stream_key="",limit=550):
    # Only browser/source diagnostics are shown; never expose stream key or credentials.
    data=str(value)
    if stream_key:data=data.replace(stream_key,"[REDACTED]")
    data=re.sub(r"(?i)(rtmps?://[^\s]+)","[RTMP URL REDACTED]",data)
    data=re.sub(r"(?i)authorization\s*[:=]\s*bearer\s+[^\s,;]+","Authorization: [REDACTED]",data)
    data=re.sub(r"(?i)\bbearer\s+[^\s,;]+","Bearer [REDACTED]",data)
    data=re.sub(r"(?i)(authorization|token|stream_key)([=: ]+)[^\s,;]+",r"\1\2[REDACTED]",data)
    data=" ".join(data.split())
    return data[:limit] or "(tidak ada detail)"

async def terminate(proc, wait=5):
    if proc is None or proc.returncode is not None: return
    with contextlib.suppress(ProcessLookupError): proc.terminate()
    try: await asyncio.wait_for(proc.wait(),wait)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError): proc.kill()
        await proc.wait()

class Runner:
    def __init__(self,key,source=SOURCE,profile_dir="/data/browser"):
        self.key=key
        self.source=source
        self.profile_dir=profile_dir
        self.desired="idle"
        self.state="idle"
        self.preset="480p24"
        self.task=None
        self.control_lock=asyncio.Lock()
        self.page_lock=asyncio.Lock()
        self.page=None
        self.browser=None
        self.playwright=None
        self.xvfb=None
        self.encoder=None
        self.progress_task=None
        self.started_at=None
        self.last_progress=0
        self.stats={}
        self.retry_count=0
        self.logs=deque(maxlen=40)
        self.last_error=None
        self._cpu_sample=None
        self.phase="idle"

    def event(self,msg):
        self.logs.append({"time":int(time.time()),"message":msg})
        print("[RogueCast] "+msg,flush=True)
    def stage(self,phase,msg):
        self.phase=phase
        self.event(msg+" | "+resource_info())
    def status(self):
        width,height,fps,bitrate=PRESETS[self.preset]
        return {"version":"2.0.0","state":self.state,"desired":self.desired,"preset":self.preset,
            "phase":self.phase,"source":self.source,"key_configured":bool(self.key),"resolution":f"{width}×{height}",
            "target_fps":fps,"target_bitrate":bitrate,"preview_ready":self.page is not None and not self.page.is_closed() and self.state not in ("starting","stopping","reconnecting","idle","error"),
            "uptime":round(time.monotonic()-self.started_at) if self.started_at else 0,
            "stats":dict(self.stats),"memory":memory_metrics(),"retry_count":self.retry_count,
            "last_error":self.last_error,"logs":list(self.logs)}
    async def request(self,mode,preset=None):
        async with self.control_lock:
            if mode=="stream" and not self.key: raise ValueError("YOUTUBE_STREAM_KEY belum dikonfigurasi di Render.")
            if preset is not None and preset not in PRESETS: raise ValueError("Preset video tidak valid.")
            active=self.task is not None and not self.task.done()
            if active and self.desired=="idle": raise ValueError("Runner masih berhenti; tunggu sebentar.")
            if active and preset is not None and preset!=self.preset: raise ValueError("Hentikan runner sebelum mengubah preset.")
            if preset is not None: self.preset=preset
            self.desired=mode
            if not active:
                self.last_error=None;self.retry_count=0;self.stats={};self.state="starting"
                self.task=asyncio.create_task(self.supervise(),name="roguecast-supervisor")
                self.task.add_done_callback(self._on_done)
                self.event("Runner dijadwalkan.")
            return self.status()
    def _on_done(self,task):
        # Cancellation before the coroutine starts cannot execute its finally block.
        if self.task is task and task.cancelled():
            self.desired="idle";self.state="idle"

    async def stop(self):
        async with self.control_lock:
            if self.desired=="idle" and self.state=="stopping":return self.status()
            self.desired="idle"
            if self.task and not self.task.done():
                self.state="stopping"
                # Cancel startup/retry waits promptly; cleanup is in supervisor finally.
                self.task.cancel()
                self.event("Menghentikan cloud runner.")
            else:
                self.state="idle"
        return self.status()
    async def shutdown(self):
        await self.stop()
        if self.task: await asyncio.gather(self.task,return_exceptions=True)

    async def open_scene(self):
        from playwright.async_api import async_playwright
        w,h,_,_=PRESETS[self.preset]
        Path(self.profile_dir).mkdir(parents=True,exist_ok=True)
        self.state="starting";self.stage("Xvfb","Menyiapkan virtual display.")
        self.xvfb=await asyncio.create_subprocess_exec("Xvfb",DISPLAY,"-screen","0",f"{w}x{h}x24","-nolisten","tcp","-ac",
                stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL,env=child_env())
        for _ in range(40):
            if self.xvfb.returncode is not None: raise RuntimeError("Virtual display gagal berjalan.")
            probe=await asyncio.create_subprocess_exec("xdpyinfo","-display",DISPLAY,stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL,env=child_env())
            if await probe.wait()==0: break
            await asyncio.sleep(.25)
        else: raise RuntimeError("Virtual display tidak siap.")
        self.stage("Playwright","Virtual display siap. Menyiapkan Playwright.")
        self.playwright=await asyncio.wait_for(async_playwright().start(),timeout=75)
        self.stage("Chromium launch","Menjalankan Chromium (timeout 120 detik).")
        env=child_env();env["DISPLAY"]=DISPLAY
        self.browser=await self.playwright.chromium.launch_persistent_context(self.profile_dir,
            headless=False,timeout=120000,viewport={"width":w,"height":h},screen={"width":w,"height":h},
            device_scale_factor=1,timezone_id=os.getenv("TZ","Asia/Jakarta"),env=env,
            args=["--kiosk","--window-position=0,0",f"--window-size={w},{h}","--disable-dev-shm-usage",
                  "--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader",
                  "--disable-background-timer-throttling","--disable-renderer-backgrounding","--disable-backgrounding-occluded-windows",
                  "--no-first-run","--no-default-browser-check","--hide-scrollbars",
                  "--disable-extensions","--disable-background-networking","--disable-component-update",
                  "--disable-sync","--renderer-process-limit=2","--mute-audio"],
            chromium_sandbox=False,accept_downloads=False)
        self.stage("Browser ready","Chromium berhasil dibuka.")
        # Prevent the cloud browser from navigating to arbitrary URLs; trusted origin only.
        async def restrict(route):
            req=route.request; url=req.url
            if req.is_navigation_request() and not safe_source(url) and url!="about:blank":
                await route.abort()
            else: await route.continue_()
        await self.browser.route("**/*",restrict)
        self.page=self.browser.pages[0] if self.browser.pages else await self.browser.new_page()
        samples=[0]
        def on_page_error(err):
            if samples[0]<6:
                samples[0]+=1
                self.event("JavaScript simulator: "+safe_detail(err,self.key,250))
        def on_request_failed(req):
            if samples[0]<6 and safe_source(req.url):
                samples[0]+=1
                self.event("Request simulator gagal: "+safe_detail(req.failure or "unknown",self.key,200))
        self.page.on("pageerror",on_page_error)
        self.page.on("requestfailed",on_request_failed)
        self.stage("Navigation","Membuka URL RoguePond (timeout 120 detik).")
        response=await self.page.goto(self.source,wait_until="commit",timeout=120000)
        if response is None or not response.ok or not safe_source(self.page.url):
            code=response.status if response else "tidak ada"
            raise RuntimeError(f"URL simulator tidak dapat dibuka (HTTP {code}).")
        self.stage("DOM","HTTP simulator berhasil. Menunggu DOM.")
        await self.page.wait_for_load_state("domcontentloaded",timeout=120000)
        self.stage("Canvas","DOM siap. Menunggu canvas 3D.")
        await self.page.locator("canvas").first.wait_for(state="visible",timeout=120000)
        self.stage("WebGL2","Canvas tersedia. Memeriksa context WebGL2.")
        # Reuse the simulator's WebGL2 context rather than allocating a second GPU context.
        webgl=await asyncio.wait_for(self.page.evaluate("""() => Array.from(document.querySelectorAll('canvas')).some(c => {
            try { return !!c.getContext('webgl2'); } catch { return false; }
        })"""),timeout=30)
        if not webgl: raise RuntimeError("Cloud Chromium tidak mendukung WebGL2 atau context simulator belum siap.")
        await self.page.bring_to_front()
        await asyncio.sleep(2)
        self.state="preview";self.last_error=None;self.stage("Preview","Simulator siap di cloud.")

    async def start_encoder(self):
        self.phase="FFmpeg";self.state="connecting";self.stats={};self.last_progress=time.monotonic();self.started_at=None
        self.event("Encoder FFmpeg menghubungkan YouTube.")
        self.encoder=await asyncio.create_subprocess_exec(*ffmpeg_command(self.preset,self.key),
              stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,env=child_env())
        self.progress_task=asyncio.create_task(self.read_progress(self.encoder))

    async def read_progress(self,proc):
        fields={}
        try:
            while line:=await proc.stdout.readline():
                name,sep,val=line.decode("utf-8","replace").strip().partition("=")
                if not sep: continue
                fields[name]=val
                if name=="progress":
                    self.stats={k:fields[k] for k in ("fps","bitrate","speed","frame","total_size","drop_frames") if k in fields}
                    self.last_progress=time.monotonic()
                    try:
                        if int(fields.get("out_time_us","0"))>0 and self.state=="connecting":
                            self.phase="Encoding";self.state="sending";self.started_at=time.monotonic();self.event("FFmpeg mengirim media; konfirmasi Live di YouTube Studio.")
                    except ValueError: pass
                    fields={}
        except asyncio.CancelledError: raise
        except Exception: pass

    async def close_encoder(self):
        if self.encoder:
            await terminate(self.encoder)
            self.encoder=None
        if self.progress_task:
            self.progress_task.cancel()
            await asyncio.gather(self.progress_task,return_exceptions=True)
            self.progress_task=None
        self.started_at=None

    async def close_scene(self):
        await self.close_encoder()
        async with self.page_lock:
            self.page=None
            if self.browser:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self.browser.close(),8)
                self.browser=None
            if self.playwright:
                with contextlib.suppress(Exception): await asyncio.wait_for(self.playwright.stop(),5)
                self.playwright=None
        if self.xvfb:
            await terminate(self.xvfb)
            self.xvfb=None

    async def supervise(self):
        try:
            while self.desired!="idle":
                try:
                    await self.open_scene()
                    last_check=time.monotonic()
                    encoder_failures=0
                    while self.desired!="idle":
                        if not self.page or self.page.is_closed() or self.xvfb.returncode is not None:
                            raise RuntimeError("Browser atau virtual display berhenti.")
                        now=time.monotonic()
                        if now-last_check>15:
                            async with self.page_lock:
                                await asyncio.wait_for(self.page.evaluate("() => document.readyState"),5)
                            last_check=now
                        if self.desired=="stream" and self.encoder is None:
                            await self.start_encoder()
                        elif self.desired=="preview" and self.encoder is not None:
                            await self.close_encoder()
                            self.phase="Preview";self.state="preview";self.event("Encoder dihentikan, simulator tetap berjalan.")
                        if self.encoder is not None and (self.encoder.returncode is not None or now-self.last_progress>45):
                            await self.close_encoder()
                            encoder_failures+=1;self.retry_count+=1
                            self.last_error="Encoder berhenti atau tidak memberi progres."
                            self.phase="FFmpeg reconnect";self.state="reconnecting"
                            delay=min(60,5*2**min(encoder_failures-1,4))
                            self.event(f"Encoder reconnect dalam {delay} detik. Periksa YouTube/key/CPU.")
                            await asyncio.sleep(delay)
                            if self.desired=="preview":self.state="preview"
                        if self.state=="sending" and self.started_at and now-self.started_at>60:
                            encoder_failures=0;self.last_error=None
                        await asyncio.sleep(.5)
                except asyncio.CancelledError: raise
                except Exception as exc:
                    self.retry_count+=1;self.state="reconnecting"
                    self.last_error=f"Gagal pada tahap {self.phase}: {type(exc).__name__}: {safe_detail(exc,self.key)}"
                    self.event(self.last_error)
                    self.event("Diagnostik container: "+resource_info())
                    await self.close_scene()
                    if self.desired!="idle": await asyncio.sleep(min(60,5*2**min(self.retry_count-1,4)))
        except asyncio.CancelledError:
            pass
        finally:
            self.state="stopping"
            # A single stop request cancels supervise; cleanup remains awaitable.
            await self.close_scene()
            self.desired="idle";self.state="idle";self.phase="idle";self.stats={};self.event("Cloud runner berhenti.")

    async def screenshot(self):
        if not self.page or self.page.is_closed(): raise ValueError("Preview belum siap.")
        if self.page_lock.locked(): raise ValueError("Preview sedang sibuk.")
        async with self.page_lock:
            return await self.page.screenshot(type="jpeg",quality=58,timeout=4000,scale="css")

    async def action(self,data):
        if not self.page or self.page.is_closed(): raise ValueError("Preview belum siap.")
        if self.page_lock.locked(): raise ValueError("Scene sedang sibuk.")
        w,h,_,_=PRESETS[self.preset]
        def xy(x,y): return (min(w-1,max(0,x*w)),min(h-1,max(0,y*h)))
        async with self.page_lock:
            mouse=self.page.mouse
            x,y=xy(data.x,data.y)
            if data.kind=="click":
                await mouse.click(x,y)
            elif data.kind=="drag":
                x2,y2=xy(data.x2,data.y2)
                await mouse.move(x,y);await mouse.down()
                try: await mouse.move(x2,y2,steps=12)
                finally: await mouse.up()
            elif data.kind=="wheel":
                await mouse.move(x,y);await mouse.wheel(0,data.delta)
