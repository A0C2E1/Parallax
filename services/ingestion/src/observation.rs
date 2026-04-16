use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// Source type enum — mirrors the PostgreSQL `source_type_enum` and the
/// Python `SourceType` exactly so all layers share the same data contract.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum SourceType {
    RfFlipper,
    WifiCsi,
    HistoricalConflict,
    IssEphemeris,
    SdrHackrf,
    SdrKraken,
    ApiAcled,
    ApiGdelt,
    ApiFirms,
    ApiAdsb,
    ApiAis,
    ApiGpsJamming,
    ApiRadiation,
    ApiNoaa,
    ApiExternal,
}

impl SourceType {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::RfFlipper => "rf_flipper",
            Self::WifiCsi => "wifi_csi",
            Self::HistoricalConflict => "historical_conflict",
            Self::IssEphemeris => "iss_ephemeris",
            Self::SdrHackrf => "sdr_hackrf",
            Self::SdrKraken => "sdr_kraken",
            Self::ApiAcled => "api_acled",
            Self::ApiGdelt => "api_gdelt",
            Self::ApiFirms => "api_firms",
            Self::ApiAdsb => "api_adsb",
            Self::ApiAis => "api_ais",
            Self::ApiGpsJamming => "api_gps_jamming",
            Self::ApiRadiation => "api_radiation",
            Self::ApiNoaa => "api_noaa",
            Self::ApiExternal => "api_external",
        }
    }
}

/// Observation record — the universal data unit across the entire system.
/// Every sensor reading, API fetch, or historical record is normalized
/// into this struct before storage and downstream processing.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Observation {
    pub observation_id: Uuid,
    pub source_type: SourceType,
    pub source_name: String,
    pub timestamp_start: DateTime<Utc>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub timestamp_end: Option<DateTime<Utc>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub lat: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub lon: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub altitude_m: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub raw_payload_ref: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub signal_summary: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confidence_raw: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub metadata: Option<serde_json::Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub sweep_id: Option<String>,
}

impl Observation {
    /// Create a new observation with a fresh UUID and the given source info.
    pub fn new(source_type: SourceType, source_name: impl Into<String>) -> Self {
        Self {
            observation_id: Uuid::new_v4(),
            source_type,
            source_name: source_name.into(),
            timestamp_start: Utc::now(),
            timestamp_end: None,
            lat: None,
            lon: None,
            altitude_m: None,
            raw_payload_ref: None,
            signal_summary: None,
            confidence_raw: None,
            metadata: None,
            sweep_id: None,
        }
    }
}
