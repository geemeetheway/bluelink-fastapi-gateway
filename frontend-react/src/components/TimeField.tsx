interface Props {
  label: string;
  /** HH:MM ou HH:MM:SS */
  value: string;
  onChange: (at: string) => void;
}

export function TimeField({ label, value, onChange }: Props) {
  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="time"
        value={value.slice(0, 5)}
        onChange={(event) => event.target.value && onChange(event.target.value)}
        required
      />
    </label>
  );
}
