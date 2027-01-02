"use client";

import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { saveCookie, useLang } from "@/lib/i18n";
import { Icon, type IconName } from "./icons";

const looks = {
  primary: "bg-leaf text-on-leaf border-transparent",
  add: "bg-haldi text-on-haldi border-transparent",
  quiet: "bg-surface text-ink border-control",
  danger: "bg-chilli text-on-chilli border-transparent",
  plain: "bg-transparent text-ink border-transparent",
};

export function Button({
  look = "quiet",
  big = false,
  busy = false,
  className = "",
  children,
  ...rest
}: ComponentProps<"button"> & { look?: keyof typeof looks; big?: boolean; busy?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      aria-busy={busy || undefined}
      disabled={rest.disabled || busy}
      className={`inline-flex items-center justify-center gap-2 rounded-md border px-4 optical font-semibold transition-[scale,filter] duration-150 enabled:hover:brightness-95 active:scale-[0.97] disabled:opacity-55 ${big ? "min-h-14 text-lg" : "min-h-11 text-sm"} ${looks[look]} ${className}`}
    >
      {children}
    </button>
  );
}

export function IconButton({
  icon,
  label,
  className = "",
  ...rest
}: Omit<ComponentProps<"button">, "children"> & { icon: IconName; label: string }) {
  return (
    <button
      type="button"
      {...rest}
      aria-label={label}
      title={label}
      className={`inline-grid size-11 shrink-0 place-items-center rounded-md text-ink transition-transform duration-150 active:scale-90 disabled:opacity-40 ${className}`}
    >
      <Icon name={icon} />
    </button>
  );
}

/** A modal sheet: from the bottom on phones, centred on larger screens. The native
 *  dialog element gives focus trapping, Escape and an inert page behind it. */
