import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { Icon } from '../components/Icon';
import { useI18n } from '../lib/i18n';

export type Theme = 'system' | 'light' | 'dark';
const ThemeContext = createContext<{ theme: Theme; setTheme: (theme: Theme) => void } | null>(null);
const preference = () => {
  try { const value = localStorage.getItem('magi.theme'); return value === 'light' || value === 'dark' ? value : 'system'; }
  catch { return 'system'; }
};

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(preference);
  useEffect(() => {
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => { document.documentElement.dataset.theme = theme === 'system' ? system.matches ? 'dark' : 'light' : theme; };
    apply();
    system.addEventListener('change', apply);
    try { localStorage.setItem('magi.theme', theme); } catch { /* The current tab still updates. */ }
    return () => system.removeEventListener('change', apply);
  }, [theme]);
  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function ThemePicker() {
  const value = useContext(ThemeContext);
  const { t } = useI18n();
  if (!value) return null;
  return <label className="theme-picker" title={t('Appearance')}><Icon name={value.theme === 'dark' ? 'moon' : value.theme === 'light' ? 'sun' : 'monitor'} size={17} />
    <select aria-label={t('Appearance')} value={value.theme} onChange={(event) => value.setTheme(event.currentTarget.value as Theme)}>
      <option value="system">{t('System theme')}</option><option value="light">{t('Light')}</option><option value="dark">{t('Dark')}</option>
    </select></label>;
}
