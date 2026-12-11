import React, { useEffect, useRef, useState, useCallback, useMemo } from 'react';
import { init, dispose, registerOverlay, getOverlayClass } from 'klinecharts';
import {
  TrendingUp,
  ArrowUpRight,
  Minus,
  Ruler,
  Square,
  Trash2,
  Eye,
  EyeOff,
  Smartphone,
  X,
  Move,
  ChevronDown,
  SlidersHorizontal,
  Brain,
  Loader2,
  History,
  Briefcase,
  FlaskConical,
  Zap,
  Activity,
  Clock,
} from 'lucide-react';
import { api } from '../api/client';
import { chartStreamManager, normalizeCandlePayload } from '../services/ChartStreamManager';
import { useBacktestStore } from '../stores/backtestStore';
import CenteredModal from './CenteredModal';
import SimpleMarkdown from './SimpleMarkdown';
import AccordionHistoryItem from './AccordionHistoryItem';
import SymbolDirectoryModal from './SymbolDirectoryModal';
import { t } from '../locales';

const TIMEFRAMES = [
  { id: '1m', label: '1m', period: { span: 1, type: 'minute' } },
  { id: '3m', label: '3m', period: { span: 3, type: 'minute' } },
  { id: '5m', label: '5m', period: { span: 5, type: 'minute' } },
  { id: '15m', label: '15m', period: { span: 15, type: 'minute' } },
  { id: '30m', label: '30m', period: { span: 30, type: 'minute' } },
  { id: '1h', label: '1H', period: { span: 1, type: 'hour' } },
  { id: '2h', label: '2H', period: { span: 2, type: 'hour' } },
  { id: '4h', label: '4H', period: { span: 4, type: 'hour' } },
  { id: '6h', label: '6H', period: { span: 6, type: 'hour' } },
  { id: '12h', label: '12H', period: { span: 12, type: 'hour' } },
  { id: '1d', label: '1D', period: { span: 1, type: 'day' } },
  { id: '1w', label: '1W', period: { span: 1, type: 'week' } },
  { id: '1M', label: '1M', period: { span: 1, type: 'month' } },
];

const DRAWING_TOOLS = [
  { id: 'ruler', labelKey: 'superchart.tools.ruler', Icon: Ruler },
  { id: 'rect', labelKey: 'superchart.tools.rect', Icon: Square },
  { id: 'segment', labelKey: 'superchart.tools.segment', Icon: TrendingUp },
  { id: 'rayLine', labelKey: 'superchart.tools.rayLine', Icon: ArrowUpRight },
  { id: 'horizontalStraightLine', labelKey: 'superchart.tools.horizontalStraightLine', Icon: Minus },
];

const BACKTEST_STRATEGIES = [
  { id: 'کراس‌اور میانگین‌های متحرک (EMA 9/21)', label: 'کراس‌اور میانگین‌های متحرک (EMA 9/21)' },
  { id: 'تقاطع مکدی (MACD Crossover)', label: 'تقاطع مکدی (MACD Crossover)' },
  { id: 'واگرایی صعودی/نزولی RSI', label: 'واگرایی صعودی/نزولی RSI' },
  { id: 'اشباع خرید و فروش RSI (30/70)', label: 'اشباع خرید و فروش RSI (30/70)' },
  { id: 'استراتژی شکست باند بولینگر (Bollinger Breakout)', label: 'استراتژی شکست باند بولینگر (Bollinger Breakout)' },
  { id: 'بازگشت به میانگین باند بولینگر (Mean Reversion)', label: 'بازگشت به میانگین باند بولینگر (Mean Reversion)' },
  { id: 'الگوی پوشای صعودی/نزولی (Engulfing)', label: 'الگوی پوشای صعودی/نزولی (Engulfing)' },
  { id: 'الگوی پین‌بار و شدوی برگشتی (Pin Bar)', label: 'الگوی پین‌بار و شدوی برگشتی (Pin Bar)' },
  { id: 'شکست خط روند با حجم بالا (Trendline + Volume)', label: 'شکست خط روند با حجم بالا (Trendline + Volume)' },
  { id: 'استراتژی تقاطع طلایی و مرگ (SMA 50/200)', label: 'استراتژی تقاطع طلایی و مرگ (SMA 50/200)' },
  { id: 'اسکلپ پولبک به EMA 20', label: 'اسکلپ پولبک به EMA 20' },
  { id: 'شکست سقف و کف کانال قیمت (Donchian Breakout)', label: 'شکست سقف و کف کانال قیمت (Donchian Breakout)' },
  { id: 'استراتژی اردربلاک و نقدینگی (Smart Money OB)', label: 'استراتژی اردربلاک و نقدینگی (Smart Money OB)' },
  { id: 'شکست ساختار بازار و FVG (BOS + Fair Value Gap)', label: 'شکست ساختار بازار و FVG (BOS + Fair Value Gap)' },
  { id: 'واگرایی مخفی روند (Hidden Divergence)', label: 'واگرایی مخفی روند (Hidden Divergence)' },
  { id: 'فشردگی نوسان و انفجار قیمت (Bollinger Squeeze)', label: 'فشردگی نوسان و انفجار قیمت (Bollinger Squeeze)' },
  { id: 'بریک‌اوت رنج آسیا و سشن لندن', label: 'بریک‌اوت رنج آسیا و سشن لندن' },
  { id: 'استراتژی سه کندل هم‌جهت مومنتوم (3-Bar Momentum)', label: 'استراتژی سه کندل هم‌جهت مومنتوم (3-Bar Momentum)' },
];

const hexToRgba = (hex, alpha = 0.16) => {
  if (typeof hex !== 'string' || !hex.startsWith('#')) {
    return `rgba(59, 130, 246, ${alpha})`;
  }
  const clean = hex.slice(1);
  const full = clean.length === 3 ? clean.split('').map((c) => c + c).join('') : clean;
  const num = parseInt(full, 16);
  if (Number.isNaN(num)) return `rgba(59, 130, 246, ${alpha})`;
  const r = (num >> 16) & 255;
  const g = (num >> 8) & 255;
  const b = num & 255;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
};

const formatDurationMs = (ms) => {
  if (!Number.isFinite(ms) || ms <= 0) return '';
  const totalMins = Math.round(ms / 60000);
  if (totalMins < 60) return `${totalMins}m`;
  const totalHours = Math.floor(totalMins / 60);
  const mins = totalMins % 60;
  if (totalHours < 24) return mins > 0 ? `${totalHours}h ${mins}m` : `${totalHours}h`;
  const days = Math.floor(totalHours / 24);
  const hours = totalHours % 24;
  return hours > 0 ? `${days}d ${hours}h` : `${days}d`;
};

const formatRulerPriceDiff = (diff, refPrice) => {
  const abs = Math.abs(diff);
  const sign = diff >= 0 ? '+' : '-';
  if (Math.abs(refPrice) < 0.01) return `${sign}${abs.toFixed(6)}`;
  if (Math.abs(refPrice) < 10) return `${sign}${abs.toFixed(4)}`;
  return `${sign}${abs.toFixed(2)}`;
};

const registerCustomChartOverlays = () => {
  if (!getOverlayClass('rect')) {
    registerOverlay({
      name: 'rect',
      totalStep: 3,
      needDefaultPointFigure: true,
      needDefaultXAxisFigure: true,
      needDefaultYAxisFigure: true,
      createPointFigures: ({ coordinates, overlay }) => {
        if (!Array.isArray(coordinates) || coordinates.length < 2) return [];
        const [p1, p2] = coordinates;
        const x = Math.min(p1.x, p2.x);
        const y = Math.min(p1.y, p2.y);
        const width = Math.max(1, Math.abs(p2.x - p1.x));
        const height = Math.max(1, Math.abs(p2.y - p1.y));
        const lineColor = overlay?.styles?.line?.color || '#3b82f6';
        return [
          {
            type: 'rect',
            attrs: { x, y, width, height },
            styles: {
              style: 'stroke_fill',
              color: hexToRgba(lineColor, 0.14),
              borderColor: lineColor,
              borderSize: overlay?.styles?.line?.size || 2,
              borderRadius: 2,
            },
          },
        ];
      },
    });
  }

  if (!getOverlayClass('ruler')) {
    registerOverlay({
      name: 'ruler',
      totalStep: 3,
      needDefaultPointFigure: true,
      needDefaultXAxisFigure: true,
      needDefaultYAxisFigure: true,
      createPointFigures: ({ coordinates, overlay, bounding }) => {
        if (!Array.isArray(coordinates) || coordinates.length < 2) return [];
        const pts = overlay?.points || [];
        if (pts.length < 2) return [];

        const [c1, c2] = coordinates;
        const [p1, p2] = pts;
        const v1 = Number(p1?.value ?? 0);
        const v2 = Number(p2?.value ?? 0);
        const diff = v2 - v1;
        const pct = v1 !== 0 ? (diff / v1) * 100 : 0;
        const isGain = diff >= 0;
        const baseColor = isGain ? '#10b981' : '#f43f5e';
        const customColor = overlay?.styles?.line?.color;
        const accentColor =
          customColor && customColor !== '#3b82f6' ? customColor : baseColor;

        const x = Math.min(c1.x, c2.x);
        const y = Math.min(c1.y, c2.y);
        const width = Math.max(1, Math.abs(c2.x - c1.x));
        const height = Math.max(1, Math.abs(c2.y - c1.y));
        const midX = x + width / 2;
        const midY = y + height / 2;

        const bars =
          typeof p1?.dataIndex === 'number' && typeof p2?.dataIndex === 'number'
            ? Math.abs(p2.dataIndex - p1.dataIndex)
            : null;
        const timeStr =
          typeof p1?.timestamp === 'number' && typeof p2?.timestamp === 'number'
            ? formatDurationMs(Math.abs(p2.timestamp - p1.timestamp))
            : '';

        const pctSign = pct >= 0 ? '+' : '';
        const diffStr = formatRulerPriceDiff(diff, v1);
        const parts = [`${pctSign}${pct.toFixed(2)}% (${diffStr})`];
        if (bars !== null) parts.push(`${bars} bars`);
        if (timeStr) parts.push(timeStr);
        const labelText = parts.join(' • ');

        const maxW = Number(bounding?.width || 320);
        const maxH = Number(bounding?.height || 260);
        const labelX = Math.min(Math.max(midX, 90), Math.max(90, maxW - 90));
        const rawLabelY = isGain ? y - 28 : y + height + 8;
        const labelY = Math.min(Math.max(rawLabelY, 6), Math.max(6, maxH - 26));

        return [
          {
            type: 'rect',
            attrs: { x, y, width, height },
            styles: {
              style: 'stroke_fill',
              color: hexToRgba(accentColor, 0.14),
              borderColor: accentColor,
              borderSize: 1.5,
              borderStyle: 'dashed',
              borderDashedValue: [4, 3],
            },
          },
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x, y: midY },
                { x: x + width, y: midY },
              ],
            },
            styles: { style: 'dashed', color: accentColor, size: 1, dashedValue: [3, 3] },
            ignoreEvent: true,
          },
          {
            type: 'line',
            attrs: {
              coordinates: [
                { x: midX, y },
                { x: midX, y: y + height },
              ],
            },
            styles: { style: 'dashed', color: accentColor, size: 1, dashedValue: [3, 3] },
            ignoreEvent: true,
          },
          {
            type: 'text',
            attrs: {
              x: labelX,
              y: labelY,
              text: labelText,
              align: 'center',
              baseline: 'top',
            },
            styles: {
              style: 'stroke_fill',
              color: '#f8fafc',
              size: 11,
              weight: 'bold',
              backgroundColor: 'rgba(15, 23, 42, 0.92)',
              borderColor: accentColor,
              borderSize: 1,
              borderRadius: 6,
              paddingLeft: 8,
              paddingRight: 8,
              paddingTop: 4,
              paddingBottom: 4,
            },
            ignoreEvent: true,
          },
        ];
      },
    });
  }
};

registerCustomChartOverlays();

const SHAPE_COLORS = [
  '#3b82f6',
  '#10b981',
  '#f43f5e',
  '#f59e0b',
  '#a855f7',
  '#e2e8f0',
];

const INDICATORS = [
  { id: 'MA', label: 'MA', desc: 'میانگین متحرک ساده (Moving Average)', isOverlay: true },
  { id: 'EMA', label: 'EMA', desc: 'میانگین متحرک نمایی (Exponential MA)', isOverlay: true },
  { id: 'BOLL', label: 'BOLL', desc: 'باندهای بولینگر (Bollinger Bands)', isOverlay: true },
  { id: 'VOL', label: 'VOL', desc: 'حجم معاملات (Volume)', isOverlay: false },
  { id: 'MACD', label: 'MACD', desc: 'مکدی و هیستوگرام مومنتوم', isOverlay: false },
  { id: 'RSI', label: 'RSI', desc: 'شاخص قدرت نسبی (RSI 14)', isOverlay: false },
];

const DRAWINGS_STORAGE_PREFIX = 'superchart_drawings_v1_';
const INDICATORS_STORAGE_KEY = 'superchart_indicators_v1';
const LEGEND_STORAGE_KEY = 'superchart_legend_visible_v1';
const SYMBOL_STORAGE_KEY = 'superchart_active_symbol_v1';
const TIMEFRAME_STORAGE_KEY = 'superchart_active_timeframe_v1';
const CHART_VIEW_STATE_KEY = 'chart_view_state';
const DEFAULT_BAR_SPACE = 6;

