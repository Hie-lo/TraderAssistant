import React, { useMemo, useState } from 'react';
import { ArrowRight, CheckCircle2, Clock, Edit3 } from 'lucide-react';
import CenteredModal from './CenteredModal';
import { api } from '../api/client';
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

/**
 * Computes portfolio totals strictly over ACTIVE holdings using their realized_entry_price.
 */
export function computePortfolioMetrics(items, marketPrices = {}) {
  let activeInvestedUsd = 0;
  let activeCurrentUsd = 0;
  let activeCount = 0;

  const enrichedItems = (Array.isArray(items) ? items : []).map((item, idx) => {
    const realizedPx = Number(item.realizedEntryPrice || 0);
    const isItemActive = item.status === 'ACTIVE' && realizedPx > 0;
    const livePx =
      parseFloat(marketPrices[item.symbol] || '') ||
      (isItemActive ? realizedPx : Number(item.targetEntryPrice || 0));
    const plannedUsd = Number(item.allocatedUsdt || 0);
    const tokenQty = Number(item.tokenAmount || 0);

    let currentUsd = 0;
    let pnlUsd = 0;
    let pnlPct = null;

    if (isItemActive) {
      activeCount += 1;
      currentUsd = tokenQty * livePx;
      const costBasis = plannedUsd > 0 ? plannedUsd : tokenQty * realizedPx;
      pnlUsd = currentUsd - costBasis;
      pnlPct = costBasis > 0 ? (pnlUsd / costBasis) * 100 : 0;
      activeInvestedUsd += costBasis;
      activeCurrentUsd += currentUsd;
    }

    return {
      ...item,
      isItemActive,
      color: SLICE_COLORS[idx % SLICE_COLORS.length],
      livePrice: livePx,
      currentUsd,
      pnlUsd,
      pnlPct,
    };
  });

  const totalPnlUsd = activeCurrentUsd - activeInvestedUsd;
  const totalPnlPct = activeInvestedUsd > 0 ? (totalPnlUsd / activeInvestedUsd) * 100 : 0;

  return {
    enrichedItems,
    activeCount,
    activeInvestedUsd,
    activeCurrentUsd,
    totalPnlUsd,
    totalPnlPct,
  };
}

const getStatusBadge = (status) => {
  if (status === 'COMPLETED') {
    return {
      label: t('portfolioDetail.statusCompleted'),
      cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
    };
  }
  if (status === 'ACTIVE') {
    return {
      label: t('portfolioDetail.statusActive'),
      cls: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    };
  }
  return {
    label: t('portfolioDetail.statusPlanned'),
    cls: 'bg-gray-800/80 text-gray-300 border-gray-700',
  };
};

