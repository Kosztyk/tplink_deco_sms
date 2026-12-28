"""Offline DOM checks. Everything including the service bus is a local fixture."""

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
panel_js = base / "custom_components/tplink_deco_sms/panel.js"
tag = re.search('const TAG = "([^"]+)"', panel_js.read_text())[1]
mock = """
window.controls=true;window.enabled=true;window.calls=[];window.bp={};window.missing=false;
const gateway=()=>({entry_id:"demo",title:"Deco X20-4G",send_enabled:enabled,can_send:enabled,mailbox:true,mailbox_actions:true,unread_messages:1,poll_inbox:true,interval:300,online:true,recipient_configured:false,router_controls:controls});
const data={
 router:{dhcp_leases:82,dhcp_reservations:4,guest_open:true,guest_isolation:true,quality:'optimal',led_mode:'night',band2_4_width:20,band2_4_channel:11,fast_roaming:true,web_protection:true,auto_update:true,update_available:false,security_incidents:1,last_test_download:128000,router_observed:'2026-12-27T00:30:00Z'},
 router_units:{band2_4_width:'MHz',last_test_download:'kbit/s'},
 router_health:{router_state:'partial',router_checked:1800000000,firmware_checked:1799999700,firmware_cached:true,router_cached_fields:['dhcp_leases']},
 network:{cpu:15.8,memory:68.3,operation_mode:'router',client_health:'ok'},
 alerts:{active_alerts:0,enabled_alerts:2,missing_alerts:0},
 mobile:{active_uplink:'ethernet',data_remaining:77531200,data_used_percent:1.41,rsrp:-82.5,rsrq:-10,snr:11.2,lte_band:'B3',last_sms_result:'failed',last_sms_reason:'Modem busy',ethernet_wan:'enabled',cellular_wan:'stand_by',operator:"Demo SIM",sim_status:"ready",signal_strength:100,cellular_backup_enabled:true,network_type:'lte',mobile_data:true,unread_messages:1,roaming_status:false,data_roaming:true,data_usage:1112000,data_allowance:78643200,downlink_rate:0,uplink_rate:0,backup_status:'ok',inbox_status:'ok',modem_status:'ok',sms_status:'ok',data_status:'ok'},
 mesh:{available:true,source:'standalone',watch:{},watched:{},health:{nodes_status:'ok',clients_status:'ok',nodes_ms:45,clients_ms:102,nodes_success:1800000000,clients_success:1800000000,nodes_timeouts:0,clients_timeouts:1},down:null,up:null,guest_wifi:true,main_wifi:true,reported:91,
 web:{status:'partial',performance:'no_data',traffic:'ok',checked:1799999900},
 resources_source:'resource_stats',
 speed_comparison:{rows:38,matched:38,missing:48,extra:0},
 traffic_coverage:{clients:86,down:39,up:30,both:30,partial:9,missing:47,client_list_down:1,client_list_up:1,speed_table_down:37,speed_table_up:29,web_down:1,web_up:0},
 coverage:{gap:5,nodes:[{name:"Lab",reported:76,tracked:71},{name:"Office",reported:15,tracked:15}],links:{band2_4:4,wired:1},networks:{main:5}},
 counts:{band2_4_clients:42,band5_clients:10,online_nodes:2,node_count:2,tracked_clients:86,main_clients:81,guest_clients:5,wired_clients:34},
 nodes:[{name:"Lab",master:true,online:true,internet:true,model:"X20-4G",firmware:"1.1.5 Build 20231227 Rel. 68321",clients:76,up:6,down:68.2},
 {name:"Office",model:"X20",online:true,internet:true,backhaul:"Ethernet",firmware:"1.3.0 Build 20250912 Rel. 56370",clients:15,up:1.25,down:18.05}],
 clients:Array.from({length:86},(_,i)=>({id:'test'+i,priority_remaining:3600,isolation:false,tx_rate:300,name:i==0?"<img onerror=alert(1)>":i==3?"Test device":"Device "+i,node:i%2?"Lab":"Office",network:i>80?"guest":"main",link:i>=34?"band2_4":"wired",
    up:i<30?0:null,down:i<39?2:null,down_source:i===3?'web':i<38?'speed_table':i===38?'client_list':null,up_source:i===3?'client_list':i<30?'speed_table':null}))},
 client_entities:{test3:{down:"sensor.device_down",up:"sensor.device_up"}},
 entities:{security_incidents:"sensor.incidents",cpu:"sensor.cpu",memory:"sensor.memory",tracked_clients:"sensor.clients",rsrp:"sensor.rsrp",rsrq:"sensor.rsrq",snr:"sensor.snr",signal_strength:"sensor.signal",sms:"notify.deco_sms",send_enabled:"switch.allow",refresh:"button.refresh"}};
const hass={language:'en',user:{id:"admin",is_admin:true},states:{"sensor.signal":{attributes:{unit_of_measurement:"%"}}},
 async callWS(c){calls.push(c);
 if(c.type==='blueprint/list')return bp;
 if(c.type==='blueprint/save'){if(c.allow_override||bp[c.path])throw Error();bp[c.path]={ok:true};return {}}
 if(c.type==='history/history_during_period')return Object.fromEntries(c.entity_ids.map(key=>[key,[{lu:Date.now()/1000-86500,s:"25"},{lu:Date.now()/1000-3600,s:"31"},...(c.no_attributes?[]:[{lu:Date.now()/1000-2000,s:"999",a:{cached:true}}]),{lu:Date.now()/1000-1000,s:"30"}]]));
 if(c.type==='tplink_deco_sms/watch') {
   if(c.client_id!=="test3")throw Error("wrong device");
   data.mesh.watch=c.enabled?{test3:"Test device"}:{};
   data.mesh.watched=c.enabled?{test3:{online:true,last_seen:1800000000}}:{};
   return {monitored:c.enabled};
 }
 if(c.domain==="switch"){enabled=c.service==="turn_on";return {}}
 if(c.domain==="button")return {};
 const results={list_alerts:{rules:[],history:[]},
 list_gateways:{gateways:[gateway()]},get_overview:{...data,gateway:gateway(),mesh:missing?{available:false,nodes:[],counts:{}}:data.mesh},
 mailbox_action:{status:"verified",unread_messages:0,affected:1},
 get_sms:{messages:[{unread:true,content:"Test only <img src=x onerror=alert(1)>",from:"+12025550144",id:2,to:"+12025550140",time:1760020000}],more:false},
 send_sms:{id:3,status:"sending"},send_status:{id:3,status:"sent",saved:true},
 router_info:{bands:[{ssid:"Home Wi-Fi",guest_ssid:"Guest",band:"band2_4",main:true,guest:true,guest_control:true}],led:true,led_control:true,night:true,quality:'optimizable',web_protection:true,blocked:0,qos:true,qos_down:512000},
 client_controls:{clients:[{name:'Living room radio',suffix:'19:F2',ref:'reference',priority:false,blocked:false}]},
 router_command:{status:"verified"}
 };
 if(!results[c.service])throw Error("unexpected request");
 return {response:results[c.service]}
 }};
window.init=(admin,language)=>{document.body.replaceChildren();let root=document.createElement("PANEL_TAG");root.hass={...hass,user:{...hass.user,is_admin:admin},language};document.body.appendChild(root)};
init(true,"en")
""".replace("PANEL_TAG", tag)
with sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.environ.get("CHROMIUM_BIN"),
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    for width, height in [(390, 844), (1280, 920), (320, 620)]:
        page = browser.new_page(viewport={"width": width, "height": height})
        page.set_default_timeout(2500)
        errors = []
        page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
        page.route("**/*", lambda route: route.abort())
        page.set_content("<style>body{margin:0;font:15px Arial}</style>")
        page.add_script_tag(path=str(panel_js))
        page.add_script_tag(content=mock)

        def snap(key, page=page, width=width, errors=errors):
            if os.environ.get("DECO_SCREEN"):
                page.screenshot(path=f"/tmp/deco-{width}-{key}.png")
            assert not errors, errors
            bad = page.evaluate(
                """()=>[...document.body.firstChild.shadowRoot.querySelectorAll('.wrap,.hub,.bar,.card,.inside,.tile,.banner,.locked,.actions,nav')].filter(e=>e.clientWidth>0&&e.scrollWidth-e.clientWidth>2).map(e=>[e.className,e.scrollWidth,e.clientWidth])"""
            )
            assert not bad, (key, bad)

        def click(title, page=page):
            page.get_by_role("button", name=title, exact=True).first.click()

        def count(service, page=page):
            return page.evaluate(
                "(name)=>calls.filter(c=>c.service===name).length", service
            )

        page.locator(".unit-card").first.click()
        page.get_by_text("Network overview").wait_for()
        assert count("get_sms") == count("router_info") == count("send_sms") == 0
        page.get_by_text("Polling health", exact=True).wait_for()
        page.get_by_text("30 / 86", exact=True).wait_for()
        page.get_by_text("Web diagnostics", exact=True).wait_for()
        page.get_by_text("Deco statistics", exact=True).wait_for()
        assert page.locator(".chart").count() == 2
        # Held samples split the plot and cannot distort its range.
        assert page.locator(".chart path").first.get_attribute("d").count("M") == 2
        assert "999" not in page.locator(".chart").first.get_attribute("aria-label")
        assert page.locator("time.cached").count() == 0
        snap("home")
        click("New message")
        snap("new")
        page.locator("input").fill("+12025550144")
        page.locator("textarea").fill("á" * 71)
        assert page.get_by_role("button", name="Review SMS").is_disabled()
        page.locator("textarea").fill("Smoke test")
        click("Review SMS")
        snap("review")
        assert count("send_sms") == 0
        click("Send SMS")
        click("Check status")
        page.get_by_text("Modem reports sent").wait_for()
        assert count("send_sms") == count("send_status") == 1
        click("Done")
        click("SMS")
        snap("sms")
        assert count("mailbox_action") == 0
        page.get_by_text("Test only", exact=False).first.click()
        assert count("mailbox_action") == 1
        assert page.locator(".message .dot").count() == 0
        assert page.locator("nav .badge").count() == 0
        click("Reply")
        assert page.locator("input").input_value() == "+12025550144"
        assert page.locator("img").count() == 0
        click("Cancel")
        if width <= 780:
            click("Back")
        click("Sent")
        click("Clients")
        snap("clients")
        page.get_by_text("38 / 86", exact=True).wait_for()
        assert page.locator(".meters progress").evaluate_all(
            "(nodes)=>nodes.map(n=>[n.value,n.max])"
        ) == [[39, 86], [30, 86]]
        page.get_by_text("Traffic sources", exact=True).click()
        assert page.locator(".traffic table tbody td").all_text_contents() == [
            "1",
            "1",
            "37",
            "29",
            "1",
            "0",
        ]
        assert page.locator(".traffic .line b").all_text_contents() == ["30", "9", "47"]
        snap("traffic")
        page.get_by_text("Traffic sources", exact=True).click()
        assert page.get_by_text("71 of 76 tracked", exact=True).is_visible()
        assert page.get_by_text(
            "Main × 5 · 2.4 GHz × 4 · Ethernet × 1", exact=True
        ).is_visible()
        page.get_by_role("searchbox").fill("test device")
        assert page.locator(".device").count() == 1
        page.locator(".device summary").first.click()
        page.locator(".device").get_by_text("Deco web interface", exact=True).wait_for()
        page.locator(".device").get_by_text("Client list", exact=True).wait_for()
        page.get_by_text("↑ 0 kB/s", exact=True).wait_for()
        page.get_by_text("300 Mbit/s", exact=True).wait_for()
        page.get_by_text("60 min", exact=True).wait_for()
        click("Monitor device")
        page.locator("dialog").get_by_role("button", name="Monitor device").click()
        page.get_by_text("Device history · 24 h", exact=True).click()
        page.locator(".details .chart").first.wait_for()
        assert page.locator(".details .chart").count() == 2
        assert (
            page.locator(".details .chart path").first.get_attribute("d").count("M")
            == 2
        )
        snap("monitored")
        click("Stop monitoring")
        page.locator("dialog").get_by_role("button", name="Stop monitoring").click()
        page.get_by_text("Device history · 24 h", exact=True).wait_for(state="hidden")
        assert count("send_sms") == 1 and count("router_command") == 0
        page.get_by_role("searchbox").fill("")
        page.get_by_label("Connection", exact=True).select_option("guest")
        assert page.locator(".device").count() == 5
        page.evaluate("""()=>{window.savedMesh=structuredClone(data.mesh); data.mesh.reported=null;
                       data.mesh.coverage=null;data.mesh.speed_comparison={rows:84,matched:83,missing:3,extra:1}}""")
        click("Overview")
        click("Clients")
        page.get_by_text("83 / 86", exact=True).wait_for()
        assert page.get_by_text("The total comes from", exact=False).count() == 1
        assert page.get_by_text("Nodes reported", exact=False).count() == 0
        page.evaluate("""()=>{data.mesh.health.clients_status="timeout";data.mesh.counts={};data.mesh.speed_comparison=null;
          data.mesh.last_client_sample={time:1800000000,total:86};data.mesh.retry_at=1800000060;
          data.network.client_health="incomplete"}""")
        click("Overview")
        page.get_by_text("Client list timed out", exact=True).wait_for()
        click("Clients")
        page.get_by_text("Last complete count · 86", exact=False).wait_for()
        page.get_by_text("Automatic recheck", exact=False).wait_for()
        assert page.locator(".device").count() == 0
        assert page.locator(".traffic").count() == 0
        assert page.get_by_role("searchbox").count() == 0
        assert page.get_by_text("No matching devices.", exact=True).count() == 0
        snap("timeout")
        page.evaluate("""()=>{data.mesh=window.savedMesh;data.network.client_health="ok";
          Object.assign(data.mobile,{uplink_source:'wan_link',wan_link_status:'plugged',wan_link_ipv4:'online'})}""")
        click("Cellular")
        page.get_by_text("Wired WAN and main Deco", exact=True).wait_for()
        snap("mobile")
        assert page.get_by_text("Active uplink", exact=True).is_visible()
        assert page.get_by_text("Ethernet", exact=True).first.is_visible()
        assert page.locator(".chart").count() == 4
        page.get_by_text("Modem busy", exact=True).wait_for()
        assert page.locator("progress").count() == 1
        click("Router")
        page.get_by_text("DHCP leases", exact=True).wait_for()
        page.get_by_text("82 · Cached", exact=True).wait_for()
        page.get_by_text("No · Cached", exact=True).wait_for()
        checks = page.locator(".tile").filter(has_text="Diagnostic checks")
        assert checks.locator(".line b").all_text_contents() == page.evaluate(
            """()=>{const p=document.body.firstChild;
            return ["Partial",p.date(1800000000,true),"Cached",p.date(1799999700,true),
                "Partial",p.date(1799999900,true)]}"""
        )
        assert checks.locator(".web-checks tbody td").all_text_contents() == [
            "No data",
            "—",
            "Available",
            "—",
        ]
        page.get_by_text(
            "Guests can connect without a password.", exact=True
        ).wait_for()
        page.get_by_text("20 MHz", exact=True).wait_for()
        assert page.locator(".chart").count() == 1
        snap("router")
        click("Read router details")
        snap("details")
        click("Turn LEDs off")
        click("Cancel")
        assert count("router_command") == 0
        click("Load manageable clients")
        click("Prioritize 1 h")
        click("Confirm change")
        assert count("router_command") == 1
        click("Alerts")
        snap("alerts")
        page.get_by_text("Automation blueprints", exact=True).first.click()
        for _ in range(3):
            click("Install")
        assert page.get_by_text("Installed", exact=True).count() == 3
        click("Disable sending")
        page.locator("dialog").get_by_text("Disable sending", exact=True).last.click()
        assert (
            page.get_by_role("button", name="Enable sending", exact=True).count() == 1
        )
        click("SMS")
        assert page.get_by_role("button", name="New message", exact=True).is_disabled()
        click("SMS settings")
        click("Enable sending")
        page.locator("dialog").get_by_role("button", name="Allow sending SMS").click()
        assert page.get_by_role("button", name="New message", exact=True).is_enabled()
        assert count("send_sms") == 1
        page.evaluate("()=>{missing=true;controls=false;init(true,'en')}")
        page.locator(".unit-card").first.click()
        snap("missing")
        click("Router")
        click("Read router details")
        assert page.get_by_text("Turn LEDs off").count() == 0
        page.evaluate("""()=>{missing=false;data.mesh.web={status:'partial',checked:1800000000,
          login:'reused',login_ms:0,performance:'ok',performance_ms:235.21,
          traffic:'timeout',traffic_ms:22008.22,traffic_timeout_stage:'headers',
          traffic_connect_timeout_seconds:15,traffic_timeout_seconds:22,traffic_limit_seconds:25,
          satellites:'router_error',satellites_code:12,satellites_ms:1220,
          satellites_checked:1800000120};init(true,'en')}""")
        page.locator(".unit-card").first.click()
        page.get_by_text("Satellite web access", exact=True).wait_for()
        click("Router")
        table = page.get_by_role("table", name="Web checks")
        table.wait_for()
        assert table.locator("tbody td").all_text_contents() == [
            "Reused",
            "0 ms",
            "Available",
            "235 ms",
            "Timed out",
            "22.01 s",
            "Router error · 12",
            "1.22 s",
        ]
        assert table.locator(".warn").count() == 2
        page.get_by_text(
            "Traffic limits · Connect and send up to 15 s each · 22 s per read wait · 25 s total per request",
            exact=True,
        ).wait_for()
        page.get_by_text(
            "The client traffic check timed out while waiting for response headers. "
            "Native readings are preserved. The next eligible poll will check for missing rates.",
            exact=True,
        ).wait_for()
        checks.get_by_text("Last main Deco check", exact=True).wait_for()
        checks.get_by_text("Last satellite check", exact=True).wait_for()
        assert checks.locator(".line b").last.inner_text() == page.evaluate(
            "()=>document.body.firstChild.date(1800000120,true)"
        )
        table.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("web-timeout")
        page.evaluate("()=>init(true,'ro')")
        page.locator(".unit-card").first.click()
        click("Router")
        page.get_by_text(
            "Verificarea traficului clienților a expirat în așteptarea antetelor răspunsului. "
            "Valorile citite direct de la Deco se păstrează. Vitezele lipsă vor fi verificate la următoarea interogare eligibilă.",
            exact=True,
        ).wait_for()
        page.get_by_text(
            "Limite pentru trafic · Conectare și trimitere de cel mult 15 s fiecare · 22 s la fiecare citire · 25 s în total pe cerere",
            exact=True,
        ).wait_for()
        snap("web-timeout-ro")
        # Older diagnostics have no stage or separate connection limit.
        page.evaluate("""()=>{Object.assign(data.mesh.web,{traffic_timeout_stage:undefined,
          traffic_connect_timeout_seconds:undefined,traffic_ms:15008.22,
          traffic_timeout_seconds:15,traffic_limit_seconds:18});init(true,'en')}""")
        page.locator(".unit-card").first.click()
        click("Router")
        page.get_by_text(
            "Traffic limits · 15 s per read wait · 18 s total per request", exact=True
        ).wait_for()
        page.get_by_text("The client traffic check timed out.", exact=False).wait_for()
        page.evaluate("""()=>{Object.assign(data.mesh.web,{login:'ok',login_ms:1380,
          traffic:'http_error',traffic_code:503,traffic_ms:1970,satellites:'no_data',
          satellites_code:'private payload',satellites_ms:undefined});init(true,'ro')}""")
        page.locator(".unit-card").first.click()
        click("Router")
        table = page.get_by_role("table", name="Verificări web")
        table.wait_for()
        assert table.locator("tbody td").all_text_contents() == [
            "Autentificată",
            "1,38 s",
            "Disponibil",
            "235 ms",
            "HTTP 503",
            "1,97 s",
            "Fără date",
            "—",
        ]
        page.get_by_text("Citirea performanței a reușit.", exact=False).wait_for()
        page.get_by_text("Limite pentru trafic", exact=False).wait_for()
        assert page.get_by_text("private payload", exact=False).count() == 0
        table.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("web-error-ro")
        page.evaluate("""()=>{data.mesh.web={status:'off',satellites:'address_changed',
          satellites_checked:1800000120};init(true,'en')}""")
        page.locator(".unit-card").first.click()
        page.get_by_text("Address changed", exact=True).wait_for()
        click("Router")
        page.get_by_text("Last satellite check", exact=True).wait_for()
        page.get_by_text("Check the satellite’s address", exact=False).wait_for()
        assert page.get_by_text("Last main Deco check", exact=True).count() == 0
        assert (
            page.get_by_text("To enable read-only web checks", exact=False).count() == 0
        )
        assert page.locator(".web-checks tbody tr").count() == 1
        assert page.locator(".web-checks tbody td").all_text_contents() == [
            "Address changed",
            "—",
        ]
        page.locator(".web-checks").evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("satellite-only")
        page.evaluate("""()=>{data.mesh.web={status:'ok',performance:'ok',traffic:'ok',
          satellites:'certificate_changed',satellites_checked:1800000120};init(true,'ro')}""")
        page.locator(".unit-card").first.click()
        click("Router")
        page.get_by_text("Ultima verificare a satelitului", exact=True).wait_for()
        page.get_by_text(
            "Verifică adresa și certificatul satelitului", exact=False
        ).wait_for()
        assert (
            page.get_by_text(
                "Verifică amprenta noului certificat al routerului", exact=False
            ).count()
            == 0
        )
        snap("satellite-certificate")
        page.evaluate("""()=>{missing=false;data.mesh.web={status:'certificate_changed',checked:1800000000,
          performance:'unavailable',traffic:'skipped'}; data.router_health.router_cached_fields=['guest_open'];
          init(true,'ro')}""")
        page.locator(".unit-card").first.click()
        page.get_by_text("Certificatul s-a schimbat", exact=True).wait_for()
        snap("ro")
        click("Clienți")
        page.get_by_text("Surse de trafic", exact=True).click()
        page.locator(".traffic").get_by_text(
            "Interfața web Deco", exact=True
        ).wait_for()
        snap("traffic-ro")
        click("Router")
        page.get_by_text("Ultima verificare firmware", exact=True).wait_for()
        page.get_by_text("Nu · Din cache", exact=True).wait_for()
        page.get_by_text("La ultima citire, oaspeții", exact=False).wait_for()
        page.get_by_text("Certificatul s-a schimbat", exact=True).wait_for()
        page.get_by_text("Verifică amprenta", exact=False).wait_for()
        snap("router-ro")
        page.evaluate("""()=>{data.mesh.web={status:'off'};
          data.router_health={router_state:'fresh',firmware_cached:false,
          router_checked:1800000000,firmware_checked:1800000000,router_cached_fields:null};
          init(true,'en')}""")
        page.locator(".unit-card").first.click()
        click("Router")
        page.get_by_text("To enable read-only web checks", exact=False).wait_for()
        assert page.get_by_text("Last web check", exact=True).count() == 0
        assert page.locator(".web-checks").count() == 0
        assert page.get_by_text("Cached", exact=False).count() == 0
        snap("web-off")

        # A cached zero is a reading. Timestamps refer to the measurement, not the retry.
        page.evaluate("""()=>{
          const w=data.mesh;
          w.down=0; w.cached={cpu:1800000001,down:1800000002};
          Object.assign(w.nodes[1],{cpu:17,memory:63,cached:{memory:1800000003,up:1800000004}});
          Object.assign(w.clients[38],{up:0,cached:{up:1800000005}});
          w.traffic_coverage.cached_clients=1;
          w.web={status:'partial',login:'reused',performance:'timeout',performance_ms:10004,
            performance_timeout_seconds:10,traffic:'ok',traffic_ms:670,
            recovery:'ok',recovery_phase:'traffic',recovery_ms:850,recovery_trigger_code:-1,
            satellites:'auth_failed',satellite_login:'reused',satellite_login_ms:0,
            satellite_performance:'auth_failed',satellite_performance_ms:2170,
            satellite_recovery:'auth_failed',satellite_recovery_ms:2100,
            satellite_recovery_phase:'performance',satellite_recovery_trigger_code:-1};
          init(true,'en')}""")
        page.locator(".unit-card").first.click()
        page.get_by_text("Clients with cached rates", exact=True).wait_for()
        stamps = page.locator("time.cached")
        assert stamps.evaluate_all(
            "(nodes)=>nodes.map(n=>Date.parse(n.dateTime)/1000).sort()"
        ) == [1800000001, 1800000002, 1800000003, 1800000004]
        assert all(t.startswith("Cached · ") for t in stamps.all_text_contents())
        assert (
            page.locator(".metrics strong:has(time.cached)")
            .inner_text()
            .startswith("15.8%")
        )
        assert (
            page.locator(".tile")
            .filter(has_text="Mesh network")
            .locator(".line b:has(time.cached)")
            .inner_text()
            .startswith("0 kB/s")
        )
        office = page.locator(".tile").filter(has_text="Office")
        assert [
            s.split("Cached")[0]
            for s in office.locator("b:has(time.cached)").all_text_contents()
        ] == [
            "1.3 kB/s",
            "63%",
        ]
        office.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("cache-home")

        click("Clients")
        traffic = page.locator(".traffic")
        assert traffic.locator(".meters progress").evaluate_all(
            "(nodes)=>nodes.map(n=>[n.value,n.max])"
        ) == [[39, 86], [30, 86]]
        assert traffic.locator("> .line b").inner_text() == "1"
        traffic.get_by_text("Traffic sources", exact=True).click()
        assert traffic.locator("details .line b").all_text_contents() == [
            "30",
            "9",
            "47",
        ]
        traffic.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("cache-coverage")
        device = page.locator(".device").nth(38)
        assert (
            device.locator("small:has(time.cached)").inner_text().startswith("↑ 0 kB/s")
        )
        device.locator("summary").click()
        assert device.locator("details time.cached").is_visible()
        assert device.locator("time.cached").evaluate_all(
            "(nodes)=>nodes.map(n=>Date.parse(n.dateTime)/1000)"
        ) == [1800000005, 1800000005]
        device.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("cache-device")

        click("Router")
        table = page.locator(".web-checks")
        page.get_by_text("CPU/RAM timeout · 10 s", exact=True).wait_for()
        assert table.locator("tr").filter(
            has_text="Session recovery · Client traffic (−1)"
        ).locator("td").all_text_contents() == ["Restored", "850 ms"]
        assert table.get_by_text("Reused", exact=True).count() == 2
        assert table.locator("tr").filter(has_text="Satellite CPU/RAM").locator(
            "td"
        ).all_text_contents() == [
            "Authentication failed",
            "2.17 s",
        ]
        satellite = table.locator("tr").filter(
            has_text="Satellite session recovery · CPU/RAM (−1)"
        )
        assert satellite.locator(".warn").inner_text() == "Authentication failed"
        page.get_by_text("Client traffic was read successfully", exact=False).wait_for()
        table.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("web-recovery")

        page.evaluate("""()=>{Object.assign(data.mesh.web,{
          recovery_phase:'performance',satellite_recovery:'ok',satellites:'ok',
          satellite_performance:'ok',performance:'ok',status:'ok'
        });init(true,'ro')}""")
        page.locator(".unit-card").first.click()
        page.get_by_text("Clienți cu viteze memorate", exact=True).wait_for()
        assert stamps.count() == 4
        assert all(t.startswith("Memorat · ") for t in stamps.all_text_contents())
        click("Clienți")
        traffic.get_by_text("Clienți cu viteze memorate", exact=True).wait_for()
        device.locator("summary").click()
        assert (
            device.locator("details time.cached").inner_text().startswith("Memorat · ")
        )
        device.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("cache-device-ro")
        click("Router")
        page.get_by_text("Timp limită CPU/RAM · 10 s", exact=True).wait_for()
        assert table.locator("tr").filter(
            has_text="Refacere sesiune · CPU/RAM"
        ).locator("td").all_text_contents() == ["Refăcută", "850 ms"]
        assert table.locator("tr").filter(has_text="Refacere sesiune satelit").locator(
            "td"
        ).all_text_contents() == ["Refăcută", "2,1 s"]
        table.evaluate("el=>el.scrollIntoView({block:'center'})")
        snap("web-recovery-ro")
        page.evaluate("()=>init(false,'en')")
        page.get_by_text("Administrator access required.").wait_for()
        assert not errors, errors
        print(
            width,
            "PASS · navigation, messages, alerts, privacy, cached readings and session recovery",
        )
        page.close()
    browser.close()
