"""环境变量入参校验。"""
from pydantic import BaseModel, Field


class EnvVarIn(BaseModel):
    project_id: int = Field(default=0, ge=0)  # 0=全局
    name: str = Field(min_length=1, max_length=64)
    value: str = Field(default="", max_length=4000)
    description: str = Field(default="", max_length=500)


class EnvVarUpdate(BaseModel):
    project_id: int | None = Field(default=None, ge=0)
    name: str | None = Field(default=None, min_length=1, max_length=64)
    value: str | None = Field(default=None, max_length=4000)
    description: str | None = Field(default=None, max_length=500)
