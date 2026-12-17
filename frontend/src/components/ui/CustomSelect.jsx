import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Search } from "lucide-react";

function normalizeOptions(options) {
  return (options || []).map((opt) => {
    if (typeof opt === "string" || typeof opt === "number") {
      const str = String(opt);
      return { value: str, label: str, sublabel: null, group: null, disabled: false };
    }
    return {
      value: opt.value ?? "",
      label: opt.label ?? String(opt.value ?? ""),
      sublabel: opt.sublabel || null,
      group: opt.group || null,
      disabled: Boolean(opt.disabled),
    };
  });
}

/**
 * Accessible, portal-mounted custom select control matching HireSense monochrome tokens.
 * Supports grouped option sections, sticky search box, keyboard navigation, and viewport-safe auto-flipping.
 */
export default function CustomSelect({
  value,
  onChange,
  options = [],
  placeholder = "Select option...",
  disabled = false,
  searchable,
  searchPlaceholder = "Filter options...",
  ariaLabel,
  id,
  className = "",
  size = "md",
  fullWidth = false,
}) {
  const normalized = useMemo(() => normalizeOptions(options), [options]);
  const enableSearch = searchable !== undefined ? searchable : normalized.length >= 8;

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(-1);
  const [menuStyle, setMenuStyle] = useState(null);

  const triggerRef = useRef(null);
  const menuRef = useRef(null);
  const searchInputRef = useRef(null);

  const selectedOption = normalized.find((o) => String(o.value) === String(value ?? ""));

  const filteredOptions = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return normalized;
    return normalized.filter(
      (opt) =>
        opt.label.toLowerCase().includes(q) ||
        (opt.sublabel && opt.sublabel.toLowerCase().includes(q)) ||
        (opt.group && opt.group.toLowerCase().includes(q))
    );
  }, [normalized, query]);

  const displayRows = useMemo(() => {
    const rows = [];
    let lastGroup = null;
    filteredOptions.forEach((opt, flatIdx) => {
      if (opt.group && opt.group !== lastGroup) {
        rows.push({ kind: "group", label: opt.group, key: `grp-${opt.group}-${flatIdx}` });
        lastGroup = opt.group;
      }
      rows.push({ kind: "option", opt, flatIdx, key: `opt-${String(opt.value)}-${flatIdx}` });
    });
    return rows;
  }, [filteredOptions]);

  const updateMenuPosition = () => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const gap = 6;
    const estHeight = Math.min(310, (filteredOptions.length || 1) * 40 + (enableSearch ? 52 : 16));
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const openAbove = spaceBelow < Math.min(220, estHeight) && spaceAbove > spaceBelow;

    const minWidth = Math.max(rect.width, 200);
    const maxWidth = Math.min(Math.max(rect.width + 80, 340), window.innerWidth - 24);
    const left = Math.min(Math.max(12, rect.left), window.innerWidth - minWidth - 12);

    setMenuStyle({
      position: "fixed",
      left: `${left}px`,
      minWidth: `${minWidth}px`,
      maxWidth: `${maxWidth}px`,
      top: openAbove ? "auto" : `${rect.bottom + gap}px`,
      bottom: openAbove ? `${window.innerHeight - rect.top + gap}px` : "auto",
      maxHeight: `${Math.max(180, Math.min(320, openAbove ? spaceAbove : spaceBelow))}px`,
      zIndex: 9999,
    });
  };

  useEffect(() => {
    if (!open) return;
    updateMenuPosition();

    const idx = filteredOptions.findIndex((o) => String(o.value) === String(value ?? ""));
    setActiveIndex(idx >= 0 ? idx : 0);

    if (enableSearch) {
      requestAnimationFrame(() => searchInputRef.current?.focus());
    }

    const handleReposition = () => updateMenuPosition();
    const handleOutside = (e) => {
      if (triggerRef.current?.contains(e.target) || menuRef.current?.contains(e.target)) {
        return;
      }
      setOpen(false);
    };
    const handleEsc = (e) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    window.addEventListener("resize", handleReposition);
    window.addEventListener("scroll", handleReposition, true);
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      window.removeEventListener("resize", handleReposition);
      window.removeEventListener("scroll", handleReposition, true);
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, [open, filteredOptions.length]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setActiveIndex(-1);
    }
  }, [open]);

  const selectItem = (opt) => {
    if (!opt || opt.disabled) return;
    onChange?.(opt.value);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const handleKeyDown = (e) => {
    if (disabled) return;
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        setOpen(true);
      }
      return;
    }

    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((prev) => {
        if (filteredOptions.length === 0) return -1;
        return prev < filteredOptions.length - 1 ? prev + 1 : 0;
      });
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((prev) => {
        if (filteredOptions.length === 0) return -1;
        return prev > 0 ? prev - 1 : filteredOptions.length - 1;
      });
    } else if (e.key === "Home") {
      e.preventDefault();
      setActiveIndex(0);
    } else if (e.key === "End") {
      e.preventDefault();
      setActiveIndex(filteredOptions.length - 1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (activeIndex >= 0 && filteredOptions[activeIndex]) {
        selectItem(filteredOptions[activeIndex]);
      }
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        disabled={disabled}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        className={`hs-select-trigger ${size === "sm" ? "is-sm" : ""} ${fullWidth ? "is-full" : ""} ${open ? "is-open" : ""} ${className}`}
        onClick={() => !disabled && setOpen((o) => !o)}
        onKeyDown={handleKeyDown}
      >
        <span className={`hs-select-value ${!selectedOption ? "is-placeholder" : ""}`}>
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <ChevronDown
          size={14}
          className={`hs-select-chevron ${open ? "is-open" : ""}`}
          aria-hidden="true"
        />
      </button>

      {open &&
        menuStyle &&
        createPortal(
          <div
            ref={menuRef}
            className="hs-select-menu"
            style={menuStyle}
            role="listbox"
            aria-label={ariaLabel || placeholder}
            onKeyDown={handleKeyDown}
          >
            {enableSearch && (
              <div className="hs-select-search">
                <Search size={13} aria-hidden="true" />
                <input
                  ref={searchInputRef}
                  type="text"
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setActiveIndex(0);
                  }}
                  placeholder={searchPlaceholder}
                  aria-label={searchPlaceholder}
                />
              </div>
            )}

            <div className="hs-select-options">
              {displayRows.length === 0 ? (
                <div className="hs-select-empty">No matching options</div>
              ) : (
                displayRows.map((row) => {
                  if (row.kind === "group") {
                    return (
                      <div key={row.key} className="hs-select-group-label" role="presentation">
                        {row.label}
                      </div>
                    );
                  }
                  const { opt, flatIdx } = row;
                  const isSelected = String(opt.value) === String(value ?? "");
                  const isHighlighted = flatIdx === activeIndex;
                  return (
                    <button
                      key={row.key}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      disabled={opt.disabled}
                      className={`hs-select-option ${isSelected ? "is-selected" : ""} ${isHighlighted ? "is-highlighted" : ""}`}
                      onMouseEnter={() => setActiveIndex(flatIdx)}
                      onClick={() => selectItem(opt)}
                    >
                      <span className="hs-select-option-text">
                        <span>{opt.label}</span>
                        {opt.sublabel && <small>{opt.sublabel}</small>}
                      </span>
                      {isSelected && <Check size={14} className="hs-select-check" aria-hidden="true" />}
                    </button>
                  );
                })
              )}
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
