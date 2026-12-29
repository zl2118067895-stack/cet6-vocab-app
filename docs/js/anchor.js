// Anchor Memory (锚点记忆) engine: active-recall cues, curated visual/letter hooks,
// embedded familiar-word detection, and user personal anchors persisted in localStorage.

import { escapeHtml, maskWordInSentence } from './diff.js';

const STORAGE_ANCHORS_KEY = 'cet6_pwa_anchors_v1';

export const ANCHOR_TAGS = [
  { id: 'scene', label: '画面场景' },
  { id: 'letter', label: '熟词字母' },
  { id: 'sound', label: '谐音梗' },
  { id: 'story', label: '个人经历' },
];

export const ANCHOR_TAG_MAP = {
  scene: '画面场景',
  letter: '熟词字母',
  sound: '谐音梗',
  story: '个人经历',
};

// High-impact curated memory anchors for CET-6 core & confusable words
const CURATED_ANCHORS = {
  adapt: {
    hook: '字母 a → adjust（调整）',
    scene: '想象给不同国家的插头装上转接头（adapter），微调一下就能「适应 / 改编」。',
    cue: '锚定字母 a → adjust（微调转接头去匹配新环境）',
  },
  adopt: {
    hook: '字母 o → option（选择）',
    scene: '想象在众多方案或孩子中用心「选中（option）」一个带回家 → 「采纳 / 收养」。',
    cue: '锚定字母 o → option（选中带走）',
  },
  adept: {
    hook: '字母 e → expert（专家）',
    scene: '把中间的 e 直接看成 expert（专家）的开头 → 「熟练的，内行的」。',
    cue: '锚定字母 e → expert（专家级熟练）',
  },
  emigrate: {
    hook: '前缀 e- → exit（出去）',
    scene: '想象拖着行李箱从机场【exit 出口】走出本国 → 「移居国外，迁出」。',
    cue: '锚定 e- = exit（从本国走出去）',
  },
  immigrate: {
    hook: '前缀 im- → in（进入）',
    scene: '想象拿着签证踏【in 进】新国家的大门 → 「移入，移民入境」。',
    cue: '锚定 im- = in（走进新国家）',
  },
  migrate: {
    hook: '无前缀 → 候鸟南北迁徙',
    scene: '没有出/入方向前缀，想象大雁按季节来回飞 → 「迁移，迁徙」。',
    cue: '无方向前缀 → 候鸟季节性往返',
  },
  stationary: {
    hook: '字母 a → stand（站着不动）',
    scene: '想象暴雪里高速上的车队像【stand 站桩】一样纹丝不动 → 「静止的，固定的」。',
    cue: '锚定字母 a → stand（站定不动）',
  },
  stationery: {
    hook: '字母 e → envelope（信封）',
    scene: '想象书桌上摆着【envelope 信封】、信纸和钢笔 → 「文具，信纸」。',
    cue: '锚定字母 e → envelope（信封与纸笔）',
  },
  complement: {
    hook: '字母 e → complete（完整）',
    scene: '想象两块拼图合在一起变得【complete 完整】 → 「补充，互补物」。',
    cue: '锚定字母 e → complete（拼图补全）',
  },
  compliment: {
    hook: '字母 i → I like you（夸你）',
    scene: '把中间的 i 想象成微笑着说【I like your work!】 → 「赞美，恭维」。',
    cue: '锚定字母 i → I like you（开口夸奖）',
  },
  principal: {
    hook: '结尾 pal → 校长是你的好伙伴（pal）',
    scene: '想象站在学校门口的【校长】总是笑眯眯当大家的 pal（伙伴），他也是全校【最主要的】人。',
    cue: '锚定结尾 pal（伙伴 → 校园里最重要的领头人）',
  },
  principle: {
    hook: '结尾 le → rule（规则）',
    scene: '把结尾的 le 对齐【rule 规则】，做事要有底线和规律 → 「原则，原理」。',
    cue: '锚定结尾 le → rule（底线与规律）',
  },
  desert: {
    hook: '单个 s → 沙漠里缺水少草（少一个 s）',
    scene: '重音在前面（/ˈdezət/）是烈日炎炎的「沙漠」；作动词重音移到后面是把人「抛弃」在荒漠。',
    cue: '只有一个 s（荒凉干涸，东西少）',
  },
  dessert: {
    hook: '双写 ss → sweet strawberry（甜草莓多吃两口）',
    scene: '双写 ss 就像美味蛋糕让人想吃【两份 sweet】，重音在后面 → 「餐后甜点」。',
    cue: '双写 ss → sweet × 2（美味想要双份）',
  },
  affect: {
    hook: '首字母 a → action（动作：动词）',
    scene: '想象一只手伸过去推倒第一块多米诺骨牌（action 动作）→ 动词「影响」。',
    cue: '锚定首字母 a → action（施加动作，常作动词）',
  },
  effect: {
    hook: '首字母 e → end result（最终结果：名词）',
    scene: '想象骨牌全部倒下后呈现出的【end result 最终画面】→ 名词「效果，结果」。',
    cue: '锚定首字母 e → end（最终呈现的后果，常作名词）',
  },
  ensure: {
    hook: 'en-(使) + sure(确定)',
    scene: '想象出发前把清单逐项打钩，让自己百分百【使确定】→ 「确保，保证」。',
    cue: 'en-(使) + sure(确定) → 打包票',
  },
  insure: {
    hook: 'in-(买进) + insurance（保险）',
    scene: '直接锚定常见词 insurance（保险公司）→ 动词「给……上保险」。',
    cue: '锚定 insurance（和钱/保单挂钩）',
  },
  assure: {
    hook: 'as- + sure → 让某人（sb.）心里踏实',
    scene: '想象拍着朋友肩膀说“别担心，我向你保证！”（assure sb.）→ 「向……保证，使确信」。',
    cue: '重点对象是“人”（拍肩膀安慰保证）',
  },
  discrete: {
    hook: 't 把两个 e 隔开了（e-t-e）',
    scene: '仔细看拼写：字母 t 像一堵墙把两个 e 硬生生【隔开】→ 「离散的，不连续的」。',
    cue: '拼写画面：t 把两个 e 分隔在两边',
  },
  discreet: {
    hook: '两个 e 贴在一起偷偷说悄悄话（ee）',
    scene: '两个 e 靠在一起低声耳语不外泄秘密 → 「谨慎的，言行审慎的」。',
    cue: '拼写画面：ee 靠在一起小声保密',
  },
  eminent: {
    hook: 'e-(出) + min(突出) → 脱颖而出',
    scene: '想象颁奖台上高出人群一头的泰斗专家 → 「杰出的，著名的」。',
    cue: 'e-(向外突出) → 站在聚光灯下出类拔萃',
  },
  imminent: {
    hook: 'im-(就在眼前) → 乌云压顶马上要来',
    scene: '想象暴风雨乌云已经压到头顶，下一秒就要落下 → 「迫在眉睫的，即将发生的」。',
    cue: 'im-(近在眼前) → 倒计时马上发生',
  },
  council: {
    hook: '结尾 cil → 像一堆人围桌开会（city council）',
    scene: '想象市政厅圆桌会议上的委员们举手表决 → 「委员会，理事会」。',
    cue: '锚定 city council（圆桌会议机构）',
  },
  counsel: {
    hook: '结尾 sel → sell advice（给出专业建议 / 律师）',
    scene: '想象心理咨询师或法律顾问一对一给建议 → 「劝告，咨询，律师」。',
    cue: '锚定 counselor（一对一给建议的顾问）',
  },
  eligible: {
    hook: 'e-(选出) + lig(挑选) → 被挑中够格',
    scene: '想象简历筛选时盖上绿色通过章 → 「符合条件的，有资格的」。',
    cue: 'e-lig（挑得出来的 → 够资格）',
  },
  illegible: {
    hook: 'il-(不) + leg(读) → 读不出来',
    scene: '想象医生龙飞凤舞的处方字迹完全认不出 → 「字迹模糊难辨的」。',
    cue: 'il-(否定) + leg(阅读) → 看不清字',
  },
  persecute: {
    hook: 'per-(一直) + sec(追) → 追着不放地欺压',
    scene: '想象因为信仰或观点不同被一路追赶打压 → 「迫害，虐待」。',
    cue: 'per-(贯穿到底地追) → 恶意打压',
  },
  prosecute: {
    hook: 'pro-(在法庭前) + sec(追) → 检察官提起公诉',
    scene: '想象法庭上检察官（prosecutor）站起来宣读起诉书 → 「起诉，控告」。',
    cue: '锚定 prosecutor（法庭检察官）',
  },
  precede: {
    hook: 'pre-(在前) + cede(走)',
    scene: '想象闪电总是【走在】雷声前面 → 「领先于，在……之前发生」。',
    cue: 'pre-(前面) + cede(走) → 走在前面',
  },
  proceed: {
    hook: 'pro-(向前) + ceed(走)',
    scene: '想象绿灯亮起，车流继续【向前推进】→ 「继续进行，着手」。',
    cue: 'pro-(向前) + ceed(走) → 继续往前推',
  },
  prescribe: {
    hook: 'pre-(提前) + scribe(写) → 医生提前写药方',
    scene: '想象医生在处方笺上写下药名和用量 → 「开处方，规定」。',
    cue: 'pre-(提前) + scribe(写) → 写下药方/规定',
  },
  proscribe: {
    hook: 'pro-(公开贴出) + scribe(写) → 贴黑榜禁止',
    scene: '想象古罗马把违禁名单公开张贴在公告栏里 → 「明令禁止，排斥」。',
    cue: 'pro-(公开贴黑榜) + scribe(写) → 禁止',
  },
  perspective: {
    hook: 'per-(穿透) + spect(看) → 透过窗户看全景',
    scene: '想象站上山顶换个高度俯瞰整座城市 → 「视角，观点，透视」。',
    cue: 'per-(穿透) + spect(看) → 看问题的角度',
  },
  prospective: {
    hook: 'pro-(向前) + spect(看) → 往前看未来',
    scene: '想象招聘官翻看“未来的”候选人名单 → 「预期的，未来的，潜在的」。',
    cue: 'pro-(朝前看) + spect(看) → 面向未来',
  },
  sensitive: {
    hook: 'sens(感觉) + -itive → 触觉神经特别敏锐',
    scene: '想象含羞草一碰就合上叶子 → 「敏感的，易受影响的」。',
    cue: '偏向“感受/情绪敏锐”（含羞草）',
  },
  sensible: {
    hook: 'sens(理智/常识 common sense) + -ible',
    scene: '锚定 common sense（常识）：做出有常识的决定 → 「明智的，合情理的」。',
    cue: '锚定 common sense（有头脑、靠谱）',
  },
  simulate: {
    hook: 'simil-(相似 similar) → 做得很像',
    scene: '想象飞行员坐在高度仿真的驾驶舱里练习 → 「模拟，假装」。',
    cue: '锚定 similar（模仿得很像）',
  },
  stimulate: {
    hook: 'stim-(刺/刺激) → 像浓咖啡提神',
    scene: '想象一杯黑咖啡瞬间激活困倦的大脑 → 「刺激，激励，促进」。',
    cue: '多了字母 t，像一根小刺点醒神经',
  },
  historic: {
    hook: '结尾 -ic → 载入史册的里程碑',
    scene: '想象登月第一步、建国大典等改变历史进程的大事件 → 「具有历史意义的」。',
    cue: '-ic 更重磅：改变历史进程的大事',
  },
  historical: {
    hook: '结尾 -ical → 泛指“和历史有关的”',
    scene: '想象博物馆里的史料、历史剧、历史建筑 → 「历史上的，与历史有关的」。',
    cue: '-ical 更宽泛：泛指历史题材/背景',
  },
  moral: {
    hook: '结尾无 e → 朴素纯正的品德底线',
    scene: '想象寓言故事结尾讲的做人道理 → 「道德的，品德，寓意」。',
    cue: '短拼写（无 e）→ 内心品德准则',
  },
  morale: {
    hook: '结尾多一个 e → 音近“摸燃了” / 喊口号提士气',
    scene: '重音在后面（/məˈræl/），想象赛前全队围圈加油打气 → 「士气，斗志」。',
    cue: '重音靠后 + 结尾 e → 团队高昂斗志',
  },
  expand: {
    hook: 'ex-(向外) + pand(铺开) → 气球吹大',
    scene: '想象吹气球或公司版图不断往外扩张 → 「扩大，膨胀，扩展」。',
    cue: 'pand 像平底锅 pan 一样向外摊开',
  },
  expend: {
    hook: 'ex-(往外) + pend(花钱/称重 spend)',
    scene: '把 pend 直接锚定熟词【spend 花费】→ 「花费，消耗（时间/金钱/精力）」。',
    cue: '锚定 pend → spend（把钱/精力花出去）',
  },
  censor: {
    hook: 'c 像一把剪刀把敏感画面剪掉',
    scene: '想象审查员拿着红笔和剪刀删改影片片段 → 「审查，删节」。',
    cue: '首字母 c 像张开的剪刀，把不合规片段剪掉',
  },
  sensor: {
    hook: 'sens(感知) + -or(器) → 手机传感器',
    scene: '想象手机屏幕自动调亮度的光线感应头 → 「传感器，感应器」。',
    cue: '锚定 sense（感知外界的电子器件）',
  },
  ingenious: {
    hook: 'in + geni(天才 genius) → 天才般巧妙',
    scene: '中间藏着熟词【genius 天才】！想象一个令人拍案叫绝的发明 → 「精巧的，足智多谋的」。',
    cue: '藏着熟词 genius（天才般的巧思）',
  },
  ingenuous: {
    hook: 'in + genu(天生的 genuine) → 本真纯朴',
    scene: '锚定【genuine 真诚的】，毫无城府的眼神 → 「天真的，坦率的，朴实的」。',
    cue: '锚定 genuine（真诚无心机）',
  },
  urban: {
    hook: '无 e → 钢筋水泥的现代城市',
    scene: '高楼林立、地铁穿梭的都市景象 → 「城市的，都市的」。',
    cue: '短拼写 → 直接指都市/城市',
  },
  urbane: {
    hook: '多一个 e → 城里讲究礼节的绅士',
    scene: '想象在大都市沙龙里谈吐得体的优雅绅士 → 「文雅的，温文尔雅的」。',
    cue: '多一个 e → 像礼服一样优雅得体',
  },
  statue: {
    hook: '结尾 ue → 公园里立着的雕塑',
    scene: '自由女神像（Statue of Liberty）矗立在海港 → 「雕像，塑像」。',
    cue: '锚定 Statue of Liberty（自由女神像）',
  },
  status: {
    hook: '结尾 us → 社交软件上的“在线状态”',
    scene: '微信状态 / 社会地位阶梯 → 「地位，身份，状态」。',
    cue: '锚定社交软件的在线/离线标牌',
  },
  statute: {
    hook: '多一个 t → 像法庭法槌敲定成文法',
    scene: '议会正式颁布的成文法典 → 「法令，法规，章程」。',
    cue: '多了字母 t（正式条文法规）',
  },
  literal: {
    hook: 'liter(字母) + -al → 按字母逐字照搬',
    scene: '一字不差按字典字面翻译 → 「字面上的，逐字的」。',
    cue: '死扣字面本身',
  },
  literary: {
    hook: 'liter(文字) + -ary → 书架上的文学名著',
    scene: '诗歌、小说与文学评论 → 「文学的，书面的」。',
    cue: '锚定 literature（文学作品）',
  },
  literate: {
    hook: 'liter(文字) + -ate → 能读能写有文化',
    scene: '会认字看书、具备基本读写素养 → 「有读写能力的，有文化的」。',
    cue: '反义词 illiterate（文盲）',
  },
  vocation: {
    hook: 'voc(呼唤 voice) → 内心召唤的使命职业',
    scene: '听从内心的【voice 召唤】去从事一生的事业 → 「职业，天职，使命」。',
    cue: '锚定 voice（内心召唤的事业）',
  },
  vacation: {
    hook: 'vac(空 vacant) → 把日程清空去海边',
    scene: '日程表全部【vacant 放空】躺沙滩 → 「假期，休假」。',
    cue: '锚定 vacant（清空工作去度假）',
  },
};

