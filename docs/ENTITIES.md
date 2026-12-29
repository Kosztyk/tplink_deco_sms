# Home Assistant entity reference

[TP-Link Deco SMS](../README.md) · v0.1.8 · [Setup and troubleshooting](../custom_components/tplink_deco_sms/README.md)

The unit cards and discovery summary are panel features and create no additional entities. [Alert diagnostics](../custom_components/tplink_deco_sms/README.md#verify-alerts-with-diagnostics) include per-rule timing and discovery counts without adding a Recorder entry for each suggestion.

The [web client table timings and timeout stage](../custom_components/tplink_deco_sms/README.md#checking-a-slow-client-table) appear in the panel and downloaded diagnostics. They do not add sensors.

Find an entity by its English or Romanian label. Home Assistant can prefix the label with a device name. Use the actual entity ID from **Settings → Devices & services → Entities** in automations. The key in the last column identifies the reading in the integration source.

| Device | Sensors | Binary sensors | Other entities |
| --- | ---: | ---: | --- |
| Gateway | 150 | 48 | Two buttons, one sending permission switch and one notification entity |
| Each Deco node | 20 | 3 | Includes the main Deco when it appears in the mesh |
| Each monitored client | 14 | 5 | Presence tracker and optional access switch |

These counts describe the available definitions across supported firmware variants. They include alternative radio layouts and optional diagnostics. Your devices will usually expose fewer. **Enabled** and **Disabled** describe the default in the entity registry once the reading is discovered. A disabled entity can still have a value in the panel. Enable it in the registry if you want to use it in a dashboard, automation or Recorder history.

The unit column gives the native unit or date type. Home Assistant can display converted units. A dash means no unit applies. Binary sensors report on or off, with Home Assistant sometimes showing a label such as *Connected*. An unavailable reading does not establish that the condition is off.

[Mesh](#mesh-and-traffic) · [Polling](#polling-health) · [Deco nodes](#each-deco-node) · [Clients](#each-monitored-client) · [Wi-Fi](#wi-fi-and-guest-network) · [Radios](#wi-fi-radios) · [Router](#router-and-internet) · [Security](#security-and-maintenance) · [Failover](#wan-and-failover) · [LTE](#mobile-network-and-sim) · [Allowance](#data-allowance) · [SMS](#sms-and-mailbox) · [Alerts](#alert-counters) · [Controls](#buttons-switches-and-notifications)

## Mesh and traffic

Use **Discovered clients online** for the current client list. **Reported clients** needs independent totals from the nodes. An Ethernet device can also belong to the main network, so avoid adding network and link counts together. The four optional traffic counters show how much of the client list has speed data.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Mesh data source | Sursă date mesh | — | Enabled | `mesh_source` |
| Operating mode | Mod de funcționare | — | Enabled | `operation_mode` |
| CPU usage | Utilizare procesor | % | Enabled | `cpu` |
| Memory usage | Utilizare memorie | % | Enabled | `memory` |
| Smoothed CPU usage | Utilizare medie procesor | % | Enabled | `cpu_average` |
| Smoothed memory usage | Utilizare medie memorie | % | Enabled | `memory_average` |
| Download | Descărcare | kB/s | Enabled | `down` |
| Upload | Încărcare | kB/s | Enabled | `up` |
| Client list integrity | Integritatea listei de clienți | — | Enabled | `client_health` |
| Mesh nodes | Unități mesh | — | Enabled | `node_count` |
| Online nodes | Unități online | — | Enabled | `online_nodes` |
| Reported clients | Clienți raportați | — | Enabled | `reported_clients` |
| Discovered clients online | Clienți detectați online | — | Enabled | `tracked_clients` |
| Main network clients | Clienți rețea principală | — | Enabled | `main_clients` |
| Guest clients | Clienți oaspeți | — | Enabled | `guest_clients` |
| IoT clients | Clienți IoT | — | Enabled | `iot_clients` |
| Ethernet clients | Clienți Ethernet | — | Enabled | `wired_clients` |
| 2.4 GHz clients | 2,4 GHz clienți | — | Enabled | `band2_4_clients` |
| 5 GHz clients | 5 GHz clienți | — | Enabled | `band5_clients` |
| 6 GHz clients | 6 GHz clienți | — | Enabled | `band6_clients` |
| Client count difference | Diferență de clienți | — | Enabled | `coverage_gap` |
| Traffic records outside the client list | Înregistrări de trafic din afara listei de clienți | — | Disabled | `client_speed_extra` |
| Discovered clients with traffic records | Clienți descoperiți cu date de trafic | — | Disabled | `client_speed_matched` |
| Discovered clients without traffic records | Clienți descoperiți fără date de trafic | — | Disabled | `client_speed_missing` |
| Clients in traffic table | Clienți în tabelul de trafic | — | Disabled | `client_speed_rows` |

## Polling health

Node and client polls can fail independently. Check the last success alongside the status before treating a change as an outage.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Node response time | Timp de răspuns unități | ms | Enabled | `nodes_ms` |
| Node poll status | Stare citire unități | — | Enabled | `nodes_status` |
| Node last successful poll | Ultima citire reușită unități | Timestamp | Enabled | `nodes_success` |
| Node timeouts | Expirări timp de răspuns unități | — | Enabled | `nodes_timeouts` |
| Node last poll error | Ultima eroare unități | — | Enabled | `nodes_error` |
| Client response time | Timp de răspuns clienți | ms | Enabled | `clients_ms` |
| Client poll status | Stare citire clienți | — | Enabled | `clients_status` |
| Client last successful poll | Ultima citire reușită clienți | Timestamp | Enabled | `clients_success` |
| Client timeouts | Expirări timp de răspuns clienți | — | Enabled | `clients_timeouts` |
| Client last poll error | Ultima eroare clienți | — | Enabled | `clients_error` |

## Each Deco node

Open the device for the main Deco or a satellite. Link rate is the negotiated capacity. Download and upload measure actual traffic. The optional HTTPS reader can supply CPU and memory for one selected satellite.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Download | Descărcare | kB/s | Enabled | `down` |
| Upload | Încărcare | kB/s | Enabled | `up` |
| CPU usage | Utilizare procesor | % | Enabled | `cpu` |
| Memory usage | Utilizare memorie | % | Enabled | `memory` |
| Transmit link rate | Viteză legătură de emisie | Mbit/s | Enabled | `tx_rate` |
| Receive link rate | Viteză legătură de recepție | Mbit/s | Enabled | `rx_rate` |
| Connected clients | Clienți conectați | — | Enabled | `clients` |
| Backhaul type | Legătură între unități | — | Enabled | `backhaul` |
| Installed firmware | Firmware instalat | — | Enabled | `firmware` |
| Hardware version | Versiune hardware | — | Enabled | `hardware` |
| Parent node | Unitate părinte | — | Enabled | `parent` |
| Uptime | Timp de funcționare | s | Enabled | `uptime` |
| Discovered clients online | Clienți detectați online | — | Enabled | `tracked_clients` |
| Main network clients | Clienți rețea principală | — | Enabled | `main_clients` |
| Guest clients | Clienți oaspeți | — | Enabled | `guest_clients` |
| IoT clients | Clienți IoT | — | Enabled | `iot_clients` |
| Ethernet clients | Clienți Ethernet | — | Enabled | `wired_clients` |
| 2.4 GHz clients | 2,4 GHz clienți | — | Enabled | `band2_4_clients` |
| 5 GHz clients | 5 GHz clienți | — | Enabled | `band5_clients` |
| 6 GHz clients | 6 GHz clienți | — | Enabled | `band6_clients` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| Online | Conectat | Enabled | `online` |
| Internet | Internet | Enabled | `internet` |
| Wired backhaul | Legătură prin cablu | Enabled | `wired` |

## Each monitored client

Select **Clients → Details → Monitor device** to create a router-based `device_tracker` and individual readings. The tracker uses the monitored device name. Unknown presence during an incomplete poll does not count as a confirmed departure.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Download | Descărcare | kB/s | Enabled | `down` |
| Upload | Încărcare | kB/s | Enabled | `up` |
| Transmit link rate | Viteză legătură de emisie | Mbit/s | Enabled | `tx_rate` |
| Receive link rate | Viteză legătură de recepție | Mbit/s | Enabled | `rx_rate` |
| Network interface | Interfață de rețea | — | Enabled | `network` |
| Connection type | Tip de conexiune | — | Enabled | `link` |
| Connected node | Unitate conectată | — | Enabled | `node` |
| Last seen | Ultima conectare observată | Timestamp | Enabled | `last_seen` |
| Client signal | Semnal client | dBm | Enabled | `signal_dbm` |
| Preferred node | Unitate preferată | — | Enabled | `preferred_node` |
| Preferred band | Bandă preferată | — | Enabled | `preferred_band` |
| Priority remaining | Prioritate rămasă | s | Enabled | `priority_remaining` |
| Download limit | Limită descărcare | kbit/s | Enabled | `download_limit` |
| Upload limit | Limită încărcare | kbit/s | Enabled | `upload_limit` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| Online | Conectat | Enabled | `online` |
| Client isolation | Izolare client | Enabled | `isolation` |
| Mesh steering | Roaming mesh | Enabled | `mesh` |
| Priority | Prioritate | Enabled | `priority` |
| Speed limit | Limită de viteză | Enabled | `speed_limit` |

## Wi-Fi and guest network

Guest settings apply to the existing guest network. The Router tab provides the supported administrator actions. Reading a setting does not change it.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Channel status | Stare canal | — | Disabled | `quality` |
| Channel advice | Recomandare canal | — | Disabled | `channel_advice` |
| Wi-Fi hours | Interval Wi-Fi | — | Disabled | `wifi_window` |
| Guest time remaining | Timp rămas pentru oaspeți | s | Disabled | `guest_remaining` |
| Guest download limit | Limită descărcare oaspeți | kbit/s | Disabled | `guest_down` |
| Guest upload limit | Limită încărcare oaspeți | kbit/s | Disabled | `guest_up` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| Main Wi-Fi | Wi-Fi principal | Enabled | `main_wifi` |
| Guest Wi-Fi | Wi-Fi oaspeți | Enabled | `guest_wifi` |
| Guest Wi-Fi without password | Wi-Fi oaspeți fără parolă | Enabled | `guest_open` |
| Guest isolation | Izolarea oaspeților | Disabled | `guest_isolation` |
| Guest bandwidth limit | Limită de viteză pentru oaspeți | Disabled | `guest_limit` |
| IoT Wi-Fi | Wi-Fi IoT | Disabled | `iot_wifi` |
| Fast roaming | Roaming rapid | Disabled | `fast_roaming` |
| Beamforming | Beamforming | Disabled | `beamforming` |
| Wi-Fi schedule | Program Wi-Fi | Disabled | `wifi_schedule` |

## Wi-Fi radios

A Deco may report a single 5 or 6 GHz radio or separate radios numbered 1 and 2. A radio can have both channel advice and separate flags for automatic channel and width selection.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| 2.4 GHz channel | 2,4 GHz canal | — | Disabled | `band2_4_channel` |
| 2.4 GHz width | 2,4 GHz lățime canal | MHz | Disabled | `band2_4_width` |
| 2.4 GHz advice | 2,4 GHz recomandare | — | Disabled | `band2_4_advice` |
| 5 (1) GHz channel | 5 (1) GHz canal | — | Disabled | `band5_1_channel` |
| 5 (1) GHz width | 5 (1) GHz lățime canal | MHz | Disabled | `band5_1_width` |
| 5 (1) GHz advice | 5 (1) GHz recomandare | — | Disabled | `band5_1_advice` |
| 5 (2) GHz channel | 5 (2) GHz canal | — | Disabled | `band5_2_channel` |
| 5 (2) GHz width | 5 (2) GHz lățime canal | MHz | Disabled | `band5_2_width` |
| 5 (2) GHz advice | 5 (2) GHz recomandare | — | Disabled | `band5_2_advice` |
| 5 GHz channel | 5 GHz canal | — | Disabled | `band5_channel` |
| 5 GHz width | 5 GHz lățime canal | MHz | Disabled | `band5_width` |
| 5 GHz advice | 5 GHz recomandare | — | Disabled | `band5_advice` |
| 6 GHz channel | 6 GHz canal | — | Disabled | `band6_channel` |
| 6 GHz width | 6 GHz lățime canal | MHz | Disabled | `band6_width` |
| 6 GHz advice | 6 GHz recomandare | — | Disabled | `band6_advice` |
| 6 (1) GHz channel | 6 (1) GHz canal | — | Disabled | `band6_1_channel` |
| 6 (1) GHz width | 6 (1) GHz lățime canal | MHz | Disabled | `band6_1_width` |
| 6 (1) GHz advice | 6 (1) GHz recomandare | — | Disabled | `band6_1_advice` |
| 6 (2) GHz channel | 6 (2) GHz canal | — | Disabled | `band6_2_channel` |
| 6 (2) GHz width | 6 (2) GHz lățime canal | MHz | Disabled | `band6_2_width` |
| 6 (2) GHz advice | 6 (2) GHz recomandare | — | Disabled | `band6_2_advice` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| 2.4 GHz automatic channel | 2,4 GHz canal automat | Disabled | `band2_4_auto_channel` |
| 2.4 GHz automatic width | 2,4 GHz lățime automată | Disabled | `band2_4_auto_width` |
| 5 (1) GHz automatic channel | 5 (1) GHz canal automat | Disabled | `band5_1_auto_channel` |
| 5 (1) GHz automatic width | 5 (1) GHz lățime automată | Disabled | `band5_1_auto_width` |
| 5 (2) GHz automatic channel | 5 (2) GHz canal automat | Disabled | `band5_2_auto_channel` |
| 5 (2) GHz automatic width | 5 (2) GHz lățime automată | Disabled | `band5_2_auto_width` |
| 5 GHz automatic channel | 5 GHz canal automat | Disabled | `band5_auto_channel` |
| 5 GHz automatic width | 5 GHz lățime automată | Disabled | `band5_auto_width` |
| 6 GHz automatic channel | 6 GHz canal automat | Disabled | `band6_auto_channel` |
| 6 GHz automatic width | 6 GHz lățime automată | Disabled | `band6_auto_width` |
| 6 (1) GHz automatic channel | 6 (1) GHz canal automat | Disabled | `band6_1_auto_channel` |
| 6 (1) GHz automatic width | 6 (1) GHz lățime automată | Disabled | `band6_1_auto_width` |
| 6 (2) GHz automatic channel | 6 (2) GHz canal automat | Disabled | `band6_2_auto_channel` |
| 6 (2) GHz automatic width | 6 (2) GHz lățime automată | Disabled | `band6_2_auto_width` |

## Router and internet

DHCP sensors report counts. The last speed test comes from the router. Polling does not start a speed test.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Last router reading | Ultima citire router | Timestamp | Disabled | `router_observed` |
| Router read errors | Erori citire router | — | Disabled | `router_errors` |
| LED mode | Mod LED | — | Enabled | `led_mode` |
| LED night hours | Interval de noapte LED | — | Disabled | `led_window` |
| DHCP reservations | Rezervări DHCP | — | Enabled | `dhcp_reservations` |
| DHCP leases | Alocări DHCP | — | Enabled | `dhcp_leases` |
| DHCP pool size | Capacitate DHCP | — | Disabled | `dhcp_capacity` |
| DHCP addresses in use | Adrese DHCP utilizate | — | Disabled | `dhcp_in_use` |
| WAN port mode | Mod port WAN | — | Disabled | `wan_port_mode` |
| Fixed WAN port | Port WAN fix | — | Disabled | `fixed_wan_port` |
| Connected WAN port | Port WAN conectat | — | Disabled | `linked_wan_port` |
| WAN link speed | Viteză legătură WAN | Mbit/s | Disabled | `wan_port_speed` |
| QoS download | Descărcare QoS | kbit/s | Disabled | `qos_down` |
| QoS upload | Încărcare QoS | kbit/s | Disabled | `qos_up` |
| Blocked devices | Dispozitive blocate | — | Disabled | `blocked` |
| Test download | Descărcare la test | kbit/s | Disabled | `last_test_download` |
| Test upload | Încărcare la test | kbit/s | Disabled | `last_test_upload` |
| Test latency | Latență la test | ms | Disabled | `last_test_latency` |
| Test jitter | Variația latenței | ms | Disabled | `last_test_jitter` |
| Last speed test | Ultimul test de viteză | Timestamp | Disabled | `last_test_time` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| LEDs | LED-uri | Disabled | `led` |
| Night mode | Mod de noapte | Disabled | `night` |
| QoS | QoS | Disabled | `qos` |

## Security and maintenance

Security history contains incident counts and the last reported time. Check installed firmware on each node. A pending update or scheduled reboot is informational.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Security incidents | Incidente de securitate | — | Enabled | `security_incidents` |
| Last security incident | Ultimul incident de securitate | Timestamp | Disabled | `last_incident_time` |
| Days protected | Zile de protecție | d | Disabled | `protected_days` |
| Latest firmware | Ultima versiune firmware | — | Disabled | `latest_firmware` |
| Update window | Interval actualizări | — | Disabled | `auto_update_window` |
| Reboot time | Oră repornire | — | Disabled | `reboot_time` |
| Reboot frequency | Frecvență repornire | — | Disabled | `reboot_repeat` |
| Reboot day | Zi repornire | — | Disabled | `reboot_day` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| Web protection | Protecție web | Disabled | `web_protection` |
| Intrusion prevention | Prevenire intruziuni | Disabled | `intrusion_prevention` |
| IoT protection | Protecție IoT | Disabled | `iot_protection` |
| Block infected devices | Blocare dispozitive infectate | Disabled | `infected_device_blocking` |
| Security update in progress | Actualizare securitate în curs | Disabled | `security_updating` |
| Firmware update available | Actualizare firmware disponibilă | Enabled | `update_available` |
| Automatic updates | Actualizări automate | Disabled | `auto_update` |
| Scheduled reboot | Repornire programată | Disabled | `reboot_schedule` |

## WAN and failover

**Active uplink** describes the observed internet path. **Uplink evidence** identifies the source. A configured backup alone cannot prove that data is flowing over LTE. Times reflect when Home Assistant observed a change.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Ethernet WAN status | Stare WAN Ethernet | — | Enabled | `ethernet_wan` |
| Cellular WAN status | Stare WAN mobil | — | Enabled | `cellular_wan` |
| Active uplink | Conexiune activă | — | Enabled | `active_uplink` |
| Uplink evidence | Sursă stare conexiune | — | Enabled | `uplink_source` |
| Uplink observed since | Conexiune observată din | Timestamp | Enabled | `uplink_since` |
| Last uplink change | Ultima schimbare a conexiunii | Timestamp | Enabled | `last_switch_time` |
| Time on mobile network | Timp pe rețeaua mobilă | s | Enabled | `cellular_seconds` |
| Offline detection | Detectare întrerupere internet | — | Enabled | `detection_mode` |
| Cellular backup discovery | Detectare conexiune de rezervă | — | Enabled | `backup_status` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| Wired internet loss | Conexiune prin cablu întreruptă | Enabled | `wired_lost` |
| Cellular backup enabled | Conexiune mobilă de rezervă activată | Enabled | `cellular_backup_enabled` |
| Mobile backup active | Rezervă mobilă în uz | Enabled | `failover_active` |
| Mobile backup failure | Eroare conexiune de rezervă | Enabled | `backup_failed` |

## Mobile network and SIM

Compare signal strength with radio quality and the active band. Percentages and dBm are independent modem readings. The upload and download readings here describe the mobile connection.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| SIM status | Stare SIM | — | Enabled | `sim_status` |
| PIN attempts remaining | Încercări PIN rămase | — | Enabled | `pin_attempts` |
| Modem access | Acces modem | — | Enabled | `modem_status` |
| Mobile operator | Operator mobil | — | Enabled | `operator` |
| Mobile network | Rețea mobilă | — | Enabled | `network_type` |
| Preferred network mode | Mod de rețea preferat | — | Enabled | `network_mode` |
| Operator selection | Selectare operator | — | Enabled | `carrier_selection` |
| Cellular signal | Semnal mobil | % | Enabled | `signal_strength` |
| LTE signal | Semnal LTE | % | Enabled | `signal_strength_lte` |
| Active LTE bands | Benzi LTE active | — | Enabled | `lte_band` |
| Primary LTE band | Bandă LTE principală | — | Enabled | `primary_cell` |
| LTE physical cell ID | ID fizic celulă LTE | — | Enabled | `lte_pci` |
| LTE channel EARFCN | Canal LTE EARFCN | — | Enabled | `lte_earfcn` |
| Band selection | Selectare bandă | — | Enabled | `band_selection` |
| Selected bands | Benzi selectate | — | Enabled | `selected_bands` |
| RSRP | RSRP | dBm | Enabled | `rsrp` |
| RSRQ | RSRQ | dB | Enabled | `rsrq` |
| RSSI | RSSI | dBm | Enabled | `rssi` |
| SNR | SNR | dB | Enabled | `snr` |
| Transmit power | Putere de emisie | dBm | Enabled | `tx_power` |
| Mobile upload | Încărcare mobilă | kbit/s | Enabled | `uplink_rate` |
| Mobile download | Descărcare mobilă | kbit/s | Enabled | `downlink_rate` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| SIM PIN protection | Protecție SIM prin PIN | Enabled | `pin_lock` |
| SIM auto-unlock | Deblocare automată SIM | Enabled | `auto_unlock` |
| Mobile data enabled | Date mobile activate | Enabled | `mobile_data` |
| Data roaming enabled | Roaming de date permis | Enabled | `data_roaming` |
| Roaming active | Roaming activ | Enabled | `roaming_status` |

## Data allowance

The gateway supplies these counters. The carrier may account for usage differently. The router's own text and push alerts are independent of Home Assistant rules.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Data usage access | Acces la consumul de date | — | Enabled | `data_status` |
| Mobile data used | Date mobile consumate | KiB | Enabled | `data_usage` |
| Mobile data allowance | Trafic mobil inclus | KiB | Enabled | `data_allowance` |
| Mobile data remaining | Date mobile rămase | KiB | Enabled | `data_remaining` |
| Mobile allowance used | Trafic mobil consumat | % | Enabled | `data_used_percent` |
| Allowance type | Tipul limitei de date | — | Enabled | `data_limit_mode` |
| Billing cycle day | Zi de facturare | — | Enabled | `billing_day` |
| Estimated data reset | Data estimată a resetării | Date | Enabled | `billing_reset_date` |
| Router warning threshold | Prag de avertizare router | % | Enabled | `data_warning_percent` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| Mobile usage available | Consum de date disponibil | Enabled | `data_usage_available` |
| Data cutoff enabled | Oprire la limita de date | Enabled | `data_limit_enabled` |
| Router data push alerts | Alerte push pentru consum | Enabled | `data_push_alert` |
| Router data SMS alerts | Alerte SMS pentru consum | Enabled | `data_sms_alert` |

## SMS and mailbox

Open Inbox or Sent for a validated folder count. A send result indicates the modem's response. It cannot establish delivery to the handset. The entities omit phone numbers and message bodies.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| SMS access | Acces SMS | — | Enabled | `sms_status` |
| Unread SMS | SMS-uri necitite | — | Enabled | `unread_messages` |
| Inbox monitoring | Monitorizare mesaje primite | — | Enabled | `inbox_status` |
| Last successful inbox check | Ultima verificare reușită a mesajelor primite | Timestamp | Enabled | `last_inbox_check` |
| Inbox messages | Mesaje primite | — | Enabled | `inbox_total` |
| Sent folder messages | Mesaje în folderul Trimise | — | Enabled | `outbox_total` |
| Last SMS result | Ultimul rezultat SMS | — | Enabled | `last_sms_result` |
| Last SMS failure reason | Motivul eșecului ultimului SMS | — | Enabled | `last_sms_reason` |
| Last SMS result time | Ora ultimului rezultat SMS | Timestamp | Enabled | `last_sms_time` |

### Binary sensors

| English | Română | Default | Key |
| --- | --- | --- | --- |
| SMS alerts ready | Alerte SMS disponibile | Enabled | `sms_ready` |

## Alert counters

These counters summarize rules for the selected gateway. A missing source needs review in **Alerts**. Active conditions do not measure messages sent.

[Discovered alerts](../custom_components/tplink_deco_sms/README.md#automatic-alert-discovery) appear as switches in the panel. They do not create an entity for every suggestion. Only enabled rules contribute to these counters. Disabled [custom drafts](../custom_components/tplink_deco_sms/README.md#entity-alerts) are counted separately under `data.alerts.summary.review_required` in diagnostics. System alerts count as active while a message is pending. For native and binary entity alert counts check `data.alerts.entity_alerts`. Suspended selections count as missing. Acknowledged occurrences do not count as active.

### Sensors

| English | Română | Unit | Default | Key |
| --- | --- | --- | --- | --- |
| Active enabled alerts | Alerte activate în curs | — | Enabled | `active_alerts` |
| Active critical alerts | Alerte critice în curs | — | Enabled | `active_critical` |
| Active info alerts | Alerte informative în curs | — | Enabled | `active_info` |
| Active unavailable alerts | Alerte de indisponibilitate în curs | — | Enabled | `active_unavailable` |
| Active warning alerts | Alerte de avertizare în curs | — | Enabled | `active_warning` |
| Enabled alerts | Alerte activate | — | Enabled | `enabled_alerts` |
| Enabled critical alerts | Alerte critice activate | — | Enabled | `enabled_critical` |
| Enabled info alerts | Alerte informative activate | — | Enabled | `enabled_info` |
| Enabled unavailable alerts | Alerte de indisponibilitate activate | — | Enabled | `enabled_unavailable` |
| Enabled warning alerts | Alerte de avertizare activate | — | Enabled | `enabled_warning` |
| Missing alert sources | Surse de alerte lipsă | — | Enabled | `missing_alerts` |

## Buttons, switches and notifications

| Platform | English | Română | Purpose |
| --- | --- | --- | --- |
| `button` | Refresh gateway | Actualizează routerul | Request a fresh poll. |
| `button` | Rearm data warnings | Reactivează avertizările de consum | Clear local 80% and 95% warning memory. This leaves usage and the router's allowance unchanged. |
| `switch` | Allow sending SMS | Permite trimiterea de SMS-uri | Allow or revoke sending for this gateway. Separate rules and automation permissions still apply. |
| `switch` | Internet access | Acces la internet | For eligible monitored wireless clients after both administrator opt-ins. Off blocks the client and on removes it from the block list. The switch reflects blocking policy. |
| `notify` | SMS alerts | Alerte SMS | Use `notify.send_message` with the configured recipient once sending and external SMS automations are allowed. |

[Home Assistant actions and events](../custom_components/tplink_deco_sms/README.md#actions-events-and-privacy) · [Back to the integration](../README.md)
