export const THEME_STORAGE_KEY = "chloe-theme";

export type ThemeId =
  | "default"
  | "song-mountain"
  | "kyoto-moss"
  | "tokyo-rain"
  | "kanagawa"
  | "aman-light"
  | "bordeaux-midnight"
  | "iceland-sand"
  | "mojave-dusk";

export interface ThemeDefinition {
  id: ThemeId;
  label: string;
  subtitle: string;
  lightPaper: string;
  darkPaper: string;
  lightAccent: string;
  darkAccent: string;
  lightPreview: string | null;
  darkPreview: string | null;
}

export const THEMES: readonly ThemeDefinition[] = [
  {
    id: "default",
    label: "天青 · 建盏",
    subtitle: "汝窑天青与建盏黑釉",
    lightPaper: "#E8EEEA",
    darkPaper: "#161412",
    lightAccent: "#93AFA4",
    darkAccent: "#7A6650",
    lightPreview: null,
    darkPreview: null,
  },
  {
    id: "song-mountain",
    label: "松烟 · 宋山",
    subtitle: "北宋留白水墨远山",
    lightPaper: "#F5F2EC",
    darkPaper: "#121110",
    lightAccent: "#74582A",
    darkAccent: "#C8AE7E",
    lightPreview: "/themes/song-mountain-light.webp",
    darkPreview: "/themes/song-mountain-dark.webp",
  },
  {
    id: "kyoto-moss",
    label: "京都 · 苔庭",
    subtitle: "雨后苔石与竹影素墙",
    lightPaper: "#F2F5F4",
    darkPaper: "#101518",
    lightAccent: "#2D6460",
    darkAccent: "#85B4AE",
    lightPreview: "/themes/kyoto-moss-light.webp",
    darkPreview: "/themes/kyoto-moss-dark.webp",
  },
  {
    id: "tokyo-rain",
    label: "雨夜东京 · 画境",
    subtitle: "雨滴窗景散景与晨雾",
    lightPaper: "#F2F5F9",
    darkPaper: "#0E131B",
    lightAccent: "#1E5F8E",
    darkAccent: "#5CB8E6",
    lightPreview: "/themes/tokyo-rain-light.webp",
    darkPreview: "/themes/tokyo-rain-dark.webp",
  },
  {
    id: "kanagawa",
    label: "神奈川 · 墨浪",
    subtitle: "水墨浮世绘巨浪群青",
    lightPaper: "#F2ECBC",
    darkPaper: "#1F1F28",
    lightAccent: "#4D699B",
    darkAccent: "#7E9CD8",
    lightPreview: "/themes/kanagawa-light.webp",
    darkPreview: "/themes/kanagawa-dark.webp",
  },
  {
    id: "aman-light",
    label: "安缦 · 光影",
    subtitle: "玄武岩与洞石建筑光影",
    lightPaper: "#F4F3F0",
    darkPaper: "#111112",
    lightAccent: "#2B2A28",
    darkAccent: "#CFCBC2",
    lightPreview: "/themes/aman-light-light.webp",
    darkPreview: "/themes/aman-light-dark.webp",
  },
  {
    id: "bordeaux-midnight",
    label: "红酒 · 午夜",
    subtitle: "巴黎微水泥与奥斯曼晨光",
    lightPaper: "#F7F3F2",
    darkPaper: "#141013",
    lightAccent: "#7A2E43",
    darkAccent: "#D28E9C",
    lightPreview: "/themes/bordeaux-midnight-light.webp",
    darkPreview: "/themes/bordeaux-midnight-dark.webp",
  },
  {
    id: "iceland-sand",
    label: "冰岛 · 黑沙",
    subtitle: "玄武岩黑沙滩与北极雪原",
    lightPaper: "#F1F5F8",
    darkPaper: "#0E1216",
    lightAccent: "#245B73",
    darkAccent: "#8EC5D6",
    lightPreview: "/themes/iceland-sand-light.webp",
    darkPreview: "/themes/iceland-sand-dark.webp",
  },
  {
    id: "mojave-dusk",
    label: "落日 · 莫哈韦",
    subtitle: "沙丘余晖与晨光杏象牙",
    lightPaper: "#F7F1E8",
    darkPaper: "#15110E",
    lightAccent: "#9A4D24",
    darkAccent: "#DF9F6B",
    lightPreview: "/themes/mojave-dusk-light.webp",
    darkPreview: "/themes/mojave-dusk-dark.webp",
  },
];

export function parseThemeId(raw: string | null | undefined): ThemeId {
  const match = THEMES.find((theme) => theme.id === raw);
  return match ? match.id : "default";
}

export function getThemeDefinition(id: ThemeId): ThemeDefinition {
  return THEMES.find((theme) => theme.id === id) ?? THEMES[0];
}

export const GALLERY_THEME_IDS: readonly Exclude<ThemeId, "default">[] = [
  "song-mountain",
  "kyoto-moss",
  "tokyo-rain",
  "kanagawa",
  "aman-light",
  "bordeaux-midnight",
  "iceland-sand",
  "mojave-dusk",
];
