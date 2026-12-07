import os
import time
import atexit
import queue
import logging
import openai
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler, QueueHandler, QueueListener
from setting import config_data, LOGS_PATH

LOGS_MAP = {}
simple_logger = logging.getLogger(__name__)


def setup_logging():
    level_name = config_data["LOG_CONFIG"]["log_level"].upper()
    level = getattr(logging, level_name, logging.INFO)

    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    for name in ("python_multipart", "httpx", "websockets"):
        logging.getLogger(name).setLevel(logging.WARNING)

setup_logging()


def LOG(message, level="INFO"):
    simple_logger.log(getattr(logging, level.upper(), logging.INFO), message)


# def LOG(message, level: str = "INFO"):
#     if level == config_data["LOG_CONFIG"]["log_level"]:
#         if level == "INFO":
#             logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
#             logging.info(message)
#         else:
#             logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
#             logger1 = logging.getLogger("python_multipart")     # 直接禁掉某些模块的日志
#             logger1.setLevel(logging.WARNING)
#             logger2 = logging.getLogger("httpx")     # 直接禁掉某些模块的日志
#             logger2.setLevel(logging.WARNING)
#             logger3 = logging.getLogger("websockets")     # 直接禁掉某些模块的日志
#             logger3.setLevel(logging.WARNING)
#             logging.debug(message)


class LogFilter:
    @staticmethod
    def info_filter(record):
        if record.levelname == 'INFO':
            return True
        return False
    
    @staticmethod
    def debug_filter(record):
        if record.levelname == 'DEBUG' or record.levelname == 'INFO':
            return True
        return False

    @staticmethod
    def error_filter(record):
        if record.levelname == 'ERROR':
            return True
        return False


class TimeLoggerRolloverHandler(TimedRotatingFileHandler):
    def __init__(self, filename, when='h', interval=1, backup_count=365, encoding=None, delay=False, utc=False,
                 atTime=None, log_dir=None, api_name=None):
        super(TimeLoggerRolloverHandler, self).__init__(filename, when, interval, backup_count, encoding, delay, utc)
        self.log_dir = log_dir
        self.api_name = api_name

    def doRollover(self):
        """
        """
        if self.stream:
            self.stream.close()
            self.stream = None
        currentTime = int(time.time())
        dstNow = time.localtime(currentTime)[-1]
        log_type = 'info' if self.level == 20 else 'error'
        dfn = f"{self.log_dir}/{self.api_name}.{datetime.now().strftime('%Y-%m-%d')}.{log_type}.log"
        self.baseFilename = dfn
        if not self.delay:
            self.stream = self._open()
        newRolloverAt = self.computeRollover(currentTime)
        while newRolloverAt <= currentTime:
            newRolloverAt = newRolloverAt + self.interval
        if (self.when == 'MIDNIGHT' or self.when.startswith('W')) and not self.utc:
            dstAtRollover = time.localtime(newRolloverAt)[-1]
            if dstNow != dstAtRollover:
                if not dstNow:
                    addend = -3600
                else:
                    addend = 3600
                newRolloverAt += addend
        self.rolloverAt = newRolloverAt

    @staticmethod
    def get_log(api_name: str, dir_name: str):
        log_info_level = logging.INFO if config_data["LOG_CONFIG"]["log_level"] == "INFO" else logging.DEBUG
        log_dir = os.path.join(LOGS_PATH, dir_name)
        os.makedirs(log_dir, exist_ok=True)
        new_formatter = '[%(levelname)s]%(asctime)s#>[%(pathname)s]:%(lineno)s  %(message)s'
        fmt = logging.Formatter(new_formatter)
        log_error_file = f"{log_dir}/{api_name}.{datetime.now().strftime('%Y-%m-%d')}.error.log"
        log_info_file = f"{log_dir}/{api_name}.{datetime.now().strftime('%Y-%m-%d')}.info.log"

        error_handler = TimeLoggerRolloverHandler(log_error_file, when='MIDNIGHT', log_dir=log_dir, api_name=api_name)
        error_handler.addFilter(LogFilter.error_filter)
        error_handler.setFormatter(fmt)
        error_handler.setLevel(logging.ERROR)

        info_handel = TimeLoggerRolloverHandler(log_info_file, when='MIDNIGHT', log_dir=log_dir, api_name=api_name)
        if config_data["LOG_CONFIG"]["log_level"] == "INFO":
            info_handel.setFormatter(fmt)
            info_handel.addFilter(LogFilter.info_filter)
            info_handel.setLevel(log_info_level)
        elif config_data["LOG_CONFIG"]["log_level"] == "DEBUG":
            info_handel.setFormatter(fmt)
            info_handel.addFilter(LogFilter.debug_filter)
            info_handel.setLevel(log_info_level)
            
        log_info = logging.getLogger(log_info_file)
        log_info.setLevel(log_info_level)
        # log_info.handlers.clear()
        if dir_name + api_name not in LOGS_MAP:
            LOGS_MAP[dir_name + api_name] = 1
            log_info.addHandler(info_handel)
            log_info.addHandler(error_handler)

        return log_info


