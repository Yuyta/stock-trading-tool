"""テスト用のソフトウェア WebAuthn 認証器（ES256 / attestation "none"）。

ブラウザ + 実機の認証器が返すのと同じ JSON 形式（@simplewebauthn/browser の出力形式）で
登録・認証レスポンスを生成し、サーバー側の検証をモックせずにテストできるようにする。
"""

import base64
import hashlib
import json
import os
import struct
from typing import Any, Dict, List, Optional

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

FLAG_UP = 0x01
FLAG_UV = 0x04
FLAG_BE = 0x08
FLAG_BS = 0x10
FLAG_AT = 0x40


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class SoftAuthenticator:
    def __init__(
        self,
        rp_id: str = "localhost",
        origin: str = "http://localhost:5173",
        synced: bool = True,
        transports: Optional[List[str]] = None,
        user_verified: bool = True,
    ):
        self.rp_id = rp_id
        self.origin = origin
        self.synced = synced
        self.user_verified = user_verified
        self.transports = transports if transports is not None else ["internal", "hybrid"]
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(32)
        self.sign_count = 0
        self.user_handle: Optional[bytes] = None

    @property
    def credential_id_b64(self) -> str:
        return b64url(self.credential_id)

    def _flags(self, attested: bool) -> int:
        flags = FLAG_UP | (FLAG_UV if self.user_verified else 0)
        if self.synced:
            flags |= FLAG_BE | FLAG_BS
        if attested:
            flags |= FLAG_AT
        return flags

    def _cose_public_key(self) -> bytes:
        numbers = self.private_key.public_key().public_numbers()
        return cbor2.dumps(
            {
                1: 2,  # kty: EC2
                3: -7,  # alg: ES256
                -1: 1,  # crv: P-256
                -2: numbers.x.to_bytes(32, "big"),
                -3: numbers.y.to_bytes(32, "big"),
            }
        )

    def _client_data(self, ceremony: str, challenge_b64: str, origin: Optional[str]) -> bytes:
        return json.dumps(
            {
                "type": ceremony,
                "challenge": challenge_b64,
                "origin": origin or self.origin,
                "crossOrigin": False,
            },
            separators=(",", ":"),
        ).encode("utf-8")

    def create(self, options: Dict[str, Any], origin: Optional[str] = None) -> Dict[str, Any]:
        """navigator.credentials.create() 相当。options はサーバーが返した JSON。"""
        self.user_handle = b64url_decode(options["user"]["id"])
        rp_id = options["rp"].get("id", self.rp_id)
        client_data = self._client_data("webauthn.create", options["challenge"], origin)
        attested = (
            b"\x00" * 16  # AAGUID
            + struct.pack(">H", len(self.credential_id))
            + self.credential_id
            + self._cose_public_key()
        )
        auth_data = (
            hashlib.sha256(rp_id.encode("utf-8")).digest()
            + bytes([self._flags(attested=True)])
            + struct.pack(">I", self.sign_count)
            + attested
        )
        attestation_object = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        return {
            "id": self.credential_id_b64,
            "rawId": self.credential_id_b64,
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(client_data),
                "attestationObject": b64url(attestation_object),
                "transports": list(self.transports),
            },
            "clientExtensionResults": {},
            "authenticatorAttachment": "platform",
        }

    def get(
        self,
        options: Dict[str, Any],
        origin: Optional[str] = None,
        sign_count: Optional[int] = None,
        user_handle: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        """navigator.credentials.get() 相当。"""
        rp_id = options.get("rpId", self.rp_id)
        if sign_count is None:
            # 同期パスキーは常に 0 を返す。デバイス固定の認証器はカウンタを増やす。
            if not self.synced:
                self.sign_count += 1
            sign_count = self.sign_count
        client_data = self._client_data("webauthn.get", options["challenge"], origin)
        auth_data = (
            hashlib.sha256(rp_id.encode("utf-8")).digest()
            + bytes([self._flags(attested=False)])
            + struct.pack(">I", sign_count)
        )
        signature = self.private_key.sign(
            auth_data + hashlib.sha256(client_data).digest(),
            ec.ECDSA(hashes.SHA256()),
        )
        handle = user_handle if user_handle is not None else self.user_handle
        return {
            "id": self.credential_id_b64,
            "rawId": self.credential_id_b64,
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(client_data),
                "authenticatorData": b64url(auth_data),
                "signature": b64url(signature),
                "userHandle": b64url(handle) if handle else None,
            },
            "clientExtensionResults": {},
            "authenticatorAttachment": "platform",
        }
