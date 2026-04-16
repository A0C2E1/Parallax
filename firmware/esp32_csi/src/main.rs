//! ESP32-S3 WiFi CSI Collection Firmware for Orbital SIGINT Systems.
//!
//! Collects WiFi Channel State Information on 2.4 GHz (HT40, up to 56
//! subcarriers), applies on-device preprocessing (Hampel filter, phase
//! sanitisation), and transmits structured binary packets via UDP to the
//! ingestion service on nexus-master.
//!
//! Target: ESP32-S3 DevKit (×4 nodes: esp32-csi-01 … esp32-csi-04)
//! Protocol: Custom binary over UDP to port 5005
//!
//! ## Building
//!
//! ```bash
//! # Install esp-rs toolchain first:
//! #   cargo install espup && espup install
//! #   . $HOME/export-esp.sh
//! cargo build --target xtensa-esp32s3-espidf --release
//! espflash flash target/xtensa-esp32s3-espidf/release/orbital-csi-firmware
//! ```

use std::net::UdpSocket;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use log::*;

// ---------------------------------------------------------------------------
// Per-node configuration — change before flashing each board
// ---------------------------------------------------------------------------

const NODE_ID: &str = "esp32-csi-01"; // 01, 02, 03, 04
const INGESTION_HOST: &str = "10.0.20.3"; // nexus-master
const INGESTION_PORT: u16 = 5005;
const WIFI_SSID: &str = "OrbitalSIGINT";
const WIFI_PASS: &str = "your_wifi_password";
const CSI_CHANNEL: u8 = 6;
const SEND_INTERVAL_MS: u64 = 100; // 10 Hz

const CSI_MAGIC: u32 = 0x4353_4930; // "CSI0"

// ---------------------------------------------------------------------------
// Entry point
// ---------------------------------------------------------------------------

fn main() -> anyhow::Result<()> {
    esp_idf_svc::sys::link_patches();
    esp_idf_svc::log::EspLogger::initialize_default();

    info!("=== Orbital SIGINT CSI Firmware ===");
    info!("Node: {NODE_ID}");
    info!("Target: {INGESTION_HOST}:{INGESTION_PORT}");
    info!("Channel: {CSI_CHANNEL}");

    let _wifi = connect_wifi()?;
    info!("WiFi connected");

    let socket = UdpSocket::bind("0.0.0.0:0")?;
    let target = format!("{INGESTION_HOST}:{INGESTION_PORT}");
    info!("UDP socket ready → {target}");

    // NOTE: production firmware registers esp_wifi_set_csi_rx_cb() here.
    // This scaffold uses a synthetic frame generator for pipeline testing.

    info!("CSI collection loop starting ({}ms interval)", SEND_INTERVAL_MS);

    loop {
        let raw = collect_csi_frame();
        let processed = preprocess_csi(&raw);
        let packet = build_packet(NODE_ID, &processed);

        match socket.send_to(&packet, &target) {
            Ok(n) => debug!("Sent {n} bytes"),
            Err(e) => warn!("UDP send error: {e}"),
        }

        std::thread::sleep(Duration::from_millis(SEND_INTERVAL_MS));
    }
}

// ---------------------------------------------------------------------------
// WiFi
// ---------------------------------------------------------------------------

fn connect_wifi() -> anyhow::Result<esp_idf_svc::wifi::EspWifi<'static>> {
    use embedded_svc::wifi::*;
    use esp_idf_svc::eventloop::EspSystemEventLoop;
    use esp_idf_svc::nvs::EspDefaultNvsPartition;
    use esp_idf_svc::wifi::*;

    let sys_loop = EspSystemEventLoop::take()?;
    let nvs = EspDefaultNvsPartition::take()?;

    let mut wifi = EspWifi::new(
        unsafe { esp_idf_hal::modem::Modem::new() }.into(),
        sys_loop.clone(),
        Some(nvs),
    )?;

    wifi.set_configuration(&Configuration::Client(ClientConfiguration {
        ssid: WIFI_SSID.try_into().unwrap(),
        password: WIFI_PASS.try_into().unwrap(),
        channel: Some(CSI_CHANNEL),
        ..Default::default()
    }))?;

    wifi.start()?;
    wifi.connect()?;

    while !wifi.is_connected()? {
        std::thread::sleep(Duration::from_millis(100));
    }

    info!("IP: {:?}", wifi.sta_netif().get_ip_info()?);
    Ok(wifi)
}

// ---------------------------------------------------------------------------
// CSI frame types
// ---------------------------------------------------------------------------

