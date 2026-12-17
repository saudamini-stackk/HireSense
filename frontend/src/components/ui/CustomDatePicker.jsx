import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Calendar, ChevronLeft, ChevronRight, X } from "lucide-react";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

function toIsoDate(year, monthIdx, day) {
  return `${year}-${String(monthIdx + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function parseIsoDate(iso) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
  const [y, m, d] = iso.split("-").map(Number);
  return { year: y, month: m - 1, day: d };
}

function formatDisplayDate(iso) {
  const parsed = parseIsoDate(iso);
  if (!parsed) return "";
  return `${String(parsed.day).padStart(2, "0")} ${MONTHS_SHORT[parsed.month]} ${parsed.year}`;
}

/**
 * Portal-mounted HireSense monochrome calendar date picker.
 * Preserves YYYY-MM-DD value strings for API and filter compatibility.
 */
export default function CustomDatePicker({
  value = "",
  onChange,
  placeholder = "Select date",
  min = "",
  max = "",
  disabled = false,
  ariaLabel,
  id,
  className = "",
}) {
  const todayObj = useMemo(() => {
    const now = new Date();
    return {
      year: now.getFullYear(),
      month: now.getMonth(),
      day: now.getDate(),
      iso: toIsoDate(now.getFullYear(), now.getMonth(), now.getDate()),
    };
  }, []);

  const parsedValue = parseIsoDate(value);
  const [open, setOpen] = useState(false);
  const [viewYear, setViewYear] = useState(parsedValue?.year ?? todayObj.year);
  const [viewMonth, setViewMonth] = useState(parsedValue?.month ?? todayObj.month);
  const [popStyle, setPopStyle] = useState(null);

  const triggerRef = useRef(null);
  const popoverRef = useRef(null);

  useEffect(() => {
    if (parsedValue) {
      setViewYear(parsedValue.year);
      setViewMonth(parsedValue.month);
    }
  }, [value]);

  const updatePosition = () => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const popW = 286;
    const popH = 330;
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const openAbove = spaceBelow < popH && spaceAbove > spaceBelow;
    const left = Math.min(Math.max(12, rect.left), window.innerWidth - popW - 12);

    setPopStyle({
      position: "fixed",
      left: `${left}px`,
      width: `${popW}px`,
      top: openAbove ? "auto" : `${rect.bottom + 6}px`,
      bottom: openAbove ? `${window.innerHeight - rect.top + 6}px` : "auto",
      zIndex: 9999,
    });
  };

  useEffect(() => {
    if (!open) return;
    updatePosition();

    const handleOutside = (e) => {
      if (triggerRef.current?.contains(e.target) || popoverRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    const handleEsc = (e) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, [open]);

  const daysGrid = useMemo(() => {
    const firstWeekday = new Date(viewYear, viewMonth, 1).getDay();
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
    const cells = [];
    for (let i = 0; i < firstWeekday; i += 1) {
      cells.push(null);
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
      const iso = toIsoDate(viewYear, viewMonth, day);
      const isDisabled = Boolean((min && iso < min) || (max && iso > max));
      cells.push({ day, iso, isDisabled });
    }
    return cells;
  }, [viewYear, viewMonth, min, max]);

  const goPrevMonth = () => {
    if (viewMonth === 0) {
      setViewMonth(11);
      setViewYear((y) => y - 1);
    } else {
      setViewMonth((m) => m - 1);
    }
  };

  const goNextMonth = () => {
    if (viewMonth === 11) {
      setViewMonth(0);
      setViewYear((y) => y + 1);
    } else {
      setViewMonth((m) => m + 1);
    }
  };

  const pickDate = (iso) => {
    onChange?.(iso);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const canPickToday = !((min && todayObj.iso < min) || (max && todayObj.iso > max));
  const years = useMemo(() => {
    const arr = [];
    for (let y = todayObj.year - 5; y <= todayObj.year + 2; y += 1) arr.push(y);
    return arr;
  }, [todayObj.year]);

  return (
    <div className={`hs-date-wrap ${className}`}>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        disabled={disabled}
        aria-label={ariaLabel || placeholder}
        aria-haspopup="dialog"
        aria-expanded={open}
        className={`hs-date-trigger ${open ? "is-open" : ""}`}
        onClick={() => !disabled && setOpen((o) => !o)}
      >
        <Calendar size={14} className="hs-date-icon" aria-hidden="true" />
        <span className={!value ? "is-placeholder" : ""}>
          {value ? formatDisplayDate(value) : placeholder}
        </span>
      </button>

      {value && !disabled && (
        <button
          type="button"
          className="hs-date-clear-btn"
          aria-label={`Clear ${ariaLabel || "date"}`}
          onClick={(e) => {
            e.stopPropagation();
            onChange?.("");
          }}
        >
          <X size={12} aria-hidden="true" />
        </button>
      )}

      {open &&
        popStyle &&
        createPortal(
          <div
            ref={popoverRef}
            className="hs-date-popover"
            style={popStyle}
            role="dialog"
            aria-label={ariaLabel || "Choose date"}
          >
            <div className="hs-date-head">
              <button
                type="button"
                className="hs-date-nav"
                aria-label="Previous month"
                onClick={goPrevMonth}
              >
                <ChevronLeft size={14} />
              </button>

              <div className="hs-date-selectors">
                <span className="hs-date-month-label">{MONTHS[viewMonth]}</span>
                <div className="hs-date-year-group">
                  {years.map((y) => (
                    <button
                      key={y}
                      type="button"
                      className={`hs-year-chip ${y === viewYear ? "is-active" : ""}`}
                      onClick={() => setViewYear(y)}
                    >
                      {y}
                    </button>
                  ))}
                </div>
              </div>

              <button
                type="button"
                className="hs-date-nav"
                aria-label="Next month"
                onClick={goNextMonth}
              >
                <ChevronRight size={14} />
              </button>
            </div>

            <div className="hs-date-weekdays">
              {WEEKDAYS.map((wd) => (
                <span key={wd}>{wd}</span>
              ))}
            </div>

            <div className="hs-date-grid">
              {daysGrid.map((cell, idx) =>
                cell === null ? (
                  <span key={`empty-${idx}`} className="hs-date-spacer" />
                ) : (
                  <button
                    key={cell.iso}
                    type="button"
                    disabled={cell.isDisabled}
                    aria-label={formatDisplayDate(cell.iso)}
                    aria-pressed={value === cell.iso}
                    className={`hs-date-cell ${value === cell.iso ? "is-selected" : ""} ${
                      cell.iso === todayObj.iso ? "is-today" : ""
                    }`}
                    onClick={() => !cell.isDisabled && pickDate(cell.iso)}
                  >
                    {cell.day}
                  </button>
                )
              )}
            </div>

            <div className="hs-date-foot">
              <button
                type="button"
                className="ghost-btn"
                disabled={!canPickToday}
                onClick={() => pickDate(todayObj.iso)}
              >
                Today
              </button>
              <button
                type="button"
                className="ghost-btn"
                disabled={!value}
                onClick={() => {
                  onChange?.("");
                  setOpen(false);
                }}
              >
                Clear
              </button>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
