import type { LoadedRun } from "@/data/serverSource";

function triggerDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function downloadRunJson(run: LoadedRun) {
  const name = run.summary.runName ?? run.summary.runId ?? "bloodhunter-run";
  triggerDownload(
    `${name}.json`,
    JSON.stringify({ summary: run.summary, vulnerabilities: run.vulnerabilities, raw: run.raw }, null, 2),
    "application/json"
  );
}

export function downloadRunMarkdown(run: LoadedRun) {
  const name = run.summary.runName ?? run.summary.runId ?? "bloodhunter-run";
  const lines = [`# BloodHunter Report: ${name}`, "", run.reportMarkdown ?? "", "", `## Findings (${run.vulnerabilities.length})`];
  for (const v of run.vulnerabilities) {
    lines.push(
      `\n### [${v.severity.toUpperCase()}] ${v.title}`,
      v.target ? `- **Target:** \`${v.target}\`` : "",
      v.endpoint ? `- **Endpoint:** \`${v.endpoint}\`` : "",
      v.description ? `\n${v.description}` : "",
      v.poc_description ? `\n**PoC:** ${v.poc_description}` : "",
      v.remediation_steps ? `\n**Remediation:** ${v.remediation_steps}` : ""
    );
  }
  triggerDownload(`${name}.md`, lines.filter(Boolean).join("\n"), "text/markdown");
}
