"""短提问线索的离线回归，全部使用手写合成句。"""
import unittest

from deeptutor.services.practice.question_signals import extract_signal


def signal(subject, topic, kind="question"):
    return {"subject": subject, "topic": topic, "kind": kind}


class QuestionSignalTest(unittest.TestCase):
    def test_requested_examples(self):
        for text, topic in [
            ("GBN超时后为什么要重传所有帧", "GBN 超时重传"),
            ("SR收到乱序帧会立即返回ACK吗", "SR 乱序帧确认"),
            ("二级页表偏移量为什么是10位", "二级页表偏移量"),
        ]:
            self.assertEqual(extract_signal(text), signal("408", topic))
        prompt = "我总是把页号和页内偏移量算错"
        prior = signal("408", "页号与页内偏移量", "mistake")
        self.assertEqual(extract_signal(prompt), prior)
        confused = extract_signal("我还是没懂", prior)
        self.assertEqual(confused, dict(prior, kind="confused"))
        self.assertEqual(extract_signal("这一步我明白了", confused), dict(prior, kind="resolved"))
        self.assertEqual(prior["kind"], "mistake")

    def test_network_and_os_aliases(self):
        for text, topic in [
            ("解释一下 ＧＢＮ 超时后怎么办？", "GBN 超时重传"),
            ("sr 的窗口为什么只能占一半", "SR 窗口"),
            ("GBN 和 SR 的窗口区别", "GBN 与 SR 窗口"),
            ("GBN 采用累计确认吗", "GBN 累计确认"),
            ("TCP 的流量控制和拥塞控制有什么区别", "TCP 流量与拥塞控制"),
            ("讲一下 TCP 的三次握手", "TCP 三次握手"),
            ("怎样求子网掩码", "子网划分"),
            ("TLB 命中后访存次数怎么算", "快表与访存次数"),
            ("两级页表的索引怎么分", "二级页表索引"),
            ("银行家算法如何确定安全序列", "死锁与安全序列"),
            ("PV 操作能否实现进程互斥", "进程同步与互斥"),
            ("LRU 的缺页次数如何计算", "页面置换"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(extract_signal(text), signal("408", topic))

    def test_architecture_and_data_structures(self):
        for text, topic in [
            ("Cache 组相联的标记位怎么算", "Cache 地址映射"),
            ("讲讲 CPI 和主频的关系", "CPU 执行时间"),
            ("补码加法怎么判断溢出？", "补码与溢出"),
            ("流水线为什么出现数据冒险？", "指令流水线"),
            ("如何由前序和中序确定二叉树", "树的遍历"),
            ("最小生成树为什么不唯一", "最小生成树"),
            ("Dijkstra 怎么求最短路径", "最短路径"),
            ("循环队列如何判断队满", "循环队列"),
            ("快排是稳定的吗", "排序稳定性"),
            ("如何求时间复杂度", "算法复杂度"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(extract_signal(text), signal("408", topic))

    def test_math_fine_topics(self):
        for text, topic in [
            ("请解释一下定积分与几何面积的关系", "定积分与几何面积"),
            ("不定积分怎么求", "不定积分"),
            ("定积分和不定积分区别", "定积分与不定积分"),
            ("什么时候可以用洛必达法则", "洛必达法则"),
            ("为什么可以等价无穷小替换", "等价无穷小替换"),
            ("二重积分怎么交换积分次序", "交换积分次序"),
            ("幂级数收敛域端点怎么判断", "幂级数收敛域"),
            ("如何求隐函数的导数", "隐函数求导"),
            ("矩阵的秩怎么计算", "矩阵的秩"),
            ("矩阵可对角化的条件是什么", "矩阵相似对角化"),
            ("齐次方程组怎么求基础解系", "线性方程组"),
            ("特征向量怎么求", "特征值与特征向量"),
            ("什么是正定二次型", "二次型正定性"),
            ("事件独立与互斥有什么区别", "事件独立与互斥"),
            ("讲解一下条件概率和贝叶斯公式", "贝叶斯公式"),
            ("如何求协方差", "协方差与相关系数"),
            ("中心极限定理怎么用", "中心极限定理"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(extract_signal(text), signal("math", topic))

    def test_self_reports_and_uncertainty(self):
        for text in ("条件概率这道题我做错了", "我又把条件概率记反了",
                     "我算错了条件概率，怎么改？", "条件概率我总是选错"):
            with self.subTest(text=text):
                self.assertEqual(extract_signal(text), signal("math", "条件概率", "mistake"))
        for text in ("你算错了", "我觉得你把条件概率算错了", "老师算错了条件概率",
                     "他的条件概率算错了", "我没把条件概率算错", "我并没有算错条件概率",
                     "假如我把条件概率算错了", "我的同学算错了条件概率"):
            with self.subTest(text=text):
                self.assertIsNone(extract_signal(text, signal("math", "条件概率")))
        for text in ("我是不是把条件概率算错了？", "条件概率我做错了吗？",
                     "怎么避免条件概率算错", "你是不是把我的条件概率算错了？",
                     "请再解释一下条件概率"):
            self.assertEqual(extract_signal(text), signal("math", "条件概率"))
        self.assertEqual(extract_signal("协方差我还是不理解"), signal("math", "协方差与相关系数", "confused"))
        self.assertEqual(extract_signal("我终于搞懂了协方差"), signal("math", "协方差与相关系数", "resolved"))
        self.assertEqual(extract_signal("我还没弄明白条件概率"), signal("math", "条件概率", "confused"))

    def test_followup_does_not_guess_or_keep_global_state(self):
        old = extract_signal("GBN 超时后怎么重传？")
        self.assertEqual(extract_signal("请再讲一遍", old), old)
        self.assertEqual(extract_signal("这一步我又做错了", old), dict(old, kind="mistake"))
        self.assertEqual(extract_signal("可以再举个例子吗？", old), old)
        self.assertEqual(extract_signal("我还是没懂贝叶斯公式", old),
                         signal("math", "贝叶斯公式", "confused"))
        self.assertEqual(extract_signal("GBN 我懂了，但贝叶斯公式还是没明白", old),
                         signal("math", "贝叶斯公式", "confused"))
        for text in ("我还是没懂", "这一步我明白了", "请再讲一遍"):
            self.assertIsNone(extract_signal(text))
        for text in ("继续", "谢谢", "好了吗", "为什么？", "你算错了", "我没懂他说的电影",
                     "我不理解明天的安排", "换个话题，我还是没懂", "还有其他建议吗"):
            self.assertIsNone(extract_signal(text, old))
        for previous in (None, {}, "GBN", {"topic": 9}, signal("408", "请联系我"),
                         signal("math", "条件概率", "invalid"), signal("other", "密钥信息定理"),
                         signal("408", "超长"*20)):
            self.assertIsNone(extract_signal("我还是没懂", previous))

    def test_standalone_feedback_does_not_swallow_a_new_request(self):
        from deeptutor.services.practice.question_signals import short_feedback

        self.assertEqual(short_feedback("这一步我明白了。"), "resolved")
        self.assertEqual(short_feedback("我还是没弄懂。"), "confused")
        for text in ("我明白了，但是下一步呢", "我明白了吗？", "我不明白第 2 题", "我懂了。请讲第三题"):
            self.assertIsNone(short_feedback(text))

    def test_short_feedback_preserves_the_specific_question(self):
        old = extract_signal("GBN 超时后怎么重传？")
        for phrase in ("GBN 这个我懂了", "我知道了", "这一步我明白了"):
            self.assertEqual(extract_signal(phrase, old), dict(old, kind="resolved"))
        self.assertEqual(extract_signal("这个没看懂，能详细讲一下吗", old), dict(old, kind="confused"))
        self.assertEqual(extract_signal("我把这个算错了", old), dict(old, kind="mistake"))
        self.assertIsNone(extract_signal("我知道了"))
        self.assertNotEqual(extract_signal("SR 我懂了", old)["topic"], old["topic"])

    def test_rephrase_does_not_close_topic_or_count_as_an_error(self):
        from deeptutor.services.practice.question_signals import short_feedback

        prior = extract_signal("SR收到乱序帧会立即返回ACK吗？")
        for phrase in ("我懂了，再讲一下", "我知道了，你能再举个例子吗？", "请换一种说法", "再解释一遍"):
            with self.subTest(phrase=phrase):
                self.assertEqual(short_feedback(phrase), "question")
                self.assertEqual(extract_signal(phrase, prior), prior)
                self.assertIsNone(extract_signal(phrase))
        for phrase in ("我还是没懂，举个例子吧", "我还是不会啊，能举个例子吗？",
                       "这个我还没弄懂，能不能换个说法？", "我还是不理解这一步"):
            with self.subTest(phrase=phrase):
                self.assertEqual(short_feedback(phrase), "confused")
                self.assertEqual(extract_signal(phrase, prior), dict(prior, kind="confused"))
        self.assertIsNone(extract_signal("我好像懂了", prior))
        self.assertEqual(extract_signal("我懂了，为什么GBN还要重发", prior)["kind"], "question")
        self.assertEqual(extract_signal("GBN我不知道为什么要重传")["kind"], "confused")

    def test_ack_followup_requires_the_matching_protocol(self):
        sr = extract_signal("SR收到乱序帧会立即返回ACK吗？")
        self.assertEqual(extract_signal("那它为什么还能发ACK3？", sr), sr)
        self.assertEqual(extract_signal("为什么GBN只发ACK3？", sr)["topic"], "GBN 累计确认")
        self.assertEqual(extract_signal("为什么只发ACK3？")["topic"], "帧确认机制")
        self.assertEqual(extract_signal("TCP收到ACK3是什么意思？", sr)["topic"], "TCP 确认与重传")

    def test_skip_sensitive_inputs_and_pasted_material(self):
        for extra in ("例子@example.invalid", "https://example.invalid", "138 0000 0000",
                      "电话 000000", "密码:test", "API Key: sample-only", "sk-fake-offline",
                      "token=synthetic", "C:\\demo\\case.pdf", "学号123", "微信 abc",
                      "a"*210, "\n甲\n乙\n丙", "\u200b", "A. 甲 B. 乙 C. 丙 D. 丁"):
            with self.subTest(extra=extra):
                self.assertIsNone(extract_signal("条件概率怎么求？" + extra))
        for text in (None, [], {}, "", "    ", "你好", "条件概率", "今天复习了条件概率",
                     "下载条件概率笔记", "生成一道二级页表题可以吗", "打开GBN课件",
                     "开始复习矩阵的秩", "什么是今天的天气", "条件概率的笔记在哪里？"):
            self.assertIsNone(extract_signal(text))

    def test_mixed_clauses_and_uncertain_mistakes(self):
        self.assertEqual(extract_signal("GBN 我懂了，SR窗口我还是不会算"),
                         signal("408", "SR 窗口", "confused"))
        self.assertEqual(extract_signal("我总是分不清内部碎片和外部碎片"),
                         signal("408", "内部碎片与外部碎片", "confused"))
        self.assertEqual(extract_signal("我容易搞混GBN和SR"), signal("408", "GBN 与 SR", "confused"))
        self.assertEqual(extract_signal("我记不住齐次解怎么求"),
                         signal("math", "常微分方程", "confused"))
        for phrase in ("我差点把条件概率算错了", "我以为条件概率我懂了", "我担心把条件概率算错"):
            self.assertIsNone(extract_signal(phrase), phrase)
        previous = extract_signal("什么是外部碎片？")
        for phrase in ("我还是想不明白", "我又绕晕了", "我没思路"):
            self.assertEqual(extract_signal(phrase, previous), dict(previous, kind="confused"), phrase)

    def test_conservative_generic_term(self):
        for text, topic in (("什么是牛顿第二定律？", "牛顿第二定律"),
                            ("光电效应怎么理解", "光电效应"), ("请解释定语从句", "定语从句")):
            found = extract_signal(text)
            self.assertEqual(found, signal("other", topic))
            self.assertLessEqual(len(found["topic"]), 32)
            self.assertEqual(extract_signal("这一步我明白了", found), dict(found, kind="resolved"))
        for text in ("什么是这个公式？", "帮我解释一下这条定律", "项目进度如何", "今天午饭吃什么"):
            self.assertIsNone(extract_signal(text))


if __name__ == "__main__":
    unittest.main()
