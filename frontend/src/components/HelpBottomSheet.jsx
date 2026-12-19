import React, { useEffect } from 'react';
import { HelpCircle, Lock, Sparkles, Target, Compass, X } from 'lucide-react';
import { getAlertHelpEntry } from '../data/helpContent';

export default function HelpBottomSheet({
  isOpen,
  helpKey,
  onClose,
  isVipLocked = false,
  onUpgradeClick,
}) {
  const entry = getAlertHelpEntry(helpKey);
  const [entered, setEntered] = React.useState(false);

  useEffect(() => {
    if (!isOpen) {
      setEntered(false);
      return undefined;
    }
    const rafId = window.requestAnimationFrame(() => setEntered(true));
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        onClose?.();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      window.cancelAnimationFrame(rafId);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen || !entry) return null;

  return (
    <div
      className={`fixed inset-0 z-[10050] flex items-end sm:items-center justify-center bg-black/75 backdrop-blur-sm transition-opacity duration-200 ${
        entered ? 'opacity-100' : 'opacity-0'
      }`}
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={entry.title}
    >
      <div
        dir="rtl"
        onClick={(e) => e.stopPropagation()}
        className={`w-full max-w-md bg-gray-900/95 backdrop-blur-xl border border-gray-700/80 border-b-0 sm:border-b rounded-t-3xl sm:rounded-3xl p-4 sm:p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-2xl shadow-black/80 space-y-4 transition-all duration-200 ease-out transform ${
          entered ? 'translate-y-0 opacity-100' : 'translate-y-8 opacity-0'
        }`}
      >
        {/* Top Handle */}
        <div className="w-10 h-1 rounded-full bg-gray-700 mx-auto sm:hidden" />

        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-gray-800 pb-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-400/35 text-amber-300 flex items-center justify-center shrink-0">
              <HelpCircle size={18} />
            </span>
            <h3 className="text-sm sm:text-base font-extrabold text-white leading-snug">
              {entry.title}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="بستن راهنما"
            className="w-8 h-8 rounded-xl bg-gray-800/90 hover:bg-gray-700 text-gray-300 hover:text-white flex items-center justify-center shrink-0 transition-colors"
          >
            <X size={16} />
          </button>
        </div>

        {/* 3-Part Structured Concise Explanation */}
        <div className="space-y-2.5">
          <div className="bg-gray-950/80 border border-gray-800 rounded-2xl p-3 space-y-1">
            <div className="flex items-center gap-1.5 text-[11px] font-extrabold text-blue-300">
              <Compass size={13} />
              <span>این چیست؟</span>
            </div>
            <p className="text-xs text-gray-200 leading-relaxed">{entry.what}</p>
          </div>

          <div className="bg-gray-950/80 border border-gray-800 rounded-2xl p-3 space-y-1">
            <div className="flex items-center gap-1.5 text-[11px] font-extrabold text-amber-300">
              <Sparkles size={13} />
              <span>چرا مهم است؟</span>
            </div>
            <p className="text-xs text-gray-200 leading-relaxed">{entry.why}</p>
          </div>

          <div className="bg-gray-950/80 border border-gray-800 rounded-2xl p-3 space-y-1">
            <div className="flex items-center gap-1.5 text-[11px] font-extrabold text-emerald-300">
              <Target size={13} />
              <span>اقدام پیشنهادی</span>
            </div>
            <p className="text-xs text-gray-200 leading-relaxed">{entry.action}</p>
          </div>
        </div>

        {isVipLocked && (
          <div className="bg-amber-500/10 border border-amber-500/35 rounded-2xl p-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs text-amber-200 font-bold">
              <Lock size={14} className="text-amber-400 shrink-0" />
              <span>این قابلیت در نسخه ویژه (VIP) فعال می‌شود.</span>
            </div>
            {onUpgradeClick && (
              <button
                type="button"
                onClick={() => {
                  onClose?.();
                  onUpgradeClick();
                }}
                className="px-3 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-gray-950 text-[11px] font-extrabold shrink-0 transition-colors"
              >
                ارتقا VIP
              </button>
            )}
          </div>
        )}

        <button
          type="button"
          onClick={onClose}
          className="w-full py-2.5 rounded-xl bg-gray-800 hover:bg-gray-700 text-white text-xs font-extrabold transition-colors"
        >
          متوجه شدم
        </button>
      </div>
    </div>
  );
}
