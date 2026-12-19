import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"relay"))
from runner import Runner,PRESETS,safe_source,ffmpeg_command
from api import create_app

TOKEN="a-test-token-not-for-production"
ORIGIN="https://rogue-dev-studio.github.io"
AUTH={"Authorization":"Bearer "+TOKEN}

class StubRunner:
    key="fake-live-key"
    def __init__(self):
        self.mode="idle";self.preset="480p24";self.actions=[]
    def status(self):
        return {"version":"2.0.0","state":self.mode,"desired":self.mode,"preset":self.preset,"key_configured":bool(self.key)}
    async def request(self,mode,preset=None):
        if mode=="stream" and not self.key:raise ValueError("Key not configured.")
        self.mode=mode
        if preset:self.preset=preset
        return self.status()
    async def stop(self):self.mode="idle";return self.status()
    async def shutdown(self):await self.stop()
    async def screenshot(self):return b"jpeg-fixture"
    async def action(self,action):self.actions.append(action)

class Tests(unittest.TestCase):
    def test_api(self):
        r=StubRunner()
        with TestClient(create_app(r,TOKEN,[ORIGIN],False)) as c:
            self.assertEqual(c.get("/health").status_code,200)
            self.assertEqual(c.get("/api/status").status_code,401)
            self.assertEqual(c.post("/api/start",json={"preset":"360p15"}).status_code,401)
            self.assertEqual(c.get("/api/status",headers={"Authorization":"Bearer wrong"}).status_code,401)
            self.assertEqual(c.get("/api/status",headers=AUTH).status_code,200)
            self.assertEqual(c.post("/api/prepare",headers=AUTH,json={"preset":"360p15"}).json()["state"],"preview")
            self.assertEqual(c.post("/api/start",headers=AUTH,json={"preset":"invalid"}).status_code,422)
            self.assertEqual(c.post("/api/start",headers=AUTH,json={"preset":"360p15"}).json()["state"],"stream")
            self.assertEqual(c.post("/api/action",headers=AUTH,json={"kind":"click","x":.5,"y":.5}).status_code,200)
            self.assertEqual(c.post("/api/action",headers=AUTH,json={"kind":"click","x":2,"y":.5}).status_code,422)
            self.assertEqual(c.get("/api/preview",headers=AUTH).headers["content-type"],"image/jpeg")
            self.assertEqual(c.get("/api/preview").status_code,401)
            self.assertEqual(c.post("/api/pause",headers=AUTH).json()["state"],"preview")
            self.assertEqual(c.post("/api/stop",headers=AUTH).json()["state"],"idle")
            self.assertNotIn(r.key,c.get("/api/status",headers=AUTH).text)
            r.key=""
            self.assertEqual(c.post("/api/start",headers=AUTH,json={"preset":"360p15"}).status_code,409)
            cors=c.options("/api/start",headers={"Origin":ORIGIN,"Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"authorization,content-type"})
            self.assertEqual(cors.headers.get("access-control-allow-origin"),ORIGIN)
            bad=c.options("/api/start",headers={"Origin":"https://untrusted.example","Access-Control-Request-Method":"POST"})
            self.assertIsNone(bad.headers.get("access-control-allow-origin"))
            self.assertEqual(c.get("/health").headers["cache-control"],"no-store")

    def test_source_and_command(self):
        self.assertTrue(safe_source("https://rogue-dev-studio.github.io/ecosystem-simulator/"))
        for url in ["http://rogue-dev-studio.github.io/ecosystem-simulator/","https://rogue-dev-studio.github.io.evil.test/ecosystem-simulator/","https://evil.test/","https://rogue-dev-studio.github.io/other/"]:
            self.assertFalse(safe_source(url))
        c=ffmpeg_command("360p15","fake-key")
        self.assertEqual(c[-1],"rtmps://a.rtmps.youtube.com:443/live2/fake-key")
        self.assertIn("x11grab",c);self.assertIn("640x360",c)
        self.assertIn("libx264",c);self.assertIn("aac",c)

    def test_ffmpeg_local_codec(self):
        # Real FFmpeg encoding with a synthetic video source replacing unavailable Xvfb.
        import json
        with tempfile.TemporaryDirectory() as d:
            out=str(Path(d)/"output.flv")
            args=ffmpeg_command("360p15","fake-key",output_override=out)
            start=args.index("-thread_queue_size")
            end=args.index(":99.0+0,0")+1
            args[start:end]=["-f","lavfi","-i","testsrc2=size=640x360:rate=15"]
            args[-5:-5]=["-t","2"]
            subprocess.run(args,check=True,timeout=20,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            data=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",out],timeout=10))
            v=next(s for s in data["streams"] if s["codec_type"]=="video")
            a=next(s for s in data["streams"] if s["codec_type"]=="audio")
            self.assertEqual((v["codec_name"],v["width"],v["height"]),("h264",640,360))
            self.assertEqual(a["codec_name"],"aac")

class SupervisorTest(unittest.IsolatedAsyncioTestCase):
    async def test_stop_before_task_start(self):
        r=Runner("fake-key")
        await r.request("preview","360p15")
        await r.stop()
        await asyncio.gather(r.task,return_exceptions=True)
        await asyncio.sleep(0)
        self.assertEqual(r.state,"idle")
        self.assertEqual(r.desired,"idle")
    async def test_prepare_start_pause_stop(self):
        class Process:
            returncode=None
        class Page:
            def is_closed(self):return False
            async def evaluate(self,_):return "complete"
        class Fake(Runner):
            async def open_scene(self):
                self.page=Page();self.xvfb=Process();self.state="preview"
            async def start_encoder(self):
                self.encoder=Process();self.state="sending";self.last_progress=__import__('time').monotonic()
            async def close_encoder(self):
                self.encoder=None;self.started_at=None
            async def close_scene(self):
                await self.close_encoder();self.page=None;self.xvfb=None
        r=Fake("fake-key")
        await r.request("preview","360p15")
        await asyncio.sleep(.1);self.assertEqual(r.state,"preview")
        await r.request("stream","360p15")
        await asyncio.sleep(.65);self.assertEqual(r.state,"sending")
        await r.request("preview")
        await asyncio.sleep(.65);self.assertEqual(r.state,"preview")
        await r.stop();await r.stop()
        await asyncio.gather(r.task,return_exceptions=True)
        self.assertEqual(r.state,"idle");self.assertIsNone(r.page)

if __name__=="__main__":unittest.main(verbosity=2)
