interface Props {
  level: number | null;
  limit: number | null;
  charging: boolean;
}

const COLUMNS = 20;
const ROWS = 5;
const PITCH = 10;
const CELL = 8;

/** Cent carrés, un par pour cent. Au-delà de la limite de recharge, ils sont vides. */
export function BatteryGauge({ level, limit, charging }: Props) {
  const filled = level ?? 0;
  const ceiling = limit ?? 100;
  const label =
    level == null
      ? "Niveau de batterie inconnu"
      : `Batterie à ${level} %${limit == null ? "" : `, limite de recharge lente à ${limit} %`}`;

  return (
    <div className="gauge" data-low={level != null && level <= 20} data-charging={charging}>
      <svg
        viewBox={`0 0 ${COLUMNS * PITCH - (PITCH - CELL)} ${ROWS * PITCH - (PITCH - CELL)}`}
        role="img"
        aria-label={label}
      >
        {Array.from({ length: COLUMNS * ROWS }, (_, index) => {
          const column = Math.floor(index / ROWS);
          const row = ROWS - 1 - (index % ROWS);
          const percent = index + 1;
          const state = percent <= filled ? "on" : percent <= ceiling ? "room" : "over";
          // Le contour est tracé à cheval sur le bord : on le rentre dans le carré.
          const inset = state === "over" ? 0.5 : 0;
          return (
            <rect
              key={index}
              className={state}
              x={column * PITCH + inset}
              y={row * PITCH + inset}
              width={CELL - 2 * inset}
              height={CELL - 2 * inset}
              rx={1}
              style={
                charging && state === "room"
                  ? { animationDelay: `${(column - Math.floor(filled / ROWS)) * 120}ms` }
                  : undefined
              }
            />
          );
        })}
      </svg>
      {limit != null && (
        <span className="gauge-limit" style={{ left: `${limit}%` }} aria-hidden="true">
          Limite {limit} %
        </span>
      )}
    </div>
  );
}
