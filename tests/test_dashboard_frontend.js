// Behavior tests: household controls must never directly dispatch climate commands.
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
class Element{constructor(tag=""){this.tag=tag;this.children=[];this.attributes={};this.handlers={};this.style={};this.isConnected=true}attachShadow(){return this.shadowRoot=new Element("shadow")}append(...children){this.children.push(...children)}replaceChildren(...children){this.children=children}setAttribute(key,value){this.attributes[key]=value}addEventListener(key,handler){this.handlers[key]=handler}dispatchEvent(event){this.lastEvent=event}setPointerCapture(){}createSVGPoint(){return {x:0,y:0,matrixTransform(){return {x:this.x,y:this.y}}}}getScreenCTM(){return {inverse(){return {}}}}querySelector(){return null}querySelectorAll(){return []}}
const components=new Map();
const context={HTMLElement:Element,CustomEvent:class{constructor(type,options){this.type=type;Object.assign(this,options)}},document:{createElement:tag=>new Element(tag),createElementNS:(_,tag)=>new Element(tag)},customElements:{get:key=>components.get(key),define:(key,value)=>components.set(key,value)},setInterval,clearInterval,setTimeout,clearTimeout,structuredClone,console,window:{location:{assign:()=>{}}}};
vm.runInNewContext(fs.readFileSync("custom_components/thermal_rhythm/frontend.js","utf8"),context);
function all(node){return [node,...node.children.flatMap(all)]}
function card(states,service){const instance=new (components.get("thermal-rhythm-household-card"))();instance.setConfig({name:"Home",indoor:"sensor.room",status:"sensor.status",heat:"sensor.heat",cool:"sensor.cool",heat_control:"number.heat"});instance.hass={states,callService:service};return instance}
test("operating modes are explicit and distinguish backup from monitoring",()=>{const cases=[["observe","Mode: Monitoring only","sends no equipment commands"],["emergency_only","Mode: Emergency backup only","does not run the normal heating schedule"],["standalone","Mode: Direct control","Automatic equipment control is not active"],["compatibility","Mode: Existing controller","assigned to an existing controller"]];for(const [mode,label,detail] of cases){const view=card({"sensor.status":{state:"Idle",attributes:{control_mode:mode}},"sensor.heat":{state:"22",attributes:{}}},()=>{throw Error("Unexpected command")});const text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");assert.ok(text.includes(label));assert.ok(text.includes(detail))}const view=card({"sensor.status":{state:"unavailable",attributes:{}}},()=>{});assert.match(all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" "),/Mode: unavailable/)});
test("standalone mode does not imply active control when disarmed",()=>{const view=card({"sensor.status":{state:"Idle",attributes:{control_mode:"standalone",automatic_control:false}}},()=>{});let text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");assert.match(text,/Automatic equipment control is not active/);view.hass={states:{"sensor.status":{state:"Active",attributes:{control_mode:"standalone",automatic_control:true}}}};text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");assert.match(text,/Automatic equipment control is active/)});
test("observe mode disables adjustments",()=>{let called=false;const view=card({"sensor.room":{state:"22",attributes:{unit_of_measurement:"°C"}},"sensor.status":{state:"Monitoring only",attributes:{}},"sensor.heat":{state:"unavailable",attributes:{}},"sensor.cool":{state:"25",attributes:{}},"number.heat":{state:"unavailable",attributes:{}}},()=>{called=true});const buttons=all(view.shadowRoot).filter(e=>e.tag==="button");assert.equal(buttons.length,2);assert.ok(buttons.every(b=>b.disabled));assert.equal(called,false)});
test("permission, effective status and incident remain distinct",()=>{const view=new (components.get("thermal-rhythm-household-card"))();view.setConfig({master:"switch.master",status:"sensor.status",heat:"sensor.heat"});view.hass={states:{"switch.master":{state:"on",attributes:{}},"sensor.status":{state:"Monitoring only",attributes:{incident:"warning",incident_reason:"presence_unknown",incident_acknowledged:true}},"sensor.heat":{state:"unavailable",attributes:{}}}};let text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");assert.match(text,/Automatic control permitted/);assert.match(text,/Monitoring only/);assert.match(text,/Presence is unavailable/);assert.match(text,/Acknowledged; the condition may still be active/);view.hass={states:{"switch.master":{state:"off",attributes:{}},"sensor.status":{state:"Monitoring only",attributes:{}},"sensor.heat":{state:"unavailable",attributes:{}}}};text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");assert.match(text,/Automatic control paused/);assert.doesNotMatch(text,/Presence is unavailable/)});
test("fixed backup explanation follows boiler availability, without claiming physical heating",()=>{const view=card({"sensor.room":{state:"21",attributes:{}},"sensor.status":{state:"Backup requested — heating unconfirmed",attributes:{control_mode:"emergency_only",backup_trigger:"boiler_unavailable",activity_evidence:"reported_unverified"}},"sensor.heat":{state:"22",attributes:{}}},()=>{});let text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");assert.match(text,/boiler is unavailable/);assert.match(text,/does not confirm actual heating/);assert.match(text,/IR state is assumed/)});
test("household card shows the actual backup sensor reading",()=>{const view=card({"sensor.room":{state:"unavailable",attributes:{unit_of_measurement:"°C"}},"sensor.status":{state:"Monitoring only",attributes:{}},"sensor.heat":{state:"22",attributes:{using_fallback_temperature:true,independent_temperature_c:21.5,monitor_status:"normal"}}},()=>{});const nodes=all(view.shadowRoot);assert.ok(nodes.some(n=>n.textContent==="21.5 °C"));assert.ok(nodes.some(n=>n.textContent?.includes("Using the backup room temperature sensor")))});
test("emergency-only status does not claim the normal schedule controls equipment",()=>{const view=card({"sensor.room":{state:"21",attributes:{unit_of_measurement:"°C"}},"sensor.status":{state:"Emergency backup armed",attributes:{}},"sensor.heat":{state:"22",attributes:{}}},()=>{});assert.ok(all(view.shadowRoot).some(n=>n.textContent?.includes("normal heating schedule remains under the existing controller")));assert.ok(all(view.shadowRoot).some(n=>n.textContent?.includes("does not confirm actual heating")))});
test("household card does not show a stale primary reading",()=>{const view=card({"sensor.room":{state:"22",attributes:{unit_of_measurement:"°C"}},"sensor.status":{state:"Monitoring only",attributes:{}},"sensor.heat":{state:"22",attributes:{monitor_status:"sensor_stale"}}},()=>{});assert.ok(all(view.shadowRoot).some(n=>n.textContent?.includes("Room temperature is unavailable or too old")))});
test("adjustment goes through guarded number entity",async()=>{const calls=[];const view=card({"sensor.room":{state:"22",attributes:{}},"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",dispatch_permission:true}},"sensor.heat":{state:"22",attributes:{}},"number.heat":{state:"22",attributes:{min:19,max:23,step:0.5}}},async(...args)=>calls.push(args));const plus=all(view.shadowRoot).find(e=>e.attributes["aria-label"]==="Increase heating target");await plus.onclick();assert.equal(JSON.stringify(calls[0]),JSON.stringify(["number","set_value",{entity_id:"number.heat",value:22.5}]))});
test("dashboard upgrade preserves existing cards and adds configuration",async()=>{const instance=new (components.get("thermal-rhythm-panel"))();const original={title:"Custom title",views:[{path:"overview",cards:[{type:"markdown",content:"User note"}]},{path:"equipment",title:"Equipment",icon:"mdi:cog",cards:[]}]};const generated={views:[{path:"overview",cards:[{type:"custom:thermal-rhythm-household-card",status:"sensor.status"}]},{path:"configuration",cards:[{type:"custom:thermal-rhythm-admin-card"}]}]};let saved;instance.render=()=>{};instance._hass={callWS:async message=>{if(message.type==="lovelace/resources")return [{url:"/thermal_rhythm/frontend-v132.js",type:"module"}];if(message.type==="lovelace/dashboards/list")return [{url_path:"thermal-rhythm-climate"}];if(message.type==="thermal_rhythm/dashboard_spec")return generated;if(message.type==="lovelace/config")return JSON.parse(JSON.stringify(original));if(message.type==="lovelace/config/save"){saved=message.config;return}if(message.type==="thermal_rhythm/finish_dashboard")return {sidebar_hidden:true};throw Error("Unexpected request "+message.type)}};await instance.createDashboard();assert.equal(saved.title,"Custom title");assert.equal(saved.views[0].cards[1].content,"User note");assert.equal(saved.views[1].icon,"mdi:devices");assert.equal(saved.views[2].path,"configuration");assert.equal(saved.views[2].cards[0].type,"custom:thermal-rhythm-admin-card")});
test("dashboard upgrade aborts when configuration changes",async()=>{const instance=new (components.get("thermal-rhythm-panel"))();let reads=0,saved=false;instance.render=()=>{};instance._hass={callWS:async m=>{if(m.type==="lovelace/resources")return [{url:"/thermal_rhythm/frontend-v132.js",type:"module"}];if(m.type==="lovelace/dashboards/list")return [{url_path:"thermal-rhythm-climate"}];if(m.type==="thermal_rhythm/dashboard_spec")return {views:[{path:"overview",cards:[]},{path:"configuration",cards:[]}]};if(m.type==="lovelace/config")return {views:[{path:"overview",cards:[]}],title:++reads===1?"before":"changed"};if(m.type==="lovelace/config/save"){saved=true;return}}};await instance.createDashboard();assert.equal(saved,false);assert.match(instance.error,/changed during/)});

test("dashboard upgrade detects changes during resource registration",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();let reads=0,saved=false;panel.render=()=>{};panel._hass={callWS:async m=>{if(m.type==="lovelace/dashboards/list")return [{url_path:"thermal-rhythm-climate"}];if(m.type==="thermal_rhythm/dashboard_spec")return {views:[{path:"overview",cards:[]},{path:"configuration",cards:[]}]};if(m.type==="lovelace/config")return {views:[{path:"overview",cards:[]}],title:++reads<3?"before":"changed"};if(m.type==="lovelace/resources")return [{url:"/thermal_rhythm/frontend-v132.js",type:"module"}];if(m.type==="lovelace/config/save"){saved=true;return}throw Error(m.type)}};await panel.createDashboard();assert.equal(saved,false);assert.match(panel.error,/changed during/)});

