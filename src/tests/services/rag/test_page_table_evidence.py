"""仅使用原创文字样例核对页表完整性。"""

import unittest

from deeptutor.services.rag.pipelines.llamaindex.page_table_evidence import (
    PAGE_FAULT_UNRESOLVED,
    PAGE_TABLE_MISSING,
    page_table_notice,
)


class PageTableEvidenceTests(unittest.TestCase):
    def test_image_placeholder_and_unmatched_request_cannot_supply_mapping(self):
        for query, body in (
            ("请解释计算题第1题", "1. 进程的页表如下图所示。求物理地址。"),
            ("计算题第2题", "页 表 如 下。\n[图片]\n逻辑地址为 1350。"),
            ("给出第3题答案", "下表是某进程的页表。求对应的物理地址。"),
            ("请根据页表计算 1450 和 2550 的物理地址", ""),
            ("已知页长1KB，逻辑地址1350对应的物理地址是多少？", ""),
        ):
            with self.subTest(query=query):
                self.assertEqual(page_table_notice(query, body), PAGE_TABLE_MISSING)
        for term in ("原页", "补充", "页号", "页内偏移", "不能套用"):
            self.assertIn(term, PAGE_TABLE_MISSING)

    def test_non_mapping_questions(self):
        for query in (
            "页表的作用是什么？", "页表项共4字节，计算页表空间大小。",
            "如何根据页表计算物理地址？", "下图是进程调度表，请求平均周转时间。",
            "页长为1KB，求逻辑地址1350的页内偏移。",
        ):
            with self.subTest(query=query):
                self.assertIsNone(page_table_notice(query, ""))

    def test_decimal_targets_must_all_be_covered_without_conflict(self):
        query = "计算逻辑地址 1570 和 2890 对应的物理地址"
        stem = "页长为1 KiB，页表如下。页号1对应页框号3。"
        self.assertEqual(page_table_notice(query, stem), PAGE_TABLE_MISSING)
        self.assertIsNone(page_table_notice(query, stem + "页号2对应页框号4。"))
        self.assertEqual(
            page_table_notice(query, stem + "页号1对应页框号2。页号2对应页框号4。"),
            PAGE_TABLE_MISSING,
        )
        self.assertIsNone(page_table_notice(query, "页大小1024字节，页表如下：1→3，2→4。"))

    def test_textual_fault_belongs_to_one_page_only(self):
        body = "页长1KB，页表如下。页号1对应页框4，存在位为1。页号2对应页框3，存在位为0。"
        self.assertIsNone(page_table_notice("求逻辑地址1460的物理地址", body))
        self.assertEqual(
            page_table_notice("求逻辑地址2355的物理地址", body), PAGE_FAULT_UNRESOLVED
        )

    def test_invalid_entry_even_with_old_frame_requires_new_frame(self):
        body = "页面大小1KB，页表如下。\n| 页号 | 存在位 | 物理块号 |\n|---|---|---|\n"
        body += "| 1 | 1 | 0 |\n| 2 | 0 | 7 |"
        self.assertIsNone(page_table_notice("求逻辑地址1365的物理地址", body))
        query = "求逻辑地址2580的物理地址"
        self.assertEqual(page_table_notice(query, body), PAGE_FAULT_UNRESOLVED)
        self.assertIsNone(page_table_notice(query, body + "\n缺页后将该页调入页框号6。"))
        self.assertIn("缺页", PAGE_FAULT_UNRESOLVED)
        self.assertIn("调入", PAGE_FAULT_UNRESOLVED)
