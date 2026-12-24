import { ButtonHTMLAttributes, forwardRef } from "react";
import { ArrowRight, Loader2 } from "lucide-react";

type Variant = "primary" | "secondary" | "tertiary" | "danger";
type Size = "sm" | "md" | "lg";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: Size;
  fullWidth?: boolean;
  loading?: boolean;
};

const VARIANT: Record<Variant, string> = {
  primary: "btn-primary",
  secondary: "btn-secondary",
  tertiary: "btn-quiet",
  danger: "btn-danger",
};
const SIZE: Record<Size, string> = { sm: "btn-sm", md: "", lg: "btn-lg" };

export const Button = forwardRef<HTMLButtonElement, Props>(
  (
    { variant = "primary", size = "lg", fullWidth, loading = false, disabled, className = "", children, ...rest },
    ref
  ) => (
    <button
      ref={ref}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`btn ${VARIANT[variant]} ${SIZE[size]} ${fullWidth ? "w-full" : ""} ${className}`}
      {...rest}
    >
      {loading && <Loader2 size={16} className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
);
Button.displayName = "Button";

/** The landing's call to action. One per screen, for the step that moves things forward. */
export const CtaButton = forwardRef<HTMLButtonElement, Omit<Props, "variant" | "size">>(
  ({ fullWidth, loading = false, disabled, className = "", children, ...rest }, ref) => (
    <button
      ref={ref}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`cta ${fullWidth ? "w-full" : ""} ${className}`}
      {...rest}
    >
      <span>{children}</span>
      <span className="cta-chip" aria-hidden>
        {loading ? <Loader2 size={18} className="animate-spin" /> : <ArrowRight size={18} className="rtl:-scale-x-100" />}
      </span>
    </button>
  )
);
CtaButton.displayName = "CtaButton";
