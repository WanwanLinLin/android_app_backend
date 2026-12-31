# -*- coding：utf-8 -*-
from .sqlcli import Base
from sqlalchemy.orm import relationship
# 本项目不使用数据库外键约束：请勿在此引入 ForeignKey / create_foreign_key，
# 表间引用完整性一律由应用层校验保证。
from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String, Text, Float, func
from sqlalchemy.dialects.mysql import LONGTEXT
from datetime import datetime, timedelta, timezone


def beijing_now():
    return datetime.now(timezone.utc) + timedelta(hours=8)


# 资源池上下架状态（与 is_delete 语义严格分离）：
#   active     —— 在售：可绑定到租户、可设为默认
#   off_shelf  —— 已下架：禁止新增绑定与设为默认，但已绑定的存量照常可用
# 存量行该列可能为 NULL，一律按 active 处理（读取处用 COALESCE 兜底），
# 因此判定下架必须是 status == "off_shelf"，不能写 status != "active"。
STATUS_ACTIVE = "active"
STATUS_OFF_SHELF = "off_shelf"


def shelf_status():
    """四类资源表共用的 status 列定义（列对象需每表独立创建，故用工厂函数）。"""
    return Column(String(20), index=True, default=STATUS_ACTIVE,
                  comment="上下架状态：active=在售 | off_shelf=已下架（NULL 视为 active）")




class User(Base):
    """后台管理员账号表。

    仅承担两件事：登录鉴权、以及 Tenant（业务租户）的生命周期管理。
    业务归属（资源、会话、数字人配置等）一律挂在 Tenant 上，不再使用本表 id。
    """
    __tablename__ = "User"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="admin", comment="角色: admin/operator")
    job = Column(Text, default=None, comment="\u5de5\u4f5c\u63cf\u8ff0")
    phone_number = Column(String(64), index=True, comment="\u7535\u8bdd\u53f7\u7801")
    nickname = Column(String(100), default=None, comment="真实姓名")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, default=False, comment="该条记录是否已被删除")


class Tenant(Base):
    """业务租户表——数字人运行时的实际归属主体。

    终端（设备/数字人）以 tenantname 标识身份，其可用资源、默认配置、
    agent 会话等均通过 tenant_id 关联到本表。
    """
    __tablename__ = "Tenant"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, default=None, comment="归属的后台管理员id（User.id，本项目不使用外键约束）")
    tenantname = Column(String(50), unique=True, index=True, nullable=False, comment="租户名，终端业务身份标识")
    job = Column(Text, default=None, comment="\u5de5\u4f5c\u63cf\u8ff0")
    phone_number = Column(String(64), index=True, comment="\u7535\u8bdd\u53f7\u7801")
    nickname = Column(String(100), default=None, comment="真实姓名")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, default=False, comment="该条记录是否已被删除")


class Device2UserInfo(Base):
    __tablename__ = "Device2UserInfo"
    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String(64), index=True, comment="设备id")
    location = Column(String(64), comment="当前位置（经纬度）")
    engineer_id = Column(Integer, nullable=True, comment="对应的工程师id")
    create_time = Column(String(50), comment="创建时间", default=None)
    update_time = Column(String(50), comment="更新时间", default=None)
    is_delete = Column(Boolean, default=False, comment="该条记录是否已被删除")
    

class SourceList(Base):
    __tablename__ = "SourceList"
    
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(30), index=True, comment="资源类型，TTS | LLM | ASR")
    reference_id = Column(Integer, index=True, comment="映射的资源id")
    tenant_id = Column(Integer, index=True, comment="持有资源的租户id（Tenant.id）")
    is_default = Column(Boolean, index=True, default=False, comment="是否是默认资源")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class TTSFactories(Base):
    """
    TTS
    """
    __tablename__ = "TTSFactories"
    
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(30), index=True, comment="接口类型：generic|openai")
    url = Column(String(256), default=None, comment="接口地址")
    desc = Column(String(256), default=None, comment="简短的音色描述")
    tag = Column(String(64), index=True, comment="音色标签")
    voice = Column(String(128), index=True, comment="音色名称")
    apikey = Column(String(128), comment="请求密钥")
    create_time = Column(DateTime, default=lambda: beijing_now())
    # 2026-10-22: additional_param 改名 params，与 LLM/ASR 资源表及个性插件 config 统一键位
    params = Column(JSON, comment="音色参数", default="{}")
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")
    status = shelf_status()
    

