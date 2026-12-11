import React, { useState, useEffect, useRef } from 'react';
import { api } from '../api/client';
import { t } from '../locales';

const formatToman = (num) => {
  const n = Number(num);
  if (isNaN(n)) return String(num || '—');
  return n.toLocaleString('fa-IR') + ' تومان';
};

const formatDateShort = (isoStr) => {
  if (!isoStr) return 'نامحدود / بدون انقضا';
  try {
    return new Date(isoStr).toLocaleDateString('fa-IR');
  } catch {
    return isoStr.slice(0, 10);
  }
};

const DEFAULT_BUNDLED_TOKENS = { '1': 30, '3': 30, '6': 30 };
const DEFAULT_TOKEN_PACKS = {
  '50': { id: '50', tokens: 50, price: 120000, label: 'بسته ۵۰ توکن AI' },
  '100': { id: '100', tokens: 100, price: 210000, label: 'بسته ۱۰۰ توکن AI' },
  '250': { id: '250', tokens: 250, price: 450000, label: 'بسته ۲۵۰ توکن AI' },
};

export default function VipUpgradeModal({
  isOpen,
  onClose,
  userRole,
  subscriptionEndDate,
  aiTokens = 0,
  initialMode = 'vip',
  initialVipConfig,
  onVipUpdated,
}) {
  const [vipInfo, setVipInfo] = useState(initialVipConfig || {
    adminCardNumber: '6037-9911-0000-0000',
    adminCardName: 'مدیر سیستم',
    vipPrices: { '1': 290000, '3': 750000, '6': 1350000 },
    vipBundledAiTokens: DEFAULT_BUNDLED_TOKENS,
    vipBacktestTokensBonus: 30,
    backtestTokenUnitPrice: 5000,
    aiTokenPacks: DEFAULT_TOKEN_PACKS,
  });
  const [checkoutMode, setCheckoutMode] = useState(
    initialMode === 'tokens' || initialMode === 'backtest' ? initialMode : 'vip'
  );
  const [payments, setPayments] = useState([]);
  const [selectedPlan, setSelectedPlan] = useState(1);
  const [selectedTokenPack, setSelectedTokenPack] = useState('100');
  const [backtestQtyInput, setBacktestQtyInput] = useState('10');
  const [userBacktestQuota, setUserBacktestQuota] = useState({ daily: null, premium: null });
  const [receiptFile, setReceiptFile] = useState(null);
  const [receiptPreview, setReceiptPreview] = useState(null);
  const [copiedCard, setCopiedCard] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const fileRef = useRef(null);

  useEffect(() => {
    if (!isOpen) return;
    setCheckoutMode(initialMode === 'tokens' || initialMode === 'backtest' ? initialMode : 'vip');
    setFeedback(null);
    api.getVipPlans()
      .then((res) => {
        setVipInfo({
          adminCardNumber: res.adminCardNumber,
          adminCardName: res.adminCardName,
          vipPrices: res.vipPrices || { '1': 290000, '3': 750000, '6': 1350000 },
          vipBundledAiTokens: res.vipBundledAiTokens || DEFAULT_BUNDLED_TOKENS,
          vipBacktestTokensBonus: res.vipBacktestTokensBonus ?? 30,
          backtestTokenUnitPrice: res.backtestTokenUnitPrice ?? 5000,
          aiTokenPacks: res.aiTokenPacks || DEFAULT_TOKEN_PACKS,
        });
        setUserBacktestQuota({
          daily: typeof res.dailyFreeBacktests === 'number' ? res.dailyFreeBacktests : null,
          premium: typeof res.premiumBacktestTokens === 'number' ? res.premiumBacktestTokens : null,
        });
        if (Array.isArray(res.payments)) setPayments(res.payments);
        if (onVipUpdated && res.role) {
          onVipUpdated(
            res.role,
            res.subscriptionEndDate,
            res.aiTokens,
            res.dailyFreeBacktests,
            res.premiumBacktestTokens
          );
        }
      })
      .catch((err) => {
        console.warn('Failed to fetch VIP plans:', err);
      });
  }, [isOpen, initialMode]);

  if (!isOpen) return null;

  const isVipOrAdmin = userRole === 'VIP' || userRole === 'ADMIN';
  const tokenPacksList = Object.values(vipInfo.aiTokenPacks || DEFAULT_TOKEN_PACKS).sort(
    (a, b) => Number(a.tokens) - Number(b.tokens)
  );
  const activePack =
    vipInfo.aiTokenPacks?.[selectedTokenPack] ||
    tokenPacksList[0] ||
    DEFAULT_TOKEN_PACKS['100'];
  const backtestUnitPrice = Math.max(100, Number(vipInfo.backtestTokenUnitPrice) || 5000);
  const vipBacktestBonus = Math.max(0, Number(vipInfo.vipBacktestTokensBonus ?? 30));
  const parsedBacktestQty = Math.min(10000, Math.max(1, parseInt(backtestQtyInput, 10) || 1));
  const backtestTotalPrice = parsedBacktestQty * backtestUnitPrice;
  const totalUserBacktests =
    userBacktestQuota.daily !== null && userBacktestQuota.premium !== null
      ? userBacktestQuota.daily + userBacktestQuota.premium
      : null;

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setReceiptFile(file);
    setFeedback(null);
    const reader = new FileReader();
    reader.onload = (ev) => setReceiptPreview(ev.target.result);
    reader.readAsDataURL(file);
  };

  const handleCopyCard = () => {
    navigator.clipboard?.writeText(vipInfo.adminCardNumber).catch(() => {});
    setCopiedCard(true);
    setTimeout(() => setCopiedCard(false), 1800);
  };

  const handleSubmitPayment = async () => {
    if (!receiptFile) {
      setFeedback({ type: 'error', msg: 'لطفاً ابتدا تصویر فیش واریزی را انتخاب کنید.' });
      return;
    }
    setIsSubmitting(true);
    setFeedback(null);
    try {
      let res;
      if (checkoutMode === 'tokens') {
        res = await api.submitVipPayment(
          null,
          receiptFile,
          'PAYMENT_TYPE_AI_TOKENS',
          String(activePack.id || activePack.tokens)
        );
      } else if (checkoutMode === 'backtest') {
        res = await api.submitVipPayment(
          null,
          receiptFile,
          'PAYMENT_TYPE_BACKTEST_TOKENS',
          null,
          parsedBacktestQty
        );
      } else {
        res = await api.submitVipPayment(selectedPlan, receiptFile, 'VIP_SUBSCRIPTION', null);
      }
      if (res.payment) {
        setPayments((prev) => [res.payment, ...prev]);
      }
      setReceiptFile(null);
      setReceiptPreview(null);
      setFeedback({ type: 'success', msg: res.message || 'فیش با موفقیت ثبت شد و در انتظار تأیید است.' });
    } catch (err) {
      setFeedback({ type: 'error', msg: err.message || 'خطا در ارسال فیش واریزی' });
    } finally {
      setIsSubmitting(false);
    }
  };

  const plans = [
    { months: 1, title: '۱ ماهه', badge: 'اقتصادی' },
    { months: 3, title: '۳ ماهه', badge: 'محبوب 🔥' },
    { months: 6, title: '۶ ماهه', badge: 'به‌صرفه‌ترین 💎' },
  ];

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-[10000] bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
    >
      <div
        dir="rtl"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg max-h-[90dvh] overflow-y-auto bg-gray-900 border border-amber-500/30 rounded-2xl p-4 sm:p-5 space-y-4 shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-gray-800 pb-3">
          <div className="flex items-center gap-2">
            <span className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-lg">
              {checkoutMode === 'tokens' ? '🪙' : checkoutMode === 'backtest' ? '🧪' : '👑'}
            </span>
            <div>
              <h2 className="text-sm sm:text-base font-extrabold text-white">
                {checkoutMode === 'tokens'
                  ? 'خرید بسته توکن AI'
                  : checkoutMode === 'backtest'
                  ? 'خرید توکن بک‌تست'
                  : 'اشتراک ویژه (VIP)'}
              </h2>
              <span className="text-[10px] sm:text-xs text-gray-400 block">
                ژورنال نامحدود • سوپرچارت زنده • تحلیل هوشمند AI و بک‌تست
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-7 h-7 rounded-lg bg-gray-800 text-gray-400 hover:text-white flex items-center justify-center text-xs"
          >
            ✕
          </button>
        </div>

        {/* Mode Switcher: VIP Subscriptions vs AI Token Packs vs Backtest Tokens */}
        <div className="grid grid-cols-3 gap-1.5 bg-gray-950 p-1 rounded-xl border border-gray-800">
          <button
            type="button"
            onClick={() => { setCheckoutMode('vip'); setFeedback(null); }}
            className={`py-2 px-1 rounded-lg text-[10px] sm:text-xs font-bold transition-all ${
              checkoutMode === 'vip'
                ? 'bg-amber-500 text-gray-950 shadow'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            👑 اشتراک VIP
          </button>
          <button
            type="button"
            onClick={() => { setCheckoutMode('tokens'); setFeedback(null); }}
            className={`py-2 px-1 rounded-lg text-[10px] sm:text-xs font-bold transition-all ${
              checkoutMode === 'tokens'
                ? 'bg-violet-600 text-white shadow'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            🪙 توکن AI
          </button>
          <button
            type="button"
            onClick={() => { setCheckoutMode('backtest'); setFeedback(null); }}
            className={`py-2 px-1 rounded-lg text-[10px] sm:text-xs font-bold transition-all ${
              checkoutMode === 'backtest'
                ? 'bg-cyan-600 text-white shadow'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            🧪 خرید توکن بک‌تست
          </button>
        </div>

        {/* Current Membership & AI Token Balance Banner */}
        <div className={`p-3 rounded-xl border flex flex-wrap items-center justify-between gap-2 ${
          isVipOrAdmin
            ? 'bg-amber-500/10 border-amber-500/30 text-amber-200'
            : 'bg-gray-950 border-gray-800 text-gray-300'
        }`}>
          <div className="text-xs">
            <span className="text-gray-400">وضعیت فعلی: </span>
            <span className="font-bold">
              {userRole === 'ADMIN' ? 'مدیر ارشد (دسترسی کامل)' : userRole === 'VIP' ? 'عضو ویژه VIP' : 'کاربر رایگان'}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span dir="rtl" className="text-[10px] font-medium bg-violet-950/70 text-violet-200 px-2 py-1 rounded-lg border border-violet-500/30">
              {t('vip.aiTokensBadge', { count: aiTokens })}
            </span>
            {totalUserBacktests !== null && (
              <span dir="rtl" className="text-[10px] font-medium bg-cyan-950/70 text-cyan-200 px-2 py-1 rounded-lg border border-cyan-500/30">
                {t('vip.backtestTokensBadge', { count: totalUserBacktests })}
              </span>
            )}
            {userRole === 'VIP' && (
              <span className="text-[10px] font-mono bg-gray-900 px-2 py-1 rounded-lg border border-amber-500/20">
                اعتبار تا: {formatDateShort(subscriptionEndDate)}
              </span>
            )}
          </div>
        </div>

        {/* Selector: VIP Plan Cards OR AI Token Packs OR Custom Backtest Token Quantity */}
        {checkoutMode === 'vip' ? (
          <div className="space-y-2">
            <span className="text-xs font-bold text-gray-300 block">۱. انتخاب پلن اشتراک (همراه با هدیه AI و بک‌تست):</span>
            <div className="grid grid-cols-3 gap-2">
              {plans.map((pl) => {
                const priceVal = vipInfo.vipPrices?.[String(pl.months)] ?? vipInfo.vipPrices?.[pl.months] ?? 0;
                const bundledTokens =
                  vipInfo.vipBundledAiTokens?.[String(pl.months)] ??
                  vipInfo.vipBundledAiTokens?.[pl.months] ??
                  DEFAULT_BUNDLED_TOKENS[String(pl.months)];
                const active = selectedPlan === pl.months;
                return (
                  <button
                    key={pl.months}
                    type="button"
                    onClick={() => setSelectedPlan(pl.months)}
                    className={`p-2.5 rounded-xl border text-center transition-all flex flex-col items-center gap-1 ${
                      active
                        ? 'bg-amber-500/15 border-amber-400 text-white shadow-lg shadow-amber-500/10'
                        : 'bg-gray-950 border-gray-800 text-gray-400 hover:border-gray-700'
                    }`}
                  >
                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-gray-900 text-amber-300 font-medium">
                      {pl.badge}
                    </span>
                    <span className="text-xs sm:text-sm font-extrabold text-white">{pl.title}</span>
                    <span className="text-[10px] sm:text-xs font-bold text-emerald-400">
                      {formatToman(priceVal)}
                    </span>
                    <span dir="rtl" className="text-[9px] px-1.5 py-0.5 rounded-md bg-violet-500/15 border border-violet-500/30 text-violet-200 font-bold mt-0.5">
                      {t('vip.includesBundledTokens', { count: bundledTokens })}
                    </span>
                    {vipBacktestBonus > 0 && (
                      <span dir="rtl" className="text-[9px] px-1.5 py-0.5 rounded-md bg-cyan-500/15 border border-cyan-500/30 text-cyan-200 font-bold">
                        {t('vip.includesBacktestBonus', { count: vipBacktestBonus })}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        ) : checkoutMode === 'backtest' ? (
          <div className="space-y-2.5 bg-gray-950 border border-cyan-500/30 rounded-xl p-3.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-cyan-300">۱. خرید توکن بک‌تست (پرمیوم بدون انقضا):</span>
              <span className="text-[10px] font-bold text-gray-400">
                هر ۱ توکن: <b className="text-white">{formatToman(backtestUnitPrice)}</b>
              </span>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setBacktestQtyInput(String(Math.max(1, parsedBacktestQty - 1)))}
                className="w-9 h-9 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-white font-bold text-sm"
              >
                −
              </button>
              <input
                dir="ltr"
                type="number"
                min="1"
                max="10000"
                value={backtestQtyInput}
                onChange={(e) => setBacktestQtyInput(e.target.value)}
                onBlur={() => setBacktestQtyInput(String(parsedBacktestQty))}
                className="flex-1 h-9 bg-gray-900 border border-cyan-500/40 rounded-xl px-3 text-center font-mono text-sm font-extrabold text-white outline-none focus:border-cyan-400"
              />
              <button
                type="button"
                onClick={() => setBacktestQtyInput(String(Math.min(10000, parsedBacktestQty + 1)))}
                className="w-9 h-9 rounded-xl bg-gray-900 hover:bg-gray-800 border border-gray-700 text-white font-bold text-sm"
              >
                +
              </button>
            </div>

            <div dir="ltr" className="grid grid-cols-4 gap-1.5">
              {[10, 25, 50, 100].map((presetQty) => (
                <button
                  key={presetQty}
                  type="button"
                  onClick={() => setBacktestQtyInput(String(presetQty))}
                  className={`py-1.5 rounded-lg text-[11px] font-mono font-bold border transition-colors ${
                    parsedBacktestQty === presetQty
                      ? 'bg-cyan-500/20 border-cyan-400 text-cyan-200'
                      : 'bg-gray-900 border-gray-800 text-gray-400 hover:text-white'
                  }`}
                >
                  {presetQty}x
                </button>
              ))}
            </div>

            <div className="flex items-center justify-between pt-2 border-t border-gray-800/80 text-xs">
              <span className="text-gray-400">مبلغ قابل پرداخت ({parsedBacktestQty} عدد):</span>
              <span className="text-sm font-extrabold text-emerald-400">{formatToman(backtestTotalPrice)}</span>
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            <span className="text-xs font-bold text-gray-300 block">۱. انتخاب بسته توکن تحلیل هوشمند:</span>
            <div className="grid grid-cols-3 gap-2">
              {tokenPacksList.map((pack) => {
                const packKey = String(pack.id || pack.tokens);
                const active = String(activePack.id || activePack.tokens) === packKey;
                return (
                  <button
                    key={packKey}
                    type="button"
                    onClick={() => setSelectedTokenPack(packKey)}
                    className={`p-2.5 rounded-xl border text-center transition-all flex flex-col items-center gap-1 ${
                      active
                        ? 'bg-violet-500/20 border-violet-400 text-white shadow-lg shadow-violet-500/15'
                        : 'bg-gray-950 border-gray-800 text-gray-400 hover:border-gray-700'
                    }`}
                  >
                    <span className="text-[9px] px-1.5 py-0.5 rounded bg-violet-500/15 text-violet-300 font-bold">
                      {t('vip.aiPackBadge')}
                    </span>
                    <span dir="rtl" className="text-xs sm:text-sm font-extrabold text-white">
                      {t('vip.tokensCount', { count: pack.tokens })}
                    </span>
                    <span className="text-[10px] sm:text-xs font-bold text-emerald-400">
                      {formatToman(pack.price)}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Bank Card Details */}
        <div className="bg-gradient-to-l from-amber-950/30 via-gray-950 to-gray-950 border border-amber-500/25 rounded-xl p-3.5 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-amber-300">۲. واریز وجه به شماره کارت:</span>
            <button
              type="button"
              onClick={handleCopyCard}
              className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 text-[10px] font-bold transition-colors"
            >
              {copiedCard ? '✓ کپی شد' : 'کپی شماره کارت'}
            </button>
          </div>
          <div dir="ltr" className="font-mono text-sm sm:text-base font-extrabold text-white tracking-wider text-center bg-gray-900/90 py-2 rounded-lg border border-gray-800">
            {vipInfo.adminCardNumber}
          </div>
          <div className="text-[11px] text-gray-400 text-center">
            به نام: <span className="text-white font-bold">{vipInfo.adminCardName}</span>
          </div>
        </div>

        {/* Receipt Upload */}
        <div className="bg-gray-950 border border-gray-800 rounded-xl p-3.5 space-y-2.5">
          <span className="text-xs font-bold text-gray-300 block">۳. آپلود تصویر فیش واریزی:</span>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            onChange={handleFileChange}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="w-full py-2.5 rounded-xl border border-dashed border-gray-700 hover:border-amber-500/50 bg-gray-900/60 text-xs text-gray-300 flex items-center justify-center gap-2 transition-colors"
          >
            <span>📎</span>
            <span>{receiptFile ? receiptFile.name : 'انتخاب تصویر فیش از گالری / فایل'}</span>
          </button>

          {receiptPreview && (
            <img
              src={receiptPreview}
              alt="پیش‌نمایش فیش"
              className="w-full max-h-40 object-contain rounded-lg border border-gray-800 bg-black/40"
            />
          )}

          {feedback && (
            <div className={`text-xs px-3 py-2 rounded-xl border ${
              feedback.type === 'success'
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
            }`}>
              {feedback.msg}
            </div>
          )}

          <button
            type="button"
            onClick={handleSubmitPayment}
            disabled={isSubmitting || !receiptFile}
            className={`w-full py-2.5 rounded-xl text-xs sm:text-sm font-bold transition-all ${
              isSubmitting || !receiptFile
                ? 'bg-gray-800 text-gray-500 cursor-not-allowed'
                : checkoutMode === 'tokens'
                ? 'bg-violet-600 hover:bg-violet-500 text-white shadow-lg shadow-violet-500/25'
                : checkoutMode === 'backtest'
                ? 'bg-cyan-600 hover:bg-cyan-500 text-white shadow-lg shadow-cyan-500/25'
                : 'bg-amber-500 hover:bg-amber-400 text-gray-950 shadow-lg shadow-amber-500/20'
            }`}
          >
            {isSubmitting
              ? 'در حال ارسال فیش...'
              : checkoutMode === 'tokens'
              ? `ثبت فیش خرید ${activePack.tokens} توکن AI`
              : checkoutMode === 'backtest'
              ? `ثبت فیش خرید ${parsedBacktestQty} توکن بک‌تست (${formatToman(backtestTotalPrice)})`
              : `ارسال فیش پلن ${selectedPlan} ماهه`}
          </button>
        </div>

        {/* User Payment History */}
        {payments.length > 0 && (
          <div className="space-y-1.5">
            <span className="text-[11px] font-bold text-gray-400 block">سوابق فیش‌های ارسالی شما:</span>
            <div className="space-y-1.5 max-h-32 overflow-y-auto">
              {payments.map((p) => (
                <div key={p.id} className="bg-gray-950 border border-gray-800 rounded-lg px-3 py-2 flex items-center justify-between text-[11px]">
                  <span className="text-gray-300">
                    {p.paymentType === 'PAYMENT_TYPE_AI_TOKENS'
                      ? `🪙 بسته ${p.tokenAmount} توکن AI`
                      : p.paymentType === 'PAYMENT_TYPE_BACKTEST_TOKENS'
                      ? `🧪 خرید ${p.tokenAmount} توکن بک‌تست`
                      : `👑 پلن ${p.planDuration} ماهه${p.tokenAmount ? ` (+${p.tokenAmount} توکن)` : ''}`}{' '}
                    • <span className="font-mono text-gray-500">{p.createdAt}</span>
                  </span>
                  <span className={`px-2 py-0.5 rounded font-bold text-[10px] ${
                    p.status === 'APPROVED'
                      ? 'bg-emerald-500/15 text-emerald-400'
                      : p.status === 'REJECTED'
                      ? 'bg-rose-500/15 text-rose-400'
                      : 'bg-amber-500/15 text-amber-300'
                  }`}>
                    {p.status === 'APPROVED' ? 'تأیید شده' : p.status === 'REJECTED' ? 'رد شده' : 'در انتظار بررسی'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
