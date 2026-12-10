from pydantic import BaseModel, Field
from app.core.dietary import DietaryPreference
from app.llm.state import Intent


class UserInputAnalysis(BaseModel):
    """Structured interpretation of the customer's latest message."""

    intent: Intent
    dietary_preference: DietaryPreference | None = Field(
        default=None,
        description="Only if the customer stated one in this message; otherwise null.",
    )
    allergens: list[str] | None = Field(
        default=None,
        description="null if allergies were not mentioned; [] if the customer says they have none.",
    )
