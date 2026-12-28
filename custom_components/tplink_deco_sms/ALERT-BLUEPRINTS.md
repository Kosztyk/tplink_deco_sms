# TP-Link Deco SMS alert blueprints

The two outgoing templates start in preview mode. The third template creates a local notification for incoming messages. Installing a template creates no automation and sends no SMS.

**Optional for v0.1.4.** Start in **Deco SMS → Open overview → Alerts → View discovered** to choose alerts for this Home Assistant installation. [Automatic discovery](README.md#automatic-alert-discovery) works without dashboard YAML or a Floor Plan manager. The panel also manages existing Floor Plan, network and custom rules. New suggestions are off until enabled. Upgrading does not require reinstalling any blueprint.

| What you want | Where to configure it |
| --- | --- |
| A supported sensor, device or system alert sent to the default recipient | Use **Alerts → View discovered**. Review the condition, fixed message, delay and cooldown, then enable the switch. |
| Another state or threshold on a specific entity | Use **Alerts → Add alert** for a custom rule. |
| A separate automation with its own recipient or a preview for a device state | Use **Device offline or sensor alert** below. |
| SMS for just one persistent notification ID | Use **Selected Home Assistant notification** below. Keep the broader **Home Assistant system** notification switch off. |
| A local notice about a newly received SMS | Use **Incoming message** below. |

Leave **External SMS automations** off if you only want the panel’s selected rules to send automatically. Outgoing blueprints need an explicit opt-in to that setting and operate independently of the switches. The panel’s duplicate check for Floor Plan conditions does not cover automations. Selecting the same incident in both places can send two messages.

## Install from the panel

1. As an administrator, open **Deco SMS → Open overview → Alerts**. Choose **Install** next to each template you want. Existing files are preserved. **Check existing file** means Home Assistant found a file with an error at that path.
2. Choose **Open Blueprints** or use **Settings → Automations & scenes → Blueprints**. Select a template and create an automation for your SIM gateway.
3. For an outgoing alert, enter a short fixed message and leave **Send real SMS** off. Trigger the selected condition and verify the preview in Home Assistant. Preview notifications are reused between runs.
4. For live blueprint alerts, enable **Configure → External SMS automations** and check your SIM and SMS access. Enable **Deco SMS → Open overview → Alerts → Enable sending**. Enter the recipient with country code in the automation and enable **Send real SMS**. Once enabled, the automation can send without a second confirmation and carrier charges may apply. Each outgoing template uses its own recipient, independent of the optional notification entity.

For manual installation, copy only the desired YAML files from the standalone installation ZIP into `/config/blueprints/automation/tplink_deco_sms/`. Keep any existing customizations. Refresh the blueprint list and restart Core if needed. Use either the panel or the manual method.

## Incoming message

Enable **Check inbox and emit incoming SMS events** under **Reconfigure** on the integration entry. The first successful inbox poll establishes a baseline. A subsequent new message creates a persistent notification with ID `deco_sms_incoming`. The template does not need the sender or SMS body. Leave event content disabled for privacy. This template never sends an SMS. The discovered notification rule skips this ID.

## Device offline or sensor alert

Choose one watched entity, its alert state and the time it must stay there. For an offline satellite choose its **Deco online** binary sensor, choose **Offline connectivity sensor** and leave the default of 15 seconds. For a network client, select its device tracker and **Away or disconnected tracker**. For a device that reports `unavailable`, use the unavailable option. For a leak sensor, choose **Active binary sensor** and 0 seconds. For a critical alarm, select the triggered alarm panel option and set the delay to 0. This separate automation uses its own explicit delay and has no severity field. In the Alerts tab, critical suggestions start at 0 seconds and availability suggestions at 15 seconds.

An example preview can use a test input boolean, the active state and a delay of zero. Turn the helper on and then off. Use the actual trigger for testing. The automation editor's Run actions command can skip conditions and send a real SMS if live sending is enabled. No existing devices need to be disconnected.

State timers reset on a Home Assistant restart or automation reload. A device that is already down when Home Assistant starts may not produce a new transition. Tracking presence can also reflect power-saving devices or Wi-Fi roaming.

## Selected Home Assistant notification

Enter one stable persistent notification ID, from the action that creates it. A popup, phone notification, or notification title alone is insufficient. New notifications with the chosen ID trigger the automation. An update of an existing notification or a dismissal is ignored. For a recurring alert, the underlying sensor is usually the better trigger.

An ordinary test notification ID can trigger the separate **New Home Assistant persistent notification** rule even when the blueprint is in preview mode. The discovered rule ignores IDs beginning with `deco_sms_`, `deco_bulk_` or `tplink_deco_sms`. The following example uses an ignored ID.

To preview, set the ID to `deco_sms_preview_test`, then use the Home Assistant Actions tool to run `persistent_notification.create` with that notification ID and any test message. The blueprint uses your chosen SMS text and does not forward the original alert body. Dismiss the test notification before repeating. The IDs `deco_sms_alert_preview` and `deco_sms_alert_problem` are reserved.

## Delivery and limits

- Home Assistant must be running, able to reach the powered main Deco locally, and the SIM must have cellular service and SMS permission. Losing the main Deco or Home Assistant itself requires a separate monitoring route.
- The integration accepts one recipient and one SMS segment. Keep messages under 160 GSM units or 70 UTF-16 units. Some characters consume two units. Use concise text without secrets.
- The integration limits submissions per gateway to one per 10 seconds across automations. Several simultaneous alerts can therefore be rejected. These blueprints use single-run mode per automation and do not queue or automatically retry.
- A sent result is the modem's report. Delivery to the phone remains unconfirmed. When the result is missing, failed, unknown or still sending, look for a local warning and check the Sent mailbox before retrying. Check automation logs for configuration errors or a missing integration.
- The two outgoing automations store the recipient and fixed message in Home Assistant configuration. Use appropriate access controls. Keep the original in-app alert for important conditions.
- Tested in an isolated Home Assistant Core 2026.12.3 instance with a simulated SMS action. No carrier or physical router was involved.

[Home Assistant blueprint guide](https://www.home-assistant.io/docs/automation/using_blueprints/) · [State changes](https://www.home-assistant.io/triggers/state/) · [Persistent notifications](https://www.home-assistant.io/triggers/persistent_notification/)
