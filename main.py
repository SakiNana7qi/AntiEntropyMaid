"""
IM消息自动总结助手
监听微信群消息 -> 缓存 -> LLM总结 -> 推送到钉钉
"""

import signal
import sys
import threading
from typing import Optional

from loguru import logger
from apscheduler.schedulers.background import BackgroundScheduler

from config import settings
from services import WeChatListener, DingTalkSender, ChatManager


class IMSummaryAssistant:
    """IM消息自动总结助手"""

    def __init__(self):
        self.chat_manager: Optional[ChatManager] = None
        self.wechat_listener: Optional[WeChatListener] = None
        self.dingtalk_sender: Optional[DingTalkSender] = None
        self.scheduler: Optional[BackgroundScheduler] = None
        self._shutdown_event = threading.Event()

    def setup_logging(self):
        """配置日志"""
        logger.remove()
        logger.add(
            sys.stderr,
            level=settings.app.log_level,
            format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
            "<level>{message}</level>",
            colorize=True,
        )
        logger.add(
            "logs/app_{time:YYYY-MM-DD}.log",
            rotation="00:00",
            retention="7 days",
            level="DEBUG",
            encoding="utf-8",
        )
        logger.info("日志系统初始化完成")

    def init_components(self) -> bool:
        """初始化所有组件"""
        logger.info("正在初始化组件...")

        if not settings.validate():
            logger.error("配置验证失败，请检查 .env 文件")
            return False

        # 消息管理器
        self.chat_manager = ChatManager(
            llm_config=settings.llm,
            max_messages=settings.app.buffer_max_messages,
        )
        logger.info("消息管理器初始化完成")

        # 钉钉发送器
        if settings.dingtalk.can_send:
            self.dingtalk_sender = DingTalkSender(
                webhook_url=settings.dingtalk.webhook_url,
                secret=settings.dingtalk.webhook_secret,
                default_at_mobile=settings.dingtalk.at_mobile or None,
                default_at_name=settings.dingtalk.at_name or None,
            )
            logger.info("钉钉发送器初始化完成")
        else:
            logger.warning("钉钉 Webhook 未配置")

        # 微信监听器
        if settings.wechat.enabled:
            self.wechat_listener = WeChatListener(
                whitelist_groups=settings.wechat.whitelist_groups,
                on_message_callback=self._handle_message,
            )
            logger.info("微信监听器初始化完成")
        else:
            logger.info("微信监听器已禁用")

        # 定时任务
        self.scheduler = BackgroundScheduler()
        self.scheduler.add_job(
            self._scheduled_summary,
            "interval",
            seconds=settings.app.summary_interval,
            id="auto_summary",
        )
        logger.info(f"定时任务已配置，间隔: {settings.app.summary_interval}秒")

        return True

    def _handle_message(self, group_id: str, sender: str, content: str, timestamp: str):
        """处理收到的消息"""
        if self.chat_manager:
            self.chat_manager.add_message(
                source="wechat",
                group_id=group_id,
                sender=sender,
                content=content,
                timestamp=timestamp,
            )

    def _do_summary(self, triggered_by: str = "系统"):
        """执行总结"""
        if not self.chat_manager or not self.dingtalk_sender:
            logger.error("组件未初始化")
            return

        logger.info(f"开始总结，触发: {triggered_by}")

        try:
            summaries = self.chat_manager.summarize_all_groups()
            for gid, summary in summaries.items():
                if summary:
                    self.dingtalk_sender.send_markdown(
                        title=f"📋 群聊总结 - {gid}",
                        content=summary,
                    )
            logger.info("总结完成")
        except Exception as e:
            logger.exception(f"总结出错: {e}")
            if self.dingtalk_sender:
                self.dingtalk_sender.send_text(f"❌ 总结失败: {str(e)}")

    def _scheduled_summary(self):
        """定时总结"""
        logger.info("定时总结触发")
        self._do_summary(triggered_by="定时任务")

    def start(self):
        """启动服务"""
        logger.info("=" * 50)
        logger.info("IM消息自动总结助手 启动中...")
        logger.info("=" * 50)

        if self.wechat_listener:
            thread = threading.Thread(
                target=self.wechat_listener.start,
                name="WeChatListener",
                daemon=True,
            )
            thread.start()

        if self.scheduler:
            self.scheduler.start()

        logger.info("所有服务已启动")

    def stop(self):
        """停止服务"""
        logger.info("正在停止服务...")

        if self.scheduler:
            self.scheduler.shutdown(wait=False)

        if self.wechat_listener:
            self.wechat_listener.stop()

        self._shutdown_event.set()
        logger.info("服务已停止")

    def wait(self):
        """命令行交互"""
        logger.info("进入交互模式（输入 help 查看帮助）")

        while not self._shutdown_event.is_set():
            try:
                cmd = input("> ").strip().lower()

                if not cmd:
                    continue
                elif cmd in ("help", "h", "?"):
                    self._print_help()
                elif cmd in ("summary", "s"):
                    self._do_summary(triggered_by="命令行")
                elif cmd in ("status", "stat"):
                    self._print_status()
                elif cmd.startswith("test"):
                    msg = cmd[4:].strip() or "🧪 测试消息"
                    self._test_send(msg)
                elif cmd in ("quit", "q", "exit"):
                    self.stop()
                    break
                else:
                    print(f"未知命令: {cmd}")

            except EOFError:
                self._shutdown_event.wait(timeout=1.0)
            except KeyboardInterrupt:
                logger.info("收到 Ctrl+C")
                self.stop()
                break

    def _print_help(self):
        """打印帮助"""
        print("""
╔═══════════════════════════════════════════╗
║         IM 总结助手 - 命令帮助            ║
╠═══════════════════════════════════════════╣
║  summary (s)   - 立即执行总结             ║
║  status        - 查看当前状态             ║
║  test [消息]   - 发送测试消息到钉钉       ║
║  help (h)      - 显示此帮助               ║
║  quit (q)      - 退出程序                 ║
╚═══════════════════════════════════════════╝
        """)

    def _print_status(self):
        """打印状态"""
        print("\n📊 状态:")
        print(f"  钉钉: {'✅' if self.dingtalk_sender else '❌'}")
        print(f"  微信: {'✅' if self.wechat_listener else '❌'}")
        print(f"  定时: {'✅' if self.scheduler and self.scheduler.running else '❌'}")

        if self.chat_manager:
            stats = self.chat_manager.get_stats()
            total = sum(stats.values()) if stats else 0
            print(f"  缓存: {total} 条消息 ({len(stats)} 个群)")
            for gid, count in stats.items():
                print(f"    - {gid}: {count} 条")
        print()

    def _test_send(self, msg: str):
        """测试发送"""
        if not self.dingtalk_sender:
            print("❌ 钉钉未配置")
            return
        
        if self.dingtalk_sender.send_text(msg):
            print("✅ 发送成功")
        else:
            print("❌ 发送失败")

    def run(self):
        """运行"""
        self.setup_logging()

        if not self.init_components():
            logger.error("初始化失败")
            sys.exit(1)

        signal.signal(signal.SIGINT, lambda s, f: self.stop())
        signal.signal(signal.SIGTERM, lambda s, f: self.stop())

        self.start()
        self.wait()


def main():
    IMSummaryAssistant().run()


if __name__ == "__main__":
    main()
