"""
配置管理模块
使用 pydantic-settings 管理环境变量配置
"""

import os
from typing import List, Optional

from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from pydantic import Field


# 先加载 .env 文件
load_dotenv()


class DingTalkConfig(BaseSettings):
    """钉钉配置"""

    # Webhook 配置
    webhook_url: str = Field(default="", description="钉钉机器人 Webhook URL")
    webhook_secret: Optional[str] = Field(default=None, description="Webhook 签名密钥")
    
    # @ 配置
    at_mobile: str = Field(default="", description="默认 @ 的手机号")
    at_name: str = Field(default="", description="@ 的人的名字（用于消息前缀）")

    class Config:
        env_prefix = "DINGTALK_"

    @property
    def can_send(self) -> bool:
        """是否可以发送钉钉消息"""
        return bool(self.webhook_url)


class WeChatConfig(BaseSettings):
    """微信配置 (WeChatFerry)"""

    enabled: bool = Field(default=True, description="是否启用微信监听")
    # 改为 str 类型，避免 pydantic 尝试 JSON 解析
    whitelist_groups_str: str = Field(
        default="",
        description="白名单群组ID列表，逗号分隔",
        alias="WECHAT_WHITELIST_GROUPS",
    )

    class Config:
        env_prefix = "WECHAT_"
        populate_by_name = True

    @property
    def whitelist_groups(self) -> List[str]:
        """解析逗号分隔的白名单字符串为列表"""
        if not self.whitelist_groups_str:
            return []
        return [g.strip() for g in self.whitelist_groups_str.split(",") if g.strip()]


class LLMConfig(BaseSettings):
    """LLM API 配置 (OpenAI 兼容格式)"""

    api_key: str = Field(default="", description="LLM API Key")
    api_base: str = Field(
        default="https://api.openai.com/v1", description="API Base URL"
    )
    model: str = Field(default="gpt-4o-mini", description="模型名称")
    max_tokens: int = Field(default=2000, description="最大输出 token 数")
    temperature: float = Field(default=0.3, description="温度参数")

    class Config:
        env_prefix = "LLM_"


class AppConfig(BaseSettings):
    """应用全局配置"""

    # 定时任务间隔（秒），默认1小时
    summary_interval: int = Field(default=3600, description="自动总结间隔(秒)")
    # 缓冲区消息数量上限
    buffer_max_messages: int = Field(default=500, description="每个群最大缓存消息数")
    # 日志级别
    log_level: str = Field(default="INFO", description="日志级别")

    class Config:
        env_prefix = "APP_"


class Settings:
    """统一配置管理类"""

    def __init__(self):
        self.dingtalk = DingTalkConfig()
        self.wechat = WeChatConfig()
        self.llm = LLMConfig()
        self.app = AppConfig()

    def validate(self) -> bool:
        """验证必要配置是否已填写"""
        errors = []

        # Webhook 是必须的
        if not self.dingtalk.webhook_url:
            errors.append("DINGTALK_WEBHOOK_URL 未配置")

        # LLM 是必须的
        if not self.llm.api_key:
            errors.append("LLM_API_KEY 未配置")

        if errors:
            for err in errors:
                print(f"[配置错误] {err}")
            return False
        return True

    def __repr__(self) -> str:
        return (
            f"Settings(\n"
            f"  dingtalk_can_send={self.dingtalk.can_send},\n"
            f"  dingtalk_at_name='{self.dingtalk.at_name or '(无)'}',\n"
            f"  wechat_enabled={self.wechat.enabled},\n"
            f"  llm_model='{self.llm.model}',\n"
            f"  summary_interval={self.app.summary_interval}s\n"
            f")"
        )


# 全局配置单例
settings = Settings()
