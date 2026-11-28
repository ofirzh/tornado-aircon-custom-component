"""AUX Cloud (BroadLink DNA) client used by the Tornado integration.

The ``api``, ``dna``, ``devices``, ``device_metadata`` and ``state`` modules are
vendored from maeek/ha-aux-cloud v2.0.1 (MIT License, Copyright (c) 2026 maeek):
https://github.com/maeek/ha-aux-cloud

Local deviations from upstream:
- ``dna/http.py`` imports AES from ``Cryptodome`` (pycryptodomex) instead of
  ``Crypto`` (pycryptodome).
- ``devices.get_product_profile`` treats unknown product IDs as a standard AUX
  air conditioner, because every device this integration manages is an AC.
- ``api.AuxCloudClient`` declares ``get_device_params`` (already implemented by
  ``DnaClient``), used by the off timer to verify the device state.
"""

from .api import (
    AuxApiError,
    AuxAuthError,
    AuxCloudClient,
    AuxCredentials,
    AuxDevice,
    AuxNetworkError,
    AuxRateLimitError,
    AuxServerError,
    AuxSessionExpired,
)
from .dna import DnaClient

__all__ = [
    "AuxApiError",
    "AuxAuthError",
    "AuxCloudClient",
    "AuxCredentials",
    "AuxDevice",
    "AuxNetworkError",
    "AuxRateLimitError",
    "AuxServerError",
    "AuxSessionExpired",
    "DnaClient",
]
