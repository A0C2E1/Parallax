# Source Types

All 15 data source types ingested by the platform, with schema details and scoring methods.

## Source Type Enum

| Value | Category | Domain | Auth | Status |
|-------|----------|--------|------|--------|
| `api_acled` | API | Armed conflict | API key + email | Implemented |
| `api_gdelt` | API | News/media | None | Implemented |
| `api_firms` | API | Satellite thermal | MAP key | Implemented |
| `api_adsb` | API | Aviation (ADS-B) | Optional | Implemented |
| `iss_ephemeris` | Orbital | ISS position | None | Implemented |
| `api_ais` | API | Maritime AIS | API key | Implemented |
| `api_radiation` | API | Radiation | None | Implemented |
| `api_noaa` | API | Seismic/weather | None | Implemented |
| `api_gps_jamming` | Derived | RF interference | From ADS-B | Implemented |
| `rf_flipper` | Sensor | Sub-GHz RF | Hardware | Implemented |
| `wifi_csi` | Sensor | WiFi sensing | Hardware | Implemented |
| `sdr_hackrf` | Sensor | Broadband SDR | Hardware | Synthetic mode |
| `sdr_kraken` | Sensor | Direction finding | Hardware | Synthetic mode |
| `historical_conflict` | Batch | Ground truth | File upload | Implemented |
| `api_external` | API | Configurable | Varies | Stub |

---

## API Sources

### ACLED (`api_acled`)

Armed Conflict Location & Event Data. Provides geocoded conflict events with actor information.

**Module:** `services/sources/acled.py`
**API:** REST v3, `https://api.acleddata.com/acled/read`
**Auth:** API key + email (register at acleddata.com)

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `event_type` | string | Battles, Explosions/Remote violence, etc. |
| `sub_event_type` | string | Shelling, Air/drone strike, etc. |
| `actor1`, `actor2` | string | Conflict actors |
| `fatalities` | int | Reported fatalities |
| `country` | string | Country name |
| `source` | string | Reporting source |

**Confidence scoring:** Based on geographic precision (1-3) and source scale (international > national > subnational).

---

### GDELT (`api_gdelt`)

Global Database of Events, Language, and Tone. News/media event extraction.

**Module:** `services/sources/gdelt.py`
**API:** REST 2.0, `https://api.gdeltproject.org/api/v2/geo/geo`
**Auth:** None

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `domain` | string | Source domain |
| `tone` | float | Average tone (-100 to +100) |
| `event_code` | string | CAMEO event code |
| `goldstein_scale` | float | Goldstein conflict-cooperation scale |

---

### NASA FIRMS (`api_firms`)

Fire Information for Resource Management System. Satellite thermal detections.

**Module:** `services/sources/firms.py`
**API:** REST, `https://firms.modaps.eosdis.nasa.gov/api/area/csv`
**Auth:** MAP key (register at FIRMS)

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `fire_radiative_power_MW` | float | FRP in megawatts |
| `brightness_ti4_K` | float | Brightness temperature |
| `confidence` | string | low/nominal/high |
| `daynight` | string | D or N |
| `satellite` | string | MODIS, VIIRS, etc. |

**Confidence scoring:** Based on FIRMS confidence level and FRP magnitude.

---

### OpenSky ADS-B (`api_adsb`)

Automatic Dependent Surveillance-Broadcast flight tracking.

**Module:** `services/sources/opensky.py`
**API:** REST, `https://opensky-network.org/api/states/all`
**Auth:** Optional (anonymous with rate limits)

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `callsign` | string | Aircraft callsign |
| `origin_country` | string | Registration country |
| `baro_altitude_m` | float | Barometric altitude |
| `velocity_m_s` | float | Ground speed |
| `on_ground` | bool | On ground flag |
| `squawk` | string | Transponder squawk code |

---

### CelesTrak (`iss_ephemeris`)

ISS orbital position from Two-Line Element sets with SGP4 propagation.

**Module:** `services/sources/celestrak.py`
**API:** TLE fetch from `celestrak.org/NORAD/elements/`
**Auth:** None

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `object_name` | string | Satellite name (ISS) |
| `altitude_km` | float | Orbital altitude |
| `velocity_km_s` | float | Orbital velocity |
| `tle_epoch` | string | TLE epoch time |

---

## Local Sensors

### WiFi CSI (`wifi_csi`)

ESP32-S3 802.11n/ac channel state information for indoor sensing.

**Module:** `services/sources/` (via Rust ingestion + Redis)
**Interface:** UDP binary packets to port 5005
**Hardware:** 4x ESP32-S3 DevKitC

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `node_id` | string | ESP32 identifier |
| `rssi_dbm` | float | Received signal strength |
| `subcarrier_count` | int | Number of CSI subcarriers |
| `amplitude_mean` | float | Mean CSI amplitude |
| `phase_variance` | float | CSI phase variance |

---

### Flipper Zero RF (`rf_flipper`)

Sub-GHz RF signal capture at 433 MHz ISM band.

**Module:** `services/sources/` (via Rust ingestion + Redis)
**Interface:** USB serial (KISS protocol)
**Hardware:** Flipper Zero

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `frequency_hz` | float | Capture frequency |
| `modulation` | string | Detected modulation type |
| `signal_strength_dbm` | float | Signal power |
| `protocol` | string | Detected protocol (if decodable) |

---

### HackRF One SDR (`sdr_hackrf`)

Broadband SDR capture with feature extraction and SigMF archival.

**Module:** `services/sources/hackrf.py`
**Interface:** `hackrf_transfer` CLI or SoapySDR
**Hardware:** HackRF One (1 MHz - 6 GHz)

**Signal summary fields:**

| Field | Type | Description |
|-------|------|-------------|
| `center_frequency_hz` | float | Capture center frequency |
| `signals_detected` | int | Number of signals above threshold |
| `peak_power_dbm` | float | Peak PSD value |
| `snr_db` | float | Signal-to-noise ratio |
| `noise_floor_dbm` | float | Estimated noise floor |
| `spectral_flatness` | float | 0 (tonal) to 1 (noise-like) |

---

### KrakenSDR (`sdr_kraken`)

5-channel coherent SDR for direction-of-arrival estimation.

**Module:** `services/sources/kraken.py`
**Interface:** HTTP API to KrakenSDR DoA application
**Hardware:** KrakenSDR (24 MHz - 1.7 GHz)

**Signal summary fields (bearing):**

| Field | Type | Description |
|-------|------|-------------|
| `observation_type` | string | "bearing" or "triangulation" |
| `bearing_deg` | float | True bearing (0-360) |
| `frequency_hz` | float | Target frequency |
| `algorithm` | string | MUSIC, ESPRIT, or Bartlett |

**Signal summary fields (triangulation):**

| Field | Type | Description |
|-------|------|-------------|
| `observation_type` | string | "triangulation" |
| `n_bearings` | int | Number of bearing lines |
| `error_km` | float | Estimated position error |
