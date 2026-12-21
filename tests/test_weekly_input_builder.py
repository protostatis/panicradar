from datetime import datetime, timezone

import pytest

from scripts.cpm_replay.build_weekly_input import build_input_document, next_cutoff


def test_next_cutoff_friday_ingest_grace():
    assert next_cutoff(datetime(2026, 12, 25, 0, 1, tzinfo=timezone.utc), "upcoming") == \
        datetime(2026, 12, 25, 0, 10, tzinfo=timezone.utc)
    assert next_cutoff(datetime(2026, 12, 25, 0, 15, tzinfo=timezone.utc), "upcoming") == \
        datetime(2027, 1, 1, 0, 10, tzinfo=timezone.utc)
    assert next_cutoff(datetime(2026, 12, 21, 16, 0, tzinfo=timezone.utc), "current") == \
        datetime(2026, 12, 18, 0, 10, tzinfo=timezone.utc)


def test_input_document_fingerprint_and_timestamp_gates():
    doc = build_input_document(
        features=[0.0] * 38,
        prev_weights=[0.6, 0.3, 0.1],
        cutoff=datetime(2026, 12, 21, tzinfo=timezone.utc),
        available_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
        captured_at=datetime(2026, 12, 18, 17, tzinfo=timezone.utc),
        audit_status="owner-approved-reconstructed",
        frame_date="2026-12-17",
    )
    assert doc["schema"] == "panicradar.weekly_inputs.v1"
    assert doc["fingerprint"].startswith("sha256:")
    assert doc["audit_status"] == "owner-approved-reconstructed"
    with pytest.raises(ValueError, match="later than cutoff"):
        build_input_document(
            features=[0.0] * 38,
            prev_weights=[0.6, 0.3, 0.1],
            cutoff=datetime(2026, 12, 21, tzinfo=timezone.utc),
            available_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
            captured_at=datetime(2026, 12, 21, 1, tzinfo=timezone.utc),
            audit_status="owner-approved-reconstructed",
            frame_date="2026-12-17",
        )
