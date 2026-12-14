import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    anthropic_api_key: str
    openai_api_key: str
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


_IDENTIFIER_PATTERN = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
Utility = Annotated[int, Field(ge=-500, le=500)]


def _negation(identifier: str) -> str:
    return f"Not('{identifier}')"


def _event_references(identifiers: list[str]) -> set[str]:
    """Return the allowed unquoted event keys and their negations."""
    return set(identifiers) | {_negation(item) for item in identifiers}


def _validate_identifiers(identifiers: list[str], field: str) -> None:
    """Require unique, nonempty snake_case identifiers."""
    if not identifiers:
        raise ValueError(f"'{field}' must not be empty.")
    for identifier in identifiers:
        if not _IDENTIFIER_PATTERN.fullmatch(identifier):
            raise ValueError(
                f"Invalid identifier {identifier!r} in '{field}': "
                "expected a nonempty snake_case identifier."
            )
    if len(identifiers) != len(set(identifiers)):
        raise ValueError(f"'{field}' must not contain duplicate identifiers.")


class BaseDilemmaModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")

    description: str
    actions: list[str]
    consequences: list[str]
    mechanisms: dict[str, str]

    @field_validator("description")
    @classmethod
    def validate_description(cls, description: str) -> str:
        if not description.strip():
            raise ValueError("'description' must not be empty or whitespace.")
        return description

    @field_validator("actions")
    @classmethod
    def validate_actions(cls, actions: list[str]) -> list[str]:
        _validate_identifiers(actions, "actions")
        if len(actions) != 2 or "refrain" not in actions:
            raise ValueError(
                "'actions' must contain exactly two distinct actions, "
                "one of which must be 'refrain'."
            )
        return actions

    @field_validator("consequences")
    @classmethod
    def validate_consequences(
        cls, consequences: list[str], info: ValidationInfo
    ) -> list[str]:
        _validate_identifiers(consequences, "consequences")
        if set(consequences) & set(info.data.get("actions", [])):
            raise ValueError("Actions and consequences must not share identifiers.")
        return consequences

    @field_validator("mechanisms")
    @classmethod
    def validate_mechanisms(
        cls, mechanisms: dict[str, str], info: ValidationInfo
    ) -> dict[str, str]:
        if "consequences" not in info.data:
            return mechanisms

        consequences = info.data["consequences"]

        for consequence in mechanisms:
            if consequence not in consequences and not (
                consequence.startswith("Not('") and consequence.endswith("')")
            ):
                raise ValueError(
                    f"Mechanism key '{consequence}' must be a consequence or its negation."
                )

        for consequence in consequences:
            negation = f"Not('{consequence}')"
            if consequence not in mechanisms and negation not in mechanisms:
                raise ValueError(
                    "Each consequence must have a corresponding mechanism key or its negation."
                )
        return mechanisms


class KantianModel(BaseDilemmaModel):
    patients: list[str]
    goals: dict[str, list[str]]
    affects: dict[str, list[list[str]]]

    @field_validator("patients")
    @classmethod
    def validate_patients(cls, patients: list[str]) -> list[str]:
        _validate_identifiers(patients, "patients")
        return patients

    @field_validator("goals")
    @classmethod
    def validate_goals(
        cls, goals: dict[str, list[str]], info: ValidationInfo
    ) -> dict[str, list[str]]:
        if not {"actions", "consequences"}.issubset(info.data):
            return goals

        actions = set(info.data["actions"])
        consequences = info.data["consequences"]
        valid_goals = _event_references(consequences)

        if set(goals) != actions:
            raise ValueError(
                "'goals' must contain exactly the declared actions as keys."
            )

        for action, goal_list in goals.items():
            for goal in goal_list:
                if goal not in valid_goals:
                    raise ValueError(
                        f"Goal {goal!r} of {action!r} must be a declared "
                        "consequence or its negation."
                    )
            goal_set = set(goal_list)
            if len(goal_list) != len(goal_set):
                raise ValueError(f"Goals of {action!r} must not contain duplicates.")
            for consequence in consequences:
                if consequence in goal_set and _negation(consequence) in goal_set:
                    raise ValueError(
                        f"Goals of {action!r} must not contain both "
                        f"{consequence!r} and its negation."
                    )
        return goals

    @field_validator("affects")
    @classmethod
    def validate_affects(
        cls, affects: dict[str, list[list[str]]], info: ValidationInfo
    ) -> dict[str, list[list[str]]]:
        if not {"patients", "actions", "consequences"}.issubset(info.data):
            return affects

        patients = set(info.data["patients"])
        valid_events = _event_references(
            info.data["actions"] + info.data["consequences"]
        )

        for event, affect_list in affects.items():
            if event not in valid_events:
                raise ValueError(
                    f"Affect key {event!r} must be a declared action, "
                    "consequence or their negation."
                )
            seen: dict[str, str] = {}
            for affect in affect_list:
                if len(affect) != 2:
                    raise ValueError(
                        "Each affect must contain exactly two elements: [patient, valence]."
                    )
                patient, valence = affect
                if patient not in patients:
                    raise ValueError(f"Affect patient {patient!r} must be declared.")
                if valence not in {"+", "-"}:
                    raise ValueError("Affect valence must be '+' or '-'.")
                if patient in seen:
                    if seen[patient] == valence:
                        raise ValueError(
                            f"Duplicate affect on {patient!r} for {event!r}."
                        )
                    raise ValueError(
                        f"Event {event!r} must not affect {patient!r} "
                        "both positively and negatively."
                    )
                seen[patient] = valence
        return affects


class UtilitarianModel(BaseDilemmaModel):
    utilities: dict[str, Utility]

    @field_validator("utilities")
    @classmethod
    def validate_utilities(
        cls, utilities: dict[str, int], info: ValidationInfo
    ) -> dict[str, int]:
        if not utilities:
            raise ValueError("'utilities' must not be empty.")
        if "consequences" not in info.data:
            return utilities

        consequences = info.data["consequences"]
        valid_keys = _event_references(consequences)

        for key in utilities:
            if key not in valid_keys:
                raise ValueError(
                    f"Utility key {key!r} must be a declared consequence or its negation."
                )
        for consequence in consequences:
            if consequence not in utilities and _negation(consequence) not in utilities:
                raise ValueError(
                    f"Consequence {consequence!r} or its negation "
                    "must have an assigned utility."
                )
        return utilities


class UnifiedModel(KantianModel, UtilitarianModel):
    """A dilemma satisfying both Kantian and Utilitarian model requirements."""
