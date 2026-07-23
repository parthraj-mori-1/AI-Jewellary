"""Application configuration using Pydantic Settings."""

from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API Configuration
    app_name: str = "AI Jewelry Design Assistant"
    api_v1_prefix: str = "/api/v1"
    debug: bool = False
    cors_origins: list[str] = Field(default=["http://localhost:5173"])

    # AWS General
    aws_region: str = "us-east-1"
    aws_profile: str = ""
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_session_token: str = ""

    # AWS Cognito
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    cognito_region: str = ""

    # AWS Bedrock - Stability AI Models
    bedrock_region: str = "us-west-2"  # Stability models available here
    bedrock_text_to_image_model: str = "stability.stable-image-ultra-v1:1"
    bedrock_structure_model: str = "stability.stable-image-control-structure-v1:0"
    bedrock_max_retries: int = 3
    bedrock_backoff_base: int = 2
    bedrock_timeout: int = 60  # Stability models take longer

    # AWS S3
    s3_bucket_name: str = ""
    s3_presigned_url_expiry: int = 3600  # 1 hour

    # AWS DynamoDB
    dynamodb_sessions_table: str = "jewelry-design-sessions"
    dynamodb_price_cache_table: str = "jewelry-price-cache"

    # Google Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash-preview-image-generation"
    gemini_timeout: int = 20

    # Spot Price API
    metals_dev_api_key: str = ""
    metals_dev_base_url: str = "https://api.metals.dev/v1"
    metals_live_base_url: str = "https://api.metals.live/v1"
    exchange_rate_base_url: str = "https://api.exchangerate-api.com/v4"
    price_cache_ttl_seconds: int = 300  # 5 minutes
    price_stale_max_hours: int = 24

    # Session
    session_ttl_seconds: int = 86400  # 24 hours
    session_max_items: int = 50
    session_max_branches_per_parent: int = 10

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }


def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
