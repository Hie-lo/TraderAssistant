import React from 'react';
import { CandlestickChart, Zap, Bell, Settings, ChevronLeft } from 'lucide-react';
import { t } from '../locales';

const TAB_TO_PATH = {
  home: '/',
  journal: '/journal',
  calc: '/calculator',
  portfolio: '/portfolio',
  superchart: '/superchart',
  resilience: '/resilience',
  alerts: '/alerts',
  admin: '/admin',
};

export default function ToolsDrawer({
  isOpen,
  onClose,
  activeTab,
  currentPath,
  onNavigate,
  userRole,
}) {
  const resolvedPath = currentPath || TAB_TO_PATH[activeTab] || '/';

  const drawerItems = [
    {
      tab: 'superchart',
      path: '/superchart',
      label: t('toolsDrawer.superchart'),
      desc: t('toolsDrawer.superchartDesc'),
      Icon: CandlestickChart,
      accent: 'text-amber-300 bg-amber-500/15 border-amber-400/30',
    },
    {
      tab: 'resilience',
      path: '/resilience',
      label: t('toolsDrawer.resilience'),
      desc: t('toolsDrawer.resilienceDesc'),
      Icon: Zap,
      accent: 'text-yellow-300 bg-yellow-500/15 border-yellow-400/30',
    },
    {
      tab: 'alerts',
      path: '/alerts',
      label: t('toolsDrawer.alerts'),
      desc: t('toolsDrawer.alertsDesc'),
      Icon: Bell,
      accent: 'text-cyan-300 bg-cyan-500/15 border-cyan-400/30',
    },
    ...(userRole === 'ADMIN'
      ? [
          {
            tab: 'admin',
            path: '/admin',
            label: t('toolsDrawer.admin'),
            desc: t('toolsDrawer.adminDesc'),
            Icon: Settings,
            accent: 'text-indigo-300 bg-indigo-500/15 border-indigo-400/30',
          },
        ]
      : []),
  ];

  const handleSelectItem = (tab) => {
    onNavigate?.(tab);
    onClose?.();
  };

  return (
    <>
      {/* Dimmed Backdrop Overlay */}
      <div
        aria-hidden={!isOpen}
        onClick={onClose}
        className={`fixed inset-0 z-40 bg-black/65 backdrop-blur-[2px] transition-opacity duration-250 ${
          isOpen ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none'
        }`}
      />

      {/* Slide-Up Bottom Sheet Anchored Above BottomNav */}
      <div
        dir="rtl"
        role="dialog"
        aria-modal={isOpen}
        aria-label={t('toolsDrawer.title')}
        className="absolute bottom-full inset-x-0 z-50 overflow-hidden pointer-events-none px-2 sm:px-3"
      >
        <div
          className={`w-full max-w-md mx-auto bg-gray-900/95 backdrop-blur-xl border border-b-0 border-gray-700/90 rounded-t-3xl shadow-2xl shadow-black/80 transition-all duration-300 ease-out transform ${
            isOpen
              ? 'translate-y-0 opacity-100 pointer-events-auto'
              : 'translate-y-full opacity-0 pointer-events-none'
          }`}
        >
          {/* Sheet Handle & Header */}
          <div className="pt-2.5 pb-2 px-4 border-b border-gray-800/90">
            <div className="w-10 h-1 rounded-full bg-gray-700 mx-auto mb-2.5" />
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-xs sm:text-sm font-extrabold text-white">
                  {t('toolsDrawer.title')}
                </h3>
                <p className="text-[10px] text-gray-400 mt-0.5">
                  {t('toolsDrawer.subtitle')}
                </p>
              </div>
            </div>
          </div>

          {/* Drawer Action Items with Generous Mobile Hitboxes */}
          <div className="p-2.5 sm:p-3 space-y-2">
            {drawerItems.map(({ tab, path, label, desc, Icon, accent }) => {
              const isActive = resolvedPath === path || activeTab === tab;
              return (
                <button
                  key={tab}
                  type="button"
                  onClick={() => handleSelectItem(tab)}
                  className={`w-full min-h-[56px] flex items-center justify-between gap-3 px-3.5 py-3 rounded-2xl border transition-all active:scale-[0.99] text-right ${
                    isActive
                      ? 'bg-amber-500/15 border-amber-400/50 border-r-4 border-r-amber-400 text-amber-200 shadow-sm shadow-amber-500/10'
                      : 'bg-gray-950/80 border-gray-800/90 hover:border-gray-700 hover:bg-gray-900 text-gray-200'
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div
                      className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${
                        isActive ? 'text-amber-300 bg-amber-500/20 border-amber-400/50' : accent
                      }`}
                    >
                      <Icon size={18} />
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className={`text-xs sm:text-sm font-extrabold truncate ${isActive ? 'text-amber-300' : 'text-white'}`}>
                          {label}
                        </span>
                        {isActive && (
                          <span className="text-[9px] font-bold px-1.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-400/40 shrink-0">
                            {t('toolsDrawer.activeBadge')}
                          </span>
                        )}
                      </div>
                      <span className="block text-[10px] text-gray-400 truncate mt-0.5">
                        {desc}
                      </span>
                    </div>
                  </div>

                  <ChevronLeft
                    size={16}
                    className={`shrink-0 transition-transform ${
                      isActive ? 'text-amber-300' : 'text-gray-500'
                    }`}
                  />
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </>
  );
}
