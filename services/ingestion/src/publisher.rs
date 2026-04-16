//! Redis pub/sub publisher for forwarding observations downstream.

use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;

use redis::aio::MultiplexedConnection;
use redis::AsyncCommands;
use tokio::sync::Mutex;
use tracing::{debug, warn};

use crate::observation::Observation;

/// Shared, cloneable publisher that pushes observations to Redis.
#[derive(Clone)]
pub struct ObservationPublisher {
    conn: Arc<Mutex<MultiplexedConnection>>,
    published: Arc<AtomicU64>,
    errors: Arc<AtomicU64>,
}

impl ObservationPublisher {
    pub async fn new(redis_url: &str) -> Result<Self, redis::RedisError> {
        let client = redis::Client::open(redis_url)?;
        let conn = client.get_multiplexed_async_connection().await?;
        Ok(Self {
            conn: Arc::new(Mutex::new(conn)),
            published: Arc::new(AtomicU64::new(0)),
            errors: Arc::new(AtomicU64::new(0)),
        })
    }

    /// Publish to a pub/sub channel AND push to a Redis list for batch
    /// processing. The list is capped at 10 000 entries per source type.
    pub async fn publish_and_store(
        &self,
        channel: &str,
        observation: &Observation,
    ) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        let json = serde_json::to_string(observation)?;
        let mut conn = self.conn.lock().await;

        // Real-time pub/sub
        conn.publish::<_, _, ()>(channel, &json).await?;

        // Batch queue
        let queue = format!("observations:queue:{}", observation.source_type.as_str());
        conn.lpush::<_, _, ()>(&queue, &json).await?;
        conn.ltrim::<_, ()>(&queue, 0, 9999).await?;

        self.published.fetch_add(1, Ordering::Relaxed);
        debug!(channel, obs_id = %observation.observation_id, "Published");
        Ok(())
    }

    /// Return `(published, errors)` counters.
    pub fn stats(&self) -> (u64, u64) {
        (
            self.published.load(Ordering::Relaxed),
            self.errors.load(Ordering::Relaxed),
        )
    }

    pub fn record_error(&self) {
        self.errors.fetch_add(1, Ordering::Relaxed);
    }
}
