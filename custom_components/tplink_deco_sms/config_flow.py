"""Local Deco setup. A gateway key must be verified before sending credentials."""

from __future__ import annotations

import logging
from functools import partial

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_HOST, CONF_PASSWORD, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import api, mesh, web
from .const import (
    CONF_INTERVAL,
    CONF_KEY,
    DEFAULT_ADDRESS,
    DEFAULT_INTERVAL,
    DEFAULT_PORT,
    DOMAIN,
    NAME,
    SUPPORTED_PORTS,
)
from .coordinator import remember_snapshot, run_local

_LOGGER = logging.getLogger(__name__)
_PORT = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[str(p) for p in SUPPORTED_PORTS],
        mode=selector.SelectSelectorMode.DROPDOWN,
    )
)
_PASSWORD = vol.Secret(CONF_PASSWORD) if hasattr(vol, "Secret") else CONF_PASSWORD
_INTERVAL = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=60,
        max=3600,
        step=1,
        mode=selector.NumberSelectorMode.BOX,
        unit_of_measurement="s",
    )
)


class DecoSmsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Confirm the gateway key and test an owner login from HA's LAN."""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return DecoOptionsFlow()

    VERSION = 1
    _entry = None
    _host = ""
    _port = DEFAULT_PORT
    _pin = ""
    _interval = DEFAULT_INTERVAL

    async def async_step_user(self, user_input=None):
        return await self._address("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        self._entry = self._get_reconfigure_entry()
        return await self._address("reconfigure", user_input)

    async def async_step_reauth(self, entry_data):
        self._entry = self._get_reauth_entry()
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._address("reauth_confirm", user_input)

    async def _address(self, step, user_input):
        old = self._entry.data if self._entry else {}
        errors = {}
        if user_input is not None:
            try:
                self._host = api.validate_host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                self._async_abort_entries_match({CONF_HOST: self._host})
                self._interval = int(user_input[CONF_INTERVAL])
                self._port = int(
                    user_input.get(CONF_PORT, old.get(CONF_PORT, DEFAULT_PORT))
                )
                self._pin = ""
                try:
                    self._pin = await run_local(
                        self.hass, self._host, api.fingerprint, self._host, self._port
                    )
                except api.CannotConnect as err:
                    errors["base"] = err.reason
                    _LOGGER.warning(
                        "Deco key check failed (%s, TCP %s)", err.reason, self._port
                    )
                else:
                    return await self.async_step_credentials()
        defaults = user_input or old
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_HOST, default=defaults.get(CONF_HOST, DEFAULT_ADDRESS)
                    ): str,
                    vol.Required(
                        CONF_PORT, default=str(defaults.get(CONF_PORT, DEFAULT_PORT))
                    ): _PORT,
                    vol.Required(
                        CONF_INTERVAL,
                        default=defaults.get(CONF_INTERVAL, DEFAULT_INTERVAL),
                    ): _INTERVAL,
                }
            ),
            errors=errors,
        )

    async def async_step_credentials(self, user_input=None):
        errors = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            if user_input.get("confirm_key") is not True:
                errors["confirm_key"] = "verify_key"
            elif user_input.get("event_content") and not user_input.get("poll_inbox"):
                errors["event_content"] = "enable_inbox"
            elif "@" not in email or not password:
                errors["base"] = "invalid_auth"
            else:
                self._async_abort_entries_match({CONF_HOST: self._host})
                try:
                    data = await run_local(
                        self.hass,
                        self._host,
                        partial(
                            api.fetch,
                            port=self._port,
                            monitor=partial(
                                mesh.read,
                                paused=bool(
                                    self._entry
                                    and self._entry.options.get("pause_mesh")
                                ),
                            ),
                        ),
                        self._host,
                        email,
                        password,
                        self._pin,
                        bool(user_input["poll_inbox"]),
                    )
                except api.CannotConnect as err:
                    errors["base"] = err.reason
                    _LOGGER.warning(
                        "Deco session failed (%s, TCP %s)", err.reason, self._port
                    )
                except api.InvalidAuth:
                    errors["base"] = "invalid_auth"
                except api.HostKeyChanged:
                    return self.async_abort(reason="key_changed")
                except api.ProtocolError:
                    errors["base"] = "invalid_reply"
                else:
                    self._async_abort_entries_match({CONF_HOST: self._host})
                    config = {
                        CONF_HOST: self._host,
                        CONF_PORT: self._port,
                        CONF_EMAIL: email,
                        CONF_PASSWORD: password,
                        CONF_KEY: self._pin,
                        CONF_INTERVAL: self._interval,
                        "poll_inbox": user_input["poll_inbox"],
                        "event_content": user_input["event_content"],
                        "send_enabled": user_input["send_enabled"],
                    }
                    remember_snapshot(self.hass, config, data)
                    title = f"{NAME} ({self._host})"
                    if self._entry:
                        return self.async_update_reload_and_abort(
                            self._entry, title=title, data=config
                        )
                    return self.async_create_entry(title=title, data=config)
        previous = self._entry.data if self._entry else {}
        old = self._entry.data.get(CONF_KEY) if self._entry else None
        if old and old != self._pin and not errors:
            errors["base"] = "key_changed"
        return self.async_show_form(
            step_id="credentials",
            description_placeholders={
                "host": self._host,
                "port": str(self._port),
                "fingerprint": self._pin,
            },
            data_schema=vol.Schema(
                {
                    vol.Required("confirm_key", default=False): bool,
                    vol.Required(CONF_EMAIL): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.EMAIL
                        )
                    ),
                    vol.Required(_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                    vol.Required(
                        "poll_inbox", default=previous.get("poll_inbox", False)
                    ): bool,
                    vol.Required(
                        "event_content", default=previous.get("event_content", False)
                    ): bool,
                    vol.Required(
                        "send_enabled", default=previous.get("send_enabled", False)
                    ): bool,
                }
            ),
            errors=errors,
            last_step=True,
        )