test("dashboard upgrade adds configured equipment without replacing existing cards",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const notice="Native appliance controls are separate from Thermal Rhythm. Changing equipment modes here may suspend automatic management. Use the Overview for everyday operation.";const current={views:[{path:"overview",cards:[]},{path:"equipment",title:"Equipment",cards:[{type:"markdown",content:notice},{type:"thermostat",entity:"climate.boiler"},{type:"markdown",content:"Personal note"}]}]};const generated={views:[{path:"overview",cards:[]},{path:"equipment",cards:[{type:"thermostat",entity:"climate.boiler"},{type:"thermostat",entity:"climate.cooler"}]},{path:"configuration",cards:[{type:"custom:thermal-rhythm-admin-card"}]}]};let saved;panel.render=()=>{};panel._hass={callWS:async m=>{if(m.type==="lovelace/resources")return [{url:"/thermal_rhythm/frontend-v132.js",type:"module"}];if(m.type==="lovelace/dashboards/list")return [{url_path:"thermal-rhythm-climate"}];if(m.type==="thermal_rhythm/dashboard_spec")return generated;if(m.type==="lovelace/config")return JSON.parse(JSON.stringify(current));if(m.type==="lovelace/config/save"){saved=m.config;return}if(m.type==="thermal_rhythm/finish_dashboard")return {};throw Error(m.type)}};await panel.createDashboard();const cards=saved.views[1].cards;assert.equal(cards.filter(c=>c.entity==="climate.boiler").length,1);assert.equal(cards.filter(c=>c.entity==="climate.cooler").length,1);assert.ok(cards.some(c=>c.content==="Personal note"))});
test("dashboard upgrade widens only an uncustomised configuration view",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const current={views:[{path:"overview",cards:[]},{path:"configuration",cards:[{type:"custom:thermal-rhythm-admin-card"}]}]};const generated={views:[{path:"overview",cards:[]},{path:"configuration",type:"panel",cards:[{type:"custom:thermal-rhythm-admin-card"}]}]};let saved;panel.render=()=>{};panel._hass={callWS:async m=>{if(m.type==="lovelace/resources")return [{url:"/thermal_rhythm/frontend-v132.js",type:"module"}];if(m.type==="lovelace/dashboards/list")return [{url_path:"thermal-rhythm-climate"}];if(m.type==="thermal_rhythm/dashboard_spec")return generated;if(m.type==="lovelace/config")return JSON.parse(JSON.stringify(current));if(m.type==="lovelace/config/save"){saved=m.config;return}if(m.type==="thermal_rhythm/finish_dashboard")return {};throw Error(m.type)}};await panel.createDashboard();assert.equal(saved.views[1].type,"panel")});

test("dashboard upgrade clarifies only the untouched generated master control",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const original="## Your home\nAdjust the temperature when you need to. Automatic control follows your schedule when active. Pause stops automatic changes, not heating or cooling itself.";const current={views:[{path:"overview",cards:[{type:"markdown",content:original},{type:"entities",title:"Automatic climate management",show_header_toggle:false,entities:[{entity:"switch.master",name:"Automatic climate control"}]},{type:"markdown",content:"Personal note"}]}]};const generated={views:[{path:"overview",cards:[{type:"markdown",content:"## Your home\nMonitoring does not control equipment."},{type:"entities",title:"Automatic climate management",show_header_toggle:false,entities:[{entity:"switch.master",name:"Allow automatic control"}]}]},{path:"configuration",cards:[{type:"custom:thermal-rhythm-admin-card"}]}]};let saved;panel.render=()=>{};panel._hass={callWS:async m=>{if(m.type==="lovelace/resources")return [{url:"/thermal_rhythm/frontend-v132.js",type:"module"}];if(m.type==="lovelace/dashboards/list")return [{url_path:"thermal-rhythm-climate"}];if(m.type==="thermal_rhythm/dashboard_spec")return generated;if(m.type==="lovelace/config")return JSON.parse(JSON.stringify(current));if(m.type==="lovelace/config/save"){saved=m.config;return}if(m.type==="thermal_rhythm/finish_dashboard")return {};throw Error(m.type)}};await panel.createDashboard();const cards=saved.views[0].cards;assert.equal(cards[0].content,"## Your home\nMonitoring does not control equipment.");assert.equal(cards[1].entities[0].name,"Allow automatic control");assert.equal(cards[2].content,"Personal note")});

test("resource upgrade reuses a known alias and removes only old integration modules",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();let resources=[{id:"old",url:"/thermal_rhythm/frontend-v093.js",type:"module"},{id:"other",url:"/local/personal.js",type:"module"},{id:"old2",url:"/thermal_rhythm/frontend-v092.js",type:"module"}];const calls=[];panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return structuredClone(resources);if(m.type==="lovelace/resources/update"){resources=resources.map(r=>r.id===m.resource_id?{...r,url:m.url}:r);return}if(m.type==="lovelace/resources/delete"){resources=resources.filter(r=>r.id!==m.resource_id);return}throw Error(m.type)}};await panel.ensureResource("/thermal_rhythm/frontend-v132.js");await panel.cleanupResources("/thermal_rhythm/frontend-v132.js");assert.deepEqual(resources.map(r=>r.id),["old","other"]);assert.equal(calls.filter(c=>c.type==="lovelace/resources/create").length,0);assert.equal(calls.find(c=>c.type==="lovelace/resources/delete").resource_id,"old2")});

test("old resources remain if the new resource is absent",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel._hass={callWS:async m=>{calls.push(m);return [{id:"old",url:"/thermal_rhythm/frontend-v093.js",type:"module"}]}};await assert.rejects(panel.cleanupResources("/thermal_rhythm/frontend-v132.js"),/older resources were kept/);assert.equal(calls.length,1)});
test("resource upgrade replaces the previous version without creating a duplicate",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v110.js",type:"module"}];if(m.type==="lovelace/resources/update")return {};throw Error(m.type)}};await panel.ensureResource("/thermal_rhythm/frontend-v132.js");assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing");assert.equal(calls[1].url,"/thermal_rhythm/frontend-v132.js")});
test("resource upgrade replaces the installed 0.9.17 alias in place",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v0916.js",type:"module"}];if(m.type==="lovelace/resources/update")return {};throw Error(m.type)}};await panel.ensureResource("/thermal_rhythm/frontend-v132.js");assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing");assert.equal(calls[1].url,"/thermal_rhythm/frontend-v132.js")});
test("appliance setpoint is distinct from an unavailable recommendation",()=>{const view=new (components.get("thermal-rhythm-household-card"))();view.setConfig({name:"Home",indoor:"sensor.room",status:"sensor.status",heat:"sensor.heat",source:"climate.boiler"});view.hass={states:{"sensor.room":{state:"22",attributes:{unit_of_measurement:"°C"}},"sensor.status":{state:"Monitoring only",attributes:{}},"sensor.heat":{state:"unavailable",attributes:{}},"climate.boiler":{state:"heat",attributes:{temperature:22,temperature_unit:"°C"}}}};const text=all(view.shadowRoot).map(e=>e.textContent).filter(Boolean);assert.ok(text.includes("Heating equipment setpoint: 22 °C (reported)"));assert.ok(text.includes("—"))});

test("an unavailable recommendation explains the reported input instead of guessing the device step",()=>{const view=new (components.get("thermal-rhythm-household-card"))();view.setConfig({heat:"sensor.heat",status:"sensor.status",source:"climate.boiler"});view.hass={states:{"sensor.status":{state:"Monitoring only",attributes:{recommendation_reason:"advanced_input_unknown",recommendation_input_issues:[{input:"Comfort temperature",entities:["sensor.comfort"]}]}},"sensor.heat":{state:"unavailable",attributes:{}},"climate.boiler":{state:"heat",attributes:{temperature:22}}}};const text=all(view.shadowRoot).map(e=>e.textContent).filter(Boolean).join(" ");assert.match(text,/sensor.comfort/);assert.doesNotMatch(text,/increment supported/)});

test("live curve preview uses latest draft without saving",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel.selected="one";panel.draft={reference_temperature_c:21};panel._hass={callWS:async m=>{calls.push(m);return {points:[]}}};panel.queueCurvePreview();panel.draft.reference_temperature_c=22;panel.queueCurvePreview();await new Promise(resolve=>setTimeout(resolve,400));assert.equal(calls.length,1);assert.equal(calls[0].type,"thermal_rhythm/curve");assert.equal(calls[0].patch.reference_temperature_c,22)});

test("editing after a failed save removes the stale save error",()=>{const panel=new (components.get("thermal-rhythm-panel"))();let removed=false;panel.saveMessage="Schedule was not saved. Your changes are still here.";panel.error="Previous validation error";panel.shadowRoot.querySelector=s=>s===".curve-save-error"?{remove(){removed=true}}:null;panel.queueCurvePreview();assert.equal(panel.error,"");assert.equal(removed,true);panel.disconnectedCallback()});

