import React, { useState } from 'react';

const EXACT_TOS_TEXT =
  '⚠️ قوانین و سلب مسئولیت: ۱. هیچیک از خروجیهای هوش مصنوعی و دادههای این پلتفرم «مشاوره مالی یا سیگنال خرید و فروش» نیستند و صرفاً جنبه آموزشی دارند. ۲. بازار رمزارزها دارای ریسک شدید است و مسئولیت ۱۰۰٪ تمامی سود و زیانهای ناشی از استفاده از این ابزار بر عهده شخص کاربر میباشد. ۳. پلتفرم هیچگونه تضمینی در قبال دقت تحلیلها، قطعی سرور، یا اختلالات API صرافیها ارائه نمیدهد. با تایید این متن، حق هرگونه شکایت قانونی و ادعای خسارت را از خود سلب میکنید.';

export default function TermsOfServiceModal({ isOpen, onAccept }) {
  const [agreed, setAgreed] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  if (!isOpen) return null;

  const handleEnter = async () => {
    if (!agreed || isSubmitting) return;
    setIsSubmitting(true);
    setErrorMsg(null);
    try {
      await onAccept();
    } catch (err) {
      setErrorMsg(err?.message || 'خطا در ثبت تأیید قوانین. لطفاً دوباره تلاش کنید.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      dir="rtl"
      className="fixed inset-0 z-[20000] flex items-center justify-center bg-black/90 backdrop-blur-md p-4"
    >
      <div className="w-full max-w-md rounded-3xl border border-amber-500/50 bg-gradient-to-b from-gray-900 via-gray-950 to-black p-5 sm:p-6 shadow-2xl shadow-amber-500/15 space-y-4">
        <div className="flex items-center gap-3 border-b border-gray-800 pb-3">
          <div className="w-10 h-10 rounded-2xl bg-amber-500/15 border border-amber-500/40 flex items-center justify-center text-xl shrink-0">
            ⚖️
          </div>
          <div>
            <h2 className="text-sm sm:text-base font-extrabold text-amber-300">
              توافق‌نامه کاربری و سلب مسئولیت قانونی
            </h2>
            <p className="text-[11px] text-gray-400">
              پذیرش این قوانین برای استفاده از پلتفرم الزامی است
            </p>
          </div>
        </div>

        <div className="bg-gray-900/80 border border-gray-800 rounded-2xl p-4 text-xs sm:text-[13px] text-gray-100 leading-loose text-justify">
          {EXACT_TOS_TEXT}
        </div>

        <label className="flex items-center gap-2.5 cursor-pointer select-none p-2.5 rounded-xl bg-gray-900/50 border border-gray-800 hover:border-amber-500/40 transition-colors">
          <input
            type="checkbox"
            checked={agreed}
            onChange={(e) => setAgreed(e.target.checked)}
            className="w-4 h-4 rounded border-amber-500/60 bg-gray-950 accent-amber-400 shrink-0"
          />
          <span className="text-xs font-bold text-gray-200">
            متن فوق را مطالعه کردم و می‌پذیرم (I Understand and Agree)
          </span>
        </label>

        {errorMsg && (
          <div className="text-xs px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300">
            {errorMsg}
          </div>
        )}

        <button
          type="button"
          onClick={handleEnter}
          disabled={!agreed || isSubmitting}
          className={`w-full py-3 rounded-xl font-extrabold text-xs sm:text-sm transition-all ${
            agreed && !isSubmitting
              ? 'bg-gradient-to-r from-amber-500 via-yellow-400 to-amber-500 hover:brightness-110 text-gray-950 shadow-lg shadow-amber-500/25'
              : 'bg-gray-800 text-gray-500 cursor-not-allowed'
          }`}
        >
          {isSubmitting ? 'در حال ثبت تأیید...' : 'ورود به پلتفرم (Enter)'}
        </button>
      </div>
    </div>
  );
}
