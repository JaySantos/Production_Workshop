from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    generation_backend: Literal["groq", "nvidia"]
    groq_api_key: SecretStr
    groq_model: str = "openai/gpt-oss-120b"
    groq_url: str = "https://api.groq.com/openai/v1"
    nvidia_api_key: SecretStr | None = None
    nvidia_model: str = "nvidia/nemotron-3-super-120b-a12b"
    nvidia_url: str = "https://integrate.api.nvidia.com/v1"
    cache_path: str = "./questioncache.json"

    model_config = SettingsConfigDict(hide_input_in_errors=True)

    @model_validator(mode="after")
    def check_settings(self):
        if self.generation_backend == "nvidia" and self.nvidia_api_key is None:
            raise ValueError(
                "NVIDIA_API_KEY is required when GENERATION_BACKEND is nvidia"
            )
        return self
