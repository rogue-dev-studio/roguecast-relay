import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"relay"))
from relay import Relay, parse_start, ffmpeg_args

TOKEN="test-token-not-for-production"
ORIGIN="http://localhost:8080"
BASE={"type":"start","token":TOKEN,"key":"test-key-local","height":720,"fps":30,"bitrate":1500,"hasAudio":False}

class RelayTest(unittest.IsolatedAsyncioTestCase):
    def test_validation(self):
        cfg=parse_start(json.dumps(BASE),TOKEN)
        self.assertIn("720",str(ffmpeg_args(cfg)))
        for change in ({"token":"wrong"},{"key":"https://evil.test"},{"height":1440},{"bitrate":True},{"fps":50},{"hasAudio":"true"}):
            with self.assertRaises(ValueError):
                parse_start(json.dumps(BASE|change),TOKEN)

    async def test_auth_and_origins(self):
        relay=Relay(TOKEN)
        async with serve(relay.handle,"127.0.0.1",0,origins=[ORIGIN]) as server:
            endpoint=f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/live"
            async with connect(endpoint,origin=ORIGIN) as ws:
                await ws.send(json.dumps(BASE|{"token":"bad"}))
                self.assertEqual(json.loads(await ws.recv())["type"],"error")
            with self.assertRaises(Exception):
                async with connect(endpoint,origin="https://untrusted.example"):
                    pass

    async def exercise_encode(self,with_audio):
        with tempfile.TemporaryDirectory() as directory:
            output=str(Path(directory)/"result.flv")
            args=["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=15"]
            if with_audio: args+=["-f","lavfi","-i","sine=frequency=440:sample_rate=44100","-c:a","libopus"]
            args+=["-t","2","-c:v","libvpx","-deadline","realtime","-f","webm","pipe:1"]
            content=subprocess.check_output(args,timeout=20)
            relay=Relay(TOKEN,output)
            async with serve(relay.handle,"127.0.0.1",0,origins=[ORIGIN]) as server:
                endpoint=f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/live"
                async with connect(endpoint,origin=ORIGIN) as ws:
                    await ws.send(json.dumps(BASE|{"hasAudio":with_audio}))
                    self.assertEqual(json.loads(await ws.recv())["type"],"ready")
                    # Second concurrent stream must be rejected.
                    async with connect(endpoint,origin=ORIGIN) as other:
                        await other.send(json.dumps(BASE))
                        self.assertEqual(json.loads(await other.recv())["type"],"error")
                    for i in range(0,len(content),16000):await ws.send(content[i:i+16000])
                    await ws.send(json.dumps({"type":"stop"}))
                    while True:
                        message=json.loads(await asyncio.wait_for(ws.recv(),20))
                        self.assertNotEqual(message["type"],"error",message)
                        if message["type"]=="stopped":break
            probe=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",output],timeout=15))
            v=next(s for s in probe["streams"] if s["codec_type"]=="video")
            a=next(s for s in probe["streams"] if s["codec_type"]=="audio")
            self.assertEqual((v["codec_name"],v["width"],v["height"]),("h264",1280,720))
            self.assertEqual(a["codec_name"],"aac")

    async def test_video_only(self): await self.exercise_encode(False)
    async def test_video_with_audio(self): await self.exercise_encode(True)

if __name__=="__main__":unittest.main(verbosity=2)
