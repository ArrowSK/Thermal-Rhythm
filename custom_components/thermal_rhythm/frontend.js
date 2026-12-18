// Local web components. No CDN, external network requests or HTML interpolation.
const E=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=String(text);if(cls)e.className=cls;return e};
const S=(tag,attrs)=>{const e=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e};
const temperatureUnit=hass=>hass?.config?.unit_system?.temperature==="°F"?"°F":"°C";
const displayTemperature=(value,unit)=>value==null?"":Number((unit==="°F"?value*9/5+32:value).toFixed(2));
const internalTemperature=(value,unit)=>value===""?null:Number((unit==="°F"?(Number(value)-32)*5/9:Number(value)).toFixed(4));
function boilerSummary(info,hass){
 const unit=temperatureUnit(hass);
 if(info.status==="adjusting"){
  const amount=Math.abs(info.offset_c)*(unit==="°F"?1.8:1);
  return "Gentle heating · Thermostat target "+amount.toFixed(1)+" "+unit+(info.offset_c>0?" above":" below")+" your schedule";
 }
 if(info.status==="standby")return "Gentle heating · Protected standby";
 if(info.status==="steady")return "Gentle heating · Following your schedule";
 return "Gentle heating · Paused";
}
const labels={reference_temperature_c:"Heating comfort",sleep_temperature_c:"Heating sleep",eco_temperature_c:"Heating Eco",cool_comfort_c:"Cooling comfort",cool_sleep_c:"Cooling sleep",cool_eco_c:"Cooling Eco",wake_time:"Wake time",bed_time:"Bedtime",rise_minutes:"Wake ramp (minutes)",fall_minutes:"Sleep ramp (minutes)",rhythm_enabled:"Smooth daily rhythm"};
// Presentation only. Switching styles must leave the live controls and drafts intact.
const appearanceStorageName="thermal_rhythm.appearance.v1";
const styledCards=new Set();
let appearance="classic";
try{if(window.localStorage?.getItem(appearanceStorageName)==="console")appearance="console"}catch{}
function paintAppearance(card){
 card.setAttribute("data-tr-style",appearance);
 for(const input of card.shadowRoot.querySelectorAll("[data-appearance]")){
  input.checked=input.value===appearance;
 }
}
function selectAppearance(value){
 appearance=value==="console"?"console":"classic";
 for(const card of styledCards)paintAppearance(card);
}
window.addEventListener?.("storage",event=>{
 if(event.key===appearanceStorageName||event.key===null)selectAppearance(event.newValue);
});
class ClimateSurface extends HTMLElement{
 connectStyle(){styledCards.add(this);paintAppearance(this)}
 connectedCallback(){this.connectStyle()}
 disconnectedCallback(){styledCards.delete(this)}
}
function appearancePicker(){
 const row=E("section",undefined,"appearance");
 row.setAttribute("role","radiogroup");row.setAttribute("aria-label","Dashboard style");
 row.append(E("span","Dashboard style","eyebrow"));
 const choices=E("div",undefined,"appearance-options");
 const message=E("small","Applies to Thermal Rhythm cards in this browser.","muted");
 message.setAttribute("role","status");
 for(const [key,name] of [["classic","Classic"],["console","Console"]]){
  const label=E("label"),input=E("input");
  input.type="radio";input.name="tr-appearance";input.value=key;input.checked=appearance===key;
  input.setAttribute("data-appearance",key);
  input.onchange=()=>{
   if(!input.checked)return;
   selectAppearance(key);
   try{window.localStorage.setItem(appearanceStorageName,key);message.textContent=name+" saved in this browser."}
   catch{message.textContent=name+" applied for this session. Browser storage is unavailable."}
  };
  label.append(input,E("span",name));choices.append(label);
 }
 row.append(choices,message);return row;
}
function boilerBadge(hold,hass,startup){
 const b=hold.boiler_control;
 if(!b)return null;
 const waiting=startup||(!hold.automatic_control&&hold.auto_requested&&hold.restart_resume_status?.startsWith("waiting_for_"));
 const state=waiting?"waiting":hold.dispatch_permission!==true?"paused":b.status;
 const label={waiting:"Waiting for checks",paused:"Paused",steady:"Following schedule",standby:"Protected standby",adjusting:"Adjusting"}[state]||"Status unknown";
 const line=E("div",undefined,"boiler-mode");
 line.append(E("strong","Modulating boiler"));
 if(!startup)line.append(E("span",label));
 line.setAttribute("data-mode",state||"unknown");
 if(state==="adjusting"&&Number.isFinite(b.offset_c))line.append(E("small",boilerSummary(b,hass),"muted"));
 return line;
}
const style=`
.appearance{grid-column:1/-1;display:grid;gap:6px;margin-block:14px;max-width:28rem}
.appearance-options{display:grid;grid-template-columns:1fr 1fr;gap:4px;padding:4px;border-radius:14px;background:var(--secondary-background-color,#80808018)}
.appearance-options label{position:relative;cursor:pointer}
.appearance-options input{position:absolute;opacity:0;width:1px;height:1px}
.appearance-options span{display:grid;place-items:center;min-height:44px;line-height:1.35;border:1px solid transparent;border-radius:10px;font-size:16px}
.appearance-options input:focus-visible+span{outline:2px solid var(--primary-color);outline-offset:2px}
.appearance-options input:checked+span{background:var(--card-background-color,#fff);border-color:var(--divider-color);font-weight:650;box-shadow:0 1px 5px #0002}
.appearance-options input:checked+span{text-decoration:underline;text-underline-offset:4px}
.boiler-mode{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:4px 10px;padding:9px 12px;border-radius:14px;background:var(--secondary-background-color,#80808014);font-size:14px;line-height:1.4;margin:0 0 12px;text-align:center}
.boiler-mode span{color:var(--secondary-text-color);display:flex;align-items:center;gap:6px}
.boiler-mode span:before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor}
.boiler-mode:is([data-mode=steady],[data-mode=adjusting]) span:before{background:var(--success-color,#21966d)}
.boiler-mode[data-mode=waiting] span:before{background:var(--warning-color,#d79722)}
.boiler-mode small{flex-basis:100%}
:host([data-tr-style=console]){
 color-scheme:dark;--primary-text-color:#f1fbff;--secondary-text-color:#b9cfdd;--primary-color:#5ce2d2;
 --accent-color:#6ed4ff;--text-primary-color:#06141f;--divider-color:#294757;--card-background-color:#081924;
 --ha-card-background:#06141f;--ha-card-border-color:#294757;--secondary-background-color:#102b3b;
 --primary-background-color:#06141f;--warning-color:#ffd166;--error-color:#ff7883;--success-color:#61efb3;
 color:#f1fbff;font-variant-numeric:tabular-nums;--tr-accent:#5ce2d2;--tr-index:"01"
}
:host(thermal-rhythm-schedule-card[data-tr-style=console]){--tr-index:"02";--tr-accent:#6ed4ff}
:host(thermal-rhythm-history-card[data-tr-style=console]){--tr-index:"03";--tr-accent:#6ed4ff}
:host(thermal-rhythm-health-card[data-tr-style=console]){--tr-index:"04";--tr-accent:#61efb3}
:host(thermal-rhythm-equipment-card[data-tr-style=console]){--tr-index:"05";--tr-accent:#ffc86b}
:host(thermal-rhythm-panel[data-tr-style=console]){--tr-index:"06";--tr-accent:#86a7ff}
:host([data-tr-style=console]) :is(ha-card,main){
 color:#f1fbff;background:linear-gradient(115deg,#102b3b55,transparent 55%),#06141f;
 border:1px solid #294757;border-radius:14px;box-shadow:inset 0 1px #6ed4ff12;box-sizing:border-box
}
:host([data-tr-style=console]) :is(.climate-heading,.card>h2:first-child,main>h1,.chart .top>h2){
 display:flex;align-items:center;gap:10px;overflow-wrap:anywhere;letter-spacing:.065em;
 text-transform:uppercase;font-size:16px;line-height:1.3;font-weight:700;
 background:linear-gradient(135deg,#102b3b,#0b2130);border:1px solid #365566;
 padding:6px 12px 6px 0;min-height:36px;border-radius:3px 16px 3px 3px
}
:host([data-tr-style=console]) :is(.climate-heading,.card>h2:first-child,main>h1,.chart .top>h2)::before{
 content:var(--tr-index);align-self:stretch;display:grid;place-items:center;
 background:var(--tr-accent);color:#06141f;min-width:40px;padding-right:6px;
 clip-path:polygon(0 0,100% 0,80% 100%,0 100%);margin:-6px 0 -6px -1px;font:bold 16px ui-monospace,monospace
}
:host([data-tr-style=console]) .climate div.climate-heading{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:3px 9px;padding-block:9px}
:host([data-tr-style=console]) .climate div.climate-heading::before{grid-area:1/1/3/2;margin-block:-9px;min-width:32px}
:host([data-tr-style=console]) .climate .climate-heading h2{grid-column:2;letter-spacing:.05em;font-size:16px;min-width:0;overflow-wrap:anywhere}
:host([data-tr-style=console]) .climate-heading>ha-icon{display:none}
:host([data-tr-style=console]) .climate-heading .eyebrow{grid-column:2;margin:0;text-transform:none;letter-spacing:normal;overflow-wrap:anywhere}
:host([data-tr-style=console]) .climate-heading .header-switch{grid-area:1/3/3/4;margin:0}
:host([data-tr-style=console]) .climate .target-hero{
 background:radial-gradient(ellipse at 50% 100%,#11415388,transparent 75%),#091e2b;
 border:1px solid #254557;border-radius:10px;padding:16px 6px;box-sizing:border-box
}
:host([data-tr-style=console]) .climate .round-adjust{color:var(--tr-accent);border:1px solid #427489;background:#0b2130}
:host([data-tr-style=console]) :is(.room-reading,.metric,summary,a){color:var(--tr-accent)}
:host([data-tr-style=console]) .boiler-mode{background:#0b2934;border:1px solid #254557;border-radius:7px}
:host([data-tr-style=console]) .appearance-options input:checked+span{background:#5ce2d2;color:#06141f}
:host([data-tr-style=console]) .notice{color:#f1fbff}
:host([data-tr-style=console]) .notice a{color:#b7dcec}

:host{display:block;color:var(--primary-text-color);font:inherit}
main{max-width:1180px;margin:auto;padding:clamp(16px,3vw,32px);box-sizing:border-box;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
main>h1,main>p,main>details,main>.actions,main>label,main>.card{grid-column:1/-1}main>.card.compact{grid-column:auto}
h1{font-size:clamp(28px,3.5vw,36px);letter-spacing:-.03em;line-height:1.15;margin:0 0 6px} h2{font-size:18px;letter-spacing:-.01em;margin:0 0 12px}
p{line-height:1.5} .muted{color:var(--secondary-text-color);font-size:14px}
.card{border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color);padding:clamp(16px,2.4vw,24px);margin:0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:18px}
.metric{font-size:clamp(21px,2.2vw,26px);font-weight:650;line-height:1.2;letter-spacing:-.025em;margin:6px 0;overflow-wrap:anywhere}
label{display:flex;flex-direction:column;gap:6px;font-size:14px}
input,select,button{font:inherit;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:10px;padding:10px 14px;box-sizing:border-box;min-height:44px}
input[type=checkbox]{min-height:24px;width:24px}
button{cursor:pointer} button:hover:not(:disabled){border-color:var(--primary-color)} button:disabled{opacity:.5;cursor:default}
.primary{background:var(--primary-color);color:var(--text-primary-color,#fff);border:0}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
svg{display:block;width:100%;height:auto;max-height:300px} svg text{fill:currentColor;font-size:11px}
a{color:var(--primary-text-color);text-decoration:underline;text-underline-offset:3px} pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}
details{margin-top:14px;border-top:1px solid var(--divider-color);padding-top:12px} summary{cursor:pointer;font-weight:600;line-height:1.5} details p{color:var(--secondary-text-color);font-size:14px}
.disclosure>summary{min-height:44px;box-sizing:border-box;padding:10px 0;overflow-wrap:anywhere}.saved-points{list-style:none;padding:0;margin:8px 0 16px}.saved-points li{padding:9px 0;border-bottom:1px solid var(--divider-color)}.schedule-editor-fields{min-width:0;margin:0;padding:0;border:0}.schedule-draft-state{font-size:14px;margin:8px 0}.climate-details p{margin:8px 0}.schedule-preview-controls{display:flex;flex-wrap:wrap;gap:12px}.schedule-preview-controls>*{flex:1;min-width:min(100%,180px)}
.notice{border-inline-start:3px solid var(--warning-color,currentColor);padding:10px 12px;margin:12px 0;background:var(--secondary-background-color,var(--card-background-color));border-radius:8px;overflow-wrap:anywhere}.notice p{margin:6px 0}.notice strong{display:block}
:focus-visible{outline:2px solid var(--primary-color);outline-offset:3px}
@media(max-width:700px){main{padding:16px;grid-template-columns:minmax(0,1fr)}main>.card.compact{grid-column:1/-1}.actions>*{flex:1 1 auto}}
.curve-mobile-hint{display:none}
.curve-actions{position:sticky;bottom:0;z-index:2;background:var(--card-background-color);padding:12px 0;border-top:1px solid var(--divider-color)}
@media(max-width:520px){.curve-plot{overflow-x:auto;overscroll-behavior-x:contain}.curve-plot svg{min-width:520px;max-width:none}.curve-plot svg text{font-size:16px}.curve-mobile-hint{display:block}}
:host{line-height:1.5;overflow-wrap:anywhere}
main,.card,.climate,fieldset,.grid>*{min-width:0}
main,.grid{gap:16px}
h2,.card>h2{font-size:20px;line-height:1.3;font-weight:600;letter-spacing:-.02em}
h3{font-size:17px;line-height:1.35;margin:16px 0 8px}
p{margin:8px 0}summary{min-height:44px;box-sizing:border-box;padding-block:10px}
details{margin-top:12px;padding-top:4px}
button,input:not([type=checkbox]),select{min-height:44px;max-width:100%}
button{white-space:normal;line-height:1.3}
a{font-weight:500;text-decoration-thickness:1px}
.muted,details p,.climate .eyebrow,.climate .note{color:color-mix(in srgb,var(--primary-text-color) 38%,var(--secondary-text-color))}
:focus-visible{outline:3px solid var(--primary-text-color);outline-offset:2px}
:host .summary-body{border:0;display:grid;gap:10px;padding:20px}
.summary-body p,.summary-body h2{margin:0}
.summary-body a{color:inherit;text-decoration:underline;text-underline-offset:3px;padding:8px 0}
.reading{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:48px;width:100%;box-sizing:border-box;text-align:left;background:var(--secondary-background-color);border:0;border-radius:12px;padding:12px}
.reading>*{overflow-wrap:anywhere;min-width:0}.reading strong{text-align:right}
:host([data-tr-style=console]) .reading{border:1px solid var(--divider-color);border-radius:6px}
:host([data-tr-style=console]) .reading strong{color:var(--tr-accent)}
:host(thermal-rhythm-summary-card[data-tr-style=console]) .summary-body>h2:first-child::before{content:"///"}
:host .climate .room-line{flex-direction:column;align-items:center}
.demand{text-align:center;font-weight:550;margin:8px 0}
.deviation,.delta-caption{display:none}
:host([data-tr-style=console]) .delta-caption{display:block}
:host([data-tr-style=console]) .deviation{display:block;width:min(100%,240px);height:14px;position:relative;background:linear-gradient(90deg,transparent 49.6%,white 49.6% 50.4%,transparent 50.4%),repeating-linear-gradient(90deg,#6593a9 0 1px,transparent 1px 5%) left center/100% 6px no-repeat}
.deviation span{position:absolute;width:6px;height:12px;top:1px;transform:translateX(-50%);background:var(--tr-accent);border-radius:2px}
:host .summary-body .reading[data-attention] {border-inline-start:4px solid var(--warning-color,#bf7200)}
:host ha-card{display:block;overflow:hidden}
:host main{align-content:start;row-gap:8px}
:host main>.appearance{margin-block:4px}
:host main>details{margin:0;padding:4px 0}
:host .climate .room-reading{font-size:clamp(32px,5vw,44px);font-weight:600;font-variant-numeric:tabular-nums}
:host .climate .room-line{flex-wrap:wrap;gap:4px 10px;margin:4px 0}
:host .climate .health-line a{display:inline-flex;align-items:center;min-height:44px;text-decoration:underline}
:host .climate .status{font-size:14px;line-height:1.45;margin:4px auto 12px}
:host .climate .climate-heading h2{font-size:20px}
:host .climate .climate-heading .eyebrow{font-size:14px}
:host .climate .targets{grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr))}
:host .climate .target-readout{container-type:inline-size}
:host .climate .target-readout .value{font-size:clamp(22px,23cqi,46px);white-space:normal}
@media(max-width:520px){.card,main{padding:16px}.actions{gap:8px}.grid{gap:12px}input,select{font-size:16px}}
@media(forced-colors:active){button[aria-pressed=true]{outline:2px solid Highlight}a{text-decoration:underline}}
`;
const readable=value=>value==null?"Unknown":String(value).replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
const descriptions={comfort_schedule:"Following the comfort schedule",disarmed:"Control is not armed",configuration_changed:"Configuration changed; review the zone settings",normal:"Normal",disabled:"Disabled",legacy:"Season helper, if configured",automatic:"Season helper ignored",idle:"Idle",presence_unknown:"Presence is unavailable",sensor_unavailable:"Room sensor is unavailable",sensor_stale:"Room sensor data is too old",external_controller_active:"The selected legacy controller is on or unavailable",transfer_not_primary_safe:"Backup transfer is not confirmed in the primary position",heat_attempt_unconfirmed:"Backup heating requested; actual heating is unconfirmed",inputs_unknown:"Required boiler or room data is unavailable"};
const describe=value=>value==null?"Unknown":descriptions[value]||readable(value);
function previewDescription(date,alarm,timeline,hass){
 let day=date||"Preview date unavailable";
 if(/^\d{4}-\d{2}-\d{2}$/.test(date||"")){const parsed=new Date(date+"T12:00:00Z");if(Number.isFinite(parsed.getTime()))day=new Intl.DateTimeFormat(undefined,{weekday:"long",year:"numeric",month:"long",day:"numeric",timeZone:"UTC"}).format(parsed)}
 const zone=hass?.config?.time_zone;
 return ["Preview: "+day,zone?"Timezone: "+zone:null,alarm||"No alarm information available",timeline].filter(Boolean).join(" · ");
}
function recommendationExplanation(reason,issues,deviceReason){
 if(reason==="advanced_input_unknown"){
  const names=(issues||[]).map(issue=>issue.input+(issue.entities?.length?": "+issue.entities.join(", "):""));
  return "A configured input is unavailable or has an invalid value"+(names.length?" ("+names.join("; ")+")":"")+". Check the input in integration settings; recommendations resume when it is valid.";
 }
 if(deviceReason==="invalid_temperature_step")return "The thermostat's temperature increment is invalid. Check the increment in integration settings.";
 if(reason&&reason!=="comfort_schedule"&&reason!=="adaptive_rhythm")return "Recommendation unavailable: "+describe(reason)+". Check Climate settings for details.";
 return "A recommendation is not available yet. Check Climate settings for the current reason.";
}
function controllerDescription(info){
 const name=info.legacy_controller_name;
 const legacy=name?name+(info.legacy_controller_state==="on"?" (enabled; actual operation not verified)":info.legacy_controller_state==="off"?" (disabled)":" (state unavailable)"):"Existing controller not identified";
 if(info.control_mode==="emergency_only"||info.control_mode==="observe")return "Normal schedule: "+legacy+". Thermal Rhythm does not manage it.";
 if(info.control_mode==="compatibility")return "Existing controller: "+legacy+". Thermal Rhythm can supply a target only when authorised.";
 if(info.control_mode==="standalone")return info.schedule_authorized===true?"Normal schedule: Thermal Rhythm is authorised to make requests.": "Thermal Rhythm is selected, but the normal schedule is not authorised to make requests."+(name?" Configured external controller: "+legacy+".":"");
 return "Current controller is not established.";
}
function backupDescription(info){
 if(info.control_mode!=="emergency_only"&&!(info.control_mode==="standalone"&&info.backup_permission_state))return null;
 if(info.backup_permission_state==="disabled")return ["Backup heating is disabled","The backup will not start automatically. Global permission alone does not arm it. Disabling permission does not turn off a heater that is already running."];
 if(info.backup_permission_state==="blocked")return ["Backup requests are blocked","A current permission or safety condition prevents automatic requests. Check Health."];
 if(info.backup_permission_state==="permitted")return ["Backup heating is authorised","A request is possible only when the configured trigger and all safety checks pass. Heating is not confirmed."];
 return ["Backup permission unknown","Do not rely on automatic backup until its status is checked."];
}
function presenceQualification(info){
 const waits=Array.isArray(info.presence_waits)?info.presence_waits.filter(w=>typeof w.input==="string"&&Number.isFinite(w.seconds)&&w.seconds>=0):[];
 if(info.recommendation_reason!=="presence_unknown"||!waits.length)return null;
 return "Presence is being qualified: "+waits.map(w=>w.input+" · about "+Math.ceil(w.seconds/60)+" min remaining").join("; ")+". Other inputs may also be unavailable. Do not reload to clear this delay.";
}
function startupSummary(info){
 if(!["presence","controller","evidence"].includes(info.startup_phase)||info.automatic_control||
    info.dispatch_permission||info.auto_requested!==true||info.legacy_controller_state==="on"||
    (info.incident&&info.incident!=="normal")||["critical","emergency","warning"].includes(info.current_health)||
    ["too_cold","too_hot","invalid_monitor_limits"].includes(info.monitor_status))return null;
 const seconds=Math.max(0,...(info.presence_waits||[]).map(w=>Number.isFinite(w?.seconds)?w.seconds:0));
 if(info.startup_phase==="controller")return "Checking whether the previous controller is off.";
 if(info.startup_phase==="presence"&&seconds)return "Confirming presence · about "+Math.ceil(seconds/60)+" min remaining for this check.";
 return "Waiting for fresh equipment and sensor readings.";
}
function continuityNotice(info){
 const issues=Array.isArray(info.native_continuity_attention)?info.native_continuity_attention:[];
 if(!issues.length)return null;
 const names=issues.map(i=>(i.role==="cool"?"Cooling":i.role==="heat"?"Heating":"Climate")+" — "+(i.mode||"unknown")+(i.target_c!=null&&Number.isFinite(i.target_c)?" · "+i.target_c+" °C":"")+(i.assumed?" (assumed)":" (reported)"));
 return "Automatic control is not available for this zone. "+names.join("; ")+". The current native setting does not establish autonomous temperature protection. Check the actual appliance, other controllers and opposite-mode equipment before restoring a suitable native target.";
}
function scheduleNotice(info){
 if(startupSummary(info))return "Schedule saved · waiting for startup checks.";
 if(info.control_mode==="observe"||info.control_mode==="emergency_only")return "This schedule is saved for Thermal Rhythm but is not currently controlling your heating or cooling. "+controllerDescription(info);
 if(info.schedule_authorized===true)return "Thermal Rhythm is authorised to use this schedule. Actual equipment requests depend on demand and safety checks.";
 return "This schedule is not currently authorised to make equipment requests. Review the operating mode and permissions.";
}
function incidentNextStep(reason){
 if(reason?.startsWith("primary_restart_waiting_for_")||reason==="primary_restart_heater_unavailable")return "Automatic recovery continues. Review current equipment and recovery details if the condition persists.";
 if(reason==="configuration_changed")return "Review the changed settings and equipment. Only if you intend to resume automatic control, review the zone permission on Overview and rearm after the safety checks.";
 if(reason==="external_controller_active")return "Review which controller owns the equipment in Configuration. Do not enable two controllers for the same appliance.";
 if(reason==="presence_unknown"||reason==="advanced_input_unknown")return "Review the configured presence or other required input in Configuration. Recommendation failure does not establish an appliance fault.";
 if(reason==="temperature_monitor_unavailable"||reason==="primary_temperature_sensor_unavailable_using_fallback")return "Check the room temperature sensor, its last report and the configured fallback.";
 if(reason==="too_cold"||reason==="too_hot"||reason==="protected_temperature_unserved"||reason==="protected_temperature_breached"||reason==="frost_room_temperature_low")return "Check the actual room temperature, equipment and protection permissions. Arrange local help if necessary.";
 return "Check the relevant native equipment or sensor in Equipment or Configuration before re-enabling control.";
}
function holdPolicy(info){
 const minutes=info.manual_override_minutes;
 const duration=Number.isFinite(minutes)?minutes+" minutes":null;
 const policies={duration:duration?"for "+duration:null,duration_or_bed:duration?"for "+duration+" or until bedtime, whichever is earlier":null,bedtime:"until bedtime",next_period:"until the next configured schedule point",nightly:"until the configured nightly reset",permanent:"until you resume the schedule"};
 const text=policies[info.manual_override_policy];
 return text?"Temperature requests create a hold "+text+(Number.isFinite(info.manual_override_return_minutes)&&info.manual_override_return_minutes>0?", then return over "+info.manual_override_return_minutes+" minutes where applicable.":"."):null;
}
function currentScheduleInfo(hass,zone){
 if(!zone?.household_status_entity)return zone||{};
 const state=hass?.states?.[zone.household_status_entity];
 return state&&!["unknown","unavailable"].includes(state.state)?{...zone,...state.attributes}:{};
}
function refreshScheduleNotice(panel){
 const notice=panel.shadowRoot.querySelector(".schedule-notice");
 if(notice)notice.textContent=scheduleNotice(currentScheduleInfo(panel._hass,panel.zones.find(z=>z.id===panel.selected)));
}
function schedulePointList(draft,mode,unit){
 const points=[{time:draft.wake_time,label:"Wake",heat:draft.reference_temperature_c,cool:draft.cool_comfort_c},{time:draft.bed_time,label:"Bedtime",heat:draft.sleep_temperature_c,cool:draft.cool_sleep_c},...(draft.curve_points||[]).map(p=>({...p,label:"Additional point"}))];
 return points.filter(p=>p.time).sort((a,b)=>String(a.time).localeCompare(String(b.time))).map(p=>{
 const values=[mode!=="cooling"&&Number.isFinite(p.heat)?"Heating "+displayTemperature(p.heat,unit)+" "+unit:null,mode!=="heating"&&Number.isFinite(p.cool)?"Cooling "+displayTemperature(p.cool,unit)+" "+unit:null].filter(Boolean);
 return E("li",String(p.time).slice(0,5)+" · "+p.label+(values.length?" · "+values.join(" · "):""));
 });
}
// Preserve native disclosure state across HA state updates.
function disclosure(owner,key,label,defaultOpen=false,onChange){
 const states=owner.disclosures||(owner.disclosures={});
 const node=E("details",undefined,"disclosure");
 node.setAttribute("data-disclosure",key);
 node.append(E("summary",label));
 node.open=states[key]??defaultOpen;
 node.ontoggle=()=>{if(!node.isConnected)return;states[key]=node.open;onChange?.(node.open)};
 return node;
}
function draftDirty(panel){return !!panel.draft&&!!panel.original&&JSON.stringify(panel.draft)!==JSON.stringify(panel.original)}
function scheduleWarnings(messages){
 const groups=new Map(),rest=[];
 for(const text of messages||[]){
  const match=/^(.+): the requested temperatures are closer than the normal ([\d.]+ °C) gap\. Transition season selects at most one role and may remain idle in an overlap; year-round operation requires the full gap\.$/.exec(text);
  if(!match){rest.push(text);continue}
  const [,period,gap]=match;
  if(!groups.has(gap))groups.set(gap,new Set());
  groups.get(gap).add(period);
 }
 for(const [gap,periods] of groups)rest.push([...periods].join(", ")+": heating and cooling targets are less than "+gap+" apart. During seasonal transitions only one can run and both may stay idle. Year-round operation requires the full gap.");
 return rest;
}
function draftStatus(panel){return draftDirty(panel)?"Unsaved changes — retained when the editor is closed. Save to apply, or Cancel to discard.":"No unsaved changes."}
const explanation=(title,text)=>{const d=E("details");d.append(E("summary",title),E("p",text));return d};
const metric=(label,value)=>{const d=E("div");d.append(E("div",label,"muted"),E("div",value??"—","metric"));return d};
function nextPointTime(draft){
 const minutes=value=>{const [h,m]=String(value).split(":").map(Number);return h*60+m};
 const events=[{minute:minutes(draft.wake_time),duration:draft.rise_minutes},{minute:minutes(draft.bed_time),duration:draft.fall_minutes},...(draft.curve_points||[]).map(p=>({minute:minutes(p.time),duration:p.transition_minutes}))];
 if(events.some(e=>!Number.isFinite(e.minute)||!Number.isFinite(e.duration)))return null;
 for(let offset=0;offset<1440;offset+=15){const minute=(720+offset)%1440;if(!events.some(e=>e.minute===minute))return String(Math.floor(minute/60)).padStart(2,"0")+":"+String(minute%60).padStart(2,"0")}
 return null;
}
function plot(points,editor,unit="°C",alarmPoints=[]){
 const svg=S("svg",{viewBox:"0 0 660 240",role:editor?"group":"img","aria-label":"Daily target temperatures; orange heating and blue cooling. Solid lines show the usual schedule; dashed lines show the alarm-adjusted schedule, when available."});
 const vals=[...points,...alarmPoints].flatMap(p=>[p.heat,p.cool]).filter(Number.isFinite);
 if(editor)for(const item of editor.anchors)if(Number.isFinite(item.value))vals.push(item.value);
 if(!vals.length)return svg;
 const lo=Math.floor(Math.min(...vals)-1),hi=Math.ceil(Math.max(...vals)+1);
 const x=m=>70+m/1440*568,y=v=>20+(hi-v)/(hi-lo)*176;
 for(let i=0;i<=4;i++){const v=lo+(hi-lo)*i/4;svg.append(S("line",{x1:70,x2:638,y1:y(v),y2:y(v),stroke:"currentColor",opacity:.15}));const t=S("text",{x:64,y:y(v)+4,"text-anchor":"end"});t.textContent=displayTemperature(v,unit).toFixed(1)+"°";svg.append(t)}
 for(let m=0;m<=1440;m+=240){const t=S("text",{x:x(m),y:217,"text-anchor":"middle"});t.textContent=String(m/60).padStart(2,"0")+":00";svg.append(t)}
 let band=[];
 const drawBand=()=>{if(band.length>1){const upper=band.map(p=>`${x(p.minute)} ${y(p.cool)}`),lower=[...band].reverse().map(p=>`${x(p.minute)} ${y(p.heat)}`);svg.append(S("path",{d:`M${upper.join(" L")} L${lower.join(" L")} Z`,fill:"var(--primary-color)",opacity:.2,"aria-hidden":"true"}))}band=[]};
 for(const point of points){if(Number.isFinite(point.heat)&&Number.isFinite(point.cool))band.push(point);else drawBand()}drawBand();
 for(const [key,color] of [["heat","#c78548"],["cool","#4a91d1"]]){
  let d="",first=true;
  for(const p of points){if(!Number.isFinite(p[key])){first=true;continue}d+=(first?"M":"L")+x(p.minute)+" "+y(p[key])+" ";first=false}
  if(d)svg.append(S("path",{d,fill:"none",stroke:color,"stroke-width":3,"stroke-linejoin":"round"}));
 }
 for(const [key,color] of [["heat","#c78548"],["cool","#4a91d1"]]){
  let d="",first=true;
  for(const p of alarmPoints){if(!Number.isFinite(p[key])){first=true;continue}d+=(first?"M":"L")+x(p.minute)+" "+y(p[key])+" ";first=false}
  if(d)svg.append(S("path",{d,fill:"none",stroke:color,"stroke-width":3,"stroke-dasharray":"7 5","stroke-linejoin":"round","aria-hidden":"true"}));
 }
 if(editor){
  for(const anchor of editor.anchors){
   if(!Number.isFinite(anchor.value)||!Number.isFinite(anchor.minute))continue;
   const handle=S("circle",{cx:x(anchor.minute),cy:y(anchor.value),r:12,fill:"var(--card-background-color)",stroke:anchor.color,"stroke-width":3,tabindex:0,role:"slider","data-anchor":anchor.key,"aria-label":anchor.label,"aria-valuemin":displayTemperature(5,unit),"aria-valuemax":displayTemperature(40,unit),"aria-valuenow":displayTemperature(anchor.value,unit),"aria-valuetext":`${displayTemperature(anchor.value,unit)} ${unit} at ${anchor.time}`});
   handle.style.cursor="grab";handle.style.touchAction="none";
   const coordinate=event=>{const p=svg.createSVGPoint();p.x=event.clientX;p.y=event.clientY;return p.matrixTransform(svg.getScreenCTM().inverse())};
   let drag=null,original=null;
   handle.addEventListener("pointerdown",event=>{if(event.button!==0)return;event.preventDefault();drag=event.pointerId;original={minute:editor.minute(anchor),value:editor.value(anchor)};handle.setPointerCapture(drag);handle.style.cursor="grabbing"});
   handle.addEventListener("pointermove",event=>{if(drag!==event.pointerId)return;const p=coordinate(event);const minute=Math.max(0,Math.min(1439,Math.round((p.x-70)/568*1440/15)*15));const value=Math.max(5,Math.min(40,Math.round((hi-(p.y-20)/176*(hi-lo))*2)/2));editor.change(anchor,minute,value,false);handle.setAttribute("cx",x(minute));handle.setAttribute("cy",y(value));handle.setAttribute("aria-valuenow",displayTemperature(value,unit));handle.setAttribute("aria-valuetext",`${displayTemperature(value,unit)} ${unit} at ${String(Math.floor(minute/60)).padStart(2,"0")}:${String(minute%60).padStart(2,"0")}`)});
   const finish=event=>{if(drag!==event.pointerId)return;drag=null;handle.style.cursor="grab";editor.preview()};
   handle.addEventListener("pointerup",finish);handle.addEventListener("pointercancel",event=>{if(drag!==event.pointerId)return;editor.change(anchor,original.minute,original.value,false);finish(event)});
   handle.addEventListener("keydown",event=>{if(!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(event.key))return;event.preventDefault();let minute=editor.minute(anchor),value=editor.value(anchor);if(event.key==="ArrowUp")value+=0.5;if(event.key==="ArrowDown")value-=0.5;if(event.key==="ArrowRight")minute+=15;if(event.key==="ArrowLeft")minute-=15;editor.change(anchor,Math.max(0,Math.min(1439,minute)),Math.max(5,Math.min(40,value)),true)});
   svg.append(handle)
  }
 }
 return svg;
}
class ThermalRhythmPanel extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"});this.zones=[];this.selected=null;this.draft=null;this.original=null;this.busy=false;this.generation=0;this.previewGeneration=0;this.previewDateChoice=null;this.weekday=new Date().getDay()+6;this.weekday%=7}
 set hass(v){const first=!this._hass;this._hass=v;refreshScheduleNotice(this);if(first&&this.isConnected)this.refresh()}
 connectedCallback(){super.connectedCallback();if(this._hass)this.refresh();this.timer=setInterval(()=>{if(!this.draft&&!document.hidden)this.refresh()},30000)}
 disconnectedCallback(){super.disconnectedCallback();clearInterval(this.timer);clearTimeout(this.previewTimer);this.previewGeneration++;this.generation++}
 async refresh(){if(this.busy||!this._hass)return;this.busy=true;const generation=++this.generation;try{
  const zones=await this._hass.callWS({type:"thermal_rhythm/zones"});if(generation!==this.generation)return;
  this.zones=zones;if(!zones.some(z=>z.id===this.selected))this.selected=zones[0]?.id;this.error="";this.waitingForZones=false;this.render();
 }catch(e){
  if(generation!==this.generation)return;
  // The card may load before HA registers the integration's read endpoint.
  // Keep the existing 30 s read retry. Never retry a save or a control call.
  this.waitingForZones=!this.zones.length&&!this.draft&&(e.code==="unknown_command"||e.message==="Unknown command.");
  this.error=this.waitingForZones?"Climate settings are unavailable. Retrying automatically. If this persists, check the integration.":e.message||String(e);
  this.render()
 }finally{this.busy=false}}
 async loadCurve(){this.error="";const id=this.selected,generation=++this.previewGeneration;try{const data=await this._hass.callWS({type:"thermal_rhythm/curve",entry_id:id,...(this.previewDateChoice?{date:this.previewDateChoice}:{weekday:this.weekday})});if(generation!==this.previewGeneration||id!==this.selected)return;this.original=structuredClone(data.settings);this.draft=structuredClone(data.settings);this.points=data.points;this.alarmPoints=data.alarm_points||[];this.alarmDescription=data.alarm_description||"";this.previewDate=data.preview_date||"";this.timelineNote=data.timeline_note||"";this.previewWarnings=scheduleWarnings(data.warnings);this.previewError="";this.saveMessage="";this.render()}catch(e){if(generation!==this.previewGeneration)return;this.error=e.message;this.render()}}
 scheduleGraph(){return this.saving||!(this.disclosures?.scheduleEditor??!this.compactSchedule)?plot(this.points||[],null,temperatureUnit(this._hass),this.alarmPoints||[]):this.curvePlot()}
 updateDraftStatus(){const status=this.shadowRoot.querySelector(".schedule-draft-state");if(status)status.textContent=draftStatus(this)}
 cancelSchedule(){clearTimeout(this.previewTimer);this.previewGeneration++;this.error="";this.saveMessage="";this.previewError="";this.previewWarnings=[];if(this.compactSchedule&&this.original){this.draft=structuredClone(this.original);(this.disclosures||(this.disclosures={})).scheduleEditor=false;this.points=[];this.alarmPoints=[];this.render();this.queueCurvePreview()}else{this.draft=null;this.render()}}
 curvePlot(){
  const z=this.zones.find(item=>item.id===this.selected),draft=this.draft,unit=temperatureUnit(this._hass);
  if(!draft?.rhythm_enabled||!z)return plot(this.points||[],null,unit,this.alarmPoints||[]);
  const anchors=[];
  const add=(key,timeKey,label,color)=>{const clock=String(draft[timeKey]).slice(0,5),parts=clock.split(":").map(Number);anchors.push({key,timeKey,label,color,value:draft[key],minute:parts[0]*60+parts[1],time:clock})};
  if(z.mode!=="cooling"){add("reference_temperature_c","wake_time","Heating comfort at wake time", "#c78548");add("sleep_temperature_c","bed_time","Heating sleep at bedtime", "#c78548")}
  if(z.mode!=="heating"){add("cool_comfort_c","wake_time","Cooling comfort at wake time", "#4a91d1");add("cool_sleep_c","bed_time","Cooling sleep at bedtime", "#4a91d1")}
  for(const [index,point] of (draft.curve_points||[]).entries())for(const [role,color] of [["heat","#c78548"],["cool","#4a91d1"]]){
   if(z.mode==="heating"&&role==="cool"||z.mode==="cooling"&&role==="heat")continue;
   const clock=String(point.time).slice(0,5),[h,m]=clock.split(":").map(Number);
   anchors.push({key:`point-${index}-${role}`,index,role,label:`${role==="heat"?"Heating":"Cooling"} point ${index+1}`,color,value:point[role],minute:h*60+m,time:clock})
  }
  const editor={anchors,minute:a=>{const source=a.index===undefined?this.draft[a.timeKey]:this.draft.curve_points[a.index].time;const [h,m]=String(source).split(":").map(Number);return h*60+m},value:a=>a.index===undefined?this.draft[a.key]:this.draft.curve_points[a.index][a.role],
   change:(a,minute,value,preview)=>{if(this.saving||this.disclosures?.scheduleEditor===false)return;const time=String(Math.floor(minute/60)).padStart(2,"0")+":"+String(minute%60).padStart(2,"0");if(a.index===undefined){this.draft[a.key]=value;this.draft[a.timeKey]=time;for(const [key,val] of [[a.key,displayTemperature(value,unit)],[a.timeKey,time]]){const field=this.shadowRoot.querySelector(`[data-curve-field="${key}"]`);if(field)field.value=val}}else{const point=this.draft.curve_points[a.index];point[a.role]=value;point.time=time;for(const [key,val] of [[a.role,displayTemperature(value,unit)],["time",time]]){const field=this.shadowRoot.querySelector(`[data-point-index="${a.index}"][data-point-field="${key}"]`);if(field)field.value=val}}if(preview)this.queueCurvePreview()},preview:()=>this.queueCurvePreview()};
  return plot(this.points||[],editor,unit,this.alarmPoints||[])
 }
 queueCurvePreview(){
  clearTimeout(this.previewTimer);if(this.saveMessage?.startsWith("Schedule was not saved")){this.error="";this.shadowRoot.querySelector(".curve-save-error")?.remove()}this.saveMessage="";this.updateDraftStatus();const generation=++this.previewGeneration;
  const list=this.shadowRoot.querySelector(".configured-points"),zone=this.zones.find(z=>z.id===this.selected);if(list&&this.draft&&zone)list.replaceChildren(...schedulePointList(this.draft,zone.mode,temperatureUnit(this._hass)));
  this.previewTimer=setTimeout(async()=>{
   if(!this.draft||!this.isConnected)return;
   const entry=this.selected, day=this.previewDateChoice?{date:this.previewDateChoice}:{weekday:this.weekday}, patch=structuredClone(this.draft);
   try{
    const result=await this._hass.callWS({type:"thermal_rhythm/curve",entry_id:entry,...day,patch});
    if(generation!==this.previewGeneration||entry!==this.selected||!this.draft)return;
    this.points=result.points;this.alarmPoints=result.alarm_points||[];this.alarmDescription=result.alarm_description||"";this.previewDate=result.preview_date||"";this.timelineNote=result.timeline_note||"";this.previewWarnings=scheduleWarnings(result.warnings);this.previewError="";
    const graph=this.shadowRoot.querySelector(".curve-plot"),focused=this.shadowRoot.activeElement?.getAttribute("data-anchor");if(graph){graph.replaceChildren(this.scheduleGraph());if(focused)graph.querySelector(`[data-anchor="${focused}"]`)?.focus()}
    const details=this.shadowRoot.querySelector(".curve-alarm-details");if(details)details.textContent=previewDescription(this.previewDate,this.alarmDescription,this.timelineNote,this._hass);
    const status=this.shadowRoot.querySelector(".curve-preview-status");if(status)status.textContent=this.previewWarnings.length?this.previewWarnings.join(" ")+" You can save for monitoring; automatic control may be blocked.":"Preview updated. Changes are not saved.";
   }catch(e){
    if(generation!==this.previewGeneration||entry!==this.selected||!this.draft)return;
    this.points=[];this.alarmPoints=[];this.previewError="Cannot draw this schedule: "+(e.message||String(e));const graph=this.shadowRoot.querySelector(".curve-plot");if(graph)graph.replaceChildren(this.scheduleGraph());
    const status=this.shadowRoot.querySelector(".curve-preview-status");if(status)status.textContent=this.previewError;
   }
  },300);
 }
 async submitCurve(save=false){if(this.saving)return;const id=this.selected;const draft=structuredClone(this.draft);if(save){this.saving=true;this.saveMessage="Saving schedule…";this.render()}try{
  clearTimeout(this.previewTimer);this.previewGeneration++;
  const result=await this._hass.callWS({type:save?"thermal_rhythm/save_curve":"thermal_rhythm/curve",entry_id:id,patch:draft,...(save?{original:this.original}:this.previewDateChoice?{date:this.previewDateChoice}:{weekday:this.weekday})});
  if(id!==this.selected)return;
  if(save){
   if(result?.saved!==true)throw Error("The schedule was not confirmed as saved.");
   this.original=structuredClone(result.settings||draft);
   this.draft=structuredClone(this.original);
   this.error="";this.previewError="";this.previewWarnings=scheduleWarnings(result.warnings);
   const mode=this.zones.find(z=>z.id===id)?.control_mode;
   this.saveMessage="Schedule saved. "+(mode==="observe"?"Monitoring mode remains active.":"The existing control state is preserved.")+(result.warnings?.length?" Automatic control may be blocked where the configured separation is not met: "+this.previewWarnings.join(" "):"");
   this.render();
  }else{this.points=result.points;this.alarmPoints=result.alarm_points||[];this.alarmDescription=result.alarm_description||"";this.previewDate=result.preview_date||"";this.timelineNote=result.timeline_note||"";this.previewWarnings=scheduleWarnings(result.warnings);this.previewError="";this.saveMessage=this.previewWarnings.join(" ");this.error="";this.render()}
 }catch(e){this.error=e.message||String(e);this.saveMessage=this.error.startsWith("Settings saved,")?this.error:"Schedule was not saved: "+this.error+" Your changes are still here.";this.render()}finally{if(save){this.saving=false;this.render()}}}
 async ensureResource(resource){
  const resources=await this._hass.callWS({type:"lovelace/resources"});
  if(resources.some(r=>r.url===resource&&r.type==="module"))return;
  const legacy=new Set(["/thermal_rhythm/frontend-v131.js","/thermal_rhythm/frontend-v130.js","/thermal_rhythm/frontend-v1217.js","/thermal_rhythm/frontend-v1213.js","/thermal_rhythm/frontend-v1212.js","/thermal_rhythm/frontend-v1211.js","/thermal_rhythm/frontend-v1210.js","/thermal_rhythm/frontend-v128.js","/thermal_rhythm/frontend-v127.js","/thermal_rhythm/frontend-v126.js","/thermal_rhythm/frontend-v125.js","/thermal_rhythm/frontend-v122.js","/thermal_rhythm/frontend-v121.js","/thermal_rhythm/frontend-v111.js","/thermal_rhythm/frontend-v110.js","/thermal_rhythm/frontend-v100.js","/thermal_rhythm/frontend-v0916.js","/thermal_rhythm/frontend-v0915.js","/thermal_rhythm/frontend-v0914.js","/thermal_rhythm/frontend-v0913.js","/thermal_rhythm/frontend-v0912.js","/thermal_rhythm/frontend-v0911.js","/thermal_rhythm/frontend-v0910.js","/thermal_rhythm/frontend-v098.js","/thermal_rhythm/frontend-v096.js","/thermal_rhythm/frontend-v095.js","/thermal_rhythm/frontend-v093.js","/thermal_rhythm/frontend-v092.js","/thermal_rhythm/frontend-v090ui.js","/thermal_rhythm/frontend-v062.js","/thermal_rhythm/frontend-v061.js","/thermal_rhythm/frontend-v060.js"]);
  const existing=resources.find(r=>legacy.has(r.url)&&r.type==="module"&&r.id);
  if(existing)await this._hass.callWS({type:"lovelace/resources/update",resource_id:existing.id,res_type:"module",url:resource});
  else await this._hass.callWS({type:"lovelace/resources/create",res_type:"module",url:resource});
 }
 async cleanupResources(resource){
  const aliases=new Set(["/thermal_rhythm/frontend-v131.js","/thermal_rhythm/frontend-v130.js","/thermal_rhythm/frontend-v1217.js","/thermal_rhythm/frontend-v1213.js","/thermal_rhythm/frontend-v1212.js","/thermal_rhythm/frontend-v1211.js","/thermal_rhythm/frontend-v1210.js","/thermal_rhythm/frontend-v128.js","/thermal_rhythm/frontend-v127.js","/thermal_rhythm/frontend-v126.js","/thermal_rhythm/frontend-v125.js","/thermal_rhythm/frontend-v122.js","/thermal_rhythm/frontend-v121.js","/thermal_rhythm/frontend-v111.js","/thermal_rhythm/frontend-v110.js","/thermal_rhythm/frontend-v100.js","/thermal_rhythm/frontend-v0916.js","/thermal_rhythm/frontend-v0915.js","/thermal_rhythm/frontend-v0914.js","/thermal_rhythm/frontend-v0913.js","/thermal_rhythm/frontend-v0912.js","/thermal_rhythm/frontend-v0911.js","/thermal_rhythm/frontend-v0910.js","/thermal_rhythm/frontend-v098.js","/thermal_rhythm/frontend-v096.js","/thermal_rhythm/frontend-v095.js","/thermal_rhythm/frontend-v093.js","/thermal_rhythm/frontend-v092.js","/thermal_rhythm/frontend-v090ui.js","/thermal_rhythm/frontend-v062.js","/thermal_rhythm/frontend-v061.js","/thermal_rhythm/frontend-v060.js"]);
  const resources=await this._hass.callWS({type:"lovelace/resources"});
  if(!resources.some(r=>r.url===resource&&r.type==="module"))throw Error("The current dashboard resource is missing; older resources were kept.");
  for(const entry of resources)if(entry.id&&entry.type==="module"&&aliases.has(entry.url))await this._hass.callWS({type:"lovelace/resources/delete",resource_id:entry.id});
 }
 async createDashboard(){
  if(this.creating)return;this.creating=true;
  const path="thermal-rhythm-climate";
  try{
   const resource="/thermal_rhythm/frontend-v132.js";
   const existing=await this._hass.callWS({type:"lovelace/dashboards/list"});
   const config=await this._hass.callWS({type:"thermal_rhythm/dashboard_spec"});
   if(existing.some(d=>d.url_path===path)){
    const current=await this._hass.callWS({type:"lovelace/config",url_path:path,force:true});
    if(!Array.isArray(current.views))throw Error("Dashboard configuration is not editable. No changes were made.");
    const original=JSON.stringify(current);
    const overview=current.views.find(v=>v.path==="overview");
    const generated=config.views.find(v=>v.path==="overview");
    const cardLists=view=>Array.isArray(view?.cards)?[view.cards]:
     (view?.sections||[]).filter(section=>Array.isArray(section.cards)).map(section=>section.cards);
    const lists=cardLists(overview);
    const cards=lists.flat();
    const generatedCards=cardLists(generated).flat();
    const controls=generatedCards.filter(c=>c.type==="custom:thermal-rhythm-household-card");
    // Update only the exact original generated text and master row; preserve edits.
    const oldIntro="## Your home\nAdjust the temperature when you need to. Automatic control follows your schedule when active. Pause stops automatic changes, not heating or cooling itself.";
    const newIntro=generatedCards.find(c=>c.type==="markdown"&&c.content?.startsWith("## Your home\n"));
    for(const card of cards)if(card.type==="markdown"&&card.content===oldIntro&&newIntro)card.content=newIntro.content;
    const generatedMaster=generatedCards.find(c=>["entities","custom:thermal-rhythm-summary-card"].includes(c.type)&&["Automatic control","Automatic climate management","Control permissions"].includes(c.title));
    for(const card of cards){
     if(card.type!=="entities"||card.title!=="Automatic climate management"||card.show_header_toggle!==false||card.entities?.length!==1)continue;
     const row=card.entities[0],fresh=generatedMaster?.entities?.[0];
     if(row?.entity===fresh?.entity&&row?.name==="Automatic climate control"&&Object.keys(row).length===2)row.name=fresh.name;
    }
    const present=new Set(cards.filter(c=>c.type==="custom:thermal-rhythm-household-card").map(c=>c.status));
    lists[0]?.unshift(...controls.filter(c=>!present.has(c.status)));
    for(const card of cards.filter(c=>c.type==="custom:thermal-rhythm-household-card"&&!c.source)){
     const match=controls.find(c=>c.status===card.status&&c.source);
     if(match)card.source=match.source;
    }
    // Replace the previous generated Equipment gear, but preserve other icons.
    const equipment=current.views.find(v=>v.path==="equipment"&&v.title==="Equipment");
    if(equipment?.icon==="mdi:cog")equipment.icon="mdi:devices";
    // Add newly configured appliances only to the original generated layout.
    // Custom layouts are left untouched, and configured entities are never guessed.
    const generatedEquipment=config.views.find(v=>v.path==="equipment");
    const originalNotice="Native appliance controls are separate from Thermal Rhythm. Changing equipment modes here may suspend automatic management. Use the Overview for everyday operation.";
    if(Array.isArray(equipment?.cards)&&equipment.cards.some(c=>c.type==="markdown"&&c.content===originalNotice)){
     const applianceTypes=["thermostat","tile","custom:thermal-rhythm-equipment-card"];const existingEntities=new Set(equipment.cards.filter(c=>applianceTypes.includes(c.type)).map(c=>c.entity));
     for(const card of generatedEquipment?.cards||[]){
      if(applianceTypes.includes(card.type)&&!existingEntities.has(card.entity)){equipment.cards.push(card);existingEntities.add(card.entity)}
     }
    }
    const admin=config.views.find(v=>v.path==="configuration");
    const existingAdmin=current.views.find(v=>v.path==="configuration");
    if(existingAdmin&&!existingAdmin.cards?.some(c=>c.type==="custom:thermal-rhythm-admin-card"))throw Error("A different Configuration view already exists. No dashboard changes were made.");
    if(!existingAdmin)current.views.push(admin);
    // The original generated configuration has one card and no badges. A panel
    // view lets it use the available width; preserve explicitly customised views.
    else if(existingAdmin.type===undefined&&!existingAdmin.badges?.length&&existingAdmin.cards?.length===1&&existingAdmin.cards[0].type==="custom:thermal-rhythm-admin-card")existingAdmin.type="panel";
    const latest=await this._hass.callWS({type:"lovelace/config",url_path:path,force:true});
    if(JSON.stringify(latest)!==original)throw Error("Dashboard changed during the update. Please retry; your changes were preserved.");
    await this.ensureResource(resource);
    const beforeSave=await this._hass.callWS({type:"lovelace/config",url_path:path,force:true});
    if(JSON.stringify(beforeSave)!==original)throw Error("Dashboard changed during the update. Please retry; your changes were preserved.");
    await this._hass.callWS({type:"lovelace/config/save",url_path:path,config:current});
    await this._hass.callWS({type:"thermal_rhythm/finish_dashboard"});
    await this.cleanupResources(resource);
   window.location.assign("/"+path+"/overview");return;
   }
   await this._hass.callWS({type:"lovelace/dashboards/create",title:"Climate Control",url_path:path,icon:"mdi:thermometer-auto",show_in_sidebar:true,require_admin:false,mode:"storage"});
   let present=false;
   try{await this._hass.callWS({type:"lovelace/config",url_path:path,force:true});present=true}catch(e){if(e.code!=="config_not_found")throw e}
   if(present)throw Error("A dashboard configuration already exists. It was not overwritten.");
   await this.ensureResource(resource);
   await this._hass.callWS({type:"lovelace/config/save",url_path:path,config});
   await this._hass.callWS({type:"thermal_rhythm/finish_dashboard"});
   await this.cleanupResources(resource);
   window.location.assign("/"+path+"/overview");
  }catch(e){this.error=e.message||String(e);this.render()}finally{this.creating=false}
 }
 renderRhythm(z){
  const unit=temperatureUnit(this._hass),rhythm=E("section",undefined,"card");rhythm.append(E("h2","Daily schedule"),E("p",scheduleNotice(currentScheduleInfo(this._hass,z)),"notice schedule-notice"),explanation("How does the preview work?","The curve shows the base schedule, not the measured temperature or a forecast. Presence, dynamic helpers, device rounding and protection can change the target that is actually recommended."));
  
  if(!this.draft){const b=E("button","Open visual curve editor");b.onclick=()=>this.loadCurve();rhythm.append(b)}
  else{
   const saved=this.original||this.draft,savedList=E("ul",undefined,"saved-points");savedList.append(...schedulePointList(saved,z.mode,unit));
   const anchors=disclosure(this,"schedulePoints",this.original?"Saved schedule points":"Draft schedule points",!this.compactSchedule);
   rhythm.append(anchors);
   anchors.append(E("p",saved.rhythm_enabled?"Usual configured values, before dated alarms and other inputs.":"Smooth daily rhythm is disabled; these are stored anchor values, not an active curve.","muted"),savedList);
   const draftInfo=E("p",draftStatus(this),"schedule-draft-state");draftInfo.setAttribute("role","status");rhythm.append(draftInfo);
   const graphSection=disclosure(this,"scheduleGraph","Show graph and date preview",!this.compactSchedule);
   const editor=disclosure(this,"scheduleEditor","Edit schedule",!this.compactSchedule,()=>{const graph=this.shadowRoot.querySelector(".curve-plot");if(graph)graph.replaceChildren(this.scheduleGraph())});
   const editBody=E("fieldset");editBody.disabled=!!this.saving;editBody.className="schedule-editor-fields";editor.append(editBody);
   const day=E("label","Preview weekday"),ds=E("select");for(const [i,n] of ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"].entries()){const o=E("option",n);o.value=i;o.selected=i===this.weekday;ds.append(o)}ds.onchange=()=>{this.weekday=Number(ds.value);this.previewDateChoice=null;const field=this.shadowRoot.querySelector(".curve-date");if(field)field.value="";this.queueCurvePreview()};day.append(ds);const dateLabel=E("label","Preview a specific date (overrides weekday; clear to use weekday)"),dateField=E("input");dateField.type="date";dateField.className="curve-date";dateField.min="2000-01-01";dateField.max="2100-12-31";dateField.value=this.previewDateChoice||"";dateField.onchange=()=>{this.previewDateChoice=dateField.value||null;if(this.previewDateChoice){const weekday=new Date(this.previewDateChoice+"T12:00:00").getDay();if(Number.isFinite(weekday)){this.weekday=(weekday+6)%7;ds.value=String(this.weekday)}}this.queueCurvePreview()};dateLabel.append(dateField);const graph=E("div",undefined,"curve-plot"),status=E("p",this.saveMessage||this.previewError||(this.previewWarnings||[]).join(" ")||"Changes are saved only when you select Save.","muted curve-preview-status");status.setAttribute("role","status");graph.append(this.scheduleGraph());graphSection.append(E("p",previewDescription(this.previewDate,this.alarmDescription,this.timelineNote,this._hass),"muted curve-alarm-details"));const previewControls=E("div",undefined,"schedule-preview-controls");previewControls.append(day,dateLabel);graphSection.append(previewControls,E("p","Swipe sideways to see the full schedule chart.","muted curve-mobile-hint"),graph,E("p",z.mode==="heating"?"Orange: scheduled heating target.":z.mode==="cooling"?"Blue: scheduled cooling target.":"Solid lines: usual schedule · Dashed lines: alarm-adjusted schedule, when applicable · Orange: heating · Blue: cooling · Shaded: space between targets.","muted"),E("p",this.draft.rhythm_enabled?"Open Edit schedule to adjust points on the graph. Arrow keys also work.":"To edit the curve, enable Smooth daily rhythm in Schedule settings.","muted"));rhythm.append(status,graphSection);editBody.append(E("p","Edit the draft below. Closing this section keeps unsaved changes; only Save schedule applies them.","muted"));const fields=E("div",undefined,"grid");
   for(const [k,label] of Object.entries(labels)){
    if(z.mode==="heating"&&k.startsWith("cool_")||z.mode==="cooling"&&["reference_temperature_c","sleep_temperature_c","eco_temperature_c"].includes(k))continue;
    const isTemp=k.endsWith("_c"),l=E("label",isTemp?`${label} (${unit})`:label),i=E("input");
    i.setAttribute("data-curve-field",k);
    i.type=k==="rhythm_enabled"?"checkbox":k.endsWith("_time")?"time":"number";
    if(i.type==="checkbox")i.checked=this.draft[k];else{i.value=i.type==="time"?String(this.draft[k]).slice(0,5):isTemp?displayTemperature(this.draft[k],unit):this.draft[k];if(i.type==="number"){i.step=isTemp?(unit==="°F"?"any":"0.5"):"1";i.min=isTemp?displayTemperature(5,unit):"0";i.max=isTemp?displayTemperature(40,unit):"360"}}
    i.oninput=()=>{this.draft[k]=i.type==="checkbox"?i.checked:i.type==="number"?(isTemp?internalTemperature(i.value,unit):i.value===""?null:Number(i.value)):i.value;if(k==="rhythm_enabled")this.render();this.queueCurvePreview()};l.append(i);fields.append(l)
   }
   if(!this.draft.rhythm_enabled){const enable=E("button","Use a smooth daily schedule");enable.onclick=()=>{this.draft.rhythm_enabled=true;this.render();this.queueCurvePreview()};editBody.append(enable)}
   const points=E("section");points.append(E("h2","Additional schedule points"),E("p","Add temperatures at other times. A continuous curve changes smoothly between every point, including overnight.","muted"));
   const extras=this.draft.curve_points||[];
   if(extras.length&&!this.draft.continuous_curve){const convert=E("button","Use a continuous curve");convert.onclick=()=>{this.draft.continuous_curve=true;this.render();this.queueCurvePreview()};points.append(E("p","Your saved schedule uses timed transitions. Choose a continuous curve to change smoothly between all points.","muted"),convert)}
   for(const [index,point] of extras.entries()){
    const row=E("div",undefined,"card"),fields=E("div",undefined,"grid");row.append(E("h3",`Schedule point · ${String(point.time).slice(0,5)}`));
    for(const [key,label,type] of [["time","Time","time"],["heat",`Heating ${unit}`,"number"],["cool",`Cooling ${unit}`,"number"],...(!this.draft.continuous_curve?[["transition_minutes","Minutes to reach target by this time","number"]]:[])]){
     if(z.mode==="heating"&&key==="cool"||z.mode==="cooling"&&key==="heat")continue;
     const isTemp=key==="heat"||key==="cool",l=E("label",label),input=E("input");input.type=type;input.setAttribute("data-point-index",index);input.setAttribute("data-point-field",key);input.value=type==="time"?String(point[key]).slice(0,5):isTemp?displayTemperature(point[key],unit):point[key];
     if(type==="number"){input.step=isTemp?(unit==="°F"?"any":"0.5"):"1";input.min=isTemp?displayTemperature(5,unit):"0";input.max=isTemp?displayTemperature(40,unit):"360"}
     input.oninput=()=>{point[key]=type==="number"?(isTemp?internalTemperature(input.value,unit):input.value===""?null:Number(input.value)):input.value;this.queueCurvePreview()};l.append(input);fields.append(l)
    }
    const remove=E("button","Remove point");remove.onclick=()=>{extras.splice(index,1);this.render();this.queueCurvePreview()};row.append(fields,remove);points.append(row)
   }
   const nextTime=nextPointTime(this.draft),addPoint=E("button",this.draft.continuous_curve?"Add schedule point":"Add schedule point (use continuous curve)");addPoint.disabled=extras.length>=12||!nextTime;addPoint.onclick=()=>{this.draft.rhythm_enabled=true;this.draft.continuous_curve=true;extras.push({time:nextTime,heat:this.draft.reference_temperature_c,cool:this.draft.cool_comfort_c,transition_minutes:30});this.draft.curve_points=extras;this.render();this.queueCurvePreview()};points.append(addPoint);if(!this.draft.continuous_curve)points.append(E("p","Adding a point switches this draft to a continuous curve. Save to apply, or cancel to keep your current schedule.","muted"));if(!nextTime)points.append(E("p","Choose a different time for an existing point first.","muted"));editBody.append(points);
   const configured=E("details");configured.append(E("summary","Read the configured schedule points"));
   const list=E("ul",undefined,"configured-points");list.append(...schedulePointList(this.draft,z.mode,unit));configured.append(E("p","These are the usual draft anchor values, before dated alarms and other inputs.","muted"),list);editBody.append(configured);
   const preferences=E("details");
   preferences.append(E("summary","Schedule settings"));if(extras.length&&this.draft.continuous_curve)preferences.append(E("p","Wake and sleep ramp durations do not apply to a continuous curve.","muted"));preferences.append(fields);
   editBody.append(preferences);
   if(z.mode!=="cooling"){
    const weekly=E("details");weekly.append(E("summary","Different temperatures on certain days"),E("p",this.draft.continuous_curve&&this.draft.curve_points?.length?"Optional: set different heating temperatures for selected days. Changes begin at the selected time and blend in over 30 minutes; the reset at midnight also blends gradually.":"Optional: set different heating temperatures for selected days. A rule applies from its start time until midnight.","muted"));
    const rules=this.draft.weekly_adjustments||[];
    for(const [index,rule] of rules.entries()){
     const row=E("div",undefined,"card"),days=E("div",undefined,"actions");
     for(const [i,n] of ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].entries()){
      const l=E("label",n),check=E("input");check.type="checkbox";check.checked=rule.days.includes(i);check.onchange=()=>{rule.days=check.checked?[...new Set([...rule.days,i])]:rule.days.filter(d=>d!==i);this.queueCurvePreview()};l.append(check);days.append(l)
     }
     row.append(days);const g=E("div",undefined,"grid"),clock=E("label","From"),ti=E("input");ti.type="time";ti.value=rule.time.slice(0,5);ti.onchange=()=>{if(ti.value){rule.time=ti.value;this.queueCurvePreview()}};clock.append(ti);g.append(clock);
     for(const k of ["comfort","eco"]){const l=E("label",`${k==="comfort"?"Comfort":"Eco"} ${unit} (optional)`),i=E("input");i.type="number";i.min=displayTemperature(5,unit);i.max=displayTemperature(40,unit);i.step=unit==="°F"?"any":0.5;i.value=displayTemperature(rule[k],unit);i.onchange=()=>{if(i.value==="")delete rule[k];else rule[k]=internalTemperature(i.value,unit);this.queueCurvePreview()};l.append(i);g.append(l)}
     const del=E("button","Remove rule");del.onclick=()=>{rules.splice(index,1);this.render();this.queueCurvePreview()};row.append(g,del);weekly.append(row)
    }
    const add=E("button","Add weekly rule");add.disabled=rules.length>=100;add.onclick=()=>{rules.push({days:[this.weekday],time:"08:00",comfort:this.draft.reference_temperature_c});this.draft.weekly_adjustments=rules;this.render();this.queueCurvePreview()};weekly.append(add);if(rules.length)weekly.open=true;editBody.append(weekly)
   }
   const bar=E("div",undefined,"actions curve-actions");for(const [name,fn] of [["Preview",()=>this.submitCurve()],["Save schedule",()=>this.submitCurve(true)],["Cancel",()=>this.cancelSchedule()]]){const b=E("button",this.saving&&name.startsWith("Save")?"Saving…":name,name.startsWith("Save")?"primary":"");b.onclick=fn;b.disabled=this.saving;bar.append(b)}editBody.append(bar);rhythm.append(editor);
  }return rhythm;
 }

 render(){
  const root=this.shadowRoot;const expanded=new Set(Array.from(root.querySelectorAll("details[open]")).map(d=>d.querySelector("summary")?.textContent));root.replaceChildren();const css=E("style",style);root.append(css);
  const main=E("main");root.append(main);main.append(E("h1","Climate settings"));
  main.append(appearancePicker());
  const help=E("details");help.append(E("summary","Setup help"));main.append(help);
  help.append(explanation("How does Thermal Rhythm work?","Thermal Rhythm follows your selected temperature schedule and can account for presence and pet protection. In monitoring mode it makes recommendations but does not control your appliances. The main switch allows armed zones to make automatic changes; it does not arm a zone or switch off the boiler or air conditioner."));
  help.append(explanation("Why do some settings ask for verification?","These confirmations apply only to the advanced feature beside them, such as backup equipment, direct valve control or a shared boiler. They record that you checked the equipment and its safeguards; they do not perform the check for you. Leave them off when you do not use that feature or cannot verify it. Open All integration settings to configure the feature."));
  if(this.error){const alert=E("p",this.error,this.saveMessage?.startsWith("Schedule was not saved")?"curve-save-error":undefined);alert.setAttribute("role",this.waitingForZones?"status":"alert");main.append(alert)}
  const actions=E("div",undefined,"actions");const refresh=E("button","Refresh");refresh.onclick=()=>{if(this.saving||draftDirty(this)&&!window.confirm("Discard unsaved changes and refresh settings?"))return;clearTimeout(this.previewTimer);this.previewGeneration++;this.draft=null;this.original=null;this.refresh()};actions.append(refresh);
  const config=E("a","All integration settings");config.href="/config/integrations/integration/thermal_rhythm";main.append(config);const dashboard=E("button","Create / update Climate Control dashboard");dashboard.onclick=()=>this.createDashboard();actions.append(dashboard);const maintenance=E("details");maintenance.append(E("summary","Advanced and maintenance"),E("p","Refresh reloads the settings view. Create / update adds missing managed cards; existing custom views are preserved.","muted"),actions);main.append(maintenance);
  const chooser=E("label","Zone");const select=E("select");for(const z of this.zones){const opt=E("option",z.title);opt.value=z.id;opt.selected=z.id===this.selected;select.append(opt)}select.onchange=()=>{if(this.saving||draftDirty(this)&&!window.confirm("Discard unsaved changes and switch zones?")){select.value=this.selected;return}clearTimeout(this.previewTimer);this.previewGeneration++;this.selected=select.value;this.draft=null;this.original=null;this.error="";this.disclosures={};this.render()};chooser.append(select);main.append(chooser);
  const z=this.zones.find(v=>v.id===this.selected);if(!z){main.append(E("p","No loaded zones. Add Thermal Rhythm under Settings → Devices & services."));return}
  const equipment=E("section",undefined,"card compact");equipment.append(E("h2","Equipment in this zone"));
  const deviceName=id=>this._hass.states[id]?.attributes?.friendly_name||id;
  equipment.append(E("p","Primary thermostat or climate device: "+deviceName(z.source)));
  equipment.append(E("p","Change the primary device in this zone's integration settings. To give another boiler its own schedule, add a separate zone.","muted"));
  const addZone=E("a","Open integration settings");addZone.href="/config/integrations/integration/thermal_rhythm";equipment.append(addZone);
  for(const [label,ids] of [["Additional heating",z.additional_heating_entities],["Additional cooling",z.additional_cooling_entities]])if(ids?.length)equipment.append(E("p",label+": "+ids.map(deviceName).join(", ")));
  equipment.append(explanation("How do I add another boiler?","For equipment in a different area with its own schedule, add another Thermal Rhythm zone in Home Assistant integrations. Additional heaters serving this same zone can be selected in Equipment & operating mode when the supported coordinated setup applies. Shared boilers and backup equipment require separate verification; a second zone must not control equipment already owned by another zone."));
  const summary=E("section",undefined,"card");summary.append(E("h2","Overview"));const grid=E("div",undefined,"grid");
  grid.append(metric("Room temperature",z.indoor==null?"Unavailable":z.indoor.toFixed(1)+" °C"),metric("Appliance setpoint",this._hass.states[z.source]?.attributes?.temperature==null?"Unavailable":this._hass.states[z.source].attributes.temperature+" "+z.unit),metric("Recommended target",z.target==null?"Unavailable":z.target+" "+z.unit),metric("Requested operation",readable(z.requested_hvac_mode||z.mode)),metric("Control",z.control_mode==="observe"?"Monitoring only":readable(z.control_mode)+(z.armed?" · Active":" · Not armed")),metric("Equipment health",readable(z.health)),metric("Season",readable(z.season)));
  if(z.target==null&&Number.isFinite(z.adaptive_reference_c))grid.append(metric("Schedule reference (before device limits)",z.adaptive_reference_c+" °C"));
  summary.append(grid);
  if(z.boiler_control){
   const b=z.boiler_control,section=E("details"),unit=temperatureUnit(this._hass);
   section.append(E("summary",boilerSummary(b,this._hass)));
   if(Number.isFinite(b.room_c))section.append(E("p","Filtered room temperature · "+displayTemperature(b.room_c,unit)+" "+unit));
   if(Number.isInteger(b.periods))section.append(E("p","Since setup or reload · "+b.periods+" completed heating periods, "+b.under_5_min+" under 5 minutes. Based on thermostat reports. Burner starts and gas use may differ."));
   section.append(E("p","Your thermostat controls boiler output. To change gentle heating, open Start here — essentials in the integration settings."));
   summary.append(section);
  }
  if(z.heat_only_recovery)summary.append(E("p","Heating-only recovery is active. Cooling is blocked until reliable evidence or the separately authorized emergency recovery path restores control. Physical AC inactivity is not verified."));if(z.reported_cooling_policy)summary.append(E("p","Reported-state IR cooling authorised. Physical activity and delivery are not verified.","muted"));else if(z.reported_cooling_recovery)summary.append(E("p","Emergency recovery restored combined control using reported AC state. Physical cooling activity and delivery are not verified."));if(z.target==null)summary.append(E("p",recommendationExplanation(z.reason,z.input_issues,z.device_limit_reason),"muted"));summary.append(E("p","Reason: "+describe(z.reason)+" · "+describe(z.status),"muted"));if(Number.isFinite(z.heat_start_threshold_c))summary.append(E("p",`Ordinary heating demand starts below ${displayTemperature(z.heat_start_threshold_c,z.unit)} ${z.unit}; other safety and activation conditions still apply.`,"muted"));if(z.native_standby_policy)summary.append(E("p","Thermostat standby: "+describe(z.native_standby_policy),"muted"));if(z.pet_guard)summary.append(E("p","Pet Guard: "+z.protected_min+"–"+z.protected_max+" °C"+(z.pet_guard_cross_season===true?" · May request protection outside season":z.pet_guard_cross_season===false?" · Respects season":""),"muted"));if(z.manual_override?.manual_override_role){const m=z.manual_override;summary.append(E("p","Manual "+m.manual_override_role+" · "+m.manual_override_target_c+" °C · "+m.manual_override_status));if(m.manual_override_until!=null)summary.append(E("p","Expires "+new Date(m.manual_override_until*1000).toLocaleString(),"muted"));const resume=E("button","Resume adaptive temperature");resume.onclick=async()=>{try{await this._hass.callWS({type:"thermal_rhythm/resume_adaptive",entry_id:z.id});await this.refresh()}catch(e){this.error=e.message||String(e);this.render()}};summary.append(resume)}summary.append(E("p","Season control: "+describe(z.season_gate_mode)+" · Automatic management: "+(z.master_enabled?"Enabled":"Paused"),"muted"));main.append(summary,equipment);const incident=E("section",undefined,"card compact");incident.append(E("h2","Alerts"),E("p",z.incident?.severity==="normal"?"No active climate alert":(z.incident?.summary||describe(z.incident?.reason))),explanation("What does this mean?","Alerts report climate or configuration conditions that may need attention. An alert does not necessarily mean your equipment has failed. Open the Health tab for available actions and details."));const test=E("button","Send test to selected notification destinations");test.onclick=async()=>{if(!window.confirm("Send one test to the saved Companion and Telegram destinations for this zone?"))return;test.disabled=true;try{const result=await this._hass.callWS({type:"thermal_rhythm/test_notifications",entry_id:z.id});incident.append(E("p",result.submitted+" submitted, "+result.failed+" failed or uncertain."))}catch(e){incident.append(E("p",e.message||String(e)))}finally{test.disabled=false}};incident.append(test);main.append(incident);
  const schedule=E("details");const overviewLink=E("a","Open the daily schedule on Overview");overviewLink.href="/thermal-rhythm-climate/overview";schedule.append(E("summary","Daily schedule settings"),overviewLink,this.renderRhythm(z));main.append(schedule);
  for(const [title,content] of [["Protection and resilience",{health:z.health,reason:z.health_reason}],["Air circulation",{reason:z.fan_reason,devices:z.fan_status}],["Migration and dependencies",{review:z.migration_review,dependencies:z.dependencies}]]){
   const section=E("section",undefined,"card");section.append(E("h2",title));const help={"Protection and resilience":"Shows the health of the selected equipment and any reason for concern.","Air circulation":"Shows whether the optional circulation feature is available and why it is active or inactive.","Migration and dependencies":"Lists other automations that may also use your climate devices. Review these before enabling automatic control; this list can be incomplete."};section.append(E("p",help[title],"muted"));const details=E("details");details.append(E("summary","Show "+title.toLowerCase()+" details"));for(const [key,value] of Object.entries(content)){if(Array.isArray(value)){details.append(E("p",readable(key)+": "+(value.length?value.map(item=>typeof item==="object"?JSON.stringify(item):readable(item)).join(" · "):"None"),"muted"))}else if(value&&typeof value==="object"){for(const [k,v] of Object.entries(value)){details.append(E("p",readable(k)+": "+(typeof v==="object"?JSON.stringify(v):readable(v)),"muted"))}}else details.append(E("p",readable(key)+": "+readable(value),"muted"))}section.append(details);main.append(section)
  }
  for(const d of root.querySelectorAll("details"))if(expanded.has(d.querySelector("summary")?.textContent))d.open=true;
 }
}
if(!customElements.get("thermal-rhythm-panel"))customElements.define("thermal-rhythm-panel",ThermalRhythmPanel);

