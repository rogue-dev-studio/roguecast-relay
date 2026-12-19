"""Authenticated browser-WebM -> YouTube RTMPS relay; one concurrent stream."""
import asyncio
import hmac
import json
import os
import re
import signal
from dataclasses import dataclass
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

YOUTUBE = "rtmps://a.rtmps.youtube.com:443/live2/"
KEY_RE = re.compile(r"[A-Za-z0-9_-]{8,120}\Z")

@dataclass(frozen=True)
class Settings:
    key: str
    height: int
    fps: int
    bitrate: int
    has_audio: bool

def parse_start(raw, token):
    if not isinstance(raw,str) or len(raw)>4096:
        raise ValueError("Handshake tidak valid.")
    try:
        data=json.loads(raw)
    except (ValueError,TypeError):
        raise ValueError("Handshake tidak valid.") from None
    if not isinstance(data,dict) or data.get("type")!="start":
        raise ValueError("Handshake tidak valid.")
    supplied=data.get("token")
    if not isinstance(supplied,str) or not hmac.compare_digest(supplied.encode(),token.encode()):
        raise ValueError("Token relay tidak valid.")
    key=data.get("key")
    if not isinstance(key,str) or not KEY_RE.fullmatch(key):
        raise ValueError("Stream key tidak valid.")
    h,fps,b,a=(data.get(k) for k in ("height","fps","bitrate","hasAudio"))
    if type(h) is not int or h not in (720,1080) or type(fps) is not int or fps not in (30,60) or type(b) is not int or not 1000<=b<=12000 or type(a) is not bool:
        raise ValueError("Pengaturan encoder tidak valid.")
    return Settings(key,h,fps,b,a)

def ffmpeg_args(s, output_override=None):
    w=s.height*16//9
    output=output_override or YOUTUBE+s.key
    args=["ffmpeg","-hide_banner","-loglevel","warning","-nostats","-progress","pipe:2","-nostdin",
          "-fflags","+genpts","-f","webm","-i","pipe:0"]
    if not s.has_audio:
        args += ["-f","lavfi","-i","anullsrc=channel_layout=stereo:sample_rate=44100"]
    args += ["-map","0:v:0","-map","0:a:0" if s.has_audio else "1:a:0",
             "-vf",f"scale={w}:{s.height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{s.height}:(ow-iw)/2:(oh-ih)/2,setsar=1",
             "-r",str(s.fps),"-c:v","libx264","-preset","veryfast","-tune","zerolatency",
             "-pix_fmt","yuv420p","-g",str(s.fps*2),"-keyint_min",str(s.fps*2),"-sc_threshold","0",
             "-b:v",f"{s.bitrate}k","-maxrate",f"{s.bitrate}k","-bufsize",f"{s.bitrate*2}k",
             "-c:a","aac","-b:a","128k","-ar","44100","-ac","2","-shortest",
             "-f","flv","-flvflags","no_duration_filesize",output]
    return args

