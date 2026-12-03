// Long notes and limitations, folded away until asked for. Closed by default.
export default function Details({ children, label = "Details", className = "mt-2" }: {
  children: React.ReactNode;
  label?: string;
  className?: string;
}) {
  return (
    <details className={className}>
      <summary className="cursor-pointer text-xs font-semibold underline underline-offset-4">{label}</summary>
      <div className="mt-2 space-y-1">{children}</div>
    </details>
  );
}