test("closing editor prevents a queued preview",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();let called=false;panel.selected="one";panel.draft={};panel._hass={callWS:async()=>{called=true}};panel.queueCurvePreview();panel.disconnectedCallback();await new Promise(resolve=>setTimeout(resolve,400));assert.equal(called,false)});

test("an obsolete preview cannot replace a newer curve",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const pending=[];panel.selected="one";panel.draft={target:21};panel._hass={callWS:m=>new Promise(resolve=>pending.push({m,resolve}))};panel.queueCurvePreview();await new Promise(resolve=>setTimeout(resolve,350));panel.draft.target=22;panel.queueCurvePreview();await new Promise(resolve=>setTimeout(resolve,350));pending[1].resolve({points:[{heat:22}]});await Promise.resolve();pending[0].resolve({points:[{heat:21}]});await Promise.resolve();assert.equal(panel.points[0].heat,22)});

test("curve points adjust only the draft with keyboard controls",()=>{const panel=new (components.get("thermal-rhythm-panel"))();panel.selected="one";panel.zones=[{id:"one",mode:"heating"}];panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:19,wake_time:"07:00",bed_time:"23:00"};panel.points=[{minute:0,heat:19},{minute:420,heat:22}];let previews=0;panel.queueCurvePreview=()=>previews++;const graph=panel.curvePlot();assert.equal(graph.attributes.role,"group");const handle=all(graph).find(e=>e.attributes["data-anchor"]==="reference_temperature_c");assert.ok(handle);handle.handlers.keydown({key:"ArrowUp",preventDefault(){}});handle.handlers.keydown({key:"ArrowRight",preventDefault(){}});assert.equal(panel.draft.reference_temperature_c,22.5);assert.equal(panel.draft.wake_time,"07:15");assert.equal(previews,2)});

test("dragging a curve point changes the draft and previews only on release",()=>{const panel=new (components.get("thermal-rhythm-panel"))();panel.selected="one";panel.zones=[{id:"one",mode:"heating"}];panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:19,wake_time:"07:00",bed_time:"23:00"};panel.points=[{minute:0,heat:19},{minute:420,heat:22}];let previews=0;panel.queueCurvePreview=()=>previews++;const graph=panel.curvePlot(),handle=all(graph).find(e=>e.attributes["data-anchor"]==="reference_temperature_c");handle.handlers.pointerdown({button:0,pointerId:1,preventDefault(){}});handle.handlers.pointermove({pointerId:1,clientX:354,clientY:100});assert.equal(panel.draft.wake_time,"12:00");assert.equal(previews,0);handle.handlers.pointerup({pointerId:1});assert.equal(previews,1)});

test("cancelled graph drag restores the original anchor",()=>{const panel=new (components.get("thermal-rhythm-panel"))();panel.selected="one";panel.zones=[{id:"one",mode:"heating"}];panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:19,wake_time:"07:00",bed_time:"23:00"};panel.points=[{minute:0,heat:19},{minute:420,heat:22}];panel.queueCurvePreview=()=>{};const handle=all(panel.curvePlot()).find(e=>e.attributes["data-anchor"]==="reference_temperature_c");handle.handlers.pointerdown({button:0,pointerId:1,preventDefault(){}});handle.handlers.pointermove({pointerId:1,clientX:354,clientY:100});handle.handlers.pointercancel({pointerId:1});assert.equal(panel.draft.wake_time,"07:00");assert.equal(panel.draft.reference_temperature_c,22)});

test("schedule card opens its curve once and does not reopen a cancelled draft",async()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 panel.config={};panel.selected="one";panel.zones=[{id:"one",title:"Room"}];
 panel._hass={user:{is_admin:true}};let loads=0;
 panel.renderRhythm=()=>new Element("section");
 panel.loadCurve=async()=>{loads++};
 panel.render();await Promise.resolve();await Promise.resolve();panel.render();
 assert.equal(loads,1);
});
test("schedule card displays administrator guidance without fetching for other users",()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();let calls=0;
 panel.config={};panel.hass={user:{is_admin:false},callWS:()=>{calls++}};
 assert.equal(calls,0);
 assert.ok(all(panel.shadowRoot).some(item=>item.textContent?.includes("administrator")));
});

test("saving retains the schedule and confirms success",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.draft={reference_temperature_c:22};panel.original={reference_temperature_c:21};
 let request;panel.render=()=>{};panel._hass={callWS:async message=>{request=message;return {saved:true}}};
 await panel.submitCurve(true);
 assert.equal(request.type,"thermal_rhythm/save_curve");
 assert.equal(panel.draft.reference_temperature_c,22);
 assert.equal(panel.original.reference_temperature_c,22);
 assert.match(panel.saveMessage,/Schedule saved/);
});
test("saved seasonal schedule retains the combined-control warning",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.draft={reference_temperature_c:23};panel.original={reference_temperature_c:22};
 panel.render=()=>{};panel._hass={callWS:async()=>({saved:true,settings:{reference_temperature_c:23},warnings:["Combined mode needs a wider gap."]})};
 await panel.submitCurve(true);
 assert.match(panel.saveMessage,/Schedule saved/);
 assert.match(panel.saveMessage,/Combined mode needs a wider gap/);
});
test("failed save retains the original schedule and reports the error",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.draft={reference_temperature_c:22};panel.original={reference_temperature_c:21};
 panel.render=()=>{};panel._hass={callWS:async()=>{throw Error("Settings changed")}};
 await panel.submitCurve(true);
 assert.equal(panel.original.reference_temperature_c,21);
 assert.equal(panel.draft.reference_temperature_c,22);
 assert.match(panel.error,/Settings changed/);
 assert.match(panel.saveMessage,/Settings changed/);
});

test("saving adopts server-normalized values for the next save",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.draft={wake_time:"07:00"};panel.original={wake_time:"06:00:00"};panel.render=()=>{};
 let calls=[];panel._hass={callWS:async message=>{calls.push(message);return {saved:true,settings:{wake_time:"07:00:00"}}}};
 await panel.submitCurve(true);await panel.submitCurve(true);
 assert.equal(panel.draft.wake_time,"07:00:00");
 assert.equal(calls[1].original.wake_time,"07:00:00");
});

test("schedule card saves when Home Assistant assigns its preview property",async()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 panel.preview=false;panel.selected="one";panel.zones=[{id:"one",mode:"cooling",control_mode:"observe"}];
 panel.draft={rhythm_enabled:false,weekly_adjustments:[],wake_time:"07:00",bed_time:"23:00"};panel.original=structuredClone(panel.draft);panel.points=[];
 panel._hass={user:{is_admin:true},callWS:async message=>({saved:true,settings:message.patch})};
 const rhythm=panel.renderRhythm(panel.zones[0]);const button=all(rhythm).find(e=>e.textContent==="Save schedule");
 await button.onclick();await Promise.resolve();
 assert.match(panel.saveMessage,/Schedule saved/);
});
test("active zone can save the schedule",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.zones=[{id:"one",mode:"heating",control_mode:"standalone",armed:true}];
 panel.draft={rhythm_enabled:false,weekly_adjustments:[],wake_time:"07:00",bed_time:"23:00"};panel.original=structuredClone(panel.draft);panel.points=[];
 const button=all(panel.renderRhythm(panel.zones[0])).find(e=>e.textContent==="Save schedule");
 assert.ok(button);assert.equal(Boolean(button.disabled),false);
});
test("saved schedule with a permission failure is not reported as unsaved",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();panel.selected="one";panel.draft={};panel.original={};panel.render=()=>{};
 panel._hass={callWS:async()=>{throw Error("Settings saved, but recovery storage failed; automatic control paused.")}};
 await panel.submitCurve(true);assert.match(panel.saveMessage,/Settings saved/);assert.doesNotMatch(panel.saveMessage,/not saved/);
});

test("adding points selects distinct non-overlapping times and edits only the draft",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.zones=[{id:"one",mode:"combined",control_mode:"observe"}];
 panel.draft={rhythm_enabled:false,curve_points:[],reference_temperature_c:22,cool_comfort_c:24,wake_time:"07:00",bed_time:"23:00",rise_minutes:90,fall_minutes:120,weekly_adjustments:[]};panel.points=[];
 panel.render=()=>{};panel.queueCurvePreview=()=>{};
 let view=panel.renderRhythm(panel.zones[0]);all(view).find(e=>e.textContent?.startsWith("Add schedule point")).onclick();
 view=panel.renderRhythm(panel.zones[0]);all(view).find(e=>e.textContent?.startsWith("Add schedule point")).onclick();
 assert.equal(panel.draft.rhythm_enabled,true);
 assert.equal(panel.draft.curve_points.length,2);
 assert.notEqual(panel.draft.curve_points[0].time,panel.draft.curve_points[1].time);
});

test("additional points can be adjusted on the graph with the keyboard",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();panel.selected="one";panel.zones=[{id:"one",mode:"combined"}];
 panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:20,cool_comfort_c:24,cool_sleep_c:23,wake_time:"07:00",bed_time:"23:00",curve_points:[{time:"12:00",heat:21,cool:24,transition_minutes:30}]};
 panel.points=[{minute:0,heat:20,cool:23},{minute:720,heat:21,cool:24}];panel.queueCurvePreview=()=>{};
 const handle=all(panel.curvePlot()).find(e=>e.attributes["data-anchor"]==="point-0-heat");assert.ok(handle);
 handle.handlers.keydown({key:"ArrowDown",preventDefault(){}});handle.handlers.keydown({key:"ArrowRight",preventDefault(){}});
 assert.equal(panel.draft.curve_points[0].heat,20.5);assert.equal(panel.draft.curve_points[0].time,"12:15");
});