class DecoOptionsFlow(config_entries.OptionsFlow):
    """Edit optional features without changing the saved sign-in or inbox baseline."""

    async def async_step_init(self, user_input=None):
        options = self.config_entry.options
        config = self.config_entry.data
        current = web.mode(config, options)
        sat_default = "keep" if options.get("satellite_id") else "off"
        errors = {}
        if user_input is not None:
            number = (user_input.get("recipient") or "").strip()
            if number:
                try:
                    api.validate_sms(number, "OK")
                except ValueError:
                    errors["recipient"] = "invalid_number"
            seconds = user_input.get("inbox_seconds", 0)
            if seconds != 0 and not (60 <= seconds <= 3600 and int(seconds) == seconds):
                errors["inbox_seconds"] = "invalid_inbox_interval"
            self._satellite_action = user_input.get("satellite_mode", sat_default)
            if self._satellite_action == "setup" and (
                user_input.get("pause_mesh") or not self._choices()
            ):
                errors["satellite_mode"] = "satellite_unavailable"
            if not errors:
                selected = user_input.get("web_mode", current)
                self._pending = {
                    "offline_delay": int(user_input.get("offline_delay", 180)),
                    "pause_mesh": user_input.get("pause_mesh") is True,
                    "access_switches": user_input.get("access_switches") is True
                    and user_input.get("router_controls") is True,
                    "recipient": number,
                    "inbox_seconds": int(seconds),
                    "external_automations": user_input.get("external_automations")
                    is True,
                    "router_controls": user_input.get("router_controls") is True,
                }
                if self._satellite_action == "off" and options.get("satellite_id"):
                    self._pending.update(
                        satellite_id="", satellite_pin="", satellite_binding=""
                    )
                if selected == "off" or selected == current:
                    if selected == "off" and options.get("web_mode") in (
                        "https",
                        "http",
                    ):
                        self._pending.update(web_mode="off", web_pin="", web_gateway="")
                    return await self._next_step()
                host = config[CONF_HOST]
                pin = ""
                if selected == "https":
                    try:
                        pin = await run_local(self.hass, host, web.probe, host)
                    except (OSError, ValueError, web.CertificateChanged):
                        errors["web_mode"] = "web_unreachable"
                if not errors:
                    self._pending.update(
                        web_mode=selected, web_pin=pin, web_gateway=web.gateway(config)
                    )
                    return await self.async_step_web_confirm()
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Optional(
                            "recipient",
                            description={
                                "suggested_value": options.get("recipient", "")
                            },
                        ): selector.TextSelector(
                            selector.TextSelectorConfig(
                                type=selector.TextSelectorType.TEL
                            )
                        ),
                        vol.Optional(
                            "inbox_seconds", default=options.get("inbox_seconds", 0)
                        ): selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=0,
                                max=3600,
                                step=1,
                                mode=selector.NumberSelectorMode.BOX,
                                unit_of_measurement="s",
                            )
                        ),
                        vol.Optional(
                            "external_automations",
                            default=options.get("external_automations") is True,
                        ): bool,
                        vol.Optional(
                            "offline_delay", default=options.get("offline_delay", 180)
                        ): selector.NumberSelector(
                            selector.NumberSelectorConfig(
                                min=0,
                                max=86400,
                                step=1,
                                mode=selector.NumberSelectorMode.BOX,
                                unit_of_measurement="s",
                            )
                        ),
                        vol.Optional(
                            "web_mode", default=current
                        ): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=["off", "https", "http"],
                                translation_key="web_mode",
                                mode=selector.SelectSelectorMode.DROPDOWN,
                            )
                        ),
                        vol.Optional(
                            "satellite_mode", default=sat_default
                        ): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=["keep", "off", "setup"]
                                if sat_default == "keep"
                                else ["off", "setup"],
                                translation_key="satellite_mode",
                                mode=selector.SelectSelectorMode.DROPDOWN,
                            )
                        ),
                        vol.Optional(
                            "pause_mesh", default=options.get("pause_mesh", False)
                        ): bool,
                        vol.Optional(
                            "access_switches",
                            default=options.get("access_switches", False),
                        ): bool,
                        vol.Required(
                            "router_controls",
                            default=options.get("router_controls") is True,
                        ): bool,
                    }
                ),
                user_input or {},
            ),
            errors=errors,
        )

    @callback
    def _finish(self):
        return self.async_create_entry(
            title="", data={**self.config_entry.options, **self._pending}
        )

    async def async_step_web_confirm(self, user_input=None):
        config = self.config_entry.data
        if self._pending["web_gateway"] != web.gateway(config):
            return self.async_abort(reason="web_changed")
        if user_input and user_input.get("confirm_web") is True:
            return await self._next_step()
        return self.async_show_form(
            step_id="web_confirm",
            data_schema=vol.Schema({vol.Required("confirm_web", default=False): bool}),
            description_placeholders={
                "host": config[CONF_HOST],
                "protocol": self._pending["web_mode"].upper(),
                "fingerprint": self._pending["web_pin"] or "—",
            },
            errors={"confirm_web": "confirm_required"}
            if user_input is not None
            else {},
        )

    def _choices(self):
        co = getattr(self.config_entry, "runtime_data", None)
        return co.satellite_choices() if co else {}

    async def _next_step(self):
        if self._satellite_action == "setup":
            return await self.async_step_satellite()
        return self._finish()

    async def async_step_satellite(self, user_input=None):
        """Show only online satellites discovered over the trusted gateway."""
        choices = self._choices()
        if not choices:
            return self.async_abort(reason="satellite_changed")
        errors = {}
        if user_input is not None:
            ident = user_input.get("satellite")
            if ident not in choices:
                return self.async_abort(reason="satellite_changed")
            host = choices[ident][1]
            config = self.config_entry.data
            if host == config[CONF_HOST]:
                return self.async_abort(reason="satellite_changed")
            try:
                pin = await run_local(self.hass, host, web.probe, host)
            except (OSError, ValueError, web.CertificateChanged):
                errors["satellite"] = "satellite_https"
            else:
                self._pending.update(
                    satellite_id=ident,
                    satellite_pin=pin,
                    satellite_binding=web.satellite_binding(config, ident, host),
                )
                return await self.async_step_satellite_confirm()
        return self.async_show_form(
            step_id="satellite",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("satellite"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                {"value": key, "label": f"{label} ({address})"}
                                for key, (label, address) in choices.items()
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    async def async_step_satellite_confirm(self, user_input=None):
        """Never forward the owner password based on discovery alone."""
        ident = self._pending["satellite_id"]
        current = self._choices().get(ident)
        config = self.config_entry.data
        if not current or self._pending["satellite_binding"] != web.satellite_binding(
            config, ident, current[1]
        ):
            return self.async_abort(reason="satellite_changed")
        if user_input and user_input.get("confirm_satellite") is True:
            return self._finish()
        return self.async_show_form(
            step_id="satellite_confirm",
            data_schema=vol.Schema(
                {vol.Required("confirm_satellite", default=False): bool}
            ),
            description_placeholders={
                "host": current[1],
                "fingerprint": self._pending["satellite_pin"],
            },
            errors={"confirm_satellite": "confirm_required"}
            if user_input is not None
            else {},
            last_step=True,
        )
