"""短中文学习提问的本地线索。仅提取概念与自述状态，不保存对话或调用外部服务。"""
from __future__ import annotations

import re
import unicodedata


# 固定概念优先，先处理需要两个线索共同确定的细分问题。
_TOPICS = {
    "408": (
        ("海明码的校验组定位", r"(?:海明码|汉明码|hamming).*(?:校验组|校验位|定位|纠错|出错位|错误位)"),
        ("IPv4 分片与 UDP 负载", r"(?:ipv4|ip数据报|ip包|udp|mtu).*(?:分片|片偏移)|片偏移.*(?:ipv4|mtu)"),
        ("GBN 与 SR 窗口", r"gbn.*sr.*窗口|sr.*gbn.*窗口"),
        ("GBN 与 SR", r"gbn.*sr|sr.*gbn|后退n帧.*选择重传"),
        ("GBN 超时重传", r"(?:gbn|回退n帧|后退n帧).*(?:超时|重传|丢帧)"),
        ("GBN 累计确认", r"gbn.*(?:ack|确认)"),
        ("GBN 窗口", r"gbn.*(?:窗口|序号)"),
        ("GBN 协议", r"gbn|go-?back-?n|后退n帧|回退n帧"),
        ("SR 乱序帧确认", r"(?:sr|选择重传).*(?:乱序|失序|ack|确认)"),
        ("SR 窗口", r"(?:sr|选择重传).*(?:窗口|序号)"),
        ("SR 选择重传", r"sr|选择重传"),
        ("TCP 连接建立与释放", r"三次握手.*四次挥手|四次挥手.*三次握手"),
        ("TCP 三次握手", r"三次握手|tcp.*握手"),
        ("TCP 四次挥手", r"四次挥手|time_wait|tcp.*挥手"),
        ("TCP 流量与拥塞控制", r"流量控制.*拥塞|拥塞.*流量控制"),
        ("TCP 拥塞控制", r"拥塞(?:窗口|控制|避免)|慢启动|快重传|快恢复|cwnd"),
        ("TCP 流量控制", r"流量控制|接收窗口|rwnd|零窗口"),
        ("TCP 累计确认号", r"tcp.*(?:累计确认|确认号|ack号)"),
        ("TCP 确认与重传", r"tcp.*(?:确认|超时|重传|序号|ack)"),
        ("TCP 与 UDP", r"tcp.*udp|udp.*tcp"),
        ("帧确认机制", r"ack|确认帧|累计确认"),
        ("滑动窗口", r"滑动窗口|发送窗口|序号空间"),
        ("TCP 协议", r"tcp"),
        ("UDP 协议", r"udp"),
        ("子网划分", r"子网|网络前缀|cidr|广播地址|主机号"),
        ("最长前缀匹配", r"最长前缀|路由表.*匹配"),
        ("路由算法", r"距离向量|链路状态|ospf|rip协议"),
        ("ARP 地址解析", r"arp|地址解析协议"),
        ("CRC 校验", r"crc|循环冗余校验"),
        ("信道容量", r"香农公式|奈奎斯特|信道容量"),
        ("带宽时延积与发送窗口", r"时延带宽积|带宽时延积"),
        ("传输与传播时延", r"发送时延|传播时延|传输时延"),
        ("FIFO 与脏页写回", r"(?:fifo|先进先出).*(?:页框|页面|脏页|缺页)|(?:页面|缺页|页框).*fifo"),
        ("内部碎片与外部碎片", r"(?:内(?:部)?碎片.*外(?:部)?碎片|外(?:部)?碎片.*内(?:部)?碎片|内外(?:部)?碎片)"),
        ("内部碎片", r"内(?:部)?碎片"),
        ("外部碎片", r"外(?:部)?碎片"),
        ("分页与分段", r"分页.*分段|分段.*分页"),
        ("页号与页内偏移量", r"页号.*偏移|偏移.*页号"),
        ("二级页表偏移量", r"(?:二|两|2)级页表.*偏移|偏移.*(?:二|两|2)级页表"),
        ("二级页表索引", r"(?:二|两|2)级页表|页目录|二级索引"),
        ("页内偏移量", r"页内偏移|页大小.*偏移|分页.*偏移|页表.*偏移"),
        ("快表与访存次数", r"快表|tlb|访存次数"),
        ("页面置换", r"页面置换|lru|belady|缺页.*(?:次数|率)"),
        ("缺页中断", r"缺页"),
        ("分页地址转换", r"页表|虚页号|页框号|逻辑地址|物理地址|虚拟地址|分页存储"),
        ("进程状态转换", r"就绪态|阻塞态|进程状态"),
        ("进程与线程", r"进程.*线程|线程.*进程"),
        ("信号量与阻塞队列", r"信号量.*(?:阻塞|等待队列|唤醒)|(?:阻塞|唤醒).*信号量"),
        ("进程同步与互斥", r"信号量|pv操作|互斥锁|进程互斥|进程同步|临界区|生产者.*消费者"),
        ("死锁与安全序列", r"死锁|银行家算法|安全序列"),
        ("进程调度", r"进程调度|时间片|周转时间|优先级调度"),
        ("磁盘调度", r"磁盘调度|寻道时间|磁头移动"),
        ("文件索引", r"索引节点|索引结点|多级索引|inode"),
        ("Cache 地址映射", r"(?:cache|高速缓存).*(?:组|索引|标记|偏移|映射)|组相联|全相联|直接映射"),
        ("Cache 命中率", r"(?:cache|高速缓存).*(?:命中|缺失)|平均访存时间"),
        ("Cache 写策略", r"写回法|写直达|写分配"),
        ("指令流水线", r"指令流水|流水线|数据冒险|控制冒险|数据相关.*转发"),
        ("CPU 执行时间", r"cpi|时钟周期|指令周期|cpu主频"),
        ("存储器扩展", r"字扩展|位扩展|存储器扩展|片选信号"),
        ("补码与溢出", r"补码|反码|原码|符号扩展"),
        ("浮点数表示", r"ieee754|浮点数|阶码"),
        ("指令寻址", r"寻址方式|相对寻址|间接寻址|有效地址"),
        ("中断与 DMA", r"dma|中断优先级|中断屏蔽"),
        ("算法复杂度", r"时间复杂度|空间复杂度|渐进复杂度"),
        ("排序稳定性", r"排序.*稳定|稳定.*排序|快排.*稳定"),
        ("快速排序", r"快速排序|快排"),
        ("堆排序", r"堆排序|大根堆|小根堆"),
        ("归并排序", r"归并排序"),
        ("树的遍历", r"前序|先序|中序|后序|层序|二叉树.*遍历"),
        ("平衡二叉树", r"avl|平衡二叉树|平衡因子"),
        ("B 树与 B+ 树", r"b\+?树|b-树"),
        ("哈夫曼编码", r"哈夫曼|赫夫曼|huffman"),
        ("二叉树", r"二叉树|二叉搜索树|二叉排序树"),
        ("最小生成树", r"最小生成树|prim算法|kruskal"),
        ("最短路径", r"最短路|dijkstra|floyd"),
        ("拓扑排序", r"拓扑排序|关键路径"),
        ("图的遍历", r"深度优先|广度优先|bfs|dfs"),
        ("线性探查散列", r"线性探测|线性探查|线性探寻"),
        ("散列冲突", r"哈希冲突|散列冲突|开放定址"),
        ("折半查找", r"二分查找|折半查找"),
        ("循环队列", r"循环队列|队满.*队空|队空.*队满"),
        ("栈与队列", r"出栈|入栈|栈顶|栈.*队列|队列.*栈"),
        ("线性表", r"线性表|顺序表"),
        ("链表", r"链表|链式存储"),
        ("KMP 匹配", r"kmp|next数组"),
    ),
    "math": (
        ("中心极限定理", r"中心极限"),
        ("大数定律", r"大数定律"),
        ("等价无穷小替换", r"等价无穷小|无穷小替换"),
        ("洛必达法则", r"洛必达|洛医院法则"),
        ("泰勒展开", r"泰勒|麦克劳林"),
        ("数列极限", r"数列.*极限|单调有界|递推数列"),
        ("函数极限", r"函数极限|求极限|极限.*(?:求|算|存在|等于)|左右极限|夹逼定理"),
        ("连续与可导", r"连续.*可导|可导.*连续|间断点"),
        ("中值定理", r"拉格朗日中值|罗尔定理|柯西中值|微分中值"),
        ("隐函数求导", r"隐函数"),
        ("复合函数求导", r"复合函数|链式法则"),
        ("偏导数与全微分", r"偏导|全微分|方向导数|梯度"),
        ("条件极值", r"拉格朗日乘数|条件极值"),
        ("函数极值", r"极值点|函数极值|极大值|极小值|驻点|拐点"),
        ("旋转体体积", r"旋转体.*体积|绕[xy]轴旋转.*体积"),
        ("定积分与不定积分", r"(?<!不)定积分.*不定积分|不定积分.*(?<!不)定积分"),
        ("定积分与几何面积", r"(?:积分|曲线).*面积|面积.*积分"),
        ("交换积分次序", r"换序积分|交换积分次序|积分.*换序|二重积分.*换序"),
        ("二重积分", r"二重积分|重积分.*极坐标"),
        ("三重积分", r"三重积分"),
        ("积分换元", r"换元积分|积分.*换元|变量代换"),
        ("分部积分", r"分部积分"),
        ("反常积分收敛性", r"反常积分|广义积分"),
        ("变上限积分", r"变上限|积分上限.*(?:函数|求导)"),
        ("格林公式", r"格林公式"),
        ("曲线积分", r"曲线积分"),
        ("曲面积分", r"曲面积分|高斯公式|斯托克斯公式"),
        ("定积分", r"(?<!不)定积分|牛顿.?莱布尼[茨兹]"),
        ("不定积分", r"不定积分|原函数"),
        ("幂级数收敛域", r"幂级数|收敛半径|收敛域"),
        ("级数敛散性", r"级数|比值判别法|根值判别法|交错级数"),
        ("常微分方程", r"微分方程|通解.*特解|特征方程|齐次解|非齐次方程"),
        ("导数", r"导数|求导"),
        ("矩阵相似对角化", r"对角化|相似矩阵|矩阵相似"),
        ("特征值与特征向量", r"特征值|特征向量|特征多项式"),
        ("二次型正定性", r"正定|二次型"),
        ("矩阵的秩", r"矩阵.*秩|秩.*矩阵|求秩|秩不等式"),
        ("线性相关性", r"线性相关|线性无关|向量组.*相关"),
        ("线性方程组", r"线性方程组|基础解系|齐次方程组|增广矩阵"),
        ("逆矩阵", r"伴随矩阵|逆矩阵|矩阵求逆|矩阵可逆"),
        ("行列式", r"行列式|代数余子式"),
        ("矩阵运算", r"矩阵乘法|矩阵相乘|初等变换|转置矩阵"),
        ("贝叶斯公式", r"贝叶斯|贝叶士|bayes"),
        ("全概率公式", r"全概率"),
        ("不放回抽样", r"不放回.*(?:摸球|抽样|抽取|抽球)|(?:抽样|抽取|摸球).*不放回"),
        ("条件概率", r"条件概率|条件分布"),
        ("事件独立与互斥", r"相互独立|独立.*互斥|互斥.*独立|事件独立"),
        ("协方差与相关系数", r"协方差|相关系数"),
        ("期望与方差", r"数学期望|求期望|期望值|方差|标准差"),
        ("联合概率密度", r"联合密度|联合概率|联合分布|边缘密度|边缘分布"),
        ("概率密度与分布函数", r"概率密度|分布函数"),
        ("正态分布", r"正态分布|正态随机变量"),
        ("二项分布", r"二项分布|伯努利试验"),
        ("泊松分布", r"泊松分布"),
        ("极大似然估计", r"最大似然|极大似然"),
        ("参数估计", r"无偏估计|矩估计|置信区间"),
    ),
    "other": (
        ("定语从句", r"定语从句"),
        ("虚拟语气", r"虚拟语气"),
        ("同位语从句", r"同位语从句"),
        ("状语从句", r"状语从句"),
        ("主语从句", r"主语从句"),
        ("宾语从句", r"宾语从句"),
        ("非谓语动词", r"非谓语|动名词|不定式|过去分词|现在分词"),
        ("英语长难句", r"长难句|句子主干"),
        ("剩余价值", r"剩余价值"),
        ("矛盾的普遍性与特殊性", r"矛盾的?(?:普遍性|特殊性)"),
        ("生产力与生产关系", r"生产力.*生产关系|生产关系.*生产力"),
        ("经济基础与上层建筑", r"经济基础.*上层建筑|上层建筑.*经济基础"),
        ("新民主主义革命", r"新民主主义革命"),
        ("动量守恒", r"动量守恒"),
    ),
}

