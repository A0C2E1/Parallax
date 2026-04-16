"""Tests for the CSI data collection tool."""

from __future__ import annotations

import json

import numpy as np
import pytest


class TestLabelDefinitions:
    def test_all_labels_have_required_keys(self):
        from scripts.training.collect_csi_data import LABELS

        for name, info in LABELS.items():
            assert "description" in info, f"{name} missing description"
            assert "presence" in info, f"{name} missing presence"
            assert "motion" in info, f"{name} missing motion"

    def test_label_count(self):
        from scripts.training.collect_csi_data import LABELS

        assert len(LABELS) == 6


class TestMergeSessions:
    def test_merge(self, tmp_path):
        from scripts.training.collect_csi_data import CSIDataCollector

        # Create two fake session directories
        for i, name in enumerate(["empty_20240101_120000", "present_20240101_130000"]):
            d = tmp_path / name
            d.mkdir()
            n = 10 + i * 5
            np.save(d / "features.npy", np.random.randn(n, 72).astype(np.float32))
            with open(d / "labels.json", "w") as f:
                labels = [
                    {"label": name.split("_")[0], "presence": i, "motion": 0}
                    for _ in range(n)
                ]
                json.dump(labels, f)

        collector = CSIDataCollector(output_dir=str(tmp_path))
        merged_path = collector.merge_sessions()

        assert merged_path is not None
        merged_feats = np.load(merged_path / "features.npy")
        assert merged_feats.shape[0] == 25  # 10 + 15

        presence = np.load(merged_path / "presence_labels.npy")
        assert len(presence) == 25
        assert int(presence.sum()) == 15  # second session has presence=1
