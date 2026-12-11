"""Streamlit 页面入口（st.navigation）。"""

from __future__ import annotations

import streamlit as st

from py_server.ui import common
from py_server.ui import page_process_config
from py_server.ui.dashboard import render as render_dashboard
from py_server.ui.page_product_query import render as render_product_query
from py_server.ui.page_variables import render as render_variables
from py_server.ui.workbench import render as render_workbench
from py_server.ui.registry import registration_hub
from py_server.ui.trace import render as render_trace

st.set_page_config(
    page_title="产线MES管理系统",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)

common.init_session()
common.render_sidebar()

navigation = st.navigation(
    [
        st.Page(
            render_dashboard,
            title="测试数据看板",
            icon="📊",
            url_path="dashboard",
            default=True,
        ),
        st.Page(render_workbench, title="工位操作台", icon="🛠️", url_path="workbench"),
        st.Page(render_trace, title="生产追溯", icon="🔗", url_path="trace"),
        st.Page(
            render_product_query, title="产品查询", icon="🔎", url_path="product_query"
        ),
        st.Page(
            registration_hub.render_page,
            title="注册配置",
            icon="🗂️",
            url_path="registry",
        ),
        st.Page(
            page_process_config.render_page,
            title="工艺配置",
            icon="⚙️",
            url_path="process_config",
        ),
        st.Page(render_variables, title="开放性变量", icon="🔧", url_path="variables"),
    ]
)
navigation.run()