test("comfort band is shaded only where both curve values are present",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();panel.selected="one";panel.zones=[{id:"one",mode:"combined"}];
 panel.draft=null;panel.points=[{minute:0,heat:20,cool:24},{minute:15,heat:21,cool:25},{minute:30,heat:null,cool:25},{minute:45,heat:21,cool:25},{minute:60,heat:22,cool:25}];
 const paths=all(panel.curvePlot()).filter(e=>e.tag==="path"&&e.attributes.opacity==="0.2");
 assert.equal(paths.length,2);assert.ok(paths.every(e=>e.attributes.fill==="var(--primary-color)"));
 panel.points=[{minute:0,heat:20,cool:null},{minute:15,heat:21,cool:null}];
 assert.equal(all(panel.curvePlot()).filter(e=>e.tag==="path"&&e.attributes.opacity==="0.2").length,0);
});

test("Fahrenheit schedule editing displays configured units and stores Celsius",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.zones=[{id:"one",mode:"combined",control_mode:"observe"}];
 panel._hass={config:{unit_system:{temperature:"°F"}}};panel.queueCurvePreview=()=>{};
 panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:20,eco_temperature_c:19,cool_comfort_c:24,cool_sleep_c:23,wake_time:"07:00",bed_time:"23:00",rise_minutes:90,fall_minutes:120,curve_points:[{time:"12:00",heat:21,cool:24,transition_minutes:30}],weekly_adjustments:[{days:[0],time:"08:00",comfort:22}]};
 panel.points=[{minute:0,heat:20,cool:23},{minute:420,heat:22,cool:24}];
 const view=panel.renderRhythm(panel.zones[0]);
 const fields=all(view);const base=fields.find(e=>e.attributes["data-curve-field"]==="reference_temperature_c");
 const extra=fields.find(e=>e.attributes["data-point-field"]==="heat");
 assert.equal(base.value,71.6);assert.equal(extra.value,69.8);
 assert.ok(fields.some(e=>e.textContent==="Heating °F"));
 const handle=fields.find(e=>e.attributes["data-anchor"]==="reference_temperature_c");
 assert.equal(handle.attributes["aria-valuetext"],"71.6 °F at 07:00");
 base.value="73.4";base.oninput();extra.value="68";extra.oninput();
 assert.equal(panel.draft.reference_temperature_c,23);assert.equal(panel.draft.curve_points[0].heat,20);
 const weekly=fields.find(e=>e.textContent==="Comfort °F (optional)").children[0];
 weekly.value="75.2";weekly.onchange();assert.equal(panel.draft.weekly_adjustments[0].comfort,24);
});


test("alarm preview appears as dashed curves alongside the usual schedule",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.zones=[{id:"one",mode:"combined"}];panel.draft=null;
 panel.points=[{minute:0,heat:20,cool:24},{minute:420,heat:22,cool:25}];
 panel.alarmPoints=[{minute:0,heat:20,cool:24},{minute:480,heat:22,cool:25}];
 const chart=panel.curvePlot();
 const paths=all(chart).filter(e=>e.tag==="path"&&e.attributes["stroke-dasharray"]==="7 5");
 assert.equal(paths.length,2);
 assert.match(chart.attributes["aria-label"],/alarm-adjusted/);
});


test("household card explains a cooling hold and assumed remote state",()=>{
 const view=new (components.get("thermal-rhythm-household-card"))();
 view.setConfig({status:"sensor.status",cool_sources:["climate.ac"]});
 view.hass={states:{"sensor.status":{state:"Temporary temperature hold",attributes:{temporary_role:"cool",temporary_target_c:25,hold_until:1800000000}},"climate.ac":{state:"cool",attributes:{assumed_state:true}}}};
 const content=all(view.shadowRoot).map(e=>e.textContent).filter(Boolean).join(" ");
 assert.match(content,/Cooling adjustment · 25 °C · Until/);
 assert.match(content,/Resume schedule/);
 assert.match(content,/remote may not be visible/);
});

test("household card does not invent a hold while monitoring",()=>{
 const view=new (components.get("thermal-rhythm-household-card"))();view.setConfig({status:"sensor.status"});
 view.hass={states:{"sensor.status":{state:"Monitoring only",attributes:{temporary_role:null,temporary_target_c:null,hold_until:null}}}};
 const content=all(view.shadowRoot).map(e=>e.textContent).filter(Boolean).join(" ");
 assert.doesNotMatch(content,/adjustment ·/);
});

test("schedule exposes the mobile chart scrolling hint",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 panel.selected="one";panel.zones=[{id:"one",mode:"combined",control_mode:"observe"}];
 panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:20,eco_temperature_c:19,cool_comfort_c:24,cool_sleep_c:23,wake_time:"07:00",bed_time:"23:00",rise_minutes:90,fall_minutes:120,curve_points:[],weekly_adjustments:[]};panel.points=[];
 const content=all(panel.renderRhythm(panel.zones[0])).map(e=>e.textContent).filter(Boolean).join(" ");
 assert.match(content,/Swipe sideways to see the full schedule chart/);
});

test("a selected preview date is sent without a weekday",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];
 panel.selected="one";panel.draft={reference_temperature_c:22};panel.previewDateChoice="2027-01-15";
 panel._hass={callWS:async message=>{calls.push(message);return {points:[],preview_date:"2027-01-15"}}};
 panel.queueCurvePreview();await new Promise(resolve=>setTimeout(resolve,400));
 assert.equal(calls.length,1);assert.equal(calls[0].date,"2027-01-15");assert.equal("weekday" in calls[0],false);
});


test("authoritative household monitor takes precedence over stale recommendation and raw sensor",()=>{
 const view=card({"sensor.status":{state:"Automatic control not active",attributes:{monitor_status:"normal",independent_temperature_c:21,using_fallback_temperature:true,pet_guard:true,protected_min_c:19.5,protected_max_c:27,pet_guard_cross_season:false}},"sensor.heat":{state:"unavailable",attributes:{monitor_status:"sensor_stale"}},"sensor.room":{state:"28",attributes:{unit_of_measurement:"°C"}}},()=>{});
 const content=all(view.shadowRoot).map(e=>e.textContent).filter(Boolean).join(" ");
 assert.match(content,/21 °C/);assert.match(content,/Respects season/);assert.doesNotMatch(content,/28 °C/);
});

test("saved hold is visible but not active after disarm and alerts do not promise receipt",()=>{
 const view=card({"sensor.status":{state:"Automatic control not active",attributes:{control_mode:"standalone",dispatch_permission:false,temporary_role:"heat",temporary_target_c:24,hold_status:"disarmed_hold",hold_until:1800000000,control_explanation:"Check the equipment before re-enabling control.",requested_hvac_mode:"heat",incident:"warning",incident_summary:"Temperature is outside its range",notification_status:"submitted_unconfirmed"}},"number.heat":{state:"24",attributes:{min:19,max:27,step:.5}}},()=>{throw Error("Unexpected command")});
 const content=all(view.shadowRoot).map(e=>e.textContent).filter(Boolean).join(" ");
 assert.match(content,/Saved, not active/);assert.match(content,/not confirmed equipment activity/);assert.match(content,/receipt is not confirmed/);
 assert.ok(all(view.shadowRoot).filter(e=>e.tag==="button").every(b=>b.disabled));
});

test("an in-flight adjustment blocks duplicate clicks and reports failure after re-render",async()=>{
 let calls=0,reject;
 const view=card({"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",dispatch_permission:true}},"number.heat":{state:"22",attributes:{min:19,max:27,step:.5}}},()=>{calls++;return new Promise((_,r)=>{reject=r})});
 const plus=all(view.shadowRoot).find(e=>e.attributes["aria-label"]==="Increase heating target");
 const first=plus.onclick();await plus.onclick();assert.equal(calls,1);
 assert.ok(all(view.shadowRoot).filter(e=>e.tag==="button").every(b=>b.disabled));
 reject(Error("Request rejected"));await first;
 assert.ok(all(view.shadowRoot).some(e=>e.textContent==="Request rejected"));
});


test("a stale card click cannot submit a guarded adjustment after global pause",async()=>{
 let calls=0;
 const view=card({"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",dispatch_permission:true}},"number.heat":{state:"22",attributes:{min:19,max:27,step:.5}}},()=>{calls++});
 const plus=all(view.shadowRoot).find(e=>e.attributes["aria-label"]==="Increase heating target");
 view.hass={...view._hass,states:{...view._hass.states,"sensor.status":{state:"Automatic control paused",attributes:{dispatch_permission:false}}}};
 await plus.onclick();assert.equal(calls,0);
});


