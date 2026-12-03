import React, { useMemo, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { t } from '../locales';

const SLICE_COLORS = [
  '#f59e0b', // amber
  '#3b82f6', // blue
  '#10b981', // emerald
  '#8b5cf6', // violet
  '#ec4899', // pink
  '#06b6d4', // cyan
  '#f97316', // orange
  '#84cc16', // lime
  '#ef4444', // rose
  '#6366f1', // indigo
];

const polarToCartesian = (cx, cy, r, angleDeg) => {
  const rad = ((angleDeg - 90) * Math.PI) / 180.0;
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
};

const describeArcSlice = (cx, cy, rOuter, rInner, startAngle, endAngle) => {
  const outerStart = polarToCartesian(cx, cy, rOuter, endAngle);
  const outerEnd = polarToCartesian(cx, cy, rOuter, startAngle);
  const innerStart = polarToCartesian(cx, cy, rInner, endAngle);
  const innerEnd = polarToCartesian(cx, cy, rInner, startAngle);
  const largeArc = endAngle - startAngle <= 180 ? '0' : '1';
  return [
    'M', outerStart.x, outerStart.y,
    'A', rOuter, rOuter, 0, largeArc, 0, outerEnd.x, outerEnd.y,
    'L', innerEnd.x, innerEnd.y,
    'A', rInner, rInner, 0, largeArc, 1, innerStart.x, innerStart.y,
    'Z',
  ].join(' ');
};

export default function PortfolioDetailView({ portfolio, marketPrices = {}, onBack }) {
  const items = useMemo(() => (Array.isArray(portfolio?.items) ? portfolio.items : []), [portfolio]);
  const [activeIndex, setActiveIndex] = useState(0);

  const enrichedItems = useMemo(() => {
    return items.map((item, idx) => {
      const livePx = parseFloat(marketPrices[item.symbol] || item.entryPrice || '0') || Number(item.entryPrice || 0);
      const currentUsd = Number(item.tokenAmount || 0) * livePx;
      const entryUsd = Number(item.allocatedUsdt || 0);
      const pnlPct = entryUsd > 0 ? ((currentUsd - entryUsd) / entryUsd) * 100 : 0;
      return {
        ...item,
        color: SLICE_COLORS[idx % SLICE_COLORS.length],
        livePrice: livePx,
        currentUsd,
        pnlPct,
      };
    });
  }, [items, marketPrices]);

  const totalCurrentUsd = useMemo(
    () => enrichedItems.reduce((sum, it) => sum + it.currentUsd, 0),
    [enrichedItems]
  );

  const slices = useMemo(() => {
    let curAngle = 0;
    return enrichedItems.map((item, idx) => {
      const sweep = Math.min(359.99, (Number(item.allocationPercentage || 0) / 100) * 360);
      const start = curAngle;
      const end = curAngle + sweep;
      curAngle = end;
      return { ...item, idx, start, end };
    });
  }, [enrichedItems]);

  if (!portfolio) return null;
  const activeItem = enrichedItems[activeIndex] || enrichedItems[0] || null;

  return (
    <div dir="rtl" className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden p-3.5 sm:p-5 space-y-4 pb-6">
      {/* Header with Back */}
      <div className="flex items-center justify-between gap-2 bg-gray-950/90 border border-gray-800 rounded-2xl p-3.5">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={onBack}
            className="w-8 h-8 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-gray-300 flex items-center justify-center shrink-0"
            title={t('portfolioDetail.backToList')}
          >
            <ArrowRight size={15} />
          </button>
          <div className="min-w-0">
            <h2 className="text-sm sm:text-base font-extrabold text-amber-300 truncate">
              {portfolio.name}
            </h2>
            <span className="text-[10px] text-gray-400 block">
              {t('portfolioDetail.createdAt')}: <span dir="ltr" className="font-mono">{portfolio.createdAt}</span>
            </span>
          </div>
        </div>

        <div className="text-left shrink-0">
          <span className="text-[10px] text-gray-400 block">{t('portfolioDetail.currentValue')}</span>
          <span dir="ltr" className="font-mono text-sm sm:text-base font-extrabold text-emerald-400">
            ${totalCurrentUsd.toFixed(2)}
          </span>
        </div>
      </div>

      {/* Capital Overview Strip */}
      <div className="grid grid-cols-2 gap-2.5">
        <div className="bg-gray-950 border border-gray-800 rounded-2xl p-3 text-center">
          <span className="text-[10px] text-gray-400 block">{t('portfolioDetail.initialCapital')}</span>
          <span dir="ltr" className="font-mono text-sm font-extrabold text-white mt-0.5 block">
            ${Number(portfolio.totalCapital || 0).toFixed(2)}
          </span>
        </div>
        <div className="bg-gray-950 border border-gray-800 rounded-2xl p-3 text-center">
          <span className="text-[10px] text-gray-400 block">{t('portfolioDetail.currentValue')}</span>
          <span dir="ltr" className="font-mono text-sm font-extrabold text-amber-300 mt-0.5 block">
            ${totalCurrentUsd.toFixed(2)}
          </span>
        </div>
      </div>

      {/* Interactive Pie Chart Card */}
      <div className="bg-gray-950/90 border border-gray-800 rounded-2xl p-4 space-y-3">
        <h3 className="text-xs font-extrabold text-gray-200">{t('portfolioDetail.allocationChart')}</h3>

        <div className="flex flex-col sm:flex-row items-center gap-4">
          <div className="relative w-48 h-48 shrink-0">
            <svg viewBox="0 0 220 220" className="w-full h-full">
              {slices.length === 1 ? (
                <circle
                  cx="110"
                  cy="110"
                  r="76"
                  fill="none"
                  stroke={slices[0].color}
                  strokeWidth="34"
                />
              ) : (
                slices.map((s) => {
                  const isActive = s.idx === activeIndex;
                  const outerR = isActive ? 96 : 90;
                  const innerR = 54;
                  return (
                    <path
                      key={s.symbol}
                      d={describeArcSlice(110, 110, outerR, innerR, s.start, s.end)}
                      fill={s.color}
                      stroke="#030712"
                      strokeWidth="2"
                      className="cursor-pointer transition-all duration-200"
                      opacity={isActive ? 1 : 0.85}
                      onMouseEnter={() => setActiveIndex(s.idx)}
                      onClick={() => setActiveIndex(s.idx)}
                    />
                  );
                })
              )}
            </svg>

            {activeItem && (
              <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none text-center px-4">
                <span dir="ltr" className="font-mono text-xs font-extrabold text-white">
                  {activeItem.symbol.replace(/USDT$/, '')}
                </span>
                <span dir="ltr" className="font-mono text-sm font-extrabold text-amber-300">
                  {Number(activeItem.allocationPercentage).toFixed(1)}%
                </span>
                <span dir="ltr" className="font-mono text-[10px] text-gray-400">
                  ${activeItem.currentUsd.toFixed(0)}
                </span>
              </div>
            )}
          </div>

          {/* Interactive Legend */}
          <div className="w-full flex-1 space-y-1.5">
            {enrichedItems.map((it, idx) => {
              const isActive = idx === activeIndex;
              return (
                <button
                  key={it.symbol}
                  type="button"
                  onClick={() => setActiveIndex(idx)}
                  className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl border text-xs transition-all ${
                    isActive
                      ? 'bg-gray-900 border-amber-400/50 text-white'
                      : 'bg-gray-950/70 border-gray-800/80 text-gray-300 hover:border-gray-700'
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: it.color }} />
                    <span dir="ltr" className="font-mono font-bold">{it.symbol}</span>
                  </span>
                  <span dir="ltr" className="font-mono font-bold text-amber-300">
                    {Number(it.allocationPercentage).toFixed(2)}%
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Holdings Details List */}
      <div className="space-y-2">
        <h3 className="text-xs font-bold text-gray-300 px-1">{t('portfolioDetail.holdingsTitle')}</h3>
        {enrichedItems.map((it) => {
          const isPositive = it.pnlPct >= 0;
          return (
            <div
              key={it.symbol}
              className="bg-gray-950 border border-gray-800 rounded-2xl p-3 space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: it.color }} />
                  <span dir="ltr" className="font-mono text-xs sm:text-sm font-extrabold text-white">
                    {it.symbol}
                  </span>
                  <span dir="ltr" className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-400/30">
                    {Number(it.allocationPercentage).toFixed(2)}%
                  </span>
                </div>
                <span
                  dir="ltr"
                  className={`font-mono text-[11px] font-bold ${isPositive ? 'text-emerald-400' : 'text-rose-400'}`}
                >
                  {isPositive ? '+' : ''}{it.pnlPct.toFixed(2)}%
                </span>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] pt-1.5 border-t border-gray-800/70">
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.tokenAmount')}</span>
                  <span dir="ltr" className="font-mono font-bold text-blue-300">{Number(it.tokenAmount).toFixed(4)}</span>
                </div>
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.entryPrice')}</span>
                  <span dir="ltr" className="font-mono font-semibold text-gray-200">${Number(it.entryPrice)}</span>
                </div>
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.initialUsd')}</span>
                  <span dir="ltr" className="font-mono font-semibold text-gray-300">${Number(it.allocatedUsdt).toFixed(2)}</span>
                </div>
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.liveUsd')}</span>
                  <span dir="ltr" className="font-mono font-bold text-emerald-400">${it.currentUsd.toFixed(2)}</span>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
