"""Offline DOM checks for the administrator alert editor. No server requests."""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
js = base / "custom_components/tplink_deco_sms/panel.js"
tag = re.search('const TAG = "([^"]+)"', js.read_text())[1]
mock = """
window.calls=[];window.bp={};window.fail=false;
const originalSet=window.setTimeout.bind(window),originalClear=window.clearTimeout.bind(window);
window.timers=new Map();let handle=-1;
const clock=Date.now.bind(Date); let offset=0, frozen=0;
Date.now=()=>(frozen||clock())+offset;
const setTick=window.setInterval.bind(window),clearTick=window.clearInterval.bind(window);
window.countdowns=new Map();
window.setInterval=(fn,ms,...a)=>{if(ms!==1000)return setTick(fn,ms,...a);countdowns.set(--handle,fn);return handle};
window.clearInterval=i=>{countdowns.delete(i);clearTick(i)};
window.advance=ms=>{offset+=ms;for(const fn of countdowns.values())fn()};
window.setTimeout=(fn,ms,...a)=>{if(![30000,8000,2000,250].includes(ms))return originalSet(fn,ms,...a);timers.set(--handle,fn);return handle};
window.clearTimeout=i=>{timers.delete(i);originalClear(i)};
window.tick=async()=>{if(timers.size!==1)throw Error('wrong timer count '+timers.size);const [id,fn]=timers.entries().next().value;timers.delete(id);await fn()};
window.expandFixture=()=>{
  rules[0].active=true;
  rules.push(...Array.from({length:110},(_,i)=>({severity:"unavailable",enabled:i===1,id:"test"+i,name:"Device "+i,custom:false,source:"network",description:"Offline device",description_ro:"Dispozitiv indisponibil",active:i===2,missing:i<2,message:"Check device"})));
  init();
};
const g={entry_id:'one',title:'Demo',online:true,mailbox:true,recipient_configured:false,can_send:true,send_enabled:true,poll_inbox:true,external_automations:false,inbox_seconds:120};
const e={sms:'notify.alert',send_enabled:'switch.send',active_alerts:'sensor.active_alerts',last_sms_time:'sensor.last_sms_time'};
const mesh={available:false,counts:{},nodes:[],clients:[]};
let rules=['critical','warning','info'].map((severity,i)=>({severity,enabled:false,id:'demo'+i,name:['Smoke <img src=x />','Network test','Status test'][i],entity_id:'binary_sensor.smoke',condition:'equals',value:'on',hold_seconds:0,cooldown_minutes:15,custom:false,message:'Emergency'}));
const suggested=(id,category,name,entity_id,extra={})=>({
  id,source:'discovery',category,name,entity_id,description:entity_id,severity:'warning',enabled:false,preview:'seen-'+id,
  condition:'equals',value:'on',hold_seconds:0,cooldown_minutes:15,custom:false,message:'Check sensor',...extra
});
const defaults=[
  suggested('heat','climate','High temperature · Room','sensor.test',{
   condition:'above',value:'35',unit:'°C',name_ro:'Temperatură ridicată · Cameră',message:'Room is hot'}),
  suggested('bat','battery','Low battery','sensor.battery',{condition:'below',value:'20',unit:'%'}),
  suggested('smoke','safety','Smoke <img src=x />','binary_sensor.smoke',{severity:'critical'}),
  suggested('door','security','Front door','binary_sensor.door'),
  suggested('water','water','Kitchen leak','binary_sensor.kitchen_leak',{severity:'critical'}),
  suggested('oven','appliances','Oven fault','binary_sensor.oven_problem'),
  suggested('offline','availability','Offline','vacuum.robot',{severity:'unavailable',value:'unavailable',hold_seconds:15}),
  suggested('notes','system','New notice','',{condition:'system',value:'notifications'}),
  suggested('repairs','system','New repair','',{condition:'system',value:'repairs'}),
];
window.discover=(language='en')=>{
  rules=structuredClone(defaults);
  rules.push({id:'wan',source:'network',name:'Wired WAN',severity:'critical',message:'Check wired internet',description:'WAN down',enabled:false});
  init(language);
};
let discovery,entity_alerts;
window.catalogue=(language='en')=>{
  rules=[
    {...defaults[0],device_key:"a",integration:"local_hub"},
    {...defaults[2],device_key:"a",integration:"cloud_hub",enabled:true,active:true},
    {...defaults[7]},
    {...defaults[6],id:"original",source:"custom",custom:true,name:"Original offline",enabled:true,diagnostic_ref:"EBD615A40ABCD123"},
    {...defaults[6],device_key:"b",integration:"robot",enabled:false,active:true},
  ];
  discovery={
    settings:{filter_media:true,hide_unavailable:false,unavailable_days:7,integrations:[],devices:[],entities:[],areas:[]},
    choices:{
      integrations:[{id:"cloud_hub",name:"Cloud Hub"}],devices:[{id:"b",name:"Cleaner · robot · Upstairs"}],
      entities:Array.from({length:450},(_,i)=>({id:"sensor.home_"+i,name:"Fixture "+i})),
      areas:[{id:"up",name:"Upstairs"},{id:"down",name:"Downstairs"}],
    },
    devices:[{id:"a",name:"Front room <img src=x>",integrations:["cloud_hub","local_hub"],new:true},
             {id:"b",name:"Cleaner",integrations:["robot"],new:false}],
    hidden:{media:249,unavailable:3,excluded:2},protected:1,filters_revision:"f1",review_revision:"r1",
    get revision(){return this.filters_revision+"."+this.review_revision}
  };
  init(language);
};
const history=[{time:1770000000,source:'manual',status:'sent'}];
const user={id:'owner',is_admin:true};
const states={'binary_sensor.smoke':{attributes:{friendly_name:"Smoke fixture"},state:'off'},'sensor.test':{attributes:{friendly_name:"Temperature"},state:'25'}};
async function callWS(c){calls.push(c);
 if (c.type==='tplink_deco_sms/set_recipient'){
   if(c.entry_id!=='one'||!['+12025550145',''].includes(c.recipient)||fail)throw Error('Rejected');
   g.recipient_configured=Boolean(c.recipient);
   return {recipient_configured:g.recipient_configured};
 }
 if (c.type==='blueprint/list')return bp;
 if (c.type==='blueprint/save'){if(c.allow_override||bp[c.path])throw Error();bp[c.path]={ok:true};return {}}
 const d=c.service_data;
 if(c.service==='list_gateways')return {response:{gateways:[{...g}]}};
 if(c.service==='get_overview')return {response:{gateway:{...g},mobile:{},entities:e,mesh}};
 if(c.service==='set_alert'){
   if(fail)throw Error();
   const i=rules.findIndex(r=>r.id===d.id);
   if(d.operation==='save'){const r={...d.rule,id:d.id||'custom1',enabled:false,custom:true,source:"custom"};if(i<0)rules.push(r);else rules[i]=r}
   else if(d.operation==='configure'){
     if(i<0||rules[i].source!=='discovery')throw Error();
     const override=Boolean(Object.keys(d.rule).length);
     rules[i]={...defaults.find(rule=>rule.id===d.id),...d.rule,overridden:override,enabled:false};
   }
   else if(['filters','review'].includes(d.operation)){
     const [filters,review]=d.preview.split(".");
     if(d.operation==='review'){
       if(review!==discovery.review_revision)throw Error("The new device list changed.");
       discovery.devices.forEach(r=>r.new=false);
       discovery.review_revision+="s";
     } else {
       if(filters!==discovery.filters_revision)throw {translation_key:"discovery_filters_changed"};
       discovery.settings=structuredClone(d.rule);
       discovery.filters_revision+="s";
     }
   }
   else if(d.operation==='toggle')rules[i].enabled=d.enabled;
   else if(d.operation==='timing'){
     if (i<0) throw Error();
     if(Object.keys(d.rule).length)Object.assign(rules[i],d.rule,{timing_overridden:true});
     else Object.assign(rules[i],{hold_seconds:15,cooldown_minutes:15,timing_overridden:false});
   }
   else if(d.operation==='delete')rules.splice(i,1);
   else throw Error();
 }
 if(c.service==='set_alert'||c.service==='list_alerts'){
   const response=structuredClone({rules,history,discovery,entity_alerts,server_time:Date.now()/1000-7200});
   if(c.service==='list_alerts'&&window.defer){
     window.defer=false;
     await new Promise(resolve=>window.release=resolve);
   }
   return {response};
 }
 throw Error('Unexpected request');
}
window.init=(language='en')=>{document.body.replaceChildren();let root=document.createElement('PANEL_TAG');root.hass={callWS,states,user,language};document.body.appendChild(root)};
window.offline=()=>{
  rules.push({id:"vacuum",name:"Robot offline",source:"network",description:"Offline device",
   severity:"unavailable",hold_seconds:15,cooldown_minutes:15,custom:false,enabled:true,message:"Offline"});
};
window.pending=()=>{
  frozen=clock();
  const now=Date.now()/1000-7200;
  Object.assign(rules.at(-1),{active:true,pending:{triggered_at:now,due_at:now+15,stage:"waiting"}});
  const panel=document.body.firstChild;
  panel.hass={...panel.hass,states:{...panel.hass.states,"sensor.active_alerts":{state:"1"}}};
};
window.finish=(cancelled)=>{
  const rule=rules.at(-1);
  rule.pending=null;
  rule.active=!cancelled;
  const row={time:1798402864,name:rule.name,source:"alert",triggered_at:1798402844};
  history.unshift({...row,...(cancelled?{status:"cancelled",reason:"recovered"}:{status:"sent",submitted_at:1798402859})});
};
init();
""".replace("PANEL_TAG", tag)