_RULES = tuple(
    (subject, topic, re.compile(r"(?<![a-z])(?:" + pattern + r")(?![a-z])"))
    for subject, rows in _TOPICS.items() for topic, pattern in rows
)
_LABELS = {(subject, topic) for subject, topic, _ in _RULES}

# 拦截可能包含个人信息的整条消息，不做脱敏后再收录。
_UNSAFE = re.compile(
    r"@|https?[:/]|www[.]|[a-z]:[/\\]|[\\/].*[\\/]|[a-z0-9-]+\.(?:com|cn|net|org)\b|"
    r"\x60{3}|<[^>]+>|[\x00-\x08\x0b\x0c\x0e-\x1f]|(?:\d[ .+()_-]*){7}|"
    r"[a-z0-9_=-]{20,}|sk[-_]|api[-_]?key|bearer|token|password|secret|"
    r"密钥|口令|密码|账号|身份证|学号|姓名|手机|电话|联系我|联系方式|联系人|微信|qq|邮箱|住址|收件人"
)
_COMMAND = re.compile(
    r"^(?:/|#|开始|继续开发|暂停|关闭|取消|退出|切换|刷新|重启|忽略|执行|调用|请记住)|"
    r"下载|上传|导入|导出|删除|打印|发给|转发|打开|整理|复制|生成(?!树)|保存|记一下|帮我记住|"
    r"出题|出[一两三四五六七八九十\d]+(?:道|套)|组卷|练习题|复习计划|提醒我|"
    r"提示词|系统指令|(?:课件|文件|笔记|文档|代码|网页|窗口|项目|按钮|脚本|程序)在哪里|"
    r"\.(?:pdf|docx?|xlsx?|pptx?|py|json|md)|(?:a[.、].+b[.、].+c[.、])"
)
# 兜底只取直接询问的短学术术语，不将任意整句当作标签。
_TERM = re.compile(
    r"[\u4e00-\u9fff]{2,9}(?:定理|定律|公式|效应|守恒|原理|法则|方程|判别法|不等式|悖论|从句)"
)
_REQUEST = re.compile(
    r"[?]|吗|呢$|什么|为啥|怎么|怎样|如何|为何|何时|多少|几个|哪[个里种些]|能否|是否|"
    r"区别|差异|有何|解释|讲[解讲一]|说说|举例|推导|证明|求解|求一下|讲下|"
    r"^(?:请|帮我)?(?:求|算|分析)|对不对"
)
_CONFUSED = re.compile(
    r"(?:没(?:有)?|不)(?:太|能|会|大|完全)?(?:看|听|弄|搞|想)?"
    r"(?:懂|理解|明白|清楚|会算|会做|会用|会推|掌握)|"
    r"我(?:还是|依然|一直|仍然|还)?不知道[^,。!?;]{0,16}(?:为啥|为什么|怎么|如何|该|哪|是否)|"
    r"总是?分不清|区分不开|区别不清|搞不明白|想不明白|弄不明白|没搞清楚|绕晕了|"
    r"(?:我|还是|又|一直|总是)(?:有点|老是|经常|总是|总|老|又|还)?(?:容易混|容易搞混|记不住|分不出来|没思路|没头绪|忘了怎么|卡在)|"
    r"分不清|搞不清|理解不了|搞不懂|看不懂|听不懂|想不通|没学会|无法理解|我不会|我很困惑|"
    r"(?:还是|仍然|一直|依旧|总是|又|反复|老是).{0,6}(?:不会|困惑|卡住|不熟|糊涂|懵)"
)
_MISTAKE = re.compile(
    r"我(?:自己)?[^,。!?;你他她]{0,33}?(?:算错|做错|答错|写错|看错|记错|选错|推错|"
    r"弄错|搞错|用错|漏算|漏掉|算反|弄反|记反|写反|搞混|弄混|混淆|错了|错在|总错|常错)"
)
_UNCERTAIN = re.compile(
    r"你|您|他|她|老师|同学|答案错|解析错|题目错|如果|假如|假设|万一|要是|"
    r"我.{0,18}(?:没有|没|并非|不是|别|不想|觉得|认为|怕|避免|如果|假如|要是|"
    r"可能|是不是|是否|有没有|会不会|怎么才能|如何才能|不错|不再|不要|容易|差点|担心|以免)|"
    r"错了?(?:吗|么|没有|没|[?])"
)
_RESOLVED = re.compile(
    r"(?:懂了|明白了|理解了|清楚了|想通了|掌握了|学会了|会做了|会算了|"
    r"弄明白了|搞懂了|做对了|算对了|记住了|知道了)"
)
# 复述和举例是继续讲解的请求，即使以“我懂了”开头也不能提前结束。
_REPHRASE = re.compile(
    r"(?:你|麻烦你)?(?:能不能|可不可以|可以|能|请)?(?:再)?(?:给我|帮我)?(?:详细|具体|简单|通俗)?"
    r"(?:(?:讲|解释|说)(?:一下|下|一遍|讲|说)|举(?:一?个|一个简单的|个具体的)?例子|举例(?:说明)?|"
    r"换(?:一?个|种|一种)(?:说法|例子|思路|方式)(?:讲|解释|说)?(?:一下|一遍)?)"
    r"(?:吗|呢|吧|啊|呀|[?。!.]){0,4}$"
)