class ThermalRhythmScheduleCard extends ThermalRhythmPanel {
 get compactSchedule(){return true}
 connectedCallback(){
  this.connectStyle();
  if(this._hass?.user?.is_admin)this.refresh();
  else if(this._hass)this.render();
  this.timer=setInterval(()=>{if(this._hass?.user?.is_admin&&!this.draft&&!document.hidden)this.refresh()},30000);
 }
 setConfig(config){this.config=config}
 getCardSize(){return 3}
 set hass(value){
  const first=!this._hass;
  this._hass=value;refreshScheduleNotice(this);
  if(first&&this.isConnected){if(value.user?.is_admin)this.refresh();else this.render()}
 }
 render(){
  const root=this.shadowRoot;
  root.replaceChildren(E("style",style+"main{display:block;padding:0;max-width:none}ha-card{overflow:hidden}.card{border:0;padding:clamp(20px,3vw,32px)}.card>h2{font-size:22px;font-weight:600;letter-spacing:-.02em}.card>p{max-width:70ch}.card>label{max-width:240px;margin-top:18px}.curve-plot{margin:20px 0 12px;padding:20px 12px 12px;border:1px solid var(--divider-color);border-radius:16px;background:var(--secondary-background-color,var(--card-background-color))}.curve-plot svg{max-height:360px}.grid{gap:16px;margin-top:16px}.actions{margin-top:24px}.actions button{min-width:120px}@media(max-width:700px){.card{padding:20px}.curve-plot{padding:12px 4px 8px}.actions button{flex:1 1 auto}}"));
  const main=E("main");
  root.append(main);
  if(!this._hass?.user?.is_admin){
   main.append(E("p","An administrator can edit the daily schedule in Climate settings.","muted"));
   return;
  }
  if(this.error){const alert=E("p",this.error,this.saveMessage?.startsWith("Schedule was not saved")?"curve-save-error":undefined);alert.setAttribute("role",this.waitingForZones?"status":"alert");main.append(alert)}
  const zone=this.zones.find(item=>item.id===this.selected);
  if(!zone){if(!this.error)main.append(E("p","Loading schedule…","muted"));return}
  if(this.zones.length>1){
   const label=E("label","Zone"),select=E("select");
   for(const item of this.zones){const option=E("option",item.title);option.value=item.id;option.selected=item.id===zone.id;select.append(option)}
   select.disabled=!!this.saving;select.onchange=()=>{if(this.saving||draftDirty(this)&&!window.confirm("Discard unsaved changes and switch zones?")){select.value=this.selected;return}clearTimeout(this.previewTimer);this.previewGeneration++;this.selected=select.value;this.draft=null;this.original=null;this.previewWarnings=[];this.previewError="";this.saveMessage="";this.disclosures={};this.render();this.loadCurve()};
   label.append(select);main.append(label)
  }
  const card=E("ha-card");card.append(this.renderRhythm(zone));main.append(card);
  if(!this.draft&&!this.loadingCurve&&!this.initialCurveLoaded){
   this.loadingCurve=true;this.initialCurveLoaded=true;
   this.loadCurve().finally(()=>{this.loadingCurve=false})
  }
 }
}
if(!customElements.get("thermal-rhythm-schedule-card"))customElements.define("thermal-rhythm-schedule-card",ThermalRhythmScheduleCard);
const seasonChoices=[["auto","Auto","mdi:autorenew"],["heating","Winter","mdi:snowflake"],["cooling","Summer","mdi:white-balance-sunny"],["year_round","All year","mdi:calendar-sync"],["suspended","Pause","mdi:pause-circle-outline"]];
const glyph=(name)=>{const icon=E("ha-icon");icon.setAttribute("icon",name);icon.setAttribute("aria-hidden","true");return icon};
function householdPreferences(owner,hold,h){
 const saved=hold.household_preferences;if(!saved||!hold.preferences_entry_id)return null;
 const unit=temperatureUnit(h),editable=h.user?.is_admin===true&&typeof h.callWS==="function";
 const card=E("section",undefined,"quick-settings");
 const title=E("h3","Season & protection");card.append(title);
 const entry=hold.preferences_entry_id,signature=JSON.stringify(saved);
 if(owner.preferenceEntry!==entry||!owner.preferenceOriginal){
  owner.preferenceEntry=entry;owner.preferenceOriginal={...saved};owner.preferenceDraft={...saved};owner.preferenceMessage="";owner.preferenceAwaiting=null;
 }
 if(owner.preferenceAwaiting&&signature!==owner.preferenceAwaiting.before)owner.preferenceAwaiting=null;
 if(JSON.stringify(owner.preferenceOriginal)!==signature&&!owner.preferenceSaving&&!owner.preferenceAwaiting){
  if(JSON.stringify(owner.preferenceDraft)===JSON.stringify(owner.preferenceOriginal)){
   owner.preferenceOriginal={...saved};owner.preferenceDraft={...saved};
  }else owner.preferenceMessage="Settings changed elsewhere. Cancel to load the latest settings.";
 }
 const draft=owner.preferenceDraft;
 const dirty=JSON.stringify(draft)!==JSON.stringify(owner.preferenceOriginal);
 const redraw=()=>{owner.signature=null;owner.render()};
 const select=(key,value)=>{draft[key]=value;owner.preferenceMessage="";redraw()};
 const seasonChoice=seasonChoices.find(item=>item[0]===saved.season_strategy);
 const seasonLabel=(seasonChoice?.[1]||readable(saved.season_strategy))+(saved.season_strategy==="auto"?" · "+readable(hold.effective_season||"unknown"):"");
 const seasonPanel=disclosure(owner,"quickSeason","Season · "+seasonLabel);
 seasonPanel.className="disclosure quick-disclosure";
 const seasons=E("div",undefined,"season-segments");seasons.setAttribute("role","group");seasons.setAttribute("aria-label","Seasonal strategy");
 for(const [key,label,icon] of seasonChoices){
  const button=E("button");button.type="button";button.append(glyph(icon),E("span",label));button.setAttribute("aria-label",label+" season");button.setAttribute("aria-pressed",String(draft.season_strategy===key));
  button.disabled=!editable||!!owner.preferenceSaving||!!owner.preferenceAwaiting;button.onclick=()=>{if(!button.disabled)select("season_strategy",key)};seasons.append(button)
 }
 seasonPanel.append(seasons,E("p","Effective season: "+readable(hold.effective_season||"unknown"),"muted"));card.append(seasonPanel);
 const toggle=(key,label,icon)=>{
  const row=E("label",undefined,"quick-toggle"),name=E("span");name.append(glyph(icon),E("span",label));
  const input=E("button",undefined,"material-switch");input.type="button";input.disabled=!editable||!!owner.preferenceSaving||!!owner.preferenceAwaiting;
  input.setAttribute("role","switch");input.setAttribute("aria-checked",String(draft[key]===true));input.setAttribute("aria-label",label);
  input.append(E("span",undefined,"switch-track"));input.onclick=()=>{if(!input.disabled)select(key,!draft[key])};row.append(name,input);return row
 };
 const petPanel=disclosure(owner,"quickPet","Pet Guard · "+(saved.pet_guard?displayTemperature(saved.protected_min_c,unit)+"–"+displayTemperature(saved.protected_max_c,unit)+" "+unit:"Off"));
 petPanel.className="disclosure quick-disclosure";
 petPanel.append(toggle("pet_guard","Pet Guard enabled","mdi:paw"));
 const limits=E("div",undefined,"protection-grid");
 function temp(key,label){
  const field=E("div",undefined,"protection-tile");field.append(E("div",label,"eyebrow"));
  const value=E("strong",displayTemperature(draft[key],unit)+" "+unit,"limit-value");field.append(value);
  if(editable){const controls=E("div",undefined,"target-buttons");for(const [labelText,sign] of [["−",-1],["+",1]]){
   const b=E("button",labelText);b.type="button";b.setAttribute("aria-label",(sign<0?"Decrease ":"Increase ")+label.toLowerCase());
   const next=Math.max(5,Math.min(40,Number((draft[key]+sign*(unit==="°F"?5/9:.5)).toFixed(4))));
   b.disabled=!!owner.preferenceSaving||!!owner.preferenceAwaiting||next===draft[key]||key==="protected_min_c"&&next>=draft.protected_max_c||key==="protected_max_c"&&next<=draft.protected_min_c;
   b.onclick=()=>{if(!b.disabled)select(key,next)};controls.append(b)
  }field.append(controls)}
  return field
 }
 limits.append(temp("protected_min_c","Minimum"),temp("protected_max_c","Maximum"));petPanel.append(limits);
 const indoor=hold.independent_temperature_c,monitor=hold.monitor_status;
 const state=!saved.pet_guard?"Protection off":monitor==="normal"?"Within configured range":monitor==="too_cold"||monitor==="too_hot"?"Protection limit breached":"Room reading unavailable";
 petPanel.append(E("p",state+" · "+displayTemperature(saved.protected_min_c,unit)+"–"+displayTemperature(saved.protected_max_c,unit)+" "+unit,"muted"));
 if(typeof indoor==="number"&&Number.isFinite(indoor)&&saved.protected_max_c>saved.protected_min_c){
  const graph=E("div",undefined,"protection-track");graph.setAttribute("role","img");graph.setAttribute("aria-label","Current room temperature "+displayTemperature(indoor,unit)+" "+unit+" relative to saved protection range");
  const marker=E("span");marker.style.left=Math.max(0,Math.min(100,(indoor-saved.protected_min_c)/(saved.protected_max_c-saved.protected_min_c)*100))+"%";graph.append(marker);petPanel.append(graph)
 }
 petPanel.append(toggle("pet_guard_cross_season","Protection in all seasons","mdi:calendar-check"));card.append(petPanel,toggle("rhythm_enabled","Adaptive daily schedule","mdi:clock-outline"));
 const advanced=disclosure(owner,"quickProtection","More protection settings");
 advanced.append(E("p",hold.frost_always_enabled?"Always-on room frost protection enabled":"Always-on room frost protection is not enabled","muted"),temp("frost_temperature_c","Room frost threshold"));
 const link=E("a","All climate settings");link.href="/thermal-rhythm-climate/configuration";advanced.append(link);card.append(advanced);
 if(editable&&(dirty||owner.preferenceSaving||owner.preferenceAwaiting)){
  const actions=E("div",undefined,"actions"),apply=E("button",owner.preferenceSaving?"Saving…":"Apply changes","primary"),cancel=E("button","Cancel");
  apply.type=cancel.type="button";apply.disabled=!dirty||!!owner.preferenceSaving||!!owner.preferenceAwaiting||JSON.stringify(owner.preferenceOriginal)!==signature;cancel.disabled=!!owner.preferenceSaving||!!owner.preferenceAwaiting||!dirty;
  cancel.onclick=()=>{owner.preferenceOriginal={...saved};owner.preferenceDraft={...saved};owner.preferenceMessage="";redraw()};
  apply.onclick=async()=>{if(owner.preferenceSaving||owner.preferenceAwaiting||!dirty||JSON.stringify(owner.preferenceOriginal)!==signature)return;
   owner.preferenceSaving=true;redraw();
   try{const patch=Object.fromEntries(Object.entries(draft).filter(([k,v])=>v!==owner.preferenceOriginal[k]));
    const result=await owner._hass.callWS({type:"thermal_rhythm/save_preferences",entry_id:entry,original:owner.preferenceOriginal,patch});
    owner.preferenceAwaiting={before:signature};
    owner.preferenceOriginal={...result.settings};owner.preferenceDraft={...result.settings};owner.preferenceMessage="Preferences saved. Equipment requests remain subject to safety checks.";
   }catch(err){owner.preferenceMessage=err.message||"Preferences could not be saved."}finally{owner.preferenceSaving=false;redraw()}
  };actions.append(apply,cancel);card.append(actions)
 }else if(!editable)card.append(E("p","An administrator can change these preferences.","muted"));
 if(owner.preferenceMessage){const message=E("p",owner.preferenceMessage,"muted");message.setAttribute("role","status");card.append(message)}
 return card
}
class ThermalRhythmHouseholdCard extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"});this.pendingControls=new Set()}
 setConfig(config){this.config=config;this.signature=null;this.render()}
 set hass(value){this._hass=value;this.render()}
 getCardSize(){return 4}
 render(){
  if(!this.config||!this._hass)return;
  const c=this.config,h=this._hass,root=this.shadowRoot;
  const info=h.states[c.status]?.attributes||{};
  const zoneControl=info.zone_control_entity||c.zone_control;
  const heatControl=info.target_controls?.heat||c.heat_control,coolControl=info.target_controls?.cool||c.cool_control,resume=info.resume_entity;
  const signature=JSON.stringify([c.name,h.user?.is_admin,[...this.pendingControls],... [c.master,c.indoor,c.status,c.heat,c.cool,heatControl,coolControl,resume,c.source,zoneControl,...(c.cool_sources||[])].map(id=>id&&h.states[id])]);
  if(signature===this.signature)return;this.signature=signature;
  root.replaceChildren(E("style",style+
   "ha-card{display:block;overflow:hidden}.climate{padding:clamp(20px,3vw,28px)}.climate h2{font-size:20px;margin-top:4px}.eyebrow{color:var(--secondary-text-color);font-size:13px;font-weight:500}.temperature{font-size:clamp(42px,7vw,56px);font-weight:500;font-variant-numeric:tabular-nums;line-height:1;letter-spacing:-.03em;margin:8px 0 10px}.status{display:inline-block;color:var(--primary-text-color);background:var(--secondary-background-color,var(--card-background-color));border:1px solid var(--divider-color);border-radius:999px;font-size:13px;line-height:1.3;padding:6px 12px;margin:0 0 6px}.climate>p.muted{margin:8px 0;font-variant-numeric:tabular-nums}.targets{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:10px;margin-top:12px}.target{background:var(--secondary-background-color,var(--card-background-color));border:1px solid var(--divider-color);border-radius:14px;padding:12px}.value{font-size:clamp(38px,6vw,52px);line-height:1.1;font-weight:500;font-variant-numeric:tabular-nums;margin:8px 0 0}.target-buttons{display:flex;gap:8px;margin-top:12px}.target-buttons button{flex:1;min-width:44px;min-height:48px;font-size:26px}.climate .room-reading{font-size:18px;font-weight:500;margin:8px 0}.climate .targets{margin:8px 0 16px}.target-hero{padding:18px;text-align:center}.target-hero .target-buttons{justify-content:center}.target-hero .target-buttons button{max-width:96px}.note{font-size:13px;color:var(--secondary-text-color);line-height:1.5;margin:18px 0 0}.quick-settings{border-top:1px solid var(--divider-color);margin-top:20px;padding-top:16px}.quick-settings h3{font-size:18px;font-weight:600;margin:0 0 16px}.season-segments{display:grid;grid-template-columns:repeat(auto-fit,minmax(65px,1fr));gap:4px;margin-top:8px}.season-segments button{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;min-height:64px;padding:8px 4px;font-size:12px;border-radius:16px}.season-segments button[aria-pressed=true]{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:transparent}.quick-toggle{flex-direction:row;align-items:center;justify-content:space-between;gap:8px;min-height:48px}.quick-toggle>span{display:flex;align-items:center;gap:10px}.quick-toggle ha-icon{color:var(--secondary-text-color)}.quick-toggle input{width:24px;min-height:24px;accent-color:var(--primary-color)}.protection-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.protection-tile{padding:12px;border:1px solid var(--divider-color);border-radius:16px;background:var(--secondary-background-color,var(--card-background-color));min-width:0}.limit-value{display:block;font-size:24px;font-weight:500;line-height:1.3;margin:6px 0;font-variant-numeric:tabular-nums}.protection-track{height:8px;background:var(--divider-color);border-radius:8px;position:relative;margin:12px 8px}.protection-track span{position:absolute;width:3px;height:18px;top:-5px;background:var(--primary-color);border-radius:2px}.quick-settings button{min-height:48px}.quick-settings .target-buttons button{font-size:22px;min-width:0}.quick-settings .actions{margin-bottom:0}.auto-toggle{display:flex;align-items:center;gap:8px;min-height:48px;width:100%;margin-top:8px}.auto-toggle ha-icon{color:var(--primary-color);--mdc-icon-size:28px}.climate{padding:16px}.climate-heading{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px}.climate-heading h2{flex:1;margin:0;font-size:19px}.climate-heading>ha-icon{color:var(--primary-color)}.climate-heading .eyebrow{font-size:12px}.climate .targets{margin:8px 0}.target-hero{border:0;padding:12px 0;background:none}.horizontal-target{display:grid;grid-template-columns:48px minmax(0,1fr) 48px;align-items:center;gap:8px}.target-readout{text-align:center;min-width:0}.value{font-size:clamp(28px,6vw,46px);margin:4px 0;white-space:nowrap}.round-adjust{width:48px;height:48px;border-radius:50%;padding:0;font-size:26px;background:var(--secondary-background-color,var(--card-background-color))}.room-line{display:flex;align-items:center;justify-content:center;gap:8px}.climate .room-reading{font-size:16px;margin:2px 0}.climate .status{display:block;width:fit-content;margin:8px auto;border:0;background:none;text-align:center;padding:4px 0}.quick-settings{margin-top:12px;padding-top:4px}.quick-settings h3{display:none}.quick-disclosure{margin:0;padding:0;border-top:0;border-bottom:1px solid var(--divider-color)}.quick-disclosure summary{font-weight:500;min-height:48px;padding:12px 0}.quick-disclosure[open]{padding-bottom:10px}.quick-settings .protection-tile{padding:8px;border:0}.material-switch{display:inline-flex;align-items:center;justify-content:center;min-width:52px;width:52px;min-height:48px;padding:0;border:0;background:none;flex:none}.switch-track{display:block;position:relative;width:44px;height:26px;border-radius:20px;border:2px solid var(--secondary-text-color);box-sizing:border-box;background:var(--secondary-background-color,var(--card-background-color))}.switch-track::after{content:'';position:absolute;left:4px;top:4px;width:14px;height:14px;border-radius:50%;background:var(--secondary-text-color)}.material-switch[aria-checked=true] .switch-track{background:var(--primary-color);border-color:var(--primary-color)}.material-switch[aria-checked=true] .switch-track::after{left:20px;top:2px;width:18px;height:18px;background:var(--text-primary-color,#fff)}.health-line{display:flex;align-items:center;gap:8px;margin:8px 0;font-size:14px;min-height:32px}.health-line a{text-decoration:none;overflow-wrap:anywhere}.next-line{text-align:center;margin:4px 0!important}.climate-details{margin-top:8px}.climate-details>summary{font-size:14px;font-weight:500}.climate .target-hero .target-buttons{margin:0}@media(max-width:340px){.horizontal-target{grid-template-columns:48px minmax(0,1fr) 48px;gap:4px}.value{font-size:26px}}"));
  const card=E("ha-card"),wrap=E("section",undefined,"climate"),details=disclosure(this,"climateDetails","More about the mode and equipment");details.className="disclosure climate-details";
  const heading=E("div",undefined,"climate-heading");heading.append(glyph("mdi:home-thermometer"),E("h2",c.name||"Home"));wrap.append(heading);
  const format=id=>{const state=id&&h.states[id];if(!state||["unknown","unavailable"].includes(state.state))return "—";return state.state+(state.attributes.unit_of_measurement?" "+state.attributes.unit_of_measurement:"")};
  const status=h.states[c.status],hold=status&&!["unknown","unavailable"].includes(status.state)?status.attributes||{}:{};
  const temperatureInfo=hold.monitor_status!=null?hold:(h.states[c.heat||c.cool]?.attributes||{});
  const fallbackTemperature=Number(temperatureInfo.independent_temperature_c);
  const fallback=temperatureInfo.using_fallback_temperature===true&&temperatureInfo.independent_temperature_c!=null&&Number.isFinite(fallbackTemperature);
  const monitorUnavailable=["sensor_unavailable","sensor_stale","invalid_monitor_limits"].includes(temperatureInfo.monitor_status);
  const validated=temperatureInfo.independent_temperature_c!=null&&Number.isFinite(fallbackTemperature);
  const indoorDisplay=monitorUnavailable?"—":validated?`${displayTemperature(fallbackTemperature,temperatureUnit(h))} ${temperatureUnit(h)}`:format(c.indoor);
  const startup=startupSummary(hold);
  const badge=boilerBadge(hold,h,startup);if(badge)wrap.append(badge);
  const targets=E("div",undefined,"targets");
  const room=E("div",undefined,"room-line");room.append(E("span","Room temperature","eyebrow"),E("span",indoorDisplay,"room-reading"));wrap.append(room,targets);
  const activeRoles=hold.comfort_roles;
  const target=Array.isArray(activeRoles)&&activeRoles.length===1&&["heat","cool"].includes(activeRoles[0])?hold[activeRoles[0]==="heat"?"comfort_heat_target":"comfort_cool_target"]:null;
  if(!startup&&!monitorUnavailable&&validated&&typeof target==="number"&&Number.isFinite(target)&&["°C","°F"].includes(hold.comfort_unit)){
   const delta=fallbackTemperature-internalTemperature(target,hold.comfort_unit);
   const gauge=E("div",undefined,"deviation"),marker=E("span");
   marker.style.left=(50+Math.max(-49,Math.min(49,delta*16)))+"%";
   gauge.setAttribute("aria-hidden","true");gauge.append(marker);
   const difference=Math.abs(delta)*(hold.comfort_unit==="°F"?1.8:1);
   const caption=difference<.05?"At target":difference.toFixed(1)+" "+hold.comfort_unit+(delta<0?" below":" above")+" target";
   room.append(gauge,E("small",caption,"delta-caption muted"));
  }
  if(hold.room_sensor_name)details.append(E("p","Room sensor: "+hold.room_sensor_name,"muted"));
  const redundantBackupStatus=hold.control_mode==="emergency_only"&&(status?.state==="Emergency backup not armed"&&hold.backup_permission_state==="disabled"||status?.state==="Emergency backup armed"&&hold.backup_permission_state==="permitted");
  if(startup){
   const progress=E("section",undefined,"notice");progress.setAttribute("role","status");
   progress.append(E("strong","Automatic climate control is starting"),E("p",startup),
    E("p","Automatic protection is unavailable until checks pass."+(hold.backup_permission_state==="disabled"?" Backup heating is not armed.":"")));
   const health=E("a","View startup checks");health.href="/thermal-rhythm-climate/health";progress.append(health);wrap.append(progress);
  }
  const desired={heat:"Heating",cool:"Cooling",idle:"No heating or cooling"}[hold.requested_hvac_mode];
  const showRequest=desired&&!startup&&hold.control_mode==="standalone"&&hold.dispatch_permission===true&&hold.automatic_control===true;
  if(!redundantBackupStatus)(startup||showRequest&&status.state===desired?details:wrap).append(E("p",status&&!["unknown","unavailable"].includes(status.state)?status.state:"Climate status unavailable","status"));
  const modes={observe:["Monitoring only","Thermal Rhythm makes recommendations and sends no equipment commands."],emergency_only:["Emergency backup only","Thermal Rhythm monitors for backup conditions; it does not run the normal heating schedule."],standalone:["Direct control",hold.dispatch_permission===false&&hold.automatic_control?"Zone authorised; equipment requests are currently blocked.":hold.dispatch_permission===true&&hold.automatic_control?"Zone authorised for automatic requests; equipment activity is separate.":hold.automatic_control?"Automatic equipment control is active.":"Automatic equipment control is not active."],compatibility:["Existing controller","Equipment is assigned to an existing controller; check its availability."]};
  const selectedMode=modes[hold.control_mode];
  (hold.household_preferences&&hold.control_mode==="standalone"?details:wrap).append(E("p",selectedMode?"Mode: "+selectedMode[0]:"Mode: unavailable","mode"));
  if(selectedMode)details.append(E("p",selectedMode[1],"muted"));if(hold.control_mode)(hold.household_preferences&&hold.control_mode==="standalone"?details:wrap).append(E("p",controllerDescription(hold)));const backup=backupDescription(hold);if(backup){const box=E("section",undefined,"notice");const short={disabled:"The backup will not start automatically. Disabling permission does not stop a running heater.",blocked:"Automatic backup requests are blocked. Check Health.",permitted:"Safety checks and the configured trigger still apply; heating is not confirmed."}[hold.backup_permission_state]||"Do not rely on automatic backup until checked.";const pending=hold.control_mode==="standalone"&&hold.auto_requested===true&&hold.backup_permission_state==="disabled";
   box.append(E("strong",pending?"Backup heating is not armed":backup[0]),E("p",pending?"Auto is enabled, but backup heating cannot start automatically.":short));
   ((startup&&pending)||hold.household_preferences&&hold.backup_permission_state==="permitted"?details:wrap).append(box);
   if(!pending)details.append(E("p",backup[1],"muted"))}
  if(hold.control_explanation&&hold.control_mode!=="observe")(startup||hold.control_mode==="emergency_only"&&hold.backup_permission_state==="disabled"||hold.household_preferences&&hold.automatic_control&&hold.dispatch_permission?details:wrap).append(E("p",hold.control_explanation,"muted"));
  const continuity=continuityNotice(hold);
  if(continuity){const warning=E("section",undefined,"notice");warning.setAttribute("role","status");warning.append(E("strong","Check native temperature protection"),E("p",continuity));const link=E("a","Open Equipment");link.href="/thermal-rhythm-climate/equipment";warning.append(link);wrap.append(warning)}
  if(hold.control_mode==="standalone"||hold.control_mode==="emergency_only"||hold.control_mode==="compatibility"){
   const zone=zoneControl&&h.states[zoneControl],permission=E("section",undefined,"target");
   const permissionText=hold.persistent_auto===true&&zone?.state==="on"?(hold.automatic_control&&hold.dispatch_permission?"Auto · Active":hold.restart_resume_status?.startsWith("waiting_for_")?"Auto · Waiting":"Auto · Review required"):zone?.state==="on"?"Armed":zone?.state==="off"?(hold.persistent_auto?"Off":"Not armed"):"Permission unavailable";
   (hold.household_preferences?details:permission).append(E("strong","Zone automatic control"),E("p",permissionText));
   if(!hold.automatic_control&&hold.last_arm_failure&&!status?.state?.includes(hold.last_arm_failure))(startup?details:permission).append(E("p","Last rearm attempt: "+hold.last_arm_failure,"muted"));
   if(typeof zoneControl==="string"&&zoneControl.startsWith("switch.")&&availableState(zone)){
    const button=E("button","Open zone control");button.type="button";button.onclick=()=>{
     const live=this._hass,latest=live.states[c.status]?.attributes?.zone_control_entity||c.zone_control;
     if(latest!==zoneControl||!availableState(live.states[zoneControl]))return;
     this.dispatchEvent(new CustomEvent("hass-more-info",{detail:{entityId:zoneControl},bubbles:true,composed:true}));
    };(hold.household_preferences?details:permission).append(button);
    if(hold.household_preferences){
     const toggle=E("button",undefined,"auto-toggle");toggle.append(glyph(zone.state==="on"?"mdi:toggle-switch":"mdi:toggle-switch-off-outline"),E("span",zone.state==="on"?"Auto on · Turn off":"Auto off · Enable"));toggle.type="button";toggle.disabled=this.pendingControls.size>0;
     toggle.setAttribute("aria-pressed",String(zone.state==="on"));toggle.onclick=async()=>{
      const live=this._hass,latest=live.states[c.status]?.attributes?.zone_control_entity||c.zone_control,current=live.states[zoneControl];
      if(this.pendingControls.size||latest!==zoneControl||!availableState(current))return;
      this.pendingControls.add(zoneControl);this.signature=null;this.render();
      try{await live.callService("switch",current.state==="on"?"turn_off":"turn_on",{entity_id:zoneControl});this.adjustmentMessage="Automatic control preference submitted."}catch(err){this.adjustmentMessage=err.message||"Automatic control could not be changed."}finally{this.pendingControls.delete(zoneControl);this.signature=null;this.render()}
     };toggle.className="material-switch header-switch";toggle.replaceChildren(E("span",undefined,"switch-track"));toggle.setAttribute("role","switch");toggle.setAttribute("aria-label","Automatic climate control");toggle.setAttribute("aria-checked",String(zone.state==="on"));heading.append(E("span",startup&&zone.state==="on"?"Auto on":permissionText,"eyebrow"),toggle)
    }
   }else{const link=E("a","Review integration entities");link.href="/config/integrations";permission.append(link)}
   if(permission.children.length)wrap.append(permission)
  }
  if(showRequest){
   wrap.append(E("div","System request · "+desired,"demand"));
  }
  if(desired)details.append(E("p","Thermal Rhythm request: "+desired+" (not confirmed equipment activity).","muted"));
  const localStamp=value=>new Date(Number(value)*1000).toLocaleString(undefined,h.config?.time_zone?{timeZone:h.config.time_zone}:undefined);
  if(hold.next_schedule_point!=null&&Number.isFinite(Number(hold.next_schedule_point))&&hold.control_mode!=="observe"&&hold.control_mode!=="emergency_only"){
   const unit=temperatureUnit(h),next=hold.next_schedule_targets_c||{},roles=hold.comfort_roles;
   const values=[["heat","Heating"],["cool","Cooling"]].filter(([role])=>(!Array.isArray(roles)||!roles.length||roles.includes(role))&&next[role]!=null&&Number.isFinite(Number(next[role]))).map(([role,label])=>label+" "+displayTemperature(Number(next[role]),unit)+" "+unit);
   const nextText="Next configured schedule point: "+localStamp(hold.next_schedule_point)+(values.length?" · "+values.join(" / "):"")+". Equipment timing depends on demand and safety checks.";
   details.append(E("p",nextText,"muted"));
   if(hold.household_preferences){const time=new Date(Number(hold.next_schedule_point)*1000).toLocaleTimeString(undefined,{hour:"2-digit",minute:"2-digit",...(h.config?.time_zone?{timeZone:h.config.time_zone}:{})});wrap.append(E("p","Next · "+time+(values.length?" · "+values.join(" / "):""),"next-line muted"))}
  }
  const master=c.master&&h.states[c.master];
  if(c.master){const permission=master?.state==="on"?"Automatic control permitted globally — not proof of an armed zone":master?.state==="off"?"Automatic control paused":"Automatic control permission unknown";(master?.state==="on"?details:wrap).append(E("p",permission,"muted"))}
  if(fallback)wrap.append(E("p","Using the backup room temperature sensor because the primary sensor is unavailable or stale.","muted"));
  else if(monitorUnavailable)wrap.append(E("p","Room temperature is unavailable or too old to use.","muted"));
  if(hold.backup_wait_seconds!=null&&Number.isFinite(Number(hold.backup_wait_seconds)))wrap.append(E("p","Backup delay: about "+Math.ceil(Number(hold.backup_wait_seconds)/60)+" min remaining.","muted"));
  if(temperatureInfo.pet_guard===true){
   const low=Number(temperatureInfo.protected_min_c),high=Number(temperatureInfo.protected_max_c),unit=temperatureUnit(h);
   const range=temperatureInfo.protected_min_c!=null&&temperatureInfo.protected_max_c!=null&&Number.isFinite(low)&&Number.isFinite(high)?` · ${displayTemperature(low,unit)}–${displayTemperature(high,unit)} ${unit}`:"";
   const protection=monitorUnavailable?"Room sensor unavailable":temperatureInfo.monitor_status==="too_cold"||temperatureInfo.monitor_status==="too_hot"?"Threshold breached":temperatureInfo.monitor_status==="normal"?"Within configured limits":"Status unknown";
   const season=temperatureInfo.pet_guard_cross_season===true?" · May request protection outside season":temperatureInfo.pet_guard_cross_season===false?" · Respects season":"";
   const protectionPermission=hold.control_mode==="standalone"&&hold.dispatch_permission!==true?" · Monitoring only; automatic protection not authorised":"";
   (startup||hold.household_preferences&&!monitorUnavailable&&protection!=="Threshold breached"&&!protectionPermission?details:wrap).append(E("p","Pet Guard · "+protection+protectionPermission+(monitorUnavailable||protection==="Threshold breached"?" — check Health":""),"muted"));details.append(E("p","Pet Guard enabled"+range+" · "+protection+season+". Protection requests depend on equipment availability and permission.","muted"))
  }
  if(hold.heat_only_recovery)(hold.effective_season==="winter"&&hold.automatic_control&&hold.dispatch_permission?details:wrap).append(E("p","Heating-only recovery · cooling restricted.","muted"));
  if(hold.reported_cooling_policy)details.append(E("p","Reported-state cooling authorised · physical AC activity unverified.","muted"));else if(hold.reported_cooling_recovery)wrap.append(E("p","Emergency recovery · AC activity unverified.","notice"));
  if(!hold.automatic_control&&hold.restart_explanation&&hold.control_mode==="standalone")details.append(E("p","Restart recovery: "+hold.restart_explanation,"muted"));
  if(hold.activity_evidence==="reported_unverified")details.append(E("p","Equipment coordination uses reported states. IR state is assumed and cannot confirm the appliance's actual operation.","muted"));
  if(hold.incident&&!["normal","unknown","unavailable"].includes(hold.incident)){
   const alert=E("section",undefined,"notice incident");alert.setAttribute("role","status");
   alert.append(E("strong",readable(hold.incident)+" · "+(hold.incident_summary||describe(hold.incident_reason))),
    E("p",hold.incident_acknowledged?"Acknowledged; the condition may still be active.":"Active alert. Open Health for details and actions.","muted"));
   alert.append(E("p","Next step: "+incidentNextStep(hold.incident_reason)));if(hold.incident_opened)alert.append(E("p","Since "+localStamp(hold.incident_opened),"muted"));
   if(hold.notification_summary)alert.append(E("p",hold.notification_summary,"muted"));
   else if(hold.notification_status==="submitted_unconfirmed")alert.append(E("p","Last notification submission recorded; receipt is not confirmed.","muted"));
   else if(hold.notification_status==="attention")alert.append(E("p","Notification delivery failed or is uncertain. Check Health.","muted"));
   else if(hold.notification_status==="storage_unavailable")alert.append(E("p","Notification storage is unavailable; remote alerts may be paused.","muted"));
   const link=E("a","Open Health");link.href="/thermal-rhythm-climate/health";alert.append(link);
   if(hold.household_preferences){const compact=E("div",undefined,"health-line");const healthLink=E("a",hold.incident_clearing?"Condition cleared · confirming recovery":readable(hold.incident)+" · "+(hold.incident_summary||describe(hold.incident_reason)));healthLink.href="/thermal-rhythm-climate/health";compact.append(glyph(hold.incident_clearing?"mdi:shield-check-outline":"mdi:alert-circle-outline"),healthLink);wrap.append(compact);details.append(alert)}else wrap.append(alert)
  }
  if(hold.temporary_role&&hold.temporary_target_c!=null){
   const role=hold.temporary_role==="heat"?"Heating":hold.temporary_role==="cool"?"Cooling":"Temperature";
   const target=Number(hold.temporary_target_c),unit=temperatureUnit(h);
   const targetText=hold.temporary_target_c!=null&&Number.isFinite(target)?` · ${displayTemperature(target,unit)} ${unit}`:"";
   const returning=hold.hold_status==="returning"||status.state==="Returning to schedule";
   const inactive=hold.hold_status==="disarmed_hold"||hold.hold_status==="restored_disarmed"||hold.dispatch_permission===false;
   const paused=hold.hold_status==="paused";
   const expiry=returning?" · Returning to schedule"+(hold.hold_return_until!=null&&Number.isFinite(Number(hold.hold_return_until))?" by "+localStamp(hold.hold_return_until):""):hold.hold_until!=null&&Number.isFinite(Number(hold.hold_until))?" · Until "+localStamp(hold.hold_until):" · No expiry set";
   const stateText=inactive?" · Saved, not active":paused?" · Paused":"";
   wrap.append(E("p",role+" adjustment"+targetText+expiry+stateText+". Use Resume schedule in climate controls to clear the hold; it does not arm equipment.","muted"));
   if(resume&&availableState(h.states[resume])){
    const button=E("button","Resume schedule");button.type="button";button.disabled=this.pendingControls.size>0;
    button.onclick=async()=>{if(this.pendingControls.size||!availableState(this._hass.states[resume]))return;this.pendingControls.add(resume);this.signature=null;this.render();try{await this._hass.callService("button","press",{entity_id:resume});this.adjustmentMessage="Schedule resume requested."}catch(err){this.adjustmentMessage=err.message||"Could not resume schedule."}finally{this.pendingControls.delete(resume);this.signature=null;this.render()}};
    wrap.append(button);
   }
  }
  if([c.source,...(c.cool_sources||[])].some(id=>h.states[id]?.attributes?.assumed_state)){(hold.household_preferences?details:wrap).append(E("p","Air conditioner: state assumed.","muted"));details.append(E("p","Changes made with the air conditioner's own remote may not be visible here.","muted"))}
  const appliance=c.source&&h.states[c.source];
  if(appliance&&!['unknown','unavailable'].includes(appliance.state)&&appliance.attributes?.temperature!=null)details.append(E("p",(appliance.attributes.friendly_name||"Heating equipment")+" setpoint: "+appliance.attributes.temperature+" "+(appliance.attributes.temperature_unit||temperatureUnit(h))+(appliance.attributes.assumed_state?" (assumed)":" (reported)"),"muted"));
  for(const id of c.cool_sources||[]){const device=h.states[id];if(device&&!['unknown','unavailable'].includes(device.state)&&device.attributes?.temperature!=null)details.append(E("p",(device.attributes.friendly_name||"Cooling equipment")+" setpoint: "+device.attributes.temperature+" "+(device.attributes.temperature_unit||temperatureUnit(h))+(device.attributes.assumed_state?" (assumed)":" (reported)"),"muted"))}
  const roleSet=Array.isArray(hold.comfort_roles)?hold.comfort_roles:null;
  const missingRecommendations=[["heat",c.heat],["cool",c.cool]].filter(([role,id])=>id&&(!roleSet||roleSet.includes(role)||roleSet.length===0&&hold.recommendation_reason!=="away")&&hold[role==="heat"?"comfort_heat_target":"comfort_cool_target"]==null&&(!h.states[id]||["unknown","unavailable"].includes(h.states[id].state))).map(([,id])=>id);
  if(missingRecommendations.length){const warning=E("section",undefined,"notice");warning.append(E("strong","Temperature recommendation"+(missingRecommendations.length>1?"s":"")+" unavailable"),E("p",presenceQualification(hold)||recommendationExplanation(hold.recommendation_reason,hold.recommendation_input_issues,hold.device_limit_reason)),E("p","This does not establish that your existing heating controller or backup equipment has failed.","muted"));const link=E("a","Review climate inputs");link.href="/thermal-rhythm-climate/configuration";warning.append(link);(startup?details:wrap).append(warning)}
  const emergency=hold.control_mode==="emergency_only"||status?.state?.startsWith("Emergency backup");
  const emergencyNote=hold.backup_trigger==="boiler_unavailable"?"The fixed backup can be requested when the boiler is unavailable for the configured delay and the room is below the backup threshold. A reported state does not confirm actual heating.":"Emergency backup can attempt to start the selected heater when the room remains too cold. The normal heating schedule remains under the existing controller. An infrared command does not confirm actual heating.";
  const note=E("p",emergency?emergencyNote:"Temperature adjustments are available when the zone is armed and temporary control is configured. Monitoring does not control appliances.","note");note.setAttribute("role","status");
  const roles=Array.isArray(hold.comfort_roles)?hold.comfort_roles:null;
  for(const [role,label,sensor,control] of [["heat","Heating target",c.heat,heatControl],["cool","Cooling target",c.cool,coolControl]]){
   if(!sensor&&!control)continue;
   if(roles&&!roles.includes(role)){details.append(E("p",label+" · inactive season","muted"));continue}
   const box=E("div",undefined,"target target-hero"),current=control&&h.states[control];
   const valid=availableState(current)&&availableState(status)&&hold.control_mode==="standalone"&&hold.dispatch_permission===true&&(!roles||roles.includes(role));
   const comfort=hold[role==="heat"?"comfort_heat_target":"comfort_cool_target"];
   const hasComfort=Object.keys(hold).includes(role==="heat"?"comfort_heat_target":"comfort_cool_target");
   const displayed=hasComfort?(comfort!=null&&Number.isFinite(Number(comfort))?Number(comfort).toFixed(1)+" "+(hold.comfort_unit||temperatureUnit(h)):"—"):hold.native_standby_policy?"—":format(valid?control:sensor);
   const roleContext=hold.temporary_role===role&&["holding","returning"].includes(hold.hold_status)&&hold.dispatch_permission===true?"temporary":hold.target_context;
   const contextLabel={away:"Away",eco:"Eco",protection:"Protection",frost:"Frost",setback:"Setback",temporary:"Temporary"}[roleContext];
   const targetLabel=contextLabel?(roles?.length===1?contextLabel+" target":contextLabel+" · "+label):(roles?.length===1?(hold.dispatch_permission===true?"Current comfort target":"Comfort recommendation"):label);
   const readout=E("div",undefined,"target-readout");readout.append(E("div",targetLabel,"eyebrow"),E("div",displayed,"value"));box.append(readout);
   
   if(control){const buttons=[];for(const [text,sign] of [["−",-1],["+",1]]){
    const button=E("button",text);button.type="button";button.setAttribute("aria-label",(sign<0?"Decrease ":"Increase ")+label.toLowerCase().replace(" target","")+" target");
    button.disabled=!valid||this.pendingControls.size>0;button.onclick=async()=>{
     if(!valid||this.pendingControls.size>0)return;
     const live=this._hass,state=live.states[control],value=Number(state?.state),step=Number(state?.attributes?.step),min=Number(state?.attributes?.min),max=Number(state?.attributes?.max);
     const liveStatus=live.states[c.status];if(!availableState(liveStatus)||liveStatus.attributes?.dispatch_permission!==true||liveStatus.attributes?.control_mode!=="standalone"||c.master&&live.states[c.master]?.state!=="on")return;
     if(!state||["unknown","unavailable"].includes(state.state)||!Number.isFinite(value)||!Number.isFinite(step)||step<=0||!Number.isFinite(min)||!Number.isFinite(max))return;
     const liveRole=liveStatus.attributes?.comfort_roles;if(Array.isArray(liveRole)&&!liveRole.includes(role))return;
     const next=Math.min(max,Math.max(min,Number((value+sign*step).toFixed(6))));if(next===value)return;
     this.pendingControls.add(control);this.render();
     try{await live.callService("number","set_value",{entity_id:control,value:next});this.adjustmentMessage="Temperature request submitted. Check the displayed target for acceptance."}catch(err){this.adjustmentMessage=err.message||"Temperature request could not be accepted."}finally{this.pendingControls.delete(control);this.signature=null;this.render()}
    };button.className="round-adjust";buttons.push(button)}box.className+=" horizontal-target";box.replaceChildren(buttons[0],readout,buttons[1])}
   targets.append(box)
  }
  if(!startup&&roles?.length===0&&hold.household_preferences)targets.append(E("p",hold.recommendation_reason==="away"?"Away · no active target":"No active temperature target","muted"));
  if(!startup&&!monitorUnavailable&&hold.household_preferences&&(!hold.incident||hold.incident==="normal")&&hold.current_health==="normal"){const line=E("div",undefined,"health-line");const link=E("a","System health · Normal");link.href="/thermal-rhythm-climate/health";line.append(glyph("mdi:shield-check-outline"),link);wrap.append(line)}
  if(badge)details.append(E("p","Gentle heating is enabled. The thermostat controls boiler output. Burner activity is not measured here.","muted"));
  const appearanceMenu=disclosure(this,"appearanceMenu","Dashboard style");appearanceMenu.append(appearancePicker());
  details.append(note);const policy=holdPolicy(hold);if(policy&&hold.control_mode==="standalone")(hold.household_preferences?details:wrap).append(E("p",policy,"muted"));if(hold.control_mode==="observe"||hold.control_mode==="emergency_only"||hold.control_mode==="compatibility"){const p=E("p","For an everyday temperature change, use the existing controller. Native appliance controls are separate and may be overridden by that controller.","muted");const link=E("a","View appliance controls");link.href="/thermal-rhythm-climate/equipment";details.append(p);wrap.append(link)}if(this.adjustmentMessage){const result=E("p",this.adjustmentMessage,"muted");result.setAttribute("role","status");wrap.append(result)}const quick=householdPreferences(this,hold,h);if(quick)wrap.append(quick);wrap.append(appearanceMenu,details);card.append(wrap);root.append(card)
 }
}
if(!customElements.get("thermal-rhythm-household-card"))customElements.define("thermal-rhythm-household-card",ThermalRhythmHouseholdCard);
const availableState=state=>state&&!["unknown","unavailable"].includes(state.state);
// A native HA button can be unknown before its first press, but still available.
const availableButton=(id,state)=>typeof id==="string"&&id.startsWith("button.")&&state&&state.state!=="unavailable";
class ThermalRhythmHealthCard extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"});this.pending=false}
 setConfig(config){this.config=config;this.signature=null;this.render()}
 set hass(value){this._hass=value;this.render()}
 getCardSize(){return 5}
 render(){
  if(!this.config||!this._hass)return;
  const c=this.config,h=this._hass,i=h.states[c.incident],z=h.states[c.status],eq=h.states[c.equipment];
  const signature=JSON.stringify([c.name,i,z,eq,h.states[c.ack],h.states[c.snooze],this.pending,this.message]);
  if(signature===this.signature)return;this.signature=signature;
  const a=availableState(i)?i.attributes||{}:{},info=availableState(z)?z.attributes||{}:{};
  const active=availableState(i)&&["advisory","warning","critical"].includes(i.state);
  const card=E("ha-card"),body=E("section",undefined,"card");
  body.append(E("h2",c.name||"Climate health"));
  if(!availableState(i))body.append(E("p","Alert status unavailable. Do not assume there are no problems.","notice"));
  else if(active){
   const notice=E("section",undefined,"notice");notice.setAttribute("role","status");
   notice.append(E("strong",(info.incident_clearing?"Previous alert · ":readable(i.state)+": ")+(a.summary||describe(a.reason))),E("p",info.incident_clearing?"Current condition cleared; confirming recovery.":"Next step: "+incidentNextStep(a.reason)),E("p",a.acknowledged?"Marked as seen; this does not resolve the condition.":"Not acknowledged."),E("p",a.notification_summary||"Notification delivery status unavailable.","muted"));
   const link=E("a","Review climate settings");link.href="/thermal-rhythm-climate/configuration";const overview=E("a","Review control permissions");overview.href="/thermal-rhythm-climate/overview";const links=E("div",undefined,"actions");links.append(link,overview);notice.append(links);
   const actions=E("div",undefined,"actions");
   const key=JSON.stringify([i.state,a.incident_id,a.reason,a.opened]);
   for(const [id,label,disabled] of [[c.ack,"Mark as seen",a.acknowledged===true],[c.snooze,"Snooze reminders for 1 hour",i.state==="critical"]]){
    if(!id)continue;
    const button=E("button",label);button.disabled=this.pending||disabled||!availableButton(id,h.states[id]);button.onclick=async()=>{
     const live=this._hass,current=live.states[c.incident],attrs=current?.attributes||{};
     if(this.pending||button.disabled||!availableState(current)||JSON.stringify([current.state,attrs.incident_id,attrs.reason,attrs.opened])!==key||!availableButton(id,live.states[id]))return;
     if(id===c.snooze&&current.state==="critical"||id===c.ack&&attrs.acknowledged===true)return;
     this.pending=true;this.message="";this.render();
     try{await live.callService("button","press",{entity_id:id});this.message="Request submitted. Check the alert status for acknowledgement."}catch(e){this.message=e.message||String(e)}finally{this.pending=false;this.render()}
    };actions.append(button);
   }
   notice.append(actions,E("p","Acknowledging is not resolution. Critical alerts are not silenced by snooze.","muted"));
    if(info.incident_clearing&&i.state!=="critical"){
     const previous=E("details");previous.open=false;previous.append(E("summary","Condition cleared · confirming recovery"),notice);body.append(previous);
    }else body.append(notice)
  }else if(i.state==="normal"){
   const startup=startupSummary(info);
   if(startup)body.append(E("strong","Startup checks in progress"),E("p",startup),E("p","Automatic protection is currently unavailable."));
   else if(info.monitor_status!=="normal"||eq?.state!=="normal")body.append(E("strong","Check monitoring and equipment status below."));
   else body.append(E("p","No active climate alert."));
  }
  else body.append(E("p","Alert status unknown.","notice"));
  const monitor={normal:"Available",too_cold:"Available — below protection limit",too_hot:"Available — above protection limit",sensor_unavailable:"Unavailable",sensor_stale:"Reading too old",invalid_monitor_limits:"Configuration invalid",not_configured:"Not configured"}[info.monitor_status]||"Unknown";
  const presence=info.recommendation_reason==="presence_unknown"||(info.recommendation_input_issues||[]).some(issue=>/presence|occupancy/i.test(issue.input||""));
  const checks=disclosure(this,"healthChecks","Monitoring and recovery details");
  const secondary=startupSummary(info)||info.monitor_status==="normal"&&!presence&&!info.using_fallback_temperature&&eq?.state==="normal"&&!active?checks:body;
  (info.monitor_status==="normal"&&!info.using_fallback_temperature?secondary:body).append(E("p","Room temperature monitoring: "+monitor+(info.using_fallback_temperature?" · fallback in use":"")));secondary.append(E("p",presenceQualification(info)||(presence?"Presence information unavailable — temperature recommendations may be affected.":"Presence information is separate from room temperature monitoring.")));
  const continuity=continuityNotice(info);if(continuity)body.append(E("p",continuity,"notice"));
  if(info.restart_wait_detail&&!info.automatic_control)secondary.append(E("p","Recovery detail: "+info.restart_wait_detail,"muted"));
  (eq?.state==="normal"?secondary:body).append(E("p","Equipment health: "+(availableState(eq)?readable(eq.state):"Unknown")+" (reported assessment, not physical proof)."));
  if(secondary===checks)body.append(checks);
  if(this.message){const message=E("p",this.message);message.setAttribute("role","status");body.append(message)}
  card.append(body);this.shadowRoot.replaceChildren(E("style",style+"ha-card{overflow:hidden}.card{border:0}.actions button{flex:1}"),card)
 }
}
if(!customElements.get("thermal-rhythm-health-card"))customElements.define("thermal-rhythm-health-card",ThermalRhythmHealthCard);
// Display reported states only. HA owns permissions and all native dialogs.
class ThermalRhythmSummary extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"})}
 setConfig(config){this.config=config;this.signature=null;this.render()}
 set hass(value){this._hass=value;this.render()}
 getCardSize(){return this.config?.intro?2:4}
 render(){
  const c=this.config,h=this._hass;if(!c||!h)return;
  const rows=c.entities||[],devices=c.devices||[];
  const signature=JSON.stringify([...rows.map(r=>r.entity),...devices].map(id=>h.states[id]));
  if(signature===this.signature)return;this.signature=signature;
  const card=E("ha-card"),body=E("section",undefined,"card summary-body");
  const link=(title,path)=>{const a=E("a",title);a.href="/thermal-rhythm-climate/"+path;return a};
  const item=(id,label,value)=>{
   const button=E("button",undefined,"reading");
   button.append(E("span",label),E("strong",value));button.disabled=!h.states[id];
   button.onclick=()=>this.dispatchEvent(new CustomEvent("hass-more-info",{detail:{entityId:id},bubbles:true,composed:true}));
   return button;
  };
  if(c.intro){
   body.append(E("h2","Appliance controls"),E("p","Direct changes may pause automatic control or be overridden. For everyday adjustments, use Overview."),link("Back to Overview","overview"));
  }else if(c.checks){
   body.append(E("h2",c.title),E("p","These readings show current problems. Check the zone status for automatic protection.","muted"));
   for(const row of rows){
    const state=h.states[row.entity]?.state;
    const check=item(row.entity,row.name,state==="on"?"Detected":state==="off"?"Clear":"Unknown");
    if(state!=="off")check.setAttribute("data-attention","true");
    body.append(check);
   }
  }else{
   body.append(E("h2","Equipment activity"));
   for(const id of devices){
    const state=h.states[id],a=state?.attributes||{};
    const action=availableState(state)?a.hvac_action?readable(a.hvac_action):state.state==="off"?"Off":"Activity unknown":"Unavailable";
    const report=E("div",undefined,"reading");
    report.append(E("span",a.friendly_name||id),E("strong",action+(availableState(state)&&a.assumed_state?" · assumed":"")));
    body.append(report);
   }
   if(!devices.length)body.append(E("p","No appliance reports available."));
   body.append(E("p","Device reports may differ from the schedule.","muted"),link("Appliance controls","equipment"));
   const master=rows[0]?.entity,state=h.states[master]?.state;
   const panel=disclosure(this,"master","Whole-home control · "+(state==="on"?"Allowed":state==="off"?"Paused":"Unknown"),state!=="on");
   panel.append(E("p","Pausing blocks automatic requests in every zone. Appliances may stay on. Allowing requests does not arm a zone."));
   if(master)panel.append(item(master,"Open global permission",state==="on"?"On":state==="off"?"Off":"Unavailable"));
   body.append(panel,link("Climate settings","configuration"));
  }
  card.append(body);this.shadowRoot.replaceChildren(E("style",style),card);
 }
}
if(!customElements.get("thermal-rhythm-summary-card"))customElements.define("thermal-rhythm-summary-card",ThermalRhythmSummary);

