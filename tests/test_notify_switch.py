"""Permission and notification tests using HA Core with no network calls."""

import json
import unittest
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.components.notify import NotifyEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import Context
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers.service import async_handle_entity_calls

from custom_components.tplink_deco_sms import diagnostics, notify, switch


class TestNotifications(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.entry = SimpleNamespace(
            entry_id="test_entry",
            title="Test Deco",
            domain="tplink_deco_sms",
            data=MappingProxyType(
                {"send_enabled": False, "poll_inbox": True, "port": 22}
            ),
            options=MappingProxyType(
                {"recipient": "+12025550129", "external_automations": True}
            ),
        )
        self.coordinator = self.entry.runtime_data = SimpleNamespace(
            async_add_listener=Mock(),
            config_entry=self.entry,
            client_retry_at=None,
            client_rechecks=0,
            wan_supplement={},
            monitor=SimpleNamespace(
                last_counts=None,
                resource_rejections={},
                telemetry=SimpleNamespace(counts=dict),
            ),
            last_send=None,
            async_update_listeners=Mock(),
            closing=False,
            last_update_success=True,
            data={"components": {"sms": {"version": 1, "lock": 0}}},
        )

        def update_entry(entry, *, data):
            self.assertIs(entry, self.entry)
            entry.data = MappingProxyType(data)
            return True

        self.hass = SimpleNamespace(
            data={},
            bus=SimpleNamespace(async_fire=Mock()),
            auth=SimpleNamespace(
                async_get_user=AsyncMock(
                    return_value=SimpleNamespace(is_admin=True, is_active=True)
                )
            ),
            config_entries=SimpleNamespace(
                async_update_entry=Mock(side_effect=update_entry)
            ),
        )
        self.coordinator.hass = self.hass
        self.entry.async_on_unload = Mock()
        entities = []
        await switch.async_setup_entry(self.hass, self.entry, entities.extend)
        await notify.async_setup_entry(self.hass, self.entry, entities.extend)
        self.permission, self.sms = entities
        for entity in entities:
            entity.hass = self.hass
            entity.async_set_context(Context(user_id="admin"))
        self.sms.async_write_ha_state = Mock()
        self.real_submit = notify.services.submit
        self.submit = self.enterContext(
            patch.object(notify.services, "submit", new_callable=AsyncMock)
        )

    async def test_setup_retains_existing_choices_and_private_recipient(self):
        self.assertIsInstance(self.permission, SwitchEntity)
        self.assertIsInstance(self.sms, NotifyEntity)
        self.assertEqual(self.permission.entity_category, EntityCategory.CONFIG)
        self.assertEqual(self.permission.unique_id, "test_entry_send_enabled")
        self.assertEqual(self.sms.unique_id, "test_entry_sms")
        self.assertFalse(self.permission.is_on)
        self.assertFalse(self.sms.available)
        self.assertIsNone(self.sms.extra_state_attributes)
        self.assertNotIn(self.entry.options["recipient"], repr(self.sms.device_info))
        self.hass.config_entries.async_update_entry.assert_not_called()
        self.submit.assert_not_awaited()

    async def test_only_authenticated_active_admin_can_change_permission(self):
        for context, user in (
            (None, None),
            (Context(), None),
            (Context(parent_id="automation"), None),
            (Context(user_id="removed"), None),
            (
                Context(user_id="non-admin"),
                SimpleNamespace(is_admin=False, is_active=True),
            ),
            (
                Context(user_id="inactive"),
                SimpleNamespace(is_admin=True, is_active=False),
            ),
        ):
            self.hass.auth.async_get_user.return_value = user
            self.permission.async_set_context(context)
            with self.assertRaises(Unauthorized):
                await self.permission.async_turn_on()
            with self.assertRaises(Unauthorized):
                await self.permission.async_turn_off()
        self.hass.config_entries.async_update_entry.assert_not_called()

    async def test_updates_take_effect_immediately_and_can_be_revoked_offline(self):
        await self.permission.async_turn_on()
        self.assertTrue(self.sms.available)
        self.assertEqual(self.permission.state, "on")
        self.assertEqual(
            dict(self.entry.data),
            {"send_enabled": True, "poll_inbox": True, "port": 22},
        )
        await self.permission.async_turn_on()
        self.hass.config_entries.async_update_entry.assert_called_once()
        self.coordinator.async_update_listeners.assert_called_once()
        self.coordinator.last_update_success = False
        self.assertFalse(self.sms.available)
        self.assertTrue(self.permission.available)
        await self.permission.async_toggle()
        self.assertEqual(self.permission.state, "off")
        self.assertEqual(self.coordinator.async_update_listeners.call_count, 2)
        self.submit.assert_not_awaited()

    async def test_readiness_checks_and_unload(self):
        with self.assertRaises(ServiceValidationError):
            await self.sms.async_send_message("Disabled")
        await self.permission.async_turn_on()
        for features in (
            {},
            {"sms": {"version": 2, "lock": 0}},
            {"sms": {"version": 1, "lock": 1}},
        ):
            self.coordinator.data["components"] = features
            self.assertFalse(self.sms.available)
        self.coordinator.data["components"] = {
            "sms": {"version": None, "lock": 0, "id_only": True}
        }
        self.assertTrue(self.sms.available)
        self.coordinator.data["sim_status"] = "no_sim"
        self.assertFalse(self.sms.available)
        self.coordinator.data["sim_status"] = "ready"
        self.assertTrue(self.sms.available)
        self.entry.options = {}
        self.assertFalse(self.sms.available)
        with self.assertRaises(ServiceValidationError):
            await self.sms.async_send_message("Missing number")
        self.coordinator.closing = True
        self.assertFalse(self.permission.available)
        with self.assertRaises(ServiceValidationError):
            await self.permission.async_turn_off()
        self.submit.assert_not_awaited()

    async def test_one_call_per_notification_without_recipient_override(self):
        await self.permission.async_turn_on()
        await self.sms._async_send_message(message="Test body", title="Ignored")
        self.assertIsNotNone(self.sms.state)
        self.submit.assert_awaited_once_with(
            self.entry, "Test body", to=None, source="notify", name=None
        )
        with self.assertRaises(TypeError):
            await self.sms.async_send_message("Test body", to="+12025550130")
        self.assertEqual(self.submit.await_count, 1)

    async def test_automation_can_send_and_non_admin_cannot(self):
        await self.permission.async_turn_on()
        self.hass.auth.async_get_user.return_value = SimpleNamespace(
            is_admin=False, is_active=True
        )
        self.sms.async_set_context(Context(user_id="other"))
        with self.assertRaises(Unauthorized):
            await self.sms.async_send_message("Not permitted")
        self.sms.async_set_context(Context(parent_id="automation"))
        await self.sms._async_send_message(message="Node offline")
        self.submit.assert_awaited_once_with(
            self.entry, "Node offline", to=None, source="notify", name=None
        )

    async def test_core_dispatch_replaces_previous_admin_context(self):
        self.permission.entity_id = "switch.test_sms"
        self.sms.entity_id = "notify.test_sms"
        await async_handle_entity_calls(
            "async_turn_on", [(self.permission, {})], context=Context(user_id="admin")
        )
        with self.assertRaises(Unauthorized):
            await async_handle_entity_calls(
                "async_turn_off", [(self.permission, {})], context=Context()
            )
        await async_handle_entity_calls(
            "_async_send_message", [(self.sms, {"message": "Test"})], context=Context()
        )
        self.assertTrue(self.permission.is_on)
        self.submit.assert_awaited_once_with(
            self.entry, "Test", to=None, source="notify", name=None
        )

    async def test_diagnostics_exclude_recipient_credentials_and_message(self):
        sensitive = {
            "host": "192.168.10.1",
            "host_key_sha256": "test-key-hash",
            "email": "private@example.test",
            "password": "test-password",
        }
        self.entry.data = {**self.entry.data, **sensitive}
        self.coordinator.data.update(
            unread_messages=12,
            inbox={"content": "private-code", "from": "+12025550130"},
        )
        result = await diagnostics.async_get_config_entry_diagnostics(
            self.hass, self.entry
        )
        self.assertTrue(result["recipient_configured"])
        self.assertFalse(result["send_enabled"])
        for value in [
            *sensitive.values(),
            self.entry.options["recipient"],
            "private-code",
            "+12025550130",
        ]:
            self.assertNotIn(value, json.dumps(result))
        self.assertNotIn(
            self.entry.options["recipient"],
            json.dumps(notify.services._gateway(self.entry)),
        )

    async def test_real_submit_uses_fixed_number_and_shared_rate_limit(self):
        await self.permission.async_turn_on()
        modem = Mock(return_value={"status": "sent", "id": 123})

        async def execute(fn, *args, guard):
            guard()
            return modem(*args)

        self.coordinator.execute = execute
        with patch.object(notify.services, "submit", self.real_submit):
            await self.sms._async_send_message(message="Alert")
            with self.assertRaises(ServiceValidationError):
                await notify.services.submit(self.entry, "Second", to="+12025550130")
        modem.assert_called_once_with(self.entry.options["recipient"], "Alert")
        self.hass.bus.async_fire.assert_called_once_with(
            "tplink_deco_sms_send_result",
            {"entry_id": self.entry.entry_id, "status": "sent", "id": 123},
        )

    async def test_queued_send_aborts_if_recipient_changes(self):
        await self.permission.async_turn_on()

        async def execute(fn, *args, guard):
            self.entry.options = {
                "recipient": "+12025550130",
                "external_automations": True,
            }
            guard()
            self.fail("A changed recipient must not be used by a queued action")

        self.coordinator.execute = execute
        with (
            patch.object(notify.services, "submit", self.real_submit),
            self.assertRaises(ServiceValidationError),
        ):
            await self.sms._async_send_message(message="Alert")
        self.assertIsNone(self.sms.state)
        self.assertIsNone(self.coordinator.last_send)
        self.hass.bus.async_fire.assert_not_called()

    async def test_failure_does_not_record_success_or_retry(self):
        await self.permission.async_turn_on()
        self.submit.side_effect = HomeAssistantError("Check Sent before retrying.")
        with self.assertRaises(HomeAssistantError):
            await self.sms._async_send_message(message="No retries")
        self.assertIsNone(self.sms.state)
        self.assertEqual(self.submit.await_count, 1)


if __name__ == "__main__":
    unittest.main()
