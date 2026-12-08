"""Offline validation of operator-owned deployment inputs; never emits values."""

import argparse
import base64
import ipaddress
import json
import re
import struct
from datetime import datetime
from pathlib import Path


class InputBlocked(ValueError):
    pass


def ssh_field(raw: bytes, offset: int) -> tuple[bytes, int]:
    if offset + 4 > len(raw):
        raise InputBlocked("Truncated SSH public-key field")
    length = struct.unpack(">I", raw[offset:offset + 4])[0]
    end = offset + 4 + length
    if end > len(raw):
        raise InputBlocked("Truncated SSH public-key field")
    return raw[offset + 4:end], end


def positive_mpint(value: bytes) -> int:
    if (
        not value or value[0] & 0x80
        or (value[0] == 0 and (len(value) == 1 or not value[1] & 0x80))
    ):
        raise InputBlocked("Invalid positive SSH integer")
    return int.from_bytes(value, "big")


def validate(parameters: dict) -> None:
    required = {"operatorSshPublicKey", "alertEmail", "ubuntuImageVersion", "budgetStartDate"}
    optional = {"operatorIpv4Cidr", "resourceGroupName", "location", "adminUsername", "deployHeartbeatAlert"}
    if set(parameters) - required - optional or not required <= set(parameters):
        raise InputBlocked("Missing or unreviewed deployment input")
    values = {}
    for key, item in parameters.items():
        if not isinstance(item, dict) or set(item) != {"value"}:
            raise InputBlocked("Only explicit reviewed parameter values are supported")
        if key == "deployHeartbeatAlert":
            if type(item["value"]) is not bool:
                raise InputBlocked("Heartbeat deployment selection must be an explicit boolean")
        elif not isinstance(item["value"], str):
            raise InputBlocked("Only explicit string parameter values are supported")
        values[key] = item["value"]
    for key, approved in (
        ("resourceGroupName", "rg-strategylab-paper-eus"),
        ("location", "eastus"), ("adminUsername", "ubuntu"),
    ):
        if values.get(key, approved) != approved:
            raise InputBlocked("Deployment scope differs from the approved resource contract")
    cidr = values.get("operatorIpv4Cidr", "")
    if cidr:
        try:
            network = ipaddress.IPv4Network(cidr, strict=True)
        except ValueError:
            raise InputBlocked("Operator ingress must be a valid public IPv4 /32") from None
        if network.prefixlen != 32 or not network.network_address.is_global:
            raise InputBlocked("Operator ingress must be one explicit public IPv4 /32")
    email = values["alertEmail"]
    domain = email.rsplit("@", 1)[-1].lower()
    if (
        not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
        or domain.endswith((".invalid", ".example", ".test", ".localhost"))
        or domain in {"example.com", "example.net", "example.org"}
    ):
        raise InputBlocked("An actual operator-owned alert recipient is required")
    if not re.fullmatch(r"24\.04\.[0-9]{9,12}", values["ubuntuImageVersion"]):
        raise InputBlocked("An exact supported Ubuntu 24.04 image version is required")
    try:
        budget = datetime.fromisoformat(values["budgetStartDate"].replace("Z", "+00:00"))
    except ValueError:
        raise InputBlocked("Budget must start on the first day of a UTC month") from None
    if budget.tzinfo is None or budget.utcoffset().total_seconds() != 0 or (
        budget.day, budget.hour, budget.minute, budget.second, budget.microsecond
    ) != (1, 0, 0, 0, 0):
        raise InputBlocked("Budget must start on the first day of a UTC month")
    key_text = values["operatorSshPublicKey"]
    if any(character in key_text for character in "\r\n\x00") or "PRIVATE KEY" in key_text:
        raise InputBlocked("Only a single-line public SSH key is supported")
    public = key_text.split()
    if len(public) < 2 or public[0] not in {"ssh-ed25519", "ssh-rsa"}:
        raise InputBlocked("Supported operator SSH public key required")
    try:
        raw = base64.b64decode(public[1], validate=True)
        key_type, offset = ssh_field(raw, 0)
        if key_type.decode() != public[0]:
            raise InputBlocked("SSH key type and payload disagree")
        if public[0] == "ssh-ed25519":
            key, offset = ssh_field(raw, offset)
            if len(key) != 32 or offset != len(raw):
                raise InputBlocked("Invalid Ed25519 public key payload")
        else:
            exponent_bytes, offset = ssh_field(raw, offset)
            modulus_bytes, offset = ssh_field(raw, offset)
            exponent, modulus = positive_mpint(exponent_bytes), positive_mpint(modulus_bytes)
            if (
                offset != len(raw) or modulus.bit_length() < 2048 or modulus % 2 != 1
                or exponent < 3 or exponent % 2 != 1 or exponent >= modulus
            ):
                raise InputBlocked("RSA public keys must be at least 2048 bits")
    except (ValueError, UnicodeError, struct.error):
        raise InputBlocked("Malformed SSH public key") from None


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputBlocked("Duplicate deployment parameter")
        result[key] = value
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parameters", type=Path)
    args = parser.parse_args()
    try:
        document = json.loads(args.parameters.read_text(encoding="utf-8"), object_pairs_hook=unique)
        if set(document) - {"$schema", "contentVersion", "parameters"}:
            raise InputBlocked("Unexpected deployment document field")
        validate(document["parameters"])
    except (OSError, ValueError, KeyError, TypeError):
        print("Deployment input validation failed; values intentionally redacted")
        return 1
    print("Inputs satisfy the approved resource contract; creation/what-if authorization is separate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
