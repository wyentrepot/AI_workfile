from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from mclt_analyzer.address import normalize_meter_addr
from mclt_analyzer.parser import CcoLogParser, parse_log


class ParserTests(unittest.TestCase):
    def test_address_reverse(self):
        self.assertEqual(normalize_meter_addr("660000501101", reverse=True), "011150000066")

    def test_task_frame(self):
        frame = (
            "684f004300000000008511401c01"
            "01020a00061300000101020200010202030000030203000001000401010004040201000403"
            "010414000001010202000102020300ff03020c00000302030200cc16"
        )
        fields = CcoLogParser._decode_task_config(frame)
        self.assertEqual(fields["task_id"], 1)
        self.assertEqual(fields["protocol"], 2)
        self.assertEqual(fields["period"], 10)
        self.assertEqual(len(fields["single_phase_items"]), 6)
        self.assertEqual(len(fields["three_phase_items"]), 4)

    def test_hdc_ack_address_recovery(self):
        frame = "11e20000c1036509000016195000006601010a"
        self.assertEqual(CcoLogParser._decode_hdc_cfg_ack_addr(frame), "161950000066")
        from mclt_analyzer.protocol import parse_hdc_frame
        fields = parse_hdc_frame(frame).fields
        self.assertEqual(fields["display_addr"], "660000501916")
        self.assertEqual(fields["ssn"], 2405)
        self.assertEqual(fields["version"], 1)
        self.assertEqual(fields["header_len"], 15)
        self.assertEqual(fields["task_id"], 1)
        self.assertEqual(fields["result"], 0)
        self.assertEqual(fields["period"], 10)

    def test_report_bcd_freeze_time(self):
        from mclt_analyzer.models import Event, EventType
        event = Event(1, datetime(2026, 7, 10), EventType.REPORT_SENT, "", 1, 1)
        CcoLogParser._decode_report_prefix(event, "689200c30000400000c806201c01052250000066020020141007267300")
        self.assertEqual(event.meter_addr, "052250000066")
        self.assertEqual(event.freeze_time, datetime(2026, 7, 10, 14, 20, 0))

    def test_minimal_flow(self):
        lines = """\
[20260710-13:50:31:944]684f004300000000008511401c0101020a00061300000101020200010202030000030203000001000401010004040201000403
[20260710-13:50:31:955]010414000001010202000102020300ff03020c00000302030200cc16
[20260710-13:50:31:956]1 | info | gw13762.c (1)| p_rx->afn:11,fn:231
[20260710-13:51:00:253]1 | info | gw13762.c (1)| rx task_id 1 meter_cnt 1
[20260710-13:51:00:254]011150000066
[20260710-13:51:00:255]1 | info | gw13762.c (1)| task_id:1,addr cfg meter ok.
[20260710-13:51:00:422]1 | info | aps_mclt_state.c (1)| pro_struct MCLT_TASK_CFG success. 011150000066 task_id:1
[20260710-13:51:01:388]1 | info | aps_intf.c (1)| pAps_rx->src:
[20260710-13:51:01:389]660000501101
[20260710-13:51:01:428]1 | info | aps_stack.c (1)| task_id:1, result:0, ssn:2367, swi_flag:1, period:10
[20260710-14:30:19:428]1 | info | aps_stack.c (1)| recv :data_index->src_addr 011150000066 fz_time 26:07:10:14:20:00
[20260710-14:30:19:429]1 | info | aps_stack.c (1)| data_index->task_id 1 bufflen 115
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.txt"
            path.write_text(lines, encoding="utf-8")
            result = parse_log(path)
        self.assertEqual(result.summary()["task_count"], 1)
        self.assertEqual(result.summary()["meter_count"], 1)
        self.assertEqual(result.summary()["config_success_count"], 1)
        self.assertEqual(result.summary()["data_received_count"], 1)


if __name__ == "__main__":
    unittest.main()
