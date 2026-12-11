"""测试数据看板样式和全屏控件。"""

from __future__ import annotations

import streamlit as st


COMPACT_CSS = """
<style>
  /* 条码输入框：通过 key 生成的 .st-key-* 类定位（skill: 不用 data-testid 私有类） */
  [class*='st-key-barcode_'] input {
      font-size:20px !important; font-weight:bold !important; color:#1a73e8 !important;
      height:32px !important; padding:2px 8px !important;
  }
  [class*='st-key-barcode_'] { margin-bottom:0 !important; }
  .product-card { margin:0; padding:0; border:0; }
  .product-header { display:grid; grid-template-columns:minmax(0,1fr) auto minmax(0,1fr); align-items:center; gap:2px; min-height:16px; margin-bottom:2px; white-space:nowrap; }
  .product-label { overflow:hidden; text-overflow:ellipsis; font-size:11px; font-weight:700; }
  .product-status { justify-self:center; padding:1px 5px; border-radius:3px; font-size:9px; font-weight:600; line-height:14px; text-align:center; }
  .product-duration { justify-self:end; color:#667085; font-size:8px; line-height:14px; text-align:right; }
  .barcode-grid { display:grid; grid-template-rows:repeat(4, 52px); grid-auto-flow:row; gap:4px; align-content:start; }
  .barcode-item { display:flex; min-width:0; box-sizing:border-box; flex-direction:column; justify-content:center; padding:3px; border:1px solid #d5d9df; border-radius:6px; background:#ffffff; }
  .product-barcode { display:flex; min-width:0; width:100%; box-sizing:border-box; align-items:center; justify-content:center; overflow:hidden; background:#e5e7eb; color:#111827; padding:2px 8px; border-radius:5px; font-size:16px; font-weight:800; line-height:1.2; text-align:center; }
  [class*='st-key-dashboard_flow_card_'] { padding:0.4rem !important; gap:4px !important; }
  [class*='st-key-dashboard_device_page']:fullscreen {
      width:100vw !important; height:100vh !important; box-sizing:border-box; overflow:auto;
      padding:12px !important; background:var(--background-color, #ffffff) !important;
      color:var(--text-color, #111827) !important;
  }
  [class*='st-key-dashboard_device_page'] { position:relative; }
  [class*='st-key-dashboard_device_page']:fullscreen::backdrop { background:#ffffff !important; }
  .st-key-dashboard_fullscreen_overlay { position:absolute !important; top:30px; right:8px; z-index:20; width:auto !important; }
  .st-key-dashboard_fullscreen_overlay .dashboard-page-toolbar { position:relative; display:flex; align-items:center; justify-content:flex-end; gap:6px; width:auto; transform:translateY(-18px); }
  .dashboard-page-fullscreen-btn { width:80px; min-width:80px; height:32px; box-sizing:border-box; padding:2px 7px; border:1px solid #dcdfe3; border-radius:4px; background:#ffffff; color:#374151; font-size:11px; line-height:18px; cursor:pointer; }
  .dashboard-page-fullscreen-hint { position:absolute; top:100%; right:0; min-height:0; margin-top:1px; color:#dc3545; font-size:9px; text-align:right; white-space:nowrap; }
  [class*='st-key-dashboard_flow_card_'] [class*='st-key-device_enabled_'] { display:none !important; }
  [class*='st-key-dashboard_flow_card_']:has([role='radiogroup'] button:nth-child(4)[aria-checked='true']) [class*='st-key-device_enabled_'] { display:block !important; }
  [class*='st-key-dashboard_card_view_'] button { min-height:29px !important; height:29px !important; padding:0 1px !important; }
  [class*='st-key-dashboard_card_view_'] button p { margin:0 !important; font-size:11px !important; line-height:1 !important; }
  .sortable-component { margin-top:0 !important; background:transparent !important; }
  .sortable-item {
      display:flex !important; align-items:center !important; height:32px !important; min-height:32px !important; box-sizing:border-box !important;
      background:#f0f2f6 !important; color:#000 !important; border-radius:6px !important;
      padding:4px 10px !important; font-weight:700 !important; font-size:13px !important; margin:2px !important;
  }
</style>
"""


def _page_fullscreen_html() -> str:
    """生成设备页整页全屏按钮。"""
    script = """
    <script>
    (() => {
      const btn = document.getElementById('dashboard-page-fullscreen-btn');
      if (!btn || btn.dataset.bound === '1') return;
      btn.dataset.bound = '1';
      btn.onclick = async () => {
        const page = btn.closest('[class*=st-key-dashboard_device_page]');
        const hint = btn.parentElement.nextElementSibling;
        try {
          if (!page) throw new Error('page not found');
          page.onfullscreenchange = () => {
            btn.textContent = document.fullscreenElement === page ? '⛶ 退出全屏' : '⛶ 全屏';
          };
          if (document.fullscreenElement) await document.exitFullscreen();
          else if (page.requestFullscreen) await page.requestFullscreen();
          else throw new Error('fullscreen unsupported');
          hint.textContent = '';
        } catch (err) {
          hint.textContent = '当前浏览器阻止了全屏，请检查浏览器权限';
        }
      };
    })();
    </script>
    """
    return (
        '<div class="dashboard-page-toolbar">'
        '<button type="button" id="dashboard-page-fullscreen-btn" class="dashboard-page-fullscreen-btn">⛶ 全屏</button>'
        '</div>'
        '<div class="dashboard-page-fullscreen-hint"></div>'
        f'{script}'
    )


def _render_fullscreen_overlay() -> None:
    """在设备页标签行右侧显示整页全屏按钮。"""
    with st.container(key="dashboard_fullscreen_overlay"):
        st.html(_page_fullscreen_html(), unsafe_allow_javascript=True)
