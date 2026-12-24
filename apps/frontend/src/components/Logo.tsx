import { useId } from "react";

/** Знак «Московского Политеха»: тёмное кольцо с градиентом в розовый и разрывом справа внизу. */
export function LogoMark({ size = 44 }: { size?: number }) {
  const id = useId();
  return (
    <svg className="logo-mark" width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <defs>
        <linearGradient id={`${id}-ring`} x1="12" y1="8" x2="88" y2="92" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#24101a" />
          <stop offset=".45" stopColor="#5a1f33" />
          <stop offset=".8" stopColor="#b86a82" />
          <stop offset="1" stopColor="#f2cdd8" />
        </linearGradient>
      </defs>
      <circle cx="50" cy="50" r="37" fill="none" stroke={`url(#${id}-ring)`} strokeWidth="21"
        strokeLinecap="round" strokeDasharray="190 60" transform="rotate(-18 50 50)" />
    </svg>
  );
}

export function Brand() {
  return <span className="brand-inner"><LogoMark /><span className="brand-name">Московский<br />Политех</span></span>;
}
