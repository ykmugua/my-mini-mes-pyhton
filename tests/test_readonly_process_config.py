"""只读角色下，工艺配置页不显示任何删除按钮。"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

UI_DIR = Path(__file__).resolve().parent / "ui_apps"


def test_process_config_read_only_has_no_delete_buttons(client, seeded_master):
    from py_server import constants

    at = AppTest.from_file(
        str(UI_DIR / "process_config_app.py"),
        default_timeout=90,
    )
    at.session_state["mes_user"] = {
        "username": "viewer",
        "role": constants.ROLE_OPERATOR,
        "display_name": "viewer",
        "enabled": True,
    }
    at.run()

    assert not at.exception, [str(item.value) for item in at.exception]
    for table in at.dataframe:
        assert "删除" not in list(table.value.columns)
