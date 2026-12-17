/**
 * Unified button component enforcing HireSense monochrome variants and heights.
 */
export default function Button({
  variant = "primary",
  size = "md",
  loading = false,
  disabled = false,
  type = "button",
  className = "",
  children,
  ...rest
}) {
  const variantClass =
    variant === "secondary"
      ? "secondary"
      : variant === "tertiary"
      ? "ghost-btn"
      : variant === "destructive"
      ? "danger-soft"
      : "primary";

  const sizeClass = size === "sm" ? "btn-sm" : "";

  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`${variantClass} ${sizeClass} ${className}`.trim()}
      {...rest}
    >
      {children}
    </button>
  );
}
