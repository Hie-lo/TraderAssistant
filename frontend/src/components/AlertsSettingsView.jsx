import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowRight, Bell, BellOff, Clock, HelpCircle, RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import { t } from '../locales';
import HelpBottomSheet from './HelpBottomSheet';

const SESSION_ALERT_ITEMS = [
  {
    key: 'london_open',
    label: 'شروع سشن لندن (London Open)',
    subtitle: 'ارسال ۱۰ دقیقه قبل از ۰۸:۰۰ به وقت لندن (دوشنبه تا جمعه)',
  },
  {
    key: 'ny_open',
    label: 'شروع بازار نیویورک (NY Open)',
    subtitle: 'ارسال ۱۰ دقیقه قبل از ۰۹:۳۰ به وقت نیویورک (دوشنبه تا جمعه)',
  },
  {
    key: 'daily_close',
    label: 'کلوز کندل روزانه (Daily Close)',
    subtitle: 'ارسال ۱۰ دقیقه قبل از بسته شدن کندل روزانه (۰۰:۰۰ UTC)',
  },
  {
    key: 'weekly_close',
    label: 'کلوز کندل هفتگی (Weekly Close)',
    subtitle: 'ارسال ۱۰ دقیقه قبل از کلوز هفتگی یکشنبه‌ها (۰۰:۰۰ UTC)',
  },
];

const DEFAULT_SESSIONS = {
  london_open: false,
  ny_open: false,
  daily_close: false,
  weekly_close: false,
};

const formatLocalClock = (isoUtc) => {
  if (!isoUtc) return '—';
  const dt = new Date(isoUtc);
  if (Number.isNaN(dt.getTime())) return '—';
  try {
    return new Intl.DateTimeFormat(undefined, {
      hour: '2-digit',
      minute: '2-digit',
    }).format(dt);
  } catch {
    return dt.toTimeString().slice(0, 5);
  }
};