export default function PortfolioDetailView({
  portfolio,
  marketPrices = {},
  onBack,
  onEdit,
  onPortfolioUpdated,
}) {
  const items = useMemo(() => (Array.isArray(portfolio?.items) ? portfolio.items : []), [portfolio]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [activatingItem, setActivatingItem] = useState(null);
  const [realizedPriceInput, setRealizedPriceInput] = useState('');
  const [isActivating, setIsActivating] = useState(false);
  const [activateError, setActivateError] = useState(null);

  const metrics = useMemo(
    () => computePortfolioMetrics(items, marketPrices),
    [items, marketPrices]
  );
  const { enrichedItems, activeCount, activeCurrentUsd, totalPnlUsd, totalPnlPct } = metrics;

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
  const portfolioBadge = getStatusBadge(portfolio.status);
  const totalPnlPositive = totalPnlUsd >= 0;

  const openActivateModal = (item) => {
    const livePx = parseFloat(marketPrices[item.symbol] || '') || Number(item.targetEntryPrice || 0);
    setActivatingItem(item);
    setRealizedPriceInput(livePx > 0 ? String(livePx) : '');
    setActivateError(null);
  };

  const handleConfirmActivation = async () => {
    if (!activatingItem || isActivating) return;
    const priceNum = parseFloat(realizedPriceInput);
    if (!(priceNum > 0)) {
      setActivateError(t('portfolioBuilder.invalidTargetPrice'));
      return;
    }

    setIsActivating(true);
    setActivateError(null);
    try {
      const updated = await api.activatePortfolioItem(activatingItem.id, priceNum);
      setActivatingItem(null);
      onPortfolioUpdated?.(updated);
    } catch (err) {
      setActivateError(err?.message || t('errors.serverError', { status: err?.status || 500 }));
    } finally {
      setIsActivating(false);
    }
  };

  return (
    <div dir="rtl" className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden p-3.5 sm:p-5 space-y-4 pb-6">
      {/* Header with Back & Edit */}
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
            <div className="flex items-center gap-1.5 flex-wrap">
              <h2 className="text-sm sm:text-base font-extrabold text-amber-300 truncate">
                {portfolio.name}
              </h2>
              <span className={`px-2 py-0.5 rounded-md border text-[9px] font-extrabold ${portfolioBadge.cls}`}>
                {portfolioBadge.label}
              </span>
            </div>
            <span className="text-[10px] text-gray-400 block mt-0.5">
              {t('portfolioDetail.createdAt')}: <span dir="ltr" className="font-mono">{portfolio.createdAt}</span>
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {onEdit && (
            <button
              type="button"
              onClick={() => onEdit(portfolio.id)}
              className="px-2.5 py-1.5 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-[11px] font-extrabold flex items-center gap-1 transition-colors"
            >
              <Edit3 size={13} />
              <span>{t('portfolioDetail.editPortfolio')}</span>
            </button>
          )}
        </div>
      </div>

      {/* Capital & Active-Only PnL Overview Strip */}
      <div className="grid grid-cols-3 gap-2">
        <div className="bg-gray-950 border border-gray-800 rounded-2xl p-2.5 sm:p-3 text-center">
          <span className="text-[9px] sm:text-[10px] text-gray-400 block">{t('portfolioDetail.initialCapital')}</span>
          <span dir="ltr" className="font-mono text-xs sm:text-sm font-extrabold text-white mt-0.5 block">
            ${Number(portfolio.totalCapital || 0).toFixed(2)}
          </span>
        </div>
        <div className="bg-gray-950 border border-gray-800 rounded-2xl p-2.5 sm:p-3 text-center">
          <span className="text-[9px] sm:text-[10px] text-gray-400 block">{t('portfolioDetail.currentValue')}</span>
          <span dir="ltr" className="font-mono text-xs sm:text-sm font-extrabold text-amber-300 mt-0.5 block">
            ${activeCurrentUsd.toFixed(2)}
          </span>
        </div>
        <div className="bg-gray-950 border border-gray-800 rounded-2xl p-2.5 sm:p-3 text-center">
          <span className="text-[9px] sm:text-[10px] text-gray-400 block">{t('portfolioDetail.totalPnlLabel')}</span>
          {activeCount === 0 ? (
            <span className="text-[10px] font-bold text-gray-500 mt-1 block">
              {t('portfolioDetail.noActiveAssets')}
            </span>
          ) : (
            <span
              dir="ltr"
              className={`font-mono text-xs sm:text-sm font-extrabold mt-0.5 block ${
                totalPnlPositive ? 'text-emerald-400' : 'text-rose-400'
              }`}
            >
              {totalPnlPositive ? '+' : '-'}${Math.abs(totalPnlUsd).toFixed(2)} ({totalPnlPositive ? '+' : ''}
              {totalPnlPct.toFixed(2)}%)
            </span>
          )}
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
                      opacity={isActive ? 1 : s.isItemActive ? 0.85 : 0.45}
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
                  ${Number(activeItem.isItemActive ? activeItem.currentUsd : activeItem.allocatedUsdt).toFixed(0)}
                </span>
              </div>
            )}
          </div>

          {/* Interactive Legend */}
          <div className="w-full flex-1 space-y-1.5">
            {enrichedItems.map((it, idx) => {
              const isSelected = idx === activeIndex;
              return (
                <button
                  key={it.symbol}
                  type="button"
                  onClick={() => setActiveIndex(idx)}
                  className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl border text-xs transition-all ${
                    isSelected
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
          const isPlanned = !it.isItemActive;
          const isPositive = (it.pnlPct || 0) >= 0;

          return (
            <div
              key={it.id || it.symbol}
              className={`rounded-2xl p-3 space-y-2 transition-all ${
                isPlanned
                  ? 'bg-gray-950/45 border border-dashed border-gray-700 opacity-85'
                  : 'bg-gray-950 border border-gray-800'
              }`}
            >
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: it.color }} />
                  <span dir="ltr" className="font-mono text-xs sm:text-sm font-extrabold text-white">
                    {it.symbol}
                  </span>
                  <span dir="ltr" className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-400/30">
                    {Number(it.allocationPercentage).toFixed(2)}%
                  </span>
                  {isPlanned ? (
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-gray-800 text-gray-300 border border-gray-700 text-[9px] font-bold">
                      <Clock size={10} />
                      <span>{t('portfolioDetail.statusPlanned')}</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 text-[9px] font-bold">
                      <CheckCircle2 size={10} />
                      <span>{t('portfolioDetail.statusActive')}</span>
                    </span>
                  )}
                </div>

                {isPlanned ? (
                  <button
                    type="button"
                    onClick={() => openActivateModal(it)}
                    className="px-2.5 py-1 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-gray-950 font-extrabold text-[11px] flex items-center gap-1 shadow shadow-emerald-500/20 active:scale-95 transition-all"
                  >
                    <CheckCircle2 size={12} />
                    <span>{t('portfolioDetail.confirmBuy')}</span>
                  </button>
                ) : (
                  <span
                    dir="ltr"
                    className={`font-mono text-[11px] font-bold ${isPositive ? 'text-emerald-400' : 'text-rose-400'}`}
                  >
                    {isPositive ? '+' : ''}{Number(it.pnlPct || 0).toFixed(2)}%
                  </span>
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] pt-1.5 border-t border-gray-800/70">
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.tokenAmount')}</span>
                  <span dir="ltr" className="font-mono font-bold text-blue-300">{Number(it.tokenAmount).toFixed(4)}</span>
                </div>
                <div>
                  <span className="text-gray-500 text-[9px] block">
                    {isPlanned ? t('portfolioDetail.targetPrice') : t('portfolioDetail.realizedPrice')}
                  </span>
                  <span dir="ltr" className="font-mono font-semibold text-gray-200">
                    ${Number(isPlanned ? it.targetEntryPrice : it.realizedEntryPrice)}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.initialUsd')}</span>
                  <span dir="ltr" className="font-mono font-semibold text-gray-300">${Number(it.allocatedUsdt).toFixed(2)}</span>
                </div>
                <div>
                  <span className="text-gray-500 text-[9px] block">{t('portfolioDetail.liveUsd')}</span>
                  {isPlanned ? (
                    <span className="text-[10px] font-semibold text-gray-500">{t('portfolioDetail.plannedWaiting')}</span>
                  ) : (
                    <span dir="ltr" className="font-mono font-bold text-emerald-400">${it.currentUsd.toFixed(2)}</span>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Confirm Buy Execution Modal */}
      <CenteredModal
        isOpen={Boolean(activatingItem)}
        onClose={() => !isActivating && setActivatingItem(null)}
        title={t('portfolioDetail.confirmBuyTitle')}
        subtitle={activatingItem ? activatingItem.symbol : ''}
      >
        <div className="space-y-3">
          <div>
            <label className="text-xs font-bold text-gray-300 block mb-1.5">
              {t('portfolioDetail.confirmBuyPrompt')}
            </label>
            <input
              type="number"
              dir="ltr"
              min="0"
              step="any"
              value={realizedPriceInput}
              onChange={(e) => setRealizedPriceInput(e.target.value)}
              autoFocus
              className="w-full bg-gray-950 border border-gray-700 focus:border-emerald-500 rounded-xl px-3.5 py-2.5 text-sm font-mono font-bold text-white outline-none text-left"
            />
          </div>

          {activateError && (
            <div className="text-xs text-rose-300 bg-rose-500/10 border border-rose-500/35 rounded-xl px-3 py-2">
              {activateError}
            </div>
          )}

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleConfirmActivation}
              disabled={isActivating || !(parseFloat(realizedPriceInput) > 0)}
              className="flex-1 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-gray-950 font-extrabold text-xs"
            >
              {isActivating ? t('portfolioDetail.activating') : t('portfolioDetail.confirmBuySubmit')}
            </button>
            <button
              type="button"
              onClick={() => setActivatingItem(null)}
              disabled={isActivating}
              className="px-4 py-2.5 rounded-xl bg-gray-800 hover:bg-gray-700 text-gray-300 font-bold text-xs"
            >
              {t('portfolioBuilder.cancel')}
            </button>
          </div>
        </div>
      </CenteredModal>
    </div>
  );
}
