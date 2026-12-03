export function QuantLogo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-label="QUANT-12 logo">
      <rect x="1" y="1" width="30" height="30" rx="8" fill="url(#qg)" />
      <defs><linearGradient id="qg" x1="0" y1="0" x2="32" y2="32">
        <stop stopColor="#6366f1" /><stop offset="1" stopColor="#10b981" />
      </linearGradient></defs>
      <path d="M7 22 L13 14 L17 18 L25 9" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="25" cy="9" r="2.2" fill="#fff" />
      <circle cx="7" cy="22" r="1.8" fill="#fbbf24" />
    </svg>
  )
}
