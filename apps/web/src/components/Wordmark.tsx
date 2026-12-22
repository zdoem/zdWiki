export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`zdwiki-wordmark ${className}`}>
      <svg
        className="zdwiki-wordmark-orbit"
        aria-hidden="true"
        focusable="false"
      >
        <rect
          x="1"
          y="1"
          width="100%"
          height="100%"
          rx="6"
          pathLength="100"
        />
      </svg>
      zdWiki
    </span>
  );
}
