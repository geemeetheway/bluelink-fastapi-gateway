const DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];

interface Props {
  label: string;
  /** 0 = lundi */
  days: number[];
  onChange: (days: number[]) => void;
}

export function WeekDays({ label, days, onChange }: Props) {
  return (
    <div className="choices week" role="group" aria-label={label}>
      {DAYS.map((day, index) => (
        <label key={day}>
          <input
            type="checkbox"
            aria-label={day}
            checked={days.includes(index)}
            onChange={(event) =>
              onChange(
                event.target.checked
                  ? [...days, index].sort()
                  : days.filter((known) => known !== index),
              )
            }
          />
          <span>{day[0].toUpperCase()}</span>
        </label>
      ))}
    </div>
  );
}
