import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { shortDay } from "../format";

export interface Point {
  /** Premier jour, AAAA-MM-JJ */
  day: string;
  value: number | null;
  /** Part de la valeur en échec */
  failed?: number;
}

interface Props {
  title: string;
  /** Chiffre principal de la période, à côté du titre */
  total: string;
  kind: "bar" | "line";
  points: Point[];
  format: (value: number) => string;
  /** Échelle imposée; sinon, à partir de zéro */
  domain?: [number, number];
  /** Ligne pointillée, dite dans `total` */
  limit?: number;
  /** Chaque point couvre une semaine */
  weekly?: boolean;
}

const HEIGHT = 168;
const TOP = 10;
const BOTTOM = 24;
const LEFT = 40;
const MAX_BAR = 24;
const GAP = 2;

/** Graduations rondes : trois ou quatre au plus. */
function ticks(low: number, high: number): number[] {
  const span = high - low || 1;
  const power = 10 ** Math.floor(Math.log10(span / 3));
  const step = [1, 2, 5, 10].map((n) => n * power).find((size) => span / size <= 4)!;
  const count = Math.ceil((high - low) / step - 1e-9);
  return Array.from({ length: count + 1 }, (_, index) => low + index * step);
}

export function DailyChart(props: Props) {
  const { title, total, kind, points, format, domain, limit, weekly = false } = props;
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(frame.current!);
    return () => observer.disconnect();
  }, []);

  const values = points.map((point) => point.value).filter((value) => value != null);
  const hasFailures = points.some((point) => point.failed);
  const label = (point: Point) => {
    const day = shortDay.format(new Date(`${point.day}T12:00`));
    return weekly ? `Semaine du ${day}` : day;
  };

  function onKey(event: KeyboardEvent) {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    const from = active ?? (move > 0 ? -1 : points.length);
    setActive(Math.min(Math.max(from + move, 0), points.length - 1));
  }

  const marks = [];
  let grid: number[] = [];
  let y = (value: number) => value;
  const slot = Math.max(width - LEFT, 0) / points.length;
  const x = (index: number) => LEFT + slot * (index + 0.5);

  if (width > 0 && values.length > 0) {
    grid = ticks(domain?.[0] ?? 0, domain?.[1] ?? Math.max(...values, 1));
    const [low, high] = [grid[0], grid.at(-1)!];
    y = (value) => TOP + (1 - (value - low) / (high - low)) * (HEIGHT - TOP - BOTTOM);
    marks.push(
      kind === "bar" ? (
        <Bars key="bars" points={points} x={x} y={y} slot={slot} active={active} />
      ) : (
        <Line key="line" points={points} x={x} y={y} />
      ),
    );
  }

  const point = active == null ? null : points[active];
  return (
    <figure className="chart">
      <figcaption>
        <h3>{title}</h3>
        <strong>{total}</strong>
      </figcaption>
      {hasFailures && (
        <p className="legend">
          <span className="key" /> Réussies
          <span className="key failed" /> Échouées
        </p>
      )}
      <div ref={frame} className="chart-frame">
        {values.length === 0 ? (
          <p className="muted">Aucune donnée sur cette période.</p>
        ) : (
          <svg
            width={width}
            height={HEIGHT}
            role="img"
            aria-label={`${title}, ${total}. Les flèches parcourent les jours.`}
            tabIndex={0}
            onKeyDown={onKey}
            onBlur={() => setActive(null)}
            onPointerLeave={() => setActive(null)}
            onPointerMove={(event) => {
              const left = event.currentTarget.getBoundingClientRect().left;
              const index = Math.floor((event.clientX - left - LEFT) / slot);
              setActive(index >= 0 && index < points.length ? index : null);
            }}
          >
            {grid.map((value) => (
              <g key={value} className="grid">
                <line x1={LEFT} x2={width} y1={y(value)} y2={y(value)} />
                <text x={LEFT - 8} y={y(value)} dy="0.32em" textAnchor="end">
                  {compact.format(value)}
                </text>
              </g>
            ))}
            {[0, Math.floor((points.length - 1) / 2), points.length - 1].map(
              (index, place) => (
                <text
                  key={index}
                  className="day"
                  x={place === 0 ? LEFT : place === 2 ? width : x(index)}
                  y={HEIGHT - 6}
                  textAnchor={(["start", "middle", "end"] as const)[place]}
                >
                  {shortDay.format(new Date(`${points[index].day}T12:00`))}
                </text>
              ),
            )}
            {limit != null && (
              <line className="limit" x1={LEFT} x2={width} y1={y(limit)} y2={y(limit)} />
            )}
            {kind === "line" && active != null && (
              <line
                className="cursor"
                x1={x(active)}
                x2={x(active)}
                y1={TOP}
                y2={HEIGHT - BOTTOM}
              />
            )}
            {marks}
            {kind === "line" && active != null && point?.value != null && (
              <circle className="dot" cx={x(active)} cy={y(point.value)} r={5} />
            )}
          </svg>
        )}
        {active != null && point && (
          <div
            className="tooltip"
            role="status"
            style={{ left: `clamp(4.5rem, ${x(active)}px, calc(100% - 4.5rem))` }}
          >
            <strong>{point.value == null ? "Aucune donnée" : format(point.value)}</strong>
            {!!point.failed && <span>dont {point.failed} en échec</span>}
            <span className="muted">{label(point)}</span>
          </div>
        )}
      </div>
      {values.length > 0 && (
        <details>
          <summary>Voir les chiffres</summary>
          <div className="numbers">
            <table>
              <tbody>
                {points.map((item) => (
                  <tr key={item.day}>
                    <th scope="row">{label(item)}</th>
                    <td>
                      {item.value == null ? "—" : format(item.value)}
                      {!!item.failed && `, ${item.failed} en échec`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </figure>
  );
}

const compact = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 1 });

interface MarkProps {
  points: Point[];
  x: (index: number) => number;
  y: (value: number) => number;
}

function Bars({
  points,
  x,
  y,
  slot,
  active,
}: MarkProps & { slot: number; active: number | null }) {
  const width = Math.max(Math.min(slot - GAP, MAX_BAR), 1);
  const base = y(0);
  return points.map((point, index) => {
    if (!point.value) return null;
    const left = x(index) - width / 2;
    const failed = point.failed ?? 0;
    const split = y(point.value - failed);
    const top = y(point.value);
    // Un échec reste visible, même perdu parmi des centaines de réussites.
    const failedHeight = failed ? Math.max(split - top, 3) : 0;
    const okTop = failed ? top + failedHeight + GAP : top;
    return (
      <g key={point.day} className={index === active ? "active" : undefined}>
        {okTop < base && (
          <path className="mark" d={column(left, okTop, width, base, failed ? 0 : 4)} />
        )}
        {failed > 0 && (
          <path className="mark failed" d={column(left, top, width, top + failedHeight, 4)} />
        )}
      </g>
    );
  });
}

/** Colonne aux coins arrondis en haut seulement */
function column(left: number, top: number, width: number, bottom: number, radius: number) {
  const r = Math.min(radius, width / 2, bottom - top);
  return (
    `M${left} ${bottom}V${top + r}Q${left} ${top} ${left + r} ${top}` +
    `H${left + width - r}Q${left + width} ${top} ${left + width} ${top + r}V${bottom}Z`
  );
}

/** Relie les jours connus. Un jour sans donnée ne vaut pas zéro. */
function Line({ points, x, y }: MarkProps) {
  const known = points.flatMap(({ value }, index) =>
    value == null ? [] : [`${x(index)} ${y(value)}`],
  );
  if (known.length === 1) {
    const [cx, cy] = known[0].split(" ");
    return <circle className="dot" cx={cx} cy={cy} r={4} />;
  }
  return <path className="line" d={`M${known.join("L")}`} />;
}
