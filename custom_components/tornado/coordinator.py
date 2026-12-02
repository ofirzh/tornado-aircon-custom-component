"""
AUX Cloud coordinator for the Tornado integration.

Push-first design adapted from maeek/ha-aux-cloud (MIT License):
- the cloud relay websocket is the normal state source;
- a slow HTTP inventory scan reconciles topology and drift;
- HTTP polling speeds up only while the websocket is down;
- commands are serialized per device, applied optimistically, and rolled back
  on failure.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import update_coordinator
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .aux_cloud.api import (
    AuxApiError,
    AuxAuthError,
    AuxCloudClient,
    AuxCredentials,
    AuxNetworkError,
    AuxRateLimitError,
    AuxServerError,
    AuxSessionExpired,
)
from .aux_cloud.devices import get_device_profile, normalize_device_params
from .aux_cloud.state import AccountState, CoordinatorData, InventoryDelta
from .const import CONF_EMAIL, CONF_PASSWORD, DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .aux_cloud.api.models import DeviceUpdate

_LOGGER = logging.getLogger(__name__)

# Newer Home Assistant versions distinguish an unreachable service from other failures.
_UpdateFailedUnreachable = getattr(
    update_coordinator, "UpdateFailedUnreachable", UpdateFailed
)

# The relay pushes state changes, so the authoritative scan only needs to pick up
# devices added/removed in the app and correct any drift.
TOPOLOGY_SCAN_INTERVAL = timedelta(minutes=30)
# While the relay is down, HTTP polling is the only state source.
FALLBACK_SCAN_INTERVAL = timedelta(minutes=5)

_API_OUTAGE_NOTIFICATION_ID = f"{DOMAIN}_api_outage"
_API_OUTAGE_NOTIFICATION_TITLE = "AUX Cloud outage (Tornado)"
_HTTP_SERVER_ERROR = 500
_DEVICE_GONE = "AUX Cloud device is no longer available"
_REAUTH_REQUIRED = "AUX Cloud credentials must be updated"
_MISSING_CREDENTIALS = "Missing AUX Cloud account credentials"

# (endpoint_id, params, origin, changed) of a command the cloud accepted;
# changed holds the params whose values differ from the state before it.
CommandListener = Callable[[str, dict[str, Any], str | None, dict[str, Any]], None]
PushPredicate = Callable[[dict[str, Any]], bool]
# (endpoint_id, params) of a live device push.
PushListener = Callable[[str, dict[str, Any]], None]


class AuxCloudCoordinator(DataUpdateCoordinator[CoordinatorData]):
    """Own the AUX Cloud inventory, push state, and command transactions."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: AuxCloudClient,
        *,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            # Polling stays fast until the relay reports that it is connected.
            update_interval=FALLBACK_SCAN_INTERVAL,
        )
        self.config_entry: ConfigEntry = config_entry
        self.api = api
        self._state = AccountState(normalize_device_params)
        self._command_locks: dict[str, asyncio.Lock] = {}
        self._pending_recoveries: set[tuple[str, int]] = set()
        self._recoveries_in_scan: set[tuple[str, int]] | None = None
        self._websocket_task: asyncio.Task[None] | None = None
        self._websocket_connected = False
        self._api_outage_reported = False
        self._command_listeners: list[CommandListener] = []
        self._push_listeners: list[PushListener] = []
        self._push_waiters: list[
            tuple[str, PushPredicate, asyncio.Future[dict[str, Any]]]
        ] = []

    # ------------------------------------------------------------------ realtime

    @callback
    def start_realtime(self) -> None:
        """Start relay supervision after platforms finish setup."""
        if self._websocket_task is not None and not self._websocket_task.done():
            return
        self._websocket_task = self.config_entry.async_create_background_task(
            self.hass,
            self._run_websocket(),
            f"{DOMAIN}_websocket_runner",
        )

    @property
    def websocket_connected(self) -> bool:
        """Return whether the cloud relay is connected."""
        return self._websocket_connected

    @callback
    def _set_websocket_connected(self, connected: bool) -> None:  # noqa: FBT001
        """Adjust topology polling on relay health transitions."""
        if connected == self._websocket_connected:
            return
        self._websocket_connected = connected
        _LOGGER.info(
            "AUX Cloud websocket %s",
            "connected" if connected else "unavailable; enabling fallback polling",
        )
        self.update_interval = (
            TOPOLOGY_SCAN_INTERVAL if connected else FALLBACK_SCAN_INTERVAL
        )
        if not connected:
            self.config_entry.async_create_task(
                self.hass,
                self.async_request_refresh(),
                f"{DOMAIN}_fallback_refresh",
            )

    async def _run_websocket(self) -> None:
        """Reconnect the account relay until the config entry unloads."""
        try:
            await self.api.run_realtime(
                devices=self._state.devices,
                listener=self._handle_websocket_updates,
                connection_listener=self._set_websocket_connected,
            )
        finally:
            if self._websocket_task is asyncio.current_task():
                self._websocket_task = None

    @callback
    def _handle_websocket_updates(self, updates: tuple[DeviceUpdate, ...]) -> None:
        """Merge one validated relay frame in one coordinator write."""
        self._dispatch_live_pushes(updates)
        changed, recoveries = self._state.apply_updates(updates)
        if changed:
            self._publish_devices()
        already_queued = bool(self._pending_recoveries)
        for endpoint_id, revision in recoveries:
            device = self._state.get(endpoint_id)
            if device and get_device_profile(device).initial_param_queries(device):
                self._pending_recoveries.add((endpoint_id, revision))
        if self._recoveries_in_scan is not None:
            self._pending_recoveries.difference_update(self._recoveries_in_scan)
        elif self._pending_recoveries and not already_queued:
            self._request_recovery_refresh()

    @callback
    def _dispatch_live_pushes(self, updates: tuple[DeviceUpdate, ...]) -> None:
        """Hand live device pushes to push listeners and matching waiters."""
        for update in updates:
            # Subscription snapshots are cached cloud state, not device reports.
            if update.cached or not update.params:
                continue
            params = dict(update.params)
            for listener in list(self._push_listeners):
                try:
                    listener(update.endpoint_id, params)
                except Exception:
                    _LOGGER.exception("Error in push listener")
            for endpoint_id, predicate, future in self._push_waiters:
                if (
                    endpoint_id == update.endpoint_id
                    and not future.done()
                    and predicate(params)
                ):
                    future.set_result(params)

    @callback
    def async_wait_for_push(
        self, endpoint_id: str, predicate: PushPredicate
    ) -> tuple[asyncio.Future[dict[str, Any]], Callable[[], None]]:
        """
        Return a future completed by the next live push matching predicate.

        Register the waiter before sending the command it confirms. The second
        value removes the waiter and must always be called.
        """
        future: asyncio.Future[dict[str, Any]] = self.hass.loop.create_future()
        waiter = (endpoint_id, predicate, future)
        self._push_waiters.append(waiter)

        @callback
        def _remove() -> None:
            if waiter in self._push_waiters:
                self._push_waiters.remove(waiter)
            if not future.done():
                future.cancel()

        return future, _remove

    @callback
    def async_add_push_listener(self, listener: PushListener) -> Callable[[], None]:
        """Call listener with each live device push (not cached snapshots)."""
        self._push_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._push_listeners:
                self._push_listeners.remove(listener)

        return _remove

    @callback
    def async_add_command_listener(
        self, listener: CommandListener
    ) -> Callable[[], None]:
        """Call listener after each command the cloud accepted."""
        self._command_listeners.append(listener)

        @callback
        def _remove() -> None:
            if listener in self._command_listeners:
                self._command_listeners.remove(listener)

        return _remove

    @callback
    def _request_recovery_refresh(self) -> None:
        """Queue a batched refresh after the current coordinator callback returns."""
        self.config_entry.async_create_task(
            self.hass,
            self.async_request_refresh(),
            f"{DOMAIN}_device_online_refresh",
            eager_start=False,
        )

    async def async_close(self) -> None:
        """Close coordinator resources."""
        for _endpoint_id, _predicate, future in self._push_waiters:
            if not future.done():
                future.cancel()
        self._push_waiters.clear()
        if self._websocket_task is not None and not self._websocket_task.done():
            self._websocket_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._websocket_task
        self._websocket_task = None
        await self.api.close()

    # ------------------------------------------------------------------ commands

    def get_device(self, endpoint_id: str) -> dict[str, Any] | None:
        """Return the current snapshot of one device."""
        return (self.data or self._state.data).get(endpoint_id)

    async def async_query_device_params(self, endpoint_id: str) -> dict[str, Any]:
        """Read the device's current parameters from the cloud over HTTP."""
        current = self.get_device(endpoint_id)
        if current is None:
            raise AuxApiError(_DEVICE_GONE)
        return await self.api.get_device_params(current, [])

    async def async_set_device_params(
        self,
        endpoint_id: str,
        params: dict[str, Any],
        *,
        origin: str | None = None,
    ) -> None:
        """
        Serialize and publish one optimistic device command transaction.

        ``origin`` tags commands sent by integration features (e.g. the off
        timer) so command listeners can tell them apart from user commands.
        """
        async with self._command_locks.setdefault(endpoint_id, asyncio.Lock()):
            current = self.get_device(endpoint_id)
            if current is None:
                raise AuxApiError(_DEVICE_GONE)
            before = dict(current.get("params") or {})
            changed = {
                key: value for key, value in params.items() if before.get(key) != value
            }
            token = self._state.begin_command(endpoint_id, params)
            if token is None:
                raise AuxApiError(_DEVICE_GONE)
            if token.changed:
                self._publish_devices()
            try:
                await self.api.set_device_params(current, params)
            except (asyncio.CancelledError, Exception):
                if self._state.rollback_command(token):
                    self._publish_devices()
                raise
            # AUX acknowledgements can carry the snapshot from before the command
            # was applied. Treat success as acknowledging the requested values;
            # later device pushes remain authoritative.
            if self._state.confirm_command(token, params):
                self._publish_devices()
        for listener in list(self._command_listeners):
            try:
                listener(endpoint_id, params, origin, changed)
            except Exception:
                _LOGGER.exception("Error in command listener")

    @callback
    def _publish_devices(self) -> None:
        """Publish push state without postponing the topology scan timer."""
        self.data = self._state.data
        self.last_update_success = True
        self.async_update_listeners()

    # ------------------------------------------------------------------ polling

    async def _async_update_data(self) -> CoordinatorData:
        """Run an authoritative account topology and state scan."""
        self._recoveries_in_scan = self._pending_recoveries
        self._pending_recoveries = set()
        try:
            data = await self._async_scan_devices()
        except (AuxAuthError, AuxSessionExpired) as exc:
            raise ConfigEntryAuthFailed(_REAUTH_REQUIRED) from exc
        except AuxNetworkError as exc:
            raise _UpdateFailedUnreachable(str(exc)) from exc
        except AuxRateLimitError as exc:
            raise UpdateFailed(str(exc), retry_after=exc.retry_after) from exc
        except AuxServerError as exc:
            if exc.http_status is not None and exc.http_status >= _HTTP_SERVER_ERROR:
                self._report_api_outage(exc.http_status)
            raise UpdateFailed(str(exc)) from exc
        except AuxApiError as exc:
            raise UpdateFailed(str(exc)) from exc
        finally:
            self._recoveries_in_scan = None
            # A scan started before these reconnects cannot supply their readings.
            if self._pending_recoveries:
                self._request_recovery_refresh()
        if self._api_outage_reported:
            persistent_notification.async_dismiss(
                self.hass, _API_OUTAGE_NOTIFICATION_ID
            )
            self._api_outage_reported = False
        return data

    @callback
    def _report_api_outage(self, http_status: int) -> None:
        """Tell the user that a failed refresh is a vendor-cloud outage."""
        if self._api_outage_reported:
            return
        self._api_outage_reported = True
        persistent_notification.async_create(
            self.hass,
            (
                f"The AUX cloud service is returning HTTP {http_status}. This is an "
                "external service outage, not a Home Assistant configuration "
                "problem. The Tornado integration retries automatically and this "
                "notification disappears when the service recovers."
            ),
            title=_API_OUTAGE_NOTIFICATION_TITLE,
            notification_id=_API_OUTAGE_NOTIFICATION_ID,
        )

    async def _async_scan_devices(self) -> CoordinatorData:
        """Fetch and reconcile an account inventory snapshot."""
        scan_revision = self._state.revision
        await self._async_ensure_login()
        inventory = await self.api.scan_devices()
        delta = self._state.reconcile(
            inventory.devices,
            complete=inventory.complete,
            scan_revision=scan_revision,
            registry_ids=self._registered_endpoint_ids(),
        )
        self._handle_inventory_changes(delta)
        return self._state.data

    def _handle_inventory_changes(self, delta: InventoryDelta) -> None:
        """Clean up removals and refresh relay membership."""
        for endpoint_id in delta.removed:
            self._command_locks.pop(endpoint_id, None)
        self._async_remove_stale_devices(set(delta.removed))

        if delta.added or delta.removed:
            self.config_entry.async_create_task(
                self.hass,
                self._async_refresh_websocket_subscriptions(),
                f"{DOMAIN}_websocket_membership",
            )

    async def _async_refresh_websocket_subscriptions(self) -> None:
        """Reset relay membership after account inventory changes."""
        try:
            await self.api.update_realtime_devices(self._state.devices)
        except AuxApiError:
            # Closing the socket makes the runner reconnect with the new list.
            await self.api.close()

    async def _async_ensure_login(self) -> None:
        """Authenticate when the shared API session has no active identity."""
        if self.api.is_logged_in():
            return
        entry_data = self.config_entry.data
        email = entry_data.get(CONF_EMAIL)
        password = entry_data.get(CONF_PASSWORD)
        if not email or not password:
            raise AuxAuthError(_MISSING_CREDENTIALS)
        await self.api.login(AuxCredentials.email(email, password))

    def _registered_endpoint_ids(self) -> set[str]:
        """Return this entry's AUX endpoint IDs from the device registry."""
        registry = dr.async_get(self.hass)
        return {
            identifier[1]
            for device in dr.async_entries_for_config_entry(
                registry, self.config_entry.entry_id
            )
            for identifier in device.identifiers
            if identifier[0] == DOMAIN
        }

    @callback
    def _async_remove_stale_devices(self, endpoint_ids: set[str]) -> None:
        """Remove devices confirmed absent from two complete inventory scans."""
        if not endpoint_ids:
            return
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(
            registry, self.config_entry.entry_id
        ):
            if not any(
                domain == DOMAIN and endpoint_id in endpoint_ids
                for domain, endpoint_id in device.identifiers
            ):
                continue
            # Before HA 2026.8, one registry device could belong to multiple
            # entries. Detach only our entry in that legacy shared-device case.
            if not hasattr(device, "config_entry_id") and device.config_entries != {
                self.config_entry.entry_id
            }:
                registry.async_update_device(
                    device_id=device.id,
                    remove_config_entry_id=self.config_entry.entry_id,
                )
            else:
                registry.async_remove_device(device.id)