class LLMFactories(Base):
    """
    LLM
    """
    __tablename__ = "LLMFactories"
    
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(30), index=True, comment="接口类型：generic|openai")
    url = Column(String(256), default=None, comment="接口地址")
    apikey = Column(String(128), comment="请求密钥")
    desc = Column(String(256), default=None, comment="大模型描述")
    params = Column(JSON, comment="大模型参数")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")
    status = shelf_status()


class ASRFactories(Base):
    """
    ASR
    """
    __tablename__ = "ASRFactories"
    
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(30), index=True, comment="接口类型：qwen3_asr|sensevoice")
    url = Column(String(256), default=None, comment="接口地址")
    desc = Column(String(256), default=None, comment="简短描述")
    params = Column(JSON, comment="语音识别参数")
    apikey = Column(String(128), comment="请求密钥")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")
    status = shelf_status()
    

class FigureFactories(Base):
    """
    数字形象管理
    """
    __tablename__ = "FigureFactories"
    
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(30), index=True, comment="BACKGROUND|FIGURE")
    name = Column(String(256), comment="资源名称")
    savename = Column(String(256), comment="资源解压后的保存名称（可能为目录|文件名称）")
    filename = Column(String(256), default=None, comment="压缩包文件名")
    author = Column(String(128), comment="作者")
    version = Column(String(128), comment="当前版本号")
    desc = Column(Text, default=None, comment="形象描述")
    resolution = Column(JSON, default="[]", comment="支持的分辨率")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")
    

class TTScache(Base):
    """
    TTS缓存表，采用md5加密合成文本
    """
    __tablename__ = "TTScache"
    
    id = Column(Integer, primary_key=True, index=True)
    tag = Column(String(64), index=True, comment="tts推理后端名称")
    voice = Column(String(64), index=True, comment="音色")
    sec_text = Column(String(512), index=True, comment="加密文本")
    format = Column(String(32), index=True, comment="音频格式，如pcm/wav/mp3等")
    speed = Column(Float, comment="语速")
    sr = Column(Integer, comment="采样率", default=16000, index=True)
    speed = Column(Float, comment="语速", default=1.0, index=True)
    save_path = Column(String(1024), comment="缓存路径")
    recog_text = Column(Text(length=65535, collation='utf8mb4_general_ci'), comment="输入文本")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class AgentSessionManagement(Base):
    """
    管理agent生命周期
    """
    __tablename__ = "AgentSessionManagement"
    
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(88), index=True, comment="session id")
    tenant_id = Column(Integer, index=True, comment="tenant id（Tenant.id）")
    agent_id = Column(Integer, comment="agent id")
    asr_id = Column(Integer, comment="asr id")
    tts_id = Column(Integer, comment="tts id")
    dialogue_history = Column(JSON, default=None, comment="对话记录")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class BasePlugin(Base):
    """基础插件登记表——对应 utils/providers/{tts|asr|llm} 下的插件代码文件。

    插件本体是磁盘上的代码文件（一个插件一个文件，排除 base.py / __init__.py），
    本表只做「登记 + 元数据 + 上下架」：
      - 列表接口会自动扫描插件目录，把磁盘上新出现、尚未登记的文件自动登记为在售；
      - 管理员在后台可修改展示信息（desc / default_config 默认参数模板）、
        上下架、删除（注销登记——仅移除登记并连带禁用，不动磁盘代码文件）；
      - 新增 = 登记一个磁盘上已存在但尚未登记的文件（代码文件本身不能通过后台创建）。

    default_config 是给个性插件作者预填的默认参数模板（如 {"temperature": 0.7}），
    与运行时无关——运行时一律以个性插件自带的完整 config 为准。

    下架（status=off_shelf）语义为严格全面禁用：基于该基础插件的个性插件
    对普通用户不可见、不可绑定，已绑定租户的会话运行时也会直接拒绝。
    """
    __tablename__ = "BasePlugin"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(10), index=True, nullable=False, comment="插件类别：TTS | ASR | LLM")
    name = Column(String(64), index=True, nullable=False, comment="插件名（不含 .py 的文件名，运行时 import 用）")
    desc = Column(String(256), default=None, comment="插件描述")
    default_config = Column(JSON, default=None, comment="默认参数模板（创建个性插件时预填），与运行时无关")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")
    status = shelf_status()


