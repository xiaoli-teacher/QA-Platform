"""认证与用户的请求/响应模型。"""
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ..core.security import validate_new_password


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    username: str = Field(min_length=3, max_length=32, description="用户名，3-32 位")
    password: str = Field(min_length=6, max_length=64, description="密码，至少 6 位")
    nickname: str = Field(default="", max_length=64)
    email: str = Field(default="", max_length=128)
    _password_rule = field_validator("password")(validate_new_password)

    @field_validator("username")
    @classmethod
    def username_rule(cls, v: str) -> str:
        v = v.strip()
        if not 3 <= len(v) <= 32:
            raise ValueError("用户名需为 3-32 位")
        if not v.replace("_", "").replace("-", "").isalnum():
            raise ValueError("用户名只能包含字母、数字、下划线和中划线")
        return v


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=64)


class UserOut(BaseModel):
    id: int
    username: str
    nickname: str
    email: str
    is_admin: bool = False
    is_active: bool = True
    approval_status: str = "pending"
    created_at: str = ""


class LoginData(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