class Relay:
    def __init__(self,token,output_override=None):
        self.token=token
        self.lock=asyncio.Lock()
        # Test harness may inject a temporary LOCAL file; not exposed over HTTP or env.
        self.output_override=output_override

    async def send(self,ws,kind,**fields):
        try: await ws.send(json.dumps({"type":kind,**fields}))
        except ConnectionClosed: pass

    async def handle(self,ws):
        if ws.request.path!="/live":
            await ws.close(code=1008,reason="Invalid path")
            return
        try:
            raw=await asyncio.wait_for(ws.recv(),timeout=10)
            cfg=parse_start(raw,self.token)
            del raw
        except ValueError as e:
            await self.send(ws,"error",message=str(e))
            await ws.close(code=1008)
            return
        except (TimeoutError,ConnectionClosed):
            await ws.close()
            return
        if self.lock.locked():
            await self.send(ws,"error",message="Relay sedang digunakan. Hanya satu stream aktif.")
            await ws.close(code=1013)
            return
        async with self.lock:
            await self.run_stream(ws,cfg)

    async def run_stream(self,ws,cfg):
        proc=None
        monitor=None
        reader=None
        proc_wait=None
        normal_stop=False
        try:
            proc=await asyncio.create_subprocess_exec(*ffmpeg_args(cfg,self.output_override),
                stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE)
            await self.send(ws,"ready")
            async def monitor_progress():
                published=False
                # Discard stderr diagnostics: they may include confidential RTMPS key.
                while line:=await proc.stderr.readline():
                    if not published and line.startswith(b"out_time_us="):
                        try:
                            if int(line.split(b"=",1)[1])>0:
                                published=True
                                await self.send(ws,"publishing")
                        except ValueError: pass
            monitor=asyncio.create_task(monitor_progress())
            proc_wait=asyncio.create_task(proc.wait())
            while True:
                reader=asyncio.create_task(ws.recv())
                done,_=await asyncio.wait({reader,proc_wait},timeout=30,return_when=asyncio.FIRST_COMPLETED)
                if not done:
                    await self.send(ws,"error",message="Tidak ada video diterima selama 30 detik.")
                    break
                if proc_wait in done:
                    await self.send(ws,"error",message="FFmpeg berhenti. Periksa stream key, koneksi YouTube dan ketersediaan CPU.")
                    break
                data=reader.result()
                reader=None
                if isinstance(data,str):
                    try: event=json.loads(data)
                    except (ValueError,TypeError): event=None
                    if isinstance(event,dict) and event.get("type")=="stop":
                        normal_stop=True
                        break
                    await self.send(ws,"error",message="Pesan relay tidak valid.")
                    break
                if data:
                    proc.stdin.write(data)
                    await asyncio.wait_for(proc.stdin.drain(),timeout=12)
        except ConnectionClosed:
            pass
        except (BrokenPipeError,ConnectionResetError,TimeoutError):
            await self.send(ws,"error",message="FFmpeg tidak dapat menerima video. Periksa koneksi/kapasitas server.")
        except OSError:
            await self.send(ws,"error",message="FFmpeg tidak dapat dijalankan. Periksa instalasi relay.")
        finally:
            if reader is not None:
                reader.cancel()
                await asyncio.gather(reader,return_exceptions=True)
            if proc is not None:
                if proc.stdin and not proc.stdin.is_closing(): proc.stdin.close()
                try: await asyncio.wait_for(proc.wait(),timeout=8 if normal_stop else 2)
                except TimeoutError:
                    try: proc.terminate()
                    except ProcessLookupError: pass
                    try: await asyncio.wait_for(proc.wait(),timeout=3)
                    except TimeoutError:
                        try: proc.kill()
                        except ProcessLookupError: pass
                        await proc.wait()
            if proc_wait is not None:
                await asyncio.gather(proc_wait,return_exceptions=True)
            if monitor is not None:
                monitor.cancel()
                await asyncio.gather(monitor,return_exceptions=True)
            if normal_stop: await self.send(ws,"stopped")
            await ws.close()

async def main():
    token=os.getenv("RELAY_TOKEN","")
    origins=[x.strip() for x in os.getenv("ALLOWED_ORIGINS","https://rogue-dev-studio.github.io").split(",") if x.strip()]
    if not 16<=len(token)<=200 or token=="CHANGE_ME_WITH_A_LONG_RANDOM_TOKEN":
        raise SystemExit("Set RELAY_TOKEN to a unique random secret (at least 16 characters).")
    if not origins or "*" in origins or not all(o.startswith(("https://","http://localhost:","http://127.0.0.1:")) for o in origins):
        raise SystemExit("Configure explicit ALLOWED_ORIGINS; never use *.")
    host=os.getenv("RELAY_HOST","127.0.0.1")
    port=int(os.getenv("RELAY_PORT","8765"))
    relay=Relay(token)
    stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    for sig in (signal.SIGINT,signal.SIGTERM):
        try:loop.add_signal_handler(sig,stop.set)
        except NotImplementedError:pass
    async with serve(relay.handle,host,port,origins=origins,max_size=8*1024*1024,max_queue=8,
                     compression=None,ping_interval=20,ping_timeout=20,close_timeout=5):
        print(f"RogueCast relay listening on {host}:{port}/live (one stream).",flush=True)
        await stop.wait()

if __name__=="__main__":
    asyncio.run(main())
