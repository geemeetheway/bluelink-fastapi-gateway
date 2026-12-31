interface Props {
  periods: { days: number; label: string }[];
  days: number;
  onChange: (days: number) => void;
}

export function PeriodPicker({ periods, days, onChange }: Props) {
  return (
    <div className="choices periods" role="radiogroup" aria-label="Période">
      {periods.map((period) => (
        <label key={period.days}>
          <input
            type="radio"
            name="admin-period"
            checked={days === period.days}
            onChange={() => onChange(period.days)}
          />
          <span>{period.label}</span>
        </label>
      ))}
    </div>
  );
}