const getChartViewKey = (sym, tf) =>
  `${String(sym || 'BTCUSDT').trim().toUpperCase()}_${String(tf || '15m').trim()}`;

const readChartViewState = (sym, tf) => {
  const saved = safeReadJson(CHART_VIEW_STATE_KEY, null);
  if (!saved || typeof saved !== 'object') {
    return { barSpace: DEFAULT_BAR_SPACE, offsetRightDistance: null, rightVisibleTimestamp: null };
  }
  const viewKey = getChartViewKey(sym, tf);
  const entry = saved.byView?.[viewKey] || (sym && saved.bySymbol?.[sym]) || saved;
  const rawBar = typeof entry?.barSpace === 'number' ? entry.barSpace : entry?.barSpace?.bar;
  const barSpace = Number.isFinite(rawBar) && rawBar > 1 ? rawBar : DEFAULT_BAR_SPACE;
  const offsetRightDistance = Number.isFinite(entry?.offsetRightDistance)
    ? entry.offsetRightDistance
    : null;
  const rightVisibleTimestamp =
    Number.isFinite(entry?.rightVisibleTimestamp) && entry.rightVisibleTimestamp > 0
      ? entry.rightVisibleTimestamp
      : null;
  return { barSpace, offsetRightDistance, rightVisibleTimestamp };
};

const safeReadStorage = (key, fallback = '') => {
  try {
    const raw = window.localStorage.getItem(key);
    return raw && raw.trim().length > 0 ? raw.trim() : fallback;
  } catch (e) {
    return fallback;
  }
};

const safeWriteStorage = (key, val) => {
  try {
    window.localStorage.setItem(key, String(val));
  } catch (e) {
    // Ignore restricted WebView localStorage failures
  }
};

const safeReadJson = (key, fallback) => {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch (e) {
    return fallback;
  }
};

const safeWriteJson = (key, val) => {
  try {
    window.localStorage.setItem(key, JSON.stringify(val));
  } catch (e) {
    // Ignore restricted WebView localStorage failures
  }
};

const inferPrecision = (bars) => {
  if (!bars || bars.length === 0) return 2;
  const sample = bars[bars.length - 1]?.close ?? 1;
  if (sample < 0.001) return 8;
  if (sample < 0.1) return 6;
  if (sample < 10) return 4;
  return 2;
};

export const buildSuperchartStyles = (showLegend, isLandscape) => ({
  grid: {
    show: true,
    horizontal: { color: '#1e293b', style: 'dashed' },
    vertical: { color: '#1e293b', style: 'dashed' },
  },
  candle: {
    bar: {
      upColor: '#10b981',
      downColor: '#f43f5e',
      upBorderColor: '#10b981',
      downBorderColor: '#f43f5e',
      upWickColor: '#10b981',
      downWickColor: '#f43f5e',
    },
    priceMark: {
      last: {
        show: true,
        upColor: '#10b981',
        downColor: '#f43f5e',
      },
    },
    tooltip: {
      showRule: showLegend ? 'always' : 'none',
      showType: 'standard',
      offsetTop: 2,
      offsetLeft: 6,
      title: {
        show: false,
        size: 10,
      },
      legend: {
        size: 10,
        color: '#94a3b8',
        defaultValue: '—',
        marginLeft: 6,
        marginRight: 4,
        marginTop: 2,
        marginBottom: 2,
        template: ({ current }) => {
          if (!current) return [];
          const isUp = current.close >= current.open;
          const valColor = isUp ? '#10b981' : '#f43f5e';
          return [
            { title: { text: 'O:', color: '#64748b' }, value: { text: String(current.open), color: valColor } },
            { title: { text: 'H:', color: '#64748b' }, value: { text: String(current.high), color: valColor } },
            { title: { text: 'L:', color: '#64748b' }, value: { text: String(current.low), color: valColor } },
            { title: { text: 'C:', color: '#64748b' }, value: { text: String(current.close), color: valColor } },
          ];
        },
      },
    },
  },
  indicator: {
    tooltip: {
      showRule: showLegend ? 'always' : 'none',
      title: {
        show: showLegend,
        size: 10,
        color: '#94a3b8',
      },
      legend: {
        size: 10,
        color: '#94a3b8',
      },
    },
  },
  overlay: {
    point: {
      color: '#3b82f6',
      borderColor: 'rgba(59, 130, 246, 0.35)',
      borderSize: 2,
      radius: 8,
      activeColor: '#60a5fa',
      activeBorderColor: 'rgba(96, 165, 250, 0.45)',
      activeBorderSize: 5,
      activeRadius: 11,
    },
    line: {
      style: 'solid',
      size: 2.5,
      color: '#3b82f6',
      dashedValue: [2, 2],
    },
  },
  xAxis: {
    axisLine: { color: '#334155' },
    tickText: { color: '#94a3b8', size: 10 },
  },
  yAxis: isLandscape
    ? {
        size: 76,
        axisLine: { color: '#475569', size: 1.5 },
        tickLine: { color: '#475569', length: 4 },
        tickText: { color: '#cbd5e1', size: 11, marginStart: 6, marginEnd: 8 },
      }
    : {
        size: 70,
        axisLine: { color: '#334155', size: 1 },
        tickLine: { color: '#334155', length: 3 },
        tickText: { color: '#cbd5e1', size: 10, marginStart: 6, marginEnd: 8 },
      },
  separator: {
    size: 2,
    activeSize: 22,
    dragEnabled: true,
    color: '#334155',
    fill: true,
    activeBackgroundColor: 'rgba(245, 158, 11, 0.25)',
  },
  crosshair: {
    horizontal: { line: { color: '#64748b' } },
    vertical: { line: { color: '#64748b' } },
  },
});

const mapRotatedTouch = (touch, rootBox, target) => {
  const clientX = rootBox.left + (touch.clientY - rootBox.top);
  const clientY = rootBox.top + (rootBox.right - touch.clientX);
  return new Touch({
    identifier: touch.identifier,
    target,
    clientX,
    clientY,
    pageX: clientX + window.scrollX,
    pageY: clientY + window.scrollY,
    screenX: clientX,
    screenY: clientY,
    radiusX: touch.radiusX || 1,
    radiusY: touch.radiusY || 1,
    rotationAngle: touch.rotationAngle || 0,
    force: touch.force || 1,
  });
};

