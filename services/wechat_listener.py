"""
微信消息监听器
基于 pywinauto 实现微信群消息监听，适配微信 4.x 版本

注意：首次使用需要先开启"讲述人"模式 5 分钟以上
"""

import re
import time
from datetime import datetime
from typing import Callable, List, Optional, Set
from threading import Thread

from loguru import logger

try:
    from pywinauto import Desktop
    import win32com.client
    PYWINAUTO_AVAILABLE = True
except ImportError as e:
    PYWINAUTO_AVAILABLE = False
    logger.warning(f"pywinauto 导入失败: {e}")


# 消息回调函数类型: (group_id, sender, content, timestamp) -> None
MessageCallback = Callable[[str, str, str, str], None]


class UIElements:
    """微信 UI 元素定义"""
    CONVERSATION_LIST = {'title': '会话', 'control_type': 'List'}
    MESSAGE_LIST = {'title': '消息', 'control_type': 'List'}


def is_wechat_running() -> bool:
    """检查微信是否运行"""
    try:
        wmi = win32com.client.GetObject('winmgmts:')
        for process in wmi.InstancesOf('Win32_Process'):
            if process.Name.lower() == 'weixin.exe':
                return True
        return False
    except Exception:
        return False


class WeChatListener:
    """
    微信消息监听器 (适配微信 4.x)
    
    使用 pywinauto 连接微信客户端，轮询监听群消息。
    需要先开启讲述人模式使 UI 控件可见。
    """
    
    # 支持的微信窗口 class_name（不同版本可能不同）
    WECHAT_CLASSES = [
        'Qt51514QWindowIcon',  # 微信 4.x
        'mmui::MainWindow',    # 旧版本
        'WeChatMainWndForPC',  # 更旧版本
    ]
    
    def __init__(
        self,
        whitelist_groups: List[str],
        on_message_callback: Optional[MessageCallback] = None,
        poll_interval: float = 3.0,
    ):
        """
        初始化微信监听器
        
        Args:
            whitelist_groups: 白名单群组名称列表（空=监听所有）
            on_message_callback: 收到新消息时的回调
            poll_interval: 轮询间隔（秒），最小 2 秒
        """
        self.whitelist_groups = set(whitelist_groups) if whitelist_groups else set()
        self.on_message_callback = on_message_callback
        self.poll_interval = max(poll_interval, 2.0)
        
        self.main_window = None
        self._running = False
        self._thread: Optional[Thread] = None
        self._processed_messages: Set[str] = set()
        self._max_cache = 500
        
        logger.info(f"微信监听器初始化，白名单: {self.whitelist_groups or '(全部)'}")
        
        if not PYWINAUTO_AVAILABLE:
            logger.error("pywinauto 不可用，请安装: pip install pywinauto pywin32")
    
    def _connect(self) -> bool:
        """连接到微信窗口"""
        if not PYWINAUTO_AVAILABLE:
            return False
        
        try:
            if not is_wechat_running():
                logger.error("微信未运行，请先启动微信")
                return False
            
            desktop = Desktop(backend='uia')
            
            # 尝试不同的窗口 class_name
            self.main_window = None
            for cls in self.WECHAT_CLASSES:
                try:
                    win = desktop.window(class_name=cls)
                    if win.exists(timeout=1):
                        self.main_window = win
                        break
                except Exception:
                    continue
            
            if not self.main_window or not self.main_window.exists():
                logger.error("无法找到微信主窗口")
                return False
            
            # 检查会话列表（判断讲述人是否生效）
            conv_list = self.main_window.child_window(**UIElements.CONVERSATION_LIST)
            if not conv_list.exists(timeout=3):
                logger.error(
                    "无法找到会话列表！请先开启'讲述人'模式：\n"
                    "1. 关闭微信\n"
                    "2. 按 Win+Ctrl+Enter 开启讲述人\n"
                    "3. 等待 5 分钟以上\n"
                    "4. 再按 Win+Ctrl+Enter 关闭\n"
                    "5. 启动微信后重新运行"
                )
                return False
            
            logger.info("已连接到微信窗口")
            return True
            
        except Exception as e:
            logger.exception(f"连接微信失败: {e}")
            return False
    
    def _get_current_chat_name(self) -> Optional[str]:
        """获取当前聊天窗口名称"""
        try:
            edit = self.main_window.child_window(control_type='Edit', found_index=0)
            if edit.exists():
                name = edit.element_info.name
                if name and name not in ["搜索", "Edit", ""]:
                    return name
        except Exception:
            pass
        return None
    
    def _get_messages(self) -> List[dict]:
        """获取当前聊天窗口的消息"""
        messages = []
        try:
            chat_list = self.main_window.child_window(**UIElements.MESSAGE_LIST)
            if not chat_list.exists():
                return messages
            
            items = chat_list.children(control_type="ListItem")
            for item in items[-30:]:  # 只处理最近 30 条
                try:
                    content = item.window_text()
                    if content and content.strip():
                        messages.append({
                            "sender": "群成员",  # 微信 4.x 无法获取发送者
                            "content": content.strip(),
                        })
                except Exception:
                    continue
        except Exception:
            pass
        return messages
    
    def _process_messages(self, chat_name: str, messages: List[dict]):
        """处理新消息"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        new_count = 0
        
        for msg in messages:
            msg_hash = f"{msg['sender']}:{msg['content'][:80]}"
            
            if msg_hash in self._processed_messages:
                continue
            
            self._processed_messages.add(msg_hash)
            
            # 缓存清理
            if len(self._processed_messages) > self._max_cache:
                self._processed_messages = set(list(self._processed_messages)[-self._max_cache // 2:])
            
            # 过滤系统消息
            if msg["content"] in ["以下为新消息"]:
                continue
            
            new_count += 1
            logger.info(f"[新消息] {chat_name} | {msg['sender']}: {msg['content'][:50]}...")
            
            if self.on_message_callback:
                self.on_message_callback(chat_name, msg["sender"], msg["content"], timestamp)
        
        if new_count > 0:
            logger.info(f"本轮新增 {new_count} 条消息")
    
    def _poll_loop(self):
        """消息轮询主循环"""
        logger.info("开始轮询微信消息...")
        first_poll = True
        
        while self._running:
            try:
                if not self.main_window or not self.main_window.exists():
                    logger.warning("微信窗口已关闭，尝试重连...")
                    if not self._connect():
                        time.sleep(5)
                        continue
                
                chat_name = self._get_current_chat_name()
                
                if first_poll:
                    logger.info(f"当前聊天: {chat_name or '(无)'}, 白名单: {self.whitelist_groups or '(全部)'}")
                
                if not chat_name:
                    if first_poll:
                        logger.warning("未获取到聊天名称，请打开一个聊天窗口")
                    time.sleep(self.poll_interval)
                    first_poll = False
                    continue
                
                # 白名单检查
                if self.whitelist_groups and chat_name not in self.whitelist_groups:
                    time.sleep(self.poll_interval)
                    first_poll = False
                    continue
                
                if first_poll:
                    logger.info(f"监听中: '{chat_name}'")
                
                messages = self._get_messages()
                if first_poll:
                    logger.info(f"当前可见消息: {len(messages)} 条")
                
                if messages:
                    self._process_messages(chat_name, messages)
                
                first_poll = False
                time.sleep(self.poll_interval)
                
            except Exception as e:
                logger.exception(f"轮询出错: {e}")
                time.sleep(self.poll_interval)
        
        logger.info("消息轮询已停止")
    
    def start(self):
        """启动监听器"""
        if not PYWINAUTO_AVAILABLE:
            logger.error("pywinauto 不可用")
            return
        
        if self._running:
            return
        
        logger.info("正在启动微信监听器...")
        
        if not self._connect():
            logger.error("无法连接到微信")
            return
        
        self._running = True
        self._thread = Thread(target=self._poll_loop, name="WeChatPoller", daemon=True)
        self._thread.start()
        logger.info("微信监听器已启动")
    
    def stop(self):
        """停止监听器"""
        if not self._running:
            return
        
        logger.info("正在停止微信监听器...")
        self._running = False
        
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        
        self.main_window = None
        logger.info("微信监听器已停止")
