// 习惯流与人体工学纯函数库（零 React 依赖、零外部依赖、零加粗）。
// 融合深层 RSI v002 正式冠军与 r3-synth 审计加固项。

export interface FrecencyStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
}

export interface PaletteItemInput {
  key: string;
  label: string;
  description?: string;
  aliases?: readonly string[];
  kind?: string;
  allowed?: boolean;
}

export interface RankedPaletteItem {
  key: string;
  score: number;
  label: string;
  description: string;
  kind: string;
}

export interface FrecencyEntry {
  count: number;
  lastUsedMs: number;
}

export type FrecencyMap = Record<string, number | Partial<{
  count: number;
  uses: number;
  hits: number;
  lastUsedMs: number;
  lastUsed: number;
  updatedAt: number;
}>>;

export interface HintPermissions {
  novel?: boolean;
  novel_feedback?: boolean;
  studio?: boolean;
  song?: boolean;
  discuss_read?: boolean;
  discuss_cards?: boolean;
  local_watch?: boolean;
  [key: string]: boolean | undefined;
}

export interface HintContext {
  crisis?: boolean;
  crisisLevel?: string | null;
  mode?: string;
  forbidTools?: boolean;
  forbid_tools?: boolean;
  permissions?: HintPermissions | null;
  lastTool?: string;
  recentActions?: readonly string[];
  unreadWatchCount?: number;
  activeNovelTitle?: string;
  activeStudioProject?: string;
  activeSongTitle?: string;
  activeDiscussGroup?: string;
}

export interface NextStepHint {
  id: string;
  label: string;
  command: string;
  reason: string;
}

export interface PromptHistoryState {
  input?: string;
  history?: readonly string[];
  cursor?: number;
  savedDraft?: string;
  allowDraftRoundtrip?: boolean;
  [key: string]: unknown;
}

export interface PromptHistoryResult extends PromptHistoryState {
  input: string;
  cursor: number;
  savedDraft: string;
  changed: boolean;
}

export interface ComposerNativeEventLike {
  isComposing?: boolean;
  keyCode?: number | string;
  which?: number | string;
  repeat?: boolean;
  shiftKey?: boolean;
  metaKey?: boolean;
  ctrlKey?: boolean;
}

export interface ComposerKeyEventLike {
  key?: string;
  isComposing?: boolean;
  keyCode?: number | string;
  which?: number | string;
  repeat?: boolean;
  shiftKey?: boolean;
  metaKey?: boolean;
  ctrlKey?: boolean;
  nativeEvent?: ComposerNativeEventLike | null;
}

export type ComposingFlag = boolean | { current: boolean } | null | undefined;

export interface ComposerEnterContext {
  disabled?: boolean;
  canSubmit?: boolean;
  isSubmitting?: boolean;
  isSending?: boolean;
  requireModEnter?: boolean;
}

export interface ComposerEnterDecision {
  action: "submit" | "newline" | "ignore";
  reason: string;
}

export interface BubbleLike {
  id?: string;
  role?: string;
  content?: unknown;
  text?: unknown;
  isTyping?: boolean;
  isStreaming?: boolean;
  streaming?: boolean;
  status?: string;
  generationStatus?: unknown;
  cardData?: unknown;
  generatedImage?: unknown;
  imageGenerationRetry?: unknown;
  isError?: boolean;
  errorMessage?: unknown;
  error?: unknown;
}

export interface ReconcileBubbleEvent {
  type?: string;
  replyId?: string;
  keepError?: boolean;
}

const FRECENCY_PREFIX = "chloe.palette.frecency.v1:";
const FRECENCY_MAX_KEYS = 48;
const SENSITIVE_KEY_RE = /^(?:conversation|chat|msg|prompt|query)-/i;

export function paletteFrecencyKey(username: string): string {
  if (typeof username !== "string" || !username.trim()) return "";
  return `${FRECENCY_PREFIX}${encodeURIComponent(username.trim())}`;
}