class ThermalRhythmEquipmentCard extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"})}
 setConfig(config){if(!config.entity)throw Error("Select an appliance");this.config=config;this.signature=null;this.render()}
 set hass(value){this._hass=value;this.render()}
 getCardSize(){return 3}
 render(){
  if(!this.config||!this._hass)return;
  const c=this.config,h=this._hass,state=h.states[c.entity];
  const signature=JSON.stringify([c.name,state,temperatureUnit(h)]);if(signature===this.signature)return;this.signature=signature;
  const a=availableState(state)?state.attributes||{}:{},unit=a.temperature_unit||temperatureUnit(h),value=v=>(typeof v==="number"||typeof v==="string"&&v.trim()!=="")&&Number.isFinite(Number(v))?v+" "+unit:"Unavailable";
  const card=E("ha-card"),body=E("section",undefined,"card");
  body.append(E("h2",a.friendly_name||c.name||c.entity),E("p","Mode: "+(availableState(state)?readable(state.state):"Unavailable")+(a.assumed_state?" (assumed)":availableState(state)?" (reported)":"")));
  body.append(E("p","Activity: "+(a.hvac_action?readable(a.hvac_action)+(a.assumed_state?" (assumed)":" (reported)"):"Unknown")));
  const target=a.target_temp_low!=null&&a.target_temp_high!=null?value(a.target_temp_low)+" – "+value(a.target_temp_high):value(a.temperature);
  body.append(E("p","Target temperature: "+target),E("p","Device temperature: "+value(a.current_temperature)+" (device reading)"));
  if(a.assumed_state)body.append(E("p","State assumed. Changes made with the physical remote may not be visible here.","muted"));
  const button=E("button","Open native appliance controls");button.onclick=()=>this.dispatchEvent(new CustomEvent("hass-more-info",{detail:{entityId:c.entity},bubbles:true,composed:true}));body.append(button);
  card.append(body);this.shadowRoot.replaceChildren(E("style",style+"ha-card{overflow:hidden}.card{border:0}"),card)
 }
}
if(!customElements.get("thermal-rhythm-equipment-card"))customElements.define("thermal-rhythm-equipment-card",ThermalRhythmEquipmentCard);
class ThermalRhythmAdminCard extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"})}
 setConfig(config){this.config=config;this.render()}
 set hass(hass){this._hass=hass;this.render()}
 getCardSize(){return 8}
 render(){
  if(!this._hass||!this.config)return;
  if(!this._hass.user?.is_admin){this.shadowRoot.replaceChildren(E("p","Configuration is available to Home Assistant administrators."));return}
  let panel=this.shadowRoot.querySelector("thermal-rhythm-panel");
  if(!panel){panel=E("thermal-rhythm-panel");this.shadowRoot.replaceChildren(panel)}
  panel.hass=this._hass;
 }
}
if(!customElements.get("thermal-rhythm-admin-card"))customElements.define("thermal-rhythm-admin-card",ThermalRhythmAdminCard);
class ThermalRhythmCard extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"})}
 setConfig(config){if(!config.entity)throw Error("Select the Thermal Rhythm recommendation sensor");this.config=config}
 set hass(hass){if(!this.config)return;const s=hass.states[this.config.entity],a=s?.attributes||{};this.shadowRoot.replaceChildren(E("style",style));const card=E("ha-card");const c=E("div",undefined,"card");c.append(E("h2",this.config.name||"Thermal Rhythm"),metric("Recommended temperature",s?.state+" "+(a.unit_of_measurement||"")),E("p",(a.reason||"Unknown")+" · "+(a.control_status||"Unknown"),"muted"),E("p","Equipment: "+(a.resilience_severity||"unknown"),"muted"));card.append(c);this.shadowRoot.append(card)}
 getCardSize(){return 3}
}
if(!customElements.get("thermal-rhythm-card"))customElements.define("thermal-rhythm-card",ThermalRhythmCard);

