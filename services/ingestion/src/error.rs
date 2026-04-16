use thiserror::Error;

#[derive(Error, Debug)]
pub enum IngestionError {
    #[error("Parse error: {0}")]
    Parse(String),

    #[error("IO error: {0}")]
    Io(String),

    #[error("Redis error: {0}")]
    Redis(#[from] redis::RedisError),

    #[error("Config error: {0}")]
    Config(String),

    #[error("Serialization error: {0}")]
    Serialization(#[from] serde_json::Error),
}

impl From<std::io::Error> for IngestionError {
    fn from(e: std::io::Error) -> Self {
        IngestionError::Io(e.to_string())
    }
}

pub type Result<T> = std::result::Result<T, IngestionError>;
