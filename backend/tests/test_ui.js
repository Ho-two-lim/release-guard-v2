// Lightweight VM regression for state/draft logic; not a full browser integration test.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const elements=new Map();function element(){return {value:'',textContent:'',disabled:false,children:[],append(x){this.children.push(x)},replaceChildren(){this.children=[]},style:{}}}
let clock=0;
const ctx=vm.createContext({console,window:{addEventListener:()=>{}},document:{querySelectorAll:()=>[],getElementById(id){if(!elements.has(id))elements.set(id,element());return elements.get(id)},createElement:element,createTextNode:t=>t},performance:{now:()=>clock},setInterval:()=>{},structuredClone,Date,AbortController,setTimeout,clearTimeout});
const script=fs.readFileSync(path.join(__dirname,'../src/index.html'),'utf8').split('<script>')[1].split('</script>')[0].replace('__RG_AUTH_MODE__','demo');
vm.runInContext(script,ctx);
vm.runInContext(`render=function(s){state=s;draftInfo()};msg=function(){};`,ctx);
function run(s){return vm.runInContext(s,ctx)}
run(`accept({checked_at:new Date().toISOString(),config_revision:7,rows:[{verdict:'PASS',basis:'TCP_CONNECTED'}],services:{'customer-db':'UP'},incidents:[],open_count:301});draftRevision=7;draftInfo()`);
assert.equal(run('state.rows[0].verdict'),'PASS');assert.equal(elements.get('save').disabled,false);
run(`unavailableState('connection lost')`);assert.equal(run('state.rows[0].verdict'),'UNKNOWN');assert.equal(run('state.rows[0].basis'),'STATE_UNAVAILABLE');assert.equal(run(`state.services['customer-db']`),'UNKNOWN');assert.equal(run('state.fresh'),false);assert.equal(elements.get('save').disabled,true);
run(`accept({checked_at:new Date().toISOString(),config_revision:8,rows:[{verdict:'PASS'}],services:{'customer-db':'UP'},incidents:[]});draftInfo()`);assert.equal(run('state.rows[0].verdict'),'PASS');assert.equal(elements.get('save').disabled,true);assert.equal(run('draftRevision'),7);
run('draftRevision=8;draftInfo()');assert.equal(elements.get('save').disabled,false);
clock=61000;run('expire()');assert.equal(run('state.rows[0].verdict'),'UNKNOWN');assert.equal(elements.get('save').disabled,true);
console.log('PASS: UI stale/disconnect masking, recovery, draft conflict and 60-second expiry (VM logic test)');
