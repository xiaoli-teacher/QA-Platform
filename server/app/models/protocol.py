"""协议测试模型：TCP / UDP / WebSocket / 自定义二进制（游戏测试方向）。

protocol_cases：协议用例本身
protocol_runs ：每次执行的发送 / 接收 / 断言结果，便于回溯

新表由 dev 模式启动自动 create_all，无需手动建表。
"""
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ProtocolCase(Base):
    __tablename__ = "protocol_cases"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    protocol: Mapped[str] = mapped_column(String(10), default="TCP")  # TCP / UDP / WS
    host: Mapped[str] = mapped_column(String(255), default="127.0.0.1")
    port: Mapped[int] = mapped_column(Integer, default=0)
    path: Mapped[str] = mapped_column(String(255), default="")  # WebSocket 路径，如 /ws
    payload: Mapped[str] = mapped_column(Text, default="")  # 请求报文（text 字符串或 hex）
    payload_type: Mapped[str] = mapped_column(String(8), default="text")  # text / hex
    assert_type: Mapped[str] = mapped_column(String(16), default="contains")  # contains/equals/regex/hex_contains/none
    expected: Mapped[str] = mapped_column(Text, default="")  # 预期响应
    timeout: Mapped[int] = mapped_column(Integer, default=5)  # 秒
    enabled: Mapped[bool] = mapped_column(default=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    def to_dict(self, with_payload: bool = False) -> dict:
        data = {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "protocol": self.protocol or "TCP",
            "host": self.host or "",
            "port": self.port or 0,
            "path": self.path or "",
            "payload_type": self.payload_type or "text",
            "assert_type": self.assert_type or "contains",
            "expected": self.expected or "",
            "timeout": self.timeout or 5,
            "enabled": bool(self.enabled),
            "description": self.description or "",
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else "",
        }
        if with_payload:
            data["payload"] = self.payload or ""
        return data


class ProtocolRun(Base):
    __tablename__ = "protocol_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(16), default="success", index=True)
    # success 断言通过 / failed 断言未过 / error 连接或平台级异常
    sent: Mapped[str] = mapped_column(Text, default="")  # 实际发送（按 payload_type 展示）
    received: Mapped[str] = mapped_column(Text, default="")  # 实际收到（按 payload_type 展示）
    assert_msg: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, server_default=func.now(), nullable=False, index=True
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "case_id": self.case_id,
            "status": self.status,
            "sent": self.sent or "",
            "received": self.received or "",
            "assert_msg": self.assert_msg or "",
            "error": self.error or "",
            "duration_ms": self.duration_ms or 0,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }
