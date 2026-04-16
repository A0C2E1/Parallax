//! TCP health / control server.
//!
//! Accepts simple text commands: `health`, `ping`, `stats`.

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpListener;
use tracing::{debug, error};

use crate::publisher::ObservationPublisher;

pub async fn run_health_server(
    port: u16,
    publisher: ObservationPublisher,
) -> Result<(), Box<dyn std::error::Error>> {
    let listener = TcpListener::bind(format!("0.0.0.0:{}", port)).await?;

    loop {
        let (mut socket, _addr) = listener.accept().await?;
        let pub_clone = publisher.clone();

        tokio::spawn(async move {
            let mut buf = [0u8; 256];
            let n = match socket.read(&mut buf).await {
                Ok(0) | Err(_) => return,
                Ok(n) => n,
            };

            let cmd = String::from_utf8_lossy(&buf[..n]).trim().to_lowercase();

            let (published, errors) = pub_clone.stats();

            let response = match cmd.as_str() {
                "health" | "ping" => format!("OK published={} errors={}\n", published, errors),
                "stats" => format!(
                    "{{\"published\":{},\"errors\":{}}}\n",
                    published, errors,
                ),
                _ => "UNKNOWN_COMMAND\n".to_string(),
            };

            if let Err(e) = socket.write_all(response.as_bytes()).await {
                debug!(error = %e, "Health response write failed");
            }
        });
    }
}
