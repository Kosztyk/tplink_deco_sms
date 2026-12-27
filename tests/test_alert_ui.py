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
  rules.push(...Array.from({length:110},(_,i)=>({severity:"unavailable",enabled:i===1,id:"test"+i,name:"Device "+i,custom:false,source:"floorplan",description:"Offline device",description_ro:"Dispozitiv indisponibil",active:i===2,acknowledged:i===2,missing:i<2,message:"Check device"})));
  init();
};
const g={entry_id:'one',title:'Demo',online:true,mailbox:true,recipient_configured:false,can_send:true,send_enabled:true,poll_inbox:true,external_automations:false,inbox_seconds:120};
const e={sms:'notify.alert',send_enabled:'switch.send',active_alerts:'sensor.active_alerts',last_sms_time:'sensor.last_sms_time'};
const mesh={available:false,counts:{},nodes:[],clients:[]};
let rules=['critical','warning','info'].map((severity,i)=>({severity,enabled:false,id:'demo'+i,name:['Smoke <img src=x />','Network test','Status test'][i],entity_id:'binary_sensor.smoke',condition:'equals',value:'on',hold_seconds:0,cooldown_minutes:15,custom:false,message:'Emergency'}));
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
   if(d.operation==='save'){const r={...d.rule,id:'custom1',enabled:false,custom:true};if(i<0)rules.push(r);else rules[i]=r}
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
   const response=structuredClone({rules,history,server_time:Date.now()/1000-7200});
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
  rules.push({id:"vacuum",name:"Robot offline",source:"floorplan",description:"Floorplan · vacuum.robot",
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
        assert page.get_by_text("Active", exact=True).is_visible()
        assert page.get_by_text("Acknowledged", exact=True).is_visible()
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
        assert not errors, errors
        page.evaluate("document.body.replaceChildren()")
        assert page.evaluate("timers.size+countdowns.size") == 0
        print(
            width,
            "Alerts UI passed including timing, countdown, cancellation, history and recipient changes without sending SMS",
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
