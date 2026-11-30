"""
Confirmed device commands and retries, shared by the off timer and CoolDown.

A command counts as applied only when the AC itself reports the new values:
a live relay push, or (relay down / push lost) an HTTP read of the device.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from .coordinator import AuxCloudCoordinator

_LOGGER = logging.getLogger(__name__)

# Delay before each retry after the first attempt (seconds).
RETRY_DELAYS: tuple[float, ...] = (30, 60, 120, 300)
# How long to wait for the AC to report the new values after the command.
CONFIRM_TIMEOUT = 30.0
# Without a relay there is no push: wait this long, then read over HTTP.
HTTP_VERIFY_DELAY = 5.0


def params_match(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    """Return whether every expected parameter has the expected value."""
    return all(actual.get(key) == value for key, value in expected.items())


async def async_send_confirmed(
    coordinator: AuxCloudCoordinator,
    endpoint_id: str,
    params: dict[str, Any],
    *,
    origin: str,
) -> bool:
    """Send params and return whether the AC confirmed them."""
    future, remove = coordinator.async_wait_for_push(
        endpoint_id, lambda pushed: params_match(pushed, params)
    )
    try:
        await coordinator.async_set_device_params(endpoint_id, params, origin=origin)
        if coordinator.websocket_connected:
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(CONFIRM_TIMEOUT):
                    await future
                    return True
        else:
            await asyncio.sleep(HTTP_VERIFY_DELAY)
        # No push (relay down or push lost): ask the cloud directly.
        actual = await coordinator.async_query_device_params(endpoint_id)
        return params_match(actual, params)
    finally:
        remove()


async def async_retry(
    attempt: Callable[[], Awaitable[bool]],
    *,
    is_current: Callable[[], bool],
    on_failed_attempt: Callable[[], Awaitable[None]],
    description: str,
) -> bool | None:
    """
    Run attempt until it returns True, with RETRY_DELAYS between tries.

    Returns True on success, False when all attempts failed, None when
    is_current() turned False (the job was cancelled or replaced).
    """
    for number, delay in enumerate((0.0, *RETRY_DELAYS), start=1):
        if delay:
            await asyncio.sleep(delay)
        if not is_current():
            return None
        try:
            if await attempt():
                return True
            _LOGGER.warning(
                "%s: attempt %d not confirmed by the AC", description, number
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("%s: attempt %d failed: %s", description, number, exc)
        await on_failed_attempt()
    return None if not is_current() else False
