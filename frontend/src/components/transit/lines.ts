// Station codes come from LTA's live crowd feed. Names were copied from
// Wikipedia's MRT and LRT station lists on 1 December 2026, because the crowd
// feed sends codes only.

export interface Station {
  code: string;
  name: string;
  /** Listed in LTA's feed but not carrying passengers yet. */
  notOpen?: boolean;
}

export interface RailLine {
  id: string;
  name: string;
  color: string;
  /** Text colour that stays readable on the line colour. */
  ink: string;
  /** Codes LTA may use for this line in alerts and lift notices. */
  aliases: string[];
  stations: Station[];
}

const numbered = (prefix: string, names: string, start = 1): Station[] =>
  names.split("|").map((name, index) => ({ code: `${prefix}${start + index}`, name }));

// Stations the feed lists but that were not open on 1 December 2026. The feed
// reports some of them as "high" crowding, so their levels are never shown.
const NOT_OPEN = new Set(["DT36", "DT37", "TE10", "TE21", "TE22A", "TE30", "TE31"]);
const withClosures = (stations: Station[]): Station[] =>
  stations.map((s) => (NOT_OPEN.has(s.code) ? { ...s, notOpen: true } : s));

export const LINES: RailLine[] = [
  {
    id: "NSL", name: "North South Line", color: "#d42e12", ink: "#ffffff", aliases: ["NSL", "NS"],
    stations: [
      ...numbered("NS", "Jurong East|Bukit Batok|Bukit Gombak|Choa Chu Kang|Yew Tee"),
      ...numbered("NS", "Kranji|Marsiling|Woodlands|Admiralty|Sembawang|Canberra|Yishun|Khatib|Yio Chu Kang|Ang Mo Kio|Bishan|Braddell|Toa Payoh|Novena|Newton|Orchard|Somerset|Dhoby Ghaut|City Hall|Raffles Place|Marina Bay|Marina South Pier", 7),
    ],
  },
  {
    id: "EWL", name: "East West Line", color: "#009645", ink: "#ffffff", aliases: ["EWL", "EW", "CGL", "CG"],
    stations: [
      ...numbered("EW", "Pasir Ris|Tampines|Simei|Tanah Merah|Bedok|Kembangan|Eunos|Paya Lebar|Aljunied|Kallang|Lavender|Bugis|City Hall|Raffles Place|Tanjong Pagar|Outram Park|Tiong Bahru|Redhill|Queenstown|Commonwealth|Buona Vista|Dover|Clementi|Jurong East|Chinese Garden|Lakeside|Boon Lay|Pioneer|Joo Koon|Gul Circle|Tuas Crescent|Tuas West Road|Tuas Link"),
      ...numbered("CG", "Expo|Changi Airport"),
    ],
  },
  {
    id: "NEL", name: "North East Line", color: "#9900aa", ink: "#ffffff", aliases: ["NEL", "NE"],
    stations: [
      { code: "NE1", name: "HarbourFront" },
      ...numbered("NE", "Outram Park|Chinatown|Clarke Quay|Dhoby Ghaut|Little India|Farrer Park|Boon Keng|Potong Pasir|Woodleigh|Serangoon|Kovan|Hougang|Buangkok|Sengkang|Punggol|Punggol Coast", 3),
    ],
  },
  {
    id: "CCL", name: "Circle Line", color: "#fa9e0d", ink: "#191d27", aliases: ["CCL", "CC", "CEL", "CE"],
    stations: [
      ...numbered("CC", "Dhoby Ghaut|Bras Basah|Esplanade|Promenade|Nicoll Highway|Stadium|Mountbatten|Dakota|Paya Lebar|MacPherson|Tai Seng|Bartley|Serangoon|Lorong Chuan|Bishan|Marymount|Caldecott"),
      ...numbered("CC", "Botanic Gardens|Farrer Road|Holland Village|Buona Vista|one-north|Kent Ridge|Haw Par Villa|Pasir Panjang|Labrador Park|Telok Blangah|HarbourFront|Keppel|Cantonment|Prince Edward Road|Marina Bay|Bayfront", 19),
    ],
  },
  {
    id: "DTL", name: "Downtown Line", color: "#005ec4", ink: "#ffffff", aliases: ["DTL", "DT"],
    stations: withClosures(numbered("DT", "Bukit Panjang|Cashew|Hillview|Hume|Beauty World|King Albert Park|Sixth Avenue|Tan Kah Kee|Botanic Gardens|Stevens|Newton|Little India|Rochor|Bugis|Promenade|Bayfront|Downtown|Telok Ayer|Chinatown|Fort Canning|Bencoolen|Jalan Besar|Bendemeer|Geylang Bahru|Mattar|MacPherson|Ubi|Kaki Bukit|Bedok North|Bedok Reservoir|Tampines West|Tampines|Tampines East|Upper Changi|Expo|Xilin|Sungei Bedok")),
  },
  {
    id: "TEL", name: "Thomson-East Coast Line", color: "#9d5b25", ink: "#ffffff", aliases: ["TEL", "TE"],
    stations: withClosures([
      ...numbered("TE", "Woodlands North|Woodlands|Woodlands South|Springleaf|Lentor|Mayflower|Bright Hill|Upper Thomson|Caldecott|Mount Pleasant|Stevens|Napier|Orchard Boulevard|Orchard|Great World|Havelock|Outram Park|Maxwell|Shenton Way|Marina Bay|Marina South|Gardens by the Bay"),
      { code: "TE22A", name: "Founders' Memorial" },
      ...numbered("TE", "Tanjong Rhu|Katong Park|Tanjong Katong|Marine Parade|Marine Terrace|Siglap|Bayshore|Bedok South|Sungei Bedok", 23),
    ]),
  },
  {
    id: "BPL", name: "Bukit Panjang LRT", color: "#5f6f62", ink: "#ffffff", aliases: ["BPL", "BP", "BPLRT"],
    stations: numbered("BP", "Choa Chu Kang|South View|Keat Hong|Teck Whye|Phoenix|Bukit Panjang|Petir|Pending|Bangkit|Fajar|Segar|Jelapang|Senja"),
  },
  {
    id: "SLRT", name: "Sengkang LRT", color: "#5f6f62", ink: "#ffffff", aliases: ["SLRT", "STL", "SKLRT", "SK"],
    stations: [
      { code: "STC", name: "Sengkang" },
      ...numbered("SE", "Compassvale|Rumbia|Bakau|Kangkar|Ranggung"),
      ...numbered("SW", "Cheng Lim|Farmway|Kupang|Thanggam|Fernvale|Layar|Tongkang|Renjong"),
    ],
  },
  {
    id: "PLRT", name: "Punggol LRT", color: "#5f6f62", ink: "#ffffff", aliases: ["PLRT", "PTL", "PGLRT", "PG"],
    stations: [
      { code: "PTC", name: "Punggol" },
      ...numbered("PE", "Cove|Meridian|Coral Edge|Riviera|Kadaloor|Oasis|Damai"),
      ...numbered("PW", "Sam Kee|Teck Lee|Punggol Point|Samudera|Nibong|Sumang|Soo Teck"),
    ],
  },
];

export interface AlertSegment {
  line: string;
  direction: string | null;
  stations: string[];
  free_public_bus: string | null;
  shuttle: string | null;
}

/** Whether an LTA disruption segment concerns this line. */
export function segmentMatches(segment: AlertSegment, line: RailLine): boolean {
  if (segment.line) return line.aliases.includes(segment.line.toUpperCase());
  return segment.stations.some((code) => line.stations.some((s) => s.code === code));
}
