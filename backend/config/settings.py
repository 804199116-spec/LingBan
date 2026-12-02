from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):

    # 数据库配置
    database_path: Path = BASE_DIR / "data" / "lingban.db"

    # MCP Server 配置
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8000

    # MCP 鉴权密钥
    mcp_api_key: str = ""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()