export function Sheet({
  open,
  onClose,
  title,
  children,
  footer,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  return (
    <AnimatePresence>
      {open && (
        <SheetBody key="sheet" onClose={onClose} title={title} footer={footer} wide={wide}>
          {children}
        </SheetBody>
      )}
    </AnimatePresence>
  );
}

/** Where focus goes when a sheet closes. A sheet opened from another sheet hands on the
 *  place of the first one, because the button it was opened with is gone by then. */
const returnTo = new WeakMap<Element, HTMLElement>();

function SheetBody({
  onClose,
  title,
  children,
  footer,
  wide,
}: {
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide: boolean;
}) {
  const { t } = useLang();
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const active = document.activeElement;
    const opener = active?.closest("dialog");
    const target = (opener && returnTo.get(opener)) ?? active;
    if (target instanceof HTMLElement) returnTo.set(dialog, target);
    dialog.showModal();
    return () => {
      dialog.close();
      const back = returnTo.get(dialog);
      // Not if another sheet has taken over meanwhile.
      if (back?.isConnected && !document.querySelector("dialog[open]")) back.focus();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="fixed inset-0 m-0 h-dvh max-h-none w-screen max-w-none bg-transparent p-0 text-ink backdrop:bg-transparent"
    >
      <m.div
        aria-hidden
        onClick={onClose}
        className="absolute inset-0 bg-scrim"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.18 }}
      />
      <div className="pointer-events-none absolute inset-0 flex items-end justify-center sm:items-center sm:p-6">
        <m.div
          className={`pointer-events-auto flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-xl bg-surface shadow-card sm:rounded-xl ${wide ? "sm:max-w-3xl" : "sm:max-w-lg"}`}
          initial={{ y: 48, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          exit={{ y: 48, opacity: 0 }}
          transition={{ type: "spring", stiffness: 420, damping: 36 }}
        >
          <div className="flex items-center justify-between gap-3 py-2 pr-2 pl-5">
            <h2 id={titleId} className="display optical text-lg">
              {title}
            </h2>
            <IconButton icon="close" label={t.close} onClick={onClose} />
          </div>
          {/* Focusable, so a keyboard can scroll it even when it holds no controls. */}
          <div
            tabIndex={0}
            role="group"
            aria-labelledby={titleId}
            className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pb-5 -outline-offset-2"
          >
            {children}
          </div>
          {footer && (
            <div className="border-t border-line px-5 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
              {footer}
            </div>
          )}
        </m.div>
      </div>
    </dialog>
  );
}

export const inputClass =
  "min-h-11 w-full rounded-sm border border-control bg-surface px-3 pt-2.5 pb-1.5 text-base text-ink placeholder:text-muted";

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: true }) => ReactNode;
}) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-semibold">
        {label}
      </label>
      {children({
        id,
        "aria-describedby": note ? `${id}-note` : undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {note && (
        <p id={`${id}-note`} className={`text-xs ${error ? "text-chilli" : "text-muted"}`}>
          {note}
        </p>
      )}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="grid h-11 w-16 shrink-0 place-items-center disabled:opacity-55"
    >
      <span
        className={`flex h-8 w-14 items-center rounded-full border-2 px-0.5 transition-colors duration-200 ${checked ? "border-leaf bg-leaf" : "border-control bg-sunken"}`}
      >
        <span
          className={`grid size-6 place-items-center rounded-full transition-transform duration-200 ${checked ? "translate-x-6 bg-on-leaf text-leaf" : "bg-control text-surface"}`}
        >
          <Icon name={checked ? "check" : "close"} size={14} />
        </span>
      </span>
    </button>
  );
}

export function Notice({ tone = "calm", children }: { tone?: "calm" | "alert"; children: ReactNode }) {
  return (
    <div
      role={tone === "alert" ? "alert" : undefined}
      className={`flex items-start gap-2 rounded-md px-3 py-2.5 text-sm ${tone === "alert" ? "bg-chilli-soft text-ink" : "bg-haldi-soft text-ink"}`}
    >
      <Icon name={tone === "alert" ? "alert" : "info"} size={20} className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

/** Full-area message for empty and failed screens, with a way forward. */
export function Blank({
  icon,
  text,
  action,
}: {
  icon: IconName;
  text: string;
  action?: ReactNode;
}) {
  return (
    <div className="mx-auto flex max-w-sm flex-col items-center gap-4 px-6 py-16 text-center">
      <span className="grid size-16 place-items-center rounded-full bg-sunken text-muted">
        <Icon name={icon} size={30} />
      </span>
      <p className="text-base text-muted">{text}</p>
      {action}
    </div>
  );
}

// --- Short messages at the bottom of the screen ----------------------------

type Toast = { id: number; text: string; tone: "calm" | "alert" };
const ToastContext = createContext<(text: string, tone?: Toast["tone"]) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(0);
  const show = useCallback((text: string, tone: Toast["tone"] = "calm") => {
    const id = next.current++;
    setToasts((all) => [...all.slice(-2), { id, text, tone }]);
    setTimeout(() => setToasts((all) => all.filter((x) => x.id !== id)), tone === "alert" ? 7000 : 3000);
  }, []);
  const value = useMemo(() => show, [show]);
  return (
    <ToastContext value={value}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-28 z-50 flex flex-col items-center gap-2 px-4"
      >
        <AnimatePresence>
          {toasts.map((toast) => (
            <m.p
              key={toast.id}
              layout="position"
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
              className={`max-w-md rounded-md px-4 pt-3.5 pb-2.5 text-sm font-semibold shadow-card ${toast.tone === "alert" ? "bg-chilli text-on-chilli" : "bg-ink text-bg"}`}
            >
              {toast.text}
            </m.p>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext>
  );
}

export const useToast = () => useContext(ToastContext);

// --- Language and theme ----------------------------------------------------

export function LanguageButton({ className = "" }: { className?: string }) {
  const { lang, setLang, t } = useLang();
  return (
    <button
      type="button"
      lang={lang === "hi" ? "en" : "hi"}
      aria-label={`${t.otherLanguage}: ${t.switchLanguage}`}
      onClick={() => setLang(lang === "hi" ? "en" : "hi")}
      className={`optical min-h-11 rounded-md px-3 text-sm font-semibold ${className}`}
    >
      {t.otherLanguage}
    </button>
  );
}

export function ThemeButton({ cookie, className = "" }: { cookie: string; className?: string }) {
  const { t } = useLang();
  return (
    <IconButton
      icon="theme"
      label={t.theme}
      className={className}
      onClick={() => {
        const root = document.documentElement;
        const dark =
          root.dataset.theme === "dark" ||
          (root.dataset.theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
        const next = dark ? "light" : "dark";
        saveCookie(cookie, next);
        const change = () => void (root.dataset.theme = next);
        if (document.startViewTransition) document.startViewTransition(change);
        else change();
      }}
    />
  );
}
