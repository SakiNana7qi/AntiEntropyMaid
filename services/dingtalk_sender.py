"""
钉钉消息发送器
通过 Webhook 发送消息到钉钉群
"""

import base64
import hashlib
import hmac
import time
import urllib.parse
from typing import List, Optional

import requests
from loguru import logger


class DingTalkSender:
    """
    钉钉消息发送器

    使用 Webhook 方式发送消息到钉钉群。
    支持文本消息、Markdown消息，支持默认 @ 某人。
    """

    def __init__(
        self,
        webhook_url: str,
        secret: Optional[str] = None,
        default_at_mobile: Optional[str] = None,
        default_at_name: Optional[str] = None,
    ):
        """
        初始化发送器

        Args:
            webhook_url: 钉钉机器人 Webhook URL
            secret: 签名密钥（如果启用了加签）
            default_at_mobile: 默认 @ 的手机号
            default_at_name: 默认 @ 的人名（用于消息前缀显示）
        """
        self.webhook_url = webhook_url
        self.secret = secret
        self.default_at_mobile = default_at_mobile
        self.default_at_name = default_at_name

        logger.info(f"钉钉发送器初始化完成，默认@: {default_at_name or '无'}")

    def _generate_sign(self) -> tuple[str, str]:
        """
        生成签名

        Returns:
            (timestamp, sign) 元组
        """
        timestamp = str(round(time.time() * 1000))

        if not self.secret:
            return timestamp, ""

        secret_enc = self.secret.encode("utf-8")
        string_to_sign = f"{timestamp}\n{self.secret}"
        string_to_sign_enc = string_to_sign.encode("utf-8")
        hmac_code = hmac.new(
            secret_enc, string_to_sign_enc, digestmod=hashlib.sha256
        ).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))

        return timestamp, sign

    def _get_url(self) -> str:
        """获取带签名的请求URL"""
        if not self.secret:
            return self.webhook_url

        timestamp, sign = self._generate_sign()
        return f"{self.webhook_url}&timestamp={timestamp}&sign={sign}"

    def _send(self, payload: dict) -> bool:
        """
        发送消息到钉钉

        Args:
            payload: 消息体

        Returns:
            是否发送成功
        """
        try:
            url = self._get_url()
            headers = {"Content-Type": "application/json; charset=utf-8"}

            response = requests.post(url, json=payload, headers=headers, timeout=10)
            response.raise_for_status()

            result = response.json()

            if result.get("errcode") == 0:
                logger.debug("钉钉消息发送成功")
                return True
            else:
                logger.error(f"钉钉消息发送失败: {result}")
                return False

        except requests.exceptions.Timeout:
            logger.error("钉钉消息发送超时")
            return False
        except requests.exceptions.RequestException as e:
            logger.exception(f"钉钉消息发送请求异常: {e}")
            return False
        except Exception as e:
            logger.exception(f"钉钉消息发送出错: {e}")
            return False

    def send_text(
        self,
        content: str,
        at_mobiles: Optional[List[str]] = None,
        at_user_ids: Optional[List[str]] = None,
        at_all: bool = False,
    ) -> bool:
        """
        发送文本消息

        Args:
            content: 消息内容
            at_mobiles: 要@的手机号列表（如果为 None 则使用默认配置）
            at_user_ids: 要@的用户ID列表
            at_all: 是否@所有人

        Returns:
            是否发送成功
        """
        # 使用默认 @ 配置
        mobiles = at_mobiles or []
        if not mobiles and self.default_at_mobile:
            mobiles = [self.default_at_mobile]
        
        # 在消息前添加 @ 名字
        if self.default_at_name and not at_all:
            content = f"@{self.default_at_name} {content}"
        
        payload = {
            "msgtype": "text",
            "text": {
                "content": content,
            },
            "at": {
                "atMobiles": mobiles,
                "atUserIds": at_user_ids or [],
                "isAtAll": at_all,
            },
        }

        logger.info(f"发送文本消息: {content[:50]}...")
        return self._send(payload) 

    def send_markdown(
        self,
        title: str,
        content: str,
        at_mobiles: Optional[List[str]] = None,
        at_user_ids: Optional[List[str]] = None,
        at_all: bool = False,
    ) -> bool:
        """
        发送 Markdown 消息

        Args:
            title: 消息标题（会在通知预览中显示）
            content: Markdown格式的消息内容
            at_mobiles: 要@的手机号列表（如果为 None 则使用默认配置）
            at_user_ids: 要@的用户ID列表
            at_all: 是否@所有人

        Returns:
            是否发送成功
        """
        # 使用默认 @ 配置
        mobiles = at_mobiles or []
        if not mobiles and self.default_at_mobile:
            mobiles = [self.default_at_mobile]
        
        # 钉钉 Markdown @ 人必须在内容中包含 @手机号
        if mobiles and not at_all:
            at_text = " ".join([f"@{m}" for m in mobiles])
            content = f"{at_text}\n\n{content}"
        
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "title": title,
                "text": content,
            },
            "at": {
                "atMobiles": mobiles,
                "atUserIds": at_user_ids or [],
                "isAtAll": at_all,
            },
        }

        logger.info(f"发送Markdown消息: {title}")
        return self._send(payload) 

    def send_action_card(
        self,
        title: str,
        content: str,
        btn_title: str = "查看详情",
        btn_url: str = "",
    ) -> bool:
        """
        发送整体跳转 ActionCard 消息

        Args:
            title: 标题
            content: Markdown格式内容
            btn_title: 按钮文字
            btn_url: 按钮跳转链接

        Returns:
            是否发送成功
        """
        payload = {
            "msgtype": "actionCard",
            "actionCard": {
                "title": title,
                "text": content,
                "btnOrientation": "0",
                "singleTitle": btn_title,
                "singleURL": btn_url,
            },
        }

        logger.info(f"发送ActionCard消息: {title}")
        return self._send(payload)

    def send_link(
        self,
        title: str,
        text: str,
        message_url: str,
        pic_url: str = "",
    ) -> bool:
        """
        发送链接消息

        Args:
            title: 标题
            text: 描述文字
            message_url: 跳转链接
            pic_url: 图片URL（可选）

        Returns:
            是否发送成功
        """
        payload = {
            "msgtype": "link",
            "link": {
                "title": title,
                "text": text,
                "messageUrl": message_url,
                "picUrl": pic_url,
            },
        }

        logger.info(f"发送链接消息: {title}")
        return self._send(payload)

    def send_summary_report(
        self,
        summary: str,
        group_name: str = "群聊",
        msg_count: int = 0,
    ) -> bool:
        """
        发送总结报告（封装好的格式）

        Args:
            summary: 总结内容
            group_name: 群名称
            msg_count: 消息数量

        Returns:
            是否发送成功
        """
        title = f"📋 {group_name} 消息总结"

        content = f"""## {title}

**生成时间**: {time.strftime('%Y-%m-%d %H:%M:%S')}

---

{summary}

---
> 🤖 由 IM总结助手 自动生成
"""

        return self.send_markdown(title=title, content=content)
