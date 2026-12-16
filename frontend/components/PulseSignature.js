"use client";

/**
 * The one signature element of the design: a single line that starts as
 * a near-flat, muted "cold" signal and resolves into a strong, warm,
 * healthy rhythm — literalizing the product's actual thesis (a cold
 * mailbox becomes a trusted, warm sender) rather than a generic
 * stat-plus-gradient hero.
 */
export default function PulseSignature({ className = "" }) {
  const path =
    "M0,100 L36,102 L72,99 L108,101 L144,100 L180,98.5 L216,101 L252,100 " +
    "L276,100 L292,58 L308,146 L324,34 L340,168 L356,86 L372,100 " +
    "L404,100 L420,72 L436,128 L452,52 L468,148 L484,100 " +
    "L520,100 " +
    "L556,82 L592,118 L628,80 L664,120 L700,84 L736,116 L772,90 L808,112 L844,96 L880,104 L900,100";

  return (
    <svg
      viewBox="0 0 900 200"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="pulse-line" x1="0" y1="0" x2="900" y2="0" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#5B6478" />
          <stop offset="0.32" stopColor="#5B6478" />
          <stop offset="0.46" stopColor="#FF7A50" />
          <stop offset="0.58" stopColor="#FF5D2E" />
          <stop offset="0.72" stopColor="#FF5D2E" />
          <stop offset="1" stopColor="#16C79A" />
        </linearGradient>
        <filter id="pulse-glow" x="-20%" y="-100%" width="140%" height="300%">
          <feGaussianBlur stdDeviation="6" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      <path
        d={path}
        stroke="url(#pulse-line)"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        opacity="0.35"
        filter="url(#pulse-glow)"
      />
      <path
        d={path}
        stroke="url(#pulse-line)"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      <circle cx="900" cy="100" r="5" fill="#16C79A" className="animate-pulse-glow" />
      <circle cx="0" cy="100" r="4" fill="#5B6478" />
    </svg>
  );
}
