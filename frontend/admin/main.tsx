import { adminVi } from './vi';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { ThemeProvider } from '../src/app/theme';
import { AppErrorBoundary } from '../src/components/ServiceState';
import { AuthProvider, useAuth } from '../src/features/auth/AuthProvider';
import { I18nProvider } from '../src/lib/i18n';
import { AdminApp } from './AdminApp';
import '../src/styles.css';
import './admin.css';

const root = document.getElementById('root');
if (!root) throw new Error('MAGI admin root element is missing.');

function Admin() {
  const { user } = useAuth();
  return <AdminApp key={user?.id ?? 'local'} />;
}

createRoot(root).render(<StrictMode><I18nProvider translations={adminVi}><ThemeProvider><AppErrorBoundary><AuthProvider><Admin /></AuthProvider></AppErrorBoundary></ThemeProvider></I18nProvider></StrictMode>);
