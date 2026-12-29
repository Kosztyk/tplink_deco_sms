# Source and interoperability review

## Changes in 0.1.8

The release incorporates the local 0.1.7 entity alert and panel updates below. A sensor description update now leaves an existing SMS approval intact. Regression tests use simulated sensors and a simulated modem. The packaging script derives ZIP timestamps from file contents to prevent stale panel registrations. No additional services, credentials or runtime dependencies are introduced.

## Changes in 0.1.7

Entity alert support uses the public Home Assistant state machine, events and entity registry. The integration does not inspect another integration’s data, rebuild its rule keys or call provider-specific services. The migration reads previously approved settings from the local Deco SMS store. No new dependencies, credentials, device lists or router assets were added.

## Changes in 0.1.5

Removed the integration with Floorplan Alert Manager. Migration reads only snapshots from the Deco SMS store, discards foreign identifiers and trigger values, and uses the public Home Assistant issue registry for the review warning. No new dependencies, third-party assets or credentials were added.

## Changes in 0.1.4

This update changes the existing local web traffic reader, diagnostics and panel. The regression fixtures use synthetic client data and simulated socket delays. No new dependencies, endpoints, credentials, certificates or assets are included.

## Changes in 0.1.3

The changes build on 0.1.2. The discovery editor and diagnostics use local Home Assistant data. Per-gateway references use the Python standard library. The release adds no external services, dependencies, assets, router calls or credentials. The new tests use simulated devices and a temporary Home Assistant configuration.

## Changes in 0.1.2

This update builds on the 0.1.1 source. Discovery uses Home Assistant state and registry data. The optional administrator view reads unit addresses already returned by local mesh polling. The unit cards use original inline SVG illustrations. They load no external assets and contain no vendor product photos. There are no new transport dependencies, credentials or certificates. Browser and upgrade fixtures use synthetic data.

## Changes in 0.1.1

