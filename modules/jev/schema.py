# -*- coding: utf-8 -*-
from typing import List, Union
from pydantic import BaseModel


class JevDecideModel(BaseModel):
    """JEV 单步决策打分入参（协议 jev27-bare-v1）。

    只支持文本决策，kind 固定 choice（noul / score 不在服务支持范围内）。
    字段名与默认值对齐上游 my_tasks/Jev-Api.md；取值合法性由 views 校验，
    以便统一返回 {code:400, msg} 而不是 FastAPI 默认的 422 结构。
    """
    kind: Union[str, None] = "choice"
    question: str
    state: Union[str, None] = None            # 已知事实/上下文，纯文本（上游默认 ""）
    options: List[str]
    thinking: Union[str, None] = "default"    # off | auto | on | default(=off)
    threshold: Union[float, None] = None      # 仅 thinking=auto 用（上游默认 0.8）
    think_budget: Union[int, None] = None     # thinking=on 的生成 token 上限（上游默认 2048）
    return_reasoning: Union[bool, None] = None
    strategy: Union[str, None] = None         # single | tournament | permute（仅选项 >16 生效）
    system2_only: Union[bool, None] = None
    chat_template_kwargs: Union[dict, None] = None
    debug: Union[bool, None] = None
