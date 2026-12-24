export function StepHeading({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div>
      <h1 className="text-[30px] font-medium leading-[1.1] sm:text-[36px]">{title}</h1>
      <p className="mt-2.5 text-[17px] leading-relaxed text-text-muted">{subtitle}</p>
    </div>
  );
}
