import React from 'react';
import { BookOpen, Calculator, Home, LayoutGrid, PieChart } from 'lucide-react';
import ToolsDrawer from './ToolsDrawer';
import { t } from '../locales';

const TOOLS_TABS = new Set(['superchart', 'resilience', 'alerts', 'admin']);

export default function BottomNav({
  activeTab,
  onSelectTab,
  tradesCount = 0,
  userRole = 'USER',
  isToolsOpen = false,
  onToggleTools,
  onCloseTools,
}) {
  const isToolsActive = isToolsOpen || TOOLS_TABS.has(activeTab);

  const handleDirectTab = (tab) => {
    onCloseTools?.();
    onSelectTab?.(tab);
  };

  return (
    <div className="shrink-0 relative z-50">
      <ToolsDrawer
        isOpen={isToolsOpen}
        onClose={onCloseTools}
        activeTab={activeTab}
        onNavigate={(tab) => onSelectTab?.(tab)}
        userRole={userRole}
      />

      <nav
        aria-label="منوی ناوبری اصلی"
        className="relative z-50 bg-gray-950/95 backdrop-blur-md border-t border-gray-800/90 px-2 sm:px-4 py-1.5 pb-[max(0.375rem,env(safe-area-inset-bottom))]"
      >
        <div className="max-w-md mx-auto grid grid-cols-5 items-end">
          {/* 1. Far Right: Journal */}
          <button
            type="button"
            onClick={() => handleDirectTab('journal')}
            className={`min-h-[44px] flex flex-col items-center justify-center py-1 rounded-xl transition-all active:scale-95 relative ${
              activeTab === 'journal' ? 'text-blue-400' : 'text-gray-500 hover:text-gray-300'
            }`}
          >
            <div className="relative">
              <BookOpen size={18} />
              <span className="-top-1.5 -right-2.5 bg-gray-800 border border-gray-700 text-gray-300 text-[8px] font-mono px-1 rounded-full absolute">
                {tradesCount}
              </span>
            </div>
            <span className="text-[9px] sm:text-[10px] font-bold mt-1">{t('nav.journal')}</span>
          </button>

          {/* 2. Right of Home: Risk Calculator */}
          <button
            type="button"
            onClick={() => handleDirectTab('calc')}
            className={`min-h-[44px] flex flex-col items-center justify-center py-1 rounded-xl transition-all active:scale-95 ${
              activeTab === 'calc' ? 'text-blue-400' : 'text-gray-500 hover:text-gray-300'
            }`}
          >
            <Calculator size={18} />
            <span className="text-[9px] sm:text-[10px] font-bold mt-1">{t('nav.calculator')}</span>
          </button>

          {/* 3. Center Prominent: Home */}
          <div className="flex flex-col items-center justify-end py-1">
            <button
              type="button"
              onClick={() => handleDirectTab('home')}
              aria-label={t('nav.home')}
              className={`-mt-4 w-11 h-11 sm:w-12 sm:h-12 rounded-2xl flex items-center justify-center transition-all active:scale-95 border-4 border-gray-900 shadow-xl ${
                activeTab === 'home'
                  ? 'bg-gradient-to-tr from-blue-600 to-indigo-500 text-white shadow-blue-500/40 scale-105'
                  : 'bg-gray-800 hover:bg-gray-700 text-gray-300'
              }`}
            >
              <Home size={20} />
            </button>
            <span className={`text-[10px] sm:text-[11px] font-extrabold mt-1 ${activeTab === 'home' ? 'text-blue-400' : 'text-gray-400'}`}>
              {t('nav.home')}
            </span>
          </div>

          {/* 4. Left of Home: Tools Drawer Trigger */}
          <button
            type="button"
            onClick={onToggleTools}
            aria-expanded={isToolsOpen}
            className={`min-h-[44px] w-full flex flex-col items-center justify-center py-1 rounded-xl transition-all active:scale-95 ${
              isToolsActive ? 'text-amber-400' : 'text-gray-400 hover:text-amber-300'
            }`}
          >
            <div className="relative">
              <LayoutGrid
                size={18}
                className={`transition-transform duration-200 ${isToolsOpen ? 'rotate-45 text-amber-300' : ''}`}
              />
              {TOOLS_TABS.has(activeTab) && !isToolsOpen && (
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 -top-0.5 -right-1 absolute" />
              )}
            </div>
            <span className="text-[9px] sm:text-[10px] font-bold mt-1">{t('nav.tools')}</span>
          </button>

          {/* 5. Far Left: Portfolio */}
          <button
            type="button"
            onClick={() => handleDirectTab('portfolio')}
            className={`min-h-[44px] flex flex-col items-center justify-center py-1 rounded-xl transition-all active:scale-95 ${
              activeTab === 'portfolio' ? 'text-blue-400' : 'text-gray-500 hover:text-gray-300'
            }`}
          >
            <PieChart size={18} />
            <span className="text-[9px] sm:text-[10px] font-bold mt-1">{t('nav.portfolio')}</span>
          </button>
        </div>
      </nav>
    </div>
  );
}
