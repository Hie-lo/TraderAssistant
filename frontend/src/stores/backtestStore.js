import { useSyncExternalStore } from 'react';
import { api } from '../api/client';
import { t } from '../locales';

const initialState = {
  isRunning: false,
  result: null,
  error: null,
  lastParams: null,
  dailyFreeBacktests: null,
  completionToast: null,
  customStrategy: null,
  strategyFailCount: 0,
};

let state = { ...initialState };
const listeners = new Set();

const emit = () => {
  listeners.forEach((listener) => {
    try {
      listener();
    } catch (e) {
      // Ignore subscriber errors
    }
  });
};

const setState = (partial) => {
  const next = typeof partial === 'function' ? partial(state) : partial;
  state = { ...state, ...next };
  emit();
};

export const backtestStore = {
  getState: () => state,

  subscribe: (listener) => {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },

  setDailyFreeBacktests: (count) => {
    if (typeof count === 'number' && Number.isFinite(count)) {
      setState({ dailyFreeBacktests: Math.max(0, count) });
    }
  },

  dismissCompletionToast: () => {
    if (state.completionToast) {
      setState({ completionToast: null });
    }
  },

  clearError: () => {
    if (state.error) {
      setState({ error: null });
    }
  },

  setCustomStrategy: (strategy) => {
    if (strategy && strategy.isSafe) {
      setState({ customStrategy: strategy, strategyFailCount: 0 });
    }
  },

  incrementStrategyFailCount: () => {
    setState((prev) => ({ strategyFailCount: (prev.strategyFailCount || 0) + 1 }));
  },

  resetStrategyFailCount: () => {
    if (state.strategyFailCount !== 0) {
      setState({ strategyFailCount: 0 });
    }
  },

  reset: () => {
    state = { ...initialState };
    emit();
  },

  /**
   * Executes backtest at module scope so tab switches / component unmounts never cancel the request.
   */
  runBacktest: async (params) => {
    if (state.isRunning) return null;
    setState({
      isRunning: true,
      error: null,
      lastParams: params,
      completionToast: null,
    });

    try {
      const res = await api.runBacktest(params);
      const nextQuota =
        typeof res?.dailyFreeBacktests === 'number'
          ? Math.max(0, res.dailyFreeBacktests)
          : state.dailyFreeBacktests;

      setState({
        isRunning: false,
        result: res,
        error: null,
        dailyFreeBacktests: nextQuota,
        completionToast: {
          id: Date.now(),
          message: t('superchart.backtest.readyToast'),
          symbol: res?.symbol || params?.symbol || '',
          timeframe: res?.timeframe || params?.timeframe || '',
          isError: false,
        },
      });
      return res;
    } catch (err) {
      const errMsg = err?.message || t('superchart.backtest.error');
      const nextQuota = err?.status === 403 ? 0 : state.dailyFreeBacktests;
      setState({
        isRunning: false,
        error: errMsg,
        dailyFreeBacktests: nextQuota,
        completionToast: {
          id: Date.now(),
          message: errMsg,
          symbol: params?.symbol || '',
          timeframe: params?.timeframe || '',
          isError: true,
        },
      });
      return null;
    }
  },
};

export const useBacktestStore = () => {
  const snapshot = useSyncExternalStore(
    backtestStore.subscribe,
    backtestStore.getState,
    backtestStore.getState
  );
  return {
    ...snapshot,
    runBacktest: backtestStore.runBacktest,
    setDailyFreeBacktests: backtestStore.setDailyFreeBacktests,
    dismissCompletionToast: backtestStore.dismissCompletionToast,
    clearError: backtestStore.clearError,
    setCustomStrategy: backtestStore.setCustomStrategy,
    incrementStrategyFailCount: backtestStore.incrementStrategyFailCount,
    resetStrategyFailCount: backtestStore.resetStrategyFailCount,
    reset: backtestStore.reset,
  };
};
