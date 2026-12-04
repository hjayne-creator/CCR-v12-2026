/** Normalize baseline/draft compare text so both columns share one plain format. */
export function normalizeCompareText(text: string, section = ""): string {
  const sectionKey = (section || "").toLowerCase();
  const raw = (text || "").replace(/\r\n/g, "\n").trim();
  if (!raw || raw === "—") return raw;

  let cleaned = raw
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, "$1");

  const linesOut: string[] = [];
  for (const line of cleaned.split("\n")) {
    const s = line.trim();
    if (!s) {
      if (sectionKey === "specifications") continue;
      if (linesOut.length && linesOut[linesOut.length - 1] !== "") linesOut.push("");
      continue;
    }

    if (s.startsWith("|") && s.endsWith("|")) {
      const cells = s
        .replace(/^\|/, "")
        .replace(/\|$/, "")
        .split("|")
        .map((c) => c.trim());
      if (cells.every((c) => /^:?-{3,}:?$/.test(c || ""))) continue;
      if (cells.length >= 2 && cells[0] && cells[1]) {
        linesOut.push(`${cells[0]}: ${cells[1]}`);
      }
      continue;
    }

    const bullet = s.match(/^[-*•]\s+(.*)$/);
    let body = (bullet ? bullet[1] : s).trim();

    if (/^[A-Za-z][A-Za-z0-9 &/+\-]{1,40}:$/.test(body)) {
      linesOut.push(body.replace(/:$/, ""));
      continue;
    }

    const labeled = body.match(/^([^:—\n]{1,80}?)\s*:\s+(.+)$/);
    if (labeled && ["", "features", "overview", "site_benefits"].includes(section)) {
      body = `${labeled[1].trim()} — ${labeled[2].trim()}`;
    }

    if (sectionKey === "features" || sectionKey === "site_benefits" || (!!bullet && sectionKey !== "specifications")) {
      if (!body.startsWith("- ")) body = `- ${body}`;
    }
    linesOut.push(body);
  }

  const compact: string[] = [];
  for (const line of linesOut) {
    if (line === "" && (!compact.length || compact[compact.length - 1] === "")) continue;
    compact.push(line);
  }

  // Features: keep blank lines between items (match baseline readability)
  if (sectionKey === "features") {
    const spaced: string[] = [];
    for (const line of compact) {
      if (!line) continue;
      if (spaced.length) spaced.push("");
      spaced.push(line);
    }
    return spaced.join("\n").trim();
  }

  return compact.join("\n").trim();
}