// High-recognition everyday English words to detect embedded visual hooks inside long CET-6 words
const FAMILIAR_EMBEDDED = [
  ['heart', '心'], ['light', '光'], ['stand', '站立'], ['hand', '手'], ['mind', '头脑'],
  ['time', '时间'], ['form', '形状'], ['part', '部分'], ['turn', '转'], ['move', '移动'],
  ['line', '线'], ['mark', '标记'], ['work', '工作'], ['port', '港口/搬运'], ['press', '压'],
  ['serve', '服务/保留'], ['sign', '标记'], ['view', '看'], ['voice', '声音'], ['break', '打破'],
  ['clear', '清楚'], ['close', '关闭/近'], ['cover', '覆盖'], ['earth', '大地'], ['force', '力量'],
  ['front', '前面'], ['grade', '等级'], ['ground', '地面'], ['house', '房子'], ['order', '秩序'],
  ['place', '位置'], ['plant', '种植'], ['point', '点'], ['power', '力量'], ['price', '价格'],
  ['prime', '首要'], ['prove', '证明'], ['reach', '到达'], ['right', '正/右'], ['round', '圆/转'],
  ['scale', '尺度'], ['sense', '感觉'], ['shape', '形状'], ['share', '分享'], ['short', '短'],
  ['sight', '视线'], ['sound', '声音'], ['space', '空间'], ['speak', '说'], ['speed', '速度'],
  ['spend', '花费'], ['stage', '阶段'], ['start', '开始'], ['state', '状态'], ['stone', '石头'],
  ['store', '储存'], ['story', '故事'], ['study', '学习'], ['table', '桌子'], ['taste', '品尝'],
  ['teach', '教'], ['think', '思考'], ['touch', '触碰'], ['track', '轨道'], ['trade', '贸易'],
  ['train', '训练'], ['treat', '对待'], ['trust', '信任'], ['truth', '真相'], ['under', '在下面'],
  ['value', '价值'], ['water', '水'], ['watch', '观察'], ['wheel', '轮子'], ['whole', '整体'],
  ['world', '世界'], ['worth', '值得'], ['write', '写'], ['young', '年轻'], ['dead', '死'],
  ['fire', '火'], ['flow', '流动'], ['fold', '折叠'], ['free', '自由'], ['fund', '资金'],
  ['gain', '获得'], ['grow', '生长'], ['head', '头'], ['heal', '治愈'], ['hear', '听'],
  ['heat', '热'], ['help', '帮助'], ['high', '高'], ['hold', '握住'], ['home', '家'],
  ['hope', '希望'], ['host', '主人'], ['iron', '铁'], ['join', '加入'], ['just', '公正'],
  ['keep', '保持'], ['kind', '善良/种类'], ['know', '知道'], ['land', '土地'], ['last', '持续'],
  ['lead', '引导'], ['leap', '跳跃'], ['life', '生命'], ['lift', '举起'], ['link', '连接'],
  ['live', '生活'], ['load', '装载'], ['lock', '锁'], ['long', '长'], ['look', '看'],
  ['lose', '失去'], ['love', '爱'], ['main', '主要'], ['make', '制造'], ['mass', '大量'],
  ['mean', '含义'], ['meet', '遇见'], ['melt', '融化'], ['mild', '温和'], ['mine', '矿/我的'],
  ['miss', '错过'], ['mode', '模式'], ['mood', '情绪'], ['name', '名字'], ['near', '近'],
  ['need', '需要'], ['norm', '标准'], ['note', '记录'], ['open', '打开'], ['over', '越过/过度'],
  ['pace', '步伐'], ['pack', '打包'], ['pain', '痛苦'], ['pair', '一对'], ['pale', '苍白'],
  ['pass', '通过'], ['past', '过去'], ['path', '路径'], ['peak', '顶峰'], ['peer', '同辈/凝视'],
  ['pick', '挑选'], ['pile', '堆'], ['plan', '计划'], ['plot', '情节'], ['plus', '加'],
  ['poll', '投票'], ['pool', '汇聚'], ['poor', '贫穷'], ['pose', '摆姿势/放置'], ['post', '张贴/后'],
  ['pour', '倾倒'], ['pull', '拉'], ['pure', '纯洁'], ['push', '推'], ['race', '竞赛'],
  ['rage', '愤怒'], ['rail', '轨道'], ['rain', '雨'], ['rank', '等级'], ['rare', '稀有'],
  ['rate', '比率'], ['read', '读'], ['real', '真实'], ['rely', '依赖'], ['rent', '租'],
  ['rest', '休息/剩余'], ['rich', '富有'], ['ride', '骑'], ['ring', '环'], ['rise', '上升'],
  ['risk', '风险'], ['road', '路'], ['rock', '岩石'], ['role', '角色'], ['roll', '滚动'],
  ['root', '根'], ['ruin', '毁坏'], ['rule', '规则'], ['rush', '冲'], ['safe', '安全'],
  ['sail', '航行'], ['sale', '销售'], ['same', '相同'], ['save', '保存'], ['scan', '扫描'],
  ['seal', '密封'], ['seat', '座位'], ['seed', '种子'], ['seek', '寻找'], ['self', '自我'],
  ['sell', '卖'], ['send', '发送'], ['ship', '船/运送'], ['show', '展示'], ['shut', '关闭'],
  ['side', '侧面'], ['sink', '下沉'], ['site', '地点'], ['size', '大小'], ['skin', '皮肤'],
  ['skip', '跳过'], ['slip', '滑'], ['slow', '慢'], ['snap', '折断/抓拍'], ['soar', '飙升'],
  ['soft', '柔软'], ['soil', '土壤'], ['sole', '唯一'], ['sort', '分类'], ['soul', '灵魂'],
  ['span', '跨越'], ['spin', '旋转'], ['spot', '地点/发现'], ['star', '星'], ['stay', '停留'],
  ['stem', '茎/源于'], ['step', '步骤'], ['stir', '搅动'], ['stop', '停止'], ['suit', '适合'],
  ['sure', '确定'], ['tail', '尾巴'], ['take', '拿'], ['tale', '故事'], ['talk', '说'],
  ['tall', '高'], ['task', '任务'], ['team', '团队'], ['tear', '撕/泪'], ['tell', '告诉'],
  ['tend', '趋向/照料'], ['term', '术语/期限'], ['test', '测试'], ['text', '文本'], ['thin', '薄'],
  ['tide', '潮汐'], ['tier', '层级'], ['tilt', '倾斜'], ['tiny', '微小'], ['tire', '疲惫'],
  ['tone', '语气'], ['tool', '工具'], ['tour', '巡游'], ['town', '城镇'], ['trap', '陷阱'],
  ['tree', '树'], ['trim', '修剪'], ['trip', '旅行/绊倒'], ['true', '真'], ['tune', '调音'],
  ['twin', '双胞胎'], ['type', '类型'], ['unit', '单元'], ['urge', '催促'], ['vain', '徒劳'],
  ['vast', '广阔'], ['veil', '面纱'], ['vent', '发泄/通风'], ['void', '空洞'], ['vote', '投票'],
  ['wage', '工资'], ['wait', '等待'], ['wake', '醒来'], ['walk', '走'], ['wall', '墙'],
  ['ward', '保护/方向'], ['warm', '温暖'], ['warn', '警告'], ['wash', '洗'], ['wave', '波浪'],
  ['weak', '弱'], ['wear', '穿/磨损'], ['well', '好/井'], ['wide', '宽'], ['wild', '野'],
  ['will', '意志'], ['wind', '风/缠绕'], ['wing', '翅膀'], ['wipe', '擦'], ['wire', '电线'],
  ['wise', '聪明'], ['wish', '希望'], ['wood', '木头'], ['word', '词'], ['wrap', '包裹'],
  ['year', '年'], ['zero', '零'], ['zone', '区域'],
];

