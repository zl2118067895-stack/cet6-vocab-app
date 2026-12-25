"""English prefix / root / suffix morphological analyzer for CET-6 vocabulary.

Provides:
- Curated high-precision morpheme breakdowns for high-frequency CET-6 confusable words
- Rule-based contextual analyzer covering the full 6,700+ CET-6 lexicon
- Explicitly distinguishes for every prefix & suffix:
    1) general_meaning: what the affix usually means in English
    2) contextual_meaning: what role / sense it plays in THIS specific word
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class MorphemePart:
    """One prefix, root, or suffix component of a word."""

    kind: str  # "prefix" | "root" | "suffix"
    text: str
    general_meaning: str
    contextual_meaning: str


@dataclass(slots=True)
class MorphologyBreakdown:
    """Complete morphological analysis of an English word."""

    word: str
    parts: list[MorphemePart] = field(default_factory=list)
    summary: str = ""

    @property
    def has_affix(self) -> bool:
        return any(p.kind in {"prefix", "suffix"} for p in self.parts)


# Theme-aware chip colors for formula display: prefix (amber), root (neutral), suffix (blue/indigo)
MORPHEME_CHIP_STYLES: dict[str, dict[str, tuple[str, str]]] = {
    "light": {
        "prefix": ("#FFF1E6", "#C2410C"),
        "root": ("#F1F5F9", "#1E293B"),
        "suffix": ("#EEF2FF", "#3730A3"),
    },
    "dark": {
        "prefix": ("#452616", "#FDBA74"),
        "root": ("#333842", "#F1F5F9"),
        "suffix": ("#1E2D4D", "#93C5FD"),
    },
}


# Curated prefix table: prefix -> (usual/general meaning, contextual resolver hint list)
# Order matters: longer prefixes checked first.
_PREFIX_TABLE: tuple[tuple[str, str, tuple[tuple[tuple[str, ...], str], ...]], ...] = (
    ("counter", "相反、对抗、反击", ((("反", "抗", "对"), "表示“对抗、反向作用”"),)),
    ("contra", "相反、反对、违背", ((("反", "违", "抵"), "表示“相反、对抗”"),)),
    ("extra", "超出、以外、额外", ((("外", "超", "额外"), "表示“超出常规范围”"),)),
    ("inter", "在……之间、相互", ((("互", "间", "国际", "交"), "表示“彼此之间、交互”"),)),
    ("intra", "在……内部、之内", ((("内",), "表示“在内部”"),)),
    ("micro", "微小的、百万分之一", ((("微", "小"), "表示“微小、精密”"),)),
    ("multi", "多、多种、多重", ((("多",), "表示“多个、多样”"),)),
    ("super", "超级、在……之上、过度", ((("超", "上", "监"), "表示“在上方、超越常规”"),)),
    ("trans", "跨越、转移、转变", ((("转", "跨", "传", "变", "透"), "表示“横跨、转移或转变”"),)),
    ("under", "在……下面、不足、次级", ((("不足", "低"), "表示“程度不足、偏低”"), (("下", "底", "经历"), "表示“在下方、承受”"))),
    ("anti", "反对、抗、防止", ((("反", "抗", "防"), "表示“对抗、阻止”"),)),
    ("auto", "自动、自身、自己", ((("自",), "表示“自身、自动”"),)),
    ("fore", "在前面、预先", ((("前", "预"), "表示“提前、位于前方”"),)),
    ("omni", "全部、无所不……", ((("全", "无所"), "表示“全部、普遍”"),)),
    ("over", "过度、在……上方、跨越", ((("过", "太"), "表示“超出限度、过度”"), (("上", "跨", "克"), "表示“在上方、越过”"))),
    ("post", "在……之后、事后", ((("后", "推迟"), "表示“时间或顺序在后”"),)),
    ("semi", "半、部分", ((("半",), "表示“一半、部分”"),)),
    ("tele", "远距离、远程", ((("远", "电"), "表示“远距离传输”"),)),
    ("abs", "离开、脱离、远离", ((("离", "戒", "弃", "抽"), "表示“远离、抽离”"),)),
    ("com", "共同、一起、完全（加强语气）", ((("共", "合", "同", "聚"), "表示“共同、聚合”"), (("全", "彻", "完全", "补"), "起加强语气作用，表示“完全、彻底”"))),
    ("con", "共同、一起、完全（加强语气）", ((("共", "同", "合", "联"), "表示“共同、合并”"), (("全", "彻", "节", "保"), "起加强语气作用，表示“完全、彻底”"))),
    ("col", "共同、一起（con- 在 l 前变体）", ((("共", "合", "撞", "串"), "表示“共同、聚到一起”"),)),
    ("cor", "共同、相互（con- 在 r 前变体）", ((("共", "相", "正"), "表示“共同、完全”"),)),
    ("dis", "否定/相反、分开/分散、去除", ((("分", "散", "拨", "发"), "表示“分开、分散开来”"), (("不", "失", "去", "反"), "表示“否定、去除或相反”"))),
    ("mis", "错误、不当、坏", ((("误", "错", "不"), "表示“错误、不当”"),)),
    ("non", "非、不、无", ((("非", "不", "无"), "表示“否定、非……”"),)),
    ("out", "向外、超过、胜过", ((("超", "胜"), "表示“超过、胜过”"), (("外", "出"), "表示“向外、外部”"))),
    ("per", "贯穿、自始至终、彻底", ((("彻", "透", "持", "迫"), "表示“自始至终、彻底贯穿”"),)),
    ("pre", "在……之前、预先、提前", ((("先", "前", "预", "处方"), "表示“在前面、提前、预先”"),)),
    ("pro", "向前、公开、支持、代理", ((("禁", "排斥"), "表示“公开宣示（驱逐/禁止）”"), (("前", "进", "促", "推", "起诉"), "表示“向前推进、公开执行”"))),
    ("sub", "在……下面、次级、暗中", ((("下", "潜", "次", "订"), "表示“在下方、从属或签名赞同”"),)),
    ("sus", "在下面托住（sub- 变体）", ((("托", "维持", "支", "疑"), "表示“从下方承托或暗中”"),)),
    ("sur", "在上面、超过（super- 变体）", ((("超", "上", "幸存"), "表示“在上方、超越”"),)),
    ("sym", "共同、相同、一起", ((("共", "同"), "表示“共同、一致”"),)),
    ("syn", "共同、相同、综合", ((("共", "同", "合"), "表示“共同、合成”"),)),
    ("tri", "三、三重", ((("三",), "表示“三”"),)),
    ("uni", "单一、统一", ((("单", "一", "统"), "表示“单一、一致”"),)),
    ("ab", "离开、脱离、偏离", ((("离", "免", "避"), "表示“离开、脱离”"),)),
    ("ac", "朝向、接近、加强（ad- 在 c 前变体）", ((("进入", "访问", "接", "习惯"), "表示“朝向目标、趋近”"),)),
    ("ad", "朝向、接近、使成为（加强语气）", ((("适", "采", "附", "增", "劝"), "表示“朝向……、使趋于……”"),)),
    ("af", "朝向、使产生作用（ad- 在 f 前变体）", ((("影响", "附", "肯"), "表示“作用到……上、加强”"),)),
    ("ap", "朝向、接近（ad- 在 p 前变体）", ((("评", "通知", "申", "近"), "表示“朝向某对象、加强”"),)),
    ("as", "朝向、归于、加强（ad- 在 s 前变体）", ((("归", "保", "评", "赞", "假"), "表示“朝向、加强语气”"),)),
    ("at", "朝向、到达（ad- 在 t 前变体）", ((("达", "获", "归"), "表示“朝向并到达目标”"),)),
    ("bi", "二、双、两", ((("双", "两", "二"), "表示“二、双重”"),)),
    ("de", "向下、离开/去除、否定、加强", ((("剥", "去", "除", "离", "缺"), "表示“去除、剥离、否定”"), (("下", "降", "推迟", "演绎"), "表示“向下、放缓或由大推小”"))),
    ("di", "分开、双、离开", ((("转", "分", "散", "离"), "表示“分岔、离开”"),)),
    ("em", "使进入、使成为（en- 在 b/p/m 前变体）", ((("使", "体", "嵌"), "表示“使进入某状态”"),)),
    ("en", "使成为、置于……之中", ((("使", "确", "增", "赋"), "表示“使成为、确保进入某状态”"),)),
    ("ex", "向外、出、超出、前任", ((("超", "过量"), "表示“超出限度”"), (("外", "出", "扩", "耗"), "表示“向外展开、排出”"))),
    ("il", "否定/不（in- 在 l 前变体）", ((("不", "非", "违"), "表示“否定、不合法/不……”"),)),
    ("im", "否定/不 或 向内/进入（in- 变体）", ((("不", "非", "无"), "表示“否定、不”"), (("入", "进", "移", "迫"), "表示“向内进入或逼近”"))),
    ("in", "向内/进入 或 否定/不 或 加强", ((("不", "非", "无", "缺"), "表示“否定、不”"), (("入", "内", "刻", "倒", "引", "保"), "表示“向内、进入或施加于内”"))),
    ("ir", "否定/不（in- 在 r 前变体）", ((("不", "非", "无"), "表示“否定、不”"),)),
    ("re", "再次/重新 或 向回/相反", ((("回", "退", "留", "反", "抵"), "表示“向回、留回或反对”"), (("再", "重", "恢复", "新"), "表示“再次、重新”"))),
    ("se", "分开、偏离、独自", ((("诱", "偏", "分", "隔"), "表示“偏离正轨、分开”"),)),
    ("un", "否定、不、解开/反转动作", ((("不", "无", "非", "解"), "表示“否定或反转原义”"),)),
    ("a", "离开、处于……状态、朝向", ((("避", "离"), "表示“离开、避开”"), (("归", "上"), "表示“朝向或处于某状态”"))),
    ("e", "向外、出（ex- 简体）", ((("出", "外", "引", "杰", "移"), "表示“向外、突出、迁出”"),)),
)

# Common English roots: root_pattern -> meaning
_ROOT_TABLE: tuple[tuple[str, str], ...] = (
    ("prehens", "抓住、领会（理解/包揽）"),
    ("prehend", "抓住、领会"),
    ("princip", "首要的、第一位的"),
    ("literat", "文字、读写文化"),
    ("tribut", "给予、分配"),
    ("script", "写、刻写"),
    ("scrib", "写、刻写"),
    ("sider", "星辰、仔细思考"),
    ("spect", "看、审视"),
    ("spers", "散开、分布"),
    ("press", "压、抑制"),
    ("struct", "建造、结构"),
    ("strict", "拉紧、限制"),
    ("string", "拉紧、约束"),
    ("tract", "拉、抽、引"),
    ("chron", "时间"),
    ("graph", "写、画、记录"),
    ("psych", "心理、精神"),
    ("termin", "界限、终止"),
    ("simil", "相似、相同"),
    ("simul", "同时、模拟"),
    ("migr", "迁徙、移动"),
    ("serv", "保存、守护、服务"),
    ("tain", "拿住、保持"),
    ("tend", "伸展、趋向"),
    ("tens", "拉紧、张力"),
    ("tent", "拿持、伸展"),
    ("pand", "展开、扩大"),
    ("pend", "悬挂、花费、称重"),
    ("pens", "花费、衡量"),
    ("vert", "转、转向"),
    ("vers", "转、朝向"),
    ("cess", "走、行进"),
    ("ceed", "走、前进"),
    ("cede", "走、让步"),
    ("sume", "拿取、消耗"),
    ("sumpt", "拿取、消费"),
    ("cred", "相信、信任"),
    ("duce", "引导、带来"),
    ("duct", "引导、传导"),
    ("fect", "做、制造、作用"),
    ("fact", "做、制造"),
    ("fici", "做、足够"),
    ("fict", "塑造、虚构"),
    ("liter", "文字、字母"),
    ("sens", "感觉、知觉"),
    ("sent", "感觉、同意"),
    ("scien", "知晓、知道"),
    ("sci", "知道、意识"),
    ("sequ", "跟随、接续"),
    ("secut", "跟随、追究"),
    ("stat", "站立、状态"),
    ("stan", "站立"),
    ("sist", "站立、坚持"),
    ("port", "搬运、携带"),
    ("ject", "投掷、抛出"),
    ("rupt", "打破、断裂"),
    ("dict", "说、宣告"),
    ("lect", "选择、收集、阅读"),
    ("miss", "送出、派遣"),
    ("mitt", "送出、提交"),
    ("mit", "送、发"),
    ("fer", "带来、承载、移动"),
    ("plic", "折叠、卷入"),
    ("ple", "填满、完整"),
    ("pli", "折叠、满足"),
    ("priv", "个人、私有"),
    ("rive", "河流、源头"),
    ("riv", "河流、来源"),
    ("min", "突出、小、逼近"),
    ("lud", "玩弄、提及、戏剧"),
    ("lus", "玩弄、戏弄"),
    ("licit", "允许、合法、引出"),
    ("mor", "风俗、道德、士气"),
    ("sure", "确信、安全"),
    ("apt", "适合的、有能力的"),
    ("ept", "适合的、熟练的"),
    ("opt", "选择"),
    ("ver", "真实"),
    ("vor", "吞吃"),
    ("fin", "界限、结束"),
    ("flu", "流动"),
    ("form", "形状、形成"),
    ("gen", "产生、天生、种类"),
    ("grad", "步、等级"),
    ("gress", "步、行进"),
    ("log", "言语、学科"),
    ("man", "手"),
    ("med", "中间、调解"),
    ("mov", "移动"),
    ("mot", "动、推动"),
    ("mut", "改变"),
    ("nov", "新"),
    ("path", "感受、情感"),
    ("pel", "推、驱使"),
    ("puls", "推动、搏动"),
    ("phon", "声音"),
    ("pos", "放置"),
    ("pon", "放置"),
    ("prob", "测试、证明"),
    ("prov", "证明、检验"),
    ("reg", "直、统治"),
    ("rect", "直、纠正"),
    ("sign", "标记、签署"),
    ("sol", "单独、太阳"),
    ("spir", "呼吸、精神"),
    ("temp", "时间、适度"),
    ("val", "价值、强壮"),
    ("ven", "来、到达"),
    ("vent", "来、发生"),
    ("vid", "看"),
    ("vis", "看、视觉"),
    ("viv", "活、生命"),
    ("voc", "声音、呼唤"),
    ("volv", "滚动、旋转"),
    ("alter", "改变、另一个"),
    ("econom", "经济、家政管理"),
    ("histor", "历史"),
    ("imagin", "想象、形象"),
    ("industr", "勤劳、工业"),
    ("exhaust", "抽干、耗尽"),
    ("contempt", "轻视、鄙视"),
    ("continu", "继续、连续"),
    ("neglig", "忽视、不拾起"),
    ("prais", "价值、评价"),
    ("pris", "抓住、获悉"),
    ("cens", "评定、审查"),
    ("caus", "原因"),
    ("casu", "落下、偶然"),
)

# Suffix table: suffix -> (usual/general meaning, contextual meaning template)
_SUFFIX_TABLE: tuple[tuple[str, str, str], ...] = (
    ("ation", "抽象名词后缀，通常表“行为、过程或结果”", "构成名词，表示该动作的过程或结果"),
    ("ition", "抽象名词后缀，通常表“行为、状态或结果”", "构成名词，表示动作或状态"),
    ("ative", "形容词后缀，通常表“具有……倾向/能力的”", "构成形容词，表示具有该特征或创造力"),
    ("itive", "形容词后缀，通常表“具有……性质的”", "构成形容词，描述性质或倾向"),
    ("ious", "形容词后缀，通常表“充满……的、具有……性质的”", "构成形容词，表示具有或充满该属性"),
    ("eous", "形容词后缀，通常表“具有……性质的”", "构成形容词，描述事物特征"),
    ("uous", "形容词后缀，通常表“充满……的、持续……的”", "构成形容词，强调状态或态度特征"),
    ("ical", "形容词后缀，通常表“与……学科/领域相关的”", "构成形容词，表示“与……有关的”"),
    ("able", "形容词后缀，通常表“能够被……的、值得……的”", "构成形容词，表示“可被……/值得……”"),
    ("ible", "形容词后缀，通常表“能够被……的、可……的”", "构成形容词，强调“可被……”的被动含义"),
    ("ance", "抽象名词后缀，通常表“性质、状态或行为”", "构成名词，表示抽象状态或行为"),
    ("ence", "抽象名词后缀，通常表“性质、状态或行为”", "构成名词，表示抽象概念或品质"),
    ("ment", "名词后缀，通常表“行为结果、手段或状态”", "构成名词，表示行为产物或状态"),
    ("ness", "名词后缀，通常表“抽象性质或状态”", "将形容词转为名词，表示该性质"),
    ("less", "否定形容词后缀，通常表“无……的、缺少……的”", "构成形容词，表示“没有、缺乏”"),
    ("ship", "名词后缀，通常表“身份、关系、技能或状态”", "构成名词，表示身份或关系状态"),
    ("tion", "名词后缀，通常表“动作、过程或结果”", "构成名词，表示动作过程或结果"),
    ("sion", "名词后缀，通常表“动作、状态或结果”", "构成名词，表示动作或结果"),
    ("ary", "形容词/名词后缀，通常表“与……有关的；场所/集合”", "构成形容词或名词，表示属性或相关事物"),
    ("ery", "名词后缀，通常表“场所、行业、物品集合或行为”", "构成名词，表示一类物品、行业或场所"),
    ("ory", "形容词/名词后缀，通常表“具有……功能的；场所”", "构成形容词或名词，表示相关功能/领域"),
    ("ant", "形容词/名词后缀，通常表“处于……状态的；执行者”", "构成形容词（表性质）或名词（表人/物）"),
    ("ent", "形容词/名词后缀，通常表“具有……性质的；执行者”", "构成形容词（表主动特征）或名词"),
    ("ate", "动词/形容词后缀，通常表“使成为；具有……特征的”", "构成动词（表动作）或形容词（表特征）"),
    ("ite", "动词/形容词/名词后缀，通常表“使……；属于……的人/物”", "构成词汇词性，表动作或属性"),
    ("ive", "形容词后缀，通常表“具有……倾向/主动性质的”", "构成形容词，强调主动功能或倾向"),
    ("ous", "形容词后缀，通常表“充满……的、多……的”", "构成形容词，表示具有该性质"),
    ("ful", "形容词后缀，通常表“充满……的、富有……的”", "构成形容词，表示“充满某种情感或特征”"),
    ("ing", "形容词/名词后缀，通常表“令人……的；正在进行的动作”", "构成形容词（修饰事物“令人……”）或动名词"),
    ("ize", "动词后缀，通常表“使……化、按照……方式处理”", "构成动词，表示“使变成……”"),
    ("ise", "动词后缀，通常表“使……化”", "构成动词，表示“使成为……”"),
    ("ify", "动词后缀，通常表“使成为、使……化”", "构成动词，表示“使具备某特征”"),
    ("ist", "名词后缀，通常表“从事……的人、……主义者”", "构成名词，指专业人士或拥护者"),
    ("ism", "名词后缀，通常表“主义、学说、制度或现象”", "构成名词，表示某种思想、制度或现象"),
    ("ity", "抽象名词后缀，通常表“性质、状态或程度”", "构成名词，表示某种抽象性质"),
    ("al", "形容词/名词后缀，通常表“……的；动作或人”", "构成形容词（表属性）或名词"),
    ("ic", "形容词后缀，通常表“具有……特征的、……学的”", "构成形容词，表示鲜明属性或领域"),
    ("or", "名词后缀，通常表“执行者（人/器物）”", "构成名词，指代执行该动作的人或机构"),
    ("er", "名词后缀，通常表“人、器物或动作执行者”", "构成名词，指代相关人或物"),
    ("ly", "副词后缀（偶尔为形容词），通常表“以……方式”", "构成副词，修饰动作方式或程度"),
    ("ed", "形容词后缀，通常表“感到……的、已处于……状态的”", "构成形容词，描述感受或已完成状态"),
)

# High-precision hand-crafted breakdowns for flagship CET-6 confusable words
_CURATED_MORPHOLOGY: dict[str, tuple[list[tuple[str, str, str, str]], str]] = {
    "adapt": (
        [
            ("prefix", "ad-", "通常表示“朝向、接近、使趋于”", "在这里表示“使变得……”"),
            ("root", "apt", "词根：适合的、恰当的", "表示“合适、契合”"),
        ],
        "ad-(使趋于) + apt(适合) → 使自己适合新环境即“适应、改编”。",
    ),
    "adopt": (
        [
            ("prefix", "ad-", "通常表示“朝向、接近、取来”", "在这里表示“朝向自己取来”"),
            ("root", "opt", "词根：选择（同 option）", "表示“挑选、选定”"),
        ],
        "ad-(取来) + opt(选择) → 选入并接纳，即“采纳、收养”。",
    ),
    "adept": (
        [
            ("prefix", "ad-", "通常表示“朝向、达到”", "在这里表示“达到某种高度”"),
            ("root", "ept", "词根：适合、精通（apt 变体）", "表示“技艺娴熟、胜任”"),
        ],
        "ad-(达到) + ept(精通) → 达到精通程度，即“熟练的、内行”。",
    ),
    "principal": (
        [
            ("root", "princip", "词根：第一位的、首要的（同 prince）", "表示“居首位、最重要的”"),
            ("suffix", "-al", "通常作形容词/名词后缀，表“……的；相关的人/物”", "在这里构成形容词“主要的”及名词“校长/本金”"),
        ],
        "princip(首要) + -al(形容词/人) → 首要的；学校首要人物即“校长”。",
    ),
    "principle": (
        [
            ("root", "princip", "词根：第一位的、本源的", "表示“最根本的出发点”"),
            ("suffix", "-le", "名词尾缀（类似 rule 规则）", "在这里构成抽象名词，表“法则、准则”"),
        ],
        "princip(根本) + -le(法则) → 最根本的法则，即“原则、原理”。",
    ),
    "stationary": (
        [
            ("root", "station", "词根 stat(站立) + -ion → 站立点、岗位", "表示“停留在原地不动”"),
            ("suffix", "-ary", "通常作形容词后缀，表“处于……状态的、与……有关的”", "在这里构成形容词，表示“处于停驻状态的→静止的”"),
        ],
        "station(停驻站立) + -ary(形容词) → 停在原地的，即“静止的”。",
    ),
    "stationery": (
        [
            ("root", "stationer", "原指固定摊位的书商/文具商", "表示“文具商所售之物”"),
            ("suffix", "-ery", "通常作名词后缀，表“物品集合、场所或行业”", "在这里构成不可数集合名词，表示“文具、信纸类物品”"),
        ],
        "stationer(文具商) + -ery(物品总称) → 文具商卖的一类用品，即“文具”。",
    ),
    "complement": (
        [
            ("prefix", "com-", "通常表示“共同、完全（加强语气）”", "在这里起加强语气作用，表示“彻底、完全”"),
            ("root", "ple", "词根：填满、使完整（同 complete）", "表示“补满、凑齐”"),
            ("suffix", "-ment", "通常作名词后缀，表“行为结果或物”", "在这里表“用来补足的东西”，兼作动词“补充”"),
        ],
        "com-(完全) + ple(填满) + -ment → 填满使完整，即“补充、补足物”。",
    ),
    "compliment": (
        [
            ("prefix", "com-", "通常表示“共同、完全”", "在这里表示“充分表达”"),
            ("root", "pli", "词根：填满、致意（源自法语礼节）", "表示“致以礼貌好意”"),
            ("suffix", "-ment", "通常作名词后缀，表“行为或言辞”", "在这里表“礼貌称赞的话语”"),
        ],
        "com- + pli(礼意) + -ment → 表达敬意与赞许，即“赞美、恭维”。",
    ),
    "affect": (
        [
            ("prefix", "af-", "通常表示“朝向、作用到……上”（ad- 变体）", "在这里表示“施加作用到对象上”"),
            ("root", "fect", "词根：做、制造（同 fact）", "表示“产生动作或变化”"),
        ],
        "af-(作用于) + fect(做) → 对某事施加作用使其变化，作动词“影响”。",
    ),
    "effect": (
        [
            ("prefix", "ef-", "通常表示“向外、出来”（ex- 变体）", "在这里表示“做出来的结果”"),
            ("root", "fect", "词根：做、制造", "表示“完成、产出”"),
        ],
        "ef-(出) + fect(做) → 做出来的结果，常用作名词“效果、影响”。",
    ),
    "elicit": (
        [
            ("prefix", "e-", "通常表示“向外、出”（ex- 简体）", "在这里表示“向外引出来”"),
            ("root", "licit", "词根：诱出、拉出（不同于合法义 licit）", "表示“拉出、探出”"),
        ],
        "e-(向外) + licit(引拉) → 把反应或信息引出来，即“引出、探出”。",
    ),
    "illicit": (
        [
            ("prefix", "il-", "通常表示“否定、不”（in- 在 l 前变体）", "在这里明确表示否定“不、非”"),
            ("root", "licit", "词根：允许的、合法的（同 license）", "表示“法律许可”"),
        ],
        "il-(不) + licit(合法) → 不被法律允许的，即“非法的、违禁的”。",
    ),
    "eminent": (
        [
            ("prefix", "e-", "通常表示“向外、突出”", "在这里表示“高出众人、向外凸显”"),
            ("root", "min", "词根：突出、耸立（同 mountain）", "表示“高耸显眼”"),
            ("suffix", "-ent", "通常作形容词后缀，表“处于……状态的”", "在这里构成形容词“显赫杰出的”"),
        ],
        "e-(向外) + min(突出) + -ent(形容词) → 鹤立鸡群，即“杰出的、著名的”。",
    ),
    "imminent": (
        [
            ("prefix", "im-", "通常表示“向内/进入”或“否定”", "在这里表示“压向近前、悬于头顶”"),
            ("root", "min", "词根：突出、逼近", "表示“前倾悬垂”"),
            ("suffix", "-ent", "通常作形容词后缀，表“处于……状态的”", "在这里构成形容词“迫在眉睫的”"),
        ],
        "im-(逼近) + min(悬垂) + -ent → 悬在头顶马上落下，即“即将发生的”。",
    ),
    "emigrate": (
        [
            ("prefix", "e-", "通常表示“向外、出”（exit）", "在这里表示“迁出本国”"),
            ("root", "migr", "词根：迁徙、移动", "表示“迁移居住地”"),
            ("suffix", "-ate", "通常作动词/形容词后缀，表“做……动作”", "在这里构成动词“移居”"),
        ],
        "e-(出) + migr(迁) + -ate(动词) → 迁出本国，即“移居国外”。",
    ),
    "immigrate": (
        [
            ("prefix", "im-", "通常表示“向内/进入”或“否定”", "在这里取空间义“向内、进入他国”"),
            ("root", "migr", "词根：迁徙、移动", "表示“迁移居住地”"),
            ("suffix", "-ate", "通常作动词后缀，表“实施……动作”", "在这里构成动词“移民入境”"),
        ],
        "im-(入) + migr(迁) + -ate(动词) → 迁入目标国，即“移民入境”。",
    ),
    "precede": (
        [
            ("prefix", "pre-", "通常表示“在……之前、预先”", "在这里表示时间或顺序上“在前面”"),
            ("root", "cede", "词根：走、行进", "表示“行走、排列”"),
        ],
        "pre-(前) + cede(走) → 走在前面，即“在……之前、先于”。",
    ),
    "proceed": (
        [
            ("prefix", "pro-", "通常表示“向前、公开、支持”", "在这里表示方向“向前继续”"),
            ("root", "ceed", "词根：走、行进（cede 变体）", "表示“行进、推进”"),
        ],
        "pro-(向前) + ceed(走) → 向前走下去，即“继续进行”。",
    ),
    "prescribe": (
        [
            ("prefix", "pre-", "通常表示“在……之前、预先”", "在这里表示“事先、提前写定”"),
            ("root", "scribe", "词根：写（同 script）", "表示“书写、下达文字”"),
        ],
        "pre-(预先) + scribe(写) → 提前写好用药或规章，即“开处方、规定”。",
    ),
    "proscribe": (
        [
            ("prefix", "pro-", "通常表示“向前、公开”", "在这里源自古罗马“公开张榜宣布驱逐”"),
            ("root", "scribe", "词根：写", "表示“写上禁令榜单”"),
        ],
        "pro-(公开张榜) + scribe(写) → 写上禁榜，即“明令禁止、排斥”。",
    ),
    "comprehensive": (
        [
            ("prefix", "com-", "通常表示“共同、全部”", "在这里表示“全部、一览无余”"),
            ("root", "prehens", "词根：抓住、包含", "表示“囊括、涵盖”"),
            ("suffix", "-ive", "通常作形容词后缀，表“具有……主动倾向/功能的”", "在这里表示“能包揽一切的→全面的、综合的”"),
        ],
        "com-(全) + prehens(抓) + -ive(主动形容词) → 全部涵盖，即“全面的”。",
    ),
    "comprehensible": (
        [
            ("prefix", "com-", "通常表示“全部、彻底”", "在这里表示“完全把握”"),
            ("root", "prehens", "词根：抓住、领会", "表示“头脑领会、理解”"),
            ("suffix", "-ible", "通常作形容词后缀，表“能够被……的”（被动）", "在这里构成被动义形容词“能够被理解的→易懂的”"),
        ],
        "com-(全) + prehens(领会) + -ible(可被……) → 可被理解的。",
    ),
    "considerable": (
        [
            ("root", "consider", "词根 con- + sider(星) → 仔细考量、重视", "表示“值得纳入考虑”"),
            ("suffix", "-able", "通常作形容词后缀，表“能够/值得……的”", "在这里表示“大到值得重视的→相当大的、可观的”"),
        ],
        "consider(重视) + -able(值得) → 值得重视的规模，即“相当可观的”。",
    ),
    "considerate": (
        [
            ("root", "consider", "词根：思考、顾及", "表示“替他人着想”"),
            ("suffix", "-ate", "通常作形容词/动词后缀，表“具有……特质的”", "在这里构成形容词，修饰人“善于顾及他人的→体贴周到的”"),
        ],
        "consider(顾及他人) + -ate(具有特质) → 替人着想的，即“体贴的”。",
    ),
    "abstain": (
        [
            ("prefix", "abs-", "通常表示“离开、脱离、远离”", "在这里表示“远离某事不做”"),
            ("root", "tain", "词根：拿住、克制", "表示“管住自己”"),
        ],
        "abs-(远离) + tain(克制) → 管住自己远离，即“戒除、投弃权票”。",
    ),
    "attain": (
        [
            ("prefix", "at-", "通常表示“朝向、到达”（ad- 变体）", "在这里表示“朝向目标触及”"),
            ("root", "tain", "词根：拿住、取得", "表示“拿到手”"),
        ],
        "at-(到达) + tain(拿到) → 努力拿到目标，即“达到、获得”。",
    ),
    "sustain": (
        [
            ("prefix", "sus-", "通常表示“在下方托住”（sub- 变体）", "在这里表示“从底部承托”"),
            ("root", "tain", "词根：拿住、保持", "表示“支撑住不倒”"),
        ],
        "sus-(从下方) + tain(托住) → 持续托住，即“维持、支撑”。",
    ),
    "deprive": (
        [
            ("prefix", "de-", "通常表示“向下、去除、剥离”", "在这里表示“去掉、夺走”"),
            ("root", "prive", "词根：私有的、个人拥有的（同 private）", "表示“原本属于个人的东西”"),
        ],
        "de-(去掉) + prive(私有) → 把原本拥有的拿掉，即“剥夺”。",
    ),
    "derive": (
        [
            ("prefix", "de-", "通常表示“向下、源自、顺流而下”", "在这里表示“从源头引流而来”"),
            ("root", "rive", "词根：河流、水渠（同 river）", "表示“水源、起源”"),
        ],
        "de-(引出) + rive(河源) → 顺河源流下，即“起源于、获得”。",
    ),
    "respectable": (
        [
            ("root", "respect", "re-(回头) + spect(看) → 尊敬、敬重", "表示“受敬重”"),
            ("suffix", "-able", "通常作形容词后缀，表“可被……的、值得……的”", "在这里表被动“值得被尊敬的→体面的、受敬重的”"),
        ],
        "respect(尊敬) + -able(值得被) → 值得尊敬的、体面的。",
    ),
    "respectful": (
        [
            ("root", "respect", "词根：尊敬、礼貌", "表示“敬意”"),
            ("suffix", "-ful", "通常作形容词后缀，表“充满……的”", "在这里表主动“对别人充满敬意的→恭敬的”"),
        ],
        "respect(敬意) + -ful(充满) → 满怀敬意的、恭敬的。",
    ),
    "respective": (
        [
            ("root", "respect", "词根：逐一回看、各自关照", "表示“分别对应每个对象”"),
            ("suffix", "-ive", "通常作形容词后缀，表“具有……属性/关系的”", "在这里表示“分别对应的→各自的”"),
        ],
        "respect(分别关照) + -ive → 分别对应的，即“各自的”。",
    ),
    "negligent": (
        [
            ("root", "neglig", "neg-(不) + lig(拾起/关注) → 忽视、不顾", "表示“疏于关注”"),
            ("suffix", "-ent", "通常作形容词后缀，表“主动处于……状态的”", "在这里形容人主动疏忽“粗心大意的、玩忽职守的”"),
        ],
        "neglig(忽视) + -ent(主动形容词) → 形容人“疏忽失职的”。",
    ),
    "negligible": (
        [
            ("root", "neglig", "词根：忽视、略过", "表示“略去不算”"),
            ("suffix", "-ible", "通常作形容词后缀，表“能够被……的”（被动）", "在这里表被动“小到可以被忽略的→微不足道的”"),
        ],
        "neglig(忽略) + -ible(可被) → 可忽略不计的、微不足道的。",
    ),
    "economic": (
        [
            ("root", "econom", "词根：家政管理、经济运行", "表示“经济领域/学科”"),
            ("suffix", "-ic", "通常作形容词后缀，表“……学科/领域的”", "在这里表领域归属“经济上的、经济学的”"),
        ],
        "econom(经济) + -ic(领域) → 宏观“经济的、经济学的”。",
    ),
    "economical": (
        [
            ("root", "econom", "词根：精打细算、理财", "表示“节省开支”"),
            ("suffix", "-ical", "通常作形容词后缀，表“具有……实用特质的”", "在这里引申为花钱精省“节俭的、省钱划算的”"),
        ],
        "econom(理财) + -ical(实用特质) → 精打细算的，即“节俭的、实惠的”。",
    ),
    "historic": (
        [
            ("root", "histor", "词根：历史、史实", "表示“历史里程碑”"),
            ("suffix", "-ic", "通常作形容词后缀，表“具有重大……特质的”", "在这里强调分量“载入史册的、具历史意义的”"),
        ],
        "histor(历史) + -ic → 足以载入史册的“历史性重大事件”。",
    ),
    "historical": (
        [
            ("root", "histor", "词根：历史、过去", "表示“与历史相关”"),
            ("suffix", "-ical", "通常作形容词后缀，表“与……相关的、基于……的”", "在这里泛指范畴“历史的、史学的（如历史文献）”"),
        ],
        "histor(历史) + -ical(相关的) → 泛指“与历史有关的、史学的”。",
    ),
}


def _resolve_prefix_context(
    prefix: str,
    general_meaning: str,
    hints: tuple[tuple[tuple[str, ...], str], ...],
    word_meaning: str,
) -> str:
    for keywords, ctx in hints:
        if any(kw in word_meaning for kw in keywords):
            return ctx
    return f"在本词中取其核心义（{general_meaning.split('（')[0]}），修饰词根构成“{word_meaning.split('；')[0][:12]}”"


def _resolve_suffix_context(suffix: str, base_ctx: str, pos: str, word_meaning: str) -> str:
    short_mean = word_meaning.split("；")[0].split(";")[0][:12]
    pos_low = (pos or "").lower()
    if suffix in {"al", "ary", "ory", "ant", "ent", "ate"}:
        if "v." in pos_low and "adj." not in pos_low and "n." not in pos_low:
            return f"在这里构成动词，表达动作“{short_mean}”"
        if "n." in pos_low and "adj." not in pos_low:
            return f"在这里构成名词，指代相关事物/概念“{short_mean}”"
        if "adj." in pos_low:
            return f"在这里构成形容词，修饰特征“{short_mean}”"
    if short_mean:
        return f"{base_ctx}（构成“{short_mean}”）"
    return base_ctx


def analyze_morphology(
    word: str,
    pos: str = "",
    meaning: str = "",
    mnemonic: str = "",
) -> MorphologyBreakdown:
    """Analyze a word into prefix / root / suffix with general & contextual meanings."""
    raw = (word or "").strip()
    low = raw.lower()
    if not low:
        return MorphologyBreakdown(word=raw)

    # 1. Curated high-precision dictionary first
    if low in _CURATED_MORPHOLOGY:
        raw_parts, summary = _CURATED_MORPHOLOGY[low]
        parts = [MorphemePart(k, t, g, c) for k, t, g, c in raw_parts]
        return MorphologyBreakdown(word=raw, parts=parts, summary=summary)

    # 2. Automatic morphological segmentation (prefix + root + suffix)
    parts: list[MorphemePart] = []
    remaining = low
    matched_prefix: tuple[str, str, str] | None = None
    matched_suffix: tuple[str, str, str] | None = None

    # Only peel prefixes when remaining stem stays >= 3 chars (or >= 4 for 1-letter prefixes)
    for pref, gen_m, hints in _PREFIX_TABLE:
        min_stem = 4 if len(pref) <= 2 else 3
        if remaining.startswith(pref) and len(remaining) - len(pref) >= min_stem:
            # Avoid false 1-letter prefix splits unless remainder matches a known root
            if len(pref) == 1:
                rest = remaining[1:]
                if not any(rest.startswith(rt) for rt, _ in _ROOT_TABLE):
                    continue
            ctx_m = _resolve_prefix_context(pref, gen_m, hints, meaning)
            matched_prefix = (f"{pref}-", gen_m, ctx_m)
            remaining = remaining[len(pref) :]
            break

    # Peel suffix when stem remains >= 3 chars
    for suf, gen_s, ctx_s in _SUFFIX_TABLE:
        if remaining.endswith(suf) and len(remaining) - len(suf) >= 3:
            ctx_resolved = _resolve_suffix_context(suf, ctx_s, pos, meaning)
            matched_suffix = (f"-{suf}", gen_s, ctx_resolved)
            remaining = remaining[: -len(suf)]
            break

    # Identify known Latin/Greek root inside the core stem
    root_text = remaining
    root_gen = "核心词干"
    root_ctx = f"承载本词核心语义（{meaning.split('；')[0][:14]}）" if meaning else "承载本词核心语义"
    for rt, rt_meaning in _ROOT_TABLE:
        if rt in remaining or rt in low:
            root_gen = f"常见词根 {rt}：{rt_meaning}"
            root_ctx = f"提供核心含义“{rt_meaning.split('（')[0]}”"
            break

    if matched_prefix:
        parts.append(MorphemePart("prefix", matched_prefix[0], matched_prefix[1], matched_prefix[2]))
    parts.append(MorphemePart("root", root_text, root_gen, root_ctx))
    if matched_suffix:
        parts.append(MorphemePart("suffix", matched_suffix[0], matched_suffix[1], matched_suffix[2]))

    if len(parts) == 1:
        summary = (
            f"核心单根词，无明显前后缀；可结合助记强化：{mnemonic}"
            if mnemonic
            else "基础核心词根词（无常见前后缀），建议结合读音、拼写与例句整体记忆。"
        )
    else:
        formula = " + ".join(p.text for p in parts)
        short_meaning = meaning.split("；")[0][:16] if meaning else raw
        summary = f"构词拆解：{formula} → 结合词根与前后缀推导“{short_meaning}”。"

    return MorphologyBreakdown(word=raw, parts=parts, summary=summary)


def render_morphology_html(breakdown: MorphologyBreakdown, theme: str = "light") -> str:
    """Render structured, theme-aware rich HTML highlighting prefixes, roots, and suffixes."""
    styles = MORPHEME_CHIP_STYLES.get(theme, MORPHEME_CHIP_STYLES["light"])
    label_map = {"prefix": "前缀", "root": "词根", "suffix": "后缀"}

    # Top formula line with colored chips
    chips: list[str] = []
    for part in breakdown.parts:
        bg, fg = styles[part.kind]
        tag = label_map[part.kind]
        chips.append(
            f'<span style="background-color:{bg}; color:{fg}; font-weight:700; '
            f'border-radius:4px; padding:1px 6px;">{html.escape(part.text)}</span>'
            f'<span style="font-size:11px; color:{fg};">({tag})</span>'
        )
    formula_line = " &nbsp;+&nbsp; ".join(chips)

    # Detailed lines emphasizing usual vs contextual meaning for prefixes & suffixes
    rows: list[str] = [f'<div style="margin-bottom:3px; font-size:12.5px;">{formula_line}</div>']
    for part in breakdown.parts:
        bg, fg = styles[part.kind]
        tag = label_map[part.kind]
        if part.kind in {"prefix", "suffix"}:
            gen_clean = part.general_meaning
            if gen_clean.startswith("通常表示"):
                gen_clean = gen_clean[4:]
            ctx_clean = part.contextual_meaning
            if ctx_clean.startswith("在这里"):
                ctx_clean = ctx_clean[3:]
            rows.append(
                f'<div style="margin:2px 0; font-size:11.5px; line-height:1.38;">'
                f'<span style="background-color:{bg}; color:{fg}; font-weight:700; '
                f'border-radius:3px; padding:0 4px;">{tag} {html.escape(part.text)}</span> '
                f'<b>通常表示：</b>{html.escape(gen_clean)}；'
                f'<b>在此作：</b>{html.escape(ctx_clean)}</div>'
            )
        else:
            rows.append(
                f'<div style="margin:2px 0; font-size:11.5px; line-height:1.38;">'
                f'<span style="background-color:{bg}; color:{fg}; font-weight:700; '
                f'border-radius:3px; padding:0 4px;">词根 {html.escape(part.text)}</span> '
                f'{html.escape(part.general_meaning)} · {html.escape(part.contextual_meaning)}</div>'
            )

    if breakdown.summary:
        rows.append(
            f'<div style="margin-top:3px; font-size:11.5px; opacity:0.85;">'
            f'{html.escape(breakdown.summary)}</div>'
        )
    return "".join(rows)
