# -*- coding: utf-8 -*-
from typing import Union
from pydantic import BaseModel, Field


class AddProxyEndpointModel(BaseModel):
    name: str
    protocol: str
    upstream_url: str
    upstream_path: str
    desc: Union[str, None] = None
    category: Union[str, None] = "ASR"
    forward_query: Union[bool, None] = False
    auth_required: Union[bool, None] = True


class UpdateProxyEndpointModel(BaseModel):
    name: Union[str, None] = None
    protocol: Union[str, None] = None
    upstream_url: Union[str, None] = None
    upstream_path: Union[str, None] = None
    desc: Union[str, None] = None
    category: Union[str, None] = None
    forward_query: Union[bool, None] = None
    auth_required: Union[bool, None] = None


class ProxyCallLogQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    size: int = Field(default=20, ge=1, le=100)
