import { useId } from "react";
import { Field } from "../Form";

const NETWORKS = [
  "Circuit électrique",
  "ChargePoint",
  "Electrify Canada",
  "EVduty",
  "FLO",
  "Petro-Canada",
  "Shell Recharge",
  "Tesla",
];

interface Props {
  value: string;
  onChange: (network: string) => void;
  hint?: string;
}

export function NetworkField({ value, onChange, hint }: Props) {
  const list = useId();
  return (
    <>
      <Field
        label="Réseau"
        hint={hint}
        maxLength={40}
        list={list}
        value={value}
        onChange={onChange}
      />
      <datalist id={list}>
        {NETWORKS.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
    </>
  );
}
