"""Offline browser scenarios for SMS mailbox controls on phone and desktop."""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
js = base / "custom_components/tplink_deco_sms/panel.js"
tag = re.search('const TAG = "([^"]+)"', js.read_text())[1]
mock = """
window.calls=[];window.supported=true;window.fail=false;
let inbox=[2,1],sent=[3];
const gateway=()=>({entry_id:"demo",title:"Deco",can_send:false,send_enabled:false,online:true,mailbox:true,mailbox_actions:supported,unread_messages:inbox.length,poll_inbox:true});
const mesh={available:false,counts:{},nodes:[],clients:[]};
async function callWS(c){
 const d=c.service_data, s=c.service;
 if(s==="list_gateways")return {response:{gateways:[gateway()]}};
 if(s==="get_overview")return {response:{gateway:gateway(),mobile:{},entities:{},mesh}};
 if(s==="get_sms"){
   const box=d.box==='inbox', ids=box?(d.from_id?[1]:[2]):sent;
   const messages=ids.map(id=>({id,from:'Demo',to:'Demo',content:'Fixture '+id,unread:box&&inbox.includes(id),time:12000+id}));
   return {response:{messages,more:box&&!d.from_id}}
 }
 calls.push(c);
 if(s!=="mailbox_action")throw Error("unexpected request");
 if(fail)return {response:{status:"unknown",unread_messages:null,affected:0}};
 if(d.command==="read")inbox=inbox.filter(x=>x!==d.message_id);
 if(d.command==="read_all")inbox=[];
 if(d.command==="delete")sent=[];
 return {response:{status:"verified",unread_messages:inbox.length,affected:1}}
}
window.init=(language='en')=>{document.body.replaceChildren();let root=document.createElement('PANEL_TAG');root.hass={callWS,states:{},user:{id:"owner",is_admin:true},language};document.body.appendChild(root)};
init();
""".replace("PANEL_TAG", tag)


def scenario(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 680})
    page.set_default_timeout(2800)
    page.route("**/*", lambda route: route.abort())
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_content("<style>body{margin:0;font:15px Arial}</style>")
    page.add_script_tag(path=str(js))
    page.add_script_tag(content=mock)

    def click(label):
        page.get_by_role("button", name=label, exact=True).first.click()

    def confirm(label):
        page.locator("dialog").get_by_role("button", name=label, exact=True).click()

    def writes():
        assert page.evaluate("calls.every(c=>c.service==='mailbox_action')")
        return page.evaluate("calls.map(c=>c.service_data)")

    def back():
        if width <= 780:
            click("Back")

    def check_layout(label):
        if os.environ.get("DECO_SCREEN"):
            page.screenshot(path=f"/tmp/deco-mail-{width}-{label}.png")
        assert page.evaluate(
            "()=>[...document.body.firstChild.shadowRoot.querySelectorAll('main,nav,.card,.sheet,.actions,.message,dialog')].every(e=>e.clientWidth===0||e.scrollWidth<=e.clientWidth+2)"
        )
        assert not errors, errors

    page.locator(".unit-card").first.click()
    click("SMS")
    check_layout("inbox")
    click("Older")
    assert writes() == []
    assert page.locator("nav .badge").inner_text() == "2"
    page.locator(".message").click()
    check_layout("read")
    assert writes() == [
        {
            "entry_id": "demo",
            "command": "read",
            "box": "inbox",
            "confirm": True,
            "message_id": 1,
            "timestamp": 12001,
            "from_id": 2,
        }
    ]
    back()
    assert page.locator(".message .dot").count() == 0
    assert page.locator("nav .badge").inner_text() == "1"
    page.locator(".message").click()
    back()
    click("Newer")
    click("Mark all as read")
    confirm("Cancel")
    assert len(writes()) == 1
    click("Mark all as read")
    confirm("Mark all as read")
    assert len(writes()) == 2
    assert writes()[-1] == {
        "entry_id": "demo",
        "command": "read_all",
        "box": "inbox",
        "confirm": True,
    }
    assert page.locator(".message .dot").count() == 0
    assert page.locator("nav .badge").count() == 0
    click("Sent")
    page.locator(".message").click()
    click("Delete SMS")
    check_layout("delete")
    confirm("Cancel")
    assert len(writes()) == 2
    click("Delete SMS")
    confirm("Delete SMS")
    assert writes()[-1] == {
        "entry_id": "demo",
        "command": "delete",
        "box": "outbox",
        "confirm": True,
        "message_id": 3,
        "timestamp": 12003,
    }
    assert len(writes()) == 3
    page.get_by_text("No messages here").wait_for()
    page.evaluate("()=>{fail=true;inbox=[2];init()}")
    page.locator(".unit-card").first.click()
    click("SMS")
    page.locator(".message").click()
    page.get_by_text("Deco could not confirm", exact=False).wait_for()
    back()
    assert page.locator(".message .dot").count() == 1
    assert page.locator("nav .badge").inner_text() == "1"
    page.locator(".message").click()
    assert len(writes()) == 4
    page.evaluate("()=>{supported=false;init()}")
    page.locator(".unit-card").first.click()
    click("SMS")
    assert page.get_by_text("Mark all as read", exact=True).count() == 0
    page.locator(".message").click()
    assert page.get_by_text("Delete SMS", exact=True).count() == 0
    assert len(writes()) == 4
    page.evaluate("()=>{supported=true;init('ro')}")
    page.locator(".unit-card").first.click()
    click("SMS")
    click("Marchează toate ca citite")
    check_layout("confirm-ro")
    assert len(writes()) == 4
    page.close()
    print(
        width,
        "PASS · acknowledgement, stale response, cursor, mark all, cancellation, single deletion, read-only fallback",
    )


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.environ.get("CHROMIUM_BIN"),
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    for width in [390, 1280, 320]:
        scenario(browser, width)
    browser.close()
