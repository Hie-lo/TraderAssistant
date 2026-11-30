import fa from './fa';

const LOCALES = { fa };
let currentLocale = 'fa';

export const setLocale = (locale) => {
  if (LOCALES[locale]) {
    currentLocale = locale;
  }
};

export const getLocale = () => currentLocale;

/**
 * Resolve a dot-notated translation key (e.g. 'journal.tradesTab') with optional {var} interpolation.
 */
export function t(key, params = {}) {
  const dict = LOCALES[currentLocale] || fa;
  const resolvePath = (obj, path) =>
    path.split('.').reduce((acc, part) => (acc && typeof acc === 'object' ? acc[part] : undefined), obj);

  let template = resolvePath(dict, key);
  if (template === undefined && dict !== fa) {
    template = resolvePath(fa, key);
  }
  if (typeof template !== 'string') {
    return key;
  }
  return template.replace(/\{(\w+)\}/g, (_, k) => (params[k] !== undefined ? String(params[k]) : `{${k}}`));
}
