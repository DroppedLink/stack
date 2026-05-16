import { createContext, useContext, useState, useCallback, useRef, useEffect } from 'react';

type ToastType = 'error' | 'success' | 'info';

interface Toast {
  id: number;
  message: string;
  type: ToastType;
  exiting: boolean;
}

interface ToastContextValue {
  addToast: (message: string, type?: ToastType) => void;
  removeToast: (id: number) => void;
}

const ToastContext = createContext<ToastContextValue>({ addToast: () => {}, removeToast: () => {} });
export const useToast = () => useContext(ToastContext);

const MAX_TOASTS = 4;

const BG: Record<ToastType, string> = {
  error: 'bg-red-900/80 border-red-700 text-red-200',
  success: 'bg-emerald-900/80 border-emerald-700 text-emerald-200',
  info: 'bg-blue-900/80 border-blue-700 text-blue-200',
};

let nextId = 0;

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const timers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map());

  const removeToast = useCallback((id: number) => {
    // Mark as exiting for fade-out
    setToasts((prev) => prev.map((t) => (t.id === id ? { ...t, exiting: true } : t)));
    const tid = setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 300);
    timers.current.set(id, tid);
  }, []);

  const addToast = useCallback(
    (message: string, type: ToastType = 'info') => {
      const id = ++nextId;
      setToasts((prev) => {
        const next = [...prev, { id, message, type, exiting: false }];
        // Evict oldest non-exiting toasts if over limit
        while (next.filter((t) => !t.exiting).length > MAX_TOASTS) {
          const victim = next.find((t) => !t.exiting);
          if (victim) {
            const idx = next.indexOf(victim);
            next[idx] = { ...victim, exiting: true };
            setTimeout(() => {
              setToasts((p) => p.filter((t) => t.id !== victim.id));
            }, 300);
          } else break;
        }
        return next;
      });
      const ttl = type === 'error' ? 8000 : 5000;
      const tid = setTimeout(() => removeToast(id), ttl);
      timers.current.set(id, tid);
    },
    [removeToast],
  );

  useEffect(() => {
    const map = timers.current;
    return () => map.forEach((t) => clearTimeout(t));
  }, []);

  return (
    <ToastContext.Provider value={{ addToast, removeToast }}>
      {children}
      <div className="fixed bottom-4 right-4 z-[100] flex flex-col-reverse gap-2 pointer-events-none">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto flex items-center gap-2 rounded-lg border px-4 py-2.5 text-sm shadow-lg transition-all duration-300 ${
              BG[t.type]
            } ${t.exiting ? 'opacity-0 translate-y-2' : 'opacity-100 translate-y-0'}`}
          >
            <span className="flex-1">{t.message}</span>
            <button
              onClick={() => removeToast(t.id)}
              className="ml-2 shrink-0 opacity-60 hover:opacity-100 transition-opacity"
            >
              &times;
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