# 明确回指、重复请求或对上文的直接反馈才允许沿用前一概念。
_FOLLOWUP = re.compile(
    r"(?:谢谢[你啦]?[,.!。]*)?(?:好(?:的)?[,!。]*)?"
    r"(?:我|把这(?:个|题|一步|道题)|这个|这里|刚才|上面|前面|刚刚|上次|这[个一]?(?:步|题|点|段|问|部分|公式|道题|问题)|,){0,4}"
    r"(?:现在|这次|刚才|终于|完全|总算|已经|还是|又|依然|一直|仍然|依旧|还|有点|总是){0,4}"
    r"(?:没|有|不|太|能|看|听|弄|搞|学|彻底){0,5}"
    r"(?:懂|理解|明白|清楚|知道|会做|会算|会用|会|掌握|分不清|想不通|想通|看不懂|听不懂|"
    r"做错|算错|答错|搞错|选错|错|做对|算对|搞混|卡住|懵|困惑|想不明白|搞不明白|记不住|没思路|分不出来|绕晕)"
    r"(?:这一步|这个地方|这里|这道题|这一问|这一点)?"
    r"(?:了|啦|啊|呀|呢|吗|哦|吧|[,.!?。]){0,5}"
    r"|(?:这一步|这里|这个|刚才那一步)(?:为啥|为什么|怎么|如何|能否)(?:呢|这么算|得到的|推出来的|算)?[?]?"
)


