use crate::error::{IngestionError, Result};

#[derive(Debug, Clone)]
pub struct AppConfig {
    /// UDP port for ESP32-S3 CSI data reception.
    pub udp_port: u16,

    /// Serial device path for Flipper Zero (e.g., /dev/ttyACM0).
    /// None means Flipper is not connected — skip serial listener.
    pub serial_device: Option<String>,

    /// Serial baud rate for Flipper Zero communication.
    pub serial_baud: u32,

    /// TCP port for the control/health-check server.
    pub control_port: u16,

    /// Redis connection URL.
    pub redis_url: String,

    /// PostgreSQL connection URL.
    pub database_url: String,

    /// Unique identifier for this ingestion node.
    pub node_id: String,
}

impl AppConfig {
    /// Load configuration from environment variables.
    /// Falls back to sensible defaults for development.
    pub fn from_env() -> Result<Self> {
        dotenvy::dotenv().ok(); // .env file is optional

        Ok(Self {
            udp_port: parse_env("UDP_PORT", 5005)?,
            serial_device: std::env::var("SERIAL_DEVICE").ok().filter(|s| !s.is_empty()),
            serial_baud: parse_env("SERIAL_BAUD", 115200)?,
            control_port: parse_env("CONTROL_PORT", 5006)?,
            redis_url: std::env::var("REDIS_URL")
                .unwrap_or_else(|_| "redis://10.0.20.3:6379/0".to_string()),
            database_url: std::env::var("DATABASE_URL")
                .unwrap_or_else(|_| "postgresql://orbital:orbital@10.0.20.3:5432/orbital_sigint".to_string()),
            node_id: std::env::var("NODE_ID")
                .unwrap_or_else(|_| "nexus-master".to_string()),
        })
    }
}

fn parse_env<T: std::str::FromStr>(key: &str, default: T) -> Result<T> {
    match std::env::var(key) {
        Ok(val) => val
            .parse()
            .map_err(|_| IngestionError::Config(format!("invalid value for {key}: {val}"))),
        Err(_) => Ok(default),
    }
}
