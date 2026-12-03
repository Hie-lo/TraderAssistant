import React, { useEffect, useMemo, useState } from 'react';
import { Plus, Trash2, Save, PieChart, Edit3, X } from 'lucide-react';
import SymbolDirectoryModal from './SymbolDirectoryModal';
import CenteredModal from './CenteredModal';
import { api } from '../api/client';
import { t } from '../locales';

const TOTAL_BP = 10000; // 100.00% expressed in integer basis points (0.01%)

/**
 * Distributes 100.00% equally across N items using exact integer basis points so sum === 100.00%.
 */
export function equalizeAllocations(items) {
  const n = items.length;
  if (n === 0) return [];
  const baseBp = Math.floor(TOTAL_BP / n);
  const rem = TOTAL_BP - baseBp * n;
  return items.map((item, idx) => ({
    ...item,
    allocationPct: (baseBp + (idx < rem ? 1 : 0)) / 100,
  }));
}

/**
 * Proportionally rebalances all other items whenever item[changedIdx] changes to newPct so sum === 100.00%.
 */
export function rebalanceAllocations(items, changedIdx, newPct) {
  const n = items.length;
  if (n === 0) return [];
  if (n === 1) {
    return [{ ...items[0], allocationPct: 100 }];
  }

  const clampedBp = Math.max(0, Math.min(TOTAL_BP, Math.round(Number(newPct || 0) * 100)));
  const remainingBp = TOTAL_BP - clampedBp;

  const otherIndices = [];
  let otherCurrentBpSum = 0;
  for (let i = 0; i < n; i++) {
    if (i === changedIdx) continue;
    otherIndices.push(i);
    otherCurrentBpSum += Math.max(0, Math.round(Number(items[i].allocationPct || 0) * 100));
  }

  const nextBp = new Array(n).fill(0);
  nextBp[changedIdx] = clampedBp;

  if (otherCurrentBpSum <= 0) {
    const equalBase = Math.floor(remainingBp / otherIndices.length);
    let rem = remainingBp - equalBase * otherIndices.length;
    for (const idx of otherIndices) {
      nextBp[idx] = equalBase + (rem > 0 ? 1 : 0);
      if (rem > 0) rem -= 1;
    }
  } else {
    // Largest-remainder proportional allocation across remaining items
    const shares = otherIndices.map((idx) => {
      const curBp = Math.max(0, Math.round(Number(items[idx].allocationPct || 0) * 100));
      const exact = (curBp / otherCurrentBpSum) * remainingBp;
      const floored = Math.floor(exact);
      return { idx, floored, frac: exact - floored };
    });
    let allocated = 0;
    for (const s of shares) {
      nextBp[s.idx] = s.floored;
      allocated += s.floored;
    }
    let leftover = remainingBp - allocated;
    shares.sort((a, b) => b.frac - a.frac);
    for (let k = 0; k < shares.length && leftover > 0; k++) {
      nextBp[shares[k].idx] += 1;
      leftover -= 1;
    }
  }

  return items.map((item, idx) => ({
    ...item,
    allocationPct: nextBp[idx] / 100,
  }));
}

const formatTokenQty = (qty) => {
  if (!Number.isFinite(qty) || qty <= 0) return '0';
  if (qty >= 1000) return qty.toFixed(2);
  if (qty >= 1) return qty.toFixed(4);
  if (qty >= 0.01) return qty.toFixed(5);
  return qty.toFixed(6);
};