class CustomPlugin(Base):
    """个性插件——普通用户在某个基础插件之上定义的私有配置。

    config 为完整自带配置（type/url/apikey/params 等，
    结构同对应 Factories 行），创建时从基础插件的 default_config 预填、由用户改定；
    运行时直接使用这份 config，基础插件后续修改不影响个性插件。

    运行时解析规则：provider 文件名取关联基础插件的 name（写入 config 的
    type 字段；TTS 另写 tag），保证既有 importlib 链路无需改动。
    基础插件已被删除/下架时，个性插件一律不可用（严格全面禁用，含存量绑定）。

    owner_id 指向 User.id（本项目不使用外键）：个性插件**严格私有**，恒为创建者本人。
    （2026-10-22 取消"平台归属/共享"概念——存量 Factories 迁移行已统一归属主账号
    hopesen，不再使用 owner_id=NULL。列仍允许 NULL 仅为兼容历史，运行时不产生 NULL 行。）
    仅创建者本人可见可改可删可绑；admin 列表可见全部但不代改别人的插件。
    """
    __tablename__ = "CustomPlugin"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False, comment="个性插件名称")
    category = Column(String(10), index=True, nullable=False, comment="插件类别：TTS | ASR | LLM")
    base_plugin_id = Column(Integer, index=True, default=None, comment="所属基础插件 id（BasePlugin.id，无外键）")
    desc = Column(String(256), default=None, comment="简短描述")
    config = Column(JSON, default=None, comment="完整自带配置（结构同 Factories 行：type/url/apikey/params 等）")
    owner_id = Column(Integer, index=True, default=None, comment="创建者 User.id（严格私有，恒为本人）")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class DigitalHumanChatTemplate(Base):
    """
    数字人对话模板
    """
    __tablename__ = "DigitalHumanChatTemplate"
    
    id = Column(Integer, primary_key=True, index=True)
    module_path = Column(String(256), comment="对话模板路径")
    desc = Column(String(256), default=None, comment="简短的模板描述")
    content = Column(LONGTEXT, default=None, comment="模板协议/配置文档全文（JSON 文本），后台查看弹窗展示")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")
    status = shelf_status()

