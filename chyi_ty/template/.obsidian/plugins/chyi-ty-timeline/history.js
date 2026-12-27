// The one place that decides which historical events stand behind a timeline.
// A page says only `> HISTORY <first year> <last year> [areas of birth]`.

function historyLines(events, first, last, areas) {
  const lemko = areas.includes("lemko");
  const lemkoOnly = lemko && areas.every((a) => a === "lemko");
  return events
    .filter((h) => {
      const year = (date) => Number(date.slice(0, 4));
      if (year(h.to || h.from) < first || year(h.from) > last) return false;
      if (h.area === "lemko") return lemko;
      // Lemko land was not in the Russian Empire, and not in the USSR before 1945
      if (lemkoOnly && (h.area === "russia" || (h.area === "ussr" && year(h.from) < 1945))) return false;
      return true;
    })
    .map((h) => {
      const color = h.color ? `#${h.color} ` : "";
      return h.to ? `@ [${h.from}~${h.to}] ${color}${h.uk}` : `= [${h.from}] ${h.uk}`;
    });
}

function expand(source, events) {
  return source
    .split("\n")
    .flatMap((line) => {
      const m = line.match(/^> HISTORY (\d{4}) (\d{4})(.*)$/);
      if (!m) return [line];
      return historyLines(events, Number(m[1]), Number(m[2]), m[3].trim().split(/\s+/).filter(Boolean));
    })
    .join("\n");
}

module.exports = { expand };
