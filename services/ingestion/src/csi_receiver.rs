//! UDP receiver for ESP32-S3 Wi-Fi CSI data.
//!
//! Packet format (from ESP32 firmware):
//!
//! | Offset | Size   | Field                              |
//! |--------|--------|------------------------------------|
//! | 0      | 4      | Magic `0x43534930` ("CSI0"), LE    |
//! | 4      | 32     | Node ID (null-terminated UTF-8)    |
//! | 36     | 8      | Timestamp (µs since epoch), LE     |
//! | 44     | 2      | Num subcarriers (u16 LE)           |
//! | 46     | N×4    | Amplitude array (f32 LE each)      |
//! |        | N×4    | Phase array (f32 LE each)          |
//! |        | 4      | RSSI (i32 LE)                      |
//! |        | 4      | Noise floor (i32 LE)               |

use bytes::Buf;
use chrono::{DateTime, Utc};
use serde_json::json;
use tokio::net::UdpSocket;
use tracing::{debug, error, info, warn};
use uuid::Uuid;

use crate::error::IngestionError;
use crate::observation::{Observation, SourceType};
use crate::publisher::ObservationPublisher;

const CSI_MAGIC: u32 = 0x4353_4930;
const MIN_PACKET_SIZE: usize = 4 + 32 + 8 + 2 + 4; // magic+id+ts+nsub+crc_or_rssi
const MAX_PACKET_SIZE: usize = 4096;

pub struct CsiReceiver {
    port: u16,
    publisher: ObservationPublisher,
    packets_received: u64,
    packets_malformed: u64,
}

impl CsiReceiver {
    pub fn new(port: u16, publisher: ObservationPublisher) -> Self {
        Self {
            port,
            publisher,
            packets_received: 0,
            packets_malformed: 0,
        }
    }

    pub async fn listen(&mut self) -> Result<(), IngestionError> {
        let addr = format!("0.0.0.0:{}", self.port);
        let socket = UdpSocket::bind(&addr).await?;
        info!(addr = %addr, "CSI UDP receiver listening");

        let mut buf = vec![0u8; MAX_PACKET_SIZE];

        loop {
            match socket.recv_from(&mut buf).await {
                Ok((len, src)) => {
                    self.packets_received += 1;

                    if len < MIN_PACKET_SIZE || len > MAX_PACKET_SIZE {
                        self.packets_malformed += 1;
                        debug!(len, src = %src, "Bad CSI packet length");
                        continue;
                    }

                    match self.parse_packet(&buf[..len]) {
                        Ok(obs) => {
                            if let Err(e) = self
                                .publisher
                                .publish_and_store("observations:wifi_csi", &obs)
                                .await
                            {
                                warn!(error = %e, "CSI publish failed");
                                self.publisher.record_error();
                            }
                        }
                        Err(e) => {
                            self.packets_malformed += 1;
                            debug!(error = %e, src = %src, "CSI parse error");
                        }
                    }

                    if self.packets_received % 1000 == 0 {
                        info!(
                            received = self.packets_received,
                            malformed = self.packets_malformed,
                            "CSI stats"
                        );
                    }
                }
                Err(e) => error!(error = %e, "UDP recv error"),
            }
        }
    }

    fn parse_packet(&self, data: &[u8]) -> Result<Observation, IngestionError> {
        let mut cur = &data[..];

        // Magic
        if cur.remaining() < 4 {
            return Err(IngestionError::Parse("too short for magic".into()));
        }
        let magic = cur.get_u32_le();
        if magic != CSI_MAGIC {
            return Err(IngestionError::Parse(format!("bad magic 0x{magic:08X}")));
        }

        // Node ID
        if cur.remaining() < 32 {
            return Err(IngestionError::Parse("too short for node_id".into()));
        }
        let id_bytes = &cur[..32];
        cur.advance(32);
        let node_id = std::str::from_utf8(
            &id_bytes[..id_bytes.iter().position(|&b| b == 0).unwrap_or(32)],
        )
        .unwrap_or("unknown")
        .to_string();

        // Timestamp
        if cur.remaining() < 8 {
            return Err(IngestionError::Parse("too short for timestamp".into()));
        }
        let ts_us = cur.get_u64_le();
        let timestamp =
            DateTime::from_timestamp_micros(ts_us as i64).unwrap_or_else(Utc::now);

        // Subcarriers
        if cur.remaining() < 2 {
            return Err(IngestionError::Parse("too short for nsub".into()));
        }
        let nsub = cur.get_u16_le() as usize;
        if nsub == 0 || nsub > 256 {
            return Err(IngestionError::Parse(format!("bad nsub {nsub}")));
        }

        // Amplitudes + phases
        let needed = nsub * 4 * 2;
        if cur.remaining() < needed {
            return Err(IngestionError::Parse("too short for CSI arrays".into()));
        }

        let mut amps = Vec::with_capacity(nsub);
        for _ in 0..nsub {
            amps.push(cur.get_f32_le());
        }
        let mut _phases = Vec::with_capacity(nsub);
        for _ in 0..nsub {
            _phases.push(cur.get_f32_le());
        }

        // RSSI + noise
        let rssi = if cur.remaining() >= 4 { cur.get_i32_le() } else { -70 };
        let noise = if cur.remaining() >= 4 { cur.get_i32_le() } else { -90 };

        let mean_amp: f32 = amps.iter().sum::<f32>() / amps.len() as f32;
        let amp_var: f32 = amps
            .iter()
            .map(|a| (a - mean_amp).powi(2))
            .sum::<f32>()
            / amps.len() as f32;

        Ok(Observation {
            observation_id: Uuid::new_v4(),
            source_type: SourceType::WifiCsi,
            source_name: format!("esp32_csi_{node_id}"),
            timestamp_start: timestamp,
            timestamp_end: None,
            lat: None,
            lon: None,
            altitude_m: None,
            raw_payload_ref: None,
            signal_summary: Some(json!({
                "node_id": node_id,
                "num_subcarriers": nsub,
                "mean_amplitude": mean_amp,
                "amplitude_variance": amp_var,
                "rssi": rssi,
                "noise_floor": noise,
                "snr_db": rssi - noise,
            })),
            confidence_raw: Some(0.7),
            metadata: Some(json!({"packet_size": data.len()})),
            sweep_id: None,
        })
    }
}
