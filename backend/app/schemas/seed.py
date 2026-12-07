"""Pydantic schemas for deterministic simulated database seeding."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class SeedConfig(BaseModel):
    """Validated configuration for running the simulated data generator.

    Attributes:
        random_seed: Fixed PRNG seed for deterministic output.
        as_of_date: Reference anchor date for expiry offsets and 12-month history.
        reset: Whether to clear existing simulated tables before inserting.
        days_history: Number of daily consumption history days to generate.
        demo_password: Optional password used to hash simulated demo user accounts.
    """

    model_config = ConfigDict(extra="forbid")

    random_seed: int = Field(default=42, ge=0, le=2_147_483_647)
    as_of_date: date = Field(default_factory=date.today)
    reset: bool = True
    days_history: int = Field(default=365, ge=30, le=730)
    demo_password: SecretStr | None = None


class GoldenScenarioSnapshot(BaseModel):
    """Verification summary of the golden demo scenario quantities."""

    model_config = ConfigDict(extra="forbid")

    medicine_x_stock: dict[str, int]
    medicine_y_stock: dict[str, int]
    medicine_z_stock: dict[str, int]
    facility_a_x_days_of_supply: float
    facility_b_x_expiring_before_use_units: int


class SeedSummary(BaseModel):
    """Summary returned after seeding simulated MediSync data."""

    model_config = ConfigDict(extra="forbid")

    random_seed: int
    as_of_date: date
    facilities_created: int
    distances_created: int
    medicines_created: int
    batches_created: int
    consumption_rows_created: int
    users_created: int
    golden_scenario: GoldenScenarioSnapshot
