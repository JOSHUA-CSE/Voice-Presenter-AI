import { useEffect } from 'react';
import { ThemeContext } from './useTheme';

const THEME_STORAGE_KEY = 'vp_ui_theme';

export function ThemeProvider({ children }) {
  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove('dark');
    try {
      localStorage.setItem(THEME_STORAGE_KEY, 'light');
    } catch {
      // Ignore storage error
    }
  }, []);

  const noop = () => {};

  return (
    <ThemeContext.Provider value={{ theme: 'light', toggleTheme: noop, setTheme: noop }}>
      {children}
    </ThemeContext.Provider>
  );
}
