import Button from './Button';
import CustomSelect from './CustomSelect';

function buildPageNumbers(currentPage, totalPages) {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }
  const pages = [1];
  const left = Math.max(2, currentPage - 1);
  const right = Math.min(totalPages - 1, currentPage + 1);

  if (left > 2) pages.push('ellipsis-left');
  for (let p = left; p <= right; p += 1) pages.push(p);
  if (right < totalPages - 1) pages.push('ellipsis-right');
  pages.push(totalPages);
  return pages;
}

/**
 * Shared pagination bar reused across HireSense tables and lists.
 * Supports optional rows-per-page selector and numbered page navigation.
 */
export default function Pagination({
  page = 1,
  pageSize = 20,
  total = 0,
  itemLabel = 'record',
  onPageChange,
  pageSizeOptions,
  onPageSizeChange,
  extraSummary = '',
}) {
  if (total <= 0) return null;

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const startIdx = (safePage - 1) * pageSize + 1;
  const endIdx = Math.min(total, safePage * pageSize);
  const plural = total === 1 ? itemLabel : `${itemLabel}s`;
  const pageTokens = buildPageNumbers(safePage, totalPages);

  return (
    <div className="pagination" role="navigation" aria-label={`${itemLabel} pagination`}>
      <div className="pagination-meta">
        <span className="subtle">
          Showing <b>{startIdx}–{endIdx}</b> of <b>{total}</b> {plural}
          {extraSummary ? ` · ${extraSummary}` : ''}
        </span>

        {pageSizeOptions && onPageSizeChange && (
          <div className="pagination-size-wrap">
            <span className="subtle" style={{ fontSize: '12px' }}>Rows:</span>
            <CustomSelect
              size="sm"
              ariaLabel="Rows per page"
              value={String(pageSize)}
              onChange={(val) => onPageSizeChange(Number(val))}
              options={pageSizeOptions.map((n) => ({
                value: String(n),
                label: `${n} / page`,
              }))}
            />
          </div>
        )}
      </div>

      <div className="toolbar-controls">
        <Button
          variant="secondary"
          size="sm"
          disabled={safePage <= 1}
          aria-label="Previous page"
          onClick={() => onPageChange?.(Math.max(1, safePage - 1))}
        >
          Previous
        </Button>

        <div className="pagination-pages" role="group" aria-label="Page numbers">
          {pageTokens.map((tok) =>
            typeof tok === 'number' ? (
              <button
                key={tok}
                type="button"
                className={`page-num-btn${tok === safePage ? ' is-active' : ''}`}
                aria-current={tok === safePage ? 'page' : undefined}
                onClick={() => onPageChange?.(tok)}
              >
                {tok}
              </button>
            ) : (
              <span key={tok} className="page-ellipsis" aria-hidden="true">
                …
              </span>
            )
          )}
        </div>

        <span className="pagination-status">
          Page <b>{safePage}</b> of <b>{totalPages}</b>
        </span>

        <Button
          variant="secondary"
          size="sm"
          disabled={safePage >= totalPages}
          aria-label="Next page"
          onClick={() => onPageChange?.(Math.min(totalPages, safePage + 1))}
        >
          Next
        </Button>
      </div>
    </div>
  );
}