def scenario(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 864})
    page.set_default_timeout(2500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda route: route.abort())
    page.set_content("<style>body{margin:0;font:15px Arial}</style>")
    page.add_script_tag(path=str(js))
    page.add_script_tag(content=mock)

    def click(label):
        if label in ("Alerts", "Alerte") and not page.locator(".bar").count():
            page.locator(".unit-card").first.click()
        page.get_by_role("button", name=label, exact=True).first.click()

    def field(name):
        return page.get_by_label(name, exact=True)

    def size(name):
        if os.environ.get("DECO_SCREEN"):
            page.screenshot(path=f"/tmp/deco-alerts-{width}-{name}.png")
        errors_list = page.evaluate(
            """()=>[...document.body.firstChild.shadowRoot.querySelectorAll('.hub,.inside,.alerts-ui,.alert-group,.rule-dialog,.recipient-dialog,.alert-row,.rule-foot,.tile')].filter(e=>e.clientWidth>0&&e.scrollWidth-e.clientWidth>2).map(e=>[e.className,e.scrollWidth,e.clientWidth])"""
        )
        assert not errors_list, errors_list
        assert not errors, errors

    try:
        click("Alerts")
        switches = page.get_by_role("switch")
        switches.first.wait_for()
        recipient = field("Default recipient with country code")
        saves = "calls.filter(c=>c.type==='tplink_deco_sms/set_recipient')"
        number = "+12025550145"
        click("Set recipient")
        assert recipient.get_attribute("type") == "tel"
        assert recipient.input_value() == ""
        size("recipient")
        recipient.fill("not-a-number")
        click("Save recipient")
        assert recipient.is_visible()
        assert page.locator(".recipient-dialog [role=alert]").is_visible()
        recipient.fill("+400000000000")
        click("Save recipient")
        assert page.evaluate(saves) == []
        recipient.fill(number)
        click("Cancel")
        assert page.evaluate(saves) == []
        click("Set recipient")
        assert recipient.input_value() == ""
        recipient.fill(number)
        click("Save recipient")
        page.get_by_role("button", name="Change recipient", exact=True).first.wait_for()
        assert page.evaluate(saves) == [
            {
                "type": "tplink_deco_sms/set_recipient",
                "entry_id": "one",
                "recipient": number,
            }
        ]
        assert number not in page.locator(".alerts-ui").inner_text()
        assert not page.evaluate(
            "calls.some(c=>['send_sms','set_alert'].includes(c.service))"
        )
        click("Change recipient")
        assert recipient.input_value() == ""
        click("Cancel")
        assert len(page.evaluate(saves)) == 1
        field("Filter alerts").select_option("all")
        assert switches.count() == 3
        assert page.locator("img").count() == 0
        size("rules")
        switches.first.click()
        click("Cancel")
        assert switches.first.get_attribute("aria-checked") == "false"
        switches.first.click()
        click("Enable alert")
        assert switches.first.get_attribute("aria-checked") == "true"
        switches.first.click()
        assert switches.first.get_attribute("aria-checked") == "false"
        field("Filter alerts").select_option("on")
        assert switches.count() == 0
        field("Filter alerts").select_option("all")
        field("Search alerts").fill("Network")
        assert switches.count() == 1
        field("Search alerts").fill("")
        click("Add alert")
        delay = field("Delay (seconds)")
        cooldown = field("Cooldown (minutes)")
        field("Severity").select_option("unavailable")
        assert delay.input_value() == "15"
        field("Severity").select_option("critical")
        assert delay.input_value() == "0"
        field("Severity").select_option("warning")
        for target in (
            "DISCONNECTED",
            "not_connected",
            "not_home",
            "offline",
            "unavailable",
        ):
            field("State or threshold").fill(target)
            assert delay.input_value() == "15"
        delay.fill("5")
        field("Severity").select_option("critical")
        assert delay.input_value() == "5"
        field("Alert name").fill("Temperature alert")
        field("Find an entity").fill("sensor.test")
        field("Condition").select_option("above")
        field("State or threshold").fill("30")
        field("SMS text").fill("éă" * 36)
        click("Save alert")
        assert page.locator(".rule-error").is_visible()
        field("SMS text").fill("Check temperature")
        size("add")
        page.evaluate("window.fail=true")
        click("Save alert")
        assert page.locator(".rule-dialog").is_visible()
        page.evaluate("window.fail=false")
        click("Save alert")
        row = page.get_by_role("switch", name="Temperature alert")
        assert row.get_attribute("aria-checked") == "false"
        click("Edit Temperature alert")
        assert delay.input_value() == "5"
        field("Alert name").fill("Warm")
        click("Save alert")
        click("Edit Warm")
        click("Delete")
        page.locator("dialog").last.get_by_role(
            "button", name="Delete", exact=True
        ).click()
        field("Filter alerts").select_option("all")
        assert switches.count() == 3
        page.get_by_text("Automation blueprints", exact=True).click()
        for _ in range(3):
            click("Install")
        assert page.get_by_text("Installed", exact=True).count() == 3
        page.evaluate("init('ro')")
        click("Alerte")
        switches.first.wait_for()
        size("ro")
        click("Adaugă alertă")
        size("edit-ro")
        assert page.evaluate("calls.filter(c=>c.service==='send_sms').length") == 0
        page.evaluate("expandFixture()")
        click("Alerts")
        groups = page.locator(".alert-group")
        groups.first.wait_for()
        assert groups.count() == 4
        assert page.locator(".alert-group[open]").count() == 0
        assert page.get_by_text("1 / 110 enabled · 1 active", exact=True).count() == 1
        assert page.get_by_text("120 s", exact=True).count() == 1
        size("high-volume")
        click("Expand all")
        assert switches.count() == 113
        assert page.get_by_text("Active", exact=True).count() == 2
        assert page.get_by_role("switch", name="Device 0", exact=True).is_disabled()
        previously_enabled = page.get_by_role("switch", name="Device 1", exact=True)
        assert previously_enabled.is_enabled()
        previously_enabled.click()
        assert previously_enabled.is_disabled()
        click("Collapse all")
        assert switches.count() == 0
        field("Filter alerts").select_option("active")
        assert switches.count() == 2
        field("Filter alerts").select_option("all")
        field("Search alerts").fill("Device 47")
        assert switches.count() == 1
        page.evaluate("rules.find(r=>r.name==='Device 47').active=true")
        page.evaluate("tick()")
        assert page.get_by_text("Active", exact=True).count() == 0
        field("Search alerts").blur()
        page.evaluate("tick()")
        assert page.get_by_text("Active", exact=True).count() == 1
        assert field("Search alerts").input_value() == "Device 47"
        click("Add alert")
        field("Alert name").fill("Draft")
        page.evaluate("tick()")
        assert field("Alert name").input_value() == "Draft"
        click("Cancel")
        click("SMS")
        assert page.evaluate("timers.size") == 0
        click("Alerts")
        page.get_by_text("Add alert", exact=True).wait_for()
        assert page.evaluate("timers.size") == 1
        page.evaluate("offline()")
        page.evaluate("tick()")
        field("Search alerts").fill("Robot")
        robot = page.get_by_role("switch", name="Robot offline")
        assert robot.get_attribute("aria-checked") == "true"
        timing = page.locator(".rule-time")
        assert timing.inner_text().strip() == "Delay 15 s · Cooldown 15 min"
        timing.click()
        assert delay.input_value() == "15" and cooldown.input_value() == "15"
        size("timing")
        timing_calls = "calls.filter(c=>c.service==='set_alert'&&c.service_data.operation==='timing')"
        for hold, wait in [
            ("-1", "1"),
            ("0.5", "15"),
            ("86401", "15"),
            ("0", "0"),
            ("15", "1441"),
        ]:
            delay.fill(hold)
            cooldown.fill(wait)
            click("Save timing")
            assert page.evaluate(timing_calls) == []
        delay.fill("0")
        cooldown.fill("30")
        page.evaluate("tick()")
        assert cooldown.input_value() == "30"
        page.evaluate("window.fail=true")
        click("Save timing")
        assert page.locator(".rule-error").is_visible()
        page.evaluate("window.fail=false")
        click("Save timing")
        assert page.evaluate(timing_calls)[-1]["service_data"] == {
            "entry_id": "one",
            "operation": "timing",
            "id": "vacuum",
            "rule": {"hold_seconds": 0, "cooldown_minutes": 30},
        }
        assert timing.inner_text().strip() == "Delay 0 s · Cooldown 30 min"
        assert robot.get_attribute("aria-checked") == "true"
        # A stale status response must not undo newer settings. A closed
        # dialog stays in the DOM until Chromium dispatches its close event.
        # Polling deliberately skips ticks while any dialog is present.
        page.locator("dialog").wait_for(state="detached")
        page.evaluate("window.defer=true;window.oldRefresh=tick();void 0")
        page.wait_for_function("typeof window.release === 'function'")
        timing.click()
        click("Restore defaults")
        page.locator("dialog").wait_for(state="detached")
        page.evaluate("window.release();window.oldRefresh")
        assert page.evaluate(timing_calls)[-1]["service_data"]["rule"] == {}
        assert timing.inner_text().strip() == "Delay 15 s · Cooldown 15 min"
        assert field("Search alerts").input_value() == "Robot"
        assert robot.get_attribute("aria-checked") == "true"
        field("Search alerts").focus()
        page.evaluate("pending()")
        page.evaluate("tick()")
        assert field("Search alerts").evaluate(
            "e => e.matches(':focus') && e.value==='Robot'"
        )
        field("Search alerts").blur()
        timer = page.locator(".queue-item [role=timer]")
        assert timer.inner_text() == "Sending in 15 s"
        size("pending")
        count_before = page.evaluate("calls.length")
        page.evaluate("advance(3000)")
        assert timer.inner_text() == "Sending in 12 s"
        field("Filter alerts").select_option("on")
        field("Search alerts").fill("")
        field("Filter alerts").select_option("all")
        click("Expand all")
        click("Collapse all")
        field("Search alerts").fill("Robot")
        field("Search alerts").blur()
        page.evaluate("advance(2000)")
        assert timer.inner_text() == "Sending in 10 s"
        assert page.evaluate("calls.length") == count_before
        page.evaluate("finish(true)")
        page.evaluate("tick()")
        assert timer.count() == 0 and page.evaluate("countdowns.size") == 0
        record = page.locator(".log-item").first
        assert (
            "Cancelled" in record.inner_text()
            and "Condition cleared" in record.inner_text()
        )
        assert (
            "Triggered" in record.inner_text()
            and "Submitted" not in record.inner_text()
        )
        page.evaluate("pending()")
        page.evaluate("tick()")
        page.evaluate("advance(16000)")
        assert timer.inner_text() == "Waiting for status"
        assert page.evaluate("countdowns.size") == 0
        page.evaluate("rules.at(-1).pending.stage='queued'")
        page.evaluate("tick()")
        assert timer.inner_text() == "Queued"
        page.evaluate("rules.at(-1).pending.stage='submitting'")
        page.evaluate("tick()")
        assert timer.inner_text() == "Sending to modem"
        page.evaluate("finish(false)")
        page.evaluate("tick()")
        assert page.locator(".queue-item").count() == 0
        assert (
            "Modem reports sent" in record.inner_text()
            and "Submitted" in record.inner_text()
        )
        assert record.locator("time").evaluate_all(
            "(nodes)=>nodes.map(n=>Date.parse(n.dateTime)/1000)"
        ) == [1798402864, 1798402844, 1798402859]
        assert page.locator(".log-item").last.locator("time").count() == 1
        assert not page.locator(".log-item").last.locator(".log-timing").count()
        record.scroll_into_view_if_needed()
        size("history")
        page.evaluate("pending()")
        page.evaluate("tick()")
        assert page.evaluate("countdowns.size") == 1
        click("SMS")
        assert page.evaluate("countdowns.size+timers.size") == 0
        page.evaluate("init('ro')")
        click("Alerte")
        timer.wait_for()
        assert timer.inner_text().startswith("Trimitere în")
        assert (
            "Declanșare" in record.inner_text() and "Trimitere" in record.inner_text()
        )
        size("pending-ro")
        field("Caută alerte").fill("Robot")
        timing.click()
        assert field("Întârziere (secunde)").input_value() == "15"
        assert field("Pauză (minute)").input_value() == "15"
        size("timing-ro")
        page.evaluate("init()")
        click("Alerts")
        timer.wait_for()
        before_remove = page.evaluate("JSON.stringify(rules)")
        click("Change recipient")
        click("Remove recipient")
        confirm = page.locator("dialog[open]").last
        confirm.get_by_role("button", name="Cancel", exact=True).click()
        assert len(page.evaluate(saves)) == 1
        assert recipient.is_visible()
        click("Remove recipient")
        confirm.get_by_role("button", name="Remove recipient", exact=True).click()
        page.get_by_role("button", name="Set recipient", exact=True).first.wait_for()
        assert [c["recipient"] for c in page.evaluate(saves)] == [number, ""]
        assert page.evaluate("JSON.stringify(rules)") == before_remove
        assert not page.evaluate("calls.some(c=>c.service==='send_sms')")

        # Entity alerts and draft controls appear only where applicable.
        page.evaluate("discover()")
        click("Alerts")
        mode = field("Filter alerts")
        mode.wait_for()
        options = mode.locator("option").evaluate_all("(a)=>a.map(o=>o.value)")
        assert not {"entity", "manual", "server", "reminder", "drafts"}.intersection(
            options
        )
        assert {"network", "discovery"}.issubset(options)
        assert len([k for k in options if k.startswith("discovery:")]) == 8
        assert switches.count() == 10
        assert page.locator(".alert-toggle[aria-checked=true]").count() == 0
        assert not page.locator(".entity-alerts-notice").count()
        size("auto")
        click("View discovered")
        assert mode.input_value() == "discovery" and switches.count() == 9
        assert not page.locator("img").count()
        # Entity alerts appear dynamically. Acknowledgement and paused SMS
        # are independent of the ability to turn off a saved selection.
        mode.blur()
        page.evaluate("""() => {
          window.beforeEntities=structuredClone(rules);
          const base={source:"entity",enabled:false,condition:"equals",value:"on",
                      severity:"critical",hold_seconds:0,cooldown_minutes:5,message:"Check it"};
          const target="binary_sensor.garage_input";
          const sensor="binary_sensor.very_long_example_entity_for_small_screen_checks";
          rules=[
            {...base,id:"e_one",entity_id:"alert.stairs",name:"Stairs",acknowledged:true,
             active:false,preview:"view-1"},
            {...base,id:"e_two",entity_id:sensor,name:"Garage door",description:"Open",
             source_entity_id:target,enabled:true,active:true},
            {...base,id:"e_similar",entity_id:"binary_sensor.next",name:"Next room",
             source_entity_id:target+"_2"},
            {...base,id:"e_missing",entity_id:"binary_sensor.retired",name:"Retired",
             source_missing:true,pending_binding:true,enabled:true},
            {...base,id:"e_draft",custom:true,source:"custom",entity_id:target,name:"Saved text",
             review_required:true,value:""},
            {...defaults[2],shadowed:true},
          ];
          entity_alerts={rules:3,native:1,binary:2,enabled:2,missing:1};
          return tick();
        }""")
        summary = page.locator(".entity-alerts-notice")
        assert "Entity alerts · 3" in summary.inner_text()
        assert "Home Assistant alerts (1)" in summary.inner_text()
        assert "Binary sensors (2)" in summary.inner_text()
        assert "SMS enabled (2)" in summary.inner_text()
        assert "SMS paused (1)" in summary.inner_text()
        assert page.get_by_role("switch", name="Smoke").is_disabled()
        assert (
            "Covered by an enabled entity alert"
            in page.locator(".alerts-ui").inner_text()
        )
        click("Review paused alerts")
        assert mode.input_value() == "entity:paused" and switches.count() == 1
        assert switches.first.is_enabled()
        assert switches.first.get_attribute("aria-checked") == "true"
        assert page.locator(".rule-time").is_disabled()
        assert "Source missing" in page.locator(".alert-row").inner_text()
        assert (
            "Waiting for a matching alert entity"
            in page.locator(".alert-row").inner_text()
        )
        size("paused")
        click("View entity alerts")
        assert mode.input_value() == "entity" and switches.count() == 4
        assert page.locator(".rule-edit").count() == 0
        assert "Acknowledged" in page.locator(".alerts-ui").inner_text()
        assert "Active" in page.locator(".condition-now").all_inner_texts()
        size("entities")
        writes = "calls.filter(c=>c.service==='set_alert').length"
        count = page.evaluate(writes)
        click("Review drafts")
        click("Find related alerts")
        assert switches.count() == 1
        assert switches.first.get_attribute("aria-label") == "Garage door"
        assert page.evaluate(writes) == count
        click("View entity alerts")
        page.get_by_role("switch", name="Stairs").click()
        assert (
            "alert.stairs · State is on"
            in page.locator("dialog[open]").last.inner_text()
        )
        click("Enable alert")
        assert page.evaluate(writes) == count + 1
        assert (
            page.evaluate(
                "calls.filter(c=>c.service==='set_alert').at(-1).service_data.preview"
            )
            == "view-1"
        )
        page.evaluate("init('ro')")
        click("Alerte")
        assert "SMS suspendat (1)" in summary.inner_text()
        click("Vezi alertele de entitate")
        assert "Confirmată" in page.locator(".condition-now").all_inner_texts()
        size("entities-ro")
        click("Verifică alertele suspendate")
        assert field("Filtrează alertele").input_value() == "entity:paused"
        page.evaluate("""() => {
          rules=window.beforeEntities;
          entity_alerts=undefined;
          init();
        }""")
        click("Alerts")
        mode.select_option("discovery")
        # Only the saved custom draft is retained. The administrator must choose
        # the new condition before it can ever be enabled. Other rules still work.
        mode.blur()
        page.evaluate("""() => {
          const draft={source:"custom",custom:true,enabled:false,review_required:true,
                       condition:"equals",value:"",hold_seconds:0,cooldown_minutes:5,
                       severity:"critical",message:"Check smoke"};
          rules.push({...draft,id:"c_a",name:"Smoke warning",entity_id:"binary_sensor.smoke"},
                     {...draft,id:"c_b",name:"Removed sensor",entity_id:"sensor.removed",missing:true});
          return tick();
        }""")
        assert page.get_by_role("switch", name="Smoke").is_enabled()
        assert mode.locator("option[value='entity']").count() == 0
        notice = page.locator(".draft-notice")
        assert "Disabled SMS drafts · 2" in notice.inner_text()
        field("Search alerts").fill("no matches")
        click("Review drafts")
        assert field("Search alerts").input_value() == ""
        assert mode.input_value() == "drafts" and switches.count() == 2
        assert page.locator(".alert-toggle:disabled").count() == 2
        assert page.locator(".rule-time:disabled").count() == 2
        assert page.locator(".rule-edit:enabled").count() == 2
        size("drafts")
        writes = "calls.filter(c=>c.service==='set_alert').length"
        count = page.evaluate(writes)
        click("Edit Smoke warning")
        assert field("Entity").input_value() == "binary_sensor.smoke"
        assert field("SMS text").input_value() == "Check smoke"
        assert delay.input_value() == "0" and cooldown.input_value() == "5"
        target = field("State or threshold")
        assert target.input_value() == ""
        click("Save alert")
        assert "Enter a state" in page.locator(".rule-error").inner_text()
        assert page.evaluate(writes) == count
        target.fill("on")
        click("Save alert")
        assert "Disabled SMS drafts · 1" in notice.inner_text()
        ready = page.get_by_role("switch", name="Smoke warning")
        assert ready.is_enabled() and ready.get_attribute("aria-checked") == "false"
        assert page.evaluate(writes) == count + 1
        ready.click()
        click("Enable alert")
        assert ready.get_attribute("aria-checked") == "true"
        click("Review drafts")
        click("Edit Removed sensor")
        click("Save alert")
        assert "Choose an existing entity" in page.locator(".rule-error").inner_text()
        assert page.evaluate(writes) == count + 2
        click("Cancel")
        page.evaluate("init('ro')")
        click("Alerte")
        assert "Ciorne SMS dezactivate · 1" in notice.inner_text()
        click("Verifică ciornele")
        assert switches.count() == 1 and switches.first.is_disabled()
        size("drafts-ro")
        click("Editează Removed sensor")
        assert field("Stare sau prag").input_value() == ""
        click("Șterge")
        page.locator("dialog").last.get_by_role(
            "button", name="Șterge", exact=True
        ).click()
        assert notice.count() == 0
        assert field("Filtrează alertele").input_value() == "all"
        assert page.evaluate(writes) == count + 3
        page.evaluate("discover()")
        click("Alerts")
        mode.select_option("discovery:climate")
        heat = page.get_by_role("switch", name="High temperature · Room")
        assert heat.get_attribute("aria-checked") == "false"
        assert "sensor.test > 35 °C" in page.locator(".alert-row").inner_text()
        heat.click()
        assert "Room is hot" in page.locator("dialog[open]").inner_text()
        click("Enable alert")
        assert heat.get_attribute("aria-checked") == "true"
        assert (
            page.evaluate(
                "calls.filter(c=>c.service==='set_alert').at(-1).service_data.preview"
            )
            == "seen-heat"
        )
        click("Edit High temperature · Room")
        assert not field("Find an entity").count()
        assert not field("Condition").count()
        above = field("Above (°C)")
        assert above.input_value() == "35"
        field("Severity").select_option("critical")
        field("SMS text").fill("Hot room <b>test</b>")
        delay.fill("10")
        cooldown.fill("22")
        size("auto-edit")
        edits = "calls.filter(c=>c.service==='set_alert'&&c.service_data.operation==='configure')"
        above.fill("Infinity")
        click("Save alert")
        assert page.locator(".rule-error").is_visible()
        above.fill("31,5")
        delay.fill("-1")
        click("Save alert")
        assert page.evaluate(edits) == []
        delay.fill("10")
        click("Save alert")
        assert page.evaluate(edits)[-1]["service_data"] == {
            "entry_id": "one",
            "operation": "configure",
            "id": "heat",
            "rule": {
                "severity": "critical",
                "value": "31.5",
                "message": "Hot room <b>test</b>",
                "hold_seconds": 10,
                "cooldown_minutes": 22,
            },
        }
        assert heat.get_attribute("aria-checked") == "false"
        assert "sensor.test > 31.5 °C" in page.locator(".alert-row").inner_text()
        click("Edit High temperature · Room")
        assert above.input_value() == "31.5"
        click("Restore defaults")
        assert page.evaluate(edits)[-1]["service_data"]["rule"] == {}
        assert "sensor.test > 35 °C" in page.locator(".alert-row").inner_text()
        mode.select_option("discovery:battery")
        assert field("Search alerts").input_value() == ""
        click("Edit Low battery")
        percent = field("Below (%)")
        for bad in ("-1", "100.01"):
            percent.fill(bad)
            click("Save alert")
            assert "0 to 100" in page.locator(".rule-error").inner_text()
        percent.fill("0")
        click("Save alert")
        assert page.evaluate(edits)[-1]["service_data"]["rule"]["value"] == "0"
        mode.select_option("discovery:system")
        assert switches.count() == 2
        click("Edit New notice")
        assert "fixed text" in page.locator("dialog[open]").inner_text()
        assert not field("State or threshold").count()
        field("SMS text").fill("Check Home Assistant")
        click("Save alert")
        assert "value" not in page.evaluate(edits)[-1]["service_data"]["rule"]
        page.evaluate("discover('ro')")
        click("Alerte")
        click("Vezi alertele")
        field("Filtrează alertele").select_option("discovery:climate")
        click("Editează Temperatură ridicată · Cameră")
        assert field("Mai mare decât (°C)").input_value() == "35"
        size("auto-ro")

        # Large catalogues stay searchable beyond the first batch. Removed
        # sources must never leave the filter stuck on a missing option.
        page.evaluate("""() => {
          rules=Array.from({length:450}, (_,i)=>suggested(
            'test'+i,'availability','Missing '+i,'sensor.room_'+i,{value:'unavailable'}
          )); init();
        }""")
        click("Alerts")
        mode.select_option("discovery:availability")
        assert switches.count() == 120
        click("Show more · 330 remaining")
        assert switches.count() == 240
        field("Search alerts").fill("sensor.room_449")
        assert switches.count() == 1
        assert page.get_by_role("switch", name="Missing 449").is_visible()
        field("Search alerts").fill("")
        field("Search alerts").blur()
        page.evaluate("rules=[defaults[0]]; tick()")
        assert mode.input_value() == "all"
        assert mode.locator("option[value='discovery:availability']").count() == 0

        # Discovery settings are gateway-scoped. Grouping must keep each
        # integration's separate rule, severity, confirmation and switch.
        page.evaluate("catalogue()")
        click("Alerts")
        info = page.locator(".discovery-info")
        assert "Hidden suggestions 254" in info.inner_text()
        assert "New 1" in info.inner_text()
        assert (
            "Enabled SMS rules 1 · Active availability conditions 1"
            in info.inner_text()
        )
        field("Search alerts").fill("ebd615a40abcd123")
        assert switches.count() == 1
        page.locator(".rule-time").click()
        assert page.locator(".diagnostic-ref code").inner_text() == "EBD615A40ABCD123"
        size("reference")
        click("Cancel")
        assert not page.locator("img").count()
        click("View new devices")
        groups = page.locator(".device-rules")
        assert mode.input_value() == "new" and groups.count() == 1
        assert "cloud_hub · local_hub" in groups.locator("summary").inner_text()
        assert switches.count() == 2
        assert "Critical" in groups.inner_text() and "Warning" in groups.inner_text()
        size("new-devices")
        # A quick filter leaves focus on the closed select. New discoveries
        # must still appear and the review must use the current revision.
        assert mode.evaluate("e => e.matches(':focus')")
        page.evaluate("""() => {
          discovery.review_revision = "r2";
          discovery.devices.push({id:"c",name:"Side entry",integrations:["other"],new:true});
          rules.push({...defaults[3],device_key:"c",integration:"other"});
          return tick();
        }""")
        assert "New 2" in info.inner_text() and groups.count() == 2
        assert mode.evaluate("e => e.matches(':focus') && e.value==='new'")
        baseline = page.evaluate("JSON.stringify(rules)")
        click("Mark all reviewed")
        click("Cancel")
        assert page.evaluate("discovery.devices[0].new")
        field("Search alerts").fill("cloud_hub")
        assert switches.count() == 1
        assert not page.get_by_role("button", name="Mark all reviewed").count()
        field("Search alerts").fill("")
        click("Mark all reviewed")
        page.locator("dialog[open]").get_by_role(
            "button", name="Mark all reviewed"
        ).click()
        assert mode.input_value() == "discovery"
        assert not page.get_by_role("button", name="View new devices").count()
        assert groups.count() == 4 and switches.count() == 5
        mode.select_option("linked")
        assert groups.count() == 1 and switches.count() == 2
        updates = "calls.filter(c=>c.service==='set_alert'&&['review','filters'].includes(c.service_data.operation)).map(c=>c.service_data)"
        assert page.evaluate(updates) == [
            {"entry_id": "one", "operation": "review", "preview": "f1.r2"}
        ]
        click("Discovery filters")
        dlg = page.locator(".discovery-dialog")
        assert "Kept visible" in dlg.inner_text()
        assert field("Filter media players").is_checked()
        field("Filter media players").uncheck()
        days = field("Days unavailable")
        assert days.is_disabled()
        field("Hide unavailable sources after").check()
        for value in ("0", "366", "1.5"):
            days.fill(value)
            click("Save filters")
            assert dlg.is_visible()
        days.fill("14")
        scope = field("Exclude by")
        field("Cloud Hub").check()
        scope.select_option("devices")
        field("Cleaner · robot · Upstairs").check()
        scope.select_option("areas")
        field("Upstairs").check()
        scope.select_option("entities")
        assert dlg.locator(".discovery-results input").count() == 50
        click("Show more")
        assert dlg.locator(".discovery-results input").count() == 100
        # A newly discovered device changes the review token only. Retain the
        # scroll position, focus and input draft when source names refresh.
        fixture = field("Fixture 78")
        fixture.focus()
        scroll = dlg.locator(".discovery-results").evaluate("e=>e.scrollTop")
        page.evaluate("""() => {
          discovery.review_revision='r3';
          discovery.choices.entities[4].name="New label";
          discovery.hidden.media++;
          return tick();
        }""")
        assert "Media 250" in dlg.inner_text()
        assert fixture.evaluate("e=>e.matches(':focus')")
        assert dlg.locator(".discovery-results").evaluate("e=>e.scrollTop") == scroll
        field("Search exclusions").fill("sensor.home_449")
        assert dlg.locator(".discovery-results input").count() == 1
        field("Fixture 449").check()
        field("Search exclusions").focus()
        field("Search exclusions").evaluate("e => e.setSelectionRange(2, 8)")
        page.evaluate("""() => {
          discovery.choices.entities.pop();
          return tick();
        }""")
        assert field("Fixture 449").is_checked()
        assert "No longer listed" in dlg.inner_text()
        assert field("Search exclusions").input_value() == "sensor.home_449"
        assert field("Search exclusions").evaluate(
            "e=>e.matches(':focus') && e.selectionStart===2 && e.selectionEnd===8"
        )
        assert days.input_value() == "14" and scope.input_value() == "entities"
        click("Save filters")
        assert len(page.evaluate(updates)) == 1
        page.evaluate("""() => {
          discovery.choices.entities.push({id:"sensor.home_449",name:"Fixture 449"});
          return tick();
        }""")
        assert "No longer listed" not in dlg.inner_text()
        field("Search exclusions").fill("")
        field("Excluded only").check()
        assert dlg.locator(".discovery-results input").count() == 1
        assert field("Fixture 449").is_checked()
        size("discovery-filters")
        click("Save filters")
        committed = {
            "filter_media": False,
            "hide_unavailable": True,
            "unavailable_days": 14,
            "integrations": ["cloud_hub"],
            "devices": ["b"],
            "areas": ["up"],
            "entities": ["sensor.home_449"],
        }
        assert page.evaluate(updates)[-1] == {
            "operation": "filters",
            "entry_id": "one",
            "preview": "f1.r2s",
            "rule": committed,
        }
        click("Discovery filters")
        assert field("Cloud Hub").is_checked() and days.input_value() == "14"
        click("Reset")
        assert not field("Cloud Hub").is_checked() and days.input_value() == "7"
        click("Cancel")
        assert page.evaluate("discovery.settings") == committed
        click("Discovery filters")
        page.evaluate("""() => {
          discovery.filters_revision='other-browser';
          discovery.settings.areas.push('down');
          discovery.settings.unavailable_days=30;
        }""")
        click("Reset")
        click("Save filters")
        assert "Filters changed elsewhere" in dlg.locator(".rule-error").inner_text()
        assert not field("Cloud Hub").is_checked()
        assert days.input_value() == "7"
        click("Review changes")
        assert "30 days" in dlg.inner_text()
        assert days.input_value() == "7"
        scope.select_option("areas")
        assert field("Downstairs").is_checked() and not field("Upstairs").is_checked()
        assert page.evaluate("discovery.settings.areas") == ["up", "down"]
        assert len(page.evaluate(updates)) == 3
        size("review-conflict")
        click("Save filters")
        assert page.evaluate(updates)[-1]["preview"] == "other-browser.r3"
        assert page.evaluate("discovery.settings.areas") == ["down"]
        assert page.evaluate("JSON.stringify(rules)") == baseline
        dlg.wait_for(state="detached")
        page.evaluate("""() => {
          for(let i=0;i<60;i++){
            discovery.devices.push({id:'extra'+i,name:'Test '+i,integrations:['other'],new:true});
            rules.push({...defaults[0],id:'extra'+i,device_key:'extra'+i});
          }
          return tick();
        }""")
        click("View new devices")
        assert groups.count() == 30
        click("Show more devices · 30")
        assert groups.count() == 60
        field("Search alerts").fill("Test 59")
        assert groups.count() == 1
        field("Search alerts").fill("")
        click("Mark all reviewed")
        page.evaluate("discovery.review_revision='r4'")
        page.locator("dialog[open]").get_by_role(
            "button", name="Mark all reviewed"
        ).click()
        dlg_review = page.get_by_role("button", name="Mark all reviewed")
        page.locator("dialog").wait_for(state="detached")
        assert "No devices were marked" in page.locator(".alerts-ui").inner_text()
        assert dlg_review.is_disabled()
        page.evaluate("tick()")
        assert dlg_review.is_enabled()
        assert page.evaluate("discovery.devices.filter(d=>d.new).length") == 60
        assert len(page.evaluate(updates)) == 5
        page.evaluate("catalogue('ro')")
        click("Alerte")
        assert (
            "Reguli SMS activate 1 · Condiții de disponibilitate active 1"
            in info.inner_text()
        )
        click("Vezi dispozitivele noi")
        click("Filtre de descoperire")
        field("Exclude după").select_option("entities")
        assert field("Caută excluderi").is_visible()
        page.evaluate("discovery.filters_revision='other'")
        click("Salvează filtrele")
        assert "altă sesiune" in dlg.locator(".rule-error").inner_text()
        click("Verifică modificările")
        assert "Setările actuale" in dlg.inner_text()
        size("discovery-filters-ro")
        assert not page.evaluate("calls.some(c=>c.service==='send_sms')")
        assert not errors, errors
        page.evaluate("document.body.replaceChildren()")
        assert page.evaluate("timers.size+countdowns.size") == 0
        print(
            width,
            "Alerts UI passed including discovery, editors, filters, timing, countdown, cancellation, history and recipient changes without sending SMS",
        )
    except Exception:
        print(errors)
        if page.locator(".alerts-ui").count():
            print(page.locator(".alerts-ui").inner_text()[:750])
        raise
    finally:
        page.close()


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.environ.get("CHROMIUM_BIN"),
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    for width in (390, 320, 1280):
        scenario(browser, width)
    browser.close()