const textOf=view=>all(view).map(e=>e.textContent).filter(Boolean).join(" ");
test("emergency backup disabled is prominent even with global permission on",()=>{
 const view=card({"sensor.status":{state:"Emergency backup not armed",attributes:{control_mode:"emergency_only",backup_permission_state:"disabled",legacy_controller_name:"Advanced Heating Control",legacy_controller_state:"on",room_sensor_name:"Bedroom sensor",requested_hvac_mode:"idle"}}},()=>{throw Error("unexpected command")});
 const content=textOf(view.shadowRoot);assert.match(content,/Backup heating is disabled/);assert.match(content,/will not start automatically/);assert.match(content,/Advanced Heating Control \(enabled; actual operation not verified\)/);assert.match(content,/Bedroom sensor/);assert.match(content,/Thermal Rhythm request:/);
 view.hass={states:{"sensor.status":{state:"Emergency backup armed",attributes:{control_mode:"emergency_only",backup_permission_state:"permitted"}}}};
 assert.match(textOf(view.shadowRoot),/Heating is not confirmed/);
});
test("duplicate unavailable recommendations use one explanation",()=>{
 const view=card({"sensor.status":{state:"Monitoring only",attributes:{control_mode:"observe",recommendation_reason:"presence_unknown"}},"sensor.heat":{state:"unavailable",attributes:{}},"sensor.cool":{state:"unavailable",attributes:{}}},()=>{});
 const content=textOf(view.shadowRoot);assert.match(content,/Temperature recommendations unavailable/);assert.equal((content.match(/Presence is unavailable/g)||[]).length,1);assert.match(content,/does not establish/);
});
test("schedule editing clearly distinguishes inactive schedule and actual controller",()=>{
 const panel=new (components.get("thermal-rhythm-panel"))();
 const zone={mode:"combined",control_mode:"emergency_only",legacy_controller_name:"AHC",legacy_controller_state:"on"};
 panel.draft=null;
 assert.match(textOf(panel.renderRhythm(zone)),/not currently controlling/);
 assert.match(textOf(panel.renderRhythm(zone)),/AHC \(enabled/);
});
test("temporary targets show configured duration and reject stale mode changes",async()=>{
 let calls=0;
 const view=card({"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",dispatch_permission:true,manual_override_policy:"duration_or_bed",manual_override_minutes:180,manual_override_return_minutes:30}},"number.heat":{state:"22",attributes:{min:19,max:27,step:.5}}},()=>{calls++});
 assert.match(textOf(view.shadowRoot),/180 minutes or until bedtime/);
 const plus=all(view.shadowRoot).find(e=>e.attributes["aria-label"]==="Increase heating target");
 view.hass={...view._hass,states:{...view._hass.states,"sensor.status":{state:"Emergency backup not armed",attributes:{control_mode:"emergency_only",dispatch_permission:true}}}};
 await plus.onclick();assert.equal(calls,0);assert.ok(all(view.shadowRoot).filter(e=>e.tag==="button").every(e=>e.disabled));
});
test("warning includes next safe step without automatic rearm",()=>{
 const view=card({"sensor.status":{state:"Automatic control not active",attributes:{control_mode:"standalone",incident:"warning",incident_reason:"configuration_changed"}}},()=>{throw Error("unexpected command")});
 assert.match(textOf(view.shadowRoot),/Review the changed settings and equipment/);
 assert.match(textOf(view.shadowRoot),/rearm after the safety checks/);
});
test("previous 1.2.0 resource is upgraded in place",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))(),calls=[];
 panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v111.js",type:"module"}];return {}}};
 await panel.ensureResource("/thermal_rhythm/frontend-v132.js");
 assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing");
});

test("health distinguishes temperature and presence, and marks an alert as seen via native button",async()=>{
 const view=new (components.get("thermal-rhythm-health-card"))(),calls=[];
 view.setConfig({name:"Room",status:"sensor.status",incident:"sensor.incident",equipment:"sensor.equipment",ack:"button.ack",snooze:"button.snooze"});
 const states={"sensor.status":{state:"Monitoring only",attributes:{monitor_status:"normal",recommendation_reason:"presence_unknown"}},"sensor.incident":{state:"warning",attributes:{incident_id:"1",reason:"configuration_changed",summary:"Settings changed",acknowledged:false,notification_summary:"Receipt not confirmed"}},"sensor.equipment":{state:"normal",attributes:{}},"button.ack":{state:"unknown",attributes:{}},"button.snooze":{state:"unknown",attributes:{}}};
 view.hass={states,callService:async(...a)=>calls.push(a)};
 assert.match(textOf(view.shadowRoot),/Room temperature monitoring: Available/);assert.match(textOf(view.shadowRoot),/Presence information unavailable/);assert.match(textOf(view.shadowRoot),/Not acknowledged/);assert.match(textOf(view.shadowRoot),/Receipt not confirmed/);
 const button=all(view.shadowRoot).find(e=>e.textContent==="Mark as seen");assert.equal(button.disabled,false);await button.onclick();
 assert.equal(JSON.stringify(calls),JSON.stringify([["button","press",{entity_id:"button.ack"}]]));
 view.hass={...view._hass,states:{...states,"sensor.incident":{state:"critical",attributes:{...states["sensor.incident"].attributes,reason:"too_cold"}}}};
 const snooze=all(view.shadowRoot).find(e=>e.textContent==="Snooze reminders for 1 hour");assert.equal(snooze.disabled,true);await snooze.onclick();assert.equal(calls.length,1);
 await button.onclick();assert.equal(calls.length,1);
});
test("unknown alert and equipment states do not look normal",()=>{
 const view=new (components.get("thermal-rhythm-health-card"))();view.setConfig({incident:"sensor.incident",equipment:"sensor.health"});
 view.hass={states:{"sensor.incident":{state:"unavailable"}}};
 assert.match(textOf(view.shadowRoot),/Alert status unavailable/);assert.doesNotMatch(textOf(view.shadowRoot),/No active climate alert/);
 assert.match(textOf(view.shadowRoot),/Equipment health: Unknown/);
});
test("equipment card separates target from reading and uses native more-info only",()=>{
 const view=new (components.get("thermal-rhythm-equipment-card"))();view.setConfig({entity:"climate.ac",name:"Bedroom AC"});
 view.hass={states:{"climate.ac":{state:"off",attributes:{assumed_state:true,temperature:24,current_temperature:21.8,temperature_unit:"°C"}}},callService:()=>{throw Error("unexpected command")}};
 const content=textOf(view.shadowRoot);assert.match(content,/Mode: Off \(assumed\)/);assert.match(content,/Target temperature: 24 °C/);assert.match(content,/Device temperature: 21.8 °C/);assert.match(content,/physical remote/);
 all(view.shadowRoot).find(e=>e.textContent==="Open native appliance controls").onclick();
 assert.equal(view.lastEvent.type,"hass-more-info");assert.equal(view.lastEvent.detail.entityId,"climate.ac");
 view.hass={states:{"climate.ac":{state:"unavailable",attributes:{temperature:24}}}};
 assert.match(textOf(view.shadowRoot),/Target temperature: Unavailable/);assert.doesNotMatch(textOf(view.shadowRoot),/24 °C/);
});
test("schedule ownership notice uses current household sensor even while editing",()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 panel.zones=[{id:"one",mode:"combined",control_mode:"standalone",schedule_authorized:true,household_status_entity:"sensor.status"}];panel.selected="one";
 const notice=new Element("p");panel.shadowRoot.querySelector=selector=>selector===".schedule-notice"?notice:null;
 panel._hass={states:{"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",schedule_authorized:true}}}};
 panel.draft={wake_time:"07:00"};
 panel.hass={states:{"sensor.status":{state:"Emergency backup not armed",attributes:{control_mode:"emergency_only",schedule_authorized:false}}}};
 assert.match(notice.textContent,/not currently controlling/);assert.equal(panel.draft.wake_time,"07:00");
 panel.hass={states:{"sensor.status":{state:"unavailable"}}};
 assert.match(notice.textContent,/not currently authorised/);
});

test("temporary targets fail closed when live mode or permission is unknown",async()=>{
 let calls=0;
 const view=card({"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone"}},"number.heat":{state:"22",attributes:{min:19,max:27,step:.5}}},()=>{calls++});
 let plus=all(view.shadowRoot).find(e=>e.attributes["aria-label"]==="Increase heating target");assert.equal(plus.disabled,true);await plus.onclick();assert.equal(calls,0);
 view.hass={...view._hass,states:{...view._hass.states,"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",dispatch_permission:true}}}};
 plus=all(view.shadowRoot).find(e=>e.attributes["aria-label"]==="Increase heating target");assert.equal(plus.disabled,false);
 view.hass={...view._hass,states:{...view._hass.states,"sensor.status":{state:"unavailable"}}};
 await plus.onclick();assert.equal(calls,0);assert.ok(all(view.shadowRoot).filter(e=>e.tag==="button").every(e=>e.disabled));
});
test("unavailable incident action is disabled but never-pressed native button is available",()=>{
 const view=new (components.get("thermal-rhythm-health-card"))();view.setConfig({incident:"sensor.incident",ack:"button.ack",snooze:"button.snooze"});
 view.hass={states:{"sensor.incident":{state:"warning",attributes:{reason:"configuration_changed"}},"button.ack":{state:"unavailable"},"button.snooze":{state:"unknown"}}};
 assert.equal(all(view.shadowRoot).find(e=>e.textContent==="Mark as seen").disabled,true);
 assert.equal(all(view.shadowRoot).find(e=>e.textContent==="Snooze reminders for 1 hour").disabled,false);
});

