/* TP-Link Deco SMS. Private data lives only in this connected panel. */
(() => {
  const TAG = "tplink-deco-sms-panel-v018";
  if (customElements.get(TAG)) return;
  const settingsPath = "/config/integrations/integration/tplink_deco_sms";
  const blueprints = {
    "entity_state.yaml":
      'blueprint:\n  name: Deco SMS • Device offline or sensor alert\n  description: >\n    Preview an alert or send one SMS when a device, alarm or other entity stays in the selected state.\n    Offline alerts default to 15 seconds. Choose zero seconds for immediate alerts.\n    This automation ignores the first creation of an entity.\n  domain: automation\n  homeassistant:\n    min_version: "2025.1.0"\n  input:\n    watch_entity:\n      name: Entity to watch\n      selector:\n        entity: {}\n    target_state:\n      name: Alert state\n      description: Choose the raw state for the selected entity.\n      default: "off"\n      selector:\n        select:\n          options:\n            - label: Offline connectivity sensor\n              value: "off"\n            - label: Away or disconnected tracker\n              value: "not_home"\n            - label: Unavailable entity\n              value: "unavailable"\n            - label: Active binary sensor\n              value: "on"\n            - label: Triggered alarm panel\n              value: "triggered"\n    hold_seconds:\n      name: Minimum time in this state\n      default: 15\n      selector:\n        number:\n          min: 0\n          max: 86400\n          step: 1\n          mode: box\n          unit_of_measurement: s\n    gateway:\n      name: Deco SMS gateway\n      description: Choose the integration entry for the Deco containing your SIM.\n      selector:\n        config_entry:\n          integration: tplink_deco_sms\n    message:\n      name: SMS text\n      description: Use a short, fixed message. Keep it within one SMS segment. Do not include passwords or verification codes.\n      selector:\n        text: {}\n    recipient:\n      name: Recipient\n      description: Enter one mobile number including its country code, e.g. +40 followed by the number without its initial zero. Leave empty for preview.\n      default: ""\n      selector:\n        text:\n          type: tel\n    live_send:\n      name: Send real SMS\n      description: Off shows a local preview. Turn on only after checking the recipient and enabling sending in the integration. Carrier charges may apply.\n      default: false\n      selector:\n        boolean: {}\nmode: single\nmax_exceeded: silent\ntrace:\n  stored_traces: 0\nvariables:\n  live: !input live_send\n  phone: !input recipient\n  alert_text: !input message\n  sms_result: {}\ntriggers:\n  - trigger: state\n    entity_id: !input watch_entity\n    to: !input target_state\n    for:\n      seconds: !input hold_seconds\nconditions:\n  - condition: template\n    value_template: "{{ trigger is defined and trigger.platform == \'state\' and trigger.from_state is not none }}"\nactions:\n  - if:\n      - condition: template\n        value_template: "{{ not live }}"\n    then:\n      - action: persistent_notification.create\n        data:\n          notification_id: deco_sms_alert_preview\n          title: Deco SMS preview\n          message: "Preview only. No SMS was sent. {{ alert_text }}"\n      - stop: Preview finished\n  - if:\n      - condition: template\n        value_template: "{{ phone is string and phone | trim | length > 0 and alert_text is string and alert_text | trim | length > 0 }}"\n    then:\n      - action: tplink_deco_sms.send_sms\n        data:\n          entry_id: !input gateway\n          to: !input recipient\n          message: !input message\n        response_variable: sms_result\n        continue_on_error: true\n  - if:\n      - condition: template\n        value_template: "{{ sms_result is not defined or sms_result is not mapping or sms_result.get(\'status\') != \'sent\' }}"\n    then:\n      - action: persistent_notification.create\n        data:\n          notification_id: deco_sms_alert_problem\n          title: Deco SMS could not confirm submission\n          message: >\n            {{ this.attributes.friendly_name | default(\'Deco alert\') }} returned\n            {{ sms_result.get(\'status\', \'no result\') if sms_result is defined and sms_result is mapping else \'no result\' }}.\n            Check the recipient, permissions and Sent folder before considering a retry.\n',
    "incoming.yaml":
      "blueprint:\n  name: Deco SMS • Incoming message\n  description: Show a local Home Assistant notification when the selected Deco receives a new SMS. No message content is copied.\n  domain: automation\n  input:\n    gateway:\n      name: Deco SMS gateway\n      selector:\n        config_entry:\n          integration: tplink_deco_sms\ntriggers:\n  - trigger: event\n    event_type: tplink_deco_sms_received\n    event_data:\n      entry_id: !input gateway\nactions:\n  - action: persistent_notification.create\n    data:\n      notification_id: deco_sms_incoming\n      title: Deco SMS\n      message: A new message arrived on the Deco SIM. Open Deco SMS to read it.\nmode: queued\ntrace:\n  stored_traces: 0\n",
    "persistent_notification.yaml":
      "blueprint:\n  name: Deco SMS • Selected Home Assistant notification\n  description: >\n    Watch one specific persistent notification ID. Preview or send a fixed message when it is added.\n    Updates, dismissals and unrelated alerts are ignored. Notification contents are never forwarded.\n  domain: automation\n  homeassistant:\n    min_version: \"2025.1.0\"\n  input:\n    notification_id:\n      name: Persistent notification ID\n      description: Enter the exact stable ID from the action that creates this notification. This is different from the displayed title.\n      selector:\n        text: {}\n    gateway:\n      name: Deco SMS gateway\n      description: Choose the integration entry for the Deco containing your SIM.\n      selector:\n        config_entry:\n          integration: tplink_deco_sms\n    message:\n      name: SMS text\n      description: Use a short, fixed message. Keep it within one SMS segment. Do not include passwords or verification codes.\n      selector:\n        text: {}\n    recipient:\n      name: Recipient\n      description: Enter one mobile number including its country code, e.g. +40 followed by the number without its initial zero. Leave empty for preview.\n      default: \"\"\n      selector:\n        text:\n          type: tel\n    live_send:\n      name: Send real SMS\n      description: Off shows a local preview. Turn on only after checking the recipient and enabling sending in the integration. Carrier charges may apply.\n      default: false\n      selector:\n        boolean: {}\nmode: single\nmax_exceeded: silent\ntrace:\n  stored_traces: 0\nvariables:\n  live: !input live_send\n  phone: !input recipient\n  alert_text: !input message\n  sms_result: {}\n  chosen_id: !input notification_id\ntriggers:\n  - trigger: persistent_notification\n    notification_id: !input notification_id\n    update_type: added\nconditions:\n  - condition: template\n    value_template: >\n      {{ trigger is defined and trigger.platform == 'persistent_notification'\n         and chosen_id is string and chosen_id | trim | length > 0\n         and chosen_id not in ['deco_sms_alert_preview', 'deco_sms_alert_problem']\n         and trigger.notification.notification_id == chosen_id }}\nactions:\n  - if:\n      - condition: template\n        value_template: \"{{ not live }}\"\n    then:\n      - action: persistent_notification.create\n        data:\n          notification_id: deco_sms_alert_preview\n          title: Deco SMS preview\n          message: \"Preview only. No SMS was sent. {{ alert_text }}\"\n      - stop: Preview finished\n  - if:\n      - condition: template\n        value_template: \"{{ phone is string and phone | trim | length > 0 and alert_text is string and alert_text | trim | length > 0 }}\"\n    then:\n      - action: tplink_deco_sms.send_sms\n        data:\n          entry_id: !input gateway\n          to: !input recipient\n          message: !input message\n        response_variable: sms_result\n        continue_on_error: true\n  - if:\n      - condition: template\n        value_template: \"{{ sms_result is not defined or sms_result is not mapping or sms_result.get('status') != 'sent' }}\"\n    then:\n      - action: persistent_notification.create\n        data:\n          notification_id: deco_sms_alert_problem\n          title: Deco SMS could not confirm submission\n          message: >\n            {{ this.attributes.friendly_name | default('Deco alert') }} returned\n            {{ sms_result.get('status', 'no result') if sms_result is defined and sms_result is mapping else 'no result' }}.\n            Check the recipient, permissions and Sent folder before considering a retry.\n",
  };
  const routerLabels = {
    led_mode: ["LED mode", "Mod LED"],
    led_window: ["LED night hours", "Interval de noapte LED"],
    quality: ["Channel status", "Stare canal"],
    channel_advice: ["Channel advice", "Recomandare canal"],
    blocked: ["Blocked devices", "Dispozitive blocate"],
    qos_down: ["QoS download", "Descărcare QoS"],
    qos_up: ["QoS upload", "Încărcare QoS"],
    guest_remaining: ["Guest time remaining", "Timp rămas pentru oaspeți"],
    guest_down: ["Guest download limit", "Limită descărcare oaspeți"],
    guest_up: ["Guest upload limit", "Limită încărcare oaspeți"],
    wifi_window: ["Wi-Fi hours", "Interval Wi-Fi"],
    dhcp_reservations: ["DHCP reservations", "Rezervări DHCP"],
    dhcp_leases: ["DHCP leases", "Alocări DHCP"],
    dhcp_capacity: ["DHCP pool size", "Capacitate DHCP"],
    dhcp_in_use: ["DHCP addresses in use", "Adrese DHCP utilizate"],
    wan_port_mode: ["WAN port mode", "Mod port WAN"],
    fixed_wan_port: ["Fixed WAN port", "Port WAN fix"],
    linked_wan_port: ["Connected WAN port", "Port WAN conectat"],
    wan_port_speed: ["WAN link speed", "Viteză legătură WAN"],
    last_test_download: ["Test download", "Descărcare la test"],
    last_test_upload: ["Test upload", "Încărcare la test"],
    last_test_latency: ["Test latency", "Latență la test"],
    last_test_jitter: ["Test jitter", "Variația latenței"],
    last_test_time: ["Last speed test", "Ultimul test de viteză"],
    security_incidents: ["Security incidents", "Incidente de securitate"],
    last_incident_time: ["Last security incident", "Ultimul incident de securitate"],
    protected_days: ["Days protected", "Zile de protecție"],
    latest_firmware: ["Latest firmware", "Ultima versiune firmware"],
    auto_update_window: ["Update window", "Interval actualizări"],
    reboot_time: ["Reboot time", "Oră repornire"],
    reboot_repeat: ["Reboot frequency", "Frecvență repornire"],
    reboot_day: ["Reboot day", "Zi repornire"],
    router_observed: ["Last router reading", "Ultima citire router"],
    router_errors: ["Router read errors", "Erori citire router"],
    band2_4_channel: ["2.4 GHz channel", "2,4 GHz canal"],
    band2_4_width: ["2.4 GHz width", "2,4 GHz lățime canal"],
    band2_4_advice: ["2.4 GHz advice", "2,4 GHz recomandare"],
    band5_1_channel: ["5 (1) GHz channel", "5 (1) GHz canal"],
    band5_1_width: ["5 (1) GHz width", "5 (1) GHz lățime canal"],
    band5_1_advice: ["5 (1) GHz advice", "5 (1) GHz recomandare"],
    band5_2_channel: ["5 (2) GHz channel", "5 (2) GHz canal"],
    band5_2_width: ["5 (2) GHz width", "5 (2) GHz lățime canal"],
    band5_2_advice: ["5 (2) GHz advice", "5 (2) GHz recomandare"],
    band5_channel: ["5 GHz channel", "5 GHz canal"],
    band5_width: ["5 GHz width", "5 GHz lățime canal"],
    band5_advice: ["5 GHz advice", "5 GHz recomandare"],
    band6_channel: ["6 GHz channel", "6 GHz canal"],
    band6_width: ["6 GHz width", "6 GHz lățime canal"],
    band6_advice: ["6 GHz advice", "6 GHz recomandare"],
    band6_1_channel: ["6 (1) GHz channel", "6 (1) GHz canal"],
    band6_1_width: ["6 (1) GHz width", "6 (1) GHz lățime canal"],
    band6_1_advice: ["6 (1) GHz advice", "6 (1) GHz recomandare"],
    band6_2_channel: ["6 (2) GHz channel", "6 (2) GHz canal"],
    band6_2_width: ["6 (2) GHz width", "6 (2) GHz lățime canal"],
    band6_2_advice: ["6 (2) GHz advice", "6 (2) GHz recomandare"],
    main_wifi: ["Main Wi-Fi", "Wi-Fi principal"],
    guest_wifi: ["Guest Wi-Fi", "Wi-Fi oaspeți"],
    guest_open: ["Guest Wi-Fi without password", "Wi-Fi oaspeți fără parolă"],
    guest_isolation: ["Guest isolation", "Izolarea oaspeților"],
    guest_limit: ["Guest bandwidth limit", "Limită de viteză pentru oaspeți"],
    iot_wifi: ["IoT Wi-Fi", "Wi-Fi IoT"],
    led: ["LEDs", "LED-uri"],
    night: ["Night mode", "Mod de noapte"],
    qos: ["QoS", "QoS"],
    fast_roaming: ["Fast roaming", "Roaming rapid"],
    beamforming: ["Beamforming", "Beamforming"],
    wifi_schedule: ["Wi-Fi schedule", "Program Wi-Fi"],
    web_protection: ["Web protection", "Protecție web"],
    intrusion_prevention: ["Intrusion prevention", "Prevenire intruziuni"],
    iot_protection: ["IoT protection", "Protecție IoT"],
    infected_device_blocking: ["Block infected devices", "Blocare dispozitive infectate"],
    security_updating: ["Security update in progress", "Actualizare securitate în curs"],
    update_available: ["Firmware update available", "Actualizare firmware disponibilă"],
    auto_update: ["Automatic updates", "Actualizări automate"],
    reboot_schedule: ["Scheduled reboot", "Repornire programată"],
    band2_4_auto_channel: ["2.4 GHz automatic channel", "2,4 GHz canal automat"],
    band2_4_auto_width: ["2.4 GHz automatic width", "2,4 GHz lățime automată"],
    band5_1_auto_channel: ["5 (1) GHz automatic channel", "5 (1) GHz canal automat"],
    band5_1_auto_width: ["5 (1) GHz automatic width", "5 (1) GHz lățime automată"],
    band5_2_auto_channel: ["5 (2) GHz automatic channel", "5 (2) GHz canal automat"],
    band5_2_auto_width: ["5 (2) GHz automatic width", "5 (2) GHz lățime automată"],
    band5_auto_channel: ["5 GHz automatic channel", "5 GHz canal automat"],
    band5_auto_width: ["5 GHz automatic width", "5 GHz lățime automată"],
    band6_auto_channel: ["6 GHz automatic channel", "6 GHz canal automat"],
    band6_auto_width: ["6 GHz automatic width", "6 GHz lățime automată"],
    band6_1_auto_channel: ["6 (1) GHz automatic channel", "6 (1) GHz canal automat"],
    band6_1_auto_width: ["6 (1) GHz automatic width", "6 (1) GHz lățime automată"],
    band6_2_auto_channel: ["6 (2) GHz automatic channel", "6 (2) GHz canal automat"],
    band6_2_auto_width: ["6 (2) GHz automatic width", "6 (2) GHz lățime automată"],
  };
  const labels = {
    inbox: ["Inbox", "Primite"],
    outbox: ["Sent", "Trimise"],
    new: ["New message", "Mesaj nou"],
    refresh: ["Refresh", "Actualizează"],
    gateway: ["Gateway", "Router"],
    menu: ["Main menu", "Meniu principal"],
    unread: ["unread", "necitite"],
    previous: ["Newer", "Mai noi"],
    next: ["Older", "Mai vechi"],
    loading: ["Loading…", "Se încarcă…"],
    noAccess: ["Administrator access required.", "Este necesar un cont de administrator."],
    retry: ["Try again", "Încearcă din nou"],
    none: ["No Deco gateway configured.", "Nu există un router Deco configurat."],
    error: [
      "Couldn’t load the mailbox. Check the Deco connection and SMS support.",
      "Nu s-au putut încărca mesajele. Verifică legătura cu Deco și disponibilitatea SMS.",
    ],
    empty: ["No messages here", "Nu există mesaje"],
    select: ["Select a message", "Selectează un mesaj"],
    back: ["Back", "Înapoi"],
    reply: ["Reply", "Răspunde"],
    cancel: ["Cancel", "Anulează"],
    to: ["To", "Către"],
    from: ["From", "De la"],
    text: ["Message", "Mesaj"],
    unknownNumber: ["Unknown", "Necunoscut"],
    review: ["Review SMS", "Verifică SMS-ul"],
    edit: ["Edit", "Editează"],
    send: ["Send SMS", "Trimite SMS"],
    confirmation: ["Confirm recipient and message", "Confirmă destinatarul și mesajul"],
    cost: [
      "One SMS will be sent using the Deco SIM. Carrier charges may apply.",
      "Vei trimite un SMS prin cartela SIM din Deco. Se pot aplica tarifele operatorului.",
    ],
    disabled: [
      "Sending is disabled for this gateway.",
      "Trimiterea este dezactivată pentru acest router.",
    ],
    numberHint: ["3–15 digits, optionally starting with +", "3–15 cifre, opțional cu + la început"],
    limit: ["One SMS only", "Un singur SMS"],
    tooLong: ["Shorten the message to fit one SMS.", "Scurtează mesajul pentru a încăpea într-un SMS."],
    sent: ["Modem reports sent", "Modemul a raportat trimiterea"],
    unsaved: ["The sent copy wasn’t saved.", "Copia mesajului trimis nu a fost salvată."],
    failed: ["The modem reported a send failure.", "Modemul a raportat o eroare de trimitere."],
    sending: ["Waiting for the modem", "Se așteaptă răspunsul modemului"],
    unknown: [
      "Status unknown. Check Sent before trying again.",
      "Stare necunoscută. Verifică mesajele trimise înainte de o nouă încercare.",
    ],
    status: ["Check status", "Verifică starea"],
    done: ["Done", "Gata"],
    code: ["Reason code", "Cod motiv"],
  };
  const icons = {
    wifi: "M2 8a16 16 0 0 1 20 0 M5.4 11.6a11 11 0 0 1 13.2 0 M8.7 15.1a5.6 5.6 0 0 1 6.6 0 M11.4 18.5a.6.6 0 1 0 1.2 0 .6.6 0 0 0-1.2 0",
    home: "M3 10l9-7 9 7v9a2 2 0 0 1-2 2h-5v-7h-4v7H5a2 2 0 0 1-2-2z",
    mesh: "M12 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M19 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6 M10.5 8l-4 7 M13.5 8l4 7 M8 18h8",
    overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    inbox: "M3 5h18v14H3z M3 6l9 7 9-7",
    outbox: "M3 4l18 8-18 8 3-8z M6 12h15",
    new: "M4 20l5-1L21 7l-4-4L5 15z M14 6l4 4",
    refresh: "M20 10a8 8 0 1 0-1 7 M20 4v6h-6",
    previous: "M15 5l-7 7 7 7",
    next: "M9 5l7 7-7 7",
    back: "M20 12H4 M11 5l-7 7 7 7",
    reply: "M10 5l-7 6 7 6v-4c6 0 8 2 11 6-1-8-4-11-11-11z",
    menu: "M3 6h18 M3 12h18 M3 18h18",
    sent: "M4 12l5 5L20 6",
    failed: "M6 6l12 12M6 18L18 6",
    unknown: "M12 5v8M12 18v1",
    sending: "M12 4v8l5 3",
  };
  const GSM =
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà";
  const EXT = "\f^{}\\[~]|€";
  const numberOK = (s) => /^\+?[0-9]{3,15}$/.test(s);
  function count(s) {
    let n = 0;
    for (const c of s) {
      if (GSM.includes(c)) n++;
      else if (EXT.includes(c)) n += 2;
      else return [s.length, 70];
    }
    return [n, 160];
  }
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }
  function icon(key) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg"),
      path = document.createElementNS(ns, "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", icons[key]);
    svg.append(path);
    return svg;
  }
  // Original vector artwork. Only fixed palette, form and indicator values go
  // into the image. All names, models and addresses are separate text nodes.
  function unitArtwork(warm, tall, live) {
    const light = live == null ? "#a3afb4" : live ? "#00d6a1" : "#f19a87";
    const [day, middle, shade, reflection, edge, shadow] = warm
      ? ["#f9ebd9","#e8cdb2","#cfa98c","#fff2df","#b28866","#683c23"]
      : ["#e6eeed","#c4d6db","#9bb5be","#effafa","#71939e","#204350"];
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="444" viewBox="0 0 640 296">
      <defs>
        <linearGradient id="wall" x2="1" y2=".38">
          <stop stop-color="${day}"/><stop offset=".55" stop-color="${middle}"/><stop offset="1" stop-color="${shade}"/>
        </linearGradient>
        <linearGradient id="sill" x2=".95" y2="1">
          <stop stop-color="${reflection}"/><stop offset=".38" stop-color="${day}"/><stop offset=".97" stop-color="${middle}"/>
        </linearGradient>
        <linearGradient id="body">
          <stop stop-color="#dfded8"/><stop offset=".025" stop-color="#eeefeb"/><stop offset=".17" stop-color="#fdfdfa"/>
          <stop offset=".34" stop-color="#fff"/><stop offset=".53" stop-color="#f8f8f6"/><stop offset=".7" stop-color="#edeeee"/>
          <stop offset=".88" stop-color="#d0d5d6"/><stop offset=".965" stop-color="#bdc4c6"/><stop offset="1" stop-color="#d2d7d6"/>
        </linearGradient>
        <linearGradient id="glaze" x2="0" y2="1">
          <stop stop-color="white" stop-opacity=".28"/><stop offset=".62" stop-color="#fffefa" stop-opacity="0"/>
          <stop offset=".95" stop-color="${edge}" stop-opacity=".08"/><stop offset="1" stop-color="#46545a" stop-opacity=".24"/>
        </linearGradient>
        <linearGradient id="lid" x1="0" y1="0" x2=".7" y2="1">
          <stop stop-color="#fff"/><stop offset=".42" stop-color="#fbfcfc"/><stop offset=".75" stop-color="#e4e6e5"/><stop offset="1" stop-color="#d7ddde"/>
        </linearGradient>
        <linearGradient id="ridge" x1="0" y1="1" x2=".55" y2="0">
          <stop stop-color="#d1d6d5"/><stop offset=".48" stop-color="#f5f6f6"/><stop offset="1" stop-color="#fff"/>
        </linearGradient>
        <linearGradient id="tray"><stop stop-color="#999e9e"/><stop offset=".35" stop-color="#dddcd6"/><stop offset=".83" stop-color="#848786"/><stop offset="1" stop-color="#646c70"/></linearGradient>
        <filter id="large" x="-60%" width="220%" y="-200%" height="500%"><feGaussianBlur stdDeviation="11"/></filter>
        <filter id="soft" x="-50%" width="200%" y="-100%" height="300%"><feGaussianBlur stdDeviation="3"/></filter>
        <filter id="blur" x="-50%" width="210%" y="-400%" height="900%"><feGaussianBlur stdDeviation="2.1"/></filter>
        <path id="shell" d="M216 77 C216 55 424 55 424 77 L424 218 C424 255 216 255 216 218 Z"/>
      </defs>
      <rect width="640" height="296" fill="url(#wall)"/>
      <g transform="${warm ? "" : "translate(72 0) skewX(-8)"}" filter="url(#soft)" fill="white">
        <path opacity=".2" d="M93 -20 H206 L69 229 H-44Z"/><path opacity=".13" d="M219 -20h116L192 229H81Z"/>
        <path opacity=".08" d="M503 -20h60L424 229h-62Z"/>
      </g>
      <path d="M0 197H640" fill="none" stroke="${shadow}" stroke-opacity=".23" stroke-width="12" filter="url(#large)"/>
      <path d="M0 208H640V296H0Z" fill="url(#sill)"/>
      <path d="M0 208H640" stroke="white" stroke-opacity=".55"/>
      <path d="M90 208H206L140 267H0V259Z" fill="#fff" opacity=".22" filter="url(#soft)"/>
      <path d="M440 209H511L455 267H363Z" fill="#fff" opacity=".12" filter="url(#soft)"/>
      <path d="M0 268H640V296H0Z" fill="url(#wall)"/>
      <path d="M0 268H640" stroke="white" stroke-width="2" opacity=".74"/>
      <path d="M0 270H640" stroke="${edge}" opacity=".28"/>
      <g transform="${tall ? "translate(57 -34) scale(.822 1.14)" : "translate(0 11) scale(1 .952)"}">
        <path d="M240 222L405 201 571 209Q620 223 457 239L324 248Z" fill="${shadow}" opacity=".34" filter="url(#large)"/>
        <ellipse cx="345" cy="229" rx="124" ry="19" fill="${shadow}" opacity=".38" filter="url(#soft)"/>
        <ellipse cx="322" cy="230" rx="99" ry="18.5" fill="#292923" opacity=".6" filter="url(#blur)"/>
        <ellipse cx="320" cy="222" rx="100" ry="25" fill="url(#tray)"/>
        <ellipse cx="320" cy="219" rx="101" ry="26.4" fill="#555e60"/>
        <use href="#shell" fill="url(#body)"/><use href="#shell" fill="url(#glaze)"/>
        <ellipse cx="320" cy="77" rx="104" ry="25" fill="url(#lid)" stroke="#fff" stroke-width="1.25"/>
        <path d="M218 76 C223 52 367 41 415 68 C378 62 335 67 310 78 C282 91 250 98 225 86Q217 82 218 76Z" fill="url(#ridge)"/>
        <path d="M225 86 Q259 101 310 78 Q354 59 415 68" fill="none" stroke="#bac1c2" stroke-opacity=".7" stroke-width=".9"/>
        <path d="M224 87 Q259 103 310 79 Q354 60 415 69" fill="none" stroke="#fff" stroke-opacity=".85" stroke-width="1.55"/>
        <path d="M217 79C230 109 414 111 423 78" stroke="#fff" fill="none" opacity=".77"/>
        <text transform="translate(319 193) scale(1 ${tall ? ".73" : "1"})" text-anchor="middle" fill="#879090" font-family="Arial,sans-serif" letter-spacing="-.95" font-size="16">deco</text>
        <ellipse cx="320" cy="245" rx="13" ry="2.1" fill="${light}" filter="url(#blur)" opacity=".8"/>
        <path d="M312 245H328" stroke="${light}" stroke-width="2.7" stroke-linecap="round"/>
        <path d="M315 245H325" stroke="white" stroke-opacity=".85" stroke-linecap="round"/>
      </g>
    </svg>`;
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }

  const css = `
    :host{display:block;color:var(--primary-text-color,#202b32);background:var(--primary-background-color,#f3f6f7);height:100%;font:400 15px/1.5 var(--primary-font-family,Roboto,Arial,sans-serif);--paper:var(--card-background-color,#fff);--line:var(--divider-color,#dce3e6);--muted:var(--secondary-text-color,#556972);--teal:#007b7b;--ink:var(--primary-text-color,#202b32);--wash:color-mix(in srgb,#00bea9 11%,var(--paper));--accent:color-mix(in srgb,#008e87 55%,var(--ink));--bad:var(--error-color,#b03a34)}
    *{box-sizing:border-box;min-width:0}button,input,textarea,select{font:inherit;color:inherit}button,select{cursor:pointer}
    button{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;background:transparent;border:none;border-radius:12px;padding:8px 14px;font-weight:550;transition:background .12s}
    button:not(:disabled):hover{background:var(--wash)}button:disabled,select:disabled{opacity:.55;cursor:default}
    :focus-visible{outline:2px solid var(--primary-color,#008c91);outline-offset:-2px}
    svg{height:21px;width:21px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
    .primary{background:var(--teal);color:white}.primary:not(:disabled):hover{background:#005e62}
    h1,h2,p{margin:0}h1{font-size:20px;font-weight:500;flex:1}h2{font-size:20px;line-height:1.35;overflow-wrap:anywhere}
    .row,header,nav,footer{display:flex;align-items:center;gap:10px}.push{margin-inline-start:auto}.grow{flex:1}
    header{min-height:calc(58px + env(safe-area-inset-top,0px));padding:env(safe-area-inset-top,0px) 18px 0 8px;background:var(--app-header-background-color,var(--primary-color,#057a80));color:var(--app-header-text-color,#fff);gap:10px}
    header button:hover{color:var(--ink)}select{max-width:45%;background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:8px}
    .wrap{height:100dvh;display:flex;flex-direction:column;container-type:inline-size}
    main{width:min(1120px,100%);margin:0 auto;flex:1;min-height:0;display:flex;flex-direction:column;padding:22px clamp(14px,3vw,34px) calc(22px + env(safe-area-inset-bottom,0px))}
    nav{margin-bottom:14px;gap:6px;flex-wrap:wrap}nav button[aria-pressed=true]{color:var(--accent);background:var(--wash)}
    .icon{width:44px;padding:0;flex:none}.badge{border-radius:18px;background:var(--teal);color:#fff;font-size:12px;padding:1px 7px}
    .card{min-height:0;display:grid;grid-template-columns:36% 1fr;flex:1;background:var(--paper);border:1px solid var(--line);border-radius:18px;overflow:hidden;box-shadow:0 4px 16px #132f3d09}
    .left{display:flex;flex-direction:column;border-inline-end:1px solid var(--line);min-height:0}.scroll{overflow:auto;flex:1}
    .message{border-radius:0;flex-direction:column;align-items:stretch;width:100%;gap:5px;text-align:start;padding:17px 18px;border-bottom:1px solid var(--line);font-size:15px}
    .message[aria-current=true]{background:var(--wash);box-shadow:inset 4px 0 0 var(--teal)}
    .clip{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.muted,small,time{color:var(--muted);font-weight:400;font-size:13px}
    time{flex:none}.preview{font-size:14px}.dot{width:9px;height:9px;background:var(--accent);border-radius:99px;flex:none}
    footer{border-top:1px solid var(--line);padding:4px 9px;justify-content:space-between;font-size:13px;gap:0}footer button{padding:0 7px;gap:4px}
    article{padding:clamp(20px,4vw,48px);overflow:auto}.sheet{margin:auto;max-width:600px;display:grid;gap:20px}
    .body{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--wash);border-radius:4px 18px 18px 18px;font-size:17px;padding:20px 22px;user-select:text;unicode-bidi:plaintext}
    .kicker{color:var(--accent);font-size:13px;font-weight:600;letter-spacing:.04em}
    .center{display:flex;flex:1;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;gap:14px;color:var(--muted)}
    .symbol{display:grid;place-items:center;width:68px;height:68px;color:var(--accent);background:var(--wash);border-radius:22px}.symbol svg{width:32px;height:32px}
    .note{padding:8px 4px;font-size:13px;color:var(--muted)}.danger{color:var(--bad)}
    input,textarea{display:block;margin:6px 0;border-radius:10px;border:1px solid var(--line);padding:12px;background:var(--primary-background-color,#f6f9fa);font-size:16px;width:100%}
    textarea{min-height:140px;resize:vertical}label{font-weight:500}label small{display:block}.actions{display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap}
    .back{display:none}.locked .left{opacity:.7}.locked nav{display:none}
    @container(max-width:780px){
      main{padding:12px 0 env(safe-area-inset-bottom,0px)}.card{display:flex;border-radius:0;border-left:0;border-right:0}
      .left{flex:1;border:0}.card article{display:none;flex:1}.detail .card article,.back{display:block}.detail .left,.detail nav,.detail .note{display:none}
      button.back{display:inline-flex;justify-self:start;margin:-8px 0 -4px -10px}
      nav{margin:0 8px 10px;gap:2px}nav button{padding:7px 10px;gap:6px}nav .primary span{display:none}nav .primary{width:44px}
      header{padding-right:10px;gap:4px}h1{font-size:18px}select{font-size:14px;max-width:44%}.note{padding:6px 16px 10px}
      .message{padding:15px 19px}article{padding:20px}.actions{gap:4px}
    }
    @container(max-width:380px){nav button[aria-pressed] svg{display:none} h1{font-size:16px}nav button{font-size:14px}}
    @media(prefers-reduced-motion:reduce){*{transition:none!important}}
    .wrap{height:100%;min-height:0;background:var(--primary-background-color,#f3f6f7)}
    :host{--aqua:color-mix(in srgb,#00a6a6 72%,var(--ink));display:block;height:100dvh}
    header{background:var(--paper);color:var(--ink);border-bottom:1px solid var(--line);min-height:58px;flex-shrink:0}
    header h1{font-weight:650;letter-spacing:-.4px}
    .bar{background:var(--paper);display:flex;justify-content:center;gap:6px;flex-shrink:0;border-bottom:1px solid var(--line);padding:4px 8px 0}
    .bar button{flex-direction:column;min-width:76px;font-size:13px;border-radius:8px 8px 0 0;padding:7px 12px 9px;gap:2px;box-shadow:inset 0 -3px transparent}
    .bar button[aria-current=true]{color:var(--accent);box-shadow:inset 0 -3px var(--aqua)}
    ha-icon{--mdc-icon-size:22px}
    .hub{overflow:auto;display:block;width:100%;max-width:none;padding-top:18px}
    .inside{width:min(1080px,100%);margin:0 auto 36px}
    .cols,.metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;align-items:start}
    .tile,.banner,.summary{padding:21px 23px;border:1px solid var(--line);background:var(--paper);border-radius:20px;overflow-wrap:anywhere}
    .tile h2,.split,.spread,.line,.heroActions{display:flex;align-items:center;gap:10px}
    .tile h2{font-size:17px;font-weight:600;margin:0 0 12px}.tile h2 ha-icon{color:var(--aqua)}
    .spread,.line,.split{justify-content:space-between}.line{padding:10px 0;border-bottom:1px solid var(--line);flex-wrap:wrap;font-size:14px}
    .line:last-child{border-bottom:0}.line>span:first-child{color:var(--muted)}.line b{font-weight:550;overflow-wrap:anywhere}
    .mast{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;gap:6px}
    .mast h2{font-size:24px;letter-spacing:-.6px;font-weight:660}
    .mast button{background:var(--paper);border:1px solid var(--line);min-height:40px;font-size:14px}
    .banner{color:#fff;background:linear-gradient(112deg,#006769,#007a80 62%,#026475);border:0;padding:24px 26px;display:flex;align-items:center;justify-content:space-between;gap:18px;margin-bottom:16px;flex-wrap:wrap}
    .banner h2{font-size:26px;font-weight:600;letter-spacing:-.6px;margin:6px 0 4px}
    .banner small{color:#ddffff}.banner .primary{background:white;color:#00595d}.banner .secondary{background:#ffffff1a;color:white;border:1px solid #ffffff66}
    .banner .primary:hover{background:#e2ffff}.banner button{font-size:15px}
    .heroActions{flex-wrap:wrap}.heroActions button{flex-grow:1}.wide{grid-column:1/-1}
    .metrics{grid-template-columns:repeat(auto-fit,minmax(106px,1fr));gap:8px;margin:12px 0}
    .metrics>div{border-radius:12px;background:var(--wash);padding:12px 14px;display:grid;gap:2px;overflow-wrap:anywhere}
    .metrics strong{font-size:21px;letter-spacing:-.5px;font-weight:600;line-height:1.3}
    .tile p,.callout{font-size:14px;line-height:1.5;color:var(--muted);margin:10px 0}
    .callout{background:var(--wash);border-radius:12px;padding:14px 16px;color:var(--ink);white-space:pre-line}.callout.error{background:color-mix(in srgb,var(--bad) 10%,var(--paper))}
    .tile a,.tile button:not(.primary),.linkbtn{color:var(--accent);font-weight:600;text-decoration:none}
    .tile a{display:inline-flex;align-items:center;min-height:42px}
    .tile button:not(.primary){background:var(--wash);margin:6px 5px 0 0}
    .tile button.caution{color:var(--bad);background:transparent;border:1px solid var(--line)}
    .tile .primary{margin-top:8px}
    .dotlive,.dotbad{width:9px;height:9px;display:inline-block;border-radius:50%;background:#12b99b;margin-right:6px}.dotbad{background:var(--bad)}
    .filter{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0 14px}.filter input{flex:1;min-width:145px}.filter select{max-width:48%}
    .clients{display:grid;gap:1px}.device{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,auto);align-items:center;gap:12px;padding:11px 0;border-bottom:1px solid var(--line);overflow-wrap:anywhere}
    .device:last-child{border:none}.device b{font-size:15px;font-weight:550}.device small{display:block}.device>span:nth-child(2){text-align:right}
    .line b:has(time.cached){text-align:end}
    time.cached{display:block;color:var(--ink);font-size:12px;font-weight:500;line-height:1.45;letter-spacing:normal;font-variant-numeric:tabular-nums}
    time.cached::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:4px;background:#d18c15}
    .device small:has(time.cached)+small{margin-top:5px}
    .details{grid-column:1/-1;color:var(--ink);font-size:14px}
    .details summary{display:flex;align-items:center;color:var(--accent);cursor:pointer;min-height:36px;font-weight:550;list-style:none}
    .details summary:before{content:"＋";margin-right:6px}.details[open] summary:before{content:"−"}
    .traffic{margin:14px 0}.traffic .meters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:9px 0}
    .traffic label{font-size:14px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:end;gap:3px 8px}
    .traffic progress{width:100%;height:10px;accent-color:var(--aqua)}
    .traffic table{table-layout:fixed;width:100%;border-collapse:collapse;font-size:14px}
    .traffic th,.traffic td{text-align:end;padding:8px 0;border-bottom:1px solid var(--line)}
    .traffic th:first-child{width:40%;text-align:start}.traffic tbody th{color:var(--muted);font-weight:400}
    .web-checks{width:100%;border-collapse:collapse;table-layout:fixed;font-size:14px;font-variant-numeric:tabular-nums}
    .web-checks th,.web-checks td{padding:9px 5px 9px 0;border-bottom:1px solid var(--line);text-align:start}
    .web-checks th{font-weight:500;color:var(--muted)}.web-checks th:first-child{width:36%}
    .web-checks tr>:last-child{width:22%;text-align:end;padding-right:0}
    .web-checks thead th{font-size:13px;font-weight:600}.web-checks .warn{font-weight:550}
    .web-checks~small{display:block;margin-top:8px}
    @container(max-width:390px){.web-checks{font-size:13px}}
    .watch{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;padding:10px 0;gap:8px;border-bottom:1px solid var(--line)}
    .watch>div{flex:1;min-width:120px}.watch small{display:block}.watch button{font-size:13px}
    .chart{display:block;width:100%;height:90px;color:var(--aqua);background:var(--wash);border-radius:9px;margin:10px 0 4px;stroke-linecap:round;stroke-linejoin:round}
    .tile code{display:block;white-space:pre-wrap;overflow-wrap:anywhere;background:var(--wash);padding:12px;border-radius:12px;font-size:13px}
    .device .controls{display:flex;justify-content:flex-end;flex-wrap:wrap;gap:5px}.device .controls button{min-height:36px;font-size:13px;padding:5px 9px}
    dialog{width:min(420px,92%);background:var(--paper);color:var(--ink);border:none;border-radius:18px;padding:24px;box-shadow:0 18px 60px #082a373d}
    .recipient-dialog .actions{display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end}
    .recipient-dialog .actions button,.recipient-dialog .danger{margin:0}
    .recipient-dialog .danger{margin-top:14px}
    .recipient-dialog label{display:block;margin-top:18px}
    .recipient-dialog input{width:100%;font-size:16px}
    .recipient-dialog .warn:empty{display:none}
    dialog p{line-height:1.55;white-space:pre-line;overflow-wrap:anywhere}
    dialog::backdrop{background:#00172180}.warn{color:var(--bad)}.note .linkbtn{font-size:14px}
    main:not(.hub) nav .primary{width:auto}.primary span{white-space:nowrap}main:not(.hub) nav .primary span{display:inline}
    .card{min-height:0}.locked .card{grid-template-columns:1fr}.locked .left{display:none}.locked .card article{display:flex;overflow-y:auto}
    .locked .sheet{width:100%;max-width:580px}.locked .note{display:none}
    @container(max-width:780px){
      header{padding:0 10px 0 4px;min-height:52px}
      .bar{gap:0;justify-content:space-between;padding:0 4px}.bar button{flex:1;min-width:0;font-size:11px;padding:9px 0 8px;line-height:1.2}.bar ha-icon{--mdc-icon-size:20px}
      .cols{grid-template-columns:minmax(0,1fr);gap:12px}.hub{padding:14px 12px 28px}
      .tile,.banner{padding:17px;border-radius:17px}.banner{gap:12px;margin-bottom:12px}.banner h2{font-size:24px}.heroActions{width:100%;gap:8px}.heroActions button{padding:8px 10px;font-size:14px}
      .metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metrics strong{font-size:19px}
      .mast h2{font-size:21px}.mast button{padding:6px 10px}.mast{margin-bottom:10px}
      main:not(.hub) nav{margin:0 9px 10px;display:grid;grid-template-columns:auto auto 1fr auto;gap:3px}
      main:not(.hub) nav>div.grow{display:none}main:not(.hub) nav .primary{grid-row:2;grid-column:1/-1;width:100%;margin-top:6px}
      main:not(.hub) nav button.icon{grid-column:4}main.detail nav,main.locked nav{display:none}
      main:not(.hub) .note{display:block;padding:0 18px 8px}main:not(.hub).detail .note{display:none}
      .device .controls{grid-column:1/-1;justify-content:flex-start}.device .controls button{margin:0}
      .sheet{gap:16px}.sheet label{font-size:14px}textarea{min-height:105px}dialog{padding:18px}
    }
    @container(max-width:365px){.bar button{font-size:10px}.bar ha-icon{--mdc-icon-size:19px}.banner .heroActions button{flex-basis:100%}.tile{padding:14px}}
    /* The node picker is the only panel level outside the existing six tabs. */
    .units{--stage:#e9eaef;--headline:#373c3c;--body:#212729;--sheet:#fefefe;
      --edge:#222d3610;--plaque:#ffffffbf;--ok:#167058;--quiet:#556167;--tint:#eef1f3;
      background:var(--stage);color:var(--body);font-family:Inter,"SF Pro Display",system-ui,sans-serif}
    .units.dark{--stage:#171b20;--headline:#f2f4f4;--body:#ecf0f3;--sheet:#242a30;
      --quiet:#b4c0c6;--tint:#363e45;--edge:#ffffff18;--ok:#84e4bd}
    .units header{background:var(--sheet);color:var(--headline);padding-inline:6px max(24px,calc((100% - 1120px)/2));
      min-height:calc(76px + env(safe-area-inset-top,0px));border-color:var(--edge)}
    .units h1{display:flex;gap:11px;align-items:center;font-size:23px;font-weight:720;letter-spacing:-.8px;
      padding-inline-start:max(0px,calc((100cqi - 1120px)/2 - 60px))}
    .units header select{border:1px solid var(--edge);background:var(--tint);color:inherit}
    .unit-mark{width:37px;height:37px;display:grid;place-items:center;flex:none;color:white;background:linear-gradient(145deg,#11aaa5,#067378);border-radius:11px}
    .unit-mark svg{width:27px;height:27px;stroke-width:1.75}
    .units .unit-stage{display:block;width:100%;margin:0;overflow:auto;overscroll-behavior:contain;
      padding:clamp(38px,8.5vh,96px) max(30px,calc((100% - 1120px)/2)) calc(50px + env(safe-area-inset-bottom,0px))}
    .unit-heading{display:flex;gap:22px;align-items:flex-end;justify-content:space-between;margin-bottom:clamp(26px,4.7vh,46px)}
    .unit-heading h2{color:var(--headline);font-size:clamp(44px,5.25cqi,62px);font-weight:730;line-height:1.08;letter-spacing:-.057em}
    .unit-heading p{font-size:17px;margin-top:12px;line-height:1.5}
    .unit-switch{display:flex;align-items:center;gap:11px;font-size:15px;cursor:pointer;min-height:44px;font-weight:620;letter-spacing:-.25px}
    .unit-switch input{appearance:none;flex:none;position:relative;width:38px;height:22px;min-width:38px;padding:0;
      border-radius:20px;box-shadow:inset 0 0 0 1px #172f3338;background:#cfd6d5;cursor:pointer;border:none;margin:0}
    .unit-switch input:before{content:"";position:absolute;left:3px;top:3px;width:16px;height:16px;
      background:#fff;border-radius:100%;box-shadow:0 1px 3px #162c3240;transition:transform .18s}
    .unit-switch input:checked{background:#087d80}.unit-switch input:checked:before{transform:translateX(16px)}
    .unit-switch input:focus-visible{outline-offset:3px}
    .unit-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:26px}
    .unit-card{--tone:#385f73;--accent-bg:#e9f0f3;display:flex;position:relative;align-items:stretch;justify-content:flex-start;
      padding:0;border-radius:23px;flex-direction:column;gap:0;overflow:hidden;text-align:start;
      background:var(--sheet);border:1px solid var(--edge);box-shadow:0 5px 10px #27303b08;
      transition:box-shadow .16s,transform .16s;font-weight:400}
    .unit-card.main-unit{--tone:#904c30;--accent-bg:#f8ede4}
    .unit-card:not(:disabled):hover{background:var(--sheet);box-shadow:0 10px 24px #17253917;transform:translateY(-2px)}
    .unit-card:focus-visible{outline-offset:3px;outline:3px solid #0a999c}
    .unit-grid:has(.unit-card:only-child){grid-template-columns:minmax(0,560px)}
    .unit-visual{display:block;position:relative;background:#c6d9df;aspect-ratio:640/296;width:100%}
    .main-unit .unit-visual{background:#e8cdb2}
    .unit-visual img{display:block;width:100%;height:auto}
    .unit-role{position:absolute;top:18px;left:18px;display:grid;place-items:center;
      width:40px;height:40px;border-radius:12px;background:var(--plaque);color:var(--tone)}
    .unit-role svg{width:24px;height:24px}
    .unit-details{display:flex;flex-direction:column;flex:1;padding:clamp(20px,2.4cqi,29px);align-items:flex-start}
    .unit-details strong{color:var(--headline);font-size:clamp(26px,3.05cqi,37px);letter-spacing:-.05em;line-height:1.16;font-weight:720;overflow-wrap:anywhere;max-width:100%}
    .unit-description{font-size:16px;margin:9px 0 0;overflow-wrap:anywhere}
    .unit-address{font:500 14px/1.5 ui-monospace,monospace;color:var(--quiet);margin-top:7px;overflow-wrap:anywhere}
    .unit-address[hidden]{display:none}
    .unit-footer{display:flex;flex-wrap:wrap;width:100%;align-items:center;justify-content:space-between;gap:12px;margin-top:auto;padding-top:21px}
    .unit-action{display:flex;align-items:center;gap:9px;min-height:39px;padding:8px 14px;
      border-radius:10px;font-size:15px;line-height:1.35;font-weight:650;letter-spacing:-.02em;color:var(--tone);background:var(--accent-bg)}
    .unit-action svg{width:18px;height:18px;stroke-width:2}
    .unit-status{font-size:14px;color:var(--quiet);font-weight:540;display:inline-flex;align-items:center;gap:7px}
    .unit-status::before{content:"";width:8px;height:8px;border-radius:100%;background:currentColor}
    .unit-status.up{color:var(--ok)}.unit-status.down::before{background:#cf6342}
    .units .unit-note{font-size:15px;margin-top:18px;color:var(--quiet)}
    .units .unit-note:empty{display:none}
    header .units-back{font-size:14px;color:var(--accent);gap:6px;padding:6px 12px;flex:none}
    .tile.chosen-node{border-color:var(--aqua);box-shadow:0 0 0 1px var(--aqua)}
    @container(max-width:850px){
      .unit-heading p{font-size:16px}.unit-heading{gap:12px}
      .unit-grid{gap:18px}.units .unit-stage{padding:42px 24px}
      .units header{min-height:calc(64px + env(safe-area-inset-top,0px))}
      .unit-footer{padding-top:16px}.unit-description{font-size:15px}
    }
    @container(max-width:680px){
      .units .unit-stage{padding:32px 16px calc(32px + env(safe-area-inset-bottom,0px))}
      .unit-grid{grid-template-columns:minmax(0,1fr);gap:20px}
      .unit-heading{align-items:flex-start;flex-direction:column;gap:10px;margin-bottom:18px}
      .unit-heading h2{font-size:clamp(32px,10.5cqi,44px)}.unit-heading p{margin-top:7px}
      .unit-switch{font-size:14px;min-height:38px}.unit-details strong{font-size:29px}
      .units header{padding-inline:4px 12px}.units h1{font-size:19px;gap:8px;line-height:1.1}
      .unit-mark{width:30px;height:30px;border-radius:9px}.unit-mark svg{width:22px;height:22px}
      .unit-role{top:12px;left:12px;width:33px;height:33px;border-radius:10px}
      .unit-role svg{width:21px;height:21px}.unit-details{padding:18px 20px}
      .unit-card{border-radius:19px}.unit-action{font-size:14px;padding:7px 11px}
      header .units-back{padding:4px;gap:2px}
      header:has(.units-back) select:disabled{display:none}
      header:has(.units-back) h1{font-size:16px}
    }
    @container(max-width:460px){
      header:has(.units-back) select:not(:disabled){max-width:49%;margin-inline-start:auto}
      header:has(.units-back):has(select:not(:disabled)) h1{display:none}
    }
    @media(prefers-reduced-motion:reduce){
      .unit-card,.unit-switch input:before{transition:none}.unit-card:not(:disabled):hover{transform:none}
    }
  `;

  class DecoSmsPanel extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this.seq = 0;
    }
    connectedCallback() {
      this.start();
    }
    disconnectedCallback() {
      this.reset();
    }
    set hass(value) {
      const previous = this._hass?.states;
      this._hass = value;
      this.start();
      if (this.menu) this.menu.hass = value;
      // A 15-second offline window can end before the next routine refresh.
      if (this.watchUi && previous) {
        const ids = this.info?.entities;
        if ([ids?.active_alerts, ids?.last_sms_time].some(
          id => id && previous[id]?.state !== value.states?.[id]?.state,
        )) this.watchAlerts(this.watchUi, true);
      }
    }
    get hass() {
      return this._hass;
    }
    set narrow(value) {
      this._narrow = value;
      if (this.menu) this.menu.narrow = value;
    }
    get narrow() {
      return this._narrow;
    }
    reset() {
      clearTimeout(this.tick);
      clearInterval(this.countdown);
      this.watchUi = null;
      this.info =
        this.history =
        this.clientControls =
        this.blueprints =
        this.routerData =
        this.notice =
          null;
      this.tab = "units";
      this.unitKey = null;
      this.clearAddresses();
      this.query = "";
      this.filter = "all";
      this.seq++;
      this.account = this.menu = this.gw = this.page = this.open = this.draft = this.result = null;
      this.gateways = [];
      this.cursors = [];
      this.box = "inbox";
      this.view = "list";
      this.busy = this.error = false;
      this.shadowRoot.replaceChildren();
    }
    start() {
      if (!this.isConnected) return;
      const user = this.hass?.user;
      const account = user?.is_admin ? user.id || "admin" : null;
      if (this.account === account && this.shadowRoot.childElementCount) return;
      this.reset();
      this.account = account;
      this.ro = String(this.hass?.language || this.hass?.locale?.language).startsWith("ro");
      if (account) this.overview(true);
      else this.render();
    }
    t(key) {
      return labels[key][this.ro ? 1 : 0];
    }
    button(label, fn, cls = "", glyph = label, disabled = false) {
      const b = el("button", cls);
      b.type = "button";
      b.title = this.t(label);
      b.setAttribute("aria-label", this.t(label));
      if (icons[glyph]) b.append(icon(glyph));
      if (cls !== "icon") b.append(el("span", "", this.t(label)));
      b.disabled = disabled || this.busy;
      b.onclick = () => {
        if (this.isConnected && this.hass?.user?.is_admin && !b.disabled && !this.busy) fn();
      };
      return b;
    }
    tr(en, ro) {
      return this.ro ? ro : en;
    }
    flag(x) {
      return x === true ? this.tr("On", "Pornit") : x === false ? this.tr("Off", "Oprit") : "—";
    }
    fmt(n, unit = "", digits = 1) {
      return Number.isFinite(n)
        ? Number(n.toFixed(digits)).toLocaleString(this.ro ? "ro" : "en-GB") + unit
        : "—";
    }
    wanLabel(m) {
      if (m.active_uplink === "ethernet") return "Ethernet";
      if (m.active_uplink === "cellular") return this.tr("Cellular", "Mobil");
      // A coordinator conflict must take precedence over either source.
      if (!("active_uplink" in m) && m.uplink_source !== "conflict") {
        const idle = ["disabled", "offline", "stand_by"];
        if (m.ethernet_wan === "enabled" && idle.includes(m.cellular_wan)) return "Ethernet";
        if (m.cellular_wan === "enabled" && idle.includes(m.ethernet_wan))
          return this.tr("Cellular", "Mobil");
      }
      return this.tr("Undetermined", "Nedeterminat");
    }
    linkName(k) {
      return (
        {
          wired: "Ethernet", plc: "PLC", bluetooth: "Bluetooth", zigbee:"Zigbee",
          band2_4: "2.4 GHz",
          band5: "5 GHz",
          band5_1: "5 GHz · 1",
          band5_2: "5 GHz · 2",
          band6: "6 GHz",
          band6_1: "6 GHz · 1",
          band6_2: "6 GHz · 2",
        }[k] || "—"
      );
    }
    icon(name) {
      const i = el("ha-icon");
      i.setAttribute("icon", "mdi:" + name);
      return i;
    }
    act(title, fn, cls = "", glyph = "") {
      const b = el("button", cls);
      b.type = "button";
      if (glyph) b.append(this.icon(glyph));
      b.append(el("span", "", title));
      b.disabled = this.busy;
      b.onclick = () => {
        if (!this.busy && this.account && this.isConnected && this.hass?.user?.is_admin) fn();
      };
      return b;
    }
    link(title, path) {
      const a = el("a", "", title + "  ↗");
      a.href = path;
      return a;
    }
    tile(title, glyph) {
      const section = el("section", "tile"),
        h = el("h2");
      h.append(this.icon(glyph), el("span", "", title));
      section.append(h);
      return section;
    }
    readout(tag, value, timestamp) {
      const field = el(tag, "", value ?? "—");
      if (value == null || value === "—" || !Number.isFinite(timestamp) || timestamp <= 0) return field;
      const date = new Date(timestamp * 1000);
      if (!Number.isFinite(date.getTime())) return field;
      const clock = date.toLocaleTimeString(this.ro ? "ro-RO" : "en-GB", {timeStyle: "medium"});
      const note = el("time", "cached", this.tr("Cached", "Memorat") + " · " + clock);
      note.dateTime = date.toISOString();
      note.title = this.date(timestamp, true);
      field.append(note);
      return field;
    }
    rateRows(sample) {
      return [
        [this.tr("Download", "Descărcare"), this.fmt(sample.down, " kB/s"), sample.cached?.down],
        [this.tr("Upload", "Încărcare"), this.fmt(sample.up, " kB/s"), sample.cached?.up],
      ];
    }
    rows(section, pairs) {
      for (const [k, v, timestamp] of pairs) {
        const a = el("div", "line");
        a.append(el("span", "", k), this.readout("b", v, timestamp));
        section.append(a);
      }
    }
    metrics(section, pairs) {
      const grid = el("div", "metrics");
      for (const [k, v, timestamp] of pairs) {
        const div = el("div");
        div.append(el("small", "", k), this.readout("strong", v, timestamp));
        grid.append(div);
      }
      section.append(grid);
    }
    confirm(title, body, ok, go) {
      const d = el("dialog"),
        actions = el("div", "actions");
      d.setAttribute("aria-label", title);
      d.append(el("h2", "", title), el("p", "", body), actions);
      actions.append(
        this.act(this.t("cancel"), () => d.close()),
        this.act(
          ok,
          () => {
            d.close();
            go();
          },
          "primary",
        ),
      );
      d.onclose = () => d.remove();
      this.shadowRoot.append(d);
      d.showModal();
    }
    clearAddresses() {
      clearTimeout(this.hideAddresses);
      this.addressRequest = (this.addressRequest || 0) + 1;
      this.nodeAddresses = null;
    }
    async showAddresses(toggle, feedback) {
      this.clearAddresses();
      const request = this.addressRequest;
      const paint = () => {
        for (const field of this.shadowRoot.querySelectorAll(".unit-address")) {
          field.hidden = !this.nodeAddresses;
          field.textContent = this.nodeAddresses
            ? this.nodeAddresses[field.dataset.node] || this.tr("MAC unavailable", "MAC indisponibil")
            : "";
        }
      };
      feedback.textContent = "";
      paint();
      if (!toggle.checked || !this.hass?.user?.is_admin) return;
      feedback.textContent = this.t("loading");
      try {
        const result = await this.hass.callWS({
          type: "tplink_deco_sms/node_addresses", entry_id: this.gw.entry_id,
        });
        if (request !== this.addressRequest || !toggle.isConnected) return;
        this.nodeAddresses = Object.fromEntries(
          Object.entries(result.addresses || {}).filter(([,v]) =>
            typeof v === "string" && /^(?:[0-9A-F]{2}:){5}[0-9A-F]{2}$/i.test(v)),
        );
        paint();
        feedback.textContent = this.tr(
          "Addresses hide automatically after one minute.",
          "Adresele se ascund automat după un minut.",
        );
        this.hideAddresses = setTimeout(() => {
          if (request !== this.addressRequest) return;
          toggle.checked = false;
          this.showAddresses(toggle, feedback);
        }, 60000);
      } catch {
        if (request !== this.addressRequest || !toggle.isConnected) return;
        toggle.checked = false;
        feedback.textContent = this.tr("Could not read node addresses.", "Adresele unităților nu au putut fi citite.");
      }
    }
    units(root, header, main) {
      const tr = this.tr.bind(this);
      root.classList.add("units");
      root.classList.toggle("dark", !!this.hass.themes?.darkMode);
      const mark = el("span", "unit-mark");
      mark.append(icon("wifi"));
      header.querySelector("h1").prepend(mark);
      main.className = "unit-stage";
      if (!this.gw || this.busy || !this.info || this.error) {
        main.append(this.center(this.busy ? "loading" : this.error ? "error" : "none", "inbox", !this.busy));
        return;
      }
      const mesh = this.info.mesh;
      const nodes = mesh?.nodes || [];
      const intro = el("div", "unit-heading"), copy = el("div");
      const feedback = el("p", "unit-note");
      feedback.setAttribute("role", "status");
      copy.append(
        el("h2", "", tr("Deco units", "Unități Deco")),
        el("p", "", nodes.length
          ? tr("Select a Deco to open its network overview.", "Alege o unitate Deco pentru a vedea detaliile rețelei.")
          : mesh?.polling === false
            ? tr("Mesh monitoring is paused. Open the gateway to continue.", "Monitorizarea mesh este suspendată. Deschide routerul pentru a continua.")
            : tr("No mesh units reported. You can still open the gateway.", "Nu s-au găsit unități mesh. Poți deschide routerul.")),
      );
      intro.append(copy);
      if (nodes.length) {
        const label = el("label", "unit-switch"), toggle = el("input");
        toggle.type = "checkbox";
        toggle.setAttribute("role", "switch");
        toggle.addEventListener("change", () => this.showAddresses(toggle, feedback));
        label.append(toggle, el("span", "", tr("Show MAC addresses", "Arată adresele MAC")));
        intro.append(label);
      }
      const grid = el("div", "unit-grid");
      for (const n of nodes.length ? nodes : [null]) {
        const primary = !n || n.master;
        const live = n ? n.online : this.gw.online;
        const title = n?.name || tr("Deco gateway", "Router Deco");
        const model = n?.model || this.gw.model;
        const role = primary ? tr("Main Deco", "Deco principal") : tr("Satellite", "Satelit");
        const action = tr("Open overview", "Deschide prezentarea");
        const card = this.act(action, () => {
          this.unitKey = n?.id || null;
          this.go("home");
        }, "unit-card" + (primary ? " main-unit" : ""));
        card.replaceChildren();
        const figure = el("span", "unit-visual");
        const image = el("img");
        image.alt = "";
        image.width = 640;
        image.height = 296;
        image.src = unitArtwork(primary, /(?:[45]G|M4|E4|S4|X50-OUTDOOR)/i.test(model || ""), live);
        const badge = el("span", "unit-role");
        badge.append(icon(primary ? "home" : "mesh"));
        figure.append(image, badge);
        const details = el("span", "unit-details");
        const description = [model && (/^deco\b/i.test(model) ? model : "Deco " + model), role].filter(Boolean).join(" · ");
        details.append(el("strong", "", title), el("span", "unit-description", description));
        if (n?.id) {
          const field = el("span", "unit-address");
          field.dataset.node = n.id;
          field.hidden = true;
          details.append(field);
        }
        const foot = el("span", "unit-footer"), link = el("span", "unit-action");
        link.append(icon("overview"), el("span", "", action));
        const status = el("span", "unit-status" + (live == null ? "" : live ? " up" : " down"),
          live == null ? tr("Unknown", "Necunoscut") : live ? "Online" : "Offline");
        foot.append(link, status);
        details.append(foot);
        card.append(figure, details);
        grid.append(card);
      }
      main.append(intro, grid, feedback);
    }
    tabs(root, locked) {
      const bar = el("div", "bar");
      const items = [
        ["home", "view-dashboard-outline", this.tr("Overview", "Acasă")],
        ["sms", "message-outline", "SMS"],
        ["clients", "devices", this.tr("Clients", "Clienți")],
        ["mobile", "signal-cellular-3", this.tr("Cellular", "Mobil")],
        ["router", "router-wireless", "Router"],
        ["alerts", "bell-outline", this.tr("Alerts", "Alerte")],
      ];
      for (const [key, glyph, label] of items) {
        const b = this.act(label, () => this.go(key), "", glyph);
        b.setAttribute("aria-current", String(this.tab === key));
        b.disabled ||= locked;
        bar.append(b);
      }
      root.insertBefore(bar, root.querySelector("main"));
    }
    go(key) {
      if (this.busy) return;
      clearTimeout(this.tick);
      this.clearAddresses();
      if (key === "units") this.unitKey = null;
      this.tab = key;
      this.open = this.page = this.draft = this.result = this.notice = null;
      this.view = "list";
      this.box = "inbox";
      this.cursors = [];
      this.error = false;
      this.query = "";
      this.filter = "all";
      this.clientControls = null;
      this.routerData = null;
      this.blueprints = null;
      this.history = null;
      if (key === "sms") this.load(true);
      else this.overview();
    }
    async overview(start = false, quiet = false) {
      if (this.busy || !this.account || this.tab === "sms") return;
      const n = ++this.seq;
      if (!quiet) {
        this.busy = true;
        this.error = false;
        this.render();
      }
      try {
        if (start || !this.gw) {
          const meta = await this.call("list_gateways", {});
          if (n !== this.seq) return;
          this.gateways = meta.gateways || [];
          this.gw = this.gateways.find((g) => g.entry_id === this.gw?.entry_id) || this.gateways[0];
        }
        if (!this.gw) return;
        const obj = await this.call("get_overview", { entry_id: this.gw.entry_id });
        if (n !== this.seq) return;
        this.info = obj;
        this.gw = obj.gateway;
        this.error = false;
        if (["home", "clients", "mobile", "router"].includes(this.tab) &&
            (!quiet || !this.history || Date.now()/1000 - this.history.end >= 300))
          await this.getHistory(n);
        if (!quiet && this.tab === "alerts") {
          try {
            const b = await this.hass.callWS({ type: "blueprint/list", domain: "automation" });
            if (n === this.seq) this.blueprints = b;
          } catch {
            if (n === this.seq) this.blueprints = null;
          }
        }
      } catch {
        if (n === this.seq) {
          this.error = true;
          this.info = null;
        }
      } finally {
        if (n === this.seq) {
          this.busy = false;
          if (!quiet || !this.shadowRoot.querySelector("dialog")) this.render();
          clearTimeout(this.tick);
          if (this.tab === "units" && this.isConnected && this.gw && !this.error)
            this.tick = setTimeout(() => this.updateUnits(), 30000);
          if (this.tab === "home" && this.isConnected)
            this.tick = setTimeout(() => this.updateHome(), 30000);
        }
      }
    }
    async updateUnits() {
      if (this.tab !== "units" || !this.isConnected || !this.gw) return;
      if (document.hidden || this.busy) {
        this.tick = setTimeout(() => this.updateUnits(), 30000);
        return;
      }
      // This reads the existing coordinator snapshot only. Do not fetch history
      // or disturb an open address toggle for routine traffic counter changes.
      const current = this.seq;
      try {
        const obj = await this.call("get_overview", { entry_id: this.gw.entry_id });
        if (current !== this.seq || this.tab !== "units") return;
        const signature = data => JSON.stringify([data.gateway?.online, data.mesh?.polling,
          data.mesh?.nodes?.map(n => [n.id, n.name, n.model, n.online, n.master])]);
        if (signature(obj) !== signature(this.info)) {
          const scroll = this.shadowRoot.querySelector("main")?.scrollTop || 0;
          this.info = obj;
          this.gw = obj.gateway;
          this.render();
          this.shadowRoot.querySelector("main").scrollTop = scroll;
        }
      } catch {
        if (current !== this.seq) return;
        this.info = null;
        this.error = true;
        this.render();
        return;
      }
      this.tick = setTimeout(() => this.updateUnits(), 30000);
    }
    updateHome() {
      if (this.tab !== "home" || !this.isConnected) return;
      if (document.hidden || this.shadowRoot.querySelector("dialog") || this.busy) {
        this.tick = setTimeout(() => this.updateHome(), 30000);
        return;
      }
      this.overview(false, true);
    }
    async perform(job, finish) {
      if (this.busy) return;
      const n = ++this.seq;
      this.busy = true;
      this.notice = null;
      this.render();
      let reply,
        ok = false;
      try {
        reply = await job();
        ok = true;
      } catch {
        if (n === this.seq)
          this.notice = [
            this.tr(
              "Could not verify the request. Check the current state before retrying.",
              "Rezultatul nu a putut fi verificat. Verifică starea înainte de a reîncerca.",
            ),
            true,
          ];
      }
      if (n !== this.seq) return;
      this.busy = false;
      if (ok) finish(reply);
      if (!this.busy) this.render();
    }
    permission() {
      const on = !this.gw.send_enabled,
        id = this.info.entities.send_enabled;
      if (!id) return;
      const title = on
        ? this.tr("Allow sending SMS", "Permite trimiterea de SMS-uri")
        : this.tr("Disable sending", "Dezactivează trimiterea");
      this.confirm(
        title,
        on
          ? this.tr(
              "Enabled automations can send SMS immediately. Carrier charges may apply.",
              "Automatizările active pot trimite SMS-uri imediat. Se pot aplica tarife.",
            )
          : this.tr(
              "This also stops SMS alerts from automations.",
              "Se opresc și alertele SMS din automatizări.",
            ),
        title,
        () => {
          this.perform(
            () =>
              this.hass.callWS({
                type: "call_service",
                domain: "switch",
                service: on ? "turn_on" : "turn_off",
                service_data: { entity_id: id },
              }),
            () => this.overview(),
          );
        },
      );
    }
    dispatchNew() {
      if (!this.gw.can_send) return;
      clearTimeout(this.tick);
      this.seq++;
      this.tab = "sms";
      this.open = this.page = null;
      this.box = "inbox";
      this.cursors = [];
      this.error = false;
      this.compose();
    }
    hub(main) {
      main.className = "hub";
      const wrap = el("div", "inside");
      main.append(wrap);
      const top = el("div", "mast");
      top.append(
        el(
          "h2",
          "",
          {
            home: this.tr("Network overview", "Rețeaua mea"),
            clients: this.tr("Online clients", "Clienți online"),
            mobile: this.tr("Cellular service", "Rețea mobilă"),
            router: this.tr("Router management", "Administrare router"),
            alerts: this.tr("SMS alerts", "Alerte SMS"),
          }[this.tab],
        ),
        this.act(
          this.busy ? this.t("loading") : this.t("refresh"),
          () => this.refreshPage(),
          "",
          "refresh",
        ),
      );
      wrap.append(top);
      if (this.notice) {
        const p = el("div", "callout" + (this.notice[1] ? " error" : ""), this.notice[0]);
        p.setAttribute("role", "status");
        wrap.append(p);
      }
      if (this.error || !this.info) {
        wrap.append(
          el(
            "div",
            "callout",
            this.busy
              ? this.t("loading")
              : this.tr(
                  "Could not read the Deco overview. Try Refresh.",
                  "Nu am putut citi datele Deco. Actualizează pagina.",
                ),
          ),
        );
        return;
      }
      if (!this.gw.online)
        wrap.append(
          el(
            "div",
            "callout error",
            this.tr(
              "Mobile status unavailable. The last local poll failed.",
              "Ultima actualizare locală a eșuat.",
            ),
          ),
        );
      if (this.tab === "home") this.home(wrap);
      else if (this.tab === "clients") this.clients(wrap);
      else if (this.tab === "mobile") this.mobile(wrap);
      else if (this.tab === "router") this.router(wrap);
      else if (this.tab === "alerts") this.alerts(wrap);
    }
    refreshPage() {
      this.notice = null;
      if (this.tab === "router") return this.inspect();
      if (["home","clients","mobile"].includes(this.tab) && this.info?.entities?.refresh)
        return this.perform(
          () =>
            this.hass.callWS({
              type: "call_service",
              domain: "button",
              service: "press",
              service_data: { entity_id: this.info.entities.refresh },
            }),
          () => this.overview(),
        );
      this.overview(true);
    }
    home(wrap) {
      const { mobile: m, mesh: w, gateway: g } = this.info,
        c = w.counts, health = w.health || {}, network = this.info.network || {};
      const hero = el("section", "banner"),
        txt = el("div"),
        actions = el("div", "heroActions");
      const title =
        g.unread_messages == null
          ? "SMS"
          : this.tr(
              g.unread_messages + " unread " + (g.unread_messages === 1 ? "message" : "messages"),
              g.unread_messages + (g.unread_messages === 1 ? " mesaj necitit" : " mesaje necitite"),
            );
      txt.append(
        el(
          "small",
          "",
          [m.operator, m.network_type?.toUpperCase(), this.fmt(m.signal_strength, "%")]
            .filter(Boolean)
            .join("   ·   "),
        ),
        el("h2", "", title),
        el(
          "small",
          "",
          this.tr("Inbox monitoring", "Verificare mesaje") + " · " + this.state(m.inbox_status),
        ),
      );
      actions.append(
        this.act(this.t("inbox"), () => this.go("sms"), "secondary", "inbox-arrow-down-outline"),
      );
      if (g.can_send)
        actions.append(this.act(this.t("new"), () => this.dispatchNew(), "primary", "pencil-outline"));
      else
        actions.append(
          this.act(
            this.tr("SMS settings", "Setări SMS"),
            () => this.go("alerts"),
            "primary",
            "cog-outline",
          ),
        );
      hero.append(txt, actions);
      wrap.append(hero);
      const cols = el("div", "cols"),
        net = this.tile(this.tr("Mesh network", "Rețea mesh"), "lan"),
        sim = this.tile(this.tr("SIM & alerts", "SIM și alerte"), "sim-outline");
      wrap.append(cols);
      cols.append(net, sim);
      if (w.available) {
        this.metrics(net, [
          [
            this.tr("Online nodes", "Unități online"),
            (c.online_nodes ?? "—") + " / " + (c.node_count ?? "—"),
          ],
          [this.tr("Discovered clients", "Clienți descoperiți"), c.tracked_clients],
        ]);
        this.rows(net, [
          ...this.rateRows(w),
          ...(w.traffic_coverage?.clients > 0 ? [[
            this.tr("Clients with both rates measured now", "Clienți cu ambele viteze la zi"),
            w.traffic_coverage.both + " / " + w.traffic_coverage.clients,
          ]] : []),
          ...this.cachedTrafficCount(w.traffic_coverage),
          [this.tr("Guest Wi-Fi", "Wi-Fi oaspeți"), this.flag(w.guest_wifi)],
          [this.tr("Source", "Sursă"), this.state(w.source)],
          [this.tr("Active uplink", "Conexiune activă"), this.wanLabel(m)],
        ]);
        net.append(
          this.act(this.tr("View clients", "Vezi clienții"), () => this.go("clients"), "", "devices"),
        );
      } else this.noMesh(net);
      this.metrics(sim, [
        [this.tr("Signal", "Semnal"), this.fmt(m.signal_strength, "%")],
        [
          this.tr("Data used", "Date folosite"),
          m.data_usage != null ? this.fmt(m.data_usage / 1048576, " GiB", 2) : "—",
        ],
      ]);
      this.rows(sim, [
        ["SIM", this.state(m.sim_status)],
        [this.tr("Cellular backup", "Rezervă mobilă"), this.flag(m.cellular_backup_enabled)],
        [this.tr("Sending allowed", "Trimitere permisă"), this.flag(g.send_enabled)],
        [this.tr("SMS alerts ready", "Alerte SMS disponibile"), this.flag(g.sms_ready)],
        [this.tr("Remaining", "Disponibil"), m.data_remaining == null ? "—" : this.fmt(m.data_remaining / 1048576, " GiB", 2)],
      ]);
      sim.append(
        this.act(
          this.tr("Set up alerts", "Configurează alerte"),
          () => this.go("alerts"),
          "",
          "bell-outline",
        ),
      );
      const selected = this.unitKey && w.nodes.find(n => n.id === this.unitKey);
      for (const n of w.nodes) {
        const t = this.tile(n.name, "router-wireless");
        if (n === selected) {
          t.classList.add("chosen-node");
          cols.prepend(t);
        } else cols.append(t);
        const info = el("div", "spread"),
          status = el("b", "", n.online == null ? "—" : n.online ? "Online" : "Offline");
        if (n.online != null) status.prepend(el("i", n.online ? "dotlive" : "dotbad"));
        info.append(
          el(
            "span",
            "muted",
            [n.model, n.master ? this.tr("Main", "Principal") : n.backhaul].filter(Boolean).join(" · "),
          ),
          status,
        );
        t.append(info);
        this.rows(t, [
          [n.clients_source === "client_list" ? this.tr("Discovered clients", "Clienți descoperiți") : this.tr("Clients", "Clienți"), n.clients],
          ["Internet", n.internet == null ? "—" : n.internet ? "Online" : "Offline"],
          ...(n.cached?.down || n.cached?.up ? this.rateRows(n) : [[
            this.tr("Traffic", "Trafic"),
            "↓ " + this.fmt(n.down, " kB/s") + "   ↑ " + this.fmt(n.up, " kB/s"),
          ]]),
          ["Firmware", n.firmware],
          ...[
            [this.tr("Parent", "Unitate părinte"), n.parent],
            ["CPU", this.fmt(n.cpu, "%"), n.cached?.cpu],
            ["RAM", this.fmt(n.memory, "%"), n.cached?.memory],
            ["TX", this.fmt(n.tx_rate, " Mbit/s")],
            ["RX", this.fmt(n.rx_rate, " Mbit/s")],
            ["2.4 GHz", n.counts?.band2_4_clients],
            ["5 GHz", n.counts?.band5_clients],
            ["6 GHz", n.counts?.band6_clients],
            ["Ethernet", n.counts?.wired_clients],
          ].filter(([,v])=>v!=null && v!=="—"),
        ]);
      }
      if (w.source) {
        const poll = this.tile(this.tr("Polling health","Starea citirilor"), "pulse");
        const summary = this.tile(this.tr("Network activity", "Activitatea rețelei"), "chart-bar");
        this.metrics(summary, [
          ["CPU", this.fmt(network.cpu, "%"), w.cached?.cpu],
          ["RAM", this.fmt(network.memory, "%"), w.cached?.memory],
        ]);
        const resourceSource = {
          node_list: this.tr("Node list", "Lista de unități"),
          resource_info: this.tr("Deco resource monitor", "Monitorul de resurse Deco"),
          resource_stats: this.tr("Deco statistics", "Statistici Deco"),
          mixed: this.tr("Multiple sources", "Surse multiple"),
          web: this.trafficSource("web"),
        }[w.resources_source];
        this.rows(summary,[
          ...(resourceSource ? [[this.tr("CPU and RAM source", "Sursă CPU și RAM"), resourceSource]] : []),
          [this.tr("Operating mode","Mod de funcționare"),this.state(network.operation_mode)],
          [this.tr("Clients online","Clienți online"),c.tracked_clients],
          ...(w.web?.status ? [[w.web.satellites ? this.tr("Main Deco web access","Acces web Deco principal") : this.tr("Web diagnostics","Diagnosticare web"),this.state(w.web.status)]] : []),
          ...(w.web?.satellites ? [[this.tr("Satellite web access","Acces web satelit"),this.state(w.web.satellites)]] : []),
          [this.tr("Enabled alerts","Alerte activate"),this.info.alerts?.enabled_alerts],
          [this.tr("Active alerts","Alerte în curs"),this.info.alerts?.active_alerts],
          [this.tr("Missing alert sources","Surse lipsă"),this.info.alerts?.missing_alerts],
        ]);
        for (const [prefix,title] of [["nodes",this.tr("Nodes","Unități")],["clients",this.tr("Clients","Clienți")]]) {
          const status = g.online ? health[prefix+"_status"] : "stale";
          this.rows(poll,[
            [title, this.state(status) + (g.online && health[prefix+"_ms"]!=null ? " · "+this.fmt(health[prefix+"_ms"]," ms") : "")],
            [this.tr("Last success","Ultima reușită"),this.date(health[prefix+"_success"],true)||"—"],
            [this.tr("Timeouts","Expirări"),health[prefix+"_timeouts"]],
            ...(health[prefix+"_error"] ? [[this.tr("Last error","Ultima eroare"),this.state(health[prefix+"_error"])]] : []),
          ]);
        }
        this.recoveryNote(poll, w);
        cols.append(summary,poll);
        this.charts(cols, [["CPU","cpu"],["RAM","memory"],[this.tr("Download","Descărcare"),"down"],[this.tr("Upload","Încărcare"),"up"]]);
      }
    }
    charts(parent, series) {
      const t=this.tile(this.tr("Last 24 hours","Ultimele 24 de ore"),"chart-timeline-variant");
      t.classList.add("wide");
      const grid=el("div","cols");
      for (const [label,key] of series) {
        const id=this.info.entities?.[key], cell=el("div");
        if (id) this.plot(cell,label,id);
        if (cell.querySelector("svg")) grid.append(cell);
      }
      if (!grid.childElementCount) return;
      t.append(grid,el("small","",this.tr("24 hours ago → now · minimum and maximum","Acum 24 de ore → acum · minim și maxim")));
      parent.append(t);
    }
    noMesh(t) {
      t.append(el("p","",this.info.mesh.polling === false
        ? this.tr("Local mesh monitoring is paused.", "Monitorizarea locală este suspendată.")
        : this.tr("No verified node or client list. Check the last local poll. SMS uses a separate status check.",
                  "Lista locală nu este confirmată. Verifică ultima citire. Starea SMS este verificată separat.")),
         this.link(this.tr("Integration settings","Setări integrare"),settingsPath));
    }
    state(x) {
      if (x == null) return "—";
      return (
        {
          standalone: this.tr("Local Deco","Deco local"),
          timeout: this.tr("Timed out", "Timp expirat"),
          connection_error: this.tr("Connection error", "Eroare de conexiune"),
          plugged: this.tr("Connected", "Conectat"),
          unplugged: this.tr("Disconnected", "Deconectat"),
          online: "Online", offline: "Offline",
          paused: this.tr("Paused","Suspendat"),
          off: this.tr("Off","Oprit"),
          fresh: this.tr("Current","La zi"),
          cached: this.tr("Cached","Din cache"),
          partial: this.tr("Partial","Parțial"),
          incomplete: this.tr("Incomplete","Incomplet"),
          skipped: this.tr("Skipped","Omis"),
          reused: this.tr("Reused", "Reutilizată"),
          http_error: this.tr("HTTP error", "Eroare HTTP"),
          router_error: this.tr("Router error", "Eroare router"),
          auth_failed: this.tr("Authentication failed","Autentificare eșuată"),
          certificate_changed: this.tr("Certificate changed","Certificatul s-a schimbat"),
          address_changed: this.tr("Address changed","Adresa s-a schimbat"),
          invalid_response: this.tr("Invalid response","Răspuns nevalid"),
          unsupported: this.tr("Unsupported","Incompatibil"),
          no_data: this.tr("No data","Fără date"),
          unavailable: this.tr("Unavailable","Indisponibil"),
          stale: this.tr("Stale","Date expirate"),
          check_channels: this.tr("Review channel selection","Verifică alegerea canalelor"),
          use_router_recommendation: this.tr("Review the recommended channel","Verifică recomandarea routerului"),
          matches_recommendation: this.tr("Matches recommendation","Conform recomandării"),
          use_1_6_11: this.tr("Consider channels 1, 6 or 11","Verifică canalele 1, 6 sau 11"),
          prefer_20_mhz: this.tr("Consider 20 MHz","Ia în calcul 20 MHz"),
          ok: this.tr("Available", "Disponibil"),
          ready: this.tr("Ready", "Pregătit"),
          not_advertised: this.tr("Not advertised", "Neraportat"),
          disabled: this.tr("Disabled", "Dezactivat"),
          enabled: this.tr("Enabled", "Activat"),
          stand_by: "Standby",
          checking: this.tr("Checking", "În curs"),
          optimizable: this.tr("Can optimize", "Se poate optimiza"),
          optimal: this.tr("Optimal", "Optim"),
          idle: this.tr("Idle", "Inactiv"),
        }[x] || String(x).replaceAll("_", " ")
      );
    }
    recoveryNote(tile, mesh) {
      if (mesh.health?.clients_status !== "timeout") return;
      const note=el("div","callout error");
      note.append(el("b","",this.tr("Client list timed out","Citirea listei de clienți a expirat")));
      const sample=mesh.last_client_sample;
      if (sample && Number.isInteger(sample.total))
        note.append(el("div","",this.tr("Last complete count","Ultimul număr confirmat")+
          " · "+sample.total+" · "+this.date(sample.time,true)));
      note.append(el("div","",this.tr(
        "Presence alerts are paused until a complete list is available.",
        "Alertele de prezență sunt suspendate până la primirea unei liste complete.")));
      if(mesh.retry_at)
        note.append(el("div","",this.tr("Automatic recheck","Reverificare automată")+" · "+this.date(mesh.retry_at,true)));
      tile.append(note);
    }
    trafficSource(key) {
      return {
        client_list: this.tr("Client list", "Lista de clienți"),
        speed_table: this.tr("Speed table", "Tabelul de viteze"),
        web: this.tr("Deco web interface", "Interfața web Deco"),
      }[key];
    }
    cachedTrafficCount(coverage) {
      return coverage?.cached_clients > 0 ? [[
        this.tr("Clients with cached rates", "Clienți cu viteze memorate"), coverage.cached_clients,
      ]] : [];
    }
    trafficCoverage(tile, w) {
      const coverage = w.traffic_coverage;
      if (!coverage?.clients || coverage.clients !== w.counts.tracked_clients) return;
      const area = el("div", "traffic"),
        meters = el("div", "meters"),
        details = el("details", "details"),
        table = el("table"),
        down = this.tr("Download", "Descărcare"),
        up = this.tr("Upload", "Încărcare");
      for (const [title, count] of [[down, coverage.down], [up, coverage.up]]) {
        const label = el("label"), meter = el("progress");
        meter.setAttribute("aria-label", title);
        meter.max = coverage.clients;
        meter.value = count;
        label.append(el("span", "", title), el("b", "", count + " / " + coverage.clients), meter);
        meters.append(label);
      }
      details.append(el("summary", "", this.tr("Traffic sources", "Surse de trafic")));
      const header = table.createTHead().insertRow();
      for (const title of [this.tr("Source", "Sursă"), down, up]) {
        const cell = el("th", "", title);
        cell.scope = "col";
        header.append(cell);
      }
      const body = table.createTBody();
      for (const key of ["client_list", "speed_table", "web"]) {
        const row = body.insertRow(), title = el("th", "", this.trafficSource(key));
        title.scope = "row";
        row.append(title, el("td", "", coverage[key+"_down"]), el("td", "", coverage[key+"_up"]));
      }
      details.append(table);
      this.rows(details, [
        [this.tr("Both rates current", "Ambele viteze la zi"), coverage.both],
        [this.tr("One current rate", "O singură viteză la zi"), coverage.partial],
        [this.tr("No current readings", "Fără citiri curente"), coverage.missing],
      ]);
      area.append(el("b", "", this.tr("Current traffic readings", "Citiri curente de trafic")), meters);
      this.rows(area, this.cachedTrafficCount(coverage));
      if (coverage.cached_clients > 0)
        area.append(el("p", "", this.tr(
          "The bars and source counts exclude cached rates. A dash means no reading.",
          "Barele și numărul de citiri pe surse exclud vitezele memorate. Linia indică lipsa unei citiri.",
        )));
      else if (coverage.both < coverage.clients)
        area.append(el("p", "", this.tr(
          "A dash means no reading. Each total requires a rate for every connected client in that direction.",
          "Linia indică lipsa unei citiri. Fiecare total necesită o măsurătoare pentru toți clienții conectați în direcția respectivă.",
        )));
      area.append(details);
      tile.append(area);
    }
    clients(wrap) {
      const w = this.info.mesh,
        c = w.counts;
      this.watchlist(wrap,w);
      if (!w.available) {
        this.noMesh(wrap);
        return;
      }
      const tile = this.tile(this.tr("Connected devices", "Dispozitive conectate"), "devices");
      wrap.append(tile);
      this.metrics(tile, [
        [this.tr("Online", "Online"), c.tracked_clients],
        ["2.4 GHz", c.band2_4_clients], ["5 GHz", c.band5_clients],
        ...(c.band6_clients ? [["6 GHz", c.band6_clients]] : []),
        ...(c.iot_clients ? [["IoT",c.iot_clients]] : []),
        [this.tr("Main", "Principală"), c.main_clients],
        [this.tr("Guest", "Oaspeți"), c.guest_clients],
        ["Ethernet", c.wired_clients],
      ]);
      this.recoveryNote(tile, w);
      if (w.health?.clients_status !== "timeout" && this.info.network?.client_health && this.info.network.client_health !== "ok")
        tile.append(el("div","callout error",this.tr("Client data is incomplete or changed in bulk. Presence alerts are paused.",
                                                    "Lista este incompletă sau s-a schimbat brusc. Alertele de prezență sunt suspendate.")));
      if (Number.isInteger(c.tracked_clients)) {
        const comparison = w.speed_comparison;
        const rows = [];
        if (Number.isInteger(w.reported)) {
          rows.push([this.tr("Reported by nodes","Raportați de unități"), w.reported]);
        } else {
          tile.append(el("p","muted",this.tr(
            "The total comes from the connected device list. The nodes did not supply a separate total.",
            "Totalul provine din lista dispozitivelor conectate. Unitățile nu au furnizat un total separat.")));
        }
        if (comparison && Number.isInteger(comparison.matched)) {
          rows.push([this.tr("Clients matched in speed table","Clienți găsiți în tabelul de viteze"),
                     comparison.matched+" / "+c.tracked_clients]);
          if (comparison.extra)
            rows.push([this.tr("Unmatched speed table rows","Rânduri fără corespondent în lista de clienți"), comparison.extra]);
        }
        if(rows.length) this.rows(tile,rows);
      }
      if (Number.isInteger(w.reported) && Number.isInteger(c.tracked_clients) && w.reported !== c.tracked_clients)
        tile.append(
          el(
            "p",
            "",
            this.tr(
              "Nodes reported " +
                (w.reported ?? "—") +
                " clients. The local client list differs.",
              "Unitățile au raportat " +
                (w.reported ?? "—") +
                " clienți. Lista locală este diferită.",
            ),
          ),
        );
      const coverage = w.coverage;
      if (coverage?.gap || coverage?.nodes?.some(n=>n.tracked!==n.reported)) {
        const differences = (coverage.nodes || []).filter(n=>n.reported!=null && n.tracked!==n.reported).map((n) => [
          n.name,
          this.tr(
            n.tracked + " of " + n.reported + " tracked",
            n.tracked + " din " + n.reported + " monitorizați",
          ),
        ]);
        const networkLabels = {
          main: this.tr("Main", "Principală"),
          guest: this.tr("Guest", "Oaspeți"),
          iot: "IoT",
        };
        const missing = [
          ...Object.entries(coverage.networks || {}).map(([k, v]) => networkLabels[k] + " × " + v),
          ...Object.entries(coverage.links || {}).map(([k, v]) => this.linkName(k) + " × " + v),
        ];
        if (missing.length)
          differences.push([this.tr("Count difference", "Diferență de număr"), missing.join(" · ")]);
        if (differences.length) this.rows(tile, differences);
      }
      const tools = el("div", "filter"),
        q = el("input"),
        filter = el("select"),
        list = el("div", "clients");
      q.type = "search";
      q.placeholder = this.tr("Find a device or node", "Caută un dispozitiv sau o unitate");
      q.setAttribute("aria-label", q.placeholder);
      q.value = this.query || "";
      filter.setAttribute("aria-label", this.tr("Connection", "Conexiune"));
      for (const [key, label] of [
        ["all", this.tr("All", "Toate")],
        ["main", this.tr("Main", "Principală")],
        ["guest", this.tr("Guest", "Oaspeți")],
        ["iot", "IoT"], ["watched", this.tr("Monitored","Monitorizate")],
        ["wired", "Ethernet"],
        ["band2_4", "2.4 GHz"],
        ["band5", "5 GHz"],
        ["band6", "6 GHz"],
      ])
        filter.add(new Option(label, key, false, this.filter === key));
      tools.append(q, filter);
      const fresh = w.health?.clients_status == null || w.health.clients_status === "ok";
      if(fresh) {
        this.trafficCoverage(tile, w);
        tile.append(tools, list);
      }
      const render = () => {
        this.query = q.value;
        this.filter = filter.value;
        list.replaceChildren();
        for (const n of w.clients) {
          if (![n.name, n.node].join(" ").toLowerCase().includes(q.value.toLowerCase().trim()))
            continue;
          if (
            !["all", n.network, n.link, ...(n.links||[]), ...(w.watch?.[n.id] ? ["watched"] : [])].includes(filter.value) &&
            !n.link?.startsWith(filter.value + "_")
          )
            continue;
          const row = el("div", "device"),
            l = el("span"),
            r = el("span");
          l.append(
            el("b", "", n.name),
            el("small", "", [n.node, n.network, (n.links?.length ? n.links.map(k=>this.linkName(k)).join(" + ") : this.linkName(n.link))].filter(Boolean).join(" · ")),
          );
          r.append(
            this.readout("small", "↓ " + this.fmt(n.down, " kB/s"), n.down != null && n.cached?.down),
            this.readout("small", "↑ " + this.fmt(n.up, " kB/s"), n.up != null && n.cached?.up),
          );
          row.append(l, r);
          if (n.id) {
            const details=el("details","details");
            details.append(el("summary","",this.tr("Details","Detalii")+(w.watch?.[n.id] ? this.tr(" · Monitored"," · Monitorizat") : "")));
            const speed=(v)=>this.fmt(v," Mbit/s");
            this.rows(details,[
              ...this.rateRows(n).filter(([, , timestamp]) => timestamp),
              [this.tr("Download source", "Sursă descărcare"), this.trafficSource(n.down_source)],
              [this.tr("Upload source", "Sursă încărcare"), this.trafficSource(n.up_source)],
              ["TX",speed(n.tx_rate)],["RX",speed(n.rx_rate)],[this.tr("Signal","Semnal"),this.fmt(n.signal_dbm," dBm")],
              [this.tr("Isolation","Izolare"),this.flag(n.isolation)],["Mesh",this.flag(n.mesh)],
              [this.tr("Preferred node","Unitate preferată"),n.preferred_node],
              [this.tr("Preferred band","Bandă preferată"),n.preferred_band],
              [this.tr("Priority","Prioritate"),this.flag(n.priority)],
              [this.tr("Priority remaining","Prioritate rămasă"),this.fmt(n.priority_remaining == null ? null : n.priority_remaining/60," min")],
              [this.tr("Speed limit","Limită de viteză"),this.flag(n.speed_limit)],
              [this.tr("Download limit","Limită descărcare"),this.fmt(n.download_limit," kbit/s")],
              [this.tr("Upload limit","Limită încărcare"),this.fmt(n.upload_limit," kbit/s")],
            ].filter(([,v])=>v!=null&&v!=="—"));
            details.append(this.act(w.watch?.[n.id] ? this.tr("Stop monitoring","Oprește monitorizarea") : this.tr("Monitor device","Monitorizează dispozitivul"),
              ()=>this.setWatch(n.id,n.name,!w.watch?.[n.id])));
            row.append(details);
          }
          list.append(row);
        }
        if (!list.childElementCount)
          list.append(el("p", "", this.tr("No matching devices.", "Niciun rezultat.")));
      };
      const trends=el("div");
      trends.style.marginTop="16px";
      this.charts(trends,[[this.tr("Clients","Clienți"),"tracked_clients"],["2.4 GHz","band2_4_clients"],["5 GHz","band5_clients"],["Ethernet","wired_clients"]]);
      if(trends.childElementCount) wrap.append(trends);
      q.oninput = filter.onchange = render;
      if(fresh) render();
    }
    setWatch(id,name,enabled) {
      const title=enabled?this.tr("Monitor device","Monitorizează dispozitivul"):this.tr("Stop monitoring","Oprește monitorizarea");
      const note=enabled?this.tr("Adds a presence tracker and supported device sensors. Choose SMS rules separately under Alerts.",
        "Adaugă prezența și senzorii disponibili. Alege separat regulile SMS în Alerte."):
        this.tr("Stops presence events and client alerts. Existing entity history remains in Home Assistant.",
        "Oprește evenimentele și alertele dispozitivului. Istoricul rămâne în Home Assistant.");
      this.confirm(title,[name,note].join("\n\n"),title,()=>this.perform(()=>this.hass.callWS({
        type:"tplink_deco_sms/watch",entry_id:this.gw.entry_id,client_id:id,enabled
      }),()=>this.overview()));
    }
    watchlist(wrap,w) {
      const selected=Object.entries(w.watch||{});
      if(!w.source && !selected.length) return;
      const t=this.tile(this.tr("Monitored devices","Dispozitive monitorizate"),"eye-outline");
      t.style.marginBottom="16px";
      if(!selected.length)
        t.append(el("p","",this.tr("Open Details below to monitor a device. You can then enable offline, reconnection or roaming alerts separately.",
          "Deschide Detalii pentru a monitoriza un dispozitiv. Apoi poți activa separat alerte pentru deconectare, reconectare și roaming.")));
      for(const [id,name] of selected) {
        const row=el("div","watch"), main=el("div"), device=w.watched?.[id]||{};
        const state=device.online==null ? this.tr("Waiting for data","În așteptare") : device.online ? "Online" : "Offline";
        main.append(el("b","",name),el("small","",[state,device.node,device.last_seen?this.tr("Last seen ","Ultima conectare ")+this.date(device.last_seen,true):null].filter(Boolean).join(" · ")));
        row.append(main,this.act(this.tr("Stop monitoring","Oprește monitorizarea"),()=>this.setWatch(id,name,false)));
        t.append(row);
        const ids=this.info.client_entities?.[id];
        if(ids && Object.values(ids).some(Boolean)){
          const fold=el("details","details"), plots=el("div","cols");
          fold.append(el("summary","",this.tr("Device history · 24 h","Istoric dispozitiv · 24 h")),plots);
          fold.ontoggle=async()=>{
            if(!fold.open||plots.childElementCount)return;
            plots.append(el("small","",this.t("loading")));
            const view=this.seq, end=Date.now()/1000, start=end-86400;
            try {
              const data=await this.hass.callWS({type:"history/history_during_period",
                start_time:new Date(start*1000).toISOString(),end_time:new Date(end*1000).toISOString(),
                entity_ids:Object.values(ids).filter(Boolean),no_attributes:false,significant_changes_only:false});
              if(view!==this.seq||!fold.isConnected)return;
              plots.replaceChildren();
              for(const [label,key] of [[this.tr("Download","Descărcare"),"down"],[this.tr("Upload","Încărcare"),"up"],[this.tr("Signal","Semnal"),"signal_dbm"]]){
                const cell=el("div");
                this.plot(cell,label,ids[key],{start,end,data});
                if(cell.querySelector("svg"))plots.append(cell);
              }
            } catch { plots.replaceChildren(); }
            if(!plots.childElementCount)plots.append(el("small","",this.tr("No recorded readings available yet.","Nu există încă date în istoric.")));
          };
          t.append(fold);
        }
      }
      if(w.events?.length) {
        const details=el("details","details");
        details.append(el("summary","",this.tr("Recent changes","Modificări recente")));
        const text={first_seen:this.tr("First seen","Dispozitiv nou"),connected:this.tr("Reconnected","Reconectat"),
          disconnected:this.tr("Disconnected","Deconectat"),roamed:this.tr("Changed node","A schimbat unitatea")};
        this.rows(details,w.events.map(e=>[this.date(e.timestamp,true),
          (w.watch?.[e.client_id]||w.clients?.find(x=>x.id===e.client_id)?.name||this.tr("Device","Dispozitiv"))+" · "+text[e.event]]));
        t.append(details);
      }
      wrap.append(t);

    }
    async getHistory(n) {
      this.history = null;
      const ids=this.info.entities||{};
      const keys=this.tab==="router" ? ["security_incidents"] : this.tab==="mobile" ? ["signal_strength","data_usage","downlink_rate","uplink_rate","rsrp","rsrq","snr","data_used_percent"] :
        this.tab==="clients" ? ["tracked_clients","band2_4_clients","band5_clients","wired_clients"] : ["cpu","memory","down","up"];
      const values=keys.map(k=>ids[k]).filter(Boolean);
      if (!values.length) return;
      const end = Date.now() / 1000,
        start = end - 86400;
      try {
        const data = await this.hass.callWS({
          type: "history/history_during_period",
          start_time: new Date(start * 1000).toISOString(),
          end_time: new Date(end * 1000).toISOString(),
          entity_ids: values,
          no_attributes: this.tab !== "home",
          significant_changes_only: false,
        });
        if (n === this.seq) this.history = { start, end, data };
      } catch {}
    }
    plot(parent, title, id, history=this.history) {
      const samples = history?.data?.[id];
      if (!Array.isArray(samples)) return;
      // Recorder keeps cached sensor states. Leave a gap until the next live sample.
      const measured = (p) => p.a?.cached !== true && p.s != null && Number.isFinite(+p.s);
      const selection = samples.filter((p) => Number.isFinite(p.lu) && measured(p));
      if (!selection.length) return;
      const [min, max] = selection.reduce(
        ([lo, hi], p) => [Math.min(lo, +p.s), Math.max(hi, +p.s)],
        [Infinity, -Infinity],
      );
      const unit = this.hass.states?.[id]?.attributes?.unit_of_measurement || "";
      const head = el("div", "line");
      head.append(
        el("span", "", title),
        el("b", "", this.fmt(min, "", 3) + " – " + this.fmt(max, " " + unit, 3)),
      );
      parent.append(head);
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "chart");
      svg.setAttribute("viewBox", "0 0 600 90");
      svg.setAttribute("preserveAspectRatio", "none");
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", head.innerText || title);
      const { start, end } = history,
        x = (t) => Math.max(0, Math.min(600, (600 * (t - start)) / (end - start))).toFixed(2);
      let path = "",
        valid = false;
      for (const row of samples) {
        if (!Number.isFinite(row.lu)) continue;
        if (valid) path += "H" + x(row.lu);
        if (!measured(row)) {
          valid = false;
          continue;
        }
        const y = min === max ? 45 : (82 - (74 * (+row.s - min)) / (max - min)).toFixed(2);
        path += valid ? "V" + y : "M" + x(row.lu) + " " + y;
        valid = true;
      }
      if (valid) path += "H600";
      const line = document.createElementNS(svg.namespaceURI, "path");
      line.setAttribute("d", path);
      line.setAttribute("stroke-width", "2");
      line.setAttribute("vector-effect", "non-scaling-stroke");
      svg.append(line);
      parent.append(svg);
    }
    mobile(wrap) {
      const { mobile: m, entities: e, gateway: g } = this.info,
        tr = (en, ro) => this.tr(en, ro),
        stamp = (value) => this.date(value, true) || "—",
        gib = (value) => value == null ? "—" : this.fmt(value / 1048576, " GiB", 2),
        yes = (value) => value == null ? "—" : value ? tr("Yes", "Da") : tr("No", "Nu"),
        cols = el("div", "cols");
      const optional = (tile, rows) =>
        this.rows(tile, rows.filter(([, value]) => value != null && value !== "—"));

      const usage = this.tile(tr("Data allowance", "Trafic de date"), "chart-areaspline");
      this.metrics(usage, [
        [tr("Remaining", "Disponibil"), gib(m.data_remaining)],
        [tr("Used", "Consumat"), this.fmt(m.data_used_percent, "%", 2)],
      ]);
      if (Number.isFinite(m.data_used_percent)) {
        const progress = el("progress");
        progress.setAttribute("aria-label", tr("Data used", "Date consumate"));
        progress.max = 100;
        progress.value = Math.min(100, Math.max(0, m.data_used_percent));
        progress.style.cssText = "width:100%;height:13px;accent-color:" +
          (m.data_used_percent >= 95 ? "var(--bad)" : m.data_used_percent >= 80 ? "#b77700" : "var(--teal)");
        usage.append(progress);
      }
      this.rows(usage, [
        [tr("Data used", "Date consumate"), gib(m.data_usage)],
        [tr("Allowance", "Limită"), gib(m.data_allowance)],
      ]);
      optional(usage, [
        [tr("Counting period", "Perioada de calcul"),
          m.data_limit_mode === "monthly" ? tr("Monthly", "Lunar") :
            m.data_limit_mode === "total" ? tr("Total", "Total") : null],
        [tr("Billing day", "Ziua de facturare"), m.billing_day],
        [tr("Estimated reset", "Resetare estimată"), m.billing_reset_date],
        [tr("Data cutoff", "Oprire la atingerea limitei"), this.flag(m.data_limit_enabled)],
        [tr("Deco warning", "Avertizare Deco"), this.fmt(m.data_warning_percent, "%")],
        [tr("Deco SMS warning", "Avertizare SMS Deco"), this.flag(m.data_sms_alert)],
        [tr("Deco app notification", "Notificare în aplicația Deco"), this.flag(m.data_push_alert)],
      ]);
      usage.append(el("p", "", tr(
        "Usage comes from the Deco counter and may differ from your carrier’s bill.",
        "Consumul măsurat de Deco poate diferi de cel facturat de operator.",
      )));
      if (m.data_sms_alert === true)
        usage.append(el("div", "callout", tr(
          "Deco SMS warnings are on. Check for duplicate data alerts before enabling them here.",
          "Avertizările SMS ale routerului sunt active. Verifică dacă există alerte duplicate înainte de a le activa și aici.",
        )));

      const wan = this.tile(tr("Internet connection", "Conexiune la internet"), "wan");
      this.rows(wan, [
        [tr("Active uplink", "Conexiune activă"), this.wanLabel(m)],
        [tr("Backup enabled", "Rezervă activată"), this.flag(m.cellular_backup_enabled)],
        [tr("Using cellular backup", "Rezervă mobilă în uz"), yes(m.failover_active)],
        ["Ethernet WAN", this.state(m.ethernet_wan)],
        [tr("Cellular WAN", "WAN mobil"), this.state(m.cellular_wan)],
      ]);
      const seconds = m.cellular_seconds;
      optional(wan, [
        [tr("Status source", "Sursa stării"), ({
          mesh: tr("Main Deco", "Deco principal"), wan: "WAN",
          wan_link: tr("Wired WAN and main Deco", "WAN prin cablu și Deco principal"),
          mesh_and_wan: tr("Main Deco and WAN", "Deco principal și WAN"),
          conflict: tr("Conflicting readings", "Date contradictorii"),
        })[m.uplink_source]],
        [tr("WAN cable", "Cablu WAN"), m.wan_link_status ? this.state(m.wan_link_status) : null],
        ["WAN IPv4", m.wan_link_ipv4 ? this.state(m.wan_link_ipv4) : null],
        ["WAN IPv6", m.wan_link_ipv6 ? this.state(m.wan_link_ipv6) : null],
        [tr("Outage detection", "Detectarea întreruperilor"),
          ({dns:"DNS", dns_and_ping:"DNS + ping"})[m.detection_mode]],
        [tr("First observed", "Observată din"), stamp(m.uplink_since)],
        [tr("Last change", "Ultima schimbare"), stamp(m.last_switch_time)],
        [tr("Time on cellular", "Timp pe date mobile"),
          m.active_uplink === "cellular" && Number.isFinite(seconds)
            ? seconds < 60 ? this.fmt(seconds, " s", 0)
              : (seconds >= 3600 ? Math.floor(seconds / 3600) + " h " : "") + Math.floor(seconds % 3600 / 60) + " min"
            : null],
      ]);
      if (m.backup_failed === true)
        wan.append(el("div", "callout error", tr(
          "Both the wired connection and cellular backup are offline.",
          "Conexiunea prin cablu și rezerva mobilă sunt indisponibile.",
        )));
      else if (m.active_uplink == null && "active_uplink" in m)
        wan.append(el("p", "", tr(
          "The Deco has not confirmed which connection carries internet traffic. Signal strength alone cannot identify the route.",
          "Deco nu a confirmat conexiunea folosită pentru internet. Intensitatea semnalului nu indică ruta folosită.",
        )));
      this.metrics(wan, [
        [tr("Mobile download", "Descărcare mobilă"), this.fmt(m.downlink_rate, " kbit/s")],
        [tr("Mobile upload", "Încărcare mobilă"), this.fmt(m.uplink_rate, " kbit/s")],
      ]);

      const radio = this.tile(tr("Mobile network", "Rețea mobilă"), "signal-cellular-3");
      this.metrics(radio, [
        ["Operator", m.operator],
        [tr("Signal", "Semnal"), this.fmt(m.signal_strength, "%")],
      ]);
      this.rows(radio, [
        ["SIM", this.state(m.sim_status)],
        [tr("Network", "Rețea"), m.network_type?.toUpperCase()],
        [tr("Mobile data", "Date mobile"), this.flag(m.mobile_data)],
        ["Roaming", this.flag(m.roaming_status)],
        [tr("Data roaming allowed", "Roaming de date permis"), yes(m.data_roaming)],
      ]);
      const mode = {
        only_lte: tr("LTE only", "Doar LTE"), prefer_lte: tr("Prefer LTE", "Preferă LTE"),
        only_5g: tr("5G only", "Doar 5G"), prefer_5g: tr("Prefer 5G", "Preferă 5G"),
        only_wcdma: tr("3G only", "Doar 3G"),
      };
      const selection = {automatic: tr("Automatic", "Automat"), manual: "Manual"};
      optional(radio, [
        [tr("Preferred network", "Rețea preferată"), mode[m.network_mode]],
        [tr("Carrier selection", "Selectarea operatorului"), selection[m.carrier_selection]],
        [tr("Band selection", "Selectarea benzilor"), selection[m.band_selection]],
        [tr("Selected bands", "Benzi selectate"), m.selected_bands],
        [tr("LTE signal", "Semnal LTE"), this.fmt(m.signal_strength_lte, "%")],
        [tr("Active LTE bands", "Benzi LTE active"), m.lte_band],
        [tr("Primary cell band", "Banda celulei principale"), m.primary_cell],
        ["PCI", m.lte_pci],
        ["EARFCN", m.lte_earfcn],
        ["RSRP", this.fmt(m.rsrp, " dBm", 2)],
        ["RSRQ", this.fmt(m.rsrq, " dB", 2)],
        ["RSSI", this.fmt(m.rssi, " dBm", 2)],
        ["SNR", this.fmt(m.snr, " dB", 2)],
        [tr("Transmit power", "Putere de emisie"), this.fmt(m.tx_power, " dBm", 2)],
        [tr("SIM PIN protection", "Protecție PIN SIM"), this.flag(m.pin_lock)],
        [tr("Automatic unlock", "Deblocare automată"), this.flag(m.auto_unlock)],
        [tr("Unlock attempts left", "Încercări de deblocare rămase"), m.pin_attempts],
      ]);

      const sms = this.tile(tr("SMS and polling", "SMS și verificări"), "message-text-clock-outline");
      const statuses = {
        sent: this.t("sent"), sending: this.t("sending"), failed: tr("Failed", "Eșec"),
        unknown: tr("Unconfirmed", "Neconfirmat"), error: tr("Error", "Eroare"),
        blocked: tr("Blocked", "Blocat"),
      };
      this.rows(sms, [
        [tr("SMS alerts ready", "Alerte SMS pregătite"), yes(g.sms_ready)],
        [tr("Last submission", "Ultima trimitere"), statuses[m.last_sms_result]],
        [tr("Last result time", "Ora ultimului rezultat"), stamp(m.last_sms_time)],
      ]);
      if (m.last_sms_reason)
        sms.append(el("div", "callout error", this.smsExplanation(m.last_sms_reason)));
      if (m.last_sms_result === "sent")
        sms.append(el("p", "", tr(
          "The modem accepted this SMS. Delivery to the recipient is unconfirmed.",
          "Modemul a acceptat SMS-ul. Livrarea către destinatar nu este confirmată.",
        )));
      this.rows(sms, [
        [tr("Last inbox check", "Ultima verificare a mesajelor"), stamp(m.last_inbox_check)],
        [tr("Inbox total", "Total primite"), m.inbox_total],
        [tr("Sent total", "Total trimise"), m.outbox_total],
        [tr("Unread", "Necitite"), m.unread_messages],
        [tr("Backup profile", "Profil de rezervă"), this.state(m.backup_status)],
        ["SMS", this.state(m.sms_status)],
        [this.t("inbox"), this.state(m.inbox_status)],
        ["Modem", this.state(m.modem_status)],
        [tr("Usage", "Consum"), this.state(m.data_status)],
        [tr("Poll interval", "Interval de verificare"), this.fmt(g.interval, " s")],
      ]);
      sms.append(el("p", "", tr(
        "Folder totals reflect the latest validated mailbox reads.",
        "Totalurile corespund ultimelor citiri validate ale folderelor.",
      )));

      const graph = this.tile(tr("Last 24 hours", "Ultimele 24 de ore"), "chart-timeline-variant");
      graph.classList.add("wide");
      const plots = el("div", "cols");
      for (const [label, id] of [
        [tr("Signal", "Semnal"), e.signal_strength],
        [tr("Data used", "Date consumate"), e.data_usage],
        [tr("Download", "Descărcare"), e.downlink_rate],
        [tr("Upload", "Încărcare"), e.uplink_rate],
        ["RSRP", e.rsrp], ["RSRQ", e.rsrq], ["SNR", e.snr],
        [tr("Allowance used", "Procent consumat"), e.data_used_percent],
      ]) {
        if (!id) continue;
        const plot = el("div");
        this.plot(plot, label, id);
        if (plot.querySelector("svg")) plots.append(plot);
      }
      if (plots.childElementCount) {
        graph.append(plots, el("small", "", tr(
          "24 hours ago → now · minimum and maximum",
          "Acum 24 de ore → acum · minim și maxim",
        )));
      } else {
        graph.append(el("p", "", tr("No recorded readings available yet.", "Nu există încă date în istoric.")));
      }
      cols.append(usage, wan, radio, sms, graph);
      wrap.append(cols);
    }
    smsExplanation(reason) {
      if (!this.ro) return reason;
      return ({
        "Unknown modem error": "Eroare necunoscută a modemului",
        "General modem error": "Eroare generală a modemului",
        "Modem busy": "Modem ocupat",
        "Insufficient message memory": "Memorie insuficientă pentru mesaje",
        "SMS unsupported": "Serviciul SMS nu este acceptat",
        "SIM error": "Eroare SIM",
        "No SIM card": "Cartela SIM lipsește",
        "SIM locked": "Cartela SIM este blocată",
        "Mobile network error": "Eroare de rețea mobilă",
        "No mobile network": "Nu există rețea mobilă",
        "No mobile service": "Serviciul mobil lipsește",
        "Mobile network timeout": "Rețeaua mobilă nu a răspuns la timp",
        "Mobile network unavailable": "Rețeaua mobilă este indisponibilă",
        "Temporary modem error": "Eroare temporară a modemului",
        "Message capacity limit reached": "S-a atins limita de mesaje",
        "Modem did not specify a known failure reason": "Modemul nu a indicat un motiv cunoscut",
        "Submission unconfirmed. Check Sent before retrying.": "Trimitere neconfirmată. Verifică mesajele trimise înainte de a reîncerca.",
        "SMS submission failed.": "Trimiterea SMS-ului a eșuat.",
      })[reason] || reason;
    }
    installBP(file) {
      const path = "tplink_deco_sms/" + file;
      this.perform(
        () =>
          this.hass.callWS({
            type: "blueprint/save",
            domain: "automation",
            path,
            yaml: blueprints[file],
            allow_override: false,
          }),
        () => {
          this.notice = [
            this.tr(
              "Blueprint installed. Choose it under Blueprints to create the automation.",
              "Șablon instalat. Creează automatizarea din lista de șabloane.",
            ),
          ];
          this.overview();
        },
      );
    }
    alertStyle() {
      return el(
        "style",
        "",
        `
      .alerts-ui{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(295px,1fr);gap:16px;align-items:start}
      .alerts-ui .tile{padding:18px 20px}.alerts-ui .alert-bp{padding:8px 18px}.alerts-ui .alert-bp[open]{padding-bottom:18px}
      .alert-stack,.alert-groups{display:grid;gap:12px}
      .alerts-ui .delivery{display:flex;align-items:center;gap:15px;flex-wrap:wrap}
      .alerts-ui .delivery h2{margin:0 0 2px}
      .alerts-ui .delivery>div:first-child{flex:1 1 270px}
      .alerts-ui .delivery small{display:block}
      .alerts-ui .delivery button,.alerts-ui .rule-head button{margin:0}
      .alerts-ui .delivery button:not(.primary){margin:0}
      .alerts-ui .delivery a{padding:4px 0}
      .alerts-ui .rule-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
      .alerts-ui .rule-head h2{margin:0}
      .alerts-ui .rule-head button{font-size:14px}
      .alerts-ui .rule-head small{display:block;margin-top:3px}
      .alerts-ui .filter select{max-width:100%;font-size:14px;height:43px;flex:0 1 auto}
      .alerts-ui .filter input{margin:0;padding:10px;font-size:15px}
      .alerts-ui .filter{margin:15px 0}
      .alerts-ui summary{display:flex;align-items:center;gap:9px;font-weight:600;cursor:pointer;min-height:44px;list-style:none}
      .alerts-ui summary::-webkit-details-marker{display:none}
      .alerts-ui summary:after{content:"";width:7px;height:7px;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:rotate(45deg);margin:-4px 4px 0 auto;flex:none;color:var(--muted)}
      .alerts-ui details[open]>summary:after{transform:rotate(225deg);margin-top:5px}
      .alerts-ui .alert-group{border:1px solid var(--line);border-radius:14px;--level:var(--aqua)}
      .alerts-ui .alert-group summary{padding:10px 12px;background:color-mix(in srgb,var(--level) 8%,var(--paper));border-radius:13px;font-size:15px}
      .alerts-ui .alert-group[open] summary{border-radius:13px 13px 0 0}
      .alert-group summary::before{content:"";width:9px;height:9px;background:var(--level);border-radius:50%;flex:none}
      .alert-group summary small{font-weight:550}
      .alerts-ui .alert-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:3px 8px;padding:12px;border-top:1px solid var(--line)}
      .alerts-ui .rule-controls{display:flex;align-items:center}
      .alerts-ui button.rule-time:not(.primary){grid-column:1/-1;justify-self:start;margin:1px 0 -6px;padding:6px 8px;min-height:36px;font-size:13px;font-variant-numeric:tabular-nums;gap:6px;border-radius:9px;max-width:100%;text-align:left;background:transparent}
      .alerts-ui button.rule-time:not(.primary):hover,.alerts-ui button.rule-time.adjusted:not(.primary){background:var(--wash)}
      .alerts-ui .rule-time ha-icon{--mdc-icon-size:16px;flex:none}
      .alerts-ui .alert-queue h2{margin-bottom:5px}
      .alerts-ui .queue-item{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 12px;align-items:center;padding:8px 0}
      .alerts-ui .queue-item b{font-size:15px;font-weight:550}
      .alerts-ui .queue-item progress{grid-column:1/-1;width:100%;height:6px;accent-color:var(--teal)}
      .alerts-ui .queue-item [role=timer]{font-weight:600;font-size:14px;color:var(--accent);font-variant-numeric:tabular-nums}
      .alerts-ui .queue-item+.queue-item{border-top:1px solid var(--line)}
      .alerts-ui .log-item time{font-variant-numeric:tabular-nums;font-size:13px}
      .alerts-ui .log-item .log-reason{display:block;margin-top:3px}
      .alerts-ui .log-item .log-timing{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 6px;border-inline-start:2px solid var(--line);margin-top:7px;padding-inline-start:9px;font-size:13px}
      .alerts-ui .log-timing time{justify-self:end}
      .rule-dialog .timing-rule{margin-bottom:10px;font-weight:600;color:var(--ink);overflow-wrap:anywhere}
      .rule-dialog .timing-help{line-height:1.5;margin:12px 0}
      .rule-dialog .rule-foot .actions:only-child{margin-inline-start:auto}
      .alerts-ui .alert-row small,.alerts-ui .alert-row b{display:block}
      .alerts-ui .alert-row b{font-size:15px;line-height:1.35}
      .alerts-ui .alert-row small{margin-top:3px;line-height:1.4}
      .alerts-ui button.alert-toggle:not(.primary),.alerts-ui button.rule-edit:not(.primary){padding:0;margin:0;background:transparent;flex:none;border-radius:10px;min-height:44px}
      .alerts-ui button.rule-edit:not(.primary){padding:0 8px;min-width:42px;font-size:13px}
      .alerts-ui button.alert-toggle{min-width:46px;position:relative}
      .alerts-ui button.alert-toggle:not(:disabled):hover,.alerts-ui button.rule-edit:not(:disabled):hover{background:var(--wash)}
      .alerts-ui button.alert-toggle::before{content:"";height:24px;width:42px;border-radius:14px;background:color-mix(in srgb,var(--muted) 69%,var(--paper))}
      .alerts-ui button.alert-toggle::after{content:"";width:18px;height:18px;background:white;border-radius:50%;position:absolute;transform:translateX(-9px);box-shadow:0 1px 2px #0002}
      .alerts-ui button.alert-toggle[aria-checked=true]::before{background:var(--teal)}
      .alerts-ui button.alert-toggle[aria-checked=true]::after{transform:translateX(9px)}
      .alerts-ui .subhead{display:block;font-weight:600;font-size:14px}
      .alerts-ui .log-item{padding:11px 0;border-top:1px solid var(--line)}
      .alerts-ui .log-item:first-of-type{border-top:none;padding-top:0}
      .alerts-ui .log-item:last-child{padding-bottom:0}
      .alerts-ui .log-item .spread{flex-wrap:wrap;gap:3px;margin-top:4px}
      .alerts-ui .log-item .sent-ok{color:var(--accent);font-weight:600}
      .alerts-ui .log-item b{font-size:14px;font-weight:550}
      .alerts-ui .alert-group .summary-info{display:grid;grid-template-columns:1fr;gap:1px}
      .alerts-ui .alert-group .summary-info small{font-size:12px}
      .alerts-ui .group-ops{display:flex;gap:10px;justify-content:space-between;margin-bottom:6px;flex-wrap:wrap}
      .alerts-ui .group-ops button:not(.primary){padding:0 6px;font-size:13px;min-height:36px;margin:0;background:transparent}
      .alerts-ui .group-ops button:not(.primary):hover{background:var(--wash)}
      .alerts-ui .alert-row .condition-now{display:inline-block;padding:2px 6px;border-radius:6px;margin-top:5px;font-size:12px;font-weight:600;background:color-mix(in srgb,var(--level) 12%,var(--paper));color:var(--ink)}
      .alerts-ui .alert-row .source-missing{color:var(--bad);font-weight:600}
      .alerts-ui .alert-row .source-label{font-size:12px}
      .alerts-ui .alert-row .condition-now + .condition-now{margin-inline-start:6px}
      .alerts-ui .rule-explain{font-size:13px;line-height:1.45}
      .alerts-ui :is(.draft-notice,.entity-alerts-notice){margin:12px 0;padding:14px;border:1px solid var(--line);border-inline-start:4px solid var(--bad);border-radius:12px;background:var(--wash);overflow-wrap:anywhere}
      .alerts-ui :is(.draft-notice,.entity-alerts-notice) p{margin:6px 0 10px;font-size:14px;line-height:1.45}
      .alerts-ui :is(.draft-notice,.entity-alerts-notice) button{margin:0;font-size:14px}
      .alerts-ui .entity-alerts-notice button+button{margin-inline-start:4px}
      .alerts-ui .entity-alerts-notice.ready{border-inline-start-color:var(--teal)}
      .alerts-ui button.find-entity-alert{grid-column:1/-1;justify-self:start;margin:4px 0;font-size:13px}
      .alerts-ui .discovery-info{padding:12px 14px;border-radius:12px;background:var(--wash);display:grid;gap:9px}
      .alerts-ui .discovery-info b{font-size:15px}
      .alerts-ui .discovery-info .actions{gap:7px;justify-content:start}
      .alerts-ui .discovery-info small{display:block;margin-top:3px;line-height:1.4}
      .alerts-ui .discovery-info .discovery-new{color:var(--accent);font-weight:600}
      .alerts-ui .discovery-info button:not(.primary),.alerts-ui .more-rules:not(.primary){margin:0;padding:6px 10px;font-size:14px;min-height:40px}
      .alerts-ui .discovery-info button:not(.primary){background:var(--paper);border:1px solid var(--line);border-radius:10px}
      .alerts-ui .discovery-info button:not(.primary):hover{border-color:var(--accent)}
      .alerts-ui .discovery-info ha-icon{--mdc-icon-size:18px}
      .alerts-ui .more-rules:not(.primary){width:100%}
      .alerts-ui .alert-group .more-rules:not(.primary){border-radius:0 0 12px 12px}
      .alerts-ui .alert-group.device-rules summary:before{display:none}
      .alerts-ui .device-rules summary ha-icon{color:var(--accent);flex:none}
      .alerts-ui .device-rules .summary-info{overflow-wrap:anywhere}
      .alerts-ui .device-rules .discovery-label{display:flex;align-items:baseline;gap:6px}
      .alerts-ui .device-rules .discovery-label:before{content:"";flex:none;width:8px;height:8px;border-radius:50%;background:var(--level)}
      .rule-dialog.discovery-dialog{padding:0;width:min(565px,95%)}
      .discovery-dialog[open]{display:flex;flex-direction:column}
      .discovery-dialog .discovery-body{padding:20px 22px 0;min-height:96px;overflow:auto;overscroll-behavior:contain}
      .discovery-dialog h2{margin:0 0 6px;font-size:21px}
      .discovery-dialog .discovery-check{display:flex;gap:10px;align-items:center;min-height:42px;cursor:pointer}
      .discovery-dialog .discovery-check input[type=checkbox]{width:19px;height:19px;min-height:0;margin:0;accent-color:var(--teal);flex:none;cursor:pointer}
      .discovery-dialog .discovery-days,.discovery-dialog .discovery-options{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
      .discovery-dialog .discovery-days label{flex:1 1 120px}
      .discovery-dialog .discovery-days input[type=number]{width:76px;margin:0}
      .discovery-dialog .discovery-days input:disabled{opacity:.55}
      .discovery-dialog .discovery-heading{display:block;border-top:1px solid var(--line);margin:12px 0 7px;padding-top:12px;font-size:15px}
      .discovery-dialog .discovery-options{margin-bottom:7px;justify-content:space-between}
      .discovery-dialog .discovery-options select,.discovery-dialog input[type=search]{margin:0}
      .discovery-dialog .discovery-options select{flex:1 1 150px}
      .discovery-dialog .discovery-results{height:clamp(150px,24vh,270px);overflow:auto;padding:0 4px 0 1px}
      .discovery-dialog .discovery-results label{padding:8px 0;border-top:1px solid var(--line);min-height:44px}
      .discovery-dialog .discovery-results small{display:block}
      .discovery-dialog .source-gone{color:var(--bad)}
      .discovery-dialog .discovery-results button{color:var(--accent);width:100%}
      .discovery-dialog .rule-foot{border-top:1px solid var(--line);padding:10px 16px;margin:0;background:var(--paper);gap:0}
      .discovery-dialog .filter-status{width:100%;font-size:14px;overflow-wrap:anywhere;line-height:1.35}
      .discovery-dialog .filter-status:empty{display:none}
      .discovery-dialog .filter-status:not(:empty){margin:0 0 6px}
      .discovery-dialog .filter-status button{color:var(--accent);font-weight:600;display:block;padding:4px 0}
      .timing-dialog code{user-select:all;overflow-wrap:anywhere}
      .discovery-dialog .rule-foot button{padding-inline:9px}
      .discovery-dialog .rule-foot .actions{margin-inline-start:auto}
      @media(max-width:480px){
        .discovery-dialog .discovery-body{padding:16px 16px 0}
        .discovery-dialog .rule-foot{padding:8px}
        .discovery-dialog .rule-foot button{padding-inline:7px}
      }
      .alerts-ui .alert-row .discovery-label{color:var(--accent);font-weight:550}
      .alerts-ui .rule-explain+ .filter{margin-bottom:6px}
      .alerts-ui .alert-group .summary-info span{line-height:1.25}
      .alerts-ui .bp-row button{margin:0}
      .alerts-ui .alert-mobile-jump{display:none}
      .alerts-ui [hidden],.rule-dialog [hidden]{display:none!important}
      .rule-dialog{width:min(540px,94%);max-height:92dvh;overflow:auto;overscroll-behavior:contain}
      .rule-dialog h2{margin-bottom:14px}
      .rule-dialog p{font-size:14px;margin:6px 0;color:var(--muted)}
      .rule-dialog label{display:block;font-size:14px;font-weight:550;overflow-wrap:anywhere}
      .rule-dialog input,.rule-dialog select,.rule-dialog textarea{display:block;background:var(--primary-background-color,#f6f9fa);font-size:16px;width:100%;max-width:100%;min-height:44px;padding:10px;margin:5px 0 0;font-weight:400}
      .rule-dialog textarea{min-height:79px}
      .rule-dialog .rule-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:13px 12px}
      .rule-dialog .rule-foot{display:flex;align-items:center;justify-content:space-between;gap:4px;margin-top:15px;flex-wrap:wrap}
      .rule-dialog .rule-foot button{padding:8px 11px;font-size:14px}
      .rule-dialog .rule-foot button.danger{margin-right:auto}
      .rule-dialog .rule-error{margin:8px 0;color:var(--bad);font-size:14px;overflow-wrap:anywhere}
      .rule-dialog .entity-note{display:block;margin-top:4px;overflow-wrap:anywhere}
      @container(max-width:840px){
        .alerts-ui{grid-template-columns:minmax(0,1fr);gap:12px}
        .alerts-ui .tile{padding:16px}
        .alerts-ui .alert-mobile-jump:not(.primary){display:inline-flex;font-size:14px;padding-inline:10px}
      }
      @container(max-width:480px){
        .alerts-ui .delivery{gap:8px 12px}
        .alerts-ui .delivery button{font-size:14px;padding:8px 10px}
        .alerts-ui .delivery a{flex-basis:100%;min-height:28px;font-size:14px}
        .alerts-ui .alert-row{padding:10px;gap:3px}
        .alerts-ui button.rule-time:not(.primary){font-size:12px;padding-inline:3px;min-height:40px}
        .alerts-ui .queue-item{grid-template-columns:minmax(0,1fr);gap:3px}
        .alerts-ui .alert-row b{font-size:14px}
        .alerts-ui .alert-row small{font-size:12px}
        .alerts-ui .filter select{min-width:100%}
        .alerts-ui .rule-head button{font-size:14px;padding:8px}
        .alerts-ui .rule-head button ha-icon{display:none}
        .alerts-ui .rule-head h2{font-size:16px}
      }
      @media(max-width:390px){.rule-dialog .rule-grid{grid-template-columns:minmax(0,1fr)}}
      `,
      );
    }

    alertBlueprints(ui) {
      const bp = el("details", "tile alert-bp");
      bp.open = ui.prefs.bpOpen === true;
      bp.ontoggle = () => {
        if (bp.isConnected) ui.prefs.bpOpen = bp.open;
      };
      bp.append(el("summary", "", this.tr("Automation blueprints", "Șabloane de automatizare")));
      bp.append(
        el(
          "small",
          "",
          this.tr(
            "Outgoing blueprints require External SMS automations in Configure. When allowed, they can send independently of the alert switches. Avoid duplicating a rule.",
            "Șabloanele de trimitere necesită opțiunea Automatizări SMS externe din Configurează. Când aceasta este activă, pot trimite SMS-uri independent de regulile din listă. Evită dublarea alertelor.",
          ),
        ),
      );
      bp.append(
        el(
          "p",
          "",
          this.tr(
            "Install a template, then open Blueprints and create an automation. Outgoing alerts start in preview mode. Installing a blueprint sends nothing.",
            "Instalează un șablon, apoi deschide Șabloane și creează automatizarea. Alertele SMS pornesc în modul de previzualizare. Instalarea nu trimite mesaje.",
          ),
        ),
      );
      for (const [file, title] of [
        [
          "entity_state.yaml",
          this.tr("Device offline or sensor alert", "Dispozitiv offline sau alertă de senzor"),
        ],
        [
          "persistent_notification.yaml",
          this.tr("Selected Home Assistant notification", "Notificare Home Assistant selectată"),
        ],
        ["incoming.yaml", this.tr("Incoming SMS notification", "Notificare SMS primit")],
      ]) {
        const row = el("div", "line"),
          status = this.blueprints?.["tplink_deco_sms/" + file];
        row.append(el("b", "", title));
        if (status)
          row.append(
            el(
              "span",
              status.error ? "danger" : "muted",
              status.error
                ? this.tr("Check existing file", "Verifică fișierul")
                : this.tr("Installed", "Instalat"),
            ),
          );
        else if (this.blueprints)
          row.append(this.act(this.tr("Install", "Instalează"), () => this.installBP(file)));
        else row.append(el("small", "", this.tr("Check Blueprints", "Verifică șabloanele")));
        bp.append(row);
      }
      bp.append(this.link(this.tr("Open Blueprints", "Deschide șabloanele"), "/config/blueprint"));
      return bp;
    }
    editRecipient() {
      const tr = this.tr.bind(this);
      const gateway = this.gw.entry_id;
      const seq = this.seq;
      const configured = this.gw.recipient_configured;
      const modal = el("dialog", "recipient-dialog");
      const title = configured ? tr("Change recipient", "Schimbă destinatarul") : tr("Set recipient", "Setează destinatarul");
      const label = tr("Default recipient with country code", "Destinatar implicit cu prefix internațional");
      modal.setAttribute("aria-label", title);
      const field = el("label", "", label);
      const phone = el("input");
      phone.type = "tel";
      phone.autocomplete = "off";
      phone.placeholder = "+407XXXXXXXX";
      phone.setAttribute("aria-label", label);
      phone.dir = "ltr";
      field.append(phone);
      const help = el("p", "", tr(
        "Use +40 in place of the first 0 for a Romanian number. Saving sends no SMS. Enabled alerts will use this number.",
        "Pentru România, înlocuiește primul 0 cu +40. Salvarea nu trimite niciun SMS. Alertele activate vor folosi acest număr.",
      ));
      const error = el("p", "warn");
      error.setAttribute("role", "alert");
      const actions = el("div", "actions");
      const close = this.act(this.t("cancel"), () => modal.close());
      let waiting = false;
      const active = () => this.isConnected && this.seq === seq && this.gw?.entry_id === gateway
        && this.hass?.user?.is_admin && modal.open && modal.isConnected;
      const update = async (value) => {
        if (waiting || !active()) return;
        error.textContent = "";
        waiting = true;
        phone.disabled = true;
        for (const b of modal.querySelectorAll("button")) b.disabled = true;
        try {
          const result = await this.hass.callWS({
            type: "tplink_deco_sms/set_recipient", entry_id: gateway, recipient: value,
          });
          if (!active()) return;
          if (result?.recipient_configured !== Boolean(value)) throw Error();
          phone.value = "";
          modal.close();
          this.notice = [value ? tr("Recipient saved.", "Destinatar salvat.") : tr("Recipient removed. SMS alerts paused.", "Destinatar șters. Alertele SMS sunt suspendate."),false];
          await this.overview(true);
        } catch {
          if (!active()) return;
          error.textContent = tr("Could not verify the change. Check Integration settings before retrying.", "Modificarea nu a putut fi confirmată. Verifică setările integrării înainte de a reîncerca.");
          waiting = false;
          phone.disabled = false;
          for (const b of modal.querySelectorAll("button")) b.disabled = false;
        }
      };
      const save = this.act(tr("Save recipient","Salvează destinatarul"), () => {
        const value = phone.value.trim().replace(/[ ()-]/g, "");
        if (!/^\+[1-9][0-9]{6,14}$/.test(value) || (value.startsWith("+40") && !/^\+40[1-9][0-9]{8}$/.test(value))) {
          error.textContent = tr("Enter the full number starting with + and the country code.", "Introdu numărul complet, începând cu + și prefixul internațional.");
          phone.focus();
          return;
        }
        update(value);
      }, "primary");
      actions.append(close, save);
      modal.append(el("h2","",title),field,help,error,actions);
      if (configured) {
        const remove = tr("Remove recipient", "Șterge destinatarul");
        modal.append(this.act(remove, () => this.confirm(
          remove,
          tr("This pauses alerts for this Deco. Your selected rules will be kept.", "Alertele pentru acest Deco se vor suspenda. Regulile alese se păstrează."),
          remove, () => update(""),
        ), "danger"));
      }
      modal.oncancel = (e) => { if (waiting) e.preventDefault(); };
      modal.onclose = () => { phone.value = ""; modal.remove(); };
      this.shadowRoot.append(modal);
      modal.showModal();
      phone.focus();
    }
    alertDelivery() {
      const g = this.gw,
        tr = this.tr.bind(this),
        e = this.info.entities;
      const tile = el("section", "tile delivery wide"),
        status = el("div");
      const title = el("h2");
      let note;
      if (!g.recipient_configured)
        note = tr(
          "Set a default recipient for the alert rules you enable.",
          "Alege destinatarul implicit pentru regulile pe care le activezi.",
        );
      else if (!g.send_enabled)
        note = tr(
          "Enable sending when you are ready to receive alerts.",
          "Activează trimiterea când dorești să primești alerte.",
        );
      else if (!g.can_send || g.sms_ready === false)
        note = tr(
          "Check the gateway, SIM and SMS access under Cellular.",
          "Verifică routerul, cartela SIM și accesul la SMS în fila Mobil.",
        );
      else
        note = tr(
          "Enabled rules send to your default recipient. Carrier charges may apply.",
          "Regulile activate trimit SMS-uri destinatarului implicit. Se pot aplica tarife.",
        );
      const ready = g.recipient_configured && g.can_send && g.sms_ready !== false;
      title.append(
        this.icon(ready ? "message-check-outline" : "message-alert-outline"),
        el(
          "span",
          "",
          ready
            ? tr("SMS delivery ready", "Trimiterea este disponibilă")
            : tr("SMS alerts paused", "Alerte SMS suspendate"),
        ),
      );
      status.append(title, el("small", "", note));
      tile.append(
        status,
        this.act(
          g.recipient_configured ? tr("Change recipient", "Schimbă destinatarul") : tr("Set recipient", "Setează destinatarul"),
          () => this.editRecipient(),
          g.recipient_configured ? "" : "primary",
          "account-edit-outline",
        ),
        this.link(tr("Integration settings", "Setări integrare"), settingsPath),
      );
      if (e.send_enabled)
        tile.append(
          this.act(
            g.send_enabled
              ? tr("Disable sending", "Dezactivează trimiterea")
              : tr("Enable sending", "Activează trimiterea"),
            () => this.permission(),
            g.send_enabled ? "" : "primary",
          ),
        );
      tile.append(
        this.act(
          tr("History", "Istoric"),
          () => {
            const history = tile.closest(".alerts-ui").querySelector(".alert-history");
            if (history) {
              history.scrollIntoView({ block: "start" });
              history.focus({ preventScroll: true });
            }
          },
          "alert-mobile-jump",
        ),
      );
      return tile;
    }
    alertSettings() {
      const g = this.gw,
        tr = this.tr.bind(this),
        e = this.info.entities;
      const tile = this.tile(tr("SMS settings", "Setări SMS"), "message-lock-outline");
      this.rows(tile, [
        [tr("Allow sending SMS", "Permite trimiterea"), this.flag(g.send_enabled)],
        [tr("External SMS automations", "Automatizări SMS externe"), this.flag(g.external_automations)],
        [
          tr("Default recipient", "Destinatar implicit"),
          g.recipient_configured ? tr("Configured", "Configurat") : tr("No number set", "Nesetat"),
        ],
        [tr("Mailbox interface", "Interfață SMS"), g.mailbox ? this.state("ok") : "—"],
        [tr("Monitor incoming SMS", "Verifică SMS-uri noi"), this.flag(g.poll_inbox)],
      ]);
      if (g.poll_inbox && g.inbox_seconds > 0)
        this.rows(tile, [
          [tr("Inbox interval", "Interval de verificare"), this.fmt(g.inbox_seconds, " s")],
        ]);
      tile.append(
        el(
          "p",
          "",
          tr(
            "For alerts from these rules only, keep External SMS automations off in Configure. Manual SMS remains available.",
            "Pentru a primi SMS-uri doar de la regulile de aici, lasă opțiunea Automatizări SMS externe dezactivată în Configurează. Poți trimite mesaje manual.",
          ),
        ),
      );
      if (g.can_send)
        tile.append(this.act(this.t("new"), () => this.dispatchNew(), "", "pencil-outline"));
      tile.append(
        el(
          "p",
          "",
          g.poll_inbox
            ? tr(
                "In Configure, set the inbox interval to 60–3600 seconds. Use 0 to follow the mobile status interval.",
                "În Configurează, alege un interval de 60–3600 de secunde pentru mesaje. Valoarea 0 folosește intervalul pentru starea rețelei mobile.",
              )
            : tr(
                "Use Reconfigure to enable inbox monitoring. Then select Configure to set the inbox interval.",
                "Alege Reconfigurează pentru a activa verificarea mesajelor. Apoi alege Configurează pentru a stabili intervalul.",
              ),
        ),
      );
      if (e.sms) {
        const legacy = el("details", "alert-notify");
        legacy.append(
          el("summary", "", tr("Notification action", "Acțiune de notificare")),
          el(
            "p",
            "",
            tr(
              "When External SMS automations is enabled, this action and notifications to all entities can use your SIM independently of the selected rules.",
              "Opțiunea Automatizări SMS externe permite acestei acțiuni și notificărilor către toate entitățile să folosească SIM-ul independent de regulile selectate.",
            ),
          ),
          el(
            "code",
            "",
            [
              "action: notify.send_message",
              "target:",
              "  entity_id: " + e.sms,
              "data:",
              "  message: " + tr("Office Deco is offline", "Deco din birou este offline"),
            ].join("\n"),
          ),
        );
        tile.append(legacy);
      }
      return tile;
    }
    timingLabel(rule) {
      const delay = this.fmt(rule.hold_seconds, " s", 0);
      const cooldown = this.fmt(rule.cooldown_minutes, " min", 0);
      return this.tr("Delay " + delay + " · Cooldown " + cooldown, "Întârziere " + delay + " · Pauză " + cooldown);
    }
    timingFields(grid, rule) {
      const field = (title, min, max, value) => {
        const input = el("input");
        input.type = "number";
        input.inputMode = "numeric";
        input.min = min;
        input.max = max;
        input.step = 1;
        input.required = true;
        input.value = value;
        input.setAttribute("aria-label", title);
        const label = el("label");
        label.append(el("span", "", title), input);
        grid.append(label);
        return input;
      };
      return {
        hold: field(this.tr("Delay (seconds)", "Întârziere (secunde)"), 0, 86400, rule?.hold_seconds ?? 0),
        cooldown: field(this.tr("Cooldown (minutes)", "Pauză (minute)"), 1, 1440, rule?.cooldown_minutes ?? 15),
      };
    }
    editTiming(ui, rule) {
      if (rule.review_required) return;
      const tr = this.tr.bind(this);
      const modal = el("dialog", "rule-dialog timing-dialog");
      const title = tr("SMS timing", "Temporizare SMS");
      modal.setAttribute("aria-label", title);
      const grid = el("div", "rule-grid");
      const { hold, cooldown } = this.timingFields(grid, rule);
      const error = el("div", "rule-error");
      error.setAttribute("role", "alert");
      grid.oninput = () => { error.textContent = ""; };
      const save = values => this.alertChange(ui, { operation: "timing", id: rule.id, rule: values }, modal, error);
      const footer = el("div", "rule-foot");
      if (!rule.custom && rule.timing_overridden)
        footer.append(this.act(tr("Restore defaults", "Restabilește valorile implicite"), () => save({})));
      const actions = el("div", "actions");
      actions.append(
        this.act(this.t("cancel"), () => modal.close()),
        this.act(tr("Save timing", "Salvează temporizarea"), () => {
          if (hold.reportValidity() && cooldown.reportValidity())
            save({ hold_seconds: hold.valueAsNumber, cooldown_minutes: cooldown.valueAsNumber });
        }, "primary"),
      );
      footer.append(actions);
      modal.append(
        el("h2", "", title),
        el("p", "timing-rule", this.alertName(rule)),
        grid,
        el("p", "timing-help", tr(
          "Set the delay to 0 for immediate submission. The cooldown limits repeat messages for this alert.",
          "Setează întârzierea la 0 pentru trimitere imediată. Pauza limitează mesajele repetate pentru această alertă.",
        )),
        el("p", "timing-help", tr(
          "Changes apply to the next trigger. Saving cancels any pending SMS for this rule and leaves the switch unchanged.",
          "Modificările se aplică la următoarea declanșare. Salvarea anulează SMS-ul în așteptare pentru această regulă și păstrează starea comutatorului.",
        )),
        error, footer,
      );
      if (rule.diagnostic_ref) {
        const ref = el("p", "diagnostic-ref", tr("Diagnostic reference · ", "Referință de diagnostic · "));
        ref.append(el("code", "", rule.diagnostic_ref));
        grid.before(ref);
      }
      modal.oncancel = event => { if (ui.saving) event.preventDefault(); };
      modal.onclose = () => modal.remove();
      this.shadowRoot.append(modal);
      modal.showModal();
    }
    discoveryFilters(ui) {
      const tr = this.tr.bind(this);
      let catalog = ui.data.discovery, base = catalog;
      const modal = el("dialog", "rule-dialog discovery-dialog");
      const title = tr("Discovery filters", "Filtre de descoperire");
      modal.setAttribute("aria-label", title);
      const body = el("div", "discovery-body"), footer = el("div", "rule-foot");
      const error = el("div", "rule-error filter-status");
      error.setAttribute("role", "alert");
      const notice = el("div", "filter-status");
      notice.setAttribute("role", "status");
      const check = (parent, name, checked, note) => {
        const label = el("label", "discovery-check"), text = el("span", "", name), input = el("input");
        input.type = "checkbox";
        input.checked = checked;
        input.setAttribute("aria-label", name);
        if (note) text.append(el("small", "", note));
        label.append(input, text);
        parent.append(label);
        return input;
      };
      body.append(el("h2", "", title), el("p", "", tr(
        "Hide suggestions for this gateway. Enabled, edited and custom alerts stay unchanged.",
        "Ascunde sugestiile pentru acest router. Alertele activate, editate sau personalizate rămân neschimbate.",
      )));
      const {settings} = catalog;
      const media = check(body, tr("Filter media players", "Filtrează playerele media"), settings.filter_media, tr(
        "Hide unknown, unavailable, virtual and grouped players, including AirPlay.",
        "Ascunde playerele necunoscute, indisponibile, virtuale și grupurile media, inclusiv AirPlay.",
      ));
      const age = el("div", "discovery-days");
      const hide = check(age, tr("Hide unavailable sources after", "Ascunde sursele indisponibile după"), settings.hide_unavailable);
      const days = el("input");
      days.type = "number";
      days.inputMode = "numeric";
      days.setAttribute("aria-label", tr("Days unavailable", "Zile de indisponibilitate"));
      days.min = 1;
      days.max = 365;
      days.step = 1;
      days.required = true;
      days.value = settings.unavailable_days;
      days.disabled = !hide.checked;
      hide.onchange = () => {
        if (!hide.checked && !days.validity.valid) days.value = base.settings.unavailable_days;
        days.disabled = !hide.checked;
      };
      age.append(days, el("span", "", tr("days", "zile")));
      body.append(age, el("small", "", tr(
        "Use 1–365 consecutive days as reported by Home Assistant.",
        "Alege 1–365 de zile consecutive raportate de Home Assistant.",
      )), el("b", "discovery-heading", tr("Select sources to exclude", "Alege sursele de exclus")));

      const types = {
        integrations: tr("Integrations", "Integrări"), devices: tr("Devices", "Dispozitive"),
        entities: tr("Entities", "Entități"), areas: tr("Areas", "Zone"),
      };
      const chosen = {}, options = el("div", "discovery-options"), type = el("select");
      type.setAttribute("aria-label", tr("Exclude by", "Exclude după"));
      for (const key of Object.keys(types)) {
        chosen[key] = new Set(settings[key]);
        type.add(new Option(types[key], key));
      }
      options.append(type);
      const only = check(options, tr("Excluded only", "Doar excluse"), false);
      const search = el("input"), count = el("p"), results = el("div", "discovery-results");
      search.type = "search";
      search.placeholder = tr("Search exclusions", "Caută excluderi");
      search.setAttribute("aria-label", search.placeholder);
      count.setAttribute("role", "status");
      const update = () => {
        for (const opt of type.options) opt.textContent = types[opt.value] + " · " + chosen[opt.value].size;
      };
      // The form owns its draft. A status refresh can change source names,
      // ordering or availability, but must never bind a choice by row number.
      const missing = () => {
        for (const key of Object.keys(types)) {
          if (!chosen[key].size) continue;
          const current = new Set(catalog.choices[key].map(o => o.id));
          for (const id of chosen[key]) if (!current.has(id)) return {key, id};
        }
      };
      const show = (keep = false) => {
        const key = type.value, selected = chosen[key], query = search.value.trim().toLocaleLowerCase();
        const source = catalog.choices[key];
        const ids = new Set(source.map(o => o.id));
        const absent = [...selected].filter(id => !ids.has(id));
        const names = absent.length && new Map(base.choices[key].map(o => [o.id,o.name]));
        const gone = absent.map(id => ({id, name:names.get(id) || id, missing:true}));
        const entries = gone.concat(source).filter(({name,id}) =>
          (!only.checked || selected.has(id)) && (!query || [name,id].join(" ").toLocaleLowerCase().includes(query)));
        const focused = this.shadowRoot.activeElement;
        const restore = keep && results.contains(focused);
        const target = restore ? entries.findIndex(item => item.id === focused.value) : -1;
        const scroll = results.scrollTop;
        const limit = keep ? Math.max(50, results.querySelectorAll("input").length, target+1) : 50;
        const describe = () => {
          update();
          count.textContent = tr("Matches " + entries.length + " · Excluded " + selected.size,
            "Rezultate " + entries.length + " · Excluse " + selected.size);
        };
        describe();
        results.replaceChildren();
        results.scrollTop = 0;
        let shown = 0;
        const append = (amount = 50) => {
          const end = Math.min(shown + amount, entries.length);
          while (shown < end) {
            const {id, name, missing} = entries[shown++];
            const note = missing ? tr("No longer listed", "Nu mai apare în listă") :
              key === "entities" && id !== name ? id : "";
            const input = check(results, name, selected.has(id), note);
            input.value = id;
            if (missing) input.parentElement.classList.add("source-gone");
            input.onchange = () => {
              if (input.checked) selected.add(id);
              else selected.delete(id);
              if (only.checked || missing) show();
              else describe();
              if (missing) updateNotice();
            };
          }
          if (shown === entries.length) return;
          const more = this.act(tr("Show more", "Arată mai multe"), () => {
            const start = shown;
            more.remove();
            append();
            results.querySelectorAll("input")[start]?.focus();
          });
          results.append(more);
        };
        append(limit);
        if (restore) {
          const next = target >= 0 ? results.querySelectorAll("input")[target] :
            (focused.tagName === "BUTTON" && results.querySelector("button")) || search;
          next.focus({preventScroll:true});
        }
        if (keep) results.scrollTop = scroll;
      };
      only.onchange = search.oninput = () => show();
      type.onchange = () => {
        search.value = "";
        show();
      };
      body.append(options, search, count, results);
      show();
      const totals = el("p"), kept = el("p");
      body.append(totals, kept);
      let needsReview = false;
      const updateNotice = () => {
        notice.replaceChildren();
        if (needsReview || base.filters_revision !== catalog.filters_revision) {
          if (!error.textContent) notice.append(tr(
            "Saved filters changed. Review the latest settings together with your edits.",
            "Filtrele salvate s-au schimbat. Verifică setările actuale împreună cu modificările tale.",
          ));
          notice.append(this.act(tr("Review changes", "Verifică modificările"), reviewChanges));
        } else if (missing()) {
          notice.append(tr(
            "An exclusion is no longer listed. Uncheck it or wait for the source to return.",
            "O excludere nu mai apare în listă. Debifeaz-o sau așteaptă să reapară sursa.",
          ), this.act(tr("Show missing source", "Arată sursa lipsă"), () => {
            const item = missing();
            if (!item) return;
            type.value = item.key;
            only.checked = true;
            search.value = "";
            show();
            results.querySelector("input")?.focus();
          }));
        }
      };
      const sync = (next, merge = false) => {
        const key = type.value;
        const refresh = merge || JSON.stringify(next.choices[key]) !== JSON.stringify(catalog.choices[key]);
        const changed = next.filters_revision !== catalog.filters_revision ||
          JSON.stringify(next.choices) !== JSON.stringify(catalog.choices);
        catalog = next;
        const {hidden} = next;
        totals.textContent = tr(
          "Currently hidden · Media " + hidden.media + " · Unavailable " + hidden.unavailable + " · Exclusions " + hidden.excluded,
          "Ascunse acum · Media " + hidden.media + " · Indisponibile " + hidden.unavailable + " · Excluderi " + hidden.excluded,
        );
        kept.hidden = !next.protected;
        kept.textContent = tr(
          "Kept visible because enabled or edited · " + next.protected,
          "Păstrate la vedere fiind activate sau editate · " + next.protected,
        );
        if (refresh) show(true);
        if (merge || changed) updateNotice();
      };
      // Rebase only at the user's request. Retain the local delta, including
      // removals, and pick up edits to untouched settings from other sessions.
      const reviewChanges = async () => {
        if (ui.saving) return;
        ui.saving = true;
        body.inert = footer.inert = true;
        try {
          const data = await this.call("list_alerts", {entry_id:this.gw.entry_id});
          if (!modal.open || !ui.host.isConnected) return;
          this.receiveAlerts(ui, data);
          const previous = base.settings, saved = data.discovery.settings;
          for (const key of Object.keys(types)) {
            const before = new Set(previous[key]), latest = new Set(saved[key]);
            for (const id of before) if (!latest.has(id)) chosen[key].delete(id);
            for (const id of latest) if (!before.has(id)) chosen[key].add(id);
          }
          if (media.checked === previous.filter_media) media.checked = saved.filter_media;
          if (hide.checked === previous.hide_unavailable) hide.checked = saved.hide_unavailable;
          if (days.valueAsNumber === previous.unavailable_days) days.value = saved.unavailable_days;
          days.disabled = !hide.checked;
          const conflict = saved.unavailable_days !== previous.unavailable_days &&
            saved.unavailable_days !== days.valueAsNumber;
          ui.data = data;
          ui.partial = true;
          base = data.discovery;
          needsReview = false;
          error.textContent = "";
          sync(base, true);
          if (!missing()) notice.textContent = conflict ? tr(
            "The saved interval is now " + saved.unavailable_days + " days. Check your interval before saving.",
            "Intervalul salvat este acum de " + saved.unavailable_days + " zile. Verifică intervalul înainte de salvare.",
          ) : tr(
            "Latest settings loaded. Your edits are still selected. Check them before saving.",
            "Setările actuale au fost încărcate. Verifică modificările tale înainte de salvare.",
          );
        } catch {
          error.textContent = tr(
            "Could not reload filters. Your edits are still here. Check your connection and try again.",
            "Nu am putut reîncărca filtrele. Modificările tale s-au păstrat. Verifică conexiunea și reîncearcă.",
          );
        } finally {
          ui.saving = false;
          body.inert = footer.inert = false;
        }
      };
      sync(catalog);
      const reset = this.act(tr("Reset", "Resetează"), () => {
        media.checked = true;
        hide.checked = false;
        days.value = 7;
        days.disabled = true;
        for (const set of Object.values(chosen)) set.clear();
        search.value = "";
        only.checked = false;
        show();
        updateNotice();
      });
      const save = this.act(tr("Save filters", "Salvează filtrele"), async () => {
        if (needsReview || base.filters_revision !== catalog.filters_revision || missing()) {
          updateNotice();
          notice.querySelector("button")?.focus();
          return;
        }
        if (!days.reportValidity()) return;
        const rule = {
          filter_media: media.checked, hide_unavailable: hide.checked,
          unavailable_days: days.valueAsNumber || base.settings.unavailable_days,
        };
        for (const key of Object.keys(types)) rule[key] = [...chosen[key]];
        body.inert = true;
        await this.alertChange(ui, {operation:"filters", rule, preview:base.revision}, modal, error);
        body.inert = false;
      }, "primary");
      const actions = el("div", "actions");
      actions.append(this.act(this.t("cancel"), () => modal.close()), save);
      footer.append(error, notice, reset, actions);
      modal.append(body, footer);
      ui.filters = {
        modal, sync,
        failed: () => { needsReview = true; updateNotice(); },
      };
      modal.oncancel = event => { if (ui.saving) event.preventDefault(); };
      modal.onclose = () => {
        modal.remove();
        if (ui.filters?.modal === modal) {
          ui.filters = null;
          if (ui.partial) this.watchAlerts(ui, true);
        }
      };
      this.shadowRoot.append(modal);
      modal.showModal();
    }

    discoverySummary(ui, discovered, select) {
      const tr = this.tr.bind(this), catalog = ui.data.discovery;
      const info = el("div", "discovery-info"), detail = el("div"), actions = el("div", "actions");
      detail.append(el("b", "", tr("Discovered in Home Assistant", "Descoperite în Home Assistant") + " · " + discovered.length));
      let enabled = 0, active = 0;
      for (const rule of discovered) {
        if (rule.enabled) enabled++;
        if (rule.category === "availability" && rule.active) active++;
      }
      detail.append(el("small", "", tr(
        "Enabled SMS rules " + enabled + " · Active availability conditions " + active,
        "Reguli SMS activate " + enabled + " · Condiții de disponibilitate active " + active,
      )));
      if (catalog) {
        const hidden = Object.values(catalog.hidden).reduce((a,b) => a+b, 0);
        const devices = catalog.devices.length;
        const added = catalog.devices.filter(d => d.new);
        detail.append(el("small", "", tr(
          "Devices " + devices + " · New " + added.length + " · Hidden suggestions " + hidden,
          "Dispozitive " + devices + " · Noi " + added.length + " · Sugestii ascunse " + hidden,
        )));
        if (added.length) {
          const sample = added.slice(0, 3).map(d => d.name).join(", ");
          detail.append(el("small", "discovery-new", tr("New devices · ", "Dispozitive noi · ") +
            sample + (added.length > 3 ? " +" + (added.length-3) : "")));
          actions.append(this.act(tr("View new devices", "Vezi dispozitivele noi"), () => select("new")));
        }
      }
      detail.append(el("small", "", tr(
        "New rules start off. Review the condition and SMS text before enabling one.",
        "Regulile noi sunt dezactivate. Verifică mai întâi condiția și textul SMS.",
      )));
      if (discovered.length) actions.append(this.act(tr("View discovered", "Vezi alertele"), () => select("discovery")));
      if (catalog) actions.append(this.act(tr("Discovery filters", "Filtre de descoperire"),
        () => this.discoveryFilters(ui), "", "tune-variant"));
      info.append(detail, actions);
      return info;
    }

    discoveryCategories() {
      const tr = this.tr.bind(this);
      return {
        safety: tr("Fire and gas", "Incendiu și gaze"),
        water: tr("Water leaks", "Scurgeri de apă"),
        security: tr("Security", "Securitate"),
        battery: tr("Batteries", "Baterii"),
        appliances: tr("Appliances", "Electrocasnice"),
        climate: tr("Climate", "Climat"),
        availability: tr("Availability", "Disponibilitate"),
        system: tr("Home Assistant system", "Sistem Home Assistant"),
      };
    }
    alertBlockReason(rule) {
      const tr = this.tr.bind(this);
      if (rule.review_required)
        return tr("Edit and save this draft first", "Editează și salvează mai întâi ciorna");
      if (rule.missing || (rule.source === "entity" && rule.source_missing))
        return tr("Source missing", "Sursă lipsă");
      if (rule.shadowed)
        return tr("Covered by an enabled entity alert", "Acoperită de o alertă de entitate activată");
      return "";
    }
    alertRuleRow(rule, ui, categories, byDevice, findEntityAlert) {
      const tr = this.tr.bind(this),
        title = this.alertName(rule),
        row = el("div", "alert-row"),
        label = el("div", "grow");
      const summary = el("b", "", title);
      const discovered = rule.source === "discovery";
      if (discovered) {
        const category = categories[rule.category] || tr("Discovered", "Descoperite");
        if (byDevice) row.style.setProperty("--level", this.alertColor(rule.severity));
        label.append(el("small", "source-label discovery-label",
          [category, rule.integration, byDevice && this.alertLevel(rule.severity),
            rule.overridden && tr("Edited", "Modificată")].filter(Boolean).join(" · ")));
      }
      const entityAlert = rule.source === "entity";
      const blocked = this.alertBlockReason(rule);
      if (entityAlert) {
        const type = rule.pending_binding ? tr("Saved selection", "Selecție salvată")
          : rule.entity_id?.startsWith("alert.") ? tr("Home Assistant alert", "Alertă Home Assistant")
          : rule.entity_id?.startsWith("binary_sensor.") ? tr("Binary sensor", "Senzor binar")
          : tr("Entity alert", "Alertă de entitate");
        label.append(el("small", "source-label", type));
      }
      label.append(summary, el("small", "", this.alertCondition(rule)));
      if (rule.review_required)
        label.append(el("small", "source-missing", tr(
          "Draft · SMS disabled. Review this alert before enabling it.",
          "Ciornă · SMS dezactivat. Verifică alerta înainte de activare.",
        )));
      if (blocked && !rule.review_required)
        label.append(el("small", rule.shadowed ? "source-label" : "source-missing", blocked));
      else if (rule.waiting)
        label.append(el("small","source-label",tr("Waiting for a confirmed reading","Se așteaptă o citire confirmată")));
      if ((rule.active === true || rule.acknowledged === true) && !blocked)
        label.append(el("span", "condition-now", rule.acknowledged === true
          ? tr("Acknowledged", "Confirmată") : tr("Active", "În curs")));
      const controls = el("div", "rule-controls");
      row.append(label, controls);
      if (discovered || (rule.custom && !entityAlert)) {
        const edit = this.act(tr("Edit", "Editează"), () => this.editAlert(ui, rule), "rule-edit");
        edit.setAttribute("aria-label", tr("Edit ", "Editează ") + title);
        edit.dataset.key = rule.id;
        if (discovered && rule.missing) edit.disabled = true;
        controls.append(edit);
      }
      const toggle = this.act("", () => this.toggleAlert(ui, rule), "alert-toggle");
      toggle.setAttribute("role", "switch");
      toggle.dataset.key = rule.id;
      toggle.setAttribute("aria-label", title);
      toggle.setAttribute("aria-checked", String(rule.enabled === true));
      toggle.title = rule.enabled
        ? tr("Disable alert", "Dezactivează alerta")
        : tr("Enable alert", "Activează alerta");
      if (rule.review_required || (blocked && !rule.enabled)) {
        toggle.disabled = true;
        toggle.title = blocked;
      }
      controls.append(toggle);
      const timing = this.act(this.timingLabel(rule), () => this.editTiming(ui, rule), "rule-time", "timer-outline");
      timing.classList.toggle("adjusted", rule.timing_overridden === true);
      timing.dataset.key = rule.id;
      timing.setAttribute("aria-label", tr("Timing for ", "Temporizare pentru ") + title + " · " + this.timingLabel(rule));
      timing.title = tr("Edit delay and cooldown", "Modifică întârzierea și pauza");
      timing.disabled = (entityAlert && !!blocked) || rule.review_required === true || (rule.missing === true && !rule.custom);
      if (timing.disabled) timing.title = blocked;
      row.append(timing);
      if (rule.review_required && findEntityAlert) {
        const find = this.act(tr("Find related alerts", "Caută alertele asociate"),
          () => findEntityAlert(rule.entity_id), "find-entity-alert");
        find.dataset.key = rule.id;
        row.append(find);
      }
      return row;
    }
    entityAlertsNotice(counts, select) {
      const tr = this.tr.bind(this);
      const {rules = 0, native = 0, binary = 0, enabled = 0, missing = 0} = counts || {};
      if (!rules && !enabled && !missing) return null;
      const box = el("div", "entity-alerts-notice");
      box.setAttribute("role", "note");
      box.classList.toggle("ready", !missing);
      box.append(
        el("b", "", tr("Entity alerts", "Alerte de entitate") + " · " + rules),
        el("p", "", tr(
          "Home Assistant alerts (" + native + ") · Binary sensors (" + binary + ") · SMS enabled (" + enabled + ")",
          "Alerte Home Assistant (" + native + ") · Senzori binari (" + binary + ") · SMS activat (" + enabled + ")",
        )),
      );
      if (missing) box.append(el("p", "source-missing", tr(
        "SMS paused (" + missing + "). These saved alerts cannot send until their sources are available.",
        "SMS suspendat (" + missing + "). Aceste alerte salvate nu pot trimite SMS-uri până când sursele redevin disponibile.",
      )));
      box.append(this.act(tr("View entity alerts", "Vezi alertele de entitate"), () => select("entity")));
      if (missing) box.append(this.act(tr("Review paused alerts", "Verifică alertele suspendate"),
        () => select("entity:paused")));
      return box;
    }
    alertRules(ui, rules) {
      const tr = this.tr.bind(this),
        tile = el("section", "tile"),
        title = el("div", "rule-head"),
        col = el("div"),
        n = rules.filter((r) => r.enabled === true).length;
      col.append(
        el("h2", "", tr("Alert rules", "Reguli de alertare")),
        el(
          "small",
          "",
          tr(n + " of " + rules.length + " enabled", n + " din " + rules.length + " activate"),
        ),
      );
      title.append(
        col,
        this.act(tr("Add alert", "Adaugă alertă"), () => this.editAlert(ui), "primary", "plus"),
      );
      const filter = el("div", "filter"),
        search = el("input"),
        mode = el("select"),
        list = el("div", "alert-groups");
      const summary = el(
        "p",
        "rule-explain",
        tr(
          "SMS alerts start on the next change into the selected condition. An alert that is already active must clear first.",
          "SMS-ul se trimite la următoarea declanșare. O alertă în curs trebuie să se încheie înainte de a se putea declanșa din nou.",
        ),
      );
      const ops = el("div", "group-ops");
      const setOpen = (value) => {
        for (const group of list.querySelectorAll("details")) {
          group.open = value;
          if (group.classList.contains("device-rules")) {
            if (value) ui.folded.delete(group.dataset.severity);
            else ui.folded.add(group.dataset.severity);
          } else if (value) ui.closed.delete(group.dataset.severity);
          else ui.closed.add(group.dataset.severity);
        }
      };
      ops.append(
        this.act(tr("Expand all", "Extinde tot"), () => setOpen(true)),
        this.act(tr("Collapse all", "Restrânge tot"), () => setOpen(false)),
      );
      search.type = "search";
      search.placeholder = tr("Search alerts", "Caută alerte");
      search.setAttribute("aria-label", search.placeholder);
      search.value = ui.search || "";
      mode.setAttribute("aria-label", tr("Filter alerts", "Filtrează alertele"));
      const discovered = rules.filter((r) => r.source === "discovery");
      const available = new Set(rules.filter(r => r.source === "entity" &&
        !r.missing && !r.source_missing && r.source_entity_id).map(r => r.source_entity_id));
      const findEntityAlert = entityId => select("entity", entityId);
      const catalog = ui.data.discovery;
      const devices = new Map((catalog?.devices || []).map(device => [device.id, device]));
      const added = catalog?.devices.filter(device => device.new).length;
      const linked = (device) => device?.integrations?.length > 1;
      const review = el("div", "group-ops");
      if (added) {
        review.append(el("small", "", tr("Review new devices, then clear the new labels.",
          "Verifică dispozitivele noi, apoi șterge etichetele de noutate.")));
        const label = tr("Mark all reviewed", "Marchează toate ca verificate");
        review.append(this.act(label, () => this.confirm(
          label,
          tr("Mark these devices as reviewed? No SMS rules will change.",
            "Marchezi aceste dispozitive ca verificate? Regulile SMS rămân neschimbate.") + " (" + added + ")",
          label,
          () => this.alertChange(ui, {operation:"review", preview:catalog.revision}),
        )));
        review.lastElementChild.disabled ||= Boolean(ui.waitForReview);
      }
      const categories = this.discoveryCategories();
      const sourceKeys = new Set(rules.map((r) => r.custom ? "manual" : r.source));
      const categoryKeys = new Set(discovered.map((r) => r.category));
      const drafts = rules.filter(r => r.review_required).length;
      for (const [key, caption] of [
        ["all", tr("All rules", "Toate regulile")],
        ["on", tr("Enabled", "Activate")],
        ["off", tr("Disabled", "Dezactivate")],
        ["active", tr("Active now", "În curs")],
        ["missing", tr("Source missing", "Sursă lipsă")],
      ]) mode.add(new Option(caption, key));
      if (drafts) mode.add(new Option(tr("Drafts to review", "Ciorne de verificat"), "drafts"));
      if (ui.data.entity_alerts?.missing)
        mode.add(new Option(tr("Paused entity alerts", "Alerte de entitate suspendate"), "entity:paused"));
      for (const [key, caption] of [
        ["entity", tr("Entity alerts", "Alerte de entitate")],
        ["network", tr("Deco network", "Rețea Deco")],
        ["server", "TrueNAS"],
        ["reminder", tr("Reminders", "Mementouri")],
        ["manual", tr("Custom", "Personalizate")],
      ]) if (sourceKeys.has(key)) mode.add(new Option(caption, key));
      if (discovered.length) {
        const group = el("optgroup");
        group.label = tr("Discovered alerts", "Alerte descoperite");
        group.append(new Option(tr("All discovered", "Toate cele descoperite"), "discovery"));
        if (added) group.append(new Option(tr("New devices", "Dispozitive noi"), "new"));
        if (catalog?.devices.some(linked)) group.append(new Option(tr("Linked devices", "Dispozitive asociate"), "linked"));
        for (const [key, caption] of Object.entries(categories)) {
          if (categoryKeys.has(key)) group.append(new Option(caption, "discovery:" + key));
        }
        mode.append(group);
      }
      // The selected source may have disappeared since the last refresh.
      mode.value = ui.mode || "all";
      if (!mode.value) mode.value = "all";
      const render = () => {
        // A saved entity is a temporary focus. Keep manual searches across filters.
        if (ui.mode !== mode.value && ui.focusSaved) search.value = "";
        if (ui.mode !== mode.value || ui.search !== search.value) {
          ui.focusSaved = false;
          ui.limits = {};
        }
        ui.limits ??= {};
        ui.folded ??= new Set();
        ui.mode = mode.value;
        ui.search = search.value;
        if (ui.mode !== "entity" || ui.search !== ui.matchSource) ui.matchSource = "";
        const needle = ui.search.trim().toLocaleLowerCase();
        const byDevice = catalog && ["discovery", "new", "linked"].includes(mode.value);
        review.hidden = mode.value !== "new" || !!needle;
        list.replaceChildren();
        const matches = rules.filter(
          (r) =>
            (!ui.matchSource || r.source_entity_id === ui.matchSource) &&
            (mode.value === "all" ||
              (mode.value === "manual" && r.custom) ||
              (mode.value === "drafts" && r.review_required) ||
              (mode.value === "active" && r.active) ||
              (mode.value === "missing" && (r.missing || (r.source === "entity" && r.source_missing))) ||
              (mode.value === "entity:paused" && r.source === "entity" && r.enabled && (r.missing || r.source_missing)) ||
              mode.value === r.source ||
              (mode.value === "new" && devices.get(r.device_key)?.new) ||
              (mode.value === "linked" && linked(devices.get(r.device_key))) ||
              (r.source === "discovery" && mode.value === "discovery:" + r.category) ||
              (mode.value === "on" && r.enabled) ||
              (mode.value === "off" && !r.enabled)) &&
            (!needle ||
              [
                r.entity_id,
                r.source_entity_id,
                r.diagnostic_ref,
                r.name,
                r.integration,
                devices.get(r.device_key)?.name,
                this.alertName(r),
                this.alertCondition(r),
                this.alertLevel(r.severity),
                categories[r.category],
              ]
                .join(" ")
                .toLocaleLowerCase()
                .includes(needle)),
        );
        if (!matches.length) {
          ops.hidden = true;
          list.append(
            el(
              "p",
              "",
              rules.length
                ? tr("No matching alerts.", "Nicio alertă nu corespunde.")
                : tr(
                    "Add an alert to monitor an entity.",
                    "Adaugă o alertă pentru a monitoriza o entitate.",
                  ),
            ),
          );
          return;
        }
        // Combine matching physical devices across integrations without
        // merging individual rules, sources, timing or confirmations.
        const buckets = new Map();
        for (const rule of matches) {
          const key = byDevice ? (rule.device_key || rule.entity_id || "system") : rule.severity;
          if (!buckets.has(key)) buckets.set(key, []);
          buckets.get(key).push(rule);
        }
        const groups = byDevice
          ? [...buckets.keys()].sort((a,b) => {
              const x = devices.get(a), y = devices.get(b);
              return Number(!!y?.new) - Number(!!x?.new) || (x?.name || a).localeCompare(y?.name || b);
            })
          : this.alertLevels().filter(k => buckets.has(k));
        ops.hidden = groups.length < 2;
        const appendGroup = key => {
          const rows = buckets.get(key), device = byDevice && devices.get(key);
          const group = el("details", byDevice ? "alert-group device-rules" : "alert-group");
          const groupKey = byDevice ? "device." + key : key;
          if (!byDevice) group.style.setProperty("--level", this.alertColor(key));
          group.dataset.severity = groupKey;
          const narrowed = !!needle || mode.value !== "all";
          group.open = byDevice ? !!needle || !ui.folded.has(groupKey) : narrowed || !ui.closed.has(key);
          group.ontoggle = () => {
            if (!group.isConnected || (byDevice ? !!needle : narrowed)) return;
            const closed = byDevice ? ui.folded : ui.closed;
            if (group.open) closed.delete(groupKey);
            else closed.add(groupKey);
          };
          const head = el("summary"),
            header = el("div", "summary-info"),
            enabled = rows.filter((r) => r.enabled === true).length,
            active = rows.filter((r) => r.active === true).length;
          const counts = tr(
            enabled + " / " + rows.length + " enabled · " + active + " active",
            enabled + " / " + rows.length + " activate · " + active + " în curs",
          );
          if (byDevice) {
            head.append(this.icon(device ? "devices" : "home-assistant"));
            const name = device?.name || (key === "system" ? categories.system : key);
            header.append(el("span", "", (device?.new ? tr("New · ", "Nou · ") : "") + name));
            if (device?.integrations?.length) header.append(el("small", "", device.integrations.join(" · ")));
          } else header.append(el("span", "", this.alertLevel(key)));
          header.append(el("small", "", counts));
          head.append(header);
          group.append(head);
          // Keep the entire catalogue searchable, but construct controls in
          // batches. Some installations have thousands of entities.
          let shown = 0;
          const batch = 120;
          const appendRows = (limit) => {
            const end = Math.min(rows.length, limit);
            while (shown < end) {
              const rule = rows[shown++];
              const canFind = rule.review_required && available.has(rule.entity_id);
              group.append(this.alertRuleRow(rule, ui, categories, byDevice, canFind ? findEntityAlert : null));
            }
            if (shown >= rows.length) return;
            const left = rows.length - shown;
            const more = this.act(tr(
              "Show more · " + left + " remaining",
              "Arată mai multe · " + left + " rămase",
            ), () => {
              const start = shown;
              more.remove();
              ui.limits[groupKey] = shown + batch;
              appendRows(ui.limits[groupKey]);
              group.querySelectorAll(".alert-row")[start]?.querySelector("button:enabled")?.focus({preventScroll:true});
            }, "more-rules");
            group.append(more);
          };
          appendRows(ui.limits[groupKey] || batch);
          list.append(group);
        };
        // A gateway can expose hundreds of devices, each with its own heading.
        let shown = 0;
        const appendGroups = limit => {
          while (shown < Math.min(limit, groups.length)) appendGroup(groups[shown++]);
          if (shown >= groups.length) return;
          const more = this.act(tr("Show more devices", "Arată mai multe dispozitive") +
            " · " + (groups.length - shown), () => {
            const start = shown;
            more.remove();
            ui.limits.groups = shown + 30;
            appendGroups(ui.limits.groups);
            list.querySelectorAll("summary")[start]?.focus({preventScroll:true});
          }, "more-rules");
          list.append(more);
        };
        appendGroups(ui.limits.groups || 30);
      };
      search.oninput = mode.onchange = render;
      filter.append(search, mode);
      const select = (key, entityId = "") => {
        ui.focusSaved = false;
        ui.matchSource = entityId;
        search.value = entityId;
        mode.value = key;
        render();
        ui.focusSaved = Boolean(entityId);
        mode.focus();
      };
      tile.append(title);
      const entityNotice = this.entityAlertsNotice(ui.data.entity_alerts, select);
      if (entityNotice) tile.append(entityNotice);
      if (drafts) {
        const notice = el("div", "draft-notice");
        notice.setAttribute("role", "note");
        notice.append(
          el("b", "", tr("Disabled SMS drafts", "Ciorne SMS dezactivate") + " · " + drafts),
          el("p", "", tr(
            "Version 0.1.5 saved these drafts without their original conditions. Compare related alerts or edit and save a custom condition. Check the timing, then enable only one rule for each alert.",
            "Versiunea 0.1.5 a salvat aceste ciorne fără condițiile inițiale. Compară alertele asociate sau editează și salvează o condiție personalizată. Verifică temporizarea, apoi activează o singură regulă pentru fiecare alertă.",
          )),
          this.act(tr("Review drafts", "Verifică ciornele"), () => select("drafts"), "primary"),
        );
        tile.append(notice);
      }
      tile.append(summary);
      if (discovered.length || catalog) tile.append(this.discoverySummary(ui, discovered, select));
      tile.append(filter, review, ops, list);
      render();
      return tile;
    }
    customEntityFields(rule, text, select) {
      const tr = this.tr.bind(this);
      const name = text(tr("Alert name", "Numele alertei"), rule?.name || "", 70, true);
      const query = text(tr("Find an entity", "Caută o entitate"), "", 255, true);
      query.type = "search";
      query.placeholder = tr("Device name or entity ID", "Nume dispozitiv sau ID entitate");
      const entity = select(tr("Entity", "Entitate"), [], null, true);
      const hint = el("small", "entity-note");
      entity.parentElement.append(hint);
      const source = Object.keys(this.hass.states)
        .sort()
        .map((id) => [id, this.hass.states[id]?.attributes?.friendly_name || id]);
      const fill = (selected) => {
        const q = query.value.toLocaleLowerCase().trim();
        entity.replaceChildren(new Option(tr("Choose an entity…", "Alege o entitate…"), ""));
        let matches = 0;
        for (const [id, title] of source) {
          if (
            !q ||
            id.toLocaleLowerCase().includes(q) ||
            String(title).toLocaleLowerCase().includes(q)
          ) {
            matches++;
            if (matches <= 150 || selected === id)
              entity.add(
                new Option(title === id ? id : title + " · " + id, id, false, selected === id),
              );
          }
        }
        if (selected && !this.hass.states[selected]) {
          entity.add(new Option(selected, selected, false, true));
        }
        if (matches === 1 && !selected && q) entity.selectedIndex = 1;
        hint.textContent =
          entity.value ||
          (matches > 150
            ? tr(
                "Showing 150 matches. Refine your search.",
                "Sunt afișate 150 de rezultate. Restrânge căutarea.",
              )
            : tr(matches + " matches", matches + " rezultate"));
      };
      query.oninput = () => fill("");
      entity.onchange = () => {
        hint.textContent = entity.value;
      };
      fill(rule?.entity_id || "");
      return { name, entity };
    }
    customConditionFields(rule, text, select) {
      const tr = this.tr.bind(this);
      const comparison = select(
        tr("Condition", "Condiție"),
        [
          ["equals", tr("State is", "Starea este")],
          ["above", tr("Above", "Mai mare decât")],
          ["below", tr("Below", "Mai mic decât")],
        ],
        rule?.condition || "equals",
      );
      const value = text(tr("State or threshold", "Stare sau prag"), rule?.review_required ? "" : rule?.value ?? "", 100, true);
      const examples = el("small", "entity-note");
      value.parentElement.append(examples);
      const refresh = () => {
        examples.textContent =
          comparison.value === "equals"
            ? tr(
                "Use the exact state, for example on, off, unavailable, not_home or triggered.",
                "Folosește starea exactă, de exemplu on, off, unavailable, not_home sau triggered.",
              )
            : tr(
                "Enter a number in the entity’s current unit.",
                "Introdu un număr în unitatea entității.",
              );
        value.placeholder = comparison.value === "equals" ? "on" : "25";
        value.inputMode = comparison.value === "equals" ? "text" : "decimal";
      };
      comparison.onchange = refresh;
      refresh();
      return { comparison, value };
    }
    editAlert(ui, rule = null) {
      const tr = this.tr.bind(this),
        modal = el("dialog", "rule-dialog"),
        grid = el("div", "rule-grid"),
        header = el(
          "h2",
          "",
          rule ? tr("Edit alert", "Editează alerta") : tr("Add alert", "Adaugă alertă"),
        );
      modal.setAttribute("aria-label", header.textContent);
      const field = (title, input, wide = false) => {
        const label = el("label", wide ? "wide" : "");
        label.append(el("span", "", title), input);
        input.setAttribute("aria-label", title);
        grid.append(label);
        return input;
      };
      const text = (title, value = "", max = 255, wide = false) => {
        const input = field(title, el("input"), wide);
        input.type = "text";
        input.autocomplete = "off";
        input.maxLength = max;
        input.value = value;
        return input;
      };
      const select = (title, choices, current, wide = false) => {
        const control = field(title, el("select"), wide);
        for (const [k, v] of choices) control.add(new Option(v, k, false, current === k));
        return control;
      };
      const discovered = rule?.source === "discovery";
      const numeric = rule?.condition === "above" || rule?.condition === "below";
      let name, entity, comparison, value;
      if (rule?.review_required) {
        grid.append(el("div", "wide", tr(
          "Check the entity and enter a new condition. This draft cannot send SMS until you save and enable it.",
          "Verifică entitatea și introdu o condiție nouă. Ciorna nu poate trimite SMS-uri până când nu o salvezi și o activezi.",
        )));
      }
      if (discovered) {
        const source = el("div", "wide");
        source.append(
          el("div", "timing-rule", this.alertName(rule)),
          el("small", "entity-note", this.alertCondition(rule)),
        );
        grid.append(source);
      } else {
        ({ name, entity } = this.customEntityFields(rule, text, select));
      }
      const severity = select(
        tr("Severity", "Severitate"),
        this.alertLevels().map((k) => [k, this.alertLevel(k)]),
        rule?.severity || "warning",
        discovered && !numeric,
      );
      if (!discovered) {
        ({ comparison, value } = this.customConditionFields(rule, text, select));
      } else if (numeric) {
        const direction = rule.condition === "above"
          ? tr("Above", "Mai mare decât")
          : tr("Below", "Mai mic decât");
        value = text(direction + (rule.unit ? " (" + rule.unit + ")" : ""), rule.value, 100);
        value.inputMode = "decimal";
      }
      const { hold, cooldown } = this.timingFields(grid, rule);
      // A deliberate value, including zero, survives changes elsewhere in the form.
      if (!rule) {
        let edited = false;
        hold.oninput = () => { edited = true; };
        const suggestDelay = () => {
          if (edited) return;
          const offline = severity.value === "unavailable" ||
            (comparison.value === "equals" &&
              ["unavailable", "not_home", "offline", "not_connected", "disconnected"].includes(value.value.trim().toLowerCase()));
          hold.value = severity.value !== "critical" && offline ? 15 : 0;
        };
        severity.onchange = value.oninput = suggestDelay;
        comparison.addEventListener("change", suggestDelay);
      }
      const message = field(tr("SMS text", "Text SMS"), el("textarea"), true);
      message.maxLength = 160;
      message.value = rule?.message || "";
      const size = el("small", "entity-note");
      message.parentElement.append(size);
      const meter = () => {
        const [used, max] = count(message.value);
        size.textContent =
          used + " / " + max + " · " + tr("One SMS, fixed text only", "Un singur SMS, text fix");
        size.classList.toggle("danger", used > max);
        return used <= max;
      };
      message.oninput = meter;
      meter();
      if (discovered && rule.condition === "system")
        message.parentElement.append(el("small", "entity-note", tr(
          "Only this fixed text is sent. Notification content and repair details stay in Home Assistant.",
          "Se trimite doar acest text fix. Conținutul notificărilor și detaliile reparațiilor rămân în Home Assistant.",
        )));
      const footer = el("div", "rule-foot"),
        error = el("div", "rule-error"),
        feedback = el(
          "p",
          "",
          discovered ? tr(
            "Saving or restoring defaults turns this alert off. Review the SMS text, then enable it again.",
            "Salvarea sau restabilirea valorilor implicite dezactivează alerta. Verifică textul SMS și activeaz-o din nou.",
          ) : tr(
            "Saved alerts start disabled. Turn one on after checking the number and text.",
            "Alertele salvate sunt inițial inactive. Activează-le după ce verifici numărul și textul.",
          ),
        );
      error.setAttribute("role", "alert");
      const close = () => modal.close();
      const configure = (payload) =>
        this.alertChange(ui, { operation: "configure", id: rule.id, rule: payload }, modal, error);
      grid.addEventListener("input", () => {
        error.textContent = "";
      });
      const submit = () => {
        const invalid = (field, message) => {
          error.textContent = message;
          field.focus();
        };
        if (!discovered && !name.value.trim()) return invalid(name, tr("Enter a name.", "Introdu un nume."));
        if (!discovered && name.value.trim().length > 70)
          return invalid(name, tr("Shorten the name to 70 characters.", "Scurtează numele la 70 de caractere."));
        if (!discovered && (!entity.value || !this.hass.states[entity.value]))
          return invalid(entity, tr("Choose an existing entity.", "Alege o entitate existentă."));
        let target = value?.value.trim();
        if (value && !target)
          return invalid(value, tr("Enter a state or threshold.", "Introdu starea sau pragul."));
        if (discovered ? numeric : comparison.value !== "equals") {
          target = target.replace(",", ".");
          if (
            !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(target) ||
            !Number.isFinite(Number(target))
          )
            return invalid(value, tr("Enter a numeric threshold.", "Introdu un prag numeric."));
          if (discovered && rule.unit === "%" && (Number(target) < 0 || Number(target) > 100))
            return invalid(value, tr(
              "Enter a percentage from 0 to 100.",
              "Introdu un procent între 0 și 100.",
            ));
        }
        if (!hold.reportValidity() || !cooldown.reportValidity()) return;
        if (!message.value.trim() || !meter())
          return invalid(
            message,
            tr("Enter text that fits one SMS.", "Introdu un text care încape într-un SMS."),
          );
        const payload = {
          severity: severity.value,
          hold_seconds: hold.valueAsNumber,
          cooldown_minutes: cooldown.valueAsNumber,
          message: message.value.trim(),
        };
        if (value) payload.value = target;
        if (discovered) return configure(payload);
        payload.name = name.value.trim();
        payload.entity_id = entity.value;
        payload.condition = comparison.value;
        this.saveAlert(ui, rule, payload, modal, error);
      };
      if (discovered) {
        if (rule.overridden || rule.timing_overridden)
          footer.append(this.act(tr("Restore defaults", "Restabilește valorile implicite"), () => configure({})));
      } else if (rule) {
        const remove = () => {
          this.confirm(
            tr("Delete alert", "Șterge alerta"),
            tr(
              "Remove this rule and stop its SMS alerts?",
              "Ștergi această regulă și oprești alertele SMS asociate?",
            ) +
              "\n\n" +
              this.alertName(rule),
            tr("Delete", "Șterge"),
            () => {
              close();
              this.deleteAlert(ui, rule);
            },
          );
        };
        footer.append(this.act(tr("Delete", "Șterge"), remove, "danger"));
      }
      const actions = el("div", "actions");
      actions.append(
        this.act(this.t("cancel"), close),
        this.act(tr("Save alert", "Salvează alerta"), submit, "primary"),
      );
      footer.append(actions);
      modal.append(header, grid, feedback, error, footer);
      modal.oncancel = event => { if (ui.saving) event.preventDefault(); };
      modal.onclose = () => modal.remove();
      this.shadowRoot.append(modal);
      modal.showModal();
    }
    receiveAlerts(ui, data) {
      if (!Array.isArray(data.rules)) throw Error();
      // Establish the clock offset only on a fresh response. A local repaint
      // must never restart an existing countdown from the old server time.
      ui.serverOffset = Number.isFinite(data.server_time) ? data.server_time - Date.now() / 1000 : 0;
    }
    pendingAlerts(ui, data = ui.data) {
      clearInterval(this.countdown);
      ui.host.querySelector(".alert-queue")?.remove();
      const queued = data.rules.filter(rule => rule.pending);
      if (!queued.length) return;
      const tr = this.tr.bind(this);
      const box = this.tile(tr("Pending SMS", "SMS-uri în așteptare"), "timer-outline");
      box.classList.add("alert-queue", "wide");
      const timers = [];
      for (const rule of queued.sort((a,b) => a.pending.due_at - b.pending.due_at)) {
        const { triggered_at, due_at, stage } = rule.pending;
        const row = el("div", "queue-item");
        const timer = el("span");
        timer.setAttribute("role", "timer");
        timer.setAttribute("aria-label", this.alertName(rule));
        row.append(el("b", "", this.alertName(rule)), timer);
        if (stage === "waiting" && Number.isFinite(due_at)) {
          const bar = el("progress");
          bar.max = Math.max(1, due_at - triggered_at);
          bar.setAttribute("aria-label", tr("Delay elapsed", "Timp scurs"));
          row.append(bar);
          timers.push({ timer, bar, due_at });
        } else {
          timer.textContent = stage === "submitting"
            ? tr("Sending to modem", "Se trimite la modem")
            : tr("Queued", "În coadă");
        }
        box.append(row);
      }
      ui.host.querySelector(".delivery").after(box);
      if (!timers.length) return;
      // Anchor to HA's clock. Only the server can report the actual send outcome.
      const update = () => {
        const now = Date.now() / 1000 + ui.serverOffset;
        let running = false;
        for (const { timer, bar, due_at } of timers) {
          const left = Math.max(0, Math.ceil(due_at - now));
          running ||= left > 0;
          bar.value = Math.max(0, bar.max - left);
          const text = left > 0
            ? tr("Sending in " + left + " s", "Trimitere în " + left + " s")
            : tr("Waiting for status", "Se așteaptă starea");
          if (text !== timer.textContent) timer.textContent = text;
        }
        if (!running) clearInterval(this.countdown);
      };
      this.countdown = setInterval(update, 1000);
      update();
    }
    alertStamp(stamp, day = null) {
      const time = typeof stamp === "number" ? stamp : Date.parse(stamp) / 1000;
      const date = new Date(time * 1000);
      if (!Number.isFinite(date.getTime())) return el("span", "", "—");
      const language = this.ro ? "ro-RO" : "en-GB";
      const full = date.toLocaleString(language, {dateStyle:"medium", timeStyle:"medium"});
      const sameDay = day && date.toDateString() === new Date(day * 1000).toDateString();
      const node = el("time", "", sameDay ? date.toLocaleTimeString(language, {timeStyle:"medium"}) : full);
      node.dateTime = date.toISOString();
      node.title = full;
      return node;
    }
    alertLog(data, ui) {
      const tr = this.tr.bind(this),
        log = this.tile(tr("SMS history", "Istoric SMS"), "history");
      log.classList.add("alert-history");
      log.tabIndex = -1;
      const history = Array.isArray(data.history) ? data.history : [];
      if (!history.length) {
        log.append(
          el(
            "p",
            "",
            tr(
              "No recent sends. New attempts will appear here.",
              "Nicio trimitere recentă. Încercările noi vor apărea aici.",
            ),
          ),
        );
        return log;
      }
      const list = el("div", "");
      const render = () => {
        list.replaceChildren();
        const subset = ui.allHistory ? history : history.slice(0, 5);
        for (const item of subset) {
          const row = el("div", "log-item");
          const result = el("div", "spread");
          const source = item.source;
          const labels = {
            manual: tr("Manual SMS", "SMS manual"),
            notify: tr("Notification", "Notificare"),
            action: tr("SMS action", "Acțiune SMS"),
            automation: tr("Automation", "Automatizare"),
            alert: tr("Alert", "Alertă"),
          };
          const outcomes = {
            sent: tr("Modem reports sent", "Raportat ca trimis"),
            sending: tr("Sending", "Se trimite"),
            failed: tr("Failed", "Eșec"),
            unknown: tr("Unconfirmed", "Neconfirmat"),
            skipped: tr("Skipped", "Omis"),
            cancelled: tr("Cancelled", "Anulat"),
            blocked: tr("Blocked", "Blocat"),
            error: tr("Error", "Eroare"),
          };
          const reasons = {
            recovered: tr("Condition cleared", "Condiția a încetat"),
            acknowledged: tr("Alert acknowledged", "Alertă confirmată"),
            settings_changed: tr("Settings changed", "Setări modificate"),
            disabled: tr("Alerts disabled", "Alerte dezactivate"),
            unavailable: tr("Status unavailable", "Stare indisponibilă"),
            cooldown: tr("Cooldown active", "Pauză activă"),
            expired: tr("Queue time expired", "Timpul de așteptare a expirat"),
          };
          row.append(el("b", "", item.name || labels[source] || tr("SMS submission", "Trimitere SMS")));
          result.append(
            el(
              "small",
              item.status === "sent"
                ? "sent-ok"
                : ["failed", "error"].includes(item.status)
                  ? "danger"
                  : "",
              outcomes[item.status] || outcomes.unknown,
            ),
            this.alertStamp(item.time),
          );
          row.append(result);
          if (Object.hasOwn(reasons, item.reason))
            row.append(el("small", "log-reason", reasons[item.reason]));
          const timing = el("div", "log-timing");
          if (Number.isFinite(item.triggered_at))
            timing.append(el("span", "", tr("Triggered", "Declanșare")), this.alertStamp(item.triggered_at, item.time));
          if (Number.isFinite(item.submitted_at))
            timing.append(el("span", "", tr("Submitted", "Trimitere")), this.alertStamp(item.submitted_at, item.time));
          if (timing.childElementCount) row.append(timing);
          list.append(row);
        }
        if (history.length > 5)
          list.append(
            this.act(ui.allHistory ? tr("Show less", "Restrânge") : tr("Show all", "Arată tot"), () => {
              ui.allHistory = !ui.allHistory;
              render();
            }),
          );
      };
      render();
      log.append(
        list,
        el(
          "p",
          "",
          tr(
            "Modem status does not confirm delivery to the phone.",
            "Starea modemului nu confirmă livrarea la telefon.",
          ),
        ),
      );
      return log;
    }
    alertLevels() {
      return ["critical", "warning", "unavailable", "info"];
    }
    alertLevel(level) {
      return (
        {
          critical: this.tr("Critical", "Critice"),
          warning: this.tr("Warning", "Avertismente"),
          unavailable: this.tr("Offline", "Indisponibil"),
          info: this.tr("Information", "Informative"),
        }[level] || level
      );
    }
    alertColor(level) {
      return (
        { critical: "#ce4540", warning: "#dd8b10", unavailable: "#8261c7", info: "#1686ba" }[level] ||
        "var(--teal)"
      );
    }
    alertName(rule) {
      return (this.ro ? rule.name_ro : null) || rule.name || rule.entity_id;
    }
    alertCondition(rule) {
      if (rule.review_required) return rule.entity_id;
      if (rule.source === "discovery") {
        if (rule.condition === "system")
          return rule.value === "notifications"
            ? this.tr("New persistent notification from another source", "Notificare persistentă nouă de la altă sursă")
            : this.tr("New active Home Assistant repair", "Reparație activă nouă în Home Assistant");
        if (rule.condition === "equals")
          return rule.entity_id + " · " + this.tr("State is ", "Starea este ") + rule.value;
        return rule.entity_id + (rule.condition === "above" ? " > " : " < ") +
          rule.value + (rule.unit ? " " + rule.unit : "");
      }
      const description = (this.ro && rule.description_ro) || rule.description;
      if (rule.source === "entity") {
        if (rule.pending_binding)
          return rule.entity_id + " · " + this.tr("Waiting for a matching alert entity", "Se așteaptă o entitate de alertă corespunzătoare");
        if (!description || description === rule.entity_id)
          return rule.entity_id + " · " + this.tr("State is on", "Starea este on");
        return description.includes(rule.entity_id) ? description : rule.entity_id + " · " + description;
      }
      if (description) return description;
      const condition = { equals: "=", below: "<", above: ">" }[rule.condition] || "=";
      const entity = this.hass.states[rule.entity_id];
      const source = entity?.attributes?.friendly_name || rule.entity_id;
      return source + " " + condition + " " + rule.value;
    }
    toggleAlert(ui, rule) {
      if (rule.review_required) return;
      const tr = this.tr.bind(this);
      const change = () =>
        this.alertChange(ui, {
          operation: "toggle", id: rule.id, enabled: !rule.enabled,
          ...(!rule.enabled && rule.preview ? { preview: rule.preview } : {}),
        });
      if (rule.enabled) return change();
      if (this.alertBlockReason(rule)) return;
      const title = tr("Enable alert", "Activează alerta");
      const note = tr(
        "Future matches can send a billable SMS to your default recipient.",
        "Declanșările viitoare pot trimite SMS-uri contra cost către destinatarul implicit.",
      );
      this.confirm(
        title,
        [this.alertName(rule), this.alertCondition(rule), this.timingLabel(rule), "", rule.message, "", note].join("\n"),
        title,
        change,
      );
    }
    deleteAlert(ui, rule) {
      this.alertChange(ui, { operation: "delete", id: rule.id });
    }
    saveAlert(ui, rule, payload, modal, error) {
      this.alertChange(
        ui,
        { operation: "save", ...(rule ? { id: rule.id } : {}), rule: payload },
        modal,
        error,
      );
    }
    discoveryError(reason, review) {
      const tr = this.tr.bind(this);
      // HA can supply a translation key or just the service's English message.
      // Never display arbitrary exception text returned by a gateway.
      const key = reason?.translation_key || reason?.translationKey;
      const message = String(reason?.message || "");
      if (review) {
        return key === "discovery_devices_changed" || message.includes("The new device list changed")
          ? tr("The list changed. No devices were marked. Review the refreshed list and confirm again.",
              "Lista s-a schimbat. Niciun dispozitiv nu a fost marcat. Verifică lista actualizată și confirmă din nou.")
          : tr("Could not confirm the review. Check the refreshed device list before trying again.",
              "Nu am putut confirma verificarea. Consultă lista actualizată înainte de a reîncerca.");
      }
      if (key === "discovery_filters_changed" || message.includes("Discovery filters changed"))
        return tr("Filters changed elsewhere. Review the latest settings with your edits before saving.",
          "Filtrele s-au schimbat în altă sesiune. Verifică setările actuale și modificările tale înainte de salvare.");
      if (key === "discovery_selection_missing" || message.includes("A selected exclusion is no longer available"))
        return tr("A selected source disappeared. Review the sources and remove the missing one or wait for it to return.",
          "O sursă selectată a dispărut. Verifică lista și debifează sursa lipsă sau așteaptă să reapară.");
      if (key === "discovery_invalid_exclusions" || message.includes("Select each exclusion"))
        return tr("Check the exclusions. Select each source only once.",
          "Verifică excluderile. Selectează fiecare sursă o singură dată.");
      if (key === "discovery_invalid_filters" || message.includes("Check the discovery settings"))
        return tr("Check your filters and enter a whole number of days from 1 to 365.",
          "Verifică filtrele și introdu un număr întreg de zile între 1 și 365.");
      if (key === "discovery_invalid_request" || message.includes("Reopen discovery"))
        return tr("Discovery needs an updated list. Review changes before saving.",
          "Descoperirea necesită o listă actualizată. Verifică modificările înainte de salvare.");
      return tr("Could not confirm the save. Your edits are still here. Review the saved filters before trying again.",
        "Salvarea nu a putut fi confirmată. Modificările tale s-au păstrat. Verifică filtrele salvate înainte de a reîncerca.");
    }
    async alertChange(ui, params, modal, error) {
      const tr = this.tr.bind(this),
        root = ui.host;
      if (!root?.isConnected || ui.saving || this.busy) return;
      const n = this.seq;
      ui.saving = true;
      ui.error = null;
      const controls = [
        ...root.querySelectorAll("button:enabled"),
        ...(modal?.querySelectorAll("button:enabled") || []),
      ];
      controls.forEach((b) => (b.disabled = true));
      const link = root.closest("main");
      const scroll = link?.scrollTop;
      try {
        const data = await this.call("set_alert", { entry_id: this.gw.entry_id, ...params });
        if (n !== this.seq || !root.isConnected) return;
        this.receiveAlerts(ui, data);
        modal?.close();
        if (params.operation === "save") {
          ui.mode = "manual";
          ui.search = "";
          ui.closed.delete(params.rule.severity);
        }
        let canEnable = true;
        if (params.operation === "configure") {
          // A changed rule can move severity groups or drop out of Enabled.
          const saved = data.rules.find(r => r.id === params.id);
          ui.mode = saved ? "discovery:" + saved.category : "all";
          ui.search = saved?.entity_id || "";
          ui.focusSaved = Boolean(ui.search);
          canEnable = saved && !this.alertBlockReason(saved);
        }
        ui.reviewError = null;
        if (params.operation === "review") ui.mode = "discovery";
        ui.data = data;
        const saved = canEnable ? tr(
          "Saved. Enable the rule to receive SMS alerts.",
          "Regula a fost salvată. Activeaz-o pentru a primi alerte SMS.",
        ) : tr("Settings saved.", "Setări salvate.");
        ui.feedback = {
          filters: tr("Discovery filters saved.", "Filtrele de descoperire au fost salvate."),
          review: tr("Devices marked as reviewed.", "Dispozitivele au fost marcate ca verificate."),
          timing: tr("Timing saved.", "Temporizare salvată."),
          save: saved,
          configure: saved,
          delete: tr("Rule deleted.", "Regulă ștearsă."),
          toggle: params.enabled ? tr("Alert enabled.", "Alertă activată.") : tr("Alert disabled.", "Alertă dezactivată."),
        }[params.operation];
        ui.showNotice = !["toggle", "timing"].includes(params.operation);
        this.paintAlerts(ui);
        if (!ui.showNotice) {
          link.scrollTop = scroll;
          root.querySelectorAll(params.operation === "timing" ? ".rule-time" : "[role=switch]").forEach((b) => {
            if (b.dataset.key === params.id) b.focus({ preventScroll: true });
          });
        } else link.scrollTop = 0;
      } catch (reason) {
        if (n !== this.seq || !root.isConnected) return;
        ui.feedback = null;
        const review = params.operation === "review";
        const text = review || params.operation === "filters" ? this.discoveryError(reason, review) : tr(
          "Could not verify this change. Refresh the list before trying again.",
          "Nu s-a putut confirma modificarea. Actualizează lista înainte de a reîncerca.",
        );
        if (error && modal?.open) {
          error.textContent = text;
          if (params.operation === "filters") ui.filters?.failed();
        }
        else if (root.isConnected) {
          if (review) {
            ui.reviewError = text;
            ui.waitForReview = true;
            // Invalidate any read started before the rejected confirmation.
            ui.data = {...ui.data};
            this.watchAlerts(ui, true);
          } else ui.error = text;
          this.paintAlerts(ui);
          link.scrollTop = 0;
        }
      } finally {
        ui.saving = false;
        controls.forEach((b) => (b.disabled = false));
      }
    }
    paintAlerts(ui) {
      const tr = this.tr.bind(this),
        root = ui.host;
      ui.partial = false;
      const delivery = this.alertDelivery();
      if (!ui.data) delivery.querySelector(".alert-mobile-jump")?.remove();
      root.replaceChildren(delivery);
      const status = el("div", "wide");
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "polite");
      if (ui.showNotice && ui.feedback) status.classList.add("callout");
      else
        status.style.cssText =
          "position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)";
      if (ui.feedback) status.textContent = ui.feedback;
      root.append(status);
      if (ui.reviewError) root.append(el("div", "callout error wide", ui.reviewError));
      if (ui.error) root.append(el("div", "callout error wide", ui.error));
      if (ui.data) {
        this.pendingAlerts(ui);
        root.append(this.alertRules(ui, ui.data.rules));
      } else
        root.append(
          el(
            "div",
            "tile",
            ui.error
              ? tr(
                  "Check the integration and press Refresh.",
                  "Verifică integrarea și apasă Actualizează.",
                )
              : this.t("loading"),
          ),
        );
      const side = el("div", "alert-stack");
      if (ui.data) side.append(this.alertLog(ui.data, ui));
      side.append(this.alertSettings(), this.alertBlueprints(ui));
      root.append(side);
    }
    watchAlerts(ui, wake = false) {
      // Refresh HA's in-memory status on an alert edge, with a fallback for
      // state changes that keep the same active count. No router calls here.
      const root = ui.host,
        seq = this.seq,
        entry = this.gw.entry_id;
      const active = () =>
        root.isConnected && this.seq === seq && this.tab === "alerts" && this.gw?.entry_id === entry;
      const idle = () =>
        !document.hidden &&
        !this.busy &&
        !ui.saving &&
        !ui.error &&
        (!this.shadowRoot.querySelector("dialog") || ui.filters?.modal.open);
      if (!active()) return;
      this.watchUi = ui;
      if (ui.refreshing) {
        ui.wake ||= wake;
        return;
      }
      clearTimeout(this.tick);
      this.tick = setTimeout(async () => {
        if (!active()) return;
        if (!idle()) return this.watchAlerts(ui);
        ui.refreshing = true;
        const previous = ui.data;
        try {
          const next = await this.call("list_alerts", { entry_id: entry });
          if (!active() || !idle() || ui.data !== previous) return;
          this.receiveAlerts(ui, next);
          root.querySelector(".alert-stale")?.remove();
          if (ui.filters?.modal.open) {
            // The dialog lives outside the list and owns the pending selections.
            // Do not recreate any form elements when HA updates a countdown.
            ui.filters.sync(next.discovery);
            ui.data = next;
            ui.partial = true;
            if (next.rules.some(r => r.pending) || root.querySelector(".alert-queue"))
              this.pendingAlerts(ui, next);
            return;
          }
          // Avoid interrupting typing or an open picker. The discovery
          // shortcuts focus the closed filter, which must keep refreshing.
          const filter = root.querySelector(".filter select:focus");
          if (root.querySelector("input:focus,textarea:focus") ||
              (filter && CSS.supports("selector(select:open)") && filter.matches(":open"))) {
            if (next.rules.some(r => r.pending) || root.querySelector(".alert-queue")) {
              this.pendingAlerts(ui, next);
              ui.partial = true;
            }
            return;
          }
          if (
            !ui.partial && !ui.waitForReview && JSON.stringify(next.discovery) === JSON.stringify(previous.discovery) &&
            JSON.stringify(next.entity_alerts) === JSON.stringify(previous.entity_alerts) &&
            JSON.stringify(next.rules) === JSON.stringify(previous.rules) &&
            JSON.stringify(next.history) === JSON.stringify(previous.history)
          )
            return;
          const frame = root.closest("main"),
            scroll = frame.scrollTop;
          const focused = this.shadowRoot.activeElement;
          const key = focused?.dataset.key;
          const selected = focused?.closest?.(".alert-group")?.dataset.severity;
          const open = new Map([...root.querySelectorAll(".alert-group")].map((d) => [
            d.dataset.severity,
            d.open,
          ]));
          const expanded = root.querySelector(".alert-notify")?.open;
          const before = [...root.querySelectorAll(".alert-row")].find(
            (row) => row.getBoundingClientRect().bottom >= frame.getBoundingClientRect().top,
          );
          const anchor = before?.querySelector("[role=switch]")?.dataset.key;
          const top = before?.getBoundingClientRect().top;
          ui.data = next;
          ui.waitForReview = false;
          this.paintAlerts(ui);
          const groups = [...root.querySelectorAll(".alert-group")];
          for (const group of groups) {
            const state = open.get(group.dataset.severity);
            if (state !== undefined) group.open = state;
          }
          if (expanded && root.querySelector(".alert-notify"))
            root.querySelector(".alert-notify").open = true;
          frame.scrollTop = scroll;
          const toggles = [...root.querySelectorAll("[role=switch]")];
          const target = toggles.find((btn) => btn.dataset.key === anchor)?.closest(".alert-row");
          if (scroll > 0 && target && target.offsetHeight && top < frame.getBoundingClientRect().bottom)
            frame.scrollTop += target.getBoundingClientRect().top - top;
          if (filter) {
            root.querySelector(".filter select")?.focus({ preventScroll: true });
          } else if (key) {
            const buttons = focused.classList.contains("rule-time") ? [...root.querySelectorAll(".rule-time")]
              : focused.classList.contains("find-entity-alert") ? [...root.querySelectorAll(".find-entity-alert")]
              : focused.classList.contains("rule-edit") ? [...root.querySelectorAll(".rule-edit")] : toggles;
            buttons.find(btn => btn.dataset.key === key)?.focus({ preventScroll: true });
          } else if (selected && focused?.tagName === "SUMMARY") {
            groups.find((d) => d.dataset.severity === selected)
              ?.querySelector("summary")
              ?.focus({ preventScroll: true });
          }
        } catch {
          if (active() && ui.data === previous && !root.querySelector(".alert-stale")) {
            root.prepend(
              el(
                "div",
                "wide callout error alert-stale",
                this.tr(
                  "Alert status could not refresh. Last known values are shown.",
                  "Nu am putut actualiza alertele. Sunt afișate ultimele valori disponibile.",
                ),
              ),
            );
          }
        } finally {
          ui.refreshing = false;
          if (active()) this.watchAlerts(ui, ui.wake);
          ui.wake = false;
        }
      }, wake ? 250 : root.querySelector(".alert-queue") ? 2000 : 8000);
    }
    alerts(wrap) {
      const key = this.account + "|" + this.gw.entry_id;
      if (this.alertUi?.key !== key) this.alertUi = { key, closed: new Set() };
      const ui = { closed: this.alertUi.closed, prefs: this.alertUi };
      ui.host = el("div", "alerts-ui");
      wrap.append(this.alertStyle(), ui.host);
      const root = ui.host;
      if (this.busy) {
        root.append(el("div", "wide", this.t("loading")));
        return;
      }
      ui.saving = false;
      ui.data = ui.error = ui.feedback = null;
      this.paintAlerts(ui);
      this.call("list_alerts", { entry_id: this.gw.entry_id })
        .then((data) => {
          if (!root.isConnected || root !== ui.host) return;
          this.receiveAlerts(ui, data);
          ui.data = data;
          if (!ui.prefs.initialized) {
            ui.prefs.initialized = true;
            if (data.rules.length > 25) for (const level of this.alertLevels()) ui.closed.add(level);
          }
          this.paintAlerts(ui);
          this.watchAlerts(ui);
        })
        .catch(() => {
          if (!root.isConnected || root !== ui.host) return;
          ui.error = this.tr(
            "Could not load the alert rules.",
            "Regulile de alertare nu au putut fi încărcate.",
          );
          this.paintAlerts(ui);
        });
    }
    inspect() {
      this.clientControls = null;
      this.routerData = null;
      this.perform(
        () => this.call("router_info", { entry_id: this.gw.entry_id }),
        (r) => {
          this.routerData = r;
        },
      );
    }
    command(cmd, label, target, description) {
      const caution = this.tr(
        "This can interrupt connectivity. Check the target carefully. No automatic retry.",
        "Conexiunea poate fi întreruptă. Verifică ținta. Nu se reîncearcă automat.",
      );
      this.confirm(
        label,
        description + "\n\n" + caution,
        this.tr("Confirm change", "Confirmă modificarea"),
        () => {
          const data = { entry_id: this.gw.entry_id, command: cmd, confirm: true };
          if (target) data.target = target;
          this.perform(
            () => this.call("router_command", data),
            (r) => {
              this.routerData = null;
              this.clientControls = null;
              const states = {
                verified: this.tr("Change verified by the router.", "Modificare verificată."),
                submitted: this.tr(
                  "Request accepted. Refresh after the router finishes.",
                  "Solicitare acceptată. Actualizează după finalizare.",
                ),
                unchanged: this.tr("Already set. No change needed.", "Starea este deja cea dorită."),
              };
              this.notice = [
                states[r.status] ||
                  this.tr(
                    "Change unconfirmed. Verify in the Deco app before retrying.",
                    "Modificare neconfirmată. Verifică în aplicația Deco înainte de a reîncerca.",
                  ),
                r.status === "unknown",
              ];
            },
          );
        },
      );
    }
    trafficTimeout(stage) {
      const stages = {
        prepare: this.tr("while preparing the request", "la pregătirea cererii"),
        connect: this.tr("while connecting to the router", "la conectarea la router"),
        send: this.tr("while sending the request", "la trimiterea cererii"),
        headers: this.tr("while waiting for response headers", "în așteptarea antetelor răspunsului"),
        body: this.tr("while reading the response body", "la citirea conținutului răspunsului"),
        decode: this.tr("while decoding the response", "la decodarea răspunsului"),
        login: this.tr("while renewing the session", "la reînnoirea sesiunii"),
      };
      return this.tr("The client traffic check timed out", "Verificarea traficului clienților a expirat") +
        (Object.hasOwn(stages, stage) ? " " + stages[stage] : "") + ". " + this.tr(
          "Native readings are preserved. The next eligible poll will check for missing rates.",
          "Valorile citite direct de la Deco se păstrează. Vitezele lipsă vor fi verificate la următoarea interogare eligibilă.",
        );
    }
    webChecks(tile, web) {
      const stamp = this.date(web.checked, true);
      if (stamp) this.rows(tile, [[web.satellites
        ? this.tr("Last main Deco check", "Ultima verificare Deco principal")
        : this.tr("Last web check", "Ultima verificare web"), stamp]]);
      const satelliteStamp = this.date(web.satellites_checked, true);
      if (web.satellites && satelliteStamp) this.rows(tile, [[this.tr("Last satellite check", "Ultima verificare a satelitului"), satelliteStamp]]);
      const performance = this.tr("CPU and RAM", "CPU și RAM"),
        traffic = this.tr("Client traffic", "Trafic clienți");
      const recoveryLabel = (label, phase) => {
        if (phase === "performance") return label + " · CPU/RAM";
        if (phase === "traffic") return label + " · " + traffic;
        return label;
      };
      const phases = [
        ["login", this.tr("Session", "Sesiune")],
        ["performance", performance],
        ["traffic", traffic],
        ["recovery", recoveryLabel(this.tr("Session recovery", "Refacere sesiune"), web.recovery_phase)],
        ["satellites", this.tr("Satellite", "Satelit")],
        ["satellite_login", this.tr("Satellite session", "Sesiune satelit")],
        ["satellite_performance", this.tr("Satellite CPU/RAM", "CPU/RAM satelit")],
        ["satellite_recovery", recoveryLabel(this.tr("Satellite session recovery", "Refacere sesiune satelit"), web.satellite_recovery_phase)],
      ];
      const table = el("table", "web-checks");
      table.setAttribute("aria-label", this.tr("Web checks", "Verificări web"));
      const header = table.createTHead().insertRow();
      for (const label of [this.tr("Check", "Verificare"), this.tr("Result", "Rezultat"), this.tr("Time", "Durată")]) {
        const cell = el("th", "", label);
        cell.scope = "col";
        header.append(cell);
      }
      const body = table.createTBody();
      const failures = new Set(["timeout", "connection_error", "http_error", "router_error",
        "invalid_response", "auth_failed", "certificate_changed", "address_changed", "incomplete"]);
      for (const [phase, label] of phases) {
        const status = web[phase];
        if (!status) continue;
        const recovery = phase === "recovery" || phase === "satellite_recovery";
        const trigger = recovery && web[phase + "_trigger_code"] === -1 ? " (−1)" : "";
        const row = body.insertRow(), title = el("th", "", label + trigger);
        title.scope = "row";
        const ms = web[phase + "_ms"], code = web[phase + "_code"];
        const duration = Number.isFinite(ms) && ms >= 0
          ? (ms >= 1000 ? this.fmt(ms / 1000, " s", 2) : this.fmt(ms, " ms", 0))
          : "—";
        let result = (phase === "login" || phase === "satellite_login") && status === "ok"
          ? this.tr("Signed in", "Autentificată") : this.state(status);
        if (recovery && status === "ok")
          result = this.tr("Restored", "Refăcută");
        if (Number.isSafeInteger(code)) result = status === "http_error" ? "HTTP " + code : result + " · " + code;
        row.append(title, el("td", failures.has(status) ? "warn" : "", result), el("td", "", duration));
      }
      if (body.rows.length) tile.append(table);
      if (Number.isFinite(web.performance_timeout_seconds) && web.performance_timeout_seconds > 0) {
        tile.append(el("small", "", this.tr("CPU/RAM timeout", "Timp limită CPU/RAM") +
          " · " + this.fmt(web.performance_timeout_seconds, " s")));
      }
      if (web.traffic && web.traffic !== "skipped" && Number.isFinite(web.traffic_timeout_seconds) && Number.isFinite(web.traffic_limit_seconds)) {
        const wait = this.fmt(web.traffic_timeout_seconds, " s"), total = this.fmt(web.traffic_limit_seconds, " s");
        const limits = [this.tr("Traffic limits", "Limite pentru trafic")];
        if (Number.isFinite(web.traffic_connect_timeout_seconds)) {
          const connect = this.fmt(web.traffic_connect_timeout_seconds, " s");
          limits.push(this.tr("Connect and send up to " + connect + " each", "Conectare și trimitere de cel mult " + connect + " fiecare"));
        }
        limits.push(this.tr(wait + " per read wait", wait + " la fiecare citire"),
          this.tr(total + " total per request", total + " în total pe cerere"));
        tile.append(el("small", "", limits.join(" · ")));
      }
      if (web.status === "certificate_changed")
        tile.append(el("p", "callout error", this.tr(
          "Verify the router’s new certificate fingerprint before allowing web checks again.",
          "Verifică amprenta noului certificat al routerului înainte de a permite din nou verificările web.",
        )));
      else if (web.status === "auth_failed")
        tile.append(el("p", "callout error", this.tr(
          "Check the owner password before re-enabling web readings.",
          "Verifică parola proprietarului înainte de a reactiva citirile web.",
        )));
      else if (web.traffic === "timeout")
        tile.append(el("p", "callout", this.trafficTimeout(web.traffic_timeout_stage)));
      else if (web.performance === "ok" && failures.has(web.traffic))
        tile.append(el("p", "callout", this.tr(
          "The performance check succeeded. The web interface did not return current client traffic.",
          "Citirea performanței a reușit. Interfața web nu a furnizat date actuale despre traficul clienților.",
        )));
      else if (failures.has(web.performance) && web.traffic === "ok")
        tile.append(el("p", "callout", this.tr(
          "Client traffic was read successfully despite the CPU/RAM error.",
          "Traficul clienților a fost citit cu succes în ciuda erorii CPU/RAM.",
        )));
      if (["address_changed","certificate_changed"].includes(web.satellites))
        tile.append(el("p", "callout error", this.tr(
          "Check the satellite’s address and certificate. In Configure, select the satellite again and verify its fingerprint.",
          "Verifică adresa și certificatul satelitului. În Configurează, selectează din nou satelitul și verifică amprenta certificatului.",
        )));
      else if (web.satellites === "auth_failed")
        tile.append(el("p", "callout error", this.tr(
          "Check the satellite’s web login before re-enabling its readings.",
          "Verifică autentificarea web a satelitului înainte de a reactiva citirile.",
        )));
    }
    routerHealth(cols) {
      const health = this.info.router_health || {}, web = this.info.mesh.web || {};
      if (!health.router_state && !web.status && !web.satellites) return;
      const tile = this.tile(this.tr("Diagnostic checks", "Verificări de diagnosticare"), "clock-check-outline");
      if (health.router_state) {
        const firmware = health.firmware_checked
          ? this.state(health.firmware_cached ? "cached" : "fresh")
          : this.state(health.router_state === "paused" ? "paused" : "unavailable");
        this.rows(tile, [
          [this.tr("Router readings", "Citiri router"), this.state(health.router_state)],
          [this.tr("Last router check", "Ultima verificare a routerului"), this.date(health.router_checked, true) || "—"],
          [this.tr("Firmware readings", "Date firmware"), firmware],
          [this.tr("Last firmware check", "Ultima verificare firmware"), this.date(health.firmware_checked, true) || "—"],
        ]);
      }
      if (web.status || web.satellites) {
        const label = web.satellites ? this.tr("Main Deco web access","Acces web Deco principal") : this.tr("Web diagnostics", "Diagnosticare web");
        if (web.status) this.rows(tile, [[label, this.state(web.status)]]);
        if (web.status === "off" && !web.satellites) {
          tile.append(el("p", "", this.tr(
            "To enable read-only web checks, open the integration settings and choose Configure.",
            "Pentru a activa verificările web în mod de citire, deschide setările integrării și alege Configurează.",
          )));
        } else if (web.status !== "paused") {
          this.webChecks(tile, web);
        }
      }
      cols.append(tile);
    }
    routerReadings(cols) {
      const data=this.info.router||{}, units=this.info.router_units||{};
      const health = this.info.router_health || {}, cached = new Set(health.router_cached_fields);
      if (health.firmware_cached) {
        cached.add("update_available");
        cached.add("latest_firmware");
      }
      const groups=[
        [this.tr("DHCP and Ethernet","DHCP și Ethernet"),"ethernet",/^(dhcp_|wan_|fixed_|linked_|blocked)/],
        [this.tr("Wi-Fi and channels","Wi-Fi și canale"),"wifi",/^(band|wifi_|fast_|beam|quality|channel_|main_wifi|iot_wifi)/],
        [this.tr("Guest network","Rețea de oaspeți"),"account-group-outline",/^guest_/],
        [this.tr("Protection","Protecție"),"shield-check-outline",/^(web_|intrusion_|iot_protection|infected_|security_|last_incident|protected_)/],
        [this.tr("Traffic and last speed test","Trafic și ultimul test de viteză"),"speedometer",/^(qos|last_test)/],
        [this.tr("Maintenance","Întreținere"),"tools",/^(led|night|latest_|update_|auto_update|reboot_|router_)/],
      ];
      for(const [name,icon,match] of groups){
        const rows=[];
        for(const [k,v] of Object.entries(data)) {
          if(v==null || !match.test(k) || !routerLabels[k])continue;
          const value=k==="update_available" && typeof v==="boolean" ? (v ? this.tr("Yes","Da") : this.tr("No","Nu")) :
            typeof v==="boolean"?this.flag(v):typeof v==="number"?this.fmt(v,units[k]?" "+units[k]:"",2):
            /^(last_test_time|last_incident_time|router_observed)$/.test(k)?this.date(Date.parse(v)/1000,true):this.state(v);
          rows.push([this.tr(...routerLabels[k]),cached.has(k) ? value + " · " + this.state("cached") : value]);
        }
        if(!rows.length)continue;
        const t=this.tile(name,icon);
        if(match.test("guest_open") && data.guest_open)
          t.append(el("div","callout error",cached.has("guest_open")
            ? this.tr("At the last reading, guests could connect without a password.","La ultima citire, oaspeții se puteau conecta fără parolă.")
            : this.tr("Guests can connect without a password.","Oaspeții se pot conecta fără parolă.")));
        this.rows(t,rows);
        cols.append(t);
      }
    }
    router(wrap) {
      const w = this.info.mesh,
        r = this.routerData,
        allowed = this.gw.router_controls,
        cols = el("div", "cols");
      const wifi = this.tile(this.tr("Wi-Fi networks", "Rețele Wi-Fi"), "wifi");
      wrap.append(cols);
      cols.append(wifi);
      this.routerHealth(cols);
      this.routerReadings(cols);
      this.charts(cols,[[this.tr("Security incidents","Incidente de securitate"),"security_incidents"]]);
      if (!r) {
        this.rows(wifi, [
          [
            this.tr("Main Wi-Fi", "Rețeaua principală"),
            w.ssids?.main?.join(" · ") || this.flag(w.main_wifi),
          ],
          [
            this.tr("Guest Wi-Fi", "Rețeaua de oaspeți"),
            w.ssids?.guest?.join(" · ") || this.flag(w.guest_wifi),
          ],
        ]);
        wifi.append(
          el(
            "p",
            "",
            this.tr(
              "Read Wi-Fi bands, LED settings, WAN, security and channel quality directly from this Deco. This does not start a scan.",
              "Citește benzile Wi-Fi, LED-urile, conexiunea, protecția și calitatea canalelor. Nu se pornește o scanare.",
            ),
          ),
          this.act(
            this.tr("Read router details", "Citește detaliile"),
            () => this.inspect(),
            "primary",
            "refresh",
          ),
        );
      } else {
        if (!r.bands.length)
          wifi.append(
            el(
              "p",
              "",
              this.tr("No wireless details reported.", "Detaliile Wi-Fi nu au fost raportate."),
            ),
          );
        for (const b of r.bands) {
          const link = this.linkName(b.band);
          wifi.append(el("b", "", link));
          this.rows(wifi, [
            [b.ssid || this.tr("Main", "Principală"), this.flag(b.main)],
            [
              this.tr("Guest", "Oaspeți") + (b.guest_ssid ? " · " + b.guest_ssid : ""),
              this.flag(b.guest),
            ],
          ]);
          if (allowed && b.guest_control) {
            const name = b.guest
              ? this.tr("Disable guest Wi-Fi", "Oprește rețeaua de oaspeți")
              : this.tr("Enable guest Wi-Fi", "Pornește rețeaua de oaspeți");
            wifi.append(
              this.act(name + " · " + link, () =>
                this.command(
                  b.guest ? "guest_off" : "guest_on",
                  name,
                  b.band,
                  [link, b.guest_ssid].filter(Boolean).join(" · "),
                ),
              ),
            );
          }
        }
        const system = this.tile(this.tr("Network & LEDs", "Rețea și LED-uri"), "router-wireless");
        this.rows(system, [
          [this.tr("WAN reading", "Citire WAN"), this.wanLabel(r)],
          ["Ethernet WAN", this.state(r.ethernet_wan)],
          ["Cellular WAN", this.state(r.cellular_wan)],
          ["LED", this.flag(r.led)],
          [this.tr("Night mode", "Mod de noapte"), this.flag(r.night)],
          [this.tr("Channel quality", "Calitate canal"), this.state(r.quality)],
        ]);
        if (allowed && r.led_control) {
          const label = r.led
            ? this.tr("Turn LEDs off", "Stinge LED-urile")
            : this.tr("Turn LEDs on", "Aprinde LED-urile");
          system.append(
            this.act(label, () =>
              this.command(r.led ? "led_off" : "led_on", label, null, this.gw.title),
            ),
          );
        }
        if (allowed && ["idle", "optimal", "optimizable"].includes(r.quality)) {
          const label = this.tr("Scan channels", "Scanează canalele");
          system.append(this.act(label, () => this.command("scan", label, null, this.gw.title)));
          if (r.quality === "optimizable") {
            const opt = this.tr("Optimize Wi-Fi", "Optimizează Wi-Fi");
            system.append(
              this.act(opt, () => this.command("optimize", opt, null, this.gw.title), "caution"),
            );
          }
        }
        const security = this.tile(
          this.tr("Protection & traffic", "Protecție și trafic"),
          "shield-check-outline",
        );
        this.rows(security, [
          [this.tr("Web protection", "Protecție web"), this.flag(r.web_protection)],
          [this.tr("Intrusion prevention", "Prevenire intruziuni"), this.flag(r.intrusion_prevention)],
          [this.tr("IoT protection", "Protecție IoT"), this.flag(r.iot_protection)],
          [this.tr("Blocked clients", "Clienți blocați"), r.blocked],
          ["QoS", this.flag(r.qos)],
          ["QoS ↓", this.fmt(r.qos_down, " kbit/s")],
          ["QoS ↑", this.fmt(r.qos_up, " kbit/s")],
        ]);
        cols.append(system, security);
      }
      const opts = this.tile(this.tr("Router controls", "Comenzi router"), "tune-variant");
      cols.append(opts);
      opts.append(
        el(
          "p",
          "",
          allowed
            ? this.tr(
                "Experimental controls are enabled. Only supported actions appear. A dash means no reading was available.",
                "Comenzile experimentale sunt active. Apar doar acțiunile disponibile. Linia indică lipsa datelor.",
              )
            : this.tr(
                "Read-only mode. To allow changes, open integration settings and choose Configure. A dash means no reading was available.",
                "Mod de citire. Pentru modificări deschide setările integrării și alege Configurează. Linia indică lipsa datelor.",
              ),
        ),
        this.link(this.tr("Integration settings", "Setări integrare"), settingsPath),
      );
      if (!allowed) return;
      const controls = this.tile(
        this.tr("Wi-Fi client access & priority", "Acces și prioritate clienți Wi-Fi"),
        "account-lock-outline",
      );
      controls.classList.add("wide");
      cols.append(controls);
      controls.append(
        this.act(this.tr("Load manageable clients", "Încarcă lista de clienți"), () =>
          this.perform(
            () => this.call("client_controls", { entry_id: this.gw.entry_id }),
            (o) => {
              this.clientControls = o.clients;
            },
          ),
        ),
      );
      if (this.clientControls) {
        controls.append(
          el(
            "p",
            "",
            this.tr(
              "Check each device and the last two address bytes. Selections expire in two minutes. Do not block your administration device.",
              "Verifică dispozitivul și ultimele două grupuri ale adresei. Selecția expiră în două minute. Nu bloca dispozitivul de administrare.",
            ),
          ),
        );
        if (!this.clientControls.length)
          controls.append(
            el("p", "", this.tr("No eligible clients reported.", "Nu există clienți eligibili.")),
          );
        for (const c of this.clientControls) {
          const row = el("div", "device"),
            l = el("span"),
            right = el("div", "controls");
          l.append(el("b", "", c.name), el("small", "", c.suffix));
          const put = (cmd, label) =>
            right.append(
              this.act(
                label,
                () => this.command(cmd, label, c.ref, c.name + " · " + c.suffix),
                cmd === "block" ? "caution" : "",
              ),
            );
          if (typeof c.priority === "boolean")
            put(
              c.priority ? "unprioritize" : "prioritize",
              c.priority
                ? this.tr("Remove priority", "Elimină prioritatea")
                : this.tr("Prioritize 1 h", "Prioritate 1 h"),
            );
          put(
            c.blocked ? "unblock" : "block",
            c.blocked ? this.tr("Unblock", "Deblochează") : this.tr("Block", "Blochează"),
          );
          row.append(l, right);
          controls.append(row);
        }
      }
    }
    async call(service, data) {
      if (!this.hass?.user?.is_admin || !this.isConnected) throw Error();
      const reply = await this.hass.callWS({
        type: "call_service",
        domain: "tplink_deco_sms",
        service,
        service_data: data,
        return_response: true,
      });
      if (!reply?.response) throw Error();
      return reply.response;
    }
    async mailboxAction(command, item) {
      const page = this.page;
      if (this.busy || !page || this.tab !== "sms" || this.gw?.mailbox_actions !== true) return;
      if (item && (this.open !== item || !page.messages.includes(item))) return;
      if (command === "read" && (!item?.unread || item.readAttempted || this.box !== "inbox")) return;
      const seq = ++this.seq;
      const request = { entry_id: this.gw.entry_id, command, box: this.box, confirm: true };
      if (item) {
        request.message_id = item.id;
        request.timestamp = item.time;
        if (this.cursors.length) request.from_id = this.cursors.at(-1);
      }
      if (command === "read") item.readAttempted = true;
      this.busy = true;
      page.feedback = this.tr("Updating the Deco mailbox…", "Se actualizează mesajele pe Deco…");
      this.render();
      if (item) this.focusHeading();
      let reply;
      try {
        reply = await this.call("mailbox_action", request);
      } catch {
        // A lost response must never trigger an automatic retry.
      }
      if (seq !== this.seq) return;
      this.busy = false;
      if (Number.isSafeInteger(reply?.unread_messages) && reply.unread_messages >= 0)
        this.gw.unread_messages = reply.unread_messages;
      const confirmed =
        reply?.status === "verified" || (reply?.status === "unchanged" && command !== "delete");
      page.feedback = null;
      if (!confirmed) {
        page.uncertain = true;
        page.feedback = this.tr(
          "Deco could not confirm the change. Refresh the mailbox to check its current state.",
          "Deco nu a confirmat modificarea. Actualizează lista pentru a verifica starea mesajelor.",
        );
      } else if (command === "delete") {
        if (page.messages.length === 1 && this.cursors.length) this.cursors.pop();
        this.load();
        return;
      } else if (command === "read_all") {
        for (const row of page.messages) row.unread = false;
        page.feedback = this.tr(
          "All messages marked as read.",
          "Toate mesajele au fost marcate ca citite.",
        );
      } else {
        item.unread = false;
      }
      this.render();
      if (this.open) this.focusHeading();
    }
    mailboxFeedback(parent) {
      const page = this.page;
      if (!page?.feedback) return;
      const status = el("small", page.uncertain ? "danger" : "muted", page.feedback);
      status.setAttribute("role", page.uncertain ? "alert" : "status");
      status.style.padding = "8px 14px";
      parent.append(status);
    }
    async load(gateways = false) {
      if (this.busy) return;
      const id = ++this.seq;
      this.busy = true;
      this.error = false;
      this.page = this.open = null;
      this.view = "list";
      this.render();
      try {
        if (gateways) {
          const info = await this.call("list_gateways", {});
          if (id !== this.seq) return;
          if (!Array.isArray(info.gateways)) throw Error();
          this.gateways = info.gateways;
          this.gw = this.gateways.find((g) => g.entry_id === this.gw?.entry_id) || this.gateways[0];
        }
        if (this.gw?.mailbox) {
          const args = { entry_id: this.gw.entry_id, box: this.box, amount: 8 };
          if (this.cursors.length) args.from_id = this.cursors.at(-1);
          const page = await this.call("get_sms", args);
          if (id !== this.seq) return;
          if (!Array.isArray(page.messages)) throw Error();
          this.page = page;
        }
      } catch {
        if (id === this.seq) this.error = true;
      } finally {
        if (id === this.seq) {
          this.busy = false;
          this.render();
        }
      }
    }
    async post(check = false) {
      if (this.busy || (!check && !this.gw?.can_send) || this.view !== (check ? "result" : "review"))
        return;
      const seq = ++this.seq;
      const messageId = this.result?.id;
      if (check && !Number.isSafeInteger(messageId)) return;
      this.busy = true;
      this.view = "result";
      this.result = { status: "sending" };
      this.render();
      try {
        const response = await this.call(check ? "send_status" : "send_sms", {
          entry_id: this.gw.entry_id,
          ...(check ? { message_id: messageId } : { ...this.draft, manual: true }),
        });
        if (seq !== this.seq) return;
        this.result = response;
      } catch {
        if (seq === this.seq) this.result = { id: messageId, status: "unknown" };
      } finally {
        if (seq === this.seq) {
          this.busy = false;
          this.draft = null;
          this.render();
        }
      }
    }
    center(message, symbol = "inbox", retry = false) {
      const node = el("section", "center"),
        mark = el("div", "symbol");
      node.setAttribute("role", "status");
      mark.append(icon(symbol));
      node.append(mark, el("p", "", this.t(message)));
      if (retry)
        node.append(
          this.button(
            "retry",
            () => (this.tab === "sms" ? this.load(true) : this.overview(true)),
            "",
            "refresh",
          ),
        );
      return node;
    }
    date(time, full = false) {
      if (!time) return "";
      const d = new Date(time * 1000);
      if (!Number.isFinite(d.getTime())) return "";
      return d.toLocaleString(
        this.ro ? "ro-RO" : "en-GB",
        full
          ? { dateStyle: "medium", timeStyle: "short" }
          : d.toDateString() === new Date().toDateString()
            ? { timeStyle: "short" }
            : { month: "short", day: "numeric" },
      );
    }
    render() {
      clearInterval(this.countdown);
      this.watchUi = null;
      this.clearAddresses();
      const root = el("div", "wrap"),
        header = el("header"),
        main = el("main");
      root.lang = this.ro ? "ro" : "en";
      if (customElements.get("ha-menu-button")) {
        this.menu = el("ha-menu-button");
        this.menu.hass = this.hass;
        this.menu.narrow = this.narrow;
        header.append(this.menu);
      } else {
        const menu = this.button("menu", () => {}, "icon");
        menu.disabled = false;
        menu.onclick = () =>
          this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
        header.append(menu);
      }
      header.append(el("h1", "", "Deco SMS"));
      root.append(header, main);
      this.shadowRoot.replaceChildren(el("style", "", css), root);
      if (!this.account) {
        main.append(this.center("noAccess"));
        return;
      }
      const locked = ["edit", "review", "result"].includes(this.view);
      if (this.gw) {
        const select = el("select");
        select.setAttribute("aria-label", this.t("gateway"));
        for (const g of this.gateways)
          select.add(new Option(g.title, g.entry_id, false, g === this.gw));
        select.disabled = locked || this.busy || this.gateways.length === 1;
        select.onchange = () => {
          this.gw = this.gateways.find((g) => g.entry_id === select.value);
          this.unitKey = null;
          this.info = null;
          this.go(this.tab);
        };
        if (this.tab !== "units" || this.gateways.length > 1) header.append(select);
      }
      if (this.tab === "units") {
        this.units(root, header, main);
        return;
      }
      if (!this.gw) {
        main.append(
          this.center(this.busy ? "loading" : this.error ? "error" : "none", "inbox", !this.busy),
        );
        return;
      }
      const back = this.act(this.tr("Deco units", "Unități Deco"), () => this.go("units"), "units-back");
      back.prepend(icon("previous"));
      back.disabled ||= locked;
      header.insertBefore(back, header.querySelector("h1"));
      this.tabs(root, locked);
      if (this.tab !== "sms") {
        this.hub(main);
        return;
      }
      if (this.view !== "list") main.classList.add("detail");
      if (locked) main.classList.add("locked");
      const nav = el("nav");
      nav.setAttribute("aria-label", "SMS");
      for (const box of ["inbox", "outbox"]) {
        const tab = this.button(box, () => {
          this.box = box;
          this.cursors = [];
          this.load();
        });
        tab.setAttribute("aria-pressed", String(this.box === box));
        const count = this.gw.unread_messages;
        if (box === "inbox" && Number.isInteger(count) && count > 0) {
          tab.append(el("span", "badge", count));
          tab.setAttribute("aria-label", this.t(box) + ", " + count + " " + this.t("unread"));
        }
        nav.append(tab);
      }
      nav.append(
        el("div", "grow"),
        this.button(
          "refresh",
          () => {
            this.cursors = [];
            this.load(true);
          },
          "icon",
        ),
        this.button("new", () => this.compose(), "primary", "new", !this.gw.can_send),
      );
      main.append(nav);
      if (!this.gw.can_send) {
        const note = el(
          "div",
          "note",
          this.gw.send_enabled
            ? this.tr("Check the SIM and mailbox status.", "Verifică SIM și accesul la mesaje.")
            : this.t("disabled"),
        );
        note.append(
          this.act(this.tr("SMS settings", "Setări SMS"), () => this.go("alerts"), "linkbtn"),
        );
        main.append(note);
      }
      const card = el("div", "card"),
        left = el("section", "left"),
        right = el("article");
      card.append(left, right);
      main.append(card);
      left.inert = locked || this.busy;
      if (!this.page) {
        left.append(
          this.center(
            this.error || !this.gw.mailbox ? "error" : "loading",
            this.box,
            this.error || !this.gw.mailbox,
          ),
        );
      } else if (!this.page.messages.length && !this.cursors.length) {
        left.append(this.center("empty", this.box));
      } else this.list(left);
      const sheet = el("div", "sheet");
      right.append(sheet);
      if (this.view === "edit") this.editor(sheet);
      else if (this.view === "review") this.review(sheet);
      else if (this.view === "result") this.outcome(sheet);
      else if (this.open) this.reader(sheet);
      else {
        right.className = "center";
        right.replaceChildren(this.center("select", "inbox"));
      }
    }
    list(left) {
      if (!this.open) this.mailboxFeedback(left);
      if (
        this.box === "inbox" &&
        this.gw.mailbox_actions === true &&
        !this.page.uncertain &&
        (this.gw.unread_messages > 0 || this.page.messages.some((item) => item.unread))
      ) {
        const label = this.tr("Mark all as read", "Marchează toate ca citite");
        left.append(
          this.act(
            label,
            () =>
              this.confirm(
                label,
                this.tr(
                  "Mark every unread SMS on the Deco as read, including messages on other pages?",
                  "Marchezi toate SMS-urile de pe Deco ca citite, inclusiv pe cele de pe alte pagini?",
                ),
                label,
                () => this.mailboxAction("read_all"),
              ),
            "linkbtn",
            "email-check-outline",
          ),
        );
      }
      const scroll = el("div", "scroll");
      for (const item of this.page.messages) {
        const party = (this.box === "inbox" ? item.from : item.to) || this.t("unknownNumber");
        const row = el("button", "message"),
          top = el("div", "row");
        row.setAttribute("aria-current", String(item === this.open));
        if (item.unread) {
          const dot = el("span", "dot");
          dot.setAttribute("role", "img");
          dot.setAttribute("aria-label", this.t("unread"));
          top.append(dot);
        }
        top.append(
          el(item.unread ? "strong" : "span", "clip grow", party),
          el("time", "", this.date(item.time)),
        );
        row.append(top, el("span", "clip muted preview", item.content));
        row.onclick = () => {
          if (this.busy || !this.isConnected || !this.hass?.user?.is_admin) return;
          this.open = item;
          this.view = "read";
          if (
            item.unread &&
            this.box === "inbox" &&
            this.gw.mailbox_actions === true &&
            !this.page.uncertain &&
            !item.readAttempted
          ) {
            this.mailboxAction("read", item);
            return;
          }
          this.render();
          this.focusHeading();
        };
        scroll.append(row);
      }
      if (!this.page.messages.length) scroll.append(this.center("empty", this.box));
      const foot = el("footer"),
        last = this.page.messages.at(-1)?.id;
      foot.append(
        this.button(
          "previous",
          () => {
            this.cursors.pop();
            this.load();
          },
          "",
          "previous",
          !this.cursors.length,
        ),
        el("span", "muted", this.cursors.length + 1),
        this.button(
          "next",
          () => {
            this.cursors.push(last);
            this.load();
          },
          "",
          "next",
          !this.page.more || !Number.isSafeInteger(last) || this.cursors.includes(last),
        ),
      );
      left.append(scroll, foot);
    }
    focusHeading() {
      const h = this.shadowRoot.querySelector("h2");
      if (h) {
        h.tabIndex = -1;
        h.focus({ preventScroll: true });
      }
    }
    reader(sheet) {
      const item = this.open,
        incoming = this.box === "inbox",
        who = (incoming ? item.from : item.to) || this.t("unknownNumber");
      const top = el("div");
      top.append(
        el("div", "kicker", this.t(incoming ? "from" : "to")),
        el("h2", "", who),
        el("time", "", this.date(item.time, true)),
      );
      sheet.append(
        this.button(
          "back",
          () => {
            this.view = "list";
            this.open = null;
            this.render();
          },
          "back",
        ),
        top,
        el("div", "body", item.content),
      );
      this.mailboxFeedback(sheet);
      const actions = el("div", "actions");
      if (this.gw.mailbox_actions === true && !this.page.uncertain) {
        const label = this.tr("Delete SMS", "Șterge SMS-ul");
        actions.append(
          this.act(
            label,
            () =>
              this.confirm(
                label,
                this.tr(
                  "Permanently delete this message from the Deco? This cannot be undone.",
                  "Ștergi definitiv acest mesaj de pe Deco? Operațiunea este ireversibilă.",
                ) +
                  "\n" +
                  who +
                  " · " +
                  this.date(item.time, true),
                label,
                () => this.mailboxAction("delete", item),
              ),
            "danger",
            "delete-outline",
          ),
        );
      }
      if (incoming && this.gw.can_send && numberOK(who))
        actions.append(this.button("reply", () => this.compose(who), "push"));
      if (actions.childElementCount) sheet.append(actions);
    }
    compose(to = "") {
      this.view = "edit";
      this.draft = { to, message: "" };
      this.render();
      this.shadowRoot.querySelector(to ? "textarea" : "input")?.focus();
    }
    editor(sheet) {
      const recipient = el("label", "", this.t("to")),
        body = el("label", "", this.t("text"));
      const to = el("input"),
        msg = el("textarea"),
        feedback = el("small", "muted");
      to.type = "tel";
      to.autocomplete = msg.autocomplete = "off";
      to.value = this.draft.to;
      msg.value = this.draft.message;
      msg.spellcheck = false;
      msg.rows = 5;
      recipient.append(to, el("small", "muted", this.t("numberHint")));
      body.append(msg, feedback);
      const review = this.button(
        "review",
        () => {
          this.view = "review";
          this.render();
          this.focusHeading();
        },
        "primary",
      );
      const update = () => {
        this.draft = { to: to.value.trim(), message: msg.value };
        const [n, max] = count(msg.value);
        feedback.textContent = n + "/" + max + " · " + this.t(n > max ? "tooLong" : "limit");
        feedback.className = n > max ? "danger" : "muted";
        review.disabled =
          !numberOK(this.draft.to) || n > max || !msg.value.trim() || msg.value.includes("\0");
      };
      to.oninput = msg.oninput = update;
      update();
      const actions = el("div", "actions");
      actions.append(
        this.button("cancel", () => {
          this.draft = null;
          if (!this.page) this.go("home");
          else {
            this.view = this.open ? "read" : "list";
            this.render();
          }
        }),
        review,
      );
      sheet.append(el("h2", "", this.t("new")), recipient, body, actions);
    }
    review(sheet) {
      const actions = el("div", "actions");
      actions.append(
        this.button("edit", () => {
          this.view = "edit";
          this.render();
          this.shadowRoot.querySelector("textarea").focus();
        }),
        this.button("send", () => this.post(), "primary", "outbox"),
      );
      sheet.append(
        el("h2", "", this.t("confirmation")),
        el("strong", "", this.t("to") + " · " + this.draft.to),
        el("div", "body", this.draft.message),
        el("p", "muted", this.t("cost")),
        actions,
      );
    }
    outcome(sheet) {
      const { id, status, saved, reason_code, reason } = this.result;
      const key = ["sent", "failed", "sending"].includes(status) ? status : "unknown";
      const mark = el("div", "symbol");
      mark.append(icon(key));
      sheet.setAttribute("role", "status");
      sheet.append(mark, el("h2", "", this.t(key)));
      if (key === "sent" && saved === false) sheet.append(el("p", "muted", this.t("unsaved")));
      if (key === "sent")
        sheet.append(el("p", "muted", this.tr(
          "Delivery to the recipient is unconfirmed.",
          "Livrarea către destinatar nu este confirmată.",
        )));
      if (key === "failed" && reason)
        sheet.append(el("div", "callout error", this.smsExplanation(reason)));
      if (key === "failed" && Number.isInteger(reason_code))
        sheet.append(el("p", "muted", this.t("code") + " " + reason_code));
      const actions = el("div", "actions");
      if (["unknown", "sending"].includes(key) && Number.isSafeInteger(id))
        actions.append(this.button("status", () => this.post(true), "", "refresh"));
      actions.append(
        this.button(
          "done",
          () => {
            this.result = null;
            this.view = "list";
            this.open = null;
            this.go("home");
          },
          "primary",
        ),
      );
      sheet.append(actions);
    }
  }
  customElements.define(TAG, DecoSmsPanel);
  // Older Home Assistant sessions can retain a previous versioned panel name.
  for (const version of ["012", "013", "014", "015", "016", "017"]) {
    const alias = "tplink-deco-sms-panel-v" + version;
    if (!customElements.get(alias)) {
      customElements.define(alias, class extends DecoSmsPanel {});
    }
  }
})();
