"""Structured publication and link fields shared by model and human labeling."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Age = Annotated[int, Field(ge=0, le=120)]
Unknown = Literal["unknown"]


class PublicationFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    design: Literal["rct", "sr_ma", "non_randomized", "observational", "animal_in_vitro"] | Unknown
    n_randomized: Annotated[int, Field(ge=0)] | Unknown
    population_age_min: Age | Unknown
    population_age_max: Age | Unknown
    population_sex: Literal["male", "female", "both"] | Unknown
    pregnancy: Literal["included", "excluded", "unmentioned"]
    sponsor_type: Literal["industry_single", "industry_multi", "independent"] | Unknown

    @model_validator(mode="after")
    def check_age_range(self) -> "PublicationFields":
        lower, upper = self.population_age_min, self.population_age_max
        if (lower == "unknown") != (upper == "unknown"):
            raise ValueError("Both age bounds must be known or unknown")
        if isinstance(lower, int) and isinstance(upper, int) and lower > upper:
            raise ValueError("Age bounds are reversed")
        return self


class LinkFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    strain_specificity: Literal["strain", "species", "multi"] | Unknown
    outcome_level: Literal["primary", "secondary", "surrogate", "unrelated"] | Unknown
    direction: Literal["benefit", "no_effect", "harm", "mixed"] | Unknown


class EvidenceProposal(BaseModel):
    """One publication proposal and the fields of each requested evidence link."""

    model_config = ConfigDict(extra="forbid", strict=True)

    publication: PublicationFields
    links: dict[str, LinkFields]