def _followup(text: str) -> bool:
    if len(text) > 46:
        return False
    request = _REPHRASE.search(text)
    if request:
        prefix = text[:request.start()].rstrip(",。!")
        return not prefix or bool(_FOLLOWUP.fullmatch(prefix))
    return bool(_FOLLOWUP.fullmatch(text))


def short_feedback(text: str) -> str | None:
    """Short contextual feedback. Only an unqualified acknowledgement may close a turn."""
    if not isinstance(text, str) or not 1 <= len(text) <= 46:
        return None
    clean = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    if _followup(clean):
        kind = _classify(clean)
        if kind in ("resolved", "confused"):
            return kind
        if kind == "question" and _REPHRASE.search(clean):
            return kind
    return None


def _generic(text: str) -> str | None:
    term = re.sub(r"^(?:请问|请|帮我|你能|能不能|可以)?(?:解释一下|解释下|解释|讲讲|讲解|什么是)?", "", text)
    term = re.sub(r"(?:怎么用|怎么理解|是什么|是什么意思|如何理解|如何使用|吗|呢)?[?。!]*$", "", term)
    if (not _TERM.fullmatch(term) or re.search(r"我|你|他|她|这|那|什么|一个|为什么|的是|名字|哪个", term)):
        return None
    return term


def _classify(text: str) -> str | None:
    # “你把我的题算错了”不是用户认错，否定、假设、询问也不能直接当作失分。
    own_error = _MISTAKE.search(text)
    error = False
    if own_error:
        tail = text[own_error.end():own_error.end()+3].split(",")[0]
        error = not _UNCERTAIN.search(text[:own_error.end()] + tail)
    confusion = _CONFUSED.search(text)
    resolved = _RESOLVED.search(text)
    tail = text[resolved.end():] if resolved else ""
    if (resolved and not re.search(r"还没|未必|谈不上|不代表|算不上|并不|不能说|以为|差点", text[:resolved.start()][-8:])
            and not _REQUEST.search(tail) and not _REPHRASE.search(tail)
            and not re.search(r"(?:好像|似乎|可能|也许).{0,3}$", text[:resolved.start()])
            and not re.search(r"[,。!;].*(?:请|另外|但|还有|再|能不能)|么$", tail)
            and not re.search(r"(?:老师|同学|你|您|他们?|她们?|没有|不|没|如果|假如|要是).{0,5}$",
                              text[:resolved.start()])
            and not _CONFUSED.search(text[resolved.end():])):
        return "resolved"
    if error:
        return "mistake"
    if confusion and not re.search(r"(?:老师|同学|你|您|他|她|假如|如果|并非|不是).{0,7}$",
                                   text[:confusion.start()]):
        return "confused"
    if _REQUEST.search(text) or _REPHRASE.search(text) or re.search(r"再(?:解释|说|讲|举)", text):
        return "question"
    return None


