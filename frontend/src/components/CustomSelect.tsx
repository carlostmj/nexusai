import React, { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";

export interface SelectOption {
  value: string | number;
  label: string;
}

interface Props {
  value: string | number;
  options: SelectOption[];
  onChange: (value: string) => void;
  className?: string;
  dropUp?: boolean;
  ghost?: boolean;
  onOpen?: () => void;
}

export const CustomSelect: React.FC<Props> = ({
  value,
  options,
  onChange,
  className = "",
  dropUp = false,
  ghost = false,
  onOpen,
}) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const current = options.find((o) => String(o.value) === String(value)) || options[0];

  return (
    <div ref={ref} className={`relative ${className}`}>
      <button
        type="button"
        onClick={() => {
          const next = !open;
          if (next && onOpen) onOpen();
          setOpen(next);
        }}
        className={
          ghost
            ? "flex items-center gap-1.5 rounded-lg px-2 py-1 text-left text-[12px] text-zinc-300 transition hover:bg-white/5"
            : "flex w-full items-center justify-between gap-2 rounded-xl border border-white/10 bg-[#0d0d0d] px-3 py-2 text-left text-xs text-zinc-100 transition hover:border-white/20"
        }
      >
        <span className="truncate">{current?.label ?? value}</span>
        <ChevronDown className={`h-3.5 w-3.5 shrink-0 text-zinc-400 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div
          className={`absolute left-0 right-0 z-40 max-h-56 overflow-y-auto rounded-xl border border-white/10 bg-[#141414] p-1 shadow-2xl ${
            dropUp ? "bottom-full mb-1" : "top-full mt-1"
          }`}
        >
          {options.map((opt) => {
            const active = String(opt.value) === String(value);
            return (
              <button
                key={String(opt.value)}
                type="button"
                onClick={() => {
                  onChange(String(opt.value));
                  setOpen(false);
                }}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
                  active ? "bg-white/10 text-white" : "text-zinc-300 hover:bg-white/5"
                }`}
              >
                <span className="truncate">{opt.label}</span>
                {active && <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
