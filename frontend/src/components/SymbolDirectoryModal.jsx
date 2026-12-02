import React, { useEffect, useMemo, useState } from 'react';
import { Search, X } from 'lucide-react';
import CenteredModal from './CenteredModal';
import { t } from '../locales';

const BATCH_SIZE = 60;

const translateDynamicLabel = (prefix, rawKey) => {
  if (!rawKey || rawKey === 'ALL') return t('symbols.all');
  const fullKey = `${prefix}.${rawKey}`;
  const translated = t(fullKey);
  return translated === fullKey ? rawKey : translated;
};

export default function SymbolDirectoryModal({
  isOpen,
  onClose,
  symbols = [],
  selectedSymbol,
  onSelect,
  marketPrices = {},
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [activeCategory, setActiveCategory] = useState('ALL');
  const [activeSubcategory, setActiveSubcategory] = useState('ALL');
  const [visibleLimit, setVisibleLimit] = useState(BATCH_SIZE);

  useEffect(() => {
    if (!isOpen) return;
    setSearchQuery('');
    setActiveCategory('ALL');
    setActiveSubcategory('ALL');
    setVisibleLimit(BATCH_SIZE);
  }, [isOpen]);

  // Dynamically derive available categories from backend directory data (never hardcoded)
  const categories = useMemo(() => {
    const seen = new Set();
    const list = [];
    for (const item of symbols) {
      const cat = item?.category;
      if (cat && !seen.has(cat)) {
        seen.add(cat);
        list.push(cat);
      }
    }
    return ['ALL', ...list];
  }, [symbols]);

  // Dynamically derive subcategories for the currently selected category
  const subcategories = useMemo(() => {
    if (activeCategory === 'ALL') return [];
    const seen = new Set();
    const list = [];
    for (const item of symbols) {
      if (item?.category === activeCategory && item?.subcategory && !seen.has(item.subcategory)) {
        seen.add(item.subcategory);
        list.push(item.subcategory);
      }
    }
    return list.length > 0 ? ['ALL', ...list] : [];
  }, [symbols, activeCategory]);

  const trimmedQuery = searchQuery.trim().toLowerCase();
  const isGlobalSearching = trimmedQuery.length > 0;

  const filteredSymbols = useMemo(() => {
    if (isGlobalSearching) {
      return symbols.filter((item) => {
        const sym = (item.symbol || '').toLowerCase();
        const name = (item.name || '').toLowerCase();
        const label = (item.label || '').toLowerCase();
        const base = (item.base || '').toLowerCase();
        return (
          sym.includes(trimmedQuery) ||
          name.includes(trimmedQuery) ||
          label.includes(trimmedQuery) ||
          base.includes(trimmedQuery)
        );
      });
    }

    return symbols.filter((item) => {
      if (activeCategory !== 'ALL' && item.category !== activeCategory) return false;
      if (activeCategory !== 'ALL' && activeSubcategory !== 'ALL' && item.subcategory !== activeSubcategory) {
        return false;
      }
      return true;
    });
  }, [symbols, isGlobalSearching, trimmedQuery, activeCategory, activeSubcategory]);

  useEffect(() => {
    setVisibleLimit(BATCH_SIZE);
  }, [trimmedQuery, activeCategory, activeSubcategory]);

  const visibleSymbols = useMemo(
    () => filteredSymbols.slice(0, visibleLimit),
    [filteredSymbols, visibleLimit]
  );

  const handleListScroll = (e) => {
    const el = e.currentTarget;
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 80 && visibleLimit < filteredSymbols.length) {
      setVisibleLimit((prev) => prev + BATCH_SIZE);
    }
  };

  return (
    <CenteredModal
      isOpen={isOpen}
      onClose={onClose}
      title={t('symbols.modalTitle')}
      subtitle={t('symbols.modalSubtitle')}
    >
      <div className="space-y-2.5">
        {/* Top Priority Unified Global Search Input */}
        <div className="relative">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={t('symbols.searchPlaceholder')}
            autoFocus
            className="w-full bg-gray-950 border border-gray-700 focus:border-amber-500 rounded-xl pr-8 pl-8 py-2.5 text-xs text-white outline-none transition-colors"
          />
          <Search size={14} className="text-gray-400 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              aria-label="پاک کردن جستجو"
              className="absolute left-2 top-1/2 -translate-y-1/2 w-5 h-5 rounded-md bg-gray-800 hover:bg-gray-700 text-gray-300 flex items-center justify-center"
            >
              <X size={12} />
            </button>
          )}
        </div>

        {/* Dynamic Category Tabs */}
        <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar pb-0.5">
          {categories.map((cat) => {
            const active = !isGlobalSearching && activeCategory === cat;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setActiveCategory(cat);
                  setActiveSubcategory('ALL');
                }}
                className={`shrink-0 px-3 py-1.5 rounded-lg text-[11px] font-bold transition-colors border ${
                  active
                    ? 'bg-amber-500 text-gray-950 border-amber-400 shadow-sm shadow-amber-500/20'
                    : 'bg-gray-950 text-gray-300 border-gray-800 hover:border-gray-700 hover:text-white'
                }`}
              >
                {translateDynamicLabel('symbols.categories', cat)}
              </button>
            );
          })}
        </div>

        {/* Dynamic Subcategory Pills when a Category is selected */}
        {!isGlobalSearching && subcategories.length > 0 && (
          <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar pb-0.5">
            {subcategories.map((sub) => {
              const active = activeSubcategory === sub;
              return (
                <button
                  key={sub}
                  type="button"
                  onClick={() => setActiveSubcategory(sub)}
                  className={`shrink-0 px-2.5 py-1 rounded-full text-[10px] font-bold transition-colors border ${
                    active
                      ? 'bg-violet-500/20 text-violet-200 border-violet-400/50'
                      : 'bg-gray-900 text-gray-400 border-gray-800 hover:text-gray-200'
                  }`}
                >
                  {translateDynamicLabel('symbols.subcategories', sub)}
                </button>
              );
            })}
          </div>
        )}

        {isGlobalSearching && (
          <div className="text-[10px] font-bold text-amber-300/90 px-1">
            {t('symbols.globalSearchBadge', { count: filteredSymbols.length })}
          </div>
        )}

        {/* High-Performance Progressive Symbol List */}
        <div
          onScroll={handleListScroll}
          className="max-h-72 overflow-y-auto space-y-1 pr-0.5"
        >
          {visibleSymbols.length === 0 ? (
            <div className="text-xs text-gray-500 text-center py-8">
              {t('symbols.empty')}
            </div>
          ) : (
            visibleSymbols.map((item) => {
              const rawPrice = marketPrices[item.symbol] || item.defaultPrice || '0.00';
              const isForex = item.category === 'Forex';
              const isSelected = item.symbol === selectedSymbol;
              return (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => {
                    onSelect?.(item);
                    onClose?.();
                  }}
                  className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl text-xs transition-colors ${
                    isSelected
                      ? 'bg-amber-500/15 border border-amber-500/40 text-amber-200 font-bold'
                      : 'hover:bg-gray-800/80 text-gray-200 border border-transparent'
                  }`}
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <span
                      className={`w-7 h-7 rounded-lg flex items-center justify-center text-[11px] font-bold shrink-0 ${
                        item.color || 'text-amber-400 bg-amber-500/10'
                      }`}
                    >
                      {item.icon || item.symbol.slice(0, 2)}
                    </span>
                    <span className="min-w-0 text-right">
                      <span dir="ltr" className="block font-mono text-xs font-extrabold truncate">
                        {item.symbol}
                      </span>
                      <span className="block text-[10px] text-gray-400 truncate">
                        {item.name || item.label}
                      </span>
                    </span>
                  </span>

                  <span className="flex items-center gap-2 shrink-0">
                    {(activeCategory === 'ALL' || isGlobalSearching) && item.category && (
                      <span className="hidden xs:inline-block text-[9px] px-1.5 py-0.5 rounded bg-gray-900 border border-gray-800 text-gray-400">
                        {translateDynamicLabel('symbols.categories', item.category)}
                      </span>
                    )}
                    <span dir="ltr" className="font-mono text-[11px] text-gray-300">
                      {isForex ? rawPrice : `$${rawPrice}`}
                    </span>
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </CenteredModal>
  );
}
