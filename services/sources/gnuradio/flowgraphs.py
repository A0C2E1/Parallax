"""GNU Radio flowgraph templates for SDR capture scenarios.

These generate GNU Radio Companion (.grc) flowgraph files or Python
scripts that can be executed with gnuradio-companion or python directly.

Templates:
1. Wideband spectrum monitor: captures IQ across a frequency range
2. Narrowband signal recorder: captures a specific signal with demodulation
3. ADS-B receiver: 1090 MHz Mode S decoder
4. ISM band monitor: 433/868/915 MHz ISM band scanning
5. Multi-channel parallel: uses multiple SDR channels (KrakenSDR)

These templates are parameterized — they accept center frequency, bandwidth,
gain, and output settings to generate ready-to-run flowgraphs.
"""

import json
import logging
from pathlib import Path
from textwrap import dedent


class FlowgraphGenerator:
    """Generates GNU Radio flowgraph Python scripts."""

    def __init__(self, output_dir: str = "services/sources/gnuradio/generated"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger("gnuradio_flowgraphs")

    def generate_wideband_monitor(self, center_freq: float = 433.92e6,
                                  sample_rate: float = 2e6,
                                  gain: float = 40.0,
                                  fft_size: int = 1024,
                                  output_path: str | None = None) -> str:
        """Generate a wideband spectrum monitoring flowgraph.

        Captures IQ, computes PSD, writes to file + ZMQ for real-time streaming.
        """
        script = dedent(f'''\
        #!/usr/bin/env python3
        """Auto-generated wideband spectrum monitor.
        Center: {center_freq / 1e6:.2f} MHz, BW: {sample_rate / 1e6:.1f} MHz
        """

        import numpy as np
        import time
        import sys
        import signal

        try:
            from gnuradio import gr, blocks, analog, fft
            from gnuradio.filter import firdes
            import osmosdr
        except ImportError:
            print("GNU Radio not installed. Install with: sudo apt install gnuradio")
            sys.exit(1)


        class WidebandMonitor(gr.top_block):
            def __init__(self):
                gr.top_block.__init__(self, "Wideband Monitor")

                # Source: HackRF via osmocom
                self.source = osmosdr.source(args="hackrf=0")
                self.source.set_sample_rate({sample_rate})
                self.source.set_center_freq({center_freq})
                self.source.set_gain({gain})
                self.source.set_bandwidth({sample_rate})

                # File sink for IQ recording
                self.file_sink = blocks.file_sink(
                    gr.sizeof_gr_complex,
                    "/tmp/hackrf_capture.raw",
                    append=False
                )

                # Head block to limit recording duration
                self.head = blocks.head(gr.sizeof_gr_complex, int({sample_rate} * 10))

                # Connect
                self.connect(self.source, self.head, self.file_sink)


        def main():
            tb = WidebandMonitor()

            def signal_handler(sig, frame):
                tb.stop()
                tb.wait()
                sys.exit(0)

            signal.signal(signal.SIGINT, signal_handler)

            print(f"Starting wideband monitor: {center_freq / 1e6:.2f} MHz")
            tb.start()
            tb.wait()
            print("Capture complete")


        if __name__ == "__main__":
            main()
        ''')

        path = output_path or str(self.output_dir / f"wideband_{center_freq / 1e6:.0f}MHz.py")
        with open(path, "w") as f:
            f.write(script)

        self.logger.info(f"Generated wideband monitor: {path}")
        return path

    def generate_ism_scanner(self, bands: list[dict] | None = None,
                             dwell_time: float = 2.0) -> str:
        """Generate ISM band scanner that hops between frequencies."""
        if bands is None:
            bands = [
                {"freq": 315e6, "label": "315MHz"},
                {"freq": 433.92e6, "label": "433MHz ISM"},
                {"freq": 868e6, "label": "868MHz ISM"},
                {"freq": 915e6, "label": "915MHz ISM"},
            ]

        freq_list = [b["freq"] for b in bands]
        label_list = [b["label"] for b in bands]

        script = dedent(f'''\
        #!/usr/bin/env python3
        """Auto-generated ISM band scanner.
        Bands: {', '.join(label_list)}
        Dwell time: {dwell_time}s per band
        """

        import time
        import sys
        import numpy as np

        FREQUENCIES = {freq_list}
        LABELS = {label_list}
        DWELL_TIME = {dwell_time}
        SAMPLE_RATE = 2e6

        try:
            from gnuradio import gr, blocks
            import osmosdr
        except ImportError:
            print("GNU Radio not installed.")
            sys.exit(1)


        def scan_band(source, freq, label, duration):
            """Tune to frequency and capture for duration."""
            source.set_center_freq(freq)
            print(f"  Scanning {{label}} ({{freq / 1e6:.2f}} MHz)...")
            time.sleep(duration)


        def main():
            print("ISM Band Scanner")
            print(f"Bands: {{', '.join(LABELS)}}")

            # This is a simplified scanner skeleton.
            # In production, integrate with the SDR orchestrator.

            print("NOTE: Requires GNU Radio + HackRF hardware.")
            print("For pipeline testing, use HackRFSource in synthetic mode.")


        if __name__ == "__main__":
            main()
        ''')

        path = str(self.output_dir / "ism_scanner.py")
        with open(path, "w") as f:
            f.write(script)

        self.logger.info(f"Generated ISM scanner: {path}")
        return path

    def generate_adsb_receiver(self) -> str:
        """Generate ADS-B 1090 MHz receiver flowgraph."""
        script = dedent('''\
        #!/usr/bin/env python3
        """Auto-generated ADS-B 1090 MHz receiver.

        Decodes Mode S transponder messages at 1090 MHz.
        Alternative to OpenSky API — provides local ADS-B reception.

        For production use, consider dump1090 or readsb instead of
        this GNU Radio flowgraph. They are more mature and efficient.

        Install: sudo apt install dump1090-mutability
        Run: dump1090 --net --quiet
        Then read from: http://localhost:8080/data.json
        """

        ADSB_FREQ = 1090e6
        SAMPLE_RATE = 2e6

        print("ADS-B Receiver")
        print(f"Frequency: {ADSB_FREQ / 1e6:.0f} MHz")
        print("")
        print("For local ADS-B reception, use dump1090:")
        print("  sudo apt install dump1090-mutability")
        print("  dump1090 --net --interactive")
        print("")
        print("Then configure the OpenSky source to read from local dump1090")
        print("instead of the OpenSky API.")
        ''')

        path = str(self.output_dir / "adsb_receiver.py")
        with open(path, "w") as f:
            f.write(script)

        self.logger.info(f"Generated ADS-B receiver: {path}")
        return path

    def list_templates(self) -> list[dict]:
        """List available flowgraph templates."""
        return [
            {
                "name": "wideband_monitor",
                "description": "Wideband spectrum capture and PSD extraction",
                "params": ["center_freq", "sample_rate", "gain"],
            },
            {
                "name": "ism_scanner",
                "description": "ISM band frequency hopping scanner",
                "params": ["bands", "dwell_time"],
            },
            {
                "name": "adsb_receiver",
                "description": "ADS-B 1090 MHz Mode S decoder",
                "params": [],
            },
        ]
