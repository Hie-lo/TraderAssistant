import React, { useEffect, useState } from 'react';
import { getInitData } from '../api/client';
import { t } from '../locales';

const MAX_RETRY_SECONDS = 5;
const RETRY_INTERVAL_MS = 1000;

export default function TelegramAuthGuard({ children }) {
  const [authStatus, setAuthStatus] = useState(() => (getInitData() ? 'ready' : 'checking'));

  useEffect(() => {
    if (authStatus !== 'checking') return undefined;

    let attempts = 0;
    const timer = window.setInterval(() => {
      attempts += 1;
      if (getInitData()) {
        window.clearInterval(timer);
        setAuthStatus('ready');
        return;
      }
      if (attempts >= MAX_RETRY_SECONDS) {
        window.clearInterval(timer);
        setAuthStatus('failed');
      }
    }, RETRY_INTERVAL_MS);

    return () => window.clearInterval(timer);
  }, [authStatus]);

  if (authStatus === 'ready') {
    return children;
  }

  if (authStatus === 'checking') {
    return (
      <div
        dir="rtl"
        className="min-h-screen w-full bg-slate-950 text-gray-100 flex flex-col items-center justify-center p-6 text-center"
      >
        <div className="w-12 h-12 rounded-full border-4 border-blue-500/25 border-t-blue-400 animate-spin mb-5" />
        <h2 className="text-base sm:text-lg font-extrabold text-white mb-2">
          {t('authGuard.connecting')}
        </h2>
        <p className="text-xs sm:text-sm text-gray-400 max-w-xs leading-relaxed">
          {t('authGuard.connectingSub')}
        </p>
      </div>
    );
  }

  const handleHardReload = () => {
    try {
      window.location.reload(true);
    } catch {
      window.location.reload();
    }
  };

  return (
    <div
      dir="rtl"
      className="min-h-screen w-full bg-slate-950 text-gray-100 flex items-center justify-center p-4 sm:p-6"
    >
      <div className="w-full max-w-md rounded-3xl border border-rose-500/40 bg-gray-900/95 p-6 shadow-2xl shadow-rose-500/10 space-y-4 text-right">
        <div className="flex items-center gap-3 border-b border-gray-800 pb-3">
          <div className="w-11 h-11 rounded-2xl bg-rose-500/15 border border-rose-500/35 flex items-center justify-center text-2xl shrink-0">
            ⚠️
          </div>
          <h1 className="text-base sm:text-lg font-extrabold text-rose-300">
            {t('authGuard.failedTitle')}
          </h1>
        </div>

        <div className="space-y-2.5 text-xs sm:text-sm text-gray-200 leading-relaxed">
          <p>{t('authGuard.failedIntro')}</p>
          <ul className="space-y-1.5 bg-gray-950/80 border border-gray-800 rounded-2xl p-3.5 text-gray-300">
            <li>{t('authGuard.failedReason1')}</li>
            <li>{t('authGuard.failedReason2')}</li>
          </ul>
          <p className="text-amber-300/95 font-medium pt-1">
            {t('authGuard.failedAction')}
          </p>
        </div>

        <button
          type="button"
          onClick={handleHardReload}
          className="w-full py-3 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:brightness-110 text-white font-bold text-xs sm:text-sm transition-all shadow-lg shadow-blue-500/20"
        >
          {t('authGuard.retryButton')}
        </button>
      </div>
    </div>
  );
}
