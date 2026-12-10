import React, { useCallback, useEffect, useState } from 'react';
import { ArrowRight, RefreshCw, TrendingUp, TrendingDown, Activity, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import CenteredModal from './CenteredModal';
import SimpleMarkdown from './SimpleMarkdown';
import { t } from '../locales';

const MACRO_TIMEFRAMES = [
  { id: '1d', label: () => t('resilience.tfLabels.1d') },
  { id: '1w', label: () => t('resilience.tfLabels.1w') },
  { id: '1m', label: () => t('resilience.tfLabels.1m') },
  { id: '1y', label: () => t('resilience.tfLabels.1y') },
];

const formatSignedPct = (val) => {
  const num = Number(val || 0);
  const sign = num > 0 ? '+' : '';
  return `${sign}${num.toFixed(2)}%`;
};

const VolumeBadge = ({ trend }) => {
  if (trend === 'GROWING') {
    return (
      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-400/35 text-[9px] font-bold text-amber-300">
        <TrendingUp size={10} />
        {t('resilience.volumeGrowing')}
      </span>
    );
  }
  if (trend === 'COOLING') {
    return (
      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-rose-500/10 border border-rose-500/25 text-[9px] font-bold text-rose-300/90">
        <TrendingDown size={10} />
        {t('resilience.volumeCooling')}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-gray-800 border border-gray-700 text-[9px] font-medium text-gray-400">
      {t('resilience.volumeNeutral')}
    </span>
  );
};

export default function ResilienceScanner({
  onSelectCoin,
  onBack,
  aiFreeUsesToday = 0,
  aiDailyFreeLimit = 3,
  aiTokens = 0,
  onAiBalanceChange,
  onOpenVipModal,
}) {
  const [timeframe, setTimeframe] = useState('1d');
  const [globalData, setGlobalData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [isTfPickerOpen, setIsTfPickerOpen] = useState(false);
  const [isAiModalOpen, setIsAiModalOpen] = useState(false);
  const [isAnalyzingAi, setIsAnalyzingAi] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [aiError, setAiError] = useState(null);
  const [selectedAiTimeframe, setSelectedAiTimeframe] = useState('1w');

  const loadAllTimeframes = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getResilienceScanner();
      setGlobalData(res);
    } catch (err) {
      setError(err?.message || t('errors.serverError', { status: err?.status || 503 }));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAllTimeframes();
  }, [loadAllTimeframes]);

  const handleRunAiAdvisor = async (chosenTf = selectedAiTimeframe) => {
    setIsTfPickerOpen(false);
    setSelectedAiTimeframe(chosenTf);
    setIsAiModalOpen(true);
    setIsAnalyzingAi(true);
    setAiError(null);
    try {
      const res = await api.analyzeResilience(chosenTf);
      setAiResult(res);
      onAiBalanceChange?.(res.aiFreeUsesToday, res.aiTokens, res.aiDailyFreeLimit);
    } catch (err) {
      if (err?.status === 402 || err?.status === 403) {
        onAiBalanceChange?.(3, 0, 3);
      }
      setAiError({ status: err?.status, message: err?.message || t('resilience.aiAdvisorError') });
    } finally {
      setIsAnalyzingAi(false);
    }
  };

  // All 4 macro periods are cached in client state simultaneously for 0ms instant tab switches
  const activeSnapshot = globalData?.timeframes?.[timeframe] || null;
  const btc = activeSnapshot?.btc || null;
  const items = Array.isArray(activeSnapshot?.items) ? activeSnapshot.items : [];
  const btcPositive = Number(btc?.changePct || 0) >= 0;
  const activeTfLabel = t(`resilience.tfLabels.${timeframe}`);
  const selectedSymbols = Array.isArray(aiResult?.selectedSymbols) ? aiResult.selectedSymbols : [];
  const freeAiRemaining = Math.max(0, Number(aiDailyFreeLimit || 3) - Number(aiFreeUsesToday || 0));
  const aiQuotaBadgeText = `${t('superchart.freeBalance', { count: freeAiRemaining })} | ${t('superchart.tokenBalance', { count: Math.max(0, Number(aiTokens || 0)) })}`;

  return (
    <div dir="rtl" className="flex-1 min-h-0 flex flex-col overflow-hidden bg-gray-900">
      {/* Header */}
      <div className="shrink-0 px-3.5 sm:px-5 py-3 bg-gray-950/95 border-b border-gray-800 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              className="w-8 h-8 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700/80 text-gray-300 flex items-center justify-center shrink-0"
              title={t('resilience.back')}
            >
              <ArrowRight size={15} />
            </button>
          )}
          <div className="min-w-0">
            <h1 className="text-sm sm:text-base font-extrabold text-amber-300 flex items-center gap-1.5 truncate">
              <Activity size={16} className="text-amber-400 shrink-0" />
              <span>{t('resilience.title')}</span>
            </h1>
            <p className="text-[10px] sm:text-xs text-gray-400 truncate">
              {t('resilience.subtitle')}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={loadAllTimeframes}
          disabled={loading}
          className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-[11px] font-bold text-gray-200 disabled:opacity-50 shrink-0"
        >
          <RefreshCw size={12} className={loading ? 'animate-spin text-amber-400' : ''} />
          <span>{t('resilience.refresh')}</span>
        </button>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-3.5 sm:p-5 space-y-3.5 pb-6">
        {/* Prominent Glowing AI Investment Advisor Trigger Button (Opens Timeframe Picker) */}
        <button
          type="button"
          onClick={() => setIsTfPickerOpen(true)}
          disabled={isAnalyzingAi}
          className="w-full py-3 px-4 rounded-2xl bg-gradient-to-r from-amber-500 via-yellow-400 to-amber-500 hover:brightness-110 active:scale-[0.99] text-gray-950 font-extrabold text-xs sm:text-sm shadow-lg shadow-amber-500/25 ring-1 ring-amber-300/70 flex items-center justify-center gap-2 transition-all disabled:opacity-70"
        >
          <Sparkles size={16} className={isAnalyzingAi ? 'animate-spin' : ''} />
          <span>{isAnalyzingAi ? t('resilience.aiAdvisorLoading') : t('resilience.aiAdvisorButton')}</span>
        </button>

        {/* Macro Timeframe Toggle Pills (Instant Client-Side Switch, Zero Spinners) */}
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="inline-flex items-center gap-1 bg-gray-950 p-1 rounded-xl border border-gray-800 overflow-x-auto no-scrollbar max-w-full">
            {MACRO_TIMEFRAMES.map((tf) => {
              const active = timeframe === tf.id;
              return (
                <button
                  key={tf.id}
                  type="button"
                  onClick={() => setTimeframe(tf.id)}
                  className={`shrink-0 px-3 py-1.5 rounded-lg text-[11px] sm:text-xs font-extrabold transition-all duration-200 ${
                    active
                      ? 'bg-gradient-to-r from-amber-500 to-yellow-400 text-gray-950 shadow shadow-amber-500/25'
                      : 'text-gray-400 hover:text-white'
                  }`}
                >
                  {tf.label()}
                </button>
              );
            })}
          </div>

          {globalData?.updatedAt && (
            <span className="text-[10px] px-2 py-1 rounded-lg bg-gray-950 border border-gray-800 text-gray-400">
              {t('resilience.cachedBadge')} •{' '}
              <span dir="ltr" className="font-mono">{globalData.updatedAt}</span>
            </span>
          )}
        </div>

        {/* Top Benchmark Index Card (BTC) */}
        {btc && (
          <div
            onClick={() => onSelectCoin?.('BTCUSDT', '1d')}
            className="cursor-pointer rounded-2xl bg-gradient-to-l from-amber-950/40 via-gray-950 to-gray-950 border border-amber-500/40 p-3.5 sm:p-4 shadow-lg shadow-amber-500/5 hover:border-amber-400/70 transition-all"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <div className="w-10 h-10 rounded-xl bg-amber-500/20 border border-amber-400/40 flex items-center justify-center text-amber-300 font-extrabold text-base shrink-0">
                  ₿
                </div>
                <div>
                  <span className="text-[10px] font-bold text-amber-300/90 block">
                    {t('resilience.mainIndex')} ({activeTfLabel})
                  </span>
                  <div dir="ltr" className="text-right font-mono text-sm sm:text-base font-extrabold text-white">
                    BTC / USDT
                  </div>
                </div>
              </div>

              <div className="text-left space-y-1">
                <div dir="ltr" className="font-mono text-sm sm:text-base font-extrabold text-white">
                  ${btc.priceStr}
                </div>
                <div className="flex items-center justify-end gap-1.5">
                  <VolumeBadge trend={btc.volumeTrend} />
                  <span
                    dir="ltr"
                    className={`px-2 py-0.5 rounded-lg font-mono text-xs font-extrabold border ${
                      btcPositive
                        ? 'bg-amber-500/15 text-amber-300 border-amber-400/40'
                        : 'bg-rose-500/15 text-rose-400 border-rose-500/35'
                    }`}
                  >
                    {formatSignedPct(btc.changePct)}
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Initial Fetch Loading / Error / Instant Tab Content */}
        {loading && !globalData ? (
          <div className="py-12 text-center space-y-3">
            <div className="w-9 h-9 mx-auto rounded-full border-4 border-amber-500/25 border-t-amber-400 animate-spin" />
            <p className="text-xs text-gray-400">{t('resilience.loading')}</p>
          </div>
        ) : error && !globalData ? (
          <div className="bg-rose-500/10 border border-rose-500/30 rounded-2xl p-5 text-center space-y-3">
            <p className="text-xs text-rose-300 font-medium">{error}</p>
            <button
              type="button"
              onClick={loadAllTimeframes}
              className="px-4 py-2 rounded-xl bg-rose-600/80 hover:bg-rose-500 text-white text-xs font-bold"
            >
              {t('resilience.retry')}
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="py-10 text-center space-y-2">
            <p className="text-xs text-gray-400">
              {globalData?.updatedAt === null ? t('resilience.warmingUp') : t('resilience.empty')}
            </p>
            <button
              type="button"
              onClick={loadAllTimeframes}
              className="px-4 py-1.5 rounded-xl bg-gray-800 hover:bg-gray-700 text-amber-300 text-xs font-bold"
            >
              {t('resilience.refresh')}
            </button>
          </div>
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between px-1 text-[10px] text-gray-400">
              <span>{t('resilience.tapToOpenChart')}</span>
              <span>{items.length} نماد</span>
            </div>

            {items.map((item, idx) => {
              const isRsPositive = Number(item.resilienceScore) > 0;
              const isChangePositive = Number(item.changePct) >= 0;
              return (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => onSelectCoin?.(item.symbol, '1d')}
                  className={`w-full text-right rounded-2xl p-3 border transition-all flex items-center justify-between gap-2.5 ${
                    isRsPositive
                      ? 'bg-gray-950/95 border-amber-500/25 hover:border-amber-400/60 hover:bg-amber-950/15'
                      : 'bg-gray-950/85 border-gray-800 hover:border-rose-500/40 hover:bg-rose-950/10'
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="w-6 text-center font-mono text-[11px] font-bold text-gray-500 shrink-0">
                      #{idx + 1}
                    </span>
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span dir="ltr" className="font-mono text-xs sm:text-sm font-extrabold text-white">
                          {item.base}/USDT
                        </span>
                        <VolumeBadge trend={item.volumeTrend} />
                      </div>
                      <div className="flex items-center gap-2 mt-0.5 text-[10px] text-gray-400">
                        <span className="truncate max-w-[110px]">{item.name}</span>
                        <span dir="ltr" className="font-mono text-gray-300">${item.priceStr}</span>
                      </div>
                    </div>
                  </div>

                  {/* Both Raw Change % AND Resilience Score (RS) with Gold/Red VIP theme */}
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="text-left">
                      <span className="block text-[9px] text-gray-500">{t('resilience.changePct')}</span>
                      <span
                        dir="ltr"
                        className={`font-mono text-[11px] font-bold ${
                          isChangePositive ? 'text-amber-300' : 'text-rose-400'
                        }`}
                      >
                        {formatSignedPct(item.changePct)}
                      </span>
                    </div>

                    <div
                      className={`min-w-[78px] px-2.5 py-1.5 rounded-xl border text-center ${
                        isRsPositive
                          ? 'bg-gradient-to-b from-amber-500/20 to-yellow-500/10 border-amber-400/50 text-amber-300 shadow-sm shadow-amber-500/15'
                          : 'bg-rose-500/15 border-rose-500/35 text-rose-400'
                      }`}
                    >
                      <span className="block text-[8px] font-bold opacity-85">
                        {t('resilience.rsScore')}
                      </span>
                      <span dir="ltr" className="font-mono text-xs font-extrabold block">
                        {formatSignedPct(item.resilienceScore)}
                      </span>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Pre-Analysis Macro Timeframe Picker Modal */}
      <CenteredModal
        isOpen={isTfPickerOpen}
        onClose={() => setIsTfPickerOpen(false)}
        title={t('resilience.aiTfPickerTitle')}
        subtitle={t('resilience.aiTfPickerSubtitle')}
      >
        <div className="space-y-3 py-1">
          <div className="px-3 py-1.5 rounded-xl bg-gray-950 border border-gray-800 text-[10px] font-bold text-amber-300 text-center">
            {aiQuotaBadgeText}
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            {MACRO_TIMEFRAMES.map((tf) => (
              <button
                key={tf.id}
                type="button"
                onClick={() => handleRunAiAdvisor(tf.id)}
                className="p-3.5 rounded-2xl bg-gray-950 hover:bg-amber-500/15 border border-gray-800 hover:border-amber-400/60 text-right transition-all flex items-center justify-between gap-2 group"
              >
                <span className="text-xs sm:text-sm font-extrabold text-white group-hover:text-amber-300">
                  {t(`resilience.tfOptions.${tf.id}`)}
                </span>
                <span dir="ltr" className="font-mono text-[11px] font-bold px-2 py-0.5 rounded-lg bg-gray-900 border border-gray-700 text-amber-300">
                  {tf.id}
                </span>
              </button>
            ))}
          </div>
        </div>
      </CenteredModal>

      {/* AI Investment Advisor Result & Skeleton Modal */}
      <CenteredModal
        isOpen={isAiModalOpen}
        onClose={() => setIsAiModalOpen(false)}
        title={t('resilience.aiAdvisorTitle')}
        subtitle={t('resilience.aiAdvisorSubtitle')}
      >
        {isAnalyzingAi ? (
          <div className="py-6 space-y-4">
            <div className="flex flex-col items-center text-center gap-2.5">
              <div className="w-10 h-10 rounded-full border-4 border-amber-500/25 border-t-amber-400 animate-spin" />
              <p className="text-xs sm:text-sm font-extrabold text-amber-300">
                {t('resilience.aiAdvisorLoading')}
              </p>
              <p className="text-[11px] text-gray-400">
                {t('resilience.aiAdvisorLoadingSub')}
              </p>
            </div>
            <div className="space-y-2.5 animate-pulse pt-2">
              <div className="grid grid-cols-3 gap-2">
                <div className="h-9 rounded-xl bg-amber-500/10 border border-amber-500/20" />
                <div className="h-9 rounded-xl bg-amber-500/10 border border-amber-500/20" />
                <div className="h-9 rounded-xl bg-amber-500/10 border border-amber-500/20" />
              </div>
              <div className="h-4 w-3/4 rounded bg-gray-800" />
              <div className="h-3 w-full rounded bg-gray-800/80" />
              <div className="h-3 w-5/6 rounded bg-gray-800/80" />
            </div>
          </div>
        ) : aiError ? (
          <div className="py-4 text-center space-y-3">
            <div className="p-3.5 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 leading-relaxed">
              {aiError.message}
            </div>
            <div className="flex items-center justify-center gap-2">
              {(aiError.status === 402 || aiError.status === 403) && onOpenVipModal ? (
                <button
                  type="button"
                  onClick={() => {
                    setIsAiModalOpen(false);
                    onOpenVipModal('tokens');
                  }}
                  className="px-4 py-2 rounded-xl bg-gradient-to-r from-amber-500 to-yellow-400 text-gray-950 font-extrabold text-xs"
                >
                  {t('superchart.buyAiTokens')}
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => handleRunAiAdvisor(selectedAiTimeframe)}
                  className="px-4 py-2 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 border border-amber-400/40 text-amber-300 font-bold text-xs"
                >
                  {t('resilience.retry')}
                </button>
              )}
            </div>
          </div>
        ) : aiResult ? (
          <div className="space-y-3.5 text-right">
            <div className="px-3 py-1.5 rounded-xl bg-gray-950 border border-gray-800 text-[10px] font-bold text-amber-300 text-center">
              {aiQuotaBadgeText}
            </div>
            {selectedSymbols.length > 0 && (
              <div className="bg-amber-950/25 border border-amber-500/35 rounded-2xl p-3 space-y-2">
                <span className="block text-[10px] font-bold text-amber-300/90">
                  {t('resilience.aiAdvisorSelectedTitle')}
                </span>
                <div className="flex flex-wrap gap-2">
                  {selectedSymbols.map((sym, idx) => (
                    <button
                      key={sym}
                      type="button"
                      onClick={() => {
                        setIsAiModalOpen(false);
                        onSelectCoin?.(sym, '1d');
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-gradient-to-r from-amber-500/25 to-yellow-500/15 hover:brightness-110 border border-amber-400/60 text-amber-200 font-mono text-xs font-extrabold shadow-sm shadow-amber-500/15 transition-all"
                    >
                      <span className="text-amber-400">#{idx + 1}</span>
                      <span>{sym}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <SimpleMarkdown content={aiResult.analysis} />
          </div>
        ) : null}
      </CenteredModal>
    </div>
  );
}
