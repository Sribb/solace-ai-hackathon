import { Check } from "lucide-react";

type Props = {
  label: string;
  selected: boolean;
  onToggle: () => void;
};

export function Chip({ label, selected, onToggle }: Props) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onToggle}
      className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-4 text-[15px] font-medium transition-colors ${
        selected
          ? "bg-primary text-white"
          : "bg-surface-lowest text-ink shadow-soft hover:bg-primary-fixed"
      }`}
    >
      {selected && <Check size={15} strokeWidth={2.25} aria-hidden />}
      {label}
    </button>
  );
}
