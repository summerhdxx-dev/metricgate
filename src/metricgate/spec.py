"""MetricSpec: the unit of governance.

A MetricSpec is a YAML document defining one governed metric: what it means,
who owns it, how trusted it is, how to compute it, and the golden cases that
pin its expected behaviour. The registry is a directory of these files,
versioned in git — review and approval ride on pull requests.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class Trust(str, Enum):
    DRAFT = "draft"
    VERIFIED = "verified"
    DEPRECATED = "deprecated"


class ParamSpec(BaseModel):
    name: str
    type: Literal["string", "number", "date", "daterange", "enum"] = "string"
    required: bool = False
    values: Optional[list[str]] = None  # for enum
    description: str = ""

    @model_validator(mode="after")
    def _enum_needs_values(self) -> "ParamSpec":
        if self.type == "enum" and not self.values:
            raise ValueError(f"param {self.name!r}: enum type requires 'values'")
        return self


class Expectation(BaseModel):
    """Expected result for a golden case.

    `tolerance` is relative (0.001 == 0.1%); `abs_tolerance` is absolute.
    If both are set, the case passes when either holds.
    """

    value: float
    tolerance: float = 0.0
    abs_tolerance: float = 0.0

    def matches(self, actual: float) -> bool:
        diff = abs(actual - self.value)
        if diff <= self.abs_tolerance:
            return True
        base = max(abs(self.value), 1e-12)
        return diff / base <= self.tolerance


class GoldenCase(BaseModel):
    question: str
    params: dict[str, Any] = Field(default_factory=dict)
    expect: Expectation


class Resolver(BaseModel):
    kind: Literal["sql", "python"]
    template: Optional[str] = None  # sql: template with :name placeholders
    entrypoint: Optional[str] = None  # python: "package.module:function"

    @model_validator(mode="after")
    def _kind_fields(self) -> "Resolver":
        if self.kind == "sql" and not self.template:
            raise ValueError("sql resolver requires 'template'")
        if self.kind == "python" and not self.entrypoint:
            raise ValueError("python resolver requires 'entrypoint'")
        return self


class MetricSpec(BaseModel):
    name: str
    title: str = ""
    description: str = ""
    trust: Trust = Trust.DRAFT
    owner: str = ""
    verified_by: str = ""
    verified_at: str = ""
    aliases: list[str] = Field(default_factory=list)
    params: list[ParamSpec] = Field(default_factory=list)
    scope_dimension: Optional[str] = None
    resolver: Resolver
    golden: list[GoldenCase] = Field(default_factory=list)
    successor: Optional[str] = None  # for deprecated metrics

    @field_validator("name")
    @classmethod
    def _name_is_slug(cls, v: str) -> str:
        if not v or not all(c.isalnum() or c in "_-" for c in v):
            raise ValueError(f"metric name must be a slug, got {v!r}")
        return v

    @model_validator(mode="after")
    def _consistency(self) -> "MetricSpec":
        if self.trust == Trust.VERIFIED and not self.verified_by:
            raise ValueError(f"metric {self.name!r}: verified metrics require 'verified_by'")
        if self.scope_dimension:
            param_names = {p.name for p in self.params}
            if self.scope_dimension not in param_names:
                raise ValueError(
                    f"metric {self.name!r}: scope_dimension {self.scope_dimension!r} "
                    "must also be declared as a param (it is passed to the resolver)"
                )
        return self

    def param(self, name: str) -> Optional[ParamSpec]:
        for p in self.params:
            if p.name == name:
                return p
        return None
