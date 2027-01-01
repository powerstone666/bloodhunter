export interface ParsedFencedCode {
  language?: string;
  code: string;
}

const FENCE_RE = /^```([^\n`]*)\r?\n([\s\S]*?)\r?\n?```$/;

/**
 * Agent-generated `poc_script_code` is stored wrapped in a markdown code fence
 * that carries the language, e.g.
 *
 *     ```python
 *     import requests
 *     ```
 *
 * Renderers that show the value as bare code must not display the fence lines
 * literally. This extracts the inner code and the fence's language tag. Returns
 * the input unchanged (no language) when it isn't fenced.
 */
/**
 * `poc_script_code` sometimes holds several fenced blocks back to back (one
 * per language the agent tried, or numbered steps) rather than a single
 * fence. Splitting them keeps each one readable and separately copyable
 * instead of one script with stray ``` lines inside it.
 */
export function parseFencedBlocks(raw: string | null | undefined): ParsedFencedCode[] {
  if (!raw) return [];
  const re = /```([^\n`]*)\r?\n([\s\S]*?)\r?\n?```/g;
  const blocks: ParsedFencedCode[] = [];
  let match: RegExpExecArray | null;
  while ((match = re.exec(raw))) {
    const info = match[1].trim();
    const code = match[2].trim();
    if (code) blocks.push({ language: info ? info.split(/\s+/)[0] : undefined, code });
  }
  // Not fenced at all: treat the whole thing as one unlabelled block.
  return blocks.length ? blocks : [{ code: raw.trim() }];
}

export function parseFencedCode(raw: string | null | undefined): ParsedFencedCode {
  if (!raw) return { code: "" };
  const match = FENCE_RE.exec(raw.trim());
  if (!match) return { code: raw };
  const info = match[1].trim();
  const language = info ? info.split(/\s+/)[0] : undefined;
  return { language: language || undefined, code: match[2] };
}

/** `poc_script_code` rendered back into clean, separately-fenced markdown —
 * never nested inside another fence, which breaks on paste. */
export function renderFencedBlocks(raw: string | null | undefined): string {
  return parseFencedBlocks(raw)
    .map((b) => `\`\`\`${b.language ?? ""}\n${b.code}\n\`\`\``)
    .join("\n\n");
}