test("compact schedule keeps saved points and status visible while graph and editor are closed",()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 const zone={id:"one",mode:"combined",control_mode:"emergency_only",armed:false};
 panel.selected="one";panel.zones=[zone];panel.original={rhythm_enabled:true,wake_time:"07:35",bed_time:"23:00",reference_temperature_c:23,sleep_temperature_c:21,cool_comfort_c:24,cool_sleep_c:23,curve_points:[{time:"08:30",heat:22,cool:24,transition_minutes:30}]};
 panel.draft=structuredClone(panel.original);panel.points=[{minute:0,heat:21,cool:23},{minute:455,heat:23,cool:24}];
 const view=panel.renderRhythm(zone),nodes=all(view);
 const graph=nodes.find(e=>e.attributes["data-disclosure"]==="scheduleGraph"),editor=nodes.find(e=>e.attributes["data-disclosure"]==="scheduleEditor");
 assert.equal(graph.open,false);assert.equal(editor.open,false);
 assert.match(textOf(view),/not currently controlling/);
 const saved=nodes.find(e=>e.className==="saved-points");assert.ok(saved);assert.match(textOf(saved),/07:35 · Wake · Heating 23 °C/);assert.match(textOf(saved),/08:30 · Additional point/);
 assert.equal(all(graph).some(e=>e.attributes["data-anchor"]),false);
 assert.ok(all(editor).some(e=>e.textContent==="Save schedule"));
 assert.ok(!all(graph).some(e=>e.textContent==="Save schedule"));
 assert.ok(!all(editor).some(e=>e.className==="schedule-notice"));
 editor.open=true;editor.ontoggle();panel.draft.reference_temperature_c=24;
 let changed=panel.renderRhythm(zone);assert.equal(all(changed).find(e=>e.attributes["data-disclosure"]==="scheduleEditor").open,true);assert.match(textOf(changed),/Unsaved changes/);
 assert.match(textOf(all(changed).find(e=>e.className==="saved-points")),/Heating 23 °C/);
 const reopened=all(changed).find(e=>e.attributes["data-disclosure"]==="scheduleEditor");reopened.open=false;reopened.ontoggle();
 changed=panel.renderRhythm(zone);assert.equal(all(changed).find(e=>e.attributes["data-disclosure"]==="scheduleEditor").open,false);assert.equal(panel.draft.reference_temperature_c,24);assert.match(textOf(changed),/Unsaved changes/);
 assert.equal(all(panel.scheduleGraph()).some(e=>e.attributes["data-anchor"]),false);
 panel.disclosures.scheduleEditor=true;assert.ok(all(panel.scheduleGraph()).some(e=>e.attributes["data-anchor"]));
});
test("explicit cancel restores saved summary without reopening the editor",()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 panel.original={reference_temperature_c:22};panel.draft={reference_temperature_c:24};panel.disclosures={scheduleEditor:true,scheduleGraph:true};
 panel.render=()=>{};panel.queueCurvePreview=()=>{};
 panel.cancelSchedule();assert.equal(panel.draft.reference_temperature_c,22);assert.equal(panel.original.reference_temperature_c,22);assert.equal(panel.disclosures.scheduleEditor,false);assert.equal(panel.disclosures.scheduleGraph,true);
});
test("preview failure remains visible when graph and editor are closed",()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();const zone={id:"one",mode:"heating",control_mode:"observe"};
 panel.original={rhythm_enabled:false,wake_time:"07:00",bed_time:"23:00"};panel.draft=structuredClone(panel.original);panel.previewError="Cannot draw this schedule: overlapping points";
 const view=panel.renderRhythm(zone),status=all(view).find(e=>e.className==="muted curve-preview-status");
 assert.match(status.textContent,/overlapping points/);assert.ok(view.children.includes(status));
});

test("compact household details hide technical paragraphs, never backup warning or incident",()=>{
 const view=card({"sensor.status":{state:"Emergency backup not armed",attributes:{control_mode:"emergency_only",backup_permission_state:"disabled",legacy_controller_name:"AHC",legacy_controller_state:"on",pet_guard:true,monitor_status:"too_cold",protected_min_c:19.5,protected_max_c:27,incident:"critical",incident_reason:"too_cold",incident_summary:"Room temperature below limit",activity_evidence:"reported_unverified"}}},()=>{throw Error("unexpected command")});
 const allNodes=all(view.shadowRoot),details=allNodes.find(e=>e.attributes["data-disclosure"]==="climateDetails");
 assert.equal(details.open,false);assert.match(textOf(details),/IR state is assumed/);
 const main=allNodes.find(e=>e.className==="climate"),visible=main.children.filter(e=>e!==details).map(textOf).join(" ");
 assert.match(visible,/will not start automatically/);assert.match(visible,/Room temperature below limit/);assert.match(visible,/Threshold breached/);assert.match(visible,/AHC \(enabled/);assert.doesNotMatch(visible,/Equipment coordination uses reported states/);
 details.open=true;details.ontoggle();view.hass={...view._hass,states:{...view._hass.states,"sensor.room":{state:"22",attributes:{}}}};
 assert.equal(all(view.shadowRoot).find(e=>e.attributes["data-disclosure"]==="climateDetails").open,true);
});
test("1.2.1 frontend alias migrates in place",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))(),calls=[];
 panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v121.js",type:"module"}];return {}}};
 await panel.ensureResource("/thermal_rhythm/frontend-v132.js");
 assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing");
});

test("schedule graph cannot change the draft while saving or after editor collapse",()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 panel.selected="one";panel.zones=[{id:"one",mode:"heating"}];panel.draft={rhythm_enabled:true,reference_temperature_c:22,sleep_temperature_c:19,wake_time:"07:00",bed_time:"23:00"};panel.points=[{minute:0,heat:19},{minute:420,heat:22}];panel.disclosures={scheduleEditor:true};panel.queueCurvePreview=()=>{};
 const handle=all(panel.scheduleGraph()).find(e=>e.attributes["data-anchor"]==="reference_temperature_c");assert.ok(handle);
 panel.saving=true;assert.equal(all(panel.scheduleGraph()).some(e=>e.attributes["data-anchor"]),false);
 handle.handlers.keydown({key:"ArrowUp",preventDefault(){}});assert.equal(panel.draft.reference_temperature_c,22);
 panel.saving=false;panel.disclosures.scheduleEditor=false;handle.handlers.keydown({key:"ArrowUp",preventDefault(){}});assert.equal(panel.draft.reference_temperature_c,22);
});

test("recovery notice distinguishes presence qualification and opens native zone entity without dispatch",()=>{
 const calls=[];const view=card({"sensor.status":{state:"Automatic control not active",attributes:{control_mode:"standalone",automatic_control:false,zone_control_entity:"switch.renamed",recommendation_reason:"presence_unknown",presence_waits:[{input:"Household presence",seconds:902}],native_continuity_attention:[{role:"heat",mode:"off",target_c:6}],last_arm_failure:"Presence is still qualifying."}},"switch.renamed":{state:"off",attributes:{}},"sensor.heat":{state:"unavailable",attributes:{}}},(...args)=>calls.push(args));
 const text=all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" ");
 assert.match(text,/Check native temperature protection/);assert.match(text,/about 16 min remaining/);assert.match(text,/Last rearm attempt/);
 all(view.shadowRoot).find(x=>x.textContent==="Open zone control").onclick();
 assert.equal(view.lastEvent.detail.entityId,"switch.renamed");assert.equal(calls.length,0);
});

test("resource upgrade retains compatibility with the 1.2.2 resource",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v122.js",type:"module"}];if(m.type==="lovelace/resources/update")return {};throw Error(m.type)}};await panel.ensureResource("/thermal_rhythm/frontend-v132.js");assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing");assert.equal(calls[1].url,"/thermal_rhythm/frontend-v132.js")});
test("resource upgrade retains compatibility with the 1.2.5 resource",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v125.js",type:"module"}];if(m.type==="lovelace/resources/update")return {};throw Error(m.type)}};await panel.ensureResource("/thermal_rhythm/frontend-v132.js");assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing");assert.equal(calls[1].url,"/thermal_rhythm/frontend-v132.js")});

test("disarmed Pet Guard distinguishes monitoring from automatic protection",()=>{const view=card({"sensor.status":{state:"Automatic control not active",attributes:{control_mode:"standalone",dispatch_permission:false,pet_guard:true,protected_min_c:19.5,protected_max_c:27,monitor_status:"normal"}}},()=>{throw Error("Unexpected command")});assert.match(all(view.shadowRoot).map(x=>x.textContent).filter(Boolean).join(" "),/Within configured limits · Monitoring only; automatic protection not authorised/)});

 test("comfort target remains prominent during protected standby and adjusts comfort rather than standby",async()=>{const calls=[];const view=card({"sensor.status":{state:"Heating thermostat on standby",attributes:{control_mode:"standalone",dispatch_permission:true,comfort_roles:["heat"],comfort_heat_target:22,comfort_unit:"°C",native_standby_policy:"protected"}},"sensor.heat":{state:"19.5",attributes:{}},"sensor.cool":{state:"27",attributes:{}},"number.heat":{state:"22",attributes:{min:19.5,max:27,step:.5}}},async(...args)=>calls.push(args));const nodes=all(view.shadowRoot);assert.ok(nodes.some(n=>n.textContent==="Current comfort target"));assert.ok(nodes.some(n=>n.textContent==="22.0 °C"));assert.equal(nodes.some(n=>n.textContent==="19.5"),false);await nodes.find(n=>n.attributes["aria-label"]==="Increase heating target").onclick();assert.equal(calls[0][2].value,22.5);});

 test("previous 1.2.6 resource upgrades in place",async()=>{const panel=new (components.get("thermal-rhythm-panel"))();const calls=[];panel._hass={callWS:async m=>{calls.push(m);if(m.type==="lovelace/resources")return [{id:"existing",url:"/thermal_rhythm/frontend-v126.js",type:"module"}];if(m.type==="lovelace/resources/update")return {};throw Error(m.type)}};await panel.ensureResource("/thermal_rhythm/frontend-v132.js");assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"existing")});

