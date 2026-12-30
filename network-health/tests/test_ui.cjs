const fs=require("fs"),assert=require("node:assert/strict"),vm=require("vm"),path=require("path");
const patches=path.join(__dirname,"../../temperature/src/patches");
const h=(type,props,children)=>({type,props:props||{},children:typeof children?.default==="function"?children.default():children});
const healthy={available:true,timestamp:1798636339,summary:{interfaces_up:2,interfaces_admin_up:2,lacp_healthy:1,lacp_total:1},interfaces:[{name:"eth0",carrier:1,admin_up:true,speed_mbps:1000,rx_crc_errors:0}],bonds:[{name:"bond-b0",lacp:true,status:"healthy",members_active:2,members_total:2,capacity_mbps:2000,members:[]}]};
const query={data:{value:healthy},isPending:{value:false},error:{value:null}};
const unref=x=>x?.value??x;
const ctx={j:x=>({value:x}),prButton:"button",H:x=>x,A:x=>x,B:h,D:h,y:h,P:unref,l:x=>x,C:()=>query,e:()=>{},x:"card",Date};
const details=vm.runInNewContext(fs.readFileSync(path.join(patches,"network_ui.js.txt"),"utf8")+"\nPRNetworkDetails",ctx);
const dashboard=vm.runInNewContext(fs.readFileSync(path.join(patches,"network_dashboard.js.txt"),"utf8")+"\nPRNetworkCard",ctx);
const show=x=>JSON.stringify(x);
assert.match(show(details.setup()()),/eth0/);
assert.match(show(details.setup()()),/bond-b0/);
assert.match(show(details.setup()()),/2000/);
assert.match(show(dashboard.setup({health:healthy})()),/2\/2/);
assert.equal(dashboard.setup({health:null})(),null);
assert.match(show(dashboard.setup({health:{available:false}})()),/Sem dados/);
query.data.value={available:false};
assert.match(show(details.setup()()),/Sem dados/);
query.data.value=null;
assert.match(show(details.setup()()),/não ativo/);
console.log("PASS: Dashboard optional, empty/stale states, interface and verified LACP details.");
const noLacp={available:true,schema:2,timestamp:1798636339,summary:{interfaces_up:1,interfaces_admin_up:1,lacp_healthy:0,lacp_total:0,vlans:1,bridges:1},sources:{addresses:true,routes:true,neighbors:true,bridge_vlans:true},bonds:[],interfaces:[
    {name:"eth0",kind:"interface",admin_up:true,carrier:1,speed_mbps:1000},
    {name:"eth0.20",kind:"vlan",parent:"eth0",master:"br-lan",vlan_id:20,zone:"iot",operstate:"up",admin_up:true,addresses:["192.168.20.1/24"],gateways:[{address:"192.168.20.254",family:4,table:"main",neighbor_state:"STALE"}],bridge_vlans:[{id:20,end:20,pvid:true,untagged:true}]},
    {name:"br-lan",kind:"bridge",bridge_ports:["eth0.20"],bridge_vlan_filtering:true,addresses:[]}
]};
query.data.value=noLacp;
assert.match(show(details.setup()()),/eth0.20/);
assert.match(show(details.setup()()),/192.168.20.1\/24/);
assert.match(show(details.setup()()),/STALE/);
assert.match(show(details.setup()()),/Untagged/);
assert.match(show(dashboard.setup({health:noLacp})()),/Não configurado/);
assert.doesNotMatch(show(dashboard.setup({health:noLacp})()),/0\/0/);
console.log("PASS: VLAN, bridge, address and passive gateway UI, no LACP 0/0.");

query.data.value={...healthy,bonds:[],interfaces:[{name:"eth0",kind:"interface",admin_up:true,carrier:1},{name:"eth1",kind:"interface",admin_up:true,carrier:0},{name:"eth2",kind:"interface",admin_up:false,carrier:0}]};
const simple=show(details.setup()());
assert.doesNotMatch(simple,/Bridges e VLAN filtering|Bonding \/ LACP|Interfaces lógicas e topologia/);
assert.match(simple,/text-green-700 dark:text-green-400/);
assert.match(simple,/text-red-700 dark:text-red-400/);
assert.match(simple,/text-gray-500 dark:text-gray-400/);
console.log("PASS: empty optional sections hidden and admin-down neutral, link-down red.");
const wan={...healthy,wan:[{iface:"bond-b1",zone:"wan",internet_fault:1,dns_fault:1,state:"no_reply",loss_pct:100,rtt_ms:null,timestamp:1798636339,icmp:[{target:"8.8.8.8",source:"192.168.200.200",state:"no_reply",reason:"no_echo"}]}],gateway_probes:[{iface:"bond-b1",address:"192.168.200.1",source:"192.168.200.200",state:"no_reply"}]};
query.data.value=wan;
assert.match(show(details.setup()()),/192.168.200.200/);
assert.match(show(details.setup()()),/Consultar disponibilidade/);
assert.match(show(dashboard.setup({health:wan})()),/Sem resposta externa/);
assert.match(show(dashboard.setup({health:wan})()),/100%/);
wan.wan[0].internet_fault=0;wan.wan[0].state="dns_only";
assert.match(show(dashboard.setup({health:wan})()),/Acessível via DNS/);
console.log("PASS: WAN source, outage, packet loss and DNS-only reachability.");
