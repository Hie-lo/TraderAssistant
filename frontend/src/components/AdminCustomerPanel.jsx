import React, { useState, useEffect } from 'react';
import { api } from '../api/client';
import { t } from '../locales';
import AdminAlertsManager from './AdminAlertsManager';

const formatDateFa = (iso) => {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleDateString('fa-IR');
  } catch {
    return iso.slice(0, 10);
  }
};

export default function AdminCustomerPanel({
  channelTemplate,
  setChannelTemplate,
  channelIdInput,
  setChannelIdInput,
  isLoadingTemplate,
  isSavingTemplate,
  templateFeedback,
  onSaveTemplate,
  onBroadcastUpdated,
}) {
  const [subTab, setSubTab] = useState('payments'); // 'payments' | 'users' | 'broadcast' | 'settings'
  const [broadcastMode, setBroadcastMode] = useState('app'); // 'app' | 'bot'
  const [broadcastText, setBroadcastText] = useState('');
  const [sendingBroadcast, setSendingBroadcast] = useState(false);

  const [payments, setPayments] = useState([]);
  const [paymentFilter, setPaymentFilter] = useState('PENDING');
  const [loadingPayments, setLoadingPayments] = useState(false);
  const [receiptZoomUrl, setReceiptZoomUrl] = useState(null);

  const [users, setUsers] = useState([]);
  const [userSearch, setUserSearch] = useState('');
  const [loadingUsers, setLoadingUsers] = useState(false);
  const [editingVipUser, setEditingVipUser] = useState(null);
  const [vipDaysInput, setVipDaysInput] = useState('30');
  const [vipExactDateInput, setVipExactDateInput] = useState('');
  const [addTokenAmount, setAddTokenAmount] = useState('30');
  const [addingTokens, setAddingTokens] = useState(false);
  const [backtestQuotaInput, setBacktestQuotaInput] = useState('3');
  const [savingBacktestQuota, setSavingBacktestQuota] = useState(false);

  const [cardNumber, setCardNumber] = useState('');
  const [cardName, setCardName] = useState('');
  const [price1m, setPrice1m] = useState('290000');
  const [price3m, setPrice3m] = useState('750000');
  const [price6m, setPrice6m] = useState('1350000');
  const [aiDailyFreeLimit, setAiDailyFreeLimit] = useState('3');
  const [vipBundleTokens, setVipBundleTokens] = useState('30');
  const [backtestTokenUnitPrice, setBacktestTokenUnitPrice] = useState('5000');
  const [vipBacktestTokensBonus, setVipBacktestTokensBonus] = useState('30');
  const [savingAiSettings, setSavingAiSettings] = useState(false);
  const [tokenPlans, setTokenPlans] = useState([]);
  const [savingTokenPlans, setSavingTokenPlans] = useState(false);
  const [adminToast, setAdminToast] = useState(null);

  const loadPayments = async (filterVal = paymentFilter) => {
    setLoadingPayments(true);
    try {
      const list = await api.getAdminPayments(filterVal);
      setPayments(Array.isArray(list) ? list : []);
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message });
    } finally {
      setLoadingPayments(false);
    }
  };

  const loadUsers = async () => {
    setLoadingUsers(true);
    try {
      const list = await api.getAdminUsers();
      setUsers(Array.isArray(list) ? list : []);
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message });
    } finally {
      setLoadingUsers(false);
    }
  };

  const loadVipConfig = async () => {
    try {
      const [res, aiCfg, plansList] = await Promise.all([
        api.getVipPlans(),
        api.getAiSettings().catch(() => null),
        api.getAdminTokenPlans().catch(() => []),
      ]);
      setCardNumber(res.adminCardNumber || '');
      setCardName(res.adminCardName || '');
      const prices = res.vipPrices || {};
      setPrice1m(String(prices['1'] ?? prices[1] ?? 290000));
      setPrice3m(String(prices['3'] ?? prices[3] ?? 750000));
      setPrice6m(String(prices['6'] ?? prices[6] ?? 1350000));
      if (aiCfg) {
        setAiDailyFreeLimit(String(aiCfg.aiDailyFreeLimit ?? 3));
        setVipBundleTokens(String(aiCfg.vipBundleTokens ?? 30));
        setBacktestTokenUnitPrice(String(aiCfg.backtestTokenUnitPrice ?? res.backtestTokenUnitPrice ?? 5000));
        setVipBacktestTokensBonus(String(aiCfg.vipBacktestTokensBonus ?? res.vipBacktestTokensBonus ?? 30));
      } else {
        setBacktestTokenUnitPrice(String(res.backtestTokenUnitPrice ?? 5000));
        setVipBacktestTokensBonus(String(res.vipBacktestTokensBonus ?? 30));
      }
      if (Array.isArray(plansList) && plansList.length > 0) {
        setTokenPlans(plansList.map((p) => ({ ...p, price: String(p.price) })));
      }
    } catch (err) {
      console.warn('Failed to load VIP config:', err);
    }
  };

  useEffect(() => {
    if (subTab === 'payments') loadPayments(paymentFilter);
    else if (subTab === 'users') loadUsers();
    else if (subTab === 'settings') loadVipConfig();
  }, [subTab, paymentFilter]);

  const closeReceiptModal = () => {
    setReceiptZoomUrl((prev) => {
      if (prev && prev.startsWith('blob:')) {
        URL.revokeObjectURL(prev);
      }
      return null;
    });
  };

  const handleViewReceipt = async (receiptUrl) => {
    if (!receiptUrl) return;
    try {
      const objectUrl = receiptUrl.startsWith('/api/')
        ? await api.fetchAuthorizedBlobUrl(receiptUrl)
        : receiptUrl;
      setReceiptZoomUrl(objectUrl);
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message || 'خطا در دریافت تصویر فیش' });
    }
  };

  const handlePaymentDecision = async (paymentId, approve) => {
    setAdminToast(null);
    try {
      if (approve) {
        const res = await api.approveAdminPayment(paymentId);
        const tokenParts = [];
        if (res?.creditedAiTokens) tokenParts.push(`+${res.creditedAiTokens} توکن AI`);
        if (res?.creditedBacktestTokens) tokenParts.push(`+${res.creditedBacktestTokens} توکن بک‌تست`);
        const tokenNote = tokenParts.length > 0 ? ` (${tokenParts.join(' و ')})` : '';
        const msg =
          res?.paymentType === 'PAYMENT_TYPE_AI_TOKENS'
            ? `فیش #${paymentId} تأیید و ${res.creditedAiTokens || 0} توکن AI به حساب کاربر اضافه شد.`
            : res?.paymentType === 'PAYMENT_TYPE_BACKTEST_TOKENS'
            ? `فیش #${paymentId} تأیید و ${res.creditedBacktestTokens || 0} توکن بک‌تست به حساب کاربر اضافه شد.`
            : `فیش #${paymentId} تأیید و اشتراک VIP کاربر فعال شد${tokenNote}.`;
        setAdminToast({ type: 'success', msg });
      } else {
        await api.rejectAdminPayment(paymentId);
        setAdminToast({ type: 'success', msg: `فیش #${paymentId} رد شد.` });
      }
      loadPayments(paymentFilter);
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message });
    }
  };

  const handleBanToggle = async (u) => {
    const nextStatus = u.status === 'BANNED' ? 'ACTIVE' : 'BANNED';
    setAdminToast(null);
    try {
      await api.updateAdminUserStatus(u.id, {
        status: nextStatus,
        banReason: nextStatus === 'BANNED' ? 'مسدودسازی توسط مدیر سیستم' : null,
      });
      setUsers((prev) => prev.map((row) => (row.id === u.id ? { ...row, status: nextStatus } : row)));
      setAdminToast({ type: 'success', msg: `وضعیت کاربر ${u.firstName} به ${nextStatus} تغییر یافت.` });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message });
    }
  };

  const handleManualVipSubmit = async (action, extra = {}) => {
    if (!editingVipUser) return;
    setAdminToast(null);
    try {
      const res = await api.manualEditUserVip(editingVipUser.id, {
        action,
        days: extra.days ?? (parseInt(vipDaysInput, 10) || 0),
        exactDate: extra.exactDate ?? vipExactDateInput,
        role: extra.role,
      });
      setUsers((prev) =>
        prev.map((row) =>
          row.id === editingVipUser.id
            ? {
                ...row,
                role: res.role,
                subscriptionEndDate: res.subscriptionEndDate,
                premiumAiTokens: res.premiumAiTokens ?? row.premiumAiTokens,
              }
            : row
        )
      );
      setEditingVipUser((prev) =>
        prev
          ? {
              ...prev,
              role: res.role,
              subscriptionEndDate: res.subscriptionEndDate,
              premiumAiTokens: res.premiumAiTokens ?? prev.premiumAiTokens,
            }
          : null
      );
      setAdminToast({ type: 'success', msg: `اشتراک VIP کاربر ${editingVipUser.firstName} به‌روزرسانی شد.` });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message });
    }
  };

  const handleManualAddTokens = async () => {
    if (!editingVipUser || addingTokens) return;
    const amt = parseInt(addTokenAmount, 10);
    if (!(amt > 0)) {
      setAdminToast({ type: 'error', msg: 'تعداد توکن باید بزرگتر از صفر باشد.' });
      return;
    }
    setAddingTokens(true);
    setAdminToast(null);
    try {
      const res = await api.addAdminUserTokens(editingVipUser.id, amt);
      setUsers((prev) =>
        prev.map((row) =>
          row.id === editingVipUser.id ? { ...row, premiumAiTokens: res.premiumAiTokens } : row
        )
      );
      setEditingVipUser((prev) =>
        prev ? { ...prev, premiumAiTokens: res.premiumAiTokens } : null
      );
      setAdminToast({
        type: 'success',
        msg: `${amt} توکن پرمیوم به حساب ${editingVipUser.firstName} اضافه شد (موجودی: ${res.premiumAiTokens}).`,
      });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message || 'خطا در افزودن توکن' });
    } finally {
      setAddingTokens(false);
    }
  };

  const handleSetBacktestQuota = async () => {
    if (!editingVipUser || savingBacktestQuota) return;
    const quota = parseInt(backtestQuotaInput, 10);
    if (!Number.isFinite(quota) || quota < 0) {
      setAdminToast({ type: 'error', msg: 'سهمیه بک‌تست باید عدد صحیح غیرمنفی باشد.' });
      return;
    }
    setSavingBacktestQuota(true);
    setAdminToast(null);
    try {
      const res = await api.addAdminUserTokens(editingVipUser.id, { dailyFreeBacktests: quota });
      setUsers((prev) =>
        prev.map((row) =>
          row.id === editingVipUser.id
            ? { ...row, dailyFreeBacktests: res.dailyFreeBacktests }
            : row
        )
      );
      setEditingVipUser((prev) =>
        prev ? { ...prev, dailyFreeBacktests: res.dailyFreeBacktests } : null
      );
      setAdminToast({
        type: 'success',
        msg: `سهمیه بک‌تست روزانه ${editingVipUser.firstName} روی ${res.dailyFreeBacktests} تنظیم شد.`,
      });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message || 'خطا در تنظیم سهمیه بک‌تست' });
    } finally {
      setSavingBacktestQuota(false);
    }
  };

  const handleSendBroadcast = async (clearInApp = false) => {
    const clean = clearInApp ? '' : broadcastText.trim();
    if (!clearInApp && !clean) {
      setAdminToast({ type: 'error', msg: 'لطفاً متن پیام همگانی را وارد کنید.' });
      return;
    }
    setSendingBroadcast(true);
    setAdminToast(null);
    try {
      if (broadcastMode === 'app') {
        const res = await api.sendAppBroadcast(clean);
        onBroadcastUpdated?.(res.broadcast || null);
        setAdminToast({
          type: 'success',
          msg: clearInApp ? 'پیام درون‌برنامه‌ای غیرفعال شد.' : 'پیام درون‌برنامه‌ای برای همه کاربران منتشر شد!',
        });
        if (!clearInApp) setBroadcastText('');
      } else {
        const res = await api.sendBotBroadcast(clean);
        setAdminToast({
          type: 'success',
          msg: `پیام به ربات تلگرام ارسال شد (${res.sent ?? 0} موفق از ${res.total ?? 0} کاربر).`,
        });
        setBroadcastText('');
      }
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message || 'خطا در ارسال پیام همگانی' });
    } finally {
      setSendingBroadcast(false);
    }
  };

  const handleSaveTokenPlans = async () => {
    if (savingTokenPlans || tokenPlans.length === 0) return;
    setSavingTokenPlans(true);
    setAdminToast(null);
    try {
      const payload = tokenPlans.map((p) => ({
        id: String(p.id),
        tokens: Math.max(1, parseInt(p.tokens, 10) || 1),
        price: Math.max(1000, parseInt(p.price, 10) || 1000),
        label: String(p.label || '').trim() || `بسته ${p.tokens} توکن AI`,
        isActive: p.isActive !== false,
      }));
      const res = await api.updateAdminTokenPlans(payload);
      if (Array.isArray(res.plans)) {
        setTokenPlans(res.plans.map((p) => ({ ...p, price: String(p.price) })));
      }
      setAdminToast({ type: 'success', msg: 'قیمت و مشخصات بسته‌های توکن در پایگاه‌داده ذخیره شد!' });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message || 'خطا در ذخیره تعرفه بسته‌های توکن' });
    } finally {
      setSavingTokenPlans(false);
    }
  };

  const handleSaveVipPricing = async () => {
    setAdminToast(null);
    try {
      await api.updateVipSettings({
        adminCardNumber: cardNumber,
        adminCardName: cardName,
        vipPrices: {
          '1': Number(price1m) || 290000,
          '3': Number(price3m) || 750000,
          '6': Number(price6m) || 1350000,
        },
      });
      setAdminToast({ type: 'success', msg: 'اطلاعات کارت بانکی و تعرفه‌های VIP ذخیره شدند.' });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message });
    }
  };

  const handleSaveAiSettings = async () => {
    setAdminToast(null);
    setSavingAiSettings(true);
    try {
      const res = await api.updateAiSettings({
        aiDailyFreeLimit: Math.max(0, parseInt(aiDailyFreeLimit, 10) || 0),
        vipBundleTokens: Math.max(0, parseInt(vipBundleTokens, 10) || 0),
        backtestTokenUnitPrice: Math.max(100, parseInt(backtestTokenUnitPrice, 10) || 5000),
        vipBacktestTokensBonus: Math.max(0, parseInt(vipBacktestTokensBonus, 10) || 0),
      });
      setAiDailyFreeLimit(String(res.aiDailyFreeLimit));
      setVipBundleTokens(String(res.vipBundleTokens));
      if (res.backtestTokenUnitPrice !== undefined) {
        setBacktestTokenUnitPrice(String(res.backtestTokenUnitPrice));
      }
      if (res.vipBacktestTokensBonus !== undefined) {
        setVipBacktestTokensBonus(String(res.vipBacktestTokensBonus));
      }
      setAdminToast({ type: 'success', msg: 'تنظیمات سهمیه رایگان، قیمت توکن بک‌تست و هدیه VIP ذخیره شد.' });
    } catch (err) {
      setAdminToast({ type: 'error', msg: err.message || 'خطا در ذخیره تنظیمات هوش مصنوعی' });
    } finally {
      setSavingAiSettings(false);
    }
  };

  const filteredUsers = users.filter((u) => {
    const q = userSearch.trim().toLowerCase();
    if (!q) return true;
    return (
      String(u.id).includes(q) ||
      (u.firstName || '').toLowerCase().includes(q) ||
      (u.username || '').toLowerCase().includes(q)
    );
  });

  return (
    <div className="p-3.5 sm:p-5 flex-1 min-h-0 overflow-y-auto overflow-x-hidden space-y-4 pb-6">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-800 pb-3">
        <div>
          <h2 className="text-sm sm:text-base font-extrabold text-white flex items-center gap-2">
            🛡️ پنل مدیریت مشتریان و انتشار
          </h2>
          <span className="text-[10px] sm:text-xs text-gray-400">تأیید پرداخت‌های VIP، مدیریت کاربران و قالب کانال</span>
        </div>
        <span className="bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 px-2.5 py-1 rounded-xl text-[10px] sm:text-xs font-mono font-bold">
          ADMIN
        </span>
      </div>

      {/* Admin Sub-Navigation */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-1.5 bg-gray-950 p-1 rounded-xl border border-gray-800">
        {[
          { id: 'payments', label: '💳 فیش‌های VIP' },
          { id: 'users', label: '👥 کاربران' },
          { id: 'alerts', label: '🔔 مدیریت یادآورها' },
          { id: 'broadcast', label: '📢 پیام همگانی' },
          { id: 'settings', label: '⚙️ قالب و تعرفه' },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => { setSubTab(tab.id); setAdminToast(null); }}
            className={`py-2 rounded-lg text-[11px] sm:text-xs font-bold transition-all ${
              subTab === tab.id
                ? 'bg-indigo-600 text-white shadow'
                : 'text-gray-400 hover:text-gray-200'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {adminToast && (
        <div className={`text-xs px-3 py-2.5 rounded-xl border flex items-center justify-between gap-2 ${
          adminToast.type === 'success'
            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
            : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
        }`}>
          <span>{adminToast.msg}</span>
          <button type="button" onClick={() => setAdminToast(null)} className="px-1">✕</button>
        </div>
      )}

      {/* ==================== SUB-TAB 1: PENDING PAYMENTS ==================== */}
      {subTab === 'payments' && (
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-bold text-gray-300">لیست فیش‌های واریزی</span>
            <div className="flex bg-gray-950 p-0.5 rounded-lg border border-gray-800 text-[10px]">
              {['PENDING', 'ALL'].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setPaymentFilter(st)}
                  className={`px-2.5 py-1 rounded-md font-bold ${
                    paymentFilter === st ? 'bg-indigo-600 text-white' : 'text-gray-400'
                  }`}
                >
                  {st === 'PENDING' ? 'در انتظار' : 'همه'}
                </button>
              ))}
            </div>
          </div>

          {loadingPayments ? (
            <div className="text-center text-xs text-gray-500 py-6">در حال بارگذاری...</div>
          ) : payments.length === 0 ? (
            <div className="bg-gray-950/70 border border-dashed border-gray-800 rounded-xl p-6 text-center text-xs text-gray-500">
              فیش واریزی در این بخش وجود ندارد.
            </div>
          ) : (
            <div className="space-y-2.5">
              {payments.map((p) => (
                <div key={p.id} className="bg-gray-950 border border-gray-800 rounded-xl p-3 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs font-bold text-white flex items-center gap-1.5">
                        <span>{p.firstName}</span>
                        {p.username && <span className="text-[10px] text-gray-400 font-mono">@{p.username}</span>}
                        <span className={`text-[10px] px-1.5 py-0.5 rounded font-bold ${
                          p.paymentType === 'PAYMENT_TYPE_AI_TOKENS'
                            ? 'bg-violet-500/15 text-violet-300'
                            : p.paymentType === 'PAYMENT_TYPE_BACKTEST_TOKENS'
                            ? 'bg-cyan-500/15 text-cyan-300'
                            : 'bg-amber-500/15 text-amber-300'
                        }`}>
                          {p.paymentType === 'PAYMENT_TYPE_AI_TOKENS'
                            ? `🪙 بسته ${p.tokenAmount} توکن AI`
                            : p.paymentType === 'PAYMENT_TYPE_BACKTEST_TOKENS'
                            ? `🧪 خرید ${p.tokenAmount} توکن بک‌تست${p.computedTotalPrice ? ` (${Number(p.computedTotalPrice).toLocaleString('fa-IR')} تومان)` : ''}`
                            : `👑 پلن ${p.planDuration} ماهه${p.tokenAmount ? ` + ${p.tokenAmount} توکن` : ''}`}
                        </span>
                      </div>
                      <span className="text-[10px] text-gray-500 font-mono block mt-0.5">
                        ID: {p.userId} • {p.createdAt}
                      </span>
                    </div>
                    <span className={`text-[10px] px-2 py-0.5 rounded font-bold ${
                      p.status === 'APPROVED'
                        ? 'bg-emerald-500/15 text-emerald-400'
                        : p.status === 'REJECTED'
                        ? 'bg-rose-500/15 text-rose-400'
                        : 'bg-amber-500/15 text-amber-300'
                    }`}>
                      {p.status}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <button
                      type="button"
                      onClick={() => handleViewReceipt(p.receiptImageUrl)}
                      className="px-2.5 py-1.5 rounded-lg bg-gray-900 hover:bg-gray-800 border border-gray-700 text-[11px] text-blue-300 font-bold"
                    >
                      🖼️ مشاهده فیش
                    </button>
                    {p.status === 'PENDING' && (
                      <>
                        <button
                          type="button"
                          onClick={() => handlePaymentDecision(p.id, true)}
                          className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-bold"
                        >
                          ✓ تأیید و VIP
                        </button>
                        <button
                          type="button"
                          onClick={() => handlePaymentDecision(p.id, false)}
                          className="px-3 py-1.5 rounded-lg bg-rose-600/20 hover:bg-rose-600/35 border border-rose-500/30 text-rose-300 text-[11px] font-bold"
                        >
                          ✕ رد فیش
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {receiptZoomUrl && (
            <div
              onClick={closeReceiptModal}
              className="fixed inset-0 z-50 bg-black/85 flex items-center justify-center p-4"
            >
              <div onClick={(e) => e.stopPropagation()} className="max-w-md w-full bg-gray-900 border border-gray-700 rounded-2xl p-3 space-y-2">
                <div className="flex justify-between items-center text-xs font-bold text-white">
                  <span>تصویر فیش واریزی</span>
                  <button type="button" onClick={closeReceiptModal} className="px-2 py-0.5 bg-gray-800 rounded">✕</button>
                </div>
                <img src={receiptZoomUrl} alt="Payment Receipt" className="w-full max-h-[70vh] object-contain rounded-xl bg-black" />
              </div>
            </div>
          )}
        </div>
      )}

      {/* ==================== SUB-TAB 2: USER DIRECTORY & MANUAL VIP EDIT ==================== */}
      {subTab === 'users' && (
        <div className="space-y-3">
          <input
            type="text"
            value={userSearch}
            onChange={(e) => setUserSearch(e.target.value)}
            placeholder="جستجو بر اساس نام، یوزرنیم یا آیدی عددی..."
            className="w-full bg-gray-950 border border-gray-800 focus:border-indigo-500 rounded-xl px-3 py-2 text-xs text-white outline-none"
          />

          {loadingUsers ? (
            <div className="text-center text-xs text-gray-500 py-6">در حال بارگذاری کاربران...</div>
          ) : (
            <div className="space-y-2">
              {filteredUsers.map((u) => (
                <div key={u.id} className="bg-gray-950 border border-gray-800 rounded-xl p-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-white flex flex-wrap items-center gap-1.5">
                        <span>{u.firstName}</span>
                        {u.username && <span className="text-[10px] font-mono text-gray-400">@{u.username}</span>}
                        <span className={`text-[10px] font-mono px-1.5 py-0.5 rounded font-bold ${
                          u.role === 'ADMIN'
                            ? 'bg-indigo-500/20 text-indigo-300'
                            : u.role === 'VIP'
                            ? 'bg-amber-500/20 text-amber-300'
                            : 'bg-gray-800 text-gray-400'
                        }`}>
                          {u.role}
                        </span>
                        {u.status === 'BANNED' && (
                          <span className="text-[10px] bg-rose-500/20 text-rose-400 px-1.5 py-0.5 rounded">{t('admin.bannedBadge')}</span>
                        )}
                      </div>
                      <span className="text-[10px] text-gray-500 font-mono block mt-0.5">
                        ID: {u.id} • معاملات: {u.tradesCount} • انقضا VIP: {formatDateFa(u.subscriptionEndDate)}
                      </span>
                      <span className="text-[10px] text-violet-300/90 font-mono block mt-0.5">
                        AI روزانه: {u.dailyFreeAiTokens ?? 3} • AI پرمیوم: {u.premiumAiTokens ?? 0} • بک‌تست روزانه: {u.dailyFreeBacktests ?? 3} • بک‌تست پرمیوم: {u.premiumBacktestTokens ?? 0}
                      </span>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingVipUser(u);
                          setVipExactDateInput(u.subscriptionEndDate ? u.subscriptionEndDate.slice(0, 10) : '');
                          setBacktestQuotaInput(String(u.dailyFreeBacktests ?? 3));
                        }}
                        className="px-2.5 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/30 text-amber-300 text-[10px] font-bold"
                      >
                        👑 ویرایش دستی VIP
                      </button>
                      {u.role !== 'ADMIN' && (
                        <button
                          type="button"
                          onClick={() => handleBanToggle(u)}
                          className={`px-2.5 py-1.5 rounded-lg text-[10px] font-bold border ${
                            u.status === 'BANNED'
                              ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300'
                              : 'bg-rose-500/15 border-rose-500/30 text-rose-300'
                          }`}
                        >
                          {u.status === 'BANNED' ? 'رفع مسدودی' : 'مسدود'}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Manual VIP Edit Modal */}
          {editingVipUser && (
            <div
              onClick={() => setEditingVipUser(null)}
              className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-4"
            >
              <div onClick={(e) => e.stopPropagation()} className="w-full max-w-sm bg-gray-900 border border-amber-500/30 rounded-2xl p-4 space-y-3">
                <div className="flex items-center justify-between border-b border-gray-800 pb-2">
                  <span className="text-xs sm:text-sm font-extrabold text-white">
                    👑 ویرایش دستی VIP: {editingVipUser.firstName}
                  </span>
                  <button type="button" onClick={() => setEditingVipUser(null)} className="text-gray-400 hover:text-white px-1">✕</button>
                </div>

                <div className="text-[11px] text-gray-400 bg-gray-950 p-2.5 rounded-xl border border-gray-800 space-y-1">
                  <div>
                    نقش فعلی: <b className="text-amber-300">{editingVipUser.role}</b> | انقضا: <b className="text-white">{formatDateFa(editingVipUser.subscriptionEndDate)}</b>
                  </div>
                  <div>
                    AI پرمیوم: <b className="text-violet-300 font-mono">{editingVipUser.premiumAiTokens ?? 0}</b> | AI روزانه: <b className="text-emerald-300 font-mono">{editingVipUser.dailyFreeAiTokens ?? 3}</b> | بک‌تست روزانه: <b className="text-amber-300 font-mono">{editingVipUser.dailyFreeBacktests ?? 3}</b> | بک‌تست پرمیوم: <b className="text-cyan-300 font-mono">{editingVipUser.premiumBacktestTokens ?? 0}</b>
                  </div>
                </div>

                {/* Manual Add Premium AI Tokens */}
                <div className="space-y-1.5">
                  <label className="text-[11px] text-violet-300 font-bold block">افزودن توکن پرمیوم هوش مصنوعی (AI):</label>
                  <div className="flex gap-1.5">
                    <input
                      dir="ltr"
                      type="number"
                      min="1"
                      value={addTokenAmount}
                      onChange={(e) => setAddTokenAmount(e.target.value)}
                      className="w-24 bg-gray-950 border border-gray-700 rounded-lg px-2 py-1.5 text-xs text-center font-mono text-white"
                    />
                    <button
                      type="button"
                      disabled={addingTokens}
                      onClick={handleManualAddTokens}
                      className="flex-1 py-1.5 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-60 text-white text-xs font-bold"
                    >
                      {addingTokens ? 'در حال ثبت...' : '+ افزودن توکن پرمیوم'}
                    </button>
                  </div>
                </div>

                {/* Manual Set Daily Free Backtests */}
                <div className="space-y-1.5">
                  <label className="text-[11px] text-amber-300 font-bold block">تنظیم سهمیه بک‌تست روزانه:</label>
                  <div className="flex gap-1.5">
                    <input
                      dir="ltr"
                      type="number"
                      min="0"
                      value={backtestQuotaInput}
                      onChange={(e) => setBacktestQuotaInput(e.target.value)}
                      className="w-24 bg-gray-950 border border-gray-700 rounded-lg px-2 py-1.5 text-xs text-center font-mono text-white"
                    />
                    <button
                      type="button"
                      disabled={savingBacktestQuota}
                      onClick={handleSetBacktestQuota}
                      className="flex-1 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 disabled:opacity-60 text-gray-950 text-xs font-extrabold"
                    >
                      {savingBacktestQuota ? 'در حال ثبت...' : 'ثبت سهمیه بک‌تست'}
                    </button>
                  </div>
                </div>

                {/* Add / Subtract Days */}
                <div className="space-y-1.5">
                  <label className="text-[11px] text-gray-300 font-bold block">افزودن یا کسر روز اشتراک:</label>
                  <div className="flex gap-1.5">
                    <input
                      dir="ltr"
                      type="number"
                      value={vipDaysInput}
                      onChange={(e) => setVipDaysInput(e.target.value)}
                      className="w-20 bg-gray-950 border border-gray-700 rounded-lg px-2 py-1.5 text-xs text-center font-mono text-white"
                    />
                    <button
                      type="button"
                      onClick={() => handleManualVipSubmit('add_days')}
                      className="flex-1 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold"
                    >
                      + افزودن روز
                    </button>
                    <button
                      type="button"
                      onClick={() => handleManualVipSubmit('sub_days')}
                      className="flex-1 py-1.5 rounded-lg bg-rose-600/20 hover:bg-rose-600/35 border border-rose-500/30 text-rose-300 text-xs font-bold"
                    >
                      - کسر روز
                    </button>
                  </div>
                </div>

                {/* Exact Expiration Date */}
                <div className="space-y-1.5">
                  <label className="text-[11px] text-gray-300 font-bold block">تنظیم تاریخ دقیق انقضا:</label>
                  <div className="flex gap-1.5">
                    <input
                      dir="ltr"
                      type="date"
                      value={vipExactDateInput}
                      onChange={(e) => setVipExactDateInput(e.target.value)}
                      className="flex-1 bg-gray-950 border border-gray-700 rounded-lg px-2 py-1.5 text-xs font-mono text-white"
                    />
                    <button
                      type="button"
                      onClick={() => handleManualVipSubmit('set_date')}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-bold"
                    >
                      اعمال تاریخ
                    </button>
                  </div>
                </div>

                {/* Role & Revoke */}
                <div className="grid grid-cols-3 gap-1.5 pt-1 border-t border-gray-800">
                  <button
                    type="button"
                    onClick={() => handleManualVipSubmit('add_days', { days: 30 })}
                    className="py-1.5 rounded-lg bg-amber-500/20 text-amber-300 text-[10px] font-bold"
                  >
                    هدیه ۳۰ روزه
                  </button>
                  <button
                    type="button"
                    onClick={() => handleManualVipSubmit('set_role', { role: 'ADMIN' })}
                    className="py-1.5 rounded-lg bg-indigo-500/20 text-indigo-300 text-[10px] font-bold"
                  >
                    ارتقا به ADMIN
                  </button>
                  <button
                    type="button"
                    onClick={() => handleManualVipSubmit('revoke')}
                    className="py-1.5 rounded-lg bg-gray-800 text-gray-300 text-[10px] font-bold"
                  >
                    بازگشت به رایگان
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ==================== SUB-TAB 3: DYNAMIC ALERTS MANAGER ==================== */}
      {subTab === 'alerts' && <AdminAlertsManager />}

      {/* ==================== SUB-TAB 4: ADMIN BROADCAST SYSTEM ==================== */}
      {subTab === 'broadcast' && (
        <div className="bg-gray-950 border border-gray-800 rounded-2xl p-3.5 sm:p-4 space-y-3.5">
          <div>
            <h3 className="text-xs sm:text-sm font-extrabold text-amber-300">📢 پیام همگانی به کاربران</h3>
            <span className="text-[10px] text-gray-400 block mt-0.5">
              ارسال بنر هشدار درون‌برنامه‌ای یا پیام مستقیم از طریق ربات تلگرام
            </span>
          </div>

          <div className="grid grid-cols-2 gap-1.5 bg-gray-900 p-1 rounded-xl border border-gray-800">
            <button
              type="button"
              onClick={() => setBroadcastMode('app')}
              className={`py-2 rounded-lg text-xs font-bold transition-all ${
                broadcastMode === 'app'
                  ? 'bg-amber-500 text-gray-950 shadow'
                  : 'text-gray-400 hover:text-white'
              }`}
            >
              📱 ارسال درون‌برنامه‌ای
            </button>
            <button
              type="button"
              onClick={() => setBroadcastMode('bot')}
              className={`py-2 rounded-lg text-xs font-bold transition-all ${
                broadcastMode === 'bot'
                  ? 'bg-indigo-600 text-white shadow'
                  : 'text-gray-400 hover:text-white'
              }`}
            >
              🤖 ارسال به ربات تلگرام
            </button>
          </div>

          <textarea
            dir="rtl"
            rows="4"
            value={broadcastText}
            onChange={(e) => setBroadcastText(e.target.value)}
            placeholder={
              broadcastMode === 'app'
                ? 'متن اعلان بالای صفحه مینی‌اپ را بنویسید...'
                : 'متن پیام همگانی جهت ارسال به پیوی همه کاربران در ربات تلگرام...'
            }
            className="w-full bg-gray-900 border border-gray-700 focus:border-amber-500 rounded-xl p-3 text-xs text-white outline-none leading-relaxed"
          />

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={sendingBroadcast || !broadcastText.trim()}
              onClick={() => handleSendBroadcast(false)}
              className={`flex-1 py-2.5 rounded-xl font-extrabold text-xs disabled:opacity-50 transition-colors ${
                broadcastMode === 'app'
                  ? 'bg-amber-500 hover:bg-amber-400 text-gray-950'
                  : 'bg-indigo-600 hover:bg-indigo-500 text-white'
              }`}
            >
              {sendingBroadcast
                ? 'در حال ارسال...'
                : broadcastMode === 'app'
                ? 'انتشار بنر درون‌برنامه‌ای'
                : 'ارسال پیام همگانی به ربات'}
            </button>

            {broadcastMode === 'app' && (
              <button
                type="button"
                disabled={sendingBroadcast}
                onClick={() => handleSendBroadcast(true)}
                className="px-3.5 py-2.5 rounded-xl bg-gray-800 hover:bg-gray-700 text-gray-300 font-bold text-xs"
              >
                حذف بنر فعال
              </button>
            )}
          </div>
        </div>
      )}

      {/* ==================== SUB-TAB 4: VIP PRICING, TOKEN PLANS & CHANNEL TEMPLATE ==================== */}
      {subTab === 'settings' && (
        <div className="space-y-4">
          {/* VIP Card & Pricing Card */}
          <div className="bg-gray-950 border border-gray-800 rounded-2xl p-3.5 sm:p-4 space-y-3">
            <h3 className="text-xs font-extrabold text-amber-300">💳 تنظیمات کارت بانکی و تعرفه اشتراک VIP</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">شماره کارت ادمین</label>
                <input
                  dir="ltr"
                  type="text"
                  value={cardNumber}
                  onChange={(e) => setCardNumber(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-3 py-2 text-xs font-mono text-white outline-none focus:border-amber-500"
                />
              </div>
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">نام صاحب کارت</label>
                <input
                  type="text"
                  value={cardName}
                  onChange={(e) => setCardName(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-3 py-2 text-xs text-white outline-none focus:border-amber-500"
                />
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">قیمت ۱ ماهه (تومان)</label>
                <input
                  dir="ltr"
                  type="number"
                  value={price1m}
                  onChange={(e) => setPrice1m(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-2.5 py-1.5 text-xs font-mono text-white"
                />
              </div>
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">قیمت ۳ ماهه (تومان)</label>
                <input
                  dir="ltr"
                  type="number"
                  value={price3m}
                  onChange={(e) => setPrice3m(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-2.5 py-1.5 text-xs font-mono text-white"
                />
              </div>
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">قیمت ۶ ماهه (تومان)</label>
                <input
                  dir="ltr"
                  type="number"
                  value={price6m}
                  onChange={(e) => setPrice6m(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-2.5 py-1.5 text-xs font-mono text-white"
                />
              </div>
            </div>

            <button
              type="button"
              onClick={handleSaveVipPricing}
              className="w-full py-2.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-gray-950 font-bold text-xs transition-colors"
            >
              ذخیره اطلاعات کارت و قیمت‌های VIP
            </button>
          </div>

          {/* AI & Economy Settings */}
          <div className="bg-gray-950 border border-violet-500/30 rounded-2xl p-3.5 sm:p-4 space-y-3">
            <h3 className="text-xs font-extrabold text-violet-300">🧠 تنظیمات هوش مصنوعی و اقتصاد توکن (AI & Economy Settings)</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">سهمیه رایگان روزانه کاربران عادی (ai_daily_free_limit)</label>
                <input
                  dir="ltr"
                  type="number"
                  min="0"
                  value={aiDailyFreeLimit}
                  onChange={(e) => setAiDailyFreeLimit(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-3 py-2 text-xs font-mono text-white outline-none focus:border-violet-500"
                />
              </div>
              <div>
                <label className="text-[10px] text-gray-400 block mb-1">توکن هدیه اشتراک ۱ ماهه VIP (vip_bundle_tokens)</label>
                <input
                  dir="ltr"
                  type="number"
                  min="0"
                  value={vipBundleTokens}
                  onChange={(e) => setVipBundleTokens(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 rounded-xl px-3 py-2 text-xs font-mono text-white outline-none focus:border-violet-500"
                />
              </div>
              <div>
                <label className="text-[10px] text-cyan-300 font-bold block mb-1">قیمت هر ۱ توکن بک‌تست (تومان)</label>
                <input
                  dir="ltr"
                  type="number"
                  min="100"
                  step="500"
                  value={backtestTokenUnitPrice}
                  onChange={(e) => setBacktestTokenUnitPrice(e.target.value)}
                  className="w-full bg-gray-900 border border-cyan-500/40 rounded-xl px-3 py-2 text-xs font-mono text-white outline-none focus:border-cyan-400"
                />
              </div>
              <div>
                <label className="text-[10px] text-cyan-300 font-bold block mb-1">هدیه توکن بک‌تست در فعال‌سازی VIP</label>
                <input
                  dir="ltr"
                  type="number"
                  min="0"
                  value={vipBacktestTokensBonus}
                  onChange={(e) => setVipBacktestTokensBonus(e.target.value)}
                  className="w-full bg-gray-900 border border-cyan-500/40 rounded-xl px-3 py-2 text-xs font-mono text-white outline-none focus:border-cyan-400"
                />
              </div>
            </div>
            <button
              type="button"
              onClick={handleSaveAiSettings}
              disabled={savingAiSettings}
              className="w-full py-2.5 rounded-xl bg-violet-600 hover:bg-violet-500 disabled:opacity-60 text-white font-bold text-xs transition-colors"
            >
              {savingAiSettings ? 'در حال ذخیره...' : 'ذخیره تنظیمات هوش مصنوعی و توکن'}
            </button>
          </div>

          {/* Dynamic TokenPlan Pricing Editor */}
          <div className="bg-gray-950 border border-emerald-500/30 rounded-2xl p-3.5 sm:p-4 space-y-3">
            <h3 className="text-xs font-extrabold text-emerald-300">🪙 مدیریت تعرفه بسته‌های توکن AI (TokenPlan)</h3>
            {tokenPlans.length === 0 ? (
              <div className="text-[11px] text-gray-500">در حال بارگذاری بسته‌های توکن...</div>
            ) : (
              <div className="space-y-2.5">
                {tokenPlans.map((plan, idx) => (
                  <div key={plan.id} className="grid grid-cols-1 sm:grid-cols-3 gap-2 bg-gray-900/70 p-2.5 rounded-xl border border-gray-800 items-center">
                    <input
                      type="text"
                      value={plan.label}
                      onChange={(e) =>
                        setTokenPlans((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, label: e.target.value } : row))
                        )
                      }
                      className="bg-gray-950 border border-gray-700 rounded-lg px-2.5 py-1.5 text-xs text-white outline-none focus:border-emerald-500"
                    />
                    <div className="text-[11px] font-mono text-gray-300 px-2">
                      {plan.tokens} توکن
                    </div>
                    <input
                      dir="ltr"
                      type="number"
                      min="1000"
                      value={plan.price}
                      onChange={(e) =>
                        setTokenPlans((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, price: e.target.value } : row))
                        )
                      }
                      placeholder="قیمت (تومان)"
                      className="bg-gray-950 border border-gray-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-emerald-300 outline-none focus:border-emerald-500"
                    />
                  </div>
                ))}
                <button
                  type="button"
                  disabled={savingTokenPlans}
                  onClick={handleSaveTokenPlans}
                  className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white font-bold text-xs transition-colors"
                >
                  {savingTokenPlans ? 'در حال ذخیره...' : 'ذخیره قیمت بسته‌های توکن'}
                </button>
              </div>
            )}
          </div>

          {/* Channel Post Jinja2 Template */}
          {isLoadingTemplate ? (
            <div className="bg-gray-950 border border-gray-800 rounded-2xl p-6 text-center text-xs text-gray-400">
              در حال بارگذاری قالب کانال...
            </div>
          ) : (
            <div className="space-y-3">
              <div className="bg-gray-950 border border-gray-800 rounded-2xl p-3.5 sm:p-4 space-y-2">
                <label className="text-xs font-bold text-gray-300 block">شناسه کانال مقصد (CHANNEL_ID)</label>
                <input
                  dir="ltr"
                  type="text"
                  value={channelIdInput}
                  onChange={(e) => setChannelIdInput(e.target.value)}
                  placeholder="-1001234567890 یا @my_trading_channel"
                  className="w-full bg-gray-900 border border-gray-700 focus:border-indigo-500 rounded-xl px-3 py-2 text-xs font-mono text-white outline-none"
                />
              </div>

              <div className="bg-gray-950 border border-gray-800 rounded-2xl p-3.5 sm:p-4 space-y-2.5">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-bold text-gray-300">قالب پست کانال (Jinja2 + HTML)</label>
                  <span className="text-[10px] text-gray-500 font-mono">{t('admin.maxChars')}</span>
                </div>
                <textarea
                  dir="ltr"
                  rows="6"
                  value={channelTemplate}
                  onChange={(e) => setChannelTemplate(e.target.value)}
                  className="w-full bg-gray-900 border border-gray-700 focus:border-indigo-500 rounded-xl p-3 text-xs font-mono text-gray-100 outline-none leading-relaxed"
                />
                <div dir="ltr" className="flex flex-wrap gap-1.5">
                  {['{{ pair }}', '{{ direction }}', '{{ entry_price }}', '{{ sl }}', '{{ tp }}', '{{ leverage }}', '{{ rr }}', '{{ status }}', '{{ strategy }}', '{{ notes }}'].map((token) => (
                    <button
                      key={token}
                      type="button"
                      onClick={() => setChannelTemplate((prev) => `${prev}${prev && !prev.endsWith(' ') && !prev.endsWith('\n') ? ' ' : ''}${token}`)}
                      className="px-2 py-0.5 rounded-md bg-gray-900 hover:bg-indigo-600/25 border border-gray-800 text-[10px] font-mono text-indigo-300"
                    >
                      {token}
                    </button>
                  ))}
                </div>
              </div>

              {templateFeedback && (
                <div className={`text-xs px-3 py-2 rounded-xl border ${
                  templateFeedback.type === 'success'
                    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                    : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                }`}>
                  {templateFeedback.msg}
                </div>
              )}

              <button
                type="button"
                onClick={onSaveTemplate}
                disabled={isSavingTemplate}
                className="w-full py-3 rounded-xl font-bold text-xs sm:text-sm bg-indigo-600 hover:bg-indigo-500 text-white"
              >
                {isSavingTemplate ? 'در حال ذخیره...' : 'ذخیره قالب انتشار کانال'}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
