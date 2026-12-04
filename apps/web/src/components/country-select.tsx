"use client";

import { useEffect, useState } from "react";
import { AFRICA, WORLD, countryName, guessCountry, sortedByName } from "@/lib/countries";

// Country names come from the browser's own language data, which differs from the server's
// (e.g. "Falkland Islands" vs "Falkland Islands (Islas Malvinas)"), so the list is built in the
// browser only: rendering it on the server too would make the page fail to hydrate.
export function CountrySelect({ value, onChange, guess = false, className = "" }:
  { value: string; onChange: (v: string) => void; guess?: boolean; className?: string }) {
  const [lists, setLists] = useState<{ africa: string[]; world: string[] } | null>(null);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- browser-only data after mount
    setLists({ africa: sortedByName(AFRICA), world: sortedByName(WORLD) });
    if (guess && !value) onChange(guessCountry());
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on mount
  }, []);
  return (
    <select required value={value} onChange={(e) => onChange(e.target.value)} autoComplete="country"
      className={className || "rounded-lg border border-line bg-surface px-3 py-2.5 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"}>
      <option value="" disabled>Choose your country</option>
      {lists && <>
        <optgroup label="Africa">{lists.africa.map((c) => <option key={c} value={c}>{countryName(c)}</option>)}</optgroup>
        <optgroup label="Rest of the world">{lists.world.map((c) => <option key={c} value={c}>{countryName(c)}</option>)}</optgroup>
      </>}
    </select>
  );
}
