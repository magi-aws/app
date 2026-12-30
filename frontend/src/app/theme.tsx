import { Picker, Preference } from '../components/Picker';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { Icon } from '../components/Icon';
import { useI18n } from '../lib/i18n';

export type Theme = 'system' | 'light' | 'dark';
const ThemeContext = createContext<{ theme: Theme; setTheme: (theme: Theme) => void } | null>(null);
// Light unless someone picks another one. 'auto' is a picked system theme: older versions saved 'system' without asking.
const preference = (): Theme => {
  try { const value = localStorage.getItem('magi.theme'); return value === 'dark' ? value : value === 'auto' ? 'system' : 'light'; }
  catch { return 'light'; }
};

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(preference);
  useEffect(() => {
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => { document.documentElement.dataset.theme = theme === 'system' ? system.matches ? 'dark' : 'light' : theme; };
    apply();
    system.addEventListener('change', apply);
    try { localStorage.setItem('magi.theme', theme === 'system' ? 'auto' : theme); } catch { /* The current tab still updates. */ }
    return () => system.removeEventListener('change', apply);
  }, [theme]);
  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function ThemePicker({ inline = false }: { inline?: boolean }) {
  const Control = inline ? Preference : Picker;
  const value = useContext(ThemeContext);
  const { t } = useI18n();
  if (!value) return null;
  return <Control label={t('Appearance')} value={value.theme} onChange={theme => value.setTheme(theme as Theme)}
    options={[['light', t('Light')], ['dark', t('Dark')], ['system', t('System theme')]]}>
    <Icon name={value.theme === 'dark' ? 'moon' : value.theme === 'light' ? 'sun' : 'monitor'} size={17} />
  </Control>;
}
