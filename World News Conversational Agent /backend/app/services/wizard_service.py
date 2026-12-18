from typing import Optional

from app.core.settings import (
    COUNTRY_CHOICES,
    LIMIT_CHOICES,
    SUMMARY_STYLE_CHOICES,
    TOPIC_CHOICES,
)
from app.schemas.session_schema import WizardControl, WizardMessage


def start_messages() -> list[WizardMessage]:
    return [
        WizardMessage(
            message=(
                "Welcome to the News Agent. Before we start, let me collect "
                "some information so I can personalize your news experience."
            )
        ),
        WizardMessage(
            message="Topic Preference - What kind of topics are you interested in?",
            control=WizardControl(
                step="topics",
                type="checkbox",
                options=TOPIC_CHOICES,
            ),
        ),
    ]


def next_messages(next_step_name: Optional[str]) -> list[WizardMessage]:
    if next_step_name == "summary_style":
        return [
            WizardMessage(
                message="Thanks for sharing your topics. What style of summary do you prefer?",
                control=WizardControl(
                    step="summary_style",
                    type="radio",
                    options=SUMMARY_STYLE_CHOICES,
                ),
            )
        ]

    if next_step_name == "country":
        return [
            WizardMessage(
                message=(
                    "Great. Now select your preferred country. You can also click "
                    "anywhere on the globe later to fetch country news instantly."
                ),
                control=WizardControl(
                    step="country",
                    type="country",
                    options=COUNTRY_CHOICES,
                ),
            )
        ]

    if next_step_name == "limit":
        return [
            WizardMessage(
                message="Last question - how many news articles do you want to see?",
                control=WizardControl(
                    step="limit",
                    type="radio",
                    options=LIMIT_CHOICES,
                ),
            )
        ]

    return [
        WizardMessage(
            message="Thank you! I have your preferences and I am ready to answer your questions.",
            completed=True,
        )
    ]