function findEmbeddedFamiliarWords(rawWord) {
  const w = String(rawWord || '').toLowerCase().replace(/[^a-z]/g, '');
  if (w.length < 6) return [];
  const hits = [];
  for (const [sub, cn] of FAMILIAR_EMBEDDED) {
    if (sub.length < 4 || sub.length >= w.length) continue;
    const idx = w.indexOf(sub);
    if (idx !== -1) {
      hits.push({ sub, cn, idx, len: sub.length });
    }
  }
  // Prefer longer embedded words that don't overlap each other
  hits.sort((a, b) => b.len - a.len || a.idx - b.idx);
  const picked = [];
  for (const h of hits) {
    const overlaps = picked.some((p) => !(h.idx + h.len <= p.idx || p.idx + p.len <= h.idx));
    if (!overlaps) picked.push(h);
    if (picked.length >= 2) break;
  }
  picked.sort((a, b) => a.idx - b.idx);
  return picked;
}

export function buildAutoAnchor(wordEntry, morphBreakdown = null, group = null) {
  const key = String((wordEntry && wordEntry.word) || '').trim().toLowerCase();
  if (CURATED_ANCHORS[key]) {
    const c = CURATED_ANCHORS[key];
    return {
      source: 'curated',
      hook: c.hook,
      scene: c.scene,
      frontCue: c.cue,
      suggestionText: `${c.hook}：${c.scene}`,
    };
  }

  const hooks = [];
  const frontCues = [];

  // 1. Reuse curated mnemonic from seed/group if available (hide the answer after -> on card front for active recall!)
  const mnemonic = String((wordEntry && wordEntry.mnemonic) || '').trim();
  if (mnemonic) {
    hooks.push(`口诀锚点：${mnemonic}`);
    const cueOnly = mnemonic.split(/→|->/)[0].trim();
    frontCues.push(cueOnly && cueOnly !== mnemonic ? `${cueOnly} → ？（试着回忆词义）` : mnemonic);
  }

  // 2. Morphology block anchor (prefix / root / suffix)
  if (morphBreakdown && Array.isArray(morphBreakdown.parts) && morphBreakdown.parts.length >= 2) {
    const formula = morphBreakdown.parts
      .map((p) => `${p.text}(${p.kind === 'root' ? '核心' : p.kind === 'prefix' ? '前' : '后'})`)
      .join(' + ');
    if (!mnemonic) {
      hooks.push(`词块锚点：${formula}`);
    }
    if (!frontCues.length) {
      frontCues.push(`拆块回忆：${formula}`);
    }
  }

  // 3. Embedded familiar everyday word(s) inside long words
  const embedded = findEmbeddedFamiliarWords(key);
  if (embedded.length) {
    const embText = embedded.map((e) => `${e.sub}(${e.cn})`).join(' + ');
    hooks.push(`词中熟词：藏着 ${embText}`);
    if (!frontCues.length) {
      frontCues.push(`看单词里藏着的熟词：${embText}`);
    }
  }

  // 4. Confusable peer contrast anchor if in a group
  if (group && Array.isArray(group.words) && group.words.length >= 2 && !mnemonic) {
    const peers = group.words
      .filter((w) => w.word_id !== wordEntry.word_id)
      .slice(0, 2)
      .map((w) => w.word)
      .join(' / ');
    if (peers) {
      hooks.push(`对比锚点：注意和 ${peers} 区分拼写与重音`);
    }
  }

  // 5. Scene / context fallback (use masked English sentence on front to avoid spoiling Chinese meaning)
  let scene = '';
  let isPromptFallback = false;
  const ex = String((wordEntry && wordEntry.example) || '').trim();
  const exCn = String((wordEntry && wordEntry.example_cn) || '').trim();
  if (ex && exCn) {
    scene = `场景定格：${exCn}`;
    if (!frontCues.length) {
      frontCues.push(`语境线索：${maskWordInSentence(ex, wordEntry.word)}`);
    }
  } else if (ex) {
    scene = `例句语境：${ex}`;
    if (!frontCues.length) {
      frontCues.push(`语境线索：${maskWordInSentence(ex, wordEntry.word)}`);
    }
  } else {
    const pos = String((wordEntry && wordEntry.pos) || '').trim();
    const meanShort = String((wordEntry && wordEntry.meaning) || '').split(/[；;，,]/)[0].trim();
    isPromptFallback = true;
    scene = meanShort
      ? `联想建议：试着给「${meanShort}」配一个自己熟悉的生活画面，写到下方个人锚点里，记忆牢固 3 倍。`
      : '联想建议：在下方写一句属于你自己的画面、谐音或生活例子作为记忆锚点。';
    if (!frontCues.length) {
      frontCues.push(`词性线索：${pos || '核心六级词'}（可在展开后写下个人联想锚点）`);
    }
  }

  const hook = hooks[0] || `拼写观察：把「${wordEntry ? wordEntry.word : ''}」按音节拆成 2–3 拍边读边记`;
  const extraHooks = hooks.slice(1, 3);
  const sceneParts = [...extraHooks, scene].filter(Boolean);
  const suggestParts = [hook, ...extraHooks];
  if (!isPromptFallback && scene) suggestParts.push(scene);
  return {
    source: mnemonic ? 'mnemonic' : embedded.length ? 'embedded' : 'auto',
    hook,
    scene: sceneParts.join(' · '),
    frontCue: frontCues[0],
    suggestionText: suggestParts.join(' · '),
  };
}

