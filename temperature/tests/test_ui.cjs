// Test the new Vue render and form logic with the same primitive signatures.
// This is a component harness, not a browser or real NethSecurity session.
const fs=require("fs"),assert=require("node:assert/strict"),vm=require("vm");
const source=fs.readFileSync(require("path").join(__dirname,"../src/patches/thermal_ui.js.txt"),"utf8");
const calls=[];
const element=(type,props,children)=>({type,props:props||{},children:typeof children?.default==="function"?children.default():children});
let current=[70,80,90],can_edit=true,mode="ok";
const api=async(path,method,payload)=>{
    calls.push({path,method,payload});
    if(method==="pr-temperature-get")return {data:{limits:current.slice(),can_edit}};
    if(mode==="conflict")return {data:{ok:false,reason:"conflict"}};
    current=[payload.warning,payload.critical,payload.emergency];
    return {data:{ok:true,limits:current.slice()}};
};
const ctx={A:x=>x,j:x=>({value:x}),h:f=>({get value(){return f()}}),D:element,y:element,P:x=>x,
    e:api,x:"card",n:"notification",prButton:"button",prInput:"input",console};
const component=vm.runInNewContext(source+"\nPRThermalSettings",ctx);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function nodes(x,type){
    if(!x||typeof x!=="object")return [];
    if(Array.isArray(x))return x.flatMap(v=>nodes(v,type));
    return [...(x.type===type?[x]:[]),...nodes(x.children,type)];
}
(async()=>{
    let render=component.setup();await flush();
    let inputs=()=>nodes(render(),"input"),buttons=()=>nodes(render(),"button"),save=()=>buttons().find(b=>b.props.type==="submit");
    assert.equal(inputs().length,3);assert.equal(inputs()[0].props.modelValue,"70");
    assert.equal(save().props.disabled,true);
    inputs()[0].props["onUpdate:modelValue"]("85");
    assert.equal(save().props.disabled,true);
    inputs()[0].props["onUpdate:modelValue"]("71");
    assert.equal(save().props.disabled,false);
    const submit=()=>nodes(render(),"form")[0].props.onSubmit({preventDefault(){}});
    submit();await flush();
    assert.equal(current[0],71);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1).payload)),{warning:71,critical:80,emergency:90,previous:[70,80,90]});
    assert.equal(save().props.disabled,true);
    assert.match(nodes(render(),"notification")[0].props.title,/confirmados/);
    mode="conflict";inputs()[0].props["onUpdate:modelValue"]("72");submit();await flush();
    assert.match(nodes(render(),"notification")[0].props.title,/outra sessão/);
    can_edit=false;render=component.setup();await flush();
    assert(inputs().every(i=>i.props.disabled));assert.equal(save().props.disabled,true);
    const before=calls.length;submit();await flush();assert.equal(calls.length,before);
    console.log("PASS: form load, validation, save, conflict, permission and read-only behavior");
})().catch(e=>{console.error(e);process.exit(1)});