This update starts from [v0.1.0](https://github.com/Kosztyk/tplink_deco_sms/tree/v0.1.0). The new local discovery and system event modules use Home Assistant's entity registry, state machine, repair registry and persistent notification callbacks. Test entities and event data are synthetic. The update adds no router protocol code, third-party packages, device credentials or dashboard exports. The original review below applies to the unchanged transport.

## Review of 0.1.0

**Finding.** The review identified one bundled third-party implementation, the MIT-licensed pydeco transport. The integration uses two separately installed Python packages. No additional uncredited implementation or embedded TP-Link credential was identified in the material reviewed. The Android app informed parts of the protocol mapping. The historical record has limits, described below.

## Origin of the release

The starting point was the v0.1.0b16 install archive, SHA-256 `a951bc6bf2b58a0e06766b33c1b713747f1e63e7244fc314253dd3847bf8548b`. The b14, b15 and b16 installation archives all credit pydeco and record use of TP-Link Deco for Android 3.8.145 (build 994). The five Python modules below were byte-identical across those three beta archives.

| Module | What came from the reference material |
| --- | --- |
| [\_transport.py](../custom_components/tplink_deco_sms/_transport.py) | The pydeco transport supplies the basis for the local framing and session code. The integration adds host verification, operation limits, response bounds and timeouts. App-related comments identify compatibility conventions for login, mailbox and priority fields. |
| [api.py](../custom_components/tplink_deco_sms/api.py) | SMS mailbox selection, text encoding, status polling, data units and WAN status fields. |
| [cellular.py](../custom_components/tplink_deco_sms/cellular.py) | Modem error codes, radio measurements, connection modes and failover indicators. |
| [native.py](../custom_components/tplink_deco_sms/native.py) | Mesh and client response fields, traffic units and resource readings. |
| [router.py](../custom_components/tplink_deco_sms/router.py) | Configuration queries, support checks and firmware version fields. |

The earlier development record describes inspecting the Android app to identify the interface details needed for interoperability. Several source comments refer to app model names. The [pydeco README](https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/README.md) describes its own reverse-engineering history. TP-Link's [SMS guide](https://www.tp-link.com/ro/support/faq/3081/) documents the user-facing feature. The guide and the public references below do not establish an independent public source for every SMS field.

## Material checked

The review covered both b16 ZIPs, the integration source prepared for 0.1.0, the dependency metadata and installed Python modules. It found no TP-Link application archive, decompiled source file, firmware image, vendor artwork, fixed certificate, private key, account password or live session token. The optional web reader uses the literal username `admin` with the owner's configured password. The SSH username derives from the owner's TP-Link ID. Device fingerprints come from the devices during setup. Home Assistant configuration and backups need separate protection.

The bundled [pydeco notice](../custom_components/tplink_deco_sms/LICENSE.pydeco) matched the pinned upstream license after whitespace normalization. See [Third-party notices](../THIRD_PARTY_NOTICES.md) for the licensing boundary.

### Public source comparison

The review compared the 27 integration Python modules with the 15 selected files below. Each repository name links to the MIT license at the sampled revision. Revisions identify comparison samples. The transport header additionally records its exact upstream source revision.

| Repository license | Reason for comparison | Files sampled |
| --- | --- | --- |
| [mthsg/pydeco](https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/LICENSE) | Adapted SSH/TMP transport and operation reference | [transport.py](https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/src/pydeco/transport.py), [opcodes.py](https://github.com/mthsg/pydeco/blob/1e187b68befbc0dfc8f30b19fa5e229cc91388f9/src/pydeco/opcodes.py) |
| [averagenative/deco-local](https://github.com/averagenative/deco-local/blob/90e153a23889f7ae746d3365f1d98e4342523fb2/LICENSE) | Local API message formats | [deco_api.py](https://github.com/averagenative/deco-local/blob/90e153a23889f7ae746d3365f1d98e4342523fb2/deco_api.py) |
| [Zoogara/deco-network-optimize](https://github.com/Zoogara/deco-network-optimize/blob/af0323970837330144b4a0ecb3e45987987ec221/LICENSE) | TMP protocol descriptions | [PROTOCOL.md](https://github.com/Zoogara/deco-network-optimize/blob/af0323970837330144b4a0ecb3e45987987ec221/PROTOCOL.md) |
| [amosyuen/ha-tplink-deco](https://github.com/amosyuen/ha-tplink-deco/blob/7ec26eefa3f3e13de7a2e0e53a4e632cc5da4143/LICENSE) | Mesh telemetry | [sensor.py](https://github.com/amosyuen/ha-tplink-deco/blob/7ec26eefa3f3e13de7a2e0e53a4e632cc5da4143/custom_components/tplink_deco/sensor.py) |
| [dkwolf1/ha-deco](https://github.com/dkwolf1/ha-deco/blob/1cd62f53b01828e6e5544ed5a989a85c668d1c74/LICENSE) | Satellite polling and performance | [coordinator.py](https://github.com/dkwolf1/ha-deco/blob/1cd62f53b01828e6e5544ed5a989a85c668d1c74/custom_components/tplink_deco/coordinator.py), [sensor.py](https://github.com/dkwolf1/ha-deco/blob/1cd62f53b01828e6e5544ed5a989a85c668d1c74/custom_components/tplink_deco/sensor.py) |
| [AlexandrErohin/home-assistant-tplink-router](https://github.com/AlexandrErohin/home-assistant-tplink-router/blob/4f81c39e2117af163682f85ea615c6d4b2dcf13a/LICENSE) | Router and LTE telemetry | [sensor.py](https://github.com/AlexandrErohin/home-assistant-tplink-router/blob/4f81c39e2117af163682f85ea615c6d4b2dcf13a/custom_components/tplink_router/sensor.py) |
| [roquerodrigo/ha-tplink-deco](https://github.com/roquerodrigo/ha-tplink-deco/blob/b2696dc13418234aefcdbf66a6d7efbea2f0673a/LICENSE) | Per-client traffic and interfaces | [deco_clients.py](https://github.com/roquerodrigo/ha-tplink-deco/blob/b2696dc13418234aefcdbf66a6d7efbea2f0673a/custom_components/tplink_deco/sensor/deco_clients.py), [__init__.py](https://github.com/roquerodrigo/ha-tplink-deco/blob/b2696dc13418234aefcdbf66a6d7efbea2f0673a/custom_components/tplink_deco/sensor/__init__.py), [client_download.py](https://github.com/roquerodrigo/ha-tplink-deco/blob/b2696dc13418234aefcdbf66a6d7efbea2f0673a/custom_components/tplink_deco/sensor/client_download.py), [client_interface.py](https://github.com/roquerodrigo/ha-tplink-deco/blob/b2696dc13418234aefcdbf66a6d7efbea2f0673a/custom_components/tplink_deco/sensor/client_interface.py) |
| [eduardo-moreira/ha-deco-manager](https://github.com/eduardo-moreira/ha-deco-manager/blob/32c569c16e93c96f2336b0de4aeda99b779960f5/LICENSE) | Client access switches | [switch.py](https://github.com/eduardo-moreira/ha-deco-manager/blob/32c569c16e93c96f2336b0de4aeda99b779960f5/custom_components/deco_manager/switch.py) |
| [burrellka/ha-tplink-deco-kb](https://github.com/burrellka/ha-tplink-deco-kb/blob/2bca5e904d23c741bb875c814f24bf1110d11ccf/LICENSE) | Connection events | [device_tracker.py](https://github.com/burrellka/ha-tplink-deco-kb/blob/2bca5e904d23c741bb875c814f24bf1110d11ccf/custom_components/tplink_deco/device_tracker.py), [__init__.py](https://github.com/burrellka/ha-tplink-deco-kb/blob/2bca5e904d23c741bb875c814f24bf1110d11ccf/custom_components/tplink_deco/__init__.py) |

The comparison trimmed each line, collapsed whitespace and skipped empty lines. It checked matching runs of four lines and single lines of at least 50 characters. Matches included the credited transport and ordinary Python and Home Assistant imports and entity assignments. The same check against 53 installed `tplink_deco_api` and 44 `paramiko` Python files found no matching runs or long lines. These checks can miss translations, rewritten code and material outside the sample.

## Limits of this review

The review did not repeat the prior app inspection or perform a source comparison against an APK. It cannot certify clean-room development, rule out all historical copying, establish vendor authorization or reconstruct which regional terms applied. It also cannot establish whether each item was otherwise readily available when the mapping was made.

TP-Link publishes restrictions on reverse engineering in its [US app terms](https://www.tp-link.com/us/about-us/privacy/?app=deco) and [Nordic terms](https://www.tp-link.com/nordic/about-us/privacy/). [EU Directive 2009/24/EC](https://eur-lex.europa.eu/eli/dir/2009/24/oj/eng), Articles 1, 5, 6 and 8, distinguishes protected program expression from underlying ideas and sets specific conditions for observation and decompilation for interoperability. The applicability of those provisions depends on the facts and local law. This technical review provides no legal clearance.

For future changes, record the source and license of contributions, use documented interfaces or observations from authorized devices where possible, and keep proprietary extracts, credentials and real message data out of code, tests and issues.