test("next scheduled reference is displayed without claiming a future equipment request",()=>{const view=card({"sensor.status":{state:"Following schedule",attributes:{control_mode:"standalone",dispatch_permission:true,comfort_roles:["heat"],comfort_heat_target:22,comfort_unit:"°C",next_schedule_point:1796767200,next_schedule_targets_c:{heat:21.5,cool:24}}}},()=>{});const node=all(view.shadowRoot).find(n=>n.textContent?.startsWith("Next configured schedule point:"));assert.match(node.textContent,/Heating 21\.5 °C/);assert.doesNotMatch(node.textContent,/Cooling 24/);assert.match(node.textContent,/depends on demand and safety checks/)});

test("quick settings use the existing entry and require an explicit apply",async()=>{const saved={season_strategy:"heating",pet_guard:true,protected_min_c:19.5,protected_max_c:27,pet_guard_cross_season:true,rhythm_enabled:true,frost_temperature_c:7};const calls=[];const view=card({"sensor.status":{state:"Following schedule",attributes:{household_preferences:saved,preferences_entry_id:"zone",effective_season:"winter",monitor_status:"normal"}}},()=>{throw Error("unexpected device command")});view.hass={...view._hass,user:{is_admin:true},callWS:async m=>{calls.push(m);return {settings:{...saved,...m.patch}}}};let nodes=all(view.shadowRoot);nodes.find(n=>n.attributes["aria-label"]==="Increase minimum").onclick();assert.equal(calls.length,0);nodes=all(view.shadowRoot);await nodes.find(n=>n.textContent==="Apply changes").onclick();assert.equal(calls.length,1);assert.equal(calls[0].type,"thermal_rhythm/save_preferences");assert.equal(calls[0].patch.protected_min_c,20);assert.equal(calls[0].entry_id,"zone");assert.equal(calls[0].original.protected_min_c,19.5);assert.equal(view.preferenceDraft.protected_min_c,20)});
test("read-only household settings cannot be edited",()=>{const saved={season_strategy:"heating",pet_guard:true,protected_min_c:19.5,protected_max_c:27,pet_guard_cross_season:true,rhythm_enabled:true,frost_temperature_c:7};const view=card({"sensor.status":{state:"Following schedule",attributes:{household_preferences:saved,preferences_entry_id:"zone"}}},()=>{});const nodes=all(view.shadowRoot);assert.equal(nodes.some(n=>n.textContent==="Apply changes"),false);assert.ok(nodes.find(n=>n.attributes["aria-label"]==="Winter season").disabled)});

test("winter away with valid target ignores inactive cooling and keeps protection settings collapsed",()=>{const saved={season_strategy:"auto",pet_guard:true,protected_min_c:20,protected_max_c:27,pet_guard_cross_season:true,rhythm_enabled:true,frost_temperature_c:7};const view=card({"sensor.status":{state:"Standby · Away",attributes:{control_mode:"standalone",automatic_control:true,dispatch_permission:true,comfort_roles:["heat"],comfort_heat_target:20,comfort_unit:"°C",target_context:"away",recommendation_reason:"away",effective_season:"winter",heat_only_recovery:true,current_health:"normal",incident:"normal",backup_permission_state:"permitted",household_preferences:saved,preferences_entry_id:"zone",monitor_status:"normal"}},"sensor.heat":{state:"20",attributes:{}},"sensor.cool":{state:"unavailable",attributes:{}},"number.heat":{state:"20",attributes:{min:20,max:27,step:.5}}},()=>{throw Error("unexpected command")});const nodes=all(view.shadowRoot),main=nodes.find(n=>n.className==="climate"),visible=main.children.filter(n=>n.tag!=="details").map(textOf).join(" ");assert.match(visible,/Away target/);assert.match(visible,/20.0 °C/);assert.doesNotMatch(visible,/Temperature recommendation unavailable|Heating-only recovery|Backup heating is authorised/);assert.ok(nodes.some(n=>n.attributes.role==="switch"));assert.equal(nodes.some(n=>n.textContent==="Apply changes"),false);for(const key of ["quickSeason","quickPet"])assert.equal(nodes.find(n=>n.attributes["data-disclosure"]===key).open,false);assert.equal(nodes.find(n=>n.className?.includes("horizontal-target")).children[0].attributes["aria-label"],"Decrease heating target")});

 test("clearing noncritical health alerts are collapsed, but active and critical alerts remain visible",()=>{
 const view=new (components.get("thermal-rhythm-health-card"))();
 view.setConfig({status:"sensor.status",incident:"sensor.incident"});
 const states={"sensor.status":{state:"normal",attributes:{incident_clearing:true}},"sensor.incident":{state:"warning",attributes:{reason:"insufficient_recovery"}}};
 view.hass={states};
 const details=all(view.shadowRoot).find(e=>e.tag==="details");
 assert.ok(details);assert.equal(details.open,false);assert.match(textOf(details),/Condition cleared/);
 view.hass={states:{...states,"sensor.status":{state:"normal",attributes:{incident_clearing:false}}}};
 assert.equal(all(view.shadowRoot).some(e=>e.tag==="details"),false);
 view.hass={states:{...states,"sensor.incident":{state:"critical",attributes:{reason:"too_cold"}}}};
 assert.equal(all(view.shadowRoot).some(e=>e.tag==="details"),false);
 });

test("startup prioritises one wait with retained details and urgent alerts",()=>{
 const attrs={control_mode:"standalone",persistent_auto:true,auto_requested:true,automatic_control:false,
  dispatch_permission:false,backup_permission_state:"disabled",startup_phase:"presence",monitor_status:"normal",
  presence_waits:[{input:"Household presence",seconds:704},{input:"Proximity",seconds:459}],
  recommendation_reason:"presence_unknown",independent_temperature_c:21.2,incident:"normal",current_health:"normal"};
 const states={"sensor.status":{state:"Auto enabled — waiting for safety checks",attributes:attrs}};
 const view=card(states,()=>assert.fail("no dispatch during render"));
 const visible=n=>n.tag==="details"&&!n.open?"":[n.textContent,...n.children.map(visible)].join(" ");
 const top=visible(view.shadowRoot);
 assert.match(top,/Automatic climate control is starting/);assert.match(top,/12 min remaining/);
 assert.match(top,/Backup heating is not armed/);assert.match(top,/21.2/);
 assert.doesNotMatch(top,/Backup heating is disabled|recommendations unavailable|System health · Normal/);
 assert.match(textOf(view.shadowRoot),/Proximity/);
 view.hass={states:{...states,"sensor.status":{state:"Warning",attributes:{...attrs,incident:"critical",incident_summary:"Temperature too low"}}}};
 assert.match(visible(view.shadowRoot),/Temperature too low/);
 assert.doesNotMatch(visible(view.shadowRoot),/Automatic climate control is starting/);
});
test("monitor fault never gets an all-clear heading",()=>{
 const view=new (components.get("thermal-rhythm-health-card"))();
 view.setConfig({status:"sensor.status",incident:"sensor.incident",equipment:"sensor.equipment"});
 view.hass={states:{"sensor.status":{state:"Waiting",attributes:{monitor_status:"sensor_unavailable"}},"sensor.incident":{state:"normal",attributes:{}},"sensor.equipment":{state:"normal",attributes:{}}}};
 assert.doesNotMatch(textOf(view.shadowRoot),/No active climate alert/);
 assert.match(textOf(view.shadowRoot),/Room temperature monitoring: Unavailable/);
});
test("schedule reports unavailable startup endpoint once and retains real errors",async()=>{
 const panel=new (components.get("thermal-rhythm-schedule-card"))();
 const calls=[];
 panel._hass={user:{is_admin:true},callWS:async msg=>{calls.push(msg.type);throw {code:"unknown_command",message:"Unknown command."}}};
 await panel.refresh();
 assert.match(textOf(panel.shadowRoot),/Retrying automatically/);
 assert.doesNotMatch(textOf(panel.shadowRoot),/Unknown command|Loading schedule/);
 assert.deepEqual(calls,["thermal_rhythm/zones"]);
 panel._hass.callWS=async()=>{throw Error("Access denied")};
 await panel.refresh();
 assert.match(textOf(panel.shadowRoot),/Access denied/);
 assert.doesNotMatch(textOf(panel.shadowRoot),/Retrying automatically/);
});

