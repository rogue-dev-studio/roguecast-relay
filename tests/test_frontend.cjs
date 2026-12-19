// Behavior-level tests using a lightweight DOM/media mock (not a real browser).
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const root=path.join(__dirname,'..');
class El {
  constructor(id='') {this.id=id;this.value='';this.type='text';this.checked=false;this.disabled=false;this.hidden=false;this.dataset={};this.children=[];this.lastChild={textContent:''};this.listeners={};this.textContent='';this.scrollHeight=0;}
  addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
  fire(name){for(const fn of this.listeners[name]||[]) fn({});}
  append(...items){this.children.push(...items);}
  replaceChildren(){this.children=[];}
  get firstChild(){return this.children[0];}
  setAttribute(k,v){this[k]=v;}
  play(){return Promise.resolve();}
}
class FakeWS {
  static OPEN=1;
  static instances=[];
  constructor(address){this.address=address;this.readyState=0;this.bufferedAmount=0;this.sent=[];FakeWS.instances.push(this);}
  send(data){this.sent.push(data);}
  close(){this.readyState=3;this.onclose?.();}
  open(){this.readyState=1;this.onopen();}
  receive(value){this.onmessage({data:JSON.stringify(value)});}
}
class FakeRecorder {
  static isTypeSupported(){return true;}
  static instances=[];
  constructor(){this.state='inactive';FakeRecorder.instances.push(this);}
  start(){this.state='recording';}
  stop(){this.state='inactive';this.onstop?.();}
}
async function main(){
  const ids=[...fs.readFileSync(path.join(root,'index.html'),'utf8').matchAll(/id="([^"]+)"/g)].map(m=>m[1]),els=Object.fromEntries(ids.map(id=>[id,new El(id)]));
  for(const id of ['includeAudio','showClock','showLabel'])els[id].type='checkbox';
  const map={};
  const track={getSettings:()=>({width:1280,height:720,frameRate:30}),addEventListener(){},stop(){}};
  const media={getVideoTracks:()=>[track],getAudioTracks:()=>[],getTracks:()=>[track]};
  let opened,clipboard;
  const context={document:{getElementById:id=>els[id],createElement:()=>new El(),body:new El()},navigator:{mediaDevices:{getDisplayMedia:async()=>media},clipboard:{writeText:async value=>clipboard=value}},window:{isSecureContext:true,open:url=>opened=url,addEventListener(){}},location:new URL('http://localhost:8080/'),localStorage:{getItem:k=>map[k],setItem:(k,v)=>map[k]=v},URL,URLSearchParams,Date,Math,JSON,String,Number,Object,performance,WebSocket:FakeWS,MediaRecorder:FakeRecorder,setTimeout:()=>1,clearTimeout(){},setInterval(){},console};
  vm.runInNewContext(fs.readFileSync(path.join(root,'assets/app.js'),'utf8'),context);
  assert.equal(els.sourceFrame.src,'https://rogue-dev-studio.github.io/ecosystem-simulator/');
  assert.equal(els.startBtn.disabled,true);
  els.sourceUrl.value='javascript:alert(1)';els.applySource.onclick();assert.match(els.feedback.textContent,/HTTPS/);
  els.sourceUrl.value='https://rogue-dev-studio.github.io/ecosystem-simulator/';els.applySource.onclick();
  els.openStage.onclick();assert.ok(opened.includes('stage.html?'));assert.ok(opened.includes('clock=1'));
  await els.copyStage.onclick();assert.equal(clipboard,opened);
  els.quality.value='720';els.quality.fire('change');assert.equal(els.bitrate.value,'3000');
  await els.captureBtn.onclick();assert.equal(els.captureVideo.srcObject,media);assert.equal(els.startBtn.disabled,false);
  els.relayUrl.value='ws://localhost:8765/live';els.relayToken.value='sample-secret-token';els.streamKey.value='sample-key-123';
  els.relayUrl.fire('change');
  els.startBtn.onclick();
  const ws=FakeWS.instances.at(-1);ws.open();
  assert.equal(JSON.parse(ws.sent[0]).key,'sample-key-123');ws.receive({type:'ready'});
  assert.equal(els.statePill.dataset.state,'sending');
  const rec=FakeRecorder.instances.at(-1);rec.ondataavailable({data:{size:1234}});
  assert.equal(ws.sent[1].size,1234);
  els.stopBtn.onclick();assert.equal(JSON.parse(ws.sent.at(-1)).type,'stop');ws.receive({type:'stopped'});
  assert.equal(els.statePill.dataset.state,'capture');els.stopCaptureBtn.onclick();assert.equal(els.statePill.dataset.state,'idle');
  assert.ok(!JSON.stringify(map).includes('sample-secret-token'));assert.ok(!JSON.stringify(map).includes('sample-key-123'));
  const stage={frame:new El(),name:new El(),time:new El(),invalid:new El()};
  const stageCtx={document:{getElementById:id=>stage[id]},location:new URL('https://example.test/stage.html?clock=0&label=1&title=Test'),URL,URLSearchParams,Date,String,setInterval(){}};
  vm.runInNewContext(fs.readFileSync(path.join(root,'assets/stage.js'),'utf8'),stageCtx);
  assert.equal(stage.time.hidden,true);assert.equal(stage.name.textContent,'Test');assert.equal(stage.frame.src,'https://rogue-dev-studio.github.io/ecosystem-simulator/');
  console.log('PASS: source, stage, presets, capture state, WebSocket handshake/data/stop, credential persistence, clock toggle.');
}
main().catch(e=>{console.error(e);process.exit(1);});