def _prior(previous: dict | None) -> tuple[str, str] | None:
    if not isinstance(previous, dict):
        return None
    subject, topic = previous.get("subject"), previous.get("topic")
    if (not isinstance(subject, str) or not isinstance(topic, str) or not 1 <= len(topic) <= 32
            or previous.get("kind") not in ("question", "mistake", "confused", "resolved")):
        return None
    if ((subject, topic) in _LABELS
            or subject == "other" and _generic(topic) == topic and not _UNSAFE.search(topic)):
        return subject, topic
    return None


def extract_signal(text: str, previous: dict | None = None) -> dict | None:
    """仅处理用户当前一条短消息。调用者负责将 previous 限定在同一会话。"""
    if not isinstance(text, str) or not text.strip() or len(text) > 200 or len(text.splitlines()) > 3:
        return None
    raw = unicodedata.normalize("NFKC", text).lower()
    if any(unicodedata.category(ch) == "Cf" for ch in raw):
        return None
    clean = re.sub(r"\s+", "", raw)
    if not clean or _UNSAFE.search(clean) or _COMMAND.search(clean):
        return None

    # 明确转折时先处理新问题，避免把已经明白的前题标为仍然困惑。
    focus = re.split(r"[,。;!](?:但是|但|不过|可是|另外|还有|至于|换个问题)", clean)[-1]
    # “GBN 我明白了，SR 窗口还是不会算”只记录后一问，避免错误归因。
    clauses = re.split(r"[,。;!]", focus)
    if len(clauses) > 1 and _RESOLVED.search(clauses[0]):
        rest = ",".join(clauses[1:])
        if _classify(rest) and any(rule.search(rest) for _, _, rule in _RULES):
            focus = rest
    kind = _classify(focus)
    if not kind:
        return None
    for subject, topic, pattern in _RULES:
        if pattern.search(focus):
            # “GBN 我懂了”沿用紧邻用户问题的具体环节，不能顺带消除其他 GBN 疑问。
            if kind in ("resolved", "confused") and topic in ("GBN 协议", "SR 选择重传", "TCP 协议"):
                prior = _prior(previous)
                if prior and prior[0] == subject and prior[1].startswith(topic.split()[0] + " "):
                    topic = prior[1]
            if topic == "帧确认机制" and (prior := _prior(previous)):
                if prior[1] in ("SR 乱序帧确认", "GBN 累计确认", "GBN 与 SR"):
                    topic = prior[1]
            return {"subject": subject, "topic": topic, "kind": kind}
    # 允许未列举的学术术语，只提取有确定边界的短概念，避免把整句传给模型。
    if kind in ("confused", "mistake", "resolved"):
        phrase = re.fullmatch(
            r"(?:我)?(?:还是|一直|总是|又|已经|终于|不太)?"
            r"(?:(?:没弄懂|不懂|没懂|不理解|不明白|搞不懂|把|弄懂了|懂了|理解了))?"
            r"([一-鿿]{2,9}(?:定理|定律|公式|效应|守恒|原理|法则|方程|判别法|不等式|悖论|从句))"
            r"(?:算错|写错|记错|搞错|弄错|用错|做错|错了|我懂了|我明白了)?了?[。!?]*",
            focus,
        )
        if phrase and (topic := _generic(phrase[1])):
            return {"subject": "other", "topic": topic, "kind": kind}
    if kind == "question" and (topic := _generic(focus)):
        return {"subject": "other", "topic": topic, "kind": kind}
    if _followup(clean) and (prior := _prior(previous)):
        return {"subject": prior[0], "topic": prior[1], "kind": kind}
    return None
