import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  Bell,
  ChevronDown,
  ChevronUp,
  Clock,
  Crown,
  FlaskConical,
  RefreshCw,
  RotateCcw,
  Users,
} from 'lucide-react';
import { api } from '../api/client';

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

export default function AdminAlertsManager() {
  const [configState, setConfigState] = useState(null);
  const [loading, setLoading] = useState(true);
  const [pendingOps, setPendingOps] = useState({});
  const [expandedEditors, setExpandedEditors] = useState({});
  const [draftTexts, setDraftTexts] = useState({});
  const [leadDrafts, setLeadDrafts] = useState({});
  const [toast, setToast] = useState(null);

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

  const syncDraftsFromPayload = useCallback((payload, syncTextEditors = false) => {
    const metaList = Array.isArray(payload?.feature_metadata) ? payload.feature_metadata : [];
    const nextLeads = {};
    metaList.forEach((item) => {
      nextLeads[item.key] = String(item.lead_minutes ?? 10);
    });
    setLeadDrafts(nextLeads);

    if (syncTextEditors) {
      const nextDrafts = {};
      metaList.forEach((item) => {
        nextDrafts[item.key] = {
          custom_message: item.custom_message || '',
          custom_help: item.custom_help || '',
        };
      });
      setDraftTexts(nextDrafts);
    }
  }, []);

  const loadConfig = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getAdminAlertsConfig();
      if (!mountedRef.current) return;
      setConfigState(res);
      syncDraftsFromPayload(res, true);
    } catch (err) {
      if (!mountedRef.current) return;
      showToast('error', err?.message || 'خطا در دریافت تنظیمات یادآورها');
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [showToast, syncDraftsFromPayload]);

  useEffect(() => {
    loadConfig();
  }, [loadConfig]);

  const setOpPending = (opKey, isPending) => {
    if (!mountedRef.current) return;
    setPendingOps((prev) => {
      const next = { ...prev };
      if (isPending) next[opKey] = true;
      else delete next[opKey];
      return next;
    });
  };

  const applyPatch = async (opKey, patchPayload, successMsg, syncTextEditors = false) => {
    if (pendingOps[opKey]) return;
    const prevSnapshot = configState;
    setOpPending(opKey, true);
    try {
      const res = await api.patchAdminAlertsConfig(patchPayload);
      if (!mountedRef.current) return;
      setConfigState(res);
      syncDraftsFromPayload(res, syncTextEditors);
      if (successMsg) showToast('success', successMsg);
    } catch (err) {
      if (!mountedRef.current) return;
      if (prevSnapshot) setConfigState(prevSnapshot);
      showToast('error', err?.message || 'خطا در ذخیره تنظیمات یادآور');
    } finally {
      setOpPending(opKey, false);
    }
  };

  const handleStepLeadMinutes = (featureKey, currentLead, delta) => {
    const nextLead = Math.max(1, Math.min(60, Number(currentLead || 10) + delta));
    if (nextLead === Number(currentLead)) return;
    setLeadDrafts((prev) => ({ ...prev, [featureKey]: String(nextLead) }));
    applyPatch(
      `lead_${featureKey}`,
      { features: { [featureKey]: { lead_minutes: nextLead } } },
      `زمان پیش‌اخطار روی ${nextLead} دقیقه تنظیم شد.`
    );
  };

  const handleCommitTypedLead = (featureKey, currentLead) => {
    const parsed = parseInt(leadDrafts[featureKey], 10);
    if (Number.isNaN(parsed) || parsed < 1 || parsed > 60) {
      setLeadDrafts((prev) => ({ ...prev, [featureKey]: String(currentLead ?? 10) }));
      showToast('error', 'مقدار دقیقه باید بین ۱ تا ۶۰ باشد.');
      return;
    }
    if (parsed === Number(currentLead)) return;
    applyPatch(
      `lead_${featureKey}`,
      { features: { [featureKey]: { lead_minutes: parsed } } },
      `زمان پیش‌اخطار روی ${parsed} دقیقه تنظیم شد.`
    );
  };

  const handleSaveCustomTexts = (featureKey) => {
    const draft = draftTexts[featureKey] || { custom_message: '', custom_help: '' };
    const cleanMsg = (draft.custom_message || '').trim();
    const cleanHelp = (draft.custom_help || '').trim();
    if (cleanMsg.length > 1500) {
      showToast('error', 'متن پیام سفارشی نباید بیشتر از ۱۵۰۰ کاراکتر باشد.');
      return;
    }
    if (cleanHelp.length >= 170) {
      showToast('error', 'متن راهنمای تلگرام باید کمتر از ۱۷۰ کاراکتر (UTF-16) باشد.');
      return;
    }
    applyPatch(
      `texts_${featureKey}`,
      {
        features: {
          [featureKey]: {
            custom_message: cleanMsg || null,
            custom_help: cleanHelp || null,
          },
        },
      },
      'متن پیام و راهنمای یادآور ذخیره شد.',
      true
    );
  };

  const handleResetTexts = (featureKey) => {
    applyPatch(
      `reset_${featureKey}`,
      {
        features: {
          [featureKey]: {
            custom_message: null,
            custom_help: null,
          },
        },
      },
      'متن پیام و راهنما به حالت پیش‌فرض بازگشت.',
      true
    );
  };

  const handleSendTest = async (featureKey) => {
    const opKey = `test_${featureKey}`;
    if (pendingOps[opKey]) return;
    setOpPending(opKey, true);
    try {
      const res = await api.sendAdminTestAlert(featureKey);
      if (!mountedRef.current) return;
      if (res?.enqueued) {
        showToast('success', 'پیام تست ادمین با موفقیت در صف ارسال تلگرام قرار گرفت.');
      } else {
        showToast('error', 'دیسپچر تلگرام فعال نیست یا توکن ربات تنظیم نشده است.');
      }
      if (res?.dispatcher) {
        setConfigState((prev) => (prev ? { ...prev, dispatcher: res.dispatcher } : prev));
      }
    } catch (err) {
      if (!mountedRef.current) return;
      showToast('error', err?.message || 'خطا در ارسال پیام تست');
    } finally {
      setOpPending(opKey, false);
    }
  };

  if (loading && !configState) {
    return (
      <div className="space-y-3">
        <div className="h-20 rounded-2xl bg-gray-950 border border-gray-800 animate-pulse" />
        <div className="h-36 rounded-2xl bg-gray-950 border border-gray-800 animate-pulse" />
      </div>
    );
  }

  const masterEnabled = Boolean(configState?.master_enabled ?? true);
  const featureList = Array.isArray(configState?.feature_metadata) ? configState.feature_metadata : [];
  const nextRuns = configState?.next_runs || {};
  const subscribers = configState?.subscribers || {};
  const dispatcher = configState?.dispatcher || {};

  return (
    <div dir="rtl" className="space-y-3.5">
      {toast && (
        <div
          className={`text-xs px-3 py-2.5 rounded-xl border flex items-center justify-between gap-2 ${
            toast.type === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/35 text-emerald-300'
              : 'bg-rose-500/10 border-rose-500/35 text-rose-300'
          }`}
        >
          <span>{toast.msg}</span>
          <button type="button" onClick={() => setToast(null)} className="px-1">✕</button>
        </div>
      )}

      {/* Global Kill-Switch + Dispatcher Health Card */}
      <div className="bg-gray-950/90 backdrop-blur-md border border-amber-500/30 rounded-2xl p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-400/35 text-amber-300 flex items-center justify-center shrink-0">
              <Bell size={18} />
            </span>
            <div className="min-w-0">
              <h3 className="text-xs sm:text-sm font-extrabold text-white">
                فعال‌سازی سراسری سیستم یادآورها
              </h3>
              <div className="flex flex-wrap items-center gap-2 mt-1 text-[10px]">
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border font-bold ${
                    dispatcher.running
                      ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                      : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                  }`}
                >
                  <Activity size={11} />
                  {dispatcher.running ? 'دیسپچر فعال' : 'دیسپچر متوقف'} (
                  <bdi dir="ltr" className="font-mono">
                    {dispatcher.workers_alive ?? 0}/{dispatcher.worker_count ?? 6} | Q:{dispatcher.queue_size ?? 0}
                  </bdi>
                  )
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={loadConfig}
              disabled={loading}
              aria-label="بروزرسانی تنظیمات یادآورها"
              className="p-2 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-gray-300"
            >
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            </button>
            <button
              type="button"
              role="switch"
              aria-checked={masterEnabled}
              disabled={Boolean(pendingOps.master)}
              onClick={() =>
                applyPatch(
                  'master',
                  { master_enabled: !masterEnabled },
                  !masterEnabled ? 'سیستم یادآورها سراسری فعال شد.' : 'سیستم یادآورها سراسری متوقف شد.'
                )
              }
              className={`w-12 h-7 rounded-full p-1 transition-colors flex items-center ${
                masterEnabled ? 'bg-amber-500 justify-start' : 'bg-gray-800 justify-end'
              } ${pendingOps.master ? 'opacity-60' : ''}`}
            >
              <span className="w-5 h-5 rounded-full bg-white shadow" />
            </button>
          </div>
        </div>
      </div>

      {/* Dynamic Feature Cards driven directly by backend FEATURE_REGISTRY */}
      <div className="space-y-3">
        {featureList.map((feat) => {
          const key = feat.key;
          const draft = draftTexts[key] || { custom_message: '', custom_help: '' };
          const helpLen = (draft.custom_help || '').trim().length;
          const msgLen = (draft.custom_message || '').trim().length;
          const isExpanded = Boolean(expandedEditors[key]);
          const localClock = formatLocalClock(nextRuns[key]);
          const subCount = subscribers[key] ?? 0;

          return (
            <div
              key={key}
              className={`bg-gray-950/85 backdrop-blur-md border rounded-2xl p-3.5 space-y-3 transition-colors ${
                feat.enabled && masterEnabled ? 'border-gray-800' : 'border-gray-800/60 opacity-80'
              }`}
            >
              {/* Card Header */}
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs sm:text-sm font-extrabold text-white">{feat.title}</span>
                    {feat.vip_only && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-amber-500/15 border border-amber-500/35 text-amber-300 font-bold">
                        🔒 فقط VIP
                      </span>
                    )}
                  </div>
                  <div className="text-[10px] text-gray-400">{feat.base_time_label}</div>
                  <div className="flex flex-wrap items-center gap-2 text-[10px]">
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-gray-900 border border-gray-800 text-cyan-300">
                      <Users size={11} />
                      مشترکین: <bdi dir="ltr" className="font-mono font-bold text-white">{subCount}</bdi>
                    </span>
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-gray-900 border border-gray-800 text-amber-300">
                      <Clock size={11} />
                      اجرای بعدی: <bdi dir="ltr" className="font-mono font-bold text-white">{localClock}</bdi>
                    </span>
                  </div>
                </div>

                {/* Feature Toggles */}
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={Boolean(pendingOps[`vip_${key}`])}
                    onClick={() =>
                      applyPatch(
                        `vip_${key}`,
                        { features: { [key]: { vip_only: !feat.vip_only } } },
                        !feat.vip_only ? `دسترسی «${feat.title}» محدود به VIP شد.` : `دسترسی «${feat.title}» همگانی شد.`
                      )
                    }
                    className={`px-2.5 py-1.5 rounded-xl border text-[10px] font-bold flex items-center gap-1 transition-colors ${
                      feat.vip_only
                        ? 'bg-amber-500/15 border-amber-400/50 text-amber-300'
                        : 'bg-gray-900 border-gray-700 text-gray-300 hover:border-gray-600'
                    }`}
                  >
                    <Crown size={12} />
                    <span>{feat.vip_only ? 'فقط VIP' : 'همگانی'}</span>
                  </button>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={Boolean(feat.enabled)}
                    aria-label={`فعال/غیرفعال ${feat.title}`}
                    disabled={Boolean(pendingOps[`en_${key}`])}
                    onClick={() =>
                      applyPatch(
                        `en_${key}`,
                        { features: { [key]: { enabled: !feat.enabled } } },
                        !feat.enabled ? `یادآور «${feat.title}» فعال شد.` : `یادآور «${feat.title}» غیرفعال شد.`
                      )
                    }
                    className={`w-11 h-6 rounded-full p-0.5 transition-colors flex items-center ${
                      feat.enabled ? 'bg-emerald-500 justify-start' : 'bg-gray-800 justify-end'
                    }`}
                  >
                    <span className="w-5 h-5 rounded-full bg-white shadow" />
                  </button>
                </div>
              </div>

              {/* Lead Minutes Stepper + Test Button + Collapsible Copy Trigger */}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-gray-800/80">
                <div className="flex items-center gap-1.5">
                  <span className="text-[10px] text-gray-400 font-bold">پیش‌اخطار (دقیقه):</span>
                  <button
                    type="button"
                    disabled={Boolean(pendingOps[`lead_${key}`]) || feat.lead_minutes <= 1}
                    onClick={() => handleStepLeadMinutes(key, feat.lead_minutes, -5)}
                    className="w-7 h-7 rounded-lg bg-gray-900 hover:bg-gray-800 border border-gray-700 text-xs font-bold text-white disabled:opacity-40"
                  >
                    −۵
                  </button>
                  <input
                    dir="ltr"
                    type="number"
                    min="1"
                    max="60"
                    value={leadDrafts[key] ?? String(feat.lead_minutes)}
                    onChange={(e) => setLeadDrafts((prev) => ({ ...prev, [key]: e.target.value }))}
                    onBlur={() => handleCommitTypedLead(key, feat.lead_minutes)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.currentTarget.blur();
                      }
                    }}
                    className="w-14 h-7 bg-gray-900 border border-gray-700 rounded-lg text-center text-xs font-mono font-bold text-white outline-none focus:border-amber-500"
                  />
                  <button
                    type="button"
                    disabled={Boolean(pendingOps[`lead_${key}`]) || feat.lead_minutes >= 60}
                    onClick={() => handleStepLeadMinutes(key, feat.lead_minutes, 5)}
                    className="w-7 h-7 rounded-lg bg-gray-900 hover:bg-gray-800 border border-gray-700 text-xs font-bold text-white disabled:opacity-40"
                  >
                    +۵
                  </button>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={Boolean(pendingOps[`test_${key}`])}
                    onClick={() => handleSendTest(key)}
                    className="px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[10px] font-bold flex items-center gap-1 disabled:opacity-50"
                  >
                    <FlaskConical size={12} />
                    <span>{pendingOps[`test_${key}`] ? 'در حال ارسال...' : '🧪 ارسال تست'}</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => setExpandedEditors((prev) => ({ ...prev, [key]: !prev[key] }))}
                    className="px-2.5 py-1.5 rounded-lg bg-gray-900 hover:bg-gray-800 border border-gray-700 text-gray-300 text-[10px] font-bold flex items-center gap-1"
                  >
                    <span>ویرایش متن‌ها</span>
                    {isExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                  </button>
                </div>
              </div>

              {/* Collapsible Custom Message & Help Editors */}
              {isExpanded && (
                <div className="space-y-2.5 pt-2 border-t border-gray-800/80">
                  <div>
                    <div className="flex items-center justify-between text-[10px] mb-1">
                      <span className="text-gray-300 font-bold">متن پیام سفارشی (اختیاری)</span>
                      <span className={`font-mono ${msgLen > 1500 ? 'text-rose-400' : 'text-gray-500'}`}>
                        {msgLen}/1500
                      </span>
                    </div>
                    <textarea
                      dir="rtl"
                      rows="3"
                      value={draft.custom_message}
                      onChange={(e) =>
                        setDraftTexts((prev) => ({
                          ...prev,
                          [key]: { ...(prev[key] || {}), custom_message: e.target.value },
                        }))
                      }
                      placeholder="خالی = استفاده از متن پیش‌فرض سیستم"
                      className="w-full bg-gray-900 border border-gray-700 focus:border-amber-500 rounded-xl p-2.5 text-xs text-white outline-none leading-relaxed"
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between text-[10px] mb-1">
                      <span className="text-gray-300 font-bold">متن راهنمای پاپ‌آپ (❓ تلگرام)</span>
                      <span className={`font-mono ${helpLen >= 170 ? 'text-rose-400 font-bold' : 'text-gray-500'}`}>
                        {helpLen}/169 UTF-16
                      </span>
                    </div>
                    <textarea
                      dir="rtl"
                      rows="2"
                      value={draft.custom_help}
                      onChange={(e) =>
                        setDraftTexts((prev) => ({
                          ...prev,
                          [key]: { ...(prev[key] || {}), custom_help: e.target.value },
                        }))
                      }
                      placeholder={feat.default_help}
                      className={`w-full bg-gray-900 border rounded-xl p-2.5 text-xs text-white outline-none leading-relaxed ${
                        helpLen >= 170 ? 'border-rose-500' : 'border-gray-700 focus:border-amber-500'
                      }`}
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={Boolean(pendingOps[`texts_${key}`]) || helpLen >= 170 || msgLen > 1500}
                      onClick={() => handleSaveCustomTexts(key)}
                      className="flex-1 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-50 text-gray-950 font-extrabold text-xs transition-colors"
                    >
                      {pendingOps[`texts_${key}`] ? 'در حال ذخیره...' : 'ذخیره متن‌های سفارشی'}
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(pendingOps[`reset_${key}`])}
                      onClick={() => handleResetTexts(key)}
                      className="px-3 py-2 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-gray-300 text-xs font-bold flex items-center gap-1"
                    >
                      <RotateCcw size={12} />
                      <span>بازگردانی به پیش‌فرض</span>
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
