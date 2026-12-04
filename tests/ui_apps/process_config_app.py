"""AppTest 冒烟：工艺配置页面。"""

from py_server.ui import common
from py_server.ui.pages.process_config import render_page

common.init_session()
render_page()
