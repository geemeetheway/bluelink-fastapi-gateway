import { useEffect, useState } from "react";

/** Secondes écoulées depuis l'affichage. */
export function Elapsed() {
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <span className="elapsed" aria-hidden="true">
      {seconds} s
    </span>
  );
}
