import { Picker, Preference } from '../components/Picker';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { vi } from '../locales/vi';

export type Language = 'en' | 'vi';
export type Translate = (text: string, values?: Record<string, string | number>) => string;
const I18nContext = createContext<{ language: Language; locale: string; t: Translate; setLanguage: (language: Language) => void } | null>(null);

export function translate(text: string, language: Language, values?: Record<string, string | number>, translations?: Record<string, string>) {
  const key = text.trim();
  const translated = language === 'vi' ? translations?.[key] ?? vi[key] ?? key : key;
  const result = text.replace(key, translated);
  return result.replace(/\{\{(\w+)\}\}/g, (match, name) => String(values?.[name] ?? match));
}

export function I18nProvider({ children, translations }: { children: ReactNode; translations?: Record<string, string> }) {
  const [language, setLanguage] = useState<Language>(() => {
    try { const stored = localStorage.getItem('magi.language'); if (stored === 'vi' || stored === 'en') return stored; } catch { /* Use browser preference. */ }
    return navigator.language.toLowerCase().startsWith('vi') ? 'vi' : 'en';
  });
  useEffect(() => {
    document.documentElement.lang = language;
    try { localStorage.setItem('magi.language', language); } catch { /* Language works for this session. */ }
  }, [language]);
  const value = useMemo(() => ({ language, locale: language === 'vi' ? 'vi-VN' : 'en-US', setLanguage,
    t: (text: string, values?: Record<string, string | number>) => translate(text, language, values, translations) }), [language, translations]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function ChatLanguage({ language, children }: { language: Language; children: ReactNode }) {
  const { setLanguage } = useI18n();
  const value = useMemo(() => ({ language, locale: language === 'vi' ? 'vi-VN' : 'en-US', setLanguage,
    t: (text: string, values?: Record<string, string | number>) => translate(text, language, values) }), [language, setLanguage]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const value = useContext(I18nContext);
  if (!value) throw new Error('I18nProvider is required');
  return value;
}

export function LanguagePicker({ inline = false }: { inline?: boolean }) {
  const Control = inline ? Preference : Picker;
  const { language, setLanguage, t } = useI18n();
  return <Control label={t('Interface language')} value={language} onChange={next => setLanguage(next as Language)}
    options={[['vi', 'Tiếng Việt'], ['en', 'English']]} />;
}
