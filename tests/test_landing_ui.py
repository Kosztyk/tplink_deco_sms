"""Exercise the actual unit picker, including permissions and expired responses."""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
js = base / "custom_components/tplink_deco_sms/panel.js"
tag = re.search('const TAG = "([^"]+)"', js.read_text())[1]
mock = """
const log = [], units = [
  {id:"a", name:"Entrance",model:"X20-4G",master:true,online:true},
  {id:"b", name:"Patio",model:"Deco X20",master:false,online:false},
];
const gateways = [
  {entry_id:"first",title:"First gateway",online:true},
  {entry_id:"second",title:"Second gateway",online:true},
];
let slow=false,reply=null,reject=false,fail=false;
async function callWS(c){
  log.push(c.service || c.type);
  if (c.service==='list_gateways') return {response:{gateways}};
  if (c.service==='get_overview'){
    if(fail) throw Error("offline");
    const gateway=gateways.find(g=>g.entry_id===c.service_data.entry_id);
    const nodes=gateway===gateways[0]?units:[];
    return {response:{gateway,mobile:{},network:{},alerts:{},entities:{},
      mesh:{nodes:structuredClone(nodes),available:!!nodes.length,polling:!!nodes.length,counts:{},health:{},clients:[]}}};
  }
  if (c.type==='tplink_deco_sms/node_addresses'){
    if (reject || c.entry_id!=="first")throw Error("Unavailable");
    const value={addresses:{a:"02:00:00:00:00:AA",b:"invalid"}};
    return slow ? new Promise(resolve=>{reply=()=>resolve(value)}) : value;
  }
  throw Error("unexpected request");
}
function mount(ro=false,admin=true){
  const root=document.createElement("PANEL_TAG");
  root.hass={callWS,states:{},language:ro?"ro":"en",user:{id:"owner",is_admin:admin},themes:{darkMode:ro}};
  document.body.replaceChildren(root)
}
mount()
""".replace("PANEL_TAG", tag)


def run(browser, width, host_tag=tag):
    page = browser.new_page(viewport={"width": width, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda route: route.abort())
    page.set_default_timeout(4000)
    page.clock.install()
    page.set_content("<style>body{margin:0}</style>")
    page.add_script_tag(path=str(js))
    page.add_script_tag(content=mock.replace(tag, host_tag))
    cards = page.locator(".unit-card")
    toggle = page.get_by_role("switch")
    address = page.locator(".unit-address").first
    units = page.get_by_role("button", name="Deco units", exact=True)

    def layout():
        for selector in (
            "header",
            ".unit-stage",
            ".unit-grid",
            ".unit-card",
            ".unit-details",
            ".unit-footer",
        ):
            assert page.locator(selector).evaluate_all(
                "(els)=>els.every(el=>el.scrollWidth <= el.clientWidth+1)"
            ), (width, selector)

    try:
        page.get_by_role("heading", name="Deco units").wait_for()
        assert cards.count() == 2 and not page.locator(".bar").count()
        assert "Main Deco" in cards.first.inner_text()
        assert "Deco X20 · Satellite" in cards.last.inner_text()
        assert "Offline" in cards.last.inner_text()
        assert not toggle.is_checked()
        assert page.evaluate("log") == ["list_gateways", "get_overview"]
        assert page.locator("img").evaluate_all(
            "(imgs)=>Promise.all(imgs.map(el=>el.decode())).then(()=>imgs.every(el=>el.naturalWidth===960))"
        )
        layout()
        # The picker reflows before the smallest screen, never a horizontal scroller.
        assert (cards.first.bounding_box()["x"] == cards.last.bounding_box()["x"]) == (
            width <= 680
        )
        assert not address.text_content()
        toggle.check()
        assert address.inner_text() == "02:00:00:00:00:AA"
        assert page.locator(".unit-address").last.inner_text() == "MAC unavailable"
        page.clock.fast_forward(60001)
        assert not address.text_content() and not toggle.is_checked()
        page.evaluate("slow=true")
        toggle.check()
        toggle.uncheck()
        page.evaluate("reply()")
        assert not address.text_content()
        toggle.check()
        cards.last.focus()
        page.keyboard.press("Enter")
        page.locator(".chosen-node").wait_for()
        page.evaluate("reply();slow=false")
        assert "Patio" in page.locator(".cols .tile").first.inner_text()
        assert page.locator(".bar button").count() == 6
        units.click()
        cards.first.wait_for()
        assert not toggle.is_checked() and not address.text_content()
        page.evaluate("reject=true")
        toggle.click()
        page.get_by_text("Could not read node addresses.").wait_for()
        assert not toggle.is_checked()
        page.locator("header select").select_option("second")
        page.get_by_text("Mesh monitoring is paused.", exact=False).wait_for()
        assert cards.count() == 1 and not toggle.count()
        cards.first.click()
        page.get_by_text("Network overview", exact=True).wait_for()
        assert page.locator(".bar button").count() == 6
        units.click()
        page.locator("header select").select_option("first")
        page.locator(".unit-card.main-unit").wait_for()
        page.evaluate(
            "units[0].name='<img src=x onerror=alert(1)>';units[1].online=true;mount(true)"
        )
        page.get_by_role("heading", name="Unități Deco").wait_for()
        assert "Arată adresele MAC" in page.locator(".unit-switch").inner_text()
        assert page.locator(".units.dark").count() == 1
        assert "<img" in cards.first.inner_text() and page.locator("img").count() == 2
        layout()
        page.evaluate("units[0].name='Changed name';units[1].online=false")
        page.clock.fast_forward(30001)
        page.get_by_text("Changed name").wait_for()
        assert "Offline" in cards.last.inner_text()
        page.evaluate("fail=true;mount()")
        page.locator(".unit-stage .center button").first.wait_for()
        page.evaluate("fail=false")
        page.locator(".unit-stage .center button").first.click()
        cards.first.wait_for()
        calls = page.evaluate("log.slice()")
        assert set(calls) == {
            "list_gateways",
            "get_overview",
            "tplink_deco_sms/node_addresses",
        }, calls
        page.evaluate("mount(false,false)")
        page.get_by_text("Administrator access required.").wait_for()
        assert not cards.count() and page.evaluate("log") == calls
        assert not errors, errors
        print(
            width,
            host_tag,
            "PASS · units, status, artwork, MAC privacy, gateway fallback, EN/RO, admin access",
        )
    finally:
        page.close()


with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.environ.get("CHROMIUM_BIN"),
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    for width in (1440, 768, 390, 320):
        run(browser, width)
    # Older installs can serve the current script under the previous panel name.
    run(browser, 390, "tplink-deco-sms-panel-v012")
    run(browser, 390, "tplink-deco-sms-panel-v017")
    browser.close()
