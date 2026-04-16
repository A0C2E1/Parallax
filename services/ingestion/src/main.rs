use tracing::{error, info, warn};
use tracing_subscriber::EnvFilter;

use orbital_ingestion::config::AppConfig;
use orbital_ingestion::csi_receiver::CsiReceiver;
use orbital_ingestion::flipper_receiver::FlipperReceiver;
use orbital_ingestion::health;
use orbital_ingestion::publisher::ObservationPublisher;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    // Structured JSON logging with env filter
    tracing_subscriber::fmt()
        .with_env_filter(
            EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| EnvFilter::new("orbital_ingestion=info")),
        )
        .json()
        .flatten_event(true)
        .init();

    info!("=== Orbital SIGINT Ingestion Service starting ===");

    let config = AppConfig::from_env().map_err(|e| {
        error!(error = %e, "Configuration error");
        e
    })?;

    info!(
        node_id = %config.node_id,
        udp_port = config.udp_port,
        control_port = config.control_port,
        serial_device = ?config.serial_device,
        "Configuration loaded"
    );

    // Redis publisher (shared across all receivers)
    let publisher = ObservationPublisher::new(&config.redis_url).await?;
    info!("Redis publisher connected");

    let pub_csi = publisher.clone();
    let pub_health = publisher.clone();

    // CSI UDP receiver
    let csi_handle = tokio::spawn(async move {
        let mut rx = CsiReceiver::new(config.udp_port, pub_csi);
        if let Err(e) = rx.listen().await {
            error!(error = %e, "CSI receiver exited");
        }
    });
    info!(port = config.udp_port, "CSI UDP receiver started");

    // Flipper serial receiver (optional)
    let flipper_handle = if let Some(ref device) = config.serial_device {
        let dev = device.clone();
        let baud = config.serial_baud;
        let pub_flip = publisher.clone();
        Some(tokio::spawn(async move {
            let mut rx = FlipperReceiver::new(&dev, baud, pub_flip);
            if let Err(e) = rx.listen().await {
                warn!(error = %e, "Flipper receiver exited");
            }
        }))
    } else {
        warn!("No SERIAL_DEVICE — Flipper receiver disabled");
        None
    };

    // Health / control TCP server
    let control_port = config.control_port;
    let health_handle = tokio::spawn(async move {
        if let Err(e) = health::run_health_server(control_port, pub_health).await {
            error!(error = %e, "Health server exited");
        }
    });
    info!(port = control_port, "Health/control server started");

    info!("=== Ingestion service ready ===");

    // Shutdown on Ctrl-C
    tokio::signal::ctrl_c().await?;
    info!("Shutdown signal received");

    csi_handle.abort();
    if let Some(h) = flipper_handle {
        h.abort();
    }
    health_handle.abort();

    info!("=== Ingestion service stopped ===");
    Ok(())
}
