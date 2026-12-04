"""flow_product_overview 设备编号快照必须与内部 ID 同步。"""

from __future__ import annotations

from py_server.repositories import flow_store, report_details_store
from py_server.repositories.base import with_conn
from tests.helpers import push_result


def test_refresh_overview_snapshot_writes_device_code(client, seeded_master):
    with with_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO needle_beds (needle_bed_code, needle_bed_name, unit_count, enabled) VALUES ('F100-1','F100-1',1,1)")
        conn.execute("INSERT OR IGNORE INTO flow_workpieces (barcode, component_id, component_code, workpiece_status, is_locked) VALUES ('SNAP-0001', 1, 'P-1001', 'PENDING', 0)")
        conn.execute("INSERT OR IGNORE INTO flow_product_overview (workpiece_id, process_id, process_code, flow_status) VALUES ((SELECT id FROM flow_workpieces WHERE barcode='SNAP-0001'), 1, 'PROC-001', 'IN_PROCESS')")
    push_result(client, "SNAP-0001", "TEST-01")
    with with_conn() as conn:
        records = report_details_store.list_records(barcode="SNAP-0001", conn=conn)
        assert records
        flow_store.refresh_overview_snapshot(conn, barcode="SNAP-0001")
    row = flow_store.get_overview_by_barcode("SNAP-0001")
    assert row and row["last_test_device_id"]
    assert row["last_test_device_code"] == "TEST-01"


def test_backfill_overview_device_code(client, isolated):
    with with_conn() as conn:
        conn.execute("INSERT INTO devices (device_code, device_name, enabled) VALUES ('D-BACKFILL','D-BACKFILL',1)")
        conn.execute("INSERT INTO components (component_code, component_name, enabled) VALUES ('C-BACKFILL','C-BACKFILL',1)")
        conn.execute("INSERT INTO processes (process_code, process_name, component_no, enabled) VALUES ('P-BACKFILL','P-BACKFILL',1,1)")
        conn.execute("INSERT INTO flow_workpieces (barcode, component_id, component_code, workpiece_status, is_locked) VALUES ('BF-0001',1,'C-BACKFILL','PENDING',0)")
        conn.execute("INSERT INTO flow_product_overview (workpiece_id, process_id, process_code, flow_status, last_test_device_id, last_test_device_code) VALUES (1,1,'P-BACKFILL','IN_PROCESS',1,NULL)")
    assert flow_store.backfill_overview_device_code() == 1
    with with_conn() as conn:
        assert conn.execute("SELECT last_test_device_code FROM flow_product_overview").fetchone()[0] == "D-BACKFILL"


def test_route_log_links_test_record(client, seeded_master):
    with with_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO needle_beds (needle_bed_code, needle_bed_name, unit_count, enabled) VALUES ('F100-1','F100-1',1,1)")
        conn.execute("INSERT OR IGNORE INTO flow_workpieces (barcode, component_id, component_code, workpiece_status, is_locked) VALUES ('LINK-0001', 1, 'P-1001', 'PENDING', 0)")
        conn.execute("INSERT OR IGNORE INTO flow_product_overview (workpiece_id, process_id, process_code, flow_status) VALUES ((SELECT id FROM flow_workpieces WHERE barcode='LINK-0001'), 1, 'PROC-001', 'IN_PROCESS')")
        conn.execute("INSERT OR IGNORE INTO flow_active_components (workpiece_id, created_at, updated_at) VALUES ((SELECT id FROM flow_workpieces WHERE barcode='LINK-0001'), '', '')")
    push_result(client, "LINK-0001", "TEST-01", is_final_report=True)
    with with_conn() as conn:
        record = conn.execute("SELECT id FROM test_records WHERE barcode='LINK-0001' ORDER BY id DESC LIMIT 1").fetchone()
        log = conn.execute(
            "SELECT test_record_id FROM flow_product_route_logs WHERE workpiece_id=(SELECT id FROM flow_workpieces WHERE barcode='LINK-0001') AND event_type IN ('TEST_PASS','TEST_FAIL') ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert record and log
        assert log[0] == record[0]
        history = client.get(
            "/api/ui/product/report-index", params={"barcode": "LINK-0001"}
        ).json()
        assert [row["record_id"] for row in history] == [record[0]]
