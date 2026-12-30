const fs=require("fs"),assert=require("node:assert/strict"),vm=require("vm"),path=require("path");
const source=fs.readFileSync(path.join(__dirname,"../../temperature/src/patches/network_settings.js.txt"),"utf8");
const keys=["link_seconds","lacp_seconds","crc_count","flap_count","gateway_seconds","gateway_enabled","gateway_alert","wan_enabled","internet_seconds","loss_pct","loss_seconds","latency_ms","latency_seconds","dns_seconds"];
let current=[60,60,10,3,90,1,0,1,60,20,120,100,120,60],can_edit=true,mode="ok",calls=[];
const settings=()=>Object.fromEntries(keys.map((k,i)=>[k,current[i]]));
const e=async(path,method,payload)=>{calls.push({path,method,payload});if(method==="pr-network-get")return {data:{ok:true,settings:settings(),can_edit}};if(mode==="conflict")return {data:{ok:false,reason:"conflict"}};current=payload.settings;return {data:{ok:true,settings:settings()}}};
const h=(type,props,children)=>({type,props:props||{},children:typeof children?.default==="function"?children.default():children});
const ctx={A:x=>x,j:x=>({value:x}),h:f=>({get value(){return f()}}),D:h,y:h,P:x=>x,e,x:"card",n:"notification",prButton:"button",prInput:"number"};
const component=vm.runInNewContext(source+"\nPRNetworkSettings",ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function nodes(x,type){if(!x||typeof x!=="object")return [];if(Array.isArray(x))return x.flatMap(v=>nodes(v,type));return [...(x.type===type?[x]:[]),...nodes(x.children,type)]}
(async()=>{
 let render=component.setup();await flush();
 const inputs=()=>nodes(render(),"number"),boxes=()=>nodes(render(),"input"),save=()=>nodes(render(),"button").find(b=>b.props.type==="submit");
 const submit=()=>nodes(render(),"form")[0].props.onSubmit({preventDefault(){}});
 assert.equal(inputs().length,11);assert.equal(boxes().length,3);assert.equal(save().props.disabled,true);
 inputs()[2].props["onUpdate:modelValue"]("0");assert.equal(save().props.disabled,true);
 inputs()[2].props["onUpdate:modelValue"]("20");assert.equal(save().props.disabled,false);
 submit();await flush();assert.equal(current[2],20);assert.equal(save().props.disabled,true);
 assert.match(nodes(render(),"notification")[0].props.title,/confirmados/);
 boxes()[1].props.onChange({target:{checked:true}});boxes()[0].props.onChange({target:{checked:false}});
 assert.equal(boxes()[1].props.checked,false);assert.equal(boxes()[1].props.disabled,true);
 mode="conflict";submit();await flush();assert.match(nodes(render(),"notification")[0].props.title,/outra sessão/);
 can_edit=false;render=component.setup();await flush();assert(inputs().every(i=>i.props.disabled));assert(boxes().every(i=>i.props.disabled));const count=calls.length;submit();await flush();assert.equal(count,calls.length);
 console.log("PASS: network settings, strict limits, gateway toggle, save, conflict, read-only.");
})().catch(e=>{console.error(e);process.exit(1)});
