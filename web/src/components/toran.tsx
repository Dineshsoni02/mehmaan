/**
 * A toran: the garland of marigolds and mango leaves that hangs over an Indian door to
 * welcome guests. "Mehmaan" means guest. Drawn here, decorative.
 */

const WIDTH = 120;
const flowers = Array.from({ length: 13 }, (_, i) => {
  const x = (i * WIDTH) / 12;
  const u = Math.abs(x - WIDTH / 2) / WIDTH;
  return { x, y: Math.round((7 + 88 * u * (1 - u)) * 10) / 10 };
});
const petals = [0, 45, 90, 135, 180, 225, 270, 315];

function Marigold({ x, y, r, warm }: { x: number; y: number; r: number; warm: boolean }) {
  const [outer, inner] = warm ? ["#f9861a", "#ffae3b"] : ["#ffc12e", "#ffdd6e"];
  return (
    <g transform={`translate(${x} ${y})`}>
      {petals.map((a) => (
        <circle key={a} cx={r * 0.62} r={r * 0.46} fill={outer} transform={`rotate(${a})`} />
      ))}
      <circle r={r * 0.62} fill={inner} />
      <circle r={r * 0.26} fill={outer} />
    </g>
  );
}

const leaf = "M0 0c6 7 7 18 0 29c-7-11-6-22 0-29z";

export function Toran({ className = "" }: { className?: string }) {
  return (
    <div aria-hidden className={`pointer-events-none flex h-16 justify-center overflow-hidden ${className}`}>
      {Array.from({ length: 24 }, (_, n) => (
        <svg key={n} width={WIDTH} height="64" viewBox={`0 0 ${WIDTH} 64`} className="shrink-0 overflow-visible">
          {flowers.map((f, i) => (
            <Marigold key={i} x={f.x} y={f.y} r={5.6} warm={i % 2 === 0} />
          ))}
          <g className="sway" style={{ animationDelay: `${-((n * 7) % 10) * 0.45}s` }}>
            <path d={leaf} fill="#3f8a4a" transform="translate(56 12) rotate(26)" />
            <path d={leaf} fill="#57a65a" transform="translate(64 12) rotate(-26)" />
            <Marigold x={60} y={17} r={6} warm={false} />
            <Marigold x={60} y={28} r={6} warm />
            <path d={leaf} fill="#4b9852" transform="translate(60 33)" />
          </g>
        </svg>
      ))}
    </div>
  );
}
