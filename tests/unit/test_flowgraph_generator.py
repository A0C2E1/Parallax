"""Tests for the GNU Radio flowgraph generator."""

from __future__ import annotations

import ast

import pytest

from services.sources.gnuradio.flowgraphs import FlowgraphGenerator


@pytest.fixture
def gen(tmp_path):
    return FlowgraphGenerator(output_dir=str(tmp_path / "generated"))


class TestWidebandMonitor:
    def test_file_created(self, gen):
        path = gen.generate_wideband_monitor(center_freq=433.92e6)
        assert path.endswith(".py")
        with open(path) as f:
            content = f.read()
        assert len(content) > 100
        assert "433.92" in content

    def test_valid_python_syntax(self, gen):
        path = gen.generate_wideband_monitor(center_freq=100e6)
        with open(path) as f:
            source = f.read()
        # ast.parse will raise SyntaxError if invalid
        ast.parse(source)

    def test_custom_params(self, gen):
        path = gen.generate_wideband_monitor(
            center_freq=868e6, sample_rate=10e6, gain=30.0
        )
        with open(path) as f:
            content = f.read()
        assert "868" in content


class TestISMScanner:
    def test_file_created(self, gen):
        path = gen.generate_ism_scanner()
        assert path.endswith(".py")
        with open(path) as f:
            content = f.read()
        assert "433" in content

    def test_custom_bands(self, gen):
        bands = [{"freq": 100e6, "label": "Custom"}]
        path = gen.generate_ism_scanner(bands=bands)
        with open(path) as f:
            content = f.read()
        assert "Custom" in content


class TestADSBReceiver:
    def test_file_created(self, gen):
        path = gen.generate_adsb_receiver()
        assert path.endswith(".py")
        with open(path) as f:
            content = f.read()
        assert "1090" in content


class TestListTemplates:
    def test_expected_templates(self, gen):
        templates = gen.list_templates()

        names = [t["name"] for t in templates]
        assert "wideband_monitor" in names
        assert "ism_scanner" in names
        assert "adsb_receiver" in names

    def test_template_has_params(self, gen):
        templates = gen.list_templates()
        for t in templates:
            assert "name" in t
            assert "description" in t
            assert "params" in t
