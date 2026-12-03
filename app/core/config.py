from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    inventario_url: str = ""
    # Tope de procesos del Worker Pool (variable de entorno MAX_WORKERS).
    # Por defecto 2: con 256 MiB, cada proceso hijo cuesta ~25 MiB (más ~30 MiB del
    # forkserver y el resource tracker). Con 4 workers, un lote de 25.000 lecturas
    # llegó a 233 MiB de memoria anon; con 2, a 215 MiB (secuencial: 132 MiB).
    max_workers: int = Field(default=2, ge=1, le=64)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
