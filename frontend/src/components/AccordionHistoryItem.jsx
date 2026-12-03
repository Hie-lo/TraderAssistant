import React, { useMemo, useState } from 'react';
import { ChevronDown, CandlestickChart } from 'lucide-react';
import SimpleMarkdown from './SimpleMarkdown';
import { t } from '../locales';

const FALLBACK_COIN_BASES = new Set([
  'BTC', 'ETH', 'BNB', 'SOL', 'XRP', 'ADA', 'AVAX', 'TON', 'DOT', 'LINK',
  'LTC', 'BCH', 'TRX', 'SUI', 'APT', 'NEAR', 'ARB', 'OP', 'INJ', 'RENDER',
  'RNDR', 'FET', 'TAO', 'ATOM', 'UNI', 'AAVE', 'FIL', 'ETC', 'XLM', 'ALGO',
  'HBAR', 'ICP', 'TIA', 'SEI', 'STX', 'IMX', 'GRT', 'JUP', 'ENA', 'ONDO',
  'PENDLE', 'RUNE', 'GALA', 'DOGE', 'SHIB', 'PEPE', 'WIF', 'FLOKI', 'BONK',
  'NOT', 'DOGS', 'MEME', 'TURBO', 'BOME', 'BRETT',
]);

const IGNORED_TICKER_TOKENS = new Set([
  'BTC_RS', 'USDT', 'RSI', 'MACD', 'EMA', 'ATR', 'DEFI', 'API', 'VIP',
  'UTC', 'L1', 'L2', 'AI', 'RS', 'SL', 'TP', 'RWA', 'USD',
]);

export function extractMentionedCoins(text, knownSymbols = []) {
  if (!text || typeof text !== 'string') return [];

  const lookup = new Map();
  for (const symObj of knownSymbols) {
    const sym = String(symObj?.symbol || '').trim().toUpperCase();
    if (!sym || sym.endsWith('USD') && !sym.endsWith('USDT')) continue;
    const base = String(symObj?.base || sym.replace(/USDT$/, '')).trim().toUpperCase();
    if (sym) lookup.set(sym, { display: base || sym, chartSymbol: sym });
    if (base && sym.endsWith('USDT')) lookup.set(base, { display: base, chartSymbol: sym });
  }

  const found = [];
  const seenChartSymbols = new Set();
  const matches = text.toUpperCase().match(/\b[A-Z0-9]{2,14}\b/g) || [];
  for (const tok of matches) {
    if (IGNORED_TICKER_TOKENS.has(tok)) continue;

    let entry = lookup.get(tok);
    if (!entry && tok.endsWith('USDT') && tok.length > 4) {
      const base = tok.slice(0, -4);
      if (!IGNORED_TICKER_TOKENS.has(base)) {
        entry = { display: base, chartSymbol: tok };
      }
    } else if (!entry && FALLBACK_COIN_BASES.has(tok)) {
      entry = { display: tok, chartSymbol: `${tok}USDT` };
    }

    if (entry && !seenChartSymbols.has(entry.chartSymbol)) {
      seenChartSymbols.add(entry.chartSymbol);
      found.push(entry);
    }
  }
  return found;
}

const AccordionHistoryItem = ({ item, knownSymbols = [], onOpenChart }) => {
  const [isOpen, setIsOpen] = useState(false);

  const mentionedCoins = useMemo(
    () => extractMentionedCoins(item?.responseContent, knownSymbols),
    [item?.responseContent, knownSymbols]
  );

  const isAdvisorEntry = item?.symbol === 'BTC_RS';
  const headerSymbol = isAdvisorEntry ? t('journal.aiAdvisorHistoryLabel') : item?.symbol;

  return (
    <div className="bg-gray-950 border border-gray-800 rounded-xl overflow-hidden transition-colors hover:border-gray-700/80">
      <button
        type="button"
        dir="rtl"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        className="w-full flex items-center justify-between gap-3 px-3.5 py-2.5 text-right transition-colors hover:bg-gray-900/70"
      >
        <div className="flex items-center gap-2 min-w-0 overflow-hidden" dir="rtl">
          <ChevronDown
            size={14}
            className={`text-gray-400 shrink-0 transition-transform duration-200 ${
              isOpen ? 'rotate-180 text-violet-300' : ''
            }`}
          />
          <span
            className={`text-xs font-bold text-amber-300 truncate ${
              isAdvisorEntry ? 'font-sans' : 'font-mono'
            }`}
          >
            {headerSymbol}
          </span>
          {item?.timeframe && (
            <>
              <span className="text-gray-500 shrink-0">-</span>
              <bdi dir="ltr" className="font-mono text-xs font-bold text-amber-400 shrink-0">
                {item.timeframe}
              </bdi>
            </>
          )}
        </div>

        <bdi dir="ltr" className="font-mono text-[11px] text-gray-400 shrink-0">
          {item.createdAt}
        </bdi>
      </button>

      {isOpen && (
        <div dir="rtl" className="px-3.5 pb-3.5 pt-2.5 border-t border-gray-800/80 bg-gray-950/60 space-y-3">
          <SimpleMarkdown content={item.responseContent} />

          {onOpenChart && mentionedCoins.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-2.5 border-t border-gray-800/70">
              {mentionedCoins.map((coin) => (
                <button
                  key={coin.chartSymbol}
                  type="button"
                  onClick={() => onOpenChart(coin.chartSymbol)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-amber-500/15 hover:bg-amber-500/25 border border-amber-400/40 text-amber-300 text-[11px] font-bold transition-all active:scale-95"
                >
                  <CandlestickChart size={12} />
                  <span>{t('journal.openCoinChart', { symbol: coin.display })}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default AccordionHistoryItem;
