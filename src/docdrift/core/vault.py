"""Authenticated storage for user-provided credentials. No database dependency."""

import json
import os
from dataclasses import astuple, dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .types import CheckError


@dataclass(frozen=True)
class Binding:
    session_id: str
    connection_id: str
    provider: str
    endpoint_id: str
    model: str

    def aad(self, version):
        return json.dumps(
            ["docdrift/key", version, *astuple(self)], separators=(",", ":")
        ).encode()


@dataclass(frozen=True)
class Sealed:
    key_version: int
    nonce: bytes
    ciphertext: bytes = field(repr=False)


class Vault:
    def __init__(self, keys: dict[int, bytes], active: int):
        if active not in keys or any(
            type(v) is not int or v < 1 or not isinstance(k, bytes) or len(k) != 32
            for v, k in keys.items()
        ):
            raise CheckError("vault_config", "Expected versioned 256-bit master keys.")
        self._keys = {v: AESGCM(k) for v, k in keys.items()}
        self._active = active

    def seal(self, binding: Binding, secret: str):
        if not secret or not secret.strip():
            raise CheckError("empty_key", "Enter a nonempty credential.")
        nonce = os.urandom(12)
        encrypted = self._keys[self._active].encrypt(
            nonce, secret.encode(), binding.aad(self._active)
        )
        return Sealed(self._active, nonce, encrypted)

    def open(self, binding: Binding, record: Sealed):
        try:
            if len(record.nonce) != 12:
                raise ValueError
            return (
                self._keys[record.key_version]
                .decrypt(
                    record.nonce, record.ciphertext, binding.aad(record.key_version)
                )
                .decode()
            )
        except (KeyError, ValueError, TypeError, InvalidTag):
            raise CheckError(
                "vault_unavailable", "Cannot unlock this connection. Reconnect it."
            ) from None

    def rotate(self, binding: Binding, record: Sealed):
        secret = self.open(binding, record)
        new = self.seal(binding, secret)
        if self.open(binding, new) != secret:
            raise CheckError(
                "rotation_failed", "Could not verify the rotated credential."
            )
        return new
