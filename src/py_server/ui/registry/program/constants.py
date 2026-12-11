"""程序注册常量与表格列定义。"""

from __future__ import annotations




PULL_LOG_COLUMNS = ["时间", "设备", "产品型号", "程序版本", "SHA256"]


STATUS_LOG_COLUMNS = ["时间", "设备", "产品型号", "上报版本", "可信", "原因"]


COLUMN_ORDER_LOCK_SCRIPT = """
<script>
(() => {
  let attempts = 0;

  const attachColumnOrderLock = () => {
    const scope = document.querySelector(".st-key-program_list_panel");
    const scroller = scope?.querySelector(".dvn-scroller");
    if (!scroller) {
      if (attempts++ < 40) {
        window.setTimeout(attachColumnOrderLock, 50);
      }
      return;
    }
    if (scroller.dataset.columnOrderLocked === "true") {
      return;
    }
    scroller.dataset.columnOrderLocked = "true";

    let dragStart = null;
    let dragMoved = false;
    let suppressClick = false;

    scroller.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) {
        return;
      }
      const rect = scroller.getBoundingClientRect();
      const inHeader = event.clientY - rect.top <= 42;
      const isResizeHandle = scroller.style.cursor === "col-resize";
      dragStart = inHeader && !isResizeHandle
        ? { x: event.clientX, y: event.clientY }
        : null;
      dragMoved = false;
    }, true);

    scroller.addEventListener("pointermove", (event) => {
      if (!dragStart) {
        return;
      }
      if (Math.hypot(event.clientX - dragStart.x, event.clientY - dragStart.y) > 4) {
        dragMoved = true;
      }
      if (dragMoved) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);

    const finishPointerInteraction = (event) => {
      if (dragStart && dragMoved) {
        suppressClick = true;
      }
      dragStart = null;
      dragMoved = false;
    };
    scroller.addEventListener("pointerup", finishPointerInteraction, true);
    scroller.addEventListener("pointercancel", finishPointerInteraction, true);
    scroller.addEventListener("click", (event) => {
      if (suppressClick) {
        event.preventDefault();
        event.stopImmediatePropagation();
        suppressClick = false;
      }
    }, true);
  };

  attachColumnOrderLock();

})();
</script>
"""
