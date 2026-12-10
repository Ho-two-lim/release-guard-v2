// VM tests of the actual page script; no real cluster writes or browser DOM.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const raw=fs.readFileSync(path.join(__dirname,'../src/index.html'),'utf8').split('<script>')[1].split('</script>')[0];
function setup(mode){
  const elems=new Map(),requests=[],changes=[{disabled:false},{disabled:false}];
  function e(){return {value:'',textContent:'',disabled:false,hidden:false,children:[],style:{},append(x){this.children.push(x)},replaceChildren(){this.children=[]}}}
  let ready;const ctx=vm.createContext({console,window:{addEventListener:(name,fn)=>ready=fn},document:{getElementById(id){if(!elems.has(id))elems.set(id,e());return elems.get(id)},createElement:e,createTextNode:t=>t,querySelectorAll:()=>changes},performance:{now:()=>1},structuredClone,Date,AbortController,setTimeout,clearTimeout,setInterval:()=>{},fetch:async (url,opts)=>{requests.push([url,opts]);let valid=mode==='demo'||opts.headers['X-RG-Token']==='valid-demo-test';return {ok:valid,status:valid?200:401,json:async()=>valid?{rows:[],config_revision:1}:{error:'unauthorized'}}}});
  const run=s=>vm.runInContext(s,ctx);run(raw.replace('__RG_AUTH_MODE__',mode));run('render=function(s){state=s;accessControls()};msg=function(){};');
  return {elems,requests,changes,run,start:()=>ready()};
}
(async()=>{
  let d=setup('demo');d.start();await new Promise(r=>setImmediate(r));assert(d.elems.get('authForm').hidden);assert(d.run('canAccess()'));assert.equal(d.requests[0][0],'/api/state');assert(!d.changes[0].disabled);await d.run("api('/api/deploy',{name:'test'})");assert.equal(d.requests[1][1].headers['X-RG-Token'],'');
  let a=setup('admin');a.start();assert(!a.elems.get('authForm').hidden);assert(!a.run('canAccess()'));assert(a.changes[0].disabled);assert.equal(a.requests.length,0);
  a.run("$('token')").value='wrong';await a.elems.get('connect').onclick();assert(!a.run('canAccess()'));assert(a.changes[0].disabled);
  a.run("$('token')").value='valid-demo-test';await a.elems.get('connect').onclick();assert(a.run('canAccess()'));assert(!a.changes[0].disabled);await a.run("api('/api/deploy',{name:'test'})");assert.equal(a.requests.at(-1)[1].headers['X-RG-Token'],'valid-demo-test');
  a.elems.get('disconnect').onclick();assert(!a.run('canAccess()'));assert(a.changes[0].disabled);assert.equal(a.run('token'),'');assert.equal(a.run('state'),null);
  console.log('PASS: demo auto-start and unauthenticated mutation request; admin login failure/success, token header, disconnect (VM logic)');
})().catch(e=>{console.error(e);process.exitCode=1});