// Recorder reads are scoped to this zone. Keep unavailable intervals as gaps.
const historyRoles={room:"Room",heat:"Heating target",cool:"Cooling target"};
const historyColors={room:"var(--trace-room)",heat:"var(--trace-heat)",cool:"var(--trace-cool)"};
const historyDash={room:"none",heat:"9 5",cool:"3 4"};
function historyRows(rows,start,end){
 const points=(rows||[]).map(r=>({t:Number(r.lu??r.lc),state:r.s,action:r.a?.hvac_action}))
  .filter(p=>Number.isFinite(p.t)&&p.t<=end).sort((a,b)=>a.t-b.t);
 return points.map((p,i)=>({...p,from:Math.max(start,p.t),to:points[i+1]?.t??end})).filter(p=>p.to>p.from);
}
function thermalSeries(rows,start,end,source,unit){
 if(!["°C","°F"].includes(source))return [];
 return historyRows(rows,start,end).filter(p=>typeof p.state==="string"&&p.state.trim()!==""&&Number.isFinite(Number(p.state)))
  .map(p=>({...p,value:source===unit?Number(p.state):displayTemperature(internalTemperature(p.state,source),unit)}));
}
function thermalStats(series){
 if(!series.length)return null;
 let min=Infinity,max=-Infinity,total=0,duration=0;
 for(const p of series){
  const seconds=p.to-p.from;
  min=Math.min(min,p.value);max=Math.max(max,p.value);duration+=seconds;total+=p.value*seconds;
 }
 return {min,max,mean:total/duration,duration};
}
function thermalEvents(config,data,start,end){
 const events=[];
 for(const key of ["status","incident","equipment"]){
  const id=config[key];if(!id)continue;
  for(const p of historyRows(data[id],start,end)){
   if(!p.state||["normal","unknown","unavailable"].includes(p.state))continue;
   if(key==="status"&&!/^(Temporary temperature hold|Returning to schedule|Temperature hold paused|Comfort override|Backup selected|Backup requested)/.test(p.state))continue;
   events.push({t:p.from,label:key==="status"?p.state:(key==="incident"?"Alert · ":"Equipment · ")+readable(p.state)});
  }
 }
 return events.sort((a,b)=>a.t-b.t);
}
const historyStyle=`
:host{--trace-room:#155fb7;--trace-heat:#a8460b;--trace-cool:#087568}
:host([dark]),:host([data-tr-style=console]){--trace-room:#89bbff;--trace-heat:#ffb36b;--trace-cool:#55dfca}
ha-card{display:block}.chart{padding:clamp(16px,3vw,24px)}
.top,.legend,.ranges,.stats,.readings{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.top{justify-content:space-between;margin-bottom:16px}.top h2{margin:0}
.ranges{gap:4px;padding:4px;border-radius:14px;background:var(--secondary-background-color)}
.ranges button,.legend button{min-width:44px;background:transparent;border-color:transparent;padding:8px 12px;font-size:14px;font-weight:500}
.ranges [aria-pressed=true]{background:var(--card-background-color);border-color:var(--divider-color);box-shadow:0 1px 3px #0002}
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:12px 0}
.stats div{border-inline-start:1px solid var(--divider-color);padding-inline-start:12px}
.stats div:first-child{border:0;padding:0}.stats strong{display:block;font-weight:550;font-size:clamp(18px,3vw,26px);font-variant-numeric:tabular-nums}
.legend{gap:4px}.legend button{display:inline-flex;align-items:center;gap:8px;padding:6px 8px}
.legend [aria-pressed=true]{border-color:var(--divider-color)}.legend [aria-pressed=false]{text-decoration:line-through}
.legend span{width:20px;border-top:3px solid}.legend button:disabled{text-decoration:none;opacity:1;color:var(--secondary-text-color)}
.chart svg{max-height:none;touch-action:pan-y}.chart svg text{font-size:12px}
.chart input[type=range]{width:100%;margin:0;padding:0;accent-color:var(--trace-room)}
.readings{font-size:14px;font-variant-numeric:tabular-nums}.readings strong{font-weight:600}
.events{max-height:210px;overflow:auto;padding:0;list-style:none}.events li{padding:6px 0;border-bottom:1px solid var(--divider-color)}
.chart .actions button[aria-pressed=true]{background:var(--secondary-background-color);border-color:currentColor}
@media(max-width:520px){.ranges{width:100%;display:grid;grid-template-columns:repeat(4,1fr)}.ranges button{padding:6px}.stats div{padding-inline-start:8px}.legend button{padding:6px 4px;font-size:13px}}
`;
class ThermalRhythmHistory extends ClimateSurface{
 constructor(){super();this.attachShadow({mode:"open"});this.hours=24;this.hiddenRoles=new Set();this.seq=0;this.width=680}
 setConfig(c){this.config=c;this.seq++;this.data=null;this.nativeCard=null;this.hiddenRoles.clear();if(this._hass&&this.isConnected)this.load()}
 getCardSize(){return 10}
 set hass(h){
  const first=!this._hass;this._hass=h;
  if(this.nativeCard)this.nativeCard.hass=h;
  this.toggleAttribute("dark",!!h.themes?.darkMode);
  if(first&&this.config&&this.isConnected)this.load();
 }
 connectedCallback(){
  super.connectedCallback();
  if(this.config&&this._hass)this.load();
  this.timer=setInterval(()=>{if(!document.hidden&&!this.loading&&!this.shadowRoot.activeElement&&!this.disclosures?.nativeGraph)this.load()},300000);
  this.observer=new ResizeObserver(([entry])=>{
   const w=Math.max(230,Math.floor(entry.contentRect.width)-48);
   if(w!==this.width){this.width=w;if(this.data&&!this.loading)this.render()}
  });this.observer.observe(this);
 }
 disconnectedCallback(){super.disconnectedCallback();this.seq++;clearInterval(this.timer);this.observer?.disconnect()}
 async load(){
  const c=this.config,n=++this.seq,end=Date.now()/1000,start=end-this.hours*3600;
  this.loading=true;this.error=false;this.render();
  const read=async(ids,attrs=false)=>{
   const entity_ids=[...new Set(ids.filter(id=>typeof id==="string"&&this._hass.states[id]))];
   if(!entity_ids.length)return {};
   return this._hass.callWS({type:"history/history_during_period",entity_ids,start_time:new Date(start*1000).toISOString(),
    end_time:new Date(end*1000).toISOString(),include_start_time_state:true,significant_changes_only:!attrs,no_attributes:!attrs,minimal_response:false});
  };
  try{
   const data=await read([...Object.values(c.series),...(this.events?[c.status,c.incident,c.equipment]:[])]);
   if(n!==this.seq)return;
   if(this.activity)Object.assign(data,await read(c.appliances||[],true));
   if(n!==this.seq)return;
   this.data=data;this.start=start;this.end=end;
  }catch{if(n!==this.seq)return;this.error=true;this.data=null}
  this.loading=false;this.render();
 }
 async native(section){
  if(!section.open)return;
  try{
   if(!this.nativeCard){
    const helpers=await window.loadCardHelpers();
    this.nativeCard=helpers.createCardElement(this.config.native);
   }
   this.nativeCard.hass=this._hass;
   section.append(this.nativeCard);
  }catch{section.append(E("p","Native chart unavailable. Check History in Home Assistant."))}
 }
 render(){
  const c=this.config,h=this._hass,root=this.shadowRoot,unit=temperatureUnit(h);
  const focus=root.activeElement?.getAttribute("data-key");
  const shell=E("ha-card"),body=E("section",undefined,"chart"),top=E("div",undefined,"top"),ranges=E("div",undefined,"ranges");
  const btn=(name,key,on,fn)=>{
   const b=E("button",name);b.type="button";b.setAttribute("data-key",key);
   if(on!=null)b.setAttribute("aria-pressed",String(on));b.onclick=fn;return b
  };
  for(const [hours,label] of [[6,"6 h"],[24,"24 h"],[168,"7 d"],[720,"30 d"]]){
   ranges.append(btn(label,"r"+hours,this.hours===hours,()=>{if(hours!==this.hours){this.hours=hours;this.load()}}))
  }
  top.append(E("h2",c.native.title),ranges);body.append(top);
  if(this.loading||this.error){
   const msg=E("p",this.loading?"Loading temperature history…":"History unavailable. Check recorder access or retry.","muted");
   msg.setAttribute("role","status");body.append(msg);if(this.error)body.append(btn("Retry","retry",null,()=>this.load()))
  }else if(this.data)this.plot(body,unit,btn);
  const native=disclosure(this,"nativeGraph","Original 24-hour chart",false,()=>this.native(native));
  body.append(native);shell.append(body);root.replaceChildren(E("style",style+historyStyle),shell);
  if(native.open)this.native(native);
  if(focus)root.querySelector('[data-key="'+focus+'"]')?.focus({preventScroll:true});
 }
 plot(body,unit,btn){
  const {start,end,data,config:c}=this,span=end-start;
  const time=(t,full=false)=>new Date(t*1000).toLocaleString(this._hass.locale?.language||undefined,{
   timeZone:this._hass.config?.time_zone,...(full||this.hours>24?{month:"short",day:"numeric"}:{}),
   ...(full||this.hours<=24?{hour:"2-digit",minute:"2-digit",hourCycle:"h23"}:{})});
  const series={},legend=E("div",undefined,"legend"),missing=[];
  for(const [role,id] of Object.entries(c.series)){
   const source=this._hass.states[id]?.attributes?.unit_of_measurement;
   const rows=thermalSeries(data[id],start,end,source,unit);
   if(!rows.length){missing.push(historyRoles[role]);continue}
   const enabled=!this.hiddenRoles.has(role);
   if(enabled)series[role]=rows;
   const b=btn(historyRoles[role],role,enabled,()=>{if(enabled)this.hiddenRoles.add(role);else this.hiddenRoles.delete(role);this.render()});
   const line=E("span");line.style.borderColor=historyColors[role];line.style.borderTopStyle={room:"solid",heat:"dashed",cool:"dotted"}[role];b.append(line);legend.append(b);
  }
  body.append(legend);
  const stats=thermalStats(series.room||[]);
  if(stats){
   const summary=E("div",undefined,"stats");
   for(const [key,name] of [["min","Min"],["mean","Average"],["max","Max"]]){
    const cell=E("div");cell.append(E("span",name+" · Room","muted"),E("strong",stats[key].toFixed(1)+" "+unit));summary.append(cell)
   }
   body.append(summary);
   if(stats.duration<span-1)body.append(E("p","Room data covers "+(100*stats.duration/span).toFixed(1)+"% of this range. Gaps are excluded.","muted"));
  }
  const traces=Object.entries(series);
  if(traces.length){
   const w=this.width,height=226,left=44,right=w-12,bottom=192;
   let low=Infinity,high=-Infinity;
   for(const [,rows] of traces)for(const p of rows){low=Math.min(low,p.value);high=Math.max(high,p.value)}
   const step=Math.max(.5,Math.ceil((high-low)*2/4)/2);
   low=Math.floor(low/step)*step;high=Math.max(low+2*step,Math.ceil(high/step)*step);
   const x=t=>left+(right-left)*(t-start)/span,y=v=>bottom-(v-low)/(high-low)*(bottom-15);
   const svg=S("svg",{viewBox:"0 0 "+w+" "+height,role:"img","aria-label":"Temperature in "+unit+" over "+this.hours+" hours. Use the time slider for values."});
   const txt=(a,t)=>{const label=S("text",a);label.textContent=t;svg.append(label)};
   let activityCount=0;
   if(this.activity)for(const id of c.appliances||[])for(const p of historyRows(data[id],start,end)){
    if(!["heating","cooling"].includes(p.action))continue;
    svg.append(S("rect",{x:x(p.from),y:15,width:x(p.to)-x(p.from),height:bottom-15,fill:historyColors[p.action==="heating"?"heat":"cool"],opacity:.09}));activityCount++
   }
   for(let v=low;v<=high+.001;v+=step){
    svg.append(S("line",{x1:left,x2:right,y1:y(v),y2:y(v),stroke:"var(--divider-color)"}));txt({x:left-7,y:y(v)+4,"text-anchor":"end"},v.toFixed(1))
   }
   const ticks=w<420?2:w<650?4:6;
   for(let i=0;i<=ticks;i++){
    const t=start+span*i/ticks;
    txt({x:x(t),y:216,"text-anchor":i===0?"start":i===ticks?"end":"middle"},time(t))
   }
   for(const [role,rows] of traces){
    let d="",last;
    for(const p of rows){
     d+=(last===p.from?"V":"M"+x(p.from).toFixed(2)+" ")+y(p.value).toFixed(2)+"H"+x(p.to).toFixed(2);last=p.to
    }
    svg.append(S("path",{d,fill:"none",stroke:historyColors[role],"stroke-width":role==="room"?1.6:1.25,"stroke-linejoin":"round","vector-effect":"non-scaling-stroke","stroke-dasharray":historyDash[role]}))
   }
   const events=this.events?thermalEvents(c,data,start,end):[];
   for(const p of events)svg.append(S("circle",{cx:x(p.t),cy:7,r:3,fill:"currentColor"}));
   const cursor=S("line",{y1:14,y2:bottom,stroke:"currentColor","stroke-dasharray":"2 3"});svg.append(cursor);
   const slider=E("input");slider.type="range";slider.min=0;slider.max=this.hours*60;slider.value=slider.max;slider.setAttribute("aria-label","Inspect history by minute");slider.setAttribute("data-key","cursor");
   const readings=E("div",undefined,"readings");
   const inspect=()=>{
    const t=Math.min(end-.001,start+Number(slider.value)*60);
    cursor.setAttribute("x1",x(t));cursor.setAttribute("x2",x(t));readings.replaceChildren(E("strong",time(t,true)));
    const parts=[time(t,true)];
    for(const [role,rows] of traces){
     const p=rows.findLast(r=>r.from<=t&&t<r.to),part=historyRoles[role]+" "+(p?p.value.toFixed(1)+" "+unit:"—");
     readings.append(E("span",part));parts.push(part)
    }
    slider.setAttribute("aria-valuetext",parts.join(", "))
   };
   slider.oninput=inspect;inspect();
   svg.addEventListener("pointerdown",e=>{const box=svg.getBoundingClientRect();slider.value=Math.round(((e.clientX-box.left)*w/box.width-left)/(right-left)*this.hours*60);inspect()});
   body.append(svg,readings,slider);
   if(this.activity)body.append(E("p",activityCount?"Reported activity · Orange shading for heating, teal for cooling.":"No heating or cooling activity reported in this range.","muted"));
   if(this.events){
    const list=disclosure(this,"eventsList",events.length+" recorded event intervals");
    const items=E("ul",undefined,"events");
    for(const p of events)items.append(E("li",(p.t===start?"At start · ":time(p.t,true)+" · ")+p.label));
    list.append(items);body.append(list)
   }
  }else body.append(E("p",legend.children.length?"Select a series above to display it.":"No temperature readings in this range."));
  if(missing.length)body.append(E("p","No readings · "+missing.join(", "),"muted"));
  const actions=E("div",undefined,"actions");
  for(const [key,name] of [["events","Events"],["activity","Activity"]])actions.append(btn(name,key,!!this[key],()=>{this[key]=!this[key];this.load()}));
  actions.append(btn("Refresh","refresh",null,()=>this.load()));body.append(actions);
  body.append(E("p","Room average is time-weighted over recorded states. History depends on recorder retention.","muted"))
 }
}
if(!customElements.get("thermal-rhythm-history-card"))customElements.define("thermal-rhythm-history-card",ThermalRhythmHistory);
