"""Offline parameter/security contracts; never invokes Azure provisioning."""

import base64
import importlib.util
import struct
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("azure_inputs", REPO / "infra" / "validate_inputs.py")
inputs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inputs)


@pytest.fixture
def parameters():
    key_type = b"ssh-ed25519"
    key = struct.pack(">I", len(key_type)) + key_type + struct.pack(">I", 32) + b"\x01" * 32
    return {
        "operatorSshPublicKey": {"value": "ssh-ed25519 " + base64.b64encode(key).decode()},
        "alertEmail": {"value": "operator@unit-fixture.net"},
        "ubuntuImageVersion": {"value": "24.04.202612030"},
        "budgetStartDate": {"value": "2026-12-01T00:00:00Z"},
    }


def test_no_ingress_and_one_explicit_public_host_are_supported(parameters):
    inputs.validate(parameters)
    parameters["operatorIpv4Cidr"] = {"value": "8.8.8.8/32"}
    inputs.validate(parameters)


@pytest.mark.parametrize("selection", [True, False])
def test_heartbeat_commissioning_selection_has_explicit_boolean_shape(parameters, selection):
    parameters["deployHeartbeatAlert"] = {"value": selection}
    inputs.validate(parameters)


@pytest.mark.parametrize("selection", ["true", "false", 0, 1, None])
def test_truthy_or_ambiguous_heartbeat_selection_is_rejected(parameters, selection):
    parameters["deployHeartbeatAlert"] = {"value": selection}
    with pytest.raises(inputs.InputBlocked, match="boolean"):
        inputs.validate(parameters)


@pytest.mark.parametrize("key,value", [
    ("operatorIpv4Cidr", "0.0.0.0/0"),
    ("operatorIpv4Cidr", "8.8.8.0/24"),
    ("operatorIpv4Cidr", "127.0.0.1/32"),
    ("operatorIpv4Cidr", "malformed"),
    ("location", "westus"),
    ("resourceGroupName", "existing-resources"),
    ("adminUsername", "root"),
    ("ubuntuImageVersion", "latest"),
    ("alertEmail", "offline@example.invalid"),
    ("alertEmail", "offline@EXAMPLE.INVALID"),
    ("alertEmail", "offline@example.com"),
    ("budgetStartDate", "2026-12-05T00:00:00Z"),
    ("operatorSshPublicKey", "-----BEGIN OPENSSH PRIVATE KEY-----"),
])
def test_unsafe_or_unreviewed_deployment_input_is_rejected(parameters, key, value):
    parameters[key] = {"value": value}
    with pytest.raises(inputs.InputBlocked):
        inputs.validate(parameters)


def rsa_key(exponent, modulus):
    fields = [b"ssh-rsa", exponent, modulus]
    raw = b"".join(struct.pack(">I", len(value)) + value for value in fields)
    return "ssh-rsa " + base64.b64encode(raw).decode()


def test_canonical_2048_bit_rsa_public_key_is_supported(parameters):
    parameters["operatorSshPublicKey"]["value"] = rsa_key(
        b"\x01\x00\x01", b"\x00\x80" + b"\x00" * 254 + b"\x01",
    )
    inputs.validate(parameters)


@pytest.mark.parametrize("exponent,modulus", [
    (b"", b"\x00\x80" + b"\x00" * 254 + b"\x01"),
    (b"\x01", b"\x00\x80" + b"\x00" * 254 + b"\x01"),
    (b"\x02", b"\x00\x80" + b"\x00" * 254 + b"\x01"),
    (b"\x03", b"\x80" + b"\x00" * 254 + b"\x01"),
    (b"\x03", b"\x00\x80" + b"\x00" * 255),
    (b"\x03", b"\x7f" + b"\x00" * 254 + b"\x01"),
])
def test_invalid_or_weak_rsa_parameters_are_rejected(parameters, exponent, modulus):
    parameters["operatorSshPublicKey"]["value"] = rsa_key(exponent, modulus)
    with pytest.raises(inputs.InputBlocked):
        inputs.validate(parameters)


def test_private_material_appended_to_public_key_is_not_accepted(parameters):
    parameters["operatorSshPublicKey"]["value"] += "\n-----BEGIN OPENSSH PRIVATE KEY-----"
    with pytest.raises(inputs.InputBlocked):
        inputs.validate(parameters)


def test_unknown_and_secret_reference_parameters_are_not_silently_accepted(parameters):
    parameters["password"] = {"value": "synthetic"}
    with pytest.raises(inputs.InputBlocked):
        inputs.validate(parameters)
    parameters.pop("password")
    parameters["operatorSshPublicKey"] = {"reference": {"keyVault": "synthetic"}}
    with pytest.raises(inputs.InputBlocked):
        inputs.validate(parameters)
