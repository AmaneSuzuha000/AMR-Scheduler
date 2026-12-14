"""v4.1.0 public documentation consistency, factual parity, and UTF-8 hygiene guard tests."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_sop_topology_numbers_and_physics_margins_consistent():
    sop = _read("docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md")
    assert "`v4.1.0`" in sop
    # Eliminated historical railway03_slp 504-node / 160x100m contradiction
    assert "504" not in sop, "Stale 504-node railway03_slp claim must not appear in SOP"
    assert "160 m × 100 m" not in sop, "Stale 160x100m railway03_slp claim must not appear in SOP"
    assert "180 m × 110 m" in sop
    assert "`88` 路网节点" in sop
    # Dynamic oil-floor braking & ZMP limits present
    assert "1.0599 m" in sop
    assert "0.7845 m/s²" in sop
    # Wheelset subline topology numbers present
    assert "wheelset_workshop_v2" in sop
    assert "`123` 节点 / `274` 边" in sop
    # Honest safety boundaries
    assert "actuation_enabled=False" in sop
    assert "HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT" in sop


def test_commissioning_guide_vda5050_v301_opcua_and_heavy_braking():
    guide = _read("docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md")
    assert "VDA 5050 v3.0.1" in guide
    assert "uagv/v3/" in guide
    assert "retain=True" in guide
    assert "OpcUaReadOnlyAdapter" in guide
    assert "PLC_STALE_INTERLOCK" in guide
    assert "PLC_ESTOP_ACTIVE" in guide
    assert "PROTOCOL_VERIFIED_PENDING_SITE_PLC" in guide
    assert "HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT" in guide
    assert "actuation_enabled=False" in guide
    assert "CHeavyDynamicsParamsV2" in guide
    assert "1.06 m" in guide


def test_changelog_and_readmes_synced_to_v410():
    changelog = _read("CHANGELOG.md")
    assert "## [4.1.0]" in changelog
    assert "M2-Ext-V4" in changelog
    assert "RES_ERR_EPOCH_MISMATCH" in changelog

    for rel in ("README.md", "README_zh.md"):
        text = _read(rel)
        assert "release-v4.1.0" in text
        assert "wheelset_workshop_v2" in text
        assert "actuation_enabled = false" in text


def test_zero_utf8_mojibake_or_question_mark_corruption_in_governance_docs():
    targets = [
        "README.md",
        "README_zh.md",
        "CHANGELOG.md",
        "SECURITY.md",
        "docs/INDEX.md",
        "docs/MODEL_ABSTRACTION_SPEC.md",
        "docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md",
        "docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md",
        "docs/architecture/ARCHITECTURE.md",
    ]
    for rel in targets:
        text = _read(rel)
        assert "????" not in text, f"Question-mark corruption in {rel}"
        assert "\ufffd" not in text, f"UTF-8 replacement char in {rel}"
        assert "鈥" not in text, f"GBK/UTF-8 mojibake found in {rel}"