export class AnchorManager {
  constructor() {
    this.map = this._load();
  }

  _load() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_ANCHORS_KEY) || '{}');
      return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
    } catch (_) {
      return {};
    }
  }

  _save() {
    try {
      localStorage.setItem(STORAGE_ANCHORS_KEY, JSON.stringify(this.map));
    } catch (_) {}
  }

  getCustom(wordId) {
    const wid = String(wordId || '').toLowerCase();
    const rec = this.map[wid];
    return rec && rec.text ? { ...rec } : null;
  }

  setCustom(wordId, text, tag = 'scene') {
    const wid = String(wordId || '').toLowerCase();
    const clean = String(text || '').trim();
    if (!wid) return null;
    if (!clean) {
      delete this.map[wid];
      this._save();
      return null;
    }
    const validTag = ANCHOR_TAG_MAP[tag] ? tag : 'scene';
    this.map[wid] = {
      text: clean.slice(0, 200),
      tag: validTag,
      updated_at: new Date().toISOString(),
    };
    this._save();
    return { ...this.map[wid] };
  }

  removeCustom(wordId) {
    const wid = String(wordId || '').toLowerCase();
    if (wid && this.map[wid]) {
      delete this.map[wid];
      this._save();
      return true;
    }
    return false;
  }

  count() {
    return Object.keys(this.map).length;
  }

  exportAll() {
    return { ...this.map };
  }

  importAll(obj) {
    if (!obj || typeof obj !== 'object') return 0;
    let merged = 0;
    for (const [wid, rec] of Object.entries(obj)) {
      if (!rec || !rec.text) continue;
      const key = String(wid).toLowerCase();
      const cur = this.map[key];
      const remMs = Date.parse(rec.updated_at || '') || 0;
      const curMs = cur ? Date.parse(cur.updated_at || '') || 0 : -1;
      if (!cur || remMs > curMs) {
        this.map[key] = {
          text: String(rec.text).trim().slice(0, 200),
          tag: ANCHOR_TAG_MAP[rec.tag] ? rec.tag : 'scene',
          updated_at: rec.updated_at || new Date().toISOString(),
        };
        merged += 1;
      }
    }
    if (merged > 0) this._save();
    return merged;
  }
}

export function renderAnchorDisplayHtml(autoAnchor, customAnchor) {
  const parts = [];
  if (customAnchor && customAnchor.text) {
    const tagLabel = ANCHOR_TAG_MAP[customAnchor.tag] || '个人锚点';
    parts.push(
      `<div class="anchor-custom-view">` +
        `<span class="anchor-tag-pill">${escapeHtml(tagLabel)}</span> ` +
        `<strong>我的锚点：</strong>${escapeHtml(customAnchor.text)}` +
      `</div>`
    );
  }
  if (autoAnchor) {
    parts.push(
      `<div class="anchor-auto-hook"><strong>推荐锚点：</strong>${escapeHtml(autoAnchor.hook)}</div>`
    );
    if (autoAnchor.scene) {
      parts.push(`<div class="anchor-auto-scene">${escapeHtml(autoAnchor.scene)}</div>`);
    }
  }
  return parts.join('');
}