class PluginTestTask(Base):
    """插件自动化测试任务——按 task_type 支持 LLM / TTS 个性插件测试。

    LLM 任务：对 plugin_ids 中每个插件，在同一会话里按 test_prompts
    顺序逐轮提问（最多 10 轮），收集全部对话后按 rules 校验（contains /
    not_contains / regex / llm_judge，其中 llm_judge 把完整对话记录交给
    config.yaml generic_llm 的判定模型）。
    TTS 任务：对 plugin_ids 中每个 MiniMax 个性插件、每条 test_prompts
    文本依次调用 MiniMax API，仅判断是否返回非空音频，不做 AI 判定。
    两类任务共用结果汇总报告（last_report）、历史记录和 PDF 下载。

    归属沿用个性插件的严格私有口径：owner_id 恒为创建者本人，仅本人
    可改/删/运行；admin 列表可见全部（治理用途）。

    定时运行（每日重复）：schedule_enabled=True 且 schedule_status=
    pending 且 schedule_time 到点后，由后台调度器领取（原子置 running）
    执行一次，完成后 schedule_time 自动顺延一天并回到 pending；关闭
    定时则置 canceled。schedule_time 为 naive 北京时间，与 beijing_now()
    同口径。

    钉钉播报：notify_dingtalk 控制定时运行的结果是否推送到钉钉群
    （地址 config.yaml THIRD_PARTY_SERVICES -> subscribe_address，
    播报逻辑见 utils/plugin_test/notify）。只有定时运行会播——手动
    「立即运行 / 一键测试」是调试行为，不刷群。
    """
    __tablename__ = "PluginTestTask"

    id = Column(Integer, primary_key=True, index=True)
    task_type = Column(String(10), nullable=False, default="LLM", server_default="LLM",
                       comment="测试任务类型：LLM|TTS")
    name = Column(String(128), nullable=False, comment="任务名称")
    desc = Column(String(256), default=None, comment="任务描述")
    plugin_ids = Column(JSON, default=None, comment="待测个性插件 id 列表（CustomPlugin.id）")
    test_prompt = Column(Text, default=None, comment="旧版单轮测试问题（已由 test_prompts 取代，兼容保留）")
    test_prompts = Column(JSON, default=None, comment="多轮测试问题列表（同一会话按序提问，最多10轮）")
    rules = Column(JSON, default=None, comment="结果校验规则列表 [{type,value}]，针对全部对话内容校验，空=只测联通性")
    schedule_enabled = Column(Boolean, default=False, comment="是否启用定时运行（每天重复）")
    schedule_time = Column(DateTime, default=None, comment="下次计划运行时间（北京时间；每次跑完自动顺延一天）")
    schedule_status = Column(String(16), default=None, comment="定时状态：pending|running|canceled（done 为旧一次性遗留）")
    notify_dingtalk = Column(Boolean, default=True, comment="定时运行结果是否播报到钉钉群（手动运行一律不播；地址见 config.yaml subscribe_address）")
    last_run_time = Column(DateTime, default=None, comment="最近一次运行时间")
    last_trigger = Column(String(16), default=None, comment="最近一次触发方式：manual|scheduled")
    last_summary = Column(JSON, default=None, comment="最近一次结果汇总 {total,ok,fail}")
    last_report = Column(JSON, default=None, comment="最近一次完整测试结果（含各插件输出与校验明细）")
    owner_id = Column(Integer, index=True, default=None, comment="创建者 User.id（严格私有，恒为本人）")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class PluginTestRun(Base):
    """LLM 自动化测试的历史运行记录——每次运行（手动/定时）留档一条。

    PluginTestTask.last_report 只保留「最近一次」，本表负责全量历史：
    按任务分页查看、回看任意一次的完整报告、下载对应 PDF。
    report 是运行时刻的完整快照（含当时的规则/问题/逐轮输出），任务
    配置后续被改也不影响历史记录的回看。task_name 冗余存储，任务删除
    后历史仍可追溯（删任务不删历史）。
    归属随任务（严格私有）：owner_id 与任务创建者一致；admin 可见全部。
    """
    __tablename__ = "PluginTestRun"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, index=True, nullable=False, comment="所属 PluginTestTask.id（无外键约束）")
    task_name = Column(String(128), default=None, comment="任务名称快照（任务删除后历史可读）")
    trigger = Column(String(16), default=None, comment="触发方式：manual|scheduled")
    run_time = Column(DateTime, index=True, default=lambda: beijing_now(), comment="运行时间（北京时间）")
    summary = Column(JSON, default=None, comment="结果汇总 {total,ok,fail}")
    report = Column(JSON, default=None, comment="该次完整测试报告快照")
    owner_id = Column(Integer, index=True, default=None, comment="任务创建者 User.id（随任务）")
    create_time = Column(DateTime, default=lambda: beijing_now())


# ===================== 以下表自独立文件并入（2026-11-27，集中管理） =====================