const SuperchartView = ({
  pairs = [],
  marketPrices = {},
  initialSymbol = 'BTCUSDT',
  initialTimeframe = '15m',
  userRole = 'USER',
  initialAiFreeUsesToday = 0,
  initialAiDailyFreeLimit = 5,
  initialAiTokens = 0,
  onAiBalanceChange,
  onOpenVipModal,
  onOpenTokenCheckout,
  onOpenResilience,
  onAddToPortfolio,
  onForceVipLock,
  isDesktopLandscape = false,
  onSymbolChange,
  onTimeframeChange,
  backtestOpenNonce = 0,
  onConsumeBacktestOpen,
}) => {
  const wrapperRef = useRef(null);
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const isRestoringRef = useRef(false);
  const dragCleanupRef = useRef(null);
  const sepDragCleanupRef = useRef(null);

  const [isChartReady, setIsChartReady] = useState(false);
  const [symbol, setSymbol] = useState(() => safeReadStorage(SYMBOL_STORAGE_KEY) || initialSymbol || 'BTCUSDT');
  const [timeframe, setTimeframe] = useState(() => safeReadStorage(TIMEFRAME_STORAGE_KEY) || initialTimeframe || '15m');

  useEffect(() => {
    if (initialSymbol) setSymbol(initialSymbol);
  }, [initialSymbol]);

  useEffect(() => {
    if (initialTimeframe) setTimeframe(initialTimeframe);
  }, [initialTimeframe]);

  useEffect(() => {
    if (!symbol) return;
    safeWriteStorage(SYMBOL_STORAGE_KEY, symbol);
    onSymbolChange?.(symbol);
  }, [symbol, onSymbolChange]);

  useEffect(() => {
    if (!timeframe) return;
    safeWriteStorage(TIMEFRAME_STORAGE_KEY, timeframe);
    onTimeframeChange?.(timeframe);
  }, [timeframe, onTimeframeChange]);
  const [activeTool, setActiveTool] = useState(null);
  const [selectedOverlay, setSelectedOverlay] = useState(null); // { id, color, paneId }
  const [dragHandlePos, setDragHandlePos] = useState(null); // { x, y }
  const [isDraggingHandle, setIsDraggingHandle] = useState(false);
  const [separators, setSeparators] = useState([]); // [{ id, top, topPaneId, bottomPaneId }]
  const [draggingSepId, setDraggingSepId] = useState(null);

  const [isSymbolModalOpen, setIsSymbolModalOpen] = useState(false);
  const [directorySymbols, setDirectorySymbols] = useState([]);
  const [isIndicatorsModalOpen, setIsIndicatorsModalOpen] = useState(false);

  const [activeIndicators, setActiveIndicators] = useState(() => {
    const saved = safeReadJson(INDICATORS_STORAGE_KEY, ['VOL']);
    return Array.isArray(saved) ? saved : ['VOL'];
  });
  const [showLegend, setShowLegend] = useState(() => {
    const saved = safeReadJson(LEGEND_STORAGE_KEY, true);
    return typeof saved === 'boolean' ? saved : true;
  });
  const [isLandscape, setIsLandscape] = useState(false);
  const [isCssRotated, setIsCssRotated] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [errorBanner, setErrorBanner] = useState(null);
  const [retryNonce, setRetryNonce] = useState(0);
  const [isAnalyzingAi, setIsAnalyzingAi] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [aiToast, setAiToast] = useState(null);
  const [aiFreeUsesToday, setAiFreeUsesToday] = useState(initialAiFreeUsesToday);
  const [aiDailyFreeLimit, setAiDailyFreeLimit] = useState(initialAiDailyFreeLimit);
  const [aiTokens, setAiTokens] = useState(initialAiTokens);
  const [isRecentAiOpen, setIsRecentAiOpen] = useState(false);
  const [recentAiItems, setRecentAiItems] = useState([]);
  const [loadingRecentAi, setLoadingRecentAi] = useState(false);
  const [isToolsMenuOpen, setIsToolsMenuOpen] = useState(false);
  const toolsMenuRef = useRef(null);
  const [isTimeframeMenuOpen, setIsTimeframeMenuOpen] = useState(false);
  const timeframeMenuRef = useRef(null);
  const viewSaveTimerRef = useRef(null);
  const isRestoringViewRef = useRef(false);
  const restoredKeyRef = useRef(null);
  const persistViewStateRef = useRef(null);
  const [isBacktestOpen, setIsBacktestOpen] = useState(false);
  const [btCapital, setBtCapital] = useState('1000');
  const [btLeverage, setBtLeverage] = useState(10);
  const [btStrategy, setBtStrategy] = useState(BACKTEST_STRATEGIES[0].id);
  const [btLocalError, setBtLocalError] = useState(null);
  const [strategyPrompt, setStrategyPrompt] = useState('');
  const [isBuildingStrategy, setIsBuildingStrategy] = useState(false);
  const [strategyBuildError, setStrategyBuildError] = useState(null);
  const [isSendingSupport, setIsSendingSupport] = useState(false);
  const [supportSent, setSupportSent] = useState(false);
  const aiToastTimerRef = useRef(null);

  const {
    isRunning: btLoading,
    result: btResult,
    error: btStoreError,
    dailyFreeBacktests,
    premiumBacktestTokens,
    customStrategy,
    strategyFailCount,
    runBacktest: runGlobalBacktest,
    clearError: clearBacktestStoreError,
    setCustomStrategy,
    incrementStrategyFailCount,
    resetStrategyFailCount,
  } = useBacktestStore();

  // Isolated ref preserving the last valid AI strategy JSON across failed refinements
  const lastValidStrategyRef = useRef(customStrategy);
  if (customStrategy && customStrategy.isSafe) {
    lastValidStrategyRef.current = customStrategy;
  }
  const preservedStrategy = customStrategy || lastValidStrategyRef.current;

  useEffect(() => {
    if (backtestOpenNonce > 0) {
      setIsBacktestOpen(true);
      onConsumeBacktestOpen?.();
    }
  }, [backtestOpenNonce, onConsumeBacktestOpen]);

  // Ensure Backtest panel & dropdown menus strictly reset closed when navigating away (unmount)
  useEffect(() => {
    return () => {
      setIsBacktestOpen(false);
      setIsToolsMenuOpen(false);
      setIsTimeframeMenuOpen(false);
    };
  }, []);

  // Close Advanced Tools & Timeframe dropdowns when clicking outside or pressing Escape
  useEffect(() => {
    if (!isToolsMenuOpen && !isTimeframeMenuOpen) return undefined;
    const handlePointerDown = (e) => {
      if (isToolsMenuOpen && toolsMenuRef.current && !toolsMenuRef.current.contains(e.target)) {
        setIsToolsMenuOpen(false);
      }
      if (isTimeframeMenuOpen && timeframeMenuRef.current && !timeframeMenuRef.current.contains(e.target)) {
        setIsTimeframeMenuOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        setIsToolsMenuOpen(false);
        setIsTimeframeMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('touchstart', handlePointerDown, { passive: true });
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('touchstart', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isToolsMenuOpen, isTimeframeMenuOpen]);

  const symbolRef = useRef(symbol);
  symbolRef.current = symbol;

  const timeframeRef = useRef(timeframe);
  timeframeRef.current = timeframe;

  const isCssRotatedRef = useRef(isCssRotated);
  isCssRotatedRef.current = isCssRotated;

  const selectedOverlayRef = useRef(selectedOverlay);
  selectedOverlayRef.current = selectedOverlay;
  const pendingOverlayIdRef = useRef(null);

  const computeDragHandlePos = useCallback((overlayObj) => {
    const chart = chartRef.current;
    const container = containerRef.current;
    if (!chart || !container || !overlayObj?.id) {
      setDragHandlePos(null);
      return;
    }

    const found = chart.getOverlays({ id: overlayObj.id })?.[0];
    if (!found || !Array.isArray(found.points) || found.points.length === 0) {
      setDragHandlePos(null);
      return;
    }

    const paneId = found.paneId || overlayObj.paneId || 'candle_pane';
    const rawPixels = chart.convertToPixel(found.points, { paneId });
    const pixels = Array.isArray(rawPixels) ? rawPixels : [rawPixels];

    const xs = pixels.map((p) => p?.x).filter((v) => typeof v === 'number' && Number.isFinite(v));
    const ys = pixels.map((p) => p?.y).filter((v) => typeof v === 'number' && Number.isFinite(v));

    if (ys.length === 0) {
      setDragHandlePos(null);
      return;
    }

    const paneSize = chart.getSize(paneId) || { width: container.clientWidth, height: container.clientHeight };
    const maxW = Math.max(80, paneSize.width || container.clientWidth || 320);
    const maxH = Math.max(80, paneSize.height || container.clientHeight || 260);

    const avgX = xs.length > 0 ? xs.reduce((a, b) => a + b, 0) / xs.length : maxW * 0.5;
    const bottomY = Math.max(...ys) + 22;

    const clampedX = Math.min(Math.max(avgX, 24), maxW - 24);
    const clampedY = Math.min(Math.max(bottomY, 24), maxH - 22);
    setDragHandlePos({ x: clampedX, y: clampedY });
  }, []);

  const persistDrawingsForCurrentSymbol = useCallback(() => {
    const chart = chartRef.current;
    if (!chart || isRestoringRef.current) return;
    const overlays =
      (typeof chart.getOverlayList === 'function'
        ? chart.getOverlayList()
        : chart.getOverlays?.()) || [];
    const serialized = overlays
      .filter((ov) => Array.isArray(ov.points) && ov.points.length > 0 && ov.points.every((pt) => pt && pt.value !== undefined))
      .map((ov) => ({
        name: ov.name,
        color: ov.styles?.line?.color || '#3b82f6',
        points: ov.points.map((pt) => ({
          timestamp: pt.timestamp,
          dataIndex: pt.dataIndex,
          value: pt.value,
        })),
      }));
    safeWriteJson(`${DRAWINGS_STORAGE_PREFIX}${symbolRef.current}`, serialized);
  }, []);

  const attachOverlayLifecycle = useCallback(
    (overlayConfig) => {
      const color = overlayConfig.styles?.line?.color || '#3b82f6';
      return {
        ...overlayConfig,
        styles: {
          line: { color, size: 2.5 },
          point: {
            color,
            borderColor: 'rgba(59, 130, 246, 0.35)',
            radius: 8,
            activeRadius: 11,
            activeBorderColor: color,
            activeBorderSize: 5,
          },
        },
        onDrawEnd: ({ overlay }) => {
          if (overlay?.id && pendingOverlayIdRef.current === overlay.id) {
            pendingOverlayIdRef.current = null;
          }
          setActiveTool(null);
          persistDrawingsForCurrentSymbol();
          if (overlay) {
            const nextSel = {
              id: overlay.id,
              color: overlay.styles?.line?.color || color,
              paneId: overlay.paneId || 'candle_pane',
            };
            setSelectedOverlay(nextSel);
            computeDragHandlePos(nextSel);
          }
        },
        onPressedMoving: ({ overlay }) => {
          if (overlay && selectedOverlayRef.current?.id === overlay.id) {
            computeDragHandlePos(selectedOverlayRef.current);
          }
        },
        onPressedMoveEnd: ({ overlay }) => {
          persistDrawingsForCurrentSymbol();
          if (overlay && selectedOverlayRef.current?.id === overlay.id) {
            computeDragHandlePos(selectedOverlayRef.current);
          }
        },
        onRemoved: ({ overlay }) => {
          setSelectedOverlay((prev) => (prev?.id === overlay?.id ? null : prev));
          setDragHandlePos(null);
          persistDrawingsForCurrentSymbol();
        },
        onSelected: ({ overlay }) => {
          if (!overlay) return;
          const nextSel = {
            id: overlay.id,
            color: overlay.styles?.line?.color || '#3b82f6',
            paneId: overlay.paneId || 'candle_pane',
          };
          setSelectedOverlay(nextSel);
          computeDragHandlePos(nextSel);
        },
        onDeselected: ({ overlay }) => {
          setSelectedOverlay((prev) => {
            if (prev?.id === overlay?.id) {
              setDragHandlePos(null);
              return null;
            }
            return prev;
          });
        },
      };
    },
    [persistDrawingsForCurrentSymbol, computeDragHandlePos]
  );

  const restoreDrawingsForSymbol = useCallback(
    (sym) => {
      const chart = chartRef.current;
      if (!chart) return;
      isRestoringRef.current = true;
      try {
        chart.removeOverlay();
        setSelectedOverlay(null);
        setDragHandlePos(null);
        const saved = safeReadJson(`${DRAWINGS_STORAGE_PREFIX}${sym}`, []);
        if (Array.isArray(saved) && saved.length > 0) {
          saved.forEach((item) => {
            if (!item?.name || !Array.isArray(item.points) || item.points.length === 0) return;
            const color = item.color || '#3b82f6';
            chart.createOverlay(
              attachOverlayLifecycle({
                name: item.name,
                points: item.points,
                styles: { line: { color } },
              })
            );
          });
        }
      } finally {
        isRestoringRef.current = false;
      }
    },
    [attachOverlayLifecycle]
  );

  const syncSeparatorHandles = useCallback(() => {
    const chart = chartRef.current;
    if (!chart || typeof chart.getSeparatorPanes !== 'function') {
      setSeparators([]);
      return;
    }
    const sepMap = chart.getSeparatorPanes();
    const list = [];
    sepMap?.forEach((sepPane, id) => {
      const topPane = sepPane.getTopPane?.();
      const bottomPane = sepPane.getBottomPane?.();
      const top = sepPane.getBounding?.()?.top;
      if (topPane && bottomPane && typeof top === 'number' && Number.isFinite(top)) {
        list.push({
          id,
          top,
          topPaneId: topPane.getId(),
          bottomPaneId: bottomPane.getId(),
        });
      }
    });
    setSeparators(list);
  }, []);

  // 1. Initialize klinecharts once and bind ChartStreamManager singleton
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return undefined;

    const chart = init(container, {
      layout: {
        pane: {
          dragEnabled: true,
          minHeight: 44,
        },
      },
      styles: buildSuperchartStyles(showLegend, isLandscape),
    });
    chartRef.current = chart;
    chartStreamManager.attachChart(chart);
    setIsChartReady(Boolean(chart));

    const savedIndicators = safeReadJson(INDICATORS_STORAGE_KEY, ['VOL']);
    if (Array.isArray(savedIndicators)) {
      savedIndicators.forEach((indId) => {
        const meta = INDICATORS.find((i) => i.id === indId);
        if (!meta) return;
        if (meta.isOverlay) {
          chart.createIndicator({ name: meta.id, paneId: 'candle_pane' }, true);
        } else {
          chart.createIndicator(meta.id);
        }
      });
    }
    chart.setPaneOptions({ dragEnabled: true, minHeight: 44 });

    // Apply default zoomed-out barSpace (6) or saved view state immediately on init
    const initialView = readChartViewState(symbolRef.current, timeframeRef.current);
    isRestoringViewRef.current = true;
    try {
      chart.setBarSpace?.(initialView.barSpace ?? DEFAULT_BAR_SPACE);
    } finally {
      isRestoringViewRef.current = false;
    }

    const persistViewStateNow = (symOverride = null, tfOverride = null) => {
      const activeChart = chartRef.current;
      if (!activeChart || isRestoringViewRef.current) return;
      const dataList = activeChart.getDataList?.() || [];
      if (dataList.length === 0) return;

      const targetSym = symOverride || symbolRef.current;
      const targetTf = tfOverride || timeframeRef.current;
      const targetKey = getChartViewKey(targetSym, targetTf);
      if (restoredKeyRef.current !== targetKey) return;

      const rawSpace = activeChart.getBarSpace?.();
      const barSpace = typeof rawSpace === 'number' ? rawSpace : Number(rawSpace?.bar);
      const offsetRightDistance = Number(activeChart.getOffsetRightDistance?.());
      if (!Number.isFinite(barSpace) || barSpace <= 0) return;

      const range = activeChart.getVisibleRange?.();
      let rightVisibleTimestamp = null;
      if (range && Number.isFinite(range.to)) {
        const rightIdx = Math.min(dataList.length - 1, Math.max(0, Math.round(range.to) - 1));
        const ts = Number(dataList[rightIdx]?.timestamp);
        if (Number.isFinite(ts) && ts > 0) {
          rightVisibleTimestamp = ts;
        }
      }

      const existing = safeReadJson(CHART_VIEW_STATE_KEY, {});
      const bySymbol = existing && typeof existing.bySymbol === 'object' ? { ...existing.bySymbol } : {};
      const byView = existing && typeof existing.byView === 'object' ? { ...existing.byView } : {};
      const snapshot = {
        barSpace: Number(barSpace.toFixed(3)),
        offsetRightDistance: Number.isFinite(offsetRightDistance) ? Number(offsetRightDistance.toFixed(2)) : 0,
        rightVisibleTimestamp,
      };
      bySymbol[targetSym] = snapshot;
      byView[targetKey] = snapshot;
      safeWriteJson(CHART_VIEW_STATE_KEY, {
        ...snapshot,
        symbol: targetSym,
        timeframe: targetTf,
        bySymbol,
        byView,
      });
    };
    persistViewStateRef.current = persistViewStateNow;

    const schedulePersistViewState = () => {
      if (isRestoringViewRef.current) return;
      if (viewSaveTimerRef.current) window.clearTimeout(viewSaveTimerRef.current);
      viewSaveTimerRef.current = window.setTimeout(persistViewStateNow, 250);
    };

    const syncSelectedHandle = () => {
      if (selectedOverlayRef.current) {
        computeDragHandlePos(selectedOverlayRef.current);
      }
      schedulePersistViewState();
    };

    const handlePaneLayoutSync = () => {
      syncSelectedHandle();
      syncSeparatorHandles();
    };

    chart.subscribeAction('onScroll', syncSelectedHandle);
    chart.subscribeAction('onZoom', syncSelectedHandle);
    chart.subscribeAction('onPaneDrag', handlePaneLayoutSync);

    const handleResize = () => {
      window.requestAnimationFrame(() => {
        chartRef.current?.resize();
        handlePaneLayoutSync();
      });
    };

    let observer = null;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(handleResize);
      observer.observe(container);
    }
    window.addEventListener('resize', handleResize);
    window.addEventListener('orientationchange', handleResize);
    const sepInitRaf = window.requestAnimationFrame(syncSeparatorHandles);

    return () => {
      if (viewSaveTimerRef.current) {
        window.clearTimeout(viewSaveTimerRef.current);
        viewSaveTimerRef.current = null;
      }
      persistViewStateNow();
      persistViewStateRef.current = null;
      persistDrawingsForCurrentSymbol();
      setIsChartReady(false);
      window.cancelAnimationFrame(sepInitRaf);
      dragCleanupRef.current?.();
      sepDragCleanupRef.current?.();
      window.removeEventListener('resize', handleResize);
      window.removeEventListener('orientationchange', handleResize);
      observer?.disconnect();
      chart.unsubscribeAction('onScroll', syncSelectedHandle);
      chart.unsubscribeAction('onZoom', syncSelectedHandle);
      chart.unsubscribeAction('onPaneDrag', handlePaneLayoutSync);
      chartStreamManager.detachChart();
      dispose(container);
      chartRef.current = null;
    };
  }, [computeDragHandlePos, persistDrawingsForCurrentSymbol, syncSeparatorHandles]);

  // 2. Sync dynamic Y-axis thickness, OHLCV legend visibility & desktop split resizing without reloading data
  useEffect(() => {
    safeWriteJson(LEGEND_STORAGE_KEY, showLegend);
    const chart = chartRef.current;
    if (!chart) return undefined;
    chart.setStyles(buildSuperchartStyles(showLegend, isLandscape || isDesktopLandscape));
    const timer = window.setTimeout(() => {
      chartRef.current?.resize();
      syncSeparatorHandles();
      if (selectedOverlayRef.current) {
        computeDragHandlePos(selectedOverlayRef.current);
      }
    }, 60);
    return () => window.clearTimeout(timer);
  }, [showLegend, isLandscape, isCssRotated, isDesktopLandscape, isBacktestOpen, computeDragHandlePos, syncSeparatorHandles]);

  // 3. Landscape Touch/Click/Mouse Coordinate Transformer
  // Maps physical portrait screen coordinates against chartRootEl.getBoundingClientRect()
  // so pan, pinch zoom, and overlay tap selection align 1:1 even with multiple panes.
  useEffect(() => {
    if (!isCssRotated) return undefined;

    let activeTouchTarget = null;

    const getChartRootBox = (container) => {
      const rootEl = container.firstElementChild || container;
      return rootEl.getBoundingClientRect();
    };

    const isUiControl = (target) => Boolean(target?.closest?.('[data-superchart-ui="true"]'));

    const handleTouch = (e) => {
      if (e.__landscapeMapped) return;
      const container = containerRef.current;
      if (!container) return;

      if (e.type === 'touchstart') {
        if (isUiControl(e.target) || !container.contains(e.target)) return;
        activeTouchTarget = e.target;
      }

      const targetEl = activeTouchTarget && container.contains(activeTouchTarget) ? activeTouchTarget : null;
      if (!targetEl) return;

      if ((e.type === 'touchend' || e.type === 'touchcancel') && e.touches.length === 0) {
        activeTouchTarget = null;
      }

      if (typeof Touch === 'undefined' || typeof TouchEvent === 'undefined') return;

      try {
        const rootBox = getChartRootBox(container);
        const mapList = (list) => Array.from(list || []).map((t) => mapRotatedTouch(t, rootBox, targetEl));

        e.stopImmediatePropagation();
        if (e.cancelable && e.type !== 'touchstart') {
          e.preventDefault();
        }

        const mappedEvent = new TouchEvent(e.type, {
          bubbles: true,
          cancelable: e.cancelable,
          composed: true,
          touches: mapList(e.touches),
          targetTouches: mapList(e.targetTouches),
          changedTouches: mapList(e.changedTouches),
        });
        mappedEvent.__landscapeMapped = true;
        targetEl.dispatchEvent(mappedEvent);
      } catch (err) {
        // Ignore if WebView blocks synthetic TouchEvent construction
      }
    };

    const handleMouse = (e) => {
      if (e.__landscapeMapped) return;
      if (isUiControl(e.target)) return;
      const container = containerRef.current;
      if (!container || !container.contains(e.target)) return;

      const rootBox = getChartRootBox(container);
      const clientX = rootBox.left + (e.clientY - rootBox.top);
      const clientY = rootBox.top + (rootBox.right - e.clientX);

      e.stopImmediatePropagation();
      const mappedMouse = new MouseEvent(e.type, {
        bubbles: true,
        cancelable: e.cancelable,
        view: window,
        detail: e.detail,
        button: e.button,
        buttons: e.buttons,
        clientX,
        clientY,
      });
      mappedMouse.__landscapeMapped = true;
      e.target.dispatchEvent(mappedMouse);
    };

    const touchOpts = { capture: true, passive: false };
    document.addEventListener('touchstart', handleTouch, touchOpts);
    document.addEventListener('touchmove', handleTouch, touchOpts);
    document.addEventListener('touchend', handleTouch, touchOpts);
    document.addEventListener('touchcancel', handleTouch, touchOpts);
    document.addEventListener('mousedown', handleMouse, true);
    document.addEventListener('mousemove', handleMouse, true);
    document.addEventListener('mouseup', handleMouse, true);
    document.addEventListener('click', handleMouse, true);
    document.addEventListener('dblclick', handleMouse, true);

    return () => {
      document.removeEventListener('touchstart', handleTouch, touchOpts);
      document.removeEventListener('touchmove', handleTouch, touchOpts);
      document.removeEventListener('touchend', handleTouch, touchOpts);
      document.removeEventListener('touchcancel', handleTouch, touchOpts);
      document.removeEventListener('mousedown', handleMouse, true);
      document.removeEventListener('mousemove', handleMouse, true);
      document.removeEventListener('mouseup', handleMouse, true);
      document.removeEventListener('click', handleMouse, true);
      document.removeEventListener('dblclick', handleMouse, true);
    };
  }, [isCssRotated]);

  // 4. Phase 1 Historical & Infinite Scroll DataLoader
  useEffect(() => {
    const chart = chartRef.current;
    if (!isChartReady || !chart) return undefined;

    let isEffectActive = true;
    let retryTimer = null;
    let attempt = 0;
    const activeControllers = new Set();
    chartStreamManager.setHasInitialData(false);

    const tfMeta = TIMEFRAMES.find((t) => t.id === timeframe) || TIMEFRAMES[2];

    chart.setDataLoader({
      getBars: async ({ type, timestamp, callback }) => {
        if (!isEffectActive) {
          callback([], false);
          return;
        }

        const controller = new AbortController();
        activeControllers.add(controller);

        if (type === 'init') {
          setIsLoading(true);
        } else if (type === 'forward') {
          setIsLoadingMore(true);
        }

        try {
          const beforeTs = type === 'forward' && timestamp ? timestamp : null;
          const payload = await api.getMarketKlines(symbol, timeframe, 200, beforeTs, controller.signal);
          if (!isEffectActive || controller.signal.aborted) return;

          const bars = Array.isArray(payload?.bars)
            ? payload.bars.map(normalizeCandlePayload).filter(Boolean)
            : [];
          if (type === 'init' && bars.length === 0) {
            const emptyErr = new Error('داده‌ای از صرافی دریافت نشد.');
            emptyErr.status = 503;
            throw emptyErr;
          }

          setErrorBanner(null);
          if (type === 'init') {
            setIsLoading(false);
            const precision = inferPrecision(bars);
            const currentSym = chart.getSymbol();
            if (currentSym && currentSym.pricePrecision !== precision) {
              currentSym.pricePrecision = precision;
            }
          } else if (type === 'forward') {
            setIsLoadingMore(false);
          }

          const hasMore = Boolean(payload?.hasMore && bars.length > 0);
          callback(bars, { forward: hasMore, backward: false });

          if (type === 'init') {
            chartStreamManager.setHasInitialData(true);
            restoreDrawingsForSymbol(symbol);
            syncSeparatorHandles();

            const targetViewKey = getChartViewKey(symbol, timeframe);
            if (restoredKeyRef.current !== targetViewKey) {
              const savedView = readChartViewState(symbol, timeframe);
              isRestoringViewRef.current = true;
              window.requestAnimationFrame(() => {
                try {
                  const activeChart = chartRef.current;
                  if (!activeChart || !isEffectActive) return;
                  activeChart.setBarSpace?.(savedView.barSpace ?? DEFAULT_BAR_SPACE);

                  const currentList = activeChart.getDataList?.() || [];
                  const lastTs = Number(currentList[currentList.length - 1]?.timestamp);
                  const hasSavedRightDist =
                    savedView.offsetRightDistance !== null && savedView.offsetRightDistance > 0;

                  if (
                    savedView.rightVisibleTimestamp &&
                    Number.isFinite(lastTs) &&
                    savedView.rightVisibleTimestamp < lastTs &&
                    typeof activeChart.scrollToTimestamp === 'function'
                  ) {
                    activeChart.scrollToTimestamp(savedView.rightVisibleTimestamp, 0);
                  } else if (hasSavedRightDist) {
                    activeChart.setOffsetRightDistance?.(savedView.offsetRightDistance);
                  } else if (savedView.offsetRightDistance === 0) {
                    activeChart.setOffsetRightDistance?.(0);
                  }
                } finally {
                  restoredKeyRef.current = targetViewKey;
                  isRestoringViewRef.current = false;
                }
              });
            }
          }
        } catch (err) {
          if (!isEffectActive || controller.signal.aborted || err?.name === 'AbortError') return;

          if (type === 'forward') {
            setIsLoadingMore(false);
            callback([], { forward: true, backward: false });
            return;
          }

          setIsLoading(false);
          callback([], false);

          if (err?.status === 401 || err?.isSessionExpired || api.isSessionExpired()) {
            setErrorBanner({
              message: t('errors.sessionExpired'),
              faMessage: t('errors.sessionExpired'),
              attempt: 0,
            });
            return;
          }

          if (err?.status === 403) {
            setErrorBanner({
              message: err.message || 'خطا در دسترسی به اطلاعات نمودار.',
              attempt: 0,
            });
            return;
          }

          attempt += 1;
          const delayMs = Math.min(1500 * Math.pow(2, attempt - 1), 30000);
          setErrorBanner({
            message: 'Failed to fetch market data. Retrying...',
            faMessage: `خطا در دریافت اطلاعات بازار. تلاش مجدد تا ${Math.round(delayMs / 1000)} ثانیه دیگر...`,
            isVipError: false,
            attempt,
          });
          retryTimer = window.setTimeout(() => {
            if (isEffectActive) setRetryNonce((n) => n + 1);
          }, delayMs);
        } finally {
          activeControllers.delete(controller);
        }
      },
    });

    const initialPairMeta = pairs.find((p) => p.symbol === symbol);
    const initialNum = parseFloat(initialPairMeta?.defaultPrice || '100');
    const initialPrecision = Number.isFinite(initialNum)
      ? inferPrecision([{ close: initialNum }])
      : 2;

    chart.setSymbol({ ticker: symbol, pricePrecision: initialPrecision, volumePrecision: 2 });
    chart.setPeriod(tfMeta.period);

    return () => {
      persistViewStateRef.current?.(symbol, timeframe);
      restoredKeyRef.current = null;
      isEffectActive = false;
      chartStreamManager.setHasInitialData(false);
      if (retryTimer) window.clearTimeout(retryTimer);
      activeControllers.forEach((ctrl) => ctrl.abort());
      activeControllers.clear();
    };
  }, [isChartReady, symbol, timeframe, retryNonce, restoreDrawingsForSymbol, syncSeparatorHandles]);

  // 5. Phase 1: Bind ChartStreamManager singleton strictly outside React tick state
  useEffect(() => {
    if (!isChartReady || !chartRef.current) return undefined;
    chartStreamManager.setOnAccessDenied(() => {
      onForceVipLock?.();
    });
    chartStreamManager.connect(symbol, timeframe);
    return () => {
      chartStreamManager.setOnAccessDenied(null);
      chartStreamManager.disconnect();
    };
  }, [isChartReady, symbol, timeframe, onForceVipLock]);

  // Memory-safe Floating Drag Handle pointer/touch handler
  const startHandleDrag = (startEvent) => {
    startEvent.stopPropagation();
    const chart = chartRef.current;
    const container = containerRef.current;
    const sel = selectedOverlayRef.current;
    if (!chart || !container || !sel?.id) return;

    const overlayObj = chart.getOverlays({ id: sel.id })?.[0];
    if (!overlayObj || !Array.isArray(overlayObj.points) || overlayObj.points.length === 0) return;

    const paneId = overlayObj.paneId || sel.paneId || 'candle_pane';
    const rawPixels = chart.convertToPixel(overlayObj.points, { paneId });
    const startPixels = (Array.isArray(rawPixels) ? rawPixels : [rawPixels]).map((pt) => ({
      x: Number(pt?.x ?? 0),
      y: Number(pt?.y ?? 0),
    }));

    const chartRootEl = container.firstElementChild || container;
    const getCanvasXY = (ev) => {
      const pt = ev.touches?.[0] || ev.changedTouches?.[0] || ev;
      const box = chartRootEl.getBoundingClientRect();
      if (isCssRotatedRef.current) {
        return {
          x: box.left + (pt.clientY - box.top) - box.left,
          y: box.top + (box.right - pt.clientX) - box.top,
        };
      }
      return {
        x: pt.clientX - box.left,
        y: pt.clientY - box.top,
      };
    };

    const origin = getCanvasXY(startEvent);
    setIsDraggingHandle(true);

    const onMove = (moveEv) => {
      if (moveEv.cancelable) moveEv.preventDefault();
      const curr = getCanvasXY(moveEv);
      const dx = curr.x - origin.x;
      const dy = curr.y - origin.y;

      const shiftedPixels = startPixels.map((p) => ({ x: p.x + dx, y: p.y + dy }));
      const converted = chart.convertFromPixel(shiftedPixels, { paneId });
      const nextPoints = Array.isArray(converted) ? converted : [converted];

      chart.overrideOverlay({
        id: sel.id,
        points: nextPoints,
      });
      computeDragHandlePos(sel);
    };

    const cleanup = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onEnd);
      window.removeEventListener('touchmove', onMove);
      window.removeEventListener('touchend', onEnd);
      window.removeEventListener('touchcancel', onEnd);
      dragCleanupRef.current = null;
      setIsDraggingHandle(false);
    };

    const onEnd = () => {
      cleanup();
      persistDrawingsForCurrentSymbol();
    };

    dragCleanupRef.current?.();
    dragCleanupRef.current = cleanup;
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onEnd);
    window.addEventListener('touchmove', onMove, { passive: false });
    window.addEventListener('touchend', onEnd);
    window.addEventListener('touchcancel', onEnd);
  };

  const handleToggleLandscape = async () => {
    if (isLandscape) {
      try {
        window.screen?.orientation?.unlock?.();
      } catch (e) {
        // Ignore unsupported Orientation API
      }
      setIsLandscape(false);
      setIsCssRotated(false);
      return;
    }

    const isFinePointer = window.matchMedia?.('(pointer: fine)')?.matches ?? false;
    if (isDesktopLandscape || isFinePointer || window.innerWidth > window.innerHeight) {
      // Desktop / already-landscape screens expand to full viewport without CSS 90deg rotation
      setIsLandscape(true);
      setIsCssRotated(false);
      return;
    }

    let nativeLocked = false;
    try {
      if (window.screen?.orientation?.lock) {
        await window.screen.orientation.lock('landscape');
        nativeLocked = window.innerWidth > window.innerHeight;
      }
    } catch (e) {
      nativeLocked = false;
    }

    setIsLandscape(true);
    setIsCssRotated(!nativeLocked);
  };

  const handleActivateDrawingTool = (toolId) => {
    const chart = chartRef.current;
    if (!chart) return;
    if (pendingOverlayIdRef.current) {
      chart.removeOverlay({ id: pendingOverlayIdRef.current });
      pendingOverlayIdRef.current = null;
    }
    if (activeTool === toolId) {
      setActiveTool(null);
      return;
    }
    setActiveTool(toolId);
    const createdId = chart.createOverlay(attachOverlayLifecycle({ name: toolId }));
    if (typeof createdId === 'string') {
      pendingOverlayIdRef.current = createdId;
    }
  };

  const handleClearDrawings = () => {
    pendingOverlayIdRef.current = null;
    chartRef.current?.removeOverlay();
    setSelectedOverlay(null);
    setDragHandlePos(null);
    safeWriteJson(`${DRAWINGS_STORAGE_PREFIX}${symbol}`, []);
    setActiveTool(null);
  };

  const handleChangeSelectedColor = (color) => {
    const chart = chartRef.current;
    if (!chart || !selectedOverlay) return;
    chart.overrideOverlay({
      id: selectedOverlay.id,
      styles: {
        line: { color, size: 2.5 },
        point: {
          color,
          borderColor: color,
          activeBorderColor: color,
          radius: 8,
          activeRadius: 11,
          activeBorderSize: 5,
        },
      },
    });
    setSelectedOverlay((prev) => (prev ? { ...prev, color } : null));
    persistDrawingsForCurrentSymbol();
  };

  const handleDeleteSelectedOverlay = () => {
    const chart = chartRef.current;
    if (!chart || !selectedOverlay) return;
    chart.removeOverlay({ id: selectedOverlay.id });
    setSelectedOverlay(null);
    setDragHandlePos(null);
    persistDrawingsForCurrentSymbol();
  };

  const handleToggleIndicator = (indMeta) => {
    const chart = chartRef.current;
    if (!chart) return;
    const isActive = activeIndicators.includes(indMeta.id);
    let next;
    if (isActive) {
      chart.removeIndicator({ name: indMeta.id });
      next = activeIndicators.filter((id) => id !== indMeta.id);
    } else {
      if (indMeta.isOverlay) {
        chart.createIndicator({ name: indMeta.id, paneId: 'candle_pane' }, true);
      } else {
        chart.createIndicator(indMeta.id);
        chart.setPaneOptions({ dragEnabled: true, minHeight: 44 });
      }
      next = [...activeIndicators, indMeta.id];
    }
    setActiveIndicators(next);
    safeWriteJson(INDICATORS_STORAGE_KEY, next);
    window.requestAnimationFrame(syncSeparatorHandles);
  };

  useEffect(() => {
    setAiFreeUsesToday(initialAiFreeUsesToday);
  }, [initialAiFreeUsesToday]);

  useEffect(() => {
    setAiDailyFreeLimit(initialAiDailyFreeLimit);
  }, [initialAiDailyFreeLimit]);

  useEffect(() => {
    setAiTokens(initialAiTokens);
  }, [initialAiTokens]);

  useEffect(() => {
    let active = true;
    api.getAiBalance()
      .then((res) => {
        if (!active || !res) return;
        const used = Number(res.aiFreeUsesToday ?? 0);
        const dailyLimit = Number(res.aiDailyFreeLimit ?? initialAiDailyFreeLimit);
        const tokens = Number(res.aiTokens ?? 0);
        setAiFreeUsesToday(used);
        setAiDailyFreeLimit(dailyLimit);
        setAiTokens(tokens);
        onAiBalanceChange?.(used, tokens, dailyLimit);
      })
      .catch(() => {
        // Ignore transient balance fetch errors; bootstrap fallback stays in place
      });
    api.getMarketSymbols()
      .then((list) => {
        if (active && Array.isArray(list) && list.length > 0) {
          setDirectorySymbols(list);
        }
      })
      .catch(() => {
        // Ignore transient directory errors; prop fallback stays in place
      });
    return () => {
      active = false;
      if (aiToastTimerRef.current) window.clearTimeout(aiToastTimerRef.current);
    };
  }, []);

  const showAiToast = useCallback((message, tone = 'warning') => {
    const payload = typeof message === 'string' ? { text: message, tone } : message;
    setAiToast(payload);
    if (aiToastTimerRef.current) window.clearTimeout(aiToastTimerRef.current);
    aiToastTimerRef.current = window.setTimeout(() => {
      setAiToast(null);
    }, 4500);
  }, []);

  const handleQuickAddToPortfolio = () => {
    if (typeof onAddToPortfolio !== 'function') return;
    const result = onAddToPortfolio(activePairObj || symbol);
    if (result?.added) {
      showAiToast(result.message || t('portfolioBuilder.addedFromChartSuccess', { symbol }), 'success');
    } else {
      showAiToast(result?.message || t('portfolioBuilder.duplicateNotice'), 'warning');
    }
  };

  const freeRemainingToday = Math.max(0, aiDailyFreeLimit - aiFreeUsesToday);
  const totalAvailableTokens = freeRemainingToday + Math.max(0, aiTokens);
  const aiBalanceText = `${t('superchart.freeBalance', { count: freeRemainingToday })} | ${t('superchart.tokenBalance', { count: aiTokens })}`;
  const needsBuyTokens = totalAvailableTokens <= 0;

  const handleBuyTokens = () => {
    if (onOpenTokenCheckout) {
      onOpenTokenCheckout();
    } else {
      onOpenVipModal?.();
    }
  };

  const handleOpenRecentAi = async () => {
    setIsRecentAiOpen(true);
    setLoadingRecentAi(true);
    try {
      const res = await api.getAiHistory(3, 0, symbol);
      setRecentAiItems(Array.isArray(res?.items) ? res.items : []);
    } catch (err) {
      setRecentAiItems([]);
      showAiToast(err?.message || t('superchart.historyError'));
    } finally {
      setLoadingRecentAi(false);
    }
  };

  const handleRunBacktest = async (e) => {
    e?.preventDefault?.();
    const cap = parseFloat(btCapital);
    if (!Number.isFinite(cap) || cap <= 0) {
      setBtLocalError(t('superchart.backtest.invalidCapital'));
      return;
    }
    const totalAvailableBacktests =
      (typeof dailyFreeBacktests === 'number' ? dailyFreeBacktests : 0) +
      (typeof premiumBacktestTokens === 'number' ? premiumBacktestTokens : 0);
    if (typeof dailyFreeBacktests === 'number' && totalAvailableBacktests <= 0) {
      setBtLocalError(t('superchart.backtest.quotaExhausted'));
      return;
    }
    setBtLocalError(null);
    clearBacktestStoreError();
    await runGlobalBacktest({
      symbol,
      timeframe,
      initialCapital: cap,
      leverage: Math.min(50, Math.max(1, Number(btLeverage) || 1)),
      strategy: preservedStrategy?.strategySummary ? `NLP: ${btStrategy}` : btStrategy,
    });
  };

  const handleBuildCustomStrategy = async () => {
    const cleanPrompt = strategyPrompt.trim();
    if (cleanPrompt.length < 3) {
      setStrategyBuildError(t('superchart.backtest.emptyPromptError'));
      return;
    }
    setStrategyBuildError(null);
    setSupportSent(false);
    setIsBuildingStrategy(true);
    try {
      const res = await api.buildStrategy({ userPrompt: cleanPrompt });
      if (typeof res?.aiFreeUsesToday === 'number' || typeof res?.aiTokens === 'number') {
        const nextUsed = Number(res.aiFreeUsesToday ?? aiFreeUsesToday);
        const nextLimit = Number(res.aiDailyFreeLimit ?? aiDailyFreeLimit);
        const nextTokens = Number(res.aiTokens ?? aiTokens);
        setAiFreeUsesToday(nextUsed);
        setAiDailyFreeLimit(nextLimit);
        setAiTokens(nextTokens);
        onAiBalanceChange?.(nextUsed, nextTokens, nextLimit);
      }
      if (res?.isSafe) {
        lastValidStrategyRef.current = res;
        setCustomStrategy(res);
        resetStrategyFailCount();
      }
    } catch (err) {
      // Draft preservation: NEVER clear lastValidStrategyRef / customStrategy on failure
      setStrategyBuildError(err?.message || t('superchart.analyzeError'));
      if (err?.code !== 'ACCOUNT_RESTRICTED') {
        incrementStrategyFailCount();
      }
    } finally {
      setIsBuildingStrategy(false);
    }
  };

  const handleSendStrategySupport = async () => {
    const cleanPrompt = strategyPrompt.trim();
    if (!cleanPrompt || isSendingSupport) return;
    setIsSendingSupport(true);
    try {
      await api.sendStrategySupport({
        userPrompt: cleanPrompt,
        symbol,
        timeframe,
        failCount: Math.max(3, strategyFailCount),
      });
      setSupportSent(true);
    } catch (err) {
      setStrategyBuildError(err?.message || t('superchart.analyzeError'));
    } finally {
      setIsSendingSupport(false);
    }
  };

  const handleAnalyzeWithAi = async () => {
    const chart = chartRef.current;
    if (!chart || isAnalyzingAi) return;

    const rawOverlays = chart.getOverlays?.() || [];
    const shapes = rawOverlays
      .filter((ov) => Array.isArray(ov.points) && ov.points.length > 0)
      .map((ov) => ({
        id: ov.id ? String(ov.id) : undefined,
        name: ov.name || 'trendline',
        color: ov.styles?.line?.color || '#3b82f6',
        points: ov.points.map((pt) => ({
          timestamp: pt.timestamp ?? null,
          dataIndex: pt.dataIndex ?? null,
          value: pt.value ?? null,
        })),
      }));

    if (needsBuyTokens && shapes.length > 0) {
      handleBuyTokens();
      return;
    }

    const rawCandles = (chart.getDataList?.() || []).slice(-50);
    if (rawCandles.length === 0) {
      showAiToast(t('superchart.candlesLoading'));
      return;
    }

    const candles = rawCandles.map((c) => ({
      timestamp: Number(c.timestamp),
      open: Number(c.open),
      high: Number(c.high),
      low: Number(c.low),
      close: Number(c.close),
      volume: Number(c.volume ?? 0),
    }));

    const indicators = (chart.getIndicators?.() || []).map((ind) => ({
      name: String(ind.name || ''),
      paneId: ind.paneId ? String(ind.paneId) : undefined,
      calcParams: Array.isArray(ind.calcParams) ? ind.calcParams : undefined,
    })).filter((ind) => ind.name);

    setAiToast(null);
    setIsAnalyzingAi(true);
    try {
      const res = await api.analyzeChart({
        symbol,
        timeframe,
        candles,
        shapes,
        indicators,
      });
      const nextUsed = Number(res.aiFreeUsesToday ?? aiFreeUsesToday);
      const nextLimit = Number(res.aiDailyFreeLimit ?? aiDailyFreeLimit);
      const nextTokens = Number(res.aiTokens ?? aiTokens);
      setAiFreeUsesToday(nextUsed);
      setAiDailyFreeLimit(nextLimit);
      setAiTokens(nextTokens);
      onAiBalanceChange?.(nextUsed, nextTokens, nextLimit);
      setAiResult({
        ...res,
        symbol,
        timeframe,
        shapesCount: shapes.length,
      });
    } catch (err) {
      if (err?.status === 402 || err?.status === 403) {
        setAiFreeUsesToday(aiDailyFreeLimit);
        setAiTokens(0);
        onAiBalanceChange?.(aiDailyFreeLimit, 0, aiDailyFreeLimit);
        showAiToast(err?.message || t('superchart.quotaExceeded'));
        handleBuyTokens();
      } else {
        showAiToast(err?.message || t('superchart.analyzeError'));
      }
    } finally {
      setIsAnalyzingAi(false);
    }
  };

  // Phase 2: 24px Touch-Friendly Sub-Pane Separator Drag Handler (Portrait & Landscape safe)
  const startSeparatorDrag = (startEvent, sep) => {
    startEvent.stopPropagation();
    if (startEvent.cancelable) startEvent.preventDefault();
    const chart = chartRef.current;
    const container = containerRef.current;
    if (!chart || !container) return;

    const topSize = chart.getSize(sep.topPaneId);
    const bottomSize = chart.getSize(sep.bottomPaneId);
    if (!topSize || !bottomSize) return;

    const startTopH = Number(topSize.height);
    const startBottomH = Number(bottomSize.height);
    const minH = 44;
    const chartRootEl = container.firstElementChild || container;

    const getCanvasY = (ev) => {
      const pt = ev.touches?.[0] || ev.changedTouches?.[0] || ev;
      const box = chartRootEl.getBoundingClientRect();
      if (isCssRotatedRef.current) {
        return box.right - pt.clientX;
      }
      return pt.clientY - box.top;
    };

    const startY = getCanvasY(startEvent);
    setDraggingSepId(sep.id);

    const onMove = (moveEv) => {
      if (moveEv.cancelable) moveEv.preventDefault();
      const rawDy = getCanvasY(moveEv) - startY;
      const maxUp = -(startTopH - minH);
      const maxDown = startBottomH - minH;
      const dy = Math.min(Math.max(rawDy, maxUp), maxDown);

      chart.setPaneOptions({ id: sep.topPaneId, height: Math.round(startTopH + dy), dragEnabled: true });
      chart.setPaneOptions({ id: sep.bottomPaneId, height: Math.round(startBottomH - dy), dragEnabled: true });
      syncSeparatorHandles();
      if (selectedOverlayRef.current) {
        computeDragHandlePos(selectedOverlayRef.current);
      }
    };

    const cleanup = () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onEnd);
      window.removeEventListener('touchmove', onMove);
      window.removeEventListener('touchend', onEnd);
      window.removeEventListener('touchcancel', onEnd);
      sepDragCleanupRef.current = null;
      setDraggingSepId(null);
    };

    const onEnd = () => {
      cleanup();
      syncSeparatorHandles();
    };

    sepDragCleanupRef.current?.();
    sepDragCleanupRef.current = cleanup;
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onEnd);
    window.addEventListener('touchmove', onMove, { passive: false });
    window.addEventListener('touchend', onEnd);
    window.addEventListener('touchcancel', onEnd);
  };

  const pairOptions = useMemo(() => {
    const baseList =
      directorySymbols.length > 0
        ? directorySymbols
        : pairs.length > 0
        ? pairs
        : [
            { symbol: 'BTCUSDT', name: 'Bitcoin', category: 'Crypto', subcategory: 'Majors', label: 'BTC / USDT', base: 'BTC', icon: '₿', color: 'text-yellow-500 bg-yellow-500/10', defaultPrice: '64250.00' },
            { symbol: 'ETHUSDT', name: 'Ethereum', category: 'Crypto', subcategory: 'Majors', label: 'ETH / USDT', base: 'ETH', icon: 'Ξ', color: 'text-indigo-400 bg-indigo-500/10', defaultPrice: '3420.00' },
          ];

    if (directorySymbols.length === 0 || pairs.length === 0) return baseList;
    const seen = new Set(baseList.map((item) => item.symbol));
    const extras = pairs
      .filter((p) => p?.symbol && !seen.has(p.symbol))
      .map((p) => ({
        ...p,
        name: p.name || p.base || p.symbol,
        category: p.category || 'Crypto',
        subcategory: p.subcategory || 'Altcoins',
      }));
    return extras.length > 0 ? [...baseList, ...extras] : baseList;
  }, [directorySymbols, pairs]);

  const activePairObj = useMemo(
    () => pairOptions.find((p) => p.symbol === symbol) || pairOptions[0],
    [pairOptions, symbol]
  );

  const activeTfObj = useMemo(
    () => TIMEFRAMES.find((tf) => tf.id === timeframe) || TIMEFRAMES[3],
    [timeframe]
  );

  const renderBacktestPanelBody = () => {
    const isPositive = Number(btResult?.netProfit ?? 0) >= 0;
    const btError = btLocalError || btStoreError;
    const remainingDaily = typeof dailyFreeBacktests === 'number' ? dailyFreeBacktests : 3;
    const remainingPremium = typeof premiumBacktestTokens === 'number' ? premiumBacktestTokens : 0;
    const remainingTotal = remainingDaily + remainingPremium;
    return (
      <div dir="rtl" className="flex flex-col h-full min-h-0">
        <div className="shrink-0 px-4 py-3 border-b border-gray-800/90 flex items-center justify-between gap-2 bg-gray-950/90">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center justify-center w-5 h-5 rounded-md bg-amber-500/20 border border-amber-400/40 text-amber-300 text-[10px] font-black">
                {t('superchart.backtest.badge')}
              </span>
              <h3 className="text-xs sm:text-sm font-extrabold text-amber-300 truncate">
                {t('superchart.backtest.title')}
              </h3>
            </div>
            <p className="text-[10px] text-gray-400 mt-0.5 flex items-center gap-1.5">
              <span>{t('superchart.backtest.subtitle')}</span>
              <bdi dir="ltr" className="font-mono text-amber-400/90 font-bold">
                {symbol} · {timeframe}
              </bdi>
            </p>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              <div className="inline-flex items-center px-2 py-0.5 rounded-md bg-gray-900 border border-gray-800 text-[10px] font-bold text-emerald-300">
                {t('superchart.backtest.dailyQuota', {
                  total: remainingTotal,
                  daily: remainingDaily,
                  premium: remainingPremium,
                })}
              </div>
              {onOpenVipModal && (
                <button
                  type="button"
                  onClick={() => onOpenVipModal('backtest')}
                  className="px-2 py-0.5 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-[10px] font-bold text-cyan-300 transition-colors"
                >
                  {t('superchart.backtest.buyBacktestTokensBtn')}
                </button>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={() => setIsBacktestOpen(false)}
            aria-label="بستن پنل بک‌تست"
            className="w-7 h-7 rounded-lg bg-gray-900 hover:bg-gray-800 border border-gray-700/80 text-gray-400 hover:text-white flex items-center justify-center shrink-0"
          >
            <X size={14} />
          </button>
        </div>

        <form onSubmit={handleRunBacktest} className="flex-1 min-h-0 overflow-y-auto p-4 space-y-3.5">
          {/* Initial Capital */}
          <div>
            <label className="block text-[11px] font-bold text-gray-300 mb-1.5">
              {t('superchart.backtest.initialCapital')}
            </label>
            <input
              type="number"
              min="1"
              step="any"
              dir="ltr"
              value={btCapital}
              onChange={(e) => setBtCapital(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-gray-900 border border-gray-700/80 focus:border-amber-500/70 outline-none text-xs font-mono font-bold text-white"
              placeholder="1000"
            />
            <div dir="ltr" className="flex items-center gap-1.5 mt-1.5">
              {[500, 1000, 5000, 10000].map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setBtCapital(String(preset))}
                  className={`flex-1 py-1 rounded-lg text-[10px] font-mono font-bold border transition-colors ${
                    Number(btCapital) === preset
                      ? 'bg-amber-500/20 border-amber-400/60 text-amber-300'
                      : 'bg-gray-900 border-gray-800 text-gray-400 hover:text-gray-200'
                  }`}
                >
                  ${preset.toLocaleString()}
                </button>
              ))}
            </div>
          </div>

          {/* Leverage Slider 1x - 50x */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-[11px] font-bold text-gray-300">
                {t('superchart.backtest.leverage')}
              </label>
              <bdi dir="ltr" className="px-2 py-0.5 rounded-md bg-amber-500/15 border border-amber-400/35 text-xs font-mono font-extrabold text-amber-300">
                {btLeverage}x
              </bdi>
            </div>
            <input
              type="range"
              min={1}
              max={50}
              step={1}
              dir="ltr"
              value={btLeverage}
              onChange={(e) => setBtLeverage(Number(e.target.value))}
              className="w-full accent-amber-400 cursor-pointer"
            />
            <div dir="ltr" className="flex items-center gap-1.5 mt-1">
              {[1, 5, 10, 20, 50].map((lev) => (
                <button
                  key={lev}
                  type="button"
                  onClick={() => setBtLeverage(lev)}
                  className={`flex-1 py-1 rounded-lg text-[10px] font-mono font-bold border transition-colors ${
                    btLeverage === lev
                      ? 'bg-amber-500/20 border-amber-400/60 text-amber-300'
                      : 'bg-gray-900 border-gray-800 text-gray-400 hover:text-gray-200'
                  }`}
                >
                  {lev}x
                </button>
              ))}
            </div>
          </div>

          {/* Strategy Selector */}
          <div>
            <label className="block text-[11px] font-bold text-gray-300 mb-1.5">
              {t('superchart.backtest.strategy')}
            </label>
            <select
              value={btStrategy}
              onChange={(e) => setBtStrategy(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-gray-900 border border-gray-700/80 focus:border-amber-500/70 outline-none text-xs font-bold text-gray-100"
            >
              {BACKTEST_STRATEGIES.map((st) => (
                <option key={st.id} value={st.id}>
                  {st.label}
                </option>
              ))}
            </select>
          </div>

          {/* NLP-to-Strategy Builder (with Draft Preservation & 3-Strike Fallback) */}
          <div className="p-3 rounded-2xl bg-gray-900/70 border border-violet-500/30 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-extrabold text-violet-300 flex items-center gap-1.5">
                <Brain size={13} />
                {t('superchart.backtest.nlpTitle')}
              </span>
              {strategyFailCount > 0 && strategyFailCount < 3 && (
                <span className="text-[9px] px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 font-mono">
                  {strategyFailCount}/3
                </span>
              )}
            </div>

            <textarea
              rows={3}
              value={strategyPrompt}
              onChange={(e) => {
                setStrategyPrompt(e.target.value);
                if (supportSent) setSupportSent(false);
              }}
              placeholder={t('superchart.backtest.nlpPlaceholder')}
              className="w-full px-2.5 py-2 rounded-xl bg-gray-950/90 border border-gray-700/80 focus:border-violet-400 outline-none text-[11px] text-gray-100 leading-relaxed resize-none"
            />

            <button
              type="button"
              disabled={isBuildingStrategy}
              onClick={handleBuildCustomStrategy}
              className="w-full py-2 rounded-xl bg-gradient-to-r from-violet-600/90 to-indigo-600/90 hover:brightness-110 disabled:opacity-60 text-white text-[11px] font-extrabold flex items-center justify-center gap-1.5 transition-all"
            >
              {isBuildingStrategy ? <Loader2 size={13} className="animate-spin" /> : <Brain size={13} />}
              <span>
                {isBuildingStrategy
                  ? t('superchart.backtest.buildingButton')
                  : t('superchart.backtest.buildButton')}
              </span>
            </button>

            {strategyBuildError && (
              <div className="px-2.5 py-2 rounded-xl bg-rose-500/15 border border-rose-500/40 text-[10px] text-rose-200 leading-relaxed space-y-1">
                <div className="font-bold">{strategyBuildError}</div>
                {preservedStrategy && (
                  <div className="text-amber-300 font-semibold">
                    • {t('superchart.backtest.draftPreservedBadge')}
                  </div>
                )}
              </div>
            )}

            {/* 3-Strike Fallback: Contact Admin Support */}
            {strategyFailCount >= 3 && (
              <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-400/40 space-y-2">
                <p className="text-[10px] text-amber-200 leading-relaxed font-semibold">
                  {t('superchart.backtest.supportFallbackHint')}
                </p>
                {supportSent ? (
                  <div className="text-[10px] font-bold text-emerald-300">
                    ✅ {t('superchart.backtest.supportSent')}
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={isSendingSupport}
                    onClick={handleSendStrategySupport}
                    className="w-full py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 disabled:opacity-60 text-gray-950 text-[11px] font-extrabold transition-colors"
                  >
                    {isSendingSupport
                      ? t('superchart.backtest.sendingSupport')
                      : t('superchart.backtest.supportButton')}
                  </button>
                )}
              </div>
            )}

            {/* Preserved Last Valid AI Strategy Draft */}
            {preservedStrategy && (
              <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/35 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-extrabold text-emerald-300">
                    ✓ {t('superchart.backtest.activeCustomBadge')}
                  </span>
                  <div dir="ltr" className="flex items-center gap-1 text-[9px] font-mono text-gray-300">
                    <span className="px-1.5 py-0.5 rounded bg-gray-950/80 border border-gray-800">
                      {t('superchart.backtest.entryRulesLabel')}: {preservedStrategy.entryRules?.length || 0}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-gray-950/80 border border-gray-800">
                      {t('superchart.backtest.exitRulesLabel')}: {preservedStrategy.exitRules?.length || 0}
                    </span>
                  </div>
                </div>
                <p className="text-[10px] text-gray-200 leading-relaxed">
                  {preservedStrategy.strategySummary}
                </p>
              </div>
            )}
          </div>

          {btError && (
            <div className="px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/40 text-[11px] text-rose-300 font-bold">
              {btError}
            </div>
          )}

          <button
            type="submit"
            disabled={btLoading}
            className="w-full py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-yellow-400 hover:brightness-110 disabled:opacity-60 text-gray-950 font-extrabold text-xs flex items-center justify-center gap-1.5 shadow-lg shadow-amber-500/20 transition-all"
          >
            {btLoading ? <Loader2 size={14} className="animate-spin" /> : <FlaskConical size={14} />}
            <span>{btLoading ? t('superchart.backtest.running') : t('superchart.backtest.runButton')}</span>
          </button>

          {/* Backtest Results */}
          {btResult && (
            <div className="pt-2 space-y-2.5 border-t border-gray-800/80">
              <div className="grid grid-cols-2 gap-2">
                <div className="p-2.5 rounded-xl bg-gray-900/90 border border-gray-800">
                  <div className="text-[10px] text-gray-400">{t('superchart.backtest.totalTrades')}</div>
                  <div dir="ltr" className="text-sm font-mono font-extrabold text-white mt-0.5 text-left">
                    {btResult.totalTrades}
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-gray-900/90 border border-gray-800">
                  <div className="text-[10px] text-gray-400">{t('superchart.backtest.winRate')}</div>
                  <div dir="ltr" className="text-sm font-mono font-extrabold text-amber-300 mt-0.5 text-left">
                    {Number(btResult.winRate).toFixed(1)}%
                  </div>
                </div>
                <div
                  className={`col-span-2 p-3 rounded-xl border ${
                    isPositive
                      ? 'bg-amber-500/10 border-amber-400/40'
                      : 'bg-rose-500/10 border-rose-500/40'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-bold text-gray-300">
                      {t('superchart.backtest.netProfit')}
                    </span>
                    <bdi
                      dir="ltr"
                      className={`text-sm font-mono font-black ${
                        isPositive ? 'text-amber-300' : 'text-rose-400'
                      }`}
                    >
                      {isPositive ? '+' : ''}
                      ${Number(btResult.netProfit).toLocaleString()} ({isPositive ? '+' : ''}
                      {Number(btResult.netProfitPct).toFixed(2)}%)
                    </bdi>
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-gray-900/90 border border-gray-800">
                  <div className="text-[10px] text-gray-400">{t('superchart.backtest.maxDrawdown')}</div>
                  <div dir="ltr" className="text-xs font-mono font-extrabold text-rose-400 mt-0.5 text-left">
                    -{Number(btResult.maxDrawdownPct).toFixed(2)}%
                  </div>
                </div>
                <div className="p-2.5 rounded-xl bg-gray-900/90 border border-gray-800">
                  <div className="text-[10px] text-gray-400">{t('superchart.backtest.profitFactor')}</div>
                  <div dir="ltr" className="text-xs font-mono font-extrabold text-emerald-300 mt-0.5 text-left">
                    {Number(btResult.profitFactor).toFixed(2)}
                  </div>
                </div>
              </div>

              {btResult.isMock && (
                <p className="text-[10px] text-gray-500 leading-relaxed bg-gray-900/60 border border-gray-800/80 rounded-xl px-2.5 py-2">
                  {t('superchart.backtest.mockNotice')}
                </p>
              )}
            </div>
          )}
        </form>
      </div>
    );
  };

  return (
    <div
      ref={wrapperRef}
      dir="rtl"
      className={
        isCssRotated
          ? 'fullscreen-landscape bg-[#0b0f19] flex flex-col overflow-hidden'
          : isLandscape
          ? 'fixed inset-0 z-[9999] bg-[#0b0f19] flex flex-col overflow-hidden'
          : 'flex-1 min-h-0 flex flex-col bg-[#0b0f19] overflow-hidden'
      }
    >
      {/* Modern Chart Header: Clean Non-Overflowing Rows + Animated Advanced Tools Dropdown */}
      <div className="shrink-0 bg-gray-950/90 backdrop-blur-xl border-b border-gray-800/80 relative z-40">
        {/* Row 1: Single-Row Consolidated Top Bar [Coin Dropdown] [Timeframe Dropdown] [Fullscreen Button] */}
        <div className="flex flex-row flex-nowrap items-center justify-between gap-1.5 sm:gap-2 px-2 py-1.5 w-full border-b border-gray-800/60">
          {/* Coin Selector */}
          <button
            type="button"
            onClick={() => setIsSymbolModalOpen(true)}
            className="h-8 min-w-0 flex-1 max-w-[46%] sm:flex-initial sm:max-w-none flex items-center justify-between sm:justify-start gap-1.5 bg-gray-800/60 backdrop-blur-md hover:bg-gray-700/70 border border-gray-700/70 px-2 sm:px-3 rounded-full text-[10px] sm:text-[11px] font-bold text-white transition-all active:scale-95"
          >
            <span className="flex items-center gap-1.5 min-w-0">
              <span className={`w-4 h-4 rounded-full flex items-center justify-center text-[9px] font-bold shrink-0 ${activePairObj?.color || 'text-amber-400 bg-amber-500/10'}`}>
                {activePairObj?.icon || '•'}
              </span>
              <span className="font-mono text-amber-300 truncate">{activePairObj?.label || symbol}</span>
            </span>
            <ChevronDown size={13} className="text-gray-400 shrink-0" />
          </button>

          {/* Animated Timeframe Selector Dropdown */}
          <div ref={timeframeMenuRef} className="relative shrink-0">
            {isTimeframeMenuOpen && (
              <div
                aria-hidden="true"
                onClick={() => setIsTimeframeMenuOpen(false)}
                className="fixed inset-0 z-40"
              />
            )}
            <button
              type="button"
              aria-expanded={isTimeframeMenuOpen}
              aria-haspopup="listbox"
              onClick={() => setIsTimeframeMenuOpen((prev) => !prev)}
              className={`relative z-50 h-8 shrink-0 flex items-center gap-1 px-2.5 sm:px-3 rounded-full border text-[10px] sm:text-[11px] font-mono font-extrabold backdrop-blur-md transition-all active:scale-95 ${
                isTimeframeMenuOpen
                  ? 'bg-amber-500/20 border-amber-400/70 text-amber-200 shadow-lg shadow-amber-500/15'
                  : 'bg-gray-800/60 hover:bg-gray-700/70 border-gray-700/70 text-amber-300'
              }`}
            >
              <Clock size={12} className="shrink-0 text-amber-400" />
              <span>{activeTfObj.label}</span>
              <ChevronDown
                size={12}
                className={`shrink-0 transition-transform duration-200 ${isTimeframeMenuOpen ? 'rotate-180' : ''}`}
              />
            </button>

            <div
              role="listbox"
              dir="ltr"
              className={`absolute left-1/2 -translate-x-1/2 top-full mt-2 w-28 max-h-56 overflow-y-auto timeframe-scrollbar z-50 rounded-2xl bg-gray-900/95 backdrop-blur-xl border border-gray-700/80 shadow-2xl p-1 space-y-0.5 transition-all duration-200 origin-top ${
                isTimeframeMenuOpen
                  ? 'scale-100 opacity-100 pointer-events-auto'
                  : 'scale-95 opacity-0 pointer-events-none'
              }`}
            >
              {TIMEFRAMES.map((tf) => {
                const isSelected = timeframe === tf.id;
                return (
                  <button
                    key={tf.id}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => {
                      setTimeframe(tf.id);
                      setIsTimeframeMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between px-3 py-1.5 rounded-xl text-[11px] font-mono font-bold transition-colors ${
                      isSelected
                        ? 'bg-amber-500 text-gray-950 shadow-sm shadow-amber-500/25'
                        : 'text-gray-200 hover:bg-gray-800/90'
                    }`}
                  >
                    <span>{tf.label}</span>
                    {isSelected && <span className="text-[10px]">✓</span>}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Fullscreen / Landscape Button */}
          <button
            type="button"
            onClick={handleToggleLandscape}
            className="h-8 shrink-0 flex items-center gap-1 px-2.5 sm:px-3 rounded-full bg-gradient-to-r from-amber-500 to-yellow-400 hover:brightness-110 text-gray-950 text-[10px] sm:text-[11px] font-extrabold shadow-md shadow-amber-500/20 transition-all active:scale-95"
          >
            {isLandscape ? <X size={13} className="shrink-0" /> : <Smartphone size={13} className="shrink-0" />}
            <span>{isLandscape ? t('superchart.exitLandscape') : t('superchart.landscape')}</span>
          </button>
        </div>

        {/* Row 2: Essential Actions Only (No Horizontal Scroll) */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 w-full">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowLegend((v) => !v)}
              title={showLegend ? 'مخفی کردن اطلاعات OHLCV' : 'نمایش اطلاعات OHLCV'}
              aria-label={showLegend ? 'مخفی کردن اطلاعات OHLCV' : 'نمایش اطلاعات OHLCV'}
              className={`h-8 w-8 shrink-0 rounded-full border flex items-center justify-center backdrop-blur-md transition-all active:scale-95 ${
                showLegend
                  ? 'bg-gray-800/60 border-gray-700/80 text-gray-200 hover:text-white'
                  : 'bg-gray-900/60 border-gray-800 text-gray-500 hover:text-gray-300'
              }`}
            >
              {showLegend ? <Eye size={14} /> : <EyeOff size={14} />}
            </button>

            {onAddToPortfolio && (
              <button
                type="button"
                onClick={handleQuickAddToPortfolio}
                title={t('superchart.addToPortfolio')}
                className="h-8 shrink-0 flex items-center gap-1.5 px-3 rounded-full bg-emerald-500/15 backdrop-blur-md hover:bg-emerald-500/25 border border-emerald-400/40 text-[11px] font-extrabold text-emerald-300 transition-all active:scale-95"
              >
                <Briefcase size={14} className="shrink-0" />
                <span>{t('superchart.addToPortfolio')}</span>
              </button>
            )}
          </div>

          {/* Advanced Tools Dropdown Trigger */}
          <div ref={toolsMenuRef} className="relative">
            {isToolsMenuOpen && (
              <div
                aria-hidden="true"
                onClick={() => setIsToolsMenuOpen(false)}
                className="fixed inset-0 z-40"
              />
            )}

            <button
              type="button"
              aria-expanded={isToolsMenuOpen}
              aria-haspopup="menu"
              onClick={() => setIsToolsMenuOpen((prev) => !prev)}
              className={`relative z-50 h-8 shrink-0 flex items-center gap-1.5 px-3.5 rounded-full border text-[11px] font-extrabold backdrop-blur-md transition-all active:scale-95 ${
                isToolsMenuOpen
                  ? 'bg-amber-500/20 border-amber-400/70 text-amber-200 shadow-lg shadow-amber-500/15'
                  : 'bg-gray-800/60 hover:bg-gray-700/70 border-gray-700/70 text-amber-300'
              }`}
            >
              <Zap size={14} className="shrink-0 text-amber-400" />
              <span>{t('superchart.advancedTools')}</span>
              <ChevronDown
                size={13}
                className={`shrink-0 transition-transform duration-200 ${isToolsMenuOpen ? 'rotate-180' : ''}`}
              />
            </button>

            {/* Animated Dropdown Menu */}
            <div
              role="menu"
              className={`absolute left-0 top-full mt-2 w-60 z-50 rounded-2xl bg-gray-900/95 backdrop-blur-xl border border-gray-700/80 shadow-2xl p-1.5 space-y-1 transition-all duration-200 origin-top-left ${
                isToolsMenuOpen
                  ? 'scale-100 opacity-100 pointer-events-auto'
                  : 'scale-95 opacity-0 pointer-events-none'
              }`}
            >
              {onOpenResilience && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setIsToolsMenuOpen(false);
                    onOpenResilience();
                  }}
                  className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl hover:bg-amber-500/15 text-right text-[11px] font-bold text-amber-300 transition-colors"
                >
                  <span className="flex items-center gap-2">
                    <Activity size={14} className="shrink-0 text-amber-400" />
                    <span>{t('superchart.toolsMenu.smartAnalysisRs')}</span>
                  </span>
                </button>
              )}

              <button
                type="button"
                role="menuitem"
                disabled={isAnalyzingAi}
                onClick={() => {
                  setIsToolsMenuOpen(false);
                  if (needsBuyTokens) {
                    handleBuyTokens();
                  } else {
                    handleAnalyzeWithAi();
                  }
                }}
                className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl hover:bg-violet-500/15 disabled:opacity-60 text-right text-[11px] font-bold text-violet-300 transition-colors"
              >
                <span className="flex items-center gap-2">
                  {isAnalyzingAi ? (
                    <Loader2 size={14} className="shrink-0 animate-spin" />
                  ) : (
                    <Brain size={14} className="shrink-0 text-violet-400" />
                  )}
                  <span>
                    {isAnalyzingAi
                      ? t('superchart.analyzing')
                      : needsBuyTokens
                      ? t('superchart.buyAiTokens')
                      : t('superchart.toolsMenu.smartAnalysisChart')}
                  </span>
                </span>
              </button>

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setIsToolsMenuOpen(false);
                  setIsBacktestOpen(true);
                }}
                className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl hover:bg-amber-500/15 text-right text-[11px] font-bold text-gray-100 transition-colors"
              >
                <span className="flex items-center gap-2">
                  <FlaskConical size={14} className="shrink-0 text-amber-400" />
                  <span>{t('superchart.toolsMenu.strategyBacktest')}</span>
                </span>
              </button>

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setIsToolsMenuOpen(false);
                  handleOpenRecentAi();
                }}
                className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl hover:bg-gray-800/90 text-right text-[11px] font-bold text-gray-200 transition-colors"
              >
                <span className="flex items-center gap-2">
                  <History size={14} className="shrink-0 text-gray-400" />
                  <span>{t('superchart.toolsMenu.aiBacktestHistory')}</span>
                </span>
              </button>

              <div className="h-px bg-gray-800/80 my-1" />

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setIsToolsMenuOpen(false);
                  setIsIndicatorsModalOpen(true);
                }}
                className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl hover:bg-emerald-500/15 text-right text-[11px] font-bold text-emerald-300 transition-colors"
              >
                <span className="flex items-center gap-2">
                  <SlidersHorizontal size={14} className="shrink-0 text-emerald-400" />
                  <span>
                    {t('superchart.toolsMenu.indicators')} ({activeIndicators.length})
                  </span>
                </span>
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Main Chart Body (dir="ltr" keeps Vertical Drawing Sidebar strictly on the LEFT) */}
      <div dir="ltr" className="relative flex-1 min-h-[280px] flex overflow-hidden bg-[#0b0f19]">
        {/* Sleek Left Vertical Drawing Sidebar */}
        <aside
          data-superchart-ui="true"
          className="w-11 shrink-0 bg-gray-950/95 border-r border-gray-800/90 flex flex-col items-center py-2 gap-1.5 z-20"
        >
          {DRAWING_TOOLS.map(({ id, labelKey, Icon }) => {
            const active = activeTool === id;
            const label = t(labelKey);
            return (
              <button
                key={id}
                type="button"
                title={label}
                aria-label={label}
                onClick={() => handleActivateDrawingTool(id)}
                className={`w-8 h-8 rounded-lg flex items-center justify-center transition-colors border ${
                  active
                    ? 'bg-amber-500/20 border-amber-500/60 text-amber-300 shadow shadow-amber-500/15'
                    : 'bg-gray-900/80 border-gray-800 text-gray-400 hover:text-white hover:border-gray-700'
                }`}
              >
                <Icon size={15} />
              </button>
            );
          })}

          <div className="w-6 h-px bg-gray-800 my-0.5" />

          <button
            type="button"
            title={t('superchart.tools.clearAll')}
            aria-label={t('superchart.tools.clearAll')}
            onClick={handleClearDrawings}
            className="w-8 h-8 rounded-lg flex items-center justify-center border border-rose-500/30 bg-rose-500/10 text-rose-400 hover:bg-rose-500/20 transition-colors"
          >
            <Trash2 size={15} />
          </button>
        </aside>

        {/* Chart Canvas Viewport + Floating Shape Edit Menu + Dedicated Floating Move Handle */}
        <div className="relative flex-1 min-w-0 h-full bg-[#0b0f19]">
          {/* Animated Top Shape Edit Menu */}
          <div
            data-superchart-ui="true"
            className={`absolute top-2 left-1/2 -translate-x-1/2 z-50 flex items-center gap-2 px-3 py-1.5 rounded-full bg-gray-950/95 border border-gray-700/90 shadow-2xl backdrop-blur-md transition-all duration-200 ease-out ${
              selectedOverlay
                ? 'opacity-100 translate-y-0 pointer-events-auto'
                : 'opacity-0 -translate-y-4 pointer-events-none'
            }`}
          >
            <div className="flex items-center gap-1.5">
              {SHAPE_COLORS.map((color) => (
                <button
                  key={color}
                  type="button"
                  onClick={() => handleChangeSelectedColor(color)}
                  aria-label={`Color ${color}`}
                  className={`w-4 h-4 rounded-full transition-transform ${
                    selectedOverlay?.color === color
                      ? 'ring-2 ring-white scale-110'
                      : 'opacity-80 hover:opacity-100 hover:scale-105'
                  }`}
                  style={{ backgroundColor: color }}
                />
              ))}
            </div>
            <div className="w-px h-4 bg-gray-700" />
            <button
              type="button"
              onClick={handleDeleteSelectedOverlay}
              title="حذف شکل"
              className="p-1 rounded-full text-rose-400 hover:bg-rose-500/20 transition-colors"
            >
              <Trash2 size={14} />
            </button>
          </div>

          {/* Dedicated Floating Move/Drag Handle directly below selected shape */}
          {selectedOverlay && dragHandlePos && (
            <button
              type="button"
              data-superchart-ui="true"
              onMouseDown={startHandleDrag}
              onTouchStart={startHandleDrag}
              title="Drag to Move Shape"
              style={{
                left: `${dragHandlePos.x}px`,
                top: `${dragHandlePos.y}px`,
                touchAction: 'none',
              }}
              className={`absolute -translate-x-1/2 -translate-y-1/2 z-40 w-8 h-8 rounded-full border flex items-center justify-center shadow-lg transition-colors ${
                isDraggingHandle
                  ? 'bg-amber-500 border-amber-300 text-gray-950 scale-110 cursor-grabbing'
                  : 'bg-gray-950/95 border-amber-500/60 text-amber-300 hover:bg-amber-500/20 cursor-grab'
              }`}
            >
              <Move size={14} />
            </button>
          )}

          <div
            ref={containerRef}
            className="superchart-canvas w-full h-full"
            style={{ touchAction: 'none' }}
          />

          {/* Phase 2: 24px Invisible Touch Grab Handles over Sub-Pane Separators */}
          {separators.map((sep) => (
            <div
              key={sep.id}
              data-superchart-ui="true"
              onMouseDown={(e) => startSeparatorDrag(e, sep)}
              onTouchStart={(e) => startSeparatorDrag(e, sep)}
              title="کشیدن برای تغییر ارتفاع اندیکاتور"
              style={{
                top: `${Math.max(0, sep.top - 12)}px`,
                left: 0,
                right: `${isLandscape || isDesktopLandscape ? 76 : 70}px`,
                height: '24px',
                touchAction: 'none',
              }}
              className="group absolute z-30 flex items-center justify-center cursor-ns-resize select-none"
            >
              <span
                className={`w-9 h-1 rounded-full transition-colors ${
                  draggingSepId === sep.id
                    ? 'bg-amber-400'
                    : 'bg-slate-600/75 group-hover:bg-amber-400/80'
                }`}
              />
            </div>
          ))}

          {(isLoading || isLoadingMore) && (
            <div
              dir="rtl"
              className="absolute top-3 right-3 z-20 px-2.5 py-1 rounded-lg bg-gray-950/90 border border-gray-800 text-[10px] text-amber-300 font-bold"
            >
              {isLoadingMore ? 'در حال بارگذاری کندل‌های قدیمی‌تر...' : 'در حال دریافت کندل‌های زنده...'}
            </div>
          )}

          {aiToast && (
            <div
              dir="rtl"
              data-superchart-ui="true"
              className={`absolute bottom-3 left-1/2 -translate-x-1/2 z-40 max-w-xs w-[90%] px-3 py-2 rounded-xl bg-gray-950/95 border text-[11px] shadow-2xl flex items-center justify-between gap-2 backdrop-blur-md ${
                aiToast.tone === 'success'
                  ? 'border-emerald-400/60 text-emerald-200'
                  : 'border-amber-500/50 text-amber-200'
              }`}
            >
              <span className="leading-relaxed">{typeof aiToast === 'string' ? aiToast : aiToast.text}</span>
              <button
                type="button"
                onClick={() => setAiToast(null)}
                className="text-gray-400 hover:text-white shrink-0 px-1"
                aria-label="بستن اعلان"
              >
                ✕
              </button>
            </div>
          )}

          {errorBanner && (
            <div
              dir="rtl"
              data-superchart-ui="true"
              className="absolute inset-0 z-30 flex items-center justify-center bg-gray-950/85 backdrop-blur-sm p-4"
            >
              <div className="max-w-xs w-full rounded-2xl border border-rose-500/40 bg-gray-900 p-4 text-center space-y-3 shadow-2xl">
                <div className="text-2xl">⚠️</div>
                <p className="text-xs font-bold text-rose-300">{errorBanner.message}</p>
                {errorBanner.faMessage && (
                  <p className="text-[11px] text-gray-300">{errorBanner.faMessage}</p>
                )}
                <button
                  type="button"
                  onClick={() => setRetryNonce((n) => n + 1)}
                  className="px-4 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold"
                >
                  تلاش مجدد ({errorBanner.attempt})
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Desktop Landscape: 30% Right Side Panel for Backtest & Quant Tools (70% Left Chart / 30% Right Panel) */}
        {isDesktopLandscape && isBacktestOpen && (
          <aside
            data-superchart-ui="true"
            className="w-[30%] min-w-[300px] max-w-[400px] shrink-0 h-full bg-gray-950/95 border-l border-gray-800/90 flex flex-col overflow-hidden z-20"
          >
            {renderBacktestPanelBody()}
          </aside>
        )}
      </div>

      {/* Mobile / Portrait: Bottom Sheet for Backtest Mode */}
      {!isDesktopLandscape && isBacktestOpen && (
        <div
          data-superchart-ui="true"
          className="fixed inset-0 z-[10000] bg-slate-950/75 backdrop-blur-sm flex items-end justify-center"
          onClick={() => setIsBacktestOpen(false)}
        >
          <div
            className="w-full max-w-lg max-h-[82dvh] bg-gray-950 border-t border-x border-gray-800 rounded-t-3xl shadow-2xl overflow-hidden flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="w-10 h-1 rounded-full bg-gray-700 mx-auto mt-2.5 shrink-0" />
            {renderBacktestPanelBody()}
          </div>
        </div>
      )}

      {/* Global Market Directory Modal */}
      <SymbolDirectoryModal
        isOpen={isSymbolModalOpen}
        onClose={() => setIsSymbolModalOpen(false)}
        symbols={pairOptions}
        selectedSymbol={symbol}
        onSelect={(pair) => setSymbol(pair.symbol)}
        marketPrices={marketPrices}
      />

      {/* Phase 3: Centered Indicators Modal */}
      <CenteredModal
        isOpen={isIndicatorsModalOpen}
        onClose={() => setIsIndicatorsModalOpen(false)}
        title="اندیکاتورهای تکنیکال"
        subtitle="نمایش یا مخفی‌سازی شاخص‌ها روی سوپرچارت"
      >
        <div className="space-y-2">
          {INDICATORS.map((ind) => {
            const enabled = activeIndicators.includes(ind.id);
            return (
              <button
                key={ind.id}
                type="button"
                onClick={() => handleToggleIndicator(ind)}
                className={`w-full flex items-center justify-between p-3 rounded-xl border transition-colors text-right ${
                  enabled
                    ? 'bg-emerald-500/10 border-emerald-500/40'
                    : 'bg-gray-950/70 border-gray-800 hover:border-gray-700'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span dir="ltr" className="font-mono text-xs font-extrabold text-white">
                      {ind.label}
                    </span>
                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-gray-800 text-gray-400">
                      {ind.isOverlay ? 'روی کندل' : 'پنجره مجزا'}
                    </span>
                  </div>
                  <p className="text-[10px] text-gray-400 mt-0.5 truncate">{ind.desc}</p>
                </div>

                <div
                  dir="ltr"
                  className={`w-10 h-5 rounded-full p-0.5 transition-colors shrink-0 ${
                    enabled ? 'bg-emerald-500' : 'bg-gray-700'
                  }`}
                >
                  <div
                    className={`w-4 h-4 rounded-full bg-white shadow transition-transform ${
                      enabled ? 'translate-x-5' : 'translate-x-0'
                    }`}
                  />
                </div>
              </button>
            );
          })}
        </div>
      </CenteredModal>

      {/* AI Chart Validator Response Modal */}
      <CenteredModal
        isOpen={Boolean(aiResult)}
        onClose={() => setAiResult(null)}
        title={t('superchart.aiModalTitle')}
        subtitle={
          aiResult
            ? t('superchart.aiModalSubtitle', {
                symbol: aiResult.symbol,
                timeframe: aiResult.timeframe,
                shapesCount: aiResult.shapesCount,
              })
            : ''
        }
      >
        {aiResult && (
          <div className="space-y-3 text-right">
            <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl bg-gray-950 border border-gray-800 text-[10px]">
              <span className="text-violet-300 font-bold">
                {aiResult.cached
                  ? t('superchart.badgeCache')
                  : aiResult.isFallback
                  ? t('superchart.badgeFallback')
                  : t('superchart.badgeLive')}
              </span>
              <span dir="rtl" className="text-amber-300 font-bold">
                {aiBalanceText}
              </span>
            </div>

            <SimpleMarkdown content={aiResult.analysis} />
          </div>
        )}
      </CenteredModal>

      {/* Recent AI Analyses Drawer (Last 3 for Active Symbol) */}
      <CenteredModal
        isOpen={isRecentAiOpen}
        onClose={() => setIsRecentAiOpen(false)}
        title={t('superchart.recentDrawerTitle', { symbol })}
        subtitle={t('superchart.recentDrawerSubtitle')}
      >
        {loadingRecentAi ? (
          <div className="py-6 text-center text-xs text-gray-400">{t('superchart.loadingHistory')}</div>
        ) : recentAiItems.length === 0 ? (
          <div className="py-6 text-center text-xs text-gray-500">
            {t('superchart.recentDrawerEmpty', { symbol })}
          </div>
        ) : (
          <div className="space-y-2">
            {recentAiItems.map((item) => (
              <AccordionHistoryItem
                key={item.id}
                item={item}
                knownSymbols={pairOptions}
                onOpenChart={(sym) => {
                  setSymbol(sym);
                  setIsRecentAiOpen(false);
                }}
              />
            ))}
          </div>
        )}
      </CenteredModal>
    </div>
  );
};

export default SuperchartView;
