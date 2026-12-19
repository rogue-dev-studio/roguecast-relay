// Lightweight DOM and fetch mock. Does not replace real-browser testing.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.join(__dirname,'../dashboard');
class Element{
  constructor(){this.value='';this.disabled=false;this.hidden=false;this.checked=false;this.type='text';this.dataset={};this.children=[];this.classList={toggle(){}};this.lastElementChild={textContent:''};this.listeners={};}
  replaceChildren(){this.children=[];} append(...v){this.children.push(...v);} removeAttribute(k){delete this[k];}
  addEventListener(k,v){this.listeners[k]=v;} setPointerCapture(){}
}
(async()=>{
const html=fs.readFileSync(path.join(root,'index.html'),'utf8'),ids=[...html.matchAll(/id="([^"]+)"/g)].map(m=>m[1]),els=Object.fromEntries(ids.map(id=>[id,new Element()]));
els.preset.value='360p15';els.previewToggle.checked=false;els.token.type='password';
const calls=[],store={},origin='https://test.onrender.com';let backend='idle';
const status=()=>({state:backend,desired:backend==='sending'?'stream':backend,preset:'360p15',key_configured:true,preview_ready:['preview','sending'].includes(backend),resolution:'640×360',target_fps:15,stats:{},memory:{used_mb:200,limit_mb:512},logs:[]});
const fetch=async(url,opts)=>{calls.push({url,opts});assert(opts.headers.Authorization==='Bearer test-token-123456789');const p=new URL(url).pathname;if(p==='/api/prepare')backend='preview';if(p==='/api/start')backend='sending';if(p==='/api/pause')backend='preview';if(p==='/api/stop')backend='idle';return {ok:true,json:async()=>status(),blob:async()=>new Blob([],{type:'image/jpeg'})};};
const ctx={document:{getElementById:id=>els[id],createElement:()=>new Element(),hidden:false},window:{confirm:()=>true},localStorage:{getItem:k=>store[k],setItem:(k,v)=>store[k]=v},fetch,URL,Blob,AbortController,Date,Math,Number,String,JSON,Error,clearTimeout(){},setTimeout(){return 1;},setInterval(){},console};
vm.runInNewContext(fs.readFileSync(path.join(root,'assets/app.js'),'utf8'),ctx);
assert.equal(els.start.disabled,true);els.apiUrl.value='http://invalid.example';els.token.value='test-token-123456789';await els.connect.onclick();assert.equal(calls.length,0);
els.apiUrl.value=origin;await els.connect.onclick();assert.equal(els.state.dataset.state,'idle');assert.equal(els.token.value,'');assert.equal(els.prepare.disabled,false);
await els.prepare.onclick();assert.equal(els.state.dataset.state,'preview');assert.equal(els.start.disabled,false);
await els.start.onclick();assert.equal(els.state.dataset.state,'sending');assert.equal(els.pause.disabled,false);
await els.pause.onclick();assert.equal(els.state.dataset.state,'preview');
await els.stop.onclick();assert.equal(els.state.dataset.state,'idle');
const before=calls.length;els.disconnect.onclick();assert.equal(calls.length,before);assert.equal(els.state.dataset.state,'disconnected');
assert.equal(JSON.stringify(store),JSON.stringify({'roguecast-cloud-url':origin}));
assert(!calls.some(c=>c.url.includes('test-token')));
console.log('PASS dashboard: validation, authorization, prepare/start/pause/stop, disconnect without stop, token not persisted.');
})().catch(e=>{console.error(e);process.exit(1);});
