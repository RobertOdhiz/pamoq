// ISO 3166-1 alpha-2. Names come from the browser (Intl.DisplayNames), so they're localised.
export const AFRICA = "DZ AO BJ BW BF BI CV CM CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW".split(" ");
export const WORLD = "AF AX AL AS AD AI AQ AG AR AM AW AU AT AZ BS BH BD BB BY BE BZ BM BT BO BQ BA BV BR IO BN BG KH CA KY CL CN CX CC CO CK CR HR CU CW CY CZ DK DM DO EC SV EE FK FO FJ FI FR GF PF TF GE DE GI GR GL GD GP GU GT GG GY HT HM VA HN HK HU IS IN ID IR IQ IE IM IL IT JM JP JE JO KZ KI KP KR KW KG LA LV LB LI LT LU MO MY MV MT MH MQ YT MX FM MD MC MN ME MS MM NR NP NL NC NZ NI NU NF MK MP NO OM PK PW PS PA PG PY PE PH PN PL PT PR QA RE RO RU BL SH KN LC MF PM VC WS SM SA RS SG SX SK SI SB GS ES LK SR SJ SE CH SY TW TJ TH TL TK TO TT TR TM TC TV UA AE GB US UM UY UZ VU VE VN VG VI WF EH YE".split(" ");

export function countryName(code: string): string {
  try { return new Intl.DisplayNames(["en"], { type: "region" }).of(code) ?? code; } catch { return code; }
}

export function sortedByName(codes: string[]): string[] {
  return [...codes].sort((a, b) => countryName(a).localeCompare(countryName(b)));
}

// Time zones say more about where someone is than language does (many Africans browse in en-US)
const TZ: Record<string, string> = {
  Nairobi: "KE", Lagos: "NG", Johannesburg: "ZA", Accra: "GH", Kampala: "UG", Dar_es_Salaam: "TZ",
  Kigali: "RW", Addis_Ababa: "ET", Cairo: "EG", Casablanca: "MA", Algiers: "DZ", Tunis: "TN",
  Abidjan: "CI", Dakar: "SN", Douala: "CM", Kinshasa: "CD", Lubumbashi: "CD", Luanda: "AO",
  Lusaka: "ZM", Harare: "ZW", Maputo: "MZ", Windhoek: "NA", Gaborone: "BW", Khartoum: "SD",
  Juba: "SS", Mogadishu: "SO", Djibouti: "DJ", Asmara: "ER", Bamako: "ML", Ouagadougou: "BF",
  Niamey: "NE", Conakry: "GN", Freetown: "SL", Monrovia: "LR", Lome: "TG", "Porto-Novo": "BJ",
  Libreville: "GA", Malabo: "GQ", Brazzaville: "CG", Bangui: "CF", Ndjamena: "TD", Blantyre: "MW",
  Maseru: "LS", Mbabane: "SZ", Tripoli: "LY", Nouakchott: "MR", Banjul: "GM", Bissau: "GW",
  Sao_Tome: "ST", Bujumbura: "BI", Antananarivo: "MG", Mauritius: "MU", Comoro: "KM", Mahe: "SC",
  Cape_Verde: "CV",
};

// Best guess from the time zone, then the browser language (e.g. en-KE → KE); the user confirms it
export function guessCountry(): string {
  try {
    const city = Intl.DateTimeFormat().resolvedOptions().timeZone.split("/").pop() ?? "";
    if (TZ[city]) return TZ[city];
    const region = new Intl.Locale(navigator.language).maximize().region;
    return region && (AFRICA.includes(region) || WORLD.includes(region)) ? region : "";
  } catch { return ""; }
}