class UserApiKey(Base):
    """账号级对外 API Key（模块无关，供各模块开放接口共用鉴权）。

    管理接口 /v1/user/apikey/*（JWT）；消费方以 Bearer sk-xxx 调用各模块
    开放接口（当前：知识库 /v1/kb/open/*、服务代理 /v1/proxy/*），后续新
    模块复用同一密钥与鉴权依赖（utils/api_key_auth.current_api_key）。
    安全口径：库里只存 SHA256 哈希，明文仅在创建响应里出现一次；
    key 归属某后台账号，开放接口以归属者身份判定数据范围。
    （原 tables/api_key.py，2026-11-27 并入本文件，表名与结构不变。）"""
    __tablename__ = "UserApiKey"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), default=None, comment="备注名（如“产线质检系统”）")
    key_hash = Column(String(64), unique=True, index=True, nullable=False, comment="API Key 的 SHA256 十六进制")
    key_prefix = Column(String(16), default=None, comment="明文前 11 位（列表展示辨认用，非机密）")
    created_by = Column(Integer, index=True, nullable=False, comment="归属 User.id（无外键）")
    owner_name = Column(String(64), default=None, comment="归属用户名（冗余展示）")
    status = Column(Integer, default=1, comment="1 启用 / 0 停用（停用即时失效，可恢复）")
    last_used_time = Column(DateTime, default=None, comment="最近一次调用时间")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class KbDataset(Base):
    """知识库表（对应 ragflow 的 Knowledgebase）。

    （原 tables/kb.py，2026-11-27 并入本文件，表名与结构不变。）"""
    __tablename__ = "KbDataset"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), index=True, nullable=False, comment="知识库名称")
    desc = Column(String(512), default=None, comment="描述")
    created_by = Column(Integer, index=True, default=None, comment="创建者 User.id（无外键）；库归创建者私有，admin 不代改代删")
    owner_name = Column(String(64), default=None, comment="创建者用户名（冗余，admin 列表展示归属）")
    embd_id = Column(String(128), default=None, comment="嵌入模型名（config.yaml kb.embedding.models 的键）")
    embd_dim = Column(Integer, default=1024, comment="向量维度（建库后不可变更，ES 向量列按维分列）")
    parser_id = Column(String(32), default="General", comment="默认切片方法（对齐 ragflow parser_id），文档未单独指定时继承")
    chunk_token_num = Column(Integer, default=256, comment="分块目标 token 数")
    similarity_threshold = Column(Float, default=0.2, comment="检索相似度阈值")
    rerank_limit = Column(Integer, default=64, comment="检索候选命中上限（融合截断/rerank 条数，8~256）")
    vision_config = Column(JSON, default=None, comment="PDF 图像分析库级覆盖：{page_ocr: all|scan|off, photo_describe: bool}，缺省跟随 config kb.vision")
    vector_similarity_weight = Column(Float, default=0.3, comment="融合打分中向量分量权重（其余为全文 BM25 归一权重）")
    doc_num = Column(Integer, default=0, comment="文档数（冗余计数）")
    chunk_num = Column(Integer, default=0, comment="chunk 数（冗余计数）")
    token_num = Column(Integer, default=0, comment="token 总数（冗余计数）")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class KbDocument(Base):
    """知识库文档表（对应 ragflow 的 Document）。

    （原 tables/kb.py，2026-11-27 并入本文件，表名与结构不变。）"""
    __tablename__ = "KbDocument"

    id = Column(Integer, primary_key=True, index=True)
    kb_id = Column(Integer, index=True, nullable=False, comment="所属知识库id（KbDataset.id，无外键）")
    name = Column(String(256), nullable=False, comment="文件名")
    file_type = Column(String(32), default=None, comment="扩展名：txt|md|pdf|docx")
    size = Column(Integer, default=0, comment="文件字节数")
    location = Column(String(512), default=None, comment="MinIO 对象 key")
    # 状态机与 ragflow Document.run/progress 对齐：0 未解析 / 1 解析中 / 2 已取消 / 3 完成 / -1 失败
    run = Column(Integer, index=True, default=0, comment="0未解析|1解析中|2取消|3完成|-1失败")
    progress = Column(Float, default=0.0, comment="解析进度 0~1（失败时为 -1）")
    progress_msg = Column(Text, default=None, comment="解析过程/错误信息")
    parser_id = Column(String(32), default=None, comment="切片方法（对齐 ragflow parser_id）：General|Q&A|Manual|Paper|Book|Laws|One|Tag，缺省 General")
    parser_config = Column(JSON, default=None, comment="文档级解析参数（chunk_token_num 覆盖库级）")
    available = Column(Boolean, default=True, comment="是否启用（停用后其 chunk 在 ES 置 available_int=0，不参与检索）")
    chunk_num = Column(Integer, default=0, comment="chunk 数")
    token_num = Column(Integer, default=0, comment="token 数")
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class ProxyEndpoint(Base):
    """第三方服务反向代理端点（modules/service_proxy 统一管理，2026-11-27）。

    把「自身没有真实鉴权」的第三方服务收口到平台入口 /v1/proxy/{name} 后
    统一以平台 apikey（UserApiKey，Authorization: Bearer sk-xxx）放行：
      - protocol=http 的端点转发任意 HTTP 请求（流式透传，multipart/JSON 均可）；
      - protocol=ws   的端点做 WebSocket 双向透传。
    每个第三方接口一行（同一服务的 WS 与 HTTP 是两个端点、两行记录）。

    upstream_url 含 scheme 不带尾斜杠（ws 端点写 ws:// 或 wss://）；
    upstream_path 为上游路径，可含 ?query，支持占位符：
      {uid}  调用方 query 的 uid，缺省用 apikey 归属者名（URL 编码后代入）
    auth_required=False 的端点免鉴权直接转发（默认必须开鉴权，仅用于
    上游自带鉴权且凭证在路径/头里透传的场景）。
    status=off_shelf 的端点拒绝服务（404），与上下架全局语义一致。
    """
    __tablename__ = "ProxyEndpoint"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(64), unique=True, index=True, nullable=False,
                  comment="端点标识（对外 URL /v1/proxy/{name}，小写字母/数字/-/_）")
    desc = Column(String(256), default=None, comment="端点描述")
    category = Column(String(32), index=True, default="ASR", comment="服务类别（展示分组用，如 ASR|TTS|LLM）")
    protocol = Column(String(8), nullable=False, default="http", comment="协议：http（含 https 转发）| ws")
    upstream_url = Column(String(256), nullable=False, comment="上游服务地址（含 scheme，不带尾斜杠）")
    upstream_path = Column(String(256), nullable=False, comment="上游路径（可含 ?query，支持 {uid} 占位符）")
    forward_query = Column(Boolean, default=False, comment="是否把调用方 query 原样带到上游（默认否，防 apikey 等参数泄露给第三方）")
    auth_required = Column(Boolean, default=True, comment="是否要求平台 apikey（Bearer sk-xxx）鉴权")
    status = shelf_status()
    create_time = Column(DateTime, default=lambda: beijing_now())
    update_time = Column(DateTime, default=lambda: beijing_now(), onupdate=lambda: beijing_now())
    is_delete = Column(Boolean, index=True, default=False, comment="该条记录是否已被删除")


