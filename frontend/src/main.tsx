import { ThemeProvider } from './app/theme';
import { lazy, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './app/App';
import { AuthProvider, useAuth } from './features/auth/AuthProvider';
import './styles.css';
import { I18nProvider } from './lib/i18n';
import { AppErrorBoundary } from './components/ServiceState';

const Landing = lazy(() => import('./features/landing/Landing'));
const root = document.getElementById('root');
if (!root) throw new Error('MAGI root element is missing.');

function Workspace() {
  const { user } = useAuth();
  return <App key={user?.id ?? 'local'} />;
}

createRoot(root).render(<StrictMode><I18nProvider><ThemeProvider><AppErrorBoundary><AuthProvider welcome={Landing}><Workspace /></AuthProvider></AppErrorBoundary></ThemeProvider></I18nProvider></StrictMode>);
