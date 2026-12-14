import os
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, ValidationError, field_validator, model_validator

from app.core.exceptions import ConfigurationError

JOOBLE_MARKETS = {"jooble.org": "US", "in.jooble.org": "IN"}
JOOBLE_URLS = {country: f"https://{host}/api/" for host, country in JOOBLE_MARKETS.items()}


class Settings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    groq_api_key: SecretStr | None = Field(default=None, exclude=True)
    groq_model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = (
        "openai/gpt-oss-20b"
    )
    jooble_api_key: SecretStr | None = Field(default=None, exclude=True)
    jooble_api_url: str = JOOBLE_URLS["IN"]
    jooble_in_api_key: SecretStr | None = Field(default=None, exclude=True)
    jooble_in_api_url: str = JOOBLE_URLS["IN"]
    jooble_us_api_key: SecretStr | None = Field(default=None, exclude=True)
    jooble_us_api_url: str = JOOBLE_URLS["US"]
    jobs_provider: Literal["jooble"] = "jooble"
    default_country: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{2}$")] = "IN"
    target_postings: int = Field(default=100, gt=0)
    max_search_retries: int = Field(default=2, ge=0, le=2)
    max_provider_calls_per_run: int = Field(default=12, ge=1, le=100)
    max_tool_rounds_per_attempt: int = Field(default=4, ge=1, le=20)
    max_clarification_attempts: int = Field(default=2, ge=0, le=2)
    analysis_batch_size: int = Field(default=20, ge=1, le=20)
    max_analysis_llm_calls: int = Field(default=20, ge=0, le=100)
    analysis_max_concurrency: Literal[1] = 1
    max_structured_output_retries: int = Field(default=1, ge=0, le=2)
    analysis_max_input_chars: int = Field(default=24000, ge=512, le=32000)
    max_report_llm_calls: int = Field(default=2, ge=0, le=2)
    max_report_repair_attempts: int = Field(default=1, ge=0, le=1)
    web_live_enabled: bool = False
    web_max_active_runs: int = Field(default=2, ge=1, le=4)
    web_session_ttl_minutes: int = Field(default=45, ge=1, le=180)

    @field_validator("analysis_max_concurrency", mode="before")
    @classmethod
    def parse_serial_concurrency(cls, value: object) -> object:
        return 1 if value == "1" else value

    @field_validator("groq_api_key", "jooble_api_key", "jooble_in_api_key", "jooble_us_api_key", mode="before")
    @classmethod
    def normalize_secret(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("jooble_api_url", "jooble_in_api_url", "jooble_us_api_url")
    @classmethod
    def validate_jooble_endpoint(cls, value: str, info) -> str:
        endpoint = urlsplit(value)
        if (
            endpoint.scheme != "https"
            or endpoint.netloc not in JOOBLE_MARKETS
            or endpoint.path not in {"/api", "/api/"}
            or endpoint.query
            or endpoint.fragment
            or "?" in value
            or "#" in value
        ):
            raise ValueError("Expected the US or India Jooble HTTPS API base URL.")
        if info.field_name != "jooble_api_url" and value.rstrip("/") + "/" != JOOBLE_URLS[info.field_name[7:9].upper()]:
            raise ValueError("The regional URL must belong to the configured country.")
        return value.rstrip("/") + "/"

    @property
    def jooble_country(self) -> str:
        return JOOBLE_MARKETS[urlsplit(self.jooble_api_url).netloc]

    @model_validator(mode="after")
    def validate_key_markets(self) -> "Settings":
        assignments = [
            (self.jooble_country, self.jooble_api_key),
            ("IN", self.jooble_in_api_key), ("US", self.jooble_us_api_key),
        ]
        seen: dict[str, str] = {}
        for country, key in assignments:
            if key:
                value = key.get_secret_value()
                if value in seen and seen[value] != country:
                    raise ValueError("A Jooble credential may only be configured for one market.")
                seen[value] = country
        return self

    def jooble_region(self, country: str) -> tuple[str, SecretStr | None]:
        if country == "IN":
            url, key = self.jooble_in_api_url, self.jooble_in_api_key
        elif country == "US":
            url, key = self.jooble_us_api_url, self.jooble_us_api_key
        else:
            raise ConfigurationError("Jooble discovery is configured for India and the United States.")
        if key is None and self.jooble_country == country:
            return self.jooble_api_url, self.jooble_api_key
        return url, key

    def require_groq_key(self) -> SecretStr:
        if not self.groq_api_key:
            raise ConfigurationError("Set GROQ_API_KEY in .env or the environment.")
        return self.groq_api_key

    def require_jooble_key(self) -> SecretStr:
        if not self.jooble_api_key:
            raise ConfigurationError("Set JOOBLE_API_KEY in .env or the environment.")
        return self.jooble_api_key


def load_settings(
    env_file: str | Path = ".env", environ: Mapping[str, str] | None = None
) -> Settings:
    try:
        values = {
            **dotenv_values(env_file, interpolate=False),
            **(os.environ if environ is None else environ),
        }
    except (OSError, UnicodeError):
        raise ConfigurationError("Unable to read the local .env file.") from None
    try:
        return Settings.model_validate(
            {name: values[name.upper()] for name in Settings.model_fields if name.upper() in values}
        )
    except ValidationError as error:
        fields = ", ".join(
            sorted({str(item["loc"][0]).upper() if item["loc"] else "JOOBLE CREDENTIAL ROUTING"
                    for item in error.errors(include_input=False)})
        )
        raise ConfigurationError(f"Invalid configuration for {fields}. Check .env.example.") from None
