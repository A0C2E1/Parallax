//! Serial receiver for Flipper Zero Sub-GHz bridge (KISS framing).
//!
//! The Flipper bridge (`firmware/flipper_bridge/`) sends JSON payloads
//! wrapped in KISS frames over USB serial at 115 200 baud.

use chrono::Utc;
use serde_json::json;
use tokio::io::{AsyncReadExt, BufReader};
use tracing::{debug, error, info, warn};
use uuid::Uuid;

use crate::error::IngestionError;
use crate::observation::{Observation, SourceType};
use crate::publisher::ObservationPublisher;

const KISS_FEND: u8 = 0xC0;
const KISS_FESC: u8 = 0xDB;
const KISS_TFEND: u8 = 0xDC;
const KISS_TFESC: u8 = 0xDD;
const MAX_FRAME: usize = 2048;
const RETRY_DELAY_SECS: u64 = 5;

pub struct FlipperReceiver {
    device: String,
    baud: u32,
    publisher: ObservationPublisher,
    frames_received: u64,
    frames_malformed: u64,
}

impl FlipperReceiver {
    pub fn new(device: &str, baud: u32, publisher: ObservationPublisher) -> Self {
        Self {
            device: device.to_string(),
            baud,
            publisher,
            frames_received: 0,
            frames_malformed: 0,
        }
    }

    /// Main loop — reconnects automatically on serial errors.
    pub async fn listen(&mut self) -> Result<(), IngestionError> {
        loop {
            match self.run_serial().await {
                Ok(()) => info!("Flipper serial closed cleanly"),
                Err(e) => {
                    warn!(
                        error = %e,
                        device = %self.device,
                        "Flipper serial error — retry in {RETRY_DELAY_SECS}s"
                    );
                    tokio::time::sleep(std::time::Duration::from_secs(RETRY_DELAY_SECS)).await;
                }
            }
        }
    }

    async fn run_serial(&mut self) -> Result<(), IngestionError> {
        // Open as a raw file — on Linux serial devices are file descriptors
        let file = tokio::fs::File::open(&self.device).await?;
        info!(device = %self.device, baud = self.baud, "Flipper serial opened");

        let mut reader = BufReader::new(file);
        let mut frame = Vec::with_capacity(MAX_FRAME);
        let mut in_frame = false;
        let mut escaped = false;
        let mut byte = [0u8; 1];

        loop {
            reader.read_exact(&mut byte).await?;
            let b = byte[0];

            if escaped {
                escaped = false;
                match b {
                    KISS_TFEND => frame.push(KISS_FEND),
                    KISS_TFESC => frame.push(KISS_FESC),
                    _ => frame.push(b),
                }
                continue;
            }

            match b {
                KISS_FEND => {
                    if in_frame && !frame.is_empty() {
                        self.frames_received += 1;
                        match self.parse_frame(&frame) {
                            Ok(obs) => {
                                if let Err(e) = self
                                    .publisher
                                    .publish_and_store("observations:rf_flipper", &obs)
                                    .await
                                {
                                    warn!(error = %e, "Flipper publish failed");
                                    self.publisher.record_error();
                                }
                            }
                            Err(e) => {
                                self.frames_malformed += 1;
                                debug!(error = %e, "Flipper parse error");
                            }
                        }
                        frame.clear();
                    }
                    in_frame = true;
                }
                KISS_FESC => escaped = true,
                _ => {
                    if in_frame {
                        if frame.len() < MAX_FRAME {
                            frame.push(b);
                        } else {
                            frame.clear();
                            in_frame = false;
                            self.frames_malformed += 1;
                        }
                    }
                }
            }
        }
    }

    fn parse_frame(&self, data: &[u8]) -> Result<Observation, IngestionError> {
        if data.is_empty() {
            return Err(IngestionError::Parse("empty frame".into()));
        }

        // KISS command nibble — 0x00 = data
        if data[0] & 0x0F != 0x00 {
            return Err(IngestionError::Parse(format!(
                "non-data KISS cmd: {}",
                data[0] & 0x0F
            )));
        }

        let payload = &data[1..];
        let json_str = std::str::from_utf8(payload)
            .map_err(|_| IngestionError::Parse("non-UTF8 payload".into()))?;

        let v: serde_json::Value = serde_json::from_str(json_str)
            .map_err(|e| IngestionError::Parse(format!("JSON: {e}")))?;

        let freq = v.get("freq_hz").and_then(|x| x.as_u64()).unwrap_or(0);
        let rssi = v.get("rssi_dbm").and_then(|x| x.as_i64()).unwrap_or(-100);
        let modulation = v
            .get("modulation")
            .and_then(|x| x.as_str())
            .unwrap_or("unknown");
        let lat = v.get("gps_lat").and_then(|x| x.as_f64());
        let lon = v.get("gps_lon").and_then(|x| x.as_f64());

        Ok(Observation {
            observation_id: Uuid::new_v4(),
            source_type: SourceType::RfFlipper,
            source_name: "flipper_zero_01".into(),
            timestamp_start: Utc::now(),
            timestamp_end: None,
            lat,
            lon,
            altitude_m: None,
            raw_payload_ref: None,
            signal_summary: Some(json!({
                "frequency_hz": freq,
                "signal_strength_dbm": rssi,
                "modulation": modulation,
                "snr_db": rssi + 100,
            })),
            confidence_raw: Some(0.6),
            metadata: Some(json!({"frame_size": data.len()})),
            sweep_id: None,
        })
    }
}