export default function AlertsSettingsView({ onBack }) {
  const [loading, setLoading] = useState(true);
  const [notificationsEnabled, setNotificationsEnabled] = useState(true);
  const [masterEnabled, setMasterEnabled] = useState(true);
  const [featuresAvailability, setFeaturesAvailability] = useState({});
  const [sessions, setSessions] = useState(DEFAULT_SESSIONS);
  const [nextRuns, setNextRuns] = useState({});
  const [pendingKeys, setPendingKeys] = useState({});
  const [toast, setToast] = useState(null);
  const [activeHelpKey, setActiveHelpKey] = useState(null);

  const patchQueueRef = useRef(Promise.resolve());
  const pendingKeysRef = useRef({});
  const mountedRef = useRef(true);
  const toastTimerRef = useRef(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
  }, []);

  const showToast = useCallback((type, msg) => {
    if (!mountedRef.current) return;
    setToast({ type, msg });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => {
      if (mountedRef.current) setToast(null);
    }, 3500);
  }, []);

  const loadPreferences = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.getAlertPreferences();
      if (!mountedRef.current) return;
      if (!pendingKeysRef.current.notifications_enabled) {
        setNotificationsEnabled(data?.notifications_enabled !== false);
      }
      if (typeof data?.master_enabled === 'boolean') {
        setMasterEnabled(data.master_enabled);
      }
      if (data?.features && typeof data.features === 'object') {
        setFeaturesAvailability(data.features);
      }
      setSessions((prev) => {
        const merged = { ...DEFAULT_SESSIONS, ...(data?.sessions || {}) };
        Object.keys(DEFAULT_SESSIONS).forEach((k) => {
          if (pendingKeysRef.current[`sessions.${k}`]) merged[k] = prev[k];
        });
        return merged;
      });
      setNextRuns(data?.next_runs || {});
    } catch (err) {
      if (!mountedRef.current) return;
      if (err?.code !== 'ACCOUNT_RESTRICTED' && !err?.isSessionExpired) {
        showToast('error', err?.message || t('alertsPage.loadError'));
      }
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    loadPreferences();
  }, [loadPreferences]);

  const handleToggle = (apiKey, currentVal, sessionKey = null) => {
    if (loading || pendingKeysRef.current[apiKey]) return;

    const nextVal = !currentVal;
    pendingKeysRef.current = { ...pendingKeysRef.current, [apiKey]: true };
    setPendingKeys((prev) => ({ ...prev, [apiKey]: true }));

    // Optimistic single-key update
    if (apiKey === 'notifications_enabled') {
      setNotificationsEnabled(nextVal);
    } else if (sessionKey) {
      setSessions((prev) => ({ ...prev, [sessionKey]: nextVal }));
    }

    // Serialize PATCH calls strictly in sequence to avoid racing optimistic toggles
    patchQueueRef.current = patchQueueRef.current
      .catch(() => {})
      .then(async () => {
        try {
          const updated = await api.patchAlertPreference(apiKey, nextVal);
          if (!mountedRef.current) return;
          if (typeof updated?.notifications_enabled === 'boolean') {
            if (apiKey === 'notifications_enabled' || !pendingKeysRef.current.notifications_enabled) {
              setNotificationsEnabled(updated.notifications_enabled);
            }
          }
          if (typeof updated?.master_enabled === 'boolean') {
            setMasterEnabled(updated.master_enabled);
          }
          if (updated?.features && typeof updated.features === 'object') {
            setFeaturesAvailability(updated.features);
          }
          if (updated?.sessions) {
            setSessions((prev) => {
              const merged = { ...DEFAULT_SESSIONS, ...updated.sessions };
              // Keep optimistic values for OTHER keys still waiting in the queue to prevent flicker
              Object.keys(DEFAULT_SESSIONS).forEach((k) => {
                const sKey = `sessions.${k}`;
                if (sKey !== apiKey && pendingKeysRef.current[sKey]) {
                  merged[k] = prev[k];
                }
              });
              return merged;
            });
          }
          if (updated?.next_runs) {
            setNextRuns(updated.next_runs);
          }
        } catch (err) {
          if (!mountedRef.current) return;
          // Roll back ONLY the failed key
          if (apiKey === 'notifications_enabled') {
            setNotificationsEnabled(currentVal);
          } else if (sessionKey) {
            setSessions((prev) => ({ ...prev, [sessionKey]: currentVal }));
          }
          if (err?.code !== 'ACCOUNT_RESTRICTED' && !err?.isSessionExpired) {
            showToast('error', err?.message || t('alertsPage.updateError'));
          }
        } finally {
          const nextPending = { ...pendingKeysRef.current };
          delete nextPending[apiKey];
          pendingKeysRef.current = nextPending;
          if (mountedRef.current) {
            setPendingKeys(nextPending);
          }
        }
      });
  };

  return (
    <div dir="rtl" className="p-3.5 sm:p-5 flex-1 min-h-0 overflow-y-auto overflow-x-hidden space-y-4 pb-6">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-gray-800 pb-3">
        <div className="flex items-center gap-2.5 min-w-0">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              aria-label="بازگشت"
              className="w-8 h-8 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-gray-300 flex items-center justify-center shrink-0"
            >
              <ArrowRight size={16} />
            </button>
          )}
          <div className="min-w-0">
            <h2 className="text-sm sm:text-base font-extrabold text-white flex items-center gap-1.5 truncate">
              <Bell size={16} className="text-amber-400 shrink-0" />
              <span>{t('alertsPage.title')}</span>
            </h2>
            <p className="text-[10px] sm:text-xs text-gray-400 truncate mt-0.5">
              {t('alertsPage.subtitle')}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={loadPreferences}
          disabled={loading}
          aria-label="به‌روزرسانی"
          className="p-2 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-800 text-gray-300 hover:text-amber-300 disabled:opacity-50 transition-colors shrink-0"
        >
          <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>

      {toast && (
        <div
          className={`text-xs px-3 py-2.5 rounded-xl border flex items-center justify-between gap-2 ${
            toast.type === 'error'
              ? 'bg-rose-500/10 border-rose-500/35 text-rose-300'
              : 'bg-emerald-500/10 border-emerald-500/35 text-emerald-300'
          }`}
        >
          <span>{toast.msg}</span>
          <button type="button" onClick={() => setToast(null)} className="px-1">✕</button>
        </div>
      )}

      {/* Master Telegram Notifications Toggle */}
      <div className="bg-gray-950/90 backdrop-blur-md border border-amber-500/30 rounded-2xl p-3.5 sm:p-4 flex items-center justify-between gap-3 shadow-lg shadow-black/30">
        <div className="flex items-center gap-3 min-w-0">
          <span
            className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${
              notificationsEnabled
                ? 'bg-amber-500/15 border-amber-400/40 text-amber-300'
                : 'bg-gray-900 border-gray-800 text-gray-500'
            }`}
          >
            {notificationsEnabled ? <Bell size={18} /> : <BellOff size={18} />}
          </span>
          <div className="min-w-0">
            <div className="text-xs sm:text-sm font-extrabold text-white">
              {t('alertsPage.masterToggle')}
            </div>
            <div className="text-[10px] sm:text-[11px] text-gray-400 mt-0.5">
              {notificationsEnabled
                ? t('alertsPage.masterEnabledHint')
                : t('alertsPage.masterDisabledHint')}
            </div>
          </div>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={notificationsEnabled}
          aria-label={t('alertsPage.masterToggle')}
          disabled={loading || Boolean(pendingKeys.notifications_enabled)}
          onClick={() => handleToggle('notifications_enabled', notificationsEnabled)}
          className={`w-12 h-7 rounded-full p-1 transition-colors shrink-0 flex items-center ${
            notificationsEnabled ? 'bg-amber-500 justify-start' : 'bg-gray-800 justify-end'
          } ${pendingKeys.notifications_enabled ? 'opacity-60' : ''}`}
        >
          <span className="w-5 h-5 rounded-full bg-white shadow transition-transform" />
        </button>
      </div>

      {!masterEnabled && !loading && (
        <div className="text-[11px] bg-rose-500/10 border border-rose-500/30 text-rose-200 rounded-xl px-3 py-2">
          سیستم یادآورها موقتاً توسط مدیریت متوقف شده است.
        </div>
      )}

      {!notificationsEnabled && masterEnabled && !loading && (
        <div className="text-[11px] bg-amber-500/10 border border-amber-500/25 text-amber-200 rounded-xl px-3 py-2">
          {t('alertsPage.masterPausedNotice')}
        </div>
      )}

      {/* Session & Candle Close Reminder Toggles */}
      <div className={`space-y-2.5 transition-opacity ${!notificationsEnabled || !masterEnabled ? 'opacity-65' : ''}`}>
        <div className="text-xs font-extrabold text-gray-300 px-1">
          {t('alertsPage.sessionsSectionTitle')}
        </div>

        {loading ? (
          <div className="space-y-2.5">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-20 rounded-2xl bg-gray-950/70 border border-gray-800 animate-pulse" />
            ))}
          </div>
        ) : (
          SESSION_ALERT_ITEMS.map((item) => {
            const apiKey = `sessions.${item.key}`;
            const featMeta = featuresAvailability[item.key];
            if (featMeta && featMeta.enabled === false) {
              return null;
            }
            const isVipLocked = Boolean(featMeta?.is_locked);
            const enabled = Boolean(sessions[item.key]);
            const isPending = Boolean(pendingKeys[apiKey]);
            const localClock = formatLocalClock(nextRuns[item.key]);

            return (
              <div
                key={item.key}
                className={`bg-gray-950/85 backdrop-blur-md border rounded-2xl p-3.5 transition-colors ${
                  enabled ? 'border-amber-500/35' : 'border-gray-800/90'
                }`}
              >
                <div className="flex items-start justify-between gap-2.5">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-xs sm:text-sm font-extrabold text-white">
                        {featMeta?.title || item.label}
                      </span>
                      {isVipLocked && (
                        <span className="text-[9px] px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-amber-300 font-bold">
                          🔒 VIP
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => setActiveHelpKey(item.key)}
                        aria-label={`راهنمای ${item.label}`}
                        className="w-6 h-6 rounded-full bg-gray-900 hover:bg-amber-500/15 border border-gray-700 hover:border-amber-400/50 text-gray-400 hover:text-amber-300 inline-flex items-center justify-center transition-colors shrink-0"
                      >
                        <HelpCircle size={13} />
                      </button>
                    </div>
                    <p className="text-[10px] sm:text-[11px] text-gray-400 leading-relaxed">
                      {featMeta?.lead_minutes
                        ? `ارسال ${featMeta.lead_minutes} دقیقه قبل از رویداد`
                        : item.subtitle}
                    </p>
                    <div className="inline-flex items-center gap-1.5 text-[10px] text-amber-300/90 bg-amber-500/10 border border-amber-500/20 px-2 py-0.5 rounded-lg mt-1">
                      <Clock size={11} className="shrink-0" />
                      <span>یادآور بعدی به ساعت شما:</span>
                      <bdi dir="ltr" className="font-mono font-bold text-white">
                        {localClock}
                      </bdi>
                    </div>
                  </div>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={enabled}
                    aria-label={item.label}
                    disabled={isPending || !masterEnabled || (isVipLocked && !enabled)}
                    onClick={() => handleToggle(apiKey, enabled, item.key)}
                    className={`w-12 h-7 rounded-full p-1 transition-colors shrink-0 flex items-center mt-0.5 ${
                      enabled ? 'bg-emerald-500 justify-start' : 'bg-gray-800 justify-end'
                    } ${isPending || !masterEnabled || (isVipLocked && !enabled) ? 'opacity-50' : ''}`}
                  >
                    <span className="w-5 h-5 rounded-full bg-white shadow transition-transform" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <HelpBottomSheet
        isOpen={Boolean(activeHelpKey)}
        helpKey={activeHelpKey}
        isVipLocked={Boolean(activeHelpKey && featuresAvailability[activeHelpKey]?.is_locked)}
        onClose={() => setActiveHelpKey(null)}
      />
    </div>
  );
}