struct CsiFrame {
    num_subcarriers: u16,
    amplitudes: Vec<f32>,
    phases: Vec<f32>,
    rssi: i32,
    noise_floor: i32,
}

// ---------------------------------------------------------------------------
// CSI collection (synthetic for scaffold — replace with real callback)
// ---------------------------------------------------------------------------

fn collect_csi_frame() -> CsiFrame {
    // TODO: Wire up esp_wifi_set_csi_rx_cb() via unsafe FFI.
    // The callback populates a ring buffer; this function drains it.
    let n = 56u16;
    CsiFrame {
        num_subcarriers: n,
        amplitudes: (0..n).map(|i| 20.0 + i as f32 * 0.5).collect(),
        phases: (0..n)
            .map(|i| (i as f32 * 0.1) % std::f32::consts::TAU)
            .collect(),
        rssi: -45,
        noise_floor: -90,
    }
}

// ---------------------------------------------------------------------------
// On-device preprocessing
// ---------------------------------------------------------------------------

fn preprocess_csi(frame: &CsiFrame) -> CsiFrame {
    CsiFrame {
        num_subcarriers: frame.num_subcarriers,
        amplitudes: hampel_filter(&frame.amplitudes, 3, 3.0),
        phases: sanitize_phase(&frame.phases),
        rssi: frame.rssi,
        noise_floor: frame.noise_floor,
    }
}

/// Hampel filter — replaces outliers with the local median.
///
/// For each sample, computes the median and MAD (median absolute deviation)
/// within a symmetric window. Samples deviating by more than
/// `threshold × MAD` are replaced.
fn hampel_filter(data: &[f32], half_window: usize, threshold: f32) -> Vec<f32> {
    let mut out = data.to_vec();
    let n = data.len();

    for i in 0..n {
        let lo = i.saturating_sub(half_window);
        let hi = (i + half_window + 1).min(n);

        let mut window: Vec<f32> = data[lo..hi].to_vec();
        window.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let median = window[window.len() / 2];

        let mut devs: Vec<f32> = window.iter().map(|x| (x - median).abs()).collect();
        devs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mad = devs[devs.len() / 2] * 1.4826; // scale factor for Gaussian

        if mad > 0.001 && (data[i] - median).abs() > threshold * mad {
            out[i] = median;
        }
    }
    out
}

/// Phase sanitisation — unwrap ±π jumps for a continuous phase curve.
fn sanitize_phase(phases: &[f32]) -> Vec<f32> {
    let mut out = phases.to_vec();
    for i in 1..out.len() {
        let diff = out[i] - out[i - 1];
        if diff > std::f32::consts::PI {
            out[i] -= std::f32::consts::TAU;
        } else if diff < -std::f32::consts::PI {
            out[i] += std::f32::consts::TAU;
        }
    }
    out
}

// ---------------------------------------------------------------------------
// Packet construction (matches ingestion service parser exactly)
// ---------------------------------------------------------------------------

fn build_packet(node_id: &str, frame: &CsiFrame) -> Vec<u8> {
    let nsub = frame.num_subcarriers as usize;
    let cap = 4 + 32 + 8 + 2 + nsub * 4 * 2 + 4 + 4 + 4;
    let mut pkt = Vec::with_capacity(cap);

    // Magic (4 bytes LE)
    pkt.extend_from_slice(&CSI_MAGIC.to_le_bytes());

    // Node ID (32 bytes, null-padded)
    let mut id = [0u8; 32];
    let src = node_id.as_bytes();
    id[..src.len().min(31)].copy_from_slice(&src[..src.len().min(31)]);
    pkt.extend_from_slice(&id);

    // Timestamp (µs since epoch, 8 bytes LE)
    let ts_us = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_micros() as u64;
    pkt.extend_from_slice(&ts_us.to_le_bytes());

    // Num subcarriers (2 bytes LE)
    pkt.extend_from_slice(&frame.num_subcarriers.to_le_bytes());

    // Amplitude array (f32 LE × N)
    for amp in &frame.amplitudes {
        pkt.extend_from_slice(&amp.to_le_bytes());
    }

    // Phase array (f32 LE × N)
    for phase in &frame.phases {
        pkt.extend_from_slice(&phase.to_le_bytes());
    }

    // RSSI (i32 LE)
    pkt.extend_from_slice(&frame.rssi.to_le_bytes());

    // Noise floor (i32 LE)
    pkt.extend_from_slice(&frame.noise_floor.to_le_bytes());

    // CRC32 placeholder (production: use crc32fast)
    pkt.extend_from_slice(&0u32.to_le_bytes());

    pkt
}
