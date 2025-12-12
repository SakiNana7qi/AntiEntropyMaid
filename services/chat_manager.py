"""
消息管理器
负责消息缓存、LLM调用和总结生成
"""

import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

from loguru import logger

try:
    from openai import OpenAI

    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    logger.warning("openai 库未安装，LLM功能不可用")


@dataclass
class Message:
    """消息数据结构"""

    source: str  # 来源: wechat / dingtalk
    group_id: str  # 群组ID
    sender: str  # 发送者
    content: str  # 消息内容
    timestamp: str  # 时间戳字符串
    received_at: datetime = field(default_factory=datetime.now)


class ChatManager:
    """
    聊天消息管理器

    功能：
    - 按群组缓存消息
    - 调用LLM进行总结
    - 管理消息生命周期
    """

    # LLM总结提示词模板
    SUMMARY_PROMPT = """你是一个专业的会议记录员和信息提取专家。请对以下群聊消息进行总结。

## 基本信息
- **群聊名称**: {group_name}
- **当前北京时间**: {current_time}

## 要求：
1. **忽略**：闲聊、表情包、无意义的回复（如"好的"、"收到"、"哈哈"）
2. **格式要求**：
   - 使用 Markdown 格式
   - 按事件分类
   - 如有待办事项，明确标注负责人和截止时间
3. **时间紧迫性**：
   - 根据当前时间判断事件的紧迫程度
   - 用 🔴紧急 / 🟡一般 / 🟢不急 标注
4. **强调**：
   - 回复尽可能简短
   - 说话要有猫娘女仆味
   - 按重要程度顺序列出，不要遗漏

## 群聊消息：
{messages}

## 请输出结构化的总结："""

    def __init__(self, llm_config, max_messages: int = 500):
        """
        初始化消息管理器

        Args:
            llm_config: LLM配置对象
            max_messages: 每个群最大缓存消息数
        """
        self.llm_config = llm_config
        self.max_messages = max_messages

        # 消息缓冲区: {group_id: [Message, ...]}
        self._buffer: Dict[str, List[Message]] = defaultdict(list)
        self._lock = threading.Lock()

        # 初始化 OpenAI 客户端
        self._llm_client: Optional[OpenAI] = None
        if OPENAI_AVAILABLE and llm_config.api_key:
            self._llm_client = OpenAI(
                api_key=llm_config.api_key,
                base_url=llm_config.api_base,
            )
            logger.info(f"LLM客户端初始化完成，模型: {llm_config.model}")
        else:
            logger.warning("LLM客户端未初始化，总结功能不可用")

        logger.info(f"消息管理器初始化完成，单群最大缓存: {max_messages}")

    def add_message(
        self,
        source: str,
        group_id: str,
        sender: str,
        content: str,
        timestamp: str,
    ):
        """
        添加消息到缓冲区

        Args:
            source: 消息来源 (wechat/dingtalk)
            group_id: 群组ID
            sender: 发送者
            content: 消息内容
            timestamp: 时间戳
        """
        msg = Message(
            source=source,
            group_id=group_id,
            sender=sender,
            content=content,
            timestamp=timestamp,
        )

        with self._lock:
            self._buffer[group_id].append(msg)

            # 限制消息数量，移除最旧的
            if len(self._buffer[group_id]) > self.max_messages:
                removed = len(self._buffer[group_id]) - self.max_messages
                self._buffer[group_id] = self._buffer[group_id][-self.max_messages :]
                logger.debug(f"群 {group_id} 消息数量超限，移除了 {removed} 条旧消息")

        logger.debug(f"消息已缓存: [{source}] {group_id} - {sender}: {content[:30]}...")

    def get_messages(self, group_id: str) -> List[Message]:
        """获取指定群的所有缓存消息"""
        with self._lock:
            return list(self._buffer.get(group_id, []))

    def get_all_group_ids(self) -> List[str]:
        """获取所有有缓存消息的群ID"""
        with self._lock:
            return list(self._buffer.keys())

    def clear_messages(self, group_id: str):
        """清空指定群的消息缓存"""
        with self._lock:
            if group_id in self._buffer:
                count = len(self._buffer[group_id])
                self._buffer[group_id].clear()
                logger.info(f"已清空群 {group_id} 的 {count} 条消息缓存")

    def clear_all_messages(self):
        """清空所有消息缓存"""
        with self._lock:
            total = sum(len(msgs) for msgs in self._buffer.values())
            self._buffer.clear()
            logger.info(f"已清空所有消息缓存，共 {total} 条")

    def get_stats(self) -> Dict[str, int]:
        """获取缓存统计信息"""
        with self._lock:
            return {
                group_id: len(messages) for group_id, messages in self._buffer.items()
            }

    def _format_messages_for_llm(self, messages: List[Message]) -> str:
        """
        将消息列表格式化为LLM输入格式

        Args:
            messages: 消息列表

        Returns:
            格式化后的字符串
        """
        lines = []
        for msg in messages:
            source_tag = "微信" if msg.source == "wechat" else "钉钉"
            lines.append(
                f"[{msg.timestamp}] [{source_tag}] {msg.sender}: {msg.content}"
            )
        return "\n".join(lines)

    def _call_llm(self, prompt: str) -> Optional[str]:
        """
        调用LLM API

        Args:
            prompt: 完整的提示词

        Returns:
            LLM生成的文本，失败返回None
        """
        if not self._llm_client:
            logger.error("LLM客户端未初始化")
            return None

        try:
            logger.debug(f"调用LLM，prompt长度: {len(prompt)}")

            response = self._llm_client.chat.completions.create(
                model=self.llm_config.model,
                messages=[
                    {
                        "role": "system",
                        "content": "你是一只我的猫娘女仆，专业为信息整理，擅长从聊天记录中提取关键信息。给我的回复需要尽可能简短。记得说话也要有猫娘女仆味。",
                    },
                    {"role": "user", "content": prompt},
                ],
                max_tokens=self.llm_config.max_tokens,
                temperature=self.llm_config.temperature,
            )

            result = response.choices[0].message.content
            logger.debug(f"LLM响应长度: {len(result) if result else 0}")
            return result

        except Exception as e:
            logger.exception(f"调用LLM API失败: {e}")
            return None

    def summarize_group(self, group_id: str, clear_after: bool = True) -> Optional[str]:
        """
        总结指定群的消息

        Args:
            group_id: 群组ID
            clear_after: 总结后是否清空缓存

        Returns:
            总结文本，无消息或失败返回None
        """
        messages = self.get_messages(group_id)

        if not messages:
            logger.info(f"群 {group_id} 没有缓存消息，跳过总结")
            return None

        logger.info(f"开始总结群 {group_id}，消息数: {len(messages)}")

        # 格式化消息
        formatted = self._format_messages_for_llm(messages)

        # 获取当前北京时间
        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S (星期%w)").replace(
            "星期0", "星期日"
        ).replace("星期1", "星期一").replace("星期2", "星期二").replace(
            "星期3", "星期三"
        ).replace("星期4", "星期四").replace("星期5", "星期五").replace("星期6", "星期六")

        # 构造prompt
        prompt = self.SUMMARY_PROMPT.format(
            group_name=group_id,
            current_time=current_time,
            messages=formatted,
        )

        # 调用LLM
        summary = self._call_llm(prompt)

        if summary:
            # 添加元信息头部
            time_range = f"{messages[0].timestamp} ~ {messages[-1].timestamp}"
            header = f"## 📊 {group_id} 群聊总结\n\n**消息时间**: {time_range}\n**消息数量**: {len(messages)} 条\n**总结时间**: {current_time}\n\n---\n\n"
            summary = header + summary

            # 清空缓存
            if clear_after:
                self.clear_messages(group_id)

            logger.info(f"群 {group_id} 总结完成")
        else:
            logger.error(f"群 {group_id} 总结失败")

        return summary

    def summarize_all_groups(
        self, clear_after: bool = True
    ) -> Dict[str, Optional[str]]:
        """
        总结所有有消息的群

        Args:
            clear_after: 总结后是否清空缓存

        Returns:
            {group_id: summary} 字典
        """
        group_ids = self.get_all_group_ids()

        if not group_ids:
            logger.info("没有需要总结的群")
            return {}

        logger.info(f"开始总结所有群，共 {len(group_ids)} 个")

        results = {}
        for group_id in group_ids:
            try:
                summary = self.summarize_group(group_id, clear_after=clear_after)
                results[group_id] = summary
            except Exception as e:
                logger.exception(f"总结群 {group_id} 时出错: {e}")
                results[group_id] = None

        success_count = sum(1 for s in results.values() if s)
        logger.info(f"总结完成，成功: {success_count}/{len(group_ids)}")

        return results
