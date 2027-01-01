import { useState, useSyncExternalStore } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

const onResize = (notify: () => void) => {
  window.addEventListener("resize", notify);
  return () => window.removeEventListener("resize", notify);
};

/** How many rows of `rowHeight` px fit the window once `reserved` px of chrome is taken. */
export function useRows(rowHeight: number, reserved: number, min = 10) {
  return useSyncExternalStore(onResize, () => Math.max(min, Math.floor((window.innerHeight - reserved) / rowHeight)));
}

/** One page of `items`. Goes back to the first page when `resetKey` changes. */
export function usePage<T>(items: readonly T[], size = 10, resetKey = "") {
  const [state, setState] = useState({ page: 0, resetKey });
  const pages = Math.max(1, Math.ceil(items.length / size));
  // Clamped, so a list that shrinks during a live scan never shows an empty page.
  const page = state.resetKey === resetKey ? Math.min(state.page, pages - 1) : 0;
  return {
    items: items.slice(page * size, (page + 1) * size),
    pager: {
      page,
      pages,
      size,
      total: items.length,
      onChange: (next: number) => setState({ page: next, resetKey }),
    },
  };
}

export function Pagination({ label, page, pages, size, total, onChange }: ReturnType<typeof usePage>["pager"] & { label: string }) {
  if (pages === 1) return null;
  return (
    <nav className="flex items-center justify-between gap-2 pt-3" aria-label={`${label} pages`}>
      <p className="text-sm text-muted tabular-nums">
        {page * size + 1}–{Math.min(total, (page + 1) * size)} of {total}
      </p>
      <div className="flex items-center gap-1">
        <button type="button" className="btn btn-ghost btn-icon" disabled={page === 0} onClick={() => onChange(page - 1)} aria-label="Previous page" title="Previous page">
          <ChevronLeft className="h-5 w-5" aria-hidden="true" />
        </button>
        <span className="text-sm text-muted tabular-nums">
          {page + 1}/{pages}
        </span>
        <button type="button" className="btn btn-ghost btn-icon" disabled={page === pages - 1} onClick={() => onChange(page + 1)} aria-label="Next page" title="Next page">
          <ChevronRight className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}
