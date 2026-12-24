"""项目与用例的入参校验模型。"""
from typing import Annotated, Literal

from pydantic import BaseModel, Field, Json, JsonValue, StrictBool, StringConstraints, field_validator


# ---------- 项目 ----------
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    base_url: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=500)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=500)


# ---------- 断言 ----------
class AssertionIn(BaseModel):
    type: str = Field(default="status_code")   # status_code/json/header/body/duration/extract
    op: str = Field(default="eq")
    value: object = None
    path: str = ""                              # json/header 类型用
    desc: str = ""
    name: str = ""                              # type=extract 时：变量名
    source: str = ""                            # type=extract 时：json/header/body


# ---------- 用例 ----------
class CaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    method: str = Field(default="GET", pattern="^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)$")
    url: str = Field(min_length=1, max_length=500)
    headers: dict = Field(default_factory=dict)
    params: dict = Field(default_factory=dict)
    body_type: str = Field(default="none", pattern="^(none|json|raw)$")
    body: str = ""
    timeout_s: int = Field(default=10, ge=1, le=120)
    assertions: list[AssertionIn] = Field(default_factory=list)
    enabled: bool = True
    sort: int = 0


class CaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    method: str | None = Field(
        default=None, pattern="^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)$"
    )
    url: str | None = Field(default=None, min_length=1, max_length=500)
    headers: dict | None = None
    params: dict | None = None
    body_type: str | None = Field(default=None, pattern="^(none|json|raw)$")
    body: str | None = None
    timeout_s: int | None = Field(default=None, ge=1, le=120)
    assertions: list[AssertionIn] | None = None
    enabled: bool | None = None
    sort: int | None = None


class DataRowIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    variables: dict[Annotated[str, Field(min_length=1, max_length=64)], JsonValue]


class DataDrivenIn(BaseModel):
    template: CaseIn
    rows: list[DataRowIn] | Json[list[DataRowIn]] = Field(min_length=1, max_length=100)


class DataDrivenSelectionIn(DataDrivenIn):
    selected: list[Annotated[int, Field(strict=True, ge=0, lt=100)]] = Field(min_length=1, max_length=100)


class DatasetIn(DataDrivenIn):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class DatasetUpdate(DatasetIn):
    revision: int = Field(strict=True, ge=1)


class CaseSelectionIn(BaseModel):
    case_ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(min_length=1, max_length=500)


class CaseEnabledBatch(CaseSelectionIn):
    enabled: StrictBool


class CaseFileIn(BaseModel):
    document: str = Field(min_length=1, max_length=1024 * 1024)
    kind: Literal["json", "csv", "markdown"] = "json"
    mode: Literal["create", "update"] = "create"


class CaseFileSelection(CaseFileIn):
    selected: list[Annotated[int, Field(strict=True, ge=0, lt=500)]] = Field(min_length=1, max_length=500)


# ---------- 执行 ----------
class RunSelectedCasesIn(CaseSelectionIn):
    @field_validator("case_ids")
    @classmethod
    def unique_cases(cls, case_ids: list[int]) -> list[int]:
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("执行列表不能包含重复用例")
        return case_ids


class DebugRunIn(BaseModel):
    """直接执行请求草稿，不保存用例和执行记录。"""
    method: str = Field(default="GET", pattern="^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)$")
    url: str = Field(min_length=1, max_length=500)
    headers: dict = Field(default_factory=dict)
    params: dict = Field(default_factory=dict)
    body_type: str = Field(default="none", pattern="^(none|json|raw)$")
    body: str = ""
    timeout_s: int = Field(default=10, ge=1, le=120)
    assertions: list[AssertionIn] = Field(default_factory=list)
    project_id: int | None = None  # 提供则拼接该项目的 base_url
