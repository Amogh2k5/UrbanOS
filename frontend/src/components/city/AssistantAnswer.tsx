/**
 * Lays an assistant reply out for reading: one row per sentence, or the reply's
 * own lines when it has them, with figures picked out. Apart from making timestamps readable, the wording is never
 * changed, and everything is rendered as plain text.
 */

/** Sentence ends followed by a capital letter, so "52.1%" stays whole. */
const SENTENCE_BREAK = /(?<=[.!?])\s+(?=[A-Z])/;

/** Money and measurements. Dates and years are left alone. Risk words stay
 * plain, so lime never reads as a status. */
const HIGHLIGHT =
  /(S\$\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:%|°C|km\/h|km²|MWp|MW\b|mm\b|(?:µ|μ)g\/m³|micrograms per cubic met(?:re|er)|degrees Celsius|million tonnes))/g;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Only Singapore-time stamps, so the clock time can be shown as written. */
const SG_TIMESTAMP = /(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?\+08:00/g;

function readableTimes(text: string): string {
  return text.replace(
    SG_TIMESTAMP,
    (_match, year, month, day, time) =>
      `${Number(day)} ${MONTHS[Number(month) - 1]} ${year}, ${time}`
  );
}

function Highlighted({ text }: { text: string }) {
  // split() with a capturing group puts the matches at the odd positions.
  return (
    <>
      {text.split(HIGHLIGHT).map((part, i) =>
        i % 2 ? (
          <strong key={i} className="font-semibold text-[#c6e75a]">
            {part}
          </strong>
        ) : (
          part
        )
      )}
    </>
  );
}

export default function AssistantAnswer({ text }: { text: string }) {
  // A reply that already has lines (a list of sales, say) keeps its own layout.
  const lines = readableTimes(text.trim()).split("\n").map((line) => line.trim()).filter(Boolean);
  if (lines.length > 1) {
    return (
      <div className="space-y-1.5">
        {lines.map((line, i) => {
          const item = line.startsWith("- ");
          return (
            <p key={i} className={item ? "flex gap-2 pl-2" : undefined}>
              {item && <span aria-hidden="true" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#c6e75a]" />}
              <span>
                <Highlighted text={item ? line.slice(2) : line} />
              </span>
            </p>
          );
        })}
      </div>
    );
  }
  const sentences = readableTimes(text.trim()).split(SENTENCE_BREAK);
  if (sentences.length < 2) {
    return <Highlighted text={sentences[0] ?? ""} />;
  }
  return (
    <ul className="space-y-1.5">
      {sentences.map((sentence, i) => (
        <li key={i} className="flex gap-2">
          <span aria-hidden="true" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#c6e75a]" />
          <span>
            <Highlighted text={sentence} />{" "}
          </span>
        </li>
      ))}
    </ul>
  );
}
