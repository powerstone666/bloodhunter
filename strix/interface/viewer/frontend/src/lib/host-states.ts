/** How far the scan got with a host, in the order the coverage page lists them. */
export const HOST_STATES = [
  { id: "finding", label: "Has a finding", bg: "bg-critical", text: "text-critical", checked: true },
  { id: "tested", label: "Tested this run", bg: "bg-primary", text: "text-primary", checked: true },
  { id: "earlier", label: "Tested earlier", bg: "bg-low", text: "text-low", checked: true },
  { id: "in_progress", label: "In progress", bg: "bg-medium", text: "text-medium", checked: false },
  { id: "unchecked", label: "Not checked", bg: "bg-line-strong", text: "text-muted", checked: false },
  { id: "unreachable", label: "Unreachable", bg: "bg-subtle", text: "text-subtle", checked: false },
] as const;