generic_tts_logger = TimeLoggerRolloverHandler.get_log("generic", "TTS")
scheduled_task_logger = TimeLoggerRolloverHandler.get_log("generic", "ScheduledTask")
kb_logger = TimeLoggerRolloverHandler.get_log("generic", "knowledgebase")


# ===================== 异步日志：QueueHandler + QueueListener（2026-12-07）=====================
# 问题：LOG()（root 的 StreamHandler→stderr）与三个文件 logger 都是同步写，
# DEBUG 级别下实时链路高频打日志，每次同步写都是一次阻塞事件循环的 syscall。
# 方案：真实 handler 全部移交后台 listener 线程，循环侧只做 queue.put_nowait
# （微秒级）。
#   - QueueHandler 只挂 root logger：本项目各 logger（simple_logger /
#     generic_tts_logger / scheduled_task_logger / kb_logger）propagate 均为
#     True，记录一律向上传到 root 入队，再由 listener 线程用原 handler 回放——
#     级别路由仍靠各 handler 自带的 level+filter，与改造前行为一致。
#   - respect_handler_level=True：QueueListener 默认跳过 handler 级别检查，
#     而本项目 error/info 双文件分流依赖 handler.setLevel，必须开启保持语义。
#   - 有界队列：磁盘卡住积压溢出时丢日志，绝不阻塞事件循环、不撑爆内存。
# 关停：run.py lifespan 末尾调 shutdown_logging() 把队列剩余记录刷完——listener
# 线程是 daemon，不优雅关停的话进程退出时未刷记录直接丢；另注册 atexit 兜底
# 脚本场景（只 import getLogs 不起服务的 scripts/）。

_LOG_QUEUE = queue.Queue(maxsize=10000)
_log_listener = None


class _SingleProcessQueueHandler(QueueHandler):
    """单进程场景：跳过基类 prepare 为跨进程序列化做的格式化/拷贝，
    记录原样交给 listener 线程，由真实 handler 用各自 formatter 格式化。"""

    def prepare(self, record):
        return record

    def enqueue(self, record):
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            pass  # 队列满丢日志：宁可丢日志，不可阻塞事件循环


class _GracefulQueueListener(QueueListener):
    """基类 stop() 不幂等（重复调对 None.join 报错），且队列满时哨兵
    put_nowait 会直接溢出；包一层幂等 + 满队列可挤出的优雅关停。"""

    def stop_gracefully(self):
        if self._thread is None:
            return
        try:
            while True:
                try:
                    self.enqueue_sentinel()
                    break
                except queue.Full:
                    self.queue.get_nowait()  # 挤掉最旧一条，给哨兵腾位
            self._thread.join(timeout=5)
        except Exception:
            pass
        finally:
            self._thread = None


def shutdown_logging():
    """幂等的日志关停入口：刷完队列剩余记录并停掉 listener 线程。"""
    global _log_listener
    if _log_listener is not None:
        _log_listener.stop_gracefully()
        _log_listener = None


def _setup_async_logging():
    global _log_listener
    root = logging.getLogger()
    # 收走 root 与各文件 logger 的真实 handler（含 stderr StreamHandler、
    # 双文件分流 handler），logger 侧只留传播路径，杜绝双写
    real_handlers = list(root.handlers)
    for lg in (simple_logger, generic_tts_logger, scheduled_task_logger, kb_logger):
        real_handlers.extend(lg.handlers)
        lg.handlers.clear()
    root.handlers.clear()
    root.addHandler(_SingleProcessQueueHandler(_LOG_QUEUE))
    _log_listener = _GracefulQueueListener(
        _LOG_QUEUE, *real_handlers, respect_handler_level=True)
    _log_listener.start()


_setup_async_logging()
atexit.register(shutdown_logging)