class ProxyApiCallLog(Base):
    """服务代理 API Key 调用审计日志。

    只保存 API Key 的 id/名称/前缀，不保存明文 key；endpoint_desc 保存调用时的
    描述快照，端点后续改名或删除不影响历史记录。无外键约束。
    """
    __tablename__ = "ProxyApiCallLog"

    id = Column(Integer, primary_key=True, index=True)
    endpoint_id = Column(Integer, index=True, nullable=False, comment="ProxyEndpoint.id（无外键）")
    endpoint_name = Column(String(64), nullable=False, comment="调用时的端点标识")
    endpoint_desc = Column(String(256), default=None, comment="调用时的 ProxyEndpoint.desc 快照")
    protocol = Column(String(8), nullable=False, comment="协议：http|ws")
    api_key_id = Column(Integer, index=True, nullable=False, comment="UserApiKey.id（无外键）")
    api_key_name = Column(String(64), default=None, comment="API Key 名称")
    key_prefix = Column(String(16), nullable=False, comment="API Key 展示前缀，非明文密钥")
    owner_name = Column(String(64), nullable=True, comment="API Key 归属用户名")
    call_time = Column(DateTime, index=True, nullable=False, default=lambda: beijing_now(),
                       comment="调用开始时间（北京时间）")
    duration_ms = Column(Float, nullable=False, comment="调用时长（毫秒）")
