import type { ReactNode } from "react";
import {
  ArrowClockwiseIcon,
  ArrowDownIcon,
  ArrowRightIcon,
  ArrowsOutIcon,
  CaretDownIcon,
  ChartBarIcon,
  CheckIcon,
  CirclesThreeIcon,
  CodeIcon,
  DatabaseIcon,
  DotsThreeIcon,
  GearSixIcon,
  GraphIcon,
  HouseIcon,
  ListIcon,
  MagnifyingGlassIcon,
  MinusIcon,
  MoonIcon,
  PlusIcon,
  ShieldCheckIcon,
  SparkleIcon,
  SunIcon,
  XIcon,
} from "@phosphor-icons/react";

export function BrandLogo({ size = 24 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className="brand-logo-svg"
    >
      <path
        d="M 44.2 36.4 A 13.5 13.5 0 1 0 36.4 44.2"
        stroke="currentColor"
        strokeWidth="5.2"
        strokeLinecap="round"
      />
      <circle cx="31" cy="31" r="3.4" className="brand-logo-accent" fill="currentColor" />
      <path
        d="M 35.4 35.4 L 48.4 48.4"
        className="brand-logo-accent"
        stroke="currentColor"
        strokeWidth="5.2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function cn(...classes: Array<string | false | null | undefined>) {
  return classes.filter(Boolean).join(" ");
}

export function Icon({ value }: { value: string }) {
  const Component =
    {
      "◎": CirclesThreeIcon,
      "◇": HouseIcon,
      "▦": DatabaseIcon,
      "⌘": GraphIcon,
      "✦": SparkleIcon,
      "↺": ArrowClockwiseIcon,
      "···": DotsThreeIcon,
      "⚙": GearSixIcon,
      "＋": PlusIcon,
      "×": XIcon,
      "⌕": MagnifyingGlassIcon,
      "↓": ArrowDownIcon,
      "→": ArrowRightIcon,
      "◆": ShieldCheckIcon,
      "ƒ": ChartBarIcon,
      "☰": ListIcon,
      "⌄": CaretDownIcon,
      "✓": CheckIcon,
      "−": MinusIcon,
      "⌗": ArrowsOutIcon,
      code: CodeIcon,
      sun: SunIcon,
      moon: MoonIcon,
    }[value] ?? SparkleIcon;

  return (
    <span className="icon-glyph" aria-hidden="true">
      <Component size={20} weight="regular" />
    </span>
  );
}

export function downloadJson(value: unknown, filename: string) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }),
  );
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function formatBytes(bytes: number) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const exponent = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  );
  return `${(bytes / 1024 ** exponent).toFixed(exponent ? 1 : 0)} ${units[exponent]}`;
}

export function MetricCard({
  label,
  value,
  detail,
  trend,
  icon,
  onClick,
}: {
  label: string;
  value: string;
  detail: string;
  trend: string;
  icon: string;
  onClick: () => void;
}) {
  return (
    <button className="metric-card" onClick={onClick}>
      <span className="metric-icon">
        <Icon value={icon} />
      </span>
      <span className="metric-label">{label}</span>
      <strong>{value}</strong>
      <span className="metric-detail">{detail}</span>
      <span className="metric-trend">{trend}</span>
    </button>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow: string;
  title: string;
  description: string;
  action: ReactNode;
}) {
  return (
    <header className="page-header">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {action}
    </header>
  );
}