export default function PortfolioBuilder({
  state,
  onChangeState,
  onAddCoin,
  symbols = [],
  marketPrices = {},
  isVip = false,
  onRequireVipPaywall,
  onPortfolioSaved,
}) {
  const {
    editingPortfolioId = null,
    editingPortfolioName = '',
    totalCapital = '1000',
    items = [],
  } = state || {};
  const isEditing = Boolean(editingPortfolioId);
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [isSaveModalOpen, setIsSaveModalOpen] = useState(false);
  const [portfolioName, setPortfolioName] = useState('');
  const [isSaving, setIsSaving] = useState(false);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    if (editingPortfolioId) {
      setPortfolioName(editingPortfolioName || '');
    }
  }, [editingPortfolioId, editingPortfolioName]);

  const capitalNum = Math.max(0, parseFloat(totalCapital) || 0);

  const setCapital = (val) => {
    onChangeState((prev) => ({ ...prev, totalCapital: val }));
  };

  const handleCancelEdit = () => {
    setFeedback(null);
    setPortfolioName('');
    onChangeState({
      editingPortfolioId: null,
      editingPortfolioName: '',
      totalCapital: '1000',
      items: [],
    });
  };

  const handleTargetPriceChange = (idx, nextVal) => {
    onChangeState((prev) => ({
      ...prev,
      items: (prev.items || []).map((it, i) => (i === idx ? { ...it, targetPrice: nextVal } : it)),
    }));
  };

  const handleAddCoin = (symObj) => {
    if (!symObj?.symbol) return;
    if (typeof onAddCoin === 'function') {
      const res = onAddCoin(symObj);
      if (!res?.added) {
        setFeedback({ type: 'error', msg: res?.message || t('portfolioBuilder.duplicateNotice') });
      } else {
        setFeedback(null);
      }
      return;
    }

    const normSym = String(symObj.symbol).trim().toUpperCase().replace(' / ', '').replace('/', '');
    if (items.some((it) => it.symbol === normSym)) {
      setFeedback({ type: 'error', msg: t('portfolioBuilder.duplicateNotice') });
      return;
    }
    const rawPrice = parseFloat(marketPrices[normSym] || symObj.defaultPrice || '0') || 0;
    const priceStr = rawPrice > 0 ? String(rawPrice) : '1';
    const nextList = equalizeAllocations([
      ...items,
      {
        symbol: normSym,
        base: symObj.base || normSym.replace(/USDT$/, ''),
        name: symObj.name || symObj.label || normSym,
        icon: symObj.icon || normSym.slice(0, 2),
        color: symObj.color || 'text-amber-400 bg-amber-500/10',
        defaultPrice: priceStr,
        targetPrice: priceStr,
        status: 'PLANNED',
        realizedEntryPrice: null,
      },
    ]);
    setFeedback(null);
    onChangeState((prev) => ({ ...prev, items: nextList }));
  };

  const handleRemoveCoin = (removeIdx) => {
    const remaining = items.filter((_, idx) => idx !== removeIdx);
    const rebalanced =
      remaining.length === 0
        ? []
        : remaining.every((it) => Number(it.allocationPct || 0) <= 0)
        ? equalizeAllocations(remaining)
        : rebalanceAllocations(remaining, 0, remaining[0].allocationPct);
    onChangeState((prev) => ({ ...prev, items: rebalanced }));
  };

  const handleSliderChange = (idx, nextVal) => {
    const nextItems = rebalanceAllocations(items, idx, nextVal);
    onChangeState((prev) => ({ ...prev, items: nextItems }));
  };

  const totalPct = useMemo(
    () => Math.round(items.reduce((sum, it) => sum + Number(it.allocationPct || 0), 0) * 100) / 100,
    [items]
  );

  const handleConfirmSave = async () => {
    const cleanName = portfolioName.trim();
    if (!cleanName || items.length === 0 || capitalNum <= 0 || isSaving) return;

    const payloadItems = [];
    for (const it of items) {
      const livePx = parseFloat(marketPrices[it.symbol] || it.defaultPrice || '0') || 0;
      const targetPx = parseFloat(it.targetPrice ?? livePx);
      if (!(targetPx > 0)) {
        setFeedback({ type: 'error', msg: t('portfolioBuilder.invalidTargetPrice') });
        setIsSaveModalOpen(false);
        return;
      }
      payloadItems.push({
        symbol: it.symbol,
        allocationPercentage: Number(it.allocationPct.toFixed(2)),
        targetEntryPrice: targetPx,
        ...(it.status === 'ACTIVE' && Number(it.realizedEntryPrice) > 0
          ? { status: 'ACTIVE', realizedEntryPrice: Number(it.realizedEntryPrice) }
          : {}),
      });
    }

    setIsSaving(true);
    setFeedback(null);
    try {
      const body = {
        name: cleanName,
        totalCapital: capitalNum,
        items: payloadItems,
      };
      const saved = isEditing
        ? await api.updatePortfolio(editingPortfolioId, body)
        : await api.createPortfolio(body);

      setIsSaveModalOpen(false);
      setPortfolioName('');
      onChangeState({
        editingPortfolioId: null,
        editingPortfolioName: '',
        totalCapital: '1000',
        items: [],
      });
      setFeedback({
        type: 'success',
        msg: t(isEditing ? 'portfolioBuilder.updateSuccess' : 'portfolioBuilder.saveSuccess'),
      });
      onPortfolioSaved?.(saved, isEditing);
    } catch (err) {
      setFeedback({ type: 'error', msg: err?.message || t('errors.serverError', { status: err?.status || 500 }) });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden p-3.5 sm:p-5 space-y-4 pb-6">
      {isEditing && (
        <div className="bg-amber-500/10 border border-amber-500/40 rounded-2xl px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 text-amber-300 font-bold min-w-0">
            <Edit3 size={14} className="shrink-0" />
            <span className="truncate">
              {t('portfolioBuilder.editingBanner', { name: editingPortfolioName || portfolioName })}
            </span>
          </div>
          <button
            type="button"
            onClick={handleCancelEdit}
            className="shrink-0 px-2.5 py-1 rounded-lg bg-gray-900 hover:bg-gray-800 border border-gray-700 text-gray-300 text-[11px] font-bold flex items-center gap-1"
          >
            <X size={12} />
            <span>{t('portfolioBuilder.cancelEdit')}</span>
          </button>
        </div>
      )}

      {/* Total Capital + Add Coin Header */}
      <div className="bg-gray-950/90 border border-gray-800 rounded-2xl p-3.5 sm:p-4 space-y-3">
        <div className="flex items-end justify-between gap-2.5">
          <div className="flex-1">
            <label className="text-[11px] font-bold text-gray-400 block mb-1.5">
              {t('portfolioBuilder.totalCapitalLabel')}
            </label>
            <div className="relative">
              <input
                type="number"
                dir="ltr"
                min="1"
                step="any"
                value={totalCapital}
                onChange={(e) => setCapital(e.target.value)}
                className="w-full bg-gray-900 border border-gray-700 focus:border-amber-500 rounded-xl pl-12 pr-3 py-2 text-sm font-mono font-bold text-white outline-none text-right"
              />
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-[10px] font-mono text-gray-400">
                USDT
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setIsAddModalOpen(true)}
            className="shrink-0 h-[38px] px-3.5 rounded-xl bg-gradient-to-r from-amber-500 to-yellow-400 hover:brightness-110 text-gray-950 font-extrabold text-xs flex items-center gap-1 shadow shadow-amber-500/20"
          >
            <Plus size={15} />
            <span>{t('portfolioBuilder.addCoin')}</span>
          </button>
        </div>

        {items.length > 0 && (
          <div className="flex items-center justify-between pt-2 border-t border-gray-800/80 text-[11px]">
            <span className="text-gray-400">{t('portfolioBuilder.totalAllocationLabel')}:</span>
            <span dir="ltr" className="font-mono font-extrabold text-amber-300">
              {totalPct.toFixed(2)}% ({items.length} دارایی)
            </span>
          </div>
        )}
      </div>

      {feedback && (
        <div
          className={`px-3.5 py-2.5 rounded-xl border text-xs flex items-center justify-between gap-2 ${
            feedback.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/35 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/35 text-rose-300'
          }`}
        >
          <span>{feedback.msg}</span>
          <button type="button" onClick={() => setFeedback(null)} className="text-xs px-1">✕</button>
        </div>
      )}

      {/* Coins Allocation Sliders List */}
      {items.length === 0 ? (
        <div className="bg-gray-950/60 border border-dashed border-gray-800 rounded-2xl p-8 text-center space-y-2.5">
          <div className="w-11 h-11 mx-auto rounded-2xl bg-amber-500/10 border border-amber-500/25 flex items-center justify-center text-amber-300">
            <PieChart size={22} />
          </div>
          <p className="text-xs sm:text-sm font-bold text-gray-200">{t('portfolioBuilder.emptyTitle')}</p>
          <p className="text-[11px] text-gray-400 leading-relaxed max-w-xs mx-auto">
            {t('portfolioBuilder.emptyDesc')}
          </p>
        </div>
      ) : (
        <div className="space-y-2.5">
          {items.map((item, idx) => {
            const livePrice = parseFloat(marketPrices[item.symbol] || item.defaultPrice || '0') || 0;
            const targetPriceStr =
              item.targetPrice !== undefined && item.targetPrice !== null
                ? String(item.targetPrice)
                : livePrice > 0
                ? String(livePrice)
                : '';
            const targetPriceNum = parseFloat(targetPriceStr);
            const allocatedUsd = (capitalNum * Number(item.allocationPct || 0)) / 100;
            const tokenQty = targetPriceNum > 0 ? allocatedUsd / targetPriceNum : 0;
            const isItemActive = item.status === 'ACTIVE';

            return (
              <div
                key={item.symbol}
                className="bg-gray-950/90 border border-gray-800 rounded-2xl p-3.5 space-y-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className={`w-8 h-8 rounded-xl flex items-center justify-center text-xs font-bold shrink-0 ${item.color}`}>
                      {item.icon}
                    </span>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span dir="ltr" className="font-mono text-xs sm:text-sm font-extrabold text-white">
                          {item.symbol}
                        </span>
                        {isItemActive && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[9px] font-bold text-emerald-300">
                            {t('portfolioDetail.statusActive')}
                          </span>
                        )}
                      </div>
                      <span className="text-[10px] text-gray-400 truncate block">
                        {item.name} • {t('portfolioBuilder.livePriceLabel')}: <span dir="ltr" className="font-mono text-gray-300">${livePrice}</span>
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <span dir="ltr" className="px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-400/40 font-mono text-xs font-extrabold text-amber-300">
                      {Number(item.allocationPct).toFixed(2)}%
                    </span>
                    <button
                      type="button"
                      onClick={() => handleRemoveCoin(idx)}
                      aria-label="حذف ارز"
                      className="w-7 h-7 rounded-lg bg-gray-900 hover:bg-rose-500/20 border border-gray-800 hover:border-rose-500/40 text-gray-400 hover:text-rose-400 flex items-center justify-center transition-colors"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>

                {/* Proportional Auto-Balancing Slider */}
                <input
                  type="range"
                  dir="ltr"
                  min="0"
                  max="100"
                  step="0.5"
                  value={item.allocationPct}
                  onChange={(e) => handleSliderChange(idx, parseFloat(e.target.value))}
                  disabled={items.length === 1}
                  className="w-full accent-amber-400 cursor-pointer h-2 rounded-lg bg-gray-800"
                />

                {/* Custom Target Price + Allocated USDT + Target Token Amount */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 text-[11px]">
                  <div className="bg-gray-900/90 border border-gray-700/80 focus-within:border-amber-500 rounded-xl px-2.5 py-1.5 flex items-center justify-between gap-2">
                    <label className="text-gray-400 shrink-0">{t('portfolioBuilder.targetPriceLabel')}:</label>
                    <input
                      type="number"
                      dir="ltr"
                      min="0"
                      step="any"
                      value={targetPriceStr}
                      onChange={(e) => handleTargetPriceChange(idx, e.target.value)}
                      className="w-24 bg-transparent font-mono font-bold text-amber-300 text-left outline-none"
                    />
                  </div>
                  <div className="bg-gray-900/80 border border-gray-800/80 rounded-xl px-2.5 py-1.5 flex items-center justify-between">
                    <span className="text-gray-400">{t('portfolioBuilder.allocatedUsdtLabel')}:</span>
                    <span dir="ltr" className="font-mono font-bold text-emerald-400">
                      ${allocatedUsd.toFixed(2)}
                    </span>
                  </div>
                  <div className="bg-gray-900/80 border border-gray-800/80 rounded-xl px-2.5 py-1.5 flex items-center justify-between">
                    <span className="text-gray-400">{t('portfolioBuilder.tokenAmountLabel')}:</span>
                    <span dir="ltr" className="font-mono font-bold text-blue-300">
                      {formatTokenQty(tokenQty)} {item.base}
                    </span>
                  </div>
                </div>
              </div>
            );
          })}

          <button
            type="button"
            onClick={() => {
              setFeedback(null);
              if (!isVip) {
                try {
                  window.localStorage.setItem(
                    'pendingPortfolio',
                    JSON.stringify({
                      editingPortfolioId: editingPortfolioId ?? null,
                      editingPortfolioName: editingPortfolioName || '',
                      totalCapital,
                      items,
                    })
                  );
                } catch (e) {
                  // Ignore storage quota errors
                }
                setFeedback({
                  type: 'error',
                  msg: 'برای ذخیره سبد سرمایه‌گذاری اشتراک VIP نیاز است. چیدمان شما موقتاً ذخیره شد و پس از فعال‌سازی VIP بازیابی می‌شود.',
                });
                onRequireVipPaywall?.();
                return;
              }
              if (isEditing && !portfolioName.trim()) {
                setPortfolioName(editingPortfolioName || '');
              }
              setIsSaveModalOpen(true);
            }}
            disabled={items.length === 0 || capitalNum <= 0}
            className="w-full py-3.5 rounded-xl bg-gradient-to-r from-amber-500 via-yellow-400 to-amber-500 hover:brightness-110 disabled:opacity-50 text-gray-950 font-extrabold text-xs sm:text-sm flex items-center justify-center gap-2 shadow-lg shadow-amber-500/20"
          >
            <Save size={16} />
            <span>{t(isEditing ? 'portfolioBuilder.updateButton' : 'portfolioBuilder.saveButton')}</span>
          </button>
        </div>
      )}

      {/* Global Directory Picker to Add Coins */}
      <SymbolDirectoryModal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        symbols={symbols}
        selectedSymbol={null}
        onSelect={handleAddCoin}
        marketPrices={marketPrices}
      />

      {/* Save Portfolio Prompt Modal */}
      <CenteredModal
        isOpen={isSaveModalOpen}
        onClose={() => setIsSaveModalOpen(false)}
        title={t('portfolioBuilder.nameModalTitle')}
        subtitle={t('portfolioBuilder.nameModalSubtitle')}
      >
        <div className="space-y-3">
          <input
            type="text"
            value={portfolioName}
            onChange={(e) => setPortfolioName(e.target.value)}
            placeholder={t('portfolioBuilder.namePlaceholder')}
            autoFocus
            className="w-full bg-gray-950 border border-gray-700 focus:border-amber-500 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-white outline-none"
          />
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleConfirmSave}
              disabled={!portfolioName.trim() || isSaving}
              className="flex-1 py-2.5 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-50 text-gray-950 font-extrabold text-xs"
            >
              {isSaving
                ? t(isEditing ? 'portfolioBuilder.updatingButton' : 'portfolioBuilder.savingButton')
                : t(isEditing ? 'portfolioBuilder.updateButton' : 'portfolioBuilder.confirmSave')}
            </button>
            <button
              type="button"
              onClick={() => setIsSaveModalOpen(false)}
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
