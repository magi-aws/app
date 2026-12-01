import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { vi } from '../locales/vi';

export type Language = 'en' | 'vi';
export type Translate = (text: string, values?: Record<string, string | number>) => string;
const I18nContext = createContext<{ language: Language; locale: string; t: Translate; setLanguage: (language: Language) => void } | null>(null);

export function translate(text: string, language: Language, values?: Record<string, string | number>) {
  const key = text.trim();
  const translated = language === 'vi' ? vi[key] ?? key : key;
  const result = text.replace(key, translated);
  return result.replace(/\{\{(\w+)\}\}/g, (match, name) => String(values?.[name] ?? match));
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() => {
    try { const stored = localStorage.getItem('magi.language'); if (stored === 'vi' || stored === 'en') return stored; } catch { /* Use browser preference. */ }
    return navigator.language.toLowerCase().startsWith('vi') ? 'vi' : 'en';
  });
  useEffect(() => {
    document.documentElement.lang = language;
    try { localStorage.setItem('magi.language', language); } catch { /* Language works for this session. */ }
  }, [language]);
  const value = useMemo(() => ({ language, locale: language === 'vi' ? 'vi-VN' : 'en-US', setLanguage,
    t: (text: string, values?: Record<string, string | number>) => translate(text, language, values) }), [language]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const value = useContext(I18nContext);
  if (!value) throw new Error('I18nProvider is required');
  return value;
}

export function LanguagePicker() {
  const { language, setLanguage, t } = useI18n();
  return <label className="language-picker"><span className="visually-hidden">{t('Interface language')}</span>
    <select aria-label={t('Interface language')} value={language} onChange={(event) => setLanguage(event.target.value as Language)}>
      <option value="en" lang="en">EN</option><option value="vi" lang="vi">VI</option>
    </select></label>;
}