test("history uses elapsed time, excludes gaps and converts units",()=>{
 const points=context.thermalSeries([{lu:0,s:"20"},{lu:40,s:"unavailable"},{lu:60,s:"24"},{lu:70,s:"unknown"}],10,80,"°C","°C");
 const stats=context.thermalStats(points);
 assert.equal(stats.duration,40);assert.equal(stats.mean,21);assert.equal(stats.min,20);assert.equal(stats.max,24);
 assert.equal(context.thermalSeries([{lu:0,s:"68"}],0,1,"°F","°C")[0].value,20);
 assert.equal(context.thermalSeries([{lu:0,s:"20"}],0,1,"°C","°F")[0].value,68);
 assert.equal(context.thermalSeries([{lu:0,s:""}],0,1,"°C","°C").length,0);
 assert.equal(context.thermalStats([]),null);
});
test("history distinguishes events and reported heating from idle heat mode",()=>{
 const chart=new (components.get("thermal-rhythm-history-card"))();
 chart.setConfig({native:{title:"History"},series:{room:"sensor.room",cool:"sensor.cool"},appliances:["climate.a"],status:"sensor.state",incident:"sensor.incident"});
 chart._hass={states:{"sensor.room":{attributes:{unit_of_measurement:"°C"}}},config:{time_zone:"Europe/Budapest"}};
 chart.start=0;chart.end=86400;chart.width=280;chart.events=true;chart.activity=true;
 chart.data={"sensor.room":[{s:"22",lu:0},{s:"unknown",lu:3600},{s:"21",lu:7200}],
 "sensor.state":[{s:"Following climate schedule",lu:0},{s:"Temporary temperature hold",lu:150},{s:"Backup selected",lu:800}],
 "sensor.incident":[{s:"warning",lu:250}],"climate.a":[{s:"heat",lu:0,a:{hvac_action:"idle"}},{s:"heat",lu:3600,a:{hvac_action:"heating"}}]};
 chart.render();
 const nodes=all(chart.shadowRoot);
 assert.equal(nodes.filter(n=>n.tag==="rect").length,1);assert.equal(nodes.filter(n=>n.tag==="circle").length,3);
 assert.equal(nodes.find(n=>n.tag==="path").attributes.d.split("M").length,3);
 assert.match(textOf(chart.shadowRoot),/95.8%/);assert.match(textOf(chart.shadowRoot),/No readings · Cooling target/);
 const slider=nodes.find(n=>n.tag==="input");slider.value=90;slider.oninput();
 assert.match(slider.attributes["aria-valuetext"],/Room —/);
 assert.equal(nodes.filter(n=>n.tag==="button"&&n.attributes["aria-pressed"]==="true").length,4);
});
test("late history responses cannot replace a newer range or trigger services",async()=>{
 const chart=new (components.get("thermal-rhythm-history-card"))();
 chart.setConfig({native:{title:"History"},series:{room:"sensor.room"}});
 const calls=[];chart._hass={states:{"sensor.room":{attributes:{unit_of_measurement:"°C"}}},callWS:m=>new Promise(resolve=>calls.push({m,resolve}))};
 const first=chart.load();chart.hours=6;const second=chart.load();
 assert.equal(calls[0].m.type,"history/history_during_period");assert.equal(calls[1].m.entity_ids.join(","),"sensor.room");
 calls[1].resolve({"sensor.room":[{lu:0,s:"22"}]});await second;
 calls[0].resolve({});await first;assert.equal(chart.end-chart.start,21600);assert.match(textOf(chart.shadowRoot),/22.0 °C/);
 chart._hass.callWS=async()=>{throw Error("denied")};await chart.load();assert.match(textOf(chart.shadowRoot),/History unavailable/);
 assert.match(textOf(chart.shadowRoot),/Original 24-hour chart/);
});
test("previous 1.2.13 resource is updated in place",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))(),calls=[];
 panel._hass={callWS:async m=>{calls.push(m);return [{id:"original",url:"/thermal_rhythm/frontend-v1213.js",type:"module"}]}};
 await panel.ensureResource("/thermal_rhythm/frontend-v132.js");
 assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"original");
});
test("gentle heating explains the offset without replacing the room target",()=>{
 const view=card({"sensor.status":{state:"Active",attributes:{control_mode:"standalone",dispatch_permission:true,comfort_heat_target:22,boiler_control:{status:"adjusting",offset_c:0.5}}},"sensor.heat":{state:"22.5",attributes:{}}},()=>{throw Error("Unexpected command")});
 const text=all(view.shadowRoot).map(x=>x.textContent).join(" ");
 assert.match(text,/22\.0 °C/);assert.match(text,/0\.5 °C above your schedule/);
});
test("1.2.19 dashboard resource upgrades in place",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))(),calls=[];
 panel._hass={callWS:async m=>{calls.push(m);return [{id:"original",url:"/thermal_rhythm/frontend-v1217.js",type:"module"}]}};
 await panel.ensureResource("/thermal_rhythm/frontend-v132.js");
 assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"original");
});
test("boiler mode is visible above targets without claiming burner activity",()=>{
 for(const [status,label,extra] of [
  ["steady","Following schedule",{}],["standby","Protected standby",{}],
  ["paused","Paused",{dispatch_permission:false}],
  ["paused","Waiting for checks",{automatic_control:false,auto_requested:true,dispatch_permission:false,restart_resume_status:"waiting_for_initial_arm"}],
  ["adjusting","Paused",{dispatch_permission:false}]
 ]){
  const view=card({"sensor.status":{state:"Ready",attributes:{control_mode:"standalone",automatic_control:true,dispatch_permission:true,boiler_control:{status},...extra}}});
  const nodes=all(view.shadowRoot),badge=nodes.find(e=>e.className==="boiler-mode");
  assert.ok(badge);assert.deepEqual(badge.children.map(e=>e.textContent),["Modulating boiler",label]);
  assert.ok(nodes.indexOf(badge)<nodes.findIndex(e=>e.className==="targets"));
 }
 const view=card({"sensor.status":{state:"unavailable",attributes:{boiler_control:{status:"steady"}}}});
 assert.ok(!all(view.shadowRoot).some(e=>e.className==="boiler-mode"));
});
test("style switches all connected surfaces without replacing controls or dispatching",()=>{
 const calls=[],view=card({},()=>calls.push("service")),other=card({},()=>calls.push("service"));
 const storage=new Map();
 context.window.localStorage={setItem:(k,v)=>storage.set(k,v)};
 view.connectedCallback();other.connectedCallback();
 const root=view.shadowRoot,control=all(root).find(e=>e.attributes["aria-label"]==="Increase heating target");
 const options=all(root).filter(e=>e.type==="radio"&&e.name==="tr-appearance");
 assert.equal(options.length,2);assert.equal(options[0].checked,true);
 options[1].checked=true;options[1].onchange();
 for(const el of [view,other])assert.equal(el.attributes["data-tr-style"],"console");
 assert.equal(storage.get("thermal_rhythm.appearance.v1"),"console");
 assert.ok(all(root).includes(control));
 other.disconnectedCallback();delete context.window.localStorage;
 options[0].checked=true;options[0].onchange();
 assert.equal(other.attributes["data-tr-style"],"console");
 assert.equal(view.attributes["data-tr-style"],"classic");
 assert.deepEqual(calls,[]);view.disconnectedCallback();
});
test("1.3.0 resources upgrade in place",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))(),calls=[];
 panel._hass={callWS:async m=>{calls.push(m);return [{id:"original",url:"/thermal_rhythm/frontend-v130.js",type:"module"}]}};
 await panel.ensureResource("/thermal_rhythm/frontend-v132.js");
 assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"original");
});
test("1.3.1 upgrades its existing resource without adding a second module",async()=>{
 const panel=new (components.get("thermal-rhythm-panel"))(),calls=[];
 panel._hass={callWS:async m=>{calls.push(m);return [{id:"original",url:"/thermal_rhythm/frontend-v131.js",type:"module"}]}};
 await panel.ensureResource("/thermal_rhythm/frontend-v132.js");
 assert.equal(calls.length,2);
 assert.equal(calls[1].type,"lovelace/resources/update");assert.equal(calls[1].resource_id,"original");
});
test("summary separates mode, activity and whole-home permission without dispatch",()=>{
 const view=new (components.get("thermal-rhythm-summary-card"))();
 view.setConfig({devices:["climate.a","climate.b","climate.c"],entities:[{entity:"switch.master"}]});
 view.hass={states:{"climate.a":{state:"heat",attributes:{hvac_action:"idle"}},
  "climate.b":{state:"cool",attributes:{assumed_state:true}},
  "climate.c":{state:"unavailable",attributes:{hvac_action:"heating"}},"switch.master":{state:"off"}},
  callService:()=>assert.fail("no service calls")};
 const text=textOf(view.shadowRoot);
 assert.match(text,/Idle/);assert.match(text,/Activity unknown · assumed/);assert.match(text,/Unavailable/);
 assert.doesNotMatch(text,/Heating/);assert.match(text,/Whole-home control · Paused/);
 const button=all(view.shadowRoot).find(e=>e.tag==="button");
 button.onclick();assert.equal(view.lastEvent.type,"hass-more-info");assert.equal(view.lastEvent.detail.entityId,"switch.master");
});
test("temperature checks distinguish problems, clear and missing readings",()=>{
 const view=new (components.get("thermal-rhythm-summary-card"))();
 view.setConfig({checks:true,title:"Temperature checks",entities:["low","high","fault"].map(name=>({name,entity:"binary_sensor."+name}))});
 view.hass={states:{"binary_sensor.low":{state:"on"},"binary_sensor.high":{state:"off"}}};
 const text=textOf(view.shadowRoot);
 for(const label of ["Detected","Clear","Unknown"])assert.ok(text.includes(label));
 assert.doesNotMatch(text,/armed|All OK/);
});
test("difference uses the comfort target and is omitted for stale readings",()=>{
 const attrs={comfort_roles:["heat"],comfort_heat_target:68,comfort_unit:"°F",independent_temperature_c:19,monitor_status:"normal"};
 const view=card({"sensor.status":{state:"Ready",attributes:attrs}});
 assert.match(textOf(view.shadowRoot),/1.8 °F below target/);
 view.hass={states:{"sensor.status":{state:"Ready",attributes:{...attrs,monitor_status:"sensor_stale"}}}};
 assert.doesNotMatch(textOf(view.shadowRoot),/below target/);
});
test("group only matching separation warnings and preserve unrelated messages",()=>{
 const gap=": the requested temperatures are closer than the normal 2 °C gap. Transition season selects at most one role and may remain idle in an overlap; year-round operation requires the full gap.";
 const result=context.scheduleWarnings(["Daytime"+gap,"Sleep"+gap,"Other warning"]);
 assert.equal(result.length,2);assert.ok(result.includes("Other warning"));
 assert.match(result.join(" "),/Daytime, Sleep:.*2 °C.*Year-round/);
});
