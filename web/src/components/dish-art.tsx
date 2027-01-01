/**
 * Dish pictures, drawn from a short code stored with the dish: "kind:base:accent".
 * They are placeholders with some appetite until the restaurant supplies its own
 * photos; no picture is copied from anywhere. The same dish always looks the same,
 * because the small irregularities come from its name.
 */

function seeded(seed: string) {
  let h = 2166136261;
  for (const ch of seed) h = Math.imul(h ^ (ch.codePointAt(0) ?? 0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    return ((h ^= h >>> 16) >>> 0) / 4294967296;
  };
}

const r1 = (n: number) => Math.round(n * 10) / 10;
type Rand = () => number;

/** Points spread over a disc without clumping (sunflower spacing, slightly shaken). */
function scatter(rand: Rand, count: number, radius: number) {
  return Array.from({ length: count }, (_, i) => {
    const d = radius * Math.sqrt((i + 0.6) / count);
    const a = i * 2.39996 + rand() * 0.9;
    return { x: r1(50 + d * Math.cos(a)), y: r1(50 + d * Math.sin(a)), a: Math.round(rand() * 360) };
  });
}

/** Each component makes its own generator. Sharing one would make the picture depend on
 *  how often React renders, and differ between server and browser. */
function Leaves({ seed, n, radius }: { seed: string; n: number; radius: number }) {
  const rand = seeded(`${seed} leaves`);
  return scatter(rand, n, radius).map((p, i) => (
    <g key={i} transform={`translate(${p.x} ${p.y}) rotate(${p.a})`} fill={i % 2 ? "#5d9440" : "#3f7a2f"}>
      <ellipse cx="0" cy="-2.4" rx="1.7" ry="2.6" />
      <ellipse cx="2.2" cy="1" rx="1.6" ry="2.4" transform="rotate(70 2.2 1)" />
      <ellipse cx="-2.2" cy="1" rx="1.6" ry="2.4" transform="rotate(-70 -2.2 1)" />
    </g>
  ));
}

function Plate({ rim = "#f4efe3", well = "#fffaf0" }: { rim?: string; well?: string }) {
  return (
    <>
      <ellipse cx="50" cy="54" rx="42" ry="41" fill="#000" opacity="0.14" />
      <circle cx="50" cy="50" r="42" fill={rim} />
      <circle cx="50" cy="50" r="33" fill={well} />
      <circle cx="50" cy="50" r="33" fill="none" stroke="#000" strokeOpacity="0.08" />
    </>
  );
}

function Dish({ kind, base, accent, seed }: { kind: string; base: string; accent: string; seed: string }) {
  const rand = seeded(seed);
  switch (kind) {
    case "curry": {
      const swirl = Math.round(rand() * 360);
      return (
        <>
          <ellipse cx="50" cy="55" rx="41" ry="40" fill="#000" opacity="0.16" />
          <rect x="3" y="45" width="94" height="10" rx="5" fill="#9c5a2c" />
          <circle cx="50" cy="50" r="41" fill="#b8713a" />
          <circle cx="50" cy="50" r="41" fill="none" stroke="#e7b07a" strokeWidth="2" strokeDasharray="38 220" strokeLinecap="round" transform="rotate(200 50 50)" />
          <circle cx="50" cy="50" r="35" fill="#7d431d" />
          <circle cx="50" cy="51" r="33.5" fill={base} />
          <g transform={`rotate(${swirl} 50 50)`}>
            {scatter(rand, 6, 21).map((p, i) => (
              <rect key={i} x={p.x - 5.5} y={p.y - 5} width="11" height="10" rx="3.2" fill={accent} opacity="0.94" transform={`rotate(${p.a} ${p.x} ${p.y})`} />
            ))}
            <path d="M28 44c8-10 20-12 30-6s12 16 4 21-18 1-17-6 9-7 12-3" fill="none" stroke="#fff3dd" strokeOpacity="0.75" strokeWidth="2.4" strokeLinecap="round" />
          </g>
          <Leaves seed={seed} n={4} radius={20} />
        </>
      );
    }
    case "bowl":
      return (
        <>
          <ellipse cx="50" cy="55" rx="39" ry="38" fill="#000" opacity="0.14" />
          <circle cx="50" cy="50" r="39" fill="#2f6f7a" />
          <circle cx="50" cy="50" r="33.5" fill="#245761" />
          <circle cx="50" cy="51" r="32" fill={base} />
          {scatter(rand, 16, 27).map((p, i) => (
            <circle key={i} cx={p.x} cy={p.y} r={r1(1.8 + rand() * 2)} fill={accent} opacity="0.92" />
          ))}
          <Leaves seed={seed} n={2} radius={10} />
        </>
      );
    case "rice":
      return (
        <>
          <Plate />
          <circle cx="50" cy="50" r="28" fill={base} />
          {scatter(rand, 74, 29).map((p, i) => (
            <ellipse key={i} cx={p.x} cy={p.y} rx="3.4" ry="1.2" fill={i % 5 === 0 ? accent : i % 3 === 0 ? "#fffdf4" : base} stroke="#7a5a1e" strokeOpacity="0.22" strokeWidth="0.4" transform={`rotate(${p.a} ${p.x} ${p.y})`} />
          ))}
          <Leaves seed={seed} n={3} radius={13} />
        </>
      );
    case "bread":
      return (
        <>
          <ellipse cx="50" cy="55" rx="42" ry="40" fill="#000" opacity="0.12" />
          <circle cx="50" cy="50" r="42" fill="#c9d3cf" />
          <circle cx="50" cy="50" r="38" fill="#dfe7e3" />
          <g transform="translate(-4 5) rotate(-16 50 50)">
            <path d="M50 18c19-2 31 13 30 31S67 82 49 82 19 68 20 49s12-29 30-31z" fill={accent} opacity="0.55" />
          </g>
          <g transform="rotate(10 50 50)">
            <path d="M52 20c17-1 29 11 28 29S66 79 50 79 22 66 23 49s12-28 29-29z" fill={base} />
            {scatter(rand, 13, 23).map((p, i) => (
              <ellipse key={i} cx={p.x} cy={p.y} rx={r1(1.5 + rand() * 3.2)} ry={r1(1.2 + rand() * 2)} fill={accent} opacity={r1(0.45 + rand() * 0.5)} transform={`rotate(${p.a} ${p.x} ${p.y})`} />
            ))}
            <path d="M34 34c5-5 11-7 18-7" stroke="#fff" strokeOpacity="0.55" strokeWidth="2.5" strokeLinecap="round" fill="none" />
          </g>
        </>
      );
    case "fried":
      return (
        <>
          <Plate rim="#35604a" well="#3f7357" />
          {[-90, 30, 150].map((a, i) => {
            const x = r1(48 + 15 * Math.cos((a * Math.PI) / 180));
            const y = r1(50 + 15 * Math.sin((a * Math.PI) / 180));
            return (
              <g key={a} transform={`rotate(${a + 70 + i * 14} ${x} ${y})`}>
                <path d={`M${x} ${y - 14}c5 1 15 18 13 22s-22 5-26 1 8-24 13-23z`} fill={base} />
                <path d={`M${x - 8} ${y + 5}c5 2 12 2 17 0M${x} ${y - 9}v8`} stroke="#fff" strokeOpacity="0.35" strokeWidth="1.8" strokeLinecap="round" fill="none" />
              </g>
            );
          })}
          <circle cx="71" cy="70" r="11" fill="#f4efe3" />
          <circle cx="71" cy="70" r="8.5" fill={accent} />
        </>
      );
    case "skewer":
      return (
        <>
          <Plate rim="#2c3a3f" well="#37484e" />
          {[38, 60].map((y, row) => (
            <g key={y} transform={`rotate(-24 50 50)`}>
              <path d={`M8 ${y}h86`} stroke="#d9d4c7" strokeWidth="1.8" strokeLinecap="round" />
              {[22, 36, 50, 64, 78].map((x, i) => {
                const veg = (i + row) % 3 === 2;
                return (
                  <g key={x} transform={`rotate(${Math.round(rand() * 16 - 8)} ${x} ${y})`}>
                    <rect x={x - 6} y={y - 8} width="12" height="16" rx="4" fill={veg ? accent : base} />
                    {!veg && <path d={`M${x - 3} ${y - 5}l5 3M${x - 3} ${y + 2}l5 3`} stroke="#2a0f05" strokeOpacity="0.5" strokeWidth="1.6" strokeLinecap="round" />}
                  </g>
                );
              })}
            </g>
          ))}
          <path d="M66 82a11 11 0 0 1 9-17z" fill="#dfe86a" stroke="#8fa82c" strokeWidth="1.5" />
        </>
      );
    case "chaat":
      return (
        <>
          <Plate rim="#dfe7e3" well="#f3f7f4" />
          {scatter(rand, 8, 18).map((p, i) => (
            <ellipse key={i} cx={p.x} cy={p.y} rx="10" ry="8.5" fill={base} stroke="#000" strokeOpacity="0.12" transform={`rotate(${p.a} ${p.x} ${p.y})`} />
          ))}
          <path d="M28 42c8-8 14 8 22 0s14 8 22 0M30 56c7-8 13 8 20 0s13 8 20 0" stroke={accent} strokeWidth="5" strokeLinecap="round" fill="none" />
          <path d="M30 49c8-5 13 6 21 0s13 5 19 0" stroke="#7a1f12" strokeWidth="2.6" strokeLinecap="round" fill="none" />
          <path d="M34 62c6-4 11 5 17 0s10 4 15 0" stroke="#4f8a3c" strokeWidth="2.4" strokeLinecap="round" fill="none" />
          {scatter(rand, 9, 24).map((p, i) => (
            <circle key={i} cx={p.x} cy={p.y} r="1.9" fill="#b5213a" />
          ))}
        </>
      );
    case "glass":
      return (
        <>
          <ellipse cx="50" cy="88" rx="24" ry="5" fill="#000" opacity="0.16" />
          <path d="M28 18h44l-6 66a6 6 0 0 1-6 5H40a6 6 0 0 1-6-5z" fill="#fff" opacity="0.5" />
          <path d="M30.5 30h39l-4.7 51a5 5 0 0 1-5 4.500H40.200a5 5 0 0 1-5-4.500z" fill={base} />
          <ellipse cx="50" cy="30" rx="19.5" ry="4.5" fill="#fff" opacity="0.55" />
          {scatter(rand, 6, 9).map((p, i) => (
            <circle key={i} cx={p.x} cy={r1(30 + (p.y - 50) / 4)} r="1.5" fill={accent} />
          ))}
          <path d="M37 40l3 36" stroke="#fff" strokeOpacity="0.6" strokeWidth="3" strokeLinecap="round" />
          <path d="M28 18h44" stroke="#fff" strokeOpacity="0.8" strokeWidth="2" strokeLinecap="round" />
        </>
      );
    default: // sweet
      return (
        <>
          <ellipse cx="50" cy="55" rx="37" ry="36" fill="#000" opacity="0.14" />
          <circle cx="50" cy="50" r="37" fill="#cdd6d2" />
          <circle cx="50" cy="50" r="31" fill={accent} opacity="0.85" />
          {[
            [40, 45],
            [60, 56],
          ].map(([x, y]) => (
            <g key={x}>
              <circle cx={x} cy={y} r="14" fill={base} />
              <ellipse cx={x - 4} cy={y - 5} rx="5" ry="3" fill="#fff" opacity="0.4" transform={`rotate(-30 ${x - 4} ${y - 5})`} />
            </g>
          ))}
          {scatter(rand, 7, 18).map((p, i) => (
            <rect key={i} x={p.x} y={p.y} width="4" height="1.8" rx="0.9" fill="#6f9b3c" transform={`rotate(${p.a} ${p.x} ${p.y})`} />
          ))}
        </>
      );
  }
}

export function DishArt({ art, name, className = "" }: { art: string; name: string; className?: string }) {
  const [kind = "sweet", base = "#c98a3a", accent = "#f5d9a0"] = art ? art.split(":") : [];
  return (
    <span
      aria-hidden="true"
      className={`block overflow-hidden ${className}`}
      style={{ background: `color-mix(in srgb, ${base} 26%, var(--sunken))` }}
    >
      <svg viewBox="2 2 96 96" className="size-full" preserveAspectRatio="xMidYMid meet">
        <Dish kind={kind} base={base} accent={accent} seed={name} />
      </svg>
    </span>
  );
}