export function loadPaletteFrecency(
  storage: Pick<FrecencyStorage, "getItem"> | null | undefined,
  username: string,
): Record<string, FrecencyEntry> {
  const key = paletteFrecencyKey(username);
  if (!storage || !key) return {};
  try {
    const raw = storage.getItem(key);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, FrecencyEntry> = {};
    for (const [entryKey, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (!entryKey || SENSITIVE_KEY_RE.test(entryKey) || entryKey.length > 64) continue;
      if (!value || typeof value !== "object" || Array.isArray(value)) continue;
      const rec = value as Record<string, unknown>;
      const count = typeof rec.count === "number" && Number.isFinite(rec.count) && rec.count > 0
        ? Math.min(9999, Math.floor(rec.count))
        : 0;
      const lastUsedMs = typeof rec.lastUsedMs === "number" && Number.isFinite(rec.lastUsedMs) && rec.lastUsedMs > 0
        ? rec.lastUsedMs
        : 0;
      if (count > 0) out[entryKey] = { count, lastUsedMs };
    }
    return out;
  } catch {
    return {};
  }
}

export function recordPaletteUsage(
  storage: Pick<FrecencyStorage, "getItem" | "setItem"> | null | undefined,
  username: string,
  itemKey: string,
  nowMs = Date.now(),
): Record<string, FrecencyEntry> {
  const storageKey = paletteFrecencyKey(username);
  const current = loadPaletteFrecency(storage, username);
  if (
    !storage ||
    !storageKey ||
    typeof itemKey !== "string" ||
    !itemKey.trim() ||
    itemKey.length > 64 ||
    SENSITIVE_KEY_RE.test(itemKey.trim())
  ) {
    return current;
  }
  const safeKey = itemKey.trim();
  const prev = current[safeKey];
  const ts = typeof nowMs === "number" && Number.isFinite(nowMs) && nowMs > 0 ? nowMs : Date.now();
  const next: Record<string, FrecencyEntry> = {
    ...current,
    [safeKey]: {
      count: Math.min(9999, (prev?.count ?? 0) + 1),
      lastUsedMs: ts,
    },
  };
  const keys = Object.keys(next);
  if (keys.length > FRECENCY_MAX_KEYS) {
    keys.sort((a, b) => next[a].lastUsedMs - next[b].lastUsedMs);
    for (const drop of keys.slice(0, keys.length - FRECENCY_MAX_KEYS)) {
      delete next[drop];
    }
  }
  try {
    storage.setItem(storageKey, JSON.stringify(next));
  } catch {
    // 存储禁用或配额满时静默忽略
  }
  return next;
}

const HALF_LIFE_MS = 7 * 24 * 60 * 60 * 1000;
const MAX_HINTS = 3;
const BOLD_RE = /\*\*|__|[\u003c＜]\s*\/?\s*(?:b|strong)\b[^\u003e\n＞]*[\u003e＞]/gi;
const IMAGE_PLACEHOLDER_RE = /^\[发了\d*张图片\]$/;
const ASCII_COMPACT_RE = /^[a-z0-9]+$/;

// Offline Mandarin syllable -> Hanzi table (common UI, chat, studio, novel,
// song, discuss, watch, settings, weather, time, action, and general chars).
const SYLLABLE_GROUPS = [
  "a:阿啊",
  "ai:爱哀矮艾",
  "an:安案暗岸按",
  "ao:澳奥傲",
  "ba:吧八把爸霸",
  "bai:白百败摆",
  "ban:版办半板班伴",
  "bang:帮绑榜棒",
  "bao:保报包宝抱爆薄",
  "bei:北备背倍被杯悲",
  "ben:本奔笨",
  "bi:比笔必避闭币",
  "bian:编变边便遍",
  "biao:标表",
  "bie:别",
  "bin:宾滨",
  "bing:并病冰兵",
  "bo:播波博薄拨",
  "bu:不部补步布怖",
  "ca:擦",
  "cai:材才采猜菜",
  "can:参餐残",
  "cang:藏仓苍沧",
  "cao:草操",
  "ce:测册策侧",
  "ceng:层曾",
  "cha:查差茶插察",
  "chai:拆",
  "chan:产",
  "chang:长常场唱",
  "chao:超朝潮抄",
  "che:撤车彻",
  "chen:晨尘沉陈",
  "cheng:成程城承称乘诚",
  "chi:持池吃迟",
  "chong:重充冲宠",
  "chou:抽愁",
  "chu:出初除储处触",
  "chuan:传川穿船",
  "chuang:创窗床",
  "chui:吹",
  "chun:春纯",
  "ci:词次此辞",
  "cong:从",
  "cu:粗",
  "cui:催脆",
  "cun:存村",
  "cuo:错",
  "da:大打达答",
  "dai:代带待袋",
  "dan:单但淡弹担",
  "dang:当档",
  "dao:导到道倒岛",
  "de:的得德",
  "deng:登等灯",
  "di:地第低底滴",
  "dian:点电店典",
  "diao:调掉",
  "die:叠",
  "ding:定顶订",
  "dong:动东懂冬",
  "dou:都豆",
  "du:读度独督",
  "duan:短段断端",
  "dui:对队兑",
  "dun:顿",
  "duo:多朵躲",
  "e:额恶饿",
  "en:嗯恩",
  "er:二而儿耳尔",
  "fa:发法罚",
  "fan:反返繁翻范",
  "fang:方房放访防",
  "fei:非飞费废肥",
  "fen:分份粉",
  "feng:风丰峰封凤",
  "fo:佛",
  "fu:复副付服福幅伏",
  "gai:改该概盖",
  "gan:干感赶敢",
  "gang:刚港钢岗",
  "gao:高告搞稿",
  "ge:歌格各哥个",
  "gei:给",
  "gen:根跟",
  "geng:更",
  "gong:工公功供共",
  "gou:够构购狗",
  "gu:古故顾孤",
  "gua:挂",
  "guai:怪",
  "guan:观关管官馆莞",
  "guang:广光",
  "gui:归规贵鬼",
  "guo:过国果",
  "ha:哈",
  "hai:海还害孩",
  "han:汉寒含",
  "hang:航行杭",
  "hao:好号毫耗",
  "he:和合盒核河",
  "hei:黑嘿",
  "hen:很恨",
  "heng:横",
  "hong:红宏",
  "hou:后候厚",
  "hu:户互呼护湖沪",
  "hua:话画化花划",
  "huai:坏怀",
  "huan:换环欢幻缓",
  "huang:黄慌",
  "hui:回会灰恢汇",
  "hun:混",
  "huo:或活火货获",
  "ji:机集级计记极技积基急即寄季击激济辑",
  "jia:加家假价",
  "jian:建件检简间见减剪兼剑键监",
  "jiang:讲将奖江降",
  "jiao:交角教觉校焦",
  "jie:界解接结节借街",
  "jin:进金今近仅紧津",
  "jing:镜景精静经净京晶",
  "jiu:旧九就久酒救",
  "ju:剧局句举据聚",
  "juan:卷",
  "jue:决绝觉角",
  "jun:均军",
  "kai:开",
  "kan:看刊",
  "kang:康抗",
  "kao:考靠",
  "ke:可客课科刻",
  "ken:肯",
  "kong:控空恐",
  "kou:口扣",
  "ku:库苦哭",
  "kua:夸跨",
  "kuai:快块",
  "kuan:宽款",
  "kuang:框况",
  "kui:亏馈",
  "kun:昆困",
  "kuo:扩",
  "la:拉啦",
  "lai:来",
  "lan:栏览蓝",
  "lang:朗浪",
  "lao:老劳",
  "le:乐了",
  "lei:类累雷",
  "leng:冷",
  "li:理力里利历立离礼例",
  "lian:联连练脸链",
  "liang:量亮两良凉",
  "liao:聊了疗",
  "lie:列",
  "lin:林临",
  "ling:零领灵另令",
  "liu:流留六",
  "long:龙",
  "lou:楼漏",
  "lu:录路露鲁陆",
  "luan:乱",
  "lun:论轮",
  "luo:落逻洛",
  "lv:律绿旅率",
  "lve:略",
  "ma:吗码马嘛",
  "mai:买卖脉",
  "man:满慢",
  "mang:忙",
  "mao:猫毛",
  "mei:每美媒没妹",
  "men:们门",
  "meng:梦萌",
  "mi:密秘迷",
  "mian:面免棉",
  "miao:描秒",
  "min:民敏",
  "ming:明名命鸣",
  "mo:模末默魔",
  "mu:目幕木暮",
  "na:哪那拿纳",
  "nai:耐",
  "nan:南难男",
  "nao:脑闹",
  "ne:呢",
  "nei:内",
  "neng:能",
  "ni:你拟逆",
  "nian:年念粘",
  "ning:宁",
  "niu:牛",
  "nong:农浓",
  "nu:努",
  "nv:女",
  "nuan:暖",
  "o:哦",
  "ou:偶",
  "pa:怕",
  "pai:排派拍",
  "pan:盘判",
  "pang:旁",
  "pao:跑",
  "pei:配陪",
  "peng:朋",
  "pi:批皮",
  "pian:片篇偏",
  "piao:票飘",
  "pin:频品拼",
  "ping:评平凭屏",
  "po:破",
  "pu:普谱",
  "qi:期起其奇气七启器汽齐",
  "qian:前千签迁浅欠",
  "qiang:强抢",
  "qiao:巧桥",
  "qie:切且",
  "qin:亲琴",
  "qing:清请晴情青轻",
  "qiu:求秋",
  "qu:曲区取去趣",
  "quan:全权圈泉",
  "que:确缺却",
  "qun:群",
  "ran:然染",
  "rang:让",
  "rao:扰",
  "re:热",
  "ren:人任认忍",
  "ri:日",
  "rong:容融荣蓉",
  "rou:柔肉",
  "ru:入如",
  "ruan:软",
  "run:润",
  "ruo:若弱",
  "sa:萨",
  "sai:赛塞",
  "san:三散",
  "sang:桑",
  "sao:扫",
  "se:色涩",
  "sen:森",
  "sha:杀沙",
  "shai:筛",
  "shan:删山闪善",
  "shang:上商伤赏",
  "shao:少烧",
  "she:设社摄射",
  "shen:深审什神身沈申",
  "sheng:生声省升胜",
  "shi:室时实事示式史使失识视适试是十世师石诗湿",
  "shou:收手首守受售熟",
  "shu:书术数述输束属熟",
  "shua:刷",
  "shuang:双",
  "shui:水谁",
  "shun:顺",
  "shuo:说",
  "si:思私死四司似",
  "song:送松",
  "sou:搜",
  "su:速素苏宿",
  "suan:算",
  "sui:随岁碎",
  "sun:损",
  "suo:所锁缩",
  "ta:他她它塔",
  "tai:台态太",
  "tan:谈弹探",
  "tang:堂糖",
  "tao:讨套逃桃",
  "te:特",
  "ti:提体题替",
  "tian:天填田添",
  "tiao:条跳调",
  "tie:贴铁",
  "ting:听停庭",
  "tong:同通统痛童",
  "tou:头投透",
  "tu:图突土",
  "tuan:团",
  "tui:推退",
  "tuo:脱托",
  "wa:挖哇",
  "wai:外",
  "wan:完万晚湾玩",
  "wang:网往忘望",
  "wei:为位未味围微维委危",
  "wen:文问温稳闻吻",
  "wo:我卧",
  "wu:无务物五午武误雾",
  "xi:西系细喜习洗吸息希锡",
  "xia:下夏厦侠",
  "xian:现先显线限险仙闲弦",
  "xiang:想项香向详响享相箱",
  "xiao:小笑消效校晓销",
  "xie:写些谢邪",
  "xin:新心信辛",
  "xing:行形星醒性兴",
  "xiu:修休",
  "xu:需续许序虚",
  "xuan:选玄悬旋渲",
  "xue:学雪血",
  "xun:寻询训迅",
  "ya:压呀亚",
  "yan:演言研严验眼烟颜延",
  "yang:样阳央养",
  "yao:要邀药遥钥",
  "ye:夜页也业叶",
  "yi:一以已意移议依易亿异艺疑仪益译",
  "yin:音因引阴隐印银饮",
  "ying:应影营赢迎映",
  "yong:用永勇",
  "you:有由友优游又右油",
  "yu:与语于余雨预娱域遇宇渝",
  "yuan:元原源远圆愿园",
  "yue:月乐越约阅粤钥",
  "yun:云运允韵",
  "za:杂",
  "zai:在再载",
  "zan:暂赞",
  "zang:藏",
  "zao:早造遭",
  "ze:则责择",
  "zeng:增",
  "zha:扎",
  "zhai:斋摘债",
  "zhan:展战站占栈粘",
  "zhang:章长张账涨",
  "zhao:找照招朝着",
  "zhe:这者着折",
  "zhen:真针镇震",
  "zheng:整正证政争郑",
  "zhi:支制值知之只直指止至置纸志职",
  "zhong:中重终种钟众",
  "zhou:周州",
  "zhu:主注助住筑诸朱珠",
  "zhuan:转专传",
  "zhuang:装状",
  "zhui:追",
  "zhun:准",
  "zhuo:桌着",
  "zi:自子字资",
  "zong:总",
  "zou:奏走",
  "zu:组足租",
  "zui:最嘴",
  "zun:尊",
  "zuo:作做左座昨",
];

// Explicit multi-reading overrides (ensures primary + secondary readings).
const POLYPHONIC: Record<string, string[]> = {
  长: ["chang", "zhang"],
  调: ["tiao", "diao"],
  重: ["chong", "zhong"],
  乐: ["le", "yue"],
  行: ["hang", "xing"],
  发: ["fa"],
  转: ["zhuan"],
  传: ["chuan", "zhuan"],
  数: ["shu", "shuo"],
  藏: ["cang", "zang"],
  弹: ["tan", "dan"],
  省: ["sheng", "xing"],
  处: ["chu"],
  更: ["geng"],
  观: ["guan"],
  觉: ["jue", "jiao"],
  校: ["xiao", "jiao"],
  还: ["hai", "huan"],
  为: ["wei"],
  得: ["de", "dei"],
  着: ["zhe", "zhao", "zhuo"],
  分: ["fen"],
  应: ["ying"],
  会: ["hui", "kuai"],
  差: ["cha", "chai", "ci"],
  参: ["can", "shen"],
  便: ["bian", "pian"],
  落: ["luo", "lao", "la"],
  度: ["du", "duo"],
  没: ["mei", "mo"],
  少: ["shao"],
  角: ["jiao", "jue"],
  解: ["jie", "xie"],
  单: ["dan", "shan"],
  率: ["lv", "lu", "shuai"],
  绿: ["lv", "lu"],
  旅: ["lv", "lu"],
  女: ["nv", "nu"],
  略: ["lve", "lue"],
  都: ["dou", "du"],
  折: ["zhe", "she"],
  强: ["qiang", "jiang"],
  系: ["xi", "ji"],
  露: ["lu", "lou"],
  模: ["mo", "mu"],
  给: ["gei", "ji"],
  朝: ["chao", "zhao"],
  降: ["jiang", "xiang"],
  和: ["he", "huo"],
  奇: ["qi", "ji"],
  色: ["se", "shai"],
  血: ["xue", "xie"],
  熟: ["shu", "shou"],
  薄: ["bo", "bao"],
  秘: ["mi", "bi"],
  塞: ["sai", "se"],
  厦: ["sha", "xia"],
  什: ["shen", "shi"],
  哪: ["na", "nei"],
  似: ["si", "shi"],
  了: ["le", "liao"],
  钥: ["yao", "yue"],
  粘: ["zhan", "nian"],
};

const PINYIN_MAP = new Map<string, string[]>();
for (const entry of SYLLABLE_GROUPS) {
  const sep = entry.indexOf(":");
  if (sep <= 0) continue;
  const syll = entry.slice(0, sep);
  const chars = entry.slice(sep + 1);
  for (const ch of chars) {
    const existing = PINYIN_MAP.get(ch);
    if (!existing) {
      PINYIN_MAP.set(ch, [syll]);
    } else if (!existing.includes(syll)) {
      existing.push(syll);
    }
  }
}
for (const [ch, list] of Object.entries(POLYPHONIC)) {
  const prev = PINYIN_MAP.get(ch) ?? [];
  const merged = [...list];
  for (const s of prev) {
    if (!merged.includes(s)) merged.push(s);
  }
  PINYIN_MAP.set(ch, merged);
}

function stripBold(value: unknown): string {
  if (typeof value !== "string") return "";
  return value.replace(BOLD_RE, "").replace(/\s+/g, " ").trim();
}

function normalizeCompact(value: unknown): string {
  if (typeof value !== "string") return "";
  return value.toLowerCase().replace(/[\s\-_]+/g, "");
}

function charReadings(ch: string): string[] | null {
  const mapped = PINYIN_MAP.get(ch);
  if (mapped) return mapped;
  const lower = ch.toLowerCase();
  if (/^[a-z0-9]$/.test(lower)) return [lower];
  return null;
}

function toReadingTokens(text: unknown): string[][] {
  if (typeof text !== "string" || !text) return [];
  const tokens: string[][] = [];
  for (const ch of text) {
    if (/[\s\-_·.,!?;:'"()（）【】《》「」/\\]/.test(ch)) continue;
    const r = charReadings(ch);
    if (r) {
      tokens.push(r);
    } else {
      tokens.push([ch.toLowerCase()]);
    }
  }
  return tokens;
}

// Match query compact ASCII string against per-char syllable candidates.
// Returns { exact, prefix, substring } booleans without combinatorial blowup.
function matchSequenceOptions(tokens: string[][], queryCompact: string, mode: "full" | "initials"): { exact: boolean; prefix: boolean; substring: boolean } {
  if (tokens.length === 0 || !queryCompact) {
    return { exact: false, prefix: false, substring: false };
  }
  const qLen = queryCompact.length;
  const charOpts =
    mode === "initials"
      ? tokens.map((opts) => {
          const seen = new Set<string>();
          const out: string[] = [];
          for (const s of opts) {
            const c = s[0];
            if (c && !seen.has(c)) {
              seen.add(c);
              out.push(c);
            }
          }
          return out;
        })
      : tokens;

  const canMatchFrom = (startIdx: number) => {
    let positions = new Set([0]);
    let foundExact = false;
    let foundPrefix = false;
    for (let i = startIdx; i < charOpts.length; i += 1) {
      const next = new Set<number>();
      for (const pos of positions) {
        if (pos === qLen) {
          foundPrefix = true;
          continue;
        }
        const rem = queryCompact.slice(pos);
        for (const piece of charOpts[i]) {
          if (piece.startsWith(rem) && rem.length < piece.length) {
            foundPrefix = true;
          } else if (rem.startsWith(piece)) {
            const newPos = pos + piece.length;
            if (newPos === qLen) {
              if (i === charOpts.length - 1) foundExact = true;
              else foundPrefix = true;
            } else {
              next.add(newPos);
            }
          }
        }
      }
      if (next.size === 0) break;
      positions = next;
    }
    return { exact: foundExact, prefix: foundPrefix || foundExact };
  };

  let exact = false;
  let prefix = false;
  let substring = false;

  const fromStart = canMatchFrom(0);
  if (fromStart.exact) exact = true;
  if (fromStart.prefix) prefix = true;

  if (!exact && !prefix) {
    for (let i = 1; i < charOpts.length; i += 1) {
      const sub = canMatchFrom(i);
      if (sub.exact || sub.prefix) {
        substring = true;
        break;
      }
    }
  }
  return { exact, prefix, substring };
}

function buildPinyinStrings(tokens: string[][], maxVariants = 24): string[] {
  if (tokens.length === 0) return [];
  let acc = [""];
  for (const opts of tokens) {
    const next: string[] = [];
    for (const prefix of acc) {
      for (const s of opts) {
        next.push(prefix + s);
        if (next.length >= maxVariants) break;
      }
      if (next.length >= maxVariants) break;
    }
    acc = next;
  }
  return acc;
}

// Optimal String Alignment (Damerau-Levenshtein with adjacent transposition = 1).
function osaDistance(a: string, b: string, maxDist: number): number {
  const m = a.length;
  const n = b.length;
  if (Math.abs(m - n) > maxDist) return maxDist + 1;
  if (a === b) return 0;

  let prevPrev: number[] | null = null;
  let prev: number[] = new Array<number>(n + 1);
  for (let j = 0; j <= n; j += 1) prev[j] = j;

  for (let i = 1; i <= m; i += 1) {
    const curr: number[] = new Array<number>(n + 1);
    curr[0] = i;
    let rowMin = curr[0];
    const ai = a[i - 1];
    for (let j = 1; j <= n; j += 1) {
      const bj = b[j - 1];
      const cost = ai === bj ? 0 : 1;
      let val = Math.min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost);
      if (prevPrev && i > 1 && j > 1 && ai === b[j - 2] && a[i - 2] === bj) {
        val = Math.min(val, prevPrev[j - 2] + 1);
      }
      curr[j] = val;
      if (val < rowMin) rowMin = val;
    }
    if (rowMin > maxDist) return maxDist + 1;
    prevPrev = prev;
    prev = curr;
  }
  return prev[n];
}

function isControlledSubsequence(query: string, target: string): boolean {
  if (query.length < 3 || target.length < query.length) return false;
  if (query[0] !== target[0]) return false;
  let qi = 0;
  let lastIdx = -1;
  for (let ti = 0; ti < target.length && qi < query.length; ti += 1) {
    if (target[ti] === query[qi]) {
      qi += 1;
      lastIdx = ti;
    }
  }
  if (qi !== query.length) return false;
  return lastIdx + 1 <= Math.ceil(query.length * 2 + 1);
}

function computeFrecency(key: string, frecencyState: FrecencyMap | null | undefined, nowMs: number): number {
  if (!frecencyState || typeof frecencyState !== "object" || !key) return 0;
  const raw = frecencyState[key];
  if (raw === undefined || raw === null) return 0;

  let count = 0;
  let lastUsedMs = NaN;
  if (typeof raw === "number") {
    count = raw;
  } else if (typeof raw === "object") {
    const rawCount = raw.count ?? raw.uses ?? raw.hits ?? 0;
    count = typeof rawCount === "number" && Number.isFinite(rawCount) ? rawCount : 0;
    const rawLast = raw.lastUsedMs ?? raw.lastUsed ?? raw.updatedAt;
    lastUsedMs = typeof rawLast === "number" && Number.isFinite(rawLast) ? rawLast : NaN;
  }
  if (count <= 0 || !Number.isFinite(count)) return 0;

  let decay = 0.5;
  if (Number.isFinite(lastUsedMs)) {
    if (typeof nowMs === "number" && Number.isFinite(nowMs) && nowMs > 0) {
      const ageMs = Math.max(0, nowMs - lastUsedMs);
      decay = 0.25 + 0.75 * Math.exp((-Math.LN2 * ageMs) / HALF_LIFE_MS);
    } else {
      decay = 1.0;
    }
  }
  return Math.log1p(count) * decay;
}

function scoreItemMatch(item: PaletteItemInput, q: string, qCompact: string, isAsciiQuery: boolean): number {
  const key = typeof item.key === "string" ? item.key : "";
  const keyLower = key.toLowerCase();
  const label = typeof item.label === "string" ? item.label : "";
  const labelLower = label.toLowerCase();
  const labelCompact = normalizeCompact(label);
  const desc = typeof item.description === "string" ? item.description : "";
  const descLower = desc.toLowerCase();
  const descCompact = normalizeCompact(desc);
  const aliases = Array.isArray(item.aliases)
    ? item.aliases.filter((a) => typeof a === "string" && a.trim().length > 0)
    : [];

  let best = 0;
  const consider = (s: number) => {
    if (s > best) best = s;
  };

  // Tier 1: exact label
  if (labelLower === q || labelCompact === qCompact) consider(1000);

  // Tier 2: label prefix
  if (labelLower.startsWith(q) || labelCompact.startsWith(qCompact)) consider(900);

  // Tier 3: exact/prefix/substring alias or key
  for (const alias of aliases) {
    const aLower = alias.toLowerCase();
    const aCompact = normalizeCompact(alias);
    if (aLower === q || aCompact === qCompact) consider(850);
    else if (aLower.startsWith(q) || aCompact.startsWith(qCompact)) consider(700);
    else if (aLower.includes(q) || aCompact.includes(qCompact)) consider(550);
  }
  if (keyLower === q) consider(830);
  else if (keyLower.startsWith(q)) consider(680);
  else if (keyLower.includes(q)) consider(260);

  // Label substring
  const labelPos = labelLower.indexOf(q);
  if (labelPos >= 0) {
    consider(650 - Math.min(25, labelPos));
  } else if (labelCompact.includes(qCompact)) {
    consider(640);
  }

  // Pinyin & initials matching (ASCII queries only, avoids false Chinese hits)
  let labelTokens: string[][] | null = null;
  const aliasTokensList: string[][][] = [];
  if (isAsciiQuery) {
    labelTokens = toReadingTokens(label);
    const lFull = matchSequenceOptions(labelTokens, qCompact, "full");
    const lInit = matchSequenceOptions(labelTokens, qCompact, "initials");
    if (lFull.exact) consider(800);
    if (lInit.exact) consider(qCompact.length >= 2 ? 760 : 520);
    if (lFull.prefix && qCompact.length >= 2) consider(610);
    if (lInit.prefix && qCompact.length >= 2) consider(580);
    if (lFull.substring && qCompact.length >= 3) consider(460);
    if (lInit.substring && qCompact.length >= 2) consider(410);

    for (const alias of aliases) {
      const aTokens = toReadingTokens(alias);
      aliasTokensList.push(aTokens);
      const aFull = matchSequenceOptions(aTokens, qCompact, "full");
      const aInit = matchSequenceOptions(aTokens, qCompact, "initials");
      if (aFull.exact) consider(780);
      if (aInit.exact) consider(qCompact.length >= 2 ? 730 : 490);
      if (aFull.prefix && qCompact.length >= 2) consider(520);
      if (aInit.prefix && qCompact.length >= 2) consider(500);
      if (aFull.substring && qCompact.length >= 3) consider(430);
      if (aInit.substring && qCompact.length >= 2) consider(390);
    }
  }

  // Description substring
  if (descLower.includes(q) || descCompact.includes(qCompact)) {
    consider(320);
  } else if (isAsciiQuery && qCompact.length >= 3) {
    const descTokens = toReadingTokens(desc);
    const dFull = matchSequenceOptions(descTokens, qCompact, "full");
    if (dFull.exact || dFull.prefix) consider(280);
  }

  // Fuzzy fallback (ASCII/pinyin length >= 3 only; never fuzzy-match Chinese)
  if (best === 0 && isAsciiQuery && qCompact.length >= 3) {
    const maxDist = qCompact.length >= 6 ? 2 : 1;
    const candidates = new Set<string>();

    for (const part of keyLower.split(/[\s\-_]+/)) {
      if (part && ASCII_COMPACT_RE.test(part)) candidates.add(part);
    }
    for (const tok of labelLower.split(/[\s\-_]+/)) {
      const c = normalizeCompact(tok);
      if (c && ASCII_COMPACT_RE.test(c)) candidates.add(c);
    }
    for (const alias of aliases) {
      for (const tok of alias.toLowerCase().split(/[\s\-_]+/)) {
        const c = normalizeCompact(tok);
        if (c && ASCII_COMPACT_RE.test(c)) candidates.add(c);
      }
    }
    if (labelTokens) {
      for (const p of buildPinyinStrings(labelTokens, 16)) {
        if (ASCII_COMPACT_RE.test(p)) candidates.add(p);
      }
    }
    for (const aTokens of aliasTokensList) {
      for (const p of buildPinyinStrings(aTokens, 16)) {
        if (ASCII_COMPACT_RE.test(p)) candidates.add(p);
      }
    }

    let bestFuzzy = 0;
    for (const cand of candidates) {
      if (cand.length < 3) continue;
      const dist = osaDistance(qCompact, cand, maxDist);
      if (dist <= maxDist) {
        const s = 220 - dist * 40 - Math.min(20, Math.abs(cand.length - qCompact.length) * 5);
        if (s > bestFuzzy) bestFuzzy = s;
      } else if (cand.length <= 16 && isControlledSubsequence(qCompact, cand)) {
        if (120 > bestFuzzy) bestFuzzy = 120;
      }
    }
    consider(bestFuzzy);
  }

  return best;
}

export function rankPaletteItems(items: readonly PaletteItemInput[], query = "", frecencyState: FrecencyMap = {}, nowMs = 0): RankedPaletteItem[] {
  const list = Array.isArray(items)
    ? items.filter((item) => item && typeof item === "object" && item.allowed !== false)
    : [];
  const q = typeof query === "string" ? query.trim().toLowerCase() : "";
  const qCompact = normalizeCompact(q);
  const isAsciiQuery = qCompact.length > 0 && ASCII_COMPACT_RE.test(qCompact);

  const scored: { item: PaletteItemInput; idx: number; frecency: number; score: number }[] = [];
  for (let idx = 0; idx < list.length; idx += 1) {
    const item = list[idx];
    const frecency = computeFrecency(item.key, frecencyState, nowMs);
    if (!qCompact) {
      const score = frecency > 0 ? 1 + frecency : 1 / (idx + 1);
      scored.push({ item, idx, frecency, score });
      continue;
    }
    const base = scoreItemMatch(item, q, qCompact, isAsciiQuery);
    if (base <= 0) continue;
    const boost = Math.min(5, frecency * 0.8);
    scored.push({ item, idx, frecency, score: base + boost });
  }

  scored.sort((a, b) => {
    if (b.score !== a.score) return b.score - a.score;
    if (b.frecency !== a.frecency) return b.frecency - a.frecency;
    return a.idx - b.idx;
  });

  return scored.map(({ item, score }) => ({
    key: item.key,
    score,
    label: stripBold(item.label),
    description: stripBold(item.description ?? ""),
    kind: typeof item.kind === "string" ? item.kind : "command",
  }));
}

function classifyActionFamily(actionName: unknown): string {
  const s = typeof actionName === "string" ? actionName.toLowerCase() : "";
  if (!s) return "";
  if (s.includes("watch") || s.includes("monitor") || s.includes("alert")) return "local_watch";
  if (s.includes("feedback")) return "novel_feedback";
  if (s.includes("novel") || s.includes("chapter") || s.includes("book")) return "novel";
  if (
    s.includes("studio") ||
    s.includes("shot") ||
    s.includes("storyboard") ||
    s.includes("render")
  ) {
    return "studio";
  }
  if (s.includes("song") || s.includes("lyric") || s.includes("music")) return "song";
  if (s.includes("card") && s.includes("discuss")) return "discuss_cards";
  if (s.includes("discuss") || s.includes("group")) return "discuss_read";
  return "";
}

export function getNextStepHints(context: HintContext = {}): NextStepHint[] {
  if (!context || typeof context !== "object") return [];
  if (context.crisis === true) return [];
  if (context.crisisLevel && context.crisisLevel !== "none") return [];
  if (context.mode && context.mode !== "friend") return [];
  if (context.forbidTools === true || context.forbid_tools === true) return [];

  const perms: HintPermissions =
    context.permissions && typeof context.permissions === "object" ? context.permissions : {};
  const can = (perm: string) => perms[perm] === true;

  const lastTool = typeof context.lastTool === "string" ? context.lastTool.toLowerCase() : "";
  const lastFamily = classifyActionFamily(lastTool);

  const actionCounts = new Map<string, number>();
  if (Array.isArray(context.recentActions)) {
    for (const act of context.recentActions) {
      const fam = classifyActionFamily(act);
      if (fam) actionCounts.set(fam, (actionCounts.get(fam) ?? 0) + 1);
    }
  }
  const freqBoost = (fam: string) => {
    const cnt = actionCounts.get(fam) ?? 0;
    return cnt >= 2 ? Math.min(18, cnt * 4) : 0;
  };

  const candidates: (NextStepHint & { score: number })[] = [];
  const pushHint = (id: string, label: string, command: string, reason: string, score: number) => {
    const cleanLabel = stripBold(label);
    const cleanCommand = stripBold(command);
    const cleanReason = stripBold(reason);
    if (!id || !cleanLabel || !cleanCommand) return;
    candidates.push({ id, label: cleanLabel, command: cleanCommand, reason: cleanReason, score });
  };

  // Local watch unread alerts & monitoring continuation
  const unreadWatch =
    typeof context.unreadWatchCount === "number" && Number.isFinite(context.unreadWatchCount)
      ? Math.max(0, Math.floor(context.unreadWatchCount))
      : 0;
  if (can("local_watch")) {
    if (unreadWatch > 0) {
      pushHint(
        "watch-unread",
        `查看 ${unreadWatch} 条未读观察提醒`,
        "查看本机观察未读告警",
        "本机观察有新的未读提醒",
        95 + (lastFamily === "local_watch" ? 10 : 0) + freqBoost("local_watch"),
      );
      pushHint(
        "watch-summary",
        "汇总本机观察监控状态",
        "汇总本机观察告警",
        "快速确认当前监控状态",
        68 + freqBoost("local_watch"),
      );
    } else if (lastFamily === "local_watch" || (actionCounts.get("local_watch") ?? 0) >= 2) {
      pushHint(
        "watch-status",
        "检查本机观察监控状态",
        "查看本机观察",
        "延续高频监控检查",
        74 + freqBoost("local_watch"),
      );
    }
  }

  // Novel workspace
  const novelTitle = stripBold(context.activeNovelTitle);
  const novelActive =
    Boolean(novelTitle) || lastFamily === "novel" || lastFamily === "novel_feedback";
  if (novelActive || (actionCounts.get("novel") ?? 0) >= 2) {
    if (can("novel_feedback")) {
      pushHint(
        "novel-feedback",
        novelTitle ? `给《${novelTitle}》提一条意见` : "提交书斋读后意见",
        novelTitle ? `给《${novelTitle}》提意见` : "打开书斋提交意见",
        novelTitle ? `正在跟进《${novelTitle}》` : "刚刚查看了书斋",
        (lastFamily === "novel" || lastFamily === "novel_feedback" ? 92 : 66) +
          freqBoost("novel_feedback"),
      );
    }
    if (can("novel")) {
      pushHint(
        "novel-next",
        novelTitle ? `查看或续写《${novelTitle}》下一章` : "打开书斋继续阅读",
        novelTitle ? `查看《${novelTitle}》下一章` : "打开书斋",
        novelTitle ? `继续《${novelTitle}》的进度` : "延续书斋高频操作",
        (lastFamily === "novel" ? 88 : 64) + freqBoost("novel"),
      );
    }
  }

  // Studio workspace
  const studioProject = stripBold(context.activeStudioProject);
  const studioActive = Boolean(studioProject) || lastFamily === "studio";
  if (studioActive || (actionCounts.get("studio") ?? 0) >= 2) {
    if (can("studio")) {
      pushHint(
        "studio-shots",
        studioProject ? `查看《${studioProject}》分镜与失败项` : "查看工作室分镜进度",
        studioProject ? `查看《${studioProject}》分镜状态` : "打开工作室",
        studioProject ? `正在跟进项目《${studioProject}》` : "刚刚查看了工作室",
        (lastFamily === "studio" ? 92 : 66) + freqBoost("studio"),
      );
      pushHint(
        "studio-cost",
        studioProject ? `核对《${studioProject}》花费` : "查看工作室花费统计",
        studioProject ? `查看《${studioProject}》花费` : "查看工作室花费",
        "快速了解当前渲染花费",
        (lastFamily === "studio" ? 80 : 56) + freqBoost("studio"),
      );
    }
  }

  // Song workspace
  const songTitle = stripBold(context.activeSongTitle);
  const songActive = Boolean(songTitle) || lastFamily === "song";
  if (songActive || (actionCounts.get("song") ?? 0) >= 2) {
    if (can("song")) {
      pushHint(
        "song-lyrics",
        songTitle ? `修改《${songTitle}》副歌与歌词` : "继续修改歌词",
        songTitle ? `修改《${songTitle}》副歌` : "打开写歌项目",
        songTitle ? `正在打磨《${songTitle}》` : "刚刚查看了写歌项目",
        (lastFamily === "song" ? 92 : 66) + freqBoost("song"),
      );
      pushHint(
        "song-check",
        songTitle ? `对《${songTitle}》做歌词自检` : "执行歌词自检",
        songTitle ? `自检《${songTitle}》歌词` : "歌词自检",
        "检查韵脚、段落与节奏",
        (lastFamily === "song" ? 82 : 58) + freqBoost("song"),
      );
    }
  }

  // Discuss workspace
  const discussGroup = stripBold(context.activeDiscussGroup);
  const discussActive =
    Boolean(discussGroup) || lastFamily === "discuss_read" || lastFamily === "discuss_cards";
  if (
    discussActive ||
    (actionCounts.get("discuss_read") ?? 0) >= 2 ||
    (actionCounts.get("discuss_cards") ?? 0) >= 2
  ) {
    if (can("discuss_read")) {
      pushHint(
        "discuss-read",
        discussGroup ? `查看「${discussGroup}」最新讨论` : "查看讨论群动态",
        discussGroup ? `查看${discussGroup}最新讨论` : "打开讨论群",
        discussGroup ? `关注「${discussGroup}」进展` : "刚刚查看了讨论群",
        (lastFamily === "discuss_read" ? 90 : 65) + freqBoost("discuss_read"),
      );
    }
    if (can("discuss_cards")) {
      pushHint(
        "discuss-cards",
        discussGroup ? `查看「${discussGroup}」调研卡片` : "查看讨论群调研卡片",
        discussGroup ? `查看${discussGroup}卡片` : "查看调研卡片",
        "整理可复用的讨论结论",
        (lastFamily === "discuss_cards" ? 84 : 55) + freqBoost("discuss_cards"),
      );
    }
  }

  // Sort by score descending, keep stable order, dedupe by id, cap at MAX_HINTS.
  const indexed = candidates.map((c, idx) => ({ c, idx }));
  indexed.sort((a, b) => {
    if (b.c.score !== a.c.score) return b.c.score - a.c.score;
    return a.idx - b.idx;
  });

  const seen = new Set<string>();
  const out: NextStepHint[] = [];
  for (const { c } of indexed) {
    if (seen.has(c.id)) continue;
    seen.add(c.id);
    out.push({ id: c.id, label: c.label, command: c.command, reason: c.reason });
    if (out.length >= MAX_HINTS) break;
  }
  return out;
}

function isValidHistoryEntry(entry: unknown): entry is string {
  if (typeof entry !== "string") return false;
  const trimmed = entry.trim();
  if (!trimmed) return false;
  if (trimmed === "[发了一张图片]" || trimmed === "[图片]") return false;
  if (IMAGE_PLACEHOLDER_RE.test(trimmed)) return false;
  return true;
}

export function stepPromptHistory(state: PromptHistoryState = {}, direction: "up" | "down" = "up"): PromptHistoryResult {
  const base: PromptHistoryState = state && typeof state === "object" ? state : {};
  const input = typeof base.input === "string" ? base.input : "";
  const history = Array.isArray(base.history) ? base.history : [];
  const rawCursor = base.cursor;
  const cursor =
    typeof rawCursor === "number" &&
    Number.isInteger(rawCursor) &&
    rawCursor >= 0 &&
    rawCursor < history.length
      ? rawCursor
      : -1;
  const savedDraft = typeof base.savedDraft === "string" ? base.savedDraft : "";
  const allowDraftRoundtrip = base.allowDraftRoundtrip === true;

  if (direction === "up") {
    if (cursor === -1) {
      if (input.trim() !== "" && !allowDraftRoundtrip) {
        return { ...base, input, cursor: -1, savedDraft, changed: false };
      }
      for (let i = history.length - 1; i >= 0; i -= 1) {
        if (isValidHistoryEntry(history[i])) {
          return { ...base, input: history[i], cursor: i, savedDraft: input, changed: true };
        }
      }
      return { ...base, input, cursor: -1, savedDraft, changed: false };
    }

    const currentTrim = (typeof history[cursor] === "string" ? history[cursor] : input).trim();
    for (let i = cursor - 1; i >= 0; i -= 1) {
      if (!isValidHistoryEntry(history[i])) continue;
      if (history[i].trim() === currentTrim) continue;
      return { ...base, input: history[i], cursor: i, savedDraft, changed: true };
    }
    return { ...base, input, cursor, savedDraft, changed: false };
  }

  if (direction === "down") {
    if (cursor === -1) {
      return { ...base, input, cursor: -1, savedDraft, changed: false };
    }

    const currentTrim = (typeof history[cursor] === "string" ? history[cursor] : input).trim();
    for (let i = cursor + 1; i < history.length; i += 1) {
      if (!isValidHistoryEntry(history[i])) continue;
      if (history[i].trim() === currentTrim) continue;
      return { ...base, input: history[i], cursor: i, savedDraft, changed: true };
    }
    return { ...base, input: savedDraft, cursor: -1, savedDraft: "", changed: true };
  }

  return { ...base, input, cursor, savedDraft, changed: false };
}

export function isImeEvent(event: ComposerKeyEventLike | null | undefined, isComposingRef: ComposingFlag): boolean {
  if (isComposingRef === true) return true;
  if (isComposingRef && typeof isComposingRef === "object" && isComposingRef.current === true) {
    return true;
  }
  if (!event || typeof event !== "object") return false;
  if (event.isComposing === true) return true;
  if (Number(event.keyCode) === 229 || Number(event.which) === 229) return true;
  const nativeEvent = event.nativeEvent;
  if (nativeEvent && typeof nativeEvent === "object") {
    if (nativeEvent.isComposing === true) return true;
    if (Number(nativeEvent.keyCode) === 229 || Number(nativeEvent.which) === 229) return true;
  }
  return false;
}

export function resolveComposerEnter(event: ComposerKeyEventLike | null | undefined, isComposingRef: ComposingFlag, context: ComposerEnterContext = {}): ComposerEnterDecision {
  if (!event || event.key !== "Enter") {
    return { action: "ignore", reason: "not_enter" };
  }
  if (isImeEvent(event, isComposingRef)) {
    return { action: "ignore", reason: "ime" };
  }
  const ne: ComposerNativeEventLike | null = event.nativeEvent && typeof event.nativeEvent === "object" ? event.nativeEvent : null;
  if (event.repeat === true || ne?.repeat === true) {
    return { action: "ignore", reason: "repeat" };
  }
  if (event.shiftKey === true || ne?.shiftKey === true) {
    return { action: "newline", reason: "shift_enter" };
  }
  const ctx: ComposerEnterContext = context && typeof context === "object" ? context : {};
  if (
    ctx.disabled === true ||
    ctx.canSubmit === false ||
    ctx.isSubmitting === true ||
    ctx.isSending === true
  ) {
    return { action: "ignore", reason: "disabled" };
  }
  const hasMod =
    event.metaKey === true ||
    event.ctrlKey === true ||
    ne?.metaKey === true ||
    ne?.ctrlKey === true;
  if (ctx.requireModEnter === true && !hasMod) {
    return { action: "newline", reason: "require_mod_enter" };
  }
  return { action: "submit", reason: "enter" };
}

function cloneValue<T>(value: T, seen = new WeakMap<object, unknown>()): T {
  if (value === null || typeof value !== "object") return value;
  if (seen.has(value)) return seen.get(value) as T;
  if (Array.isArray(value)) {
    const arr: unknown[] = [];
    seen.set(value, arr);
    for (let i = 0; i < value.length; i += 1) {
      arr.push(cloneValue(value[i], seen));
    }
    return arr as T;
  }
  if (value instanceof Date) return new Date(value.getTime()) as T;
  const proto = Object.getPrototypeOf(value);
  if (proto !== Object.prototype && proto !== null) return value;
  const copy: Record<string, unknown> = proto === null ? Object.create(null) : {};
  seen.set(value, copy);
  for (const key of Object.keys(value as Record<string, unknown>)) {
    copy[key] = cloneValue((value as Record<string, unknown>)[key], seen);
  }
  return copy as T;
}

function hasNonEmptyText(value: unknown): value is string {
  if (typeof value !== "string") return false;
  return value.replace(/[\u200b-\u200d\ufeff]/g, "").trim().length > 0;
}

function hasNonEmptyCard(value: unknown): boolean {
  if (typeof value === "string") return hasNonEmptyText(value);
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return Object.keys(value).length > 0;
  }
  return false;
}

const MEDIA_URL_FIELDS = [
  "imageUrl",
  "image_url",
  "audioUrl",
  "audio_url",
  "videoUrl",
  "video_url",
  "fileUrl",
  "file_url",
];
const CARD_FIELDS = [
  "card",
  "cardData",
  "card_data",
  "generatedImage",
  "generated_image",
  "imageGenerationRetry",
  "image_generation_retry",
  "confirmCard",
  "confirm_card",
  "confirmationCard",
  "confirmation_card",
  "toolCard",
  "tool_card",
  "draftCard",
  "draft_card",
  "draft",
  "image",
];
const MEDIA_LIST_FIELDS = [
  "attachments",
  "images",
  "cards",
  "media",
  "toolCalls",
  "tool_calls",
  "files",
];
const STRUCTURED_LIST_FIELDS = ["blocks", "parts"];

function hasNonEmptyListItem(value: unknown): boolean {
  if (!Array.isArray(value) || value.length === 0) return false;
  return value.some((item) => {
    if (typeof item === "string") return hasNonEmptyText(item);
    if (item && typeof item === "object" && !Array.isArray(item)) {
      const rec = item as Record<string, unknown>;
      if ("text" in rec || "content" in rec) {
        return hasNonEmptyText(rec.text) || hasNonEmptyText(rec.content) || Object.keys(rec).some((k) => k !== "type" && k !== "text" && k !== "content" && rec[k] !== null && rec[k] !== undefined && rec[k] !== "");
      }
      return Object.keys(rec).length > 0;
    }
    return false;
  });
}

function hasSubstantialContent(msg: BubbleLike, eventType: string, keepError: boolean): boolean {
  const rec = msg as unknown as Record<string, unknown>;
  if (hasNonEmptyText(msg.content)) return true;
  if (Array.isArray(msg.content) && hasNonEmptyListItem(msg.content)) return true;
  if (hasNonEmptyText(msg.text)) return true;

  for (const field of MEDIA_URL_FIELDS) {
    if (hasNonEmptyText(rec[field])) return true;
  }
  for (const field of CARD_FIELDS) {
    if (hasNonEmptyCard(rec[field])) return true;
  }
  for (const field of MEDIA_LIST_FIELDS) {
    const val = rec[field];
    if (Array.isArray(val) && val.length > 0) return true;
  }
  for (const field of STRUCTURED_LIST_FIELDS) {
    if (hasNonEmptyListItem(rec[field])) return true;
  }
  if (eventType === "error" && keepError === true) {
    if (
      msg.isError === true ||
      msg.status === "error" ||
      hasNonEmptyText(msg.errorMessage) ||
      hasNonEmptyCard(msg.error) ||
      msg.error === true
    ) {
      return true;
    }
  }
  return false;
}

function clearStreamingMarkers(msg: BubbleLike): void {
  msg.isTyping = false;
  delete msg.generationStatus;
  if (msg.isStreaming === true) msg.isStreaming = false;
  if (msg.streaming === true) delete msg.streaming;
  if (msg.status === "typing") delete msg.status;
}

export function reconcileReplyBubbles<T extends BubbleLike>(messages: readonly T[], event: ReconcileBubbleEvent = {}): T[] {
  if (!Array.isArray(messages)) return [];
  const ev: ReconcileBubbleEvent = event && typeof event === "object" ? event : {};
  const eventType = typeof ev.type === "string" ? ev.type : "finalize";
  const replyId = typeof ev.replyId === "string" ? ev.replyId : "";
  const keepError = ev.keepError === true;
  const shouldCleanAll =
    eventType === "finalize" ||
    eventType === "abort" ||
    eventType === "error" ||
    eventType === "replace_typing";

  const cleaned: T[] = [];
  for (const raw of messages) {
    if (!raw || typeof raw !== "object") continue;
    const msg = cloneValue(raw);
    if (msg.role !== "assistant") {
      cleaned.push(msg);
      continue;
    }

    const isTarget = replyId.length > 0 && msg.id === replyId;
    const substantial = hasSubstantialContent(msg, eventType, keepError);

    if (shouldCleanAll) {
      clearStreamingMarkers(msg);
      if (!substantial) continue;
      cleaned.push(msg);
      continue;
    }

    if (isTarget) {
      clearStreamingMarkers(msg);
      if (!substantial) continue;
    }
    cleaned.push(msg);
  }

  // Dedupe stacked assistant bubbles sharing the same non-empty (trimmed) id:
  // keep only the last substantial occurrence. Never touch non-assistant or id-less items.
  const lastAssistantIdx = new Map<string, number>();
  for (let i = 0; i < cleaned.length; i += 1) {
    const m = cleaned[i];
    if (m.role === "assistant" && typeof m.id === "string" && m.id.trim().length > 0) {
      lastAssistantIdx.set(m.id.trim(), i);
    }
  }
  const out: T[] = [];
  for (let i = 0; i < cleaned.length; i += 1) {
    const m = cleaned[i];
    if (m.role === "assistant" && typeof m.id === "string" && m.id.trim().length > 0) {
      if (lastAssistantIdx.get(m.id.trim()) !== i) continue;
    }
    out.push(m);
  }
  return out;
}
